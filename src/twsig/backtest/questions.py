"""The four registered questions of the full backtest and the registered run
(registrations/完整回測登記.md, 指標 and 四個問題的判定).

Scenario comparisons are median minus median: each metric's median over that scenario's own runs
(a w = 0 scenario is a single deterministic run whose value stands for the median). Verdicts use only
full-period medians. Every threshold is the literal registered form (e.g. "cagr >= control - gap").

JSON policy of run_all: JSON-native types only, sorted keys, indent 1, UTF-8, no NaN/Infinity;
floats are written by Python's float repr (shortest string that round-trips exactly).
"""
from __future__ import annotations

import json
import logging
import subprocess
from pathlib import Path

import numpy as np

from twsig import config
from twsig.backtest import engine, metrics, spec
from twsig.backtest.market import Market

log = logging.getLogger(__name__)

SANITY_TOL = 1e-12      # engine w = 0 / trend-off curve vs the independent 0050 curve (max abs diff)
COUNT_KEYS = ("buys", "sells", "halts", "switches")


def scenario_key(share, exit_rule, rebuy, trend) -> str:
    return f"w={float(share):g},exit={exit_rule},rebuy={int(bool(rebuy))},trend={int(bool(trend))}"


def run_scenario(m: Market, share, exit_rule, rebuy, trend, seeds) -> dict:
    """Run one scenario for every seed (once, with the first seed, when share == 0) and spread it."""
    seeds = [int(s) for s in seeds]
    used = seeds[:1] if float(share) == 0.0 else seeds
    per, counts = [], []
    for s in used:
        r = engine.simulate(m, engine.Config(float(share), exit_rule, bool(rebuy), bool(trend), s))
        per.append(metrics.summarize_periods(r.dates, r.value))
        counts.append({k: int(r.counts[k]) for k in COUNT_KEYS})
    out = {"config": {"share": float(share), "exit_rule": exit_rule, "rebuy": bool(rebuy), "trend": bool(trend)},
           "n_runs": len(used), "seeds": used,
           "counts": metrics.spread(counts),
           "per_seed": {"cagr": [p["full"]["cagr"] for p in per], "mdd": [p["full"]["mdd"] for p in per]}}
    for key in spec.PERIODS:
        out[key] = metrics.spread([p[key] for p in per])
    if len(used) == 1:
        out["single"] = {**per[0], "counts": counts[0]}
    return out


def medians(scen: dict) -> dict:
    """The full-period medians the verdicts use."""
    return {"cagr": scen["full"]["cagr"]["median"], "mdd": scen["full"]["mdd"]["median"]}


def decide_q1(table: dict) -> dict:
    """Question 1. `table`: {rule: {"cagr", "mdd"}} (full-period medians) for spec.EXIT_RULES and spec.CONTROL.

    Among candidates with cagr >= control cagr - Q1_GAP choose the largest mdd (closest to zero);
    if none qualifies choose the highest cagr; exact ties go to the order of spec.EXIT_RULES.
    cost_pp: (control cagr - selected cagr) in percentage points, only when nothing qualified."""
    control = table[spec.CONTROL]["cagr"]
    threshold = control - spec.Q1_GAP
    rows = {}
    for r in spec.EXIT_RULES:
        c, d = table[r]["cagr"], table[r]["mdd"]
        rows[r] = {"cagr": c, "mdd": d, "gap_cagr": c - control, "qualifies": bool(c >= threshold)}
    rows[spec.CONTROL] = {"cagr": control, "mdd": table[spec.CONTROL]["mdd"]}
    qual = [r for r in spec.EXIT_RULES if rows[r]["qualifies"]]
    if qual:
        best = qual[0]
        for r in qual[1:]:
            if rows[r]["mdd"] > rows[best]["mdd"]:
                best = r
        cost = None
    else:
        best = spec.EXIT_RULES[0]
        for r in spec.EXIT_RULES[1:]:
            if rows[r]["cagr"] > rows[best]["cagr"]:
                best = r
        cost = (control - rows[best]["cagr"]) * 100
    return {"control": spec.CONTROL, "control_cagr": control, "threshold": threshold, "table": rows,
            "selected": best, "within_gap": bool(qual), "cost_pp": cost}


def decide_q2(no: dict, yes: dict) -> dict:
    """Question 2: buy-back iff yes.cagr - no.cagr >= Q2_GAIN and no.mdd - yes.mdd <= Q2_DD."""
    gain = yes["cagr"] - no["cagr"]
    deepening = no["mdd"] - yes["mdd"]          # mdd <= 0: positive when the buy-back drawdown is deeper
    gain_ok = bool(gain >= spec.Q2_GAIN)
    dd_ok = bool(deepening <= spec.Q2_DD)
    return {"no": dict(no), "yes": dict(yes), "gain": gain, "deepening": deepening,
            "gain_ok": gain_ok, "drawdown_ok": dd_ok, "rebuy": gain_ok and dd_ok}


def judge_q4(combos: list, bench: dict) -> dict:
    """Question 4. combos: [{"share", "trend", "cagr", "mdd", ...}] (full-period medians); bench: 0050 {"cagr", "mdd"}.

    Every combination: gap_cagr = cagr - bench cagr, dd_ratio = mdd / bench mdd, beats = cagr > bench
    cagr, return_ok = cagr >= bench cagr - Q4_GAP, drawdown_ok = -mdd <= Q4_DD_RATIO * -bench mdd
    (None when the trend rule is off). `main` is the registered verdict: w = Q4_MAIN_SHARE, trend on,
    passed = return_ok and drawdown_ok."""
    if bench["mdd"] >= 0:
        raise ValueError("the 0050 benchmark has no drawdown; the ratio is undefined")
    rows, main = [], None
    for c in combos:
        tr = bool(c["trend"])
        row = dict(c)
        row["trend"] = tr
        row["gap_cagr"] = c["cagr"] - bench["cagr"]
        row["dd_ratio"] = c["mdd"] / bench["mdd"]
        row["beats"] = bool(c["cagr"] > bench["cagr"])
        row["return_ok"] = bool(c["cagr"] >= bench["cagr"] - spec.Q4_GAP)
        row["drawdown_ok"] = bool(-c["mdd"] <= spec.Q4_DD_RATIO * -bench["mdd"]) if tr else None
        rows.append(row)
        if float(c["share"]) == spec.Q4_MAIN_SHARE and tr:
            main = row
    if main is None:
        raise ValueError(f"no combination with w = {spec.Q4_MAIN_SHARE} and the trend rule on")
    keep = ("share", "trend", "scenario", "cagr", "mdd", "gap_cagr", "dd_ratio", "return_ok", "drawdown_ok")
    m = {k: main[k] for k in keep if k in main}
    m["passed"] = bool(main["return_ok"] and main["drawdown_ok"])
    return {"bench": dict(bench), "combos": rows, "main": m}


def core_benchmark(m: Market):
    """0050 bought at the first open of spec.START with the purchase cost and never sold (closed formula)."""
    i = m.start
    sh = (1.0 - config.FEE) / m.core_open[i]
    return list(m.dates[i:]), sh * np.asarray(m.core_close[i:], dtype=float)


def benchmarks(m: Market) -> dict:
    """{"0050": periods, "tr_index": periods}.

    0050: the closed formula of core_benchmark. Total-return index (reference only, never used by a
    verdict): no costs; base = its close on the last trading day before spec.START, taken as standing
    before the first open of spec.START like the capital 1.0, so the day count starts at spec.START
    and every period spans the same dates as 0050's."""
    d, v = core_benchmark(m)
    i = m.start
    if i < 1 or not np.isfinite(m.tr[i - 1]):
        raise ValueError("the total-return index has no close before the start")
    tr = np.asarray(m.tr[i:], dtype=float)
    return {"0050": metrics.summarize_periods(d, v),
            "tr_index": metrics.summarize_periods(d, tr, float(m.tr[i - 1]))}


def _sanity(m: Market) -> dict:
    d, v = core_benchmark(m)
    r = engine.simulate(m, engine.Config(0.0, spec.CONTROL, False, False, 0))
    if list(r.dates) != d:
        raise RuntimeError("engine and 0050 benchmark dates differ")
    diff = float(np.max(np.abs(r.value - v)))
    if not diff <= SANITY_TOL:
        raise RuntimeError(f"engine w=0 trend-off run differs from the 0050 benchmark by {diff!r} > {SANITY_TOL}")
    return {"max_abs_diff": diff, "tolerance": SANITY_TOL}


def _segment_switches(m: Market, cfg: engine.Config, full: int) -> dict:
    """Trend switches per period: 2007-2018 from the same run stopped at the last 2018 close."""
    p2 = spec.PERIODS["p2"][0]
    end = max(i for i in range(m.start, len(m.dates)) if m.dates[i] < p2)
    p1 = int(engine.simulate(m, cfg, end=end).counts["switches"])
    return {"full": full, "p1": p1, "p2": full - p1}


def _commit() -> str:
    def git(*a):
        return subprocess.run(["git", *a], cwd=config.ROOT, capture_output=True, text=True, check=True).stdout.strip()
    try:
        h = git("rev-parse", "HEAD")
        dirty = git("status", "--porcelain", "--untracked-files=no")
    except (OSError, subprocess.CalledProcessError):
        return "unknown"
    return h + ("-dirty" if dirty else "")


def _native(x):
    if isinstance(x, dict):
        return {str(k): _native(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_native(v) for v in x]
    if isinstance(x, (bool, np.bool_)):
        return bool(x)
    if isinstance(x, (int, np.integer)):
        return int(x)
    if isinstance(x, (float, np.floating)):
        return float(x)
    if x is None or isinstance(x, str):
        return x
    raise TypeError(f"not JSON-native: {type(x).__name__}")


def dumps(result: dict) -> str:
    return json.dumps(_native(result), ensure_ascii=False, sort_keys=True, indent=1, allow_nan=False) + "\n"


def run_all(m: Market, out: Path, seeds=spec.SEEDS, *, allow_short: bool = False) -> dict:
    """The registered run: benchmarks and sanity check, then questions 1-4 in order; writes `out`.

    The market must end on spec.ASOF unless allow_short (synthetic test markets only)."""
    spec.require_registration()
    if m.dates[-1] != spec.ASOF and not allow_short:
        raise ValueError(f"the market ends {m.dates[-1]}, not on the registered cutoff {spec.ASOF}")
    seeds = [int(s) for s in seeds]
    if m.dates[m.start] != spec.START:
        raise ValueError(f"the market does not start on {spec.START}")
    sanity = _sanity(m)
    bench = benchmarks(m)
    scen = {}

    def run(share, rule, rebuy, trend):
        key = scenario_key(share, rule, rebuy, trend)
        if key not in scen:
            log.info("scenario %s", key)
            scen[key] = run_scenario(m, share, rule, rebuy, trend, seeds)
        return key, scen[key]

    # question 1
    q1_keys = {r: run(spec.Q1_SHARE, r, False, False)[0] for r in spec.EXIT_RULES + (spec.CONTROL,)}
    q1 = decide_q1({r: medians(scen[k]) for r, k in q1_keys.items()})
    q1["scenarios"] = q1_keys
    rule = q1["selected"]
    # question 2
    no_key = q1_keys[rule]
    yes_key, _ = run(spec.Q1_SHARE, rule, True, False)
    q2 = decide_q2(medians(scen[no_key]), medians(scen[yes_key]))
    q2.update(exit_rule=rule, scenarios={"no": no_key, "yes": yes_key})
    rebuy = q2["rebuy"]
    # question 3: w = 0, trend off and on (single runs), with the rules chosen above
    q3 = {"exit_rule": rule, "rebuy": rebuy}
    for side, trend in (("off", False), ("on", True)):
        key, s = run(0.0, rule, rebuy, trend)
        one = s["single"]
        cfg = engine.Config(0.0, rule, rebuy, trend, s["seeds"][0])
        q3[side] = {"scenario": key, **{p: one[p] for p in spec.PERIODS}, "counts": one["counts"],
                    "switches": _segment_switches(m, cfg, one["counts"]["switches"])}
    # question 4
    combos = []
    for w in spec.SHARES:
        for trend in (False, True):
            key, s = run(w, rule, rebuy, trend)
            combos.append({"share": float(w), "trend": trend, "scenario": key, **medians(s)})
    q4 = judge_q4(combos, {"cagr": bench["0050"]["full"]["cagr"], "mdd": bench["0050"]["full"]["mdd"]})
    q4.update(exit_rule=rule, rebuy=rebuy)

    result = _native({
        "asof": m.dates[-1], "start": m.dates[m.start], "commit": _commit(), "seeds": seeds,
        "periods": {k: list(v) for k, v in spec.PERIODS.items()},
        "benchmarks": bench, "sanity": sanity, "scenarios": scen,
        "q1": q1, "q2": q2, "q3": q3, "q4": q4})
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(dumps(result), encoding="utf-8")
    return result
