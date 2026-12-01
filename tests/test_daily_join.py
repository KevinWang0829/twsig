import sqlite3

import pytest
from helpers import bars, bdays, make_db
from test_daily_state import add_tables, use, write_rules

from twsig import config, panel
from twsig.daily import join, state

NO, NT, SPLIT, BREACH = 150, 100, 60, 20     # OTC sessions, twse sessions, OTC split day, twse breach day


def world(tmp_path, gap=0, seam_action=False, tp_complete=None, twse_skips_last_otc=False):
    """A stock 6001 traded on tpex for 150 sessions (closes 50 -> 80, with one 1:2 split on day 60
    recorded in tpex actions), then on twse from the next session (plus `gap` empty sessions) for 100
    sessions starting at the last OTC close and falling below its 60-day mean on twse day 20.
    Other twse stocks give the panel its full calendar (without the last OTC session if
    `twse_skips_last_otc`). The tpex data are complete through `tp_complete` (an index into D; default:
    the twse session before the first twse trade of 6001)."""
    tmp_path.mkdir(parents=True, exist_ok=True)
    D = bdays("2020-01-01", NO + gap + NT)
    T0 = NO + gap
    DT = [d for d in D if not (twse_skips_last_otc and d == D[NO - 1])]
    econ = [50.0 + 30.0 * i / (NO - 1) for i in range(NO)]
    raw = [c if i < SPLIT else c / 2 for i, c in enumerate(econ)]
    otc = bars("6001", D[:NO], raw)
    r = otc[SPLIT]
    otc[SPLIT] = (r[0], "6001", r[2], r[3], r[4], r[5], r[6], r[7], "X", None)
    acts = [(D[SPLIT], "6001", "split", raw[SPLIT - 1], raw[SPLIT - 1] / 2)]
    tp = make_db(tmp_path, "tpex", px=otc, actions=acts, name="tpex.db")
    add_tables(tp, D[T0 - 1 if tp_complete is None else tp_complete],
               info=[("6001", "轉上市", "delisted", "", D[NO])])

    last = raw[-1]
    tw_closes = [last * (1 + 0.002 * j) if j < BREACH else last * 0.75 for j in range(NT)]
    rows = bars("6001", D[T0:], tw_closes)
    rows += bars("0050", DT, [50.0 + 0.05 * i for i in range(len(DT))])
    rows += bars("1101", DT, [100.0 + 0.1 * i for i in range(len(DT))])
    tw_acts = [(D[T0], "6001", "div", last, last * 0.99)] if seam_action else []
    tw = make_db(tmp_path, "twse", px=rows, actions=tw_acts, idx=[(d, config.TR_INDEX, 100.0) for d in DT],
                 name="tw.db")
    add_tables(tw, D[-1], info=[("6001", "轉上市", "twse", "", None), ("0050", "元大台灣50", "twse", "", None),
                                ("1101", "台泥", "twse", "", None)])
    reg = tmp_path / "上櫃檢驗登記.md"
    reg.write_text("x", encoding="utf-8")
    return {"D": D, "tw": tw, "tp": tp, "reg": reg, "T0": T0, "date": D[T0 + 30], "raw": raw,
            "tw_closes": tw_closes, "rules": write_rules(tmp_path / "rules")}


def panels(w, monkeypatch):
    use(monkeypatch, w["tw"], w["tp"], w["reg"])
    return panel.load_panel(w["tw"], asof=w["date"]), panel.load_panel(w["tp"], asof=w["date"])


def holding(code, day, price=60.0):
    return {"code": code, "buy_date": day, "shares": 10, "price": price}


def inputs_of(*holdings):
    return {"settings": {}, "holdings": list(holdings), "sold": [], "ideas": []}


def test_seam_scales_the_old_history_to_the_raw_close_ratio(tmp_path, monkeypatch):
    w = world(tmp_path)
    D = w["D"]
    P_tw, P_otc = panels(w, monkeypatch)
    s = join.seam(P_tw, P_otc, "6001", w["date"], set(), {D[SPLIT]})
    assert s["first"] == D[w["T0"]] and s["last_old"] == D[NO - 1]
    j = join.patched(P_tw, P_otc, "6001", s)
    close_first, close_last_old = w["tw_closes"][0], w["raw"][-1]
    assert j.adj.at[s["first"], "6001"] / j.adj.at[s["last_old"], "6001"] == pytest.approx(close_first / close_last_old)
    assert P_tw.adj["6001"].loc[:s["last_old"]].isna().all()            # the original panel is untouched
    assert not P_tw.traded["6001"].loc[:s["last_old"]].any()
    assert j.traded["6001"].loc[:s["last_old"]].all() and j.close.at[D[0], "6001"] == w["raw"][0]
    assert j.univ["6001"].loc[:s["last_old"]].tolist() == P_otc.univ["6001"].tolist() and j.univ["6001"].dtype == bool
    # returns inside the old segment (across the split) are unchanged by the scaling
    a, b = D[SPLIT - 10], D[SPLIT + 10]
    assert (j.adj["6001"].loc[a:b].pct_change().dropna().values ==
            pytest.approx(P_otc.adj["6001"].loc[a:b].pct_change().dropna().values))
    assert (j.adj_open["6001"].loc[:s["last_old"]] / j.adj["6001"].loc[:s["last_old"]]).values == \
        pytest.approx((P_otc.adj_open["6001"] / P_otc.adj["6001"]).values)
    # rows from the first new-market session on are the current market's own
    assert j.adj["6001"].loc[s["first"]:].equals(P_tw.adj["6001"].loc[s["first"]:])
    assert j.adj["1101"].equals(P_tw.adj["1101"]) and j.dates is P_tw.dates


def test_seam_refuses_a_long_gap(tmp_path, monkeypatch):
    w = world(tmp_path, gap=11)
    P_tw, P_otc = panels(w, monkeypatch)
    assert join.seam(P_tw, P_otc, "6001", w["date"], set(), set()) == "gap"
    w = world(tmp_path / "ten", gap=10)
    P_tw, P_otc = panels(w, monkeypatch)
    assert isinstance(join.seam(P_tw, P_otc, "6001", w["date"], set(), set()), dict)


def test_seam_refuses_an_action_at_the_seam(tmp_path, monkeypatch):
    w = world(tmp_path, seam_action=True)
    D = w["D"]
    P_tw, P_otc = panels(w, monkeypatch)
    con = sqlite3.connect(w["tw"])
    cur = {d for (d,) in con.execute("SELECT date FROM actions WHERE code='6001'")}
    con.close()
    assert join.seam(P_tw, P_otc, "6001", w["date"], cur, {D[SPLIT]}) == "action at the seam"
    assert join.seam(P_tw, P_otc, "6001", w["date"], set(), {D[NO]}) == "action at the seam"
    assert isinstance(join.seam(P_tw, P_otc, "6001", w["date"], set(), {D[NO - 1]}), dict)
    assert join.seam(P_tw, P_otc, "1101", w["date"], set(), set()) == "no earlier history"
    # through the state: the twse actions table holds the seam action
    use(monkeypatch, w["tw"], w["tp"], w["reg"])
    s = state.build(w["date"], inputs_of(holding("6001", D[100])), w["rules"])
    e = s["stocks"][0]
    assert e["status"] == "moved_market" and e["joined_from"] is None
    assert any("action at the seam" in x for x in s["warnings"])


def test_state_joins_a_holding_bought_before_the_move(tmp_path, monkeypatch):
    w = world(tmp_path)
    D = w["D"]
    use(monkeypatch, w["tw"], w["tp"], w["reg"])
    s = state.build(w["date"], inputs_of(holding("6001", D[100])), w["rules"])
    e = s["stocks"][0]
    assert e["status"] == "ok" and e["market"] == "twse"
    assert e["joined_from"] == {"market": "tpex", "first": D[w["T0"]], "last_old": D[NO - 1]}
    assert e["exit"]["breached_on"] == D[w["T0"] + BREACH] and e["effective_date"] == D[100]
    assert e["since"]["from"] == D[100]
    assert s["final"] is True                          # loading the old market does not make the state depend on it
    assert s["data_through"] == {"twse": D[-1], "tpex": D[NO - 1]}
    assert s["warnings"] == [f"6001: joined with its tpex history up to {D[NO - 1]}"]


def test_state_joins_a_holding_bought_just_after_the_move(tmp_path, monkeypatch):
    w = world(tmp_path)
    D = w["D"]
    use(monkeypatch, w["tw"], w["tp"], w["reg"])
    e = state.build(w["date"], inputs_of(holding("6001", D[w["T0"] + 5])), w["rules"])["stocks"][0]
    assert e["status"] == "ok" and e["effective_date"] == D[w["T0"] + 5]
    assert e["exit"]["line"] is not None and e["joined_from"] is not None


def test_state_keeps_moved_market_when_the_seam_cannot_be_joined(tmp_path, monkeypatch):
    w = world(tmp_path, gap=11)
    D = w["D"]
    use(monkeypatch, w["tw"], w["tp"], w["reg"])
    s = state.build(w["date"], inputs_of(holding("6001", D[100]), holding("6001", D[w["T0"] + 5])), w["rules"])
    e, after = s["stocks"]
    assert e["status"] == "moved_market" and e["joined_from"] is None and "gap" in " ".join(s["warnings"])
    # a reference date on or after the first new-market price is computed as before, without the old history
    assert after["status"] == "ok" and after["joined_from"] is None and after["exit"]["line"] is None
    assert len(s["warnings"]) == 2 and all("not joined" in x and "gap" in x for x in s["warnings"])
    assert s["final"] is True


def test_locked_otc_data_leave_the_seam_unjoined(tmp_path, monkeypatch):
    w = world(tmp_path)
    D = w["D"]
    use(monkeypatch, w["tw"], w["tp"], tmp_path / "no-registration.md")
    s = state.build(w["date"], inputs_of(holding("6001", D[100]), holding("6001", D[w["T0"] + 5])), w["rules"])
    assert [e["status"] for e in s["stocks"]] == ["moved_market", "ok"]
    assert all(e["joined_from"] is None for e in s["stocks"])
    assert len(s["warnings"]) == 2 and all("otc locked" in x for x in s["warnings"]) and s["final"] is True


def test_no_join_is_tried_without_the_other_database(tmp_path, monkeypatch):
    w = world(tmp_path)
    D = w["D"]
    use(monkeypatch, w["tw"], tmp_path / "no-tpex.db", w["reg"])
    calls = []

    def load(p, asof=None, provisional=False):
        calls.append(p)
        return panel.load_panel(p, asof, provisional)

    s = state.build(w["date"], inputs_of(holding("6001", D[w["T0"] + 5])), w["rules"], load=load)
    assert calls == [w["tw"]] and s["stocks"][0]["joined_from"] is None and s["warnings"] == []


def test_load_parameter_is_used_for_every_panel(tmp_path, monkeypatch):
    w = world(tmp_path)
    D = w["D"]
    use(monkeypatch, w["tw"], w["tp"], w["reg"])
    real = panel.load_panel
    calls = []

    def refuse(*a, **k):
        raise AssertionError("panel.load_panel called directly")

    monkeypatch.setattr(panel, "load_panel", refuse)
    s = state.build(w["date"], inputs_of(holding("6001", D[100])), w["rules"],
                    load=lambda p, asof=None, provisional=False: calls.append(p) or real(p, asof, provisional))
    assert config.TWSE_DB in calls and config.TPEX_DB in calls and len(calls) == 2
    assert s["stocks"][0]["joined_from"] is not None


def test_other_entries_are_unaffected_by_a_join_in_the_same_state(tmp_path, monkeypatch):
    w = world(tmp_path)
    D = w["D"]
    use(monkeypatch, w["tw"], w["tp"], w["reg"])
    plain = holding("1101", D[120], 110.0)
    alone = state.build(w["date"], inputs_of(plain), w["rules"])["stocks"][0]
    both = state.build(w["date"], inputs_of(holding("6001", D[100]), plain), w["rules"])["stocks"]
    assert both[0]["joined_from"] is not None
    assert set(both[1]) == set(alone) and all(both[1][k] == alone[k] for k in alone)
    assert alone["joined_from"] is None and alone["status"] == "ok"


def test_old_session_missing_from_the_current_calendar_is_carried_into_the_gap(tmp_path, monkeypatch):
    w = world(tmp_path, gap=2, twse_skips_last_otc=True)
    D = w["D"]
    P_tw, P_otc = panels(w, monkeypatch)
    assert D[NO - 1] not in P_tw.dates
    s = join.seam(P_tw, P_otc, "6001", w["date"], set(), set())
    assert s["last_old"] == D[NO - 1] and s["first"] == D[w["T0"]]
    j = join.patched(P_tw, P_otc, "6001", s)
    # the gap sessions carry the old market's last close, not the one of the session before it
    for d in (D[NO], D[NO + 1]):
        assert j.adj.at[s["first"], "6001"] / j.adj.at[d, "6001"] == pytest.approx(w["tw_closes"][0] / w["raw"][-1])
    assert j.adj.at[D[NO - 2], "6001"] / j.adj.at[D[NO], "6001"] == pytest.approx(w["raw"][-2] / w["raw"][-1])


def test_tpex_behind_the_seam_is_not_joined_and_the_state_is_not_final(tmp_path, monkeypatch):
    w = world(tmp_path, tp_complete=NO - 5)
    D = w["D"]
    use(monkeypatch, w["tw"], w["tp"], w["reg"])
    calls = []

    def load(p, asof=None, provisional=False):
        calls.append(p)
        return panel.load_panel(p, asof, provisional)

    s = state.build(w["date"], inputs_of(holding("6001", D[100]), holding("6001", D[w["T0"] + 5])), w["rules"],
                    load=load)
    assert [e["status"] for e in s["stocks"]] == ["moved_market", "ok"]
    assert all(e["joined_from"] is None for e in s["stocks"]) and s["final"] is False
    assert calls == [w["tw"]]                          # the old panel is not even loaded
    nf = [x for x in s["warnings"] if x.startswith("the state is not final")]
    assert len(nf) == 1 and "6001" in nf[0] and "tpex" in nf[0] and D[NO - 5] in nf[0] and D[NO - 1] in nf[0]
    assert sum("(tpex data behind)" in x for x in s["warnings"]) == 2
    # a provisional state joins on whatever rows exist
    p = state.build(w["date"], inputs_of(holding("6001", D[100])), w["rules"], provisional=True)
    assert p["stocks"][0]["joined_from"] is not None and p["final"] is False


def test_tpex_complete_through_the_session_before_the_seam_is_joined_and_final(tmp_path, monkeypatch):
    for gap, name in ((0, "g0"), (3, "g3")):
        w = world(tmp_path / name, gap=gap)
        D = w["D"]
        use(monkeypatch, w["tw"], w["tp"], w["reg"])
        s = state.build(w["date"], inputs_of(holding("6001", D[100])), w["rules"])
        assert s["data_through"]["tpex"] == D[w["T0"] - 1]
        assert s["stocks"][0]["joined_from"] is not None and s["final"] is True
    # one session short: not joined
    w = world(tmp_path / "short", gap=3, tp_complete=NO + 1)
    use(monkeypatch, w["tw"], w["tp"], w["reg"])
    s = state.build(w["date"], inputs_of(holding("6001", w["D"][100])), w["rules"])
    assert s["stocks"][0]["joined_from"] is None and s["final"] is False


def test_tpex_lagging_after_the_seam_keeps_the_state_final(tmp_path, monkeypatch):
    w = world(tmp_path, tp_complete=NO + 5)
    D = w["D"]
    use(monkeypatch, w["tw"], w["tp"], w["reg"])
    s = state.build(w["date"], inputs_of(holding("6001", D[100])), w["rules"])
    assert s["data_through"]["tpex"] == D[NO + 5] and D[NO + 5] < s["date"]
    assert s["stocks"][0]["joined_from"] is not None and s["final"] is True
