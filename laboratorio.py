import csv
import gzip
import json
import sys
from pathlib import Path

from directo import stream
from eventos import read, ticks
from motor import Paper, Rule, run

RULES = {
    'ajustada': Rule(6, -0.04, 5, 0.03, 8),
    "impulso": Rule(),
    "rebote": Rule(15, -0.03, 2),
    "selectivo": Rule(8, 0.02, 5, 0.015, 8),
}
HEADER = [
    "mint_hex",
    "senal",
    "entrada",
    "orden_salida",
    "salida",
    "motivo",
    "neto_o_reserva_sol",
    "efectivo_sol",
]


def metrics(bot):
    closed = [r for r in bot.history if r[5] != "pendiente"]
    return [
        len(closed),
        sum(r[6] > 0 for r in closed),
        len(bot.history) - len(closed),
        round(sum(r[6] for r in closed), 8),
        round(bot.cash, 8),
        round(bot.drawdown, 8),
        bot.expired,
        bot.stopped,
    ]


def report(out, bots):
    with (out / "resumen.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(
            [
                "regla",
                "cierres",
                "ganan",
                "pendientes",
                "realizado_sol",
                "efectivo_sol",
                "caida_con_reservas",
                "caducadas",
                "freno",
            ]
        )
        for name, bot in bots.items():
            print(name, *metrics(bot))
            w.writerow([name, *metrics(bot)])
            with (out / (name + ".csv")).open("w", newline="") as g:
                a = csv.writer(g)
                a.writerow(HEADER)
                a.writerows(bot.history)


def capture(path, seconds):
    bots = {
        name + suffix: Paper(r, d, s)
        for name, r in RULES.items()
        for suffix, d, s in [("", 1, 0.005), ("_estres", 2, 0.01)]
    }
    with gzip.open(path, "xt", compresslevel=1) as f:

        def rows():
            for row in stream(seconds):
                f.write(json.dumps(row) + "\n")
                yield row

        count = 0
        try:
            for e in ticks(rows()):
                count += 1
                for b in bots.values():
                    b.step(e)
                if count % 500 == 0:
                    print(
                        count,
                        "eventos. Cierres y efectivo por estrategia",
                        [(len(b.history), round(b.cash, 5)) for b in bots.values()],
                        flush=True,
                    )
                    f.flush()
        except KeyboardInterrupt:
            pass
    if not count:
        raise SystemExit("No llegaron eventos válidos")
    return {k: b.finish() for k, b in bots.items()}


def evaluate(path):
    events = list(read(path))
    if not events:
        raise SystemExit("Sin eventos válidos")
    print(
        len(events),
        "eventos",
        len(set(e.mint for e in events)),
        "tokens",
        round(events[-1].t - events[0].t, 2),
        "segundos",
    )
    return {
        name + suffix: run(events, r, stress)
        for name, r in RULES.items()
        for suffix, stress in [("", False), ("_estres", True)]
    }


if __name__ == "__main__":
    path = Path(sys.argv[1])
    out = path.with_suffix(".informe")
    out.mkdir(exist_ok=True)
    bots = capture(path, int(sys.argv[2])) if len(sys.argv) > 2 else evaluate(path)
    report(out, bots)
