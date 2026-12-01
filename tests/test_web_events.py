"""Every ledger event the pages build (app/web/js/model/events.js) is accepted by a real server exactly as built.

app/tests/print_events.mjs builds one event per builder from the fixtures; here each one is posted to its own copy
of the scenario's home, and the line written is the event with only `seq` and `at` added."""
import json
import shutil
import subprocess
import threading

import pytest
import web_demo
from test_serve import login

from twsig import config, serve

BUILDERS = ("buy", "sell", "manualBuy", "manualSell", "pick", "pickIdea", "unpick", "skip", "manage", "ack", "dividend",
            "setShares", "cash", "setCash", "other", "settings", "idea", "ideaEnd", "voidEvent", "open")


@pytest.fixture(scope="module")
def printed():
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    r = subprocess.run([node, "app/tests/print_events.mjs"], capture_output=True, text=True, cwd=config.ROOT)
    assert r.returncode == 0, r.stderr
    rows = [json.loads(line) for line in r.stdout.splitlines()]
    assert set(BUILDERS) <= {row["name"] for row in rows}
    assert len({row["name"] for row in rows}) == len(rows)
    return rows


@pytest.fixture(scope="module")
def scenarios(tmp_path_factory):
    """scenario name -> (root, home, anchor, now), built once each."""
    built = {}

    def get(name):
        if name not in built:
            root = tmp_path_factory.mktemp(name) / name
            home, anchor, now = web_demo.build(name, root)
            built[name] = (root, home, anchor, now)
        return built[name]
    return get


def test_one_row_per_builder_and_the_scenario_it_needs(printed):
    assert [row["name"] for row in printed if row["name"] in BUILDERS] == list(BUILDERS)
    assert {row.get("needs") for row in printed} == {None}


@pytest.mark.parametrize("name", [*BUILDERS, "buy_core", "unpick_waiting"])
def test_the_server_accepts_the_event_as_built(name, printed, scenarios, tmp_path):
    row = next(r for r in printed if r["name"] == name)
    root, home, anchor, now = scenarios(row.get("needs", "week"))
    copy_home, copy_anchor = tmp_path / "home", tmp_path / "keep.jsonl"
    shutil.copytree(home, copy_home)
    shutil.copyfile(anchor, copy_anchor)
    event = row["event"]
    with web_demo.using(root, rules=False):
        server = serve.make_server(copy_home, copy_anchor, web_demo.TOKEN, now=lambda: now)
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        thread.start()
        try:
            r = login(server).post("/api/event", event)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(5)
    assert r.status == 200, (name, r.json)
    written = r.json
    assert {k: v for k, v in written.items() if k not in ("seq", "at")} == event
    last = json.loads((copy_home / "ledger.jsonl").read_text(encoding="utf-8").splitlines()[-1])
    assert last == written
