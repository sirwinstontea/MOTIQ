// When the updater finds no GitHub Release, leave the stack's own status alone.
// "Ready" comes only from the stack once the bridge is listening.

function keepStatusOnUpdaterMiss(current) {
  return current;
}

// An unexpected stack exit starts it again, twice. Quit, an intentional stop,
// and a port that already belongs to a running Motiq do not.
function shouldRestartStack({ quitting, stopping, restarts, held = false }) {
  if (quitting || stopping || held) return false;
  return restarts < 2;
}

module.exports = { keepStatusOnUpdaterMiss, shouldRestartStack };
