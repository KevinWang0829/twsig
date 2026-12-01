"""The user's account book: an append-only file of events, and the book (positions, cash, picks...) they add up to.

One JSON object per line (keys sorted, compact, no NaN), with `seq` (line number from 1) and `at` (Taipei time
of writing). A correction is a new event (`void`, `set_cash`, `set_shares`); nothing is ever rewritten, and a
damaged file is reported, never repaired. Besides `picks` (open picks) the book lists `unpicks`: the
{code, plan_date} pairs whose latest pick/unpick event is an unpick, sorted by (plan_date, code). A `dividend`
adds cash received (it is not a deposit); an `ack` records that the user confirmed a corporate-action notice
({what, code, on, kind}, listed in `acks` sorted by (on, code, kind)) and moves no cash or shares. `live(events)`
gives the events the book uses: the voids and the events they void dropped, in the order (date, seq) (an invalid
void raises `LedgerError`, as `book` does). This module computes no trading rule: it only adds up what happened.

Writing: `append(path, event, at)` writes one event. A caller that must look at the file and then write (check the
current list, count free slots, see whether the ledger is empty) uses `with transaction(path) as tx:`: the ledger's
exclusive lock is held for the whole block, `tx.events` is the file's raw events as they are at that moment (the
file is read once the lock is held; a damaged file raises `LedgerError` on entering), and `tx.append(event, at)`
writes and returns one line exactly as `append` does (`check_event`, the check that the whole book still adds up,
`seq`, canonical bytes, fsync per line, a directory fsync for a new file) and adds it to `tx.events`. A refusal
inside the block writes nothing more and leaves the transaction usable; the lock is released when the block ends,
by an exception too. Code inside a transaction must not call `append` or open another transaction on the same
path: it would wait for its own lock and then report "in use by another writer". `append` is a transaction of one
append; the checks of the event itself and of `at` (`check_appendable`) come first, before the file or the lock
is touched. `dumps(event)` is the canonical text of one line.
"""
from __future__ import annotations

import contextlib
import datetime
import fcntl
import json
import math
import os
import re
import time
from pathlib import Path

from . import fsutil
from .config import CORE_ETF

DEFAULT_SETTINGS = {"trend_rule": False, "stock_share": 0.2, "fee_rate": 0.001425, "fee_discount": 1.0,
                    "fee_min": 20, "tax_stock": 0.003, "tax_etf": 0.001, "min_order": 1000,
                    "whole_shares": True}
SOURCE_KINDS = ("entry", "rebuy", "idea", "manual", "core")
PICK_KINDS = ("entry", "rebuy", "idea")
PICK_BY = ("user", "auto", "draw")
_AT = re.compile(r"^(\d{4}-\d{2}-\d{2})T(\d{2}):(\d{2})\+08:00$")


class LedgerError(ValueError):
    """The ledger (or an event offered to it) has problems; `problems` lists them, one line each."""

    def __init__(self, problems):
        problems = list(problems)
        super().__init__("\n".join(problems))
        self.problems = problems


# ---- field checks: each returns None (ok) or a short message

def _num(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def _is_date(x) -> bool:
    if not isinstance(x, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", x):
        return False
    try:
        datetime.date.fromisoformat(x)
    except ValueError:
        return False
    return True


def _is_at(x) -> bool:
    m = _AT.match(x) if isinstance(x, str) else None
    return bool(m and _is_date(m.group(1)) and int(m.group(2)) < 24 and int(m.group(3)) < 60)


def _date(v):
    return None if _is_date(v) else "must be a date YYYY-MM-DD"


def _date_or_null(v):
    return None if v is None or _is_date(v) else "must be a date YYYY-MM-DD or null"


def _code(v):
    return None if isinstance(v, str) and re.fullmatch(r"\S+", v) else "must be a non-empty text without spaces"


def _text(v):
    return None if isinstance(v, str) else "must be text"


def _text_or_null(v):
    return None if v is None or isinstance(v, str) else "must be text or null"


def _nonempty(v):
    return None if isinstance(v, str) and v != "" else "must be a non-empty text"


def _pos(v):
    return None if _num(v) and v > 0 else "must be a number > 0"


def _nonneg(v):
    return None if _num(v) and v >= 0 else "must be a number >= 0"


def _nonzero(v):
    return None if _num(v) and v != 0 else "must be a number other than 0"


def _num_or_null(v):
    return None if v is None or _num(v) else "must be a number or null"


def _bool(v):
    return None if isinstance(v, bool) else "must be true or false"


def _share(v):
    return None if _num(v) and 0 <= v <= 1 else "must be a number from 0 to 1"


def _seq(v):
    return None if isinstance(v, int) and not isinstance(v, bool) and v >= 1 else "must be a whole number >= 1"


def _source(v):
    if not isinstance(v, dict) or set(v) != {"kind", "plan_date", "idea"}:
        return "must be an object with exactly kind, plan_date, idea"
    if v["kind"] not in SOURCE_KINDS:
        return "kind must be one of " + ", ".join(SOURCE_KINDS)
    if _date_or_null(v["plan_date"]):
        return "plan_date must be a date YYYY-MM-DD or null"
    if _text_or_null(v["idea"]):
        return "idea must be text or null"
    return None


def _one_of(*options):
    return lambda v: None if v in options and isinstance(v, str) else "must be one of " + ", ".join(options)


_SETTING_CHECKS = {"trend_rule": _bool, "stock_share": _share, "fee_rate": _nonneg, "fee_discount": _nonneg,
                   "fee_min": _nonneg, "tax_stock": _nonneg, "tax_etf": _nonneg, "min_order": _nonneg,
                   "whole_shares": _bool}

FIELDS = {
    "settings": _SETTING_CHECKS,        # any subset; every other type needs all of its fields
    "open": {"lot": _nonempty, "code": _code, "shares": _pos, "cost": _pos, "buy_date": _date_or_null},
    "buy": {"lot": _nonempty, "code": _code, "shares": _pos, "price": _pos, "fee": _nonneg, "source": _source},
    "sell": {"code": _code, "shares": _pos, "price": _pos, "fee": _nonneg, "tax": _nonneg,
             "plan_date": _date_or_null},
    "cash": {"amount": _nonzero, "note": _text},
    "dividend": {"code": _code, "amount": _pos, "note": _text},
    "ack": {"what": _one_of("action"), "code": _code, "on": _date, "kind": _nonempty},
    "set_cash": {"cash": _nonneg, "note": _text},
    "set_shares": {"lot": _nonempty, "shares": _nonneg, "note": _text},
    "other": {"key": _nonempty, "name": _text, "shares": _num_or_null, "value": _num_or_null},
    "manage": {"code": _code, "mode": _one_of("self", "rules")},
    "skip": {"code": _code, "plan_date": _date},
    "pick": {"code": _code, "plan_date": _date, "kind": _one_of(*PICK_KINDS), "amount": _pos,
             "by": _one_of(*PICK_BY), "idea": _text_or_null},
    "unpick": {"code": _code, "plan_date": _date},
    "idea": {"id": _nonempty, "code": _code, "source": _text, "reason": _text, "wrong_if": _text},
    "idea_end": {"id": _nonempty},
    "void": {"target": _seq},
}
_ENVELOPE = {"seq": _seq, "at": lambda v: None if _is_at(v) else "must be a Taipei time YYYY-MM-DDTHH:MM+08:00"}


def check_event(ev) -> list:
    """The problems of one event's own fields (empty: fine). Says nothing about the other events."""
    if not isinstance(ev, dict):
        return ["event: must be an object"]
    kind = ev.get("type")
    if not isinstance(kind, str) or kind not in FIELDS:
        return [f"type: must be one of {', '.join(FIELDS)}"]
    out = []
    if "date" not in ev:
        out.append("date: missing")
    elif _date(ev["date"]):
        out.append(f"date: {_date(ev['date'])}")
    checks = FIELDS[kind]
    for key, check in checks.items():
        if key in ev:
            msg = check(ev[key])
            if msg:
                out.append(f"{key}: {msg}")
        elif kind != "settings":
            out.append(f"{key}: missing")
    for key, check in _ENVELOPE.items():
        if key in ev:
            msg = check(ev[key])
            if msg:
                out.append(f"{key}: {msg}")
    out.extend(f"{k}: unknown key" for k in ev if k not in checks and k not in _ENVELOPE
               and k not in ("type", "date"))
    return out


# ---- the file

def _dumps(ev: dict) -> str:
    return json.dumps(ev, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


dumps = _dumps                                  # the canonical text of one line (no newline)


def _no_constant(name):
    raise ValueError(f"{name} is not allowed")


def read(path) -> list:
    """Every event of the file, checked line by line; `[]` when the file does not exist. Any problem (a cut-off
    last line, a line that is not canonical, a wrong `seq`, a bad field, a contradiction between events) raises
    `LedgerError` naming the line; the file is never touched."""
    try:
        raw = Path(path).read_bytes()
    except FileNotFoundError:
        return []
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise LedgerError(["file: not UTF-8"]) from None
    if not text:
        return []
    problems = []
    lines = text.split("\n")
    cut = lines[-1] != ""
    if cut:
        problems.append(f"line {len(lines)}: cut off (the file does not end with a newline)")
    else:
        lines.pop()
    events = []
    for i, line in enumerate(lines, 1):
        if cut and i == len(lines):
            break
        try:
            ev = json.loads(line, parse_constant=_no_constant)
        except ValueError as e:
            problems.append(f"line {i}: not valid JSON ({e})")
            continue
        found = check_event(ev)
        if not found:
            if "seq" not in ev or "at" not in ev:
                found = [f"{k}: missing" for k in ("seq", "at") if k not in ev]
            elif ev["seq"] != i:
                found = [f"seq: is {ev['seq']} but the line number is {i}"]
            elif _dumps(ev) != line:
                found = ["not in the canonical form (keys sorted, compact)"]
        problems.extend(f"line {i}: {m}" for m in found)
        events.append(ev)
    if problems:
        raise LedgerError(problems)
    book(events)                                   # raises LedgerError on a contradiction
    return events


@contextlib.contextmanager
def _locked(path, wait: float):
    """Open the ledger under an exclusive flock held until the block ends, so two writers cannot both write the
    same seq. Yields the descriptor (O_APPEND). A file created only for this block and left empty is removed."""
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
                        if not existed and os.fstat(fd).st_size == 0:
                            with contextlib.suppress(OSError):
                                os.unlink(path)
                        raise LedgerError([f"ledger {path} is in use by another writer"]) from None
                    time.sleep(0.05)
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
        yield fd
    finally:
        try:
            if not existed and os.fstat(fd).st_size == 0:
                os.unlink(path)
        except OSError:
            pass
        os.close(fd)                    # also releases the lock
    if not existed and path.exists():
        fsutil.fsync_dir(path.parent)


def check_appendable(event, at) -> None:
    """Raise `LedgerError` unless `event` is an object without `seq` and `at` and `at` is a Taipei time stamp: what
    can be said about a line before looking at the file."""
    if not isinstance(event, dict):
        raise LedgerError(["event: must be an object"])
    extra = [f"{k}: is written by the ledger, not given" for k in ("seq", "at") if k in event]
    if extra:
        raise LedgerError(extra)
    if not _is_at(at):
        raise LedgerError([f"at: {_ENVELOPE['at'](at)}"])


class Transaction:
    """The ledger file under its held lock (`transaction`): `events` are the raw events in the file now."""

    def __init__(self, path, fd: int):
        self._path, self._fd = Path(path), fd
        self.events = read(path)

    def append(self, event: dict, at: str) -> dict:
        """Check `event`, check that the account book still adds up with it, write it as the next line and return
        that line (`event` plus `seq` and `at`); it joins `events`. Raises `LedgerError`, writing nothing, when
        it does not pass."""
        check_appendable(event, at)
        new = {**event, "seq": len(self.events) + 1, "at": at}
        problems = check_event(new)
        if problems:
            raise LedgerError(problems)
        book(self.events + [new])
        fsutil.append_fd(self._fd, _dumps(new) + "\n")
        self.events = self.events + [new]
        return new


@contextlib.contextmanager
def transaction(path, wait: float = 5.0):
    """Hold the ledger's exclusive lock for a block and yield a `Transaction`. When another writer holds the lock
    for more than `wait` seconds, `LedgerError` is raised and nothing is read or written. A file made for the
    block and left empty is removed again."""
    with _locked(path, wait) as fd:
        yield Transaction(path, fd)


def append(path, event: dict, at: str, wait: float = 5.0) -> dict:
    """Write one event as the next line and return that line (a transaction of one `tx.append`; see there)."""
    check_appendable(event, at)
    with transaction(path, wait) as tx:
        return tx.append(event, at)


# ---- the book

def _bad(ev, msg):
    return LedgerError([f"line {ev['seq']}: {ev['type']} {msg}"])


def _voided(events) -> set:
    done, seen = set(), {}
    for ev in sorted(events, key=lambda e: e["seq"]):
        seen[ev["seq"]] = ev
        if ev["type"] != "void":
            continue
        t = ev["target"]
        if t >= ev["seq"] or t not in seen:
            raise _bad(ev, f"target {t}: must be an earlier event")
        if seen[t]["type"] == "void":
            raise _bad(ev, f"target {t}: is itself a void")
        if t in done:
            raise _bad(ev, f"target {t}: is already voided")
        done.add(t)
    return done


def live(events: list) -> list:
    """The events that count: every event that is not a `void` and not voided, in the order (date, seq). A void
    with no valid target raises `LedgerError`."""
    gone = _voided(events)
    return sorted((e for e in events if e["type"] != "void" and e["seq"] not in gone),
                  key=lambda e: (e["date"], e["seq"]))


def book(events: list, asof: "str | None" = None) -> dict:
    """What the events add up to on `asof` (the whole file when None). Voided events are dropped first; then
    only events dated `asof` or earlier are applied, in the order (date, seq). A contradiction (selling more
    than is held, a repeated lot or idea id, a void with no valid target) raises `LedgerError`.

    When a code's shares reach zero (by a `sell` or a `set_shares`), its `manage` mark ends; only a `sell` that
    brings them to zero puts the code in `sold` (a `set_shares` to 0 removes the lot without a buy-back window).
    `lots` are the lots with shares; `closed_lots` the sorted names of the lots that exist with zero shares (sold
    down by `sell` or set to 0 by `set_shares`). A voided lot is in neither."""
    if asof is not None and not _is_date(asof):
        raise LedgerError(["asof: must be a date YYYY-MM-DD or None"])
    used = [e for e in live(events) if asof is None or e["date"] <= asof]
    settings = dict(DEFAULT_SETTINGS)
    cash = 0.0
    lots = {}                  # lot -> record, kept at 0 shares too, so a lot name is never reused
    managed, skips, picks, ideas, others = {}, {}, {}, {}, {}
    unpicks = {}
    acks = {}
    sold = {}
    all_ideas = set()
    buys = []

    def held(code):
        return sum(l["shares"] for l in lots.values() if l["code"] == code)

    def moved(code, before, ev):
        after = held(code)
        if after > 0:
            sold.pop(code, None)
        elif before > 0:
            managed.pop(code, None)              # "self-managed" ends with the holding
            if ev["type"] == "sell" and code != CORE_ETF:
                sold[code] = ev["date"]          # only a sale starts a buy-back window

    for ev in used:
        t = ev["type"]
        if t == "settings":
            settings.update({k: ev[k] for k in DEFAULT_SETTINGS if k in ev})
        elif t in ("open", "buy"):
            if ev["lot"] in lots:
                raise _bad(ev, f"lot {ev['lot']}: used before")
            before = held(ev["code"])
            if t == "open":
                lots[ev["lot"]] = {"lot": ev["lot"], "code": ev["code"], "shares": ev["shares"],
                                   "cost": ev["cost"], "buy_date": ev["buy_date"] or ev["date"],
                                   "source": {"kind": "open", "plan_date": None, "idea": None}}
            else:
                lots[ev["lot"]] = {"lot": ev["lot"], "code": ev["code"], "shares": ev["shares"],
                                   "cost": ev["price"], "buy_date": ev["date"], "source": dict(ev["source"])}
                cash -= ev["shares"] * ev["price"] + ev["fee"]
                buys.append((ev["code"], ev["source"]["plan_date"], ev["date"]))
            moved(ev["code"], before, ev)
        elif t == "sell":
            code, before = ev["code"], held(ev["code"])
            if ev["shares"] > before:
                raise _bad(ev, f"{code}: {ev['shares']} shares on {ev['date']} but only {before} held")
            left = ev["shares"]
            for l in sorted((l for l in lots.values() if l["code"] == code and l["shares"] > 0),
                            key=lambda l: (l["buy_date"], l["lot"])):
                take = min(l["shares"], left)
                l["shares"] -= take
                left -= take
                if left == 0:
                    break
            cash += ev["shares"] * ev["price"] - ev["fee"] - ev["tax"]
            moved(code, before, ev)
        elif t == "cash":
            cash += ev["amount"]
        elif t == "dividend":
            cash += ev["amount"]
        elif t == "ack":
            acks[(ev["on"], ev["code"], ev["kind"])] = {"what": ev["what"], "code": ev["code"], "on": ev["on"],
                                                         "kind": ev["kind"]}
        elif t == "set_cash":
            cash = float(ev["cash"])
        elif t == "set_shares":
            if ev["lot"] not in lots:
                raise _bad(ev, f"lot {ev['lot']}: unknown")
            code = lots[ev["lot"]]["code"]
            before = held(code)
            lots[ev["lot"]]["shares"] = ev["shares"]
            moved(code, before, ev)
        elif t == "other":
            if ev["shares"] is None and ev["value"] is None:
                others.pop(ev["key"], None)
            else:
                others[ev["key"]] = {"key": ev["key"], "name": ev["name"], "shares": ev["shares"],
                                     "value": ev["value"]}
        elif t == "manage":
            if ev["mode"] == "self":
                managed[ev["code"]] = "self"
            else:
                managed.pop(ev["code"], None)
        elif t == "skip":
            skips[(ev["code"], ev["plan_date"])] = {"code": ev["code"], "plan_date": ev["plan_date"]}
        elif t == "pick":
            picks[(ev["code"], ev["plan_date"])] = {k: ev[k] for k in
                                                    ("code", "plan_date", "kind", "amount", "by", "idea", "date")}
            unpicks.pop((ev["code"], ev["plan_date"]), None)
        elif t == "unpick":
            picks.pop((ev["code"], ev["plan_date"]), None)
            unpicks[(ev["code"], ev["plan_date"])] = {"code": ev["code"], "plan_date": ev["plan_date"]}
        elif t == "idea":
            if ev["id"] in all_ideas:
                raise _bad(ev, f"id {ev['id']}: used before")
            all_ideas.add(ev["id"])
            ideas[ev["id"]] = {"id": ev["id"], "code": ev["code"], "date": ev["date"], "source": ev["source"],
                               "reason": ev["reason"], "wrong_if": ev["wrong_if"]}
        elif t == "idea_end":
            if ev["id"] not in ideas:
                raise _bad(ev, f"id {ev['id']}: no such open idea")
            del ideas[ev["id"]]

    open_picks = [p for p in picks.values()
                  if not any(b[0] == p["code"] and b[1] == p["plan_date"] and b[2] >= p["date"] for b in buys)]
    return {"asof": asof, "start": used[0]["date"] if used else None, "settings": settings, "cash": float(cash),
            "lots": sorted((dict(l) for l in lots.values() if l["shares"] > 0),
                           key=lambda l: (l["buy_date"], l["lot"])),
            "closed_lots": sorted(l for l, rec in lots.items() if rec["shares"] <= 0),
            "managed": dict(sorted(managed.items())),
            "sold": [{"code": c, "sell_date": d} for c, d in sorted(sold.items())],
            "others": sorted(others.values(), key=lambda o: o["key"]),
            "ideas": sorted(ideas.values(), key=lambda i: (i["date"], i["id"])),
            "picks": sorted(open_picks, key=lambda p: (p["plan_date"], p["code"])),
            "skips": sorted(skips.values(), key=lambda s: (s["plan_date"], s["code"])),
            "unpicks": sorted(unpicks.values(), key=lambda s: (s["plan_date"], s["code"])),
            "acks": [acks[k] for k in sorted(acks)]}


def inputs(bk: dict) -> dict:
    """The input object of the daily state (docs/每日狀態格式.md, section 1) for this book."""
    return {"settings": {"trend_rule": bk["settings"]["trend_rule"], "stock_share": bk["settings"]["stock_share"]},
            "holdings": [{"code": l["code"], "buy_date": l["buy_date"], "shares": l["shares"],
                          "price": l["cost"], "id": l["lot"]} for l in bk["lots"]],
            "sold": [{"code": s["code"], "sell_date": s["sell_date"], "id": "sold-" + s["code"]}
                     for s in bk["sold"]],
            "ideas": [dict(i) for i in bk["ideas"]]}
