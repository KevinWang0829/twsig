"""seed/twse_tr_index_before_2009.csv backs up the total-return index rows the update flow cannot rebuild."""
import csv
import sqlite3

import pytest

from twsig import config
from twsig.sources import twse

BACKUP = config.ROOT / "seed" / "twse_tr_index_before_2009.csv"


def _backup():
    with open(BACKUP, encoding="utf-8", newline="") as f:
        rows = list(csv.reader(f))
    assert rows[0] == ["date", "close"]
    return [(d, float(c)) for d, c in rows[1:]]


def test_backup_covers_2005_to_2008():
    rows = _backup()
    assert rows[0][0] == "2005-01-03" and rows[-1][0] < twse.TR_INDEX_FIRST
    assert [d for d, _ in rows] == sorted({d for d, _ in rows})


@pytest.mark.seed
@pytest.mark.skipif(not config.TWSE_DB.exists(), reason="data/tw.db missing")
def test_backup_equals_the_database():
    con = sqlite3.connect(config.TWSE_DB.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        held = con.execute("SELECT date, close FROM idx WHERE name=? AND date<? ORDER BY date",
                           (config.TR_INDEX, twse.TR_INDEX_FIRST)).fetchall()
    finally:
        con.close()
    assert _backup() == held and len(held) == 991
