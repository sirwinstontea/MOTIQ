"""A color the demo map does not own stays an object. It is not renamed to the screw."""
import numpy as np

from vision.eyes.tracking.tracker import ObjectTracker


def _frame(bgr: tuple[int, int, int]) -> np.ndarray:
    frame = np.full((240, 320, 3), 230, np.uint8)
    frame[80:160, 40:120] = bgr
    return frame


def test_red_blob_is_not_the_screw():
    tracker = ObjectTracker(use_mock=True, color_labels={"arancione": "vite_arancione", "blu": "secchio_blu"})
    seen = tracker.process_frame(_frame((0, 0, 220)))
    assert [(item.label, item.color) for item in seen] == [("object", "rosso")]


def test_orange_blob_stays_the_screw():
    tracker = ObjectTracker(use_mock=True, color_labels={"arancione": "vite_arancione", "blu": "secchio_blu"})
    labels = [item[0] for item in tracker._detect_mock(_frame((0, 140, 255)))]
    assert labels == ["vite_arancione"]
