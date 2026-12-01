"""Positional check of the OTC verification report: every figure of the hand-written result (tests/otc_helpers.py,
distinct sentinels) must appear in the cell or sentence of its own label, check and period. A cell that shows
another check's figure, another sub-period's figure, or a verdict taken from another check fails here."""
import copy
import itertools

import pytest
from otc_helpers import ASOF, sample_result

from twsig.studies import otc, otc_report
from twsig.studies.otc_report import cnt, fig

KEYS = ("revenue", "limit_up", "exit", "washout")
HEAD = {"revenue": "## (a)", "limit_up": "## (b)", "exit": "## (c)", "washout": "## (d)"}
NEXT = {"revenue": "## (b)", "limit_up": "## (c)", "exit": "## (d)", "washout": "## 這次檢驗不能說明什麼"}


# ---------------- parsing ----------------

def _tables(text):
    out, cur = [], []
    for line in text.splitlines() + [""]:
        if line.startswith("|"):
            cur.append([c.strip() for c in line.strip()[1:-1].split("|")])
        elif cur:
            out.append(cur)
            cur = []
    return [(t[0], t[2:]) for t in out]


def _table(section, header):
    """The one table in `section` whose header is exactly `header`, as {row label: {header: cell}}."""
    found = [rows for h, rows in _tables(section) if h == header]
    assert len(found) == 1, (header, [h for h, _ in _tables(section)])
    return {r[0]: dict(zip(header, r)) for r in found[0]}


def _table_starting(section, first_cols):
    found = [(h, rows) for h, rows in _tables(section) if h[:len(first_cols)] == first_cols]
    assert len(found) == 1, (first_cols, [h for h, _ in _tables(section)])
    h, rows = found[0]
    return h, {r[0]: dict(zip(h, r)) for r in rows}


def _section(text, start, end):
    return text[text.index(start):text.index(end)]


def _check_section(text, k):
    return _section(text, HEAD[k], NEXT[k])


def _summary_line(text, k):
    head = _section(text, "## 先講結論", "對工具的影響")
    (line,) = [l for l in head.splitlines() if l.startswith(f"- **{otc_report.LETTER[k]} ")]
    return line


def _tool_line(text, k):
    head = _section(text, "對工具的影響", "## 這次檢驗怎麼做的")
    (line,) = [l for l in head.splitlines() if l.startswith(f"- {otc_report.LETTER[k]} ")]
    return line


CRIT = ["項目", "上櫃", "門檻", "是否達標"]
COUNTS = ["項目", "上櫃"]
SPAN = f"2008-01-01 到 {ASOF}"
SIDE = ["項目", f"上櫃 {SPAN}", "上市 2007–2018", "上市 2019–2026"]


@pytest.fixture(scope="module")
def rt():
    r = sample_result()
    return r, otc_report.render(r)


# ---------------- figures next to their labels ----------------

def test_revenue_section(rt):
    r, text = rt
    c, sec = r["checks"]["revenue"], _check_section(text, "revenue")
    crit = _table(sec, CRIT)
    assert crit["差距"]["上櫃"] == fig(c["diff"], "pp") == "+2.63%"
    assert crit["差距"]["門檻"] == "大於 0，而且至少 +1.24%" and crit["差距"]["是否達標"] == "達標"
    assert crit["t 值"]["上櫃"] == fig(c["t"], "t") == "3.17" and crit["t 值"]["門檻"] == "至少 2"
    counts = _table(sec, COUNTS)
    assert counts["檢驗的月份數"]["上櫃"] == "213" and counts["最強 20% 的筆數"]["上櫃"] == "9,011"
    assert counts["最弱 20% 的筆數"]["上櫃"] == "8,997" and counts["t 值的分群數"]["上櫃"] == "212"
    side = _table(sec, SIDE)
    assert [side["差距"][h] for h in SIDE[1:]] == ["+2.63%", "+2.48%", "+6.95%"]
    assert [side["t 值"][h] for h in SIDE[1:]] == ["3.17", "5.47", "8.58"]
    assert [side["檢驗的月份數"][h] for h in SIDE[1:]] == ["213", "141", "92"]
    assert "上櫃的差距比上市 2007–2018 大、比上市 2019–2026 小；三個數字的正負號相同。" in sec


def test_limit_up_section(rt):
    r, text = rt
    c, sec = r["checks"]["limit_up"], _check_section(text, "limit_up")
    crit = _table(sec, CRIT)
    assert crit["差距"]["上櫃"] == "+1.44%" and crit["差距"]["門檻"] == "大於 0，而且至少 +0.51%"
    assert crit["t 值"]["上櫃"] == "2.63"
    counts = _table(sec, COUNTS)
    assert counts["起漲日：用到的天數／全部天數"]["上櫃"] == "39／41"
    assert counts["收漲停的筆數"]["上櫃"] == "1,311" and counts["其餘股票的筆數"]["上櫃"] == "7,433"
    assert counts["t 值的分群數"]["上櫃"] == "38"
    side = _table(sec, SIDE)
    assert [side["差距"][h] for h in SIDE[1:]] == ["+1.44%", "+1.02%", "+1.73%"]
    assert [side["t 值"][h] for h in SIDE[1:]] == ["2.63", "3.80", "2.50"]
    assert [side["起漲日天數"][h] for h in SIDE[1:]] == ["41", "35", "17"]
    assert "上櫃的差距比上市 2007–2018 大、比上市 2019–2026 小；三個數字的正負號相同。" in sec


def test_exit_section(rt):
    r, text = rt
    c, sec = r["checks"]["exit"], _check_section(text, "exit")
    crit = _table(sec, CRIT)
    gap = "平均報酬差（照跌破季線賣 − 抱滿）"
    assert crit[gap]["上櫃"] == "−0.42%" and crit[gap]["門檻"] == "不低於 −1.5%" and crit[gap]["是否達標"] == "達標"
    assert crit["平均最大回檔縮小"]["上櫃"] == "35.6%" and crit["平均最大回檔縮小"]["門檻"] == "至少 30%"
    counts = _table(sec, COUNTS)
    assert counts["交易筆數"]["上櫃"] == "6,129" and counts["股票檔數"]["上櫃"] == "587"
    assert counts["抱滿的平均最大回檔"]["上櫃"] == "−33.77%"
    assert counts["照跌破季線的平均最大回檔"]["上櫃"] == "−21.74%"
    assert counts["平均報酬差的 t 值（只供參考，沒有門檻）"]["上櫃"] == "−0.61"
    assert counts["t 值的分群數"]["上櫃"] == "211"
    side = _table(sec, SIDE)
    assert [side[gap][h] for h in SIDE[1:]] == ["−0.42%", "+0.84%", "+4.69%"]
    assert [side["平均最大回檔縮小"][h] for h in SIDE[1:]] == ["35.6%", "32.7%", "29.0%"]
    assert [side["交易筆數"][h] for h in SIDE[1:]] == ["6,129", "5,572", "4,533"]
    assert "上櫃的平均報酬差比上市 2007–2018 小、比上市 2019–2026 小；三個數字的正負號不全相同。" in sec
    assert "上櫃的平均最大回檔縮小比上市 2007–2018 大、比上市 2019–2026 大；三個數字的正負號相同。" in sec


def test_washout_section_whole_and_both_parts(rt):
    r, text = rt
    c, sec = r["checks"]["washout"], _check_section(text, "washout")
    crit = _table(sec, CRIT)
    assert crit["全期差距"]["上櫃"] == "+3.52%" and crit["全期差距"]["門檻"] == "大於 0，而且大於 +0.585%（來回成本）"
    assert crit["全期 t 值"]["上櫃"] == "2.94"
    assert crit["2008-01-01 到 2018-12-31 差距"]["上櫃"] == "+2.13%"
    assert crit["2019-01-01 到 2026-11-26 差距"]["上櫃"] == "+4.78%"
    assert crit["2019-01-01 到 2026-11-26 差距"]["門檻"] == "大於 0"
    _, per = _table_starting(sec, ["期間", "跌破事件數"])
    want = {f"全期 {SPAN}": ["2,031", "517", "233", "251", "+3.52%", "2.94", "177"],
            "2008-01-01 到 2018-12-31": ["1,123", "289", "131", "143", "+2.13%", "1.37", "101"],
            "2019-01-01 到 2026-11-26": ["845", "201", "91", "99", "+4.78%", "2.41", "70"]}
    assert list(per) == list(want)
    for label, cells in want.items():
        assert list(per[label].values())[1:] == cells, label
    assert "分開算的三次" in sec and "兩段的事件加起來不等於全期" in sec
    h, side = _table_starting(sec, ["項目", f"上櫃 全期 {SPAN}"])
    assert h[1:] == [f"上櫃 全期 {SPAN}", "上櫃 2008-01-01 到 2018-12-31", "上櫃 2019-01-01 到 2026-11-26",
                     "上市 2007–2018", "上市 2019–2026"]
    assert list(side["跌破事件數"].values())[1:] == ["2,031", "1,123", "845", "1,197", "1,046"]
    assert list(side["分出洗出或堆高的事件數"].values())[1:] == ["517", "289", "201", "307", "318"]
    assert list(side["差距"].values())[1:] == ["+3.52%", "+2.13%", "+4.78%", "+1.71%", "+9.61%"]
    assert "上櫃的全期差距比上市 2007–2018 大、比上市 2019–2026 小；三個數字的正負號相同。" in sec


def test_summary_lines_carry_each_checks_own_figures(rt):
    r, text = rt
    assert "差距 +2.63%（門檻：大於 0，而且至少 +1.24%，達標）；t 值 3.17（門檻：至少 2，達標）" in _summary_line(text, "revenue")
    assert "差距 +1.44%（門檻：大於 0，而且至少 +0.51%，達標）；t 值 2.63（門檻：至少 2，達標）" in _summary_line(text, "limit_up")
    line = _summary_line(text, "exit")
    assert "−0.42%（門檻：不低於 −1.5%，達標）" in line and "平均最大回檔縮小 35.6%（門檻：至少 30%，達標）" in line
    line = _summary_line(text, "washout")
    assert "全期差距 +3.52%（門檻：大於 0，而且大於 +0.585%（來回成本），達標）" in line
    assert "全期 t 值 2.94（門檻：至少 2，達標）" in line
    assert "2008-01-01 到 2018-12-31 差距 +2.13%（門檻：大於 0，達標）" in line
    assert "2019-01-01 到 2026-11-26 差距 +4.78%（門檻：大於 0，達標）" in line


def test_method_section(rt):
    r, text = rt
    sec = _section(text, "## 這次檢驗怎麼做的", "## 怎麼讀這些數字")
    bullets = [l for l in sec.splitlines() if l.startswith("- ")]
    assert 5 <= len(bullets) <= 8
    assert f"期間 2008-01-01 到 {ASOF}（上櫃截止日 {ASOF}）" in sec
    assert "  - 2007-07-16 5491：2007-07-16 到 2008-07-21，排除了 187 個股票範圍內的日子。" in sec
    assert "  - 2007-07-30 3086：2007-07-30 到 2008-08-04，排除了 203 個股票範圍內的日子。" in sec
    assert "  - 2007-08-08 8121：2007-08-08 到 2008-08-13，排除了 149 個股票範圍內的日子。" in sec
    assert f"上櫃資料最後一天 {ASOF}（資料庫完整到 {ASOF}），期間內 4,611 個交易日" in sec
    assert f"上市資料最後一天 {ASOF}（資料庫完整到 2026-11-27），期間內 4,633 個交易日" in sec
    assert "重現結果.md" in sec


def test_method_names_a_suspect_code_absent_from_the_data():
    r = sample_result()
    r["masked"] = [m for m in r["masked"] if m["code"] != "3086"]
    text = otc_report.render(r)
    assert "  - 2007-07-30 3086：沒有出現在上櫃資料裡，沒有排除任何日子。" in text
    assert "排除了 187 個" in text and "排除了 149 個" in text


def test_commit_is_shown_when_present():
    r = {**sample_result(), "commit": "abc123-dirty"}
    assert "`abc123-dirty`" in otc_report.render(r)
    assert "程式版本" not in otc_report.render(sample_result())


# ---------------- verdicts and levels ----------------

LEVEL_WORDS = {
    "revenue": ("證據等級「通過」。照樣顯示比值與排名。", "證據等級「參考」，說明文字會註明兩個市場的結果不一致。照樣顯示比值與排名。"),
    "limit_up": ("證據等級「通過」。照樣顯示。", "證據等級「參考」，說明文字會註明兩個市場的結果不一致。照樣顯示。"),
    "exit": ("證據等級「通過」，說明文字會註明上市 2019–2026 那一段差一點沒有達標（29.0%，門檻 30%）。工具一定有賣出線",
             "證據等級「參考」，說明文字會註明上市（2019–2026 縮小 29.0%）和上櫃都沒有達到門檻。工具一定有賣出線"),
    "washout": ("「通過（上櫃）」，這一項進入工具。", "「不採用」，這一項不出現在工具裡。"),
}


@pytest.mark.parametrize("passed", list(itertools.product((True, False), repeat=4)),
                         ids=lambda p: "".join("P" if x else "F" for x in p))
def test_every_combination_of_verdicts(passed):
    r = sample_result(passed)
    text = otc_report.render(r)
    for k, ok in zip(KEYS, passed):
        word = "成立" if ok else "不成立"
        line = _summary_line(text, k)
        assert f"：照登記的標準{word}。**" in line, (k, line)
        tool = _tool_line(text, k)
        assert tool.startswith(f"- {otc_report.LETTER[k]} {otc_report.NAME[k]}{word} → ")
        assert LEVEL_WORDS[k][0 if ok else 1] in tool, (k, tool)
        sec = _check_section(text, k)
        (verdict,) = [l for l in sec.splitlines() if l.startswith("判定：")]
        assert verdict.startswith(f"判定：照登記的標準**{word}**。") and LEVEL_WORDS[k][0 if ok else 1] in verdict
        marks = [row["是否達標"] for row in _table(sec, CRIT).values()]
        assert all(m == "達標" for m in marks) == ok
        assert f"「{r['levels'][k]}」" in verdict


def test_washout_fails_on_a_part_alone():
    r = sample_result()
    w = r["checks"]["washout"]
    w["periods"]["2008-2018"]["diff"] = -0.0031
    w["passed"] = False
    r["levels"] = otc.levels(r["checks"])
    text = otc_report.render(r)
    crit = _table(_check_section(text, "washout"), CRIT)
    row = crit["2008-01-01 到 2018-12-31 差距"]
    assert row["上櫃"] == "−0.31%" and row["是否達標"] == "沒達標"
    assert crit["2019-01-01 到 2026-11-26 差距"]["是否達標"] == "達標"
    assert crit["全期差距"]["是否達標"] == "達標" and crit["全期 t 值"]["是否達標"] == "達標"
    assert "：照登記的標準不成立。**" in _summary_line(text, "washout")
    assert "「不採用」，這一項不出現在工具裡。" in _tool_line(text, "washout")
    _, per = _table_starting(_check_section(text, "washout"), ["期間", "跌破事件數"])
    assert per["2008-01-01 到 2018-12-31"]["差距"] == "−0.31%"


def test_nan_figures_render_as_not_computable_and_fail():
    r = sample_result()
    r["checks"]["washout"]["periods"]["2019-"].update(diff=None, t=None)
    r["checks"]["washout"]["passed"] = False
    r["levels"] = otc.levels(r["checks"])
    text = otc_report.render(r)
    row = _table(_check_section(text, "washout"), CRIT)["2019-01-01 到 2026-11-26 差距"]
    assert row["上櫃"] == "無法計算" and row["是否達標"] == "沒達標"


def test_a_passed_flag_that_disagrees_with_its_figures_is_refused():
    r = sample_result()
    r["checks"]["limit_up"]["passed"] = False
    r["levels"] = otc.levels(r["checks"])
    with pytest.raises(otc.Refused, match="limit_up"):
        otc_report.render(r)


def test_levels_that_are_not_the_verdicts_levels_are_refused():
    r = sample_result()
    r["levels"]["revenue"] = "參考"
    with pytest.raises(otc.Refused, match="levels"):
        otc_report.render(r)


def test_another_exit_rule_is_refused():
    r = sample_result()
    r["rule"] = "T15"
    with pytest.raises(otc.Refused, match="T15"):
        otc_report.render(r)


# ---------------- more decimals near a bar ----------------

@pytest.mark.parametrize("x, kind, bars, want", [
    (0.012399, "pp", [(">", 0.0), (">=", 0.0124)], "+1.2399%"),   # +1.24% would look as if it met the bar
    (0.0124, "pp", [(">", 0.0), (">=", 0.0124)], "+1.24%"),       # exactly on a >= bar: met, usual decimals
    (0.00585, "pp", [(">", 0.0), (">", 0.00585)], "+0.585%"),     # +0.59% would look above a strict bar
    (0.005851, "pp", [(">", 0.0), (">", 0.00585)], "+0.59%"),
    (0.00004, "pp", [(">", 0.0)], "+0.004%"),                      # +0.00% would look not above 0
    (-0.00004, "pp", [(">", 0.0)], "−0.004%"),                     # a non-zero value never reads as zero
    (0.00004, "pp", [], "+0.004%"),
    (0.0, "pp", [(">", 0.0)], "0.00%"),                          # zero carries no sign
    (-0.0, "pp", [], "0.00%"),
    (0.0, "ratio", [(">=", 0.30)], "0.0%"),
    (0.29999999999999993, "ratio", [(">=", 0.30)], "29.999999999999993%"),   # one ulp under: exact expansion
    (2.0, "t", [(">=", 2.0)], "2.00"),
    (1e-15, "pp", [(">", 0.0)], "+0.0000000000001%"),
    (5e-324, "pp", [(">", 0.0)], "+5e-322%"),                    # beyond MAX_DECIMALS: scientific, still exact
    (-5e-324, "pp", [(">", 0.0)], "−5e-322%"),
    (5e-324, "t", [], "5e-324"),
    (1.996, "t", [(">=", 2.0)], "1.996"),
    (2.004, "t", [(">=", 2.0)], "2.00"),
    (0.29996, "ratio", [(">=", 0.30)], "29.996%"),
    (-0.015001, "pp", [(">=", -0.015)], "−1.5001%"),
])
def test_more_decimals_only_when_rounding_would_cross_the_bar(x, kind, bars, want):
    assert fig(x, kind, bars) == want


def test_more_decimals_in_the_rendered_report():
    r = sample_result()
    r["checks"]["revenue"].update(diff=0.012399)
    r["checks"]["revenue"]["passed"] = False
    r["checks"]["limit_up"].update(t=1.996)
    r["checks"]["limit_up"]["passed"] = False
    r["levels"] = otc.levels(r["checks"])
    text = otc_report.render(r)
    a = _table(_check_section(text, "revenue"), CRIT)["差距"]
    assert a["上櫃"] == "+1.2399%" and a["是否達標"] == "沒達標"
    assert "差距 +1.2399%（門檻：大於 0，而且至少 +1.24%，沒達標）" in _summary_line(text, "revenue")
    b = _table(_check_section(text, "limit_up"), CRIT)["t 值"]
    assert b["上櫃"] == "1.996" and b["是否達標"] == "沒達標"


# ---------------- words, limitations and change log ----------------

@pytest.mark.parametrize("passed", [(True,) * 4, (False,) * 4])
def test_forbidden_words_are_absent(passed):
    text = otc_report.render(sample_result(passed))
    for w in ("穩賺", "保證獲利", "建議買進", "證明"):
        assert w not in text
    assert "不是投資建議" in text and "不保證未來的報酬" in text


def test_limits_section(rt):
    _, text = rt
    sec = _section(text, "## 這次檢驗不能說明什麼", "## 變更紀錄")
    for s in ("只有一段歷史", "上櫃股票比上市股票小", "2007–2012 年沒有減資後恢復買賣的參考價", "2007 年的除權息紀錄",
              "2007-07-16 5491、2007-07-30 3086、2007-08-08 8121", "不是保證", "不再用來檢驗任何別的想法",
              "上櫃資料被碰過的地方"):
        assert s in sec, s


def test_change_log_empty_and_listed():
    text = otc_report.render(sample_result())
    assert text.rstrip().endswith("## 變更紀錄\n\n（沒有）")
    r = {**sample_result(), "changes": ["2026-12-01 第一項修正。", "2026-12-02 第二項修正。"]}
    text = otc_report.render(r)
    assert text.rstrip().endswith("## 變更紀錄\n\n- 2026-12-01 第一項修正。\n- 2026-12-02 第二項修正。")
    with pytest.raises(otc.Refused):
        otc_report.render({**sample_result(), "changes": [{"text": "x"}]})


def test_render_does_not_change_the_result():
    r = sample_result()
    before = copy.deepcopy(r)
    otc_report.render(r)
    assert r == before


def test_write(tmp_path):
    p = otc_report.write(sample_result(), tmp_path / "x.md")
    assert p.read_text(encoding="utf-8") == otc_report.render(sample_result())


def test_listed_constants_match_the_reproduction_report():
    """The quoted listed figures are the 「這次數字」 cells of reports/重現結果.md."""
    from twsig import config
    rows = {}
    for line in (config.REPORTS / "重現結果.md").read_text(encoding="utf-8").splitlines():
        if line.startswith("| 20"):
            cells = [c.strip() for c in line.strip()[1:-1].split("|")]
            rows[cells[0]] = cells[2]
    L = otc_report.LISTED
    for p, y in (("design", "2007–2018"), ("holdout", "2019–2026")):
        ex = "（每檔先減去同期全部股票的平均）"
        assert rows[f"{y} 檢驗的月份數"] == cnt(L["revenue"][p]["months"])
        assert rows[f"{y} 營收最強 20% 減最弱 20%，之後三個月的報酬差距{ex}"] == fig(L["revenue"][p]["diff"], "pp")
        assert rows[f"{y} 急跌後的起漲日天數"] == cnt(L["limit_up"][p]["n_days"])
        assert rows[f"{y} 收漲停的股票減其他股票，之後 5 天的報酬差距{ex}"] == fig(L["limit_up"][p]["diff"], "pp")
        assert rows[f"{y} 交易筆數"] == cnt(L["exit"][p]["n"])
        assert rows[f"{y} 跌破季線 減抱滿，平均報酬差距（和抱滿比；波段三）"] == fig(L["exit"][p]["gap"], "pp")
        assert rows[f"{y} 跌破季線，平均回檔比抱滿縮小的幅度"] == fig(L["exit"][p]["reduction"], "ratio")
        assert rows[f"{y} 跌 40% 的事件數"] == cnt(L["washout"][p]["n_events"])
        assert rows[f"{y} 能分出洗出或堆高的事件數"] == cnt(L["washout"][p]["n_classified"])
        assert rows[f"{y} 洗出減堆高，之後三個月的報酬差距{ex}"] == fig(L["washout"][p]["diff"], "pp")
    t = [l for l in (config.REPORTS / "重現結果.md").read_text(encoding="utf-8").splitlines() if "差距的 t 值" in l]
    assert [l.split("|")[3].strip() for l in t] == [fig(L["revenue"]["design"]["t"], "t"), fig(L["revenue"]["holdout"]["t"], "t"),
                                                    fig(L["limit_up"]["design"]["t"], "t"), fig(L["limit_up"]["holdout"]["t"], "t")]


# ---------------- every display of a figure with a bar uses that bar ----------------

def test_near_bar_figures_read_the_same_in_every_table():
    r = sample_result()
    ch = r["checks"]
    ch["revenue"].update(diff=0.012399, passed=False)
    ch["limit_up"].update(t=1.996, passed=False)
    ch["exit"].update(reduction=0.29996, passed=False)
    ch["washout"]["periods"]["whole"].update(t=1.996)
    ch["washout"]["periods"]["2019-"].update(diff=-0.00004)
    ch["washout"].update(t=1.996, passed=False)
    r["levels"] = otc.levels(ch)
    text = otc_report.render(r)
    a = _check_section(text, "revenue")
    assert _table(a, SIDE)["差距"][SIDE[1]] == _table(a, CRIT)["差距"]["上櫃"] == "+1.2399%"
    b = _check_section(text, "limit_up")
    assert _table(b, SIDE)["t 值"][SIDE[1]] == _table(b, CRIT)["t 值"]["上櫃"] == "1.996"
    c = _check_section(text, "exit")
    assert _table(c, SIDE)["平均最大回檔縮小"][SIDE[1]] == _table(c, CRIT)["平均最大回檔縮小"]["上櫃"] == "29.996%"
    d = _check_section(text, "washout")
    crit = _table(d, CRIT)
    _, per = _table_starting(d, ["期間", "跌破事件數"])
    assert per[f"全期 {SPAN}"]["t 值"] == crit["全期 t 值"]["上櫃"] == "1.996"
    assert per["2019-01-01 到 2026-11-26"]["差距"] == crit["2019-01-01 到 2026-11-26 差距"]["上櫃"] == "−0.004%"
    _, side = _table_starting(d, ["項目", f"上櫃 全期 {SPAN}"])
    assert side["差距"]["上櫃 2019-01-01 到 2026-11-26"] == "−0.004%"
    assert side["差距"][f"上櫃 全期 {SPAN}"] == crit["全期差距"]["上櫃"]


def test_side_by_side_says_it_is_description_only(rt):
    _, text = rt
    for k in KEYS:
        assert otc_report.SIDE_NOTE in _check_section(text, k)
    assert otc_report.SIDE_NOTE == "上市的兩段和上櫃的期間不同，並排只是描述，不是判定。"


def test_limits_pass_sentence(rt):
    _, text = rt
    assert "表示它在上櫃這個事先沒看過結果的市場達到事先寫定的門檻，證據等級因此提高；這不代表以後一定會這樣。" in text


def test_the_exit_outcome_quotes_the_listed_constant(monkeypatch):
    monkeypatch.setitem(otc_report.LISTED["exit"]["holdout"], "reduction", 0.281)
    for ok in (True, False):
        text = otc_report.render(sample_result((True, True, ok, True)))
        assert "28.1%" in _tool_line(text, "exit") and "29.0%" not in _tool_line(text, "exit")


@pytest.mark.parametrize("where", ["top", "revenue", "washout"])
def test_thresholds_other_than_the_registered_ones_are_refused(where):
    r = sample_result()
    if where == "top":
        r["thresholds"]["rev_min"] = 0.01
    elif where == "revenue":
        r["checks"]["revenue"]["thresholds"]["diff_min"] = 0.01
    else:
        r["checks"]["washout"]["thresholds"]["parts_above"] = -0.01
    with pytest.raises(otc.Refused, match="thresholds"):
        otc_report.render(r)


# ---------------- the renderer's bars against otc.check_*'s operators ----------------

def _cd(diff, t):
    return {"diff": diff, "t": t, "n1": 1, "n0": 1, "clusters": 1}


def _otc_flag(monkeypatch, k, figs):
    """The `passed` flag otc.check_* itself gives for these figures (study outputs stubbed)."""
    from twsig.studies import events, swing
    period = ("2008-01-01", ASOF)
    if k == "revenue":
        monkeypatch.setattr(events, "h1", lambda P, p: {"ex60": _cd(figs["diff"], figs["t"]), "months": 1})
        return otc.check_revenue(None, period)["passed"]
    if k == "exit":
        monkeypatch.setattr(swing, "trades", lambda P, samples: None)
        monkeypatch.setattr(swing, "_sample_summary", lambda T: {
            "n": 1, "stocks": 1, "mean": {"D_hold": -0.3},
            "exits": {"MA60": {"dR_vs_hold": {"mean": figs["gap"], "t": 0.0, "clusters": 1}, "D": -0.2,
                               "D_reduction": figs["reduction"]}}})
        return otc.check_exit(None, "MA60", period)["passed"]
    parts = {"whole": (figs["diff"], figs["t"]), "a": (0.02, 1.0), "b": (0.03, 1.0)}
    periods = {"whole": period, "a": ("2008-01-01", "2018-12-31"), "b": ("2019-01-01", ASOF)}
    lookup = {v: parts[k2] for k2, v in periods.items()}
    monkeypatch.setattr(events, "h3", lambda P, p: {"n_events": 1, "n_classified": 1, "ex60": _cd(*lookup[tuple(p)])})
    return otc.check_washout(None, periods)["passed"]


@pytest.mark.parametrize("k, figs, row, cell", [
    ("washout", {"diff": 0.00585, "t": 2.94}, "全期差距", "+0.585%"),
    ("revenue", {"diff": 0.0124, "t": 3.17}, "差距", "+1.24%"),
    ("revenue", {"diff": 0.0263, "t": 2.0}, "t 值", "2.00"),
    ("exit", {"gap": -0.0042, "reduction": 0.30}, "平均最大回檔縮小", "30.0%"),
    ("exit", {"gap": -0.015, "reduction": 0.3561}, "平均報酬差（照跌破季線賣 − 抱滿）", "−1.50%"),
])
def test_exact_boundaries_agree_with_otc(monkeypatch, k, figs, row, cell):
    flag = _otc_flag(monkeypatch, k, figs)
    assert flag == (k != "washout")          # >= bars are met on the bar; the washout's > bar is not
    r = sample_result()
    c = r["checks"][k]
    c.update(figs, passed=flag)
    if k == "washout":
        c["periods"]["whole"].update(figs)
    r["levels"] = otc.levels(r["checks"])
    crit = _table(_check_section(otc_report.render(r), k), CRIT)   # renders: the renderer agrees with otc
    assert crit[row]["上櫃"] == cell and crit[row]["是否達標"] == ("達標" if flag else "沒達標")


# ---------------- the side-by-side sentence agrees with the cells ----------------

@pytest.mark.parametrize("x, want", [
    (4e-5, "上櫃的差距比上市 2007–2018 小、比上市 2019–2026 小；三個數字的正負號相同。"),
    (-4e-5, "上櫃的差距比上市 2007–2018 小、比上市 2019–2026 小；三個數字的正負號不全相同。"),
    (0.0248, "上櫃的差距和上市 2007–2018 一樣、比上市 2019–2026 小；三個數字的正負號相同。"),
    (0.02484, "上櫃的差距比上市 2007–2018 大、比上市 2019–2026 小；三個數字的正負號相同。"),   # cells both +2.48%
])
def test_comparison_sentence_uses_raw_values(x, want):
    r = sample_result()
    r["checks"]["revenue"].update(diff=x, passed=x >= otc.TH["rev_min"])
    r["levels"] = otc.levels(r["checks"])
    sec = _check_section(otc_report.render(r), "revenue")
    assert want in sec
    cell = _table(sec, SIDE)["差距"][SIDE[1]]
    assert (cell.startswith("+")) == (x > 0)


@pytest.mark.parametrize("x, sign", [(4e-5, "相同"), (-4e-5, "不全相同")])
def test_comparison_sentence_raw_for_exit_gap_and_washout(x, sign):
    r = sample_result()
    r["checks"]["exit"]["gap"] = x          # passes either way (>= -1.5%)
    w = r["checks"]["washout"]
    w["periods"]["whole"]["diff"] = w["diff"] = x
    w["passed"] = False
    r["levels"] = otc.levels(r["checks"])
    text = otc_report.render(r)
    assert f"上櫃的平均報酬差比上市 2007–2018 小、比上市 2019–2026 小；三個數字的正負號{sign}。" in _check_section(text, "exit")
    assert f"上櫃的全期差距比上市 2007–2018 小、比上市 2019–2026 小；三個數字的正負號{sign}。" in _check_section(text, "washout")


def test_a_zero_figure_has_no_sign_and_the_sentence_says_it_is_zero():
    r = sample_result()
    r["checks"]["revenue"].update(diff=0.0, passed=False)
    r["checks"]["exit"]["gap"] = 0.0
    r["levels"] = otc.levels(r["checks"])
    text = otc_report.render(r)
    a = _check_section(text, "revenue")
    assert _table(a, CRIT)["差距"]["上櫃"] == _table(a, SIDE)["差距"][SIDE[1]] == "0.00%"
    assert "上櫃的差距比上市 2007–2018 小、比上市 2019–2026 小；上櫃這個數字是 0，沒有正負。" in a
    assert "正負號不全相同" not in a
    c = _check_section(text, "exit")
    gap = "平均報酬差（照跌破季線賣 − 抱滿）"
    assert _table(c, CRIT)[gap]["上櫃"] == _table(c, SIDE)[gap][SIDE[1]] == "0.00%"
    assert "上櫃的平均報酬差比上市 2007–2018 小、比上市 2019–2026 小；上櫃這個數字是 0，沒有正負。" in c
    assert "差距 0.00%（門檻：大於 0，而且至少 +1.24%，沒達標）" in _summary_line(text, "revenue")
