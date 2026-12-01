"""Throwaway research downloader: TWSE bulk-by-date data into SQLite. Resumable.

Usage: python3 download.py <db_path> [stage ...]
Stages (run in the order given; default all): actions prices margin inst daytrade
"""
import json, re, sqlite3, sys, time, urllib.request, urllib.error, datetime

DB = sys.argv[1]
STAGES = sys.argv[2:] or ["actions", "prices", "margin", "inst", "daytrade"]
UA = "Mozilla/5.0 (research-client)"
START = "2006-01-02"
END = "2026-11-24"
PAUSE = 1.7          # seconds between requests to the same host
TW = "https://www.twse.com.tw/rwd/zh"

con = sqlite3.connect(DB, timeout=60)
con.executescript("""
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS px(date TEXT, code TEXT, open REAL, high REAL, low REAL, close REAL,
  vol INTEGER, val INTEGER, sign TEXT, chg REAL, PRIMARY KEY(date, code)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS idx(date TEXT, name TEXT, close REAL, PRIMARY KEY(date, name)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS margin(date TEXT, code TEXT, mbuy INTEGER, msell INTEGER, mrepay INTEGER,
  mbal INTEGER, sbal INTEGER, PRIMARY KEY(date, code)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS margin_mkt(date TEXT, item TEXT, prev INTEGER, bal INTEGER, PRIMARY KEY(date, item)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS inst(date TEXT, code TEXT, f_net INTEGER, it_net INTEGER, d_net INTEGER,
  PRIMARY KEY(date, code)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS dt(date TEXT, code TEXT, shares INTEGER, PRIMARY KEY(date, code)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS actions(date TEXT, code TEXT, kind TEXT, before REAL, ref REAL,
  PRIMARY KEY(date, code, kind)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS done(stage TEXT, key TEXT, n INTEGER, PRIMARY KEY(stage, key)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS tdays(date TEXT PRIMARY KEY) WITHOUT ROWID;
""")


def log(*a):
    print(datetime.datetime.now().strftime("%H:%M:%S"), *a, flush=True)


def num(s, cast=float):
    if s is None:
        return None
    s = re.sub(r"<[^>]*>", "", str(s)).replace(",", "").strip()
    if s in ("", "--", "---", "X", "N/A"):
        return None
    try:
        return cast(float(s))
    except ValueError:
        return None


_last = [0.0]


def fetch(url):
    """GET json with pacing and backoff. Returns dict, or None when the server says 'no data'."""
    fails = 0
    while True:
        wait = PAUSE - (time.time() - _last[0])
        if wait > 0:
            time.sleep(wait)
        _last[0] = time.time()
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=40) as r:
                raw = r.read().decode("utf-8", "replace")
            d = json.loads(raw)
            stat = str(d.get("stat", ""))
            if stat == "OK":
                return d
            if "沒有符合" in stat or "查詢日期" in stat or "No Data" in stat or "請重新查詢" in stat:
                return None
            raise ValueError("stat=" + stat[:60])
        except Exception as e:  # blocked, timeout, bad json
            fails += 1
            back = min(900, 20 * 2 ** min(fails, 6))
            log("fetch problem", type(e).__name__, str(e)[:80], "-> sleep", back, "s")
            time.sleep(back)
            if fails >= 12:
                log("giving up on", url)
                raise


def is_done(stage, key):
    return con.execute("SELECT 1 FROM done WHERE stage=? AND key=?", (stage, key)).fetchone() is not None


def mark(stage, key, n):
    con.execute("INSERT OR REPLACE INTO done VALUES(?,?,?)", (stage, key, n))
    con.commit()


def trading_days():
    rows = [r[0] for r in con.execute("SELECT date FROM tdays ORDER BY date")]
    if rows and rows[-1] >= END:
        return rows
    url = ("https://api.finmindtrade.com/api/v4/data?dataset=TaiwanStockPrice&data_id=2330"
           f"&start_date={START}&end_date={END}")
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as r:
        data = json.loads(r.read())["data"]
    days = sorted({x["date"] for x in data})
    con.executemany("INSERT OR IGNORE INTO tdays VALUES(?)", [(d,) for d in days])
    con.commit()
    log("trading days", len(days), days[0], days[-1])
    return days


def roc_to_iso(s):
    m = re.match(r"\s*(\d{2,3})\D+(\d{1,2})\D+(\d{1,2})", s)
    return f"{int(m.group(1)) + 1911:04d}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"


def stage_actions():
    # ex-dividend / ex-right reference prices, month by month
    y, m = int(START[:4]), int(START[5:7])
    while (y, m) <= (int(END[:4]), int(END[5:7])):
        key = f"exr-{y}{m:02d}"
        if not is_done("actions", key):
            last = (datetime.date(y + (m == 12), m % 12 + 1, 1) - datetime.timedelta(days=1)).day
            d = fetch(f"{TW}/exRight/TWT49U?startDate={y}{m:02d}01&endDate={y}{m:02d}{last:02d}&response=json")
            rows = []
            for r in (d or {}).get("data", []):
                b, ref = num(r[3]), num(r[4])
                if b and ref:
                    rows.append((roc_to_iso(r[0]), r[1].strip(), "exr", b, ref))
            con.executemany("INSERT OR REPLACE INTO actions VALUES(?,?,?,?,?)", rows)
            mark("actions", key, len(rows))
        m += 1
        if m == 13:
            y, m = y + 1, 1
    for y in range(int(START[:4]), int(END[:4]) + 1):
        for kind, path in (("red", "reducation/TWTAUU"), ("par", "change/TWTB8U")):
            key = f"{kind}-{y}"
            if is_done("actions", key):
                continue
            d = fetch(f"{TW}/{path}?startDate={y}0101&endDate={y}1231&response=json")
            rows = []
            for r in (d or {}).get("data", []):
                b, ref = num(r[3]), num(r[4])
                if b and ref:
                    rows.append((roc_to_iso(r[0]), r[1].strip(), kind, b, ref))
            con.executemany("INSERT OR REPLACE INTO actions VALUES(?,?,?,?,?)", rows)
            mark("actions", key, len(rows))
    log("actions done", con.execute("SELECT kind,count(*) FROM actions GROUP BY kind").fetchall())


CODE = re.compile(r"^\d{4}$")
IDX_NAMES = ("發行量加權股價指數", "發行量加權股價報酬指數")


def do_prices(day):
    d = fetch(f"{TW}/afterTrading/MI_INDEX?date={day.replace('-', '')}&type=ALLBUT0999&response=json")
    if d is None:
        return 0
    rows, irows = [], []
    for t in d.get("tables", []):
        data = t.get("data") or []
        fields = t.get("fields") or []
        if fields and "證券代號" in fields[0] and "收盤價" in fields:
            ix = {f: i for i, f in enumerate(fields)}
            for r in data:
                code = r[0].strip()
                if not CODE.match(code):
                    continue
                sign = re.sub(r"<[^>]*>", "", r[ix["漲跌(+/-)"]]).strip()
                rows.append((day, code, num(r[ix["開盤價"]]), num(r[ix["最高價"]]), num(r[ix["最低價"]]),
                             num(r[ix["收盤價"]]), num(r[ix["成交股數"]], int), num(r[ix["成交金額"]], int),
                             sign, num(r[ix["漲跌價差"]])))
        else:
            for r in data:
                if r and str(r[0]).strip() in IDX_NAMES:
                    irows.append((day, str(r[0]).strip(), num(r[1])))
    con.executemany("INSERT OR REPLACE INTO px VALUES(?,?,?,?,?,?,?,?,?,?)", rows)
    con.executemany("INSERT OR REPLACE INTO idx VALUES(?,?,?)", irows)
    return len(rows)


def do_margin(day):
    d = fetch(f"{TW}/marginTrading/MI_MARGN?date={day.replace('-', '')}&selectType=ALL&response=json")
    if d is None:
        return 0
    rows, mrows = [], []
    for t in d.get("tables", []):
        data = t.get("data") or []
        fields = t.get("fields") or []
        if fields and fields[0] == "項目":
            for r in data:
                mrows.append((day, r[0].strip(), num(r[4], int), num(r[5], int)))
        elif fields and fields[0] in ("代號", "股票代號"):
            for r in data:
                code = r[0].strip()
                if CODE.match(code):
                    rows.append((day, code, num(r[2], int), num(r[3], int), num(r[4], int),
                                 num(r[6], int), num(r[12], int)))
    con.executemany("INSERT OR REPLACE INTO margin VALUES(?,?,?,?,?,?,?)", rows)
    con.executemany("INSERT OR REPLACE INTO margin_mkt VALUES(?,?,?,?)", mrows)
    return len(rows)


def do_inst(day):
    d = fetch(f"{TW}/fund/T86?date={day.replace('-', '')}&selectType=ALLBUT0999&response=json")
    if d is None:
        return 0
    fields = d.get("fields") or []
    ix = {f: i for i, f in enumerate(fields)}

    def col(*names):
        for n in names:
            if n in ix:
                return ix[n]
        return None
    fi = col("外陸資買賣超股數(不含外資自營商)", "外資買賣超股數")
    ii = col("投信買賣超股數")
    di = col("自營商買賣超股數")
    rows = []
    for r in d.get("data", []):
        code = r[0].strip()
        if CODE.match(code):
            rows.append((day, code, num(r[fi], int) if fi is not None else None,
                         num(r[ii], int) if ii is not None else None,
                         num(r[di], int) if di is not None else None))
    con.executemany("INSERT OR REPLACE INTO inst VALUES(?,?,?,?,?)", rows)
    return len(rows)


def do_daytrade(day):
    d = fetch(f"{TW}/dayTrading/TWTB4U?date={day.replace('-', '')}&selectType=All&response=json")
    if d is None:
        return 0
    rows = []
    for t in d.get("tables", []):
        fields = t.get("fields") or []
        if fields and fields[0] == "證券代號":
            for r in t.get("data") or []:
                code = r[0].strip()
                if CODE.match(code):
                    rows.append((day, code, num(r[3], int)))
    con.executemany("INSERT OR REPLACE INTO dt VALUES(?,?,?)", rows)
    return len(rows)


BY_DAY = {"prices": (do_prices, START), "margin": (do_margin, START),
          "inst": (do_inst, "2012-05-02"), "daytrade": (do_daytrade, "2014-01-06")}


def run_by_day(stage):
    fn, first = BY_DAY[stage]
    days = [d for d in trading_days() if d >= first]
    todo = [d for d in days if not is_done(stage, d)]
    log(stage, "todo", len(todo), "of", len(days))
    for i, day in enumerate(reversed(todo)):       # newest first
        n = fn(day)
        mark(stage, day, n)
        if i % 100 == 0:
            log(stage, day, "rows", n, "remaining", len(todo) - i - 1)
    log(stage, "complete")


for st in STAGES:
    if st == "actions":
        stage_actions()
    else:
        run_by_day(st)
log("ALL DONE", STAGES)
