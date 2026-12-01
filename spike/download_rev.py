"""Throwaway: monthly revenue per stock from FinMind (free tier, ~288 requests/hour). Resumable.

Usage: python3 download_rev.py <db_path>
"""
import json, re, sqlite3, sys, time, urllib.request, datetime

DB = sys.argv[1]
UA = "Mozilla/5.0 (research-client)"
API = "https://api.finmindtrade.com/api/v4/data"
PAUSE = 12.5

con = sqlite3.connect(DB, timeout=60)
con.executescript("""
CREATE TABLE IF NOT EXISTS rev(code TEXT, ryear INTEGER, rmonth INTEGER, revenue REAL,
  PRIMARY KEY(code, ryear, rmonth)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS info(code TEXT PRIMARY KEY, name TEXT, market TEXT, industry TEXT, delisted TEXT) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS done(stage TEXT, key TEXT, n INTEGER, PRIMARY KEY(stage, key)) WITHOUT ROWID;
""")


def log(*a):
    print(datetime.datetime.now().strftime("%H:%M:%S"), *a, flush=True)


_last = [0.0]


def get(params):
    fails = 0
    while True:
        wait = PAUSE - (time.time() - _last[0])
        if wait > 0:
            time.sleep(wait)
        _last[0] = time.time()
        try:
            req = urllib.request.Request(API + "?" + params, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=60) as r:
                d = json.loads(r.read())
            if d.get("status") == 200:
                return d.get("data", [])
            raise ValueError(str(d.get("msg"))[:80])
        except Exception as e:
            fails += 1
            back = min(1800, 60 * 2 ** min(fails, 5))
            log("problem", type(e).__name__, str(e)[:80], "-> sleep", back)
            time.sleep(back)
            if fails >= 10:
                raise


CODE = re.compile(r"^[1-9]\d{3}$")
if not con.execute("SELECT 1 FROM done WHERE stage='info'").fetchone():
    for r in get("dataset=TaiwanStockInfo"):
        c = r["stock_id"]
        if CODE.match(c) and not c.startswith("91") and r.get("type") == "twse":
            con.execute("INSERT OR REPLACE INTO info VALUES(?,?,?,?,NULL)",
                        (c, r.get("stock_name"), "twse", r.get("industry_category")))
    for r in get("dataset=TaiwanStockDelisting"):
        c = r["stock_id"]
        if CODE.match(c) and not c.startswith("91"):
            con.execute("INSERT INTO info VALUES(?,?,?,?,?) ON CONFLICT(code) DO UPDATE SET delisted=excluded.delisted",
                        (c, r.get("stock_name"), "delisted", None, r.get("date")))
    con.execute("INSERT OR REPLACE INTO done VALUES('info','all',0)")
    con.commit()

codes = [r[0] for r in con.execute("SELECT code FROM info ORDER BY market DESC, code")]
todo = [c for c in codes if not con.execute("SELECT 1 FROM done WHERE stage='rev' AND key=?", (c,)).fetchone()]
log("revenue todo", len(todo), "of", len(codes))
for i, c in enumerate(todo):
    data = get(f"dataset=TaiwanStockMonthRevenue&data_id={c}&start_date=2004-01-01&end_date=2026-11-24")
    con.executemany("INSERT OR REPLACE INTO rev VALUES(?,?,?,?)",
                    [(c, r["revenue_year"], r["revenue_month"], r["revenue"]) for r in data])
    con.execute("INSERT OR REPLACE INTO done VALUES('rev',?,?)", (c, len(data)))
    con.commit()
    if i % 50 == 0:
        log("rev", c, len(data), "remaining", len(todo) - i - 1)
log("ALL DONE revenue")
