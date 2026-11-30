// Pure vision→skill helpers (no Expo camera / teach server).
// Run: npx tsx --import ./scripts/stubs/register-stubs.mjs scripts/test-vision-helpers.ts
import assert from 'node:assert/strict';
import { describeObject, summarize, Watcher } from '../src/skills/fromVision';
import { goalToVoiceCommand, skillFromVoice } from '../src/skills/fromVoice';
import { rememberTaughtObjects } from '../src/skills/taught';
import type { Observation } from '../src/skills/fromVision';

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

function watchMove(mover: { label: string; color: string; x0: number; x1: number }, still: { label: string; color: string; x: number }): Observation {
  const w = new Watcher();
  for (let i = 1; i <= 8; i++) {
    const x = mover.x0 + ((mover.x1 - mover.x0) * (i - 1)) / 7;
    w.add({
      frame_id: i,
      ts: i,
      objects: [
        { id: 1, label: mover.label, name: mover.label, conf: 0.9, bbox: [x, 0.4, 0.08, 0.08], color: mover.color, coords_mm: null },
        { id: 2, label: still.label, name: still.label, conf: 0.9, bbox: [still.x, 0.4, 0.12, 0.16], color: still.color, coords_mm: null },
      ],
    });
  }
  return w.result();
}

check('a watched red blob uses the one saved red object', () => {
  rememberTaughtObjects([
    { id: 'red_mug', name: 'Red mug', aliases: ['mug'], role: 'pickable', spot: 'free', grasp_m: [-0.62, 0.32, 0.0575] },
  ]);
  try {
    const obs = watchMove({ label: 'object', color: 'rosso', x0: 0.08, x1: 0.62 }, { label: 'object', color: 'blu', x: 0.7 });
    const { text } = summarize(obs);
    assert.match(text, /^Put the Red mug into the blue object\./);
    assert.equal(/closest of these/.test(text), false);
    assert.match(text, /Red mug/);
    const cmd = goalToVoiceCommand(text);
    const doc = cmd && skillFromVoice(cmd, 'skill_watched_mug');
    assert.equal(doc!.steps[1].target, 'red_mug');
    assert.equal(doc!.steps[2].target, 'blue_bucket_01');
  } finally {
    rememberTaughtObjects([]);
  }
});

check('a watched blue place stays the bucket', () => {
  rememberTaughtObjects([{ id: 'blue_cup', name: 'Blue cup', role: 'pickable' }]);
  try {
    const obs = watchMove({ label: 'vite_arancione', color: 'arancione', x0: 0.08, x1: 0.62 }, { label: 'object', color: 'blu', x: 0.7 });
    const { text } = summarize(obs);
    assert.match(text, /^Put the orange screw into the blue object\./);
    const cmd = goalToVoiceCommand(text);
    const doc = cmd && skillFromVoice(cmd, 'skill_watched_screw');
    assert.equal(doc!.steps[1].target, 'orange_screw_03');
    assert.equal(doc!.steps[2].target, 'blue_bucket_01');
  } finally {
    rememberTaughtObjects([]);
  }
});

if (failed) {
  console.error(`\n${failed} failed`);
  process.exit(1);
}
console.log('\nall vision helper checks passed');
