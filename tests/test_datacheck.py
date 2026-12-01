import sqlite3

import pandas as pd
import pytest
from helpers import bars, bdays, make_db

from twsig import config, datacheck, panel
from twsig.panel import load_panel


def _full_revenue(dbp):
    """Give every code that has prices revenue for every month of 2006-2030, so coverage is 100%
    and only the check under test speaks."""
    con = sqlite3.connect(dbp)
    con.execute("INSERT OR IGNORE INTO rev SELECT c.code, y.y, m.m, 1.0 FROM (SELECT DISTINCT code FROM px) c, "
                "(WITH RECURSIVE n(y) AS (SELECT 2006 UNION ALL SELECT y+1 FROM n WHERE y<2030) SELECT y FROM n) y, "
                "(WITH RECURSIVE n(m) AS (SELECT 1 UNION ALL SELECT m+1 FROM n WHERE m<12) SELECT m FROM n) m")
    con.commit()
    con.close()


def _fill(dbp, tdays=(), done=()):
    """tdays: dates; done: (stage, key, n)."""
    con = sqlite3.connect(dbp)
    con.executemany("INSERT INTO tdays VALUES(?)", [(d,) for d in tdays])
    con.executemany("INSERT INTO done VALUES(?,?,?)", list(done))
    con.commit()
    con.close()


def _covered(dbp):
    """Give every trading day in `dbp` a done-mark in every by-day stage (so only the check under test speaks)."""
    con = sqlite3.connect(dbp)
    con.execute("INSERT OR IGNORE INTO done SELECT s.stage, t.date, 1 FROM tdays t, "
                "(SELECT 'prices' AS stage UNION SELECT 'margin' UNION SELECT 'daytrade') s")
    con.commit()
    con.close()
    _full_revenue(dbp)


def _ro(dbp):
    return sqlite3.connect(dbp.resolve().as_uri() + "?mode=ro", uri=True)


@pytest.fixture
def otc_locked(tmp_path, monkeypatch):
    """No registration file and no listed database: the firewall is closed, nothing real is read."""
    monkeypatch.setattr(config, "OTC_REGISTRATION", tmp_path / "registrations" / "上櫃檢驗登記.md")
    monkeypatch.setattr(config, "TWSE_DB", tmp_path / "no-tw.db")
    monkeypatch.setitem(datacheck.LIMIT_CASES, "tpex", {})      # the real OTC cases are not in these databases


# --- coverage --------------------------------------------------------------------------

def test_coverage_reports_missing_day(tmp_path):
    dbp = make_db(tmp_path)
    days = ["2020-01-02", "2020-01-03", "2020-01-06"]
    _fill(dbp, days, [("prices", "2020-01-02", 900), ("prices", "2020-01-06", 901)])
    con = _ro(dbp)
    c = datacheck.coverage(con, end="2020-12-31")
    con.close()
    r = c[(c.stage == "prices") & (c.year == 2020)].iloc[0]
    assert (r.trading_days, r.done, r.with_data) == (3, 2, 2)
    assert r.missing == ["2020-01-03"]
    assert list(c.columns) == ["stage", "year", "trading_days", "done", "with_data", "missing"]


def test_coverage_lists_done_days_without_rows(tmp_path):
    dbp = make_db(tmp_path)
    _fill(dbp, ["2020-01-02", "2020-01-03"], [("prices", "2020-01-02", 900), ("prices", "2020-01-03", 0)])
    con = _ro(dbp)
    r = datacheck.coverage(con, end="2020-12-31").query("stage == 'prices'").iloc[0]
    con.close()
    assert (r.done, r.with_data, r.missing) == (2, 1, ["2020-01-03"])


def test_coverage_respects_stage_first_dates_and_end(tmp_path):
    dbp = make_db(tmp_path, market="tpex")
    # tpex prices start 2007-01-02, day trading 2014-01-06
    _fill(dbp, ["2006-12-29", "2007-01-02", "2014-01-03", "2014-01-06", "2030-01-02"],
          [("prices", d, 500) for d in ("2007-01-02", "2014-01-03", "2014-01-06")] +
          [("daytrade", "2014-01-06", 300)])
    con = _ro(dbp)
    c = datacheck.coverage(con, end="2029-12-31")
    con.close()
    p = c[c.stage == "prices"].set_index("year")
    assert list(p.index) == [2007, 2014] and p.trading_days.sum() == 3 and p.missing.sum() == []
    d = c[c.stage == "daytrade"].set_index("year")
    assert list(d.index) == [2014] and d.loc[2014, "trading_days"] == 1 and d.loc[2014, "missing"] == []
    m = c[c.stage == "margin"].set_index("year")
    assert m.loc[2007, "missing"] == ["2007-01-02"]


# --- limit violations ------------------------------------------------------------------

DAYS = bdays("2020-03-02", 30)
JUMP = 25                                     # +37% on this day, the stock is in the universe


def _jump_rows():
    closes = [20.0] * JUMP + [27.4] + [27.4] * (len(DAYS) - JUMP - 1)
    calm = bars("1102", DAYS, [30.0 + 0.1 * (i % 2) for i in range(len(DAYS))])
    return bars("1101", DAYS, closes) + calm


def test_limit_violations_returns_no_returns(tmp_path, otc_locked):
    dbp = make_db(tmp_path, market="tpex", px=_jump_rows())
    v = datacheck.limit_violations(dbp)
    assert list(v.columns) == ["date", "code", "first_five_days"] and len(v) == 1
    assert (v.date[0], v.code[0], bool(v.first_five_days[0])) == (DAYS[JUMP], "1101", False)


def test_limit_violations_works_while_otc_locked(tmp_path, otc_locked):
    dbp = make_db(tmp_path, market="tpex", px=_jump_rows())
    assert not config.OTC_REGISTRATION.exists()
    with pytest.raises(panel.OtcLocked):
        load_panel(dbp)
    assert len(datacheck.limit_violations(dbp)) == 1
    assert not config.OTC_REGISTRATION.exists()


def test_limit_violations_asof_and_tolerance(tmp_path):
    # 10.0 -> 10.75 is +7.5% before 2015-06-01: within 7% + 0.6 pp, not a violation
    rows = _jump_rows()
    dbp = make_db(tmp_path, px=rows)
    assert len(datacheck.limit_violations(dbp, asof=DAYS[JUMP - 1])) == 0
    days = bdays("2010-03-01", 30)
    small = bars("1103", days, [10.0] * 25 + [10.75] * 5)
    dbp2 = make_db(tmp_path, px=small, name="small.db")
    assert len(datacheck.limit_violations(dbp2)) == 0


def test_first_five_days_needs_a_listing_after_the_data_start(tmp_path):
    early = bars("1101", bdays("2020-01-01", 10), [20.0] * 10)
    late = bars("1102", bdays("2020-01-08", 5), [20.0] * 5)
    dbp = make_db(tmp_path, px=early + late)
    con = _ro(dbp)
    f = datacheck.listing_days(con, ["1101", "1102"])
    con.close()
    assert f == {"1102": set(bdays("2020-01-08", 5))}


# --- 0050 against the issuer -----------------------------------------------------------

def test_etf_years(tmp_path):
    days = bdays("2019-12-30", 260)
    closes = [100.0] * 2 + [100.0 + 10.0 * i / 255 for i in range(1, 256)] + [110.0] * 3
    dbp = make_db(tmp_path, px=bars("0050", days, closes))
    y2020 = [d for d in days if d.startswith("2020")]
    assert closes[days.index(y2020[-1])] == pytest.approx(110.0)
    e = datacheck.etf_years(load_panel(dbp), {2020: 0.103})
    assert list(e.columns) == ["data", "issuer", "diff"]
    assert e.loc[2020, "data"] == pytest.approx(0.10)
    assert e.loc[2020, "diff"] == pytest.approx(-0.003)


def test_issuer_figures_are_recorded():
    assert set(datacheck.ISSUER_0050) == {2019, 2022, 2024}
    assert datacheck.ISSUER_URL.startswith("https://www.yuantafunds.com/")


# --- the report ------------------------------------------------------------------------

def test_tpex_check_writes_section_without_returns(tmp_path, otc_locked):
    dbp = make_db(tmp_path, market="tpex", px=_jump_rows())
    _fill(dbp, DAYS, [(s, d, 2) for s in ("prices", "margin") for d in DAYS])
    report = tmp_path / "reports" / "資料驗收.md"
    datacheck.run_check("tpex", dbp, report, asof=None, end="2020-12-31")
    text = report.read_text(encoding="utf-8")
    assert "## 上櫃" in text and "## 上市" not in text
    assert DAYS[JUMP] in text and "1101" in text
    for bad in ("37", "0.37", "1.37", "27.4", "20.0"):         # the jump, its prices: nothing of it shown
        assert bad not in text.split("## 上櫃", 1)[1], bad
    assert not config.OTC_REGISTRATION.exists()


def test_check_keeps_the_other_market_section(tmp_path, otc_locked):
    report = tmp_path / "資料驗收.md"
    report.write_text(datacheck.HEADER + "\n## 上市（證交所）\n\n舊的上市內容\n", encoding="utf-8")
    dbp = make_db(tmp_path, market="tpex", px=_jump_rows())
    datacheck.run_check("tpex", dbp, report, asof=None, end="2020-12-31")
    text = report.read_text(encoding="utf-8")
    assert "舊的上市內容" in text and text.index("## 上市") < text.index("## 上櫃")
    datacheck.run_check("tpex", dbp, report, asof=None, end="2020-12-31")
    again = report.read_text(encoding="utf-8")
    assert again.count("## 上櫃") == 1 and "舊的上市內容" in again


def test_check_date_is_the_taipei_date(tmp_path, otc_locked, monkeypatch):
    monkeypatch.setattr(datacheck.update, "taipei_today", lambda: "2031-01-02")
    report = tmp_path / "資料驗收.md"
    datacheck.run_check("tpex", make_db(tmp_path, market="tpex", px=_jump_rows()), report, asof=None, end="2020-12-31")
    text = report.read_text(encoding="utf-8")
    assert "檢查日期：2031-01-02。" in text and "防火牆" not in text


def test_merge_section_replaces_only_its_own():
    old = datacheck.HEADER + "\n## 上市（證交所）\n\nA\n\n### 小節\n\nB\n\n## 上櫃（櫃買中心）\n\nC\n"
    new = datacheck.merge_section(old, "twse", "## 上市（證交所）\n\nNEW\n")
    assert "NEW" in new and "C" in new and "A\n" not in new and "### 小節" not in new
    assert new.startswith(datacheck.HEADER)


def test_twse_cases_hold_only_published_exchange_figures():
    assert len(datacheck.TWSE_LIMIT_CASES) == 9
    for (d, c), x in datacheck.TWSE_LIMIT_CASES.items():
        assert set(x) == {"limit_up", "base", "ref"} and x["base"] > x["ref"], (d, c)


# --- reasons are checked against the database at run time -------------------------------

EX = JUMP                                  # an ex-rights day: prev close 20, reference 18, close 21.6 (+20%)


def _ex_db(tmp_path, close=21.6, ref=18.0, name="ex.db"):
    rows = bars("1101", DAYS, [20.0] * EX + [close] * (len(DAYS) - EX))
    d, c, o, h, lo, cl, vol, val, sign, chg = rows[EX]
    rows[EX] = (d, c, 20.5, close, 20.5, close, vol, val, "X", 0.0)
    calm = bars("1102", DAYS, [30.0 + 0.1 * (i % 2) for i in range(len(DAYS))])
    idx = [(d, config.TR_INDEX, 1000.0) for d in DAYS]
    dbp = make_db(tmp_path, px=rows + calm, actions=[(DAYS[EX], "1101", "exr", 20.0, ref)], idx=idx, name=name)
    _fill(dbp, DAYS)
    return dbp


def _case(monkeypatch, extra=None):
    cases = {(DAYS[EX], "1101"): dict(limit_up=22.0, base=20.0, ref=18.0)}
    cases.update(extra or {})
    monkeypatch.setitem(datacheck.LIMIT_CASES, "twse", cases)


END = "2020-04-15"                         # one week after the last of DAYS (2020-04-10)


def _check(dbp, tmp_path, market="twse", asof=None, covered=True):
    report = tmp_path / "out.md"
    if covered:
        _covered(dbp)
    problems = datacheck.run_check(market, dbp, report, asof=asof, end=END, etf=False)
    return problems, report.read_text(encoding="utf-8").split("### 三", 1)[1]


def test_stored_case_is_explained_when_the_database_agrees(tmp_path, monkeypatch):
    _case(monkeypatch)
    problems, text = _check(_ex_db(tmp_path), tmp_path)
    assert problems == []
    assert "21.6" in text and "22" in text and "1 筆都有原因" in text and "尚未查明" not in text
    assert "每日收盤行情" in text                                 # high/close attributed to the daily prices


def test_close_above_the_published_limit_is_not_explained(tmp_path, monkeypatch):
    _case(monkeypatch)
    problems, text = _check(_ex_db(tmp_path, close=22.5), tmp_path)
    assert len(problems) == 1 and "1101" in problems[0]
    assert "不符" in text and "1 筆都有原因" not in text


def test_reference_price_differing_from_the_database_is_not_explained(tmp_path, monkeypatch):
    _case(monkeypatch)
    problems, text = _check(_ex_db(tmp_path, ref=18.5, close=22.0), tmp_path)
    assert len(problems) == 1 and "不符" in text and "18.5" in text


def test_unexplained_twse_violation(tmp_path, monkeypatch):
    monkeypatch.setitem(datacheck.LIMIT_CASES, "twse", {})
    problems, text = _check(_ex_db(tmp_path), tmp_path)
    assert len(problems) == 1 and "尚未查明" in text and "有 1 筆尚未查明或不符" in text


def test_stored_case_no_longer_found_is_listed(tmp_path, monkeypatch):
    gone = (DAYS[3], "1102")
    later = ("2030-01-02", "1101")                                 # after the asof in use: not stale
    _case(monkeypatch, {gone: dict(limit_up=33.0, base=30.0, ref=29.0),
                        later: dict(limit_up=33.0, base=30.0, ref=29.0)})
    problems, text = _check(_ex_db(tmp_path), tmp_path, asof="2020-12-31")
    assert len(problems) == 1 and gone[0] in problems[0] and "1102" in problems[0]
    assert "已記錄、但這次沒有找到" in text and gone[0] in text and "2030-01-02" not in text


def test_tpex_unexplained_rows_show_date_and_code_only(tmp_path, otc_locked):
    dbp = make_db(tmp_path, market="tpex", px=_jump_rows())
    _fill(dbp, DAYS)
    problems, text = _check(dbp, tmp_path, market="tpex")
    assert len(problems) == 1 and "**尚未查明。**" in text
    assert "收盤" not in text and "最高" not in text


def test_moneydj_agreement_is_computed():
    import pandas as pd
    same = pd.DataFrame({"data": [datacheck.PRICE_SOURCE_2024], "issuer": [0.4815]}, index=[2024])
    same["diff"] = same.data - same.issuer
    assert "和這份資料一致" in "\n".join(datacheck._etf_part(same))
    off = same.assign(data=0.4700)
    text = "\n".join(datacheck._etf_part(off))
    assert "和這份資料一致" not in text and "不一致" in text and "47.00%" in text and "48.64%" in text


# --- F5: check uses all data unless told otherwise ------------------------------------------

LATE = bdays("2026-10-01", 50)               # runs past the spike cut-off 2026-11-24
LATE_JUMP = LATE.index("2026-11-26")


def _late_db(tmp_path):
    closes = [20.0] * LATE_JUMP + [27.4] * (len(LATE) - LATE_JUMP)
    calm = bars("1102", LATE, [30.0 + 0.1 * (i % 2) for i in range(len(LATE))])
    dbp = make_db(tmp_path, px=bars("1101", LATE, closes) + calm, idx=[(d, config.TR_INDEX, 1.0) for d in LATE])
    _fill(dbp, LATE)
    return dbp


def test_check_defaults_to_all_data(tmp_path, monkeypatch):
    monkeypatch.setitem(datacheck.LIMIT_CASES, "twse", {})
    dbp = _late_db(tmp_path)
    report = tmp_path / "out.md"
    _covered(dbp)
    problems = datacheck.run_check("twse", dbp, report, end=LATE[-1], etf=False)
    assert problems == ["2026-11-26 1101: not explained"]
    text = report.read_text(encoding="utf-8")
    assert "全部資料" in text and "| 2026-11-26 | 1101 |" in text and "**尚未查明。**" in text
    assert datacheck.run_check("twse", dbp, report, asof=config.SPIKE_ASOF, end=LATE[-1], etf=False) == []


@pytest.mark.seed
@pytest.mark.skipif(not config.TWSE_DB.exists(), reason="data/tw.db missing")
def test_twse_violations_up_to_the_spike_cut_are_the_nine_cases():
    v = datacheck.limit_violations(config.TWSE_DB, asof="2026-11-24")
    assert set(zip(v.date, v.code)) == set(datacheck.TWSE_LIMIT_CASES) and len(v) == 9
    assert not v.first_five_days.any()


# --- F9: the report says how far the trading-day list goes ---------------------------------

def _calm_db(tmp_path, market="twse", idx_days=DAYS, tdays=DAYS):
    calm = bars("1102", DAYS, [30.0 + 0.1 * (i % 2) for i in range(len(DAYS))])
    idx = [(d, config.TR_INDEX, 1000.0) for d in idx_days] if market == "twse" else []
    dbp = make_db(tmp_path, market=market, px=calm, idx=idx)
    _fill(dbp, tdays)
    return dbp


def _report(tmp_path):
    return (tmp_path / "out.md").read_text(encoding="utf-8")


def test_coverage_names_the_last_trading_day_checked(tmp_path, monkeypatch):
    monkeypatch.setitem(datacheck.LIMIT_CASES, "twse", {})
    assert _check(_calm_db(tmp_path), tmp_path)[0] == []
    assert f"算到 {DAYS[-1]}" in _report(tmp_path)
    assert "交易日清單只到" not in _report(tmp_path)


def test_trading_day_list_ending_early_is_a_problem(tmp_path, monkeypatch):
    monkeypatch.setitem(datacheck.LIMIT_CASES, "twse", {})
    dbp = _calm_db(tmp_path, tdays=DAYS[:-5])                     # ends 2020-04-03, 12 days before END
    problems, _ = _check(dbp, tmp_path)
    assert problems == [f"trading-day list ends {DAYS[-6]}, more than 7 days before {END}"]
    text = _report(tmp_path)
    assert f"算到 {DAYS[-6]}" in text and f"**交易日清單只到 {DAYS[-6]}" in text and END in text


def test_empty_trading_day_list_is_a_problem(tmp_path, monkeypatch):
    monkeypatch.setitem(datacheck.LIMIT_CASES, "twse", {})
    problems, _ = _check(_calm_db(tmp_path, tdays=()), tmp_path)
    assert problems == [f"no trading days up to {END}"]


# --- F3: every trading day with prices has the total-return index row ----------------------

def test_missing_index_rows_are_listed_and_counted(tmp_path, monkeypatch):
    monkeypatch.setitem(datacheck.LIMIT_CASES, "twse", {})
    gone = [DAYS[3], DAYS[10]]
    problems, _ = _check(_calm_db(tmp_path, idx_days=[d for d in DAYS if d not in gone]), tmp_path)
    assert problems == [f"index: no {config.TR_INDEX} row on {d}" for d in gone]
    text = _report(tmp_path)
    assert f"有股價、卻沒有「{config.TR_INDEX}」的交易日（2 天）：{gone[0]}、{gone[1]}" in text


def test_complete_index_is_reported(tmp_path, monkeypatch):
    monkeypatch.setitem(datacheck.LIMIT_CASES, "twse", {})
    _check(_calm_db(tmp_path), tmp_path)
    assert f"每個有股價的交易日都有「{config.TR_INDEX}」" in _report(tmp_path)


def test_tpex_has_no_index_check(tmp_path, otc_locked):
    problems, _ = _check(_calm_db(tmp_path, market="tpex"), tmp_path, market="tpex")
    assert problems == [] and config.TR_INDEX not in _report(tmp_path)


# --- F10: the OTC branch never shows TWSE links or labels ----------------------------------

def test_tpex_reasons_carry_no_twse_wording(tmp_path, otc_locked, monkeypatch):
    rows = bars("1101", DAYS, [20.0] * EX + [21.6] * (len(DAYS) - EX))
    d, c, o, h, lo, cl, vol, val, sign, chg = rows[EX]
    rows[EX] = (d, c, 20.5, 21.6, 20.5, 21.6, vol, val, "X", 0.0)
    dbp = make_db(tmp_path, market="tpex", px=rows, actions=[(DAYS[EX], "1101", "exr", 20.0, 18.0)])
    _fill(dbp, DAYS)
    monkeypatch.setitem(datacheck.LIMIT_CASES, "tpex", {(DAYS[EX], "1101"): dict(kind="除權", cash_shares=4000000)})
    problems, _ = _check(dbp, tmp_path, market="tpex")
    section = _report(tmp_path).split("## 上櫃", 1)[1]
    assert "twse" not in section.lower() and "證交所" not in section
    assert ("21.6" not in section) and ("20.5" not in section) and ("18.0" not in section)
    assert problems == []


# --- OTC: non-price facts for each row beyond the limit -------------------------------------

HALT = range(15, JUMP)                     # 1101 has no trade on these days, resumes on JUMP


def _halt_db(tmp_path, actions=(), sign_x=False, no_rows=False):
    rows = _jump_rows()
    out = []
    for r in rows:
        i = DAYS.index(r[0])
        if r[1] == "1101" and i in HALT:
            if no_rows:
                continue
            r = (r[0], r[1], None, None, None, None, 0, 0, "X", None)     # tpex no-trade row
        if r[1] == "1101" and i == JUMP and sign_x:
            r = r[:8] + ("X", None)
        out.append(r)
    dbp = make_db(tmp_path, market="tpex", px=out, actions=list(actions))
    _fill(dbp, DAYS)
    return dbp


@pytest.mark.parametrize("no_rows", [False, True])
def test_evidence_names_the_halt_actions_and_listing(tmp_path, no_rows):
    dbp = _halt_db(tmp_path, actions=[(DAYS[JUMP], "1101", "red", 1.0, 2.0),
                                      (DAYS[JUMP], "1101", "exr", 1.0, 2.0)], sign_x=True, no_rows=no_rows)
    con = _ro(dbp)
    ev = datacheck.evidence(con, DAYS[JUMP], "1101")
    con.close()
    assert ev == dict(listed=DAYS[0], kinds=("exr", "red"), ex_mark=True,
                      prev_traded=DAYS[HALT.start - 1], idle_days=len(HALT))


def test_evidence_on_an_ordinary_day(tmp_path):
    dbp = make_db(tmp_path, market="tpex", px=_jump_rows())
    _fill(dbp, DAYS)
    con = _ro(dbp)
    ev = datacheck.evidence(con, DAYS[JUMP], "1101")
    con.close()
    assert ev == dict(listed=DAYS[0], kinds=(), ex_mark=False, prev_traded=DAYS[JUMP - 1], idle_days=0)


def test_tpex_unexplained_row_lists_the_facts_without_prices(tmp_path, otc_locked):
    dbp = _halt_db(tmp_path, actions=[(DAYS[JUMP], "1101", "red", 1.0, 2.0)], sign_x=True)
    problems, text = _check(dbp, tmp_path, market="tpex")
    assert len(problems) == 1 and "**尚未查明。**" in text
    assert f"第一筆行情 {DAYS[0]}" in text and "減資" in text
    assert "漲跌欄不是一般的漲跌數字" in text and "漲跌欄標示除權息" not in text
    assert f"前一個有成交的交易日是 {DAYS[HALT.start - 1]}" in text and f"{len(HALT)} 個交易日沒有成交" in text
    section = _report(tmp_path).split("## 上櫃", 1)[1]
    for bad in ("27.4", "20.0", "37", "1.0 元", "2.0 元"):
        assert bad not in section, bad


# --- OTC: stored cases are checked against non-price facts only -----------------------------

def _otc_ex_db(tmp_path, sign="X", action=True, close=21.6):
    rows = bars("1101", DAYS, [20.0] * EX + [close] * (len(DAYS) - EX))
    d, c, o, h, lo, cl, vol, val, _, chg = rows[EX]
    rows[EX] = (d, c, 20.5, close, 20.5, close, vol, val, sign, None if sign == "X" else 7.6)   # "-" 7.6: still beyond the limit
    acts = [(DAYS[EX], "1101", "exr", 20.0, 18.0)] if action else []
    dbp = make_db(tmp_path, market="tpex", px=rows, actions=acts)
    _fill(dbp, DAYS)
    return dbp


def test_tpex_stored_case_is_explained_by_the_ex_rights_and_cash_issue(tmp_path, otc_locked, monkeypatch):
    monkeypatch.setitem(datacheck.LIMIT_CASES, "tpex", {(DAYS[EX], "1101"): dict(kind="除權", cash_shares=4000000)})
    problems, text = _check(_otc_ex_db(tmp_path), tmp_path, market="tpex")
    assert problems == [] and "1 筆都有原因" in text
    assert "現金增資 4,000,000 股" in text and "exDailyQ" in text and "沒有用任何價格驗證" in text
    assert text.count("除權日加現金增資**") == 1 and "2008 年以前尚未查明" not in text
    assert "漲跌欄標示除權息" not in text and "漲跌欄不是一般的漲跌數字" in text
    assert text.index("櫃買中心除權息計算結果表當天列有這一筆") < text.index("資料庫也有這天的除權息紀錄")
    assert "看起來漲太多" in text and "方向沒有檢查" in text            # upside only; direction not looked at
    assert "2026-11-27" in text and "執行檢查時不會重新讀取" in text


@pytest.mark.parametrize("kw", [dict(action=False, close=22.5), dict(sign="-")])   # 22.5 / 20: beyond, gap within
def test_tpex_stored_case_without_the_ex_rights_facts_does_not_match(tmp_path, otc_locked, monkeypatch, kw):
    monkeypatch.setitem(datacheck.LIMIT_CASES, "tpex", {(DAYS[EX], "1101"): dict(kind="除權", cash_shares=4000000)})
    problems, text = _check(_otc_ex_db(tmp_path, **kw), tmp_path, market="tpex")
    assert problems == [f"{DAYS[EX]} 1101: stored reason does not match the data"] and "**不符：**" in text


def test_tpex_cases_hold_only_non_price_figures():
    assert len(datacheck.TPEX_LIMIT_CASES) == 6
    for k, x in datacheck.TPEX_LIMIT_CASES.items():
        assert set(x) == {"kind", "cash_shares"} and x["kind"] in ("除權", "除權息") and x["cash_shares"] > 0, k
    assert datacheck.TPEX_LIMIT_CASES[("2012-08-03", "3680")]["kind"] == "除權息"


def test_tpex_year_end_counts_are_shown_next_to_ours(tmp_path, otc_locked, monkeypatch):
    monkeypatch.setattr(datacheck, "TPEX_OFFICIAL", {2020: (782, 19), 2019: (775, 20)})
    _check(_calm_db(tmp_path, market="tpex"), tmp_path, market="tpex", covered=False)
    section = _report(tmp_path).split("## 上櫃", 1)[1]
    assert "櫃買中心年底上櫃家數" in section
    assert "| 2020 | 0／30 | 0／30 | 0／30 | 1 | 782 | 794 |" in section      # 775 + 19 = 794
    assert "factbook/109" in section and "epaper" in section
    assert "**2020 年不在預期範圍內" in section                         # 1 stock: below the year-end count
    assert "今年還沒到年底" not in section and "2021 年以後的官方年底家數還沒查到" in section


def test_twse_table_has_no_official_count_columns(tmp_path, monkeypatch):
    monkeypatch.setitem(datacheck.LIMIT_CASES, "twse", {})
    _check(_calm_db(tmp_path), tmp_path)
    assert "櫃買中心年底上櫃家數" not in _report(tmp_path)


def test_tpex_pre_2008_unexplained_rows_get_the_old_table_note(tmp_path, otc_locked):
    days = bdays("2007-03-01", 30)
    rows = bars("1101", days, [20.0] * JUMP + [27.4] * (len(days) - JUMP))
    dbp = make_db(tmp_path, market="tpex", px=rows)
    _fill(dbp, days)
    report = tmp_path / "out.md"
    _covered(dbp)
    problems = datacheck.run_check("tpex", dbp, report, end="2007-04-15", etf=False)
    assert problems == [f"{days[JUMP]} 1101: not explained"]
    assert "2008 年以前尚未查明" in report.read_text(encoding="utf-8")


def test_tpex_section_says_the_limit_comparison_stays_inside_the_program(tmp_path, otc_locked):
    _check(_calm_db(tmp_path, market="tpex"), tmp_path, market="tpex", covered=False)
    section = _report(tmp_path).split("## 上櫃", 1)[1]
    assert "不計算也不顯示任何報酬" not in section
    assert section.count("只在程式內部") == 2 and "不顯示也不存下" in section


def test_missing_coverage_days_count_as_problems(tmp_path, otc_locked):
    dbp = make_db(tmp_path, px=bars("2330", ["2020-01-02", "2020-01-06"], [100, 101]),
                  idx=[(d, config.TR_INDEX, 1.0) for d in ("2020-01-02", "2020-01-06")])
    _fill(dbp, ["2020-01-02", "2020-01-03", "2020-01-06"],
          [(s, d, 9) for s in ("prices", "margin") for d in ("2020-01-02", "2020-01-06")])
    problems = datacheck.run_check("twse", dbp, tmp_path / "r.md", end="2020-01-10", etf=False)
    assert "prices: no data on 2020-01-03" in problems
    assert "margin: no data on 2020-01-03" in problems


def test_yesterday_follows_the_taipei_date(monkeypatch):
    monkeypatch.setattr(datacheck.update, "taipei_today", lambda: "2026-11-27")
    assert datacheck._yesterday() == "2026-11-26"


def test_done_with_zero_rows_is_a_problem_and_with_rows_is_not(tmp_path, otc_locked, monkeypatch):
    monkeypatch.setitem(datacheck.LIMIT_CASES, "twse", {})
    days = ["2020-01-02", "2020-01-03", "2020-01-06"]
    dbp = make_db(tmp_path, px=bars("2330", days, [100, 101, 102]),
                  idx=[(d, config.TR_INDEX, 1.0) for d in days])
    done = [(s, d, 9) for s in ("prices", "margin", "daytrade") for d in days]
    done = [(s, d, 0 if (s, d) == ("prices", days[1]) else n) for s, d, n in done]
    _fill(dbp, days, done)
    problems = datacheck.run_check("twse", dbp, tmp_path / "r.md", end="2020-01-10", etf=False)
    assert problems == [f"prices: no data on {days[1]}"]


# --- monthly revenue coverage ---------------------------------------------------------------

def _rev_db(tmp_path, market="twse"):
    """Two codes trade every business day of 2020-01..2020-04; 1101 has revenue for 2019-12..2020-02,
    2330 only for 2019-12 and 2020-01."""
    days = bdays("2020-01-01", 85)
    px = bars("1101", days, [30.0] * len(days)) + bars("2330", days, [30.0] * len(days)) \
        + bars("0050", days, [30.0] * len(days)) + bars("9101", days, [30.0] * len(days))
    rev = [("1101", 2019, 12, 1.0), ("1101", 2020, 1, 1.0), ("1101", 2020, 2, 1.0),
           ("2330", 2019, 12, 1.0), ("2330", 2020, 1, 1.0), ("0050", 2020, 1, 1.0)]
    return make_db(tmp_path, market=market, px=px, rev=rev)


def test_revenue_coverage_counts_codes_by_publication_month(tmp_path):
    con = _ro(_rev_db(tmp_path))
    rc = datacheck.revenue_coverage(con, "2020-04-20").set_index("month")
    assert rc.loc["2019-12", ["traded", "with_rev"]].tolist() == [2, 2]      # published in 2020-01; 0050 and 91xx excluded
    assert rc.loc["2020-01", ["traded", "with_rev"]].tolist() == [2, 2]      # published in 2020-02
    assert rc.loc["2020-02", ["traded", "with_rev"]].tolist() == [2, 1]      # published in 2020-03: 2330 lacks it
    assert rc.loc["2020-02", "share"] == 0.5
    assert "2019-11" not in rc.index and "2020-03" in rc.index              # 2019-11 would be published in 2019-12: no trading
    assert rc.loc["2020-03", ["traded", "with_rev"]].tolist() == [2, 0]      # published in 2020-04, public from 04-11


def test_revenue_coverage_ignores_months_not_yet_public(tmp_path):
    con = _ro(_rev_db(tmp_path))
    rc = datacheck.revenue_coverage(con, "2020-04-05")
    assert rc.month.iloc[-1] == "2020-02"


def test_months_below_ninety_percent_are_listed_and_counted(tmp_path):
    lines, problems = datacheck._revenue_part(datacheck.revenue_coverage(_ro(_rev_db(tmp_path)), "2020-04-20"))
    assert problems == ["revenue coverage 2020-02: 1/2", "revenue coverage 2020-03: 0/2"]
    text = "\n".join(lines)
    assert "待查月份（2 個）" in text and "2020-02：1／2（50.0%）" in text


def test_full_coverage_report_has_no_problem(tmp_path):
    lines, problems = datacheck._revenue_part(pd.DataFrame(
        [dict(month="2020-01", traded=10, with_rev=9, share=0.9)]))
    assert problems == [] and "每個月份都在 90% 以上" in "\n".join(lines)


def test_check_reports_revenue_coverage_and_counts_it_as_a_problem(tmp_path, monkeypatch):
    monkeypatch.setitem(datacheck.LIMIT_CASES, "twse", {})
    dbp = _rev_db(tmp_path)
    _fill(dbp, bdays("2020-01-01", 85))
    con = sqlite3.connect(dbp)
    con.executemany("INSERT INTO idx VALUES(?,?,1000.0)", [(d, config.TR_INDEX) for d in bdays("2020-01-01", 85)])
    con.commit()
    con.close()
    problems = datacheck.run_check("twse", dbp, tmp_path / "out.md", end="2020-04-20", etf=False)
    assert [p for p in problems if p.startswith("revenue")] == ["revenue coverage 2020-02: 1/2", "revenue coverage 2020-03: 0/2"]
    assert "### 四、月營收涵蓋" in (tmp_path / "out.md").read_text(encoding="utf-8")


def test_tpex_revenue_coverage_reads_no_prices(tmp_path):
    con = _ro(_rev_db(tmp_path, market="tpex"))
    con.set_authorizer(lambda act, a, b, db_, src: sqlite3.SQLITE_DENY if (act == sqlite3.SQLITE_READ and b in
                       ("open", "high", "low", "close", "val", "sign", "chg")) else sqlite3.SQLITE_OK)
    assert len(datacheck.revenue_coverage(con, "2020-04-20")) > 0


def test_etf_table_has_a_price_column_with_not_found_years():
    e = pd.DataFrame({"data": [0.3352, -0.2137, 0.4864], "issuer": [0.3299, -0.2179, 0.4815]}, index=[2019, 2022, 2024])
    e["diff"] = e.data - e.issuer
    rows = [r for r in "\n".join(datacheck._etf_part(e)).splitlines() if r.startswith("| 20")]
    assert rows[0].endswith("| 未查到 | — |") and rows[1].endswith("| 未查到 | — |")
    assert rows[2].endswith("| 48.64% | +0.00 |")
    assert datacheck.PRICE_0050[2019] is None and datacheck.PRICE_0050[2022] is None
