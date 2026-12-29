"""Puntúa sobre 2024–25. La segunda familia es exploratoria tras observar 2026."""

import argparse
import csv
import itertools
import json
import numpy as np

from .mercado import ROOT, HERE, CUT, validar
from .motor import Regla, INICIAL, COMISION, MARGEN, simular

OUT = HERE / "resultados"
VACIO = np.empty((0, 3))
YEAR = 366 * 1440


def guardar(path, rows):
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=rows[0].keys(), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def dd(serie, inicial):
    pico = np.maximum.accumulate(np.maximum(serie[:, 0], inicial))
    return 100 * (1 - np.min(serie[:, 1] / pico))


def ordenar(a, familia):
    # La función recibe solo el tramo de desarrollo. Se descarta el último año.
    if len(a) != CUT:
        raise ValueError("El ajuste admite exclusivamente 2024 y 2025")
    ranking = []
    if familia == "breve":
        malla = itertools.product(
            (0.0, 0.01, 0.02, 0.03),
            (0.006, 0.010, 0.015, 0.020),
            (3.0, 5.0),
            (0.006, 0.012, 0.018),
            (30, 90, 240),
        )
    else:
        malla = itertools.product(
            (0.02, 0.03, 0.04),
            (0.010, 0.015, 0.020),
            (3.0, 5.0),
            (0.006, 0.012, 0.018),
            (720, 1440, 4320),
        )
    for opc in malla:
        r = Regla(*opc)
        vals = []
        for margen, demora in [(MARGEN, 1), (0.001, 2)]:
            s, log = simular(a, r, margen, demora, COMISION, VACIO, CUT)
            y1 = s[YEAR - 1, 0]
            ret = 100 * (np.array([y1, s[-1, 0]]) / np.array([INICIAL, y1]) - 1)
            trimestral = (
                100
                * np.diff(np.r_[INICIAL, s[90 * 1440 - 1 :: 90 * 1440, 0]])
                / INICIAL
            )
            fast = np.sum(
                (log[:, 6] > 0) & (log[:, 1] >= 0) & (log[:, 1] - log[:, 0] <= 1440)
            )
            vals.append(
                [
                    ret[0],
                    ret[1],
                    dd(s, INICIAL),
                    len(log),
                    fast / max(len(log), 1),
                    min(trimestral),
                    np.mean(trimestral > 0),
                ]
            )
        v = np.array(vals)
        peor = v[:, :2].min()
        caida = v[:, 2].max()
        actividad = int(v[:, 3].min())
        rapido = v[:, 4].min()
        apta = peor > 0 and caida < 5 and actividad >= 40
        score = (
            peor
            + v[:, :2].mean() * 0.4
            - caida * 0.5
            + v[:, 5].min() * 0.25
            + 2 * rapido
            + v[:, 6].min()
        )
        ranking.append(
            dict(
                **r._asdict(),
                apta=bool(apta),
                puntos=score,
                peor_anio_pct=peor,
                dd_max_pct=caida,
                compras_min=actividad,
                exito24_min_pct=rapido * 100,
                normal_2024=v[0, 0],
                normal_2025=v[0, 1],
                estres_2024=v[1, 0],
                estres_2025=v[1, 1],
            )
        )
    ranking.sort(key=lambda x: (x["apta"], x["puntos"]), reverse=True)
    guardar(OUT / f"seleccion_{familia}.csv", ranking)
    if not ranking[0]["apta"]:
        raise ValueError("No hay candidata que supere los mínimos")
    if familia == "breve":
        aptas = [x for x in ranking if x["apta"]]
        for nombre, row in [
            ("activa", max(aptas, key=lambda x: x["compras_min"])),
            ("selectiva", max(aptas, key=lambda x: x["exito24_min_pct"])),
        ]:
            cfg = {k: row[k] for k in Regla._fields}
            (OUT / f"{nombre}.json").write_text(json.dumps(cfg, indent=2) + "\n")
    return Regla(*(ranking[0][k] for k in Regla._fields))


def ajustar(familia):
    a = np.load(ROOT / "minutos.npy", mmap_mode="r")
    validar(a)
    r = ordenar(a[:CUT], familia)
    print(r, flush=True)
    # La selección no cambia la configuración con la que una cuenta ya opera.
    (OUT / f"{familia}.json").write_text(json.dumps(r._asdict(), indent=2) + "\n")


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    ap = argparse.ArgumentParser()
    ap.add_argument("--familia", choices=("amplia", "breve", "ambas"), default="ambas")
    args = ap.parse_args()
    for nombre in ("amplia", "breve") if args.familia == "ambas" else (args.familia,):
        ajustar(nombre)
