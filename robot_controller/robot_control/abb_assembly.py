"""Manipulation of the named parts in the ABB RoboDK library station."""
from contextlib import contextmanager
import math
import time

from .controller import MotionContext
from .models import ErrorCode, RobotControlError


COLORS = {
    "green": (34, 197, 94), "yellow": (250, 204, 21),
    "red": (239, 68, 68), "blue": (59, 130, 246),
}
STAGES = {
    "place_first_tube": "empty",
    "add_o_ring": "first_tube_on_plate",
    "add_second_tube": "o_ring_on_first_tube",
    "place_finished_assembly": "assembly_in_gripper",
}


class AbbAssembly:
    def __init__(self, controller, gripper, table):
        self.c = controller
        self.rdk, self.rl = controller.RDK, controller.rl
        self.gripper = gripper
        self.table = table
        self.plate = self._item("Assembly_Ref", self.rl.ITEM_TYPE_FRAME)
        self.dispenser = self._item("O-RingDistributor_Mech", self.rl.ITEM_TYPE_ROBOT)
        self.ring_frame = self._item("O-Ring_Frame", self.rl.ITEM_TYPE_FRAME)
        self.holes = {i: self._item(f"Tube_Finish_Ref{i}", self.rl.ITEM_TYPE_FRAME) for i in range(1, 13)}
        self.parts = {}
        self.sources = {}
        for i in range(1, 13):
            for kind, prefix in (("tube1", "TubeType1"), ("tube2", "Tube2"), ("ring", "O-ring")):
                key = (kind, i)
                self.parts[key] = self._item(f"{prefix}-{i}" if kind != "ring" else f"{prefix}{i}",
                                             self.rl.ITEM_TYPE_OBJECT)
                self.sources[key] = (
                    self.ring_frame if kind == "ring"
                    else self._item(f"TubeType{kind[-1]}-{i}", self.rl.ITEM_TYPE_FRAME)
                )
        self.source_poses = {key: obj.Pose() for key, obj in self.parts.items()
                             if obj.Parent() == self.sources[key]}
        self.part_table_pairs = [(obj, table, 0, 0) for obj in self.parts.values()]
        before = self.c._pair_keys(self.c._collision_pairs())
        self.c._write_collision_pairs(self.rl.COLLISION_ON, self.part_table_pairs)
        self.c._verify_collision_map(before | self.c._pair_keys(self.part_table_pairs))
        self._update_grip_state()

    def _item(self, name, kind):
        item = self.rdk.Item(name, kind)
        if not item.Valid() or item.Name() != name:
            raise RobotControlError(ErrorCode.CONFIG_ERROR, f"ABB assembly item '{name}' is missing")
        return item

    def _target(self, name):
        return self._item(name, self.rl.ITEM_TYPE_TARGET)

    def _locations(self):
        return {key: part.Parent() for key, part in self.parts.items()}

    def _stage(self, parents):
        plate = sorted(kind for (kind, slot), parent in parents.items() if parent == self.plate)
        held = sorted(kind for (kind, slot), parent in parents.items() if parent == self.c.tool)
        if held:
            return "assembly_in_gripper" if not plate and held == ["ring", "tube1", "tube2"] else "interrupted"
        return {(): "empty", ("tube1",): "first_tube_on_plate",
                ("ring", "tube1"): "o_ring_on_first_tube"}.get(tuple(plate), "interrupted")

    def _color(self, part):
        rgba = part.Color()
        return next((name for name, rgb in COLORS.items()
                     if all(abs(a - b / 255) < 0.01 for a, b in zip(rgba[:3], rgb))), "unknown")

    def snapshot(self):
        self._active_station()
        parents = self._locations()
        frame = self.c.base.PoseAbs().inv()
        objects = {}
        for key, part in self.parts.items():
            kind, slot = key
            parent = parents[key]
            location = "source" if parent == self.sources[key] else "assembly_plate" if parent == self.plate else (
                "gripper" if parent == self.c.tool else next(
                    (f"hole_{i}" for i, hole in self.holes.items() if parent == hole), "other"))
            color = self._color(part) if kind != "ring" else None
            label = f"{color} type-{kind[-1]} tube in slot {slot}" if color else f"O-ring {slot}"
            objects[f"{kind}_{slot:02}"] = {
                "label": label, "part": kind, "color": color, "slot": slot,
                "location": location, "available": location == "source" and key in self.source_poses and bool(part.Visible()),
                "position_m": [x / 1000 for x in (frame * part.PoseAbs()).Pos()],
            }
        holes = {f"hole_{i}": {"label": f"finished board hole {i}", "occupied": hole in parents.values()}
                 for i, hole in self.holes.items()}
        stage = self._stage(parents)
        return {"objects": objects, "destinations": {"assembly_plate": {
                    "label": "assembly plate", "occupied": stage != "empty"}, **holes},
                "abb_assembly": {"stage": stage, "steps": list(STAGES)},
                "position_source": "robodk_station_geometry"}

    def _active_station(self):
        self.c._require()
        if self.rdk.ActiveStation() != self.c.station or self.rdk.RunMode() != self.rl.RUNMODE_SIMULATE:
            raise RobotControlError(ErrorCode.MODE_VIOLATION, "activate the ABB station in RoboDK simulation mode")

    def _guard(self):
        self._active_station()
        for robot in (self.c.robot, self.gripper, self.dispenser):
            if robot.ConnectedState()[0] != self.rl.ROBOTCOM_DISCONNECTED:
                raise RobotControlError(ErrorCode.MODE_VIOLATION, "ABB assembly requires disconnected robot drivers")
            if robot.Busy():
                raise RobotControlError(ErrorCode.BUSY, f"wait for the simulated {robot.Name()} to stop")
        if not self.c._pair_keys(self.part_table_pairs) <= self.c._pair_keys(self.c._collision_pairs()):
            raise RobotControlError(ErrorCode.CONFIG_ERROR, "the ABB part-to-table collision map has changed")

    def _ring_stack(self, parents):
        return sorted((part for key, part in self.parts.items() if key[0] == "ring" and parents[key] == self.ring_frame),
                      key=lambda part: part.PoseAbs().Pos()[2], reverse=True)

    def validate(self, step, slot=None, hole=None):
        self._guard()
        parents = self._locations()
        stage = self._stage(parents)
        if stage == "interrupted":
            raise RobotControlError(ErrorCode.PRECONDITION_FAILED, "the ABB assembly was interrupted; reset the scene")
        if stage != STAGES[step]:
            raise RobotControlError(ErrorCode.PRECONDITION_FAILED, f"{step} requires stage {STAGES[step]}; current stage is {stage}")
        if step in ("place_first_tube", "add_second_tube"):
            key = ("tube1" if step == "place_first_tube" else "tube2", slot)
            part = self.parts[key]
            if parents[key] != self.sources[key] or key not in self.source_poses or not part.Visible():
                raise RobotControlError(ErrorCode.PRECONDITION_FAILED, f"{part.Name()} is no longer in its source slot")
            expected, actual = self.source_poses[key], part.Pose()
            if any(abs(actual[i, j] - expected[i, j]) > 1e-4 for i in range(3) for j in range(4)):
                raise RobotControlError(ErrorCode.STALE_DATA, f"{part.Name()} moved inside its slot; reset the scene")
        if step == "add_o_ring":
            rings = self._ring_stack(parents)
            if not rings:
                raise RobotControlError(ErrorCode.PRECONDITION_FAILED, "the O-ring dispenser is empty")
            pickup = self._target("Pick_O-Ring").PoseAbs().Pos()
            pos = rings[0].PoseAbs().Pos()
            if math.dist(pos[:2], pickup[:2]) > 0.5 or abs(pickup[2] - pos[2] - 6.5) > 0.5:
                raise RobotControlError(ErrorCode.STALE_DATA, "the next O-ring is out of position; reset the scene")
        if step == "place_finished_assembly" and self.holes[hole] in parents.values():
            raise RobotControlError(ErrorCode.PRECONDITION_FAILED, f"finished board hole {hole} is occupied")

    def validate_open(self):
        self._guard()
        if self.c.tool in self._locations().values():
            raise RobotControlError(ErrorCode.PRECONDITION_FAILED, "the gripper is holding parts; use the assembly placement step")

    def _update_grip_state(self):
        current = self.gripper.Joints().list()
        opened = self._target("GripperOpen").Joints().list()
        held = [f"{kind}_{slot:02}" for (kind, slot), part in self.parts.items() if part.Parent() == self.c.tool]
        self.c._gripper = "open" if abs(current[0] - opened[0]) < 0.05 else "closed"
        self.c._holding = (held[0] if len(held) == 1 else "abb_assembly") if held else None
        self.c._grip_confirmed = bool(held and self.c._gripper == "closed")

    @contextmanager
    def _jaw_contact(self, parts):
        if not parts:
            yield
            return
        pairs = self.c._collision_pairs()
        allowed = [p for p in pairs if ((p[0] in parts and p[1] in (self.gripper, self.c.tool))
                                        or (p[1] in parts and p[0] in (self.gripper, self.c.tool)))]
        before = self.c._pair_keys(pairs)
        try:
            if allowed:
                self.c._write_collision_pairs(self.rl.COLLISION_OFF, allowed)
                self.c._verify_collision_map(before - self.c._pair_keys(allowed))
            yield
        finally:
            if allowed:
                self.c._write_collision_pairs(self.rl.COLLISION_ON, allowed, individual=True)
                self.c._verify_collision_map(before)

    def _mechanism_move(self, mechanism, target, executor, deadline):
        executor._check_cancel()
        deadline.check()
        self._guard()
        start = mechanism.Joints().list()
        lower, upper, _ = mechanism.JointLimits()
        if len(start) != len(target) or not all(lo <= end <= hi for end, lo, hi in zip(target, lower.list(), upper.list())):
            raise RobotControlError(ErrorCode.SAFETY_VETO, f"invalid {mechanism.Name()} setpoint")
        if math.dist(start, target) < 0.01:
            return
        try:
            self.rdk.Render(False)
            self.rdk.setCollisionActive(self.rl.COLLISION_ON)
            result = mechanism.MoveJ_Test(start, target, 1.0)
        finally:
            mechanism.setJoints(start)
            self.rdk.Render(True)
        if result:
            raise RobotControlError(ErrorCode.COLLISION_PREDICTED, f"collision predicted while moving {mechanism.Name()}")
        executor._check_cancel()
        executor._step("gripper")
        limit = time.monotonic() + min(deadline.remaining(), executor.safety_cfg.segment_timeout_s)
        try:
            mechanism.MoveJ(target, False)
            while mechanism.Busy():
                executor._check_cancel()
                if time.monotonic() >= limit:
                    raise RobotControlError(ErrorCode.TIMEOUT, f"{mechanism.Name()} did not finish")
                time.sleep(0.02)
            executor._check_cancel()
            if math.dist(mechanism.Joints().list(), target) > 0.05:
                raise RobotControlError(ErrorCode.BACKEND_ERROR, f"{mechanism.Name()} did not reach its target")
        except Exception:
            mechanism.Stop()
            raise

    def _grip(self, name, executor, deadline):
        self._mechanism_move(self.gripper, self._target(name).Joints().list(), executor, deadline)
        self._update_grip_state()

    def open(self, executor, deadline):
        self.validate_open()
        self._grip("GripperOpen", executor, deadline)
        return {"gripper": "open", "source": "simulated"}

    def _move(self, name, executor, deadline, *, frame=None, linear=False):
        executor._check_cancel()
        deadline.check()
        executor._action_gate()
        target = self._target(name)
        world = target.PoseAbs() if frame is None else frame.PoseAbs() * target.Pose()
        pose = self.c._pose_from_mat(self.c.base.PoseAbs().inv() * world)
        segment = self.c.plan_pose(pose)
        segment.target_id, segment.motion = name, "linear" if linear else "joint"
        executor._dynamic_segment(segment, deadline)

    def _transfer(self, parts, destination, executor):
        executor._check_cancel()
        for part in parts:
            xyz = part.PoseAbs().Pos()
            part.setParentStatic(destination)
            if part.Parent() != destination or math.dist(part.PoseAbs().Pos(), xyz) > 0.1:
                raise RobotControlError(ErrorCode.BACKEND_ERROR, f"simulation attachment of {part.Name()} could not be verified")
        self._update_grip_state()

    def _pick_and_fit(self, part, approach, pick, source, fit_approach, fit, grip, executor, deadline, *, nearby=(), final=False):
        self.open(executor, deadline)
        self._move(approach, executor, deadline, frame=source)
        with self._jaw_contact([part]):
            with self._jaw_contact(nearby):
                self._move(pick, executor, deadline, frame=source, linear=True)
                self._grip(grip, executor, deadline)
                self._transfer([part], self.c.tool, executor)
                self._move(approach, executor, deadline, frame=source, linear=True)
            self._move(fit_approach, executor, deadline)
            self._move(fit, executor, deadline, linear=True)
            if final:
                plate_parts = [p for p in self.parts.values() if p.Parent() == self.plate]
                self._transfer(plate_parts, self.c.tool, executor)
                with self._jaw_contact(plate_parts):
                    self._move(fit_approach, executor, deadline, linear=True)
            else:
                self._grip("GripperOpen", executor, deadline)
                self._transfer([part], self.plate, executor)
                self._move(fit_approach, executor, deadline, linear=True)

    def execute(self, step, slot, hole, executor, deadline):
        self.validate(step, slot, hole)
        try:
            if step == "place_first_tube":
                part = self.parts["tube1", slot]
                self._pick_and_fit(part, "Target_AppTubeType1", "Target_PickTubeType1",
                                   self.sources["tube1", slot], "Target_AssemblyAppTube1",
                                   "Target_AssemblyPlaceTube1", "GripperClose_Tube", executor, deadline)
            elif step == "add_o_ring":
                part, *remaining = self._ring_stack(self._locations())
                # The next ring sits 3 mm under the top ring in the native dispenser.
                self._pick_and_fit(part, "App_O-Ring", "Pick_O-Ring", None, "Target_App_O-Ring",
                                   "Target_Place_O-Ring", "GripperClose_O-Ring", executor, deadline, nearby=remaining[:1])
                if remaining:
                    advance = [self.dispenser.Joints().list()[0] + 3]
                    self._mechanism_move(self.dispenser, advance, executor, deadline)
            elif step == "add_second_tube":
                part = self.parts["tube2", slot]
                self._pick_and_fit(part, "Target_AppTubeType2", "Target_PickTubeType2",
                                   self.sources["tube2", slot], "Target_AssemblyAppTube2",
                                   "Target_AssemblyPlaceTube2", "GripperClose_Tube", executor, deadline, final=True)
            else:
                destination = self.holes[hole]
                parts = [part for part in self.parts.values() if part.Parent() == self.c.tool]
                with self._jaw_contact(parts):
                    self._move("Target_AppFinishPart", executor, deadline, frame=destination)
                    self._move("Target_PlaceFinishPart", executor, deadline, frame=destination, linear=True)
                    self._grip("GripperOpen", executor, deadline)
                    self._transfer(parts, destination, executor)
                    self._move("Target_AppFinishPart", executor, deadline, frame=destination, linear=True)
                return {"step": step, "hole": hole, "parts": [part.Name() for part in parts]}
            return {"step": step, "part": part.Name(), "slot": slot,
                    "stage": self._stage(self._locations())}
        finally:
            self._update_grip_state()
