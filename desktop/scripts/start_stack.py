#!/usr/bin/env python3
"""Cross-platform MOTIQ stack launcher for the desktop app (simulation / RoboDK default).

Starts vision, teach, chooser, controller, bridge on 127.0.0.1.
Ports come from env (BRIDGE_PORT, CTRL_PORT, VISION_PORT, TEACH_PORT, CHOOSER_PORT)
so Electron can allocate free ports at runtime. RoboDK's 20500 is external.

Does NOT run computer-vision/training. Stops all children on SIGINT/SIGTERM/exit.

    BRIDGE_KEY=secret python desktop/scripts/start_stack.py
"""
from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(os.environ.get("MOTIQ_ROOT") or Path(__file__).resolve().parents[2]).resolve()
RC = ROOT / "robot_controller"
CV = ROOT / "computer-vision"
CHOOSER = ROOT / "robot-chooser"
BRIDGE = ROOT / "bridge"
CV_APP = ROOT / "computer-vision-to-app"

BRIDGE_PORT = int(os.environ.get("BRIDGE_PORT", "8080"))
CTRL_PORT = int(os.environ.get("CTRL_PORT", "8765"))
VISION_PORT = int(os.environ.get("VISION_PORT", "8000"))
TEACH_PORT = int(os.environ.get("TEACH_PORT", "8001"))
CHOOSER_PORT = int(os.environ.get("CHOOSER_PORT", "8771"))
VISION_MODE = os.environ.get("VISION_MODE", "synthetic")
BACKEND = os.environ.get("BACKEND", "robodk_sim")  # robodk_sim | mock
SESSION_TOKEN = os.environ.get("MOTIQ_SESSION_TOKEN", "").strip()


def venv_python(base: Path) -> Path:
    if sys.platform == "win32":
        return base / ".venv" / "Scripts" / "python.exe"
    return base / ".venv" / "bin" / "python"


def pick_python(*candidates: Path) -> str:
    # Prefer each service's own venv when present (dev). Relocatable runtime
    # (MOTIQ_PYTHON) is the fallback used by packaged Electron builds.
    for c in candidates:
        if c.is_file():
            return str(c)
    forced = os.environ.get("MOTIQ_PYTHON", "").strip()
    if forced and Path(forced).is_file():
        return forced
    return sys.executable


children: list[subprocess.Popen] = []
# Voice still works if vision or teach dies. Those are restarted in place.
# Controller and bridge are the motion path: their death stops the stack.
CRITICAL = {"controller", "bridge"}
OPTIONAL_RESTARTS = 2
HEALTHY_CHILD_S = 30.0
child_names: dict[int, str] = {}
child_born: dict[int, float] = {}
restart_counts: dict[str, int] = {}
spawn_specs: dict[str, tuple] = {}


def restarts_after_exit(previous: int, lived_s: float, healthy_after: float = HEALTHY_CHILD_S) -> int:
    """A child that stayed up long enough gets a fresh restart budget."""
    if lived_s >= healthy_after:
        return 0
    return previous


def vision_fps(mode: str) -> float | None:
    """Synthetic frames are a preview, not a live camera. 4 fps instead of 25."""
    if mode == "synthetic":
        return 4.0
    return None


def desktop_vision_flags(mode: str, backend: str) -> list[str]:
    """Flags for the desktop vision process.

    The camera loop stays stopped until a client asks for a frame. Synthetic and mock
    use the color tracker so torch is not loaded.
    """
    flags = ["--idle"]
    fps = vision_fps(mode)
    if fps is not None:
        flags += ["--fps", str(fps)]
    if backend == "mock" or mode == "synthetic" or os.environ.get("EYES_MOCK") == "1":
        flags += [
            "--mock-tracker",
            "--color-labels",
            # Orange is the screw. Red is not: a red blob stays an object so the one
            # saved red piece can keep its name. Unmapped colors are still reported.
            "blu=secchio_blu,verde=anello_verde,bianco=tappo_bianco,arancione=vite_arancione",
        ]
    return flags


def controller_detector_args(backend: str, vision_url: str, vision_file: str) -> list[str]:
    """A simulation picks the taught spot without a camera detection.

    RoboDK station items are not something the webcam can see. Requiring the vision
    file there rejects a saved object before the arm moves. A real arm still waits
    for a detection.
    """
    if backend in ("mock", "robodk_sim") or not vision_url:
        return ["--detector", "mock"]
    return ["--detector", "vision_file", "--vision-file", vision_file]


# Words the status bar shows. The process name stays in the log line above it.
STATUS_LABEL = {
    "vision": "the camera",
    "teach": "Show Motion",
    "chooser": "the arm list",
    "controller": "the arm",
    "bridge": "simulation",
}


def status_label(name: str) -> str:
    return STATUS_LABEL.get(name, "Motiq")


def child_exit_action(name: str, restarts: int) -> str:
    """shutdown the stack, restart this service, or leave it stopped."""
    if name in CRITICAL:
        return "shutdown"
    if restarts < OPTIONAL_RESTARTS:
        return "restart"
    return "leave"


def handle_exited(proc: subprocess.Popen) -> str:
    """Apply the exit policy. Returns the action. Shutdown ends this process."""
    code = proc.returncode if proc.returncode is not None else proc.poll()
    name = child_names.get(id(proc), "service")
    lived = time.time() - child_born.get(id(proc), time.time())
    restart_counts[name] = restarts_after_exit(restart_counts.get(name, 0), lived)
    action = child_exit_action(name, restart_counts[name])
    if proc in children:
        children.remove(proc)
    if action == "shutdown":
        print(f"[stack] critical child {name} exited code={code}; shutting down", flush=True)
        cleanup()
    if action == "restart":
        restart_counts[name] += 1
        print(f"[stack] {name} exited code={code}; starting it again", flush=True)
        print(f"[stack] status: {status_label(name)} stopped. Starting it again...", flush=True)
        argv, cwd, env = spawn_specs[name]
        spawn(name, argv, cwd, env)
        return action
    print(f"[stack] status: {status_label(name)} stopped", flush=True)
    return action


def port_open(port: int) -> bool:
    import socket

    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.3):
            return True
    except OSError:
        return False


def ours_is_listening(child_alive: bool, port_accepts: bool) -> bool:
    """A port that already accepts is not this child if the child has exited."""
    return child_alive and port_accepts


def service_ready(child_alive: bool, http_ok: bool) -> bool:
    """Ready means this process is alive and its /health returned 200. An open port is not enough."""
    return child_alive and http_ok


ROBODK_PORT = 20500


def robodk_missing(backend: str, port_accepts: bool) -> str | None:
    """RoboDK simulation needs the user's RoboDK app. Mock does not."""
    if backend != "robodk_sim" or port_accepts:
        return None
    return "Start RoboDK"


def selected_model(text: str | None) -> str:
    """Top-level model from a READY robot-chooser selection. Otherwise the UR5e template."""
    if not text:
        return "UR5e"
    status = model = ""
    for line in text.splitlines():
        if line.startswith("status:"):
            status = line.split(":", 1)[1].strip().strip("'\"")
        elif line.startswith("model:"):
            model = line.split(":", 1)[1].strip().strip("'\"")
    if status != "READY" or not model:
        return "UR5e"
    return model


def desktop_bridge_sim(backend: str, model: str) -> tuple[list[str], dict[str, str]]:
    """Bridge args for this desktop backend.

    Mock stays on this computer. RoboDK runs the selected arm and does not
    docker-start URSim or open the physical driver.
    """
    if backend == "mock":
        return ["--sim", "--sim-arm", "Mock"], {}
    name = (model or "").strip() or "UR5e"
    return ["--sim", "--sim-arm", name], {"REAL_ARM": "0", "URSIM": "0"}


def http_ok(url: str, headers: dict[str, str] | None = None, timeout: float = 1.0) -> bool:
    import urllib.error
    import urllib.request

    req = urllib.request.Request(url, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return 200 <= getattr(resp, "status", 0) < 300
    except (OSError, urllib.error.URLError):
        return False


def wait_http(
    name: str,
    url: str,
    proc: subprocess.Popen,
    headers: dict[str, str] | None = None,
    timeout: float = 45.0,
) -> bool:
    """True once this process is alive and url returns HTTP 200."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        if proc.poll() is not None:
            print(f"[stack] {name} exited code={proc.returncode} before it answered", flush=True)
            return False
        if service_ready(proc.poll() is None, http_ok(url, headers)):
            return True
        time.sleep(0.25)
    print(f"[stack] {name} did not answer {url} within {timeout:.0f}s", flush=True)
    return False


def wait_port(name: str, port: int, proc: subprocess.Popen, timeout: float = 45.0) -> bool:
    """True once this process is still alive and 127.0.0.1:port accepts a connection.
    An older server on the same port must not count as ready."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        if proc.poll() is not None:
            print(f"[stack] {name} exited code={proc.returncode} before it listened", flush=True)
            return False
        accepts = port_open(port)
        if ours_is_listening(proc.poll() is None, accepts):
            return True
        time.sleep(0.25)
    print(f"[stack] {name} did not listen on {port} within {timeout:.0f}s", flush=True)
    return False


def apply_voice_key_file(env: dict, path: str | None) -> None:
    """The desktop key file wins over a stale XAI_API_KEY.

    No path leaves the environment alone. An empty or missing file removes the key,
    so a restarted teach does not keep a key the user deleted. The key is not printed.
    """
    if path is None or not str(path).strip():
        return
    file = Path(str(path).strip())
    try:
        key = file.read_text(encoding="utf-8").strip() if file.is_file() else ""
    except OSError:
        key = ""
    if key:
        env["XAI_API_KEY"] = key
        env.pop("GROK_MOCK", None)
    else:
        env.pop("XAI_API_KEY", None)


def descendant_pids(pid: int) -> list[int]:
    """Child processes of pid, then theirs. Empty when /proc is unavailable."""
    root = Path("/proc")
    if not root.is_dir():
        return []
    kids: list[int] = []
    for name in os.listdir(root):
        if not name.isdigit():
            continue
        try:
            text = (root / name / "status").read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        ppid = None
        for line in text.splitlines():
            if line.startswith("PPid:"):
                ppid = int(line.split()[1])
                break
        if ppid == pid:
            child = int(name)
            kids.append(child)
            kids.extend(descendant_pids(child))
    return kids


def pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def die_with_parent() -> None:
    """Linux: ask to be signaled when the parent exits, including when it is killed."""
    if sys.platform != "linux":
        return
    import ctypes

    libc = ctypes.CDLL("libc.so.6", use_errno=True)
    if libc.prctl(1, signal.SIGTERM) != 0:
        return
    if os.getppid() == 1:
        os._exit(0)


def stop_pid_tree(pid: int) -> None:
    """Stop a service and anything it started. The leaves go first."""
    if sys.platform == "win32":
        subprocess.call(
            ["taskkill", "/pid", str(pid), "/T", "/F"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return
    # spawn() puts each service in its own process group, so one signal to the group reaches every
    # descendant, also where /proc cannot list them (macOS). A pid that leads no group of its own
    # (not started by spawn) is stopped through its listed descendants only.
    group = None
    try:
        if os.getpgid(pid) == pid != os.getpgrp():
            group = pid
    except OSError:
        pass
    order: list[int] = []
    for item in reversed(descendant_pids(pid) + [pid]):
        if item not in order:
            order.append(item)

    def send(sig: int) -> None:
        if group is not None:
            try:
                os.killpg(group, sig)
            except OSError:
                pass
        for item in order:
            try:
                os.kill(item, sig)
            except OSError:
                pass

    def group_alive() -> bool:
        if group is None:
            return False
        try:
            os.killpg(group, 0)
        except OSError:
            return False
        return True

    send(signal.SIGTERM)
    deadline = time.time() + 2
    while time.time() < deadline:
        if all(not pid_alive(item) for item in order) and not group_alive():
            return
        time.sleep(0.05)
    send(signal.SIGKILL)


def spawn(name: str, argv: list[str], cwd: Path, env: dict | None = None) -> subprocess.Popen:
    e = os.environ.copy()
    if env:
        e.update(env)
    apply_voice_key_file(e, e.get("MOTIQ_XAI_KEY_FILE"))
    print(f"[stack] {name}: {' '.join(argv)}", flush=True)
    print(f"[stack] status: Starting {status_label(name)}...", flush=True)
    spawn_specs[name] = (list(argv), cwd, env)
    # Each service leads its own process group, so stop_pid_tree can signal the whole tree. This
    # launcher handles SIGINT/SIGTERM itself (cleanup) and stops the groups. If the launcher is
    # killed outright, each service still gets SIGTERM (Linux parent-death signal).
    extra: dict = {}
    if sys.platform != "win32":
        extra["start_new_session"] = True
    if sys.platform.startswith("linux"):
        extra["preexec_fn"] = die_with_parent
    p = subprocess.Popen(argv, cwd=str(cwd), env=e, **extra)
    children.append(p)
    child_names[id(p)] = name
    child_born[id(p)] = time.time()
    return p


def cleanup(*_args):
    print("[stack] status: Stopping Motiq services...", flush=True)
    for p in list(children):
        if p.pid:
            stop_pid_tree(p.pid)
    sys.exit(0)


def main() -> int:
    # Motiq is the parent. If the app is killed, this process still gets SIGTERM and stops the services.
    die_with_parent()
    key = os.environ.get("BRIDGE_KEY", "").strip()
    if len(key) < 8:
        print("error: set BRIDGE_KEY to 8+ characters", file=sys.stderr)
        return 2

    signal.signal(signal.SIGINT, cleanup)
    signal.signal(signal.SIGTERM, cleanup)

    # Do not treat a leftover server as this stack. Electron would print Ready and then the new
    # process would die on "address already in use".
    taken = [
        (label, port)
        for label, port in (
            ("vision", VISION_PORT),
            ("teach", TEACH_PORT),
            ("chooser", CHOOSER_PORT),
            ("controller", CTRL_PORT),
            ("bridge", BRIDGE_PORT),
        )
        if port_open(port)
    ]
    if taken:
        for label, port in taken:
            print(f"[stack] {label} port {port} is already in use", flush=True)
        print("[stack] status: Motiq is already running", flush=True)
        return 1

    # Choosing RoboDK with nothing on 20500 used to start the stack, crash the controller,
    # and restart twice. Say so before any service starts.
    if robodk_missing(BACKEND, port_open(ROBODK_PORT)):
        print(f"[stack] RoboDK is not listening on 127.0.0.1:{ROBODK_PORT}", flush=True)
        print("[stack] status: Start RoboDK", flush=True)
        return 1

    py_rc = pick_python(venv_python(RC))
    py_cv = pick_python(venv_python(CV), Path(py_rc))

    # Non-editable pip installs put robot_control in site-packages; point data roots at the
    # bundled robot_controller tree shipped next to start_stack.py.
    os.environ.setdefault("MOTIQ_ROOT", str(ROOT))
    os.environ.setdefault("MOTIQ_ROBOT_CONTROLLER", str(RC))

    # Desktop binds every service to loopback. Vision/teach CLIs default to 0.0.0.0 and have no auth —
    # never expose them on the LAN from this launcher (camera frames + API key spend).
    vision_url = ""
    if os.environ.get("VISION", "1") != "0" and (CV / "vision").is_dir():
        vision_argv = [
            py_cv,
            "-m",
            "vision.eyes.cli",
            "run",
            "--host",
            "127.0.0.1",
            "--port",
            str(VISION_PORT),
            "--mode",
            VISION_MODE,
        ]
        vision_argv += desktop_vision_flags(VISION_MODE, BACKEND)
        spawn("vision", vision_argv, CV)
        vision_url = f"http://127.0.0.1:{VISION_PORT}"
        teach = CV_APP / "teach_server.py"
        if teach.is_file():
            teach_env = {}
            if SESSION_TOKEN:
                teach_env["MOTIQ_SESSION_TOKEN"] = SESSION_TOKEN
            spawn(
                "teach",
                [py_cv, str(teach), "--host", "127.0.0.1", "--port", str(TEACH_PORT)],
                CV,
                env=teach_env or None,
            )

    if os.environ.get("CHOOSER", "1") != "0":
        spawn(
            "chooser",
            [py_rc, "-m", "robot_chooser", "serve", "--host", "127.0.0.1", "--port", str(CHOOSER_PORT)],
            CHOOSER,
        )

    ctrl_argv = [
        py_rc,
        "-m",
        "robot_control.cli",
        "serve",
        "--host",
        "127.0.0.1",
        "--port",
        str(CTRL_PORT),
        "--backend",
        BACKEND if BACKEND in ("mock", "robodk_sim") else "robodk_sim",
    ]
    vision_file = RC / "runs" / "vision_bridge.json"
    vision_file.parent.mkdir(parents=True, exist_ok=True)
    # Simulation picks a taught object even when the camera cannot see it.
    # Live vision still serves the Cameras tab. A real arm waits for a detection.
    ctrl_argv += controller_detector_args(BACKEND, vision_url, str(vision_file))
    controller = spawn("controller", ctrl_argv, RC)
    if not wait_port("controller", CTRL_PORT, controller):
        cleanup()

    bridge_argv = [
        py_rc,
        str(BRIDGE / "motiq_bridge.py"),
        "--host",
        "127.0.0.1",
        "--port",
        str(BRIDGE_PORT),
        "--controller",
        f"http://127.0.0.1:{CTRL_PORT}",
        "--robot-chooser",
        f"http://127.0.0.1:{CHOOSER_PORT}",
    ]
    if vision_url:
        bridge_argv += ["--vision", vision_url]
    # Desktop always drives simulation (mock / RoboDK). SIM=1 makes pick/place use taught
    # targets instead of searching an empty camera — required for voice→skill on first run.
    sel_path = RC / "config" / "selection.yaml"
    sel_text = sel_path.read_text(encoding="utf-8") if sel_path.is_file() else None
    extra_argv, extra_env = desktop_bridge_sim(BACKEND, selected_model(sel_text))
    bridge_argv += extra_argv
    bridge_env = {"BRIDGE_KEY": key, "SIM": "1", **extra_env}
    bridge = spawn("bridge", bridge_argv, BRIDGE, env=bridge_env)
    if not wait_http(
        "bridge",
        f"http://127.0.0.1:{BRIDGE_PORT}/health",
        bridge,
        {"X-Bridge-Key": key},
    ):
        cleanup()
    teach_proc = next((p for p in children if child_names.get(id(p)) == "teach"), None)
    teach_up = True
    if teach_proc is not None:
        teach_up = wait_http("teach", f"http://127.0.0.1:{TEACH_PORT}/health", teach_proc)
    if teach_up:
        print(
            f"[stack] ready  bridge=http://127.0.0.1:{BRIDGE_PORT}  "
            f"vision={vision_url or 'off'}  teach=:{TEACH_PORT}  "
            f"chooser=:{CHOOSER_PORT}  ctrl=:{CTRL_PORT}  backend={BACKEND}",
            flush=True,
        )
        print("[stack] status: Ready", flush=True)
    else:
        print("[stack] status: Show Motion is not ready yet", flush=True)
    while True:
        for p in list(children):
            if p.poll() is None:
                continue
            handle_exited(p)
        time.sleep(0.5)


if __name__ == "__main__":
    raise SystemExit(main())
