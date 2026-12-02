"""Timing trade harness: the 60-day-mean base reproduces the swing trades; rule variants on synthetic paths."""
import numpy as np
import pandas as pd
import pytest
from helpers import bars, bdays, make_db

from twsig import config
from twsig.config import FEE, TAX_ETF, TAX_STOCK
from twsig.panel import load_panel
from twsig.studies import swing
from twsig.timing import settings, trades

N = 370                       # signal on day 119 (first 120-day high), evaluation ends on day 369
DATES = bdays("2016-01-04", N)
SIG, E0 = 119, 120            # signal day; the base buys at the next open
SAMPLES = {"design": config.DESIGN}
CB, CS, MB, MS = FEE, FEE + TAX_STOCK, FEE, FEE + TAX_ETF


def panel(tmp_path, closes, opens=None, locked=(), index=None):
    index = np.full(N, 100.0) if index is None else index
    idx = [(d, config.TR_INDEX, float(v)) for d, v in zip(DATES, index)]
    return load_panel(make_db(tmp_path, px=bars("1101", DATES, closes, opens, locked), idx=idx))


def rising_after(day, total):
    i = np.arange(N, dtype=float)
    return np.where(i <= day, 100.0, 100.0 + 100.0 * (total - 1) * (i - day) / (N - 1 - day))


def run(P, rule):
    return trades.compare(P, P.idx[config.TR_INDEX], rule, SAMPLES)


def flags(P, days=()):
    a = np.zeros(P.adj.shape, bool)
    a[list(days), 0] = True
    return a


def rising(n):
    return list(10.0 + 0.01 * np.arange(1, n + 1))


# --- the base reproduces swing's MA60 exit ----------------------------------------------

SCENARIOS = {
    # steady rise: the close never falls below the 60-day mean
    "no_exit": dict(closes=[10.0] * 121 + rising(N - 121)),
    # rise to 12, fall to 9: below the mean, sold at the next open, money in a rising index
    "exit_to_index": dict(closes=[10.0] * 121 + [11.0, 12.0, 12.0, 9.0] + [9.0] * (N - 125),
                          index=rising_after(124, 1.10)),
    # the first open after the exit close is locked limit-down: sold the day after
    "locked_sale": dict(closes=[10.0] * 121 + [11.0, 12.0, 12.0, 10.0, 9.0, 8.8] + [8.8] * (N - 127),
                        locked={125}),
    # the exit fires only on the last close of the window: nothing to sell into, held to the end
    "tail_exit": dict(closes=[10.0] * 121 + rising(N - 122) + [9.0]),
}


@pytest.mark.parametrize("name", list(SCENARIOS))
def test_base_rule_reproduces_swing_ma60(tmp_path, name):
    P = panel(tmp_path, **SCENARIOS[name])
    T = swing.trades(P, samples=SAMPLES)
    C = run(P, trades.base_rule(P))
    assert len(T) == 1 and len(C) == 1
    assert list(C.columns) == trades.COLUMNS
    for k in ("date", "code", "sample", "year", "R_mkt", "D_mkt"):
        assert list(C[k]) == list(T[k]), k
    for k in ("R", "D", "x", "days"):
        assert list(C[f"{k}_base"]) == list(T[f"{k}_MA60"]), k
        assert list(C[f"{k}_v"]) == list(T[f"{k}_MA60"]), k          # the base rule as the variant
    assert bool(C.entered_v.iloc[0])
    expect_exit = {"no_exit": 0, "exit_to_index": 1, "locked_sale": 1, "tail_exit": 0}[name]
    assert C.x_base.iloc[0] == expect_exit


def test_locked_sale_days_and_tail_hold_length(tmp_path):
    P = panel(tmp_path, **SCENARIOS["locked_sale"])
    r = run(P, trades.base_rule(P)).iloc[0]
    assert r.days_base == 126 - E0                       # exit close 124 (10 < mean), 125 locked, sold 126


# --- rule variants --------------------------------------------------------------------------

def test_floor_sells_after_the_drop_from_the_high(tmp_path):
    # path 1.2 then 1.03 (above 1.2 * 0.85 = 1.02), then 1.01 (below): sold at the next open 10.0
    closes = [10.0] * 121 + [12.0, 10.3, 10.1, 10.0] + [10.0] * (N - 125)
    P = panel(tmp_path, closes)
    r = run(P, trades.Rule(exit=flags(P), floor=0.15)).iloc[0]
    assert (r.x_v, r.days_v, bool(r.entered_v)) == (1, 124 - E0, True)
    assert r.R_v == pytest.approx(10.0 / 10 * (1 - CB) * (1 - CS) * (1 - MB) * (1 - MS) - 1, abs=1e-12)
    assert r.D_v == pytest.approx((1 - CS) * (1 - MB) / 1.2 - 1, abs=1e-12)
    # without the floor the same exit-free rule holds to the end
    h = run(P, trades.Rule(exit=flags(P))).iloc[0]
    assert (h.x_v, h.days_v) == (0, N - E0)
    # the exit and the floor together: whichever fires first starts the sale
    both = run(P, trades.Rule(exit=flags(P, [122]), floor=0.15)).iloc[0]
    assert both.days_v == 123 - E0


def test_skipped_trade_earns_the_market(tmp_path):
    P = panel(tmp_path, SCENARIOS["exit_to_index"]["closes"], index=rising_after(124, 1.10))
    skip = flags(P, [SIG])
    r = run(P, trades.Rule(exit=trades.base_rule(P).exit, skip=skip)).iloc[0]
    assert not r.entered_v and (r.x_v, r.days_v) == (0, 0)
    assert (r.R_v, r.D_v) == (r.R_mkt, r.D_mkt)
    assert r.R_mkt == pytest.approx(1.10 * (1 - MB) * (1 - MS) - 1, abs=1e-12)
    assert r.x_base == 1                                 # the base trade is unchanged


def _wait_buy_panel(tmp_path):
    # opens 10 on day 120, 11 on 121, 12 on 122; the closes rise so nothing exits
    closes = [10.0] * 121 + [11.5, 12.5] + rising(N - 123)
    closes[-1] = 20.0
    opens = list(closes)
    opens[120], opens[121], opens[122] = 10.0, 11.0, 12.0
    return panel(tmp_path, closes, opens)


def test_wait_buy_moves_the_purchase_once(tmp_path):
    P = _wait_buy_panel(tmp_path)
    hold = lambda p0: 20.0 / p0 * (1 - CB) * (1 - CS) - 1
    once = run(P, trades.Rule(exit=flags(P), wait_buy=flags(P, [120]))).iloc[0]
    assert once.R_v == pytest.approx(hold(11.0), abs=1e-12) and once.days_v == N - 121
    # postponed on two days in a row: bought on the second day anyway
    twice = run(P, trades.Rule(exit=flags(P), wait_buy=flags(P, [120, 121]))).iloc[0]
    assert twice.R_v == pytest.approx(hold(11.0), abs=1e-12)
    # wait_buy on a day the base does not buy changes nothing
    other = run(P, trades.Rule(exit=flags(P), wait_buy=flags(P, [121]))).iloc[0]
    assert other.R_v == pytest.approx(hold(10.0), abs=1e-12) and once.R_base == other.R_base


def test_variant_that_cannot_buy_earns_the_market_and_keeps_the_trade(tmp_path):
    # base buys on day 120; days 121-125 are locked limit-up, so a postponed purchase finds no open
    closes = [10.0] * 121 + [10.0 * 1.1 ** k for k in range(1, 6)]
    closes += [closes[-1]] * (N - len(closes))
    P = panel(tmp_path, closes, locked=set(range(121, 126)))
    C = run(P, trades.Rule(exit=trades.base_rule(P).exit, wait_buy=flags(P, [120])))
    assert len(C) == 1
    r = C.iloc[0]
    assert not r.entered_v and (r.R_v, r.D_v, r.x_v, r.days_v) == (r.R_mkt, r.D_mkt, 0, 0)
    assert r.R_base == pytest.approx(closes[-1] / 10.0 * (1 - CB) * (1 - CS) - 1, abs=1e-12)


def test_wait_sell_moves_the_sale_once(tmp_path):
    # exit flag on the close of day 123; opens 9.9 on day 124, 9.5 on 125, 9.0 on 126
    closes = [10.0] * 121 + [10.0, 10.0, 10.0, 9.9, 9.5, 9.0] + [9.0] * (N - 127)
    P = panel(tmp_path, closes)
    sale = lambda o: o / 10 * (1 - CB) * (1 - CS) * (1 - MB) * (1 - MS) - 1
    ex = flags(P, [123])
    plain = run(P, trades.Rule(exit=ex)).iloc[0]
    assert (plain.days_v, plain.R_v) == (124 - E0, pytest.approx(sale(9.9), abs=1e-12))
    once = run(P, trades.Rule(exit=ex, wait_sell=flags(P, [124]))).iloc[0]
    assert (once.x_v, once.days_v) == (1, 125 - E0) and once.R_v == pytest.approx(sale(9.5), abs=1e-12)
    twice = run(P, trades.Rule(exit=ex, wait_sell=flags(P, [124, 125]))).iloc[0]
    assert twice.days_v == 125 - E0 and twice.R_v == pytest.approx(sale(9.5), abs=1e-12)
    # an exit on the next-to-last close, postponed off the last open: held to the end
    tail = run(P, trades.Rule(exit=flags(P, [N - 2]), wait_sell=flags(P, [N - 1]))).iloc[0]
    assert (tail.x_v, tail.days_v) == (0, N - E0)


# --- summary and verdict --------------------------------------------------------------------

def test_summary_counts_and_means():
    df = pd.DataFrame({"sample": ["design"] * 6 + ["holdout"],
                       "year": ["2010", "2010", "2011", "2011", "2012", "2012", "2020"],
                       "R_base": [0.1, 0.2, 0.0, -0.1, 0.3, 0.0, 9.0],
                       "R_v": [0.1, 0.3, 0.0, 0.0, 0.3, 0.1, 9.0],
                       "D_base": [-0.2] * 6 + [-1.0], "D_v": [-0.1] * 6 + [-1.0]})
    s = trades.summary(df, "design")
    assert (s["n"], s["clusters"]) == (6, 3)
    assert s["d_mean"] == pytest.approx(0.3 / 6) and np.isfinite(s["d_t"])
    assert s["R_base"] == pytest.approx(0.5 / 6) and s["R_v"] == pytest.approx(0.8 / 6)
    assert (s["D_base"], s["D_v"]) == (pytest.approx(-0.2), pytest.approx(-0.1))
    assert s["changed"] == pytest.approx(3 / 6)


def test_verdict_needs_all_three_conditions():
    d = dict(d_mean=0.02, d_t=2.5, D_base=-0.30, D_v=-0.32)
    h = dict(d_mean=0.011, d_t=0.5, D_base=-0.30, D_v=-0.32)
    assert trades.verdict(d, h) == ("通過", dict(c1=True, c2=True, c3=True))
    assert trades.verdict({**d, "d_t": 1.9}, h) == ("不通過", dict(c1=False, c2=True, c3=True))
    assert trades.verdict({**d, "d_mean": -0.02}, h)[1]["c1"] is False
    assert trades.verdict(d, {**h, "d_mean": 0.009}) == ("不通過", dict(c1=True, c2=False, c3=True))
    assert trades.verdict(d, {**h, "d_mean": -0.01})[1]["c2"] is False
    slack = settings.DD_SLACK
    assert trades.verdict({**d, "D_v": -0.30 - slack - 0.001}, h) == ("不通過", dict(c1=True, c2=True, c3=False))
    assert trades.verdict(d, {**h, "D_v": -0.34}) == ("不通過", dict(c1=True, c2=True, c3=False))
    assert trades.verdict({**d, "d_t": np.nan}, h)[0] == "不通過"
