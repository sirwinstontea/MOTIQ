# installer

Builds `dist/MOTIQ-Setup.exe`, a one-click Windows installer that needs no admin rights.

**Same artifact as a GitHub Release download:** running `build.ps1` then `dist\MOTIQ-Setup.exe` is the same end-user experience as downloading `MOTIQ-Setup.exe` from Releases (install under `%LOCALAPPDATA%\Programs\MOTIQ`, shortcuts, then the setup wizard). macOS/Linux have no `.exe`; use `./motiq.sh` from the repo root for the same wizard. See the [Install](../README.md#install) section in the root README.

```powershell
git clone -b added-exe-installer-wip https://github.com/sirwinstontea/MOTIQ.git
cd MOTIQ
powershell -ExecutionPolicy Bypass -File installer\build.ps1
.\installer\dist\MOTIQ-Setup.exe
```

Build needs git, [uv](https://docs.astral.sh/uv/) and [Inno Setup](https://jrsoftware.org/isdl.php) 6.3+ (`ISCC.exe` on
PATH, in its default folder, or set `$env:ISCC`). Upload the result to a GitHub Release.

`build.ps1` does four things:

1. Stages a clean copy of the repo in `stage/`: tracked and new files, nothing gitignored, so no `.env` keys, venvs,
   `node_modules` or `.motiq`.
2. Freezes the [launcher](../launcher) into `MOTIQ.exe` with PyInstaller (no console window).
3. Adds `tools/uv.exe`, so the wizard can install Python 3.12 without anything preinstalled.
4. Compiles `motiq.iss`.

What the installer does:

- **Install:** copies everything to `%LOCALAPPDATA%\Programs\MOTIQ`, adds Start menu entries (MOTIQ, MOTIQ Settings,
  Stop MOTIQ) and a desktop shortcut, then opens MOTIQ.exe straight away. The MOTIQ setup wizard takes over from
  there. The installer has no pages of its own.
- **Upgrade:** stops a running MOTIQ first. It keeps `.motiq/` (answers and keys), the venvs, `node_modules` and the
  user's `robot-chooser/hardware.yaml` and `catalog.yaml`.
- **Uninstall:** stops MOTIQ and removes the whole folder, including venvs, downloads and saved keys.

`motiq.ico` is the Groky orb.
