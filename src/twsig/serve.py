"""The local server: the desk's shared functions (`daily.desk`) over HTTP, for the Mac app's pages.

It listens on 127.0.0.1 only. Every request must name the server in `Host` (`127.0.0.1:<port>` or
`localhost:<port>`) and carry this launch's key in the cookie `twsig`, which `GET /?key=<key>` sets; a POST must
also be same-origin (an `Origin` header, when present, is this server), `Content-Type: application/json` and a
JSON object of at most 1 MB with a correct `Content-Length`. Checks are made in this order: Host, the key (for
`GET /?key=`), the cookie, the route and method, then for a POST the origin, the content type, the length and the
body; a request refused by any of them calls no desk function, starts nothing and touches no file. No
`Access-Control-*` header is ever sent, nothing is logged per request (the key would be in the request line), and
only an internal error writes to stderr (its traceback).

The desk functions do their own locking (`ledger.transaction`); the server adds only a thread lock around "is a
run in progress" and starting one, so two clicks start one daily run. Standard library and the fast modules only
(no pandas, no numpy; `desk.draw` imports numpy for its default draw).
"""
from __future__ import annotations

import datetime
import fcntl
import hmac
import http.server
import json
import mimetypes
import os
import stat
import subprocess
import sys
import threading
import time
import traceback
from pathlib import Path
from urllib.parse import parse_qs, unquote

from twsig import config, ledger, rulespage, taipei
from twsig.daily import desk, restart

COOKIE = "twsig"
MAX_BODY = 1024 * 1024                     # bytes
TIMEOUT = 10                               # seconds a connection may stall
BODY_DEADLINE = 10                         # seconds a whole request body may take (`Server.body_deadline`)
NOT_AUTHORISED = ["not authorised"]
RUNNING = ["a run is already in progress"]
_TEXT_TYPES = ("application/javascript", "application/json", "image/svg+xml")


class _Answer(Exception):
    """A finished answer raised from inside a route: `status` and the JSON `obj`."""

    def __init__(self, status: int, obj):
        super().__init__(status)
        self.status, self.obj = status, obj


def _no_constant(name):
    raise ValueError(f"{name} is not allowed")


def _json_file(path: Path):
    """The JSON content of a file the daily run writes; None when it does not exist; a refusal naming the file
    when it cannot be read or parsed."""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    except (OSError, UnicodeDecodeError) as e:
        raise desk.Refused([f"{path} cannot be read ({type(e).__name__})"]) from None
    try:
        return json.loads(text, parse_constant=_no_constant)
    except (ValueError, RecursionError) as e:
        raise desk.Refused([f"{path} cannot be read as JSON ({type(e).__name__})"]) from None


def _internal(e: BaseException) -> list:
    traceback.print_exception(type(e), e, e.__traceback__, file=sys.stderr)
    return [f"internal error: {type(e).__name__}"]


# ---- the routes: (server, query, body) -> (status, JSON value)

def _get_status(s, q, b):
    return 200, _json_file(s.home / "status.json")


def _get_view(s, q, b):
    return 200, desk.view(s.home, s.now())


def _get_day(s, q, b):
    return 200, desk.day(s.home)


def _get_series(s, q, b):
    if "code" not in q:
        raise desk.Refused(["code: missing"])
    return 200, desk.series(s.home, q["code"][0])


def _get_market(s, q, b):
    return 200, desk.market_series(s.home)


def _get_book(s, q, b):
    return 200, desk.book(s.home, q["asof"][0] if "asof" in q else None)


def _get_events(s, q, b):
    return 200, ledger.read(s.home / "ledger.jsonl")


def _get_actions(s, q, b):
    return 200, desk.pending_actions(s.home, desk.book(s.home))


def _get_scorecard(s, q, b):
    return 200, _json_file(s.home / "scorecard.json")


def _get_rules(s, q, b):
    try:
        return 200, rulespage.build(config.RULES_DIR / "rules.json", config.REPORTS / "回測結果.json",
                                    config.REPORTS / "探索" / "個股比例.json")
    except ValueError as e:                  # the module's own messages: file names and keys only
        raise desk.Refused([" ".join(str(e).split())]) from None


def _get_anchor(s, q, b):
    return 200, desk.anchor(s.home, s.anchor)


def _get_setup(s, q, b):
    needed = ledger.read(s.home / "ledger.jsonl") == []        # no line at all; a voided event is a line
    return 200, {"needed": needed, "list_day": desk.list_day(), "today": taipei.taipei_today(s.now())}


def _get_run(s, q, b):
    return 200, {"running": s.running(), "status": _json_file(s.home / "status.json")}


def _post_event(s, q, b):
    return 200, desk.add_event(s.home, b, s.now())


def _post_draw(s, q, b):
    try:
        return 200, desk.draw(s.home, b.get("kind"), s.now())
    except desk.Refused as e:
        raise _Answer(400, {"problems": e.problems, "written": e.written}) from None
    except Exception as e:
        raise _Answer(500, {"problems": _internal(e), "written": list(getattr(e, "written", []))}) from None


def _post_setup(s, q, b):
    day = desk.list_day()
    return 200, {"list_day": day, "events": desk.setup(s.home, b, s.now(), day)}


def _post_run(s, q, b):
    update = b.get("update")
    if not isinstance(update, bool):
        raise desk.Refused(["update: must be true or false"])
    with s.guard:
        if s.child_running() or s.lock_held():
            return 409, {"problems": RUNNING}
        s.child = s.spawn(update)            # when spawn raises, no run is believed in progress
    return 202, {"started": True}


def _post_restart(s, q, b):
    if set(b) != {"confirm"} or b["confirm"] is not True:
        raise desk.Refused(["confirm: must be true"])
    version, decided = restart.rule_identity(config.RULES_DIR / "rules.json")
    with s.guard:                            # no run is started by this server meanwhile
        if s.child_running():
            raise desk.Refused(["another run is in progress"])
        try:
            out = restart.restart(s.home, s.anchor, taipei.taipei_stamp(s.now()), version, decided)
        except restart.Failed as e:
            traceback.print_exception(type(e), e, e.__traceback__, file=sys.stderr)
            raise _Answer(500, {"problems": [str(e)]}) from None
    return 200, out


_HANDLERS = {
    ("GET", "/api/status"): _get_status,
    ("GET", "/api/view"): _get_view,
    ("GET", "/api/day"): _get_day,
    ("GET", "/api/series"): _get_series,
    ("GET", "/api/market"): _get_market,
    ("GET", "/api/book"): _get_book,
    ("GET", "/api/events"): _get_events,
    ("GET", "/api/actions"): _get_actions,
    ("GET", "/api/scorecard"): _get_scorecard,
    ("GET", "/api/rules"): _get_rules,
    ("GET", "/api/anchor"): _get_anchor,
    ("GET", "/api/setup"): _get_setup,
    ("GET", "/api/run"): _get_run,
    ("POST", "/api/event"): _post_event,
    ("POST", "/api/draw"): _post_draw,
    ("POST", "/api/setup"): _post_setup,
    ("POST", "/api/run"): _post_run,
    ("POST", "/api/log/restart"): _post_restart,
}
ROUTES = tuple(_HANDLERS)                   # (method, path) of every route the server dispatches on
_PATHS = {p for _, p in ROUTES}


# ---- the server

def daily_argv(home, anchor, update: bool) -> list:
    """The command line of the daily run the server starts."""
    argv = [sys.executable, "-m", "twsig", "daily", "--home", str(home), "--anchor", str(anchor)]
    return argv if update else argv + ["--no-update"]


class Server(http.server.ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False              # a port another program listens on is an error
    request_queue_size = 128                 # a page loads several endpoints at once

    def __init__(self, home, anchor, token: str, web_dir, port: int, spawn, now):
        if not isinstance(token, str) or not token:
            raise ValueError("the key must be a non-empty string")
        self.home, self.anchor = Path(home), Path(anchor)
        self.key = token.encode("utf-8")
        self.web_dir = None if web_dir is None else Path(web_dir)
        self.now = now or (lambda: datetime.datetime.now(taipei.TAIPEI))
        self.spawn = spawn or (lambda update: subprocess.Popen(
            daily_argv(self.home, self.anchor, update), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, start_new_session=True))
        self.guard = threading.Lock()
        self.child = None
        self.body_deadline = BODY_DEADLINE
        if self.web_dir is not None:
            mimetypes.init()
        super().__init__(("127.0.0.1", port), _Handler)
        p = self.server_address[1]
        self.hosts = {f"127.0.0.1:{p}", f"localhost:{p}"}
        self.origins = {f"http://{h}" for h in self.hosts}

    def child_running(self) -> bool:
        """Is the run this server started still going (call with `guard` held)? A finished one is reaped."""
        if self.child is not None and self.child.poll() is not None:
            self.child = None
        return self.child is not None

    def lock_held(self) -> bool:
        """Does another process hold `<home>/.lock` (the daily run's lock, `daily.home.run_lock`)? The same
        non-waiting flock, released at once; no lock file is created."""
        try:
            fd = os.open(self.home / ".lock", os.O_RDWR)
        except (FileNotFoundError, NotADirectoryError):
            return False
        try:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return True
            fcntl.flock(fd, fcntl.LOCK_UN)
            return False
        finally:
            os.close(fd)

    def running(self) -> bool:
        with self.guard:
            return self.child_running() or self.lock_held()


def make_server(home: Path, anchor: Path, token: str, web_dir: "Path | None" = None, port: int = 0, spawn=None,
                now=None) -> http.server.ThreadingHTTPServer:
    """A server bound to 127.0.0.1:`port` (0: the system picks; see `server_address`), not yet serving.
    `spawn(update)` starts the daily run and returns an object with `poll()` (None while it runs); the default
    starts `python -m twsig daily` in its own session. `now()` is the current time (default: now, Taipei)."""
    return Server(home, anchor, token, web_dir, port, spawn, now)


class _Handler(http.server.BaseHTTPRequestHandler):
    timeout = TIMEOUT
    server_version = "twsig"
    sys_version = ""

    def log_message(self, format, *args):          # nothing per request: the request line may hold the key
        pass

    def do_GET(self):
        self._handle()

    def do_POST(self):
        self._handle()

    def __getattr__(self, name):                   # every other method gets the same checks, then 405
        if name.startswith("do_"):
            return self._handle
        raise AttributeError(name)

    # ---- answering

    def _send(self, status: int, data: bytes, ctype, extra=()):
        self._drain()
        try:
            self.send_response(status)
            if ctype:
                self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            for k, v in extra:
                self.send_header(k, v)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(data)
        except OSError:                      # the client has gone: close quietly
            self.close_connection = True

    def _json(self, status: int, obj):
        try:
            data = json.dumps(obj, ensure_ascii=False, allow_nan=False).encode("utf-8")
        except (TypeError, ValueError) as e:
            status, data = 500, json.dumps({"problems": _internal(e)}).encode("utf-8")
        self._send(status, data, "application/json; charset=utf-8")

    def _read(self, n: int):
        """The next `n` bytes of the body, or None when the client stops sending (end of stream or no byte for
        TIMEOUT seconds) or the whole body takes longer than the server's `body_deadline`."""
        deadline = time.monotonic() + self.server.body_deadline
        parts, got = [], 0
        try:
            while got < n:
                left = deadline - time.monotonic()
                if left <= 0:
                    return None
                self.connection.settimeout(min(left, TIMEOUT))
                chunk = self.rfile.read1(min(n - got, 65536))
                if not chunk:
                    return None
                parts.append(chunk)
                got += len(chunk)
        except OSError:                      # socket.timeout included
            return None
        finally:
            self.connection.settimeout(TIMEOUT)
        return b"".join(parts)

    def _drain(self):
        """Read and drop a body that was not read (so closing the connection does not reset it before the
        client has the answer); only a valid length up to MAX_BODY, only once, within the body deadline."""
        n, self._unread = getattr(self, "_unread", 0), 0
        if n > 0 and self._read(n) is None:
            self.close_connection = True

    # ---- the checks

    def _cookie_ok(self) -> bool:
        """Is this launch's key among the request's cookies? Parsed by hand (`name=value` pairs split on `;`), so
        a malformed cookie of another program on 127.0.0.1 does not hide ours."""
        for header in self.headers.get_all("Cookie") or []:
            for pair in header.split(";"):
                name, eq, value = pair.partition("=")
                value = value.strip()
                if len(value) >= 2 and value[0] == value[-1] == '"':
                    value = value[1:-1]
                if eq and name.strip() == COOKIE and hmac.compare_digest(value.encode("utf-8"), self.server.key):
                    return True
        return False

    def _length(self):
        """The one `Content-Length`, a whole number from 0 to MAX_BODY; None otherwise."""
        length = self.headers.get_all("Content-Length") or []
        text = length[0].strip() if len(length) == 1 else ""
        if not (text.isascii() and text.isdigit()) or int(text) > MAX_BODY:
            return None
        return int(text)

    def _body(self):
        """The POST checks after the route: origin, content type, length, a JSON object. Raises _Answer."""
        s = self.server
        origin = self.headers.get_all("Origin")
        if origin is not None and (len(origin) != 1 or origin[0] not in s.origins):
            raise _Answer(403, {"problems": NOT_AUTHORISED})
        ctypes = self.headers.get_all("Content-Type") or []
        ctype = ctypes[0] if len(ctypes) == 1 else ""
        main, *params = [x.strip().lower() for x in ctype.split(";")]
        if main != "application/json" or any(p.replace('"', "") != "charset=utf-8" for p in params):
            raise _Answer(400, {"problems": ["content type: must be application/json"]})
        n = self._length()
        if n is None:
            raise _Answer(400, {"problems": [f"content length: must be given, a whole number of bytes up to "
                                             f"{MAX_BODY}"]})
        self._unread = 0
        data = self._read(n)
        if data is None:
            raise _Answer(400, {"problems": ["body: cut off"]})
        try:
            body = json.loads(data.decode("utf-8"), parse_constant=_no_constant)
        except UnicodeDecodeError:
            raise _Answer(400, {"problems": ["body: not UTF-8"]}) from None
        except (ValueError, RecursionError) as e:
            raise _Answer(400, {"problems": [f"body: not valid JSON ({type(e).__name__})"]}) from None
        if not isinstance(body, dict):
            raise _Answer(400, {"problems": ["body: must be a JSON object"]})
        return body

    def _handle(self):
        s, method = self.server, self.command
        self._unread = self._length() or 0
        path, _, query = self.path.partition("#")[0].partition("?")
        q = parse_qs(query, keep_blank_values=True)
        hosts = self.headers.get_all("Host") or []
        if len(hosts) != 1 or hosts[0] not in s.hosts:
            return self._json(403, {"problems": NOT_AUTHORISED})
        if method == "GET" and path == "/" and "key" in q:
            if not hmac.compare_digest(q["key"][0].encode("utf-8"), s.key):
                return self._json(403, {"problems": NOT_AUTHORISED})
            cookie = f"{COOKIE}={s.key.decode('utf-8')}; HttpOnly; SameSite=Strict; Path=/"
            return self._send(302, b"", None, [("Location", "/"), ("Set-Cookie", cookie)])
        if not self._cookie_ok():
            return self._json(403, {"problems": NOT_AUTHORISED})
        fn = _HANDLERS.get((method, path))
        if fn is None:
            if path in _PATHS or (not path.startswith("/api/") and method != "GET"):
                return self._json(405, {"problems": ["method not allowed"]})
            if path.startswith("/api/"):
                return self._json(404, {"problems": ["not found"]})
            return self._static(path)
        try:
            body = None
            if method == "POST":
                body = self._body()
            status, obj = fn(s, q, body)
        except _Answer as a:
            status, obj = a.status, a.obj
        except (desk.Refused, ledger.LedgerError, restart.Refused) as e:
            status, obj = 400, {"problems": list(e.problems)}
        except Exception as e:
            status, obj = 500, {"problems": _internal(e)}
        return self._json(status, obj)

    def _static(self, path: str):
        """A regular file inside `web_dir` (`/` is index.html); anything else is 404."""
        root = self.server.web_dir
        try:
            rel = "index.html" if path == "/" else unquote(path, errors="strict")[1:]
            if root is None or not rel or rel.startswith("/") or "\x00" in rel:
                raise FileNotFoundError(path)
            base = root.resolve(strict=True)
            target = (base / rel).resolve(strict=True)
            if base not in target.parents or not stat.S_ISREG(os.stat(target).st_mode):
                raise FileNotFoundError(path)
            data = target.read_bytes()
        except (OSError, ValueError, RuntimeError):
            return self._json(404, {"problems": ["not found"]})
        ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in _TEXT_TYPES:
            ctype += "; charset=utf-8"
        return self._send(200, data, ctype)
