"""Simulación en SOL. Solo lee eventos, no tiene acceso a una cartera."""

from collections import defaultdict, deque
from dataclasses import dataclass
from typing import NamedTuple

from eventos import Tick

ORDER = 0.02
FEE = 0.00005
COST = ORDER + FEE
MAX_POS = 3
STALE = 15.0
STOP = 0.02


class Rule(NamedTuple):
    mode: str
    threshold: float
    users: int
    target: float
    liquidity: float


class Frame(NamedTuple):
    t: float
    e: Tick
    change: float
    dip: float
    flow: float
    buyers: int
    share: float
    volume: float
    bounce: float
    slots: int


def frames(events):
    """Señales al observar el siguiente slot. No rellenamos el último slot incompleto."""
    windows = defaultdict(deque)
    latest = {}
    slot = -1
    clock = 0.0
    sweep = 0.0
    for e in events:
        if e.slot < slot or e.t < clock:
            continue
        clock = e.t
        if e.slot > slot:
            for k, last in latest.items():
                q = windows[k]
                if clock - last.t > 3:
                    continue
                prices = [x.x / x.y for x in q]
                volume = sum(x.size for x in q)
                if not volume:
                    continue
                buys = [x for x in q if x.buy and x.size >= 0.01]
                yield Frame(
                    clock,
                    last,
                    prices[-1] / prices[0] - 1,
                    prices[-1] / max(prices) - 1,
                    sum(x.size for x in buys) / volume,
                    len({x.user for x in buys}),
                    max(x.size for x in q) / volume,
                    volume,
                    prices[-1] / min(prices[-4:]) - 1,
                    len({x.slot for x in q}),
                )
            latest.clear()
            slot = e.slot
            if clock - sweep > 30:
                for k in list(windows):
                    if clock - windows[k][-1].t > 15:
                        del windows[k]
                sweep = clock
        q = windows[e.mint]
        while q and clock - q[0].t > 15:
            q.popleft()
        q.append(e)
        latest[e.mint] = e


def signal(f, r):
    if (
        f.e.real < r.liquidity
        or f.slots < 4
        or f.volume < 0.5
        or f.share > 0.65
        or f.buyers < r.users
        or not f.e.left
    ):
        return False
    if r.mode == "rebote":
        return (
            f.e.buy
            and -0.20 < f.dip <= -r.threshold
            and f.bounce >= 0.005
            and f.flow >= 0.25
        )
    if r.mode == "impulso":
        return (
            f.e.buy
            and r.threshold <= f.change < 0.18
            and f.flow >= 0.65
            and f.dip > -0.02
        )
    if r.mode == "retroceso":
        return (
            not f.e.buy
            and f.change > 0
            and -0.12 < f.dip <= -r.threshold
            and f.flow > 0.5
        )
    raise ValueError(r.mode)


def tokens(e, slip):
    delta = ORDER * (1 - slip) / (1 + e.fee)
    amount = int(e.y * delta / (e.x + delta))
    return amount if 0 < amount <= e.left else 0


def quote(e, amount, slip):
    gross = e.x * amount / (e.y + amount)
    if gross > e.real or not e.left:
        return 0.0
    return max(0.0, gross * (1 - e.fee) * (1 - slip) - FEE)


@dataclass
class Position:
    entered: float
    amount: int
    last: float
    value: float
    failures: int = 0
    sent: float | None = None
    slot: int = 0
    retry: float = 0.0

    @property
    def cost(self):
        return COST + self.failures * FEE

    def mark(self, t):
        return self.value if t - self.last <= STALE else 0.0


class Bot:
    def __init__(self, rule, delay=1.0, slip=0.005):
        self.rule, self.delay, self.slip = rule, delay, slip
        self.cash = self.peak = 1.0
        self.dd = 0.0
        self.halted = False
        self.pending = {}
        self.open = {}
        self.cool = {}
        self.log = []
        self.closed = []
        self.t = 0.0
        self.failed = 0
        self.expired = 0
        self.entries_failed = 0
        self.sweep = 0.0

    @property
    def equity(self):
        return self.cash + sum(p.mark(self.t) for p in self.open.values())

    def risk(self):
        eq = self.equity
        self.peak = max(self.peak, eq)
        self.dd = max(self.dd, self.peak - eq)
        if self.dd >= STOP:
            self.halted = True
            self.expired += len(self.pending)
            self.pending.clear()

    def event(self, k, action, net=0.0):
        self.log.append((self.t, k.hex(), action, net, self.cash, self.equity))

    def advance(self, t):
        if t < self.t:
            raise ValueError("Tiempo regresivo")
        self.t = t
        for k, f in list(self.pending.items()):
            if t - f.t > self.delay + 2:
                del self.pending[k]
                self.expired += 1
        if t - self.sweep > 60:
            self.cool = {k: v for k, v in self.cool.items() if v > t}
            self.sweep = t
        self.risk()

    def step(self, f):
        t, e = f.t, f.e
        k = e.mint
        self.advance(t)
        if k in self.open:
            self.manage(e)
            self.risk()
            return
        if self.halted:
            return
        if k in self.pending:
            origin = self.pending[k]
            if (
                t - origin.t < self.delay
                or e.slot <= origin.e.slot
                or e.t < origin.t + self.delay
            ):
                return
            del self.pending[k]
            qty = tokens(e, self.slip)
            ratio = e.x * origin.e.y / (e.y * origin.e.x)
            if not qty or e.real < self.rule.liquidity or not 0.92 <= ratio <= 1.015:
                self.cash -= FEE
                self.entries_failed += 1
                self.cool[k] = t + 5
                self.event(k, "entrada_rechazada", -FEE)
            else:
                self.cash -= COST
                self.open[k] = Position(
                    t, qty, t, quote(e, qty, self.slip), slot=e.slot
                )
                self.event(k, "compra")
            self.risk()
            return
        if (
            len(self.pending) + len(self.open) < MAX_POS
            and self.cool.get(k, 0) <= t
            and self.cash >= (len(self.pending) + 1) * COST + MAX_POS * FEE * 5
            and signal(f, self.rule)
        ):
            self.pending[k] = f
            self.event(k, "senal")

    def manage(self, e):
        k, t = e.mint, self.t
        p = self.open[k]
        p.value = quote(e, p.amount, self.slip)
        p.last = t
        floor = p.cost + ORDER * self.rule.target
        if p.sent is not None:
            if t - p.sent > self.delay + 2:
                p.sent = None
                self.expired += 1
            elif e.t >= p.sent + self.delay and e.slot > p.slot:
                if p.value >= floor:
                    pnl = p.value - p.cost
                    self.cash += p.value
                    self.closed.append(pnl)
                    del self.open[k]
                    self.cool[k] = t + 15
                    self.event(k, "venta", pnl)
                else:
                    p.sent = None
                    p.failures += 1
                    self.failed += 1
                    self.cash -= FEE
                    p.retry = t + (2 if p.failures < 5 else 60)
                    self.event(k, "limite_rechazado", -FEE)
                return
            else:
                return
        if p.value >= floor and t >= p.retry and self.cash >= FEE:
            p.sent = t
            p.slot = e.slot
            self.event(k, "limite")

    def summary(self):
        return {
            "compras": len(self.closed) + len(self.open),
            "ventas": len(self.closed),
            "abiertas": len(self.open),
            "sin_precio": sum(p.mark(self.t) == 0 for p in self.open.values()),
            "entradas_rechazadas": self.entries_failed,
            "ventas_rechazadas": self.failed,
            "caducadas": self.expired,
            "neto_cerrado": sum(self.closed) - self.entries_failed * FEE,
            "neto_abierto": sum(p.mark(self.t) - p.cost for p in self.open.values()),
            "efectivo": self.cash,
            "patrimonio": self.equity,
            "caida": self.dd,
            "freno": self.halted,
        }


def simulate(data, rule, stress=False):
    b = Bot(rule, 2.0, 0.01) if stress else Bot(rule)
    for f in data:
        b.step(f)
    return b
