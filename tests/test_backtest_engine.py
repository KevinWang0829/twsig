"""Engine tests on synthetic markets only (registrations/完整回測登記.md is the specification)."""
import numpy as np
import pytest

from bt_helpers import make_market
from twsig import config
from twsig.backtest import spec
from twsig.backtest.engine import Config, simulate
from twsig.backtest.market import Market
from twsig.signals import exitline

F, TS, TE = config.FEE, config.TAX_STOCK, config.TAX_ETF
RB, RS, RE = 1 - F, 1 - F - TS, 1 - F - TE
W = 0.4
# cost rates by trade side, written out from the rules file (not taken from config or the engine)
RULE_RATE = {"buy": 0.001425, "sell": 0.004425, "core_buy": 0.001425, "core_sell": 0.002425}


# ----------------------------------------------------------------- helpers
def steps(n, pts):
    """Piecewise-constant closes: pts {day: value}, each value held until the next key."""
    out, v = [], None
    for d in range(n):
        v = pts.get(d, v)
        out.append(v)
    return out


def flags(n, codes, marks):
    a = np.zeros((n, len(codes)), bool)
    for c, days in marks.items():
        for d in days:
            a[d, codes.index(c)] = True
    return a


def day_flags(n, days):
    a = np.zeros(n, bool)
    a[list(days)] = True
    return a


def run(m, rule="T15", share=W, **kw):
    return simulate(m, Config(share=share, exit_rule=rule, **kw))


def day_of(m, tr):
    return m.dates.index(tr.date)


def stock_trades(r, side=None, code=None):
    return [t for t in r.trades if t.code != "0050" and (side is None or t.side == side)
            and (code is None or t.code == code)]


def core_trades(r, t_date=None):
    return [t for t in r.trades if t.code == "0050" and (t_date is None or t.date == t_date)]


def bought(m, r):
    """{code: [fill days]} of stock purchases."""
    out = {}
    for t in stock_trades(r, "buy"):
        out.setdefault(t.code, []).append(day_of(m, t))
    return out


def sold_days(m, r, code):
    return [day_of(m, t) for t in stock_trades(r, "sell", code)]


def month_firsts(m):
    return [i for i in range(1, len(m.dates)) if m.dates[i][:7] != m.dates[i - 1][:7]]


def expected_draw(seed, codes, k, calls_before=()):
    """What rng.choice gives for the draw after `calls_before` earlier (n, k) draws."""
    rng = np.random.default_rng(seed)
    for n_, k_ in calls_before:
        rng.choice(n_, k_, replace=False)
    s = sorted(codes)
    return sorted(s[i] for i in rng.choice(len(s), k, replace=False))


# ----------------------------------------------------------------- interface
def test_config_validates_rule_and_share():
    with pytest.raises(ValueError):
        Config(share=0.2, exit_rule="T25")
    with pytest.raises(ValueError):
        Config(share=-0.1, exit_rule="T15")
    for r in spec.EXIT_RULES + (spec.CONTROL,):
        Config(share=0.2, exit_rule=r)


def test_result_runs_from_start_to_end():
    m = make_market(20, start_day=5)
    r = simulate(m, Config(share=0.0, exit_rule="T15"), end=12)
    assert r.dates == m.dates[5:13]
    assert len(r.value) == len(r.cash) == len(r.core) == len(r.stocks) == 8
    assert r.counts == {"buys": 0, "sells": 0, "halts": 0, "switches": 0} and r.n_halt == 0
    with pytest.raises(ValueError):
        simulate(m, Config(share=0.0, exit_rule="T15"), end=4)


# ----------------------------------------------------------------- core and first day
def test_no_stocks_equals_core_buy_and_hold():
    core = [100 + i for i in range(30)]
    m = make_market(30, core=core)
    r = run(m, share=0.0)
    assert np.allclose(r.value, RB * m.core_close / m.core_open[0], rtol=0, atol=1e-14)
    assert [(t.side, t.reason, t.amount) for t in r.trades] == [("core_buy", "start", 1.0)]
    # candidates exist but w = 0 means the cap (0 >= 0) is always reached: nothing is bought
    m2 = make_market(30, core=core, stocks={"1101": [50.0] * 30}, cand={"1101": [1, 5]})
    assert simulate(m2, Config(share=0.0, exit_rule="T15")).trades == r.trades


def test_first_day_uses_the_start_open_not_day_zero():
    core = [100.0] * 3 + [200.0] * 7
    m = make_market(10, core=core, start_day=3)
    r = run(m, share=0.0)
    assert np.allclose(r.value, RB)


# ----------------------------------------------------------------- buying
def test_single_buy_exact_value():
    n = 10
    m = make_market(n, stocks={"1101": [50.0] * n}, cand={"1101": [3]})
    r = run(m)
    T = RB
    A = T * W / spec.MAX_POS
    assert np.allclose(r.value[:4], T, rtol=0, atol=1e-15)
    assert np.allclose(r.value[4:], T - A * (1 - RE * RB), rtol=0, atol=1e-15)
    buy = stock_trades(r, "buy")
    assert len(buy) == 1 and day_of(m, buy[0]) == 4 and buy[0].reason == "entry"
    assert buy[0].amount == pytest.approx(A * RE, abs=1e-15)
    fund = core_trades(r, m.dates[4])
    assert [(t.side, t.reason) for t in fund] == [("core_sell", "fund")]
    assert fund[0].amount == pytest.approx(A, abs=1e-15)
    assert r.counts["buys"] == 1


def test_purchase_amount_fixed_at_signal_close_also_when_deferred():
    n = 10
    core = [100.0] * 3 + [150.0] * 7
    codes = ["1101"]
    m = make_market(n, core=core, stocks={"1101": [50.0] * n}, cand={"1101": [2]},
                    locked_up=flags(n, codes, {"1101": [3]}))
    r = run(m)
    A = RB * W / spec.MAX_POS       # signal-day (day 2) total is RB: 0050 still at 100
    buy = stock_trades(r, "buy")
    assert day_of(m, buy[0]) == 4
    assert buy[0].amount == pytest.approx(A * RE, abs=1e-15)


@pytest.mark.parametrize("blocked,fill", [(range(1, 6), None), (range(1, 5), 5), ([], 1)])
def test_buy_waits_past_limit_up_at_most_five_days(blocked, fill):
    n = 12
    codes = ["1101"]
    m = make_market(n, stocks={"1101": [50.0] * n}, cand={"1101": [0]},
                    locked_up=flags(n, codes, {"1101": blocked}))
    r = run(m)
    b = bought(m, r)
    assert b == ({} if fill is None else {"1101": [fill]})


def test_buy_waits_without_open_and_is_cancelled_after_five_days():
    n = 12
    closes = [50.0] + [None] * 5 + [50.0] * 6
    m = make_market(n, stocks={"1101": closes}, cand={"1101": [0]})
    assert bought(m, run(m)) == {}
    closes = [50.0] + [None] * 4 + [50.0] * 7
    m = make_market(n, stocks={"1101": closes}, cand={"1101": [0]})
    assert bought(m, run(m)) == {"1101": [5]}


def test_purchase_is_not_blocked_by_limit_down():
    n = 6
    codes = ["1101"]
    m = make_market(n, stocks={"1101": [50.0] * n}, cand={"1101": [0]},
                    locked_dn=flags(n, codes, {"1101": [1]}))
    assert bought(m, run(m)) == {"1101": [1]}


def test_held_or_waiting_stock_is_not_a_candidate():
    n = 10
    codes = ["1101"]
    m = make_market(n, stocks={"1101": [50.0] * n}, cand={"1101": [0, 1, 3]},
                    locked_up=flags(n, codes, {"1101": [1]}))
    # day 1: waiting (no second order); day 3: held
    assert bought(m, run(m)) == {"1101": [2]}


# ----------------------------------------------------------------- cap and slots
def _cap_market(jump, extra_cand_day=2, n=8):
    codes = ["1101", "1102", "1103", "1104", "1105"]
    stocks = {"1101": steps(n, {0: 10.0, 2: jump})}
    for c in codes[1:]:
        stocks[c] = [50.0] * n
    cand = {"1101": [0]}
    for c in codes[1:]:
        cand[c] = [extra_cand_day]
    return make_market(n, stocks=stocks, cand=cand)


def test_no_new_buy_when_stock_value_at_cap():
    m = _cap_market(100.0)
    r = run(m)
    assert r.stocks[2] >= W * r.value[2]
    assert bought(m, r) == {"1101": [1]}


def test_under_cap_all_free_slots_fill_without_recheck():
    m = _cap_market(50.0)
    r = run(m)
    assert r.stocks[2] < W * r.value[2]
    assert bought(m, r) == {"1101": [1], "1102": [3], "1103": [3], "1104": [3], "1105": [3]}
    assert r.stocks[3] > W * r.value[3]     # no re-check at the fill


def test_cap_counts_held_value_only_not_waiting_purchases():
    n = 10
    codes = ["1101", "1102", "1103", "1104"]
    stocks = {"1101": steps(n, {0: 10.0, 2: 40.0})}
    for c in codes[1:]:
        stocks[c] = [50.0] * n
    m = make_market(n, stocks=stocks, cand={"1101": [0], "1102": [2], "1103": [2], "1104": [3]},
                    locked_up=flags(n, codes, {"1102": [3, 4], "1103": [3, 4]}))
    r = run(m)
    a2 = r.value[2] * W / spec.MAX_POS
    assert r.stocks[3] < W * r.value[3] <= r.stocks[3] + 2 * a2   # pending would push it over
    assert bought(m, r)["1104"] == [4]


def test_slots_count_held_and_waiting():
    n = 10
    codes = [f"11{i:02d}" for i in range(7)]
    stocks = {c: [50.0] * n for c in codes}
    cand = {c: [0] for c in codes[:3]}
    cand.update({codes[3]: [1], codes[4]: [1], codes[5]: [2], codes[6]: [2]})
    m = make_market(n, stocks=stocks, cand=cand,
                    locked_up=flags(n, codes, {codes[3]: [2, 3], codes[4]: [2, 3]}))
    r = run(m)
    # day 2 close: 3 held + 2 waiting = 5 -> no slot for codes[5], codes[6]
    assert set(bought(m, r)) == set(codes[:5])


# ----------------------------------------------------------------- generator
@pytest.mark.parametrize("seed", range(10))
def test_generator_only_when_candidates_exceed_slots(seed):
    n = 6
    few = ["1101", "1102", "1103"]
    many = [f"20{i:02d}" for i in range(6)]
    stocks = {c: [50.0] * n for c in few + many[::-1]}     # columns not in code order
    cand = {c: [0] for c in few}
    cand.update({c: [1] for c in many})
    m = make_market(n, stocks=stocks, cand=cand)
    r = run(m, seed=seed)
    b = bought(m, r)
    assert all(b[c] == [1] for c in few)
    got = sorted(c for c in b if c in many)
    assert got == expected_draw(seed, many, 2)          # the first and only generator call


@pytest.mark.parametrize("seed", range(6))
def test_no_generator_call_on_a_day_at_the_cap(seed):
    n = 8
    cs = [f"20{i:02d}" for i in range(8)]
    stocks = {"1101": steps(n, {0: 10.0, 2: 100.0, 3: 10.0})}
    stocks.update({c: [50.0] * n for c in cs})
    cand = {"1101": [0]}
    cand.update({c: [2, 3] for c in cs})
    m = make_market(n, stocks=stocks, cand=cand)
    r = run(m, seed=seed)
    assert r.stocks[2] >= W * r.value[2] and r.stocks[3] < W * r.value[3]
    got = sorted(c for c in bought(m, r) if c in cs)
    assert got == expected_draw(seed, cs, 4)            # day 3: 1 held -> 4 slots; first call


def test_undrawn_candidates_are_dropped():
    n = 8
    cs = [f"20{i:02d}" for i in range(8)]
    m = make_market(n, stocks={c: [50.0] * n for c in cs}, cand={c: [0] for c in cs})
    r = run(m, seed=3)
    b = bought(m, r)
    assert len(b) == 5 and all(v == [1] for v in b.values())


def _sold_then(n, sold, held=(), new=(), rebuy_days=(6,), new_days=(6,), cand_extra=None, held_day=0,
               **kw):
    """`sold` bought at day 1 and sold at day 3 (T15 at day 2); `held` candidates on `held_day`, flat;
    rebuy_ok for every `sold` code on `rebuy_days`; `new` codes are candidates on `new_days`."""
    codes = list(sold) + list(held) + list(new)
    stocks = {c: steps(n, {0: 50.0, 2: 40.0}) for c in sold}
    stocks.update({c: [50.0] * n for c in list(held) + list(new)})
    cand = {c: [0] for c in sold}
    cand.update({c: [held_day] for c in held})
    cand.update({c: list(new_days) for c in new})
    for c, d in (cand_extra or {}).items():
        cand[c] = cand.get(c, []) + d
    ok = flags(n, codes, {c: rebuy_days for c in sold})
    return make_market(n, stocks=stocks, cand=cand, rebuy_ok=ok, **kw)


@pytest.mark.parametrize("seed", range(10))
def test_rebuy_candidates_take_slots_first_then_new_share_the_rest(seed):
    sold, new = ["3001", "3002", "3003"], ["1001", "1002", "1003", "1004"]
    m = _sold_then(12, sold, new=new)
    r = run(m, rebuy=True, seed=seed)
    b = bought(m, r)
    assert all(b[c] == [1, 7] for c in sold)
    assert {t.code for t in stock_trades(r, "buy") if t.reason == "rebuy"} == set(sold)
    assert sorted(c for c in b if c in new) == expected_draw(seed, new, 2)


@pytest.mark.parametrize("seed", range(10))
def test_rebuy_candidates_drawn_among_themselves_when_too_many(seed):
    sold, held = ["3001", "3002", "3003"], ["2001", "2002", "2003"]
    m = _sold_then(12, sold, held=held, new=["1001"], held_day=4)   # held bought day 5
    r = run(m, rebuy=True, seed=seed)
    b = bought(m, r)
    assert sorted(c for c in sold if b[c] == [1, 7]) == expected_draw(seed, sold, 2)
    assert "1001" not in b


@pytest.mark.parametrize("seed", range(10))
def test_stock_both_rebuy_and_new_counts_once_as_rebuy(seed):
    sold, new = ["3001", "3002"], ["1001", "1002", "1003", "1004"]
    m = _sold_then(12, sold, new=new, cand_extra={"3001": [6]})
    r = run(m, rebuy=True, seed=seed)
    b = bought(m, r)
    assert b["3001"] == [1, 7]
    assert [t.reason for t in stock_trades(r, "buy", "3001")] == ["entry", "rebuy"]
    assert sorted(c for c in b if c in new) == expected_draw(seed, new, 3)


def test_rebuy_off_ignores_rebuy_condition():
    m = _sold_then(12, ["3001"])
    assert bought(m, run(m, rebuy=False)) == {"3001": [1]}


# ----------------------------------------------------------------- buy-back window
@pytest.mark.parametrize("d,ok", [(3, False), (4, True), (123, True), (124, False)])
def test_rebuy_window_is_days_1_to_120_after_the_sale_fill(d, ok):
    m = _sold_then(130, ["3001"], rebuy_days=(d,))
    r = run(m, rebuy=True)
    assert sold_days(m, r, "3001") == [3]
    assert bought(m, r)["3001"] == ([1, d + 1] if ok else [1])


@pytest.mark.parametrize("again", [False, True])
def test_rebuy_candidate_without_slot_is_not_queued_but_can_qualify_again(again):
    n = 40
    held = ["1001", "1002", "1003", "1004"]
    stocks = {"3001": steps(n, {0: 50.0, 2: 40.0}), "1005": steps(n, {0: 50.0, 18: 40.0})}
    stocks.update({c: [50.0] * n for c in held})
    cand = {"3001": [0], "1005": [3]}
    cand.update({c: [0] for c in held})
    codes = list(stocks)
    m = make_market(n, stocks=stocks, cand=cand,
                    rebuy_ok=flags(n, codes, {"3001": [6] + ([25] if again else [])}))
    r = run(m, rebuy=True)
    assert sold_days(m, r, "1005") == [19]           # a slot is free from day 19 on
    assert bought(m, r)["3001"] == ([1, 26] if again else [1])


@pytest.mark.parametrize("jump,ok", [(100.0, False), (10.0, True)])
def test_cap_applies_to_rebuy(jump, ok):
    n = 12
    stocks = {"3001": steps(n, {0: 50.0, 2: 40.0}), "1101": steps(n, {0: 10.0, 5: jump})}
    codes = list(stocks)
    m = make_market(n, stocks=stocks, cand={"3001": [0], "1101": [0]},
                    rebuy_ok=flags(n, codes, {"3001": [6]}))
    r = run(m, rebuy=True)
    assert bool(r.stocks[6] >= W * r.value[6]) is (not ok)
    assert bought(m, r)["3001"] == ([1, 7] if ok else [1])


def test_exit_line_restarts_after_rebuy():
    n = 30
    m = make_market(n, stocks={"3001": steps(n, {0: 50.0, 2: 100.0, 3: 80.0, 6: 70.0})},
                    cand={"3001": [0]}, rebuy_ok=flags(n, ["3001"], {"3001": [5]}))
    r = run(m, rebuy=True)
    assert bought(m, r)["3001"] == [1, 6]
    assert sold_days(m, r, "3001") == [4]           # 70 > 0.85 * 80; the old 100 peak is gone


def test_later_sale_restarts_the_window():
    n = 140
    m = make_market(n, stocks={"3001": steps(n, {0: 50.0, 2: 100.0, 3: 80.0, 10: 60.0})},
                    cand={"3001": [0]}, rebuy_ok=flags(n, ["3001"], {"3001": [5, 125]}))
    r = run(m, rebuy=True)
    assert sold_days(m, r, "3001") == [4, 11]
    assert bought(m, r)["3001"] == [1, 6, 126]      # day 125 is 121 days after 4, 114 after 11


# ----------------------------------------------------------------- selling
def _t15_market(n=10, **kw):
    return make_market(n, stocks={"1101": [50.0, 50.0, 60.0, 70.0] + [59.0] * (n - 4)},
                       cand={"1101": [0]}, **kw)


def test_t15_sells_next_open_and_proceeds_go_to_core():
    m = _t15_market()
    r = run(m, "T15")
    T = RB
    A = T * W / spec.MAX_POS
    sh = A * RE * RB / 50.0
    assert sold_days(m, r, "1101") == [5]
    assert r.value[4] == pytest.approx(T - A + sh * 59.0, abs=1e-15)
    assert np.allclose(r.value[5:], T - A + sh * 59.0 * RS * RB, rtol=0, atol=1e-15)
    ct = core_trades(r, m.dates[5])
    assert [(t.side, t.reason) for t in ct] == [("core_buy", "proceeds")]
    assert ct[0].amount == pytest.approx(sh * 59.0 * RS, abs=1e-15)
    assert r.counts["sells"] == 1 and r.cash[5] == 0.0


def test_stock_fills_at_the_open_not_the_close_exact_value():
    n = 10
    closes = [50.0] * 4 + [40.0] * 6
    opens = [50.0, 52.0, 50.0, 50.0, 40.0, 41.0] + [40.0] * 4      # fill day 1: 52; sale day 5: 41
    m = make_market(n, stocks={"1101": closes}, cand={"1101": [0]},
                    aopen=np.array(opens).reshape(n, 1))
    r = run(m, "T15")
    T = RB
    A = T * W / spec.MAX_POS
    sh = A * RE * RB / 52.0
    assert bought(m, r) == {"1101": [1]} and sold_days(m, r, "1101") == [5]
    assert np.allclose(r.value[1:4], T - A + sh * 50.0, rtol=0, atol=1e-15)
    assert r.value[4] == pytest.approx(T - A + sh * 40.0, abs=1e-15)
    assert np.allclose(r.value[5:], T - A + sh * 41.0 * RS * RB, rtol=0, atol=1e-15)


def test_high_starts_at_the_fill_day_close_not_the_open():
    n = 8
    closes = [50.0, 50.0, 50.0, 45.0, 42.0, 42.0, 42.0, 42.0]
    opens = [50.0, 60.0, 50.0, 45.0, 42.0, 42.0, 42.0, 42.0]       # fill open 60 above close 50
    m = make_market(n, stocks={"1101": closes}, cand={"1101": [0]},
                    aopen=np.array(opens).reshape(n, 1))
    # high 50: first close <= 42.5 is day 4 -> sale day 5 (a high of 60 would sell on day 2)
    assert sold_days(m, run(m, "T15"), "1101") == [5]


@pytest.mark.parametrize("field,fill", [("locked_dn", 6), ("locked_up", 5)])
def test_sale_waits_on_limit_down_but_not_on_limit_up(field, fill):
    m = _t15_market(**{field: flags(10, ["1101"], {"1101": [5]})})
    assert sold_days(m, run(m, "T15"), "1101") == [fill]


def test_sale_waits_without_open_with_no_time_limit():
    n = 40
    closes = [50.0, 50.0, 60.0, 70.0, 59.0] + [None] * 30 + [59.0] * 5
    m = make_market(n, stocks={"1101": closes}, cand={"1101": [0]})
    assert sold_days(m, run(m, "T15"), "1101") == [35]


def test_highest_close_counts_from_the_purchase_fill_day():
    n = 10
    m = make_market(n, stocks={"1101": [50.0, 100.0, 60.0, 80.0, 68.0, 68.0, 68.0, 68.0, 68.0, 68.0]},
                    cand={"1101": [0]}, locked_up=flags(n, ["1101"], {"1101": [1]}))
    r = run(m, "T15")
    assert bought(m, r) == {"1101": [2]}
    assert sold_days(m, r, "1101") == [5]           # 68 <= 0.85 * 80; the day-1 100 does not count


def test_fill_day_close_counts_for_the_high():
    n = 8
    m = make_market(n, stocks={"1101": [50.0, 50.0, 42.5, 42.5, 42.5, 42.5, 42.5, 42.5]},
                    cand={"1101": [0]}, aopen=np.array([[50.0], [60.0], [42.5], [42.5], [42.5],
                                                        [42.5], [42.5], [42.5]]))
    # filled at open 60, fill-day close 50 is the high; 42.5 <= 0.85 * 50 on day 2
    assert sold_days(m, run(m, "T15"), "1101") == [3]


def test_ma60_needs_60_closes():
    n = 70
    closes = [100.0 - i for i in range(n)]
    m = make_market(n, stocks={"1101": closes}, cand={"1101": [0]})
    r = run(m, "MA60")
    assert sold_days(m, r, "1101") == [spec.MA_DAYS]      # first mean exists at day 59


def test_ma60_line_is_strict_close_equal_to_mean_does_not_sell():
    n = 100
    m = make_market(n, stocks={"1101": [64.0] * n}, cand={"1101": [70]})
    assert (m.adj[59:, 0] == m.ma60[59:, 0]).all()
    r = run(m, "MA60")
    assert bought(m, r) == {"1101": [71]} and sold_days(m, r, "1101") == []


def test_ma60_uses_history_before_the_purchase():
    n = 70
    closes = [100.0] * 60 + [80.0] * 10
    m = make_market(n, stocks={"1101": closes}, cand={"1101": [60]})
    r = run(m, "MA60")
    assert bought(m, r) == {"1101": [61]}
    assert sold_days(m, r, "1101") == [62]          # 80 < mean of 59 x 100 and 80 at day 61


def test_ma60_checked_from_the_fill_day_close():
    n = 70
    closes = [100.0] * 61 + [80.0] * 9
    m = make_market(n, stocks={"1101": closes}, cand={"1101": [60]},
                    aopen=np.array([[c] for c in [100.0] * 61 + [80.0] * 9]))
    r = run(m, "MA60")
    assert bought(m, r) == {"1101": [61]} and sold_days(m, r, "1101") == [62]


def test_exit_checked_on_a_day_without_a_trade_on_the_carried_close():
    n = 130
    closes = [60.0] * 60 + [100.0] * 10 + [80.0] + [None] * 45 + [80.0] * 14
    m = make_market(n, stocks={"1101": closes}, cand={"1101": [60]})
    first = next(t for t in range(61, n) if m.adj[t, 0] < m.ma60[t, 0])
    assert not m.traded[first, 0]
    r = run(m, "MA60")
    assert first == 110
    assert sold_days(m, r, "1101") == [116]         # signal on non-trading day 110, first open 116


def test_hold250_sells_at_the_open_of_day_250():
    n = 260
    m = make_market(n, stocks={"1101": [50.0] * n}, cand={"1101": [0]})
    r = run(m, "HOLD250")
    assert bought(m, r) == {"1101": [1]}
    s = stock_trades(r, "sell")
    assert [day_of(m, t) for t in s] == [1 + spec.HOLD_DAYS] and s[0].reason == "hold250"


def test_hold250_sale_is_deferred_like_any_sale():
    n = 260
    m = make_market(n, stocks={"1101": [50.0] * n}, cand={"1101": [0]},
                    locked_dn=flags(n, ["1101"], {"1101": [251]}))
    assert sold_days(m, run(m, "HOLD250"), "1101") == [252]


def test_hold250_ignores_price_falls():
    n = 20
    m = make_market(n, stocks={"1101": steps(n, {0: 50.0, 3: 10.0})}, cand={"1101": [0]})
    assert sold_days(m, run(m, "HOLD250"), "1101") == []


# ----------------------------------------------------------------- SPLIT
def _split_market(closes, n=None, extra=None, **kw):
    n = len(closes) if n is None else n
    stocks = {"1101": closes}
    cand = {"1101": [0]}
    for c, (path, days) in (extra or {}).items():
        stocks[c] = path
        cand[c] = days
    return make_market(n, stocks=stocks, cand=cand, **kw)


def test_split_sells_half_then_rest_and_frees_slot_only_at_the_end():
    n = 14
    closes = [50.0, 50.0, 60.0, 51.0, 51.0, 51.0, 45.0] + [45.0] * 7
    held = {c: ([50.0] * n, [0]) for c in ("1201", "1202", "1203", "1204")}
    held["1301"] = ([50.0] * n, [4])          # after the half fill: no slot
    held["1302"] = ([50.0] * n, [7])          # after the final fill: a slot
    m = _split_market(closes, extra=held)
    r = run(m, "SPLIT")
    s = stock_trades(r, "sell", "1101")
    assert [(day_of(m, t), t.reason) for t in s] == [(4, "half"), (7, "exit")]
    sh = (RB * W / spec.MAX_POS) * RE * RB / 50.0
    assert s[0].amount == pytest.approx(sh / 2 * 51.0, abs=1e-15)
    assert s[1].amount == pytest.approx(sh / 2 * 45.0, abs=1e-15)
    b = bought(m, r)
    assert "1301" not in b and b["1302"] == [8]
    assert r.counts["sells"] == 2


def test_split_sells_all_when_both_lines_break_the_same_day():
    closes = [50.0, 50.0, 60.0, 45.0, 45.0, 45.0, 45.0]
    m = _split_market(closes)
    s = stock_trades(run(m, "SPLIT"), "sell")
    assert [(day_of(m, t), t.reason) for t in s] == [(4, "exit")]


def test_split_waiting_half_becomes_whole_when_075_line_breaks():
    closes = [50.0, 50.0, 60.0, 51.0, 45.0, 45.0, 45.0, 45.0]
    m = _split_market(closes, locked_dn=flags(8, ["1101"], {"1101": [4]}))
    r = run(m, "SPLIT")
    s = stock_trades(r, "sell")
    sh = (RB * W / spec.MAX_POS) * RE * RB / 50.0
    assert [(day_of(m, t), t.reason) for t in s] == [(5, "exit")]
    assert s[0].amount == pytest.approx(sh * 45.0, abs=1e-15)


def test_split_rebuy_window_day0_is_the_final_sale():
    n = 140
    closes = steps(n, {0: 50.0, 2: 60.0, 3: 51.0, 20: 45.0})   # half at 4, rest at 21
    m = _split_market(closes, rebuy_ok=flags(n, ["1101"], {"1101": [10, 125, 130]}))
    r = run(m, "SPLIT", rebuy=True)
    assert sold_days(m, r, "1101") == [4, 21]
    # day 10: still held (half left); day 125 = 121 after the half fill but 104 after the final one
    assert bought(m, r)["1101"] == [1, 126]


# ----------------------------------------------------------------- halt
def _halt_market(n=80, drop=False, rebuy_day=None):
    closes = [50.0] * 4 + ([40.0] if drop else [50.0]) + [None] * 60 + [50.0] * (n - 65)
    kw = {}
    if rebuy_day is not None:
        kw["rebuy_ok"] = flags(n, ["1101"], {"1101": [rebuy_day]})
    return make_market(n, stocks={"1101": closes}, cand={"1101": [0]}, **kw)


def test_halted_60_days_is_settled_at_last_close_and_counted():
    m = _halt_market()
    r = run(m, "T15")
    T = RB
    A = T * W / spec.MAX_POS
    sh = A * RE * RB / 50.0
    halt_day = 4 + spec.HALT_DAYS                   # last trade day 4; days 5..64 without a trade
    s = stock_trades(r, "sell")
    assert [(day_of(m, t), t.reason) for t in s] == [(halt_day, "halt")]
    assert s[0].amount == pytest.approx(sh * 50.0, abs=1e-15)
    assert r.value[halt_day - 1] == pytest.approx(T - A + sh * 50.0, abs=1e-15)
    assert r.value[halt_day] == pytest.approx(T - A + sh * 50.0 * RS, abs=1e-15)
    assert r.cash[halt_day] == pytest.approx(sh * 50.0 * RS, abs=1e-15)
    nxt = core_trades(r, m.dates[halt_day + 1])
    assert [(t.side, t.reason) for t in nxt] == [("core_buy", "proceeds")]
    assert r.n_halt == 1 and r.counts["halts"] == 1 and r.counts["sells"] == 0


def test_halt_cancels_a_waiting_sale():
    m = _halt_market(drop=True)
    r = run(m, "T15")
    s = stock_trades(r, "sell")
    assert [(day_of(m, t), t.reason) for t in s] == [(4 + spec.HALT_DAYS, "halt")]
    assert s[0].amount == pytest.approx((RB * W / 5) * RE * RB / 50.0 * 40.0, abs=1e-15)
    assert r.counts == {"buys": 1, "sells": 0, "halts": 1, "switches": 0}


def test_halt_opens_no_rebuy_window():
    m = _halt_market(rebuy_day=70)
    r = run(m, "T15", rebuy=True)
    assert bought(m, r) == {"1101": [1]}


def test_halt_cash_stays_cash_while_trend_out():
    n = 80
    m = _halt_market(n)
    m.trend_out = np.array([d[:7] >= m.dates[64][:7] for d in m.dates])
    r = run(m, "T15", trend=True)
    assert r.cash[64] > 0 and r.cash[65] == pytest.approx(r.cash[64], abs=1e-15)


# ----------------------------------------------------------------- order within one open
def test_sale_proceeds_pay_for_a_purchase_at_the_same_open_shortfall_from_core():
    n = 8
    m = make_market(n, stocks={"1101": steps(n, {0: 50.0, 2: 40.0}), "1102": [50.0] * n},
                    cand={"1101": [0], "1102": [2]})
    r = run(m, "T15")
    T0 = RB
    A1 = T0 * W / spec.MAX_POS
    sh1 = A1 * RE * RB / 50.0
    C2 = T0 - A1
    T2 = C2 + sh1 * 40.0
    A2 = T2 * W / spec.MAX_POS
    P = sh1 * 40.0 * RS
    assert P < A2
    inv = P + (A2 - P) * RE
    assert r.value[3] == pytest.approx(C2 - (A2 - P) + inv * RB, abs=1e-15)
    ct = core_trades(r, m.dates[3])
    assert [(t.side, t.reason) for t in ct] == [("core_sell", "fund")]
    assert ct[0].amount == pytest.approx(A2 - P, abs=1e-15)
    assert stock_trades(r, "buy", "1102")[0].amount == pytest.approx(inv, abs=1e-15)


def test_sale_proceeds_exceed_purchase_only_the_net_goes_into_core():
    n = 8
    m = make_market(n, stocks={"1101": steps(n, {0: 50.0, 2: 200.0, 3: 160.0}), "1102": [50.0] * n},
                    cand={"1101": [0], "1102": [3]})
    r = run(m, "T15")
    T0 = RB
    A1 = T0 * W / spec.MAX_POS
    sh1 = A1 * RE * RB / 50.0
    C = T0 - A1
    A2 = (C + sh1 * 160.0) * W / spec.MAX_POS
    P = sh1 * 160.0 * RS
    assert P > A2
    ct = core_trades(r, m.dates[4])
    assert [(t.side, t.reason) for t in ct] == [("core_buy", "proceeds")]
    assert ct[0].amount == pytest.approx(P - A2, abs=1e-15)
    assert stock_trades(r, "buy", "1102")[0].amount == pytest.approx(A2, abs=1e-15)
    assert r.value[4] == pytest.approx(C + (P - A2) * RB + A2 * RB, abs=1e-15)


# ----------------------------------------------------------------- 0050 without an open price
def test_core_trades_wait_for_the_next_core_open():
    n = 10
    m = make_market(n, stocks={"1101": steps(n, {0: 50.0, 2: 40.0})}, cand={"1101": [0]},
                    core_open=np.array([100.0] * 3 + [np.nan] * 2 + [100.0] * 5))
    r = run(m, "T15")
    P = stock_trades(r, "sell")[0].amount * RS
    assert sold_days(m, r, "1101") == [3]
    assert r.cash[3] == pytest.approx(P, abs=1e-15) and r.cash[4] == pytest.approx(P, abs=1e-15)
    assert core_trades(r, m.dates[3]) == [] and core_trades(r, m.dates[4]) == []
    ct = core_trades(r, m.dates[5])
    assert [(t.side, t.reason) for t in ct] == [("core_buy", "proceeds")]
    assert ct[0].amount == pytest.approx(P, abs=1e-15) and r.cash[5] == 0.0


def test_zero_cash_purchase_without_core_open_ends_without_holding_or_slot():
    n = 10
    held = ["1001", "1002", "1003", "1004"]
    stocks = {c: [50.0] * n for c in held + ["2001", "2002"]}
    cand = {c: [0] for c in held}
    cand.update({"2001": [2], "2002": [3]})
    m = make_market(n, stocks=stocks, cand=cand,
                    core_open=np.array([100.0] * 3 + [np.nan] + [100.0] * 6))
    r = run(m)
    b = bought(m, r)
    assert "2001" not in b                  # nothing to pay with on day 3; no waiting afterwards
    assert b["2002"] == [4]                 # the slot was free at the day-3 close
    assert r.counts["buys"] == 5
    assert core_trades(r, m.dates[3]) == []


def test_partial_fill_from_same_open_sale_cash_when_core_has_no_open():
    n = 8
    m = make_market(n, stocks={"1101": steps(n, {0: 50.0, 2: 40.0}), "2001": [50.0] * n},
                    cand={"1101": [0], "2001": [2]},
                    core_open=np.array([100.0] * 3 + [np.nan] + [100.0] * 4))
    r = run(m)
    P = stock_trades(r, "sell", "1101")[0].amount * RS
    A2 = r.value[2] * W / spec.MAX_POS
    assert P < A2
    b = stock_trades(r, "buy", "2001")
    assert day_of(m, b[0]) == 3 and b[0].amount == pytest.approx(P, abs=1e-15)
    assert r.cash[3] == 0.0 and core_trades(r, m.dates[3]) == []


def test_payment_order_earlier_signal_then_rebuy_then_code():
    n = 12
    codes = ["3000", "1500", "2000", "1000"]
    stocks = {"3000": steps(n, {0: 50.0, 2: 40.0}),
              "1500": steps(n, {0: 50.0, 3: 100.0, 5: 85.0}),
              "2000": [50.0] * n, "1000": [50.0] * n}
    m = make_market(n, stocks=stocks, cand={"3000": [0], "1500": [0], "2000": [4], "1000": [5]},
                    rebuy_ok=flags(n, codes, {"3000": [5]}),
                    locked_up=flags(n, codes, {"2000": [5]}),
                    core_open=np.array([100.0] * 6 + [np.nan] + [100.0] * 5))
    r = run(m, rebuy=True)
    assert sold_days(m, r, "3000") == [3] and sold_days(m, r, "1500") == [6]
    P = stock_trades(r, "sell", "1500")[0].amount * RS
    a4 = r.value[4] * W / spec.MAX_POS
    a5 = r.value[5] * W / spec.MAX_POS
    assert a4 < P < a4 + a5
    got = {(t.code, t.reason): t.amount for t in stock_trades(r, "buy") if day_of(m, t) == 6}
    assert set(got) == {("2000", "entry"), ("3000", "rebuy")}
    assert got[("2000", "entry")] == pytest.approx(a4, abs=1e-15)
    assert got[("3000", "rebuy")] == pytest.approx(P - a4, abs=1e-15)
    assert "1000" not in bought(m, r)       # its turn found zero money: no purchase, no waiting
    assert r.cash[6] == 0.0


# ----------------------------------------------------------------- trend rule
def _trend_market(n, out_months, core=100.0, **kw):
    m = make_market(n, core=core, **kw)
    m.trend_out = np.array([d[:7] in out_months for d in m.dates])
    return m


def test_trend_out_on_the_first_day_starts_in_cash_then_buys_at_first_in_month():
    m = _trend_market(40, {"2007-01"})
    feb = month_firsts(m)[0]
    r = run(m, share=0.0, trend=True)
    assert np.allclose(r.value[:feb], 1.0) and np.allclose(r.cash[:feb], 1.0)
    assert np.allclose(r.value[feb:], RB)
    assert [(day_of(m, t), t.side, t.reason) for t in r.trades] == [(feb, "core_buy", "trend")]
    assert r.counts["switches"] == 1


def test_trend_on_and_in_on_the_first_day_is_a_start_not_a_switch():
    m = _trend_market(40, set())
    r = run(m, share=0.0, trend=True)
    assert [(t.side, t.reason) for t in r.trades] == [("core_buy", "start")]
    assert r.counts["switches"] == 0


def test_trend_out_moves_core_to_cash_on_first_day_of_month_and_back():
    n = 70
    core = [100.0 + i for i in range(n)]
    m = _trend_market(n, {"2007-02"}, core=core)
    m.trend_out[5] = True                   # a mid-month flag is not a month-open: ignored
    feb, mar = month_firsts(m)[:2]
    r = run(m, share=0.0, trend=True)
    sh0 = RB / core[0]
    assert np.allclose(r.value[:feb], sh0 * np.array(core[:feb]), rtol=0, atol=1e-13)
    cash = sh0 * core[feb] * RE
    assert np.allclose(r.value[feb:mar], cash, rtol=0, atol=1e-13)       # cash earns nothing
    assert np.allclose(r.value[mar:], cash * RB / core[mar] * np.array(core[mar:]), rtol=0, atol=1e-13)
    assert [(day_of(m, t), t.side, t.reason) for t in r.trades] == [
        (0, "core_buy", "start"), (feb, "core_sell", "trend"), (mar, "core_buy", "trend")]
    assert r.counts["switches"] == 2


def test_trend_off_ignores_trend_flags():
    m = _trend_market(70, {"2007-01", "2007-02"})
    r = run(m, share=0.0, trend=False)
    assert len(r.trades) == 1 and r.counts["switches"] == 0


def test_trend_switch_reverted_before_any_core_open_is_no_switch():
    n = 50
    m = _trend_market(n, {"2007-02"})
    feb, mar = month_firsts(m)[:2]
    m.core_open = m.core_open.copy()
    m.core_open[feb:mar + 1] = np.nan
    r = run(m, share=0.0, trend=True)
    assert [t.reason for t in r.trades] == ["start"] and r.counts["switches"] == 0


def test_trend_switch_waits_for_a_core_open_and_counts_once():
    n = 40
    m = _trend_market(n, {"2007-02"})
    feb = month_firsts(m)[0]
    m.core_open = m.core_open.copy()
    m.core_open[feb:feb + 2] = np.nan
    r = run(m, share=0.0, trend=True)
    ct = [(day_of(m, t), t.side) for t in r.trades]
    assert ct == [(0, "core_buy"), (feb + 2, "core_sell")]
    assert r.counts["switches"] == 1


def test_stock_sale_proceeds_stay_cash_and_purchases_use_cash_while_trend_out():
    n = 50
    m0 = make_market(n)
    feb = month_firsts(m0)[0]
    stocks = {"1101": steps(n, {0: 50.0, feb + 2: 40.0}), "1102": [50.0] * n}
    m = _trend_market(n, {"2007-02", "2007-03"}, stocks=stocks, cand={"1101": [0], "1102": [feb + 5]})
    r = run(m, "T15", trend=True)
    s = sold_days(m, r, "1101")
    assert s == [feb + 3]
    P = stock_trades(r, "sell", "1101")[0].amount * RS
    cash_feb = r.cash[feb]
    assert r.cash[feb + 3] == pytest.approx(cash_feb + P, abs=1e-15)
    assert np.allclose(r.core[feb:feb + 10], 0.0)
    A = r.value[feb + 5] * W / spec.MAX_POS
    assert bought(m, r)["1102"] == [feb + 6]
    assert r.cash[feb + 6] == pytest.approx(cash_feb + P - A, abs=1e-15)
    assert core_trades(r, m.dates[feb + 3]) == [] and core_trades(r, m.dates[feb + 6]) == []
    assert r.counts["switches"] == 1


# ----------------------------------------------------------------- exit days vs signals.exitline
@pytest.mark.parametrize("rule", ["T15", "MA60", "SPLIT"])
def test_exit_days_match_signals_exitline(rule):
    rng = np.random.default_rng(42)
    pre, post = 80, 200
    n = pre + post
    checked = 0
    for _ in range(50):
        path = 50.0 * np.exp(np.cumsum(rng.normal(0.0, 0.025, n)))
        m = make_market(n, stocks={"1101": list(path)}, cand={"1101": [pre - 1]})
        r = run(m, rule)
        fill = pre
        fl = exitline.exit_flags(m.adj[fill:, 0], m.ma60[fill:, 0])
        sells = [day_of(m, t) - 1 for t in stock_trades(r, "sell")]

        def first(a):
            i = np.flatnonzero(a)
            return None if i.size == 0 else fill + int(i[0])
        if rule in ("T15", "MA60"):
            want = [first(fl[rule])]
        else:
            a, b = first(fl["T15"]), first(fl["T25"])
            want = [a] if a == b else [a, b]
        want = [d for d in want if d is not None and d < n - 1]
        assert sells == want
        checked += len(want)
    assert checked > 40


# ----------------------------------------------------------------- random markets: properties
def random_market(seed, n=400, k=30, start_day=20, cand_p=0.03):
    rng = np.random.default_rng(seed)
    close = 50.0 * np.exp(np.cumsum(rng.normal(0.0, 0.03, (n, k)), axis=0))
    close[rng.random((n, k)) < 0.03] = np.nan
    halt = rng.choice(k, 2, replace=False)
    close[150:230, halt] = np.nan                     # long halts -> settlements
    codes = [f"{1100 + 7 * i}" for i in range(k)][::-1]   # not in code order
    stocks = {c: list(close[:, j]) for j, c in enumerate(codes)}
    m = make_market(n, core=1.0, stocks=stocks, start_day=start_day)
    m.aopen = m.aopen * np.exp(rng.normal(0.0, 0.01, (n, k)))     # opens differ from closes
    m.cand = (rng.random((n, k)) < cand_p) & m.traded
    m.rebuy_ok = (rng.random((n, k)) < 0.05) & m.traded
    m.locked_up = (rng.random((n, k)) < 0.05) & m.traded
    m.locked_dn = (rng.random((n, k)) < 0.05) & m.traded
    core = 100.0 * np.exp(np.cumsum(rng.normal(0.0, 0.01, n)))
    m.core_close = core
    co = core * np.exp(rng.normal(0.0, 0.003, n))
    co[rng.random(n) < 0.02] = np.nan
    co[start_day] = core[start_day]
    m.core_open = co
    months = sorted({d[:7] for d in m.dates})
    outm = {mo for mo in months if rng.random() < 0.4}
    m.trend_out = np.array([d[:7] in outm for d in m.dates])
    return m


def cut(m, k):
    f = {}
    for name in Market.__dataclass_fields__:
        v = getattr(m, name)
        f[name] = v[:k + 1] if name not in ("codes", "start") else v
    return Market(**f)


ALL = [(rule, rb, tr, w) for rule in spec.EXIT_RULES + (spec.CONTROL,)
       for rb in (False, True) for tr in (False, True) for w in spec.SHARES[::-1]]


@pytest.fixture(scope="module")
def rmarket():
    return random_market(1)


def _same(a, b):
    assert a.dates == b.dates
    for f in ("value", "cash", "core", "stocks"):
        assert np.array_equal(getattr(a, f), getattr(b, f)), f
    assert a.trades == b.trades and a.counts == b.counts and a.n_halt == b.n_halt


@pytest.mark.parametrize("rule,rb,tr,w", ALL)
def test_prefix_equals_run_on_truncated_market(rmarket, rule, rb, tr, w):
    m = rmarket
    cfg = Config(share=w, exit_rule=rule, rebuy=rb, trend=tr, seed=3)
    full = simulate(m, cfg)
    for k in (60, 150, 251, 399):
        part = simulate(m, cfg, end=k)
        i = k + 1 - m.start
        assert part.dates == full.dates[:i]
        for f in ("value", "cash", "core", "stocks"):
            assert np.array_equal(getattr(part, f), getattr(full, f)[:i])
        assert part.trades == [t for t in full.trades if t.date <= m.dates[k]]
        _same(part, simulate(cut(m, k), cfg))


def _rate(t):
    return RULE_RATE[t.side]


def ledger_check(m, r):
    """Rebuild holdings from the trades alone and reconcile every close."""
    col = {c: j for j, c in enumerate(m.codes)}
    sh = np.zeros(len(m.codes))
    core_sh, cash = 0.0, 1.0
    by_day = {}
    for t in r.trades:
        by_day.setdefault(t.date, []).append(t)
    for i, d in enumerate(r.dates):
        t_ = m.start + i
        for t in by_day.get(d, []):
            assert t.amount > 0
            assert t.cost == pytest.approx(t.amount * _rate(t), rel=1e-12)
            if t.side == "core_buy":
                core_sh += t.amount * RB / m.core_open[t_]
                cash -= t.amount
            elif t.side == "core_sell":
                core_sh -= t.amount / m.core_open[t_]
                cash += t.amount * RE
            elif t.side == "buy":
                j = col[t.code]
                sh[j] += t.amount * RB / m.aopen[t_, j]
                cash -= t.amount
            else:
                j = col[t.code]
                px = m.adj[t_, j] if t.reason == "halt" else m.aopen[t_, j]
                sold = t.amount / px
                assert sold <= sh[j] * (1 + 1e-12)
                sh[j] = 0.0 if abs(sold - sh[j]) <= 1e-12 * max(sh[j], 1e-300) else sh[j] - sold
                cash += t.amount * RS
        stocks = float(np.nansum(sh * np.where(sh > 0, m.adj[t_], 0.0)))
        core = core_sh * m.core_close[t_]
        assert cash == pytest.approx(r.cash[i], abs=1e-12)
        assert core == pytest.approx(r.core[i], abs=1e-12)
        assert stocks == pytest.approx(r.stocks[i], abs=1e-12)


@pytest.mark.parametrize("rule,rb,tr,w", ALL)
def test_accounting_identity_and_no_negative_balances(rmarket, rule, rb, tr, w):
    m = rmarket
    r = simulate(m, Config(share=w, exit_rule=rule, rebuy=rb, trend=tr, seed=5))
    assert np.allclose(r.value, r.cash + r.core + r.stocks, rtol=0, atol=1e-13)
    for a in (r.cash, r.core, r.stocks):
        assert (a >= -1e-12).all()
    for t in r.trades:                      # each cost at the rate of its side
        assert t.cost == pytest.approx(t.amount * RULE_RATE[t.side], rel=1e-12)
    ledger_check(m, r)
    if w == 0.0:
        assert stock_trades(r) == [] and r.counts["buys"] == r.counts["sells"] == 0
        assert np.all(r.stocks == 0.0)
    else:
        assert r.counts["buys"] == len(stock_trades(r, "buy")) > 0
        assert r.counts["sells"] == len([t for t in stock_trades(r, "sell") if t.reason != "halt"]) > 0
    assert r.counts["halts"] == r.n_halt == len([t for t in r.trades if t.reason == "halt"])
    if tr:
        assert r.counts["switches"] == len([t for t in r.trades if t.reason == "trend"]) > 0
    else:
        assert r.counts["switches"] == 0


@pytest.mark.parametrize("rule,rb,tr,w", ALL)
def test_money_is_neither_created_nor_destroyed(rmarket, rule, rb, tr, w):
    """value[t] - value[t-1] = price moves of the holdings carried into t, priced open-to-close
    for what traded at t's open, minus t's costs."""
    m = rmarket
    r = simulate(m, Config(share=w, exit_rule=rule, rebuy=rb, trend=tr, seed=7))
    col = {c: j for j, c in enumerate(m.codes)}
    sh = np.zeros(len(m.codes))
    core_sh = 0.0
    by_day = {}
    for t in r.trades:
        by_day.setdefault(t.date, []).append(t)
    prev = 1.0
    for i, d in enumerate(r.dates):
        t_ = m.start + i
        pc = m.core_close[t_ - 1] if i else None
        pa = m.adj[t_ - 1] if i else None
        move = 0.0
        # holdings carried from the previous close move to this close
        if i:
            move += core_sh * (m.core_close[t_] - pc)
            held = sh > 0
            move += float(np.sum(sh[held] * (m.adj[t_, held] - pa[held])))
        cost = 0.0
        for t in by_day.get(d, []):
            cost += t.cost
            if t.side == "core_buy":
                q = t.amount * RB / m.core_open[t_]
                core_sh += q
                move += q * m.core_close[t_] - t.amount * RB
            elif t.side == "core_sell":
                q = t.amount / m.core_open[t_]
                core_sh -= q
                move -= q * m.core_close[t_] - t.amount
            elif t.side == "buy":
                j = col[t.code]
                q = t.amount * RB / m.aopen[t_, j]
                sh[j] += q
                move += q * m.adj[t_, j] - t.amount * RB
            else:
                j = col[t.code]
                px = m.adj[t_, j] if t.reason == "halt" else m.aopen[t_, j]
                q = t.amount / px
                sh[j] = max(sh[j] - q, 0.0) if abs(sh[j] - q) > 1e-12 * sh[j] else 0.0
                move -= q * m.adj[t_, j] - t.amount
        assert r.value[i] == pytest.approx(prev + move - cost, abs=1e-12)
        prev = r.value[i]


def test_determinism_and_seed_dependence():
    m = random_market(2, cand_p=0.08)
    cfg = Config(share=W, exit_rule="T15", rebuy=True, trend=True, seed=0)
    _same(simulate(m, cfg), simulate(m, cfg))
    runs = {tuple((t.date, t.code, t.side) for t in simulate(
        m, Config(share=W, exit_rule="T15", rebuy=True, trend=True, seed=s)).trades) for s in range(5)}
    assert len(runs) >= 2


def test_engine_does_not_mutate_the_market(rmarket):
    m = random_market(1)
    before = {f: np.copy(getattr(m, f)) for f in ("aopen", "adj", "cand", "core_open")}
    simulate(m, Config(share=W, exit_rule="SPLIT", rebuy=True, trend=True))
    for f, v in before.items():
        assert np.array_equal(getattr(m, f), v, equal_nan=f in ("aopen", "adj", "core_open"))
