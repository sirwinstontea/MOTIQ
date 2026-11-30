// The arm selected in the catalog. A new skill is named for that arm.
// Until a catalog reply arrives, the desktop window's saved arm is used.
// With neither, skills keep the template arm.

import { desktopEnv } from './desktopConfig';

let current: string | null | undefined = undefined;

export function armLabel(arm: { brand?: string; model?: string } | null | undefined): string | null {
  if (!arm) return null;
  const brand = arm.brand?.trim() ?? '';
  const model = arm.model?.trim() ?? '';
  if (brand && model && model.toLowerCase().startsWith(brand.toLowerCase())) return model;
  const text = [brand, model].filter(Boolean).join(' ');
  return text || null;
}

export function rememberActiveArm(model?: string | null) {
  if (model === undefined) {
    current = undefined;
    return;
  }
  const next = (model ?? '').trim();
  current = next || null;
}

export function activeArmModel(): string | null {
  if (current !== undefined) return current;
  const injected = desktopEnv('MOTIQ_ARM_MODEL').trim();
  return injected || null;
}

export function armSpeedHint(): string {
  return "Percent of this arm's maximum speed";
}

// No catalog reply yet, or the template UR5e: the on-screen sketch is the right check.

export function sketchDisclaimer(model: string | null | undefined): string {
  if (isTemplateArm(model)) return '2D sketch of the UR5e reach check. No collision checking.';
  return '2D sketch. RoboDK checks reach for this arm. No collision checking.';
}

export function isTemplateArm(model: string | null | undefined): boolean {
  const name = (model ?? '').trim();
  if (!name) return true;
  return /ur5e/i.test(name);
}

export function bridgeModelName(raw: string | null | undefined): string {
  return (raw ?? '').replace(/\(robot_controller\)/gi, '').replace(/\s+/g, ' ').trim();
}

/** A template skill can run on the template simulation. Another arm runs only when the simulation names it. */
export function simulationRunsThisArm(skillModel: string | null | undefined, bridgeModel: string | null | undefined): boolean {
  if (isTemplateArm(skillModel)) return true;
  const have = bridgeModelName(bridgeModel).toLowerCase();
  if (!have || have.startsWith('unknown')) return true;
  const want = (skillModel ?? '').toLowerCase();
  const head = have.split(/[\s(]/)[0] ?? '';
  if (head.length > 1 && want.includes(head)) return true;
  return want.split(/\s+/).some((word) => word.length > 3 && have.includes(word));
}

export function otherArmSimMessage(skillModel: string, bridgeModel: string): string {
  const have = bridgeModelName(bridgeModel) || 'another arm';
  return `This simulation is the ${have}. Choose ${skillModel} in the arm list, then run it again.`;
}

// The UR5e sketch refused a pose. Another arm lets RoboDK decide.
export function sketchRefusal(error: string): boolean {
  return /out of reach|singularity|outside its range|below the|can't reach|table limit/i.test(error);
}

/** The UR5e sketch refused a move. Another arm, with the bridge up, lets RoboDK decide. */
export function sketchDefersToBridge(model: string | null | undefined, error: string | undefined, bridge: boolean): boolean {
  return bridge && !isTemplateArm(model) && sketchRefusal(error ?? '');
}

// Free jogs are UR5e motion. Another simulated arm only runs named controller moves.
const JOG_MOVES = new Set([
  'move_up',
  'move_down',
  'move_left',
  'move_right',
  'move_forward',
  'move_backward',
  'move_joint',
  'move_joints',
  'rotate_yaw',
  'rotate_roll',
  'rotate_pitch',
  'move_to_pose',
  'close_gripper',
]);

export function jogMove(id: string | null | undefined): boolean {
  return JOG_MOVES.has((id ?? '').toLowerCase());
}

export function otherArmJogMessage(): string {
  return 'This arm runs home, pick, and place. RoboDK checks those.';
}
