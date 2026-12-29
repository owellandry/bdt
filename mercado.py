"""Registro compacto de eventos, reutilizable sin conexión."""

import json
import sys
from pathlib import Path

from directo import stream
from eventos import Tick, read, ticks


def registro(path, seconds):
    with Path(path).open("x", encoding="ascii") as f:
        for i, e in enumerate(ticks(stream(seconds))):
            f.write(
                json.dumps(
                    [e.t, e.slot, e.mint.hex(), e.user.hex(), *e[4:]],
                    separators=(",", ":"),
                )
                + "\n"
            )
            if i % 100 == 0:
                f.flush()
            yield e


def cargar(path):
    if str(path).endswith(".gz"):
        yield from read(path)
        return
    with Path(path).open(encoding="ascii") as f:
        for line in f:
            row = json.loads(line)
            yield Tick(*row[:2], bytes.fromhex(row[2]), bytes.fromhex(row[3]), *row[4:])


if __name__ == "__main__":
    print(sum(1 for _ in registro(sys.argv[1], int(sys.argv[2]))), "eventos")
