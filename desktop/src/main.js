/**
 * MOTIQ desktop shell: supervisor for local Python services + Vite React UI.
 * Unsigned Electron build — SmartScreen / Gatekeeper may warn.
 */
const { app, BrowserWindow, dialog, ipcMain, shell } = require('electron');
const path = require('path');
const fs = require('fs');
const crypto = require('crypto');
const { spawn } = require('child_process');
const Store = require('electron-store');
const { allocateServicePorts } = require('./ports');
const { saveApiKey, loadApiKey } = require('./secrets');
const { startXaiProxy, voiceFieldsForRenderer } = require('./xaiProxy');
const { pushVoiceKey } = require('./voiceKey');
const {
  findPython,
  needsRuntimeDownload,
  ensureRuntime,
  bootstrapRuntimePackages,
  hasTrainingPack,
  ensureTrainingPack,
} = require('./runtime');
const { keepStatusOnUpdaterMiss, shouldRestartStack, holdStack, stackSettled, selectedArmModel } = require('./stackPolicy');

const store = new Store({ name: 'motiq-config' });
let mainWindow = null;
/** @type {import('child_process').ChildProcess | null} */
let stackProc = null;
let stackStopping = null;
/** @type {{ bridge: number, controller: number, vision: number, teach: number, chooser: number } | null} */
let ports = null;
let sessionToken = crypto.randomBytes(24).toString('hex');
let voiceProxy = null;
let statusText = 'Starting…';
let stackRestarts = 0;
let stackHeld = false;

function motiqRoot() {
  if (app.isPackaged) {
    return path.join(process.resourcesPath, 'motiq');
  }
  return path.resolve(__dirname, '..', '..');
}

function ensureBridgeKey() {
  let key = store.get('bridgeKey');
  if (!key || String(key).length < 8) {
    key = crypto.randomBytes(16).toString('hex');
    store.set('bridgeKey', key);
  }
  return key;
}

function voiceKeyFile() {
  return path.join(app.getPath('userData'), 'xai-key');
}

function writeVoiceKeyFile(key) {
  const file = voiceKeyFile();
  fs.mkdirSync(path.dirname(file), { recursive: true });
  const tmp = `${file}.tmp`;
  fs.writeFileSync(tmp, String(key || ''), { mode: 0o600 });
  try {
    fs.chmodSync(tmp, 0o600);
  } catch (_) {}
  fs.renameSync(tmp, file);
  try {
    fs.chmodSync(file, 0o600);
  } catch (_) {}
  return file;
}

function setStatus(text) {
  statusText = text;
  if (mainWindow && !mainWindow.isDestroyed()) {
    mainWindow.webContents.send('motiq:status', text);
  }
}

function configuredBackend() {
  // Fresh installs should not boot into a broken RoboDK-required state before the wizard runs.
  // Default to Mock until first-run saves an explicit choice.
  if (!store.get('firstRunComplete')) return 'mock';
  return store.get('backend', 'robodk_sim') === 'mock' ? 'mock' : 'robodk_sim';
}

function parseStackStatus(line) {
  const m = String(line).match(/\[stack\] status:\s*(.+)$/);
  if (!m) return;
  const text = m[1].trim();
  if (text === 'Ready') stackRestarts = 0;
  if (holdStack(text)) stackHeld = true;
  setStatus(text);
}

async function ensurePorts() {
  if (!ports) ports = await allocateServicePorts();
  return ports;
}

async function startStack() {
  if (stackProc || stackStopping) return;
  const root = motiqRoot();
  const key = ensureBridgeKey();
  const script = app.isPackaged
    ? path.join(root, 'start_stack.py')
    : path.join(__dirname, '..', 'scripts', 'start_stack.py');

  if (needsRuntimeDownload(app.isPackaged)) {
    try {
      setStatus('Preparing Motiq…');
      await ensureRuntime({
        onStatus: setStatus,
        onProgress: (f) => setStatus(`Preparing Motiq… ${Math.round(f * 100)}%`),
      });
      const py = findPython(root, { packaged: true }).python;
      if (py) {
        await bootstrapRuntimePackages(py, root, setStatus);
      }
    } catch (err) {
      console.error('[runtime] download', err);
      setStatus('Setup could not finish');
      dialog.showErrorBox('MOTIQ', 'Motiq could not finish setup. Check the network and open Motiq again.');
      return;
    }
  } else if (app.isPackaged) {
    const py = findPython(root, { packaged: true }).python;
    if (py) {
      try {
        await bootstrapRuntimePackages(py, root, setStatus);
      } catch (err) {
        console.error('[runtime] package bootstrap', err);
        setStatus('Setup could not finish');
      }
    }
  }

  const found = findPython(root, { packaged: app.isPackaged });
  if (!found.python) {
    setStatus('Motiq could not start');
    dialog.showErrorBox('MOTIQ', 'Motiq is not ready yet. Open it again.');
    return;
  }
  if (!fs.existsSync(script)) {
    console.error('[stack] missing launcher', script);
    setStatus('Motiq could not start');
    dialog.showErrorBox('MOTIQ', 'Motiq could not start. Open it again.');
    return;
  }

  const p = await ensurePorts();
  sessionToken = crypto.randomBytes(24).toString('hex');
  store.set('sessionToken', sessionToken);
  const backend = configuredBackend();
  const visionMode = store.get('visionMode', 'synthetic');
  const xai = loadApiKey(store);
  const keyPath = writeVoiceKeyFile(xai);

  const env = {
    ...process.env,
    MOTIQ_ROOT: root,
    // Bundled tree for non-editable site-packages installs (objects/, config/, runs/).
    MOTIQ_ROBOT_CONTROLLER: path.join(root, 'robot_controller'),
    MOTIQ_PYTHON: found.python,
    MOTIQ_SESSION_TOKEN: sessionToken,
    BRIDGE_KEY: key,
    BRIDGE_PORT: String(p.bridge),
    CTRL_PORT: String(p.controller),
    VISION_PORT: String(p.vision),
    TEACH_PORT: String(p.teach),
    CHOOSER_PORT: String(p.chooser),
    BACKEND: backend === 'mock' ? 'mock' : 'robodk_sim',
    VISION_MODE: visionMode,
    MOTIQ_XAI_KEY_FILE: keyPath,
    PYTHONUNBUFFERED: '1',
  };
  if (xai) {
    // Teach and the planner read this in the child process. The window does not.
    env.XAI_API_KEY = xai;
  }

  stackHeld = false;
  setStatus('Starting Motiq…');
  const proc = spawn(found.python, [script], { cwd: root, env, stdio: ['ignore', 'pipe', 'pipe'] });
  stackProc = proc;
  proc.stdout.on('data', (d) => {
    const line = String(d).trimEnd();
    console.log(line);
    parseStackStatus(line);
  });
  proc.stderr.on('data', (d) => {
    const line = String(d).trimEnd();
    console.error(line);
    parseStackStatus(line);
  });
  proc.on('error', (err) => {
    console.error('[stack] spawn error', err);
    if (stackProc === proc) stackProc = null;
    setStatus('Motiq could not start');
    dialog.showErrorBox('MOTIQ', 'Motiq could not start. Open it again.');
  });
  proc.on('exit', (code) => {
    console.log('[stack] exited', code);
    if (stackProc === proc) stackProc = null;
    if (stackStopping || quitting) return;
    if (shouldRestartStack({ quitting, stopping: false, restarts: stackRestarts, held: stackHeld })) {
      stackRestarts += 1;
      setStatus('Motiq stopped. Starting it again…');
      setTimeout(() => {
        if (!quitting && !stackProc && !stackStopping) startStack();
      }, 500);
      return;
    }
    setStatus('Motiq stopped');
  });
  // Ports and the session are new. The window must hear them or it keeps calling the old stack.
  await pushConfigToRenderer();
}

function stopStack() {
  const proc = stackProc;
  if (!proc && !stackStopping) return Promise.resolve();
  if (stackStopping) return stackStopping;

  setStatus('Stopping…');
  stackStopping = new Promise((resolve) => {
    const finish = () => {
      if (stackProc === proc) stackProc = null;
      stackStopping = null;
      ports = null; // re-allocate next start
      resolve();
    };
    if (!proc) {
      finish();
      return;
    }
    const onExit = () => {
      clearTimeout(timer);
      finish();
    };
    const timer = setTimeout(() => {
      try {
        proc.kill('SIGKILL');
      } catch (_) {}
      finish();
    }, 8000);
    proc.once('exit', onExit);
    try {
      if (process.platform === 'win32') {
        spawn('taskkill', ['/pid', String(proc.pid), '/T', '/F']);
      } else {
        try {
          process.kill(-proc.pid, 'SIGTERM');
        } catch (_) {
          proc.kill('SIGTERM');
        }
      }
    } catch (_) {
      try {
        proc.kill('SIGTERM');
      } catch (__) {
        finish();
      }
    }
  });
  return stackStopping;
}

async function restartStack() {
  await stopStack();
  await new Promise((r) => setTimeout(r, 750));
  await startStack();
}

function waitForStackStatus(timeoutMs = 180000) {
  const start = Date.now();
  return new Promise((resolve) => {
    const tick = () => {
      if (stackSettled(statusText) || Date.now() - start >= timeoutMs) {
        resolve(statusText);
        return;
      }
      setTimeout(tick, 200);
    };
    tick();
  });
}

function uiUrl() {
  const renderer = path.join(__dirname, '..', 'renderer', 'index.html');
  if (fs.existsSync(renderer)) {
    return { type: 'file', path: renderer };
  }
  return { type: 'url', path: process.env.MOTIQ_UI_URL || 'http://127.0.0.1:5173' };
}

function injectDesktopConfig() {
  const key = ensureBridgeKey();
  const xai = loadApiKey(store);
  const p = ports || {
    bridge: 8080,
    controller: 8765,
    vision: 8000,
    teach: 8001,
    chooser: 8771,
  };
  return {
    // Keep EXPO_PUBLIC_* keys until the UI migrates fully off that naming.
    EXPO_PUBLIC_ARM_URL: `http://127.0.0.1:${p.bridge}`,
    EXPO_PUBLIC_BRIDGE_KEY: key,
    EXPO_PUBLIC_VISION_SERVER: `http://127.0.0.1:${p.vision}`,
    EXPO_PUBLIC_TEACH_SERVER: `http://127.0.0.1:${p.teach}`,
    EXPO_PUBLIC_CHOOSER_URL: `http://127.0.0.1:${p.chooser}`,
    ...voiceFieldsForRenderer({ hasKey: Boolean(xai), proxyUrl: voiceProxy ? voiceProxy.url : '' }),
    EXPO_PUBLIC_VISION_SOURCES: 'arm,webcam',
    MOTIQ_DESKTOP: '1',
    MOTIQ_BACKEND: configuredBackend(),
    MOTIQ_SESSION_TOKEN: sessionToken,
    MOTIQ_STATUS: statusText,
    MOTIQ_PORTS: p,
    MOTIQ_ARM_MODEL: selectedArmFromDisk(),
  };
}

function selectedArmFromDisk() {
  try {
    const file = path.join(motiqRoot(), 'robot_controller', 'config', 'selection.yaml');
    return selectedArmModel(fs.readFileSync(file, 'utf8'));
  } catch {
    return '';
  }
}

function pushConfigToRenderer() {
  if (!mainWindow || mainWindow.isDestroyed()) return;
  const cfg = injectDesktopConfig();
  return mainWindow.webContents.executeJavaScript(
    `window.__MOTIQ_DESKTOP__ = ${JSON.stringify(cfg)};
     window.dispatchEvent(new Event('motiq-desktop-config'));`,
  );
}

async function createWindow() {
  mainWindow = new BrowserWindow({
    width: 1280,
    height: 800,
    minWidth: 960,
    minHeight: 640,
    title: 'MOTIQ',
    backgroundColor: '#04112b',
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
    },
  });

  mainWindow.webContents.on('did-finish-load', () => {
    pushConfigToRenderer();
  });

  const target = uiUrl();
  if (target.type === 'file') {
    await mainWindow.loadFile(target.path);
  } else {
    try {
      await mainWindow.loadURL(target.path);
    } catch (e) {
      const html = `<html><body style="font-family:system-ui;padding:2rem;background:#04112b;color:#e8eefc">
        <h1>MOTIQ</h1>
        <p>UI bundle not built yet. Run <code>npm run build:web</code> in desktop/, or <code>npm run dev:ui</code> for Vite on :5173.</p>
        <p>${String(e.message || e)}</p>
        <p>Local stack is starting with loopback backends. Configure your API key in the first-run wizard.</p>
      </body></html>`;
      await mainWindow.loadURL('data:text/html;charset=utf-8,' + encodeURIComponent(html));
    }
  }
  await pushConfigToRenderer();
}

ipcMain.handle('motiq:get-config', () => ({
  ...injectDesktopConfig(),
  firstRunComplete: !!store.get('firstRunComplete'),
  backend: configuredBackend(),
  visionMode: store.get('visionMode', 'synthetic'),
  status: statusText,
  robodkHint: 'Start RoboDK',
}));

ipcMain.handle('motiq:get-status', () => statusText);

ipcMain.handle('motiq:restart-services', async () => {
  await restartStack();
  const status = await waitForStackStatus();
  await pushConfigToRenderer();
  return { ok: status === 'Ready', status };
});

ipcMain.handle('motiq:set-backend', async (_e, backend) => {
  const next = backend === 'mock' || backend === 'robodk_sim' ? backend : '';
  if (!next) return { ok: false, error: 'backend must be mock or robodk_sim' };
  store.set('backend', next);
  await restartStack();
  const status = await waitForStackStatus();
  await pushConfigToRenderer();
  return { ok: status === 'Ready', backend: next, status };
});

ipcMain.handle('motiq:set-api-key', async (_e, value) => {
  const text = String(value ?? '').trim();
  if (text.length > 512) return { ok: false, error: 'That key is too long.' };
  saveApiKey(store, text);
  writeVoiceKeyFile(text);
  // The proxy reads the key on the next call. Teach swaps its planner in place.
  // The key file is what a restarted teach or vision process reads.
  // Restarting here would stop the arm, the camera, and the bridge.
  let teachUpdated = false;
  if (ports && sessionToken) {
    const pushed = await pushVoiceKey({ port: ports.teach, session: sessionToken, key: text });
    teachUpdated = pushed.ok;
  }
  const cfg = injectDesktopConfig();
  await pushConfigToRenderer();
  return { ok: true, hasKey: Boolean(loadApiKey(store)), teachUpdated, cfg };
});

ipcMain.handle('motiq:save-first-run', async (_e, payload) => {
  if (payload?.xaiApiKey) saveApiKey(store, payload.xaiApiKey);
  if (payload?.backend) store.set('backend', payload.backend === 'mock' ? 'mock' : 'robodk_sim');
  if (payload?.visionMode) store.set('visionMode', payload.visionMode);
  store.set('firstRunComplete', true);
  await restartStack();
  await waitForStackStatus();
  const cfg = injectDesktopConfig();
  await pushConfigToRenderer();
  return cfg;
});

ipcMain.handle('motiq:pick-robot-file', async () => {
  const r = await dialog.showOpenDialog(mainWindow, {
    title: 'Import RoboDK robot',
    filters: [{ name: 'RoboDK', extensions: ['robot', 'rdk'] }],
    properties: ['openFile'],
  });
  if (r.canceled || !r.filePaths[0]) return null;
  return r.filePaths[0];
});

ipcMain.handle('motiq:open-external', (_e, url) => {
  if (typeof url === 'string' && /^https?:/i.test(url)) shell.openExternal(url);
});

ipcMain.handle('motiq:export-diagnostics', async () => {
  const r = await dialog.showSaveDialog(mainWindow, {
    title: 'Export diagnostics',
    defaultPath: 'motiq-diagnostics.json',
    filters: [{ name: 'JSON', extensions: ['json'] }],
  });
  if (r.canceled || !r.filePath) return null;
  const found = findPython(motiqRoot(), { packaged: app.isPackaged });
  const payload = {
    at: new Date().toISOString(),
    status: statusText,
    ports,
    backend: store.get('backend', 'robodk_sim'),
    visionMode: store.get('visionMode', 'synthetic'),
    firstRunComplete: !!store.get('firstRunComplete'),
    hasApiKey: Boolean(loadApiKey(store)),
    packaged: app.isPackaged,
    trainingPack: await hasTrainingPack(found.python),
  };
  fs.writeFileSync(r.filePath, JSON.stringify(payload, null, 2));
  return r.filePath;
});

ipcMain.handle('motiq:training-pack-status', async () => {
  const found = findPython(motiqRoot(), { packaged: app.isPackaged });
  return { installed: await hasTrainingPack(found.python) };
});

ipcMain.handle('motiq:ensure-training-pack', async () => {
  const root = motiqRoot();
  const found = findPython(root, { packaged: app.isPackaged });
  if (!found.python) {
    return { ok: false, error: 'Motiq is not ready yet. Open it again.' };
  }
  try {
    // Packaged trees always use the relocatable runtime; unpackaged may use a venv.
    if (app.isPackaged || found.source === 'runtime') {
      await bootstrapRuntimePackages(found.python, root, setStatus);
    }
    const result = await ensureTrainingPack(found.python, root, { onStatus: setStatus });
    return { ok: true, ...result };
  } catch (err) {
    console.error('[runtime] training pack', err);
    setStatus('Training pack install failed');
    return { ok: false, error: 'The training pack could not be installed.' };
  }
});

let quitting = false;

function isNoPublishedReleaseError(err) {
  const msg = String((err && err.message) || err || '');
  return /No published versions on GitHub/i.test(msg);
}

function updaterLogger(method, value) {
  if (isNoPublishedReleaseError(value)) return;
  const msg = value && value.stack ? value.stack : value;
  console[method]('[updater]', msg);
}

function setupAutoUpdater() {
  if (!app.isPackaged) return;
  try {
    // Unsigned builds still check GitHub Releases; install may need user confirmation / OS trust.
    const { autoUpdater } = require('electron-updater');
    autoUpdater.autoDownload = false;
    autoUpdater.logger = {
      info: (msg) => updaterLogger('log', msg),
      warn: (msg) => updaterLogger('warn', msg),
      error: (msg) => updaterLogger('error', msg),
      debug: () => {},
    };
    autoUpdater.on('update-available', (info) => {
      setStatus(`Update available: ${info.version}`);
    });
    autoUpdater.on('error', (err) => {
      if (isNoPublishedReleaseError(err)) return;
      console.warn('[updater]', err && err.message ? err.message : err);
    });
    autoUpdater.checkForUpdates().catch((err) => {
      // No release yet. Do not replace "Preparing Motiq…" or "Starting the camera..." with Ready.
      if (isNoPublishedReleaseError(err)) {
        setStatus(keepStatusOnUpdaterMiss(statusText));
        return;
      }
      console.warn('[updater] check skipped', err && err.message ? err.message : err);
    });
  } catch (err) {
    console.warn('[updater] not available', err && err.message ? err.message : err);
  }
}

app.whenReady().then(async () => {
  await ensurePorts();
  try {
    voiceProxy = await startXaiProxy({
      getKey: () => loadApiKey(store),
      getBridgeKey: () => ensureBridgeKey(),
      getSession: () => sessionToken,
    });
  } catch (err) {
    console.error('[voice] proxy failed', err && err.message ? err.message : err);
    voiceProxy = null;
  }
  await startStack();
  await createWindow();
  setupAutoUpdater();
  app.on('activate', () => {
    startStack();
    if (BrowserWindow.getAllWindows().length === 0) createWindow();
  });
});

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') app.quit();
});

app.on('before-quit', (e) => {
  if (quitting) return;
  e.preventDefault();
  quitting = true;
  stopStack()
    .finally(() => (voiceProxy ? voiceProxy.close() : null))
    .finally(() => {
      app.exit(0);
    });
});
