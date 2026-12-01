"""A list-following account (daily.replay) reproduces the registered backtest engine on synthetic markets."""
import numpy as np
import pytest

from bt_helpers import make_market
from twsig.backtest import engine
from twsig.daily import replay

N = 300
CODES = ["1101", "1102", "1103", "1104", "1105", "1106", "1107", "1108"]


def same(m, cfg):
    a, b = engine.simulate(m, cfg), replay.follow(m, cfg)
    assert b["dates"] == a.dates
    np.testing.assert_allclose(b["value"], a.value, rtol=1e-9, atol=0)
    assert b["counts"] == {k: a.counts[k] for k in ("buys", "sells", "halts")}


def _rise_break(b, base, slope=0.1, drop=0.25, recover=None):
    """Closes rising until day b, a drop on day b that stays below the 60-day mean, optionally a recovery."""
    out = []
    for t in range(N):
        if t < b:
            v = base + slope * t
        else:
            v = (base + slope * b) * (1 - drop) * (1 - 0.001 * (t - b))
            if recover is not None and t >= recover:
                low = (base + slope * b) * (1 - drop) * (1 - 0.001 * (recover - b))
                v = low * (1 + 0.01 * (t - recover))
        out.append(v)
    return out


def _flags(marks):
    a = np.zeros((N, len(CODES)), bool)
    for c, days in marks.items():
        for d in days:
            a[d, CODES.index(c)] = True
    return a


def rich_market(locked_up=None):
    """300 days, 8 stocks: rising then breaking below the 60-day mean at different times, one that
    recovers, more candidates than slots on two days, more buy-backs than slots on one day,
    one locked limit-up open after a signal and one locked for more than BUY_WAIT sessions,
    one locked limit-down open after a breach, one stock that stops trading for 70 days,
    trend_out True for the months covering days 100..160, and 0050 without an open on the first
    two days of the trend-out month (85, 86), on a day a sale and a cash-short purchase fill (201)
    and on a day a purchase fills with no cash at all (206)."""
    halted = [50 + 0.1 * t for t in range(N)]
    for t in range(151, 221):
        halted[t] = None
    stocks = {
        "1101": _rise_break(100, 50, recover=160),
        "1102": _rise_break(110, 60),
        "1103": _rise_break(125, 70),
        "1104": _rise_break(160, 80),
        "1105": _rise_break(200, 90),
        "1106": _rise_break(230, 40),
        "1107": halted,
        "1108": _rise_break(250, 30),
    }
    cand = {
        "1101": [62, 141],
        "1102": [65, 141, 200],
        "1103": [65, 141, 205],
        "1104": [65, 190],
        "1105": [65],
        "1106": [65],
        "1107": [139],
        "1108": [65, 141],
    }
    dates = make_market(N).dates
    months = {dates[t][:7] for t in range(100, 161)}
    trend_out = np.array([d[:7] in months for d in dates])
    core = np.array([100.0 * (1 + 0.0008 * t) + 2.0 * np.sin(t / 9.0) for t in range(N)])
    core_open = core.copy()
    core_open[[85, 86, 201, 206]] = np.nan
    if locked_up is None:
        locked_up = {"1101": [63], "1104": range(191, 197)}
    return make_market(
        N, core=core, stocks=stocks, cand=cand, core_open=core_open, core_close=core,
        locked_up=_flags(locked_up), locked_dn=_flags({"1101": [101]}),
        rebuy_ok=_flags({"1101": [175, 176, 177, 178], "1103": [175], "1104": [175]}), trend_out=trend_out)


@pytest.mark.parametrize("cfg", [
    engine.Config(share=0.2, exit_rule="MA60", rebuy=True, trend=True, seed=0),
    engine.Config(share=0.4, exit_rule="MA60", rebuy=True, trend=False, seed=3),
    engine.Config(share=0.4, exit_rule="MA60", rebuy=False, trend=False, seed=7),
    engine.Config(share=0.0, exit_rule="MA60", rebuy=True, trend=True, seed=0),
])
def test_follow_reproduces_the_backtest(cfg):
    same(rich_market(), cfg)


def _trades(r, m, code, side=None, reason=None):
    return [(m.dates.index(t.date), t) for t in r.trades if t.code == code
            and (side is None or t.side == side) and (reason is None or t.reason == reason)]


def test_rich_market_really_exercises_every_branch(monkeypatch):
    draws = []
    real = np.random.default_rng

    class Counting:
        def __init__(self, seed):
            self.rng = real(seed)

        def choice(self, n, k, replace):
            draws.append((n, k))
            return self.rng.choice(n, k, replace=replace)

    monkeypatch.setattr(engine.np.random, "default_rng", Counting)
    m, cfg = rich_market(), engine.Config(0.4, "MA60", True, True, 0)
    r = engine.simulate(m, cfg)
    monkeypatch.undo()
    reasons = {t.reason for t in r.trades}
    assert {"entry", "rebuy", "exit", "halt", "fund", "proceeds", "trend", "start"} <= reasons
    assert r.counts["switches"] >= 2
    # two oversubscribed candidate days and one oversubscribed buy-back day (three codes, two slots)
    assert draws == [(6, 4), (4, 1), (3, 2)]
    assert len([d for d, _ in _trades(r, m, "1101", "buy", "rebuy") + _trades(r, m, "1104", "buy", "rebuy")
                if d == 176]) == 2
    # the trend sale waits over the first two days of the month, which have no 0050 open
    assert [d for d, _ in _trades(r, m, "0050", "core_sell", "trend")] == [87]
    # limit-up after a signal delays the fill; limit-down after a breach delays the sale
    assert [d for d, _ in _trades(r, m, "1101", "buy")][0] == 64
    assert [d for d, _ in _trades(r, m, "1101", "sell")][0] == 102
    # 1104 stays locked limit-up past BUY_WAIT: its order expires (unlocked, it fills on day 191)
    assert not [d for d, _ in _trades(r, m, "1104", "buy") if d > 190]
    free = engine.simulate(rich_market(locked_up={"1101": [63]}), cfg)
    assert [d for d, _ in _trades(free, m, "1104", "buy") if d > 190][:1] == [191]
    # day 201, no 0050 open: the purchase is paid from the same open's sale only, the rest waits as cash
    sale = _trades(r, m, "1105", "sell")[0]
    buy = _trades(r, m, "1102", "buy")[-1]
    assert sale[0] == buy[0] == 201 and buy[1].amount == pytest.approx(sale[1].amount - sale[1].cost, rel=1e-12)
    assert not [d for d, _ in _trades(r, m, "0050") if d == 201]
    assert [d for d, _ in _trades(r, m, "0050", "core_buy") if d > 201][0] == 202
    # day 206, no 0050 open and no cash: the purchase of 1103 ends without a trade and is not retried
    assert not [d for d, _ in _trades(r, m, "1103", "buy") if d > 205]
    priced = rich_market()
    priced.core_open[206] = priced.core_close[206]
    assert [d for d, _ in _trades(engine.simulate(priced, cfg), m, "1103", "buy") if d > 205] == [206]
    same(m, cfg)


def random_market(seed, n=600, k=15):
    """Random walks with scattered locks, missing 0050 opens, a 70-day halt, buy-backs and whole trend months."""
    rs = np.random.default_rng(10_000 + seed)
    stocks = {}
    for i in range(k):
        v = list(50.0 * np.exp(np.cumsum(rs.normal(0.0003, 0.02, n))))
        for t in np.flatnonzero(rs.random(n) < 0.01):
            v[t] = None
        if i == 0:
            g = int(rs.integers(80, n - 80))
            v[g:g + 70] = [None] * 70
        stocks[str(1101 + i)] = v
    codes = list(stocks)
    cand = {c: sorted(np.flatnonzero(rs.random(n) < 0.03).tolist()) for c in codes}
    core = 100.0 * np.exp(np.cumsum(rs.normal(0.0002, 0.01, n)))
    core_open = core.copy()
    core_open[1:][rs.random(n - 1) < 0.03] = np.nan
    dates = make_market(n).dates
    out_months = {mo for mo in sorted({d[:7] for d in dates}) if rs.random() < 0.3}
    return make_market(
        n, core=core, stocks=stocks, cand=cand, core_open=core_open, core_close=core,
        locked_up=rs.random((n, k)) < 0.03, locked_dn=rs.random((n, k)) < 0.03,
        rebuy_ok=rs.random((n, k)) < 0.03, trend_out=np.array([d[:7] in out_months for d in dates]))


RANDOM_CFGS = [(0.4, True, True), (1.0, True, True), (1.0, True, False), (0.4, False, False)]


@pytest.mark.parametrize("seed", range(6))
def test_follow_reproduces_the_backtest_on_random_markets(seed):
    m = random_market(seed)
    for share, rebuy, trend in RANDOM_CFGS:
        same(m, engine.Config(share, "MA60", rebuy, trend, seed))


def test_random_markets_sell_all_the_0050_more_than_one_way():
    whole_fund = whole_trend = 0
    for seed in range(6):
        m = random_market(seed)
        for share, rebuy, trend in RANDOM_CFGS:
            r = engine.simulate(m, engine.Config(share, "MA60", rebuy, trend, seed))
            lots_bought = 0
            for t in r.trades:
                if t.code != "0050":
                    continue
                if t.side == "core_buy":
                    lots_bought += 1
                elif r.core[m.dates.index(t.date) - m.start] == 0.0 and lots_bought > 1:
                    whole_fund += t.reason == "fund"
                    whole_trend += t.reason == "trend"
                    lots_bought = 0
    assert whole_fund >= 1 and whole_trend >= 3


def test_follow_reproduces_the_backtest_on_a_long_random_market():
    m = random_market(99, n=2500, k=30)
    same(m, engine.Config(0.4, "MA60", True, True, 5))


def test_follow_refuses_a_trend_that_changes_inside_a_month():
    out = np.zeros(80, bool)
    out[10:] = True                                   # 2007-01-16 onward: inside January
    m = make_market(80, trend_out=out)
    with pytest.raises(ValueError, match="inside the month 2007-01"):
        replay.follow(m, engine.Config(0.2, "MA60", True, True, 0))
    replay.follow(m, engine.Config(0.2, "MA60", True, False, 0))       # without the trend rule it is not read


def test_follow_starting_in_cash_when_trend_is_out_on_day_one():
    out = np.array([d[:7] in ("2007-01", "2007-02") for d in make_market(80).dates])     # whole months, as trend.state gives
    same(make_market(80, trend_out=out), engine.Config(0.2, "MA60", True, True, 0))


def test_follow_refuses_other_exit_rules():
    with pytest.raises(ValueError):
        replay.follow(make_market(5), engine.Config(0.2, "T15"))


def test_follow_writes_ledger_events_that_add_up():
    from twsig import ledger
    m = rich_market()
    r = replay.follow(m, engine.Config(0.4, "MA60", True, True, 0))
    assert all(ledger.check_event(e) == [] for e in r["events"])
    assert [e["seq"] for e in r["events"]] == list(range(1, len(r["events"]) + 1))
    bk = ledger.book(r["events"])
    assert bk["settings"]["whole_shares"] is False
    kinds = {e["source"]["kind"] for e in r["events"] if e["type"] == "buy"}
    assert {"entry", "rebuy", "core"} <= kinds


def test_follow_stops_at_end_like_the_backtest():
    m, cfg = rich_market(), engine.Config(0.4, "MA60", True, True, 0)
    a, b = engine.simulate(m, cfg, end=170), replay.follow(m, cfg, end=170)
    assert b["dates"] == a.dates and len(b["dates"]) == 171
    np.testing.assert_allclose(b["value"], a.value, rtol=1e-9, atol=0)
    assert b["counts"] == {k: a.counts[k] for k in ("buys", "sells", "halts")}
