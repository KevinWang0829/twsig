"""The desk commands: daily, view, ledger add|book|draw, anchor check; and the documents that describe them."""
import copy
import datetime
import io
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest
from desk_helpers import PYTHONPATH_SRC, ev, events_for, make_desk_world
from test_daily_run import World

from twsig import __main__ as cli
from twsig import anchor, calendar, config, ledger, notifylog
from twsig.daily import plan as plan_mod
from twsig.daily import run, view

D = "2026-11-27"
S = ledger.DEFAULT_SETTINGS
AT_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}\+08:00$")

PLAN = {
    "format": 1, "date": D, "final": False, "provisional": True, "rules_version": "r1",
    "data_through": {"twse": D, "tpex": D}, "settings": dict(S),
    "totals": {"cash": 74325.0, "core": 0.0, "stocks": 79025.0, "other": 0.0, "total": 153350.0},
    "core": {"code": "0050", "name": "元大台灣50", "close": 92.4, "shares": 0,
             "out_same_month": False, "out_next_month": True, "level": "參考"},
    "sells": [{"code": "2327", "name": "國巨", "market": "twse", "lots": ["L1"], "shares": 160, "close": 344.0,
               "amount": 55040.0, "signal_date": D, "breached_at_entry": False, "tested": True,
               "basis": "rules.exit", "level": "通過"}],
    "held": ["2313", "2327"], "pending": [],
    "slots": {"max": 5, "held": 2, "pending": 0, "free": 3, "cap_reached": False, "amount": 6134.0,
              "rebuy_slots": 0, "entry_slots": 2},
    "candidates": [{"code": c, "name": n, "market": "twse", "kind": "entry", "close": 30.0, "rank_pct": 90.0,
                    "basis": plan_mod.ENTRY_BASIS, "level": plan_mod.SUBSTITUTE, "tested": True, "auto": False}
                   for c, n in (("1804", "丙"), ("1802", "甲"), ("1803", "乙"))],
    "actions": [], "issues": [], "closes": {"2313": 184.5, "2327": 344.0}, "others": [],
    "shaken_out_share": [0.5, 0.55],
}
BASE = [ev("cash", "2026-10-01", amount=74325.0, note="start"),
        ev("open", "2026-10-01", lot="L1", code="2327", shares=160, cost=330.0, buy_date="2026-09-01"),
        ev("open", "2026-10-01", lot="L2", code="2313", shares=130, cost=180.0, buy_date="2026-09-02")]


@pytest.fixture(scope="module")
def desk(tmp_path_factory):
    return make_desk_world(tmp_path_factory.mktemp("desk"))


@pytest.fixture(autouse=True)
def quiet(monkeypatch, tmp_path):
    monkeypatch.setattr(cli.logging, "basicConfig", lambda **kw: None)
    monkeypatch.setattr(config, "TWSE_DB", tmp_path / "no-such.db")     # no holiday table: next weekday


def make_home(root, plan=PLAN, events=BASE):
    """A home folder with the ledger `events` and `plan` stored (not logged, so provisional) for its date."""
    home = Path(root) / "home"
    (home / "days" / plan["date"]).mkdir(parents=True)
    (home / "days" / plan["date"] / "plan.json").write_text(plan_mod.dumps(plan), encoding="utf-8")
    if events:
        events_for(*events, path=home / "ledger.jsonl")
    return home


def main(argv, capsys):
    code = cli.main([str(a) for a in argv])
    c = capsys.readouterr()
    return code, c.out, c.err


def lines_of(path):
    return Path(path).read_text(encoding="utf-8").splitlines() if Path(path).exists() else []


def taipei_today():
    return datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).date().isoformat()


# ---- daily

def test_daily_command_prints_the_status_and_exit_code(desk, tmp_path, monkeypatch, capsys):
    w = World(desk, tmp_path, monkeypatch, px=desk["D"][230])
    code, out, err = main(["daily", "--home", w.home, "--anchor", w.anc, "--no-update"], capsys)
    st = json.loads(out)
    assert code == 0 and st["ok"] and st["update"] is None
    assert st["final"]["dates"] == [w.d] and st["current"] == {"date": w.d, "kind": "final"}
    assert out == (w.home / "status.json").read_text(encoding="utf-8")
    assert AT_RE.match(st["ran_at"])
    code, out, _ = main(["view", "--home", w.home], capsys)
    assert code == 0 and json.loads(out)["kind"] == "final" and json.loads(out)["plan_date"] == w.d
    w.ledger.write_text("not json\n", encoding="utf-8")         # a damaged ledger: ok false, exit 1
    code, out, err = main(["daily", "--home", w.home, "--anchor", w.anc, "--no-update"], capsys)
    st = json.loads(out)
    assert code == 1 and not st["ok"] and st["ledger"] == "damaged" and st["problems"]


def test_daily_command_passes_home_anchor_update_and_a_taipei_now(tmp_path, monkeypatch, capsys):
    seen = []

    def fake(home, anchor_path, now, do_update=True, updater=None, clock=None):
        seen.append((home, anchor_path, now, do_update, clock))
        return {"ok": do_update, "problems": []}
    monkeypatch.setattr(run, "run", fake)
    code, out, _ = main(["daily", "--home", tmp_path / "h", "--anchor", tmp_path / "a.jsonl"], capsys)
    assert code == 0 and json.loads(out) == {"ok": True, "problems": []}
    code, out, _ = main(["daily", "--home", tmp_path / "h", "--anchor", tmp_path / "a.jsonl", "--no-update"], capsys)
    assert code == 1
    (h, a, now, up1, clock), (_, _, _, up2, _) = seen
    assert (h, a, up1, up2) == (tmp_path / "h", tmp_path / "a.jsonl", True, False)
    assert now.utcoffset() == datetime.timedelta(hours=8)
    assert clock is not None and clock().utcoffset() is not None          # each write is stamped when it happens


def test_daily_command_refuses_without_a_traceback_when_the_home_cannot_be_made(tmp_path, capsys):
    blocker = tmp_path / "file"
    blocker.write_text("x", encoding="utf-8")
    code, out, err = main(["daily", "--home", blocker, "--anchor", tmp_path / "a.jsonl", "--no-update"], capsys)
    assert code == 1 and out == "" and len(err.strip().splitlines()) == 1 and "FileExistsError" in err
    assert "Traceback" not in err


# ---- view

def test_view_command_prints_the_current_view(tmp_path, monkeypatch, capsys):
    from twsig import taipei
    monkeypatch.setattr(taipei, "taipei_today", lambda now=None: "2026-11-28")   # the morning after the plan day
    home = make_home(tmp_path)
    code, out, err = main(["view", "--home", home], capsys)
    assert code == 0 and err == ""
    nxt = calendar.next_session(D, set())
    want = view.build(json.loads(plan_mod.dumps(PLAN)), ledger.book(ledger.read(home / "ledger.jsonl")), nxt)
    v = json.loads(out)
    assert v.pop("kind") == "provisional"                   # added by the command: the list is not logged
    assert v == json.loads(json.dumps(want))
    assert v["plan_date"] == D and v["for_open"] == "2026-11-30" and v["slots"]["entry_left"] == 2
    assert [i["id"] for i in v["items"]] == ["sell:2327", "core"]


def test_view_uses_the_holiday_table_for_the_next_session(tmp_path, monkeypatch, capsys):
    from twsig import taipei
    monkeypatch.setattr(taipei, "taipei_today", lambda now=None: "2026-11-28")   # the morning after the plan day
    home = make_home(tmp_path)
    monkeypatch.setattr(calendar, "closed_days", lambda p: {"2026-11-30"})
    code, out, _ = main(["view", "--home", home], capsys)
    assert code == 0 and json.loads(out)["for_open"] == "2026-12-01"


def test_for_open_is_never_a_past_session(tmp_path, monkeypatch, capsys):
    from twsig import taipei
    home = make_home(tmp_path)                                      # a plan of Friday 2026-11-27
    for today, want, out in (("2026-11-28", "2026-11-30", False),    # the weekend: Monday
                             ("2026-11-27", "2026-11-30", False),    # the plan day itself: the next session
                             ("2026-12-02", "2026-12-02", True)):    # a plan three days old: today, a new month
        monkeypatch.setattr(taipei, "taipei_today", lambda now=None, t=today: t)
        code, o, _ = main(["view", "--home", home], capsys)
        v = json.loads(o)
        assert code == 0 and v["for_open"] == want and v["core_out"] is out, today


def test_view_without_any_plan_prints_null_and_fails(tmp_path, capsys):
    code, out, err = main(["view", "--home", tmp_path / "empty"], capsys)
    assert code == 1 and out.strip() == "null"


def test_view_with_a_damaged_ledger_prints_each_problem(tmp_path, capsys):
    home = make_home(tmp_path)
    (home / "ledger.jsonl").write_bytes(b'{"x":1}\n')
    code, out, err = main(["view", "--home", home], capsys)
    assert code == 1 and out == "" and err.strip().splitlines() and all(l.startswith("line 1:")
                                                                      for l in err.strip().splitlines())


# ---- ledger

def test_ledger_add_and_book_roundtrip(tmp_path, capsys):
    home = tmp_path / "home"
    for e in (ev("cash", "2026-11-20", amount=50000.0, note="start"),
              ev("open", "2026-11-20", lot="L1", code="2330", shares=10, cost=1000.0, buy_date=None)):
        code, out, err = main(["ledger", "add", "--home", home, "--event", json.dumps(e, ensure_ascii=False)], capsys)
        assert code == 0 and err == ""
        line = json.loads(out)
        assert out.rstrip("\n") == lines_of(home / "ledger.jsonl")[-1]
        assert AT_RE.match(line["at"]) and line["at"][:10] == taipei_today()
    assert [x["seq"] for x in ledger.read(home / "ledger.jsonl")] == [1, 2]
    code, out, _ = main(["ledger", "book", "--home", home], capsys)
    bk = json.loads(out)
    assert code == 0 and bk["cash"] == 50000.0 and [(l["lot"], l["shares"]) for l in bk["lots"]] == [("L1", 10)]
    code, out, _ = main(["ledger", "book", "--home", home, "--asof", "2026-11-19"], capsys)
    assert code == 0 and json.loads(out)["cash"] == 0.0 and json.loads(out)["asof"] == "2026-11-19"


def test_ledger_book_of_a_damaged_ledger_fails(tmp_path, capsys):
    home = tmp_path / "home"
    home.mkdir()
    (home / "ledger.jsonl").write_bytes(b"x\n")
    code, out, err = main(["ledger", "book", "--home", home], capsys)
    assert code == 1 and out == "" and "line 1: not valid JSON" in err


def test_ledger_add_refuses_a_bad_event_and_prints_each_problem(tmp_path, capsys):
    home = tmp_path / "home"
    home.mkdir()
    events_for(*BASE, path=home / "ledger.jsonl")
    before = (home / "ledger.jsonl").read_bytes()
    bad = {"type": "sell", "date": "2026-13-01", "code": "2330", "shares": -1, "colour": "red"}
    code, out, err = main(["ledger", "add", "--home", home, "--event", json.dumps(bad)], capsys)
    msgs = err.strip().splitlines()
    assert code == 1 and out == ""
    assert {"date: must be a date YYYY-MM-DD", "shares: must be a number > 0", "price: missing",
            "colour: unknown key"} <= set(msgs)
    code, out, err = main(["ledger", "add", "--home", home, "--event", "{not json"], capsys)
    assert code == 1 and len(err.strip().splitlines()) == 1 and "not valid JSON" in err
    oversell = ev("sell", "2026-11-02", code="2327", shares=161, price=300.0, fee=20, tax=0, plan_date=None)
    code, out, err = main(["ledger", "add", "--home", home, "--event", json.dumps(oversell)], capsys)
    assert code == 1 and "2327" in err and "160" in err
    code, out, err = main(["ledger", "add", "--home", home, "--event", json.dumps({**BASE[0], "seq": 9})], capsys)
    assert code == 1 and "seq: is written by the ledger, not given" in err
    assert (home / "ledger.jsonl").read_bytes() == before


def test_pick_is_checked_against_the_current_plan(tmp_path, capsys):
    home = make_home(tmp_path)
    path = home / "ledger.jsonl"
    before = path.read_bytes()

    def add(**kw):
        e = ev("pick", "2026-11-28", **{"code": "1802", "plan_date": D, "kind": "entry", "amount": 6134.0,
                                        "by": "user", "idea": None, **kw})
        return main(["ledger", "add", "--home", home, "--event", json.dumps(e)], capsys)

    code, _, err = add(code="9999")
    assert code == 1 and "9999 is not a candidate of the plan" in err
    code, _, err = add(amount=6000.0)
    assert code == 1 and "6134" in err and "amount" in err
    code, _, err = add(kind="rebuy")
    assert code == 1 and "kind mismatch" in err
    code, _, err = add(plan_date="2026-11-26")
    assert code == 1 and "plan_date" in err and D in err
    assert path.read_bytes() == before
    code, out, err = add()
    assert code == 0 and json.loads(out)["code"] == "1802" and len(lines_of(path)) == len(BASE) + 1
    code, _, err = add()
    assert code == 1 and "already picked" in err and len(lines_of(path)) == len(BASE) + 1


def test_idea_pick_must_name_an_open_idea_of_the_same_code(tmp_path, capsys):
    idea = ev("idea", "2026-11-20", id="I1", code="2002", source="朋友", reason="r", wrong_if="w")
    other = ev("idea", "2026-11-20", id="I2", code="2003", source="自己", reason="r", wrong_if="w")
    plan = {**PLAN, "closes": {**PLAN["closes"], "2002": 25.0, "2003": 40.0}}       # the plan prices open ideas
    home = make_home(tmp_path, plan=plan, events=BASE + [idea, other])
    path = home / "ledger.jsonl"
    before = path.read_bytes()

    def add(idea_id):
        e = ev("pick", "2026-11-28", code="2002", plan_date=D, kind="idea", amount=6134.0, by="user", idea=idea_id)
        return main(["ledger", "add", "--home", home, "--event", json.dumps(e)], capsys)

    for bad in (None, "I2", "I9"):
        code, out, err = add(bad)
        assert code == 1 and out == "" and "is not the id of an open idea of 2002" in err
    assert path.read_bytes() == before
    code, out, _ = add("I1")
    assert code == 0 and json.loads(out)["idea"] == "I1"
    v = json.loads(main(["view", "--home", home], capsys)[1])
    b = next(i for i in v["items"] if i["id"] == "buy:2002")
    assert (b["basis"], b["level"], b["source"]) == ("idea", "點子", "朋友")


def test_ledger_add_refuses_an_event_dated_after_today(tmp_path, monkeypatch, capsys):
    from twsig import taipei
    home = tmp_path / "home"
    monkeypatch.setattr(taipei, "taipei_today", lambda now=None: "2026-11-27")
    code, out, err = main(["ledger", "add", "--home", home, "--event",
                           json.dumps(ev("cash", "2026-11-28", amount=1.0, note="x"))], capsys)
    assert code == 1 and out == "" and err.strip() == "date: 2026-11-28 is after today (2026-11-27, Taipei time)"
    assert not home.exists()
    code, out, err = main(["ledger", "add", "--home", home, "--event",
                           json.dumps(ev("cash", "2026-11-27", amount=1.0, note="x"))], capsys)
    assert code == 0 and err == ""


def test_skip_unpick_and_pick_idea_are_checked_against_the_current_plan(tmp_path, capsys):
    p = copy.deepcopy(PLAN)
    p["candidates"][1]["auto"] = True
    home = make_home(tmp_path, plan=p, events=BASE + [ev("pick", "2026-11-26", code="2330", plan_date="2026-11-26",
                                                         kind="entry", amount=6000.0, by="user", idea=None)])
    path = home / "ledger.jsonl"
    before = path.read_bytes()

    def add(e):
        return main(["ledger", "add", "--home", home, "--event", json.dumps(e)], capsys)

    for bad, msg in ((ev("skip", D, code="2313", plan_date=D), f"skip: 2313 is not a sale of the plan of {D}"),
                     (ev("skip", D, code="2327", plan_date="2026-11-26"),
                      f"skip: 2327 is not a sale of the plan of 2026-11-26"),
                     (ev("unpick", D, code="1101", plan_date=D),
                      f"unpick: 1101 is neither a candidate of the plan of {D} nor an open pick"),
                     (ev("unpick", D, code="2330", plan_date=D),
                      f"unpick: 2330 is neither a candidate of the plan of {D} nor an open pick"),
                     (ev("pick", D, code="1803", plan_date=D, kind="entry", amount=6134.0, by="user", idea="I1"),
                      "idea: must be null for a pick of kind entry")):
        code, out, err = add(bad)
        assert code == 1 and out == "" and msg in err.strip().splitlines(), (bad, err)
    assert path.read_bytes() == before
    for good in (ev("skip", D, code="2327", plan_date=D), ev("unpick", D, code="1802", plan_date=D),
                 ev("unpick", D, code="2330", plan_date="2026-11-26")):
        code, out, err = add(good)
        assert code == 0 and err == "", (good, err)
    assert len(lines_of(path)) == len(BASE) + 4


def test_refused_add_does_not_create_the_home_folder(tmp_path, capsys):
    home = tmp_path / "a" / "b"
    oversell = ev("sell", "2026-11-02", code="2327", shares=1, price=300.0, fee=20, tax=0, plan_date=None)
    for e in (oversell, {"type": "cash", "date": "x"}):
        code, out, err = main(["ledger", "add", "--home", home, "--event", json.dumps(e)], capsys)
        assert code == 1 and out == "" and err
        assert not (tmp_path / "a").exists()


def test_pick_without_any_plan_is_refused(tmp_path, capsys):
    home = tmp_path / "home"
    e = ev("pick", "2026-11-28", code="1802", plan_date=D, kind="entry", amount=6134.0, by="user", idea=None)
    code, out, err = main(["ledger", "add", "--home", home, "--event", json.dumps(e)], capsys)
    assert code == 1 and out == "" and "no current plan" in err and not (home / "ledger.jsonl").exists()


def test_draw_picks_exactly_the_remaining_slots(tmp_path, capsys):
    home = make_home(tmp_path)
    path = home / "ledger.jsonl"
    code, out, err = main(["ledger", "draw", "--home", home, "--kind", "entry"], capsys)
    assert code == 0 and err == ""
    rows = [json.loads(x) for x in out.strip().splitlines()]
    assert len(rows) == 2 and len({r["code"] for r in rows}) == 2 and {r["code"] for r in rows} <= {"1802", "1803",
                                                                                                    "1804"}
    for r in rows:
        assert (r["type"], r["plan_date"], r["kind"], r["amount"], r["by"], r["idea"]) == \
            ("pick", D, "entry", 6134.0, "draw", None)
        assert r["date"] == taipei_today()
    assert [json.loads(x) for x in lines_of(path)[-2:]] == rows
    before = path.read_bytes()
    code, out, err = main(["ledger", "draw", "--home", home, "--kind", "entry"], capsys)
    assert code == 1 and out == "" and "no entry slot left" in err and path.read_bytes() == before
    code, out, err = main(["ledger", "draw", "--home", home, "--kind", "rebuy"], capsys)
    assert code == 1 and out == "" and path.read_bytes() == before


def test_draw_takes_only_the_unticked_candidates(tmp_path, capsys):
    p = copy.deepcopy(PLAN)
    p["candidates"][1]["auto"] = True                       # 1802 is ticked automatically: one slot left
    home = make_home(tmp_path, plan=p)
    for _ in range(20):
        events_for(*BASE, path=home / "ledger.jsonl")
        code, out, _ = main(["ledger", "draw", "--home", home, "--kind", "entry"], capsys)
        rows = [json.loads(x) for x in out.strip().splitlines()]
        assert code == 0 and len(rows) == 1 and rows[0]["code"] in ("1803", "1804")


def test_draw_without_candidates_is_refused(tmp_path, capsys):
    p = copy.deepcopy(PLAN)
    p["candidates"] = []
    home = make_home(tmp_path, plan=p)
    before = (home / "ledger.jsonl").read_bytes()
    code, out, err = main(["ledger", "draw", "--home", home, "--kind", "entry"], capsys)
    assert code == 1 and out == "" and "no entry candidate" in err
    assert (home / "ledger.jsonl").read_bytes() == before


# ---- anchor

def _log_with_one_line(home):
    log = home / "log" / "notify.jsonl"
    log.parent.mkdir(parents=True)
    notifylog.append(log, [{"id": "a" * 40, "date": "2026-12-01", "kind": "shock", "code": None, "name": None,
                            "market": None, "tested": None, "level": "參考", "price": 1.0, "detail": {},
                            "rules_version": "r1"}], written_on="2026-12-02")
    return log


def test_anchor_check_command_with_expected_values(tmp_path, capsys):
    home, anc = tmp_path / "home", tmp_path / "keep" / "anchor.jsonl"
    log = _log_with_one_line(home)
    anchor.record(log, anc, "2026-12-02T07:00+08:00")
    h = notifylog.tail(log)["last_hash"]
    code, out, err = main(["anchor", "check", "--home", home, "--anchor", anc], capsys)
    assert code == 0 and json.loads(out) == {"problems": [], "last": anchor.last(anc)}
    code, out, _ = main(["anchor", "check", "--home", home, "--anchor", anc, "--count", 1, "--hash", h], capsys)
    assert code == 0 and json.loads(out)["problems"] == []
    code, out, _ = main(["anchor", "check", "--home", home, "--anchor", anc, "--count", 1, "--hash", "0" * 64],
                        capsys)
    assert code == 1 and json.loads(out)["problems"] == ["expected: line 1 of the log no longer has the recorded hash"]
    code, out, _ = main(["anchor", "check", "--home", home, "--anchor", anc, "--count", 5, "--hash", h], capsys)
    assert code == 1 and json.loads(out)["problems"] == ["expected: the log has 1 lines, fewer than the 5 recorded"]
    with pytest.raises(SystemExit) as e:
        cli.main(["anchor", "check", "--home", str(home), "--anchor", str(anc), "--count", "1"])
    assert e.value.code == 2
    log.write_bytes(b"")                                 # the log cut to nothing: the anchor sees it
    code, out, _ = main(["anchor", "check", "--home", home, "--anchor", anc], capsys)
    assert code == 1 and json.loads(out)["problems"] and json.loads(out)["last"]["count"] == 1


def test_anchor_check_with_a_damaged_anchor_file(tmp_path, capsys):
    home, anc = tmp_path / "home", tmp_path / "anchor.jsonl"
    _log_with_one_line(home)
    anc.write_text("garbage\n", encoding="utf-8")
    code, out, _ = main(["anchor", "check", "--home", home, "--anchor", anc], capsys)
    assert code == 1 and json.loads(out) == {"problems": ["anchor line 1: not valid JSON"], "last": None}


# ---- setup

SETUP = {"cash": 20000, "holdings": [{"code": "2327", "shares": 160, "cost": 344.0, "buy_date": None}],
         "others": [{"key": "00646", "name": "元大S&P500", "shares": 100, "value": 10000}]}


def listed_db(tmp_path, monkeypatch, day="2026-11-27"):
    from helpers import make_db
    monkeypatch.setattr(config, "TWSE_DB",
                        make_db(tmp_path, px=[(day, "0050", 1.0, 1.0, 1.0, 1.0, 1, 1, "", 0.0)]))


def test_setup_command_reads_stdin_and_prints_the_list_day(tmp_path, monkeypatch, capsys):
    listed_db(tmp_path, monkeypatch)
    home = tmp_path / "home"
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(SETUP)))
    code, out, err = main(["setup", "--home", home, "--json", "-"], capsys)
    assert code == 0 and err == "" and json.loads(out) == {"list_day": "2026-11-27", "events": 3}
    assert [e["date"] for e in ledger.read(home / "ledger.jsonl")] == ["2026-11-27"] * 3


def test_setup_command_reads_a_file_and_refuses_a_second_time(tmp_path, monkeypatch, capsys):
    listed_db(tmp_path, monkeypatch)
    f = tmp_path / "setup.json"
    f.write_text(json.dumps(SETUP), encoding="utf-8")
    home = tmp_path / "home"
    assert main(["setup", "--home", home, "--json", f], capsys)[0] == 0
    code, out, err = main(["setup", "--home", home, "--json", f], capsys)
    assert code == 1 and out == "" and err.strip() == \
        "the ledger already has events; setup is only for an empty ledger"


def test_setup_command_refusals(tmp_path, monkeypatch, capsys):
    home = tmp_path / "home"
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(SETUP)))
    code, out, err = main(["setup", "--home", home, "--json", "-"], capsys)          # no listed database
    assert code == 1 and out == "" and err.strip() == "no listed price data; run the update first"
    listed_db(tmp_path, monkeypatch)
    monkeypatch.setattr(sys, "stdin", io.StringIO("{nope"))
    code, out, err = main(["setup", "--home", home, "--json", "-"], capsys)
    assert code == 1 and out == "" and len(err.strip().splitlines()) == 1 and "not valid JSON" in err
    code, out, err = main(["setup", "--home", home, "--json", tmp_path / "missing.json"], capsys)
    assert code == 1 and out == "" and "FileNotFoundError" in err and "Traceback" not in err
    assert not home.exists()


def test_setup_imports_no_pandas(tmp_path):
    f = tmp_path / "s.json"
    f.write_text(json.dumps(SETUP), encoding="utf-8")
    out = subprocess.run([sys.executable, "-c",
                          "import sys; from twsig.__main__ import main; "
                          f"main(['setup', '--home', {str(tmp_path / 'h')!r}, '--json', {str(f)!r}]); "
                          "print('pandas' in sys.modules, 'numpy' in sys.modules)"],
                         capture_output=True, text=True, env=PYTHONPATH_SRC)
    assert out.stdout.split()[-2:] == ["False", "False"], out.stderr


def test_anchor_check_command_reports_through_record_problems(tmp_path, monkeypatch, capsys):
    from twsig.daily import home as home_mod
    monkeypatch.setattr(home_mod, "record_problems", lambda h, a: ["restart me"])
    code, out, _ = main(["anchor", "check", "--home", tmp_path / "h", "--anchor", tmp_path / "a.jsonl"], capsys)
    assert code == 1 and json.loads(out) == {"problems": ["restart me"], "last": None}


def test_a_partly_failed_draw_prints_the_lines_it_wrote_then_the_oserror(tmp_path, monkeypatch, capsys):
    from twsig import fsutil
    home = make_home(tmp_path)
    real, calls = fsutil.append_fd, []

    def flaky(fd, text):
        calls.append(text)
        if len(calls) == 2:
            raise OSError(28, "No space left on device")
        real(fd, text)
    monkeypatch.setattr(fsutil, "append_fd", flaky)
    code, out, err = main(["ledger", "draw", "--home", home, "--kind", "entry"], capsys)
    assert code == 1 and len(out.splitlines()) == 1 and json.loads(out)["by"] == "draw"
    assert err.strip() == "OSError: ENOSPC No space left on device"
    assert len(lines_of(home / "ledger.jsonl")) == len(BASE) + 1 and out.strip() == lines_of(home / "ledger.jsonl")[-1]


def test_setup_command_never_prints_a_traceback(tmp_path, monkeypatch, capsys):
    listed_db(tmp_path, monkeypatch)
    for text in ('{"cash":1,"holdings":[{"code":"2330","shares":1,"cost":1,"buy_date":5}]}', "[1]", "3", "null",
                 '{"cash":1,"holdings":[null]}'):
        monkeypatch.setattr(sys, "stdin", io.StringIO(text))
        code, out, err = main(["setup", "--home", tmp_path / "h", "--json", "-"], capsys)
        assert code == 1 and out == "" and err.strip() and "Traceback" not in err, text
    bad = tmp_path / "bad.db"
    bad.write_bytes(b"not a database" * 50)
    monkeypatch.setattr(config, "TWSE_DB", bad)
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(SETUP)))
    code, out, err = main(["setup", "--home", tmp_path / "h", "--json", "-"], capsys)
    assert code == 1 and err.strip() == "the listed price data cannot be read (DatabaseError)"


# ---- imports

def test_fast_commands_do_not_import_pandas(tmp_path):
    home = make_home(tmp_path)
    anc = tmp_path / "anchor.jsonl"
    H, A = str(home), str(anc)
    cash = json.dumps(ev("cash", "2026-11-28", amount=1.0, note="x"))
    for argv in (["view", "--home", H], ["ledger", "book", "--home", H], ["anchor", "check", "--home", H, "--anchor", A],
                 ["ledger", "add", "--home", H, "--event", cash]):
        code = ("import sys; from twsig import config; config.TWSE_DB = config.ROOT / 'no-such.db'; "
                "from twsig.__main__ import main; rc = main(%r); "
                "print('PANDAS' if 'pandas' in sys.modules or 'numpy' in sys.modules else 'CLEAN', rc, file=sys.stderr)"
                % argv)
        r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=PYTHONPATH_SRC)
        assert "CLEAN 0" in r.stderr, (argv, r.stderr)


def test_existing_commands_still_work_after_the_lazy_imports(monkeypatch, tmp_path, capsys):
    from twsig import update
    assert "update" not in vars(cli) and "db" not in vars(cli)
    monkeypatch.setattr(cli, "_db_path", lambda m: tmp_path / f"{m}.db")
    ran = []
    monkeypatch.setattr(update, "run", lambda path, end=None: ran.append(path) or {"px": 0})
    assert cli.main(["update", "--market", "twse"]) == 0
    assert ran == [tmp_path / "twse.db"] and "update: twse: ok; complete_through None" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        cli.main(["update", "--market", "nasdaq"])


# ---- documents

def test_docs_mention_every_new_command_and_field():
    root = config.ROOT
    text = (root / "docs/指令說明.md").read_text(encoding="utf-8")
    assert all(w in text for w in ("twsig daily", "twsig view", "twsig ledger", "twsig anchor"))
    fmt = (root / "docs/操作清單格式.md").read_text(encoding="utf-8")
    assert all(w in fmt for w in ("ledger.jsonl", "plan.json", "status.json", "回測替代品", "out_next_month",
                                  "provisional"))
    st = (root / "docs/每日狀態格式.md").read_text(encoding="utf-8")
    assert "joined_from" in st and "written_at" in st


def test_format_document_lists_every_key_the_code_writes():
    fmt = (config.ROOT / "docs/操作清單格式.md").read_text(encoding="utf-8")
    keys = set(ledger.FIELDS) | {k for f in ledger.FIELDS.values() for k in f}
    keys |= set(PLAN) | set(PLAN["core"]) | set(PLAN["slots"]) | set(PLAN["candidates"][0]) | set(PLAN["sells"][0])
    keys |= {"sessions_left", "idea", "signal_date"}                                      # pending
    v = view.build(PLAN, ledger.book(events_for(*BASE)), "2026-11-30")
    keys |= set(v) | set(v["items"][0]) | set(v["slots"]) | set(v["allocation"]) | {"picked", "can_pick"}
    keys |= set(run._status("x", []))
    missing = sorted(k for k in keys if f"`{k}`" not in fmt)
    assert missing == []
