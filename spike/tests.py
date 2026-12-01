"""Throwaway: run the pre-registered hypothesis tests.

Usage: python3 tests.py <db_path> design|holdout [out.json]
The holdout run reads cutoffs saved by the design run (design_cuts.pkl next to the db).
"""
import json, os, pickle, sys
import numpy as np
import pandas as pd
from lab import (load, fwd_excess, entry_price, cluster_diff, first_in_window, stack_events, pick,
                 DESIGN, HOLDOUT)

DB, WHICH = sys.argv[1], sys.argv[2]
OUT = sys.argv[3] if len(sys.argv) > 3 else None
PERIOD = DESIGN if WHICH == "design" else HOLDOUT
CUTS_PATH = os.path.join(os.path.dirname(DB), "design_cuts.pkl")
CUTS = {} if WHICH == "design" else pickle.load(open(CUTS_PATH, "rb"))

D = load(DB)
pos = {d: i for i, d in enumerate(D.dates)}
last_pos = max(i for d, i in pos.items() if d <= PERIOD[1])
ENTRY = entry_price(D)
EX = {n: fwd_excess(D, n, ENTRY)[0] for n in (20, 60, 120)}
RES = {"period": PERIOD, "which": WHICH, "n_days": int(len(D.dates)),
       "first_date": D.dates[0], "last_date": D.dates[-1]}


def eligible(dates, lead):
    """Event date inside the period and the whole forward window inside the same period."""
    p = np.array([pos[d] for d in dates])
    d = np.asarray(dates)
    return (d >= PERIOD[0]) & (p + lead <= last_pos)


def cd(ev, ycol, dcol="d"):
    return cluster_diff(ev[ycol], ev[dcol], ev.date.str[:7])


def clean(o):
    if isinstance(o, dict):
        return {k: clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [clean(v) for v in o]
    if isinstance(o, (np.floating, float)):
        return None if not np.isfinite(o) else round(float(o), 5)
    if isinstance(o, (np.integer,)):
        return int(o)
    return o


# ------------------------------------------------------------------ H1 revenue near record high
def h1():
    rev = D.rev
    if rev.empty:
        return {"skipped": "no revenue data"}
    r = rev.assign(k=rev.ryear * 12 + rev.rmonth - 1).pivot(index="k", columns="code", values="revenue").sort_index()
    r = r.reindex(range(int(r.index.min()), int(r.index.max()) + 1))
    prior_max = r.shift(1).rolling(12, min_periods=12).max()
    ratio = (r / prior_max).where(prior_max > 0)
    dts = pd.Series(D.dates)
    rows = []
    for ym, g in dts.groupby(dts.str[:7]):
        cand = g[g.str[8:10].astype(int) >= 11]
        if cand.empty:
            continue
        t = cand.iloc[0]
        if not eligible([t], 61)[0]:
            continue
        k = int(ym[:4]) * 12 + int(ym[5:7]) - 2          # revenue month = previous calendar month
        if k not in ratio.index:
            continue
        x = ratio.loc[k].reindex(D.codes)
        x = x[D.univ.loc[t].values & x.notna().values]
        if len(x) < 50:
            continue
        lo, hi = x.quantile(0.2), x.quantile(0.8)
        y = EX[60].loc[t]
        rows += [(t, c, 1, y[c]) for c in x.index[x >= hi]]
        rows += [(t, c, 0, y[c]) for c in x.index[x <= lo]]
    ev = pd.DataFrame(rows, columns=["date", "code", "d", "y"])
    return {"ex60": cd(ev, "y"), "months": int(ev.date.nunique()), "rev_codes": int(rev.code.nunique())}


# ------------------------------------------------------------------ H2 crowding after a run-up
def crowd_components():
    lu20 = D.lu.astype(float).rolling(20, min_periods=1).sum()
    lots = D.vol / 1000.0
    mchg = (D.mbal - D.mbal.shift(20)) / lots.rolling(20, min_periods=10).mean()
    dts = D.dtv.rolling(20, min_periods=10).sum() / D.vol.rolling(20, min_periods=10).sum()
    return lu20, mchg, dts


def pct_from(sorted_vals, x):
    x = np.asarray(x, float)
    out = np.searchsorted(sorted_vals, x, side="right") / max(len(sorted_vals), 1)
    return np.where(np.isfinite(x), out, np.nan)


def h2():
    r60 = D.adj / D.adj.shift(60) - 1
    hi60 = D.adj >= D.adj.rolling(60, min_periods=60).max() * (1 - 1e-9)
    flag = first_in_window(((r60 >= 0.5) & hi60 & D.univ).fillna(False), 60)
    ev = stack_events(flag)
    ev = ev[eligible(ev.date, 61)].reset_index(drop=True)
    lu20, mchg, dts = crowd_components()
    ev["lu20"], ev["mchg"], ev["dts"] = pick(lu20, ev), pick(mchg, ev), pick(dts, ev)
    if WHICH == "design":
        CUTS["h2_sorted"] = {c: np.sort(ev[c].dropna().values) for c in ("lu20", "mchg", "dts")}
    P = np.column_stack([pct_from(CUTS["h2_sorted"][c], ev[c]) for c in ("lu20", "mchg", "dts")])
    ev["score"] = np.nanmean(P, axis=1)
    if WHICH == "design":
        CUTS["h2_terc"] = (float(ev.score.quantile(1 / 3)), float(ev.score.quantile(2 / 3)))
    lo, hi = CUTS["h2_terc"]
    ev["d"] = np.where(ev.score >= hi, 1.0, np.where(ev.score <= lo, 0.0, np.nan))
    ev["ex20"], ev["ex60"] = pick(EX[20], ev), pick(EX[60], ev)
    fmin = D.adj[::-1].rolling(60, min_periods=1).min()[::-1].shift(-1) / D.adj - 1
    ev["crash"] = (pick(fmin, ev) <= -0.30).astype(float)
    h2.events = ev
    return {"n_events": int(len(ev)), "ex20": cd(ev, "ex20"), "ex60": cd(ev, "ex60"), "crash30": cd(ev, "crash"),
            "all_events_mean_ex60": float(ev.ex60.mean()), "all_events_crash_rate": float(ev.crash.mean()),
            "by_component_ex60": {c: cd(ev.assign(d=np.where(ev[c] >= ev[c].quantile(2 / 3), 1.0,
                                  np.where(ev[c] <= ev[c].quantile(1 / 3), 0.0, np.nan))), "ex60")
                                  for c in ("lu20", "mchg", "dts")}}


# ------------------------------------------------------------------ H3 margin rebuilt vs washed out after a crash
def h3():
    hi250 = D.adj.rolling(250, min_periods=200).max()
    flag = first_in_window(((D.adj < 0.6 * hi250) & D.univ).fillna(False), 250)
    ev = stack_events(flag)
    ev = ev[eligible(ev.date, 40 + 121)].reset_index(drop=True)
    mb0, mb40 = pick(D.mbal, ev), pick(D.mbal.shift(-40), ev)
    ev["mchg"] = np.where(mb0 >= 100, mb40 / mb0 - 1, np.nan)
    still = pick(D.univ.shift(-40).fillna(False), ev).astype(bool)
    ev["d"] = np.where(~still, np.nan, np.where(ev.mchg <= -0.2, 1.0, np.where(ev.mchg >= 0.2, 0.0, np.nan)))
    ev["ex60"], ev["ex120"] = pick(EX[60].shift(-40), ev), pick(EX[120].shift(-40), ev)
    h3.events = ev
    return {"n_events": int(len(ev)), "n_classified": int(ev.d.notna().sum()),
            "ex60": cd(ev, "ex60"), "ex120": cd(ev, "ex120"),
            "all_events_mean_ex60": float(ev.ex60.mean())}


def h3b():
    mm = D.mkt_margin
    col = [c for c in mm.columns if "融資金額" in c]
    if not col:
        return {"skipped": "no market margin amount; items=" + ",".join(map(str, mm.columns))}
    m = mm[col[0]].astype(float)
    ch = m / m.shift(10) - 1
    inper = (D.dates >= PERIOD[0]) & (D.dates <= PERIOD[1])
    if WHICH == "design":
        CUTS["h3b_thr"] = float(ch[inper].quantile(0.02))
    thr = CUTS["h3b_thr"]
    sig = first_in_window((ch <= thr).fillna(False).to_frame("x"), 60)["x"]
    tr = D.idx["發行量加權股價報酬指數"].astype(float)
    f50 = tr.shift(-51) / tr.shift(-1) - 1
    ok = pd.Series(eligible(D.dates, 52), index=D.dates)
    evs = [(d, round(float(ch[d]), 4), round(float(f50[d]), 4)) for d in D.dates[(sig & ok).values]]
    base = f50[ok.values]
    return {"threshold_10d_change": thr, "events": evs, "n": len(evs),
            "mean_after_signal": float(np.mean([e[2] for e in evs])) if evs else None,
            "unconditional_mean": float(base.mean()), "unconditional_sd": float(base.std()),
            "share_of_days_beating_uncond_mean": float(np.mean([e[2] > base.mean() for e in evs])) if evs else None}


# ------------------------------------------------------------------ H4 quarter-end trust buying with foreign selling
def h4():
    start = "2012-05-02"
    live = pd.Series(D.dates >= start, index=D.dates)
    it = D.it_net.fillna(0).where(live, axis=0)
    fn = D.f_net.fillna(0).where(live, axis=0)
    it20 = it.rolling(20, min_periods=20).sum()
    f20 = fn.rolling(20, min_periods=20).sum()
    v20 = D.vol.rolling(20, min_periods=15).sum()
    x = it20 / v20
    dts = pd.Series(D.dates)
    q = dts.str[:4] + "Q" + ((dts.str[5:7].astype(int) - 1) // 3 + 1).astype(str)
    qend = dts.groupby(q).last()
    complete = dts.groupby(q).apply(lambda g: g.iloc[-1][5:7] in ("03", "06", "09", "12") and int(g.iloc[-1][8:10]) >= 24)
    rows = []
    for qq, t in qend.items():
        if not complete[qq] or not eligible([t], 61)[0]:
            continue
        xs = x.loc[t][D.univ.loc[t].values].dropna()
        if len(xs) < 50:
            continue
        cut = xs.quantile(0.9)
        sig = (xs >= cut) & (xs > 0) & (f20.loc[t].reindex(xs.index) < 0)
        y = EX[60].loc[t].reindex(xs.index)
        rows += [(t, c, float(sig[c]), y[c]) for c in xs.index]
    ev = pd.DataFrame(rows, columns=["date", "code", "d", "y"])
    if ev.empty:
        return {"skipped": "no institutional data in period"}
    return {"quarters": int(ev.date.nunique()), "ex60": cd(ev, "y")}


# ------------------------------------------------------------------ H5 frequent limit-ups
def h5():
    net = (D.lu.astype(float) - D.ld.astype(float)).rolling(60, min_periods=40).sum()
    dts = pd.Series(D.dates)
    mend = dts.groupby(dts.str[:7]).last()
    rows = []
    for t in mend.values:
        if not eligible([t], 61)[0]:
            continue
        u = D.univ.loc[t].values
        n = net.loc[t][u].dropna()
        y20, y60 = EX[20].loc[t], EX[60].loc[t]
        rows += [(t, c, 1.0, y20[c], y60[c]) for c in n.index[n >= 3]]
        rows += [(t, c, 0.0, y20[c], y60[c]) for c in n.index[n == 0]]
    ev = pd.DataFrame(rows, columns=["date", "code", "d", "ex20", "ex60"])
    return {"months": int(ev.date.nunique()), "ex20": cd(ev, "ex20"), "ex60": cd(ev, "ex60")}


if __name__ == "__main__":
    for name, fn in (("H1", h1), ("H2", h2), ("H3", h3), ("H3b", h3b), ("H4", h4), ("H5", h5)):
        try:
            RES[name] = fn()
        except Exception as e:                                  # keep going, record the failure
            import traceback
            RES[name] = {"error": repr(e), "trace": traceback.format_exc()[-600:]}
    if WHICH == "design":
        pickle.dump(CUTS, open(CUTS_PATH, "wb"))
    out = json.dumps(clean(RES), ensure_ascii=False, indent=1)
    if OUT:
        open(OUT, "w").write(out)
    print(out)
