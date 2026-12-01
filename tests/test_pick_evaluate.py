"""Research harness of the weekly-pick study: week ends, US-to-Taiwan date mapping, forward excess
returns of weekly lists against the universe, quarter-clustered statistics and the pass rule.

Synthetic data: 200 sessions from Mon 2020-01-06 with Fri 2020-01-24 closed. Positions used below:
DATES[23] = Fri 2020-02-07 (the list day w), DATES[24] = Mon 2020-02-10 (next session),
DATES[84] = 2020-05-04 (24 + 60), DATES[85] = 2020-05-05, DATES[199] = 2020-10-12 (last).
No corporate actions, so adj = close / close[0] and adj_open = open / close[0]: a return from an open
to a later close is simply close[x] / open[e] - 1. TR index close on DATES[i] is 1000 + 2 i.
"""
import numpy as np
import pandas as pd
import pytest

from helpers import bars, bdays, make_db
from twsig import config, panel

DATES = [d for d in bdays("2020-01-06", 201) if d != "2020-01-24"]     # 200 sessions
N = len(DATES)
W = pd.Timestamp("2020-02-07")                                          # DATES[23]
COST = config.COST_ROUNDTRIP                                            # 0.00585


def _idx_rows():
    return [(d, config.TR_INDEX, 1000.0 + 2 * i) for i, d in enumerate(DATES)]


def _main_db(tmp_path):
    c1 = [20 + 0.1 * i for i in range(N)]            # 1101: rises 0.1 a day
    o1 = [c - 0.2 for c in c1]                       #       opens 0.2 below the close
    px = (bars("1101", DATES, c1, o1)
          + bars("1102", DATES, [50.0] * N)          # 1102: flat at 50, opens 50
          + bars("1103", DATES, [30.0] * N, [31.0] * N)   # 1103: closes 30, opens 31
          + bars("1104", DATES, [5.0] * N, [6.0] * N))    # 1104: price < 10, never in the universe
    return make_db(tmp_path, px=px, idx=_idx_rows())


def _locked_db(tmp_path):
    # 1101: 20 until DATES[23]; DATES[24] a locked limit-up to 22 (open = high = low = close, +10%);
    #       then 22 every day, except the open on DATES[25] is 21.
    c1 = [20.0] * 24 + [22.0] * (N - 24)
    o1 = list(c1)
    o1[25] = 21.0
    # 1102: locked limit-up on all six sessions DATES[24..29] (+10% each), flat afterwards.
    c2 = [20.0] * 24 + [20.0 * 1.1 ** (j + 1) for j in range(6)]
    c2 += [c2[-1]] * (N - len(c2))
    px = bars("1101", DATES, c1, o1, locked=(24,)) + bars("1102", DATES, c2, locked=tuple(range(24, 30)))
    return make_db(tmp_path, px=px, idx=_idx_rows())


def _tr(P):
    return P.idx[config.TR_INDEX]


def test_week_ends_take_the_last_session_of_each_week():
    from twsig.pick import calendar
    s = pd.DatetimeIndex(DATES)
    got = calendar.week_ends(s, "2020-01-06", "2020-02-07")
    # Fri 2020-01-24 is closed, so that week ends on Thu 2020-01-23.
    assert list(got) == list(pd.to_datetime(["2020-01-10", "2020-01-17", "2020-01-23", "2020-01-31",
                                             "2020-02-07"]))
    # start/end only filter: a mid-week end does not turn its session into a week end.
    got = calendar.week_ends(s, "2020-01-15", "2020-02-05")
    assert list(got) == list(pd.to_datetime(["2020-01-17", "2020-01-23", "2020-01-31"]))
    # the panel's string dates are accepted too
    assert list(calendar.week_ends(pd.Index(DATES), "2020-01-20", "2020-01-26")) == [pd.Timestamp("2020-01-23")]


def test_us_for_tw_never_uses_the_same_calendar_day():
    from twsig.pick import calendar
    tw = pd.to_datetime(["2020-01-02", "2020-01-06", "2020-01-07", "2020-01-08", "2020-01-09"])
    # US: Thu 01-02 is the first date; Mon 01-06 a US holiday (synthetic); unsorted with a duplicate.
    us = pd.to_datetime(["2020-01-08", "2020-01-02", "2020-01-03", "2020-01-07", "2020-01-09", "2020-01-08"])
    got = calendar.us_for_tw(tw, us)
    assert list(got.index) == list(tw)
    assert pd.isna(got.iloc[0])                              # nothing strictly before 01-02
    assert list(got.iloc[1:]) == list(pd.to_datetime(["2020-01-03",      # Mon <- Fri
                                                      "2020-01-03",      # Tue <- Fri (US Mon closed)
                                                      "2020-01-07",      # Wed <- Tue, not Wed itself
                                                      "2020-01-08"]))    # Thu <- Wed, not Thu itself
    assert (got.dropna() < got.dropna().index).all()


def test_forward_buys_next_open_and_sells_after_hold_sessions(tmp_path):
    from twsig.pick import evaluate
    P = panel.load_panel(_main_db(tmp_path))
    df = evaluate.forward(P, {W: ["1101", "1102"]}, _tr(P), hold=60)
    assert list(df.code) == ["1101", "1102"]
    assert (df.week == W).all()
    a, b = df.iloc[0], df.iloc[1]
    # entry session = DATES[24] (next open after w = DATES[23]); exit = 60 sessions later = DATES[84]
    assert a.entry_date == pd.Timestamp(DATES[24]) and a.exit_date == pd.Timestamp(DATES[84])
    # 1101: open[24] = 20 + 2.4 - 0.2 = 22.2 -> entry = 22.2 / 20 = 1.11
    #       close[84] = 20 + 8.4 = 28.4 -> exit = 28.4 / 20 = 1.42; ret = 28.4 / 22.2 - 1 = 0.279279...
    assert a.entry == pytest.approx(1.11)
    assert a.exit == pytest.approx(1.42)
    assert a.ret == pytest.approx(28.4 / 22.2 - 1)
    # index: close on the session before entry (DATES[23]: 1000 + 46 = 1046) to the exit close
    # (DATES[84]: 1000 + 168 = 1168): 1168 / 1046 - 1 = 0.116635...
    idx_ret = 1168 / 1046 - 1
    assert a.idx_ret == pytest.approx(idx_ret)
    # excess = 0.279279 - 0.116635 - 0.00585 = 0.156794
    assert a.excess == pytest.approx(28.4 / 22.2 - 1 - idx_ret - COST)
    assert a.excess == pytest.approx(0.1567945, abs=1e-6)
    # 1102 flat: ret = 50 / 50 - 1 = 0 -> excess = -0.116635 - 0.00585 = -0.122485
    assert b.ret == pytest.approx(0.0) and b.excess == pytest.approx(-idx_ret - COST)
    # universe at w: 1101, 1102, 1103 (1104 closes at 5 < 10). 1103: 30 / 31 - 1 = -0.032258.
    # univ_excess = (0.279279 + 0 - 0.032258) / 3 - 0.116635 - 0.00585 = 0.082340 - 0.122485 = -0.040144
    univ = ((28.4 / 22.2 - 1) + 0.0 + (30 / 31 - 1)) / 3 - idx_ret - COST
    assert df.univ_excess.tolist() == pytest.approx([univ, univ])
    assert univ == pytest.approx(-0.0401444, abs=1e-6)
    assert (df.univ_n == 3).all()
    wk = evaluate.weekly(df)
    assert list(wk.index) == [W]
    # pick_excess = (0.156794 - 0.122485) / 2 = 0.017155; sel = 0.017155 - (-0.040144) = 0.057299
    pe = ((28.4 / 22.2 - 1 - idx_ret - COST) + (-idx_ret - COST)) / 2
    assert wk.pick_excess.iloc[0] == pytest.approx(pe)
    assert wk.sel.iloc[0] == pytest.approx(pe - univ)
    assert wk.sel.iloc[0] == pytest.approx(0.0572992, abs=1e-6)
    assert wk.entry_date.iloc[0] == pd.Timestamp(DATES[24])
    # horizon = the latest exit any stock of the week could have: w + 1 + 5 (wait) + 60 = DATES[89]
    assert wk.horizon.iloc[0] == pd.Timestamp(DATES[89])


def test_forward_skips_a_locked_limit_up_open(tmp_path):
    from twsig.pick import evaluate
    P = panel.load_panel(_locked_db(tmp_path))
    df = evaluate.forward(P, {W: ["1101", "1102"]}, _tr(P), hold=60).set_index("code")
    a = df.loc["1101"]
    # DATES[24] opens locked limit-up -> bought at the open of DATES[25]: 21 * adj / close
    # = 21 * (22 / 20) / 22 = 1.05; exit 60 sessions after the entry session = DATES[85]: 22 / 20 = 1.1
    assert a.entry_date == pd.Timestamp(DATES[25]) and a.exit_date == pd.Timestamp(DATES[85])
    assert a.entry == pytest.approx(1.05) and a.exit == pytest.approx(1.1)
    assert a.ret == pytest.approx(22 / 21 - 1)                       # 0.047619
    # index from the close before the entry session (DATES[24]: 1048) to DATES[85] (1170)
    assert a.idx_ret == pytest.approx(1170 / 1048 - 1)               # 0.116412
    assert a.excess == pytest.approx(22 / 21 - 1 - (1170 / 1048 - 1) - COST)
    # 1102 is locked on all six sessions w+1..w+6: never bought, kept with NaN
    b = df.loc["1102"]
    assert pd.isna(b.entry) and pd.isna(b.entry_date) and pd.isna(b.excess)
    # the universe mean skips the stock that could not be bought
    assert a.univ_excess == pytest.approx(a.excess) and a.univ_n == 1


def test_forward_drops_picks_whose_exit_is_past_the_data(tmp_path):
    from twsig.pick import evaluate
    P = panel.load_panel(_main_db(tmp_path))
    # entry DATES[24] + 175 = DATES[199], the last session: kept
    df = evaluate.forward(P, {W: ["1101"]}, _tr(P), hold=175)
    assert len(df) == 1 and df.exit_date.iloc[0] == pd.Timestamp(DATES[199])
    assert df.ret.iloc[0] == pytest.approx((20 + 19.9) / 22.2 - 1)     # close[199] = 39.9
    assert pd.isna(df.horizon.iloc[0])                                  # w + 6 + 175 is past the data
    # one more session would end past the data: dropped
    df = evaluate.forward(P, {W: ["1101"]}, _tr(P), hold=176)
    assert len(df) == 0 and "excess" in df.columns
    # with the default hold of 60: a list on the last Friday is dropped, one 61 sessions earlier is kept
    last_fri = pd.Timestamp("2020-10-09")                               # DATES[198]
    early = pd.Timestamp(DATES[198 - 61])                               # entry 138, exit 198
    df = evaluate.forward(P, {last_fri: ["1101"], early: ["1101"]}, _tr(P))
    assert list(df.week) == [early]


def test_forward_is_the_same_on_a_shorter_panel(tmp_path):
    from twsig.pick import calendar, evaluate
    path = _locked_db(tmp_path)
    full, cut = panel.load_panel(path), panel.load_panel(path, asof=DATES[150])
    picks = {w: ["1101", "1102"] for w in calendar.week_ends(pd.Index(DATES), DATES[0], DATES[-1])}
    a = evaluate.forward(full, picks, _tr(full))
    b = evaluate.forward(cut, {w: c for w, c in picks.items() if w <= pd.Timestamp(DATES[150])}, _tr(cut))
    done = b[b.horizon.notna()]
    assert len(done) > 0 and done.horizon.max() <= pd.Timestamp(DATES[150])
    pd.testing.assert_frame_equal(done.reset_index(drop=True),
                                  a[a.week.isin(done.week)].reset_index(drop=True))


def test_summary_clusters_by_entry_quarter():
    from twsig.pick import evaluate
    weeks = pd.to_datetime(["2020-01-10", "2020-02-14", "2020-03-31", "2020-05-08", "2020-07-10",
                            "2020-08-14", "2020-11-13", "2020-12-18", "2021-01-08"])
    entry = pd.to_datetime(["2020-01-13", "2020-02-17", "2020-04-01", "2020-05-11", "2020-07-13",
                            "2020-08-17", "2020-11-16", "2020-12-21", "2021-01-11"])
    horizon = pd.to_datetime(["2020-04-10", "2020-05-15", "2020-07-03", "2020-08-07", "2020-10-09",
                              "2020-11-13", "2021-02-19", None, "2021-04-09"])
    sel = np.array([0.01, 0.03, 0.02, 0.04, 0.05, 0.03, 0.9, 0.9, 0.9])
    wk = pd.DataFrame({"pick_excess": sel + 0.01, "univ_excess": 0.01, "sel": sel, "entry_date": entry,
                       "horizon": horizon}, index=pd.Index(weeks, name="week"))
    s = evaluate.summary(wk, ("2020-01-01", "2020-12-31"))
    # In the sample: the first six weeks. Week 7 ends after 2020-12-31, week 8 has no known horizon,
    # week 9 starts after the sample.
    assert s["n_weeks"] == 6
    # mean_sel = (0.01 + 0.03 + 0.02 + 0.04 + 0.05 + 0.03) / 6 = 0.18 / 6 = 0.03
    # deviations: -0.02, 0, -0.01, 0.01, 0.02, 0. Week 3 ends on 2020-03-31 (Q1) but enters on
    # 2020-04-01, so it clusters with Q2. Cluster sums: Q1 -0.02 + 0 = -0.02; Q2 -0.01 + 0.01 = 0;
    # Q3 0.02 + 0 = 0.02. se = sqrt((0.0004 + 0 + 0.0004) * 3 / 2) / 6 = sqrt(0.0012) / 6 = 0.0057735
    # t = 0.03 / 0.0057735 = 5.19615 (= 3 sqrt 3).
    # (Clustering by the week-end quarter would give sums -0.03, 0.01, 0.02 and t = 3.928.)
    assert s["mean_sel"] == pytest.approx(0.03)
    assert s["t_sel"] == pytest.approx(3 * np.sqrt(3))
    assert s["clusters"] == 3
    # pick_excess = sel + 0.01: mean 0.04, same deviations, t = 0.04 / 0.0057735 = 6.9282 (= 4 sqrt 3)
    assert s["mean_excess"] == pytest.approx(0.04)
    assert s["t_excess"] == pytest.approx(4 * np.sqrt(3))
    # fewer than five weeks: NaN, as stats.cluster_mean
    s = evaluate.summary(wk, ("2020-01-01", "2020-08-31"))      # weeks 1-4 (week 5 ends 2020-10-09)
    assert s["n_weeks"] == 4 and np.isnan(s["mean_sel"]) and np.isnan(s["t_sel"])


def test_verdict_needs_all_three_conditions():
    from twsig.pick import evaluate
    d = dict(mean_sel=0.02, t_sel=2.5, mean_excess=0.01)
    h = dict(mean_sel=0.011, t_sel=0.5, mean_excess=-0.02)
    assert evaluate.verdict(d, h) == ("通過", dict(c1=True, c2=True, c3=True))
    # boundaries pass: t exactly 2, holdout exactly half of the design
    assert evaluate.verdict({**d, "t_sel": 2.0}, {**h, "mean_sel": 0.01})[0] == "通過"
    cases = [
        ({**d, "t_sel": 1.99}, h, "c1"),
        ({**d, "t_sel": np.nan}, h, "c1"),
        ({**d, "mean_sel": -0.02, "t_sel": -2.5}, {**h, "mean_sel": -0.011}, "c1"),
        (d, {**h, "mean_sel": 0.0099}, "c2"),
        (d, {**h, "mean_sel": -0.011}, "c2"),
        (d, {**h, "mean_sel": np.nan}, "c2"),
        ({**d, "mean_excess": -0.001}, h, "c3"),
        ({**d, "mean_excess": np.nan}, h, "c3"),
    ]
    for dd, hh, bad in cases:
        word, cond = evaluate.verdict(dd, hh)
        assert word == "不通過", (dd, hh)
        assert cond[bad] is False, (dd, hh, cond)
        assert all(type(v) is bool for v in cond.values())
