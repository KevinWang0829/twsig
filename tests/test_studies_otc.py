"""OTC one-shot checks (design 八.4 questions 5 and 6): suspect masks, verdicts on canned numbers,
the firewall, and the rehearsal on the listed market, where the answers are known.

Nothing here reads data/tpex.db: OTC panels in these tests are synthetic databases.
"""
import json

import numpy as np
import pandas as pd
import pytest
import targets
from helpers import bars, bdays, cached_panel, make_db

from twsig import config, panel
from twsig.panel import load_panel
from twsig.studies import events, otc, rebound, swing

NAN = float("nan")
REGISTERED = (otc.REGISTERED_RESULT_SHA256, otc.REGISTERED_RESULT_COMMIT)     # read before any fixture runs


@pytest.fixture(autouse=True)
def compute_path_reachable(monkeypatch):
    """The compute path is reachable only with the registered result's hash unset (tests only)."""
    monkeypatch.setattr(otc, "REGISTERED_RESULT_SHA256", None)


def test_the_registered_result_is_recorded_and_its_file_matches():
    import hashlib
    assert REGISTERED[0] is not None and len(REGISTERED[0]) == 64
    path = config.REPORTS / "上櫃檢驗結果.json"
    if path.exists():
        raw = path.read_bytes()
        assert hashlib.sha256(raw).hexdigest() == REGISTERED[0]
        assert json.loads(raw)["commit"] == REGISTERED[1]


@pytest.mark.parametrize("call", ["verify", "run"])
def test_verify_and_run_refuse_once_the_verification_was_used(monkeypatch, call):
    monkeypatch.setattr(otc, "REGISTERED_RESULT_SHA256", "ab" * 32)
    monkeypatch.setattr(otc, "load_panel", lambda *a, **k: pytest.fail("nothing may be loaded"))
    monkeypatch.setattr(otc, "_guard", lambda *a, **k: pytest.fail("nothing may be checked"))
    with pytest.raises(otc.Refused, match="has been used.*restore it from git"):
        if call == "verify":
            otc.verify("2026-11-26", tpex_db="tp")
        else:
            otc.run(None, None, "MA60", "2026-11-26")


# --- suspect rows ---------------------------------------------------------------------------

def _mask_panel(tmp_path, start="2007-06-01", n=320, codes=("5491", "1101"), name=None, idx_dates=None):
    dates = bdays(start, n)
    rows = []
    for c in codes:
        rows += bars(c, dates, [20.0] * n)
    idx = [(d, config.TR_INDEX, 100.0) for d in (dates if idx_dates is None else idx_dates)]
    path = make_db(tmp_path, px=rows, idx=idx, name=name)
    _meta(path, dates[-1])
    return load_panel(path), dates


def _meta(path, complete):
    import sqlite3
    con = sqlite3.connect(path)
    con.execute("INSERT INTO meta VALUES('complete_through', ?)", (complete,))
    con.commit()
    con.close()


def test_mask_suspects_drops_code_for_251_days_only(tmp_path, monkeypatch):
    monkeypatch.setattr(otc, "SUSPECT", (("2007-07-16", "5491"),))
    P, dates = _mask_panel(tmp_path)
    i0 = dates.index("2007-07-16")
    assert P.univ["5491"].iloc[i0 - 1:i0 + 252].all()           # in the universe all around before masking
    M = otc.mask_suspects(P)
    u = M.univ["5491"].values
    assert u[i0 - 1] and not u[i0:i0 + otc.SUSPECT_DAYS].any() and u[i0 + otc.SUSPECT_DAYS]
    assert otc.SUSPECT_DAYS == 251
    # only univ changes, only for that code; the input panel is untouched
    pd.testing.assert_series_equal(M.univ["1101"], P.univ["1101"])
    assert P.univ["5491"].iloc[i0:i0 + 251].all()
    assert M.adj is P.adj and M.close is P.close and M.dates is P.dates
    assert M.suspects_masked is True and P.suspects_masked is False
    w = otc.suspect_windows(P)
    assert w == [dict(date="2007-07-16", code="5491", first=dates[i0], last=dates[i0 + 250],
                      universe_days_removed=251)]


def test_mask_window_starts_on_the_next_trading_day_and_stops_at_the_panel_end(tmp_path, monkeypatch):
    P, dates = _mask_panel(tmp_path, n=200)
    monkeypatch.setattr(otc, "SUSPECT", (("2007-07-15", "5491"),))   # a Sunday
    i0 = dates.index("2007-07-16")
    u = otc.mask_suspects(P).univ["5491"].values
    assert u[i0 - 1] and not u[i0:].any()                             # fewer than 251 days left
    w = otc.suspect_windows(P)[0]
    assert (w["first"], w["last"], w["universe_days_removed"]) == (dates[i0], dates[-1], len(dates) - i0)


def test_mask_counts_only_days_that_were_in_the_universe(tmp_path, monkeypatch):
    P, dates = _mask_panel(tmp_path, start="2007-07-09")             # 5491 needs 15 days before it is in
    monkeypatch.setattr(otc, "SUSPECT", (("2007-07-16", "5491"),))
    w = otc.suspect_windows(P)[0]
    i0 = dates.index("2007-07-16")
    assert w["universe_days_removed"] == int(P.univ["5491"].iloc[i0:i0 + 251].sum()) < 251


def test_mask_ignores_codes_absent_from_the_panel(tmp_path):
    P, _ = _mask_panel(tmp_path, codes=("1101", "1102"))
    M = otc.mask_suspects(P)
    pd.testing.assert_frame_equal(M.univ, P.univ)
    assert otc.suspect_windows(P) == []


def test_suspect_rows_are_the_three_unexplained_records():
    assert otc.SUSPECT == (("2007-07-16", "5491"), ("2007-07-30", "3086"), ("2007-08-08", "8121"))


# --- verdicts on canned study output -----------------------------------------------------------

def cd(diff, t, n1=100, n0=100, clusters=50):
    return dict(diff=diff, t=t, n1=n1, n0=n0, m1=NAN, m0=NAN, clusters=clusters)


PERIOD = ("2008-01-01", "2026-11-26")


def test_revenue_thresholds(monkeypatch):
    seen = []

    def fake(diff, t):
        def h1(P, sample):
            seen.append(sample)
            return {"ex60": cd(diff, t), "months": 50}
        monkeypatch.setattr(events, "h1", h1)
        return otc.check_revenue("P", PERIOD)

    assert fake(0.0124, 2.0)["passed"] is True
    assert seen[-1] == PERIOD
    assert fake(0.0123999, 5.0)["passed"] is False
    assert fake(0.05, 1.9999)["passed"] is False
    assert fake(NAN, NAN)["passed"] is False
    r = fake(0.02, 3.0)
    assert (r["diff"], r["t"], r["n1"], r["n0"], r["clusters"], r["months"]) == (0.02, 3.0, 100, 100, 50, 50)
    assert r["thresholds"] == {"diff_min": 0.0124, "t_min": 2.0}


def test_limit_up_thresholds(monkeypatch):
    seen = []

    def fake(diff, t):
        def run(P, sample, stock_panel=None):
            seen.append((P, sample, stock_panel))
            return {"n_days": 30, "n_days_used": 29, "false_start_share": 0.5, "limit_up": cd(diff, t)}
        monkeypatch.setattr(rebound, "run", run)
        return otc.check_limit_up("PI", "PS", PERIOD)

    assert fake(0.0051, 2.0)["passed"] is True
    assert seen[-1] == ("PI", PERIOD, "PS")
    assert fake(0.0050999, 9.0)["passed"] is False
    assert fake(0.02, 1.99)["passed"] is False
    assert fake(NAN, NAN)["passed"] is False
    r = fake(0.02, 3.0)
    assert (r["n_days"], r["n_days_used"]) == (30, 29)


def _summary(gap, red):
    ex = {v: dict(dR_vs_hold=dict(mean=-0.5, t=NAN, n=10, clusters=3), D=-0.1, D_reduction=0.0) for v in swing.RULES}
    ex["MA60"] = dict(dR_vs_hold=dict(mean=gap, t=1.0, n=10, clusters=3), D=-0.2, D_reduction=red)
    return {"n": 10, "stocks": 7, "mean": {"D_hold": -0.3}, "exits": ex}


def test_exit_thresholds(monkeypatch):
    seen = []

    def fake(gap, red, rule="MA60"):
        def trades(P, index=None, samples=None):
            seen.append((P, index, samples))
            return pd.DataFrame({"x": [1]})
        monkeypatch.setattr(swing, "trades", trades)
        monkeypatch.setattr(swing, "_sample_summary", lambda T: _summary(gap, red))
        return otc.check_exit("P", rule, PERIOD)

    assert fake(-0.015, 0.30)["passed"] is True
    assert seen[-1] == ("P", None, {"otc": PERIOD})          # the panel's own total-return index
    assert fake(-0.0150001, 0.9)["passed"] is False
    assert fake(0.05, 0.2999999)["passed"] is False
    assert fake(NAN, NAN)["passed"] is False
    assert fake(0.05, 0.9, rule="T15")["passed"] is False      # the numbers of the rule asked for
    r = fake(0.01, 0.4)
    assert (r["rule"], r["n"], r["gap"], r["reduction"], r["D_rule"], r["D_hold"]) == ("MA60", 10, 0.01, 0.4, -0.2, -0.3)
    assert r["thresholds"] == {"gap_min": -0.015, "reduction_min": 0.30}
    with pytest.raises(otc.Refused, match="SPLIT"):
        otc.check_exit("P", "SPLIT", PERIOD)


def test_washout_thresholds(monkeypatch):
    periods = {"whole": PERIOD, "2008-2018": ("2008-01-01", "2018-12-31"), "2019-": ("2019-01-01", PERIOD[1])}

    def fake(whole, sub1=0.01, sub2=0.01):
        vals = {PERIOD: whole, periods["2008-2018"]: (sub1, 3.0), periods["2019-"]: (sub2, 3.0)}

        def h3(P, sample):
            d, t = vals[sample]
            return {"n_events": 500, "n_classified": 150, "ex60": cd(d, t), "ex120": cd(NAN, NAN)}
        monkeypatch.setattr(events, "h3", h3)
        return otc.check_washout("P", periods)

    assert fake((0.0058501, 2.0))["passed"] is True
    assert fake((0.00585, 9.0))["passed"] is False            # strictly more than the round-trip cost
    assert fake((0.02, 1.999))["passed"] is False
    assert fake((0.02, 3.0), sub1=0.0)["passed"] is False      # each part must be positive
    assert fake((0.02, 3.0), sub2=-0.001)["passed"] is False
    assert fake((0.02, 3.0), sub2=NAN)["passed"] is False
    assert fake((NAN, NAN))["passed"] is False
    r = fake((0.02, 3.0))
    assert set(r["periods"]) == set(periods)
    assert (r["diff"], r["t"], r["n_events"], r["n_classified"]) == (0.02, 3.0, 500, 150)
    assert r["periods"]["2019-"]["diff"] == 0.01 and r["periods"]["2019-"]["period"] == list(periods["2019-"])
    assert r["thresholds"] == {"diff_above": 0.00585, "t_min": 2.0, "parts_above": 0.0}
    with pytest.raises(otc.Refused, match="whole"):
        otc.check_washout("P", {"a": PERIOD})
    with pytest.raises(otc.Refused, match="sub-period"):
        otc.check_washout("P", {"whole": PERIOD}, require_parts=True)
    assert fake((0.02, 3.0))["passed"] is True


def test_thresholds_are_the_registered_ones():
    assert otc.TH == {"rev_min": 0.0124, "lu_min": 0.0051, "exit_gap": -0.015, "exit_reduction": 0.30,
                      "wash_min": 0.00585, "t_min": 2.0}
    assert otc.TH["exit_gap"] == swing.W3_GAP and otc.TH["exit_reduction"] == swing.W3_REDUCTION
    assert otc.TH["wash_min"] == config.COST_ROUNDTRIP


def test_levels_mapping():
    def res(a, b, c, d):
        return {"revenue": {"passed": a}, "limit_up": {"passed": b}, "exit": {"passed": c}, "washout": {"passed": d}}

    assert otc.levels(res(True, True, True, True)) == \
        {"revenue": "通過", "limit_up": "通過", "exit": "通過", "washout": "通過（上櫃）"}
    assert otc.levels(res(False, False, False, False)) == \
        {"revenue": "參考", "limit_up": "參考", "exit": "參考", "washout": "不採用"}
    assert otc.levels(res(True, False, True, False))["limit_up"] == "參考"


# --- run: guards, periods, masking and the result dict ----------------------------------------

def _stub_checks(monkeypatch, calls):
    def rec(name, out):
        def f(*a, **k):
            calls[name] = (a, k)
            return dict(out)
        return f

    monkeypatch.setattr(otc, "check_revenue", rec("revenue", {"diff": np.float64(0.02), "t": np.float64(3.0),
                                                              "n1": np.int64(5), "passed": True}))
    monkeypatch.setattr(otc, "check_limit_up", rec("limit_up", {"diff": NAN, "passed": False}))
    monkeypatch.setattr(otc, "check_exit", rec("exit", {"gap": 0.0, "passed": np.bool_(True)}))
    monkeypatch.setattr(otc, "check_washout", rec("washout", {"diff": 0.01, "passed": False}))


def test_run_masks_first_uses_the_registered_periods_and_is_json_ready(tmp_path, monkeypatch):
    P_otc, dates = _mask_panel(tmp_path, codes=("5491", "3086", "1101"))
    P_tw, _ = _mask_panel(tmp_path, codes=("2330",), name="tw.db")
    asof = dates[-1]
    calls = {}
    _stub_checks(monkeypatch, calls)
    R = otc.run(P_tw, P_otc, "MA60", asof)

    period = ("2008-01-01", asof)
    assert calls["revenue"][0][1:] == (period,)
    assert calls["limit_up"][0][0] is P_tw and calls["limit_up"][0][2] == period
    assert calls["exit"][0][1:] == ("MA60", period)
    assert calls["washout"][0][1] == {"whole": period, "2008-2018": ("2008-01-01", "2018-12-31"),
                                      "2019-": ("2019-01-01", asof)}
    assert calls["washout"][1] == {"require_parts": True}
    # every check got the masked OTC panel
    for name in ("revenue", "exit", "washout"):
        M = calls[name][0][0]
        assert not M.univ["5491"].loc["2007-07-16"] and not M.univ["3086"].loc["2007-07-30"]
    assert not calls["limit_up"][0][1].univ["5491"].loc["2007-07-16"]
    assert P_otc.univ["5491"].loc["2007-07-16"]                    # the caller's panel is untouched

    assert (R["asof"], R["period"], R["rule"]) == (asof, list(period), "MA60")
    assert set(R) == {"asof", "period", "rule", "thresholds", "data", "checks", "levels", "masked"}
    n_period = sum(1 for d in dates if d >= "2008-01-01")
    assert R["data"]["otc"] == {"last_date": asof, "complete_through": asof, "days_in_period": n_period}
    assert R["data"]["listed"]["days_in_period"] == n_period
    assert set(R["checks"]) == {"revenue", "limit_up", "exit", "washout"}
    assert R["levels"] == {"revenue": "通過", "limit_up": "參考", "exit": "通過", "washout": "不採用"}
    assert [(m["date"], m["code"]) for m in R["masked"]] == [("2007-07-16", "5491"), ("2007-07-30", "3086")]
    assert all(m["universe_days_removed"] == 251 for m in R["masked"])
    assert R["thresholds"] == otc.TH
    text = json.dumps(R, ensure_ascii=False, allow_nan=False)        # plain JSON: NaN became null
    assert json.loads(text)["checks"]["limit_up"]["diff"] is None
    assert type(R["checks"]["revenue"]["n1"]) is int and R["checks"]["exit"]["passed"] is True


@pytest.fixture
def pair(tmp_path, monkeypatch):
    """A listed and an OTC synthetic panel ending on the same day; the checks are stubbed so that a
    refusal is the only thing that can stop run, and `calls` shows whether anything was computed."""
    P_otc, dates = _mask_panel(tmp_path)
    P_tw, _ = _mask_panel(tmp_path, codes=("2330",), name="tw.db")
    calls = {}
    _stub_checks(monkeypatch, calls)
    return P_tw, P_otc, dates, calls, tmp_path


def _refused(P_tw, P_otc, asof, calls, match, rule="MA60"):
    with pytest.raises(otc.Refused, match=match):
        otc.run(P_tw, P_otc, rule, asof)
    assert calls == {}                                              # nothing computed


def test_run_guard_passes_on_aligned_panels(pair):
    P_tw, P_otc, dates, calls, _ = pair
    otc.run(P_tw, P_otc, "MA60", dates[-1])
    assert set(calls) == {"revenue", "limit_up", "exit", "washout"}


def test_run_refuses_an_unknown_rule(pair):
    P_tw, P_otc, dates, calls, _ = pair
    _refused(P_tw, P_otc, dates[-1], calls, "rule", rule="SPLIT")


def test_run_refuses_panels_not_ending_on_the_cut_off(pair, tmp_path):
    P_tw, P_otc, dates, calls, _ = pair
    _refused(P_tw, P_otc, dates[-2], calls, "OTC panel ends")
    short, _ = _mask_panel(tmp_path, codes=("2330",), n=319, name="short.db")
    _refused(short, P_otc, dates[-1], calls, "listed panel ends")


def test_run_refuses_provisional_panels(pair):
    import dataclasses
    P_tw, P_otc, dates, calls, _ = pair
    _refused(P_tw, dataclasses.replace(P_otc, provisional=True), dates[-1], calls, "provisional")
    _refused(dataclasses.replace(P_tw, provisional=True), P_otc, dates[-1], calls, "provisional")


def test_run_refuses_an_already_masked_panel(pair):
    import dataclasses
    P_tw, P_otc, dates, calls, _ = pair
    _refused(P_tw, otc.mask_suspects(P_otc), dates[-1], calls, "already masked")
    copied = dataclasses.replace(otc.mask_suspects(P_otc), provisional=False)   # the mark survives a copy
    _refused(P_tw, copied, dates[-1], calls, "already masked")


def test_run_refuses_a_database_without_complete_through(pair):
    import dataclasses
    P_tw, P_otc, dates, calls, _ = pair
    _refused(P_tw, dataclasses.replace(P_otc, complete_through=None), dates[-1], calls, "OTC database has no complete")
    _refused(dataclasses.replace(P_tw, complete_through=None), P_otc, dates[-1], calls, "listed database has no complete")


def test_run_refuses_otc_days_that_are_not_listed_days(pair, tmp_path):
    P_tw, P_otc, dates, calls, _ = pair
    gap = dates[100]
    tw_rows = [r for r in bars("2330", dates, [20.0] * len(dates)) if r[0] != gap]
    path = make_db(tmp_path, px=tw_rows, idx=[(d, config.TR_INDEX, 100.0) for d in dates], name="gap.db")
    _meta(path, dates[-1])
    P_gap = load_panel(path)
    _refused(P_gap, P_otc, dates[-1], calls, f"not listed trading days, first {gap}")


def test_run_refuses_otc_days_without_an_index_value(pair, tmp_path):
    P_tw, _, dates, calls, _ = pair
    hole = dates[200]
    P_otc, _ = _mask_panel(tmp_path, name="hole.db", idx_dates=[d for d in dates if d != hole])
    _refused(P_tw, P_otc, dates[-1], calls, f"no value on 1 OTC trading days, first {hole}")
    early = dates[5]                                                # a 2007 warm-up day counts too
    P_otc, _ = _mask_panel(tmp_path, name="early.db", idx_dates=[d for d in dates if d != early])
    _refused(P_tw, P_otc, dates[-1], calls, f"first {early}")


def test_selected_rule_reads_question_one(tmp_path):
    p = tmp_path / "r.json"
    p.write_text(json.dumps({"q1": {"selected": "MA60"}}), encoding="utf-8")
    assert otc.selected_rule(p) == "MA60"
    p.write_text(json.dumps({"q1": {"selected": "SPLIT"}}), encoding="utf-8")
    with pytest.raises(otc.Refused, match="SPLIT"):
        otc.selected_rule(p)


def test_selected_rule_of_the_committed_backtest():
    assert otc.selected_rule() == "MA60" == otc.EXPECTED_RULE


# --- the firewall and verify -----------------------------------------------------------------------

def _otc_db(tmp_path):
    d = bdays("2020-01-02", 30)
    return make_db(tmp_path, market="tpex", px=bars("6488", d, [100.0] * 30), name="otc.db")


def test_load_panel_on_an_otc_database_is_locked(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "OTC_REGISTRATION", tmp_path / "registrations" / "上櫃檢驗登記.md")
    monkeypatch.setattr(config, "TWSE_DB", tmp_path / "no-tw.db")
    with pytest.raises(panel.OtcLocked):
        load_panel(_otc_db(tmp_path))


def test_otc_module_cannot_run_while_locked(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "OTC_REGISTRATION", tmp_path / "registrations" / "上櫃檢驗登記.md")
    tw = make_db(tmp_path, px=bars("1101", bdays("2020-01-02", 30), [50.0] * 30), name="tw.db")
    monkeypatch.setattr(config, "TWSE_DB", tw)
    otc_db = _otc_db(tmp_path)

    def boom(*a, **k):
        raise AssertionError("otc.run reached while the firewall is closed")

    monkeypatch.setattr(otc, "run", boom)
    with pytest.raises(panel.OtcLocked):
        otc.verify("2026-11-26", twse_db=tw, tpex_db=otc_db)
    assert not config.OTC_REGISTRATION.exists()


def _fake_load(monkeypatch, seen):
    monkeypatch.setattr(otc, "load_panel", lambda path, asof=None: seen.append((path, asof)) or path)
    monkeypatch.setattr(otc, "run", lambda P_twse, P_otc, rule, asof: (P_twse, P_otc, rule, asof))


def test_verify_loads_both_panels_through_load_panel(tmp_path, monkeypatch):
    seen = []
    _fake_load(monkeypatch, seen)
    monkeypatch.setattr(config, "TWSE_DB", tmp_path / "tw.db")
    assert otc.verify("2026-11-26", tpex_db="tp") == (tmp_path / "tw.db", "tp", "MA60", "2026-11-26")
    assert seen == [("tp", "2026-11-26"), (tmp_path / "tw.db", "2026-11-26")]   # OTC first


def test_verify_refuses_another_listed_database(tmp_path, monkeypatch):
    seen = []
    _fake_load(monkeypatch, seen)
    monkeypatch.setattr(config, "TWSE_DB", tmp_path / "tw.db")
    with pytest.raises(otc.Refused, match="TWSE_DB"):
        otc.verify("2026-11-26", twse_db=tmp_path / "other.db", tpex_db="tp")
    assert otc.verify("2026-11-26", twse_db=tmp_path / "tw.db", tpex_db="tp")[2] == "MA60"


def test_verify_refuses_a_rule_other_than_the_registered_one(tmp_path, monkeypatch):
    seen = []
    _fake_load(monkeypatch, seen)
    p = tmp_path / "r.json"
    p.write_text(json.dumps({"q1": {"selected": "T15"}}), encoding="utf-8")
    with pytest.raises(otc.Refused, match="T15"):
        otc.verify("2026-11-26", tpex_db="tp", result_path=p)
    with pytest.raises(otc.Refused, match="MA60"):
        otc.verify("2026-11-26", tpex_db="tp", expected_rule="T15")
    assert seen == []                                              # refused before loading anything
    assert otc.verify("2026-11-26", tpex_db="tp", expected_rule="T15", result_path=p)[2] == "T15"


# --- preflight: dates and counts only ------------------------------------------------------------

DAYS = bdays("2007-01-02", 30)
CUT = DAYS[-1]


def _pre_dbs(tmp_path, otc_days=DAYS, tw_days=DAYS, idx_days=DAYS, tw_complete=CUT, otc_codes=("5491", "3086", "8121")):
    tw = make_db(tmp_path, px=bars("2330", tw_days, [50.0] * len(tw_days)),
                 idx=[(d, config.TR_INDEX, 100.0) for d in idx_days] + [(DAYS[3], config.PX_INDEX, 1.0)], name="tw.db")
    rows = []
    for c in otc_codes:
        rows += bars(c, otc_days, [20.0] * len(otc_days))
    tp = make_db(tmp_path, market="tpex", px=rows, name="tpex.db")
    _meta(tw, tw_complete)
    _meta(tp, CUT)
    res = tmp_path / "r.json"
    res.write_text(json.dumps({"q1": {"selected": "MA60"}}), encoding="utf-8")
    return tw, tp, res


def test_preflight_clean(tmp_path):
    tw, tp, res = _pre_dbs(tmp_path)
    r = otc.preflight(tw, tp, res)
    assert r["ok"] is True and r["problems"] == []
    assert (r["cutoff"], r["complete_through"], r["listed_reaches_cutoff"]) == (CUT, {"listed": CUT, "otc": CUT}, True)
    assert r["otc_days"] == r["listed_days"] == r["index_days"] == {"count": 30, "first": DAYS[0], "last": CUT}
    assert (r["otc_days_without_index"], r["otc_days_not_listed"], r["listed_days_not_otc"]) == ([], [], [])
    assert (r["listed_days_without_index"], r["listed_days_without_index_from"]) == ([], "2009-01-05")
    assert r["otc_days_per_year"] == {"2007": 30}
    s = {x["code"]: x for x in r["suspects"]}
    assert s["5491"] == {"date": "2007-07-16", "code": "5491", "in_otc_px": True, "otc_days_from_date_to_cutoff": 0}
    assert r["q1_selected"] == "MA60" and r["markets"] == {"listed": "twse", "otc": "tpex"}
    json.dumps(r, allow_nan=False)


def test_preflight_counts_days_from_the_suspect_date(tmp_path):
    days = bdays("2007-07-12", 10)
    import sqlite3
    tw, tp, res = _pre_dbs(tmp_path, otc_days=days, tw_days=days, idx_days=days)
    for f in (tw, tp):
        con = sqlite3.connect(f)
        con.execute("UPDATE meta SET value=? WHERE key='complete_through'", (days[-1],))
        con.commit()
        con.close()
    s = {x["code"]: x for x in otc.preflight(tw, tp, res)["suspects"]}
    assert s["5491"]["otc_days_from_date_to_cutoff"] == 8        # 07-16 .. 07-25 inclusive
    assert s["3086"]["otc_days_from_date_to_cutoff"] == 0


def test_preflight_otc_day_missing_from_the_index(tmp_path):
    tw, tp, res = _pre_dbs(tmp_path, idx_days=[d for d in DAYS if d != DAYS[3]])
    r = otc.preflight(tw, tp, res)
    assert r["ok"] is False and r["otc_days_without_index"] == [DAYS[3]]
    assert any("no index value" in p for p in r["problems"])


def test_preflight_listed_day_without_index_from_2009(tmp_path):
    import sqlite3
    days = bdays("2008-12-30", 10)                   # 2008-12-30 .. 2009-01-12
    tw, tp, res = _pre_dbs(tmp_path, otc_days=[d for d in days[1:] if d != "2009-01-06"], tw_days=days,
                           idx_days=[d for d in days if d not in ("2008-12-30", "2009-01-06")])
    for f in (tw, tp):
        con = sqlite3.connect(f)
        con.execute("UPDATE meta SET value=? WHERE key='complete_through'", (days[-1],))
        con.commit()
        con.close()
    r = otc.preflight(tw, tp, res)
    # 2008-12-30 (seed era) is not counted; 2009-01-06 (a listed-only day) is
    assert r["listed_days_without_index"] == ["2009-01-06"] and r["otc_days_without_index"] == []
    assert any("listed trading days from 2009-01-05" in p for p in r["problems"]) and r["ok"] is False


def test_preflight_listed_data_behind(tmp_path):
    tw, tp, res = _pre_dbs(tmp_path, tw_days=DAYS[:-2], tw_complete=DAYS[-3])
    r = otc.preflight(tw, tp, res)
    assert r["ok"] is False and r["listed_reaches_cutoff"] is False
    assert r["otc_days_not_listed"] == DAYS[-2:] and r["listed_days"]["last"] == DAYS[-3]
    assert any("before the cut-off" in p for p in r["problems"])


def test_preflight_listed_days_not_otc_are_listed_but_not_a_problem(tmp_path):
    tw, tp, res = _pre_dbs(tmp_path, otc_days=[d for d in DAYS if d != DAYS[7]])
    r = otc.preflight(tw, tp, res)
    assert r["ok"] is True and r["listed_days_not_otc"] == [DAYS[7]]


def test_preflight_suspect_code_absent(tmp_path):
    tw, tp, res = _pre_dbs(tmp_path, otc_codes=("5491", "3086"))
    r = otc.preflight(tw, tp, res)
    assert r["ok"] is False
    assert {x["code"]: x["in_otc_px"] for x in r["suspects"]} == {"5491": True, "3086": True, "8121": False}
    assert any("8121" in p for p in r["problems"])


def test_preflight_wrong_rule(tmp_path):
    tw, tp, res = _pre_dbs(tmp_path)
    res.write_text(json.dumps({"q1": {"selected": "T15"}}), encoding="utf-8")
    r = otc.preflight(tw, tp, res)
    assert r["ok"] is False and r["q1_selected"] == "T15"


def test_preflight_reads_no_price_column(tmp_path, monkeypatch):
    import sqlite3
    tw, tp, res = _pre_dbs(tmp_path)
    reads = []
    real = otc._connect

    def guarded(path):
        con = real(path)

        def auth(act, a, b, db_, src):
            if act == sqlite3.SQLITE_READ and a == "px":
                reads.append(b)
                if b not in ("date", "code"):
                    return sqlite3.SQLITE_DENY
            return sqlite3.SQLITE_OK
        con.set_authorizer(auth)
        return con

    monkeypatch.setattr(otc, "_connect", guarded)
    assert otc.preflight(tw, tp, res)["ok"] is True
    assert set(reads) <= {"date", "code"} and "date" in reads


def test_preflight_command_prints_json(monkeypatch, capsys):
    from twsig import __main__ as cli
    monkeypatch.setattr(cli.logging, "basicConfig", lambda **kw: None)
    monkeypatch.setattr(otc, "preflight", lambda: {"ok": True, "problems": [], "cutoff": "2026-11-26"})
    assert cli.main(["otc-preflight"]) == 0
    assert json.loads(capsys.readouterr().out)["cutoff"] == "2026-11-26"
    monkeypatch.setattr(otc, "preflight", lambda: {"ok": False, "problems": ["x"]})
    assert cli.main(["otc-preflight"]) == 1


# --- seed: the rehearsal on the listed market (the same code path as the OTC run) ---------------

SAMPLES = {"design": config.DESIGN, "holdout": config.HOLDOUT}
MEAN_TOL, T_TOL = 1e-4, 0.01
# h3's t values are not in targets.py; spike/測試結果.md (總表, 假設三) gives them to one decimal
H3_T, H3_T_TOL = {"design": 0.9, "holdout": 3.7}, 0.05
by_sample = pytest.mark.parametrize("s", list(SAMPLES))


@pytest.fixture(scope="module")
def TW():
    return cached_panel(config.TWSE_DB, asof=config.SPIKE_ASOF)


@pytest.mark.seed
@pytest.mark.skipif(not config.TWSE_DB.exists(), reason="data/tw.db missing")
class TestRehearsalOnListedMarket:
    @by_sample
    def test_revenue(self, TW, s):
        r, t = otc.check_revenue(TW, SAMPLES[s]), targets.H1[s]
        assert (r["n1"], r["n0"], r["clusters"], r["months"]) == (t["n1"], t["n0"], t["clusters"], t["clusters"])
        assert r["diff"] == pytest.approx(t["diff"], abs=MEAN_TOL)
        assert r["t"] == pytest.approx(t["t"], abs=T_TOL)
        assert r["passed"] is True

    @by_sample
    def test_limit_up(self, TW, s):
        r, t = otc.check_limit_up(TW, TW, SAMPLES[s]), targets.REBOUND[s]
        assert (r["n_days"], r["n_days_used"], r["n1"], r["n0"], r["clusters"]) == \
            (t["n_days"], t["n_days"], t["n1"], t["n0"], t["n_days"])
        assert r["diff"] == pytest.approx(t["diff"], abs=MEAN_TOL)
        assert r["t"] == pytest.approx(t["t"], abs=T_TOL)
        assert r["passed"] is True

    @by_sample
    @pytest.mark.parametrize("rule", swing.RULES)
    def test_exit(self, TW, s, rule):
        r, t = otc.check_exit(TW, rule, SAMPLES[s]), targets.SWING[s]
        gap, red = t[rule]
        assert r["n"] == t["n"] and r["rule"] == rule
        assert r["gap"] == pytest.approx(gap, abs=MEAN_TOL)
        assert r["reduction"] == pytest.approx(red, abs=MEAN_TOL)
        assert r["D_hold"] == pytest.approx(t["D_hold"], abs=MEAN_TOL)
        # registered W3 bars: only the 季線 rule in the design sample clears both
        assert r["passed"] is (rule == "MA60" and s == "design")

    @by_sample
    def test_washout(self, TW, s):
        r, t = otc.check_washout(TW, {"whole": SAMPLES[s]}), targets.H3[s]
        assert (r["n_events"], r["n_classified"], r["n1"], r["n0"]) == \
            (t["n_events"], t["n_classified"], t["n1"], t["n0"])
        assert r["diff"] == pytest.approx(t["ex60"], abs=MEAN_TOL)
        assert r["t"] == pytest.approx(H3_T[s], abs=H3_T_TOL)
        assert r["passed"] is (s == "holdout")          # design: t below 2

    def test_washout_parts(self, TW):
        r = otc.check_washout(TW, {"whole": (config.DESIGN[0], config.HOLDOUT[1]), **SAMPLES})
        for s in SAMPLES:
            p, t = r["periods"][s], targets.H3[s]
            assert (p["n_events"], p["n_classified"], p["n1"], p["n0"]) == \
                (t["n_events"], t["n_classified"], t["n1"], t["n0"])
            assert p["diff"] == pytest.approx(t["ex60"], abs=MEAN_TOL)

    def test_mask_suspects_is_a_no_op_on_the_listed_panel(self, TW):
        assert not set(c for _, c in otc.SUSPECT) & set(TW.codes)
        M = otc.mask_suspects(TW)
        pd.testing.assert_frame_equal(M.univ, TW.univ)
        assert otc.suspect_windows(TW) == []

    def test_run_end_to_end_on_the_listed_panel(self, TW):
        # the guards hold honestly: the listed panel ends on SPIKE_ASOF, is not provisional, and its
        # own index has a value on every day from 2007-01-02
        assert TW.dates[-1] == config.SPIKE_ASOF
        R = otc.run(TW, TW, "MA60", config.SPIKE_ASOF)
        R = json.loads(json.dumps(R, ensure_ascii=False, allow_nan=False))
        assert set(R) == {"asof", "period", "rule", "thresholds", "data", "checks", "levels", "masked"}
        assert R["period"] == ["2008-01-01", config.SPIKE_ASOF] and R["masked"] == []
        assert set(R["checks"]) == set(R["levels"]) == {"revenue", "limit_up", "exit", "washout"}
        assert set(R["checks"]["washout"]["periods"]) == {"whole", "2008-2018", "2019-"}
        for k, keys in {"revenue": {"diff", "t", "n1", "n0", "clusters", "months"},
                        "limit_up": {"diff", "t", "n1", "n0", "clusters", "n_days", "n_days_used"},
                        "exit": {"rule", "n", "gap", "reduction", "D_hold", "D_rule"},
                        "washout": {"diff", "t", "n1", "n0", "n_events", "n_classified"}}.items():
            assert keys | {"thresholds", "passed"} <= set(R["checks"][k]), k
        assert R["data"]["otc"]["last_date"] == R["data"]["listed"]["last_date"] == config.SPIKE_ASOF
        # the renderer accepts genuine run output after the command's own dump -> load (no refusal)
        from twsig.backtest import questions
        from twsig.studies import otc_report
        text = otc_report.render(json.loads(questions.dumps({**R, "commit": "x"})))
        assert text.startswith("# 上櫃檢驗的結果") and "## 變更紀錄" in text
