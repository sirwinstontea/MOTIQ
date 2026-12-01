const assert = require('assert');
const fs = require('fs');
const path = require('path');
const { keepStatusOnUpdaterMiss, shouldRestartStack, holdStack, stackSettled, selectedArmModel } = require('../src/stackPolicy');

assert.equal(keepStatusOnUpdaterMiss('Preparing Motiq…'), 'Preparing Motiq…');
assert.equal(keepStatusOnUpdaterMiss('Starting the camera...'), 'Starting the camera...');

const runtime = fs.readFileSync(path.join(__dirname, '../src/runtime.js'), 'utf8');
const main = fs.readFileSync(path.join(__dirname, '../src/main.js'), 'utf8');
const stack = fs.readFileSync(path.join(__dirname, 'start_stack.py'), 'utf8');
const shown = []
  .concat(runtime.split('\n').filter((line) => /onStatus\?\(/.test(line)))
  .concat(main.split('\n').filter((line) => /setStatus\(|showErrorBox\(/.test(line)))
  .concat(stack.split('\n').filter((line) => /\[stack\] status:/.test(line)))
  .concat(stack.split('\n').filter((line) => /STATUS_LABEL/.test(line) || /": "/.test(line) && /camera|Show Motion|arm list|simulation/.test(line)));
for (const line of shown) {
  assert.ok(!/python|pytorch|venv|\bpip\b/i.test(line), line.trim());
}
assert.equal(shouldRestartStack({ quitting: false, stopping: false, restarts: 0 }), true);
assert.equal(shouldRestartStack({ quitting: false, stopping: false, restarts: 1 }), true);
assert.equal(shouldRestartStack({ quitting: false, stopping: false, restarts: 2 }), false);
assert.equal(shouldRestartStack({ quitting: true, stopping: false, restarts: 0 }), false);
assert.equal(shouldRestartStack({ quitting: false, stopping: true, restarts: 0 }), false);
assert.equal(shouldRestartStack({ quitting: false, stopping: false, restarts: 0, held: true }), false);
assert.equal(holdStack('Motiq is already running'), true);
assert.equal(holdStack('Start RoboDK'), true);
assert.equal(holdStack('Ready'), false);
assert.equal(stackSettled('Ready'), true);
assert.equal(stackSettled('Start RoboDK'), true);
assert.equal(stackSettled('Show Motion is not ready yet'), true);
assert.equal(stackSettled('Starting Motiq…'), false);
assert.equal(stackSettled('Starting the camera...'), false);
assert.equal(stackSettled('Stopping…'), false);
assert.equal(selectedArmModel('status: READY\nmodel: UFACTORY xArm5\n'), 'UFACTORY xArm5');
assert.equal(selectedArmModel("status: 'READY'\nmodel: \"UFACTORY xArm5\"\n"), 'UFACTORY xArm5');
assert.equal(selectedArmModel('status: BLOCKED\nmodel: UFACTORY xArm5\n'), '');
assert.equal(selectedArmModel(''), '');
assert.equal(holdStack('Services stopped'), false);

function functionBody(src, name) {
  const at = src.indexOf(`async function ${name}(`);
  assert.ok(at >= 0, name);
  const open = src.indexOf('{', at);
  let depth = 0;
  for (let i = open; i < src.length; i++) {
    if (src[i] === '{') depth += 1;
    else if (src[i] === '}') {
      depth -= 1;
      if (depth === 0) return src.slice(open, i + 1);
    }
  }
  throw new Error(`unclosed ${name}`);
}

const started = functionBody(main, 'startStack');
const tokenAt = started.indexOf('sessionToken = crypto.randomBytes');
const pushAt = started.indexOf('pushConfigToRenderer');
assert.ok(tokenAt > 0 && pushAt > tokenAt, 'the window must hear the new ports and session');
console.log('stack policy ok');
