"""Resuming after the notification log or its anchor was found damaged, only when the user asks for it.

The old log and the old anchor file are kept byte for byte under new names; a new log begins with a `restart`
line that names the old one and says from which stored day on the record goes on (docs/每日狀態格式.md,
section 六, 2.2 and 3.3). Nothing is repaired or rewritten. Standard library, `notifylog`, `anchor`, `fsutil`
and `daily.home` only (no pandas, no numpy).

The steps are ordered so that every state a crash can leave is either the state before or one a second
`restart` finishes (`home.record_problems` keeps the daily run from writing meanwhile): the complete new log is
written to a temporary name first; then the old log is moved aside and the new one linked into place; only then
is the old anchor moved aside and the new one recorded.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

from twsig import anchor, fsutil, notifylog
from twsig.daily import home as home_mod

TMP_NAME = "notify.restart.tmp"           # the new log before it is put in place (never matches notify.*.old.jsonl)


class Refused(ValueError):
    """The restart is refused and nothing was changed; `problems` says why (one English line each)."""

    def __init__(self, problems: list):
        super().__init__("; ".join(problems))
        self.problems = list(problems)


class Failed(RuntimeError):
    """A step failed after the restart had begun. Files already renamed stay renamed (nothing is undone); the
    message names the step and the file. Running `restart` again finishes the work."""


def rule_identity(rules_path) -> "tuple[str, str]":
    """(rules_version, decided_on) of the rule file, read as JSON (the rule module itself needs numpy): what a
    restart line records. Refused, with one line naming the file and the error, when it cannot be used."""
    path = Path(rules_path)
    try:
        rule = json.loads(path.read_text(encoding="utf-8"))
        version, decided = rule["version"], rule["decided_on"]
        if not (isinstance(version, str) and isinstance(decided, str)):
            raise ValueError("version and decided_on must be text")
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise Refused([f"rule file {path} cannot be used ({type(e).__name__}: {' '.join(str(e).split())})"]) \
            from None
    return version, decided


def _stamp(at: str) -> str:
    return at.replace(":", "").replace("+", "")


def _move(src: Path, dst: Path) -> None:
    """Rename a whole file, never over an existing one (a hard link, then the old name removed)."""
    os.link(src, dst)
    os.unlink(src)
    fsutil.fsync_dir(dst.parent)


def _place(tmp: Path, target: Path) -> None:
    """Put the complete new log in place: linked as `target` (which must not exist), then the temporary name
    removed."""
    os.link(tmp, target)
    os.unlink(tmp)
    fsutil.fsync_dir(target.parent)


def _write_tmp(tmp: Path, entry: dict, written_on: str) -> None:
    """The one-line new log at the temporary name; a file left there by an earlier attempt is replaced."""
    tmp.parent.mkdir(parents=True, exist_ok=True)
    if tmp.exists():
        tmp.unlink()
    notifylog.append(tmp, [entry], written_on=written_on)


def _last_hash(data: bytes):
    """The `hash` of the last line of `data` that parses as a JSON object with a 64-hex `hash`, or None."""
    for raw in reversed(data.split(b"\n")):
        try:
            d = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError, RecursionError):
            continue
        h = d.get("hash") if isinstance(d, dict) else None
        if isinstance(h, str) and len(h) == 64 and all(c in "0123456789abcdef" for c in h):
            return h
    return None


def _anchor_summary(anchor_path: Path):
    """{"count", "last_hash"} of the anchor file's last well-formed line; None when there is none."""
    rows, _ = anchor._parse(anchor_path)
    if not rows:
        return None
    a = rows[-1][1]
    h = a.get("last_hash")
    if a["count"] < 0 or not (h is None or (isinstance(h, str) and len(h) == 64
                                            and all(c in "0123456789abcdef" for c in h))):
        return None
    return {"count": a["count"], "last_hash": h}


def _step(what: str, path, fn):
    try:
        return fn()
    except (OSError, ValueError, notifylog.LogDamaged, notifylog.LogLocked, notifylog.DayClosed,
            anchor.AnchorMismatch) as e:
        raise Failed(f"{what} ({path}): {type(e).__name__}: {' '.join(str(e).split())}") from e


def _moved_anchors(anchor_path: Path) -> list:
    return sorted(anchor_path.parent.glob(f"{anchor_path.name}.*.old")) if anchor_path.parent.is_dir() else []


def _placed_restart_line(log_path: Path, anchor_path: Path):
    """The restart line of a restart whose anchor steps did not finish, or None. The files must prove it: the log
    is exactly one sound restart line, and the anchor it describes (`detail.old_anchor`) is still the current
    anchor file, or (no current anchor file) the newest one moved aside, or (null) there is no anchor file,
    current or moved aside. A grown log cut back to its first line, or a finished restart whose anchor broke
    later, does not match: it gets a full restart."""
    if not log_path.exists() or notifylog.verify(log_path) or notifylog.tail(log_path)["count"] != 1:
        return None
    line = notifylog.restart_line(log_path)
    if line is None:
        return None
    want, moved = line["detail"]["old_anchor"], _moved_anchors(anchor_path)
    if anchor_path.exists():
        ok = want is not None and _anchor_summary(anchor_path) == want
    elif moved:
        ok = want is not None and _anchor_summary(moved[-1]) == want
    else:
        ok = want is None
    return line if ok else None


def _old_logs(log_dir: Path) -> list:
    return sorted(log_dir.glob("notify.*.old.jsonl")) if log_dir.is_dir() else []


def _anchor_written_at(anchor_path: Path):
    """The `at` of the anchor file's last well-formed line, or None (no file, or no such line)."""
    rows, _ = anchor._parse(anchor_path)
    return rows[-1][1]["at"] if rows and isinstance(rows[-1][1]["at"], str) else None


def _stopped_after_moving(old: Path, anchor_path: Path) -> bool:
    """Is `old` (the newest notify.<S>.old.jsonl, with no current log) the log of a restart that stopped after
    moving it aside? No (a later log existed and has been lost) when EITHER a moved-aside anchor
    `<anchor name>.<s>.old` exists with s >= S (the restart at S got past placing its log: the anchor is moved
    only after that), OR the current anchor file's last well-formed line has an `at` later than S. Yes
    otherwise: no such moved-aside anchor, and the current anchor is missing, has no well-formed line, or its
    last well-formed `at` is no later than S."""
    stamp = old.name[len("notify."):-len(".old.jsonl")]
    prefix = anchor_path.name + "."
    if any(m.name[len(prefix):-len(".old")] >= stamp for m in _moved_anchors(anchor_path)):
        return False
    at = _anchor_written_at(anchor_path)
    return at is None or _stamp(at) <= stamp


def restart(home: Path, anchor_path: Path, at: str, rules_version: str, decided_on: str) -> dict:
    """Set the damaged log and its anchor file aside and begin a new log (see the module docstring). `at` is the
    Taipei time YYYY-MM-DDTHH:MM+08:00 of the restart. Returns {"old_log", "old_anchor", "resume_after",
    "problems_before"}: the new names of the old files (None for a file that did not exist), the newest day in
    `days/` with all five final files (None when there is none) and what `home.record_problems` found.

    Refused when the home folder does not exist or when there is nothing wrong with the record (both decided
    before the lock is taken, so they create nothing), or while a daily run holds the lock. A refusal decided
    under the lock changes nothing but may leave the `.lock` file in place (it is never removed: a daily run may
    be starting on it). Resumes an earlier restart only when the files prove it stopped halfway: with no current
    log, the newest `notify.*.old.jsonl` is the old log (not renamed again) unless a later log has been lost
    (`_stopped_after_moving`: a moved-aside anchor not earlier than its stamp, or a current anchor whose
    last well-formed line is later than it), in which case the lost log is recorded as missing (`old_log`
    null); with a current log that is exactly one restart line written against the anchor still there (or the one moved aside), only
    the anchor steps are done (`_placed_restart_line`). Anything else is a full restart."""
    home, anchor_path = Path(home), Path(anchor_path)
    if not home.is_dir():
        raise Refused([f"the home folder {home} does not exist"])
    log_path = home / "log" / "notify.jsonl"
    tmp = log_path.with_name(TMP_NAME)
    nothing = ["the log and the anchor agree; there is nothing to restart"]
    if not home_mod.record_problems(home, anchor_path):
        raise Refused(nothing)
    with home_mod.run_lock(home / ".lock") as held:
        if not held:
            raise Refused(["another run is in progress"])
        problems = home_mod.record_problems(home, anchor_path)   # again, now that no run can write
        if not problems:
            raise Refused(nothing)
        return _restart(home, anchor_path, log_path, tmp, at, rules_version, decided_on, problems)


def _restart(home, anchor_path, log_path, tmp, at, rules_version, decided_on, problems) -> dict:
    stamp = _stamp(at)
    placed = _placed_restart_line(log_path, anchor_path)
    if placed is not None:                       # the new log is in place; its anchor steps did not finish
        old_log, resume_after = placed["detail"]["old_log"], placed["detail"]["resume_after"]
        if tmp.exists() and os.path.samefile(tmp, log_path):    # stopped between linking and unlinking
            _step("remove the temporary file", tmp, lambda: os.unlink(tmp))
    else:
        stored = home_mod.stored_days(home)
        resume_after = stored[-1] if stored else None
        if log_path.exists():
            source, move = log_path, True
        else:
            olds = _old_logs(log_path.parent)
            if olds and _stopped_after_moving(olds[-1], anchor_path):   # moved aside by an attempt that stopped
                source, move = olds[-1], False
            else:                                # no old log, or a later log was lost: nothing to describe
                source, move = None, False
        why = anchor.check(source, anchor_path) if source is not None else problems
        detail = {"old_log": None, "old_lines": 0, "old_last_hash": None, "old_sha256": None,
                  "resume_after": resume_after, "problems": why or problems,
                  "old_anchor": _anchor_summary(anchor_path)}
        dst = log_path.with_name(f"notify.{stamp}.old.jsonl") if move else source
        if source is not None:
            data = source.read_bytes()
            detail.update(old_log=dst.name, old_lines=data.count(b"\n"), old_last_hash=_last_hash(data),
                          old_sha256=hashlib.sha256(data).hexdigest())
        old_log = detail["old_log"]
        entry = notifylog.restart_entry(resume_after or decided_on, detail, rules_version)
        _step("write the new log", tmp, lambda: _write_tmp(tmp, entry, at[:10]))
        if move:
            _step("move the old log aside", log_path, lambda: _move(log_path, dst))
        _step("put the new log in place", log_path, lambda: _place(tmp, log_path))
    old_anchor = None
    if placed is not None and not anchor_path.exists():      # already moved aside by the attempt that stopped
        moved = _moved_anchors(anchor_path)
        old_anchor = moved[-1].name if moved else None
    if anchor_path.exists():
        adst = anchor_path.with_name(f"{anchor_path.name}.{stamp}.old")
        _step("move the old anchor aside", anchor_path, lambda: _move(anchor_path, adst))
        old_anchor = adst.name
    _step("record the new anchor", anchor_path, lambda: anchor.record(log_path, anchor_path, at))
    return {"old_log": old_log, "old_anchor": old_anchor, "resume_after": resume_after,
            "problems_before": problems}
