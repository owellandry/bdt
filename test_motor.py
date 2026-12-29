import gzip
import json
import unittest

from eventos import Tick, decode, ticks
from laboratorio import metrics
from motor import NETWORK, ORDER, Paper, Position, Rule, buy, sell


def tick(t, x=40, slot=None):
    return Tick(
        t,
        slot if slot is not None else t,
        b"a",
        bytes([t]),
        True,
        0.2,
        x,
        int(3e16 / x),
        x - 30,
        10**14,
        0.0125,
        t,
    )


class Tests(unittest.TestCase):
    def test_roundtrip(self):
        e = tick(1)
        a = buy(e, 0.005)
        self.assertLess(sell(e, a, 0.005), ORDER)
        self.assertGreater(sell(e, a, 0.005), 0.047)
        self.assertFalse(buy(e._replace(left=1), 0.005))
        self.assertIsNone(sell(e._replace(real=0), a, 0.005))

    def test_signal(self):
        b = Paper(Rule())
        q = [tick(i, 40 + i / 5) for i in range(4)]
        self.assertTrue(b.signal(q))
        self.assertFalse(b.signal([e._replace(user=b"x") for e in q]))
        self.assertFalse(b.signal([e._replace(slot=1) for e in q]))

    def test_delayed_exit(self):
        b = Paper(Rule())
        b.positions[b"a"] = Position(1, 1)
        b.step(tick(2, 40, 1))
        self.assertEqual(b.cash, 1)
        b.step(tick(3))
        b.step(tick(4, 45))
        self.assertFalse(b.history)
        b.step(tick(5, 35))
        self.assertLess(b.cash, 1)
        self.assertEqual(b.history[0][5], "objetivo")
        self.assertAlmostEqual(b.cash, 1 + b.history[0][6])

    def test_timeout(self):
        b = Paper(Rule())
        b.positions[b"a"] = Position(1, 1)
        b.step(tick(2))
        b.step(tick(19))
        self.assertEqual(b.history[0][5], "tiempo")
        self.assertEqual(b.history[0][3], 14)

    def test_stale(self):
        b = Paper(Rule())
        b.positions[b"a"] = Position(1, 1)
        b.step(tick(5))
        self.assertEqual(b.expired, 1)
        self.assertEqual(b.cash, 1)

    def test_freno(self):
        b = Paper(Rule())
        b.positions[b"a"] = Position(1, 1)
        b.step(tick(2, 50))
        b.step(tick(3, 32))
        b.step(tick(4, 32))
        self.assertTrue(b.stopped)
        for t in range(21, 26):
            b.step(tick(t, 40 + (t - 21) / 5))
        self.assertEqual(len(b.positions), 0)

    def test_pending(self):
        b = Paper(Rule())
        b.positions[b"a"] = Position(1, 1)
        b.step(tick(2))
        b.finish()
        self.assertEqual(metrics(b)[:4], [0, 0, 1, 0])
        self.assertAlmostEqual(b.cash, 1 - ORDER - NETWORK)

    def test_real_log(self):
        with gzip.open("sesion1.gz") as f:
            rows = [json.loads(next(f)) for _ in range(100)]
        a = list(ticks(rows))
        self.assertTrue(a)
        self.assertEqual(a, list(ticks(rows + rows)))
        self.assertFalse(decode(1, 1, bytes(400)))
        self.assertAlmostEqual(a[0].x, 72.760524447)
