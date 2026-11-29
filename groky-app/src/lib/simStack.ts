// Whether a learned skill may run now without a spoken yes.
// A health reply wins. Until that reply, the desktop backend (mock / RoboDK) is simulation.
// An unknown bridge with an arm URL is treated as a real arm so nothing moves early.

export type SimKnowledge = boolean | undefined;

export function stackIsSimulation(known: SimKnowledge, backend: string): boolean {
  if (known === true) return true;
  if (known === false) return false;
  return backend === 'mock' || backend === 'robodk_sim';
}

/** One-tap run label. A Mock stack must not say RoboDK. */
export function simRunLabel(backend: string, bridgeSim: boolean): string {
  if (backend === 'mock') return 'Run';
  if (backend === 'robodk_sim' || bridgeSim) return 'Run in RoboDK';
  return 'Run';
}

/** Where a bridge simulation run is reported. Mock stays Mock even when the bridge sim flag is set. */
export function simPlaceName(backend: string, bridgeSim: boolean): string {
  if (backend === 'mock') return 'Mock';
  if (backend === 'robodk_sim' || bridgeSim) return 'RoboDK';
  return 'real arm';
}

export function onDeviceSimLabel(desktop: boolean): string {
  return desktop ? 'On this computer' : 'On this device';
}

/** Calibration and the digital twin are the UR cell. The desktop skills page does not show them. */
export function showCellCards(desktop: boolean): boolean {
  return !desktop;
}

export function onDeviceSimHint(desktop: boolean): string {
  return desktop
    ? 'Runs on this computer. The arm does not move.'
    : 'Runs on this device only. Nothing is sent to the robot.';
}

export function learnedSkillRunsNow(known: SimKnowledge, backend: string, armUrl: string): boolean {
  if (!armUrl) return true;
  return stackIsSimulation(known, backend);
}

// Headers for one arm-bridge request. A desktop mock/RoboDK stack asks the bridge to refuse
// if it is actually driving a physical arm, even before the first /health reply.
// An explicit health "not simulation" does not send that header. A real-arm run never does.
export function armMotionHeaders(opts: {
  toArm: boolean;
  armTargetReal: boolean;
  bridgeSimKnown: SimKnowledge;
  desktopBackend: string;
}): Record<string, string> {
  if (!opts.toArm) return {};
  if (opts.armTargetReal) return { 'X-Arm-Target': 'real' };
  if (opts.bridgeSimKnown === true) return { 'X-Require-Sim': '1' };
  if (opts.bridgeSimKnown === false) return {};
  if (opts.desktopBackend === 'mock' || opts.desktopBackend === 'robodk_sim') return { 'X-Require-Sim': '1' };
  return {};
}

// Controller `simulation: true` means motion stays in mock or RoboDK.
// `physical_arm.sim` can be false on that same stack when no UR driver is installed.
export function simFromHealth(health: {
  simulation?: boolean;
  physical_arm?: { sim?: boolean };
} | null | undefined): boolean | undefined {
  if (!health || typeof health !== 'object') return undefined;
  const controllerSim = health.simulation === true;
  const pa = health.physical_arm;
  if (pa && typeof pa.sim === 'boolean') return pa.sim || controllerSim;
  if (typeof health.simulation === 'boolean') return health.simulation;
  return undefined;
}
