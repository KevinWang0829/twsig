import json
import sqlite3
import subprocess

import pytest
import sys

from helpers import load, make_db

from twsig import calendar, db, update
from twsig.sources import holidays

from test_update import setup as update_setup

HOLIDAY_URL_PART = "holidaySchedule"


def test_next_session_skips_weekends():
    assert calendar.next_session("2026-11-27", set()) == "2026-11-30"          # Friday -> Monday
    assert calendar.next_session("2026-11-28", set()) == "2026-11-30"          # Saturday -> Monday
    assert calendar.next_session("2026-11-25", set()) == "2026-11-26"


def test_session_on_or_after_keeps_an_open_day_and_skips_weekends_and_closed_days():
    assert calendar.session_on_or_after("2026-11-27", set()) == "2026-11-27"         # Friday: itself
    assert calendar.session_on_or_after("2026-11-28", set()) == "2026-11-30"         # Saturday -> Monday
    assert calendar.session_on_or_after("2026-11-29", set()) == "2026-11-30"
    assert calendar.session_on_or_after("2026-02-27", {"2026-02-27"}) == "2026-03-02"


def test_next_session_skips_closed_days():
    assert calendar.next_session("2026-02-26", {"2026-02-27"}) == "2026-03-02"  # Thursday, Friday closed, month end
    assert calendar.next_session("2026-11-24", {"2026-11-25", "2026-11-26"}) == "2026-11-27"


def test_closed_days_missing_database_or_table_is_empty(tmp_path):
    assert calendar.closed_days(tmp_path / "nope.db") == set()
    assert not (tmp_path / "nope.db").exists()                                  # reading never creates the file
    bare = tmp_path / "bare.db"
    sqlite3.connect(bare).close()
    assert calendar.closed_days(bare) == set()


def test_closed_days_reads_the_holiday_table(tmp_path):
    path = make_db(tmp_path)
    con = db.connect(path, "twse")
    con.executemany("INSERT INTO holiday VALUES(?,?)", [("2027-01-01", "a"), ("2027-02-04", "b")])
    con.commit()
    con.close()
    assert calendar.closed_days(path) == {"2027-01-01", "2027-02-04"}


def test_calendar_and_extra_import_only_the_standard_library():
    code = ("import sys, twsig.calendar, twsig.extra;"
            "bad = [m for m in ('pandas', 'numpy') if m in sys.modules];"
            "print(bad)")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout
    assert out.strip() == "[]"


def test_parse_holidays_from_the_real_sample():
    payload = load("twse_holidays_2027.json")
    rows = holidays.parse(payload)
    assert ("2027-01-01", "中華民國開國紀念日") in rows
    assert ("2027-02-11", "農曆春節後開始交易日") not in [(d, n) for d, n in rows]
    assert all(d.startswith("2027-") and len(d) == 10 for d, _ in rows)
    assert not any("開始交易" in n or "最後交易" in n for _, n in rows)
    dates = {d for d, _ in rows}
    assert {"2027-02-01", "2027-02-11", "2027-01-04"}.isdisjoint(dates)         # last/first trading days
    assert {"2027-02-02", "2027-02-03", "2027-02-04", "2027-02-10", "2027-10-11"} <= dates
    assert holidays.year(payload) == 2027


def test_parse_holidays_rejects_a_date_outside_the_answer_year():
    payload = load("twse_holidays_2027.json")
    payload["data"][0][0] = "2026-12-31"
    try:
        holidays.parse(payload)
    except ValueError:
        return
    raise AssertionError("a row outside the answer's year was accepted")


def _as_year(year):
    text = json.dumps(load("twse_holidays_2027.json"), ensure_ascii=False)
    return text.replace("2027", str(year))


def test_update_stores_next_years_schedule_once(tmp_path):
    dbp, con, fake, fetcher = update_setup(tmp_path, {HOLIDAY_URL_PART: _as_year(2027)})
    out = update.run(dbp, fetcher=fetcher, today="2026-11-26")
    assert out["holidays"] == 1 and db.is_done(con, "holiday", "hol-2027")
    assert calendar.closed_days(dbp) >= {"2027-01-01", "2027-02-04"}
    assert con.execute("select count(*) from holiday where date not like '2027-%'").fetchone()[0] == 0
    n = fake.count(HOLIDAY_URL_PART)
    out = update.run(dbp, fetcher=fetcher, today="2026-11-27")
    assert fake.count(HOLIDAY_URL_PART) == n and out["holidays"] == 0           # next year is final: no refetch


def test_update_refetches_the_current_year(tmp_path):
    dbp, con, fake, fetcher = update_setup(tmp_path, {HOLIDAY_URL_PART: _as_year(2027)})
    update.run(dbp, fetcher=fetcher, today="2027-01-10")
    assert not db.is_done(con, "holiday", "hol-2027")                           # the current year stays open
    n = fake.count(HOLIDAY_URL_PART)
    update.run(dbp, fetcher=fetcher, today="2027-01-11")
    assert fake.count(HOLIDAY_URL_PART) == n + 1
    assert con.execute("select count(*) from holiday").fetchone()[0] > 0


def test_update_an_answer_that_is_not_ok_stores_nothing_and_is_no_error(tmp_path):
    dbp, con, fake, fetcher = update_setup(tmp_path, {HOLIDAY_URL_PART: json.dumps({"stat": "很抱歉，查詢無資料"}, ensure_ascii=False)})
    out = update.run(dbp, fetcher=fetcher, today="2026-11-26")
    assert out["holidays"] == 0 and con.execute("select count(*) from holiday").fetchone()[0] == 0
    assert con.execute("select count(*) from done where stage='holiday'").fetchone()[0] == 0


def test_update_does_not_fetch_holidays_for_the_otc_database(tmp_path):
    from test_tpex import setup as tpex_setup
    dbp, con, fake, fetcher = tpex_setup(tmp_path)
    update.run(dbp, fetcher=fetcher, today="2026-11-27")
    assert fake.count(HOLIDAY_URL_PART) == 0


class _LockedConnection:
    def execute(self, *a):
        raise sqlite3.OperationalError("database is locked")

    def close(self):
        pass


def test_closed_days_raises_on_a_locked_database(tmp_path, monkeypatch):
    path = make_db(tmp_path)
    monkeypatch.setattr(sqlite3, "connect", lambda *a, **k: _LockedConnection())
    with pytest.raises(sqlite3.OperationalError, match="locked"):
        calendar.closed_days(path)


def test_closed_days_raises_on_a_file_that_is_not_a_database(tmp_path):
    bad = tmp_path / "bad.db"
    bad.write_bytes(b"this is not a database file" * 100)
    with pytest.raises(sqlite3.DatabaseError):
        calendar.closed_days(bad)


def test_holiday_outage_does_not_fail_the_run(tmp_path, caplog):
    class Down:
        def __call__(self, url):
            raise OSError("down")
    dbp, con, fake, fetcher = update_setup(tmp_path, {HOLIDAY_URL_PART: Down()})
    fetcher.sleep = lambda s: None
    with caplog.at_level("WARNING", logger="twsig.update"):
        out = update.run(dbp, fetcher=fetcher, today="2026-11-23")
    assert out["holidays"] == 0 and db.is_done(con, "prices", "2026-11-20")
    assert db.complete_through(con) == "2026-11-20"
    assert con.execute("select count(*) from holiday").fetchone()[0] == 0
    assert con.execute("select count(*) from done where stage='holiday'").fetchone()[0] == 0
    assert len([r for r in caplog.records if "holidays" in r.getMessage()]) == 1


def test_unparseable_holiday_answer_does_not_fail_the_run(tmp_path, caplog):
    bad = load("twse_holidays_2027.json")
    bad["fields"] = ["x", "y", "z"]
    dbp, con, fake, fetcher = update_setup(tmp_path, {HOLIDAY_URL_PART: json.dumps(bad, ensure_ascii=False)})
    with caplog.at_level("WARNING", logger="twsig.update"):
        out = update.run(dbp, fetcher=fetcher, today="2026-11-23")
    assert out["holidays"] == 0 and db.is_done(con, "prices", "2026-11-20")
    assert db.complete_through(con) == "2026-11-20"
    assert con.execute("select count(*) from holiday").fetchone()[0] == 0
    assert con.execute("select count(*) from done where stage='holiday'").fetchone()[0] == 0
    assert len([r for r in caplog.records if "holidays" in r.getMessage()]) == 1
