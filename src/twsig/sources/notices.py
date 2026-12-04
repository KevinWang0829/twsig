"""Exchange announcements of attention stocks (注意股) and disposition stocks (處置股), both markets.

Stored and shown only; nothing in the research uses them. The reports carry price columns
(收盤價, 本益比); they are never read here. Endpoints and formats: docs/data-sources.md.
"""
import datetime
import re

import pandas as pd

from . import tpex, twse
from .twse import NotPublished

FIRST = "2026-01"          # announcements only show the current state; stored from 2026 on
KINDS = ("attention", "disposition")
INSERT = "INSERT OR REPLACE INTO notice VALUES(?,?,?,?,?,?)"

_TWSE = "https://www.twse.com.tw/rwd/zh/announcement"
_TPEX = f"{tpex.TP}/bulletin"
_PATH = {("twse", "attention"): "notice", ("twse", "disposition"): "punish",
         ("tpex", "attention"): "attention", ("tpex", "disposition"): "disposal"}
_DATE = re.compile(r"(\d{2,3})[./](\d{2})[./](\d{2})")
_TAGS = re.compile(r"<[^>]*>")
_NUM = "[一二三四五六七八九十百零〇0-9０-９]+"
_LABEL = {"attention": re.compile(f"第{_NUM}款"),
          "disposition": re.compile(f"第{_NUM}款|第{_NUM}次處置")}
NOTICE_FORMAT = "2"        # meta('notice_format'): 2 = detail holds clause labels only


def _compact(d: str) -> str:
    return d.replace("-", "")


def url(market: str, kind: str, start: str, end: str) -> str:
    """Report URL for announcements between `start` and `end` (YYYYMMDD or YYYY-MM-DD).

    TPEx needs YYYY/MM/DD: any other date format makes it answer with the latest days."""
    path = _PATH[(market, kind)]
    s, e = _compact(start), _compact(end)
    if market == "twse":
        return f"{_TWSE}/{path}?response=json&startDate={s}&endDate={e}"
    return f"{_TPEX}/{path}?startDate={s[:4]}/{s[4:6]}/{s[6:]}&endDate={e[:4]}/{e[4:6]}/{e[6:]}&response=json"


def _iso(text: str) -> str:
    """ROC date '115/06/03' or '115.06.03' -> '2026-06-03'; anything else is an error.

    A leading '*' (TWSE marks some disposition announcements with it) is ignored."""
    m = _DATE.fullmatch(str(text).strip().lstrip("*"))
    if m is None:
        raise ValueError(f"unrecognised notice date {str(text)[:30]!r}")
    y, mo, d = int(m.group(1)) + 1911, int(m.group(2)), int(m.group(3))
    return datetime.date(y, mo, d).isoformat()


def _roc(day: str) -> str:
    return f"{int(day[:4]) - 1911}/{day[4:6]}/{day[6:8]}"


def check_answer(market: str, kind: str, start: str, end: str, payload: dict) -> None:
    """Raise ValueError unless the answer says it is for the requested range (TPEx answers a
    badly formatted date with the latest days; an echo that differs means a wrong-range answer)."""
    s, e = _compact(start), _compact(end)
    if market == "tpex":
        if str(payload.get("date", "")) != f"{s}~{e}":
            raise ValueError(f"notice answer is for {str(payload.get('date'))[:20]!r}, asked for {s}~{e}")
    elif twse.is_no_data(payload):
        return
    elif kind == "attention":
        got = payload.get("params") or {}
        if (got.get("startDate"), got.get("endDate")) != (s, e):
            raise ValueError(f"notice answer is for {got.get('startDate')}~{got.get('endDate')}, asked for {s}~{e}")
    elif not (_roc(s) in str(payload.get("title")) and _roc(e) in str(payload.get("title"))):
        raise ValueError(f"notice answer title {str(payload.get('title'))[:60]!r} is not for {s}~{e}")


def _table(market: str, payload: dict) -> "tuple[list, list]":
    if market == "twse":
        return payload.get("fields") or [], payload.get("data") or []
    tables = payload.get("tables") or []
    return (tables[0].get("fields") or [], tables[0].get("data") or []) if tables else ([], [])


def labels(kind: str, *texts) -> str:
    """The only part of the exchange's reason text that is kept: clause labels such as 第十一款 (and,
    for dispositions, 第二次處置), distinct, in order of appearance, joined with 、. The text around
    them carries price figures and is never stored."""
    found = _LABEL[kind].findall(_TAGS.sub("", " ".join(str(t) for t in texts)))
    return "、".join(dict.fromkeys(found))


def _period(text: str) -> "tuple[str, str]":
    parts = re.split(r"[~～]", str(text))
    if len(parts) != 2:
        raise ValueError(f"unrecognised disposition period {str(text)[:40]!r}")
    return _iso(parts[0]), _iso(parts[1])


def _fields(market: str, kind: str):
    """(code, announce-date, period, detail columns) by column name; names are checked, not positions."""
    if kind == "attention":
        return ("證券代號", "日期" if market == "twse" else "公告日期", None, ("注意交易資訊",))
    if market == "twse":
        return ("證券代號", "公布日期", "處置起迄時間", ("處置條件", "處置措施"))
    return ("證券代號", "公布日期", "處置起訖時間", ("處置原因", "處置措施"))


def parse(market: str, kind: str, payload: dict, span: "tuple[str, str] | None" = None) -> "list[tuple]":
    """(date, code, kind, start, end, detail) rows of one answer; dates ISO.

    An attention row has start == end == the announcement date. A disposition row's start/end are
    the disposition period. The same code twice on one date keeps one row, the longer period.
    `span` = (first, last) ISO day asked for: an attention date, or a disposition period, outside it
    means a wrong-range answer and raises. TPEx's placeholder row (no code) is skipped."""
    fields, data = _table(market, payload)
    if not data:
        return []
    c_code, c_date, c_period, c_detail = _fields(market, kind)
    for name in (c_code, c_date, c_period, *c_detail):
        if name is not None and name not in fields:
            raise ValueError(f"{market} {kind} notices lack the column {name!r}: {fields}")
    at = fields.index
    best = {}
    for row in data:
        code = str(row[at(c_code)]).strip()
        if not code:
            continue
        date = _iso(row[at(c_date)])
        start, end = _period(row[at(c_period)]) if c_period else (date, date)
        if span is not None:
            lo, hi = span
            inside = (lo <= date <= hi) if kind == "attention" else (end >= lo and start <= hi)
            if not inside:
                raise ValueError(f"{market} {kind} notice {code} {date} {start}..{end} is outside {lo}..{hi}")
        detail = labels(kind, *(row[at(c)] for c in c_detail))
        key = (date, code)
        if key not in best or _longer(best[key], start, end):
            best[key] = (date, code, kind, start, end, detail)
    return list(best.values())


def _longer(old: tuple, start: str, end: str) -> bool:
    d = datetime.date.fromisoformat
    return (d(end) - d(start)) > (d(old[4]) - d(old[3]))


def active(con, date: str) -> pd.DataFrame:
    """Announcements in force on `date` (start <= date <= end): columns code, kind, start, end, detail."""
    rows = con.execute("SELECT code, kind, start, end, detail FROM notice WHERE start<=? AND end>=? "
                       "ORDER BY code, kind, start", (date, date)).fetchall()
    return pd.DataFrame(rows, columns=["code", "kind", "start", "end", "detail"])
