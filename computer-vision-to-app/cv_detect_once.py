#!/usr/bin/env python3
"""Run YOLO-World on one demonstration and exit.

The teach server starts this process and waits for JSON on stdout. When the
process exits, the operating system frees the model weights.
"""
from __future__ import annotations

import json
import sys

import cv2

from cv_teach import FPS, HANDS, MOVE, WorldDetector, color_blobs, english, install_child_reaper


def _add(tracks: dict, hands: int, index: int, objects) -> int:
    t = index / FPS
    hand = False
    for obj in objects:
        if obj.label.lower() in HANDS:
            hand = True
            continue
        noun, col = english(obj.label, obj.color)
        key = f"{noun}|{col or ''}"
        x, y, w, h = obj.bbox
        seen = tracks.setdefault(key, {"label": noun, "color": col, "seen": []})
        seen["seen"].append([t, x + w / 2, y + h / 2, list(obj.bbox)])
    return hands + int(hand)


def _moved(tracks: dict) -> bool:
    for raw in tracks.values():
        seen = raw.get("seen") or []
        if len(seen) < 2:
            continue
        x0, y0 = seen[0][1], seen[0][2]
        x1, y1 = seen[-1][1], seen[-1][2]
        if ((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5 > MOVE:
            return True
    return False


def _arrived(tracks: dict) -> bool:
    """A flat block that is missing from the opening frames and present at the end was put down.

    Two samples a second can miss the travel of a one-second move, so the block
    only shows up at the place it was put. That is still the demonstration.
    """
    end = 0.0
    for raw in tracks.values():
        seen = raw.get("seen") or []
        if seen:
            end = max(end, float(seen[-1][0]))
    if end <= 0:
        return False
    for raw in tracks.values():
        seen = raw.get("seen") or []
        if len(seen) < 2:
            continue
        if float(seen[0][0]) >= 0.5 and float(seen[-1][0]) >= end - 0.6:
            return True
    return False


def main() -> int:
    install_child_reaper()
    frames = json.loads(sys.stdin.read() or "[]")
    images = [cv2.imread(path) for path in frames]
    color_tracks: dict[str, dict] = {}
    color_hands = 0
    for i, img in enumerate(images):
        if img is None:
            continue
        color_hands = _add(color_tracks, color_hands, i, color_blobs(img))
    if _moved(color_tracks) or _arrived(color_tracks):
        json.dump({"hands": color_hands, "tracks": color_tracks, "detector": "color"}, sys.stdout)
        return 0

    tracks: dict[str, dict] = {}
    hands = 0
    with WorldDetector() as tracker:
        for i, img in enumerate(images):
            if img is None:
                continue
            hands = _add(tracks, hands, i, tracker.process_frame(img))
    json.dump({"hands": hands, "tracks": tracks, "detector": "yolo"}, sys.stdout)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
