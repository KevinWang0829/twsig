import sqlite3

import pytest

from twsig import db


def test_connect_creates_schema_and_market(tmp_path):
    con = db.connect(tmp_path / "a.db", "twse")
    names = {r[0] for r in con.execute("select name from sqlite_master where type='table'")}
    assert {"px", "idx", "margin", "margin_mkt", "inst", "dt", "actions", "rev", "info", "done", "tdays", "meta"} <= names
    assert db.market(con) == "twse"


def test_market_mismatch(tmp_path):
    db.connect(tmp_path / "a.db", "twse").close()
    with pytest.raises(ValueError):
        db.connect(tmp_path / "a.db", "tpex")


def test_invalid_market(tmp_path):
    with pytest.raises(ValueError):
        db.connect(tmp_path / "a.db", "nyse")


def test_reconnect_keeps_data(tmp_path):
    con = db.connect(tmp_path / "a.db", "twse")
    db.save_day(con, "daytrade", "d1", [("INSERT OR REPLACE INTO dt VALUES(?,?,?)", [("d1", "2327", 1)])], mark=True)
    con.close()
    con = db.connect(tmp_path / "a.db", "twse")
    assert con.execute("select count(*) from dt").fetchone()[0] == 1
    assert db.is_done(con, "daytrade", "d1")


def test_save_day_marks_with_first_row_count(tmp_path):
    con = db.connect(tmp_path / "a.db", "twse")
    ins = [("INSERT OR REPLACE INTO dt VALUES(?,?,?)", [("d", "1101", 1), ("d", "2330", 2)])]
    db.save_day(con, "daytrade", "d", ins, mark=True)
    assert con.execute("select n from done where stage='daytrade' and key='d'").fetchone()[0] == 2


def test_save_day_without_mark(tmp_path):
    con = db.connect(tmp_path / "a.db", "twse")
    db.save_day(con, "s", "k", [("INSERT OR REPLACE INTO dt VALUES(?,?,?)", [("d", "1101", 1)])], mark=False)
    assert con.execute("select count(*) from dt").fetchone()[0] == 1
    assert not db.is_done(con, "s", "k")


def test_save_day_is_atomic(tmp_path):
    con = db.connect(tmp_path / "a.db", "twse")
    bad = [("INSERT OR REPLACE INTO dt VALUES(?,?,?)", [("2026-11-20", "2327", 1)]),
           ("INSERT OR REPLACE INTO nosuch VALUES(?)", [(1,)])]
    with pytest.raises(sqlite3.Error):
        db.save_day(con, "daytrade", "2026-11-20", bad, mark=True)
    assert con.execute("select count(*) from dt").fetchone()[0] == 0
    assert not db.is_done(con, "daytrade", "2026-11-20")


def test_save_day_rolls_back_on_keyboard_interrupt(tmp_path):
    con = db.connect(tmp_path / "a.db", "twse")

    def rows():
        yield ("2026-11-20", "2327", 1)
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        db.save_day(con, "daytrade", "k", [("INSERT OR REPLACE INTO dt VALUES(?,?,?)", rows())], mark=True)
    assert con.execute("select count(*) from dt").fetchone()[0] == 0
    assert not con.in_transaction
    assert not db.is_done(con, "daytrade", "k")
