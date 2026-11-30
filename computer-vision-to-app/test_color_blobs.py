"""A flat block is a colored object. A varied hue is left for the vision model."""
from __future__ import annotations

import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cv_teach import color_blobs  # noqa: E402


def solid(color_bgr: tuple[int, int, int]) -> np.ndarray:
    img = np.full((240, 320, 3), 230, np.uint8)
    img[80:160, 40:120] = color_bgr
    return img


orange = color_blobs(solid((0, 140, 255)))
assert len(orange) == 1, orange
assert orange[0].label == "object"
assert orange[0].color == "orange"
assert "vite" not in orange[0].label and "screw" not in orange[0].label

blue = color_blobs(solid((255, 0, 0)))
assert len(blue) == 1 and blue[0].color == "blue"
assert "secchio" not in blue[0].label and "bucket" not in blue[0].label

varied = np.full((240, 320, 3), 230, np.uint8)
rng = np.random.default_rng(0)
varied[40:200, 40:280] = rng.integers(0, 255, size=(160, 240, 3), dtype=np.uint8)
assert color_blobs(varied) == [], "a mixed-hue patch must stay with the vision model"

marked = solid((0, 140, 255))
marked[100:112, 55:105] = (20, 20, 20)
assert color_blobs(marked) == [], "a marked object must stay with the vision model"

ok, encoded = cv2.imencode(".jpg", solid((0, 140, 255)), [int(cv2.IMWRITE_JPEG_QUALITY), 80])
assert ok
jpeg = cv2.imdecode(encoded, cv2.IMREAD_COLOR)
assert len(color_blobs(jpeg)) == 1, "a flat preview survives JPEG"

camera = solid((0, 140, 255)).astype(np.int16)
gray = np.all(solid((0, 140, 255)) == 230, axis=2)
shake = np.random.default_rng(1).integers(-18, 19, size=camera.shape)
camera[gray] = np.clip(camera[gray] + shake[gray], 0, 255)
assert color_blobs(camera.astype(np.uint8)) == [], "a camera background must stay with the vision model"

close = np.full((240, 320, 3), (0, 140, 255), np.uint8)
close[:8, :] = 230
assert color_blobs(close) == [], "a close-up of a smooth object must stay with the vision model"

import os
import signal
import subprocess
import time

marker = Path("/tmp/motiq-reaper-child")
helper = subprocess.Popen(
    [sys.executable, "-c",
     "import os, subprocess, sys, time\n"
     "from pathlib import Path\n"
     "sys.path.insert(0, sys.argv[2])\n"
     "sys.path.insert(0, sys.argv[1])\n"
     "from cv_teach import install_child_reaper\n"
     "install_child_reaper()\n"
     "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
     "Path(sys.argv[3]).write_text(str(child.pid))\n"
     "time.sleep(60)\n",
     str(Path(__file__).resolve().parent),
     str(Path(__file__).resolve().parents[1] / "computer-vision"),
     str(marker)],
)
for _ in range(50):
    if marker.is_file():
        break
    time.sleep(0.05)
spawned = int(marker.read_text()) if marker.is_file() else 0
helper.send_signal(signal.SIGTERM)
helper.wait(timeout=5)
deadline = time.time() + 3
while spawned and os.path.exists(f"/proc/{spawned}") and time.time() < deadline:
    time.sleep(0.05)
stayed = bool(spawned) and os.path.exists(f"/proc/{spawned}")
if stayed:
    try:
        os.kill(spawned, signal.SIGKILL)
    except OSError:
        pass
marker.unlink(missing_ok=True)
assert spawned, "the reaper did not report a worker"
assert not stayed, "a vision worker stayed up after the detector was stopped"

print("color blobs ok")
