"""Market state per Taiwan session: the VIX and the US rate cycle.

Every value a session sees comes from a US date strictly before it (`directions.us_aligned`)."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from twsig.pick import store
from twsig.pick.directions import us_aligned
from twsig.timing import settings

RATE_STATES = ("none", "hiking", "cutting")


def load_macro(db: Path, asof: str | None = None) -> pd.DataFrame:
    """The `macro` table (rows = US dates up to `asof`, columns = series id), read-only."""
    con = store.connect_ro(db)
    try:
        rows = con.execute("SELECT date, series, value FROM macro WHERE date<=?",
                           (asof or "9999-12-31",)).fetchall()
    finally:
        con.close()
    t = pd.DataFrame.from_records(rows, columns=["date", "series", "value"])
    if t.empty:
        return pd.DataFrame(index=pd.DatetimeIndex([], name="date"), dtype=float)
    w = t.pivot(index="date", columns="series", values="value").sort_index()
    w.index = pd.DatetimeIndex(pd.to_datetime(w.index), name="date")
    w.columns.name = None
    return w.astype(float)


def vix(sessions, macro: pd.DataFrame) -> pd.Series:
    """The VIX each session can see (the latest US close strictly before it)."""
    return us_aligned(sessions, macro[["VIXCLS"]])["VIXCLS"].rename("vix").astype(float)


def rate(sessions, macro: pd.DataFrame) -> pd.Series:
    """Rate state per session: "hiking", "cutting" or "flat" (also when unknown).

    On US dates: s = mean of the last RATE_SMOOTH DFF observations; change = s - s RATE_LOOK observations
    earlier. Hiking if change >= RATE_STEP, cutting if <= -RATE_STEP. The change is then aligned to the
    sessions, so only US dates strictly before a session count."""
    dff = macro["DFF"].dropna()
    s = dff.rolling(settings.RATE_SMOOTH).mean()
    change = (s - s.shift(settings.RATE_LOOK)).to_frame("chg")
    c = us_aligned(sessions, change)["chg"].to_numpy(float)
    label = np.where(c >= settings.RATE_STEP, "hiking", np.where(c <= -settings.RATE_STEP, "cutting", "flat"))
    return pd.Series(label, index=pd.DatetimeIndex(pd.to_datetime(sessions)), name="rate")


_vix, _rate = vix, rate    # `bad` has a parameter named rate


def bad(sessions, macro: pd.DataFrame, vix_level: float, rate: str) -> pd.Series:
    """True on sessions with VIX >= vix_level (when vix_level > 0) or in the given rate state
    (`rate` in "none", "hiking", "cutting"; "none" ignores the rate)."""
    if rate not in RATE_STATES:
        raise ValueError(f"rate must be one of {RATE_STATES}, got {rate!r}")
    out = pd.Series(False, index=pd.DatetimeIndex(pd.to_datetime(sessions)))
    if vix_level > 0:
        out |= (_vix(sessions, macro) >= vix_level).to_numpy()
    if rate != "none":
        out |= _rate(sessions, macro).to_numpy() == rate
    return out

