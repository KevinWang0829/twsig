import sqlite3

import numpy as np
import pandas as pd
import pytest

from twsig import config
from twsig.pick import settings as pick_settings
from twsig.timing import settings, state


def _macro_db(tmp_path, rows):
    db = tmp_path / "us.db"
    con = sqlite3.connect(db)
    con.execute("create table macro(date text, series text, value real)")
    con.executemany("insert into macro values (?,?,?)", rows)
    con.commit()
    con.close()
    return db


def test_vix_on_a_session_uses_the_previous_us_day():
    us = pd.bdate_range("2020-01-01", periods=10)
    macro = pd.DataFrame({"VIXCLS": np.arange(10.0) + 10}, index=us)
    sessions = pd.bdate_range("2020-01-06", periods=4)
    v = state.vix(sessions, macro)
    assert list(v.index) == list(sessions)
    # Taiwan day D sees US day D-1: Monday sees Friday 2020-01-03 (index 2)
    assert list(v) == [12.0, 13.0, 14.0, 15.0]
    assert v.dtype == float


def _dff_macro():
    # flat 200 days at 1, rising 1 point over 60 days, flat 200, falling 1 point over 60 days, flat 200
    vals = np.concatenate([np.full(200, 1.0), np.linspace(1, 2, 60), np.full(200, 2.0),
                           np.linspace(2, 1, 60), np.full(200, 1.0)])
    idx = pd.bdate_range("2015-01-01", periods=len(vals))
    return pd.DataFrame({"DFF": vals}, index=idx)


def test_rate_state_marks_hiking_and_cutting():
    macro = _dff_macro()
    sessions = macro.index + pd.offsets.BDay(1)
    r = state.rate(sessions, macro)
    assert set(r) == {"flat", "hiking", "cutting"}
    assert r.iloc[150] == "flat"                  # before any move (and during warm-up: NaN -> flat)
    assert r.iloc[200 + 60] == "hiking"           # the rise is inside the 126-observation look
    assert r.iloc[200 + 60 + 20 + 126 + 5] == "flat"
    assert r.iloc[200 + 60 + 200 + 80] == "cutting"
    assert r.iloc[-1] == "flat"
    # only strictly earlier US dates: the first session after the rise starts sees the same as the day before
    first_hike = r.index[(r == "hiking").to_numpy().argmax()]
    assert first_hike > macro.index[200]


def test_bad_combines_vix_and_rate():
    macro = _dff_macro()
    macro["VIXCLS"] = 15.0
    macro.iloc[100, macro.columns.get_loc("VIXCLS")] = 40.0
    sessions = macro.index + pd.offsets.BDay(1)
    r = state.rate(sessions, macro)
    none = state.bad(sessions, macro, 0, "none")
    assert not none.any() and none.dtype == bool
    v = state.bad(sessions, macro, 30, "none")
    assert v.sum() == 1 and v.iloc[100]
    h = state.bad(sessions, macro, 0, "hiking")
    assert (h.to_numpy() == (r == "hiking").to_numpy()).all()
    both = state.bad(sessions, macro, 30, "cutting")
    assert both.sum() == (r == "cutting").sum() + 1
    with pytest.raises(ValueError):
        state.bad(sessions, macro, 0, "up")


def test_load_macro_cuts_at_asof(tmp_path):
    db = _macro_db(tmp_path, [("2018-12-28", "VIXCLS", 20.0), ("2018-12-31", "VIXCLS", 25.0),
                              ("2019-01-02", "VIXCLS", 30.0), ("2018-12-31", "DFF", 2.4)])
    m = state.load_macro(db, "2018-12-31")
    assert list(m.index) == [pd.Timestamp("2018-12-28"), pd.Timestamp("2018-12-31")]
    assert set(m.columns) == {"VIXCLS", "DFF"}
    assert state.load_macro(db).index.max() == pd.Timestamp("2019-01-02")
    with pytest.raises(sqlite3.OperationalError):
        sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True).execute("delete from macro")


def test_settings_are_outside_the_frozen_files():
    assert settings.TIMING_DIR == config.ROOT / "data" / "timing"
    assert settings.TRIALS == settings.TIMING_DIR / "trials.jsonl"
    assert settings.DESIGN == config.DESIGN
    assert settings.US_DESIGN == pick_settings.US_DESIGN
    assert settings.HOLDOUT == (pick_settings.HOLDOUT_START, pick_settings.HOLDOUT_END)
    assert (settings.CAP_PER_DIRECTION, settings.CAP_TOTAL, settings.DD_SLACK) == (8, 40, 0.03)
    assert (settings.RATE_SMOOTH, settings.RATE_LOOK, settings.RATE_STEP) == (20, 126, 0.25)
