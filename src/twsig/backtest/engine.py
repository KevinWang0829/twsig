"""Day-by-day portfolio simulation of the registered full backtest (registrations/完整回測登記.md).

All amounts are fractions of the starting capital 1.0; shares are fractional. The run on day t
reads only rows <= t of the Market (the fill day's own open price and lock flags belong to it).
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from twsig import config
from twsig.backtest import spec
from twsig.backtest.market import CORE, Market

RULES = spec.EXIT_RULES + (spec.CONTROL,)
BUY_KEEP = 1.0 - config.FEE                          # buy x -> x(1-F)
STOCK_KEEP = 1.0 - config.FEE - config.TAX_STOCK     # sell stock x -> x(1-F-TS)
CORE_KEEP = 1.0 - config.FEE - config.TAX_ETF        # sell 0050 x -> x(1-F-TE)
BUY_RATE = config.FEE
STOCK_RATE = config.FEE + config.TAX_STOCK
CORE_RATE = config.FEE + config.TAX_ETF
_RANK = {"rebuy": 0, "entry": 1}                     # payment order within one signal day


@dataclass(frozen=True)
class Config:
    share: float
    exit_rule: str
    rebuy: bool = False
    trend: bool = False
    seed: int = 0

    def __post_init__(self):
        if self.exit_rule not in RULES:
            raise ValueError(f"exit_rule must be one of {RULES}, got {self.exit_rule!r}")
        if not 0.0 <= self.share <= 1.0:
            raise ValueError(f"share must be in [0, 1], got {self.share}")


@dataclass(frozen=True)
class Trade:
    date: str
    code: str
    side: str      # buy | sell | core_buy | core_sell
    amount: float  # gross money at the trade price (buy: money paid in)
    cost: float
    reason: str    # entry rebuy exit half hold250 halt fund proceeds trend start


@dataclass
class Result:
    dates: list
    value: np.ndarray
    cash: np.ndarray
    core: np.ndarray
    stocks: np.ndarray
    trades: list
    n_halt: int
    counts: dict = field(default_factory=dict)   # buys, sells (halts excluded), halts, switches


class _Pos:
    __slots__ = ("shares", "fill", "high", "last_trade", "half_done", "sell")

    def __init__(self, shares, fill):
        self.shares = shares
        self.fill = fill              # day index of the purchase fill (day 0)
        self.high = -np.inf           # highest adjusted close since the fill day, fill day included
        self.last_trade = fill
        self.half_done = False        # SPLIT: the half sale has filled
        self.sell = None              # waiting sale: None | ("half"|"all", reason)


class _Order:
    __slots__ = ("j", "code", "day", "kind", "amount")

    def __init__(self, j, code, day, kind, amount):
        self.j, self.code, self.day, self.kind, self.amount = j, code, day, kind, amount

    def key(self):
        return (self.day, _RANK[self.kind], self.code)


def simulate(m: Market, cfg: Config, end: int | None = None) -> Result:
    """Run the registered rules from m.start through the close of day index `end` (default: last day)."""
    n = len(m.dates)
    end = n - 1 if end is None else int(end)
    if not m.start <= end < n:
        raise ValueError(f"end must be in {m.start}..{n - 1}")
    rng = np.random.default_rng(cfg.seed)
    codes = list(m.codes)
    order = sorted(range(len(codes)), key=lambda j: codes[j])   # column indices in code order
    rank = np.empty(len(codes), dtype=np.int64)
    rank[order] = np.arange(len(codes))
    last_sale = np.full(len(codes), -10 ** 9, dtype=np.int64)     # fill day of the last full sale
    w = float(cfg.share)
    rule = cfg.exit_rule
    hi15, hi25 = 1.0 - spec.T15, 1.0 - spec.T25

    cash, core_sh = 1.0, 0.0
    pos: dict = {}                    # column -> _Pos
    pend: list = []                   # waiting purchases
    core_in = True
    switch_wait = False               # a trend switch decided but its 0050 trade not yet done
    started = False
    trades: list = []
    counts = {"buys": 0, "sells": 0, "halts": 0, "switches": 0}
    k = end - m.start + 1
    out = {x: np.empty(k) for x in ("value", "cash", "core", "stocks")}

    def trade(t, code, side, amount, rate, reason):
        trades.append(Trade(m.dates[t], code, side, amount, amount * rate, reason))

    for t in range(m.start, end + 1):
        # ---------------- open ----------------
        if t == m.start or m.dates[t][:7] != m.dates[t - 1][:7]:
            want_in = not bool(m.trend_out[t]) if cfg.trend else True
            if t == m.start:
                core_in = want_in
                started = not want_in          # starting in cash: no start trade, no switch
            elif want_in != core_in:
                core_in = want_in
                switch_wait = not switch_wait  # counted at its 0050 trade; reversed before any 0050 open = none
        copen = m.core_open[t]
        core_ok = bool(np.isfinite(copen))
        # (a) trend out: sell all 0050
        if core_ok and not core_in:
            if core_sh > 0:
                g = core_sh * copen
                cash += g * CORE_KEEP
                core_sh = 0.0
                trade(t, CORE, "core_sell", g, CORE_RATE, "trend")
            if switch_wait:
                counts["switches"] += 1
                switch_wait = False
        # (b) stock sales
        for j in sorted(pos, key=lambda j: rank[j]):
            p = pos[j]
            if p.sell is None:
                continue
            o = m.aopen[t, j]
            if not np.isfinite(o) or m.locked_dn[t, j]:
                continue
            what, reason = p.sell
            sh = p.shares / 2.0 if what == "half" else p.shares
            g = sh * o
            cash += g * STOCK_KEEP
            trade(t, codes[j], "sell", g, STOCK_RATE, reason)
            counts["sells"] += 1
            p.sell = None
            if what == "half":
                p.shares -= sh
                p.half_done = True
            else:
                del pos[j]
                last_sale[j] = t
        # (c) stock purchases, paid in turn: cash first, the shortfall from 0050
        keep = []
        for od in sorted(pend, key=_Order.key):
            j = od.j
            o = m.aopen[t, j]
            if not np.isfinite(o) or m.locked_up[t, j]:
                if t - od.day < spec.BUY_WAIT:
                    keep.append(od)
                continue
            if cash >= od.amount:
                pay = od.amount
                cash -= pay
            else:
                pay = cash
                cash = 0.0
                short = od.amount - pay
                if core_ok and core_sh > 0:
                    vc = core_sh * copen
                    g = short if vc > short else vc
                    core_sh = core_sh - g / copen if vc > short else 0.0
                    pay += g * CORE_KEEP
                    trade(t, CORE, "core_sell", g, CORE_RATE, "fund")
            if pay <= 0.0:
                continue                       # nothing to pay with: no purchase, the order ends
            pos[j] = _Pos(pay * BUY_KEEP / o, t)
            trade(t, codes[j], "buy", pay, BUY_RATE, od.kind)
            counts["buys"] += 1
        pend = keep
        # (d) remaining cash into 0050 when the core is in
        if core_ok and core_in:
            reason = "trend" if switch_wait else ("proceeds" if started else "start")
            if cash > 0:
                core_sh += cash * BUY_KEEP / copen
                trade(t, CORE, "core_buy", cash, BUY_RATE, reason)
                cash = 0.0
            if switch_wait:
                counts["switches"] += 1
                switch_wait = False
            started = True

        # ---------------- close ----------------
        adj = m.adj[t]
        for j in sorted(pos, key=lambda j: rank[j]):
            p = pos[j]
            c = adj[j]
            if m.traded[t, j]:
                p.last_trade = t
            if t - p.last_trade >= spec.HALT_DAYS:
                g = p.shares * c
                cash += g * STOCK_KEEP
                trade(t, codes[j], "sell", g, STOCK_RATE, "halt")
                counts["halts"] += 1
                del pos[j]                     # a waiting sale is cancelled; no buy-back window
                continue
            if c > p.high:
                p.high = c
            if rule == "T15":
                if p.sell is None and c <= p.high * hi15:
                    p.sell = ("all", "exit")
            elif rule == "MA60":
                if p.sell is None and c < m.ma60[t, j]:
                    p.sell = ("all", "exit")
            elif rule == "SPLIT":
                if p.sell is None or p.sell[0] == "half":
                    if c <= p.high * hi25:
                        p.sell = ("all", "exit")
                    elif p.sell is None and not p.half_done and c <= p.high * hi15:
                        p.sell = ("half", "half")
            else:  # HOLD250
                if p.sell is None and t - p.fill == spec.HOLD_DAYS - 1:
                    p.sell = ("all", "hold250")
        stock_val = 0.0
        for j, p in pos.items():
            stock_val += p.shares * adj[j]
        core_val = core_sh * m.core_close[t]
        total = cash + core_val + stock_val
        i = t - m.start
        out["value"][i], out["cash"][i], out["core"][i], out["stocks"][i] = total, cash, core_val, stock_val

        # candidates, slots and the draw
        if stock_val >= total * w:
            continue                           # at the cap: no free slot, no generator call
        slots = spec.MAX_POS - len(pos) - len(pend)
        if slots <= 0:
            continue
        busy = set(pos) | {od.j for od in pend}
        rb = []
        if cfg.rebuy:
            age = t - last_sale
            idx = np.flatnonzero(m.rebuy_ok[t] & (age >= 1) & (age <= spec.REBUY_WINDOW))
            rb = sorted((j for j in idx if j not in busy), key=lambda j: rank[j])
        rbs = set(rb)
        new = sorted((j for j in np.flatnonzero(m.cand[t]) if j not in busy and j not in rbs),
                     key=lambda j: rank[j])
        amount = total * w / spec.MAX_POS
        for group, kind in ((rb, "rebuy"), (new, "entry")):
            if slots <= 0 or not group:
                continue
            if len(group) > slots:
                group = [group[x] for x in rng.choice(len(group), slots, replace=False)]
            for j in group:
                pend.append(_Order(int(j), codes[j], t, kind, amount))
            slots -= len(group)

    return Result(dates=list(m.dates[m.start:end + 1]), value=out["value"], cash=out["cash"],
                  core=out["core"], stocks=out["stocks"], trades=trades, n_halt=counts["halts"],
                  counts=counts)
