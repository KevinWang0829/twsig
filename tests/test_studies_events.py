"""Registered event studies H1-H3: synthetic checks of the study-only logic, then the spike's numbers."""
import numpy as np
import pandas as pd
import pytest
import targets
from helpers import cached_panel

from twsig import config
from twsig.studies import events


# --- synthetic: logic that lives only in studies/events.py -------------------------------

def test_month_key():
    d = pd.Series(["2019-01-02", "2019-01-31", "2019-02-01"])
    assert list(events.month_key(d)) == ["2019-01", "2019-01", "2019-02"]


def test_extreme_groups_top_and_bottom_fifth():
    x = pd.Series(np.arange(1.0, 11.0), index=list("abcdefghij"))
    g = events.extreme_groups(x, 0.2)
    # quantile(0.2) = 2.8, quantile(0.8) = 8.2: a,b low; i,j high; ties at the cut belong to the group
    assert g.to_dict() == {"i": 1.0, "j": 1.0, "a": 0.0, "b": 0.0}
    t = pd.Series([1.0, 1.0, 1.0, 1.0, 5.0, 9.0, 9.0, 9.0, 9.0, 9.0])
    gt = events.extreme_groups(t, 0.2)
    assert (gt == 1.0).sum() == 5 and (gt == 0.0).sum() == 4


def test_tercile_groups():
    s = pd.Series([0.1, 0.3, 0.5, 0.7, 0.9, np.nan])
    d = events.tercile_groups(s, (0.3, 0.7))
    np.testing.assert_array_equal(d, [0.0, 0.0, np.nan, 1.0, 1.0, np.nan])


def test_eligible_needs_whole_window_inside_sample():
    dates = pd.Index(["2018-12-26", "2018-12-27", "2018-12-28", "2019-01-02", "2019-01-03"])
    ev = pd.Series(["2018-12-26", "2018-12-27", "2019-01-02", "2018-12-26"])
    ok = events.eligible(dates, ev, ("2018-12-27", "2019-01-02"), lead=1)
    # 12-26 is before the start; 12-27 + 1 day = 12-28 inside; 01-02 + 1 day = 01-03 outside
    np.testing.assert_array_equal(ok, [False, True, False, False])


def test_forward_min_return():
    adj = pd.DataFrame({"a": [10.0, 12.0, 6.0, 9.0, 11.0]})
    f = events.forward_min_return(adj, 2)
    # min of the next 2 closes over today's close
    np.testing.assert_allclose(f["a"].values[:3], [6 / 10 - 1, 6 / 12 - 1, 9 / 6 - 1])
    assert f["a"].iloc[3] == pytest.approx(11 / 9 - 1) and np.isnan(f["a"].iloc[4])


# --- seed: the spike's numbers on data/tw.db cut at SPIKE_ASOF ---------------------------

SAMPLES = {"design": config.DESIGN, "holdout": config.HOLDOUT}
MEAN_TOL, T_TOL = 1e-4, 0.01


@pytest.fixture(scope="module")
def R():
    P = cached_panel(config.TWSE_DB, asof=config.SPIKE_ASOF)
    out = {"h1": {s: events.h1(P, SAMPLES[s]) for s in SAMPLES},
           "h3": {s: events.h3(P, SAMPLES[s]) for s in SAMPLES}}
    d, ref = events.h2(P, config.DESIGN)
    h, ref2 = events.h2(P, config.HOLDOUT, ref)
    out["h2"] = {"design": d, "holdout": h}
    out["h2_ref"] = (ref, ref2)
    return out


by_sample = pytest.mark.parametrize("s", list(SAMPLES))


@pytest.mark.seed
@pytest.mark.skipif(not config.TWSE_DB.exists(), reason="data/tw.db missing")
class TestReproduceSpike:
    @by_sample
    def test_h1(self, R, s):
        r, t = R["h1"][s]["ex60"], targets.H1[s]
        assert (r["n1"], r["n0"], r["clusters"]) == (t["n1"], t["n0"], t["clusters"])
        assert R["h1"][s]["months"] == t["clusters"]
        assert r["diff"] == pytest.approx(t["diff"], abs=MEAN_TOL)
        assert r["t"] == pytest.approx(t["t"], abs=T_TOL)

    @by_sample
    def test_h2(self, R, s):
        r, t = R["h2"][s], targets.H2[s]
        assert r["n_events"] == t["n_events"]
        assert r["ex60"]["diff"] == pytest.approx(t["ex60"], abs=MEAN_TOL)
        assert r["crash30"]["m1"] == pytest.approx(t["crash_m1"], abs=MEAN_TOL)
        assert r["crash30"]["m0"] == pytest.approx(t["crash_m0"], abs=MEAN_TOL)
        assert r["all_events_crash_rate"] == pytest.approx(t["crash_all"], abs=MEAN_TOL)

    def test_h2_holdout_reuses_design_ref(self, R):
        ref, ref2 = R["h2_ref"]
        assert ref2 is ref

    @by_sample
    def test_h3(self, R, s):
        r, t = R["h3"][s], targets.H3[s]
        assert (r["n_events"], r["n_classified"]) == (t["n_events"], t["n_classified"])
        for k in ("ex60", "ex120"):
            assert (r[k]["n1"], r[k]["n0"]) == (t["n1"], t["n0"])
            assert r[k]["diff"] == pytest.approx(t[k], abs=MEAN_TOL)
