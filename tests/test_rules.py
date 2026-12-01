"""The rule file: the mapping from synthetic result dicts, the version and load checks, `finalize-rules` on
temporary paths only (never the real rules/ directory), and seed tests on the real listed data."""
import copy
import json

import pytest
from helpers import cached_panel
from otc_helpers import sample_result

from twsig import __main__ as cli
from twsig import config, rules
from twsig.backtest import spec
from twsig.signals import crowd, shock
from twsig.studies import descriptive, events, report

SHA = {"backtest": "a" * 64, "otc": "b" * 64, "reproduce": "c" * 64}
REF_SHA = "d" * 64


def _m(cagr, mdd, wy=-0.2, label="2008"):
    return {"cagr": cagr, "mdd": mdd, "recovery_days": 10, "recovery_open": False, "worst_year": wy,
            "worst_year_label": label, "worst_year_partial": False}


def _med(cagr, mdd):
    return {"cagr": {"median": cagr}, "mdd": {"median": mdd}}


def backtest(selected="MA60", cost=None, rebuy=True, q4_passed=True):
    scen = {f"w=0.4,exit={r},rebuy=0,trend=0": {"config": {"exit_rule": r, "rebuy": False, "share": 0.4,
                                                          "trend": False},
                                                "full": _med(0.15, -0.5 - i / 100), "p1": _med(0.1, -0.5),
                                                "p2": _med(0.2, -0.3 - i / 100)}
            for i, r in enumerate(("T15", "MA60", "SPLIT", "HOLD250"))}
    scen[f"w=0.4,exit={selected},rebuy=1,trend=0"] = {
        "config": {"exit_rule": selected, "rebuy": True, "share": 0.4, "trend": False},
        "full": _med(0.17, -0.55), "p1": _med(0.105, -0.51), "p2": _med(0.33, -0.36)}
    scen[f"w=0.2,exit={selected},rebuy={int(rebuy)},trend=1"] = {
        "config": {"exit_rule": selected, "rebuy": rebuy, "share": 0.2, "trend": True},
        "full": _med(0.143, -0.305), "p1": _med(0.06, -0.2), "p2": _med(0.256, -0.305)}
    return {"commit": "e" * 40,
            "periods": {"full": ["2007-01-02", "2026-11-26"], "p1": ["2007-01-02", "2018-12-31"],
                        "p2": ["2019-01-01", "2026-11-26"]},
            "benchmarks": {"0050": {"full": _m(0.133, -0.5575), "p1": _m(0.05, -0.55), "p2": _m(0.26, -0.34)}},
            "scenarios": scen,
            "q1": {"selected": selected, "cost_pp": cost,
                   "control": "HOLD250",
                   "scenarios": {r: f"w=0.4,exit={r},rebuy=0,trend=0" for r in ("T15", "MA60", "SPLIT", "HOLD250")}},
            "q2": {"rebuy": rebuy, "scenarios": {"no": f"w=0.4,exit={selected},rebuy=0,trend=0",
                                                 "yes": f"w=0.4,exit={selected},rebuy=1,trend=0"},
                   "no": {"cagr": 0.15, "mdd": -0.51}, "yes": {"cagr": 0.17, "mdd": -0.55},
                   "gain": 0.02, "deepening": 0.04},
            "q3": {"exit_rule": selected,
                   **{k: {"scenario": f"w=0,trend={k}", "switches": {"full": s, "p1": 1, "p2": 2},
                          "full": _m(c, d), "p1": _m(c + .01, d), "p2": _m(c - .01, d)}
                      for k, s, c, d in (("off", 0, 0.133, -0.5575), ("on", 24, 0.119, -0.282))}},
            "q4": {"main": {"passed": q4_passed, "gap_cagr": 0.0101, "dd_ratio": 0.5479, "return_ok": True,
                            "drawdown_ok": q4_passed, "share": 0.2, "trend": True, "cagr": 0.143,
                            "mdd": -0.305, "scenario": f"w=0.2,exit={selected},rebuy={int(rebuy)},trend=1"}}}


def reproduce():
    items = {}
    for s, v in (("design", 0), ("holdout", 1)):
        items.update({f"h1.{s}.diff": 0.02 + v, f"h1.{s}.t": 5.0 + v, f"h2.{s}.crash_m1": 0.13 + v / 10,
                      f"h2.{s}.crash_m0": 0.08, f"h2.{s}.crash_all": 0.11,
                      f"rebound.{s}.false_start": 0.4 + v / 10, f"rebound.{s}.diff": 0.01 + v / 100,
                      f"rebound.{s}.t": 3.0 + v})
        for r, red in (("T15", 0.27), ("T25", 0.13), ("MA60", 0.327 - 0.037 * v)):
            items[f"swing.{s}.{r}.reduction"] = red + v / 1000
    return {"asof": "2026-11-24", "items": [{"key": k, "now": v} for k, v in items.items()]}


def facts():
    g = {"n": 38, "median_days_to_low": 12.0, "days_to_low_q1": 4.0, "days_to_low_q3": 32.0,
         "median_further_fall": -0.06, "share_higher_60": 0.71}
    return {"asof": "2026-11-24", "commit": "f" * 40,
            "shaken_out": {"T15": [0.5, 0.55], "T25": [0.4, 0.45], "MA60": [0.6, 0.65]},
            "shock_history": {"all": g, "above200": dict(g, n=11), "below200": dict(g, n=27)}}


def build(bt=None, otc=None, rep=None, fc=None, decided_on="2026-11-27", sha=None):
    return rules.build(bt or backtest(), otc or sample_result(), rep or reproduce(), fc or facts(), REF_SHA,
                       decided_on, sha or SHA)


# --- the mapping ---------------------------------------------------------------------------

def test_constants_come_from_the_registered_modules():
    r = build()
    assert r["format"] == 1 and r["decided_on"] == "2026-11-27" and r["core"]["etf"] == config.CORE_ETF
    assert r["revenue"]["publish_day"] == config.REV_PUBLISH_DAY
    assert (r["exit"]["rebuy_window"], r["exit"]["rebuy_high"], r["exit"]["ma_days"]) == (120, 60, 60)
    assert (r["crowd"]["runup"], r["crowd"]["window"]) == (crowd.RUNUP, crowd.RUNUP_WINDOW) == (0.5, 60)
    assert (r["shock"]["drop"], r["shock"]["spacing"]) == (0.07, shock.ALERT_SPACING) == (0.07, 40)
    assert r["trend"]["ma"] == spec.TREND_MA and r["trend"]["default_on"] is False
    assert r["crowd"]["ref_file"] == "crowd_ref.json" and r["crowd"]["ref_sha256"] == REF_SHA
    for k in ("crowd", "shock", "rebound", "trend"):
        assert r[k]["level"] == "參考"
    assert r["notices"] == {"level": "未檢驗"}
    assert (r["crowd"]["crash_fall"], r["crowd"]["crash_window"]) == (events.H2_CRASH, events.CRASH_WINDOW) == (-0.3, 60)
    assert r["core"]["benchmark_note"] == {"gap_pp": {"2019": 0.53, "2022": 0.42, "2024": 0.49}, "accept_pp": 0.5,
                                           "file": "reports/資料驗收.md"}


@pytest.mark.parametrize("passed,exit_level,rev_level,note", [
    ((True, True, True, True), "通過", "通過", False),
    ((False, True, False, False), "參考", "參考", True)])
def test_levels_follow_the_otc_result(passed, exit_level, rev_level, note):
    r = build(otc=sample_result(passed))
    assert r["exit"]["level"] == exit_level and r["revenue"]["level"] == rev_level
    assert r["revenue"]["otc_note"] is note
    assert r["rebound"]["limit_up_level"] == ("通過" if passed[1] else "參考")      # False: the limit_up failed branch
    assert r["revenue"]["evidence"]["otc"]["diff"] == sample_result(passed)["checks"]["revenue"]["diff"]


def test_washout_enabled_only_when_it_passed_on_otc():
    on = build(otc=sample_result((True, True, True, True)))["washout"]
    off = build(otc=sample_result((True, True, True, False)))["washout"]
    assert on["enabled"] is True and on["level"] == "通過（上櫃）"
    assert off["enabled"] is False and off["level"] is None
    assert set(off["evidence"]) == {"whole", "2008-2018", "2019-"}
    assert off["evidence"]["2019-"] == {"diff": 0.0478, "t": 2.41}


def test_exit_fallback_carries_cost_pp_and_within_gap_does_not():
    assert build(bt=backtest(cost=None))["exit"]["cost_pp"] is None
    assert build(bt=backtest(cost=1.7))["exit"]["cost_pp"] == 1.7


def test_exit_rule_and_shaken_out_and_evidence():
    r = build()["exit"]
    assert r["rule"] == "MA60" and r["shaken_out_share"] == [0.6, 0.65]
    ev = r["evidence"]
    assert ev["listed_rule"] == "MA60" and ev["listed_reduction"] == pytest.approx([0.327, 0.29 + 0.001])
    assert ev["listed_holdout_met"] is False and ev["reduction_min"] == 0.3
    assert ev["otc"]["gap"] == -0.0042 and ev["otc"]["reduction"] == 0.3561
    assert ev["core"] == {"full": {"cagr": 0.133, "mdd": -0.5575}, "p2": {"cagr": 0.26, "mdd": -0.34}}
    roles = {e["role"]: e for e in ev["backtest"]}
    assert list(roles) == ["selection", "control", "adopted_same_share", "main"]
    assert roles["selection"] == {"role": "selection", "share": 0.4, "exit_rule": "MA60", "rebuy": False,
                                  "trend": False, "scenario": "w=0.4,exit=MA60,rebuy=0,trend=0",
                                  "full": {"cagr": 0.15, "mdd": -0.51}, "p2": {"cagr": 0.2, "mdd": -0.31}}
    assert roles["control"]["exit_rule"] == "HOLD250" and roles["control"]["full"]["mdd"] == -0.53
    assert roles["adopted_same_share"]["rebuy"] is True and roles["adopted_same_share"]["full"]["cagr"] == 0.17
    assert (roles["main"]["share"], roles["main"]["trend"], roles["main"]["rebuy"]) == (0.2, True, True)
    assert roles["main"]["p2"] == {"cagr": 0.256, "mdd": -0.305}


def test_split_uses_the_t15_numbers():
    r = build(bt=backtest(selected="SPLIT"))["exit"]
    assert r["rule"] == "SPLIT" and r["shaken_out_share"] == [0.5, 0.55]
    assert r["evidence"]["listed_rule"] == "T15"
    assert r["evidence"]["backtest"][0]["exit_rule"] == "SPLIT" and r["evidence"]["backtest"][0]["full"]["mdd"] == -0.52


@pytest.mark.parametrize("rebuy", [True, False])
def test_rebuy_follows_question_two(rebuy):
    r = build(bt=backtest(rebuy=rebuy))["exit"]
    assert r["rebuy"] is rebuy
    adopted = {e["role"]: e for e in r["evidence"]["backtest"]}["adopted_same_share"]
    assert adopted["rebuy"] is rebuy                        # buy-back on: question 2's "yes"; off: the selection again
    assert adopted["full"]["cagr"] == (0.17 if rebuy else 0.15)
    assert {e["role"]: e for e in r["evidence"]["backtest"]}["main"]["rebuy"] is rebuy


@pytest.mark.parametrize("ok", [True, False])
def test_overall_follows_question_four(ok):
    o = build(bt=backtest(q4_passed=ok))["overall"]
    assert o["q4_main_passed"] is ok and o["drawdown_ok"] is ok and o["return_ok"] is True
    assert o["gap_cagr"] == 0.0101 and o["dd_ratio"] == 0.5479 and o["share"] == 0.2 and o["trend"] is True
    assert (o["cagr"], o["mdd"]) == (0.143, -0.305)
    assert o["core_cagr"] == 0.133 and o["core_mdd"] == -0.5575


def test_trend_backtest_and_listed_evidence_are_copied():
    r = build()
    t = r["trend"]["backtest"]
    assert t["on"]["switches"]["full"] == 24 and t["off"]["full"]["cagr"] == 0.133
    assert t["on"]["p1"]["cagr"] == pytest.approx(0.129) and t["on"]["full"]["worst_year_label"] == "2008"
    assert r["crowd"]["evidence"]["holdout"]["top_third_crash"] == pytest.approx(0.23)
    assert r["rebound"]["false_start_share"] == [0.4, 0.5]
    assert r["rebound"]["limit_up_evidence"]["holdout"] == {"diff": 0.02, "t": 4.0}
    assert r["revenue"]["evidence"]["design"] == {"diff": 0.02, "t": 5.0}
    assert r["shock"]["history"]["below200"]["n"] == 27


def test_sources_hold_paths_hashes_and_commits():
    s = build()["sources"]
    assert s["backtest"] == {"path": "reports/回測結果.json", "sha256": SHA["backtest"],
                          "sha256_of": "raw file bytes", "commit": "e" * 40}
    assert s["otc"]["path"] == "reports/上櫃檢驗結果.json" and "commit" not in s["reproduce"]
    assert s["reproduce"]["sha256_of"] == "canonical JSON without 'generated'" and s["otc"]["sha256_of"] == "raw file bytes"
    assert s["listed_facts"]["commit"] == "f" * 40 and s["listed_facts"]["asof"] == config.SPIKE_ASOF


def test_a_missing_reproduce_item_is_named():
    rep = reproduce()
    rep["items"] = [i for i in rep["items"] if i["key"] != "h2.holdout.crash_m1"]
    with pytest.raises(ValueError, match="h2.holdout.crash_m1"):
        build(rep=rep)


def test_nan_becomes_null_and_never_reaches_the_file():
    fc = facts()
    fc["shaken_out"]["MA60"] = [float("nan"), 0.6]
    r = build(fc=fc)
    assert r["exit"]["shaken_out_share"] == [None, 0.6]
    rules.dumps(r)


def test_no_user_settings_in_the_file():
    def keys(x):
        if isinstance(x, dict):
            for k, v in x.items():
                yield k
                yield from keys(v)
        elif isinstance(x, list):
            for v in x:
                yield from keys(v)
    found = set(keys(build())) & {"trend_rule", "stock_share", "settings", "holdings", "ideas"}
    assert not found


# --- version, write, load ------------------------------------------------------------------

def test_version_is_stable_and_changes_with_any_value():
    a, b = build(), build()
    assert a == b and a["version"] == b["version"]
    assert a["version"].startswith("2026-11-27-") and len(a["version"]) == len("2026-11-27-") + 8
    assert rules.version_of(a) == a["version"]
    for other in (build(bt=backtest(cost=1.0)), build(otc=sample_result((True, True, True, False))),
                  build(sha=dict(SHA, otc="9" * 64)), build(decided_on="2026-11-28")):
        assert other["version"] != a["version"]


def _write(tmp_path, rule=None, ref=None):
    ref = ref or {"sorted": {"lu20": [0.0, 1.0]}, "terc": [0.1, 0.2]}
    sha = rules.sha256_bytes(rules.dumps(ref).encode())
    rule = rule or rules.build(backtest(), sample_result(), reproduce(), facts(), sha, "2026-11-27", SHA)
    rules.write(rule, ref, tmp_path)
    return rule, ref


def test_write_then_load_round_trips_and_is_canonical(tmp_path):
    rule, ref = _write(tmp_path)
    assert rules.load(tmp_path / "rules.json") == rule
    text = (tmp_path / "rules.json").read_text(encoding="utf-8")
    assert text == rules.dumps(rule) and text.endswith("}\n") and "通過" in text
    assert sorted(p.name for p in tmp_path.iterdir()) == ["crowd_ref.json", "rules.json"]


def test_write_never_overwrites(tmp_path):
    _write(tmp_path)
    with pytest.raises(FileExistsError):
        _write(tmp_path)


def test_load_rejects_an_edited_rule_file(tmp_path):
    _write(tmp_path)
    p = tmp_path / "rules.json"
    d = json.loads(p.read_text(encoding="utf-8"))
    d["exit"]["rule"] = "T15"
    p.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ValueError, match="version"):
        rules.load(p)


def test_load_rejects_an_edited_crowd_reference(tmp_path):
    _write(tmp_path)
    (tmp_path / "crowd_ref.json").write_text('{"terc": [0.3, 0.4]}\n', encoding="utf-8")
    with pytest.raises(ValueError, match="crowd"):
        rules.load(tmp_path / "rules.json")


def test_load_rejects_an_unknown_format(tmp_path):
    _write(tmp_path)
    p = tmp_path / "rules.json"
    d = json.loads(p.read_text(encoding="utf-8"))
    d["format"] = 2
    d["version"] = rules.version_of(d)             # consistent version: only the format is wrong
    p.write_text(rules.dumps(d), encoding="utf-8")
    with pytest.raises(ValueError, match="format"):
        rules.load(p)


# --- finalize ------------------------------------------------------------------------------

@pytest.fixture
def env(monkeypatch, tmp_path):
    reports, derived, out = tmp_path / "reports", tmp_path / "derived", tmp_path / "rules"
    reports.mkdir()
    derived.mkdir()
    state = {"today": "2026-11-27", "bt": backtest(), "ref": {"sorted": {"lu20": [1.0]}, "terc": [0.1, 0.2]}}

    def put():
        (reports / "回測結果.json").write_text(json.dumps(state["bt"], ensure_ascii=False), encoding="utf-8")
        (reports / "上櫃檢驗結果.json").write_text(json.dumps(sample_result(), ensure_ascii=False), encoding="utf-8")
        (derived / "reproduce.json").write_text(json.dumps(reproduce(), ensure_ascii=False), encoding="utf-8")
    put()
    monkeypatch.setattr(cli.logging, "basicConfig", lambda **kw: None)
    monkeypatch.setattr(config, "REPORTS", reports)
    monkeypatch.setattr(config, "DERIVED", derived)
    monkeypatch.setattr(config, "RULES_DIR", out)
    monkeypatch.setattr(cli, "_taipei_today", lambda: state["today"])
    monkeypatch.setattr(cli, "_listed_inputs", lambda: ({k: v for k, v in facts().items() if k != "commit"},
                                                         state["ref"]))
    monkeypatch.setattr("twsig.backtest.questions._commit", lambda: "1" * 40)
    state["put"] = put
    state["out"] = out
    return state


def test_finalize_creates_then_is_idempotent_even_on_another_day(env, capsys):
    assert cli.main(["finalize-rules"]) == 0
    first = (env["out"] / "rules.json").read_bytes()
    ref = (env["out"] / "crowd_ref.json").read_bytes()
    rule = rules.load(env["out"] / "rules.json")
    assert rule["decided_on"] == "2026-11-27" and rule["sources"]["listed_facts"]["commit"] == "1" * 40
    env["today"] = "2026-12-05"
    assert cli.main(["finalize-rules"]) == 0
    assert (env["out"] / "rules.json").read_bytes() == first and (env["out"] / "crowd_ref.json").read_bytes() == ref
    assert "unchanged" in capsys.readouterr().out
    assert sorted(p.name for p in env["out"].iterdir()) == ["crowd_ref.json", "rules.json"]


def test_finalize_ignores_the_reproduce_generated_date(env, capsys):
    cli.main(["finalize-rules"])
    first = (env["out"] / "rules.json").read_bytes()
    rep = reproduce()
    rep["generated"] = "2026-12-24"
    (config.DERIVED / "reproduce.json").write_text(json.dumps(rep, ensure_ascii=False), encoding="utf-8")
    assert cli.main(["finalize-rules"]) == 0
    assert (env["out"] / "rules.json").read_bytes() == first and "unchanged" in capsys.readouterr().out
    rep["items"][0]["now"] += 1                                   # a changed figure is a change
    (config.DERIVED / "reproduce.json").write_text(json.dumps(rep, ensure_ascii=False), encoding="utf-8")
    assert cli.main(["finalize-rules"]) == 1


def test_finalize_accepts_an_identical_orphan_crowd_reference(env):
    env["out"].mkdir()
    (env["out"] / "crowd_ref.json").write_text(rules.dumps(env["ref"]), encoding="utf-8")   # a stopped earlier run
    (env["out"] / "rules.json.tmp").write_text("half", encoding="utf-8")
    assert cli.main(["finalize-rules"]) == 0
    rules.load(env["out"] / "rules.json")
    assert sorted(p.name for p in env["out"].iterdir()) == ["crowd_ref.json", "rules.json"]


def test_finalize_refuses_a_different_orphan_crowd_reference(env, capsys):
    env["out"].mkdir()
    (env["out"] / "crowd_ref.json").write_text('{"other": 1}\n', encoding="utf-8")
    assert cli.main(["finalize-rules"]) == 1
    assert "crowd_ref.json" in capsys.readouterr().err and not (env["out"] / "rules.json").exists()
    assert cli.main(["finalize-rules", "--new-version"]) == 0       # keeps the stray file under its hash
    rules.load(env["out"] / "rules.json")
    assert len(list(env["out"].glob("crowd_ref-*.json"))) == 1


def test_finalize_refuses_different_content_without_new_version(env, capsys):
    cli.main(["finalize-rules"])
    first = (env["out"] / "rules.json").read_bytes()
    env["bt"] = backtest(rebuy=False)
    env["put"]()
    assert cli.main(["finalize-rules"]) == 1
    assert (env["out"] / "rules.json").read_bytes() == first
    assert "--new-version" in capsys.readouterr().err
    assert sorted(p.name for p in env["out"].iterdir()) == ["crowd_ref.json", "rules.json"]


def test_finalize_new_version_keeps_the_old_file(env):
    cli.main(["finalize-rules"])
    old = rules.load(env["out"] / "rules.json")
    old_bytes = (env["out"] / "rules.json").read_bytes()
    env["bt"], env["today"] = backtest(rebuy=False), "2026-12-05"
    env["put"]()
    assert cli.main(["finalize-rules", "--new-version"]) == 0
    new = rules.load(env["out"] / "rules.json")
    assert new["exit"]["rebuy"] is False and new["decided_on"] == "2026-12-05" and new["version"] != old["version"]
    assert (env["out"] / f"rules-{old['version']}.json").read_bytes() == old_bytes
    assert sorted(p.name for p in env["out"].iterdir()) == sorted(["crowd_ref.json", "rules.json",
                                                                   f"rules-{old['version']}.json"])


def test_finalize_new_version_also_keeps_a_changed_crowd_reference(env):
    cli.main(["finalize-rules"])
    old = rules.load(env["out"] / "rules.json")
    env["ref"] = {"sorted": {"lu20": [2.0]}, "terc": [0.3, 0.4]}
    assert cli.main(["finalize-rules"]) == 1
    assert cli.main(["finalize-rules", "--new-version"]) == 0
    assert (env["out"] / f"crowd_ref-{old['crowd']['ref_sha256'][:8]}.json").exists()
    assert json.loads((env["out"] / "crowd_ref.json").read_text())["terc"] == [0.3, 0.4]
    rules.load(env["out"] / "rules.json")


def test_finalize_reports_a_missing_input(env, capsys):
    (config.DERIVED / "reproduce.json").unlink()
    assert cli.main(["finalize-rules"]) == 1
    assert "reproduce" in capsys.readouterr().err and not env["out"].exists()


# --- seed tests on the real listed data ----------------------------------------------------

@pytest.fixture(scope="module")
def real():
    P = cached_panel(config.TWSE_DB, asof=config.SPIKE_ASOF)
    tr = report.full_index(config.TWSE_DB, config.SPIKE_ASOF)
    return P, tr, rules.listed_facts(P, tr)


@pytest.mark.seed
@pytest.mark.skipif(not config.TWSE_DB.exists(), reason="data/tw.db missing")
def test_crowd_reference_equals_the_designs_reference(real):
    P = real[0]
    ref = rules.crowd_reference(P)
    _, direct = events.h2(P, config.DESIGN)
    assert ref["terc"] == [float(x) for x in direct["terc"]]
    assert {c: ref["sorted"][c] for c in crowd.COMPONENTS} == {c: [float(v) for v in direct["sorted"][c]]
                                                                for c in crowd.COMPONENTS}
    assert json.loads(rules.dumps(ref)) == ref


@pytest.mark.seed
@pytest.mark.skipif(not config.TWSE_DB.exists(), reason="data/tw.db missing")
def test_shock_history_matches_the_design_document(real):
    h = real[2]["shock_history"]
    a, up, dn = h["all"], h["above200"], h["below200"]
    assert (a["n"], up["n"], dn["n"]) == (38, 11, 27)
    assert (a["median_days_to_low"], up["median_days_to_low"], dn["median_days_to_low"]) == (12, 9, 18)
    assert (a["days_to_low_q1"], a["days_to_low_q3"]) == (4, pytest.approx(32, abs=0.5))   # 32.25 is stated as 32
    assert abs(a["median_further_fall"]) == pytest.approx(0.06, abs=0.005)
    assert a["share_higher_60"] == pytest.approx(0.71, abs=0.005)
    assert up["share_higher_60"] == pytest.approx(0.82, abs=0.005)
    assert dn["share_higher_60"] == pytest.approx(0.67, abs=0.005)


@pytest.mark.seed
@pytest.mark.skipif(not config.TWSE_DB.exists(), reason="data/tw.db missing")
def test_shaken_out_is_a_share_and_equals_a_direct_call(real):
    from twsig.studies import swing
    P, _, facts_ = real
    S = swing.summary(swing.trades(P))
    for r in swing.RULES:
        got = facts_["shaken_out"][r]
        assert all(0 < v < 1 for v in got)
        assert got == [S["design"]["exits"][r]["shaken_out"], S["holdout"]["exits"][r]["shaken_out"]]


def test_rebuy_has_its_own_reference_level_and_question_two_evidence():
    r = build()["exit"]
    assert r["rebuy_level"] == "參考" and r["level"] == "通過"
    ev = r["rebuy_evidence"]
    assert ev["no"] == {"cagr": 0.15, "mdd": -0.51} and ev["yes"] == {"cagr": 0.17, "mdd": -0.55}
    assert ev["gain"] == 0.02 and ev["deepening"] == 0.04
    assert ev["segment_gain"]["p1"] == pytest.approx(0.105 - 0.1) and ev["segment_gain"]["p2"] == pytest.approx(0.13)
    assert ev["scenarios"] == {"no": "w=0.4,exit=MA60,rebuy=0,trend=0", "yes": "w=0.4,exit=MA60,rebuy=1,trend=0"}
    assert ev["periods"]["p2"] == ["2019-01-01", "2026-11-26"]
