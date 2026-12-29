import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from bot import run
from eventos import Tick
from limite import COST, FEE, Bot, Frame, Rule, frames, signal, simulate
from mercado import cargar, registro

R = Rule("rebote", 0.06, 10, 0.02, 5)


def tick(t, x=50, mint=b"a"):
    return Tick(
        float(t),
        t,
        mint,
        bytes([t % 255]),
        True,
        0.12,
        x,
        int(3e16 / x),
        x - 30,
        10**14,
        0.0125,
        t,
    )


def frame(t, x=50, mint=b"a"):
    return Frame(t + 0.1, tick(t, x, mint), -0.07, -0.08, 0.7, 11, 0.25, 1.5, 0.02, 6)


def bought():
    return simulate([frame(1), frame(3)], R)


class Limits(unittest.TestCase):
    def check_balance(self, b):
        s = b.summary()
        self.assertAlmostEqual(1 + s["neto_abierto"] + s["neto_cerrado"], b.equity)
        self.assertGreaterEqual(b.cash, 0)
        self.assertTrue(all(x >= 0.02 * 0.02 for x in b.closed))

    def test_no_red_exit(self):
        b = bought()
        b.step(frame(6, 40))
        b.step(frame(60, 38))
        self.assertFalse(b.closed)
        self.assertEqual(len(b.open), 1)
        self.assertLess(b.equity, 1)
        self.check_balance(b)

    def test_reprice(self):
        b = bought()
        b.step(frame(4, 55))
        self.assertFalse(b.closed)
        b.step(frame(6, 47))
        self.assertFalse(b.closed)
        self.assertEqual(b.failed, 1)
        self.assertAlmostEqual(b.cash, 1 - COST - FEE)
        self.check_balance(b)
        b.step(frame(10, 55))
        b.step(frame(12, 54))
        self.assertEqual(len(b.closed), 1)
        self.assertAlmostEqual(1 + b.closed[0], b.cash)
        self.check_balance(b)

    def test_stale_and_recovery(self):
        b = bought()
        b.advance(25)
        self.assertAlmostEqual(b.equity, b.cash)
        self.assertTrue(b.halted)
        b.step(frame(26, 58))
        b.step(frame(28, 57))
        self.assertEqual(len(b.closed), 1)
        b.step(frame(55))
        self.assertFalse(b.pending)
        self.check_balance(b)

    def test_expiry(self):
        b = simulate([frame(1), frame(8, 90)], R)
        self.assertEqual(b.expired, 1)
        self.assertEqual(b.cash, 1)

    def test_entry_limit(self):
        b = simulate([frame(1), frame(3, 54)], R)
        self.assertFalse(b.open)
        self.assertEqual(b.entries_failed, 1)
        self.check_balance(b)

    def test_capacity(self):
        b = Bot(R)
        for t in [1, 3]:
            for k in b"abcdef":
                b.step(frame(t, mint=bytes([k])))
        self.assertEqual(len(b.open), 3)
        self.check_balance(b)

    def test_filters(self):
        f = frame(1)
        self.assertTrue(signal(f, R))
        for args in [
            {"buyers": 9},
            {"slots": 2},
            {"share": 0.9},
            {"bounce": 0},
            {"volume": 0.2},
        ]:
            self.assertFalse(signal(f._replace(**args), R))

    def test_no_lookahead(self):
        data = [tick(1), tick(1, 53), tick(2, 40), tick(3, 32)]
        a = list(frames(data))
        self.assertEqual(len(a), 2)
        self.assertEqual(a[0].e.x, 53)
        self.assertEqual(a[0].t, 2)
        self.assertEqual(a[0], next(iter(frames(data[:3]))))

    def test_record_and_replay(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "demo.jsonl"
            raw = [tick(i) for i in range(1, 21)]
            with (
                patch("mercado.stream", return_value=raw),
                patch("mercado.ticks", side_effect=lambda x: x),
            ):
                self.assertEqual(list(registro(path, 10)), raw)
            self.assertEqual(list(cargar(path)), raw)
            with self.assertRaises(FileExistsError):
                list(registro(path, 1))
            with patch("builtins.print"):
                bots = run([path], None, Path(td) / "test")
            for b in bots.values():
                self.check_balance(b)

    def test_archive_reconciliation(self):
        for stress in [False, True]:
            b = simulate(frames(cargar("sesion2.gz")), R, stress)
            self.assertGreater(len(b.closed), 0)
            self.check_balance(b)

    def test_multisession_no_reset(self):
        import json

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            files = [root / "1.jsonl", root / "2.jsonl"]
            events = list(cargar("sesion2.gz"))
            mid = len(events) // 2
            for path, part in zip(files, [events[:mid], events[mid:]]):
                with (
                    patch("mercado.stream", return_value=part),
                    patch("mercado.ticks", side_effect=lambda x: x),
                ):
                    list(registro(path, 1))
            with patch("builtins.print"):
                one = run([Path("sesion2.gz")], None, root / "one")
                two = run(files, None, root / "two")
                with self.assertRaises(ValueError):
                    run(files[::-1], None, root / "bad")
            self.assertEqual(one["ajustada"].log, two["ajustada"].log)
            self.assertEqual(one["ajustada"].summary(), two["ajustada"].summary())
            self.assertFalse(
                json.loads((root / "bad" / "sesion.json").read_text())["finalizado"]
            )

    def test_frozen_prices_not_income(self):
        b = bought()
        b.step(frame(5, 60))
        b.advance(60)
        self.assertFalse(b.closed)
        self.assertEqual(b.summary()["sin_precio"], 1)
        self.assertAlmostEqual(b.summary()["neto_abierto"], -COST)
        self.check_balance(b)
