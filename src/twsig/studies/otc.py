"""The one-shot OTC verification (design 八.4 questions 5 and 6; registrations/上櫃檢驗登記.md).

Four checks reuse the listed-market studies unchanged, with OTC stocks: (a) revenue `events.h1`,
(b) limit-up on rebound days `rebound.run` (rebound days from the listed total-return index),
(c) the exit rule selected by question 1, trade by trade `swing.trades`, (d) margin washout
`events.h3`. Each study decides which events lie inside a period as it always does. The OTC panel
is masked with `mask_suspects` before every check. Two functions read databases: `verify`, which
goes through `panel.load_panel` and therefore stays locked until the registration exists, and
`preflight`, which reads dates, codes, the listed index and the meta table only (never a price).
"""
from __future__ import annotations

import dataclasses
import json
import math
import sqlite3
from pathlib import Path

import numpy as np

from twsig import config, db
from twsig.panel import Panel, load_panel
from twsig.studies import events, rebound, swing

# Price-limit violations whose cause was not found (reports/資料驗收.md, 上櫃 section 三)
SUSPECT = (("2007-07-16", "5491"), ("2007-07-30", "3086"), ("2007-08-08", "8121"))
SUSPECT_DAYS = 251        # out of the universe for 251 trading days from the suspect date inclusive
START = "2008-01-01"      # 2007 is warm-up only
OTC_FIRST = "2007-01-02"  # first day of OTC prices (reports/資料驗收.md)
INDEX_DOWNLOADABLE = "2009-01-05"   # first listed total-return index day the update can fetch (earlier: seed)
EXPECTED_RULE = "MA60"    # question 1's selection, named in the registration
PART1_END, PART2_START = "2018-12-31", "2019-01-01"
WHOLE = "whole"
TH = {"rev_min": 0.0124, "lu_min": 0.0051, "exit_gap": -0.015, "exit_reduction": 0.30,
      "wash_min": 0.00585, "t_min": 2.0}
RESULT_JSON = config.REPORTS / "回測結果.json"
# The one-shot verification has been run: the committed reports/上櫃檢驗結果.json (sha256 of its bytes) and the
# commit it was computed at. While REGISTERED_RESULT_SHA256 is set, `verify` and `run` refuse, and the
# `otc-verify` command only re-renders a result file with exactly these bytes. Only tests set it to None.
REGISTERED_RESULT_SHA256 = "868036a203fe1caa20cd82f2a95283e9fcc9c894aae879fed6941e2aa120a92b"
REGISTERED_RESULT_COMMIT = "1c6964b0408ba82c963e8155c30b41f087226249"
USED = ("the one-shot OTC verification has been used (reports/上櫃檢驗結果.json, computed at commit "
        "{c}); it is never computed again; if the result file is missing, restore it from git")


class Refused(ValueError):
    """The OTC run's own refusals (guards, rule and database checks, the report's consistency checks). Their
    messages hold dates, counts, codes and names only, so the command may print them."""


def refuse_if_used() -> None:
    """Refuse (Refused) once the one-shot verification has been used (REGISTERED_RESULT_SHA256 set)."""
    if REGISTERED_RESULT_SHA256 is not None:
        raise Refused(USED.format(c=REGISTERED_RESULT_COMMIT))


def suspect_windows(P: Panel) -> list[dict]:
    """For each suspect pair whose code is in P: the masked dates and how many universe-days go."""
    out = []
    for date, code in SUSPECT:
        if code not in P.codes:
            continue
        i0 = int(P.dates.searchsorted(date, side="left"))
        i1 = min(i0 + SUSPECT_DAYS, len(P.dates))
        if i0 >= i1:
            continue
        out.append(dict(date=date, code=code, first=P.dates[i0], last=P.dates[i1 - 1],
                        universe_days_removed=int(P.univ[code].iloc[i0:i1].sum())))
    return out


def mask_suspects(P: Panel) -> Panel:
    """A new Panel whose universe drops each suspect code for SUSPECT_DAYS trading days from its
    suspect date and `suspects_masked` set; every other field is P's own. Codes not in P change
    nothing. Needs no prices."""
    univ = P.univ.copy()
    for w in suspect_windows(P):
        univ.loc[w["first"]:w["last"], w["code"]] = False
    return dataclasses.replace(P, univ=univ, suspects_masked=True)


def _num(x):
    """Plain JSON value: numpy scalars to Python, NaN to None; dicts and lists recursively."""
    if isinstance(x, dict):
        return {k: _num(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_num(v) for v in x]
    if isinstance(x, (bool, np.bool_)):
        return bool(x)
    if isinstance(x, (int, np.integer)):
        return int(x)
    if isinstance(x, (float, np.floating)):
        return None if math.isnan(x) else float(x)
    return x


def _diff(cd: dict) -> dict:
    return {k: cd[k] for k in ("diff", "t", "n1", "n0", "clusters")}


def check_revenue(P: Panel, period: tuple[str, str]) -> dict:
    """(a) Top minus bottom fifth of revenue / prior-12-month max, 60-day excess (events.h1)."""
    r = events.h1(P, period)
    o = {"period": list(period), **_diff(r["ex60"]), "months": r["months"],
         "thresholds": {"diff_min": TH["rev_min"], "t_min": TH["t_min"]}}
    o["passed"] = bool(o["diff"] > 0 and o["t"] >= TH["t_min"] and o["diff"] >= TH["rev_min"])
    return o


def check_limit_up(P_index: Panel, P_stock: Panel, period: tuple[str, str]) -> dict:
    """(b) Rebound days from P_index's total-return index; limit-up close minus the rest of
    P_stock's universe, 5-day excess (rebound.run)."""
    r = rebound.run(P_index, period, stock_panel=P_stock)
    o = {"period": list(period), "n_days": r["n_days"], "n_days_used": r["n_days_used"], **_diff(r["limit_up"]),
         "thresholds": {"diff_min": TH["lu_min"], "t_min": TH["t_min"]}}
    o["passed"] = bool(o["diff"] > 0 and o["t"] >= TH["t_min"] and o["diff"] >= TH["lu_min"])
    return o


def check_exit(P: Panel, rule: str, period: tuple[str, str]) -> dict:
    """(c) Swing trades inside `period` with P's own total-return index (swing.trades); for `rule`,
    mean (return under the rule - return of holding) and the mean drawdown reduction
    (swing._sample_summary's dR_vs_hold and D_reduction)."""
    if rule not in swing.RULES:
        raise Refused(f"exit rule {rule!r} is not one of {swing.RULES}")
    S = swing._sample_summary(swing.trades(P, samples={"otc": period}))
    e = S["exits"][rule]
    o = {"period": list(period), "rule": rule, "n": S["n"], "stocks": S["stocks"],
         "gap": e["dR_vs_hold"]["mean"], "gap_t": e["dR_vs_hold"]["t"], "gap_clusters": e["dR_vs_hold"]["clusters"],
         "D_hold": S["mean"]["D_hold"], "D_rule": e["D"], "reduction": e["D_reduction"],
         "thresholds": {"gap_min": TH["exit_gap"], "reduction_min": TH["exit_reduction"]}}
    o["passed"] = bool(o["gap"] >= TH["exit_gap"] and o["reduction"] >= TH["exit_reduction"])
    return o


def check_washout(P: Panel, periods: dict, require_parts: bool = False) -> dict:
    """(d) Washed-out minus rebuilt margin, 60-day excess (events.h3). `periods` holds WHOLE, the
    period judged on diff and t, and the parts, each of which needs a positive diff. Each period is
    computed on its own (h3's window rule per period). With `require_parts` (as `run` calls it) at
    least one part is needed."""
    if WHOLE not in periods:
        raise Refused(f"periods needs the key {WHOLE!r}")
    if require_parts and len(periods) < 2:
        raise Refused("the washout check needs at least one sub-period besides the whole period")
    per = {}
    for name, p in periods.items():
        r = events.h3(P, p)
        per[name] = {"period": list(p), "n_events": r["n_events"], "n_classified": r["n_classified"],
                     **_diff(r["ex60"])}
    w = per[WHOLE]
    o = {**{k: w[k] for k in ("diff", "t", "n1", "n0", "clusters", "n_events", "n_classified")},
         "periods": per, "thresholds": {"diff_above": TH["wash_min"], "t_min": TH["t_min"], "parts_above": 0.0}}
    parts_ok = all(v["diff"] > 0 for k, v in per.items() if k != WHOLE)
    o["passed"] = bool(w["diff"] > 0 and w["t"] >= TH["t_min"] and w["diff"] > TH["wash_min"] and parts_ok)
    return o


def levels(results: dict) -> dict:
    """Evidence levels from the four verdicts (design 八.4 questions 5 and 6)."""
    o = {k: "通過" if results[k]["passed"] else "參考" for k in ("revenue", "limit_up", "exit")}
    o["washout"] = "通過（上櫃）" if results["washout"]["passed"] else "不採用"
    return o


def _last(P: Panel) -> str | None:
    return P.dates[-1] if len(P.dates) else None


def _guard(P_twse: Panel, P_otc: Panel, rule: str, asof: str) -> None:
    """Refuse, before anything is computed, data that do not end on the cut-off or do not line up.
    Uses dates and the listed index only."""
    if rule not in swing.RULES:
        raise Refused(f"exit rule {rule!r} is not one of {swing.RULES}")
    if P_otc.suspects_masked:
        raise Refused("the OTC panel is already masked; run masks it itself (pass the unmasked panel)")
    for name, P in (("OTC", P_otc), ("listed", P_twse)):
        if P.provisional:
            raise Refused(f"the {name} panel was loaded past its complete_through (provisional)")
        if P.complete_through is None:
            raise Refused(f"the {name} database has no complete_through")
        if _last(P) != asof:
            raise Refused(f"the {name} panel ends on {_last(P)}, not on the cut-off {asof}")
    d = P_otc.dates[P_otc.dates >= OTC_FIRST]
    missing = d.difference(P_twse.dates)
    if len(missing):
        raise Refused(f"{len(missing)} OTC trading days are not listed trading days, first {missing[0]}")
    if config.TR_INDEX not in P_otc.idx.columns:
        raise Refused(f"the OTC panel has no {config.TR_INDEX}")
    ix = P_otc.idx[config.TR_INDEX].reindex(d).astype(float).values
    bad = d[~np.isfinite(ix)]
    if len(bad):
        raise Refused(f"the total-return index has no value on {len(bad)} OTC trading days, first {bad[0]}")


def _data(P: Panel, period: tuple[str, str]) -> dict:
    n = int(((P.dates >= period[0]) & (P.dates <= period[1])).sum())
    return {"last_date": _last(P), "complete_through": P.complete_through, "days_in_period": n}


def run(P_twse: Panel, P_otc: Panel, rule: str, asof: str) -> dict:
    """All four checks for 2008-01-01..asof (the OTC cut-off date). P_otc must be the unmasked OTC
    panel: run masks it itself (and refuses a panel that is already masked, so the mask record never
    reads 0). P_twse supplies the rebound days. Both panels must end on `asof`, not be provisional,
    every OTC day must be a listed day and the index must have a value on every OTC day; otherwise
    otc.Refused (a ValueError) before anything is computed. Returns a JSON-ready dict. Refuses always once
    the one-shot verification has been used (REGISTERED_RESULT_SHA256)."""
    refuse_if_used()
    _guard(P_twse, P_otc, rule, asof)
    period = (START, asof)
    masked = suspect_windows(P_otc)
    M = mask_suspects(P_otc)
    checks = {
        "revenue": check_revenue(M, period),
        "limit_up": check_limit_up(P_twse, M, period),
        "exit": check_exit(M, rule, period),
        "washout": check_washout(M, {WHOLE: period, "2008-2018": (START, PART1_END), "2019-": (PART2_START, asof)},
                                 require_parts=True),
    }
    return _num({"asof": asof, "period": list(period), "rule": rule, "thresholds": TH,
                 "data": {"otc": _data(P_otc, period), "listed": _data(P_twse, period)},
                 "checks": checks, "levels": levels(checks), "masked": masked})


def selected_rule(path: Path = RESULT_JSON) -> str:
    """The exit rule question 1 selected (reports/回測結果.json, q1.selected)."""
    rule = json.loads(Path(path).read_text(encoding="utf-8"))["q1"]["selected"]
    if rule not in swing.RULES:
        raise Refused(f"question 1 selected {rule!r}, which has no trade-by-trade rule in {swing.RULES}")
    return rule


def verify(asof: str, twse_db: Path | None = None, tpex_db: Path | None = None,
           expected_rule: str = EXPECTED_RULE, result_path: Path = RESULT_JSON) -> dict:
    """The one-shot run. Checks that question 1's selection equals `expected_rule` (the rule named
    in the registration), then loads both panels through load_panel (the OTC one first, so a closed
    firewall raises OtcLocked before anything else is read) and runs the four checks. The OTC
    panel's index is read from config.TWSE_DB inside load_panel, so `twse_db` must be that file. Refuses
    before reading anything once the one-shot verification has been used (REGISTERED_RESULT_SHA256)."""
    refuse_if_used()
    if twse_db is not None and Path(twse_db).resolve() != Path(config.TWSE_DB).resolve():
        raise Refused(f"twse_db must be config.TWSE_DB ({config.TWSE_DB}): the OTC panel's index comes from it")
    rule = selected_rule(result_path)
    if rule != expected_rule:
        raise Refused(f"question 1 selected {rule!r}, the registration names {expected_rule!r}")
    P_otc = load_panel(config.TPEX_DB if tpex_db is None else tpex_db, asof=asof)
    P_twse = load_panel(config.TWSE_DB, asof=asof)
    return run(P_twse, P_otc, rule, asof)


# --- date-only preflight ---------------------------------------------------------------------

def _connect(path) -> sqlite3.Connection:
    return sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True, timeout=60)


def _dates(con, sql: str, args=()) -> list:
    return [r[0] for r in con.execute(sql, args).fetchall()]


def _span(days: list) -> dict:
    return {"count": len(days), "first": days[0] if days else None, "last": days[-1] if days else None}


def preflight(twse_db: Path | None = None, tpex_db: Path | None = None, result_path: Path = RESULT_JSON) -> dict:
    """Dates and counts only, from plain read-only SQL (no price column of `px` is read): the
    proposed cut-off C (the OTC complete_through), whether the listed data reach C, the OTC days,
    listed days and listed total-return index days from OTC_FIRST to C, their differences, OTC days
    per year, the suspect codes and q1.selected. `ok` is False when any problem is listed."""
    tw, tp = _connect(config.TWSE_DB if twse_db is None else twse_db), _connect(config.TPEX_DB if tpex_db is None else tpex_db)
    try:
        problems = []
        markets = {"listed": db.market(tw), "otc": db.market(tp)}
        if markets != {"listed": "twse", "otc": "tpex"}:
            problems.append(f"database market tags are {markets}, expected twse and tpex")
        ct = {"listed": db.complete_through(tw), "otc": db.complete_through(tp)}
        C = ct["otc"]
        out = {"markets": markets, "complete_through": ct, "cutoff": C}
        if C is None:
            problems.append("the OTC database has no complete_through")
            return {"ok": False, "problems": problems, **out}
        out["listed_reaches_cutoff"] = ct["listed"] is not None and ct["listed"] >= C
        if not out["listed_reaches_cutoff"]:
            problems.append(f"the listed data are complete through {ct['listed']}, before the cut-off {C}")
        rng = (OTC_FIRST, C)
        otc_days = _dates(tp, "SELECT DISTINCT date FROM px WHERE date>=? AND date<=? ORDER BY date", rng)
        tw_days = _dates(tw, "SELECT DISTINCT date FROM px WHERE date>=? AND date<=? ORDER BY date", rng)
        ix_days = _dates(tw, "SELECT date FROM idx WHERE name=? AND close IS NOT NULL AND date>=? AND date<=? "
                             "ORDER BY date", (config.TR_INDEX, *rng))
        so, st, si = set(otc_days), set(tw_days), set(ix_days)
        out.update(from_date=OTC_FIRST, otc_days=_span(otc_days), listed_days=_span(tw_days), index_days=_span(ix_days),
                   otc_days_without_index=sorted(so - si), otc_days_not_listed=sorted(so - st),
                   listed_days_not_otc=sorted(st - so),
                   listed_days_without_index=sorted(d for d in st - si if d >= INDEX_DOWNLOADABLE),
                   listed_days_without_index_from=INDEX_DOWNLOADABLE)
        if out["otc_days_without_index"]:
            problems.append(f"{len(out['otc_days_without_index'])} OTC trading days have no index value")
        if out["listed_days_without_index"]:
            problems.append(f"{len(out['listed_days_without_index'])} listed trading days from {INDEX_DOWNLOADABLE} "
                            "have no index value")
        if out["otc_days_not_listed"]:
            problems.append(f"{len(out['otc_days_not_listed'])} OTC trading days are not listed trading days")
        years = {}
        for d in otc_days:
            years[d[:4]] = years.get(d[:4], 0) + 1
        out["otc_days_per_year"] = years
        out["suspects"] = []
        for date, code in SUSPECT:
            present = tp.execute("SELECT 1 FROM px WHERE code=? LIMIT 1", (code,)).fetchone() is not None
            n = sum(1 for d in otc_days if d >= date)
            out["suspects"].append({"date": date, "code": code, "in_otc_px": present,
                                    "otc_days_from_date_to_cutoff": n})
            if not present:
                problems.append(f"suspect code {code} does not appear in the OTC prices")
        q1 = json.loads(Path(result_path).read_text(encoding="utf-8"))["q1"]["selected"]
        out["q1_selected"] = q1
        if q1 != EXPECTED_RULE:
            problems.append(f"question 1 selected {q1!r}, the registration names {EXPECTED_RULE!r}")
        return {"ok": not problems, "problems": problems, **out}
    finally:
        tw.close()
        tp.close()
