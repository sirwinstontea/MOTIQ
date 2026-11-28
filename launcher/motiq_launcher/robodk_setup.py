"""Installing RoboDK for the user. RoboDK's installer sits behind a sign-up form on robodk.com, so MOTIQ can't
fetch it by itself: it opens the download page, waits for a *new* installer to land in Downloads, verifies the
Authenticode publisher, asks the user to confirm the exact file, then runs it elevated (/S)."""
from __future__ import annotations

import ctypes
import os
import re
import subprocess
import threading
import time
import webbrowser
from pathlib import Path

from . import detect, paths

DOWNLOAD_PAGE = "https://robodk.com/download"
WAIT_DOWNLOAD_S = 30 * 60
WAIT_INSTALL_S = 20 * 60
# Official installer names look like RoboDK-Win64.exe / RoboDK-Windows.exe — not any *robodk*.exe.
_INSTALLER_NAME = re.compile(r"^robodk.*\.exe$", re.I)
# Authenticode Subject should mention RoboDK (publisher string varies by build).
_PUBLISHER_OK = re.compile(r"robodk", re.I)


def _downloads() -> Path:
    return Path.home() / "Downloads"


def find_installer(newer_than: float) -> Path | None:
    """Newest finished RoboDK installer in Downloads that appeared after newer_than.

    Ignores browser partials (.crdownload/.part) via the *.exe glob, and never returns a pre-existing file.
    """
    d = _downloads()
    if not d.is_dir():
        return None
    found = [
        p for p in d.glob("*.exe")
        if _INSTALLER_NAME.match(p.name) and p.stat().st_mtime >= newer_than
    ]
    return max(found, key=lambda p: p.stat().st_mtime) if found else None


def _authenticode_ok(exe: Path) -> tuple[bool, str]:
    """Require a Valid Authenticode signature whose publisher mentions RoboDK. Windows only."""
    if not paths.WIN:
        return False, "RoboDK auto-install is only available on Windows."
    ps = (
        "$s = Get-AuthenticodeSignature -LiteralPath $env:MOTIQ_RDK_EXE; "
        "Write-Output $s.Status; Write-Output ($s.SignerCertificate.Subject)"
    )
    try:
        env = os.environ.copy()
        env["MOTIQ_RDK_EXE"] = str(exe)
        r = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
            capture_output=True, text=True, timeout=60, env=env,
        )
    except (OSError, subprocess.TimeoutExpired) as e:
        return False, f"Could not check the installer signature ({e})."
    lines = [ln.strip() for ln in (r.stdout or "").splitlines() if ln.strip()]
    status = lines[0] if lines else ""
    subject = lines[1] if len(lines) > 1 else ""
    if status != "Valid":
        return False, f"Installer signature is not Valid (status={status or 'unknown'}). Run it yourself from Downloads."
    if not _PUBLISHER_OK.search(subject or ""):
        return False, f"Installer publisher is not RoboDK ({subject or 'unknown'}). Refusing to run it elevated."
    return True, subject


def _run_elevated(exe: Path, args: str) -> bool:
    """RoboDK installs to C:\\RoboDK, which needs admin: ask Windows (UAC prompt) to run the installer."""
    if not paths.WIN:
        return False
    rc = ctypes.windll.shell32.ShellExecuteW(None, "runas", str(exe), args, str(exe.parent), 1)
    return rc > 32          # ShellExecute returns > 32 on success; the user declining UAC gives an error code


class RoboDKInstall:
    def __init__(self):
        # idle | downloading | confirm | installing | done | failed
        self.state = "idle"
        self.message = ""
        self.path = ""          # absolute path pending confirmation
        self.lock = threading.Lock()
        self._started = 0.0

    def snapshot(self) -> dict:
        return {"state": self.state, "message": self.message, "path": self.path,
                "name": Path(self.path).name if self.path else ""}

    def start(self) -> dict:
        """Open the official download page and wait for a *new* installer; never auto-elevate."""
        with self.lock:
            if detect.robodk():
                self.state, self.message, self.path = "done", "RoboDK is installed.", ""
                return self.snapshot()
            if self.state in ("downloading", "installing"):
                return self.snapshot()
            self.state, self.message, self.path = "downloading", "", ""
            self._started = time.time()
        threading.Thread(target=self._wait_download, daemon=True).start()
        return self.snapshot()

    def confirm(self) -> dict:
        """User confirmed the exact Downloads file: verify signature, then elevate."""
        with self.lock:
            if self.state != "confirm" or not self.path:
                return self.snapshot()
            exe = Path(self.path)
            self.state, self.message = "installing", f"Checking {exe.name}, then installing. Click Yes if Windows asks."
        threading.Thread(target=self._install, args=(exe,), daemon=True).start()
        return self.snapshot()

    def _wait_download(self) -> None:
        try:
            # Always open the official page — never reuse a leftover Downloads exe.
            self.message = "Download RoboDK in your browser. MOTIQ will ask before installing it."
            webbrowser.open(DOWNLOAD_PAGE)
            end = time.time() + WAIT_DOWNLOAD_S
            exe = None
            while time.time() < end:
                time.sleep(2)
                exe = find_installer(self._started)
                if exe:
                    time.sleep(3)    # let the browser finish renaming / scanning the file
                    if find_installer(self._started) == exe:
                        break
                    exe = None
            if not exe:
                raise RuntimeError("No new RoboDK download arrived in your Downloads folder.")
            ok, detail = _authenticode_ok(exe)
            if not ok:
                raise RuntimeError(detail)
            with self.lock:
                self.path = str(exe.resolve())
                self.state = "confirm"
                self.message = f"Found {exe.name} (signed by RoboDK). Confirm to install it."
        except Exception as e:  # shown on the review screen
            with self.lock:
                self.state, self.message, self.path = "failed", str(e), ""

    def _install(self, exe: Path) -> None:
        try:
            ok, detail = _authenticode_ok(exe)
            if not ok:
                raise RuntimeError(detail)
            if not _run_elevated(exe, "/S"):
                raise RuntimeError("Windows didn't start the RoboDK installer (permission declined?).")
            end = time.time() + WAIT_INSTALL_S
            while time.time() < end:
                if detect.robodk():
                    with self.lock:
                        self.state, self.message, self.path = "done", "RoboDK is installed.", ""
                    return
                time.sleep(3)
            raise RuntimeError("The RoboDK installer didn't finish. Run it from Downloads, then try again.")
        except Exception as e:
            with self.lock:
                self.state, self.message = "failed", str(e)
