"""Throwaway: pre-registered news-signal tests (see 新聞假設.md).

Usage: python3 news_tests.py <tw.db> <news.db> match|test [out.json]
  match = only headline-to-stock matching statistics (touches no price outcome)
  test  = the full pre-registered tests
"""
import datetime, json, os, pickle, re, sqlite3, sys
import numpy as np
import pandas as pd
from lab import load, entry_price, fwd_excess, cluster_diff, first_in_window, stack_events, pick

TW, NEWS, MODE = sys.argv[1], sys.argv[2], sys.argv[3]
OUT = sys.argv[4] if len(sys.argv) > 4 else None
DESIGN = ("2014-07-01", "2018-12-31")
HOLDOUT = ("2019-01-01", "2026-11-20")
TZ = datetime.timezone(datetime.timedelta(hours=8))

EUPH = re.compile("漲停|亮燈|飆|噴|狂|天價|創高|新高|翻倍|奇蹟|黑馬|股王|股后|千金|連買|力挺|喊買|喊進|上看|軋空|嘎空|瘋|搶進|搶買|買爆|"
                  "吸金|攻上|站上|衝上|大漲|暴漲|強漲|漲翻|漲不停")
TP1, TP2 = re.compile("目標價"), re.compile("調升|調高|上修")
WARN = {
    "default": lambda t: "違約交割" in t,
    "exchange": lambda t: bool(re.search("處置|分盤|注意股|列注意|警示股", t)),
    "insider": lambda t: bool(re.search("申報轉讓|申讓", t)) or (bool(re.search("大股東|董監|董事長|內部人", t)) and bool(re.search("賣|轉讓|出脫|減持", t))),
    "raise": lambda t: bool(re.search("現金增資|現增|可轉債|CB|私募|GDR|ECB|存託憑證", t)),
}
PAREN = re.compile(r"[(（](\d{4})")


def norm(name):
    n = (name or "").replace("*", "").strip()
    for suf in ("-KY", "-DR", "-創"):
        if n.endswith(suf):
            n = n[: -len(suf)]
    return n.replace("*", "").strip()


def build_matcher(names):
    """names: {code: name}. Longest-match scanner keyed by the first two characters.
    Codes sharing a name (a delisted company and its successor) all receive the headline;
    a holding company (…投控) is also matched by its name without the suffix."""
    by_name = {}
    for code, n in names.items():
        for alias in {n, n[:-2] if n.endswith("投控") else n}:
            if len(alias) >= 2:
                by_name.setdefault(alias, set()).add(code)
    idx = {}
    for n, cs in by_name.items():
        idx.setdefault(n[:2], []).append((n, cs))
    for k in idx:
        idx[k].sort(key=lambda x: -len(x[0]))
    codes = set(names)

    def match(title):
        found, i, L = set(), 0, len(title)
        while i < L - 1:
            c = idx.get(title[i:i + 2])
            hit = None
            if c:
                for n, cs in c:
                    if title.startswith(n, i):
                        hit = (n, cs)
                        break
            if hit:
                found |= hit[1]
                i += len(hit[0])
            else:
                i += 1
        for m in PAREN.findall(title):
            if m in codes:
                found.add(m)
        return found
    return match


def load_news(D):
    con = sqlite3.connect(TW)
    info = pd.read_sql("SELECT code,name FROM info", con)
    con.close()
    names = {r.code: norm(r["name"]) for _, r in info.iterrows() if r.code in set(D.codes) and re.match(r"^[1-9]\d{3}$", r.code)}
    match = build_matcher(names)
    con = sqlite3.connect(NEWS)
    news = pd.read_sql("SELECT id,ts,title,tags FROM news ORDER BY ts,id", con)
    con.close()
    dates = np.array(D.dates)
    day = [datetime.datetime.fromtimestamp(t, TZ).strftime("%Y-%m-%d") for t in news.ts]
    news["tpos"] = np.searchsorted(dates, day, side="left")
    rows, seen = [], set()
    tagged_from = int(datetime.datetime(2018, 1, 1, tzinfo=TZ).timestamp())
    prec_m, prec_t = {}, {}
    for nid, ts_, title, tags, tpos in zip(news.id, news.ts, news.title, news.tags, news.tpos):
        codes = match(title)
        if not codes:
            continue
        if ts_ >= tagged_from and tags:
            tg = set(tags.split(","))
            for c in codes:
                prec_m[c] = prec_m.get(c, 0) + 1
                prec_t[c] = prec_t.get(c, 0) + (c in tg)
        eu = bool(EUPH.search(title)) or (bool(TP1.search(title)) and bool(TP2.search(title)))
        w = [f(title) for f in WARN.values()]
        for c in codes:
            if (c, title) in seen:
                continue
            seen.add((c, title))
            rows.append((tpos, c, eu, *w))
    M = pd.DataFrame(rows, columns=["tpos", "code", "eu", *WARN.keys()])
    prec = pd.Series({c: prec_t[c] / prec_m[c] for c in prec_m})
    bad = set(prec.index[prec < 0.5])
    stats = dict(n_news=int(len(news)), first=str(day[0]) if len(day) else None, last=str(day[-1]) if len(day) else None,
                 n_stock_headlines=int(len(M)), n_names=len(names), n_excluded_names=len(bad),
                 excluded=sorted((names[c] for c in bad))[:400],
                 share_headlines_excluded=float(M.code.isin(bad).mean()) if len(M) else None)
    M = M[(M.tpos < len(dates)) & ~M.code.isin(bad)]
    return M, bad, names, stats


def to_wide(M, D, col=None):
    A = np.zeros((len(D.dates), len(D.codes)))
    ci = pd.Index(D.codes).get_indexer(M.code)
    w = np.ones(len(M)) if col is None else M[col].values.astype(float)
    np.add.at(A, (M.tpos.values, ci), w)
    return pd.DataFrame(A, index=D.dates, columns=D.codes)


def cluster_ols(y, X, cluster):
    y, X, cluster = np.asarray(y, float), np.asarray(X, float), np.asarray(cluster)
    ok = np.isfinite(y) & np.isfinite(X).all(axis=1)
    y, X, cluster = y[ok], X[ok], cluster[ok]
    X = np.column_stack([np.ones(len(y)), X])
    XtXi = np.linalg.inv(X.T @ X)
    b = XtXi @ X.T @ y
    u = y - X @ b
    meat = np.zeros((X.shape[1],) * 2)
    for c in np.unique(cluster):
        s = (X[cluster == c] * u[cluster == c][:, None]).sum(axis=0)
        meat += np.outer(s, s)
    G = len(np.unique(cluster))
    V = XtXi @ meat @ XtXi * (G / max(G - 1, 1))
    return dict(coef=b[1:].tolist(), t=(b[1:] / np.sqrt(np.diag(V)[1:])).tolist(), n=int(len(y)), clusters=int(G))


def clean(o):
    if isinstance(o, dict):
        return {k: clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [clean(v) for v in o]
    if isinstance(o, (np.floating, float)):
        return None if not np.isfinite(o) else round(float(o), 5)
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.bool_,)):
        return bool(o)
    return o


def pct_from(sorted_vals, x):
    x = np.asarray(x, float)
    out = np.searchsorted(sorted_vals, x, side="right") / max(len(sorted_vals), 1)
    return np.where(np.isfinite(x), out, np.nan)


D = load(TW)
M, BAD, NAMES, STATS = load_news(D)
RES = {"matching": STATS}
if MODE == "match":
    per_year = M.assign(y=np.array(D.dates)[M.tpos.values]).y.str[:4].value_counts().sort_index()
    RES["stock_headlines_by_year"] = per_year.to_dict()
    RES["tag_rates"] = {c: float(M[c].mean()) for c in ["eu", *WARN.keys()]}
    print(json.dumps(clean(RES), ensure_ascii=False, indent=1))
    sys.exit()

# ---------------------------------------------------------------- events (identical to hypothesis 2)
pos = {d: i for i, d in enumerate(D.dates)}
r60 = D.adj / D.adj.shift(60) - 1
hi60 = D.adj >= D.adj.rolling(60, min_periods=60).max() * (1 - 1e-9)
flag = first_in_window(((r60 >= 0.5) & hi60 & D.univ).fillna(False), 60)
ev = stack_events(flag)
p = np.array([pos[d] for d in ev.date])
last = {k: max(i for d, i in pos.items() if d <= per[1]) for k, per in (("design", DESIGN), ("holdout", HOLDOUT))}
ev["sample"] = np.where((ev.date >= DESIGN[0]) & (p + 61 <= last["design"]), "design",
                        np.where((ev.date >= HOLDOUT[0]) & (p + 61 <= last["holdout"]), "holdout", ""))
ev = ev[(ev["sample"] != "") & ~ev.code.isin(BAD)].reset_index(drop=True)

# crowding score exactly as in tests.py, with the 2007-2018 cutoffs
CUTS = pickle.load(open(os.path.join(os.path.dirname(TW), "design_cuts.pkl"), "rb"))
lu20 = D.lu.astype(float).rolling(20, min_periods=1).sum()
lots = D.vol / 1000.0
mchg = (D.mbal - D.mbal.shift(20)) / lots.rolling(20, min_periods=10).mean()
dts = D.dtv.rolling(20, min_periods=10).sum() / D.vol.rolling(20, min_periods=10).sum()
comp = {"lu20": lu20, "mchg": mchg, "dts": dts}
P = np.column_stack([pct_from(CUTS["h2_sorted"][c], pick(comp[c], ev)) for c in ("lu20", "mchg", "dts")])
ev["crowd"] = np.nanmean(P, axis=1)
fmin = D.adj[::-1].rolling(60, min_periods=1).min()[::-1].shift(-1) / D.adj - 1
ev["crash"] = (pick(fmin, ev) <= -0.30).astype(float)
ev["ex60"] = pick(fwd_excess(D, 60, entry_price(D))[0], ev)

# ---------------------------------------------------------------- news features
C = to_wide(M, D)
c20 = C.rolling(20, min_periods=1).sum()
base = C.rolling(100, min_periods=1).sum().shift(20)
heat = (c20 + 1) / (base.fillna(0) / 5 + 1)
eu20 = to_wide(M, D, "eu").rolling(20, min_periods=1).sum()
ev["n20"] = pick(c20, ev)
ev["heat"] = pick(heat, ev)
ev["euph"] = np.where(ev.n20 >= 5, pick(eu20, ev) / ev.n20.where(ev.n20 > 0), np.nan)
for k in WARN:
    ev["w_" + k] = (pick(to_wide(M, D, k).rolling(20, min_periods=1).sum(), ev) > 0).astype(float)
ev["warn"] = ev[["w_" + k for k in WARN]].max(axis=1)
des, hol = ev[ev["sample"] == "design"], ev[ev["sample"] == "holdout"]
RES["events"] = {s: dict(n=int(len(x)), crash_rate=float(x.crash.mean()), mean_ex60=float(x.ex60.mean()),
                         share_with_news=float((x.n20 > 0).mean()), median_n20=float(x.n20.median()),
                         share_n20_ge5=float((x.n20 >= 5).mean()), warn_rate=float(x.warn.mean()))
                 for s, x in (("design", des), ("holdout", hol))}


def cd(x, ycol):
    return cluster_diff(x[ycol], x.d, x.date.str[:7])


def judge(name, dcol_design, dcol_holdout, xcol):
    a, b = cd(des.assign(d=dcol_design), "crash"), cd(hol.assign(d=dcol_holdout), "crash")
    reg = cluster_ols(ev.crash, np.column_stack([ev.crowd, ev[xcol]]), ev.date.str[:7])
    c1 = bool(np.isfinite(a["diff"]) and a["diff"] > 0 and abs(a["t"]) >= 2)
    c2 = bool(np.isfinite(b["diff"]) and b["diff"] > 0 and b["diff"] >= 0.5 * a["diff"])
    c3 = bool(reg["coef"][1] > 0 and abs(reg["t"][1]) >= 2)
    RES[name] = dict(design=a, holdout=b, regression_crowd_then_feature=reg, c1=c1, c2=c2, c3=c3,
                     verdict="通過" if (c1 and c2 and c3) else "不通過",
                     ex60_design=cd(des.assign(d=dcol_design), "ex60"), ex60_holdout=cd(hol.assign(d=dcol_holdout), "ex60"))


def terc(col):
    lo, hi = des[col].quantile(1 / 3), des[col].quantile(2 / 3)
    f = lambda x: np.where(x[col] >= hi, 1.0, np.where(x[col] <= lo, 0.0, np.nan))
    srt = np.sort(des[col].dropna().values)
    ev[col + "_pct"] = pct_from(srt, ev[col])
    return np.where(des[col].isna(), np.nan, f(des)), np.where(hol[col].isna(), np.nan, f(hol)), (float(lo), float(hi))


d1, h1_, cut1 = terc("heat")
judge("N1_heat", d1, h1_, "heat_pct")
d2, h2_, cut2 = terc("euph")
judge("N2_euphoria", d2, h2_, "euph_pct")
judge("N3_warning", des.warn.values, hol.warn.values, "warn")
RES["cutoffs"] = dict(heat=cut1, euph=cut2)
RES["N3_by_class"] = {k: dict(design=cd(des.assign(d=des["w_" + k]), "crash"), holdout=cd(hol.assign(d=hol["w_" + k]), "crash")) for k in WARN}
RES["crowd_alone"] = cluster_ols(ev.crash, ev[["crowd"]].values, ev.date.str[:7])
y = ev[(ev.code == "2327") & (ev.date >= "2026-01-01")]
RES["yageo_2026_events_descriptive"] = y[["date", "crowd", "n20", "heat", "heat_pct", "euph", "warn", "crash"]].round(3).to_dict("records")
ev.to_pickle(os.path.join(os.path.dirname(TW), "news_events.pkl"))
out = json.dumps(clean(RES), ensure_ascii=False, indent=1)
if OUT:
    open(OUT, "w").write(out)
print(out)
