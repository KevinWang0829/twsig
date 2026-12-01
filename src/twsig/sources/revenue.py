"""Monthly revenue (FinMind history, exchange open data) and the FinMind trading-day list."""
import re

from .. import db

FINMIND = "https://api.finmindtrade.com/api/v4/data"
HISTORY_START = "2004-01-01"
FIRST_TRADING_DAY = "2006-01-02"
OPENAPI_URLS = {
    "twse": "https://openapi.twse.com.tw/v1/opendata/t187ap05_L",
    "tpex": "https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap05_O",
}

# Field names of the open-data rows (checked against the recorded fixture).
YM_FIELD = "資料年月"                 # ROC year + month, e.g. "11510" = 2026-10
CODE_FIELD = "公司代號"
REVENUE_FIELD = "營業收入-當月營收"    # thousands of NT$

STOCK_CODE = re.compile(r"^[1-9]\d{3}$")
INSERT = {"finmind": "INSERT OR REPLACE INTO rev VALUES(?,?,?,?)",
          "openapi": "INSERT OR IGNORE INTO rev VALUES(?,?,?,?)"}


def finmind_url(dataset: str, data_id: str, start: str, end: str) -> str:
    return f"{FINMIND}?dataset={dataset}&data_id={data_id}&start_date={start}&end_date={end}"


def _finmind_data(payload: dict) -> list:
    if payload.get("status") != 200:
        raise ValueError(f"FinMind status {payload.get('status')!r}: {str(payload.get('msg'))[:80]}")
    return payload.get("data") or []


def parse_finmind(payload: dict) -> "list[tuple[str, int, int, float]]":
    """(code, ryear, rmonth, revenue in NT$) per FinMind TaiwanStockMonthRevenue row."""
    return [(r["stock_id"], int(r["revenue_year"]), int(r["revenue_month"]), float(r["revenue"]))
            for r in _finmind_data(payload) if r.get("revenue") is not None]


def parse_openapi(payload: "list[dict]") -> "list[tuple[str, int, int, float]]":
    """Same tuples from an open-data list; thousands become NT$; rows without a numeric revenue are skipped."""
    out = []
    for r in payload:
        ym = str(r.get(YM_FIELD, "")).strip()
        try:
            revenue = float(str(r.get(REVENUE_FIELD, "")).replace(",", "").strip()) * 1000
            ryear, rmonth = int(ym[:-2]) + 1911, int(ym[-2:])
        except ValueError:
            continue
        code = str(r.get(CODE_FIELD, "")).strip()
        if code and 1 <= rmonth <= 12:
            out.append((code, ryear, rmonth, revenue))
    return out


def parse_trading_days(payload: dict) -> "list[str]":
    return sorted({r["date"] for r in _finmind_data(payload)})


def codes_needing_history(con) -> "list[str]":
    codes = [c for (c,) in con.execute("SELECT DISTINCT code FROM px ORDER BY code")]
    return [c for c in codes
            if STOCK_CODE.match(c) and not c.startswith("91") and not db.is_done(con, "rev", c)]


RECENT_TRADING_DAYS = 20     # a lagging code must have traded within this many trading days


def gap_marks(con, today: str) -> "dict[str, list[str]]":
    """{code: done-mark keys ('revgap') to write} for codes with a history mark whose stored months have a gap.

    (a) a hole between the first and last stored month, tried once ever (key f"{code}-hole");
    (b) a last stored month before the latest published month while the code traded within the last
    20 trading days, tried once per target month k (key f"{code}-{k}"). Marks already written are left out.
    """
    from ..signals.revenue import published_k

    target = published_k(today)
    recent = [d for (d,) in con.execute("SELECT date FROM tdays WHERE date<=? ORDER BY date DESC LIMIT ?",
                                        (today, RECENT_TRADING_DAYS))]
    traded = set()
    if recent:
        traded = {c for (c,) in con.execute("SELECT DISTINCT code FROM px WHERE date>=? AND date<=?",
                                            (recent[-1], recent[0]))}
    done = {k for (k,) in con.execute("SELECT key FROM done WHERE stage='revgap'")}
    out = {}
    for code, first, last, n in con.execute(
            "SELECT code, min(ryear*12+rmonth-1), max(ryear*12+rmonth-1), count(*) FROM rev "
            "WHERE code IN (SELECT key FROM done WHERE stage='rev') GROUP BY code ORDER BY code"):
        keys = []
        if n < last - first + 1 and f"{code}-hole" not in done:
            keys.append(f"{code}-hole")
        if last < target and code in traded and f"{code}-{target}" not in done:
            keys.append(f"{code}-{target}")
        if keys:
            out[code] = keys
    return out


def codes_with_gaps(con, today: str) -> "list[str]":
    """Codes that `gap_marks` would refill today (sorted)."""
    return sorted(gap_marks(con, today))


def store(con, rows, source: str, mark: str = None, gap_keys: "list[str]" = ()) -> int:
    """Write rows (FinMind replaces, open data keeps what is there); return the new (code, year, month) count.

    `mark` is a code whose done-mark is written in the same transaction; `gap_keys` are 'revgap' keys.
    """
    rows = list(rows)
    before = con.execute("SELECT count(*) FROM rev").fetchone()[0]
    try:
        con.execute("BEGIN")
        con.executemany(INSERT[source], rows)
        if mark is not None:
            con.execute("INSERT OR REPLACE INTO done VALUES('rev',?,?)", (mark, len(rows)))
        con.executemany("INSERT OR REPLACE INTO done VALUES('revgap',?,?)", [(k, len(rows)) for k in gap_keys])
        con.commit()
    except BaseException:
        con.rollback()
        raise
    return con.execute("SELECT count(*) FROM rev").fetchone()[0] - before
