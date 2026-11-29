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
PY="${MOTIQ_PYTHON:-$ROOT/computer-vision/.venv/bin/python}"
[[ -x "$PY" ]] || PY=python3
GOAL="$GOAL" "$PY" - <<'PY'
import base64, json, os, pathlib
from PIL import Image
import io

def jpeg(offset=0):
    img = Image.new("RGB", (320, 240), (40, 40, 40))
    for x in range(40 + offset, 90 + offset):
        for y in range(80, 130):
            img.putpixel((x, y), (255, 140, 0))
    for x in range(180, 250):
        for y in range(120, 200):
            img.putpixel((x, y), (0, 90, 200))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=85)
    return base64.b64encode(buf.getvalue()).decode()

pathlib.Path("/tmp/motiq-teach-frames.json").write_text(json.dumps({
    "frames": [jpeg(0), jpeg(40), jpeg(80)],
    "fps": 2,
    "goal": os.environ["GOAL"],
}))
print("ok")
PY

echo "== POST /teach_frames =="
RESP="$(curl -sf -X POST "$TEACH/teach_frames" -H "Content-Type: application/json" --data-binary @/tmp/motiq-teach-frames.json)"
echo "$RESP" | python3 -c "import sys,json; d=json.load(sys.stdin); assert d.get('ok'), d; s=d.get('summary') or ''; print('summary_chars', len(s)); print(s[:280]); assert 'goal' in s.lower() or 'screw' in s.lower() or 'bucket' in s.lower() or 'task' in s.lower()"

echo "== skill draft from demonstration intent =="
cd "$ROOT/groky-app"
GOAL="$GOAL" npx --yes tsx -e '
import { skillFromVoice } from "./src/skills/fromVoice.ts";
const goal = process.env.GOAL || "Put the orange screw in the blue bucket.";
const doc = skillFromVoice({
  id: "vid",
  text: goal,
  calls: [{ name: "arm_pick_and_place", args: { object: "orange screw", destination: "blue bucket" } }],
}, "skill_e2e_video_smoke");
if (!doc) throw new Error("null skill");
console.log(doc.skill.id, doc.steps.map((s) => s.action).join(","));
'

if curl -sf -H "X-Bridge-Key: $KEY" "$BRIDGE/health" >/dev/null 2>&1; then
  echo "== execute on mock bridge =="
  curl -sf -X POST "$BRIDGE/tools/pick_and_place" \
    -H "Content-Type: application/json" \
    -H "X-Bridge-Key: $KEY" \
    -d '{"object":"orange screw","destination":"blue bucket"}' | python3 -m json.tool | head -15
fi

echo "E2E video→skill path OK"
