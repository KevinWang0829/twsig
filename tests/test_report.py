import json

import pytest

import targets
from twsig.studies import report


def _all_matching():
    return {s.key: s.target for s in report.SPECS}


def test_specs_come_from_the_shared_targets():
    by_key = {s.key: s for s in report.SPECS}
    assert by_key["h1.design.diff"].target == targets.H1["design"]["diff"]
    assert by_key["swing.holdout.MA60.reduction"].target == targets.SWING["holdout"]["MA60"][1]
    assert by_key["shock.n"].target == targets.SHOCK["n"]
    assert by_key["h.verdict.H1"].target == "通過"
    assert len(by_key) == len(report.SPECS)                # keys are unique


def test_compare_all_match():
    rows = report.compare(_all_matching())
    assert len(rows) == len(report.SPECS) and all(r["ok"] for r in rows)


def test_compare_flags_a_difference_beyond_tolerance():
    res = _all_matching()
    res["h1.design.diff"] += 2e-4                          # tolerance 1e-4
    res["shape.dates"] += 1                                # counts must be equal
    res["swing.verdict.W3"] = "通過"
    bad = {r["key"] for r in report.compare(res) if not r["ok"]}
    assert bad == {"h1.design.diff", "shape.dates", "swing.verdict.W3"}
    res = _all_matching()
    res["h1.design.diff"] += 0.5e-4
    assert all(r["ok"] for r in report.compare(res))


def test_compare_missing_result_is_not_a_match():
    res = _all_matching()
    del res["doubling.2019-2025.beats"]
    r = [x for x in report.compare(res) if x["key"] == "doubling.2019-2025.beats"][0]
    assert not r["ok"] and r["now"] is None


def test_render_for_a_reader():
    text = report.render(report.compare(_all_matching()), asof="2026-11-24")
    assert text.startswith("# ")
    assert "| 項目 | 試作數字 | 這次數字 | 是否相符 |" in text
    assert "不是投資建議" in text
    head = text[:text.index("| 項目 |")]
    for item in ("假設三之二", "假設四", "假設五", "大漲大跌日的餘波", "新聞"):
        assert item in head, item
    assert "不採用" in head and "`spike/`" in head
    assert f"{len(report.SPECS)} 項全部相符" in text
    assert "+2.48%" in text                                # H1 design difference shown as a percentage


def test_render_names_the_differences():
    res = _all_matching()
    res["h1.design.diff"] = 0.03
    text = report.render(report.compare(res), asof="2026-11-24")
    assert "1 項不符" in text and "不符" in text.split("| 項目 |", 1)[1]


def test_write_outputs(tmp_path):
    rows = report.compare(_all_matching())
    md, js = tmp_path / "r" / "重現結果.md", tmp_path / "d" / "reproduce.json"
    report.write(rows, "2026-11-24", md, js)
    assert md.read_text(encoding="utf-8").startswith("# ")
    data = json.loads(js.read_text(encoding="utf-8"))
    assert data["asof"] == "2026-11-24" and len(data["items"]) == len(report.SPECS)
    assert data["all_match"] is True


# --- F13: each row says what it is measured against ---------------------------------------

def _labels(prefix):
    return {s.key: s.label for s in report.SPECS if s.key.startswith(prefix)}


def test_no_blanket_claim_about_subtracting_all_stocks():
    text = report.render(report.compare(_all_matching()), asof="2026-11-24")
    assert "已經減去同期全部股票的平均" not in text


def test_excess_rows_name_the_all_stock_average():
    keys = [f"{h}.{k}.{m}" for k in ("design", "holdout")
            for h, m in (("h1", "diff"), ("h2", "ex60"), ("h3", "ex60"), ("h3", "ex120"), ("rebound", "diff"))]
    by_key = {s.key: s.label for s in report.SPECS}
    for key in keys:
        assert "減去同期全部股票的平均" in by_key[key], key


def test_swing_rows_name_the_index_or_holding():
    for key, label in _labels("swing.").items():
        if key.endswith((".R_mkt", ".w1", ".D_mkt", ".beats", ".w2")):
            assert "報酬指數" in label, key
        elif key.endswith(".dR"):
            assert "和抱滿比" in label, key
        assert "全部股票" not in label, key
    for key, label in _labels("doubling.").items():
        if key.endswith(".beats"):
            assert "報酬指數" in label, key


def test_trailing_exits_are_not_called_take_profit():
    assert report.RULE_NAMES["T15"] == "回落 15% 賣出" and report.RULE_NAMES["T25"] == "回落 25% 賣出"
    text = report.render(report.compare(_all_matching()), asof="2026-11-24")
    assert "停利" not in text and "最高的收盤回落 15%" in text


def test_explains_the_0050_2019_difference_with_the_acceptance_report():
    text = report.render(report.compare(_all_matching()), asof="2026-11-24")
    tail = text.split("## 說明", 1)[1]
    assert "0050" in tail and "2019" in tail and "資料驗收" in tail and "淨值" in tail and "否" in tail


def test_render_carries_the_data_cutoff_not_the_day_it_ran(monkeypatch):
    import datetime as dt

    class Later(dt.date):
        @classmethod
        def today(cls):
            return cls(2031, 1, 2)
    a = report.render(report.compare(_all_matching()), asof="2026-11-24")
    monkeypatch.setattr(report.datetime, "date", Later)
    b = report.render(report.compare(_all_matching()), asof="2026-11-24")
    assert a == b and "資料截止日 2026-11-24" in a and "2031" not in b
