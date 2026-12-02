"""Buy-back after a 60-day-mean sale (docs/2026-12-02-買回時機-design.md, section 三).

An event is the first 60-day-mean sale of a registered swing trade (`trades.compare`'s entry and
`base_rule`). From the sale open the money sits in the index and is followed for REBUY_HORIZON
sessions. Rule 甲 buys back on the app's rebuy condition (`exitline.rebuy_ok`); rule 乙 also buys
on an extra trigger. After a buy-back the stock is sold on a close below the mean once a close has
been above it, or, before that, on a close below the lowest close since the sale (a failed
rebound, after which the buy-back window stays open).
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from twsig import config
from twsig.backtest import spec
from twsig.panel import Panel
from twsig.signals import exitline
from twsig.studies import swing
from twsig.studies.swing import CB, CS, ENTRY_DAYS, H, MB, MS, mdd
from twsig.timing import settings
from twsig.timing.trades import _next, base_rule

COLUMNS = ["date", "code", "sample", "year", "R_a", "D_a", "R_b", "D_b",
           "buy_a", "buy_b", "ratio_a", "ratio_b", "failed_b"]


@dataclass(frozen=True)
class Event:
    """Signal index t, entry e, sale index s (the open where the sale fills), the sale date, the
    sample holding the sale day and day s + REBUY_HORIZON, and the sale year."""
    code: str
    ci: int
    t: int
    e: int
    s: int
    date: str
    sample: str
    year: str


def _index(P: Panel, index) -> np.ndarray:
    if isinstance(index, pd.Series):
        return pd.Series(index, dtype=float).reindex(P.dates).values
    idx = np.asarray(index, dtype=float)
    if idx.shape != (len(P.dates),):
        raise ValueError(f"index has shape {idx.shape}, the panel {len(P.dates)} dates")
    return idx


def _arrays(P: Panel) -> dict:
    aopen = P.adj_open.values
    return dict(adj=P.adj.values, aopen=aopen, ma=exitline.ma60(P.adj).values,
                buy_ok=np.isfinite(aopen) & ~P.locked_up.fillna(False).values.astype(bool),
                sell_ok=np.isfinite(aopen) & ~P.locked_dn.fillna(False).values.astype(bool),
                univ=P.univ.fillna(False).values.astype(bool))


def events(P: Panel, samples: dict) -> list[Event]:
    """The first 60-day-mean sale of every swing trade whose REBUY_HORIZON sessions after the sale
    are in the data with finite prices and index (P's total-return index) and inside a sample.
    Overlapping trades of one code that sell on the same open give one event (the earliest signal)."""
    sig = swing.signals(P).values
    dates, codes, n = list(P.dates), list(P.codes), len(P.dates)
    idx = pd.Series(P.idx[config.TR_INDEX], dtype=float).reindex(P.dates).values
    x = _arrays(P)
    adj, aopen = x["adj"], x["aopen"]
    exit_ = base_rule(P).exit
    out, seen = [], set()
    for t, ci in zip(*np.nonzero(sig)):                # by signal day, so the earliest t comes first
        t, ci = int(t), int(ci)
        end = t + H
        if end >= n:
            continue
        e = _next(x["buy_ok"][:, ci], t + 1, t + ENTRY_DAYS)
        if e is None or not np.all(np.isfinite(adj[e:end + 1, ci] / aopen[e, ci])):
            continue
        hit = np.flatnonzero(exit_[e:end + 1, ci])
        if not len(hit):
            continue
        s = _next(x["sell_ok"][:, ci], e + int(hit[0]) + 1, end)
        if s is None:
            continue
        f = s + settings.REBUY_HORIZON
        if f >= n or not (np.all(np.isfinite(adj[s:f + 1, ci])) and np.all(np.isfinite(idx[s:f + 1]))):
            continue
        name = swing._sample(dates[s], dates[f], samples)
        if name is None or (ci, s) in seen:
            continue
        seen.add((ci, s))
        out.append(Event(code=codes[ci], ci=ci, t=t, e=e, s=s, date=dates[s], sample=name,
                         year=dates[s][:4]))
    return out


def rule_a(P: Panel) -> np.ndarray:
    """Rule 甲 at each close (dates x codes): the app's buy-back condition."""
    return exitline.rebuy_ok(P.univ.fillna(False).astype(bool), P.adj).values


def _simulate(x: dict, idx: np.ndarray, ev: Event, trigger, a: np.ndarray) -> dict:
    ci, s = ev.ci, ev.s
    E = s + settings.REBUY_HORIZON
    last = min(s + spec.REBUY_WINDOW, E - 1)            # the last close that may trigger a buy
    adj, aopen, ma = x["adj"][:, ci], x["aopen"][:, ci], x["ma"][:, ci]
    buy_ok, sell_ok = x["buy_ok"][:, ci], x["sell_ok"][:, ci]
    fire = a[:, ci].copy()
    if trigger is not None:
        fire |= trigger & x["univ"][:, ci]
    units = (1 - MB) / idx[s]                            # index units bought at close s
    vals = [units * idx[s]]
    cur = s                                              # the last close in vals
    buys = failed = 0
    first_buy, first_ratio = None, np.nan
    k, scan = s + 1, True
    while True:
        q = None
        while scan and k <= last:
            if fire[k]:
                q = _next(buy_ok, k + 1, min(k + spec.BUY_WAIT, E))
                if q is not None:
                    break
            k += 1
        if q is None:                                    # in the index to the end
            vals.extend(units * idx[cur + 1:E + 1])
            final = vals[-1] * (1 - MS)
            break
        vals.extend(units * idx[cur + 1:q])              # the index is sold at close q - 1
        shares = units * idx[q - 1] * (1 - MS) * (1 - CB) / aopen[q]
        buys += 1
        if first_buy is None:
            first_buy, first_ratio = q - s, aopen[q] / aopen[s]
        low = np.min(adj[s:q])
        confirmed = bool(adj[k] > ma[k])
        sale = kind = None
        for j in range(q, E):
            if not confirmed and adj[j] > ma[j]:
                confirmed = True
            if confirmed and adj[j] < ma[j]:
                kind = "mean"
            elif not confirmed and adj[j] < low:
                kind = "failed"
            else:
                continue
            sale = _next(sell_ok, j + 1, E)
            break
        if sale is None:                                 # held to the end
            vals.extend(shares * adj[q:E + 1])
            final = vals[-1] * (1 - CS)
            break
        vals.extend(shares * adj[q:sale])
        units = shares * aopen[sale] * (1 - CS) * (1 - MB) / idx[sale]
        cur = sale - 1
        if kind == "failed":
            failed += 1
            k = sale + 1
        else:
            scan = False
    v = np.asarray(vals, dtype=float)
    assert len(v) == E - s + 1
    return dict(R=float(final - 1.0), D=mdd(v), buys=buys, first_buy=first_buy,
                first_ratio=float(first_ratio), failed=failed)


def _need_index(idx: np.ndarray, evs) -> None:
    """Raise ValueError unless the index has a value on every close s..s+REBUY_HORIZON of the events."""
    for ev in evs:
        w = idx[ev.s:ev.s + settings.REBUY_HORIZON + 1]
        if len(w) != settings.REBUY_HORIZON + 1 or not np.all(np.isfinite(w)):
            raise ValueError(f"the index has no value on some of the {settings.REBUY_HORIZON} sessions after "
                             f"{ev.date} (event {ev.code}; is it keyed by the panel's date strings?)")


def _trigger(trigger, n: int):
    if trigger is None:
        return None
    t = np.asarray(trigger)
    if t.dtype != bool:                                 # a missing value is no trigger
        t = np.nan_to_num(t.astype(float), nan=0.0).astype(bool)
    if t.shape != (n,):
        raise ValueError(f"trigger has shape {t.shape}, the panel {n} dates")
    return t


def simulate(P: Panel, index: np.ndarray, ev: Event, trigger: np.ndarray | None, a: np.ndarray) -> dict:
    """One event from the sale open to s + REBUY_HORIZON. `index` (aligned to P.dates) holds the money
    out of the stock; `a` is rule 甲 (dates x codes); `trigger` (one flag per date, or None) is the
    extra trigger of rule 乙, counted on closes where the stock is in the universe.
    Returns R, D (drawdown of the daily value path), buys, first_buy (sessions from the sale to the
    first buy-back, None if none), first_ratio (its adjusted open over the sale's, nan if none) and
    failed (sales after a failed rebound)."""
    a = np.asarray(a, dtype=bool)
    if a.shape != P.adj.shape:
        raise ValueError(f"rule array has shape {a.shape}, the panel {P.adj.shape}")
    idx = _index(P, index)
    _need_index(idx, [ev])
    return _simulate(_arrays(P), idx, ev, _trigger(trigger, len(P.dates)), a)


def compare_events(P: Panel, index, evs: list[Event], triggers: dict[int, np.ndarray] | None) -> pd.DataFrame:
    """One row per event (columns COLUMNS): rule 甲 (`_a`) and rule 乙 with the event's trigger
    (`_b`; `triggers` is keyed by the event's position in `evs`, a missing key is no trigger)."""
    x, idx, a, n = _arrays(P), _index(P, index), rule_a(P), len(P.dates)
    _need_index(idx, evs)
    triggers = triggers or {}
    rows = []
    for i, ev in enumerate(evs):
        ra = _simulate(x, idx, ev, None, a)
        rb = _simulate(x, idx, ev, _trigger(triggers.get(i), n), a)
        rows.append(dict(date=ev.date, code=ev.code, sample=ev.sample, year=ev.year,
                         R_a=ra["R"], D_a=ra["D"], R_b=rb["R"], D_b=rb["D"],
                         buy_a=ra["first_buy"], buy_b=rb["first_buy"],
                         ratio_a=ra["first_ratio"], ratio_b=rb["first_ratio"], failed_b=rb["failed"]))
    return pd.DataFrame(rows, columns=COLUMNS)
