"""Research harness of the weekly-pick study: forward excess returns of weekly stock lists, the same
measure for the whole universe, quarter-clustered statistics and the pass rule.

Conventions (one row per list day w and code):
- entry: `stats.entry_price(P)` at w, the adjusted open of the first session among w+1 .. w+1+MAX_WAIT
  that has an open and is not a locked limit-up; NaN when there is none (the row is kept, with NaN).
  The entry session e is the session that open belongs to.
- exit: adjusted close (`P.adj`, carried through halts) on the session `hold` sessions after e.
- ret = exit / entry - 1.
- idx_ret: the total-return index has no open, so it runs from its close on the session before e to
  its close on the exit session.
- excess = ret - idx_ret - config.COST_ROUNDTRIP.
- univ_excess: equal-weight mean of the same excess over every stock in `P.univ` at w that was bought
  and whose exit is inside the data; univ_n counts them.
- Rows whose exit session lies past the last session of P are dropped (a row never bought is dropped
  when w + 1 + hold is past it). No partial holding periods.
- horizon: the session w + 1 + MAX_WAIT + hold, the latest exit any stock of that week can have (NaT
  when it is past the data). `summary` keeps a week only when its horizon is inside the sample, so a
  week's numbers never use data past the sample end and are the same on any longer panel.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from twsig import config, stats
from twsig.panel import Panel
from twsig.pick import settings

MAX_WAIT = 5          # the default of stats.entry_price: open of w+1, else up to 5 more sessions

COLUMNS = ["week", "code", "entry_date", "entry", "exit_date", "exit", "ret", "idx_ret", "excess",
           "univ_excess", "univ_n", "horizon"]


def _sessions(P: Panel) -> pd.DatetimeIndex:
    return pd.DatetimeIndex(pd.to_datetime(P.dates))


def _entry_offset(P: Panel, rows: np.ndarray) -> np.ndarray:
    """For list rows `rows` (positions in P.dates) and every code: the offset k in 1..MAX_WAIT+1 of the
    session whose open `stats.entry_price` buys at (first session with an open that is not a locked
    limit-up), 0 when not bought."""
    O = P.adj_open.to_numpy(float)
    L = P.locked_up.to_numpy(bool)
    T = O.shape[0]
    k_out = np.zeros((len(rows), O.shape[1]), dtype=int)
    for k in range(MAX_WAIT + 1, 0, -1):          # descending, so the smallest tradable k wins
        r = rows + k
        ok = np.zeros_like(k_out, dtype=bool)
        inside = r < T
        ok[inside] = np.isfinite(O[r[inside]]) & ~L[r[inside]]
        k_out[ok] = k
    return k_out


def _index_on(index: pd.Series, sessions: pd.DatetimeIndex) -> np.ndarray:
    s = pd.Series(np.asarray(index, dtype=float), index=pd.DatetimeIndex(pd.to_datetime(index.index)))
    return s.reindex(sessions).to_numpy(float)


def forward(P: Panel, picks: dict, index: pd.Series, hold: int = settings.HOLD) -> pd.DataFrame:
    """One row per (list day, code) of `picks` {week-end session: [codes]}: entry, exit, ret, idx_ret,
    excess and the week's universe mean univ_excess (conventions in the module docstring).

    `index` is the total-return index close by date (e.g. `P.idx[config.TR_INDEX]` or a column of
    `panel.load_index`); dates may be strings or timestamps."""
    sessions = _sessions(P)
    T = len(sessions)
    weeks = pd.DatetimeIndex(sorted({pd.Timestamp(w) for w in picks}))
    lists = {pd.Timestamp(w): list(c) for w, c in picks.items()}
    wi = sessions.get_indexer(weeks)
    if (wi < 0).any():
        raise ValueError(f"list days that are not sessions of the panel: {list(weeks[wi < 0].date)}")
    if len(weeks) == 0:
        return pd.DataFrame(columns=COLUMNS)

    # --- every code at every list day: the same computation for picks and universe -------------
    entry = stats.entry_price(P, max_wait=MAX_WAIT).to_numpy(float)[wi]          # W x N
    K = _entry_offset(P, wi)
    bought = K > 0
    if not np.array_equal(bought, np.isfinite(entry)):
        raise RuntimeError("entry session does not match stats.entry_price")
    e = wi[:, None] + K                                       # entry session (valid where bought)
    x = e + hold                                              # exit session
    ok = bought & (x <= T - 1)
    es, xs = np.where(ok, e, 1), np.where(ok, x, 0)           # safe positions where not ok
    cols = np.arange(entry.shape[1])[None, :]
    O = P.adj_open.to_numpy(float)
    if not np.allclose(O[es, cols][ok], entry[ok], rtol=0, atol=0, equal_nan=False):
        raise RuntimeError("entry price does not match the open of the entry session")
    A = P.adj.to_numpy(float)
    ex = np.where(ok, A[xs, cols], np.nan)
    ret = ex / np.where(ok, entry, np.nan) - 1.0
    I = _index_on(index, sessions)
    idx_ret = np.where(ok, I[xs] / I[es - 1] - 1.0, np.nan)
    excess = ret - idx_ret - config.COST_ROUNDTRIP

    U = P.univ.to_numpy(bool)[wi] & np.isfinite(excess)
    univ_n = U.sum(axis=1)
    with np.errstate(invalid="ignore", divide="ignore"):
        univ_excess = np.where(U, excess, 0.0).sum(axis=1) / univ_n
    hz = wi + 1 + MAX_WAIT + hold
    horizon = np.where(hz <= T - 1, sessions.values[np.clip(hz, 0, T - 1)], np.datetime64("NaT"))

    # --- rows of the lists -------------------------------------------------------------------
    rj, rc, names = [], [], []
    for j, w in enumerate(weeks):
        codes = lists[w]
        if len(set(codes)) != len(codes):
            raise ValueError(f"{w.date()}: a code is listed twice")
        c = P.codes.get_indexer(codes)
        if (c < 0).any():
            raise KeyError(f"{w.date()}: codes not in the panel: {[k for k, i in zip(codes, c) if i < 0]}")
        rj += [j] * len(c)
        rc += list(c)
        names += list(codes)
    rj, rc = np.asarray(rj, dtype=int), np.asarray(rc, dtype=int)
    b = bought[rj, rc]
    keep = np.where(b, ok[rj, rc], wi[rj] + 1 + hold <= T - 1)
    sv = sessions.values
    df = pd.DataFrame({
        "week": weeks.values[rj],
        "code": np.asarray(names, dtype=object),
        "entry_date": np.where(b, sv[np.clip(e[rj, rc], 0, T - 1)], np.datetime64("NaT")),
        "entry": entry[rj, rc],
        "exit_date": np.where(ok[rj, rc], sv[xs[rj, rc]], np.datetime64("NaT")),
        "exit": ex[rj, rc],
        "ret": ret[rj, rc],
        "idx_ret": idx_ret[rj, rc],
        "excess": excess[rj, rc],
        "univ_excess": univ_excess[rj],
        "univ_n": univ_n[rj],
        "horizon": horizon[rj],
    })
    return df[keep].reset_index(drop=True)


def weekly(df: pd.DataFrame) -> pd.DataFrame:
    """One row per list day: pick_excess (mean excess of the bought picks), univ_excess, sel =
    pick_excess - univ_excess, n_picks, univ_n, entry_date (the earliest entry session of the picks;
    the date `summary` clusters on) and horizon."""
    g = df.groupby("week", sort=True)
    out = pd.DataFrame({
        "pick_excess": g["excess"].mean(),
        "univ_excess": g["univ_excess"].first(),
        "n_picks": g["excess"].count(),
        "univ_n": g["univ_n"].first(),
        "entry_date": g["entry_date"].min(),
        "horizon": g["horizon"].first(),
    })
    out.insert(2, "sel", out.pick_excess - out.univ_excess)
    out.index.name = "week"
    return out


def summary(weekly: pd.DataFrame, sample: tuple) -> dict:
    """Mean and cluster-robust t of pick_excess and sel over the weeks with list day >= sample start
    and horizon <= sample end. Clusters: calendar quarter of the week's entry session (overlapping
    60-session holdings of neighbouring weeks fall in the same cluster). NaN with fewer than 5 weeks."""
    start, end = pd.Timestamp(sample[0]), pd.Timestamp(sample[1])
    hz = pd.to_datetime(weekly["horizon"])
    wk = weekly[(weekly.index >= start) & hz.notna() & (hz <= end)]
    q = pd.to_datetime(wk["entry_date"]).dt.to_period("Q").astype(str).to_numpy()
    ex = stats.cluster_mean(wk["pick_excess"].to_numpy(float), q)
    sel = stats.cluster_mean(wk["sel"].to_numpy(float), q)
    return dict(n_weeks=int(len(wk)), mean_excess=ex["mean"], t_excess=ex["t"],
                mean_sel=sel["mean"], t_sel=sel["t"], clusters=sel["clusters"])


def verdict(design: dict, holdout: dict) -> tuple:
    """The pass rule (as stats.verdict, on sel): (1) design mean_sel > 0 and t_sel >= 2; (2) holdout
    mean_sel > 0 and >= half the design mean_sel; (3) design mean_excess > 0 (already net of costs).
    A NaN fails its condition."""
    def f(d, k):
        v = d.get(k, np.nan)
        return float(v) if v is not None else np.nan
    ds, dt, de, hs = f(design, "mean_sel"), f(design, "t_sel"), f(design, "mean_excess"), f(holdout, "mean_sel")
    c1 = bool(np.isfinite(ds) and np.isfinite(dt) and ds > 0 and dt >= 2)
    c2 = bool(np.isfinite(ds) and np.isfinite(hs) and hs > 0 and hs >= 0.5 * ds)
    c3 = bool(np.isfinite(de) and de > 0)
    return ("通過" if (c1 and c2 and c3) else "不通過"), dict(c1=c1, c2=c2, c3=c3)
