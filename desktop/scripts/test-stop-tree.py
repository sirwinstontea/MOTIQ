"""stop_pid_tree stops a whole service tree through its process group, also when /proc is not there to list it."""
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

if sys.platform == "win32":
    print("stop tree: posix only, skipped")
    sys.exit(0)

# macOS and some containers have no readable /proc: the tree must still stop.
ss.descendant_pids = lambda pid: []

NEST = (
    "import os, subprocess, sys, time\n"
    "depth, ignore = int(sys.argv[1]), sys.argv[2] == '1'\n"
    "if ignore:\n"
    "    signal = __import__('signal'); signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
    "if depth:\n"
    "    p = subprocess.Popen([sys.executable, '-c', open(sys.argv[3]).read(), str(depth - 1), sys.argv[2], sys.argv[3]],\n"
    "                         stdout=subprocess.PIPE, text=True)\n"
    "    print(os.getpid(), p.stdout.readline().strip(), flush=True)\n"
    "else:\n"
    "    print(os.getpid(), flush=True)\n"
    "time.sleep(60)\n"
)


def start_tree(tmp: Path, depth: int, ignore: bool = False):
    """Launch a chain of depth+1 processes in its own session; return (Popen, [pids top..leaf])."""
    src = tmp / "nest.py"
    src.write_text(NEST)
    p = subprocess.Popen([sys.executable, "-c", NEST, str(depth), "1" if ignore else "0", str(src)],
                         stdout=subprocess.PIPE, text=True, start_new_session=True)
    pids = [int(x) for x in p.stdout.readline().split()]
    assert len(pids) == depth + 1, pids
    return p, pids


def gone(pid: int, timeout: float = 5.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            if Path(f"/proc/{pid}/stat").read_text().split(")")[-1].split()[0] == "Z":
                return True            # a zombie is already dead, only waiting to be reaped
        except OSError:
            pass
        if not ss.pid_alive(pid):
            return True
        time.sleep(0.05)
    return False


import tempfile

tmp = Path(tempfile.mkdtemp(prefix="1T-stop-tree-"))
leftovers: list[int] = []
try:
    # several trees, nested grandchildren
    trees = [start_tree(tmp, d) for d in (1, 2, 3, 4)]
    for p, pids in trees:
        leftovers += pids
    for p, pids in trees:
        ss.stop_pid_tree(p.pid)
    for p, pids in trees:
        p.wait(timeout=5)
        for pid in pids:
            assert gone(pid), f"pid {pid} stayed up after the tree stop"

    # a child that ignores SIGTERM is killed after the wait
    p, pids = start_tree(tmp, 2, ignore=True)
    leftovers += pids
    time.sleep(0.5)
    started = time.time()
    ss.stop_pid_tree(p.pid)
    p.wait(timeout=5)
    for pid in pids:
        assert gone(pid), f"pid {pid} ignored SIGTERM and stayed up"
    assert time.time() - started < 6

    # many trees in a loop
    for _ in range(8):
        p, pids = start_tree(tmp, 1)
        leftovers += pids
        ss.stop_pid_tree(p.pid)
        p.wait(timeout=5)
        assert all(gone(pid) for pid in pids)

    # pid already gone: no error, nothing else touched
    p = subprocess.Popen([sys.executable, "-c", "pass"], start_new_session=True)
    p.wait()
    ss.stop_pid_tree(p.pid)
    ss.stop_pid_tree(p.pid)
    ss.stop_pid_tree(2 ** 22 + 12345)   # a pid that does not exist
    bystander = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    ss.stop_pid_tree(2 ** 22 + 12345)
    assert bystander.poll() is None, "an unrelated process was stopped"
    bystander.kill()
    bystander.wait()

    # a process that shares this launcher's group is never signalled as a group
    me = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    ss.stop_pid_tree(me.pid)
    me.wait(timeout=5)
    assert os.getpgrp() == os.getpgid(os.getpid())   # the test itself is still here
finally:
    for pid in leftovers:
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass

print("stop tree ok")
