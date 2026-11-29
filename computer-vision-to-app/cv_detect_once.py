#!/usr/bin/env python3
"""Run YOLO-World on one demonstration and exit.

The teach server starts this process and waits for JSON on stdout. When the
process exits, the operating system frees the model weights.
"""
from __future__ import annotations

import json
import sys

import cv2

from cv_teach import FPS, HANDS, WorldDetector, english


def main() -> int:
    frames = json.loads(sys.stdin.read() or "[]")
    tracks: dict[str, dict] = {}
    hands = 0
    with WorldDetector() as tracker:
        for i, path in enumerate(frames):
            img = cv2.imread(path)
            if img is None:
                continue
            t = i / FPS
            hand = False
            for obj in tracker.process_frame(img):
                if obj.label.lower() in HANDS:
                    hand = True
                    continue
                noun, col = english(obj.label, obj.color)
                key = f"{noun}|{col or ''}"
                x, y, w, h = obj.bbox
                seen = tracks.setdefault(key, {"label": noun, "color": col, "seen": []})
                seen["seen"].append([t, x + w / 2, y + h / 2, list(obj.bbox)])
            hands += int(hand)
    json.dump({"hands": hands, "tracks": tracks}, sys.stdout)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
