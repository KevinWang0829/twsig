import json

from helpers import FakeTransport, load, make_db

from twsig import db
from twsig.sources import info


def test_parse_info_keeps_one_row_per_ordinary_stock_with_the_first_industry():
    rows = info.parse_info(load("finmind_stock_info.json"))
    assert rows == [("2327", "國巨*", "twse", "電子工業"),
                    ("3629", "地心引力", "tpex", "光電業"),
                    ("3086", "華義*", "tpex", "文化創意業")]          # emerging and ETF rows dropped


def test_parse_delisting():
    assert info.parse_delisting(load("finmind_delisting.json")) == [
        ("1204", "津津", "2005-10-04"), ("1230", "聯成食品", "2001-11-01"), ("1408", "中興紡織", "2006-06-26")]


def _px(code, date="2026-11-20"):
    return (date, code, 1.0, 1.0, 1.0, 1.0, 1, 1, "", 0.0)


def test_store_keeps_only_this_markets_codes_and_px_delisted(tmp_path):
    dbp = make_db(tmp_path, market="tpex", px=[_px("1204"), _px("3086")])
    con = db.connect(dbp, "tpex")
    n = info.store(con, info.parse_info(load("finmind_stock_info.json")),
                   info.parse_delisting(load("finmind_delisting.json")), "2026-11")
    assert dict((c, (m, d)) for c, m, d in con.execute("select code, market, delisted from info")) == {
        "3629": ("tpex", None), "3086": ("tpex", None), "1204": ("delisted", "2005-10-04")}
    assert n == 3 and db.is_done(con, "info", "2026-11")


def test_store_updates_rows_and_never_clears_delisted(tmp_path):
    dbp = make_db(tmp_path, market="twse", px=[_px("1204")])
    con = db.connect(dbp, "twse")
    con.executemany("INSERT INTO info VALUES(?,?,?,?,?)", [
        ("2327", "old", "twse", "old", "2020-01-01"), ("1204", "津津", "delisted", None, "2004-01-01"),
        ("9999", "keep", "twse", None, None)])
    con.commit()
    info.store(con, info.parse_info(load("finmind_stock_info.json")), info.parse_delisting(load("finmind_delisting.json")), "2026-11")
    got = {c: r for c, *r in con.execute("select * from info")}
    assert got["2327"] == ["國巨*", "twse", "電子工業", "2020-01-01"]          # updated, delisted kept
    assert got["1204"][-1] == "2004-01-01"                                  # an existing date is not replaced
    assert "9999" in got                                                    # nothing is deleted
