// Lightweight checks for multilingual hearing / approval (no Expo runtime).
// Run: npm run test:voice
import assert from 'node:assert/strict';
import {
  __resetForTests,
  currentPlan,
  isNo,
  isYes,
  normalizeUtterance,
  propose,
  userSaid,
} from '../src/lib/armApproval';
import { inputTranscription, TRANSCRIBE_KEYTERMS } from '../src/voice/transcription';
import { LOOK_SYSTEM } from '../src/lib/vision';
import { FULL_ACCESS_NOTE, PROMPT, proposePlanTool } from '../src/voice/prompt';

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

check('voice prompt runs simulation without a yes and waits for the real arm', () => {
  assert.equal(/tablet/i.test(PROMPT), false);
  assert.equal(/do it right away/i.test(PROMPT), false);
  assert.equal(/local network/i.test(PROMPT), false);
  assert.match(PROMPT, /do NOT wait for a spoken yes/);
  assert.match(PROMPT, /real arm moves\s+only after the person agrees/);
  assert.equal(/museum|pavia|hackathon|full authorization|UR5e/i.test(PROMPT), false);
  assert.equal(/UR5e/i.test(LOOK_SYSTEM), false);
  assert.match(LOOK_SYSTEM, /selected robot arm/);
  const tool = JSON.stringify(proposePlanTool);
  assert.match(tool, /do not wait for a yes/i);
  assert.equal(/never skip/i.test(tool), false);
  assert.match(FULL_ACCESS_NOTE(true), /do not wait for a yes/i);
  assert.match(FULL_ACCESS_NOTE(false), /without a yes/i);
  assert.match(FULL_ACCESS_NOTE(true), /real-arm move/i);
});

check('transcription enables grok-transcribe without language lock', () => {
  const t = inputTranscription('');
  assert.equal(t.model, 'grok-transcribe');
  assert.equal('language_hint' in t, false);
  assert.ok(Array.isArray(t.keyterms) && t.keyterms.length > 0);
  assert.ok(t.keyterms.length <= 100);
  assert.ok(TRANSCRIBE_KEYTERMS.every((k) => k.length <= 50));
});

check('optional language_hint is passed through', () => {
  assert.equal(inputTranscription('ja').language_hint, 'ja');
  assert.equal(inputTranscription('  es-MX ').language_hint, 'es-MX');
});

const yesSamples = [
  'yes',
  'Yeah!',
  'go ahead',
  'sì',
  'si',
  'va bene',
  'oui',
  "d'accord",
  'ja',
  'sí',
  'vale',
  'sim',
  'はい',
  '好的',
  '네',
  'हां',
  'نعم',
  'да',
  'evet',
  'ya',
  'vâng',
  'হ্যাঁ',
];

const noSamples = [
  'no',
  'Nope',
  'stop',
  'annulla',
  'non',
  'nein',
  'não',
  'いいえ',
  '不要',
  '아니요',
  'नहीं',
  'لا',
  'нет',
  'hayır',
  'không',
  'tidak',
  'না',
];

for (const s of yesSamples) {
  check(`isYes(${JSON.stringify(s)})`, () => {
    assert.equal(isYes(normalizeUtterance(s)), true, `expected yes: ${s}`);
    assert.equal(isNo(normalizeUtterance(s)), false, `yes should not be no: ${s}`);
  });
}

for (const s of noSamples) {
  check(`isNo(${JSON.stringify(s)})`, () => {
    assert.equal(isNo(normalizeUtterance(s)), true, `expected no: ${s}`);
  });
}

check('long yes-with-change is not an approval', () => {
  assert.equal(isYes(normalizeUtterance('yes, but put it in the green box instead please now')), false);
});

check('userSaid approves multilingual short yes', () => {
  __resetForTests();
  propose('pick the screw', ['pick']);
  assert.equal(userSaid('Oui!', 'voice'), 'approved');
  assert.equal(currentPlan()?.state, 'approved');
});

check('userSaid rejects multilingual no', () => {
  __resetForTests();
  propose('pick the screw', ['pick']);
  assert.equal(userSaid('Nein', 'typed'), 'rejected');
  assert.equal(currentPlan()?.state, 'rejected');
});

check('userSaid treats a new Japanese task as new_request', () => {
  __resetForTests();
  propose('pick the screw', ['pick']);
  assert.equal(userSaid('オレンジのネジを取って', 'voice'), 'new_request');
  assert.equal(currentPlan()?.state, 'expired');
});

check('not on the real arm is rejection, not approval', () => {
  __resetForTests();
  propose('pick the screw', ['pick'], { choice: true, target: 'sim' });
  assert.equal(userSaid('not on the real arm', 'voice'), 'rejected');
  assert.equal(currentPlan()?.state, 'rejected');
});

check('never on the real arm is rejection', () => {
  __resetForTests();
  propose('pick the screw', ['pick'], { choice: true });
  assert.equal(userSaid('never on the real arm', 'typed'), 'rejected');
});

check('bare real? is not an approval without choice context', () => {
  __resetForTests();
  propose('pick the screw', ['pick'], { choice: false, target: 'sim' });
  assert.equal(userSaid('real?', 'voice'), 'new_request');
});

check('yes in simulation approves sim when choice is open', () => {
  __resetForTests();
  propose('pick the screw', ['pick'], { choice: true });
  assert.equal(userSaid('yes, in simulation', 'voice'), 'approved');
  assert.equal(currentPlan()?.target, 'sim');
});

check('yes in simulation rejects real-only plan (no place swap)', () => {
  __resetForTests();
  propose('pick the screw', ['pick'], { choice: false, target: 'real' });
  assert.equal(userSaid('yes, in simulation', 'voice'), 'rejected');
  assert.equal(currentPlan()?.state, 'rejected');
  assert.equal(currentPlan()?.target, 'real');
});

check('yes on the real arm rejects sim-only plan', () => {
  __resetForTests();
  propose('pick the screw', ['pick'], { choice: false, target: 'sim' });
  assert.equal(userSaid('yes, on the real arm', 'typed'), 'rejected');
  assert.equal(currentPlan()?.state, 'rejected');
});

check('yes not on the real arm rejects real-only plan', () => {
  __resetForTests();
  propose('pick the screw', ['pick'], { choice: false, target: 'real' });
  assert.equal(userSaid('yes, not on the real arm', 'voice'), 'rejected');
  assert.equal(currentPlan()?.state, 'rejected');
});

check('ok never on the real arm rejects', () => {
  __resetForTests();
  propose('pick the screw', ['pick'], { choice: false, target: 'real' });
  assert.equal(userSaid('ok never on the real arm', 'typed'), 'rejected');
});

check('not the screw the ring is a correction not a reject', () => {
  __resetForTests();
  propose('pick the screw', ['pick']);
  assert.equal(userSaid('not the screw, the ring', 'voice'), 'new_request');
  assert.equal(currentPlan()?.state, 'expired');
});

if (failed) {
  console.error(`\n${failed} failed`);
  process.exit(1);
}
console.log('\nall voice-hearing checks passed');
