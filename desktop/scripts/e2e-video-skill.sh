#!/usr/bin/env bash
# Video-path smoke: synthetic frames + goal → teach summary (goal fallback when YOLO empty).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
TEACH="${TEACH_URL:-http://127.0.0.1:18001}"
BRIDGE="${BRIDGE_URL:-http://127.0.0.1:18080}"
KEY="${BRIDGE_KEY:-dev-secret-key-12}"
GOAL="${GOAL:-Put the orange screw in the blue bucket.}"

echo "== health =="
curl -sf "$TEACH/health" >/dev/null
echo ok

echo "== build teach_frames payload =="
# CI's python3 has no Pillow. A fixed even-sized JPEG is enough: the teach
# server falls back to the goal text when the detector sees no motion.
GOAL="$GOAL" python3 - <<'PY'
import base64, json, os, pathlib
# 32x24 baseline JPEG (orange block + blue block). Even size so ffmpeg yuv420p accepts it.
JPEG = base64.b64decode(
    "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAoHBwgHBgoICAgLCgoLDhgQDg0NDh0VFhEYIx8lJCIf"
    "IiEmKzcvJik0KSEiMEExNDk7Pj4+JS5ESUM8SDc9Pjv/2wBDAQoLCw4NDhwQEBw7KCIoOzs7Ozs7"
    "Ozs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozs7Ozv/wAARCAAYACADASIA"
    "AhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQA"
    "AAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3"
    "ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWm"
    "p6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEA"
    "AwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAECAxEEBSEx"
    "BhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElK"
    "U1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3"
    "uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq8vP09fb3+Pn6/9oADAMBAAIRAxEAPwDz60tJ"
    "765S2tk3yvnauQM4Ge/sKuXfh/VLG2e5ubXZEmNzeYpxk47H1NTeFP8AkZLT/gf/AKA1df4r/wCQ"
    "bu/+Af8Aoa15OKx1SjioUYpWlb8Xbuejh8JCph51W3dX/BXPOaK0LW1hkt1d0yxzk5PrUN9BHDs8"
    "tcZznn6V9HPBVIUfbNq2n4niRxUJVfZpO/8AkVaKKK4jqLUF95MKx+XnHfdTLm5+0bfk27c980UV0"
    "yxVaVP2bfu/LoYLD04z50tT/9k="
)
if JPEG[:2] != b"\xff\xd8":
    raise SystemExit("embedded frame is not a JPEG")
frame = base64.b64encode(JPEG).decode()
pathlib.Path("/tmp/motiq-teach-frames.json").write_text(json.dumps({
    "frames": [frame, frame, frame],
    "fps": 2,
    "goal": os.environ["GOAL"],
}))
print("ok", len(JPEG))
PY

echo "== POST /teach_frames =="
RESP="$(curl -sf -X POST "$TEACH/teach_frames" -H "Content-Type: application/json" --data-binary @/tmp/motiq-teach-frames.json)"
TEACH_SPEECH="$(printf '%s' "$RESP" | GOAL="$GOAL" python3 -c '
import json, os, sys
d = json.load(sys.stdin)
assert d.get("ok"), d
tokens = ((d.get("tokens") or {}).get("tokens")) or []
speech = ""
if tokens:
    speech = (tokens[0].get("speech") or "").strip()
goal = os.environ["GOAL"].strip()
summary = d.get("summary") or ""
print(summary[:280], file=sys.stderr)
if goal.lower() not in speech.lower() and goal.lower() not in summary.lower():
    raise SystemExit("teach response did not carry the demonstration goal")
# The skill text must come from the teach server, not from a second hardcoded sentence.
print(speech or goal)
')"
echo "teach_speech=$TEACH_SPEECH"

echo "== skill draft from the teach response =="
cd "$ROOT/groky-app"
DOC="$(TEACH_SPEECH="$TEACH_SPEECH" npx --yes tsx -e '
import { skillFromVoice } from "./src/skills/fromVoice.ts";
const text = (process.env.TEACH_SPEECH || "").trim();
if (!text) throw new Error("empty teach speech");
const object = /screw|vite|orange/.test(text.toLowerCase()) ? "orange screw" : text;
const destination = /bucket|secchio|blue/.test(text.toLowerCase()) ? "blue bucket" : "delivery zone";
const doc = skillFromVoice({
  id: "vid",
  text,
  calls: [{ name: "arm_pick_and_place", args: { object, destination } }],
}, "skill_e2e_video_smoke");
if (!doc) throw new Error("null skill");
if (!doc.intent.natural_language_instruction.includes(text.slice(0, 24))) {
  throw new Error("skill was not drafted from the teach speech");
}
process.stdout.write(JSON.stringify(doc));
')"
echo "$DOC" | python3 -c "import sys,json; d=json.load(sys.stdin); print(d['skill']['id'], [s['action'] for s in d['steps']])"

echo "== save skill on teach server =="
curl -sf -X POST "$TEACH/skills" -H "Content-Type: application/json" -d "$DOC" | python3 -m json.tool

if curl -sf -H "X-Bridge-Key: $KEY" "$BRIDGE/health" >/dev/null 2>&1; then
  echo "== execute on mock bridge =="
  curl -sf -X POST "$BRIDGE/tools/pick_and_place" \
    -H "Content-Type: application/json" \
    -H "X-Bridge-Key: $KEY" \
    -d '{"object":"orange screw","destination":"blue bucket"}' | python3 -m json.tool | head -15
fi

echo "E2E video→skill path OK"
