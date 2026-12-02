"""Buy-back after a 60-day-mean sale: the sale events and the simulation of rule 甲 (the app's
rebuy_ok) and rule 乙 (an extra trigger) on synthetic paths."""
import math

import numpy as np
import pytest
from helpers import bars, bdays, make_db

from twsig import config
from twsig.config import FEE, TAX_ETF, TAX_STOCK
from twsig.panel import load_panel
from twsig.signals import exitline
from twsig.timing import rebuy, settings

N = 400
DATES = bdays("2015-06-01", N)       # after the 10% limit change; all inside the design period
SIG, E0, B, S = 119, 120, 129, 130   # signal day, entry, first close below the mean, sale open
E = S + 250
SAMPLES = {"design": config.DESIGN}
CB, CS, MB, MS = FEE, FEE + TAX_STOCK, FEE, FEE + TAX_ETF
ROUND = (1 - MB) * (1 - MS) * (1 - CB) * (1 - CS)     # index in and out, stock in and out


def head():
    """Days 0..129: flat 100 (signal on 119, bought 120), up to 108 on 128, 100 on 129 (below the mean)."""
    return [100.0] * 121 + [100.0 + k for k in range(1, 9)] + [100.0]


def low_then(rest):
    """Sale open 95 on day 130, down to 86 on 139, 88 on 140, then `rest` from day 141."""
    return head() + [95.0 - k for k in range(10)] + [88.0] + list(rest)


def panel(tmp_path, closes, index=None, locked=(), low_val=()):
    n = len(closes)
    dates = bdays("2015-06-01", n)
    index = np.full(n, 100.0) if index is None else index
    idx = [(d, config.TR_INDEX, float(v)) for d, v in zip(dates, index)]
    px = bars("1101", dates, closes, locked=locked)
    px = [r[:7] + (1e6,) + r[8:] if i in low_val else r for i, r in enumerate(px)]
    tmp_path.mkdir(parents=True, exist_ok=True)
    return load_panel(make_db(tmp_path, px=px, idx=idx))


def first_event(P):
    evs = [ev for ev in rebuy.events(P, SAMPLES) if ev.t == SIG]
    assert len(evs) == 1
    return evs[0]


def flat_index(P):
    return np.full(len(P.dates), 100.0)


def trig(*days, n=N):
    t = np.zeros(n, bool)
    t[list(days)] = True
    return t


def sim(P, trigger=None, a=None, index=None):
    ev = first_event(P)
    a = rebuy.rule_a(P) if a is None else a
    return rebuy.simulate(P, flat_index(P) if index is None else index, ev, trigger, a)


def no_a(P):
    return np.zeros(P.adj.shape, bool)


# --- settings ---------------------------------------------------------------------------------

def test_settings():
    assert settings.REBUY_HORIZON == 250 and settings.REBUY_CAP == 6
    assert settings.REBUY_TRIALS == settings.TIMING_DIR / "rebuy_trials.jsonl"
    assert settings.REBUY_THRESHOLDS == (0.50, 0.55, 0.60, 0.65, 0.70)
    assert (settings.REBUY_LABEL_DAYS, settings.REBUY_FIRST_YEAR, settings.REBUY_C) == (60, 2010, 1.0)


# --- events -----------------------------------------------------------------------------------

def test_event_sale_day_is_open_after_first_close_below_mean(tmp_path):
    P = panel(tmp_path, head() + [95.0 - 0.01 * k for k in range(N - 130)])
    ma = exitline.ma60(P.adj).values[:, 0]
    adj = P.adj.values[:, 0]
    assert adj[B] < ma[B] and np.all(adj[E0:B] >= ma[E0:B])
    evs = rebuy.events(P, SAMPLES)
    assert len(evs) == 1
    ev = evs[0]
    assert (ev.code, ev.ci, ev.t, ev.e, ev.s) == ("1101", 0, SIG, E0, B + 1)
    assert (ev.date, ev.sample, ev.year) == (DATES[B + 1], "design", DATES[B + 1][:4])


def test_sale_waits_for_locked_limit_down(tmp_path):
    # the close of 129 is below the mean; day 130 opens locked limit-down (-10%); sold on 131
    closes = head() + [90.0, 91.0] + [91.0 - 0.01 * k for k in range(N - 132)]
    P = panel(tmp_path, closes, locked={130})
    assert bool(P.locked_dn.iloc[130, 0])
    assert rebuy.events(P, SAMPLES)[0].s == 131


def test_no_event_when_horizon_past_data(tmp_path):
    post = lambda n: [95.0 - 0.01 * k for k in range(n - 130)]
    assert rebuy.events(panel(tmp_path / "a", head() + post(S + 250)), SAMPLES) == []
    assert len(rebuy.events(panel(tmp_path / "b", head() + post(S + 251)), SAMPLES)) == 1
    # outside every sample: no event
    assert rebuy.events(panel(tmp_path / "c", head() + post(N)), {"x": ("2007-01-01", "2016-01-01")}) == []


# --- rule 甲 -----------------------------------------------------------------------------------

def _rebound_closes():
    # down to 92.1 on day 159, then +1.5 a day: 108.6 on day 170 is the first close at the 60-day
    # high (108 on day 128) and above the mean
    return head() + [95.0 - 0.1 * k for k in range(30)] + [92.1 + 1.5 * k for k in range(1, N - 159)]


def test_rule_a_matches_app_rebuy(tmp_path):
    P = panel(tmp_path, _rebound_closes())
    a = rebuy.rule_a(P)
    assert a.shape == P.adj.shape and a.dtype == bool
    k = 170
    assert a[k, 0] and not a[S + 1:k, 0].any()
    r = sim(P)
    assert (r["buys"], r["first_buy"], r["failed"]) == (1, k + 1 - S, 0)
    assert r["first_ratio"] == pytest.approx(_rebound_closes()[k + 1] / 95.0, rel=1e-12)
    closes = _rebound_closes()
    assert r["R"] == pytest.approx(ROUND * closes[E] / closes[k + 1] - 1, rel=1e-9)


# --- rule 乙 trigger ---------------------------------------------------------------------------

def _declining_closes(n=N):
    return head() + [95.0 - 0.02 * k for k in range(n - 130)]


def test_trigger_only_counts_on_window_days(tmp_path):
    P = panel(tmp_path, _declining_closes())
    assert not rebuy.rule_a(P)[S:, 0].any()
    none = sim(P, trig(S + 121))
    assert (none["buys"], none["first_buy"], none["failed"]) == (0, None, 0)
    assert math.isnan(none["first_ratio"])
    assert none["R"] == pytest.approx((1 - MB) * (1 - MS) - 1, abs=1e-12)
    assert none["D"] == pytest.approx(-MB, abs=1e-12)
    last = sim(P, trig(S + 120))
    assert (last["buys"], last["first_buy"]) == (1, 121)


def test_trigger_needs_universe(tmp_path):
    # traded value is low on days 125..140, so the stock is out of the universe on 140
    P = panel(tmp_path, low_then([88.0 + 0.5 * k for k in range(1, N - 140)]), low_val=set(range(125, 141)))
    assert not bool(P.univ.iloc[140, 0]) and bool(P.univ.iloc[160, 0])
    assert sim(P, trig(140), no_a(P))["buys"] == 0
    assert sim(P, trig(140, 160), no_a(P))["first_buy"] == 161 - S


def test_all_false_trigger_equals_rule_a(tmp_path):
    P = panel(tmp_path, _rebound_closes())
    evs = rebuy.events(P, SAMPLES)
    idx = P.idx[config.TR_INDEX]
    for triggers in ({i: np.zeros(N, bool) for i in range(len(evs))}, None, {}):
        df = rebuy.compare_events(P, idx, evs, triggers)
        assert list(df.columns) == rebuy.COLUMNS and len(df) == len(evs)
        assert (df.R_b == df.R_a).all() and (df.D_b == df.D_a).all()
        assert (df.buy_b == df.buy_a).all() and (df.failed_b == 0).all()
    r = df.iloc[0]
    assert (r["date"], r["code"], r["sample"], r["year"]) == (DATES[S], "1101", "design", DATES[S][:4])
    assert r.buy_a == 171 - S
    # the index may be given as an array aligned to the dates
    same = rebuy.compare_events(P, idx.values, evs, None)
    assert same.equals(df)


def test_compare_events_b_columns_come_from_the_trigger(tmp_path):
    P = panel(tmp_path, _rebound_closes())
    evs = rebuy.events(P, SAMPLES)
    df = rebuy.compare_events(P, P.idx[config.TR_INDEX], evs, {0: trig(150)})
    r = df.iloc[0]
    one = rebuy.simulate(P, P.idx[config.TR_INDEX].values, evs[0], trig(150), rebuy.rule_a(P))
    assert (r.R_b, r.D_b, r.buy_b, r.ratio_b, r.failed_b) == (one["R"], one["D"], one["first_buy"],
                                                            one["first_ratio"], one["failed"])
    assert r.buy_b == 151 - S and r.buy_a == 171 - S


# --- after the buy ------------------------------------------------------------------------------

def _failed_closes():
    # bought at 141 (88), below the mean but above the low (86) to 169; 85 on 170 is below the low
    return low_then([88.0] * 29 + [85.0, 85.0] + [85.0 - 0.05 * k for k in range(1, N - 171)])


def test_unconfirmed_buy_not_sold_by_mean(tmp_path):
    P = panel(tmp_path, _failed_closes())
    ma = exitline.ma60(P.adj).values[:, 0]
    assert np.all(P.adj.values[141:170, 0] < ma[141:170])          # below the mean all along
    r = sim(P, trig(140))
    assert (r["buys"], r["first_buy"], r["failed"]) == (1, 141 - S, 1)
    assert r["first_ratio"] == pytest.approx(88.0 / 95.0, rel=1e-12)
    # held to 170 and sold at the open of 171 (85), not at the first open below the mean (88)
    assert r["R"] == pytest.approx(ROUND * (1 - MB) * (1 - MS) * 85.0 / 88.0 - 1, rel=1e-9)
    assert r["D"] == pytest.approx(ROUND * (1 - MB) * 85.0 / 88.0 - 1, rel=1e-9)        # value after the sale


def test_confirmed_buy_sold_by_mean(tmp_path):
    # bought at the open of 141 (89.5), up to 104.5 on 151 (above the mean: confirmed), 96 on 160 (below the mean)
    rest = [88.0 + 1.5 * k for k in range(1, 12)] + [104.5] * 8 + [96.0, 96.0]
    rest += [96.0 - 0.05 * k for k in range(1, N - 161)]
    P = panel(tmp_path, low_then(rest))
    r = sim(P, trig(140, 200, 220))
    assert (r["buys"], r["first_buy"], r["failed"]) == (1, 141 - S, 0)
    assert r["first_ratio"] == pytest.approx(89.5 / 95.0, rel=1e-12)
    assert r["R"] == pytest.approx(ROUND * (1 - MB) * (1 - MS) * 96.0 / 89.5 - 1, rel=1e-9)


def test_failed_sale_allows_rebuy_in_window(tmp_path):
    rest = [88.0] * 29 + [85.0, 85.0] + [85.0 - 0.05 * k for k in range(1, 30)]   # to day 200
    rest += [83.55 + 0.02 * k for k in range(1, N - 200)]
    P = panel(tmp_path, low_then(rest))
    r = sim(P, trig(140, 200), no_a(P))
    assert (r["buys"], r["first_buy"], r["failed"]) == (2, 141 - S, 1)
    # a trigger after the window does not buy again
    assert sim(P, trig(140, S + 121), no_a(P))["buys"] == 1


def test_index_leaves_at_close_before_buy(tmp_path):
    closes = low_then([88.0 + 0.5 * k for k in range(1, N - 140)])
    P = panel(tmp_path, closes)
    q = 141
    jump_on_q = np.where(np.arange(N) >= q, 150.0, 100.0)
    r = sim(P, trig(140), no_a(P), index=jump_on_q)
    assert (r["buys"], r["first_buy"], r["failed"]) == (1, q - S, 0)
    assert r["R"] == pytest.approx(ROUND * closes[E] / closes[q] - 1, rel=1e-9)
    # a jump on the trigger close (q - 1) is earned
    jump_before = np.where(np.arange(N) >= q - 1, 150.0, 100.0)
    r2 = sim(P, trig(140), no_a(P), index=jump_before)
    assert r2["R"] == pytest.approx(ROUND * 1.5 * closes[E] / closes[q] - 1, rel=1e-9)


def test_buy_waits_for_locked_limit_up(tmp_path):
    k = 140
    one = low_then([96.8] + [97.0 + 0.1 * j for j in range(N - 142)])
    P = panel(tmp_path / "one", one, locked={k + 1})
    assert bool(P.locked_up.iloc[k + 1, 0])
    r = sim(P, trig(k), no_a(P))
    assert (r["buys"], r["first_buy"]) == (1, k + 2 - S)
    assert r["first_ratio"] == pytest.approx(97.0 / 95.0, rel=1e-12)

    up = [88.0 * 1.1 ** j for j in range(1, 6)]
    five = low_then(up + [up[-1] + 0.1 * j for j in range(1, N - 145)])
    P5 = panel(tmp_path / "five", five, locked=set(range(k + 1, k + 6)))
    assert P5.locked_up.iloc[k + 1:k + 6, 0].all()
    r = sim(P5, trig(k), no_a(P5))
    assert (r["buys"], r["first_buy"]) == (0, None)
    assert r["R"] == pytest.approx((1 - MB) * (1 - MS) - 1, abs=1e-12)
    # a later trigger finds its own buy day: 143 -> 144, 145 locked -> 146
    r = sim(P5, trig(k, k + 3), no_a(P5))
    assert (r["buys"], r["first_buy"]) == (1, k + 6 - S)


def test_simulate_checks_the_trigger_length(tmp_path):
    P = panel(tmp_path, _declining_closes())
    with pytest.raises(ValueError):
        sim(P, np.zeros(N - 1, bool))


# --- fix round 1 ------------------------------------------------------------------------------

def test_overlapping_trades_selling_on_one_day_give_one_event(tmp_path):
    # a steady rise from day 121 gives signals on 119 and 240 (121 sessions apart); both trades
    # are held at the first close below the mean (day 260) and sell on the open of 261
    n = 520
    closes = [100.0] * 121 + [100.0 + 0.2 * k for k in range(1, 140)] + [120.0]
    closes += [120.0 - 0.02 * k for k in range(1, n - 260)]
    P = panel(tmp_path, closes)
    sig = rebuy.swing.signals(P).values[:, 0]
    assert list(np.flatnonzero(sig)) == [SIG, 240]
    evs = rebuy.events(P, SAMPLES)
    assert len(evs) == 1
    assert (evs[0].t, evs[0].e, evs[0].s) == (SIG, E0, 261)


def test_index_gap_raises(tmp_path):
    P = panel(tmp_path, _rebound_closes())
    evs = rebuy.events(P, SAMPLES)
    gap = flat_index(P)
    gap[S + 100] = np.nan
    with pytest.raises(ValueError):
        rebuy.simulate(P, gap, evs[0], None, rebuy.rule_a(P))
    with pytest.raises(ValueError):
        rebuy.compare_events(P, gap, evs, None)
    # a Series missing a date in the window, reindexed to the dates
    s = P.idx[config.TR_INDEX].drop(DATES[S + 5])
    with pytest.raises(ValueError):
        rebuy.compare_events(P, s, evs, None)
    # a gap outside every event's window is fine
    ok = flat_index(P)
    ok[S + 251:] = np.nan
    assert len(rebuy.compare_events(P, ok, evs, None)) == len(evs)


def test_trigger_nan_is_no_trigger(tmp_path):
    P = panel(tmp_path, low_then([88.0 + 0.5 * k for k in range(1, N - 140)]))
    t = np.full(N, np.nan)
    t[140] = np.nan
    t[160] = 1.0
    t[150] = 0.0
    r = sim(P, t, no_a(P))
    assert (r["buys"], r["first_buy"]) == (1, 161 - S)
    assert sim(P, np.full(N, np.nan), no_a(P))["buys"] == 0


def test_rule_a_buy_sold_by_mean_above_low(tmp_path):
    # rule 甲 buys at the open of 171 (confirmed at the trigger close 170); the decline from 181
    # crosses below the mean while still above the low since the sale (92.1 on day 159)
    closes = head() + [95.0 - 0.1 * k for k in range(30)] + [92.1 + 1.5 * k for k in range(1, 22)]
    closes += [123.6 - 2.0 * k for k in range(1, 21)] + [83.6 - 0.01 * k for k in range(1, N - 200)]
    P = panel(tmp_path, closes)
    a = rebuy.rule_a(P)
    adj, ma = P.adj.values[:, 0], exitline.ma60(P.adj).values[:, 0]
    assert a[170, 0] and adj[170] > ma[170]
    j = 171 + int(np.flatnonzero(adj[171:] < ma[171:])[0])
    assert closes[j] > 92.1 and j < 200
    r = sim(P)
    assert (r["buys"], r["first_buy"], r["failed"]) == (1, 171 - S, 0)
    assert r["R"] == pytest.approx(ROUND * (1 - MB) * (1 - MS) * closes[j + 1] / closes[171] - 1, rel=1e-9)
