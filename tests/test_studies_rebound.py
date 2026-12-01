"""Rebound days (registrations/餘波假設.md, 餘波二 and 三甲): synthetic checks, then the spike's numbers."""
import numpy as np
import pytest
import targets
from helpers import bars, bdays, cached_panel, make_db

from twsig import config
from twsig.panel import load_panel
from twsig.signals import shock
from twsig.studies import rebound

N = 60
DATES = bdays("2010-01-04", N)
DAY = 31                                   # the rebound day
SAMPLE = ("2010-01-01", "2010-12-31")


def index_rows(false_start=False):
    """Index at 100, falls to 92 on day 30 (-8% from the 20-day high), +2.5% on day 31, then flat
    (or, with false_start, below 92 on day 40)."""
    v = np.full(N, 100.0)
    v[30] = 92.0
    v[31:] = 92.0 * 1.025
    if false_start:
        v[40:] = 91.0
    return [(d, config.TR_INDEX, float(x)) for d, x in zip(DATES, v)]


def stock_rows(codes_up, codes_flat):
    """Flat at 20; codes_up close limit-up on DAY (+7%, not locked) and gain 5% over the next 5 days."""
    rows = []
    for c in codes_up:
        closes = [20.0] * DAY + [21.4] + [21.4 * (1 + 0.01 * k) for k in range(1, N - DAY)]
        opens = list(closes)
        opens[DAY] = 20.0                   # opened flat, closed at the limit: high != low
        opens[DAY + 1] = 21.4
        rows += bars(c, DATES, closes, opens)
    for c in codes_flat:
        rows += bars(c, DATES, [20.0] * N)
    return rows


UP = [f"110{i}" for i in range(1, 7)]
FLAT = [f"120{i}" for i in range(1, 7)]


def test_rebound_days_from_index_and_stocks_from_own_panel(tmp_path):
    P = load_panel(make_db(tmp_path, px=stock_rows(UP, FLAT), idx=index_rows()))
    r = rebound.run(P, SAMPLE)
    assert r["n_days"] == 1 and r["false_start_share"] == 0.0
    lu = r["limit_up"]
    assert (lu["n1"], lu["n0"], lu["clusters"]) == (6, 6, 1)
    # bought at the next open 21.4, close 5 days later 21.4 * 1.05; the others stay flat
    assert lu["diff"] == pytest.approx(0.05, abs=1e-9)


def test_false_start(tmp_path):
    P = load_panel(make_db(tmp_path, px=stock_rows(UP, FLAT), idx=index_rows(false_start=True)))
    assert rebound.run(P, SAMPLE)["false_start_share"] == 1.0


def test_day_needs_20_days_inside_sample(tmp_path):
    P = load_panel(make_db(tmp_path, px=stock_rows(UP, FLAT), idx=index_rows()))
    r = rebound.run(P, ("2010-01-01", DATES[DAY + 19]))
    assert r["n_days"] == 0 and np.isnan(r["false_start_share"]) and r["limit_up"]["n1"] == 0
    assert rebound.run(P, ("2010-01-01", DATES[DAY + 20]))["n_days"] == 1


def test_stock_panel_supplies_the_stocks(tmp_path):
    # P has the index and one flat stock; the stocks come from a separate panel without an index
    P = load_panel(make_db(tmp_path, px=bars("2330", DATES, [50.0] * N), idx=index_rows(), name="p.db"))
    S = load_panel(make_db(tmp_path, px=stock_rows(UP, FLAT), name="s.db"))
    assert rebound.run(P, SAMPLE)["limit_up"]["n1"] == 0
    r = rebound.run(P, SAMPLE, stock_panel=S)
    assert r["n_days"] == 1
    assert (r["limit_up"]["n1"], r["limit_up"]["n0"]) == (6, 6)
    assert r["limit_up"]["diff"] == pytest.approx(0.05, abs=1e-9)
    assert r["n_days_used"] == 1


def test_rebound_days_missing_from_the_stock_panel_are_not_used(tmp_path):
    P = load_panel(make_db(tmp_path, px=bars("2330", DATES, [50.0] * N), idx=index_rows(), name="p.db"))
    S = load_panel(make_db(tmp_path, px=[r for r in stock_rows(UP, FLAT) if r[0] != DATES[DAY]], name="s.db"))
    r = rebound.run(P, SAMPLE, stock_panel=S)
    assert (r["n_days"], r["n_days_used"], r["limit_up"]["n1"]) == (1, 0, 0)


# --- seed: the spike's numbers on data/tw.db cut at SPIKE_ASOF ---------------------------

SAMPLES = {"design": config.DESIGN, "holdout": config.HOLDOUT}
MEAN_TOL, T_TOL = 1e-4, 0.01


@pytest.fixture(scope="module")
def P():
    return cached_panel(config.TWSE_DB, asof=config.SPIKE_ASOF)


@pytest.fixture(scope="module")
def R(P):
    return {s: rebound.run(P, SAMPLES[s]) for s in SAMPLES}


@pytest.mark.seed
@pytest.mark.skipif(not config.TWSE_DB.exists(), reason="data/tw.db missing")
class TestReproduceSpike:
    @pytest.mark.parametrize("s", list(SAMPLES))
    def test_rebound(self, R, s):
        r, t = R[s], targets.REBOUND[s]
        assert r["n_days"] == t["n_days"]
        assert r["false_start_share"] == pytest.approx(t["false_start"], abs=MEAN_TOL)
        lu = r["limit_up"]
        assert (lu["n1"], lu["n0"], lu["clusters"]) == (t["n1"], t["n0"], t["n_days"])
        assert lu["diff"] == pytest.approx(t["diff"], abs=MEAN_TOL)
        assert lu["t"] == pytest.approx(t["t"], abs=T_TOL)

    def test_last_rebound_day(self, P):
        days = shock.table(P.idx[config.TR_INDEX]).rebound_day
        assert days[days].index[-1] == targets.REBOUND_LAST_DAY
