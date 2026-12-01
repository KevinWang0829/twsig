#!/bin/sh
# Makes <dir> a project root for the shell whose engine never downloads (ruling S14):
# <dir>/.venv/bin/python serves the demo scenario <scenario> (tests/web_demo.py) for `-m twsig serve`,
# answers `anchor check` with no problem, `daily` with "another run is in progress", the import check with 0.
# Usage: app/mac/tools/demo-root.sh <dir> <scenario>
set -eu
if [ $# -ne 2 ]; then
    echo "usage: demo-root.sh <dir> <scenario>" >&2
    exit 2
fi
repo=$(cd "$(dirname "$0")/../../.." && pwd)
case "$repo$2" in
    *"'"*) echo "demo-root.sh: a quote in the path or scenario" >&2; exit 2 ;;
esac
mkdir -p "$1/.venv/bin"
python="$1/.venv/bin/python"
cat > "$python" <<EOF
#!/bin/sh
REPO='$repo'
SCENARIO='$2'
EOF
cat >> "$python" <<'EOF'
case "$1" in
    -c) exit 0 ;;
    -m) [ "${2:-}" = twsig ] || exit 2 ;;
    *) exit 2 ;;
esac
case "${3:-}" in
    serve)
        exec "$REPO/.venv/bin/python" "$REPO/tests/web_demo.py" --scenario "$SCENARIO" --port 0 ;;
    anchor)
        [ "${4:-}" = check ] || exit 2
        echo '{"last": null, "problems": []}'
        exit 0 ;;
    daily)
        echo '{"problems": ["another run is in progress"]}'
        exit 1 ;;
    *)
        exit 2 ;;
esac
EOF
chmod 755 "$python"
