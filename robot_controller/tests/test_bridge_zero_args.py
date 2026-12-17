"""Numeric tool arguments: an explicit 0 is a value, not "missing". Only a missing key or None uses the default."""
import math

import pytest

from test_bridge_push_overview import _make


@pytest.fixture
def arm(tmp_path, monkeypatch):
    mb, b = _make(tmp_path, sim=False)
    monkeypatch.setattr(mb, "TOUCH_OFFSET_FILE", tmp_path / "touch_offset.json")
    (tmp_path / "touch_offset.json").write_text('{"offset_tool_m": [0, 0, 0.1]}')
    b.calls = []
    b.physical.joint = lambda i, label, delta: (b.calls.append(("joint", i, delta)), {"ok": True, "did": "turned"})[1]
    b.physical.touch = lambda *args, **kw: (b.calls.append(("touch", args)), {"ok": True, "did": "touched"})[1]
    b.physical.visit = lambda locate, label, hold_s=2.0, come_back=True: (
        b.calls.append(("visit", hold_s)), {"ok": True, "did": "visited"})[1]
    b._visit_matcher = lambda q: (lambda v: True, "thing")
    b.physical.joints_now_deg = lambda: [0.0] * 6
    return mb, b


# ---- the helper itself
def test_helper_missing_none_zero(arm):
    mb, _ = arm
    assert mb.arg_float({}, "x", 15) == 15.0
    assert mb.arg_float({"x": None}, "x", 15) == 15.0
    assert mb.arg_float({"x": 0}, "x", 15) == 0.0
    assert mb.arg_float({"x": 0.0}, "x", 15) == 0.0
    assert mb.arg_float({"x": "7.5"}, "x", 15) == 7.5
    assert mb.arg_float({"x": -3}, "x", 15) == -3.0


@pytest.mark.parametrize("bad", ["abc", "", [], {}, True, False, float("nan"), float("inf"), -math.inf, "nan", "inf"])
def test_helper_rejects_bad_values(arm, bad):
    mb, _ = arm
    with pytest.raises(mb.Refused, match="x must be a finite number"):
        mb.arg_float({"x": bad}, "x", 15)


def test_helper_many_values_in_a_loop(arm):
    mb, _ = arm
    for i in range(-2000, 2000):
        assert mb.arg_float({"x": i}, "x", 99) == float(i)
        assert mb.arg_float({"x": i / 7}, "x", 99) == i / 7
    for _ in range(2000):
        assert mb.arg_float({}, "x", 99) == 99.0


# ---- the real handlers
def test_rotate_yaw_zero_is_not_fifteen(arm):
    _, b = arm
    b.tool("rotate_yaw", {"angle_deg": 0})     # PhysicalArm.joint then refuses it as below the minimum step
    assert b.calls == [("joint", 5, 0.0)]


def test_rotate_yaw_default_and_value(arm):
    _, b = arm
    b.tool("rotate_yaw", {})
    b.tool("rotate_yaw", {"angle_deg": None})
    b.tool("rotate_yaw", {"angle_deg": -20})
    assert [c[2] for c in b.calls] == [15.0, 15.0, -20.0]


def test_move_joint_zero_delta_is_not_ten(arm):
    _, b = arm
    b.tool("move_joint", {"joint": "wrist_1_joint", "delta_deg": 0})
    assert b.calls == [("joint", 3, 0.0)]
    b.tool("move_joint", {"joint": "wrist_1_joint"})
    assert b.calls[-1][2] == 10.0


def test_touch_zero_force_and_depth_are_refused_not_defaulted(arm):
    mb, b = arm
    with pytest.raises(mb.Refused, match="force_n"):
        b.tool("touch", {"object": "x", "force_n": 0})
    with pytest.raises(mb.Refused, match="max_down_mm"):
        b.tool("touch", {"object": "x", "max_down_mm": 0})
    assert b.calls == []
    b.tool("touch", {"object": "x"})
    assert b.calls[-1][1][-2:] == (mb.TOUCH_MAX_DOWN_MM, mb.TOUCH_FORCE_N)


def test_touch_non_numeric_is_refused(arm):
    mb, b = arm
    for bad in ("abc", [], float("nan"), float("inf"), True):
        with pytest.raises(mb.Refused):
            b.tool("touch", {"object": "x", "force_n": bad})
        with pytest.raises(mb.Refused):
            b.tool("touch", {"object": "x", "max_down_mm": bad})
    assert b.calls == []


def test_visit_hold_zero_is_kept(arm):
    _, b = arm
    b.tool("ur_visit", {"object": "x", "hold_s": 0})
    b.tool("ur_visit", {"object": "x"})
    b.tool("ur_visit", {"object": "x", "hold_s": None})
    assert [c[1] for c in b.calls] == [0.0, 2.0, 2.0]


def test_sim_visit_hold_zero_is_kept(tmp_path):
    mb, b = _make(tmp_path, sim=True)
    seen = []
    b._sim_visit = lambda q, hold_s, come_back: (seen.append(hold_s), {"ok": True})[1]
    b.tool("ur_visit", {"object": "x", "hold_s": 0})
    b.tool("ur_visit", {"object": "x"})
    assert seen == [0.0, 2.0]


def test_shake_cycles_zero_is_clamped_to_one_not_two(tmp_path):
    mb, b = _make(tmp_path, sim=True)
    assert b._shake({"cycles": 0})["cycles"] == 1
    assert b._shake({})["cycles"] == 2
    assert b._shake({"cycles": None})["cycles"] == 2
    assert b._shake({"cycles": 99})["cycles"] == 10
    with pytest.raises(mb.Refused):
        b._shake({"cycles": "many"})


def test_stress_many_calls(arm):
    mb, b = arm
    for i in range(300):
        b.tool("rotate_yaw", {"angle_deg": (i % 90) + 1})
    assert len(b.calls) == 300 and b.calls[-1][2] == 300 % 90 + 0.0
    b.calls.clear()
    for _ in range(300):
        b.tool("rotate_yaw", {"angle_deg": 0})
    assert {c[2] for c in b.calls} == {0.0}
    for _ in range(300):
        with pytest.raises(mb.Refused):
            b.tool("rotate_yaw", {"angle_deg": "x"})
