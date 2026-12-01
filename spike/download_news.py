"""Throwaway: Taiwan-stock news headlines (titles only, no article text) into SQLite. Resumable.

Usage: python3 download_news.py <db_path>
"""
import json, sqlite3, sys, time, urllib.request, datetime

DB = sys.argv[1]
UA = "Mozilla/5.0 (research-client)"
API = "https://api.cnyes.com/media/api/v1/newslist/category/tw_stock"
START = datetime.date(2013, 7, 1)
END = datetime.date(2026, 11, 24)
PAUSE = 0.8
TZ = datetime.timezone(datetime.timedelta(hours=8))

con = sqlite3.connect(DB, timeout=60)
con.executescript("""
CREATE TABLE IF NOT EXISTS news(id INTEGER PRIMARY KEY, ts INTEGER, title TEXT, tags TEXT) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS done(stage TEXT, key TEXT, n INTEGER, PRIMARY KEY(stage, key)) WITHOUT ROWID;
""")


def log(*a):
    print(datetime.datetime.now().strftime("%H:%M:%S"), *a, flush=True)


_last = [0.0]


def fetch(url):
    fails = 0
    while True:
        wait = PAUSE - (time.time() - _last[0])
        if wait > 0:
            time.sleep(wait)
        _last[0] = time.time()
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=40) as r:
                d = json.loads(r.read().decode("utf-8", "replace"))
            it = d.get("items")
            if not isinstance(it, dict) or "data" not in it:
                raise ValueError("unexpected body " + str(d)[:80])
            return it
        except Exception as e:
            fails += 1
            back = min(900, 15 * 2 ** min(fails, 6))
            log("fetch problem", type(e).__name__, str(e)[:80], "-> sleep", back, "s")
            time.sleep(back)
            if fails >= 12:
                raise


def ts(d, end=False):
    t = datetime.time(23, 59, 59) if end else datetime.time(0, 0, 0)
    return int(datetime.datetime.combine(d, t, TZ).timestamp())


weeks = []
d = START
while d <= END:
    weeks.append((d, min(d + datetime.timedelta(days=6), END)))
    d += datetime.timedelta(days=7)
todo = [w for w in weeks if not con.execute("SELECT 1 FROM done WHERE stage='news' AND key=?", (w[0].isoformat(),)).fetchone()]
log("news weeks todo", len(todo), "of", len(weeks))
def save(rows):
    con.executemany("INSERT OR REPLACE INTO news VALUES(?,?,?,?)",
                    [(int(r["newsId"]), int(r["publishAt"]), (r.get("title") or "").strip(),
                      ",".join(m.get("code", "") for m in (r.get("market") or []))) for r in rows])


def grab_day(d):
    """All items published on one calendar day. The API rounds any window to whole days and allows at most
    30 pages, so a day is the smallest unit that can be asked for."""
    t0, t1 = ts(d), ts(d, True)
    it = fetch(f"{API}?startAt={t0}&endAt={t1}&limit=30&page=1")
    total, last = int(it.get("total") or 0), int(it.get("last_page") or 0)
    if last > 30:
        log("day over page limit", d, "total", total, "last_page", last)
        last = 30
    rows = it.get("data") or []
    ids = {int(r["newsId"]) for r in rows}
    save(rows)
    page = 1
    while rows and page < last:
        page += 1
        it = fetch(f"{API}?startAt={t0}&endAt={t1}&limit=30&page={page}")
        rows = it.get("data") or []
        ids |= {int(r["newsId"]) for r in rows}
        save(rows)
    if len(ids) != total:
        log("count differs", d, "distinct", len(ids), "total", total)
    return len(ids)


def grab(a, b):
    got, d = 0, a
    while d <= b:
        got += grab_day(d)
        d += datetime.timedelta(days=1)
    return got


for i, (a, b) in enumerate(reversed(todo)):                  # newest first
    got = grab(a, b)
    con.execute("INSERT OR REPLACE INTO done VALUES('news',?,?)", (a.isoformat(), got))
    con.commit()
    if i % 20 == 0:
        log("news week", a, "items", got, "remaining weeks", len(todo) - i - 1)
log("ALL DONE news")
