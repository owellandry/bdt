import tempfile
import unittest
from pathlib import Path

import numpy as np

from ajustar_grid import CUT
from grid import BASE, FEE, START, dataset, engine
from informe import RULE, analyze
from papel import closed_candles, update


def bars(prices):
    return np.array(
        [[i * 60, p, p, p, p, 100, 10] for i, p in enumerate(prices)], dtype=float
    )


def sample_engine(a, lag=1):
    return engine(a, 0.015, 0.003, 0.006, 0, record=True, lag=lag)


class GridTests(unittest.TestCase):
    def test_rebote(self):
        d, _, sold, p, _, _ = sample_engine(bars([100, 97, 96, 94, 93, 90]))
        self.assertEqual(sold, 0)
        self.assertEqual(d[-1, 2], START)
        self.assertEqual(p[:, 1].sum(), 0)

    def test_sin_venta_instantanea(self):
        a = bars([100, 97, 97.5, 97.5, 97.5])
        a[3, 2] = 130
        d, _, sold, p, _, _ = sample_engine(a)
        self.assertEqual(sold, 0)
        self.assertEqual(p[0, 4], 3)
        self.assertLess(d[-1, 1], START)
        a[4, 2] = p[0, 3]
        self.assertEqual(sample_engine(a)[2], 0)
        a[4, 2] = 110
        d, _, sold, p, log, _ = sample_engine(a)
        self.assertEqual(sold, 1)
        self.assertGreaterEqual(log[0, 5], log[0, 2] * log[0, 4] * (1 + FEE) * 0.006)
        self.assertAlmostEqual(d[-1, 1], START + log[0, 5])

    def test_precio_futuro(self):
        a = bars([100, 97, 97.5, 97.5, 97, 93])
        b = a.copy()
        b[-1, 1:5] = 110
        for x in [a, b]:
            self.assertEqual(sample_engine(x[:4])[3][0, 0], 97.53)
        self.assertEqual(sample_engine(a)[2], 0)
        self.assertEqual(sample_engine(b)[2], 1)

    def test_liquidez(self):
        a = bars([100, 97, 97.5, 97.5, 120])
        a[4, 5] = 0.01
        self.assertEqual(sample_engine(a)[2], 0)
        a[2, 5] = 0
        self.assertEqual(sample_engine(a)[0][-1, 2], START)

    def test_costes_y_cartera(self):
        a = bars(
            [100]
            + [
                x
                for n in range(12)
                for x in [96 - 4 * n, 96.5 - 4 * n, 96.5 - 4 * n, 96.5 - 4 * n]
            ]
        )
        d, _, _, p, _, busy = sample_engine(a)
        self.assertEqual(d[-1, 4], 6)
        self.assertGreater(busy, 0)
        self.assertGreaterEqual(d[-1, 2], 700)
        self.assertAlmostEqual(
            d[-1, 1],
            START - p[:, 2].sum() + p[:, 1].sum() * a[-1, 4] * (1 - FEE) * (1 - BASE),
        )

    def test_retardo(self):
        a = bars([100, 97, 97.5, 97.5, 97.5])
        self.assertEqual(sample_engine(a, 2)[3][0, 4], 4)

    def test_calentamiento(self):
        a = bars([100] * 2877 + [90, 90.5, 90.5])
        self.assertEqual(engine(a, *RULE)[0][-1, 2], START)

    def test_huecos(self):
        with self.assertRaises(ValueError):
            closed_candles(0, 60, lambda m, p: [])
        with self.assertRaises(ValueError):
            closed_candles(0, 60, lambda m, p: [[60000] * 9])

    def test_persistencia(self):
        end = 2881 * 60000

        def get(m, p):
            if m == "time":
                return {"serverTime": end + 1500}
            return [
                [t, 100, 100, 100, 100, 10, t + 59999, 1, 10]
                for t in range(
                    p["startTime"],
                    min(p["endTime"] + 1, p["startTime"] + 60000000),
                    60000,
                )
            ]

        with tempfile.TemporaryDirectory() as root:
            folder = Path(root)
            self.assertEqual(update(folder, get), update(folder, get))
            end += 60000
            update(folder, get)
            self.assertEqual(len(np.load(folder / "cuenta.npy")), 2881)

    def test_datos(self):
        a = dataset()
        self.assertEqual(len(a), 1572480)
        self.assertTrue((np.diff(a[:, 0]) == 60).all())
        for x in (a[:CUT], a[CUT:], a):
            summary = analyze(x)
            self.assertLessEqual(summary["abiertas"], 6)
            self.assertAlmostEqual(
                START + summary["cerrado"] + summary["abierto"], summary["patrimonio"]
            )

    def test_lote_reducido(self):
        a = bars([100, 97, 97.5, 97.5, 110])
        d, _, sold, p, log, _ = engine(
            a, 0.015, 0.003, 0.006, 0, size=25.0, record=True
        )
        self.assertEqual(sold, 1)
        self.assertLessEqual(log[0, 2] * log[0, 4] * (1 + FEE), 25.0)
        self.assertGreater(d[-1, 1], START)

    def test_sin_anticipacion(self):
        a = bars([100, 97, 97.5, 97.5, 110, 100])
        d, _, _, _, log, _ = sample_engine(a)
        a[-1, 1:5] = 60
        self.assertTrue(np.array_equal(sample_engine(a)[4], log))

    def test_senal_invalida(self):
        with self.assertRaises(ValueError):
            sample_engine(bars([100]), 0)
