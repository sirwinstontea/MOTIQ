"""MOTIQ profile for the supplied ABB library station."""
import math
from pathlib import Path

from .abb_assembly import AbbAssembly
from .config import SafetyConfig, load_robot_config, load_scene_config
from .models import ErrorCode, RobotControlError


CONTROLLER_DIR = Path(__file__).resolve().parents[1]
CONFIG_DIR = CONTROLLER_DIR / "config" / "library"
STATION = CONTROLLER_DIR / "stations/06-Pick and Place/Assembly-and-Material-Handling-with-ABB-IRB-120-3-0-6-modified.rdk"
ROBOT = "ABB IRB 120-3/0.6"
NAME = "ABB IRB 120 Pick and Place"
TIP = 'In Talk, say “Go home” first to move the wrist out of its saved singular position.'


def profile(safety: SafetyConfig):
    safety_values = safety.model_dump()
    # The published radial reach is horizontal. Use IK and swept collision checks for this cell.
    safety_values.update(require_path_check=True, require_collision_geometry=True, workspace={
        "mode": "kinematic", "frame_id": "base", "x_m": [-0.58, 0.58], "y_m": [-0.58, 0.58],
        "z_m": [0.015, 0.982],
    })
    return (load_robot_config(CONFIG_DIR / "abb_irb120.robot.yaml"),
            SafetyConfig.model_validate(safety_values),
            load_scene_config(CONFIG_DIR / "abb_irb120.scene.yaml"))


def prepare(controller):
    """Keep the supplied collision map, except for the assembled gripper's overlapping meshes."""
    rdk, rl, arm, tool = controller.RDK, controller.rl, controller.robot, controller.tool
    tcp = controller.rm.Pose_2_UR(tool.PoseTool())
    offset = controller.robot_cfg.tcp_offset_m_rad
    tcp[:3] = [value / 1000 for value in tcp[:3]]
    if any(abs(actual - expected) > 1e-6 for actual, expected in zip(tcp, offset)):
        raise RobotControlError(ErrorCode.CONFIG_ERROR, "the ABB example's tool center point has changed")
    mounts = [item for item in arm.Childs() if item.Type() == rl.ITEM_TYPE_FRAME and item.Name() == "Gripper Base"]
    if len(mounts) != 1:
        raise RobotControlError(ErrorCode.CONFIG_ERROR, "the ABB example's gripper mount is missing")
    mount = mounts[0]
    saved_mount = mount.Pose()
    expected_mount = controller.rm.transl(0, 0, -5) * controller.rm.rotx(math.pi)
    if any(abs(saved_mount[i, j] - expected_mount[i, j]) > 1e-5 for i in range(3) for j in range(4)):
        raise RobotControlError(ErrorCode.CONFIG_ERROR, "the ABB example's gripper mount pose has changed")
    grippers = [item for item in mount.Childs() if item.Type() == rl.ITEM_TYPE_ROBOT and item.Name() == "Gripper"]
    if len(grippers) != 1:
        raise RobotControlError(ErrorCode.CONFIG_ERROR, "the ABB example's gripper mechanism is missing")
    gripper = grippers[0]
    table = rdk.Item("Table 1400x800x800mm", rl.ITEM_TYPE_OBJECT)
    if not table.Valid() or table.Name() != "Table 1400x800x800mm" or not table.Visible():
        raise RobotControlError(ErrorCode.CONFIG_ERROR, "the ABB example's collision table is missing")
    pairs = controller._collision_pairs()
    required = [(arm, table, i, 0) for i in range(1, 7)]
    required += [(tool, table, 0, 0), (gripper, table, 1, 0), (gripper, table, 2, 0)]
    before = controller._pair_keys(pairs)
    if not controller._pair_keys(required) <= before:
        raise RobotControlError(ErrorCode.CONFIG_ERROR, "restore the ABB arm and gripper's table collision pairs")
    # These three contacts occur at the assembled mount and inside the gripper across its travel.
    contacts = controller._pair_keys([(arm, gripper, 5, 0), (arm, gripper, 6, 0), (gripper, gripper, 0, 2)])
    overlapping = [pair for pair in pairs if controller._pair_keys([pair]) <= contacts]
    if overlapping:
        controller._write_collision_pairs(rl.COLLISION_OFF, overlapping)
    controller._verify_collision_map(before - contacts)
    controller.abb_assembly = AbbAssembly(controller, gripper, table)
