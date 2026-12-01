# MOTIQ Desktop release checklist

This checklist is the release-grade proof gate for the MOTIQ desktop goal.
It separates what is already proven on the PR branch from what still requires
Windows/macOS release runners or a clean VM.

## Proven on `cursor/desktop-vision-p2-5773`

- Electron desktop UI builds with Vite (`npm run build:web`)
- Desktop CI on `2dcddb2` (GitHub run 46298157567): packaged AppImage startup, voice → skill.json, video → skill.json, and mock `pick_and_place` all SUCCEEDED. The ready line must be `ready  bridge=http://127.0.0.1:<port>`. `--backend mock` in a launch command is not enough.
- First-run wizard is **3 screens**: API key → camera → arm
- Settings contains **Objects** and **Improve accuracy**
- Voice → `skill.json` → simulated execution verified
- Video → `skill.json` → simulated execution verified
- Relocatable PBS Python downloads and bootstraps runtime packages
- Optional training pack installs on demand
- Linux AppImage builds and passes `bash desktop/scripts/smoke-appimage.sh`
- Fresh packaged Linux first-run defaults to **Mock** until the wizard saves a backend choice

## Release-runner proof still required

Pull request CI builds `MotiqSetup-*.exe` on `windows-latest` and the disk image plus zip on `macos-latest`. A green job is the build proof. A clean-machine first launch is still separate.

### Windows (`windows-latest`)
- [x] `MotiqSetup-1.0.0.exe` built by pull request CI (run 46299122592)
- [x] `latest.yml` + blockmap uploaded (artifact `motiq-windows`)
- [ ] Installer launches on a clean Windows machine with **no Python / Node / git**
- [ ] First-run wizard appears on first launch from installer
- [ ] Choosing **Mock** completes startup without RoboDK installed
- [ ] Closing MOTIQ stops local child processes

### macOS (`macos-latest`)
- [x] `.dmg` and zip built by pull request CI (run 46298727006: `MOTIQ-1.0.0-arm64.dmg`, `MOTIQ-1.0.0-arm64-mac.zip`)
- [x] `latest-mac.yml` + blockmap uploaded
- [ ] App launches on a clean macOS machine
- [ ] First-run wizard appears on first launch from DMG install

## Nice-to-have before calling the goal fully complete
- [ ] Signed Windows/macOS builds (or explicit user sign-off that unsigned is acceptable)
- [ ] A clean Windows video or screenshots proving first-run from the NSIS installer

## Commands already useful on Linux

```bash
cd desktop
npm run build:web
npm run dist:linux
bash scripts/smoke-appimage.sh
bash scripts/e2e-voice-skill.sh
bash scripts/e2e-video-skill.sh
```
