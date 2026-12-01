"""`python -m twsig research` on temporary paths with stubbed steps: no database is opened, the committed
result files are never touched, and the OTC computation is never reachable."""
import json
import shutil

import pytest
from otc_helpers import sample_result

from twsig import __main__ as cli
from twsig import config, rules
from twsig.backtest import questions
from twsig.studies import otc, otc_report, report

REAL_RULES = config.RULES_DIR
REAL_BACKTEST = cli._backtest


@pytest.fixture
def env(monkeypatch, tmp_path):
    reports, derived, rdir = tmp_path / "reports", tmp_path / "derived", tmp_path / "rules"
    for d in (reports, derived, rdir):
        d.mkdir()
    for f in ("rules.json", "crowd_ref.json"):
        shutil.copy(REAL_RULES / f, rdir / f)
    monkeypatch.setattr(cli.logging, "basicConfig", lambda **kw: None)
    monkeypatch.setattr(config, "REPORTS", reports)
    monkeypatch.setattr(config, "DERIVED", derived)
    monkeypatch.setattr(config, "RULES_DIR", rdir)
    seen = {"calls": []}

    def boom(*a, **kw):
        raise AssertionError("the OTC computation must never run from research")
    monkeypatch.setattr(otc, "verify", boom)
    monkeypatch.setattr(otc, "run", boom, raising=False)
    monkeypatch.setattr(otc, "REGISTERED_RESULT_SHA256", None)    # the synthetic result is not the registered one

    def repro(db, rep, js, **kw):
        seen["calls"].append("reproduce")
        js.write_text(json.dumps({"all_match": seen.get("match", True)}), encoding="utf-8")
        return rep
    monkeypatch.setattr(report, "run", repro)

    old = rules.load(rdir / "rules.json")
    ref = json.loads((rdir / "crowd_ref.json").read_text(encoding="utf-8"))
    seen["would"] = "same"

    def maker():
        def make(decided_on, commit):
            r = json.loads(rules.dumps(old))
            if seen["would"] == "changed":
                r["extra"] = 1
            return r, ref
        return make
    monkeypatch.setattr(cli, "_rules_maker", maker)

    def backtest():
        seen["calls"].append("backtest")
        return seen.get("bt", 0)
    monkeypatch.setattr(cli, "_backtest", backtest)
    monkeypatch.setattr(cli, "_backtest_report_only", lambda: seen["calls"].append("bt-report") or 0)
    (reports / "回測結果.json").write_text('{"a": 1, "commit": "c"}', encoding="utf-8")
    (reports / "上櫃檢驗結果.json").write_text(questions.dumps({**sample_result(), "commit": "c"}), encoding="utf-8")
    return {"seen": seen, "reports": reports, "rdir": rdir}


def _run(capsys):
    rc = cli.main(["research"])
    c = capsys.readouterr()
    return rc, c.out, c.err


def test_all_consistent_exits_zero(env, capsys):
    rc, out, err = _run(capsys)
    assert rc == 0 and err == ""
    lines = [l for l in out.splitlines() if l.startswith("research:")]
    assert len(lines) == 5 and lines[-1] == "research: all 4 steps consistent"
    assert all("consistent" in l for l in lines)
    assert env["seen"]["calls"] == ["reproduce", "backtest"]
    assert (env["reports"] / "上櫃檢驗結果.md").read_text(encoding="utf-8") == otc_report.render(
        {**sample_result(), "commit": "c"})


@pytest.mark.parametrize("failing", ["reproduce", "backtest", "otc", "rules"])
def test_one_failing_step_gives_non_zero_and_the_others_still_run(env, capsys, failing):
    s, bt = env["seen"], env["reports"] / "回測結果.json"
    before = bt.read_bytes()
    if failing == "reproduce":
        s["match"] = False
    elif failing == "backtest":
        s["bt"] = 1
    elif failing == "otc":
        (env["reports"] / "上櫃檢驗結果.json").unlink()
    else:
        s["would"] = "changed"
    rc, out, err = _run(capsys)
    assert rc == 1
    status = [l for l in out.splitlines() if l.startswith("research: ") and "steps" not in l]
    assert len(status) == 4                                    # every step ran and reported
    assert sum("INCONSISTENT" in l for l in status) == 1 and failing in next(l for l in status if "INCONSISTENT" in l)
    assert "1 of 4 steps inconsistent" in err
    assert bt.read_bytes() == before
    if failing == "backtest":
        assert "bt-report" in s["calls"]                       # the report is rebuilt from the committed result


def test_missing_committed_backtest_is_inconsistent_and_not_created(env, capsys):
    (env["reports"] / "回測結果.json").unlink()
    rc, out, err = _run(capsys)
    assert rc == 1 and not (env["reports"] / "回測結果.json").exists()
    assert "backtest" not in env["seen"]["calls"]


def test_missing_otc_result_is_one_line_and_never_computed(env, capsys):
    (env["reports"] / "上櫃檢驗結果.json").unlink()
    rc, out, err = _run(capsys)                                # otc.verify / otc.run raise if reached
    assert rc == 1
    assert "does not compute the OTC result" in err
    assert not (env["reports"] / "上櫃檢驗結果.json").exists() and not (env["reports"] / "上櫃檢驗結果.md").exists()


def test_existing_otc_result_only_regenerates(env, capsys):
    target = env["reports"] / "上櫃檢驗結果.json"
    before = target.read_bytes()
    rc, out, err = _run(capsys)
    assert rc == 0 and target.read_bytes() == before
    assert "not recomputed" in out


def test_tampered_rule_file_is_inconsistent(env, capsys):
    p = env["rdir"] / "rules.json"
    p.write_text(p.read_text(encoding="utf-8").replace('"format"', '"format "', 1), encoding="utf-8")
    rc, out, err = _run(capsys)
    assert rc == 1 and "rules" in err


def test_rule_step_writes_nothing(env, capsys):
    snap = lambda: {f.name: f.read_bytes() for f in env["rdir"].iterdir()}
    before = snap()
    assert _run(capsys)[0] == 0
    assert snap() == before
    env["seen"]["would"] = "changed"
    assert _run(capsys)[0] == 1
    assert snap() == before


def test_missing_rule_file_is_inconsistent(env, capsys):
    (env["rdir"] / "rules.json").unlink()
    rc, out, err = _run(capsys)
    assert rc == 1 and not (env["rdir"] / "rules.json").exists()


@pytest.mark.parametrize("raising", ["reproduce", "backtest", "otc", "rules"])
def test_a_step_that_raises_is_inconsistent_and_the_others_still_run(env, capsys, monkeypatch, raising):
    def boom():
        raise KeyError("secret cell value")
    name = {"reproduce": "_research_reproduce", "backtest": "_research_backtest", "otc": "_research_otc",
            "rules": "_research_rules"}[raising]
    monkeypatch.setattr(cli, name, boom)
    rc, out, err = _run(capsys)
    assert rc == 1
    status = [l for l in out.splitlines() if l.startswith("research: ") and "steps" not in l]
    assert len(status) == 4
    bad = [l for l in status if "INCONSISTENT" in l]
    assert len(bad) == 1 and bad[0].startswith(f"research: {raising}") and "stopped by an error (KeyError" in bad[0]
    assert "secret" not in out + err
    assert "1 of 4 steps inconsistent" in err


def test_a_rule_file_that_would_change_says_so(env, capsys):
    env["seen"]["would"] = "changed"
    rc, out, err = _run(capsys)
    line = next(l for l in out.splitlines() if l.startswith("research: rules"))
    assert rc == 1 and "INCONSISTENT" in line and "exists with other content" in line and "no errno" not in line


def test_a_registered_otc_hash_that_does_not_match_is_inconsistent(env, capsys, monkeypatch):
    monkeypatch.setattr(otc, "REGISTERED_RESULT_SHA256", "ab" * 32)
    target = env["reports"] / "上櫃檢驗結果.json"
    before = target.read_bytes()
    rc, out, err = _run(capsys)
    assert rc == 1 and "not the committed result" in err and target.read_bytes() == before
    assert not (env["reports"] / "上櫃檢驗結果.md").exists()


def test_the_real_backtest_path_keeps_the_committed_result_and_writes_the_new_one(env, capsys, monkeypatch):
    """`_backtest` itself (not stubbed) on a synthetic market whose result differs from the committed file."""
    from test_backtest_questions import _market
    from twsig import panel
    from twsig.backtest import market as bt_market, spec
    m = _market()
    real_run_all = questions.run_all
    monkeypatch.setattr(cli, "_backtest", REAL_BACKTEST)
    monkeypatch.setattr(panel, "load_panel", lambda *a, **k: "P")
    monkeypatch.setattr(panel, "load_index", lambda *a, **k: "I")
    monkeypatch.setattr(bt_market, "build", lambda P, index: m)
    monkeypatch.setattr(spec, "ASOF", m.dates[-1])
    monkeypatch.setattr(questions, "run_all", lambda mk, out: real_run_all(mk, out, seeds=[0], allow_short=True))
    committed = env["reports"] / "回測結果.json"
    before = committed.read_bytes()
    rc, out, err = _run(capsys)
    assert rc == 1
    assert committed.read_bytes() == before
    new = env["reports"] / "回測結果.new.json"
    assert new.exists() and "q1" in json.loads(new.read_text(encoding="utf-8"))
    assert "differs" in err and "kept" in err
