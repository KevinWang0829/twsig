import numpy as np
import pandas as pd
import pytest
from helpers import bdays

from twsig.signals import trend


def flat_with_drop(n=400, drop_at=260):
    dates = bdays("2005-01-03", n)
    tr = pd.Series(100.0, index=dates)
    month = dates[drop_at][:7]
    last = [d for d in dates if d[:7] == month][-1]
    tr[last] = 80.0
    return tr, month, last


def test_trend_uses_previous_month_end_only():
    tr, month, last = flat_with_drop()
    s = trend.state(tr)
    nxt = [d for d in tr.index if d > last][:1]
    in_m = [d for d in tr.index if d[:7] == month]
    in_next = [d for d in tr.index if d[:7] == nxt[0][:7]]
    assert not s[in_m].any()                    # the drop on the last day does not show in its own month
    assert s[in_next].all()                     # every day of the following month is in cash
    assert not s[[d for d in tr.index if d[:7] < month]].any()


def test_trend_back_above_average_at_month_end_means_hold():
    tr, month, last = flat_with_drop()
    after = [d for d in tr.index if d > last]
    tr[after] = 120.0                           # next month ends well above its 200-day mean
    s = trend.state(tr)
    months = sorted({d[:7] for d in after})
    assert s[[d for d in after if d[:7] == months[1]]].eq(False).all()


def test_trend_no_lookahead():
    tr, month, last = flat_with_drop()
    rng = np.random.default_rng(1)
    tr = tr * (1 + rng.normal(0, 0.01, len(tr))).cumprod()
    full = trend.state(tr)
    ends = [d for i, d in enumerate(tr.index[:-1]) if tr.index[i + 1][:7] != d[:7]]
    for k in [215, 230, 259, 260, 261, 399] + [tr.index.get_loc(e) + 1 for e in ends[-3:]]:
        assert trend.state(tr.iloc[:k]).equals(full.iloc[:k])


def test_trend_false_until_200_values():
    dates = bdays("2005-01-03", 260)
    tr = pd.Series(np.linspace(200, 100, 260), index=dates)     # always below its mean
    s = trend.state(tr)
    first_ok = dates[199]                                       # 200th value
    allowed = [d for d in dates if d[:7] > first_ok[:7]]
    assert not s[[d for d in dates if d[:7] <= first_ok[:7]]].any()
    assert s[allowed].all()
    # the first month end with a full average is the one that counts, not an earlier one
    assert not s[[d for d in dates if d[:7] == first_ok[:7]]].any()


def test_trend_missing_previous_month_is_false():
    dates = bdays("2005-01-03", 300)
    tr = pd.Series(np.linspace(200, 100, 300), index=dates)
    gap_month = dates[250][:7]
    tr = tr[[d for d in dates if d[:7] != gap_month]]           # a month with no index at all
    s = trend.state(tr)
    nxt = [d for d in tr.index if d[:7] > gap_month][0][:7]
    assert not s[[d for d in tr.index if d[:7] == nxt]].any()


def test_trend_rejects_unsorted_index():
    tr = pd.Series([1.0, 2.0, 3.0], index=["2005-01-05", "2005-01-03", "2005-01-04"])
    with pytest.raises(ValueError, match="sorted"):
        trend.state(tr)
