#!/usr/bin/env bash
# Voice-path smoke: skillFromVoice → teach store → the saved skill.json runs in simulation.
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

echo "== run the saved skill in simulation =="
BRIDGE="$BRIDGE" KEY="$KEY" TEACH="$TEACH" npx --yes tsx -e '
import { runSkill } from "./src/skills/runner.ts";
const bridge = process.env.BRIDGE || "";
const key = process.env.KEY || "";
const teach = process.env.TEACH || "";
const session = process.env.MOTIQ_SESSION || "";
(globalThis as { window?: unknown }).window = {
  __MOTIQ_DESKTOP__: {
    MOTIQ_DESKTOP: "1",
    MOTIQ_BACKEND: "mock",
    EXPO_PUBLIC_ARM_URL: bridge,
    EXPO_PUBLIC_BRIDGE_KEY: key,
  },
};
async function main() {
  const headers: Record<string, string> = {};
  if (session) headers["X-Motiq-Session"] = session;
  const listed = await fetch(teach + "/skills", { headers });
  const body = await listed.json();
  const doc = (body.skills || []).find((s: { skill?: { id?: string } }) => s.skill?.id === "skill_e2e_voice_smoke");
  if (!doc) throw new Error("saved skill was not on the teach server");
  const actions = doc.steps.map((s: { action: string }) => s.action).join(",");
  if (actions !== "DETECT,PICK,PLACE") throw new Error(actions);
  const out = await runSkill(doc, { cancelled: false }, { progress() {}, result() {} }, "real");
  const notes = out.results.map((r) => r.note || r.error || "").join(" | ");
  if (!out.ok) throw new Error(out.error || notes || "voice skill did not run");
  if (!/picked up the orange screw/i.test(notes) || !/placed it at blue bucket/i.test(notes)) {
    throw new Error("skill did not move the screw: " + notes);
  }
  console.log("voice skill ran", out.state, notes);
}
main();
'

echo "E2E voice→skill→sim OK"
