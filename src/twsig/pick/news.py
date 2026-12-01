"""Taiwan-stock news headlines (titles only): import the research-phase download, fetch new days,
map headlines to stock codes and count them per stock per trading day.

The matching and counting rules are those of registrations/新聞假設.md (section 資料)."""
from __future__ import annotations

import datetime
import json
import logging
import re
import sqlite3
import urllib.error
from pathlib import Path
from typing import Callable

import numpy as np
import pandas as pd

from twsig.fetch import MAX_FAILS, FetchError, Fetcher, backoff
from twsig.pick import settings, store

API = "https://api.cnyes.com/media/api/v1/newslist/category/tw_stock"
PAUSE = 0.8
FIRST_DAY = datetime.date(2013, 7, 1)
PAGE_LIMIT = 30  # the API serves at most 30 pages of 30 per query
TZ = datetime.timezone(datetime.timedelta(hours=8))
TAGGED_FROM = int(datetime.datetime(2018, 1, 1, tzinfo=TZ).timestamp())
MIN_TAG_AGREEMENT = 0.5
PAREN = re.compile(r"[(（](\d{4})")
STOCK_CODE = re.compile(r"^[1-9]\d{3}$")
log = logging.getLogger("twsig.pick.news")


class Blocked(Exception):
    """The site answered 403/429: stop, never work around it."""


# --------------------------------------------------------------------------- import

def import_spike(src: Path, dst: Path) -> int:
    """Copy the `news` rows of the research-phase database into `dst`; returns the rows added."""
    s = store.connect_ro(src)
    try:
        rows = s.execute("SELECT id, ts, title, tags FROM news").fetchall()
    finally:
        s.close()
    con = store.connect(dst, store.NEWS_SCHEMA)
    try:
        before = con.total_changes
        con.executemany("INSERT OR IGNORE INTO news VALUES(?,?,?,?)", rows)
        con.commit()
        return con.total_changes - before
    finally:
        con.close()


# --------------------------------------------------------------------------- fetch

def _ts(d: datetime.date, end: bool = False) -> int:
    t = datetime.time(23, 59, 59) if end else datetime.time(0, 0, 0)
    return int(datetime.datetime.combine(d, t, TZ).timestamp())


def _get(fetcher: Fetcher, url: str) -> dict:
    """Paced like Fetcher.get_json, but 403/429 raise Blocked at once instead of being retried."""
    fails = 0
    while True:
        fetcher._pace()
        try:
            body = fetcher.transport(url)
            items = json.loads(body).get("items")
            if not isinstance(items, dict) or "data" not in items:
                raise ValueError("unexpected body " + str(body)[:80])
            return items
        except urllib.error.HTTPError as e:
            if e.code in (403, 429):
                raise Blocked(f"{url}: HTTP {e.code}") from e
            err = e
        except Exception as e:
            err = e
        fails += 1
        if fails >= MAX_FAILS:
            raise FetchError(f"{url}: {fails} consecutive failures, last: {err!r}") from err
        wait = backoff(fails)
        log.warning("attempt %d/%d failed (%s) for %s; sleeping %.0f s", fails, MAX_FAILS,
                    type(err).__name__, url, wait)
        fetcher.sleep(wait)


def _rows(items: list) -> list[tuple]:
    return [(int(r["newsId"]), int(r["publishAt"]), (r.get("title") or "").strip(),
             ",".join(m.get("code", "") for m in (r.get("market") or []))) for r in items]


def _grab_day(con: sqlite3.Connection, fetcher: Fetcher, d: datetime.date) -> int:
    """All items published on one calendar day (the API rounds windows to whole days)."""
    t0, t1 = _ts(d), _ts(d, True)
    ids: set[int] = set()
    page, last = 1, 1
    while page <= last and page <= PAGE_LIMIT:
        it = _get(fetcher, f"{API}?startAt={t0}&endAt={t1}&limit=30&page={page}")
        if page == 1:
            last = int(it.get("last_page") or 0)
        data = it.get("data") or []
        if not data:
            break
        rows = _rows(data)
        con.executemany("INSERT OR REPLACE INTO news VALUES(?,?,?,?)", rows)
        ids |= {r[0] for r in rows}
        page += 1
    return len(ids)


def update(dst: Path, today: str, fetcher: Fetcher | None = None) -> dict:
    """Fetch day by day from the day before the newest stored headline up to `today` (Taipei date)."""
    fetcher = fetcher or Fetcher(PAUSE)
    con = store.connect(dst, store.NEWS_SCHEMA)
    try:
        last = con.execute("SELECT max(ts) FROM news").fetchone()[0]
        if last is None:
            d = FIRST_DAY
        else:
            d = datetime.datetime.fromtimestamp(last, TZ).date() - datetime.timedelta(days=1)
        end = datetime.date.fromisoformat(today)
        res = {"days": 0, "fetched": 0}
        while d <= end:
            n = _grab_day(con, fetcher, d)
            con.execute("INSERT OR REPLACE INTO done VALUES('news',?,?)", (d.isoformat(), n))
            con.commit()
            res["days"] += 1
            res["fetched"] += n
            d += datetime.timedelta(days=1)
        return res
    finally:
        con.close()


# --------------------------------------------------------------------------- matching

def norm(name: str) -> str:
    n = (name or "").replace("*", "").strip()
    for suf in ("-KY", "-DR", "-創"):
        if n.endswith(suf):
            n = n[: -len(suf)]
    return n.replace("*", "").strip()


def _scanner(names: dict[str, str]) -> Callable[[str], set[str]]:
    """Longest-match scanner keyed by the first two characters. Codes sharing a name all receive the
    headline; a holding company (...投控) is also matched by its name without the suffix."""
    by_name: dict[str, set[str]] = {}
    for code, n in names.items():
        for alias in {n, n[:-2] if n.endswith("投控") else n}:
            if len(alias) >= 2:
                by_name.setdefault(alias, set()).add(code)
    idx: dict[str, list] = {}
    for n, cs in by_name.items():
        idx.setdefault(n[:2], []).append((n, cs))
    for k in idx:
        idx[k].sort(key=lambda x: -len(x[0]))
    codes = set(names)

    def match(title: str) -> set[str]:
        found, i, length = set(), 0, len(title)
        while i < length - 1:
            hit = None
            for n, cs in idx.get(title[i:i + 2], ()):
                if title.startswith(n, i):
                    hit = (n, cs)
                    break
            if hit:
                found |= hit[1]
                i += len(hit[0])
            else:
                i += 1
        for m in PAREN.findall(title):
            if m in codes:
                found.add(m)
        return found
    return match


def matcher(names: dict[str, str], tagged: pd.DataFrame | None) -> Callable[[str], set[str]]:
    """title -> set of codes. `names` is {code: name} (any market). `tagged`: 2018+ rows carrying the
    site's own stock tags (columns title, tags); a stock whose name appears in such headlines but is
    in the site's tags less than half the time is excluded. None means no exclusion."""
    names = {c: norm(n) for c, n in names.items()}
    scan = _scanner(names)
    bad: set[str] = set()
    if tagged is not None and len(tagged):
        hit: dict[str, int] = {}
        tot: dict[str, int] = {}
        for title, tags in zip(tagged["title"], tagged["tags"]):
            if not tags:
                continue
            tg = set(tags.split(","))
            for c in scan(title):
                tot[c] = tot.get(c, 0) + 1
                hit[c] = hit.get(c, 0) + (c in tg)
        bad = {c for c in tot if hit[c] / tot[c] < MIN_TAG_AGREEMENT}

    def match(title: str) -> set[str]:
        return scan(title) - bad
    return match


# --------------------------------------------------------------------------- counting

def daily_counts(db: Path, names: dict[str, str], sessions: pd.DatetimeIndex) -> pd.DataFrame:
    """Headlines per trading day (rows = `sessions`) and stock code (columns), integers.

    A headline belongs to its Taipei publish date, or to the first session on or after it (after-close
    news count on the day); same stock and same title count once. Headlines before the first or after
    the last session are dropped."""
    names = {c: norm(n) for c, n in names.items() if STOCK_CODE.match(c)}
    con = store.connect_ro(db)
    try:
        df = pd.read_sql("SELECT id, ts, title, tags FROM news ORDER BY ts, id", con)
    finally:
        con.close()
    tagged = df[(df.ts >= TAGGED_FROM) & (df.tags != "")]
    match = matcher(names, tagged)
    days = pd.to_datetime(df.ts, unit="s", utc=True).dt.tz_convert("Asia/Taipei").dt.tz_localize(None).dt.normalize()
    pos = np.searchsorted(sessions.values, days.values.astype("datetime64[ns]"), side="left")
    valid = (days.values >= sessions.values[0]) & (pos < len(sessions))
    cols = pd.Index(sorted(names))
    acc = np.zeros((len(sessions), len(cols)), dtype=np.int64)
    seen: set[tuple[str, str]] = set()
    rows, cs = [], []
    for title, p, ok in zip(df.title, pos, valid):
        for c in match(title):
            if (c, title) in seen:
                continue
            seen.add((c, title))
            if ok:
                rows.append(p)
                cs.append(c)
    if rows:
        np.add.at(acc, (np.array(rows), cols.get_indexer(cs)), 1)
    return pd.DataFrame(acc, index=sessions, columns=cols)
