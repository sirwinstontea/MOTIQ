// When the updater finds no GitHub Release, leave the stack's own status alone.
// "Ready" comes only from the stack once the bridge is listening.

function keepStatusOnUpdaterMiss(current) {
  return current;
}

// An unexpected stack exit starts it again, twice. Quit and an intentional stop do not.
function shouldRestartStack({ quitting, stopping, restarts }) {
  if (quitting || stopping) return false;
  return restarts < 2;
}

module.exports = { keepStatusOnUpdaterMiss, shouldRestartStack };
