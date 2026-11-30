"""A tracked move names the object and the place. No model weights."""
from types import SimpleNamespace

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
assert teach_server.seen_task([token("unknown", [])]) == ""
assert teach_server.camera_missed_move([move]) is False
assert teach_server.camera_missed_move([token("unknown", [])]) is True
print("seen task ok")
