import copy
import hashlib
import json
import sqlite3

import pytest
from test_daily_state import D, DISP_ANN, INPUTS, N, make_world, use, write_rules

from twsig import config, rules
from twsig.__main__ import main
from twsig.daily import inputs as inputs_mod
from twsig.daily import state as state_mod
from twsig import notifylog

DATE = "2026-12-01"
ZERO = "0" * 64
WRITTEN = "2027-01-01"


def market(**over):
    m = {"date": DATE, "index_close": 20000.5, "dd20": -0.01,
         "shock": {"alert_today": False, "last_alert": None, "sessions_since": None, "above200": True, "level": "參考"},
         "rebound": {"today": False, "level": "參考", "limit_up": [], "limit_up_markets": ["twse"],
                     "limit_up_level": "通過"},
         "trend": {"out": False, "since": None, "changed_today": False, "level": "參考"}}
    for k, v in over.items():
        m[k].update(v)
    return m


def stock(code, role="holding", status="ok", close=100.0, effective_date="2026-01-05", **blocks):
    e = {"code": code, "name": "名" + code, "market": "twse", "role": role, "status": status, "core": code == "0050",
         "effective_date": effective_date, "close": close, "traded_today": True, "in_universe": True, "tested": True,
         "joined_from": None, "as_of": None, "input": {}, "revenue": None, "exit": None, "rebuy": None, "crowd": None, "notices": None, "washout": None,
         "since": None}
    e.update(blocks)
    return e


def mkstate(m=None, stocks=(), trend_rule=False):
    return {"format": 1, "date": DATE, "final": True, "provisional": False, "rules_version": "v-test",
            "settings": {"trend_rule": trend_rule, "stock_share": 0.2}, "market": m or market(),
            "stocks": list(stocks), "warnings": []}


EXIT = {"rule": "MA60", "line": 95.0, "close": 94.0, "distance": -0.01, "breached": True, "breached_on": DATE,
        "breached_at_entry": False, "level": "通過"}
REV = {"month": "2026-11", "ratio": 1.2, "rank_pct": 90.0, "at_high": True, "published_today": True, "level": "通過"}
CROWD = {"active": True, "event_date": DATE, "score_pct": 80.0, "top_third": True, "reference_market": "twse",
         "level": "參考"}
REBUY = {"sessions_elapsed": 5, "sessions_left": 115, "window_open": True, "window_ends": None, "met_today": True,
         "met_first_on": DATE, "level": "參考"}
NOTE = {"kind": "attention", "start": DATE, "end": DATE, "detail": "第一款", "new_today": True, "level": "未檢驗"}


def kinds(entries):
    return [(e["kind"], e["code"]) for e in entries]


def test_derive_each_kind_from_a_handwritten_state():
    m = market(shock={"alert_today": True},
               rebound={"today": True, "limit_up": [{"code": "1101", "name": "台泥", "market": "twse"}]},
               trend={"changed_today": True, "out": True})
    st = [stock("1101", exit=EXIT, revenue=REV, crowd=CROWD, notices=[NOTE]),
          stock("1102", role="sold", rebuy=REBUY)]
    es = notifylog.derive(mkstate(m, st, trend_rule=True))
    assert kinds(es) == [("shock", None), ("rebound", None), ("trend", None), ("exit", "1101"), ("revenue", "1101"),
                         ("crowd", "1101"), ("notice", "1101"), ("rebuy", "1102")]
    by = {(e["kind"]): e for e in es}
    for e in es:
        assert e["date"] == DATE and e["rules_version"] == "v-test"
        assert set(e) == {"id", "date", "kind", "code", "name", "market", "tested", "level", "price", "detail",
                          "rules_version"}
        assert e["tested"] is (True if e["code"] else None)
        assert len(e["id"]) == 40 and json.loads(json.dumps(e)) == e
    assert by["shock"]["price"] == 20000.5 and by["shock"]["level"] == "參考" and by["shock"]["name"] is None
    assert by["rebound"]["detail"]["limit_up"][0]["code"] == "1101" and \
        by["rebound"]["detail"]["limit_up_markets"] == ["twse"]
    assert by["trend"]["detail"]["out"] is True
    assert by["exit"]["price"] == 100.0 and by["exit"]["level"] == "通過" and by["exit"]["name"] == "名1101"
    assert by["revenue"]["detail"] == {"month": "2026-11", "ratio": 1.2, "rank_pct": 90.0, "at_high": True}
    assert by["crowd"]["level"] == "參考"
    assert by["notice"]["detail"] == {"kind": "attention", "start": DATE, "end": DATE, "detail": "第一款"}
    assert by["notice"]["level"] == "未檢驗"
    assert by["rebuy"]["market"] == "twse"


def test_core_etf_gets_no_exit_rebuy_or_crowd_notification():
    st = [stock("0050", exit=EXIT, crowd=CROWD, notices=[NOTE]), stock("0050", role="sold", rebuy=REBUY)]
    assert kinds(notifylog.derive(mkstate(stocks=st))) == [("notice", "0050")]


def test_exit_detail_says_whether_the_line_was_breached_at_entry():
    es = notifylog.derive(mkstate(stocks=[stock("1101", exit=dict(EXIT, breached_at_entry=True))]))
    assert es[0]["kind"] == "exit" and es[0]["detail"]["breached_at_entry"] is True


def test_revenue_notifications_only_for_holdings_and_ideas_with_a_ratio():
    st = [stock("1101", role="sold", revenue=REV), stock("1102", revenue=dict(REV, ratio=None, rank_pct=None,
                                                                            at_high=None)),
          stock("1103", role="idea", revenue=REV), stock("1104", revenue=REV)]
    assert kinds(notifylog.derive(mkstate(stocks=st))) == [("revenue", "1103"), ("revenue", "1104")]


def test_stock_lines_carry_tested():
    es = notifylog.derive(mkstate(stocks=[stock("1101", exit=EXIT, tested=False, in_universe=False)]))
    assert es[0]["tested"] is False


def test_derive_nothing_on_a_quiet_day():
    quiet = [stock("1101", exit=dict(EXIT, breached=False, breached_on="2026-06-01"),
                   revenue=dict(REV, published_today=False), crowd=dict(CROWD, event_date="2026-11-01"),
                   notices=[dict(NOTE, new_today=False)]),
             stock("1102", role="sold", rebuy=dict(REBUY, met_first_on=None)),
             stock("1103", role="idea", crowd=dict(CROWD, top_third=False))]
    assert notifylog.derive(mkstate(stocks=quiet)) == []


def test_trend_notification_needs_the_user_setting():
    m = market(trend={"changed_today": True, "out": False})
    assert notifylog.derive(mkstate(m, trend_rule=False)) == []
    es = notifylog.derive(mkstate(m, trend_rule=True))
    assert kinds(es) == [("trend", None)] and es[0]["detail"] == {"out": False}


def test_only_ok_entries_produce_notifications():
    bad = [stock("1101", status=s, exit=EXIT, revenue=REV, crowd=CROWD, notices=[NOTE])
           for s in ("no_data", "locked", "data_behind", "future_date", "moved_market", "before_data", "not_trading")]
    assert notifylog.derive(mkstate(stocks=bad)) == []


def test_an_entry_judged_on_the_last_day_its_market_reaches_produces_nothing():
    lagged = stock("6490", status="data_behind", as_of="2026-11-27", exit=EXIT)
    lagged["market"] = "tpex"
    assert lagged["exit"]["breached_on"] == DATE          # documents the fixture: the breach is on the state date
    assert notifylog.derive(mkstate(stocks=[lagged])) == []
    assert kinds(notifylog.derive(mkstate(stocks=[{**lagged, "status": "ok", "as_of": None}]))) == [("exit", "6490")]


def test_several_purchases_and_a_code_in_two_lists():
    st = [stock("1101", effective_date="2026-01-05", exit=EXIT, revenue=REV, crowd=CROWD, notices=[NOTE]),
          stock("1101", effective_date="2026-02-05", exit=EXIT, revenue=REV, crowd=CROWD, notices=[NOTE]),
          stock("1101", role="idea", revenue=REV, crowd=CROWD, notices=[NOTE])]
    es = notifylog.derive(mkstate(stocks=st))
    assert kinds(es) == [("exit", "1101"), ("revenue", "1101"), ("crowd", "1101"), ("notice", "1101"),
                         ("exit", "1101")]
    assert len({e["id"] for e in es}) == 5
    assert [e["detail"]["effective_date"] for e in es if e["kind"] == "exit"] == ["2026-01-05", "2026-02-05"]


def test_two_notices_of_one_stock_are_distinct():
    n2 = dict(NOTE, kind="disposition", start="2026-12-01", end="2026-12-15", detail="處置")
    es = notifylog.derive(mkstate(stocks=[stock("1101", notices=[NOTE, n2, dict(NOTE, new_today=False)])]))
    assert [e["detail"]["kind"] for e in es] == ["attention", "disposition"]
    assert es[0]["id"] != es[1]["id"]


def test_order_is_market_first_then_stock_order_then_kind():
    m = market(shock={"alert_today": True})
    st = [stock("2000", notices=[NOTE], revenue=REV), stock("1000", exit=EXIT)]
    es = notifylog.derive(mkstate(m, st))
    assert kinds(es) == [("shock", None), ("revenue", "2000"), ("notice", "2000"), ("exit", "1000")]
    assert es == notifylog.derive(copy.deepcopy(mkstate(m, st)))


def test_id_is_sha1_of_the_canonical_string_and_has_the_discriminator():
    s = mkstate(stocks=[stock("1101", effective_date="2026-01-05", exit=EXIT, notices=[NOTE])])
    es = notifylog.derive(s)
    want = lambda t: hashlib.sha1(t.encode("utf-8")).hexdigest()  # noqa: E731
    assert es[0]["id"] == want(f"{DATE}|exit|1101|2026-01-05")
    assert es[1]["id"] == want(f"{DATE}|notice|1101|attention|{DATE}")
    s2 = mkstate(market(shock={"alert_today": True}))
    assert notifylog.derive(s2)[0]["id"] == want(f"{DATE}|shock||")
    s3 = mkstate(stocks=[stock("1101", effective_date="2026-02-05", exit=EXIT)])
    assert notifylog.derive(s3)[0]["id"] != es[0]["id"]


# --- the log ---------------------------------------------------------------------------------

def entries(n, date="2026-12-01"):
    return [{"id": f"id{date}{i}", "date": date, "kind": "shock", "code": None, "name": None, "market": None,
             "tested": None, "level": "參考", "price": 1.5 + i, "detail": {"i": i, "名": "字"}, "rules_version": "v"} for i in range(n)]


def lines(path):
    return path.read_bytes().split(b"\n")[:-1]


def test_append_writes_a_chain_and_is_idempotent(tmp_path):
    p = tmp_path / "log.jsonl"
    assert notifylog.append(p, entries(3), written_on=WRITTEN) == 3
    before = p.read_bytes()
    assert notifylog.append(p, entries(3), written_on=WRITTEN) == 0
    assert p.read_bytes() == before
    rows = [json.loads(x) for x in lines(p)]
    assert [r["seq"] for r in rows] == [1, 2, 3]
    assert rows[0]["prev"] == ZERO and rows[1]["prev"] == rows[0]["hash"] and rows[2]["prev"] == rows[1]["hash"]
    for r in rows:
        body = {k: v for k, v in r.items() if k != "hash"}
        want = hashlib.sha256(json.dumps(body, ensure_ascii=False, sort_keys=True,
                                         allow_nan=False).encode("utf-8")).hexdigest()
        assert r["hash"] == want and r["backfilled"] is False and r["rules_version"] == "v"
    assert b"\xe5\xad\x97" in before                        # UTF-8, not \u escapes
    assert notifylog.verify(p) == []


def test_duplicate_ids_inside_one_call_are_written_once(tmp_path):
    p = tmp_path / "log.jsonl"
    e = entries(1)
    assert notifylog.append(p, e + e, written_on=WRITTEN) == 1


def test_append_never_rewrites_existing_bytes(tmp_path):
    p = tmp_path / "log.jsonl"
    notifylog.append(p, entries(2), written_on=WRITTEN)
    before = p.read_bytes()
    assert notifylog.append(p, entries(2, "2026-12-02"), backfilled=True, written_on=WRITTEN) == 2
    after = p.read_bytes()
    assert after.startswith(before) and len(after) > len(before)
    assert [json.loads(x)["backfilled"] for x in lines(p)] == [False, False, True, True]
    assert notifylog.verify(p) == []


def test_missing_file_is_sound_and_empty_append_creates_nothing(tmp_path):
    p = tmp_path / "none.jsonl"
    assert notifylog.verify(p) == []
    assert notifylog.append(p, []) == 0 and not p.exists()


def tamper(tmp_path, fn):
    p = tmp_path / f"log{len(list(tmp_path.glob('log*')))}.jsonl"
    notifylog.append(p, entries(4), written_on=WRITTEN)
    ls = lines(p)
    p.write_bytes(b"\n".join(fn(ls)) + b"\n")
    return p


def reforge(raw, **changes):
    """A line with fields changed and its hash recomputed, in canonical form (a clean forgery of one line)."""
    r = json.loads(raw)
    r.update(changes)
    r["hash"] = notifylog._hash(r)
    return notifylog.canon(r).encode("utf-8")


NOT_CANON = "not in canonical form"
HASH = "hash does not match the content of the line"


def test_edits_are_named_exactly(tmp_path):
    def edit(ls):
        assert b'"price": 2.5' in ls[1]
        ls[1] = ls[1].replace(b'"price": 2.5', b'"price": 9.5')
        return ls
    assert notifylog.verify(tamper(tmp_path, edit)) == [f"line 2: {HASH}"]


def test_deleting_a_middle_line_is_named(tmp_path):
    pr = notifylog.verify(tamper(tmp_path, lambda ls: ls[:1] + ls[2:]))
    assert pr == ["line 2: seq is 3, expected 2", "line 2: prev does not match the hash of line 1",
                  "line 3: seq is 4, expected 3"]


def test_inserting_a_line_is_named(tmp_path):
    def ins(ls):
        return ls[:2] + [reforge(ls[0], id="forged", seq=3)] + ls[2:]
    pr = notifylog.verify(tamper(tmp_path, ins))
    assert pr == ["line 3: prev does not match the hash of line 2", "line 4: seq is 3, expected 4",
                  "line 4: prev does not match the hash of line 3", "line 5: seq is 4, expected 5"]


def test_reordering_is_named(tmp_path):
    def swap(ls):
        ls[1], ls[2] = ls[2], ls[1]
        return ls
    assert notifylog.verify(tamper(tmp_path, swap)) == [
        "line 2: seq is 3, expected 2", "line 2: prev does not match the hash of line 1",
        "line 3: seq is 2, expected 3", "line 3: prev does not match the hash of line 2",
        "line 4: prev does not match the hash of line 3"]


def test_duplicating_a_line_is_named(tmp_path):
    pr = notifylog.verify(tamper(tmp_path, lambda ls: ls[:2] + [ls[1]] + ls[2:]))
    assert pr == ["line 3: seq is 2, expected 3", "line 3: prev does not match the hash of line 2",
                  "line 3: duplicate id (first seen on line 2)", "line 4: seq is 3, expected 4",
                  "line 5: seq is 4, expected 5"]


def test_a_cut_line_is_named(tmp_path):
    def trunc(ls):
        ls[3] = ls[3][:-20]
        return ls
    assert notifylog.verify(tamper(tmp_path, trunc)) == ["line 4: not valid JSON"]


def test_a_forged_seq_with_a_fixed_hash_is_still_caught(tmp_path):
    pr = notifylog.verify(tamper(tmp_path, lambda ls: ls[:2] + [reforge(ls[2], seq=7)] + ls[3:]))
    assert pr == ["line 3: seq is 7, expected 3", "line 4: prev does not match the hash of line 3"]


def test_a_missing_field_is_named(tmp_path):
    def nofield(ls):
        r = json.loads(ls[0])
        del r["level"]
        ls[0] = notifylog.canon(r).encode("utf-8")
        return ls
    pr = notifylog.verify(tamper(tmp_path, nofield))
    assert pr == ["line 1: missing field(s) level", f"line 1: {HASH}"]


def test_bad_json_is_named(tmp_path):
    def bad_json(ls):
        ls[1] = b"{not json"
        return ls
    pr = notifylog.verify(tamper(tmp_path, bad_json))
    assert pr == ["line 2: not valid JSON", "line 3: prev does not match the hash of line 2"]


@pytest.mark.parametrize("field,value", [("rules_version", "other"), ("backfilled", True), ("written_on", "2026-01-01"),
                                         ("seq", 2), ("prev", "f" * 64), ("kind", "trend"), ("detail", {}),
                                         ("level", "通過"), ("price", 0.0), ("date", "2020-01-01"), ("id", "x"),
                                         ("code", "1101"), ("name", "n"), ("market", "tpex")])
def test_the_hash_covers_every_field(tmp_path, field, value):
    p = tamper(tmp_path, lambda ls: ls)
    ls = lines(p)
    r = json.loads(ls[0])
    assert r[field] != value
    r[field] = value                                           # canonical form, old hash kept
    ls[0] = notifylog.canon(r).encode("utf-8")
    p.write_bytes(b"\n".join(ls) + b"\n")
    assert f"line 1: {HASH}" in notifylog.verify(p)


# --- byte-level form: a line must be exactly the canonical bytes of what it parses to ------------

def only_canon(tmp_path, fn):
    p = tamper(tmp_path, lambda ls: ls[:1] + [fn(ls[1])] + ls[2:])
    return notifylog.verify(p)


def test_added_whitespace_is_not_canonical(tmp_path):
    assert only_canon(tmp_path, lambda b: b.replace(b'"kind": ', b'"kind":  ', 1)) == [f"line 2: {NOT_CANON}"]
    assert only_canon(tmp_path, lambda b: b"  " + b) == [f"line 2: {NOT_CANON}"]


def test_u_escapes_are_not_canonical(tmp_path):
    assert only_canon(tmp_path, lambda b: b.replace("字".encode(), b"\\u5b57")) == [f"line 2: {NOT_CANON}"]


def test_crlf_is_not_canonical(tmp_path):
    assert only_canon(tmp_path, lambda b: b + b"\r") == [f"line 2: {NOT_CANON}"]


def test_reordered_keys_are_not_canonical(tmp_path):
    def reorder(b):
        r = json.loads(b)
        return json.dumps({k: r[k] for k in reversed(sorted(r))}, ensure_ascii=False,
                          separators=(",", ":")).encode("utf-8")
    assert only_canon(tmp_path, reorder) == [f"line 2: {NOT_CANON}"]


def test_a_duplicate_key_is_not_canonical_before_or_after_the_real_one(tmp_path):
    # a parser taking the first key would read another price; json.loads takes the last
    before = lambda b: b.replace(b'"price": ', b'"price": 0.0, "price": ', 1)  # noqa: E731
    after = lambda b: b[:-1] + b', "price": 0.0}'  # noqa: E731
    assert only_canon(tmp_path, before) == [f"line 2: {NOT_CANON}"]
    assert f"line 2: {NOT_CANON}" in only_canon(tmp_path, after)       # (the changed value breaks the hash too)


def test_a_bom_is_reported(tmp_path):
    assert only_canon(tmp_path, lambda b: b"\xef\xbb\xbf" + b) == [
        "line 2: not valid JSON", "line 3: prev does not match the hash of line 2"]
    pr = notifylog.verify(tamper(tmp_path, lambda ls: [b"\xef\xbb\xbf" + ls[0]] + ls[1:]))
    assert pr[0] == "line 1: not valid JSON"


@pytest.mark.parametrize("lit", ["NaN", "Infinity", "-Infinity"])
def test_nan_and_infinity_literals_are_invalid_json_and_never_raise(tmp_path, lit):
    p = tamper(tmp_path, lambda ls: ls[:1] + [ls[1].replace(b'"price": 2.5', f'"price": {lit}'.encode())] + ls[2:])
    assert notifylog.verify(p)[0] == "line 2: not valid JSON"
    with pytest.raises(notifylog.LogDamaged):
        notifylog.append(p, entries(1, "2026-12-09"), written_on=WRITTEN)
    with pytest.raises(notifylog.LogDamaged):
        notifylog.tail(p)


def test_verify_reports_a_missing_final_newline(tmp_path):
    p = tmp_path / "log.jsonl"
    notifylog.append(p, entries(2), written_on=WRITTEN)
    p.write_bytes(p.read_bytes()[:-1])
    assert notifylog.verify(p) == ["line 2: the file does not end with a newline (last line cut off)"]


def test_dropping_whole_trailing_lines_is_not_detected_by_design(tmp_path):
    # See docs/每日狀態格式.md 「通知紀錄」: the chain cannot see this; the defence is the count and the last
    # hash that `notify` prints, kept elsewhere.
    p = tmp_path / "log.jsonl"
    notifylog.append(p, entries(4), written_on=WRITTEN)
    full = notifylog.tail(p)
    p.write_bytes(b"\n".join(lines(p)[:2]) + b"\n")
    assert notifylog.verify(p) == []
    assert notifylog.tail(p)["count"] == 2 != full["count"]
    assert notifylog.append(p, entries(1, "2026-12-09"), written_on=WRITTEN) == 1
    assert notifylog.verify(p) == []


def test_written_on_is_recorded_covered_and_validated(tmp_path):
    p = tmp_path / "log.jsonl"
    notifylog.append(p, entries(1), written_on="2026-12-05")
    assert json.loads(lines(p)[0])["written_on"] == "2026-12-05"
    with pytest.raises(ValueError):
        notifylog.append(p, entries(1, "2026-12-09"), written_on="yesterday")


def test_written_on_defaults_to_the_taipei_date(tmp_path, monkeypatch):
    from twsig import update
    monkeypatch.setattr(update, "taipei_today", lambda *a: "2031-03-04")
    p = tmp_path / "log.jsonl"
    notifylog.append(p, entries(1))
    assert json.loads(lines(p)[0])["written_on"] == "2031-03-04"


def test_tail(tmp_path):
    p = tmp_path / "log.jsonl"
    assert notifylog.tail(p) == {"count": 0, "last_hash": None, "last_date": None}
    assert not p.exists()
    notifylog.append(p, entries(2) + entries(1, "2026-12-03"), written_on=WRITTEN)
    last = json.loads(lines(p)[-1])
    assert notifylog.tail(p) == {"count": 3, "last_hash": last["hash"], "last_date": "2026-12-03"}
    p.write_bytes(p.read_bytes()[:-1])
    with pytest.raises(notifylog.LogDamaged):
        notifylog.tail(p)


def test_two_holders_of_the_lock_exclude_each_other(tmp_path):
    p = tmp_path / "log.jsonl"
    with notifylog.locked(p) as log:
        assert log.append(entries(1), written_on=WRITTEN) == 1
        with pytest.raises(notifylog.LogLocked):
            with notifylog.locked(p, wait=0.3):
                pass
        with pytest.raises(notifylog.LogLocked):
            notifylog.append(p, entries(1, "2026-12-02"), written_on=WRITTEN)
    assert notifylog.append(p, entries(1, "2026-12-02"), written_on=WRITTEN) == 1
    assert notifylog.verify(p) == []


def test_a_lock_taken_only_to_look_leaves_no_file(tmp_path):
    p = tmp_path / "log.jsonl"
    with notifylog.locked(p) as log:
        assert log.tail() == {"count": 0, "last_hash": None, "last_date": None}
    assert not p.exists()


def test_a_damaged_log_gives_no_tail_or_ids_through_the_lock(tmp_path):
    p = tamper(tmp_path, lambda ls: ls[:1] + ls[2:])
    with notifylog.locked(p) as log:
        assert log.problems
        with pytest.raises(notifylog.LogDamaged):
            log.tail()
        with pytest.raises(notifylog.LogDamaged):
            log.ids
        with pytest.raises(notifylog.LogDamaged):
            log.append(entries(1, "2026-12-09"), written_on=WRITTEN)


def test_append_refuses_a_damaged_file_and_writes_nothing(tmp_path):
    p = tamper(tmp_path, lambda ls: ls[:1] + ls[2:])
    before = p.read_bytes()
    with pytest.raises(notifylog.LogDamaged):
        notifylog.append(p, entries(1, "2026-12-09"), written_on=WRITTEN)
    assert p.read_bytes() == before


def test_append_refuses_a_file_without_final_newline(tmp_path):
    p = tmp_path / "log.jsonl"
    notifylog.append(p, entries(2), written_on=WRITTEN)
    p.write_bytes(p.read_bytes()[:-1])
    before = p.read_bytes()
    with pytest.raises(notifylog.LogDamaged):
        notifylog.append(p, entries(1, "2026-12-09"), written_on=WRITTEN)
    assert p.read_bytes() == before


def test_append_rejects_an_entry_missing_a_field(tmp_path):
    e = entries(1)
    del e[0]["price"]
    with pytest.raises(ValueError, match="price"):
        notifylog.append(tmp_path / "log.jsonl", e, written_on=WRITTEN)


# --- the command ---------------------------------------------------------------------------------

def rules_deciding(d, decided_on):
    """A rule file in `d` (with its crowd reference) whose decision date is `decided_on`."""
    path = write_rules(d)
    r = json.loads(path.read_text(encoding="utf-8"))
    r["decided_on"] = decided_on
    r["version"] = rules.version_of(r)
    path.write_text(rules.dumps(r), encoding="utf-8")
    return path


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    root = tmp_path_factory.mktemp("nworld")
    tw, tp, reg = make_world(root, rebound_at=250)
    rp = rules_deciding(root / "rules", D[0])
    ip = root / "inputs.json"
    ip.write_text(json.dumps(INPUTS, ensure_ascii=False), encoding="utf-8")
    return tw, tp, reg, rp, ip


@pytest.fixture
def env(world, monkeypatch):
    tw, tp, reg, rp, ip = world
    use(monkeypatch, tw, tp, reg)
    monkeypatch.setattr(config, "RULES_DIR", rp.parent)
    return rp, ip


def run(capsys, ip, log, *extra):
    rc = main(["notify", "--inputs", str(ip), "--log", str(log), *extra])
    cap = capsys.readouterr()
    return rc, cap.out, cap.err


def test_notify_writes_a_state_days_entries_and_reruns_add_nothing(env, tmp_path, capsys):
    rp, ip = env
    log = tmp_path / "log.jsonl"
    day = D[250]
    rc, out, err = run(capsys, ip, log, "--date", day)
    assert rc == 0, err
    rows = [json.loads(x) for x in lines(log)]
    assert rows and all(r["date"] == day and r["backfilled"] is False for r in rows)
    assert "rebound" in {r["kind"] for r in rows}
    assert str(len(rows)) in out and "ok" not in out and rows[0]["id"] not in out
    before = log.read_bytes()
    rc, out, err = run(capsys, ip, log, "--date", day)
    assert rc == 0 and log.read_bytes() == before and "0" in out
    assert notifylog.verify(log) == []


def _set_complete(path, day):
    con = sqlite3.connect(path)
    con.execute("INSERT OR REPLACE INTO meta VALUES('complete_through', ?)", (day,))
    con.commit()
    con.close()


def test_notify_waits_for_the_otc_database_when_the_state_needs_it(tmp_path, monkeypatch, capsys):
    day = D[DISP_ANN]                                             # the OTC stock 6488 has a new notice that day
    root = tmp_path / "w"
    tw, tp, reg = make_world(root, tp_complete=D[DISP_ANN - 1])
    rp = rules_deciding(root / "rules", D[0])
    use(monkeypatch, tw, tp, reg)
    monkeypatch.setattr(config, "RULES_DIR", rp.parent)
    ip = root / "inputs.json"
    ip.write_text(json.dumps(INPUTS, ensure_ascii=False), encoding="utf-8")       # holds the OTC stock 6488
    s = state_mod.build(day, INPUTS, rp)
    assert s["final"] is False and any("not final" in w and D[DISP_ANN - 1] in w for w in s["warnings"])
    log = tmp_path / "log.jsonl"
    rc, out, err = run(capsys, ip, log, "--date", day)
    assert rc == 1 and not log.exists() and out == ""
    assert f"the tpex database is complete through {D[DISP_ANN - 1]}" in err
    assert err.rstrip().endswith("nothing was written")
    listed = {"settings": {}, "holdings": [INPUTS["holdings"][0]], "sold": [], "ideas": []}
    assert state_mod.build(day, listed, rp)["final"] is True      # listed-only, not a rebound day: unaffected
    _set_complete(tp, day)                                        # the OTC database catches up
    s = state_mod.build(day, INPUTS, rp)
    assert s["final"] is True and s["stocks"][2]["status"] == "ok"
    want = notifylog.derive(s)
    assert ("notice", "6488") in kinds(want)
    rc, out, err = run(capsys, ip, log, "--date", day)
    assert rc == 0, err
    ids = [json.loads(x)["id"] for x in lines(log)]
    assert ids[:-1] == [e["id"] for e in want] and json.loads(lines(log)[-1])["kind"] == "day"


def test_a_rebound_day_needs_the_otc_database_even_for_listed_only_inputs(tmp_path, monkeypatch):
    root = tmp_path / "w"
    tw, tp, reg = make_world(root, rebound_at=N - 1, tp_complete=D[-2])
    rp = rules_deciding(root / "rules", D[0])
    use(monkeypatch, tw, tp, reg)
    listed = {"settings": {}, "holdings": [INPUTS["holdings"][0]], "sold": [], "ideas": []}
    s = state_mod.build(D[-1], listed, rp)
    assert s["market"]["rebound"]["today"] is True and s["final"] is False
    with pytest.raises(state_mod.Refused, match="rebound day"):
        state_mod.market_states(D[-5], D[-1], rp)                 # back-filling that day is refused too
    _set_complete(tp, D[-1])
    assert state_mod.build(D[-1], listed, rp)["final"] is True
    assert state_mod.market_states(D[-5], D[-1], rp)[-1] == state_mod.build(D[-1], listed, rp)["market"]


def test_notify_refuses_a_provisional_state(env, tmp_path, monkeypatch, capsys):
    rp, ip = env
    behind = {"twse": DATE, "tpex": "2026-11-30"}
    monkeypatch.setattr(state_mod, "build", lambda *a, **k: dict(mkstate(), final=False, data_through=behind))
    log = tmp_path / "log.jsonl"
    rc, out, err = run(capsys, ip, log, "--date", D[250])
    assert rc == 1 and not log.exists()
    assert err.strip() == (f"notify: the state for {DATE} is not final (the tpex database is complete through "
                           "2026-11-30, and this state needs it); nothing was written")


def test_notify_refuses_a_date_after_the_complete_day(world, tmp_path, monkeypatch, capsys):
    tw, tp, reg, rp, ip = world
    tw2, tp2, reg2 = make_world(tmp_path / "w", tw_complete=D[-3])
    use(monkeypatch, tw2, tp2, reg2)
    monkeypatch.setattr(config, "RULES_DIR", rp.parent)
    log = tmp_path / "log.jsonl"
    rc, out, err = run(capsys, ip, log, "--date", D[-1])
    assert rc == 1 and not log.exists() and err.startswith("notify: ") and err.rstrip().endswith("nothing was written")


def test_notify_refuses_a_damaged_log(env, tmp_path, capsys):
    rp, ip = env
    log = tmp_path / "log.jsonl"
    notifylog.append(log, entries(3), written_on=WRITTEN)
    ls = lines(log)
    log.write_bytes(b"\n".join(ls[:1] + ls[2:]) + b"\n")
    before = log.read_bytes()
    rc, out, err = run(capsys, ip, log, "--date", D[250])
    assert rc == 1 and log.read_bytes() == before
    assert "line 2:" in err and err.strip().endswith("nothing was written")


def test_notify_refuses_dates_before_the_decision_date(env, tmp_path, monkeypatch, capsys):
    rp, ip = env
    lo = D[40]
    p = rules_deciding(tmp_path / "rules", D[100])
    monkeypatch.setattr(config, "RULES_DIR", p.parent)
    log = tmp_path / "log.jsonl"
    rc, out, err = run(capsys, ip, log, "--date", lo)
    assert rc == 1 and not log.exists()
    assert err.strip() == f"notify: {lo} is before the rule file's decision date {D[100]}; nothing was written"
    rc, out, err = run(capsys, ip, log, "--date", D[250], "--backfill-from", lo)
    assert rc == 1 and not log.exists()
    assert err.strip() == (f"notify: --backfill-from {lo} is before the rule file's decision date {D[100]}; "
                           "nothing was written")


def test_notify_refuses_out_of_order_dates(env, tmp_path, capsys):
    rp, ip = env
    log = tmp_path / "log.jsonl"
    notifylog.append(log, entries(1, D[260]), written_on=WRITTEN)
    before = log.read_bytes()
    rc, out, err = run(capsys, ip, log, "--date", D[250])
    assert rc == 1 and log.read_bytes() == before
    assert err.strip() == (f"notify: {D[250]} is earlier than the last date in the log ({D[260]}); "
                           "nothing was written")


def test_backfill_equals_day_by_day_market_kinds(env, tmp_path, capsys):
    rp, ip = env
    first, last = D[240], D[260]
    log = tmp_path / "bf.jsonl"
    rc, out, err = run(capsys, ip, log, "--date", last, "--backfill-from", first)
    assert rc == 0, err
    rows = [json.loads(x) for x in lines(log)]
    assert rows and all(r["backfilled"] is True for r in rows)
    assert {r["kind"] for r in rows} <= {"shock", "rebound", "trend", "day"} and "shock" in {r["kind"] for r in rows}
    assert [r["date"] for r in rows] == sorted(r["date"] for r in rows)
    assert [r["date"] for r in rows if r["kind"] == "day"] == D[240:261]
    inp = inputs_mod.load(ip)
    want = []
    for d in D[240:261]:
        s = state_mod.build(d, inp, rp)
        want += [e for e in notifylog.derive(s) if e["kind"] in ("shock", "rebound", "trend")]
    assert any(e["kind"] == "notice" for e in notifylog.derive(state_mod.build(D[242], inp, rp)))   # stock kinds exist
    got = [{k: v for k, v in r.items() if k not in ("backfilled", "written_on", "seq", "prev", "hash")}
           for r in rows if r["kind"] != "day"]
    assert got == want
    assert notifylog.verify(log) == []
    before = log.read_bytes()
    rc, out, err = run(capsys, ip, log, "--date", last, "--backfill-from", first)
    assert rc == 0 and log.read_bytes() == before                     # the same back-fill again adds nothing


def test_market_states_equal_build_market(env):
    rp, ip = env
    inp = inputs_mod.load(ip)
    got = state_mod.market_states(D[200], D[270], rp)
    assert [m["date"] for m in got] == D[200:271]
    assert any(m["rebound"]["today"] for m in got) and any(m["shock"]["alert_today"] for m in got)
    for m in got:
        assert m == state_mod.build(m["date"], inp, rp)["market"]
    assert any(m["rebound"]["limit_up"] for m in got)


def test_every_logged_entry_carries_rules_version(env, tmp_path, capsys):
    rp, ip = env
    log = tmp_path / "log.jsonl"
    run(capsys, ip, log, "--date", D[250])
    assert all(json.loads(x)["rules_version"] == json.loads(rp.read_text(encoding="utf-8"))["version"]
               for x in lines(log))


def test_backfill_ending_on_a_day_with_stock_notifications_writes_none_of_them(env, tmp_path, capsys):
    rp, ip = env
    log = tmp_path / "bf.jsonl"
    assert any(e["kind"] == "notice" for e in notifylog.derive(state_mod.build(D[242], inputs_mod.load(ip), rp)))
    rc, out, err = run(capsys, ip, log, "--date", D[242], "--backfill-from", D[240])
    assert rc == 0, err
    written = {json.loads(x)["kind"] for x in lines(log)}          # a quiet market still writes its day lines
    assert written <= {"shock", "rebound", "trend", "day"}


def test_notify_prints_the_tail_after_every_run_and_records_written_on(env, tmp_path, monkeypatch, capsys):
    from twsig import update
    rp, ip = env
    monkeypatch.setattr(update, "taipei_stamp", lambda *a: "2031-03-04T07:30+08:00")
    log = tmp_path / "log.jsonl"
    rc, out, err = run(capsys, ip, log, "--date", D[250])
    assert rc == 0, err
    t = notifylog.tail(log)
    assert out.splitlines()[-1] == f"notify: log has {t['count']} entries; last hash {t['last_hash']}"
    assert len(t["last_hash"]) == 64 and t["count"] == len(lines(log))
    assert {json.loads(x)["written_on"] for x in lines(log)} == {"2031-03-04"}
    rc, out, err = run(capsys, ip, log, "--date", D[250])                     # adds nothing, still prints it
    assert rc == 0 and out.splitlines()[-1] == f"notify: log has {t['count']} entries; last hash {t['last_hash']}"


def test_notify_on_a_quiet_day_writes_only_the_day_line(env, tmp_path, capsys):
    rp, ip = env
    log = tmp_path / "log.jsonl"
    rc, out, err = run(capsys, ip, log, "--date", D[100])                     # a quiet day
    assert rc == 0, err
    t = notifylog.tail(log)
    assert [json.loads(x)["kind"] for x in lines(log)] == ["day"]
    assert out.splitlines() == [f"notify: 1 entry added to {log}",
                                f"notify: log has 1 entries; last hash {t['last_hash']}"]


def test_notify_refuses_a_log_with_nan(env, tmp_path, capsys):
    rp, ip = env
    log = tmp_path / "log.jsonl"
    notifylog.append(log, entries(2), written_on=WRITTEN)
    ls = lines(log)
    log.write_bytes(b"\n".join([ls[0], ls[1].replace(b'"price": 2.5', b'"price": NaN')]) + b"\n")
    before = log.read_bytes()
    rc, out, err = run(capsys, ip, log, "--date", D[250])
    assert rc == 1 and log.read_bytes() == before and out == ""
    assert err.splitlines() == ["notify: line 2: not valid JSON",
                                f"notify: the log {log} has 1 problem(s); nothing was written"]


def test_notify_refuses_when_another_run_holds_the_log(env, tmp_path, monkeypatch, capsys):
    rp, ip = env
    real = notifylog.locked
    monkeypatch.setattr(notifylog, "locked", lambda path, wait=5.0: real(path, wait=0.2))
    log = tmp_path / "log.jsonl"
    with real(log):
        rc, out, err = run(capsys, ip, log, "--date", D[250])
    assert rc == 1 and out == ""
    assert err.strip() == (f"notify: the log {log} is in use by another run; it may be another run still building "
                           "the state, so run the command again later; nothing was written")
    assert not log.exists()


WRONG = {"id": [[1], {"a": 1}, 5, None], "date": [5, ["2026-12-01"]], "kind": [5, ["x"]], "code": [5, ["1"]],
         "name": [5, {"a": 1}], "market": [5, ["x"]], "tested": [1, "yes", ["x"]], "level": [5, ["x"]], "price": ["1", [1], True],
         "rules_version": [5, ["v"]], "backfilled": [1, "no", None], "written_on": [5, ["2026-12-02"], "2026-13-01"],
         "seq": ["1", 1.0, True, [1]], "prev": [5, ["0"], None], "hash": [5, {"a": 1}, None]}


@pytest.mark.parametrize("field,value", [(f, v) for f, vs in WRONG.items() for v in vs],
                         ids=lambda x: repr(x)[:20])
def test_a_wrong_typed_field_is_a_problem_never_an_exception(tmp_path, field, value):
    p = tamper(tmp_path, lambda ls: ls)
    ls = lines(p)
    r = json.loads(ls[0])
    r[field] = value
    ls[0] = notifylog.canon(r).encode("utf-8")
    p.write_bytes(b"\n".join(ls) + b"\n")
    pr = notifylog.verify(p)
    assert pr and all(m.startswith("line ") for m in pr)
    with notifylog.locked(p) as log:
        assert log.problems == pr
    with pytest.raises(notifylog.LogDamaged):
        notifylog.append(p, entries(1, "2026-12-09"), written_on=WRITTEN)
    with pytest.raises(notifylog.LogDamaged):
        notifylog.tail(p)


def test_an_unhashable_id_gives_the_wrong_type_message(tmp_path):
    for bad in ([1], {"a": 1}):
        p = tamper(tmp_path, lambda ls: [reforge(ls[0], id=bad)] + ls[1:])
        assert notifylog.verify(p)[0] == "line 1: wrong type for field(s) id"


@pytest.mark.parametrize("bad", [[1], {"a": 1}])
def test_notify_refuses_a_log_with_an_unhashable_id(env, tmp_path, capsys, bad):
    rp, ip = env
    log = tmp_path / "log.jsonl"
    notifylog.append(log, entries(2), written_on=WRITTEN)
    ls = lines(log)
    log.write_bytes(b"\n".join([ls[0], reforge(ls[1], id=bad)]) + b"\n")
    before = log.read_bytes()
    rc, out, err = run(capsys, ip, log, "--date", D[250])
    assert rc == 1 and out == "" and log.read_bytes() == before
    assert err.splitlines() == ["notify: line 2: wrong type for field(s) id",
                                f"notify: the log {log} has 1 problem(s); nothing was written"]


def test_written_on_must_be_a_date_not_before_the_entry_date(tmp_path):
    p = tamper(tmp_path, lambda ls: ls)
    for bad, msg in (("2026-11-30", "line 1: written_on 2026-11-30 is earlier than date 2026-12-01"),
                     ("soon", "line 1: written_on is not a date YYYY-MM-DD")):
        ls = lines(p)
        ls[0] = reforge(ls[0], written_on=bad)
        q = tmp_path / "w.jsonl"
        q.write_bytes(b"\n".join(ls) + b"\n")
        pr = notifylog.verify(q)
        assert pr[0] == msg
    ls = lines(p)
    ls[0] = reforge(ls[0], written_on="2026-12-01")                      # the same day is fine
    q.write_bytes(b"\n".join(ls) + b"\n")
    assert notifylog.verify(q) == ["line 2: prev does not match the hash of line 1"]


def test_append_refuses_to_write_before_the_entry_date(tmp_path):
    with pytest.raises(ValueError, match="cannot be written"):
        notifylog.append(tmp_path / "log.jsonl", entries(1, "2026-12-09"), written_on="2026-12-08")
    assert not (tmp_path / "log.jsonl").exists()
