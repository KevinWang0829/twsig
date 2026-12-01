import json
import shutil
import sqlite3

import numpy as np
import pandas as pd
import pytest
from helpers import bars, bdays, make_db

from twsig import config, panel, rules
from twsig.__main__ import main
from twsig.daily import inputs, state, stocks

N = 320
D = bdays("2020-01-01", N)
BUY1, SELL2, IDEA3, BUY_OTC = 40, 150, 100, 50
NOTICE_ATT, DISP_ANN, DISP_START, DISP_END = 230, 240, 242, 250
PUBLISH = "2020-09-11"
EXDIV_1103 = 120                     # a Friday: the first session on or after the 11th


def closes_1101():
    return [100.0 + 0.5 * i for i in range(200)] + [199.5 - 3.0 * (i - 199) for i in range(200, 215)] + \
           [157.5 + 0.2 * (i - 214) for i in range(215, N)]


def closes_1102():
    return [80.0] * 201 + [80.0 * 1.01 ** (i - 200) for i in range(201, N)]


def first_ma60_breach(c, start):
    c = np.asarray(c)
    for i in range(max(start, 59), len(c)):
        if c[i] < c[i - 59:i + 1].mean():
            return i
    return None


def tr_index(rebound_at=None):
    v = np.full(N, 100.0)
    if rebound_at is not None:
        v[rebound_at - 5:rebound_at] = 92.0
        v[rebound_at:] = 92.0 * 1.025
    return [(d, config.TR_INDEX, float(x)) for d, x in zip(D, v)]


def rev_rows(code, base):
    out = [(code, 2019, m, base) for m in range(1, 13)]
    out += [(code, 2020, m, base * (1 + 0.1 * m)) for m in range(1, 12)]
    return out


def add_tables(path, complete, info=(), notice=()):
    con = sqlite3.connect(path)
    con.executemany("INSERT INTO info VALUES(?,?,?,?,?)", list(info))
    con.executemany("INSERT INTO notice VALUES(?,?,?,?,?,?)", list(notice))
    con.execute("INSERT OR REPLACE INTO meta VALUES('complete_through', ?)", (complete,))
    con.commit()
    con.close()


def make_world(root, rebound_at=None, tw_complete=None, tp_complete=None):
    root.mkdir(parents=True, exist_ok=True)
    rows = bars("0050", D, [50.0 + 0.05 * i for i in range(N)])
    rows += bars("1101", D, closes_1101())
    rows += bars("1102", D, closes_1102())
    rows += bars("1103", D, [60.0 + 0.1 * i for i in range(N)])
    rows += bars("1104", D[:200], [30.0] * 200)                       # stops trading at session 199
    rows += bars("1105", D[200:], [30.0] * (N - 200))                 # first trade at session 200
    rows += bars("2222", D, [40.0] * N)                               # delisted per info, still in px
    i = next(k for k, r in enumerate(rows) if r[0] == D[EXDIV_1103] and r[1] == "1103")
    r = rows[i]
    rows[i] = (r[0], "1103", r[2] * 0.97, r[3] * 0.97, r[4] * 0.97, r[5] * 0.97, r[6], r[7], "X", None)
    before = 60.0 + 0.1 * (EXDIV_1103 - 1)                              # 1103 goes ex-dividend: 3% of its price
    acts = [(D[EXDIV_1103], "1103", "div", before, before * 0.97)]
    margin = [(d, c, 10, 5, 1, 1000 + 7 * k, 0) for k, d in enumerate(D) for c in ("1101", "1103")]
    dt = [(d, c, 100 + k % 13) for k, d in enumerate(D) for c in ("1101", "1103")]
    tw = make_db(root, "twse", px=rows, idx=tr_index(rebound_at), actions=acts, margin=margin, dt=dt,
                 rev=rev_rows("1101", 100.0) + rev_rows("1103", 50.0), name="tw.db")
    add_tables(tw, tw_complete or D[-1],
               info=[("0050", "元大台灣50", "twse", "", None), ("1101", "台泥", "twse", "", None),
                     ("1102", "亞泥", "twse", "", None), ("1103", "嘉泥", "twse", "", None),
                     ("1104", "環泥", "twse", "", None), ("1105", "幸福", "twse", "", None),
                     ("2222", "舊名", "delisted", "", "2021-01-01")],
               notice=[(D[NOTICE_ATT], "1101", "attention", D[NOTICE_ATT], D[NOTICE_ATT], "第一款"),
                       (D[DISP_ANN], "1103", "disposition", D[DISP_START], D[DISP_END], "第一次處置")])
    tp_rows = bars("6488", D, [300.0 + i for i in range(N)]) + bars("6489", D, [20.0] * N)
    if rebound_at is not None:
        tp_rows = [r if r[0] != D[rebound_at] or r[1] != "6489" else
                   (r[0], "6489", 21.9, 22.0, 21.9, 22.0, 1000, 1e8, "+", 2.0) for r in tp_rows]
    tp = make_db(root, "tpex", px=tp_rows, name="tpex.db")
    add_tables(tp, tp_complete or D[-1], info=[("6488", "環球晶", "tpex", "", None), ("6489", "某某", "tpex", "", None)],
               notice=[(D[DISP_ANN], "6488", "attention", D[DISP_ANN], D[DISP_ANN], "第一款")])
    reg = root / "上櫃檢驗登記.md"
    reg.write_text("x", encoding="utf-8")
    return tw, tp, reg


REF = {"sorted": {"lu20": [0.0, 1.0, 2.0], "mchg": [0.0, 1.0], "dts": [0.1, 0.5]}, "terc": [0.3, 0.6]}


def write_rules(d, **changes):
    """A rule file in `d` that `rules.load` accepts: the project's rule file with `changes` (sec__key=value)."""
    d.mkdir(parents=True, exist_ok=True)
    r = json.loads((config.RULES_DIR / "rules.json").read_text(encoding="utf-8"))
    for path, v in changes.items():
        sec, key = path.split("__")
        r[sec][key] = v
    ref_bytes = rules.dumps(REF).encode("utf-8")
    (d / r["crowd"]["ref_file"]).write_bytes(ref_bytes)
    r["crowd"]["ref_sha256"] = rules.sha256_bytes(ref_bytes)
    r["version"] = rules.version_of(r)
    path = d / "rules.json"
    path.write_text(rules.dumps(r), encoding="utf-8")
    return path


INPUTS = {"settings": {"trend_rule": True, "stock_share": 0.4},
          "holdings": [{"code": "1101", "buy_date": D[BUY1], "shares": 1000, "price": 120.0},
                       {"code": "1101", "buy_date": D[BUY1 + 10], "shares": 500, "price": 126.0},
                       {"code": "6488", "buy_date": D[BUY_OTC], "shares": 100, "price": 350.0},
                       {"code": "99X9", "buy_date": D[10], "shares": 1, "price": 1.0}],
          "sold": [{"code": "1102", "sell_date": D[SELL2]}],
          "ideas": [{"code": "1103", "date": D[IDEA3], "source": "朋友", "reason": "r", "wrong_if": "w"},
                    {"code": "1101", "date": D[IDEA3], "source": "自己", "reason": "", "wrong_if": ""},
                    {"code": "1104", "date": D[IDEA3], "source": "", "reason": "", "wrong_if": ""},
                    {"code": "1105", "date": D[IDEA3], "source": "", "reason": "", "wrong_if": ""},
                    {"code": "2222", "date": D[IDEA3], "source": "", "reason": "", "wrong_if": ""}]}


def use(monkeypatch, tw, tp, reg):
    monkeypatch.setattr(config, "TWSE_DB", tw)
    monkeypatch.setattr(config, "TPEX_DB", tp)
    monkeypatch.setattr(config, "OTC_REGISTRATION", reg)


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    root = tmp_path_factory.mktemp("world")
    tw, tp, reg = make_world(root)
    return tw, tp, reg, write_rules(root / "rules")


@pytest.fixture
def env(world, monkeypatch):
    tw, tp, reg, rp = world
    use(monkeypatch, tw, tp, reg)
    return rp


def canon(s):
    return json.dumps(s, ensure_ascii=False, sort_keys=True, allow_nan=False)


def test_state_structure_roles_and_statuses(env):
    s = state.build(None, INPUTS, env)
    assert s["format"] == 1 and s["date"] == D[-1] and s["final"] is True and s["provisional"] is False
    assert s["data_through"] == {"twse": D[-1], "tpex": D[-1]}
    assert s["rules_version"] == rules.load(env)["version"] and s["settings"] == INPUTS["settings"]
    assert s["market"]["date"] == D[-1] and s["market"]["rebound"]["today"] is False
    st = s["stocks"]
    assert [(e["code"], e["role"]) for e in st] == [("1101", "holding"), ("1101", "holding"), ("6488", "holding"),
                                                     ("99X9", "holding"), ("1102", "sold"), ("1103", "idea"),
                                                     ("1101", "idea"), ("1104", "idea"), ("1105", "idea"),
                                                     ("2222", "idea")]
    status = [e["status"] for e in st]
    assert status == ["ok", "ok", "ok", "no_data", "ok", "ok", "ok", "not_trading", "before_data", "ok"]
    assert [e["market"] for e in st] == ["twse", "twse", "tpex", None, "twse", "twse", "twse", "twse", "twse", "twse"]
    assert [e["name"] for e in st] == ["台泥", "台泥", "環球晶", "", "亞泥", "嘉泥", "台泥", "環泥", "幸福", "舊名"]
    assert st[0]["input"] == INPUTS["holdings"][0] and st[1]["input"] == INPUTS["holdings"][1]
    assert st[0]["since"]["from"] == D[BUY1] and st[1]["since"]["from"] == D[BUY1 + 10]
    assert st[0]["close"] == closes_1101()[-1]
    b = first_ma60_breach(closes_1101(), BUY1)
    assert st[0]["exit"]["breached_on"] == D[b] and st[0]["exit"]["rule"] == "MA60"
    assert st[6]["exit"] is None and st[6]["crowd"] is not None
    assert st[4]["rebuy"]["met_first_on"] == D[201]
    assert st[2]["exit"]["close"] == 300.0 + N - 1 and st[2]["crowd"]["reference_market"] == "twse"
    e = st[3]
    assert e["revenue"] is None and e["close"] is None and e["in_universe"] is None and e["input"]["code"] == "99X9"
    assert s["warnings"] == []
    json.dumps(s, allow_nan=False)


def test_state_same_inputs_same_bytes(env):
    a = canon(state.build(D[DISP_START], INPUTS, env))
    b = canon(state.build(D[DISP_START], INPUTS, env))
    assert a == b


def test_date_snapping_and_refusals(world, tmp_path, monkeypatch):
    tw, tp, reg, rp = world
    root = tmp_path / "w"
    tw2, tp2, reg2 = make_world(root, tw_complete=D[-3])
    use(monkeypatch, tw2, tp2, reg2)
    sat = "2020-01-04"
    s = state.build(sat, {"settings": {}, "holdings": [], "sold": [], "ideas": []}, rp)
    assert s["date"] == "2020-01-03" and any(sat in w and "2020-01-03" in w for w in s["warnings"])
    with pytest.raises(ValueError, match="complete"):
        state.build(D[-1], INPUTS, rp)
    s = state.build(None, INPUTS, rp)
    assert s["date"] == D[-3] and s["final"] is True
    s = state.build(None, INPUTS, rp, provisional=True)
    assert s["date"] == D[-1] and s["final"] is False and s["provisional"] is True
    assert s["data_through"]["twse"] == D[-3]
    s = state.build(D[-5], INPUTS, rp, provisional=True)
    assert s["date"] == D[-5] and s["final"] is False


def test_core_etf_holding_has_no_exit_line(env):
    inp = {"settings": {}, "holdings": [{"code": "0050", "buy_date": D[BUY1], "shares": 1, "price": 50.0},
                                        INPUTS["holdings"][0]], "sold": [], "ideas": []}
    s = state.build(None, inp, env)
    core, other = s["stocks"]
    assert core["status"] == "ok" and core["core"] is True and core["exit"] is None and core["since"] is not None
    assert core["crowd"] is None and core["rebuy"] is None
    assert other["core"] is False and other["exit"] is not None


def test_otc_behind_makes_a_state_with_an_otc_holding_not_final(world, tmp_path, monkeypatch):
    tw, tp, reg, rp = world
    tw2, tp2, reg2 = make_world(tmp_path / "w", tp_complete=D[-2])
    use(monkeypatch, tw2, tp2, reg2)
    s = state.build(None, INPUTS, rp)
    assert s["final"] is False and any("not final" in w and D[-2] in w for w in s["warnings"])
    listed = {"settings": {}, "holdings": [INPUTS["holdings"][0]], "sold": [], "ideas": []}
    s = state.build(None, listed, rp)
    assert s["final"] is True and not any("not final" in w for w in s["warnings"])


def test_future_reference_date(env):
    inp = {"settings": {}, "holdings": [{"code": "1101", "buy_date": D[200], "shares": 1, "price": 1.0}],
           "sold": [{"code": "1102", "sell_date": D[200]}], "ideas": []}
    s = state.build(D[150], inp, env)
    assert [e["status"] for e in s["stocks"]] == ["future_date", "future_date"]
    assert s["stocks"][0]["exit"] is None


def test_otc_holding_is_locked_without_registration(world, monkeypatch, tmp_path):
    tw, tp, reg, rp = world
    use(monkeypatch, tw, tp, tmp_path / "missing.md")
    s = state.build(None, INPUTS, rp)
    e = s["stocks"][2]
    assert e["code"] == "6488" and e["status"] == "locked" and e["market"] == "tpex" and e["exit"] is None
    assert e["close"] is None and e["name"] == "環球晶"
    assert any("OTC" in w for w in s["warnings"])
    assert [x["status"] for x in s["stocks"][:2]] == ["ok", "ok"]


def test_otc_data_behind(world, tmp_path, monkeypatch):
    tw, tp, reg, rp = world
    tw2, tp2, reg2 = make_world(tmp_path / "w", tp_complete=D[-2])
    use(monkeypatch, tw2, tp2, reg2)
    s = state.build(None, INPUTS, rp)
    e = s["stocks"][2]
    assert e["status"] == "data_behind" and e["as_of"] == D[-2] and e["close"] is not None
    assert e["exit"] is not None and e["exit"]["breached_on"] is None and e["revenue"] is None
    assert s["data_through"] == {"twse": D[-1], "tpex": D[-2]}
    assert any("tpex" in w and D[-2] in w for w in s["warnings"])
    s = state.build(None, INPUTS, rp, provisional=True)              # the rows past complete_through are used
    assert s["stocks"][2]["status"] == "ok"


def test_otc_panel_loaded_only_when_needed(world, tmp_path, monkeypatch):
    tw, tp, reg, rp = world
    calls = []
    real = panel.load_panel

    def spy(path, *a, **kw):
        calls.append(str(path))
        return real(path, *a, **kw)

    monkeypatch.setattr(panel, "load_panel", spy)
    use(monkeypatch, tw, tp, reg)
    only_listed = {"settings": {}, "holdings": [INPUTS["holdings"][0]], "sold": [], "ideas": []}
    s = state.build(None, only_listed, rp)
    assert calls == [str(tw)] and s["market"]["rebound"]["limit_up_markets"] == ["twse"]
    calls.clear()
    tw2, tp2, reg2 = make_world(tmp_path / "w", rebound_at=N - 1)
    use(monkeypatch, tw2, tp2, reg2)
    s = state.build(None, only_listed, rp)
    assert calls == [str(tw2), str(tp2)]
    assert s["market"]["rebound"]["today"] is True
    assert s["market"]["rebound"]["limit_up_markets"] == ["twse", "tpex"]
    assert s["market"]["rebound"]["limit_up"] == [{"code": "6489", "name": "某某", "market": "tpex"}]


def test_unsupported_rule_in_rule_file(world, monkeypatch, tmp_path):
    tw, tp, reg, _ = world
    use(monkeypatch, tw, tp, reg)
    rp = write_rules(tmp_path / "r", exit__rule="SPLIT")
    with pytest.raises(ValueError, match="does not support the exit rule 'SPLIT'"):
        state.build(None, INPUTS, rp)


def test_rebuy_off_in_the_rule_file(world, monkeypatch, tmp_path):
    tw, tp, reg, _ = world
    use(monkeypatch, tw, tp, reg)
    rp = write_rules(tmp_path / "r", exit__rebuy=False)
    s = state.build(None, INPUTS, rp)
    assert s["stocks"][4]["role"] == "sold" and s["stocks"][4]["rebuy"] is None


# --- no look-ahead ------------------------------------------------------------------------------

def cut_db(src, dst, day):
    shutil.copy(src, dst)
    con = sqlite3.connect(dst)
    for t in ("px", "actions", "margin", "dt", "idx", "margin_mkt", "notice", "inst"):
        con.execute(f"DELETE FROM {t} WHERE date > ?", (day,))
    pub = "printf('%04d-%02d-11', ryear + (rmonth = 12), rmonth % 12 + 1)"
    con.execute(f"DELETE FROM rev WHERE {pub} > ?", (day,))
    con.execute("INSERT OR REPLACE INTO meta VALUES('complete_through', ?)", (day,))
    con.commit()
    con.close()


def test_state_no_lookahead(world, tmp_path, monkeypatch):
    tw, tp, reg, rp = world
    b = first_ma60_breach(closes_1101(), BUY1)
    days = [D[b], D[201], PUBLISH, D[DISP_ANN], D[DISP_START], D[NOTICE_ATT], D[SELL2 + 120], D[SELL2 + 121],
            D[EXDIV_1103]]
    assert PUBLISH in D
    for day in days:
        use(monkeypatch, tw, tp, reg)
        full = state.build(day, INPUTS, rp)
        ctw, ctp = tmp_path / f"tw-{day}.db", tmp_path / f"tp-{day}.db"
        cut_db(tw, ctw, day)
        cut_db(tp, ctp, day)
        use(monkeypatch, ctw, ctp, reg)
        cut = state.build(day, INPUTS, rp)
        assert cut["data_through"] == {"twse": day, "tpex": day}
        full.pop("data_through"), cut.pop("data_through")
        assert canon(cut) == canon(full), day
    # the chosen days do show the events
    use(monkeypatch, tw, tp, reg)
    s = {day: state.build(day, INPUTS, rp)["stocks"] for day in days}
    assert s[D[b]][0]["exit"]["breached"] and s[D[b]][0]["exit"]["breached_on"] == D[b]
    assert s[D[201]][4]["rebuy"]["met_today"] and s[D[201]][4]["rebuy"]["met_first_on"] == D[201]
    assert s[PUBLISH][0]["revenue"]["published_today"] and s[PUBLISH][0]["revenue"]["month"] == "2020-08"
    assert s[D[DISP_ANN]][5]["notices"] == []
    assert s[D[DISP_START]][5]["notices"][0]["new_today"] is True
    assert s[D[NOTICE_ATT]][0]["notices"][0]["kind"] == "attention"
    assert s[D[SELL2 + 120]][4]["rebuy"]["window_open"] and not s[D[SELL2 + 121]][4]["rebuy"]["window_open"]
    r = s[D[EXDIV_1103]][5]["since"]["stock_return"]                     # the dividend is not a loss
    assert r == pytest.approx((60.0 + 0.1 * EXDIV_1103) / (60.0 + 0.1 * IDEA3) - 1)


# --- command ------------------------------------------------------------------------------------

def test_command_writes_the_state(env, tmp_path, monkeypatch):
    monkeypatch.setattr(config, "RULES_DIR", env.parent)
    inp = tmp_path / "in.json"
    inp.write_text(json.dumps(INPUTS, ensure_ascii=False), encoding="utf-8")
    out = tmp_path / "out" / "state.json"
    assert main(["state", "--date", D[DISP_START], "--inputs", str(inp), "--out", str(out)]) == 0
    text = out.read_text(encoding="utf-8")
    assert text.endswith("\n") and not text.endswith("\n\n")
    want = state.build(D[DISP_START], inputs.load(inp), env)
    assert text == canon(want) + "\n"


def test_command_input_errors(env, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(config, "RULES_DIR", env.parent)
    inp = tmp_path / "in.json"
    inp.write_text(json.dumps({"holdings": [{"code": "1101", "buy_date": "2020-13-01", "shares": 1}]}),
                   encoding="utf-8")
    out = tmp_path / "state.json"
    assert main(["state", "--inputs", str(inp), "--out", str(out)]) == 1
    err = capsys.readouterr().err.splitlines()
    assert "holdings[0].buy_date: must be a date YYYY-MM-DD" in err and "holdings[0].price: missing" in err
    assert not out.exists()
    assert main(["state", "--date", D[-1], "--provisional", "--inputs", str(tmp_path / "none.json"),
                 "--out", str(out)]) == 1
    assert not out.exists()


# --- seed: the real databases ---------------------------------------------------------------------

seed = pytest.mark.skipif(not (config.TWSE_DB.exists() and config.TPEX_DB.exists()), reason="data/*.db missing")
BLOCKS = {"holding": ("revenue", "exit", "crowd", "notices", "since"), "sold": ("revenue", "rebuy", "notices"),
          "idea": ("revenue", "crowd", "notices", "since")}


@pytest.mark.seed
@seed
def test_state_on_real_data_with_example_inputs():
    """Structure and statuses only: no return figure of any stock is asserted or printed."""
    from helpers import FIXTURES
    inp = inputs.load(FIXTURES / "inputs_example.json")
    s = state.build(None, inp, config.RULES_DIR / "rules.json")
    con = sqlite3.connect(config.TWSE_DB)
    complete = con.execute("SELECT value FROM meta WHERE key='complete_through'").fetchone()[0]
    con.close()
    assert s["date"] == complete and s["final"] is True and s["format"] == 1
    assert s["rules_version"] == rules.load(config.RULES_DIR / "rules.json")["version"]
    assert set(s["market"]) == {"date", "index_close", "dd20", "shock", "rebound", "trend"}
    st = s["stocks"]
    want = [(h["code"], "holding") for h in inp["holdings"]] + [(x["code"], "sold") for x in inp["sold"]] + \
           [(x["code"], "idea") for x in inp["ideas"]]
    assert [(e["code"], e["role"]) for e in st] == want
    assert [e["status"] for e in st] == ["ok", "ok", "ok", "no_data", "ok", "ok"]
    assert [e["market"] for e in st] == ["twse", "twse", "tpex", None, "twse", "twse"]
    for e in st:
        assert set(e) == set(stocks.KEYS)
        if e["status"] != "ok":
            continue
        assert e["name"] and e["effective_date"] <= s["date"]
        for k in stocks.KEYS[stocks.KEYS.index("revenue"):]:
            assert (e[k] is not None) == (k in BLOCKS[e["role"]]), (e["code"], k)
    exit_ = st[0]["exit"]
    assert exit_["rule"] == "MA60" and isinstance(exit_["breached"], bool)
    assert st[4]["rebuy"]["level"] == "參考"
    assert state.dumps(s) == state.dumps(state.build(None, inp, config.RULES_DIR / "rules.json"))


def test_command_refuses_a_malformed_date(env, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(config, "RULES_DIR", env.parent)
    inp = tmp_path / "in.json"
    inp.write_text(json.dumps(INPUTS, ensure_ascii=False), encoding="utf-8")
    out = tmp_path / "state.json"
    assert main(["state", "--date", "2020/12/04", "--inputs", str(inp), "--out", str(out)]) == 1
    assert "not a date" in capsys.readouterr().err and not out.exists()


# --- fix round 1 -------------------------------------------------------------------------------

def add_px(path, rows, info=()):
    con = sqlite3.connect(path)
    con.executemany("INSERT INTO px VALUES(?,?,?,?,?,?,?,?,?,?)", rows)
    con.executemany("INSERT OR REPLACE INTO info VALUES(?,?,?,?,?)", list(info))
    con.commit()
    con.close()


def test_moved_market_when_the_other_database_has_the_earlier_history(world, tmp_path, monkeypatch):
    _, _, _, rp = world
    tw, tp, reg = make_world(tmp_path / "w")
    add_px(tp, bars("3333", D[:150], [50.0] * 150), info=[("3333", "轉上市", "delisted", "", "2020-07-29")])
    add_px(tw, bars("3333", D[150:], [55.0] * (N - 150)), info=[("3333", "轉上市", "twse", "", None)])
    add_px(tw, bars("4444", D[:100], [50.0] * 100), info=[("4444", "轉上櫃", "delisted", "", "2020-05-20")])
    add_px(tp, bars("4444", D[100:], [52.0] * (N - 100)), info=[("4444", "轉上櫃", "tpex", "", None)])
    use(monkeypatch, tw, tp, reg)
    rows = lambda code: [{"code": code, "date": D[k], "source": "", "reason": "", "wrong_if": ""} for k in (20, 160)]
    s = state.build(None, {"settings": {}, "holdings": [], "sold": [], "ideas": rows("3333") + rows("4444")}, rp)
    st = s["stocks"]
    # the seam can be joined (no gap, no action): every entry is computed on the joined history
    assert [(e["market"], e["status"]) for e in st] == [("twse", "ok"), ("twse", "ok"), ("tpex", "ok"), ("tpex", "ok")]
    assert [e["joined_from"] for e in st] == [{"market": "tpex", "first": D[150], "last_old": D[149]}] * 2 + \
        [{"market": "twse", "first": D[100], "last_old": D[99]}] * 2
    assert st[0]["effective_date"] == D[20] and st[0]["name"] == "轉上市" and st[0]["since"]["from"] == D[20]
    assert st[0]["since"]["stock_return"] == pytest.approx(55.0 / 50.0 - 1.0)
    assert s["warnings"] == [f"3333: joined with its tpex history up to {D[149]}",
                             f"4444: joined with its twse history up to {D[99]}"]
    # a reference date before the first trade with no rows in the other market stays before_data
    s = state.build(None, {"settings": {}, "holdings": [], "sold": [], "ideas": [
        {"code": "1105", "date": D[20], "source": "", "reason": "", "wrong_if": ""}]}, rp)
    assert s["stocks"][0]["status"] == "before_data" and s["warnings"] == []


def test_missing_otc_database_is_named_for_unknown_codes(world, tmp_path, monkeypatch):
    tw, tp, reg, rp = world
    use(monkeypatch, tw, tmp_path / "no-tpex.db", reg)
    inp = {"settings": {}, "holdings": [INPUTS["holdings"][2], INPUTS["holdings"][0]], "sold": [], "ideas": []}
    s = state.build(None, inp, rp)
    assert [e["status"] for e in s["stocks"]] == ["no_data", "ok"]
    assert s["data_through"]["tpex"] is None
    assert len(s["warnings"]) == 1 and "6488" in s["warnings"][0] and "absent" in s["warnings"][0]


def test_saturday_after_a_complete_friday_snaps_first(world, tmp_path, monkeypatch):
    _, _, _, rp = world
    fri = next(k for k in range(N - 1, 0, -1) if pd.Timestamp(D[k]).dayofweek == 4)
    tw, tp, reg = make_world(tmp_path / "w", tw_complete=D[fri])
    use(monkeypatch, tw, tp, reg)
    sat = (pd.Timestamp(D[fri]) + pd.Timedelta(days=1)).strftime("%Y-%m-%d")
    s = state.build(sat, {"settings": {}, "holdings": [], "sold": [], "ideas": []}, rp)
    assert s["date"] == D[fri] and s["final"] is True and any(sat in w for w in s["warnings"])
    with pytest.raises(state.Refused, match="complete"):
        state.build(D[fri + 1], {"settings": {}, "holdings": [], "sold": [], "ideas": []}, rp)


@pytest.mark.parametrize("raw,msg", [(b"\xff\xfe{", "file: not UTF-8"), (b"{]", "file: not valid JSON")])
def test_command_bad_input_bytes(env, tmp_path, monkeypatch, capsys, raw, msg):
    monkeypatch.setattr(config, "RULES_DIR", env.parent)
    inp = tmp_path / "in.json"
    inp.write_bytes(raw)
    out = tmp_path / "state.json"
    assert main(["state", "--inputs", str(inp), "--out", str(out)]) == 1
    assert capsys.readouterr().err.splitlines()[0].startswith(msg) and not out.exists()


def test_command_lets_other_errors_surface(env, tmp_path, monkeypatch):
    monkeypatch.setattr(config, "RULES_DIR", env.parent)
    inp = tmp_path / "in.json"
    inp.write_text(json.dumps(INPUTS, ensure_ascii=False), encoding="utf-8")

    def boom(*a, **k):
        raise ValueError("a program error")

    monkeypatch.setattr(state, "build", boom)
    with pytest.raises(ValueError, match="a program error"):
        main(["state", "--inputs", str(inp), "--out", str(tmp_path / "s.json")])


def test_command_refuses_an_edited_rule_file(env, tmp_path, monkeypatch, capsys):
    d = tmp_path / "r"
    d.mkdir()
    for f in env.parent.iterdir():
        shutil.copy(f, d / f.name)
    r = json.loads((d / "rules.json").read_text(encoding="utf-8"))
    r["exit"]["level"] = "參考"
    (d / "rules.json").write_text(json.dumps(r, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(config, "RULES_DIR", d)
    inp = tmp_path / "in.json"
    inp.write_text(json.dumps(INPUTS, ensure_ascii=False), encoding="utf-8")
    assert main(["state", "--inputs", str(inp), "--out", str(tmp_path / "s.json")]) == 1
    assert "the file was edited" in capsys.readouterr().err


def test_row_ids_are_echoed(env):
    inp = {"settings": {}, "holdings": [{**INPUTS["holdings"][0], "id": "第一筆"}],
           "sold": [{**INPUTS["sold"][0], "id": "s1"}], "ideas": []}
    assert inputs.check(inp) == []
    s = state.build(None, inp, env)
    assert s["stocks"][0]["input"]["id"] == "第一筆" and s["stocks"][1]["input"]["id"] == "s1"


# --- fix round 2 -------------------------------------------------------------------------------

ROLE_ROWS = {"holdings": lambda c, d: {"code": c, "buy_date": d, "shares": 1, "price": 10.0},
             "sold": lambda c, d: {"code": c, "sell_date": d},
             "ideas": lambda c, d: {"code": c, "date": d, "source": "", "reason": "", "wrong_if": ""}}


@pytest.mark.parametrize("key", list(ROLE_ROWS))
def test_moved_market_needs_the_reference_inside_the_other_history(world, tmp_path, monkeypatch, key):
    _, _, _, rp = world
    F = next(k for k in range(30, 60) if pd.Timestamp(D[k]).dayofweek == 0)     # the old market's first row: a Monday
    tw, tp, reg = make_world(tmp_path / "w")
    add_px(tp, bars("3333", D[F:150], [50.0] * (150 - F)), info=[("3333", "轉上市", "delisted", "", "2020-07-29")])
    add_px(tw, bars("3333", D[162:], [55.0] * (N - 162)), info=[("3333", "轉上市", "twse", "", None)])
    add_px(tw, bars("4444", D[F:100], [50.0] * (100 - F)), info=[("4444", "轉上櫃", "delisted", "", "2020-05-20")])
    add_px(tp, bars("4444", D[112:], [52.0] * (N - 112)), info=[("4444", "轉上櫃", "tpex", "", None)])
    use(monkeypatch, tw, tp, reg)
    sunday = (pd.Timestamp(D[F]) - pd.Timedelta(days=1)).strftime("%Y-%m-%d")
    refs = [D[10], D[F - 1], sunday, D[F], D[F + 20]]      # before both, the session before, snaps to F, F, inside
    want = ["before_data", "before_data", "moved_market", "moved_market", "moved_market"]
    inp = {"settings": {}, "holdings": [], "sold": [], "ideas": []}
    inp[key] = [ROLE_ROWS[key](c, d) for c in ("3333", "4444") for d in refs]
    s = state.build(None, inp, rp)
    assert [e["status"] for e in s["stocks"]] == want * 2
    assert [e["market"] for e in s["stocks"]] == ["twse"] * 5 + ["tpex"] * 5
    # 12 empty sessions between the two histories: the seam cannot be joined
    assert len(s["warnings"]) == 6 and all("not joined" in w and "(gap)" in w for w in s["warnings"])
    assert all(e["joined_from"] is None for e in s["stocks"])
    assert all(D[F] in w for w in s["warnings"])


def test_before_data_warns_when_the_otc_database_is_absent(world, tmp_path, monkeypatch):
    tw, tp, reg, rp = world
    use(monkeypatch, tw, tmp_path / "no-tpex.db", reg)
    s = state.build(None, {"settings": {}, "holdings": [], "sold": [], "ideas": [
        ROLE_ROWS["ideas"]("1105", D[20]), ROLE_ROWS["ideas"]("1103", D[20])]}, rp)
    assert [e["status"] for e in s["stocks"]] == ["before_data", "ok"]
    assert len(s["warnings"]) == 1 and s["warnings"][0].startswith("1105") and "absent" in s["warnings"][0]


def test_command_without_the_listed_database(env, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(config, "RULES_DIR", env.parent)
    monkeypatch.setattr(config, "TWSE_DB", tmp_path / "no" / "tw.db")
    inp = tmp_path / "in.json"
    inp.write_text(json.dumps(INPUTS, ensure_ascii=False), encoding="utf-8")
    assert main(["state", "--inputs", str(inp), "--out", str(tmp_path / "s.json")]) == 1
    err = capsys.readouterr().err
    assert str(tmp_path / "no" / "tw.db") in err and "python -m twsig update --market all" in err
    assert len(err.strip().splitlines()) == 1 and not (tmp_path / "s.json").exists()


@pytest.mark.parametrize("damage", ["ref_missing", "ref_not_json", "ref_bad_shape", "rules_missing", "rules_not_json"])
def test_unusable_rule_files_are_refused(env, tmp_path, monkeypatch, capsys, damage):
    d = tmp_path / "r"
    d.mkdir()
    for f in env.parent.iterdir():
        shutil.copy(f, d / f.name)
    ref, rp = d / "crowd_ref.json", d / "rules.json"
    if damage == "ref_missing":
        ref.unlink()
    elif damage == "ref_not_json":
        ref.write_text("{", encoding="utf-8")
    elif damage == "ref_bad_shape":
        r = json.loads(rp.read_text(encoding="utf-8"))
        bad = rules.dumps({"sorted": {}, "terc": [0.1]}).encode("utf-8")
        ref.write_bytes(bad)
        r["crowd"]["ref_sha256"] = rules.sha256_bytes(bad)
        r["version"] = rules.version_of(r)
        rp.write_text(rules.dumps(r), encoding="utf-8")
    elif damage == "rules_missing":
        rp.unlink()
    else:
        rp.write_text("not json", encoding="utf-8")
    with pytest.raises(state.Refused, match="rule file"):
        state.build(None, INPUTS, rp)
    monkeypatch.setattr(config, "RULES_DIR", d)
    inp = tmp_path / "in.json"
    inp.write_text(json.dumps(INPUTS, ensure_ascii=False), encoding="utf-8")
    assert main(["state", "--inputs", str(inp), "--out", str(tmp_path / "s.json")]) == 1
    assert len(capsys.readouterr().err.strip().splitlines()) == 1


# --- a holding whose market data lag keeps its known breach ------------------------------------

def lag_world(root):
    """The world with an OTC code 6490 that falls below its line (the 1101 path), the OTC data complete through a
    session after that breach and before the state date. (the paths, the OTC through day, the breach day)."""
    b = first_ma60_breach(closes_1101(), BUY1)
    tw, tp, reg = make_world(root, tp_complete=D[b + 5])
    add_px(tp, bars("6490", D, closes_1101()), info=[("6490", "櫃落", "tpex", "", None)])
    return (tw, tp, reg), D[b + 5], D[b]


def lag_inputs(*holdings):
    return {"settings": {}, "holdings": list(holdings), "sold": [], "ideas": []}


def test_a_lagging_otc_holding_keeps_its_known_breach(world, tmp_path, monkeypatch):
    rp = world[3]
    paths, otc_through, known_breach_day = lag_world(tmp_path / "w")
    use(monkeypatch, *paths)
    h = {"code": "6490", "buy_date": D[BUY1], "shares": 100, "price": 120.0}
    s = state.build(None, lag_inputs(h, INPUTS["holdings"][0]), rp)
    assert s["date"] == D[-1] and s["data_through"]["tpex"] == otc_through
    e = s["stocks"][0]
    assert e["status"] == "data_behind" and e["as_of"] == otc_through
    assert e["exit"]["breached_on"] == known_breach_day and e["close"] is not None
    assert e["effective_date"] == D[BUY1] and e["market"] == "tpex" and e["name"] == "櫃落"
    assert e["revenue"] is None and e["crowd"] is None and e["since"] is None and e["notices"] is None
    assert e["rebuy"] is None and e["washout"] is None and e["joined_from"] is None
    assert set(e) == set(stocks.KEYS)
    assert s["final"] is False
    # the same exit and close as the state of the day the OTC data reach
    there = state.build(otc_through, lag_inputs(h), rp)["stocks"][0]
    assert there["status"] == "ok" and there["as_of"] is None
    assert e["exit"] == there["exit"] and e["close"] == there["close"]
    # the listed holding is an ordinary entry
    assert s["stocks"][1]["status"] == "ok" and s["stocks"][1]["as_of"] is None
    # a sold stock and an idea carry the close but no exit
    s = state.build(None, {"settings": {}, "holdings": [], "sold": [{"code": "6490", "sell_date": D[BUY1]}],
                           "ideas": [{"code": "6490", "date": D[BUY1], "source": "", "reason": "", "wrong_if": ""}]},
                    rp)
    for x in s["stocks"]:
        assert x["status"] == "data_behind" and x["as_of"] == otc_through and x["exit"] is None
        assert x["close"] == there["close"] and x["rebuy"] is None and x["crowd"] is None


def test_a_holding_bought_during_the_lag_has_no_exit(world, tmp_path, monkeypatch):
    rp = world[3]
    paths, otc_through, _ = lag_world(tmp_path / "w")
    use(monkeypatch, *paths)
    late = D[D.index(otc_through) + 3]
    s = state.build(None, lag_inputs({"code": "6490", "buy_date": late, "shares": 100, "price": 150.0}), rp)
    e = s["stocks"][0]
    assert e["status"] == "data_behind" and e["as_of"] == otc_through and e["exit"] is None
    assert e["effective_date"] is None


def test_a_provisional_state_without_the_otc_day_keeps_the_breach_too(world, tmp_path, monkeypatch):
    rp = world[3]
    paths, otc_through, known_breach_day = lag_world(tmp_path / "w")
    cut = tmp_path / "tp-cut.db"
    cut_db(paths[1], cut, otc_through)
    use(monkeypatch, paths[0], cut, paths[2])
    h = {"code": "6490", "buy_date": D[BUY1], "shares": 100, "price": 120.0}
    s = state.build(None, lag_inputs(h), rp, provisional=True)
    e = s["stocks"][0]
    assert e["status"] == "data_behind" and e["as_of"] == otc_through
    assert e["exit"]["breached_on"] == known_breach_day


def test_a_lagging_joined_holding_is_judged_on_the_joined_history(world, tmp_path, monkeypatch):
    rp = world[3]
    tw, tp, reg = make_world(tmp_path / "w", tp_complete=D[260])
    c = closes_1101()
    add_px(tw, bars("4444", D[:100], c[:100]), info=[("4444", "轉上櫃", "delisted", "", "2020-05-20")])
    add_px(tp, bars("4444", D[100:], c[100:]), info=[("4444", "轉上櫃", "tpex", "", None)])
    use(monkeypatch, tw, tp, reg)
    h = {"code": "4444", "buy_date": D[110], "shares": 100, "price": 150.0}
    s = state.build(None, lag_inputs(h), rp)
    e = s["stocks"][0]
    assert e["status"] == "data_behind" and e["as_of"] == D[260]
    assert e["joined_from"] == {"market": "twse", "first": D[100], "last_old": D[99]}
    there = state.build(D[260], lag_inputs(h), rp)["stocks"][0]
    assert there["status"] == "ok" and there["joined_from"] == e["joined_from"]
    assert e["exit"] == there["exit"] and e["exit"]["breached_on"] == D[first_ma60_breach(c, 110)]


def test_as_of_is_null_for_every_ordinary_entry(env):
    s = state.build(None, INPUTS, env)
    assert all(x["as_of"] is None for x in s["stocks"])
    assert all(set(x) == set(stocks.KEYS) for x in s["stocks"])
