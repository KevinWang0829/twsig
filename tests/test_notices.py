import json
import re

import pytest
from helpers import FakeTransport, load

from twsig import db, update
from twsig.fetch import Fetcher
from twsig.sources import notices

FIXTURES = {("twse", "attention"): "twse_notice_202606.json", ("twse", "disposition"): "twse_punish_202606.json",
            ("tpex", "attention"): "tpex_attention_202606.json", ("tpex", "disposition"): "tpex_disposal_202606.json"}
JUNE = ("2026-06-01", "2026-06-30")


def parsed(market, kind, span=JUNE):
    return notices.parse(market, kind, load(FIXTURES[(market, kind)]), span)


def test_urls():
    assert notices.url("twse", "attention", "20260601", "20260630") == \
        "https://www.twse.com.tw/rwd/zh/announcement/notice?response=json&startDate=20260601&endDate=20260630"
    assert "announcement/punish?" in notices.url("twse", "disposition", "20260601", "20260630")
    assert notices.url("tpex", "attention", "20260601", "20260630") == \
        "https://www.tpex.org.tw/www/zh-tw/bulletin/attention?startDate=2026/06/01&endDate=2026/06/30&response=json"
    assert "bulletin/disposal?startDate=2026/06/01&endDate=2026/06/30" in notices.url("tpex", "disposition", "20260601", "20260630")


@pytest.mark.parametrize("market,kind,n,first", [
    ("twse", "attention", 4, ("2026-06-03", "040164", "attention", "2026-06-03", "2026-06-03")),
    ("twse", "disposition", 4, ("2026-05-27", "050328", "disposition", "2026-05-28", "2026-06-10")),
    ("tpex", "attention", 4, ("2026-06-30", "3081", "attention", "2026-06-30", "2026-06-30")),
    ("tpex", "disposition", 3, ("2026-06-29", "22331", "disposition", "2026-06-30", "2026-07-13")),
])
def test_fixture_rows(market, kind, n, first):
    rows = parsed(market, kind)
    assert len(rows) == n
    assert rows[0][:5] == first and rows[0][5]            # a detail text is kept


def test_disposition_periods_span_several_days():
    assert any(r[3] < r[4] for r in parsed("twse", "disposition"))
    assert all(r[3] == r[4] == r[0] for r in parsed("twse", "attention"))


def test_detail_is_clean_text_without_prices():
    detail = parsed("twse", "attention")[0][5]
    assert "<" not in detail and "第十一款" in detail
    assert all(len(r) == 6 for r in parsed("tpex", "attention"))


def test_placeholder_row_and_duplicates_are_dropped():
    rows = parsed("tpex", "disposition")
    assert [r[1] for r in rows] == ["22331", "8024", "5321"]      # the "no disposition today" row is gone; 8024 listed twice


def test_duplicate_keeps_the_longer_period():
    p = load("tpex_disposal_202606.json")
    t = p["tables"][0]
    dup = list(t["data"][1])
    dup[5] = "115/06/30~115/07/20"
    t["data"].append(dup)
    row = [r for r in notices.parse("tpex", "disposition", p, JUNE) if r[1] == "8024"]
    assert row == [("2026-06-29", "8024", "disposition", "2026-06-30", "2026-07-20", row[0][5])]


def test_a_starred_announcement_date_is_read():
    # TWSE marks some disposition rows with a leading "*" on the announcement date ('*115/12/04')
    p = load("twse_punish_202606.json")
    c = p["fields"].index("公布日期")
    plain = notices.parse("twse", "disposition", p, JUNE)
    p["data"][0][c] = "*" + p["data"][0][c]
    assert notices.parse("twse", "disposition", p, JUNE) == plain


def test_bad_date_formats_are_rejected():
    p = load("twse_notice_202606.json")
    p["data"][0][5] = "2026-06-03"
    with pytest.raises(ValueError, match="date"):
        notices.parse("twse", "attention", p)
    p = load("tpex_disposal_202606.json")
    p["tables"][0]["data"][0][5] = "20260630"
    with pytest.raises(ValueError, match="period"):
        notices.parse("tpex", "disposition", p)


def test_rows_outside_the_requested_month_are_rejected():
    with pytest.raises(ValueError, match="outside"):
        parsed("twse", "attention", ("2026-07-01", "2026-07-31"))
    with pytest.raises(ValueError, match="outside"):
        parsed("tpex", "disposition", ("2026-08-01", "2026-08-31"))


def test_answer_for_another_range_is_rejected():
    notices.check_answer("tpex", "attention", "20260601", "20260630", {"date": "20260601~20260630"})
    with pytest.raises(ValueError, match="asked for"):
        notices.check_answer("tpex", "attention", "20260601", "20260630", {"date": "20261126~20261127"})
    notices.check_answer("twse", "attention", "20260601", "20260630", load(FIXTURES[("twse", "attention")]))
    with pytest.raises(ValueError):
        notices.check_answer("twse", "attention", "20260701", "20260731", load(FIXTURES[("twse", "attention")]))
    notices.check_answer("twse", "disposition", "20260601", "20260630", load(FIXTURES[("twse", "disposition")]))
    with pytest.raises(ValueError):
        notices.check_answer("twse", "disposition", "20260701", "20260731", load(FIXTURES[("twse", "disposition")]))


def test_empty_answers_parse_to_nothing():
    assert notices.parse("twse", "attention", {"stat": "OK", "fields": ["x"], "data": []}) == []
    assert notices.parse("tpex", "disposition", {"stat": "ok", "tables": [{"fields": [], "data": []}]}) == []


def test_active_first_day_last_day_and_day_after(tmp_path):
    con = db.connect(tmp_path / "t.db", "twse")
    con.executemany(notices.INSERT, [r for r in parsed("twse", "disposition") if r[1] == "1303"])
    con.executemany(notices.INSERT, [("2026-06-30", "3081", "attention", "2026-06-30", "2026-06-30", "x")])
    for day, expect in (("2026-06-23", 0), ("2026-06-24", 1), ("2026-07-07", 1), ("2026-07-08", 0)):
        got = notices.active(con, day)
        assert len(got) == expect, day
    assert list(notices.active(con, "2026-06-30").columns) == ["code", "kind", "start", "end", "detail"]
    assert sorted(notices.active(con, "2026-06-30").code) == ["1303", "3081"]


# ---- update stage

NODATA = json.dumps(load("twse_nodata.json"), ensure_ascii=False)


def _stage_env(tmp_path, market, routes):
    con = db.connect(tmp_path / f"{market}.db", market)
    fake = FakeTransport(routes)
    return con, fake, Fetcher(0, transport=fake, sleep=lambda s: None)


def _twse_routes():
    dump = lambda n: json.dumps(load(n), ensure_ascii=False)
    return {"announcement/notice?": dump("twse_notice_202606.json"), "announcement/punish?": dump("twse_punish_202606.json")}


def test_open_month_is_stored_but_not_marked_and_refetched(tmp_path):
    con, fake, fetcher = _stage_env(tmp_path, "twse", {"announcement": NODATA})
    # month 2026-06 is closed by 2026-07-08 (more than 7 days after the 30th); 2026-07 is open
    n = update._notices(con, "twse", fetcher, "2026-07-15", "2026-07-15", first="2026-06")
    assert db.is_done(con, "notice", "ntc-202606") and not db.is_done(con, "notice", "ntc-202607")
    assert n == 1
    calls = fake.count("announcement")
    assert update._notices(con, "twse", fetcher, "2026-07-15", "2026-07-15", first="2026-06") == 0
    assert fake.count("announcement") == calls + 2                    # only the open month, both kinds


def test_stage_stores_rows_of_both_kinds_and_marks_with_the_count(tmp_path):
    con, fake, fetcher = _stage_env(tmp_path, "twse", _twse_routes())
    update._notices(con, "twse", fetcher, "2026-06-30", "2026-07-20", first="2026-06")
    kinds = dict(con.execute("SELECT kind, count(*) FROM notice GROUP BY kind"))
    assert kinds == {"attention": 4, "disposition": 4}
    assert con.execute("SELECT n FROM done WHERE stage='notice'").fetchone() == (8,)
    assert "startDate=20260601&endDate=20260630" in fake.calls[0]


def test_tpex_stage_uses_its_own_urls_and_a_wrong_range_answer_raises(tmp_path):
    routes = {"bulletin/attention": json.dumps(dict(load("tpex_attention_202606.json"), date="20260601~20260630")),
              "bulletin/disposal": json.dumps(dict(load("tpex_disposal_202606.json"), date="20260601~20260630"))}
    con, fake, fetcher = _stage_env(tmp_path, "tpex", routes)
    update._notices(con, "tpex", fetcher, "2026-06-30", "2026-07-20", first="2026-06")
    assert con.execute("SELECT count(*) FROM notice").fetchone() == (7,)
    assert "startDate=2026/06/01&endDate=2026/06/30" in fake.calls[0]
    con2, _, fetcher2 = _stage_env(tmp_path, "twse", _twse_routes())
    with pytest.raises(ValueError):                  # July asked, June answered
        update._notices(con2, "twse", fetcher2, "2026-07-31", "2026-08-20", first="2026-07")
    assert con2.execute("SELECT count(*) FROM notice").fetchone() == (0,)
    assert not db.is_done(con2, "notice", "ntc-202607")


# ---- detail is a whitelist of clause labels

def test_labels_keep_only_clause_labels():
    text = "最近六個營業日累積收盤價漲幅達34.17%﹝第一款﹞。且最近三十日漲幅達50.5%﹝第十一款﹞，又見第一款"
    assert notices.labels("attention", text) == "第一款、第十一款"
    assert notices.labels("attention", "第3款 and 第二次處置") == "第3款"
    assert notices.labels("disposition", "連續三次", "第二次處置 第二次處置") == "第二次處置"
    assert notices.labels("attention", "漲幅達12.5%") == ""


@pytest.mark.parametrize("key", list(FIXTURES))
def test_no_stored_detail_carries_a_figure(key):
    rows = parsed(*key)
    assert rows
    for r in rows:
        assert not re.search(r"\d%|\d\.\d|%", r[5]), key
    assert any(r[5] for r in rows)


# ---- refetching and correcting

def test_refetching_an_open_month_keeps_the_row_count(tmp_path):
    con, fake, fetcher = _stage_env(tmp_path, "twse", _twse_routes())
    for _ in range(2):
        update._notices(con, "twse", fetcher, "2026-06-30", "2026-06-30", first="2026-06")
        assert con.execute("SELECT count(*) FROM notice").fetchone() == (8,)
    assert not db.is_done(con, "notice", "ntc-202606")


def test_a_corrected_period_replaces_the_old_row(tmp_path):
    routes = _twse_routes()
    con, fake, fetcher = _stage_env(tmp_path, "twse", routes)
    update._notices(con, "twse", fetcher, "2026-06-30", "2026-06-30", first="2026-06")
    q = "SELECT start, end FROM notice WHERE code='050503' AND kind='disposition'"
    assert con.execute(q).fetchall() == [("2026-06-02", "2026-06-15")]
    fixed = load("twse_punish_202606.json")
    for r in fixed["data"]:
        if r[2] == "050503":
            r[6] = "115/06/02～115/06/20"
    fake.routes["announcement/punish?"] = json.dumps(fixed, ensure_ascii=False)
    update._notices(con, "twse", fetcher, "2026-06-30", "2026-06-30", first="2026-06")
    assert con.execute(q).fetchall() == [("2026-06-02", "2026-06-20")]
    assert con.execute("SELECT count(*) FROM notice").fetchone() == (8,)


# ---- migration of the old detail format

def test_old_format_rows_are_purged_once_and_rederived(tmp_path):
    con, fake, fetcher = _stage_env(tmp_path, "twse", _twse_routes())
    con.execute(notices.INSERT, ("2026-06-03", "9999", "attention", "2026-06-03", "2026-06-03", "old text 12.34%"))
    con.execute("INSERT INTO done VALUES('notice','ntc-202606',1)")
    con.commit()
    update._notices(con, "twse", fetcher, "2026-06-30", "2026-07-20", first="2026-06")
    assert con.execute("SELECT count(*) FROM notice WHERE code='9999'").fetchone() == (0,)
    assert con.execute("SELECT value FROM meta WHERE key='notice_format'").fetchone() == ("2",)
    assert con.execute("SELECT count(*) FROM notice").fetchone() == (8,)       # re-derived from the answers
    assert db.is_done(con, "notice", "ntc-202606")
    con.execute("INSERT INTO done VALUES('notice','ntc-202605',1)")            # a second run must not purge
    con.commit()
    update._notices(con, "twse", fetcher, "2026-06-30", "2026-07-20", first="2026-06")
    assert db.is_done(con, "notice", "ntc-202605") and con.execute("SELECT count(*) FROM notice").fetchone() == (8,)
