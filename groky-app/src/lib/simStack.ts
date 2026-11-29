// Whether a learned skill may run now without a spoken yes.
// A health reply wins. Until that reply, the desktop backend (mock / RoboDK) is simulation.
// An unknown bridge with an arm URL is treated as a real arm so nothing moves early.

export type SimKnowledge = boolean | undefined;

export function stackIsSimulation(known: SimKnowledge, backend: string): boolean {
  if (known === true) return true;
  if (known === false) return false;
  return backend === 'mock' || backend === 'robodk_sim';
}

export function learnedSkillRunsNow(known: SimKnowledge, backend: string, armUrl: string): boolean {
  if (!armUrl) return true;
  return stackIsSimulation(known, backend);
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
