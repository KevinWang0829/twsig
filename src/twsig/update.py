"""Daily update: fetch each stage's missing days from the exchange into the database."""
import datetime
import logging
import sqlite3
from pathlib import Path

from . import db
from .fetch import Fetcher, FetchError, backoff
from .sources import holidays, info, notices, revenue, tpex, twse
from .taipei import TAIPEI, taipei_stamp, taipei_today  # noqa: F401  (kept here for every caller)

RECENT_DAYS = 7           # a "no data" answer this recent may only mean "not published yet"
EXCHANGE_PAUSE = 1.7      # seconds between requests to the exchange host
FINMIND_PAUSE = 12.5      # seconds between requests to FinMind
PAYLOAD_ATTEMPTS = 5      # tries for an answer whose status is not recognised
SOURCES = {"twse": twse, "tpex": tpex}
BY_DAY_STAGES = ("prices", "margin", "daytrade")
PROGRESS_EVERY = 100     # log a progress line every this many completed days

log = logging.getLogger("twsig.update")


def _date(s: str) -> datetime.date:
    return datetime.date.fromisoformat(s)


def _payload(fetcher: Fetcher, url: str, src):
    """(payload, no_data) for an OK or a recognised no-data answer; any other status is retried, then raises."""
    for attempt in range(1, PAYLOAD_ATTEMPTS + 1):
        payload = fetcher.get_json(url)
        if src.is_no_data(payload):
            return payload, True
        if src.is_ok(payload):
            return payload, False
        if attempt < PAYLOAD_ATTEMPTS:
            wait = backoff(attempt)
            log.warning("unexpected stat %r from %s (try %d/%d); sleeping %.0f s",
                        str(payload.get("stat"))[:60], url, attempt, PAYLOAD_ATTEMPTS, wait)
            fetcher.sleep(wait)
    raise ValueError(f"unexpected stat {str(payload.get('stat'))[:60]!r} from {url} after {PAYLOAD_ATTEMPTS} tries")


def _by_day(con, src, stage, fetcher, end, today) -> int:
    new = 0
    todo = [d for (d,) in con.execute("SELECT date FROM tdays WHERE date>=? AND date<=? ORDER BY date DESC",
                                      (src.FIRST[stage], end))
            if not db.is_done(con, stage, d)]
    log.info("%s: %d days pending", stage, len(todo))
    saved = 0
    for i, day in enumerate(todo):
        payload, no_data = _payload(fetcher, src.URLS[stage](day), src)
        recent = (_date(today) - _date(day)).days <= RECENT_DAYS
        try:
            if hasattr(src, "check_date"):    # the answer must be for this day (tpex: even an empty one)
                src.check_date(day, payload)
            inserts = [] if no_data else src.day_inserts(stage, day, payload)
        except twse.NotPublished as e:
            if recent:                        # still being published: write nothing, retry next run
                log.warning("%s: %s skipped, not published yet (%s)", stage, day, e)
                continue
            raise
        if no_data and recent:                # maybe not published yet: write nothing, retry next run
            log.warning("%s: %s skipped, no data yet (stat %r)", stage, day, str(payload.get("stat"))[:60])
            continue
        final = day < today                   # today's figures may still be provisional: store, do not mark
        db.save_day(con, stage, day, inserts, final)
        new += final
        saved += 1
        if saved % PROGRESS_EVERY == 0:
            rows = len(inserts[0][1]) if inserts else 0
            log.info("%s: %d days saved, last %s (%d rows), %d remaining", stage, saved, day, rows, len(todo) - i - 1)
    return new


def _periods(first_month: str, last: datetime.date):
    """(key, kind, start, end, last_day) for every month (exr) and year (red, par) up to `last`."""
    y, m = int(first_month[:4]), int(first_month[5:7])
    while (y, m) <= (last.year, last.month):
        end = datetime.date(y + (m == 12), m % 12 + 1, 1) - datetime.timedelta(days=1)
        yield f"exr-{y}{m:02d}", "exr", f"{y}{m:02d}01", end.strftime("%Y%m%d"), end
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    for year in range(int(first_month[:4]), last.year + 1):
        for kind in ("red", "par"):
            yield f"{kind}-{year}", kind, f"{year}0101", f"{year}1231", datetime.date(year, 12, 31)


def _actions(con, src, fetcher, end, today) -> int:
    new = 0
    todo = [(key, kind, start, stop, (_date(today) - last_day).days > RECENT_DAYS)
            for key, kind, start, stop, last_day in _periods(src.ACTIONS_FIRST, _date(end))]
    todo = [t for t in todo if not (t[4] and db.is_done(con, "actions", t[0]))]
    log.info("actions: %d periods pending", len(todo))
    for key, kind, start, stop, closed in todo:
        payload, no_data = _payload(fetcher, src.URLS[kind](start, stop), src)
        rows = [] if no_data else src.parse_actions(kind, payload)
        why = "period still open" if not closed else None
        if hasattr(src, "fill_before"):        # tpex before 2008: close-before comes from px
            rows, complete = src.fill_before(con, rows)
            if closed and not complete:
                why = "close before the event not yet verified in px"
            closed = closed and complete
        if why:
            log.info("actions: %s refreshed, not marked (%s)", key, why)
        db.save_day(con, "actions", key, [(src.INSERTS["actions"], rows)], closed)
        new += closed
    return new


def _migrate_notices(con) -> None:
    """Rows stored before the detail text was cut down to clause labels are dropped, with their period
    marks and the format key written in the same transaction, so every period is fetched again."""
    row = con.execute("SELECT value FROM meta WHERE key='notice_format'").fetchone()
    if row and row[0] == notices.NOTICE_FORMAT:
        return
    try:
        con.execute("BEGIN")
        con.execute("DELETE FROM notice")
        con.execute("DELETE FROM done WHERE stage='notice'")
        con.execute("INSERT OR REPLACE INTO meta VALUES('notice_format', ?)", (notices.NOTICE_FORMAT,))
        con.commit()
    except BaseException:
        con.rollback()
        raise


def _notices(con, market, fetcher, end, today, first=notices.FIRST) -> int:
    """Attention and disposition announcements, one period `ntc-YYYYMM` per month (both kinds in one
    transaction); a month is marked only when over a week past, an open one is refetched every run."""
    src = SOURCES[market]
    _migrate_notices(con)
    y, m = int(first[:4]), int(first[5:7])
    todo = []
    while (y, m) <= (_date(end).year, _date(end).month):
        last = datetime.date(y + (m == 12), m % 12 + 1, 1) - datetime.timedelta(days=1)
        closed = (_date(today) - last).days > RECENT_DAYS
        if not (closed and db.is_done(con, "notice", f"ntc-{y}{m:02d}")):
            todo.append((f"ntc-{y}{m:02d}", f"{y}{m:02d}01", last.strftime("%Y%m%d"), last, closed))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    log.info("notices: %d periods pending", len(todo))
    new = 0
    for key, start, stop, last, closed in todo:
        rows = []
        for kind in notices.KINDS:
            payload, no_data = _payload(fetcher, notices.url(market, kind, start, stop), src)
            notices.check_answer(market, kind, start, stop, payload)
            if not no_data:
                rows += notices.parse(market, kind, payload, (f"{start[:4]}-{start[4:6]}-01", last.isoformat()))
        db.save_day(con, "notice", key, [(notices.INSERT, rows)], closed)
        new += closed
    return new


def _holidays(con, fetcher, today) -> int:
    """The exchange's holiday schedule (listed database only). The endpoint answers with one year, the
    newest published (see sources/holidays.py). A year after this one is final: marked `hol-YYYY` and not
    fetched again; this year's (or an older) answer is stored every run, never marked, because the table
    can be amended. An answer that is not OK stores nothing and is not an error. Returns the years newly marked.

    This stage never fails the run: the calendar is optional, and an outage of this one endpoint (FetchError
    after the retries) or an OK answer that cannot be read (ValueError) must not stop the day's prices from
    being stored and `complete_through` from advancing. It logs one warning, stores nothing, writes no
    done-mark, and is tried again next run."""
    next_year = int(today[:4]) + 1
    if db.is_done(con, "holiday", f"hol-{next_year}"):
        return 0
    try:
        payload = fetcher.get_json(holidays.URL)
        if not holidays.is_ok(payload):
            log.warning("holidays: answer not ok (stat %r); nothing stored, will retry", str(payload.get("stat"))[:60])
            return 0
        rows = holidays.parse(payload)
    except (FetchError, ValueError) as e:
        log.warning("holidays: skipped, %s: %s; nothing stored, will retry", type(e).__name__, str(e)[:200])
        return 0
    final = holidays.year(payload) > int(today[:4])
    db.save_day(con, "holiday", f"hol-{holidays.year(payload)}", [(holidays.INSERT, rows)], final)
    return int(final)


def _trading_days(con, finmind, today) -> None:
    last = con.execute("SELECT max(date) FROM tdays").fetchone()[0] or revenue.FIRST_TRADING_DAY
    log.info("trading days: fetching from %s", last)
    url = revenue.finmind_url("TaiwanStockPrice", "2330", last, today)
    days = revenue.parse_trading_days(finmind.get_json(url))
    con.executemany("INSERT OR IGNORE INTO tdays VALUES(?)", [(d,) for d in days])
    con.commit()


def _history(con, code, finmind, today, marks=()) -> int:
    url = revenue.finmind_url("TaiwanStockMonthRevenue", code, revenue.HISTORY_START, today)
    return revenue.store(con, revenue.parse_finmind(finmind.get_json(url)), "finmind", mark=code, gap_keys=marks)


def _revenue(con, market, exchange, finmind, today) -> int:
    new = 0
    codes = list(revenue.codes_needing_history(con))
    log.info("revenue: %d codes need their history", len(codes))
    for code in codes:
        new += _history(con, code, finmind, today)
    latest = revenue.parse_openapi(exchange.get_json(revenue.OPENAPI_URLS[market]))
    new += revenue.store(con, latest, "openapi")
    # gaps are looked for after the exchange's newest month is in, so only months nobody has are refetched
    gaps = revenue.gap_marks(con, today)
    log.info("revenue: %d codes with gaps to refill", len(gaps))
    fresh = set(codes)             # their history came from the same source a moment ago: mark, do not refetch
    for code, keys in gaps.items():
        if code in fresh:
            con.executemany("INSERT OR REPLACE INTO done VALUES('revgap',?,0)", [(k,) for k in keys])
            con.commit()
        else:
            new += _history(con, code, finmind, today, keys)
    return new


def _info(con, market, finmind, today) -> int:
    """Refresh the stock list once a month; returns the rows written (0 when this month is done)."""
    month = today[:7]
    if db.is_done(con, "info", month):
        return 0
    listed = info.parse_info(finmind.get_json(info.url(info.INFO_DATASET)))
    delisted = info.parse_delisting(finmind.get_json(info.url(info.DELISTING_DATASET)))
    if not listed or not delisted:     # an empty answer is not a stock list: keep the old one, retry next run
        log.warning("info: FinMind returned no %s rows; stock list not updated, will retry",
                    "TaiwanStockInfo" if not listed else "TaiwanStockDelisting")
        return 0
    return info.store(con, listed, delisted, month)


def contiguous_through(con, market: str) -> "str | None":
    """The latest trading day d such that every by-day stage has a done-mark on each trading day from
    its own first date to d. Never beyond the last trading day that has a price mark.

    Mark-only on purpose: a done-mark with n=0 is a final "no data" answer and does not stop this;
    `datacheck` is the alarm for such days."""
    src = SOURCES[market]
    marked = con.execute("SELECT max(key) FROM done WHERE stage='prices'").fetchone()[0]
    if marked is None:
        return None
    tdays = [d for (d,) in con.execute("SELECT date FROM tdays WHERE date<=? ORDER BY date", (marked,))]
    limit = len(tdays)                      # tdays[:limit] are the days that count
    for stage in BY_DAY_STAGES:
        done = {k for (k,) in con.execute("SELECT key FROM done WHERE stage=?", (stage,))}
        for i, d in enumerate(tdays[:limit]):
            if d >= src.FIRST[stage] and d not in done:
                limit = i
                break
    return tdays[limit - 1] if limit else None


def run(db_path: Path, end: str = None, fetcher: Fetcher = None, today: str = None) -> dict:
    """Update the database at `db_path`; return how many days (months/years for actions) newly completed."""
    today = today or taipei_today()
    end = end or today
    probe = sqlite3.connect(db_path)
    try:
        market = db.market(probe)
    finally:
        probe.close()
    if market not in SOURCES:
        raise ValueError(f"no data source for market {market!r} yet")
    src = SOURCES[market]
    exchange = fetcher or Fetcher(EXCHANGE_PAUSE)
    finmind = fetcher or Fetcher(FINMIND_PAUSE)      # one Fetcher per host; an injected one serves all
    fetcher = exchange
    con = db.connect(db_path, market)
    try:
        _trading_days(con, finmind, today)
        out = {stage: _by_day(con, src, stage, fetcher, end, today) for stage in BY_DAY_STAGES}
        out["actions"] = _actions(con, src, fetcher, end, today)
        out["notices"] = _notices(con, market, fetcher, end, today)
        if market == "twse":
            out["holidays"] = _holidays(con, exchange, today)
        out["revenue"] = _revenue(con, market, exchange, finmind, today)
        out["info"] = _info(con, market, finmind, today)
        # keep this the last statement of a successful run: a stage that raises leaves the old value
        done_through = contiguous_through(con, market)
        if done_through is not None:
            con.execute("INSERT OR REPLACE INTO meta VALUES('complete_through', ?)", (done_through,))
            con.commit()
        return out
    finally:
        con.close()
