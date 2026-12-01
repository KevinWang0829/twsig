#!/bin/bash
# Builds 股票提醒.app from this repository into OUTPUT_FOLDER (default app/mac/build) and prints the bundle's path.
# It only builds: it installs nothing, opens nothing and starts nothing.
# The bundle is assembled and signed in a temporary folder outside the repository, then moved in: this folder is
# synced by iCloud, and the file provider tags a fresh bundle here before codesign sees it (codesign then refuses it).
# Usage: app/mac/build.sh [OUTPUT_FOLDER]
set -euo pipefail
usage() {
    echo "usage: app/mac/build.sh [OUTPUT_FOLDER]" >&2
    exit 2
}
[ $# -le 1 ] || usage
mac=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$mac/../.." && pwd)
out=${1:-$mac/build}
case "$out" in
    "" | -*) usage ;;
esac
name="股票提醒.app"

swift build -c release --package-path "$mac"
bin=$(swift build -c release --package-path "$mac" --show-bin-path)

tmp=$(mktemp -d -t twsig-desk-build)
trap 'rm -rf "$tmp"' EXIT
app="$tmp/$name"
mkdir -p "$app/Contents/MacOS" "$app/Contents/Resources"
cp "$bin/Desk" "$app/Contents/MacOS/Desk"
cp "$mac/Info.plist" "$app/Contents/Info.plist"
cp "$mac/AppIcon.icns" "$app/Contents/Resources/AppIcon.icns"
/usr/bin/python3 -I -c 'import json, sys; open(sys.argv[2], "w", encoding="utf-8").write(json.dumps({"root": sys.argv[1]}, ensure_ascii=False) + "\n")' \
    "$repo" "$app/Contents/Resources/desk.json"
plutil -lint "$app/Contents/Info.plist" >/dev/null
xattr -cr "$app"
codesign --force --sign - "$app"
codesign --verify --strict "$app"

mkdir -p "$out"
out=$(cd "$out" && pwd)
rm -rf "${out:?}/$name"
mv "$app" "$out/$name"
echo "$out/$name"
