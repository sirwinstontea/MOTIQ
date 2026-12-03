"""Launch the configured Windows simulator and request its normal window close."""
import logging
import os
from pathlib import Path
import subprocess
import time

from .backends.robodk_sim import _port_open
from .models import ErrorCode, RobotControlError

log = logging.getLogger(__name__)


class RoboDKDesktop:
    def __init__(self, path: str, port: int):
        self.exe = Path(path).resolve()
        self.port = port
        self.process = None

    def listening(self):
        return _port_open("127.0.0.1", self.port)

    def open(self):
        if self.listening():
            return
        if not self.exe.is_file():
            raise RobotControlError(ErrorCode.CONFIG_ERROR, "RoboDK.exe was not found. Set -RoboDKPath in the MOTIQ launcher.")
        if self.process is None or self.process.poll() is not None:
            startup = subprocess.STARTUPINFO()
            startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            startup.wShowWindow = 1  # SW_SHOWNORMAL, even when the controller is hidden.
            self.process = subprocess.Popen(
                [str(self.exe), "-NEWINSTANCE", "-NOSPLASH", "-SKIPINI", f"-PORT={self.port}"],
                cwd=self.exe.parent, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL, startupinfo=startup,
            )
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline and self.process.poll() is None:
            if self.listening():
                return
            time.sleep(0.25)
        raise RobotControlError(ErrorCode.BACKEND_NOT_CONNECTED,
                                "RoboDK's API did not start. Check the RoboDK window for a startup dialog, then try again.")

    def request_close(self):
        # Match the API listener to the configured executable before messaging its window.
        env = {**os.environ, "MOTIQ_CLOSE_TARGET": str(self.exe), "MOTIQ_CLOSE_PORT": str(self.port)}
        script = r"""
$ErrorActionPreference = 'Stop'
$port = [int]$env:MOTIQ_CLOSE_PORT
$owners = @(Get-NetTCPConnection -LocalPort $port -State Listen |
    Where-Object LocalAddress -in @('127.0.0.1', '0.0.0.0', '::') |
    Select-Object -ExpandProperty OwningProcess -Unique)
if ($owners.Count -ne 1) { exit 1 }
$process = Get-Process -Id $owners[0]
if ($process.Path -ne $env:MOTIQ_CLOSE_TARGET) { exit 1 }
for ($attempt = 0; $attempt -lt 4; $attempt++) {
    $process.Refresh()
    if ($process.HasExited -or $process.CloseMainWindow()) { exit 0 }
    Start-Sleep -Milliseconds 400
}
exit 2
"""
        result = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
            env=env, capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW, timeout=12,
        )
        if result.returncode:
            log.warning("RoboDK window close returned %s: %s", result.returncode,
                        result.stderr.decode(errors="replace").strip())
            raise RobotControlError(ErrorCode.PRECONDITION_FAILED,
                                    "Could not close the verified RoboDK window. Check its dialogs or close it in RoboDK.")
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline:
            if not self.listening():
                return
            time.sleep(0.15)
