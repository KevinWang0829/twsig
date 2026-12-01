import hashlib
import json

import pytest
from test_daily_state import D
from test_notifylog import WRITTEN, entries, env, lines, mkstate, run, world  # noqa: F401  (fixtures)

from twsig import notifylog, update
from twsig.daily import inputs as inputs_mod
from twsig.daily import state as state_mod

STATE = mkstate()
HASHES = {"inputs_sha256": "a" * 64, "state_sha256": "b" * 64, "plan_sha256": None}
STAMP = f"{WRITTEN}T07:00+08:00"


def day_line(date="2026-12-01", **detail_over):
    e = notifylog.day_entry(mkstate(), 0, HASHES, STAMP, None)
    e["date"] = date
    e["id"] = notifylog._id(date, "day", None)
    e["detail"].update(detail_over)
    return e


def forge(path, entry_list, written_on=WRITTEN):
    """A file whose chain is right, whatever the order of its entries (for the checks verify adds)."""
    prev, out = notifylog.GENESIS, []
    for n, e in enumerate(entry_list, 1):
        line = {**e, "backfilled": False, "written_on": written_on, "seq": n, "prev": prev}
        line["hash"] = prev = notifylog._hash(line)
        out.append(notifylog.canon(line) + "\n")
    path.write_bytes("".join(out).encode("utf-8"))
    return path


def test_day_entry_shape():
    e = notifylog.day_entry(STATE, 2, {"inputs_sha256": "a" * 64, "state_sha256": "b" * 64, "plan_sha256": None},
                            "2026-12-01T07:00+08:00", {"same": True})
    assert e["kind"] == "day" and e["code"] is None and e["level"] == "" and e["price"] == STATE["market"]["index_close"]
    assert e["name"] is None and e["market"] is None and e["tested"] is None
    assert e["id"] == notifylog._id(STATE["date"], "day", None) and e["date"] == STATE["date"]
    assert e["rules_version"] == STATE["rules_version"]
    assert e["detail"] == {"notices": 2, "inputs_sha256": "a" * 64, "state_sha256": "b" * 64, "plan_sha256": None,
                           "written_at": "2026-12-01T07:00+08:00", "provisional_seen": True, "provisional_same": True}
    n = notifylog.day_entry(STATE, 0, HASHES, STAMP, None)
    assert n["detail"]["provisional_seen"] is False and n["detail"]["provisional_same"] is None
    assert notifylog.day_entry(STATE, 0, HASHES, STAMP, {"same": False})["detail"]["provisional_same"] is False


def test_quiet_day_still_gets_a_day_line(tmp_path):
    path = tmp_path / "log.jsonl"
    s = mkstate()
    assert notifylog.derive(s) == []
    n = notifylog.append(path, notifylog.derive(s) + [notifylog.day_entry(s, 0, HASHES, STAMP, None)],
                         written_on=WRITTEN)
    rows = [json.loads(x) for x in lines(path)]
    assert n == 1 and len(rows) == 1 and rows[0]["kind"] == "day" and rows[0]["detail"]["notices"] == 0
    assert notifylog.verify(path) == []


def test_closed_day_refuses_new_entries_and_writes_nothing(tmp_path):
    path = tmp_path / "log.jsonl"
    notifylog.append(path, [day_line("2026-12-01")], written_on=WRITTEN)
    before = path.read_bytes()
    late = entries(1, "2026-12-01")                                   # a new id on the closed day
    early = entries(1, "2026-11-30")                                  # and on an earlier day
    with notifylog.locked(path) as log:
        assert log.closed_through == "2026-12-01"
        for bad in (late, early):
            with pytest.raises(notifylog.DayClosed):
                log.append(bad, written_on="2026-12-02")
        with pytest.raises(notifylog.DayClosed):                      # nothing of a batch is written either
            log.append(entries(1, "2026-12-02") + late, written_on="2026-12-02")
    assert path.read_bytes() == before
    assert notifylog.append(path, entries(1, "2026-12-02"), written_on="2026-12-02") == 1


def test_a_batch_of_days_each_closed_in_order_is_accepted_but_not_out_of_order(tmp_path):
    path = tmp_path / "log.jsonl"
    batch = (entries(1, "2026-12-01") + [day_line("2026-12-01")] + entries(2, "2026-12-02")
             + [day_line("2026-12-02")] + [day_line("2026-12-03")])
    assert notifylog.append(path, batch, backfilled=True, written_on=WRITTEN) == 6
    assert notifylog.verify(path) == []
    with notifylog.locked(path) as log:
        assert log.closed_through == "2026-12-03"
    other = tmp_path / "other.jsonl"
    bad = entries(1, "2026-12-01") + [day_line("2026-12-01")] + entries(1, "2026-12-01")[:0] + [
        {**entries(1, "2026-12-01")[0], "id": "another"}]
    with pytest.raises(notifylog.DayClosed):
        notifylog.append(other, bad, written_on=WRITTEN)
    assert not other.exists()


def test_rerun_of_a_closed_day_adds_nothing(tmp_path):
    path = tmp_path / "log.jsonl"
    batch = entries(2, "2026-12-01") + [day_line("2026-12-01")]
    assert notifylog.append(path, batch, written_on=WRITTEN) == 3
    before = path.read_bytes()
    assert notifylog.append(path, batch, written_on="2026-12-05") == 0
    assert path.read_bytes() == before


def test_verify_flags_a_line_dated_on_or_before_a_closed_day(tmp_path):
    same = forge(tmp_path / "a.jsonl", [day_line("2026-12-02"), entries(1, "2026-12-02")[0]])
    assert notifylog.verify(same) == ["line 2: dated 2026-12-02, on or before the closed day 2026-12-02 (line 1)"]
    before = forge(tmp_path / "b.jsonl", [entries(1, "2026-12-01")[0], day_line("2026-12-03"),
                                          {**entries(1, "2026-12-02")[0], "id": "x"}])
    assert notifylog.verify(before) == ["line 3: dated 2026-12-02, on or before the closed day 2026-12-03 (line 2)"]
    fine = forge(tmp_path / "c.jsonl", [entries(1, "2026-12-01")[0], day_line("2026-12-01"),
                                        {**entries(1, "2026-12-02")[0], "id": "y"}])
    assert notifylog.verify(fine) == []


def test_verify_flags_a_malformed_day_line(tmp_path):
    bad_details = [
        {"notices": "2"}, {"notices": True}, {"inputs_sha256": "xyz"}, {"state_sha256": 5},
        {"plan_sha256": "A" * 64}, {"written_at": "2027-01-02T07:00+08:00"},       # date part differs from written_on
        {"written_at": 5}, {"provisional_seen": 1}, {"provisional_same": "no"},
    ]
    for i, over in enumerate(bad_details):
        p = forge(tmp_path / f"m{i}.jsonl", [day_line("2026-12-01", **over)])
        assert notifylog.verify(p) == ["line 1: malformed day line"], over
    missing = day_line("2026-12-01")
    del missing["detail"]["plan_sha256"]
    extra = day_line("2026-12-01", surplus=1)
    for i, e in enumerate((missing, extra, {**day_line("2026-12-01"), "detail": []})):
        p = forge(tmp_path / f"k{i}.jsonl", [e])
        assert notifylog.verify(p) == ["line 1: malformed day line"]
    good = forge(tmp_path / "good.jsonl", [day_line("2026-12-01", provisional_seen=True, provisional_same=False,
                                                    plan_sha256="c" * 64)])
    assert notifylog.verify(good) == []


def test_missing_days(tmp_path):
    path = tmp_path / "log.jsonl"
    notifylog.append(path, [day_line("2026-11-30")] + entries(1, "2026-12-02") + [day_line("2026-12-02")],
                     written_on=WRITTEN)
    assert notifylog.missing_days(path, ["2026-11-30", "2026-12-01", "2026-12-02"]) == ["2026-12-01"]
    assert notifylog.missing_days(tmp_path / "none.jsonl", ["2026-12-01"]) == ["2026-12-01"]
    assert [x["date"] for x in notifylog.day_lines(path)] == ["2026-11-30", "2026-12-02"]
    assert notifylog.day_lines(tmp_path / "none.jsonl") == []


def test_line_hash(tmp_path):
    path = tmp_path / "log.jsonl"
    notifylog.append(path, entries(3), written_on=WRITTEN)
    rows = [json.loads(x) for x in lines(path)]
    assert notifylog.line_hash(path, 1) == rows[0]["hash"]
    assert notifylog.line_hash(path, 3) == rows[-1]["hash"]
    assert notifylog.line_hash(path, 4) is None and notifylog.line_hash(path, 0) is None
    assert notifylog.line_hash(tmp_path / "none.jsonl", 1) is None


def test_day_helpers_refuse_a_damaged_log(tmp_path):
    path = tmp_path / "log.jsonl"
    notifylog.append(path, entries(2), written_on=WRITTEN)
    path.write_bytes(path.read_bytes()[:-1])
    for call in (lambda: notifylog.day_lines(path), lambda: notifylog.missing_days(path, ["2026-12-01"]),
                 lambda: notifylog.line_hash(path, 1)):
        with pytest.raises(notifylog.LogDamaged):
            call()


def test_on_time():
    assert notifylog.on_time({"detail": {"written_at": "2026-12-01T07:00+08:00"}}, "2026-12-01") is True
    assert notifylog.on_time({"detail": {"written_at": "2026-12-01T09:00+08:00"}}, "2026-12-01") is False
    assert notifylog.on_time({"detail": {"written_at": "2026-12-01T08:59+08:00"}}, "2026-12-01") is True


def test_taipei_stamp_is_taipei_time_whatever_the_machine():
    import datetime
    utc = datetime.datetime(2026, 12, 1, 23, 30, tzinfo=datetime.timezone.utc)
    assert update.taipei_stamp(utc) == "2026-12-02T07:30+08:00"
    assert update.taipei_stamp(utc)[:10] == update.taipei_today(utc)


def test_notify_command_appends_the_day_line_last(env, tmp_path, monkeypatch, capsys):   # noqa: F811
    rp, ip = env
    monkeypatch.setattr(update, "taipei_stamp", lambda *a: "2031-03-04T07:30+08:00")
    log = tmp_path / "log.jsonl"
    day = D[250]
    rc, out, err = run(capsys, ip, log, "--date", day)
    assert rc == 0, err
    rows = [json.loads(x) for x in lines(log)]
    assert len(rows) >= 2 and rows[-1]["kind"] == "day" and [r["kind"] for r in rows].count("day") == 1
    last = rows[-1]
    s = state_mod.build(day, inputs_mod.load(ip), rp)
    assert last["date"] == day and last["backfilled"] is False and last["written_on"] == "2031-03-04"
    assert last["price"] == s["market"]["index_close"] and last["level"] == ""
    assert last["detail"] == {"notices": len(rows) - 1, "inputs_sha256": hashlib.sha256(ip.read_bytes()).hexdigest(),
                              "state_sha256": hashlib.sha256(state_mod.dumps(s).encode("utf-8")).hexdigest(),
                              "plan_sha256": None, "written_at": "2031-03-04T07:30+08:00",
                              "provisional_seen": False, "provisional_same": None}
    assert notifylog.verify(log) == [] and str(len(rows)) in out
    before = log.read_bytes()
    rc, out, err = run(capsys, ip, log, "--date", day)                                   # same day again
    assert rc == 0 and log.read_bytes() == before and out.startswith(f"notify: 0 entries added to {log}")


def test_notify_refuses_a_new_notification_on_a_closed_day(env, tmp_path, monkeypatch, capsys):   # noqa: F811
    rp, ip = env
    log = tmp_path / "log.jsonl"
    day = D[250]
    s = state_mod.build(day, inputs_mod.load(ip), rp)
    notifylog.append(log, [notifylog.day_entry(s, 0, HASHES, STAMP, None)], written_on=WRITTEN)
    before = log.read_bytes()
    rc, out, err = run(capsys, ip, log, "--date", day)
    assert rc == 1 and log.read_bytes() == before
    assert err.strip() == f"notify: the day {day} is already closed in the log; nothing was written"


def test_backfill_writes_a_backfilled_day_line_per_session(env, tmp_path, capsys):   # noqa: F811
    rp, ip = env
    first, last = D[240], D[260]
    log = tmp_path / "bf.jsonl"
    rc, out, err = run(capsys, ip, log, "--date", last, "--backfill-from", first)
    assert rc == 0, err
    rows = [json.loads(x) for x in lines(log)]
    days = [r for r in rows if r["kind"] == "day"]
    assert [r["date"] for r in days] == D[240:261] and all(r["backfilled"] is True for r in rows)
    assert [r["date"] for r in rows] == sorted(r["date"] for r in rows)
    for i, r in enumerate(rows):                                      # each day's day line is that day's last line
        if r["kind"] == "day":
            assert i == len(rows) - 1 or rows[i + 1]["date"] > r["date"]
        else:
            assert any(x["kind"] == "day" and x["date"] == r["date"] for x in rows[i + 1:])
    m = {x["date"]: x for x in state_mod.market_states(first, last, rp)}
    for r in days:
        want_n = len([x for x in rows if x["date"] == r["date"]]) - 1
        assert r["detail"]["notices"] == want_n and r["price"] == m[r["date"]]["index_close"]
        assert r["detail"]["inputs_sha256"] is None and r["detail"]["state_sha256"] is None
        assert r["detail"]["plan_sha256"] is None and r["detail"]["provisional_seen"] is False
    assert notifylog.verify(log) == []
    assert notifylog.missing_days(log, D[240:261]) == []
    before = log.read_bytes()
    rc, out, err = run(capsys, ip, log, "--date", last, "--backfill-from", first)
    assert rc == 0 and log.read_bytes() == before


# ---- the restart line (a new log begun after the old one or its anchor was found damaged)

RESTART_DETAIL = {"old_log": "notify.2026-12-02T07000800.old.jsonl", "old_lines": 7, "old_last_hash": "c" * 64,
                  "old_sha256": "d" * 64, "resume_after": "2026-12-01",
                  "problems": ["the log has 5 lines, fewer than the 7 recorded on 2026-12-01T07:00+08:00"],
                  "old_anchor": {"count": 7, "last_hash": "e" * 64}}


def restart_line(date="2026-12-01", **over):
    return notifylog.restart_entry(date, {**RESTART_DETAIL, **over}, "v")


def test_restart_entry_shape():
    e = restart_line()
    assert notifylog.RESTART_KIND == "restart"
    assert e == {"id": notifylog._id("2026-12-01", "restart", None), "date": "2026-12-01", "kind": "restart",
                 "code": None, "name": None, "market": None, "tested": None, "level": "", "price": 0.0,
                 "detail": RESTART_DETAIL, "rules_version": "v"}
    assert set(e) == set(notifylog.ENTRY_FIELDS)


def test_a_restart_line_as_the_first_line_is_sound(tmp_path):
    path = tmp_path / "log.jsonl"
    assert notifylog.append(path, [restart_line()], written_on=WRITTEN) == 1
    assert notifylog.verify(path) == []
    none = forge(tmp_path / "n.jsonl", [restart_line("2026-11-28", old_log=None, old_lines=0, old_last_hash=None,
                                                     old_sha256=None, resume_after=None, problems=[],
                                                     old_anchor=None)])
    assert notifylog.verify(none) == []


def test_verify_flags_a_restart_line_that_is_not_first(tmp_path):
    p = forge(tmp_path / "a.jsonl", [entries(1, "2026-12-01")[0], restart_line("2026-12-01")])
    assert notifylog.verify(p) == ["line 2: a restart line is only allowed as the first line"]


def test_verify_flags_a_malformed_restart_line(tmp_path):
    bad = [{"old_lines": -1}, {"old_lines": "7"}, {"old_lines": True}, {"old_last_hash": "xyz"},
           {"old_sha256": 5}, {"old_log": 3}, {"resume_after": "2026-13-01"}, {"resume_after": "2026-11-30"},
           {"old_log": None},                       # no old file: its line count and hashes must be 0 / null too
           {"problems": "x"}, {"problems": [1]}, {"old_anchor": 5}, {"old_anchor": {"count": 1}},
           {"old_anchor": {"count": -1, "last_hash": None}}, {"old_anchor": {"count": 1, "last_hash": "x"}},
           {"old_anchor": {"count": True, "last_hash": None}}]
    for i, over in enumerate(bad):
        p = forge(tmp_path / f"m{i}.jsonl", [restart_line("2026-12-01", **over)])
        assert notifylog.verify(p) == ["line 1: malformed restart line"], over
    missing = restart_line()
    del missing["detail"]["old_sha256"]
    extra = restart_line(surplus=1)
    for i, e in enumerate((missing, extra, {**restart_line(), "detail": []})):
        p = forge(tmp_path / f"k{i}.jsonl", [e])
        assert notifylog.verify(p) == ["line 1: malformed restart line"]


def test_closed_through_takes_the_resume_after_of_the_restart_line(tmp_path):
    path = tmp_path / "log.jsonl"
    notifylog.append(path, [restart_line("2026-12-01")], written_on=WRITTEN)
    before = path.read_bytes()
    with notifylog.locked(path) as log:
        assert log.closed_through == "2026-12-01"
        with pytest.raises(notifylog.DayClosed):
            log.append(entries(1, "2026-12-01"), written_on=WRITTEN)
    assert path.read_bytes() == before and notifylog.closed_through(path) == "2026-12-01"
    assert notifylog.append(path, entries(1, "2026-12-02") + [day_line("2026-12-02")], written_on=WRITTEN) == 2
    with notifylog.locked(path) as log:
        assert log.closed_through == "2026-12-02"
    late = forge(tmp_path / "late.jsonl", [restart_line("2026-12-01"), entries(1, "2026-12-01")[0]])
    assert notifylog.verify(late) == ["line 2: dated 2026-12-01, on or before the closed day 2026-12-01 (line 1)"]
    open_ = tmp_path / "open.jsonl"
    notifylog.append(open_, [restart_line("2026-11-28", old_log=None, old_lines=0, old_last_hash=None,
                                          old_sha256=None, resume_after=None)], written_on=WRITTEN)
    with notifylog.locked(open_) as log:
        assert log.closed_through is None
    assert notifylog.append(open_, entries(1, "2026-11-28"), written_on=WRITTEN) == 1
