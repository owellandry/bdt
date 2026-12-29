"""Cuenta ficticia persistente. Solicitudes GET públicas. Nunca envía órdenes."""

import argparse
import json
import time

import numpy as np
import requests

from grid import ROOT
from informe import analyze, date

API = "https://api.binance.com/api/v3/"


def closed_candles(start, end, get):
    rows = []
    while start < end:
        resp = get(
            "klines",
            {
                "symbol": "SOLUSDC",
                "interval": "1m",
                "startTime": start * 1000,
                "endTime": end * 1000 - 1,
                "limit": 1000,
            },
        )
        if not resp:
            raise ValueError("Faltan velas. No se simulan intervalos vacíos.")
        for x in resp:
            if x[0] // 1000 != start or x[6] >= end * 1000:
                raise ValueError("Vela solapada, abierta o faltante")
            rows.append([start, *map(float, x[1:6]), int(x[8])])
            start += 60
    return np.asarray(rows, dtype=float).reshape(-1, 7)


def update(folder, get, size=50.0):
    folder.mkdir(exist_ok=True, parents=True)
    path = folder / "cuenta.npy"
    end = int(get("time", {})["serverTime"] // 60000) * 60
    # La primera cuenta se calienta con 48 h. El motor prohíbe compras durante esas 48 h.
    old = np.load(path) if path.exists() else np.empty((0, 7))
    if len(old) and (np.diff(old[:, 0]) != 60).any():
        raise ValueError("Archivo con huecos")
    start = int(old[-1, 0]) + 60 if len(old) else end - 2880 * 60
    if start > end:
        raise ValueError("Reloj RPC anterior al archivo local")
    fresh = closed_candles(start, end, get)
    if len(fresh):
        if not np.isfinite(fresh).all() or (fresh[:, 1:5] <= 0).any():
            raise ValueError("Precios inválidos")
        a = np.concatenate([old, fresh])
        with (folder / "cuenta.tmp").open("wb") as f:
            np.save(f, a)
        (folder / "cuenta.tmp").replace(path)
    else:
        a = old
    info = analyze(a, detail=folder, size=size)
    state = {
        "tamano_lote": size,
        "ultima_vela_utc": date(a[-1, 0]),
        "inicio_tras_calentamiento": date(a[0, 0] + 2880 * 60),
        "precio": float(a[-1, 4]),
        **info,
    }
    (folder / "saldo.json").write_text(
        json.dumps(state, indent=2, default=float), encoding="utf-8"
    )
    print(
        state["ultima_vela_utc"],
        "UTC | SOL/USDC",
        state["precio"],
        "| patrimonio",
        round(info["patrimonio"], 2),
        "| abiertas",
        info["abiertas"],
        "| ventas",
        info["ventas"],
        flush=True,
    )
    return state


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--minutos",
        type=int,
        default=0,
        help="Duración del seguimiento. Por defecto actualiza una vez.",
    )
    parser.add_argument("--lote", type=int, choices=(25, 50), default=50)
    args = parser.parse_args()
    if args.minutos < 0:
        parser.error("Indica una duración positiva")
    with requests.Session() as session:

        def get(method, params):
            r = session.get(API + method, params=params, timeout=15)
            r.raise_for_status()
            return r.json()

        deadline = time.monotonic() + args.minutos * 60
        while True:
            try:
                update(
                    ROOT / ("papel" if args.lote == 50 else "papel25"),
                    get,
                    float(args.lote),
                )
            except (requests.RequestException, ValueError) as e:
                if time.monotonic() >= deadline:
                    raise
                print("Reintentando en el siguiente minuto", e, flush=True)
            left = deadline - time.monotonic()
            if left <= 0:
                break
            time.sleep(min(60, left))
