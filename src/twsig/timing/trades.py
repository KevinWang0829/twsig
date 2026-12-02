"""Trade harness: a timing rule against the 60-day-mean exit on the registered swing trades.

The trade set, entry, evaluation window, costs, money after a sale and sample membership follow
`swing.trades` exactly; the base column set equals its `_MA60` columns. A rule may change when a
trade is bought (skip, wait_buy) and when it is sold (exit, floor, wait_sell).
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from twsig import stats
from twsig.panel import Panel
from twsig.signals import exitline
from twsig.studies import swing
from twsig.studies.swing import CB, CS, ENTRY_DAYS, H, MB, MS, mdd
from twsig.timing import settings

COLUMNS = ["date", "code", "sample", "year", "R_base", "D_base", "x_base", "days_base",
           "R_v", "D_v", "x_v", "days_v", "entered_v", "R_mkt", "D_mkt"]


@dataclass(frozen=True)
class Rule:
    """Arrays are dates x codes booleans aligned to the panel.
    exit: on a close, sell a held position at the next open.
    floor: also sell when the adjusted close falls this fraction below its highest since entry.
    skip: on the signal day, do not buy; the money sits in the index.
    wait_buy / wait_sell: a purchase / sale due at this session's open moves once to the next open
    that can trade."""
    exit: np.ndarray
    floor: float | None = None
    skip: np.ndarray | None = None
    wait_buy: np.ndarray | None = None
    wait_sell: np.ndarray | None = None


def base_rule(P: Panel) -> Rule:
    """The registered 60-day-mean exit: sell after a close below the mean."""
    return Rule(exit=(P.adj < exitline.ma60(P.adj)).values)


def _flags(a, shape) -> np.ndarray | None:
    if a is None:
        return None
    a = np.asarray(a, dtype=bool)
    if a.shape != shape:
        raise ValueError(f"rule array has shape {a.shape}, the panel {shape}")
    return a


def _next(ok: np.ndarray, start: int, stop: int) -> int | None:
    """First q in start..stop where ok[q]."""
    hit = np.flatnonzero(ok[start:stop + 1])
    return start + int(hit[0]) if len(hit) else None


def _walk(e, end, adj, aopen, sell_ok, idx, exit_, floor, wait_sell):
    """One position bought at the open of e and evaluated to end (arrays are this stock's columns).
    Returns R, D, exited, days held, as `swing._exit`."""
    p0 = aopen[e]
    path = adj[e:end + 1] / p0
    cond = exit_[e:end + 1]
    if floor is not None:
        cond = cond | (path <= exitline.trailing_line(path, floor))
    hit = np.flatnonzero(cond)
    j = _next(sell_ok, e + hit[0] + 1, end) if len(hit) else None
    if j is not None and wait_sell is not None and wait_sell[j]:
        j = _next(sell_ok, j + 1, end)
    if j is None:
        v = path * (1 - CB)
        return v[-1] * (1 - CS) - 1.0, mdd(v), 0, end - e + 1
    sale = aopen[j] / p0 * (1 - CB) * (1 - CS)
    mk = sale * (1 - MB) * idx[j:end + 1] / idx[j]
    v = np.concatenate([path[:j - e] * (1 - CB), mk])
    return mk[-1] * (1 - MS) - 1.0, mdd(v), 1, j - e


def compare(P: Panel, index: pd.Series, rule: Rule, samples: dict) -> pd.DataFrame:
    """One row per swing trade (columns COLUMNS): the 60-day-mean exit (`_base`) and `rule` (`_v`).
    `index` holds the money after a sale and when a variant does not buy, and is the market
    comparison; `samples` is {name: (start, end)} as in `swing.trades`. A variant that skips the
    trade, cannot buy within ENTRY_DAYS (after its one postponement), or whose path has a gap earns
    the market (entered_v False)."""
    shape = P.adj.shape
    exit_v = _flags(rule.exit, shape)
    skip, wait_buy, wait_sell = (_flags(a, shape) for a in (rule.skip, rule.wait_buy, rule.wait_sell))
    exit_b = base_rule(P).exit
    sig = swing.signals(P).values
    dates, codes, n = list(P.dates), list(P.codes), len(P.dates)
    idx = pd.Series(index, dtype=float).reindex(P.dates).values
    swing._need_index(idx, dates, np.nonzero(sig)[0])
    adj, aopen = P.adj.values, P.adj_open.values
    buy_ok = np.isfinite(aopen) & ~P.locked_up.fillna(False).values.astype(bool)
    sell_ok = np.isfinite(aopen) & ~P.locked_dn.fillna(False).values.astype(bool)
    rows = []
    for t, ci in zip(*np.nonzero(sig)):
        end = t + H
        if end >= n:
            continue
        d0 = dates[t]
        s = swing._sample(d0, dates[end], samples)
        if s is None:
            continue
        e = _next(buy_ok[:, ci], t + 1, t + ENTRY_DAYS)
        if e is None or not np.all(np.isfinite(adj[e:end + 1, ci] / aopen[e, ci])):
            continue
        a, o, ok = adj[:, ci], aopen[:, ci], sell_ok[:, ci]
        R_mkt = idx[end] / idx[t] * (1 - MB) * (1 - MS) - 1.0
        D_mkt = mdd(idx[t:end + 1] / idx[t])
        Rb, Db, xb, nb = _walk(e, end, a, o, ok, idx, exit_b[:, ci], None, None)
        ev = None if skip is not None and skip[t, ci] else e
        if ev is not None and wait_buy is not None and wait_buy[ev, ci]:
            ev = _next(buy_ok[:, ci], ev + 1, t + ENTRY_DAYS)
        if ev is not None and not np.all(np.isfinite(a[ev:end + 1] / o[ev])):
            ev = None
        if ev is None:
            Rv, Dv, xv, nv = R_mkt, D_mkt, 0, 0
        else:
            Rv, Dv, xv, nv = _walk(ev, end, a, o, ok, idx, exit_v[:, ci], rule.floor,
                                   None if wait_sell is None else wait_sell[:, ci])
        rows.append(dict(date=d0, code=codes[ci], sample=s, year=d0[:4],
                         R_base=Rb, D_base=Db, x_base=xb, days_base=nb,
                         R_v=Rv, D_v=Dv, x_v=xv, days_v=nv, entered_v=ev is not None,
                         R_mkt=R_mkt, D_mkt=D_mkt))
    return pd.DataFrame(rows, columns=COLUMNS)


def summary(df: pd.DataFrame, sample: str) -> dict:
    """Counts, the clustered mean of R_v - R_base by year, the mean returns and drawdowns, and the
    share of trades whose return the rule changed."""
    g = df[df["sample"] == sample]
    d = stats.cluster_mean(g.R_v - g.R_base, g.year)
    return dict(n=int(len(g)), clusters=d["clusters"], d_mean=d["mean"], d_t=d["t"],
                R_base=float(g.R_base.mean()), R_v=float(g.R_v.mean()),
                D_base=float(g.D_base.mean()), D_v=float(g.D_v.mean()),
                changed=float((g.R_v != g.R_base).mean()))


def verdict(design: dict, holdout: dict) -> tuple[str, dict]:
    """c1: development mean gain > 0 with t >= 2; c2: second-check mean gain > 0 and at least half the
    development one; c3: in both, the mean drawdown no more than DD_SLACK deeper than the base's."""
    d, h = design["d_mean"], holdout["d_mean"]
    c1 = bool(d > 0 and design["d_t"] >= 2)
    c2 = bool(h > 0 and h >= 0.5 * d)
    c3 = bool(all(x["D_v"] >= x["D_base"] - settings.DD_SLACK for x in (design, holdout)))
    return ("通過" if (c1 and c2 and c3) else "不通過"), dict(c1=c1, c2=c2, c3=c3)
