import sqlite3

import pytest
from helpers import FakeTransport, load

from twsig import db, update
from twsig.sources import twse
from twsig.fetch import Fetcher

import datetime
import json


def setup(tmp_path, extra=None):
    dbp = tmp_path / "t.db"
    con = db.connect(dbp, "twse")
    con.executemany("INSERT INTO tdays VALUES(?)", [("2026-11-20",), ("2026-11-23",)])
    con.commit()
    nodata = json.dumps(load("twse_nodata.json"), ensure_ascii=False)
    dump = lambda n: json.dumps(load(n), ensure_ascii=False)
    routes = {
        "MI_INDEX?date=20261120": dump("twse_MI_INDEX_20261120.json"),
        "MI_MARGN?date=20261120": dump("twse_MI_MARGN_20261120.json"),
        "TWTB4U?date=20261120": dump("twse_TWTB4U_20261120.json"),
        "20261123": nodata,
        "holidaySchedule": json.dumps(load("twse_holidays_2027.json"), ensure_ascii=False),
        "TWT49U": nodata, "announcement": nodata, "TWTAUU": nodata, "TWTB8U": nodata,
        "TaiwanStockPrice": json.dumps({"status": 200, "msg": "success", "data": []}),
        "TaiwanStockMonthRevenue": json.dumps({"status": 200, "msg": "success", "data": []}),
        "t187ap05_L": "[]", "TaiwanStockInfo": json.dumps(load("finmind_stock_info.json")),
        "TaiwanStockDelisting": json.dumps(load("finmind_delisting.json")),
    }
    routes.update(extra or {})
    fake = FakeTransport(routes)
    return dbp, con, fake, Fetcher(0, transport=fake, sleep=lambda s: None)


def test_recent_empty_day_is_not_marked(tmp_path):      # Review Focus 1
    dbp, con, fake, fetcher = setup(tmp_path)
    update.run(dbp, fetcher=fetcher, today="2026-11-23")
    assert db.is_done(con, "prices", "2026-11-20")
    assert not db.is_done(con, "prices", "2026-11-23")
    assert con.execute("select count(*) from px where date='2026-11-20'").fetchone()[0] > 0


def test_old_empty_day_is_marked(tmp_path):
    dbp, con, fake, fetcher = setup(tmp_path)
    update.run(dbp, fetcher=fetcher, today="2026-12-15")   # 2026-11-23 is now more than 7 calendar days old
    assert db.is_done(con, "prices", "2026-11-23")
    assert con.execute("select n from done where stage='prices' and key='2026-11-23'").fetchone()[0] == 0


def test_rerun_fetches_nothing_new(tmp_path):
    dbp, con, fake, fetcher = setup(tmp_path)
    update.run(dbp, fetcher=fetcher, today="2026-12-15")
    n = fake.count("MI_INDEX")
    out = update.run(dbp, fetcher=fetcher, today="2026-12-15")
    assert fake.count("MI_INDEX") == n and out["prices"] == 0 and out["margin"] == 0


def test_interrupted_day_leaves_no_rows(tmp_path):      # Review Focus 3
    dbp, con, fake, fetcher = setup(tmp_path)
    fake.routes["MI_MARGN?date=20261120"] = KeyboardInterrupt()
    with pytest.raises(KeyboardInterrupt):
        update.run(dbp, fetcher=fetcher, today="2026-12-15")
    assert con.execute("select count(*) from margin where date='2026-11-20'").fetchone()[0] == 0
    assert not db.is_done(con, "margin", "2026-11-20")


def test_unexpected_status_raises_and_stores_nothing(tmp_path):
    dbp, con, fake, fetcher = setup(tmp_path, {"MI_INDEX?date=20261120": json.dumps({"stat": "系統忙碌中"})})
    with pytest.raises(ValueError):
        update.run(dbp, fetcher=fetcher, today="2026-12-15")
    assert not db.is_done(con, "prices", "2026-11-20")
    assert con.execute("select count(*) from px").fetchone()[0] == 0


def test_stage_start_dates_and_end(tmp_path):
    dbp, con, fake, fetcher = setup(tmp_path, {"20100630": json.dumps(load("twse_nodata.json"))})
    con.execute("INSERT INTO tdays VALUES('2010-06-30')")
    con.commit()
    update.run(dbp, end="2026-11-20", fetcher=fetcher, today="2026-12-15")
    assert db.is_done(con, "prices", "2010-06-30") and db.is_done(con, "margin", "2010-06-30")
    assert not db.is_done(con, "daytrade", "2010-06-30")     # daytrade starts 2014-01-06
    assert not db.is_done(con, "prices", "2026-11-23")        # after --end


def test_actions_open_periods_not_marked(tmp_path):
    dbp, con, fake, fetcher = setup(tmp_path)
    out = update.run(dbp, fetcher=fetcher, today="2026-11-26")
    assert db.is_done(con, "actions", "exr-202610") and db.is_done(con, "actions", "red-2025")
    assert not db.is_done(con, "actions", "exr-202611")
    assert not db.is_done(con, "actions", "red-2026") and not db.is_done(con, "actions", "par-2026")
    n = fake.count("TWT49U")
    out2 = update.run(dbp, fetcher=fetcher, today="2026-11-26")
    assert fake.count("TWT49U") == n + 1 and out2["actions"] == 0   # only the open month is refetched
    assert out["actions"] == 250 + 20 * 2          # months 2006-01..2026-10, years 2006..2025 x 2


def test_actions_period_closes_after_a_week(tmp_path):
    dbp, con, fake, fetcher = setup(tmp_path)
    update.run(dbp, fetcher=fetcher, today="2026-12-07")
    assert not db.is_done(con, "actions", "exr-202611")      # 7 days after 11-30 is not "more than 7"
    update.run(dbp, fetcher=fetcher, today="2026-12-08")
    assert db.is_done(con, "actions", "exr-202611")


def flaky(tmp_path, answers):
    """A fetcher whose MI_INDEX answers come from `answers`, in order; returns (dbp, con, fetcher, sleeps, calls)."""
    dbp, con, fake, _ = setup(tmp_path)
    sleeps, calls = [], []
    base = fake.routes

    def transport(url):
        if "MI_INDEX?date=20261120" in url:
            calls.append(url)
            return answers[min(len(calls), len(answers)) - 1]
        return fake(url)
    return dbp, con, Fetcher(0, transport=transport, sleep=sleeps.append), sleeps, calls


def test_unexpected_status_is_retried(tmp_path):
    busy = json.dumps({"stat": "系統忙碌中"})
    good = json.dumps(load("twse_MI_INDEX_20261120.json"), ensure_ascii=False)
    dbp, con, fetcher, sleeps, calls = flaky(tmp_path, [busy, busy, good])
    update.run(dbp, fetcher=fetcher, today="2026-12-15")
    assert len(calls) == 3 and db.is_done(con, "prices", "2026-11-20")
    assert sleeps.count(40) == 1 and sleeps.count(80) == 1          # backoff 20 * 2**fails


def test_unexpected_status_raises_after_five_attempts(tmp_path):
    busy = json.dumps({"stat": "系統忙碌中"})
    dbp, con, fetcher, sleeps, calls = flaky(tmp_path, [busy])
    with pytest.raises(ValueError):
        update.run(dbp, fetcher=fetcher, today="2026-12-15")
    assert len(calls) == 5 and not db.is_done(con, "prices", "2026-11-20")


def test_today_is_stored_but_not_marked(tmp_path):
    dbp, con, fake, fetcher = setup(tmp_path)
    update.run(dbp, fetcher=fetcher, today="2026-11-20")
    assert con.execute("select count(*) from px where date='2026-11-20'").fetchone()[0] > 0
    assert not db.is_done(con, "prices", "2026-11-20") and not db.is_done(con, "margin", "2026-11-20")
    update.run(dbp, fetcher=fetcher, today="2026-11-21")
    assert db.is_done(con, "prices", "2026-11-20") and db.is_done(con, "margin", "2026-11-20") and db.is_done(con, "daytrade", "2026-11-20")


PARTIAL = json.dumps(load("twse_TWTB4U_partial.json"), ensure_ascii=False)


def test_partial_payload_is_not_published():
    with pytest.raises(twse.NotPublished):
        twse.parse_daytrade("2026-11-26", load("twse_TWTB4U_partial.json"))
    assert issubclass(twse.NotPublished, ValueError)


def test_partial_payload_recent_day_is_skipped(tmp_path):
    dbp, con, fake, fetcher = setup(tmp_path, {"TWTB4U?date=20261120": PARTIAL})
    update.run(dbp, fetcher=fetcher, today="2026-11-23")
    assert con.execute("select count(*) from dt").fetchone()[0] == 0
    assert not db.is_done(con, "daytrade", "2026-11-20") and db.is_done(con, "prices", "2026-11-20")


def test_partial_payload_old_day_raises(tmp_path):
    dbp, con, fake, fetcher = setup(tmp_path, {"TWTB4U?date=20261120": PARTIAL})
    with pytest.raises(twse.NotPublished):
        update.run(dbp, fetcher=fetcher, today="2026-12-15")
    assert not db.is_done(con, "daytrade", "2026-11-20")


def _messages(caplog):
    return [r.getMessage() for r in caplog.records if r.name == "twsig.update"]


def test_logs_stage_start_and_progress(tmp_path, caplog, monkeypatch):
    dbp, con, fake, fetcher = setup(tmp_path)
    monkeypatch.setattr(update, "PROGRESS_EVERY", 1)
    with caplog.at_level("INFO", logger="twsig.update"):
        update.run(dbp, fetcher=fetcher, today="2026-12-15")
    msgs = _messages(caplog)
    assert any("prices" in m and "2 days pending" in m for m in msgs)
    assert any("prices" in m and "last 2026-11-23 (0 rows), 1 remaining" in m for m in msgs)   # newest first
    assert any("actions" in m and "pending" in m for m in msgs)


def test_progress_every_100_days_by_default(tmp_path, caplog):
    assert update.PROGRESS_EVERY == 100
    dbp, con, fake, fetcher = setup(tmp_path)
    with caplog.at_level("INFO", logger="twsig.update"):
        update.run(dbp, fetcher=fetcher, today="2026-12-15")
    assert not any("remaining" in m for m in _messages(caplog))   # only 2 days: no progress line


def test_logs_unexpected_status_retries(tmp_path, caplog):
    dbp, con, fake, fetcher = setup(tmp_path, {"MI_INDEX?date=20261120": json.dumps({"stat": "系統忙碌中"})})
    with caplog.at_level("WARNING", logger="twsig.update"), pytest.raises(ValueError):
        update.run(dbp, fetcher=fetcher, today="2026-12-15")
    warn = [m for m in _messages(caplog) if "系統忙碌中" in m]
    assert len(warn) == update.PAYLOAD_ATTEMPTS - 1


# --- F1: a wrong-day or empty OK answer is never marked -----------------------------------
WRONG_DAY = {"MI_INDEX?date=20261123": json.dumps(load("twse_MI_INDEX_20261120.json"), ensure_ascii=False)}


def _index_only():
    p = load("twse_MI_INDEX_20261120.json")
    p["tables"] = [t for t in p["tables"] if (t.get("fields") or [""])[0] != "證券代號"]
    return {"MI_INDEX?date=20261120": json.dumps(p, ensure_ascii=False)}


def test_wrong_day_answer_recent_is_skipped(tmp_path):
    dbp, con, fake, fetcher = setup(tmp_path, WRONG_DAY)
    update.run(dbp, fetcher=fetcher, today="2026-11-24")
    assert not db.is_done(con, "prices", "2026-11-23")
    assert con.execute("select count(*) from px where date='2026-11-23'").fetchone()[0] == 0
    assert db.is_done(con, "prices", "2026-11-20")


def test_wrong_day_answer_old_raises(tmp_path):
    dbp, con, fake, fetcher = setup(tmp_path, WRONG_DAY)
    with pytest.raises(twse.NotPublished):
        update.run(dbp, fetcher=fetcher, today="2026-12-15")
    assert not db.is_done(con, "prices", "2026-11-23")
    assert con.execute("select count(*) from px where date='2026-11-23'").fetchone()[0] == 0


def test_ok_answer_without_stock_table_recent_is_skipped(tmp_path):
    dbp, con, fake, fetcher = setup(tmp_path, _index_only())
    update.run(dbp, fetcher=fetcher, today="2026-11-23")
    assert not db.is_done(con, "prices", "2026-11-20")
    assert con.execute("select count(*) from idx").fetchone()[0] == 0


def test_ok_answer_without_stock_table_old_raises(tmp_path):
    dbp, con, fake, fetcher = setup(tmp_path, _index_only())
    with pytest.raises(twse.NotPublished):
        update.run(dbp, fetcher=fetcher, today="2026-12-15")
    assert not db.is_done(con, "prices", "2026-11-20")


# --- F2: skipped days and open periods are logged ------------------------------------------
def _records(caplog, level):
    return [r.getMessage() for r in caplog.records if r.name == "twsig.update" and r.levelname == level]


def test_skipped_no_data_day_is_logged(tmp_path, caplog):
    dbp, con, fake, fetcher = setup(tmp_path)
    with caplog.at_level("INFO", logger="twsig.update"):
        update.run(dbp, fetcher=fetcher, today="2026-11-24")
    warn = _records(caplog, "WARNING")
    for stage in ("prices", "margin", "daytrade"):
        assert any(stage in m and "2026-11-23" in m and "no data" in m for m in warn), warn
    assert not any("2026-11-20" in m for m in warn)


def test_skipped_not_published_day_is_logged(tmp_path, caplog):
    dbp, con, fake, fetcher = setup(tmp_path, WRONG_DAY)
    with caplog.at_level("INFO", logger="twsig.update"):
        update.run(dbp, fetcher=fetcher, today="2026-11-24")
    warn = _records(caplog, "WARNING")
    assert any("prices" in m and "2026-11-23" in m and "'20261120'" in m for m in warn), warn


def test_open_action_periods_are_logged(tmp_path, caplog):
    dbp, con, fake, fetcher = setup(tmp_path)
    with caplog.at_level("INFO", logger="twsig.update"):
        update.run(dbp, fetcher=fetcher, today="2026-11-26")
    info = [m for m in _records(caplog, "INFO") if "not marked" in m]
    assert sorted(m.split()[1] for m in info) == ["exr-202611", "par-2026", "red-2026"], info


# --- F12: "today" is the date in Taipei, not the machine's local date ----------------------
def test_today_is_the_taipei_date():
    utc = datetime.timezone.utc
    assert update.taipei_today(datetime.datetime(2026, 11, 25, 15, 59, tzinfo=utc)) == "2026-11-25"
    assert update.taipei_today(datetime.datetime(2026, 11, 25, 16, 0, tzinfo=utc)) == "2026-11-26"   # UTC+8
    ny = datetime.timezone(datetime.timedelta(hours=-5))
    assert update.taipei_today(datetime.datetime(2026, 11, 25, 20, 0, tzinfo=ny)) == "2026-11-26"


def test_run_defaults_to_the_taipei_date(tmp_path, monkeypatch):
    dbp, con, fake, fetcher = setup(tmp_path)
    monkeypatch.setattr(update, "taipei_today", lambda now=None: "2026-11-20")
    update.run(dbp, fetcher=fetcher)
    assert con.execute("select count(*) from px where date='2026-11-20'").fetchone()[0] > 0
    assert not db.is_done(con, "prices", "2026-11-20")         # 2026-11-20 is "today": stored, not marked
    assert not any("20261123" in u for u in fake.calls)         # end defaults to today too


# --- complete_through --------------------------------------------------------------------

def _mark(con, stage, days):
    con.executemany("INSERT OR REPLACE INTO done VALUES(?,?,1)", [(stage, d) for d in days])
    con.commit()


def _days_db(tmp_path, market="twse", tdays=()):
    con = db.connect(tmp_path / "c.db", market)
    con.executemany("INSERT INTO tdays VALUES(?)", [(d,) for d in tdays])
    con.commit()
    return con


def test_contiguous_through_stops_at_first_gap(tmp_path):
    d = ["2013-01-02", "2013-01-03", "2013-01-04", "2013-01-07", "2013-01-08"]
    con = _days_db(tmp_path, tdays=d)
    _mark(con, "prices", d)
    _mark(con, "margin", d[:3])
    assert update.contiguous_through(con, "twse") == d[2]


def test_contiguous_through_never_passes_the_last_price_mark(tmp_path):
    d = ["2013-01-02", "2013-01-03", "2013-01-04"]
    con = _days_db(tmp_path, tdays=d)
    _mark(con, "prices", d[:2])
    _mark(con, "margin", d)
    assert update.contiguous_through(con, "twse") == d[1]


def test_contiguous_through_is_none_without_marks(tmp_path):
    con = _days_db(tmp_path, tdays=["2013-01-02"])
    assert update.contiguous_through(con, "twse") is None


def test_daytrade_not_required_before_its_first_day(tmp_path):
    d = ["2013-12-30", "2013-12-31"]
    con = _days_db(tmp_path, tdays=d)
    _mark(con, "prices", d)
    _mark(con, "margin", d)
    assert update.contiguous_through(con, "twse") == "2013-12-31"
    d2 = ["2014-01-03", "2014-01-06", "2014-01-07"]
    con.executemany("INSERT INTO tdays VALUES(?)", [(x,) for x in d2])
    _mark(con, "prices", d2)
    _mark(con, "margin", d2)
    _mark(con, "daytrade", ["2014-01-07"])        # 2014-01-06 (its first day) has no daytrade mark
    assert update.contiguous_through(con, "twse") == "2014-01-03"


def test_contiguous_through_ignores_days_before_a_markets_first_day(tmp_path):
    d = ["2006-06-01", "2007-01-02", "2007-01-03"]      # tpex data start 2007-01-02
    con = _days_db(tmp_path, market="tpex", tdays=d)
    _mark(con, "prices", d[1:])
    _mark(con, "margin", d[1:])
    assert update.contiguous_through(con, "tpex") == "2007-01-03"


def test_run_writes_complete_through_only_on_success(tmp_path):
    dbp, con, fake, fetcher = setup(tmp_path)
    assert db.complete_through(con) is None
    update.run(dbp, fetcher=fetcher, today="2026-12-15")
    assert db.complete_through(con) == "2026-11-23"
    # a later failing run leaves the older value in place (set strictly earlier than any run could write)
    con.execute("UPDATE meta SET value='2026-11-19' WHERE key='complete_through'")
    con.execute("DELETE FROM done WHERE stage='margin'")
    con.commit()
    fake.routes["MI_MARGN?date=20261120"] = KeyboardInterrupt()
    with pytest.raises(KeyboardInterrupt):
        update.run(dbp, fetcher=fetcher, today="2026-12-15")
    assert db.complete_through(con) == "2026-11-19"


def test_failed_first_run_writes_no_key(tmp_path):
    dbp, con, fake, fetcher = setup(tmp_path)
    fake.routes["MI_MARGN?date=20261120"] = KeyboardInterrupt()
    with pytest.raises(KeyboardInterrupt):
        update.run(dbp, fetcher=fetcher, today="2026-12-15")
    assert db.complete_through(con) is None


def test_a_day_done_with_no_rows_does_not_stop_contiguous_through(tmp_path):
    d = ["2013-01-02", "2013-01-03", "2013-01-04"]
    con = _days_db(tmp_path, tdays=d)
    _mark(con, "prices", d)
    _mark(con, "margin", d)
    con.execute("UPDATE done SET n=0 WHERE stage='prices' AND key=?", (d[1],))
    con.commit()
    assert update.contiguous_through(con, "twse") == d[2]
