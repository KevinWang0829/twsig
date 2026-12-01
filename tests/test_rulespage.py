"""The data of the rules page: every figure read from the rule file and the two result files."""
import json
import subprocess
import sys

import pytest
from desk_helpers import PYTHONPATH_SRC

from twsig import __main__ as cli
from twsig import config, rulespage

RULES_REAL = config.RULES_DIR / "rules.json"
RESULT_REAL = config.REPORTS / "回測結果.json"
EXPLORE_REAL = config.REPORTS / "探索" / "個股比例.json"
real_files = pytest.mark.skipif(not (RULES_REAL.exists() and RESULT_REAL.exists() and EXPLORE_REAL.exists()),
                                reason="the real rule and result files are missing")


def _arm(c, m):
    return {"cagr": c, "mdd": m, "switches": {"full": 3}}


RULES = {
    "version": "v1", "decided_on": "2026-11-28", "core": {"etf": "0050"},
    "exit": {"level": "通過", "rebuy_level": "參考", "shaken_out_share": [0.5, 0.55], "evidence": {"e": 1},
             "rebuy_evidence": {"r": 2}},
    "revenue": {"level": "通過", "evidence": {"v": 3}},
    "crowd": {"level": "參考", "evidence": {"c": 4}},
    "shock": {"level": "參考", "history": {"h": 5}},
    "rebound": {"level": "參考", "false_start_share": [0.48, 0.41], "limit_up_level": "通過",
                "limit_up_evidence": {"l": 6}},
    "trend": {"level": "參考", "backtest": {"on": {"full": {"cagr": 0.14, "mdd": -0.3}, "switches": {"full": 7}},
                                            "off": {"full": {"cagr": 0.13, "mdd": -0.55}, "switches": {"full": 0}}}},
    "notices": {"level": "未檢驗"},
}


def _combo(w, t):
    return {"scenario": f"w={w},exit=MA60,rebuy=1,trend={t}", "cagr": 0.1 + w, "mdd": -0.3, "dd_ratio": 0.5,
            "beats": False, "drawdown_ok": None, "gap_cagr": 0.0, "return_ok": True}


RESULT = {
    "benchmarks": {"0050": {"full": {"cagr": 0.133, "mdd": -0.5575}}},
    "q4": {"main": {"scenario": "w=0.2,exit=MA60,rebuy=1,trend=1", "cagr": 0.143, "mdd": -0.305, "dd_ratio": 0.55,
                    "gap_cagr": 0.01, "return_ok": True, "drawdown_ok": False, "passed": False},
           "combos": [_combo(w, t) for w in (0.4, 0, 0.2) for t in (1, 0)]},
}


def _stat(m):
    return {"median": m, "p10": m - 0.01, "p90": m + 0.01}


EXPLORE = {"note": "exploratory", "scenarios": {
    f"w={w},trend={t}": {"full": {"cagr": _stat(w), "mdd": _stat(-w)}}
    for w in (0.6, 0.4) for t in (1, 0)}}


def _write(tmp_path, rules=RULES, result=RESULT, explore=EXPLORE):
    rp, sp, ep = tmp_path / "rules.json", tmp_path / "回測結果.json", tmp_path / "個股比例.json"
    for path, obj in ((rp, rules), (sp, result), (ep, explore)):
        if obj is not None:
            path.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")
    return rp, sp, ep


def test_build_from_small_hand_written_files(tmp_path):
    rp, sp, ep = _write(tmp_path)
    r = rulespage.build(rp, sp, ep)
    assert [(c["share"], c["trend"]) for c in r["combos"]] == [(0.0, False), (0.0, True), (0.2, False), (0.2, True),
                                                               (0.4, False), (0.4, True)]
    assert all(c["kind"] == "registered" for c in r["combos"])
    assert r["combos"][0] == {"share": 0.0, "trend": False, "kind": "registered", "cagr": 0.1, "mdd": -0.3,
                              "dd_ratio": 0.5, "beats": False}
    assert [(e["share"], e["trend"]) for e in r["explored"]] == [(0.6, False), (0.6, True)]
    assert r["explored"][0] == {"share": 0.6, "trend": False, "kind": "explored", "cagr": 0.6, "cagr_low": 0.59,
                                "cagr_high": 0.61, "mdd": -0.6, "mdd_low": -0.61, "mdd_high": -0.59}
    assert r["explore_note"] == "exploratory"
    assert r["main"]["passed"] is False and r["main"]["share"] == 0.2 and r["main"]["trend"] is True
    assert set(r["main"]) == {"share", "trend", "cagr", "mdd", "dd_ratio", "gap_cagr", "return_ok", "drawdown_ok",
                              "passed"}
    assert r["core"] == {"code": "0050", "cagr": 0.133, "mdd": -0.5575}
    assert (r["rules_version"], r["decided_on"]) == ("v1", "2026-11-28")
    assert r["trend"] == {"on": {"cagr": 0.14, "mdd": -0.3, "switches": 7},
                          "off": {"cagr": 0.13, "mdd": -0.55, "switches": 0}}
    assert r["levels"] == {"exit": "通過", "rebuy": "參考", "revenue": "通過", "crowd": "參考", "shock": "參考",
                           "rebound": "參考", "limit_up": "通過", "trend": "參考", "notices": "未檢驗"}
    assert r["facts"] == {"shaken_out_share": [0.5, 0.55], "exit_evidence": {"e": 1}, "rebuy_evidence": {"r": 2},
                          "revenue_evidence": {"v": 3}, "crowd_evidence": {"c": 4}, "shock_history": {"h": 5},
                          "false_start_share": [0.48, 0.41], "limit_up_evidence": {"l": 6}}


def test_only_shares_above_point_four_are_explored(tmp_path):
    ex = {"note": None, "scenarios": {f"w={w},trend=0": {"full": {"cagr": _stat(w), "mdd": _stat(-w)}}
                                      for w in (0.2, 0.4, 0.8)}}
    r = rulespage.build(*_write(tmp_path, explore=ex))
    assert [e["share"] for e in r["explored"]] == [0.8] and r["explore_note"] is None


def test_missing_explore_file_gives_an_empty_list(tmp_path):
    rp, sp, ep = _write(tmp_path, explore=None)
    r = rulespage.build(rp, sp, ep)
    assert r["explored"] == [] and r["explore_note"] is None and len(r["combos"]) == 6


def test_missing_key_names_the_file_and_the_key(tmp_path):
    bad = {"benchmarks": RESULT["benchmarks"]}
    with pytest.raises(ValueError, match="回測結果.json.*q4"):
        rulespage.build(*_write(tmp_path, result=bad))
    rules = json.loads(json.dumps(RULES))
    del rules["crowd"]["level"]
    with pytest.raises(ValueError, match="rules.json.*level"):
        rulespage.build(*_write(tmp_path, rules=rules))
    ex = {"scenarios": {"w=0.6,trend=0": {"full": {"cagr": {"median": 1.0}}}}}
    with pytest.raises(ValueError, match="個股比例.json.*p10"):
        rulespage.build(*_write(tmp_path, explore=ex))


def test_missing_or_damaged_files_are_a_value_error(tmp_path):
    rp, sp, ep = _write(tmp_path, rules=None)
    with pytest.raises(ValueError, match="rules.json"):
        rulespage.build(rp, sp, ep)
    rp, sp, ep = _write(tmp_path)
    sp.write_text("{nope", encoding="utf-8")
    with pytest.raises(ValueError, match="回測結果.json"):
        rulespage.build(rp, sp, ep)
    sp.write_text("[1]", encoding="utf-8")
    with pytest.raises(ValueError, match="回測結果.json"):
        rulespage.build(rp, sp, ep)


def test_build_writes_nothing(tmp_path):
    rp, sp, ep = _write(tmp_path)
    before = {p: p.read_bytes() for p in tmp_path.iterdir()}
    rulespage.build(rp, sp, ep)
    assert {p: p.read_bytes() for p in tmp_path.iterdir()} == before and set(before) == set(tmp_path.iterdir())


def test_command_prints_json_and_imports_no_pandas(tmp_path, monkeypatch):
    rp, sp, ep = _write(tmp_path)
    code = ("import sys; from pathlib import Path; from twsig import config; "
            "config.RULES_DIR = Path(%r); config.REPORTS = Path(%r); "
            "from twsig.__main__ import main; rc = main(['rules-page']); "
            "print('PANDAS' if 'pandas' in sys.modules or 'numpy' in sys.modules else 'CLEAN', rc, file=sys.stderr)"
            % (str(tmp_path / "r"), str(tmp_path / "x")))
    (tmp_path / "r").mkdir()
    (tmp_path / "x" / "探索").mkdir(parents=True)
    (tmp_path / "r" / "rules.json").write_bytes(rp.read_bytes())
    (tmp_path / "x" / "回測結果.json").write_bytes(sp.read_bytes())
    (tmp_path / "x" / "探索" / "個股比例.json").write_bytes(ep.read_bytes())
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=PYTHONPATH_SRC)
    assert "CLEAN 0" in r.stderr, r.stderr
    assert r.stdout.endswith("}\n") and r.stdout.count("\n") == 1
    out = json.loads(r.stdout)
    assert out["rules_version"] == "v1" and out["levels"]["rebuy"] == "參考"
    assert r.stdout == json.dumps(out, ensure_ascii=False, sort_keys=True, allow_nan=False) + "\n"


def test_command_reports_a_problem_on_stderr(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(config, "RULES_DIR", tmp_path / "none")
    monkeypatch.setattr(config, "REPORTS", tmp_path / "none")
    assert cli.main(["rules-page"]) == 1
    out, err = capsys.readouterr()
    assert out == "" and "rules.json" in err and "Traceback" not in err


@real_files
@pytest.mark.seed
def test_real_files_give_six_registered_and_six_explored():
    r = rulespage.build(RULES_REAL, RESULT_REAL, EXPLORE_REAL)
    assert len(r["combos"]) == 6 and len(r["explored"]) == 6
    assert r["main"]["passed"] is False and r["core"]["mdd"] == pytest.approx(-0.5575, abs=1e-4)
    assert r["rules_version"] == "2026-11-28-eaf4e83f"
