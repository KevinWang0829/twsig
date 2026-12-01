"""Acceptance on the real databases (design of the desk engine, Task 13; the desk's API, Task 11).

Following the daily list reproduces the registered backtest; the first list for a sample account's holdings as of the
close of 2026-11-27, directly and through first-time setup, one daily run and the local server; the candidates
and the ranking of that day come from the listed database only. Codes, counts and the account's own totals are
asserted; no statistic of OTC prices is computed or printed.
"""
import datetime
import http.client
import json
import re
import threading
from pathlib import Path

import numpy as np
import pytest

from twsig import config, ledger, panel, serve
from twsig import rules as rules_mod
from twsig.backtest import engine, market, spec
from twsig.daily import candidates, desk, inputs, plan, replay, run, state, view
from twsig.taipei import TAIPEI

seed = pytest.mark.skipif(not (config.TWSE_DB.exists() and config.TPEX_DB.exists()), reason="data/*.db missing")

DAY = "2026-11-27"                  # the close the sample holdings are given at (design section 四)
NEXT = "2026-11-30"
AT = "2026-11-28T08:00+08:00"
# a sample account: six listed stocks at their closes of that day, some cash and one other asset
HOLDINGS = [("2327", 100, 344.0), ("2313", 100, 184.5), ("2330", 10, 2180.0), ("2449", 100, 184.0),
            ("2348", 5, 52.4), ("1432", 2, 13.55)]
CASH = 30000
OTHER = 10000
TOTAL = sum(n * px for _, n, px in HOLDINGS) + CASH + OTHER      # 133339.1


@pytest.fixture(scope="module")
def real_market():
    P = panel.load_panel(config.TWSE_DB, asof=spec.ASOF)
    return market.build(P, panel.load_index(config.TWSE_DB, asof=spec.ASOF))   # as the `backtest` command does


@pytest.fixture(scope="module")
def listed_panel():
    return panel.load_panel(config.TWSE_DB, asof=DAY)


@pytest.mark.seed
@seed
@pytest.mark.parametrize("cfg", [
    engine.Config(share=0.2, exit_rule="MA60", rebuy=True, trend=True, seed=0),     # the main combination
    engine.Config(share=0.4, exit_rule="MA60", rebuy=True, trend=False, seed=0),
])
def test_following_the_list_reproduces_the_registered_backtest(real_market, cfg):
    a, b = engine.simulate(real_market, cfg), replay.follow(real_market, cfg)
    assert b["dates"] == a.dates and b["dates"][-1] == spec.ASOF
    np.testing.assert_allclose(b["value"], a.value, rtol=1e-9, atol=0)
    assert b["counts"] == {k: a.counts[k] for k in ("buys", "sells", "halts")}
    assert a.counts["buys"] > 0 and a.counts["sells"] > 0


def _user_events(path):
    """The sample account's opening ledger (holdings at the close of 2026-11-27, default settings)."""
    evs = [{"type": "open", "date": DAY, "lot": f"L{i + 1}", "code": c, "shares": n, "cost": px, "buy_date": None}
           for i, (c, n, px) in enumerate(HOLDINGS)]
    evs += [{"type": "cash", "date": DAY, "amount": CASH, "note": "cash"},
            {"type": "other", "date": DAY, "key": "00646", "name": "元大S&P500", "shares": None, "value": OTHER}]
    for ev in evs:
        ledger.append(path, ev, AT)
    return ledger.read(path)


@pytest.mark.seed
@seed
def test_first_plan_for_the_users_holdings(tmp_path, listed_panel):
    """Design section 四: holdings as of the close of 2026-11-27."""
    events = _user_events(tmp_path / "ledger.jsonl")
    bk = ledger.book(events, asof=DAY)
    assert bk["settings"] == ledger.DEFAULT_SETTINGS
    loaded = {}

    def load(path, asof=None, provisional=False):
        key = (str(path), asof, provisional)
        if key not in loaded:
            loaded[key] = listed_panel if key == (str(config.TWSE_DB), DAY, False) else \
                panel.load_panel(path, asof=asof, provisional=provisional)
        return loaded[key]

    rules_path = config.RULES_DIR / "rules.json"
    st = state.build(DAY, inputs.from_obj(ledger.inputs(bk)), rules_path, load=load)
    assert st["date"] == DAY and st["final"] is True
    assert [e["status"] for e in st["stocks"]] == ["ok"] * 6
    assert {e["market"] for e in st["stocks"]} == {"twse"}
    cands = candidates.build(listed_panel, DAY, candidates.names(config.TWSE_DB))
    p = plan.build(st, bk, cands, {}, rules_mod.load(rules_path))
    assert sorted(s["code"] for s in p["sells"]) == ["1432", "2313", "2327", "2330", "2348", "2449"]
    assert all(s["breached_at_entry"] for s in p["sells"])
    assert {s["code"] for s in p["sells"] if not s["tested"]} == {"1432", "2348"}
    assert p["slots"]["cap_reached"] and p["candidates"] == []
    assert p["totals"]["total"] == pytest.approx(TOTAL, abs=5)
    v = view.build(p, ledger.book(events), NEXT)
    core = [i for i in v["items"] if i["id"] == "core"][0]
    assert core["action"] == "buy" and 120000 < core["amount"] < 124000
    assert sorted(i["code"] for i in v["items"] if i["action"] == "sell") == sorted(c for c, _, _ in HOLDINGS)
    assert v["allocation"]["after"]["stocks"] == 0
    assert v["allocation"]["after"]["other"] == pytest.approx(OTHER / TOTAL, abs=0.01)


@pytest.mark.seed
@seed
def test_candidates_and_ranking_come_from_the_listed_database_only(listed_panel):
    c = candidates.build(listed_panel, DAY, candidates.names(config.TWSE_DB))
    assert c["entry"] == [] and len(c["ranking"]) == 496      # no new candidate on 2026-11-27; 496 with a ratio
    assert sum(1 for r in c["ranking"] if r["ratio"] >= 1.0) == 123
    assert listed_panel.market == "twse" and all(r["code"] in listed_panel.codes for r in c["ranking"])


NOW = datetime.datetime(2026, 11, 28, 8, 0, tzinfo=TAIPEI)        # the morning after the list day, Taipei time
PAYLOAD = {"cash": CASH,
           "holdings": [{"code": c, "shares": n, "cost": px, "buy_date": None} for c, n, px in HOLDINGS],
           "others": [{"key": "00646", "name": "元大S&P500", "shares": None, "value": OTHER}]}


def never(update):
    raise AssertionError("the acceptance never starts a daily run from the server")


def get(srv, path):
    """GET `path` from the running server with its key, as a page would; the JSON answer of a 200."""
    port = srv.server_address[1]
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    try:
        conn.request("GET", path, headers={"Host": f"127.0.0.1:{port}", "Cookie": "twsig=k"})
        r = conn.getresponse()
        data = r.read()
    finally:
        conn.close()
    assert r.status == 200, (path, r.status, data)
    return json.loads(data.decode("utf-8"))


@pytest.mark.seed
@seed
def test_first_day_through_the_local_server(tmp_path):
    """Design section 四 once more, this time through setup, one run and the server."""
    if desk.list_day() != DAY:
        pytest.skip("the databases have moved past the pinned day 2026-11-27")
    home, anc = tmp_path / "home", tmp_path / "anchor" / "anchor.jsonl"
    lines = desk.setup(home, PAYLOAD, NOW, DAY)
    assert [x["type"] for x in lines] == ["cash"] + ["open"] * 6 + ["other"] and {x["date"] for x in lines} == {DAY}
    st = run.run(home, anc, NOW, do_update=False)
    assert st["ledger"] == "ok" and st["current"] is not None and st["scorecard"] is True
    assert st["current"] == {"date": DAY, "kind": "provisional"}       # before the rule file's decision day
    srv = serve.make_server(home, anc, "k", spawn=never, now=lambda: NOW)
    t = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    t.start()
    try:
        v = get(srv, "/api/view")
        sells = sorted(i["code"] for i in v["items"] if i["id"].startswith("sell:"))
        assert sells == ["1432", "2313", "2327", "2330", "2348", "2449"]
        core = [i for i in v["items"] if i["id"] == "core"][0]
        assert core["action"] == "buy" and core["shares"] == 1328
        sc = get(srv, "/api/scorecard")
        assert sc["date"] == DAY and sc["account"]["dates"] == [DAY]
        assert sc["account"]["value"][0] == pytest.approx(TOTAL, abs=1)
        assert sc["account"]["benchmark"][0] == sc["account"]["value"][0]
        r = get(srv, "/api/rules")
        assert len(r["combos"]) == 6 and r["main"]["passed"] is False
        assert get(srv, "/api/setup") == {"needed": False, "list_day": desk.list_day(), "today": "2026-11-28"}
        assert get(srv, "/api/status") == st
    finally:
        srv.shutdown()
        srv.server_close()
        t.join(5)
    assert not t.is_alive()


def fetch(srv, path, cookie=True):
    """GET `path` from the running server (with its key when `cookie`): status, Content-Type and body."""
    port = srv.server_address[1]
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    try:
        conn.request("GET", path, headers={"Host": f"127.0.0.1:{port}", **({"Cookie": "twsig=k"} if cookie else {})})
        r = conn.getresponse()
        return r.status, r.getheader("Content-Type") or "", r.read()
    finally:
        conn.close()


@pytest.mark.seed
@seed
def test_the_page_files_are_served_with_the_real_first_day(tmp_path):
    """The pages (app/web) and the engine's answers they read, on the sample account's first day."""
    if desk.list_day() != DAY:
        pytest.skip("the databases have moved past the pinned day 2026-11-27")
    web = Path(__file__).resolve().parent.parent / "app" / "web"
    home, anc = tmp_path / "home", tmp_path / "anchor" / "anchor.jsonl"
    desk.setup(home, PAYLOAD, NOW, DAY)
    st = run.run(home, anc, NOW, do_update=False)
    assert st["current"] == {"date": DAY, "kind": "provisional"}
    srv = serve.make_server(home, anc, "k", web_dir=web, spawn=never, now=lambda: NOW)
    t = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    t.start()
    try:
        status, ctype, body = fetch(srv, "/")
        assert status == 200 and ctype.split(";")[0] == "text/html"
        index = body.decode("utf-8")
        assert index == (web / "index.html").read_text(encoding="utf-8")
        refs = [r for r in re.findall(r"""(?:href|src)="([^"]+)\"""", index) if not r.startswith("#")]
        assert "js/app.js" in refs and "css/app.css" in refs
        for ref in refs:
            status, _, data = fetch(srv, "/" + ref)
            assert status == 200 and data == (web / ref).read_bytes(), ref
        v = get(srv, "/api/view")
        sells = sorted(i["code"] for i in v["items"] if i["id"].startswith("sell:"))
        assert sells == ["1432", "2313", "2327", "2330", "2348", "2449"]
        core = [i for i in v["items"] if i["id"] == "core"][0]
        assert core["action"] == "buy" and core["shares"] == 1328
        setup = get(srv, "/api/setup")
        assert setup == {"needed": False, "list_day": DAY, "today": "2026-11-28"}
    finally:
        srv.shutdown()
        srv.server_close()
        t.join(5)
    assert not t.is_alive()
