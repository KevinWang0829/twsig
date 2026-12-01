"""The notification log: which notifications a day's state gives rise to, and an append-only, tamper-evident
record of them (JSON Lines, a SHA-256 hash chain). The format is docs/每日狀態格式.md, section 「通知紀錄」.

`derive` is a pure function of one day's state dict. `append` only ever adds lines at the end of the file and
`verify` re-checks the whole chain; the log says what the tool said, never whether anyone acted on it.
"""
from __future__ import annotations

import contextlib
import datetime
import fcntl
import hashlib
import json
import os
import re
import time
from pathlib import Path

from . import fsutil

MARKET_KINDS = ("shock", "rebound", "trend")
STOCK_KINDS = ("exit", "rebuy", "revenue", "crowd", "notice")
ENTRY_FIELDS = ("id", "date", "kind", "code", "name", "market", "tested", "level", "price", "detail",
                "rules_version")
LINE_FIELDS = ENTRY_FIELDS + ("backfilled", "written_on", "seq", "prev", "hash")
GENESIS = "0" * 64
DAY_KIND = "day"
DAY_DETAIL_KEYS = ("notices", "inputs_sha256", "state_sha256", "plan_sha256", "written_at", "provisional_seen",
                   "provisional_same")
RESTART_KIND = "restart"
RESTART_DETAIL_KEYS = ("old_log", "old_lines", "old_last_hash", "old_sha256", "resume_after", "problems",
                       "old_anchor")
_SHA256 = re.compile(r"[0-9a-f]{64}")
_WRITTEN_AT = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d\+08:00")


class LogDamaged(RuntimeError):
    """The log fails `verify` (or lacks its final newline); nothing is appended to it."""


class DayClosed(RuntimeError):
    """A new entry is dated on or before a day the log has already closed with its `day` line."""


class LogLocked(RuntimeError):
    """Another run holds the log's lock and did not let go within the waiting time."""


def canon(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, allow_nan=False)


def _id(date: str, kind: str, code, discriminator: str = "") -> str:
    return hashlib.sha1(f"{date}|{kind}|{code or ''}|{discriminator}".encode("utf-8")).hexdigest()


def _entry(s: dict, kind: str, code, name, market, level, price, detail, discriminator: str = "",
           tested=None) -> dict:
    """`tested`: a stock entry's `tested` (inside the tested stock range on the day); None for market kinds."""
    return {"id": _id(s["date"], kind, code, discriminator), "date": s["date"], "kind": kind, "code": code,
            "name": name, "market": market, "tested": tested, "level": level, "price": price, "detail": detail,
            "rules_version": s["rules_version"]}


def _market_entries(s: dict) -> list:
    m = s["market"]
    px = m["index_close"]
    out = []
    if m["shock"]["alert_today"]:
        out.append(_entry(s, "shock", None, None, None, m["shock"]["level"], px,
                          {"dd20": m["dd20"], "above200": m["shock"]["above200"]}))
    if m["rebound"]["today"]:
        out.append(_entry(s, "rebound", None, None, None, m["rebound"]["level"], px,
                          {"limit_up": m["rebound"]["limit_up"], "limit_up_markets": m["rebound"]["limit_up_markets"],
                           "limit_up_level": m["rebound"]["limit_up_level"]}))
    if m["trend"]["changed_today"] and s["settings"]["trend_rule"]:
        out.append(_entry(s, "trend", None, None, None, m["trend"]["level"], px, {"out": m["trend"]["out"]}))
    return out


def _stock_entries(s: dict, e: dict) -> list:
    date, code = s["date"], e["code"]

    def mk(kind, level, detail, disc=""):
        return _entry(s, kind, code, e["name"], e["market"], level, e["close"], detail, disc, bool(e["tested"]))

    core = bool(e.get("core"))          # the core position (0050): no exit, buy-back or crowd notification
    out = []
    x = e.get("exit")
    if x and not core and x["breached_on"] == date:
        out.append(mk("exit", x["level"], {"rule": x["rule"], "line": x["line"], "distance": x["distance"],
                                           "breached_at_entry": x["breached_at_entry"],
                                           "effective_date": e["effective_date"]}, e["effective_date"]))
    r = e.get("rebuy")
    if r and not core and r["met_first_on"] == date:
        out.append(mk("rebuy", r["level"], {"sessions_elapsed": r["sessions_elapsed"],
                                            "effective_date": e["effective_date"]}))
    v = e.get("revenue")
    if v and e["role"] in ("holding", "idea") and v["published_today"] and v["ratio"] is not None:
        out.append(mk("revenue", v["level"], {k: v[k] for k in ("month", "ratio", "rank_pct", "at_high")}))
    c = e.get("crowd")
    if c and not core and c["event_date"] == date and c["top_third"]:
        out.append(mk("crowd", c["level"], {"event_date": c["event_date"], "score_pct": c["score_pct"]}))
    for n in e.get("notices") or []:
        if n["new_today"]:
            out.append(mk("notice", n["level"], {k: n[k] for k in ("kind", "start", "end", "detail")},
                          f"{n['kind']}|{n['start']}"))
    return out


def day_entry(state: dict, notices: int, hashes: dict, written_at: str, provisional) -> dict:
    """The closing line of a processed day. `hashes` has inputs_sha256, state_sha256 and plan_sha256 (64 hex
    digits or None); `provisional` is None (no provisional list the evening before) or {"same": bool};
    `written_at` is Taipei time YYYY-MM-DDTHH:MM+08:00, given by the caller (no clock is read here)."""
    detail = {"notices": notices, **{k: hashes[k] for k in ("inputs_sha256", "state_sha256", "plan_sha256")},
              "written_at": written_at, "provisional_seen": provisional is not None,
              "provisional_same": None if provisional is None else provisional["same"]}
    return _entry(state, DAY_KIND, None, None, None, "", state["market"]["index_close"], detail)


def restart_entry(date: str, detail: dict, rules_version: str) -> dict:
    """The first line of a log begun after the old one (or its anchor) was found damaged. `detail` has old_log
    (the old file's new name, or None), old_lines, old_last_hash, old_sha256, resume_after (the last day taken
    as final from the stored files, or None), problems (what was found wrong before the restart) and old_anchor
    ({"count", "last_hash"} of the old anchor file's last line, or None); `date` is resume_after, or the rule
    file's decision date."""
    return {"id": _id(date, RESTART_KIND, None), "date": date, "kind": RESTART_KIND, "code": None, "name": None,
            "market": None, "tested": None, "level": "", "price": 0.0, "detail": detail,
            "rules_version": rules_version}


def derive(state: dict) -> list:
    """The notifications of the state's own date: market kinds first, then each ok stock entry in the state's
    order, kinds in STOCK_KINDS order. An id seen before (the same notification reached through two entries)
    is kept once, at its first place."""
    out = _market_entries(state)
    for e in state["stocks"]:
        if e["status"] == "ok":
            out += sorted(_stock_entries(state, e), key=lambda n: STOCK_KINDS.index(n["kind"]))
    seen, uniq = set(), []
    for n in out:
        if n["id"] not in seen:
            seen.add(n["id"])
            uniq.append(n)
    return uniq


def market_only(state: dict) -> list:
    """The market-wide notifications (shock, rebound, trend) of a state-shaped dict; used for back-filling."""
    return _market_entries(state)


def _canon_bytes(obj):
    """The canonical bytes of a parsed line, or None when it cannot be written (e.g. a lone surrogate)."""
    try:
        return canon(obj).encode("utf-8")
    except (UnicodeEncodeError, ValueError, RecursionError):
        return None


def _hash(line: dict):
    b = _canon_bytes({k: v for k, v in line.items() if k != "hash"})
    return None if b is None else hashlib.sha256(b).hexdigest()


def _is_str(v):
    return isinstance(v, str)


def _is_str_or_none(v):
    return v is None or isinstance(v, str)


def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


FIELD_TYPES = {"id": _is_str, "date": _is_str, "kind": _is_str, "code": _is_str_or_none, "name": _is_str_or_none,
               "market": _is_str_or_none, "tested": lambda v: v is None or isinstance(v, bool), "level": _is_str, "price": _is_num, "rules_version": _is_str,
               "backfilled": lambda v: isinstance(v, bool), "written_on": _is_str, "seq": _is_int,
               "prev": _is_str, "hash": _is_str}


def _iso(v):
    try:
        return datetime.date.fromisoformat(v) if isinstance(v, str) and v.isascii() else None
    except ValueError:
        return None


def _day_detail_ok(d: dict) -> bool:
    det = d.get("detail")
    if not isinstance(det, dict) or set(det) != set(DAY_DETAIL_KEYS):
        return False
    sha = lambda v: v is None or (isinstance(v, str) and _SHA256.fullmatch(v) is not None)  # noqa: E731
    at = det["written_at"]
    return (_is_int(det["notices"]) and det["notices"] >= 0 and sha(det["inputs_sha256"])
            and sha(det["state_sha256"]) and sha(det["plan_sha256"])
            and isinstance(at, str) and _WRITTEN_AT.fullmatch(at) is not None and at[:10] == d.get("written_on")
            and isinstance(det["provisional_seen"], bool)
            and (det["provisional_same"] is None or isinstance(det["provisional_same"], bool)))


def _restart_detail_ok(d: dict) -> bool:
    det = d.get("detail")
    if not isinstance(det, dict) or set(det) != set(RESTART_DETAIL_KEYS):
        return False
    sha = lambda v: v is None or (isinstance(v, str) and _SHA256.fullmatch(v) is not None)  # noqa: E731
    ra = det["resume_after"]
    if not (_is_str_or_none(det["old_log"]) and _is_int(det["old_lines"]) and det["old_lines"] >= 0
            and sha(det["old_last_hash"]) and sha(det["old_sha256"])):
        return False
    if det["old_log"] is None and (det["old_lines"], det["old_last_hash"], det["old_sha256"]) != (0, None, None):
        return False
    if not (isinstance(det["problems"], list) and all(isinstance(x, str) for x in det["problems"])):
        return False
    oa = det["old_anchor"]
    if oa is not None and not (isinstance(oa, dict) and set(oa) == {"count", "last_hash"} and _is_int(oa["count"])
                               and oa["count"] >= 0 and sha(oa["last_hash"])):
        return False
    return ra is None or (_iso(ra) is not None and ra == d.get("date"))


def _closes(d: dict):
    """The day a line closes: a day line's date, a restart line's resume_after (None otherwise)."""
    if d.get("kind") == DAY_KIND:
        return d.get("date") if isinstance(d.get("date"), str) else None
    if d.get("kind") == RESTART_KIND and isinstance(d.get("detail"), dict):
        ra = d["detail"].get("resume_after")
        return ra if isinstance(ra, str) else None
    return None


def _no_constant(name):
    raise ValueError(f"{name} is not allowed")


def _scan(path: Path):
    """(parsed lines [(n, dict or None)], problems). Line numbers are 1-based. Every line must be, byte for
    byte, the canonical form of what it parses to (so a CR, a BOM, extra spaces, escapes, another key order
    or a repeated key are all problems)."""
    path = Path(path)
    if not path.exists():
        return [], []
    data = path.read_bytes()
    parts = data.split(b"\n")
    unterminated = parts[-1] != b""
    if not unterminated:
        parts = parts[:-1]
    problems, lines, ids = [], [], {}
    closed = None                       # (date, line number) of the last day line seen
    prev_hash = GENESIS
    for n, raw in enumerate(parts, 1):
        d = None
        try:
            d = json.loads(raw.decode("utf-8"), parse_constant=_no_constant)
            if not isinstance(d, dict):
                problems.append(f"line {n}: not a JSON object")
                d = None
        except (UnicodeDecodeError, ValueError, RecursionError):
            problems.append(f"line {n}: not valid JSON")
        lines.append((n, d))
        if d is not None:
            if raw != _canon_bytes(d):
                problems.append(f"line {n}: not in canonical form")
            missing = [f for f in LINE_FIELDS if f not in d]
            if missing:
                problems.append(f"line {n}: missing field(s) {', '.join(missing)}")
            wrong = [f for f, ok in FIELD_TYPES.items() if f in d and not ok(d[f])]
            if wrong:
                problems.append(f"line {n}: wrong type for field(s) {', '.join(wrong)}")
            if "written_on" in d and "written_on" not in wrong:
                w, day = _iso(d["written_on"]), _iso(d.get("date"))
                if w is None:
                    problems.append(f"line {n}: written_on is not a date YYYY-MM-DD")
                elif day is not None and w < day:
                    problems.append(f"line {n}: written_on {d['written_on']} is earlier than date {d['date']}")
            if d.get("seq") != n:
                problems.append(f"line {n}: seq is {d.get('seq')!r}, expected {n}")
            if d.get("prev") != prev_hash:
                problems.append(f"line {n}: prev does not match the hash of line {n - 1}" if n > 1
                                else f"line {n}: prev is not the first-line value")
            if "hash" in d and d["hash"] != _hash(d):
                problems.append(f"line {n}: hash does not match the content of the line")
            if d.get("kind") == DAY_KIND and not _day_detail_ok(d):
                problems.append(f"line {n}: malformed day line")
            if d.get("kind") == RESTART_KIND:
                if n != 1:
                    problems.append(f"line {n}: a restart line is only allowed as the first line")
                elif not _restart_detail_ok(d):
                    problems.append(f"line {n}: malformed restart line")
            if closed is not None and isinstance(d.get("date"), str) and d["date"] <= closed[0]:
                problems.append(f"line {n}: dated {d['date']}, on or before the closed day {closed[0]} "
                                f"(line {closed[1]})")
            shut = _closes(d) if d.get("kind") == DAY_KIND or n == 1 else None
            if shut is not None and (closed is None or shut > closed[0]):
                closed = (shut, n)
            if isinstance(d.get("id"), str):
                if d["id"] in ids:
                    problems.append(f"line {n}: duplicate id (first seen on line {ids[d['id']]})")
                else:
                    ids[d["id"]] = n
        stored = d.get("hash") if d else None
        prev_hash = stored if isinstance(stored, str) else None
    if unterminated:
        problems.append(f"line {len(parts)}: the file does not end with a newline (last line cut off)")
    return lines, problems


def verify(path) -> list:
    """One message per problem, each starting `line N:`; empty for a sound file (a missing file is sound)."""
    return _scan(path)[1]


def _summary(lines) -> dict:
    last = lines[-1][1] if lines else None
    return {"count": len(lines), "last_hash": last["hash"] if last else None,
            "last_date": last["date"] if last else None}


def _closed_through(lines):
    """The last day closed: the newest of the day lines' dates and a first restart line's resume_after."""
    days = [d["date"] for _, d in lines if d is not None and d.get("kind") == DAY_KIND]
    first = lines[0][1] if lines and lines[0][1] is not None else {}
    shut = [x for x in (days[-1] if days else None, _closes(first) if first.get("kind") == RESTART_KIND else None)
            if x is not None]
    return max(shut) if shut else None


def tail(path) -> dict:
    """{"count", "last_hash", "last_date"} of a sound log (zeros/None for a missing or empty one). A log with
    problems raises LogDamaged. Keep the count and the last hash somewhere else: see the document."""
    lines, problems = _scan(path)
    if problems:
        raise LogDamaged(f"{path} is damaged ({len(problems)} problem(s))")
    return _summary(lines)


class Log:
    """A log held under its exclusive lock, scanned once. `problems` lists what `verify` finds; every other
    accessor and `append` refuse (LogDamaged) while there are problems."""

    def __init__(self, path: Path, fd: int, existed: bool):
        self.path, self._fd, self._existed = path, fd, existed
        self._lines, self.problems = _scan(path)
        self._ids = {d["id"] for _, d in self._lines if d is not None and isinstance(d.get("id"), str)}

    def _sound(self) -> None:
        if self.problems:
            raise LogDamaged(f"{self.path} is damaged ({len(self.problems)} problem(s)); nothing was written")

    @property
    def ids(self) -> set:
        self._sound()
        return set(self._ids)

    def tail(self) -> dict:
        self._sound()
        return _summary(self._lines)

    @property
    def closed_through(self):
        """The date of the last `day` line, or the restart line's `resume_after` when that is later; or None."""
        self._sound()
        return _closed_through(self._lines)

    def append(self, entries: list, backfilled: bool = False, *, written_on: str = None) -> int:
        """Add the entries whose id is not yet in the file, in the given order; the number added. Lines are
        written at the end only (the file is open in append mode). `written_on` is the Taipei date of this
        writing (default: today there)."""
        self._sound()
        if written_on is None:
            from .update import taipei_today
            written_on = taipei_today()
        if _iso(written_on) is None:
            raise ValueError(f"written_on {written_on!r} is not a date YYYY-MM-DD")
        for e in entries:
            missing = [f for f in ENTRY_FIELDS if f not in e]
            if missing:
                raise ValueError(f"entry lacks field(s) {', '.join(missing)}")
            if e["date"] > written_on:
                raise ValueError(f"entry dated {e['date']} cannot be written on {written_on}")
        if any(e["kind"] == RESTART_KIND for e in entries) and (self._lines or len(entries) != 1):
            raise ValueError("a restart line can only be written alone, as the first line of a new log")
        seen = set(self._ids)
        closed = _closed_through(self._lines)
        for e in entries:               # nothing is written unless every new entry may be
            if e["id"] in seen:
                continue
            seen.add(e["id"])
            if closed is not None and e["date"] <= closed:
                raise DayClosed(e["date"])
            if e["kind"] == DAY_KIND:
                closed = e["date"]
        seen = set(self._ids)
        prev = self._lines[-1][1]["hash"] if self._lines else GENESIS
        seq = len(self._lines)
        new, out = [], []
        for e in entries:
            if e["id"] in seen:
                continue
            seen.add(e["id"])
            seq += 1
            line = {**{f: e[f] for f in ENTRY_FIELDS}, "backfilled": bool(backfilled), "written_on": written_on,
                    "seq": seq, "prev": prev}
            line["hash"] = prev = _hash(line)
            new.append((seq, line))
            out.append(canon(line) + "\n")
        if not out:
            return 0
        buf = "".join(out).encode("utf-8")
        while buf:
            buf = buf[os.write(self._fd, buf):]
        os.fsync(self._fd)
        if not self._existed:
            fsutil.fsync_dir(self.path.resolve().parent)
            self._existed = True
        self._lines += new
        self._ids = seen
        return len(out)


@contextlib.contextmanager
def locked(path, wait: float = 5.0):
    """Open the log under an exclusive advisory lock (flock), held until the block ends: take it before
    verifying and keep it through the append so two runs cannot write the same seq/prev. If another process
    holds it, try without blocking for `wait` seconds, then raise LogLocked. A log created only for this
    block and left empty is removed again."""
    path = Path(path)
    deadline = time.monotonic() + wait
    while True:
        existed = path.exists()
        fd = os.open(path, os.O_RDWR | os.O_APPEND | os.O_CREAT, 0o644)
        try:
            while True:
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if time.monotonic() >= deadline:
                        raise LogLocked(f"the log {path} is in use by another run") from None
                    time.sleep(0.1)
            try:
                same = os.fstat(fd).st_ino == os.stat(path).st_ino
            except FileNotFoundError:
                same = False
        except BaseException:
            os.close(fd)
            raise
        if same:
            break
        os.close(fd)                    # the file we waited on was removed meanwhile: start again
    try:
        yield Log(path, fd, existed)
    finally:
        try:
            if not existed and os.fstat(fd).st_size == 0:
                os.unlink(path)
        except OSError:
            pass
        os.close(fd)                    # also releases the lock


def append(path, entries: list, backfilled: bool = False, *, written_on: str = None) -> int:
    """Lock, verify and append (see Log.append). A damaged file is refused unchanged (LogDamaged)."""
    with locked(path) as log:
        return log.append(entries, backfilled, written_on=written_on)


def _sound_lines(path) -> list:
    lines, problems = _scan(path)
    if problems:
        raise LogDamaged(f"{path} is damaged ({len(problems)} problem(s))")
    return [d for _, d in lines]


def closed_through(path):
    """`Log.closed_through` of a sound log, without taking its lock (LogDamaged for a log with problems)."""
    return _closed_through([(n, d) for n, d in enumerate(_sound_lines(path), 1)])


def restart_line(path):
    """The restart line of a sound log (its first line), or None (LogDamaged for a log with problems)."""
    rows = _sound_lines(path)
    return rows[0] if rows and rows[0]["kind"] == RESTART_KIND else None


def day_lines(path) -> list:
    """The `day` lines of a sound log, in file order (LogDamaged for a log with problems)."""
    return [d for d in _sound_lines(path) if d["kind"] == DAY_KIND]


def missing_days(path, sessions: list) -> list:
    """The sessions that have no `day` line, in the given order."""
    have = {d["date"] for d in day_lines(path)}
    return [d for d in sessions if d not in have]


def line_hash(path, seq: int):
    """The `hash` of line `seq` (1-based), or None when there is no such line."""
    rows = _sound_lines(path)
    return rows[seq - 1]["hash"] if 1 <= seq <= len(rows) else None


def on_time(day_line: dict, next_session: str) -> bool:
    """Was the day line written before 09:00 Taipei time on the next session?"""
    return day_line["detail"]["written_at"] < next_session + "T09:00+08:00"
