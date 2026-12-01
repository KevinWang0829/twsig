"""The development runner (`pick develop`) and the `pick` command group: nothing past the design end is read,
every run is appended to the trial log, the CLI prints one line. The data are synthetic; the direction
functions are replaced by recording fakes (they have their own tests in test_pick_directions.py)."""
import json

import numpy as np
import pandas as pd
import pytest

from helpers import bars, bdays, make_db
from twsig import __main__ as cli
from twsig import config, panel
from twsig.daily import candidates
from twsig.pick import develop, directions, news, settings, sources_tpex_index, sources_us

DATES = bdays("2018-01-01", 250)                      # ends before 2018-12-31
CODES = ("1101", "1102", "1103", "1104", "1105", "1106")
LAST = settings.DESIGN[1]


@pytest.fixture
def world(tmp_path, monkeypatch):
    px = []
    for k, c in enumerate(CODES):
        px += bars(c, DATES, [20.0 + k + 0.05 * i for i in range(len(DATES))])
    idx = [(d, config.TR_INDEX, 1000.0 + i) for i, d in enumerate(DATES)]
    monkeypatch.setattr(config, "TWSE_DB", make_db(tmp_path, px=px, idx=idx))
    monkeypatch.setattr(settings, "TRIALS", tmp_path / "pick" / "trials.jsonl")
    calls = {"panel": [], "index": [], "us": [], "scores": []}

    real_panel, real_index = panel.load_panel, panel.load_index

    def spy_panel(db_path, asof=None, provisional=False):
        calls["panel"].append(asof)
        return real_panel(db_path, asof=asof, provisional=provisional)

    def spy_index(db_path, asof=None):
        calls["index"].append(asof)
        return real_index(db_path, asof=asof)

    def fake_us(db, asof=None):                       # ignores asof on purpose: develop must cut by itself
        calls["us"].append(asof)
        ix = pd.DatetimeIndex(pd.to_datetime(["2018-06-01", "2018-12-31", "2019-01-02", "2019-06-03"]))
        return pd.DataFrame({"NASDAQCOM": [1.0, 2.0, 3.0, 4.0]}, index=ix)

    def scorer(name):
        def f(P, data, params=None):
            calls["scores"].append((name, data, params))
            s = np.tile(np.arange(len(P.codes), 0, -1, dtype=float), (len(P.dates), 1))
            return pd.DataFrame(s, index=P.dates, columns=P.codes)
        return f

    monkeypatch.setattr(panel, "load_panel", spy_panel)
    monkeypatch.setattr(panel, "load_index", spy_index)
    monkeypatch.setattr(directions, "load_us", fake_us)
    monkeypatch.setattr(directions, "load_industry", lambda db, hist_db=None, codes=None: "INDUSTRY")
    def fake_counts(db, names, sessions):
        assert isinstance(sessions, pd.DatetimeIndex)                 # the real daily_counts needs timestamps
        return "COUNTS"
    monkeypatch.setattr(news, "daily_counts", fake_counts)
    monkeypatch.setattr(candidates, "names", lambda db: {"1101": "x"})
    for name in ("us_gap", "quiet_strength", "industry_lift"):
        monkeypatch.setattr(directions, name, scorer(name))
    return calls


def _log():
    return [json.loads(line) for line in settings.TRIALS.read_text(encoding="utf-8").splitlines()]


def test_develop_never_loads_past_the_design_end(world):
    for direction in ("us_gap", "quiet_strength", "industry_lift"):
        develop.run(direction, {}, "x")
    assert world["panel"] == [LAST] * 3
    assert world["index"] == [LAST] * 3
    assert world["us"] == [LAST]                       # only us_gap reads the US closes
    us = [d for n, d, p in world["scores"] if n == "us_gap"][0]
    assert us.index.max() <= pd.Timestamp(LAST)        # cut even though the loader ignored asof
    assert pd.Timestamp("2018-12-31") in us.index and len(us) == 2


def test_each_direction_gets_its_data_sample_and_params(world):
    develop.run("us_gap", {"look": 7}, "a")
    develop.run("quiet_strength", {}, "b")
    develop.run("industry_lift", {"lag": 4.0}, "c")
    by = {n: (d, p) for n, d, p in world["scores"]}
    assert by["us_gap"][1] == {**directions.US_GAP, "look": 7}
    assert by["quiet_strength"][0] == "COUNTS" and by["quiet_strength"][1] == directions.QUIET_STRENGTH
    assert by["industry_lift"][0] == "INDUSTRY" and by["industry_lift"][1] == {**directions.INDUSTRY_LIFT, "lag": 4}
    assert [r["sample"] for r in _log()] == [["2012-01-01", "2018-12-31"], ["2013-07-01", "2018-12-31"],
                                             ["2007-01-01", "2018-12-31"]]
    assert settings.US_DESIGN == ("2012-01-01", "2018-12-31")


def test_every_run_is_appended_to_the_trial_log(world):
    a = develop.run("industry_lift", {"lag": 3}, "first")
    develop.run("industry_lift", {}, "second 點")
    rows = _log()
    assert len(rows) == 2
    assert [r["note"] for r in rows] == ["first", "second 點"]
    r = rows[0]
    assert set(r) == {"time", "direction", "params", "note", "sample", "summary"}
    assert r["direction"] == "industry_lift" and r["params"] == directions.INDUSTRY_LIFT
    assert r["time"].endswith("+08:00") and pd.Timestamp(r["time"]).tzinfo is not None
    assert r["summary"] == a and r["summary"]["n_weeks"] > 0
    assert "點" in settings.TRIALS.read_text(encoding="utf-8")        # not escaped


def test_a_failed_run_writes_nothing_and_unknown_inputs_are_refused(world):
    with pytest.raises(ValueError):
        develop.run("industry_lift", {"nope": 1}, "x")
    with pytest.raises(KeyError):
        develop.run("momentum", {}, "x")
    assert not settings.TRIALS.exists()


def test_nan_in_the_summary_is_logged_as_null(world, monkeypatch):
    from twsig.pick import evaluate
    monkeypatch.setattr(evaluate, "summary", lambda w, s: {"n_weeks": 3, "mean_excess": float("nan"),
                                                           "t_excess": np.float64(1.5)})
    got = develop.run("industry_lift", {}, "x")
    assert got == {"n_weeks": 3, "mean_excess": None, "t_excess": 1.5}
    assert _log()[0]["summary"] == got


def test_cli_pick_develop_prints_one_line(world, capsys, monkeypatch):
    monkeypatch.setattr(cli.logging, "basicConfig", lambda **kw: None)
    assert cli.main(["pick", "develop", "industry_lift", "--param", "lag=4", "--param", "min_members=2.5",
                     "--note", "cli"]) == 1
    out = capsys.readouterr()
    # min_members must be an integer: refused on one line, nothing logged
    assert not settings.TRIALS.exists() and len(out.err.strip().splitlines()) == 1
    assert cli.main(["pick", "develop", "industry_lift", "--param", "lag=4", "--param", "min_members=2.0",
                     "--note", "cli"]) == 0
    out = capsys.readouterr().out
    lines = out.strip().splitlines()
    assert len(lines) == 1 and lines[0].startswith("develop: industry_lift ")
    summary = json.loads(lines[0].split(" ", 2)[2])
    assert summary["n_weeks"] > 0
    row = _log()[0]
    assert row["params"] == {"lag": 4, "min_members": 2} and row["note"] == "cli"
    assert all(isinstance(v, int) for v in row["params"].values())


def test_cli_pick_develop_needs_a_known_direction_and_a_note(world):
    with pytest.raises(SystemExit):
        cli.main(["pick", "develop", "momentum", "--note", "x"])
    with pytest.raises(SystemExit):
        cli.main(["pick", "develop", "us_gap"])
    with pytest.raises(SystemExit):
        cli.main(["pick", "develop", "us_gap", "--param", "look", "--note", "x"])


def test_cli_pick_data_runs_the_three_sources_in_order(tmp_path, monkeypatch, capsys):
    seen = []
    monkeypatch.setattr(sources_us, "run", lambda db: seen.append(("us", db)) or {"NASDAQCOM": 5, "missing": [],
                                                                                   "failed": []})
    monkeypatch.setattr(sources_tpex_index, "run", lambda db: seen.append(("tpex", db)) or {"rows": 7})
    monkeypatch.setattr(news, "update", lambda db, today: seen.append(("news", db, today)) or {"days": 2})
    assert cli.main(["pick", "data"]) == 0
    assert [s[0] for s in seen] == ["us", "tpex", "news"]
    assert seen[0][1] == settings.US_DB and seen[1][1] == settings.US_DB and seen[2][1] == settings.NEWS_DB
    assert seen[2][2] == cli._taipei_today()
    lines = capsys.readouterr().out.strip().splitlines()
    assert len(lines) == 3 and [ln.split(":")[1].strip().split(" ")[0] for ln in lines] == ["us", "tpex-index", "news"]


def test_cli_pick_data_continues_after_a_failed_source(monkeypatch, capsys):
    def boom(db):
        raise OSError("down")
    monkeypatch.setattr(sources_us, "run", boom)
    monkeypatch.setattr(sources_tpex_index, "run", lambda db: {"rows": 1})
    monkeypatch.setattr(news, "update", lambda db, today: {"days": 1})
    assert cli.main(["pick", "data"]) == 1
    cap = capsys.readouterr()
    assert len(cap.out.strip().splitlines()) == 2 and "FAILED" in cap.err


def test_cli_pick_data_fails_when_a_series_download_failed(monkeypatch, capsys):
    monkeypatch.setattr(sources_us, "run", lambda db: {"missing": [], "failed": ["VIXCLS"]})
    monkeypatch.setattr(sources_tpex_index, "run", lambda db: {"rows": 1})
    monkeypatch.setattr(news, "update", lambda db, today: {"days": 1})
    assert cli.main(["pick", "data"]) == 1
    assert len(capsys.readouterr().out.strip().splitlines()) == 3
