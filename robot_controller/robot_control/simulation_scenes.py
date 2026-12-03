"""Session-local station management for the RoboDK simulation controller."""
from __future__ import annotations

import math
import struct
import sys
import time
from collections import Counter
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from . import abb_pick_and_place
from .backends.robodk_sim import RoboDKSimController, _import_robodk
from .config import RobotConfig, SafetyConfig, SceneConfig, load_scene_config
from .models import ErrorCode, RobotControlError
from .scene_registry import SceneRegistry
from .task_executor import TaskExecutor

ROOT = Path(__file__).resolve().parents[2]
STATIONS = ROOT / "robot_controller" / "stations"


def _catalog():
    # robot-chooser is a sibling application in the local stack.
    directory = str(ROOT / "robot-chooser")
    if directory not in sys.path:
        sys.path.insert(0, directory)
    from robot_chooser.core import Chooser
    chooser = Chooser(ROOT)
    return chooser, chooser.load_catalog()


def _align_legacy_demo_frame(controller):
    """Some generated stations kept the UR5e object frame at the station root after shifting the table."""
    frame = controller.RDK.Item("Objects_Frame", controller.rl.ITEM_TYPE_FRAME)
    if not frame.Valid() or frame.Parent() != controller.station:
        return
    objects = controller._station_objects()
    if not objects or {i.item for _, i in objects} != {i.item for i in frame.Childs()}:
        return
    original = load_scene_config(ROOT / "robot_controller/config/scene.example.yaml")
    table = controller._validated_table()
    dx = table.pose_m_rad[0] - original.station_geometry[original.table_geometry].pose_m_rad[0]
    if abs(dx) < 1e-6:
        return
    for oid, _ in objects:
        if oid not in original.objects:
            return
        x, y, z = controller.object_position(oid)
        old = original.targets[original.objects[oid].grasp_target].pose_m_rad
        target = controller.scene.targets[controller.scene.objects[oid].grasp_target].pose_m_rad
        if not old or not target or max(abs(x - old[0]), abs(y - old[1]), abs(z),
                                        abs(x + dx - target[0]), abs(y - target[1])) > 1e-5:
            return
    base = controller.base.PoseAbs()
    frame.setPoseAbs(base * controller.rm.transl(dx * 1000, 0, 0) * base.inv() * frame.PoseAbs())


class SimulationScenes:
    def __init__(self, executor, desktop=None, *, prepare=False):
        self.current = executor
        self.desktop = desktop
        self.prepare = prepare
        self.revision = uuid4().hex
        self.initial_profile = (executor.robot_cfg, executor.safety_cfg, executor.scene.cfg)
        self.path = self._loaded_path(executor.c)

    @staticmethod
    def _loaded_path(controller):
        if isinstance(controller, RoboDKSimController) and controller.connected:
            filename = controller.RDK.getParam("FILE_OPENSTATION")
            if filename:
                return Path(filename).resolve()
        return None

    def desktop_status(self, *, verify_station=False):
        if self.desktop is None:
            return None
        running = self.desktop.listening()
        connected = running and self.current.c.connected
        if connected and verify_station and not self.current.task_active:
            try:
                connected = self.current.c.station.Valid(check_deleted=True) and self.current.c.robot.Valid(check_deleted=True)
            except Exception:
                connected = False
        return {"running": running, "connected": connected}

    def open_desktop(self):
        self.desktop.open()
        old = self.current
        if old.c.connected:
            try:
                if old.c.station.Valid(check_deleted=True) and old.c.robot.Valid(check_deleted=True):
                    return
            except Exception:
                pass  # The OS may have reopened RoboDK with a new API session.
            old.c.disconnect()
        profile, safety, scene = self.initial_profile
        backend = RoboDKSimController(profile, scene, port=old.c.port)
        candidate = TaskExecutor(backend, profile, safety, SceneRegistry(scene), old.detector,
                                 on_event=old.on_event, on_step=old.on_step)
        try:
            for attempt in range(4):
                try:
                    backend.connect(require_simulate=True)
                    break
                # The SDK can report an incomplete reply while a new station is loading.
                except (OSError, struct.error, RobotControlError) as e:
                    if backend.RDK is not None:
                        backend.RDK.Disconnect()
                    backend.disconnect()
                    if attempt == 3 or (isinstance(e, RobotControlError) and
                                        e.code not in (ErrorCode.BACKEND_ERROR, ErrorCode.BACKEND_NOT_CONNECTED)):
                        raise
                    time.sleep(1)
            candidate._require(candidate.policy.check_backend(backend))
            if self.prepare:
                _align_legacy_demo_frame(backend)
                backend.repair_resting_contacts()
            limits = candidate.motion_limits
            backend.apply_motion_limits(limits.tcp_speed_m_s, limits.tcp_accel_m_s2,
                                        limits.joint_speed_rad_s, limits.joint_accel_rad_s2)
            path = self._loaded_path(backend)
        except Exception:
            backend.disconnect()
            raise
        self._publish(candidate, path)

    def close_desktop(self):
        if self.desktop.listening():
            rl, _ = _import_robodk()
            rdk = rl.Robolink(robodk_ip="127.0.0.1", port=self.desktop.port)
            try:
                if rdk.RunMode() != rl.RUNMODE_SIMULATE:
                    raise RobotControlError(ErrorCode.MODE_VIOLATION, "close RoboDK from its window while outside simulation mode")
                previous = rdk.ActiveStation()
                try:
                    for station in rdk.getOpenStations():
                        if rdk.ActiveStation() != station:
                            rdk.setActiveStation(station)
                        self._require_idle_arms(rdk, rl)
                finally:
                    if previous.Valid() and rdk.ActiveStation() != previous:
                        rdk.setActiveStation(previous)
                self.desktop.request_close()
            finally:
                rdk.Disconnect()
        if self.desktop.listening():
            return "Finish closing RoboDK in its window if it prompts you to save."
        self.current.c.disconnect()
        self.path = None
        self.revision = uuid4().hex
        return "RoboDK closed."

    def _publish(self, new, path):
        old = self.current
        new._tasks, new._idem, new._ids = old._tasks, old._idem, old._ids
        self.current = new
        self.path = path
        self.revision = uuid4().hex
        old.c.disconnect()

    def files(self):
        files = {}
        for directory in (STATIONS, ROOT):
            for path in sorted(directory.glob("*.rdk")):
                if path.is_file() and path.resolve().parent == directory:
                    files[path.relative_to(ROOT).as_posix()] = path
        abb = abb_pick_and_place.STATION
        if abb.is_file() and abb.resolve() == abb:
            files[abb.relative_to(ROOT).as_posix()] = abb
        return files

    def listing(self):
        files = self.files()
        desktop = self.desktop_status(verify_station=True)
        active = self.path if desktop is None or desktop["connected"] else None
        return {"ok": True, "revision": self.revision,
                "scenes": [
                    {"id": key, "name": abb_pick_and_place.NAME, "tip": abb_pick_and_place.TIP}
                    if path == abb_pick_and_place.STATION else {"id": key, "name": path.stem}
                    for key, path in files.items()
                ],
                "active": next((key for key, path in files.items() if path == active), None),
                "robot": self.current.robot_cfg.robot_item_name, "desktop": desktop}

    def _guard(self):
        old = self.current.c
        if old.backend_name != "robodk_sim":
            raise RobotControlError(ErrorCode.MODE_VIOLATION, "scene selection requires a RoboDK simulation")
        if self.current.task_active:
            raise RobotControlError(ErrorCode.BUSY, "wait for the current task to finish")
        if self.desktop and not self.desktop_status()["connected"]:
            raise RobotControlError(ErrorCode.BACKEND_NOT_CONNECTED, "open RoboDK before selecting a scene")
        old._station_setup_guard()
        if old.station != old.RDK.ActiveStation():
            raise RobotControlError(ErrorCode.PRECONDITION_FAILED, "activate the connected station in RoboDK first")
        self._require_idle_arms(old.RDK, old.rl)

    @staticmethod
    def _require_idle_arms(rdk, rl):
        for arm in rdk.ItemList(rl.ITEM_TYPE_ROBOT):
            if arm.Busy() or arm.ConnectedState()[0] != rl.ROBOTCOM_DISCONNECTED:
                raise RobotControlError(ErrorCode.BUSY, "a station has a moving or driver-connected robot")

    @contextmanager
    def _open(self, path):
        old = self.current.c
        rdk = old.RDK
        previous = rdk.ActiveStation()
        existing = rdk.getOpenStations()
        station = None
        try:
            station = rdk.AddFile(str(path))
            if not station.Valid() or station in existing:
                raise RobotControlError(ErrorCode.BACKEND_ERROR, "RoboDK could not open a fresh station copy")
            rdk.setActiveStation(station)
            yield station
        finally:
            # Inspection and failed connections only dispose of the copy opened here.
            if self.current.c is old:
                try:
                    if station is not None and station.Valid() and station not in existing:
                        station.Delete()
                finally:
                    rdk.setActiveStation(previous)

    def _profile(self, name, path):
        initial, safety, scene = self.initial_profile
        if path == abb_pick_and_place.STATION:
            if name != abb_pick_and_place.ROBOT:
                raise RobotControlError(ErrorCode.CONFIG_ERROR, "auxiliary mechanism in the ABB station")
            return abb_pick_and_place.profile(safety)
        if name == initial.robot_item_name:
            return initial, safety, scene
        chooser, catalog = _catalog()
        matches = [r for r in catalog.robots if name.casefold() in
                   {r.robodk_item_name.casefold(), r.model.casefold(), f"{r.brand} {r.model}".casefold()}]
        if len(matches) != 1:
            raise RobotControlError(ErrorCode.CONFIG_ERROR, f"no unique MOTIQ profile for {name}")
        report = chooser.evaluate(catalog, chooser.load_hardware(), matches[0].id)
        if report["status"] != "READY" or report["backend"] != "robodk_sim":
            reasons = "; ".join(b["message"] for b in report["blockers"])
            raise RobotControlError(ErrorCode.CONFIG_ERROR, reasons or "RoboDK simulation profile required")
        cfg = report["_generated"]
        return (RobotConfig.model_validate(cfg["robot"]), SafetyConfig.model_validate(cfg["safety"]),
                SceneConfig.model_validate(cfg["scene"]))

    def _connect(self, path, station, arm):
        old = self.current
        source = old.c
        self._require_idle_arms(source.RDK, source.rl)
        name = arm.Name()
        profile, safety, scene = self._profile(name, path)
        configured = (ROOT / "robot_controller" / profile.station_path).resolve() if profile.station_path else None
        demo = path == configured
        cfg = profile.model_copy(update={"station_path": str(path), "station_name": station.Name(),
                                         "robot_item_name": name})
        candidate = RoboDKSimController(cfg, scene, port=source.port)
        candidate.rl, candidate.rm, candidate.RDK = source.rl, source.rm, source.RDK
        candidate.robot = arm
        candidate._station_setup_guard()
        base = arm.Parent()
        if base.Type() != source.rl.ITEM_TYPE_FRAME:
            raise RobotControlError(ErrorCode.CONFIG_ERROR, "the selected robot needs a base reference frame")
        tools = [item for item in arm.Childs() if item.Type() == source.rl.ITEM_TYPE_TOOL]
        if demo:
            tools = [tool for tool in tools if tool.Name() == cfg.tool_frame]
            if base.Name() != cfg.base_frame or len(tools) != 1:
                raise RobotControlError(ErrorCode.CONFIG_ERROR, "the demo base or configured TCP is missing")
            tool = tools[0]
        else:
            # Generic stations use the saved robot pose as home and only their own geometry.
            home = f"MOTIQ saved home ({name})"
            existing_targets = set(source.RDK.ItemList(source.rl.ITEM_TYPE_TARGET, list_names=True))
            if home in existing_targets:
                home = f"{home} {uuid4().hex}"
            scene = SceneConfig(home_target=home, targets={home: {"joints_rad": [math.radians(j) for j in arm.Joints().list()]}},
                                objects={}, destinations={}, patterns={}, motions={"go_home": {"targets": [home]}})
            candidate.scene = scene
            tool = arm.getLink(source.rl.ITEM_TYPE_TOOL)
            if tool not in tools:
                tool = arm.AddTool(arm.PoseTool(), f"MOTIQ station TCP ({name})")
        candidate._bind_robot(arm, tool, base)
        if path == abb_pick_and_place.STATION:
            abb_pick_and_place.prepare(candidate)
        elif demo:
            candidate.ensure_table_collision_pairs()
            _align_legacy_demo_frame(candidate)
            candidate.repair_resting_contacts()
        candidate._add_missing_targets()
        candidate.connected = True
        new = TaskExecutor(candidate, cfg, safety, SceneRegistry(scene), old.detector,
                           on_event=old.on_event, on_step=old.on_step)
        new._require(new.policy.check_backend(candidate))
        limits = new.motion_limits
        candidate.apply_motion_limits(limits.tcp_speed_m_s, limits.tcp_accel_m_s2,
                                      limits.joint_speed_rad_s, limits.joint_accel_rad_s2)
        return new

    def change(self, action, scene_id, name, revision):
        if revision != self.revision:
            raise RobotControlError(ErrorCode.STALE_DATA, "scene selection changed; refresh the scene list")
        self._guard()
        path = self.files().get(scene_id)
        if path is None:
            raise RobotControlError(ErrorCode.UNKNOWN_ID, "unknown station file")
        old = self.current
        if action == "reset" and (path != self.path or name != old.robot_cfg.robot_item_name):
            raise RobotControlError(ErrorCode.STALE_DATA, "reset must target the connected robot and station")
        with self._open(path) as station:
            source = old.c
            arms = source.RDK.ItemList(source.rl.ITEM_TYPE_ROBOT)
            counts = Counter(a.Name() for a in arms)
            if action == "inspect":
                rows = []
                for label, count in counts.items():
                    reason = "robot name is ambiguous in this station" if count > 1 else None
                    try:
                        self._profile(label, path)
                    except RobotControlError as e:
                        reason = e.message
                    rows.append({"name": label, "reason": reason})
                return {"ok": True, "robots": rows, "revision": self.revision}
            if counts[name] != 1:
                raise RobotControlError(ErrorCode.UNKNOWN_ID, "select a uniquely named robot present in this station")
            arm = next(a for a in arms if a.Name() == name)
            new = self._connect(path, station, arm)
            # Preserve task receipts and idempotency across a session-local reconnection.
            old.c.station.Delete()
            self._publish(new, path)
            new.c.RDK.setActiveStation(station)
        return self.listing()
