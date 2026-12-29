"""Reproduce sin reajustar. Cada captura debe ser posterior y no solaparse con la anterior."""

import sys
from pathlib import Path

from bot import FROZEN, write_csv
from limite import Bot, Rule, frames
from mercado import cargar

SECOND = Rule("retroceso", 0.06, 6, 0.05, 20)


def validate(paths, out):
    configs = [
        (name, r, d, s)
        for name, r in [("ajustada", FROZEN), ("retroceso", SECOND)]
        for d in (0.5, 1.0, 2.0)
        for s in (0.005, 0.01)
    ]
    out.mkdir(exist_ok=True, parents=True)
    portfolio = [Bot(r, d, s) for _, r, d, s in configs]
    rows = []
    last = -1
    last_slot = -1

    def collect(label, results):
        for (name, _, d, s), b in zip(configs, results):
            summary = b.summary()
            rows.append(
                [
                    label,
                    name,
                    d,
                    s,
                    *summary.values(),
                    b.cash - 1,
                    min(b.closed, default=None),
                    max(b.closed, default=None),
                ]
            )
            if d == 1 and s == 0.005:
                print(
                    label,
                    name,
                    "ventas",
                    len(b.closed),
                    "abiertas",
                    len(b.open),
                    "resultado",
                    format(b.equity - 1, "+.3%"),
                    "efectivo",
                    format(b.cash, ".6f"),
                )

    for path in paths:
        individual = [Bot(r, d, s) for _, r, d, s in configs]
        events = list(cargar(path))
        if not events or events[0].t <= last or events[0].slot <= last_slot:
            raise ValueError("Capturas vacías, desordenadas o solapadas")
        last = events[-1].t
        last_slot = max(e.slot for e in events)
        count = 0
        for f in frames(events):
            count += 1
            for b in portfolio + individual:
                b.step(f)
        if not count:
            raise ValueError("No hay cotizaciones")
        for b in portfolio + individual:
            b.advance(last)
        collect(Path(path).name, individual)
    collect("continuo", portfolio)
    write_csv(
        out / "sensibilidad.csv",
        [
            "muestra",
            "regla",
            "demora",
            "deslizamiento",
            *portfolio[0].summary(),
            "resultado_si_abiertas_valen_cero",
            "min_venta",
            "max_venta",
        ],
        rows,
    )
    return portfolio


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit("Indica capturas en orden temporal")
    validate(sys.argv[1:], Path("evaluacion.v3"))
