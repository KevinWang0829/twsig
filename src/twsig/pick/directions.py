"""Scores of the three stock-selection directions of the weekly-pick study, and the weekly top list.

Each direction maps data available up to a session to a score per stock (rows = `P.dates`, columns =
`P.codes`, higher is better; NaN outside the universe or without enough data). A score on day d uses
only prices up to d, revenue months public on d (`revenue.published_k`), news counts up to d and US
closes dated strictly before d (`calendar.us_for_tw`). The functions read no database; the loaders
below fetch their inputs.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd

from twsig.panel import Panel
from twsig.pick import calendar, news, settings, store
from twsig.signals import revenue

US_GAP = {"window": 250, "look": 5, "refit": 20, "min_obs": 200}
QUIET_STRENGTH = {"ratio": 1.0, "days": 20}
INDUSTRY_LIFT = {"lag": 3, "min_members": 5}

BROAD = ("NASDAQCOM", "NASDAQ100")      # broad indices: never a stock's US counterpart
NEWS_START = pd.Timestamp(news.FIRST_DAY)
RATIO_TIEBREAK = 1e-6                    # quiet_strength: weight of ratio_asof
RANK_WEIGHT = 0.01                       # industry_lift: weight of the ratio_asof percentile rank


def _params(defaults: dict, params: dict | None) -> dict:
    params = dict(params or {})
    unknown = set(params) - set(defaults)
    if unknown:
        raise ValueError(f"unknown parameters {sorted(unknown)}; expected {sorted(defaults)}")
    return {**defaults, **params}


def _sessions(P: Panel) -> pd.DatetimeIndex:
    return pd.DatetimeIndex(pd.to_datetime(P.dates))


def _frame(values: np.ndarray, P: Panel) -> pd.DataFrame:
    return pd.DataFrame(values, index=P.dates, columns=P.codes)


# --------------------------------------------------------------------------- loaders

def load_us(db: Path, asof: str | None = None) -> pd.DataFrame:
    """US closes from `us_px` (rows = US dates up to `asof`, columns = FRED ids), read-only."""
    con = store.connect_ro(db)
    try:
        rows = con.execute("SELECT date, ticker, close FROM us_px WHERE date<=?",
                           (asof or "9999-12-31",)).fetchall()
    finally:
        con.close()
    t = pd.DataFrame.from_records(rows, columns=["date", "ticker", "close"])
    if t.empty:
        return pd.DataFrame(index=pd.DatetimeIndex([], name="date"), dtype=float)
    w = t.pivot(index="date", columns="ticker", values="close").sort_index()
    w.index = pd.DatetimeIndex(pd.to_datetime(w.index), name="date")
    w.columns.name = None
    return w.astype(float)


def load_industry(tw_db: Path) -> pd.Series:
    """code -> industry from the `info` table of the Taiwan database (blank industries left out).

    This is today's classification (delisted codes carry none), so using it for past days is a mild
    look-ahead and a survivorship tilt that the research report must state."""
    con = store.connect_ro(tw_db)
    try:
        rows = con.execute("SELECT code, industry FROM info WHERE industry IS NOT NULL AND industry != '' "
                           "ORDER BY code").fetchall()
    except sqlite3.OperationalError as e:
        if "no such table" not in str(e):
            raise
        rows = []
    finally:
        con.close()
    return pd.Series(dict(rows), dtype=object, name="industry")


# --------------------------------------------------------------------------- us_gap

def us_candidates(columns) -> list:
    """The US series a stock may be mapped to: `settings.US_SERIES` order, broad indices left out."""
    cols = set(columns)
    return [s for s in settings.US_SERIES if s not in BROAD and s in cols]


def us_aligned(sessions, us: pd.DataFrame) -> pd.DataFrame:
    """For each Taiwan session t, each series' close on the latest US date strictly before t (a missing
    close carries the series' previous one). The aligned return of t is then close(t) / close(t-1) - 1:
    the US days between two Taiwan sessions are compounded, none is used twice, and it is 0 when both
    sessions map to the same US date."""
    sessions = pd.DatetimeIndex(pd.to_datetime(sessions))
    us = us.copy()
    us.index = pd.DatetimeIndex(pd.to_datetime(us.index))
    us = us[~us.index.duplicated(keep="last")].sort_index()
    m = calendar.us_for_tw(sessions, us.index)
    filled = us.ffill().to_numpy(float)
    pos = us.index.get_indexer(pd.DatetimeIndex(m.values))
    out = np.full((len(sessions), us.shape[1]), np.nan)
    ok = pos >= 0
    out[ok] = filled[pos[ok]]
    return pd.DataFrame(out, index=sessions, columns=us.columns)


def _window_sums(A: np.ndarray, ref: np.ndarray, lo: np.ndarray) -> np.ndarray:
    cs = np.cumsum(A, axis=0)
    cs = np.vstack([np.zeros((1,) + A.shape[1:]), cs])
    return cs[ref + 1] - cs[lo]


def us_fit(P: Panel, us: pd.DataFrame, params: dict | None = None):
    """The mapping of every stock at each refit session (positions 0, refit, 2 refit, ...).

    For each candidate series, OLS of the stock's daily return (`P.ret`) on the aligned US return over
    the `window` sessions ending at the refit session (inclusive), on the sessions where both exist;
    a series needs `min_obs` such pairs. The mapping is the series with the largest slope t-statistic
    among positive slopes. Returns (refit positions, series index into `cands` (-1: none), beta, cands)."""
    p = _params(US_GAP, params)
    W, refit, min_obs = int(p["window"]), int(p["refit"]), int(p["min_obs"])
    cands = us_candidates(us.columns)
    C = us_aligned(_sessions(P), us[cands]).to_numpy(float)
    X = np.full_like(C, np.nan)
    X[1:] = C[1:] / C[:-1] - 1.0
    Y = P.ret.to_numpy(float)
    T, N = Y.shape
    ref = np.arange(0, T, refit)
    lo = np.maximum(ref - W + 1, 0)
    fy = np.isfinite(Y)
    Y0 = np.where(fy, Y, 0.0)
    best_t = np.full((len(ref), N), -np.inf)
    best_s = np.full((len(ref), N), -1, dtype=int)
    best_b = np.full((len(ref), N), np.nan)
    for j in range(len(cands)):
        x = X[:, j]
        fx = np.isfinite(x)
        M = fy & fx[:, None]
        xm = np.where(M, np.where(fx, x, 0.0)[:, None], 0.0)
        ym = np.where(M, Y0, 0.0)
        n = _window_sums(M.astype(float), ref, lo)
        sx, sy = _window_sums(xm, ref, lo), _window_sums(ym, ref, lo)
        sxx, sxy, syy = (_window_sums(xm * xm, ref, lo), _window_sums(xm * ym, ref, lo),
                         _window_sums(ym * ym, ref, lo))
        with np.errstate(invalid="ignore", divide="ignore"):
            cxx = sxx - sx * sx / n
            cxy = sxy - sx * sy / n
            cyy = syy - sy * sy / n
            b = cxy / cxx
            ssr = cyy - b * cxy
            t = b / np.sqrt(ssr / (n - 2) / cxx)
        ok = (n >= min_obs) & (cxx > 0) & (ssr > 0) & (b > 0) & np.isfinite(t)
        better = ok & (t > best_t)
        best_t[better], best_s[better], best_b[better] = t[better], j, b[better]
    return ref, best_s, best_b, cands


def us_gap(P: Panel, us: pd.DataFrame, params: dict | None = None) -> pd.DataFrame:
    """US-to-Taiwan supply-chain gap: beta x (the mapped series' aligned return over the last `look`
    sessions) - (the stock's own return over the same sessions), using the latest refit at or before
    the day. Universe stocks only; NaN without a mapping."""
    p = _params(US_GAP, params)
    look, refit = int(p["look"]), int(p["refit"])
    ref, best_s, best_b, cands = us_fit(P, us, p)
    T, N = P.ret.shape
    out = np.full((T, N), np.nan)
    if cands and T:
        C = us_aligned(_sessions(P), us[cands]).to_numpy(float)
        U = np.full_like(C, np.nan)
        U[look:] = C[look:] / C[:-look] - 1.0
        A = P.adj.to_numpy(float)
        S = np.full_like(A, np.nan)
        S[look:] = A[look:] / A[:-look] - 1.0
        r = np.arange(T) // refit                           # row of the latest refit at or before t
        s_day, b_day = best_s[r], best_b[r]
        u = np.take_along_axis(U, np.clip(s_day, 0, None), axis=1)
        out = np.where(s_day >= 0, b_day * u - S, np.nan)
    out = np.where(P.univ.to_numpy(bool), out, np.nan)
    return _frame(out, P)


# --------------------------------------------------------------------------- quiet_strength

def quiet_strength(P: Panel, counts: pd.DataFrame, params: dict | None = None) -> pd.DataFrame:
    """Revenue turning strong but not yet noticed: universe stocks with ratio_asof >= `ratio`, scored
    -(headlines over the last `days` sessions, inclusive) + 1e-6 x ratio. The whole window must have
    counts on or after the news start (2013-07-01); a missing row or code is NaN."""
    p = _params(QUIET_STRENGTH, params)
    days = int(p["days"])
    sessions = _sessions(P)
    c = counts.copy()
    c.index = pd.DatetimeIndex(pd.to_datetime(c.index))
    c = c.reindex(index=sessions, columns=P.codes).astype(float)
    c[sessions < NEWS_START] = np.nan
    s = c.rolling(days, min_periods=days).sum().to_numpy(float)
    ratio = revenue.ratio_asof(P).to_numpy(float)
    with np.errstate(invalid="ignore"):
        ok = P.univ.to_numpy(bool) & (ratio >= float(p["ratio"])) & np.isfinite(s)
    return _frame(np.where(ok, -s + RATIO_TIEBREAK * ratio, np.nan), P)


# --------------------------------------------------------------------------- industry_lift

def _rev_at(R: pd.DataFrame, k: np.ndarray, N: int) -> np.ndarray:
    out = np.full((len(k), N), np.nan)
    if len(R):
        pos = R.index.get_indexer(k)
        ok = pos >= 0
        out[ok] = R.to_numpy(float)[pos[ok]]
    return out


def industry_lift(P: Panel, industry: pd.Series, params: dict | None = None) -> pd.DataFrame:
    """Industry turning strong together. On day d with k = the latest revenue month public on d, an
    industry's members are its codes in the universe on d with revenue for k, k-12, k-lag and k-lag-12;
    it needs `min_members` of them. YoY(k) = sum over members of revenue(k) / sum of revenue(k-12) - 1;
    acceleration = YoY(k) - YoY(k-lag) on the same members. Score = acceleration + 0.01 x the stock's
    percentile rank of ratio_asof within the universe on d (universe stocks with an industry and a
    ratio only).

    `industry` is today's classification (`load_industry`): a known mild look-ahead the research
    report must state."""
    p = _params(INDUSTRY_LIFT, params)
    lag, min_members = int(p["lag"]), int(p["min_members"])
    codes = P.codes
    T, N = len(P.dates), len(codes)
    rev = P.rev
    if rev.empty:
        R = pd.DataFrame(dtype=float)
    else:
        R = (rev.assign(k=rev.ryear.astype(int) * 12 + rev.rmonth.astype(int) - 1)
             .pivot(index="k", columns="code", values="revenue").reindex(columns=codes).sort_index())
    kd = np.array([revenue.published_k(d) for d in P.dates], dtype=int)
    now, now12, then, then12 = (_rev_at(R, kd, N), _rev_at(R, kd - 12, N), _rev_at(R, kd - lag, N),
                                _rev_at(R, kd - lag - 12, N))
    U = P.univ.to_numpy(bool)
    ind = industry.reindex(codes)
    inv, cats = pd.factorize(ind)                           # -1 for codes without an industry
    G = np.zeros((N, len(cats)))
    G[np.arange(N)[inv >= 0], inv[inv >= 0]] = 1.0
    M = U & (inv >= 0)[None, :] & np.isfinite(now) & np.isfinite(now12) & np.isfinite(then) & np.isfinite(then12)

    def total(V):
        return np.where(M, V, 0.0) @ G
    n = M.astype(float) @ G
    a, b, c, e = total(now), total(now12), total(then), total(then12)
    with np.errstate(invalid="ignore", divide="ignore"):
        yoy_now = np.where(b > 0, a / b - 1.0, np.nan)
        yoy_then = np.where(e > 0, c / e - 1.0, np.nan)
    acc = np.where(n >= min_members, yoy_now - yoy_then, np.nan)        # T x industries
    acc_code = np.full((T, N), np.nan)
    if len(cats):
        acc_code[:, inv >= 0] = acc[:, inv[inv >= 0]]
    ratio = revenue.ratio_asof(P).where(P.univ)
    pct = ratio.rank(axis=1, pct=True).to_numpy(float)
    return _frame(np.where(U, acc_code + RANK_WEIGHT * pct, np.nan), P)


# --------------------------------------------------------------------------- weekly list

def top(scores: pd.DataFrame, dates, n: int = settings.N_PICKS) -> dict:
    """{date: the n codes with the highest finite score on that date}, ties by code ascending; fewer
    when fewer have a score. A date missing from `scores` raises KeyError."""
    s = scores.copy()
    s.index = pd.DatetimeIndex(pd.to_datetime(s.index))
    out = {}
    for d in pd.DatetimeIndex(pd.to_datetime(dates)):
        row = s.loc[d]
        row = row[np.isfinite(row.to_numpy(float))]
        out[d] = [c for c, _ in sorted(row.items(), key=lambda kv: (-kv[1], kv[0]))[:n]]
    return out
