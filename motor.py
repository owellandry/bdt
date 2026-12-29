"""Estrategias en sombra. Importes en SOL, tiempos de recepción en segundos."""

from collections import defaultdict, deque
from dataclasses import dataclass
from typing import NamedTuple

ORDER = 0.05
NETWORK = 0.00005


class Rule(NamedTuple):
    window: int = 10
    move: float = 0.01
    buyers: int = 3
    target: float = 0.005
    hold: int = 12


@dataclass
class Position:
    signal: float
    slot: int
    entered: float = 0
    amount: float = 0
    reason: str = ""
    trigger: float = 0


def buy(e, slip):
    delta = ORDER * (1 - slip) / (1 + e.fee)
    amount = int(e.y * delta / (e.x + delta))
    return amount if amount <= e.left else 0


def sell(e, amount, slip):
    gross = e.x * amount / (e.y + amount)
    if gross > e.real:
        return None
    return gross * (1 - e.fee) * (1 - slip) - NETWORK


class Paper:
    def __init__(self, rule, delay=1, slip=0.005):
        self.rule, self.delay, self.slip = rule, delay, slip
        self.q = defaultdict(deque)
        self.positions = {}
        self.cool = {}
        self.history = []
        self.cash = self.peak = 1.0
        self.drawdown = 0
        self.stopped = False
        self.last = {}
        self.expired = 0

    def signal(self, q):
        r = self.rule
        if len(q) < 3 or not q[-1].buy or q[-1].real < 3:
            return False
        if q[-1].slot - q[0].slot < 3:
            return False
        buys = [e for e in q if e.buy and e.size >= 0.01]
        if len({e.user for e in buys}) < r.buyers:
            return False
        total = sum(e.size for e in q)
        if total < 0.25 or max(e.size for e in q) > 0.75 * total:
            return False
        change = q[-1].x * q[0].y / (q[-1].y * q[0].x) - 1
        if r.move < 0:
            return -0.20 < change <= r.move and q[-1].x > q[-2].x and q[-1].size >= 0.05
        return r.move <= change < 0.15 and sum(e.size for e in buys) >= 0.65 * total

    def account(self):
        balance = self.cash + sum(
            ORDER + NETWORK for p in self.positions.values() if p.entered
        )
        self.peak = max(self.peak, balance)
        self.drawdown = max(self.drawdown, self.peak - balance)
        if self.drawdown >= 0.02:
            self.stopped = True

    def step(self, e):
        k, t = e.mint, e.t
        if e.slot < self.last.get(k, 0):
            return
        self.last[k] = e.slot
        for token, pos in list(self.positions.items()):
            if not pos.entered and (t - pos.signal > self.delay + 2 or self.stopped):
                del self.positions[token]
                self.expired += 1
        q = self.q[k]
        while q and t - q[0].t > self.rule.window:
            q.popleft()
        q.append(e)
        p = self.positions.get(k)
        if not p:
            if self.stopped or len(self.positions) >= 3 or self.cool.get(k, 0) > t:
                return
            if self.cash < 3 * (ORDER + NETWORK) or not self.signal(q):
                return
            self.positions[k] = Position(t, e.slot)
            return
        if e.slot <= p.slot:
            return
        if not p.entered:
            if t - p.signal < self.delay:
                return
            p.amount = buy(e, self.slip)
            if not p.amount or e.real < 3:
                del self.positions[k]
                return
            p.entered, p.slot = t, e.slot
            self.cash -= ORDER + NETWORK
            return
        value = sell(e, p.amount, self.slip)
        if value is None:
            return
        pnl = value - ORDER - NETWORK
        if not p.reason:
            if t >= p.entered + self.rule.hold:
                p.reason, p.trigger = "tiempo", p.entered + self.rule.hold
            else:
                if self.stopped:
                    p.reason = "riesgo"
                elif pnl >= ORDER * self.rule.target:
                    p.reason = "objetivo"
                elif pnl <= -ORDER * 0.06:
                    p.reason = "stop"
                else:
                    return
                p.trigger, p.slot = t, e.slot
                return
        if t - p.trigger < self.delay:
            return
        self.cash += value
        del self.positions[k]
        self.cool[k] = t + 15
        self.history.append(
            (k.hex(), p.signal, p.entered, p.trigger, t, p.reason, pnl, self.cash)
        )
        self.account()

    def finish(self):
        for k, p in list(self.positions.items()):
            if p.entered:
                self.history.append(
                    (
                        k.hex(),
                        p.signal,
                        p.entered,
                        p.trigger or "",
                        "",
                        "pendiente",
                        -ORDER - NETWORK,
                        self.cash,
                    )
                )
            del self.positions[k]
        self.account()
        return self


def run(events, rule, stress=False):
    bot = Paper(rule, 2, 0.01) if stress else Paper(rule)
    for e in events:
        bot.step(e)
    return bot.finish()
