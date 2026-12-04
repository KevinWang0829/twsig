"""Which list in the home folder is the current one (and which the newest), and which days the log holds as final.

Standard library, `notifylog`, `anchor` and `daily.inputs` only (no pandas, no numpy), so the fast commands (`view`,
`ledger add`, `log restart`) can find the current list. `daily.run` uses the same functions.
"""
from __future__ import annotations

import contextlib
import fcntl
import os
import time
from pathlib import Path

from twsig import anchor, notifylog
from twsig.daily import inputs as inputs_mod

FILES = ("inputs.json", "state.json", "plan.json", "ranking.json", "series.json")   # a day's final files


def final_days(log_path, strict: bool = False) -> list:
    """The dates of the log's day lines that are not back-filled, in file order. A damaged log gives []
    (or, when `strict`, raises LogDamaged)."""
    try:
        return [x["date"] for x in notifylog.day_lines(log_path) if not x["backfilled"]]
    except notifylog.LogDamaged:
        if strict:
            raise
        return []


def restart_point(log_path) -> "str | None":
    """The `resume_after` of the log's restart line (its first line), when it has one; None otherwise and for a
    damaged log."""
    try:
        line = notifylog.restart_line(log_path)
    except notifylog.LogDamaged:
        return None
    return None if line is None else line["detail"]["resume_after"]


def is_final(home: Path, day: str, finals, restart=None) -> bool:
    """A day is final when the log closed it with a day line (`finals`: `final_days`) and its final plan file is
    stored, or when it is not after the log's restart point (`restart`: `restart_point`) and all five of its
    final files are stored."""
    d = Path(home) / "days" / day
    if day in finals and (d / "plan.json").exists():
        return True
    return restart is not None and day <= restart and all((d / n).is_file() for n in FILES)


def record_problems(home, anchor_path) -> list:
    """What is wrong with the record (one English line each), [] when nothing is: `anchor.check` of the log
    against the anchor file, and two states a restart that stopped halfway can leave: no log but an old log
    `log/notify.*.old.jsonl` beside it, or a log that is just one restart line but has no anchor file (a
    finished restart always records one; a grown log without an anchor file is like any other). The daily run writes nothing final while this is not empty;
    `log restart` runs only when it is not."""
    home, anchor_path = Path(home), Path(anchor_path)
    log_path = home / "log" / "notify.jsonl"
    if not log_path.exists():
        olds = sorted(log_path.parent.glob("notify.*.old.jsonl")) if log_path.parent.is_dir() else []
        if olds:
            return [f"the log is missing but an old log {olds[-1].name} exists; restart the log"]
    problems = anchor.check(log_path, anchor_path)
    if problems or anchor_path.exists():
        return problems
    if notifylog.tail(log_path)["count"] == 1 and notifylog.restart_line(log_path) is not None:
        return [f"the log begins with a restart line but the anchor file {anchor_path} is missing; restart the log"]
    return []


def latest(home) -> "dict | None":
    """The newest list in `days/`: {"date", "kind": "final" | "provisional", "dir"}. A day is final as `is_final`
    says; otherwise its provisional list, or else its stored but not yet logged files (`days/<date>`), count as
    provisional. A damaged log counts no day as final. None when there is no list. Its state, chart series and
    scorecard are what the pages show of prices and the account (the newest prices)."""
    home = Path(home)
    days = home / "days"
    if not days.is_dir():
        return None
    log_path = home / "log" / "notify.jsonl"
    finals, restart = set(final_days(log_path)), restart_point(log_path)
    for d in sorted((p for p in days.iterdir() if p.is_dir() and inputs_mod.is_date(p.name)), reverse=True):
        if is_final(home, d.name, finals, restart):
            return {"date": d.name, "kind": "final", "dir": d}
        if (d / "provisional" / "plan.json").exists():
            return {"date": d.name, "kind": "provisional", "dir": d / "provisional"}
        if (d / "plan.json").exists():
            return {"date": d.name, "kind": "provisional", "dir": d}
    return None


def current(home) -> "dict | None":
    """The current list, whose plan and ranking are what is to be done (the strategy): the newest final list
    (`is_final`), in the form of `latest`. Only while no day is final yet is it the newest list (`latest`), so a
    new home has a list before its first morning. None when there is no list."""
    home = Path(home)
    days = home / "days"
    if not days.is_dir():
        return None
    log_path = home / "log" / "notify.jsonl"
    finals, restart = set(final_days(log_path)), restart_point(log_path)
    for d in sorted((p for p in days.iterdir() if p.is_dir() and inputs_mod.is_date(p.name)), reverse=True):
        if is_final(home, d.name, finals, restart):
            return {"date": d.name, "kind": "final", "dir": d}
    return latest(home)


def stored_days(home) -> list:
    """The dates in `days/` whose five final files are all stored, oldest first."""
    days = Path(home) / "days"
    if not days.is_dir():
        return []
    return sorted(p.name for p in days.iterdir()
                  if p.is_dir() and inputs_mod.is_date(p.name) and all((p / n).is_file() for n in FILES))


RUN_LOCK_WAIT = 1.0          # seconds `run_lock` keeps trying by default
_RUN_LOCK_POLL = 0.05


@contextlib.contextmanager
def run_lock(path: Path, wait: "float | None" = None):
    """The daily run's lock (`<home>/.lock`): yields True with the exclusive lock held, False when another
    holder still has it after `wait` seconds (default `RUN_LOCK_WAIT`; tried about every 50 ms; 0: one try). The
    short wait lets a holder of a moment, such as the local server's "is a run in progress" probe, go first
    instead of making a run refuse itself."""
    wait = RUN_LOCK_WAIT if wait is None else wait
    deadline = time.monotonic() + wait
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o644)
    try:
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                left = deadline - time.monotonic()
                if left <= 0:
                    yield False
                    return
                time.sleep(min(_RUN_LOCK_POLL, left))
        yield True
    finally:
        os.close(fd)
