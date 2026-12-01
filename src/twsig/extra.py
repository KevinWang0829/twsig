"""Closes of securities the price table does not keep (ETFs such as 00646), from `px_extra`.

Standard library only.
"""
import datetime
import sqlite3
from pathlib import Path

WINDOW_DAYS = 10     # a close older than this many calendar days is not offered


def closes(keys: list, date: str, db_paths: list) -> dict:
    """{key: {"close", "date", "name"}}: the newest `px_extra` row of each key dated within
    `WINDOW_DAYS` calendar days up to `date`, over all the databases; a key with none is left out.
    A database or table that does not exist is skipped;
    any other database error (locked, I/O) is raised."""
    first = (datetime.date.fromisoformat(date) - datetime.timedelta(days=WINDOW_DAYS)).isoformat()
    out = {}
    for path in db_paths:
        path = Path(path)
        if not path.exists():
            continue
        con = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
        try:
            for key in keys:
                try:
                    row = con.execute("SELECT date, name, close FROM px_extra WHERE code=? AND date>=? AND date<=? "
                                      "ORDER BY date DESC LIMIT 1", (key, first, date)).fetchone()
                except sqlite3.OperationalError as e:
                    if "no such table" not in str(e):      # a lock or an I/O error must not look like "no close"
                        raise
                    break                                   # this database has no px_extra: next database
                if row and (key not in out or row[0] > out[key]["date"]):
                    out[key] = {"close": row[2], "date": row[0], "name": row[1]}
        finally:
            con.close()
    return out
