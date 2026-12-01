import json
import math

import pytest
from desk_helpers import buy, ev, events_for, pick, sell
from helpers import bars, bdays, make_db
from test_notifylog_day import day_line, forge, restart_line

from twsig import anchor, notifylog, panel
from twsig.daily import scorecard

D = bdays("2026-01-05", 7)          # Mon 2026-01-05 .. Tue 2026-01-13; 2026-01-10 is a Saturday
CORE = [100.0 + i for i in range(7)]
C1101 = [50.0 + 5 * i for i in range(7)]


def load(tmp_path, rows, name="tw.db"):
    return panel.load_panel(make_db(tmp_path, "twse", px=rows, name=name))


@pytest.fixture
def panels(tmp_path):
    return {"twse": load(tmp_path, bars("0050", D, CORE) + bars("1101", D, C1101))}


def no_extra(key, shares, value, day):
    raise AssertionError("no other asset is held")


def start(*more):
    return events_for(ev("cash", D[0], amount=1000.0, note="start"),
                      ev("open", D[0], lot="A", code="1101", shares=10, cost=50.0, buy_date=None), *more)


def test_value_is_cash_plus_holdings_at_each_days_close(panels):
    a = scorecard.account(start(), panels, no_extra, D[0], D[2])
    assert a["dates"] == D[:3] and a["value"] == [1500.0, 1550.0, 1600.0]
    assert a["benchmark"] == [1500.0, pytest.approx(1515.0), pytest.approx(1530.0)] and a["flows"] == []
    assert all(type(x) is float for x in a["value"] + a["benchmark"])


def test_benchmark_is_the_same_money_in_0050_and_follows_deposits(panels):
    a = scorecard.account(start(ev("cash", D[1], amount=1010.0, note="in")), panels, no_extra, D[0], D[2])
    assert a["value"] == [1500.0, 2560.0, 2610.0]
    assert a["benchmark"][0] == 1500.0
    assert a["benchmark"][1] == pytest.approx(1500 / 100 * 101 + 1010)
    assert a["benchmark"][2] == pytest.approx((1500 / 100 + 1010 / 101) * 102)
    assert a["flows"] == [{"date": D[1], "amount": 1010.0, "kind": "cash", "code": None}]


def test_a_withdrawal_on_a_weekend_counts_on_the_next_session_and_one_after_last_is_ignored(panels):
    evs = start(ev("cash", "2026-01-10", amount=-505.0, note="out"), ev("cash", D[6], amount=99.0, note="late"))
    a = scorecard.account(evs, panels, no_extra, D[0], D[5])
    assert a["flows"] == [{"date": D[5], "amount": -505.0, "kind": "cash", "code": None}]
    assert a["benchmark"][5] == pytest.approx(1500 / 100 * 105 - 505)
    assert a["value"][4] == 1000.0 + 10 * C1101[4] and a["value"][5] == 495.0 + 10 * C1101[5]


def test_a_cash_event_before_the_first_date_is_inside_the_first_value_and_a_voided_one_is_no_flow(panels):
    evs = events_for(ev("cash", "2026-01-03", amount=1000.0, note="start"),
                     ev("open", D[0], lot="A", code="1101", shares=10, cost=50.0, buy_date=None),
                     ev("cash", D[1], amount=300.0, note="typo"), ev("void", D[1], target=3))
    a = scorecard.account(evs, panels, no_extra, "2026-01-03", D[2])
    assert a["dates"] == D[:3] and a["value"][0] == 1500.0 and a["flows"] == []
    assert a["value"][1] == 1550.0 and a["benchmark"][1] == pytest.approx(1515.0)


def test_a_dividend_is_not_a_deposit(panels):
    a = scorecard.account(start(ev("dividend", D[1], code="1101", amount=20.0, note="div")), panels, no_extra,
                          D[0], D[2])
    assert a["value"] == [1500.0, 1570.0, 1620.0]
    assert a["benchmark"][1] == pytest.approx(1515.0) and a["flows"] == []


def test_set_cash_set_shares_and_other_are_not_deposits(panels):
    evs = start(ev("set_cash", D[1], cash=2000.0, note="fix"), ev("set_shares", D[2], lot="A", shares=20, note="fix"))
    a = scorecard.account(evs, panels, no_extra, D[0], D[2])
    assert a["value"] == [1500.0, 2550.0, 3200.0] and a["flows"] == []


# ---- ruling Q16: where the series starts, and an `open` after the first day

P2330 = [200.0 + 10 * i for i in range(7)]


@pytest.fixture
def panels2(tmp_path):
    return {"twse": load(tmp_path, bars("0050", D, CORE) + bars("1101", D, C1101) + bars("2330", D, P2330),
                         name="two.db")}


def setup_events(day, *more):
    """A takeover on `day`: cash 1000, 10 shares of 1101 (lot A, seq 2) and 5 of 2330 (lot B, seq 3)."""
    return events_for(ev("cash", day, amount=1000.0, note="setup"),
                      ev("open", day, lot="A", code="1101", shares=10, cost=50.0, buy_date=None),
                      ev("open", day, lot="B", code="2330", shares=5, cost=200.0, buy_date=None), *more)


def test_the_series_starts_at_the_first_event_that_carries_value(panels):
    raw = [{k: v for k, v in e.items() if k not in ("seq", "at")} for e in start()]
    evs = events_for(ev("settings", D[0], fee_discount=0.6),
                     ev("idea", D[0], id="i1", code="2401", source="朋友", reason="", wrong_if=""),
                     *[{**e, "date": D[2]} for e in raw])
    assert scorecard.first_value_day(evs) == D[2]
    for first in (D[0], D[2]):                       # the ledger's earliest event, or the first value day
        a = scorecard.account(evs, panels, no_extra, first, D[4])
        assert a["dates"] == D[2:5] and a["value"] == [1600.0, 1650.0, 1700.0]
        assert a["benchmark"][0] == a["value"][0] == 1600.0 and a["flows"] == []
        assert a["benchmark"][2] == pytest.approx(1600.0 / 102 * 104)


def test_without_an_event_that_carries_value_the_account_is_empty(panels):
    evs = events_for(ev("idea", D[0], id="i1", code="2401", source="", reason="", wrong_if=""),
                     ev("cash", D[1], amount=500.0, note="typo"), ev("void", D[1], target=2))
    assert scorecard.first_value_day(evs) is None
    assert scorecard.account(evs, panels, no_extra, D[0], D[4]) == \
        {"dates": [], "value": [], "benchmark": [], "flows": []}


def test_each_kind_of_value_event_can_start_the_series():
    for e in (ev("cash", D[3], amount=1.0, note=""), ev("open", D[3], lot="A", code="1101", shares=1, cost=1.0,
                                                          buy_date=None),
              buy("B", "1101", D[3], 1, 1.0), ev("set_cash", D[3], cash=5.0, note=""),
              ev("other", D[3], key="x", name="", shares=None, value=1.0)):
        evs = events_for(ev("idea", D[1], id="i1", code="2401", source="", reason="", wrong_if=""),
                         ev("manage", D[2], code="1101", mode="self"), e)
        assert scorecard.first_value_day(evs) == D[3], e["type"]


def test_a_voided_holding_re_entered_later_is_money_brought_in_that_day(panels2):
    evs = setup_events(D[0], ev("void", D[3], target=3),
                       ev("open", D[3], lot="B2", code="2330", shares=5, cost=200.0, buy_date=None))
    a = scorecard.account(evs, panels2, no_extra, D[0], D[4])
    # the void reaches back: from the first day the account is cash and 1101 only, until the re-entry
    assert a["value"] == [1500.0, 1550.0, 1600.0, 1650.0 + 5 * 230.0, 1700.0 + 5 * 240.0]
    assert a["flows"] == [{"date": D[3], "amount": 1150.0, "kind": "open", "code": "2330"}]
    units = 1500.0 / 100
    assert a["benchmark"][:3] == [1500.0, pytest.approx(units * 101), pytest.approx(units * 102)]
    assert a["benchmark"][3] == pytest.approx(units * 103 + 1150.0)
    assert a["benchmark"][4] == pytest.approx((units + 1150.0 / 103) * 104)
    gap = [v - b for v, b in zip(a["value"], a["benchmark"])]
    # on the re-entry day the gap moves only by the market: 1101 +50 against 0050's 15 units +15
    assert gap[3] == pytest.approx(gap[2] + 10 * 5.0 - units * 1.0)
    assert gap[3] == pytest.approx(105.0)


def test_a_holding_re_entered_with_the_takeover_date_is_as_if_never_voided(panels2):
    kept = scorecard.account(setup_events(D[0]), panels2, no_extra, D[0], D[4])
    redone = scorecard.account(setup_events(D[0], ev("void", D[3], target=3),
                                            ev("open", D[0], lot="B2", code="2330", shares=5, cost=200.0,
                                               buy_date=None)), panels2, no_extra, D[0], D[4])
    assert redone == kept and kept["flows"] == [] and kept["value"][0] == 2500.0


def test_a_later_open_without_a_price_is_a_flow_at_cost_and_a_voided_one_is_none(panels2):
    evs = setup_events(D[0], ev("open", "2026-01-10", lot="Z", code="7777", shares=3, cost=33.0, buy_date=None),
                       ev("open", D[2], lot="Y", code="1101", shares=1, cost=1.0, buy_date=None),
                       ev("void", D[2], target=5))
    a = scorecard.account(evs, panels2, no_extra, D[0], D[6])
    assert a["flows"] == [{"date": D[5], "amount": 99.0, "kind": "open", "code": "7777"}]
    assert a["value"][5] - a["value"][4] == pytest.approx(99.0 + 10 * 5.0 + 5 * 10.0)
    assert a["benchmark"][5] == pytest.approx(2500.0 / 100 * 105 + 99.0)


def test_a_later_open_of_a_code_whose_prices_begin_after_that_day_is_a_flow_at_cost(tmp_path):
    P = load(tmp_path, bars("0050", D, CORE) + bars("2330", D[4:], P2330[4:]), name="late.db")
    evs = events_for(ev("cash", D[0], amount=1000.0, note="setup"),
                     ev("open", D[2], lot="Z", code="2330", shares=2, cost=150.0, buy_date=None))
    a = scorecard.account(evs, {"twse": P}, no_extra, D[0], D[4])
    assert a["flows"] == [{"date": D[2], "amount": 300.0, "kind": "open", "code": "2330"}]
    assert a["value"] == [1000.0, 1000.0, 1300.0, 1300.0, 1000.0 + 2 * 240.0]


def test_a_trade_changes_holdings_from_its_own_day(panels):
    a = scorecard.account(start(sell("1101", D[1], 10, 55.0, fee=1)), panels, no_extra, D[0], D[2])
    assert a["value"] == [1500.0, 1549.0, 1549.0] and a["flows"] == []
    b = scorecard.account(start(buy("B", "1101", D[1], 10, 55.0, fee=1)), panels, no_extra, D[0], D[2])
    assert b["value"] == [1500.0, 449.0 + 20 * 55.0, 449.0 + 20 * 60.0]


def test_a_day_without_a_trade_uses_the_last_close(tmp_path):
    rows = bars("0050", D, CORE) + [r for r in bars("1101", D, C1101) if r[0] != D[1]]
    a = scorecard.account(start(), {"twse": load(tmp_path, rows)}, no_extra, D[0], D[2])
    assert a["value"] == [1500.0, 1500.0, 1600.0]


def test_a_code_found_only_in_the_second_panel_is_valued_at_its_close(tmp_path):
    tw = load(tmp_path, bars("0050", D, CORE))
    other = load(tmp_path, bars("9999", D, [20.0] * 7), name="other.db")
    evs = events_for(ev("cash", D[0], amount=100.0, note="x"),
                     ev("open", D[0], lot="Z", code="9999", shares=5, cost=30.0, buy_date=None))
    assert scorecard.account(evs, {"twse": tw, "tpex": other}, no_extra, D[0], D[0])["value"] == [200.0]
    assert scorecard.account(evs, {"twse": tw}, no_extra, D[0], D[0])["value"] == [250.0]       # no panel: cost
    assert scorecard.account(evs, {"twse": tw, "tpex": None}, no_extra, D[0], D[0])["value"] == [250.0]


# Review Focus 4
def test_a_code_without_any_price_is_valued_at_cost_and_other_assets_by_the_callback(tmp_path):
    rows = bars("0050", D, CORE) + bars("2330", D[2:], [600.0] * 5)
    calls = []

    def extra_value(key, shares, value, day):
        calls.append((key, shares, value, day))
        return 7777.0

    evs = events_for(ev("cash", D[0], amount=1000.0, note="start"),
                     ev("open", D[0], lot="E", code="00646", shares=200, cost=75.9, buy_date=None),
                     ev("open", D[0], lot="T", code="2330", shares=1, cost=500.0, buy_date=None),
                     ev("other", D[0], key="x", name="定存", shares=None, value=5000.0))
    a = scorecard.account(evs, {"twse": load(tmp_path, rows)}, extra_value, D[0], D[2])
    cash = 1000.0
    assert a["value"][0] == pytest.approx(cash + 200 * 75.9 + 500.0 + 7777)          # the callback's amount
    assert a["value"][2] == pytest.approx(cash + 200 * 75.9 + 600.0 + 7777)
    assert calls == [("x", None, 5000.0, d) for d in D[:3]]


def test_no_session_between_first_and_last_gives_empty_lists(panels):
    evs = events_for(ev("cash", "2026-01-10", amount=1000.0, note="start"))
    assert scorecard.account(evs, panels, no_extra, "2026-01-10", "2026-01-11") == \
        {"dates": [], "value": [], "benchmark": [], "flows": []}


def test_missing_core_raises(tmp_path):
    P = load(tmp_path, bars("1101", D, C1101))
    with pytest.raises(ValueError, match="0050"):
        scorecard.account(start(), {"twse": P}, no_extra, D[0], D[2])


def test_core_without_an_adjusted_close_on_the_first_day_raises(tmp_path):
    P = load(tmp_path, bars("0050", D[2:], CORE[2:]) + bars("1101", D, C1101))
    with pytest.raises(ValueError, match="0050"):
        scorecard.account(start(), {"twse": P}, no_extra, D[0], D[2])


def test_dumps_is_sorted_utf8_with_a_final_newline_and_refuses_nan():
    assert scorecard.dumps({"b": 1, "a": "成績"}) == '{"a": "成績", "b": 1}\n'
    with pytest.raises(ValueError):
        scorecard.dumps({"x": math.nan})
    with pytest.raises(ValueError):
        scorecard.dumps({"x": math.inf})


# ---- the record

S = ["2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04", "2026-12-07"]


def write_log(path, *lines, backfilled=()):
    """Append each entry as its own write, on the Taipei date of its `written_at` (a restart line: its date);
    the dates in `backfilled` are written as back-filled."""
    for e in lines:
        on = e["detail"]["written_at"][:10] if e["kind"] == "day" else e["date"]
        notifylog.append(path, [e], backfilled=e["date"] in backfilled, written_on=on)
    return path


def test_record_counts_lines_days_late_and_missing(tmp_path):
    log = write_log(tmp_path / "notify.jsonl", day_line(S[0], written_at="2026-12-02T07:00+08:00"),
                    day_line(S[2], written_at="2026-12-04T10:00+08:00"),
                    day_line(S[3], written_at="2026-12-05T07:00+08:00"))
    anc = tmp_path / "anchor.jsonl"
    anchor.record(log, anc, "2026-12-05T07:00+08:00")
    r = scorecard.record(log, anc, S, set())
    assert (r["days"], r["late"], r["missing"], r["problems"]) == (3, [S[2]], [S[1]], [])
    assert r["lines"] == 3 and r["backfilled"] == 0 and r["restarted"] is False
    assert set(r) == {"lines", "days", "backfilled", "late", "missing", "restarted", "problems"}
    # a holiday moves the next session, so the same line is on time
    assert scorecard.record(log, anc, S, {"2026-12-04"})["late"] == []


def test_record_counts_backfilled_days_but_never_calls_them_late(tmp_path):
    log = write_log(tmp_path / "notify.jsonl", day_line(S[0], written_at="2027-01-01T07:00+08:00"),
                    day_line(S[1], written_at="2026-12-03T07:00+08:00"), backfilled={S[0]})
    r = scorecard.record(log, tmp_path / "anchor.jsonl", S, set())
    assert (r["lines"], r["days"], r["backfilled"], r["late"], r["missing"]) == (2, 2, 1, [], [])


def test_record_after_a_restart_counts_missing_days_from_after_resume_after(tmp_path):
    log = write_log(tmp_path / "notify.jsonl", restart_line(S[0], resume_after=S[0]),
                    day_line(S[3], written_at="2026-12-07T07:00+08:00"))
    r = scorecard.record(log, tmp_path / "anchor.jsonl", S, set())
    assert r["restarted"] is True and r["missing"] == [S[1], S[2]] and r["days"] == 1 and r["lines"] == 2


def test_record_of_an_empty_log(tmp_path):
    r = scorecard.record(tmp_path / "notify.jsonl", tmp_path / "anchor.jsonl", S, set())
    assert r == {"lines": 0, "days": 0, "backfilled": 0, "late": [], "missing": [], "restarted": False,
                 "problems": []}


def test_record_of_a_damaged_log_only_reports_problems(tmp_path):
    log = forge(tmp_path / "notify.jsonl", [day_line(S[0]), day_line(S[2])])
    log.write_bytes(log.read_bytes()[:-1])
    r = scorecard.record(log, tmp_path / "anchor.jsonl", S, set())
    assert r["problems"] == anchor.check(log, tmp_path / "anchor.jsonl") and r["problems"]
    assert {k: v for k, v in r.items() if k != "problems"} == \
        {"lines": None, "days": None, "backfilled": None, "late": None, "missing": None, "restarted": None}


def test_record_of_a_log_the_anchor_disagrees_with_only_reports_problems(tmp_path):
    log = forge(tmp_path / "notify.jsonl", [day_line(S[0]), day_line(S[2])])
    anc = tmp_path / "anchor.jsonl"
    anchor.record(log, anc, "2026-12-05T07:00+08:00")
    forge(log, [day_line(S[0])])
    r = scorecard.record(log, anc, S, set())
    assert r["problems"] and r["days"] is None and json.loads(scorecard.dumps(r)) == r


# ---- every listed sale and candidate (items), each source of purchases (sources), the ideas

T = bdays("2026-03-02", 20)          # T[19] is the scorecard's date
NOW = T[19]
AMOUNT = 40000.0


def _rise(first, n_flat, step):
    return [first] * n_flat + [first + step * (k + 1) for k in range(20 - n_flat)]


T_CLOSES = {"0050": [100.0 + i for i in range(20)],
            "1101": [50.0 - 0.5 * i for i in range(20)],
            "1102": [50.0] * 11 + [52.0 + 2 * k for k in range(9)],       # bought at T[11]: it beats 0050
            "1103": [70.0] * 20, "2301": [60.0] * 20, "2302": [61.0] * 20, "2303": [62.0] * 20,
            "2401": [40.0] * 20, "2402": [41.0] * 20, "2404": [42.0] * 20,
            "2403": [30.0] * 11 + [30.0 + 3 * k for k in range(1, 10)],   # beats 0050 from T[10]
            "2501": [20.0] * 20, "2502": [21.0] * 20,
            "2405": [40.0] * 10 + [80.0] * 10}                             # doubles on T[10], flat after
OPENS = {"1102": {11: 50.0}}


@pytest.fixture
def tpanels(tmp_path):
    rows = []
    for code, closes in T_CLOSES.items():
        opens = [OPENS.get(code, {}).get(i, c) for i, c in enumerate(closes)]
        rows += bars(code, T, closes, opens=opens)
    return {"twse": load(tmp_path, rows, name="t.db"), "tpex": None}


def srow(code, signal_date, shares=100, close=None, name=None):
    return {"code": code, "name": name or f"n{code}", "market": "twse", "lots": ["x"], "shares": shares,
            "lot_shares": {"x": shares}, "close": close if close is not None else 1.0, "amount": 1.0,
            "signal_date": signal_date, "breached_at_entry": False, "tested": True, "as_of": None,
            "basis": "rules.exit", "level": "通過"}


def crow(code, kind="entry", close=1.0, auto=False):
    return {"code": code, "name": f"n{code}", "market": "twse", "kind": kind, "close": close, "rank_pct": 0.9,
            "basis": "b", "level": "l", "tested": True, "auto": auto}


def plan_file(date, sells=(), cands=(), amount=AMOUNT, closes=None, rebuy_slots=1, entry_slots=1):
    return {"format": 1, "date": date, "sells": list(sells), "candidates": list(cands),
            "slots": {"amount": amount, "rebuy_slots": rebuy_slots, "entry_slots": entry_slots},
            "closes": dict(closes or {})}


def world_plans():
    c = T_CLOSES
    return [plan_file(T[5], sells=[srow("1103", T[4], close=c["1103"][5])]),
            plan_file(T[10], sells=[srow("1101", T[9], close=c["1101"][10]), srow("2301", T[9], close=60.0),
                                    srow("2302", T[10], close=61.0), srow("2303", T[8], close=62.0),
                                    srow("9999", T[9], shares=10, close=9.0)],
                      cands=[crow("1102", close=50.0, auto=True), crow("2401", close=40.0),
                             crow("2402", close=41.0, auto=True), crow("2403", kind="rebuy", close=30.0)],
                      closes={"2501": 20.0}),
            plan_file(T[11], sells=[srow("2301", T[9], shares=90), srow("2302", T[10]), srow("2303", T[8])],
                      amount=41000.0),
            plan_file(T[12], sells=[srow("2301", T[9]), srow("1103", T[12], close=70.0)]),
            plan_file(T[18], cands=[crow("2404", close=42.0)])]


def world_events():
    def opened(lot, code, shares=100):
        return ev("open", T[0], lot=lot, code=code, shares=shares, cost=10.0, buy_date=None)

    return events_for(
        ev("cash", T[0], amount=1_000_000.0, note="start"),
        opened("A", "1101"), opened("B", "2301"), opened("C", "2302"), opened("D", "2303"), opened("E", "1103"),
        opened("F", "9999", 10),
        ev("idea", T[2], id="i1", code="2501", source="朋友", reason="r", wrong_if="w"),
        ev("idea", T[3], id="i2", code="2502", source="", reason="r", wrong_if="w"),
        sell("1103", T[6], 100, 70.0),
        buy("E2", "1103", T[8], 100, 70.0),
        pick("2501", T[10], kind="idea", idea="i1", by="user"),
        ev("skip", T[11], code="2301", plan_date=T[10]),
        sell("1101", T[11], 100, 49.0),
        pick("1102", T[10], by="auto", date=T[11]),
        pick("2402", T[10], by="auto", date=T[11]),
        ev("unpick", T[11], code="2402", plan_date=T[10]),
        pick("2403", T[10], kind="rebuy", by="user", date=T[11]),
        buy("B1", "1102", T[11], 100, 51.0, kind="entry", plan_date=T[10]),
        buy("B2", "2501", T[11], 100, 20.0, kind="idea", plan_date=T[10], idea="i1"),
        ev("manage", T[11], code="2302", mode="self"),
        sell("2303", T[11], 40, 62.0),
        ev("skip", T[12], code="2301", plan_date=T[11]),
        sell("2303", T[12], 60, 62.0),
        ev("void", T[12], target=24),                         # the second 2303 sale was entered by mistake
        sell("2301", T[13], 100, 60.0),
        sell("1103", T[14], 100, 70.0),
        ev("idea_end", T[15], id="i1"),
        pick("2404", T[18], by="user", date=NOW))


def ret(code, start):
    c = T_CLOSES[code]
    return c[19] / c[T.index(start)] - 1


@pytest.fixture
def items(tpanels):
    return scorecard.items(world_plans(), world_events(), tpanels, NOW)


def sell_item(items, code, signal_date=None):
    found = [i for i in items if i["type"] == "sell" and i["code"] == code
             and (signal_date is None or i["signal_date"] == signal_date)]
    assert len(found) == 1, found
    return found[0]


def buy_item(items, code, plan_date):
    found = [i for i in items if i["type"] == "buy" and i["code"] == code and i["plan_date"] == plan_date]
    assert len(found) == 1, found
    return found[0]


def test_a_sale_done_the_next_session_is_done_and_on_time(items):
    it = sell_item(items, "1101")
    assert (it["status"], it["sessions_late"], it["skips"]) == ("done", 0, 0)
    assert it["fills"] == [{"date": T[11], "shares": 100, "price": 49.0}]
    r_stock, r_core = ret("1101", T[10]), ret("0050", T[10])
    assert it["since"] == {"stock": pytest.approx(r_stock), "core": pytest.approx(r_core), "higher": r_stock > 0}
    assert it["since"]["higher"] is False
    assert {k: it[k] for k in ("name", "market", "signal_date", "listed_on", "plan_close", "shares")} == \
        {"name": "n1101", "market": "twse", "signal_date": T[9], "listed_on": T[10], "plan_close": 45.0,
         "shares": 100}
    assert set(it) == {"type", "code", "name", "market", "signal_date", "listed_on", "plan_close", "shares",
                       "skips", "fills", "status", "sessions_late", "since"}


def test_a_sale_skipped_twice_then_done_three_sessions_late(items):
    it = sell_item(items, "2301")
    assert (it["status"], it["skips"], it["sessions_late"]) == ("done", 2, 2)
    assert it["listed_on"] == T[10] and it["shares"] == 100          # the first list's shares, not a later one's
    assert it["fills"] == [{"date": T[13], "shares": 100, "price": 60.0}]


def test_a_sale_of_a_self_managed_code(items):
    it = sell_item(items, "2302")
    assert (it["status"], it["fills"], it["sessions_late"], it["skips"]) == ("self", [], None, 0)


def test_a_partial_fill_is_still_open(items):
    it = sell_item(items, "2303")                                      # the voided sale does not count
    assert it["status"] == "open" and it["fills"] == [{"date": T[11], "shares": 40, "price": 62.0}]
    assert it["sessions_late"] == 0


def test_the_same_code_breaching_twice_gives_two_records(items):
    first, second = sell_item(items, "1103", T[4]), sell_item(items, "1103", T[12])
    assert (first["listed_on"], first["fills"], first["status"], first["sessions_late"]) == \
        (T[5], [{"date": T[6], "shares": 100, "price": 70.0}], "done", 0)
    assert (second["listed_on"], second["fills"], second["status"], second["sessions_late"]) == \
        (T[12], [{"date": T[14], "shares": 100, "price": 70.0}], "done", 1)


def test_sales_come_first_then_purchases_each_by_date_then_code(items):
    keys = [(i["type"], i["signal_date"] if i["type"] == "sell" else i["plan_date"], i["code"]) for i in items]
    assert keys == [("sell", T[4], "1103"), ("sell", T[8], "2303"), ("sell", T[9], "1101"), ("sell", T[9], "2301"),
                    ("sell", T[9], "9999"), ("sell", T[10], "2302"), ("sell", T[12], "1103"),
                    ("buy", T[10], "1102"), ("buy", T[10], "2401"), ("buy", T[10], "2402"), ("buy", T[10], "2403"),
                    ("buy", T[10], "2501"), ("buy", T[18], "2404")]
    assert json.loads(scorecard.dumps(items)) == items


def test_a_bought_candidate_measures_from_its_fill_and_against_the_open(items):
    it = buy_item(items, "1102", T[10])
    assert it["status"] == "bought" and it["by"] == "auto"
    assert it["fill"]["vs_open"] == pytest.approx(51.0 / 50.0 - 1)
    assert it["since"]["beat"] == (it["since"]["stock"] > it["since"]["core"])
    assert it["fill"] == {"date": T[11], "shares": 100, "price": 51.0, "open": 50.0,
                          "vs_open": pytest.approx(0.02)}
    assert it["since"] == {"stock": pytest.approx(ret("1102", T[11])), "core": pytest.approx(ret("0050", T[11])),
                           "beat": True}
    assert {k: it[k] for k in ("kind", "source", "name", "amount", "plan_close")} == \
        {"kind": "entry", "source": None, "name": "n1102", "amount": AMOUNT, "plan_close": 50.0}
    assert set(it) == {"type", "kind", "source", "code", "name", "plan_date", "first_listed", "amount", "plan_close",
                       "by", "fill", "status", "since"}
    assert it["first_listed"] == T[10]


def test_candidate_statuses(items):
    assert buy_item(items, "2401", T[10])["status"] == "not_picked"
    assert buy_item(items, "2401", T[10])["by"] is None and buy_item(items, "2401", T[10])["fill"] is None
    assert (buy_item(items, "2402", T[10])["status"], buy_item(items, "2402", T[10])["by"]) == ("unpicked", "auto")
    assert (buy_item(items, "2403", T[10])["status"], buy_item(items, "2403", T[10])["kind"]) == ("expired", "rebuy")
    assert (buy_item(items, "2404", T[18])["status"], buy_item(items, "2404", T[18])["by"]) == ("open", "user")
    nb = buy_item(items, "2401", T[10])["since"]
    assert nb == {"stock": 0.0, "core": pytest.approx(ret("0050", T[10])), "beat": False}


def test_an_unpicked_candidate_waits_until_five_sessions_or_a_newer_final_list(tpanels):
    plans = [plan_file(T[16], cands=[crow("2401")])]
    evs = world_events()
    assert buy_item(scorecard.items(plans, evs, tpanels, NOW), "2401", T[16])["status"] == "open"
    later = plans + [plan_file(T[17])]
    assert buy_item(scorecard.items(later, evs, tpanels, NOW), "2401", T[16])["status"] == "not_picked"
    picked = [plan_file(T[15], cands=[crow("2401")])]
    out = scorecard.items(picked, events_for(*world_events_raw(), pick("2401", T[15], date=T[16])), tpanels, NOW)
    assert buy_item(out, "2401", T[15])["status"] == "open"                     # T[16]..T[19]: 4 sessions after
    early = [plan_file(T[14], cands=[crow("2401")])]
    out = scorecard.items(early, events_for(*world_events_raw(), pick("2401", T[14], date=T[15])), tpanels, NOW)
    assert buy_item(out, "2401", T[14])["status"] == "expired"                  # T[15]..T[19]: the 5 have passed
    out = scorecard.items(early, world_events(), tpanels, NOW)
    assert buy_item(out, "2401", T[14])["status"] == "not_picked"               # never picked, 5 have passed


def world_events_raw():
    return [{k: v for k, v in e.items() if k not in ("seq", "at")} for e in world_events()]


def test_an_idea_purchase_carries_its_source_even_after_the_idea_ended(items):
    it = buy_item(items, "2501", T[10])
    assert (it["kind"], it["source"], it["status"], it["by"]) == ("idea", "朋友", "bought", "user")
    assert (it["name"], it["plan_close"], it["amount"]) == (None, 20.0, AMOUNT)     # no state given: no name
    assert it["fill"]["open"] == 20.0 and it["since"]["beat"] is False


def test_an_idea_pick_takes_its_name_from_the_state(tpanels):
    evs = events_for(*world_events_raw(), pick("2502", T[17], kind="idea", idea="i2", date=NOW))
    state = {"stocks": [{"role": "idea", "code": "2502", "name": "某某", "input": {"id": "i2"}, "since": None}]}
    it = buy_item(scorecard.items(world_plans(), evs, tpanels, NOW, state=state), "2502", T[17])
    assert (it["name"], it["source"], it["plan_close"], it["amount"], it["status"]) == \
        ("某某", "", None, None, "open")                            # no final list of T[17]: no amount, no close


def test_sources_count_bought_and_not_bought_and_who_beat_the_core(items):
    assert scorecard.sources(items) == [
        {"source": "entry", "bought": 1, "bought_beat": 1, "not_bought": 2, "not_bought_beat": 0},
        {"source": "idea:朋友", "bought": 1, "bought_beat": 0, "not_bought": 0, "not_bought_beat": 0},
        {"source": "rebuy", "bought": 0, "bought_beat": 0, "not_bought": 1, "not_bought_beat": 1}]


def test_ideas_list_bought_and_ended_and_take_since_from_the_state():
    state = {"stocks": [{"role": "idea", "code": "2502", "name": "某某", "input": {"id": "i2"},
                         "since": {"from": T[3], "stock_return": 0.1, "core_return": 0.05}},
                        {"role": "holding", "code": "2501", "name": "x", "input": {"id": "B2"}, "since": None}]}
    assert scorecard.ideas(world_events(), state) == [
        {"id": "i1", "code": "2501", "name": None, "date": T[2], "source": "朋友", "ended": True, "bought": True,
         "since": None},
        {"id": "i2", "code": "2502", "name": "某某", "date": T[3], "source": "", "ended": False, "bought": False,
         "since": {"stock_return": 0.1, "core_return": 0.05}}]


def test_items_of_a_code_without_prices_have_null_since(items, tpanels):
    assert sell_item(items, "9999")["since"] == {"stock": None, "core": None, "higher": None}
    evs = events_for(*world_events_raw(), pick("8888", T[18], date=NOW))
    it = buy_item(scorecard.items(world_plans(), evs, tpanels, NOW), "8888", T[18])
    assert it["since"] == {"stock": None, "core": None, "beat": None} and it["status"] == "open"
    # a starting day after the date has no returns either; the date itself gives 0
    late = scorecard.items([plan_file(T[19], sells=[srow("1101", T[19])])], world_events(), tpanels, T[18])
    assert late[0]["since"] == {"stock": None, "core": None, "higher": None}
    same = scorecard.items([plan_file(T[19], sells=[srow("1101", T[19])])], world_events(), tpanels, NOW)
    assert same[0]["since"] == {"stock": 0.0, "core": 0.0, "higher": False}


def test_an_unpick_alone_makes_no_record(tpanels):
    raw = world_events_raw()
    evs = events_for(*raw, pick("2401", T[17], date=T[17]), ev("unpick", T[17], code="2401", plan_date=T[17]),
                     ev("void", T[17], target=len(raw) + 1))
    out = scorecard.items([], evs, tpanels, NOW)
    assert [i for i in out if i["type"] == "buy" and i["code"] == "2401"] == []
    assert all(i["kind"] is not None for i in out if i["type"] == "buy")
    assert [g["source"] for g in scorecard.sources(out)] == ["entry", "idea:朋友", "rebuy"]


def test_a_damaged_final_list_names_its_day(tpanels):
    plans = world_plans()
    del plans[1]["sells"]
    with pytest.raises(ValueError, match=f"the list of {T[10]} cannot be read for the scorecard \\(KeyError: "):
        scorecard.items(plans, world_events(), tpanels, NOW)
    plans = world_plans()
    del plans[3]["sells"][1]["signal_date"]
    with pytest.raises(ValueError, match=f"the list of {T[12]} cannot be read"):
        scorecard.items(plans, world_events(), tpanels, NOW)
    for key in ("rebuy_slots", "entry_slots"):                    # ruling Q17 reads the slots of each kind
        plans = world_plans()
        del plans[4]["slots"][key]
        with pytest.raises(ValueError, match=f"the list of {T[18]} cannot be read for the scorecard \\(KeyError: "):
            scorecard.items(plans, world_events(), tpanels, NOW)


# ---- rulings Q17 and Q11a: no slot, first_listed, episodes

def few_events(*more):
    return events_for(ev("cash", T[0], amount=1_000_000.0, note="start"), *more)


def lists(days, code, kind="entry", **slots):
    return [plan_file(T[d], cands=[crow(code, kind=kind, close=T_CLOSES[code][d])], **slots) for d in days]


def buys_of(out, code):
    return [(i["plan_date"], i["first_listed"], i["status"]) for i in out if i["type"] == "buy" and i["code"] == code]


def test_a_buy_back_with_no_slot_on_five_lists_is_no_slot_and_counts_nowhere(tpanels):
    out = scorecard.items(lists(range(10, 15), "2403", kind="rebuy", rebuy_slots=0), few_events(), tpanels, NOW)
    assert buys_of(out, "2403") == [(T[d], T[10], "no_slot") for d in range(10, 15)]
    assert scorecard.sources(out) == []


def test_no_slot_is_only_for_never_picked_candidates_of_a_kind_with_no_slot(tpanels):
    plans = [plan_file(T[10], cands=[crow("2401"), crow("2403", kind="rebuy")], rebuy_slots=0, entry_slots=1),
             plan_file(T[11], cands=[crow("2402"), crow("2405", kind="rebuy")], rebuy_slots=1, entry_slots=0)]
    out = scorecard.items(plans, few_events(pick("2402", T[11], date=T[12])), tpanels, NOW)
    assert [(i["code"], i["status"]) for i in out] == \
        [("2401", "not_picked"), ("2403", "no_slot"), ("2402", "expired"), ("2405", "not_picked")]


def test_one_stock_unpicked_on_five_lists_with_a_slot_is_one_not_bought(tpanels):
    out = scorecard.items(lists(range(10, 15), "2401"), few_events(), tpanels, NOW)
    assert buys_of(out, "2401") == [(T[d], T[10], "not_picked") for d in range(10, 15)]
    assert scorecard.sources(out) == [{"source": "entry", "bought": 0, "bought_beat": 0, "not_bought": 1,
                                       "not_bought_beat": 0}]


def test_unpicked_on_three_lists_then_bought_from_the_fourth_is_one_bought(tpanels):
    evs = few_events(pick("1102", T[13], date=T[14]), buy("B1", "1102", T[14], 100, 52.0, kind="entry",
                                                          plan_date=T[13]))
    out = scorecard.items(lists(range(10, 14), "1102"), evs, tpanels, NOW)
    assert buys_of(out, "1102") == [(T[10], T[10], "not_picked"), (T[11], T[10], "not_picked"),
                                    (T[12], T[10], "not_picked"), (T[13], T[10], "bought")]
    assert buy_item(out, "1102", T[13])["since"]["beat"] is True
    assert scorecard.sources(out) == [{"source": "entry", "bought": 1, "bought_beat": 1, "not_bought": 0,
                                       "not_bought_beat": 0}]


def test_a_list_without_the_stock_in_between_makes_two_episodes(tpanels):
    plans = lists([10, 11], "2401") + [plan_file(T[12], cands=[crow("2402")])] + lists([13], "2401")
    out = scorecard.items(plans, few_events(), tpanels, NOW)
    assert buys_of(out, "2401") == [(T[10], T[10], "not_picked"), (T[11], T[10], "not_picked"),
                                    (T[13], T[13], "not_picked")]
    assert scorecard.sources(out) == [{"source": "entry", "bought": 0, "bought_beat": 0, "not_bought": 3,
                                       "not_bought_beat": 0}]                         # 2401 twice, 2402 once


def test_no_slot_then_not_picked_is_one_not_bought_measured_from_the_first_list_with_a_slot(tpanels):
    plans = lists([8, 9], "2405", entry_slots=0) + lists([10, 11], "2405")
    out = scorecard.items(plans, few_events(), tpanels, NOW)
    assert buys_of(out, "2405") == [(T[8], T[8], "no_slot"), (T[9], T[8], "no_slot"), (T[10], T[8], "not_picked"),
                                    (T[11], T[8], "not_picked")]
    assert buy_item(out, "2405", T[8])["since"]["beat"] is True           # 40 -> 80: it would have beaten 0050
    assert buy_item(out, "2405", T[10])["since"]["beat"] is False         # from the first day a slot existed
    assert scorecard.sources(out) == [{"source": "entry", "bought": 0, "bought_beat": 0, "not_bought": 1,
                                       "not_bought_beat": 0}]


def test_an_episode_whose_latest_record_is_still_open_is_left_out(tpanels):
    out = scorecard.items(lists([17, 18], "2401"), few_events(), tpanels, NOW)
    assert buys_of(out, "2401") == [(T[17], T[17], "not_picked"), (T[18], T[17], "open")]
    assert scorecard.sources(out) == []


def test_records_without_a_final_list_start_their_own_episode(tpanels):
    evs = few_events(ev("idea", T[2], id="i9", code="2502", source="", reason="", wrong_if=""),
                     pick("2502", T[16], kind="idea", idea="i9", date=T[16]),
                     pick("2502", T[17], kind="idea", idea="i9", date=T[17]))
    out = scorecard.items(lists([15], "2401"), evs, tpanels, NOW)
    assert buys_of(out, "2502") == [(T[16], T[16], "open"), (T[17], T[17], "open")]


# ---- ruling Q18: an expired pick and the next listing are one episode; a purchase ends it; no_slot first

def rebuy_lists(listed, last, code="2405"):
    """Final lists T[0]..T[last]; `code` is a buy-back candidate on the days in `listed`, absent from the others
    (as while its pick waits)."""
    return [plan_file(T[d], cands=[crow(code, kind="rebuy", close=T_CLOSES[code][d])] if d in listed else [])
            for d in range(last + 1)]


def auto_picks(code, days):
    return [pick(code, T[d], kind="rebuy", by="auto", date=T[d]) for d in days]


def test_picks_left_to_expire_five_lists_apart_are_one_episode_left_out_while_the_last_is_open(tpanels):
    out = scorecard.items(rebuy_lists({0, 5, 10, 15}, 15), few_events(*auto_picks("2405", [0, 5, 10, 15])),
                          tpanels, NOW)
    assert buys_of(out, "2405") == [(T[0], T[0], "expired"), (T[5], T[0], "expired"), (T[10], T[0], "expired"),
                                    (T[15], T[0], "open")]
    assert scorecard.sources(out) == []


def test_picks_left_to_expire_are_one_not_bought_measured_from_the_first_record(tpanels):
    out = scorecard.items(rebuy_lists({0, 5, 10}, 14), few_events(*auto_picks("2405", [0, 5, 10])), tpanels, NOW)
    assert buys_of(out, "2405") == [(T[0], T[0], "expired"), (T[5], T[0], "expired"), (T[10], T[0], "expired")]
    assert [buy_item(out, "2405", T[d])["since"]["beat"] for d in (0, 5, 10)] == [True, True, False]
    assert scorecard.sources(out) == [{"source": "rebuy", "bought": 0, "bought_beat": 0, "not_bought": 1,
                                       "not_bought_beat": 1}]


def test_an_expired_pick_and_a_listing_more_than_buy_wait_lists_later_are_two_episodes(tpanels):
    out = scorecard.items(rebuy_lists({0, 6}, 12), few_events(*auto_picks("2405", [0])), tpanels, NOW)
    assert buys_of(out, "2405") == [(T[0], T[0], "expired"), (T[6], T[6], "not_picked")]
    assert scorecard.sources(out)[0]["not_bought"] == 2


def test_a_purchase_ends_the_episode_even_when_listed_again_within_buy_wait(tpanels):
    evs = few_events(*auto_picks("2405", [0]), buy("R1", "2405", T[1], 100, 40.0, kind="rebuy", plan_date=T[0]),
                     sell("2405", T[2], 100, 40.0))
    out = scorecard.items(rebuy_lists({0, 1, 3}, 12), evs, tpanels, NOW)
    assert buys_of(out, "2405") == [(T[0], T[0], "bought"), (T[1], T[1], "not_picked"), (T[3], T[3], "not_picked")]
    assert scorecard.sources(out) == [{"source": "rebuy", "bought": 1, "bought_beat": 1, "not_bought": 2,
                                       "not_bought_beat": 2}]


def test_an_unpicked_candidate_listed_on_the_next_list_is_still_one_episode(tpanels):
    evs = few_events(pick("2401", T[10], date=T[10]), ev("unpick", T[10], code="2401", plan_date=T[10]))
    out = scorecard.items(lists(range(10, 14), "2401"), evs, tpanels, NOW)
    assert buys_of(out, "2401") == [(T[10], T[10], "unpicked")] + [(T[d], T[10], "not_picked") for d in (11, 12, 13)]
    assert scorecard.sources(out)[0]["not_bought"] == 1


def test_no_slot_on_the_newest_list_and_with_an_unpick_but_no_live_pick(tpanels):
    out = scorecard.items(lists([18], "2401", entry_slots=0), few_events(), tpanels, NOW)
    assert buys_of(out, "2401") == [(T[18], T[18], "no_slot")]                 # newest list: not `open`
    evs = few_events(pick("2401", T[10], date=T[10]), ev("unpick", T[10], code="2401", plan_date=T[10]),
                     ev("void", T[10], target=2))
    out = scorecard.items(lists([10, 11], "2401", entry_slots=0), evs, tpanels, NOW)
    assert buys_of(out, "2401") == [(T[10], T[10], "no_slot"), (T[11], T[10], "no_slot")]
    assert scorecard.sources(out) == []
    picked = scorecard.items(lists([18], "2401", entry_slots=0), few_events(pick("2401", T[18], date=NOW)),
                             tpanels, NOW)
    assert buys_of(picked, "2401") == [(T[18], T[18], "open")]                  # a live pick is never no_slot
