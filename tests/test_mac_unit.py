"""The Swift unit tests of the Mac shell (app/mac), run as one test so a plain `pytest` covers them too."""
import datetime
import hashlib
import json
import os
import plistlib
import re
import shutil
import signal
import socket
import subprocess
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
MAC = ROOT / "app" / "mac"
CJK = re.compile(r"[⺀-鿿豈-﫿＀-￯　-〿]")


def _version():
    """The app's version, as Info.plist sets it (tests/test_mac_package.py holds the other copies to it)."""
    r = subprocess.run(["plutil", "-extract", "CFBundleShortVersionString", "raw", str(MAC / "Info.plist")],
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


def test_swift_unit_tests_pass():
    swift = shutil.which("swift")
    if swift is None:
        pytest.skip("swift is not installed")
    r = subprocess.run([swift, "test", "--package-path", "app/mac"], capture_output=True, text=True,
                       cwd=ROOT, timeout=900)
    assert r.returncode == 0, r.stdout + r.stderr


def _swift_files():
    skipped = (MAC / ".build", MAC / "build", MAC / "dist")
    return [p for p in MAC.rglob("*")
            if p.is_file() and not any(s in p.parents for s in skipped) and " 2." not in p.name]


def test_no_forbidden_sentences_in_swift_files():
    for path in _swift_files():
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        assert "回測未通過" not in text, path
        assert "不是投資建議" not in text, path


def test_chinese_text_lives_only_in_texts_swift():
    for path in (MAC / "Sources").rglob("*.swift"):
        if path.name == "Texts.swift":
            continue
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if line.lstrip().startswith("//"):
                continue
            assert not CJK.search(line), f"{path}:{number}"


def test_the_sidebar_is_as_wide_as_the_pages_navigation():
    """The window's sidebar material (Layout.swift) lies exactly under the page's navigation column (app.css)."""
    swift = (MAC / "Sources" / "DeskCore" / "Layout.swift").read_text(encoding="utf-8")
    css = (ROOT / "app" / "web" / "css" / "app.css").read_text(encoding="utf-8")
    native = re.search(r"static let sidebarWidth = (\d+)(?:\.0)?\b", swift)
    page = re.search(r"\.app\s*\{[^}]*grid-template-columns:\s*(\d+)px\s+minmax\(0, 1fr\)", css)
    assert native and page
    assert native.group(1) == page.group(1) == "184"


def test_the_menu_details_are_the_pages_routes():
    """Every detail the menus send is one route.js accepts: go:<route> for each of the seven pages, and update."""
    swift = (MAC / "Sources" / "DeskCore" / "Layout.swift").read_text(encoding="utf-8")
    route_js = (ROOT / "app" / "web" / "js" / "route.js").read_text(encoding="utf-8")
    routes = re.findall(r'"(\w+)"', re.search(r"export const ROUTES = \[([^\]]*)\]", route_js).group(1))
    details = re.findall(r'detail: "([\w:]+)"', swift)
    assert details[:7] == [f"go:{r}" for r in routes]
    assert sorted(set(details)) == sorted([f"go:{r}" for r in routes] + ["update"])
    assert 'export const MENU = [...ROUTES.map((name) => `go:${name}`), "update"];' in route_js


# --- The executable `Desk`, started only in dry mode with temporary paths ---------------------------------------

FAKE = MAC / "Tests" / "DeskCoreTests" / "Support" / "fake_twsig.py"
DEMO_ROOT = MAC / "tools" / "demo-root.sh"
TAIPEI = datetime.timezone(datetime.timedelta(hours=8))


@pytest.fixture(scope="session")
def desk():
    swift = shutil.which("swift")
    if swift is None:
        pytest.skip("swift is not installed")
    r = subprocess.run([swift, "build", "--package-path", str(MAC)], capture_output=True, text=True, cwd=ROOT,
                       timeout=900)
    assert r.returncode == 0, r.stdout + r.stderr
    r = subprocess.run([swift, "build", "--package-path", str(MAC), "--show-bin-path"], capture_output=True,
                       text=True, cwd=ROOT, timeout=300)
    assert r.returncode == 0, r.stderr
    return Path(r.stdout.strip()) / "Desk"


def _dry_env(tmp_path, root):
    env = {k: v for k, v in os.environ.items() if not k.startswith("TWSIG_DESK_")}
    for name in ("home", "anchor", "agents"):
        (tmp_path / name).mkdir(exist_ok=True)
    env.update(TWSIG_DESK_DRY="1", TWSIG_DESK_ROOT=str(root), TWSIG_DESK_HOME=str(tmp_path / "home"),
               TWSIG_DESK_ANCHOR=str(tmp_path / "anchor" / "anchor.jsonl"),
               TWSIG_DESK_PREFS_FILE=str(tmp_path / "prefs.json"), TWSIG_DESK_AGENTS_DIR=str(tmp_path / "agents"))
    return env


@pytest.fixture
def fake_root(tmp_path):
    root = tmp_path / "root"
    python = root / ".venv" / "bin" / "python"
    python.parent.mkdir(parents=True)
    python.write_text(f"#!/bin/sh\nexec /usr/bin/python3 '{FAKE}' \"$@\"\n", encoding="utf-8")
    python.chmod(0o755)
    return root


def _run(desk, env, *args):
    return subprocess.run([str(desk), *args], capture_output=True, text=True, env=env, cwd=env["TWSIG_DESK_HOME"],
                          timeout=120)


def test_desk_version(desk, tmp_path, fake_root):
    r = _run(desk, _dry_env(tmp_path, fake_root), "--version")
    assert r.returncode == 0
    assert json.loads(r.stdout) == {"version": _version()}


@pytest.mark.parametrize("missing", ["TWSIG_DESK_HOME", "TWSIG_DESK_ANCHOR", "TWSIG_DESK_PREFS_FILE",
                                     "TWSIG_DESK_AGENTS_DIR"])
@pytest.mark.parametrize("mode", [["--run"], [], ["-psn_0_12345"], ["file.txt"],
                                  ["--snapshot", "http://127.0.0.1:9/", "SNAP", "today"],
                                  ["--update-check"], ["--update-check", "--install"]])
def test_desk_dry_needs_every_temporary_path(desk, tmp_path, fake_root, missing, mode):
    """The app (also when Finder passes an argument that is not an option), --run, --snapshot and --update-check."""
    env = _dry_env(tmp_path, fake_root)
    del env[missing]
    fake_home = tmp_path / "user"
    fake_home.mkdir()
    env["HOME"] = str(fake_home)
    env["CFFIXED_USER_HOME"] = str(fake_home)
    mode = [str(tmp_path / "snap") if arg == "SNAP" else arg for arg in mode]
    r = subprocess.run([str(desk), *mode], capture_output=True, text=True, env=env, cwd=str(tmp_path), timeout=60)
    assert r.returncode == 2
    assert r.stdout == ""
    lines = r.stderr.strip().splitlines()
    assert len(lines) == 1 and missing in lines[0], lines
    assert list(fake_home.iterdir()) == []
    assert list((tmp_path / "home").iterdir()) == []
    assert list((tmp_path / "agents").iterdir()) == []
    assert not (tmp_path / "prefs.json").exists()
    assert not (tmp_path / "snap").exists()


@pytest.mark.parametrize("args", [["--bogus"], ["--run", "--bogus"], ["--version", "x"], ["--update-check", "x"],
                                  ["--update-check", "--install", "--install"], ["--install"]])
def test_desk_unknown_option_is_usage(desk, tmp_path, fake_root, args):
    env = _dry_env(tmp_path, fake_root)
    fake_home = tmp_path / "user"
    fake_home.mkdir()
    env["HOME"] = env["CFFIXED_USER_HOME"] = str(fake_home)
    r = subprocess.run([str(desk), *args], capture_output=True, text=True, env=env, cwd=str(tmp_path), timeout=60)
    assert r.returncode == 2
    assert r.stdout == ""
    assert r.stderr.startswith("usage: Desk"), r.stderr
    assert list(fake_home.iterdir()) == []


def test_desk_run_without_project_is_one_skipped_line(desk, tmp_path, fake_root):
    env = _dry_env(tmp_path, fake_root)
    del env["TWSIG_DESK_ROOT"]
    r = _run(desk, env, "--run")
    assert r.returncode == 0, r.stderr
    assert r.stdout.splitlines() == ['{"decision":"no project","guardLines":[],"notices":[],"outcome":"skipped"}']


def test_desk_run_without_ledger_is_skipped(desk, tmp_path, fake_root):
    r = _run(desk, _dry_env(tmp_path, fake_root), "--run")
    assert r.returncode == 0, r.stderr
    lines = r.stdout.splitlines()
    assert len(lines) == 1
    report = json.loads(lines[0])
    assert report["outcome"] == "skipped"
    assert report["decision"] == "no ledger"


def test_desk_run_with_ledger_runs_then_skips(desk, tmp_path, fake_root):
    env = _dry_env(tmp_path, fake_root)
    (tmp_path / "home" / "ledger.jsonl").write_text("", encoding="utf-8")
    r = _run(desk, env, "--run")
    assert r.returncode == 0, r.stderr
    lines = r.stdout.splitlines()
    assert len(lines) == 1
    report = json.loads(lines[0])
    tomorrow = datetime.datetime.now(TAIPEI) + datetime.timedelta(days=1)
    assert report["outcome"] == "ran"
    assert report["notices"] == [[f"{tomorrow.month}/{tomorrow.day} 開盤有 3 筆操作", "暫定"]]
    assert list((tmp_path / "agents").iterdir()) == []

    again = _run(desk, env, "--run")
    assert again.returncode == 0, again.stderr
    assert json.loads(again.stdout)["outcome"] == "skipped"


def _port_answers(port):
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=1):
            return True
    except OSError:
        return False


def test_desk_app_hidden_shows_the_demo_page_and_quits_on_sigterm(desk, tmp_path):
    root = tmp_path / "demo"
    subprocess.run(["/bin/sh", str(DEMO_ROOT), str(root), "week"], check=True, timeout=30)
    probe = tmp_path / "probe.txt"
    env = _dry_env(tmp_path, root)
    env.update(TWSIG_DESK_HIDDEN="1", TWSIG_DESK_NO_RUN="1", TWSIG_DESK_PROBE=str(probe))
    child = None
    app = subprocess.Popen([str(desk)], env=env, cwd=str(tmp_path), stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL)
    try:
        deadline = time.monotonic() + 60
        lines = []
        while time.monotonic() < deadline:
            lines = probe.read_text(encoding="utf-8").splitlines() if probe.exists() else []
            if any(line.startswith("page ") for line in lines) or app.poll() is not None:
                break
            time.sleep(0.2)
        assert any(line.startswith("page ") for line in lines), lines
        # the preparing state said what it was doing at each step; its bar only went forward, to the end
        progress = [line.split(" ", 2) for line in lines if line.startswith("progress ")]
        assert [label for _, _, label in progress] == ["正在檢查環境", "正在核對紀錄", "正在啟動", "正在啟動"], lines
        fractions = [float(fraction) for _, fraction, _ in progress]
        assert fractions == sorted(fractions) and fractions[0] == 0 and fractions[-1] == 1, lines
        children = subprocess.run(["pgrep", "-P", str(app.pid)], capture_output=True, text=True).stdout.split()
        assert len(children) == 1, children
        child = int(children[0])
        ports = [int(p) for p in re.findall(r":(\d+)\s*\(LISTEN\)", subprocess.run(
            ["lsof", "-nP", "-a", "-p", str(child), "-iTCP", "-sTCP:LISTEN"],
            capture_output=True, text=True).stdout)]
        assert ports and all(_port_answers(port) for port in ports)

        app.send_signal(signal.SIGTERM)
        assert app.wait(timeout=10) is not None
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            try:
                os.kill(child, 0)
            except ProcessLookupError:
                break
            time.sleep(0.1)
        else:
            pytest.fail(f"demo server {child} still running")
        for port in ports:
            assert not _port_answers(port)
    finally:
        # Never orphan the demo server: collect the app's children first, quit the app, then end what is left.
        leftovers = {child} if child is not None else set()
        if app.poll() is None:
            found = subprocess.run(["pgrep", "-P", str(app.pid)], capture_output=True, text=True).stdout.split()
            leftovers.update(int(pid) for pid in found)
            app.send_signal(signal.SIGTERM)
            try:
                app.wait(timeout=5)
            except subprocess.TimeoutExpired:
                app.kill()
                app.wait()
        for pid in leftovers:
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass


def test_desk_snapshot_refuses_outside_dry_mode(desk, tmp_path):
    env = {k: v for k, v in os.environ.items() if not k.startswith("TWSIG_DESK_")}
    fake_home = tmp_path / "user"
    fake_home.mkdir()
    env["HOME"] = str(fake_home)
    out = tmp_path / "snap"
    started = time.monotonic()
    r = subprocess.run([str(desk), "--snapshot", "http://127.0.0.1:9/", str(out), "today"], capture_output=True,
                       text=True, env=env, cwd=str(tmp_path), timeout=30)
    assert r.returncode == 2
    assert time.monotonic() - started < 10
    assert r.stdout == ""
    lines = r.stderr.strip().splitlines()
    assert len(lines) == 1 and "TWSIG_DESK_DRY" in lines[0], lines
    assert not out.exists()
    assert list(fake_home.iterdir()) == []


# --- The app's own update (`Desk --update-check`), only in dry mode, from a feed file, into a temporary bundle ---

def _bundle(folder, version, mark, identifier="local.twsig.desk"):
    """A stand-in bundle: an Info.plist, an executable Desk, a payload folder and a file that tells it apart."""
    app = folder / "Desk Test.app"
    (app / "Contents" / "MacOS").mkdir(parents=True)
    (app / "Contents" / "Resources" / "payload" / "root").mkdir(parents=True)
    with open(app / "Contents" / "Info.plist", "wb") as f:
        plistlib.dump({"CFBundleIdentifier": identifier, "CFBundleShortVersionString": version}, f)
    desk = app / "Contents" / "MacOS" / "Desk"
    desk.write_text("#!/bin/sh\n", encoding="utf-8")
    desk.chmod(0o755)
    (app / "mark.txt").write_text(mark, encoding="utf-8")
    return app


def _release(tmp_path, version, digest=None, **inside):
    """The release file of a stand-in bundle, zipped as package.sh zips the real one, and the feed file naming it."""
    staging = tmp_path / "staging"
    _bundle(staging, version, "new", **inside)
    zipped = tmp_path / f"twsig-desk-{version}-arm64.zip"
    subprocess.run(["ditto", "-c", "-k", "--norsrc", "--noextattr", "--noacl", "--keepParent",
                    str(staging / "Desk Test.app"), str(zipped)], check=True, timeout=60)
    data = zipped.read_bytes()
    feed = tmp_path / "latest.json"
    feed.write_text(json.dumps({"tag_name": f"v{version}", "draft": False, "prerelease": False, "assets": [{
        "name": zipped.name, "browser_download_url": zipped.as_uri(), "size": len(data),
        "digest": "sha256:" + (digest or hashlib.sha256(data).hexdigest())}]}), encoding="utf-8")
    return feed


def _update_env(tmp_path, fake_root, feed, bundle=None):
    env = _dry_env(tmp_path, fake_root)
    fake_home = tmp_path / "user"
    fake_home.mkdir()
    env.update(HOME=str(fake_home), CFFIXED_USER_HOME=str(fake_home), TWSIG_DESK_UPDATE_FEED=str(feed))
    if bundle is not None:
        env["TWSIG_DESK_UPDATE_BUNDLE"] = str(bundle)
    return env, fake_home


def test_desk_update_check_refuses_outside_dry_mode(desk, tmp_path):
    env = {k: v for k, v in os.environ.items() if not k.startswith("TWSIG_DESK_")}
    fake_home = tmp_path / "user"
    fake_home.mkdir()
    env["HOME"] = env["CFFIXED_USER_HOME"] = str(fake_home)
    env["TWSIG_DESK_UPDATE_FEED"] = str(tmp_path / "latest.json")
    for args in (["--update-check"], ["--update-check", "--install"]):
        r = subprocess.run([str(desk), *args], capture_output=True, text=True, env=env, cwd=str(tmp_path), timeout=30)
        assert r.returncode == 2
        assert r.stdout == ""
        lines = r.stderr.strip().splitlines()
        assert len(lines) == 1 and "TWSIG_DESK_DRY" in lines[0], lines
    assert list(fake_home.iterdir()) == []


def test_desk_update_check_needs_a_feed_file(desk, tmp_path, fake_root):
    """Dry mode never reads the real feed by itself: without a feed file the tool ends before it asks anything."""
    env = _dry_env(tmp_path, fake_root)
    started = time.monotonic()
    r = _run(desk, env, "--update-check")
    assert r.returncode == 2
    assert time.monotonic() - started < 10
    assert r.stdout == ""
    assert "TWSIG_DESK_UPDATE_FEED" in r.stderr
    assert not (tmp_path / "prefs.json").exists()


def test_desk_update_check_reads_the_feed_file_and_remembers_the_answer(desk, tmp_path, fake_root):
    feed = _release(tmp_path, "99.0.0")
    env, fake_home = _update_env(tmp_path, fake_root, feed)
    r = _run(desk, env, "--update-check")
    assert r.returncode == 0, r.stderr
    lines = r.stdout.splitlines()
    assert len(lines) == 1
    assert json.loads(lines[0]) == {"version": _version(), "standalone": False, "canUpdate": False,
                                    "latest": "99.0.0", "state": "idle", "problems": []}
    assert "update.check" in json.loads((tmp_path / "prefs.json").read_text(encoding="utf-8"))
    # without a bundle to replace, an install is not available and nothing is fetched
    r = _run(desk, env, "--update-check", "--install")
    assert r.returncode == 0, r.stderr
    said = json.loads(r.stdout)
    assert said["state"] == "idle" and said["latest"] == "99.0.0" and len(said["problems"]) == 1
    assert said["problems"][0].startswith("install: ")
    # a feed that is not newer, and one that cannot be read
    feed.write_text(json.dumps({"tag_name": "v0.0.1", "assets": [{
        "name": "twsig-desk-0.0.1-arm64.zip", "browser_download_url": (tmp_path / "x.zip").as_uri(), "size": 5}]}),
        encoding="utf-8")
    said = json.loads(_run(desk, env, "--update-check").stdout)
    assert said["latest"] is None and said["problems"] == []
    feed.write_text("not json", encoding="utf-8")
    said = json.loads(_run(desk, env, "--update-check").stdout)
    assert said["latest"] is None and said["state"] == "idle"
    assert len(said["problems"]) == 1 and said["problems"][0].startswith("check: ")
    assert list(fake_home.iterdir()) == []
    assert list((tmp_path / "agents").iterdir()) == []


def test_desk_update_install_replaces_the_temporary_bundle_and_never_reopens(desk, tmp_path, fake_root):
    apps = tmp_path / "apps"
    target = _bundle(apps, "0.0.1", "old")
    (apps / "other.txt").write_text("keep", encoding="utf-8")
    feed = _release(tmp_path, "99.0.0")
    env, fake_home = _update_env(tmp_path, fake_root, feed, target)
    r = _run(desk, env, "--update-check", "--install")
    assert r.returncode == 0, r.stderr
    assert r.stdout.splitlines() == ['{"installed":"99.0.0"}']
    assert (target / "mark.txt").read_text(encoding="utf-8") == "new"
    with open(target / "Contents" / "Info.plist", "rb") as f:
        assert plistlib.load(f)["CFBundleShortVersionString"] == "99.0.0"
    assert os.access(target / "Contents" / "MacOS" / "Desk", os.X_OK)
    assert sorted(p.name for p in apps.iterdir()) == ["Desk Test.app", "other.txt"]
    assert (apps / "other.txt").read_text(encoding="utf-8") == "keep"
    assert list(fake_home.iterdir()) == []
    assert list((tmp_path / "agents").iterdir()) == []


@pytest.mark.parametrize("case", ["digest", "identifier", "locked"])
def test_desk_update_install_that_stops_leaves_the_bundle_as_it_was(desk, tmp_path, fake_root, case):
    apps = tmp_path / "apps"
    target = _bundle(apps, "0.0.1", "old")
    feed = _release(tmp_path, "99.0.0", digest="0" * 64 if case == "digest" else None,
                    **({"identifier": "com.example.other"} if case == "identifier" else {}))
    env, _ = _update_env(tmp_path, fake_root, feed, target)
    holder = None
    if case == "locked":
        # another process holds the run lock, as a scheduled run does
        lock = tmp_path / "run.lock"
        holder = subprocess.Popen(["/usr/bin/python3", "-I", "-c",
                                   "import fcntl, sys, time; f = open(sys.argv[1], 'a+'); "
                                   "fcntl.flock(f, fcntl.LOCK_EX); print('held', flush=True); time.sleep(120)",
                                   str(lock)], stdout=subprocess.PIPE, text=True)
        assert holder.stdout.readline().strip() == "held"
    try:
        r = _run(desk, env, "--update-check", "--install")
    finally:
        if holder is not None:
            holder.kill()
            holder.wait()
            holder.stdout.close()
    assert r.returncode == 0, r.stderr
    said = json.loads(r.stdout)
    assert said["state"] == "failed" and said["latest"] == "99.0.0" and said["canUpdate"] is True
    assert said["problems"] and all(p.startswith("install: ") for p in said["problems"])
    assert (target / "mark.txt").read_text(encoding="utf-8") == "old"
    assert [p.name for p in apps.iterdir()] == ["Desk Test.app"]


@pytest.mark.parametrize("with_feed", [True, False])
def test_desk_app_checks_at_launch_only_with_a_feed_file(desk, tmp_path, with_feed):
    """The window app in dry mode: with a feed file its start-up check reads it and remembers the answer; without one
    nothing is checked or stored (dry mode never reaches for the real feed)."""
    root = tmp_path / "demo"
    subprocess.run(["/bin/sh", str(DEMO_ROOT), str(root), "week"], check=True, timeout=30)
    probe = tmp_path / "probe.txt"
    env = _dry_env(tmp_path, root)
    env.update(TWSIG_DESK_HIDDEN="1", TWSIG_DESK_NO_RUN="1", TWSIG_DESK_PROBE=str(probe))
    if with_feed:
        env["TWSIG_DESK_UPDATE_FEED"] = str(_release(tmp_path, "99.0.0"))
    prefs = tmp_path / "prefs.json"

    def stored():
        return json.loads(prefs.read_text(encoding="utf-8")) if prefs.exists() else {}

    app = subprocess.Popen([str(desk)], env=env, cwd=str(tmp_path), stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL)
    leftovers = set()
    try:
        deadline = time.monotonic() + 60
        lines = []
        while time.monotonic() < deadline:
            lines = probe.read_text(encoding="utf-8").splitlines() if probe.exists() else []
            if any(line.startswith("page ") for line in lines) or app.poll() is not None:
                break
            time.sleep(0.2)
        assert any(line.startswith("page ") for line in lines), lines
        deadline = time.monotonic() + (15 if with_feed else 2)
        while time.monotonic() < deadline and "update.check" not in stored():
            time.sleep(0.2)
        assert ("update.check" in stored()) is with_feed
        assert "updated" not in lines
    finally:
        # as above: never orphan the demo server
        found = subprocess.run(["pgrep", "-P", str(app.pid)], capture_output=True, text=True).stdout.split()
        leftovers.update(int(pid) for pid in found)
        if app.poll() is None:
            app.send_signal(signal.SIGTERM)
            try:
                app.wait(timeout=10)
            except subprocess.TimeoutExpired:
                app.kill()
                app.wait()
        time.sleep(0.5)
        for pid in leftovers:
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
