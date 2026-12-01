"""Helpers of app/mac/package.sh, run with `/usr/bin/python3 -I` (standard library only).

  payload.py root REPO OUT          copy what the engine and the pages read at run time from the repository into OUT
  payload.py version APP ROOT PYTHON X...  the payload version: APP plus a hash of the file lists and contents of
                                    ROOT and PYTHON (symlinks by their target) and of X...
  payload.py macho FOLDER           the Mach-O files under FOLDER (executables, libraries, bundles), one per line
"""
import hashlib
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

# What the payload's root holds, relative to the repository (PayloadSync.owned in DeskCore names the same entries).
ROOT_ENTRIES = ("src/twsig", "rules", "registrations", "reports", "seed", "app/web", "pyproject.toml")
# iCloud's conflict copies: "name 2.ext" or "name 2"
DUPLICATE = re.compile(r" \d+(\.[^/]*)?$")
MACHO = {b"\xcf\xfa\xed\xfe", b"\xce\xfa\xed\xfe", b"\xca\xfe\xba\xbe", b"\xbe\xba\xfe\xca"}


def root(repo: Path, out: Path) -> int:
    listed = subprocess.run(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--",
                             *ROOT_ENTRIES], cwd=repo, capture_output=True, check=True).stdout
    names = sorted({n for n in listed.decode("utf-8").split("\0") if n})
    names = [n for n in names if "__pycache__" not in n.split("/") and not n.endswith((".pyc", ".DS_Store"))]
    duplicates = [n for n in names if DUPLICATE.search(Path(n).name)]
    if duplicates:
        print("package: iCloud duplicates in the repository (compare, then remove them):", file=sys.stderr)
        for n in duplicates:
            print(f"  {n}", file=sys.stderr)
        return 1
    copied = 0
    for name in names:
        source = repo / name
        if not source.is_file():           # listed but deleted in the working tree
            continue
        target = out / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        copied += 1
    for entry in ROOT_ENTRIES:
        if not (out / entry).exists():
            print(f"package: nothing copied for {entry}", file=sys.stderr)
            return 1
    print(f"payload root: {copied} files", file=sys.stderr)
    return 0


def version(app: str, folders, extra) -> str:
    digest = hashlib.sha256()
    for index, folder in enumerate(folders):
        digest.update(b"\2" + str(index).encode())
        for path in sorted(folder.rglob("*")):
            rel = path.relative_to(folder).as_posix().encode("utf-8")
            if path.name == "RECORD" and path.parent.name.endswith(".dist-info"):
                continue                  # pip's list of what it installed, with the build's temporary paths
            if path.is_symlink():
                digest.update(rel + b"\0->" + os.readlink(path).encode("utf-8"))
            elif path.is_file():
                digest.update(rel + b"\0" + hashlib.sha256(path.read_bytes()).digest())
    for item in extra:
        digest.update(b"\1" + item.encode("utf-8"))
    return f"{app}-{digest.hexdigest()[:12]}"


def macho(folder: Path):
    for dirpath, _, files in os.walk(folder):
        for name in sorted(files):
            path = Path(dirpath) / name
            if path.is_symlink() or not path.is_file():
                continue
            with open(path, "rb") as f:
                if f.read(4) in MACHO:
                    yield path


def main(argv) -> int:
    if len(argv) == 3 and argv[0] == "root":
        return root(Path(argv[1]), Path(argv[2]))
    if len(argv) >= 4 and argv[0] == "version":
        print(version(argv[1], [Path(argv[2]), Path(argv[3])], argv[4:]))
        return 0
    if len(argv) == 2 and argv[0] == "macho":
        for path in macho(Path(argv[1])):
            print(path)
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
