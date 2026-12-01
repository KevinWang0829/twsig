import json

import pytest

from helpers import FIXTURES, FakeTransport

from twsig.pick import sources_tpex_index as src
from twsig.pick import store


def payload(name="tpex_index_200701.json"):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def fetcher(routes):
    from twsig.fetch import Fetcher
    t = FakeTransport(routes)
    return Fetcher(1.7, transport=t, sleep=lambda s: None, clock=lambda: 0.0), t


def empty(month):
    return json.dumps({"date": month.replace("-", "") + "01", "stat": "ok", "tables": [
        {"title": "x", "totalCount": 0, "fields": ["日期", "櫃買指數", "櫃買報酬指數(基期:94/12/30)"],
         "data": [], "summary": [], "notes": []}]})


def test_url():
    assert src.month_url("2007-01") == \
        "https://www.tpex.org.tw/www/zh-tw/indexInfo/ROE?date=2007/01/01&response=json"


def test_parse_month_reads_both_indices():
    rows = src.parse_month("2007-01", payload())
    assert len(rows) == 2 * 22
    assert ("2007-01-02", "櫃買指數", 164.71) in rows
    assert ("2007-01-02", "櫃買報酬指數", 169.27) in rows
    assert ("2007-01-31", "櫃買報酬指數", 166.01) in rows
    assert {r[1] for r in rows} == {"櫃買指數", "櫃買報酬指數"}


def test_parse_month_rejects_wrong_month_or_columns():
    with pytest.raises(src.NotPublished):
        src.parse_month("2007-02", payload())
    bad = payload()
    bad["tables"][0]["fields"][2] = "別的指數"
    with pytest.raises(src.NotPublished):
        src.parse_month("2007-01", bad)


def test_parse_month_empty_month_is_no_rows():
    assert src.parse_month("2007-01", json.loads(empty("2007-01"))) == []


def test_run_writes_rows_and_marks_finished_months(tmp_path):
    db = tmp_path / "us.db"
    f, t = fetcher({"date=2007/01/01": (FIXTURES / "tpex_index_200701.json").read_text(encoding="utf-8"),
                    "date=2007/02/01": empty("2007-02"),
                    "date=2007/03/01": empty("2007-03")})
    res = src.run(db, start="2007-01-02", fetcher=f, today="2007-03-15")
    assert res["rows"] == 44
    con = store.connect_ro(db)
    assert con.execute("SELECT count(*) FROM tw_idx").fetchone()[0] == 44
    assert dict(((s, k), n) for s, k, n in con.execute("SELECT * FROM done")) == \
        {("tpex_idx", "2007-01"): 44, ("tpex_idx", "2007-02"): 0}
    f2, t2 = fetcher({"date=2007/03/01": empty("2007-03")})
    src.run(db, start="2007-01-02", fetcher=f2, today="2007-03-15")   # only March is fetched again
    assert t2.count("indexInfo") == 1


def test_current_month_is_not_marked_done(tmp_path):
    db = tmp_path / "us.db"
    f, t = fetcher({"date=2007/01/01": (FIXTURES / "tpex_index_200701.json").read_text(encoding="utf-8")})
    src.run(db, start="2007-01-02", fetcher=f, today="2007-01-20")
    con = store.connect_ro(db)
    assert con.execute("SELECT count(*) FROM tw_idx").fetchone()[0] == 44
    assert con.execute("SELECT count(*) FROM done").fetchone()[0] == 0
    f2, t2 = fetcher({"date=2007/01/01": (FIXTURES / "tpex_index_200701.json").read_text(encoding="utf-8")})
    src.run(db, start="2007-01-02", fetcher=f2, today="2007-01-20")   # asked again next run
    assert t2.count("indexInfo") == 1
