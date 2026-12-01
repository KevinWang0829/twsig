"""Throwaway: sanity checks on prices + adjusted returns (no hypothesis results)."""
import sys, time
import numpy as np, pandas as pd
from lab import load, LIMIT_CHANGE
t0 = time.time()
D = load(sys.argv[1])
print("load s", round(time.time() - t0), "shape", D.close.shape, D.dates[0], D.dates[-1])
print("sign values", pd.Series(D.sign.values.ravel()).value_counts(dropna=False).head(8).to_dict())
yr = pd.Series(D.dates.str[:4], index=D.dates)
# 1 normal days: close - prevclose == signed chg ?
prev = D.close.shift(1)
sg = D.sign.replace({"+": 1.0, "-": -1.0}).where(D.sign.isin(["+", "-"]))
exp = prev + sg.astype(float) * D.chg
ok = exp.notna() & D.close.notna()
bad = ok & ((D.close - exp).abs() > 0.011)
print("normal-day rows", int(ok.values.sum()), "mismatch", int(bad.values.sum()))
# 2 X days
X = D.sign == "X"
hasf = D.factor.notna()
print("X days", int(X.values.sum()), "with ref", int((X & hasf).values.sum()), "unknown", D.n_unknown_ref,
      "factor w/o X", int((hasf & ~X & D.close.notna()).values.sum()))
print("unknown by year", (X & ~hasf).sum(axis=1).groupby(yr).sum().to_dict())
# 3 extreme returns
lim = pd.Series(np.where(D.dates < LIMIT_CHANGE, 0.07, 0.10), index=D.dates)
over = D.ret.abs().gt(lim + 0.012, axis=0) & D.univ
print("univ rows", int(D.univ.values.sum()), "ret beyond limit in univ", int(over.values.sum()))
s = D.ret.where(over).stack().sort_values()
print("most negative\n", s.head(12).round(3).to_string())
print("most positive\n", s.tail(12).round(3).to_string())
print("beyond-limit by year", over.sum(axis=1).groupby(yr).sum().to_dict())
# 4 known cases
for c, a, b in (("2327", "2025-08-20", "2025-08-28"), ("2330", "2026-06-08", "2026-06-16")):
    print(c, pd.DataFrame({"close": D.close[c], "ret": D.ret[c].round(4), "sign": D.sign[c], "f": D.factor[c]}).loc[a:b].to_string())
for c in ("2330", "2327", "0050", "2317"):
    a = D.adj[c]
    print(c, "TR 2007-01-02..2018-12-28", round(a["2018-12-28"] / a["2007-01-02"], 3), " ..2026-11-20", round(a["2026-11-20"] / a["2007-01-02"], 3),
          "price-only", round(D.close[c].ffill()["2026-11-20"] / D.close[c].ffill()["2007-01-02"], 3))
tr = D.idx["發行量加權股價報酬指數"].astype(float)
print("TR index", round(tr["2018-12-28"] / tr["2007-01-02"], 3), round(tr["2026-11-20"] / tr["2007-01-02"], 3), "missing", int(tr.isna().sum()))
print("universe size by year (mean)", D.univ.sum(axis=1).groupby(yr).mean().round(0).to_dict())
print("limit-up closes in univ by year", (D.lu & D.univ).sum(axis=1).groupby(yr).sum().to_dict())
print("limit-down closes in univ by year", (D.ld & D.univ).sum(axis=1).groupby(yr).sum().to_dict())
