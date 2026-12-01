import numpy as np
import pytest
from desk_helpers import make_desk_world
from helpers import bars, bdays, make_db
from test_daily_stocks import NO_NOTICES, REF, RULES, hold

from twsig import config, panel
from twsig.daily import series, stocks


@pytest.fixture(scope="module")
def desk(tmp_path_factory):
    return make_desk_world(tmp_path_factory.mktemp("series"))


@pytest.fixture
def worlds(desk, monkeypatch):
    for k, v in desk["config"].items():
        monkeypatch.setattr(config, k, v)
    return panel.load_panel(desk["tw"]), panel.load_panel(desk["tp"])


def test_last_point_is_todays_close_and_line_matches_the_state_exit_line(desk, worlds):
    P, _ = worlds
    d = desk["D"][-1]
    s = series.one(P, "1101", d)
    assert s["code"] == "1101" and s["market"] == "twse"
    assert s["price"][-1] == pytest.approx(P.close["1101"].iloc[-1]) and s["dates"][-1] == d
    day = stocks.Day(P, "twse", d, NO_NOTICES)
    entry = stocks.state(day, hold("1101", desk["D"][40]), "holding", RULES, REF, None, "x")
    assert s["line"][-1] == pytest.approx(entry["exit"]["line"])
    assert len(s["dates"]) == len(s["price"]) == len(s["line"]) == 250
    assert all(type(v) is float for v in s["price"]) and all(type(v) is float for v in s["line"])


def test_scaling_survives_an_ex_dividend_day(tmp_path):
    D = bdays("2020-01-01", 120)
    c = [100.0 + 0.1 * i for i in range(100)]
    ex = 100
    c += [(c[-1] - 10.0) + 0.1 * k for k in range(20)]       # the dividend of 10 drops the raw close
    rows = bars("1101", D, c)
    rows[ex] = (D[ex], "1101", c[ex], c[ex], c[ex], c[ex], 1000, 1e8, "X", None)
    P = panel.load_panel(make_db(tmp_path, px=rows, actions=[(D[ex], "1101", "div", c[ex - 1], c[ex])]))
    s = series.one(P, "1101", D[-1])
    k = ex - (len(D) - len(s["dates"]))
    price = s["price"]
    assert c[ex] / c[ex - 1] < 0.92
    assert price[k] / price[k - 1] == pytest.approx(1.0)      # a day without a real return, not the raw -9%
    assert price[-1] == pytest.approx(c[-1])
    assert price[0] == pytest.approx(c[0] * c[ex] / c[ex - 1])     # earlier prices, scaled into today's terms


def test_window_length_and_leading_nones(desk, worlds):
    P, _ = worlds
    d = desk["D"][-1]
    s = series.one(P, "1101", d, sessions=30)
    assert len(s["dates"]) == len(s["price"]) == len(s["line"]) == 30
    assert s["dates"] == list(P.dates[-30:])
    assert all(v is not None for v in s["line"])
    early = series.one(P, "1101", desk["D"][20], sessions=30)         # only 21 sessions exist; line needs 60
    assert len(early["dates"]) == 21 and early["line"] == [None] * 21
    assert all(v is not None for v in early["price"])


def test_leading_nones_when_the_stock_lists_late(tmp_path):
    D = bdays("2020-01-01", 100)
    rows = bars("1101", D[30:], [50.0 + i for i in range(70)])
    P = panel.load_panel(make_db(tmp_path, px=rows + bars("1102", D, [10.0] * 100)))
    s = series.one(P, "1101", D[-1], sessions=100)
    assert s["price"][:30] == [None] * 30 and s["price"][30] is not None
    assert s["line"][:30 + 59] == [None] * 89 and s["line"][89] is not None


def test_unknown_code_is_none(desk, worlds):
    P, _ = worlds
    assert series.one(P, "9999", desk["D"][-1]) is None
    assert series.one(P, "1101", "1999-01-01") is None             # nothing traded up to that date


def test_bundle_without_a_market_takes_the_first_panel_and_skips_unknown_codes(desk, worlds):
    tw, tp = worlds
    d = desk["D"][-1]
    out = series.bundle({"twse": tw, "tpex": tp}, {"1101": None, desk["otc_code"]: None, "9999": None}, d)
    assert out["date"] == d and list(out["series"]) == ["1101", desk["otc_code"]]
    assert out["series"]["1101"]["market"] == "twse" and out["series"][desk["otc_code"]]["market"] == "tpex"
    assert series.bundle({"twse": tw}, {desk["otc_code"]: None}, d) == {"date": d, "series": {}}
    both = series.bundle({"tpex": tp, "twse": tw}, {"1101": None}, d)
    assert both["series"]["1101"] == series.one(tw, "1101", d)
    assert series.bundle({"twse": tw, "tpex": tp}, {"1101": "twse", desk["otc_code"]: "tpex"}, d) == out


def test_bundle_draws_a_code_from_the_market_the_state_reports(tmp_path):
    D = bdays("2020-01-01", 100)
    tw = panel.load_panel(make_db(tmp_path, "twse", px=bars("1101", D[:50], [50.0] * 50), name="tw.db"))
    tp = panel.load_panel(make_db(tmp_path, "tpex", px=bars("1101", D[50:], [60.0 + i for i in range(50)]),
                                  name="tp.db"))
    moved = series.bundle({"twse": tw, "tpex": tp}, {"1101": "tpex"}, D[-1])["series"]["1101"]
    assert moved["market"] == "tpex" and moved["dates"][-1] == D[-1] and moved == series.one(tp, "1101", D[-1])
    assert series.bundle({"twse": tw, "tpex": tp}, {"1101": None}, D[-1])["series"]["1101"]["market"] == "twse"
    assert series.bundle({"twse": tw}, {"1101": "tpex"}, D[-1])["series"] == {}       # its market not loaded


def test_no_lookahead(desk, worlds, monkeypatch):
    P, _ = worlds
    d = desk["D"][300]
    cut = panel.load_panel(desk["tw"], asof=d)
    assert series.one(P, "1101", d) == series.one(cut, "1101", d)
    assert np.isfinite(series.one(P, "1101", d)["price"][-1])
