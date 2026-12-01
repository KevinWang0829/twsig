"""What first-time setup and the Settings page send is what a real server accepts, and a refusal comes back to the
page's fields.

app/tests/print_setup.mjs builds the setup payload through the page's own model (model/setup.js payload) and the
settings events through the Settings page's forms (model/settings.js); here they are posted to real servers on copies
of the `setup` and `week` scenarios' homes."""
import json
import shutil
import subprocess
import threading
from contextlib import contextmanager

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
def printed(node):
    r = subprocess.run([node, "app/tests/print_setup.mjs"], capture_output=True, text=True, cwd=config.ROOT)
    assert r.returncode == 0, r.stderr
    return {row["name"]: row for row in (json.loads(line) for line in r.stdout.splitlines())}


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    """scenario name -> (root, home, anchor, now), built once each."""
    out = {}

    def get(name):
        if name not in out:
            root = tmp_path_factory.mktemp(name) / name
            out[name] = (root, *web_demo.build(name, root))
        return out[name]
    return get


@contextmanager
def server_on(built, name, tmp_path):
    """A logged-in client of a server on a fresh copy of the scenario's home; yields (client, home)."""
    root, home, anchor, now = built(name)
    copy_home, copy_anchor = tmp_path / "home", tmp_path / "keep.jsonl"
    # the setup scenario's home is empty: it does not exist yet, and nor does its anchor
    if home.exists():
        shutil.copytree(home, copy_home)
    if anchor.exists():
        shutil.copyfile(anchor, copy_anchor)
    with web_demo.using(root, rules=False):
        server = serve.make_server(copy_home, copy_anchor, web_demo.TOKEN, now=lambda: now)
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        thread.start()
        try:
            yield login(server), copy_home
        finally:
            server.shutdown()
            server.server_close()
            thread.join(5)


def ledger_lines(home):
    path = home / "ledger.jsonl"
    return path.read_text(encoding="utf-8").splitlines() if path.exists() else []


def test_the_payload_the_page_builds_for_a_real_starting_position(printed):
    p = printed["good"]["payload"]
    assert p["settings"] == {"stock_share": 0.2, "trend_rule": False}
    assert p["cash"] == 20000
    assert [h["code"] for h in p["holdings"]] == ["1101", "1102", "1103", "2301", "2302", "1101"]
    assert p["others"] == [{"key": "00679B", "name": "元大美債20年", "shares": None, "value": 15500}]


def test_setup_is_written_once_in_order_and_the_ledger_is_no_longer_empty(printed, built, tmp_path):
    with server_on(built, "setup", tmp_path) as (cli, home):
        assert cli.get("/api/setup")["needed"] is True
        r = cli.post("/api/setup", printed["good"]["payload"])
        assert r.status == 200, r.json
        list_day = cli.get("/api/setup")["list_day"]
        assert r.json["list_day"] == list_day
        events = r.json["events"]
        assert [e["type"] for e in events] == ["settings", "cash", *["open"] * 6, "other"]
        assert all(e["date"] == list_day for e in events)
        assert events[0]["stock_share"] == 0.2 and events[0]["trend_rule"] is False
        assert [e["lot"] for e in events[2:8]] == [f"open-{i}" for i in range(1, 7)]
        assert events[3]["buy_date"] == "2007-06-01" and events[2]["buy_date"] is None
        assert cli.get("/api/setup")["needed"] is False
        assert cli.get("/api/events") == events
        before = ledger_lines(home)
        # posting the same setup again is refused and writes nothing
        again = cli.post("/api/setup", printed["good"]["payload"])
        assert again.status == 400
        assert again.json["problems"] == ["the ledger already has events; setup is only for an empty ledger"]
        assert ledger_lines(home) == before


def test_a_refused_cost_lands_on_the_second_rows_cost_and_nothing_is_written(printed, built, tmp_path, node):
    bad = printed["bad_cost"]
    with server_on(built, "setup", tmp_path) as (cli, home):
        r = cli.post("/api/setup", bad["payload"])
        assert r.status == 400
        assert ledger_lines(home) == []
        assert cli.get("/api/events") == []
        assert cli.get("/api/setup")["needed"] is True
    problems = r.json["problems"]
    assert any(p.startswith("holdings[1].cost: ") for p in problems), problems
    out = subprocess.run([node, "app/tests/print_setup.mjs", "refusal", json.dumps(problems), json.dumps(bad["rows"])],
                         capture_output=True, text=True, cwd=config.ROOT)
    assert out.returncode == 0, out.stderr
    placed = json.loads(out.stdout)
    assert set(placed["errors"]) == {"holdings[1].cost"}
    assert placed["errors"]["holdings[1].cost"] == problems[0].split(": ", 1)[1]
    assert placed["lines"] == []


@pytest.mark.parametrize("name, key, value", [("share", "stock_share", 0.4), ("trend", "trend_rule", True),
                                             ("fee", "fee_rate", 0.000855)])
def test_a_settings_change_from_the_settings_page_is_accepted_and_shows_in_the_book(name, key, value, printed, built,
                                                                                     tmp_path):
    event = printed[name]["event"]
    assert set(event) == {"type", "date", key} and event[key] == value
    with server_on(built, "week", tmp_path) as (cli, home):
        r = cli.post("/api/event", event)
        assert r.status == 200, r.json
        assert {k: v for k, v in r.json.items() if k not in ("seq", "at")} == event
        assert cli.get("/api/book")["settings"][key] == value
