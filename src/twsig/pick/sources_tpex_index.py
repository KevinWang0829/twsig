"""Daily TPEx price index (櫃買指數) and total-return index (櫃買報酬指數), one month per request."""
from __future__ import annotations

import logging
from pathlib import Path

from twsig.fetch import Fetcher
from twsig.pick import store
from twsig.sources.tpex import TP, _iso
from twsig.sources.twse import NotPublished, num
from twsig.taipei import taipei_today
from twsig.update import EXCHANGE_PAUSE

STAGE = "tpex_idx"
NAMES = {1: "櫃買指數", 2: "櫃買報酬指數"}
log = logging.getLogger("twsig.pick.sources_tpex_index")


def month_url(month: str) -> str:
    """month 'YYYY-MM'; the month report is addressed by any date inside it (TPEx wants slashes)."""
    return f"{TP}/indexInfo/ROE?date={month.replace('-', '/')}/01&response=json"


def parse_month(month: str, payload: dict) -> list[tuple[str, str, float]]:
    """(ISO date, index name, close) rows of one month; an empty month gives []."""
    if str(payload.get("stat", "")).lower() != "ok":
        raise NotPublished(f"{month}: stat is not ok")
    if str(payload.get("date", ""))[:6] != month.replace("-", ""):
        raise NotPublished(f"{month}: answer is for {str(payload.get('date', ''))[:20]!r}")
    tables = payload.get("tables") or []
    if len(tables) != 1:
        raise NotPublished(f"{month}: {len(tables)} tables")
    fields = [str(f).replace(" ", "") for f in tables[0].get("fields") or []]
    if len(fields) < 3 or fields[0] != "日期" or fields[1] != NAMES[1] or not fields[2].startswith(NAMES[2]):
        raise NotPublished(f"{month}: unexpected columns {fields}")
    rows = []
    for r in tables[0].get("data") or []:
        day = _iso(r[0])
        if not day.startswith(month):
            raise NotPublished(f"{month}: row dated {day}")
        for i, name in NAMES.items():
            v = num(r[i])
            if v is not None:
                rows.append((day, name, v))
    return rows


def _months(start: str, today: str):
    y, m = int(start[:4]), int(start[5:7])
    while f"{y:04d}-{m:02d}" <= today[:7]:
        yield f"{y:04d}-{m:02d}"
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)


def run(db: Path, start: str = "2007-01-02", fetcher: Fetcher | None = None, today: str | None = None) -> dict:
    """Fetch every month from `start` not yet marked done. The current month is stored but never marked."""
    fetcher = fetcher or Fetcher(EXCHANGE_PAUSE)
    today = today or taipei_today()
    con = store.connect(db, store.US_SCHEMA)
    finished = {k for (k,) in con.execute("SELECT key FROM done WHERE stage=?", (STAGE,))}
    res = {"months": 0, "rows": 0}
    for month in _months(start, today):
        if month in finished:
            continue
        rows = parse_month(month, fetcher.get_json(month_url(month)))
        with con:
            con.executemany("INSERT OR REPLACE INTO tw_idx(date, name, close) VALUES (?,?,?)", rows)
            if month < today[:7]:
                con.execute("INSERT OR REPLACE INTO done(stage, key, n) VALUES (?,?,?)", (STAGE, month, len(rows)))
        res["months"] += 1
        res["rows"] += len(rows)
        log.info("%s: %d rows", month, len(rows))
    con.close()
    return res
