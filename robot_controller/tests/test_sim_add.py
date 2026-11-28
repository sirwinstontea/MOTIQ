"""A described object becomes a box or cylinder the camera can copy."""
import json

import pytest

from robot_control.sim.describe_object import spec_from_reply
from robot_control.sim.world import ADDED_PATH, STATE_PATH, BulletWorld


def test_grok_reply_becomes_a_primitive():
    spec = spec_from_reply({
        "name": "Red cube", "shape": "box", "size_m": [0.04, 0.04, 0.04],
        "color": "red", "xy_m": [-0.45, 0.40],
    })
    assert spec["shape"] == "box" and spec["rgba"][0] > 0.8
    assert spec_from_reply({"shape": "can", "size_m": [0.05, 0.05, 0.08], "color": "blue", "xy_m": [-0.5, 0]})["shape"] == "box"


def test_added_box_is_published_for_the_camera():
    pytest.importorskip("pybullet")
    previous = ADDED_PATH.read_text(encoding="utf-8") if ADDED_PATH.is_file() else None
    world = BulletWorld(gui=False)
    try:
        rec = world.add_primitive(
            name="Red cube", shape="box", size_m=[0.04, 0.04, 0.04],
            rgba=[0.9, 0.15, 0.12, 1], xy_m=[-0.45, 0.40],
        )
        assert rec["name"].startswith("Red_cube")
        assert rec["name"] in world.bodies
        state = json.loads(STATE_PATH.read_text(encoding="utf-8"))
        published = state["objects"][rec["name"]]
        assert published["shape"] == "box"
        assert published["rgba"][0] > 0.5
        assert published["xyz"][2] == pytest.approx(0.02, abs=0.01)
    finally:
        world.close()
        if previous is None:
            ADDED_PATH.unlink(missing_ok=True)
        else:
            ADDED_PATH.write_text(previous, encoding="utf-8")
