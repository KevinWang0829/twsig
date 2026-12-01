"""Chart series: a stock's price and its 60-session line in today's price terms.

Both lists are the adjusted close and the 60-session mean of it (`signals.exitline.ma60`), multiplied by
today's close over today's adjusted close: the same scaling as `exit.line` of the daily state, so the last
line value equals it. Only rows on or before the date are read. A stock that changed market is drawn from its
current market only (the market the daily state reports; no `join`). Values are plain floats or None (JSON-safe).
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

import numpy as np

from twsig import panel as panel_mod
from twsig.panel import Panel
from twsig.signals import exitline


def _floats(a) -> list:
    return [None if np.isnan(x) else float(x) for x in a]


def one(P: Panel, code: str, date: str, sessions: int = 250) -> "dict | None":
    """The series of `code` over the last `sessions` sessions up to `date`, or None if it never traded by then."""
    pos = int(P.dates.searchsorted(date, side="right")) - 1
    if code not in P.codes or pos < 0 or not P.traded[code].values[:pos + 1].any():
        return None
    adj = P.adj[code]
    close = float(P.close[code].ffill().values[pos])
    scale = close / float(adj.values[pos])
    lo = max(0, pos - sessions + 1)
    price = adj.values[lo:pos + 1].astype(float) * scale
    line = exitline.ma60(adj).values[lo:pos + 1].astype(float) * scale
    return {"code": code, "market": P.market, "dates": [str(d) for d in P.dates[lo:pos + 1]],
            "price": _floats(price), "line": _floats(line)}


def bundle(panels: dict, codes: dict, date: str) -> dict:
    """The series of each code of `codes` ({code: market or None}): from the panel of its market (the market the
    daily state reports for it), or, when the market is None, from the first panel it appears in (listed
    first). A code its panel does not have (or whose panel is not loaded) is left out."""
    out = {}
    for code, market in codes.items():
        order = (panels.get("twse"), panels.get("tpex")) if market is None else (panels.get(market),)
        P = next((p for p in order if p is not None and code in p.codes), None)
        s = None if P is None else one(P, code, date)
        if s is not None:
            out[code] = s
    return {"date": date, "series": out}


# ---- the series of one listed stock on demand (GET /api/series for a ranking stock)
#
# `panel._build` (unchanged) runs on an in-memory copy of the few rows it needs: the tables it reads, with the listed
# database's own CREATE TABLE text. A table it reads that is not copied is "no such table", never an empty frame.
PER_CODE = ("px", "actions", "margin", "dt")     # by code and by date (since .. date)
BY_CODE = ("rev",)                                # by code (no date column)
BY_DATE = ("idx", "margin_mkt")                   # market tables: by date
WHOLE = ("meta",)                                 # db.market, db.complete_through
COPIED = PER_CODE + BY_CODE + BY_DATE + WHOLE


def slice_panel(db_path, codes, date: str, since: "str | None", provisional: bool = False) -> "Panel | None":
    """`panel._build` on the rows of `codes` dated `since` .. `date` (None: from the start) of the listed database
    `db_path`, attached read-only and copied into an in-memory database; None when that database is not the listed
    market's (the OTC database is never built here). `px` also gets, for every session of the range, one row of the
    smallest code traded that day, so the panel's dates are every session (also those `codes` did not trade); those
    carrier stocks are not meant to be read.

    The adjusted series of a slice starts afresh at `since`, so only its ratios are meaningful; `one` shows only
    ratios (`adj x close / adj[last]`, and the 60-session mean scaled the same way), and they equal the full panel's
    wherever the previous close is known. The one known difference: a stock with no trade from before `since` until
    some day inside the slice has None points until that first trade, where the full panel carries its earlier value
    (tests/test_daily_series_ondemand.py)."""
    codes = sorted({str(c) for c in codes})
    marks = ",".join("?" * len(codes))
    lo = since or "0000-00-00"
    con = sqlite3.connect(":memory:", uri=True)
    try:
        con.execute("ATTACH DATABASE ? AS src", (Path(db_path).resolve().as_uri() + "?mode=ro",))
        if con.execute("SELECT value FROM src.meta WHERE key='market'").fetchone() != ("twse",):
            return None
        for name in COPIED:
            ddl = con.execute("SELECT sql FROM src.sqlite_master WHERE type='table' AND name=?", (name,)).fetchone()
            if ddl is None:
                raise sqlite3.OperationalError(f"no such table: {name}")
            con.execute(ddl[0])
        con.execute(f"INSERT INTO main.px SELECT * FROM src.px WHERE date>=? AND date<=? AND (code IN ({marks}) "
                    "OR (date, code) IN (SELECT date, MIN(code) FROM src.px WHERE date>=? AND date<=? GROUP BY date))",
                    (lo, date, *codes, lo, date))
        for name in PER_CODE[1:]:
            con.execute(f"INSERT INTO main.{name} SELECT * FROM src.{name} WHERE date>=? AND date<=? "
                        f"AND code IN ({marks})", (lo, date, *codes))
        for name in BY_CODE:
            con.execute(f"INSERT INTO main.{name} SELECT * FROM src.{name} WHERE code IN ({marks})", codes)
        for name in BY_DATE:
            con.execute(f"INSERT INTO main.{name} SELECT * FROM src.{name} WHERE date>=? AND date<=?", (lo, date))
        for name in WHOLE:
            con.execute(f"INSERT INTO main.{name} SELECT * FROM src.{name}")
        con.commit()
        con.execute("DETACH DATABASE src")
        return panel_mod._build(con, date, provisional)
    finally:
        con.close()
