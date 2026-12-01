"""The demo scenarios the app's pages are drawn and tested on: each has what its pages need, the fixtures are
exactly what the engine gives, and the demo command serves the pages on a scenario."""
import http.client
import json
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest
import web_demo
from desk_helpers import PYTHONPATH_SRC

from twsig import config, taipei

KEYS = {"scenario", "now", "today", "series", "problems", *web_demo.GETS}


def lots(s):
    return {lot["code"] for lot in s["/api/book"]["lots"]}


def plan_sells(s):
    return {r["code"]: r for r in s["/api/day"]["plan"]["sells"]}


def check_setup(s):
    assert s["/api/setup"]["needed"] is True
    assert s["/api/setup"]["list_day"] is not None
    assert s["/api/view"] is None


def check_first(s):
    v, bk = s["/api/view"], s["/api/book"]
    held = lots(s)
    assert len(held) == 6 and "0050" not in held
    assert set(plan_sells(s)) == held                                  # every holding is below its line
    assert bk["cash"] > 0
    assert len(bk["others"]) == 1
    sells = [i for i in v["items"] if i["action"] == "sell"]
    assert sorted(i["code"] for i in sells) == sorted(held) and all(i["reason"] == "exit" for i in sells)
    assert [i["id"] for i in v["items"]] == [f"sell:{c}" for c in sorted(held)] + ["core"]   # sells in code order
    assert v["items"][-1]["action"] == "buy"
    assert any(i["tested"] is False for i in sells)                    # one of them out of the tested universe
    assert v["has_sells"] is True


def check_acted(s):
    v = s["/api/view"]
    rows = plan_sells(s)
    sold = [x for x in v["done"] if x.startswith("sell:")]
    assert sold and all(x[5:] in rows for x in sold)                    # a listed sale recorded as filled
    assert v["skipped"] and all(x[5:] in rows for x in v["skipped"])     # a listed sale skipped for this list
    items = {i["id"] for i in v["items"]}
    changed = [x["code"] for x in v["issues"] if x["status"] == "changed_since_plan"]
    assert changed and all(f"sell:{c}" in items for c in changed)       # a lot voided and entered again
    late_idea = [x["code"] for x in v["issues"] if x["status"] == "no_price"]
    assert late_idea and late_idea[0] in {i["code"] for i in s["/api/book"]["ideas"]}
    assert any(p["code"] == late_idea[0] and p["kind"] == "idea" for p in s["/api/book"]["picks"])
    # that pick is in the scorecard of the run made after it, with no return (no panel has the code)
    assert any(i["type"] == "buy" and i["code"] == late_idea[0] and i["since"]["stock"] is None
               and i["since"]["beat"] is None for i in s["/api/scorecard"]["items"])
    assert sum(1 for i in v["items"] if i["action"] == "sell") >= 2


def check_week(s):
    v, bk, sc, day = s["/api/view"], s["/api/book"], s["/api/scorecard"], s["/api/day"]
    rows = plan_sells(s)
    # a holding broke its line on the list's own day and is to be sold
    assert any(i["action"] == "sell" and i["reason"] == "exit" and i["signal_date"] == v["plan_date"]
               for i in v["items"])
    # a holding with nothing to do
    assert any(c != "0050" and c not in rows and c not in bk["managed"] for c in lots(s))
    assert "0050" in lots(s)
    # a stock sold and inside its buy-back window
    sold = {x["code"] for x in bk["sold"]}
    assert any(x["role"] == "sold" and x["code"] in sold and x["rebuy"]["window_open"] for x in day["state"]["stocks"])
    # more new candidates than slots: one can be ticked by the user and none is ticked automatically
    entries = [c for c in v["candidates"] if c["kind"] == "entry"]
    assert len(entries) > day["plan"]["slots"]["entry_slots"] >= 1
    assert any(c["can_pick"] and not c["auto"] for c in v["candidates"])
    # an idea not bought, with its return since
    assert any(not i["bought"] and i["since"] is not None for i in sc["ideas"])
    # a purchase ticked for an earlier list, still waiting
    assert any(i["action"] == "buy" and i["sessions_left"] is not None for i in v["items"])
    assert len(s["/api/actions"]) >= 1
    items = sc["items"]
    assert any(i["type"] == "sell" and i["status"] == "done" and i["sessions_late"] == 1 for i in items)
    assert any(i["type"] == "sell" and i["skips"] == 1 for i in items)
    assert any(i["type"] == "sell" and i["status"] == "self" for i in items)
    assert sc["sources"] != []
    assert len(sc["account"]["dates"]) >= 5
    # beyond the table: an untested holding, an idea that was bought
    assert any(x["role"] == "holding" and x["code"] != "0050" and x["tested"] is False for x in day["state"]["stocks"])
    assert any(i["bought"] for i in sc["ideas"])
    # a deposit during the week
    assert any(f["kind"] == "cash" for f in sc["account"]["flows"])
    # an idea ended: gone from the book's open ideas, kept by the scorecard with no return
    ended = [i for i in sc["ideas"] if i["ended"]]
    assert ended and all(i["since"] is None for i in ended)
    assert not {i["id"] for i in ended} & {i["id"] for i in bk["ideas"]}
    assert {i["id"] for i in ended} <= {e["id"] for e in s["/api/events"] if e["type"] == "idea_end"}
    # a final list written late (a morning run missed), with a scorecard item of that list
    late = sc["record"]["late"]
    assert late and any(i.get("listed_on") in late or i.get("plan_date") in late for i in items)
    # a holding under an exchange notice, an idea in a crowd warning
    stocks = day["state"]["stocks"]
    assert any(x["role"] == "holding" and x["notices"] for x in stocks)
    assert any(x["role"] in ("holding", "idea") and x["crowd"] and x["crowd"]["active"] for x in stocks)
    # the live ideas move differently
    live = [json.dumps(i["since"], sort_keys=True) for i in sc["ideas"] if not i["ended"]]
    assert len(live) >= 2 and len(set(live)) == len(live)


def check_behind(s):
    v = s["/api/view"]
    assert any(i["status"] == "data_behind" for i in v["issues"])
    rows = plan_sells(s)
    assert any(i["action"] == "sell" and rows[i["code"]]["as_of"] is not None for i in v["items"]
               if i["code"] in rows)
    through = s["/api/status"]["data_through"]
    assert through["twse"] != through["tpex"]


def check_trouble(s):
    st = s["/api/status"]
    assert st["ok"] is False
    assert "update of twse failed" in st["problems"]
    assert s["/api/anchor"]["problems"] != []
    assert s["/api/view"] is not None


def check_quiet(s):
    assert s["/api/day"] is not None
    assert s["/api/view"]["items"] == []


def check_changed(s):
    assert s["/api/status"]["changed_from_provisional"] is True
    assert s["/api/view"]["kind"] == "final"


def check_full(s):
    v, bk, sc = s["/api/view"], s["/api/book"], s["/api/scorecard"]
    assert v["slots"]["free"] == 0
    assert any(i["code"] not in lots(s) for i in bk["ideas"])          # an idea with no place to be bought in
    assert any(i["type"] == "buy" and i["status"] == "no_slot" for i in sc["items"])
    assert any(i["since"] is None for i in sc["ideas"])                # an idea of a code no panel has
    assert any(i["type"] == "buy" and i["status"] == "expired" for i in sc["items"])


def check_nodata(s):
    assert s["/api/setup"] == {"needed": True, "list_day": None, "today": s["today"]}
    assert s["/api/view"] is None and s["/api/status"] is None and s["/api/day"] is None
    assert s["/api/events"] == [] and s["/api/scorecard"] is None


def check_nodownload(s):
    assert s["/api/setup"] == {"needed": True, "list_day": None, "today": s["today"]}
    st = s["/api/status"]
    assert st["ok"] is False and st["problems"] == ["update of twse failed", "update of tpex failed"]
    assert st["ledger"] == "empty" and st["current"] is None and s["/api/view"] is None


def check_shock(s):
    m = s["/api/day"]["state"]["market"]
    assert m["shock"]["alert_today"] is True and m["date"] == s["/api/view"]["plan_date"]


def check_alert(s):
    m = s["/api/day"]["state"]["market"]
    assert m["rebound"]["today"] is True and m["rebound"]["limit_up"] != []


CHECKS = {"setup": check_setup, "first": check_first, "week": check_week, "behind": check_behind,
          "trouble": check_trouble, "quiet": check_quiet, "changed": check_changed, "acted": check_acted,
          "full": check_full, "nodata": check_nodata, "nodownload": check_nodownload, "alert": check_alert,
          "shock": check_shock}


def test_every_scenario_has_its_checks():
    assert tuple(CHECKS) == web_demo.SCENARIOS


@pytest.mark.parametrize("name", web_demo.SCENARIOS)
def test_scenario_has_what_the_pages_need(name, tmp_path):
    before = {k: getattr(config, k) for k in ("TWSE_DB", "TPEX_DB", "OTC_REGISTRATION", "RULES_DIR")}
    s = web_demo.snapshot(name, tmp_path / name)
    assert {k: getattr(config, k) for k in before} == before            # the scenario's paths are not left behind
    assert set(s) == KEYS and s["scenario"] == name
    assert s["today"] == s["/api/setup"]["today"] == s["now"][:10]
    assert s["/api/run"]["running"] is False and s["/api/run"]["status"] == s["/api/status"]
    assert all(s[path] is None and lines for path, lines in s["problems"].items())   # a refusal: null + its lines
    if s["/api/day"] is None:
        assert s["series"] == {}
    else:                                                               # a chart for every holding at least
        assert lots(s) <= set(s["series"]) and all(v is not None for v in s["series"].values())
    CHECKS[name](s)


def test_fixtures_are_what_the_engine_gives(tmp_path):
    for name in web_demo.SCENARIOS:
        path = config.ROOT / "app" / "tests" / "fixtures" / f"{name}.json"
        text = path.read_text(encoding="utf-8")
        assert json.loads(text) == web_demo.snapshot(name, tmp_path / name), name
        assert web_demo.fixture_text(json.loads(text)) == text, name     # keys sorted, indent 1
    assert sorted(p.name for p in path.parent.glob("*.json")) == sorted(f"{n}.json" for n in web_demo.SCENARIOS)


def request(port, method, path, cookie=None, body=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    try:
        h = {"Cookie": cookie} if cookie else {}
        data = None
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            h["Content-Type"] = "application/json"
        conn.request(method, path, body=data, headers=h)
        r = conn.getresponse()
        return r.status, r.getheader("Set-Cookie"), r.read()
    finally:
        conn.close()


def test_demo_command_prints_a_url_and_serves_the_page(tmp_path):
    env = {**PYTHONPATH_SRC, "TMPDIR": str(tmp_path)}
    p = subprocess.Popen([sys.executable, str(config.ROOT / "tests" / "web_demo.py"), "--scenario", "week",
                          "--port", "0"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env)
    try:
        first = json.loads(p.stdout.readline())
        assert set(first) == {"url"} and first["url"].startswith("http://127.0.0.1:")
        port = int(first["url"].split(":")[2].split("/")[0])
        status, cookie, _ = request(port, "GET", first["url"].split(str(port), 1)[1])
        assert status == 302 and cookie
        cookie = cookie.split(";")[0]
        status, _, body = request(port, "GET", "/", cookie)
        assert status == 200 and body == (web_demo.WEB_DIR / "index.html").read_bytes()
        status, _, body = request(port, "GET", "/api/setup", cookie)
        assert status == 200 and json.loads(body)["today"] == "2008-01-02"
        assert [x.name for x in tmp_path.iterdir()] != []                # the scenario is built in the temp folder
        # a run started from the page is the real daily run at the scenario's time, without an update
        status, _, _ = request(port, "POST", "/api/run", cookie, {"update": True})
        assert status == 202
        deadline = time.monotonic() + 60
        while True:
            run = json.loads(request(port, "GET", "/api/run", cookie)[2])
            if not run["running"] or time.monotonic() > deadline:
                break
            time.sleep(0.1)
        st = run["status"]
        assert run["running"] is False and st["update"] is None and st["ok"] is True
        assert st["ran_at"] == taipei.taipei_stamp(web_demo.at(web_demo.next_day("2008-01-01"), "08:00"))
    finally:
        p.send_signal(signal.SIGTERM)
        out, err = p.communicate(timeout=30)
    assert p.returncode == 0, err
    assert out == ""
    assert err.splitlines() == [web_demo.NOTICE.format(name="week", now="2008-01-02T08:00:00+08:00")]
    assert list(tmp_path.iterdir()) == []                                # the temporary folder is removed


def test_demo_command_help_says_the_run_never_downloads():
    out = subprocess.run([sys.executable, str(config.ROOT / "tests" / "web_demo.py"), "--help"],
                         capture_output=True, text=True, env=PYTHONPATH_SRC, timeout=60)
    assert out.returncode == 0 and "never downloads" in " ".join(out.stdout.split())
    assert "--scenario" in out.stdout and "--write-fixtures" in out.stdout
