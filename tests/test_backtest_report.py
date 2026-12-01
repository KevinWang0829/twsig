"""The plain-language backtest report: a pure function of the result dict (hand-written small dicts here)."""
import json
import re

import numpy as np
import pytest

from twsig import config
from twsig.backtest import report, spec
from twsig.studies import swing

# ---------------- hand-written result dicts ----------------

BENCH = {"full": (0.1234, -0.5432, -0.4111, "2008", 801), "p1": (0.0611, -0.5432, -0.4111, "2008", 801),
         "p2": (0.2417, -0.3123, -0.2047, "2022", 466)}


def _summary(cagr, mdd, wy, label, rec, partial=False, open_=False):
    return {"cagr": cagr, "mdd": mdd, "worst_year": wy, "worst_year_label": label, "worst_year_partial": partial,
            "recovery_days": rec, "recovery_open": open_}


def _spread(s, n, labels=None):
    one = n == 1
    out = {}
    for k, w in (("cagr", 0.0071), ("mdd", 0.0043), ("worst_year", 0.0052), ("recovery_days", 13)):
        v = s[k]
        out[k] = {"median": float(v), "p10": float(v) if one else float(v - w), "p90": float(v) if one else float(v + w)}
    out["worst_year_label"] = {"counts": labels or {s["worst_year_label"]: n}}
    out["worst_year_partial"] = {"n_true": n if s["worst_year_partial"] else 0, "n": n}
    out["recovery_open"] = {"n_true": n if s["recovery_open"] else 0, "n": n}
    return out


def _ns(v, one):
    return {"median": float(v), "p10": float(v) if one else v - 6.1, "p90": float(v) if one else v + 7.3}


def _scen(share, rule, rebuy, trend, periods, buys, sells, switches, seeds, labels=None):
    n = 1 if share == 0 else len(seeds)
    one = n == 1
    sums = {k: _summary(*v) for k, v in periods.items()}
    out = {"config": {"share": float(share), "exit_rule": rule, "rebuy": rebuy, "trend": trend},
           "n_runs": n, "seeds": seeds[:n],
           "counts": {"buys": _ns(buys, one), "sells": _ns(sells, one), "halts": _ns(0, True),
                      "switches": _ns(switches, True)},
           "per_seed": {"cagr": [sums["full"]["cagr"]] * n, "mdd": [sums["full"]["mdd"]] * n}}
    for k in ("full", "p1", "p2"):
        out[k] = _spread(sums[k], n, labels if k == "full" else None)
    if one:
        out["single"] = {**sums, "counts": {"buys": buys, "sells": sells, "halts": 0, "switches": switches}}
    return out


def _key(share, rule, rebuy, trend):
    return f"w={float(share):g},exit={rule},rebuy={int(rebuy)},trend={int(trend)}"


def make(passed=False, fallback=False, rebuy=True, return_fails=False, q3="trade"):
    """A small but complete result dict. `fallback`: no exit rule within the gap (question 1 cost)."""
    seeds = [0, 1, 2, 3, 4]
    bench = {k: _summary(*v) for k, v in BENCH.items()}
    scen = {}
    # question 1
    q1rows = {"HOLD250": (0.1187, -0.5874, 95, 90), "T15": (0.1301, -0.5611, 211, 209),
              "MA60": (0.1263, -0.5587, 377, 375), "SPLIT": (0.1255, -0.5521, 99, 193)}
    if fallback:
        q1rows.update({"T15": (0.1083, -0.5611, 211, 209), "MA60": (0.1029, -0.5587, 377, 375),
                       "SPLIT": (0.1111, -0.5521, 99, 193)})
    q1 = {"control": "HOLD250", "control_cagr": q1rows["HOLD250"][0], "threshold": q1rows["HOLD250"][0] - 0.005,
          "table": {}, "scenarios": {}}
    for rule, (c, d, b, s) in q1rows.items():
        k = _key(0.4, rule, False, False)
        scen[k] = _scen(0.4, rule, False, False,
                        {"full": (c, d, -0.3921, "2008", 1333), "p1": (c - 0.0702, d, -0.3921, "2008", 1333),
                         "p2": (c + 0.1306, -0.3377, -0.2259, "2022", 512)}, b, s, 0, seeds)
        q1["scenarios"][rule] = k
        q1["table"][rule] = {"cagr": c, "mdd": d}
        if rule != "HOLD250":
            q1["table"][rule].update(gap_cagr=c - q1["control_cagr"], qualifies=c >= q1["threshold"])
    qual = [r for r in spec.EXIT_RULES if q1["table"][r]["qualifies"]]
    if qual:
        sel = max(qual, key=lambda r: q1["table"][r]["mdd"])
    else:
        sel = max(spec.EXIT_RULES, key=lambda r: q1["table"][r]["cagr"])
    q1.update(selected=sel, within_gap=bool(qual),
              cost_pp=None if qual else (q1["control_cagr"] - q1["table"][sel]["cagr"]) * 100)
    # question 2
    no = q1["table"][sel]
    yes = {"cagr": no["cagr"] + (0.0089 if rebuy else 0.0013), "mdd": no["mdd"] - 0.0027}
    kyes = _key(0.4, sel, True, False)
    scen[kyes] = _scen(0.4, sel, True, False,
                       {"full": (yes["cagr"], yes["mdd"], -0.3978, "2008", 1291),
                        "p1": (yes["cagr"] - 0.0688, yes["mdd"], -0.3978, "2008", 1291),
                        "p2": (yes["cagr"] + 0.1402, -0.3415, -0.2301, "2022", 497)}, 403, 401, 0, seeds)
    q2 = {"exit_rule": sel, "scenarios": {"no": q1["scenarios"][sel], "yes": kyes}, "no": dict(no) , "yes": yes,
          "gain": yes["cagr"] - no["cagr"], "deepening": no["mdd"] - yes["mdd"]}
    q2["no"] = {"cagr": no["cagr"], "mdd": no["mdd"]}
    q2.update(gain_ok=q2["gain"] >= 0.003, drawdown_ok=q2["deepening"] <= 0.01)
    q2["rebuy"] = q2["gain_ok"] and q2["drawdown_ok"]
    rb = q2["rebuy"]
    # questions 3 and 4
    on_full = {"trade": (0.1092, -0.2969), "both": (0.1301, -0.2969), "worse": (0.1092, -0.6011)}[q3]
    on0 = {"full": (*on_full, -0.1137, "2011", 757), "p1": (0.0577, -0.2244, -0.1137, "2011", 757),
           "p2": (0.1951, -0.2969, -0.0988, "2022", 433)}
    k_off0, k_on0 = _key(0, sel, rb, False), _key(0, sel, rb, True)
    scen[k_off0] = _scen(0, sel, rb, False, BENCH, 0, 0, 0, seeds)
    scen[k_on0] = _scen(0, sel, rb, True, on0, 0, 0, 22, seeds)
    main_mdd = -0.2593 if passed else -0.3011
    main_cagr = 0.1071 if return_fails else 0.1316
    grid = {(0.2, False): (0.1388, -0.5397, 419, 417, 0), (0.2, True): (main_cagr, main_mdd, 415, 413, 22),
            (0.4, True): (0.1311, -0.3388, 421, 419, 22)}
    for (w, t), (c, d, b, s, sw) in grid.items():
        scen[_key(w, sel, rb, t)] = _scen(w, sel, rb, t,
                                          {"full": (c, d, -0.1417, "2022", 699), "p1": (c - 0.0731, -0.2071, -0.1203, "2011", 699),
                                           "p2": (c + 0.1173, d + 0.0071, -0.1417, "2022", 351)}, b, s, sw, seeds,
                                          labels={"2011": 2, "2022": 3} if t else None)
    if not rb:
        k = _key(0.4, sel, False, False)        # w = 0.4 trend off is question 1's scenario
    else:
        k = kyes
    k04off = k
    q3 = {"exit_rule": sel, "rebuy": rb}
    for name, key, sums, sw in (("off", k_off0, BENCH, 0), ("on", k_on0, on0, 22)):
        q3[name] = {"scenario": key, "counts": {"buys": 0, "sells": 0, "halts": 0, "switches": sw},
                    "switches": {"full": sw, "p1": 13 if sw else 0, "p2": 9 if sw else 0}}
        q3[name].update({p: _summary(*v) for p, v in sums.items()})
    combos = []
    for w in spec.SHARES:
        for t in (False, True):
            key = {(0.0, False): k_off0, (0.0, True): k_on0, (0.4, False): k04off}.get((w, t), _key(w, sel, rb, t))
            full = scen[key]["full"]
            c, d = full["cagr"]["median"], full["mdd"]["median"]
            row = {"share": w, "trend": t, "scenario": key, "cagr": c, "mdd": d,
                   "gap_cagr": c - bench["full"]["cagr"], "dd_ratio": d / bench["full"]["mdd"],
                   "beats": c > bench["full"]["cagr"]}
            row["return_ok"] = c >= bench["full"]["cagr"] - 0.01
            row["drawdown_ok"] = (d >= bench["full"]["mdd"] * 0.5) if t else None
            combos.append(row)
    m = dict(next(c for c in combos if c["share"] == 0.2 and c["trend"]))
    m.pop("beats")
    m["passed"] = bool(m["return_ok"] and m["drawdown_ok"])
    q4 = {"exit_rule": sel, "rebuy": rb, "bench": {"cagr": bench["full"]["cagr"], "mdd": bench["full"]["mdd"]},
          "combos": combos, "main": m}
    assert m["passed"] == passed
    return {"asof": "2026-11-26", "start": "2007-01-02", "commit": "abc1234def", "seeds": seeds,
            "periods": {"full": ["2007-01-02", "2026-11-26"], "p1": ["2007-01-02", "2018-12-31"],
                        "p2": ["2019-01-01", "2026-11-26"]},
            "benchmarks": {"0050": bench, "tr_index": {k: _summary(v[0] - 0.0093, v[1] - 0.0027, v[2], v[3], v[4] - 31)
                                                      for k, v in BENCH.items()}},
            "sanity": {"max_abs_diff": 0.0, "tolerance": 1e-12},
            "scenarios": scen, "q1": q1, "q2": q2, "q3": q3, "q4": q4}


VARIANTS = {"failed": {}, "passed": {"passed": True}, "fallback": {"fallback": True},
            "no_rebuy": {"rebuy": False}, "both_fail": {"return_fails": True}}


@pytest.fixture(params=list(VARIANTS))
def variant(request):
    return request.param, make(**VARIANTS[request.param])


# ---------------- coarse guard: no number typed by hand ----------------
# This is only a coarse guard (it accepts any difference of two values in the dict). The real check that each
# figure is the right one is the positional test further down.

def _leaves(x, nums, strs):
    if isinstance(x, dict):
        for k, v in x.items():
            strs.add(str(k))
            if k != "per_seed":
                _leaves(v, nums, strs)
    elif isinstance(x, list):
        nums.append(float(len(x)))
        for v in x:
            _leaves(v, nums, strs)
    elif isinstance(x, bool) or x is None:
        pass
    elif isinstance(x, (int, float)):
        nums.append(float(x))
    elif isinstance(x, str):
        strs.add(x)


def _constants():
    """Registered rule constants the report may state (they are rules, not results)."""
    c = [float(v) for v in vars(spec).values() if isinstance(v, (int, float)) and not isinstance(v, bool)]
    c += [float(len(spec.SEEDS)), config.FEE, config.TAX_STOCK, config.TAX_ETF, config.COST_ROUNDTRIP,
          float(swing.HIGH_WINDOW), float(swing.H)]
    c += [v for _, v in report.BENCH_DOUBT]
    c += [1.0, 2.0, 3.0, 4.0, 10.0, 90.0]          # question numbers; the 10th / 90th percentile
    return np.array(c)


def untraceable(text: str, results: dict) -> list:
    """Numeric tokens of `text` that are not a value of `results` (or a registered constant) up to rounding
    and sign, allowing only presentation arithmetic: x100, a difference of two values, the question-4
    drawdown bar and the distances to the question-4 bars."""
    nums, strs = [], set()
    _leaves(results, nums, strs)
    strs.update(year for year, _ in report.BENCH_DOUBT)
    strs.add(report.CHANGE_LOG_CHECKED_COMMIT)
    strs.update(sha for sha, _ in report.CHANGED_AFTER_RESULT)
    L = np.unique(np.array(nums))
    K = _constants()
    # the only arithmetic the report does: a - b; the drawdown bar (0050 mdd x ratio) and the distance to it;
    # the distance of a return gap to its allowance
    k = spec.Q4_DD_RATIO
    parts = [L, K, (L[:, None] - L[None, :]).ravel(), L * k, (L[:, None] - L[None, :] * k).ravel(),
             L + spec.Q4_GAP]
    base = np.unique(np.abs(np.concatenate(parts)))
    scaled = [base, np.unique(base * 100)]
    digit_runs = {d for s in strs for d in re.findall(r"\d+", s)}
    bad = []
    for tok in re.findall(r"\d+(?:,\d{3})*(?:\.\d+)?", text):
        t = tok.replace(",", "")
        if "." not in t and t in digit_runs:
            continue
        v = float(t)
        tol = 0.5 * 10 ** -(len(t.split(".")[1]) if "." in t else 0) + 1e-9
        if not any(_near(a, v, tol) for a in scaled):
            bad.append(tok)
    return bad


def _near(arr, v, tol):
    i = np.searchsorted(arr, v - tol)
    return i < len(arr) and arr[i] <= v + tol


def test_untraceable_catches_a_typed_number():
    r = make()
    assert untraceable("年化報酬 +12.3%", r) == []           # 0.1234 rounds to 12.3
    assert untraceable("年化報酬 +333.33%", r) == ["333.33"]


# ---------------- the report ----------------

HEADINGS = ["## 先講結論", "## 這次回測怎麼做的", "## 怎麼讀這些數字", "## 第 1 題", "## 第 2 題", "## 第 3 題",
            "## 第 4 題", "## 這份回測不能說明什麼", "## 變更紀錄"]


def test_every_section_is_there_in_order(variant):
    _, r = variant
    text = report.render(r)
    pos = [text.index(h) for h in HEADINGS]
    assert pos == sorted(pos)
    assert "不是投資建議" in text and "不保證未來" in text


def test_coarse_guard_every_number_comes_from_the_dict(variant):
    _, r = variant
    assert untraceable(report.render(r), r) == []


def test_forbidden_words_never_appear(variant):
    _, r = variant
    text = report.render(r)
    for w in ("穩賺", "保證獲利", "建議買進"):
        assert w not in text


def test_failed_main_verdict_says_so_with_the_gap():
    r = make()
    text = report.render(r)
    head = text[text.index("## 先講結論"):text.index("## 這次回測怎麼做的")]
    m = r["q4"]["main"]
    bar = r["q4"]["bench"]["mdd"] * spec.Q4_DD_RATIO
    assert "沒有通過" in head
    assert report.ratio(m["dd_ratio"]) in head                      # 55.4% of the 0050 drawdown
    assert report.ppa(m["mdd"] - bar) in head                       # how far beyond the bar
    assert report.pct(bar) in head
    assert "通過" not in text.replace("沒有通過", "")                # never "passed" anywhere


def test_failed_return_condition_is_named_with_its_gap():
    r = make(return_fails=True)
    text = report.render(r)
    m = r["q4"]["main"]
    head = text[text.index("## 先講結論"):text.index("## 這次回測怎麼做的")]
    assert "沒有通過" in head and report.ppa(m["gap_cagr"]) in head
    assert report.ppa(m["gap_cagr"] + spec.Q4_GAP) in head           # beyond the 1-point allowance


def test_passed_main_verdict_says_passed():
    text = report.render(make(passed=True))
    head = text[text.index("## 先講結論"):text.index("## 這次回測怎麼做的")]
    assert "通過" in head and "沒有通過" not in text


def test_only_the_main_combination_carries_a_verdict(variant):
    _, r = variant
    text = report.render(r)
    q4 = text[text.index("## 第 4 題"):text.index("## 這份回測不能說明什麼")]
    combo_rows = [l for l in q4.splitlines() if re.match(r"\| \d+% \| (關|開) \|", l)]
    judged = [l for l in combo_rows if "判定" in l]           # the main table's rows carry a verdict column
    assert len(judged) == 6
    main = [l for l in judged if "主要判定" in l]
    assert len(main) == 1 and main[0].startswith("| 20% | 開 |")
    assert all("不判定" in l for l in judged if l not in main)
    assert all("判定" not in l for l in text.splitlines() if l.startswith("|") and l not in judged
               and not l.startswith("| 個股占比"))


def test_fallback_states_the_yearly_cost():
    r = make(fallback=True)
    assert not r["q1"]["within_gap"]
    text = report.render(r)
    q1 = text[text.index("## 第 1 題"):text.index("## 第 2 題")]
    assert f"{r['q1']['cost_pp']:.2f} 個百分點" in q1 and "每年大約花掉" in q1
    head = text[:text.index("## 這次回測怎麼做的")]
    sel = r["q1"]["selected"]
    assert f"少 {report.ppa(r['q1']['table'][sel]['gap_cagr'])} 個百分點" in head and "不能全算在賣出線頭上" in head


def test_within_gap_states_the_cost_from_the_gap():
    r = make()
    text = report.render(r)
    q1 = text[text.index("## 第 1 題"):text.index("## 第 2 題")]
    sel = r["q1"]["selected"]
    assert report.ppa(r["q1"]["table"][sel]["gap_cagr"]) in q1


def test_question_1_explains_the_purchase_counts_next_to_its_table():
    r = make()
    text = report.render(r)
    q1 = text[text.index("## 第 1 題"):text.index("## 第 2 題")]
    for rule, k in r["q1"]["scenarios"].items():
        assert report.n(r["scenarios"][k]["counts"]["buys"]["median"]) in q1
    assert "空出" in q1


def test_question_2_decision_both_ways():
    yes = report.render(make())
    assert "採用買回" in yes[yes.index("## 第 2 題"):yes.index("## 第 3 題")]
    no = report.render(make(rebuy=False))
    assert "不買回" in no[no.index("## 第 2 題"):no.index("## 第 3 題")]


def test_question_3_is_reference_only_with_switch_counts():
    r = make()
    text = report.render(r)
    q3 = text[text.index("## 第 3 題"):text.index("## 第 4 題")]
    assert "參考" in q3 and "通過" not in q3
    assert f"{r['q3']['on']['switches']['full']} 次" in text


def test_limits_cover_the_honesty_points():
    text = report.render(make())
    lim = text[text.index("## 這份回測不能說明什麼"):text.index("## 變更紀錄")]
    for needle in ("機械", "2019 年以後", "一段歷史", "0050", "滑價", "股利", "不是投資建議"):
        assert needle in lim, needle
    for _, v in report.BENCH_DOUBT:
        assert f"{v:.2f}" in lim


def test_write_writes_the_rendering(tmp_path):
    r = make()
    out = tmp_path / "r.md"
    report.write(r, out)
    assert out.read_text(encoding="utf-8") == report.render(r)


def test_real_result_file_renders_traceably():
    path = config.REPORTS / "回測結果.json"
    if not path.exists():
        pytest.skip("no registered result file")
    r = json.loads(path.read_text(encoding="utf-8"))
    text = report.render(r)
    assert untraceable(text, r) == []
    assert ("沒有通過" in text) != r["q4"]["main"]["passed"]


# ---------------- change log ----------------

def test_change_log_claim_only_for_the_checked_result():
    r = make()
    r["commit"] = report.CHANGE_LOG_CHECKED_COMMIT
    text = report.render(r)
    log = text[text.index("## 變更紀錄"):]
    assert "登記的規則沒有改過" in log and "必須重新檢查" not in log
    assert "計算結果的程式也沒有改過" not in log            # the old, false sentence
    for sha, _ in report.CHANGED_AFTER_RESULT:
        assert f"`{sha[:7]}`" in log


def _git(*args):
    import subprocess
    return subprocess.run(["git", *args], cwd=config.ROOT, capture_output=True, text=True, check=True).stdout


def _has(sha):
    import subprocess
    try:
        _git("cat-file", "-e", sha + "^{commit}")
        return True
    except (OSError, subprocess.CalledProcessError):
        return False


def _ancestor(sha):
    """True when `sha` is HEAD or one of its ancestors."""
    import subprocess
    return _has(sha) and subprocess.run(["git", "merge-base", "--is-ancestor", sha, "HEAD"], cwd=config.ROOT,
                                        capture_output=True).returncode == 0


def _later(base, tip):
    out = _git("log", "--format=%H", f"{base}..{tip}", "--", *report.COMPUTATION_FILES)
    return tuple(reversed(out.split()))


def test_change_log_names_every_later_commit_to_the_computation_files():
    import subprocess
    try:
        _git("rev-parse", "--is-inside-work-tree")
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("not a git checkout")
    for f in report.COMPUTATION_FILES:
        assert (config.ROOT / f).exists(), f
    earlier = tuple(sha for sha, _ in report.CHANGED_AFTER_RESULT)
    public = tuple(sha for sha, _ in report.CHANGED_AFTER_PUBLIC_START)
    message = "a computation file changed: add the commit to the change log with what it changed, and rerun the backtest"
    if _ancestor(report.CHANGE_LOG_CHECKED_COMMIT):            # the earlier history: the result's own commit is below HEAD
        assert _later(report.CHANGE_LOG_CHECKED_COMMIT, "HEAD") == earlier, message
    elif _ancestor(report.PUBLIC_START):                        # the public history, which starts at one commit
        assert _later(report.PUBLIC_START, "HEAD") == public, message
        if _has(report.CHANGE_LOG_CHECKED_COMMIT) and _has(report.EARLIER_TIP):   # both histories are here: check the join
            assert _later(report.CHANGE_LOG_CHECKED_COMMIT, report.EARLIER_TIP) == earlier, message
            assert _git("diff", "--name-only", report.EARLIER_TIP, report.PUBLIC_START, "--",
                        *report.COMPUTATION_FILES) == "", "the computation files differ where the public history starts"
    else:
        pytest.skip("this checkout holds neither the result's commit nor the start of the public history")
    r = make()
    r["commit"] = report.CHANGE_LOG_CHECKED_COMMIT
    text = report.render(r)
    log = text[text.index("## 變更紀錄"):]
    assert all(f"`{sha[:7]}`" in log for sha in (*earlier, *public))


def test_change_log_for_another_result_says_it_must_be_reviewed():
    r = make()                                   # commit "abc1234def"
    text = report.render(r)
    log = text[text.index("## 變更紀錄"):]
    assert "abc1234def" in log and "必須重新檢查" in log
    assert "計算結果的程式也沒有改過" not in log


# ---------------- branches ----------------

def _section(text, start, end):
    return text[text.index(start):text.index(end)]


def test_question_3_not_a_trade_off():
    text = report.render(make(q3="both"))
    q3 = _section(text, "## 第 3 題", "## 第 4 題")
    assert "不是二選一" in q3


def test_question_3_no_shallower_drawdown():
    text = report.render(make(q3="worse"))
    q3 = _section(text, "## 第 3 題", "## 第 4 題")
    assert "沒有讓回檔變淺" in q3


def test_question_4_closing_sentence_both_cases():
    trade = _section(report.render(make()), "### 兩個希望", "## 這份回測不能說明什麼")
    assert "開趨勢規則讓回檔變淺、報酬變少" in trade
    other = _section(report.render(make(q3="both")), "### 兩個希望", "## 這份回測不能說明什麼")
    assert "請直接看上面的數字" in other and "開趨勢規則讓回檔變淺、報酬變少" not in other


def test_recovery_open_and_partial_year_notes():
    r = make()
    k = r["q4"]["main"]["scenario"]
    r["scenarios"][k]["full"]["recovery_open"] = {"n_true": 2, "n": 5}
    r["scenarios"][k]["full"]["worst_year_partial"] = {"n_true": 1, "n": 5}
    r["q3"]["on"]["full"].update(recovery_open=True, worst_year_partial=True)
    text = report.render(r)
    assert "2 次到期末還沒回到高點，算到期末" in text
    assert "含不完整的年度" in text
    q3 = _section(text, "## 第 3 題", "## 第 4 題")
    assert "到期末還沒回到高點" in q3 and "不完整的年度" in q3


def test_fallback_cost_sentence_carries_the_turnover_pointer():
    r = make(fallback=True)
    text = report.render(r)
    q1 = _section(text, "## 第 1 題", "## 第 2 題")
    line = next(l for l in q1.splitlines() if "每年大約花掉" in l)
    sel = r["q1"]["selected"]
    sc = r["scenarios"]
    assert report.n(sc[r["q1"]["scenarios"][sel]]["counts"]["buys"]["median"]) in line
    assert report.n(sc[r["q1"]["scenarios"]["HOLD250"]]["counts"]["buys"]["median"]) in line
    assert "不能全算在賣出線頭上" in line


def test_counts_round_percentiles_and_say_when_all_draws_agree():
    r = make()
    k = r["q1"]["scenarios"]["HOLD250"]
    r["scenarios"][k]["counts"]["buys"] = {"median": 95.0, "p10": 94.6, "p90": 101.4}
    r["scenarios"][k]["counts"]["sells"] = {"median": 90.0, "p10": 90.0, "p90": 90.0}
    q1 = _section(report.render(r), "## 第 1 題", "## 第 2 題")
    assert "95（95～101）" in q1 and "90（每次都一樣）" in q1


def test_main_context_counts_the_draws_against_the_bars():
    r = make()
    m, b = r["q4"]["main"], r["q4"]["bench"]
    ps = r["scenarios"][m["scenario"]]["per_seed"]
    ps["cagr"] = [b["cagr"] - 0.02, b["cagr"], b["cagr"] + 0.01, b["cagr"] - 0.005, b["cagr"] - 0.0101]
    ps["mdd"] = [b["mdd"] * 0.6, b["mdd"] * 0.45, b["mdd"] * 0.7, b["mdd"] * 0.49, b["mdd"] * 0.8]
    q4 = _section(report.render(r), "### 主要判定", "### 兩個希望")
    assert "3 次達到報酬那一項的門檻，2 次達到回檔那一項的門檻，兩項同時達到的有 2 次" in q4
    assert report.pct(b["mdd"] * 0.45) in q4
    only = next(c for c in r["q4"]["combos"] if c["share"] == 0 and c["trend"])
    assert f"最大回檔 {report.pct(only['mdd'])}，是 0050 的 {report.ratio(only['dd_ratio'])}" in q4


def test_main_context_where_the_drawdown_happened_only_when_the_dict_shows_it():
    r = make()
    q4 = _section(report.render(r), "### 主要判定", "### 兩個希望")
    assert "最深的那次下跌" not in q4            # the hand-written dict's p2 mdd differs from the full one
    k = r["q4"]["main"]["scenario"]
    r["scenarios"][k]["p2"]["mdd"] = dict(r["scenarios"][k]["full"]["mdd"])
    q4 = _section(report.render(r), "### 主要判定", "### 兩個希望")
    assert "最深的那次下跌發生在 2019 年以後" in q4
    assert report.pct(r["benchmarks"]["0050"]["p2"]["mdd"]) in q4
    assert "發生在 2007–2018 那一段" in q4       # 0050's full mdd equals its p1 mdd in BENCH


def test_question_4_points_at_the_0050_doubt_and_limits_state_the_standard():
    text = report.render(make())
    assert "見「這份回測不能說明什麼」第 5 點" in _section(text, "## 第 4 題", "### 主要判定")
    lim = _section(text, "## 這份回測不能說明什麼", "## 變更紀錄")
    assert "「相符」一欄記為「否」" in lim and "0.5 個百分點" in lim


def test_summary_does_not_compare_trend_off_combinations_with_half():
    r = make()
    head = _section(report.render(r), "## 先講結論", "## 這次回測怎麼做的")
    for c in r["q4"]["combos"]:
        if not c["trend"] and c["share"] != 0:
            assert report.ratio(c["dd_ratio"]) not in head


def test_summary_question_2_has_the_caveat_and_both_segments():
    r = make()
    head = _section(report.render(r), "## 先講結論", "## 這次回測怎麼做的")
    line = next(l for l in head.splitlines() if "第 2 題" in l)
    sc, q2 = r["scenarios"], r["q2"]
    for k in ("p1", "p2"):
        d = sc[q2["scenarios"]["yes"]][k]["cagr"]["median"] - sc[q2["scenarios"]["no"]][k]["cagr"]["median"]
        assert report.ppa(d) in line
    assert "不是證明買回一定有用" in line
