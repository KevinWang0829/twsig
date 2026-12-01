"""TWSE market holiday schedule (開休市日期).

Endpoint, checked against a live answer on 2026-11-28:
    https://www.twse.com.tw/rwd/zh/holidaySchedule/holidaySchedule?response=json
It takes no year we could make work: `queryYear=2026` was ignored and the answer stayed the newest
published year (2027 on that day, published in November). So one request returns one year, named
by the answer's `queryYear`, and the earlier year is not obtainable from it.

Limitation: the endpoint returns only the newest published year and ignores a year parameter, so
the current year's own table cannot be fetched once the next year is published (from November). The
database then holds no closures for the rest of the current year (until the endpoint's year turns), and
`calendar.next_session` falls back to "next weekday" for those days. In 2026 the only month boundary left
is 31 December -> 1 January, and 1 January 2027 is in the stored table, so month ends are unaffected.

Answer shape: {"stat": "ok", "queryYear": 2027, "fields": ["日期", "名稱", "說明"], "data": [...]}.
Dates are Gregorian ISO (YYYY-MM-DD), not ROC. Every row is a day with a note; only some rows are
days without a session:
  - 名稱 ending in 開始交易日 or 最後交易日 (first / last trading day around a long break) is a day
    that trades: NOT a closure.
  - every other row is a closure, including the days of a long break that are weekends or
    "市場無交易，僅辦理結算交割作業" (the name column then holds that sentence).
Weekend rows are kept as they come; `calendar.next_session` skips weekends anyway.
"""
import re

URL = "https://www.twse.com.tw/rwd/zh/holidaySchedule/holidaySchedule?response=json"
INSERT = "INSERT OR REPLACE INTO holiday VALUES(?,?)"
_ISO = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_TRADING = ("開始交易日", "最後交易日")


def is_ok(payload: dict) -> bool:
    return str(payload.get("stat", "")).lower() == "ok"


def year(payload: dict) -> int:
    return int(payload["queryYear"])


def parse(payload: dict) -> list:
    """(date, name) of every closed day in an OK answer; a malformed answer raises ValueError."""
    fields = payload.get("fields") or []
    if fields[:2] != ["日期", "名稱"]:
        raise ValueError(f"holiday schedule: unexpected columns {fields[:3]!r}")
    y = year(payload)
    rows = []
    for r in payload.get("data") or []:
        date, name = str(r[0]).strip(), str(r[1]).strip()
        if not _ISO.match(date) or int(date[:4]) != y:
            raise ValueError(f"holiday schedule: date {date[:20]!r} is not in {y}")
        if not name.endswith(_TRADING):
            rows.append((date, name))
    return rows
