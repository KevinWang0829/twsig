"""The timing development runner and `timing develop`: nothing past the design end is read, every run is
appended to the trial log, the caps refuse before anything is read, the CLI prints one line. Loaders, rules and
the harness are replaced by recording fakes (they have their own tests)."""
import json
import subprocess
import sys

import pandas as pd
import pytest

from desk_helpers import PYTHONPATH_SRC
from twsig import __main__ as cli
from twsig import config, panel
from twsig.pick import directions
from twsig.pick import settings as pick_settings
from twsig.timing import core, develop, rules, settings, state, trades

LAST = settings.DESIGN[1]
SUMMARY = {"n": 5, "d_mean": 0.01, "d_t": float("nan"), "R_base": 0.1}


@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "TRIALS", tmp_path / "timing" / "trials.jsonl")
    calls = {"panel": [], "index": [], "us": [], "macro": [], "rule": [], "compare": [], "core": []}

    def load_panel(db, asof=None, provisional=False):
        calls["panel"].append(asof)
        return "P"

    def load_index(db, asof=None):
        calls["index"].append(asof)
        ix = pd.DatetimeIndex(pd.to_datetime(["2018-06-01", "2018-12-31", "2019-01-02"]))
        df = pd.DataFrame({config.TR_INDEX: [1.0, float("nan"), 3.0]}, index=ix)
        return df[df.index <= asof]                   # like the real loader

    def load_us(db, asof=None):                       # ignores asof on purpose: develop must cut by itself
        calls["us"].append(asof)
        ix = pd.DatetimeIndex(pd.to_datetime(["2018-06-01", "2018-12-31", "2019-01-02"]))
        return pd.DataFrame({"X": [1.0, 2.0, 3.0]}, index=ix)

    def load_macro(db, asof=None):
        calls["macro"].append(asof)
        ix = pd.DatetimeIndex(pd.to_datetime(["2018-06-01", "2018-12-31", "2019-01-02"]))
        return pd.DataFrame({"VIXCLS": [10.0, 11.0, 12.0]}, index=ix)

    def fake_rule(name):
        def f(P, *args):
            calls["rule"].append((name, args[:-1], args[-1]))
            return "RULE-" + name
        return f

    def compare(P, index, rule, samples):
        calls["compare"].append((rule, samples))
        return "DF"

    def run_core(tr, macro, params, periods):
        calls["core"].append((tr, macro, params, periods))
        return {"design": {"rule": {"cagr": 0.05, "mdd": -0.3, "switches": 4},
                           "hold": {"cagr": float("nan"), "mdd": -0.5, "switches": 0}}}

    monkeypatch.setattr(panel, "load_panel", load_panel)
    monkeypatch.setattr(panel, "load_index", load_index)
    monkeypatch.setattr(directions, "load_us", load_us)
    monkeypatch.setattr(state, "load_macro", load_macro)
    for name in ("rev_hold", "panic", "gate", "us_night", "rel_break", "confirm"):
        monkeypatch.setattr(rules, name, fake_rule(name))
    monkeypatch.setattr(trades, "compare", compare)
    monkeypatch.setattr(trades, "summary", lambda df, sample: dict(SUMMARY))
    monkeypatch.setattr(core, "run", run_core)
    return calls


def _log():
    return [json.loads(x) for x in settings.TRIALS.read_text(encoding="utf-8").splitlines()]


def test_develop_never_loads_past_the_design_end(world):
    for direction in develop.DIRECTIONS:
        develop.run(direction, {}, "x")
    assert world["panel"] == [LAST] * 6 and world["index"] == [LAST] * 7     # core needs only the index
    assert world["us"] == [LAST]                                              # only us_night reads US closes
    assert world["macro"] == [LAST] * 3                                       # panic, gate, core
    (_, us_args, _), = [r for r in world["rule"] if r[0] == "us_night"]
    assert us_args[0].index.max() <= pd.Timestamp(LAST) and len(us_args[0]) == 2
    macro = [r[1][0] for r in world["rule"] if r[0] == "panic"][0]
    assert macro.index.max() <= pd.Timestamp(LAST)
    tr, cmacro, _, _ = world["core"][0]
    assert tr.index.max() == pd.Timestamp("2018-06-01") and tr.notna().all()   # NaN dropped, nothing after the cut
    assert cmacro.index.max() <= pd.Timestamp(LAST)


def test_develop_runs_the_two_new_directions(world):
    develop.run("rel_break", {"days": 20}, "a")
    develop.run("confirm", {}, "b")
    assert [c[1] for c in world["compare"]] == [{"design": settings.DESIGN}] * 2
    (_, (ix,), rp), = [r for r in world["rule"] if r[0] == "rel_break"]
    assert ix.index.max() <= pd.Timestamp(LAST) and len(ix) == 2          # the cut index, nothing after 2018-12-31
    assert rp == {"days": 20, "floor": 0.25}
    (_, _, cp), = [r for r in world["rule"] if r[0] == "confirm"]
    assert cp == {"days": 3}
    rows = _log()
    assert [r["direction"] for r in rows] == ["rel_break", "confirm"]
    assert all(r["sample"] == ["2007-01-01", "2018-12-31"] for r in rows)
    with pytest.raises(ValueError):
        develop.run("confirm", {"days": 1}, "c")
    assert len(_log()) == 2 and len(world["panel"]) == 2                  # refused before anything was loaded


def test_samples_and_params_per_direction(world):
    develop.run("us_night", {"move": 0.03}, "a")
    develop.run("rev_hold", {"ratio": 2}, "b")
    develop.run("core", {"freq": "monthly"}, "c")
    assert [c[1] for c in world["compare"]] == [{"design": settings.US_DESIGN}, {"design": settings.DESIGN}]
    assert world["core"][0][3] == {"design": settings.DESIGN}
    rows = _log()
    assert rows[0]["sample"] == ["2012-01-01", "2018-12-31"] and rows[1]["sample"] == ["2007-01-01", "2018-12-31"]
    assert rows[0]["params"] == {**rules.US_NIGHT, "move": 0.03}
    assert rows[1]["params"] == {"ratio": 2.0, "floor": 0.25}
    assert rows[2]["params"] == {**core.CORE, "freq": "monthly"}
    assert world["core"][0][2] == rows[2]["params"]


def test_every_run_is_appended_to_the_trial_log(world):
    a = develop.run("gate", {"vix": 25}, "first")
    develop.run("panic", {"mode": "early"}, "second 點")
    rows = _log()
    assert [r["note"] for r in rows] == ["first", "second 點"]
    r = rows[0]
    assert set(r) == {"time", "direction", "params", "note", "sample", "summary"}
    assert r["direction"] == "gate" and r["params"] == {"vix": 25.0, "rate": "none"}
    assert r["time"].endswith("+08:00") and pd.Timestamp(r["time"]).tzinfo is not None
    assert r["summary"] == a == {"n": 5, "d_mean": 0.01, "d_t": None, "R_base": 0.1}     # NaN as null
    assert rows[1]["params"]["mode"] == "early"
    assert "點" in settings.TRIALS.read_text(encoding="utf-8")


def test_core_summary_is_the_design_entry(world):
    got = develop.run("core", {}, "x")
    assert got["rule"] == {"cagr": 0.05, "mdd": -0.3, "switches": 4} and got["hold"]["cagr"] is None


def test_bad_inputs_write_nothing_and_load_nothing(world):
    for direction, params in (("gate", {"nope": 1}), ("panic", {"mode": "sideways"}), ("core", {"back": 40})):
        with pytest.raises(ValueError):
            develop.run(direction, params, "x")
    with pytest.raises(KeyError):
        develop.run("momentum", {}, "x")
    assert not settings.TRIALS.exists() and world["panel"] == [] and world["index"] == []


def test_develop_refuses_past_the_cap(world):
    for i in range(settings.CAP_PER_DIRECTION):
        develop.run("gate", {"vix": 20 + i}, f"n{i}")
    before = settings.TRIALS.read_text(encoding="utf-8")
    loads = len(world["panel"])
    with pytest.raises(RuntimeError, match="gate"):
        develop.run("gate", {}, "ninth")
    develop.run("panic", {}, "other direction still fine")
    assert len(world["panel"]) == loads + 1                       # the refused run loaded nothing
    assert settings.TRIALS.read_text(encoding="utf-8").startswith(before)


def test_develop_refuses_past_the_total_cap(world):
    rows = [json.dumps({"direction": d}) for d in ("rev_hold", "panic", "gate", "us_night", "core") * 8]
    settings.TRIALS.parent.mkdir(parents=True)
    settings.TRIALS.write_text("\n".join(rows) + "\n", encoding="utf-8")
    assert len(rows) == settings.CAP_TOTAL
    # every direction is at 8 here: swap the last row for another direction to hit only the total cap
    settings.TRIALS.write_text("\n".join(rows[:-1] + [json.dumps({"direction": "other"})]) + "\n", encoding="utf-8")
    with pytest.raises(RuntimeError, match="40"):
        develop.run("core", {}, "x")
    assert world["index"] == [] and len(settings.TRIALS.read_text(encoding="utf-8").splitlines()) == 40


def test_missing_trial_log_counts_as_zero(world):
    assert not settings.TRIALS.exists()
    develop.run("rev_hold", {}, "x")
    assert len(_log()) == 1


def test_cli_timing_develop_prints_one_line(world, capsys, monkeypatch):
    monkeypatch.setattr(cli.logging, "basicConfig", lambda **kw: None)
    assert cli.main(["timing", "develop", "panic", "--param", "mode=early", "--param", "fast=10",
                     "--param", "level=28.5", "--note", "cli"]) == 0
    lines = capsys.readouterr().out.strip().splitlines()
    assert len(lines) == 1 and lines[0].startswith("develop: panic ")
    assert json.loads(lines[0].split(" ", 2)[2])["n"] == 5
    assert _log()[0]["params"] == {"mode": "early", "level": 28.5, "floor": 0.25, "fast": 10}
    assert cli.main(["timing", "develop", "core", "--param", "rate=hiking", "--param", "freq=monthly",
                     "--note", "c"]) == 0
    assert _log()[1]["params"]["rate"] == "hiking"


def test_cli_timing_develop_refusals_are_one_line_and_exit_1(world, capsys, monkeypatch):
    monkeypatch.setattr(cli.logging, "basicConfig", lambda **kw: None)
    assert cli.main(["timing", "develop", "gate", "--param", "nope=1", "--note", "x"]) == 1
    err = capsys.readouterr().err
    assert len(err.strip().splitlines()) == 1 and err.startswith("timing develop: ")
    assert not settings.TRIALS.exists()
    settings.TRIALS.parent.mkdir(parents=True)
    settings.TRIALS.write_text("".join(json.dumps({"direction": "gate"}) + "\n" for _ in range(8)), encoding="utf-8")
    assert cli.main(["timing", "develop", "gate", "--note", "x"]) == 1
    err = capsys.readouterr().err
    assert len(err.strip().splitlines()) == 1 and err.startswith("timing develop: ")


def test_cli_timing_develop_needs_a_known_direction_and_a_note(world):
    with pytest.raises(SystemExit):
        cli.main(["timing", "develop", "momentum", "--note", "x"])
    with pytest.raises(SystemExit):
        cli.main(["timing", "develop", "gate"])
    with pytest.raises(SystemExit):
        cli.main(["timing", "develop", "gate", "--param", "vix", "--note", "x"])


def test_timing_command_does_not_import_pandas_at_startup():
    code = ("import sys; from twsig.__main__ import main\n"
            "try:\n    main(['timing', 'develop', 'gate'])\nexcept SystemExit: pass\n"
            "print('PANDAS' if 'pandas' in sys.modules or 'numpy' in sys.modules else 'CLEAN', file=sys.stderr)")
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=PYTHONPATH_SRC)
    assert r.stderr.strip().endswith("CLEAN"), r.stderr
