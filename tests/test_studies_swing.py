"""Swing trades (registrations/波段假設.md): synthetic trade mechanics, then the spike's numbers."""
import numpy as np
import pandas as pd
import pytest
import targets
from helpers import bars, bdays, cached_panel, make_db

from twsig import config
from twsig.config import FEE, TAX_ETF, TAX_STOCK
from twsig.panel import load_panel
from twsig.studies import swing

N = 370                       # signal on day 119 (first 120-day high), evaluation ends on day 369
DATES = bdays("2016-01-04", N)
SIG = 119


def panel(tmp_path, closes, opens=None, locked=(), index=None, name=None):
    index = np.full(N, 100.0) if index is None else index
    idx = [(d, config.TR_INDEX, float(v)) for d, v in zip(DATES, index)]
    return load_panel(make_db(tmp_path, px=bars("1101", DATES, closes, opens, locked), idx=idx, name=name))


def rising_after(day, total):
    """Index flat at 100 up to `day`, then rising linearly to 100 * total on the last day."""
    i = np.arange(N, dtype=float)
    return np.where(i <= day, 100.0, 100.0 + 100.0 * (total - 1) * (i - day) / (N - 1 - day))


# --- synthetic: trade mechanics ---------------------------------------------------------

def test_exit_sale_goes_to_index(tmp_path):
    # one stock: buy at 10, closes 10, 12, 10 (-16.7% from high -> T15 fires), next open 9.9, then 20
    # index: flat 100 until the sale day, then +10% by the end
    closes = [10.0] * 121 + [12.0, 10.0, 9.9] + [20.0] * (N - 124)
    P = panel(tmp_path, closes, index=rising_after(123, 1.10))
    T = swing.trades(P)
    assert len(T) == 1
    r = T.iloc[0]
    assert (r.date, r.code, r["sample"], r.year) == (DATES[SIG], "1101", "design", "2016")
    assert (r.x_T15, r.days_T15) == (1, 3)
    assert r.R_T15 == pytest.approx(9.9 / 10 * (1 - FEE) * (1 - FEE - TAX_STOCK) * (1 - FEE) * 1.10
                                    * (1 - FEE - TAX_ETF) - 1, abs=1e-12)
    assert r.R_hold == pytest.approx(20 / 10 * (1 - FEE) * (1 - FEE - TAX_STOCK) - 1, abs=1e-12)
    assert r.R_mkt == pytest.approx(1.10 * (1 - FEE) * (1 - FEE - TAX_ETF) - 1, abs=1e-12)
    assert r.after_T15 == pytest.approx(20 / 9.9 - 1, abs=1e-12)
    assert r.peak == pytest.approx(2 * (1 - FEE)) and r.keep_hold == pytest.approx(1.0)
    # the T25 line (9.0) is never reached: held to the end like buy-and-hold
    assert (r.x_T25, r.days_T25) == (0, N - 1 - (SIG + 1) + 1) and r.R_T25 == pytest.approx(r.R_hold)
    assert np.isnan(r.after_T25)
    assert list(T.columns) == swing.COLUMNS


def test_sale_proceeds_follow_the_given_index(tmp_path):
    closes = [10.0] * 121 + [12.0, 10.0, 9.9] + [20.0] * (N - 124)
    P = panel(tmp_path, closes, index=rising_after(123, 1.10))
    other = pd.Series(rising_after(123, 1.20), index=P.dates)
    r = swing.trades(P, index=other).iloc[0]
    assert r.R_T15 == pytest.approx(9.9 / 10 * (1 - FEE) * (1 - FEE - TAX_STOCK) * (1 - FEE) * 1.20
                                    * (1 - FEE - TAX_ETF) - 1, abs=1e-12)
    assert r.R_mkt == pytest.approx(1.20 * (1 - FEE) * (1 - FEE - TAX_ETF) - 1, abs=1e-12)


def test_locked_limit_down_defers_sale(tmp_path):
    # exit signal, next day locked limit-down (high == low), sold at the following open
    closes = [10.0] * 121 + [12.0, 10.0, 9.0, 8.8] + [8.8] * (N - 125)
    r = swing.trades(panel(tmp_path, closes, locked={123})).iloc[0]
    assert (r.x_T15, r.days_T15) == (1, 4)
    assert r.R_T15 == pytest.approx(8.8 / 10 * (1 - FEE) * (1 - FEE - TAX_STOCK) * (1 - FEE) * (1 - FEE - TAX_ETF) - 1,
                                    abs=1e-12)


def test_value_after_sale_is_on_the_index_for_drawdown(tmp_path):
    # after the sale the position is the index: an index fall of 30% shows in the T15 drawdown
    closes = [10.0] * 121 + [12.0, 10.0, 9.9] + [9.9] * (N - 124)
    index = np.where(np.arange(N) <= 123, 100.0, 70.0)
    r = swing.trades(panel(tmp_path, closes, index=index)).iloc[0]
    v_peak = 12 / 10 * (1 - FEE)
    v_low = 9.9 / 10 * (1 - FEE) * (1 - FEE - TAX_STOCK) * (1 - FEE) * 0.70
    assert r.D_T15 == pytest.approx(v_low / v_peak - 1, abs=1e-12)


def test_custom_samples_name_and_bound_the_trades(tmp_path):
    P = panel(tmp_path, CLOSES)
    T = swing.trades(P, samples={"otc": (DATES[SIG], DATES[-1])})
    assert list(T["sample"]) == ["otc"] and list(T.columns) == swing.COLUMNS
    # the whole 250-day window must lie inside: one day short at either end and there is no trade
    assert swing.trades(P, samples={"otc": (DATES[SIG], DATES[-2])}).empty
    assert swing.trades(P, samples={"otc": (DATES[SIG + 1], DATES[-1])}).empty
    default = swing.trades(P)
    pd.testing.assert_frame_equal(default, swing.trades(P, samples={"design": config.DESIGN,
                                                                    "holdout": config.HOLDOUT}))
    assert list(default["sample"]) == ["design"]


def _locked_run(n_locked):
    closes = [10.0] * 120 + [10.0 * 1.1 ** k for k in range(1, n_locked + 1)]
    opens = list(closes)
    if n_locked < 6:
        opens.append(16.5)
        closes.append(17.0)
    closes += [closes[-1]] * (N - len(closes))
    opens += closes[len(opens):]
    return closes, opens, set(range(120, 120 + n_locked))


def test_entry_waits_up_to_six_days(tmp_path):
    closes, opens, locked = _locked_run(5)          # days 1-5 locked limit-up, bought at the 6th open
    r = swing.trades(panel(tmp_path, closes, opens, locked, name="a.db")).iloc[0]
    assert r.R_hold == pytest.approx(17.0 / 16.5 * (1 - FEE) * (1 - FEE - TAX_STOCK) - 1, abs=1e-12)
    closes, opens, locked = _locked_run(6)          # six locked days: no trade
    T = swing.trades(panel(tmp_path, closes, opens, locked, name="b.db"))
    assert T.empty and list(T.columns) == swing.COLUMNS


# --- seed: the spike's numbers on data/tw.db cut at SPIKE_ASOF ---------------------------

MEAN_TOL = 1e-4


@pytest.fixture(scope="module")
def S():
    P = cached_panel(config.TWSE_DB, asof=config.SPIKE_ASOF)
    return swing.summary(swing.trades(P))


by_sample = pytest.mark.parametrize("s", ["design", "holdout"])


@pytest.mark.seed
@pytest.mark.skipif(not config.TWSE_DB.exists(), reason="data/tw.db missing")
class TestReproduceSpike:
    @by_sample
    def test_counts_and_means(self, S, s):
        r, t = S[s], targets.SWING[s]
        assert r["n"] == t["n"] and r["W1_hold_minus_mkt"]["n"] == t["n"]
        assert r["W1_hold_minus_mkt"]["mean"] == pytest.approx(t["w1"], abs=MEAN_TOL)
        for k in ("R_hold", "R_mkt", "D_hold", "D_mkt"):
            assert r["mean"][k] == pytest.approx(t[k], abs=MEAN_TOL), k
        assert r["share_hold_beats_mkt"] == pytest.approx(t["beats"], abs=MEAN_TOL)
        assert r["W2_revhigh_vs_not"]["diff"] == pytest.approx(t["w2"], abs=MEAN_TOL)

    @by_sample
    def test_exit_rules(self, S, s):
        for v in ("T15", "T25", "MA60"):
            e, (dR, red) = S[s]["exits"][v], targets.SWING[s][v]
            assert e["dR_vs_hold"]["mean"] == pytest.approx(dR, abs=MEAN_TOL), v
            assert e["D_reduction"] == pytest.approx(red, abs=MEAN_TOL), v

    def test_default_samples_are_design_and_holdout(self):
        P = cached_panel(config.TWSE_DB, asof=config.SPIKE_ASOF)
        pd.testing.assert_frame_equal(swing.trades(P), swing.trades(
            P, samples={"design": config.DESIGN, "holdout": config.HOLDOUT}))

    def test_verdicts(self, S):
        t = targets.SWING_VERDICTS
        assert (S["W1_verdict"], S["W2_verdict"], S["W3_selected"], S["W3_verdict"]) == \
            (t["W1"], t["W2"], t["W3_selected"], t["W3"])


# --- F11: an index without values on the trade dates is refused ---------------------------
CLOSES = [10.0] * 121 + [12.0, 10.0, 9.9] + [20.0] * (N - 124)


def test_index_keyed_differently_raises(tmp_path):
    P = panel(tmp_path, CLOSES)
    with pytest.raises(ValueError, match="index"):
        swing.trades(P, index=pd.Series(np.full(N, 100.0)))          # keyed 0..N-1, not by date


def test_index_starting_after_the_signal_raises(tmp_path):
    P = panel(tmp_path, CLOSES)
    with pytest.raises(ValueError, match=DATES[SIG]):
        swing.trades(P, index=pd.Series(100.0, index=P.dates[SIG + 1:]))
    assert len(swing.trades(P, index=pd.Series(100.0, index=P.dates[SIG:]))) == 1    # from the signal day: fine


def test_index_with_a_gap_on_a_trade_date_raises(tmp_path):
    P = panel(tmp_path, CLOSES)
    with pytest.raises(ValueError, match=DATES[SIG + 100]):
        swing.trades(P, index=pd.Series(100.0, index=P.dates).drop(DATES[SIG + 100]))


def test_swing_ma_days_is_the_registered_one():
    from twsig.backtest import spec
    from twsig.studies import swing as sw
    assert not hasattr(sw, "MA_DAYS")          # the swing study uses exitline.ma60, i.e. spec.MA_DAYS
    assert spec.MA_DAYS == 60
