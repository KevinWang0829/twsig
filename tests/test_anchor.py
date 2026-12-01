import json

import pytest
from test_notifylog import WRITTEN, entries, lines
from test_notifylog_day import forge

from twsig import anchor, notifylog

AT = "2026-12-01T07:00+08:00"


def make_log(tmp_path, n=5, price_shift=0.0, name="log.jsonl"):
    path = tmp_path / name
    es = entries(n)
    for e in es:
        e["price"] += price_shift
    return forge(path, es)


def anchor_lines(path):
    return [json.loads(x) for x in lines(path)]


def test_record_appends_only_when_the_tail_changed(tmp_path):
    log, anc = make_log(tmp_path), tmp_path / "sub" / "dir" / "anchor.jsonl"   # parent does not exist yet
    t = notifylog.tail(log)
    got = anchor.record(log, anc, AT)
    assert got == {"at": AT, "count": 5, "last_hash": t["last_hash"], "last_date": "2026-12-01"}
    raw = anc.read_bytes()
    assert raw.endswith(b"\n") and len(anchor_lines(anc)) == 1
    assert json.loads(raw) == got and raw.decode() == notifylog.canon(got) + "\n"        # sorted keys
    again = anchor.record(log, anc, "2026-12-02T07:00+08:00")                              # nothing changed
    assert again["count"] == 5 and again["last_hash"] == t["last_hash"]
    assert anc.read_bytes() == raw
    notifylog.append(log, entries(2, "2026-12-02"), written_on=WRITTEN)
    t2 = notifylog.tail(log)
    got2 = anchor.record(log, anc, "2026-12-02T07:00+08:00")
    assert got2 == {"at": "2026-12-02T07:00+08:00", "count": 7, "last_hash": t2["last_hash"], "last_date": "2026-12-02"}
    assert anchor_lines(anc) == [got, got2] and anchor.last(anc) == got2


def test_last_of_a_missing_or_empty_anchor_file_is_none(tmp_path):
    assert anchor.last(tmp_path / "none.jsonl") is None
    (tmp_path / "empty.jsonl").write_bytes(b"")
    assert anchor.last(tmp_path / "empty.jsonl") is None


def test_check_passes_for_a_grown_log(tmp_path):
    log, anc = make_log(tmp_path), tmp_path / "anchor.jsonl"
    anchor.record(log, anc, AT)
    assert anchor.check(log, anc) == []
    notifylog.append(log, entries(3, "2026-12-02"), written_on=WRITTEN)
    assert anchor.check(log, anc) == []
    assert anchor.check(log, tmp_path / "missing.jsonl") == []                             # no anchor file: skipped


def test_check_catches_trailing_lines_removed(tmp_path):
    log, anc = make_log(tmp_path), tmp_path / "anchor.jsonl"
    anchor.record(log, anc, AT)
    log.write_bytes(b"\n".join(lines(log)[:3]) + b"\n")
    assert notifylog.verify(log) == []                                                     # the chain alone cannot tell
    assert anchor.check(log, anc) == ["the log has 3 lines, fewer than the 5 recorded on 2026-12-01T07:00+08:00"]


def test_check_catches_a_full_rewrite(tmp_path):
    log, anc = make_log(tmp_path), tmp_path / "anchor.jsonl"
    anchor.record(log, anc, AT)
    make_log(tmp_path, price_shift=100.0)                                                  # same 5 lines, other content
    assert notifylog.verify(log) == []
    assert anchor.check(log, anc) == ["line 5 of the log no longer has the recorded hash"]


def test_check_with_expect_catches_a_deleted_anchor_file(tmp_path):
    log, anc = make_log(tmp_path), tmp_path / "anchor.jsonl"
    t = anchor.record(log, anc, AT)
    expect = {"count": t["count"], "last_hash": t["last_hash"]}
    log.write_bytes(b"\n".join(lines(log)[:3]) + b"\n")
    anc.unlink()
    assert anchor.check(log, anc, expect=expect) == ["expected: the log has 3 lines, fewer than the 5 recorded"]
    full = make_log(tmp_path, price_shift=100.0)
    assert anchor.check(full, anc, expect=expect) == ["expected: line 5 of the log no longer has the recorded hash"]
    good = make_log(tmp_path, name="good.jsonl")
    assert anchor.check(good, anc, expect=expect) == []


def test_check_reports_log_damage_first(tmp_path):
    log, anc = make_log(tmp_path), tmp_path / "anchor.jsonl"
    anchor.record(log, anc, AT)
    rows = lines(log)
    rows[1] = rows[1].replace(b'"shock"', b'"trend"')
    log.write_bytes(b"\n".join(rows[:3]) + b"\n")                                          # damaged and shorter
    problems = notifylog.verify(log)
    assert problems and anchor.check(log, anc) == problems
    assert anchor.check(log, anc, expect={"count": 9, "last_hash": "0" * 64}) == problems


def test_check_flags_a_malformed_or_decreasing_anchor_file(tmp_path):
    log, anc = make_log(tmp_path), tmp_path / "anchor.jsonl"
    t = notifylog.tail(log)
    good = {"at": AT, "count": 5, "last_hash": t["last_hash"], "last_date": "2026-12-01"}
    lower = {**good, "count": 4, "at": "2026-12-02T07:00+08:00"}
    cases = [
        ([notifylog.canon(good), "{not json"], "anchor line 2: not valid JSON"),
        ([notifylog.canon(good), json.dumps({"at": AT, "count": 5})], "anchor line 2: missing key last_hash"),
        ([notifylog.canon(good), "[1, 2]"], "anchor line 2: not an object"),
        ([notifylog.canon(good), notifylog.canon(lower)], "anchor line 2: count 4 is smaller than the 5 before"),
    ]
    for rows, message in cases:
        anc.write_bytes(("\n".join(rows) + "\n").encode())
        assert anchor.check(log, anc) == [message], rows


def test_empty_log_records_nothing(tmp_path):
    anc = tmp_path / "anchor.jsonl"
    got = anchor.record(tmp_path / "missing.jsonl", anc, AT)
    assert got["count"] == 0 and got["last_hash"] is None
    assert not anc.exists()
    (tmp_path / "empty.jsonl").write_bytes(b"")
    assert anchor.record(tmp_path / "empty.jsonl", anc, AT)["count"] == 0 and not anc.exists()


def test_record_refuses_a_damaged_log(tmp_path):
    log, anc = make_log(tmp_path), tmp_path / "anchor.jsonl"
    log.write_bytes(log.read_bytes() + b"garbage")
    with pytest.raises(notifylog.LogDamaged):
        anchor.record(log, anc, AT)
    assert not anc.exists()


def test_record_refuses_after_a_same_length_rewrite_and_appends_nothing(tmp_path):
    log, anc = make_log(tmp_path), tmp_path / "anchor.jsonl"
    anchor.record(log, anc, AT)
    before = anc.read_bytes()
    make_log(tmp_path, price_shift=100.0)
    with pytest.raises(anchor.AnchorMismatch) as e:
        anchor.record(log, anc, "2026-12-02T07:00+08:00")
    assert e.value.problems == ["line 5 of the log no longer has the recorded hash"]
    assert anc.read_bytes() == before
    assert anchor.check(log, anc) == ["line 5 of the log no longer has the recorded hash"]


def test_record_refuses_after_trailing_lines_were_removed(tmp_path):
    log, anc = make_log(tmp_path), tmp_path / "anchor.jsonl"
    anchor.record(log, anc, AT)
    before = anc.read_bytes()
    log.write_bytes(b"\n".join(lines(log)[:3]) + b"\n")
    with pytest.raises(anchor.AnchorMismatch) as e:
        anchor.record(log, anc, "2026-12-02T07:00+08:00")
    assert e.value.problems == ["the log has 3 lines, fewer than the 5 recorded on 2026-12-01T07:00+08:00"]
    assert anc.read_bytes() == before


def test_check_flags_equal_counts_with_different_hashes(tmp_path):
    log, anc = make_log(tmp_path), tmp_path / "anchor.jsonl"
    t = notifylog.tail(log)
    a = {"at": AT, "count": 5, "last_hash": t["last_hash"], "last_date": "2026-12-01"}
    b = {**a, "at": "2026-12-02T07:00+08:00", "last_hash": "f" * 64}
    anc.write_bytes((notifylog.canon(a) + "\n" + notifylog.canon(b) + "\n").encode())
    assert anchor.check(log, anc) == ["anchor line 2: same count as line 1 but a different hash"]


def test_record_still_appends_after_the_log_grew_and_check_is_clean(tmp_path):
    log, anc = make_log(tmp_path), tmp_path / "anchor.jsonl"
    anchor.record(log, anc, AT)
    notifylog.append(log, entries(2, "2026-12-02"), written_on=WRITTEN)
    got = anchor.record(log, anc, "2026-12-02T07:00+08:00")
    assert got["count"] == 7 and len(anchor_lines(anc)) == 2
    assert anchor.check(log, anc) == []


def test_check_catches_a_longer_rewrite(tmp_path):
    log, anc = make_log(tmp_path), tmp_path / "anchor.jsonl"
    anchor.record(log, anc, AT)
    make_log(tmp_path, n=7, price_shift=100.0)
    assert notifylog.verify(log) == []
    assert anchor.check(log, anc) == ["line 5 of the log no longer has the recorded hash"]
