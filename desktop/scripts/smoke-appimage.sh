#!/usr/bin/env bash
# Packaged Linux smoke: launch the AppImage with a fresh HOME/XDG profile and assert
# a few install-grade invariants from the startup log.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
DESKTOP="$ROOT/desktop"
APPIMAGE="${APPIMAGE:-$DESKTOP/dist/MOTIQ-1.0.0.AppImage}"
LOG="${LOG:-/tmp/motiq-appimage-smoke.log}"
RUNDIR="${RUNDIR:-/tmp/motiq-appimage-smoke-home}"

if [[ ! -x "$APPIMAGE" ]]; then
  echo "missing AppImage: $APPIMAGE" >&2
  exit 2
fi

rm -rf "$RUNDIR" "${RUNDIR}.config" "${RUNDIR}.cache"
mkdir -p "$RUNDIR" "${RUNDIR}.config" "${RUNDIR}.cache"

APPIMAGE_EXTRACT_AND_RUN=1 \
HOME="$RUNDIR" \
XDG_CONFIG_HOME="${RUNDIR}.config" \
XDG_CACHE_HOME="${RUNDIR}.cache" \
"$APPIMAGE" --no-sandbox >"$LOG" 2>&1 &
PID=$!

cleanup() {
  pkill -f "$RUNDIR|MOTIQ-1.0.0.AppImage" 2>/dev/null || true
  wait "$PID" 2>/dev/null || true
}
trap cleanup EXIT

# Cold runners download Python, then the stack waits until the bridge is listening.
# Match the ready line only: "--backend mock" is printed when the controller is spawned,
# which is earlier than a bridge that can take a skill.
ready=0
for _ in $(seq 1 180); do
  if grep -Eq 'ready  bridge=http://127\.0\.0\.1:[0-9]+' "$LOG"; then
    ready=1
    break
  fi
  if ! kill -0 "$PID" 2>/dev/null; then
    break
  fi
  sleep 1
done

echo "== packaged startup checks =="
if [[ "$ready" -ne 1 ]] || ! grep -En 'ready  bridge=http://127\.0\.0\.1:[0-9]+' "$LOG"; then
  echo "AppImage never reported a ready bridge" >&2
  grep -E '\[stack\]|Downloading Python|checksum|Error|error:' "$LOG" | tail -40 >&2 || true
  exit 1
fi
if grep -Eq "No module named 'openai'" "$LOG"; then
  echo "unexpected openai import failure" >&2
  exit 1
fi
if grep -Eq 'direction mapping not read|using defaults' "$LOG"; then
  echo "unexpected direction-mapping fallback" >&2
  exit 1
fi
if grep -Eq 'No published versions on GitHub' "$LOG"; then
  echo "unexpected updater no-release noise" >&2
  exit 1
fi

echo "packaged AppImage smoke OK"
