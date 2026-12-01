import copy
import subprocess
import sys

import pytest
from desk_helpers import PYTHONPATH_SRC, buy, ev, events_for, pick, sell

from twsig import ledger
from twsig.daily import plan, view

D = "2026-11-27"
S = ledger.DEFAULT_SETTINGS

PLAN = {
    "format": 1, "date": D, "final": True, "provisional": False, "rules_version": "r1",
    "data_through": D, "settings": dict(S),
    "totals": {"cash": 74325.0, "core": 0.0, "stocks": 79025.0, "other": 0.0, "total": 153350.0},
    "core": {"code": "0050", "name": "元大台灣50", "close": 92.4, "shares": 0,
             "out_same_month": False, "out_next_month": True, "level": "回測"},
    "sells": [
        {"code": "2327", "name": "國巨", "market": "twse", "lots": ["L1"], "shares": 160, "close": 344.0,
         "amount": 55040.0, "signal_date": D, "breached_at_entry": False, "tested": True,
         "basis": "rules.exit", "level": "回測"},
        {"code": "2313", "name": "華通", "market": "twse", "lots": ["L2"], "shares": 130, "close": 184.5,
         "amount": 23985.0, "signal_date": "2026-11-26", "breached_at_entry": False, "tested": True,
         "basis": "rules.exit", "level": "回測"},
    ],
    "held": ["2313", "2327"], "pending": [],
    "slots": {"max": 5, "held": 2, "pending": 0, "free": 1, "cap_reached": False, "amount": 6134.0,
              "rebuy_slots": 0, "entry_slots": 1},
    "candidates": [{"code": "1802", "name": "台玻", "market": "twse", "kind": "entry", "close": 30.0,
                    "rank_pct": 0.9, "basis": plan.ENTRY_BASIS, "level": plan.SUBSTITUTE, "tested": True,
                    "auto": True}],
    "actions": [], "issues": [], "closes": {"2313": 184.5, "2327": 344.0}, "others": [],
    "shaken_out_share": [0.5, 0.3],
}

BASE = [ev("cash", "2026-10-01", amount=74325.0, note="start"),
        ev("open", "2026-10-01", lot="L1", code="2327", shares=160, cost=330.0, buy_date="2026-09-01"),
        ev("open", "2026-10-01", lot="L2", code="2313", shares=130, cost=180.0, buy_date="2026-09-02")]
CORE_LOT = ev("open", "2026-10-01", lot="C1", code="0050", shares=100, cost=90.0, buy_date="2026-09-03")


def book(*more):
    return ledger.book(events_for(*BASE, *more))


def ids(v):
    return [i["id"] for i in v["items"]]


def test_items_follow_the_settlement_order():
    v = view.build(PLAN, book(), "2026-11-30")
    assert ids(v) == ["sell:2313", "sell:2327", "buy:1802", "core"]
    core = v["items"][-1]
    assert core["action"] == "buy" and core["reason"] == "proceeds" and core["code"] == "0050"
    assert core["price"] == 92.4 and core["basis"] == "rules.core" and core["level"] == ""
    s = v["items"][1]
    assert (s["code"], s["name"], s["shares"], s["price"], s["reason"]) == ("2327", "國巨", 160, 344.0, "exit")
    assert (s["basis"], s["level"], s["tested"], s["signal_date"]) == ("rules.exit", "回測", True, D)
    b = v["items"][2]
    assert (b["action"], b["reason"], b["shares"], b["price"], b["name"]) == ("buy", "entry", 203, 30.0, "台玻")
    assert (b["basis"], b["level"]) == (plan.ENTRY_BASIS, plan.SUBSTITUTE)
    assert v["format"] == 1 and v["plan_date"] == D and v["for_open"] == "2026-11-30"
    assert v["final"] is True and v["provisional"] is False and v["core_out"] is False
    assert v["est_cost"] == pytest.approx(sum(i["cost"] for i in v["items"])) and v["has_sells"] is True
    assert v["shaken_out_share"] == [0.5, 0.3]
    assert v["slots"] == {"free": 2, "rebuy_left": 0, "entry_left": 0, "amount": 6134.0}
    c = v["candidates"][0]
    assert c["code"] == "1802" and c["picked"] is True and c["can_pick"] is False
    assert v["done"] == [] and v["skipped"] == []


def test_new_month_uses_the_month_end_branch():
    v = view.build(PLAN, book(CORE_LOT), "2026-12-01")
    assert v["core_out"] and v["items"][0]["id"] == "core" and v["items"][0]["reason"] == "trend"
    assert v["items"][0]["shares"] == 100 and v["items"][0]["basis"] == "rules.trend"
    assert v["items"][0]["level"] == "回測"
    assert all(i["id"] != "core" or i["action"] == "sell" for i in v["items"])      # nothing buys 0050 now
    assert ids(v) == ["core", "sell:2313", "sell:2327", "buy:1802"]
    v = view.build(PLAN, book(), "2026-12-01")
    assert v["core_out"] and "core" not in ids(v)                                     # empty-handed: no 0050 at all


def test_recorded_fill_moves_the_item_to_done_and_reprices_the_core_line():
    before = view.build(PLAN, book(), "2026-11-30")
    bk = book(sell("2327", D, 160, 340.0, fee=20, tax=163))
    v = view.build(PLAN, bk, "2026-11-30")
    assert "sell:2327" not in ids(v) and v["done"] == ["sell:2327"]
    want = plan.settle(bk["cash"], 0, 92.4, True,
                       [{"code": "2313", "shares": 130, "price": 184.5}],
                       [{"code": "1802", "kind": "entry", "amount": 6134.0, "price": 30.0, "signal_date": D}], S)
    assert v["items"][-1]["shares"] == want["trades"][-1]["shares"]
    assert v["items"][-1]["shares"] != before["items"][-1]["shares"]
    # a partial fill: the item keeps the shares still held
    v = view.build(PLAN, book(sell("2327", D, 60, 340.0)), "2026-11-30")
    assert [i["shares"] for i in v["items"] if i["id"] == "sell:2327"] == [100]
    assert v["done"] == []


def test_skip_hides_the_sale_for_this_plan_only():
    bk = book(ev("skip", D, code="2327", plan_date=D))
    v = view.build(PLAN, bk, "2026-11-30")
    assert "sell:2327" in v["skipped"] and "sell:2327" not in ids(v) and v["done"] == []
    nxt = {**PLAN, "date": "2026-11-30"}
    assert "sell:2327" in ids(view.build(nxt, bk, "2026-12-01"))                     # the next day lists it again
    assert view.build(nxt, bk, "2026-12-01")["skipped"] == []


def test_self_managed_sale_is_dropped():
    v = view.build(PLAN, book(ev("manage", D, code="2327", mode="self")), "2026-11-30")
    assert "sell:2327" not in ids(v) and "sell:2327" not in v["done"] + v["skipped"]
    assert "sell:2313" in ids(v)


def test_unpick_removes_an_auto_candidate():
    v = view.build(PLAN, book(ev("pick", D, code="1802", plan_date=D, kind="entry", amount=6134.0, by="auto", idea=None), ev("unpick", D, code="1802", plan_date=D)), "2026-11-30")
    assert "buy:1802" not in ids(v)
    c = v["candidates"][0]
    assert c["picked"] is False and c["can_pick"] is True and v["slots"]["entry_left"] == 1
    assert v["slots"]["free"] == 3
    # a pick of the user's own takes the place of the automatic one, with the user's amount
    v = view.build(PLAN, book(pick("1802", D, amount=3000.0)), "2026-11-30")
    b = [i for i in v["items"] if i["id"] == "buy:1802"][0]
    assert b["shares"] == 99 and v["candidates"][0]["picked"] is True


def test_recorded_buy_is_done_and_not_planned_again():
    bk = book(buy("N1", "1802", D, 200, 30.5, kind="entry", plan_date=D))
    v = view.build(PLAN, bk, "2026-11-30")
    assert "buy:1802" in v["done"] and "buy:1802" not in ids(v)
    assert v["candidates"][0]["picked"] is True and v["slots"]["entry_left"] == 0
    assert v["slots"]["free"] == 2                                                  # 3 stocks held now


def test_pending_buy_from_an_earlier_day():
    p = copy.deepcopy(PLAN)
    p["pending"] = [{"code": "1101", "name": "台泥", "kind": "rebuy", "amount": 6000.0,
                     "signal_date": "2026-11-26", "close": 100.0, "sessions_left": 3, "idea": None,
                     "basis": "rules.exit.rebuy", "level": "參考"}]
    p["candidates"] = []
    v = view.build(p, book(), "2026-11-30")
    b = [i for i in v["items"] if i["id"] == "buy:1101"][0]
    assert (b["reason"], b["shares"], b["signal_date"], b["sessions_left"]) == ("rebuy", 59, "2026-11-26", 3)
    assert (b["basis"], b["level"], b["source"]) == ("rules.exit.rebuy", "參考", None)      # the plan row's
    assert v["slots"]["free"] == 2
    bk = book(buy("N2", "1101", D, 59, 100.0, kind="rebuy", plan_date="2026-11-26"))
    v = view.build(p, bk, "2026-11-30")
    assert "buy:1101" in v["done"] and "buy:1101" not in ids(v)


def test_an_unpicked_pending_buy_is_neither_listed_nor_counted():
    p = copy.deepcopy(PLAN)
    p["pending"] = [{"code": "1101", "name": "台泥", "kind": "rebuy", "amount": 6000.0,
                     "signal_date": "2026-11-26", "close": 100.0, "sessions_left": 3, "idea": None,
                     "basis": "rules.exit.rebuy", "level": "參考"}]
    p["candidates"] = []
    without = {**copy.deepcopy(p), "pending": []}
    picked = pick("1101", "2026-11-26", kind="rebuy", amount=6000.0, by="auto", date="2026-11-26")
    unpicked = ev("unpick", D, code="1101", plan_date="2026-11-26")
    listed = view.build(p, book(CORE_LOT, picked), "2026-11-30")
    assert "buy:1101" in ids(listed)
    v = view.build(p, book(CORE_LOT, picked, unpicked), "2026-11-30")
    assert "buy:1101" not in ids(v) and "buy:1101" not in v["done"]
    assert v["slots"]["free"] == listed["slots"]["free"] + 1
    assert all(i["reason"] != "fund" for i in v["items"])
    base = view.build(without, book(CORE_LOT, picked, unpicked), "2026-11-30")
    assert v["items"] == base["items"] and v["allocation"] == base["allocation"] and v["slots"] == base["slots"]
    # cancelled, then bought anyway: the purchase is done
    bought = buy("N2", "1101", D, 59, 100.0, kind="rebuy", plan_date="2026-11-26")
    v = view.build(p, book(CORE_LOT, picked, unpicked, bought), "2026-11-30")
    assert "buy:1101" in v["done"] and "buy:1101" not in ids(v)


def test_allocation_sums_to_one_before_and_after():
    v = view.build(PLAN, book(CORE_LOT), "2026-12-01")
    for side in ("now", "after"):
        a = v["allocation"][side]
        assert set(a) == {"stocks", "core", "cash", "other"}
        assert sum(a.values()) == pytest.approx(1.0)
    now = v["allocation"]["now"]
    total = 74325.0 + 79025.0 + 100 * 92.4
    assert now["stocks"] == pytest.approx(79025.0 / total) and now["core"] == pytest.approx(9240.0 / total)
    after = v["allocation"]["after"]
    assert after["core"] == 0.0 and after["cash"] > now["cash"] and after["stocks"] < now["stocks"]
    # exact values: the settlement of test_items_follow_the_settlement_order (core 1587 shares, cash 45.20 left)
    a = view.build(PLAN, book(), "2026-11-30")["allocation"]["after"]
    total = 45.2 + 1587 * 92.4 + 203 * 30.0
    assert a["cash"] == pytest.approx(45.2 / total) and a["core"] == pytest.approx(1587 * 92.4 / total)
    assert a["stocks"] == pytest.approx(6090.0 / total) and a["other"] == 0.0
    # other assets count at the plan's value; a code bought after the plan date counts at its buy price
    p = {**PLAN, "others": [{"key": "bond", "name": "債", "value": 100000.0}]}
    v = view.build(p, book(buy("N3", "1101", D, 10, 100.0)), "2026-11-30")
    assert v["allocation"]["now"]["other"] == pytest.approx(100000.0 / (73305.0 + 79025.0 + 1000.0 + 100000.0))
    assert sum(v["allocation"]["after"].values()) == pytest.approx(1.0)


def test_core_line_absent_below_min_order():
    p = {**PLAN, "sells": [], "candidates": [], "closes": {}}
    bk = ledger.book(events_for(ev("cash", "2026-10-01", amount=500.0, note="s")))
    v = view.build(p, bk, "2026-11-30")
    assert v["items"] == [] and v["est_cost"] == 0 and v["has_sells"] is False
    assert v["allocation"]["now"]["cash"] == 1.0
    # a 0050 sale alone is not a stock sale
    q = {**p, "core": {**p["core"], "shares": 100}}
    v = view.build(q, ledger.book(events_for(ev("cash", "2026-10-01", amount=500.0, note="s"), CORE_LOT)),
                   "2026-12-01")
    assert ids(v) == ["core"] and v["has_sells"] is False
    bk = ledger.book(events_for(ev("cash", "2026-10-01", amount=5000.0, note="s")))
    assert ids(view.build(p, bk, "2026-11-30")) == ["core"]


def test_can_pick_rules():
    p = copy.deepcopy(PLAN)
    p["candidates"].append({"code": "1101", "name": "台泥", "market": "twse", "kind": "rebuy", "close": 100.0,
                            "rank_pct": None, "basis": "rules.exit.rebuy", "level": "x", "tested": True,
                            "auto": False})
    p["slots"].update(rebuy_slots=0, entry_slots=1)
    bk = book(ev("idea", D, id="I1", code="2002", source="x", reason="y", wrong_if="z"))
    bk_un = book(ev("unpick", D, code="1802", plan_date=D))
    assert view.can_pick(p, bk_un, "1802", "entry") is None
    assert "not a candidate" in view.can_pick(p, bk, "9999", "entry")
    assert "kind" in view.can_pick(p, bk, "1802", "rebuy")
    assert view.can_pick(p, bk, "1802", "entry") == "1802 is already picked"           # auto-picked
    assert "no slot" in view.can_pick(p, bk, "1101", "rebuy")
    assert view.can_pick(p, bk, "2002", "idea") is None
    assert "not an idea" in view.can_pick(p, bk, "2003", "idea")
    assert "held" in view.can_pick(p, book(ev("idea", D, id="I2", code="2327", source="x", reason="y",
                                              wrong_if="z")), "2327", "idea")
    capped = {**p, "slots": {**p["slots"], "cap_reached": True}}
    assert "cap" in view.can_pick(capped, bk, "2002", "idea")
    assert "kind" in view.can_pick(p, bk, "2002", "manual")
    bk2 = book(ev("idea", D, id="I1", code="2002", source="x", reason="y", wrong_if="z"),
               pick("2002", D, kind="idea", amount=5000.0, idea="I1"))
    assert view.can_pick(p, bk2, "2002", "idea") == "2002 is already picked or pending"
    more = [ev("open", D, lot=f"X{i}", code=f"233{i}", shares=1, cost=10.0, buy_date=D) for i in range(3)]
    full = book(*more, ev("idea", D, id="I1", code="2002", source="x", reason="y", wrong_if="z"))
    assert "no free slot" in view.can_pick(p, full, "2002", "idea")                   # five stocks held


def test_view_modules_do_not_import_pandas():
    out = subprocess.run([sys.executable, "-c",
                          "import sys; import twsig.daily.view, twsig.ledger, twsig.calendar, twsig.extra, twsig.anchor; "
                          "print('pandas' in sys.modules, 'numpy' in sys.modules)"],
                         capture_output=True, text=True, env=PYTHONPATH_SRC)
    assert out.stdout.split() == ["False", "False"], out.stderr


def test_idea_pick_is_priced_from_the_plans_closes():
    idea = ev("idea", D, id="I1", code="2002", source="x", reason="y", wrong_if="z")
    p = {**PLAN, "candidates": [], "closes": {**PLAN["closes"], "2002": 25.0}}
    bk = book(idea, pick("2002", D, kind="idea", amount=5000.0, idea="I1"))
    b = [i for i in view.build(p, bk, "2026-11-30")["items"] if i["id"] == "buy:2002"][0]
    assert (b["shares"], b["price"], b["basis"], b["level"]) == (199, 25.0, "idea", "點子")
    assert b["source"] == "x" and b["tested"] is None                       # the idea's source from the ledger
    assert all(i["source"] is None for i in view.build(p, bk, "2026-11-30")["items"] if i["id"] != "buy:2002")
    # a waiting purchase from an idea also carries the idea's source
    q = {**p, "pending": [{"code": "2002", "name": "", "kind": "idea", "amount": 5000.0, "signal_date": "2026-11-26",
                           "close": 25.0, "sessions_left": 3, "idea": "I1", "basis": "idea", "level": "點子"}]}
    w = [i for i in view.build(q, book(idea), "2026-11-30")["items"] if i["id"] == "buy:2002"][0]
    assert (w["source"], w["basis"], w["level"], w["sessions_left"]) == ("x", "idea", "點子", 3)
    v = view.build(PLAN, bk, "2026-11-30")
    assert "buy:2002" not in ids(v) and {"code": "2002", "status": "no_price"} in v["issues"]


def test_whole_shares_are_enforced_whatever_the_plan_says():
    p = {**PLAN, "settings": {**S, "whole_shares": False}}
    v = view.build(p, book(), "2026-11-30")
    assert ids(v) == ["sell:2313", "sell:2327", "buy:1802", "core"]
    assert all(float(i["shares"]).is_integer() for i in v["items"])
    assert v["items"] == view.build(PLAN, book(), "2026-11-30")["items"]


def test_pick_then_buy_moves_the_item_to_done_and_reprices_the_core_line():
    p = {**PLAN, "sells": [], "held": [], "candidates": [{**PLAN["candidates"][0], "auto": False}]}
    one = [{"code": "1802", "kind": "entry", "amount": 5000.0, "price": 30.0, "signal_date": D}]

    def core_shares(bk, buys):
        return plan.settle(bk["cash"], 0, 92.4, True, [], buys, S)["trades"][-1]["shares"]
    bk = book()
    v = view.build(p, bk, "2026-11-30")
    assert ids(v) == ["core"] and v["items"][0]["shares"] == core_shares(bk, [])
    bk = book(pick("1802", D, amount=5000.0))
    v = view.build(p, bk, "2026-11-30")
    assert ids(v) == ["buy:1802", "core"] and v["done"] == []
    assert v["items"][0]["shares"] == 166 and v["items"][0]["amount"] == 4980.0
    assert v["items"][1]["shares"] == core_shares(bk, one)
    bk = book(pick("1802", D, amount=5000.0), buy("N1", "1802", D, 166, 30.0, kind="entry", plan_date=D))
    v = view.build(p, bk, "2026-11-30")
    assert ids(v) == ["core"] and v["done"] == ["buy:1802"]
    assert v["items"][0]["shares"] == core_shares(bk, [])


def test_one_open_never_lists_two_0050_lines():
    def world(cash, core, close, trend_out=False, sells=()):
        cand = {**PLAN["candidates"][0], "code": "2330", "name": "台積電", "close": close}
        p = {**PLAN, "sells": [s for s in PLAN["sells"] if s["code"] in sells], "candidates": [cand],
             "core": {**PLAN["core"], "out_same_month": trend_out}}
        evs = [ev("cash", "2026-10-01", amount=cash, note="s")] if cash else []
        evs += [e for e in BASE[1:] if e["code"] in sells]
        evs += [ev("open", "2026-10-01", lot="C1", code="0050", shares=core, cost=90.0, buy_date=None)]
        return p, ledger.book(events_for(*evs))

    cases = [(0, 1000, 2180.0, False, ()), (0, 1000, 30.0, False, ()), (100.0, 10, 2180.0, False, ()),
             (0, 30, 2180.0, False, ()), (0, 100, 30.0, True, ()), (0, 1000, 2180.0, False, ("2313",)),
             (3000.0, 500, 184.0, False, ("2327",))]
    for cash, core, close, out, sells in cases:
        p, bk = world(cash, core, close, out, sells)
        v = view.build(p, bk, "2026-11-30")
        assert len([i for i in v["items"] if i["code"] == "0050"]) <= 1, (cash, core, close, ids(v))
        assert all(i["amount"] + i["cost"] <= 6134.0 for i in v["items"] if i["id"] == "buy:2330")
    p, bk = world(0, 1000, 2180.0)
    v = view.build(p, bk, "2026-11-30")
    assert [(i["id"], i["action"], i["reason"], i["shares"]) for i in v["items"]] == \
        [("core", "sell", "fund", 48), ("buy:2330", "buy", "entry", 2)]


def test_a_purchase_of_a_code_held_now_is_done_whatever_the_buys_source():
    bk = book(buy("N1", "1802", D, 200, 30.5))                                 # manual, plan_date null
    v = view.build(PLAN, bk, "2026-11-30")
    assert "buy:1802" not in ids(v) and v["done"] == ["buy:1802"]
    assert v["candidates"][0]["picked"] is True and v["candidates"][0]["can_pick"] is False
    assert v["slots"]["entry_left"] == 0
    p = copy.deepcopy(PLAN)
    p["pending"] = [{"code": "1101", "name": "台泥", "kind": "rebuy", "amount": 6000.0, "signal_date": "2026-11-26",
                     "close": 100.0, "sessions_left": 3, "idea": None, "basis": "rules.exit.rebuy", "level": "參考"}]
    v = view.build(p, book(buy("N2", "1101", D, 59, 100.0, kind="rebuy", plan_date=None)), "2026-11-30")
    assert "buy:1101" in v["done"] and "buy:1101" not in ids(v)
    idea = ev("idea", D, id="I1", code="2002", source="x", reason="y", wrong_if="z")
    q = {**PLAN, "candidates": [], "closes": {**PLAN["closes"], "2002": 25.0}}
    v = view.build(q, book(idea, pick("2002", D, kind="idea", amount=5000.0, idea="I1"), buy("N3", "2002", D, 100, 25.0)),
                   "2026-11-30")
    assert "buy:2002" in v["done"] and "buy:2002" not in ids(v)


L9 = ev("open", "2026-11-01", lot="L9", code="2327", shares=50, cost=340.0, buy_date="2026-11-01")


def test_a_sale_is_decided_lot_by_lot():
    # the reviewer's probe: the plan named L1 only; L1 sold in full, a newer unbreached L9 held
    v = view.build(PLAN, book(L9, sell("2327", D, 160, 340.0)), "2026-11-30")
    assert v["done"] == ["sell:2327"] and "sell:2327" not in ids(v) and v["issues"] == []
    # a partial sale of L1 with L9 held: only what is left of L1
    v = view.build(PLAN, book(L9, sell("2327", D, 100, 340.0)), "2026-11-30")
    assert [(i["id"], i["shares"]) for i in v["items"] if i["action"] == "sell" and i["code"] == "2327"] == \
        [("sell:2327", 60)] and v["issues"] == []
    # a row of two lots, one sold and one untouched: the untouched lot's shares
    p = copy.deepcopy(PLAN)
    p["sells"][0].update(lots=["L1", "L9"], shares=210)
    v = view.build(p, book(L9, sell("2327", D, 160, 340.0)), "2026-11-30")
    assert [i["shares"] for i in v["items"] if i["id"] == "sell:2327"] == [50] and v["done"] == []
    assert v["issues"] == []


def test_a_sale_is_done_only_when_the_code_has_no_shares_left():
    # an entry corrected by void + re-entry: the plan's lot vanished, the shares are not; capped at the row's
    bk = book(ev("void", D, target=2),
              ev("open", D, lot="L1b", code="2327", shares=150, cost=330.0, buy_date="2026-09-01"))
    v = view.build(PLAN, bk, "2026-11-30")
    assert "sell:2327" not in v["done"]
    s = [i for i in v["items"] if i["id"] == "sell:2327"][0]
    assert s["shares"] == 150 and {"code": "2327", "status": "changed_since_plan"} in v["issues"]
    big = book(ev("void", D, target=2),
               ev("open", D, lot="L1b", code="2327", shares=200, cost=330.0, buy_date="2026-09-01"))
    assert [i["shares"] for i in view.build(PLAN, big, "2026-11-30")["items"] if i["id"] == "sell:2327"] == [160]
    # a voided lot with nothing else held: the sale is gone, neither listed nor done
    v = view.build(PLAN, book(ev("void", D, target=2)), "2026-11-30")
    assert "sell:2327" not in ids(v) + v["done"] + v["skipped"] and v["issues"] == []
    # ...but a skip or a self-managed mark still applies to it
    assert "sell:2327" in view.build(PLAN, book(ev("void", D, target=2),
                                                ev("open", D, lot="L1b", code="2327", shares=150, cost=330.0,
                                                   buy_date=None),
                                                ev("skip", D, code="2327", plan_date=D)), "2026-11-30")["skipped"]
    m = view.build(PLAN, book(ev("void", D, target=2),
                              ev("open", D, lot="L1b", code="2327", shares=150, cost=330.0, buy_date=None),
                              ev("manage", D, code="2327", mode="self")), "2026-11-30")
    assert "sell:2327" not in ids(m) + m["done"] + m["skipped"]
    assert {"code": "2327", "status": "changed_since_plan"} not in m["issues"]
    # a partial sale lists the shares left; a full sale is done
    v = view.build(PLAN, book(sell("2327", D, 100, 340.0)), "2026-11-30")
    assert [i["shares"] for i in v["items"] if i["id"] == "sell:2327"] == [60] and v["done"] == []
    assert v["issues"] == []
    v = view.build(PLAN, book(sell("2327", D, 160, 340.0)), "2026-11-30")
    assert v["done"] == ["sell:2327"] and "sell:2327" not in ids(v) and v["issues"] == []


def two_lot_plan(with_lot_shares=True):
    p = copy.deepcopy(PLAN)
    p["sells"][0].update(lots=["L1", "L9"], shares=210)
    if with_lot_shares:
        p["sells"][0]["lot_shares"] = {"L1": 160, "L9": 50}
    return p


L1B = ev("open", D, lot="L1b", code="2327", shares=160, cost=330.0, buy_date="2026-09-01")


def item(v, i):
    return [x for x in v["items"] if x["id"] == i][0]


def test_one_lot_voided_and_reentered_while_the_other_is_open():
    bk = book(L9, ev("void", D, target=2), L1B)
    v = view.build(two_lot_plan(), bk, "2026-11-30")
    assert item(v, "sell:2327")["shares"] == 210
    assert {"code": "2327", "status": "changed_since_plan"} in v["issues"]
    assert v["done"] == []


def test_the_cap_does_not_count_shares_already_sold_from_the_row():
    other = ev("open", D, lot="L7", code="2327", shares=300, cost=330.0, buy_date="2026-11-15")
    bk = book(L9, other, ev("void", D, target=2), sell("2327", D, 50, 340.0))   # sells L9 (earliest buy date first)
    assert "L9" in bk["closed_lots"]
    v = view.build(two_lot_plan(), bk, "2026-11-30")
    assert item(v, "sell:2327")["shares"] == 160
    assert {"code": "2327", "status": "changed_since_plan"} in v["issues"]


def test_voided_reentered_and_sold_out_is_done():
    bk = book(ev("void", D, target=2), L1B, sell("2327", "2026-11-30", 160, 340.0))
    assert "L1b" in bk["closed_lots"]
    v = view.build(PLAN, bk, "2026-11-30")
    assert v["done"] == ["sell:2327"] and "sell:2327" not in ids(v)
    # a sale from before the plan day is no answer to this plan
    early = ev("open", "2026-11-10", lot="L1b", code="2327", shares=160, cost=330.0, buy_date="2026-09-01")
    old = book(ev("void", "2026-11-10", target=2), early, sell("2327", "2026-11-20", 160, 340.0))
    v = view.build(PLAN, old, "2026-11-30")
    assert "sell:2327" not in ids(v) + v["done"] + v["skipped"]


def test_voided_and_never_held_again_is_in_no_list():
    v = view.build(PLAN, book(ev("void", D, target=2)), "2026-11-30")
    assert "sell:2327" not in ids(v) + v["done"] + v["skipped"] and v["issues"] == []


def test_a_plan_file_without_lot_shares_still_works():
    bk = book(L9, ev("void", D, target=2), L1B)
    v = view.build(two_lot_plan(with_lot_shares=False), bk, "2026-11-30")
    # to fill = shares 210 - the 50 still in L9 = 160; capped by the 160 held outside the row
    assert item(v, "sell:2327")["shares"] == 210
    assert {"code": "2327", "status": "changed_since_plan"} in v["issues"]


def test_a_recorded_0050_purchase_is_never_a_buy_item():
    bk = book(buy("C9", "0050", D, 10, 92.4, kind="core", plan_date=D))
    v = view.build(PLAN, bk, "2026-11-30")
    assert all(not x.startswith("buy:0050") for x in v["done"] + ids(v))
    assert [i["id"] for i in v["items"] if i["code"] == "0050"] == ["core"]


def test_allocation_has_no_float_residue():
    p = {**PLAN, "candidates": [], "closes": {"2313": 0.2, "2327": 0.1}}       # 0.1 + 0.2 - 0.2 - 0.1 > 0
    p["sells"] = [{**s, "close": p["closes"][s["code"]]} for s in PLAN["sells"]]
    bk = ledger.book(events_for(ev("open", "2026-10-01", lot="L1", code="2327", shares=1, cost=0.1, buy_date=None),
                                ev("open", "2026-10-01", lot="L2", code="2313", shares=1, cost=0.2, buy_date=None),
                                ev("cash", "2026-10-01", amount=100.0, note="s")))
    after = view.build(p, bk, "2026-11-30")["allocation"]["after"]
    assert after["stocks"] == 0.0 and sum(after.values()) == pytest.approx(1.0)


# ---- an idea pick and a candidate pick share the free places (ruling R22)

IDEA = ev("idea", D, id="I1", code="2002", source="x", reason="y", wrong_if="z")
IDEA_PICK = pick("2002", D, kind="idea", amount=6134.0, idea="I1")


def opens(*codes):
    return [ev("open", "2026-10-01", lot=f"X{c}", code=c, shares=1, cost=10.0, buy_date="2026-09-05") for c in codes]


def shared_plan(entry_slots=1, codes=("1802",)):
    p = copy.deepcopy(PLAN)
    p["candidates"] = [{**PLAN["candidates"][0], "code": c, "auto": False} for c in codes]
    p["slots"].update(entry_slots=entry_slots, rebuy_slots=0)
    p["closes"] = {**p["closes"], "2002": 25.0}
    return p


def test_an_idea_pick_takes_the_place_a_candidate_would_have_had():
    p = shared_plan()
    bk = book(*opens("2330", "2331"), IDEA, IDEA_PICK)                           # four stocks held, the idea picked
    v = view.build(p, bk, "2026-11-30")
    assert v["slots"]["free"] == 0
    assert v["slots"]["entry_left"] == 0 and v["slots"]["rebuy_left"] == 0
    assert v["candidates"][0]["can_pick"] is False
    assert view.can_pick(p, bk, "1802", "entry") == "no free slot"
    assert [i["id"] for i in v["items"] if i["action"] == "buy" and i["id"] != "core"] == ["buy:2002"]


def test_a_candidate_pick_first_still_refuses_the_idea():
    p = shared_plan()
    bk = book(*opens("2330", "2331"), IDEA, pick("1802", D, amount=6134.0))
    assert view.can_pick(p, bk, "2002", "idea") == "no free slot"


def test_two_entry_places_and_one_idea_pick_leave_one_place_for_the_candidates():
    p = shared_plan(entry_slots=2, codes=("1802", "1803"))
    bk = book(*opens("2330"), IDEA, IDEA_PICK)                                   # three held, one idea picked
    v = view.build(p, bk, "2026-11-30")
    assert v["slots"]["free"] == 1 and v["slots"]["entry_left"] == 1
    assert [c["can_pick"] for c in v["candidates"]] == [True, True]
    after = book(*opens("2330"), IDEA, IDEA_PICK, pick("1802", D, amount=6134.0))
    w = view.build(p, after, "2026-11-30")
    assert w["slots"]["free"] == 0 and w["slots"]["entry_left"] == 0
    assert [c["can_pick"] for c in w["candidates"]] == [False, False]
    assert view.can_pick(p, after, "1803", "entry") == "no free slot"


def test_without_an_idea_pick_the_places_of_the_kinds_are_as_before():
    p = shared_plan(entry_slots=2, codes=("1802", "1803"))
    v = view.build(p, book(*opens("2330")), "2026-11-30")
    assert v["slots"]["free"] == 2 and v["slots"]["entry_left"] == 2
    assert [c["can_pick"] for c in v["candidates"]] == [True, True]


# ---- a pick the list has no price for still takes its place (ruling R22a)

LATE = ev("idea", D, id="I3", code="2003", source="x", reason="y", wrong_if="z")   # registered after the list: no close
LATE_PICK = pick("2003", D, kind="idea", amount=6134.0, idea="I3")


def test_an_idea_pick_without_a_price_takes_the_last_free_place():
    p = shared_plan()
    bk = book(*opens("2330", "2331"), LATE, LATE_PICK, IDEA)                      # four held, the late idea picked
    v = view.build(p, bk, "2026-11-30")
    assert {"code": "2003", "status": "no_price"} in v["issues"] and "buy:2003" not in ids(v)
    assert v["slots"]["free"] == 0 and v["slots"]["entry_left"] == 0
    assert v["candidates"][0]["can_pick"] is False
    assert view.can_pick(p, bk, "1802", "entry") == "no free slot"
    assert view.can_pick(p, bk, "2002", "idea") == "no free slot"                # a second idea is refused


def test_a_pick_without_a_price_takes_one_place_and_unpicking_it_gives_it_back():
    p = shared_plan()
    assert view.build(p, book(LATE), "2026-11-30")["slots"]["free"] == 3
    picked = view.build(p, book(LATE, LATE_PICK), "2026-11-30")
    assert picked["slots"]["free"] == 2
    unpicked = view.build(p, book(LATE, LATE_PICK, ev("unpick", D, code="2003", plan_date=D)), "2026-11-30")
    assert unpicked["slots"]["free"] == 3 and {"code": "2003", "status": "no_price"} not in unpicked["issues"]


def test_a_waiting_buy_without_a_price_also_takes_its_place():
    p = shared_plan()
    p["pending"] = [{"code": "2004", "name": "", "kind": "entry", "amount": 6134.0, "signal_date": "2026-11-26",
                     "close": None, "sessions_left": 3, "idea": None, "basis": plan.ENTRY_BASIS,
                     "level": plan.SUBSTITUTE, "tested": True}]
    v = view.build(p, book(), "2026-11-30")
    assert {"code": "2004", "status": "no_price"} in v["issues"] and "buy:2004" not in ids(v)
    assert v["slots"]["free"] == 2
    allocation_without = view.build(shared_plan(), book(), "2026-11-30")["allocation"]
    assert v["allocation"] == allocation_without                                    # nothing to fund without a price


# ---- an automatic candidate counts only while a place is left after the day's picks (ruling R30)

def auto_plan(*cands):
    """PLAN with the given (code, kind) candidates, each automatic, and as many places of each kind."""
    p = copy.deepcopy(PLAN)
    row = PLAN["candidates"][0]
    p["candidates"] = [{**row, "code": c, "kind": k, "close": 30.0 + i, "auto": True,
                        "basis": "rules.exit.rebuy" if k == "rebuy" else row["basis"]}
                       for i, (c, k) in enumerate(cands)]
    p["slots"].update(entry_slots=sum(1 for _, k in cands if k == "entry"),
                      rebuy_slots=sum(1 for _, k in cands if k == "rebuy"))
    p["closes"] = {**p["closes"], "2002": 25.0}
    return p


def test_an_automatic_candidate_does_not_take_the_place_an_idea_pick_took():
    p = auto_plan(("1802", "entry"))
    bk = book(*opens("2330", "2331"), IDEA, IDEA_PICK)              # four held, the idea picked: no place left
    v = view.build(p, bk, "2026-11-30")
    assert v["slots"]["free"] == 0
    assert [i["id"] for i in v["items"] if i["action"] == "buy" and i["id"] != "core"] == ["buy:2002"]
    c = v["candidates"][0]
    assert (c["code"], c["auto"], c["picked"], c["can_pick"]) == ("1802", True, False, False)
    assert view.can_pick(p, bk, "1802", "entry") == "no free slot"
    assert "1802" not in view._ticked(p, bk)


def test_cancelling_the_idea_pick_gives_the_place_back_to_the_automatic_candidate():
    p = auto_plan(("1802", "entry"))
    bk = book(*opens("2330", "2331"), IDEA, IDEA_PICK, ev("unpick", D, code="2002", plan_date=D))
    v = view.build(p, bk, "2026-11-30")
    assert v["slots"]["free"] == 0
    assert [i["id"] for i in v["items"] if i["action"] == "buy" and i["id"] != "core"] == ["buy:1802"]
    assert v["candidates"][0]["picked"] is True
    assert view.can_pick(p, bk, "1802", "entry") == "1802 is already picked"


def test_one_place_left_goes_to_the_first_automatic_candidate_buy_backs_first_then_code_order():
    p = auto_plan(("1802", "entry"), ("1803", "entry"), ("2105", "rebuy"))
    one = book(*opens("2330"), IDEA, IDEA_PICK)                     # three held, the idea picked: one place
    v = view.build(p, one, "2026-11-30")
    assert v["slots"]["free"] == 0
    assert sorted(i["id"] for i in v["items"] if i["action"] == "buy" and i["id"] != "core") == ["buy:2002", "buy:2105"]
    assert {c["code"]: c["picked"] for c in v["candidates"]} == {"1802": False, "1803": False, "2105": True}
    two = book(*opens("2330"), IDEA)                                # no idea pick: two places
    w = view.build(p, two, "2026-11-30")
    assert sorted(i["id"] for i in w["items"] if i["action"] == "buy" and i["id"] != "core") == ["buy:1802", "buy:2105"]
    assert {c["code"]: c["picked"] for c in w["candidates"]} == {"1802": True, "1803": False, "2105": True}


def test_a_pick_without_a_price_also_keeps_the_automatic_candidate_out():
    p = auto_plan(("1802", "entry"))
    bk = book(*opens("2330", "2331"), LATE, LATE_PICK)
    v = view.build(p, bk, "2026-11-30")
    assert {"code": "2003", "status": "no_price"} in v["issues"]
    assert v["slots"]["free"] == 0 and v["candidates"][0]["picked"] is False
    assert not [i for i in v["items"] if i["action"] == "buy" and i["id"] != "core"]
