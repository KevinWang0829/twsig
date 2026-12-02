"""The 0050-level direction: daily and monthly in/out on the total-return index against the trend rule."""
import numpy as np
import pandas as pd
import pytest
from helpers import bdays

from twsig.config import FEE, TAX_ETF
from twsig.signals import trend
from twsig.timing import core, state

SELL, BUY = 1 - FEE - TAX_ETF, 1 - FEE
TD = bdays("2017-01-02", 30)
TR = pd.Series(100 * 1.01 ** np.arange(30), index=TD)      # +1% every session


def _vix(values, dates=TD):
    return pd.DataFrame({"VIXCLS": np.asarray(values, float)}, index=pd.to_datetime(dates))


def _years(a, b):
    return (pd.Timestamp(b) - pd.Timestamp(a)).days / 365.25


def _sim(tr, out, i0, i1):
    """Reference: value path from 1.0 on index i0, holding unless out[t-1], costs on a change at t."""
    v, path, n = 1.0, [1.0], 0
    for t in range(i0 + 1, i1 + 1):
        if not out[t - 1]:
            v *= tr[t] / tr[t - 1]
        if out[t] != out[t - 1]:
            v *= SELL if out[t] else BUY
            n += 1
        path.append(v)
    path = np.array(path)
    return v, float((path / np.maximum.accumulate(path) - 1).min()), n


# --- daily -----------------------------------------------------------------------------------

def test_core_daily_leaves_at_vix_and_returns_only_below_back():
    # US VIX 29 x10, 31 on US date 10, 25 x9, then 19: seen one session later
    macro = _vix([29] * 10 + [31] + [25] * 9 + [19] * 10)
    pos = core.positions(TR, macro, {})
    assert list(pos.columns) == ["rule", "trend", "hold"] and list(pos.index) == TD
    assert (pos["rule"].to_numpy() == np.isin(np.arange(30), range(11, 21))).all()   # out after 11, back at 21
    assert not pos["hold"].any() and not pos["trend"].any()       # fewer than 200 closes: the trend rule holds
    res = core.run(TR, macro, {}, {"all": (TD[0], TD[-1]), "late": (TD[15], "2017-12-31")})
    r = res["all"]["rule"]
    v = 1.01 ** 19 * SELL * BUY                       # returns on sessions 1..11 and 22..29
    assert r["cagr"] == pytest.approx(v ** (1 / _years(TD[0], TD[-1])) - 1, rel=1e-12)
    assert r["mdd"] == pytest.approx(-FEE, rel=1e-9)   # the buy-back cost below the value after the sale
    assert r["switches"] == 2
    h = res["all"]["hold"]
    assert h["cagr"] == pytest.approx((1.01 ** 29) ** (1 / _years(TD[0], TD[-1])) - 1, rel=1e-12)
    assert (h["mdd"], h["switches"]) == (0.0, 0)
    assert res["all"]["trend"] == h
    # a period starting while out: 1.0 on the close before it (session 14, out), the buy-back on 21
    late = res["late"]["rule"]
    assert late["cagr"] == pytest.approx((1.01 ** 8 * BUY) ** (1 / _years(TD[14], TD[-1])) - 1, rel=1e-12)
    assert (late["mdd"], late["switches"]) == (pytest.approx(-FEE, rel=1e-9), 1)
    # a switch on a period's first date is charged inside it, with that day's return (still held)
    first = core.run(TR, macro, {}, {"p": (TD[11], TD[-1])})["p"]["rule"]
    assert first["switches"] == 2
    assert first["cagr"] == pytest.approx((1.01 ** 9 * SELL * BUY) ** (1 / _years(TD[10], TD[-1])) - 1,
                                          rel=1e-12)
    assert first["mdd"] == pytest.approx(-FEE, rel=1e-9)     # the sale still leaves a new high (1.01 x SELL)
    # back = 26: VIX 25 is low enough to buy back on session 12
    assert (core.positions(TR, macro, {"back": 26.0})["rule"].to_numpy() == (np.arange(30) == 11)).all()


def test_core_daily_uses_the_previous_us_day():
    v = np.full(30, 15.0)
    v[5] = 40.0
    macro = _vix(v)
    out = core.positions(TR, macro, {})["rule"].to_numpy()
    assert (out == (np.arange(30) == 6)).all()        # the US close dated 5 is seen on session 6
    r = core.run(TR, macro, {}, {"all": (TD[0], TD[-1])})["all"]["rule"]
    assert r["switches"] == 2
    assert r["cagr"] == pytest.approx((1.01 ** 28 * SELL * BUY) ** (1 / _years(TD[0], TD[-1])) - 1, rel=1e-12)
    # changing VIX from the US date d on never moves the state of sessions up to d
    for d in (4, 5, 6, 12):
        moved = v.copy()
        moved[d:] = np.where(moved[d:] > 30, 10.0, 45.0)
        got = core.positions(TR, _vix(moved), {})["rule"].to_numpy()
        assert (got[:d + 1] == out[:d + 1]).all()
        assert (got[d + 1:] != out[d + 1:]).any()


def test_core_daily_rate_state():
    us = pd.bdate_range("2015-01-01", "2017-12-29")
    dff = np.where(us < pd.Timestamp("2016-06-01"), 2.0, 1.0)
    macro = pd.DataFrame({"DFF": dff, "VIXCLS": 15.0}, index=us)
    tr = pd.Series(100.0, index=bdays("2016-01-04", 300))
    cutting = (state.rate(pd.to_datetime(tr.index), macro) == "cutting").to_numpy()
    assert cutting.any() and not cutting.all()
    out = core.positions(tr, macro, {"rate": "cutting"})["rule"].to_numpy()
    assert (out == cutting).all()                     # VIX 15 is always below `back`
    assert not core.positions(tr, macro, {"rate": "hiking"})["rule"].any()
    # vix = 0: VIX unused (50 everywhere) and `back` unused; out exactly while cutting
    loud = macro.assign(VIXCLS=50.0)
    for back in (20.0, 0.0, 99.0):
        got = core.positions(tr, loud, {"vix": 0, "back": back, "rate": "cutting"})["rule"].to_numpy()
        assert (got == cutting).all()
    # monthly rate-only: a month is out when the previous month's last session is cutting
    month = pd.Series(pd.to_datetime(tr.index)).dt.to_period("M").to_numpy()
    last_cut = pd.Series(cutting, index=month).groupby(level=0).last()
    want = np.array([bool(last_cut.get(m - 1, False)) for m in month])
    got = core.positions(tr, loud, {"freq": "monthly", "vix": 0, "rate": "cutting"})["rule"].to_numpy()
    assert (got == want).all() and want.any() and not want.all()


# --- monthly ---------------------------------------------------------------------------------

MD = bdays("2017-01-02", 90)                         # 2017-01-02 .. 2017-05-05
MTR = pd.Series(100 * 1.01 ** np.arange(90), index=MD)
MONTH = pd.Series(MD).str[:7].to_numpy()


def _spikes(*days, base=15.0, level=35.0):
    v = pd.Series(base, index=pd.to_datetime(MD))
    for d in days:
        v[pd.Timestamp(d)] = level
    return v.to_frame("VIXCLS")


def test_core_month_state_reads_only_the_previous_month():
    p = {"freq": "monthly"}
    # the last January session (01-31) sees the US close of 01-30: February is out
    out = core.positions(MTR, _spikes("2017-01-30"), p)["rule"].to_numpy()
    assert (out == (MONTH == "2017-02")).all()
    # a spike seen only by February's sessions (US 01-31, 02-15) changes nothing
    assert not core.positions(MTR, _spikes("2017-01-31", "2017-02-15"), p)["rule"].any()
    # anything dated from the last January session on leaves February as it was
    later = _spikes("2017-01-30")
    later[later.index >= pd.Timestamp("2017-01-31")] = 50.0
    got = core.positions(MTR, later, p)["rule"].to_numpy()
    assert (got[MONTH <= "2017-02"] == out[MONTH <= "2017-02"]).all()
    assert got[MONTH == "2017-03"].all()
    # traded at the first February close, back at the first March close (its return still out)
    r = core.run(MTR, _spikes("2017-01-30"), p, {"all": (MD[0], MD[-1])})["all"]["rule"]
    n_out = int((MONTH == "2017-02").sum())
    assert r["switches"] == 2
    assert r["cagr"] == pytest.approx((1.01 ** (89 - n_out) * SELL * BUY) ** (1 / _years(MD[0], MD[-1])) - 1,
                                      rel=1e-12)
    # a period starting on the first February session carries that day's return and the sale
    fi = int(np.argmax(MONTH == "2017-02"))
    rf = core.run(MTR, _spikes("2017-01-30"), p, {"feb": (MD[fi], MD[-1])})["feb"]["rule"]
    assert rf["switches"] == 2                         # returns on session fi and after the March buy-back
    assert rf["cagr"] == pytest.approx((1.01 ** (90 - fi - n_out) * SELL * BUY)
                                       ** (1 / _years(MD[fi - 1], MD[-1])) - 1, rel=1e-12)
    # monthly ignores `back`
    assert (core.positions(MTR, _spikes("2017-01-30"), {**p, "back": 29.0})["rule"].to_numpy() == out).all()


def test_core_states_need_nothing_after_the_last_date():
    v = np.full(90, 15.0)
    v[[20, 21, 40, 41, 42, 60]] = 40.0
    macro = _vix(v, MD)
    for freq in ("daily", "monthly"):
        full = core.positions(MTR, macro, {"freq": freq})
        for k in (25, 41, 43, 61, 70):
            cut = core.positions(MTR.iloc[:k], macro, {"freq": freq})
            pd.testing.assert_frame_equal(cut, full.iloc[:k])


# --- trend and hold --------------------------------------------------------------------------

def test_core_trend_matches_trend_state_switches():
    n = 420
    days = bdays("2015-01-01", n)
    t = np.arange(n)
    vals = np.where(t < 250, 100 + 0.2 * t, np.where(t < 330, 150 - 0.6 * (t - 250), 102 + 0.5 * (t - 330)))
    tr = pd.Series(vals, index=days)
    macro = _vix(np.full(n, 15.0), days)
    pos = core.positions(tr, macro, {})
    want = trend.state(tr).to_numpy()
    assert (pos["trend"].to_numpy() == want).all() and want.any()
    i0, i1 = 230, n - 1
    res = core.run(tr, macro, {}, {"p": (days[i0], days[i1])})["p"]
    v, dd, k = _sim(vals, want, i0 - 1, i1)            # from the close before the period's first date
    assert res["trend"]["switches"] == k == int((want[i0:i1 + 1] != want[i0 - 1:i1]).sum()) and k >= 2
    assert res["trend"]["cagr"] == pytest.approx(v ** (1 / _years(days[i0 - 1], days[i1])) - 1, rel=1e-12)
    assert res["trend"]["mdd"] == pytest.approx(dd, rel=1e-12)
    hv, hdd, _ = _sim(vals, np.zeros(n, bool), i0 - 1, i1)
    assert res["hold"]["mdd"] == pytest.approx(hdd, rel=1e-12) and hdd < -0.2
    assert res["hold"]["cagr"] == pytest.approx(hv ** (1 / _years(days[i0 - 1], days[i1])) - 1, rel=1e-12)
    assert res["hold"]["switches"] == 0


def test_core_input_checks():
    macro = _vix(np.full(30, 15.0))
    gappy = TR.copy()
    gappy.iloc[3] = np.nan
    a = core.run(gappy, macro, {}, {"all": (TD[0], TD[-1])})["all"]["hold"]
    assert a["cagr"] == pytest.approx((1.01 ** 29) ** (1 / _years(TD[0], TD[-1])) - 1, rel=1e-12)
    with pytest.raises(ValueError):
        core.run(TR.iloc[::-1], macro, {}, {"all": (TD[0], TD[-1])})
    with pytest.raises(ValueError):
        core.run(TR, macro, {}, {"none": ("2019-01-01", "2019-12-31")})


# --- verdict ---------------------------------------------------------------------------------

def test_core_verdict_needs_both_periods():
    def part(rc, rm, tc, tm):
        return {"rule": {"cagr": rc, "mdd": rm, "switches": 4}, "trend": {"cagr": tc, "mdd": tm, "switches": 6},
                "hold": {"cagr": 0.05, "mdd": -0.5, "switches": 0}}
    good = part(0.08, -0.20, 0.07, -0.25)
    tie = part(0.07, -0.25, 0.07, -0.25)
    assert core.verdict({"design": good, "holdout": tie}) == ("通過", {"c1": True, "c2": True})
    assert core.verdict({"design": part(0.06, -0.20, 0.07, -0.25), "holdout": good}) == \
        ("不通過", {"c1": False, "c2": True})
    assert core.verdict({"design": good, "holdout": part(0.08, -0.30, 0.07, -0.25)}) == \
        ("不通過", {"c1": True, "c2": False})
    assert core.verdict({"design": good, "holdout": part(float("nan"), -0.2, 0.07, -0.25)})[0] == "不通過"
