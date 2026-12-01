"""Safe file writing: whole-file replacement, append-only lines, and write-once publication."""
from __future__ import annotations

import os
from pathlib import Path


def fsync_dir(d) -> None:
    try:
        fd = os.open(d, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


def publish(tmp, target, text: str, state=None) -> None:
    """Write `text` to the new file `tmp` (flushed and fsynced), then hard-link it as `target`, which fails if
    `target` exists; so `target` is either absent or complete, and a second run can never overwrite it. Once
    `tmp` was created it is removed in every case (best effort); a `tmp` that already exists is never touched.
    `state["linked"]` is set once `target` exists."""
    f = open(tmp, "x", encoding="utf-8")
    try:
        try:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        finally:
            f.close()
        os.link(tmp, target)
        if state is not None:
            state["linked"] = True
    finally:
        try:
            tmp.unlink()
        except OSError:
            pass
    fsync_dir(target.parent)


def write_bytes_atomic(path, data: bytes) -> None:
    """Replace the whole file at `path` with `data`: written to `path.tmp`, fsynced, renamed over `path`."""
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)
    fsync_dir(path.parent)


def write_atomic(path, text: str) -> None:
    """Replace the whole file at `path` with `text` (UTF-8, no newline translation): see `write_bytes_atomic`."""
    write_bytes_atomic(path, text.encode("utf-8"))


def append_fd(fd: int, line: str) -> None:
    """Write one line (which must end with exactly one newline) completely to the O_APPEND descriptor `fd`
    (looping over short writes), then fsync."""
    if not line.endswith("\n") or line.endswith("\n\n"):
        raise ValueError("line must end with exactly one newline")
    buf = line.encode("utf-8")
    while buf:
        buf = buf[os.write(fd, buf):]
    os.fsync(fd)


def append_line(path, line: str) -> None:
    """Append one line (which must end with exactly one newline) to the file at `path`, then fsync."""
    if not line.endswith("\n") or line.endswith("\n\n"):
        raise ValueError("line must end with exactly one newline")
    path = Path(path)
    existed = path.exists()
    fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
    try:
        append_fd(fd, line)
    finally:
        os.close(fd)
    if not existed:
        fsync_dir(path.parent)
