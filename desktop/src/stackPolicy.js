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

module.exports = { keepStatusOnUpdaterMiss, shouldRestartStack, holdStack };
