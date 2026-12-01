"""Taipei Exchange (TPEx, 櫃買中心) report URLs and parsers for listed OTC (上櫃) stocks.

Endpoints, field names, units and first dates were checked against live answers on
2026-11-26; docs/data-sources.md records what was seen. Rows have the same columns as
the twse parsers' rows; TPEx has no index rows and no market-wide margin rows.
"""
import re
from html.parser import HTMLParser

from .twse import INSERTS, NotPublished, keeps_extra, num

TP = "https://www.tpex.org.tw/www/zh-tw"

# First date of each by-day stage (margin and the day quotes start 2007-01-02; daytrade 2014-01-06).
FIRST = {"prices": "2007-01-02", "margin": "2007-01-02", "daytrade": "2014-01-06"}
ACTIONS_FIRST = "2007-01"
QUOTES_FIRST = "2007-04-23"     # dailyQuotes; 2007-01-02..2007-04-20 only from dailyQuotesHis
EXR_FIRST = "20080101"          # exDailyQ; earlier months only from exDailyQHis (no close-before column)


def _slash(d: str) -> str:
    """'2026-11-25' or '20261125' -> '2026/11/25' (any other date format makes TPEx answer with today)."""
    d = d.replace("-", "")
    return f"{d[:4]}/{d[4:6]}/{d[6:8]}"


def _quotes_url(day):
    action = "dailyQuotesHis" if day < QUOTES_FIRST else "dailyQuotes"
    return f"{TP}/afterTrading/{action}?date={_slash(day)}&response=json"


def _exr_url(start, end):
    if start < EXR_FIRST:
        return f"{TP}/bulletin/exDailyQHis?startDate={_slash(start)}&endDate={_slash(end)}&code=&response=json"
    return f"{TP}/bulletin/exDailyQ?startDate={_slash(start)}&endDate={_slash(end)}&response=json"


URLS = {
    "prices": _quotes_url,
    "margin": lambda day: f"{TP}/margin/balance?date={_slash(day)}&response=json",
    "daytrade": lambda day: f"{TP}/intraday/stat?type=Daily&date={_slash(day)}&response=json",
    "exr": _exr_url,
    "red": lambda start, end: f"{TP}/bulletin/revivt?startDate={_slash(start)}&endDate={_slash(end)}&response=json",
    "par": lambda start, end: f"{TP}/bulletin/pvChgRslt?startDate={_slash(start)}&endDate={_slash(end)}&response=json",
}

_CODE = re.compile(r"^\d{4}$")
_CHANGE = re.compile(r"[+-]?\d+(\.\d+)?")
# Column index -> header text, for the columns the price parser reads (same in both quote reports).
PRICE_COLS = {0: "代號", 2: "收盤", 3: "漲跌", 4: "開盤", 5: "最高", 6: "最低", 8: "成交股數", 9: "成交金額(元)"}
MARGIN_COLS = {0: "代號", 3: "資買", 4: "資賣", 5: "現償", 6: "資餘額", 14: "券餘額"}
DT_SHARES = "當日沖銷交易成交股數"
# Column index -> header text for the action reports: date, code, close before, reference price.
ACTION_COLS = {
    "exr": {0: "除權息日期", 1: "代號", 3: "除權息前收盤價", 4: "除權息參考價"},
    "exr-his": {0: "除權除息交易日", 1: "股票代號", 4: "除權參考價"},
    "red": {0: "恢復買賣日期", 1: "股票代號", 3: "最後交易日之收盤價格", 4: "減資恢復買賣開始日參考價格"},
    "par": {0: "恢復買賣日期", 1: "證券代號", 3: "最後交易日之收盤價格", 4: "恢復買賣開始參考價"},
}


def _clean(s) -> str:
    return re.sub(r"\s", "", str(s))


def _has_cols(fields, cols) -> bool:
    return all(i < len(fields) and _clean(fields[i]) == name for i, name in cols.items())


def is_ok(payload: dict) -> bool:
    return str(payload.get("stat", "")).lower() == "ok"


def is_no_data(payload: dict) -> bool:
    """TPEx says "no data" with stat ok and only empty tables (dailyQuotesHis: no html at all)."""
    if not is_ok(payload) or "html" in payload:
        return False
    if "tables" not in payload:
        return set(payload) <= {"date", "stat"}
    return all(not (t.get("data") or []) for t in payload["tables"])


def split_change(s: str):
    """TPEx's single change column -> (sign, chg) in the vocabulary of twse rows; text such as 除息 -> ("X", None)."""
    t = _clean(s)
    if not _CHANGE.fullmatch(t):
        return "X", None
    v = abs(float(t))
    if v == 0:
        return "", 0.0
    if t[0] not in "+-":
        return "X", None                     # unsigned non-zero change: direction unknown
    return t[0], v


def _price(s):
    """Price cell: limit marks (♁ up, ☉ down) and padding dropped; 0.00 (no trade before 2011) -> None."""
    v = num(re.sub(r"[^\d.,]", "", str(s)))
    return v or None


def check_date(day, payload):
    """Raise NotPublished unless the answer is for `day` (TPEx serves today's data for a date it cannot read)."""
    got = str(payload.get("date", ""))
    if got != day.replace("-", ""):
        raise NotPublished(f"answer is for {got[:20]!r}, asked for {day}")
    if "html" in payload:                    # dailyQuotesHis also prints the trading date in its HTML
        m = re.search(r"(\d{2,3})年(\d{1,2})月(\d{1,2})日", payload["html"])
        if m is None or _iso("/".join(m.groups())) != day:
            raise NotPublished(f"dailyQuotesHis HTML is not for {day}")


class _Rows(HTMLParser):
    """Cell texts of every <tr> in an HTML document."""

    def __init__(self):
        super().__init__()
        self.rows, self._row, self._cell = [], None, None

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self._row = []
        elif tag in ("td", "th") and self._row is not None:
            self._cell = []

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self._cell is not None and self._row is not None:
            self._row.append("".join(self._cell).strip())
            self._cell = None
        elif tag == "tr" and self._row is not None:
            self.rows.append(self._row)
            self._row = None

    def handle_data(self, data):
        if self._cell is not None:
            self._cell.append(data)


def _his_tables(payload):
    """dailyQuotesHis wraps the old report's HTML; return it as one (fields, data) table."""
    p = _Rows()
    p.feed(payload["html"])
    head = next((r for r in p.rows if r and _clean(r[0]) == "代號"), None)
    if head is None:
        return []
    return [(head, [r for r in p.rows if len(r) == len(head) and r is not head])]


def _price_row(day, r):
    sign, chg = split_change(r[3])
    return (day, r[0].strip(), _price(r[4]), _price(r[5]), _price(r[6]), _price(r[2]),
            num(r[8], int), num(r[9], int), sign, chg)


def parse_prices(day, payload):
    """All four-digit codes of the quote report (上櫃股票 and 管理股票 tables); vol in shares, val in NT$."""
    check_date(day, payload)
    if "html" in payload:
        tables = _his_tables(payload)
    else:
        tables = [(t.get("fields") or [], t.get("data") or []) for t in payload.get("tables") or []]
    tables = [(f, d) for f, d in tables if f and _clean(f[0]) == "代號"]
    if not tables:
        raise NotPublished("prices: no stock table")
    rows = []
    for fields, data in tables:
        if not _has_cols(fields, PRICE_COLS):
            raise NotPublished("prices: stock table lacks columns")
        for r in data:
            if _CODE.match(r[0].strip()):
                if len(r) <= max(PRICE_COLS):
                    raise NotPublished(f"prices: row has {len(r)} columns")
                rows.append(_price_row(day, r))
    return rows


def parse_extra(day, payload):
    """(day, code, name, close) of the quote rows that have a close and whose code `twse.keeps_extra`
    accepts (ETFs 00xxxx, ETNs 02xxxx, preferred shares like 2881A); warrants and the like are left out."""
    check_date(day, payload)
    if "html" in payload:
        tables = _his_tables(payload)
    else:
        tables = [(t.get("fields") or [], t.get("data") or []) for t in payload.get("tables") or []]
    rows = []
    for fields, data in tables:
        if not fields or _clean(fields[0]) != "代號" or not _has_cols(fields, PRICE_COLS):
            continue
        for r in data:
            code = r[0].strip()
            if keeps_extra(code) and len(r) > max(PRICE_COLS) and _price(r[2]) is not None:
                rows.append((day, code, r[1].strip(), _price(r[2])))
    return rows


def parse_margin(day, payload):
    """(day, code, 資買, 資賣, 現償, 資餘額, 券餘額), all in lots (張) like the twse rows."""
    check_date(day, payload)
    tables = [t for t in payload.get("tables") or [] if (t.get("fields") or [""])[0] == "代號"]
    if not tables:
        raise NotPublished("margin: no stock table")
    rows = []
    for t in tables:
        if not _has_cols(t["fields"], MARGIN_COLS):
            raise NotPublished("margin: stock table lacks columns")
        for r in t.get("data") or []:
            if _CODE.match(r[0].strip()):
                if len(r) <= max(MARGIN_COLS):
                    raise NotPublished(f"margin: row has {len(r)} columns")
                rows.append((day, r[0].strip(), num(r[3], int), num(r[4], int), num(r[5], int),
                             num(r[6], int), num(r[14], int)))
    return rows


def parse_daytrade(day, payload):
    """(day, code, day-trade shares); the shares column moved when a 註記 column was added, so find it by name."""
    check_date(day, payload)
    tables = [t for t in payload.get("tables") or [] if (t.get("fields") or [""])[0] == "證券代號"]
    if not tables:
        raise NotPublished("daytrade: no stock table")
    rows = []
    for t in tables:
        fields = [_clean(f) for f in t["fields"]]
        if DT_SHARES not in fields:
            raise NotPublished("daytrade: stock table lacks the shares column")
        i = fields.index(DT_SHARES)
        for r in t.get("data") or []:
            if _CODE.match(r[0].strip()):
                if len(r) <= i:
                    raise NotPublished(f"daytrade: row has {len(r)} columns")
                rows.append((day, r[0].strip(), num(r[i], int)))
    return rows


def _iso(s: str) -> str:
    """ROC date '115/07/16' or '1140113' -> ISO."""
    m = re.fullmatch(r"(\d{2,3})/(\d{1,2})/(\d{1,2})", s.strip()) or re.fullmatch(r"(\d{2,3})(\d{2})(\d{2})", s.strip())
    if not m:
        raise ValueError(f"unexpected date {s!r}")
    return f"{int(m.group(1)) + 1911:04d}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"


def parse_actions(kind, payload):
    """(date, code, kind, before, ref); exDailyQHis (before 2008) has no close-before column, so before is None."""
    rows = []
    for t in payload.get("tables") or []:
        fields = t.get("fields") or []
        if kind == "exr" and _has_cols(fields, ACTION_COLS["exr-his"]):
            cols = ACTION_COLS["exr-his"]
        elif _has_cols(fields, ACTION_COLS[kind]):
            cols = ACTION_COLS[kind]
        else:
            raise NotPublished(f"{kind}: table lacks columns")
        for r in t.get("data") or []:
            code = r[1].strip()
            if not _CODE.match(code):
                continue
            before = num(r[3]) if 3 in cols else None
            ref = num(r[4])
            if ref and (before or 3 not in cols):
                rows.append((_iso(r[0]), code, kind, before, ref))
    return rows


def _verified_close(con, code, date):
    """The code's last close before `date`, if the prices stage holds every trading day since (n > 0)."""
    hit = con.execute("SELECT date, close FROM px WHERE code=? AND date<? AND close IS NOT NULL "
                      "ORDER BY date DESC LIMIT 1", (code, date)).fetchone()
    if hit is None:
        return None
    gaps = con.execute("SELECT count(*) FROM tdays t WHERE t.date>=? AND t.date<? AND NOT EXISTS "
                       "(SELECT 1 FROM done d WHERE d.stage='prices' AND d.key=t.date AND d.n>0)",
                       (hit[0], date)).fetchone()[0]
    return hit[1] if gaps == 0 else None


def fill_before(con, rows):
    """Fill a missing `before` with the code's last close in px before the event.

    The close is used only when every trading day from it up to the event is a finished,
    non-empty prices day; otherwise the row is left out and the result is incomplete
    (the period stays unmarked and is fetched again next run). Returns (rows, complete).
    """
    out, complete = [], True
    for date, code, kind, before, ref in rows:
        if before is None:
            before = _verified_close(con, code, date)
            if before is None:
                complete = False
                continue
        out.append((date, code, kind, before, ref))
    return out, complete


def day_inserts(stage, day, payload):
    """(sql, rows) pairs for one by-day stage; the first pair's row count is the done-mark's n."""
    if stage == "prices":
        return [(INSERTS["px"], parse_prices(day, payload)), (INSERTS["px_extra"], parse_extra(day, payload))]
    if stage == "margin":
        return [(INSERTS["margin"], parse_margin(day, payload))]
    if stage == "daytrade":
        return [(INSERTS["dt"], parse_daytrade(day, payload))]
    raise KeyError(stage)
