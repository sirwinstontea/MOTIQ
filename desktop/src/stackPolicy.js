// When the updater finds no GitHub Release, leave the stack's own status alone.
// "Ready" comes only from the stack once the bridge is listening.

function keepStatusOnUpdaterMiss(current) {
  return current;
}

// These statuses are a decision, not a crash. Do not start the same stack again.
function holdStack(status) {
  return status === 'Motiq is already running' || status === 'Start RoboDK';
}

// An unexpected stack exit starts it again, twice. Quit, an intentional stop,
// and a port that already belongs to a running Motiq do not.
function shouldRestartStack({ quitting, stopping, restarts, held = false }) {
  if (quitting || stopping || held) return false;
  return restarts < 2;
}

// The stack has said something the window can repeat. "Starting…" is not one of these.
function stackSettled(status) {
  return status === 'Ready'
    || status === 'Start RoboDK'
    || status === 'Motiq is already running'
    || status === 'Motiq could not start'
    || status === 'Setup could not finish'
    || status === 'Motiq stopped'
    || status === 'Show Motion is not ready yet';
}

// Model line from a READY robot-chooser selection. Empty until that file says the arm is ready.
function selectedArmModel(text) {
  if (!text) return '';
  let status = '';
  let model = '';
  for (const line of String(text).split('\n')) {
    const cut = line.indexOf(':');
    if (cut < 0) continue;
    const key = line.slice(0, cut).trim();
    const value = line.slice(cut + 1).trim().replace(/^['"]|['"]$/g, '');
    if (key === 'status') status = value;
    else if (key === 'model') model = value;
  }
  if (status !== 'READY' || !model) return '';
  return model;
}

module.exports = { keepStatusOnUpdaterMiss, shouldRestartStack, holdStack, stackSettled, selectedArmModel };
