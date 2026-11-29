// Pure vision→skill helpers (no Expo camera / teach server).
// Run: npx tsx --import ./scripts/stubs/register-stubs.mjs scripts/test-vision-helpers.ts
import assert from 'node:assert/strict';
import { describeObject, Watcher } from '../src/skills/fromVision';

let failed = 0;
const check = (name: string, fn: () => void) => {
  try {
    fn();
    console.log(`ok  ${name}`);
  } catch (e: any) {
    failed += 1;
    console.error(`FAIL ${name}\n  ${e.message}`);
  }
};

check('describeObject maps Italian demo labels', () => {
  assert.equal(describeObject({ label: 'vite_arancione', color: 'arancione' }), 'orange screw');
  assert.equal(describeObject({ label: 'anello_verde', color: 'verde' }), 'green ring');
  assert.equal(describeObject({ label: 'secchio_blu', color: 'blu' }), 'blue bucket');
  assert.equal(describeObject({ label: 'tappo_bianco', color: 'bianco' }), 'white bucket lid');
});

check('Watcher tracks movement across frames', () => {
  const w = new Watcher();
  for (let i = 1; i <= 4; i++) {
    w.add({
      frame_id: i,
      ts: i,
      objects: [
        {
          id: 1,
          label: 'vite_arancione',
          name: null,
          conf: 0.9,
          bbox: [0.1, 0.1, 0.2, 0.2],
          color: 'arancione',
          coords_mm: { x: 100 + i * 20, y: 200, angle_deg: 0 },
        },
      ],
    });
  }
  const obs = w.result();
  assert.equal(obs.frames, 4);
  assert.ok(obs.tracks.length >= 1);
  assert.ok(obs.tracks.some((t) => /vite|screw/i.test(t.label)));
});

if (failed) {
  console.error(`\n${failed} failed`);
  process.exit(1);
}
console.log('\nall vision helper checks passed');
