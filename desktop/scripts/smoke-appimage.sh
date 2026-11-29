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

# First launch downloads the Python runtime, then starts the stack. Poll instead of
# a fixed sleep so a slow runner is not killed in the last second before "ready".
ready=0
for _ in $(seq 1 60); do
  if grep -Eq 'backend=mock|ready  bridge=' "$LOG"; then
    ready=1
    break
  fi
  if ! kill -0 "$PID" 2>/dev/null; then
    break
  fi
  sleep 1
done

echo "== packaged startup checks =="
if [[ "$ready" -ne 1 ]] || ! grep -En 'backend=mock|ready  bridge=' "$LOG"; then
  echo "AppImage never reported mock backend or a ready bridge" >&2
  tail -80 "$LOG" >&2 || true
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
