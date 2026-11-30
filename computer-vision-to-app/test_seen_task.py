"""A tracked move names the object and the place. No model weights."""
from types import SimpleNamespace

import cv_teach
import teach_server


def token(canonical, objects):
    return SimpleNamespace(canonical=canonical, objects=objects)


def obj(role, color, name):
    return SimpleNamespace(role=role, color=color, name=name)


move = token("move", [obj("target", "orange", "screw"), obj("dest", "blue", "bucket")])
assert teach_server.seen_task([move]) == "Put the orange screw into the blue bucket."
mug = [{"id": "red_mug", "name": "Red mug", "aliases": ["mug"]}]
assert teach_server.phrase_for("red", "object", mug) == "Red mug"
assert teach_server.phrase_for("red", "object", mug + [{"name": "Red cup", "aliases": []}]) == "red object"
assert teach_server.phrase_for("orange", "screw", mug) == "orange screw"
assert teach_server.phrase_for("orange", "object", []) == "orange object"
seen = token("move", [obj("target", "red", "object"), obj("dest", "blue", "object")])
original = teach_server.user_object_rows
try:
    teach_server.user_object_rows = lambda: []
    assert teach_server.seen_task([seen]) == "Put the red object into the blue object."
    teach_server.user_object_rows = lambda: mug
    assert teach_server.seen_task([seen]) == "Put the Red mug into the blue object."
    blue_cup = [{"id": "blue_cup", "name": "Blue cup", "role": "pickable"}]
    both = token("move", [obj("target", "blue", "object"), obj("dest", "blue", "object")])
    teach_server.user_object_rows = lambda: blue_cup
    assert teach_server.seen_task([both]) == "Put the Blue cup into the blue object."
finally:
    teach_server.user_object_rows = original
late = cv_teach.Track("object", "red")
late.seen = [(1.0, 0.67, 0.52, (0.6, 0.4, 0.1, 0.1)), (2.0, 0.67, 0.52, (0.6, 0.4, 0.1, 0.1)), (2.5, 0.67, 0.52, (0.6, 0.4, 0.1, 0.1))]
assert late.placed(3.0) is True
assert late.moved() is False
early = cv_teach.Track("object", "blue")
early.seen = [(0.0, 0.84, 0.5, (0.7, 0.3, 0.1, 0.3)), (2.5, 0.84, 0.5, (0.7, 0.3, 0.1, 0.3))]
assert early.placed(3.0) is False
import cv_detect_once
assert cv_detect_once._arrived({
    "object|blue": {"seen": early.seen},
    "object|red": {"seen": late.seen},
}) is True
assert cv_detect_once._moved({
    "object|blue": {"seen": early.seen},
    "object|red": {"seen": late.seen},
}) is False
from vision.planner.schemas import ActionToken, TokenObject, VideoTokens
teach_server.user_object_rows = lambda: [{"id": "red_mug", "name": "Red mug", "role": "pickable"}]
try:
    summary = teach_server.summarize(VideoTokens(
        duration_s=3,
        tokens=[ActionToken(verb="pick and place onto", canonical="move", objects=[
            TokenObject(name="object", color="red", role="target"),
            TokenObject(name="object", color="blue", role="dest"),
        ])],
    ))
finally:
    teach_server.user_object_rows = original
assert summary.startswith("Put the Red mug into the blue object.")
assert "closest of these" not in summary
assert "keeps that name" in summary
class _Boom:
    def chat_json(self, *_a, **_k):
        raise AssertionError("rewrite")
assert teach_server.task_line(
    [token("move", [obj("target", "red", "object"), obj("dest", "blue", "object")])],
    _Boom(),
    summary,
    lambda *_a: None,
) is None
assert teach_server.learning_summary(summary, None) == summary
assert teach_server.learning_summary(summary, "Put the orange screw into the blue bucket.").startswith(
    "The task (Grok's reading of the YOLO report):"
)
assert teach_server.seen_task([token("unknown", [])]) == ""
assert teach_server.camera_missed_move([move]) is False
assert teach_server.camera_missed_move([token("unknown", [])]) is True
print("seen task ok")
