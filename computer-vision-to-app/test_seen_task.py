"""A tracked move names the object and the place. No model weights."""
from types import SimpleNamespace

import teach_server


def token(canonical, objects):
    return SimpleNamespace(canonical=canonical, objects=objects)


def obj(role, color, name):
    return SimpleNamespace(role=role, color=color, name=name)


move = token("move", [obj("target", "orange", "screw"), obj("dest", "blue", "bucket")])
assert teach_server.seen_task([move]) == "Put the orange screw into the blue bucket."
assert teach_server.seen_task([token("unknown", [])]) == ""
assert teach_server.camera_missed_move([move]) is False
assert teach_server.camera_missed_move([token("unknown", [])]) is True
print("seen task ok")
