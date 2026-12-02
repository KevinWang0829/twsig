"""Buy-back model: per-day features after a 60-day-mean sale, the real-rebound label, the numpy
logistic regression and the walk-forward probabilities, on synthetic paths."""
import warnings

import numpy as np
import pandas as pd
import pytest
from helpers import bars, bdays, make_db

from twsig import config
from twsig.backtest import spec
from twsig.panel import load_panel
from twsig.timing import rebuy, rebuy_model

N = 400
DATES = bdays("2015-06-01", N)
SIG, S = 119, 130                    # signal day and sale open of the event (tests/test_timing_rebuy.py)
SAMPLES = {"design": config.DESIGN}
FLAT = np.full(N, 100.0)


def head():
    """Days 0..129: flat 100 (signal on 119, bought 120), up to 108 on 128, 100 on 129 (below the mean)."""
    return [100.0] * 121 + [100.0 + k for k in range(1, 9)] + [100.0]


def low_then(rest):
    """Sale open 95 on day 130, down to 86 on 139, 88 on 140, then `rest` from day 141."""
    return head() + [95.0 - k for k in range(10)] + [88.0] + list(rest)


def fails_closes():
    # 100 on 141 (limit up, above the 20-day mean), 80 on 142 (below: fail 1), 100 on 143 (limit up),
    # 80 on 144 (fail 2), then down 0.01 a day (below the 20-day mean)
    return low_then([100.0, 80.0, 100.0] + [80.0 - 0.01 * k for k in range(N - 144)])


def rebound_closes():
    # 88 on 140, then +1.5 a day: 109 on 154 is the first close at the 60-day high (108 on 128)
    return low_then([88.0 + 1.5 * k for k in range(1, N - 140)])


def wavy_index(n=N):
    i = np.arange(n)
    return 100.0 + 10.0 * np.sin(i / 15.0) + 0.05 * i


REV = [("1101", y, m, 100.0 + 7 * ((y * 12 + m) % 5)) for y in (2014, 2015, 2016, 2017) for m in range(1, 13)]


def db(tmp_path, closes, index=None):
    n = len(closes)
    dates = bdays("2015-06-01", n)
    index = FLAT[:n] if index is None else index
    idx = [(d, config.TR_INDEX, float(v)) for d, v in zip(dates, index)]
    tmp_path.mkdir(parents=True, exist_ok=True)
    return make_db(tmp_path, px=bars("1101", dates, closes), idx=idx, rev=REV)


def event_of(P):
    evs = [ev for ev in rebuy.events(P, SAMPLES) if ev.t == SIG]
    assert len(evs) == 1 and evs[0].s == S
    return evs


def idx_of(P):
    return P.idx[config.TR_INDEX].values


def build(P, evs, label_days=60, index=None):
    return rebuy_model.rows(P, idx_of(P) if index is None else index, evs, rebuy.rule_a(P), label_days)


# --- features -----------------------------------------------------------------------------------

def test_columns_and_rows(tmp_path):
    P = load_panel(db(tmp_path, fails_closes()))
    evs = event_of(P)
    df = build(P, evs)
    assert list(df.columns) == ["ev", "k", "day", "date", "year", "train", "y", "label_end",
                                *rebuy_model.FEATURES]
    assert list(df.k) == list(range(S + 1, S + spec.REBUY_WINDOW + 1))
    assert (df.ev == 0).all() and (df.day == df.k - S).all() and (df.days == df.day).all()
    assert list(df.date) == [DATES[k] for k in df.k]
    assert (df.year == DATES[S][:4]).all()


def test_features_use_nothing_after_k(tmp_path):
    path = db(tmp_path, fails_closes()[:150] + rebound_closes()[150:], wavy_index())
    full_P = load_panel(path)
    evs = event_of(full_P)
    full = build(full_P, evs)
    feats = list(rebuy_model.FEATURES)
    assert full[feats].notna().all().all()                     # every feature is defined on these days
    for d in DATES[S + 1:S + spec.REBUY_WINDOW + 1]:
        P = load_panel(path, asof=d)
        cut = build(P, evs)
        assert cut.date.iloc[-1] == d
        want = full[full.date <= d].reset_index(drop=True)
        pd.testing.assert_frame_equal(cut[["ev", "k", "day", "date", "year", *feats]],
                                      want[["ev", "k", "day", "date", "year", *feats]])


def test_feature_values_on_synthetic_path(tmp_path):
    P = load_panel(db(tmp_path, fails_closes()))
    df = build(P, event_of(P)).set_index("k")
    r = df.loc[140]
    assert r.days == 10
    assert r.vs_sale == pytest.approx(88 / 95 - 1, rel=1e-9)
    assert r.depth == pytest.approx(86 / 108 - 1, rel=1e-9)
    assert r.bounce == pytest.approx(88 / 86 - 1, rel=1e-9)
    assert df.loc[135].depth == pytest.approx(90 / 108 - 1, rel=1e-9)
    assert df.loc[135].bounce == pytest.approx(0.0, abs=1e-12)
    assert list(df.loc[[140, 141, 142, 143, 144, 150, 250], "fails"]) == [0, 0, 1, 1, 2, 2, 2]
    assert list(df.loc[[140, 141, 146, 147, 148, 200], "lu5"]) == [0, 1, 1, 1, 0, 0]
    assert df.loc[145].r5 == pytest.approx(79.99 / 88 - 1, rel=1e-9)
    assert df.loc[150].r20 == pytest.approx(79.94 / 95 - 1, rel=1e-9)
    assert df.loc[150].rel20 == pytest.approx(79.94 / 95 - 1, rel=1e-9)     # flat index
    assert (df.mkt_up == 1).all()


def test_short_history_gives_nan(tmp_path):
    P = load_panel(db(tmp_path, fails_closes()))
    # sale on day 15; the stock enters the universe on day 14 (20-day traded value needs 15 days)
    evs = [rebuy.Event(code="1101", ci=0, t=0, e=1, s=15, date=DATES[15], sample="design", year="2015")]
    df = build(P, evs).set_index("k")
    assert df.index[0] == 16
    assert np.isnan(df.loc[19, "r20"]) and df.loc[20, "r20"] == pytest.approx(0.0)
    assert np.isnan(df.loc[19, "rel20"]) and np.isfinite(df.loc[20, "rel20"])
    assert np.isnan(df.loc[58, "vol"]) and df.loc[59, "vol"] == pytest.approx(1.0)
    assert np.isnan(df.loc[58, "ma_gap"]) and np.isfinite(df.loc[59, "ma_gap"])
    assert np.isnan(df.loc[78, "ma_slope"]) and np.isfinite(df.loc[79, "ma_slope"])
    assert df.loc[16, "r5"] == pytest.approx(0.0) and df.loc[16, "lu5"] == 0


def test_rows_skip_days_outside_universe(tmp_path):
    closes = fails_closes()
    dates = bdays("2015-06-01", N)
    px = bars("1101", dates, closes)
    px = [r[:7] + (1e6,) + r[8:] if 150 <= i <= 170 else r for i, r in enumerate(px)]
    idx = [(d, config.TR_INDEX, 100.0) for d in dates]
    P = load_panel(make_db(tmp_path, px=px, idx=idx))
    df = build(P, event_of(P))
    univ = P.univ.values[:, 0]
    assert set(df.k) == {k for k in range(S + 1, S + spec.REBUY_WINDOW + 1) if univ[k]}
    assert not univ[170] and 170 not in set(df.k)


# --- labels -------------------------------------------------------------------------------------

def test_label_definition(tmp_path):
    P = load_panel(db(tmp_path, fails_closes()))
    evs = event_of(P)
    df = build(P, evs, label_days=5).set_index("k")
    # 136 (89): bought at the open of 137 (88), 100 on 141 -> beats the flat index
    assert df.loc[136, "y"] == 1.0 and df.loc[136, "label_end"] == DATES[141]
    # 140 (88): bought at the open of 141 (100), 80 on 145 -> 0
    assert df.loc[140, "y"] == 0.0 and df.loc[140, "label_end"] == DATES[145]
    # the index rises 20% from 136 to 141: the stock's 13.6% no longer beats it
    index = np.where(np.arange(N) <= 136, 100.0, 120.0)
    up = build(P, evs, label_days=5, index=index).set_index("k")
    assert up.loc[136, "y"] == 0.0
    # past the data: nan and no end date
    late = build(P, evs, label_days=300)
    assert late.y.isna().all() and late.label_end.isna().all()
    edge = build(P, evs, label_days=N - 1 - 200).set_index("k")      # k + L = N - 1 exactly at k = 200
    assert np.isfinite(edge.loc[200, "y"]) and edge.loc[200, "label_end"] == DATES[N - 1]
    assert np.isnan(edge.loc[201, "y"]) and edge.loc[201, "label_end"] is None


def test_train_rows_stop_at_rule_a(tmp_path):
    P = load_panel(db(tmp_path, rebound_closes()))
    a = rebuy.rule_a(P)
    first = S + 1 + int(np.flatnonzero(a[S + 1:S + spec.REBUY_WINDOW + 1, 0])[0])
    assert first == 154
    df = build(P, event_of(P))
    assert df[df.k <= first].train.all()
    assert not df[df.k > first].train.any()
    assert df.train.dtype == bool
    # no rule-甲 close in the window: every row trains
    P2 = load_panel(db(tmp_path / "b", fails_closes()))
    assert build(P2, event_of(P2)).train.all()


# --- the logistic model -------------------------------------------------------------------------

def _separable(seed=0, n=600):
    rng = np.random.default_rng(seed)
    X = rng.normal(size=(n, 3)) * np.array([1.0, 5.0, 0.1]) + np.array([0.0, 3.0, -1.0])
    y = ((X[:, 0] + 0.3 * rng.normal(size=n)) > 0).astype(float)
    return X, y


def test_fit_recovers_separable_direction():
    X, y = _separable()
    m = rebuy_model.fit(X, y, 1.0)
    assert set(m) >= {"w", "b", "mu", "sd"}
    assert m["w"][0] > 0 and abs(m["w"][0]) > 5 * max(abs(m["w"][1]), abs(m["w"][2]))
    p = rebuy_model.predict(m, X)
    assert p.shape == (len(X),) and np.all((p >= 0) & (p <= 1))
    assert p[y == 1].mean() > p[y == 0].mean() + 0.5
    again = rebuy_model.fit(X.copy(), y.copy(), 1.0)
    assert np.array_equal(again["w"], m["w"]) and again["b"] == m["b"]
    assert np.array_equal(rebuy_model.predict(again, X), p)
    # the penalty shrinks the weights
    assert np.abs(rebuy_model.fit(X, y, 0.01)["w"]).sum() < np.abs(m["w"]).sum()


def test_fit_handles_constant_and_nan_columns():
    X, y = _separable(1)
    X = np.column_stack([X, np.full(len(X), 7.0), np.full(len(X), np.nan)])
    X[::7, 0] = np.nan                                      # some missing values in a real column
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        m = rebuy_model.fit(X, y, 1.0)
        p = rebuy_model.predict(m, X)
        q = rebuy_model.predict(m, np.full((3, X.shape[1]), np.nan))
    assert np.all(np.isfinite(m["w"])) and np.isfinite(m["b"])
    assert m["w"][3] == 0 and m["w"][4] == 0
    assert np.all(np.isfinite(p)) and np.all(np.isfinite(q))
    assert q[0] == pytest.approx(1 / (1 + np.exp(-m["b"])))        # all-missing row: the training mean


# --- walk-forward -------------------------------------------------------------------------------

def _frame(seed=0):
    rng = np.random.default_rng(seed)
    out = []
    for ev, year in enumerate(np.repeat(np.arange(2007, 2014), 6)):
        for day in range(1, 21):
            x = rng.normal(size=2)
            end = f"{year + (day > 10)}-0{1 + day % 9}-15"
            out.append(dict(ev=ev, k=day, day=day, date=f"{year}-03-01", year=str(year),
                            train=day <= 15, y=float(x[0] + 0.5 * rng.normal() > 0), label_end=end,
                            f0=x[0], f1=x[1]))
    return pd.DataFrame(out)


def test_walk_forward_uses_only_earlier_labels():
    df = _frame()
    p = rebuy_model.walk_forward(df, ["f0", "f1"], 2010, 1.0)
    assert isinstance(p, pd.Series) and p.index.equals(df.index)
    assert p[df.year.astype(int) < 2010].isna().all() and p[df.year.astype(int) >= 2010].notna().all()
    for Y in range(2010, 2014):
        later = df.label_end >= f"{Y}-01-01"
        changed = df.copy()
        changed.loc[later, "y"] = 1.0 - changed.loc[later, "y"]
        changed.loc[later & (changed.year != str(Y)), ["f0", "f1"]] = 99.0
        q = rebuy_model.walk_forward(changed, ["f0", "f1"], 2010, 1.0)
        this = df.year == str(Y)
        pd.testing.assert_series_equal(q[this], p[this])
        # an earlier label does change them
        earlier = df.index[(df.label_end < f"{Y}-01-01") & df.train][:40]
        flip = df.copy()
        flip.loc[earlier, "y"] = 1.0 - flip.loc[earlier, "y"]
        assert not np.allclose(rebuy_model.walk_forward(flip, ["f0", "f1"], 2010, 1.0)[this], p[this])


def test_walk_forward_ignores_non_train_and_unknown_labels():
    df = _frame(1)
    p = rebuy_model.walk_forward(df, ["f0", "f1"], 2010, 1.0)
    changed = df.copy()
    changed.loc[~changed.train, "y"] = 1.0 - changed.loc[~changed.train, "y"]
    unknown = changed.index[::5]
    changed.loc[unknown, "y"] = np.nan
    changed.loc[unknown, "label_end"] = None
    q = rebuy_model.walk_forward(changed, ["f0", "f1"], 2010, 1.0)
    base = df.copy()
    base.loc[unknown, "y"] = np.nan
    base.loc[unknown, "label_end"] = None
    pd.testing.assert_series_equal(q, rebuy_model.walk_forward(base, ["f0", "f1"], 2010, 1.0))


# --- triggers -----------------------------------------------------------------------------------

def test_triggers():
    df = pd.DataFrame(dict(ev=[0, 0, 0, 2], k=[3, 4, 5, 7]))
    p = pd.Series([0.4, 0.6, np.nan, 0.55])
    evs = [None, None, None]
    t = rebuy_model.triggers(df, p, 0.55, evs, 10)
    assert set(t) == {0, 1, 2}
    assert all(v.dtype == bool and v.shape == (10,) for v in t.values())
    assert list(np.flatnonzero(t[0])) == [4] and not t[1].any() and list(np.flatnonzero(t[2])) == [7]
