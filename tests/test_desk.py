import datetime
import json
import sqlite3
import subprocess
import sys
import threading

import pytest
from desk_helpers import PYTHONPATH_SRC
from helpers import make_db
from test_main_desk import BASE, PLAN, make_home

from twsig import config, fsutil, ledger
from twsig.daily import desk
from twsig.taipei import TAIPEI

NOW = datetime.datetime(2026, 11, 28, 10, 0, tzinfo=TAIPEI)          # a Saturday: the list day is Friday the 27th
LIST_DAY = "2026-11-27"


def row(code, kind, date, market="twse"):
    return {"code": code, "market": market, "kind": kind, "date": date}


def write_plan(home, day, actions, provisional=False):
    folder = home / "days" / day / ("provisional" if provisional else "")
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "plan.json").write_text(json.dumps({"format": 1, "date": day, "actions": actions}), encoding="utf-8")


def book_with(*acks):
    return {**ledger.book([]), "acks": list(acks)}


def test_pending_actions_collects_across_days_and_drops_the_acknowledged(tmp_path):
    write_plan(tmp_path, "2026-12-17", [row("2330", "exr", "2026-12-17")])
    write_plan(tmp_path, "2026-12-18", [row("2454", "red", "2026-12-18", "tpex")], provisional=True)
    write_plan(tmp_path, "2026-12-19", [row("2330", "exr", "2026-12-17")])       # the same action listed again
    both = [row("2330", "exr", "2026-12-17"), row("2454", "red", "2026-12-18", "tpex")]
    assert desk.pending_actions(tmp_path, book_with()) == both
    ack = {"what": "action", "code": "2330", "on": "2026-12-17", "kind": "exr"}
    assert desk.pending_actions(tmp_path, book_with(ack)) == [both[1]]
    other_kind = {**ack, "kind": "red"}
    assert desk.pending_actions(tmp_path, book_with(other_kind)) == both


def test_pending_actions_skips_unreadable_plan_files(tmp_path):
    write_plan(tmp_path, "2026-12-17", [row("2330", "exr", "2026-12-17")])
    for day, text in (("2026-12-18", "{not json"), ("2026-12-19", "[1, 2]"), ("2026-12-20", '{"actions": 5}')):
        (tmp_path / "days" / day).mkdir(parents=True)
        (tmp_path / "days" / day / "plan.json").write_text(text, encoding="utf-8")
    (tmp_path / "days" / "2026-12-21" / "provisional").mkdir(parents=True)          # folder without a file
    assert desk.pending_actions(tmp_path, book_with()) == [row("2330", "exr", "2026-12-17")]
    assert desk.pending_actions(tmp_path / "nowhere", book_with()) == []


def test_desk_imports_no_pandas():
    out = subprocess.run([sys.executable, "-c",
                          "import sys; import twsig.daily.desk; "
                          "print('pandas' in sys.modules, 'numpy' in sys.modules)"],
                         capture_output=True, text=True, env=PYTHONPATH_SRC)
    assert out.stdout.split() == ["False", "False"], out.stderr


# ---- first-time setup

PAYLOAD = {
    "settings": {"trend_rule": False, "stock_share": 0.2},
    "cash": 20000,
    "holdings": [{"code": c, "shares": n, "cost": cost, "buy_date": d} for c, n, cost, d in (
        ("2327", 160, 344.0, None), ("2313", 130, 180.0, "2026-09-02"), ("1101", 1000, 40.5, None),
        ("2330", 100, 600.0, "2026-10-01"), ("2454", 20, 1000.0, None), ("2327", 40, 300.0, "2026-08-03"))],
    "others": [{"key": "00646", "name": "元大S&P500", "shares": 100, "value": 10000}],
}


def test_setup_writes_everything_on_the_list_day(tmp_path):
    home = tmp_path / "home"
    lines = desk.setup(home, PAYLOAD, NOW, LIST_DAY)
    assert [x["type"] for x in lines] == ["settings", "cash"] + ["open"] * 6 + ["other"]
    assert {x["date"] for x in lines} == {LIST_DAY}
    assert [x["seq"] for x in lines] == list(range(1, 10))
    assert lines[0]["stock_share"] == 0.2 and lines[0]["trend_rule"] is False
    assert lines[1]["amount"] == 20000 and lines[1]["note"] == "setup"
    assert [x["lot"] for x in lines[2:8]] == [f"open-{i}" for i in range(1, 7)]
    assert lines[2]["buy_date"] is None and lines[3]["buy_date"] == "2026-09-02"
    assert lines[8]["key"] == "00646"
    assert ledger.read(home / "ledger.jsonl") == lines
    assert {x["at"] for x in lines} == {"2026-11-28T10:00+08:00"}
    bk = desk.book(home, LIST_DAY)
    assert bk["cash"] == 20000 and sorted(l["lot"] for l in bk["lots"]) == [f"open-{i}" for i in range(1, 7)]


def test_setup_leaves_out_empty_settings_and_zero_cash(tmp_path):
    lines = desk.setup(tmp_path / "home", {"settings": {}, "cash": 0, "holdings": [], "others": []}, NOW, LIST_DAY)
    assert lines == []
    lines = desk.setup(tmp_path / "other", {"cash": 5}, NOW, LIST_DAY)
    assert [x["type"] for x in lines] == ["cash"]


def test_setup_twice_is_refused_and_changes_nothing(tmp_path):
    home = tmp_path / "home"
    desk.setup(home, PAYLOAD, NOW, LIST_DAY)
    before = (home / "ledger.jsonl").read_bytes()
    with pytest.raises(desk.Refused) as e:
        desk.setup(home, PAYLOAD, NOW, LIST_DAY)
    assert e.value.problems == ["the ledger already has events; setup is only for an empty ledger"]
    assert str(e.value) == e.value.problems[0]
    assert (home / "ledger.jsonl").read_bytes() == before


def test_setup_counts_a_voided_event_as_an_event(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    ledger.append(home / "ledger.jsonl", {"type": "cash", "date": "2026-11-01", "amount": 5, "note": "x"},
                  "2026-11-01T09:00+08:00")
    ledger.append(home / "ledger.jsonl", {"type": "void", "date": "2026-11-01", "target": 1},
                  "2026-11-01T09:01+08:00")
    with pytest.raises(desk.Refused) as e:
        desk.setup(home, PAYLOAD, NOW, LIST_DAY)
    assert e.value.problems == ["the ledger already has events; setup is only for an empty ledger"]


def test_setup_with_one_bad_row_writes_nothing_and_names_the_row(tmp_path):
    home = tmp_path / "home"
    bad = json.loads(json.dumps(PAYLOAD))
    bad["holdings"][1]["cost"] = -5
    bad["holdings"][3]["shares"] = 0
    bad["others"][0]["value"] = "x"
    bad["settings"]["stock_share"] = 3
    with pytest.raises(desk.Refused) as e:
        desk.setup(home, bad, NOW, LIST_DAY)
    p = e.value.problems
    for place in ("settings.stock_share", "holdings[1].cost", "holdings[3].shares", "others[0].value"):
        assert any(x.startswith(place) for x in p), (place, p)
    assert not (home / "ledger.jsonl").exists()
    assert not home.exists()


def test_setup_checks_the_payload_itself(tmp_path):
    home = tmp_path / "home"
    for payload, place in (({"cash": 1, "extra": 1}, "extra"), ({}, "cash"), ({"cash": -1}, "cash"),
                           ({"cash": float("inf")}, "cash"), ({"cash": True}, "cash"),
                           ({"cash": 1, "holdings": {}}, "holdings"), ({"cash": 1, "others": [3]}, "others[0]"),
                           ({"cash": 1, "holdings": [{"code": "2330", "shares": 1, "cost": 1, "buy_date": None,
                                                      "lot": "x"}]}, "holdings[0].lot"),
                           ({"cash": 1, "holdings": [{"code": "2330", "shares": 1, "cost": 1,
                                                      "buy_date": "2026-11-30"}]}, "holdings[0].buy_date"),
                           ([], "payload")):
        with pytest.raises(desk.Refused) as e:
            desk.setup(home, payload, NOW, LIST_DAY)
        assert any(x.startswith(place) for x in e.value.problems), (payload, e.value.problems)
        assert not home.exists()


def test_setup_without_price_data_is_refused(tmp_path):
    home = tmp_path / "home"
    with pytest.raises(desk.Refused) as e:
        desk.setup(home, PAYLOAD, NOW, None)
    assert e.value.problems == ["no listed price data; run the update first"]
    assert not home.exists()


def test_setup_raises_the_oserror_when_writing_fails_midway(tmp_path, monkeypatch):
    home = tmp_path / "home"
    real, calls = fsutil.append_fd, []

    def flaky(fd, line):
        calls.append(line)
        if len(calls) == 3:
            raise OSError(28, "No space left on device")
        real(fd, line)
    monkeypatch.setattr(fsutil, "append_fd", flaky)
    with pytest.raises(OSError):
        desk.setup(home, PAYLOAD, NOW, LIST_DAY)
    assert len((home / "ledger.jsonl").read_text(encoding="utf-8").splitlines()) == 2
    monkeypatch.setattr(fsutil, "append_fd", real)
    with pytest.raises(desk.Refused) as e:
        desk.setup(home, PAYLOAD, NOW, LIST_DAY)
    assert e.value.problems == ["the ledger already has events; setup is only for an empty ledger"]


def test_list_day_is_the_newest_listed_price_day(tmp_path):
    px = [(d, "0050", 1.0, 1.0, 1.0, 1.0, 1, 1, "", 0.0) for d in ("2026-11-25", "2026-11-27", "2026-11-26")]
    path = make_db(tmp_path, px=px)
    assert desk.list_day(path) == "2026-11-27"
    assert desk.list_day(make_db(tmp_path, name="empty.db")) is None
    missing = tmp_path / "none.db"
    assert desk.list_day(missing) is None and not missing.exists()


def test_list_day_defaults_to_the_listed_database(tmp_path, monkeypatch):
    px = [("2026-11-26", "0050", 1.0, 1.0, 1.0, 1.0, 1, 1, "", 0.0)]
    monkeypatch.setattr(config, "TWSE_DB", make_db(tmp_path, px=px))
    assert desk.list_day() == "2026-11-26"


# ---- the shared actions of the commands and the server

@pytest.fixture
def desk_world(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "TWSE_DB", tmp_path / "no-such.db")      # no holiday table: next weekday
    home = make_home(tmp_path)
    day = home / "days" / PLAN["date"]
    (day / "state.json").write_text('{"state": 1}\n', encoding="utf-8")
    (day / "ranking.json").write_text('{"ranking": 2}\n', encoding="utf-8")
    (day / "series.json").write_text(json.dumps({"date": PLAN["date"], "series": {"2327": {"code": "2327"}}}),
                                     encoding="utf-8")
    write_plan(home, "2026-11-26", [row("2327", "exr", "2026-11-26")])
    return home


def test_day_and_series_read_the_current_list(desk_world, tmp_path):
    d = desk.day(desk_world)
    assert set(d) == {"date", "kind", "state", "plan", "ranking", "latest"}
    assert (d["date"], d["kind"], d["state"], d["ranking"]) == (LIST_DAY, "provisional", {"state": 1},
                                                              {"ranking": 2})
    assert d["latest"] == {"date": LIST_DAY, "kind": "provisional"}
    assert d["plan"]["slots"]["amount"] == PLAN["slots"]["amount"]
    assert desk.series(desk_world, "2327") == {"code": "2327"}
    assert desk.series(desk_world, "9999") is None
    assert desk.day(tmp_path / "nowhere") is None and desk.series(tmp_path / "nowhere", "2327") is None


def test_the_plan_is_the_final_lists_and_the_prices_the_newest(desk_world):
    from twsig import notifylog
    # the list day made final (its day line), then a newer provisional list with newer prices
    e = notifylog.day_entry({"date": LIST_DAY, "market": {"index_close": 1.0}, "rules_version": "v"}, 0,
                            {"inputs_sha256": None, "state_sha256": None, "plan_sha256": None},
                            "2026-11-28T07:00+08:00", None)
    (desk_world / "log").mkdir(exist_ok=True)
    notifylog.append(desk_world / "log" / "notify.jsonl", [e], False, written_on="2026-11-28")
    new = desk_world / "days" / "2026-11-30" / "provisional"
    new.mkdir(parents=True)
    (new / "plan.json").write_text(json.dumps({**PLAN, "date": "2026-11-30"}), encoding="utf-8")
    (new / "state.json").write_text('{"state": 3}\n', encoding="utf-8")
    (new / "ranking.json").write_text('{"ranking": 4}\n', encoding="utf-8")
    (new / "series.json").write_text(json.dumps({"date": "2026-11-30", "series": {"2330": {"code": "2330"}}}),
                                     encoding="utf-8")
    d = desk.day(desk_world)
    assert (d["date"], d["kind"], d["ranking"], d["plan"]["date"]) == (LIST_DAY, "final", {"ranking": 2}, LIST_DAY)
    assert d["state"] == {"state": 3} and d["latest"] == {"date": "2026-11-30", "kind": "provisional"}
    assert desk.view(desk_world, NOW)["plan_date"] == LIST_DAY
    # a chart from the newest list's series first, else from the list's
    assert desk.series(desk_world, "2330") == {"code": "2330"}
    assert desk.series(desk_world, "2327") == {"code": "2327"}


def test_day_names_the_file_it_cannot_read(desk_world):
    (desk_world / "days" / LIST_DAY / "ranking.json").write_text("{nope", encoding="utf-8")
    with pytest.raises(desk.Refused) as e:
        desk.day(desk_world)
    assert "ranking.json" in e.value.problems[0] and "cannot be read" in e.value.problems[0]


def test_view_and_book_and_current_plan(desk_world, tmp_path):
    v = desk.view(desk_world, NOW)
    assert v["kind"] == "provisional" and v["plan_date"] == LIST_DAY and v["for_open"] == "2026-11-30"
    plan, kind = desk.current_plan(desk_world)
    assert kind == "provisional" and plan["date"] == LIST_DAY
    assert desk.view(tmp_path / "nowhere", NOW) is None and desk.current_plan(tmp_path / "nowhere") is None
    assert desk.book(desk_world)["cash"] == 74325.0
    assert desk.book(desk_world, "2026-09-30")["cash"] == 0


def test_add_event_writes_and_returns_the_line(desk_world):
    ev = {"type": "pick", "date": "2026-11-28", "code": "1802", "plan_date": LIST_DAY, "kind": "entry",
          "amount": PLAN["slots"]["amount"], "by": "user", "idea": None}
    line = desk.add_event(desk_world, ev, NOW)
    assert line == {**ev, "seq": len(BASE) + 1, "at": "2026-11-28T10:00+08:00"}
    assert ledger.read(desk_world / "ledger.jsonl")[-1] == line


def test_add_event_refusals_leave_the_ledger_unchanged(desk_world, tmp_path):
    path = desk_world / "ledger.jsonl"
    before = path.read_bytes()
    pick = {"type": "pick", "date": "2026-11-28", "code": "1802", "plan_date": LIST_DAY, "kind": "entry",
            "amount": PLAN["slots"]["amount"], "by": "user", "idea": None}
    ack = {"type": "ack", "date": "2026-11-28", "what": "action", "code": "2327", "on": "2026-11-26", "kind": "exr"}
    cases = [
        ({**pick, "date": "2026-11-29"}, "date: 2026-11-29 is after today (2026-11-28, Taipei time)"),
        ({**pick, "code": "9999"}, "9999 is not a candidate of the plan"),
        ({**pick, "idea": "i1"}, "idea: must be null for a pick of kind entry"),
        ({**ack, "code": "2330"}, "ack: 2330 has no unconfirmed action exr on 2026-11-26"),
        ({**ack, "kind": "red"}, "ack: 2327 has no unconfirmed action red on 2026-11-26"),
        ({**ack, "on": "2026-11-25"}, "ack: 2327 has no unconfirmed action exr on 2026-11-25"),
        ({"type": "cash", "date": "2026-11-28", "amount": 0, "note": ""}, "amount"),
    ]
    for ev, msg in cases:
        with pytest.raises(desk.Refused) as e:
            desk.add_event(desk_world, ev, NOW)
        assert any(msg in p for p in e.value.problems), (ev, e.value.problems)
        assert path.read_bytes() == before
    fresh = tmp_path / "new" / "home"
    with pytest.raises(desk.Refused):
        desk.add_event(fresh, ack, NOW)
    assert not (tmp_path / "new").exists()


def test_ack_matches_one_pending_action_once(desk_world):
    ack = {"type": "ack", "date": "2026-11-28", "what": "action", "code": "2327", "on": "2026-11-26", "kind": "exr"}
    assert desk.add_event(desk_world, ack, NOW)["type"] == "ack"
    with pytest.raises(desk.Refused) as e:                              # already acknowledged: matches none
        desk.add_event(desk_world, ack, NOW)
    assert e.value.problems == ["ack: 2327 has no unconfirmed action exr on 2026-11-26"]


PICK_1802 = {"type": "pick", "date": "2026-11-28", "code": "1802", "plan_date": LIST_DAY, "kind": "entry",
             "amount": PLAN["slots"]["amount"], "by": "user", "idea": None}


def choose_last(seen):
    def choose(n, k):
        seen.append((n, k))
        return [n - 1]
    return choose


def test_draw_uses_the_given_chooser(desk_world):
    seen = []

    def choose(n, k):
        seen.append((n, k))
        return [0, 2]
    lines = desk.draw(desk_world, "entry", NOW, choose=choose)
    assert seen == [(3, 2)]
    assert [x["code"] for x in lines] == ["1802", "1804"]                # the first and last sorted candidates
    assert lines[0]["by"] == "draw" and lines[0]["amount"] == PLAN["slots"]["amount"]
    assert lines[0]["date"] == "2026-11-28" and lines[0]["plan_date"] == LIST_DAY
    assert ledger.read(desk_world / "ledger.jsonl")[-2:] == lines


def test_draw_takes_the_candidates_not_yet_ticked(desk_world):
    desk.add_event(desk_world, PICK_1802, NOW)
    seen = []
    lines = desk.draw(desk_world, "entry", NOW, choose=choose_last(seen))      # 1803, 1804 and one slot are left
    assert seen == [(2, 1)] and [x["code"] for x in lines] == ["1804"]


def test_draw_refusals(desk_world, tmp_path):
    with pytest.raises(desk.Refused) as e:
        desk.draw(desk_world, "rebuy", NOW, choose=lambda n, k: [0])
    assert e.value.problems == [f"draw: no rebuy slot left in the plan of {LIST_DAY}"]
    with pytest.raises(desk.Refused) as e:
        desk.draw(tmp_path / "nowhere", "entry", NOW, choose=lambda n, k: [0])
    assert e.value.problems[0].startswith("draw: no current plan in ")


def test_draw_with_the_default_chooser(desk_world):
    lines = desk.draw(desk_world, "entry", NOW)
    assert len(lines) == 2 and [x["code"] for x in lines] == sorted(x["code"] for x in lines)


def test_anchor_reports_through_record_problems(tmp_path, monkeypatch):
    from twsig.daily import home as home_mod
    monkeypatch.setattr(home_mod, "record_problems", lambda h, a: ["restart me"])
    assert desk.anchor(tmp_path, tmp_path / "a.jsonl") == {"problems": ["restart me"], "last": None}


def test_desk_exposes_refused_with_problems():
    e = desk.Refused(["a", "b"])
    assert isinstance(e, ValueError) and e.problems == ["a", "b"] and str(e) == "a; b"


# ---- fix round 1

def test_a_bad_chooser_result_is_a_programming_error_before_anything_is_written(desk_world):
    path = desk_world / "ledger.jsonl"
    before = path.read_bytes()
    for bad in ([0, 0], [0, 1, 2], [0], [3, 0], [-1, 0], [0, 1.0], [0, True], []):
        with pytest.raises(ValueError):
            desk.draw(desk_world, "entry", NOW, choose=lambda n, k, b=bad: b)
        assert path.read_bytes() == before


def test_draw_refuses_an_unknown_kind(desk_world):
    with pytest.raises(desk.Refused) as e:
        desk.draw(desk_world, "zzz", NOW, choose=lambda n, k: [0])
    assert len(e.value.problems) == 1 and "zzz" in e.value.problems[0]


def test_a_failed_draw_carries_the_lines_it_wrote_whatever_the_error(desk_world, monkeypatch):
    path = desk_world / "ledger.jsonl"
    before = path.read_bytes()
    real, calls = fsutil.append_fd, []

    def flaky(fd, text):
        calls.append(text)
        if len(calls) == 2:
            raise OSError(28, "No space left on device")
        real(fd, text)
    monkeypatch.setattr(fsutil, "append_fd", flaky)
    with pytest.raises(OSError) as e:
        desk.draw(desk_world, "entry", NOW, choose=lambda n, k: [0, 1])
    assert [x["code"] for x in e.value.written] == ["1802"]
    assert path.read_bytes() == before + (ledger.dumps(e.value.written[0]) + "\n").encode("utf-8")


def test_setup_dates_that_are_not_dates_are_one_problem_and_never_a_traceback(tmp_path):
    for bad in (5, "zzz", [1], {"a": 1}, True, "2026-13-45"):
        payload = {"cash": 1, "holdings": [{"code": "2330", "shares": 1, "cost": 1, "buy_date": bad}]}
        with pytest.raises(desk.Refused) as e:
            desk.setup(tmp_path / "home", payload, NOW, LIST_DAY)
        assert len(e.value.problems) == 1 and e.value.problems[0].startswith("holdings[0].buy_date"), \
            (bad, e.value.problems)
    for payload in ({"cash": 1, "holdings": [None]}, {"cash": [1]}, {"cash": 1, "settings": 3},
                    {"cash": 1, "others": [{"key": 1, "name": [], "shares": {}, "value": "x"}]},
                    {"cash": 1, "holdings": [{"code": {}, "shares": "a", "cost": None, "buy_date": []}]}):
        with pytest.raises(desk.Refused):
            desk.setup(tmp_path / "home", payload, NOW, LIST_DAY)
    assert not (tmp_path / "home").exists()


def test_setup_reports_an_unknown_key_and_still_checks_the_rest(tmp_path):
    payload = {"cash": 1, "settings": {"foo": 1, "stock_share": "x"},
               "holdings": [{"code": "2330", "shares": 1, "cost": -1, "buy_date": None, "lot": "x"}],
               "others": [{"key": "a", "name": "n", "shares": None, "value": "v", "color": 1}]}
    with pytest.raises(desk.Refused) as e:
        desk.setup(tmp_path / "home", payload, NOW, LIST_DAY)
    p = e.value.problems
    for place in ("settings.foo: unknown key", "settings.stock_share", "holdings[0].lot: unknown key",
                  "holdings[0].cost", "others[0].color: unknown key", "others[0].value"):
        assert any(x.startswith(place) for x in p), (place, p)
    assert len(p) == 6


def test_list_day_of_a_file_that_is_not_a_database_is_a_refusal(tmp_path):
    bad = tmp_path / "tw.db"
    bad.write_bytes(b"this is not a database" * 100)
    with pytest.raises(desk.Refused) as e:
        desk.list_day(bad)
    assert e.value.problems == ["the listed price data cannot be read (DatabaseError)"]


def _two_threads(first, second):
    out = {}

    def run(name, fn):
        try:
            out[name] = fn()
        except desk.Refused as e:
            out[name] = e
    ts = [threading.Thread(target=run, args=("a", first)), threading.Thread(target=run, args=("b", second))]
    for t in ts:
        t.start()
    for t in ts:
        t.join(20)
    return out


def _sync_after(monkeypatch, owner, name):
    """`owner.name` waits (up to a second) for the other thread right after it ran: the point between a check and
    the write that follows it."""
    barrier, real = threading.Barrier(2), getattr(owner, name)

    def wrapped(*a, **k):
        r = real(*a, **k)
        try:
            barrier.wait(1.0)
        except threading.BrokenBarrierError:
            pass
        return r
    monkeypatch.setattr(owner, name, wrapped)


def entry_picks(home):
    return [e for e in ledger.read(home / "ledger.jsonl") if e["type"] == "pick"]


def test_two_concurrent_picks_cannot_fill_more_slots_than_there_are(desk_world, monkeypatch):
    desk.add_event(desk_world, PICK_1802, NOW)                               # one of the two entry slots
    _sync_after(monkeypatch, desk.view_mod, "can_pick")
    out = _two_threads(lambda: desk.add_event(desk_world, {**PICK_1802, "code": "1803"}, NOW),
                       lambda: desk.add_event(desk_world, {**PICK_1802, "code": "1804"}, NOW))
    refused = [v for v in out.values() if isinstance(v, desk.Refused)]
    assert len(refused) == 1 and "no slot left for entry" in refused[0].problems[0]
    assert len(entry_picks(desk_world)) == 2


def test_a_draw_and_a_pick_cannot_fill_more_slots_than_there_are(desk_world, monkeypatch):
    _sync_after(monkeypatch, desk.view_mod, "can_pick")
    barrier = threading.Barrier(2)

    def choose(n, k):
        try:
            barrier.wait(1.0)
        except threading.BrokenBarrierError:
            pass
        return list(range(k))
    out = _two_threads(lambda: desk.draw(desk_world, "entry", NOW, choose=choose),
                       lambda: desk.add_event(desk_world, {**PICK_1802, "code": "1803"}, NOW))
    assert all(not isinstance(v, Exception) or isinstance(v, desk.Refused) for v in out.values())
    picks = entry_picks(desk_world)
    assert len(picks) == 2 and len({p["code"] for p in picks}) == 2


def test_two_concurrent_identical_acks_write_one(desk_world, monkeypatch):
    ack = {"type": "ack", "date": "2026-11-28", "what": "action", "code": "2327", "on": "2026-11-26", "kind": "exr"}
    _sync_after(monkeypatch, desk, "pending_actions")
    out = _two_threads(lambda: desk.add_event(desk_world, ack, NOW), lambda: desk.add_event(desk_world, ack, NOW))
    refused = [v for v in out.values() if isinstance(v, desk.Refused)]
    assert len(refused) == 1 and refused[0].problems == ["ack: 2327 has no unconfirmed action exr on 2026-11-26"]
    assert len([e for e in ledger.read(desk_world / "ledger.jsonl") if e["type"] == "ack"]) == 1


def test_the_daily_runs_automatic_picks_are_read_checked_and_written_under_one_lock(tmp_path):
    from types import SimpleNamespace

    from twsig.daily import run
    home = make_home(tmp_path)
    day = LIST_DAY
    plan = json.loads((home / "days" / day / "plan.json").read_text(encoding="utf-8"))
    plan["candidates"][0]["auto"] = True
    (home / "days" / day / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
    seen = []

    def stamp():
        try:                                                 # another writer, while the run holds the ledger
            ledger.append(home / "ledger.jsonl", {**PICK_1802, "code": "1804"}, "2026-11-28T10:00+08:00", wait=0.1)
            seen.append("written")
        except ledger.LedgerError as e:
            seen.append(e.problems[0])
        return "2026-11-28T10:01+08:00"
    r = SimpleNamespace(home=home, ledger_path=home / "ledger.jsonl", problems=[], stamp=stamp)
    assert run._Run.write_picks(r, day, "2026-11-28") is True
    assert len(seen) == 1 and "in use by another writer" in seen[0]
    assert [e["by"] for e in entry_picks(home)] == ["auto"]


# ---- fix round 2: the refusals of `ledger add` that need neither the ledger nor the list come first

def test_add_event_refusals_that_need_no_ledger_come_before_any_folder_or_lock(tmp_path):
    import fcntl
    import os
    import time
    future = {"type": "cash", "date": "2026-11-29", "amount": 1, "note": ""}
    seq = {"type": "cash", "date": "2026-11-28", "amount": 1, "note": "", "seq": 1}
    blocker = tmp_path / "file"
    blocker.write_text("x", encoding="utf-8")
    damaged = tmp_path / "damaged"
    damaged.mkdir()
    (damaged / "ledger.jsonl").write_bytes(b'{"x":1}\n')
    busy = tmp_path / "busy"
    busy.mkdir()
    ledger.append(busy / "ledger.jsonl", {"type": "cash", "date": "2026-11-01", "amount": 5, "note": ""},
                  "2026-11-01T09:00+08:00")
    fd = os.open(busy / "ledger.jsonl", os.O_RDWR)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        for home in (blocker, damaged, busy, tmp_path / "new" / "home"):
            for event, line in ((future, "date: 2026-11-29 is after today (2026-11-28, Taipei time)"),
                                (seq, "seq: is written by the ledger, not given")):
                t = time.monotonic()
                with pytest.raises(desk.Refused) as e:
                    desk.add_event(home, event, NOW)
                assert e.value.problems == [line], (home.name, e.value.problems)
                assert time.monotonic() - t < 1.0
    finally:
        os.close(fd)
    assert not (tmp_path / "new").exists() and blocker.read_text(encoding="utf-8") == "x"
    assert (damaged / "ledger.jsonl").read_bytes() == b'{"x":1}\n'


def test_a_pick_into_a_home_that_does_not_exist_is_refused_for_want_of_a_plan(tmp_path):
    blocker = tmp_path / "file"
    blocker.write_text("x", encoding="utf-8")
    for home in (blocker, tmp_path / "new" / "home"):
        for ev in (PICK_1802, {"type": "skip", "date": "2026-11-28", "code": "2327", "plan_date": LIST_DAY},
                   {"type": "unpick", "date": "2026-11-28", "code": "1802", "plan_date": LIST_DAY}):
            with pytest.raises(desk.Refused):
                desk.add_event(home, ev, NOW)
    assert not (tmp_path / "new").exists()
