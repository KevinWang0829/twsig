"""Run-up events and the three crowding components (spike/tests.py h2)."""
from __future__ import annotations

import numpy as np
import pandas as pd

from twsig.panel import Panel
from twsig.stats import first_in_window

COMPONENTS = ("lu20", "mchg", "dts")
RUNUP = 0.5          # a run-up event: gain of at least 50% ...
RUNUP_WINDOW = 60    # ... over 60 trading days, closing at the 60-day high; first per 60 days


def runup_events(P: Panel) -> pd.DataFrame:
    """60-day adjusted gain >= 50% on a day closing at its 60-day high, in the universe; first per 60 days."""
    r60 = P.adj / P.adj.shift(RUNUP_WINDOW) - 1
    hi60 = P.adj >= P.adj.rolling(RUNUP_WINDOW, min_periods=RUNUP_WINDOW).max() * (1 - 1e-9)
    return first_in_window(((r60 >= RUNUP) & hi60 & P.univ).fillna(False), RUNUP_WINDOW)


def components(P: Panel) -> dict:
    """lu20: limit-up days in 20; mchg: 20-day margin change per average lot; dts: day-trade share of volume."""
    lu20 = P.lu.astype(float).rolling(20, min_periods=1).sum()
    lots = P.vol / 1000.0
    mchg = (P.mbal - P.mbal.shift(20)) / lots.rolling(20, min_periods=10).mean()
    dts = P.dtv.rolling(20, min_periods=10).sum() / P.vol.rolling(20, min_periods=10).sum()
    return {"lu20": lu20, "mchg": mchg, "dts": dts}


def _pct_from(sorted_vals: np.ndarray, x) -> np.ndarray:
    x = np.asarray(x, float)
    out = np.searchsorted(sorted_vals, x, side="right") / max(len(sorted_vals), 1)
    return np.where(np.isfinite(x), out, np.nan)


def score(values: pd.DataFrame, ref: dict) -> pd.Series:
    """Mean over the components of the percentile of each value in `ref`'s sorted series (missing ignored)."""
    p = np.column_stack([_pct_from(ref[c], values[c]) for c in COMPONENTS])
    out = np.full(len(p), np.nan)
    has = np.isfinite(p).any(axis=1)
    out[has] = np.nanmean(p[has], axis=1)
    return pd.Series(out, index=values.index)
