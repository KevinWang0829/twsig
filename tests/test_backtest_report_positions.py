"""Positional check of the backtest report: every metric of every scenario, period and statistic in the
hand-written result dict below has its own sentinel value, and each table cell and each checked sentence must
show exactly the value that belongs to its row, column or label. A cell that shows a value from the wrong
scenario, the wrong period, or p10/p90 instead of the median fails here."""
import random

import pytest

from twsig.backtest import report, spec
from twsig.backtest.report import n, pct, pp, ppa, ratio

PERIODS = ("full", "p1", "p2")
SEEDS = [0, 1, 2, 3, 4]


class _Seq:
    """Distinct sentinels: fractions on a 0.13-percentage-point grid (distinct at one decimal) and whole counts,
    drawn in a shuffled order so that differences between two scenarios are not all the same."""

    def __init__(self, size=800):
        self.fracs = list(range(1, size + 1))
        self.counts = list(range(1, size + 1))
        random.Random(7).shuffle(self.fracs)
        random.Random(11).shuffle(self.counts)
        self.k = 0

    def frac(self, sign=1.0):
        return sign * (0.0100 + 0.0013 * self.fracs.pop())

    def count(self):
        return float(100 + 7 * self.counts.pop())

    def year(self):
        self.k += 1
        return str(2007 + self.k % 19)


def _summary(q):
    return {"cagr": q.frac(), "mdd": q.frac(-1), "worst_year": q.frac(-1), "worst_year_label": q.year(),
            "worst_year_partial": False, "recovery_days": int(q.count()), "recovery_open": False}


def _scen(q, share, rule, rebuy, trend):
    single = share == 0
    cfg = {"share": float(share), "exit_rule": rule, "rebuy": rebuy, "trend": trend}
    if single:
        sums = {p: _summary(q) for p in PERIODS}
        counts = {k: q.count() for k in ("buys", "sells", "halts", "switches")}
        out = {"config": cfg, "n_runs": 1, "seeds": SEEDS[:1],
               "counts": {k: {"median": v, "p10": v, "p90": v} for k, v in counts.items()},
               "per_seed": {"cagr": [sums["full"]["cagr"]], "mdd": [sums["full"]["mdd"]]},
               "single": {**sums, "counts": {k: int(v) for k, v in counts.items()}}}
        for p in PERIODS:
            s = sums[p]
            out[p] = {k: {"median": float(s[k]), "p10": float(s[k]), "p90": float(s[k])}
                      for k in ("cagr", "mdd", "worst_year", "recovery_days")}
            out[p].update(worst_year_label={"counts": {s["worst_year_label"]: 1}},
                          worst_year_partial={"n_true": 0, "n": 1}, recovery_open={"n_true": 0, "n": 1})
        return out
    out = {"config": cfg, "n_runs": len(SEEDS), "seeds": SEEDS,
           "counts": {k: {"median": q.count(), "p10": q.count(), "p90": q.count()}
                      for k in ("buys", "sells", "halts", "switches")},
           "per_seed": {"cagr": [q.frac() for _ in SEEDS], "mdd": [q.frac(-1) for _ in SEEDS]}}
    for p in PERIODS:
        out[p] = {"cagr": {s: q.frac() for s in ("median", "p10", "p90")},
                  "mdd": {s: q.frac(-1) for s in ("median", "p10", "p90")},
                  "worst_year": {s: q.frac(-1) for s in ("median", "p10", "p90")},
                  "recovery_days": {s: q.count() for s in ("median", "p10", "p90")},
                  "worst_year_label": {"counts": {q.year(): len(SEEDS)}},
                  "worst_year_partial": {"n_true": 0, "n": len(SEEDS)},
                  "recovery_open": {"n_true": 0, "n": len(SEEDS)}}
    return out


def _key(share, rule, rebuy, trend):
    return f"w={float(share):g},exit={rule},rebuy={int(rebuy)},trend={int(trend)}"


def _med(scen):
    return {"cagr": scen["full"]["cagr"]["median"], "mdd": scen["full"]["mdd"]["median"]}


def sentinel_results():
    q = _Seq()
    sc = {}
    bench = {p: _summary(q) for p in PERIODS}
    tr = {p: _summary(q) for p in PERIODS}
    q1 = {"control": spec.CONTROL, "table": {}, "scenarios": {}}
    for rule in (*spec.EXIT_RULES, spec.CONTROL):
        k = _key(spec.Q1_SHARE, rule, False, False)
        sc[k] = _scen(q, spec.Q1_SHARE, rule, False, False)
        q1["scenarios"][rule] = k
        q1["table"][rule] = _med(sc[k])
    ctl = q1["table"][spec.CONTROL]["cagr"]
    q1.update(control_cagr=ctl, threshold=ctl - spec.Q1_GAP)
    for rule in spec.EXIT_RULES:
        t = q1["table"][rule]
        t.update(gap_cagr=t["cagr"] - ctl, qualifies=t["cagr"] >= q1["threshold"])
    qual = [r for r in spec.EXIT_RULES if q1["table"][r]["qualifies"]]
    sel = max(qual, key=lambda r: q1["table"][r]["mdd"]) if qual else \
        max(spec.EXIT_RULES, key=lambda r: q1["table"][r]["cagr"])
    q1.update(selected=sel, within_gap=bool(qual),
              cost_pp=None if qual else (ctl - q1["table"][sel]["cagr"]) * 100)
    kyes = _key(spec.Q1_SHARE, sel, True, False)
    sc[kyes] = _scen(q, spec.Q1_SHARE, sel, True, False)
    no, yes = _med(sc[q1["scenarios"][sel]]), _med(sc[kyes])
    q2 = {"exit_rule": sel, "scenarios": {"no": q1["scenarios"][sel], "yes": kyes}, "no": no, "yes": yes,
          "gain": yes["cagr"] - no["cagr"], "deepening": no["mdd"] - yes["mdd"]}
    q2.update(gain_ok=q2["gain"] >= spec.Q2_GAIN, drawdown_ok=q2["deepening"] <= spec.Q2_DD)
    rb = q2["rebuy"] = bool(q2["gain_ok"] and q2["drawdown_ok"])
    combos = []
    for w in spec.SHARES:
        for t in (False, True):
            k = _key(w, sel, rb, t)
            if w == spec.Q1_SHARE and not t:
                k = kyes if rb else q1["scenarios"][sel]
            if k not in sc:
                sc[k] = _scen(q, w, sel, rb, t)
            m = _med(sc[k])
            combos.append({"share": w, "trend": t, "scenario": k, **m, "gap_cagr": m["cagr"] - bench["full"]["cagr"],
                           "dd_ratio": m["mdd"] / bench["full"]["mdd"], "beats": m["cagr"] > bench["full"]["cagr"],
                           "return_ok": m["cagr"] >= bench["full"]["cagr"] - spec.Q4_GAP,
                           "drawdown_ok": (m["mdd"] / bench["full"]["mdd"] <= spec.Q4_DD_RATIO) if t else None})
    main = dict(next(c for c in combos if c["share"] == spec.Q4_MAIN_SHARE and c["trend"]))
    main.pop("beats")
    main["passed"] = bool(main["return_ok"] and main["drawdown_ok"])
    q3 = {"exit_rule": sel, "rebuy": rb}
    for name, t in (("off", False), ("on", True)):
        k = _key(0, sel, rb, t)
        single = sc[k]["single"]
        q3[name] = {"scenario": k, "counts": single["counts"],
                    "switches": {"full": single["counts"]["switches"], "p1": int(q.count()), "p2": int(q.count())},
                    **{p: single[p] for p in PERIODS}}
    return {"asof": "2026-11-26", "start": "2007-01-02", "commit": "sentinel", "seeds": SEEDS,
            "periods": {"full": ["2007-01-02", "2026-11-26"], "p1": ["2007-01-02", "2018-12-31"],
                        "p2": ["2019-01-01", "2026-11-26"]},
            "benchmarks": {"0050": bench, "tr_index": tr}, "sanity": {"max_abs_diff": 0.0, "tolerance": 1e-12},
            "scenarios": sc, "q1": q1, "q2": q2, "q3": q3,
            "q4": {"exit_rule": sel, "rebuy": rb, "bench": {"cagr": bench["full"]["cagr"], "mdd": bench["full"]["mdd"]},
                   "combos": combos, "main": main}}


# ---------------- parsing the rendered markdown ----------------

def _tables(text):
    out, cur = [], []
    for line in text.splitlines() + [""]:
        if line.startswith("|"):
            cur.append([c.strip() for c in line.strip()[1:-1].split("|")])
        elif cur:
            out.append(cur)
            cur = []
    return [(t[0], t[2:]) for t in out]


def _table(section, must, nlabel=1):
    """The one table in `section` whose header contains every name in `must`, as {row label: {header: cell}}."""
    found = [(h, rows) for h, rows in _tables(section) if all(m in h for m in must)]
    assert len(found) == 1, (must, [h for h, _ in _tables(section)])
    h, rows = found[0]
    return {tuple(r[:nlabel]) if nlabel > 1 else r[0]: dict(zip(h, r)) for r in rows}


def _section(text, start, end):
    return text[text.index(start):text.index(end)]


def _rng(d):
    return f"{pct(d['p10'])} ～ {pct(d['p90'])}"


def _worst(sp):
    (label,) = sp["worst_year_label"]["counts"]
    return f"{pct(sp['worst_year']['median'])}（{label} 年）"


def _count(d, single):
    if single:
        return n(d["median"])
    return f"{n(d['median'])}（{n(d['p10'])}～{n(d['p90'])}）"


@pytest.fixture(scope="module")
def rt():
    r = sentinel_results()
    return r, report.render(r)


PER = {"full": "全期 2007–2026", "p1": "2007–2018", "p2": "2019 年以後"}
NAMES = report._rule_names()


def test_question_1_tables(rt):
    r, text = rt
    sec = _section(text, "## 第 1 題", "## 第 2 題")
    sc, q1, bench = r["scenarios"], r["q1"], r["benchmarks"]["0050"]
    main = _table(sec, ["做法", "買進次數"])
    ranges = [t for t in _tables(sec) if t[0] == ["做法", "年化報酬", "最大回檔"]]
    assert len(ranges) == 1
    ranges = {row[0]: dict(zip(ranges[0][0], row)) for row in ranges[0][1]}
    seg = _table(sec, ["做法", f"年化報酬 {PER['p1']}"])
    for rule in (*spec.EXIT_RULES, spec.CONTROL):
        s = sc[q1["scenarios"][rule]]
        row = main[NAMES[rule]]
        assert row["年化報酬"] == pct(s["full"]["cagr"]["median"])
        assert row["最大回檔"] == pct(s["full"]["mdd"]["median"])
        assert row["最差的一年"] == _worst(s["full"])
        assert row["回到高點最久（交易日）"] == _count(s["full"]["recovery_days"], False)
        assert row["買進次數"] == _count(s["counts"]["buys"], False)
        assert row["賣出次數"] == _count(s["counts"]["sells"], False)
        assert ranges[NAMES[rule]]["年化報酬"] == _rng(s["full"]["cagr"])
        assert ranges[NAMES[rule]]["最大回檔"] == _rng(s["full"]["mdd"])
        for p in ("p1", "p2"):
            assert seg[NAMES[rule]][f"年化報酬 {PER[p]}"] == pct(s[p]["cagr"]["median"])
            assert seg[NAMES[rule]][f"最大回檔 {PER[p]}"] == pct(s[p]["mdd"]["median"])
    b = main["對照：一直抱 0050"]
    assert b["年化報酬"] == pct(bench["full"]["cagr"]) and b["最大回檔"] == pct(bench["full"]["mdd"])
    assert b["最差的一年"] == f"{pct(bench['full']['worst_year'])}（{bench['full']['worst_year_label']} 年）"
    assert b["回到高點最久（交易日）"] == n(bench["full"]["recovery_days"])
    for p in ("p1", "p2"):
        assert seg["對照：一直抱 0050"][f"年化報酬 {PER[p]}"] == pct(bench[p]["cagr"])
        assert seg["對照：一直抱 0050"][f"最大回檔 {PER[p]}"] == pct(bench[p]["mdd"])


def test_question_1_sentences(rt):
    r, text = rt
    sc, q1, bench = r["scenarios"], r["q1"], r["benchmarks"]["0050"]
    sel = q1["selected"]
    buys = lambda rule: n(sc[q1["scenarios"][rule]]["counts"]["buys"]["median"])
    head = _section(text, "## 先講結論", "## 這次回測怎麼做的")
    line = next(l for l in head.splitlines() if "第 1 題" in l)
    assert ppa(q1["table"][sel]["gap_cagr"]) in line
    assert f"買進 {buys(sel)} 次" in line and f"買進 {buys(spec.CONTROL)} 次" in line
    assert "只買進" not in line          # the sentinel's 抱滿一年 bought more; the other case: test_only_when_hold250_bought_fewer
    assert f"{pct(q1['table'][sel]['mdd'])}、抱滿一年 {pct(q1['table'][spec.CONTROL]['mdd'])}、" \
           f"一直抱 0050 {pct(bench['full']['mdd'])}" in line
    sec = _section(text, "## 第 1 題", "## 第 2 題")
    order = sorted([(report._short_names()[rule], sc[q1["scenarios"][rule]]["p2"]["mdd"]["median"])
                    for rule in (*spec.EXIT_RULES, spec.CONTROL)] + [("一直抱 0050", bench["p2"]["mdd"])],
                   key=lambda x: -x[1])
    assert "由淺到深：" + "、".join(f"{k} {pct(x)}" for k, x in order) in sec


def test_question_2_tables_and_sentences(rt):
    r, text = rt
    sec = _section(text, "## 第 2 題", "## 第 3 題")
    sc, q2 = r["scenarios"], r["q2"]
    main = _table(sec, ["做法", "買進次數"])
    rng = _table(sec, ["做法", "年化報酬（第 10～第 90 百分位）"])
    for label, k in (("不買回", "no"), ("買回", "yes")):
        s = sc[q2["scenarios"][k]]
        assert main[label]["年化報酬"] == pct(s["full"]["cagr"]["median"])
        assert main[label]["最大回檔"] == pct(s["full"]["mdd"]["median"])
        assert main[label]["買進次數"] == _count(s["counts"]["buys"], False)
        assert rng[label]["年化報酬（第 10～第 90 百分位）"] == _rng(s["full"]["cagr"])
        assert rng[label]["最大回檔（第 10～第 90 百分位）"] == _rng(s["full"]["mdd"])
        for p in ("p1", "p2"):
            assert rng[label][f"年化報酬 {PER[p]}"] == pct(s[p]["cagr"]["median"])
    head = _section(text, "## 先講結論", "## 這次回測怎麼做的")
    line = next(l for l in head.splitlines() if "第 2 題" in l)
    no, yes = sc[q2["scenarios"]["no"]], sc[q2["scenarios"]["yes"]]
    for p in ("p1", "p2"):
        assert f"{report._sp(PER[p])}{report._more_less(yes[p]['cagr']['median'] - no[p]['cagr']['median'])}" in line
    assert ppa(q2["gain"]) in line and ppa(q2["deepening"]) in line


def test_question_3_table_and_sentences(rt):
    r, text = rt
    sec = _section(text, "## 第 3 題", "## 第 4 題")
    q3 = r["q3"]
    t = _table(sec, [f"{PER['full']}，關"])
    for p in PERIODS:
        for lab, x in (("關", q3["off"]), ("開", q3["on"])):
            col = f"{PER[p]}，{lab}"
            assert t["年化報酬"][col] == pct(x[p]["cagr"])
            assert t["最大回檔"][col] == pct(x[p]["mdd"])
            assert t["最差的一年"][col] == f"{pct(x[p]['worst_year'])}（{x[p]['worst_year_label']} 年）"
            assert t["回到高點最久（交易日）"][col] == n(x[p]["recovery_days"])
            assert t["趨勢規則切換次數"][col] == n(x["switches"][p])
    seg = next(l for l in sec.splitlines() if l.startswith("分兩段看："))
    for p in ("p1", "p2"):
        d = q3["on"][p]["cagr"] - q3["off"][p]["cagr"]
        assert f"{report._seg(PER, p)}{'少賺' if d < 0 else '沒有少賺'}：開比關每年{report._more_less(d)}" in seg
        assert f"最大回檔 {pct(q3['on'][p]['mdd'])}（開）對 {pct(q3['off'][p]['mdd'])}（關）" in seg


def test_question_4_tables(rt):
    r, text = rt
    sec = _section(text, "## 第 4 題", "### 主要判定")
    sc, q4, bench = r["scenarios"], r["q4"], r["benchmarks"]["0050"]
    main = _table(sec, ["判定"], 2)
    counts = _table(sec, ["停止交易而結清"], 2)
    segs = _table(sec, ["年化報酬範圍"], 2)
    for c in q4["combos"]:
        s = sc[c["scenario"]]
        one = s["n_runs"] == 1
        key = (report._share(c["share"]), report._onoff(c["trend"]))
        row = main[key]
        assert row["年化報酬"] == pct(s["full"]["cagr"]["median"])
        assert row["最大回檔"] == pct(s["full"]["mdd"]["median"])
        assert row["對 0050 差距（百分點）"] == pp(s["full"]["cagr"]["median"] - bench["full"]["cagr"])
        assert row["回檔是 0050 的"] == ratio(s["full"]["mdd"]["median"] / bench["full"]["mdd"])
        cr = counts[key]
        assert cr["最差的一年"] == _worst(s["full"])
        assert cr["回到高點最久（交易日）"] == _count(s["full"]["recovery_days"], one)
        for k, col in (("buys", "買進次數"), ("sells", "賣出次數"), ("halts", "停止交易而結清"),
                       ("switches", "趨勢規則切換")):
            assert cr[col] == _count(s["counts"][k], one)
        sr = segs[key]
        assert sr["年化報酬範圍"] == ("只算一次" if one else _rng(s["full"]["cagr"]))
        assert sr["最大回檔範圍"] == ("只算一次" if one else _rng(s["full"]["mdd"]))
        for p in ("p1", "p2"):
            assert sr[f"年化報酬 {PER[p]}"] == pct(s[p]["cagr"]["median"])
            assert sr[f"最大回檔 {PER[p]}"] == pct(s[p]["mdd"]["median"])


def test_question_4_verdict_and_context_sentences(rt):
    r, text = rt
    q4, sc = r["q4"], r["scenarios"]
    m, b = q4["main"], q4["bench"]
    sec = _section(text, "### 主要判定", "### 兩個希望")
    assert f"年化報酬 {pct(m['cagr'])}，比 0050（{pct(b['cagr'])}）" in sec
    assert f"最大回檔 {pct(m['mdd'])}，是 0050（{pct(b['mdd'])}）的 {ratio(m['dd_ratio'])}" in sec
    assert pct(b["mdd"] * spec.Q4_DD_RATIO) in sec
    assert f"最淺的一次是 {pct(max(sc[m['scenario']]['per_seed']['mdd']))}" in sec
    only = next(c for c in q4["combos"] if c["share"] == 0 and c["trend"])
    assert f"最大回檔 {pct(only['mdd'])}，是 0050 的 {ratio(only['dd_ratio'])}" in sec


def test_limits_segment_sentence(rt):
    r, text = rt
    lim = _section(text, "## 這份回測不能說明什麼", "## 變更紀錄")
    bench = r["benchmarks"]["0050"]
    ms = r["scenarios"][r["q4"]["main"]["scenario"]]
    line = next(l for l in lim.splitlines() if l.startswith("3."))
    assert f"0050 本身 {PER['p1']} 年化 {pct(bench['p1']['cagr'])}、{PER['p2']} {pct(bench['p2']['cagr'])}" in line
    for p in ("p1", "p2"):
        x = ms[p]["cagr"]["median"]
        assert f"{PER[p]} {pct(x)}（對 0050 {pp(x - bench[p]['cagr'])} 個百分點）" in line


# ---------------- the remaining cells and sentences ----------------

SHORT = report._short_names()


def _p2_order(r):
    sc, q1, bench = r["scenarios"], r["q1"], r["benchmarks"]["0050"]
    rows = [(rule, sc[q1["scenarios"][rule]]["p2"]["mdd"]["median"]) for rule in (*spec.EXIT_RULES, spec.CONTROL)]
    return sorted(rows + [("0050", bench["p2"]["mdd"])], key=lambda x: -x[1])


def test_question_2_remaining_columns_and_conclusion(rt):
    r, text = rt
    sec = _section(text, "## 第 2 題", "## 第 3 題")
    sc, q2 = r["scenarios"], r["q2"]
    main = _table(sec, ["做法", "買進次數"])
    for label, k in (("不買回", "no"), ("買回", "yes")):
        s = sc[q2["scenarios"][k]]
        assert main[label]["最差的一年"] == _worst(s["full"])
        assert main[label]["回到高點最久（交易日）"] == _count(s["full"]["recovery_days"], False)
        assert main[label]["賣出次數"] == _count(s["counts"]["sells"], False)
    no, yes = (sc[q2["scenarios"][k]]["full"] for k in ("no", "yes"))
    gain = yes["cagr"]["median"] - no["cagr"]["median"]
    deep = no["mdd"]["median"] - yes["mdd"]["median"]
    dd = f"最大回檔加深 {ppa(deep)} 個百分點" if deep > 0 else f"最大回檔變淺 {ppa(deep)} 個百分點"
    assert f"結論：買回的年化報酬{report._more_less(gain)}，{dd}。" in sec


def test_summary_verdict_question_3_and_question_4_lines(rt):
    r, text = rt
    head = _section(text, "## 先講結論", "## 這次回測怎麼做的")
    q4, q3 = r["q4"], r["q3"]
    m, b = q4["main"], q4["bench"]
    bar = b["mdd"] * spec.Q4_DD_RATIO
    para = next(l for l in head.splitlines() if l.startswith("報酬那一項"))
    if m["return_ok"]:
        assert f"比 0050（{pct(b['cagr'])}）{report._more_less(m['cagr'] - b['cagr'])}" in para
    else:
        assert f"少 {ppa(m['cagr'] - b['cagr'])} 個百分點" in para
        assert f"超出 {ppa(m['cagr'] - b['cagr'] + spec.Q4_GAP)} 個百分點" in para
    assert f"也就是 {pct(bar)} 或更淺" in para
    if not m["drawdown_ok"]:
        assert f"比門檻深 {ppa(m['mdd'] - bar)} 個百分點" in para
    l3 = next(l for l in head.splitlines() if "第 3 題" in l)
    off, on = q3["off"]["full"], q3["on"]["full"]
    assert (f"最大回檔從 {pct(off['mdd'])} 變成 {pct(on['mdd'])}，年化報酬從 {pct(off['cagr'])} 變成 "
            f"{pct(on['cagr'])}") in l3
    l4 = next(l for l in head.splitlines() if "第 4 題" in l)
    sc, bench = r["scenarios"], r["benchmarks"]["0050"]
    pairs = [f"{ratio(sc[c['scenario']]['full']['mdd']['median'] / bench['full']['mdd'])}（個股 {report._share(c['share'])}）"
             for c in q4["combos"] if c["trend"]]
    assert "最大回檔分別是 0050 的 " + "、".join(pairs) in l4


def test_question_1_choice_bullets_counts_cost_and_protection(rt):
    r, text = rt
    sec = _section(text, "## 第 1 題", "## 第 2 題")
    sc, q1, bench = r["scenarios"], r["q1"], r["benchmarks"]["0050"]
    med = lambda rule, m, p="full": sc[q1["scenarios"][rule]][p][m]["median"]
    buys = lambda rule: n(sc[q1["scenarios"][rule]]["counts"]["buys"]["median"])
    for rule in spec.EXIT_RULES:
        gap = med(rule, "cagr") - med(spec.CONTROL, "cagr")
        ok = "符合門檻" if med(rule, "cagr") >= med(spec.CONTROL, "cagr") - spec.Q1_GAP else "不符合門檻"
        assert f"- {NAMES[rule]}：年化報酬比抱滿一年{report._more_less(gap)}，{ok}；最大回檔 {pct(med(rule, 'mdd'))}。" in sec
    order = (*spec.EXIT_RULES, spec.CONTROL)
    assert "（中位數：" + "、".join(f"{SHORT[rule]} {buys(rule)} 次" for rule in order) + "）" in sec
    sel = q1["selected"]
    cost = next(l for l in sec.splitlines() if l.startswith("設計文件把賣出線看成"))
    g = med(sel, "cagr") - med(spec.CONTROL, "cagr")
    if not q1["within_gap"]:
        assert f"每年大約花掉 {(-g) * 100:.2f} 個百分點" in cost
    elif g >= 0:
        assert f"每年多 {ppa(g)} 個百分點" in cost
    else:
        assert f"每年大約花掉 {ppa(g)} 個百分點" in cost
    assert f"「{SHORT[sel]}」買進 {buys(sel)} 次，抱滿一年{'只' if float(buys(spec.CONTROL)) < float(buys(sel)) else ''}買進 {buys(spec.CONTROL)} 次" in cost
    assert (f"全期最大回檔「{SHORT[sel]}」{pct(med(sel, 'mdd'))}、一直抱 0050 {pct(bench['full']['mdd'])}、"
            f"抱滿一年 {pct(med(spec.CONTROL, 'mdd'))}") in cost
    order2 = _p2_order(r)
    place = [x[0] for x in order2].index(sel) + 1
    assert f"「{SHORT[sel]}」排第 {place}（共 {len(order2)} 個）" in cost
    deeper = med(sel, "mdd", "p2") < bench["p2"]["mdd"] and med(sel, "mdd", "p2") < med(spec.CONTROL, "mdd", "p2")
    assert ("比一直抱 0050 和抱滿一年都深" in cost) == deeper


def _with_selected_deepest_in_p2(r):
    """A variant: the selected rule's 2019-onward drawdown is the deepest of all five."""
    q1, sc = r["q1"], r["scenarios"]
    sel = sc[q1["scenarios"][q1["selected"]]]["p2"]["mdd"]
    sel["median"] = -1.9871            # deeper than any sentinel
    return r


def test_question_1_protection_sentence_in_a_variant():
    r = _with_selected_deepest_in_p2(sentinel_results())
    sec = _section(report.render(r), "## 第 1 題", "## 第 2 題")
    cost = next(l for l in sec.splitlines() if l.startswith("設計文件把賣出線看成"))
    sel = SHORT[r["q1"]["selected"]]
    assert f"「{sel}」排第 5（共 5 個）" in cost and "比一直抱 0050 和抱滿一年都深" in cost


def test_question_3_trade_off_sentence(rt):
    r, text = rt
    sec = _section(text, "## 第 3 題", "## 第 4 題")
    off, on = r["q3"]["off"]["full"], r["q3"]["on"]["full"]
    combo0 = next(c for c in r["q4"]["combos"] if c["share"] == 0 and c["trend"])
    line = next(l for l in sec.splitlines() if l.startswith("**在這段歷史裡"))
    if on["mdd"] > off["mdd"]:
        assert f"從 {pct(off['mdd'])} 變成 {pct(on['mdd'])}（是 0050 的 {ratio(on['mdd'] / r['benchmarks']['0050']['full']['mdd'])}）" in line
        assert combo0["dd_ratio"] == on["mdd"] / r["benchmarks"]["0050"]["full"]["mdd"]
    else:
        assert f"最大回檔從 {pct(off['mdd'])} 變成 {pct(on['mdd'])}" in line
    assert f"{pct(off['cagr'])} 變成 {pct(on['cagr'])}" in line


def test_question_4_reference_sentence_and_two_wishes(rt):
    r, text = rt
    sec = _section(text, "## 第 4 題", "## 這份回測不能說明什麼")
    sc, b, tr = r["scenarios"], r["benchmarks"]["0050"]["full"], r["benchmarks"]["tr_index"]["full"]
    assert (f"對照：0050 年化報酬 {pct(b['cagr'])}、最大回檔 {pct(b['mdd'])}；加權報酬指數（不計成本，只當參考）"
            f"年化報酬 {pct(tr['cagr'])}、最大回檔 {pct(tr['mdd'])}。") in sec
    for w in spec.SHARES:
        f = {c["trend"]: sc[c["scenario"]]["full"] for c in r["q4"]["combos"] if c["share"] == w}
        off, on = f[False], f[True]
        assert (f"- 個股 {report._share(w)}：關 {pct(off['cagr']['median'])}、最大回檔 {pct(off['mdd']['median'])}；"
                f"開 {pct(on['cagr']['median'])}、最大回檔 {pct(on['mdd']['median'])}。") in sec


def test_main_context_where_and_draw_counts():
    r = sentinel_results()
    q4, sc, bench = r["q4"], r["scenarios"], r["benchmarks"]["0050"]
    m, b = q4["main"], q4["bench"]
    s = sc[m["scenario"]]
    s["p2"]["mdd"]["median"] = s["full"]["mdd"]["median"]          # the main drawdown happened after 2018
    bench["p1"]["mdd"] = bench["full"]["mdd"]                       # and 0050's before 2019
    bar_c = b["cagr"] - spec.Q4_GAP
    s["per_seed"]["cagr"] = [bar_c - 0.001, bar_c + 0.001, bar_c, bar_c - 0.02, bar_c + 0.03]   # 3 meet
    s["per_seed"]["mdd"] = [b["mdd"] * x for x in (0.51, 0.49, 0.499, 0.3, 0.9)]               # 3 meet
    sec = _section(report.render(r), "### 主要判定", "### 兩個希望")
    assert ("3 次達到報酬那一項的門檻，3 次達到回檔那一項的門檻，兩項同時達到的有 2 次；"
            f"最大回檔最淺的一次是 {pct(b['mdd'] * 0.3)}；其餘 2 次的最大回檔都沒有達到回檔那一項的門檻。") in sec
    assert (f"主要組合全期的最大回檔 {pct(s['full']['mdd']['median'])}（中位數），和 2019 年以後那一段的相同，"
            f"也就是最深的那次下跌發生在 2019 年以後；同一段 0050 的最大回檔是 {pct(bench['p2']['mdd'])}。"
            f"比例 {ratio(s['full']['mdd']['median'] / bench['full']['mdd'])} 是拿它和 0050 全期的最大回檔 "
            f"{pct(bench['full']['mdd'])} 比（0050 的這次下跌發生在 2007–2018 那一段）。") in sec
    only = next(c for c in q4["combos"] if c["share"] == 0 and c["trend"])
    o = sc[only["scenario"]]["full"]["mdd"]["median"]
    assert (f"只開趨勢規則、沒有個股時，最大回檔 {pct(o)}，是 0050 的 {ratio(o / bench['full']['mdd'])}；"
            f"加上 20% 個股之後是 {pct(s['full']['mdd']['median'])}，是 0050 的 {ratio(m['dd_ratio'])}。") in sec


# ---------------- literal fragments (no renderer helper, no copied condition) ----------------

def _set_buys(r, sel_buys, control_buys):
    sc, q1 = r["scenarios"], r["q1"]
    sc[q1["scenarios"]["SPLIT"]]["counts"]["buys"]["median"] = sel_buys
    sc[q1["scenarios"]["HOLD250"]]["counts"]["buys"]["median"] = control_buys
    return r


def test_sentinel_selects_split():
    assert sentinel_results()["q1"]["selected"] == "SPLIT"      # the literal fragments below rely on it


def test_only_when_hold250_bought_fewer():
    text = report.render(_set_buys(sentinel_results(), 401.0, 95.0))
    head = _section(text, "## 先講結論", "## 這次回測怎麼做的")
    sec = _section(text, "## 第 1 題", "## 第 2 題")
    assert "但「分批」買進 401 次，抱滿一年只買進 95 次（中位數），所以這個差距不能全算在賣出線頭上" in head
    assert "但「分批」買進 401 次，抱滿一年只買進 95 次（中位數），所以這個差距不能全算在賣出線頭上" in sec


def test_no_only_when_hold250_bought_more():
    text = report.render(_set_buys(sentinel_results(), 95.0, 401.0))
    head = _section(text, "## 先講結論", "## 這次回測怎麼做的")
    sec = _section(text, "## 第 1 題", "## 第 2 題")
    assert "但「分批」買進 95 次，抱滿一年買進 401 次（中位數），所以這個差距不能全算在賣出線頭上" in head
    assert "但「分批」買進 95 次，抱滿一年買進 401 次（中位數），所以這個差距不能全算在賣出線頭上" in sec
    assert "只買進" not in text


def test_protection_sentence_shallow_case_literal():
    r = sentinel_results()
    sc, q1, bench = r["scenarios"], r["q1"], r["benchmarks"]["0050"]
    for rule, x in (("T15", -0.403), ("MA60", -0.504), ("SPLIT", -0.251), ("HOLD250", -0.302)):
        sc[q1["scenarios"][rule]]["p2"]["mdd"]["median"] = x
    bench["p2"]["mdd"] = -0.205        # order: 0050, 分批, 抱滿一年, 回落 15%, 跌破季線
    sec = _section(report.render(r), "## 第 1 題", "## 第 2 題")
    cost = next(l for l in sec.splitlines() if l.startswith("設計文件把賣出線看成"))
    assert "2019 年以後的最大回檔由淺到深，「分批」排第 2（共 5 個）。" in cost
    assert "都深" not in cost
    assert "由淺到深：一直抱 0050 −20.5%、分批 −25.1%、抱滿一年 −30.2%、回落 15% −40.3%、跌破季線 −50.4%。" in sec
