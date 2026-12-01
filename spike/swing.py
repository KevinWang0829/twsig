"""Throwaway: pre-registered swing-trade tests (see 波段假設.md).

Usage: python3 swing.py <db_path> <out.json>
"""
import json, sys
import numpy as np, pandas as pd
import lab

D = lab.load(sys.argv[1])
dates = list(D.dates)
codes = list(D.codes)
n = len(dates)
H = 250
CB, CS = 0.001425, 0.001425 + 0.003          # stock buy / sell cost
MB, MS = 0.001425, 0.001425 + 0.001          # market (0050-like) buy / sell cost

adj = D.adj.values
aopen = D.adj_open.values
locked_up = D.locked_up.fillna(False).values
locked_dn = D.locked_dn.fillna(False).values
ma60 = D.adj.rolling(60, min_periods=60).mean().values
idx = D.idx["發行量加權股價報酬指數"].astype(float).ffill().values

hi = D.adj.rolling(120, min_periods=120).max()
sig = ((D.adj >= hi) & D.univ & D.traded).fillna(False)
sig = lab.first_in_window(sig, 120).values

# --- revenue: latest published month vs max of the 12 months before it ---------------------
rev = D.rev
r = rev.assign(k=rev.ryear * 12 + rev.rmonth - 1).pivot(index="k", columns="code", values="revenue").sort_index()
r = r.reindex(range(int(r.index.min()), int(r.index.max()) + 1))
pm = r.shift(1).rolling(12, min_periods=12).max()
ratio = (r / pm).where(pm > 0).reindex(columns=codes)


def rev_ratio(t, ci):
    d = dates[t]
    y, m, day = int(d[:4]), int(d[5:7]), int(d[8:10])
    k = y * 12 + m - (2 if day >= 11 else 3)
    if k not in ratio.index:
        return np.nan
    return ratio.values[ratio.index.get_loc(k), ci]


def mdd(v):
    v = np.concatenate([[1.0], v])
    return float((v / np.maximum.accumulate(v) - 1.0).min())


def run_exit(path, cond, e, end, ci, p0):
    """path: closes e..end relative to entry price. cond: exit signal per day. Returns R, MDD, exited, hold days, sale/price info."""
    hit = np.flatnonzero(cond)
    j = None
    if len(hit):
        for q in range(e + hit[0] + 1, end + 1):
            if np.isfinite(aopen[q, ci]) and D.open.values[q, ci] == D.open.values[q, ci] and not locked_dn[q, ci]:
                j = q
                break
    if j is None:
        v = path * (1 - CB)
        return v[-1] * (1 - CS) - 1.0, mdd(v), 0, end - e + 1, np.nan, v
    sale = aopen[j, ci] / p0 * (1 - CB) * (1 - CS)
    mk = sale * (1 - MB) * idx[j:end + 1] / idx[j]
    v = np.concatenate([path[:j - e] * (1 - CB), mk])
    return mk[-1] * (1 - MS) - 1.0, mdd(v), 1, j - e, adj[end, ci] / aopen[j, ci] - 1.0, v


rows = []
ts, cs = np.nonzero(sig)
for t, ci in zip(ts, cs):
    end = t + H
    if end >= n:
        continue
    d0, d1 = dates[t], dates[end]
    if d0 >= lab.DESIGN[0] and d1 <= lab.DESIGN[1]:
        s = "design"
    elif d0 >= lab.HOLDOUT[0] and d1 <= lab.HOLDOUT[1]:
        s = "holdout"
    else:
        continue
    e = None
    for k in range(1, 7):
        if np.isfinite(aopen[t + k, ci]) and not locked_up[t + k, ci]:
            e = t + k
            break
    if e is None:
        continue
    p0 = aopen[e, ci]
    path = adj[e:end + 1, ci] / p0
    if not np.all(np.isfinite(path)):
        continue
    vh = path * (1 - CB)
    row = dict(date=d0, code=codes[ci], sample=s, year=d0[:4], rev=rev_ratio(t, ci),
               R_hold=vh[-1] * (1 - CS) - 1.0, D_hold=mdd(vh), peak=float(vh.max()), keep_hold=float(vh[-1] / max(vh.max(), 1.0)),
               R_mkt=idx[end] / idx[t] * (1 - MB) * (1 - MS) - 1.0, D_mkt=mdd(idx[t:end + 1] / idx[t]))
    rm = np.maximum.accumulate(path)
    conds = {"T15": path <= 0.85 * rm, "T25": path <= 0.75 * rm, "MA60": adj[e:end + 1, ci] < ma60[e:end + 1, ci]}
    for name, cond in conds.items():
        R, dd, ex, days, after, v = run_exit(path, cond, e, end, ci, p0)
        row[f"R_{name}"], row[f"D_{name}"], row[f"x_{name}"], row[f"days_{name}"], row[f"after_{name}"] = R, dd, ex, days, after
        row[f"keep_{name}"] = float(v[-1] / max(vh.max(), 1.0))      # end value relative to the buy-and-hold peak
    rows.append(row)

E = pd.DataFrame(rows)
E.to_pickle("data/swing_events.pkl")
V = ["T15", "T25", "MA60"]


def cmean(x, cl):
    """Mean with cluster-robust t."""
    x = np.asarray(x, float); ok = np.isfinite(x); x, cl = x[ok], np.asarray(cl)[ok]
    if len(x) < 5:
        return dict(mean=None, t=None, n=int(len(x)), clusters=0)
    m = x.mean(); u = pd.Series(x - m).groupby(cl).sum().values; G = len(u)
    se = np.sqrt((u ** 2).sum() * G / max(G - 1, 1)) / len(x)
    return dict(mean=float(m), t=float(m / se) if se > 0 else None, n=int(len(x)), clusters=int(G))


R = {}
for s, g in E.groupby("sample"):
    o = {"n": int(len(g)), "stocks": int(g.code.nunique()),
         "W1_hold_minus_mkt": cmean(g.R_hold - g.R_mkt, g.year),
         "mean": {k: float(g[k].mean()) for k in ["R_hold", "R_mkt", "D_hold", "D_mkt"]},
         "median": {k: float(g[k].median()) for k in ["R_hold", "R_mkt"]},
         "share_hold_beats_mkt": float((g.R_hold > g.R_mkt).mean())}
    gr = g[np.isfinite(g.rev)]
    o["W2_revhigh_vs_not"] = lab.cluster_diff((gr.R_hold - gr.R_mkt).values, (gr.rev >= 1).astype(float).values, gr.year.values)
    o["W2_revhigh_minus_mkt"] = cmean((gr.R_hold - gr.R_mkt)[gr.rev >= 1], gr.year[gr.rev >= 1])
    o["exits"] = {}
    big = g[g.peak >= 2.0]
    for v in V:
        x = g[g[f"x_{v}"] == 1]
        o["exits"][v] = dict(
            dR_vs_hold=cmean(g[f"R_{v}"] - g.R_hold, g.year), R=float(g[f"R_{v}"].mean()), R_median=float(g[f"R_{v}"].median()),
            D=float(g[f"D_{v}"].mean()), D_reduction=float(1 - g[f"D_{v}"].mean() / g.D_hold.mean()),
            dR_vs_mkt=cmean(g[f"R_{v}"] - g.R_mkt, g.year), exited=float(g[f"x_{v}"].mean()), days_median=float(g[f"days_{v}"].median()),
            shaken_out=float((x[f"after_{v}"] > 0).mean()) if len(x) else None,
            big_keep=float(big[f"keep_{v}"].mean()) if len(big) else None, big_R=float(big[f"R_{v}"].mean()) if len(big) else None)
    o["big_winners"] = dict(n=int(len(big)), share=float(len(big) / len(g)), keep_hold=float(big.keep_hold.mean()) if len(big) else None,
                            R_hold=float(big.R_hold.mean()) if len(big) else None, peak_mean=float(big.peak.mean()) if len(big) else None)
    R[s] = o

# --- verdicts ---------------------------------------------------------------------------------
d, h = R["design"], R["holdout"]
w1d, w1h = d["W1_hold_minus_mkt"], h["W1_hold_minus_mkt"]
R["W1_verdict"] = "通過" if (w1d["mean"] > 0 and abs(w1d["t"]) >= 2 and w1h["mean"] > 0 and w1h["mean"] >= 0.5 * w1d["mean"]) else "不通過"
R["W2_verdict"] = lab.verdict(d["W2_revhigh_vs_not"], h["W2_revhigh_vs_not"], +1)[0]
ok = [v for v in V if d["exits"][v]["dR_vs_hold"]["mean"] >= -0.015]
if not ok:
    R["W3_selected"], R["W3_verdict"] = None, "不通過"
else:
    best = min(ok, key=lambda v: abs(d["exits"][v]["D"]))
    good = all(x["exits"][best]["dR_vs_hold"]["mean"] >= -0.015 and x["exits"][best]["D_reduction"] >= 0.30 for x in (d, h))
    R["W3_selected"], R["W3_verdict"] = best, ("通過" if good else "不通過")


def clean(o):
    if isinstance(o, dict):
        return {k: clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [clean(v) for v in o]
    if isinstance(o, (np.floating, float)):
        return None if not np.isfinite(o) else round(float(o), 5)
    if isinstance(o, np.integer):
        return int(o)
    if isinstance(o, np.bool_):
        return bool(o)
    return o


json.dump(clean(R), open(sys.argv[2], "w"), ensure_ascii=False, indent=1)
print(json.dumps(clean(R), ensure_ascii=False, indent=1))
