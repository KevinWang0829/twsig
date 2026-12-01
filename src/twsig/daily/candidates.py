"""The day's candidates and revenue ranking from the listed panel, and the facts the plan file needs from it.

New candidates are the backtest's own condition (`backtest.market.build`: a 120-day high by `studies.swing.signals`
and the latest public revenue at its 12-month high, `signals.revenue.ratio_asof >= 1`), read on the plan date.
The rank percentile is the daily state's (`daily.stocks._revenue`). Only rows dated on or before the date are
read. Candidates and the ranking use the listed market only.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd

from twsig import config
from twsig.panel import Panel
from twsig.signals import exitline, revenue
from twsig.studies import swing

SESSIONS = 6            # the plan date and the five sessions before it (purchase wait spec.BUY_WAIT = 5)


def _f(x):
    return None if x is None or pd.isna(x) else float(x)


def _name(names: dict, code) -> str:
    v = names.get(code)
    return v if isinstance(v, str) else ""


def build(P: Panel, date: str, names: dict, watch=()) -> dict:
    """What the listed panel says on `date` (a session of `P`):

    `sessions`: `date` and up to five listed sessions before it, oldest first; `core_close`: 0050's close on
    `date` (None without one); `entry`: the new candidates by code, {code, name, close, ratio, rank_pct};
    `ranking`: every stock in the universe on `date` with a revenue ratio, by ratio (largest first) then code,
    {code, name, ratio, rank_pct, close, line_distance = adjusted close / 60-session mean - 1 or None};
    `closes`: {code: last close on or before `date`} for the codes of `watch` the listed panel has;
    `names`: {code: name from `names`, "" when it has none} for every code of `watch`."""
    if P.market != "twse":
        raise ValueError("candidates use the listed market only")
    if date not in P.dates:
        raise ValueError(f"{date} is not a session of the listed panel")
    pos = int(P.dates.get_loc(date))
    P_adj, close = P.adj.iloc[:pos + 1], P.close.iloc[:pos + 1]
    ratio = revenue.ratio_asof(P).loc[date]
    cand = (swing.signals(P).loc[date] & (ratio >= 1.0)).fillna(False).astype(bool)
    univ = P.univ.loc[date].fillna(False).astype(bool)
    pool = np.sort(ratio[univ.values].dropna().values)

    def rank(r):
        return None if r is None or not len(pool) else _f(100.0 * np.searchsorted(pool, r, side="right") / len(pool))

    today = close.loc[date]
    entry = []
    for code in sorted(cand.index[cand.values]):
        r = _f(ratio[code])
        entry.append({"code": str(code), "name": _name(names, code), "close": _f(today[code]), "ratio": r,
                      "rank_pct": rank(r)})
    ma = exitline.ma60(P_adj).iloc[-1]
    ranking = []
    for code in univ.index[univ.values & ratio.notna().values]:
        r = _f(ratio[code])
        m = _f(ma[code])
        ranking.append({"code": str(code), "name": _name(names, code), "ratio": r, "rank_pct": rank(r),
                        "close": _f(today[code]),
                        "line_distance": None if m is None else float(P_adj[code].iloc[-1] / m - 1.0)})
    ranking.sort(key=lambda x: (-x["ratio"], x["code"]))
    carried = close.ffill().iloc[-1]
    closes = {c: float(carried[c]) for c in sorted(set(watch)) if c in P.codes and pd.notna(carried[c])}
    core = config.CORE_ETF
    return {"date": date, "sessions": [str(d) for d in P.dates[max(0, pos - SESSIONS + 1):pos + 1]],
            "core_close": _f(today[core]) if core in P.codes else None,
            "entry": entry, "ranking": ranking, "closes": closes,
            "names": {c: _name(names, c) for c in sorted(set(watch))}}


def _open(path: Path):
    """A read-only connection, or None when the database file does not exist."""
    path = Path(path)
    if not path.exists():
        return None
    return sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=60)


def names(db_path) -> dict:
    """code -> name from the database's `info` table; {} when the database or the table does not exist.
    Any other database error is raised."""
    con = _open(db_path)
    if con is None:
        return {}
    try:
        rows = con.execute("SELECT code, name FROM info ORDER BY code").fetchall()
    except sqlite3.OperationalError as e:
        if "no such table" not in str(e):
            raise
        return {}
    finally:
        con.close()
    return {c: (n if isinstance(n, str) else "") for c, n in rows}


def actions_on(db_paths: dict, codes_by_market: dict, date: str) -> list:
    """[{"code", "market", "kind", "date"}]: rows of each market's `actions` table dated `date` for that market's
    codes, sorted by code, market and kind. A database or table that does not exist is skipped; any other
    database error is raised."""
    out = set()
    for market, path in db_paths.items():
        codes = sorted(set(codes_by_market.get(market) or ()))
        if not codes:
            continue
        con = _open(path)
        if con is None:
            continue
        try:
            marks = ",".join("?" * len(codes))
            rows = con.execute(f"SELECT date, code, kind FROM actions WHERE date=? AND code IN ({marks})",
                               (date, *codes)).fetchall()
        except sqlite3.OperationalError as e:
            if "no such table" not in str(e):
                raise
            rows = []
        finally:
            con.close()
        out.update((c, market, k, d) for d, c, k in rows)
    return [{"code": c, "market": m, "kind": k, "date": d} for c, m, k, d in sorted(out)]
