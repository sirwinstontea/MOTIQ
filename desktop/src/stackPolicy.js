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

module.exports = { keepStatusOnUpdaterMiss, shouldRestartStack, holdStack, stackSettled };
