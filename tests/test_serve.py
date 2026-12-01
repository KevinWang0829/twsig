"""The local server: the desk over HTTP on 127.0.0.1 with this launch's key (`twsig.serve`, `twsig serve`).

Every test starts a real server on port 0 in a background thread and talks to it over a real socket with
`http.client` (no redirects followed, every header visible). The daily run is never started: `spawn` is a fake
that records its calls."""
import datetime
import fcntl
import http.client
import json
import os
import re
import signal
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
from desk_helpers import PYTHONPATH_SRC
from helpers import make_db
from test_main_desk import BASE, PLAN, make_home

from twsig import config, ledger, rulespage
from twsig.daily import desk, restart
from twsig.taipei import TAIPEI

NOW = datetime.datetime(2026, 11, 28, 10, 0, tzinfo=TAIPEI)          # a Saturday: the list day is Friday the 27th
D = "2026-11-27"
TOKEN = "k" * 43
EVENT = {"type": "cash", "date": "2026-11-28", "amount": 500.0, "note": "deposit"}
RULES_ARGS = (config.RULES_DIR / "rules.json", config.REPORTS / "回測結果.json",
              config.REPORTS / "探索" / "個股比例.json")


def serve_mod():
    from twsig import serve
    return serve


class FakeRun:
    def __init__(self, update):
        self.update, self.code = update, None

    def poll(self):
        return self.code

    def finish(self, code=0):
        self.code = code


class Resp:
    def __init__(self, r):
        self.status, self.headers, self.data = r.status, r.getheaders(), r.read()
        self.reason = r.reason

    def header(self, name):
        return next((v for k, v in self.headers if k.lower() == name.lower()), None)

    @property
    def json(self):
        return json.loads(self.data.decode("utf-8"))


class Client:
    """Talks to one running server. `cookie` is sent with every request unless `cookie=None` is passed."""

    def __init__(self, server):
        self.port = server.server_address[1]
        self.cookie = None

    def request(self, method, path, body=None, headers=None, cookie="default", raw=None, host=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            h = {"Host": host or f"127.0.0.1:{self.port}"}
            c = self.cookie if cookie == "default" else cookie
            if c is not None:
                h["Cookie"] = c
            data = raw
            if body is not None:
                data = json.dumps(body).encode("utf-8")
                h["Content-Type"] = "application/json"
            h.update(headers or {})
            conn.request(method, path, body=data, headers=h)
            return Resp(conn.getresponse())
        finally:
            conn.close()

    def get(self, path):
        r = self.request("GET", path)
        assert r.status == 200, (path, r.status, r.data)
        return r.json

    def post(self, path, body):
        return self.request("POST", path, body)


def login(server) -> Client:
    cli = Client(server)
    r = cli.request("GET", f"/?key={TOKEN}", cookie=None)
    assert r.status == 302
    cli.cookie = r.header("Set-Cookie").split(";")[0]
    return cli


@pytest.fixture
def start():
    """start(home, anchor, web_dir=None, spawn=None) -> a running server with `spawned` (the fake runs)."""
    running = []

    def go(home, anchor, web_dir=None, spawn=None):
        spawned = []

        def fake(update):
            r = FakeRun(update)
            spawned.append(r)
            return r
        server = serve_mod().make_server(home, anchor, TOKEN, web_dir=web_dir, spawn=spawn or fake, now=lambda: NOW)
        server.spawned = spawned
        t = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        t.start()
        running.append((server, t))
        return server
    yield go
    for server, t in running:
        server.shutdown()
        server.server_close()
        t.join(5)
        assert not t.is_alive()


def add_files(home):
    day = home / "days" / D
    (day / "state.json").write_text('{"state": 1}\n', encoding="utf-8")
    (day / "ranking.json").write_text('{"ranking": 2}\n', encoding="utf-8")
    (day / "series.json").write_text(json.dumps({"date": D, "series": {"1101": {"code": "1101"}}}), encoding="utf-8")
    old = home / "days" / "2026-11-26"
    old.mkdir(parents=True)
    (old / "plan.json").write_text(json.dumps({"format": 1, "date": "2026-11-26", "actions": [
        {"code": "2327", "market": "twse", "kind": "exr", "date": "2026-11-26"}]}), encoding="utf-8")


@pytest.fixture
def world(tmp_path, monkeypatch):
    px = [(D, "0050", 1.0, 1.0, 1.0, 1.0, 1, 1, "", 0.0)]
    monkeypatch.setattr(config, "TWSE_DB", make_db(tmp_path, px=px))     # list day D, an empty holiday table
    home = make_home(tmp_path)
    add_files(home)
    return {"home": home, "anchor": tmp_path / "keep" / "anchor.jsonl", "root": tmp_path}


@pytest.fixture
def home(world):
    return world["home"]


@pytest.fixture
def srv(start, world):
    return start(world["home"], world["anchor"])


@pytest.fixture
def cli(srv):
    return login(srv)


@pytest.fixture
def home_empty(world):
    return world["root"] / "fresh" / "home"


@pytest.fixture
def cli_empty(start, world, home_empty):
    return login(start(home_empty, world["anchor"]))


@pytest.fixture
def web(world):
    w = world["root"] / "web"
    (w / "sub").mkdir(parents=True)
    (w / "index.html").write_text("<p>desk</p>", encoding="utf-8")
    (w / "app.js").write_text("let x = 1;", encoding="utf-8")
    (w / "sub" / "page.html").write_text("<p>sub</p>", encoding="utf-8")
    (w / "out.txt").symlink_to(world["home"] / "ledger.jsonl")
    return w


@pytest.fixture
def cli_with_web(start, world, web):
    return login(start(world["home"], world["anchor"], web_dir=web))


def snapshot(root):
    root = Path(root)
    return {str(p.relative_to(root)): (p.read_bytes() if p.is_file() else None) for p in sorted(root.rglob("*"))}


def lines(path):
    return Path(path).read_bytes()


# ---- the key, the cookie, the host

def test_binds_127_0_0_1_only(srv):
    assert srv.server_address[0] == "127.0.0.1"


def test_key_sets_the_cookie_and_redirects(srv):
    r = Client(srv).request("GET", f"/?key={TOKEN}", cookie=None)
    assert r.status == 302 and r.header("Location") == "/"
    assert r.header("Set-Cookie") == f"twsig={TOKEN}; HttpOnly; SameSite=Strict; Path=/"
    assert r.header("Cache-Control") == "no-store"


def test_wrong_key_is_403(srv):
    for key in ("nope", TOKEN[:-1], TOKEN + "x", "", "%E4%B8%AD"):
        r = Client(srv).request("GET", f"/?key={key}", cookie=None)
        assert r.status == 403 and r.header("Set-Cookie") is None, key
        assert r.json == {"problems": ["not authorised"]}


def test_requests_without_the_cookie_are_403_and_change_nothing(srv, home):
    before = snapshot(home)
    c = Client(srv)
    for cookie in (None, "twsig=wrong", f"other={TOKEN}", "twsig=", "garbage;;=="):
        for method, path, body in [("GET", "/api/view", None), ("POST", "/api/event", EVENT),
                                   ("POST", "/api/run", {"update": False}), ("POST", "/api/setup", {"cash": 1}),
                                   ("POST", "/api/log/restart", {"confirm": True}), ("GET", "/", None),
                                   ("GET", "/api/nope", None), ("PUT", "/api/view", None)]:
            r = c.request(method, path, body, cookie=cookie)
            assert r.status == 403, (cookie, method, path, r.status)
            assert r.json == {"problems": ["not authorised"]}
    assert snapshot(home) == before and srv.spawned == []


def test_the_right_cookie_among_others_is_accepted(srv):
    c = Client(srv)
    assert c.request("GET", "/api/book", cookie=f"a=1; twsig={TOKEN};b=2").status == 200
    assert c.request("GET", "/api/book", cookie=f"a=1;  twsig={TOKEN}").status == 200
    assert c.request("GET", "/api/book", cookie=f'x="un[closed; twsig={TOKEN}; y=\\"').status == 200
    assert c.request("GET", "/api/book", cookie=f'twsig="{TOKEN}"').status == 200
    assert c.request("GET", "/api/book", cookie=f"twsigx={TOKEN}; xtwsig={TOKEN}").status == 403


def test_a_wrong_host_header_is_403(cli, srv, home):
    p = cli.port
    before = snapshot(home)
    for host in ("evil.example", f"evil.example:{p}", f"127.0.0.1:{p + 1}", "127.0.0.1", f"localhost.evil:{p}",
                 f"127.0.0.2:{p}"):
        assert cli.request("GET", "/api/book", host=host).status == 403, host
        assert cli.request("POST", "/api/event", EVENT, host=host).status == 403, host
        r = cli.request("GET", f"/?key={TOKEN}", cookie=None, host=host)        # the host comes before the key
        assert r.status == 403 and r.header("Set-Cookie") is None
    assert cli.request("GET", "/api/book", host=f"localhost:{p}").status == 200
    assert snapshot(home) == before


def test_a_request_without_a_host_header_is_403(cli):
    conn = http.client.HTTPConnection("127.0.0.1", cli.port, timeout=10)
    conn.putrequest("GET", "/api/book", skip_host=True)
    conn.putheader("Cookie", cli.cookie)
    conn.endheaders()
    r = conn.getresponse()
    assert r.status == 403
    conn.close()


def test_a_post_from_another_origin_is_403(cli, home):
    before = lines(home / "ledger.jsonl")
    for origin in ("http://evil.example", f"http://127.0.0.1:{cli.port + 1}", f"https://127.0.0.1:{cli.port}",
                   "null", ""):
        r = cli.request("POST", "/api/event", EVENT, headers={"Origin": origin})
        assert r.status == 403, origin
    assert lines(home / "ledger.jsonl") == before
    r = cli.request("POST", "/api/event", EVENT, headers={"Origin": f"http://localhost:{cli.port}"})
    assert r.status == 200
    r = cli.request("POST", "/api/event", EVENT, headers={"Origin": f"http://127.0.0.1:{cli.port}"})
    assert r.status == 200


def test_a_post_that_is_not_json_is_400(cli, home, srv):
    before = snapshot(home)
    cases = [
        ({"Content-Type": "text/plain"}, json.dumps(EVENT).encode()),
        ({"Content-Type": "application/x-www-form-urlencoded"}, b"a=1"),
        ({"Content-Type": "application/json; charset=latin-1"}, json.dumps(EVENT).encode()),
        ({"Content-Type": "application/jsonx"}, json.dumps(EVENT).encode()),
        ({"Content-Type": "application/json"}, b"[1, 2]"),
        ({"Content-Type": "application/json"}, b"{not json"),
        ({"Content-Type": "application/json"}, b'{"amount": NaN}'),
        ({"Content-Type": "application/json"}, b'{"amount": Infinity}'),
        ({"Content-Type": "application/json"}, b'{"note": "\xff"}'),
        ({"Content-Type": "application/json"}, b""),
    ]
    for headers, raw in cases:
        r = cli.request("POST", "/api/event", headers=headers, raw=raw)
        assert r.status == 400 and r.json["problems"], (headers, raw, r.status)
    for path in ("/api/run", "/api/setup", "/api/draw", "/api/log/restart"):
        assert cli.request("POST", path, headers={"Content-Type": "text/plain"}, raw=b"{}").status == 400
    assert snapshot(home) == before and srv.spawned == []
    r = cli.request("POST", "/api/event", headers={"Content-Type": "application/json; charset=UTF-8"},
                    raw=json.dumps(EVENT).encode())
    assert r.status == 200


def test_two_content_type_headers_are_400(cli, home):
    before = snapshot(home)
    conn = http.client.HTTPConnection("127.0.0.1", cli.port, timeout=10)
    body = json.dumps(EVENT).encode()
    conn.putrequest("POST", "/api/event", skip_host=True)
    for k, v in (("Host", f"127.0.0.1:{cli.port}"), ("Cookie", cli.cookie), ("Content-Type", "application/json"),
                 ("Content-Type", "text/plain"), ("Content-Length", str(len(body)))):
        conn.putheader(k, v)
    conn.endheaders()
    conn.send(body)
    r = Resp(conn.getresponse())
    conn.close()
    assert r.status == 400 and r.json == {"problems": ["content type: must be application/json"]}
    assert snapshot(home) == before


def slow_post(cli, path, length, chunks, every, cookie=True):
    """A raw POST declaring `length` bytes, then sending `chunks` one by one, `every` seconds apart, from a thread
    (stopping when the server has closed); returns (status, body as JSON, seconds until the answer)."""
    import time
    s = socket.create_connection(("127.0.0.1", cli.port), timeout=10)
    head = (f"POST {path} HTTP/1.1\r\nHost: 127.0.0.1:{cli.port}\r\nContent-Type: application/json\r\n"
            f"Content-Length: {length}\r\n" + (f"Cookie: {cli.cookie}\r\n" if cookie else "") + "\r\n")
    s.sendall(head.encode())
    done = threading.Event()

    def trickle():
        for c in chunks:
            if done.wait(every):
                return
            try:
                s.sendall(c)
            except OSError:
                return
    t = threading.Thread(target=trickle)
    started = time.monotonic()
    t.start()
    try:
        r = http.client.HTTPResponse(s)
        r.begin()
        data = r.read()
        took = time.monotonic() - started
    finally:
        done.set()
        t.join()
        s.close()
    return r.status, json.loads(data.decode()), took


def test_a_stalled_body_is_400_cut_off_and_calls_nothing(cli, srv, monkeypatch, capsys):
    monkeypatch.setattr(desk, "add_event", lambda *a: pytest.fail("add_event called"))
    srv.body_deadline = 0.5
    status, body, took = slow_post(cli, "/api/event", 100, [b"{}"], 0.01)
    assert (status, body) == (400, {"problems": ["body: cut off"]}) and took < 3
    assert capsys.readouterr().err == ""


def test_a_trickling_body_meets_one_deadline_for_the_whole_body(cli, srv, monkeypatch, capsys):
    monkeypatch.setattr(desk, "add_event", lambda *a: pytest.fail("add_event called"))
    srv.body_deadline = 0.5
    status, body, took = slow_post(cli, "/api/event", 100, [b" "] * 100, 0.05)     # 5 s in all if allowed
    assert (status, body) == (400, {"problems": ["body: cut off"]}) and took < 3
    status, body, took = slow_post(cli, "/api/event", 100, [b" "] * 100, 0.05, cookie=False)   # refused: drained
    assert (status, body) == (403, {"problems": ["not authorised"]}) and took < 3
    assert capsys.readouterr().err == ""


def test_the_body_deadline_is_ten_seconds_by_default(srv):
    assert srv.body_deadline == 10


def test_a_prober_never_makes_the_run_lock_refuse(srv, home):
    from twsig.daily import home as home_mod
    stop = threading.Event()

    def probe():
        while not stop.is_set():
            srv.lock_held()
    (home / ".lock").touch()
    t = threading.Thread(target=probe)
    t.start()
    try:
        got = []
        for _ in range(200):
            with home_mod.run_lock(home / ".lock") as held:
                got.append(held)
    finally:
        stop.set()
        t.join()
    assert got == [True] * 200


def raw_post(cli, length_header, body=b""):
    """A POST to /api/event with a hand-made Content-Length header (or none when `length_header` is None)."""
    conn = http.client.HTTPConnection("127.0.0.1", cli.port, timeout=10)
    conn.putrequest("POST", "/api/event", skip_host=True)
    conn.putheader("Host", f"127.0.0.1:{cli.port}")
    conn.putheader("Cookie", cli.cookie)
    conn.putheader("Content-Type", "application/json")
    if length_header is not None:
        conn.putheader("Content-Length", length_header)
    conn.endheaders()
    if body:
        conn.send(body)
    r = Resp(conn.getresponse())
    conn.close()
    return r


def test_a_body_length_that_is_missing_wrong_or_too_big_is_400_without_reading(cli, home):
    before = snapshot(home)
    for length in (None, "abc", "-1", "1e3", "\xb2", "+5", str(1024 * 1024 + 1), str(10 ** 12)):
        r = raw_post(cli, length)                 # nothing sent: a server that waited for a body would time out
        assert r.status == 400 and r.json["problems"], length
    body = json.dumps(EVENT).encode()
    assert raw_post(cli, str(len(body)), body).status == 200
    assert len(snapshot(home)["ledger.jsonl"].splitlines()) == len(before["ledger.jsonl"].splitlines()) + 1


def test_no_cors_headers(cli, srv):
    rs = [cli.request("GET", "/api/book"), cli.post("/api/event", EVENT), cli.request("OPTIONS", "/api/event"),
          cli.request("GET", "/api/nope"), Client(srv).request("GET", "/api/book", cookie=None),
          cli.request("POST", "/api/run", {"update": "yes"}),
          cli.request("GET", "/api/book", headers={"Origin": "http://evil.example"})]
    for r in rs:
        assert not [k for k, _ in r.headers if k.lower().startswith("access-control-")], r.headers


def test_unknown_paths_and_wrong_methods(cli, srv, home):
    before = snapshot(home)
    r = cli.request("GET", "/api/nope")
    assert r.status == 404 and r.json == {"problems": ["not found"]}
    for method, path in (("GET", "/api/event"), ("POST", "/api/view"), ("PUT", "/api/view"),
                         ("DELETE", "/api/event"), ("OPTIONS", "/api/event"), ("PATCH", "/api/book"),
                         ("HEAD", "/api/book")):
        r = cli.request(method, path, {} if method == "POST" else None)
        assert r.status == 405, (method, path)
        if method != "HEAD":
            assert r.json == {"problems": ["method not allowed"]}
    assert snapshot(home) == before and srv.spawned == []


def test_every_json_answer_carries_its_length_and_no_store(cli):
    for r in (cli.request("GET", "/api/book"), cli.request("GET", "/api/nope"), cli.post("/api/event", EVENT)):
        assert r.header("Content-Type") == "application/json; charset=utf-8"
        assert int(r.header("Content-Length")) == len(r.data)
        assert r.header("Cache-Control") == "no-store" and r.header("X-Content-Type-Options") == "nosniff"


def test_routes_are_the_table_the_server_dispatches_on():
    serve = serve_mod()
    assert set(serve.ROUTES) == {
        ("GET", p) for p in ("/api/status", "/api/view", "/api/day", "/api/series", "/api/market", "/api/book",
                             "/api/events", "/api/actions", "/api/scorecard", "/api/rules", "/api/anchor", "/api/setup",
                             "/api/run")} | {
        ("POST", p) for p in ("/api/event", "/api/draw", "/api/setup", "/api/run", "/api/log/restart")}
    assert len(serve.ROUTES) == len(set(serve.ROUTES))


def test_the_command_document_lists_exactly_the_routes():
    text = (config.ROOT / "docs" / "指令說明.md").read_text(encoding="utf-8")
    rows = set(re.findall(r"^\| (GET|POST) \| `(/api/[^`]+)` \|", text, flags=re.M))
    assert rows == set(serve_mod().ROUTES)


def test_connections_time_out_and_threads_are_daemons(srv):
    assert srv.RequestHandlerClass.timeout == 10 and srv.daemon_threads is True


def test_nothing_is_printed_per_request(cli, srv, capsys):
    cli.request("GET", f"/?key={TOKEN}", cookie=None)
    cli.request("GET", "/?key=wrong", cookie=None)
    cli.get("/api/book")
    cli.request("GET", "/api/nope")
    cli.request("BREW", "/api/book")
    cli.post("/api/event", EVENT)
    out = capsys.readouterr()
    assert out.out == "" and out.err == ""


# ---- static files

def test_static_files_stay_inside_the_web_folder(cli_with_web, home):
    c = cli_with_web
    r = c.request("GET", "/")
    assert r.status == 200 and r.data == b"<p>desk</p>" and r.header("Content-Type") == "text/html; charset=utf-8"
    assert r.header("Cache-Control") == "no-store" and r.header("X-Content-Type-Options") == "nosniff"
    r = c.request("GET", "/app.js")
    assert r.status == 200 and r.data == b"let x = 1;" and r.header("Content-Type").endswith("; charset=utf-8")
    assert c.request("GET", "/sub/page.html").data == b"<p>sub</p>"
    for path in ("/../home/ledger.jsonl", "/%2e%2e/home/ledger.jsonl", "/sub/../../home/ledger.jsonl",
                 "/%2E%2E%2Fhome%2Fledger.jsonl", "//etc/passwd", "/%2Fetc%2Fpasswd", "/out.txt", "/sub",
                 "/sub/", "/missing.html", "/%00", "/index.html%00.js"):
        r = c.request("GET", path)
        assert r.status == 404, (path, r.status)
        assert b"seq" not in r.data
    assert c.request("GET", "/", cookie=None).status == 403
    assert c.request("GET", "/app.js", cookie=None).status == 403
    assert c.request("POST", "/app.js", {}).status == 405


def test_without_a_web_folder_slash_is_404(cli):
    r = cli.request("GET", "/")
    assert r.status == 404 and r.json == {"problems": ["not found"]}


# ---- the endpoints

def test_get_endpoints_return_what_the_desk_functions_return(cli, home, world):
    assert cli.get("/api/view") == desk.view(home, NOW) and cli.get("/api/book") == desk.book(home)
    assert cli.get("/api/day")["date"] == D and cli.get("/api/series?code=1101")["code"] == "1101"
    assert cli.get("/api/series?code=9999") is None
    assert cli.get("/api/setup") == {"needed": False, "list_day": D, "today": "2026-11-28"}
    assert cli.get("/api/events") == ledger.read(home / "ledger.jsonl")
    assert cli.get("/api/actions") == desk.pending_actions(home, desk.book(home))
    assert cli.get("/api/actions") == [{"code": "2327", "market": "twse", "kind": "exr", "date": "2026-11-26"}]
    assert cli.get("/api/anchor") == desk.anchor(home, world["anchor"])
    assert cli.get("/api/book?asof=2026-09-30") == desk.book(home, "2026-09-30")
    assert cli.get("/api/book?asof=2026-09-30&other=1") == desk.book(home, "2026-09-30")
    assert cli.get("/api/rules") == rulespage.build(*RULES_ARGS)
    assert cli.get("/api/run") == {"running": False, "status": None}


def test_status_and_scorecard_are_the_files_or_null(cli, home):
    assert cli.get("/api/status") is None and cli.get("/api/scorecard") is None
    (home / "status.json").write_text('{"ok": true, "problems": []}', encoding="utf-8")
    (home / "scorecard.json").write_text('{"format": 1, "rows": []}', encoding="utf-8")
    assert cli.get("/api/status") == {"ok": True, "problems": []}
    assert cli.get("/api/scorecard") == {"format": 1, "rows": []}
    assert cli.get("/api/run") == {"running": False, "status": {"ok": True, "problems": []}}
    for name in ("status.json", "scorecard.json"):
        (home / name).write_text("{cut", encoding="utf-8")
        r = cli.request("GET", "/api/" + name[:-5])
        assert r.status == 400 and len(r.json["problems"]) == 1 and name in r.json["problems"][0]
    assert cli.request("GET", "/api/run").status == 400


def test_query_problems_are_400(cli):
    r = cli.request("GET", "/api/series")
    assert r.status == 400 and r.json == {"problems": ["code: missing"]}
    for q in ("2026-13-01", "", "x"):
        r = cli.request("GET", f"/api/book?asof={q}")
        assert r.status == 400 and r.json == {"problems": ["asof: must be a date YYYY-MM-DD or None"]}, q


def test_a_damaged_ledger_is_400_with_its_problems(cli, home):
    (home / "ledger.jsonl").write_bytes(lines(home / "ledger.jsonl") + b'{"cut')
    for path in ("/api/book", "/api/events", "/api/view", "/api/actions", "/api/setup"):
        r = cli.request("GET", path)
        assert r.status == 400 and any("cut off" in p for p in r.json["problems"]), path


def test_setup_is_not_needed_when_every_event_is_voided(cli, home):
    path = home / "ledger.jsonl"
    path.write_bytes(b"")
    assert cli.get("/api/setup") == {"needed": True, "list_day": D, "today": "2026-11-28"}
    desk.add_event(home, EVENT, NOW)
    desk.add_event(home, {"type": "void", "date": "2026-11-28", "target": 1}, NOW)
    assert cli.get("/api/setup") == {"needed": False, "list_day": D, "today": "2026-11-28"}


def test_setup_says_what_day_the_server_calls_today(cli):
    assert cli.get("/api/setup")["today"] == NOW.astimezone(TAIPEI).strftime("%Y-%m-%d")


def test_setup_today_is_the_taipei_date_of_the_servers_now(start, world):
    late = datetime.datetime(2026, 11, 28, 16, 30, tzinfo=datetime.timezone.utc)      # 00:30 on the 29th in Taipei
    srv = start(world["home"], world["anchor"])
    srv.now = lambda: late
    old = os.environ.get("TZ")
    os.environ["TZ"] = "America/Los_Angeles"                   # 08:30 on the 28th on this machine's clock
    time.tzset()
    try:
        assert late.astimezone().date().isoformat() == "2026-11-28"
        assert login(srv).get("/api/setup")["today"] == "2026-11-29"
    finally:
        if old is None:
            os.environ.pop("TZ", None)
        else:
            os.environ["TZ"] = old
        time.tzset()


def test_an_event_dated_on_that_today_is_accepted_and_the_day_after_is_refused(cli, home):
    today = cli.get("/api/setup")["today"]
    after = (datetime.date.fromisoformat(today) + datetime.timedelta(days=1)).isoformat()
    before = snapshot(home)
    r = cli.post("/api/event", {**EVENT, "date": after})
    assert r.status == 400 and r.json == {"problems": [f"date: {after} is after today ({today}, Taipei time)"]}
    assert snapshot(home) == before
    r = cli.post("/api/event", {**EVENT, "date": today})
    assert r.status == 200 and r.json["date"] == today


def test_rules_page_problems_are_400(cli, tmp_path, monkeypatch):
    monkeypatch.setattr(config, "RULES_DIR", tmp_path / "no-rules")
    r = cli.request("GET", "/api/rules")
    assert r.status == 400 and len(r.json["problems"]) == 1 and "rules.json" in r.json["problems"][0]


def test_list_day_refusal_is_400(cli, tmp_path, monkeypatch):
    bad = tmp_path / "bad.db"
    bad.write_bytes(b"not a database at all" * 100)
    monkeypatch.setattr(config, "TWSE_DB", bad)
    r = cli.request("GET", "/api/setup")
    assert r.status == 400 and r.json["problems"][0].startswith("the listed price data cannot be read")


def test_empty_home_returns_nulls_and_setup_needed(cli_empty, home_empty):
    c = cli_empty
    for path in ("/api/status", "/api/view", "/api/day", "/api/series?code=1101", "/api/scorecard"):
        assert c.get(path) is None, path
    assert c.get("/api/book") == ledger.book([]) and c.get("/api/events") == [] and c.get("/api/actions") == []
    assert c.get("/api/setup") == {"needed": True, "list_day": D, "today": "2026-11-28"}
    assert c.get("/api/run") == {"running": False, "status": None}
    assert c.get("/api/anchor") == {"problems": [], "last": None}
    assert not home_empty.exists() and not home_empty.parent.exists()


def test_post_event_appends_and_returns_the_line(cli, home):
    r = cli.post("/api/event", EVENT)
    assert r.status == 200
    assert r.json == {**EVENT, "seq": len(BASE) + 1, "at": "2026-11-28T10:00+08:00"}
    assert ledger.read(home / "ledger.jsonl")[-1] == r.json


def test_post_event_refusal_is_400_with_problems_and_changes_nothing(cli, home):
    before = snapshot(home)
    pick = {"type": "pick", "date": "2026-11-28", "code": "9999", "plan_date": D, "kind": "entry",
            "amount": PLAN["slots"]["amount"], "by": "user", "idea": None}
    for ev, msg in (({**EVENT, "date": "2026-11-29"}, "date: 2026-11-29 is after today (2026-11-28, Taipei time)"),
                    (pick, "9999 is not a candidate of the plan"), ({**EVENT, "seq": 9}, "seq: "),
                    ({"type": "nope"}, "type: must be one of")):
        r = cli.post("/api/event", ev)
        assert r.status == 400 and any(msg in p for p in r.json["problems"]), (ev, r.json)
    assert snapshot(home) == before


def test_post_setup_then_get_book(cli_empty, home_empty):
    payload = {"cash": 20000, "holdings": [{"code": "2330", "shares": 10, "cost": 500.0}]}
    r = cli_empty.post("/api/setup", payload)
    assert r.status == 200 and r.json["list_day"] == D
    assert [x["type"] for x in r.json["events"]] == ["cash", "open"]
    assert r.json["events"] == ledger.read(home_empty / "ledger.jsonl")
    bk = cli_empty.get("/api/book")
    assert bk["cash"] == 20000 and bk == desk.book(home_empty)
    assert cli_empty.get("/api/setup")["needed"] is False
    r = cli_empty.post("/api/setup", payload)
    assert r.status == 400 and r.json == {
        "problems": ["the ledger already has events; setup is only for an empty ledger"]}


def test_post_setup_refusal_names_the_row(cli_empty, home_empty):
    r = cli_empty.post("/api/setup", {"cash": 1, "holdings": [{"code": "2330", "shares": -1, "cost": 1.0}]})
    assert r.status == 400 and any(p.startswith("holdings[0].shares") for p in r.json["problems"])
    assert not home_empty.exists()


def test_post_draw(cli, home, monkeypatch):
    seen = []
    real = desk.draw

    def draw(h, kind, now, choose=None):
        seen.append((h, kind, now))
        return real(h, kind, now, choose=lambda n, k: list(range(k)))
    monkeypatch.setattr(desk, "draw", draw)
    r = cli.post("/api/draw", {"kind": "entry"})
    assert r.status == 200 and seen == [(home, "entry", NOW)]
    assert [x["code"] for x in r.json] == ["1802", "1803"] and r.json == ledger.read(home / "ledger.jsonl")[-2:]
    before = snapshot(home)
    r = cli.post("/api/draw", {"kind": "rebuy"})
    assert r.status == 400 and r.json == {"problems": [f"draw: no rebuy slot left in the plan of {D}"], "written": []}
    r = cli.post("/api/draw", {})
    assert r.status == 400 and r.json["problems"] == ["draw: kind must be entry or rebuy, not None"]
    assert r.json["written"] == []
    assert snapshot(home) == before


def test_a_draw_stopped_midway_reports_what_was_written(cli, monkeypatch, capsys):
    line = {"type": "pick", "code": "1802", "seq": 4}

    def refused(h, kind, now, choose=None):
        raise desk.Refused(["ledger is in use by another writer"], [line])

    def disk(h, kind, now, choose=None):
        e = OSError(28, "No space left on device")
        e.written = [line]
        raise e
    monkeypatch.setattr(desk, "draw", refused)
    r = cli.post("/api/draw", {"kind": "entry"})
    assert r.status == 400 and r.json == {"problems": ["ledger is in use by another writer"], "written": [line]}
    monkeypatch.setattr(desk, "draw", disk)
    r = cli.post("/api/draw", {"kind": "entry"})
    assert r.status == 500 and r.json == {"problems": ["internal error: OSError"], "written": [line]}
    assert "OSError" in capsys.readouterr().err


def test_two_run_requests_start_one_process(cli, srv):
    r1, r2 = cli.post("/api/run", {"update": False}), cli.post("/api/run", {"update": False})
    assert (r1.status, r2.status) == (202, 409) and len(srv.spawned) == 1
    assert r1.json == {"started": True} and r2.json == {"problems": ["a run is already in progress"]}
    assert srv.spawned[0].update is False
    assert cli.get("/api/run")["running"] is True
    srv.spawned[0].finish()
    assert cli.get("/api/run")["running"] is False
    assert cli.post("/api/run", {"update": True}).status == 202 and srv.spawned[1].update is True


def parallel(n, fn):
    """Run `fn()` in `n` threads released together by a barrier; returns the results (an exception is a result)."""
    gate, out = threading.Barrier(n), []

    def one():
        gate.wait()
        try:
            out.append(fn())
        except Exception as e:                   # noqa: BLE001 -- a reset connection must fail the assertion
            out.append(e)
    ts = [threading.Thread(target=one) for _ in range(n)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    return out


def test_concurrent_run_requests_start_one_process(cli, srv):
    out = parallel(8, lambda: cli.post("/api/run", {"update": False}).status)
    assert sorted(out, key=str) == [202] + [409] * 7 and len(srv.spawned) == 1


def test_bursts_of_parallel_requests_are_all_answered(cli, srv):
    assert srv.request_queue_size >= 128
    for _ in range(20):
        out = parallel(16, lambda: cli.request("GET", "/api/book").status)
        assert out == [200] * 16, out


def test_run_needs_a_boolean_update(cli, srv):
    for body in ({}, {"update": "yes"}, {"update": 1}, {"update": None}):
        r = cli.post("/api/run", body)
        assert r.status == 400 and r.json == {"problems": ["update: must be true or false"]}, body
    assert srv.spawned == []


def test_run_is_refused_while_another_process_holds_the_lock(cli, srv, home):
    fd = os.open(home / ".lock", os.O_RDWR | os.O_CREAT, 0o644)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        r = cli.post("/api/run", {"update": False})
        assert r.status == 409 and r.json == {"problems": ["a run is already in progress"]}
        assert cli.get("/api/run")["running"] is True and srv.spawned == []
        fcntl.flock(fd, fcntl.LOCK_UN)
        assert cli.get("/api/run")["running"] is False
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)        # the probe left the lock free
        fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        os.close(fd)
    assert cli.post("/api/run", {"update": False}).status == 202


def test_the_run_probe_creates_no_lock_file(cli, home):
    assert not (home / ".lock").exists()
    assert cli.get("/api/run")["running"] is False
    assert not (home / ".lock").exists()


def test_a_failed_spawn_is_500_and_no_run_is_believed_in_progress(start, world, capsys):
    calls = []

    def spawn(update):
        calls.append(update)
        if len(calls) == 1:
            raise OSError(5, "Input/output error")
        return FakeRun(update)
    c = login(start(world["home"], world["anchor"], spawn=spawn))
    r = c.post("/api/run", {"update": True})
    assert r.status == 500 and r.json == {"problems": ["internal error: OSError"]}
    assert c.get("/api/run")["running"] is False
    assert c.post("/api/run", {"update": True}).status == 202 and calls == [True, True]
    capsys.readouterr()


def test_the_default_spawn_starts_the_daily_command(tmp_path):
    serve = serve_mod()
    h, a = tmp_path / "h", tmp_path / "a.jsonl"
    assert serve.daily_argv(h, a, True) == [sys.executable, "-m", "twsig", "daily", "--home", str(h),
                                            "--anchor", str(a)]
    assert serve.daily_argv(h, a, False)[-1] == "--no-update"


def test_restart_needs_confirm_and_reports_refusal(cli, home, srv):
    before = snapshot(home)
    for body in ({}, {"confirm": False}, {"confirm": 1}, {"confirm": "true"}, {"confirm": True, "x": 1}):
        r = cli.post("/api/log/restart", body)
        assert r.status == 400 and r.json == {"problems": ["confirm: must be true"]}, body
    r = cli.post("/api/log/restart", {"confirm": True})
    assert r.status == 400 and r.json == {"problems": ["the log and the anchor agree; there is nothing to restart"]}
    assert snapshot(home) == before


def test_restart_calls_restart_with_the_rule_file_and_the_time(cli, home, world, monkeypatch):
    seen = []
    out = {"old_log": "notify.x.old.jsonl", "old_anchor": None, "resume_after": D, "problems_before": ["p"]}

    def fake(h, a, at, version, decided):
        seen.append((h, a, at, version, decided))
        return out
    monkeypatch.setattr(restart, "restart", fake)
    r = cli.post("/api/log/restart", {"confirm": True})
    rule = json.loads((config.RULES_DIR / "rules.json").read_text(encoding="utf-8"))
    assert r.status == 200 and r.json == out
    assert seen == [(home, world["anchor"], "2026-11-28T10:00+08:00", rule["version"], rule["decided_on"])]


def test_restart_failure_is_500_with_its_problem(cli, monkeypatch, capsys):
    def fails(*a):
        raise restart.Failed("move the old log aside (x): OSError: boom")
    monkeypatch.setattr(restart, "restart", fails)
    r = cli.post("/api/log/restart", {"confirm": True})
    assert r.status == 500 and r.json == {"problems": ["move the old log aside (x): OSError: boom"]}
    capsys.readouterr()


def test_restart_is_refused_while_this_servers_run_is_going(cli, srv, monkeypatch):
    monkeypatch.setattr(restart, "restart", lambda *a: pytest.fail("restart called"))
    assert cli.post("/api/run", {"update": False}).status == 202
    r = cli.post("/api/log/restart", {"confirm": True})
    assert r.status == 400 and r.json == {"problems": ["another run is in progress"]}


def test_restart_with_an_unreadable_rule_file_is_400(cli, tmp_path, monkeypatch):
    monkeypatch.setattr(config, "RULES_DIR", tmp_path / "no-rules")
    r = cli.post("/api/log/restart", {"confirm": True})
    assert r.status == 400 and r.json["problems"][0].startswith("rule file ")


def test_an_internal_error_is_500_without_details(cli, monkeypatch, capsys):
    def boom(home, now):
        raise RuntimeError("detail that stays on the server")
    monkeypatch.setattr(desk, "view", boom)
    r = cli.request("GET", "/api/view")
    assert r.status == 500 and r.json == {"problems": ["internal error: RuntimeError"]}
    assert b"detail" not in r.data
    err = capsys.readouterr().err
    assert "RuntimeError: detail that stays on the server" in err and "Traceback" in err
    assert TOKEN not in err and "Cookie" not in err


# ---- imports and the command

def test_serve_module_imports_no_pandas(tmp_path):
    code = f"""
import sys, threading, http.client, json
from pathlib import Path
from twsig import serve
s = serve.make_server(Path({str(tmp_path / 'home')!r}), Path({str(tmp_path / 'a.jsonl')!r}), "t" * 43,
                      spawn=lambda u: None)
threading.Thread(target=s.serve_forever, daemon=True).start()
port = s.server_address[1]
def get(path):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    c.request("GET", path, headers={{"Cookie": "twsig=" + "t" * 43}})
    r = c.getresponse(); r.read(); c.close(); return r.status
print(get("/api/view"), get("/api/rules"), get("/api/book"), get("/api/setup"))
s.shutdown(); s.server_close()
print('pandas' in sys.modules, 'numpy' in sys.modules)
"""
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=PYTHONPATH_SRC,
                         timeout=60)
    assert out.stdout.split() == ["200", "200", "200", "200", "False", "False"], out.stderr
    out = subprocess.run([sys.executable, "-c", "import sys; from twsig import __main__, serve; "
                          "print('pandas' in sys.modules, 'numpy' in sys.modules)"],
                         capture_output=True, text=True, env=PYTHONPATH_SRC)
    assert out.stdout.split() == ["False", "False"], out.stderr


def start_command(tmp_path, *extra):
    return subprocess.Popen([sys.executable, "-m", "twsig", "serve", "--home", str(tmp_path / "home"), "--anchor",
                             str(tmp_path / "keep" / "anchor.jsonl"), *extra],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=PYTHONPATH_SRC)


@pytest.mark.parametrize("sig", [signal.SIGTERM, signal.SIGINT])
def test_serve_command_prints_one_json_line_and_serves(tmp_path, sig):
    (tmp_path / "web").mkdir()
    (tmp_path / "web" / "index.html").write_text("<p>hi</p>", encoding="utf-8")
    p = start_command(tmp_path, "--port", "0", "--web", str(tmp_path / "web"))
    try:
        first = json.loads(p.stdout.readline())
        port = first["port"]
        assert set(first) == {"url", "port"} and isinstance(port, int) and port > 0
        assert first["url"].startswith(f"http://127.0.0.1:{port}/?key=")
        key = first["url"].split("?key=", 1)[1]
        assert len(key) >= 43
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        conn.request("GET", f"/?key={key}")
        r = conn.getresponse()
        r.read()
        assert r.status == 302
        cookie = r.getheader("Set-Cookie").split(";")[0]
        conn.close()
        for path, want in (("/api/setup", 200), ("/", 200)):
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
            conn.request("GET", path, headers={"Cookie": cookie})
            r = conn.getresponse()
            body = r.read()
            assert r.status == want, body
            conn.close()
        assert body == b"<p>hi</p>"
    finally:
        p.send_signal(sig)
        out, err = p.communicate(timeout=20)
    assert p.returncode == 0, err
    assert out == "" and err == ""
    assert not (tmp_path / "home").exists()


def test_serve_command_with_a_taken_port_fails_with_one_line(tmp_path):
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    s.listen(1)
    try:
        p = start_command(tmp_path, "--port", str(s.getsockname()[1]))
        out, err = p.communicate(timeout=20)
    finally:
        s.close()
    assert p.returncode != 0 and out == ""
    assert len(err.strip().splitlines()) == 1 and "serve:" in err
