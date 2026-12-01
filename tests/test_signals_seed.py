"""No-look-ahead of every signal on the real database (needs data/tw.db)."""
import pytest
from helpers import assert_no_lookahead_all

from twsig import config
from twsig.signals import crowd, revenue, shock, washout

pytestmark = [pytest.mark.seed, pytest.mark.skipif(not config.TWSE_DB.exists(), reason="data/tw.db missing")]

FUNCTIONS = {
    "revenue.ratio_asof": revenue.ratio_asof,
    "crowd.runup_events": crowd.runup_events,
    "crowd.components[mchg]": lambda P: crowd.components(P)["mchg"],
    "shock.table": lambda P: shock.table(P.idx[config.TR_INDEX].astype(float)),
    "washout.events": washout.events,
}


def test_no_lookahead_on_real_data():
    assert_no_lookahead_all(FUNCTIONS, config.TWSE_DB, ["2012-03-12", "2020-03-19", "2026-11-20"])
