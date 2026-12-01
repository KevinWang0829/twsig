import copy
import json

import numpy as np
import pandas as pd
import pytest
from helpers import bars, bdays, make_db

from twsig import config, panel, rules
from twsig.daily import market
from twsig.signals import shock, trend

RULES = {"shock": {"level": "參考", "drop": 0.07, "spacing": 40},
         "rebound": {"level": "參考", "limit_up_level": "通過"},
         "trend": {"level": "參考", "ma": 200, "default_on": False}}


def idx_frame(vals, start="2018-01-01"):
    dates = pd.Index(bdays(start, len(vals)), name="date")
    return pd.DataFrame({config.TR_INDEX: np.asarray(vals, float)}, index=dates)


def at(idx, i, **kw):
    return market.state(idx, idx.index[i], RULES, kw.get("P"), kw.get("O"), kw.get("names", {}))


def fall_series():
    v = np.full(500, 100.0)
    v[250:] = 92.0
    v[260:290] = 80.0                    # deeper fall inside the spacing: no new alert
    v[290:310] = 92.0
    v[310:] = 84.0                       # 60 sessions after the first alert: second alert
    return idx_frame(v)


def test_shock_alert_spacing_and_counters():
    idx = fall_series()
    states = [at(idx, i) for i in range(len(idx))]
    alerts = [i for i, s in enumerate(states) if s["shock"]["alert_today"]]
    assert alerts == [250, 310]
    assert states[249]["shock"]["last_alert"] is None and states[249]["shock"]["sessions_since"] is None
    for k in range(0, 40):
        s = states[250 + k]["shock"]
        assert s["last_alert"] == idx.index[250] and s["sessions_since"] == k
        assert s["alert_today"] == (k == 0)
    assert states[310]["shock"]["last_alert"] == idx.index[310] and states[310]["shock"]["sessions_since"] == 0
    assert states[320]["shock"]["sessions_since"] == 10
    for k in (41, 50, 59):                                    # past the spacing, before the second alert
        s = states[250 + k]["shock"]
        assert s["last_alert"] == idx.index[250] and s["sessions_since"] == k and not s["alert_today"]
    assert states[250]["dd20"] == pytest.approx(-0.08) and states[250]["index_close"] == 92.0
    assert states[250]["shock"]["level"] == "參考" and states[250]["date"] == idx.index[250]


def test_nan_and_json_native():
    idx = fall_series()
    s = at(idx, 3)
    assert s["dd20"] is None
    for i in (3, 250, 400):
        json.dumps(at(idx, i), allow_nan=False)


def two_flips():
    v = np.concatenate([100 + 0.1 * np.arange(300), 130 - 0.5 * np.arange(120), 70 + 1.0 * np.arange(250)])
    return idx_frame(v)


def test_trend_changes_only_on_flipping_month_open():
    idx = two_flips()
    st = trend.state(idx[config.TR_INDEX])
    months = pd.Series(idx.index).str[:7]
    opens = (months != months.shift(1)).values
    flips = [i for i in range(1, len(idx)) if st.iloc[i] != st.iloc[i - 1]]
    assert len(flips) == 2 and all(opens[i] for i in flips)
    assert sum(opens[1:]) > 10                                   # many month-opens keep the state
    since, seen = None, []
    for i in range(len(idx)):
        s = at(idx, i)["trend"]
        assert s["out"] == bool(st.iloc[i])
        assert s["changed_today"] == (i in flips)
        if i in flips:
            since = idx.index[i]
        assert s["since"] == since
        seen.append(s["out"])
    assert seen[0] is False and True in seen and seen[-1] is False
    assert at(idx, flips[0])["trend"]["since"] == idx.index[flips[0]]
    assert at(idx, len(idx) - 1)["trend"]["since"] == idx.index[flips[1]]


def test_trend_since_null_without_flip():
    idx = idx_frame(100 + 0.1 * np.arange(300))
    assert at(idx, 299)["trend"] == {"out": False, "since": None, "changed_today": False,
                                     "out_if_month_ends_today": False, "level": "參考"}


def test_out_if_month_ends_today_is_the_next_months_state_on_a_months_last_session():
    idx = two_flips()
    s = idx[config.TR_INDEX]
    ma = s.rolling(200).mean()
    months = pd.Series(idx.index).str[:7]
    last_of_month = (months != months.shift(-1)).values
    seen = set()
    for i in range(len(idx)):
        v = at(idx, i)["trend"]["out_if_month_ends_today"]
        assert v == bool(s.iloc[i] < ma.iloc[i])                  # includes the day; False before 200 closes
        seen.add(v)
        if last_of_month[i] and i + 1 < len(idx):
            assert at(idx, i + 1)["trend"]["out"] == v            # what the next month's state turns out to be
    assert seen == {True, False}


def test_unknown_date_and_rule_mismatch():
    idx = fall_series()
    with pytest.raises(ValueError, match="2018-01-06"):
        market.state(idx, "2018-01-06", RULES, None, None, {})        # a Saturday
    for sec, key, val in (("shock", "drop", 0.08), ("shock", "spacing", 20), ("trend", "ma", 60),
                          ("trend", "default_on", True)):
        bad = copy.deepcopy(RULES)
        bad[sec][key] = val
        with pytest.raises(ValueError, match=f"{sec}.{key}"):
            market.state(idx, idx.index[250], bad, None, None, {})
    for sec, key in (("shock", "level"), ("rebound", "level"), ("rebound", "limit_up_level"), ("trend", "level")):
        bad = copy.deepcopy(RULES)
        del bad[sec][key]
        with pytest.raises(ValueError, match=f"{sec}.{key}"):
            market.state(idx, idx.index[250], bad, None, None, {})
    del_ = copy.deepcopy(RULES)
    del del_["trend"]["ma"]
    with pytest.raises(ValueError):
        market.state(idx, idx.index[250], del_, None, None, {})


# ---------------------------------------------------------------- rebound day and its limit-up list
N = 36
REBOUND_I = 34


def rebound_index():
    v = [100.0] * 30 + [97, 94, 92, 92 * 1.005, 92 * 1.005 * 1.025, 92 * 1.005 * 1.025 * 1.03]
    return idx_frame(v, "2020-01-01")


def stock(code, jump_days, base=50.0):
    """Flat, then +10% locked limit-up closes on the given positions (then flat again)."""
    closes, c = [], base
    for i in range(N):
        if i in jump_days:
            c = round(c * 1.10, 2)
        closes.append(c)
    return bars(code, bdays("2020-01-01", N), closes, locked=set(jump_days))


def panels(tmp_path):
    twse = make_db(tmp_path, px=stock("1103", {33}) + stock("1102", {REBOUND_I}) + stock("1101", {REBOUND_I})
                   + stock("1104", {REBOUND_I}, base=8.0) + stock("9101", {REBOUND_I}) + stock("1105", set()))
    tpex = make_db(tmp_path, market="tpex", px=stock("6201", {REBOUND_I}) + stock("3001", {REBOUND_I})
                   + stock("6202", set()))
    return panel.load_panel(twse), panel.load_panel(tpex)


NAMES = {"1101": "台泥", "1102": "亞泥", "6201": "A櫃", "3001": "B櫃"}


def test_rebound_day_lists_in_range_limit_up_closers(tmp_path):
    P, O = panels(tmp_path)
    assert P.lu.loc[P.dates[REBOUND_I], "9101"] and not P.univ.loc[P.dates[REBOUND_I], "9101"]
    assert P.lu.loc[P.dates[REBOUND_I], "1104"] and not P.univ.loc[P.dates[REBOUND_I], "1104"]
    idx = rebound_index()
    s = market.state(idx, idx.index[REBOUND_I], RULES, P, O, NAMES)
    assert s["rebound"]["today"] is True and s["rebound"]["limit_up_level"] == "通過"
    assert s["rebound"]["limit_up_markets"] == ["twse", "tpex"]
    assert s["rebound"]["limit_up"] == [
        {"code": "1101", "name": "台泥", "market": "twse"}, {"code": "1102", "name": "亞泥", "market": "twse"},
        {"code": "3001", "name": "B櫃", "market": "tpex"}, {"code": "6201", "name": "A櫃", "market": "tpex"}]
    json.dumps(s, allow_nan=False)


def test_without_otc_panel_and_missing_name(tmp_path):
    P, _ = panels(tmp_path)
    idx = rebound_index()
    s = market.state(idx, idx.index[REBOUND_I], RULES, P, None, {"1101": "台泥"})
    assert s["rebound"]["limit_up_markets"] == ["twse"]
    assert s["rebound"]["limit_up"] == [{"code": "1101", "name": "台泥", "market": "twse"},
                                        {"code": "1102", "name": "", "market": "twse"}]


def test_non_string_names_become_empty_strings(tmp_path):
    P, _ = panels(tmp_path)
    idx = rebound_index()
    s = market.state(idx, idx.index[REBOUND_I], RULES, P, None, {"1101": float("nan"), "1102": None})
    assert [x["name"] for x in s["rebound"]["limit_up"]] == ["", ""]
    json.dumps(s, allow_nan=False)


def test_missing_twse_panel_on_rebound_day():
    idx = rebound_index()
    with pytest.raises(ValueError, match="twse panel"):
        market.state(idx, idx.index[REBOUND_I], RULES, None, None, {})


def test_not_a_rebound_day_lists_nothing(tmp_path):
    P, O = panels(tmp_path)
    idx = rebound_index()
    assert P.lu.loc[P.dates[33], "1103"] and P.univ.loc[P.dates[33], "1103"]
    for i in (33, 35):
        s = market.state(idx, idx.index[i], RULES, P, O, NAMES)
        assert s["rebound"]["today"] is False and s["rebound"]["limit_up"] == []
        assert s["rebound"]["limit_up_markets"] == ["twse", "tpex"]


def test_panel_must_cover_rebound_day(tmp_path):
    P, O = panels(tmp_path)
    cut = panel.load_panel(make_db(tmp_path, name="short.db", px=stock("1101", set())[:20]))
    idx = rebound_index()
    with pytest.raises(ValueError, match=idx.index[REBOUND_I]):
        market.state(idx, idx.index[REBOUND_I], RULES, cut, None, {})
    with pytest.raises(ValueError, match=idx.index[REBOUND_I]):
        market.state(idx, idx.index[REBOUND_I], RULES, P, cut, {})
    market.state(idx, idx.index[10], RULES, cut, None, {})        # not a rebound day: no panel needed


# ---------------------------------------------------------------- no look-ahead
def cut_panel(tmp_path, d, tag):
    rows = lambda code, jumps: [r for r in stock(code, jumps) if r[0] <= d]
    twse = make_db(tmp_path, name=f"cut_{tag}.db", px=rows("1101", {REBOUND_I}) + rows("1102", {REBOUND_I}))
    return panel.load_panel(twse)


def test_no_lookahead(tmp_path):
    full_idx = fall_series()
    for i in (100, 250, 251, 310, 499):
        d = full_idx.index[i]
        assert market.state(full_idx[full_idx.index <= d], d, RULES, None, None, {}) == at(full_idx, i)
    v = two_flips()
    flips = [i for i in range(1, len(v)) if at(v, i)["trend"]["changed_today"]]
    assert flips == [325, 456]
    for i in (299, 325, 330, 420, 456, 600):
        assert at(v.iloc[:i + 1], i) == at(v, i)
    P, _ = panels(tmp_path)
    ridx = rebound_index()
    for i in (30, 33, REBOUND_I):
        d = ridx.index[i]
        full = market.state(ridx, d, RULES, P, None, NAMES)
        part = market.state(ridx[ridx.index <= d], d, RULES, cut_panel(tmp_path, d, i), None, NAMES)
        assert part == full, d


# ---------------------------------------------------------------- real data
seed = pytest.mark.skipif(not config.TWSE_DB.exists(), reason="data/tw.db missing")


@pytest.mark.seed
@seed
def test_seed_agrees_with_signal_tables():
    idx = panel.load_index(config.TWSE_DB)
    s = idx[config.TR_INDEX].astype(float)
    tb, st = shock.table(s), trend.state(s)
    r = rules.load(config.RULES_DIR / "rules.json")
    trigger = tb.index[tb.shock_alert.values][-1]
    rebound = tb.index[tb.rebound_day.values][-1]
    P = panel.load_panel(config.TWSE_DB, asof=config.SPIKE_ASOF)
    days = [config.SPIKE_ASOF, trigger, rebound]
    assert trigger in P.dates and rebound in P.dates
    for d in days:
        out = market.state(idx, d, r, P, None, {})
        row = tb.loc[d]
        prev = s.index[:s.index.get_loc(d) + 1]
        alerts = tb.index[tb.shock_alert.values]
        alerts = alerts[alerts <= d]
        assert out["index_close"] == s.loc[d] and out["dd20"] == pytest.approx(row.dd20)
        assert out["shock"]["alert_today"] == bool(row.shock_alert)
        assert out["shock"]["above200"] == bool(row.above200)
        assert out["shock"]["last_alert"] == alerts[-1]
        assert out["shock"]["sessions_since"] == len(prev) - 1 - s.index.get_loc(alerts[-1])
        assert out["rebound"]["today"] == bool(row.rebound_day)
        assert out["trend"]["out"] == bool(st.loc[d])
        assert out["shock"]["level"] == r["shock"]["level"] and out["trend"]["level"] == r["trend"]["level"]
        assert out["rebound"]["limit_up_level"] == r["rebound"]["limit_up_level"]
        json.dumps(out, allow_nan=False)
    assert market.state(idx, trigger, r, P, None, {})["shock"]["alert_today"] is True
    out = market.state(idx, rebound, r, P, None, {})
    direct = sorted(c for c in P.codes if P.lu.loc[rebound, c] and P.univ.loc[rebound, c])
    assert out["rebound"]["today"] and direct
    assert [x["code"] for x in out["rebound"]["limit_up"]] == direct
    assert {x["market"] for x in out["rebound"]["limit_up"]} == {"twse"}
    assert out["rebound"]["limit_up_markets"] == ["twse"]
