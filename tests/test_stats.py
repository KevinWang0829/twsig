from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from twsig import config, stats


def frame(rows, cols=("a",), dtype=float):
    idx = pd.Index([f"2020-01-{i + 1:02d}" for i in range(len(rows))], name="date")
    return pd.DataFrame(rows, index=idx, columns=list(cols), dtype=dtype)


def test_cluster_diff_equals_plain_difference():
    y = [1, 2, 3, 4, 5, 11, 12, 13, 14, 15]
    d = [0] * 5 + [1] * 5
    r = stats.cluster_diff(y, d, list(range(10)))
    assert r["diff"] == pytest.approx(10.0)
    assert (r["n1"], r["n0"], r["clusters"]) == (5, 5, 10)
    assert r["m1"] == pytest.approx(13.0) and r["m0"] == pytest.approx(3.0)


def test_cluster_diff_fewer_clusters_lower_t():
    y = np.r_[np.zeros(50), np.ones(50)] + np.tile([0.1, -0.1], 50)
    d = np.r_[np.zeros(50), np.ones(50)]
    many = stats.cluster_diff(y, d, np.arange(100))
    few = stats.cluster_diff(y, d, np.arange(100) // 25)
    assert many["diff"] == pytest.approx(few["diff"])
    assert abs(few["t"]) != abs(many["t"])


def test_cluster_diff_matches_hand_computation():
    # one regressor, clusters of two: V = (X'X)^-1 meat (X'X)^-1 * G/(G-1)
    y = np.array([1.0, 2, 4, 3, 7, 5, 9, 8, 10, 12])
    d = np.array([0.0] * 5 + [1.0] * 5)
    cl = np.arange(10) // 2
    X = np.column_stack([np.ones(10), d])
    A = np.linalg.inv(X.T @ X)
    b = A @ X.T @ y
    u = y - X @ b
    meat = sum(np.outer(s, s) for s in [X[cl == g].T @ u[cl == g] for g in range(5)])
    se = np.sqrt((A @ meat @ A * 5 / 4)[1, 1])
    r = stats.cluster_diff(y, d, cl)
    assert r["t"] == pytest.approx(b[1] / se)


def test_cluster_diff_too_few():
    r = stats.cluster_diff([1, 2, 3, 4, 5, 6], [0, 0, 0, 0, 1, 1], [1] * 6)
    assert np.isnan(r["diff"]) and np.isnan(r["t"])


def test_cluster_diff_ignores_nan():
    y = [np.nan] + [1, 2, 3, 4, 5, 11, 12, 13, 14, 15]
    d = [1] + [0] * 5 + [1] * 5
    r = stats.cluster_diff(y, d, list(range(11)))
    assert r["diff"] == pytest.approx(10.0) and r["n1"] == 5


def test_cluster_mean():
    x = [1.0, 2.0, 3.0, 4.0, 5.0, np.nan]
    r = stats.cluster_mean(x, [0, 0, 1, 1, 2, 2])
    # cluster sums of deviations: -3+... computed by hand: m=3, u=[-3,1,2]
    se = np.sqrt((9 + 1 + 4) * 3 / 2) / 5
    assert r["mean"] == pytest.approx(3.0) and r["t"] == pytest.approx(3.0 / se)
    assert (r["n"], r["clusters"]) == (5, 3)
    assert np.isnan(stats.cluster_mean([1, 2, 3], [0, 1, 2])["mean"])


def test_verdict():
    d = dict(diff=0.02, t=3.0)
    assert stats.verdict(d, dict(diff=0.011, t=1.0), +1)[0] == "通過"
    assert stats.verdict(d, dict(diff=0.009, t=5.0), +1)[0] == "不通過"
    assert stats.verdict(dict(diff=0.02, t=1.9), dict(diff=0.03, t=5.0), +1)[0] == "不通過"
    assert stats.verdict(dict(diff=0.005, t=4.0), dict(diff=0.005, t=4.0), +1)[0] == "不通過"
    assert stats.verdict(dict(diff=-0.02, t=-3.0), dict(diff=-0.02, t=-1), +1)[0] == "不通過"
    ok, parts = stats.verdict(dict(diff=-0.02, t=-3.0), dict(diff=-0.02, t=-1), -1)
    assert ok == "通過" and parts == dict(c1=True, c2=True, c3=True)
    assert stats.verdict(d, dict(diff=np.nan, t=np.nan), +1)[0] == "不通過"


def test_first_in_window():
    f = pd.DataFrame({"a": [1, 1, 0, 1, 0, 1]}, dtype=bool)
    assert stats.first_in_window(f, 2)["a"].tolist() == [True, False, False, True, False, False]


def panel_like(adj_open, locked_up, adj=None, univ=None):
    return SimpleNamespace(adj_open=adj_open, locked_up=locked_up, adj=adj, univ=univ)


def test_entry_price_skips_locked_limit_up():
    ao = frame([[10.0], [10.5], [11.0], [11.5], [12.0]])
    lk = frame([[False], [True], [False], [False], [False]], dtype=bool)
    e = stats.entry_price(panel_like(ao, lk))
    assert e["a"].iloc[0] == pytest.approx(11.0)       # t+1 locked, t+2 open
    assert e["a"].iloc[1] == pytest.approx(11.0)       # t+1 free
    assert np.isnan(e["a"].iloc[4])                    # no next day


def test_entry_price_gives_up_after_max_wait():
    n = 9
    ao = frame([[10.0 + i] for i in range(n)])
    lk = frame([[False]] + [[True]] * 6 + [[False]] * 2, dtype=bool)
    e = stats.entry_price(panel_like(ao, lk))
    assert np.isnan(e["a"].iloc[0])                    # six locked days in a row
    assert e["a"].iloc[1] == pytest.approx(17.0)       # five locked days then free: allowed


def test_entry_price_nan_open_counts_as_blocked():
    ao = frame([[10.0], [np.nan], [11.0], [12.0]])
    lk = frame([[False]] * 4, dtype=bool)
    assert stats.entry_price(panel_like(ao, lk))["a"].iloc[0] == pytest.approx(11.0)


def test_fwd_excess_subtracts_universe_mean():
    adj = frame([[100.0, 100.0, 100.0], [100.0, 110.0, 90.0], [100.0, 110.0, 90.0]], cols="abc")
    ao = adj.copy()
    ao.iloc[1:] = 100.0 * np.array([[1, 1, 1], [1, 1, 1]])
    lk = adj.astype(bool) & False
    univ = frame([[True, True, True, ]] * 3, cols="abc", dtype=bool)
    univ["a"] = False                                  # 'a' flat but outside the universe
    ex, raw = stats.fwd_excess(panel_like(ao, lk, adj, univ), 1)
    assert raw["b"].iloc[0] == pytest.approx(0.10) and raw["c"].iloc[0] == pytest.approx(-0.10)
    assert ex["b"].iloc[0] == pytest.approx(0.10) and ex["c"].iloc[0] == pytest.approx(-0.10)
    assert ex["a"].iloc[0] == pytest.approx(0.0)       # raw 0 minus bench 0


def test_fwd_excess_accepts_entry():
    adj = frame([[100.0], [110.0]])
    ex, raw = stats.fwd_excess(panel_like(adj, adj.astype(bool), adj, adj.astype(bool) | True), 1,
                               entry=frame([[50.0], [50.0]]))
    assert raw["a"].iloc[0] == pytest.approx(1.2)


def test_stack_events_and_pick():
    m = frame([[True, False], [False, True], [True, True]], cols="ab", dtype=bool)
    ev = stats.stack_events(m)
    assert list(zip(ev.date, ev.code)) == [("2020-01-01", "a"), ("2020-01-02", "b"),
                                           ("2020-01-03", "a"), ("2020-01-03", "b")]
    v = frame([[1.0, 2.0], [3.0, 4.0], [5.0, 6.0]], cols="ab")
    assert stats.pick(v, ev).tolist() == [1.0, 4.0, 5.0, 6.0]


def test_in_sample():
    dates = pd.Index(pd.bdate_range("2018-12-20", "2019-01-10").strftime("%Y-%m-%d"))
    ok = stats.in_sample(dates, config.DESIGN, 6)
    assert not ok[list(dates).index("2018-12-24")]     # +6 trading days is 2019-01-01
    assert ok[list(dates).index("2018-12-20")]         # +6 is 12-31, still 2018
    assert not stats.in_sample(dates, config.HOLDOUT, 5)[list(dates).index("2018-12-31")]
    h = stats.in_sample(dates, config.HOLDOUT, 5)
    assert h[list(dates).index("2019-01-02")]          # lead date 01-09
    assert not h[-1] and not h[-5]                     # too close to the end of the data
    assert h[-6]
