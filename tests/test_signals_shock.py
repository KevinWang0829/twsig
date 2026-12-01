import numpy as np
import pandas as pd
import pytest

from twsig.signals import shock


def series(vals):
    idx = pd.Index(pd.bdate_range("2018-01-01", periods=len(vals)).strftime("%Y-%m-%d"), name="date")
    return pd.Series(np.asarray(vals, float), index=idx)


def test_rebound_day_definition():
    t = series([100.0] * 30 + [97, 94, 92, 92 * 1.005, 92 * 1.005 * 1.025, 92 * 1.005 * 1.025 * 1.03])
    tb = shock.table(t)
    assert tb.rebound_day.tolist() == [False] * 34 + [True, False]
    assert tb.stressed.iloc[32] and tb.dd20.iloc[32] == pytest.approx(-0.08)
    assert list(tb.columns) == ["ret", "dd20", "stressed", "rebound_day", "shock_alert", "above200"]


def _after_fall(rise_day_offset):
    """Fall to 93.75 -> 92 on day 30, +1.9% next day, flat, then +2.5% `rise_day_offset` days after the fall."""
    v = [100.0] * 30 + [92.0, 93.75] + [93.75] * 20
    v[30 + rise_day_offset] = v[29 + rise_day_offset] * 1.025
    for i in range(30 + rise_day_offset + 1, len(v)):
        v[i] = v[30 + rise_day_offset]
    return series(v)


def test_rebound_requires_stress_within_10_days():
    inside = shock.table(_after_fall(9))                  # dd20 touched -7% 9 days earlier: still stressed
    assert inside.rebound_day.iloc[39] and inside.rebound_day.sum() == 1
    outside = shock.table(_after_fall(11))                # 11 days after: no longer stressed
    assert not outside.stressed.iloc[41] and outside.rebound_day.sum() == 0


def _two_falls(gap, first=250, n=400):
    v = np.full(n, 100.0)
    v[first] = 92.0
    v[first + gap] = 92.0
    return shock.table(series(v))


def test_shock_alert_spacing():
    assert _two_falls(20).shock_alert.sum() == 1
    assert _two_falls(40).shock_alert.sum() == 1
    t = _two_falls(41)
    assert t.shock_alert.sum() == 2 and t.shock_alert.iloc[250] and t.shock_alert.iloc[291]


def test_shock_alert_not_in_first_200_days():
    t = _two_falls(70, first=150)                          # falls on days 150 and 220
    assert not t.shock_alert.iloc[150] and t.shock_alert.iloc[220] and t.shock_alert.sum() == 1


def test_above200():
    t = shock.table(series([100.0] * 200 + [101.0, 99.0]))
    assert t.above200.tolist() == [False] * 200 + [True, False]     # needs 200 closes; compares incl. today
