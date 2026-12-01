import fcntl
import json
import os

import pytest

from twsig import ledger
from twsig.daily import inputs as inputs_mod

AT = "2026-11-30T08:00+08:00"
SRC = {"kind": "manual", "plan_date": None, "idea": None}


def ev(type_, date, **kw):
    return {"type": type_, "date": date, **kw}


def op(lot, code, shares, cost, date="2026-11-27", buy_date="2026-11-27"):
    return ev("open", date, lot=lot, code=code, shares=shares, cost=cost, buy_date=buy_date)


def buy(lot, code, shares, price, date, fee=20, source=SRC):
    return ev("buy", date, lot=lot, code=code, shares=shares, price=price, fee=fee, source=source)


def sell(code, shares, price, date, fee=37, tax=79, plan_date=None):
    return ev("sell", date, code=code, shares=shares, price=price, fee=fee, tax=tax, plan_date=plan_date)


def numbered(events):
    return [{**e, "seq": i, "at": AT} for i, e in enumerate(events, 1)]


def book(events, asof=None):
    return ledger.book(numbered(events), asof)


def write(p, events):
    for e in events:
        ledger.append(p, e, AT)


BASIC = [op("L1", "2330", 10, 2000), ev("cash", "2026-11-27", amount=20000, note="in"),
         buy("L2", "2330", 5, 2100, "2026-11-30"), sell("2330", 12, 2200, "2026-12-01")]


def test_cash_and_fifo_sell():
    bk = book(BASIC)
    assert bk["cash"] == 20000 - (5 * 2100 + 20) + (12 * 2200 - 37 - 79)
    assert [(l["lot"], l["shares"]) for l in bk["lots"]] == [("L2", 3)]
    assert bk["start"] == "2026-11-27" and bk["asof"] is None
    assert bk["lots"][0]["cost"] == 2100 and bk["lots"][0]["buy_date"] == "2026-11-30"


def test_book_asof_ignores_later_events():
    bk = book(BASIC, "2026-11-30")
    assert [(l["lot"], l["shares"]) for l in bk["lots"]] == [("L1", 10), ("L2", 5)]
    assert bk["cash"] == 20000 - (5 * 2100 + 20) and bk["asof"] == "2026-11-30"
    assert book(BASIC, "2026-11-01")["start"] is None


def test_sold_list_and_rebuy_clears_it():
    events = [op("L1", "2330", 10, 2000), sell("2330", 10, 2100, "2026-12-01")]
    assert book(events)["sold"] == [{"code": "2330", "sell_date": "2026-12-01"}]
    assert book(events)["lots"] == []
    assert book(events + [buy("L2", "2330", 1, 2100, "2026-12-02")])["sold"] == []
    assert book(events, "2026-11-30")["sold"] == []


def test_core_code_never_in_sold():
    events = [op("C", "0050", 10, 100), sell("0050", 10, 110, "2026-12-01"),
              op("L1", "2330", 1, 2000), sell("2330", 1, 2100, "2026-12-02")]
    assert book(events)["sold"] == [{"code": "2330", "sell_date": "2026-12-02"}]


def test_open_without_buy_date_uses_event_date():
    bk = book([op("L1", "2330", 10, 2000, date="2026-11-28", buy_date=None)])
    assert bk["lots"][0]["buy_date"] == "2026-11-28"
    assert bk["lots"][0]["source"] == {"kind": "open", "plan_date": None, "idea": None}
    assert bk["cash"] == 0


def test_void_removes_an_event_and_cannot_be_voided_twice():
    events = [ev("cash", "2026-11-27", amount=500, note=""), ev("cash", "2026-11-27", amount=100, note=""),
              ev("void", "2026-11-28", target=1)]
    assert book(events)["cash"] == 100
    for bad in (ev("void", "2026-11-29", target=1),      # already voided
                ev("void", "2026-11-29", target=3),      # a void
                ev("void", "2026-11-29", target=4),      # itself / not earlier
                ev("void", "2026-11-29", target=9)):
        with pytest.raises(ledger.LedgerError):
            book(events + [bad])


def test_void_of_a_buy_undoes_its_cash_and_lot():
    events = [buy("L1", "2330", 5, 100, "2026-11-27"), ev("void", "2026-11-28", target=1)]
    bk = book(events)
    assert bk["lots"] == [] and bk["cash"] == 0 and bk["sold"] == []


def test_set_cash_and_set_shares():
    events = [ev("cash", "2026-11-27", amount=100, note=""), op("L1", "2330", 10, 2000),
              ev("set_cash", "2026-11-28", cash=7, note="count"),
              ev("set_shares", "2026-11-28", lot="L1", shares=4, note="count")]
    bk = book(events)
    assert bk["cash"] == 7 and bk["lots"][0]["shares"] == 4
    bk = book(events + [ev("set_shares", "2026-11-29", lot="L1", shares=0, note="gone")])
    assert bk["lots"] == [] and bk["sold"] == []            # only a sale starts a buy-back window
    with pytest.raises(ledger.LedgerError):
        book(events + [ev("set_shares", "2026-11-29", lot="NOPE", shares=1, note="")])


def test_manage_skip_pick_unpick_idea_roundtrip():
    pick = ev("pick", "2026-11-27", code="2330", plan_date="2026-11-30", kind="entry", amount=20000,
              by="user", idea=None)
    events = [ev("manage", "2026-11-27", code="2454", mode="self"),
              ev("skip", "2026-11-27", code="2317", plan_date="2026-11-30"),
              pick,
              ev("pick", "2026-11-27", code="2412", plan_date="2026-11-30", kind="idea", amount=5000,
                 by="auto", idea="i1"),
              ev("unpick", "2026-11-27", code="2412", plan_date="2026-11-30"),
              ev("idea", "2026-11-27", id="i1", code="2603", source="s", reason="r", wrong_if="w")]
    bk = book(events)
    assert bk["managed"] == {"2454": "self"}
    assert bk["skips"] == [{"code": "2317", "plan_date": "2026-11-30"}]
    assert bk["picks"] == [{"code": "2330", "plan_date": "2026-11-30", "kind": "entry", "amount": 20000,
                            "by": "user", "idea": None, "date": "2026-11-27"}]
    assert bk["ideas"] == [{"id": "i1", "code": "2603", "date": "2026-11-27", "source": "s", "reason": "r",
                            "wrong_if": "w"}]
    entry = {"kind": "entry", "plan_date": "2026-11-30", "idea": None}
    bought = book(events + [buy("L1", "2330", 1, 100, "2026-11-30", source=entry)])
    assert bought["picks"] == []
    other_day = {"kind": "entry", "plan_date": "2026-12-01", "idea": None}
    assert len(book(events + [buy("L1", "2330", 1, 100, "2026-11-30", source=other_day)])["picks"]) == 1
    ended = book(events + [ev("idea_end", "2026-11-28", id="i1"),
                           ev("manage", "2026-11-28", code="2454", mode="rules")])
    assert ended["ideas"] == [] and ended["managed"] == {}
    with pytest.raises(ledger.LedgerError):
        book(events + [ev("idea_end", "2026-11-28", id="zzz")])
    with pytest.raises(ledger.LedgerError):
        book(events + [ev("idea", "2026-11-28", id="i1", code="1", source="", reason="", wrong_if="")])


def test_self_managed_ends_when_the_shares_reach_zero():
    events = [op("L1", "2327", 160, 330), ev("manage", "2026-11-27", code="2327", mode="self")]
    assert book(events)["managed"] == {"2327": "self"}
    partly = events + [sell("2327", 60, 340, "2026-11-30")]
    assert book(partly)["managed"] == {"2327": "self"}
    out = partly + [sell("2327", 100, 340, "2026-12-01")]
    assert book(out)["managed"] == {}
    back = book(out + [buy("L2", "2327", 10, 350, "2026-12-02",
                           source={"kind": "rebuy", "plan_date": "2026-12-01", "idea": None})])
    assert back["managed"] == {} and [l["lot"] for l in back["lots"]] == ["L2"]
    zeroed = events + [ev("set_shares", "2026-11-30", lot="L1", shares=0, note="gone")]
    assert book(zeroed)["managed"] == {} and book(zeroed)["sold"] == []
    # a code marked self-managed without being held keeps its mark
    assert book([ev("manage", "2026-11-27", code="2454", mode="self")])["managed"] == {"2454": "self"}


def test_closed_lots_are_the_lots_left_at_zero_shares():
    events = [op("L1", "2330", 10, 2000), op("L2", "2330", 5, 2000), buy("L3", "2317", 4, 100, "2026-11-28"),
              sell("2330", 10, 2100, "2026-12-01"), ev("set_shares", "2026-12-02", lot="L3", shares=0, note="x")]
    bk = book(events)
    assert bk["closed_lots"] == ["L1", "L3"] and [l["lot"] for l in bk["lots"]] == ["L2"]
    assert book(events, "2026-12-01")["closed_lots"] == ["L1"]                 # asof respected
    assert book(events, "2026-11-30")["closed_lots"] == []
    voided = book(events[:3] + [ev("void", "2026-11-29", target=3)])            # a voided lot is in neither list
    assert "L3" not in voided["closed_lots"] and all(l["lot"] != "L3" for l in voided["lots"])


def test_others_set_and_removed():
    o = ev("other", "2026-11-27", key="gold", name="Gold", shares=None, value=900)
    assert book([o])["others"] == [{"key": "gold", "name": "Gold", "shares": None, "value": 900}]
    off = ev("other", "2026-11-28", key="gold", name="", shares=None, value=None)
    assert book([o, off])["others"] == []


def test_inputs_shape_passes_the_state_input_check():
    events = BASIC + [op("C", "0050", 3, 100),
                      op("L9", "2317", 1, 100), sell("2317", 1, 110, "2026-12-02"),
                      ev("idea", "2026-11-27", id="i1", code="2603", source="s", reason="", wrong_if="")]
    out = ledger.inputs(book(events))
    assert inputs_mod.check(out) == []
    assert out["settings"] == {"trend_rule": False, "stock_share": 0.2}
    assert [h["id"] for h in out["holdings"]] == ["C", "L2"]
    assert out["holdings"][-1] == {"code": "2330", "buy_date": "2026-11-30", "shares": 3, "price": 2100, "id": "L2"}
    assert out["sold"] == [{"code": "2317", "sell_date": "2026-12-02", "id": "sold-2317"}]
    assert out["ideas"][0]["id"] == "i1"
    assert inputs_mod.check(ledger.inputs(book([]))) == []


def test_settings_defaults_and_override():
    assert book([])["settings"] == ledger.DEFAULT_SETTINGS
    bk = book([ev("settings", "2026-11-27", trend_rule=True, fee_discount=0.6),
               ev("settings", "2026-11-28", stock_share=0.1)])
    assert bk["settings"] == {**ledger.DEFAULT_SETTINGS, "trend_rule": True, "fee_discount": 0.6,
                              "stock_share": 0.1}
    assert ledger.inputs(bk)["settings"] == {"trend_rule": True, "stock_share": 0.1}
    assert ledger.DEFAULT_SETTINGS["fee_rate"] == 0.001425 and ledger.DEFAULT_SETTINGS["whole_shares"] is True


def test_events_apply_in_date_order_not_file_order():
    bk = book([sell("2330", 10, 2100, "2026-12-01"), op("L1", "2330", 10, 2000, date="2026-11-27")])
    assert bk["lots"] == []


@pytest.mark.parametrize("bad, key", [
    (ev("cash", "2026-11-27", amount=0, note=""), "amount"),
    (ev("cash", "2026-11-27", amount=float("nan"), note=""), "amount"),
    (ev("cash", "2026-13-27", amount=1, note=""), "date"),
    (ev("cash", "2026-11-27", amount=True, note=""), "amount"),
    (ev("nope", "2026-11-27"), "type"),
    (ev("settings", "2026-11-27", stock_share=1.5), "stock_share"),
    (ev("settings", "2026-11-27", trend_rule=1), "trend_rule"),
    (ev("settings", "2026-11-27", fee_min=-1), "fee_min"),
    (ev("settings", "2026-11-27", color="red"), "color"),
    (ev("open", "2026-11-27", lot="L", code="1", shares=0, cost=1, buy_date=None), "shares"),
    (ev("open", "2026-11-27", lot="L", code="1", shares=1, cost=1), "buy_date"),
    (ev("buy", "2026-11-27", lot="L", code="1", shares=1, price=1, fee=0,
        source={"kind": "x", "plan_date": None, "idea": None}), "source"),
    (ev("sell", "2026-11-27", code="1", shares=1, price=1, fee=-1, tax=0, plan_date=None), "fee"),
    (ev("pick", "2026-11-27", code="1", plan_date="2026-11-30", kind="entry", amount=1, by="me", idea=None), "by"),
    (ev("manage", "2026-11-27", code="1", mode="auto"), "mode"),
    (ev("void", "2026-11-27", target=0), "target"),
    (ev("set_shares", "2026-11-27", lot="L", shares=-1, note=""), "shares"),
    (ev("skip", "2026-11-27", code="a b", plan_date="2026-11-30"), "code"),
])
def test_check_event_reports_the_field(bad, key):
    problems = ledger.check_event(bad)
    assert problems and any(p.startswith(key) for p in problems)


def test_check_event_accepts_every_good_type():
    for e in [op("L", "1", 1, 1), ev("settings", "2026-11-27"), buy("L", "1", 1, 1, "2026-11-27"),
              sell("1", 1, 1, "2026-11-27"), ev("void", "2026-11-27", target=1)]:
        assert ledger.check_event(e) == []


def test_append_writes_canonical_lines_and_returns_them(tmp_path):
    p = tmp_path / "ledger.jsonl"
    got = ledger.append(p, ev("cash", "2026-11-27", amount=100, note="存入"), AT)
    assert got == {"type": "cash", "date": "2026-11-27", "amount": 100, "note": "存入", "seq": 1, "at": AT}
    ledger.append(p, ev("cash", "2026-11-27", amount=-5, note=""), AT)
    lines = p.read_text(encoding="utf-8").split("\n")
    assert lines[0] == json.dumps(got, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    assert "存入" in lines[0] and lines[2] == ""
    events = ledger.read(p)
    assert [e["seq"] for e in events] == [1, 2] and ledger.book(events)["cash"] == 95


def test_read_missing_file_is_empty(tmp_path):
    assert ledger.read(tmp_path / "none.jsonl") == []


def test_read_refuses_a_cut_off_last_line(tmp_path):
    p = tmp_path / "ledger.jsonl"
    write(p, [ev("cash", "2026-11-27", amount=1, note=""), ev("cash", "2026-11-27", amount=2, note="")])
    with open(p, "ab") as f:
        f.write(b'{"amount":3,"at":"2026-11')
    before = p.read_bytes()
    with pytest.raises(ledger.LedgerError) as e:
        ledger.read(p)
    assert "line 3" in str(e.value) and p.read_bytes() == before
    with pytest.raises(ledger.LedgerError):
        ledger.append(p, ev("cash", "2026-11-28", amount=1, note=""), AT)
    assert p.read_bytes() == before


def test_read_refuses_noncanonical_or_wrong_seq(tmp_path):
    p = tmp_path / "ledger.jsonl"
    write(p, [ev("cash", "2026-11-27", amount=1, note=""), ev("cash", "2026-11-27", amount=2, note="")])
    good = p.read_text(encoding="utf-8").split("\n")
    spaced = good[0].replace(",", ", ")
    for text, word in ((spaced + "\n" + good[1] + "\n", "line 1"),
                       (good[0] + "\n" + good[0] + "\n", "line 2"),
                       (good[0] + "\n\n", "line 2"),
                       (good[0] + "\n" + good[1].replace('"amount":2', '"amount":NaN') + "\n", "line 2"),
                       (good[0] + "\n" + good[1].replace('"amount":2', '"amount":0') + "\n", "line 2")):
        p.write_text(text, encoding="utf-8")
        with pytest.raises(ledger.LedgerError) as e:
            ledger.read(p)
        assert word in str(e.value)


def test_read_refuses_a_ledger_that_contradicts_itself(tmp_path):
    p = tmp_path / "ledger.jsonl"
    write(p, [op("L1", "2330", 10, 2000)])
    line = json.dumps({**sell("2330", 11, 2000, "2026-12-01"), "seq": 2, "at": AT}, sort_keys=True,
                      ensure_ascii=False, separators=(",", ":"))
    with open(p, "a", encoding="utf-8") as f:
        f.write(line + "\n")
    with pytest.raises(ledger.LedgerError) as e:
        ledger.read(p)
    assert "line 2" in str(e.value)


def test_append_refuses_selling_more_than_held(tmp_path):
    p = tmp_path / "ledger.jsonl"
    write(p, [op("L1", "2330", 10, 2000)])
    before = p.read_bytes()
    with pytest.raises(ledger.LedgerError) as e:
        ledger.append(p, sell("2330", 11, 2200, "2026-12-01"), AT)
    assert "2330" in str(e.value) and "10" in str(e.value) and p.read_bytes() == before


def test_append_refuses_selling_a_code_not_held(tmp_path):
    p = tmp_path / "ledger.jsonl"
    write(p, [op("L1", "2330", 10, 2000)])
    before = p.read_bytes()
    with pytest.raises(ledger.LedgerError) as e:
        ledger.append(p, sell("2317", 1, 100, "2026-12-01"), AT)
    assert "2317" in str(e.value) and p.read_bytes() == before
    # a sale dated before the purchase is also refused
    with pytest.raises(ledger.LedgerError):
        ledger.append(p, sell("2330", 1, 100, "2026-11-01"), AT)
    assert p.read_bytes() == before


def test_append_refuses_duplicate_lot_unknown_key_and_bad_date(tmp_path):
    p = tmp_path / "ledger.jsonl"
    write(p, [op("L1", "2330", 10, 2000), ev("idea", "2026-11-27", id="i1", code="1", source="", reason="",
                                              wrong_if="")])
    before = p.read_bytes()
    for bad in (op("L1", "2317", 1, 1),
                buy("L1", "2317", 1, 1, "2026-11-28"),
                ev("idea", "2026-11-28", id="i1", code="1", source="", reason="", wrong_if=""),
                {**ev("cash", "2026-11-28", amount=1, note=""), "color": "red"},
                ev("cash", "2026-02-30", amount=1, note=""),
                ev("cash", "11/28", amount=1, note=""),
                {**ev("cash", "2026-11-28", amount=1, note=""), "seq": 9},
                ev("void", "2026-11-28", target=5)):
        with pytest.raises(ledger.LedgerError):
            ledger.append(p, bad, AT)
        assert p.read_bytes() == before
    with pytest.raises(ledger.LedgerError):
        ledger.append(p, ev("cash", "2026-11-28", amount=1, note=""), "2026-11-28 08:00")
    assert p.read_bytes() == before


def test_append_refuses_while_another_writer_holds_the_lock(tmp_path):
    p = tmp_path / "ledger.jsonl"
    write(p, [ev("cash", "2026-11-27", amount=1, note="")])
    before = p.read_bytes()
    fd = os.open(p, os.O_RDWR)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        with pytest.raises(ledger.LedgerError) as e:
            ledger.append(p, ev("cash", "2026-11-28", amount=1, note=""), AT, wait=0.1)
        assert "in use by another writer" in str(e.value) and len(e.value.problems) == 1
        assert p.read_bytes() == before
    finally:
        os.close(fd)
    assert ledger.append(p, ev("cash", "2026-11-28", amount=1, note=""), AT)["seq"] == 2


def test_a_refused_append_leaves_no_new_file_behind(tmp_path):
    p = tmp_path / "ledger.jsonl"
    with pytest.raises(ledger.LedgerError):
        ledger.append(p, ev("sell", "2026-11-28", code="2330", shares=1, price=1, fee=0, tax=0, plan_date=None), AT)
    assert not p.exists()


def test_sequential_appends_get_seq_1_and_2(tmp_path):
    p = tmp_path / "ledger.jsonl"
    a = ledger.append(p, ev("cash", "2026-11-27", amount=1, note=""), AT)
    b = ledger.append(p, ev("cash", "2026-11-27", amount=2, note=""), AT)
    assert (a["seq"], b["seq"]) == (1, 2) and [e["seq"] for e in ledger.read(p)] == [1, 2]


def test_append_line_loops_over_short_writes(tmp_path, monkeypatch):
    from twsig import fsutil
    p = tmp_path / "f.txt"
    real = os.write
    monkeypatch.setattr(fsutil.os, "write", lambda fd, b: real(fd, bytes(b[:3])))
    fsutil.append_line(p, "abcdefghij\n")
    assert p.read_text() == "abcdefghij\n"


def test_unpicks_follow_the_latest_pick_event():
    def pk(date, code="2330"):
        return ev("pick", date, code=code, plan_date="2026-11-30", kind="entry", amount=1000, by="auto", idea=None)

    def un(date, code="2330"):
        return ev("unpick", date, code=code, plan_date="2026-11-30")
    want = [{"code": "2330", "plan_date": "2026-11-30"}]
    assert book([un("2026-11-27")])["unpicks"] == want
    assert book([pk("2026-11-27"), un("2026-11-27")])["unpicks"] == want
    assert book([pk("2026-11-27"), un("2026-11-27"), pk("2026-11-27")])["unpicks"] == []
    assert book([pk("2026-11-27")])["unpicks"] == []
    events = [pk("2026-11-26", "2412"), un("2026-11-27", "2412"), un("2026-11-27")]
    assert [u["code"] for u in book(events)["unpicks"]] == ["2330", "2412"]
    assert book(events, asof="2026-11-26")["unpicks"] == []
    assert book(events, asof="2026-11-27")["unpicks"] == book(events)["unpicks"]


def test_dividend_adds_cash():
    events = numbered([ev("cash", "2026-11-27", amount=1000, note="x"),
                       ev("dividend", "2026-12-17", code="2330", amount=450, note="cash dividend")])
    assert ledger.book(events)["cash"] == 1450.0
    assert ledger.book(events, "2026-12-01")["cash"] == 1000.0


def test_ack_changes_nothing_but_is_listed():
    base = [op("L1", "2330", 100, 500.0), ev("cash", "2026-11-27", amount=1000, note="x")]
    plain = ledger.book(numbered(base))
    acks = [ev("ack", "2026-12-18", what="action", code="2454", on="2026-12-18", kind="red"),
            ev("ack", "2026-12-18", what="action", code="2330", on="2026-12-17", kind="exr")]
    bk = ledger.book(numbered(base + acks))
    assert plain["acks"] == []
    assert bk["acks"] == [{"what": "action", "code": "2330", "on": "2026-12-17", "kind": "exr"},
                          {"what": "action", "code": "2454", "on": "2026-12-18", "kind": "red"}]
    assert bk["lots"] == plain["lots"] and bk["cash"] == plain["cash"]
    voided = ledger.book(numbered(base + acks + [ev("void", "2026-12-18", target=4)]))
    assert [a["code"] for a in voided["acks"]] == ["2454"]


def test_dividend_and_ack_field_checks():
    good_d = ev("dividend", "2026-12-17", code="2330", amount=450, note="d")
    good_a = ev("ack", "2026-12-17", what="action", code="2330", on="2026-12-17", kind="exr")
    assert ledger.check_event(good_d) == [] and ledger.check_event(good_a) == []
    for amount in (0, -5):
        assert [m.split(":")[0] for m in ledger.check_event({**good_d, "amount": amount})] == ["amount"]
    assert [m.split(":")[0] for m in ledger.check_event({**good_a, "what": "lot"})] == ["what"]
    assert [m.split(":")[0] for m in ledger.check_event({**good_a, "on": "2026-13-01"})] == ["on"]
    assert ledger.check_event({k: v for k, v in good_d.items() if k != "note"}) == ["note: missing"]


def test_live_is_the_books_events_without_voids_in_date_seq_order():
    evs = numbered([ev("cash", "2026-11-28", amount=5, note="b"), ev("cash", "2026-11-27", amount=1, note="a"),
                    ev("cash", "2026-11-27", amount=2, note="x"), ev("void", "2026-11-29", target=3)])
    assert [e["seq"] for e in ledger.live(evs)] == [2, 1]
    bad = numbered([ev("cash", "2026-11-27", amount=1, note="a"), ev("void", "2026-11-27", target=5)])
    with pytest.raises(ledger.LedgerError, match="must be an earlier event"):
        ledger.live(bad)


# ---- transaction

TX_EVENTS = [ev("cash", "2026-11-27", amount=100, note="a"), op("L1", "2330", 10, 2000.0),
             ev("cash", "2026-11-28", amount=-5, note="b")]


def test_transaction_bytes_equal_the_same_appends(tmp_path):
    a, b = tmp_path / "a.jsonl", tmp_path / "b.jsonl"
    for e in TX_EVENTS:
        ledger.append(a, e, AT)
    with ledger.transaction(b) as tx:
        assert tx.events == []
        lines = [tx.append(e, AT) for e in TX_EVENTS]
        assert tx.events == lines
    assert a.read_bytes() == b.read_bytes() and ledger.read(b) == lines


def test_transaction_sees_the_events_in_the_file(tmp_path):
    p = tmp_path / "ledger.jsonl"
    write(p, TX_EVENTS[:2])
    with ledger.transaction(p) as tx:
        assert tx.events == ledger.read(p)
        assert tx.append(TX_EVENTS[2], AT)["seq"] == 3
    assert len(ledger.read(p)) == 3


def test_a_refusal_inside_the_transaction_writes_nothing_more(tmp_path):
    p = tmp_path / "ledger.jsonl"
    write(p, TX_EVENTS[:2])
    with ledger.transaction(p) as tx:
        tx.append(TX_EVENTS[2], AT)
        kept = p.read_bytes()
        with pytest.raises(ledger.LedgerError):
            tx.append(sell("2317", 1, 100, "2026-12-01"), AT)
        with pytest.raises(ledger.LedgerError):
            tx.append({**TX_EVENTS[0], "seq": 9}, AT)
        assert p.read_bytes() == kept and len(tx.events) == 3
        assert tx.append(ev("cash", "2026-11-29", amount=1, note=""), AT)["seq"] == 4


def test_the_transaction_lock_is_held_and_released_on_an_exception(tmp_path):
    p = tmp_path / "ledger.jsonl"
    write(p, TX_EVENTS[:1])
    with pytest.raises(RuntimeError):
        with ledger.transaction(p):
            with pytest.raises(ledger.LedgerError) as e:
                ledger.append(p, TX_EVENTS[2], AT, wait=0.1)
            assert "in use by another writer" in str(e.value)
            raise RuntimeError("boom")
    assert ledger.append(p, TX_EVENTS[2], AT)["seq"] == 2


def test_an_empty_transaction_leaves_no_file_and_a_damaged_file_raises(tmp_path):
    p = tmp_path / "ledger.jsonl"
    with ledger.transaction(p) as tx:
        assert tx.events == []
    assert not p.exists()
    p.write_bytes(b'{"x":1}\n')
    with pytest.raises(ledger.LedgerError):
        with ledger.transaction(p):
            pass
    assert p.read_bytes() == b'{"x":1}\n'


def test_append_checks_the_event_and_the_stamp_before_touching_the_file_or_the_lock(tmp_path):
    import time
    good = ev("cash", "2026-11-28", amount=1, note="")
    missing = tmp_path / "nope" / "l.jsonl"
    damaged = tmp_path / "bad.jsonl"
    damaged.write_bytes(b'{"x":1}\n')
    busy = tmp_path / "busy.jsonl"
    write(busy, [ev("cash", "2026-11-27", amount=1, note="")])
    fd = os.open(busy, os.O_RDWR)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        for path in (missing, damaged, busy):
            for event, at, key in ((good, "nope", "at:"), ({**good, "seq": 1}, AT, "seq:"), ("x", AT, "event:")):
                t = time.monotonic()
                with pytest.raises(ledger.LedgerError) as e:
                    ledger.append(path, event, at)
                assert e.value.problems[0].startswith(key), (path.name, e.value.problems)
                assert time.monotonic() - t < 1.0
    finally:
        os.close(fd)
    assert not missing.parent.exists() and damaged.read_bytes() == b'{"x":1}\n'
