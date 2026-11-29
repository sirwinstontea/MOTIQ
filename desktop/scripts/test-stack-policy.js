const assert = require('assert');
const { keepStatusOnUpdaterMiss, shouldRestartStack, holdStack } = require('../src/stackPolicy');

assert.equal(keepStatusOnUpdaterMiss('Downloading Python…'), 'Downloading Python…');
assert.equal(keepStatusOnUpdaterMiss('Starting controller...'), 'Starting controller...');
assert.equal(shouldRestartStack({ quitting: false, stopping: false, restarts: 0 }), true);
assert.equal(shouldRestartStack({ quitting: false, stopping: false, restarts: 1 }), true);
assert.equal(shouldRestartStack({ quitting: false, stopping: false, restarts: 2 }), false);
assert.equal(shouldRestartStack({ quitting: true, stopping: false, restarts: 0 }), false);
assert.equal(shouldRestartStack({ quitting: false, stopping: true, restarts: 0 }), false);
assert.equal(shouldRestartStack({ quitting: false, stopping: false, restarts: 0, held: true }), false);
assert.equal(holdStack('Motiq is already running'), true);
assert.equal(holdStack('Start RoboDK'), true);
assert.equal(holdStack('Ready'), false);
assert.equal(holdStack('Services stopped'), false);
console.log('stack policy ok');
