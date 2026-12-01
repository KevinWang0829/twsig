"""Swing trades after a 120-day high (registrations/波段假設.md), reproducing spike/swing.py.

A trade: signal on day t (adjusted close at its 120-day high, in the universe, first in 120 days);
bought at the first open of days t+1..t+6 that exists and is not locked limit-up; evaluated to
day t+250. An exit rule fires on a close; the stock is sold at the next open that exists and is
not locked limit-down, and the proceeds sit in the index (bought and sold at ETF costs) to t+250.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from twsig import config, stats
from twsig.panel import Panel
from twsig.signals import exitline, revenue

H = 250                 # evaluation period in trading days from the signal day
HIGH_WINDOW = 120       # 120-day high; one signal per stock in 120 days
ENTRY_DAYS = 6          # entry waits up to 6 trading days (registrations/波段假設.md)
# the 60-session mean is exitline.ma60 (spec.MA_DAYS), shared with the backtest and the daily state
CB, CS = config.FEE, config.FEE + config.TAX_STOCK       # stock buy / sell cost
MB, MS = config.FEE, config.FEE + config.TAX_ETF         # index (0050-like) buy / sell cost
RULES = ("T15", "T25", "MA60")
COLUMNS = ["date", "code", "sample", "year", "rev", "R_hold", "D_hold", "peak", "keep_hold", "R_mkt", "D_mkt"] + \
    [f"{k}_{v}" for v in RULES for k in ("R", "D", "x", "days", "after", "keep")]
W3_GAP = -0.015         # W3: an exit rule may earn at most 1.5 points less than buy-and-hold
W3_REDUCTION = 0.30     # W3: and must cut the mean drawdown by at least 30%


def mdd(v: np.ndarray) -> float:
    """Maximum drawdown of a value path that starts from 1.0 (the cash put in)."""
    v = np.concatenate([[1.0], v])
    return float((v / np.maximum.accumulate(v) - 1.0).min())


def signals(P: Panel) -> pd.DataFrame:
    hi = P.adj.rolling(HIGH_WINDOW, min_periods=HIGH_WINDOW).max()
    return stats.first_in_window(((P.adj >= hi) & P.univ & P.traded).fillna(False), HIGH_WINDOW)


def _sample(d0: str, d1: str, samples: dict) -> str | None:
    for name, (a, b) in samples.items():
        if d0 >= a and d1 <= b:
            return name
    return None


def _exit(path, cond, e, end, ci, p0, aopen, locked_dn, idx, adj):
    """Returns R, MDD, exited, days held, stock return after the sale, value path."""
    hit = np.flatnonzero(cond)
    j = None
    if len(hit):
        for q in range(e + hit[0] + 1, end + 1):
            if np.isfinite(aopen[q, ci]) and not locked_dn[q, ci]:
                j = q
                break
    if j is None:
        v = path * (1 - CB)
        return v[-1] * (1 - CS) - 1.0, mdd(v), 0, end - e + 1, np.nan, v
    sale = aopen[j, ci] / p0 * (1 - CB) * (1 - CS)
    mk = sale * (1 - MB) * idx[j:end + 1] / idx[j]
    v = np.concatenate([path[:j - e] * (1 - CB), mk])
    return mk[-1] * (1 - MS) - 1.0, mdd(v), 1, j - e, adj[end, ci] / aopen[j, ci] - 1.0, v


def _need_index(idx: np.ndarray, dates: list, sig: np.ndarray) -> None:
    """Raise ValueError unless `idx` (aligned to `dates`) has a value from the first signal day to the
    last window end of the signals that are evaluated."""
    t = sig[sig + H < len(dates)]
    if not len(t):
        return
    a, b = int(t.min()), int(t.max()) + H
    gap = np.flatnonzero(~np.isfinite(idx[a:b + 1]))
    if len(gap):
        raise ValueError(f"the index has no value on {len(gap)} of the trade dates {dates[a]}..{dates[b]}, "
                         f"first {dates[a + gap[0]]} (is it keyed by the panel's date strings?)")


def trades(P: Panel, index: pd.Series | None = None, samples: dict | None = None) -> pd.DataFrame:
    """One row per trade (columns COLUMNS). `index` holds the money after a sale and is the market
    comparison; default P's total-return index. It is aligned to P.dates and must have a value on
    every date from the first signal day to the last window end (ValueError otherwise).
    `samples` is {name: (start, end)}: a trade counts in the first sample holding both its signal day
    and its window end, and its `sample` column is that name; default design and holdout."""
    index = P.idx[config.TR_INDEX] if index is None else index
    samples = {"design": config.DESIGN, "holdout": config.HOLDOUT} if samples is None else samples
    sig = signals(P).values
    dates, codes, n = list(P.dates), list(P.codes), len(P.dates)
    idx = pd.Series(index, dtype=float).reindex(P.dates).values
    _need_index(idx, dates, np.nonzero(sig)[0])
    adj, aopen = P.adj.values, P.adj_open.values
    locked_up, locked_dn = P.locked_up.fillna(False).values, P.locked_dn.fillna(False).values
    ma60 = exitline.ma60(P.adj).values
    rev = revenue.ratio_asof(P).values
    rows = []
    for t, ci in zip(*np.nonzero(sig)):
        end = t + H
        if end >= n:
            continue
        d0 = dates[t]
        s = _sample(d0, dates[end], samples)
        if s is None:
            continue
        e = next((t + k for k in range(1, ENTRY_DAYS + 1)
                  if np.isfinite(aopen[t + k, ci]) and not locked_up[t + k, ci]), None)
        if e is None:
            continue
        p0 = aopen[e, ci]
        path = adj[e:end + 1, ci] / p0
        if not np.all(np.isfinite(path)):
            continue
        vh = path * (1 - CB)
        row = dict(date=d0, code=codes[ci], sample=s, year=d0[:4], rev=rev[t, ci],
                   R_hold=vh[-1] * (1 - CS) - 1.0, D_hold=mdd(vh), peak=float(vh.max()),
                   keep_hold=float(vh[-1] / max(vh.max(), 1.0)),
                   R_mkt=idx[end] / idx[t] * (1 - MB) * (1 - MS) - 1.0, D_mkt=mdd(idx[t:end + 1] / idx[t]))
        flags = exitline.exit_flags(path, ma60[e:end + 1, ci] / p0)
        for v in RULES:
            R, dd, ex, days, after, val = _exit(path, flags[v], e, end, ci, p0, aopen, locked_dn, idx, adj)
            row.update({f"R_{v}": R, f"D_{v}": dd, f"x_{v}": ex, f"days_{v}": days, f"after_{v}": after,
                        f"keep_{v}": float(val[-1] / max(vh.max(), 1.0))})
        rows.append(row)
    return pd.DataFrame(rows, columns=COLUMNS)


def _sample_summary(g: pd.DataFrame) -> dict:
    o = {"n": int(len(g)), "stocks": int(g.code.nunique()),
         "W1_hold_minus_mkt": stats.cluster_mean(g.R_hold - g.R_mkt, g.year),
         "mean": {k: float(g[k].mean()) for k in ["R_hold", "R_mkt", "D_hold", "D_mkt"]},
         "median": {k: float(g[k].median()) for k in ["R_hold", "R_mkt"]},
         "share_hold_beats_mkt": float((g.R_hold > g.R_mkt).mean())}
    gr = g[np.isfinite(g.rev)]
    high = gr.rev >= 1
    o["W2_revhigh_vs_not"] = stats.cluster_diff((gr.R_hold - gr.R_mkt).values, high.astype(float).values,
                                                gr.year.values)
    o["W2_revhigh_minus_mkt"] = stats.cluster_mean((gr.R_hold - gr.R_mkt)[high], gr.year[high])
    o["exits"] = {}
    big = g[g.peak >= 2.0]
    for v in RULES:
        x = g[g[f"x_{v}"] == 1]
        o["exits"][v] = dict(
            dR_vs_hold=stats.cluster_mean(g[f"R_{v}"] - g.R_hold, g.year), R=float(g[f"R_{v}"].mean()),
            R_median=float(g[f"R_{v}"].median()), D=float(g[f"D_{v}"].mean()),
            D_reduction=float(1 - g[f"D_{v}"].mean() / g.D_hold.mean()),
            dR_vs_mkt=stats.cluster_mean(g[f"R_{v}"] - g.R_mkt, g.year), exited=float(g[f"x_{v}"].mean()),
            days_median=float(g[f"days_{v}"].median()),
            shaken_out=float((x[f"after_{v}"] > 0).mean()) if len(x) else np.nan,
            big_keep=float(big[f"keep_{v}"].mean()) if len(big) else np.nan,
            big_R=float(big[f"R_{v}"].mean()) if len(big) else np.nan)
    o["big_winners"] = dict(n=int(len(big)), share=float(len(big) / len(g)),
                            keep_hold=float(big.keep_hold.mean()) if len(big) else np.nan,
                            R_hold=float(big.R_hold.mean()) if len(big) else np.nan,
                            peak_mean=float(big.peak.mean()) if len(big) else np.nan)
    return o


def summary(trades: pd.DataFrame) -> dict:
    """Per-sample statistics and the registered verdicts W1-W3 (keys as spike/data/swing.json)."""
    R = {s: _sample_summary(g) for s, g in trades.groupby("sample")}
    d, h = R["design"], R["holdout"]
    w1d, w1h = d["W1_hold_minus_mkt"], h["W1_hold_minus_mkt"]
    R["W1_verdict"] = "通過" if (w1d["mean"] > 0 and abs(w1d["t"]) >= 2 and w1h["mean"] > 0
                               and w1h["mean"] >= 0.5 * w1d["mean"]) else "不通過"
    R["W2_verdict"] = stats.verdict(d["W2_revhigh_vs_not"], h["W2_revhigh_vs_not"], +1)[0]
    ok = [v for v in RULES if d["exits"][v]["dR_vs_hold"]["mean"] >= W3_GAP]
    if not ok:
        R["W3_selected"], R["W3_verdict"] = None, "不通過"
    else:
        best = min(ok, key=lambda v: abs(d["exits"][v]["D"]))
        good = all(x["exits"][best]["dR_vs_hold"]["mean"] >= W3_GAP and x["exits"][best]["D_reduction"] >= W3_REDUCTION
                   for x in (d, h))
        R["W3_selected"], R["W3_verdict"] = best, ("通過" if good else "不通過")
    return R
