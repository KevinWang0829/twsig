"""Statistics and event tools: cluster-robust tests, forward excess returns, event helpers.

Ported from spike/lab.py and spike/swing.py; formulas and NaN handling are unchanged.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from twsig import config
from twsig.panel import Panel


def cluster_diff(y, d, cluster) -> dict:
    """Difference in means (d==1 minus d==0) with cluster-robust standard error."""
    y, d = np.asarray(y, float), np.asarray(d, float)
    ok = np.isfinite(y) & np.isfinite(d)
    y, d, cluster = y[ok], d[ok], np.asarray(cluster)[ok]
    if d.sum() < 5 or (1 - d).sum() < 5:
        return dict(diff=np.nan, t=np.nan, n1=int(d.sum()), n0=int((1 - d).sum()), m1=np.nan, m0=np.nan,
                    clusters=0)
    X = np.column_stack([np.ones_like(d), d])
    XtXi = np.linalg.inv(X.T @ X)
    b = XtXi @ X.T @ y
    u = y - X @ b
    meat = np.zeros((2, 2))
    df = pd.DataFrame({"c": cluster, "u0": u, "u1": u * d})
    for _, g in df.groupby("c"):
        s = np.array([g.u0.sum(), g.u1.sum()])
        meat += np.outer(s, s)
    G = df.c.nunique()
    V = XtXi @ meat @ XtXi * (G / max(G - 1, 1))
    se = np.sqrt(V[1, 1])
    return dict(diff=b[1], t=b[1] / se if se > 0 else np.nan, n1=int(d.sum()), n0=int((1 - d).sum()),
                m1=y[d == 1].mean(), m0=y[d == 0].mean(), clusters=int(G))


def cluster_mean(x, cluster) -> dict:
    """Mean with cluster-robust t (NaN, not None, when fewer than 5 values or zero variance)."""
    x = np.asarray(x, float)
    ok = np.isfinite(x)
    x, cl = x[ok], np.asarray(cluster)[ok]
    if len(x) < 5:
        return dict(mean=np.nan, t=np.nan, n=int(len(x)), clusters=0)
    m = x.mean()
    u = pd.Series(x - m).groupby(cl).sum().values
    G = len(u)
    se = np.sqrt((u ** 2).sum() * G / max(G - 1, 1)) / len(x)
    return dict(mean=float(m), t=float(m / se) if se > 0 else np.nan, n=int(len(x)), clusters=int(G))


def verdict(design: dict, holdout: dict, expect_sign: int) -> tuple[str, dict]:
    """Apply the pre-registered pass rule to two cluster_diff results."""
    d, h = design["diff"], holdout["diff"]
    c1 = np.isfinite(d) and np.sign(d) == expect_sign and abs(design["t"]) >= 2
    c2 = np.isfinite(h) and np.sign(h) == expect_sign and abs(h) >= 0.5 * abs(d)
    c3 = np.isfinite(d) and abs(d) > config.COST_ROUNDTRIP
    return ("通過" if (c1 and c2 and c3) else "不通過"), dict(c1=bool(c1), c2=bool(c2), c3=bool(c3))


def first_in_window(flag: pd.DataFrame, window: int) -> pd.DataFrame:
    """Keep True only if there was no kept True in the previous `window` rows (per column)."""
    a = flag.values
    out = np.zeros_like(a, dtype=bool)
    last = np.full(a.shape[1], -10 ** 9)
    for i in range(a.shape[0]):
        row = a[i] & (i - last > window)
        out[i] = row
        last[row] = i
    return pd.DataFrame(out, index=flag.index, columns=flag.columns)


def entry_price(P: Panel, max_wait: int = 5) -> pd.DataFrame:
    """Adjusted price at which a signal on day t gets bought: next open, skipping locked limit-up days."""
    e = P.adj_open.shift(-1)
    blocked = P.locked_up.shift(-1).fillna(False) | P.adj_open.shift(-1).isna()
    for k in range(2, max_wait + 2):
        nxt = P.adj_open.shift(-k)
        nb = P.locked_up.shift(-k).fillna(False) | nxt.isna()
        e = e.where(~blocked, nxt)
        blocked = blocked & nb
    return e.where(~blocked)


def fwd_excess(P: Panel, n: int, entry: pd.DataFrame | None = None) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Forward n-day return from entry to close[t+n], minus the universe equal-weight mean.

    Returns (excess, raw).
    """
    if entry is None:
        entry = entry_price(P)
    f = P.adj.shift(-n) / entry - 1.0
    bench = f.where(P.univ).mean(axis=1)
    return f.sub(bench, axis=0), f


def stack_events(mask) -> pd.DataFrame:
    """(date, code) pairs where the boolean wide frame `mask` is True."""
    s = mask.stack()
    s = s[s]
    return pd.DataFrame({"date": s.index.get_level_values(0), "code": s.index.get_level_values(1)})


def pick(frame: pd.DataFrame, ev: pd.DataFrame) -> np.ndarray:
    """Look up frame values at the (date, code) pairs in ev."""
    r = frame.index.get_indexer(ev.date)
    c = frame.columns.get_indexer(ev.code)
    return frame.values[r, c]


def in_sample(dates, sample: tuple[str, str], lead: int) -> np.ndarray:
    """For each trading date: date >= sample start and the date `lead` trading days later <= sample end.

    `dates` is the sorted trading calendar; dates with no date `lead` days ahead are False.
    """
    d = np.asarray(dates)
    out = np.zeros(len(d), dtype=bool)
    if lead < len(d):
        out[: len(d) - lead] = d[lead:] <= sample[1]
    return out & (d >= sample[0])
