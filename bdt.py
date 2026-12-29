"""BDT · Simulador de SOL/USDC con saldo ficticio. Solo lee datos públicos."""

import argparse
import csv
import hashlib
import json
import math
import sqlite3
import sys
import time
import zipfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urlencode
from urllib.request import urlopen

RAIZ = Path(__file__).resolve().parent
DATOS = RAIZ / "datos"
API = "https://data-api.binance.vision/api/v3/"
PAR = "SOLUSDC"

# La caja y el inventario usan unidades de 10^-8. Los precios son céntimos
# de USDC y el tamaño de la orden se expresa en pasos de 0,001 SOL.
U = 100_000_000
PASO = 100_000
MINIMO = 5 * U
MAX_LOTE = 1000  # 1 SOL
NETO_POR_MIL = 999  # comisión del 0,10 % sobre el activo recibido
MARGEN = 3  # puntos básicos
META = 120  # 1,2 % neto
PLAZO = 90  # minutos
ESPERA = 2  # segundos sin cruces al inicio de cada minuto
MINUTO_MS = 60_000


# Señal y contabilidad compartidas por el seguimiento y el histórico.


def ofertas(velas, desde):
    """Genera el límite para t usando solo máximos, mínimos, cierres y volumen hasta t-1."""
    rango = 0.002
    previo = velas[0][2]
    for i in range(1, len(velas) - 1):
        alto, bajo, cierre, volumen = velas[i]
        real = (max(alto, previo) - min(bajo, previo)) / cierre
        rango += (real - rango) * (2.0 / 61.0)
        previo = cierre
        if i + 1 < desde:
            continue
        distancia = max(0.015, 3.0 * rango)
        if i < 240 or volumen <= 0 or cierre > velas[i - 240][2] or distancia >= 0.10:
            yield 0
        else:
            yield math.floor(cierre * (1.0 - distancia) * 100.0)


def centimos(valor):
    n = Decimal(str(valor))
    if not n.is_finite() or n <= 0 or n != n.quantize(Decimal("0.01")):
        raise ValueError("Se requiere un precio positivo en múltiplos de 0,01")
    return int(n * 100)


def techo(n, d):
    return (n + d - 1) // d


def salida(p):
    return p * (10000 - MARGEN) // 10000


def bruto(p, pasos):
    return p * pasos * 1000


def neto(p, pasos):
    return bruto(p, pasos) * NETO_POR_MIL // 1000


def recibidos(pasos):
    return pasos * PASO * NETO_POR_MIL // 1000


def pasos_de_compra(precio, caja):
    return min(MAX_LOTE, caja // bruto(precio, 1))


def presupuesto(precio, caja):
    """Calcula el mínimo para comprar y poder salir al precio de referencia.

    No cuenta residuos anteriores como garantía de salida de la nueva compra.
    """
    if precio <= 1:
        raise ValueError("Precio insuficiente para modelar una salida")
    compra = techo(MINIMO, bruto(precio, 1))
    venta = techo(MINIMO, bruto(salida(precio), 1))
    seguro = max(compra, techo(venta * 1000, NETO_POR_MIL))
    cantidad = pasos_de_compra(precio, caja)
    if cantidad < compra:
        motivo = "minimo_compra"
    elif cantidad < seguro:
        motivo = "minimo_salida"
    else:
        motivo = "admisible"
    return {
        "limite": precio / 100,
        "sol_bruto": cantidad / 1000,
        "importe_usdc": bruto(precio, cantidad) / U,
        "min_compra_usdc": bruto(precio, compra) / U,
        "min_con_salida_usdc": bruto(precio, seguro) / U,
        "motivo": motivo,
    }


@dataclass
class Cuenta:
    inicial: int = MINIMO
    caja: int = MINIMO
    sol: int = 0
    coste: int = 0
    entrada: int = -1
    meta: int = 0
    desde: int = 0
    compras: int = 0
    ventas: int = 0
    ganadoras: int = 0
    bloqueos_salida: int = 0
    max_minutos: int = 0
    ultimo: int = -1

    def disponible(self):
        return min(self.inicial, self.caja)

    def resumen(self, precio):
        return {
            "inicial_usdc": self.inicial / U,
            "efectivo_usdc": self.caja / U,
            "sol": self.sol / U,
            "residuo_sol": self.sol % PASO / U,
            "patrimonio_estimado_usdc": round(
                (self.caja + neto(salida(precio), self.sol // PASO)) / U, 8
            ),
            "compras": self.compras,
            "ventas": self.ventas,
            "ganadoras": self.ganadoras,
            "abiertas": int(self.coste > 0),
            "max_minutos": self.max_minutos,
            "intentos_bajo_minimo": self.bloqueos_salida,
        }

    def minuto(self, t, bid, vendido, comprado, primero):
        """Devuelve (propuesta, evento). Un precio cero indica que no hubo contrapartida."""
        if t <= self.ultimo:
            raise ValueError("Minuto ya contabilizado")
        self.ultimo = t
        if self.coste:
            return None, self.intentar_venta(t, comprado, primero)
        if t < self.desde or not bid:
            return None, None

        fondos = self.disponible()
        plan = presupuesto(bid, fondos)
        if not vendido or vendido * 10000 > bid * (10000 - MARGEN):
            return plan, None
        if plan["motivo"] != "admisible":
            return plan, plan

        pasos = pasos_de_compra(bid, fondos)
        self.coste = bruto(bid, pasos)
        self.caja -= self.coste
        self.sol += recibidos(pasos)
        self.entrada = t
        self.compras += 1
        # El objetivo no depende de los residuos de compras anteriores.
        vendible = recibidos(pasos) // PASO
        self.meta = techo(self.coste * (10000 + META), 10000 * neto(1, vendible))
        return plan, dict(plan, motivo="compra", meta=self.meta / 100)

    def intentar_venta(self, t, comprado, primero):
        edad = t - self.entrada
        self.max_minutos = max(self.max_minutos, edad)
        vence = edad >= PLAZO
        if vence:
            if not primero:
                return None
            px = salida(primero)
        elif comprado * 10000 >= self.meta * (10000 + MARGEN):
            px = self.meta
        else:
            return None

        pasos = self.sol // PASO
        if bruto(px, pasos) < MINIMO:
            self.bloqueos_salida += 1
            return {"motivo": "venta_bajo_minimo", "precio": px / 100}
        cobro = neto(px, pasos)
        beneficio = cobro - self.coste
        self.caja += cobro
        self.sol -= pasos * PASO
        self.coste = 0
        self.desde = t + (30 if beneficio > 0 else 240)
        self.ventas += 1
        self.ganadoras += int(beneficio > 0)
        return {
            "motivo": "plazo" if vence else "objetivo",
            "precio": px / 100,
            "neto_usdc": beneficio / U,
            "minutos": edad,
        }


# Mercado público y seguimiento local.


def publico(recurso, **params):
    url = API + recurso + "?" + urlencode({"symbol": PAR, **params})
    with urlopen(url, timeout=10) as respuesta:
        return json.load(respuesta)


def filtros():
    pares = publico("exchangeInfo").get("symbols", [])
    if len(pares) != 1:
        raise ValueError(f"No se pudo verificar el par {PAR}.")
    info = pares[0]
    f = {row["filterType"]: row for row in info["filters"]}
    if (
        info["symbol"] != PAR
        or info["status"] != "TRADING"
        or not {"LOT_SIZE", "PRICE_FILTER", "NOTIONAL"} <= f.keys()
        or Decimal(f["LOT_SIZE"]["stepSize"]) != Decimal("0.001")
        or Decimal(f["LOT_SIZE"]["minQty"]) > Decimal("0.001")
        or Decimal(f["PRICE_FILTER"]["tickSize"]) != Decimal("0.01")
        or Decimal(f["NOTIONAL"]["minNotional"]) != 5
    ):
        raise ValueError("El par o sus mínimos cambiaron. Revisa el modelo.")


def cotizacion(capital):
    filtros()
    libro = publico("ticker/bookTicker")
    ask = centimos(libro["askPrice"])
    return dict(
        modo="Consulta de papel, sin ejecución",
        utc=datetime.now(UTC).isoformat(timespec="milliseconds"),
        saldo_usdc=capital / U,
        bid=float(libro["bidPrice"]),
        ask=ask / 100,
        **presupuesto(ask, capital),
    )


def ventana(t):
    fin = (t + 1) * MINUTO_MS
    filas = publico("klines", interval="1m", endTime=fin - 1, limit=1000)
    if len(filas) != 1000:
        raise ValueError("Faltan velas cerradas")
    velas = []
    for i, fila in enumerate(filas):
        inicio = fin - (1000 - i) * MINUTO_MS
        if fila[0] != inicio or fila[6] != inicio + MINUTO_MS - 1:
            raise ValueError("Velas en desorden o incompletas")
        alto, bajo, cierre, volumen = map(float, fila[2:6])
        if not (0 < bajo <= cierre <= alto < math.inf and 0 <= volumen < math.inf):
            raise ValueError("Vela inválida")
        velas.append((alto, bajo, cierre, volumen))
    # El último cierre solo sirve para valorar la cuenta.
    return next(ofertas(velas, len(velas) - 1)), centimos(filas[-1][4])


def cruces(t):
    """Mínima venta agresora, máxima compra agresora y primera venta apta."""
    inicio = t * MINUTO_MS + ESPERA * 1000
    fin = (t + 1) * MINUTO_MS
    parametros = {"startTime": inicio, "endTime": fin - 1}
    venta = compra = primera = 0
    ultimo, tiempo = -1, inicio
    while True:
        filas = publico("aggTrades", limit=1000, **parametros)
        for x in filas:
            if x["T"] >= fin:
                return venta, compra, primera
            if x["a"] <= ultimo or x["T"] < tiempo:
                raise ValueError("Operaciones fuera de secuencia")
            ultimo, tiempo = x["a"], x["T"]
            if Decimal(x["q"]) < 1:
                continue
            p = centimos(x["p"])
            if x["m"]:
                primera = primera or p
                venta = min(venta or p, p)
            else:
                compra = max(compra, p)
        if len(filas) < 1000:
            return venta, compra, primera
        parametros = {"fromId": ultimo + 1}


def imprimir(d):
    print(json.dumps(d, ensure_ascii=False, indent=2), flush=True)


def cuenta_predeterminada():
    rutas = [
        RAIZ / "papel.sqlite",
        RAIZ / "papel_v6.sqlite",
        RAIZ / "sol_grid" / "papel_v6.sqlite",
    ]
    existentes = [ruta for ruta in rutas if ruta.exists()]
    if len(existentes) > 1:
        raise ValueError("Hay varias cuentas locales. Selecciona una con --cuenta.")
    return existentes[0] if existentes else rutas[0]


def leer_cuenta(db, capital):
    estado = db.execute("SELECT estado FROM micro WHERE id=1").fetchone()[0]
    cuenta = Cuenta(**json.loads(estado))
    if cuenta.inicial != capital:
        raise ValueError(
            "Usa el saldo inicial de esta cuenta o elige otro archivo con --cuenta."
        )
    return cuenta


def iniciar_cuenta(db, capital):
    with db:
        tablas = {
            fila[0] for fila in db.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        if tablas and "micro" not in tablas:
            raise ValueError(
                "Base de datos incompatible. Elige una cuenta de BDT o un archivo nuevo."
            )
        db.execute("CREATE TABLE IF NOT EXISTS micro (id INTEGER PRIMARY KEY, estado TEXT)")
        db.execute("CREATE TABLE IF NOT EXISTS minutos (utc INTEGER PRIMARY KEY, detalle TEXT)")
        db.execute(
            "INSERT OR IGNORE INTO micro VALUES(1,?)",
            (json.dumps(asdict(Cuenta(capital, capital))),),
        )
        return leer_cuenta(db, capital)


def registrar(db, capital, t, bid, marca, datos):
    """El minuto y la cuenta se confirman juntos, incluso al reanudar."""
    with db:
        db.execute("BEGIN IMMEDIATE")
        cuenta = leer_cuenta(db, capital)
        if t <= cuenta.ultimo:
            return None
        plan, evento = cuenta.minuto(t, bid, *datos)
        registro = dict(
            utc=datetime.fromtimestamp(t * 60, UTC).isoformat(),
            propuesta=plan,
            evento=evento,
            **cuenta.resumen(marca),
        )
        db.execute("INSERT INTO minutos VALUES(?,?)", (t, json.dumps(registro)))
        db.execute("UPDATE micro SET estado=? WHERE id=1", (json.dumps(asdict(cuenta)),))
        return registro


def seguir(path, capital, minutos):
    filtros()
    revisar = int(time.time() // 3600) + 1
    with closing(sqlite3.connect(path)) as db:
        cuenta = iniciar_cuenta(db, capital)
        print(
            f"Papel · {cuenta.caja / U:.8f} USDC en caja · {path}\n"
            "Solo se observarán minutos completos. Ctrl+C para salir.",
            flush=True,
        )
        siguiente = int(time.time() // 60) + 1
        fin = siguiente + minutos
        while not minutos or siguiente < fin:
            time.sleep(max(0, (siguiente + 1) * 60 + 3 - time.time()))
            t = int(time.time() // 60) - 1
            if t < siguiente:
                continue
            if minutos and t >= fin:
                break
            siguiente = t + 1
            try:
                if t // 60 >= revisar:
                    filtros()
                    revisar = t // 60 + 1
                bid, marca = ventana(t)
                datos = cruces(t) if bid or leer_cuenta(db, capital).coste else (0, 0, 0)
            except (OSError, json.JSONDecodeError) as exc:
                print("Minuto sin datos, se omite", exc, file=sys.stderr, flush=True)
                continue
            registro = registrar(db, capital, t, bid, marca, datos)
            if registro:
                imprimir(registro)


# Preparación de datos históricos. NumPy y pandas solo se cargan al necesitarlos.

CALENTAMIENTO = datetime(2024, 1, 1, tzinfo=UTC)
INICIO = datetime(2026, 1, 1, tzinfo=UTC)
FIN = datetime(2026, 12, 27, tzinfo=UTC)
CORTE = (INICIO - CALENTAMIENTO).days * 1440
TOTAL = ((FIN - CALENTAMIENTO).days + 1) * 1440


def archivo(fila):
    fecha, url, sha, tamano = fila
    if not url.startswith("https://data.binance.vision/data/spot/") or not url.endswith(
        fecha + ".zip"
    ):
        raise ValueError("Origen incorrecto")
    nombre = url.split("/")[-1]
    ruta = DATOS / nombre
    anterior = RAIZ / "sol_grid" / "datos" / nombre
    if not ruta.exists() and anterior.exists():
        ruta = anterior
    if not ruta.exists():
        for intento in range(3):
            try:
                with urlopen(url, timeout=100) as respuesta:
                    contenido = respuesta.read()
                break
            except OSError:
                if intento == 2:
                    raise
                time.sleep(2**intento)
    else:
        contenido = ruta.read_bytes()
    if len(contenido) != int(tamano) or hashlib.sha256(contenido).hexdigest() != sha:
        raise ValueError(f"Archivo inválido {ruta}. Revísalo antes de continuar.")
    if not ruta.exists():
        with NamedTemporaryFile(dir=DATOS, delete=False) as tmp:
            tmp.write(contenido)
        Path(tmp.name).replace(ruta)
    return ruta


def fuentes(nombre):
    with (RAIZ / "fuentes" / nombre).open(encoding="utf-8", newline="") as f:
        filas = list(csv.reader(f))[1:]
    primer_anio = CALENTAMIENTO.year if nombre == "velas.csv" else INICIO.year
    fechas = [
        f"{anio}-{mes:02d}"
        for anio in range(primer_anio, FIN.year + 1)
        for mes in range(1, 13)
        if (anio, mes) < (FIN.year, FIN.month)
    ] + [f"{FIN:%Y-%m}-{dia:02d}" for dia in range(1, FIN.day + 1)]
    if [fila[0] for fila in filas] != fechas:
        raise ValueError(f"Fechas incompletas o desordenadas en {nombre}")
    with ThreadPoolExecutor(4) as pool:
        return list(pool.map(archivo, filas))


def validar_velas(a):
    import numpy as np

    if (
        a.shape != (TOTAL, 7)
        or a[0, 0] != CALENTAMIENTO.timestamp()
        or (np.diff(a[:, 0]) != 60).any()
        or not np.isfinite(a).all()
        or (a[:, 1:5] <= 0).any()
        or (a[:, 5:] < 0).any()
        or (a[:, 2] < a[:, 1:5].max(axis=1)).any()
        or (a[:, 3] > a[:, 1:5].min(axis=1)).any()
    ):
        raise ValueError(
            "Se requieren velas SOLUSDC consecutivas y válidas del periodo original"
        )


def validar_cruces(cruces, velas):
    import numpy as np

    # El histórico representa la ausencia de venta con +inf y de compra con 0.
    if (
        cruces.shape != (len(velas), 3)
        or np.isnan(cruces).any()
        or (cruces < 0).any()
        or not np.isfinite(cruces[:, 1:]).all()
        or (cruces[:, 0] == 0).any()
        or (np.isfinite(cruces[:, 0]) != (cruces[:, 2] > 0)).any()
        or ((cruces[:, 2] > 0) & (cruces[:, 2] < cruces[:, 0])).any()
    ):
        raise ValueError("Cruces incompletos o inválidos")
    for precios in cruces.T:
        validos = np.isfinite(precios) & (precios > 0)
        if np.any(
            validos
            & (
                (precios < velas[:, 3] - 1e-8)
                | (precios > velas[:, 2] + 1e-8)
                | (velas[:, 5] < 1.0)
            )
        ):
            raise ValueError("Operaciones incoherentes con la vela")


def resumir(path, begin, n):
    import numpy as np
    import pandas as pd

    # Conservar extremos con una sola contrapartida >= 1 SOL. No sumar volumen
    # de transacciones que podrían corresponder a otros precios.
    sell, buy, first = np.full(n, np.inf), np.zeros(n), np.zeros(n)
    count, prev, last_ts = 0, None, 0
    with zipfile.ZipFile(path) as z, z.open(path.stem + ".csv") as file:
        for df in pd.read_csv(
            file,
            header=None,
            usecols=[0, 1, 2, 5, 6],
            chunksize=400000,
            dtype={0: "int64", 1: "float64", 2: "float64", 5: "int64", 6: "bool"},
        ):
            ids, p, q, t, m = (df[j].to_numpy() for j in (0, 1, 2, 5, 6))
            if (
                t[0] < last_ts
                or np.any(np.diff(t) < 0)
                or np.any(np.diff(ids) <= 0)
                or (prev is not None and ids[0] <= prev)
                or np.any(p <= 0)
                or np.any(q <= 0)
                or not np.isfinite(p + q).all()
            ):
                raise ValueError(f"Secuencia de operaciones inválida {path}")
            prev, last_ts = ids[-1], t[-1]
            count += len(t)
            if t[0] < 10**15:
                t = t * 1000
            ix = (t // 1000000 - begin) // 60
            if ix[0] < 0 or ix[-1] >= n:
                raise ValueError(f"Fecha inesperada {path}")
            eligible = (q >= 1.0) & ((t % 60000000) >= ESPERA * 1000000)
            sel = eligible & m  # Comprador maker: el agresor vende
            np.minimum.at(sell, ix[sel], p[sel])
            np.maximum.at(buy, ix[eligible & ~m], p[eligible & ~m])
            unique, where = np.unique(ix[sel], return_index=True)
            todo = first[unique] == 0
            first[unique[todo]] = p[sel][where[todo]]
    return sell, buy, first, count


def descargar():
    import numpy as np
    import pandas  # noqa: F401 - comprobar la dependencia antes de descargar los ZIP

    DATOS.mkdir(exist_ok=True)
    bloques = []
    for ruta in fuentes("velas.csv"):
        with zipfile.ZipFile(ruta) as z, z.open(ruta.stem + ".csv") as f:
            bloque = np.loadtxt(f, delimiter=",", usecols=(0, 1, 2, 3, 4, 5, 8), ndmin=2)
        bloque[:, 0] //= 1e6 if bloque[0, 0] > 1e15 else 1e3
        bloques.append(bloque)
    a = np.concatenate(bloques)
    del bloques
    validar_velas(a)
    print(len(a), "velas de un minuto validadas", flush=True)

    n = len(a) - CORTE
    out = np.zeros((n, 3))
    out[:, 0] = np.inf
    total = 0
    inicio = int(a[CORTE, 0])
    rutas = fuentes("agregados.csv")
    with ThreadPoolExecutor(3) as pool:
        for lo, hi, px, cnt in pool.map(lambda p: resumir(p, inicio, n), rutas):
            np.minimum(out[:, 0], lo, out=out[:, 0])
            np.maximum(out[:, 1], hi, out=out[:, 1])
            mask = (px > 0) & (out[:, 2] == 0)
            out[mask, 2] = px[mask]
            total += cnt
    validar_cruces(out, a[CORTE:])
    np.save(DATOS / "minutos.npy", a)
    np.save(DATOS / f"cruces_{ESPERA}s.npy", out)
    print(total, "operaciones agregadas validadas", flush=True)


def cargar_historico():
    import numpy as np

    anterior = RAIZ / "sol_grid"
    nombre = f"cruces_{ESPERA}s.npy"
    for velas, cruces in (
        (DATOS / "minutos.npy", DATOS / nombre),
        (anterior / "minutos.npy", anterior / "datos" / nombre),
    ):
        if velas.is_file() and cruces.is_file():
            a = np.load(velas, mmap_mode="r")
            validar_velas(a)
            operaciones = np.load(cruces, mmap_mode="r")
            validar_cruces(operaciones, a[CORTE:])
            px = np.where(np.isfinite(operaciones), operaciones, 0)
            return a, np.rint(px * 100).astype(np.int64)
    raise FileNotFoundError("Faltan los datos. Ejecuta primero python bdt.py --descargar")


def historico(capital, carpeta):
    a, precios = cargar_historico()
    cuenta = Cuenta(capital, capital)
    filas = []
    conteo = Counter()
    inicio = int(a[CORTE, 0]) // 60
    limites = ofertas(a[:, 2:6], CORTE)
    for t, (bid, px) in enumerate(zip(limites, precios, strict=True), inicio):
        if not cuenta.coste and (not bid or t < cuenta.desde):
            continue
        plan, evento = cuenta.minuto(t, bid, *map(int, px))
        if plan:
            conteo["minutos_con_propuesta"] += 1
            if plan["motivo"] != "minimo_compra":
                conteo["minutos_que_cumplen_minimo_compra"] += 1
            if plan["motivo"] == "admisible":
                conteo["minutos_con_salida_admisible"] += 1
        if evento:
            conteo[evento["motivo"]] += 1
            filas.append(
                dict(
                    utc=datetime.fromtimestamp(t * 60, UTC).strftime("%Y-%m-%d %H:%M"),
                    **evento,
                    efectivo_usdc=cuenta.caja / U,
                )
            )
    resumen = dict(
        inicio_utc=INICIO.date().isoformat(),
        fin_utc=FIN.date().isoformat(),
        minutos=len(precios),
        **cuenta.resumen(round(100 * a[-1, 4])),
        minutos_con_propuesta=conteo["minutos_con_propuesta"],
        minutos_que_cumplen_minimo_compra=conteo["minutos_que_cumplen_minimo_compra"],
        minutos_con_salida_admisible=conteo["minutos_con_salida_admisible"],
        cruces_de_compra=conteo["minimo_compra"] + conteo["minimo_salida"] + cuenta.compras,
        rechazadas_por_compra=conteo["minimo_compra"],
        rechazadas_por_salida=conteo["minimo_salida"],
    )
    carpeta.mkdir(exist_ok=True, parents=True)
    with (carpeta / "eventos.csv").open("w", encoding="utf8", newline="") as f:
        columnas = list(dict.fromkeys(["utc", "motivo"] + [k for row in filas for k in row]))
        w = csv.DictWriter(f, fieldnames=columnas, lineterminator="\n")
        w.writeheader()
        w.writerows(filas)
    (carpeta / "resumen.json").write_text(json.dumps(resumen, indent=2) + "\n", encoding="utf8")
    return resumen


# Interfaz de línea de comandos.


def leer_saldo(valor):
    try:
        saldo = Decimal(valor)
        if saldo.is_finite() and 0 < saldo <= 50 and saldo == saldo.quantize(Decimal("0.01")):
            return int(saldo * U)
    except InvalidOperation:
        pass
    raise argparse.ArgumentTypeError(
        "Indica un saldo positivo de hasta 50 USDC con máximo dos decimales"
    )


def leer_precio(valor):
    try:
        return centimos(valor)
    except (InvalidOperation, ValueError, OverflowError) as exc:
        raise argparse.ArgumentTypeError(
            "Indica un precio positivo en múltiplos de 0,01"
        ) from exc


def main():
    ap = argparse.ArgumentParser(
        description=__doc__,
        epilog="Sin modo explícito, consulta el mejor precio de venta público.",
    )
    modo = ap.add_mutually_exclusive_group()
    modo.add_argument(
        "--precio", type=leer_precio, metavar="USDC", help="Evaluar un precio sin red"
    )
    modo.add_argument(
        "--seguir", action="store_true", help="Simular cada minuto y guardar la cuenta"
    )
    modo.add_argument(
        "--descargar", action="store_true", help="Preparar el histórico de velas y cruces"
    )
    modo.add_argument(
        "--historico",
        action="store_true",
        help="Reproducir del 1 de enero al 27 de diciembre de 2026",
    )
    ap.add_argument(
        "--saldo",
        type=leer_saldo,
        default=MINIMO,
        metavar="USDC",
        help="Saldo ficticio inicial (por defecto 5)",
    )
    ap.add_argument("--cuenta", type=Path, help="Archivo SQLite de --seguir")
    ap.add_argument(
        "--minutos", type=int, help="Duración de --seguir (0 o sin límite hasta Ctrl+C)"
    )
    ap.add_argument("--salida", type=Path, help="Carpeta para los resultados de --historico")
    args = ap.parse_args()
    if not args.seguir and (args.minutos is not None or args.cuenta):
        ap.error("--minutos y --cuenta requieren --seguir")
    if args.minutos is not None and args.minutos < 0:
        ap.error("--minutos debe ser un entero no negativo")
    if args.salida and not args.historico:
        ap.error("--salida requiere --historico")

    try:
        if args.historico:
            carpeta = args.salida or DATOS / f"historico-{args.saldo / U:.2f}"
            imprimir(historico(args.saldo, carpeta))
        elif args.descargar:
            descargar()
        elif args.seguir:
            seguir(args.cuenta or cuenta_predeterminada(), args.saldo, args.minutos or 0)
        elif args.precio is not None:
            imprimir(dict(saldo_usdc=args.saldo / U, **presupuesto(args.precio, args.saldo)))
        else:
            imprimir(cotizacion(args.saldo))
    except KeyboardInterrupt:
        print("Proceso detenido.")
    except ImportError as exc:
        ap.exit(
            1,
            f"{exc}. Instala las dependencias con python -m pip install -r requirements.txt\n",
        )
    except (OSError, ValueError, sqlite3.Error, zipfile.BadZipFile, InvalidOperation) as exc:
        ap.exit(1, f"BDT · {exc}\n")


if __name__ == "__main__":
    main()
