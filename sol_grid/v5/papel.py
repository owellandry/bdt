"""Seguimiento local SOL/USDC, sin credenciales, exclusivamente de papel."""

import argparse
import csv
import json
import math
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen

from .motor import (
    INICIAL,
    MARGEN,
    COMISION,
    ESPERA,
    nuevo_rango,
    oferta,
    objetivo,
    liquidar,
)
from .perfiles import PERFILES

API = "https://data-api.binance.vision/api/v3/"
WS = "wss://data-stream.binance.vision/ws/solusdc@aggTrade"
MINUTO = 60000


def ms():
    return time.time_ns() // 1000000


def a_minuto(utc):
    return int(
        datetime.strptime(utc, "%Y-%m-%d %H:%M")
        .replace(tzinfo=timezone.utc)
        .timestamp()
        / 60
    )


def publico(recurso, **params):
    with urlopen(API + recurso + "?" + urlencode(params), timeout=10) as r:
        return json.load(r)


def comprobar_mercado():
    info = publico("exchangeInfo", symbol="SOLUSDC")["symbols"][0]
    f = {d["filterType"]: d for d in info["filters"]}
    if (
        info["status"] != "TRADING"
        or info["symbol"] != "SOLUSDC"
        or float(f["PRICE_FILTER"]["tickSize"]) != 0.01
        or float(f["LOT_SIZE"]["stepSize"]) != 0.001
        or float(f["LOT_SIZE"]["minQty"]) > 0.001
        or float(f["NOTIONAL"]["minNotional"]) > 5.0
    ):
        raise ValueError(
            "Mercado o filtros distintos de los modelados. Revisar antes de simular."
        )


def armar(minuto, s):
    # Las velas no generan fills. Solo preparan el límite del minuto actual.
    fin = minuto * MINUTO
    rows = publico(
        "klines", symbol="SOLUSDC", interval="1m", endTime=fin - 1, limit=1000
    )
    if len(rows) != 1000:
        raise ValueError("Faltan datos de calentamiento")
    rango = 0.002
    prev = float(rows[0][4])
    for j, row in enumerate(rows):
        if row[0] != fin - (1000 - j) * MINUTO or row[6] != row[0] + MINUTO - 1:
            raise ValueError("Velas en desorden o incompletas")
        h, l, c = map(float, row[2:5])
        if not (0 < l <= c <= h and math.isfinite(h)):
            raise ValueError("Vela inválida")
        if j:
            rango = nuevo_rango(rango, h, l, c, prev)
        prev = c
    if float(rows[-1][5]) <= 0:
        return 0.0, 0.0
    return oferta(
        prev,
        float(rows[-241][4]),
        rango,
        PERFILES[s["perfil"]],
        s["efectivo"],
        COMISION,
    )


def leer(folder, nombre):
    with (folder / nombre).open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def inicial(perfil, folder):
    s = dict(
        perfil=perfil,
        regla=PERFILES[perfil]._asdict(),
        efectivo=INICIAL,
        realizado=0.0,
        abiertas=[],
        ventas=0,
        desde=0,
        ultimo_id=-1,
        ultimo_ms=0,
        precio=None,
        origen="nueva",
        comision=COMISION,
        margen=MARGEN,
        version=1,
    )
    if folder:
        d = leer(folder, "diario.csv")[-1]
        s.update(
            origen=str(folder),
            efectivo=float(d["efectivo"]),
            realizado=float(d["neto_cerrado"]),
            ventas=int(float(d["ventas"])),
            ultimo_ms=(a_minuto(d["utc"]) + 1) * MINUTO - 1,
            precio=float(d["sol_usdc"]),
        )
        for row in leer(folder, "abiertas.csv"):
            lote = dict(
                entrada=a_minuto(row["entrada_utc"]),
                q=float(row["sol"]),
                precio=float(row["precio_compra"]),
                coste=float(row["coste_total"]),
                meta=float(row["limite"]),
                heredada=True,
            )
            if (
                not 0 < lote["q"]
                or lote["entrada"] > a_minuto(d["utc"])
                or not lote["meta"] > 0
                or not math.isclose(
                    lote["q"] * lote["precio"] * (1 + COMISION),
                    lote["coste"],
                    abs_tol=1e-6,
                )
            ):
                raise ValueError("Revisar posición V4")
            s["abiertas"].append(lote)
        cartera = s["efectivo"] + sum(p["q"] for p in s["abiertas"]) * s["precio"] * (
            1 - MARGEN
        ) * (1 - COMISION)
        if (
            len(s["abiertas"]) != float(d["abiertas"])
            or abs(cartera - float(d["patrimonio"])) > 1e-5
        ):
            raise ValueError("El inventario no cuadra con el cierre de V4")
    return s


def guardar(db, s, tipo, detalle):
    total = s["efectivo"] + sum(x["coste"] for x in s["abiertas"])
    if s["efectivo"] < 0 or not math.isclose(
        total, INICIAL + s["realizado"], abs_tol=0.00001, rel_tol=0
    ):
        raise ArithmeticError("Cuenta descuadrada")
    db.execute(
        "INSERT OR REPLACE INTO estado VALUES (1,?)", (json.dumps(s, allow_nan=False),)
    )
    db.execute(
        "INSERT INTO eventos VALUES (?,?,?)",
        (ms(), tipo, json.dumps(detalle, allow_nan=False)),
    )


def leer_estado(db):
    s = json.loads(db.execute("SELECT json FROM estado WHERE id=1").fetchone()[0])
    if (
        s["regla"] != PERFILES[s["perfil"]]._asdict()
        or s["margen"] != MARGEN
        or s["comision"] != COMISION
        or s["version"] != 1
    ):
        raise ValueError("El perfil guardado no coincide con esta versión")
    return s


def mostrar(s):
    inventario = sum(x["q"] for x in s["abiertas"])
    valor = s["efectivo"] + inventario * liquidar(s["precio"] or 0.0, MARGEN) * (
        1 - COMISION
    )
    print(
        json.dumps(
            dict(
                **s,
                patrimonio_estimado=round(valor, 5),
                latente=round(valor - INICIAL - s["realizado"], 5),
            ),
            ensure_ascii=False,
            indent=2,
        ),
        flush=True,
    )


def procesar(s, e, limite, solo_ventas):
    """No hay reejecución de minutos sin conexión ni uso de máximos futuros."""
    now = e["T"] // MINUTO
    precio = float(e["p"])
    volumen = float(e["q"])
    if not (
        precio > 0 and math.isfinite(precio) and volumen >= 1 and math.isfinite(volumen)
    ):
        return None
    if (
        e["T"] % MINUTO < ESPERA * 1000
        or e["a"] <= s["ultimo_id"]
        or e["T"] <= s["ultimo_ms"]
    ):
        return None
    r = PERFILES[s["perfil"]]
    if s["abiertas"]:
        for pos in sorted(s["abiertas"], key=lambda p: p["entrada"]):
            if now <= pos["entrada"] or volumen < pos["q"]:
                continue
            vence = r.minutos > 0 and now - pos["entrada"] >= r.minutos
            if vence and e["m"]:
                venta = liquidar(precio, MARGEN)
            elif not vence and not e["m"] and precio >= pos["meta"] * (1 + MARGEN):
                venta = pos["meta"]
            else:
                continue
            if venta * pos["q"] < 5.0:
                continue
            neto = venta * pos["q"] * (1 - COMISION)
            pnl = neto - pos["coste"]
            s["efectivo"] += neto
            s["realizado"] += pnl
            s["ventas"] += 1
            s["desde"] = now + (30 if pnl > 0 else 240)
            s["abiertas"].remove(pos)
            return "venta", dict(
                **pos,
                precio_salida=venta,
                neto=pnl,
                motivo="plazo" if vence else "objetivo",
            )
    elif not solo_ventas and now >= s["desde"] and limite is not None:
        bid, qty = limite
        if qty > 0 and e["m"] and precio <= bid * (1 - MARGEN):
            coste = bid * qty * (1 + COMISION)
            pos = dict(
                entrada=now,
                q=qty,
                precio=bid,
                coste=coste,
                meta=objetivo(bid, r.beneficio, COMISION),
                heredada=False,
            )
            s["efectivo"] -= coste
            s["abiertas"].append(pos)
            return "compra", pos
    return None


def seguir(db, solo_ventas):
    from websockets.sync.client import connect
    from websockets.exceptions import WebSocketException

    intervalo = 1
    while True:
        try:
            comprobar_mercado()
            with connect(WS, open_timeout=15, close_timeout=3) as ws:
                inicio = ms()
                anterior = -1
                limite = None
                listo = inicio
                print(
                    "SIMULACIÓN SOLUSDC · conectado. Ctrl+C guarda el último estado confirmado.",
                    flush=True,
                )
                while True:
                    e = json.loads(ws.recv(timeout=45))
                    if e["s"] != "SOLUSDC" or e["e"] != "aggTrade" or e["T"] < inicio:
                        continue
                    now = e["T"] // MINUTO
                    if not -500 <= ms() - e["T"] <= 3000:
                        raise TimeoutError("Dato desactualizado o reloj desincronizado")
                    if now < anterior:
                        continue
                    intervalo = 1
                    primera = now != anterior
                    if primera:
                        anterior = now
                        actual = leer_estado(db)
                        limite = None
                        if (
                            not solo_ventas
                            and not actual["abiertas"]
                            and now >= actual["desde"]
                        ):
                            limite = armar(now, actual)
                            listo = ms()
                            if listo - now * MINUTO > 10000:
                                limite = None
                    if ms() - e["T"] > 3000:
                        continue
                    with db:
                        db.execute("BEGIN IMMEDIATE")
                        s = leer_estado(db)
                        if e["T"] <= s["ultimo_ms"] or e["a"] <= s["ultimo_id"]:
                            continue
                        cambio = procesar(
                            s, e, limite if e["T"] >= listo else None, solo_ventas
                        )
                        if cambio or primera:
                            s.update(
                                ultimo_ms=e["T"], ultimo_id=e["a"], precio=float(e["p"])
                            )
                            tipo, datos = cambio or (
                                "observacion",
                                dict(limite=limite, solo_ventas=solo_ventas),
                            )
                            guardar(
                                db,
                                s,
                                tipo,
                                dict(
                                    **datos,
                                    trade=e["a"],
                                    utc_ms=e["T"],
                                    precio_mercado=s["precio"],
                                ),
                            )
                            print(
                                utc_iso(e["T"]),
                                tipo,
                                "efectivo",
                                round(s["efectivo"], 4),
                                "abiertas",
                                len(s["abiertas"]),
                                flush=True,
                            )
        except (OSError, WebSocketException, json.JSONDecodeError) as exc:
            print("En pausa. Sin ejecuciones retroactivas.", exc, flush=True)
            time.sleep(intervalo)
            intervalo = min(60, intervalo * 2)


def utc_iso(ts):
    return datetime.fromtimestamp(ts / 1000, timezone.utc).isoformat()


def importar_ejemplo(db, s):
    """Aplicar una sola vez el libro simulado, a partir del inventario del cierre de 2025."""
    carpeta = Path(__file__).resolve().parent / "resultados"
    resumen = next(r for r in leer(carpeta, "migracion.csv") if r["perfil"] == "activa")
    historico = [
        r for r in leer(carpeta, "migracion_operaciones.csv") if r["perfil"] == "activa"
    ]
    (heredada,) = s["abiertas"]
    for idx, row in enumerate(historico):
        if idx == 0:
            if a_minuto(row["entrada"]) != heredada["entrada"] or not math.isclose(
                float(row["coste"]), heredada["coste"]
            ):
                raise ValueError("Herencia de V4 incoherente")
            s["abiertas"].remove(heredada)
        else:
            s["efectivo"] -= float(row["coste"])
        neto = float(row["neto_o_marca"])
        s["efectivo"] += float(row["coste"]) + neto
        s["realizado"] += neto
        s["ventas"] += 1
        s["desde"] = a_minuto(row["salida"]) + (30 if neto > 0 else 240)
        if not math.isclose(s["efectivo"], float(row["efectivo"]), abs_tol=1e-6):
            raise ValueError("Saldo incompatible con el libro histórico")
        guardar(db, s, "operacion_historica", row)
    if int(resumen["pendientes"]) or not math.isclose(
        s["efectivo"], float(resumen["final_usdc"]), abs_tol=1e-6
    ):
        raise ValueError("Se necesita un corte histórico sin posiciones pendientes")
    s.update(
        origen="Simulación V4 hasta 2025 y V5 activa hasta 2026-12-27 UTC",
        ultimo_ms=a_minuto("2026-12-28 00:00") * MINUTO - 1,
        precio=None,
    )
    guardar(db, s, "fin_historico", resumen)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cuenta", type=Path, default=Path("papel_v5.sqlite"))
    p.add_argument("--crear", choices=PERFILES)
    p.add_argument(
        "--ejemplo",
        action="store_true",
        help="Construye la cuenta de la simulación activa sobre V4",
    )
    p.add_argument(
        "--desde-v4", type=Path, help="Importa diario.csv y abiertas.csv una sola vez"
    )
    p.add_argument("--solo-ventas", action="store_true")
    p.add_argument("--ver", action="store_true")
    a = p.parse_args()
    if a.ejemplo:
        if a.crear or a.desde_v4:
            p.error("El ejemplo ya incluye la migración de V4")
        a.crear = "activa"
        a.desde_v4 = Path(__file__).resolve().parents[1] / "ajuste"
    if a.desde_v4 and not a.crear:
        p.error("La importación solo existe al crear una copia")
    if a.crear:
        if a.cuenta.exists():
            p.error("La cuenta ya existe. Reanuda sin --crear")
        s = inicial(a.crear, a.desde_v4)
        if a.ejemplo:
            s["origen"] = "V4 · ajuste 2024–2025"
        a.cuenta.touch(exist_ok=False)
        with sqlite3.connect(a.cuenta) as db:
            db.execute("CREATE TABLE estado (id INTEGER PRIMARY KEY,json TEXT)")
            db.execute("CREATE TABLE eventos (ms INTEGER,tipo TEXT,detalle TEXT)")
            guardar(db, s, "inicio", s)
            if a.ejemplo:
                importar_ejemplo(db, s)
        db.close()
        mostrar(s)
        print(
            "Cuenta creada. Ejecuta de nuevo solo con --cuenta y su archivo para reanudar."
        )
        return
    if not a.cuenta.is_file():
        p.error(
            "Falta la cuenta. Para iniciar una sola vez usa --crear y el perfil elegido"
        )
    db = sqlite3.connect(a.cuenta.resolve().as_uri() + "?mode=rw", uri=True)
    try:
        mostrar(leer_estado(db))
        if not a.ver:
            seguir(db, a.solo_ventas)
    except KeyboardInterrupt:
        print("Seguimiento detenido.")
    finally:
        db.close()


if __name__ == "__main__":
    main()
