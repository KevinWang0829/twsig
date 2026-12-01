"""Long-term trend state of the core position (registrations/完整回測登記.md, 長期趨勢規則)."""
from __future__ import annotations

import numpy as np
import pandas as pd

from twsig.backtest import spec


def _month(index: pd.Index) -> np.ndarray:
    """Calendar month number (year * 12 + month - 1) of 'YYYY-MM-DD' strings or timestamps."""
    s = pd.Index(index).astype(str)
    return s.str[:4].astype(int).values * 12 + s.str[5:7].astype(int).values - 1


def below(tr: pd.Series) -> np.ndarray:
    """Per date: the close is below the mean of the TREND_MA closes up to and including that date (False
    while fewer than TREND_MA values exist). Reads nothing after the date."""
    tr = tr.astype(float)
    return (tr < tr.rolling(spec.TREND_MA).mean()).values


def state(tr: pd.Series) -> pd.Series:
    """True on a date when the core position is in cash for that date's calendar month.

    The value for a date is `tr[m] < mean of the 200 closes up to and including m`, where m is the
    last index date of the previous calendar month. False when that month has no index date or the
    average has fewer than 200 values. It only reads values dated before the date's own month.
    """
    if not tr.index.is_monotonic_increasing:
        raise ValueError("tr must be sorted by date ascending")
    month = _month(tr.index)
    last = pd.Series(below(tr), index=month).groupby(level=0).last()        # flag at each month's last date
    prev = last.reindex(month - 1).fillna(False).astype(bool).values    # a missing month -> False
    return pd.Series(prev, index=tr.index)
