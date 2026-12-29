"""Datos públicos SOLUSDC. Validación de los archivos y liquidez por lado."""

import argparse
import csv
import hashlib
import time
import os
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.request import urlopen

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
HERE = ROOT / "v5"
DATA = ROOT / "datos"
CUT = 731 * 1440
BARS = 1092 * 1440
T0 = 1704067200
ANT = 1633046400
NANT = 335 * 1440


def archivo(row):
    tag, url, sha, size = row
    if not url.startswith("https://data.binance.vision/data/spot/") or not url.endswith(
        tag + ".zip"
    ):
        raise ValueError("Origen incorrecto")
    path = DATA / url.split("/")[-1]
    for intento in range(3):
        try:
            if path.exists():
                data = path.read_bytes()
            else:
                with urlopen(url, timeout=100) as resp:
                    data = resp.read()
            if len(data) != int(size) or hashlib.sha256(data).hexdigest() != sha:
                raise ValueError(
                    f"Archivo inválido {path}. Revísalo antes de continuar."
                )
            if not path.exists():
                tmp = path.with_suffix(f".{os.getpid()}.part")
                tmp.write_bytes(data)
                tmp.replace(path)
            return path
        except OSError:
            if intento == 2:
                raise
            time.sleep(2**intento)


def fuentes(manifiesto):
    DATA.mkdir(exist_ok=True)
    with manifiesto.open() as f:
        rows = list(csv.reader(f))[1:]
    with ThreadPoolExecutor(4) as pool:
        paths = list(pool.map(archivo, rows))
    return paths


def validar(a, n=BARS, inicio=T0):
    if (
        a.shape != (n, 7)
        or a[0, 0] != inicio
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


def velas(anterior=False):
    rows = []
    for p in fuentes(HERE / "anterior.csv" if anterior else ROOT / "fuentes.csv"):
        with zipfile.ZipFile(p) as z, z.open(p.stem + ".csv") as f:
            a = np.loadtxt(f, delimiter=",", usecols=(0, 1, 2, 3, 4, 5, 8))
        a[:, 0] //= 1e6 if a[0, 0] > 1e15 else 1e3
        rows.append(a)
    a = np.concatenate(rows)
    if anterior:
        validar(a, NANT, ANT)
        np.save(DATA / "anterior.npy", a)
    else:
        validar(a)
        np.save(ROOT / "minutos.npy", a)
    print(len(a), "velas de un minuto validadas")


def resumir(path, espera, begin, n):
    import pandas as pd

    # Conservar extremos con una sola contrapartida >= 1 SOL. No sumar volumen
    # de transacciones que podrían corresponder a otros precios.
    sell, buy, first = np.full(n, np.inf), np.zeros(n), np.zeros(n)
    count, prev, last_ts = 0, None, 0
    # Diciembre de 2021 también contiene una copia idéntica en un subdirectorio.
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
            eligible = (q >= 1.0) & ((t % 60000000) >= espera * 1000000)
            sel = eligible & m  # Comprador maker: el agresor vende
            np.minimum.at(sell, ix[sel], p[sel])
            np.maximum.at(buy, ix[eligible & ~m], p[eligible & ~m])
            unique, where = np.unique(ix[sel], return_index=True)
            todo = first[unique] == 0
            first[unique[todo]] = p[sel][where[todo]]
    return sell, buy, first, count


def agregadas(espera, anterior=False):
    if anterior:
        a = np.load(DATA / "anterior.npy", mmap_mode="r")
        validar(a, NANT, ANT)
    else:
        a = np.load(ROOT / "minutos.npy", mmap_mode="r")
        validar(a)
        a = a[CUT:]
    n = len(a)
    out = np.zeros((n, 3))
    out[:, 0] = np.inf
    total = 0
    paths = fuentes(
        HERE / ("agregados_anteriores.csv" if anterior else "agregados.csv")
    )
    with ThreadPoolExecutor(3) as pool:
        for lo, hi, px, cnt in pool.map(
            lambda p: resumir(p, espera, int(a[0, 0]), n), paths
        ):
            np.minimum(out[:, 0], lo, out=out[:, 0])
            np.maximum(out[:, 1], hi, out=out[:, 1])
            mask = (px > 0) & (out[:, 2] == 0)
            out[mask, 2] = px[mask]
            total += cnt
    invalidas = np.zeros(n, dtype=bool)
    for x in out.T:
        valid = np.isfinite(x) & (x > 0)
        invalidas |= valid & (
            (x < a[:, 3] - 1e-8) | (x > a[:, 2] + 1e-8) | (a[:, 5] < 1.0)
        )
    if np.any(invalidas):
        if not anterior:
            raise ValueError("Operaciones incoherentes con la vela")
        # No inferir cruces en minutos discordantes. Conservar reloj y posición.
        out[invalidas] = (np.inf, 0.0, 0.0)
        print(
            "Minutos históricos sin ejecuciones por discrepancia", int(invalidas.sum())
        )
    prefijo = "anterior" if anterior else "cruces"
    np.save(DATA / f"{prefijo}_{espera}s.npy", out)
    print(
        total,
        "operaciones agregadas. Minutos con venta agresora >= 1 SOL",
        int(sum(out[:, 2] > 0)),
    )


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--anterior", action="store_true")
    ap.add_argument("--agregados", action="store_true")
    ap.add_argument("--espera", type=int, default=2, choices=range(60))
    args = ap.parse_args()
    if args.agregados:
        agregadas(args.espera, args.anterior)
    else:
        velas(args.anterior)
