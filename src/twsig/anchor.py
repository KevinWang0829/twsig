"""The anchor: the notification log's line count and last hash kept in a second, append-only file, and a check of
the log against it. The hash chain alone cannot see lines removed from the log's end or a full rewrite into
another valid chain; a count and a hash kept elsewhere can. Standard library and `notifylog` only (no pandas).
"""
from __future__ import annotations

import json
from pathlib import Path

from . import fsutil, notifylog

KEYS = ("at", "count", "last_hash", "last_date")


class AnchorMismatch(RuntimeError):
    """The log disagrees with the anchor file (or the anchor file is damaged); nothing is appended to it."""

    def __init__(self, problems: list):
        super().__init__("; ".join(problems))
        self.problems = problems


def _parse(path):
    """([(line_number, row)], [problem]) of an anchor file; a missing file has neither."""
    path = Path(path)
    if not path.exists():
        return [], []
    rows, problems = [], []
    prev = prev_hash = prev_n = None
    text = path.read_bytes().decode("utf-8", "replace")
    for n, raw in enumerate(text.split("\n")[:-1] if text.endswith("\n") else text.split("\n"), 1):
        if text == "":
            break
        try:
            row = json.loads(raw)
        except ValueError:
            problems.append(f"anchor line {n}: not valid JSON")
            continue
        if not isinstance(row, dict):
            problems.append(f"anchor line {n}: not an object")
            continue
        missing = [k for k in KEYS if k not in row]
        if missing:
            problems.append(f"anchor line {n}: missing key {missing[0]}")
            continue
        if not isinstance(row["count"], int) or isinstance(row["count"], bool):
            problems.append(f"anchor line {n}: count is not an integer")
            continue
        if prev is not None and row["count"] < prev:
            problems.append(f"anchor line {n}: count {row['count']} is smaller than the {prev} before")
        elif prev is not None and row["count"] == prev and row["last_hash"] != prev_hash:
            problems.append(f"anchor line {n}: same count as line {prev_n} but a different hash")
        prev, prev_hash, prev_n = row["count"], row["last_hash"], n
        rows.append((n, row))
    return rows, problems


def last(anchor_path):
    """The last line of the anchor file as a dict, or None when there is none."""
    rows, problems = _parse(anchor_path)
    if problems:
        raise ValueError(f"{anchor_path} is damaged: {problems[0]}")
    return rows[-1][1] if rows else None


def record(log_path, anchor_path, at: str) -> dict:
    """Add the log's current {count, last_hash, last_date} to the anchor file when it differs from the last line
    (never for an empty log); returns the current anchor either way."""
    t = notifylog.tail(log_path)
    now = {"at": at, "count": t["count"], "last_hash": t["last_hash"], "last_date": t["last_date"]}
    if t["count"] == 0:
        return now
    found = _anchor_problems(log_path, anchor_path)
    if found:
        raise AnchorMismatch(found)
    prev = last(anchor_path)
    if prev is not None and prev["count"] == now["count"] and prev["last_hash"] == now["last_hash"]:
        return prev
    Path(anchor_path).parent.mkdir(parents=True, exist_ok=True)
    fsutil.append_line(anchor_path, notifylog.canon(now) + "\n")
    return now


def _against(log_path, count: int, last_hash, on) -> list:
    n = notifylog.tail(log_path)["count"]
    if n < count:
        return [f"the log has {n} lines, fewer than the {count} recorded" + (f" on {on}" if on else "")]
    if notifylog.line_hash(log_path, count) != last_hash:
        return [f"line {count} of the log no longer has the recorded hash"]
    return []


def _anchor_problems(log_path, anchor_path) -> list:
    """The anchor file's own problems, or (when it has none) the log against its last line."""
    rows, bad = _parse(anchor_path)
    if bad or not rows:
        return list(bad)
    a = rows[-1][1]
    return _against(log_path, a["count"], a["last_hash"], a["at"])


def check(log_path, anchor_path, expect=None) -> list:
    """Problems of the log (one English line each), [] when there are none: the log's own problems first (and
    nothing more then), then the anchor file's, then the log against the anchor file's last line, then against
    `expect` ({"count", "last_hash"}, kept apart by the caller)."""
    problems = notifylog.verify(log_path)
    if problems:
        return problems
    out = _anchor_problems(log_path, anchor_path)
    if expect is not None:
        out += ["expected: " + m for m in _against(log_path, expect["count"], expect["last_hash"], None)]
    return out
