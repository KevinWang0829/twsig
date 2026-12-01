#!/bin/bash
# Makes app/mac/AppIcon.icns from the drawing in make-icon.swift. The .icns is kept in the repository;
# run this again only when the drawing changes. The work is done in a temporary folder outside the repository.
# Usage: app/mac/tools/make-icon.sh
set -euo pipefail
[ $# -eq 0 ] || { echo "usage: app/mac/tools/make-icon.sh" >&2; exit 2; }
tools=$(cd "$(dirname "$0")" && pwd)
tmp=$(mktemp -d -t twsig-desk-icon)
trap 'rm -rf "$tmp"' EXIT
swift "$tools/make-icon.swift" "$tmp/1024.png"
set=$tmp/AppIcon.iconset
mkdir "$set"
for n in 16 32 128 256 512; do
    sips -z "$n" "$n" "$tmp/1024.png" --out "$set/icon_${n}x${n}.png" >/dev/null
    sips -z "$((n * 2))" "$((n * 2))" "$tmp/1024.png" --out "$set/icon_${n}x${n}@2x.png" >/dev/null
done
iconutil -c icns "$set" -o "$tmp/AppIcon.icns"
cp "$tmp/AppIcon.icns" "$tools/../AppIcon.icns"
echo "$(cd "$tools/.." && pwd)/AppIcon.icns"
