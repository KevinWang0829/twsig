"""Reproduction report: rerun the studies on the listed (TWSE) data and compare with the spike's numbers.

`python -m twsig reproduce` writes reports/重現結果.md (for a reader who does not program) and
data/derived/reproduce.json. The target numbers come from twsig.studies.targets, shared with the tests.
"""
from __future__ import annotations

import datetime
import json
import math
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from twsig import config, panel, stats
from twsig.signals import shock
from twsig.studies import descriptive, events, rebound, swing
from twsig.studies import targets as T

MEAN_TOL, T_TOL = 1e-4, 0.01              # as the seed tests
SHARE_TOL, DOUBLING_TOL = 0.01, 0.005
SAMPLES = {"design": config.DESIGN, "holdout": config.HOLDOUT}
PERIOD = {"design": "2007–2018", "holdout": "2019–2026"}
RULE_NAMES = {"T15": "回落 15% 賣出", "T25": "回落 25% 賣出", "MA60": "跌破季線"}
EXCESS = "（每檔先減去同期全部股票的平均）"      # fwd_excess: each stock minus the universe mean
MARKET = "同期大盤（報酬指數）"         # the total-return index


@dataclass(frozen=True)
class Spec:
    key: str
    group: str
    label: str
    target: object
    tol: float = 0.0          # 0: must be equal
    kind: str = "int"         # int | pct | t | share | text


def _specs() -> list:
    s = []
    g = "資料"
    s += [Spec("shape.dates", g, "交易日數", T.SHAPE[0]), Spec("shape.codes", g, "股票代號數", T.SHAPE[1])]
    s += [Spec(f"year_0050.{y}", g, f"0050 {y} 年含息報酬", r, T.YEAR_TOL, "pct") for y, r in T.YEAR_0050.items()]

    g = "假設一：月營收創高的股票較好"
    for k, p in PERIOD.items():
        x = T.H1[k]
        s += [Spec(f"h1.{k}.months", g, f"{p} 檢驗的月份數", x["clusters"]),
              Spec(f"h1.{k}.diff", g, f"{p} 營收最強 20% 減最弱 20%，之後三個月的報酬差距{EXCESS}", x["diff"], MEAN_TOL, "pct"),
              Spec(f"h1.{k}.t", g, f"{p} 差距的 t 值", x["t"], T_TOL, "t")]
    s.append(Spec("h.verdict.H1", g, "判定", T.H_VERDICTS["H1"], kind="text"))

    g = "假設二：飆股越擁擠之後越差"
    for k, p in PERIOD.items():
        x = T.H2[k]
        s += [Spec(f"h2.{k}.n_events", g, f"{p} 飆股事件數", x["n_events"]),
              Spec(f"h2.{k}.ex60", g, f"{p} 最擁擠減最不擁擠三分之一，之後三個月的報酬差距{EXCESS}", x["ex60"], MEAN_TOL, "pct"),
              Spec(f"h2.{k}.crash_m1", g, f"{p} 最擁擠三分之一，三個月內跌 30% 以上的比例", x["crash_m1"], MEAN_TOL, "share"),
              Spec(f"h2.{k}.crash_m0", g, f"{p} 最不擁擠三分之一，同上", x["crash_m0"], MEAN_TOL, "share"),
              Spec(f"h2.{k}.crash_all", g, f"{p} 全部事件，同上", x["crash_all"], MEAN_TOL, "share")]
    s.append(Spec("h.verdict.H2", g, "判定", T.H_VERDICTS["H2"], kind="text"))

    g = "假設三：崩跌後融資洗出的優於重新堆高的"
    for k, p in PERIOD.items():
        x = T.H3[k]
        s += [Spec(f"h3.{k}.n_events", g, f"{p} 跌 40% 的事件數", x["n_events"]),
              Spec(f"h3.{k}.n_classified", g, f"{p} 能分出洗出或堆高的事件數", x["n_classified"]),
              Spec(f"h3.{k}.ex60", g, f"{p} 洗出減堆高，之後三個月的報酬差距{EXCESS}", x["ex60"], MEAN_TOL, "pct"),
              Spec(f"h3.{k}.ex120", g, f"{p} 洗出減堆高，之後六個月的報酬差距{EXCESS}", x["ex120"], MEAN_TOL, "pct")]
    s.append(Spec("h.verdict.H3", g, "判定", T.H_VERDICTS["H3"], kind="text"))

    g = "起漲日與當天收漲停的股票"
    for k, p in PERIOD.items():
        x = T.REBOUND[k]
        s += [Spec(f"rebound.{k}.n_days", g, f"{p} 急跌後的起漲日天數", x["n_days"]),
              Spec(f"rebound.{k}.false_start", g, f"{p} 起漲後 20 天內大盤又破底的比例", x["false_start"], MEAN_TOL, "share"),
              Spec(f"rebound.{k}.diff", g, f"{p} 收漲停的股票減其他股票，之後 5 天的報酬差距{EXCESS}", x["diff"], MEAN_TOL, "pct"),
              Spec(f"rebound.{k}.t", g, f"{p} 差距的 t 值", x["t"], T_TOL, "t")]
    s.append(Spec("rebound.last_day", g, "最近一次起漲日", T.REBOUND_LAST_DAY, kind="text"))

    g = "波段：創 120 日新高買進，抱一年"
    for k, p in PERIOD.items():
        x = T.SWING[k]
        s += [Spec(f"swing.{k}.n", g, f"{p} 交易筆數", x["n"]),
              Spec(f"swing.{k}.R_hold", g, f"{p} 抱滿一年，平均報酬（扣除交易成本，不減任何比較基準）", x["R_hold"], MEAN_TOL, "pct"),
              Spec(f"swing.{k}.R_mkt", g, f"{p} {MARKET}，平均報酬", x["R_mkt"], MEAN_TOL, "pct"),
              Spec(f"swing.{k}.w1", g, f"{p} 抱滿減{MARKET}（波段一）", x["w1"], MEAN_TOL, "pct"),
              Spec(f"swing.{k}.D_hold", g, f"{p} 抱滿，平均最大回檔", x["D_hold"], MEAN_TOL, "pct"),
              Spec(f"swing.{k}.D_mkt", g, f"{p} {MARKET}，平均最大回檔", x["D_mkt"], MEAN_TOL, "pct"),
              Spec(f"swing.{k}.beats", g, f"{p} 抱滿贏過{MARKET}的筆數比例", x["beats"], MEAN_TOL, "share"),
              Spec(f"swing.{k}.w2", g, f"{p} 營收創高減沒有創高，兩組都先減去{MARKET}（波段二）", x["w2"], MEAN_TOL, "pct")]
        for v, name in RULE_NAMES.items():
            dR, red = x[v]
            s += [Spec(f"swing.{k}.{v}.dR", g, f"{p} {name} 減抱滿，平均報酬差距（和抱滿比；波段三）", dR, MEAN_TOL, "pct"),
                  Spec(f"swing.{k}.{v}.reduction", g, f"{p} {name}，平均回檔比抱滿縮小的幅度", red, MEAN_TOL, "share")]
    v = T.SWING_VERDICTS
    s += [Spec("swing.verdict.W1", g, "波段一判定", v["W1"], kind="text"),
          Spec("swing.verdict.W2", g, "波段二判定", v["W2"], kind="text"),
          Spec("swing.verdict.W3_selected", g, "波段三選出的出場規則", RULE_NAMES[v["W3_selected"]], kind="text"),
          Spec("swing.verdict.W3", g, "波段三判定", v["W3"], kind="text")]

    g = "大盤急跌之後多久見底（描述統計）"
    x = T.SHOCK
    s += [Spec("shock.n", g, "急跌次數（指數從 2005-01-03 算起）", x["n"]),
          Spec("shock.median_days_to_low", g, "到最低點的天數，中位數", x["median_days_to_low"]),
          Spec("shock.share_higher_60", g, "60 個交易日後比當時高的比例", x["share_higher_60"], SHARE_TOL, "share"),
          Spec("shock.n_above200", g, "發生時在 200 日線之上的次數", x["n_above200"]),
          Spec("shock.n_below200", g, "發生時在 200 日線之下的次數", x["n_below200"])]
    x = T.SHOCK_FROM_2006
    s += [Spec("shock2006.n", g, "急跌次數（指數從 2006 年算起）", x["n"]),
          Spec("shock2006.share_higher_60", g, "同上，60 個交易日後比當時高的比例", x["share_higher_60"], SHARE_TOL, "share"),
          Spec("shock2006.n_above200", g, "同上，在 200 日線之上的次數", x["n_above200"]),
          Spec("shock2006.n_below200", g, "同上，在 200 日線之下的次數", x["n_below200"])]

    g = "一年後翻倍的股票（描述統計）"
    for p, x in T.DOUBLING.items():
        s += [Spec(f"doubling.{p}.doubled", g, f"{p} 一年後翻倍的比例", x["doubled"], DOUBLING_TOL, "share"),
              Spec(f"doubling.{p}.beats", g, f"{p} 一年後贏過同期大盤（報酬指數）的比例", x["beats"], DOUBLING_TOL, "share")]
    return s


SPECS = _specs()


# --- compute -----------------------------------------------------------------------------

def full_index(db_path: Path, asof: str) -> pd.Series:
    """The total-return index from its first row (2005-01-03) up to `asof`."""
    ix = panel.load_index(db_path, asof)
    if config.TR_INDEX not in ix:
        return pd.Series([], dtype=float)
    return ix[config.TR_INDEX].dropna()


def _year_return(a: pd.Series, y: int) -> float:
    a = a.dropna()
    last = lambda yr: a[(a.index >= f"{yr}-01-01") & (a.index <= f"{yr}-12-31")].iloc[-1]
    return float(last(y) / last(y - 1) - 1)


def collect(P: panel.Panel, tr_full: pd.Series) -> dict:
    """Run every reproduced study on P; flat {spec key: value}."""
    r = {"shape.dates": len(P.dates), "shape.codes": len(P.codes)}
    for y in T.YEAR_0050:
        r[f"year_0050.{y}"] = _year_return(P.adj[config.CORE_ETF], y)

    h1 = {k: events.h1(P, SAMPLES[k]) for k in SAMPLES}
    h2d, ref = events.h2(P, config.DESIGN)
    h2 = {"design": h2d, "holdout": events.h2(P, config.HOLDOUT, ref)[0]}
    h3 = {k: events.h3(P, SAMPLES[k]) for k in SAMPLES}
    for k in SAMPLES:
        r.update({f"h1.{k}.months": h1[k]["months"], f"h1.{k}.diff": h1[k]["ex60"]["diff"], f"h1.{k}.t": h1[k]["ex60"]["t"],
                  f"h2.{k}.n_events": h2[k]["n_events"], f"h2.{k}.ex60": h2[k]["ex60"]["diff"],
                  f"h2.{k}.crash_m1": h2[k]["crash30"]["m1"], f"h2.{k}.crash_m0": h2[k]["crash30"]["m0"],
                  f"h2.{k}.crash_all": h2[k]["all_events_crash_rate"],
                  f"h3.{k}.n_events": h3[k]["n_events"], f"h3.{k}.n_classified": h3[k]["n_classified"],
                  f"h3.{k}.ex60": h3[k]["ex60"]["diff"], f"h3.{k}.ex120": h3[k]["ex120"]["diff"]})
    r["h.verdict.H1"] = stats.verdict(h1["design"]["ex60"], h1["holdout"]["ex60"], +1)[0]
    r["h.verdict.H2"] = stats.verdict(h2["design"]["ex60"], h2["holdout"]["ex60"], -1)[0]
    r["h.verdict.H3"] = stats.verdict(h3["design"]["ex60"], h3["holdout"]["ex60"], +1)[0]
    del h1, h2, h3, ref

    for k in SAMPLES:
        x = rebound.run(P, SAMPLES[k])
        r.update({f"rebound.{k}.n_days": x["n_days"], f"rebound.{k}.false_start": x["false_start_share"],
                  f"rebound.{k}.diff": x["limit_up"]["diff"], f"rebound.{k}.t": x["limit_up"]["t"]})
    days = shock.table(P.idx[config.TR_INDEX]).rebound_day
    r["rebound.last_day"] = days[days].index[-1]

    S = swing.summary(swing.trades(P))
    for k in SAMPLES:
        x = S[k]
        r.update({f"swing.{k}.n": x["n"], f"swing.{k}.w1": x["W1_hold_minus_mkt"]["mean"],
                  f"swing.{k}.beats": x["share_hold_beats_mkt"], f"swing.{k}.w2": x["W2_revhigh_vs_not"]["diff"]})
        for m in ("R_hold", "R_mkt", "D_hold", "D_mkt"):
            r[f"swing.{k}.{m}"] = x["mean"][m]
        for v in RULE_NAMES:
            r[f"swing.{k}.{v}.dR"] = x["exits"][v]["dR_vs_hold"]["mean"]
            r[f"swing.{k}.{v}.reduction"] = x["exits"][v]["D_reduction"]
    r.update({"swing.verdict.W1": S["W1_verdict"], "swing.verdict.W2": S["W2_verdict"],
              "swing.verdict.W3_selected": RULE_NAMES.get(S["W3_selected"], str(S["W3_selected"])),
              "swing.verdict.W3": S["W3_verdict"]})

    for prefix, tr in (("shock", tr_full), ("shock2006", P.idx[config.TR_INDEX])):
        t = descriptive.shock_lengths(tr)
        r.update({f"{prefix}.n": len(t), f"{prefix}.median_days_to_low": float(t.days_to_low.median()),
                  f"{prefix}.share_higher_60": float(t.higher_60.mean()),
                  f"{prefix}.n_above200": int(t.above200.sum()), f"{prefix}.n_below200": int((~t.above200).sum())})
    d = descriptive.doubling(P)
    for p in T.DOUBLING:
        r[f"doubling.{p}.doubled"] = float(d.loc[p, "doubled"])
        r[f"doubling.{p}.beats"] = float(d.loc[p, "beats"])
    return r


# --- compare and write -------------------------------------------------------------------

def _plain(v):
    if v is None:
        return None
    if isinstance(v, str):
        return v
    v = float(v)
    return int(v) if v.is_integer() and abs(v) < 1e15 else v


def _matches(spec: Spec, now) -> bool:
    if now is None:
        return False
    if spec.kind == "text":
        return now == spec.target
    if isinstance(now, float) and not math.isfinite(now):
        return False
    if spec.tol == 0:
        return now == spec.target
    return abs(now - spec.target) <= spec.tol + 1e-12


def compare(results: dict) -> list:
    """One row per spec: key, group, label, kind, spike (target), now, ok."""
    rows = []
    for s in SPECS:
        now = _plain(results.get(s.key))
        rows.append(dict(key=s.key, group=s.group, label=s.label, kind=s.kind, spike=_plain(s.target), now=now,
                         ok=_matches(s, now)))
    return rows


def _fmt(kind: str, v) -> str:
    if v is None:
        return "（沒有算出）"
    if kind == "text":
        return str(v)
    if kind == "pct":
        return f"{v * 100:+.2f}%"
    if kind == "share":
        return f"{v * 100:.1f}%"
    if kind == "t":
        return f"{v:.2f}"
    return f"{v:,}" if isinstance(v, int) else f"{v:g}"


NOT_REPRODUCED = ("假設三之二（全市場融資急減）、假設四（季底投信買、外資賣）、假設五（常漲停）、"
                  "大漲大跌日的餘波、新聞")


def render(rows: list, asof: str) -> str:
    n_bad = sum(not r["ok"] for r in rows)
    verdict = f"{len(rows)} 項全部相符。" if not n_bad else f"{len(rows)} 項裡有 {n_bad} 項不符，見表中標「不符」的列。"
    out = [
        "# 重現結果：新的研究程式重算試作的數字",
        "",
        f"由 `python -m twsig reproduce` 產生，資料截止日 {asof}（同樣的資料重跑，這份報告的內容完全相同）。"
        "這是研究用的檢查，確認新寫的程式算得出和試作階段（`spike/`）一樣的數字，不是投資建議，也不是交易規則。",
        "",
        f"**不重現的項目：** {NOT_REPRODUCED}。這幾項工具不採用，所以這次不重算；原始程式與結果見 `spike/`。",
        "",
        "## 結論",
        "",
        verdict,
        "",
        "## 怎麼比",
        "",
        f"- 資料：上市股票資料 `data/tw.db`，只用到 {asof} 為止的資料，和試作時一樣。",
        "- 兩段期間：2007–2018 年是先看的那一段，2019–2026 年是之後才看的那一段。",
        "- 「報酬差距」是兩組股票之後報酬的平均差。每一項的括號寫著它和什麼比："
        "「每檔先減去同期全部股票的平均」是每檔股票的報酬先扣掉當時範圍內所有股票的平均報酬；"
        "「同期大盤（報酬指數）」是證交所的發行量加權股價報酬指數（含息），同一段期間的漲跌；"
        "「和抱滿比」是同一筆交易換一種賣法，和一路抱滿一年相比。",
        "- 波段的三種賣法：「回落 15% 賣出」「回落 25% 賣出」是跟著股價往上移的賣出線，"
        "收盤從買進後最高的收盤回落 15%（或 25%）就在下一個開盤賣出，不是賺到 15% 就賣；"
        "「跌破季線」是收盤低於 60 日均線就賣出。賣出後的錢放進大盤指數，放到滿一年。",
        "- 「t 值」表示差距有多確定：絕對值 2 以上，通常就不太可能只是碰巧。",
        "- 「是否相符」：數量和判定要完全一樣；報酬和比例的差距要在 0.01 個百分點以內"
        "（t 值 0.01 以內；急跌與翻倍兩項描述統計，試作時只記到小數點後兩、三位，所以容許 1 個與 0.5 個百分點）。"
        "表中兩邊各自四捨五入，所以相符的項目偶爾會在最後一位差 1。",
        "",
        "## 總表",
    ]
    group = None
    for r in rows:
        if r["group"] != group:
            group = r["group"]
            out += ["", f"### {group}", "", "| 項目 | 試作數字 | 這次數字 | 是否相符 |", "|---|---|---|---|"]
        out.append(f"| {r['label']} | {_fmt(r['kind'], r['spike'])} | {_fmt(r['kind'], r['now'])} | "
                   f"{'相符' if r['ok'] else '**不符**'} |")
    out += ["", "## 說明", "",
            "- 判定「通過／不通過」用的是事前登記的標準（`registrations/` 裡的假設清單），這次只是重算，標準沒有改。",
            "- 大盤急跌的次數有兩種算法：指數從 2005-01-03 算起（設計文件第四節用的數字），"
            "和從 2006 年起算（股價資料的第一天）。差別的原因記在 `docs/reproduction-notes.md`。",
            "- 0050 2019 年的含息報酬，在 `reports/資料驗收.md` 標「否」、這裡標「相符」，兩者不矛盾："
            "資料驗收拿它和元大投信公布的年度報酬（用基金淨值算）比，差距超過 0.5 個百分點的門檻；"
            "這裡拿它和試作時用同一份收盤價資料算出的數字比，算法相同，所以相符。", ""]
    return "\n".join(out)


def write(rows: list, asof: str, report_path: Path, json_path: Path) -> None:
    report_path, json_path = Path(report_path), Path(json_path)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(render(rows, asof), encoding="utf-8")
    data = {"asof": asof, "generated": datetime.date.today().isoformat(),
            "all_match": all(r["ok"] for r in rows), "items": rows}
    json_path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def run(db_path: Path, report_path: Path, json_path: Path, asof: str = config.SPIKE_ASOF) -> Path:
    """Load the listed panel once as of `asof`, rerun the studies, write both outputs."""
    P = panel.load_panel(db_path, asof=asof)
    rows = compare(collect(P, full_index(db_path, asof)))
    write(rows, asof, report_path, json_path)
    return report_path
