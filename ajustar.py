"""Ajustar solo con la primera sesión. Las reglas de control quedan intactas."""

import csv
import itertools
import sys
from pathlib import Path

from eventos import read
from laboratorio import metrics
from motor import Rule, run


def search(events):
    start = events[0].t
    width = (events[-1].t - start) / 3
    parts = [
        [e for e in events if min(2, int((e.t - start) / width)) == i] for i in range(3)
    ]
    for rule in map(
        lambda x: Rule(*x),
        itertools.product(
            [6, 15], [-0.04, -0.01, 0.01, 0.04], [2, 5, 8], [0.005, 0.03], [8, 20]
        ),
    ):
        runs = [run(part, rule, stress) for stress in [False, True] for part in parts]
        scores = [b.cash - 1 for b in runs]
        n = sum(metrics(b)[0] for b in runs[:3])
        pending = sum(metrics(b)[2] for b in runs)
        yield rule, n, pending, min(scores), sum(scores) / 6, scores


if __name__ == "__main__":
    path = Path(sys.argv[1])
    rows = list(search(list(read(path))))
    with path.with_suffix(".variantes.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(
            [
                *Rule._fields,
                "cierres_normales",
                "pendientes",
                "peor",
                "media",
                "normal1",
                "normal2",
                "normal3",
                "estres1",
                "estres2",
                "estres3",
            ]
        )
        for r, n, p, m, a, v in rows:
            w.writerow([*r, n, p, m, a, *v])
    active = [x for x in rows if x[1] >= 10]
    eligible = [x for x in active if x[2] == 0 and x[3] > 0]
    print(
        "Variantes",
        len(rows),
        "con 10 cierres",
        len(active),
        "positivas en 6 pruebas sin pendientes",
        len(eligible),
    )
    if active:
        print("Exploratoria", max(active, key=lambda x: (x[3], x[4])))
