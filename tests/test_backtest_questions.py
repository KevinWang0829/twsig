"""The four registered questions, their decision rules and the registered run (synthetic data only)."""
import json

import numpy as np
import pytest

from bt_helpers import make_market
from twsig import config
from twsig.backtest import engine, metrics, questions, spec

UP = np.inf
DOWN = -np.inf


def _q1_table(control, **rules):
    t = {spec.CONTROL: {"cagr": control, "mdd": -0.5}}
    for r in spec.EXIT_RULES:
        cagr, mdd = rules[r]
        t[r] = {"cagr": cagr, "mdd": mdd}
    return t


# ---------------- question 1 ----------------

def test_q1_picks_smallest_drawdown_among_rules_within_half_point():
    d = questions.decide_q1(_q1_table(0.10, T15=(0.097, -0.30), MA60=(0.096, -0.28), SPLIT=(0.090, -0.20)))
    assert d["selected"] == "MA60" and d["within_gap"] is True and d["cost_pp"] is None
    assert d["control"] == spec.CONTROL and d["control_cagr"] == 0.10
    assert d["threshold"] == 0.10 - spec.Q1_GAP
    assert [d["table"][r]["qualifies"] for r in spec.EXIT_RULES] == [True, True, False]
    assert d["table"]["T15"]["gap_cagr"] == 0.097 - 0.10


def test_q1_threshold_is_inclusive():
    at = 0.10 - spec.Q1_GAP
    d = questions.decide_q1(_q1_table(0.10, T15=(0.20, -0.30), MA60=(at, -0.10), SPLIT=(0.20, -0.29)))
    assert d["selected"] == "MA60" and d["table"]["MA60"]["qualifies"] is True
    below = np.nextafter(at, DOWN)
    d = questions.decide_q1(_q1_table(0.10, T15=(0.20, -0.30), MA60=(below, -0.10), SPLIT=(0.20, -0.29)))
    assert d["selected"] == "SPLIT" and d["table"]["MA60"]["qualifies"] is False


def test_q1_drawdown_closest_to_zero_wins():
    d = questions.decide_q1(_q1_table(0.10, T15=(0.11, -0.25), MA60=(0.11, np.nextafter(-0.25, UP)),
                                      SPLIT=(0.11, -0.40)))
    assert d["selected"] == "MA60"


def test_q1_falls_back_to_highest_return_and_reports_cost():
    d = questions.decide_q1(_q1_table(0.10, T15=(0.080, -0.10), MA60=(0.090, -0.30), SPLIT=(0.085, -0.05)))
    assert d["selected"] == "MA60" and d["within_gap"] is False
    assert d["cost_pp"] == (0.10 - 0.090) * 100
    assert not any(d["table"][r]["qualifies"] for r in spec.EXIT_RULES)


def test_q1_tie_order():
    d = questions.decide_q1(_q1_table(0.10, T15=(0.10, -0.2), MA60=(0.10, -0.2), SPLIT=(0.10, -0.2)))
    assert d["selected"] == "T15"
    d = questions.decide_q1(_q1_table(0.10, T15=(0.10, -0.3), MA60=(0.10, -0.2), SPLIT=(0.10, -0.2)))
    assert d["selected"] == "MA60"
    # fallback ties too
    d = questions.decide_q1(_q1_table(0.10, T15=(0.05, -0.1), MA60=(0.07, -0.2), SPLIT=(0.07, -0.05)))
    assert d["selected"] == "MA60" and d["within_gap"] is False


# ---------------- question 2 ----------------

def test_q2_needs_both_conditions():
    no = {"cagr": 0.0, "mdd": 0.0}
    yes = lambda c, m: {"cagr": c, "mdd": m}
    # both at their boundary: adopted
    d = questions.decide_q2(no, yes(spec.Q2_GAIN, -spec.Q2_DD))
    assert d["rebuy"] is True and d["gain_ok"] is True and d["drawdown_ok"] is True
    assert d["gain"] == spec.Q2_GAIN and d["deepening"] == spec.Q2_DD
    # gain just short
    d = questions.decide_q2(no, yes(np.nextafter(spec.Q2_GAIN, DOWN), -spec.Q2_DD))
    assert d["rebuy"] is False and d["gain_ok"] is False and d["drawdown_ok"] is True
    # drawdown just deeper than allowed
    d = questions.decide_q2(no, yes(spec.Q2_GAIN, np.nextafter(-spec.Q2_DD, DOWN)))
    assert d["rebuy"] is False and d["gain_ok"] is True and d["drawdown_ok"] is False
    # a shallower drawdown is fine
    d = questions.decide_q2(no, yes(0.05, 0.0))
    assert d["rebuy"] is True and d["deepening"] == 0.0


def test_q2_realistic_numbers():
    d = questions.decide_q2({"cagr": 0.08, "mdd": -0.30}, {"cagr": 0.09, "mdd": -0.305})
    assert d["rebuy"] is True
    d = questions.decide_q2({"cagr": 0.08, "mdd": -0.30}, {"cagr": 0.09, "mdd": -0.32})
    assert d["rebuy"] is False


# ---------------- question 4 ----------------

def _combos(main_cagr, main_mdd, other=(0.0, -0.01)):
    out = []
    for w in spec.SHARES:
        for tr in (False, True):
            c, m = (main_cagr, main_mdd) if (w == spec.Q4_MAIN_SHARE and tr) else other
            out.append({"share": w, "trend": tr, "cagr": c, "mdd": m})
    return out


def test_q4_main_combo_needs_return_and_half_drawdown():
    bench = {"cagr": 0.08, "mdd": -0.5}
    at_c, at_d = 0.08 - spec.Q4_GAP, -0.5 * spec.Q4_DD_RATIO
    j = questions.judge_q4(_combos(at_c, at_d), bench)
    assert j["main"]["share"] == spec.Q4_MAIN_SHARE and j["main"]["trend"] is True
    assert j["main"]["return_ok"] is True and j["main"]["drawdown_ok"] is True and j["main"]["passed"] is True
    assert j["main"]["dd_ratio"] == at_d / -0.5
    j = questions.judge_q4(_combos(np.nextafter(at_c, DOWN), at_d), bench)
    assert j["main"]["return_ok"] is False and j["main"]["drawdown_ok"] is True and j["main"]["passed"] is False
    j = questions.judge_q4(_combos(at_c, np.nextafter(at_d, DOWN)), bench)
    assert j["main"]["return_ok"] is True and j["main"]["drawdown_ok"] is False and j["main"]["passed"] is False


def test_q4_beats_is_strict_and_listed_for_every_combo():
    bench = {"cagr": 0.08, "mdd": -0.5}
    j = questions.judge_q4(_combos(0.08, -0.2, other=(np.nextafter(0.08, UP), -0.6)), bench)
    assert len(j["combos"]) == 2 * len(spec.SHARES)
    for c in j["combos"]:
        main = c["share"] == spec.Q4_MAIN_SHARE and c["trend"]
        assert c["beats"] is (not main)
        assert c["gap_cagr"] == c["cagr"] - 0.08 and c["dd_ratio"] == c["mdd"] / -0.5
    assert [(c["share"], c["trend"]) for c in j["combos"]] == [(w, t) for w in spec.SHARES for t in (False, True)]


def test_q4_does_not_judge_drawdown_when_trend_off():
    bench = {"cagr": 0.08, "mdd": -0.5}
    j = questions.judge_q4(_combos(0.09, -0.1, other=(0.09, -0.01)), bench)
    for c in j["combos"]:
        if c["trend"]:
            assert c["drawdown_ok"] is True
        else:
            assert c["drawdown_ok"] is None
        assert c["return_ok"] is True
    assert "passed" not in j["combos"][0]


def test_q4_requires_the_main_combo():
    with pytest.raises(ValueError):
        questions.judge_q4([{"share": 0.0, "trend": False, "cagr": 0.1, "mdd": -0.1}], {"cagr": 0.1, "mdd": -0.2})
    with pytest.raises(ValueError):          # w = 0.2 with the trend rule off is not the main combination
        questions.judge_q4([{"share": spec.Q4_MAIN_SHARE, "trend": False, "cagr": 0.1, "mdd": -0.1}],
                           {"cagr": 0.1, "mdd": -0.2})
    combos = list(reversed(_combos(0.2, -0.01, other=(0.0, -0.9))))
    j = questions.judge_q4(combos, {"cagr": 0.08, "mdd": -0.5})
    assert j["main"]["trend"] is True and j["main"]["cagr"] == 0.2 and j["main"]["passed"] is True


# ---------------- scenarios and the run ----------------

def _market(n=3200, seed=7):
    rng = np.random.default_rng(seed)
    k = 16
    closes = 40 * np.exp(np.cumsum(rng.normal(0.0004, 0.025, (n, k)), axis=0))
    closes[rng.random((n, k)) < 0.02] = np.nan                       # days without a trade
    stocks = {str(1101 + 7 * j): list(closes[:, j]) for j in range(k)}
    cand = {c: [int(d) for d in np.flatnonzero(rng.random(n) < 0.04)] for c in stocks}
    core = 50 * np.exp(np.cumsum(rng.normal(0.0003, 0.012, n)))
    core_open = core * (1 + rng.normal(0, 0.003, n))
    tr = 100 * np.exp(np.cumsum(rng.normal(0.0003, 0.012, n)))
    dates = list(make_market(n, start="2006-12-28").dates)
    months = sorted({d[:7] for d in dates})
    out_months = set(months[5::4])                                  # core in cash every fourth month
    trend_out = np.array([d[:7] in out_months for d in dates])
    m = make_market(n, core=core, stocks=stocks, cand=cand, start="2006-12-28", start_day=3,
                    core_open=core_open, tr=tr, trend_out=trend_out,
                    rebuy_ok=rng.random((n, k)) < 0.01)
    assert m.dates[m.start] == spec.START and m.dates[-1] > "2019-01-31"
    return m


@pytest.fixture(scope="module")
def market():
    return _market()


def test_scenario_key():
    assert questions.scenario_key(0.4, "T15", False, True) == "w=0.4,exit=T15,rebuy=0,trend=1"
    assert questions.scenario_key(0.0, "MA60", True, False) == "w=0,exit=MA60,rebuy=1,trend=0"


def test_run_scenario_shape_and_per_seed_audit(market):
    s = questions.run_scenario(market, 0.4, "T15", False, False, [0, 1, 2])
    assert set(s) == {"config", "n_runs", "seeds", "full", "p1", "p2", "counts", "per_seed"}
    assert s["config"] == {"share": 0.4, "exit_rule": "T15", "rebuy": False, "trend": False}
    assert s["n_runs"] == 3 and s["seeds"] == [0, 1, 2]
    for p in spec.PERIODS:
        assert set(s[p]) == set(metrics.SUMMARY_KEYS)
    assert set(s["counts"]) == {"buys", "sells", "halts", "switches"}
    r = engine.simulate(market, engine.Config(0.4, "T15", False, False, 1))
    one = metrics.summarize_periods(r.dates, r.value)["full"]
    assert s["per_seed"]["cagr"][1] == one["cagr"] and s["per_seed"]["mdd"][1] == one["mdd"]
    assert s["full"]["cagr"]["median"] == float(np.median(s["per_seed"]["cagr"]))
    assert s["full"]["mdd"]["p90"] == float(np.percentile(s["per_seed"]["mdd"], 90))


def test_w0_scenario_runs_once(market, monkeypatch):
    calls = []
    real = engine.simulate
    monkeypatch.setattr(questions.engine, "simulate", lambda m, cfg, **kw: calls.append(cfg) or real(m, cfg, **kw))
    s = questions.run_scenario(market, 0.0, "T15", False, True, [5, 6, 7])
    assert len(calls) == 1 and s["n_runs"] == 1 and s["seeds"] == [5]
    r = real(market, engine.Config(0.0, "T15", False, True, 5))
    one = metrics.summarize_periods(r.dates, r.value)
    assert s["single"]["full"] == one["full"] and s["single"]["counts"] == r.counts
    assert s["full"]["cagr"]["median"] == one["full"]["cagr"]


def test_core_benchmark_is_the_closed_formula(market):
    dates, v = questions.core_benchmark(market)
    i = market.start
    assert dates == market.dates[i:]
    assert v[0] == (1.0 - config.FEE) / market.core_open[i] * market.core_close[i]
    assert np.allclose(v, (1.0 - config.FEE) * market.core_close[i:] / market.core_open[i], rtol=0, atol=1e-15)


def test_tr_benchmark_is_based_at_the_close_before_the_start(market):
    b = questions.benchmarks(market)
    i = market.start
    days = (np.datetime64(market.dates[-1]) - np.datetime64(spec.START)).astype(int)
    exp = (market.tr[-1] / market.tr[i - 1]) ** (365.25 / days) - 1
    assert b["tr_index"]["full"]["cagr"] == pytest.approx(exp, rel=1e-13)
    assert set(b) == {"0050", "tr_index"} and set(b["0050"]) == set(spec.PERIODS)


def test_tr_benchmark_needs_a_close_before_the_start():
    m = make_market(400, core=100.0, start="2007-01-02", start_day=0)
    with pytest.raises(ValueError):
        questions.benchmarks(m)


def test_run_all_refuses_without_registration(tmp_path, monkeypatch, market):
    monkeypatch.setattr(spec, "REGISTRATION", tmp_path / "missing.md")
    out = tmp_path / "r.json"
    with pytest.raises(RuntimeError):
        questions.run_all(market, out, seeds=[0], allow_short=True)
    assert not out.exists()


def test_run_all_sanity_check_raises_on_a_wrong_benchmark(tmp_path, monkeypatch, market):
    real = questions.core_benchmark

    def wrong(m):
        d, v = real(m)
        return d, v * (1.0 + 1e-9)
    monkeypatch.setattr(questions, "core_benchmark", wrong)
    out = tmp_path / "r.json"
    with pytest.raises(RuntimeError, match="0050"):
        questions.run_all(market, out, seeds=[0], allow_short=True)
    assert not out.exists()


TOP_KEYS = {"asof", "start", "commit", "seeds", "periods", "benchmarks", "sanity", "scenarios", "q1", "q2", "q3", "q4"}


SEEDS = [0, 1, 2, 3, 4]


@pytest.fixture(scope="module")
def two_runs(tmp_path_factory, market):
    d = tmp_path_factory.mktemp("run")
    a = questions.run_all(market, d / "a.json", seeds=SEEDS, allow_short=True)
    b = questions.run_all(market, d / "b.json", seeds=SEEDS, allow_short=True)
    return a, b, (d / "a.json").read_bytes(), (d / "b.json").read_bytes()


def _drop_commit(raw):
    x = json.loads(raw)
    x.pop("commit")
    return x


def test_run_all_is_deterministic_on_a_synthetic_market(two_runs):
    a, b, ra, rb = two_runs
    assert _drop_commit(ra) == _drop_commit(rb)
    lines_a = [ln for ln in ra.decode().splitlines() if not ln.lstrip().startswith('"commit"')]
    lines_b = [ln for ln in rb.decode().splitlines() if not ln.lstrip().startswith('"commit"')]
    assert lines_a == lines_b
    assert json.loads(ra) == a                     # the returned dict is what was written (floats round-trip)


def test_run_all_json_structure(two_runs, market):
    a, _, raw, _ = two_runs
    assert set(a) == TOP_KEYS
    assert a["asof"] == market.dates[-1] and a["start"] == spec.START and a["seeds"] == SEEDS
    assert isinstance(a["commit"], str) and a["commit"]
    assert a["periods"] == {k: list(v) for k, v in spec.PERIODS.items()}
    assert a["sanity"]["max_abs_diff"] <= a["sanity"]["tolerance"] == questions.SANITY_TOL
    for b in a["benchmarks"].values():
        for p in spec.PERIODS:
            assert set(b[p]) == set(metrics.SUMMARY_KEYS)
    sel, rb = a["q1"]["selected"], a["q2"]["rebuy"]
    keys = {questions.scenario_key(spec.Q1_SHARE, r, False, False) for r in spec.EXIT_RULES + (spec.CONTROL,)}
    keys.add(questions.scenario_key(spec.Q1_SHARE, sel, True, False))
    keys |= {questions.scenario_key(w, sel, rb, t) for w in spec.SHARES for t in (False, True)}
    assert set(a["scenarios"]) == keys
    for k, s in a["scenarios"].items():
        w = s["config"]["share"]
        assert s["n_runs"] == (1 if w == 0 else len(SEEDS))
        assert ("single" in s) is (w == 0)
        assert len(s["per_seed"]["cagr"]) == len(s["per_seed"]["mdd"]) == s["n_runs"]
        assert questions.scenario_key(**s["config"]) == k
    assert set(a["q1"]) == {"scenarios", "control", "control_cagr", "threshold", "table", "selected",
                            "within_gap", "cost_pp"}
    assert set(a["q2"]) == {"exit_rule", "scenarios", "no", "yes", "gain", "deepening", "gain_ok",
                            "drawdown_ok", "rebuy"}
    assert set(a["q3"]) == {"exit_rule", "rebuy", "off", "on"}
    for side in ("off", "on"):
        q = a["q3"][side]
        assert set(q) == {"scenario", "full", "p1", "p2", "counts", "switches"}
        assert q["switches"]["full"] == q["switches"]["p1"] + q["switches"]["p2"] == q["counts"]["switches"]
    assert a["q3"]["off"]["switches"]["full"] == 0 and a["q3"]["on"]["switches"]["full"] > 0
    assert set(a["q4"]) == {"exit_rule", "rebuy", "bench", "combos", "main"}
    assert set(a["q4"]["main"]) == {"share", "trend", "scenario", "cagr", "mdd", "gap_cagr", "dd_ratio",
                                    "return_ok", "drawdown_ok", "passed"}
    for c in a["q4"]["combos"]:
        assert set(c) == {"share", "trend", "scenario", "cagr", "mdd", "gap_cagr", "dd_ratio", "beats",
                          "return_ok", "drawdown_ok"}
    # wiring from the scenarios to the decisions
    sc = a["scenarios"]
    med = lambda key: {"cagr": sc[key]["full"]["cagr"]["median"], "mdd": sc[key]["full"]["mdd"]["median"]}
    for k, s in sc.items():                    # the market makes medians and tails differ
        if s["config"]["share"] > 0:
            for x in ("cagr", "mdd"):
                assert s["full"][x]["p10"] != s["full"][x]["median"] != s["full"][x]["p90"], (k, x)
    for r, key in a["q1"]["scenarios"].items():
        assert sc[key]["config"] == {"share": spec.Q1_SHARE, "exit_rule": r, "rebuy": False, "trend": False}
        row = a["q1"]["table"][r]
        assert {"cagr": row["cagr"], "mdd": row["mdd"]} == med(key)
    assert a["q1"]["control_cagr"] == med(a["q1"]["scenarios"][spec.CONTROL])["cagr"]
    q2 = a["q2"]
    assert q2["exit_rule"] == sel
    assert sc[q2["scenarios"]["no"]]["config"] == {"share": spec.Q1_SHARE, "exit_rule": sel, "rebuy": False,
                                                  "trend": False}
    assert sc[q2["scenarios"]["yes"]]["config"] == {"share": spec.Q1_SHARE, "exit_rule": sel, "rebuy": True,
                                                   "trend": False}
    assert q2["no"] == med(q2["scenarios"]["no"]) and q2["yes"] == med(q2["scenarios"]["yes"])
    assert q2["no"] != q2["yes"]
    assert a["q4"]["bench"] == {"cagr": a["benchmarks"]["0050"]["full"]["cagr"],
                                "mdd": a["benchmarks"]["0050"]["full"]["mdd"]}
    assert a["q4"]["bench"] != {"cagr": a["benchmarks"]["tr_index"]["full"]["cagr"],
                                "mdd": a["benchmarks"]["tr_index"]["full"]["mdd"]}
    for c in a["q4"]["combos"] + [a["q4"]["main"]]:
        cfg = sc[c["scenario"]]["config"]
        assert (cfg["share"], cfg["trend"], cfg["exit_rule"], cfg["rebuy"]) == (c["share"], c["trend"], sel, rb)
        assert {"cagr": c["cagr"], "mdd": c["mdd"]} == med(c["scenario"])
    for side, trend in (("off", False), ("on", True)):
        q = a["q3"][side]
        assert sc[q["scenario"]]["config"] == {"share": 0.0, "exit_rule": sel, "rebuy": rb, "trend": trend}
        for p in spec.PERIODS:
            assert q[p] == sc[q["scenario"]]["single"][p]
    # the w = 0, trend-off combination is the 0050 benchmark
    c0 = a["q4"]["combos"][0]
    assert (c0["share"], c0["trend"]) == (0.0, False)
    assert c0["cagr"] == pytest.approx(a["benchmarks"]["0050"]["full"]["cagr"], abs=1e-12)
    assert b"NaN" not in raw and b"Infinity" not in raw


def test_run_all_refuses_a_market_not_ending_on_the_cutoff(tmp_path, market):
    assert market.dates[-1] != spec.ASOF
    out = tmp_path / "r.json"
    with pytest.raises(ValueError, match=spec.ASOF):
        questions.run_all(market, out, seeds=[0])
    assert not out.exists()
