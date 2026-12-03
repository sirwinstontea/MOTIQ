# stations

RoboDK robot models and stations.

| File | Purpose |
|---|---|
| `UR5e.robot` | UR5e model from the RoboDK library, loaded by `setup-station` and looked up by `robot-chooser` |
| `UR5e_demo.rdk` | Generated demo station. Gitignored. |
| `06-Pick and Place/Assembly-and-Material-Handling-with-ABB-IRB-120-3-0-6-modified.rdk` | ABB library workcell available in the app as **ABB IRB 120 Pick and Place**. |

For the ABB station, open **Robots → RoboDK scene** and connect to **ABB IRB 120-3/0.6**. In **Talk**, say **“Go home”** to move away from the station’s saved singular wrist pose. Then try **“Move the end effector 1 cm to the right”** or **“Move joint 1 by 5 degrees.”** The profile exposes ABB joint and Cartesian motion. The gripper, feeder, and assembly programs remain part of the RoboDK station.

`robot-chooser` looks for each robot's `library_file` only in this folder. Add a `.robot` file here to use another arm with `robodk_sim`.

Build the station with RoboDK running:

```bash
python -m robot_control.cli setup-station --config config/robot.yaml
```
