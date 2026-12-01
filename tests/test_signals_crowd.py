from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from twsig.signals import crowd


def wide(cols, n=300, start="2020-01-01"):
    idx = pd.Index(pd.bdate_range(start, periods=n).strftime("%Y-%m-%d"), name="date")
    return pd.DataFrame(cols, index=idx)


def test_score_percentile_average():
    ref = {"lu20": np.array([0., 1, 2, 3]), "mchg": np.array([0., 1, 2, 3]), "dts": np.array([0., 1, 2, 3])}
    v = pd.DataFrame({"lu20": [3.0, 0.0], "mchg": [1.0, np.nan], "dts": [np.nan, np.nan]})
    assert crowd.score(v, ref).tolist() == [pytest.approx((1.0 + 0.5) / 2), pytest.approx(0.25)]


def test_score_all_missing_is_nan_and_keeps_index():
    ref = {c: np.array([0., 1]) for c in ("lu20", "mchg", "dts")}
    v = pd.DataFrame({c: [np.nan] for c in ref}, index=[7])
    s = crowd.score(v, ref)
    assert s.index.tolist() == [7] and np.isnan(s.iloc[0])


def test_runup_event_once_per_60_days():
    n = 300
    price = np.full(n, 100.0)
    price[100:] = np.linspace(100, 160, 60).tolist() + [160.0] * (n - 160)    # +60% over 60 days
    adj = wide({"1101": price, "2330": np.full(n, 100.0)})
    P = SimpleNamespace(adj=adj, univ=wide({"1101": np.ones(n, bool), "2330": np.ones(n, bool)}))
    ev = crowd.runup_events(P)
    assert ev["2330"].sum() == 0
    hit = np.flatnonzero(ev["1101"].values)
    assert len(hit) == 1
    assert price[hit[0]] / price[hit[0] - 60] - 1 >= 0.5 and hit[0] < 160
    assert (ev["1101"].dtype == bool)


def test_runup_event_requires_universe_and_new_high():
    n = 200
    price = np.full(n, 100.0)
    price[100:] = 160.0                                         # jump on day 100, then flat
    adj = wide({"1101": price}, n)
    out = pd.DataFrame({"1101": np.zeros(n, bool)}, index=adj.index)
    P = SimpleNamespace(adj=adj, univ=out)                      # never in the universe
    assert not crowd.runup_events(P).values.any()
    P = SimpleNamespace(adj=adj, univ=out | True)
    ev = crowd.runup_events(P)["1101"].values
    assert ev[100] and ev.sum() == 1                            # the next flat days are still +60% but within 60 days


def test_components_definitions():
    n = 40
    vol = wide({"a": np.full(n, 2000.0)}, n)
    lu = pd.DataFrame({"a": [i in (3, 25) for i in range(n)]}, index=vol.index)
    mbal = wide({"a": np.arange(n) * 10.0 + 100}, n)
    dtv = wide({"a": np.full(n, 500.0)}, n)
    P = SimpleNamespace(vol=vol, lu=lu, mbal=mbal, dtv=dtv)
    c = crowd.components(P)
    assert set(c) == {"lu20", "mchg", "dts"}
    assert c["lu20"]["a"].iloc[10] == 1 and c["lu20"]["a"].iloc[26] == 1 and c["lu20"]["a"].iloc[24] == 0
    assert c["mchg"]["a"].iloc[30] == pytest.approx(200.0 / 2.0)    # +200 shares over 20 days, 2 lots/day
    assert np.isnan(c["mchg"]["a"].iloc[10])
    assert c["dts"]["a"].iloc[30] == pytest.approx(0.25)
    assert np.isnan(c["dts"]["a"].iloc[5])
