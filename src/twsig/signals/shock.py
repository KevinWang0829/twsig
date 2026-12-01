"""Market shock table: shock notice, rebound day and trend flag from the total-return index."""
from __future__ import annotations

import numpy as np
import pandas as pd

from twsig.stats import first_in_window

STRESS = -0.07
REBOUND = 0.02
ALERT_SPACING = 40
ALERT_WARMUP = 200


def table(tr: pd.Series) -> pd.DataFrame:
    """Columns ret, dd20, stressed, rebound_day (spike/aftershock.py), shock_alert, above200."""
    tr = tr.astype(float)
    ret = tr.pct_change()
    dd20 = tr / tr.rolling(20).max() - 1.0
    stressed = dd20.rolling(10).min() <= STRESS
    rebound = first_in_window((stressed & (ret >= REBOUND)).fillna(False).to_frame("x"), 10)["x"]
    warm = pd.Series(np.arange(len(tr)) >= ALERT_WARMUP, index=tr.index)
    alert = first_in_window(((dd20 <= STRESS) & warm).to_frame("x"), ALERT_SPACING)["x"]
    above200 = tr > tr.rolling(200).mean()
    return pd.DataFrame({"ret": ret, "dd20": dd20, "stressed": stressed, "rebound_day": rebound,
                         "shock_alert": alert, "above200": above200})
