"""Throwaway research library: load TWSE data from SQLite, build adjusted returns, event-study helpers."""
import re, sqlite3
import numpy as np
import pandas as pd

DESIGN = ("2007-01-01", "2018-12-31")
HOLDOUT = ("2019-01-01", "2026-11-20")
COST_ROUNDTRIP = 0.001425 * 2 + 0.003
LIMIT_CHANGE = "2015-06-01"          # daily price limit 7% -> 10%
STOCK = re.compile(r"^[1-9]\d{3}$")


class Data:
    pass


def load(db):
    con = sqlite3.connect(db)
    px = pd.read_sql("SELECT date,code,open,high,low,close,vol,val,sign,chg FROM px", con)
    D = Data()
    for f in ("open", "high", "low", "close", "vol", "val", "chg"):
        setattr(D, f, px.pivot(index="date", columns="code", values=f).sort_index())
    D.sign = px.pivot(index="date", columns="code", values="sign").sort_index()
    dates, codes = D.close.index, D.close.columns
    D.dates, D.codes = dates, codes

    # --- adjusted (total-return) series -------------------------------------------------
    act = pd.read_sql("SELECT date,code,before,ref FROM actions", con)
    act = act[act.code.isin(codes) & act.date.isin(dates) & (act.before > 0) & (act.ref > 0)]
    act["f"] = act.ref / act.before
    fac = act.groupby(["date", "code"]).f.prod().unstack().reindex(index=dates, columns=codes)
    D.factor = fac
    prev = D.close.ffill().shift(1)
    # Ordinary days: the exchange's own change column already measures from the correct reference
    # price (it absorbs typhoon-shifted ex-dates, ETF splits, pre-2011 capital changes).
    sgn = pd.DataFrame(np.where(D.sign == "+", 1.0, np.where(D.sign == "-", -1.0,
                       np.where(D.sign == "", 0.0, np.nan))), index=dates, columns=codes)
    base = D.close - sgn * D.chg.fillna(0.0)
    # 'X' days = exchange publishes no change (ex-right, capital change, first day, day after a halt).
    #   1. reference price on record            -> previous close x factor
    #   2. no record, gap within the daily limit -> previous close (a halt; the gap is a real return)
    #   3. no record, gap beyond the limit       -> the reference was reset and we do not know it:
    #                                              use today's open, so no fake jump enters returns
    isx = D.sign == "X"
    lim0 = pd.Series(np.where(dates < LIMIT_CHANGE, 0.07, 0.10), index=dates)
    gap = (D.open / prev - 1.0).abs()
    within = gap.le(lim0 + 0.005, axis=0)
    base_x = (prev * fac).where(fac.notna(), prev.where(within, D.open))
    base = base.where(~isx, base_x)
    unknown = isx & fac.isna() & ~within & prev.notna()
    D.n_unknown_ref = int(unknown.values.sum())
    D.unknown_ref = unknown
    D.base = base
    ret = D.close / base - 1.0
    D.ret = ret
    adj = (1.0 + ret.fillna(0.0)).cumprod()
    started = D.close.notna().cumsum() > 0
    D.adj = adj.where(started)                              # ffilled through halts / after delisting
    ratio = D.adj / D.close.ffill()
    D.adj_open = D.open * ratio
    D.traded = D.close.notna()

    # --- limit-up / limit-down closes ---------------------------------------------------
    lim = pd.Series(np.where(dates < LIMIT_CHANGE, 0.07, 0.10), index=dates)
    thr = lim - 0.006
    D.lu = ret.ge(thr, axis=0) & (D.close == D.high)
    D.ld = ret.le(-thr, axis=0) & (D.close == D.low)
    D.locked_up = D.lu & (D.high == D.low)
    D.locked_dn = D.ld & (D.high == D.low)

    # --- universe -----------------------------------------------------------------------
    iscommon = pd.Series([bool(STOCK.match(c)) and not c.startswith("91") for c in codes], index=codes)
    val20 = D.val.rolling(20, min_periods=15).mean()
    D.univ = (val20 >= 3e7) & (D.close >= 10) & D.traded
    D.univ = D.univ.loc[:, :] & iscommon.values[None, :]

    # --- other tables -------------------------------------------------------------------
    def wide(sql, col):
        t = pd.read_sql(sql, con)
        if t.empty:
            return pd.DataFrame(index=dates, columns=codes, dtype=float)
        return t.pivot(index="date", columns="code", values=col).reindex(index=dates, columns=codes)
    D.mbal = wide("SELECT date,code,mbal FROM margin", "mbal")
    D.it_net = wide("SELECT date,code,it_net FROM inst", "it_net")
    D.f_net = wide("SELECT date,code,f_net FROM inst", "f_net")
    D.dtv = wide("SELECT date,code,shares FROM dt", "shares")
    idx = pd.read_sql("SELECT date,name,close FROM idx", con).pivot(index="date", columns="name", values="close")
    D.idx = idx.reindex(dates)
    D.mkt_margin = pd.read_sql("SELECT date,item,bal FROM margin_mkt", con).pivot(index="date", columns="item", values="bal").reindex(dates)
    try:
        D.rev = pd.read_sql("SELECT code,ryear,rmonth,revenue FROM rev", con)
    except Exception:
        D.rev = pd.DataFrame(columns=["code", "ryear", "rmonth", "revenue"])
    con.close()
    return D


def entry_price(D, max_wait=5):
    """Adjusted price at which a signal on day t gets bought: next open, skipping locked limit-up days."""
    e = D.adj_open.shift(-1)
    blocked = D.locked_up.shift(-1).fillna(False) | D.adj_open.shift(-1).isna()
    for k in range(2, max_wait + 2):
        nxt = D.adj_open.shift(-k)
        nb = D.locked_up.shift(-k).fillna(False) | nxt.isna()
        e = e.where(~blocked, nxt)
        blocked = blocked & nb
    return e.where(~blocked)


def fwd_excess(D, n, entry=None):
    """Forward n-day return from entry (next open) to close[t+n], minus universe equal-weight mean."""
    if entry is None:
        entry = entry_price(D)
    f = D.adj.shift(-n) / entry - 1.0
    bench = f.where(D.univ).mean(axis=1)
    return f.sub(bench, axis=0), f


def cluster_diff(y, d, cluster):
    """Difference in means (d==1 minus d==0) with cluster-robust standard error."""
    y, d = np.asarray(y, float), np.asarray(d, float)
    ok = np.isfinite(y) & np.isfinite(d)
    y, d, cluster = y[ok], d[ok], np.asarray(cluster)[ok]
    if d.sum() < 5 or (1 - d).sum() < 5:
        return dict(diff=np.nan, t=np.nan, n1=int(d.sum()), n0=int((1 - d).sum()), m1=np.nan, m0=np.nan, clusters=0)
    X = np.column_stack([np.ones_like(d), d])
    XtXi = np.linalg.inv(X.T @ X)
    b = XtXi @ X.T @ y
    u = y - X @ b
    meat = np.zeros((2, 2))
    df = pd.DataFrame({"c": cluster, "u0": u, "u1": u * d})
    for _, g in df.groupby("c"):
        s = np.array([g.u0.sum(), g.u1.sum()])
        meat += np.outer(s, s)
    G = df.c.nunique()
    V = XtXi @ meat @ XtXi * (G / max(G - 1, 1))
    se = np.sqrt(V[1, 1])
    return dict(diff=b[1], t=b[1] / se if se > 0 else np.nan, n1=int(d.sum()), n0=int((1 - d).sum()),
                m1=y[d == 1].mean(), m0=y[d == 0].mean(), clusters=int(G))


def in_period(dates, period):
    return (dates >= period[0]) & (dates <= period[1])


def first_in_window(flag, window):
    """Keep True only if there was no kept True in the previous `window` rows (per column)."""
    a = flag.values
    out = np.zeros_like(a, dtype=bool)
    last = np.full(a.shape[1], -10 ** 9)
    for i in range(a.shape[0]):
        row = a[i] & (i - last > window)
        out[i] = row
        last[row] = i
    return pd.DataFrame(out, index=flag.index, columns=flag.columns)


def stack_events(mask):
    s = mask.stack()
    s = s[s]
    return pd.DataFrame({"date": s.index.get_level_values(0), "code": s.index.get_level_values(1)})


def pick(frame, ev):
    """Look up frame values at the (date, code) pairs in ev."""
    r = frame.index.get_indexer(ev.date)
    c = frame.columns.get_indexer(ev.code)
    return frame.values[r, c]


def verdict(design, holdout, expect_sign):
    """Apply the pre-registered pass rule to two cluster_diff results."""
    d, h = design["diff"], holdout["diff"]
    c1 = np.isfinite(d) and np.sign(d) == expect_sign and abs(design["t"]) >= 2
    c2 = np.isfinite(h) and np.sign(h) == expect_sign and abs(h) >= 0.5 * abs(d)
    c3 = np.isfinite(d) and abs(d) > COST_ROUNDTRIP
    return ("通過" if (c1 and c2 and c3) else "不通過"), dict(c1=bool(c1), c2=bool(c2), c3=bool(c3))
