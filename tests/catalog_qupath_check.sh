#!/bin/bash
# Checks an extension catalogue with QuPath's own extension manager (tests/catalog_qupath_check.groovy): QuPath reads it,
# installs the earlier release, offers the given release as an update after a restart, installs it, and then offers nothing.
#   QUPATH=/path/to/QuPath tests/catalog_qupath_check.sh <catalog.json> <extension name> <release name> [<sha256 of its jar>]
# Downloads the jars of the two releases from their main_url, as QuPath does, into a scratch extensions folder: the QuPath
# installation and your installed extensions are not changed. Needs python3 (serves the catalogue on 127.0.0.1).
# QUPATH_LAUNCHER can name the launcher instead (on Windows: ".../QuPath-0.7.0 (console).exe"); PYTHON the Python to use.
set -euo pipefail
CATALOG="$(cd "$(dirname "${1:?catalog.json to check}")" && pwd)/$(basename "$1")"
EXTENSION="${2:?extension name}"
RELEASE="${3:?release name}"
HERE="$(cd "$(dirname "$0")" && pwd)"
LAUNCHER="${QUPATH_LAUNCHER:-${QUPATH:?set QUPATH or QUPATH_LAUNCHER}/bin/QuPath}"
PYTHON="${PYTHON:-python3}"
WORK="$(mktemp -d)"
SERVER=""
cleanup() { [ -z "$SERVER" ] || kill "$SERVER" 2>/dev/null || true; rm -rf "$WORK"; }
trap cleanup EXIT
mkdir "$WORK/served" "$WORK/home"
PORT="$("$PYTHON" -c 'import socket; s = socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])')"
"$PYTHON" -m http.server "$PORT" --bind 127.0.0.1 --directory "$WORK/served" > "$WORK/server.log" 2>&1 &
SERVER=$!
for _ in $(seq 50); do "$PYTHON" -c "import socket; socket.create_connection(('127.0.0.1', $PORT), 1)" 2>/dev/null && break; sleep 0.2; done

export LC_CAT_SERVED="$WORK/served" LC_CAT_URL="http://127.0.0.1:$PORT" LC_CAT_FILE="$CATALOG" \
       LC_CAT_EXTENSION="$EXTENSION" LC_CAT_RELEASE="$RELEASE" LC_CAT_SHA256="${4:-}"
# a scratch home for whatever QuPath reads from HOME (the extension manager itself is given its own scratch folder)
export HOME="$WORK/home" USERPROFILE="$WORK/home"
LIMIT="${CATALOG_CHECK_TIMEOUT:-300}"
set +e
if command -v timeout > /dev/null; then
    timeout "$LIMIT" "$LAUNCHER" script "$HERE/catalog_qupath_check.groovy" > "$WORK/out.txt" 2>&1
else
    "$LAUNCHER" script "$HERE/catalog_qupath_check.groovy" > "$WORK/out.txt" 2>&1
fi
STATUS=$?
set -e
grep -E '^(PASS|FAIL|QuPath |release installed|CATALOG CHECK)|Exception|ERROR' "$WORK/out.txt" | head -n 120 || true
if ! grep -q '^CATALOG CHECK OK' "$WORK/out.txt"; then
    echo "--- QuPath output (exit $STATUS) ---"; tail -n 60 "$WORK/out.txt"
    exit 1
fi
