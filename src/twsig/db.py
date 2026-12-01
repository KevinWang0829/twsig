"""SQLite layer: schema, market tag and atomic per-day writes."""
import sqlite3
from pathlib import Path

MARKETS = ("twse", "tpex")

# Table definitions are copied verbatim from spike/download.py and spike/download_rev.py.
SCHEMA = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS px(date TEXT, code TEXT, open REAL, high REAL, low REAL, close REAL,
  vol INTEGER, val INTEGER, sign TEXT, chg REAL, PRIMARY KEY(date, code)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS idx(date TEXT, name TEXT, close REAL, PRIMARY KEY(date, name)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS margin(date TEXT, code TEXT, mbuy INTEGER, msell INTEGER, mrepay INTEGER,
  mbal INTEGER, sbal INTEGER, PRIMARY KEY(date, code)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS margin_mkt(date TEXT, item TEXT, prev INTEGER, bal INTEGER, PRIMARY KEY(date, item)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS inst(date TEXT, code TEXT, f_net INTEGER, it_net INTEGER, d_net INTEGER,
  PRIMARY KEY(date, code)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS dt(date TEXT, code TEXT, shares INTEGER, PRIMARY KEY(date, code)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS actions(date TEXT, code TEXT, kind TEXT, before REAL, ref REAL,
  PRIMARY KEY(date, code, kind)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS done(stage TEXT, key TEXT, n INTEGER, PRIMARY KEY(stage, key)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS tdays(date TEXT PRIMARY KEY) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS rev(code TEXT, ryear INTEGER, rmonth INTEGER, revenue REAL,
  PRIMARY KEY(code, ryear, rmonth)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS info(code TEXT PRIMARY KEY, name TEXT, market TEXT, industry TEXT, delisted TEXT) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS notice(date TEXT, code TEXT, kind TEXT, start TEXT, end TEXT, detail TEXT,
  PRIMARY KEY(date, code, kind)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS holiday(date TEXT PRIMARY KEY, name TEXT) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS px_extra(date TEXT, code TEXT, name TEXT, close REAL, PRIMARY KEY(date, code)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT);
"""


def connect(path: Path, market: str) -> sqlite3.Connection:
    """Open `path`, create any missing tables and tag the database with `market`."""
    if market not in MARKETS:
        raise ValueError(f"market must be one of {MARKETS}, got {market!r}")
    con = sqlite3.connect(path, timeout=60)
    try:
        con.executescript(SCHEMA)
        row = con.execute("SELECT value FROM meta WHERE key='market'").fetchone()
        if row is None:
            con.execute("INSERT INTO meta VALUES('market', ?)", (market,))
            con.commit()
        elif row[0] != market:
            raise ValueError(f"{path} holds market {row[0]!r}, not {market!r}")
    except BaseException:
        con.close()
        raise
    return con


def market(con: sqlite3.Connection) -> str:
    return con.execute("SELECT value FROM meta WHERE key='market'").fetchone()[0]


def complete_through(con: sqlite3.Connection) -> "str | None":
    """The day the data are complete through (set by `update.run`); None when never recorded."""
    row = con.execute("SELECT value FROM meta WHERE key='complete_through'").fetchone()
    return row[0] if row else None


def is_done(con: sqlite3.Connection, stage: str, key: str) -> bool:
    return con.execute("SELECT 1 FROM done WHERE stage=? AND key=?", (stage, key)).fetchone() is not None


def save_day(con: sqlite3.Connection, stage: str, key: str,
             inserts: "list[tuple[str, list[tuple]]]", mark: bool) -> None:
    """Run every (statement, rows) pair and the done-mark in one transaction."""
    try:
        con.execute("BEGIN")
        n = None
        for sql, rows in inserts:
            rows = list(rows)
            if n is None:
                n = len(rows)
            con.executemany(sql, rows)
        if mark:
            con.execute("INSERT OR REPLACE INTO done VALUES(?,?,?)", (stage, key, n or 0))
        con.commit()
    except BaseException:
        con.rollback()
        raise
