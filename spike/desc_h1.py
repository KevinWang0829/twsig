"""Throwaway, DESCRIPTIVE (not pre-registered): does the H1 top quintile beat the index after costs?"""
import sys
import numpy as np, pandas as pd
from lab import load, entry_price, DESIGN, HOLDOUT, COST_ROUNDTRIP
D = load(sys.argv[1])
ENTRY = entry_price(D)
F = D.adj.shift(-60) / ENTRY - 1
tr = D.idx["發行量加權股價報酬指數"].astype(float)
TRF = tr.shift(-60) / tr.shift(-1) - 1
rev = D.rev
r = rev.assign(k=rev.ryear * 12 + rev.rmonth - 1).pivot(index="k", columns="code", values="revenue").sort_index()
r = r.reindex(range(int(r.index.min()), int(r.index.max()) + 1))
pm = r.shift(1).rolling(12, min_periods=12).max()
ratio = (r / pm).where(pm > 0)
dts = pd.Series(D.dates); pos = {d: i for i, d in enumerate(D.dates)}
rows = []
for ym, g in dts.groupby(dts.str[:7]):
    cand = g[g.str[8:10].astype(int) >= 11]
    if cand.empty: continue
    t = cand.iloc[0]
    k = int(ym[:4]) * 12 + int(ym[5:7]) - 2
    if k not in ratio.index: continue
    u = D.univ.loc[t].values
    x = ratio.loc[k].reindex(D.codes)
    cov = x[u].notna().mean()
    x = x[u & x.notna().values]
    if len(x) < 50: continue
    f = F.loc[t]
    top = f[x.index[x >= x.quantile(0.8)]]; bot = f[x.index[x <= x.quantile(0.2)]]
    rows.append(dict(date=t, top=top.mean() - COST_ROUNDTRIP, top_med=top.median() - COST_ROUNDTRIP, bot=bot.mean() - COST_ROUNDTRIP,
                     ew=f[D.codes[u]].mean() - COST_ROUNDTRIP, tr=TRF[t], etf=F.loc[t, "0050"] - COST_ROUNDTRIP, n=len(top), cov=cov))
R = pd.DataFrame(rows).dropna(subset=["top", "tr"])
for name, (a, b) in (("design 2007-2018", DESIGN), ("holdout 2019-2026", HOLDOUT)):
    lastok = D.dates[max(i for d, i in pos.items() if d <= b) - 61]
    S = R[(R.date >= a) & (R.date <= lastok)]
    print(f"\n{name}: months {len(S)}, avg stocks in top group {S.n.mean():.0f}, revenue coverage of universe {S['cov'].mean():.3f} (min {S['cov'].min():.3f})")
    print("mean 60-day return net of costs:", {c: round(float(S[c].mean()), 4) for c in ("top", "top_med", "bot", "ew", "tr", "etf")})
    d = S.top - S.tr
    print(f"top minus TR index: mean {d.mean():+.4f}, t {d.mean() / (d.std() / np.sqrt(len(d) / 3)):+.2f} (overlap-adjusted), share of months ahead {(d > 0).mean():.2f}, worst {d.min():+.3f}, best {d.max():+.3f}")
    d2 = S.top - S.etf
    print(f"top minus 0050: mean {d2.mean():+.4f}, share ahead {(d2 > 0).mean():.2f}")
    print("worst 60-day windows of top group:", S.nsmallest(3, "top")[["date", "top", "tr"]].round(3).values.tolist())
    y = S.assign(y=S.date.str[:4]).groupby("y")[["top", "tr", "etf", "ew"]].mean().round(3)
    print(y.T.to_string())
