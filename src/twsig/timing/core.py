"""The 0050-level direction: holding or leaving the core position by the market state, simulated on the
total-return index and compared with the long-term trend rule (`trend.state`) and with always holding.

A state is decided at a session's close and trades at that close; the session's own return follows
the state before the change. Every state uses only US closes dated strictly before the session
(`state.vix`, `state.rate`) or, for the trend rule, index closes before the session's month.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from twsig.config import FEE, TAX_ETF
from twsig.signals import trend
from twsig.timing import state
from twsig.timing.rules import parse

CORE = {"freq": "daily", "vix": 30.0, "back": 20.0, "rate": "none"}
WAYS = ("rule", "trend", "hold")
SELL, BUY = 1 - FEE - TAX_ETF, 1 - FEE


def _params(params: dict | None) -> dict:
    p = parse(CORE, params)
    if p["vix"] == 0 and p["rate"] == "none":
        raise ValueError("core needs vix > 0 or a rate state other than 'none'")
    if p["back"] < 0:
        raise ValueError(f"back must be >= 0, got {p['back']!r}")
    if p["vix"] > 0 and not p["back"] < p["vix"]:
        raise ValueError(f"back must be below vix, got back={p['back']!r}, vix={p['vix']!r}")
    return p


def _clean(tr: pd.Series) -> pd.Series:
    tr = pd.Series(tr, dtype=float).dropna()
    if not tr.index.is_monotonic_increasing:
        raise ValueError("tr must be sorted by date ascending")
    return tr


def _daily(sessions: pd.DatetimeIndex, macro: pd.DataFrame, p: dict) -> np.ndarray:
    """Holding: leave when VIX >= vix (or the rate state is `rate`). Out: come back only when
    VIX <= back and the rate state is not `rate`. vix = 0 leaves VIX (and `back`) unused. Starts
    holding on the first session."""
    v = state.vix(sessions, macro).to_numpy(float)
    if p["rate"] == "none":
        rated = np.zeros(len(sessions), bool)
    else:
        rated = state.rate(sessions, macro).to_numpy() == p["rate"]
    use_vix = p["vix"] > 0
    out = np.zeros(len(sessions), bool)
    cash = False
    for t in range(len(sessions)):
        if cash:
            cash = not ((not use_vix or v[t] <= p["back"]) and not rated[t])
        else:
            cash = bool((use_vix and v[t] >= p["vix"]) or rated[t])
        out[t] = cash
    return out


def _monthly(sessions: pd.DatetimeIndex, macro: pd.DataFrame, p: dict) -> np.ndarray:
    """A whole month is out when `state.bad` holds on the previous month's last session (False when
    that month has no session; vix = 0 leaves VIX unused); the change trades at the month's first close."""
    bad = state.bad(sessions, macro, p["vix"], p["rate"]).to_numpy(bool)
    month = np.asarray(sessions.year * 12 + sessions.month - 1)
    last = pd.Series(bad, index=month).groupby(level=0).last().astype(float)
    return last.reindex(month - 1).fillna(0.0).to_numpy() > 0


def positions(tr: pd.Series, macro: pd.DataFrame, params: dict | None = None) -> pd.DataFrame:
    """Per index date (NaN closes dropped): True when out after that date's close, for the rule
    (`params`), the trend rule and always holding (columns WAYS)."""
    p = _params(params)
    tr = _clean(tr)
    sessions = pd.DatetimeIndex(pd.to_datetime(tr.index))
    rule = (_daily if p["freq"] == "daily" else _monthly)(sessions, macro, p)
    return pd.DataFrame({"rule": rule, "trend": trend.state(tr).to_numpy(bool),
                         "hold": np.zeros(len(tr), bool)}, index=tr.index)


def _measure(values: np.ndarray, out: np.ndarray, days: pd.DatetimeIndex, i0: int, i1: int) -> dict:
    """Value from 1.0 on index i0 (in the state of i0, no entry cost) to i1: a session's return counts
    when the previous close held; a change costs SELL or BUY at its close. cagr spans i0's date to i1's."""
    before, after = out[i0:i1], out[i0 + 1:i1 + 1]
    growth = np.where(before, 1.0, values[i0 + 1:i1 + 1] / values[i0:i1])
    cost = np.where(after != before, np.where(after, SELL, BUY), 1.0)
    v = np.concatenate([[1.0], np.cumprod(growth * cost)])
    span = (days[i1] - days[i0]).days
    cagr = float(v[-1] ** (365.25 / span) - 1) if span > 0 else float("nan")
    return {"cagr": cagr, "mdd": float((v / np.maximum.accumulate(v) - 1).min()),
            "switches": int((after != before).sum())}


def run(tr: pd.Series, macro: pd.DataFrame, params: dict | None, periods: dict) -> dict:
    """{period: {way: {"cagr", "mdd", "switches"}}} for way in WAYS. `tr` is the total-return index
    keyed by date, ascending (the caller cuts it; nothing after its last date is read); `periods` is
    {name: (start, end)}. A period starts at 1.0 on the close before its first index date, in that
    close's state, so a change on its first date (cost and the day's return) falls inside it; a period
    starting on the series' first date starts there, holding that date's state with no entry cost."""
    pos = positions(tr, macro, params)
    tr = _clean(tr)
    days = pd.DatetimeIndex(pd.to_datetime(tr.index))
    values = tr.to_numpy(float)
    result = {}
    for name, (start, end) in periods.items():
        idx = np.flatnonzero((days >= pd.Timestamp(start)) & (days <= pd.Timestamp(end)))
        if not len(idx):
            raise ValueError(f"period {name!r} ({start}..{end}) has no index dates")
        i0 = max(int(idx[0]) - 1, 0)
        result[name] = {w: _measure(values, pos[w].to_numpy(bool), days, i0, int(idx[-1])) for w in WAYS}
    return result


def verdict(result: dict) -> tuple[str, dict]:
    """c1: in "design", the rule's cagr >= the trend rule's and its mdd >= the trend rule's (no deeper);
    c2: the same in "holdout". "通過" only when both hold."""
    def beats(part: dict) -> bool:
        r, t = part["rule"], part["trend"]
        return bool(r["cagr"] >= t["cagr"] and r["mdd"] >= t["mdd"])
    c1, c2 = beats(result["design"]), beats(result["holdout"])
    return ("通過" if (c1 and c2) else "不通過"), dict(c1=c1, c2=c2)
