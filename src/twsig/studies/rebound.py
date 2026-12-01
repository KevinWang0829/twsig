"""Rebound days after a sharp fall (registrations/餘波假設.md, 餘波二 and 三甲), reproducing
spike/aftershock.py lines 53-98: the false-start share and limit-up stocks on rebound days."""
from __future__ import annotations

import numpy as np
import pandas as pd

from twsig import config, stats
from twsig.panel import Panel
from twsig.signals import shock

LEAD = 20          # the date 20 trading days after the signal must lie inside the sample
PRIOR_LOW = 10     # false start: a close within the next LEAD days below the lowest of the last 10
HORIZON = 5        # stock result: next open (deferred past locked limit-up) to close 5 days later


def _false_start(tr: pd.Series) -> pd.Series:
    prior_low = tr.rolling(PRIOR_LOW).min()
    fut_low = pd.concat([tr.shift(-k) for k in range(1, LEAD + 1)], axis=1).min(axis=1)
    return fut_low < prior_low


def run(P: Panel, sample: tuple[str, str], stock_panel: Panel | None = None) -> dict:
    """Rebound days come from P's total-return index; stocks from `stock_panel` (default P).

    Keys: n_days, n_days_used (rebound days that are trading days of the stock panel),
    false_start_share (NaN without days), limit_up (stats.cluster_diff of the 5-day excess return,
    limit-up close vs the rest of the universe, clustered by rebound day).
    """
    tr = P.idx[config.TR_INDEX].astype(float)
    tb = shock.table(tr)
    on = stats.in_sample(P.dates, sample, LEAD) & tb.rebound_day.values
    days = P.dates[on]
    fs = _false_start(tr).values[on]
    S = P if stock_panel is None else stock_panel
    ex5 = stats.fwd_excess(S, HORIZON, stats.entry_price(S))[0]
    y, d, cl = [], [], []
    used = 0
    for day in days:
        if day not in S.dates:
            continue
        used += 1
        u = S.univ.loc[day].values
        y.append(ex5.loc[day].values[u])
        d.append(S.lu.loc[day].values[u].astype(float))
        cl.append(np.full(u.sum(), day))
    if y:
        lu = stats.cluster_diff(np.concatenate(y), np.concatenate(d), np.concatenate(cl))
    else:
        lu = dict(diff=np.nan, t=np.nan, n1=0, n0=0, m1=np.nan, m0=np.nan, clusters=0)
    return {"n_days": int(len(days)), "n_days_used": used, "false_start_share": float(fs.mean()) if len(fs) else np.nan,
            "limit_up": lu}
