import numpy as np
import pytest

from twsig.signals import exitline


def test_trailing_line():
    c = np.array([1.0, 1.2, 1.1, 1.02, 1.0])
    assert exitline.trailing_line(c, 0.15) == pytest.approx([0.85, 1.02, 1.02, 1.02, 1.02])
    f = exitline.exit_flags(c, np.array([np.nan, 1.0, 1.15, 1.0, 1.0]))
    assert f["T15"].tolist() == [False, False, False, True, True]
    assert f["T25"].tolist() == [False] * 5
    assert f["MA60"].tolist() == [False, False, True, False, False]


def test_line_never_falls_and_keys():
    c = np.array([5.0, 7.0, 3.0, 9.0, 1.0])
    line = exitline.trailing_line(c, 0.25)
    assert (np.diff(line) >= 0).all()
    f = exitline.exit_flags(c, np.full(5, np.nan))
    assert set(f) == {"T15", "T25", "MA60"} and not f["MA60"].any()
    assert f["T25"].tolist() == [False, False, True, False, True]


def test_ma60_hi60_rebuy_ok_on_a_series():
    import pandas as pd
    adj = pd.Series(np.r_[np.full(59, 10.0), 11.0, 10.5, 12.0])
    univ = pd.Series([True] * 61 + [False])
    assert exitline.ma60(adj).isna().sum() == 59 and exitline.ma60(adj).iloc[59] == (59 * 10 + 11) / 60
    assert exitline.hi60(adj).iloc[60] == 11.0
    ok = exitline.rebuy_ok(univ, adj)
    assert list(ok.iloc[58:]) == [False, True, False, False]   # 59: high and above the mean; 60: below the high; 61: out of range
