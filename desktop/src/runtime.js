/**
 * Locate / download a relocatable Python for Motiq services.
 * Preference order:
 *  1. Bundled / downloaded python-build-standalone under userData/runtime
 *  2. Dev venvs (unpackaged only)
 *  3. MOTIQ_PYTHON / system python (dev only)
 *
 * Production installs must not copy .venv folders (they are not relocatable).
 */
const fs = require('fs');
const path = require('path');
const https = require('https');
const http = require('http');
const crypto = require('crypto');
const { spawn } = require('child_process');
const { app } = require('electron');

/** Pinned astral-sh/python-build-standalone release (install_only_stripped). */
const PBS_TAG = '20261124';
const PBS_PY = '3.12.16';
const PBS_PREFIX = `https://github.com/astral-sh/python-build-standalone/releases/download/${PBS_TAG}`;

function runtimeRoot() {
  return path.join(app.getPath('userData'), 'runtime');
}

function pythonDir() {
  return path.join(runtimeRoot(), 'python');
}

function bundledPython() {
  const root = pythonDir();
  const win = process.platform === 'win32';
  const candidates = win
    ? [path.join(root, 'python.exe'), path.join(root, 'Scripts', 'python.exe')]
    : [path.join(root, 'bin', 'python3'), path.join(root, 'bin', 'python')];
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

/** Map Electron process.platform/arch → PBS target triple. */
function pbsTriple() {
  const { platform, arch } = process;
  if (platform === 'linux' && arch === 'x64') return 'x86_64-unknown-linux-gnu';
  if (platform === 'linux' && arch === 'arm64') return 'aarch64-unknown-linux-gnu';
  if (platform === 'darwin' && arch === 'arm64') return 'aarch64-apple-darwin';
  if (platform === 'darwin' && arch === 'x64') return 'x86_64-apple-darwin';
  if (platform === 'win32' && arch === 'x64') return 'x86_64-pc-windows-msvc';
  return null;
}

function archiveName(triple) {
  return `cpython-${PBS_PY}+${PBS_TAG}-${triple}-install_only_stripped.tar.gz`;
}

function downloadFile(url, dest, onProgress) {
  return new Promise((resolve, reject) => {
    const follow = (u, redirects = 0) => {
      if (redirects > 8) return reject(new Error('too many redirects'));
      const mod = String(u).startsWith('https') ? https : http;
      const req = mod.get(u, { headers: { 'User-Agent': 'MOTIQ-Desktop' } }, (res) => {
        if (res.statusCode >= 300 && res.statusCode < 400 && res.headers.location) {
          res.resume();
          return follow(res.headers.location, redirects + 1);
        }
        if (res.statusCode !== 200) {
          res.resume();
          return reject(new Error(`download HTTP ${res.statusCode}`));
        }
        const total = Number(res.headers['content-length'] || 0);
        let got = 0;
        const out = fs.createWriteStream(dest);
        res.on('data', (chunk) => {
          got += chunk.length;
          if (onProgress && total) onProgress(got / total);
        });
        res.pipe(out);
        out.on('finish', () => out.close(() => resolve(dest)));
        out.on('error', reject);
      });
      req.on('error', reject);
    };
    follow(url);
  });
}

function downloadText(url) {
  return new Promise((resolve, reject) => {
    const follow = (u, redirects = 0) => {
      if (redirects > 8) return reject(new Error('too many redirects'));
      const mod = String(u).startsWith('https') ? https : http;
      const req = mod.get(u, { headers: { 'User-Agent': 'MOTIQ-Desktop' } }, (res) => {
        if (res.statusCode >= 300 && res.statusCode < 400 && res.headers.location) {
          res.resume();
          return follow(res.headers.location, redirects + 1);
        }
        if (res.statusCode !== 200) {
          res.resume();
          return reject(new Error(`download HTTP ${res.statusCode}`));
        }
        const chunks = [];
        res.on('data', (c) => chunks.push(c));
        res.on('end', () => resolve(Buffer.concat(chunks).toString('utf8')));
        res.on('error', reject);
      });
      req.on('error', reject);
    };
    follow(url);
  });
}

function sha256File(file) {
  return new Promise((resolve, reject) => {
    const hash = crypto.createHash('sha256');
    const stream = fs.createReadStream(file);
    stream.on('data', (d) => hash.update(d));
    stream.on('error', reject);
    stream.on('end', () => resolve(hash.digest('hex')));
  });
}

async function verifyArchiveSha256(archive, name) {
  // astral-sh/python-build-standalone publishes a single SHA256SUMS file per release.
  const body = await downloadText(`${PBS_PREFIX}/SHA256SUMS`);
  const line = String(body)
    .split(/\r?\n/)
    .map((l) => l.trim())
    .find((l) => l.endsWith(` ${name}`) || l.endsWith(`\t${name}`) || l.endsWith(`  ${name}`));
  if (!line) {
    throw new Error(`SHA256SUMS has no entry for ${name}`);
  }
  const expected = line.split(/\s+/)[0].toLowerCase();
  if (!/^[a-f0-9]{64}$/.test(expected)) {
    throw new Error('invalid python runtime checksum entry');
  }
  const got = await sha256File(archive);
  if (got !== expected) {
    throw new Error(`python runtime checksum mismatch (got ${got.slice(0, 12)}…)`);
  }
}

function run(cmd, args, opts = {}) {
  return new Promise((resolve, reject) => {
    const p = spawn(cmd, args, { ...opts, stdio: ['ignore', 'pipe', 'pipe'] });
    let err = '';
    p.stderr.on('data', (d) => {
      err += String(d);
    });
    p.on('error', reject);
    p.on('close', (code) => {
      if (code === 0) resolve();
      else reject(new Error(`${cmd} exited ${code}: ${err.slice(0, 400)}`));
    });
  });
}

/**
 * Download + extract python-build-standalone into userData/runtime/python.
 * @param {{ onStatus?: (s: string) => void, onProgress?: (f: number) => void }} [hooks]
 * @returns {Promise<string>} path to python executable
 */
async function ensureRuntime(hooks = {}) {
  const existing = bundledPython();
  if (existing) return existing;

  const triple = pbsTriple();
  if (!triple) {
    throw new Error(`Unsupported platform for relocatable Python: ${process.platform}/${process.arch}`);
  }

  const root = runtimeRoot();
  const destDir = pythonDir();
  const tmpDir = path.join(root, 'tmp');
  fs.mkdirSync(tmpDir, { recursive: true });

  const name = archiveName(triple);
  const url = `${PBS_PREFIX}/${name}`;
  const archive = path.join(tmpDir, name);

  hooks.onStatus?.(`Downloading Python ${PBS_PY}…`);
  // Resume: keep a partial file if length matches? Prefer re-download into .part then rename.
  const part = `${archive}.part`;
  await downloadFile(url, part, hooks.onProgress);
  fs.renameSync(part, archive);

  hooks.onStatus?.('Verifying Python runtime…');
  await verifyArchiveSha256(archive, name);

  hooks.onStatus?.('Extracting Python runtime…');
  // Archives unpack to a top-level `python/` directory.
  if (fs.existsSync(destDir)) {
    fs.rmSync(destDir, { recursive: true, force: true });
  }
  try {
    fs.unlinkSync(trainingMarker());
  } catch {
    /* ignore */
  }
  fs.mkdirSync(root, { recursive: true });
  if (process.platform === 'win32') {
    // Windows 10+ ships tar.exe that understands gzip.
    await run('tar', ['-xzf', archive, '-C', root]);
  } else {
    await run('tar', ['-xzf', archive, '-C', root]);
  }

  try {
    fs.unlinkSync(archive);
  } catch {
    /* ignore */
  }

  const py = bundledPython();
  if (!py) throw new Error('Python runtime extracted but binary not found');
  hooks.onStatus?.('Python runtime ready');
  return py;
}

/**
 * Install Motiq service deps into the relocatable runtime (packaged first run).
 * Non-editable installs only — AppImage / .app resource trees are often read-only,
 * so `pip install -e` cannot write egg-info there.
 */
async function bootstrapRuntimePackages(python, motiqRoot, onStatus) {
  const marker = path.join(runtimeRoot(), '.pkgs-ok');
  if (fs.existsSync(marker)) return;

  onStatus?.('Installing Motiq Python packages…');
  const pip = async (args) => run(python, ['-m', 'pip', ...args]);
  await pip(['install', '--upgrade', 'pip', 'setuptools', 'wheel']);

  const rc = path.join(motiqRoot, 'robot_controller');
  if (fs.existsSync(path.join(rc, 'pyproject.toml'))) {
    // Path install (not -e): copies into the writable runtime site-packages.
    await pip(['install', `${rc}[api,objects]`]);
  }
  // robot-chooser is imported via cwd on the stack launcher (no setuptools package).
  // Slim CV/teach deps (no torch). Packaged builds ship this next to start_stack.py;
  // unpackaged may still have it under desktop/.
  const reqCandidates = [
    path.join(motiqRoot, 'requirements-runtime.txt'),
    path.join(motiqRoot, 'desktop', 'requirements-runtime.txt'),
  ];
  const req = reqCandidates.find((p) => fs.existsSync(p));
  if (req) {
    await pip(['install', '-r', req]);
  }

  fs.writeFileSync(marker, new Date().toISOString());
  onStatus?.('Python packages ready');
}

function trainingMarker() {
  return path.join(runtimeRoot(), '.training-ok');
}

async function pythonImports(python, modules) {
  const code = [
    'import importlib.util',
    `mods = ${JSON.stringify(modules)}`,
    'missing = [m for m in mods if importlib.util.find_spec(m) is None]',
    'raise SystemExit(1 if missing else 0)',
  ].join('\n');
  await run(python, ['-c', code]);
}

async function hasTrainingPack(python) {
  if (!fs.existsSync(trainingMarker())) return false;
  if (!python || !fs.existsSync(python)) return false;
  try {
    await pythonImports(python, ['torch', 'ultralytics']);
    return true;
  } catch {
    return false;
  }
}

/**
 * Optional PyTorch / Ultralytics pack (several GB). Only when the user starts training
 * ("Improve accuracy"). Fail closed if the requirements file is missing.
 * @param {string} python
 * @param {string} motiqRoot
 * @param {{ onStatus?: (s: string) => void }} [hooks]
 */
async function ensureTrainingPack(python, motiqRoot, hooks = {}) {
  if (await hasTrainingPack(python)) {
    hooks.onStatus?.('Training pack already installed');
    return { ok: true, already: true };
  }
  if (!python || !fs.existsSync(python)) {
    throw new Error('Python runtime required before installing the training pack');
  }
  const reqCandidates = [
    path.join(motiqRoot, 'requirements-training.txt'),
    path.join(motiqRoot, 'desktop', 'requirements-training.txt'),
  ];
  const req = reqCandidates.find((p) => fs.existsSync(p));
  if (!req) {
    throw new Error('requirements-training.txt missing from the Motiq install');
  }

  hooks.onStatus?.('Downloading training pack (PyTorch)… this can take several minutes');
  const pip = async (args) => run(python, ['-m', 'pip', ...args]);
  await pip(['install', '--upgrade', 'pip', 'setuptools', 'wheel']);
  await pip(['install', '-r', req]);

  fs.writeFileSync(
    trainingMarker(),
    JSON.stringify({ at: new Date().toISOString(), req: path.basename(req) }, null, 2),
  );
  hooks.onStatus?.('Training pack ready');
  return { ok: true, already: false };
}

module.exports = {
  runtimeRoot,
  bundledPython,
  findPython,
  needsRuntimeDownload,
  ensureRuntime,
  bootstrapRuntimePackages,
  hasTrainingPack,
  ensureTrainingPack,
  pbsTriple,
  PBS_TAG,
  PBS_PY,
};
