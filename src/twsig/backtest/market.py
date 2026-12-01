"""Plain numpy arrays the portfolio backtest reads, derived once from the panel and the index."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from twsig import config
from twsig.backtest import spec
from twsig.panel import Panel
from twsig.signals import exitline, revenue, trend
from twsig.studies import swing

CORE = "0050"


@dataclass
class Market:
    """Arrays are days x stocks unless noted; `core_*`, `trend_out` and `tr` have one value per day."""
    dates: list
    codes: list
    aopen: np.ndarray        # float, adjusted open (nan: no open that day)
    adj: np.ndarray          # float, adjusted close, carried forward on days without a trade
    locked_up: np.ndarray    # bool, whole day locked at the up limit
    locked_dn: np.ndarray    # bool
    traded: np.ndarray       # bool
    cand: np.ndarray         # bool, new-candidate signal at the close
    rebuy_ok: np.ndarray     # bool, rebuy condition at the close (in universe, adj > ma60, 60-day high)
    ma60: np.ndarray         # float, 60-trading-day mean of adj including the day (nan before 60 days)
    core_open: np.ndarray    # float, adjusted open of 0050
    core_close: np.ndarray   # float, adjusted close of 0050
    trend_out: np.ndarray    # bool, True: the core position is in cash this day's month
    tr: np.ndarray           # float, total-return index aligned to dates, carried forward over missing days (nan before its first date)
    start: int               # position of spec.START in dates


def build(P: Panel, index: pd.DataFrame) -> Market:
    """Market arrays from the whole panel `P` and the full index history `index` (dates x names)."""
    codes = list(P.codes)
    if CORE not in codes:
        raise ValueError(f"{CORE} is not in the panel")
    dates = list(P.dates)
    if spec.START not in dates:
        raise ValueError(f"{spec.START} is not a date of the panel")
    start = dates.index(spec.START)
    core_open = P.adj_open[CORE].values.astype(float)
    if not np.isfinite(core_open[start]):
        raise ValueError(f"{CORE} has no open on {spec.START}")
    tr_full = index[config.TR_INDEX].astype(float).dropna().sort_index()
    out = trend.state(tr_full).reindex(P.dates, method="ffill").fillna(False).astype(bool)
    ma60 = exitline.ma60(P.adj)
    cand = swing.signals(P) & (revenue.ratio_asof(P) >= 1.0)
    rebuy_ok = exitline.rebuy_ok(P.univ, P.adj)
    flag = lambda df: df.fillna(False).values.astype(bool)
    return Market(
        dates=dates, codes=codes, aopen=P.adj_open.values.astype(float), adj=P.adj.values.astype(float),
        locked_up=flag(P.locked_up), locked_dn=flag(P.locked_dn), traded=flag(P.traded),
        cand=flag(cand), rebuy_ok=flag(rebuy_ok), ma60=ma60.values.astype(float),
        core_open=core_open, core_close=P.adj[CORE].values.astype(float),
        trend_out=out.values, tr=tr_full.reindex(P.dates, method="ffill").values.astype(float), start=start)
