"""US index levels and macro series from FRED's keyless fredgraph.csv endpoint."""
from __future__ import annotations

import csv
import logging
import urllib.error
import urllib.request
from pathlib import Path

from twsig.fetch import MAX_FAILS, FetchError, Fetcher, backoff
from twsig.pick import settings, store

PAUSE = 1.5
TIMEOUT = 60
log = logging.getLogger("twsig.pick.sources_us")


class NotFound(Exception):
    """FRED answered something that is not a CSV of the series (an unknown series id)."""


def fred_url(series: str) -> str:
    return f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={series}"


def parse_fred(text: str, series: str) -> list[tuple[str, str, float]]:
    """(date, series, value) rows; `.` and empty values are skipped."""
    lines = text.lstrip("﻿").splitlines()
    head = [c.strip().lower() for c in next(csv.reader(lines[:1]), [])]
    if len(head) != 2 or head[0] not in ("observation_date", "date") or head[1] != series.lower():
        raise NotFound(f"{series}: not a CSV of that series")
    out = []
    for row in csv.reader(lines[1:]):
        if len(row) < 2 or row[1].strip() in ("", "."):
            continue
        out.append((row[0].strip(), series, float(row[1])))
    return out


def default_transport(url: str) -> str:
    # no custom User-Agent: FRED stalls requests that carry the project's fetch.UA
    req = urllib.request.Request(url)
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            return r.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        if e.code in (400, 404):  # unknown series id: not a CSV, do not retry
            return ""
        raise


def get_text(fetcher: Fetcher, url: str) -> str:
    """Same pacing and backoff as Fetcher.get_json, but returns the raw text."""
    fails = 0
    while True:
        fetcher._pace()
        try:
            return fetcher.transport(url)
        except Exception as e:
            fails += 1
            if fails >= MAX_FAILS:
                raise FetchError(f"{url}: {fails} consecutive failures, last: {e!r}") from e
            wait = backoff(fails)
            log.warning("attempt %d/%d failed (%s) for %s; sleeping %.0f s", fails, MAX_FAILS,
                        type(e).__name__, url, wait)
            fetcher.sleep(wait)


def run(db: Path, fetcher: Fetcher | None = None) -> dict:
    """Re-download every series in full and overwrite. Returns {series: rows} plus
    "missing" (ids FRED does not publish) and "failed" (download errors)."""
    fetcher = fetcher or Fetcher(PAUSE, transport=default_transport)
    con = store.connect(db, store.US_SCHEMA)
    res: dict = {"missing": [], "failed": []}
    jobs = [(s, "us_px", "ticker") for s in settings.US_SERIES] + \
           [(s, "macro", "series") for s in settings.FRED_SERIES]
    for series, table, col in jobs:
        try:
            rows = parse_fred(get_text(fetcher, fred_url(series)), series)
        except NotFound as e:
            log.warning("%s", e)
            res["missing"].append(series)
            continue
        except Exception as e:
            log.error("%s failed: %r", series, e)
            res["failed"].append(series)
            continue
        value = "close" if table == "us_px" else "value"
        with con:
            con.executemany(f"INSERT OR REPLACE INTO {table}(date, {col}, {value}) VALUES (?,?,?)", rows)
        res[series] = len(rows)
        log.info("%s: %d rows", series, len(rows))
    con.close()
    return res
