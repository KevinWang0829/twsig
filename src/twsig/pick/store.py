"""The two new SQLite databases of the research (US/macro data and news) and how to open them."""
import sqlite3
from pathlib import Path

US_SCHEMA = """
CREATE TABLE IF NOT EXISTS us_px(date TEXT, ticker TEXT, close REAL, PRIMARY KEY(date, ticker)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS macro(date TEXT, series TEXT, value REAL, PRIMARY KEY(date, series)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS tw_idx(date TEXT, name TEXT, close REAL, PRIMARY KEY(date, name)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS done(stage TEXT, key TEXT, n INTEGER, PRIMARY KEY(stage, key)) WITHOUT ROWID;
-- industry of codes the tw.db `info` table leaves blank (delisted codes), from a source that does not depend
-- on survival; `source` names where the row came from
CREATE TABLE IF NOT EXISTS industry_hist(code TEXT PRIMARY KEY, industry TEXT, source TEXT) WITHOUT ROWID;
"""

# same columns as spike/download_news.py
NEWS_SCHEMA = """
CREATE TABLE IF NOT EXISTS news(id INTEGER PRIMARY KEY, ts INTEGER, title TEXT, tags TEXT) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS done(stage TEXT, key TEXT, n INTEGER, PRIMARY KEY(stage, key)) WITHOUT ROWID;
"""


def connect(path: Path, schema: str) -> sqlite3.Connection:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path, timeout=60)
    con.executescript(schema)
    con.commit()
    return con


def connect_ro(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True, timeout=60)
