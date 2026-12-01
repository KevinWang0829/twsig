"""Throwaway: pre-registered 'aftershock' tests (see 餘波假設.md).

Usage: python3 aftershock.py <db_path> <out.json>
"""
import json, sys
import numpy as np, pandas as pd
import lab

D = lab.load(sys.argv[1])
dates = pd.Index(D.dates)
n = len(dates)
pos = np.arange(n)
tr = D.idx["發行量加權股價報酬指數"].astype(float)
r = tr.pct_change()
o50, c50 = D.adj_open["0050"], D.adj["0050"]
gap = o50.shift(-1) / c50 - 1.0                       # close t -> open t+1 (cannot be captured)
intra = c50.shift(-1) / o50.shift(-1) - 1.0           # open t+1 -> close t+1
f5 = c50.shift(-5) / o50.shift(-1) - 1.0              # open t+1 -> close t+5
f20 = c50.shift(-20) / o50.shift(-1) - 1.0
month = np.array([d[:7] for d in dates])
d20 = np.array([dates[i + 20] if i + 20 < n else "9999" for i in pos])


def sample(period):
    return np.asarray((dates >= period[0]) & (d20 <= period[1]))


S = {"design": sample(lab.DESIGN), "holdout": sample(lab.HOLDOUT)}


def cmp(y, flag, s):
    m = S[s] & np.isfinite(y.values)
    return lab.cluster_diff(y.values[m], flag.values[m].astype(float), month[m])


def test(flag, expect, ys):
    out = {}
    for name, y in ys.items():
        de, ho = cmp(y, flag, "design"), cmp(y, flag, "holdout")
        v, c = lab.verdict(de, ho, expect)
        out[name] = dict(design=de, holdout=ho, verdict=v, **c)
    return out


R = {}
ys = {"f5_primary": f5, "gap": gap, "intraday_next": intra, "f20": f20}

# --- 1: continuation after big market days ------------------------------------------------
R["A1_up3"] = test(r >= 0.03, +1, ys)
R["A1_down3"] = test(r <= -0.03, -1, ys)

# --- 2: first strong up day after a sharp fall --------------------------------------------
dd = tr / tr.rolling(20).max() - 1.0
stressed = dd.rolling(10).min() <= -0.07
raw = (stressed & (r >= 0.02)).fillna(False)
start = lab.first_in_window(raw.to_frame("x"), 10)["x"]
R["A2_start"] = test(start, +1, ys)
prior_low = tr.rolling(10).min()
fut_low = pd.concat([tr.shift(-k) for k in range(1, 21)], axis=1).min(axis=1)
false_start = fut_low < prior_low
ev = []
for i in pos[start.values]:
    s = "design" if S["design"][i] else "holdout" if S["holdout"][i] else "outside"
    ev.append(dict(date=dates[i], sample=s, ret=round(float(r.iloc[i]), 4), dd=round(float(dd.rolling(10).min().iloc[i]), 4),
                   gap=None if not np.isfinite(gap.iloc[i]) else round(float(gap.iloc[i]), 4),
                   f5=None if not np.isfinite(f5.iloc[i]) else round(float(f5.iloc[i]), 4),
                   f20=None if not np.isfinite(f20.iloc[i]) else round(float(f20.iloc[i]), 4),
                   false_start=bool(false_start.iloc[i]) if np.isfinite(fut_low.iloc[i]) else None))
R["A2_events"] = ev
for s in ("design", "holdout"):
    m = S[s] & start.values
    R[f"A2_false_start_{s}"] = dict(n=int(m.sum()), share=float(false_start.values[m].mean()) if m.sum() else None)
    base = S[s] & np.isfinite(f5.values)
    R[f"base_{s}"] = dict(f5=float(f5.values[base].mean()), f20=float(f20.values[S[s] & np.isfinite(f20.values)].mean()),
                          n_up3=int((S[s] & (r >= 0.03).values).sum()), n_down3=int((S[s] & (r <= -0.03).values).sum()))

# --- 3: which stocks continue on start days ----------------------------------------------
ex5, _ = lab.fwd_excess(D, 5)
p10 = D.adj / D.adj.shift(10) - 1.0
rank = p10.where(D.univ).rank(axis=1, pct=True)
worst = rank <= 0.10


def stocks(flagframe, s):
    rows = pos[S[s] & start.values]
    y, d, cl = [], [], []
    for i in rows:
        u = D.univ.values[i]
        y.append(ex5.values[i][u]); d.append(flagframe.values[i][u].astype(float)); cl.append(np.full(u.sum(), i))
    if not y:
        return dict(diff=np.nan, t=np.nan, n1=0, n0=0, m1=np.nan, m0=np.nan, clusters=0)
    return lab.cluster_diff(np.concatenate(y), np.concatenate(d), np.concatenate(cl))


for key, fr in (("A3_limit_up", D.lu), ("A3_worst_decile", worst)):
    de, ho = stocks(fr, "design"), stocks(fr, "holdout")
    v, c = lab.verdict(de, ho, +1)
    R[key] = dict(design=de, holdout=ho, verdict=v, **c)


def clean(o):
    if isinstance(o, dict):
        return {k: clean(v) for k, v in o.items()}
    if isinstance(o, list):
        return [clean(v) for v in o]
    if isinstance(o, (np.floating, float)):
        return None if not np.isfinite(o) else round(float(o), 5)
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.bool_,)):
        return bool(o)
    return o


json.dump(clean(R), open(sys.argv[2], "w"), ensure_ascii=False, indent=1)
print(json.dumps(clean(R), ensure_ascii=False, indent=1))
