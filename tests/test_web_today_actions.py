"""The sequences the Today page sends are accepted by a real server, and the re-read shows them recorded.

app/tests/print_today_actions.mjs builds them through the page's own models (model/fills.js, model/actions.js);
here each sequence is posted in order to a copy of its scenario's home."""
import json
import shutil
import subprocess
import threading

import pytest
import web_demo
from test_serve import login

from twsig import config, serve


@pytest.fixture(scope="module")
def printed():
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    r = subprocess.run([node, "app/tests/print_today_actions.mjs"], capture_output=True, text=True, cwd=config.ROOT)
    assert r.returncode == 0, r.stderr
    return {row["name"]: row for row in map(json.loads, r.stdout.splitlines())}


def posted(row, tmp_path):
    """Posts the row's events in order to a copy of its scenario's home; the answers and the re-read view and actions."""
    root = tmp_path / row["scenario"]
    home, anchor, now = web_demo.build(row["scenario"], root)
    with web_demo.using(root, rules=False):
        server = serve.make_server(home, anchor, web_demo.TOKEN, now=lambda: now)
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        thread.start()
        try:
            cli = login(server)
            answers = [cli.post("/api/event", event) for event in row["events"]]
            view, actions = cli.get("/api/view"), cli.get("/api/actions")
        finally:
            server.shutdown()
            server.server_close()
            thread.join(5)
    return answers, view, actions


def test_two_of_the_three_sells_left_are_recorded_the_day_after_the_list_and_leave_it(printed, tmp_path):
    row = printed["fills"]
    assert [(e["type"], e["code"]) for e in row["events"]] == [("sell", "2401"), ("sell", "2403")]
    # dated the server's today, the day after the list (ruling R31)
    assert all(e["price"] not in (None, "") and e["plan_date"] == "2008-05-13" and e["date"] == "2008-05-14"
               for e in row["events"])
    answers, view, _ = posted(row, tmp_path)
    assert [a.status for a in answers] == [200, 200], [a.json for a in answers]
    assert sorted(view["done"]) == ["sell:2301", "sell:2304", "sell:2401", "sell:2403"]
    assert [i["id"] for i in view["items"]] == ["sell:2303", "core"]


def test_the_evening_of_the_list_day_a_carried_sale_is_recorded_with_today(printed, tmp_path):
    # first: the list of 2008-05-13 read that same evening; sell:2301 first broke its line on 2008-03-11, so the
    # dialog prefills today and the page accepts it (ruling R34)
    row = printed["evening"]
    assert row["events"] == [{"type": "sell", "date": "2008-05-13", "code": "2301", "shares": 1000, "price": 45.9,
                              "fee": 65, "tax": 137, "plan_date": "2008-05-13"}]
    answers, view, _ = posted(row, tmp_path)
    assert [a.status for a in answers] == [200], [a.json for a in answers]
    assert "sell:2301" in view["done"]
    assert "sell:2301" not in [i["id"] for i in view["items"]]


def test_a_waiting_buy_is_recorded_on_the_day_after_its_pick(printed, tmp_path):
    # week: buy:1102 was ticked on the list of 2007-12-31 and is carried on the list of 2008-01-01; a fill dated
    # 2008-01-01 (the list day, the first day after its pick) is accepted and keeps its link to the pick (ruling R34)
    row = printed["carried"]
    [event] = row["events"]
    assert (event["type"], event["code"], event["date"]) == ("buy", "1102", "2008-01-01")
    assert event["source"] == {"kind": "rebuy", "plan_date": "2007-12-31", "idea": None}
    answers, view, _ = posted(row, tmp_path)
    assert [a.status for a in answers] == [200], [a.json for a in answers]
    assert "buy:1102" in view["done"]
    assert "buy:1102" not in [i["id"] for i in view["items"]]


def test_the_confirmed_dividend_is_recorded_and_the_action_leaves(printed, tmp_path):
    row = printed["ack"]
    assert [e["type"] for e in row["events"]] == ["dividend", "ack"]
    answers, _, actions = posted(row, tmp_path)
    assert [a.status for a in answers] == [200, 200], [a.json for a in answers]
    assert not any(a["code"] == "1103" for a in actions)


def test_cancelling_a_waiting_buy_takes_it_off_the_list_and_frees_its_place(printed, tmp_path):
    row = printed["cancel"]
    assert row["events"] == [{"type": "unpick", "date": "2008-01-02", "code": "1102", "plan_date": "2007-12-31"}]
    answers, view, _ = posted(row, tmp_path)
    assert [a.status for a in answers] == [200], [a.json for a in answers]
    assert "buy:1102" not in [i["id"] for i in view["items"]]
    assert view["slots"]["free"] == 2


def test_the_candidates_page_ticks_unticks_and_draws_as_the_today_page_does(printed, tmp_path):
    row = printed["candidates"]
    # one definition: the Candidates page's rows make exactly the Today page's writes for the same row
    assert row["writes"] == row["today"]
    assert [(w["path"], w["body"].get("type")) for w in row["writes"]] == [
        ("/api/event", "pick"), ("/api/event", "unpick"), ("/api/draw", None)]
    assert row["writes"][1]["body"] == {"type": "unpick", "date": "2008-01-02", "code": "2301", "plan_date": "2008-01-01"}
    root = tmp_path / row["scenario"]
    home, anchor, now = web_demo.build(row["scenario"], root)
    with web_demo.using(root, rules=False):
        server = serve.make_server(home, anchor, web_demo.TOKEN, now=lambda: now)
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        thread.start()
        try:
            cli = login(server)
            picked = {}
            for w in row["writes"]:
                answer = cli.post(w["path"], w["body"])
                assert answer.status == 200, answer.json
                picked[w["body"].get("type") or "draw"] = {
                    c["code"]: c["picked"] for c in cli.get("/api/view")["candidates"]}
            slots = cli.get("/api/view")["slots"]
        finally:
            server.shutdown()
            server.server_close()
            thread.join(5)
    assert picked["pick"] == {"2301": True, "2302": False}
    assert picked["unpick"] == {"2301": False, "2302": False}
    assert sorted(picked["draw"].values()) == [False, True]
    assert slots["entry_left"] == 0


def page_ticks(data):
    """The Candidates page's ticks and draw buttons for a re-read page, from its own model."""
    r = subprocess.run([shutil.which("node"), "app/tests/print_today_actions.mjs", "ticks"], input=json.dumps(data),
                       capture_output=True, text=True, cwd=config.ROOT)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def test_after_an_idea_takes_the_free_place_no_candidate_can_be_ticked_or_drawn(printed, tmp_path):
    week = printed["candidates"]["scenario"]
    root = tmp_path / week
    home, anchor, now = web_demo.build(week, root)
    with web_demo.using(root, rules=False):
        server = serve.make_server(home, anchor, web_demo.TOKEN, now=lambda: now)
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        thread.start()
        try:
            cli = login(server)
            v = cli.get("/api/view")
            today = cli.get("/api/setup")["today"]
            idea = cli.post("/api/event", {"type": "pick", "date": today, "code": "1109", "plan_date": v["plan_date"],
                                           "kind": "idea", "amount": v["slots"]["amount"], "by": "user", "idea": "i2"})
            assert idea.status == 200, idea.json
            data = {p: cli.get(p) for p in ("/api/view", "/api/day", "/api/book", "/api/events", "/api/rules")}
            data["today"] = today
            tick = cli.post("/api/event", {"type": "pick", "date": today, "code": "2301", "plan_date": v["plan_date"],
                                           "kind": "entry", "amount": v["slots"]["amount"], "by": "user", "idea": None})
            draw = cli.post("/api/draw", {"kind": "entry"})
            after = cli.get("/api/view")
        finally:
            server.shutdown()
            server.server_close()
            thread.join(5)
    assert data["/api/view"]["slots"]["free"] == 0 and data["/api/view"]["slots"]["entry_left"] == 0
    assert page_ticks(data) == {"ticks": {"2301": "", "2302": ""}, "canDraw": {"entry": False, "rebuy": False}}
    assert tick.status == 400 and "no free slot" in tick.json["problems"][0], tick.json
    assert draw.status == 400 and draw.json["written"] == [], draw.json
    assert not any(c["picked"] for c in after["candidates"])


def on_a_copy(scenario, tmp_path, run):
    """Runs run(cli, today) against a server on a fresh copy of the scenario's home; returns what it returns."""
    root = tmp_path / scenario
    home, anchor, now = web_demo.build(scenario, root)
    with web_demo.using(root, rules=False):
        server = serve.make_server(home, anchor, web_demo.TOKEN, now=lambda: now)
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        thread.start()
        try:
            cli = login(server)
            return run(cli, cli.get("/api/setup")["today"])
        finally:
            server.shutdown()
            server.server_close()
            thread.join(5)


def late_idea(cli, today, code):
    """Registers an idea today (after the list: the list has no price for it) and picks it; the pick's answer."""
    v = cli.get("/api/view")
    assert code not in cli.get("/api/day")["plan"]["closes"]
    added = cli.post("/api/event", {"type": "idea", "date": today, "id": f"late-{code}", "code": code, "source": "x",
                                    "reason": "", "wrong_if": ""})
    assert added.status == 200, added.json
    return cli.post("/api/event", {"type": "pick", "date": today, "code": code, "plan_date": v["plan_date"],
                                   "kind": "idea", "amount": v["slots"]["amount"], "by": "user", "idea": f"late-{code}"})


def test_a_pick_the_list_has_no_price_for_takes_a_free_place(tmp_path):
    def run(cli, today):
        v = cli.get("/api/view")
        assert cli.post("/api/event", {"type": "unpick", "date": today, "code": "2305",
                                       "plan_date": v["plan_date"]}).status == 200
        before = cli.get("/api/view")["slots"]
        assert late_idea(cli, today, "2304").status == 200
        after = cli.get("/api/view")
        return before, after
    before, after = on_a_copy("changed", tmp_path, run)
    assert before["free"] == 5 and before["entry_left"] == 1
    assert after["slots"]["free"] == 4
    assert "buy:2304" not in [i["id"] for i in after["items"]]
    assert {"code": "2304", "status": "no_price"} in after["issues"]


def test_week_after_a_late_idea_pick_no_candidate_can_be_ticked_or_drawn(tmp_path):
    def run(cli, today):
        assert late_idea(cli, today, "2304").status == 200
        data = {p: cli.get(p) for p in ("/api/view", "/api/day", "/api/book", "/api/events", "/api/rules")}
        data["today"] = today
        v = data["/api/view"]
        tick = cli.post("/api/event", {"type": "pick", "date": today, "code": "2301", "plan_date": v["plan_date"],
                                       "kind": "entry", "amount": v["slots"]["amount"], "by": "user", "idea": None})
        draw = cli.post("/api/draw", {"kind": "entry"})
        return data, tick, draw
    data, tick, draw = on_a_copy("week", tmp_path, run)
    assert data["/api/view"]["slots"]["free"] == 0 and data["/api/view"]["slots"]["entry_left"] == 0
    assert page_ticks(data) == {"ticks": {"2301": "", "2302": ""}, "canDraw": {"entry": False, "rebuy": False}}
    assert tick.status == 400 and "no free slot" in tick.json["problems"][0], tick.json
    assert draw.status == 400 and draw.json["written"] == [], draw.json
