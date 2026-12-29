"""Resultados a precios de salida estimados, en USDC y UTC."""

import csv
from datetime import datetime, timezone

import numpy as np

from ajustar_grid import CUT
from grid import BASE, FEE, ROOT, SIZE, START, STRESS, dataset, engine

RULE = (0.015, 0.003, 0.006, 3, 0.0)
ALT = (0.008, 0.006, 0.012, 3, 0.0)
PLAIN = (0.015, 0.0, 0.006, 0, 0.0)


def date(t):
    return datetime.fromtimestamp(float(t), timezone.utc).strftime("%Y-%m-%d %H:%M")


def save(p, header, rows):
    with p.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def analyze(a, rule=RULE, slip=BASE, lag=1, detail=None, size=SIZE):
    d, dd, sold, pos, log, busy = engine(
        a, *rule, slip=slip, lag=lag, record=True, size=size
    )
    end = a[-1, 4]
    live = [
        (
            date(a[int(i), 0]),
            price,
            q,
            cost,
            limit,
            q * end * (1 - slip) * (1 - FEE) - cost,
            (len(a) - i) / 1440,
        )
        for price, q, cost, limit, i in pos
        if q > 0
    ]
    assert np.isclose(d[-1, 1], START + sum(log[:, 5]) + sum(x[-2] for x in live))
    assert np.all(log[:, 5] > 0) and d[:, 2].min() >= 0
    months = {}
    for row in d:
        months[date(row[0])[:7]] = row
    monthly = []
    prev = START
    count = 0
    for key, row in months.items():
        monthly.append(
            [
                key,
                round(row[1], 5),
                round(100 * (row[1] / prev - 1), 5),
                int(row[5] - count),
                int(row[4]),
            ]
        )
        prev = row[1]
        count = row[5]
    if detail:
        detail.mkdir(exist_ok=True, parents=True)
        save(
            detail / "ventas.csv",
            [
                "entrada_utc",
                "salida_utc",
                "precio_compra",
                "precio_venta",
                "sol",
                "beneficio_neto",
                "efectivo",
                "minutos",
                "comisiones",
            ],
            ([date(x[0]), date(x[1]), *x[2:]] for x in log),
        )
        save(
            detail / "abiertas.csv",
            [
                "entrada_utc",
                "precio_compra",
                "sol",
                "coste_total",
                "limite",
                "neto_estimado",
                "dias",
            ],
            live,
        )
        save(
            detail / "diario.csv",
            [
                "utc",
                "patrimonio",
                "efectivo",
                "neto_cerrado",
                "abiertas",
                "ventas",
                "sol_usdc",
            ],
            (
                [date(row[0]), *row[1:], a[min((j + 1) * 1440, len(a)) - 1, 4]]
                for j, row in enumerate(d)
            ),
        )
        save(
            detail / "mensual.csv",
            ["mes", "patrimonio", "retorno_pct", "ventas", "abiertas"],
            monthly,
        )
    return dict(
        patrimonio=d[-1, 1],
        retorno_pct=(d[-1, 1] / START - 1) * 100,
        caida_pct=100 * dd,
        efectivo=d[-1, 2],
        ventas=sold,
        abiertas=len(live),
        cerrado=d[-1, 3],
        abierto=sum(x[-2] for x in live),
        comisiones_ventas=sum(log[:, 8]),
        mediana_min=np.median(log[:, 7]) if sold else None,
        max_min=max(log[:, 7], default=0),
        meses_positivos=sum(x[2] > 0 for x in monthly),
        meses=len(monthly),
        peor_mes_pct=min(x[2] for x in monthly),
        saturacion_pct=100 * busy,
        comprar_y_mantener_pct=100
        * (end * (1 - slip) * (1 - FEE) / (a[0, 1] * (1 + slip) * (1 + FEE)) - 1),
    )


def evaluate():
    bars = dataset()
    summaries = []
    for name, a in [
        ("ajuste", bars[:CUT]),
        ("control", bars[CUT:]),
        ("continuo", bars),
    ]:
        for label, r, s, l in [
            ("grid_rebote", RULE, BASE, 1),
            ("estres", RULE, STRESS, 2),
            ("grid_simple", PLAIN, BASE, 1),
            ("alternativa", ALT, BASE, 1),
        ]:
            x = analyze(a, r, s, l, ROOT / name if label == "grid_rebote" else None)
            print(
                name,
                label,
                "%.3f%% DD %.3f%%" % (x["retorno_pct"], x["caida_pct"]),
                x["ventas"],
                x["abiertas"],
                x["meses_positivos"],
            )
            summaries.append([name, label, *x.values()])
        for label, s, l in [("reducida", BASE, 1), ("reducida_estres", STRESS, 2)]:
            x = analyze(a, RULE, s, l, size=25.0)
            print(
                name,
                label,
                "%.3f%% DD %.3f%%" % (x["retorno_pct"], x["caida_pct"]),
                x["ventas"],
                x["abiertas"],
            )
            summaries.append([name, label, *x.values()])
    save(ROOT / "resultados.csv", ["periodo", "variante", *x], summaries)


if __name__ == "__main__":
    evaluate()
