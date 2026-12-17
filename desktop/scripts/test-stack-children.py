"""Teach and vision come back after a crash. Controller and bridge stop the stack."""
import importlib.util
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("start_stack", HERE / "start_stack.py")
ss = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ss)

assert ss.child_exit_action("bridge", 0) == "shutdown"
assert ss.child_exit_action("controller", 1) == "shutdown"
assert ss.child_exit_action("teach", 0) == "restart"
assert ss.child_exit_action("teach", 1) == "restart"
assert ss.child_exit_action("vision", 2) == "leave"
assert ss.child_exit_action("chooser", 2) == "leave"
assert ss.status_label("vision") == "the camera"
assert ss.status_label("teach") == "Show Motion"
assert ss.status_label("controller") == "the arm"
assert ss.status_label("bridge") == "simulation"
assert "python" not in " ".join(ss.STATUS_LABEL.values()).lower()
assert ss.service_ready(True, True) is True
assert ss.service_ready(True, False) is False
assert ss.service_ready(False, True) is False

import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

class _Ok(BaseHTTPRequestHandler):
    def do_GET(self):
        code = 200 if self.path == "/health" else 503
        self.send_response(code)
        self.end_headers()
        self.wfile.write(b"ok" if code == 200 else b"no")

    def log_message(self, *_args):
        return

_server = HTTPServer(("127.0.0.1", 0), _Ok)
_port = _server.server_address[1]
threading.Thread(target=_server.serve_forever, daemon=True).start()

class _Alive:
    def poll(self):
        return None

class _Dead:
    returncode = 1

    def poll(self):
        return 1

assert ss.wait_http("probe", f"http://127.0.0.1:{_port}/health", _Alive(), timeout=3) is True
assert ss.http_ok(f"http://127.0.0.1:{_port}/missing") is False
assert ss.wait_http("probe", "http://127.0.0.1:1/health", _Dead(), timeout=2) is False
_server.shutdown()
assert ss.ours_is_listening(True, True) is True
assert ss.ours_is_listening(False, True) is False
assert ss.ours_is_listening(True, False) is False
assert ss.robodk_missing("mock", False) is None
assert ss.robodk_missing("robodk_sim", True) is None
assert ss.robodk_missing("robodk_sim", False) == "Start RoboDK"
assert ss.selected_model(None) == "UR5e"
assert ss.selected_model("status: BLOCKED\nmodel: xArm5\n") == "UR5e"
assert ss.selected_model("model: xArm5\nstatus: READY\n") == "xArm5"
mock_argv, mock_env = ss.desktop_bridge_sim("mock", "xArm5")
assert mock_argv == ["--sim", "--sim-arm", "Mock"] and mock_env == {}
arm_argv, arm_env = ss.desktop_bridge_sim("robodk_sim", "xArm5")
assert arm_argv == ["--sim", "--sim-arm", "xArm5"]
assert arm_env == {"REAL_ARM": "0", "URSIM": "0"}
ur_argv, ur_env = ss.desktop_bridge_sim("robodk_sim", "UR5e")
assert ur_argv == ["--sim", "--sim-arm", "UR5e"] and ur_env["URSIM"] == "0"

sim_spec = importlib.util.spec_from_file_location("sim_mode", HERE.parent.parent / "bridge" / "sim_mode.py")
sim_mode = importlib.util.module_from_spec(sim_spec)
sim_spec.loader.exec_module(sim_mode)
assert sim_mode.start_ursim(True, "UR5e", "1") is True
assert sim_mode.start_ursim(True, "UR5e", "0") is False
assert sim_mode.start_ursim(True, "xArm5", "1") is False
assert sim_mode.open_real_driver(True, "UR5e", "0") is False
assert sim_mode.open_real_driver(True, "UR5e", "1") is True
assert sim_mode.simulation_label(True, "UR5e", False) == "SIMULATION (UR5e in RoboDK)"
assert sim_mode.simulation_label(True, "xArm5", False) == "SIMULATION (xArm5 in RoboDK)"
assert "URSim" in sim_mode.simulation_label(True, "UR5e", True)
assert ss.vision_fps("synthetic") == 4.0
assert ss.vision_fps("webcam") is None
assert ss.vision_fps("realsense") is None
synthetic = ss.desktop_vision_flags("synthetic", "mock")
assert synthetic[0] == "--idle"
assert "--fps" in synthetic and "4.0" in synthetic
assert "--mock-tracker" in synthetic
color_labels = synthetic[synthetic.index("--color-labels") + 1]
assert "arancione=vite_arancione" in color_labels
assert "rosso=" not in color_labels
webcam = ss.desktop_vision_flags("webcam", "robodk_sim")
assert webcam == ["--idle"]
assert ss.controller_detector_args("mock", "http://127.0.0.1:8000", "vision.json") == ["--detector", "mock"]
assert ss.controller_detector_args("robodk_sim", "http://127.0.0.1:8000", "vision.json") == ["--detector", "mock"]
assert ss.controller_detector_args("physical", "http://127.0.0.1:8000", "vision.json") == [
    "--detector", "vision_file", "--vision-file", "vision.json"]
subprocess.check_call(["bash", str(HERE.parent.parent / "bridge" / "test_detector_for.sh")])
assert ss.restarts_after_exit(2, 1.0) == 2
assert ss.restarts_after_exit(2, 30.0) == 0

stale = {"XAI_API_KEY": "stale-key", "GROK_MOCK": "1"}
ss.apply_voice_key_file(stale, None)
assert stale["XAI_API_KEY"] == "stale-key" and stale["GROK_MOCK"] == "1"
key_file = HERE / ".voice-key-test"
key_file.write_text("xai-from-file\n", encoding="utf-8")
try:
    child_env = {"XAI_API_KEY": "stale-key", "GROK_MOCK": "1", "MOTIQ_XAI_KEY_FILE": str(key_file)}
    ss.apply_voice_key_file(child_env, child_env["MOTIQ_XAI_KEY_FILE"])
    assert child_env["XAI_API_KEY"] == "xai-from-file"
    assert "GROK_MOCK" not in child_env
    key_file.write_text("", encoding="utf-8")
    ss.apply_voice_key_file(child_env, str(key_file))
    assert "XAI_API_KEY" not in child_env
    missing = {"XAI_API_KEY": "stale-key"}
    ss.apply_voice_key_file(missing, str(HERE / "no-such-voice-key"))
    assert "XAI_API_KEY" not in missing
finally:
    key_file.unlink(missing_ok=True)

def wait_dead(proc, timeout=5):
    deadline = time.time() + timeout
    while proc.poll() is None and time.time() < deadline:
        time.sleep(0.05)
    assert proc.poll() is not None, "child stayed up"
    return proc

first = ss.spawn("teach", [sys.executable, "-c", "import sys; sys.exit(3)"], HERE)
wait_dead(first)
seen = {id(first)}
assert ss.handle_exited(first) == "restart"
second = next(p for p in ss.children if id(p) not in seen)
seen.add(id(second))
wait_dead(second)
assert ss.handle_exited(second) == "restart"
third = next(p for p in ss.children if id(p) not in seen)
seen.add(id(third))
wait_dead(third)
assert ss.handle_exited(third) == "leave"
assert all(id(p) in seen for p in ss.children if ss.child_names.get(id(p)) == "teach")

parent = subprocess.Popen(
    [sys.executable, "-c", "import subprocess, sys, time\n"
     "p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
     "print(p.pid, flush=True)\n"
     "time.sleep(60)\n"],
    stdout=subprocess.PIPE,
    text=True,
    start_new_session=sys.platform != "win32",   # like ss.spawn: the service leads its own process group
)
assert parent.stdout is not None
grand = int(parent.stdout.readline().strip())
ss.stop_pid_tree(parent.pid)
wait_dead(parent)
deadline = time.time() + 3
while ss.pid_alive(grand) and time.time() < deadline:
    time.sleep(0.05)
assert not ss.pid_alive(grand), "grandchild stayed up after the tree stop"
assert not ss.pid_alive(parent.pid)

marker = HERE / ".die-with-parent-pid"
helper = subprocess.Popen(
    [sys.executable, "-c",
     "import importlib.util, subprocess, sys, time\n"
     "from pathlib import Path\n"
     "spec = importlib.util.spec_from_file_location('start_stack', sys.argv[1])\n"
     "mod = importlib.util.module_from_spec(spec)\n"
     "spec.loader.exec_module(mod)\n"
     "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'], preexec_fn=mod.die_with_parent)\n"
     "Path(sys.argv[2]).write_text(str(child.pid))\n"
     "time.sleep(60)\n",
     str(HERE / "start_stack.py"),
     str(marker)],
)
for _ in range(50):
    if marker.is_file():
        break
    time.sleep(0.05)
child_pid = int(marker.read_text())
helper.kill()
helper.wait(timeout=5)
deadline = time.time() + 3
while ss.pid_alive(child_pid) and time.time() < deadline:
    time.sleep(0.05)
marker.unlink(missing_ok=True)
assert not ss.pid_alive(child_pid), "child stayed up after its parent was killed"

spawn_marker = HERE / ".spawn-dies-with-parent"
spawn_helper = subprocess.Popen(
    [sys.executable, "-c",
     "import importlib.util, sys, time\n"
     "from pathlib import Path\n"
     "spec = importlib.util.spec_from_file_location('start_stack', sys.argv[1])\n"
     "mod = importlib.util.module_from_spec(spec)\n"
     "spec.loader.exec_module(mod)\n"
     "child = mod.spawn('vision', [sys.executable, '-c', 'import time; time.sleep(60)'], Path('.'))\n"
     "Path(sys.argv[2]).write_text(str(child.pid))\n"
     "time.sleep(60)\n",
     str(HERE / "start_stack.py"),
     str(spawn_marker)],
)
for _ in range(50):
    if spawn_marker.is_file():
        break
    time.sleep(0.05)
spawned = int(spawn_marker.read_text()) if spawn_marker.is_file() else 0
spawn_helper.kill()
spawn_helper.wait(timeout=5)
deadline = time.time() + 3
while spawned and ss.pid_alive(spawned) and time.time() < deadline:
    time.sleep(0.05)
stayed = bool(spawned) and ss.pid_alive(spawned)
if stayed:
    try:
        import os
        import signal
        os.kill(spawned, signal.SIGKILL)
    except OSError:
        pass
spawn_marker.unlink(missing_ok=True)
assert spawned, "spawn did not report a child"
assert not stayed, "a service stayed up after the launcher was killed"

sleeper = ss.spawn("vision", [sys.executable, "-c", "import time; time.sleep(30)"], HERE)
assert sleeper.poll() is None
sleeper.terminate()
sleeper.wait(timeout=5)
for child in list(ss.children):
    if child.poll() is None:
        child.kill()
        child.wait(timeout=5)

if sys.platform.startswith("linux"):
    app_marker = HERE / ".app-death-pids"
    electron = subprocess.Popen(
        [sys.executable, "-c",
         "import subprocess, sys, time\n"
         "subprocess.Popen([sys.executable, '-c', sys.argv[1], sys.argv[2], sys.argv[3]])\n"
         "time.sleep(60)\n",
         "import importlib.util, os, subprocess, sys, time\n"
         "from pathlib import Path\n"
         "spec = importlib.util.spec_from_file_location('start_stack', sys.argv[1])\n"
         "mod = importlib.util.module_from_spec(spec)\n"
         "spec.loader.exec_module(mod)\n"
         "mod.die_with_parent()\n"
         "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'], preexec_fn=mod.die_with_parent)\n"
         "Path(sys.argv[2]).write_text(f'{os.getpid()}\\n{child.pid}\\n')\n"
         "time.sleep(60)\n",
         str(HERE / "start_stack.py"),
         str(app_marker)],
    )
    for _ in range(50):
        if app_marker.is_file():
            break
        time.sleep(0.05)
    lines = app_marker.read_text().split() if app_marker.is_file() else []
    launcher_pid = int(lines[0]) if lines else 0
    service_pid = int(lines[1]) if len(lines) > 1 else 0
    electron.kill()
    electron.wait(timeout=5)
    deadline = time.time() + 3
    while time.time() < deadline and ((launcher_pid and ss.pid_alive(launcher_pid)) or (service_pid and ss.pid_alive(service_pid))):
        time.sleep(0.05)
    launcher_stayed = bool(launcher_pid) and ss.pid_alive(launcher_pid)
    service_stayed = bool(service_pid) and ss.pid_alive(service_pid)
    for pid in (launcher_pid, service_pid):
        if pid and ss.pid_alive(pid):
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass
    app_marker.unlink(missing_ok=True)
    assert launcher_pid and service_pid, "the app did not report its launcher"
    assert not launcher_stayed, "the launcher stayed up after the app was killed"
    assert not service_stayed, "a service stayed up after the app was killed"

print("stack children ok")
