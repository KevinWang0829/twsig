import json
import re

import pytest
from helpers import FakeTransport, load

from twsig import db, update
from twsig.fetch import Fetcher
from twsig.sources import tpex, twse

DAY = "2026-11-25"
EXDAY, EXCODE = "2020-06-30", "3211"


# ---- parsers ---------------------------------------------------------------------------------

def test_split_change():                                  # Review Focus 4
    assert tpex.split_change("+0.50") == ("+", 0.5)
    assert tpex.split_change("-1.20") == ("-", 1.2)
    assert tpex.split_change("0.00") == ("", 0.0)
    for s in ("除息", "除權", "除權息", "---", ""):
        assert tpex.split_change(s) == ("X", None)
    assert tpex.split_change("-29.00 ") == ("-", 29.0)     # dailyQuotes pads with a space
    assert tpex.split_change("+ 1.85 ") == ("+", 1.85)     # dailyQuotesHis puts a space after the sign
    assert tpex.split_change("+ 0.00 ") == ("", 0.0)       # His prints flat as "+ 0.00"
    assert tpex.split_change("除息 ") == ("X", None) and tpex.split_change("--- ") == ("X", None)


def test_prices_keeps_only_four_digit_codes():
    rows = tpex.parse_prices(DAY, load("tpex_quotes.json"))
    assert {r[1] for r in rows} == {"6488", "8069", "3105"}           # ETF 006201 and warrant 700019 dropped
    r = next(r for r in rows if r[1] == "6488")
    assert r == (DAY, "6488", 479.0, 510.0, 455.5, 477.0, 8856779, 4251498391, "-", 29.0)


def test_exdividend_day_is_x():
    rows = tpex.parse_prices(EXDAY, load("tpex_quotes_exday.json"))
    r = next(r for r in rows if r[1] == EXCODE)
    assert r[8] == "X" and r[9] is None
    assert r[2:8] == (76.0, 76.5, 75.4, 76.2, 3712721, 282215855)
    assert next(r for r in rows if r[1] == "6570")[8:] == ("X", None)                  # 除權息
    assert next(r for r in rows if r[1] == "3105")[8:] == ("+", 8.0)


def test_no_trade_row_has_no_prices():
    rows = tpex.parse_prices(EXDAY, load("tpex_quotes_exday.json"))
    assert next(r for r in rows if r[1] == "2718") == (EXDAY, "2718", None, None, None, None, 0, 0, "X", None)


def test_history_quotes_before_april_2007():
    rows = tpex.parse_prices("2007-01-02", load("tpex_quotes_his.json"))
    assert {r[1] for r in rows} == {"1462", "1565", "4416", "5483", "8069"}
    assert ("2007-01-02", "8069", 15.65, 16.4, 15.6, 16.1, 7711175, 123992950, "+", 0.55) in rows
    assert ("2007-01-02", "1462", 0.35, 0.37, 0.35, 0.35, 726506, 258039, "", 0.0) in rows   # "♁ 0.37" limit mark
    assert ("2007-01-02", "4416", None, None, None, None, 0, 0, "X", None) in rows           # no trade: 0.00 / ---
    assert next(r for r in rows if r[1] == "1565")[8:] == ("X", None)                         # 除權


def test_history_quotes_include_managed_stocks():
    rows = tpex.parse_prices("2007-04-20", load("tpex_quotes_his_20070420.json"))
    assert {r[1] for r in rows} == {"5011", "8069", "1408", "5501"}                           # 01006T dropped
    assert ("2007-04-20", "1408", 0.69, 0.72, 0.68, 0.72, 171431, 121354, "-", 0.01) in rows  # 管理股票, "☉ 0.68"


def test_prices_wrong_date_is_not_published():
    with pytest.raises(twse.NotPublished):
        tpex.parse_prices("2026-11-24", load("tpex_quotes.json"))
    with pytest.raises(twse.NotPublished):
        tpex.parse_prices("2007-01-03", load("tpex_quotes_his.json"))


def test_prices_missing_columns_are_not_published():
    p = load("tpex_quotes.json")
    p["tables"][0]["fields"] = p["tables"][0]["fields"][:8]
    with pytest.raises(twse.NotPublished):
        tpex.parse_prices(DAY, p)
    with pytest.raises(twse.NotPublished):
        tpex.parse_prices(DAY, {"date": "20261125", "stat": "ok", "tables": []})
    p = load("tpex_quotes.json")
    p["tables"][0]["data"][2] = p["tables"][0]["data"][2][:6]        # 6488 row cut short
    with pytest.raises(twse.NotPublished):
        tpex.parse_prices(DAY, p)


def test_margin():
    rows = tpex.parse_margin(DAY, load("tpex_margin.json"))
    assert {r[1] for r in rows} == {"6488", "8069", "3105"}
    assert ("2026-11-25", "6488", 354, 469, 6, 8160, 103) in rows      # 資買, 資賣, 現償, 資餘額, 券餘額 (張)


def test_margin_missing_columns_are_not_published():
    p = load("tpex_margin.json")
    p["tables"][0]["fields"] = p["tables"][0]["fields"][:10]
    with pytest.raises(twse.NotPublished):
        tpex.parse_margin(DAY, p)


def test_daytrade():
    rows = tpex.parse_daytrade(DAY, load("tpex_daytrade.json"))
    assert {r[1] for r in rows} == {"6488", "8069", "3105"}
    assert ("2026-11-25", "6488", 5582000) in rows
    # the 2014 layout has no 註記 column, so the shares column sits one place earlier
    assert ("2014-01-06", "1565", 11000) in tpex.parse_daytrade("2014-01-06", load("tpex_daytrade_2014.json"))


def test_daytrade_missing_columns_are_not_published():
    p = load("tpex_daytrade.json")
    p["tables"][1]["fields"] = p["tables"][1]["fields"][:3]
    with pytest.raises(twse.NotPublished):
        tpex.parse_daytrade(DAY, p)


def test_actions():
    exr = tpex.parse_actions("exr", load("tpex_exr.json"))
    assert ("2026-07-16", "6488", "exr", 1480.0, 1474.3) in exr
    assert {r[1] for r in exr} == {"6488", "8069"}                       # bond ETF 00950B dropped
    assert ("2025-01-13", "2740", "red", 21.55, 39.18) in tpex.parse_actions("red", load("tpex_red.json"))
    assert tpex.parse_actions("par", load("tpex_par.json")) == [("2025-03-31", "5314", "par", 1390.0, 69.5)]


def test_history_actions_lack_the_close_before():
    rows = tpex.parse_actions("exr", load("tpex_exr_his.json"))
    assert ("2007-07-06", "1777", "exr", None, 51.4) in rows and len(rows) == 3


def test_no_data():
    assert tpex.is_no_data(load("tpex_nodata.json"))
    assert tpex.is_no_data(load("tpex_his_nodata.json"))
    assert not tpex.is_no_data(load("tpex_quotes.json")) and not tpex.is_no_data(load("tpex_quotes_his.json"))
    assert not tpex.is_no_data({"stat": "error"})
    assert tpex.is_ok(load("tpex_quotes.json")) and not tpex.is_ok({"stat": "error"})


def test_urls():
    assert tpex.URLS["prices"]("2026-11-25") == \
        "https://www.tpex.org.tw/www/zh-tw/afterTrading/dailyQuotes?date=2026/11/25&response=json"
    assert "dailyQuotesHis?date=2007/04/20" in tpex.URLS["prices"]("2007-04-20")
    assert "dailyQuotes?date=2007/04/23" in tpex.URLS["prices"]("2007-04-23")
    assert "exDailyQHis?startDate=2007/12/01&endDate=2007/12/31" in tpex.URLS["exr"]("20071201", "20071231")
    assert "exDailyQ?startDate=2008/01/01&endDate=2008/01/31" in tpex.URLS["exr"]("20080101", "20080131")


def fill_db(tmp_path):
    con = db.connect(tmp_path / "p.db", "tpex")
    con.executemany("INSERT INTO tdays VALUES(?)", [(d,) for d in ("2007-07-04", "2007-07-05", "2007-07-06")])
    con.executemany("INSERT INTO px VALUES(?,?,?,?,?,?,?,?,?,?)", [
        ("2007-07-04", "1777", 55.0, 55.0, 54.0, 54.5, 1000, 54500, "+", 0.5),
        ("2007-07-06", "1777", 51.4, 51.4, 51.4, 51.4, 1000, 51400, "", 0.0)])
    con.commit()
    return con


ROW = ("2007-07-06", "1777", "exr", None, 51.4)
GIVEN = ("2007-07-20", "1785", "exr", 300.0, 281.5)
PX = twse.INSERTS["px"]


def test_fill_before_needs_every_day_since_the_close(tmp_path):
    con = fill_db(tmp_path)
    db.save_day(con, "prices", "2007-07-04", [(PX, [("2007-07-04", "1777", 55.0, 55.0, 54.0, 54.5, 1000, 54500, "+", 0.5)])], True)
    out, complete = tpex.fill_before(con, [ROW, GIVEN])
    assert out == [GIVEN] and not complete                 # 07-05 not done yet: 07-04's close may not be the last
    db.save_day(con, "prices", "2007-07-05", [], True)     # done, but with no rows (empty answer)
    out, complete = tpex.fill_before(con, [ROW, GIVEN])
    assert out == [GIVEN] and not complete                 # an empty day cannot prove the stock had no close
    db.save_day(con, "prices", "2007-07-05", [(PX, [("2007-07-05", "1777", None, None, None, None, 0, 0, "X", None)])], True)
    assert tpex.fill_before(con, [ROW, GIVEN]) == ([("2007-07-06", "1777", "exr", 54.5, 51.4), GIVEN], True)


def test_fill_before_without_any_close_is_incomplete(tmp_path):
    con = fill_db(tmp_path)
    out, complete = tpex.fill_before(con, [("2007-07-25", "9999", "exr", None, 10.0), GIVEN])
    assert out == [GIVEN] and not complete
    assert tpex.fill_before(con, [GIVEN]) == ([GIVEN], True)


# ---- update flow -----------------------------------------------------------------------------

def dump(name):
    return json.dumps(load(name), ensure_ascii=False)


def nodata_for(url):
    """TPEx's empty answer, dated with the day in `url` (as the site does for a day without data)."""
    p = load("tpex_nodata.json")
    p["date"] = "".join(re.search(r"[?&]date=(\d{4})/(\d{2})/(\d{2})", url).groups())
    return json.dumps(p, ensure_ascii=False)


def notices_nodata(url):
    """TPEx's empty notice answer, echoing the asked range as the site does."""
    a = re.search(r"startDate=(\d{4})/(\d{2})/(\d{2})&endDate=(\d{4})/(\d{2})/(\d{2})", url).groups()
    p = load("tpex_nodata.json")
    p["date"] = "".join(a[:3]) + "~" + "".join(a[3:])
    return json.dumps(p, ensure_ascii=False)


def setup(tmp_path, extra=None, days=("2026-11-25", "2026-11-26")):
    dbp = tmp_path / "o.db"
    con = db.connect(dbp, "tpex")
    con.executemany("INSERT INTO tdays VALUES(?)", [(d,) for d in days])
    con.commit()
    nodata = dump("tpex_nodata.json")
    routes = {
        "dailyQuotes?date=2026/11/25": dump("tpex_quotes.json"),
        "margin/balance?date=2026/11/25": dump("tpex_margin.json"),
        "intraday/stat?type=Daily&date=2026/11/25": dump("tpex_daytrade.json"),
        "date=": nodata_for,                                   # any other day: empty, correctly dated
        "exDailyQ?": nodata, "exDailyQHis?": nodata, "revivt?": nodata, "pvChgRslt?": nodata,
        "bulletin/attention?": notices_nodata, "bulletin/disposal?": notices_nodata,
        "TaiwanStockPrice": json.dumps({"status": 200, "msg": "success", "data": []}),
        "TaiwanStockMonthRevenue": json.dumps({"status": 200, "msg": "success", "data": []}),
        "mopsfin_t187ap05_O": dump("openapi_mopsfin_t187ap05_O.json"),
        "TaiwanStockInfo": json.dumps(load("finmind_stock_info.json")),
        "TaiwanStockDelisting": json.dumps(load("finmind_delisting.json")),
    }
    routes.update(extra or {})
    fake = FakeTransport(routes)
    return dbp, con, fake, Fetcher(0, transport=fake, sleep=lambda s: None)


def test_update_stores_tpex_rows(tmp_path):
    dbp, con, fake, fetcher = setup(tmp_path)
    out = update.run(dbp, fetcher=fetcher, today="2026-11-27")
    assert con.execute("select count(*) from px where date='2026-11-25'").fetchone()[0] == 3
    assert con.execute("select count(*) from margin").fetchone()[0] == 3
    assert con.execute("select count(*) from dt").fetchone()[0] == 3
    assert con.execute("select count(*) from margin_mkt").fetchone()[0] == 0
    assert db.is_done(con, "prices", "2026-11-25") and db.is_done(con, "daytrade", "2026-11-25")
    assert not db.is_done(con, "prices", "2026-11-26")           # recent no-data: nothing marked
    assert out["prices"] == 1 and out["margin"] == 1 and out["daytrade"] == 1
    assert fake.count("TaiwanStockMonthRevenue") == 3            # FinMind history for the codes in px
    assert con.execute("select count(*) from rev").fetchone()[0] == 3     # open-data latest month
    assert fake.count("twse.com.tw") == 0


def test_update_old_no_data_day_is_marked(tmp_path):
    dbp, con, fake, fetcher = setup(tmp_path)
    update.run(dbp, fetcher=fetcher, today="2026-12-15")
    assert con.execute("select n from done where stage='prices' and key='2026-11-26'").fetchone()[0] == 0


def test_update_rerun_fetches_nothing_new(tmp_path):
    dbp, con, fake, fetcher = setup(tmp_path)
    update.run(dbp, fetcher=fetcher, today="2026-12-15")
    n = len(fake.calls)
    out = update.run(dbp, fetcher=fetcher, today="2026-12-15")
    assert out["prices"] == out["margin"] == out["daytrade"] == out["actions"] == 0
    new = fake.calls[n:]
    assert not [u for u in new if "dailyQuotes" in u or "balance" in u or "intraday" in u]
    assert len([u for u in new if "exDaily" in u or "revivt" in u or "pvChg" in u]) == 3          # only the open periods exr-202612, red/par-2026


def test_update_today_is_stored_not_marked(tmp_path):
    dbp, con, fake, fetcher = setup(tmp_path)
    update.run(dbp, fetcher=fetcher, today="2026-11-25")
    assert con.execute("select count(*) from px").fetchone()[0] == 3
    assert not db.is_done(con, "prices", "2026-11-25")


def test_update_wrong_date_answer(tmp_path):
    other = dump("tpex_quotes.json").replace('"date": "20261125"', '"date": "20261124"')
    dbp, con, fake, fetcher = setup(tmp_path, {"dailyQuotes?date=2026/11/25": other})
    update.run(dbp, fetcher=fetcher, today="2026-11-27")            # recent: skipped, retried next run
    assert not db.is_done(con, "prices", "2026-11-25") and con.execute("select count(*) from px").fetchone()[0] == 0
    with pytest.raises(twse.NotPublished):
        update.run(dbp, fetcher=fetcher, today="2026-12-15")


def test_update_unexpected_status_retried_then_raises(tmp_path):
    dbp, con, fake, fetcher = setup(tmp_path, {"dailyQuotes?date=2026/11/25": json.dumps({"stat": "error"})})
    with pytest.raises(ValueError):
        update.run(dbp, fetcher=fetcher, today="2026-12-15")
    assert fake.count("dailyQuotes?date=2026/11/25") == 5 and not db.is_done(con, "prices", "2026-11-25")


def test_update_stage_start_dates(tmp_path):
    days = ("2006-12-29", "2007-01-02", "2014-01-03", "2026-11-25")
    his = dump("tpex_quotes_his.json")
    dbp, con, fake, fetcher = setup(tmp_path, {"dailyQuotesHis?date=2007/01/02": his}, days)
    update.run(dbp, fetcher=fetcher, today="2026-12-15")
    assert fake.count("2006/12/29") == 0                                  # before every stage's first day
    assert con.execute("select count(*) from px where date='2007-01-02'").fetchone()[0] == 5
    assert db.is_done(con, "margin", "2007-01-02") and db.is_done(con, "daytrade", "2014-01-03") is False
    assert fake.count("intraday/stat?type=Daily&date=2007") == 0           # daytrade starts 2014-01-06


def test_update_actions_periods_and_history_fill(tmp_path):
    days = ("2007-07-05", "2007-07-31", "2026-11-25")
    exr_his = dump("tpex_exr_his.json")
    dbp, con, fake, fetcher = setup(tmp_path, {
        "exDailyQHis?startDate=2007/07/01": exr_his,
        "exDailyQ?startDate=2026/07/01": dump("tpex_exr.json"),
        "revivt?startDate=2025/01/01": dump("tpex_red.json")}, days)
    px = [("2007-07-05", c, 1.0, 1.0, 1.0, close, 1000, 1000, "", 0.0)
          for c, close in (("1777", 54.5), ("1785", 300.0), ("3064", 271.0))]
    db.save_day(con, "prices", "2007-07-05", [(twse.INSERTS["px"], px)], True)
    out = update.run(dbp, fetcher=fetcher, today="2026-11-27")
    assert ("2007-07-06", "1777", "exr", 54.5, 51.4) in con.execute("select * from actions").fetchall()
    assert ("2007-07-25", "1785", "exr", 300.0, 281.54) in con.execute("select * from actions").fetchall()
    assert ("2026-07-16", "6488", "exr", 1480.0, 1474.3) in con.execute("select * from actions").fetchall()
    assert ("2025-01-13", "2740", "red", 21.55, 39.18) in con.execute("select * from actions").fetchall()
    assert db.is_done(con, "actions", "exr-200707") and db.is_done(con, "actions", "exr-200701")
    assert not db.is_done(con, "actions", "exr-200612") and fake.count("2006/12/01") == 0
    assert not db.is_done(con, "actions", "exr-202611")
    assert out["actions"] == (2026 - 2007) * 12 + 10 + (2026 - 2007) * 2   # 2007-01..2026-10, 2007..2025 x 2
    assert fake.count("exDailyQHis?") == 12 and fake.count("exDailyQ?") == 227


def test_fill_before_month_waits_for_missing_prices(tmp_path):
    """Reviewer path: --end 2007-07-10 leaves 07-24 undownloaded, so 1785's 07-25 event must not be closed."""
    days = ("2007-07-05", "2007-07-10", "2007-07-24", "2007-07-31")
    dbp, con, fake, fetcher = setup(tmp_path, {"exDailyQHis?startDate=2007/07/01": dump("tpex_exr_his.json")}, days)
    db.save_day(con, "prices", "2007-07-05", [(twse.INSERTS["px"], [
        ("2007-07-05", "1777", 1.0, 1.0, 1.0, 54.5, 1000, 1000, "", 0.0)])], True)
    db.save_day(con, "prices", "2007-07-10", [(twse.INSERTS["px"], [
        ("2007-07-10", "1785", 1.0, 1.0, 1.0, 290.0, 1000, 1000, "", 0.0)])], True)
    update.run(dbp, end="2007-07-10", fetcher=fetcher, today="2026-11-27")
    acts = con.execute("select date, code, before from actions").fetchall()
    assert ("2007-07-06", "1777", 54.5) in acts
    assert not [a for a in acts if a[1] == "1785"]                 # 07-24 unknown: 07-10's close may be stale
    assert not db.is_done(con, "actions", "exr-200707")            # refetched on the next run


def test_no_data_answer_for_another_day(tmp_path):
    """TPEx answers a date it cannot read with today's data; an empty answer dated otherwise is not "no data"."""
    dbp, con, fake, fetcher = setup(tmp_path, {"dailyQuotes?date=2026/11/26": dump("tpex_nodata.json")})  # dated 1122
    update.run(dbp, fetcher=fetcher, today="2026-11-27")           # recent: skipped, no mark
    assert not db.is_done(con, "prices", "2026-11-26")
    with pytest.raises(twse.NotPublished):
        update.run(dbp, fetcher=fetcher, today="2026-12-15")
    assert not db.is_done(con, "prices", "2026-11-26")


def test_history_quotes_html_date_must_match():
    p = load("tpex_quotes_his.json")
    p["date"] = "20070103"                                         # the HTML still says 交易日期: 96年01月02日
    with pytest.raises(twse.NotPublished):
        tpex.parse_prices("2007-01-03", p)
