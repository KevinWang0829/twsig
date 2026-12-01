"""Two descriptive statistics (spec appendix): synthetic checks, then the earlier one-off numbers."""
import sqlite3

import numpy as np
import pandas as pd
import pytest
import targets
from helpers import bars, bdays, cached_panel, make_db

from twsig import config
from twsig.panel import load_panel
from twsig.studies import descriptive


def test_shock_lengths():
    n = 400
    v = np.full(n, 100.0)
    v[250] = 92.0                                  # trigger: -8% from the 20-day high
    v[251:261] = np.linspace(91.3, 85.0, 10)       # lowest close 85 on day 260
    v[261:] = 95.0
    v[380] = 88.0                                  # a second trigger with fewer than 60 days left
    v[150] = 90.0                                  # inside the 200-day warm-up
    tr = pd.Series(v, index=bdays("2006-01-02", n))
    t = descriptive.shock_lengths(tr)
    assert list(t.index) == [tr.index[250]]
    r = t.iloc[0]
    assert r.days_to_low == 10
    assert r.fall == pytest.approx(85 / 92 - 1)
    assert bool(r.higher_60) and not bool(r.above200)


def test_doubling(tmp_path):
    dates = bdays("2009-11-12", 300)
    t = dates.index("2009-12-11")                  # first trading day on or after the 11th
    dates = dates[: t + 251]
    n = len(dates)

    def path(final):                               # flat at 20 to t+1, then geometric to 20 * final
        c = np.full(n, 20.0)
        c[t + 1:] = 20.0 * final ** (np.arange(n - t - 1) / (n - t - 2))
        return list(c)

    rows = bars("1101", dates, path(2.5)) + bars("1102", dates, path(1.5)) + bars("1103", dates, path(1.2), val=1e6)
    idx = [(d, config.TR_INDEX, 100.0 * (1.6 if i == n - 1 else 1.0)) for i, d in enumerate(dates)]
    P = load_panel(make_db(tmp_path, px=rows, idx=idx))
    d = descriptive.doubling(P)
    # one observation day (2009-11-12 has no 20-day traded value yet); 1103 is outside the universe
    assert d.loc["2007-2017", "n"] == 2
    assert d.loc["2007-2017", "doubled"] == 0.5        # 1101 +150% doubled, 1102 +50% did not
    assert d.loc["2007-2017", "beats"] == 0.5          # the index gained 60%
    assert d.loc["2019-2025", "n"] == 0


# --- seed: the earlier one-off numbers, on data/tw.db cut at SPIKE_ASOF ------------------

@pytest.fixture(scope="module")
def P():
    return cached_panel(config.TWSE_DB, asof=config.SPIKE_ASOF)


@pytest.mark.seed
@pytest.mark.skipif(not config.TWSE_DB.exists(), reason="data/tw.db missing")
class TestReproduceOneOff:
    def test_shock_lengths(self):
        # test of record for SHOCK: the full index history in the database, from 2005-01-03
        con = sqlite3.connect(config.TWSE_DB.resolve().as_uri() + "?mode=ro", uri=True)
        try:
            rows = con.execute("SELECT date, close FROM idx WHERE name=? AND date<=? ORDER BY date",
                               (config.TR_INDEX, config.SPIKE_ASOF)).fetchall()
        finally:
            con.close()
        tr = pd.Series([c for _, c in rows], index=[d for d, _ in rows], dtype=float)
        assert tr.index[0] == "2005-01-03"
        t, x = descriptive.shock_lengths(tr), targets.SHOCK
        assert len(t) == x["n"]
        assert t.days_to_low.median() == x["median_days_to_low"]
        assert t.higher_60.mean() == pytest.approx(x["share_higher_60"], abs=0.01)
        assert (int(t.above200.sum()), int((~t.above200).sum())) == (x["n_above200"], x["n_below200"])

    def test_shock_lengths_on_panel_index_from_2006(self, P):
        # the stock panel's index starts 2006-01-02, so the 200-day warm-up drops two early triggers
        assert P.dates[0] == "2006-01-02"
        t, x = descriptive.shock_lengths(P.idx[config.TR_INDEX]), targets.SHOCK_FROM_2006
        assert len(t) == x["n"]
        assert t.higher_60.mean() == pytest.approx(x["share_higher_60"], abs=0.01)
        assert (int(t.above200.sum()), int((~t.above200).sum())) == (x["n_above200"], x["n_below200"])

    def test_doubling(self, P):
        d = descriptive.doubling(P)
        for period, x in targets.DOUBLING.items():
            assert d.loc[period, "doubled"] == pytest.approx(x["doubled"], abs=0.005), period
            assert d.loc[period, "beats"] == pytest.approx(x["beats"], abs=0.005), period
