"""Shared test helpers: fixture loader, scripted transport, synthetic databases and panel checks."""
import json
from pathlib import Path
from typing import Callable, Optional

import pandas as pd

FIXTURES = Path(__file__).parent / "fixtures"


def make_db(tmp_path, market="twse", px=(), actions=(), margin=(), dt=(), idx=(), rev=(),
            margin_mkt=(), name=None) -> Path:
    """Write a small database with the real schema; rows are tuples in table-column order.

    px: (date, code, open, high, low, close, vol, val, sign, chg)
    actions: (date, code, kind, before, ref)   margin: (date, code, mbuy, msell, mrepay, mbal, sbal)
    dt: (date, code, shares)   idx: (date, name, close)   rev: (code, ryear, rmonth, revenue)
    margin_mkt: (date, item, prev, bal)
    """
    from twsig import db

    path = Path(tmp_path) / (name or f"{market}.db")
    con = db.connect(path, market)
    for table, rows in (("px", px), ("actions", actions), ("margin", margin), ("dt", dt),
                        ("idx", idx), ("rev", rev), ("margin_mkt", margin_mkt)):
        rows = list(rows)
        if rows:
            marks = ",".join("?" * len(rows[0]))
            con.executemany(f"INSERT INTO {table} VALUES({marks})", rows)
    con.commit()
    con.close()
    return path


def bdays(start: str, n: int) -> list:
    """n business days from `start` as 'YYYY-MM-DD' strings."""
    return list(pd.bdate_range(start, periods=n).strftime("%Y-%m-%d"))


def bars(code: str, dates, closes, opens=None, locked=(), val=1e8) -> list:
    """px rows for one stock. The exchange change column follows the closes; high/low span open and
    close, except on the positions in `locked`, where open = high = low = close."""
    opens = list(closes) if opens is None else list(opens)
    rows, prev = [], None
    for i, (d, o, c) in enumerate(zip(dates, opens, closes)):
        if i in locked:
            o = c
        diff = 0.0 if prev is None else c - prev
        sign = "+" if diff > 0 else "-" if diff < 0 else ""
        rows.append((d, code, o, max(o, c), min(o, c), c, 1000, val, sign, abs(diff)))
        prev = c
    return rows


_PANELS = {}
MAX_CACHED = 2     # a real panel is ~1 GB; the cache never keeps more than this many alive


def cached_panel(db_path, asof: Optional[str] = None):
    """`panel.load_panel(db_path, asof)`, kept for reuse; the least recently used panel is dropped
    when more than MAX_CACHED are held."""
    from twsig import panel

    p = Path(db_path).resolve()
    st = p.stat()
    key = (str(p), st.st_mtime_ns, st.st_size, asof)
    if key in _PANELS:
        _PANELS[key] = _PANELS.pop(key)          # most recently used goes last
    else:
        _PANELS[key] = panel.load_panel(p, asof=asof)
        while len(_PANELS) > MAX_CACHED:
            del _PANELS[next(iter(_PANELS))]
    return _PANELS[key]


def _same(a, b) -> bool:
    if pd.isna(a) or pd.isna(b):
        return bool(pd.isna(a) and pd.isna(b))
    return bool(a == b)


def _check_row(cut, full, d) -> None:
    assert cut.index[-1] == d, f"{d} is not the last date of the panel loaded as of {d}"
    if isinstance(cut, pd.DataFrame):
        rc, rf = cut.loc[d], full.loc[d]
        extra = rf.drop(rc.index)
        empty = ~extra.astype(bool) if extra.dtype == bool else extra.isna()
        assert empty.all(), f"{d}: codes first traded after d carry values: {extra[~empty]}"
        pd.testing.assert_series_equal(rc, rf.reindex(rc.index), check_names=False, obj=f"row {d}")
    else:
        assert _same(cut.loc[d], full.loc[d]), f"{d}: {cut.loc[d]!r} != {full.loc[d]!r}"


def assert_no_lookahead(fn: Callable, db_path, dates) -> None:
    """For every d, the row d of fn(panel loaded as of d) must equal row d of fn(full panel).

    Columns present only in the full panel (codes first traded after d) must be empty
    (NaN or False) on row d.
    """
    full = fn(cached_panel(db_path))
    for d in dates:
        _check_row(fn(cached_panel(db_path, asof=d)), full, d)


def _evaluate(fns: dict, db_path, asof=None) -> dict:
    """Load one panel, evaluate every function on it and return only the (copied) results.

    The panel goes out of scope on return, so nothing here keeps it alive.
    """
    from twsig import panel

    P = panel.load_panel(db_path, asof=asof)
    return {n: f(P).copy() for n, f in fns.items()}


def assert_no_lookahead_all(fns: dict, db_path, dates) -> None:
    """`assert_no_lookahead` for several functions {name: fn} with one real panel alive at a time.

    The panel cache is emptied first; the full panel is evaluated and released, then each cut date
    is loaded once, every function evaluated on it, and the panel released. A failure names the
    function and the date.
    """
    _PANELS.clear()
    full = _evaluate(fns, db_path)
    for d in dates:
        cut = _evaluate(fns, db_path, d)
        for name in fns:
            try:
                _check_row(cut[name], full[name], d)
            except AssertionError as e:
                raise AssertionError(f"{name} @ {d}: {e}") from e


def load(name: str):
    with open(FIXTURES / name, encoding="utf-8") as f:
        return json.load(f)


class FakeTransport:
    """Callable usable as `Fetcher(transport=...)`.

    A URL containing a route key gets that route's value (a string is returned, an
    exception is raised, any other callable is called with the URL and its result
    returned); the longest matching key wins. A URL matching no key is a bug
    in the test, so it raises AssertionError.
    """

    def __init__(self, routes):
        self.routes = routes
        self.calls = []

    def __call__(self, url):
        self.calls.append(url)
        keys = [k for k in self.routes if k in url]
        if not keys:
            raise AssertionError(f"no route for {url}")
        value = self.routes[max(keys, key=len)]
        if isinstance(value, BaseException) or (isinstance(value, type) and issubclass(value, BaseException)):
            raise value
        if callable(value):
            return value(url)
        return value

    def count(self, substr: str) -> int:
        return sum(1 for u in self.calls if substr in u)
