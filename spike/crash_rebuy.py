import sys, time
import numpy as np, pandas as pd
sys.path.insert(0, "src")
from twsig import config, panel, stats
from twsig.signals import shock
from twsig.timing import rebuy
t0 = time.time()
P = panel.load_panel(config.TWSE_DB)
idx = pd.Series(P.idx[config.TR_INDEX], dtype=float).reindex(P.dates)
T = shock.table(idx.dropna()).reindex(P.dates)
n = len(P.dates)
alert = T.shock_alert.fillna(False).values.astype(bool)
reb = T.rebound_day.fillna(False).values.astype(bool)
deep = np.zeros(n, bool)                       # first day dd20 <= -10% within 40 days after an alert
for a in np.flatnonzero(alert):
    for k in range(a, min(a + 41, n)):
        if T.dd20.values[k] <= -0.10: deep[k] = True; break
evs = rebuy.events(P, {"開發": config.DESIGN, "檢查": config.HOLDOUT})
print("events", len(evs), f"{time.time()-t0:.0f}s", flush=True)
# events whose sale falls within 60 sessions before/after an alert: "sold in the drop"
al = np.flatnonzero(alert)
near = np.array([np.any((al >= ev.s - 40) & (al <= ev.s + 20)) for ev in evs])
out = []
for name, trig in (("急跌通知", alert), ("起漲日", reb), ("跌到10%", deep)):
    c = rebuy.compare_events(P, idx, evs, {i: trig for i in range(len(evs))})
    c["d"] = c.R_b - c.R_a
    c["near"] = near
    for smp in ("開發", "檢查"):
        for nm, g in (("全部", c[c["sample"] == smp]), ("急跌中賣出", c[(c["sample"] == smp) & c.near])):
            r = stats.cluster_mean(g.d.values, g.year.values)
            ch = g[g.buy_a.astype(str) != g.buy_b.astype(str)]
            out.append(dict(trig=name, sample=smp, set=nm, n=len(g), changed=len(ch), d=r["mean"], t=r["t"],
                            d_changed=ch.d.mean() if len(ch) else np.nan,
                            Da=g.D_a.mean(), Db=g.D_b.mean(),
                            ra=np.nanmedian(ch.ratio_a.astype(float)) if len(ch) else np.nan,
                            rb=np.nanmedian(ch.ratio_b.astype(float)) if len(ch) else np.nan,
                            failed=ch.failed_b.mean() if len(ch) else np.nan))
    c.to_csv(sys.argv[1] + f"/crash_rebuy_{name}.csv", index=False)
    print(name, f"{time.time()-t0:.0f}s", flush=True)
O = pd.DataFrame(out)
O.to_csv(sys.argv[1] + "/crash_rebuy_summary.csv", index=False)
pd.set_option("display.width", 220)
print(O.to_string(float_format=lambda v: f"{v:.4f}"))
