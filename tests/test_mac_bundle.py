"""The app bundle made by app/mac/build.sh: built into a test folder (never app/mac/build, the bundle the user runs),
checked and started only in dry mode with temporary paths."""
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
MAC = ROOT / "app" / "mac"
USER_BUILD = MAC / "build"
OUT = MAC / ".build" / "bundle-test"
APP = OUT / "股票提醒.app"


def _version():
    """The app's version, as Info.plist sets it (tests/test_mac_package.py holds the other copies to it)."""
    r = subprocess.run(["plutil", "-extract", "CFBundleShortVersionString", "raw", str(MAC / "Info.plist")],
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


def _listing(folder):
    """Every path under the folder with its modification time; None when the folder is absent."""
    if not folder.exists():
        return None
    return sorted((str(p.relative_to(folder)), p.lstat().st_mtime_ns) for p in [folder, *folder.rglob("*")])


@pytest.fixture(scope="module")
def built():
    if shutil.which("swift") is None:
        pytest.skip("swift is not installed")
    before = _listing(USER_BUILD)
    r = subprocess.run(["/bin/bash", str(MAC / "build.sh"), str(OUT)], capture_output=True, text=True, cwd=ROOT,
                       timeout=900)
    after = _listing(USER_BUILD)
    return r, before, after


@pytest.fixture(scope="module")
def bundle(built):
    r, _, _ = built
    assert r.returncode == 0, r.stdout + r.stderr
    assert r.stdout.strip().splitlines()[-1] == str(APP)
    return APP


def test_the_test_build_leaves_the_users_app_alone(bundle, built):
    _, before, after = built
    assert before == after


@pytest.mark.parametrize("args", [["a", "b"], ["--help"], ["-o"]])
def test_build_script_takes_at_most_one_output_folder(tmp_path, args):
    r = subprocess.run(["/bin/bash", str(MAC / "build.sh"), *args], capture_output=True, text=True,
                       cwd=str(tmp_path), timeout=60)
    assert r.returncode == 2
    assert r.stdout == ""
    assert r.stderr.strip() == "usage: app/mac/build.sh [OUTPUT_FOLDER]"
    assert list(tmp_path.iterdir()) == []


def _dry_env(tmp_path):
    env = {k: v for k, v in os.environ.items() if not k.startswith("TWSIG_DESK_")}
    for name in ("home", "anchor", "agents"):
        (tmp_path / name).mkdir(exist_ok=True)
    env.update(TWSIG_DESK_DRY="1", TWSIG_DESK_HOME=str(tmp_path / "home"),
               TWSIG_DESK_ANCHOR=str(tmp_path / "anchor" / "anchor.jsonl"),
               TWSIG_DESK_PREFS_FILE=str(tmp_path / "prefs.json"), TWSIG_DESK_AGENTS_DIR=str(tmp_path / "agents"))
    return env


def test_bundle_has_its_four_files(bundle):
    contents = bundle / "Contents"
    assert (contents / "MacOS" / "Desk").is_file()
    assert os.access(contents / "MacOS" / "Desk", os.X_OK)
    assert (contents / "Info.plist").is_file()
    assert (contents / "Resources" / "desk.json").is_file()
    # the icon is the repository's own file (made by app/mac/tools/make-icon.sh), copied as it is
    icon = contents / "Resources" / "AppIcon.icns"
    assert icon.read_bytes()[:4] == b"icns"
    assert icon.read_bytes() == (ROOT / "app" / "mac" / "AppIcon.icns").read_bytes()


def test_info_plist_is_valid_and_names_the_app(bundle):
    plist = bundle / "Contents" / "Info.plist"
    r = subprocess.run(["plutil", "-lint", str(plist)], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stdout + r.stderr
    r = subprocess.run(["plutil", "-convert", "json", "-o", "-", str(plist)], capture_output=True, text=True,
                       timeout=60)
    assert r.returncode == 0, r.stderr
    info = json.loads(r.stdout)
    assert info["CFBundleName"] == info["CFBundleDisplayName"] == "股票提醒"
    assert info["CFBundleIdentifier"] == "local.twsig.desk"
    assert info["CFBundleExecutable"] == "Desk"
    assert info["CFBundleIconFile"] == "AppIcon"
    assert info["CFBundlePackageType"] == "APPL"
    assert info["CFBundleShortVersionString"] == _version()
    assert info["CFBundleVersion"] == "1"
    assert info["LSMinimumSystemVersion"] == "13.0"
    assert info["NSHighResolutionCapable"] is True
    assert info["NSPrincipalClass"] == "NSApplication"
    assert info["NSAppTransportSecurity"] == {"NSAllowsLocalNetworking": True}


def test_desk_json_names_this_repository(bundle):
    data = json.loads((bundle / "Contents" / "Resources" / "desk.json").read_text(encoding="utf-8"))
    assert data == {"root": str(ROOT)}


def test_bundle_signature_verifies(bundle):
    r = subprocess.run(["codesign", "--verify", str(bundle)], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stdout + r.stderr


def test_bundle_version(bundle, tmp_path):
    r = subprocess.run([str(bundle / "Contents" / "MacOS" / "Desk"), "--version"], capture_output=True,
                       text=True, env=_dry_env(tmp_path), cwd=str(tmp_path), timeout=60)
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout) == {"version": _version()}


def test_bundle_run_reads_the_root_from_desk_json_and_skips_without_ledger(bundle, tmp_path):
    env = _dry_env(tmp_path)
    assert "TWSIG_DESK_ROOT" not in env
    r = subprocess.run([str(bundle / "Contents" / "MacOS" / "Desk"), "--run"], capture_output=True, text=True,
                       env=env, cwd=str(tmp_path), timeout=120)
    assert r.returncode == 0, r.stderr
    lines = r.stdout.splitlines()
    assert len(lines) == 1
    report = json.loads(lines[0])
    assert report["outcome"] == "skipped"
    assert report["decision"] == "no ledger"
    assert list((tmp_path / "home").iterdir()) == []
    assert list((tmp_path / "agents").iterdir()) == []
