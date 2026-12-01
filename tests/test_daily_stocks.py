import copy

import numpy as np
import pandas as pd
import pytest
from helpers import bars, bdays, make_db

from twsig import panel
from twsig.daily import stocks

RULES = {"core": {"etf": "0050"}, "revenue": {"level": "通過", "publish_day": 11},
         "exit": {"rule": "MA60", "rebuy": True, "level": "通過", "rebuy_level": "參考", "ma_days": 60,
                  "rebuy_window": 120, "rebuy_high": 60},
         "crowd": {"level": "參考", "runup": 0.5, "window": 60},
         "washout": {"enabled": False, "level": None}, "notices": {"level": "未檢驗"}}
REF = {"sorted": {"lu20": [0.0, 1.0, 2.0, 3.0], "mchg": [0.0, 1.0], "dts": [0.1, 0.2, 0.6, 0.7]},
       "terc": [0.2, 0.5]}
NO_NOTICES = pd.DataFrame(columns=["code", "kind", "start", "end", "detail"])


def rules(**kw):
    r = copy.deepcopy(RULES)
    for path, v in kw.items():
        sec, key = path.split("__")
        r[sec][key] = v
    return r


def px_row(d, code, close, sign="X", open_=None):
    o = close if open_ is None else open_
    return (d, code, o, max(o, close), min(o, close), close, 1000, 1e8, sign, None)


def entry(P, date, item, role="holding", r=RULES, ref=REF, core=None, notices=NO_NOTICES):
    day = stocks.Day(P, "twse", date, notices)
    return stocks.state(day, item, role, r, ref, core, "名")


def hold(code, d, price=100.0):
    return {"code": code, "buy_date": d, "shares": 1000, "price": price}


# --- exit line across an ex-dividend day and a 4-for-1 par change ----------------------------

D = bdays("2020-01-01", 260)
EXDIV, PAR = 150, 170
FACTORS = {EXDIV: 190 / 200, PAR: 47.5 / 190}


def action_closes():
    c = [100.0 + i for i in range(100)] + [200.0] * 50 + [190.0] * 20 + [47.5] * 30
    c += [45.0, 40.0, 47.5, 47.5, 30.0] + [30.0] * 55
    return c


@pytest.fixture(scope="module")
def action_panel(tmp_path_factory):
    c = action_closes()
    rows = bars("1101", D, c)
    for k in FACTORS:
        rows[k] = px_row(D[k], "1101", c[k])
    acts = [(D[EXDIV], "1101", "div", 200.0, 190.0), (D[PAR], "1101", "par", 190.0, 47.5)]
    return panel.load_panel(make_db(tmp_path_factory.mktemp("act"), px=rows, actions=acts)), c


def in_todays_prices(c, t):
    """c_s expressed in day t's prices: multiplied by every action factor after s up to t."""
    out = []
    for s in range(t + 1):
        f = np.prod([v for k, v in FACTORS.items() if s < k <= t])
        out.append(c[s] * f)
    return np.array(out)


@pytest.mark.parametrize("rule", ["MA60", "T15"])
def test_exit_line_in_todays_prices_across_a_dividend_and_a_split(action_panel, rule):
    P, c = action_panel
    buy = 50
    first_hit = None
    for t in range(buy, len(D)):
        e = entry(P, D[t], hold("1101", D[buy]), r=rules(exit__rule=rule))
        x = in_todays_prices(c, t)
        if rule == "MA60":
            want = x[t - 59:].mean() if t >= 59 else None
            hit = want is not None and c[t] < want
        else:
            want = 0.85 * x[buy:].max()
            hit = c[t] <= want
        ex = e["exit"]
        assert e["status"] == "ok" and ex["rule"] == rule and ex["close"] == c[t]
        if want is None:
            assert ex["line"] is None and ex["distance"] is None and not ex["breached"]
        else:
            assert ex["line"] == pytest.approx(want, rel=1e-12), t
            assert ex["distance"] == pytest.approx(c[t] / want - 1, rel=1e-9, abs=1e-12)
        assert ex["breached"] == hit, t
        if hit and first_hit is None:
            first_hit = t
        assert ex["breached_on"] == (D[first_hit] if first_hit is not None else None), t
        assert ex["level"] == "通過"
    # the corporate actions move the line exactly by their own factor and breach nothing
    for k, f in FACTORS.items():
        a = entry(P, D[k - 1], hold("1101", D[buy]), r=rules(exit__rule=rule))["exit"]
        b = entry(P, D[k], hold("1101", D[buy]), r=rules(exit__rule=rule))["exit"]
        if rule == "T15":
            assert b["line"] == pytest.approx(a["line"] * f, rel=1e-12)
        assert not b["breached"]
    assert first_hit == (201 if rule == "T15" else 200)


def test_ma60_is_strict_on_a_flat_stretch(action_panel):
    P, c = action_panel
    e = entry(P, D[230], hold("1101", D[50]))["exit"]       # 27 sessions at 30 after higher ones: line above
    assert e["breached"]
    e = entry(P, D[169], hold("1101", D[50]))["exit"]       # 60 flat sessions in today's prices: line == close
    assert e["line"] == pytest.approx(190.0) and e["distance"] == pytest.approx(0.0, abs=1e-12)
    assert not e["breached"]


def test_a_purchase_below_the_line_is_flagged_from_its_first_day(action_panel):
    P, c = action_panel
    e = entry(P, D[240], hold("1101", D[230]))["exit"]      # bought on a day closing below the line
    assert e["breached_on"] == D[230] and e["breached_at_entry"] is True
    e = entry(P, D[240], hold("1101", D[50]))["exit"]       # bought above the line, breached later
    assert e["breached_on"] is not None and e["breached_on"] != D[50] and e["breached_at_entry"] is False
    e = entry(P, D[120], hold("1101", D[110]))["exit"]      # never breached
    assert e["breached_on"] is None and e["breached_at_entry"] is False


def test_unsupported_exit_rule(action_panel):
    P, _ = action_panel
    with pytest.raises(ValueError, match="does not support the exit rule 'SPLIT'"):
        entry(P, D[200], hold("1101", D[50]), r=rules(exit__rule="SPLIT"))
    with pytest.raises(ValueError, match="does not support the exit rule 'SPLIT'"):
        stocks.check_rules(rules(exit__rule="SPLIT"))
    stocks.check_rules(rules(exit__rule="T15"))
    with pytest.raises(ValueError, match="exit.ma_days"):
        stocks.check_rules(rules(exit__ma_days=50))
    with pytest.raises(ValueError, match="core.etf"):
        stocks.check_rules(rules(core__etf="0056"))
    with pytest.raises(ValueError, match="exit.rebuy_level"):
        stocks.check_rules(rules(exit__rebuy_level=None))


def test_buy_date_on_a_holiday_uses_next_trading_day(action_panel):
    P, c = action_panel
    i = next(k for k in range(55, 100) if pd.Timestamp(D[k]).dayofweek == 0)
    sat = (pd.Timestamp(D[i]) - pd.Timedelta(days=2)).strftime("%Y-%m-%d")
    assert sat not in D
    e = entry(P, D[100], hold("1101", sat, price=160.0))
    assert e["effective_date"] == D[i] and e["since"]["from"] == D[i]
    assert e["since"]["stock_return"] == pytest.approx(c[100] / c[i] - 1)
    assert e["since"]["return_on_price"] == pytest.approx(c[100] / 160.0 - 1)
    assert e["input"] == hold("1101", sat, price=160.0)


def test_return_on_price_across_the_actions(action_panel):
    P, c = action_panel
    e = entry(P, D[180], hold("1101", D[120], price=210.0))       # bought at 210 on a day closing at 200
    adj_ret = (47.5 / FACTORS[PAR] / FACTORS[EXDIV]) / 200 - 1    # = 0: flat in adjusted terms
    assert e["since"]["stock_return"] == pytest.approx(adj_ret, abs=1e-12)
    assert e["since"]["return_on_price"] == pytest.approx((1 + adj_ret) * 200 / 210 - 1)


# --- statuses ----------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def status_panel(tmp_path_factory):
    d = bdays("2020-01-01", 200)
    rows = bars("1101", d, [50.0] * 200)
    rows += bars("1102", d[100:], [50.0] * 100)                      # starts at session 100
    rows += bars("1103", d[:80], [50.0] * 80)                        # last trade at session 79
    rows += bars("1104", d, [5.0 + 0.01 * i for i in range(200)])    # price below 10: out of range
    rows += bars("0050", d, [50.0 + 0.01 * i for i in range(200)])   # the core ETF
    return panel.load_panel(make_db(tmp_path_factory.mktemp("st"), px=rows)), d


def test_statuses_for_halted_stock_early_and_future_dates(status_panel):
    P, d = status_panel
    e = entry(P, d[150], hold("1102", d[99]))
    assert e["status"] == "before_data" and e["exit"] is None and e["revenue"] is None
    assert entry(P, d[150], hold("1102", d[100]))["status"] == "ok"
    e = entry(P, d[50], hold("1102", d[10]))                          # 1102 has no price row yet
    assert e["status"] == "before_data" and e["close"] is None
    e = entry(P, d[150], hold("1101", d[151]))
    assert e["status"] == "future_date" and e["effective_date"] is None and e["close"] == 50.0
    assert entry(P, d[138], hold("1103", d[10]))["status"] == "ok"    # session 79 is the 60th back
    e = entry(P, d[139], hold("1103", d[10]))
    assert e["status"] == "not_trading" and e["exit"] is None and e["notices"] is None
    assert e["effective_date"] == d[10] and e["close"] == 50.0 and not e["traded_today"]
    for e in (entry(P, d[150], hold("1102", d[99])), entry(P, d[139], hold("1103", d[10]))):
        assert set(e) == set(stocks.KEYS)


def test_out_of_universe_stock_is_reported_untested(status_panel):
    P, d = status_panel
    e = entry(P, d[150], hold("1104", d[100]))
    assert e["status"] == "ok" and e["in_universe"] is False and e["tested"] is False
    assert e["exit"] is not None and e["since"] is not None
    e = entry(P, d[150], hold("1101", d[100]))
    assert e["in_universe"] is True and e["tested"] is True


def test_the_core_etf_gets_no_exit_line(status_panel):
    P, d = status_panel
    h = entry(P, d[150], hold("0050", d[100]))
    assert h["status"] == "ok" and h["core"] is True and h["exit"] is None and h["crowd"] is None
    assert h["since"] is not None and h["revenue"] is not None
    s = entry(P, d[150], {"code": "0050", "sell_date": d[100]}, role="sold")
    assert s["status"] == "ok" and s["core"] is True and s["rebuy"] is None
    i = entry(P, d[150], {"code": "0050", "date": d[100], "source": "", "reason": "", "wrong_if": ""}, role="idea")
    assert i["core"] is True and i["crowd"] is None and i["since"] is not None
    assert entry(P, d[150], {"code": "1101", "sell_date": d[100]}, role="sold")["rebuy"] is not None
    o = entry(P, d[150], hold("1101", d[100]))
    assert o["core"] is False and o["exit"] is not None
    assert stocks.blank("0050", "holding", {}, "twse", "", "no_data")["core"] is True
    assert stocks.blank("1101", "holding", {}, "twse", "", "no_data")["core"] is False


def test_roles_get_their_blocks(status_panel):
    P, d = status_panel
    h = entry(P, d[150], hold("1101", d[100]))
    s = entry(P, d[150], {"code": "1101", "sell_date": d[100]}, role="sold")
    i = entry(P, d[150], {"code": "1101", "date": d[100], "source": "", "reason": "", "wrong_if": ""}, role="idea")
    assert h["exit"] and h["crowd"] and h["since"] and h["rebuy"] is None and "return_on_price" in h["since"]
    assert s["rebuy"] and s["exit"] is None and s["crowd"] is None and s["since"] is None
    assert i["crowd"] and i["since"] and i["exit"] is None and i["rebuy"] is None
    assert "return_on_price" not in i["since"]
    for e in (h, s, i):
        assert e["revenue"] is not None and e["notices"] == [] and e["washout"] is None
    assert entry(P, d[150], {"code": "1101", "sell_date": d[100]}, role="sold",
                 r=rules(exit__rebuy=False))["rebuy"] is None


# --- buy-back window -------------------------------------------------------------------------

@pytest.fixture(scope="module")
def rebuy_panel(tmp_path_factory):
    d = bdays("2020-01-01", 400)
    c = [50.0] * 110 + [50.0 * 1.002 ** i for i in range(1, 291)]   # flat, then rising from session 110
    rows = bars("1101", d, c) + bars("1104", d, [x / 10 for x in c])  # 1104: same shape, below 10
    return panel.load_panel(make_db(tmp_path_factory.mktemp("rb"), px=rows)), d


def sold(code, day):
    return {"code": code, "sell_date": day}


def test_rebuy_window_boundaries_and_first_met_day(rebuy_panel):
    P, d = rebuy_panel
    s = 99                                                # sold at session 99; met from session 110
    got = {k: entry(P, d[s + k], sold("1101", d[s]), role="sold")["rebuy"] for k in (0, 1, 11, 12, 120, 121, 200)}
    assert got[0]["window_open"] is False and got[0]["met_today"] is False and got[0]["sessions_left"] == 120
    assert got[1]["window_open"] is True and got[1]["met_today"] is False and got[1]["met_first_on"] is None
    assert got[11]["met_today"] is True and got[11]["met_first_on"] == d[110]
    assert got[12]["met_today"] is True and got[12]["met_first_on"] == d[110]
    assert got[120]["window_open"] is True and got[120]["met_today"] is True and got[120]["sessions_left"] == 0
    assert got[120]["window_ends"] == d[s + 120] and got[1]["window_ends"] is None
    for k in (121, 200):
        assert got[k]["window_open"] is False and got[k]["met_today"] is False
        assert got[k]["met_first_on"] == d[110] and got[k]["window_ends"] == d[s + 120]
        assert got[k]["sessions_left"] == 0 and got[k]["sessions_elapsed"] == k
    assert got[1]["level"] == "參考"                        # exit.rebuy_level, not exit.level


def test_rebuy_window_first_session_counts(rebuy_panel):
    P, d = rebuy_panel
    s = 109                                               # the met day 110 is session 1
    assert entry(P, d[110], sold("1101", d[s]), role="sold")["rebuy"]["met_first_on"] == d[110]
    s = 110                                               # session 0 never counts
    r = entry(P, d[111], sold("1101", d[s]), role="sold")["rebuy"]
    assert r["met_first_on"] == d[111]
    r = entry(P, d[110], sold("1101", d[s]), role="sold")["rebuy"]
    assert r["met_first_on"] is None and not r["met_today"]
    s = 0                                                 # window sessions 1..120: met at 110 counts
    r = entry(P, d[130], sold("1101", d[s]), role="sold")["rebuy"]
    assert r["met_first_on"] == d[110] and r["window_ends"] == d[120]
    r = entry(P, d[130], sold("1101", d[11]), role="sold")["rebuy"]     # window 12..131: met at 110
    assert r["met_first_on"] == d[110]


def test_rebuy_not_met_out_of_range(rebuy_panel):
    P, d = rebuy_panel
    for k in (11, 60, 120):
        r = entry(P, d[99 + k], sold("1104", d[99]), role="sold")["rebuy"]
        assert r["met_today"] is False and r["met_first_on"] is None


# --- revenue ---------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def revenue_panel(tmp_path_factory):
    d = bdays("2020-01-01", 60)
    rows = []
    rev = []
    for code, last, price in (("1101", 50.0, 50.0), ("1102", 100.0, 50.0), ("1103", 150.0, 50.0),
                              ("1104", 200.0, 5.0)):
        rows += bars(code, d, [price] * 60)
        for m in range(1, 13):
            rev.append((code, 2019, m, 100.0))
        rev.append((code, 2020, 1, last))          # January 2020: public from 2020-02-11
    rows += bars("1105", d, [50.0] * 60)          # no revenue: ratio missing
    return panel.load_panel(make_db(tmp_path_factory.mktemp("rev"), px=rows, rev=rev)), d


def test_revenue_published_today_flag_and_rank(revenue_panel):
    P, d = revenue_panel
    it = lambda code, day: entry(P, day, hold(code, d[0]))["revenue"]
    r = it("1103", "2020-02-11")
    assert r == {"month": "2020-01", "ratio": 1.5, "rank_pct": 100.0, "at_high": True, "published_today": True,
                 "level": "通過"}
    assert it("1101", "2020-02-11")["rank_pct"] == pytest.approx(100 / 3)
    assert it("1102", "2020-02-11")["rank_pct"] == pytest.approx(200 / 3)
    assert it("1102", "2020-02-11")["at_high"] is True
    assert it("1101", "2020-02-11")["at_high"] is False
    o = it("1104", "2020-02-11")                     # out of range: placed against the in-range stocks
    assert o["ratio"] == 2.0 and o["rank_pct"] == 100.0
    assert it("1105", "2020-02-11") == {"month": "2020-01", "ratio": None, "rank_pct": None, "at_high": None,
                                        "published_today": True, "level": "通過"}
    assert it("1103", "2020-02-12")["published_today"] is False
    assert it("1103", "2020-02-10")["published_today"] is False
    assert it("1103", "2020-02-10")["month"] == "2019-12" and it("1103", "2020-02-10")["ratio"] is None


def test_published_today_when_the_11th_is_a_weekend(revenue_panel):
    P, d = revenue_panel
    assert "2020-01-11" not in d and "2020-01-13" in d
    assert entry(P, "2020-01-13", hold("1101", d[0]))["revenue"]["published_today"] is True
    assert entry(P, "2020-01-10", hold("1101", d[0]))["revenue"]["published_today"] is False
    assert entry(P, "2020-01-14", hold("1101", d[0]))["revenue"]["published_today"] is False


# --- crowd -----------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def crowd_panel(tmp_path_factory):
    d = bdays("2020-01-01", 200)
    c = [20.0 * 1.01 ** min(i, 70) for i in range(200)]
    dt = [(x, "1101", 500 if i <= 60 else 900) for i, x in enumerate(d)]   # day-trade share changes after the event
    return panel.load_panel(make_db(tmp_path_factory.mktemp("cr"), px=bars("1101", d, c), dt=dt)), d


def test_crowd_top_third_uses_reference_file(crowd_panel):
    P, d = crowd_panel
    idea = {"code": "1101", "date": d[10], "source": "", "reason": "", "wrong_if": ""}
    e = entry(P, d[60], idea, role="idea")["crowd"]
    assert e["active"] and e["event_date"] == d[60]
    assert e["score_pct"] == pytest.approx(100 * (0.25 + 0.5) / 2)          # lu20 0 -> 1/4, dts 0.5 -> 2/4
    assert e["top_third"] is False and e["reference_market"] == "twse" and e["level"] == "參考"
    hi = copy.deepcopy(REF)
    hi["terc"] = [0.2, 0.375]
    assert entry(P, d[60], idea, role="idea", ref=hi)["crowd"]["top_third"] is True
    hi["terc"] = [0.2, 0.376]
    assert entry(P, d[60], idea, role="idea", ref=hi)["crowd"]["top_third"] is False
    assert entry(P, d[59], idea, role="idea")["crowd"]["active"] is False
    e = entry(P, d[119], idea, role="idea")["crowd"]
    assert e["active"] and e["event_date"] == d[60]
    e = entry(P, d[120], idea, role="idea")["crowd"]
    assert e == {"active": False, "event_date": None, "score_pct": None, "top_third": False,
                 "reference_market": "twse", "level": "參考"}


# --- washout ---------------------------------------------------------------------------------

@pytest.mark.parametrize("mb40,want", [(700, "washed"), (1300, "rebuilt"), (1000, "neither")])
def test_washout_pending_before_40_days_then_classified(tmp_path, mb40, want):
    d = bdays("2019-01-01", 400)
    c = [100.0] * 260 + [50.0] * 140                       # crash on session 260
    margin = [(x, "1101", 0, 0, 0, 1000 if i < 300 else mb40, 0) for i, x in enumerate(d)]
    P = panel.load_panel(make_db(tmp_path, px=bars("1101", d, c), margin=margin))
    r = rules(washout__enabled=True, washout__level="通過（上櫃）")
    at = lambda i: entry(P, d[i], hold("1101", d[0]), r=r)["washout"]
    assert at(259) is None
    assert at(260) == {"state": "pending", "event_date": d[260], "level": "通過（上櫃）"}
    assert at(299)["state"] == "pending"
    assert at(300) == {"state": want, "event_date": d[260], "level": "通過（上櫃）"}
    assert at(399)["state"] == want
    assert entry(P, d[300], hold("1101", d[0]))["washout"] is None          # rule disabled


# --- notices and core --------------------------------------------------------------------------

def test_notices_and_idea_return_vs_core(tmp_path):
    d = bdays("2020-01-01", 40)
    rows = bars("1101", d, [50.0 + i for i in range(40)]) + bars("0050", d, [100.0 + 2 * i for i in range(40)])
    P = panel.load_panel(make_db(tmp_path, px=rows))
    notices = pd.DataFrame([("1101", "attention", d[30], d[30], "第一款"),
                            ("1101", "disposition", d[25], d[34], "第一次處置"),
                            ("1102", "attention", d[30], d[30], "x")], columns=NO_NOTICES.columns)
    idea = {"code": "1101", "date": d[10], "source": "朋友", "reason": "r", "wrong_if": "w"}
    e = entry(P, d[30], idea, role="idea", core=P.adj["0050"], notices=notices)
    assert e["notices"] == [{"kind": "attention", "start": d[30], "end": d[30], "detail": "第一款", "new_today": True,
                             "level": "未檢驗"},
                            {"kind": "disposition", "start": d[25], "end": d[34], "detail": "第一次處置",
                             "new_today": False, "level": "未檢驗"}]
    assert e["since"] == {"from": d[10], "stock_return": pytest.approx(80 / 60 - 1),
                          "core_return": pytest.approx(160 / 120 - 1)}
    assert e["input"] == idea and e["name"] == "名" and e["market"] == "twse" and e["role"] == "idea"


def test_t15_peak_counts_from_the_buy_day_only(action_panel):
    P, c = action_panel
    e = entry(P, D[240], hold("1101", D[205]), r=rules(exit__rule="T15"))["exit"]   # bought after the fall
    assert e["line"] == pytest.approx(0.85 * 30.0) and not e["breached"] and e["breached_on"] is None


def test_crowd_score_is_taken_on_the_event_day(crowd_panel):
    P, d = crowd_panel
    day = stocks.Day(P, "twse", d[100], NO_NOTICES)
    assert day.components["dts"].at[d[100], "1101"] == pytest.approx(0.9)   # today's share would score 4/4
    idea = {"code": "1101", "date": d[10], "source": "", "reason": "", "wrong_if": ""}
    e = entry(P, d[100], idea, role="idea")["crowd"]
    assert e["event_date"] == d[60] and e["score_pct"] == pytest.approx(37.5)


def test_ma60_breach_before_the_buy_date_is_not_counted(action_panel):
    P, c = action_panel
    assert entry(P, D[201], hold("1101", D[50]))["exit"]["breached_on"] == D[200]
    buy = 202
    x = lambda t: in_todays_prices(c, t)[t - 59:].mean()
    assert c[202] >= x(202) and c[203] >= x(203) and c[204] < x(204)
    e = entry(P, D[203], hold("1101", D[buy]))["exit"]
    assert e["breached"] is False and e["breached_on"] is None
    assert entry(P, D[210], hold("1101", D[buy]))["exit"]["breached_on"] == D[204]


def test_t15_exact_equality_breaches(tmp_path):
    d = bdays("2020-01-01", 30)
    c = [100.0] * 10 + [200.0] * 5 + [170.0] * 15
    P = panel.load_panel(make_db(tmp_path, px=bars("1101", d, c)))
    a = P.adj["1101"].values
    assert a[15] == 0.85 * a[10:16].max()                     # exactly on the line in adjusted prices
    e = entry(P, d[15], hold("1101", d[5]), r=rules(exit__rule="T15"))["exit"]
    assert e["breached"] is True and e["breached_on"] == d[15] and e["distance"] == pytest.approx(0.0, abs=1e-12)
