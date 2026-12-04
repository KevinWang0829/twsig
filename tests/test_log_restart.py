"""Resuming after the notification log or its anchor was found damaged: `restart.restart` and `log restart`.

A module fixture runs the desk world once so that three days are final; each test works on its own copy of that
home folder and anchor file."""
import fcntl
import hashlib
import json
import os
import shutil
import subprocess
import sys

import pytest
from desk_helpers import PYTHONPATH_SRC, cut_world, ev, make_desk_world
from test_daily_run import World, at, next_day, ok, tree_bytes

from twsig import anchor as anchor_mod
from twsig import config, ledger, notifylog, rules
from twsig.daily import home as home_mod
from twsig.daily import restart, run


@pytest.fixture(scope="module")
def desk(tmp_path_factory):
    return make_desk_world(tmp_path_factory.mktemp("desk"))


@pytest.fixture(scope="module")
def three(desk, tmp_path_factory):
    """A home folder whose log holds three final days D1, D2, D3 (and their anchor)."""
    root = tmp_path_factory.mktemp("three")
    D = desk["D"]
    with pytest.MonkeyPatch.context() as mp:
        w = World(desk, root, mp, px=D[232], decided=D[230])
        st = w.run(at(next_day(D[232]), "08:30"))
    assert st["ok"], st["problems"]
    assert st["final"]["dates"] == D[230:233]
    return {"root": root, "D": D, "D1": D[230], "D2": D[231], "D3": D[232], "D4": D[233],
            "version": rules.load(root / "rules" / "rules.json")["version"], "decided": D[230]}


class Home:
    def __init__(self, three, desk, tmp_path, monkeypatch):
        src = three["root"]
        self.home, self.anc = tmp_path / "home", tmp_path / "keep" / "anchor.jsonl"
        shutil.copytree(src / "home", self.home)
        shutil.copytree(src / "keep", self.anc.parent)
        for k, v in {"TWSE_DB": src / "data" / "tw.db", "TPEX_DB": src / "data" / "tpex.db",
                     "OTC_REGISTRATION": desk["reg"]}.items():
            monkeypatch.setattr(config, k, v)
        monkeypatch.setattr(config, "RULES_DIR", src / "rules")
        self.rules_dir = src / "rules"
        self.log = self.home / "log" / "notify.jsonl"
        self.ledger = self.home / "ledger.jsonl"
        self.version, self.decided = three["version"], three["decided"]
        self.D = three["D"]
        self.D1, self.D2, self.D3, self.D4 = three["D1"], three["D2"], three["D3"], three["D4"]
        self.AT = f"{next_day(self.D3)}T09:15+08:00"

    def restart(self, at=None):
        return restart.restart(self.home, self.anc, at or self.AT, self.version, self.decided)

    def day_dir(self, day):
        return self.home / "days" / day


@pytest.fixture
def h(three, desk, tmp_path, monkeypatch):
    return Home(three, desk, tmp_path, monkeypatch)


def snapshot(h):
    """Every file's name and bytes in the home folder and beside the anchor file."""
    return tree_bytes(h.home), tree_bytes(h.anc.parent)


def cut_last_lines(path, n):
    rows = path.read_bytes().splitlines(keepends=True)
    path.write_bytes(b"".join(rows[:-n]))
    return path.read_bytes()


def sha256(b):
    return hashlib.sha256(b).hexdigest()


def first_line(path):
    return json.loads(path.read_text(encoding="utf-8").splitlines()[0])


# Review Focus 5
def test_restart_is_refused_when_nothing_is_wrong(h):
    assert anchor_mod.check(h.log, h.anc) == []
    before = snapshot(h)
    with pytest.raises(restart.Refused) as e:
        h.restart()
    assert e.value.problems == ["the log and the anchor agree; there is nothing to restart"]
    assert snapshot(h) == before


def test_restart_after_trailing_lines_were_removed(h):
    n_before = len(h.log.read_bytes().splitlines())
    anchor_before = h.anc.read_bytes()
    cut = cut_last_lines(h.log, 2)
    problems = anchor_mod.check(h.log, h.anc)
    assert problems and "fewer than" in problems[0]
    days_before = tree_bytes(h.home / "days")
    r = h.restart()
    stamp = h.AT.replace(":", "").replace("+", "")
    assert set(r) == {"old_log", "old_anchor", "resume_after", "problems_before"}
    assert r["old_log"] == f"notify.{stamp}.old.jsonl" and r["old_anchor"] == f"anchor.jsonl.{stamp}.old"
    assert r["problems_before"] == problems
    old = h.home / "log" / r["old_log"]
    assert old.read_bytes() == cut and r["resume_after"] == h.D3
    assert (h.anc.parent / r["old_anchor"]).read_bytes() == anchor_before
    first = first_line(h.log)
    assert first["kind"] == "restart" and first["date"] == h.D3 and first["seq"] == 1
    assert first["written_on"] == h.AT[:10] and first["rules_version"] == h.version
    assert first["detail"] == {"old_log": r["old_log"], "old_lines": n_before - 2,
                               "old_last_hash": json.loads(cut.splitlines()[-1])["hash"],
                               "old_sha256": sha256(cut), "resume_after": h.D3, "problems": problems,
                               "old_anchor": {"count": n_before,
                                              "last_hash": json.loads(anchor_before.splitlines()[-1])["last_hash"]}}
    assert len(h.log.read_bytes().splitlines()) == 1 and notifylog.verify(h.log) == []
    assert anchor_mod.check(h.log, h.anc) == []
    assert anchor_mod.last(h.anc)["count"] == 1 and len(h.anc.read_bytes().splitlines()) == 1
    assert tree_bytes(h.home / "days") == days_before


def test_restart_after_a_rewritten_log(h):
    rows = h.log.read_bytes().splitlines(keepends=True)
    rows[0] = rows[0][:-1] + b" \n"                                # one byte added: no longer canonical
    h.log.write_bytes(b"".join(rows))
    damaged = h.log.read_bytes()
    assert notifylog.verify(h.log)
    r = h.restart()
    assert (h.home / "log" / r["old_log"]).read_bytes() == damaged
    assert r["problems_before"] == notifylog.verify(h.home / "log" / r["old_log"])
    assert first_line(h.log)["detail"]["old_lines"] == len(rows)
    assert anchor_mod.check(h.log, h.anc) == []


def test_run_after_restart_continues_from_the_next_day_without_touching_stored_days(h, desk, tmp_path, monkeypatch):
    cut_last_lines(h.log, 2)
    h.restart()
    stored = {d: tree_bytes(h.day_dir(d)) for d in (h.D1, h.D2, h.D3)}
    # an event dated D1 would make D1, D2 and D3 come out different if they were computed again
    ledger.append(h.ledger, ev("cash", h.D1, amount=5000.0, note="late"), f"{next_day(h.D3)}T09:20+08:00")
    for k, v in cut_world(desk, tmp_path / "data4", h.D4).items():
        monkeypatch.setattr(config, k, v)
    st = run.run(h.home, h.anc, at(next_day(h.D4), "07:00"), updater=ok)
    assert st["ok"], st["problems"]
    assert st["final"]["dates"] == [h.D4] and st["final"]["backfilled"] == [] and st["superseded"] == []
    assert {d: tree_bytes(h.day_dir(d)) for d in stored} == stored
    assert run.current(h.home) == {"date": h.D4, "kind": "final", "dir": h.home / "days" / h.D4}
    rows = [json.loads(x) for x in h.log.read_text(encoding="utf-8").splitlines()]
    assert rows[0]["kind"] == "restart" and [x["date"] for x in rows if x["kind"] == "day"] == [h.D4]
    assert anchor_mod.check(h.log, h.anc) == []


def test_days_before_the_restart_point_still_count_as_final(h):
    cut_last_lines(h.log, 2)
    h.restart()
    assert home_mod.restart_point(h.log) == h.D3
    assert home_mod.final_days(h.log) == []
    for d in (h.D1, h.D2, h.D3):
        assert home_mod.is_final(h.home, d, set(), h.D3)
    assert not home_mod.is_final(h.home, h.D4, set(), h.D3)
    assert run.current(h.home) == {"date": h.D3, "kind": "final", "dir": h.day_dir(h.D3)}
    st = run.run(h.home, h.anc, at(next_day(h.D3), "10:00"), updater=ok)      # no newer data yet
    assert st["ok"], st["problems"]
    assert st["final"]["dates"] == [] and st["provisional"] is None
    assert st["current"] == {"date": h.D3, "kind": "final"}
    assert not (h.day_dir(h.D3) / "provisional").exists()


def test_restart_point_is_none_without_a_restart_line_or_for_a_damaged_log(h, tmp_path):
    assert home_mod.restart_point(h.log) is None
    assert home_mod.restart_point(tmp_path / "none.jsonl") is None
    cut_last_lines(h.log, 2)
    h.restart()
    h.log.write_bytes(h.log.read_bytes() + b"damaged\n")
    assert home_mod.restart_point(h.log) is None
    assert run.current(h.home)["kind"] == "provisional"


def test_restart_with_no_stored_day_uses_the_decision_date(tmp_path):
    home, anc = tmp_path / "home", tmp_path / "keep" / "anchor.jsonl"
    (home / "log").mkdir(parents=True)
    (home / "log" / "notify.jsonl").write_bytes(b"not a line\n")
    r = restart.restart(home, anc, "2026-12-05T07:00+08:00", "v1", "2026-11-28")
    assert r["resume_after"] is None and r["old_anchor"] is None
    assert r["problems_before"] == ["line 1: not valid JSON"]
    log = home / "log" / "notify.jsonl"
    first = first_line(log)
    assert first["date"] == "2026-11-28" and first["kind"] == "restart" and first["rules_version"] == "v1"
    assert first["detail"] == {"old_log": "notify.2026-12-05T07000800.old.jsonl", "old_lines": 1,
                               "old_last_hash": None, "old_sha256": sha256(b"not a line\n"), "resume_after": None,
                               "problems": ["line 1: not valid JSON"], "old_anchor": None}
    assert notifylog.verify(log) == [] and anchor_mod.check(log, anc) == []
    assert anchor_mod.last(anc)["count"] == 1
    with notifylog.locked(log) as lg:
        assert lg.closed_through is None


def test_restart_when_the_log_is_gone_but_the_anchor_remembers_it(tmp_path):
    home, anc = tmp_path / "home", tmp_path / "anchor.jsonl"
    home.mkdir()
    anc.write_text(notifylog.canon({"at": "2026-12-01T07:00+08:00", "count": 4, "last_hash": "a" * 64,
                                    "last_date": "2026-12-01"}) + "\n", encoding="utf-8")
    anchor_before = anc.read_bytes()
    r = restart.restart(home, anc, "2026-12-05T07:00+08:00", "v1", "2026-11-28")
    assert r["old_log"] is None and r["old_anchor"] == "anchor.jsonl.2026-12-05T07000800.old"
    assert (tmp_path / r["old_anchor"]).read_bytes() == anchor_before
    assert first_line(home / "log" / "notify.jsonl")["detail"] == {
        "old_log": None, "old_lines": 0, "old_last_hash": None, "old_sha256": None, "resume_after": None,
        "problems": ["the log has 0 lines, fewer than the 4 recorded on 2026-12-01T07:00+08:00"],
        "old_anchor": {"count": 4, "last_hash": "a" * 64}}
    assert anchor_mod.check(home / "log" / "notify.jsonl", anc) == []


def test_restart_is_refused_while_a_run_holds_the_lock(h):
    cut_last_lines(h.log, 2)
    before = snapshot(h)
    fd = os.open(h.home / ".lock", os.O_RDWR | os.O_CREAT)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        with pytest.raises(restart.Refused) as e:
            h.restart()
    finally:
        os.close(fd)
    assert e.value.problems == ["another run is in progress"]
    assert snapshot(h) == before


def test_a_failed_step_is_reported_and_nothing_is_renamed_back(h, monkeypatch):
    cut_last_lines(h.log, 2)

    def broken(*a, **k):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(restart, "_place", broken)
    with pytest.raises(restart.Failed) as e:
        h.restart()
    msg = str(e.value)
    assert "put the new log in place" in msg and str(h.log) in msg and "No space left on device" in msg
    stamp = h.AT.replace(":", "").replace("+", "")
    assert (h.home / "log" / f"notify.{stamp}.old.jsonl").exists() and not h.log.exists()   # not moved back
    assert (h.home / "log" / restart.TMP_NAME).exists() and h.anc.exists()


def test_restart_command_prints_json_and_imports_no_pandas(h):
    cut_last_lines(h.log, 2)
    argv = ["log", "restart", "--home", str(h.home), "--anchor", str(h.anc)]
    code = ("import sys; from pathlib import Path; from twsig import config; config.RULES_DIR = Path(%r); "
            "from twsig.__main__ import main; rc = main(%r); "
            "print('PANDAS' if 'pandas' in sys.modules or 'numpy' in sys.modules else 'CLEAN', rc, file=sys.stderr)"
            % (str(h.rules_dir), argv))
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=PYTHONPATH_SRC)
    assert "CLEAN 0" in r.stderr, r.stderr
    out = json.loads(r.stdout)
    assert set(out) == {"old_log", "old_anchor", "resume_after", "problems_before"} and out["resume_after"] == h.D3
    first = first_line(h.log)
    assert first["rules_version"] == h.version and first["date"] == h.D3
    assert anchor_mod.check(h.log, h.anc) == []
    again = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=PYTHONPATH_SRC)
    assert "CLEAN 1" in again.stderr and again.stdout == ""
    assert again.stderr.splitlines()[0] == "the log and the anchor agree; there is nothing to restart"


# ---- a restart that stops halfway: every state it can leave blocks the daily run and is finished by a rerun

def _fail(*a, **k):
    raise OSError(5, "Input/output error")


def _inject(h, m, point):
    if point == "after the temporary file is written":
        real = restart._move
        m.setattr(restart, "_move", lambda src, dst: _fail() if src == h.log else real(src, dst))
    elif point == "after the old log is moved":
        m.setattr(restart, "_place", _fail)
    elif point == "after the new log is in place":
        real = restart._move
        m.setattr(restart, "_move", lambda src, dst: _fail() if src == h.anc else real(src, dst))
    else:                                                                   # after the old anchor is moved
        m.setattr(anchor_mod, "record", _fail)


@pytest.mark.parametrize("point, blocked_by", [
    ("after the temporary file is written", "fewer than"),
    ("after the old log is moved", "the log is missing but an old log"),
    ("after the new log is in place", "fewer than"),
    ("after the old anchor is moved", "the anchor file"),
])
def test_a_restart_that_stopped_halfway_blocks_the_run_and_is_finished_by_the_next(h, desk, tmp_path, monkeypatch,
                                                                                   point, blocked_by):
    cut = cut_last_lines(h.log, 2)
    anchor_before = h.anc.read_bytes()
    stamp1 = h.AT.replace(":", "").replace("+", "")
    with monkeypatch.context() as m:
        _inject(h, m, point)
        with pytest.raises(restart.Failed):
            h.restart()
    log_dir, tmp = h.home / "log", h.home / "log" / restart.TMP_NAME
    old1 = log_dir / f"notify.{stamp1}.old.jsonl"
    # (1) what is on disk
    if point == "after the temporary file is written":
        assert h.log.read_bytes() == cut and tmp.exists() and not old1.exists() and h.anc.read_bytes() == anchor_before
    elif point == "after the old log is moved":
        assert not h.log.exists() and old1.read_bytes() == cut and tmp.exists()
        assert h.anc.read_bytes() == anchor_before
    else:
        assert old1.read_bytes() == cut and not tmp.exists() and first_line(h.log)["kind"] == "restart"
        if point == "after the new log is in place":
            assert h.anc.read_bytes() == anchor_before
        else:
            assert not h.anc.exists() and (h.anc.parent / f"anchor.jsonl.{stamp1}.old").read_bytes() == anchor_before
    # (2) the daily run writes no log line and no final file, and names the problem
    for k, v in cut_world(desk, tmp_path / "data4", h.D4).items():
        monkeypatch.setattr(config, k, v)
    log_before = h.log.read_bytes() if h.log.exists() else None
    anc_now = h.anc.read_bytes() if h.anc.exists() else None
    st = run.run(h.home, h.anc, at(next_day(h.D4), "07:00"), updater=ok)
    assert not st["ok"] and any(blocked_by in p for p in st["problems"]), st["problems"]
    assert st["final"] == {"dates": [], "backfilled": [], "lines": 0} and st["superseded"] == []
    assert (h.log.read_bytes() if h.log.exists() else None) == log_before
    assert (h.anc.read_bytes() if h.anc.exists() else None) == anc_now
    assert not (h.day_dir(h.D4) / "plan.json").exists()
    # (3) the next restart finishes, and the first line names the true old log
    r = restart.restart(h.home, h.anc, f"{next_day(h.D3)}T10:00+08:00", h.version, h.decided)
    first = first_line(h.log)
    det = first["detail"]
    assert r["old_log"] == det["old_log"] and (log_dir / det["old_log"]).read_bytes() == cut
    assert det["old_lines"] == len(cut.splitlines()) and det["old_sha256"] == sha256(cut)
    assert det["old_last_hash"] == json.loads(cut.splitlines()[-1])["hash"]
    assert any("fewer than" in p for p in det["problems"]) and det["resume_after"] == h.D3
    assert len(h.log.read_bytes().splitlines()) == 1 and not tmp.exists()
    assert home_mod.record_problems(h.home, h.anc) == [] and anchor_mod.check(h.log, h.anc) == []
    assert sorted(p.name for p in log_dir.iterdir()) == sorted(["notify.jsonl", det["old_log"]])
    st = run.run(h.home, h.anc, at(next_day(h.D4), "07:00"), updater=ok)
    assert st["ok"], st["problems"]
    assert st["final"]["dates"] == [h.D4]


def test_record_problems(h, tmp_path):
    assert home_mod.record_problems(h.home, h.anc) == []
    fresh = tmp_path / "fresh"
    fresh.mkdir()
    assert home_mod.record_problems(fresh, tmp_path / "none.jsonl") == []           # a first install
    (fresh / "log").mkdir()
    (fresh / "log" / "notify.2026-12-05T07000800.old.jsonl").write_bytes(b"x\n")
    assert home_mod.record_problems(fresh, tmp_path / "none.jsonl") == [
        "the log is missing but an old log notify.2026-12-05T07000800.old.jsonl exists; restart the log"]
    cut_last_lines(h.log, 2)
    h.restart()
    kept = h.anc.read_bytes()
    h.anc.unlink()
    assert home_mod.record_problems(h.home, h.anc) == [
        f"the log begins with a restart line but the anchor file {h.anc} is missing; restart the log"]
    h.anc.write_bytes(kept)
    _grow(h)                                     # a grown restart log without an anchor file is like any other
    h.anc.unlink()
    assert home_mod.record_problems(h.home, h.anc) == []


def test_restart_refuses_a_missing_home_folder(tmp_path):
    home = tmp_path / "no" / "home"
    with pytest.raises(restart.Refused) as e:
        restart.restart(home, tmp_path / "anchor.jsonl", "2026-12-05T07:00+08:00", "v1", "2026-11-28")
    assert e.value.problems == [f"the home folder {home} does not exist"]
    assert not (tmp_path / "no").exists() and not (tmp_path / "anchor.jsonl").exists()


def test_a_refusal_before_the_lock_creates_nothing_and_one_under_it_changes_nothing_else(tmp_path, monkeypatch):
    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(restart.Refused) as e:                      # nothing wrong: decided before the lock
        restart.restart(empty, tmp_path / "anchor.jsonl", "2026-12-05T07:00+08:00", "v1", "2026-11-28")
    assert e.value.problems == ["the log and the anchor agree; there is nothing to restart"]
    assert list(empty.iterdir()) == []
    home = tmp_path / "home"
    (home / "log").mkdir(parents=True)
    (home / "log" / "notify.jsonl").write_bytes(b"not a line\n")
    answers = [["line 1: not valid JSON"], []]                       # the log is found fine again under the lock
    monkeypatch.setattr(home_mod, "record_problems", lambda *a: answers.pop(0))
    with pytest.raises(restart.Refused) as e:
        restart.restart(home, tmp_path / "anchor.jsonl", "2026-12-05T07:00+08:00", "v1", "2026-11-28")
    assert e.value.problems == ["the log and the anchor agree; there is nothing to restart"]
    assert sorted(p.name for p in home.iterdir()) == [".lock", "log"]           # the lock file may stay
    assert sorted(p.name for p in (home / "log").iterdir()) == ["notify.jsonl"]
    assert (home / "log" / "notify.jsonl").read_bytes() == b"not a line\n"


def test_a_day_at_the_restart_point_needs_all_five_files_to_be_final(h):
    cut_last_lines(h.log, 2)
    h.restart()
    (h.day_dir(h.D2) / "series.json").unlink()
    assert not home_mod.is_final(h.home, h.D2, set(), h.D3) and home_mod.is_final(h.home, h.D1, set(), h.D3)
    assert run.current(h.home)["kind"] == "final"
    (h.day_dir(h.D3) / "ranking.json").unlink()
    assert run.latest(h.home) == {"date": h.D3, "kind": "provisional", "dir": h.day_dir(h.D3)}
    assert run.current(h.home) == {"date": h.D1, "kind": "final", "dir": h.day_dir(h.D1)}   # the newest final list


# ---- states that only look like a restart that stopped halfway: a full restart records what is wrong now

def _grow(h, day=None):
    """Append a minimal day line after the restart point to the log and record the anchor."""
    day = day or h.D4
    s = {"date": day, "market": {"index_close": 1.0}, "rules_version": h.version}
    e = notifylog.day_entry(s, 0, {"inputs_sha256": None, "state_sha256": None, "plan_sha256": None},
                            f"{next_day(day)}T07:00+08:00", None)
    notifylog.append(h.log, [e], written_on=next_day(day))
    anchor_mod.record(h.log, h.anc, f"{next_day(day)}T07:00+08:00")


def _continues(h, desk, tmp_path, monkeypatch, day, at_day):
    for k, v in cut_world(desk, tmp_path / f"data-{day}", day).items():
        monkeypatch.setattr(config, k, v)
    st = run.run(h.home, h.anc, at(next_day(day), "07:00"), updater=ok)
    assert st["ok"], st["problems"]
    assert st["final"]["dates"] == ([day] if day > at_day else [])
    return st


def test_a_grown_log_cut_back_to_its_restart_line_gets_a_full_restart(h, desk, tmp_path, monkeypatch):
    cut_last_lines(h.log, 2)
    h.restart()
    one_line = h.log.read_bytes()
    _grow(h)
    h.log.write_bytes(one_line)                                   # e.g. a sync tool restored an older copy
    at2 = f"{next_day(h.D4)}T08:00+08:00"
    r = restart.restart(h.home, h.anc, at2, h.version, h.decided)
    det = first_line(h.log)["detail"]
    assert r["old_log"] == det["old_log"] == f"notify.{at2.replace(':', '').replace('+', '')}.old.jsonl"
    assert (h.home / "log" / det["old_log"]).read_bytes() == one_line
    assert det["old_lines"] == 1 and det["old_sha256"] == sha256(one_line)
    assert det["problems"] == [f"the log has 1 lines, fewer than the 2 recorded on {next_day(h.D4)}T07:00+08:00"]
    assert det["old_anchor"]["count"] == 2 and det["resume_after"] == h.D3
    assert home_mod.record_problems(h.home, h.anc) == []
    _continues(h, desk, tmp_path, monkeypatch, h.D4, h.D3)


def test_a_finished_restart_whose_anchor_broke_later_gets_a_full_restart(h, desk, tmp_path, monkeypatch):
    cut_last_lines(h.log, 2)
    h.restart()
    one_line = h.log.read_bytes()
    h.anc.write_bytes(b"garbage\n")
    r = restart.restart(h.home, h.anc, f"{next_day(h.D3)}T11:00+08:00", h.version, h.decided)
    det = first_line(h.log)["detail"]
    assert (h.home / "log" / r["old_log"]).read_bytes() == one_line and det["old_lines"] == 1
    assert det["problems"] == ["anchor line 1: not valid JSON"] and det["old_anchor"] is None
    assert det["resume_after"] == h.D3
    assert home_mod.record_problems(h.home, h.anc) == []
    _continues(h, desk, tmp_path, monkeypatch, h.D4, h.D3)


def test_a_lost_grown_log_beside_an_earlier_old_log_is_recorded_as_missing(h, desk, tmp_path, monkeypatch):
    cut_last_lines(h.log, 2)
    first = h.restart()
    _continues(h, desk, tmp_path, monkeypatch, h.D4, h.D3)        # the new log grows
    lost = len(h.log.read_bytes().splitlines())
    assert lost > 1
    h.log.unlink()
    problems = home_mod.record_problems(h.home, h.anc)
    assert problems == [f"the log is missing but an old log {first['old_log']} exists; restart the log"]
    r = restart.restart(h.home, h.anc, f"{next_day(h.D4)}T08:00+08:00", h.version, h.decided)
    det = first_line(h.log)["detail"]
    assert r["old_log"] is None and det["old_log"] is None and det["old_lines"] == 0
    assert det["old_last_hash"] is None and det["old_sha256"] is None
    assert det["problems"] == problems and det["old_anchor"]["count"] == lost
    assert det["resume_after"] == h.D4 and (h.home / "log" / first["old_log"]).exists()
    assert home_mod.record_problems(h.home, h.anc) == []
    _continues(h, desk, tmp_path, monkeypatch, h.D[234], h.D4)


def test_a_leftover_link_of_the_placed_log_is_removed_on_resume(h, monkeypatch):
    cut_last_lines(h.log, 2)
    real = os.unlink
    tmp = h.home / "log" / restart.TMP_NAME

    def stop_after_link(path, *a, **k):
        if os.fspath(path) == os.fspath(tmp):
            raise OSError(5, "Input/output error")
        return real(path, *a, **k)

    with monkeypatch.context() as m:
        m.setattr(restart.os, "unlink", stop_after_link)
        with pytest.raises(restart.Failed):
            h.restart()
    assert tmp.exists() and os.path.samefile(tmp, h.log)
    r = restart.restart(h.home, h.anc, f"{next_day(h.D3)}T10:00+08:00", h.version, h.decided)
    assert not tmp.exists() and r["old_log"] == first_line(h.log)["detail"]["old_log"]
    assert home_mod.record_problems(h.home, h.anc) == []


@pytest.mark.parametrize("case", ["anchor's last line damaged", "anchor wholly garbage", "lost before any growth"])
def test_a_lost_log_after_a_finished_restart_is_never_taken_for_a_half_done_one(h, desk, tmp_path, monkeypatch,
                                                                                 case):
    cut_last_lines(h.log, 2)
    first = h.restart()
    assert first["old_anchor"] is not None                          # the first restart moved an anchor aside
    if case != "lost before any growth":
        _continues(h, desk, tmp_path, monkeypatch, h.D4, h.D3)
    lost = len(h.log.read_bytes().splitlines())
    h.log.unlink()
    if case == "anchor's last line damaged":
        h.anc.write_bytes(h.anc.read_bytes() + b"garbage\n")
    elif case == "anchor wholly garbage":
        h.anc.write_bytes(b"garbage\n")
    problems = home_mod.record_problems(h.home, h.anc)
    later = next_day(h.D4) if case != "lost before any growth" else next_day(h.D3)
    r = restart.restart(h.home, h.anc, f"{later}T08:30+08:00", h.version, h.decided)
    det = first_line(h.log)["detail"]
    assert r["old_log"] is None and det["old_log"] is None and det["old_lines"] == 0
    assert det["old_last_hash"] is None and det["old_sha256"] is None and det["problems"] == problems
    if case == "anchor wholly garbage":
        assert det["old_anchor"] is None
    else:
        assert det["old_anchor"]["count"] == lost
    assert home_mod.record_problems(h.home, h.anc) == []
    if case == "lost before any growth":
        assert det["resume_after"] == h.D3
        _continues(h, desk, tmp_path, monkeypatch, h.D4, h.D3)
    else:
        assert det["resume_after"] == h.D4
        _continues(h, desk, tmp_path, monkeypatch, h.D[234], h.D4)


def test_a_restart_begun_for_a_garbage_anchor_that_stopped_after_moving_the_log_describes_that_log(h):
    h.anc.write_bytes(b"garbage\n")
    sound = h.log.read_bytes()
    with pytest.MonkeyPatch.context() as m:
        m.setattr(restart, "_place", _fail)
        with pytest.raises(restart.Failed):
            h.restart()
    stamp1 = h.AT.replace(":", "").replace("+", "")
    assert not h.log.exists() and h.anc.read_bytes() == b"garbage\n"
    r = restart.restart(h.home, h.anc, f"{next_day(h.D3)}T10:00+08:00", h.version, h.decided)
    det = first_line(h.log)["detail"]
    assert r["old_log"] == det["old_log"] == f"notify.{stamp1}.old.jsonl"
    assert (h.home / "log" / det["old_log"]).read_bytes() == sound and det["old_lines"] == len(sound.splitlines())
    assert det["problems"] == ["anchor line 1: not valid JSON"] and det["old_anchor"] is None
    assert home_mod.record_problems(h.home, h.anc) == []


def test_rule_identity_reads_version_and_decision_date(tmp_path):
    p = tmp_path / "rules.json"
    p.write_text(json.dumps({"version": "v9", "decided_on": "2026-11-28", "other": 1}), encoding="utf-8")
    assert restart.rule_identity(p) == ("v9", "2026-11-28")
    for text, why in (("{nope", "JSONDecodeError"), ('{"version": "v9"}', "KeyError: 'decided_on'"),
                      ('{"version": 1, "decided_on": "x"}', "ValueError: version and decided_on must be text"),
                      ("[]", "TypeError")):
        p.write_text(text, encoding="utf-8")
        with pytest.raises(restart.Refused) as e:
            restart.rule_identity(p)
        assert len(e.value.problems) == 1 and e.value.problems[0].startswith(f"rule file {p} cannot be used (")
        assert why in e.value.problems[0], e.value.problems
    with pytest.raises(restart.Refused) as e:
        restart.rule_identity(tmp_path / "none.json")
    assert e.value.problems[0].startswith(f"rule file {tmp_path / 'none.json'} cannot be used (FileNotFoundError: ")
