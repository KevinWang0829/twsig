"""The buy-back development runner and `timing rebuy develop`: parameter checks, the trial cap, the log line,
the threshold selection rule and the one-line CLI error. Synthetic databases only."""
import json
import subprocess
import sys

import pytest
from desk_helpers import PYTHONPATH_SRC
from test_timing_rebuy_model import db, rebound_closes, wavy_index

from twsig import __main__ as cli
from twsig.timing import rebuy_develop, rebuy_model, settings


@pytest.fixture
def log(tmp_path, monkeypatch):
    path = tmp_path / "timing" / "rebuy_trials.jsonl"
    monkeypatch.setattr(settings, "REBUY_TRIALS", path)
    return path


def write(path, *bugfix):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        for b in bugfix:
            f.write(json.dumps({"bugfix": b}) + "\n")


def test_unknown_param_refused(log):
    with pytest.raises(ValueError, match="unknown parameter 'x'"):
        rebuy_develop.run({"x": 1}, "n")
    assert not log.exists()


def test_bad_feature_name_refused(log):
    with pytest.raises(ValueError, match="nope"):
        rebuy_develop.run({"drop": "days,nope"}, "n")
    for bad in (4, 5.5, "60"):
        with pytest.raises(ValueError, match="label_days"):
            rebuy_develop.run({"label_days": bad}, "n")
    assert not log.exists()


def test_cap_counts_non_bugfix_only(log, tmp_path):
    write(log, *[None] * 6)
    with pytest.raises(ValueError, match="trial cap reached"):
        rebuy_develop.run({}, "n", db=tmp_path / "missing.db")
    write(log, None, None, None, None, None, "fix")
    with pytest.raises(Exception) as e:                      # allowed: it goes on to load the (missing) data
        rebuy_develop.run({}, "n", db=tmp_path / "missing.db")
    assert "cap" not in str(e.value)
    write(log, *[None] * 6)
    path = db(tmp_path, rebound_closes(), wavy_index())
    assert rebuy_develop.run({}, "n", bugfix="fix", db=path)["bugfix"] == "fix"


def test_run_appends_one_line_with_all_thresholds(log, tmp_path):
    path = db(tmp_path, rebound_closes(), wavy_index())
    res = rebuy_develop.run({"drop": "vol, r5"}, "first", db=path)
    lines = log.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    row = json.loads(lines[0])
    assert row == json.loads(json.dumps(res))
    assert set(row) == {"time", "params", "note", "bugfix", "n_events", "rows", "per_threshold", "selected",
                        "c1", "coef"}
    assert row["params"] == {"drop": "r5,vol", "label_days": 60}
    assert row["note"] == "first" and row["bugfix"] is None and row["n_events"] == 1 and row["rows"] > 0
    assert list(row["per_threshold"]) == [str(t) for t in settings.REBUY_THRESHOLDS]
    for r in row["per_threshold"].values():
        assert set(r) == {"n", "clusters", "d_mean", "d_t", "D_a", "D_b", "earlier", "ratio_a_med",
                          "ratio_b_med", "failed_share", "changed"}
    assert row["selected"]["threshold"] in settings.REBUY_THRESHOLDS and isinstance(row["c1"], bool)
    assert set(row["coef"]) == set(rebuy_model.FEATURES) - {"vol", "r5"}


def test_selection_rule():
    r = lambda t, da, db_: {"d_t": t, "D_a": da, "D_b": db_}
    # the dd filter drops 0.6 (best t but deeper than a - slack)
    d = {"0.5": r(1.0, -0.2, -0.2), "0.6": r(3.0, -0.2, -0.3), "0.7": r(2.0, -0.2, -0.21)}
    assert rebuy_develop.select(d) == (0.7, True)
    # a tie goes to the higher threshold
    d = {"0.5": r(2.0, -0.2, -0.2), "0.55": r(2.0, -0.2, -0.2), "0.6": r(1.0, -0.2, -0.2)}
    assert rebuy_develop.select(d) == (0.55, True)
    # none qualifies: the highest d_t overall, flagged
    d = {"0.5": r(1.0, -0.1, -0.3), "0.6": r(2.5, -0.1, -0.4)}
    assert rebuy_develop.select(d) == (0.6, False)
    # a missing d_t is lowest
    d = {"0.5": r(None, -0.1, -0.1), "0.6": r(-1.0, -0.1, -0.1)}
    assert rebuy_develop.select(d) == (0.6, True)


def test_cli_error_is_one_line(log, capsys):
    assert cli.main(["timing", "rebuy", "develop", "--param", "drop=nope", "--note", "x"]) == 1
    err = capsys.readouterr().err.strip().splitlines()
    assert len(err) == 1 and err[0].startswith("timing rebuy: ")
    assert cli.main(["timing", "rebuy", "develop", "--param", "bad=1", "--note", "x"]) == 1
    assert "timing rebuy: " in capsys.readouterr().err


def test_fast_commands_still_skip_pandas():
    code = ("import sys; from twsig import __main__ as m; m._timing_rebuy_develop; "
            "print('pandas' in sys.modules, 'twsig.timing.rebuy_develop' in sys.modules)")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=PYTHONPATH_SRC)
    assert out.stdout.split() == ["False", "False"], out.stderr
