import numpy as np
import pandas as pd
import pytest
from bt_helpers import make_market
from helpers import assert_no_lookahead_all, bars, bdays, cached_panel, make_db

from twsig import config, panel
from twsig.backtest import market, spec
from twsig.signals import revenue, trend
from twsig.studies import swing

N = 330
DATES = bdays("2006-01-02", N)
STEP = 250                                   # day the stock steps up to a new high


def rev_for(code, date, last_value):
    """Revenue rows so that the month public on `date` has ratio last_value / 100."""
    k = revenue.published_k(date)
    return [(code, (k - i) // 12, (k - i) % 12 + 1, last_value if i == 0 else 100.0) for i in range(14)]


def build_db(tmp_path, last_rev=100.0, core=True, core_closes=None, name=None):
    a = [50.0 - 0.01 * i for i in range(STEP)] + [60.0] * (N - STEP)      # falling, then a step to a new high
    px = bars("1101", DATES, a) + bars("2002", DATES, [x / 10 for x in a])     # 2002 closes below 10: out of the universe
    if core:
        px += bars("0050", DATES, [100.0 + 0.01 * i for i in range(N)] if core_closes is None else core_closes)
    idx = [(d, config.TR_INDEX, 100.0 - (0.5 if i > 300 else 0)) for i, d in enumerate(bdays("2005-01-03", 600))]
    return make_db(tmp_path, px=px, idx=idx, rev=rev_for("1101", DATES[STEP], last_rev), name=name)


def make(db_path):
    P = panel.load_panel(db_path)
    return P, market.build(P, panel.load_index(db_path))


def test_build_candidates_need_new_high_and_revenue(tmp_path):
    P, m = make(build_db(tmp_path, 100.0, name="a.db"))
    j = m.codes.index("1101")
    assert m.cand[STEP, j] and m.cand[:, j].sum() == 1
    low = tmp_path / "low"
    low.mkdir()
    _, m2 = make(build_db(low, 90.0))
    assert not m2.cand[:, m2.codes.index("1101")].any()          # ratio 0.9: not a candidate


def test_build_arrays_follow_the_panel(tmp_path):
    P, m = make(build_db(tmp_path))
    n, k = len(DATES), len(m.codes)
    assert m.dates == list(P.dates) and m.codes == list(P.codes)
    for f in ("aopen", "adj", "locked_up", "locked_dn", "traded", "cand", "rebuy_ok", "ma60"):
        assert getattr(m, f).shape == (n, k), f
    for f in ("core_open", "core_close", "trend_out", "tr"):
        assert getattr(m, f).shape == (n,), f
    assert m.cand.dtype == m.rebuy_ok.dtype == m.trend_out.dtype == m.traded.dtype == bool
    assert m.adj.dtype == m.aopen.dtype == m.ma60.dtype == m.core_close.dtype == float
    assert m.dates[m.start] == spec.START
    assert np.array_equal(m.core_open, P.adj_open["0050"].values)
    assert np.array_equal(m.core_close, P.adj["0050"].values)
    assert np.array_equal(m.cand, (swing.signals(P) & (revenue.ratio_asof(P) >= 1.0)).values)
    ma = P.adj.rolling(spec.MA_DAYS, min_periods=spec.MA_DAYS).mean()
    assert np.allclose(m.ma60, ma.values, equal_nan=True)
    full = panel.load_index(tmp_path / "twse.db")[config.TR_INDEX]
    assert np.array_equal(m.tr, full.reindex(P.dates).values)


def test_build_rebuy_ok_is_universe_above_ma_and_60_day_high(tmp_path):
    P, m = make(build_db(tmp_path))
    j = m.codes.index("1101")
    ok = m.rebuy_ok[:, j]
    assert not ok[:59].any()                                    # no 60-day window yet
    assert ok[STEP:STEP + 59].all()                             # stepped up: above ma60, at its 60-day high (ties count)
    assert not ok[STEP + 59:].any()                             # once the window is all 60 the close equals ma60
    assert not ok[59:STEP].any()                                # falling: below its own mean


def test_build_rebuy_ok_needs_universe(tmp_path):
    P, m = make(build_db(tmp_path))
    j = m.codes.index("2002")
    assert (P.adj["2002"] > P.adj["2002"].rolling(spec.MA_DAYS).mean())[STEP]      # the other two terms hold
    assert (P.adj["2002"] >= P.adj["2002"].rolling(spec.REBUY_HIGH).max())[STEP]
    assert not P.univ["2002"].any() and not m.rebuy_ok[:, j].any()
    assert m.rebuy_ok[STEP, m.codes.index("1101")]


def test_build_trend_out_uses_full_index_and_aligns(tmp_path):
    db = build_db(tmp_path)
    P, m = make(db)
    full = trend.state(panel.load_index(db)[config.TR_INDEX])
    assert np.array_equal(m.trend_out, full.reindex(P.dates, method="ffill").fillna(False).values)


def test_build_trend_out_panel_date_before_index_is_false(tmp_path):
    P, m = make(build_db(tmp_path))
    idx = panel.load_index(tmp_path / "twse.db")
    late = idx.loc[idx.index >= "2006-06-01"]                    # index begins after the first panel dates
    m2 = market.build(P, late)
    before = [i for i, d in enumerate(m2.dates) if d < "2006-06-01"]
    assert not m2.trend_out[before].any()


def test_build_requires_core_etf(tmp_path):
    P = panel.load_panel(build_db(tmp_path, core=False))
    with pytest.raises(ValueError, match="0050"):
        market.build(P, pd.DataFrame())


def test_build_requires_core_open_on_start(tmp_path):
    px = bars("1101", DATES, [50.0] * N) + [r for r in bars("0050", DATES, [100.0] * N) if r[0] != spec.START]
    db2 = make_db(tmp_path, px=px, idx=[(d, config.TR_INDEX, 100.0) for d in bdays("2005-01-03", 600)], name="b.db")
    with pytest.raises(ValueError, match="no open"):
        market.build(panel.load_panel(db2), panel.load_index(db2))


LONG = 700
LDATES = bdays("2006-01-02", LONG)
LSTEP = 400                                   # candidate day, after spec.START (position 261)


def long_db(tmp_path, skip_index=(), name=None):
    """Falling 1101 that steps to a new high on LDATES[LSTEP] (candidate, then a rebuy run); an index
    that falls below its 200-day mean at the end of the month of LDATES[500]. Returns (path, last day of
    that month, first trading day of the next)."""
    a = [50.0 - 0.01 * i for i in range(LSTEP)] + [60.0] * (LONG - LSTEP)
    idates = bdays("2005-01-03", 900)
    month = LDATES[500][:7]
    last = [d for d in LDATES if d[:7] == month][-1]
    first = [d for d in LDATES if d > last][0]
    idx = [(d, config.TR_INDEX, 80.0 if d >= last else 100.0) for d in idates if d not in skip_index]
    px = bars("1101", LDATES, a) + bars("0050", LDATES, [100.0 + 0.01 * i for i in range(LONG)])
    db = make_db(tmp_path, px=px, idx=idx, rev=rev_for("1101", LDATES[LSTEP], 100.0), name=name)
    return db, last, first


def test_build_trend_out_missing_index_day_takes_latest_earlier_state(tmp_path):
    _, last, first = long_db(tmp_path)
    nxt = [d for d in LDATES if d > first][0]
    db, _, _ = long_db(tmp_path, skip_index=(first, nxt), name="gap.db")      # the flip day and the next are missing
    P, m = make(db)
    i = m.dates.index(first)
    assert not m.trend_out[i - 1] and not m.trend_out[i] and not m.trend_out[i + 1]   # still last index day's state
    assert m.trend_out[i + 2]                                                       # first index day of the month


def test_build_tr_carries_forward_over_index_gaps(tmp_path):
    gap = (LDATES[300], LDATES[301])
    db, _, _ = long_db(tmp_path, skip_index=gap, name="gap2.db")
    P, m = make(db)
    i = m.dates.index(gap[0])
    assert m.tr[i] == m.tr[i + 1] == m.tr[i - 1] and np.isfinite(m.tr).all()
    idx = panel.load_index(db)[config.TR_INDEX]
    assert np.array_equal(m.tr, idx.reindex(P.dates, method="ffill").values)
    late = idx[idx.index >= LDATES[10]]                                              # leading nan stays nan
    m2 = market.build(P, panel.load_index(db).loc[late.index])
    assert np.isnan(m2.tr[:10]).all() and np.isfinite(m2.tr[10:]).all()


def test_build_no_lookahead(tmp_path):
    db, last, first = long_db(tmp_path)
    full = market.build(panel.load_panel(db), panel.load_index(db))
    ci = full.dates.index(LDATES[LSTEP])
    cuts = {"cand": [ci - 1, ci], "rebuy_ok": [ci + 20, ci + 40],
            "trend_out": [full.dates.index(last), full.dates.index(first)]}
    assert full.start < ci - 1
    for flag, ks in cuts.items():
        for k in ks:
            cut = market.build(panel.load_panel(db, asof=full.dates[k]), panel.load_index(db, asof=full.dates[k]))
            for f in ("cand", "rebuy_ok", "trend_out", "ma60", "adj", "aopen", "tr", "core_open", "traded"):
                a, b = getattr(cut, f), getattr(full, f)[:k + 1]
                assert np.array_equal(a, b, equal_nan=b.dtype == float), (f, full.dates[k])
            if k == ks[-1]:                                  # the compared rows are not all False
                assert getattr(full, flag)[:k + 1].any(), flag
    assert not full.trend_out[full.dates.index(last)] and full.trend_out[full.dates.index(first)]
    assert not full.cand[ci - 1].any() and full.cand[ci].any()


# --- bt_helpers.make_market -------------------------------------------------------------------
def test_make_market_defaults():
    m = make_market(3, stocks={"A": [10.0, 11.0, 12.0]})
    assert m.dates == ["2007-01-02", "2007-01-03", "2007-01-04"] and m.codes == ["A"] and m.start == 0
    assert m.aopen.tolist() == [[10.0], [11.0], [12.0]] and m.adj.tolist() == m.aopen.tolist()
    assert m.core_open.tolist() == m.core_close.tolist() == [100.0] * 3
    assert m.tr.tolist() == [100.0] * 3 and not m.trend_out.any() and m.trend_out.dtype == bool
    for f in ("locked_up", "locked_dn", "cand", "rebuy_ok"):
        assert getattr(m, f).shape == (3, 1) and not getattr(m, f).any()
    assert m.traded.all() and np.isnan(m.ma60).all()


def test_make_market_untraded_day_and_cand_and_ma60():
    n = spec.MA_DAYS + 1
    closes = [10.0] * n
    closes[5] = None
    m = make_market(n, core=list(range(100, 100 + n)), stocks={"A": closes, "B": [20.0] * n},
                    cand={"B": [3, 7]})
    assert not m.traded[5, 0] and m.traded[5, 1]
    assert np.isnan(m.aopen[5, 0]) and m.adj[5, 0] == 10.0           # adj carried forward
    assert m.cand[:, 1].nonzero()[0].tolist() == [3, 7] and not m.cand[:, 0].any()
    assert np.isnan(m.ma60[spec.MA_DAYS - 2, 1]) and m.ma60[spec.MA_DAYS - 1, 1] == 20.0
    assert m.core_open[4] == 104.0


def test_make_market_overrides_and_dates():
    m = make_market(2, stocks={"A": [1.0, 2.0]}, start="2007-01-05", start_day=1, rebuy_ok=[[True], [False]])
    assert m.dates == ["2007-01-05", "2007-01-08"] and m.start == 1
    assert m.rebuy_ok.tolist() == [[True], [False]]


def test_make_market_ma60_follows_overridden_adj():
    n = spec.MA_DAYS
    m = make_market(n, stocks={"A": [10.0] * n}, adj=np.full((n, 1), 20.0))
    assert m.ma60[-1, 0] == 20.0
    assert make_market(n, stocks={"A": [10.0] * n}, adj=np.full((n, 1), 20.0), ma60=np.ones((n, 1))).ma60[-1, 0] == 1.0


def test_make_market_bool_fields_accept_zero_one():
    m = make_market(2, stocks={"A": [1.0, 2.0]}, locked_up=[[1], [0]], trend_out=[0, 1])
    assert m.locked_up.dtype == bool and m.locked_up.tolist() == [[True], [False]] and m.trend_out.tolist() == [False, True]


@pytest.mark.parametrize("kw", [
    dict(stocks={"A": [1.0, 2.0]}, cand={"A": [1.5]}),
    dict(stocks={"A": [1.0, 2.0]}, cand={"A": [-1]}),
    dict(stocks={"A": [1.0, 2.0]}, rebuy_ok=[[np.nan], [0]]),
    dict(stocks={"A": [1.0, 2.0]}, rebuy_ok=[[2], [0]]),
    dict(stocks={"A": [1.0, 2.0]}, locked_dn=[[0.5], [0]]),
    dict(trend_out=[np.nan, 1]),
    dict(trend_out=[2, 0]),
])
def test_make_market_rejects_bad_values(kw):
    with pytest.raises(ValueError):
        make_market(2, **kw)


@pytest.mark.parametrize("kw", [
    dict(stocks={"A": [1.0]}),                                  # wrong length of closes
    dict(core=[1.0]),                                           # wrong length of core
    dict(stocks={"A": [1.0, 2.0]}, cand={"A": [2]}),            # day out of range
    dict(stocks={"A": [1.0, 2.0]}, cand={"B": [0]}),            # unknown code
    dict(stocks={"A": [1.0, 2.0]}, locked_up=np.zeros((2, 2), bool)),
    dict(trend_out=[True]),
    dict(tr=[1.0, 2.0, 3.0]),
    dict(dates=["2007-01-02"]),
    dict(start_day=5),
    dict(nonsense=1),
])
def test_make_market_rejects_bad_shapes(kw):
    with pytest.raises(ValueError):
        make_market(2, **kw)


# --- real data (seed) -------------------------------------------------------------------------
@pytest.mark.seed
@pytest.mark.skipif(not config.TWSE_DB.exists(), reason="data/tw.db missing")
def test_build_on_listed_panel():
    P = cached_panel(config.TWSE_DB, asof=spec.ASOF)
    m = market.build(P, panel.load_index(config.TWSE_DB, asof=spec.ASOF))
    n, k = len(P.dates), len(P.codes)
    assert m.dates[m.start] == spec.START and m.dates[0] == "2006-01-02"
    assert m.adj.shape == m.aopen.shape == m.cand.shape == m.rebuy_ok.shape == m.ma60.shape == (n, k)
    assert m.core_open.shape == m.core_close.shape == m.trend_out.shape == m.tr.shape == (n,)
    assert m.cand[m.start:].sum() > 0 and m.rebuy_ok[m.start:].sum() > 0
    assert m.trend_out[m.start:].any() and not m.trend_out.all()


@pytest.mark.seed
@pytest.mark.skipif(not config.TWSE_DB.exists(), reason="data/tw.db missing")
def test_build_ma60_and_rebuy_ok_equal_the_registered_expressions():
    """`market.build` now calls signals.exitline; the arrays equal the expressions it used to inline."""
    P = cached_panel(config.TWSE_DB, asof=spec.ASOF)
    m = market.build(P, panel.load_index(config.TWSE_DB, asof=spec.ASOF))
    ma60 = P.adj.rolling(spec.MA_DAYS, min_periods=spec.MA_DAYS).mean()
    hi60 = P.adj.rolling(spec.REBUY_HIGH, min_periods=spec.REBUY_HIGH).max()
    ok = (P.univ & (P.adj > ma60) & (P.adj >= hi60)).fillna(False).values.astype(bool)
    np.testing.assert_array_equal(m.ma60, ma60.values.astype(float))
    np.testing.assert_array_equal(m.rebuy_ok, ok)
