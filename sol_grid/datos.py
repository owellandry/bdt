"""Descarga y valida archivos públicos SOLUSDC spot. Solo solicitudes GET."""

import concurrent.futures as cf
import csv
import hashlib
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import requests

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "datos"
BASE = "https://data.binance.vision/data/spot/"


def download(tag):
    freq = "monthly" if len(tag) == 7 else "daily"
    name = f"SOLUSDC-1m-{tag}.zip"
    url = BASE + f"{freq}/klines/SOLUSDC/1m/" + name
    path = DATA / name
    check = DATA / (name + ".CHECKSUM")
    for attempt in range(3):
        try:
            with requests.Session() as session:

                def get(u):
                    r = session.get(u, timeout=25)
                    r.raise_for_status()
                    return r.content

                expected = (
                    (check.read_bytes() if check.exists() else get(url + ".CHECKSUM"))
                    .decode()
                    .split()[0]
                )
                content = path.read_bytes() if path.exists() else get(url)
                if hashlib.sha256(content).hexdigest() != expected:
                    content = get(url)
                    if hashlib.sha256(content).hexdigest() != expected:
                        raise ValueError("checksum inválido")
                if not path.exists() or path.read_bytes() != content:
                    path.write_bytes(content)
                if not check.exists():
                    check.write_text(expected + "  " + name)
                return (tag, url, expected, len(content))
        except (ValueError, requests.RequestException) as exc:
            if attempt == 2:
                print(tag, exc, flush=True)
                return None
            time.sleep(1 + attempt)


def load(path):
    with zipfile.ZipFile(path) as z:
        with z.open(path.stem + ".csv") as file:
            a = np.loadtxt(file, delimiter=",", usecols=(0, 1, 2, 3, 4, 5, 8))
    a[:, 0] //= 1e6 if a[0, 0] > 1e15 else 1e3
    return a


def main():
    DATA.mkdir(exist_ok=True)
    tags = [
        f"{y}-{m:02}"
        for y in (2024, 2025, 2026)
        for m in range(1, 13)
        if (y, m) < (2026, 12)
    ]
    tags.extend(f"2026-12-{d:02}" for d in range(1, 28))
    with cf.ThreadPoolExecutor(5) as pool:
        rows = list(pool.map(download, tags))
    with (ROOT / "fuentes.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["fecha", "url", "sha256", "bytes"])
        w.writerows(r for r in rows if r)
    if not all(rows):
        raise SystemExit("Hay archivos incompletos")
    a = np.concatenate([load(DATA / f"SOLUSDC-1m-{tag}.zip") for tag in tags])
    dt = np.diff(a[:, 0])
    print(
        "filas",
        len(a),
        "faltan",
        sum(dt // 60 - 1),
        "intervalo mayor",
        dt.max(),
        flush=True,
    )
    for i in np.where(dt != 60)[0][:10]:
        print(datetime.fromtimestamp(a[i, 0], timezone.utc), dt[i])
    if not (
        np.all(dt > 0)
        and np.isfinite(a).all()
        and (a[:, 1:5] > 0).all()
        and (a[:, 2] >= a[:, 1:5].max(axis=1)).all()
        and (a[:, 3] <= a[:, 1:5].min(axis=1)).all()
    ):
        raise ValueError("Datos inválidos")
    np.save(ROOT / "minutos.npy", a)


if __name__ == "__main__":
    main()
