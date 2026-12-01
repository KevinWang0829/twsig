import sqlite3

import pandas as pd
import pytest
import targets
from helpers import assert_no_lookahead, cached_panel, make_db

from twsig import config, db, panel
from twsig.panel import load_panel


def days(start, n):
    return list(pd.bdate_range(start, periods=n).strftime("%Y-%m-%d"))


def px(date, code, close, open=None, high=None, low=None, sign="", chg=0.0, val=1e8, vol=1000):
    open = close if open is None else open
    high = max(open, close) if high is None else high
    low = min(open, close) if low is None else low
    return (date, code, open, high, low, close, vol, val, sign, chg)


# --- adjusted returns ---------------------------------------------------------------------

def test_ordinary_day_uses_exchange_change(tmp_path):
    P = load_panel(make_db(tmp_path, px=[px("2020-01-02", "1101", 100),
                                         px("2020-01-03", "1101", 105, sign="+", chg=5)]))
    assert P.ret.loc["2020-01-03", "1101"] == pytest.approx(0.05)
    assert P.adj.loc["2020-01-03", "1101"] / P.adj.loc["2020-01-02", "1101"] == pytest.approx(1.05)


def test_split_absorbed_by_exchange_change(tmp_path):
    d1, d2 = days("2025-06-17", 2)
    P = load_panel(make_db(tmp_path, px=[px(d1, "1101", 188.65),
                                         px(d2, "1101", 47.57, open=47.5, sign="+", chg=0.41)]))
    assert P.ret.loc[d2, "1101"] == pytest.approx(47.57 / 47.16 - 1)
    assert P.adj_open.loc[d2, "1101"] == pytest.approx(P.adj.loc[d1, "1101"] * 47.5 / 47.16)


@pytest.mark.parametrize("chg", [0.0, None, 7.0])
def test_x_day_with_reference_price(tmp_path, chg):
    d1, d2 = days("2020-07-01", 2)
    P = load_panel(make_db(tmp_path, px=[px(d1, "1101", 100), px(d2, "1101", 97, open=96, sign="X", chg=chg)],
                           actions=[(d2, "1101", "div", 100, 96)]))
    assert P.ret.loc[d2, "1101"] == pytest.approx(97 / 96 - 1)
    assert not P.unknown_ref.loc[d2, "1101"]


def test_x_day_halt_resume_within_limit(tmp_path):
    d = days("2020-03-02", 7)
    rows = [px(x, "1102", 50) for x in d] + [px(d[0], "1101", 100), px(d[6], "1101", 105, open=104, sign="X")]
    P = load_panel(make_db(tmp_path, px=rows))
    assert P.ret.loc[d[6], "1101"] == pytest.approx(0.05) and not P.unknown_ref.loc[d[6], "1101"]
    assert P.ret.loc[d[1]:d[5], "1101"].isna().all()
    assert (P.adj.loc[d[1]:d[5], "1101"] == P.adj.loc[d[0], "1101"]).all()
    assert P.n_unknown_ref == 0


def test_x_day_unknown_reference(tmp_path):
    d1, d2 = days("2020-03-02", 2)
    rows = [px(d1, "1101", 100), px(d2, "1101", 31, open=30, sign="X"),
            px(d2, "1102", 51, open=50, sign="X")]          # first day of 1102: no previous close
    P = load_panel(make_db(tmp_path, px=rows))
    assert P.ret.loc[d2, "1101"] == pytest.approx(31 / 30 - 1) and P.n_unknown_ref == 1
    assert P.unknown_ref.loc[d2, "1101"] and not P.unknown_ref.loc[d2, "1102"]
    assert P.ret.loc[d2, "1102"] == pytest.approx(51 / 50 - 1)


def test_x_day_gap_beyond_old_limit(tmp_path):
    # before 2015-06-01 the limit is 7%: an 8% gap with no record is an unknown reference
    d1, d2 = days("2014-03-03", 2)
    P = load_panel(make_db(tmp_path, px=[px(d1, "1101", 100), px(d2, "1101", 109, open=108, sign="X")]))
    assert P.unknown_ref.loc[d2, "1101"] and P.ret.loc[d2, "1101"] == pytest.approx(109 / 108 - 1)


def test_delisted_price_is_carried_forward(tmp_path):
    d = days("2020-03-02", 6)
    rows = ([px(x, "1101", 100 + i, sign="+" if i else "", chg=1 if i else 0) for i, x in enumerate(d[:3])]
            + [px(x, "1102", 50) for x in d] + [px(x, "1103", 20) for x in d[2:]])
    P = load_panel(make_db(tmp_path, px=rows))
    assert P.adj.loc[d[5], "1101"] == P.adj.loc[d[2], "1101"] and not P.traded.loc[d[5], "1101"]
    assert pd.isna(P.adj_open.loc[d[5], "1101"]) and P.traded.loc[d[2], "1101"]
    assert P.adj.loc[:d[1], "1103"].isna().all() and P.adj.loc[d[2], "1103"] == 1.0


# --- limit-up / limit-down ------------------------------------------------------------------

def test_limit_up_thresholds(tmp_path):
    d0, d1, d2 = "2015-05-28", "2015-05-29", "2015-06-01"
    rows = [px(d0, c, 100) for c in ("1101", "1102", "1103", "1104", "1105")]
    rows += [px(d1, "1101", 106.5, open=106.5, sign="+", chg=6.5),                  # 7% era, locked
             px(d1, "1102", 106.5, high=107, low=101, sign="+", chg=6.5),          # close below high
             px(d1, "1103", 100), px(d1, "1104", 100), px(d1, "1105", 100)]
    rows += [px(d2, "1103", 106.5, high=106.5, low=101, sign="+", chg=6.5),        # 10% era: not enough
             px(d2, "1104", 109.5, high=109.5, low=101, sign="+", chg=9.5),
             px(d2, "1105", 90.5, open=90.5, sign="-", chg=9.5)]
    P = load_panel(make_db(tmp_path, px=rows))
    assert P.lu.loc[d1, "1101"] and P.locked_up.loc[d1, "1101"]
    assert not P.lu.loc[d1, "1102"]
    assert not P.lu.loc[d2, "1103"]
    assert P.lu.loc[d2, "1104"] and not P.locked_up.loc[d2, "1104"]
    assert P.ld.loc[d2, "1105"] and P.locked_dn.loc[d2, "1105"] and not P.lu.loc[d2, "1105"]
    assert P.lu.values.sum() == 2 and P.ld.values.sum() == 1


# --- universe -----------------------------------------------------------------------------

def test_universe(tmp_path):
    d = days("2020-03-02", 21)
    rows = []
    for x in d:
        rows += [px(x, "1101", 12, val=4e7), px(x, "1102", 9.9, val=4e7), px(x, "1103", 12, val=2e7),
                 px(x, "0050", 12, val=4e7), px(x, "9105", 12, val=4e7), px(x, "1106", 12, val=3e7)]
    rows += [px(x, "1104", 12, val=4e7) for x in d[7:]]          # 13 days by d[19], 14 by d[20]
    rows += [px(x, "1105", 12, val=4e7) for x in d[6:]]          # 14 days by d[19], 15 by d[20]
    rows += [px(x, "1107", 12, val=4e7) for x in d[:19] + d[20:]]  # no trade on d[19]
    P = load_panel(make_db(tmp_path, px=rows))
    u = P.univ.loc[d[19]]
    assert u["1101"] and u["1106"]
    assert not (u["1102"] or u["1103"] or u["0050"] or u["9105"] or u["1104"] or u["1105"] or u["1107"])
    assert P.univ.loc[d[20], "1105"] and not P.univ.loc[d[20], "1104"]
    assert not P.univ.loc[d[13], "1101"] and P.univ.loc[d[14], "1101"]     # needs 15 days of history


# --- as-of truncation ---------------------------------------------------------------------

def rich_db(tmp_path):
    d = days("2020-01-02", 30)
    rows = []
    for i, x in enumerate(d):
        rows.append(px(x, "1101", 50 + i, sign="+" if i else "", chg=1 if i else 0, val=4e7))
        if i not in (8, 9, 10):                                   # halted d8..d10
            rows.append(px(x, "1102", 30, val=5e7))
        if i < 12:                                                # delisted after d11
            rows.append(px(x, "1103", 15, val=6e7))
        if i >= 20:                                               # listed at d20
            rows.append(px(x, "1104", 40, val=9e7))
        rows.append(px(x, "2330", 11 + (i % 3), sign=("+", "-", "+")[i % 3] if i else "", chg=1 if i else 0, val=1e9))
    rows = [r for r in rows if not (r[1] == "1101" and r[0] in (d[5], d[18]))]
    rows += [px(d[5], "1101", 54, open=53, sign="X", chg=0.0), px(d[18], "1101", 30, open=29, sign="X", chg=0.0)]
    acts = [(d[5], "1101", "div", 54, 53)]                        # d18: no record, gap beyond the limit
    margin = [(x, "1101", 1, 1, 1, 100 + i, 5) for i, x in enumerate(d)]
    dt = [(x, "2330", 1000 + i) for i, x in enumerate(d)]
    idx = [(x, config.TR_INDEX, 1000.0 + i) for i, x in enumerate(d)]
    mm = [(x, "融資(交易單位)", 1, 10 + i) for i, x in enumerate(d)]
    rev = [("1101", 2019, 12, 1.0), ("1101", 2020, 1, 2.0)]
    return d, make_db(tmp_path, px=rows, actions=acts, margin=margin, dt=dt, idx=idx, rev=rev, margin_mkt=mm)


WIDE = ("open", "high", "low", "close", "vol", "val", "sign", "chg", "ret", "adj", "adj_open", "mbal", "dtv",
        "traded", "lu", "ld", "locked_up", "locked_dn", "univ", "unknown_ref")


def test_asof_truncation_matches_full_load(tmp_path):
    d, dbp = rich_db(tmp_path)
    full = load_panel(dbp)
    for cut_at in (d[5], d[9], d[15], d[25]):
        cut = load_panel(dbp, asof=cut_at)
        assert list(cut.dates) == d[:d.index(cut_at) + 1]
        assert set(cut.codes) == {"1101", "1102", "1103", "2330"} | ({"1104"} if cut_at >= d[20] else set())
        for name in WIDE:
            pd.testing.assert_frame_equal(getattr(cut, name), getattr(full, name).loc[:cut_at, cut.codes], obj=name)
        pd.testing.assert_frame_equal(cut.idx, full.idx.loc[:cut_at])
        pd.testing.assert_frame_equal(cut.mkt_margin, full.mkt_margin.loc[:cut_at])
    assert full.n_unknown_ref == 1 and full.unknown_ref.loc[d[18], "1101"]
    assert load_panel(dbp, asof=d[17]).n_unknown_ref == 0
    assert full.univ.loc[d[25]].sum() == 3


def test_asof_between_trading_days(tmp_path):
    d, dbp = rich_db(tmp_path)
    P = load_panel(dbp, asof="2020-01-04")                       # a Saturday
    assert list(P.dates) == d[:2]


def test_no_lookahead_helper(tmp_path):
    d, dbp = rich_db(tmp_path)
    for fn in (lambda P: P.ret, lambda P: P.adj, lambda P: P.adj_open, lambda P: P.univ,
               lambda P: P.unknown_ref, lambda P: P.idx[config.TR_INDEX]):
        assert_no_lookahead(fn, dbp, d)


def test_no_lookahead_helper_catches_future_use(tmp_path):
    d, dbp = rich_db(tmp_path)
    with pytest.raises(AssertionError):
        assert_no_lookahead(lambda P: P.adj.shift(-1), dbp, d[5:7])
    with pytest.raises(AssertionError):                          # normalised on the last date
        assert_no_lookahead(lambda P: P.adj / P.adj.iloc[-1], dbp, d[5:7])


def test_revenue_published_on_the_11th(tmp_path):
    d, dbp = rich_db(tmp_path)
    assert load_panel(dbp, asof="2020-01-10").rev.empty
    r = load_panel(dbp, asof="2020-01-13").rev                   # Dec 2019 out since Jan 11
    assert list(zip(r.ryear, r.rmonth)) == [(2019, 12)]
    assert list(r.columns) == ["code", "ryear", "rmonth", "revenue"]
    assert len(load_panel(dbp).rev) == 2


def test_other_tables(tmp_path):
    d, dbp = rich_db(tmp_path)
    P = load_panel(dbp)
    assert P.mbal.loc[d[3], "1101"] == 103 and pd.isna(P.mbal.loc[d[3], "2330"])
    assert P.dtv.loc[d[4], "2330"] == 1004
    assert P.idx.loc[d[2], config.TR_INDEX] == 1002.0
    assert P.mkt_margin.loc[d[2], "融資(交易單位)"] == 12
    assert P.market == "twse" and isinstance(P.dates, pd.Index) and P.dates[0] == d[0]


# --- OTC firewall -------------------------------------------------------------------------

def otc_rows():
    d = days("2020-01-02", 3)
    return d, [px(d[0], "6488", 100), px(d[1], "6488", 102, sign="+", chg=2), px(d[2], "6488", 101, sign="X", chg=None)]


def test_otc_locked(tmp_path, monkeypatch):
    d, rows = otc_rows()
    dbp = make_db(tmp_path, market="tpex", px=rows)
    monkeypatch.setattr(config, "OTC_REGISTRATION", tmp_path / "missing.md")
    with pytest.raises(panel.OtcLocked):
        load_panel(dbp)
    (tmp_path / "missing.md").write_text("x")
    assert load_panel(dbp).market == "tpex"


def test_otc_index_and_market_margin_come_from_twse(tmp_path, monkeypatch):
    d, rows = otc_rows()
    dbp = make_db(tmp_path, market="tpex", px=rows)
    twse_db = make_db(tmp_path, market="twse", name="tw.db",
                      idx=[(x, config.TR_INDEX, 1000.0 + i) for i, x in enumerate(d + ["2020-01-07"])],
                      margin_mkt=[(x, "融資(交易單位)", 1, 10 + i) for i, x in enumerate(d)])
    (tmp_path / "reg.md").write_text("x")
    monkeypatch.setattr(config, "OTC_REGISTRATION", tmp_path / "reg.md")
    monkeypatch.setattr(config, "TWSE_DB", twse_db)
    P = load_panel(dbp, asof=d[1])
    assert list(P.idx.index) == d[:2] and P.idx.loc[d[1], config.TR_INDEX] == 1001.0
    assert P.mkt_margin.loc[d[1], "融資(交易單位)"] == 11
    monkeypatch.setattr(config, "TWSE_DB", tmp_path / "absent.db")
    P = load_panel(dbp)
    assert P.idx.empty and P.mkt_margin.empty and list(P.idx.index) == d
    assert not (tmp_path / "absent.db").exists()


def test_build_skips_the_firewall(tmp_path, monkeypatch):
    d, rows = otc_rows()
    dbp = make_db(tmp_path, market="tpex", px=rows)
    monkeypatch.setattr(config, "OTC_REGISTRATION", tmp_path / "missing.md")
    monkeypatch.setattr(config, "TWSE_DB", tmp_path / "absent.db")
    con = db.connect(dbp, "tpex")
    try:
        P = panel._build(con, None)
    finally:
        con.close()
    assert list(P.codes) == ["6488"] and P.market == "tpex"


def test_load_panel_does_not_write(tmp_path):
    d, dbp = rich_db(tmp_path)
    before = dbp.read_bytes()
    load_panel(dbp)
    assert dbp.read_bytes() == before
    with pytest.raises(Exception):
        load_panel(tmp_path / "nothing.db")
    assert not (tmp_path / "nothing.db").exists()


# --- seed: reproduce the spike on data/tw.db ---------------------------------------------

@pytest.fixture(scope="module")
def S():
    return cached_panel(config.TWSE_DB, asof=config.SPIKE_ASOF)


def year_return(a, y):
    a = a.dropna()
    last = lambda yr: a[(a.index >= f"{yr}-01-01") & (a.index <= f"{yr}-12-31")].iloc[-1]
    return last(y) / last(y - 1) - 1


@pytest.mark.seed
@pytest.mark.skipif(not config.TWSE_DB.exists(), reason="data/tw.db missing")
class TestSeed:
    def test_shape(self, S):
        assert (len(S.dates), len(S.codes), S.n_unknown_ref) == targets.SHAPE
        assert S.dates[-1] == config.SPIKE_ASOF and S.market == "twse"

    def test_0050_split_day(self, S):
        day, r, tol = targets.RET_0050_SPLIT
        assert S.ret.loc[day, "0050"] == pytest.approx(r, abs=tol)

    def test_yageo(self, S):
        t = targets.YAGEO
        assert S.adj.loc[t["date"], t["code"]] == pytest.approx(t["adj"], abs=t["adj_tol"])
        assert S.ret.loc[t["date"], t["code"]] == pytest.approx(t["ret"], abs=t["ret_tol"])

    def test_universe_counts(self, S):
        for day, n in targets.UNIV_COUNTS.items():
            assert int(S.univ.loc[day].sum()) == n

    def test_limit_counts(self, S):
        t = targets.LIMIT_COUNTS
        u = S.univ.loc[t["date"]]
        assert int((S.lu.loc[t["date"]] & u).sum()) == t["lu"]
        assert int((S.ld.loc[t["date"]] & u).sum()) == t["ld"]

    def test_0050_calendar_years(self, S):
        a = S.adj["0050"]
        for y, r in targets.YEAR_0050.items():
            assert year_return(a, y) == pytest.approx(r, abs=targets.YEAR_TOL)

    def test_no_lookahead_on_real_data(self):
        # the spike cut (2026-11-24) against the full load, which now runs past it
        assert cached_panel(config.TWSE_DB).dates[-1] > config.SPIKE_ASOF
        for fn in (lambda P: P.ret, lambda P: P.adj, lambda P: P.adj_open, lambda P: P.univ,
                   lambda P: P.lu, lambda P: P.ld, lambda P: P.unknown_ref):
            assert_no_lookahead(fn, config.TWSE_DB, [config.SPIKE_ASOF])


# --- F6: a TPEx no-trade row (sign 'X', no close) is not an unknown reference ---------------
def test_otc_no_trade_row_is_not_an_unknown_reference(tmp_path, monkeypatch):
    d = days("2020-01-02", 3)
    no_trade = (d[1], "6488", None, None, None, None, 0, 0, "X", None)        # as tpex.parse_prices stores it
    rows = [px(d[0], "6488", 100), no_trade, px(d[2], "6488", 101, sign="+", chg=1),
            px(d[0], "6489", 100), px(d[1], "6489", 121, open=120, sign="X", chg=None)]   # a real unknown
    dbp = make_db(tmp_path, market="tpex", px=rows)
    monkeypatch.setattr(config, "TWSE_DB", tmp_path / "absent.db")
    con = db.connect(dbp, "tpex")
    try:
        P = panel._build(con, None)
    finally:
        con.close()
    assert not P.unknown_ref.loc[d[1], "6488"]
    assert P.unknown_ref.loc[d[1], "6489"] and P.n_unknown_ref == 1


# --- F8: the firewall locks every market other than twse ----------------------------------
def test_unexpected_market_is_locked(tmp_path, monkeypatch):
    d, rows = otc_rows()
    dbp = make_db(tmp_path, market="tpex", px=rows)
    con = db.connect(dbp, "tpex")
    con.execute("UPDATE meta SET value='TPEx ' WHERE key='market'")
    con.commit()
    con.close()
    monkeypatch.setattr(config, "OTC_REGISTRATION", tmp_path / "missing.md")
    monkeypatch.setattr(config, "TWSE_DB", tmp_path / "absent.db")
    with pytest.raises(panel.OtcLocked):
        load_panel(dbp)
    (tmp_path / "missing.md").write_text("x")
    assert load_panel(dbp).market == "TPEx "


# --- complete_through / load_index ------------------------------------------------------------

def _ct_db(tmp_path, complete=None, extra_idx=()):
    d = days("2020-03-02", 5)
    rows = []
    for c in ("2330", "1101"):
        rows += [px(x, c, 100 + i) for i, x in enumerate(d)]
    path = make_db(tmp_path, px=rows, idx=list(extra_idx))
    if complete:
        con = sqlite3.connect(path)
        con.execute("INSERT INTO meta VALUES('complete_through', ?)", (complete,))
        con.commit()
        con.close()
    return path, d


def test_load_panel_cuts_at_complete_through(tmp_path):
    path, d = _ct_db(tmp_path, complete=None)
    assert load_panel(path).dates[-1] == d[4]                     # no meta key: as before
    (tmp_path / "x").mkdir()
    path, d = _ct_db(tmp_path / "x", complete="2020-03-04")
    P = load_panel(path)
    assert P.dates[-1] == "2020-03-04" and P.complete_through == "2020-03-04" and P.provisional is False
    assert load_panel(path, asof="2020-03-03").dates[-1] == "2020-03-03"
    Q = load_panel(path, provisional=True)
    assert Q.dates[-1] == d[4] and Q.provisional is True and Q.complete_through == "2020-03-04"


def test_complete_through_cuts_revenue_publication(tmp_path):
    d = days("2020-03-02", 5)
    path = make_db(tmp_path, px=[px(x, "2330", 100) for x in d],
                   rev=[("2330", 2020, 1, 5.0), ("2330", 2020, 2, 6.0)])   # month 2 is public from 2020-03-11
    con = sqlite3.connect(path)
    con.execute("INSERT INTO meta VALUES('complete_through', '2020-03-04')")
    con.commit()
    con.close()
    assert list(load_panel(path).rev.rmonth) == [1]
    assert list(load_panel(path, asof="2020-03-31").rev.rmonth) == [1]


def test_load_index_keeps_rows_before_first_price_day(tmp_path):
    path, d = _ct_db(tmp_path, extra_idx=[("2005-01-03", config.TR_INDEX, 1000.0), ("2020-03-02", config.TR_INDEX, 2000.0)])
    ix = panel.load_index(path)
    assert list(ix.index) == ["2005-01-03", "2020-03-02"]
    assert list(ix.columns) == [config.TR_INDEX]
    assert list(panel.load_index(path, asof="2010-01-01").index) == ["2005-01-03"]


def test_otc_index_is_cut_at_the_twse_complete_through(tmp_path, monkeypatch):
    d = days("2020-01-02", 5)
    dbp = make_db(tmp_path, market="tpex", px=[px(x, "6488", 100 + i) for i, x in enumerate(d)])
    twse_db = make_db(tmp_path, market="twse", name="tw.db",
                      idx=[(x, config.TR_INDEX, 1000.0 + i) for i, x in enumerate(d)],
                      margin_mkt=[(x, "融資(交易單位)", 1, 10 + i) for i, x in enumerate(d)])
    for path, day in ((dbp, d[-1]), (twse_db, d[2])):
        con = sqlite3.connect(path)
        con.execute("INSERT INTO meta VALUES('complete_through', ?)", (day,))
        con.commit()
        con.close()
    (tmp_path / "reg.md").write_text("x")
    monkeypatch.setattr(config, "OTC_REGISTRATION", tmp_path / "reg.md")
    monkeypatch.setattr(config, "TWSE_DB", twse_db)
    P = load_panel(dbp)
    assert list(P.dates) == d
    assert P.idx[config.TR_INDEX].loc[d[:3]].notna().all() and P.idx[config.TR_INDEX].loc[d[3:]].isna().all()
    assert P.mkt_margin["融資(交易單位)"].loc[d[3:]].isna().all()
    Q = load_panel(dbp, provisional=True)
    assert Q.idx[config.TR_INDEX].notna().all()
