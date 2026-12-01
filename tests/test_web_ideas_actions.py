"""The writes of the Ideas page are accepted (or refused) by a real server exactly as the page's own rule says.

app/tests/print_ideas_actions.mjs builds them through the page's model (model/ideas.js): registering an idea,
buying from idea i2 (1109) and ending it on the week scenario, posted in that order to one copy of the week home;
and buying from 2303 on the full scenario, where the page says there is no free place. Each step prints whether the
page offers the buy (canBuy), so the page's rule and the server's are checked to agree in both directions."""
import json
import shutil
import subprocess
import threading

import pytest
import web_demo
from test_serve import login

from twsig import config, serve

READS = ("/api/book", "/api/view", "/api/events")


@pytest.fixture(scope="module")
def printed():
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    r = subprocess.run([node, "app/tests/print_ideas_actions.mjs"], capture_output=True, text=True, cwd=config.ROOT)
    assert r.returncode == 0, r.stderr
    return {row["name"]: row for row in map(json.loads, r.stdout.splitlines())}


PAGE_READS = ("/api/book", "/api/day", "/api/view", "/api/events", "/api/scorecard")


def posted(scenario, rows, tmp_path_factory, then=None):
    """Posts each row's events in order to a fresh copy of the scenario's home; the answers and the re-reads.
    then(cli, today): one more step made on the same server afterwards (its answer is stored under "then")."""
    root = tmp_path_factory.mktemp("ideas") / scenario
    home, anchor, now = web_demo.build(scenario, root)
    out = {}
    with web_demo.using(root, rules=False):
        server = serve.make_server(home, anchor, web_demo.TOKEN, now=lambda: now)
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        thread.start()
        try:
            cli = login(server)
            for row in rows:
                answers = [cli.post("/api/event", event) for event in row["events"]]
                out[row["name"]] = {"row": row, "statuses": [a.status for a in answers],
                                    "answers": [a.json for a in answers], "data": {p: cli.get(p) for p in READS}}
            if then is not None:
                out["then"] = then(cli, now)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(5)
    return out


@pytest.fixture(scope="module")
def week(printed, tmp_path_factory):
    return posted("week", [printed["register"], printed["pick"], printed["end"]], tmp_path_factory)


@pytest.fixture(scope="module")
def full(printed, tmp_path_factory):
    return posted("full", [printed["fullPick"]], tmp_path_factory)


@pytest.fixture(scope="module")
def expired(printed, tmp_path_factory):
    """full: the 1101 sale, an idea of 1102 (the book keeps 1102's expired pick); then the page, given the server's
    re-read, decides whether it offers buying from 1102, and that pick is posted."""
    node = shutil.which("node")

    def then(cli, now):
        data = {p: cli.get(p) for p in PAGE_READS}
        data["today"] = cli.get("/api/setup")["today"]
        r = subprocess.run([node, "app/tests/print_ideas_actions.mjs", "pick", "1102"], input=json.dumps(data),
                           capture_output=True, text=True, cwd=config.ROOT)
        assert r.returncode == 0, r.stderr
        row = json.loads(r.stdout)
        answers = [cli.post("/api/event", event) for event in row["events"]]
        return {"row": row, "before": data, "statuses": [a.status for a in answers], "answers": [a.json for a in answers],
                "book": cli.get("/api/book")}

    return posted("full", [printed["fullSell"], printed["fullIdea"]], tmp_path_factory, then)


def test_registering_an_idea(week):
    step = week["register"]
    assert step["statuses"] == [200], step["answers"]
    event = step["row"]["events"][0]
    assert event["code"] == "2330"          # typed full-width
    ideas = step["data"]["/api/book"]["ideas"]
    assert {"id": "idea-2008-01-02-2330", "code": "2330", "date": "2008-01-02", "source": "朋友",
            "reason": "營收連續創高", "wrong_if": "跌破季線"} in ideas


def test_buying_from_an_idea_the_page_offers_is_accepted(week):
    step = week["pick"]
    assert step["row"]["canBuy"] is True
    assert step["statuses"] == [200], step["answers"]
    picks = step["data"]["/api/book"]["picks"]
    assert any(p["code"] == "1109" and p["idea"] == "i2" and p["kind"] == "idea" and p["by"] == "user" for p in picks)
    assert "buy:1109" in [i["id"] for i in step["data"]["/api/view"]["items"]]


def test_ending_an_idea_with_a_waiting_pick(week):
    step = week["end"]
    assert step["statuses"] == [200], step["answers"]
    book = step["data"]["/api/book"]
    assert "i2" not in [i["id"] for i in book["ideas"]]
    # what is true afterwards: the end does not cancel the pick made from it
    assert any(p["code"] == "1109" and p["idea"] == "i2" for p in book["picks"])


def test_the_page_and_the_server_both_refuse_an_idea_with_no_free_place(full):
    step = full["fullPick"]
    assert step["row"]["canBuy"] is False and step["row"]["why"] == "無空位"
    assert step["statuses"] == [400]
    assert "no free slot" in step["answers"][0]["problems"]
    assert not any(p["code"] == "2303" for p in step["data"]["/api/book"]["picks"])


def test_an_expired_pick_of_the_book_does_not_stop_buying_from_an_idea(expired):
    assert expired["fullSell"]["statuses"] == [200], expired["fullSell"]["answers"]
    assert expired["fullIdea"]["statuses"] == [200], expired["fullIdea"]["answers"]
    step = expired["then"]
    before = step["before"]
    assert before["/api/view"]["slots"]["free"] == 1
    assert any(p["code"] == "1102" and p["plan_date"] != before["/api/view"]["plan_date"] for p in before["/api/book"]["picks"])
    assert step["row"]["canBuy"] is True, step["row"]
    assert step["statuses"] == [200], step["answers"]
    assert any(p["code"] == "1102" and p["kind"] == "idea" for p in step["book"]["picks"])


def _page(cli, node, *args):
    """The Ideas page's model run on what the server answers now: its line for `args`."""
    data = {p: cli.get(p) for p in PAGE_READS}
    data["today"] = cli.get("/api/setup")["today"]
    r = subprocess.run([node, "app/tests/print_ideas_actions.mjs", *args], input=json.dumps(data),
                       capture_output=True, text=True, cwd=config.ROOT)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout), data


@pytest.fixture(scope="module")
def unticked(printed, tmp_path_factory):
    """week: buy from idea i2 (1109), then the page's 取消勾選 of it (ruling R33), posted to the same server."""
    node = shutil.which("node")

    def then(cli, now):
        row, before = _page(cli, node, "unpick", "1109")
        answers = [cli.post("/api/event", event) for event in row["events"]]
        after_row, after = _page(cli, node, "row", "1109")
        return {"row": row, "before": before, "statuses": [a.status for a in answers],
                "answers": [a.json for a in answers], "after": after, "afterRow": after_row}

    return posted("week", [printed["pick"]], tmp_path_factory, then)


def test_a_pick_made_from_an_idea_can_be_unticked_from_the_ideas_row(unticked):
    assert unticked["pick"]["statuses"] == [200], unticked["pick"]["answers"]
    step = unticked["then"]
    before, after = step["before"]["/api/view"], step["after"]["/api/view"]
    assert before["slots"]["free"] == 0 and "buy:1109" in [i["id"] for i in before["items"]]
    assert step["row"]["canUnpick"] is True and "待買進" in step["row"]["marks"]
    assert step["row"]["events"] == [{"type": "unpick", "date": "2008-01-02", "code": "1109",
                                      "plan_date": before["plan_date"]}]
    assert step["statuses"] == [200], step["answers"]
    assert after["slots"]["free"] == 1 and "buy:1109" not in [i["id"] for i in after["items"]]
    assert step["afterRow"]["canUnpick"] is False and "待買進" not in step["afterRow"]["marks"]
