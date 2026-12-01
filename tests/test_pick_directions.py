"""Scores of the three stock-selection directions (us_gap, quiet_strength, industry_lift) and `top`.

Every direction is checked on small synthetic data against numbers worked out by hand (or by an
independent loop-and-lstsq computation for the regression), and for look-ahead: prices, revenue rows
published after d, news counts and US closes dated after d never change a score at or before d."""
import sqlite3

import numpy as np
import pandas as pd
import pytest

from helpers import assert_no_lookahead, bars, bdays, make_db
from twsig import panel
from twsig.pick import directions, store


def _rows_equal_upto(a: pd.DataFrame, b: pd.DataFrame, d: str) -> None:
    pd.testing.assert_frame_equal(a.loc[:d], b.loc[:d])


# --------------------------------------------------------------------------- top

def test_top_breaks_ties_by_code_and_returns_fewer_when_short():
    dates = ["2020-01-03", "2020-01-10", "2020-01-17"]
    s = pd.DataFrame({"2330": [3.0, 1.0, np.nan], "1101": [5.0, np.nan, np.nan],
                      "1102": [5.0, 2.0, np.nan], "2303": [np.nan, np.nan, np.nan]},
                     index=pd.Index(dates, name="date"))
    got = directions.top(s, pd.to_datetime(dates), n=2)
    assert list(got) == list(pd.to_datetime(dates))
    assert got[pd.Timestamp("2020-01-03")] == ["1101", "1102"]          # tie on 5: by code
    assert got[pd.Timestamp("2020-01-10")] == ["1102", "2330"]
    assert got[pd.Timestamp("2020-01-17")] == []
    got5 = directions.top(s, pd.to_datetime(dates[:1]), n=5)
    assert got5[pd.Timestamp("2020-01-03")] == ["1101", "1102", "2330"]  # fewer than 5: as many as exist
    assert directions.top(s, pd.to_datetime(dates[:1]))[pd.Timestamp("2020-01-03")] == ["1101", "1102", "2330"]
    with pytest.raises(KeyError):
        directions.top(s, pd.to_datetime(["2020-01-04"]))


# --------------------------------------------------------------------------- loaders

def test_load_us_pivots_and_cuts_at_asof(tmp_path):
    p = tmp_path / "us.db"
    con = store.connect(p, store.US_SCHEMA)
    con.executemany("INSERT INTO us_px VALUES(?,?,?)", [
        ("2020-01-02", "NASDAQSOX", 100.0), ("2020-01-03", "NASDAQSOX", 101.0),
        ("2020-01-03", "NASDAQCOM", 9000.0), ("2020-01-06", "NASDAQSOX", 102.0)])
    con.commit()
    con.close()
    us = directions.load_us(p)
    assert list(us.index) == list(pd.to_datetime(["2020-01-02", "2020-01-03", "2020-01-06"]))
    assert us.loc["2020-01-03", "NASDAQSOX"] == 101.0 and np.isnan(us.loc["2020-01-02", "NASDAQCOM"])
    cut = directions.load_us(p, asof="2020-01-03")
    assert list(cut.index) == list(pd.to_datetime(["2020-01-02", "2020-01-03"]))


def test_load_industry_drops_blank_industries(tmp_path):
    p = make_db(tmp_path)
    con = sqlite3.connect(p)
    con.executemany("INSERT INTO info VALUES(?,?,?,?,?)", [
        ("1101", "台泥", "twse", "水泥工業", None), ("2330", "台積電", "twse", "半導體業", None),
        ("1107", "建台", "twse", "", "2007-10-20"), ("1108", "x", "twse", None, None)])
    con.commit()
    con.close()
    ind = directions.load_industry(p)
    assert ind.to_dict() == {"1101": "水泥工業", "2330": "半導體業"}


# --------------------------------------------------------------------------- us_gap

def test_us_returns_are_aligned_compounded_and_never_reused():
    us = pd.DataFrame({"NASDAQSOX": [100, 110, 99, np.nan, 108.9, 119.79],
                       "NASDAQNQUSB10T": [10, 10, 10, 11, 11, 11]},
                      index=pd.to_datetime(["2020-01-02", "2020-01-03", "2020-01-06", "2020-01-07",
                                            "2020-01-08", "2020-01-09"]), dtype=float)
    # Taiwan: 01-09 closed; 01-13 maps to the same US day (01-09) as 01-10 (no US 01-10 close).
    tw = pd.to_datetime(["2020-01-03", "2020-01-06", "2020-01-07", "2020-01-08", "2020-01-10",
                         "2020-01-13"])
    c = directions.us_aligned(tw, us)
    assert list(c.index) == list(tw)
    assert c["NASDAQSOX"].tolist() == pytest.approx([100, 110, 99, 99, 119.79, 119.79])  # 01-07 missing: 01-06 carried
    r = (c / c.shift(1) - 1).iloc[1:]
    assert r["NASDAQSOX"].tolist() == pytest.approx([0.1, -0.1, 0.0, 0.21, 0.0])     # 1.1 x 1.1 compounded
    assert r["NASDAQNQUSB10T"].tolist() == pytest.approx([0.0, 0.0, 0.1, 0.0, 0.0])


def test_us_candidates_drop_the_broad_indices():
    cols = ["NASDAQCOM", "NASDAQ100", "NASDAQSOX", "NASDAQNQUSB10T", "OTHER"]
    assert directions.us_candidates(cols) == ["NASDAQSOX", "NASDAQNQUSB10T"]


ALL = bdays("2018-12-03", 400)
US_DAYS = [d for i, d in enumerate(ALL) if i % 37 != 5]                       # US holidays
TW_DAYS = [d for i, d in enumerate(ALL) if d >= "2019-01-02" and i % 29 != 3][:320]   # Taiwan holidays


def _us_frame():
    rng = np.random.default_rng(7)
    n = len(US_DAYS)
    r_sox = rng.normal(0, 0.01, n)
    r_com = r_sox + rng.normal(0, 0.004, n)
    r_10 = r_sox + rng.normal(0, 0.008, n)
    us = pd.DataFrame({"NASDAQSOX": 100 * np.cumprod(1 + r_sox), "NASDAQCOM": 9000 * np.cumprod(1 + r_com),
                       "NASDAQNQUSB10T": 50 * np.cumprod(1 + r_10)}, index=pd.to_datetime(US_DAYS))
    us.iloc[50, 2] = np.nan                                                    # a missing FRED value
    return us


def _prev_us(us: pd.DataFrame, day: str) -> pd.Timestamp:
    return max(d for d in us.index if d < pd.Timestamp(day))


def _close_at(us: pd.DataFrame, s: str, day: str) -> float:
    """Close of series s on the latest US date strictly before Taiwan day `day`, carried over a gap."""
    return float(us[s].loc[:_prev_us(us, day)].dropna().iloc[-1])


def _gap_db(tmp_path, us):
    rng = np.random.default_rng(11)
    xc = [np.nan] + [_close_at(us, "NASDAQCOM", TW_DAYS[t]) / _close_at(us, "NASDAQCOM", TW_DAYS[t - 1]) - 1
                     for t in range(1, len(TW_DAYS))]
    xs = [np.nan] + [_close_at(us, "NASDAQSOX", TW_DAYS[t]) / _close_at(us, "NASDAQSOX", TW_DAYS[t - 1]) - 1
                     for t in range(1, len(TW_DAYS))]
    c1, c2 = [50.0], [50.0]
    for t in range(1, len(TW_DAYS)):
        c1.append(c1[-1] * (1 + 1.5 * xc[t] + rng.normal(0, 0.002)))     # follows NASDAQCOM most closely
        c2.append(c2[-1] * (1 - 1.0 * xs[t] + rng.normal(0, 0.005)))     # moves against every series
    c3 = [c / 10 for c in c1]                                            # price < 10: never in the universe
    px = bars("1101", TW_DAYS, c1) + bars("1102", TW_DAYS, c2) + bars("1103", TW_DAYS, c3)
    return make_db(tmp_path, px=px)


def _expect_us_gap(P, us, code, i, cands, window=250, refit=20, look=5, min_obs=200):
    """Independent computation: explicit loops, numpy lstsq, the classic OLS slope t-statistic."""
    dates = list(P.dates)
    tau = (i // refit) * refit
    y_all = P.ret[code]
    best = None
    for s in cands:
        xs, ys = [], []
        for t in range(max(0, tau - window + 1), tau + 1):
            if t == 0:
                continue
            x = _close_at(us, s, dates[t]) / _close_at(us, s, dates[t - 1]) - 1
            y = y_all.iloc[t]
            if np.isfinite(x) and np.isfinite(y):
                xs.append(x)
                ys.append(y)
        n = len(xs)
        if n < min_obs:
            continue
        A = np.column_stack([np.ones(n), xs])
        coef = np.linalg.lstsq(A, np.array(ys), rcond=None)[0]
        resid = np.array(ys) - A @ coef
        se = np.sqrt(resid @ resid / (n - 2) * np.linalg.inv(A.T @ A)[1, 1])
        tstat = coef[1] / se
        if coef[1] > 0 and (best is None or tstat > best[0]):
            best = (tstat, s, coef[1])
    if best is None:
        return np.nan, None
    _, s, b = best
    u = _close_at(us, s, dates[i]) / _close_at(us, s, dates[i - look]) - 1
    st = P.adj[code].iloc[i] / P.adj[code].iloc[i - look] - 1
    return b * u - st, s


@pytest.fixture(scope="module")
def gap(tmp_path_factory):
    us = _us_frame()
    db = _gap_db(tmp_path_factory.mktemp("gap"), us)
    return us, db, panel.load_panel(db)


def test_us_gap_matches_a_hand_regression(gap):
    us, _, P = gap
    sc = directions.us_gap(P, us, {})
    assert list(sc.index) == list(P.dates) and list(sc.columns) == list(P.codes)
    cands = ["NASDAQSOX", "NASDAQNQUSB10T"]
    for i in (215, 307):              # refit 200 (a 200-observation window) and refit 300 (full window)
        want, s = _expect_us_gap(P, us, "1101", i, cands)
        assert s in cands
        assert sc["1101"].iloc[i] == pytest.approx(want, rel=1e-9, abs=1e-12)
        # NASDAQCOM fits 1101 best, but the broad index is never a candidate
        with_com, s_com = _expect_us_gap(P, us, "1101", i, ["NASDAQCOM"] + cands)
        assert s_com == "NASDAQCOM" and abs(with_com - want) > 1e-6
    assert sc.iloc[:200].isna().all().all()            # no refit with 200 paired observations yet
    assert sc["1101"].iloc[200:].notna().all()
    assert sc["1102"].isna().all()                     # only negative slopes: no mapping
    assert sc["1103"].isna().all()                     # never in the universe


def test_us_gap_params_change_the_fit(gap):
    us, _, P = gap
    i = 307
    sc = directions.us_gap(P, us, {"window": 120, "look": 3, "refit": 10, "min_obs": 100})
    want, _ = _expect_us_gap(P, us, "1101", i, ["NASDAQSOX", "NASDAQNQUSB10T"],
                             window=120, refit=10, look=3, min_obs=100)
    assert sc["1101"].iloc[i] == pytest.approx(want, rel=1e-9, abs=1e-12)
    with pytest.raises(ValueError):
        directions.us_gap(P, us, {"windw": 100})


def test_us_gap_uses_the_previous_us_day(gap):
    us, _, P = gap
    base = directions.us_gap(P, us, {})
    i = next(j for j in range(260, 300) if pd.Timestamp(TW_DAYS[j]) in us.index
             and pd.Timestamp(TW_DAYS[j + 1]) - pd.Timestamp(TW_DAYS[j]) == pd.Timedelta(days=1))
    d = TW_DAYS[i]
    moved = us.copy()
    moved.loc[pd.Timestamp(d)] *= 1.5                  # the US session dated d itself (closes after Taiwan's d)
    got = directions.us_gap(P, moved, {})
    _rows_equal_upto(got, base, d)
    assert got["1101"].iloc[i + 1] != pytest.approx(base["1101"].iloc[i + 1])   # it is used on the next session


def test_us_gap_no_lookahead(gap):
    us, db, P = gap

    def fn(Q):
        return directions.us_gap(Q, us[us.index <= pd.Timestamp(Q.dates[-1])], {})
    assert_no_lookahead(fn, db, [TW_DAYS[205], TW_DAYS[247], TW_DAYS[260], TW_DAYS[301]])
    base = directions.us_gap(P, us, {})
    d = TW_DAYS[280]
    later = us.copy()
    after = later.index > pd.Timestamp(d)
    later.loc[after] = later.loc[after].to_numpy() * np.linspace(0.5, 1.5, int(after.sum()))[:, None]
    _rows_equal_upto(directions.us_gap(P, later, {}), base, d)


# --------------------------------------------------------------------------- quiet_strength

Q_DATES = bdays("2013-06-03", 70)                    # 2013-06-03 .. 2013-09-06


def _months(y0, m0, y1, m1):
    out, y, m = [], y0, m0
    while (y, m) <= (y1, m1):
        out.append((y, m))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def _rev(code, base, special=None, skip=(), span=(2012, 1, 2013, 8)):
    special = special or {}
    return [(code, y, m, float(special.get((y, m), base))) for y, m in _months(*span) if (y, m) not in skip]


def _quiet_db(tmp_path):
    px = (bars("1101", Q_DATES, [20.0] * 70) + bars("1102", Q_DATES, [20.0] * 70)
          + bars("1103", Q_DATES, [20.0] * 70) + bars("1104", Q_DATES, [5.0] * 70)
          + bars("1105", Q_DATES, [20.0] * 70))
    rev = (_rev("1101", 100, {(2013, 7): 130, (2013, 8): 999}) + _rev("1102", 100, {(2013, 7): 110})
           + _rev("1103", 100, {(2013, 7): 90}) + _rev("1104", 100, {(2013, 7): 200})
           + _rev("1105", 100, {(2013, 7): 150}))
    return make_db(tmp_path, px=px, rev=rev)


def _counts():
    c = pd.DataFrame(0, index=pd.to_datetime(Q_DATES), columns=["1101", "1102", "1103", "1104"])
    c.loc["2013-06-10", "1101"] = 50                  # before the news data start: never counted
    c.loc["2013-07-15", "1101"] = 5
    c.loc["2013-07-16", "1101"] = 2
    c.loc["2013-08-12", "1101"] = 3
    c.loc["2013-08-01", "1102"] = 1
    c.loc["2013-08-05", "1103"] = 4
    return c                                          # 1105 has no column: no counts


@pytest.fixture(scope="module")
def quiet(tmp_path_factory):
    db = _quiet_db(tmp_path_factory.mktemp("quiet"))
    return db, panel.load_panel(db)


def test_quiet_strength_hand_example(quiet):
    _, P = quiet
    sc = directions.quiet_strength(P, _counts(), {})
    assert list(sc.index) == list(P.dates) and list(sc.columns) == list(P.codes)
    # 2013-08-09: June revenue (ratio 1.0 for all); window 07-15 .. 08-09
    r = sc.loc["2013-08-09"]
    assert r["1101"] == pytest.approx(-7 + 1e-6, abs=1e-12)
    assert r["1102"] == pytest.approx(-1 + 1e-6, abs=1e-12)
    assert r["1103"] == pytest.approx(-4 + 1e-6, abs=1e-12)
    assert np.isnan(r["1104"]) and np.isnan(r["1105"])          # not in the universe / no counts
    # 2013-08-12: July revenue is public (from 08-11); window 07-16 .. 08-12
    r = sc.loc["2013-08-12"]
    assert r["1101"] == pytest.approx(-5 + 1.3e-6, abs=1e-12)
    assert r["1102"] == pytest.approx(-1 + 1.1e-6, abs=1e-12)
    assert np.isnan(r["1103"])                                   # ratio 0.9 < 1.0
    assert np.isnan(r["1104"]) and np.isnan(r["1105"])
    loose = directions.quiet_strength(P, _counts(), {"ratio": 0.8})
    assert loose.loc["2013-08-12", "1103"] == pytest.approx(-4 + 0.9e-6, abs=1e-12)


def test_quiet_strength_is_nan_before_news_start(quiet):
    _, P = quiet
    sc = directions.quiet_strength(P, _counts(), {})
    # a 20-session window lies wholly on or after 2013-07-01 only from 2013-07-26
    assert sc.loc[:"2013-07-25"].isna().all().all()
    assert sc.loc["2013-07-26", "1101"] == pytest.approx(-7 + 1e-6, abs=1e-12)
    one = directions.quiet_strength(P, _counts(), {"days": 1})
    assert one.loc[:"2013-06-28"].isna().all().all()
    assert one.loc["2013-07-01", ["1101", "1102", "1103"]].tolist() == pytest.approx([1e-6] * 3, abs=1e-12)


def test_quiet_strength_missing_count_rows_are_nan(quiet):
    _, P = quiet
    c = _counts().drop(pd.Timestamp("2013-08-01"))
    sc = directions.quiet_strength(P, c, {})
    assert np.isnan(sc.loc["2013-08-01", "1101"]) and np.isnan(sc.loc["2013-08-28", "1101"])
    assert sc.loc["2013-08-29", "1101"] == pytest.approx(-3 + 1.3e-6, abs=1e-12)  # window 08-02 .. 08-29


def test_quiet_strength_no_lookahead(quiet):
    db, P = quiet
    counts = _counts()

    def fn(Q):
        return directions.quiet_strength(Q, counts[counts.index <= pd.Timestamp(Q.dates[-1])], {})
    assert_no_lookahead(fn, db, ["2013-07-26", "2013-08-09", "2013-08-12", "2013-09-06"])
    d = "2013-08-12"
    later = counts.copy()
    later.loc[later.index > pd.Timestamp(d)] += 9
    _rows_equal_upto(directions.quiet_strength(P, later, {}), directions.quiet_strength(P, counts, {}), d)


# --------------------------------------------------------------------------- industry_lift

I_DATES = bdays("2014-01-02", 80)                    # 2014-01-02 .. 2014-04-23
I_SPAN = (2012, 1, 2014, 3)
INDUSTRY = pd.Series({"1101": "A", "1102": "A", "1103": "A", "1104": "A", "1105": "A",
                      "2301": "B", "2302": "B"})


def _industry_db(tmp_path):
    px = sum((bars(c, I_DATES, [5.0 if c == "1104" else 20.0] * 80) for c in INDUSTRY.index), [])
    rev = (_rev("1101", 100, {(2013, 11): 110, (2014, 2): 130, (2014, 3): 500}, span=I_SPAN)
           + _rev("1102", 200, {(2014, 2): 220}, span=I_SPAN)
           + _rev("1103", 100, skip=((2013, 2),), span=I_SPAN)
           + _rev("1104", 10000, {(2014, 2): 50000}, span=I_SPAN)
           + _rev("1105", 100, span=I_SPAN)
           + _rev("2301", 100, {(2014, 2): 90, (2014, 3): 10}, span=I_SPAN)
           + _rev("2302", 100, span=I_SPAN))
    return make_db(tmp_path, px=px, rev=rev)


@pytest.fixture(scope="module")
def lift(tmp_path_factory):
    db = _industry_db(tmp_path_factory.mktemp("lift"))
    return db, panel.load_panel(db)


def test_industry_lift_hand_example(lift):
    _, P = lift
    sc = directions.industry_lift(P, INDUSTRY, {"lag": 3, "min_members": 3})
    assert list(sc.index) == list(P.dates) and list(sc.columns) == list(P.codes)
    # 2014-03-11: February is public. A's members with Feb14, Feb13, Nov13, Nov12: 1101, 1102, 1105
    # (1103 lacks Feb13, 1104 is not in the universe). YoY Feb = 450/400-1 = .125, Nov = 410/400-1 = .025.
    # Ratio ranks in the universe: 2301 .9 -> .2, 1105 and 2302 1.0 -> .5, 1102 1.1 -> .8, 1101 1.18 -> 1.
    r = sc.loc["2014-03-11"]
    assert r["1101"] == pytest.approx(0.1 + 0.01 * 1.0)
    assert r["1102"] == pytest.approx(0.1 + 0.01 * 0.8)
    assert r["1105"] == pytest.approx(0.1 + 0.01 * 0.5)
    assert np.isnan(r["1103"]) and np.isnan(r["1104"])          # no ratio / not in the universe
    assert np.isnan(r["2301"]) and np.isnan(r["2302"])          # B has 2 members < 3
    # 2014-03-10: January is public; every member flat -> acceleration 0; ranks 1101 .2, others .7
    r = sc.loc["2014-03-10"]
    assert r["1101"] == pytest.approx(0.002) and r["1102"] == pytest.approx(0.007)
    two = directions.industry_lift(P, INDUSTRY, {"lag": 3, "min_members": 2})
    r = two.loc["2014-03-11"]
    assert r["2301"] == pytest.approx(-0.05 + 0.002) and r["2302"] == pytest.approx(-0.05 + 0.005)
    assert r["1101"] == pytest.approx(0.11)


def test_industry_lift_defaults_need_five_members(lift):
    _, P = lift
    assert directions.industry_lift(P, INDUSTRY, {}).isna().all().all()
    assert directions.INDUSTRY_LIFT == {"lag": 3, "min_members": 5}


def test_industry_lift_without_industry_is_nan(lift):
    _, P = lift
    sc = directions.industry_lift(P, INDUSTRY.drop("1102"), {"min_members": 2})
    assert sc["1102"].isna().all()
    # A is now 1101 + 1105: Feb 230/200-1 = .15, Nov 210/200-1 = .05
    assert sc.loc["2014-03-11", "1101"] == pytest.approx(0.1 + 0.01)


def test_industry_lift_no_lookahead(lift):
    db, _ = lift

    def fn(Q):
        return directions.industry_lift(Q, INDUSTRY, {"lag": 3, "min_members": 2})
    assert_no_lookahead(fn, db, ["2014-03-10", "2014-03-11", "2014-04-10", "2014-04-11", "2014-04-23"])
