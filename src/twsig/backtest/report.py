"""Plain-language report of the registered full backtest -> reports/回測報告.md.

`render` is a pure function of the result dict that questions.run_all writes (reports/回測結果.json). It
computes nothing new: every figure is a value of that dict, or presentation arithmetic on such values
(percent formatting, the difference of two values, a value against a registered threshold). Registered
rule constants (thresholds, window lengths, costs) come from spec and config. The only figures that are not
in the result file are the three 0050 benchmark differences and the acceptance standard quoted from the
registration (BENCH_DOUBT, BENCH_ACCEPT_PP).

Verdicts: the only registered pass/fail verdict is q4.main.passed. Per-combination checks are shown as
numbers, never labelled as passed. Question 3 is reference only.
"""
from __future__ import annotations

import math
from pathlib import Path

from twsig import config
from twsig.backtest import spec
from twsig.studies import swing

# registrations/完整回測登記.md, 「已經看過什麼」 (from reports/資料驗收.md): this project's yearly 0050 return
# minus the issuer's NAV-based figure, in percentage points.
BENCH_DOUBT = (("2019", 0.53), ("2022", 0.42), ("2024", 0.49))
BENCH_ACCEPT_PP = 0.5     # the acceptance standard the 2019 gap exceeded (its 「相符」 cell reads 「否」)

# The report's change log. CHANGE_LOG_CHECKED_COMMIT is the result's `commit` (registration last changed in
# 0bd74e5, before the engine existed; result computed at e0aab98 and committed in e9d5489). CHANGED_AFTER_RESULT
# lists, oldest first, every commit after it that touched COMPUTATION_FILES, with what it changed; the test
# tests/test_backtest_report.py checks the list against `git log` and that the text names each commit. A
# commit that touches a computation file must be added here (and the backtest recomputed) before the test passes.
CHANGE_LOG_CHECKED_COMMIT = "e0aab987508195dfab5abcaffb1c1610c27180b4"
COMPUTATION_FILES = tuple(f"src/twsig/{f}" for f in (
    "backtest/spec.py", "backtest/market.py", "backtest/engine.py", "backtest/metrics.py", "backtest/questions.py",
    "signals/exitline.py", "signals/trend.py", "signals/revenue.py", "studies/swing.py", "panel.py", "stats.py",
    "config.py", "db.py"))
CHANGED_AFTER_RESULT = (
    ("a31d44d4d8ae0bbc8d51620298d59330e25a88d0",
     "波段檢驗的 `swing.trades` 多了一個選填的期間參數（給上櫃檢驗用）；不給時和原來一樣，回測不用它"),
    ("55ddaa7992aefd98fc9d1a54f00d0905a3b5f11e",
     "`Panel` 多了一個記錄欄位 `suspects_masked`（預設 false，記錄上櫃的可疑資料是否已排除），回測不讀它"),
    ("9aa32f273178e3f61ac23086c9012a8ffe12e4ec",
     "`config.py` 多了規則檔資料夾的路徑常數 `RULES_DIR`；成本、期間和其他常數都沒有改，回測不用它"),
    ("94c99eab0b207023e8e59112c8e7c68b92916404",
     "60 日平均和買回條件的算式從 `backtest/market.py` 搬到 `signals/exitline.py`，"
     "讓回測和每日狀態共用同一份；算式沒有改"),
    ("de89f2c55fce457cdb1b62d3e6a3a4f4e12b6a39",
     "先前的波段檢驗（`studies/swing.py`）的 60 日平均改用同一個 `exitline.ma60`；算式沒有改"),
    ("e2fcc92dd41d8fb927e41a8dde47f7d391ba9d29",
     "長期趨勢規則裡「收盤是否低於 200 日平均」那一步抽成 `signals.trend.below`，讓每日狀態共用；"
     "並刪掉波段檢驗裡沒有用到的常數 `MA_DAYS`；算式沒有改"),
    ("ad074c1c1af09adb3e2ad8fd92d926849c31dde9",
     "資料庫結構（`db.py`）多了兩張表 `holiday` 和 `px_extra`（休市日與其他證券的收盤價）；"
     "既有的表和欄位都沒有改，回測不讀這兩張表，沒有重新跑回測"),
)
# The public history of this repository starts at one commit, PUBLIC_START, whose files under src/ are byte for
# byte those of EARLIER_TIP, the last commit of the earlier history (kept privately). The commits listed above are
# in that earlier history. CHANGED_AFTER_PUBLIC_START continues the same list for the public history: every commit
# after PUBLIC_START that touched COMPUTATION_FILES, oldest first, with what it changed. The test checks whichever
# history the checkout holds (and, where both are present, that the computation files did not change at the join).
EARLIER_TIP = "d2ca8073b6c493c622b2cbda58464500a41210c5"
PUBLIC_START = "1bdcf575b4740cc71b34631d6786b65618d30172"
CHANGED_AFTER_PUBLIC_START = ()
CHANGE_LOG = (
    "登記檔 `registrations/完整回測登記.md` 自己的「變更紀錄」，列出了第一次登記之後補上的釐清"
    "（標「裁定（登記時補充）」的各項）。這些都是在任何回測計算之前寫的，沒有改動任何已同意的數字或門檻。",
    "結果算出之後，登記的規則沒有改過。計算結果的程式整理過幾次，沒有改動任何計算，逐次列在下面：",
    *(f"  - `{sha[:7]}`：{what}。" for sha, what in (*CHANGED_AFTER_RESULT, *CHANGED_AFTER_PUBLIC_START)),
    "最主要的整理是把 60 日平均和買回條件放到同一個地方，讓回測、每日狀態和先前的波段檢驗共用。"
    "在 `94c99ea` 之後、以及在最後一次整理 `e2fcc92` 之後，都用 `python -m twsig backtest`"
    "（後者經由 `python -m twsig research`）重新算過完整回測，和已 commit 的結果檔逐項相同；結果檔沒有被改寫。"
    "此外加上的是排版這份報告的程式（以及讓 `backtest` 指令順便產生這份報告）。到這份報告為止，沒有因為發現程式錯誤而改動結果。",
)

MINUS = "−"


# ---------------- formatting (presentation only) ----------------

def _f(x: float, nd: int, sign: bool = True) -> str:
    s = f"{x:+.{nd}f}" if sign else f"{x:.{nd}f}"
    return s.replace("-", MINUS)


def pct(x: float) -> str:
    """A fraction as a signed percent with one decimal: 0.1523 -> +15.2%."""
    return _f(x * 100, 1) + "%"


def pp(x: float) -> str:
    """A difference of two fractions as signed percentage points with two decimals."""
    return _f(x * 100, 2)


def ppa(x: float) -> str:
    """The size of a difference of two fractions in percentage points, unsigned."""
    return _f(abs(x) * 100, 2, False)


def ratio(x: float) -> str:
    """A ratio as an unsigned percent: 0.5479 -> 54.8%."""
    return _f(x * 100, 1, False) + "%"


def n(x) -> str:
    """A day or trade count; medians and percentiles of counts may be fractional."""
    x = float(x)
    return str(int(x)) if x.is_integer() else _f(x, 1, False)


def _whole(x) -> str:
    """A percentile of a count, rounded to a whole number (half up)."""
    return str(int(math.floor(float(x) + 0.5)))


def _ns(d: dict, single: bool = False) -> str:
    """A count: median with the 10th-90th percentiles rounded to whole numbers; a single run has no range."""
    if single:
        return n(d["median"])
    if d["p10"] == d["p90"] == d["median"]:
        return f"{n(d['median'])}（每次都一樣）"
    return f"{n(d['median'])}（{_whole(d['p10'])}～{_whole(d['p90'])}）"


def _counts(s: dict, key: str) -> str:
    return _ns(s["counts"][key], s["n_runs"] == 1)


def _rng(d: dict) -> str:
    return f"{pct(d['p10'])} ～ {pct(d['p90'])}"


def _more_less(x: float) -> str:
    """A difference of two fractions in words: 多 1.23 / 少 1.23 個百分點."""
    return f"{'多' if x >= 0 else '少'} {ppa(x)} 個百分點"


def _share(w: float) -> str:
    return f"{w * 100:g}%"


def _onoff(t: bool) -> str:
    return "開" if t else "關"


def _table(header: list, rows: list) -> list:
    out = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    out += ["| " + " | ".join(r) + " |" for r in rows]
    return out


# ---------------- names of rules and periods ----------------

def _rule_names() -> dict:
    return {"T15": f"從最高點回落 {spec.T15 * 100:g}% 就賣",
            "MA60": f"跌破季線（{spec.MA_DAYS} 日平均）就賣",
            "SPLIT": f"分批：回落 {spec.T15 * 100:g}% 賣一半、回落 {spec.T25 * 100:g}% 賣其餘",
            "HOLD250": f"抱滿一年（{spec.HOLD_DAYS} 個交易日）再賣"}


def _short_names() -> dict:
    return {"T15": f"回落 {spec.T15 * 100:g}%", "MA60": "跌破季線", "SPLIT": "分批",
            "HOLD250": "抱滿一年"}


def _sp(label: str) -> str:
    """A period label followed by Chinese text: a space only after a figure (2007–2018 多 / 2019 年以後多)."""
    return label if label.endswith("後") else label + " "


def _seg(per: dict, k: str) -> str:
    """「2007–2018 那一段」 / 「2019 年以後那一段」."""
    return f"{_sp(per[k])}那一段"


def _periods(r: dict) -> dict:
    p = r["periods"]
    return {"full": f"全期 {p['full'][0][:4]}–{p['full'][1][:4]}",
            "p1": f"{p['p1'][0][:4]}–{p['p1'][1][:4]}",
            "p2": f"{p['p2'][0][:4]} 年以後"}


# ---------------- cells from a scenario (SPREAD) or a single summary ----------------

def _worst_spread(sp: dict) -> str:
    counts = sp["worst_year_label"]["counts"]
    years = sorted(counts, key=lambda y: (-counts[y], y))
    if len(years) == 1:
        where = f"{years[0]} 年"
    else:
        where = "、".join(f"{y} 年 {counts[y]} 次" for y in years)
    partial = "，含不完整的年度" if sp["worst_year_partial"]["n_true"] else ""
    return f"{pct(sp['worst_year']['median'])}（{where}{partial}）"


def _worst_single(s: dict) -> str:
    partial = "，不完整的年度" if s["worst_year_partial"] else ""
    return f"{pct(s['worst_year'])}（{s['worst_year_label']} 年{partial}）"


def _recovery_spread(sp: dict, single: bool = False) -> str:
    k = sp["recovery_open"]["n_true"]
    note = f"；{k} 次到期末還沒回到高點，算到期末" if k else ""
    return f"{_ns(sp['recovery_days'], single)}{note}"


def _recovery_single(s: dict) -> str:
    return n(s["recovery_days"]) + ("（到期末還沒回到高點，算到期末）" if s["recovery_open"] else "")


def _row(scen: dict, key: str = "full") -> list:
    sp = scen[key]
    return [pct(sp["cagr"]["median"]), pct(sp["mdd"]["median"]), _worst_spread(sp),
            _recovery_spread(sp, scen["n_runs"] == 1)]


def _bench_row(s: dict) -> list:
    return [pct(s["cagr"]), pct(s["mdd"]), _worst_single(s), _recovery_single(s)]


METRIC_HEAD = ["年化報酬", "最大回檔", "最差的一年", "回到高點最久（交易日）"]


# ---------------- sections ----------------

def _verdict_lines(r: dict) -> dict:
    """The registered question-4 verdict in words: lead sentence and the two conditions."""
    q4 = r["q4"]
    m, b = q4["main"], q4["bench"]
    bar = b["mdd"] * spec.Q4_DD_RATIO
    combo = f"個股占比 {_share(m['share'])}、趨勢規則{_onoff(m['trend'])}"
    gap_allow = f"{spec.Q4_GAP * 100:g}"
    if m["return_ok"]:
        ret = (f"報酬那一項達標：年化報酬 {pct(m['cagr'])}，比 0050（{pct(b['cagr'])}）{_more_less(m['gap_cagr'])}"
               f"（門檻是落後不超過 {gap_allow} 個百分點）。")
    else:
        ret = (f"報酬那一項沒有達標：年化報酬 {pct(m['cagr'])}，比 0050（{pct(b['cagr'])}）少 {ppa(m['gap_cagr'])} 個百分點；"
               f"門檻是落後不超過 {gap_allow} 個百分點，超出 {ppa(m['gap_cagr'] + spec.Q4_GAP)} 個百分點。")
    half = f"{spec.Q4_DD_RATIO * 100:g}%"
    if m["drawdown_ok"]:
        dd = (f"回檔那一項達標：最大回檔 {pct(m['mdd'])}，是 0050（{pct(b['mdd'])}）的 {ratio(m['dd_ratio'])}"
              f"（門檻是 {half} 以內，也就是 {pct(bar)} 或更淺）。")
    else:
        dd = (f"回檔那一項沒有達標：最大回檔 {pct(m['mdd'])}，是 0050（{pct(b['mdd'])}）的 {ratio(m['dd_ratio'])}；"
              f"門檻是 {half} 以內，也就是 {pct(bar)} 或更淺，比門檻深 {ppa(m['mdd'] - bar)} 個百分點。")
    if m["passed"]:
        lead = f"**整套做法（{combo}）照登記的標準通過了。**"
    else:
        lead = f"**整套做法（{combo}）照登記的標準沒有通過。**"
    return {"lead": lead, "ret": ret, "dd": dd, "combo": combo}


def _buys(r: dict, rule: str) -> str:
    return n(r["scenarios"][r["q1"]["scenarios"][rule]]["counts"]["buys"]["median"])


def _turnover(r: dict) -> str:
    """The purchase-count confound of question 1, with the medians from the file."""
    sel = _short_names()[r["q1"]["selected"]]
    a, b = _buys(r, r["q1"]["selected"]), _buys(r, spec.CONTROL)
    only = "只" if float(b) < float(a) else ""
    return (f"但「{sel}」買進 {a} 次，抱滿一年{only}買進 {b} 次"
            "（中位數），所以這個差距不能全算在賣出線頭上")


def _q1_cost(r: dict) -> str:
    """What the exit line cost (or did not) in yearly return, always with the purchase-count confound."""
    q1 = r["q1"]
    sel = _short_names()[q1["selected"]]
    if not q1["within_gap"]:
        return (f"這份保險每年大約花掉 {_f(q1['cost_pp'], 2, False)} 個百分點的報酬"
                f"（抱滿一年的年化報酬減去「{sel}」的年化報酬）；{_turnover(r)}。")
    g = q1["table"][q1["selected"]]["gap_cagr"]
    if g >= 0:
        return (f"以年化報酬看，這份保險在這段歷史裡沒有少賺：「{sel}」比抱滿一年每年多 {ppa(g)} 個百分點；"
                f"{_turnover(r)}。")
    return f"這份保險每年大約花掉 {ppa(g)} 個百分點的報酬（「{sel}」比抱滿一年每年少這麼多）；{_turnover(r)}。"


def _q1_protection(r: dict) -> str:
    """The protection side of the selected exit line: drawdowns next to 0050 and 抱滿一年, and its place
    in the 2019-onward order (shallowest first)."""
    q1, sc, bench, per = r["q1"], r["scenarios"], r["benchmarks"]["0050"], _periods(r)
    short = _short_names()
    sel = q1["selected"]
    p2 = lambda rule: sc[q1["scenarios"][rule]]["p2"]["mdd"]["median"]
    order = sorted([(rule, p2(rule)) for rule in (*spec.EXIT_RULES, spec.CONTROL)] + [("0050", bench["p2"]["mdd"])],
                   key=lambda x: -x[1])
    place = [x[0] for x in order].index(sel) + 1
    out = (f"保護的一面：全期最大回檔「{short[sel]}」{pct(q1['table'][sel]['mdd'])}、一直抱 0050 "
           f"{pct(bench['full']['mdd'])}、抱滿一年 {pct(q1['table'][spec.CONTROL]['mdd'])}；"
           f"{per['p2']}的最大回檔由淺到深，「{short[sel]}」排第 {place}（共 {len(order)} 個）。")
    if p2(sel) < bench["p2"]["mdd"] and p2(sel) < p2(spec.CONTROL):
        out += f"在 {_seg(per, 'p2')}，「{short[sel]}」的最大回檔比一直抱 0050 和抱滿一年都深。"
    return out


def _q2_segments(r: dict) -> str:
    """The buy-back's return difference in each segment (medians of the two scenarios)."""
    q2, sc, per = r["q2"], r["scenarios"], _periods(r)
    no, yes = sc[q2["scenarios"]["no"]], sc[q2["scenarios"]["yes"]]
    parts = [f"{_sp(per[k])}{_more_less(yes[k]['cagr']['median'] - no[k]['cagr']['median'])}" for k in ("p1", "p2")]
    return "分兩段看，買回的年化報酬在 " + "、".join(parts)


def _q2_phrase(q2: dict) -> str:
    deep = q2["deepening"]
    dd = f"最大回檔加深 {ppa(deep)} 個百分點" if deep > 0 else f"最大回檔變淺 {ppa(deep)} 個百分點"
    return f"買回的年化報酬{_more_less(q2['gain'])}，{dd}"


def _summary(r: dict) -> list:
    q1, q2, q3 = r["q1"], r["q2"], r["q3"]
    names = _short_names()
    v = _verdict_lines(r)
    sel = names[q1["selected"]]
    g = q1["table"][q1["selected"]]["gap_cagr"]
    how = ("照登記的規則選出" if q1["within_gap"] else
           f"三種賣出線的年化報酬都比抱滿一年少超過 {spec.Q1_GAP * 100:g} 個百分點，照規則改選年化報酬最高的")
    s1 = (f"{how}「{sel}」。它的年化報酬比抱滿一年{_more_less(g)}，{_turnover(r)}。"
          f"最大回檔：「{sel}」{pct(q1['table'][q1['selected']]['mdd'])}、抱滿一年 {pct(q1['table'][spec.CONTROL]['mdd'])}、"
          f"一直抱 0050 {pct(r['benchmarks']['0050']['full']['mdd'])}。"
          "這是照規則做的選擇，不是證明這條線一定有用。")
    seg = _q2_segments(r)
    if q2["rebuy"]:
        s2 = f"照規則採用買回：{_q2_phrase(q2)}，都在登記的門檻內（{seg}）。"
    else:
        s2 = f"照規則不買回：{_q2_phrase(q2)}，沒有同時符合登記的門檻（{seg}）。"
    s2 += "這同樣是照規則做的選擇，不是證明買回一定有用。"
    on, off = q3["on"]["full"], q3["off"]["full"]
    s3 = (f"只放 0050、沒有個股時，開了趨勢規則，最大回檔從 {pct(off['mdd'])} 變成 {pct(on['mdd'])}，"
          f"年化報酬從 {pct(off['cagr'])} 變成 {pct(on['cagr'])}。這一題登記時就寫明不判定，最多只當「參考」。")
    q4 = r["q4"]
    beats = sum(bool(c["beats"]) for c in q4["combos"])
    on_ratios = "、".join(f"{ratio(c['dd_ratio'])}（個股 {_share(c['share'])}）" for c in q4["combos"] if c["trend"])
    s4 = (f"{'通過' if q4['main']['passed'] else '沒有通過'}，細節在上一段。六種組合裡，年化報酬高於 0050 的有 {beats} 種；"
          f"趨勢規則開的組合，最大回檔分別是 0050 的 {on_ratios}（這些只是數字，只有主要組合有判定）。")
    return ["## 先講結論", "",
            f"{v['lead']}", "", f"{v['ret']}{v['dd']}", "",
            f"- **第 1 題，賣出線**：{s1}",
            f"- **第 2 題，買回**：{s2}",
            f"- **第 3 題，長期趨勢規則（參考）**：{s3}",
            f"- **第 4 題，整套做法**：{s4}",
            "",
            "回測裡的個股是機械挑出來的替代品，不是真正的點子；這裡測的是「怎麼處理個股」，不是選股。"
            "2019 年以後的上市資料已經用過好幾次，那一段的結果偏樂觀。整份報告最後有完整的限制。"]


def _method(r: dict) -> list:
    p = r["periods"]["full"]
    nseeds = len(r["seeds"])
    shares = "、".join(_share(w) for w in spec.SHARES)
    return ["## 這次回測怎麼做的", "",
            f"- 一筆錢從 {p[0]} 到 {p[1]}，預設全部放在 0050（用還原價，等於股利不花成本再投入）。",
            f"- 拿其中一部分買個股，個股占比試 {shares} 三種；最多同時 {spec.MAX_POS} 檔，"
            f"每檔用「當時總資產 × 個股占比 ÷ {spec.MAX_POS}」的錢，從 0050 賣出取得。個股的總市值已經到「總資產 × 個股占比」就不買新的，也不做再平衡。",
            f"- **個股從哪來**：成交夠熱絡的上市普通股裡，已公布的最新月營收不低於前一年的最高、"
            f"股價又創 {swing.HIGH_WINDOW} 個交易日新高的股票。同一天候選比空位多時隨機抽，"
            f"同一套規則換不同的抽法重做 {nseeds} 次。",
            f"- 收盤後決定，隔天開盤成交；整天鎖漲停買不到、鎖跌停賣不掉就順延。買進最多等 {spec.BUY_WAIT} 個交易日，"
            "還買不到就取消。賣掉個股的錢回到 0050；趨勢規則讓 0050 那部分空手時，這筆錢留作現金。",
            f"- 持股連續 {spec.HALT_DAYS} 個交易日沒有成交（停牌或下市）時，用最後的價格扣成本結清，叫「停止交易而結清」。",
            f"- **長期趨勢規則**（可開可關）：每個月第一個交易日，看加權報酬指數（台灣上市股票整體的指數，"
            f"股利算作再投入）上個月最後一天的收盤；低於它的 {spec.TREND_MA} 日平均（最近 {spec.TREND_MA} 個交易日收盤的平均）"
            "就把 0050 全部換成現金（利息算 0），回到平均之上再買回。它只管 0050 那部分。",
            f"- **成本**：每次買賣手續費 {config.FEE * 100:g}%，賣個股另有證交稅 {config.TAX_STOCK * 100:g}%，"
            f"賣 0050 證交稅 {config.TAX_ETF * 100:g}%。",
            "- **對照**：第一天把全部的錢買進 0050，一直抱到最後。",
            "- 四個問題依序回答，前一題的結論是後一題的設定。規則、門檻與判定方式都在計算之前寫進"
            " [完整回測登記.md](../registrations/完整回測登記.md)，判定由程式照門檻做出。",
            "- 這次回測**不能**說明的事（個股是機械替代品、2019 年以後的資料已用過多次、只有一段歷史等），"
            "寫在最後「這份回測不能說明什麼」。"]


def _reading(r: dict) -> list:
    nseeds = len(r["seeds"])
    return ["## 怎麼讀這些數字", "",
            "- **年化報酬**：平均每年賺多少（複利計算）。越高越好。",
            "- **最大回檔**：從之前的最高點，跌到之後最低點，最多跌掉多少。一律是負數，**越接近 0 越好**。",
            "- **最差的一年**：各個日曆年度裡報酬最低的那一年，括號是年份。抽選結果不一定是同一年，"
            "括號裡會寫每一年當最差的次數。",
            f"- **回到高點最久**：跌下來之後，要多少個交易日才回到之前的高點；取整段裡最久的那一次。"
            f"一年大約 {spec.HOLD_DAYS} 個交易日。",
            f"- **中位數與第 10／第 90 百分位**：候選太多時是隨機抽的，所以每個有個股的情境都重做了 {nseeds} 次。"
            f"中位數是 {nseeds} 個結果由低到高排在正中間的數；第 10 與第 90 百分位大約排在第 10% 與第 90% 的位置，"
            "十次裡大約有八次落在這兩個數之間。表格裡沒有特別說明的數字都是中位數，判定也只看全期的中位數。"
            "沒有個股的情境不用抽，只算一次，所以沒有範圍。",
            "- **交易次數**：個股買進與賣出的筆數（分批賣出每一批各算一次），以及趨勢規則切換的次數。"
            "次數的第 10／第 90 百分位四捨五入到整數；寫「每次都一樣」表示每一次抽選的次數都相同。",
            "- **回檔是 0050 的幾 %**：最大回檔除以 0050 的最大回檔，**越低越好**；登記的「回檔少一半」就是這個比例在 "
            f"{spec.Q4_DD_RATIO * 100:g}% 以內。",
            "- **百分點**：兩個百分比直接相減的差。"]


def _q1(r: dict) -> list:
    q1, sc, bench = r["q1"], r["scenarios"], r["benchmarks"]["0050"]
    names, short, per = _rule_names(), _short_names(), _periods(r)
    order = [*spec.EXIT_RULES, spec.CONTROL]
    share = sc[q1["scenarios"][spec.CONTROL]]["config"]["share"]
    out = ["## 第 1 題：賣出線選哪一種", "",
           f"情境：個股占比 {_share(share)}，不買回，趨勢規則關。",
           f"規則：三種賣出線裡，年化報酬不低於「抱滿一年」減 {spec.Q1_GAP * 100:g} 個百分點"
           f"（這次是 {pct(q1['threshold'])}）的，選最大回檔最淺的；都不符合時選年化報酬最高的，並寫出每年少賺多少。"
           "「抱滿一年」是「不賣」的代表。", "",
           f"{per['full']}（{len(r['seeds'])} 次抽選的中位數；買進與賣出次數的括號是第 10 與第 90 百分位）：", ""]
    rows = []
    for rule in order:
        s = sc[q1["scenarios"][rule]]
        rows.append([names[rule], *_row(s), _counts(s, "buys"), _counts(s, "sells")])
    rows.append(["對照：一直抱 0050", *_bench_row(bench["full"]), "—", "—"])
    out += _table(["做法", *METRIC_HEAD, "買進次數", "賣出次數"], rows)
    buys = "、".join(f"{short[rule]} {n(sc[q1['scenarios'][rule]]['counts']['buys']['median'])} 次" for rule in order)
    out += ["",
            f"**請注意買進次數差很多**（中位數：{buys}）。這不只是「什麼時候賣」的比較：賣掉一檔就空出一個位置，"
            "下一個新候選可以補進來；抱滿一年的位置要一年才換一次。所以賣出線和抱滿一年的差距，"
            "有一部分來自位置換得比較勤、一直換成剛創新高的新候選，不全是賣出時機的功勞。", "",
            f"{len(r['seeds'])} 次抽選的範圍（{per['full']}，第 10 到第 90 百分位）：", ""]
    out += _table(["做法", "年化報酬", "最大回檔"],
                  [[names[rule], _rng(sc[q1["scenarios"][rule]]["full"]["cagr"]),
                    _rng(sc[q1["scenarios"][rule]]["full"]["mdd"])] for rule in order])
    out += ["", "分兩段看（中位數）：", ""]
    seg = [[names[rule], *(pct(sc[q1["scenarios"][rule]][k][m]["median"]) for m in ("cagr", "mdd") for k in ("p1", "p2"))]
           for rule in order]
    seg.append(["對照：一直抱 0050", *(pct(bench[k][m]) for m in ("cagr", "mdd") for k in ("p1", "p2"))])
    out += _table(["做法", f"年化報酬 {per['p1']}", f"年化報酬 {per['p2']}",
                   f"最大回檔 {per['p1']}", f"最大回檔 {per['p2']}"], seg)
    p2 = [(short[rule], sc[q1["scenarios"][rule]]["p2"]["mdd"]["median"]) for rule in order]
    p2.append(("一直抱 0050", bench["p2"]["mdd"]))
    p2.sort(key=lambda x: -x[1])
    out += ["", f"{per['p2']}的最大回檔，由淺到深：" + "、".join(f"{k} {pct(x)}" for k, x in p2) + "。"]
    out += ["", "**選了哪一種**：", ""]
    for rule in spec.EXIT_RULES:
        t = q1["table"][rule]
        ok = "符合門檻" if t["qualifies"] else "不符合門檻"
        out.append(f"- {names[rule]}：年化報酬比抱滿一年{_more_less(t['gap_cagr'])}，{ok}；最大回檔 {pct(t['mdd'])}。")
    sel = q1["selected"]
    if q1["within_gap"]:
        why = f"符合門檻的做法裡，最大回檔最淺的是「{names[sel]}」，所以選它。"
    else:
        why = f"三種都不符合門檻，照規則改選年化報酬最高的「{names[sel]}」。"
    out += ["", why, "",
            "設計文件把賣出線看成一份「保險」：用它是為了跌的時候少跌，代價可能是少賺。" + _q1_cost(r)
            + _q1_protection(r), "",
            "這是照事先寫好的規則做的選擇，不是證明這條賣出線以後一定比較好。"]
    return out


def _q2(r: dict) -> list:
    q2, sc, per = r["q2"], r["scenarios"], _periods(r)
    names = _rule_names()
    out = ["## 第 2 題：賣出後要不要買回", "",
           f"情境同第 1 題，用第 1 題選出的「{names[q2['exit_rule']]}」。買回的條件：賣出後 {spec.REBUY_WINDOW} 個交易日內，"
           f"股價重新站上季線而且創 {spec.REBUY_HIGH} 日新高。",
           f"規則：買回的年化報酬至少多 {spec.Q2_GAIN * 100:g} 個百分點，而且最大回檔沒有加深超過 "
           f"{spec.Q2_DD * 100:g} 個百分點，才採用買回。", "",
           f"{per['full']}（中位數；次數的括號是第 10 與第 90 百分位）：", ""]
    rows = []
    for label, k in (("不買回", "no"), ("買回", "yes")):
        s = sc[q2["scenarios"][k]]
        rows.append([label, *_row(s), _counts(s, "buys"), _counts(s, "sells")])
    out += _table(["做法", *METRIC_HEAD, "買進次數", "賣出次數"], rows)
    out += ["", "範圍與分兩段：", ""]
    rows = []
    for label, k in (("不買回", "no"), ("買回", "yes")):
        s = sc[q2["scenarios"][k]]
        rows.append([label, _rng(s["full"]["cagr"]), _rng(s["full"]["mdd"]),
                     pct(s["p1"]["cagr"]["median"]), pct(s["p2"]["cagr"]["median"])])
    out += _table(["做法", "年化報酬（第 10～第 90 百分位）", "最大回檔（第 10～第 90 百分位）",
                   f"年化報酬 {per['p1']}", f"年化報酬 {per['p2']}"], rows)
    ok = lambda b: "符合門檻" if b else "不符合門檻"
    concl = "所以照規則**採用買回**。" if q2["rebuy"] else "所以照規則**不買回**。"
    out += ["", f"結論：{_q2_phrase(q2)}。報酬那一項{ok(q2['gain_ok'])}，回檔那一項{ok(q2['drawdown_ok'])}，{concl}"
            "這同樣是照規則做的選擇，不是證明買回一定有用；買回也改變了買進的次數，差距有一部分來自位置的用法。"]
    return out


def _q3(r: dict) -> list:
    q3, per = r["q3"], _periods(r)
    off, on = q3["off"], q3["on"]
    out = ["## 第 3 題：長期趨勢規則（參考）", "",
           "情境：全部的錢放 0050，沒有個股。趨勢規則關，就是一直抱 0050。只有一次模擬，沒有抽選。",
           "這一題登記時就寫明不判定，不論結果如何，證據等級最多是「參考」：只有一段歷史，沒有乾淨的驗證樣本。", ""]
    head = ["", *(f"{per[k]}，{lab}" for k in ("full", "p1", "p2") for lab in ("關", "開"))]
    rows = [["年化報酬", *(pct(x[k]["cagr"]) for k in ("full", "p1", "p2") for x in (off, on))],
            ["最大回檔", *(pct(x[k]["mdd"]) for k in ("full", "p1", "p2") for x in (off, on))],
            ["最差的一年", *(_worst_single(x[k]) for k in ("full", "p1", "p2") for x in (off, on))],
            ["回到高點最久（交易日）", *(_recovery_single(x[k]) for k in ("full", "p1", "p2") for x in (off, on))],
            ["趨勢規則切換次數", *(n(x["switches"][k]) for k in ("full", "p1", "p2") for x in (off, on))]]
    out += _table(head, rows)
    f_on, f_off = on["full"], off["full"]
    combo0 = next((c for c in r["q4"]["combos"] if c["share"] == 0 and c["trend"]), None)
    rel = f"（是 0050 的 {ratio(combo0['dd_ratio'])}）" if combo0 else ""
    shallower = f_on["mdd"] > f_off["mdd"]
    lower = f_on["cagr"] < f_off["cagr"]
    if shallower and lower:
        trade = (f"**在這段歷史裡，「回檔少」和「贏大盤」是交換。** 開了趨勢規則，最大回檔從 {pct(f_off['mdd'])} "
                 f"變成 {pct(f_on['mdd'])}{rel}，年化報酬卻從 {pct(f_off['cagr'])} 變成 {pct(f_on['cagr'])}，"
                 f"每年少 {ppa(f_on['cagr'] - f_off['cagr'])} 個百分點。")
    elif shallower:
        trade = (f"**在這段歷史裡，兩者不是二選一：** 開了趨勢規則，最大回檔從 {pct(f_off['mdd'])} 變成 "
                 f"{pct(f_on['mdd'])}{rel}，年化報酬也沒有變少（{pct(f_off['cagr'])} 變成 {pct(f_on['cagr'])}）。")
    else:
        trade = (f"**在這段歷史裡，趨勢規則沒有讓回檔變淺：** 最大回檔從 {pct(f_off['mdd'])} 變成 {pct(f_on['mdd'])}，"
                 f"年化報酬從 {pct(f_off['cagr'])} 變成 {pct(f_on['cagr'])}。")
    seg = []
    for k in ("p1", "p2"):
        d = on[k]["cagr"] - off[k]["cagr"]
        word = "少賺" if d < 0 else "沒有少賺"
        seg.append(f"{_seg(per, k)}{word}：開比關每年{_more_less(d)}，最大回檔 {pct(on[k]['mdd'])}（開）對 {pct(off[k]['mdd'])}（關）")
    out += ["", trade, "分兩段看：" + "；".join(seg) + "。",
            f"整段只切換了 {on['switches']['full']} 次（{per['p1']} {on['switches']['p1']} 次，"
            f"{per['p2']} {on['switches']['p2']} 次）。它的數字靠的是少數幾次長的下跌，換一段歷史可能很不一樣。"]
    return out


def _q4(r: dict) -> list:
    q4, sc, per = r["q4"], r["scenarios"], _periods(r)
    b, bench, tr = q4["bench"], r["benchmarks"]["0050"], r["benchmarks"]["tr_index"]
    v = _verdict_lines(r)
    names = _rule_names()
    rebuy = "買回" if q4["rebuy"] else "不買回"
    m = q4["main"]
    out = ["## 第 4 題：整套做法和 0050 比", "",
           f"六種組合：個股占比 {'、'.join(_share(w) for w in spec.SHARES)}，各自在趨勢規則關與開之下；"
           f"賣出線用「{names[q4['exit_rule']]}」，{rebuy}（前兩題的結論）。",
           f"登記的判定只有一個：{v['combo']}這一組，下面兩項都要達標：",
           f"- 報酬差不多：年化報酬落後 0050 不超過 {spec.Q4_GAP * 100:g} 個百分點；",
           f"- 回檔少一半：最大回檔不超過 0050 的 {spec.Q4_DD_RATIO * 100:g}%。",
           "其他五組只列數字、不判定。", "",
           f"{per['full']}（有個股的組合是中位數）：", ""]
    rows = []
    for c in q4["combos"]:
        is_main = c["share"] == m["share"] and c["trend"] == m["trend"]
        verdict = ("主要判定：**通過**" if m["passed"] else "主要判定：**沒有通過**") if is_main else "不判定"
        rows.append([_share(c["share"]), _onoff(c["trend"]), pct(c["cagr"]), pp(c["gap_cagr"]), pct(c["mdd"]),
                     ratio(c["dd_ratio"]), "有" if c["beats"] else "沒有", verdict])
    out += _table(["個股占比", "趨勢規則", "年化報酬", "對 0050 差距（百分點）", "最大回檔", "回檔是 0050 的",
                   "贏 0050", "判定"], rows)
    out += ["",
            f"對照：0050 年化報酬 {pct(b['cagr'])}、最大回檔 {pct(b['mdd'])}；加權報酬指數（不計成本，只當參考）"
            f"年化報酬 {pct(tr['full']['cagr'])}、最大回檔 {pct(tr['full']['mdd'])}。"
            "個股 0%、趨勢規則關，就是一直抱 0050。「贏 0050」是年化報酬（中位數）高於 0050。"
            "「回檔是 0050 的」越低越好。",
            "對照組 0050 的數字有一個還沒查清的疑點，見「這份回測不能說明什麼」第 5 點。", "",
            "最差的一年、回到高點最久與交易次數：", ""]
    rows = []
    for c in q4["combos"]:
        s = sc[c["scenario"]]
        full = s["full"]
        rows.append([_share(c["share"]), _onoff(c["trend"]), _worst_spread(full), _recovery_spread(full, s["n_runs"] == 1),
                     _counts(s, "buys"), _counts(s, "sells"), _counts(s, "halts"), _counts(s, "switches")])
    out += _table(["個股占比", "趨勢規則", "最差的一年", "回到高點最久（交易日）", "買進次數", "賣出次數",
                   "停止交易而結清", "趨勢規則切換"], rows)
    out += ["", "範圍（第 10 到第 90 百分位）與分兩段（中位數）：", ""]
    rows = []
    for c in q4["combos"]:
        s = sc[c["scenario"]]
        one = s["n_runs"] == 1
        rows.append([_share(c["share"]), _onoff(c["trend"]),
                     "只算一次" if one else _rng(s["full"]["cagr"]), "只算一次" if one else _rng(s["full"]["mdd"]),
                     *(pct(s[k][x]["median"]) for x in ("cagr", "mdd") for k in ("p1", "p2"))])
    rows.append(["對照：0050", "", "—", "—", *(pct(bench[k][x]) for x in ("cagr", "mdd") for k in ("p1", "p2"))])
    out += _table(["個股占比", "趨勢規則", "年化報酬範圍", "最大回檔範圍", f"年化報酬 {per['p1']}",
                   f"年化報酬 {per['p2']}", f"最大回檔 {per['p1']}", f"最大回檔 {per['p2']}"], rows)
    out += ["", "### 主要判定", "", v["lead"], "", f"- {v['ret']}", f"- {v['dd']}", ""] + _main_context(r)
    # the owner's two wishes, side by side
    out += ["", "### 兩個希望放在一起看", "",
            "設計文件寫的成功標準是「報酬和大盤差不多、回檔少一半」，同時希望報酬能贏大盤。"
            "同一個個股占比，趨勢規則關和開的差別如下（全期中位數）：", ""]
    for w in spec.SHARES:
        pair = {c["trend"]: c for c in q4["combos"] if c["share"] == w}
        if False in pair and True in pair:
            a, c = pair[False], pair[True]
            out.append(f"- 個股 {_share(w)}：關 {pct(a['cagr'])}、最大回檔 {pct(a['mdd'])}；"
                       f"開 {pct(c['cagr'])}、最大回檔 {pct(c['mdd'])}。")
    halves = [c for c in q4["combos"] if c["trend"] and c["dd_ratio"] <= spec.Q4_DD_RATIO]
    beats = [c for c in q4["combos"] if c["beats"]]
    if halves:
        h = "、".join(f"個股 {_share(c['share'])}" for c in halves)
        hl = f"趨勢規則開的組合裡，最大回檔在 0050 一半以內的：{h}（只是數字，除了主要組合都不判定）。"
    else:
        hl = "趨勢規則開的組合裡，沒有一種的最大回檔在 0050 的一半以內。"
    bl = (f"年化報酬高於 0050 的組合有 {len(beats)} 種。" if beats else "沒有一種組合的年化報酬高於 0050。")
    out += ["", hl + bl,
            "在這些數字裡，同一個個股占比，開趨勢規則讓回檔變淺、報酬變少；關掉則報酬較高、回檔較深。"
            "要偏向哪一邊，是你看過數字之後的決定，這份報告不替你選。"
            if all(_pair_ok(q4, w) for w in spec.SHARES) else
            "趨勢規則開與關的取捨，請直接看上面的數字；要偏向哪一邊，是你看過數字之後的決定，這份報告不替你選。"]
    return out


def _main_context(r: dict) -> list:
    """Information around the main verdict (not verdicts): the draws against the bars, where the drawdown
    happened, and what adding stocks did to the trend-rule-only drawdown."""
    q4, sc, per = r["q4"], r["scenarios"], _periods(r)
    m, b = q4["main"], q4["bench"]
    s = sc[m["scenario"]]
    ps = s["per_seed"]
    n_ret = sum(c >= b["cagr"] - spec.Q4_GAP for c in ps["cagr"])
    n_dd = sum(d / b["mdd"] <= spec.Q4_DD_RATIO for d in ps["mdd"])
    n_both = sum(c >= b["cagr"] - spec.Q4_GAP and d / b["mdd"] <= spec.Q4_DD_RATIO
                 for c, d in zip(ps["cagr"], ps["mdd"]))
    out = [f"- 判定看的是 {len(ps['mdd'])} 次抽選的中位數。逐次看：{n_ret} 次達到報酬那一項的門檻，{n_dd} 次達到回檔那一項的門檻，"
           f"兩項同時達到的有 {n_both} 次；最大回檔最淺的一次是 {pct(max(ps['mdd']))}；其餘 {len(ps['mdd']) - n_dd} 次的最大回檔都沒有達到回檔那一項的門檻。"
           "這是資訊，不是另一個判定。"]
    full_mdd, p2_mdd = s["full"]["mdd"]["median"], s["p2"]["mdd"]["median"]
    bench = r["benchmarks"]["0050"]
    if abs(full_mdd - p2_mdd) <= 1e-12:
        where = f"0050 全期的最大回檔 {pct(b['mdd'])}"
        if abs(b["mdd"] - bench["p1"]["mdd"]) <= 1e-12:
            where += f" 比（0050 的這次下跌發生在 {per['p1']} 那一段）"
        else:
            where += " 比"
        out.append(f"- 主要組合全期的最大回檔 {pct(full_mdd)}（中位數），和 {per['p2']}那一段的相同，也就是最深的那次下跌"
                   f"發生在 {per['p2']}；同一段 0050 的最大回檔是 {pct(bench['p2']['mdd'])}。"
                   f"比例 {ratio(m['dd_ratio'])} 是拿它和 {where}。")
    only = next((c for c in q4["combos"] if c["share"] == 0 and c["trend"] == m["trend"]), None)
    if only is not None and m["share"] != 0:
        out.append(f"- 只開趨勢規則、沒有個股時，最大回檔 {pct(only['mdd'])}，是 0050 的 {ratio(only['dd_ratio'])}；"
                   f"加上 {_share(m['share'])} 個股之後是 {pct(m['mdd'])}，是 0050 的 {ratio(m['dd_ratio'])}。")
    return out


def _pair_ok(q4: dict, w: float) -> bool:
    """True when, at share w, the trend rule gives a shallower drawdown and a lower return than trend off."""
    pair = {c["trend"]: c for c in q4["combos"] if c["share"] == w}
    if False not in pair or True not in pair:
        return False
    return pair[True]["mdd"] > pair[False]["mdd"] and pair[True]["cagr"] < pair[False]["cagr"]


def _limits(r: dict) -> list:
    per = _periods(r)
    bench = r["benchmarks"]["0050"]
    m = r["q4"]["main"]
    ms = r["scenarios"][m["scenario"]]
    on = r["q3"]["on"]["switches"]
    doubt = "、".join(f"{_f(v, 2, False)}（{y} 年）" for y, v in BENCH_DOUBT)
    main_p1, main_p2 = ms["p1"]["cagr"]["median"], ms["p2"]["cagr"]["median"]
    return ["## 這份回測不能說明什麼", "",
            "1. **個股是機械替代品，不是真正的點子。** 回測用的是「成交夠熱絡、最新月營收創一年新高、股價創 "
            f"{swing.HIGH_WINDOW} 日新高」的股票，太多時隨機抽。它測的是個股**怎麼處理**（賣出線、買回、每檔放多少），"
            "不是怎麼選股。個股部分的報酬，完全不能說明任何人自己挑的股票會怎樣。",
            "2. **賣出線和抱滿一年的比較，不只是「什麼時候賣」。** 兩者的買進次數差很多（見第 1 題），"
            "因為賣掉一檔就空出位置、換進新的候選。差距有一部分來自位置換得比較勤。",
            f"3. **2019 年以後的上市資料已經在這個專案用過好幾次**，那一段的結果偏樂觀。每一題都分兩段列出，"
            f"可以看出全期的結果有多少來自 2019 年以後。例如 0050 本身 {per['p1']} 年化 {pct(bench['p1']['cagr'])}、"
            f"{per['p2']} {pct(bench['p2']['cagr'])}；主要組合 {per['p1']} {pct(main_p1)}（對 0050 "
            f"{pp(main_p1 - bench['p1']['cagr'])} 個百分點）、{per['p2']} {pct(main_p2)}（對 0050 "
            f"{pp(main_p2 - bench['p2']['cagr'])} 個百分點）。",
            f"4. **只有一段歷史。** 換一段二十年，結果可能很不一樣。趨勢規則尤其如此：整段只切換了 {on['full']} 次，"
            "它的數字背後只有少數幾次長的下跌。",
            f"5. **對照組 0050 的數字有一個疑點。** 在查過的三個年度，本專案算出的 0050 年報酬（收盤價、含息）"
            f"比元大投信以淨值公布的數字分別高 {doubt}個百分點。唯一查得到的市價含息數字（{BENCH_DOUBT[-1][0]} 年）"
            f"和本專案相同。{BENCH_DOUBT[0][0]} 年的差距超過驗收標準（{_f(BENCH_ACCEPT_PP, 1, False)} 個百分點），"
            "在資料驗收報告（`reports/資料驗收.md`）裡「相符」一欄記為「否」。原因沒有查清楚，收盤價和淨值的算法不同是可能原因之一；"
            f"{BENCH_DOUBT[0][0]} 和 {BENCH_DOUBT[1][0]} 年找不到獨立的市價數字可以對照。"
            "策略的核心部位用的是同一條 0050 資料，所以偏差同時落在策略和對照組兩邊，只有放在個股或現金的那部分會受影響。",
            f"6. **成本**：已經扣掉手續費（每次 {config.FEE * 100:g}%）和證交稅（個股 {config.TAX_STOCK * 100:g}%、"
            f"0050 {config.TAX_ETF * 100:g}%）。**沒有算到**：滑價（實際成交價比開盤價差）、"
            "真的要在開盤那一刻買到的困難、股利要繳的稅（還原價等於股利全數再投入）、現金放著沒有利息（算 0）。",
            "7. **這是用過去資料做的研究，不是投資建議，也不保證未來的報酬。** 個股占比 0%、20%、40% 是回測的情境，"
            "不是配置建議。",
            "8. 只用上市股票。"]


def _changelog(r: dict) -> list:
    out = ["## 變更紀錄", ""]
    if r["commit"] == CHANGE_LOG_CHECKED_COMMIT:
        out += [line if line.startswith("  - ") else f"- {line}" for line in CHANGE_LOG]
        out.append(f"- 結果檔記錄的程式版本是 `{r['commit']}`，上面的說明就是對這個版本檢查的。")
    else:
        out.append(f"- **注意：這份結果是在程式版本 `{r['commit']}` 重新算出的，"
                   f"不是變更紀錄檢查過的版本 `{CHANGE_LOG_CHECKED_COMMIT}`。變更紀錄必須重新檢查，"
                   "在那之前，不能假設登記的規則與計算程式在結果算出之後沒有改過。**")
    out.append("- 這份報告只從 `reports/回測結果.json` 排版產生，沒有重新計算任何東西。")
    return out


def render(results: dict) -> str:
    r = results
    lines = ["# 完整回測的結果", "",
             f"回測截止日 {r['asof']}。除了「這份回測不能說明什麼」第 5 點引用登記檔的 0050 對照數字與驗收標準，"
             "所有數字都來自 `reports/回測結果.json`。"
             "規則與門檻在計算之前寫在 [完整回測登記.md](../registrations/完整回測登記.md)。",
             "這是用過去資料做的研究，不是投資建議，也不保證未來的報酬。", ""]
    for part in (_summary, _method, _reading, _q1, _q2, _q3, _q4, _limits, _changelog):
        lines += part(r) + [""]
    return "\n".join(lines).rstrip("\n") + "\n"


def write(results: dict, path: Path) -> Path:
    path = Path(path)
    path.write_text(render(results), encoding="utf-8")
    return path
