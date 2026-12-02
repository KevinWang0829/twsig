"""Buy-back model (docs/2026-12-02-買回時機-design.md, section 四): per-day features after a 60-day-mean
sale, the real-rebound label, a numpy logistic regression and walk-forward probabilities.

A row is one close k in s+1..s+REBUY_WINDOW of an event where the stock is in the universe. Features
only read data up to close k; a feature whose window reaches before the start of the data is nan.
The label compares the stock from the open of k+1 to the close of k+L with the index from close k.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from twsig.backtest import spec
from twsig.panel import Panel
from twsig.signals import exitline, revenue, trend

FEATURES = ("days", "vs_sale", "depth", "bounce", "ma_gap", "ma_slope", "r5", "r20", "fails", "vol",
            "rel20", "mkt_up", "rev", "lu5")
COLUMNS = ["ev", "k", "day", "date", "year", "train", "y", "label_end", *FEATURES]
MAX_ITER = 100
TOL = 1e-8


def _arrays(P: Panel, index) -> dict:
    adj = P.adj
    val = P.val
    n = len(P.dates)
    early = np.arange(n) < 59                                   # val[k-59..k] reaches before the data
    val5 = val.rolling(5, min_periods=1).mean().values
    val60 = val.rolling(60, min_periods=1).mean().values
    val60[early] = np.nan
    val5[np.arange(n) < 4] = np.nan
    idx = np.asarray(index, dtype=float)
    if idx.shape != (n,):
        raise ValueError(f"index has shape {idx.shape}, the panel {n} dates")
    return dict(adj=adj.values, aopen=P.adj_open.values, ma=exitline.ma60(adj).values,
                ma20=adj.rolling(20, min_periods=20).mean().values, val5=val5, val60=val60,
                lu5=P.lu.fillna(False).astype(float).rolling(5, min_periods=5).max().values,
                rev=revenue.ratio_asof(P).values, univ=P.univ.fillna(False).values.astype(bool),
                idx=idx, mkt_up=np.where(trend.below(pd.Series(idx, index=P.dates)), 0.0, 1.0))


def _lag(x: np.ndarray, ks: np.ndarray, d: int) -> np.ndarray:
    """x[k - d] for each k, nan where k - d is before the data."""
    out = np.full(len(ks), np.nan)
    ok = ks - d >= 0
    out[ok] = x[ks[ok] - d]
    return out


def _event_rows(x: dict, dates: list, n: int, i: int, ev, a: np.ndarray, L: int) -> dict | None:
    ci, s, e = ev.ci, ev.s, ev.e
    last = min(s + spec.REBUY_WINDOW, n - 1)
    if last <= s:
        return None
    ks = np.arange(s + 1, last + 1)
    adj, aopen, ma, ma20 = x["adj"][:, ci], x["aopen"][:, ci], x["ma"][:, ci], x["ma20"][:, ci]
    idx = x["idx"]
    ak = adj[ks]
    low = np.minimum.accumulate(adj[s:last + 1])[1:]           # min(adj[s..k])
    j = ks
    cross = (adj[j - 1] >= ma20[j - 1]) & (adj[j] < ma20[j])  # nan comparisons are False
    r20 = ak / _lag(adj, ks, 20) - 1
    f = dict(days=(ks - s).astype(float),
             vs_sale=ak / aopen[s] - 1,
             depth=low / np.max(adj[e:s]) - 1,
             bounce=ak / low - 1,
             ma_gap=ak / ma[ks] - 1,
             ma_slope=ma[ks] / _lag(ma, ks, 20) - 1,
             r5=ak / _lag(adj, ks, 5) - 1,
             r20=r20,
             fails=np.cumsum(cross).astype(float),
             vol=x["val5"][ks, ci] / x["val60"][ks, ci],
             rel20=r20 - (idx[ks] / _lag(idx, ks, 20) - 1),
             mkt_up=x["mkt_up"][ks],
             rev=x["rev"][ks, ci],
             lu5=x["lu5"][ks, ci])
    # label: the stock from the open of k+1 to the close of k+L against the index from close k
    y = np.full(len(ks), np.nan)
    end = np.full(len(ks), None, dtype=object)
    have = ks + L < n
    kk = ks[have]
    stock = adj[kk + L] / aopen[kk + 1]
    market = idx[kk + L] / idx[kk]
    known = np.isfinite(stock) & np.isfinite(market)
    y[np.flatnonzero(have)[known]] = (stock[known] > market[known]).astype(float)
    end[np.flatnonzero(have)[known]] = [dates[k + L] for k in kk[known]]
    hit = np.flatnonzero(a[s + 1:last + 1, ci])
    train = ks <= (s + 1 + hit[0]) if len(hit) else np.ones(len(ks), bool)
    keep = x["univ"][ks, ci]
    out = dict(ev=np.full(len(ks), i), k=ks, day=ks - s, date=[dates[k] for k in ks],
               year=np.full(len(ks), ev.year, dtype=object), train=train, y=y, label_end=end)
    for name in FEATURES:
        v = f[name]
        out[name] = np.where(np.isfinite(v), v, np.nan)
    return {c: np.asarray(v, dtype=object if c in ("date", "year", "label_end") else None)[keep]
            for c, v in out.items()}


def rows(P: Panel, index: np.ndarray, evs: list, a: np.ndarray, label_days: int) -> pd.DataFrame:
    """One row per event position `ev` and close k in s+1..s+REBUY_WINDOW (k inside the data) where
    the stock is in the universe: columns COLUMNS. `index` is aligned to P.dates; `a` is rule 甲
    (dates x codes). `train` marks closes up to the first rule-甲 close of the window (all of them
    when there is none); `y` is nan and `label_end` None when the label is not known."""
    a = np.asarray(a, dtype=bool)
    if a.shape != P.adj.shape:
        raise ValueError(f"rule array has shape {a.shape}, the panel {P.adj.shape}")
    dates, n = list(P.dates), len(P.dates)
    with np.errstate(divide="ignore", invalid="ignore"):
        x = _arrays(P, index)
        parts = [r for i, ev in enumerate(evs)
                 if (r := _event_rows(x, dates, n, i, ev, a, label_days)) is not None]
    if not parts:
        return pd.DataFrame({c: pd.Series(dtype=float) for c in COLUMNS})
    df = pd.DataFrame({c: np.concatenate([p[c] for p in parts]) for c in COLUMNS})
    df["ev"] = df.ev.astype(int)
    df["k"] = df.k.astype(int)
    df["day"] = df.day.astype(int)
    df["train"] = df.train.astype(bool)
    df["y"] = df.y.astype(float)
    df["label_end"] = df.label_end.where(df.label_end.notna(), None)
    return df


# --- the logistic model -------------------------------------------------------------------------

def _scale(X: np.ndarray, mu: np.ndarray, sd: np.ndarray) -> np.ndarray:
    """Standardise; missing values and columns without spread become 0 (the training mean)."""
    X = np.asarray(X, dtype=float)
    ok = np.isfinite(mu) & np.isfinite(sd) & (sd > 0)
    safe_mu = np.where(ok, mu, 0.0)
    safe_sd = np.where(ok, sd, 1.0)
    fin = np.isfinite(X)
    Z = (np.where(fin, X, 0.0) - safe_mu) / safe_sd
    return np.where(fin & ok, Z, 0.0)


def _sigmoid(z: np.ndarray) -> np.ndarray:
    return 0.5 * (1.0 + np.tanh(0.5 * z))


def fit(X: np.ndarray, y: np.ndarray, C: float) -> dict:
    """Logistic regression on standardised X: minimise the summed log loss + ||w||^2 / (2C) (the
    intercept is not penalised) by Newton's method from zeros, until the largest step is below TOL
    or MAX_ITER steps. Returns w, b and the training mean and standard deviation (mu, sd)."""
    X = np.asarray(X, dtype=float)
    y = np.asarray(y, dtype=float)
    fin = np.isfinite(X)
    cnt = fin.sum(axis=0)
    Xf = np.where(fin, X, 0.0)
    mu = np.divide(Xf.sum(axis=0), cnt, out=np.full(X.shape[1], np.nan), where=cnt > 0)
    dev = np.where(fin, Xf - np.where(np.isfinite(mu), mu, 0.0), 0.0)
    sd = np.sqrt(np.divide((dev ** 2).sum(axis=0), cnt, out=np.full(X.shape[1], np.nan), where=cnt > 0))
    Z = np.column_stack([_scale(X, mu, sd), np.ones(len(X))])
    m = Z.shape[1]
    pen = np.full(m, 1.0 / C)
    pen[-1] = 0.0
    theta = np.zeros(m)
    for _ in range(MAX_ITER):
        p = _sigmoid(Z @ theta)
        grad = Z.T @ (p - y) + pen * theta
        H = (Z * (p * (1 - p))[:, None]).T @ Z + np.diag(pen)
        try:
            step = np.linalg.solve(H, grad)
        except np.linalg.LinAlgError:
            step = np.linalg.lstsq(H, grad, rcond=None)[0]
        theta = theta - step
        if np.max(np.abs(step)) < TOL:
            break
    return dict(w=theta[:-1].copy(), b=float(theta[-1]), mu=mu, sd=sd)


def predict(model: dict, X: np.ndarray) -> np.ndarray:
    """Probability of a real rebound for each row of X."""
    return _sigmoid(_scale(X, model["mu"], model["sd"]) @ model["w"] + model["b"])


def walk_forward(df: pd.DataFrame, features: list[str], first_year: int, C: float) -> pd.Series:
    """For each year Y from first_year to the last event year: fit on the training rows whose label
    was known before Y-01-01 and predict every row of the events sold in Y. nan elsewhere (and for a
    year without any training rows)."""
    out = pd.Series(np.nan, index=df.index, dtype=float)
    if df.empty:
        return out
    X = df[list(features)].to_numpy(dtype=float)
    y = df.y.to_numpy(dtype=float)
    end = df.label_end.where(df.label_end.notna(), "9999-12-31").astype(str).to_numpy()
    year = df.year.astype(str).to_numpy()
    usable = df.train.to_numpy(dtype=bool) & np.isfinite(y)
    for Y in range(first_year, int(year.astype(int).max()) + 1):
        test = year == str(Y)
        tr = usable & (end < f"{Y}-01-01")
        if not test.any() or not tr.any():
            continue
        model = fit(X[tr], y[tr], C)
        out.iloc[np.flatnonzero(test)] = predict(model, X[test])
    return out


def triggers(df: pd.DataFrame, p: pd.Series, thr: float, evs, n: int) -> dict[int, np.ndarray]:
    """For each event position, one flag per date (length n): True on closes k where p >= thr."""
    out = {i: np.zeros(n, bool) for i in range(len(evs))}
    pv = pd.Series(p, dtype=float).reindex(df.index).to_numpy()
    hit = np.isfinite(pv) & (np.nan_to_num(pv, nan=-np.inf) >= thr)
    for ev, k in zip(df.ev.to_numpy()[hit], df.k.to_numpy()[hit]):
        out[int(ev)][int(k)] = True
    return out
