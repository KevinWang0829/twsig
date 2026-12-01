from helpers import load

from twsig.sources import twse


def test_prices():
    px, idx = twse.parse_prices("2026-11-20", load("twse_MI_INDEX_20261120.json"))
    assert ("2026-11-20", "2327", 305.5, 314.5, 295.0, 296.0, 69774078, 21053043126, "-", 26.5) in px
    assert ("2026-11-20", "0050", 87.25, 88.05, 83.95, 84.45, 874056273, 74858941327, "-", 5.75) in px
    assert ("2026-11-20", "發行量加權股價報酬指數", 83329.36) in idx
    assert ("2026-11-20", "發行量加權股價指數", 36033.29) in idx


def test_margin():
    rows, mkt = twse.parse_margin("2026-11-20", load("twse_MI_MARGN_20261120.json"))
    assert ("2026-11-20", "2327", 2291, 4388, 125, 34691, 759) in rows
    assert ("2026-11-20", "融資金額(仟元)", 484368360, 435227267) in mkt


def test_daytrade():
    assert ("2026-11-20", "2327", 43611000) in twse.parse_daytrade("2026-11-20", load("twse_TWTB4U_20261120.json"))


def test_actions():
    assert ("2026-07-21", "0050", "exr", 99.2, 98.6) in twse.parse_actions("exr", load("twse_TWT49U_202607.json"))
    assert ("2025-08-25", "2327", "par", 546.0, 136.5) in twse.parse_actions("par", load("twse_TWTB8U_2025.json"))


def test_no_data_and_num():
    assert twse.is_no_data(load("twse_nodata.json"))
    assert not twse.is_no_data({"stat": "OK"})
    assert twse.num("1,234.5") == 1234.5 and twse.num("--") is None and twse.num("<p>3</p>", int) == 3
    assert twse.roc_to_iso("115年07月21日") == "2026-07-21"


# --- F1: an OK answer must hold this day's stock table ------------------------------------
import copy

import pytest

PRICES, MARGIN, DAYTRADE = "twse_MI_INDEX_20261120.json", "twse_MI_MARGN_20261120.json", "twse_TWTB4U_20261120.json"
PARSERS = {PRICES: twse.parse_prices, MARGIN: twse.parse_margin, DAYTRADE: twse.parse_daytrade}
STOCK_FIRST = {PRICES: "證券代號", MARGIN: "代號", DAYTRADE: "證券代號"}


def _without_stock_table(name):
    p = load(name)
    p["tables"] = [t for t in p["tables"] if (t.get("fields") or [""])[0] != STOCK_FIRST[name]]
    return p


def _empty_stock_table(name):
    p = load(name)
    for t in p["tables"]:
        if (t.get("fields") or [""])[0] == STOCK_FIRST[name]:
            t["data"] = []
    return p


@pytest.mark.parametrize("name", list(PARSERS))
def test_ok_answer_without_stock_table_is_not_published(name):
    with pytest.raises(twse.NotPublished):
        PARSERS[name]("2026-11-20", _without_stock_table(name))


@pytest.mark.parametrize("name", list(PARSERS))
def test_ok_answer_with_zero_stock_rows_is_not_published(name):
    with pytest.raises(twse.NotPublished):
        PARSERS[name]("2026-11-20", _empty_stock_table(name))


@pytest.mark.parametrize("name", list(PARSERS))
def test_answer_for_another_day_is_not_published(name):
    assert load(name)["date"] == "20261120"            # all three by-day reports carry date=YYYYMMDD
    with pytest.raises(twse.NotPublished):
        PARSERS[name]("2026-11-19", load(name))
    with pytest.raises(twse.NotPublished):
        twse.check_date("2026-11-19", load(name))
    twse.check_date("2026-11-20", load(name))


def test_ok_answer_without_date_is_not_published():
    p = load(PRICES)
    del p["date"]
    with pytest.raises(twse.NotPublished):
        twse.check_date("2026-11-20", p)


def test_no_data_answer_passes_the_date_check():
    twse.check_date("2026-11-22", load("twse_nodata.json"))   # the no-data answer carries no date


# --- F3: from 2009-01-05 a prices day needs the total-return index row ---------------------
def _drop_index(p, name):
    p = copy.deepcopy(p)
    for t in p["tables"]:
        t["data"] = [r for r in (t.get("data") or []) if not (r and str(r[0]).strip() == name)]
    return p


def test_prices_without_total_return_index_is_not_published():
    with pytest.raises(twse.NotPublished):
        twse.parse_prices("2026-11-20", _drop_index(load(PRICES), "發行量加權股價報酬指數"))


def test_prices_without_price_index_is_accepted():
    px, idx = twse.parse_prices("2026-11-20", _drop_index(load(PRICES), "發行量加權股價指數"))
    assert len(px) == 3 and [r[1] for r in idx] == ["發行量加權股價報酬指數"]


def test_prices_before_2009_need_no_index():
    p = _drop_index(_drop_index(load(PRICES), "發行量加權股價報酬指數"), "發行量加權股價指數")
    p["date"] = "20081231"
    px, idx = twse.parse_prices("2008-12-31", p)
    assert len(px) == 3 and idx == []
    p["date"] = "20090105"
    with pytest.raises(twse.NotPublished):
        twse.parse_prices("2009-01-05", p)
