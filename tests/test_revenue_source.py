import json

import pytest
from helpers import FakeTransport, load

from twsig import db, update
from twsig.fetch import Fetcher
from twsig.sources import revenue
from twsig.sources.revenue import YM_FIELD

SAMPLE_ROW = load("openapi_t187ap05_L.json")[0]


def test_finmind():
    rows = revenue.parse_finmind(load("finmind_rev_2327.json"))
    assert ("2327", 2026, 10, 17597421000.0) in rows and ("2327", 2026, 9, 17068153000.0) in rows


def test_finmind_bad_status_raises():
    with pytest.raises(ValueError):
        revenue.parse_finmind({"status": 402, "msg": "Requests reach the upper limit", "data": []})
    with pytest.raises(ValueError):
        revenue.parse_trading_days({"status": 400, "msg": "bad"})


def test_openapi_units_match_finmind():
    fm = {(c, y, m): v for c, y, m, v in revenue.parse_finmind(load("finmind_rev_2327.json"))}
    rows = revenue.parse_openapi(load("openapi_t187ap05_L.json"))
    overlap = [(c, y, m, v) for c, y, m, v in rows if (c, y, m) in fm]
    assert overlap
    for c, y, m, v in overlap:
        assert abs(v / fm[(c, y, m)] - 1) < 0.001
    assert any(c == "2327" for c, *_ in rows)


def test_roc_month():
    assert revenue.parse_openapi([{**SAMPLE_ROW, YM_FIELD: "11510"}])[0][1:3] == (2026, 10)


def test_openapi_skips_rows_without_revenue():
    bad = [{**SAMPLE_ROW, revenue.REVENUE_FIELD: v} for v in ("", "-", None)]
    assert revenue.parse_openapi(bad + [SAMPLE_ROW]) == revenue.parse_openapi([SAMPLE_ROW])
    assert len(revenue.parse_openapi([SAMPLE_ROW])) == 1


def test_finmind_wins_on_conflict(tmp_path):
    con = db.connect(tmp_path / "a.db", "twse")
    assert revenue.store(con, [("2327", 2026, 10, 100.0)], source="finmind") == 1
    assert revenue.store(con, [("2327", 2026, 10, 999.0), ("2327", 2026, 11, 5.0)], source="openapi") == 1
    assert con.execute("select revenue from rev where code='2327' and rmonth=10").fetchone()[0] == 100.0
    assert con.execute("select revenue from rev where code='2327' and rmonth=11").fetchone()[0] == 5.0
    revenue.store(con, [("2327", 2026, 11, 7.0)], source="finmind")
    assert con.execute("select revenue from rev where rmonth=11").fetchone()[0] == 7.0


def test_codes_needing_history(tmp_path):
    con = db.connect(tmp_path / "a.db", "twse")
    con.executemany("INSERT INTO px(date, code, close) VALUES('2026-11-20', ?, 1)",
                    [("2330",), ("2327",), ("0050",), ("9105",), ("00679B",), ("1101",)])
    con.commit()
    revenue.store(con, [], source="finmind", mark="2327")
    assert revenue.codes_needing_history(con) == ["1101", "2330"]


NODATA = json.dumps(load("twse_nodata.json"), ensure_ascii=False)
INFO_ROUTES = {"TaiwanStockInfo": json.dumps(load("finmind_stock_info.json"), ensure_ascii=False),
               "TaiwanStockDelisting": json.dumps(load("finmind_delisting.json"), ensure_ascii=False)}
EMPTY = json.dumps({"status": 200, "msg": "success", "data": []})
# The recorded 2026-11-20 prices answer, re-dated so it is accepted for the test's trading day.
PRICES_1124 = json.dumps(dict(load("twse_MI_INDEX_20261120.json"), date="20261124"), ensure_ascii=False)


def run_env(tmp_path, routes, tdays=("2026-11-24",)):
    dbp = tmp_path / "t.db"
    con = db.connect(dbp, "twse")
    con.executemany("INSERT INTO tdays VALUES(?)", [(d,) for d in tdays])
    con.commit()
    base = {"holidaySchedule": json.dumps({"stat": "no data"}), "MI_INDEX": NODATA, "MI_MARGN": NODATA, "TWTB4U": NODATA, "TWT49U": NODATA, "announcement": NODATA, "TWTAUU": NODATA,
            "TWTB8U": NODATA, "TaiwanStockPrice": EMPTY, "TaiwanStockMonthRevenue": EMPTY,
            "t187ap05_L": "[]", **INFO_ROUTES}
    fake = FakeTransport({**base, **routes})
    return dbp, con, fake, Fetcher(0, transport=fake, sleep=lambda s: None)


def test_trading_days_extend(tmp_path):
    days = [{"date": d, "stock_id": "2330"} for d in ("2026-11-24", "2026-11-25", "2026-11-26")]
    dbp, con, fake, fetcher = run_env(tmp_path, {"TaiwanStockPrice": json.dumps({"status": 200, "data": days})})
    update.run(dbp, fetcher=fetcher, today="2026-11-26")
    assert con.execute("select max(date), count(*) from tdays").fetchone() == ("2026-11-26", 3)
    url = [u for u in fake.calls if "TaiwanStockPrice" in u][0]
    assert "data_id=2330" in url and "start_date=2026-11-24" in url and "end_date=2026-11-26" in url


def test_trading_days_empty_start_and_nothing_new(tmp_path):
    dbp, con, fake, fetcher = run_env(tmp_path, {}, tdays=())
    update.run(dbp, fetcher=fetcher, today="2026-11-26")
    assert "start_date=2006-01-02" in [u for u in fake.calls if "TaiwanStockPrice" in u][0]
    assert con.execute("select count(*) from tdays").fetchone()[0] == 0     # no rows: nothing changes


def test_trading_days_bad_status_raises(tmp_path):
    dbp, con, fake, fetcher = run_env(tmp_path, {"TaiwanStockPrice": json.dumps({"status": 402, "msg": "limit"})})
    with pytest.raises(ValueError):
        update.run(dbp, fetcher=fetcher, today="2026-11-26")


def test_revenue_stage(tmp_path):
    dbp, con, fake, fetcher = run_env(tmp_path, {
        "MI_INDEX?date=20261124": PRICES_1124,
        "TaiwanStockMonthRevenue": json.dumps({"status": 200, "data": [
            {"stock_id": "2327", "revenue_year": 2026, "revenue_month": 10, "revenue": 100}]}),
        "t187ap05_L": json.dumps(load("openapi_t187ap05_L.json"), ensure_ascii=False)})
    out = update.run(dbp, fetcher=fetcher, today="2026-11-26")
    n_hist = fake.count("TaiwanStockMonthRevenue")
    assert n_hist > 0 and db.is_done(con, "rev", "2327")
    assert con.execute("select revenue from rev where code='2327' and rmonth=10").fetchone()[0] == 100.0  # FinMind kept
    assert con.execute("select count(*) from rev where code='2330' and rmonth=10").fetchone()[0] == 1
    assert out["revenue"] > 0
    update.run(dbp, fetcher=fetcher, today="2026-11-26")
    assert fake.count("TaiwanStockMonthRevenue") == n_hist                  # marked codes are not refetched
    assert fake.count("t187ap05_L") == 2                                    # open data runs every time


def _gap_env(tmp_path, answer):
    """1101 has history 2025-01..2026-09 with a hole in 2026-03 and traded on 2026-11-24."""
    ks = [2026 * 12 + k for k in range(-12, 9)]
    rev = [("1101", k // 12, k % 12 + 1, 5.0) for k in ks if k % 12 != 2]
    dbp, con, fake, fetcher = run_env(tmp_path, {
        "TaiwanStockMonthRevenue": json.dumps({"status": 200, "data": answer})})
    con.executemany("INSERT INTO rev VALUES(?,?,?,?)", rev)
    con.execute("INSERT INTO px(date, code, close) VALUES('2026-11-24','1101',30.0)")
    con.execute("INSERT INTO done VALUES('rev','1101',20)")
    con.commit()
    return dbp, con, fake, fetcher


def _hist(*offsets):
    """FinMind rows for months 2026-01 + offset."""
    return [{"stock_id": "1101", "revenue_year": 2026 + m // 12, "revenue_month": m % 12 + 1, "revenue": 7}
            for m in offsets]


def test_revenue_gaps_are_refilled_from_finmind_once(tmp_path):
    dbp, con, fake, fetcher = _gap_env(tmp_path, _hist(*range(-12, 10)))     # 2025-01 .. 2026-10, complete
    update.run(dbp, fetcher=fetcher, today="2026-11-26")
    urls = [u for u in fake.calls if "TaiwanStockMonthRevenue" in u]
    assert len(urls) == 1 and "data_id=1101" in urls[0] and "start_date=2004-01-01" in urls[0]
    assert con.execute("select count(*) from rev where code='1101'").fetchone()[0] == 22
    assert db.is_done(con, "revgap", "1101-hole") and db.is_done(con, "revgap", f"1101-{2026 * 12 + 9}")
    update.run(dbp, fetcher=fetcher, today="2026-11-26")
    assert fake.count("TaiwanStockMonthRevenue") == 1


def test_a_gap_finmind_cannot_fill_is_not_retried(tmp_path):
    dbp, con, fake, fetcher = _gap_env(tmp_path, _hist(*range(-12, 9)))      # still no 2026-10 and no 2026-03
    update.run(dbp, fetcher=fetcher, today="2026-11-26")
    update.run(dbp, fetcher=fetcher, today="2026-11-30")
    assert fake.count("TaiwanStockMonthRevenue") == 1
    update.run(dbp, fetcher=fetcher, today="2026-12-15")      # a new target month: one more try, hole not counted again
    assert fake.count("TaiwanStockMonthRevenue") == 2
    update.run(dbp, fetcher=fetcher, today="2026-12-20")
    assert fake.count("TaiwanStockMonthRevenue") == 2


def test_revenue_gap_fetch_failure_leaves_no_mark(tmp_path):
    dbp, con, fake, fetcher = _gap_env(tmp_path, [])
    fake.routes["TaiwanStockMonthRevenue"] = json.dumps({"status": 402, "msg": "limit"})
    with pytest.raises(ValueError):
        update.run(dbp, fetcher=fetcher, today="2026-11-26")
    assert con.execute("select count(*) from done where stage='revgap'").fetchone()[0] == 0


def test_a_code_whose_history_was_just_fetched_is_not_fetched_again(tmp_path):
    dbp, con, fake, fetcher = run_env(tmp_path, {
        "MI_INDEX?date=20261124": PRICES_1124,
        "TaiwanStockMonthRevenue": json.dumps({"status": 200, "data": _hist(0, 1, 3)})})   # a hole, lagging
    update.run(dbp, fetcher=fetcher, today="2026-11-26")
    assert fake.count("TaiwanStockMonthRevenue") == con.execute("select count(*) from done where stage='rev'").fetchone()[0]


# --- stock list (info) --------------------------------------------------------------------



def test_info_is_fetched_once_a_month_and_keeps_only_its_market(tmp_path):
    dbp, con, fake, fetcher = run_env(tmp_path, INFO_ROUTES)
    con.execute("INSERT INTO px(date, code, close) VALUES('2026-11-24','1204',3.0)")
    con.commit()
    update.run(dbp, fetcher=fetcher, today="2026-11-26")
    assert dict(con.execute("select code, market from info")) == {"2327": "twse", "1204": "delisted"}
    assert con.execute("select delisted from info where code='1204'").fetchone()[0] == "2005-10-04"
    assert db.is_done(con, "info", "2026-11")
    update.run(dbp, fetcher=fetcher, today="2026-11-28")
    assert fake.count("TaiwanStockInfo") == 1 and fake.count("TaiwanStockDelisting") == 1
    update.run(dbp, fetcher=fetcher, today="2026-12-02")
    assert fake.count("TaiwanStockInfo") == 2


def test_info_failure_writes_nothing_and_no_complete_through(tmp_path):
    dbp, con, fake, fetcher = run_env(tmp_path, {**INFO_ROUTES, "TaiwanStockDelisting": json.dumps({"status": 402})})
    with pytest.raises(ValueError):
        update.run(dbp, fetcher=fetcher, today="2026-11-26")
    assert con.execute("select count(*) from info").fetchone()[0] == 0
    assert con.execute("select count(*) from done where stage='info'").fetchone()[0] == 0
    assert db.complete_through(con) is None


def test_revenue_history_failure_leaves_code_unmarked(tmp_path):
    dbp, con, fake, fetcher = run_env(tmp_path, {
        "MI_INDEX?date=20261124": PRICES_1124,
        "TaiwanStockMonthRevenue": json.dumps({"status": 402, "msg": "limit"})})
    with pytest.raises(ValueError):
        update.run(dbp, fetcher=fetcher, today="2026-11-26")
    assert con.execute("select count(*) from done where stage='rev'").fetchone()[0] == 0


def test_default_fetchers_use_per_host_pauses(tmp_path, monkeypatch):
    made = []
    real = update.Fetcher

    def spy(pause, *a, **k):
        made.append(pause)
        return real(pause, transport=FakeTransport({"TaiwanStockPrice": EMPTY, "TaiwanStockMonthRevenue": EMPTY,
                                                    "t187ap05_L": "[]", "": NODATA,
                                                    **INFO_ROUTES}), sleep=lambda s: None)
    monkeypatch.setattr(update, "Fetcher", spy)
    dbp, *_ = run_env(tmp_path, {})
    update.run(dbp, today="2026-11-26")
    assert made == [1.7, 12.5]


# --- gap refill ---------------------------------------------------------------------------

def _gap_db(tmp_path, rev, traded=("1101", "2330", "2327"), today="2026-11-26"):
    """Codes in `rev` have their history mark; `traded` codes have px rows on every trading day of 2026-11."""
    from helpers import bdays, bars
    days = bdays("2026-10-30", 20)
    px = [row for c in traded for row in bars(c, days, [30.0] * len(days))]
    from helpers import make_db
    dbp = make_db(tmp_path, px=px, rev=rev)
    con = db.connect(dbp, "twse")
    con.executemany("INSERT INTO tdays VALUES(?)", [(d,) for d in days])
    con.executemany("INSERT INTO done VALUES('rev',?,1)", [(c,) for c in {r[0] for r in rev}])
    con.commit()
    return con


def _months(code, first, last):
    """rev rows for months with k from `first` to `last` (k = ryear*12 + rmonth - 1)."""
    return [(code, k // 12, k % 12 + 1, 1.0) for k in range(first, last + 1)]


K_OCT = 2026 * 12 + 9          # published_k("2026-11-26")


def test_gap_in_the_middle_is_listed(tmp_path):
    rows = [r for r in _months("1101", K_OCT - 20, K_OCT) if r[2:3] != (3,) or r[1] != 2026]
    assert len(rows) == 20
    con = _gap_db(tmp_path, rows)
    assert revenue.codes_with_gaps(con, "2026-11-26") == ["1101"]


def test_lagging_last_month_on_a_trading_stock_is_listed(tmp_path):
    con = _gap_db(tmp_path, _months("1101", K_OCT - 20, K_OCT - 1))
    assert revenue.codes_with_gaps(con, "2026-11-26") == ["1101"]


def test_lagging_last_month_of_a_stopped_stock_is_not_listed(tmp_path):
    con = _gap_db(tmp_path, _months("1101", K_OCT - 20, K_OCT - 1), traded=("2330",))
    assert revenue.codes_with_gaps(con, "2026-11-26") == []


def test_complete_history_and_unmarked_codes_are_not_listed(tmp_path):
    con = _gap_db(tmp_path, _months("1101", K_OCT - 20, K_OCT) + _months("2330", K_OCT - 5, K_OCT - 2))
    con.execute("DELETE FROM done WHERE key='2330'")              # no history mark: needs history, not a refill
    con.commit()
    assert revenue.codes_with_gaps(con, "2026-11-26") == []


def test_each_hole_and_each_target_month_is_tried_once(tmp_path):
    hole = [r for r in _months("1101", K_OCT - 20, K_OCT - 1) if r[2] != 3]
    con = _gap_db(tmp_path, hole)
    assert revenue.gap_marks(con, "2026-11-26") == {"1101": ["1101-hole", f"1101-{K_OCT}"]}
    revenue.store(con, [], "finmind", mark="1101", gap_keys=["1101-hole", f"1101-{K_OCT}"])
    assert revenue.codes_with_gaps(con, "2026-11-26") == []
    assert con.execute("select count(*) from done where stage='revgap'").fetchone()[0] == 2
    # next month a new target exists; the old hole is never retried
    assert revenue.gap_marks(con, "2026-12-15")["1101"] == [f"1101-{K_OCT + 1}"]


def test_a_month_counts_as_published_from_the_11th(tmp_path):
    con = _gap_db(tmp_path, _months("1101", K_OCT - 20, K_OCT - 1))         # revenue through 2026-09
    assert revenue.codes_with_gaps(con, "2026-11-10") == []                # 2026-10 is not public yet
    assert revenue.codes_with_gaps(con, "2026-11-11") == ["1101"]          # public from the 11th


def test_empty_info_answer_is_not_stored_or_marked_and_is_retried(tmp_path, caplog):
    dbp, con, fake, fetcher = run_env(tmp_path, {"TaiwanStockInfo": EMPTY})
    con.executemany("INSERT INTO done VALUES(?, '2026-11-24', 1)", [("prices",), ("margin",), ("daytrade",)])
    con.commit()
    with caplog.at_level("WARNING", logger="twsig.update"):
        update.run(dbp, fetcher=fetcher, today="2026-11-26")
    assert any("TaiwanStockInfo" in r.message and r.levelname == "WARNING" for r in caplog.records)
    assert con.execute("select count(*) from info").fetchone()[0] == 0
    assert not db.is_done(con, "info", "2026-11")
    assert db.complete_through(con) == "2026-11-24"               # the stock list does not block the run
    fake.routes["TaiwanStockInfo"] = INFO_ROUTES["TaiwanStockInfo"]
    update.run(dbp, fetcher=fetcher, today="2026-11-27")
    assert db.is_done(con, "info", "2026-11") and con.execute("select count(*) from info").fetchone()[0] > 0


def test_empty_delisting_answer_leaves_the_old_list_and_is_retried(tmp_path, caplog):
    dbp, con, fake, fetcher = run_env(tmp_path, {"TaiwanStockDelisting": EMPTY})
    con.execute("INSERT INTO info VALUES('2327','old','twse','old',NULL)")
    con.commit()
    with caplog.at_level("WARNING", logger="twsig.update"):
        out = update.run(dbp, fetcher=fetcher, today="2026-11-26")
    assert any("TaiwanStockDelisting" in r.message for r in caplog.records) and out["info"] == 0
    assert con.execute("select name from info where code='2327'").fetchone()[0] == "old"
    assert not db.is_done(con, "info", "2026-11")
    fake.routes["TaiwanStockDelisting"] = INFO_ROUTES["TaiwanStockDelisting"]
    update.run(dbp, fetcher=fetcher, today="2026-11-27")
    assert db.is_done(con, "info", "2026-11")
    assert con.execute("select name from info where code='2327'").fetchone()[0] == "國巨*"
