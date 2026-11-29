/**
 * Locate a relocatable Python for Motiq services.
 * Preference order:
 *  1. Bundled / downloaded python-build-standalone under userData/runtime
 *  2. Dev venvs (unpackaged only)
 *  3. MOTIQ_PYTHON / system python (dev only)
 *
 * Production installs must not copy .venv folders (they are not relocatable).
 */
const fs = require('fs');
const path = require('path');
const { app } = require('electron');

function runtimeRoot() {
  return path.join(app.getPath('userData'), 'runtime');
}

function bundledPython() {
  const root = runtimeRoot();
  const win = process.platform === 'win32';
  const candidates = win
    ? [path.join(root, 'python', 'python.exe'), path.join(root, 'python', 'Scripts', 'python.exe')]
    : [path.join(root, 'python', 'bin', 'python3'), path.join(root, 'python', 'bin', 'python')];
  return candidates.find((c) => fs.existsSync(c)) || null;
}

function findPython(motiqRoot, { packaged } = {}) {
  const bundled = bundledPython();
  if (bundled) return { python: bundled, source: 'runtime' };

  if (!packaged) {
    const win = process.platform === 'win32';
    const venvs = [
      win
        ? path.join(motiqRoot, 'robot_controller', '.venv', 'Scripts', 'python.exe')
        : path.join(motiqRoot, 'robot_controller', '.venv', 'bin', 'python'),
      win
        ? path.join(motiqRoot, 'computer-vision', '.venv', 'Scripts', 'python.exe')
        : path.join(motiqRoot, 'computer-vision', '.venv', 'bin', 'python'),
    ];
    for (const c of venvs) {
      if (fs.existsSync(c)) return { python: c, source: 'venv' };
    }
    if (process.env.MOTIQ_PYTHON) return { python: process.env.MOTIQ_PYTHON, source: 'env' };
    return { python: process.platform === 'win32' ? 'python' : 'python3', source: 'system' };
  }

  return { python: null, source: 'missing' };
}

function needsRuntimeDownload(packaged) {
  if (!packaged) return false;
  return !bundledPython();
}

module.exports = { runtimeRoot, bundledPython, findPython, needsRuntimeDownload };
