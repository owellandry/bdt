"""SOL/USDC de papel. Sin credenciales ni acceso a órdenes."""

import argparse
import json
import sqlite3
import time
from dataclasses import asdict
from decimal import Decimal, InvalidOperation
from pathlib import Path

from v5.motor import ESPERA, nuevo_rango, precio_limite
from v5.papel import publico, utc_iso

from .motor import ACTIVA, Cuenta, U, centimos, presupuesto


def filtros():
    info = publico("exchangeInfo", symbol="SOLUSDC")["symbols"][0]
    f = {row["filterType"]: row for row in info["filters"]}
    if (
        info["symbol"] != "SOLUSDC"
        or info["status"] != "TRADING"
        or Decimal(f["LOT_SIZE"]["stepSize"]) != Decimal("0.001")
        or Decimal(f["LOT_SIZE"]["minQty"]) > Decimal("0.001")
        or Decimal(f["PRICE_FILTER"]["tickSize"]) != Decimal("0.01")
        or Decimal(f["NOTIONAL"]["minNotional"]) != 5
    ):
        raise ValueError("El par o sus mínimos cambiaron. Revisa el modelo.")


def cotizacion(capital):
    filtros()
    libro = publico("ticker/bookTicker", symbol="SOLUSDC")
    ask = centimos(libro["askPrice"])
    return dict(
        modo="Consulta de papel, sin ejecución",
        utc=utc_iso(int(time.time() * 1000)),
        saldo_usdc=capital / U,
        bid=float(libro["bidPrice"]),
        ask=ask / 100,
        **presupuesto(ask, capital),
    )


def ventana(t):
    # Señal cerrada en t-1 y marca al cierre de t. La vela de t no interviene en el precio.
    fin = (t + 1) * 60000
    rows = publico(
        "klines", symbol="SOLUSDC", interval="1m", endTime=fin - 1, limit=1000
    )
    if len(rows) != 1000 or any(
        x[0] != fin - (1000 - i) * 60000 or x[6] != x[0] + 59999
        for i, x in enumerate(rows)
    ):
        raise ValueError("Faltan velas cerradas")
    rango = 0.002
    prev = float(rows[0][4])
    for row in rows[1:-1]:
        h, l, c = map(float, row[2:5])
        if not 0 < l <= c <= h:
            raise ValueError("Vela inválida")
        rango = nuevo_rango(rango, h, l, c, prev)
        prev = c
    bid = (
        precio_limite(prev, float(rows[-242][4]), rango, ACTIVA)
        if float(rows[-2][5]) > 0
        else 0
    )
    return round(100 * bid), centimos(rows[-1][4])


def cruces(t):
    inicio = t * 60000 + ESPERA * 1000
    fin = (t + 1) * 60000
    parametros = {"startTime": inicio, "endTime": fin - 1}
    venta = compra = primera = 0
    ultimo = -1
    while True:
        filas = publico("aggTrades", symbol="SOLUSDC", limit=1000, **parametros)
        for x in filas:
            if x["T"] >= fin:
                return venta, compra, primera
            if x["a"] <= ultimo or x["T"] < inicio:
                raise ValueError("Operaciones fuera de secuencia")
            ultimo = x["a"]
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


def seguir(path, capital, minutos=0):
    filtros()
    db = sqlite3.connect(path)
    try:
        with db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS micro (id INTEGER PRIMARY KEY, estado TEXT)"
            )
            db.execute(
                "CREATE TABLE IF NOT EXISTS minutos (utc INTEGER PRIMARY KEY, detalle TEXT)"
            )
            db.execute(
                "INSERT OR IGNORE INTO micro VALUES(1,?)",
                (json.dumps(asdict(Cuenta(capital, capital))),),
            )

        def estado():
            c = Cuenta(
                **json.loads(
                    db.execute("SELECT estado FROM micro WHERE id=1").fetchone()[0]
                )
            )
            if c.inicial != capital:
                raise ValueError(
                    "Esa cuenta tiene otro saldo inicial. Indica su capital original o elige otro archivo."
                )
            return c

        c = estado()
        print(
            f"Papel · {c.caja / U:.8f} USDC en caja. Solo se observarán minutos completos. Ctrl+C para salir.",
            flush=True,
        )
        siguiente = int(time.time() // 60) + 1
        fin = siguiente + minutos
        while not minutos or siguiente < fin:
            time.sleep(max(0, (siguiente + 1) * 60 + 3 - time.time()))
            t = int(time.time() // 60) - 1
            if t < siguiente:
                continue
            siguiente = t + 1
            try:
                if t % 60 == 0:
                    filtros()
                bid, marca = ventana(t)
                datos = cruces(t) if bid or c.coste else (0, 0, 0)
            except (OSError, json.JSONDecodeError) as e:
                print("Minuto sin datos, se omite", e, flush=True)
                continue
            with db:
                db.execute("BEGIN IMMEDIATE")
                c = estado()
                if t <= c.ultimo:
                    continue
                plan = (
                    presupuesto(bid, c.disponible())
                    if bid and not c.coste and t >= c.desde
                    else None
                )
                evento = c.minuto(t, bid, *datos)
                registro = dict(
                    utc=utc_iso(t * 60000),
                    propuesta=plan,
                    evento=evento,
                    **c.resumen(marca),
                )
                db.execute("INSERT INTO minutos VALUES(?,?)", (t, json.dumps(registro)))
                db.execute(
                    "UPDATE micro SET estado=? WHERE id=1", (json.dumps(asdict(c)),)
                )
            imprimir(registro)
    finally:
        db.close()


def leer_saldo(valor):
    try:
        return Decimal(valor)
    except InvalidOperation as exc:
        raise argparse.ArgumentTypeError("El saldo debe ser un número en USDC") from exc


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    grupo = ap.add_mutually_exclusive_group()
    grupo.add_argument(
        "--historico", action="store_true", help="Reproducir enero a diciembre de 2026"
    )
    grupo.add_argument(
        "--seguir", action="store_true", help="Seguir cada minuto y conservar la cuenta"
    )
    ap.add_argument(
        "--minutos", type=int, default=0, help="Duración de --seguir. 0 hasta Ctrl+C"
    )
    ap.add_argument(
        "--saldo",
        type=leer_saldo,
        default=Decimal(5),
        help="USDC ficticios iniciales, por defecto 5",
    )
    ap.add_argument("--cuenta", type=Path, default=Path("papel_v6.sqlite"))
    ap.add_argument("--salida", type=Path, help="Carpeta para la simulación histórica")
    args = ap.parse_args()
    if args.minutos < 0 or (args.minutos and not args.seguir):
        ap.error("Usa --minutos con --seguir e indica una duración positiva")
    if (
        not args.saldo.is_finite()
        or not 0 < args.saldo <= 50
        or args.saldo * 100 != int(args.saldo * 100)
    ):
        ap.error(
            "Indica un saldo ficticio positivo hasta 50 USDC con máximo dos decimales"
        )
    capital = int(U * args.saldo)
    if args.historico:
        from .historico import ejecutar

        imprimir(
            ejecutar(capital, args.salida or Path("datos") / f"v6-{args.saldo:.2f}")
        )
    elif args.seguir:
        try:
            seguir(args.cuenta, capital, args.minutos)
        except KeyboardInterrupt:
            print("Simulación detenida. Cuenta guardada.")
    else:
        imprimir(cotizacion(capital))


if __name__ == "__main__":
    main()
