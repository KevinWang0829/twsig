import sqlite3

import pytest

from twsig import config
from twsig.backtest import report


def test_connect_creates_the_tables_and_the_folder(tmp_path):
    from twsig.pick import store
    p = tmp_path / "a" / "us.db"
    assert not p.exists()
    con = store.connect(p, store.US_SCHEMA)
    names = {r[0] for r in con.execute("select name from sqlite_master where type='table'")}
    con.close()
    assert {"us_px", "macro", "tw_idx", "done"} <= names
    con = store.connect(tmp_path / "b" / "news.db", store.NEWS_SCHEMA)
    names = {r[0] for r in con.execute("select name from sqlite_master where type='table'")}
    con.close()
    assert {"news", "done"} <= names


def test_connect_ro_refuses_writes(tmp_path):
    from twsig.pick import store
    p = tmp_path / "us.db"
    store.connect(p, store.US_SCHEMA).close()
    con = store.connect_ro(p)
    with pytest.raises(sqlite3.OperationalError):
        con.execute("insert into done values('a','b',1)")
    con.close()


def test_settings_are_outside_the_frozen_files():
    from twsig.pick import settings
    rel = str(settings.__file__)
    assert not any(rel.endswith(f) for f in report.COMPUTATION_FILES)
    assert settings.HOLDOUT_END == config.HOLDOUT[1]
    assert settings.HOLDOUT_START == config.HOLDOUT[0]
    assert settings.DESIGN == config.DESIGN
    assert settings.N_PICKS == 5 and settings.HOLD == 60
    assert settings.US_DB == config.ROOT / "data" / "pick" / "us.db"
