"""The four stock-level timing directions on small hand-built panels."""
import numpy as np
import pandas as pd
import pytest
from helpers import assert_no_lookahead, bars, bdays, make_db

from twsig.panel import load_panel
from twsig.pick import directions
from twsig.timing import core, rules, state, trades

N = 100
DATES = bdays("2015-10-01", N)                 # 2015-10-01 .. 2016-02-17
I = np.arange(N)
FLAT_DROP = [10.0] * 60 + [9.0] * 40           # below its 60-day mean from day 60 on
RISE_DIP = [10.0 + 0.1 * i for i in range(72)] + [15.5] * (N - 72)   # day 72: below the 20-day mean only
# 1101 revenue: 100 for 2014-12..2015-11, 150 for 2015-12 (ratio 1.5, public 2016-01-11),
# 50 for 2016-01 (ratio 1/3, public 2016-02-11); 1102 has none
REV = ([("1101", 2014, 12, 100.0)] + [("1101", 2015, m, 100.0) for m in range(1, 12)]
       + [("1101", 2015, 12, 150.0), ("1101", 2016, 1, 50.0)])


def _db(tmp_path):
    return make_db(tmp_path, px=bars("1101", DATES, FLAT_DROP) + bars("1102", DATES, RISE_DIP), rev=REV)


@pytest.fixture(scope="module")
def db(tmp_path_factory):
    return _db(tmp_path_factory.mktemp("rules"))


@pytest.fixture(scope="module")
def P(db):
    return load_panel(db)


def _macro(days=(), level=35.0, dates=DATES):
    """VIX 20 on every US date (the Taiwan dates), `level` on the positions in `days`."""
    v = np.full(len(dates), 20.0)
    v[list(days)] = level
    return pd.DataFrame({"VIXCLS": v}, index=pd.to_datetime(dates))


def _frame(a, P):
    return pd.DataFrame(a, index=P.dates, columns=P.codes)


def _rows(*days):
    return np.isin(I, days)


# --- rev_hold --------------------------------------------------------------------------------

def test_rev_hold_keeps_holding_while_revenue_is_strong(P):
    base = trades.base_rule(P).exit
    assert (base[:, 0] == (I >= 60)).all()
    d = pd.Series(P.dates)
    strong = ((d >= "2016-01-11") & (d <= "2016-02-10")).to_numpy()
    r = rules.rev_hold(P)
    assert r.exit.shape == P.adj.shape and r.floor == 0.25
    assert (r.exit[:, 0] == ((I >= 60) & ~strong)).all()
    assert (r.exit[:, 1] == base[:, 1]).all()                       # no revenue: never strong
    # ratio 0.3: the 1/3 month from 2016-02-11 also counts as strong
    low = rules.rev_hold(P, {"ratio": 0.3, "floor": 0.1})
    assert (low.exit[:, 0] == ((I >= 60) & (d < "2016-01-11").to_numpy())).all() and low.floor == 0.1


def test_rev_hold_has_no_lookahead(db):
    def fn(Q):
        return _frame(rules.rev_hold(Q).exit, Q)
    assert_no_lookahead(fn, db, ["2015-12-24", "2016-01-08", "2016-01-11", "2016-02-10", "2016-02-11"])


# --- panic -----------------------------------------------------------------------------------

def test_panic_hold_and_early(P):
    macro = _macro(days=(70, 71, 72))                 # seen on sessions 71, 72, 73
    base = trades.base_rule(P).exit
    hold = rules.panic(P, macro)
    assert hold.floor == 0.25
    assert (hold.exit[:, 0] == ((I >= 60) & ~_rows(71, 72, 73))).all()
    assert (hold.exit[:, 1] == base[:, 1]).all()
    early = rules.panic(P, macro, {"mode": "early"})
    assert early.floor is None
    assert (early.exit[:, 0] == base[:, 0]).all()
    # 1102 dips to 15.5 on day 72: below its 20-day mean (16.165, 16.175 on 73), above its 60-day mean
    assert not base[71:74, 1].any()
    assert (early.exit[:, 1] == (base[:, 1] | _rows(72, 73))).all()
    # a panic one session later misses day 72
    later = rules.panic(P, _macro(days=(72, 73)), {"mode": "early"})
    assert (later.exit[:, 1] == (base[:, 1] | _rows(73, 74))).all()
    # the fast mean is a parameter: a 2-session mean at day 73 is 15.5, not above the close
    fast2 = rules.panic(P, macro, {"mode": "early", "fast": 2})
    assert (fast2.exit[:, 1] == (base[:, 1] | _rows(72))).all()
    # a higher level: no panic, the base exit
    calm = rules.panic(P, macro, {"level": 40.0})
    assert (calm.exit == base).all()


def test_panic_has_no_lookahead(db, P):
    macro = _macro(days=(70, 71, 72, 80))

    def fn(Q):
        m = macro[macro.index <= pd.Timestamp(Q.dates[-1])]
        both = np.hstack([rules.panic(Q, m).exit, rules.panic(Q, m, {"mode": "early"}).exit])
        return pd.DataFrame(both, index=Q.dates, columns=list(Q.codes) + [c + "e" for c in Q.codes])
    assert_no_lookahead(fn, db, [DATES[70], DATES[71], DATES[72], DATES[74], DATES[81]])
    # a VIX change on or after the US date d never moves a flag on Taiwan sessions up to d
    for mode in ("hold", "early"):
        full = rules.panic(P, macro, {"mode": mode}).exit
        for d in (71, 80):
            moved = macro.copy()
            moved.iloc[d:, 0] = np.where(moved.iloc[d:, 0] > 30, 10.0, 50.0)
            got = rules.panic(P, moved, {"mode": mode}).exit
            assert (got[:d + 1] == full[:d + 1]).all()
            assert (got[d + 1:] != full[d + 1:]).any()


# --- gate ------------------------------------------------------------------------------------

def test_gate_uses_the_previous_us_day(P):
    g = rules.gate(P, _macro(days=(50,), level=40.0))
    assert g.skip.shape == P.adj.shape
    assert (g.exit == trades.base_rule(P).exit).all()
    assert (g.skip == _rows(51)[:, None]).all()            # the US close dated 50 is seen on session 51
    assert not rules.gate(P, _macro(days=(50,), level=29.0)).skip.any()


def test_gate_by_the_rate_state(P):
    us = pd.bdate_range("2015-01-01", DATES[-1])
    macro = pd.DataFrame({"DFF": np.where(us < pd.Timestamp("2015-11-02"), 1.0, 2.0), "VIXCLS": 20.0},
                         index=us)
    macro.loc[pd.Timestamp(DATES[10]), "VIXCLS"] = 45.0        # seen on session 11, before the hike
    sessions = pd.DatetimeIndex(pd.to_datetime(P.dates))
    hiking = (state.rate(sessions, macro) == "hiking").to_numpy()
    assert hiking.any() and not hiking.all() and not hiking[11]
    g = rules.gate(P, macro, {"vix": 0, "rate": "hiking"})
    assert (g.skip == hiking[:, None]).all()
    both = rules.gate(P, macro, {"vix": 30, "rate": "hiking"})
    assert (both.skip == (hiking | _rows(11))[:, None]).all()
    assert not rules.gate(P, macro, {"vix": 0, "rate": "cutting"}).skip.any()
    with pytest.raises(ValueError):
        rules.gate(P, macro, {"vix": 0, "rate": "none"})


# --- us_night --------------------------------------------------------------------------------

UN = 80
UDATES = bdays("2016-01-04", UN)
FIT = {"window": 30, "refit": 10, "min_obs": 20}       # first refit with 20 pairs: position 30


def _us_returns():
    rng = np.random.default_rng(3)
    r_sox = np.clip(rng.normal(0, 0.004, UN), -0.015, 0.015)
    r_10 = np.clip(rng.normal(0, 0.004, UN), -0.015, 0.015)
    r_sox[45], r_sox[55], r_10[60] = -0.05, 0.05, -0.05
    return r_sox, r_10


def _us():
    r_sox, r_10 = _us_returns()
    com = r_sox + np.random.default_rng(4).normal(0, 0.0005, UN)
    return pd.DataFrame({"NASDAQSOX": 100 * np.cumprod(1 + r_sox), "NASDAQNQUSB10T": 50 * np.cumprod(1 + r_10),
                         "NASDAQCOM": 9000 * np.cumprod(1 + com)}, index=pd.to_datetime(UDATES))


@pytest.fixture(scope="module")
def UP(tmp_path_factory):
    r_sox, _ = _us_returns()
    x = np.r_[np.nan, np.nan, r_sox[1:-1]]             # the aligned SOX return on session q is r_sox[q-1]
    rng = np.random.default_rng(5)
    c1, c2 = [50.0, 50.0], [50.0, 50.0]
    for q in range(2, UN):
        c1.append(c1[-1] * (1 + 1.5 * x[q] + rng.normal(0, 0.002)))   # follows SOX
        c2.append(c2[-1] * (1 - 1.0 * x[q] + rng.normal(0, 0.002)))   # against every series
    db = make_db(tmp_path_factory.mktemp("us"), px=bars("1101", UDATES, c1) + bars("1102", UDATES, c2))
    return load_panel(db)


def test_us_night_waits_after_a_big_counterpart_move(UP):
    r = rules.us_night(UP, _us(), FIT)
    assert r.wait_buy.shape == r.wait_sell.shape == UP.adj.shape
    assert (r.exit == trades.base_rule(UP).exit).all()
    q = np.arange(UN)
    assert (r.wait_buy[:, 0] == (q == 46)).all()       # SOX -5% on the US date 45, seen on session 46
    assert (r.wait_sell[:, 0] == (q == 56)).all()      # SOX +5% on the US date 55
    # a smaller threshold also catches the ordinary moves (all within 1.5%)
    small = rules.us_night(UP, _us(), {**FIT, "move": 0.01})
    assert small.wait_buy[:, 0].sum() > 1 and not small.wait_buy[:31, 0].any()   # no mapping before 31


def test_us_night_uses_the_us_close_before_the_open(UP):
    us = _us()
    base = rules.us_night(UP, us, FIT)
    d = 65
    moved = us.copy()
    moved.loc[pd.Timestamp(UDATES[d]):, "NASDAQSOX"] *= 0.95       # a 5% drop on the US session dated d
    got = rules.us_night(UP, moved, FIT)
    assert (got.wait_buy[:d + 1] == base.wait_buy[:d + 1]).all()   # not used for Taiwan's session d
    assert (got.wait_sell[:d + 1] == base.wait_sell[:d + 1]).all()
    assert got.wait_buy[d + 1, 0] and not base.wait_buy[d + 1, 0]  # only from session d + 1


def test_us_night_mapping_comes_from_a_refit_before_the_session(UP, monkeypatch):
    # A falls 5% before sessions 20 and 21; B never moves. Refit row 1 (position 10) maps to A,
    # row 2 (position 20) to B: session 20 must use row 1, whose fit ends before session 20's close.
    a = 100 * np.ones(UN)
    a[19:] *= 0.95
    a[20:] *= 0.95
    us = pd.DataFrame({"A": a, "B": 100.0}, index=pd.to_datetime(UDATES))
    rows = UN // 10
    s = np.full((rows, 2), -1)
    s[1], s[2:] = 0, 1

    def fake_fit(P, us_, params):
        assert params == {**FIT, "look": 1}
        return np.arange(0, UN, 10), s, np.ones((rows, 2)), ["A", "B"]
    monkeypatch.setattr(rules, "us_fit", fake_fit)
    r = rules.us_night(UP, us, {**FIT, "move": 0.02})
    q = np.arange(UN)
    assert (r.wait_buy[:, 0] == (q == 20)).all()


def test_us_night_without_a_mapping_never_waits(UP):
    r = rules.us_night(UP, _us(), FIT)
    # 1102 moves against SOX: no mapping on the sessions after the SOX moves (46, 56), so no wait
    _, s, _, _ = directions.us_fit(UP, _us(), {**FIT, "look": 1})
    assert s[(46 - 1) // 10, 1] == -1 and s[(56 - 1) // 10, 1] == -1
    assert not r.wait_buy[:, 1].any() and not r.wait_sell[:, 1].any()
    only_broad = rules.us_night(UP, _us()[["NASDAQCOM"]], FIT)             # no candidate series at all
    assert not only_broad.wait_buy.any() and not only_broad.wait_sell.any()
    assert (only_broad.exit == trades.base_rule(UP).exit).all()


# --- parameters ------------------------------------------------------------------------------

def test_unknown_parameter_is_refused(P, UP):
    macro = _macro()
    tr = pd.Series(100.0, index=DATES)
    calls = {
        "rev_hold": lambda p: rules.rev_hold(P, p),
        "panic": lambda p: rules.panic(P, macro, p),
        "gate": lambda p: rules.gate(P, macro, p),
        "us_night": lambda p: rules.us_night(UP, _us(), {**FIT, **p}),
        "core": lambda p: core.run(tr, macro, p, {"all": (DATES[0], DATES[-1])}),
    }
    for name, call in calls.items():
        with pytest.raises(ValueError, match="unknown"):
            call({"windw": 3})
    bad = [("rev_hold", {"ratio": True}), ("rev_hold", {"ratio": float("nan")}), ("rev_hold", {"floor": 1.0}),
           ("rev_hold", {"floor": 0}), ("rev_hold", {"ratio": "1"}), ("rev_hold", {"ratio": 0}),
           ("panic", {"mode": "sell"}), ("panic", {"fast": 2.5}), ("panic", {"fast": 0}),
           ("panic", {"level": -1}), ("panic", {"level": float("inf")}),
           ("gate", {"rate": "up"}), ("gate", {"vix": -5}), ("gate", {"vix": 0}),
           ("us_night", {"move": 0}), ("us_night", {"min_obs": 2}), ("us_night", {"refit": True}),
           ("core", {"freq": "weekly"}), ("core", {"back": 30.0}), ("core", {"back": 35.0}),
           ("core", {"vix": 0, "back": -1.0}), ("core", {"rate": None}), ("core", {"vix": 0}),
           ("core", {"back": -1.0}), ("core", {"vix": 0, "rate": "hiking", "back": -1.0})]
    for name, p in bad:
        with pytest.raises(ValueError):
            calls[name](p)
    # integers given as whole floats are accepted
    rules.panic(P, macro, {"fast": 20.0, "mode": "early"})
    # core: vix = 0 with a rate state is allowed, and `back` need not be below it
    core.run(tr, macro.assign(DFF=1.0), {"vix": 0, "rate": "hiking", "back": 20.0}, {"all": (DATES[0], DATES[-1])})


# --- rel_break -------------------------------------------------------------------------------

def _index(values, dates=DATES):
    return pd.Series(np.asarray(values, float), index=list(dates))


def test_rel_break_sells_only_when_the_stock_also_fell_against_the_market(P):
    base = trades.base_rule(P).exit
    flat = rules.rel_break(P, _index(np.ones(N)), {"days": 3})
    assert flat.exit.shape == P.adj.shape and flat.floor == 0.25
    # 1101: closes 10 then 9 from day 60; the relative price is below its 3-day mean on days 60 and 61 only
    assert (flat.exit[:, 0] == _rows(60, 61)).all()
    assert not flat.exit[:, 1].any() and (flat.exit <= base).all()
    assert rules.rel_break(P, _index(np.ones(N)), {"days": 3, "floor": 0.1}).floor == 0.1
    # the mean needs `days` values: with 80, the first session with one is day 79
    long = rules.rel_break(P, _index(np.ones(N)), {"days": 80})
    assert (long.exit[:, 0] == (I >= 79)).all()
    # days 1: the relative price is never below its own value
    assert not rules.rel_break(P, _index(np.ones(N)), {"days": 1}).exit.any()


def test_rel_break_holds_when_the_market_falls_too(P):
    market = np.where(I < 60, 2.0, 1.0)                    # the index halves on the day the stock falls 10%
    got = rules.rel_break(P, _index(market), {"days": 3})
    assert trades.base_rule(P).exit[:, 0].any() and not got.exit.any()


def test_rel_break_carries_the_index_forward_and_never_fires_on_nan(P):
    full = _index(np.where(I < 60, 1.0, 2.0))
    sparse = full[(I == 0) | (I == 60)]                    # nothing between, nothing after
    a = rules.rel_break(P, full, {"days": 3}).exit
    b = rules.rel_break(P, sparse, {"days": 3}).exit
    assert (a == b).all()
    assert not rules.rel_break(P, _index(np.full(N, np.nan)), {"days": 3}).exit.any()
    assert not rules.rel_break(P, pd.Series(dtype=float), {"days": 3}).exit.any()


def test_rel_break_rejects_bad_parameters(P):
    for bad in ({"days": 0}, {"days": 2.5}, {"days": True}, {"floor": 1.0}, {"nope": 1}):
        with pytest.raises(ValueError):
            rules.rel_break(P, _index(np.ones(N)), bad)


def test_rel_break_has_no_lookahead(db):
    ix = _index(100.0 + (I * 7 % 11))

    def fn(Q):
        cut = ix[ix.index <= Q.dates[-1]]
        return _frame(rules.rel_break(Q, cut, {"days": 5}).exit, Q)
    assert_no_lookahead(fn, db, [DATES[59], DATES[60], DATES[61], DATES[70], DATES[90]])


# --- confirm ---------------------------------------------------------------------------------

CN = 70
CDATES = bdays("2015-10-01", CN)
BOUNCE = [10.0] * 60 + [9.0, 9.0, 20.0, 9.0, 9.0, 9.0, 9.0, 9.0, 9.0, 9.0]   # below on 60, 61, 63..69


@pytest.fixture(scope="module")
def CP(tmp_path_factory):
    return load_panel(make_db(tmp_path_factory.mktemp("confirm"), px=bars("1101", CDATES, BOUNCE)))


def test_confirm_resets_when_the_close_gets_back_above(CP):
    below = np.isin(np.arange(CN), [60, 61] + list(range(63, 70)))
    assert (trades.base_rule(CP).exit[:, 0] == below).all()         # the premise: day 62 is back above
    three = rules.confirm(CP, {"days": 3})
    assert three.exit.shape == CP.adj.shape and three.floor is None
    assert (three.exit[:, 0] == (np.arange(CN) >= 65)).all()        # 63, 64, 65 is the first run of three
    two = rules.confirm(CP, {"days": 2})
    assert (two.exit[:, 0] == np.isin(np.arange(CN), [61] + list(range(64, 70)))).all()
    assert (rules.confirm(CP).exit == three.exit).all()             # the default is 3
    seven = rules.confirm(CP, {"days": 7})                          # 63..69 is a run of seven
    assert (seven.exit[:, 0] == (np.arange(CN) == 69)).all()
    assert not rules.confirm(CP, {"days": 8}).exit.any()


def test_confirm_refuses_one_day(CP):
    for bad in ({"days": 1}, {"days": 0}, {"days": 2.5}, {"days": True}, {"x": 3}):
        with pytest.raises(ValueError):
            rules.confirm(CP, bad)
    with pytest.raises(ValueError):
        rules.parse_confirm({"days": 1})


def test_confirm_has_no_lookahead(db):
    def fn(Q):
        both = np.hstack([rules.confirm(Q).exit, rules.confirm(Q, {"days": 2}).exit])
        return pd.DataFrame(both, index=Q.dates, columns=list(Q.codes) + [c + "c" for c in Q.codes])
    assert_no_lookahead(fn, db, [DATES[59], DATES[60], DATES[61], DATES[62], DATES[80]])
