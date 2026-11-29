#!/usr/bin/env bash
# Launch the packaged Linux AppImage with a fresh profile, then run the existing
# voice/video E2E smokes against the AppImage's own bridge + teach services.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
DESKTOP="$ROOT/desktop"
APPIMAGE="${APPIMAGE:-$DESKTOP/dist/MOTIQ-1.0.0.AppImage}"
LOG="${LOG:-/tmp/motiq-appimage-e2e.log}"
RUNDIR="${RUNDIR:-/tmp/motiq-appimage-e2e-home}"
BRIDGE_KEY="${BRIDGE_KEY:-}"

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

for _ in $(seq 1 180); do
  grep -Eq 'ready  bridge=http://127\.0\.0\.1:[0-9]+' "$LOG" && break
  if ! kill -0 "$PID" 2>/dev/null; then
    break
  fi
  sleep 1
done

READY_LINE="$(grep -E 'ready  bridge=http://127\.0\.0\.1:[0-9]+' "$LOG" | tail -1 || true)"
if [[ -z "$READY_LINE" ]]; then
  echo "AppImage stack never reported ready" >&2
  grep -E '\[stack\]|Downloading Python|checksum|Error|error:' "$LOG" | tail -40 >&2 || true
  exit 1
fi

BRIDGE_PORT="$(printf '%s' "$READY_LINE" | sed -E 's/.*bridge=http:\/\/127\.0\.0\.1:([0-9]+).*/\1/')"
TEACH_PORT="$(printf '%s' "$READY_LINE" | sed -E 's/.* teach=:([0-9]+) .*/\1/')"
if [[ -z "$BRIDGE_PORT" || -z "$TEACH_PORT" ]]; then
  echo "Could not parse bridge/teach ports from: $READY_LINE" >&2
  exit 1
fi

KEY_FILE="$(find "${RUNDIR}.config" -path '*motiq-config.json' | head -1 || true)"
if [[ -n "$KEY_FILE" && -f "$KEY_FILE" ]]; then
  DISCOVERED_KEY="$(python3 - <<'PY' "$KEY_FILE"
import json, sys
data = json.load(open(sys.argv[1]))
print(data.get("bridgeKey", ""))
PY
)"
  if [[ -n "$DISCOVERED_KEY" ]]; then
    BRIDGE_KEY="$DISCOVERED_KEY"
  fi
  MOTIQ_SESSION="$(python3 - <<'PY' "$KEY_FILE"
import json, sys
print(json.load(open(sys.argv[1])).get("sessionToken", ""))
PY
)"
fi
if [[ -z "$BRIDGE_KEY" ]]; then
  echo "Could not discover bridgeKey from fresh profile" >&2
  exit 1
fi
if [[ -z "${MOTIQ_SESSION:-}" ]]; then
  echo "Could not discover sessionToken from fresh profile" >&2
  exit 1
fi

echo "== packaged E2E endpoints =="
echo "bridge=http://127.0.0.1:${BRIDGE_PORT}"
echo "teach=http://127.0.0.1:${TEACH_PORT}"

# "ready" can land a moment before HTTP accepts. Retry instead of failing the first probe.
health_ok=0
for _ in $(seq 1 30); do
  if curl -sf -H "X-Bridge-Key: $BRIDGE_KEY" "http://127.0.0.1:${BRIDGE_PORT}/health" >/dev/null \
    && curl -sf "http://127.0.0.1:${TEACH_PORT}/health" >/dev/null; then
    health_ok=1
    break
  fi
  sleep 1
done
if [[ "$health_ok" -ne 1 ]]; then
  echo "bridge or teach health never succeeded" >&2
  tail -40 "$LOG" >&2 || true
  exit 1
fi

BRIDGE_URL="http://127.0.0.1:${BRIDGE_PORT}" \
TEACH_URL="http://127.0.0.1:${TEACH_PORT}" \
BRIDGE_KEY="$BRIDGE_KEY" \
MOTIQ_SESSION="$MOTIQ_SESSION" \
bash "$DESKTOP/scripts/e2e-voice-skill.sh"

BRIDGE_URL="http://127.0.0.1:${BRIDGE_PORT}" \
TEACH_URL="http://127.0.0.1:${TEACH_PORT}" \
BRIDGE_KEY="$BRIDGE_KEY" \
MOTIQ_SESSION="$MOTIQ_SESSION" \
bash "$DESKTOP/scripts/e2e-video-skill.sh"

echo "packaged AppImage voice/video E2E OK"
