"""A stand-in for `python -m twsig` in the shell's process tests (stdlib only, Python 3.9).

Reached through a wrapper `.venv/bin/python` that execs `/usr/bin/python3 fake_twsig.py "$@"`.
- `-c ...` (the import check): exit 0.
- `-m twsig serve ...`: one stdout line {"url", "port"}, then wait for SIGTERM (exit 0).
  FAKE=silent prints nothing and waits; FAKE=die prints one stderr line and exits 1.
  FAKE_PID=<file> writes the process id there first.
- `-m twsig anchor check ...`: {"last": null, "problems": []}.
- `-m twsig daily --home H ...`: a prepared provisional status (open_items 3, next_session tomorrow), printed as
  one line and written to H/status.json with ran_at now (Taipei).
"""
import datetime
import json
import os
import signal
import sys
import time

TAIPEI = datetime.timezone(datetime.timedelta(hours=8))


def option(args, name):
    if name in args:
        i = args.index(name)
        if i + 1 < len(args):
            return args[i + 1]
    return None


def serve():
    pid_file = os.environ.get("FAKE_PID")
    if pid_file:
        with open(pid_file, "w") as f:
            f.write(str(os.getpid()))
    mode = os.environ.get("FAKE", "")
    if mode == "die":
        print("serve: cannot listen on 127.0.0.1:8123 ([Errno 48] Address already in use)", file=sys.stderr,
              flush=True)
        return 1
    signal.signal(signal.SIGTERM, lambda signum, frame: sys.exit(0))
    if mode != "silent":
        print(json.dumps({"url": "http://127.0.0.1:8123/?key=k", "port": 8123}), flush=True)
    while True:
        time.sleep(1)


def daily(args):
    home = option(args, "--home")
    now = datetime.datetime.now(TAIPEI)
    status = {
        "ok": True,
        "ran_at": now.strftime("%Y-%m-%dT%H:%M+08:00"),
        "update": {"twse": "ok", "tpex": "ok"},
        "current": {"date": now.strftime("%Y-%m-%d"), "kind": "provisional"},
        "open_items": 3,
        "awaiting_choice": 0,
        "next_session": (now + datetime.timedelta(days=1)).strftime("%Y-%m-%d"),
        "problems": [],
    }
    text = json.dumps(status)
    if home:
        with open(os.path.join(home, "status.json"), "w") as f:
            f.write(text + "\n")
    print(text, flush=True)
    return 0


def main(args):
    if args[:1] == ["-c"]:
        return 0
    if args[:2] != ["-m", "twsig"]:
        return 2
    rest = args[2:]
    if rest[:1] == ["serve"]:
        return serve()
    if rest[:2] == ["anchor", "check"]:
        print(json.dumps({"last": None, "problems": []}), flush=True)
        return 0
    if rest[:1] == ["daily"]:
        return daily(rest)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
