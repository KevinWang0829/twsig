"""Two descriptive statistics defined in the appendix of docs/2026-11-26-台股訊號工具-design.md.

Not registered tests: no verdicts, no sample split beyond the appendix's periods.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from twsig import config, stats
from twsig.panel import Panel
from twsig.signals import shock

WINDOW = 60          # shock observation period, trading days after the trigger
YEAR = 250           # doubling horizon in trading days
PERIODS = {"2007-2017": ("2007-01-01", "2017-12-31"), "2019-2025": ("2019-01-01", "9999-12-31")}


def shock_lengths(tr: pd.Series) -> pd.DataFrame:
    """One row per shock trigger (signals.shock.table shock_alert) with WINDOW days after it.

    Columns: days_to_low (position of the lowest close in trigger..trigger+60, trigger = 0),
    fall (that low / trigger close - 1), higher_60 (close 60 days later > trigger close),
    above200 (trigger close above its 200-day mean). Index: trigger date.
    """
    tr = tr.astype(float)
    tb = shock.table(tr)
    v = tr.values
    rows = {}
    for t in np.flatnonzero(tb.shock_alert.values):
        if t + WINDOW >= len(v):
            continue
        w = v[t:t + WINDOW + 1]
        low = int(np.nanargmin(w))
        rows[tr.index[t]] = dict(days_to_low=low, fall=w[low] / v[t] - 1.0, higher_60=bool(w[-1] > v[t]),
                                 above200=bool(tb.above200.iloc[t]))
    out = pd.DataFrame.from_dict(rows, orient="index", columns=["days_to_low", "fall", "higher_60", "above200"])
    return out.astype({"days_to_low": int, "fall": float, "higher_60": bool, "above200": bool})


def observation_days(dates: pd.Index) -> np.ndarray:
    """The first trading day on or after the 11th of each month."""
    d = pd.Series(dates)
    late = d[d.str[8:10].astype(int) >= config.REV_PUBLISH_DAY]
    return late.groupby(late.str[:7]).first().values


def doubling(P: Panel) -> pd.DataFrame:
    """Share of universe stocks that doubled from the entry price after 250 trading days, and the share
    that beat the total-return index over the same span (observation close to close 250 days later).

    Index: period label (PERIODS); columns n (stock observations), days, doubled, beats.
    """
    entry = stats.entry_price(P)
    ret = P.adj.shift(-YEAR) / entry - 1.0
    tr = P.idx[config.TR_INDEX].astype(float)
    mkt = tr.shift(-YEAR) / tr - 1.0
    obs = observation_days(P.dates)
    obs = obs[P.dates.get_indexer(obs) + YEAR < len(P.dates)]
    out = {}
    for label, (a, b) in PERIODS.items():
        days = [d for d in obs if a <= d <= b]
        r, m = [], []
        for d in days:
            x = ret.loc[d][P.univ.loc[d].values]
            x = x[np.isfinite(x.values)]
            r.append(x.values)
            m.append(np.full(len(x), mkt.loc[d]))
        r = np.concatenate(r) if r else np.array([])
        m = np.concatenate(m) if m else np.array([])
        out[label] = dict(n=int(len(r)), days=len(days),
                          doubled=float((r >= 1.0).mean()) if len(r) else np.nan,
                          beats=float((r > m).mean()) if len(r) else np.nan)
    return pd.DataFrame.from_dict(out, orient="index", columns=["n", "days", "doubled", "beats"])
