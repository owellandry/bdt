"""Comparación solo en sesiones anteriores. No selecciona por el porcentaje de ventas verdes."""

import csv
import itertools
import statistics
import sys
from pathlib import Path

from limite import Rule, frames, simulate
from mercado import cargar


def score(groups, rule):
    sims = [simulate(group, rule, s) for group in groups for s in (False, True)]
    scores = [b.equity - 1 for b in sims]
    counts = [len(b.closed) for b in sims]
    coverage = sum(c >= 2 for c in counts)
    worst = min(scores)
    dd = max(b.dd for b in sims)
    avg = statistics.mean(scores)
    return [
        coverage,
        sum(counts),
        sum(x > 0 for x in scores),
        worst,
        avg,
        dd,
        avg + 0.5 * worst - 0.25 * dd,
        *scores,
    ]


def compare(groups):
    for vals in itertools.product(
        ["impulso", "retroceso", "rebote"],
        [0.01, 0.03, 0.06],
        [3, 6, 10],
        [0.005, 0.02, 0.05],
        [5, 20],
    ):
        rule = Rule(*vals)
        yield [*rule, *score(groups, rule)]


if __name__ == "__main__":
    paths = sys.argv[1:] or ["sesion1.gz", "sesion2.gz", "sinvpn.gz"]
    groups = [list(frames(cargar(p))) for p in paths]
    rows = list(compare(groups))
    n = 2 * len(groups)
    active = [r for r in rows if r[5] == n]
    if not active:
        active = [r for r in rows if r[5] == max(x[5] for x in rows)]
    print(
        "Con actividad suficiente",
        sum(r[5] == n for r in rows),
        "positivas en todos los escenarios",
        sum(r[7] == n for r in rows),
    )
    print("Candidata exploratoria", max(active, key=lambda r: r[11]))
    with Path("comparacion_v3.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(
            [
                *Rule._fields,
                "escenarios_con_2_ventas",
                "ventas",
                "positivos",
                "peor",
                "media",
                "caida_max",
                "puntos",
                *[p + s for p in paths for s in ("", "_estres")],
            ]
        )
        w.writerows(rows)
