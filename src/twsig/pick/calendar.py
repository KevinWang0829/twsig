"""Dates of the weekly-pick study: the week-end sessions lists are made on, and which US trading day a
Taiwan session may use."""
from __future__ import annotations

import numpy as np
import pandas as pd


def week_ends(sessions, start: str, end: str) -> pd.DatetimeIndex:
    """The last session of each calendar week (Monday to Sunday) in `sessions`, kept when it falls in
    [start, end]. A session counts only if it is the last of its week in `sessions`, so an `end` in the
    middle of a week never turns that day into a week end. `sessions` may hold 'YYYY-MM-DD' strings."""
    s = pd.DatetimeIndex(pd.to_datetime(sessions)).sort_values().unique()
    if len(s) == 0:
        return pd.DatetimeIndex([])
    week = s.to_period("W-SUN")
    last = s[~week.duplicated(keep="last")]
    return last[(last >= pd.Timestamp(start)) & (last <= pd.Timestamp(end))]


def us_for_tw(tw_sessions, us_dates) -> pd.Series:
    """For each Taiwan session t, the latest US trading date strictly before t (NaT if none).

    A US session dated t closes on the morning of t + 1 Taipei time, after Taiwan's session t, so it is
    never used for t; the US session dated t - 1 has closed before Taiwan opens on t."""
    tw = pd.DatetimeIndex(pd.to_datetime(tw_sessions))
    us = pd.DatetimeIndex(pd.to_datetime(us_dates)).sort_values().unique()
    pos = np.searchsorted(us.values, tw.values, side="left") - 1     # first us >= t, minus one
    vals = np.where(pos >= 0, us.values[np.clip(pos, 0, None)] if len(us) else np.datetime64("NaT"),
                    np.datetime64("NaT"))
    return pd.Series(pd.DatetimeIndex(vals), index=tw, name="us_date")
