"""Taiwan Stock Exchange (TWSE) report URLs and parsers.

Parsing follows spike/download.py; the by-day stages write the same tables.
"""
import re

from .. import config

TW = "https://www.twse.com.tw/rwd/zh"

# First date of each by-day stage.
FIRST = {"prices": "2006-01-02", "margin": "2006-01-02", "daytrade": "2014-01-06"}
# First month/year of the corporate-action periods.
ACTIONS_FIRST = "2006-01"
# From this day every MI_INDEX answer carries the index tables; a prices day needs the total-return row.
TR_INDEX_FIRST = "2009-01-05"

URLS = {
    "prices": lambda day: f"{TW}/afterTrading/MI_INDEX?date={day.replace('-', '')}&type=ALLBUT0999&response=json",
    "margin": lambda day: f"{TW}/marginTrading/MI_MARGN?date={day.replace('-', '')}&selectType=ALL&response=json",
    "daytrade": lambda day: f"{TW}/dayTrading/TWTB4U?date={day.replace('-', '')}&selectType=All&response=json",
    "exr": lambda start, end: f"{TW}/exRight/TWT49U?startDate={start}&endDate={end}&response=json",
    "red": lambda start, end: f"{TW}/reducation/TWTAUU?startDate={start}&endDate={end}&response=json",
    "par": lambda start, end: f"{TW}/change/TWTB8U?startDate={start}&endDate={end}&response=json",
}

INSERTS = {
    "px": "INSERT OR REPLACE INTO px VALUES(?,?,?,?,?,?,?,?,?,?)",
    "idx": "INSERT OR REPLACE INTO idx VALUES(?,?,?)",
    "margin": "INSERT OR REPLACE INTO margin VALUES(?,?,?,?,?,?,?)",
    "margin_mkt": "INSERT OR REPLACE INTO margin_mkt VALUES(?,?,?,?)",
    "dt": "INSERT OR REPLACE INTO dt VALUES(?,?,?)",
    "actions": "INSERT OR REPLACE INTO actions VALUES(?,?,?,?,?)",
    "px_extra": "INSERT OR REPLACE INTO px_extra VALUES(?,?,?,?)",
}

_CODE = re.compile(r"^\d{4}$")
_EXTRA = re.compile(r"^(00|02)|^\d{4}[A-Z]$")     # ETFs, ETNs, preferred shares and the like
_TAGS = re.compile(r"<[^>]*>")
IDX_NAMES = ("發行量加權股價指數", "發行量加權股價報酬指數")
_NO_DATA = ("沒有符合", "查詢日期", "No Data", "請重新查詢")


class NotPublished(ValueError):
    """The answer says OK but its stock table lacks the columns we need: the exchange is still publishing."""


def _need(row, n, what):
    if len(row) < n:
        raise NotPublished(f"{what}: row has {len(row)} columns, need {n}")


def num(s, cast=float):
    if s is None:
        return None
    s = _TAGS.sub("", str(s)).replace(",", "").strip()
    if s in ("", "--", "---", "X", "N/A"):
        return None
    try:
        return cast(float(s))
    except ValueError:
        return None


def roc_to_iso(s: str) -> str:
    m = re.match(r"\s*(\d{2,3})\D+(\d{1,2})\D+(\d{1,2})", s)
    return f"{int(m.group(1)) + 1911:04d}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"


def is_ok(payload: dict) -> bool:
    return payload.get("stat") == "OK"


def is_no_data(payload: dict) -> bool:
    stat = str(payload.get("stat", ""))
    return any(p in stat for p in _NO_DATA)


def check_date(day, payload):
    """Raise NotPublished unless an OK answer says it is for `day` (field `date`, YYYYMMDD).

    The no-data answer carries no date and is let through (update.py decides what it means)."""
    if is_no_data(payload):
        return
    got = str(payload.get("date", ""))
    if got != day.replace("-", ""):
        raise NotPublished(f"answer is for {got[:20]!r}, asked for {day}")


def parse_prices(day, payload):
    check_date(day, payload)
    rows, irows, table = [], [], False
    for t in payload.get("tables", []):
        data = t.get("data") or []
        fields = t.get("fields") or []
        if fields and "證券代號" in fields[0] and "收盤價" in fields:
            table = True
            ix = {f: i for i, f in enumerate(fields)}
            need = ("漲跌(+/-)", "開盤價", "最高價", "最低價", "成交股數", "成交金額", "漲跌價差")
            if any(f not in ix for f in need):
                raise NotPublished("prices: stock table lacks columns")
            for r in data:
                code = r[0].strip()
                if not _CODE.match(code):
                    continue
                _need(r, len(fields), "prices")
                sign = _TAGS.sub("", r[ix["漲跌(+/-)"]]).strip()
                rows.append((day, code, num(r[ix["開盤價"]]), num(r[ix["最高價"]]), num(r[ix["最低價"]]),
                             num(r[ix["收盤價"]]), num(r[ix["成交股數"]], int), num(r[ix["成交金額"]], int),
                             sign, num(r[ix["漲跌價差"]])))
        else:
            for r in data:
                if r and str(r[0]).strip() in IDX_NAMES:
                    irows.append((day, str(r[0]).strip(), num(r[1])))
    if not table:
        raise NotPublished("prices: no stock table")
    if not rows:
        raise NotPublished("prices: stock table has no stock rows")
    if day >= TR_INDEX_FIRST and not any(r[1] == config.TR_INDEX for r in irows):
        raise NotPublished(f"prices: no {config.TR_INDEX} row")
    return rows, irows


def keeps_extra(code) -> bool:
    """The one rule for `px_extra` (both markets): the code is not four digits and starts with 00 (ETF) or
    02 (ETN), or is four digits plus one capital letter (preferred share). Warrants and other derivatives are dropped."""
    return not _CODE.match(code) and bool(_EXTRA.search(code))


def parse_extra(day, payload):
    """(day, code, name, close) of the stock-table rows that have a close and whose code `keeps_extra`
    accepts (ETFs 00xxxx, ETNs 02xxxx, preferred shares like 2881A); warrants and the like are left out."""
    check_date(day, payload)
    rows = []
    for t in payload.get("tables", []):
        fields = t.get("fields") or []
        if fields and "證券代號" in fields[0] and "收盤價" in fields:
            close = fields.index("收盤價")
            for r in t.get("data") or []:
                code = r[0].strip()
                if keeps_extra(code):
                    _need(r, len(fields), "prices")
                    if num(r[close]) is not None:
                        rows.append((day, code, r[1].strip(), num(r[close])))
    return rows


def parse_margin(day, payload):
    check_date(day, payload)
    rows, mrows, table = [], [], False
    for t in payload.get("tables", []):
        data = t.get("data") or []
        fields = t.get("fields") or []
        if fields and fields[0] == "項目":
            for r in data:
                _need(r, 6, "margin summary")
                mrows.append((day, r[0].strip(), num(r[4], int), num(r[5], int)))
        elif fields and fields[0] in ("代號", "股票代號"):
            table = True
            for r in data:
                code = r[0].strip()
                if _CODE.match(code):
                    _need(r, 13, "margin")
                    rows.append((day, code, num(r[2], int), num(r[3], int), num(r[4], int),
                                 num(r[6], int), num(r[12], int)))
    if not table:
        raise NotPublished("margin: no stock table")
    if not rows:
        raise NotPublished("margin: stock table has no stock rows")
    return rows, mrows


def parse_daytrade(day, payload):
    check_date(day, payload)
    rows, table = [], False
    for t in payload.get("tables", []):
        fields = t.get("fields") or []
        if fields and fields[0] == "證券代號":
            table = True
            if len(fields) < 4:
                raise NotPublished(f"daytrade: stock table has {len(fields)} columns, need 4")
            for r in t.get("data") or []:
                code = r[0].strip()
                if _CODE.match(code):
                    _need(r, 4, "daytrade")
                    rows.append((day, code, num(r[3], int)))
    if not table:
        raise NotPublished("daytrade: no stock table")
    if not rows:
        raise NotPublished("daytrade: stock table has no stock rows")
    return rows


def parse_actions(kind, payload):
    rows = []
    for r in payload.get("data") or []:
        before, ref = num(r[3]), num(r[4])
        if before and ref:
            rows.append((roc_to_iso(r[0]), r[1].strip(), kind, before, ref))
    return rows


def day_inserts(stage, day, payload):
    """(sql, rows) pairs for one by-day stage; the first pair's row count is the done-mark's n."""
    if stage == "prices":
        px, idx = parse_prices(day, payload)
        return [(INSERTS["px"], px), (INSERTS["idx"], idx), (INSERTS["px_extra"], parse_extra(day, payload))]
    if stage == "margin":
        rows, mkt = parse_margin(day, payload)
        return [(INSERTS["margin"], rows), (INSERTS["margin_mkt"], mkt)]
    if stage == "daytrade":
        return [(INSERTS["dt"], parse_daytrade(day, payload))]
    raise KeyError(stage)
