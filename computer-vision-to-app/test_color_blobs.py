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

print("color blobs ok")
