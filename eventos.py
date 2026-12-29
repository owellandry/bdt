"""Lee solo eventos TradeEvent del programa Pump en curvas SOL estándar."""

import base64
import gzip
import json
import struct
import sys
from typing import NamedTuple

from directo import PROGRAM


class Tick(NamedTuple):
    t: float
    slot: int
    mint: bytes
    user: bytes
    buy: bool
    size: float
    x: float
    y: int
    real: float
    left: int
    fee: float
    stamp: int


def decode(t, slot, d):
    if len(d) < 391 or d[:8] != bytes.fromhex("bddb7fd34ee661ee"):
        return
    n = struct.unpack_from("<I", d, 258)[0]
    if n > 100 or len(d) < 395 + n:
        return
    shares = struct.unpack_from("<I", d, 295 + n)[0]
    if len(d) != 395 + n + 34 * shares or d[-96:-64] != bytes(32):
        return
    stamp, x, y, real, left = struct.unpack_from("<q4Q", d, 89)
    size = struct.unpack_from("<Q", d, 40)[0]
    if x - real != 30_000_000_000 or not y or not size:
        return
    if (size, x, real) != struct.unpack_from("<3Q", d, len(d) - 64):
        return
    fee = sum(struct.unpack_from("<Q", d, i)[0] for i in (161, 209)) / 10000
    if not 0 < fee < 0.1:
        return
    return Tick(
        t,
        slot,
        d[8:40],
        d[57:89],
        bool(d[56]),
        size / 1e9,
        x / 1e9,
        y,
        real / 1e9,
        left,
        max(0.0125, fee),
        stamp,
    )


def ticks(rows):
    seen = {}
    for t, slot, sig, logs in rows:
        if sig in seen:
            continue
        seen[sig] = slot
        if len(seen) > 50000:
            seen = {s: k for s, k in seen.items() if k >= slot - 100}
        stack = []
        for line in logs:
            if line.startswith("Program ") and " invoke [" in line:
                stack.append(line.split()[1])
            elif line.startswith("Program ") and (
                line.endswith(" success") or " failed:" in line
            ):
                if stack:
                    stack.pop()
            elif (
                stack and stack[-1] == PROGRAM and line.startswith("Program data: vdt/")
            ):
                try:
                    event = decode(t, slot, base64.b64decode(line[14:], validate=True))
                except (ValueError, struct.error):
                    continue
                if event:
                    yield event


def read(path):
    with gzip.open(path, "rt") as f:
        yield from ticks(map(json.loads, f))


if __name__ == "__main__":
    from collections import Counter

    for path in sys.argv[1:]:
        events = []
        try:
            events.extend(read(path))
        except EOFError:
            print("Captura parcial")
        print(len(events), len(Counter(e.mint for e in events)))
        if events:
            print(events[0], events[-1].t)
