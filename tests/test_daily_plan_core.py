from pathlib import Path

import pytest

from twsig import ledger
from twsig.daily import plan

EXACT = {**ledger.DEFAULT_SETTINGS, "whole_shares": False}
LIVE = dict(ledger.DEFAULT_SETTINGS)


def _buy(code, amount, price, date, kind):
    return {"code": code, "amount": amount, "price": price, "signal_date": date, "kind": kind}


def test_decide_free_slots_groups_and_auto():
    d = plan.decide(1000.0, 150.0, 0.2, {"1101", "1102"}, {"1103"}, ["1104"], ["1106", "1105"])
    assert d == {"cap_reached": False, "free": 2, "amount": 40.0, "rebuy": ["1104"], "entry": ["1105", "1106"],
                 "rebuy_slots": 1, "entry_slots": 1, "auto": ["1104"]}


def test_decide_cap_reached_offers_nothing():
    d = plan.decide(1000.0, 200.0, 0.2, {"1101"}, set(), ["1104"], ["1105"])
    assert d["cap_reached"] and d["free"] == 0 and d["rebuy"] == d["entry"] == d["auto"] == [] and d["amount"] == 40.0
    assert d["rebuy_slots"] == 0 and d["entry_slots"] == 0


def test_decide_drops_busy_codes_and_counts_a_double_candidate_as_rebuy():
    d = plan.decide(1000.0, 0.0, 0.2, {"1101"}, {"1102"}, ["1103", "1101"], ["1103", "1102", "1104"])
    assert d["rebuy"] == ["1103"] and d["entry"] == ["1104"] and d["auto"] == ["1103", "1104"]


def test_decide_oversubscribed_rebuy_leaves_no_entry_slots():
    d = plan.decide(1000.0, 0.0, 0.2, {"1101", "1102", "1103", "1104"}, set(), ["1106", "1105"], ["1107"])
    assert d["free"] == 1 and d["rebuy"] == ["1105", "1106"] and d["entry"] == ["1107"]
    assert d["rebuy_slots"] == 1 and d["entry_slots"] == 0 and d["auto"] == []


def test_decide_pending_that_is_also_held_counts_once():
    d = plan.decide(1000.0, 0.0, 0.2, {"1101"}, {"1101"}, [], [])
    assert d["free"] == 4


def test_settle_exact_sale_goes_to_core():
    r = plan.settle(0.0, 10.0, 100.0, True, [{"code": "1101", "shares": 5.0, "price": 20.0}], [], EXACT)
    assert [t["side"] for t in r["trades"]] == ["sell", "core_buy"]
    assert r["cash"] == 0.0 and r["core_shares"] == pytest.approx(10.0 + 99.5575 * 0.998575 / 100.0, rel=1e-12)


def test_settle_exact_purchase_funded_from_core():
    r = plan.settle(100.0, 10.0, 100.0, True, [], [_buy("1101", 300.0, 50.0, "2020-01-02", "entry")], EXACT)
    buy = [t for t in r["trades"] if t["side"] == "buy"][0]
    assert buy["amount"] == pytest.approx(100.0 + 200.0 * (1 - 0.001425 - 0.001), rel=1e-12)   # 299.515
    assert buy["shares"] == pytest.approx(buy["amount"] * (1 - 0.001425) / 50.0, rel=1e-12)
    assert buy["cost"] == pytest.approx(buy["amount"] * 0.001425, rel=1e-12)
    fund = [t for t in r["trades"] if t["side"] == "core_sell"][0]
    assert fund["reason"] == "fund" and fund["amount"] == pytest.approx(200.0) and fund["shares"] == pytest.approx(2.0)
    assert r["core_shares"] == pytest.approx(8.0) and r["cash"] == 0.0


def test_settle_trend_out_sells_core_and_keeps_cash():
    r = plan.settle(5.0, 10.0, 100.0, False, [], [], EXACT)
    assert [(t["side"], t["reason"]) for t in r["trades"]] == [("core_sell", "trend")]
    assert r["core_shares"] == 0.0 and r["cash"] == pytest.approx(5.0 + 1000.0 * (1 - 0.001425 - 0.001), rel=1e-12)


def test_settle_without_a_core_price_uses_cash_only():
    r = plan.settle(100.0, 10.0, None, True, [], [_buy("1101", 300.0, 50.0, "2020-01-02", "entry")], EXACT)
    assert [t["side"] for t in r["trades"]] == ["buy"]
    assert r["trades"][0]["amount"] == 100.0 and r["cash"] == 0.0 and r["core_shares"] == 10.0


def test_settle_zero_money_means_no_purchase():
    r = plan.settle(0.0, 0.0, 100.0, True, [], [_buy("1101", 300.0, 50.0, "2020-01-02", "entry")], EXACT)
    assert r["trades"] == [] and r["cash"] == 0.0 and r["core_shares"] == 0.0


def test_settle_orders_purchases_by_signal_date_rebuy_then_code():
    buys = [_buy("1103", 60.0, 10.0, "2020-01-03", "entry"), _buy("1102", 60.0, 10.0, "2020-01-02", "entry"),
            _buy("1105", 60.0, 10.0, "2020-01-02", "rebuy"), _buy("1101", 60.0, 10.0, "2020-01-02", "entry")]
    r = plan.settle(100.0, 0.0, None, True, [], buys, EXACT)
    assert [(t["code"], t["amount"], t["reason"]) for t in r["trades"]] == [("1105", 60.0, "rebuy"),
                                                                           ("1101", 40.0, "entry")]


def test_settle_sells_in_code_order_before_buys():
    sells = [{"code": "1102", "shares": 1.0, "price": 10.0}, {"code": "1101", "shares": 1.0, "price": 10.0}]
    r = plan.settle(0.0, 0.0, None, True, sells, [_buy("1103", 15.0, 10.0, "2020-01-02", "entry")], EXACT)
    assert [(t["side"], t["code"]) for t in r["trades"]] == [("sell", "1101"), ("sell", "1102"), ("buy", "1103")]


def test_settle_live_whole_shares_and_minimum_fee():
    r = plan.settle(6135.0, 0.0, None, True, [], [_buy("2313", 6135.0, 184.5, "2026-11-27", "entry")], LIVE)
    buy = r["trades"][0]
    assert buy["shares"] == 33 and buy["cost"] == 20 and r["cash"] == pytest.approx(6135.0 - 33 * 184.5 - 20)


def test_settle_live_sale_costs_are_floored():
    r = plan.settle(0.0, 0.0, None, False, [{"code": "2327", "shares": 160, "price": 344.0}], [], LIVE)
    assert r["trades"][0]["cost"] == 78 + 165 and r["cash"] == 55040 - 243


def test_settle_live_core_buy_and_min_order():
    r = plan.settle(137000.0, 0.0, 92.4, True, [], [], LIVE)
    assert r["trades"][0]["shares"] == 1480
    assert plan.settle(999.0, 0.0, 92.4, True, [], [], LIVE)["trades"] == []


def test_settle_live_shortfall_sells_the_fewest_whole_core_shares():
    r = plan.settle(1000.0, 500, 100.0, True, [], [_buy("2313", 10000.0, 100.0, "2026-11-27", "entry")], LIVE)
    fund = r["trades"][0]
    assert fund["side"] == "core_sell" and fund["reason"] == "fund"
    assert r["trades"][1]["shares"] == 99                      # 99 shares + fee 20 = 9920 fit in the amount
    short = 9920.0 - 1000.0                                    # only that cost is funded
    n = fund["shares"]
    net = lambda k: k * 100.0 - max(20, int(k * 100.0 * 0.001425)) - int(k * 100.0 * 0.001)
    assert net(n) >= short > net(n - 1)
    assert r["core_shares"] == 500 - n


def test_plan_module_has_no_pandas_or_numpy():
    lines = Path(plan.__file__).read_text().splitlines()
    imports = [l for l in lines if l.startswith(("import ", "from "))]
    assert imports and not any("pandas" in l or "numpy" in l for l in imports)


def test_free_slots_counts_held_and_waiting_not_yet_held():
    assert plan.free_slots([], []) == 5
    assert plan.free_slots(["a", "b"], ["c"]) == 2
    assert plan.free_slots(["a", "b"], ["b", "c"]) == 2          # a waiting purchase already held counts once
    assert plan.free_slots(list("abcde"), ["f"]) == 0
    assert plan.free_slots(list("abcdefg"), []) == 0


# ---- whole-share purchases: sized to the amount first, then only that cost is funded

def _net_core(k, price=92.4):
    g = k * price
    return g - max(20, int(g * 0.001425)) - int(g * 0.001)


def test_live_purchase_is_sized_before_it_is_funded():
    r = plan.settle(0.0, 1000, 92.4, True, [], [_buy("2330", 6134.0, 2180.0, "2026-11-27", "entry")], LIVE)
    assert [(t["side"], t["shares"]) for t in r["trades"]] == [("core_sell", 48), ("buy", 2)]
    assert r["trades"][1]["amount"] + r["trades"][1]["cost"] == 4380 <= 6134
    assert _net_core(48) >= 4380 > _net_core(47)                       # the fewest 0050 shares that pay for it
    assert r["core_shares"] == 952 and r["cash"] == pytest.approx(_net_core(48) - 4380)


def test_live_purchase_never_spends_more_than_the_amount():
    r = plan.settle(0.0, 1000, 92.4, True, [], [_buy("1802", 6134.0, 30.0, "2026-11-27", "entry")], LIVE)
    buy = [t for t in r["trades"] if t["side"] == "buy"][0]
    assert buy["shares"] == 203 and buy["amount"] + buy["cost"] == 6110 <= 6134
    fund = r["trades"][0]
    assert fund["side"] == "core_sell" and _net_core(fund["shares"]) >= 6110 > _net_core(fund["shares"] - 1)
    assert [t["side"] for t in r["trades"]] == ["core_sell", "buy"]
    # cash between the cost and the amount: no 0050 is sold at all
    r = plan.settle(6120.0, 1000, 92.4, True, [], [_buy("1802", 6134.0, 30.0, "2026-11-27", "entry")], LIVE)
    assert [(t["side"], t["shares"]) for t in r["trades"]] == [("buy", 203)] and r["core_shares"] == 1000
    assert r["cash"] == pytest.approx(10.0)


def test_live_purchase_the_core_cannot_fully_fund_is_reduced():
    r = plan.settle(0.0, 30, 92.4, True, [], [_buy("2330", 6134.0, 2180.0, "2026-11-27", "entry")], LIVE)
    assert [(t["side"], t["shares"]) for t in r["trades"]] == [("core_sell", 25), ("buy", 1)]
    assert _net_core(25) >= 2200 > _net_core(24)
    assert r["core_shares"] == 5 and r["cash"] == pytest.approx(_net_core(25) - 2200)


def test_live_purchase_that_cannot_buy_one_share_sells_nothing():
    for cash, core, amount in ((100.0, 10, 6134.0), (0.0, 1000, 2000.0)):
        r = plan.settle(cash, core, 92.4, True, [], [_buy("2330", amount, 2180.0, "2026-11-27", "entry")], LIVE)
        assert r["trades"] == [] and r["core_shares"] == core and r["cash"] == cash
    r = plan.settle(500.0, 0, None, True, [], [_buy("2330", 6134.0, 2180.0, "2026-11-27", "entry")], LIVE)
    assert r["trades"] == [] and r["cash"] == 500.0


def test_live_trend_sale_sells_every_core_share_and_buys_none_back():
    r = plan.settle(0.0, 100, 92.4, False, [], [_buy("1802", 6134.0, 30.0, "2026-11-27", "entry")], LIVE)
    assert [(t["side"], t["reason"], t["shares"]) for t in r["trades"]] == [("core_sell", "trend", 100),
                                                                          ("buy", "entry", 203)]
    assert r["trades"][0]["cost"] == 20 + 9 and r["core_shares"] == 0
    assert r["cash"] == pytest.approx(9240 - 29 - 6110)


def test_live_settlement_never_sells_and_buys_0050_at_one_open():
    cases = [(0.0, 1000, [_buy("2330", 6134.0, 2180.0, "d", "entry")]),
             (0.0, 1000, [_buy("1802", 6134.0, 30.0, "d", "entry"), _buy("2330", 6134.0, 2180.0, "d", "entry")]),
             (3000.0, 30, [_buy("2330", 6134.0, 2180.0, "d", "entry")]),
             (1500.0, 500, [_buy("2330", 6134.0, 2180.0, "d", "rebuy"), _buy("2449", 6134.0, 184.0, "d", "entry")])]
    for cash, core, buys in cases:
        for fee_min in (20, 0):
            r = plan.settle(cash, core, 92.4, True, [], buys, {**LIVE, "fee_min": fee_min, "min_order": 0})
            sides = {t["side"] for t in r["trades"]}
            assert not {"core_sell", "core_buy"} <= sides, (cash, core, buys, r["trades"])
            for t in r["trades"]:
                if t["side"] == "buy":
                    assert t["amount"] + t["cost"] <= 6134.0
