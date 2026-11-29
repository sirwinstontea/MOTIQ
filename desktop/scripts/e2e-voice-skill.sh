#!/usr/bin/env bash
# Voice-path smoke: skillFromVoice → teach store → mock pick_and_place.
# Assumes stack is up (BACKEND=mock, SIM bridge). Defaults match start_stack ports.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
BRIDGE="${BRIDGE_URL:-http://127.0.0.1:18080}"
TEACH="${TEACH_URL:-http://127.0.0.1:18001}"
KEY="${BRIDGE_KEY:-dev-secret-key-12}"
SESSION_ARGS=()
if [[ -n "${MOTIQ_SESSION:-}" ]]; then
  SESSION_ARGS=(-H "X-Motiq-Session: $MOTIQ_SESSION")
fi

echo "== health =="
curl -sf -H "X-Bridge-Key: $KEY" "$BRIDGE/health" >/dev/null
curl -sf "$TEACH/health" >/dev/null
echo ok

echo "== voice → skill.json =="
cd "$ROOT/groky-app"
DOC="$(npx --yes tsx -e '
import { skillFromVoice } from "./src/skills/fromVoice.ts";
const doc = skillFromVoice({
  id: "e2e",
  text: "Put the orange screw in the blue bucket.",
  calls: [{ name: "arm_pick_and_place", args: { object: "orange screw", destination: "blue bucket" } }],
}, "skill_e2e_voice_smoke");
if (!doc) throw new Error("skillFromVoice returned null");
process.stdout.write(JSON.stringify(doc));
')"
echo "$DOC" | python3 -c "import sys,json; d=json.load(sys.stdin); print(d['skill']['id'], [s['action'] for s in d['steps']])"

echo "== save skill on teach server =="
curl -sf "${SESSION_ARGS[@]}" -X POST "$TEACH/skills" -H "Content-Type: application/json" -d "$DOC" | python3 -m json.tool

echo "== execute pick_and_place (mock sim) =="
curl -sf -X POST "$BRIDGE/tools/pick_and_place" \
  -H "Content-Type: application/json" \
  -H "X-Bridge-Key: $KEY" \
  -d '{"object":"orange screw","destination":"blue bucket"}' | python3 -m json.tool

echo "E2E voice→skill→sim OK"
