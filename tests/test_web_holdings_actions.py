"""The sequences the Holdings page sends are accepted by a real server, and the re-read book shows each change.

app/tests/print_holdings_actions.mjs builds them through the page's own forms (model/reconcile.js) on the week
scenario; here they are posted in order to one copy of the week home, and the book is re-read after each."""
import json
import shutil
import subprocess
import threading

import pytest
import web_demo
from test_serve import login

from twsig import config, serve


@pytest.fixture(scope="module")
def node():
    found = shutil.which("node")
    if found is None:
        pytest.skip("node is not installed")
    return found


@pytest.fixture(scope="module")
def run(node, tmp_path_factory):
    r = subprocess.run([node, "app/tests/print_holdings_actions.mjs"], capture_output=True, text=True, cwd=config.ROOT)
    assert r.returncode == 0, r.stderr
    printed = [json.loads(line) for line in r.stdout.splitlines()]
    root = tmp_path_factory.mktemp("holdings") / "week"
    home, anchor, now = web_demo.build("week", root)
    out = {}
    with web_demo.using(root, rules=False):
        server = serve.make_server(home, anchor, web_demo.TOKEN, now=lambda: now)
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        thread.start()
        try:
            cli = login(server)
            for row in printed:
                answers = [cli.post("/api/event", event) for event in row["events"]]
                data = {p: cli.get(p) for p in ("/api/day", "/api/book", "/api/events", "/api/rules", "/api/scorecard",
                                                "/api/book?asof=2007-12-24")}
                out[row["name"]] = {"events": row["events"], "statuses": [a.status for a in answers],
                                    "answers": [a.json for a in answers], "data": data}
        finally:
            server.shutdown()
            server.server_close()
            thread.join(5)
    return out


def ok(step):
    assert step["statuses"] == [200] * len(step["events"]), step["answers"]
    return step["data"]["/api/book"]


def test_cash_set_to_the_brokers_figure(run):
    assert run["setCash"]["events"] == [{"type": "set_cash", "date": "2008-01-02", "cash": 1000000, "note": "對帳"}]
    assert ok(run["setCash"])["cash"] == 1000000


def test_a_deposit_and_a_withdrawal(run):
    assert ok(run["deposit"])["cash"] == 1010000
    assert run["withdrawal"]["events"][0]["amount"] == -5000
    assert ok(run["withdrawal"])["cash"] == 1005000


def test_a_corrected_share_count_of_one_lot(run):
    book = ok(run["setShares"])
    assert [l["shares"] for l in book["lots"] if l["lot"] == "open-1"] == [3100]


def test_an_added_other_asset(run):
    book = ok(run["other"])
    assert book["others"] == [{"key": "00646", "name": "元大S&P500", "shares": None, "value": 15500}]


def test_a_manual_buy_adds_a_lot_and_the_row_adds_the_lots_up(run, node):
    step = run["buy"]
    assert step["events"][0]["source"] == {"kind": "manual", "plan_date": None, "idea": None}
    # typed as 「１１０３」: recorded as the stock's own code
    assert step["events"][0]["code"] == "1103" and step["events"][0]["lot"] == "b-2008-01-02-1103"
    assert step["data"]["/api/events"][-1]["code"] == "1103"
    book = ok(step)
    assert sorted(l["lot"] for l in book["lots"] if l["code"] == "1103") == ["b-2008-01-02-1103", "open-2"]
    data = dict(step["data"], today="2008-01-02")
    r = subprocess.run([node, "app/tests/print_holdings_actions.mjs", "rows"], input=json.dumps(data),
                       capture_output=True, text=True, cwd=config.ROOT)
    assert r.returncode == 0, r.stderr
    row = next(s for s in json.loads(r.stdout) if s["code"] == "1103")
    assert row["shares"] == "300" and row["lots"] == ["open-2", "b-2008-01-02-1103"]
    assert row["close"] == "86" and row["since"] == "—"   # the new lot is not in the list day's state


def test_a_manual_sale(run):
    step = run["sell"]
    assert step["events"][0]["plan_date"] is None
    book = ok(step)
    assert not any(l["code"] == "1104" for l in book["lots"])
    assert {"code": "1104", "sell_date": "2008-01-02"} in book["sold"]


def test_a_void_and_the_reentry_on_the_takeover_day(run):
    step = run["void"]
    assert step["events"] == [
        {"type": "void", "date": "2008-01-02", "target": 3},
        {"type": "open", "date": "2007-12-24", "lot": "open-1103", "code": "1103", "shares": 100, "cost": 70,
         "buy_date": "2007-09-25"},
    ]
    book = ok(step)
    lots = {l["lot"]: l for l in book["lots"] if l["code"] == "1103"}
    assert "open-2" not in lots
    assert lots["open-1103"]["buy_date"] == "2007-09-25" and lots["open-1103"]["shares"] == 100
    events = step["data"]["/api/events"]
    assert next(e for e in events if e.get("lot") == "open-1103")["date"] == "2007-12-24"


def test_back_to_the_rules_for_2403(run):
    assert "2403" not in ok(run["rules"])["managed"]


def test_the_takeover_tool_adds_cash_on_the_takeover_day(run):
    # The book of the takeover day gains it. (The present cash does not move here: the set_cash written earlier in
    # this sequence is dated today and a later-dated set_cash wins, as docs/操作清單格式.md section 2.2 applies events.)
    before = run["void"]["data"]["/api/book?asof=2007-12-24"]["cash"]
    step = run["takeoverCash"]
    ok(step)
    assert step["events"] == [{"type": "cash", "date": "2007-12-24", "amount": 20000, "note": "補記接手時的現金"}]
    assert step["data"]["/api/book?asof=2007-12-24"]["cash"] == before + 20000


def test_the_takeover_tool_adds_an_other_asset_on_the_takeover_day(run):
    step = run["takeoverOther"]
    assert step["events"] == [{"type": "other", "date": "2007-12-24", "key": "00713", "name": "元大高息低波",
                               "shares": None, "value": 30000}]
    assert {"key": "00713", "name": "元大高息低波", "shares": None, "value": 30000} in ok(step)["others"]


def test_reentering_a_holding_with_the_takeover_tool_moves_no_cash(run):
    assert ok(run["void"])["cash"] == ok(run["sell"])["cash"]
