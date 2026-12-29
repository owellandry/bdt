"""Segunda fase de ajuste. Solo permite usar 2024 y 2025."""

import csv
from itertools import product

import numpy as np

from ajustar_grid import CUT, TRAIN
from grid import BASE, ROOT, STRESS, dataset, engine


def assess(a, r, s, lag):
    days, dd, sold, _, _, busy = engine(a, *r, slip=s, lag=lag)
    # Cambios a 90 días observados cada 30 días, con inventario arrastrado.
    values = np.concatenate((np.array([1000.0]), days[:, 1]))
    windows = values[90::30] / values[:-90:30] - 1
    return days[-1, 1] / 1000 - 1, dd, sold, busy, min(windows), np.mean(windows > 0)


def screen(data):
    assert len(data) == CUT
    result = []
    for r in product(
        [0.004, 0.008, 0.015, 0.03],
        [0.001, 0.003, 0.006],
        [0.003, 0.006, 0.012, 0.018],
        [3],
        [0.0, 0.003, 0.01, 0.025],
    ):
        tests = [
            assess(period, r, s, lag)
            for period in (data[:TRAIN], data[TRAIN:], data)
            for s, lag in ((BASE, 1), (STRESS, 2))
        ]
        gain, dd, sold, busy, quarter, win = np.array(tests).T
        score = (
            gain.min()
            + gain.mean()
            + 0.4 * quarter.min()
            - 0.6 * dd.max()
            - 0.1 * busy.max()
            + 0.04 * win.mean()
        )
        result.append(
            [
                *r,
                score,
                gain.min(),
                dd.max(),
                sold.min(),
                busy.max(),
                quarter.min(),
                win.mean(),
                *gain,
            ]
        )
    result.sort(key=lambda row: row[5], reverse=True)
    with (ROOT / "robustez.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(
            [
                "paso",
                "rebote",
                "meta",
                "filtro",
                "extra_por_nivel",
                "puntos",
                "retorno_min",
                "caida_max",
                "ventas_min",
                "saturacion_max",
                "peor_90d",
                "fraccion_90d_positivos",
                "2024",
                "2024_estres",
                "2025",
                "2025_estres",
                "ambos",
                "ambos_estres",
            ]
        )
        w.writerows(result)
    allowed = [
        row
        for row in result
        if row[6] > 0 and row[7] <= 0.10 and row[8] >= 30 and row[9] < 0.2
    ]
    print("aceptadas", len(allowed))
    for row in allowed[:5]:
        print([round(float(x), 4) for x in row])
    stable = [row for row in allowed if row[10] > 0]
    if stable:
        print("Mejor puntuación con ventanas positivas", stable[0][:5])
    return allowed


if __name__ == "__main__":
    screen(dataset()[:CUT])
