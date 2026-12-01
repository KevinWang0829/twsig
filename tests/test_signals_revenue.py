from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from twsig.signals import revenue


def rev_rows(code, start_k, values):
    return [(code, (start_k + i) // 12, (start_k + i) % 12 + 1, v) for i, v in enumerate(values)]


def frame(rows):
    return pd.DataFrame(rows, columns=["code", "ryear", "rmonth", "revenue"])


def test_published_k():
    assert revenue.published_k("2026-11-11") == 2026 * 12 + 9      # October revenue
    assert revenue.published_k("2026-11-10") == 2026 * 12 + 8      # September revenue
    assert revenue.published_k("2026-01-05") == 2025 * 12 + 10     # November revenue


def test_ratio_table():
    k0 = 2020 * 12
    rows = (rev_rows("A", k0, [100] * 12 + [120, 90])
            + rev_rows("B", k0 + 1, [100] * 11 + [150])          # only 11 prior months at the last month
            + rev_rows("C", k0, [0] * 12 + [5]))                 # prior max 0
    t = revenue.ratio_table(frame(rows))
    assert t.index.tolist() == list(range(k0, k0 + 14))
    assert t.loc[k0 + 12, "A"] == pytest.approx(1.2)
    assert t.loc[k0 + 13, "A"] == pytest.approx(0.75)            # prior max is now 120
    assert t.loc[:k0 + 11, "A"].isna().all()
    assert np.isnan(t.loc[k0 + 12, "B"])
    assert np.isnan(t.loc[k0 + 12, "C"])


def test_ratio_table_gap_month_is_nan_row_kept():
    k0 = 2020 * 12
    rows = rev_rows("A", k0, [100] * 12 + [120]) + rev_rows("A", k0 + 14, [130])
    t = revenue.ratio_table(frame(rows))
    assert k0 + 13 in t.index and np.isnan(t.loc[k0 + 13, "A"])
    assert np.isnan(t.loc[k0 + 14, "A"])                         # the gap month sits in the prior 12


def test_ratio_asof_switches_on_day_11():
    k0 = 2025 * 12
    rows = rev_rows("A", k0, [100] * 12 + [120, 90])             # Jan..Dec 2025, Jan 2026 = 1.2, Feb = 0.75
    dates = pd.Index(["2026-02-10", "2026-02-11", "2026-03-10", "2026-03-11"], name="date")
    adj = pd.DataFrame({"A": 1.0, "Z": np.nan}, index=dates)
    P = SimpleNamespace(dates=dates, codes=pd.Index(["A", "Z"]), rev=frame(rows), adj=adj)
    out = revenue.ratio_asof(P)
    assert np.isnan(out.loc["2026-02-10", "A"])                  # December revenue: no 12 prior months
    assert out.loc["2026-02-11", "A"] == pytest.approx(1.2)      # January revenue is public from Feb 11
    assert out.loc["2026-03-10", "A"] == pytest.approx(1.2)
    assert out.loc["2026-03-11", "A"] == pytest.approx(0.75)
    assert out["Z"].isna().all()
    assert out.index.equals(dates) and list(out.columns) == ["A", "Z"]


def test_ratio_asof_empty_before_first_trade():
    k0 = 2025 * 12
    dates = pd.Index(["2026-02-11", "2026-02-12"], name="date")
    adj = pd.DataFrame({"A": [np.nan, 1.0]}, index=dates)
    P = SimpleNamespace(dates=dates, codes=pd.Index(["A"]), rev=frame(rev_rows("A", k0, [100] * 12 + [120])), adj=adj)
    assert np.isnan(revenue.ratio_asof(P).loc["2026-02-11", "A"])
    assert revenue.ratio_asof(P).loc["2026-02-12", "A"] == pytest.approx(1.2)
