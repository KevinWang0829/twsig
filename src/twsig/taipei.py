"""Taipei time, whatever the machine's time zone. Standard library only, so the fast commands can stamp a time
without importing `update` (which brings pandas in through its sources)."""
import datetime
from zoneinfo import ZoneInfo

TAIPEI = ZoneInfo("Asia/Taipei")


def taipei_today(now: datetime.datetime = None) -> str:
    """The date in Taipei at `now` (default: the current moment), whatever the machine's time zone."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    return now.astimezone(TAIPEI).date().isoformat()


def taipei_stamp(now: datetime.datetime = None) -> str:
    """The moment in Taipei time as YYYY-MM-DDTHH:MM+08:00 (its first ten characters are `taipei_today`)."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    return now.astimezone(TAIPEI).strftime("%Y-%m-%dT%H:%M+08:00")
