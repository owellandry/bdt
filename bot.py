"""Bot V3, exclusivamente de papel. Ejecutar python bot.py --help."""

import argparse
import csv
import json
from datetime import UTC, datetime
from pathlib import Path

from limite import Bot, Rule, frames
from mercado import cargar, registro
from panel import panel

FROZEN = Rule("rebote", 0.06, 10, 0.02, 5)
BASE = Rule("rebote", 0.02, 3, 0.005, 5)


def strategies():
    return {
        "ajustada": Bot(FROZEN),
        "estres": Bot(FROZEN, 2.0, 0.01),
        "base": Bot(BASE),
        "base_estres": Bot(BASE, 2.0, 0.01),
    }


def write_csv(path, columns, rows):
    temp = path.with_suffix(".tmp")
    with temp.open("w", encoding="utf-8", newline="") as file:
        w = csv.writer(file)
        w.writerow(columns)
        w.writerows(rows)
    temp.replace(path)


def report(out, bots, stats, series, complete):
    panel(out, bots, stats, series, complete)
    results = []
    for name, b in bots.items():
        results.append([name, *b.summary().values()])
        write_csv(
            out / (name + ".csv"),
            [
                "unix",
                "mint_hex",
                "accion",
                "neto_operacion_o_gasto",
                "efectivo",
                "patrimonio",
            ],
            b.log,
        )
        write_csv(
            out / (name + "_abiertas.csv"),
            [
                "mint_hex",
                "entrada",
                "cantidad_base",
                "coste_con_fallos",
                "valor_estimado",
                "antiguedad_precio_s",
                "fallos",
                "limite_pendiente",
            ],
            (
                [
                    k.hex(),
                    p.entered,
                    p.amount,
                    p.cost,
                    p.mark(b.t),
                    b.t - p.last,
                    p.failures,
                    p.sent is not None,
                ]
                for k, p in b.open.items()
            ),
        )
    write_csv(out / "resumen.csv", ["estrategia", *bots["ajustada"].summary()], results)
    write_csv(out / "curva.csv", ["unix", *bots], series)
    meta = dict(
        **stats,
        finalizado=complete,
        reglas={
            n: dict(**b.rule._asdict(), demora=b.delay, deslizamiento=b.slip)
            for n, b in bots.items()
        },
    )
    (out / "sesion.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")


def run(paths, seconds, out):
    bots = strategies()
    out.mkdir(parents=True, exist_ok=True)
    series = []
    stats = {
        "archivos": [str(x) for x in paths],
        "eventos": 0,
        "inicio": None,
        "fin": None,
        "cotizaciones": 0,
    }
    mints = set()
    last_print = 0.0
    live_started = False

    def source():
        nonlocal live_started
        for i, path in enumerate(paths):
            live_started = bool(seconds and i == len(paths) - 1)
            before = stats["eventos"]
            events = (
                registro(path, seconds)
                if seconds and i == len(paths) - 1
                else cargar(path)
            )
            for e in events:
                if stats["fin"] is not None and e.t < stats["fin"] - 0.01:
                    raise ValueError("Capturas solapadas o reloj regresivo")
                stats["eventos"] += 1
                stats["inicio"] = stats["inicio"] or e.t
                stats["fin"] = e.t
                mints.add(e.mint)
                yield e
            if before == stats["eventos"]:
                raise ValueError(f"Sin eventos en {path}")

    def save(done):
        stats["tokens"] = len(mints)
        report(out, bots, stats, series, done)

    done = False
    try:
        for f in frames(source()):
            stats["cotizaciones"] += 1
            for b in bots.values():
                b.step(f)
            if not series or f.t - series[-1][0] >= 1:
                series.append([f.t, *(b.equity for b in bots.values())])
            if live_started and f.t - last_print >= 10:
                last_print = f.t
                b = bots["ajustada"]
                print(
                    f"{stats['eventos']} eventos | {len(b.closed)} ventas | {len(b.open)} abiertas | efectivo {b.cash:.6f} | patrimonio {b.equity:.6f} SOL | freno {b.halted}",
                    flush=True,
                )
                save(False)
        if not stats["cotizaciones"]:
            raise ValueError("Sin cotizaciones suficientes")
        done = True
    except KeyboardInterrupt:
        print("SesiÃ³n interrumpida. Se conservan las posiciones.")
    finally:
        if stats["fin"] is not None:
            for b in bots.values():
                b.advance(stats["fin"])
            series.append([stats["fin"], *(b.equity for b in bots.values())])
            save(done)
    print(stats["eventos"], "eventos,", len(mints), "tokens")
    for n, b in bots.items():
        print(
            f"{n:12} | ventas {len(b.closed):2} | abiertas {len(b.open)} | efectivo {b.cash:.6f} | patrimonio {b.equity:.6f} | variaciÃ³n {b.equity - 1:+.3%} | caÃ­da {b.dd:.3%}"
        )
    return bots


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Pump.fun Â· simulaciÃ³n sin cartera, con 1 SOL ficticio por regla."
    )
    parser.add_argument(
        "archivos",
        type=Path,
        nargs="*",
        help="Capturas en orden temporal. En directo la Ãºltima debe ser nueva y terminar en .jsonl.",
    )
    parser.add_argument(
        "--directo",
        type=int,
        metavar="SEGUNDOS",
        help="Guarda eventos nuevos y simula mientras llegan.",
    )
    parser.add_argument("--salida", type=Path, help="Carpeta para informes.")
    args = parser.parse_args()
    if not args.archivos:
        if args.directo is None:
            parser.error("Indica una captura o usa --directo SEGUNDOS")
        args.archivos.append(
            Path(datetime.now(UTC).strftime("papel-%Y%m%d-%H%M%S.jsonl"))
        )
    last = args.archivos[-1]
    print(
        "Panel local:",
        ((args.salida or last.with_suffix(".v3")) / "panel.html").resolve(),
        flush=True,
    )
    if args.directo is not None and (
        args.directo <= 0 or last.suffix != ".jsonl" or last.exists()
    ):
        parser.error("Usa una duraciÃ³n positiva y un archivo .jsonl nuevo")
    run(args.archivos, args.directo, args.salida or last.with_suffix(".v3"))
