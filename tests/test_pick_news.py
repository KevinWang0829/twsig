import datetime
import json
import sqlite3

import pandas as pd
import pytest

from helpers import FIXTURES, FakeTransport

from twsig.fetch import Fetcher
from twsig.pick import news, store

TZ = datetime.timezone(datetime.timedelta(hours=8))


def stamp(day, hour=12):
    y, m, d = map(int, day.split("-"))
    return int(datetime.datetime(y, m, d, hour, tzinfo=TZ).timestamp())


def make_news(path, rows):
    con = store.connect(path, store.NEWS_SCHEMA)
    con.executemany("INSERT OR REPLACE INTO news VALUES(?,?,?,?)", rows)
    con.commit()
    con.close()


def test_import_spike_is_idempotent(tmp_path):
    src, dst = tmp_path / "src.db", tmp_path / "dst.db"
    make_news(src, [(1, stamp("2020-01-02"), "a", ""), (2, stamp("2020-01-03"), "b", "2330")])
    assert news.import_spike(src, dst) == 2
    assert news.import_spike(src, dst) == 0
    con = sqlite3.connect(dst)
    assert con.execute("SELECT count(*) FROM news").fetchone()[0] == 2
    assert con.execute("SELECT tags FROM news WHERE id=2").fetchone()[0] == "2330"


def test_matcher_strips_suffixes_and_prefers_the_longest_name():
    m = news.matcher({"1101": "統一", "2912": "統一超", "3008": "大立光*", "8454": "富邦媒-KY",
                      "6446": "藥華藥-創", "2330": "台積電"}, None)
    assert m("統一超 開出新店") == {"2912"}
    assert m("統一 配息 統一超 也配") == {"1101", "2912"}
    assert m("大立光 與 富邦媒 與 藥華藥") == {"3008", "8454", "6446"}
    assert m("法說會 (2330 之外") == {"2330"}
    assert m("代號 (9999 不存在") == set()


def test_matcher_drops_names_the_site_tags_less_than_half_the_time():
    names = {"1000": "世界", "2000": "鴻海"}
    tagged = pd.DataFrame({"title": ["世界 新聞", "世界 又來", "鴻海 營收", "鴻海 法說"],
                           "tags": ["", "9999", "2000", "2000,1"]})
    m = news.matcher(names, tagged)
    assert m("世界 變動") == set()
    assert m("鴻海 變動") == {"2000"}
    tagged_half = pd.DataFrame({"title": ["世界 a", "世界 b"], "tags": ["1000", "9"]})
    assert news.matcher(names, tagged_half)("世界") == {"1000"}  # exactly 50% stays


def test_daily_counts_moves_weekend_news_to_monday_and_counts_a_title_once(tmp_path):
    db = tmp_path / "n.db"
    make_news(db, [
        (1, stamp("2019-03-02"), "鴻海 新廠", ""),           # Saturday -> Monday 03-04
        (2, stamp("2019-03-04", 20), "鴻海 新廠", ""),       # same title again: ignored
        (3, stamp("2019-03-04", 20), "鴻海 與 台積電 合作", ""),  # after the close counts on the day
        (4, stamp("2019-03-05"), "鴻海 擴產", ""),
        (5, stamp("2019-03-09"), "鴻海 太晚", ""),            # after the last session: dropped
        (6, stamp("2019-02-20"), "鴻海 太早", ""),            # before the first session: dropped
    ])
    sessions = pd.DatetimeIndex(["2019-03-01", "2019-03-04", "2019-03-05"])
    out = news.daily_counts(db, {"2317": "鴻海", "2330": "台積電"}, sessions)
    assert list(out.index) == list(sessions)
    assert set(out.columns) == {"2317", "2330"}
    assert out["2317"].tolist() == [0, 2, 1]
    assert out["2330"].tolist() == [0, 1, 0]
    assert all(str(t).startswith("int") for t in out.dtypes.astype(str))


def day_body(n_items):
    return json.dumps({"items": {"total": n_items, "last_page": 1, "data": [
        {"newsId": i, "title": f"t{i}", "publishAt": 1, "market": []} for i in range(n_items)]}})


def test_update_fetches_one_day_at_a_time(tmp_path):
    db = tmp_path / "n.db"
    make_news(db, [(1, stamp("2026-11-20"), "x", "")])
    t = FakeTransport({"api.cnyes.com": (FIXTURES / "cnyes_newslist.json").read_text(encoding="utf-8")})
    f = Fetcher(0.8, transport=t, sleep=lambda s: None, clock=lambda: 0.0)
    res = news.update(db, "2026-11-22", fetcher=f)
    starts = [u.split("startAt=")[1].split("&")[0] for u in t.calls]
    assert starts == [str(stamp(d, 0)) for d in ("2026-11-19", "2026-11-20", "2026-11-21", "2026-11-22")]
    assert all("limit=30&page=1" in u and "endAt=" in u for u in t.calls)
    assert all(u.startswith("https://api.cnyes.com/media/api/v1/newslist/category/tw_stock?") for u in t.calls)
    assert f.pause == 0.8 and res["days"] == 4
    con = sqlite3.connect(db)
    assert con.execute("SELECT title, tags FROM news WHERE id=5001").fetchone() == ("台積電(2330)法說會 展望樂觀", "2330")


def test_update_pages_through_a_busy_day(tmp_path):
    db = tmp_path / "n.db"
    make_news(db, [(1, stamp("2026-11-20"), "x", "")])
    body = lambda p: json.dumps({"items": {"total": 2, "last_page": 2, "data": [
        {"newsId": 100 + p, "title": f"p{p}", "publishAt": stamp("2026-11-20"), "market": []}]}})
    t = FakeTransport({"page=1": body(1), "page=2": body(2)})
    f = Fetcher(0.8, transport=t, sleep=lambda s: None, clock=lambda: 0.0)
    res = news.update(db, "2026-11-20", fetcher=f)
    assert t.count("page=2") == 2 and res["fetched"] == 4  # days 19 and 20, two pages each


def test_update_stops_when_the_site_blocks(tmp_path):
    import urllib.error
    db = tmp_path / "n.db"
    make_news(db, [(1, stamp("2026-11-20"), "x", "")])
    err = urllib.error.HTTPError("u", 429, "Too Many", None, None)
    f = Fetcher(0.8, transport=FakeTransport({"api.cnyes.com": err}), sleep=lambda s: None, clock=lambda: 0.0)
    with pytest.raises(news.Blocked):
        news.update(db, "2026-11-21", fetcher=f)
