import sys
import numpy as np, pandas as pd
from lab import load, LIMIT_CHANGE
D = load(sys.argv[1])
yr = D.dates.str[:4]
print("unknown ref days", D.n_unknown_ref, "in univ", int((D.unknown_ref & D.univ).values.sum()),
      "by year", D.unknown_ref.sum(axis=1).groupby(yr).sum().to_dict())
lim = pd.Series(np.where(D.dates < LIMIT_CHANGE, 0.07, 0.10), index=D.dates)
over = D.ret.abs().gt(lim + 0.006, axis=0) & D.close.notna()
print("all rows", int(D.close.notna().values.sum()), "ret beyond limit", int(over.values.sum()), "in univ", int((over & D.univ).values.sum()))
s = D.ret.where(over & D.univ).stack().sort_values()
print(pd.DataFrame({"ret": s.round(3), "sign": D.sign.where(over & D.univ).stack().reindex(s.index)}).to_string())
# validation: on X days with a recorded factor, does next-day TWSE change agree? and ex-div implied by chg on non-X days
prev = D.close.ffill().shift(1)
exp = D.close - np.sign(D.ret) * 0  # placeholder
mm = (D.sign.isin(["+", "-", ""])) & ((D.base - prev).abs() > 0.011) & prev.notna()
print("non-X days where exchange reference != previous close:", int(mm.values.sum()), "in univ", int((mm & D.univ).values.sum()))
r = (D.base / prev - 1).where(mm).stack()
print("implied reference/prev close quantiles", r.quantile([0, .05, .5, .95, 1]).round(3).to_dict())
for c in ("2330", "2327", "0050", "2317", "2454"):
    a = D.adj[c]
    print(c, "TR 2007-01-02..2018-12-28", round(a["2018-12-28"] / a["2007-01-02"], 3), " ..2026-11-20", round(a["2026-11-20"] / a["2007-01-02"], 3))
tr = D.idx["發行量加權股價報酬指數"].astype(float)
print("TR index", round(tr["2018-12-28"] / tr["2007-01-02"], 3), round(tr["2026-11-20"] / tr["2007-01-02"], 3))
# equal-weight universe daily return vs TR index: correlation and annual
ew = D.ret.where(D.univ.shift(1).fillna(False)).mean(axis=1)
ir = tr.pct_change()
print("corr(ew univ, TR index) daily", round(ew.corr(ir), 3))
print(pd.DataFrame({"ew": (1 + ew).groupby(yr).prod() - 1, "tr": (1 + ir.fillna(0)).groupby(yr).prod() - 1}).round(3).T.to_string())
