"""Replay: an account that follows the daily list day by day, written as ledger events.

`follow` drives `plan.decide` and `plan.settle` (exact mode) over a backtest `Market` and records every fill
as a `ledger` event. It exists to prove that the daily rules and the account book give the same account values
as the registered backtest engine (`backtest.engine.simulate`). It computes no rule of its own: it only says
which orders are waiting, which may fill at an open, and when a position has stopped trading.

Two sets of numbers are kept. The running tallies (cash, 0050 shares, positions) follow the engine's arithmetic
operation for operation and drive every decision and value. A mirror of the ledger's lots follows the ledger's
own arithmetic (lot shares minus first-in first-out takes), so that a sale that clears a position can be written
with exactly the shares the book holds: one `sell` event per remaining lot, each of which the book takes whole.
"""
from __future__ import annotations

import math

import numpy as np

from twsig import ledger
from twsig.backtest import engine, spec
from twsig.backtest.market import CORE, Market
from twsig.daily import plan

SETTINGS = {**ledger.DEFAULT_SETTINGS, "whole_shares": False}


class _Book:
    """The events written so far and a mirror of the ledger's open lots, per code, in its arithmetic."""

    def __init__(self, settings):
        self.events: list = []
        self.lots: dict = {}          # code -> [[buy_date, lot, shares], ...] with shares > 0
        self.fee_rate = settings["fee_rate"]

    def write(self, ev):
        ev["seq"] = len(self.events) + 1
        self.events.append(ev)

    def costs(self, g, keep):
        """(fee, tax, net) of a sale worth g whose net is g * keep: the ledger moves cash by g - fee - tax."""
        net = g * keep
        fee = g * self.fee_rate
        return fee, max(0.0, g - net - fee), net

    def buy(self, date, code, shares, price, fee, source):
        name = f"L{len(self.events) + 1}"
        self.write({"type": "buy", "date": date, "lot": name, "code": code, "shares": shares, "price": price,
                    "fee": fee, "source": source})
        self.lots.setdefault(code, []).append([date, name, shares])

    def held(self, code):
        return sum(l[2] for l in self.lots.get(code, ()))

    def sell(self, date, code, shares, price, keep, plan_date, whole):
        """Write a sale; `whole` (or shares not below what the book holds) sells every lot, one event each."""
        lots = sorted(self.lots.get(code, ()), key=lambda l: (l[0], l[1]))
        if whole or shares >= self.held(code):
            for l in lots:
                fee, tax, _ = self.costs(l[2] * price, keep)
                self.write({"type": "sell", "date": date, "code": code, "shares": l[2], "price": price,
                            "fee": fee, "tax": tax, "plan_date": plan_date})
            self.lots.pop(code, None)
            return
        fee, tax, _ = self.costs(shares * price, keep)
        self.write({"type": "sell", "date": date, "code": code, "shares": shares, "price": price,
                    "fee": fee, "tax": tax, "plan_date": plan_date})
        left = shares
        for l in lots:                       # ledger.book: take = min(lot, left) in (buy_date, lot) order
            take = min(l[2], left)
            l[2] -= take
            left -= take
            if left == 0:
                break
        self.lots[code] = [l for l in self.lots[code] if l[2] > 0]


def _check_trend_months(m: Market):
    for t in range(1, len(m.dates)):
        if m.dates[t][:7] == m.dates[t - 1][:7] and bool(m.trend_out[t]) != bool(m.trend_out[t - 1]):
            raise ValueError(f"trend_out changes inside the month {m.dates[t][:7]} (on {m.dates[t]}); "
                             "the trend state holds for whole months")


def follow(m: Market, cfg: engine.Config, end: "int | None" = None) -> dict:
    """Follow the list from m.start through the close of day index `end` (default: the last day)."""
    if cfg.exit_rule != "MA60":
        raise ValueError(f"replay supports exit_rule 'MA60' only, got {cfg.exit_rule!r}")
    n = len(m.dates)
    end = n - 1 if end is None else int(end)
    if not m.start <= end < n:
        raise ValueError(f"end must be in {m.start}..{n - 1}")
    if cfg.trend:
        _check_trend_months(m)
    rng = np.random.default_rng(cfg.seed)
    codes = list(m.codes)
    col = {c: j for j, c in enumerate(codes)}
    rank = {j: r for r, j in enumerate(sorted(range(len(codes)), key=lambda j: codes[j]))}
    settings = {**SETTINGS, "stock_share": cfg.share, "trend_rule": bool(cfg.trend)}
    keep_stock = 1.0 - settings["fee_rate"] - settings["tax_stock"]
    keep_core = 1.0 - settings["fee_rate"] - settings["tax_etf"]

    bk = _Book(settings)
    first = m.dates[m.start]
    bk.write({"type": "settings", "date": first, **{k: settings[k] for k in ledger.DEFAULT_SETTINGS}})
    bk.write({"type": "cash", "date": first, "amount": 1.0, "note": "replay start"})

    # running tallies, updated only from what settle returns (the engine's arithmetic, operation for operation)
    cash, core_sh = 1.0, 0.0
    pos: dict = {}            # column -> {"shares", "last_trade", "sell": signal date or None}; engine dict order
    pend: list = []           # waiting purchases: {"j", "code", "day", "kind", "amount"}
    last_sale = np.full(len(codes), -10 ** 9, dtype=np.int64)
    counts = {"buys": 0, "sells": 0, "halts": 0}
    value = np.empty(end - m.start + 1)

    for t in range(m.start, end + 1):
        date = m.dates[t]
        # ---------------- open ----------------
        core_in = not bool(m.trend_out[t]) if cfg.trend else True
        copen = float(m.core_open[t])
        core_price = copen if math.isfinite(copen) else None
        sells = [{"code": codes[j], "shares": p["shares"], "price": float(m.aopen[t, j])}
                 for j, p in pos.items()
                 if p["sell"] is not None and np.isfinite(m.aopen[t, j]) and not m.locked_dn[t, j]]
        buys, waiting = [], []
        for od in pend:
            j = od["j"]
            if np.isfinite(m.aopen[t, j]) and not m.locked_up[t, j]:
                buys.append({"code": od["code"], "amount": od["amount"], "price": float(m.aopen[t, j]),
                             "signal_date": m.dates[od["day"]], "kind": od["kind"]})
            elif t - od["day"] < spec.BUY_WAIT:
                waiting.append(od)
        pend = waiting        # an eligible purchase that settle did not fill ends here (ruling P1)
        core_run = core_sh    # the engine's 0050 tally through this open's trades
        r = plan.settle(cash, core_sh, core_price, core_in, sells, buys, settings)
        cash, core_sh = r["cash"], r["core_shares"]
        for tr in r["trades"]:
            side, code = tr["side"], tr["code"]
            if side == "core_buy":
                core_run += tr["shares"]
                bk.buy(date, code, tr["shares"], tr["price"], tr["cost"],
                       {"kind": "core", "plan_date": None, "idea": None})
            elif side == "buy":
                plan_date = next(b["signal_date"] for b in buys if b["code"] == code)
                bk.buy(date, code, tr["shares"], tr["price"], tr["cost"],
                       {"kind": tr["reason"], "plan_date": plan_date, "idea": None})
                pos[col[code]] = {"shares": tr["shares"], "last_trade": t, "sell": None}
                counts["buys"] += 1
            elif side == "core_sell":
                whole = tr["shares"] == core_run          # a trend sale, or a funding sale of all the 0050
                core_run = 0.0 if whole else core_run - tr["shares"]
                bk.sell(date, code, tr["shares"], tr["price"], keep_core, None, whole)
            else:
                j = col[code]
                bk.sell(date, code, tr["shares"], tr["price"], keep_stock, pos[j]["sell"], True)
                del pos[j]
                last_sale[j] = t
                counts["sells"] += 1

        # ---------------- close ----------------
        adj = m.adj[t]
        for j in sorted(pos, key=rank.__getitem__):
            p = pos[j]
            c = float(adj[j])
            if m.traded[t, j]:
                p["last_trade"] = t
            if t - p["last_trade"] >= spec.HALT_DAYS:
                # the backtest's settlement convention: a stock without trades for HALT_DAYS sessions is sold
                # at that close; no buy-back window starts
                cash += bk.costs(p["shares"] * c, keep_stock)[2]
                bk.sell(date, codes[j], p["shares"], c, keep_stock, None, True)
                counts["halts"] += 1
                del pos[j]
                continue
            if p["sell"] is None and c < m.ma60[t, j]:
                p["sell"] = date
        stock_val = 0.0
        for j, p in pos.items():
            stock_val += p["shares"] * adj[j]
        total = cash + core_sh * m.core_close[t] + stock_val
        value[t - m.start] = total

        rebuy = []
        if cfg.rebuy:
            age = t - last_sale
            rebuy = [codes[j] for j in np.flatnonzero(m.rebuy_ok[t] & (age >= 1) & (age <= spec.REBUY_WINDOW))]
        entry = [codes[j] for j in np.flatnonzero(m.cand[t])]
        d = plan.decide(total, stock_val, cfg.share, [codes[j] for j in pos], [od["code"] for od in pend],
                        rebuy, entry)
        for kind in ("rebuy", "entry"):
            group, slots = d[kind], d[kind + "_slots"]
            if slots <= 0:
                continue
            if len(group) > slots:
                group = [group[x] for x in rng.choice(len(group), slots, replace=False)]
            for code in group:
                pend.append({"j": col[code], "code": code, "day": t, "kind": kind, "amount": d["amount"]})

    want = {codes[j]: p["shares"] for j, p in pos.items()}
    want[CORE] = core_sh
    _check_book(bk.events, cash, want)
    return {"dates": list(m.dates[m.start:end + 1]), "value": value, "events": bk.events, "counts": counts}


def _check_book(events, cash, want):
    """The ledger's book of the written events must agree with the running tallies."""
    book = ledger.book(events)
    held: dict = {}
    for l in book["lots"]:
        held[l["code"]] = held.get(l["code"], 0.0) + l["shares"]
    close = lambda a, b: math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-9)
    if not close(book["cash"], cash) or not all(close(held.get(c, 0.0), want.get(c, 0.0))
                                                 for c in set(held) | set(want)):
        raise RuntimeError(f"replay: ledger book {book['cash']!r} {held!r} differs from tallies {cash!r} {want!r}")
