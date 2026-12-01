"""Crashed stocks: was margin washed out or rebuilt 40 days later (spike/tests.py h3)."""
from __future__ import annotations

import numpy as np
import pandas as pd

from twsig.panel import Panel
from twsig.stats import first_in_window, pick, stack_events

HORIZON = 40
MIN_MARGIN = 100
BAND = 0.2


def events(P: Panel) -> pd.DataFrame:
    """Adjusted close below 60% of the 250-day high (>= 200 days of history), in the universe; first per 250 days."""
    hi250 = P.adj.rolling(250, min_periods=200).max()
    return first_in_window(((P.adj < 0.6 * hi250) & P.univ).fillna(False), 250)


def classify(P: Panel, ev: pd.DataFrame) -> np.ndarray:
    """1.0 washed out, 0.0 rebuilt, NaN otherwise, one value per event row.

    `ev` is either the (date, code) pairs from `stats.stack_events` or the boolean frame from `events`
    (stacked here). Needs the stock still in the universe `HORIZON` days later and margin >= 100 lots
    on the event day.
    """
    if not {"date", "code"} <= set(ev.columns):
        ev = stack_events(ev)
    mb0, mb40 = pick(P.mbal, ev), pick(P.mbal.shift(-HORIZON), ev)
    with np.errstate(divide="ignore", invalid="ignore"):
        mchg = np.where(mb0 >= MIN_MARGIN, mb40 / mb0 - 1, np.nan)
    still = pick(P.univ.shift(-HORIZON).fillna(False), ev).astype(bool)
    return np.where(~still, np.nan, np.where(mchg <= -BAND, 1.0, np.where(mchg >= BAND, 0.0, np.nan)))
