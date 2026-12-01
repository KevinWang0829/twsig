"""Scores of the three stock-selection directions of the weekly-pick study, and the weekly top list.

Each direction maps data available up to a session to a score per stock (rows = `P.dates`, columns =
`P.codes`, higher is better; NaN outside the universe or without enough data). A score on day d uses
only prices up to d, revenue months public on d (`revenue.published_k`), news counts up to d and US
closes dated strictly before d (`calendar.us_for_tw`). The functions read no database; the loaders
below fetch their inputs.
"""
from __future__ import annotations

import numbers
import re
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
MAX_CARRY_BDAYS = 5                      # a US close is carried at most this many business days
# integer parameters and their smallest allowed value
INT_MIN = {"window": 1, "look": 1, "refit": 1, "days": 1, "lag": 1, "min_members": 1, "min_obs": 3}

STOCK_CODE = re.compile(r"^[1-9]\d{3}$")
# TWSE code-prefix convention, used only for codes the `info` table and `industry_hist` leave without an
# industry (delisted codes). Names are those `info` already uses: 17 化學生技 -> 化學生技醫療 (info's older
# combined category; info also has 化學工業 and 生技醫療業, which the prefix cannot tell apart), 27 觀光 ->
# 觀光事業 (info also has 觀光餐旅). Every other prefix goes to a bucket with no info counterpart: it also
# holds non-electronics codes (41xx-47xx, 5x-8x), so it is not merged into info's broad 電子工業.
PREFIX_INDUSTRY = {"11": "水泥工業", "12": "食品工業", "13": "塑膠工業", "14": "紡織纖維", "15": "電機機械",
                   "16": "電器電纜", "17": "化學生技醫療", "18": "玻璃陶瓷", "19": "造紙工業", "20": "鋼鐵工業",
                   "21": "橡膠工業", "22": "汽車工業", "25": "建材營造", "26": "航運業", "27": "觀光事業",
                   "28": "金融保險", "29": "貿易百貨", "99": "其他", "89": "其他"}
PREFIX_OTHER = "電子（未細分）"
SOURCES = ("info", "hist", "prefix")


def _params(defaults: dict, params: dict | None) -> dict:
    params = dict(params or {})
    unknown = set(params) - set(defaults)
    if unknown:
        raise ValueError(f"unknown parameters {sorted(unknown)}; expected {sorted(defaults)}")
    out = {**defaults, **params}
    for k in set(out) & set(INT_MIN):
        v = out[k]
        if (isinstance(v, bool) or not isinstance(v, numbers.Real) or not float(v).is_integer()
                or v < INT_MIN[k]):
            raise ValueError(f"{k} must be an integer >= {INT_MIN[k]}, got {v!r}")
        out[k] = int(v)
    return out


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


def _read(db: Path, sql: str) -> list:
    con = store.connect_ro(db)
    try:
        return con.execute(sql).fetchall()
    except sqlite3.OperationalError as e:
        if "no such table" not in str(e):
            raise
        return []
    finally:
        con.close()


def prefix_industry(code: str) -> str | None:
    """Industry of an ordinary stock code by the TWSE code-prefix convention (None for other codes)."""
    if not STOCK_CODE.match(str(code)):
        return None
    return PREFIX_INDUSTRY.get(str(code)[:2], PREFIX_OTHER)


def load_industry(tw_db: Path, hist_db: Path | None = settings.US_DB, codes=None) -> pd.DataFrame:
    """Industry of every code, with where it came from: columns `industry` and `source`, index = code.

    Order: the `info` table of the Taiwan database (source "info"); else the `industry_hist` table of
    `hist_db` ("hist"; skipped when the file or table does not exist); else the code-prefix rule
    ("prefix"). Codes are those of `info` plus `codes` (e.g. `P.codes`); a code no rule covers is left out.

    `info` is today's classification: a mild look-ahead the research report must state. Delisted codes
    have no `info` industry, so they get one from the other two sources and are never dropped for not
    surviving."""
    info = {c: i for c, i in _read(tw_db, "SELECT code, industry FROM info ORDER BY code")}
    hist = {}
    if hist_db is not None and Path(hist_db).exists():
        hist = {c: i for c, i, _ in _read(hist_db, "SELECT code, industry, source FROM industry_hist")}
    rows = {}
    for c in sorted(set(info) | set(str(x) for x in (codes if codes is not None else ()))):
        for src, val in (("info", info.get(c)), ("hist", hist.get(c)), ("prefix", prefix_industry(c))):
            if isinstance(val, str) and val.strip():
                rows[c] = (val.strip(), src)
                break
    out = pd.DataFrame.from_dict(rows, orient="index", columns=["industry", "source"]).astype(object)
    out.index.name = "code"
    return out


def industry_coverage(P: Panel, industry, start: str, end: str) -> pd.DataFrame:
    """Per calendar year in [start, end]: the share of universe stock-days whose industry comes from
    `info`, `industry_hist`, the prefix rule or nowhere (the shares add up to 1), and their number.
    `industry` is `load_industry`'s frame (a plain Series counts as source "info")."""
    if isinstance(industry, pd.Series):
        industry = pd.DataFrame({"industry": industry, "source": "info"})
    src = industry["source"].where(industry["industry"].notna()).reindex(P.codes).fillna("none").to_numpy()
    U = P.univ.loc[(P.univ.index >= start) & (P.univ.index <= end)]
    years = pd.DatetimeIndex(pd.to_datetime(U.index)).year
    u = U.to_numpy(bool)
    rows = {}
    for y in sorted(set(years)):
        uy = u[years == y]
        n = int(uy.sum())
        shares = {f"share_{k}": (float(uy[:, src == k].sum()) / n if n else np.nan)
                  for k in SOURCES + ("none",)}
        rows[int(y)] = {**shares, "stock_days": n}
    cols = [f"share_{k}" for k in SOURCES + ("none",)] + ["stock_days"]
    out = pd.DataFrame.from_dict(rows, orient="index", columns=cols)
    out.index.name = "year"
    return out


# --------------------------------------------------------------------------- us_gap

def us_candidates(columns) -> list:
    """The US series a stock may be mapped to: `settings.US_SERIES` order, broad indices left out."""
    cols = set(columns)
    return [s for s in settings.US_SERIES if s not in BROAD and s in cols]


def us_aligned(sessions, us: pd.DataFrame) -> pd.DataFrame:
    """For each Taiwan session t, each series' close on the latest US date strictly before t (a missing
    close carries the series' previous one, for at most MAX_CARRY_BDAYS business days after its last real
    close; NaN beyond, so a discontinued series stops producing zero returns). The aligned return of t is then close(t) / close(t-1) - 1:
    the US days between two Taiwan sessions are compounded, none is used twice, and it is 0 when both
    sessions map to the same US date."""
    sessions = pd.DatetimeIndex(pd.to_datetime(sessions))
    us = us.copy()
    us.index = pd.DatetimeIndex(pd.to_datetime(us.index))
    us = us[~us.index.duplicated(keep="last")].sort_index()
    m = calendar.us_for_tw(sessions, us.index)
    filled = us.ffill().to_numpy(float)
    day = us.index.values.astype("datetime64[D]")
    last = pd.DataFrame(np.where(us.notna().to_numpy(), day[:, None], np.datetime64("NaT")),
                        index=us.index).ffill().to_numpy("datetime64[D]")    # last real close on or before
    pos = us.index.get_indexer(pd.DatetimeIndex(m.values))
    out = np.full((len(sessions), us.shape[1]), np.nan)
    ok = pos >= 0
    if ok.any():
        vals, lst = filled[pos[ok]], last[pos[ok]]
        here = np.repeat(day[pos[ok]][:, None], us.shape[1], axis=1)
        known = ~np.isnat(lst)
        gap = np.zeros(lst.shape, dtype=int)
        gap[known] = np.busday_count(lst[known], here[known])
        out[ok] = np.where(known & (gap <= MAX_CARRY_BDAYS), vals, np.nan)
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


def industry_lift(P: Panel, industry, params: dict | None = None) -> pd.DataFrame:
    """Industry turning strong together. On day d with k = the latest revenue month public on d, an
    industry's members are its codes in the universe on d with revenue for k, k-12, k-lag and k-lag-12;
    it needs `min_members` of them. YoY(k) = sum over members of revenue(k) / sum of revenue(k-12) - 1;
    acceleration = YoY(k) - YoY(k-lag) on the same members. Score = acceleration + 0.01 x the stock's
    percentile rank of ratio_asof within the universe on d (universe stocks with an industry and a
    ratio only).

    `industry`: `load_industry`'s frame (its `industry` column is used) or a code -> industry Series.
    `info` is today's classification: a known mild look-ahead the research report must state."""
    p = _params(INDUSTRY_LIFT, params)
    if isinstance(industry, pd.DataFrame):
        industry = industry["industry"]
    industry = industry.where(industry.astype(str).str.strip() != "")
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
