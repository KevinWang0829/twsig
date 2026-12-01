"""The chart series of a ranking stock, computed on demand from a small slice of the listed database."""
import json
import sqlite3
import time

import numpy as np
import pytest
from helpers import bars, bdays, make_db

from twsig import config, panel
from twsig.daily import desk, series

N = 520
D = bdays("2018-01-01", N)
SINCE_AT = 150                     # the slice starts here; the chart (250 sessions) and its line fit after it
HALT = range(400, 412)             # 2003 does not trade on these sessions
EX_AT, XHALT_AT, XGAP_AT = 300, 350, 450


def _closes(seed, start):
    rng = np.random.default_rng(seed)
    return list(np.round(start * np.cumprod(1.0 + rng.normal(0.0005, 0.015, N)), 2))


def _rows():
    rows = bars("0050", D, [50.0 + 0.05 * i for i in range(N)])
    c1 = _closes(1, 100.0)
    r1 = bars("2001", D, c1)
    r1[EX_AT] = (D[EX_AT], "2001", c1[EX_AT], c1[EX_AT], c1[EX_AT], c1[EX_AT], 1000, 1e8, "X", None)
    c2 = _closes(2, 40.0)
    r2 = bars("2002", D, c2)
    o = c2[XHALT_AT - 1] * 1.03                       # an 'X' day without a record, within the limit: a halt resuming
    r2[XHALT_AT] = (D[XHALT_AT], "2002", o, max(o, c2[XHALT_AT]), min(o, c2[XHALT_AT]), c2[XHALT_AT], 1000, 1e8,
                    "X", None)
    o = c2[XGAP_AT - 1] * 0.7                         # one beyond the limit: today's open is the reference
    r2[XGAP_AT] = (D[XGAP_AT], "2002", o, max(o, c2[XGAP_AT]), min(o, c2[XGAP_AT]), c2[XGAP_AT], 1000, 1e8,
                   "X", None)
    c3 = _closes(3, 25.0)
    r3 = [r for i, r in enumerate(bars("2003", D, c3)) if i not in HALT]
    actions = [(D[EX_AT], "2001", "div", c1[EX_AT - 1], c1[EX_AT - 1] * 0.95)]
    return rows + r1 + r2 + r3 + bars("2004", D, _closes(4, 60.0)), actions


@pytest.fixture(scope="module")
def tw(tmp_path_factory):
    px, actions = _rows()
    rev = [(c, 2018, m, 100.0 * m) for c in ("2001", "2002") for m in range(1, 13)]
    margin = [(d, "2001", 1, 1, 1, 100 + i, 1) for i, d in enumerate(D)]
    dt = [(d, "2002", 10 + i) for i, d in enumerate(D)]
    idx = [(d, config.TR_INDEX, 1000.0 + i) for i, d in enumerate(D)]
    return make_db(tmp_path_factory.mktemp("ondemand"), px=px, actions=actions, rev=rev, margin=margin, dt=dt,
                   idx=idx, name="tw.db")


@pytest.fixture(scope="module")
def full(tw):
    return panel.load_panel(tw)


def _same(a, b):
    assert a["code"] == b["code"] and a["market"] == b["market"] and a["dates"] == b["dates"]
    for k in ("price", "line"):
        assert [v is None for v in a[k]] == [v is None for v in b[k]], k
        x = np.array([np.nan if v is None else v for v in a[k]])
        y = np.array([np.nan if v is None else v for v in b[k]])
        np.testing.assert_allclose(x, y, rtol=1e-12, equal_nan=True)


@pytest.mark.parametrize("code", ["2001", "2002", "2003", "2004"])
@pytest.mark.parametrize("at", [N - 1, 470, 405])
def test_a_slice_gives_the_full_panels_series(tw, full, code, at):
    d = D[at]
    since = D[at - 399]                                  # the 400 sessions `desk` reads
    small = series.slice_panel(tw, [code], d, since)
    assert code in small.codes and small.dates[0] == since and small.dates[-1] == d
    assert list(small.dates) == [x for x in full.dates if since <= x <= d]
    _same(series.one(small, code, d), series.one(full, code, d))


def test_the_slice_keeps_the_sessions_a_code_did_not_trade(tw, full):
    d = D[-1]
    small = series.slice_panel(tw, ["2003"], d, D[SINCE_AT])
    s = series.one(small, "2003", d)
    assert s["dates"] == [str(x) for x in full.dates[-250:]]
    k = s["dates"].index(D[HALT[0]])
    assert s["price"][k] == s["price"][k - 1]                       # carried through the halt


def test_the_windows_ex_dividend_and_x_days_are_inside_the_chart(tw, full):
    s = series.one(full, "2001", D[-1])
    assert D[EX_AT] in s["dates"] and D[XHALT_AT] in s["dates"] and D[XGAP_AT] in s["dates"]
    assert full.sign.loc[D[EX_AT], "2001"] == "X" and full.sign.loc[D[XHALT_AT], "2002"] == "X"


def test_the_one_known_difference_a_stock_halted_across_the_slice_start(tw, full):
    """No trade from before the slice start until a day inside it: None until that first trade."""
    d = D[-1]
    small = series.slice_panel(tw, ["2003"], d, D[HALT[3]])
    n = N - HALT[3]
    a, b = series.one(small, "2003", d, sessions=n), series.one(full, "2003", d, sessions=n)
    assert a["dates"] == b["dates"]
    k = a["dates"].index(D[HALT[-1] + 1])
    assert a["price"][:k] == [None] * k and all(v is not None for v in b["price"][:k])
    x, y = np.array(a["price"][k:]), np.array(b["price"][k:])
    np.testing.assert_allclose(x, y, rtol=1e-12)


def test_the_slice_copies_only_the_codes_rows(tw, full):
    d = D[-1]
    small = series.slice_panel(tw, ["2001", "2002"], d, D[SINCE_AT])
    assert sorted(small.rev.code.unique()) == ["2001", "2002"]
    np.testing.assert_array_equal(small.mbal[["2001", "2002"]].values, full.mbal.loc[small.dates, ["2001", "2002"]].values)
    np.testing.assert_array_equal(small.dtv[["2001", "2002"]].values, full.dtv.loc[small.dates, ["2001", "2002"]].values)
    assert small.idx.index.equals(small.dates) and small.idx.notna().all().all()


def test_the_slice_runs_the_unchanged_build_on_every_table_it_reads(tw, monkeypatch):
    import inspect
    import re
    calls = []
    real = panel._build

    def spy(con, asof, provisional=False):
        names = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        calls.append((asof, provisional, names, con.execute("PRAGMA database_list").fetchall()))
        return real(con, asof, provisional)
    monkeypatch.setattr(panel, "_build", spy)
    series.slice_panel(tw, ["2001"], D[-1], D[SINCE_AT], True)
    [(asof, prov, names, dbs)] = calls
    assert (asof, prov) == (D[-1], True) and [d[1] for d in dbs] == ["main"]     # detached
    read = set()
    for fn in (real, panel._market_tables):
        read |= set(re.findall(r"\bFROM\s+(\w+)", inspect.getsource(fn)))
    read |= set(re.findall(r"\bFROM\s+(\w+)", inspect.getsource(panel.db.market)))
    read |= set(re.findall(r"\bFROM\s+(\w+)", inspect.getsource(panel.db.complete_through)))
    assert read and read <= set(series.COPIED) == names, (read, names)


def test_a_table_not_copied_fails_loudly(tw, monkeypatch):
    monkeypatch.setattr(series, "COPIED", tuple(t for t in series.COPIED if t != "dt"))
    with pytest.raises(sqlite3.OperationalError, match="no such table: (main.)?dt"):
        series.slice_panel(tw, ["2001"], D[-1], D[SINCE_AT])


def test_the_slice_of_a_non_listed_database_is_none(tmp_path):
    otc = make_db(tmp_path, "tpex", px=bars("6488", D[:10], [10.0] * 10), name="otc.db")
    assert series.slice_panel(otc, ["6488"], D[9], None) is None


# ---- desk.series

def _home(tmp_path, date, provisional=False, stored=("2004",), ranking=("2001", "2002", "2003")):
    home = tmp_path / "home"
    day = home / "days" / date
    day.mkdir(parents=True)
    (day / "plan.json").write_text(json.dumps({"format": 1, "date": date, "provisional": provisional}),
                                   encoding="utf-8")
    (day / "series.json").write_text(json.dumps({"date": date, "series": {c: {"code": c, "stored": True}
                                                                        for c in stored}}), encoding="utf-8")
    (day / "ranking.json").write_text(json.dumps([{"code": c, "name": c, "ratio": 1.0, "rank_pct": 50.0,
                                                   "close": 1.0, "line_distance": 0.0} for c in ranking]),
                                      encoding="utf-8")
    return home


@pytest.fixture
def no_otc(tmp_path, monkeypatch):
    """The OTC database path raises when anything opens it."""
    otc = tmp_path / "tpex.db"
    otc.write_text("x", encoding="utf-8")
    monkeypatch.setattr(config, "TPEX_DB", otc)
    real = sqlite3.connect

    def guarded(target, *a, **kw):
        if "tpex" in str(target):
            raise AssertionError(f"opened {target}")
        return real(target, *a, **kw)
    monkeypatch.setattr(sqlite3, "connect", guarded)
    return otc


def test_desk_series_stored_on_demand_or_none(tw, full, tmp_path, monkeypatch, no_otc):
    monkeypatch.setattr(config, "TWSE_DB", tw)
    d = D[-1]
    home = _home(tmp_path, d)
    assert desk.series(home, "2004") == {"code": "2004", "stored": True}
    for code in ("2001", "2002", "2003"):
        _same(desk.series(home, code), series.one(full, code, d))
    assert desk.series(home, "0050") is None and desk.series(home, "9999") is None


def test_desk_series_of_a_provisional_list_ends_on_its_day(tw, tmp_path, monkeypatch, no_otc):
    import shutil
    from desk_helpers import set_complete
    db = tmp_path / "tw.db"
    shutil.copy(tw, db)
    set_complete(db, D[-2])
    monkeypatch.setattr(config, "TWSE_DB", db)
    final = desk.series(_home(tmp_path / "a", D[-1], provisional=False), "2001")
    prov = desk.series(_home(tmp_path / "b", D[-1], provisional=True), "2001")
    assert final["dates"][-1] == D[-2] and prov["dates"][-1] == D[-1]
    full = panel.load_panel(db, asof=D[-1], provisional=True)
    _same(prov, series.one(full, "2001", D[-1]))


def test_desk_series_is_null_without_a_listed_database(tmp_path, monkeypatch, no_otc):
    home = _home(tmp_path, D[-1])
    monkeypatch.setattr(config, "TWSE_DB", tmp_path / "none.db")
    assert desk.series(home, "2001") is None and not (tmp_path / "none.db").exists()
    (tmp_path / "bad.db").write_text("not a database" * 100, encoding="utf-8")
    monkeypatch.setattr(config, "TWSE_DB", tmp_path / "bad.db")
    assert desk.series(home, "2001") is None
    assert desk.series(home, "2004") == {"code": "2004", "stored": True}


def test_desk_series_refuses_an_unreadable_ranking(tw, tmp_path, monkeypatch):
    monkeypatch.setattr(config, "TWSE_DB", tw)
    home = _home(tmp_path, D[-1])
    (home / "days" / D[-1] / "ranking.json").write_text("{cut", encoding="utf-8")
    assert desk.series(home, "2004") == {"code": "2004", "stored": True}
    with pytest.raises(desk.Refused) as e:
        desk.series(home, "2001")
    assert "ranking.json" in e.value.problems[0]


def test_the_endpoint_answers_the_on_demand_series(tw, full, tmp_path, monkeypatch, no_otc):
    import threading
    from test_serve import NOW, TOKEN, Client
    from twsig import serve
    monkeypatch.setattr(config, "TWSE_DB", tw)
    home = _home(tmp_path, D[-1])
    server = serve.make_server(home, tmp_path / "anchor.jsonl", TOKEN, spawn=lambda u: None, now=lambda: NOW)
    t = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    t.start()
    try:
        cli = Client(server)
        r = cli.request("GET", f"/?key={TOKEN}", cookie=None)
        cli.cookie = r.header("Set-Cookie").split(";")[0]
        _same(cli.get("/api/series?code=2002"), series.one(full, "2002", D[-1]))
        assert cli.get("/api/series?code=2004") == {"code": "2004", "stored": True}
        assert cli.get("/api/series?code=9999") is None
        monkeypatch.setattr(config, "TWSE_DB", tmp_path / "none.db")
        assert cli.get("/api/series?code=2002") is None
        assert cli.request("GET", "/api/series").status == 400
    finally:
        server.shutdown()
        server.server_close()
        t.join(5)


# ---- real data (seed)

@pytest.mark.seed
@pytest.mark.skipif(not config.TWSE_DB.exists(), reason="data/tw.db missing")
def test_on_demand_series_equals_the_full_listed_panel(tmp_path, monkeypatch):
    from twsig.daily import candidates
    con = panel._open_ro(config.TWSE_DB)
    try:
        from twsig import db
        day = db.complete_through(con) or con.execute("SELECT MAX(date) FROM px").fetchone()[0]
    finally:
        con.close()
    P = panel.load_panel(config.TWSE_DB, asof=day)
    ranking = candidates.build(P, day, {}, watch=[])["ranking"]
    codes = [ranking[0]["code"], ranking[len(ranking) // 2]["code"], ranking[-1]["code"]]
    monkeypatch.setattr(config, "TPEX_DB", tmp_path / "no-otc.db")
    home = tmp_path / "home"
    d = home / "days" / day
    d.mkdir(parents=True)
    (d / "plan.json").write_text(json.dumps({"format": 1, "date": day, "provisional": False}), encoding="utf-8")
    (d / "series.json").write_text(json.dumps({"date": day, "series": {}}), encoding="utf-8")
    (d / "ranking.json").write_text(json.dumps(ranking), encoding="utf-8")
    for code in codes:
        t0 = time.perf_counter()
        got = desk.series(home, code)
        ms = (time.perf_counter() - t0) * 1000
        print(f"{code}: {ms:.0f} ms")
        want = series.one(P, code, day)
        assert got["dates"] == want["dates"] and got["dates"][-1] == day
        for k in ("price", "line"):
            x = np.array([np.nan if v is None else v for v in got[k]])
            y = np.array([np.nan if v is None else v for v in want[k]])
            np.testing.assert_allclose(x, y, rtol=1e-9, equal_nan=True)
    assert not (tmp_path / "no-otc.db").exists()


# ---- the market's chart (GET /api/market)

def test_the_market_chart_is_the_index_and_its_200_session_mean(tw, tmp_path, monkeypatch, no_otc):
    from twsig.signals import shock
    monkeypatch.setattr(config, "TWSE_DB", tw)
    at = 470
    out = desk.market_series(_home(tmp_path, D[at]))
    index = panel.load_index(tw, asof=D[at])[config.TR_INDEX].astype(float)
    assert out["date"] == D[at] and out["dates"] == [str(d) for d in index.index[-250:]]
    assert out["dates"][-1] == D[at] and len(out["dates"]) == desk.MARKET_SESSIONS
    np.testing.assert_allclose(out["price"], index.values[-250:], rtol=1e-12)
    np.testing.assert_allclose(out["line"], index.rolling(200).mean().values[-250:], rtol=1e-12)
    # the line is the one the daily state's "above the 200-session line" compares the index with
    above = shock.table(index).above200.values[-250:]
    assert [p > l for p, l in zip(out["price"], out["line"])] == [bool(a) for a in above]


def test_the_market_chart_has_no_line_before_200_sessions(tw, tmp_path, monkeypatch, no_otc):
    monkeypatch.setattr(config, "TWSE_DB", tw)
    out = desk.market_series(_home(tmp_path, D[210]))
    assert len(out["dates"]) == 211 and out["dates"][0] == D[0]
    assert out["line"][:199] == [None] * 199 and out["line"][199] is not None
    assert json.loads(json.dumps(out)) == out


def test_the_market_chart_is_none_without_a_list_a_database_or_an_index(tw, tmp_path, monkeypatch, no_otc):
    monkeypatch.setattr(config, "TWSE_DB", tw)
    assert desk.market_series(tmp_path / "empty") is None
    home = _home(tmp_path, D[-1])
    monkeypatch.setattr(config, "TR_INDEX", "no such index")
    assert desk.market_series(home) is None
    monkeypatch.undo()
    monkeypatch.setattr(config, "TWSE_DB", tmp_path / "none.db")
    assert desk.market_series(home) is None


def test_the_endpoint_answers_the_market_chart(tw, tmp_path, monkeypatch, no_otc):
    import threading
    from test_serve import NOW, TOKEN, Client
    from twsig import serve
    monkeypatch.setattr(config, "TWSE_DB", tw)
    home = _home(tmp_path, D[-1])
    server = serve.make_server(home, tmp_path / "anchor.jsonl", TOKEN, spawn=lambda u: None, now=lambda: NOW)
    t = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    t.start()
    try:
        cli = Client(server)
        r = cli.request("GET", f"/?key={TOKEN}", cookie=None)
        cli.cookie = r.header("Set-Cookie").split(";")[0]
        assert cli.get("/api/market") == desk.market_series(home)
    finally:
        server.shutdown()
