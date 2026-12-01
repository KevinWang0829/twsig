import sys
import numpy as np, pandas as pd
from lab import load
D = load(sys.argv[1])
X = (D.sign == "X") & D.factor.isna()
prev = D.close.ffill().shift(1)
gap = (D.open / prev - 1)
first = D.close.notna().cumsum() == 1
untr_prev = D.close.shift(1).isna() & ~first
s = pd.DataFrame({"gap": gap.where(X).stack()})
s["univ"] = D.univ.where(X).stack().reindex(s.index).astype(bool)
print("unknown X total", int(X.values.sum()), "first day", int((X & first).values.sum()),
      "prev day untraded", int((X & untr_prev).values.sum()), "in univ", int((X & D.univ).values.sum()))
print("gap abs quantiles all", s.gap.abs().quantile([.5, .9, .99, .999]).round(4).to_dict())
u = s[s.univ]
print("gap abs quantiles univ", u.gap.abs().quantile([.5, .9, .99, .999]).round(4).to_dict(), "n", len(u))
print("univ |gap|>3%:", int((u.gap.abs() > 0.03).sum()), " >10%:", int((u.gap.abs() > 0.10).sum()))
print(u[u.gap.abs() > 0.10].round(3).sort_values("gap").to_string()[:3000])
# what does X look like for a universe stock with small gap?
ex = u[u.gap.abs() < 0.03].tail(6)
print(ex)
for (d, c) in list(ex.index[:3]):
    i = D.dates.get_loc(d)
    print(c, pd.DataFrame({"o": D.open[c], "c": D.close[c], "sign": D.sign[c], "chg": D.chg[c], "vol": D.vol[c]}).iloc[i - 2:i + 2].to_string())
print("unknown X in univ by year", (X & D.univ).sum(axis=1).groupby(D.dates.str[:4]).sum().to_dict())
