"""The data of the rules page: every figure is read from the rule file and the back-test result files.

Standard library only (no pandas, no numpy). Nothing is computed here except parsing the share and the trend switch
out of a scenario name and selecting keys; no file is written.
"""
import json
import re
from pathlib import Path

_SHARE = re.compile(r"(?:^|,)w=([0-9.]+)(?:,|$)")
_TREND = re.compile(r"(?:^|,)trend=([01])(?:,|$)")

_LEVELS = {"exit": ("exit", "level"), "rebuy": ("exit", "rebuy_level"), "revenue": ("revenue", "level"),
           "crowd": ("crowd", "level"), "shock": ("shock", "level"), "rebound": ("rebound", "level"),
           "limit_up": ("rebound", "limit_up_level"), "trend": ("trend", "level"), "notices": ("notices", "level")}
_FACTS = {"shaken_out_share": ("exit", "shaken_out_share"), "exit_evidence": ("exit", "evidence"),
          "rebuy_evidence": ("exit", "rebuy_evidence"), "revenue_evidence": ("revenue", "evidence"),
          "crowd_evidence": ("crowd", "evidence"), "shock_history": ("shock", "history"),
          "false_start_share": ("rebound", "false_start_share"), "limit_up_evidence": ("rebound", "limit_up_evidence")}
_MAIN_KEYS = ("cagr", "mdd", "dd_ratio", "gap_cagr", "return_ok", "drawdown_ok", "passed")
_COMBO_KEYS = ("cagr", "mdd", "dd_ratio", "beats")
_EXPLORED_FROM = 0.4          # shares up to here are the registered ones


def _load(path, required: bool):
    path = Path(path)
    if not path.exists():
        if required:
            raise ValueError(f"{path.name}: file not found ({path})")
        return None
    try:
        obj = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, UnicodeDecodeError) as e:
        raise ValueError(f"{path.name}: not valid JSON ({e})") from None
    if not isinstance(obj, dict):
        raise ValueError(f"{path.name}: the top level is not an object")
    return obj


def _get(obj, name, *keys):
    """obj[k1][k2]...; a missing key is a ValueError naming the file and the key path."""
    cur, seen = obj, []
    for k in keys:
        seen.append(k)
        if not isinstance(cur, dict) or k not in cur:
            raise ValueError(f"{name}: missing key {'.'.join(seen)}")
        cur = cur[k]
    return cur


def _parse(scenario, name):
    if not isinstance(scenario, str):
        raise ValueError(f"{name}: scenario name {scenario!r} is not a string")
    s, t = _SHARE.search(scenario), _TREND.search(scenario)
    if not s or not t:
        raise ValueError(f"{name}: cannot read share and trend from scenario {scenario!r}")
    return float(s.group(1)), t.group(1) == "1"


def _row(src, name, scenario, keys):
    share, trend = _parse(scenario, name)
    return share, trend, {k: _get(src, name, k) for k in keys}


def build(rules_path, result_path, explore_path) -> dict:
    rules = _load(rules_path, True)
    result = _load(result_path, True)
    explore = _load(explore_path, False)
    rn, sn = Path(rules_path).name, Path(result_path).name

    etf = _get(rules, rn, "core", "etf")
    full = _get(result, sn, "benchmarks", etf, "full")
    core = {"code": etf, "cagr": _get(full, sn, "cagr"), "mdd": _get(full, sn, "mdd")}

    q4_main = _get(result, sn, "q4", "main")
    share, trend, vals = _row(q4_main, sn, _get(q4_main, sn, "scenario"), _MAIN_KEYS)
    main = {"share": share, "trend": trend, **vals}

    combos = []
    for c in _get(result, sn, "q4", "combos"):
        share, trend, vals = _row(c, sn, _get(c, sn, "scenario"), _COMBO_KEYS)
        combos.append({"share": share, "trend": trend, "kind": "registered", **vals})
    combos.sort(key=lambda c: (c["share"], c["trend"]))

    explored, note = [], None
    if explore is not None:
        en = Path(explore_path).name
        note = explore.get("note")
        for scenario, body in _get(explore, en, "scenarios").items():
            share, trend = _parse(scenario, en)
            if not share > _EXPLORED_FROM:
                continue
            f = _get(body, en, "full")
            row = {"share": share, "trend": trend, "kind": "explored"}
            for k in ("cagr", "mdd"):
                row[k] = _get(f, en, k, "median")
                row[k + "_low"] = _get(f, en, k, "p10")
                row[k + "_high"] = _get(f, en, k, "p90")
            explored.append(row)
        explored.sort(key=lambda e: (e["share"], e["trend"]))

    back = _get(rules, rn, "trend", "backtest")
    trend_arms = {}
    for arm in ("on", "off"):
        a = _get(back, rn, arm)
        trend_arms[arm] = {"cagr": _get(a, rn, "full", "cagr"), "mdd": _get(a, rn, "full", "mdd"),
                           "switches": _get(a, rn, "switches", "full")}

    return {
        "rules_version": _get(rules, rn, "version"), "decided_on": _get(rules, rn, "decided_on"),
        "core": core, "main": main, "combos": combos, "explored": explored, "explore_note": note,
        "trend": trend_arms,
        "levels": {k: _get(rules, rn, *p) for k, p in _LEVELS.items()},
        "facts": {k: _get(rules, rn, *p) for k, p in _FACTS.items()},
    }
