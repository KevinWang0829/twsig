import json
import sqlite3

import numpy as np
import pytest
from desk_helpers import buy, events_for, make_desk_world, use
from helpers import make_db
from test_daily_state import cut_db

from twsig import ledger, panel
from twsig.backtest import market
from twsig.daily import candidates, state
from twsig.signals import exitline


@pytest.fixture(scope="module")
def desk(tmp_path_factory):
    return make_desk_world(tmp_path_factory.mktemp("desk"))


@pytest.fixture
def env(desk, monkeypatch):
    use(monkeypatch, desk)
    return desk


@pytest.fixture(scope="module")
def P(desk):
    return panel.load_panel(desk["tw"])


def canon(x):
    return json.dumps(x, ensure_ascii=False, sort_keys=True, allow_nan=False)


def test_entry_matches_the_backtest_candidate_array(desk, P):
    m = market.build(P, panel.load_index(desk["tw"]))
    for d in desk["check_days"] + sorted(desk["entry_days"]):
        t = m.dates.index(d)
        got = candidates.build(P, d, desk["names"])["entry"]
        assert [c["code"] for c in got] == sorted(np.array(m.codes)[m.cand[t]]), d
    # the world shows what it promises: two at once, one, none
    assert [c["code"] for c in candidates.build(P, desk["two_day"], desk["names"])["entry"]] == desk["two_codes"]
    assert [c["code"] for c in candidates.build(P, desk["one_day"], desk["names"])["entry"]] == [desk["one_code"]]
    assert candidates.build(P, desk["none_day"], desk["names"])["entry"] == []
    e = candidates.build(P, desk["one_day"], desk["names"])["entry"][0]
    assert e["name"] == "聯電" and e["close"] == P.close.at[desk["one_day"], "2303"]
    assert e["ratio"] == pytest.approx(1.03) and 0 < e["rank_pct"] <= 100


def test_ranking_is_universe_only_sorted_and_matches_the_state_rank(env, P):
    d = env["one_day"]
    c = candidates.build(P, d, env["names"])
    r = c["ranking"]
    codes = [x["code"] for x in r]
    assert set(codes) == {"1101", "2301", "2302", "2303", "2304", "2305", "2401", "2402"}   # no 0050, no 1102
    keys = [(-x["ratio"], x["code"]) for x in r]
    assert keys == sorted(keys)
    assert all(set(x) == {"code", "name", "ratio", "rank_pct", "close", "line_distance"} for x in r)
    assert r[0]["rank_pct"] == 100.0
    x = next(x for x in r if x["code"] == "1101")
    ma = exitline.ma60(P.adj["1101"]).loc[d]
    assert x["line_distance"] == pytest.approx(P.adj.at[d, "1101"] / ma - 1) and x["name"] == "台泥"
    bk = ledger.book(events_for(buy("L1", "1101", env["D"][40], 100, 112.0)))
    s = state.build(d, ledger.inputs(bk), env["rules"])
    assert s["stocks"][0]["revenue"]["rank_pct"] == x["rank_pct"]
    assert s["stocks"][0]["revenue"]["ratio"] == x["ratio"]
    early = candidates.build(P, env["D"][61], env["names"])["ranking"]
    assert next(y for y in early if y["code"] == "1101")["line_distance"] is not None
    first = candidates.build(P, env["D"][20], env["names"])["ranking"]
    assert first and all(y["line_distance"] is None for y in first)          # fewer than 60 sessions


def test_sessions_are_the_last_six_listed_sessions(desk, P):
    D = desk["D"]
    assert candidates.build(P, D[100], desk["names"])["sessions"] == D[95:101]
    assert candidates.build(P, D[2], desk["names"])["sessions"] == D[:3]
    assert candidates.build(P, D[100], desk["names"])["date"] == D[100]
    with pytest.raises(ValueError, match="session"):
        candidates.build(P, "2007-01-06", desk["names"])


def test_watch_closes_and_core_close(desk, P):
    d = desk["D"][250]
    c = candidates.build(P, d, desk["names"], watch=("1102", "9999", "6488", "2303"))
    assert c["closes"] == {"1102": P.close.at[d, "1102"], "2303": P.close.at[d, "2303"]}
    assert c["core_close"] == 50.0 + 0.05 * 250
    assert candidates.build(P, d, desk["names"])["closes"] == {}
    assert c["names"] == {"1102": "亞泥", "2303": "聯電", "6488": "", "9999": ""}
    assert candidates.build(P, d, desk["names"])["names"] == {}
    json.dumps(c, allow_nan=False)


def test_refuses_an_otc_panel(env):
    P_otc = panel.load_panel(env["tp"])
    with pytest.raises(ValueError, match="listed market only"):
        candidates.build(P_otc, env["D"][250], env["otc_names"])


def test_no_lookahead(env, P, tmp_path):
    for d in env["check_days"]:
        full = candidates.build(P, d, env["names"], watch=("1102", "2303"))
        cut = tmp_path / f"tw-{d}.db"
        cut_db(env["tw"], cut, d)
        got = candidates.build(panel.load_panel(cut), d, env["names"], watch=("1102", "2303"))
        assert canon(got) == canon(full), d


def test_names_reads_the_info_table(desk, tmp_path):
    assert candidates.names(desk["tw"])["1101"] == "台泥"
    assert candidates.names(desk["tp"]) == desk["otc_names"]
    assert candidates.names(tmp_path / "missing.db") == {}
    bare = tmp_path / "bare.db"
    sqlite3.connect(bare).close()
    assert candidates.names(bare) == {}
    assert not (tmp_path / "missing.db").exists()


def test_actions_on_reads_both_markets(tmp_path):
    d = "2020-03-02"
    tw = make_db(tmp_path, "twse", actions=[(d, "1101", "div", 10.0, 9.5), (d, "1102", "split", 10.0, 5.0),
                                            ("2020-03-03", "1101", "div", 10.0, 9.5)], name="a.db")
    tp = make_db(tmp_path, "tpex", actions=[(d, "6488", "cap", 10.0, 12.0)], name="b.db")
    got = candidates.actions_on({"twse": tw, "tpex": tp}, {"twse": ["1101", "2303"], "tpex": ["6488"]}, d)
    assert got == [{"code": "1101", "market": "twse", "kind": "div", "date": d},
                   {"code": "6488", "market": "tpex", "kind": "cap", "date": d}]
    assert candidates.actions_on({"twse": tw, "tpex": tmp_path / "none.db"}, {"twse": ["1102"], "tpex": ["6488"]},
                                 d) == [{"code": "1102", "market": "twse", "kind": "split", "date": d}]
    assert candidates.actions_on({"twse": tw}, {"twse": []}, d) == []
