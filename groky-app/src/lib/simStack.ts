// Whether a learned skill may run now without a spoken yes.
// A health reply wins. Until that reply, the desktop backend (mock / RoboDK) is simulation.
// An unknown bridge with an arm URL is treated as a real arm so nothing moves early.

export type SimKnowledge = boolean | undefined;

export function stackIsSimulation(known: SimKnowledge, backend: string): boolean {
  if (known === true) return true;
  if (known === false) return false;
  return backend === 'mock' || backend === 'robodk_sim';
}

/** A simulation stack runs without an approval. A real arm still needs one. */
export function simulationSkipsApproval(desktop: boolean, backend: string, bridgeSim: boolean): boolean {
  if (bridgeSim) return true;
  return desktop && (backend === 'mock' || backend === 'robodk_sim');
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

const DESKTOP_EXAMPLES = new Set(['arm_overview', 'arm_sim_screw_in_bucket']);

/** Desktop shows learned skills plus two examples. The locate, touch, and push catalog stays on the web client. */
export function skillsOnPage<T extends { skill: { id: string }; app?: { builtin?: boolean } }>(
  desktop: boolean,
  skills: T[],
): T[] {
  if (!desktop) return skills;
  return skills.filter((s) => !s.app?.builtin || DESKTOP_EXAMPLES.has(s.skill.id));
}

/** What voice is told it can run. Same set as the desktop page, so a spoken command is not pointed at the UR catalog. */
export function voiceSkillBriefs<
  T extends {
    skill: { id: string; name: string; description: string };
    app?: { builtin?: boolean };
    intent?: { natural_language_instruction?: string };
  },
>(desktop: boolean, skills: T[]): { id: string; name: string; description: string }[] {
  return skillsOnPage(desktop, skills).map((s) => ({
    id: s.skill.id,
    name: s.skill.name,
    description: s.intent?.natural_language_instruction || s.skill.description,
  }));
}

/** Voice may run a skill only when that skill was offered. A hidden UR demo is not started by a guessed id. */
export function voiceMayRun(desktop: boolean, skills: Parameters<typeof voiceSkillBriefs>[1], id: string): boolean {
  return voiceSkillBriefs(desktop, skills).some((s) => s.id === id);
}

/** Toast under a running skill. Mock must not say RoboDK or URSim. */
export function runPlacePhrase(opts: {
  steps: number;
  where: 'sim' | 'real' | 'robot';
  desktop: boolean;
  backend: string;
  bridgeSim: boolean;
}): string {
  const n = `${opts.steps} ${opts.steps === 1 ? 'step' : 'steps'}`;
  if (opts.where === 'robot') return `${n} on the real arm`;
  if (opts.where === 'sim') return `${n} ${opts.desktop ? 'on this computer' : 'in the simulator'}`;
  if (opts.bridgeSim) {
    const place = opts.desktop ? simPlaceName(opts.backend, true) : 'RoboDK';
    return `${n} in ${place}`;
  }
  return `${n} on the real arm`;
}

/** The desktop camera list has no Tablet source. An empty list keeps the original so the picker still has a choice. */
export function visibleCameras<T extends { id: string }>(desktop: boolean, list: T[]): T[] {
  const next = desktop ? list.filter((c) => c.id !== 'tablet') : list;
  return next.length ? next : list;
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

/** A clear camera or video draft runs in simulation. A problem, a copy, or a real arm opens the editor. */
export function draftAfterSave(problems: number, runsNow: boolean, duplicate: boolean): 'run' | 'edit' {
  if (problems > 0 || duplicate || !runsNow) return 'edit';
  return 'run';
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

/** Skills Run. A controller in simulation is one tap on the bridge, even when the UR driver says sim is false.
 *  Before health, a desktop mock or RoboDK backend is still that one tap. An unknown bridge stays a chooser. */
export function simulationFromStatus(
  health: { simulation?: boolean; physical_arm?: { sim?: boolean } } | null | undefined,
  backend: string,
): boolean {
  return stackIsSimulation(simFromHealth(health), backend);
}
