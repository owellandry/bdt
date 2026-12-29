import csv
import itertools

import numpy as np

from grid import BASE, ROOT, STRESS, dataset, engine

TRAIN = 366 * 1440
CUT = (366 + 365) * 1440


def evaluate(a, rule, slip):
    daily, dd, sold, _, _, busy = engine(a, *rule, slip=slip)
    end = daily[-1, 1] / 1000 - 1
    return [end, dd, sold, busy]


def tune(a):
    rows = []
    for rule in itertools.product(
        [0.004, 0.008, 0.015, 0.03, 0.05],
        [0.0, 0.001, 0.003, 0.006],
        [0.0015, 0.003, 0.006, 0.012],
        [0, 1, 2, 3],
    ):
        vals = [
            evaluate(period, rule, slip)
            for period in (a[:TRAIN], a[TRAIN:CUT], a[:CUT])
            for slip in (BASE, STRESS)
        ]
        gains = [r[0] for r in vals]
        risk = max(r[1] for r in vals)
        activity = min(r[2] for r in vals)
        score = (
            min(gains) + np.mean(gains) - 0.6 * risk - 0.05 * max(r[3] for r in vals)
        )
        rows.append(
            [*rule, activity, risk, min(gains), score, *[x for r in vals for x in r]]
        )
    rows.sort(key=lambda r: r[7], reverse=True)
    with (ROOT / "ajuste.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(
            [
                "paso",
                "rebote",
                "objetivo",
                "filtro",
                "min_ventas",
                "max_caida",
                "peor",
                "puntos",
                *[
                    f"{y}_{m}_{v}"
                    for y in ["2024", "2025", "ambos"]
                    for m in ["normal", "estres"]
                    for v in ["retorno", "caida", "ventas", "saturacion"]
                ],
            ]
        )
        w.writerows(rows)
    for group in (rows, [r for r in rows if r[4] >= 30 and r[1] > 0]):
        print(len(group), "positivas", sum(r[6] > 0 for r in group))
        for row in group[:3]:
            print(
                [round(float(x), 5) for x in row[:8]],
                [round(float(x), 4) for x in row[8::4]],
                flush=True,
            )


if __name__ == "__main__":
    tune(dataset()[:CUT])
