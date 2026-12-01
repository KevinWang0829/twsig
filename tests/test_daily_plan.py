import json
import subprocess
import sys

import numpy as np
import pytest
from desk_helpers import PYTHONPATH_SRC, buy, ev, events_for, make_desk_world, pick, sell, use
from test_daily_state import cut_db

from twsig import config, extra, ledger, panel
from twsig import rules as rules_mod
from twsig.backtest import market
from twsig.daily import candidates, plan, state


@pytest.fixture(scope="module")
def desk(tmp_path_factory):
    return make_desk_world(tmp_path_factory.mktemp("desk"))


@pytest.fixture
def env(desk, monkeypatch):
    use(monkeypatch, desk)
    return desk


@pytest.fixture(scope="module")
def M(desk):
    return market.build(panel.load_panel(desk["tw"]), panel.load_index(desk["tw"]))


def base(desk, trend_rule=True):
    D = desk["D"]
    return [ev("cash", D[0], amount=1_000_000.0, note="start"),
            ev("settings", D[0], trend_rule=trend_rule),
            buy("C1", "0050", D[5], 200, 50.25),
            buy("B1", "1102", D[30], 100, 80.0),
            buy("L1", "1101", D[40], 100, 112.0),
            buy("S1", "1103", D[50], 100, 65.0),
            sell("1102", D[150], 100, 80.0, tax=24)]


def parts(desk, events, d, extra_closes=None, actions=None):
    bk = ledger.book(events_for(*events), asof=d)
    s = state.build(d, ledger.inputs(bk), desk["rules"])
    P = panel.load_panel(config.TWSE_DB, asof=d)
    cands = candidates.build(P, d, candidates.names(config.TWSE_DB), watch=sorted({p["code"] for p in bk["picks"]}))
    if actions is not None:
        cands["actions"] = actions
    return s, bk, cands, extra_closes or {}


def build_for(desk, events, d, extra_closes=None, actions=None):
    return plan.build(*parts(desk, events, d, extra_closes, actions), rules_mod.load(desk["rules"]))


def close(desk, code, i):
    return panel.load_panel(desk["tw"]).close[code].iloc[i]


def test_plan_lists_a_breached_holding_once_per_code(env):
    D, b = env["D"], env["breach_at"]
    after = env["recover_at"] + 3
    events = base(env) + [buy("L2", "1101", D[after], 50, 150.0)]
    p = build_for(env, events, env["breach_day"])
    assert [(s["code"], s["shares"], s["lots"]) for s in p["sells"]] == [("1101", 100, ["L1"])]
    s = p["sells"][0]
    assert s["basis"] == "rules.exit" and s["signal_date"] == env["breach_day"]
    rules = rules_mod.load(env["rules"])
    assert s["level"] == rules["exit"]["level"] and s["name"] == "台泥" and s["market"] == "twse"
    assert s["close"] == close(env, "1101", b) and s["amount"] == pytest.approx(100 * s["close"])
    assert s["breached_at_entry"] is False and s["tested"] is True
    # later: the stock is back above its mean; the lot bought after the breach is not breached, the first still is
    p = build_for(env, events, D[after + 7])
    assert [(s["code"], s["shares"], s["lots"], s["signal_date"]) for s in p["sells"]] == \
        [("1101", 100, ["L1"], env["breach_day"])]
    # two lots both bought before the breach: one line with both
    p = build_for(env, base(env) + [buy("L0", "1101", D[45], 30, 113.0)], env["breach_day"])
    assert [(s["code"], s["shares"], s["lots"]) for s in p["sells"]] == [("1101", 130, ["L1", "L0"])]
    assert p["held"] == ["1101", "1103"] and p["issues"] == []


def test_sell_rows_carry_the_shares_of_each_lot(env):
    p = build_for(env, base(env) + [buy("L0", "1101", env["D"][45], 30, 113.0)], env["breach_day"])
    row = [s for s in p["sells"] if s["code"] == "1101"][0]
    assert row["lot_shares"] == {"L1": 100, "L0": 30} and sum(row["lot_shares"].values()) == row["shares"]


def test_a_lot_bought_on_a_day_below_the_line_is_breached_at_entry(env):
    D = env["D"]
    events = base(env) + [buy("L9", "1101", D[env["breach_at"] + 2], 10, 150.0)]
    events = [e for e in events if e.get("lot") != "L1"]
    p = build_for(env, events, D[env["breach_at"] + 3])
    assert [(s["lots"], s["breached_at_entry"], s["signal_date"]) for s in p["sells"]] == \
        [(["L9"], True, D[env["breach_at"] + 2])]


def test_self_managed_holding_is_not_listed_but_still_counts(env):
    d = env["breach_day"]
    plain = build_for(env, base(env), d)
    p = build_for(env, base(env) + [ev("manage", d, code="1101", mode="self")], d)
    assert plain["sells"] and p["sells"] == []
    assert "1101" in p["held"] and p["slots"]["held"] == plain["slots"]["held"] == 2
    assert p["totals"] == plain["totals"]


def test_a_self_managed_mark_ends_when_the_holding_is_sold_out(env):
    D = env["D"]
    events = base(env) + [ev("manage", D[100], code="1101", mode="self"), sell("1101", D[110], 100, 130.0, tax=39),
                          buy("L3", "1101", D[120], 50, 133.0, kind="rebuy", plan_date=D[119])]
    p = build_for(env, events, env["breach_day"])
    assert [(s["code"], s["lots"], s["shares"]) for s in p["sells"]] == [("1101", ["L3"], 50)]


def test_totals_and_slots(env):
    i = 250
    d = env["D"][i]
    p = build_for(env, base(env), d)
    t = p["totals"]
    bk = ledger.book(events_for(*base(env)), asof=d)
    assert t["cash"] == bk["cash"]
    assert t["core"] == pytest.approx(200 * (50.0 + 0.05 * i))
    assert t["stocks"] == pytest.approx(100 * close(env, "1101", i) + 100 * close(env, "1103", i))
    assert t["other"] == 0
    assert t["total"] == pytest.approx(t["cash"] + t["core"] + t["stocks"] + t["other"])
    sl = p["slots"]
    assert sl["amount"] == pytest.approx(t["total"] * 0.2 / 5)
    assert sl["max"] == 5 and sl["held"] == 2 and sl["pending"] == 0 and sl["free"] == 3
    assert sl["cap_reached"] is False
    assert p["settings"] == bk["settings"] and p["date"] == d and p["format"] == 1
    assert p["final"] is True and p["provisional"] is False
    assert p["rules_version"] == rules_mod.load(env["rules"])["version"]
    assert p["shaken_out_share"] == rules_mod.load(env["rules"])["exit"]["shaken_out_share"]
    assert p["data_through"] == {"twse": env["D"][-1], "tpex": env["D"][-1]}
    # a stock share below what the stocks are worth: the cap is reached, no slot
    p = build_for(env, base(env) + [ev("settings", d, stock_share=0.01)], d)
    assert p["slots"]["cap_reached"] is True and p["slots"]["free"] == 0 and p["candidates"] == []


def test_closes_and_others_value_every_holding(env):
    i = 250
    d = env["D"][i]
    events = base(env) + [ev("open", env["D"][10], lot="X1", code="00646", shares=200, cost=75.9, buy_date=None),
                          ev("other", d, key="house", name="房子", shares=None, value=5e6)]
    p = build_for(env, events, d)
    bk = ledger.book(events_for(*events), asof=d)
    assert set(p["closes"]) == {"0050", "1101", "1103", "00646"}
    assert p["closes"]["00646"] == 75.9 and p["closes"]["1101"] == close(env, "1101", i)
    held = sum(l["shares"] * p["closes"][l["code"]] for l in bk["lots"])
    assert held == pytest.approx(p["totals"]["core"] + p["totals"]["stocks"])
    assert p["others"] == [{"key": "house", "name": "房子", "value": 5e6}]
    assert sum(o["value"] for o in p["others"]) == p["totals"]["other"]


def test_other_asset_priced_from_extra_or_manual_value(env):
    i = 250
    D, d = env["D"], env["D"][i]
    events = base(env) + [ev("other", D[100], key=env["extra_key"], name="美債", shares=100, value=None),
                          ev("other", D[100], key="house", name="房子", shares=None, value=5e6),
                          ev("other", D[100], key="fund", name="基金", shares=10, value=1000.0),
                          ev("other", D[100], key="gold", name="金", shares=3, value=None)]
    ex = extra.closes([env["extra_key"], "fund", "gold", "house"], d, [env["tw"], env["tp"]])
    assert set(ex) == {env["extra_key"]}
    p = build_for(env, events, d, extra_closes=ex)
    v = {o["key"]: o["value"] for o in p["others"]}
    assert v == {env["extra_key"]: pytest.approx(100 * (30.0 + 0.01 * i)), "house": 5e6, "fund": 1000.0, "gold": 0}
    assert p["totals"]["other"] == pytest.approx(100 * (30.0 + 0.01 * i) + 5e6 + 1000.0)
    assert [o["key"] for o in p["others"]] == ["00679B", "fund", "gold", "house"]
    assert p["others"][0]["name"] == "美債"


def test_candidates_levels_and_auto(env):
    D, d = env["D"], env["two_day"]
    i = D.index(d)
    rules = rules_mod.load(env["rules"])
    p = build_for(env, base(env), d)
    c = {x["code"]: x for x in p["candidates"]}
    assert [x["code"] for x in p["candidates"]] == ["1102", "2301", "2302"]
    assert c["1102"]["level"] == rules["exit"]["rebuy_level"] and c["1102"]["basis"] == "rules.exit.rebuy"
    assert c["1102"]["kind"] == "rebuy" and c["1102"]["market"] == "twse" and c["1102"]["name"] == "亞泥"
    assert c["1102"]["close"] == close(env, "1102", i) and c["1102"]["rank_pct"] is None
    assert c["2301"]["level"] == "回測替代品" and c["2301"]["basis"].startswith("registrations/")
    assert c["2301"]["basis"] == "registrations/完整回測登記.md#候選股票" and c["2301"]["kind"] == "entry"
    assert c["2301"]["close"] == close(env, "2301", i) and c["2301"]["tested"] is True
    assert c["2301"]["rank_pct"] == next(x["rank_pct"] for x in
                                         candidates.build(panel.load_panel(env["tw"]), d, env["names"])["ranking"]
                                         if x["code"] == "2301")
    assert all(x["auto"] for x in p["candidates"])
    assert (p["slots"]["free"], p["slots"]["rebuy_slots"], p["slots"]["entry_slots"]) == (3, 1, 2)
    # one waiting purchase takes a slot: two new candidates for one slot are not picked automatically
    p = build_for(env, base(env) + [pick("2305", D[i - 1])], d)
    c = {x["code"]: x for x in p["candidates"]}
    assert c["1102"]["auto"] is True and c["2301"]["auto"] is False and c["2302"]["auto"] is False
    assert (p["slots"]["free"], p["slots"]["pending"], p["slots"]["rebuy_slots"], p["slots"]["entry_slots"]) == \
        (2, 1, 1, 1)


def test_pending_picks_alive_for_four_plans_then_gone(env):
    D, i = env["D"], 300
    d = D[i]
    events = base(env) + [pick("2401", D[i - 1], idea="x1"), pick("2402", D[i - 4], kind="idea", amount=30000.0),
                          pick("2305", D[i - 5])]
    p = build_for(env, events, d)
    assert [(x["code"], x["sessions_left"], x["signal_date"]) for x in p["pending"]] == \
        [("2402", 1, D[i - 4]), ("2401", 4, D[i - 1])]
    a = p["pending"][1]
    assert a == {"code": "2401", "name": "凌陽", "kind": "entry", "amount": 40000.0, "signal_date": D[i - 1],
                 "close": close(env, "2401", i), "sessions_left": 4, "idea": "x1",
                 "basis": plan.ENTRY_BASIS, "level": plan.SUBSTITUTE}
    assert p["pending"][0]["kind"] == "idea" and p["pending"][0]["amount"] == 30000.0
    assert (p["pending"][0]["basis"], p["pending"][0]["level"]) == ("idea", "點子")
    assert p["slots"]["pending"] == 2
    # a pick of a code held on the plan date is not waiting any more (bought, whatever the buy's source)
    p = build_for(env, base(env) + [pick("1103", D[i - 2])], d)
    assert p["pending"] == [] and p["slots"]["pending"] == 0
    # a waiting buy-back takes its close and name from the state's sold entry, and carries the buy-back's
    # basis and level, as its candidate did
    p = build_for(env, base(env) + [pick("1102", D[i - 2], kind="rebuy")], d)
    r = rules_mod.load(env["rules"])
    assert p["pending"][0]["close"] == close(env, "1102", i) and p["pending"][0]["name"] == "亞泥"
    assert (p["pending"][0]["basis"], p["pending"][0]["level"]) == ("rules.exit.rebuy", r["exit"]["rebuy_level"])


def test_a_pending_purchase_takes_its_name_from_the_listed_names_last(env):
    D, i = env["D"], 300
    events = [e for e in base(env) if e.get("lot") != "S1"] + [pick("1103", D[i - 2])]   # 1103: no revenue, no entry
    p = build_for(env, events, D[i])
    assert [(x["code"], x["name"]) for x in p["pending"]] == [("1103", "嘉泥")]


def test_a_pick_for_todays_plan_is_ignored(env):
    d = env["two_day"]
    a = plan.dumps(build_for(env, base(env), d))
    b = plan.dumps(build_for(env, base(env) + [pick("2301", d)], d))
    assert a == b


def test_core_block_carries_both_month_cases(env):
    rules = rules_mod.load(env["rules"])
    for d in (env["trend_out_day"], env["trend_in_day"], env["D"][-1]):
        s, bk, cands, ex = parts(env, base(env), d)
        p = plan.build(s, bk, cands, ex, rules)
        tr = s["market"]["trend"]
        assert p["core"]["out_same_month"] is tr["out"] and p["core"]["out_next_month"] is tr["out_if_month_ends_today"]
        assert p["core"]["level"] == rules["trend"]["level"] and p["core"]["name"] == "元大台灣50"
        assert p["core"]["code"] == "0050" and p["core"]["shares"] == 200
        off = build_for(env, base(env, trend_rule=False), d)["core"]
        assert off["out_same_month"] is False and off["out_next_month"] is False
    assert build_for(env, base(env), env["trend_out_day"])["core"]["out_same_month"] is True
    assert build_for(env, base(env), env["trend_in_day"])["core"]["out_same_month"] is False
    i = 260
    p = build_for(env, [e for e in base(env) if e.get("lot") != "C1"], env["D"][i])
    assert p["core"]["shares"] == 0 and p["core"]["close"] == 50.0 + 0.05 * i and p["totals"]["core"] == 0


def test_actions_are_carried_from_the_candidates(env):
    d = env["D"][250]
    acts = [{"code": "1101", "market": "twse", "kind": "div", "date": d}]
    assert build_for(env, base(env), d, actions=acts)["actions"] == acts
    assert build_for(env, base(env), d)["actions"] == []


def test_same_inputs_same_bytes(env):
    d = env["two_day"]
    a = plan.dumps(build_for(env, base(env), d))
    b = plan.dumps(build_for(env, base(env), d))
    assert a == b and a.endswith("}\n") and "元大台灣50" in a
    p = json.loads(a)
    assert a == json.dumps(p, ensure_ascii=False, sort_keys=True, allow_nan=False) + "\n"


def test_refuses_parts_of_different_days(env):
    s, bk, cands, ex = parts(env, base(env), env["D"][250])
    _, _, other, _ = parts(env, base(env), env["D"][251])
    with pytest.raises(ValueError, match="date"):
        plan.build(s, bk, other, ex, rules_mod.load(env["rules"]))


def test_no_lookahead(env, tmp_path, monkeypatch):
    events = base(env) + [pick("2305", env["D"][299])]
    for d in (env["breach_day"], env["two_day"], env["D"][300], env["trend_out_day"]):
        use(monkeypatch, env)
        full = build_for(env, events, d)
        tw, tp = tmp_path / f"tw-{d}.db", tmp_path / f"tp-{d}.db"
        cut_db(env["tw"], tw, d)
        cut_db(env["tp"], tp, d)
        monkeypatch.setattr(config, "TWSE_DB", tw)
        monkeypatch.setattr(config, "TPEX_DB", tp)
        cut = build_for(env, events, d)
        assert cut["data_through"] == {"twse": d, "tpex": d}
        full.pop("data_through"), cut.pop("data_through")
        assert plan.dumps(cut) == plan.dumps(full), d


# the facts agree with the backtest's Market arrays (design section 15, point 1, the other half)
def test_facts_agree_with_the_backtest_market(env, M):
    rules = rules_mod.load(env["rules"])
    D = env["D"]
    codes = np.array(M.codes)
    events = base(env) + [buy("L2", "1101", D[env["recover_at"] + 3], 50, 150.0), sell("1103", D[290], 100, 70.0)]
    seen_breach = seen_rebuy = seen_out = False
    for d in env["check_days"]:
        t = M.dates.index(d)
        s, bk, cands, ex = parts(env, events, d)
        f = plan.facts(s, bk, cands, ex)
        by_id = {e["input"].get("id"): e for e in s["stocks"]}
        for lot in bk["lots"]:
            if lot["code"] == "0050":
                continue
            j = M.codes.index(lot["code"])
            e = by_id[lot["lot"]]
            assert e["exit"]["breached"] == bool(M.adj[t, j] < M.ma60[t, j]), (d, lot["lot"])
            seen_breach |= e["exit"]["breached"]
        assert f["entry"] == sorted(codes[M.cand[t]]), d
        want = set()
        for x in bk["sold"]:
            j = M.codes.index(x["code"])
            age = t - M.dates.index(x["sell_date"])
            if M.rebuy_ok[t, j] and 1 <= age <= 120:
                want.add(x["code"])
        assert set(f["rebuy"]) == want, d
        seen_rebuy |= bool(want)
        assert f["core_out_same"] == bool(M.trend_out[t]), d
        seen_out |= f["core_out_same"]
        assert f["held"] == sorted({l["code"] for l in bk["lots"] if l["code"] != "0050"})
        assert f["total"] == pytest.approx(plan.build(s, bk, cands, ex, rules)["totals"]["total"])
        assert f["stock_val"] == pytest.approx(plan.build(s, bk, cands, ex, rules)["totals"]["stocks"])
        assert isinstance(f["pending"], list) and isinstance(f["core_out_next"], bool)
    assert seen_breach and seen_rebuy and seen_out


# Review Focus 3
def test_unknown_code_is_valued_at_cost_and_listed_as_an_issue(env):
    i = 250
    d = env["D"][i]
    events = base(env) + [ev("open", env["D"][10], lot="X1", code="00646", shares=200, cost=75.9, buy_date=None)]
    p = build_for(env, events, d)
    assert {"code": "00646", "status": "no_data"} in p["issues"] and len(p["issues"]) == 1
    others = 100 * close(env, "1101", i) + 100 * close(env, "1103", i)
    assert p["totals"]["stocks"] == pytest.approx(others + 200 * 75.9)
    assert all(s["code"] != "00646" for s in p["sells"]) and "00646" in p["held"]
    # two lots of one code in the same state are listed once
    events += [ev("open", env["D"][11], lot="X2", code="00646", shares=100, cost=80.0, buy_date=None)]
    p = build_for(env, events, d)
    assert p["issues"] == [{"code": "00646", "status": "no_data"}]
    assert p["closes"]["00646"] == pytest.approx((200 * 75.9 + 100 * 80.0) / 300)


def test_plan_module_imports_neither_pandas_nor_numpy():
    out = subprocess.run([sys.executable, "-c", "import sys; import twsig.daily.plan; "
                          "print('pandas' in sys.modules, 'numpy' in sys.modules)"],
                         capture_output=True, text=True, env=PYTHONPATH_SRC)
    assert out.stdout.split() == ["False", "False"], out.stderr


def test_closes_carry_the_close_of_every_active_idea(env):
    D, i = env["D"], 300
    d = D[i]
    without = build_for(env, base(env), d)
    idea = ev("idea", D[i - 3], id="I1", code="2401", source="s", reason="r", wrong_if="w")
    held_idea = ev("idea", D[i - 3], id="I2", code="1103", source="s", reason="r", wrong_if="w")
    p = build_for(env, base(env) + [idea, held_idea], d)
    assert p["closes"]["2401"] == close(env, "2401", i)
    assert p["closes"]["1103"] == without["closes"]["1103"]              # a held code keeps its own entry
    assert {k: v for k, v in p["closes"].items() if k != "2401"} == without["closes"]
    assert "2401" not in without["closes"]
    ended = build_for(env, base(env) + [idea, ev("idea_end", D[i - 2], id="I1")], d)
    assert plan.dumps(ended) == plan.dumps(without)


# --- a known breach is listed while its market lags ------------------------------------------------

@pytest.fixture(scope="module")
def lag_desk(tmp_path_factory, desk):
    """The desk world with an OTC code 6490 on the path of 1101 (it breaks its line on `breach_day`) and the OTC
    data complete through a few sessions after that breach, before the last listed session."""
    from desk_helpers import closes_1101
    from helpers import bars
    from test_daily_state import add_px
    D = desk["D"]
    otc_through = D[desk["breach_at"] + 5]
    w = make_desk_world(tmp_path_factory.mktemp("lag"), tp_complete=otc_through)
    add_px(w["tp"], bars("6490", D, closes_1101()), info=[("6490", "櫃落", "tpex", "", None)])
    return {**w, "otc_through": otc_through}


def test_a_known_breach_is_listed_while_its_market_lags(lag_desk, monkeypatch):
    use(monkeypatch, lag_desk)
    D, otc_code, otc_through = lag_desk["D"], "6490", lag_desk["otc_through"]
    events = base(lag_desk) + [buy("O1", otc_code, D[40], 100, 112.0), buy("O2", otc_code, D[45], 30, 113.0)]
    s, bk, cands, extra_closes = parts(lag_desk, events, D[-1])
    p = plan.build(s, bk, cands, extra_closes, rules_mod.load(lag_desk["rules"]))
    lagged = [e for e in s["stocks"] if e["code"] == otc_code]
    row = [x for x in p["sells"] if x["code"] == otc_code][0]
    assert row["as_of"] == otc_through and {"code": otc_code, "status": "data_behind"} in p["issues"]
    assert row["lots"] == ["O1", "O2"] and row["shares"] == 130 and row["lot_shares"] == {"O1": 100, "O2": 30}
    assert row["signal_date"] == lag_desk["breach_day"] and row["market"] == "tpex" and row["name"] == "櫃落"
    assert row["close"] == lagged[0]["close"] and row["amount"] == pytest.approx(130 * row["close"])
    assert row["basis"] == "rules.exit" and s["final"] is False
    # the held lagging lots are valued at the close of the as_of day
    assert p["closes"][otc_code] == row["close"]
    listed = sum(lot["shares"] * [e for e in s["stocks"] if e["input"].get("id") == lot["lot"]][0]["close"]
                 for lot in bk["lots"] if lot["code"] not in ("0050", otc_code))
    assert p["totals"]["stocks"] == pytest.approx(listed + 130 * row["close"])
    # the listed breach of the same day is an ordinary row
    assert [x["as_of"] for x in p["sells"] if x["code"] != otc_code] == [None]


def test_a_lot_bought_during_the_lag_is_only_an_issue(lag_desk, monkeypatch):
    use(monkeypatch, lag_desk)
    D, otc_through = lag_desk["D"], lag_desk["otc_through"]
    late = D[D.index(otc_through) + 3]
    p = build_for(lag_desk, base(lag_desk) + [buy("O9", "6490", late, 100, 150.0)], D[-1])
    assert all(x["code"] != "6490" for x in p["sells"])
    assert {"code": "6490", "status": "data_behind"} in p["issues"]


def test_ordinary_sell_rows_have_as_of_null(env):
    p = build_for(env, base(env), env["breach_day"])
    assert [(x["code"], x["as_of"]) for x in p["sells"]] == [("1101", None)]


def test_a_stale_close_never_prices_a_purchase(lag_desk, monkeypatch):
    from twsig.daily import view
    use(monkeypatch, lag_desk)
    D, otc_code = lag_desk["D"], "6490"
    idea = ev("idea", D[-6], id="I1", code=otc_code, source="s", reason="r", wrong_if="w")
    # an idea whose market lags has no close in the plan; the state entry keeps its close
    events = base(lag_desk) + [idea]
    s, bk, cands, extra_closes = parts(lag_desk, events, D[-1])
    p = plan.build(s, bk, cands, extra_closes, rules_mod.load(lag_desk["rules"]))
    entry = [e for e in s["stocks"] if e["code"] == otc_code][0]
    assert entry["role"] == "idea" and entry["as_of"] == lag_desk["otc_through"] and entry["close"] is not None
    assert otc_code not in p["closes"]
    # today's pick of it is no purchase: the view reports no_price
    now = events + [pick(otc_code, D[-1], kind="idea", amount=30000.0, idea="I1")]
    v = view.build(p, ledger.book(events_for(*now)), "2099-01-05")
    assert all(i["code"] != otc_code for i in v["items"])
    assert {"code": otc_code, "status": "no_price"} in v["issues"]
    # an earlier pick waiting to be bought has no close either, and is no purchase
    waiting = events + [pick(otc_code, D[-3], kind="idea", amount=30000.0, idea="I1")]
    p = build_for(lag_desk, waiting, D[-1])
    assert [(x["code"], x["close"]) for x in p["pending"]] == [(otc_code, None)]
    v = view.build(p, ledger.book(events_for(*waiting)), "2099-01-05")
    assert all(i["code"] != otc_code for i in v["items"])
    assert {"code": otc_code, "status": "no_price"} in v["issues"]
