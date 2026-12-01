"""Registered event studies H1-H3 (registrations/假設清單.md), reproducing spike/tests.py h1-h3.

Every comparison is `stats.cluster_diff` with events clustered by calendar month of the event date.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from twsig import config, stats
from twsig.panel import Panel
from twsig.signals import crowd, revenue, washout

H1_MIN_STOCKS = 50
H1_FRACTION = 0.2
H2_CRASH = -0.30
CRASH_WINDOW = 60


def month_key(dates) -> np.ndarray:
    """Cluster key: the 'YYYY-MM' of each event date."""
    return pd.Series(np.asarray(dates)).str[:7].values


def eligible(trading_dates: pd.Index, ev_dates, sample: tuple[str, str], lead: int) -> np.ndarray:
    """Event date inside the sample and the date `lead` trading days later still inside it."""
    ok = stats.in_sample(trading_dates, sample, lead)
    return ok[trading_dates.get_indexer(np.asarray(ev_dates))]


def extreme_groups(x: pd.Series, frac: float) -> pd.Series:
    """1.0 for values >= the (1-frac) quantile, 0.0 for values <= the frac quantile; others dropped."""
    lo, hi = x.quantile(frac), x.quantile(1 - frac)
    return pd.concat([pd.Series(1.0, index=x.index[x >= hi]), pd.Series(0.0, index=x.index[x <= lo])])


def tercile_groups(score, terc: tuple[float, float]) -> np.ndarray:
    """1.0 at or above the upper cut, 0.0 at or below the lower cut, NaN between or missing."""
    lo, hi = terc
    s = np.asarray(score, float)
    return np.where(s >= hi, 1.0, np.where(s <= lo, 0.0, np.nan))


def forward_min_return(adj: pd.DataFrame, n: int) -> pd.DataFrame:
    """Lowest close of the next n days (fewer near the end) relative to today's close, minus 1."""
    return adj[::-1].rolling(n, min_periods=1).min()[::-1].shift(-1) / adj - 1


def _cd(ev: pd.DataFrame, ycol: str) -> dict:
    return stats.cluster_diff(ev[ycol], ev["d"], month_key(ev["date"]))


def _excess(P: Panel, n: int) -> pd.DataFrame:
    return stats.fwd_excess(P, n, stats.entry_price(P))[0]


def h1(P: Panel, sample: tuple[str, str]) -> dict:
    """Top vs bottom fifth of revenue / prior-12-month max, first trading day on or after the 11th."""
    ratio = revenue.ratio_asof(P)
    ex60 = _excess(P, 60)
    dts = pd.Series(P.dates)
    late = dts[dts.str[8:10].astype(int) >= config.REV_PUBLISH_DAY]
    days = late.groupby(late.str[:7]).first().values
    days = days[eligible(P.dates, days, sample, 61)]
    parts = []
    for t in days:
        x = ratio.loc[t]
        x = x[P.univ.loc[t].values & x.notna().values]
        if len(x) < H1_MIN_STOCKS:
            continue
        g = extreme_groups(x, H1_FRACTION)
        parts.append(pd.DataFrame({"date": t, "code": g.index, "d": g.values, "y": ex60.loc[t, g.index].values}))
    ev = pd.concat(parts, ignore_index=True)
    return {"ex60": _cd(ev, "y"), "months": int(ev.date.nunique())}


def h2(P: Panel, sample: tuple[str, str], ref: dict | None = None) -> tuple[dict, dict]:
    """Most vs least crowded third of 60-day run-ups. Without `ref`, percentiles and cuts come from
    this sample's events and are returned; with `ref` (the design run's), they are reused."""
    ev = stats.stack_events(crowd.runup_events(P))
    ev = ev[eligible(P.dates, ev.date, sample, 61)].reset_index(drop=True)
    for c, frame in crowd.components(P).items():
        ev[c] = stats.pick(frame, ev)
    if ref is None:
        srt = {c: np.sort(ev[c].dropna().values) for c in crowd.COMPONENTS}
        sc = crowd.score(ev, srt)
        ref = {"sorted": srt, "terc": (float(sc.quantile(1 / 3)), float(sc.quantile(2 / 3)))}
    ev["score"] = crowd.score(ev, ref["sorted"])
    ev["d"] = tercile_groups(ev.score, ref["terc"])
    ev["ex60"] = stats.pick(_excess(P, 60), ev)
    ev["crash"] = (stats.pick(forward_min_return(P.adj, CRASH_WINDOW), ev) <= H2_CRASH).astype(float)
    res = {"n_events": int(len(ev)), "ex60": _cd(ev, "ex60"), "crash30": _cd(ev, "crash"),
           "all_events_crash_rate": float(ev.crash.mean())}
    return res, ref


def h3(P: Panel, sample: tuple[str, str]) -> dict:
    """Washed-out vs rebuilt margin 40 days after a 40% fall; returns measured from the classification day."""
    h = washout.HORIZON
    ev = stats.stack_events(washout.events(P))
    ev = ev[eligible(P.dates, ev.date, sample, h + 121)].reset_index(drop=True)
    ev["d"] = washout.classify(P, ev)
    entry = stats.entry_price(P)
    for n in (60, 120):
        ev[f"ex{n}"] = stats.pick(stats.fwd_excess(P, n, entry)[0].shift(-h), ev)
    return {"n_events": int(len(ev)), "n_classified": int(ev.d.notna().sum()),
            "ex60": _cd(ev, "ex60"), "ex120": _cd(ev, "ex120")}
