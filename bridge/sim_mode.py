"""Which simulation channels the desktop bridge may open.

RoboDK is the simulation. URSim (a UR-only docker container) and the physical
UR driver stay closed unless this process explicitly asks for them. A selected
arm that is not the UR5e never opens either one.
"""


def open_real_driver(sim: bool, sim_arm: str, real_arm: str = "1") -> bool:
    return bool(sim) and sim_arm == "UR5e" and str(real_arm) == "1"


def start_ursim(sim: bool, sim_arm: str, ursim: str = "1") -> bool:
    return bool(sim) and sim_arm == "UR5e" and str(ursim) == "1"


def simulation_label(sim: bool, sim_arm: str, ursim: bool, physical_ip: str = "") -> str:
    if not sim:
        return f"physical {physical_ip}"
    if ursim:
        return "SIMULATION (URSim -> RoboDK)"
    return f"SIMULATION ({sim_arm} in RoboDK)"
