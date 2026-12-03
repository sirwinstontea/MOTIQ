import os
import socket
from contextlib import contextmanager
from threading import Event

import pytest
from fastapi.testclient import TestClient

from robot_control import abb_pick_and_place
from robot_control.api.app import create_app
from robot_control.backends.robodk_sim import RoboDKSimController
from robot_control.config import load_scene_config
from robot_control.scene_registry import SceneRegistry
from robot_control.simulation_scenes import ROOT, STATIONS, SimulationScenes
from robot_control.task_executor import TaskExecutor


def test_scene_selector_requires_robodk(make_executor):
    with TestClient(create_app(make_executor())) as client:
        assert client.get("/simulation/scenes").status_code == 409
        response = client.post("/simulation/scenes/reset", json={"revision": "old", "scene": "demo.rdk"})
        assert response.status_code == 403


def test_station_change_excludes_other_commands(make_executor, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor

    ex = make_executor()
    ex.c.backend_name = "robodk_sim"
    entered, finish = Event(), Event()

    def inspect(*args):
        entered.set()
        assert finish.wait(5)
        return {"robots": []}

    monkeypatch.setattr(SimulationScenes, "change", inspect)
    with TestClient(create_app(ex), client=("127.0.0.1", 50000)) as client, ThreadPoolExecutor() as pool:
        body = {"scene": "demo.rdk", "revision": "current"}
        request = pool.submit(client.post, "/simulation/scenes/inspect", json=body)
        try:
            assert entered.wait(5)
            assert client.get("/health").json()["scene_changing"]
            assert client.post("/tasks", json={}).status_code == 409
            assert client.post("/simulation/scenes/reset", json=body).status_code == 409
        finally:
            finish.set()
        assert request.result().status_code == 200
        assert client.get("/robot/state").status_code == 200


def test_desktop_controls_remain_available_without_robodk(make_executor, monkeypatch):
    from types import SimpleNamespace

    ex = make_executor()
    ex.c.backend_name = "robodk_sim"
    ex.c.connected = False
    desktop = SimpleNamespace(listening=lambda: ex.c.connected)
    stations = SimulationScenes(ex, desktop)

    def open_desktop():
        ex.c.connected = True

    monkeypatch.setattr(stations, "open_desktop", open_desktop)
    with TestClient(create_app(ex, stations=stations), client=("127.0.0.1", 50000)) as client:
        assert client.get("/health").json()["robodk_desktop"] == {"running": False, "connected": False}
        assert client.get("/simulation/scenes").json()["desktop"]["running"] is False
        ex._active = "running"
        assert client.post("/simulation/desktop/open").status_code == 409
        ex._active = None
        response = client.post("/simulation/desktop/open")
        assert response.status_code == 200
        assert client.get("/health").json()["robodk_desktop"]["connected"] is True
        ex.c.connected = False  # Simulate closing the simulator outside MOTIQ.
        assert client.post("/simulation/desktop/close").json()["message"] == "RoboDK closed."
        assert client.get("/simulation/scenes").json()["scenes"]


@pytest.mark.integration
def test_scene_switch_and_reset_via_bridge(robot_cfg, safety_cfg, monkeypatch):
    """Run on a disposable RoboDK instance using MOTIQ_SCENE_TEST_PORT."""
    port = os.getenv("MOTIQ_SCENE_TEST_PORT")
    if not port or int(port) == 20500:
        pytest.skip("set MOTIQ_SCENE_TEST_PORT to a dedicated test simulator port")
    from robodk import robolink as rl
    from robodk.robomath import transl
    # Prevent Robolink from launching another simulator when the test port is offline.
    with socket.create_connection(("127.0.0.1", int(port)), timeout=1):
        pass
    monkeypatch.syspath_prepend(str(ROOT / "bridge"))
    import motiq_bridge as mb

    demo = STATIONS / "UR5e_demo.rdk"
    if not demo.is_file():
        pytest.skip("build the UR5e demo station first")
    rdk = rl.Robolink(port=int(port))
    sentinel = rdk.AddStation("Scene selector test - unrelated station")
    rdk.AddFrame("Unrelated frame", sentinel)  # RoboDK closes an empty untitled tab on file open.
    multi = ROOT / "two_arms_test.rdk"
    original_open = SimulationScenes._open

    @contextmanager
    def open_test_cell(manager, path):
        # Compose the two-arm fixture in memory. Loading the other stations exercises file I/O.
        with original_open(manager, ROOT / "UR3e.rdk" if path == multi else path) as station:
            if path == multi:
                base = rdk.AddFrame("Second arm base", station)
                base.setPose(transl(2000, 0, 0))
                arm = rdk.AddFile(str(STATIONS / "xArm5.robot"), base)
                arm.setName("xArm5")
            yield station

    monkeypatch.setattr(SimulationScenes, "_open", open_test_cell)
    files = SimulationScenes.files
    monkeypatch.setattr(SimulationScenes, "files", lambda self: {**files(self), multi.name: multi})
    rdk.AddFile(str(demo))
    cfg = robot_cfg.model_copy(update={"backend": "robodk_sim", "station_path": str(demo)})
    scene = load_scene_config(ROOT / "robot_controller/config/scene.example.yaml")
    backend = RoboDKSimController(cfg, scene, port=int(port))
    ex = TaskExecutor(backend, cfg, safety_cfg, SceneRegistry(scene))
    ex.start()

    bridge = object.__new__(mb.Bridge)
    bridge.controller, bridge.controller_backend = "", "robodk_sim"
    bridge.scene_revision, bridge.seen = None, {}
    bridge.physical = mb.NullPhysicalArm(sim=True)
    bridge.active_task, bridge.ursim, bridge.task_timeout_s = None, None, 45
    with TestClient(create_app(ex), client=("127.0.0.1", 50000)) as controller, TestClient(mb.create_app(bridge, "scene-test")) as app:
        bridge.http = controller
        headers = {"X-Bridge-Key": "scene-test"}
        route = "/simulation/scenes"
        assert app.get(route).status_code == 401
        listing = app.get(route, headers=headers).json()
        demo_id = listing["active"]

        def action(op, **body):
            return app.post(f"{route}/{op}", headers=headers, json={"revision": listing["revision"], **body})

        assert action("connect", scene="../other.rdk", robot="UR5e").status_code == 404
        assert action("connect", scene="UR3e.rdk", robot="absent").status_code == 404
        assert rdk.ActiveStation() == backend.station
        ex._active = "running"
        try:
            assert action("reset", scene=demo_id, robot="UR5e").status_code == 409
        finally:
            ex._active = None
        for item in listing["scenes"]:
            previous = rdk.ActiveStation()
            inspection = action("inspect", scene=item["id"])
            assert inspection.is_success, (item, inspection.text)
            assert rdk.ActiveStation() == previous
            choices = inspection.json()["robots"]
            abb_station = item["name"] == abb_pick_and_place.NAME
            if abb_station:
                assert {r["name"] for r in choices if not r["reason"]} == {abb_pick_and_place.ROBOT}
            if item["id"] == multi.name:
                assert {r["name"] for r in choices if not r["reason"]} == {"UR3e", "xArm5"}
            for arm in (row["name"] for row in choices if not row["reason"]):
                result = action("connect", scene=item["id"], robot=arm)
                assert result.is_success, result.text
                assert result.json()["robot"] == arm
                state = controller.get("/robot/state").json()
                assert state["connected"]
                assert len(state["joints"]["values"]) == len(rdk.Item(arm, rl.ITEM_TYPE_ROBOT).Joints().list())
                assert sentinel in rdk.getOpenStations()
                assert action("reset", scene=item["id"], robot=arm).status_code >= 400  # previous revision
                listing = result.json()
                if abb_station:
                    assert state["capabilities"]["path_check"] == "collision"
                    assert state["capabilities"]["gripper"] == "mechanism"
                    assert rdk.Collisions() == 0
                    expected_colors = [
                        [34, 197, 94], [250, 204, 21], [239, 68, 68], [59, 130, 246],
                    ]
                    tube_colors = {
                        f"{prefix}-{slot}": [channel / 255 for channel in expected_colors[(slot - 1) % 4]] + [1.0]
                        for prefix in ("TubeType1", "Tube2")
                        for slot in range(1, 13)
                    }
                    for tube, color in tube_colors.items():
                        assert rdk.Item(tube, rl.ITEM_TYPE_OBJECT).Color() == pytest.approx(color)
                    main = rdk.Item("Main", rl.ITEM_TYPE_PROGRAM)
                    assert [main.Instruction(i)[0] for i in range(main.InstructionCount())] == [
                        "Reset", *(f"Tube{i}" for i in range(1, 13)),
                    ]
                    for tool, args in (
                        ("home", {}),
                        ("move_joint", {"joint_index": 1, "delta_deg": 5}),
                    ):
                        move = app.post(f"/tools/{tool}", json=args, headers=headers)
                        assert move.is_success, move.text
                    tcp = controller.get("/robot/state").json()["tcp_pose"]
                    move = app.post("/tools/move_right", json={"distance_m": 0.01}, headers=headers)
                    assert move.is_success, move.text
                    after = controller.get("/robot/state").json()["tcp_pose"]
                    assert after["y"] == pytest.approx(tcp["y"] - 0.01, abs=0.001)
                    rdk.Item("Tube2-8", rl.ITEM_TYPE_OBJECT).setColor([0, 0, 0, 1])
                    reset = action("reset", scene=item["id"], robot=arm)
                    assert reset.is_success, reset.text
                    assert controller.get("/robot/state").json()["joints"] == state["joints"]
                    for tube, color in tube_colors.items():
                        assert rdk.Item(tube, rl.ITEM_TYPE_OBJECT).Color() == pytest.approx(color)
                    listing = reset.json()
                    def read_scene():
                        response = app.post("/tools/scene", headers=headers)
                        assert response.is_success, response.text
                        return response.json()
                    inventory = read_scene()
                    assert inventory["objects"]["tube1_03"]["color"] == "red"
                    assert inventory["objects"]["tube2_02"]["color"] == "yellow"
                    assert inventory["camera_verified"] is False
                    assert inventory["abb_assembly"]["stage"] == "empty"
                    opening = app.post("/tools/open_gripper", json={}, headers=headers)
                    assert opening.is_success, opening.text
                    assert rdk.Item("Gripper", rl.ITEM_TYPE_ROBOT).Joints().list() == pytest.approx([-40])
                    invalid = app.post("/tools/abb_assembly", headers=headers, json={"step": "add_o_ring"})
                    assert invalid.status_code == 409, invalid.text
                    assert controller.get("/health").json()["executor_state"] == "COMPLETED"
                    for params, stage in (
                        ({"step": "place_first_tube", "slot": 3}, "first_tube_on_plate"),
                        ({"step": "add_o_ring"}, "o_ring_on_first_tube"),
                        ({"step": "add_second_tube", "slot": 2}, "assembly_in_gripper"),
                        ({"step": "place_finished_assembly", "hole": 4}, "empty"),
                    ):
                        move = app.post("/tools/abb_assembly", headers=headers, json=params)
                        assert move.is_success, move.text
                        assert read_scene()["abb_assembly"]["stage"] == stage
                    inventory = read_scene()
                    assert inventory["destinations"]["hole_4"]["occupied"]
                    assert {key for key, part in inventory["objects"].items() if part["location"] == "hole_4"} == {
                        "tube1_03", "tube2_02", "ring_12",
                    }
                    reset = action("reset", scene=item["id"], robot=arm)
                    assert reset.is_success, reset.text
                    listing = reset.json()
                    assert read_scene()["objects"]["tube1_03"]["available"]
                    assert not read_scene()["destinations"]["hole_4"]["occupied"]
        result = action("connect", scene=demo_id, robot="UR5e")
        assert result.is_success, result.text
        listing = result.json()
        bucket = rdk.Item("Blue_Bucket_01", rl.ITEM_TYPE_OBJECT)
        initial = bucket.PoseAbs()
        changed = initial.copy()
        x, y, z = initial.Pos()
        changed.setPos([x, y + 20, z])
        bucket.setPoseAbs(changed)
        reset = action("reset", scene=demo_id, robot="UR5e")
        assert reset.is_success, reset.text
        assert rdk.Item("Blue_Bucket_01", rl.ITEM_TYPE_OBJECT).PoseAbs().Pos() == pytest.approx(initial.Pos())
        assert rdk.Collisions() == 0
        assert bridge.scene["objects"] == scene.model_dump(mode="json")["objects"]
        assert controller.get("/health").json()["executor_state"] == "IDLE"
        tcp = controller.get("/robot/state").json()["tcp_pose"]
        move = app.post("/tools/move_right", json={"distance_m": 0.1}, headers=headers)
        assert move.is_success, move.text
        after = controller.get("/robot/state").json()["tcp_pose"]
        displacement = sum((after[axis] - tcp[axis]) ** 2 for axis in ("x", "y", "z")) ** 0.5
        assert displacement == pytest.approx(0.1, abs=0.001)
    sentinel.Delete()
    rdk.Disconnect()
