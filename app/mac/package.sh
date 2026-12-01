#!/bin/bash
# Makes the standalone 股票提醒.app (it carries its own Python, pandas and numpy, and the engine's files) and a zip of
# it in OUTPUT_FOLDER (default app/mac/dist), then prints both paths.
# It only builds: it installs nothing, opens nothing, starts nothing, and never touches app/mac/build.
# Downloads, once, into app/mac/.build/payload-cache (a second run is offline): the Python below from
# python-build-standalone's GitHub release (checked against the release's SHA256SUMS and the checksum pinned here), and
# the wheels below from PyPI (checked against the hashes pinned here). With TWSIG_PACKAGE_OFFLINE=1 it downloads
# nothing and ends with status 3 when the cache lacks a file.
# Like build.sh, the bundle is assembled and signed in a temporary folder outside the repository (iCloud tags a fresh
# bundle here before codesign sees it), then moved in.
# Usage: app/mac/package.sh [OUTPUT_FOLDER]
set -euo pipefail
usage() {
    echo "usage: app/mac/package.sh [OUTPUT_FOLDER]" >&2
    exit 2
}
[ $# -le 1 ] || usage
mac=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$mac/../.." && pwd)
out=${1:-$mac/dist}
case "$out" in
    "" | -*) usage ;;
esac
name="股票提醒.app"
syspython=/usr/bin/python3

PBS_TAG=20251031
PBS_FILE=cpython-3.9.25+20251031-aarch64-apple-darwin-install_only_stripped.tar.gz
PBS_SHA256=1dca0e37d56b7da3ec6a7d2f75cc72a2df3bd05751606300934b2dc6fd7026ea
PBS_BASE=https://github.com/astral-sh/python-build-standalone/releases/download/$PBS_TAG
PBS_URL=$PBS_BASE/${PBS_FILE//+/%2B}
SUMS_FILE=SHA256SUMS-$PBS_TAG
# file, sha256 (PyPI's own digests); the versions the development environment runs
WHEELS=(
    "numpy-1.24.2-cp39-cp39-macosx_11_0_arm64.whl adbdce121896fd3a17a77ab0b0b5eedf05a9834a18699db6829a64e1dfccca7f"
    "pandas-2.0.0-cp39-cp39-macosx_11_0_arm64.whl a4f789b7c012a608c08cda4ff0872fd979cb18907a37982abe884e6f529b8793"
    "python_dateutil-3.0.0-py2.py3-none-any.whl 3c79630202e4152c6add678446984236efe4f57e84d8e892aab0637bab82e9fd"
    "pytz-2026.6-py2.py3-none-any.whl 7fed3fee8fd6bd4a2b7b75a8d56021d0624127bf69bd5691f115db929ac570b3"
    "six-1.17.0-py2.py3-none-any.whl 4721f391ed90541fddacab5acf947aa0d3dc7d27b2e1e8eda2be8970586c3274"
    "tzdata-2026.6-py2.py3-none-any.whl 0a10eec6e13ef16b627fabed9a5f2ba61a62b1c67f327305f4e7e412a70b4aec"
)
REQUIREMENTS="numpy==1.24.2 pandas==2.0.0 python-dateutil==3.0.0 pytz==2026.6 six==1.17.0 tzdata==2026.6"

cache=$mac/.build/payload-cache
mkdir -p "$cache/python" "$cache/wheels"

sha256() { shasum -a 256 "$1" | cut -d' ' -f1; }

# 1. What the cache lacks (checked before anything is built or downloaded).
missing=()
[ -f "$cache/python/$PBS_FILE" ] || missing+=("$PBS_FILE")
[ -f "$cache/python/$SUMS_FILE" ] || missing+=("$SUMS_FILE")
for entry in "${WHEELS[@]}"; do
    file=${entry%% *}
    [ -f "$cache/wheels/$file" ] || missing+=("$file")
done
if [ ${#missing[@]} -gt 0 ] && [ "${TWSIG_PACKAGE_OFFLINE:-}" = "1" ]; then
    echo "package: the payload cache lacks ${missing[*]}" >&2
    exit 3
fi

tmp=$(mktemp -d -t twsig-desk-package)
trap 'rm -rf "$tmp"' EXIT

# 2. The Python: downloaded once, checked every time.
fetch() {
    local url=$1 target=$2
    curl --fail --location --proto '=https' --silent --show-error --user-agent "package-script" \
        --output "$target.part" "$url"
    mv "$target.part" "$target"
}
[ -f "$cache/python/$SUMS_FILE" ] || fetch "$PBS_BASE/SHA256SUMS" "$cache/python/$SUMS_FILE"
[ -f "$cache/python/$PBS_FILE" ] || fetch "$PBS_URL" "$cache/python/$PBS_FILE"
published=$(awk -v f="$PBS_FILE" '$2 == f { print $1 }' "$cache/python/$SUMS_FILE")
actual=$(sha256 "$cache/python/$PBS_FILE")
if [ "$published" != "$PBS_SHA256" ] || [ "$actual" != "$PBS_SHA256" ]; then
    echo "package: $PBS_FILE: checksum $actual, release says ${published:-nothing}, pinned $PBS_SHA256" >&2
    exit 1
fi

app="$tmp/$name"
payload="$app/Contents/Resources/payload"
mkdir -p "$app/Contents/MacOS" "$payload"
tar -xzf "$cache/python/$PBS_FILE" -C "$payload"
python="$payload/python/bin/python3"
[ -x "$python" ] || { echo "package: no python in $PBS_FILE" >&2; exit 1; }

# 3. The wheels: downloaded once with the bundled Python's pip (binary only, hashes required), checked every time,
#    then installed into the bundled Python's own site-packages.
pip() {
    env -i HOME="$tmp" PATH=/usr/bin:/bin PIP_CONFIG_FILE=/dev/null PYTHONNOUSERSITE=1 \
        "$python" -I -m pip --isolated --no-cache-dir --disable-pip-version-check "$@"
}
need_download=0
for entry in "${WHEELS[@]}"; do
    [ -f "$cache/wheels/${entry%% *}" ] || need_download=1
done
if [ $need_download = 1 ]; then
    req="$tmp/requirements.txt"
    : >"$req"
    for spec in $REQUIREMENTS; do
        for entry in "${WHEELS[@]}"; do
            file=${entry%% *}
            dist=$(echo "${spec%%==*}" | tr '-' '_')
            case "$file" in "$dist-${spec##*==}-"*) echo "$spec --hash=sha256:${entry##* }" >>"$req" ;; esac
        done
    done
    pip download --only-binary :all: --no-deps --require-hashes -r "$req" -d "$cache/wheels" >&2
fi
wheel_paths=()
for entry in "${WHEELS[@]}"; do
    file=${entry%% *}
    actual=$(sha256 "$cache/wheels/$file")
    if [ "$actual" != "${entry##* }" ]; then
        echo "package: $file: checksum $actual, pinned ${entry##* }" >&2
        exit 1
    fi
    wheel_paths+=("$cache/wheels/$file")
done
pip install --no-index --no-deps --no-compile --no-warn-script-location "${wheel_paths[@]}" >&2

# 4. Trim what the engine cannot need; every licence file stays.
lib="$payload/python/lib/python3.9"
site="$lib/site-packages"
rm -rf "$site"/pip "$site"/pip-*.dist-info "$site"/setuptools "$site"/setuptools-*.dist-info \
    "$site"/pkg_resources "$site"/_distutils_hack "$site"/distutils-precedence.pth \
    "$lib"/idlelib "$lib"/tkinter "$lib"/turtledemo "$lib"/ensurepip "$lib"/test "$lib"/lib2to3/tests \
    "$lib"/distutils/tests "$lib"/unittest/test "$lib"/ctypes/test "$lib"/sqlite3/test "$lib"/config-3.9-darwin \
    "$lib"/lib-dynload/_tkinter*.so \
    "$payload"/python/lib/libtcl* "$payload"/python/lib/libtk* "$payload"/python/lib/tcl* "$payload"/python/lib/tk* \
    "$payload"/python/lib/itcl* "$payload"/python/lib/thread* "$payload"/python/lib/pkgconfig \
    "$payload"/python/include "$payload"/python/share \
    "$payload"/python/bin/pip* "$payload"/python/bin/idle* "$payload"/python/bin/pydoc* "$payload"/python/bin/2to3* \
    "$payload"/python/bin/python*-config "$payload"/python/bin/f2py*
find "$site/pandas" "$site/numpy" -type d -name tests -prune -exec rm -rf {} +
find "$payload" -type d -name __pycache__ -prune -exec rm -rf {} +
find "$payload" -name "*.pyc" -delete
[ -f "$lib/LICENSE.txt" ] || { echo "package: Python's LICENSE.txt is missing" >&2; exit 1; }
env -i PATH=/usr/bin:/bin "$python" -I -B -c "import pandas, numpy; assert pandas.__version__ == '2.0.0' and numpy.__version__ == '1.24.2'"
find "$payload" -type d -name __pycache__ -prune -exec rm -rf {} +

# 5. The engine's files, from the repository (git's list: no ignored files, no __pycache__, never data/).
"$syspython" -I "$mac/tools/payload.py" root "$repo" "$payload/root"
version=$(plutil -extract CFBundleShortVersionString raw "$mac/Info.plist")
# the version covers both parts the app unpacks (before signing, so it depends only on the inputs) and the pins
payload_version=$("$syspython" -I "$mac/tools/payload.py" version "$version" "$payload/root" "$payload/python" \
    "$PBS_FILE" "$PBS_SHA256" "${WHEELS[@]}")

# 6. The shell itself.
swift build -c release --package-path "$mac" >&2
bin=$(swift build -c release --package-path "$mac" --show-bin-path)
cp "$bin/Desk" "$app/Contents/MacOS/Desk"
cp "$mac/Info.plist" "$app/Contents/Info.plist"
cp "$mac/AppIcon.icns" "$app/Contents/Resources/AppIcon.icns"
"$syspython" -I -c 'import json, sys; open(sys.argv[2], "w", encoding="utf-8").write(json.dumps({"standalone": True, "payload": sys.argv[1]}) + "\n")' \
    "$payload_version" "$app/Contents/Resources/desk.json"
plutil -lint "$app/Contents/Info.plist" >/dev/null

# 7. Sign: every Mach-O in the payload ad hoc, then the bundle; then check.
xattr -cr "$app"
count=0
while IFS= read -r file; do
    if ! said=$(codesign --force --sign - "$file" 2>&1); then
        echo "$said" >&2
        exit 1
    fi
    count=$((count + 1))
done < <("$syspython" -I "$mac/tools/payload.py" macho "$payload")
codesign --force --sign - "$app" 2>/dev/null
codesign --verify --deep --strict "$app"
while IFS= read -r file; do
    codesign --verify --strict "$file"
done < <("$syspython" -I "$mac/tools/payload.py" macho "$payload")
echo "signed: $count Mach-O files in the payload, then the bundle" >&2

# 8. The zip, made before the bundle enters the repository's folder; without extended attributes (the system's
#    provenance marks would come along as ._ files).
zip="twsig-desk-$version-arm64.zip"      # ASCII: GitHub drops other characters from an asset's name
(cd "$tmp" && ditto -c -k --norsrc --noextattr --noacl --keepParent "$name" "$zip")

mkdir -p "$out"
out=$(cd "$out" && pwd)
rm -rf "${out:?}/$name" "${out:?}/$zip"
mv "$app" "$out/$name"
mv "$tmp/$zip" "$out/$zip"
echo "payload: $payload_version" >&2
echo "$out/$name"
echo "$out/$zip"
