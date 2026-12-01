import json
import re

from helpers import load, make_db

from twsig import db, extra
from twsig.sources import tpex, twse

TWSE_DAY, TPEX_DAY = "2026-11-20", "2026-11-25"


def _twse_payload():
    """The recorded prices answer with a few non-four-digit rows added to its stock table."""
    p = load("twse_MI_INDEX_20261120.json")
    for t in p["tables"]:
        f = t.get("fields") or []
        if f and "證券代號" in f[0] and "收盤價" in f:
            sample = next(r for r in t["data"] if r[0].strip() == "0050")
            def row(code, name, close):
                r = list(sample)
                r[0], r[1], r[f.index("收盤價")] = code, name, close
                return r
            t["data"] += [row("00646", "元大S&P500", "75.90"), row("00999", "no trade", "--"),
                          row("2330A", "preferred", "1,234.50"),
                          row("030012", "warrant", "1.20"), row("700019", "warrant", "0.50"),
                          row("02001L", "etn", "12.30"), row("2881AB", "two letters", "5.00")]
    return p


def test_twse_parse_extra_keeps_non_four_digit_codes_with_a_close():
    payload = _twse_payload()
    rows = twse.parse_extra(TWSE_DAY, payload)
    assert rows == [(TWSE_DAY, "00646", "元大S&P500", 75.9), (TWSE_DAY, "2330A", "preferred", 1234.5),
                    (TWSE_DAY, "02001L", "etn", 12.3)]               # warrant-like 030012, 700019, 2881AB dropped
    assert all(not re.fullmatch(r"\d{4}", r[1]) for r in rows) and all(r[3] is not None for r in rows)
    assert {r[1] for r in twse.parse_prices(TWSE_DAY, payload)[0]}.isdisjoint({r[1] for r in rows})


def test_twse_parse_extra_checks_the_answer_date():
    try:
        twse.parse_extra("2026-11-23", _twse_payload())
    except twse.NotPublished:
        return
    raise AssertionError("an answer for another day was accepted")


def test_tpex_parse_extra_same_rule():
    payload = load("tpex_quotes.json")
    rows = tpex.parse_extra(TPEX_DAY, payload)
    assert [r[1] for r in rows] == ["006201"]                 # warrant 700019 has no close, four-digit codes go to px
    assert rows[0][0] == TPEX_DAY and rows[0][2] == "元大富櫃50" and rows[0][3] == 28.06
    assert {r[1] for r in tpex.parse_prices(TPEX_DAY, payload)}.isdisjoint({r[1] for r in rows})


def test_keeps_extra_rule():
    for code in ("00646", "006201", "02001L", "2881A", "2330A"):
        assert twse.keeps_extra(code), code
    for code in ("2330", "0050", "030012", "700019", "2881AB", "2881a", "9A", ""):
        assert not twse.keeps_extra(code), code


def test_tpex_parse_extra_drops_a_warrant_with_a_close_and_keeps_etf_and_preferred():
    payload = load("tpex_quotes.json")
    table = payload["tables"][0]
    for code, name in (("700019", "warrant"), ("2881A", "preferred")):
        row = next(list(r) for r in table["data"] if r[0] == "006201")
        row[0], row[1] = code, name
        table["data"].append(row)
    for r in table["data"]:
        if r[0] == "700019":
            r[2] = "0.50"
    assert [r[1] for r in tpex.parse_extra(TPEX_DAY, payload)] == ["006201", "2881A"]


def test_day_inserts_adds_px_extra_after_px_and_keeps_the_done_count(tmp_path):
    inserts = twse.day_inserts("prices", TWSE_DAY, _twse_payload())
    assert [s for s, _ in inserts] == [twse.INSERTS["px"], twse.INSERTS["idx"], twse.INSERTS["px_extra"]]
    tp = tpex.day_inserts("prices", TPEX_DAY, load("tpex_quotes.json"))
    assert [s for s, _ in tp] == [tpex.INSERTS["px"], tpex.INSERTS["px_extra"]]
    for market, ins in (("twse", inserts), ("tpex", tp)):
        con = db.connect(tmp_path / f"{market}.db", market)
        db.save_day(con, "prices", "d", ins, True)
        assert con.execute("select n from done where stage='prices' and key='d'").fetchone()[0] == len(ins[0][1])
        assert con.execute("select count(*) from px_extra").fetchone()[0] == len(ins[-1][1]) > 0
        con.close()


def _extra_db(tmp_path, rows, market="twse", name=None):
    path = make_db(tmp_path, market, name=name)
    con = db.connect(path, market)
    con.executemany("INSERT INTO px_extra VALUES(?,?,?,?)", rows)
    con.commit()
    con.close()
    return path


def test_extra_closes_latest_within_ten_days(tmp_path):
    path = _extra_db(tmp_path, [("2026-11-20", "00646", "元大S&P500", 75.0), ("2026-11-27", "00646", "元大S&P500", 75.9)])
    assert extra.closes(["00646", "nope"], "2026-11-28", [path]) == {
        "00646": {"close": 75.9, "date": "2026-11-27", "name": "元大S&P500"}}
    assert extra.closes(["00646"], "2026-12-20", [path]) == {}
    assert extra.closes(["00646"], "2026-12-07", [path])["00646"]["date"] == "2026-11-27"   # exactly 10 days back
    assert extra.closes(["00646"], "2026-12-08", [path]) == {}
    assert extra.closes(["00646"], "2026-11-26", [path])["00646"]["date"] == "2026-11-20"   # nothing after `date`


def test_extra_closes_takes_the_newest_across_databases_and_skips_missing_ones(tmp_path):
    a = _extra_db(tmp_path, [("2026-11-25", "00999", "x", 10.0)], "twse")
    b = _extra_db(tmp_path, [("2026-11-26", "00999", "x", 11.0)], "tpex")
    got = extra.closes(["00999"], "2026-11-28", [a, tmp_path / "missing.db", b])
    assert got == {"00999": {"close": 11.0, "date": "2026-11-26", "name": "x"}}
    bare = make_db(tmp_path, "twse", name="old.db")
    import sqlite3
    c = sqlite3.connect(tmp_path / "plain.db")
    c.close()
    assert extra.closes(["00999"], "2026-11-28", [tmp_path / "plain.db", bare]) == {}


def test_extra_closes_raises_on_a_locked_database_but_skips_a_missing_table(tmp_path, monkeypatch):
    import sqlite3

    import pytest
    class Locked:
        def execute(self, *a):
            raise sqlite3.OperationalError("database is locked")
        def close(self):
            pass
    path = _extra_db(tmp_path, [("2026-11-26", "00999", "x", 11.0)])
    real = sqlite3.connect
    monkeypatch.setattr(sqlite3, "connect", lambda *a, **k: Locked())
    with pytest.raises(sqlite3.OperationalError, match="locked"):
        extra.closes(["00999"], "2026-11-28", [path])
    monkeypatch.setattr(sqlite3, "connect", real)
    bad = tmp_path / "bad.db"
    bad.write_bytes(b"this is not a database file" * 100)
    with pytest.raises(sqlite3.DatabaseError):
        extra.closes(["00999"], "2026-11-28", [bad])
