"""Joining the two price histories of a stock that moved between the OTC and the listed market.

Used only by `daily.state.build` (research and backtest never join). The old market's rows are scaled so
that the joined adjusted close returns, from the old market's last trade to the new market's first, the
ratio of the two actual closes; the rows are aligned to the current market's sessions.
"""
from __future__ import annotations

import dataclasses

from twsig.panel import Panel

MAX_GAP = 10                 # at most this many current-market sessions between the two histories
TABLES = ("adj", "close", "traded", "univ", "adj_open")
SCALED = ("adj", "adj_open")


def _traded_dates(P: Panel, code: str, date: str):
    if code not in P.codes:
        return P.dates[:0]
    t = P.traded[code]
    return P.dates[t.values.astype(bool) & (P.dates <= date)]


def seam(P_cur: Panel, P_old: Panel, code: str, date: str, cur_actions: set, old_actions: set) -> "dict | str":
    """{"first", "last_old", "k"} when the two histories of `code` (rows on or before `date`) can be joined,
    else the reason: "gap", "action at the seam", "no earlier history" (or "no current history")."""
    cur = _traded_dates(P_cur, code, date)
    if not len(cur):
        return "no current history"
    first = str(cur[0])
    old = _traded_dates(P_old, code, date)
    old = old[old < first]
    if not len(old):
        return "no earlier history"
    last_old = str(old[-1])
    between = int(((P_cur.dates > last_old) & (P_cur.dates < first)).sum())
    if between > MAX_GAP:
        return "gap"
    if first in cur_actions or any(d > last_old for d in old_actions):
        return "action at the seam"
    k = (float(P_cur.adj.at[first, code]) / float(P_cur.close.at[first, code])
         * float(P_old.close.at[last_old, code]) / float(P_old.adj.at[last_old, code]))
    return {"first": first, "last_old": last_old, "k": k}


def patched(P_cur: Panel, P_old: Panel, code: str, s: dict) -> Panel:
    """A shallow copy of `P_cur` whose adj, close, traded, univ and adj_open are copies with the rows of `code`
    before s["first"] taken from the old market (adj and adj_open times s["k"]). `P_cur` is not changed."""
    n = int(P_cur.dates.searchsorted(s["first"]))
    col = int(P_cur.codes.get_loc(code))
    out = {}
    for t in TABLES:
        new = getattr(P_cur, t).copy()
        old = getattr(P_old, t)[code]
        if t == "adj":                         # carried, over both calendars, onto current-market sessions
            old = old.reindex(P_old.dates.union(P_cur.dates)).ffill()      # the old market lacks
        old = old.reindex(P_cur.dates)
        if new.dtypes.iloc[col] == bool:
            vals = old.fillna(False).values.astype(bool)
        else:
            vals = old.values.astype(float)
            if t in SCALED:
                vals = vals * s["k"]
        new.iloc[:n, col] = vals[:n]
        out[t] = new
    return dataclasses.replace(P_cur, **out)

