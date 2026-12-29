"""Grid spot SOL/USDC. No hay conexión de órdenes ni credenciales."""

import math
from pathlib import Path

import numpy as np

try:
    from numba import njit
except ImportError:

    def njit(**kwargs):
        return lambda fn: fn


ROOT = Path(__file__).resolve().parent
START = 1000.0
SIZE = 50.0
LEVELS = 6
FEE = 0.001
BASE = 0.0003
STRESS = 0.0010


@njit(cache=True)
def engine(
    a, step, bounce, target, trend, widen=0.0, slip=BASE, record=False, lag=1, size=SIZE
):
    # Se calculan señales con cierres conocidos. Se procesa primero la orden pendiente.
    n = len(a)
    if n == 0 or lag < 1 or size <= 0 or not (0 <= slip < 1):
        raise ValueError("Parametros incorrectos")
    positions = np.zeros((LEVELS, 5))  # precio, SOL, coste total, limite, minuto
    ledger = np.zeros((n // 2 + LEVELS if record else 1, 9))
    daily = np.zeros(((n + 1439) // 1440, 6))
    cash = peak = START
    qty = realized = dd = 0.0
    anchor = fast = slow = a[0, 1]
    pending = -1
    trigger = 0.0
    low = 1e30
    opened = sold = busy = 0
    cooldown = 0
    for i in range(n):
        op, high, c, vol = a[i, 1], a[i, 2], a[i, 4], a[i, 5]
        if pending == i:
            pending = -1
            buy = math.ceil(op * (1 + slip) * 100) / 100
            units = math.floor(size / (buy * (1 + FEE)) * 1000) / 1000
            cost = units * buy * (1 + FEE)
            # La cantidad real es discreta. Rechazamos huecos y mercados inactivos.
            if (
                opened < LEVELS
                and cash >= cost
                and cost >= 5.01
                and trigger * 0.98 <= buy <= trigger * 1.003
                and a[i - 1, 5] >= units * 10
                and vol > 0
                and a[i, 6] > 0
            ):
                limit = (
                    math.ceil(buy * (1 + FEE) * (1 + target) / (1 - FEE) * 100) / 100
                )
                for j in range(LEVELS):
                    if positions[j, 1] == 0:
                        positions[j, 0] = buy
                        positions[j, 1] = units
                        positions[j, 2] = cost
                        positions[j, 3] = limit
                        positions[j, 4] = i
                        break
                opened += 1
                cash -= cost
                qty += units
                anchor = buy
                low = 1e30
                cooldown = i + 2
        # Límites vigentes desde la vela siguiente. Exigimos superar el precio.
        available = vol * 0.10
        if opened:
            for j in range(LEVELS):
                units = positions[j, 1]
                if units == 0 or positions[j, 4] >= i:
                    continue
                limit = positions[j, 3]
                if high < limit * (1 + slip) or available < units or a[i, 6] <= 0:
                    continue
                net = units * limit * (1 - FEE)
                profit = net - positions[j, 2]
                if profit < positions[j, 2] * target - 1e-9:
                    continue
                cash += net
                available -= units
                qty -= units
                realized += profit
                if record:
                    ledger[sold, 0] = a[int(positions[j, 4]), 0]
                    ledger[sold, 1] = a[i, 0]
                    ledger[sold, 2] = positions[j, 0]
                    ledger[sold, 3] = limit
                    ledger[sold, 4] = units
                    ledger[sold, 5] = profit
                    ledger[sold, 6] = cash
                    ledger[sold, 7] = i - positions[j, 4]
                    ledger[sold, 8] = FEE * units * (positions[j, 0] + limit)
                sold += 1
                positions[j, 1] = 0
                opened -= 1
                low = 1e30
                cooldown = i + 1
                anchor = c
                if opened:
                    anchor = 1e30
                    for k in range(LEVELS):
                        if positions[k, 1] > 0:
                            anchor = min(anchor, positions[k, 0])
                else:
                    qty = 0.0
        if opened == 0:
            anchor = max(anchor, c)
        if opened == LEVELS:
            busy += 1
        # Rejilla descendente desde el precio más bajo en cartera.
        # Sin inventario, la referencia sigue el máximo mientras no haya compra.
        fast += (c - fast) * 2 / 361
        slow += (c - slow) * 2 / 2881
        level = anchor * (1 - step - widen * opened)
        if i >= cooldown and pending < 0 and opened < LEVELS and vol > 0 and i >= 1:
            low = min(low, c)
            ok = trend == 0 or (
                i >= 2880
                and (
                    (trend == 1 and fast > slow)
                    or (trend == 2 and c > slow)
                    or (trend == 3 and c < slow * 0.95)
                )
            )
            if c <= level and c >= low * (1 + bounce) and ok:
                pending = i + lag
                trigger = c
                low = 1e30
        if c > level:
            low = 1e30
        value = cash + qty * c * (1 - slip) * (1 - FEE)
        peak = max(peak, value)
        dd = max(dd, 1 - value / peak)
        if i % 1440 == 1439 or i == n - 1:
            ix = i // 1440
            daily[ix, 0] = a[i, 0]
            daily[ix, 1] = value
            daily[ix, 2] = cash
            daily[ix, 3] = realized
            daily[ix, 4] = opened
            daily[ix, 5] = sold
    return daily, dd, sold, positions, ledger[:sold], busy / n


def dataset():
    return np.load(ROOT / "minutos.npy", mmap_mode="r")
