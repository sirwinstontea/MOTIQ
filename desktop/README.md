# MOTIQ Desktop

Installable workstation for Windows, macOS and Linux. Runs the Motiq UI and the local stack (bridge, vision **inference**, teach, controller, robot-chooser) on **your PC**. A new install runs **Mock** until you pick RoboDK in the first-run wizard.

Unsigned builds for now (SmartScreen / Gatekeeper may warn).

## What you get

1. **Install Motiq** — `.exe` / `.dmg` / AppImage via `electron-builder` (see below).
2. **Your objects** — Settings → Objects: name items for YOLO-World (no training required). Optional Colab ONNX later.
3. **Any RoboDK arm** — Robots → **Import RoboDK**: pick a `.robot` / `.rdk`; Motiq fits the demo cell and marks the arm READY for `robodk_sim`.
4. **Voice / video → sim** — Talk or Show Motion. The task runs in Mock or RoboDK and is saved as a skill.

CV **training** is **not** installed (use Colab notebooks under `computer-vision/training/` if you want a fine-tuned detector).

## You must provide

| Dependency | Required? | Notes |
|---|---|---|
| **RoboDK** | Optional | Only if you choose RoboDK in the wizard. Leave it running (API `:20500`). Linux: `robot_controller/docs/ROBODK_LINUX_SETUP.md` |
| **xAI / OpenRouter API key** | For voice / teach LLM | First-run wizard |
| **Python 3.10–3.12 + venvs** | Dev / unpackaged | `robot_controller/.venv`, `computer-vision/.venv`. Packaged builds download [python-build-standalone](https://github.com/astral-sh/python-build-standalone) on first run and install slim deps from `desktop/requirements-runtime.txt` |
| **RoboDK `.robot` / library station** | To import “any” arm | Must already be on disk / in RoboDK |
| **Webcam / RealSense** | Optional | First-run camera mode; synthetic works without a camera |
| **Labeled dataset + Colab** | Optional | Only to replace open-vocab with a custom ONNX |

A real arm moves only after you approve it. RoboDK checks the move and drives the arm. Mock and RoboDK simulation do not ask for that approval.

## Develop

```bash
# 1. Create venvs (once) — for local/dev only. Packaged builds will ship a relocatable Python (P3).
cd robot_controller && python3 -m venv .venv && .venv/bin/pip install -e ".[dev]" && cd ..
python3 computer-vision-to-app/run.py setup   # or computer-vision/setup.sh

# 2. Desktop shell (Vite React UI — end users never run Expo/Metro)
cd desktop && npm install
npm run build:web            # Vite → renderer/
npm start                    # starts stack + Electron
# UI hot reload: npm run dev:ui  then MOTIQ_UI_URL=http://127.0.0.1:5173 npm start
```

`groky-app/` still lists Expo packages for optional mobile/dev; the desktop Vite build aliases them to `desktop/ui/shims/*` so the installed app does not need Expo.

Cross-platform stack without Electron:

```bash
BRIDGE_KEY=dev-secret-key BACKEND=mock VISION_MODE=synthetic \
  python3 desktop/scripts/start_stack.py
# Prefer BACKEND=mock when RoboDK is not installed; use robodk_sim when it is.
```

## Download (Discord-style)

1. Get the latest **MotiqSetup.exe** / **.dmg** / **AppImage** from [GitHub Releases](https://github.com/sirwinstontea/MOTIQ/releases).
2. Double-click to install (Windows: per-user NSIS, no admin) and open Motiq.
3. Finish the ≤3-screen first-run wizard (API key → camera → arm). Motiq downloads a relocatable Python on first launch.

No ports, terminals, Node, or `.env` files for end users.

## Build installers (unsigned)

```bash
cd desktop
npm install
npm run build:web    # Vite React UI → renderer/ (no Expo)
npm run dist:win     # MotiqSetup-*.exe (per-user, no elevation)
npm run dist:mac     # .dmg
npm run dist:linux   # AppImage
bash scripts/smoke-appimage.sh   # packaged Linux smoke with a fresh profile
bash scripts/smoke-appimage-e2e.sh   # packaged Linux voice/video → skill → sim smoke
```

CI: push a `v*` tag to publish installers, or run **Actions → Desktop release → Run workflow** for a smoke build (artifacts only; leave Publish unchecked). Packaged apps check GitHub Releases for updates via `electron-updater` (unsigned builds may still need OS trust to install).

Installer does not leave training notebooks or Metro on the machine. Packaged trees **exclude** `.env` / `.env.*` and **exclude** `.venv` (venvs are not relocatable). On first packaged launch Motiq downloads a pinned **python-build-standalone** CPython into `userData/runtime` and bootstraps slim **core** packages (no torch). **Improve accuracy** (Objects) downloads the optional training pack (PyTorch / Ultralytics) into that same runtime. The desktop stack binds vision, teach, chooser, controller and bridge to **127.0.0.1** only; quitting Motiq waits for those processes to exit.

## Import any RoboDK arm (CLI)

```bash
# RoboDK must be running
cd robot-chooser
../robot_controller/.venv/bin/python -m robot_chooser import-robot \
  --source ../UR3e.rdk --brand "Universal Robots" --model UR3e --select
```

Or from the app: **Robots → Import RoboDK**.

## Limits (honest)

- Simulation only for general “any robot” claims.
- Auto-layout may fail for odd kinematics; Motiq reports `LAYOUT_FAILED` instead of silently using UR5e.
- App 2D preview remains a UR-shaped sketch; trust RoboDK for reach.
- Picks still use taught targets (demo cell), not live camera XYZ.
