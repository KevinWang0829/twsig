"""Exchange calendar: the days the market is closed (stored by `update`), the next session after a date and the
first session on or after a date.

Standard library only. Named like the standard `calendar`, but nothing in `twsig` imports that one.
"""
import datetime
import sqlite3
from pathlib import Path


def closed_days(db_path) -> set:
    """Dates in the `holiday` table of the database at `db_path`; empty when the database or table is missing;
    any other database error (locked, I/O) is raised."""
    path = Path(db_path)
    if not path.exists():
        return set()
    con = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    try:
        try:
            return {d for (d,) in con.execute("SELECT date FROM holiday")}
        except sqlite3.OperationalError as e:
            if "no such table" not in str(e):      # a lock or an I/O error must not look like "no holidays"
                raise
            return set()
    finally:
        con.close()


def next_session(date: str, closed: set) -> str:
    """The first day after `date` that is not a Saturday, a Sunday or in `closed`."""
    d = datetime.date.fromisoformat(date)
    while True:
        d += datetime.timedelta(days=1)
        if d.weekday() < 5 and d.isoformat() not in closed:
            return d.isoformat()


def session_on_or_after(date: str, closed: set) -> str:
    """`date` itself when it is not a Saturday, a Sunday or in `closed`; otherwise the next session after it."""
    d = datetime.date.fromisoformat(date)
    if d.weekday() < 5 and date not in closed:
        return date
    return next_session(date, closed)


def next_open(plan_date: str, today: str, closed: set) -> str:
    """The open a list of `plan_date` is for, seen on `today`: the session after the plan date, but never a
    session before today (after an unannounced closure or failed updates the plan can be days old)."""
    return max(next_session(plan_date, closed), session_on_or_after(today, closed))
