"""The standalone app made by app/mac/package.sh: packaged into a temporary folder only when the payload cache already
holds the downloads (the normal suite never needs the network), then started only in dry mode with temporary paths.
No test here loads a page, posts /api/run, downloads market data or opens data/*.db."""
import hashlib
import json
import os
import re
import shutil
import signal
import time
import subprocess
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
MAC = ROOT / "app" / "mac"
USER_BUILD = MAC / "build"
NAME = "股票提醒.app"


def _info_version():
    r = subprocess.run(["plutil", "-extract", "CFBundleShortVersionString", "raw", str(MAC / "Info.plist")],
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


def test_one_version_number():
    """Info.plist sets the number; pyproject.toml and the Swift copy (`Desk --version`) agree with it."""
    version = _info_version()
    assert re.fullmatch(r"\d+\.\d+\.\d+", version)
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert re.search(r'(?m)^version = "([^"]+)"$', pyproject).group(1) == version
    swift = (MAC / "Sources" / "DeskCore" / "Version.swift").read_text(encoding="utf-8")
    assert re.search(r'static let string = "([^"]+)"', swift).group(1) == version
    script = (MAC / "package.sh").read_text(encoding="utf-8")
    assert 'zip="twsig-desk-$version-arm64.zip"' in script
    assert "plutil -extract CFBundleShortVersionString raw" in script


def test_payload_entries_agree():
    """The entries package.sh copies are the ones the app replaces in the root (and never data/)."""
    swift = (MAC / "Sources" / "DeskCore" / "PayloadSync.swift").read_text(encoding="utf-8")
    owned = re.findall(r'"([^"]+)"', re.search(r"static let owned = \[([^\]]*)\]", swift).group(1))
    helper = (MAC / "tools" / "payload.py").read_text(encoding="utf-8")
    entries = re.findall(r'"([^"]+)"', re.search(r"ROOT_ENTRIES = \(([^)]*)\)", helper).group(1))
    assert [e.replace("src/twsig", "src") for e in entries] == owned
    assert not any(e.startswith("data") for e in owned)


@pytest.mark.parametrize("args", [["a", "b"], ["--help"], ["-o"]])
def test_package_script_takes_at_most_one_output_folder(tmp_path, args):
    r = subprocess.run(["/bin/bash", str(MAC / "package.sh"), *args], capture_output=True, text=True,
                       cwd=str(tmp_path), timeout=60)
    assert r.returncode == 2
    assert r.stdout == ""
    assert r.stderr.strip() == "usage: app/mac/package.sh [OUTPUT_FOLDER]"
    assert list(tmp_path.iterdir()) == []


# --- The packaged app --------------------------------------------------------------------------------------------

def _listing(folder):
    """Every path under the folder with its size and modification time; None when the folder is absent."""
    if not folder.exists():
        return None
    return sorted((str(p.relative_to(folder)), p.lstat().st_size, p.lstat().st_mtime_ns)
                  for p in [folder, *folder.rglob("*")])


@pytest.fixture(scope="module")
def packaged(tmp_path_factory):
    if shutil.which("swift") is None:
        pytest.skip("swift is not installed")
    out = tmp_path_factory.mktemp("package")
    before = _listing(USER_BUILD)
    env = dict(os.environ, TWSIG_PACKAGE_OFFLINE="1")
    r = subprocess.run(["/bin/bash", str(MAC / "package.sh"), str(out)], capture_output=True, text=True, cwd=ROOT,
                       env=env, timeout=1800)
    if r.returncode == 3:
        pytest.skip(r.stderr.strip() + " (run app/mac/package.sh once with the network)")
    assert r.returncode == 0, r.stdout + r.stderr
    assert _listing(USER_BUILD) == before
    version = _info_version()
    app, zipped = out / NAME, out / f"twsig-desk-{version}-arm64.zip"
    assert r.stdout.strip().splitlines()[-2:] == [str(app), str(zipped)]
    return app, zipped


@pytest.fixture
def dry(tmp_path):
    """The dry-mode environment with every path temporary (and HOME too)."""
    for name in ("home", "anchor", "agents", "support", "caches"):
        (tmp_path / name).mkdir()
    env = {"PATH": "/usr/bin:/bin", "HOME": str(tmp_path), "TMPDIR": os.environ.get("TMPDIR", "/tmp"),
           "TWSIG_DESK_DRY": "1", "TWSIG_DESK_HOME": str(tmp_path / "home"),
           "TWSIG_DESK_ANCHOR": str(tmp_path / "anchor" / "anchor.jsonl"),
           "TWSIG_DESK_PREFS_FILE": str(tmp_path / "prefs.json"), "TWSIG_DESK_AGENTS_DIR": str(tmp_path / "agents"),
           "TWSIG_DESK_SUPPORT": str(tmp_path / "support"), "TWSIG_DESK_CACHES": str(tmp_path / "caches")}
    return tmp_path, env


def _desk(app):
    return str(app / "Contents" / "MacOS" / "Desk")


def _python(tmp):
    """The interpreter the standalone app runs: its unpacked copy in the support folder, never the bundle's."""
    return str(tmp / "support" / "python" / "bin" / "python3")


def _engine_env(tmp):
    """What Config.engineEnvironment gives the engine in the standalone app."""
    root = tmp / "support" / "root"
    return {"PATH": "/usr/bin:/bin", "HOME": str(tmp), "PYTHONPATH": str(root / "src"), "PYTHONNOUSERSITE": "1",
            "PYTHONPYCACHEPREFIX": str(tmp / "caches" / "pycache")}


def _synced(app, tmp, env):
    r = subprocess.run([_desk(app), "--run"], capture_output=True, text=True, env=env, cwd=str(tmp), timeout=300)
    assert r.returncode == 0, r.stderr
    return r


def test_the_bundle_and_the_zip(packaged):
    app, zipped = packaged
    contents = app / "Contents"
    desk = json.loads((contents / "Resources" / "desk.json").read_text(encoding="utf-8"))
    assert desk["standalone"] is True
    assert re.fullmatch(re.escape(_info_version()) + r"-[0-9a-f]{12}", desk["payload"])
    assert (contents / "Resources" / "AppIcon.icns").read_bytes() == (MAC / "AppIcon.icns").read_bytes()
    root = contents / "Resources" / "payload" / "root"
    assert sorted(p.name for p in root.iterdir()) == ["app", "pyproject.toml", "registrations", "reports", "rules",
                                                     "seed", "src"]
    assert (root / "rules" / "rules.json").is_file()
    assert (root / "registrations" / "上櫃檢驗登記.md").is_file()
    assert (root / "app" / "web" / "index.html").is_file()
    assert (root / "src" / "twsig" / "config.py").read_bytes() == (ROOT / "src" / "twsig" / "config.py").read_bytes()
    assert not list(app.rglob("__pycache__")) and not list(app.rglob("*.pyc")) and not list(app.rglob("*.db"))
    python = contents / "Resources" / "payload" / "python"
    assert (python / "lib" / "python3.9" / "LICENSE.txt").is_file()
    for gone in ("lib/python3.9/tkinter", "lib/python3.9/idlelib", "lib/python3.9/ensurepip",
                 "lib/python3.9/site-packages/pip", "lib/python3.9/site-packages/pandas/tests"):
        assert not (python / gone).exists(), gone
    for dist in ("numpy-1.24.2", "pandas-2.0.0"):
        info = python / "lib" / "python3.9" / "site-packages" / f"{dist}.dist-info"
        assert any("LICENSE" in p.name.upper() for p in info.rglob("*")), dist
    r = subprocess.run(["codesign", "--verify", "--deep", "--strict", str(app)], capture_output=True, text=True,
                       timeout=300)
    assert r.returncode == 0, r.stderr
    with zipfile.ZipFile(zipped) as z:
        # ditto writes UTF-8 names without the zip's UTF-8 flag (zipfile then reads them as cp437)
        names = [i.filename if i.flag_bits & 0x800 else i.filename.encode("cp437").decode("utf-8")
                 for i in z.infolist()]
    assert not [n for n in names if "/._" in n or n.startswith("__MACOSX")]
    assert f"{NAME}/Contents/MacOS/Desk" in names
    assert f"{NAME}/Contents/Resources/payload/python/bin/python3.9" in names


def test_the_zip_unpacks_to_a_bundle_whose_signature_holds(packaged, tmp_path):
    _, zipped = packaged
    r = subprocess.run(["ditto", "-x", "-k", str(zipped), str(tmp_path)], capture_output=True, text=True,
                       timeout=300)
    assert r.returncode == 0, r.stderr
    unpacked = tmp_path / NAME
    assert (unpacked / "Contents" / "Resources" / "payload" / "python" / "bin" / "python3").is_symlink()
    r = subprocess.run(["codesign", "--verify", "--deep", "--strict", str(unpacked)], capture_output=True, text=True,
                       timeout=300)
    assert r.returncode == 0, r.stderr


def test_version(packaged, dry):
    app, _ = packaged
    tmp, env = dry
    r = subprocess.run([_desk(app), "--version"], capture_output=True, text=True, env=env, timeout=60)
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout) == {"version": _info_version()}


@pytest.mark.parametrize("missing", ["TWSIG_DESK_SUPPORT", "TWSIG_DESK_CACHES"])
def test_dry_standalone_refuses_without_its_folders(packaged, dry, missing):
    app, _ = packaged
    tmp, env = dry
    del env[missing]
    r = subprocess.run([_desk(app), "--run"], capture_output=True, text=True, env=env, cwd=str(tmp), timeout=60)
    assert r.returncode == 2
    assert r.stderr.strip() == f"dry mode needs {missing}"
    assert list((tmp / "support").iterdir()) == []


def test_run_syncs_the_payload_and_leaves_the_bundle_alone(packaged, dry):
    app, _ = packaged
    tmp, env = dry
    before = _listing(app)
    started = time.monotonic()
    r = _synced(app, tmp, env)
    seconds = time.monotonic() - started
    size = subprocess.run(["du", "-sk", str(tmp / "support")], capture_output=True, text=True).stdout.split()[0]
    print(f"first sync: {seconds:.1f} s, support folder {int(size) / 1024:.0f} MB")
    lines = r.stdout.splitlines()
    assert len(lines) == 1
    report = json.loads(lines[0])
    assert report["outcome"] == "skipped" and report["decision"] == "no ledger"
    root = tmp / "support" / "root"
    version = json.loads((app / "Contents" / "Resources" / "desk.json").read_text(encoding="utf-8"))["payload"]
    assert (root / ".payload").read_text(encoding="utf-8") == version + "\n"
    assert (root / "src" / "twsig" / "__main__.py").is_file()
    assert not (root / "data").exists()
    assert list((tmp / "home").iterdir()) == [] and list((tmp / "agents").iterdir()) == []
    # the unpacked interpreter and its libraries keep their own signatures and carry no extended attributes from
    # the bundle (the system may add its own provenance mark)
    python = tmp / "support" / "python"
    a_so = next((python / "lib" / "python3.9" / "site-packages" / "numpy" / "core").glob("_multiarray_umath*.so"))
    for code in (python / "bin" / "python3", a_so):
        r = subprocess.run(["codesign", "--verify", "--strict", str(code)], capture_output=True, text=True,
                           timeout=60)
        assert r.returncode == 0, (code, r.stderr)
        r = subprocess.run(["xattr", str(code)], capture_output=True, text=True, timeout=60)
        assert "com.apple.quarantine" not in r.stdout
    assert (python / "bin" / "python3").is_symlink()

    # a second run finds the root current and keeps data/ and what the payload does not own
    (root / "data").mkdir()
    (root / "data" / "keep.txt").write_text("keep", encoding="utf-8")
    (root / "src" / "twsig" / "stray.py").write_text("", encoding="utf-8")
    _synced(app, tmp, env)
    assert (root / "src" / "twsig" / "stray.py").exists()
    # a different version (as after an update of the app) replaces the owned entries, and data/ stays
    (root / ".payload").write_text("older\n", encoding="utf-8")
    _synced(app, tmp, env)
    assert not (root / "src" / "twsig" / "stray.py").exists()
    assert (root / "data" / "keep.txt").read_text(encoding="utf-8") == "keep"
    assert (root / ".payload").read_text(encoding="utf-8") == version + "\n"

    r = subprocess.run([_python(tmp), "-c", "import twsig, pandas, numpy; from twsig import config; "
                        "print(pandas.__version__, numpy.__version__, config.ROOT)"],
                       capture_output=True, text=True, env=_engine_env(tmp), cwd=str(root), timeout=300)
    assert r.returncode == 0, r.stderr
    pandas_version, numpy_version, engine_root = r.stdout.split()
    assert (pandas_version, numpy_version) == ("2.0.0", "1.24.2")
    assert Path(engine_root) == root.resolve()

    assert _listing(app) == before
    r = subprocess.run(["codesign", "--verify", "--deep", "--strict", str(app)], capture_output=True, text=True,
                       timeout=300)
    assert r.returncode == 0, r.stderr


def test_anchor_check_and_serve_with_the_bundled_python(packaged, dry):
    app, _ = packaged
    tmp, env = dry
    _synced(app, tmp, env)
    root = tmp / "support" / "root"
    home, anchor = tmp / "home", tmp / "anchor" / "anchor.jsonl"
    r = subprocess.run([_python(tmp), "-m", "twsig", "anchor", "check", "--home", str(home), "--anchor", str(anchor)],
                       capture_output=True, text=True, env=_engine_env(tmp), cwd=str(root), timeout=300)
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout) == {"last": None, "problems": []}

    # the server's first line, then it is ended: no page is ever loaded (a page on an empty home starts a download)
    proc = subprocess.Popen([_python(tmp), "-m", "twsig", "serve", "--home", str(home), "--anchor", str(anchor),
                             "--web", str(root / "app" / "web")], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            stdin=subprocess.DEVNULL, text=True, env=_engine_env(tmp), cwd=str(root),
                            start_new_session=True)
    try:
        first = json.loads(proc.stdout.readline())
        assert first["url"].startswith(f"http://127.0.0.1:{first['port']}/?key=")
    finally:
        os.killpg(proc.pid, signal.SIGTERM)
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.wait(timeout=10)
        proc.stdout.close()
        proc.stderr.close()
    assert list(home.iterdir()) == []
    assert not (root / "data").exists()


def test_update_installs_the_release_zip_into_a_temporary_bundle(packaged, dry):
    """The app's own update with the real release file, read through a feed file: downloaded, checked, unpacked and
    put in the place of a temporary bundle (never the running one, never reopened); what lands there is the packaged
    app with its signature whole."""
    app, zipped = packaged
    tmp, env = dry
    version = _info_version()
    target = tmp / "apps" / NAME
    (target / "Contents").mkdir(parents=True)
    (target / "old.txt").write_text("old", encoding="utf-8")
    digest = hashlib.sha256()
    with open(zipped, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            digest.update(chunk)
    feed = tmp / "latest.json"
    feed.write_text(json.dumps({"tag_name": f"v{version}", "draft": False, "prerelease": False, "assets": [{
        "name": zipped.name, "browser_download_url": zipped.as_uri(), "size": zipped.stat().st_size,
        "digest": "sha256:" + digest.hexdigest()}]}), encoding="utf-8")
    # the running app stands in as an older version; outside dry mode these variables do nothing
    env.update(TWSIG_DESK_UPDATE_FEED=str(feed), TWSIG_DESK_UPDATE_BUNDLE=str(target),
               TWSIG_DESK_UPDATE_VERSION="0.0.1")
    before = _listing(app)

    r = subprocess.run([_desk(app), "--update-check"], capture_output=True, text=True, env=env, cwd=str(tmp),
                       timeout=120)
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout) == {"version": "0.0.1", "standalone": True, "canUpdate": True, "latest": version,
                                    "state": "idle", "problems": []}
    r = subprocess.run([_desk(app), "--update-check", "--install"], capture_output=True, text=True, env=env,
                       cwd=str(tmp), timeout=600)
    assert r.returncode == 0, r.stderr
    assert r.stdout.splitlines() == [json.dumps({"installed": version}, separators=(",", ":"))]

    assert [p.name for p in (tmp / "apps").iterdir()] == [NAME]
    assert not (target / "old.txt").exists()

    def names(folder):
        return sorted((str(p.relative_to(folder)), p.lstat().st_size)
                      for p in folder.rglob("*") if not p.is_dir() or p.is_symlink())

    assert names(target) == names(app)
    r = subprocess.run(["codesign", "--verify", "--deep", "--strict", str(target)], capture_output=True, text=True,
                       timeout=300)
    assert r.returncode == 0, r.stderr
    # the running bundle was not touched, nothing was unpacked or installed, and the same version is not newer
    assert _listing(app) == before
    assert list((tmp / "support").iterdir()) == [] and list((tmp / "home").iterdir()) == []
    assert list((tmp / "agents").iterdir()) == []
    del env["TWSIG_DESK_UPDATE_VERSION"]
    r = subprocess.run([_desk(app), "--update-check"], capture_output=True, text=True, env=env, cwd=str(tmp),
                       timeout=120)
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout)["latest"] is None
