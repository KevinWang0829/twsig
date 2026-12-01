"""Plain-language report of the one-shot OTC verification -> reports/上櫃檢驗結果.md.

`render` is a pure function of the result dict that `otc.verify` returns (reports/上櫃檢驗結果.json). Every
figure shown is a value of that dict, or one of the listed-market figures in LISTED (quoted from
reports/重現結果.md). The only arithmetic is presentation: percent formatting, a registered threshold
shown next to a value (with 達標／沒達標 for that one bar), and larger / smaller / same sign against the
listed figures. A check's verdict is its own `passed` flag and its level is `levels` of the result; the
renderer never decides either. It refuses (otc.Refused) a result whose `passed` flag disagrees with its
per-bar comparisons or whose `levels` are not `otc.levels` of its checks, rather than print a contradiction.

When a figure rounded to its usual decimals would look as if it sat on the other side of one of its bars,
it is shown with as many more decimals as it takes to put it on its true side.
"""
from __future__ import annotations

import operator
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from twsig.studies import otc

MINUS = "−"
NA = "無法計算"
CHECKS = ("revenue", "limit_up", "exit", "washout")
LETTER = {"revenue": "(a)", "limit_up": "(b)", "exit": "(c)", "washout": "(d)"}
NAME = {"revenue": "月營收創高", "limit_up": "起漲日收漲停", "exit": "賣出線（跌破季線）", "washout": "融資洗出"}
SHORT = {"revenue": "營收最強 20% 減最弱 20%，之後 60 個交易日的超額報酬",
         "limit_up": "起漲日當天收漲停的股票減其餘股票，之後 5 個交易日的超額報酬",
         "exit": "每一筆交易照「跌破季線」賣出，和抱滿 250 個交易日相比",
         "washout": "融資洗出組減重新堆高組，之後 60 個交易日的超額報酬"}
# registrations/上櫃檢驗登記.md 「結果與工具的對應」 (design document section 六)
TOOL = {"revenue": ("第 3 點", "營收檢查", "照樣顯示比值與排名。"),
        "limit_up": ("第 6 點", "起漲日通知的收漲停名單", "照樣顯示。"),
        "exit": ("第 4 點", "賣出線", "工具一定有賣出線，這項只決定證據等級與說明文字。"),
        "washout": ("第 10 點", "融資有沒有洗乾淨", "")}

# Listed-market figures of the same four studies, quoted from reports/重現結果.md (column 「這次數字」, the new
# program on data/tw.db up to 2026-11-24): 假設一, 起漲日與當天收漲停的股票, 波段 (跌破季線 rows), 假設三.
# That file does not list the washout t values, so none is quoted here.
LISTED_SOURCE = "reports/重現結果.md"
LISTED_YEARS = {"design": "2007–2018", "holdout": "2019–2026"}
LISTED_PERIODS = tuple((p, f"上市 {y}") for p, y in LISTED_YEARS.items())
LISTED = {
    "revenue": {"design": {"diff": 0.0248, "t": 5.47, "months": 141},
                "holdout": {"diff": 0.0695, "t": 8.58, "months": 92}},
    "limit_up": {"design": {"diff": 0.0102, "t": 3.80, "n_days": 35},
                 "holdout": {"diff": 0.0173, "t": 2.50, "n_days": 17}},
    "exit": {"design": {"gap": 0.0084, "reduction": 0.327, "n": 5572},
             "holdout": {"gap": 0.0469, "reduction": 0.290, "n": 4533}},
    "washout": {"design": {"diff": 0.0171, "n_events": 1197, "n_classified": 307},
                "holdout": {"diff": 0.0961, "n_events": 1046, "n_classified": 318}},
}

SIDE_NOTE = "上市的兩段和上櫃的期間不同，並排只是描述，不是判定。"
FORBIDDEN = ("穩賺", "保證獲利", "建議買進", "證明")


# ---------------- formatting (presentation only) ----------------

OPS = {">": operator.gt, ">=": operator.ge}
KIND = {"pp": (Decimal(100), 2, True, "%"), "ratio": (Decimal(100), 1, False, "%"), "t": (Decimal(1), 2, False, "")}


MAX_DECIMALS = 20     # beyond this many decimals the exact value is shown in scientific notation


def _text(q: Decimal, d: int, sign: bool, unit: str) -> str:
    """A rounded value; only a zero value rounds to zero here, and zero carries no sign."""
    if q == 0:
        return f"{abs(q):.{d}f}" + unit
    s = f"{q:+.{d}f}" if sign else f"{q:.{d}f}"
    return s.replace("-", MINUS) + unit


def fig(x, kind: str, bars=()) -> str:
    """x in the unit of `kind`: 'pp' a signed percent with two decimals (0.0131 -> +1.31%), 'ratio' a percent
    with one decimal (0.327 -> 32.7%), 't' a plain number with two decimals. `bars` are (op, bar) pairs with
    op '>' or '>='; decimals are added until every displayed comparison has the exact comparison's outcome
    and a non-zero value does not read as zero; if twelve decimals are not enough, the exact decimal
    expansion of repr(x) is shown (in scientific notation when it needs more than MAX_DECIMALS)."""
    if x is None:
        return NA
    scale, nd, sign, unit = KIND[kind]
    for d in range(nd, 13):
        q = (Decimal(x) * scale).quantize(Decimal(1).scaleb(-d), rounding=ROUND_HALF_UP)
        if (x == 0 or q != 0) and all(OPS[op](q, Decimal(repr(b)) * scale) == OPS[op](x, b) for op, b in bars):
            return _text(q, d, sign, unit)
    exact = Decimal(repr(x)) * scale            # the exact decimal expansion of repr(x), no rounding
    body = format(abs(exact).normalize(), "f")
    if -exact.normalize().as_tuple().exponent > MAX_DECIMALS:
        body = format(abs(exact).normalize(), "e")     # all of repr's significant digits: exact, never zero
    lead = MINUS if exact < 0 else "+" if sign and exact > 0 else ""
    return lead + body + unit


def bar(b: float, kind: str) -> str:
    """A registered threshold, exactly: 0.0124 -> +1.24%, 0.30 -> 30%, 2.0 -> 2."""
    scale, _, sign, unit = KIND[kind]
    q = Decimal(repr(b)) * scale
    if q == 0:
        return "0"
    s = format(q.normalize(), "f")
    if sign and q > 0:
        s = "+" + s
    return s.replace("-", MINUS) + unit


def cnt(x) -> str:
    return NA if x is None else f"{int(x):,}"


def _met(x, bars) -> bool:
    return x is not None and all(OPS[op](x, b) for op, b in bars)


def _mark(ok: bool) -> str:
    return "達標" if ok else "沒達標"


def _table(header: list, rows: list) -> list:
    out = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    return out + ["| " + " | ".join(r) + " |" for r in rows]


def _span(p) -> str:
    return f"{p[0]} 到 {p[1]}"


# ---------------- per-check criteria ----------------

def _parts(c: dict) -> list:
    """The washout sub-periods (every entry but the whole period), in date order."""
    return sorted(((k, v) for k, v in c["periods"].items() if k != otc.WHOLE), key=lambda kv: kv[1]["period"][0])


def bars_of(k: str, c: dict, key: str, part: str | None = None) -> list:
    """The registered bars of figure `key` of check k (for the washout, of the period `part`; None or WHOLE is
    the whole period), as (op, bar) pairs with the operators otc.check_* use; [] for a figure without a bar.
    Every display of an OTC figure takes its bars from here."""
    th = c["thresholds"]
    if k in ("revenue", "limit_up"):
        m = {"diff": [(">", 0.0), (">=", th["diff_min"])], "t": [(">=", th["t_min"])]}
    elif k == "exit":
        m = {"gap": [(">=", th["gap_min"])], "reduction": [(">=", th["reduction_min"])]}
    elif part in (None, otc.WHOLE):
        m = {"diff": [(">", 0.0), (">", th["diff_above"])], "t": [(">=", th["t_min"])]}
    else:
        m = {"diff": [(">", th["parts_above"])]}
    return m.get(key, [])


def val(k: str, c: dict, key: str, kind: str, part: str | None = None) -> str:
    """An OTC figure of check k, formatted against its own bars."""
    src = c if part is None else c["periods"][part]
    return fig(src[key], kind, bars_of(k, c, key, part))


def criteria(k: str, c: dict) -> list:
    """One row per registered bar of check k: label, figure, threshold text, met."""
    th = c["thresholds"]

    def row(label, key, kind, text, part=None):
        x = (c if part is None else c["periods"][part])[key]
        return {"label": label, "value": val(k, c, key, kind, part), "bar": text,
                "met": _met(x, bars_of(k, c, key, part))}

    if k in ("revenue", "limit_up"):
        return [row("差距", "diff", "pp", f"大於 0，而且至少 {bar(th['diff_min'], 'pp')}"),
                row("t 值", "t", "t", f"至少 {bar(th['t_min'], 't')}")]
    if k == "exit":
        return [row("平均報酬差（照跌破季線賣 − 抱滿）", "gap", "pp", f"不低於 {bar(th['gap_min'], 'pp')}"),
                row("平均最大回檔縮小", "reduction", "ratio", f"至少 {bar(th['reduction_min'], 'ratio')}")]
    out = [row("全期差距", "diff", "pp", f"大於 0，而且大於 {bar(th['diff_above'], 'pp')}（來回成本）"),
           row("全期 t 值", "t", "t", f"至少 {bar(th['t_min'], 't')}")]
    for name, v in _parts(c):
        out.append(row(f"{_span(v['period'])} 差距", "diff", "pp", f"大於 {bar(th['parts_above'], 'pp')}", name))
    return out


# each check's own thresholds, named as otc.check_* records them, from otc.TH
CHECK_TH = {"revenue": {"diff_min": "rev_min", "t_min": "t_min"}, "limit_up": {"diff_min": "lu_min", "t_min": "t_min"},
            "exit": {"gap_min": "exit_gap", "reduction_min": "exit_reduction"},
            "washout": {"diff_above": "wash_min", "t_min": "t_min"}}


def _checked(r: dict) -> None:
    if r["rule"] != otc.EXPECTED_RULE:
        raise otc.Refused(f"the result's exit rule is {r['rule']!r}; this report describes {otc.EXPECTED_RULE!r}")
    if r["thresholds"] != otc.TH:
        raise otc.Refused("the result's thresholds are not the registered ones (otc.TH)")
    for k in CHECKS:
        want = {name: otc.TH[key] for name, key in CHECK_TH[k].items()}
        if k == "washout":
            want["parts_above"] = 0.0
        if r["checks"][k]["thresholds"] != want:
            raise otc.Refused(f"check {k}: its thresholds are not the registered ones")
    for k in CHECKS:
        if all(x["met"] for x in criteria(k, r["checks"][k])) != r["checks"][k]["passed"]:
            raise otc.Refused(f"check {k}: its passed flag disagrees with its thresholds")
    if r["levels"] != otc.levels(r["checks"]):
        raise otc.Refused("the result's levels are not the levels of its verdicts")


def _verdict(r: dict, k: str) -> str:
    return "成立" if r["checks"][k]["passed"] else "不成立"


def _tool(r: dict, k: str) -> str:
    point, where, note = TOOL[k]
    lv, ok = r["levels"][k], r["checks"][k]["passed"]
    if k == "washout":
        what = f"「{lv}」，這一項{'進入工具' if ok else '不出現在工具裡'}。"
    elif k == "exit":
        listed = fig(LISTED["exit"]["holdout"]["reduction"], "ratio")
        th = bar(r["checks"]["exit"]["thresholds"]["reduction_min"], "ratio")
        y = LISTED_YEARS["holdout"]
        what = (f"證據等級「{lv}」，說明文字會註明上市 {y} 那一段差一點沒有達標（{listed}，門檻 {th}）。" if ok else
                f"證據等級「{lv}」，說明文字會註明上市（{y} 縮小 {listed}）和上櫃都沒有達到門檻。")
    else:
        what = f"證據等級「{lv}」" + ("。" if ok else "，說明文字會註明兩個市場的結果不一致。")
    return f"工具裡的{where}（設計文件第六節{point}）：{what}{note}"


# ---------------- sections ----------------

def _summary(r: dict) -> list:
    out = ["## 先講結論", ""]
    for k in CHECKS:
        figs = "；".join(f"{x['label']} {x['value']}（門檻：{x['bar']}，{_mark(x['met'])}）" for x in criteria(k, r["checks"][k]))
        out.append(f"- **{LETTER[k]} {NAME[k]}：照登記的標準{_verdict(r, k)}。** {SHORT[k]}：{figs}。")
    out += ["", "對工具的影響（登記檔「結果與工具的對應」）：", ""]
    out += [f"- {LETTER[k]} {NAME[k]}{_verdict(r, k)} → {_tool(r, k)}" for k in CHECKS]
    return out


def _masked_lines(r: dict) -> list:
    by_code = {m["code"]: m for m in r["masked"]}
    out = []
    for date, code in otc.SUSPECT:
        m = by_code.get(code)
        if m is None:
            out.append(f"  - {date} {code}：沒有出現在上櫃資料裡，沒有排除任何日子。")
        else:
            out.append(f"  - {m['date']} {code}：{m['first']} 到 {m['last']}，排除了 {cnt(m['universe_days_removed'])} 個股票範圍內的日子。")
    return out


def _method(r: dict) -> list:
    o, l = r["data"]["otc"], r["data"]["listed"]
    out = ["## 這次檢驗怎麼做的", "",
           "- 四項在同一次執行裡全部算完（`python -m twsig otc-verify`）；結果檔存在時，指令不再重算，只用它重新產生這份報告。"
           + (f"計算時的程式版本：`{r['commit']}`。" if r.get("commit") else ""),
           f"- 期間 {_span(r['period'])}（上櫃截止日 {r['asof']}）；2007 年只當暖身。每一項只算事件之後要用到的日子全部落在期間內的事件。",
           "- 股票範圍：四位數代號的上櫃普通股（不含 91 開頭），過去 20 個交易日平均成交金額 3,000 萬元以上（至少 15 天資料），"
           "收盤價 10 元以上，當天有成交；包含後來下櫃的股票。超額報酬減的是上櫃股票範圍的同期平均。",
           "- 用的是上市研究的同一組程式；執行之前，這組程式已經在上市資料上重算出 `reports/重現結果.md` 的已知數字。",
           f"- 原因沒有查明的 3 筆超限紀錄，各檔從可疑日起 {otc.SUSPECT_DAYS} 個交易日內不算在股票範圍裡：",
           *_masked_lines(r),
           f"- 資料：上櫃資料最後一天 {o['last_date']}（資料庫完整到 {o['complete_through']}），期間內 {cnt(o['days_in_period'])} 個交易日；"
           f"上市資料最後一天 {l['last_date']}（資料庫完整到 {l['complete_through']}），期間內 {cnt(l['days_in_period'])} 個交易日。"]
    return out


def _reading() -> list:
    return ["## 怎麼讀這些數字", "",
            "- **超額報酬**：每檔股票的報酬先減去同期上櫃股票範圍內所有股票的平均報酬。",
            "- **差距**：兩組股票之後超額報酬的平均差，以百分比表示（兩個百分比相減，也就是百分點）。",
            "- **t 值**：差距有多確定；2 以上，通常就不太可能只是碰巧。",
            "- **達標／沒達標**：每個數字和它自己的門檻比；一項檢驗要所有門檻都達標才算成立。門檻的比較照字面，不加容許誤差。"
            "數字四捨五入後如果看起來會落在門檻另一邊，就多顯示幾位小數。"]


def _criteria_table(k: str, c: dict) -> list:
    return _table(["項目", "上櫃", "門檻", "是否達標"],
                  [[x["label"], x["value"], x["bar"], _mark(x["met"])] for x in criteria(k, c)])


def _cmp(label: str, x, kind: str, listed: dict, key: str) -> str:
    """Larger / smaller / same and whether the signs agree, from the raw values (一樣 only when exactly
    equal), so the sentence never contradicts the cells; numbers only."""
    if x is None:
        return f"上櫃的{label}無法計算，不比較。"
    words = []
    for p, name in LISTED_PERIODS:
        b = listed[p][key]
        words.append(f"比{name} {'大' if x > b else '小'}" if x != b else f"和{name} 一樣")
    if x == 0:
        return f"上櫃的{label}{'、'.join(words)}；上櫃這個數字是 0，沒有正負。"
    signs = {(v > 0) - (v < 0) for v in (x, *(listed[p][key] for p, _ in LISTED_PERIODS))}
    return f"上櫃的{label}{'、'.join(words)}；三個數字的正負號{'相同' if len(signs) == 1 else '不全相同'}。"


def _side(k: str, c: dict, rows: list, sentences: list) -> list:
    out = ["", f"和上市並排（上市的數字引用自 `{LISTED_SOURCE}`，資料到 2026-11-24）：", ""]
    out += _table(["項目", f"上櫃 {_span(c['period'])}", *(n for _, n in LISTED_PERIODS)], rows)
    return out + [""] + sentences + [SIDE_NOTE]


def _listed(k: str, key: str, fmt) -> list:
    return [fmt(LISTED[k][p][key]) for p, _ in LISTED_PERIODS]


def _check_a(r: dict) -> list:
    c = r["checks"]["revenue"]
    out = ["## (a) 月營收創高", "",
           "比什麼：每個月 11 日當天或之後的第一個交易日，把股票範圍內的上櫃股票，依「已公布的最新月營收 ÷ 前 12 個月最高的月營收」排序，"
           "比較最強 20% 和最弱 20% 之後 60 個交易日的超額報酬。t 值以月份分群。", ""]
    out += _criteria_table("revenue", c) + [""]
    out += _table(["項目", "上櫃"], [["檢驗的月份數", cnt(c["months"])], ["最強 20% 的筆數", cnt(c["n1"])],
                                    ["最弱 20% 的筆數", cnt(c["n0"])], ["t 值的分群數", cnt(c["clusters"])]])
    out += ["", f"判定：照登記的標準**{_verdict(r, 'revenue')}**。{_tool(r, 'revenue')}"]
    rows = [["差距", val("revenue", c, "diff", "pp"), *_listed("revenue", "diff", lambda v: fig(v, "pp"))],
            ["t 值", val("revenue", c, "t", "t"), *_listed("revenue", "t", lambda v: fig(v, "t"))],
            ["檢驗的月份數", cnt(c["months"]), *_listed("revenue", "months", cnt)]]
    return out + _side("revenue", c, rows, [_cmp("差距", c["diff"], "pp", LISTED["revenue"], "diff")])


def _check_b(r: dict) -> list:
    c = r["checks"]["limit_up"]
    out = ["## (b) 起漲日收漲停", "",
           "比什麼：大盤急跌後的起漲日（用上市的發行量加權股價報酬指數認定），當天收漲停的上櫃股票減其餘上櫃股票，"
           "之後 5 個交易日的超額報酬。t 值以起漲日分群。", ""]
    out += _criteria_table("limit_up", c) + [""]
    out += _table(["項目", "上櫃"], [["起漲日：用到的天數／全部天數", f"{cnt(c['n_days_used'])}／{cnt(c['n_days'])}"],
                                    ["收漲停的筆數", cnt(c["n1"])], ["其餘股票的筆數", cnt(c["n0"])],
                                    ["t 值的分群數", cnt(c["clusters"])]])
    out += ["", "「用到的天數」是起漲日當天也是上櫃交易日的天數。",
            "", f"判定：照登記的標準**{_verdict(r, 'limit_up')}**。{_tool(r, 'limit_up')}"]
    rows = [["差距", val("limit_up", c, "diff", "pp"), *_listed("limit_up", "diff", lambda v: fig(v, "pp"))],
            ["t 值", val("limit_up", c, "t", "t"), *_listed("limit_up", "t", lambda v: fig(v, "t"))],
            ["起漲日天數", cnt(c["n_days"]), *_listed("limit_up", "n_days", cnt)]]
    return out + _side("limit_up", c, rows, [_cmp("差距", c["diff"], "pp", LISTED["limit_up"], "diff")])


def _check_c(r: dict) -> list:
    c = r["checks"]["exit"]
    out = ["## (c) 賣出線（跌破季線）", "",
           "比什麼：股票創 120 日新高後，隔天開盤買進（開盤鎖漲停或沒有開盤價就順延，最多 6 天）。每一筆交易比較兩種賣法："
           "收盤的還原價跌破 60 日平均（季線）就在隔天開盤賣出，和抱滿 250 個交易日；賣出後的錢放加權報酬指數。"
           "「平均最大回檔縮小」是 1 −（照這條線的平均最大回檔 ÷ 抱滿的平均最大回檔）。", ""]
    out += _criteria_table("exit", c) + [""]
    out += _table(["項目", "上櫃"], [["交易筆數", cnt(c["n"])], ["股票檔數", cnt(c["stocks"])],
                                    ["抱滿的平均最大回檔", fig(c["D_hold"], "pp")],
                                    ["照跌破季線的平均最大回檔", fig(c["D_rule"], "pp")],
                                    ["平均報酬差的 t 值（只供參考，沒有門檻）", fig(c["gap_t"], "t")],
                                    ["t 值的分群數", cnt(c["gap_clusters"])]])
    out += ["", f"判定：照登記的標準**{_verdict(r, 'exit')}**。{_tool(r, 'exit')}"]
    rows = [["平均報酬差（照跌破季線賣 − 抱滿）", val("exit", c, "gap", "pp"), *_listed("exit", "gap", lambda v: fig(v, "pp"))],
            ["平均最大回檔縮小", val("exit", c, "reduction", "ratio"), *_listed("exit", "reduction", lambda v: fig(v, "ratio"))],
            ["交易筆數", cnt(c["n"]), *_listed("exit", "n", cnt)]]
    return out + _side("exit", c, rows, [_cmp("平均報酬差", c["gap"], "pp", LISTED["exit"], "gap"),
                                          _cmp("平均最大回檔縮小", c["reduction"], "ratio", LISTED["exit"], "reduction")])


def _check_d(r: dict) -> list:
    c = r["checks"]["washout"]
    per = [(otc.WHOLE, c["periods"][otc.WHOLE])] + _parts(c)
    label = lambda k, v: ("全期 " if k == otc.WHOLE else "") + _span(v["period"])
    out = ["## (d) 融資洗出", "",
           "比什麼：股票在股票範圍內、還原收盤價第一次低於 250 日最高還原收盤價的 60%，這天是事件日（同一檔 250 個交易日內只取第一次）。"
           "事件日融資餘額要有 100 張以上，而且第 40 個交易日仍在股票範圍內；那天的融資餘額比事件日減少兩成以上是洗出、增加兩成以上是重新堆高。"
           "比較洗出組減重新堆高組，分類日之後 60 個交易日的超額報酬。t 值以月份分群。", "",
           "全期和兩段是**分開算的三次**，每一次各自只算事件之後要用到的日子全部落在那段期間內的事件；"
           "所以兩段的事件加起來不等於全期，兩段的差距也不能湊成全期的差距。", ""]
    out += _criteria_table("washout", c) + [""]
    out += _table(["期間", "跌破事件數", "分出洗出或堆高的事件數", "洗出組筆數", "堆高組筆數", "差距", "t 值", "t 值的分群數"],
                  [[label(k, v), cnt(v["n_events"]), cnt(v["n_classified"]), cnt(v["n1"]), cnt(v["n0"]),
                    val("washout", c, "diff", "pp", k), val("washout", c, "t", "t", k), cnt(v["clusters"])]
                   for k, v in per])
    out += ["", f"判定：照登記的標準**{_verdict(r, 'washout')}**。{_tool(r, 'washout')}"]
    w = c["periods"][otc.WHOLE]
    out += ["", f"和上市並排（上市的數字引用自 `{LISTED_SOURCE}`，資料到 2026-11-24；該檔沒有列融資洗出的 t 值，這裡不列）：", ""]
    names = [label(k, v) for k, v in per] + [n for _, n in LISTED_PERIODS]
    out += _table(["項目", *(f"上櫃 {n}" for n in names[:len(per)]), *names[len(per):]],
                  [["跌破事件數", *(cnt(v["n_events"]) for _, v in per), *_listed("washout", "n_events", cnt)],
                   ["分出洗出或堆高的事件數", *(cnt(v["n_classified"]) for _, v in per), *_listed("washout", "n_classified", cnt)],
                   ["差距", *(val("washout", c, "diff", "pp", k) for k, _ in per), *_listed("washout", "diff", lambda v: fig(v, "pp"))]])
    return out + ["", _cmp("全期差距", w["diff"], "pp", LISTED["washout"], "diff"), SIDE_NOTE]


def _limits(r: dict) -> list:
    codes = "、".join(f"{d} {c}" for d, c in otc.SUSPECT)
    return ["## 這次檢驗不能說明什麼", "",
            "1. **只有一段歷史。** 這是 2008 年到截止日這一段上櫃市場的結果；換一段時間，數字可能不同。",
            "2. **上櫃股票比上市股票小、成交比較少。** 股票範圍的門檻（成交金額 3,000 萬元、股價 10 元）和上市相同，"
            "但兩個市場的股票不一樣，實際買賣的難度也不一樣。",
            "3. **已知的資料限制**：上櫃 2007–2012 年沒有減資後恢復買賣的參考價，那些日子用當天開盤價當基準（面額變更同理）；"
            "2007 年的除權息紀錄沒有除權息前的收盤價，由程式從已下載的行情補上。",
            f"4. **三檔可疑資料**（{codes}）的超限原因沒有查明，各自從可疑日起 {otc.SUSPECT_DAYS} 個交易日排除在股票範圍外；"
            "排除了幾天寫在「這次檢驗怎麼做的」。",
            "5. **成立只是提高證據等級，不是保證。** 一項檢驗在這裡成立，"
            "表示它在上櫃這個事先沒看過結果的市場達到事先寫定的門檻，證據等級因此提高；這不代表以後一定會這樣。",
            "6. **上櫃資料只用這一次。** 這次算完之後，上櫃資料不再用來檢驗任何別的想法。",
            "7. **算之前上櫃資料被碰過的地方**，照實列在登記檔「上櫃資料被碰過的地方（照實列出）」"
            "（[上櫃檢驗登記.md](../registrations/上櫃檢驗登記.md)）。",
            "",
            "這是用過去資料做的研究，不是投資建議，也不保證未來的報酬。"]


def _changelog(r: dict) -> list:
    changes = r.get("changes") or []
    if not all(isinstance(x, str) for x in changes):
        raise otc.Refused("changes must be a list of strings")
    return ["## 變更紀錄", ""] + ([f"- {x}" for x in changes] if changes else ["（沒有）"])


def render(result: dict) -> str:
    r = result
    _checked(r)
    lines = ["# 上櫃檢驗的結果", "",
             f"上櫃截止日 {r['asof']}。除了各項「和上市並排」引用 `{LISTED_SOURCE}` 的上市數字，所有數字都來自 "
             "`reports/上櫃檢驗結果.json`。規則與門檻在計算之前寫在 [上櫃檢驗登記.md](../registrations/上櫃檢驗登記.md)，"
             "判定由程式照門檻做出。",
             "這是用過去資料做的研究，不是投資建議，也不保證未來的報酬。", ""]
    for part in (_summary(r), _method(r), _reading(), _check_a(r), _check_b(r), _check_c(r), _check_d(r),
                 _limits(r), _changelog(r)):
        lines += part + [""]
    text = "\n".join(lines).rstrip("\n") + "\n"
    bad = [w for w in FORBIDDEN if w in text]
    if bad:
        raise otc.Refused(f"the report would contain {bad}")
    return text


def write(result: dict, path: Path) -> Path:
    path = Path(path)
    path.write_text(render(result), encoding="utf-8")
    return path
