"""Synthetic `Market` objects for the backtest engine's tests."""
import numpy as np
import pandas as pd

from twsig.backtest import spec
from twsig.backtest.market import Market

_BOOL_2D = ("locked_up", "locked_dn", "traded", "cand", "rebuy_ok")
_PER_DAY = ("core_open", "core_close", "tr")


def _array(v, shape, name, kind):
    """`v` as an array of `shape`; bool fields take bool or 0/1 values only."""
    try:
        a = np.asarray(v)
        if kind is bool:
            if a.dtype != bool:
                f = a.astype(float)
                if not np.isin(f, (0.0, 1.0)).all():
                    raise ValueError(f"{name} must hold booleans or 0/1")
                a = f.astype(bool)
        else:
            a = a.astype(float)
    except (TypeError, ValueError) as e:
        raise ValueError(f"{name}: {e}") from e
    if a.shape != shape:
        raise ValueError(f"{name} must have shape {shape}, got {a.shape}")
    return a


def _series(v, n, name):
    a = np.full(n, float(v)) if np.isscalar(v) else np.asarray(v, dtype=float)
    if a.shape != (n,):
        raise ValueError(f"{name} must be a scalar or have length {n}, got shape {a.shape}")
    return a


def make_market(n_days, core=100.0, stocks=None, cand=None, start="2007-01-02", start_day=0, **overrides) -> Market:
    """A synthetic Market of `n_days` consecutive weekdays beginning on the date `start`.

    core: 0050 adjusted open and close (scalar, or one value per day). stocks: {code: closes}, a
    close per day, None/nan for a day without a trade (traded False, aopen nan, adj carried forward).
    cand: {code: [integer day indices]}.
    Derived defaults: aopen = that day's close; adj = forward-filled closes; traded = close is finite;
    ma60 = rolling mean of the FINAL adj over spec.MA_DAYS (min_periods the same), so overriding adj
    also changes the default ma60 unless ma60 is overridden too.
    Constant defaults: locked_up/locked_dn/rebuy_ok/trend_out all False; tr flat 100.
    `start` is the DATE of day 0; the position written to Market.start is `start_day` (default 0).
    `overrides` replaces any other Market field by name. Arrays are checked against n_days and the
    number of codes; boolean fields accept bool or 0/1 values only. ValueError on any mismatch,
    unknown name, non-integer or out-of-range cand day.
    """
    n = int(n_days)
    if n < 1:
        raise ValueError("n_days must be positive")
    stocks = {} if stocks is None else stocks
    cand = {} if cand is None else cand
    codes = list(stocks)
    m = len(codes)
    close = np.full((n, m), np.nan)
    for j, c in enumerate(codes):
        v = np.array([np.nan if x is None else x for x in stocks[c]], dtype=float)
        if v.shape != (n,):
            raise ValueError(f"stock {c} has {v.size} closes, expected {n}")
        close[:, j] = v
    adj = pd.DataFrame(close).ffill().values.reshape(n, m)
    ma60 = pd.DataFrame(adj).rolling(spec.MA_DAYS, min_periods=spec.MA_DAYS).mean().values.reshape(n, m)
    cmat = np.zeros((n, m), dtype=bool)
    for c, days in cand.items():
        if c not in stocks:
            raise ValueError(f"cand names {c}, which is not in stocks")
        for d in days:
            if isinstance(d, (bool, np.bool_)) or not isinstance(d, (int, np.integer)):
                raise ValueError(f"cand day {d!r} of {c} is not an integer")
            if not 0 <= d < n:
                raise ValueError(f"cand day {d} of {c} is outside 0..{n - 1}")
            cmat[d, codes.index(c)] = True
    core_s = _series(core, n, "core")
    fields = dict(
        dates=list(pd.bdate_range(start, periods=n).strftime("%Y-%m-%d")), codes=codes,
        aopen=close.copy(), adj=adj, locked_up=np.zeros((n, m), bool), locked_dn=np.zeros((n, m), bool),
        traded=np.isfinite(close), cand=cmat, rebuy_ok=np.zeros((n, m), bool), ma60=ma60,
        core_open=core_s, core_close=core_s.copy(), trend_out=np.zeros(n, bool), tr=np.full(n, 100.0),
        start=start_day)
    unknown = set(overrides) - set(fields)
    if unknown:
        raise ValueError(f"unknown Market fields: {sorted(unknown)}")
    fields.update(overrides)
    codes = list(fields["codes"])
    m = len(codes)
    fields["adj"] = _array(fields["adj"], (n, m), "adj", float)
    if "ma60" not in overrides:
        fields["ma60"] = pd.DataFrame(fields["adj"]).rolling(
            spec.MA_DAYS, min_periods=spec.MA_DAYS).mean().values.reshape(n, m)
    for k in ("aopen", "ma60"):
        fields[k] = _array(fields[k], (n, m), k, float)
    for k in _BOOL_2D:
        fields[k] = _array(fields[k], (n, m), k, bool)
    for k in _PER_DAY:
        fields[k] = _series(fields[k], n, k)
    fields["trend_out"] = _array(fields["trend_out"], (n,), "trend_out", bool)
    fields["dates"] = list(fields["dates"])
    if len(fields["dates"]) != n:
        raise ValueError(f"dates must have length {n}, got {len(fields['dates'])}")
    if not 0 <= int(fields["start"]) < n:
        raise ValueError(f"start must be in 0..{n - 1}")
    fields["start"] = int(fields["start"])
    return Market(**fields)
