"""Monthly revenue relative to the previous 12 months (spike/tests.py h1, spike/swing.py)."""
from __future__ import annotations

import numpy as np
import pandas as pd

from twsig.panel import Panel


def ratio_table(rev: pd.DataFrame) -> pd.DataFrame:
    """Revenue of month k divided by the max of the 12 months before it.

    Rows: k = ryear*12 + rmonth - 1, gap-filled. Columns: code. NaN when fewer than 12 prior
    months exist (a missing month counts as missing) or the prior maximum is <= 0.
    """
    if rev.empty:
        return pd.DataFrame(dtype=float)
    k = rev.ryear * 12 + rev.rmonth - 1
    r = rev.assign(k=k).pivot(index="k", columns="code", values="revenue").sort_index()
    r = r.reindex(range(int(r.index.min()), int(r.index.max()) + 1))
    prior_max = r.shift(1).rolling(12, min_periods=12).max()
    return (r / prior_max).where(prior_max > 0)


def published_k(date: str) -> int:
    """Index k of the latest revenue month public on `date` (month m is public from day 11 of m+1)."""
    y, m, day = int(date[:4]), int(date[5:7]), int(date[8:10])
    return y * 12 + m - (2 if day >= 11 else 3)


def ratio_asof(P: Panel) -> pd.DataFrame:
    """For each trading day, the ratio of the latest month public on that day (dates x codes).

    NaN for a code before its first traded day.
    """
    ratio = ratio_table(P.rev).reindex(columns=P.codes)
    out = np.full((len(P.dates), len(P.codes)), np.nan)
    if len(ratio):
        pos = ratio.index.get_indexer([published_k(d) for d in P.dates])
        ok = pos >= 0
        out[ok] = ratio.values[pos[ok]]
    # a code has no value before its first price row, so a panel cut earlier has the same columns
    return pd.DataFrame(out, index=P.dates, columns=P.codes).where(P.adj.notna())
