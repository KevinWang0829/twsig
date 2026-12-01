"""The rule file: what the app shows, with the adopted parameters, evidence level and decision date.

`build` is a pure function of the committed result dicts (backtest, OTC verification, reproduction), the two
facts computed from the listed panel (`listed_facts`), the crowd reference's hash and the decision date. Every
value is copied from those inputs, a registered constant (`spec`, `config`, `shock`, `crowd`) or a fixed label;
no judgement is added and nothing the user decides (trend switch, stock share, holdings) is in the file.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path

import numpy as np

from twsig import config
from twsig.backtest import spec
from twsig.backtest import report as bt_report
from twsig.signals import crowd, shock
from twsig.studies import descriptive, events, swing

FORMAT = 1
CROWD_REF_FILE = "crowd_ref.json"
RULES_FILE = "rules.json"
INPUT_PATHS = {"backtest": "reports/回測結果.json", "otc": "reports/上櫃檢驗結果.json",
               "reproduce": "data/derived/reproduce.json"}
SHA_OF = {"backtest": "raw file bytes", "otc": "raw file bytes",
          "reproduce": "canonical JSON without 'generated'"}
BENCH_NOTE_FILE = "reports/資料驗收.md"
FACT_FUNCTIONS = ["twsig.studies.swing.summary(swing.trades(P))[sample]['exits'][rule]['shaken_out']",
                  "twsig.studies.descriptive.shock_lengths(tr)"]
WASHOUT_ENABLED = "通過（上櫃）"
# The buy-back was adopted by question 2 alone (one listed backtest; the OTC check tested the exit line trade
# by trade without buy-back), so its level is a fixed 「參考」, not the exit line's level.
REBUY_LEVEL = "參考"
SAMPLES = ("design", "holdout")


# --- canonical JSON ------------------------------------------------------------------------

def dumps(obj) -> str:
    """The file form: sorted keys, UTF-8 text, full float precision, no NaN, trailing newline."""
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, allow_nan=False, indent=1) + "\n"


def _canon(obj) -> str:
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def version_of(rule: dict) -> str:
    """`<decided_on>-<first 8 hex of the sha256 of the canonical JSON of everything except version>`."""
    body = {k: v for k, v in rule.items() if k != "version"}
    return f"{rule['decided_on']}-{sha256_bytes(_canon(body).encode('utf-8'))[:8]}"


def input_hashes(raw: dict, parsed: dict) -> dict:
    """The sha256 recorded for each input (what each hash covers is named in `sources`, see SHA_OF).

    The backtest and OTC results are hashed as raw bytes on purpose: each carries the `commit` it was computed
    at, so a result recomputed at another commit is a different committed file even with identical figures, and
    the registered backtest file is never rewritten. The reproduction file is rewritten by every `reproduce`
    run and carries only the date it was `generated` besides its figures, so it is hashed without that date:
    rerunning it on a later day with the same figures must not change the rule file."""
    rep = {k: v for k, v in parsed["reproduce"].items() if k != "generated"}
    return {"backtest": sha256_bytes(raw["backtest"]), "otc": sha256_bytes(raw["otc"]),
            "reproduce": sha256_bytes(_canon(rep).encode("utf-8"))}


def _f(x):
    """A float for JSON; NaN or infinity becomes None explicitly (a missing statistic)."""
    if x is None:
        return None
    x = float(x)
    return x if math.isfinite(x) else None


# --- facts from the listed panel -----------------------------------------------------------

def crowd_reference(P) -> dict:
    """The design sample's crowding reference: sorted component values and the two tercile cuts.

    Computed on the listed panel loaded with asof=config.SPIKE_ASOF. The design sample ends in 2018, so data
    after that cannot change it. Never touches the OTC database."""
    _, ref = events.h2(P, config.DESIGN)
    return {"sorted": {c: [float(v) for v in ref["sorted"][c]] for c in crowd.COMPONENTS},
            "terc": [float(ref["terc"][0]), float(ref["terc"][1])]}


def _shock_group(t) -> dict:
    n = int(len(t))
    if n == 0:
        return {"n": 0, "median_days_to_low": None, "days_to_low_q1": None, "days_to_low_q3": None,
                "median_further_fall": None, "share_higher_60": None}
    d = t.days_to_low.to_numpy(float)
    return {"n": n, "median_days_to_low": _f(np.median(d)),
            "days_to_low_q1": _f(np.percentile(d, 25)), "days_to_low_q3": _f(np.percentile(d, 75)),
            "median_further_fall": _f(np.median(t.fall.to_numpy(float))),
            "share_higher_60": _f(t.higher_60.mean())}


def listed_facts(P, index) -> dict:
    """The two items the reproduction file does not export, from the same study functions it uses.

    `P`: the listed panel at config.SPIKE_ASOF; `index`: the full listed total-return index (from 2005-01-03)
    up to the same date. `shaken_out`: per exit rule, [design, holdout] share of sales after which the
    stock ended higher. `shock_history`: shock-length statistics (further fall is the lowest close over the
    trigger close minus 1, so it is negative)."""
    S = swing.summary(swing.trades(P))
    shaken = {r: [_f(S[s]["exits"][r]["shaken_out"]) for s in SAMPLES] for r in swing.RULES}
    t = descriptive.shock_lengths(index)
    hist = {"all": _shock_group(t), "above200": _shock_group(t[t.above200]), "below200": _shock_group(t[~t.above200])}
    return {"asof": config.SPIKE_ASOF, "shaken_out": shaken, "shock_history": hist}


# --- the mapping ---------------------------------------------------------------------------

class MissingInput(ValueError):
    pass


def _items(reproduce: dict) -> dict:
    return {r["key"]: r["now"] for r in reproduce["items"]}


def _pair(items: dict, fmt: str) -> list:
    return [_f(_need(items, fmt.format(s=s))) for s in SAMPLES]


def _need(items: dict, key: str):
    if key not in items:
        raise MissingInput(f"reproduce.json has no item {key!r}")
    return items[key]


def _diff_t(items: dict, prefix: str) -> dict:
    return {s: {"diff": _f(_need(items, f"{prefix}.{s}.diff")), "t": _f(_need(items, f"{prefix}.{s}.t"))}
            for s in SAMPLES}


def _metrics(m: dict) -> dict:
    return {"cagr": _f(m["cagr"]), "mdd": _f(m["mdd"]), "worst_year": _f(m["worst_year"]),
            "worst_year_label": m["worst_year_label"]}


def _scenario_entries(backtest: dict, q1: dict, q2: dict, main: dict) -> list:
    """The scenarios behind the exit rule, each with its own configuration and full-period / 2019-onward medians."""
    adopted = q2["scenarios"]["yes"] if q2["rebuy"] else q1["scenarios"][q1["selected"]]
    out = []
    for role, key in (("selection", q1["scenarios"][q1["selected"]]), ("control", q1["scenarios"][q1["control"]]),
                      ("adopted_same_share", adopted), ("main", main["scenario"])):
        sc = backtest["scenarios"][key]
        c = sc["config"]
        out.append({"role": role, "share": _f(c["share"]), "exit_rule": c["exit_rule"], "rebuy": bool(c["rebuy"]),
                    "trend": bool(c["trend"]), "scenario": key,
                    **{p: {"cagr": _f(sc[p]["cagr"]["median"]), "mdd": _f(sc[p]["mdd"]["median"])}
                       for p in ("full", "p2")}})
    return out


def _rebuy_evidence(backtest: dict, q2: dict) -> dict:
    """Question 2's figures: both scenarios' full-period medians, the gain and the deepening (as decided), and
    the gain in each segment (difference of the two scenarios' segment medians)."""
    sc = {k: backtest["scenarios"][q2["scenarios"][k]] for k in ("no", "yes")}
    return {"scenarios": dict(q2["scenarios"]),
            **{k: {"cagr": _f(q2[k]["cagr"]), "mdd": _f(q2[k]["mdd"])} for k in ("no", "yes")},
            "gain": _f(q2["gain"]), "deepening": _f(q2["deepening"]),
            "segment_gain": {p: _f(sc["yes"][p]["cagr"]["median"] - sc["no"][p]["cagr"]["median"])
                             for p in ("p1", "p2")},
            "periods": {p: list(backtest["periods"][p]) for p in ("full", "p1", "p2")}}


def build(backtest: dict, otc: dict, reproduce: dict, facts: dict, crowd_ref_sha: str, decided_on: str,
          input_sha256: dict) -> dict:
    """The rule dict. `input_sha256`: {"backtest", "otc", "reproduce"} -> sha256 of each file's bytes."""
    items = _items(reproduce)
    lv, ck = otc["levels"], otc["checks"]
    q1, q2, q3, q4 = backtest["q1"], backtest["q2"], backtest["q3"], backtest["q4"]
    sel = q1["selected"]
    listed_rule = "T15" if sel == "SPLIT" else sel          # SPLIT is judged on its T15 half in the listed study
    reductions = [_f(_need(items, f"swing.{s}.{listed_rule}.reduction")) for s in SAMPLES]
    red_min = otc["thresholds"]["exit_reduction"]
    core = backtest["benchmarks"][config.CORE_ETF]
    main = q4["main"]
    wash = ck["washout"]
    rule = {
        "format": FORMAT,
        "decided_on": decided_on,
        "core": {"etf": config.CORE_ETF,
                 "benchmark_note": {"gap_pp": {y: g for y, g in bt_report.BENCH_DOUBT},
                                    "accept_pp": bt_report.BENCH_ACCEPT_PP, "file": BENCH_NOTE_FILE}},
        "revenue": {"level": lv["revenue"], "publish_day": config.REV_PUBLISH_DAY,
                    "otc_note": not ck["revenue"]["passed"],
                    "evidence": {**_diff_t(items, "h1"),
                                 "otc": {"diff": _f(ck["revenue"]["diff"]), "t": _f(ck["revenue"]["t"])}}},
        "exit": {"rule": sel, "rebuy": bool(q2["rebuy"]), "rebuy_window": spec.REBUY_WINDOW,
                 "rebuy_high": spec.REBUY_HIGH, "ma_days": spec.MA_DAYS, "level": lv["exit"],
                 "rebuy_level": REBUY_LEVEL, "rebuy_evidence": _rebuy_evidence(backtest, q2),
                 "cost_pp": _f(q1["cost_pp"]), "shaken_out_share": [_f(v) for v in facts["shaken_out"][listed_rule]],
                 "evidence": {"listed_rule": listed_rule, "listed_reduction": reductions,
                              "listed_holdout_met": bool(reductions[1] >= red_min),
                              "reduction_min": _f(red_min),
                              "otc": {"gap": _f(ck["exit"]["gap"]), "reduction": _f(ck["exit"]["reduction"]),
                                      "gap_min": _f(otc["thresholds"]["exit_gap"])},
                              "backtest": _scenario_entries(backtest, q1, q2, q4["main"]),
                              "core": {p: {"cagr": _f(core[p]["cagr"]), "mdd": _f(core[p]["mdd"])}
                                       for p in ("full", "p2")}}},
        "crowd": {"level": "參考", "runup": crowd.RUNUP, "window": crowd.RUNUP_WINDOW,
                  "ref_file": CROWD_REF_FILE, "ref_sha256": crowd_ref_sha,
                  "crash_fall": events.H2_CRASH, "crash_window": events.CRASH_WINDOW,
                  "evidence": {s: {"top_third_crash": _f(_need(items, f"h2.{s}.crash_m1")),
                                   "bottom_third_crash": _f(_need(items, f"h2.{s}.crash_m0")),
                                   "all_crash": _f(_need(items, f"h2.{s}.crash_all"))} for s in SAMPLES}},
        "shock": {"level": "參考", "drop": -shock.STRESS, "spacing": shock.ALERT_SPACING,
                  "history": facts["shock_history"]},
        "rebound": {"level": "參考", "limit_up_level": lv["limit_up"],
                    "false_start_share": _pair(items, "rebound.{s}.false_start"),
                    "limit_up_evidence": {**_diff_t(items, "rebound"),
                                          "otc": {"diff": _f(ck["limit_up"]["diff"]), "t": _f(ck["limit_up"]["t"])}}},
        "trend": {"level": "參考", "ma": spec.TREND_MA, "default_on": False,
                  "backtest": {"exit_rule": q3["exit_rule"],
                               **{k: {**{p: _metrics(q3[k][p]) for p in ("full", "p1", "p2")},
                                      "scenario": q3[k]["scenario"], "switches": dict(q3[k]["switches"])}
                                  for k in ("off", "on")}}},
        "washout": {"enabled": lv["washout"] == WASHOUT_ENABLED,
                    "level": lv["washout"] if lv["washout"] == WASHOUT_ENABLED else None,
                    "evidence": {k: {"diff": _f(v["diff"]), "t": _f(v["t"])}
                                 for k, v in wash["periods"].items()}},
        "notices": {"level": "未檢驗"},
        "overall": {"q4_main_passed": bool(main["passed"]), "gap_cagr": _f(main["gap_cagr"]),
                    "dd_ratio": _f(main["dd_ratio"]), "return_ok": bool(main["return_ok"]),
                    "drawdown_ok": bool(main["drawdown_ok"]), "cagr": _f(main["cagr"]), "mdd": _f(main["mdd"]),
                    "share": _f(main["share"]),
                    "trend": bool(main["trend"]), "core_cagr": _f(core["full"]["cagr"]),
                    "core_mdd": _f(core["full"]["mdd"])},
        "sources": {
            **{k: {"path": INPUT_PATHS[k], "sha256": input_sha256[k], "sha256_of": SHA_OF[k],
                   **({"commit": src["commit"]} if "commit" in src else {})}
               for k, src in (("backtest", backtest), ("otc", otc), ("reproduce", reproduce))},
            "listed_facts": {"asof": facts["asof"], "commit": facts["commit"], "functions": FACT_FUNCTIONS}},
    }
    rule["version"] = version_of(rule)
    return rule


# --- files ---------------------------------------------------------------------------------

def _publish(path: Path, text: str) -> None:
    """Write `text` to `path` atomically; fails (FileExistsError) when `path` exists. A `.tmp` left by an
    interrupted earlier run (only this module writes it) is removed first."""
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    tmp.unlink(missing_ok=True)
    with open(tmp, "x", encoding="utf-8") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    try:
        os.link(tmp, path)
    finally:
        tmp.unlink()


def write(rule: dict, ref: dict, directory) -> None:
    """Write crowd_ref.json then rules.json into `directory`, atomically, never over an existing rules.json.

    A crowd_ref.json left by a run that stopped before rules.json was written is accepted when its bytes are
    identical; other bytes are refused (FileExistsError)."""
    d = Path(directory)
    d.mkdir(parents=True, exist_ok=True)
    ref_text = dumps(ref)
    if sha256_bytes(ref_text.encode("utf-8")) != rule["crowd"]["ref_sha256"]:
        raise ValueError("the crowd reference does not match crowd.ref_sha256 of the rule")
    ref_path = d / rule["crowd"]["ref_file"]
    if ref_path.exists():
        if ref_path.read_bytes() != ref_text.encode("utf-8"):
            raise FileExistsError(f"{ref_path} exists with other content and there is no matching rules.json; "
                                  "inspect it (use --new-version to keep it as crowd_ref-<hash>.json)")
    else:
        _publish(ref_path, ref_text)
    _publish(d / RULES_FILE, dumps(rule))


def load(path) -> dict:
    """The rule file at `path`, after checking its format, its version and the crowd reference's hash."""
    path = Path(path)
    rule = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(rule, dict) or rule.get("format") != FORMAT:
        raise ValueError(f"unknown rule file format: {rule.get('format') if isinstance(rule, dict) else rule!r}")
    if rule.get("version") != version_of(rule):
        raise ValueError("the version does not match the content: the file was edited")
    ref = path.parent / rule["crowd"]["ref_file"]
    if sha256_bytes(ref.read_bytes()) != rule["crowd"]["ref_sha256"]:
        raise ValueError("crowd reference file does not match crowd.ref_sha256")
    return rule


def _same(a: dict, b: dict) -> bool:
    return dumps(a) == dumps(b)


def finalize(directory, make, decided_on: str, new_version: bool = False) -> str:
    """Create or keep the rule files in `directory`. `make(decided_on, commit)` -> (rule, ref).

    Returns "created", "unchanged" or "replaced". An existing file whose content is the same (same inputs;
    its own decision date and facts commit are reused for the comparison, as they only record when and by
    which code it was made) is left alone. A different content is refused unless `new_version`, which first
    renames the old file to rules-<old version>.json (and the old crowd reference to crowd_ref-<8 hex>.json
    when it changes)."""
    d = Path(directory)
    target = d / RULES_FILE
    if not target.exists():
        rule, ref = make(decided_on, None)
        orphan = d / rule["crowd"]["ref_file"]
        if new_version and orphan.exists() and orphan.read_bytes() != dumps(ref).encode("utf-8"):
            orphan.rename(d / f"crowd_ref-{sha256_bytes(orphan.read_bytes())[:8]}.json")
        write(rule, ref, d)
        return "created"
    old = load(target)
    rule, ref = make(old["decided_on"], old["sources"]["listed_facts"]["commit"])
    if _same(rule, old):
        return "unchanged"
    if not new_version:
        raise FileExistsError(f"{target} exists with other content (version {old['version']}); "
                              "use --new-version to keep it as rules-<version>.json and write the new one")
    rule, ref = make(decided_on, None)
    archive = d / f"rules-{old['version']}.json"
    if archive.exists():
        raise FileExistsError(f"{archive} already exists")
    old_ref = d / old["crowd"]["ref_file"]
    ref_moved = None
    if old["crowd"]["ref_sha256"] != rule["crowd"]["ref_sha256"]:
        ref_moved = d / f"crowd_ref-{old['crowd']['ref_sha256'][:8]}.json"
        if ref_moved.exists():
            raise FileExistsError(f"{ref_moved} already exists")
    target.rename(archive)
    if ref_moved:
        old_ref.rename(ref_moved)
        _publish(old_ref, dumps(ref))
    _publish(target, dumps(rule))
    return "replaced"
