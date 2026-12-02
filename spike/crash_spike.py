"""Spike: buy individual stocks near the low of a fast market drop (exploratory, full data)."""
import sys, time, json
import numpy as np, pandas as pd
sys.path.insert(0, "src")
from twsig import config, panel
from twsig.signals import shock
from twsig.studies.swing import CB, CS, MB, MS

t0 = time.time()
P = panel.load_panel(config.TWSE_DB)
print("panel", P.dates[0], P.dates[-1], len(P.codes), f"{time.time()-t0:.0f}s", flush=True)
dates = list(P.dates); n = len(dates)
idx = pd.Series(P.idx[config.TR_INDEX], dtype=float).reindex(P.dates)
T = shock.table(idx.dropna()).reindex(P.dates)
alert = T.shock_alert.fillna(False).values.astype(bool)
reb = T.rebound_day.fillna(False).values.astype(bool)
dd20 = T.dd20.values
I = idx.values
adj, aopen = P.adj.values, P.adj_open.values
univ = P.univ.fillna(False).values.astype(bool)
lockup = P.locked_up.fillna(False).values.astype(bool)
lu = P.lu.fillna(False).values.astype(bool)

eps = []
for a in np.flatnonzero(alert):
    j = min(a + 40, n - 1)
    rr = [k for k in range(a, j + 1) if reb[k]]
    dp = [k for k in range(a, j + 1) if dd20[k] <= -0.10]
    eps.append(dict(a=a, date=dates[a], sig={"急跌通知": a, "起漲日": rr[0] if rr else None,
                                               "跌到10%": dp[0] if dp else None}))

def sample(d):
    if "2007-01-01" <= d <= "2018-12-31": return "開發"
    if "2019-01-01" <= d <= "2026-11-20": return "檢查"
    return None

HS = (20, 60, 120)
rows = []
for e in eps:
    for sname, k in e["sig"].items():
        if k is None or k + 1 >= n: continue
        ok = univ[k] & np.isfinite(aopen[k + 1]) & ~lockup[k + 1] & np.isfinite(adj[k])
        lo20 = adj[k] / np.nanmax(adj[max(0, k - 20):k + 1], axis=0) - 1
        pre = adj[max(0, k - 20)] / adj[max(0, k - 140)] - 1        # strength before the drop
        bask = {"全部平均": ok}
        f = np.where(ok, lo20, np.nan)
        if np.isfinite(f).sum() >= 50:
            bask["跌最多一成"] = ok & (f <= np.nanquantile(f, 0.1))
        g = np.where(ok & np.isfinite(pre), pre, np.nan)
        if np.isfinite(g).sum() >= 50:
            bask["跌前最強一成"] = ok & (g >= np.nanquantile(g, 0.9))
        if sname == "起漲日":
            bask["當天漲停"] = ok & lu[k]
        for H in HS:
            if k + H >= n: continue
            ir = I[k + H] / I[k] - 1
            for bname, m in bask.items():
                if m.sum() == 0: continue
                sr = adj[k + H, m] / aopen[k + 1, m] * (1 - MS) * (1 - CB) * (1 - CS) - 1
                sr = sr[np.isfinite(sr)]
                if len(sr) == 0: continue
                rows.append(dict(ep=e["date"], sample=sample(e["date"]), sig=sname, day=dates[k],
                                 basket=bname, H=H, n=len(sr), stock=float(sr.mean()), mkt=float(ir),
                                 ex=float(sr.mean() - ir), win=float(np.mean(sr > ir))))
R = pd.DataFrame(rows)
R.to_csv(sys.argv[1] + "/crash_rows.csv", index=False)

def tt(x):
    x = np.asarray(x, float); x = x[np.isfinite(x)]
    if len(x) < 3: return np.nan, np.nan, len(x)
    return x.mean(), x.mean() / (x.std(ddof=1) / np.sqrt(len(x))), len(x)

out = []
for (smp, sig, b, H), g in R[R["sample"].notna()].groupby(["sample", "sig", "basket", "H"]):
    m, t, k = tt(g.ex)
    out.append(dict(sample=smp, sig=sig, basket=b, H=H, eps=k, ex=m, t=t,
                    stock=g.stock.mean(), mkt=g.mkt.mean(), beat=float(np.mean(g.ex > 0))))
S = pd.DataFrame(out)
S.to_csv(sys.argv[1] + "/crash_summary.csv", index=False)
pd.set_option("display.width", 200); pd.set_option("display.max_rows", 200)
print(S[S.H == 60].sort_values(["sig", "basket", "sample"]).to_string(float_format=lambda v: f"{v:.3f}"))
print(f"done {time.time()-t0:.0f}s")
