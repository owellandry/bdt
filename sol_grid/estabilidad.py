"""Análisis de sensibilidad sin reoptimizar sobre el periodo reservado."""

import numpy as np

from ajustar_grid import CUT
from grid import BASE, ROOT, STRESS, dataset, engine
from informe import RULE, date, save


def study(a):
    rows = []
    for period in (90, 180, 360):
        for i in range(CUT, len(a) - 1440 * period + 1, 7 * 1440):
            for label, slip, lag in [("normal", BASE, 1), ("estres", STRESS, 2)]:
                x = a[i : i + period * 1440]
                d, dd, sold, p, _, busy = engine(x, *RULE, slip=slip, lag=lag)
                rows.append(
                    [
                        date(x[0, 0]),
                        period,
                        label,
                        (d[-1, 1] / 1000 - 1) * 100,
                        dd * 100,
                        sold,
                        int(d[-1, 4]),
                        busy * 100,
                    ]
                )
    save(
        ROOT / "ventanas.csv",
        [
            "inicio",
            "dias",
            "escenario",
            "retorno_pct",
            "caida_pct",
            "ventas",
            "abiertas",
            "saturacion_pct",
        ],
        rows,
    )
    for days in (90, 180):
        for mode in ("normal", "estres"):
            values = [r[3] for r in rows if r[1] == days and r[2] == mode]
            print(
                days,
                mode,
                sum(x > 0 for x in values),
                len(values),
                np.round([min(values), np.median(values), max(values)], 3),
            )
    # Cada mes desde enero de 2024 inicia una cuenta independiente que sigue hasta el final.
    starts = []
    for i in range(0, CUT + 1, 1440):
        if date(a[i, 0])[8:10] != "01":
            continue
        for label, s, l in [("normal", BASE, 1), ("estres", STRESS, 2)]:
            d, dd, sold, _, _, _ = engine(a[i:], *RULE, slip=s, lag=l)
            capital = 1000 if i == CUT else d[(CUT - i) // 1440 - 1, 1]
            starts.append(
                [
                    date(a[i, 0]),
                    label,
                    capital,
                    d[-1, 1],
                    100 * (d[-1, 1] / capital - 1),
                    100 * (d[-1, 1] / 1000 - 1),
                    100 * dd,
                ]
            )
    save(
        ROOT / "arrastre.csv",
        [
            "inicio",
            "escenario",
            "inicio_2026",
            "final",
            "retorno_2026_pct",
            "retorno_total_pct",
            "caida_pct",
        ],
        starts,
    )
    for i in (4, 5):
        a1 = [r[i] for r in starts if r[1] == "normal"]
        print(i, len(a1), sum(x > 0 for x in a1), min(a1), np.median(a1), max(a1))
    sensitivity = []
    for slip in (0.0001, 0.0003, 0.0005, 0.001, 0.0015, 0.002):
        for lag in (1, 2, 3, 5):
            d, dd, sold, _, _, _ = engine(a[CUT:], *RULE, slip=slip, lag=lag)
            sensitivity.append([slip, lag, 100 * (d[-1, 1] / 1000 - 1), 100 * dd, sold])
    save(
        ROOT / "sensibilidad.csv",
        ["margen", "vela_de_entrada", "retorno_pct", "caida_pct", "ventas"],
        sensitivity,
    )
    print("positivos", sum(r[2] > 0 for r in sensitivity), len(sensitivity))


if __name__ == "__main__":
    study(dataset())
