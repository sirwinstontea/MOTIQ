/**
 * Build the MOTIQ desktop renderer with Vite (no Expo / Metro).
 * Output: desktop/renderer/ for Electron loadFile.
 */
import { spawnSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const desktop = path.resolve(__dirname, '..');
const out = path.join(desktop, 'renderer');

console.log('[build-web] Vite build →', out);
const r = spawnSync('npx', ['vite', 'build', '--config', 'vite.config.mjs'], {
  cwd: desktop,
  stdio: 'inherit',
  shell: process.platform === 'win32',
  env: { ...process.env, NODE_ENV: 'production' },
});

if (r.status !== 0) {
  console.error('[build-web] Vite build failed');
  process.exit(r.status || 1);
}

if (!fs.existsSync(path.join(out, 'index.html'))) {
  console.error('[build-web] missing renderer/index.html after build');
  process.exit(1);
}

console.log('[build-web] ok');
