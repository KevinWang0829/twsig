import logging
import sys

from twsig import __main__ as cli
from twsig import config, datacheck
from twsig.studies import report


def _capture(monkeypatch):
    seen = {}
    monkeypatch.setattr(cli.logging, "basicConfig", lambda **kw: seen.setdefault("logging", kw))
    monkeypatch.setattr(datacheck, "run_check", lambda *a, **kw: seen.setdefault("check", (a, kw)) and [])
    monkeypatch.setattr(report, "run", lambda *a, **kw: seen.setdefault("reproduce", a))
    return seen


def test_logging_goes_to_stderr_with_timestamps(monkeypatch):
    seen = _capture(monkeypatch)
    cli.main(["check", "--market", "tpex"])
    kw = seen["logging"]
    assert kw["stream"] is sys.stderr and kw["level"] == logging.INFO and "%(asctime)s" in kw["format"]


def test_check_command(monkeypatch):
    seen = _capture(monkeypatch)
    cli.main(["check", "--market", "tpex"])           # stubbed: never touches data/tpex.db
    a, kw = seen["check"]
    assert a == ("tpex", config.TPEX_DB, config.REPORTS / "資料驗收.md") and kw == {"asof": None}   # all data
    seen.clear()
    cli.main(["check", "--market", "twse", "--asof", "all"])
    assert seen["check"][1] == {"asof": None}
    seen.clear()
    cli.main(["check", "--market", "twse", "--asof", config.SPIKE_ASOF])
    assert seen["check"][1] == {"asof": config.SPIKE_ASOF}


def test_reproduce_command(monkeypatch, tmp_path):
    seen = _capture(monkeypatch)
    monkeypatch.setattr(config, "DERIVED", tmp_path)
    (tmp_path / "reproduce.json").write_text('{"all_match": true}', encoding="utf-8")
    assert cli.main(["reproduce"]) == 0
    assert seen["reproduce"] == (config.TWSE_DB, config.REPORTS / "重現結果.md", tmp_path / "reproduce.json")


def _fake_update(monkeypatch, tmp_path, fail=()):
    """update.run stubbed per market; the databases are temporary files."""
    from twsig import db, update
    paths = {"twse": tmp_path / "tw.db", "tpex": tmp_path / "tpex.db"}
    monkeypatch.setattr(cli, "_db_path", lambda m: paths[m])
    monkeypatch.setattr(cli.logging, "basicConfig", lambda **kw: None)
    ran = []

    def run(path, end=None):
        market = next(m for m, p in paths.items() if p == path)
        ran.append(market)
        if market in fail:
            raise RuntimeError("source down")
        con = db.connect(path, market)
        con.execute("INSERT OR REPLACE INTO meta VALUES('complete_through', '2026-11-27')")
        con.commit()
        con.close()
        return {"px": 1}
    monkeypatch.setattr(update, "run", run)
    return ran


def test_update_all_attempts_both_markets_even_if_the_first_fails(monkeypatch, tmp_path, capsys):
    ran = _fake_update(monkeypatch, tmp_path, fail=("twse",))
    assert cli.main(["update", "--market", "all"]) == 1
    c = capsys.readouterr()
    assert ran == ["twse", "tpex"]
    assert "update: twse: FAILED (RuntimeError)" in c.err and "1 market(s) failed: twse" in c.err
    assert "update: tpex: ok; complete_through 2026-11-27" in c.out and "source down" not in c.out


def test_update_all_succeeds_with_both_complete_through_lines(monkeypatch, tmp_path, capsys):
    ran = _fake_update(monkeypatch, tmp_path)
    assert cli.main(["update", "--market", "all"]) == 0
    c = capsys.readouterr()
    assert ran == ["twse", "tpex"] and c.err == ""
    assert "update: twse: ok; complete_through 2026-11-27" in c.out
    assert "update: tpex: ok; complete_through 2026-11-27" in c.out
    assert cli.main(["update", "--market", "tpex"]) == 0 and ran[-1] == "tpex"


def test_check_exits_non_zero_when_something_is_unexplained(monkeypatch, capsys):
    _capture(monkeypatch)
    monkeypatch.setattr(datacheck, "run_check", lambda *a, **kw: ["2020-04-06 1101: 尚未查明"])
    assert cli.main(["check", "--market", "twse"]) == 1
    err = capsys.readouterr().err
    assert "2020-04-06 1101" in err


def test_check_exits_zero_when_everything_is_explained(monkeypatch):
    _capture(monkeypatch)
    assert cli.main(["check", "--market", "twse"]) == 0


# ---------------- backtest ----------------

def _backtest(monkeypatch, tmp_path, result, last=None):
    """Stub the loaders, build and run_all: the real database is never opened."""
    import json
    from types import SimpleNamespace
    from twsig import panel
    from twsig.backtest import market, questions, spec
    seen = {}
    monkeypatch.setattr(cli.logging, "basicConfig", lambda **kw: None)
    monkeypatch.setattr(config, "REPORTS", tmp_path)
    monkeypatch.setattr(panel, "load_panel", lambda path, **kw: seen.setdefault("panel", (path, kw)) and "P")
    monkeypatch.setattr(panel, "load_index", lambda path, **kw: seen.setdefault("index", (path, kw)) and "I")
    fake = SimpleNamespace(dates=["2007-01-02", last or spec.ASOF])
    monkeypatch.setattr(market, "build", lambda P, idx: seen.setdefault("build", (P, idx)) and fake)

    def run_all(m, out):
        seen.setdefault("out", []).append(out)
        out.write_text(json.dumps(result, sort_keys=True), encoding="utf-8")
        return result
    monkeypatch.setattr(questions, "run_all", run_all)
    from twsig.backtest import report as bt_report
    monkeypatch.setattr(bt_report, "write", lambda res, path: seen.setdefault("report", []).append((res, path)))
    return seen


def test_backtest_command_writes_the_result(monkeypatch, tmp_path):
    from twsig.backtest import spec
    seen = _backtest(monkeypatch, tmp_path, {"commit": "c1", "a": 1})
    assert cli.main(["backtest"]) == 0
    assert seen["panel"] == (config.TWSE_DB, {"asof": spec.ASOF})
    assert seen["index"] == (config.TWSE_DB, {"asof": spec.ASOF})
    assert seen["build"] == ("P", "I")
    assert seen["out"] == [tmp_path / "回測結果.json"]
    assert (tmp_path / "回測結果.json").exists() and not (tmp_path / "回測結果.new.json").exists()
    assert seen["report"] == [({"commit": "c1", "a": 1}, tmp_path / "回測報告.md")]


def test_backtest_identical_apart_from_commit_leaves_the_file(monkeypatch, tmp_path):
    target = tmp_path / "回測結果.json"
    target.write_text('{"a": 1, "commit": "old"}', encoding="utf-8")
    seen = _backtest(monkeypatch, tmp_path, {"commit": "new", "a": 1})
    assert cli.main(["backtest"]) == 0
    assert target.read_text(encoding="utf-8") == '{"a": 1, "commit": "old"}'
    assert not (tmp_path / "回測結果.new.json").exists()
    assert seen["report"] == [({"a": 1, "commit": "old"}, tmp_path / "回測報告.md")]    # from the kept file


def test_backtest_never_overwrites_a_different_result(monkeypatch, tmp_path, capsys):
    target = tmp_path / "回測結果.json"
    target.write_text('{"a": 1, "b": {"x": 1, "y": 2}, "commit": "old"}', encoding="utf-8")
    seen = _backtest(monkeypatch, tmp_path, {"commit": "new", "a": 1, "b": {"x": 1, "y": 3}, "c": 0})
    assert cli.main(["backtest"]) == 1
    assert target.read_text(encoding="utf-8") == '{"a": 1, "b": {"x": 1, "y": 2}, "commit": "old"}'
    new = tmp_path / "回測結果.new.json"
    assert seen["out"] == [new] and new.exists()
    err = capsys.readouterr().err
    assert "b.y" in err and "c" in err and "b.x" not in err and "commit" not in err
    assert "report" not in seen                                  # no report from a result that differs


def test_backtest_refuses_data_not_ending_on_the_registered_cutoff(monkeypatch, tmp_path):
    seen = _backtest(monkeypatch, tmp_path, {"commit": "c", "a": 1}, last="2026-11-25")
    assert cli.main(["backtest"]) == 1
    assert "out" not in seen and not (tmp_path / "回測結果.json").exists() and "report" not in seen


def test_backtest_unreadable_existing_result_is_kept(monkeypatch, tmp_path, capsys):
    target = tmp_path / "回測結果.json"
    target.write_bytes(b'{"a": 1, "commit": ')                 # truncated JSON
    seen = _backtest(monkeypatch, tmp_path, {"commit": "new", "a": 1})
    assert cli.main(["backtest"]) == 1
    assert target.read_bytes() == b'{"a": 1, "commit": '
    new = tmp_path / "回測結果.new.json"
    assert seen["out"] == [new] and new.exists()
    err = capsys.readouterr().err.strip().splitlines()
    assert len(err) == 1 and "cannot read" in err[0] and str(new) in err[0]
    assert "Traceback" not in err[0] and "replacing" not in err[0]
    assert "report" not in seen


def test_backtest_existing_new_file_is_replaced_and_said(monkeypatch, tmp_path, capsys):
    target = tmp_path / "回測結果.json"
    target.write_bytes(b"\xff\xfe not utf-8")
    new = tmp_path / "回測結果.new.json"
    new.write_text("stale", encoding="utf-8")
    _backtest(monkeypatch, tmp_path, {"commit": "new", "a": 2})
    assert cli.main(["backtest"]) == 1
    assert target.read_bytes() == b"\xff\xfe not utf-8"
    assert '"a": 2' in new.read_text(encoding="utf-8")
    err = capsys.readouterr().err
    assert "cannot read" in err and "replacing the earlier one" in err
    # the same note on a differing (readable) result
    target.write_text('{"a": 1, "commit": "old"}', encoding="utf-8")
    assert cli.main(["backtest"]) == 1
    err = capsys.readouterr().err
    assert "differs: a" in err and "replacing the earlier one" in err


def test_backtest_report_only_renders_from_the_file_without_data(monkeypatch, tmp_path):
    def boom(*a, **kw):
        raise AssertionError("must not load or run anything")
    seen = _backtest(monkeypatch, tmp_path, {"commit": "x"})
    from twsig import panel
    from twsig.backtest import market, questions
    for mod, name in ((panel, "load_panel"), (panel, "load_index"), (market, "build"), (questions, "run_all")):
        monkeypatch.setattr(mod, name, boom)
    (tmp_path / "回測結果.json").write_text('{"a": 7, "commit": "c"}', encoding="utf-8")
    assert cli.main(["backtest", "--report-only"]) == 0
    assert seen["report"] == [({"a": 7, "commit": "c"}, tmp_path / "回測報告.md")]


def test_backtest_report_only_without_a_result_file(monkeypatch, tmp_path, capsys):
    seen = _backtest(monkeypatch, tmp_path, {"commit": "x"})
    assert cli.main(["backtest", "--report-only"]) == 1
    assert "report" not in seen and "out" not in seen
    assert "cannot read" in capsys.readouterr().err
