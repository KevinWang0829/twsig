"""Registered metrics (registrations/完整回測登記.md, 指標) on short hand-made curves."""
import numpy as np
import pytest

from twsig.backtest import metrics, spec

EXACT = dict(rel=0, abs=1e-15)


def _keys(s):
    assert set(s) == set(metrics.SUMMARY_KEYS)


def test_summarize_known_path():
    # base 1.0 before the first open of 2007-01-02, then 1.5 -> 0.9 -> 1.2
    dates = ["2007-01-02", "2007-06-01", "2009-06-01"]
    s = metrics.summarize(dates, np.array([1.5, 0.9, 1.2]), ("2007-01-02", "2009-12-31"),
                          base_value=1.0, base_date="2007-01-02")
    _keys(s)
    assert s["mdd"] == pytest.approx(0.9 / 1.5 - 1.0, **EXACT)
    assert s["mdd"] == pytest.approx(-0.4, abs=1e-15)
    days = 881                                     # 2007-01-02 .. 2009-06-01
    assert s["cagr"] == pytest.approx(1.2 ** (365.25 / days) - 1.0, **EXACT)
    assert s["recovery_open"] is True
    assert s["recovery_days"] == 2                 # high at day 0 (1.5), still below at the end (day 2)
    assert s["worst_year_label"] == "2007" and s["worst_year_partial"] is False   # 1.0 -> 0.9; 2009: 0.9 -> 1.2
    assert s["worst_year"] == pytest.approx(0.9 - 1.0, **EXACT)


def test_base_counts_as_a_high_for_drawdown():
    dates = ["2007-01-02", "2007-01-03"]
    s = metrics.summarize(dates, np.array([0.99, 0.98]), ("2007-01-02", "2007-12-31"),
                          base_value=1.0, base_date="2007-01-02")
    assert s["mdd"] == pytest.approx(0.98 - 1.0, **EXACT)
    assert s["recovery_days"] == 1 and s["recovery_open"] is True   # base at position 0, end at 1


def test_values_are_rebased_by_the_base_value():
    dates = ["2007-01-02", "2007-01-03", "2007-12-31"]
    a = metrics.summarize(dates, np.array([1.1, 0.88, 1.21]), ("2007-01-02", "2007-12-31"), 1.0, "2007-01-02")
    b = metrics.summarize(dates, np.array([2.2, 1.76, 2.42]), ("2007-01-02", "2007-12-31"), 2.0, "2007-01-02")
    for k in ("cagr", "mdd", "worst_year"):
        assert a[k] == pytest.approx(b[k], rel=1e-14)
    assert a["mdd"] == pytest.approx(0.88 / 1.1 - 1, rel=1e-14)


def test_cagr_formula_uses_calendar_days_from_the_base_date():
    dates = ["2007-01-02", "2008-01-02"]
    s = metrics.summarize(dates, np.array([1.0, 1.21]), ("2007-01-02", "2008-12-31"), 1.0, "2007-01-02")
    assert s["cagr"] == pytest.approx(1.21 ** (365.25 / 365) - 1.0, **EXACT)


def test_segment_after_2018_is_based_at_the_last_2018_close():
    dates = ["2018-01-02", "2018-12-28", "2019-01-02", "2019-01-03", "2019-12-31"]
    value = np.array([1.1, 2.0, 1.8, 2.2, 2.4])
    s = metrics.summarize(dates, value, ("2019-01-01", "2019-12-31"), base_value=2.0, base_date="2018-12-28")
    assert s["cagr"] == pytest.approx(1.2 ** (365.25 / 368) - 1.0, **EXACT)   # 2018-12-28 .. 2019-12-31
    assert s["mdd"] == pytest.approx(0.9 - 1.0, **EXACT)
    assert s["recovery_days"] == 2 and s["recovery_open"] is False   # base (day -1) -> back at 2019-01-03
    assert s["worst_year_label"] == "2019" and s["worst_year_partial"] is False
    assert s["worst_year"] == pytest.approx(1.2 - 1.0, **EXACT)


def test_summarize_periods_bases():
    dates = ["2007-01-02", "2007-12-28", "2018-12-28", "2019-01-02", "2019-12-31"]
    value = np.array([0.99, 1.5, 2.0, 1.8, 2.4])
    periods = {"full": ("2007-01-02", "2019-12-31"), "p1": ("2007-01-02", "2018-12-31"),
               "p2": ("2019-01-01", "2019-12-31")}
    out = metrics.summarize_periods(dates, value, 1.0, periods)
    assert set(out) == set(periods)
    assert out["p2"]["cagr"] == pytest.approx(1.2 ** (365.25 / 368) - 1.0, **EXACT)
    assert out["p2"]["mdd"] == pytest.approx(0.9 - 1.0, **EXACT)
    days_p1 = (np.datetime64("2018-12-28") - np.datetime64("2007-01-02")).astype(int)
    assert out["p1"]["cagr"] == pytest.approx(2.0 ** (365.25 / days_p1) - 1.0, **EXACT)
    assert out["p1"]["mdd"] == pytest.approx(0.99 - 1.0, **EXACT)
    days_full = (np.datetime64("2019-12-31") - np.datetime64("2007-01-02")).astype(int)
    assert out["full"]["cagr"] == pytest.approx(2.4 ** (365.25 / days_full) - 1.0, **EXACT)
    assert out["full"]["mdd"] == pytest.approx(0.9 - 1.0, **EXACT)


def test_summarize_periods_defaults_to_the_registered_periods():
    dates = ["2007-01-02", "2018-12-28", "2019-01-02", "2026-11-26"]
    out = metrics.summarize_periods(dates, np.array([1.0, 2.0, 2.0, 3.0]))
    assert set(out) == set(spec.PERIODS)


def test_summarize_periods_refuses_a_curve_not_starting_on_the_period_start():
    with pytest.raises(ValueError):
        metrics.summarize_periods(["2007-01-03", "2019-01-02"], np.array([1.0, 1.1]), 1.0,
                                  {"full": ("2007-01-02", "2019-12-31")})


def test_worst_year_and_partial_flag():
    dates = ["2007-01-02", "2007-12-28", "2008-12-31", "2009-06-01"]
    # 2007: 1.0 -> 1.5 (+50%), 2008: 1.5 -> 0.9 (-40%), 2009 (partial): 0.9 -> 1.2
    s = metrics.summarize(dates, np.array([1.0, 1.5, 0.9, 1.2]), ("2007-01-02", "2009-11-26"), 1.0, "2007-01-02")
    assert s["worst_year_label"] == "2008" and s["worst_year_partial"] is False
    assert s["worst_year"] == pytest.approx(0.9 / 1.5 - 1.0, **EXACT)
    # the partial final year is included and flagged when it is the worst
    s = metrics.summarize(dates, np.array([1.0, 1.5, 0.9, 0.45]), ("2007-01-02", "2009-11-26"), 1.0, "2007-01-02")
    assert s["worst_year_label"] == "2009" and s["worst_year_partial"] is True
    assert s["worst_year"] == pytest.approx(0.45 / 0.9 - 1.0, **EXACT)
    # a period ending on 12-31 has no partial year
    s = metrics.summarize(dates, np.array([1.0, 1.5, 0.9, 0.45]), ("2007-01-02", "2009-12-31"), 1.0, "2007-01-02")
    assert s["worst_year_partial"] is False


def test_first_year_runs_from_the_base():
    dates = ["2007-01-02", "2007-12-28", "2008-12-31"]
    s = metrics.summarize(dates, np.array([0.5, 0.8, 0.9]), ("2007-01-02", "2008-12-31"), 1.0, "2007-01-02")
    assert s["worst_year_label"] == "2007"
    assert s["worst_year"] == pytest.approx(0.8 - 1.0, **EXACT)       # from 1.0, not from the first close 0.5


def test_worst_year_tie_takes_the_earlier_year():
    dates = ["2007-01-02", "2007-12-28", "2008-12-31"]
    s = metrics.summarize(dates, np.array([1.0, 0.5, 0.25]), ("2007-01-02", "2008-12-31"), 1.0, "2007-01-02")
    assert s["worst_year_label"] == "2007"


def test_longest_recovery_counts_trading_days_equal_counts_as_back():
    dates = [f"2007-01-{d:02d}" for d in range(2, 9)]
    v = np.array([0.9, 0.95, 1.0, 1.1, 1.05, 1.08, 1.12])
    s = metrics.summarize(dates, v, ("2007-01-02", "2007-12-31"), 1.0, "2007-01-02")
    # base 1.0 (day 0) back at day 2 (1.0 >= 1.0): 2 days; 1.1 (day 3) back at day 6: 3 days
    assert s["recovery_days"] == 3 and s["recovery_open"] is False
    assert s["mdd"] == pytest.approx(0.9 - 1.0, **EXACT)


def test_still_open_recovery_counted_to_the_end_and_flagged():
    dates = [f"2007-01-{d:02d}" for d in range(2, 8)]
    s = metrics.summarize(dates, np.array([0.9, 1.0, 0.8, 0.85, 0.9, 0.95]),
                          ("2007-01-02", "2007-12-31"), 1.0, "2007-01-02")
    assert s["recovery_days"] == 4 and s["recovery_open"] is True    # high 1.0 at day 1, open to day 5
    s = metrics.summarize(dates, np.array([0.9, 0.8, 0.85, 1.0, 1.1, 1.05]),
                          ("2007-01-02", "2007-12-31"), 1.0, "2007-01-02")
    assert s["recovery_days"] == 3 and s["recovery_open"] is False   # closed 3 beats open 1


def test_no_drawdown_means_zero_recovery():
    dates = ["2007-01-02", "2007-01-03"]
    s = metrics.summarize(dates, np.array([1.0, 1.1]), ("2007-01-02", "2007-12-31"), 1.0, "2007-01-02")
    assert s["recovery_days"] == 0 and s["recovery_open"] is False and s["mdd"] == 0.0


def test_summarize_rejects_bad_input():
    d = ["2007-01-02", "2007-01-03"]
    with pytest.raises(ValueError):
        metrics.summarize(d, np.array([1.0, np.nan]), ("2007-01-02", "2007-12-31"), 1.0, "2007-01-02")
    with pytest.raises(ValueError):
        metrics.summarize(d, np.array([1.0, 1.1]), ("2008-01-01", "2008-12-31"), 1.0, "2007-01-02")
    with pytest.raises(ValueError):
        metrics.summarize(d, np.array([1.0, 1.1]), ("2007-01-02", "2007-12-31"), 1.0, "2007-01-03")
    with pytest.raises(ValueError):
        metrics.summarize(d, np.array([1.0]), ("2007-01-02", "2007-12-31"), 1.0, "2007-01-02")


def test_spread_median_and_tails():
    runs = [{"cagr": x, "flag": f, "label": lab} for x, f, lab in
            ((4.0, True, "2008"), (1.0, False, "2008"), (3.0, True, "2011"), (2.0, False, "2008"))]
    s = metrics.spread(runs)
    # even count: median is the mean of the middle two; linear interpolation at (n-1)*q
    assert s["cagr"] == {"median": 2.5, "p10": pytest.approx(1.3, abs=1e-15), "p90": pytest.approx(3.7, abs=1e-15)}
    assert s["flag"] == {"n_true": 2, "n": 4}
    assert s["label"] == {"counts": {"2008": 3, "2011": 1}}


def test_spread_matches_numpy_on_200_values():
    rng = np.random.default_rng(5)
    x = rng.normal(size=200)
    s = metrics.spread([{"v": float(a)} for a in x])["v"]
    assert s == {"median": float(np.median(x)), "p10": float(np.percentile(x, 10)), "p90": float(np.percentile(x, 90))}
    assert all(type(v) is float for v in s.values())


def test_spread_of_one_run_is_its_value():
    s = metrics.spread([{"v": 0.07, "n": 3}])
    assert s["v"] == {"median": 0.07, "p10": 0.07, "p90": 0.07}
    assert s["n"] == {"median": 3.0, "p10": 3.0, "p90": 3.0}


def test_spread_requires_the_same_keys():
    with pytest.raises(ValueError):
        metrics.spread([{"a": 1.0}, {"b": 1.0}])
    with pytest.raises(ValueError):
        metrics.spread([])
