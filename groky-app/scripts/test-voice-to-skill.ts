// Voice tool calls → skill.json (no Expo / network).
// Run: npx tsx scripts/test-voice-to-skill.ts
import assert from 'node:assert/strict';
import { goalToVoiceCommand, knownSpokenId, retargetTaughtSkill, skillFromVoice, typedSkill, voiceSignature, isRobotTool, type VoiceCommand } from '../src/skills/fromVoice';
import { isLearned } from '../src/skills/store';
import { activeArmModel, armLabel, armSpeedHint, isTemplateArm, otherArmSimMessage, rememberActiveArm, simulationRunsThisArm, sketchDefersToBridge, sketchDisclaimer, sketchRefusal } from '../src/lib/activeArm';
import { armMissingHint, armOfflineHint, armSelectNotice, cameraMissedMove, cameraMissingHint, cameraStartsOn, chooserMissingHint, desktopHasVoiceKey, hardwareHint, sessionHeaders, teachMissingHint, teachMissingTitle, voiceKeyMissingHint, voiceKeyStatus } from '../src/lib/desktopConfig';
import { fullAccess, setFullAccess } from '../src/lib/fullAccess';
import env from '../src/lib/config';
import { rememberSkill } from '../src/skills/remember';
import { rememberTaughtObjects } from '../src/skills/taught';
import { armMotionHeaders, draftAfterSave, learnedSkillRunsNow, onDeviceSimHint, runPlacePhrase, showCellCards, simPlaceName, simRunLabel, simFromHealth, simulationFromStatus, simulationSkipsApproval, skillsOnPage, stackIsSimulation, visibleCameras, voiceMayRun, voiceSkillBriefs } from '../src/lib/simStack';
import { dryRun } from '../src/skills/dryrun';
import { checkHardware } from '../src/skills/hardware';
import { armOpts, makeSkill, newSkill, physicalBlock, realArmProblems, validateSkill } from '../src/skills/index';
import { generateSkill } from '../src/skills/generate';
import { worldFromEnv } from '../src/robot/arm';
import { resetArm, runArm, setWorld } from '../src/robot/runtime';
import { armCanBeSelected, armStatusLabel, catalogNotice, importArmBody, importFailureNotice } from '../src/lib/robotCatalog';
import { armTaskArgs, runTool } from '../src/devices/bridge';

let failed = 0;
const check = (name: string, fn: () => void) => {
  try {
    fn();
    console.log(`ok  ${name}`);
  } catch (e: any) {
    failed += 1;
    console.error(`FAIL ${name}\n  ${e.message}`);
  }
};

check('isRobotTool filters non-arm tools', () => {
  assert.equal(isRobotTool('arm_pick'), true);
  assert.equal(isRobotTool('arm_pick_and_place'), true);
  assert.equal(isRobotTool('stop'), false);
  assert.equal(isRobotTool('vision_look'), false);
  assert.equal(isRobotTool('run_skill'), false);
});

check('pick_and_place voice command becomes a valid draft skill', () => {
  const cmd: VoiceCommand = {
    id: 'c1',
    text: 'Put the orange screw in the blue bucket.',
    calls: [
      {
        name: 'arm_pick_and_place',
        args: { object: 'orange screw', destination: 'blue bucket' },
      },
    ],
  };
  const doc = skillFromVoice(cmd, 'skill_voice_test_1');
  assert.ok(doc, 'expected a skill document');
  assert.equal(doc!.skill.source?.type, 'voice');
  assert.equal(doc!.interpretation?.status, 'draft');
  assert.ok(doc!.steps.some((s) => s.action === 'PICK'));
  assert.ok(doc!.steps.some((s) => s.action === 'PLACE'));
  const v = validateSkill(doc!);
  assert.equal(v.errors.length, 0, v.errors.join('; '));
  assert.ok(voiceSignature(cmd.calls).includes('arm_pick_and_place'));
});

check('non-robot-only command yields null', () => {
  const cmd: VoiceCommand = {
    id: 'c2',
    text: 'What do you see?',
    calls: [{ name: 'vision_look', args: {} }],
  };
  assert.equal(skillFromVoice(cmd, 'skill_voice_test_2'), null);
});

check('a sentence drafted on this computer is kept as a skill file', () => {
  const doc = typedSkill('Put the orange screw in the blue bucket.');
  assert.ok(doc);
  doc!.skill.source = { type: 'goal_text', prompt: 'Put the orange screw in the blue bucket.' };
  assert.equal(isLearned(doc!), true);
  const grok = typedSkill('Put the white lid on the delivery zone.');
  assert.ok(grok);
  grok!.skill.source = { type: 'grok_prompt', prompt: 'Put the white lid on the delivery zone.' };
  assert.equal(isLearned(grok!), true);
  const hand = typedSkill('Put the green ring in the blue bucket.');
  assert.ok(hand);
  hand!.skill.source = { type: 'hand' };
  assert.equal(isLearned(hand!), false);
});

check('a clear camera draft runs in simulation and a problem opens the editor', () => {
  assert.equal(draftAfterSave(0, true, false), 'run');
  assert.equal(draftAfterSave(1, true, false), 'edit');
  assert.equal(draftAfterSave(0, true, true), 'edit');
  assert.equal(draftAfterSave(0, false, false), 'edit');
});

check('a typed task without a voice key becomes a skill', () => {
  const doc = typedSkill('Put the orange screw in the blue bucket.');
  assert.ok(doc);
  assert.deepEqual(doc!.steps.map((s) => s.action), ['DETECT', 'PICK', 'PLACE']);
  assert.equal(typedSkill('hello there'), null);
  assert.equal(isLearned(doc!), true);
});

check('a desktop session rides on teach requests', () => {
  const holder = globalThis as { window?: { __MOTIQ_DESKTOP__?: { MOTIQ_SESSION_TOKEN?: string } } };
  const prev = holder.window;
  holder.window = { __MOTIQ_DESKTOP__: { MOTIQ_SESSION_TOKEN: 'abc' } };
  try {
    assert.deepEqual(sessionHeaders(), { 'X-Motiq-Session': 'abc' });
  } finally {
    holder.window = prev;
  }
});

check('an Italian put sentence names the saved object and the bucket', () => {
  rememberTaughtObjects([{ id: 'red_mug', name: 'Red mug', aliases: ['mug'], role: 'pickable', spot: 'free', grasp_m: [-0.62, 0.32, 0.0575] }]);
  const cmd = goalToVoiceCommand("Metti l'oggetto rosso nel secchio blu.");
  assert.ok(cmd);
  assert.equal(cmd!.calls[0].args.object, 'oggetto rosso');
  assert.equal(cmd!.calls[0].args.destination, 'secchio blu');
  const doc = skillFromVoice(cmd!, 'skill_it_rosso');
  assert.equal(doc?.steps.find((s) => s.action === 'PICK')?.target, 'red_mug');
  assert.equal(doc?.steps.find((s) => s.action === 'PLACE')?.target, 'blue_bucket_01');
  const screw = goalToVoiceCommand('Metti la vite arancione nel secchio blu.');
  const screwDoc = screw && skillFromVoice(screw, 'skill_it_vite');
  assert.equal(screwDoc?.steps.find((s) => s.action === 'PICK')?.target, 'orange_screw_03');
  assert.equal(screwDoc?.steps.find((s) => s.action === 'PLACE')?.target, 'blue_bucket_01');
  rememberTaughtObjects([]);
});

check('a put-in sentence becomes a pick and place skill', () => {
  const cmd = goalToVoiceCommand('Put the orange screw in the blue bucket.');
  assert.ok(cmd);
  assert.equal(cmd!.calls[0].args.object, 'orange screw');
  assert.equal(cmd!.calls[0].args.destination, 'blue bucket');
  const doc = skillFromVoice(cmd!, 'skill_goal_text');
  assert.ok(doc);
  assert.equal(validateSkill(doc!).errors.length, 0);
});

check('a camera put sentence beats a rewritten task', () => {
  rememberTaughtObjects([{ id: 'red_mug', name: 'Red mug', aliases: ['mug'], role: 'pickable', spot: 'free', grasp_m: [-0.62, 0.32, 0.0575] }]);
  const summary = [
    "The task (Grok's reading of the YOLO report):",
    'Put the orange screw into the blue bucket.',
    '',
    'YOLO report:',
    'Put the Red mug into the blue object.',
    'Objects in the scene: red object, blue object.',
  ].join('\n');
  const cmd = goalToVoiceCommand(summary);
  assert.ok(cmd);
  assert.equal(cmd!.calls[0].args.object, 'Red mug');
  assert.equal(cmd!.calls[0].args.destination, 'blue object');
  const doc = skillFromVoice(cmd!, 'skill_camera_sentence');
  assert.equal(doc?.steps.find((s) => s.action === 'PICK')?.target, 'red_mug');
  const spoken = [
    summary,
    'Their goal for this demonstration: "Put the white lid on the delivery zone."',
  ].join('\n');
  const goal = goalToVoiceCommand(spoken);
  assert.equal(goal?.calls[0].args.object, 'white lid');
  rememberTaughtObjects([]);
});

check('a teach summary uses the quoted goal, not the YOLO report', () => {
  const summary = [
    'The task (Grok\'s reading of the YOLO report):',
    'Their goal for this demonstration: "Put the orange screw in the blue bucket."',
    '',
    'Objects in the scene: none recognised.',
  ].join('\n');
  const cmd = goalToVoiceCommand(summary);
  assert.ok(cmd);
  assert.equal(cmd!.text, 'Put the orange screw in the blue bucket.');
  assert.equal(cmd!.calls[0].args.destination, 'blue bucket');
});

check('simulation runs a learned skill without a yes; a real arm does not', () => {
  assert.equal(stackIsSimulation(undefined, 'mock'), true);
  assert.equal(stackIsSimulation(undefined, 'robodk_sim'), true);
  assert.equal(stackIsSimulation(undefined, ''), false);
  assert.equal(stackIsSimulation(false, 'mock'), false);
  assert.equal(stackIsSimulation(true, ''), true);
  assert.equal(learnedSkillRunsNow(undefined, 'mock', 'http://127.0.0.1:8080'), true);
  assert.equal(learnedSkillRunsNow(false, 'mock', 'http://127.0.0.1:8080'), false);
  assert.equal(learnedSkillRunsNow(undefined, '', 'http://127.0.0.1:8080'), false);
  assert.equal(learnedSkillRunsNow(undefined, '', ''), true);
  const mockHealth = {
    simulation: true,
    physical_arm: { sim: false, note: 'no physical UR driver' },
  };
  assert.equal(simFromHealth(mockHealth), true);
  assert.equal(simFromHealth({ simulation: false, physical_arm: { sim: false } }), false);
  assert.equal(simFromHealth({ physical_arm: { sim: true } }), true);
  assert.equal(simFromHealth({}), undefined);
  // The Skills card used to read only physical_arm.sim, which is false here, and then offered the on-screen sketch.
  assert.equal(mockHealth.physical_arm.sim, false);
  assert.equal(simulationFromStatus(mockHealth, ''), true);
  assert.equal(simulationFromStatus(mockHealth, 'mock'), true);
  assert.equal(simulationFromStatus({ simulation: false, physical_arm: { sim: false } }, 'mock'), false);
  assert.equal(simulationFromStatus(undefined, 'mock'), true);
  assert.equal(simulationFromStatus(undefined, 'robodk_sim'), true);
  assert.equal(simulationFromStatus(undefined, ''), false);
  assert.equal(simulationFromStatus({ physical_arm: { sim: true } }, ''), true);
});

check('a desktop simulation asks the bridge to refuse a physical arm', () => {
  assert.deepEqual(
    armMotionHeaders({ toArm: true, armTargetReal: false, bridgeSimKnown: undefined, desktopBackend: 'mock' }),
    { 'X-Require-Sim': '1' },
  );
  assert.deepEqual(
    armMotionHeaders({ toArm: true, armTargetReal: false, bridgeSimKnown: false, desktopBackend: 'mock' }),
    {},
  );
  assert.deepEqual(
    armMotionHeaders({ toArm: true, armTargetReal: true, bridgeSimKnown: true, desktopBackend: 'mock' }),
    { 'X-Arm-Target': 'real' },
  );
  assert.deepEqual(
    armMotionHeaders({ toArm: true, armTargetReal: false, bridgeSimKnown: undefined, desktopBackend: '' }),
    {},
  );
});

check('a saved skill names the selected arm', () => {
  assert.equal(armLabel({ brand: 'UFACTORY', model: 'xArm5' }), 'UFACTORY xArm5');
  assert.equal(armLabel({ brand: 'KUKA', model: 'KUKA KR 6' }), 'KUKA KR 6');
  const cmd: VoiceCommand = {
    id: 'c-arm',
    text: 'Put the orange screw in the blue bucket.',
    calls: [{ name: 'arm_pick_and_place', args: { object: 'orange screw', destination: 'blue bucket' } }],
  };
  const named = skillFromVoice(cmd, 'skill_xarm', 'UFACTORY xArm5');
  assert.equal(named!.robot.model, 'UFACTORY xArm5');
  assert.equal(named!.robot.device, 'arm');
  const fallback = skillFromVoice(cmd, 'skill_ur_default');
  assert.equal(fallback!.robot.model, 'Universal Robots UR5e');
  rememberActiveArm('UFACTORY xArm5');
  try {
    assert.equal(newSkill('arm').robot.model, 'UFACTORY xArm5');
    assert.equal(skillFromVoice(cmd, 'skill_selected')!.robot.model, 'UFACTORY xArm5');
  } finally {
    rememberActiveArm(null);
  }
  assert.equal(newSkill('arm').robot.model, 'Universal Robots UR5e');
  rememberActiveArm(undefined);
  const holder = globalThis as { window?: { __MOTIQ_DESKTOP__?: { MOTIQ_DESKTOP?: string; MOTIQ_ARM_MODEL?: string } } };
  const prevWindow = holder.window;
  holder.window = { __MOTIQ_DESKTOP__: { MOTIQ_DESKTOP: '1', MOTIQ_ARM_MODEL: 'UFACTORY xArm5' } };
  try {
    assert.equal(activeArmModel(), 'UFACTORY xArm5');
    assert.equal(skillFromVoice(cmd, 'skill_injected')!.robot.model, 'UFACTORY xArm5');
  } finally {
    rememberActiveArm(null);
    holder.window = prevWindow;
  }
  assert.equal(newSkill('arm').robot.model, 'Universal Robots UR5e');
  assert.equal(simulationRunsThisArm('Universal Robots UR5e', 'UR5e (robot_controller)'), true);
  assert.equal(simulationRunsThisArm('UFACTORY xArm5', 'UR5e (robot_controller)'), false);
  assert.equal(simulationRunsThisArm('UFACTORY xArm5', 'xArm5 (robot_controller)'), true);
  assert.equal(simulationRunsThisArm('KUKA KR 6', 'KR 6 (robot_controller)'), true);
  assert.equal(simulationRunsThisArm('UFACTORY xArm5', ''), true);
  assert.match(otherArmSimMessage('UFACTORY xArm5', 'UR5e (robot_controller)'), /Choose UFACTORY xArm5/);
  assert.equal(/robot_controller|python|RoboDK/i.test(otherArmSimMessage('UFACTORY xArm5', 'UR5e (robot_controller)')), false);
});

check('another arm is not refused by the UR5e sketch', () => {
  assert.equal(isTemplateArm(null), true);
  assert.equal(isTemplateArm('Universal Robots UR5e'), true);
  assert.equal(isTemplateArm('UFACTORY xArm5'), false);
  assert.equal(sketchRefusal('MOVE_ABOVE: (0.9000, 0.1000, 0.2000) is out of reach'), true);
  assert.equal(sketchRefusal('MOVE_ABOVE: no object "widget". Known: none'), false);
  const step = {
    id: 'step_001',
    action: 'VISIT' as const,
    primitive_sequence: [{ primitive: 'MOVE_TO_POSE', parameters: { x: 2, y: 0, z: 0.3 } }],
  };
  const base = {
    id: 'far',
    name: 'Reach past the sketch',
    description: 'Move far',
    device: 'arm' as const,
    icon: 'flash-outline' as const,
    steps: [step],
  };
  const other = dryRun(makeSkill({ ...base, robotModel: 'UFACTORY xArm5' }));
  assert.equal(other.error, undefined);
  assert.ok(other.warnings.some((w) => w.includes('home, pick, and place')));
  const ur = dryRun(makeSkill({ ...base, id: 'far-ur', robotModel: 'Universal Robots UR5e' }));
  assert.ok(ur.error);
  const far = 'MOVE_TO_POSE: (2.0000, 0.0000, 0.3000) is out of reach';
  assert.equal(sketchDefersToBridge('UFACTORY xArm5', far, true), true);
  assert.equal(sketchDefersToBridge('Universal Robots UR5e', far, true), false);
  assert.equal(sketchDefersToBridge('UFACTORY xArm5', far, false), false);
  assert.equal(armOpts(makeSkill({ ...base, robotModel: 'UFACTORY xArm5' })).model, 'UFACTORY xArm5');
});

check('synthetic desktop leaves the camera off', () => {
  assert.equal(cameraStartsOn(true, null, 'synthetic'), false);
  assert.equal(cameraStartsOn(true, null, 'webcam'), true);
  assert.equal(cameraStartsOn(true, 'off', 'webcam'), false);
  assert.equal(cameraStartsOn(true, 'on', 'synthetic'), true);
  assert.equal(cameraStartsOn(false, null, 'synthetic'), true);
});

check('another arm is not failed as the UR5e cell', () => {
  const step = {
    id: 'step_001',
    action: 'VISIT' as const,
    primitive_sequence: [{ primitive: 'MOVE_TO_POSE', parameters: { x: 0.3, y: 0, z: 0.2 } }],
  };
  const other = checkHardware(makeSkill({ id: 'hw-x', name: 'x', description: 'x', device: 'arm', icon: 'flash-outline', steps: [step], robotModel: 'UFACTORY xArm5' }), null);
  assert.equal(other?.verdict, 'yes');
  assert.equal(other?.blockers.length, 0);
  assert.match(other?.summary ?? '', /RoboDK/);
  const ur = checkHardware(makeSkill({ id: 'hw-ur', name: 'u', description: 'u', device: 'arm', icon: 'flash-outline', steps: [step], robotModel: 'Universal Robots UR5e' }), null);
  assert.equal(ur?.robot, 'Universal Robots UR5e');
});

check('speed and the sketch name the selected arm', () => {
  assert.equal(/ur5e/i.test(armSpeedHint()), false);
  assert.match(sketchDisclaimer('Universal Robots UR5e'), /UR5e/);
  assert.match(sketchDisclaimer('UFACTORY xArm5'), /RoboDK/);
  assert.equal(/UR5e/.test(sketchDisclaimer('UFACTORY xArm5')), false);
});

check('a mock run is not labeled RoboDK or a tablet', () => {
  assert.equal(simRunLabel('mock', true), 'Run');
  assert.equal(simRunLabel('robodk_sim', true), 'Run in RoboDK');
  assert.equal(simPlaceName('mock', true), 'Mock');
  assert.equal(simPlaceName('robodk_sim', false), 'RoboDK');
  assert.equal(/tablet|UR5e/i.test(onDeviceSimHint(true)), false);
  assert.match(onDeviceSimHint(true), /this computer/);
});

check('a mock run does not say URSim', () => {
  const mock = runPlacePhrase({ steps: 3, where: 'real', desktop: true, backend: 'mock', bridgeSim: true });
  assert.equal(mock, '3 steps in Mock');
  assert.equal(/URSim|RoboDK|tablet/i.test(mock), false);
  assert.equal(
    runPlacePhrase({ steps: 3, where: 'real', desktop: true, backend: 'robodk_sim', bridgeSim: true }),
    '3 steps in RoboDK',
  );
  assert.equal(
    runPlacePhrase({ steps: 1, where: 'robot', desktop: true, backend: 'mock', bridgeSim: true }),
    '1 step on the real arm',
  );
  assert.equal(
    runPlacePhrase({ steps: 2, where: 'sim', desktop: true, backend: 'mock', bridgeSim: false }),
    '2 steps on this computer',
  );
  const cams = visibleCameras(true, [{ id: 'tablet' }, { id: 'vision-arm' }]);
  assert.deepEqual(cams.map((c) => c.id), ['vision-arm']);
  assert.equal(visibleCameras(true, [{ id: 'tablet' }])[0].id, 'tablet');
  assert.equal(visibleCameras(false, [{ id: 'tablet' }])[0].id, 'tablet');
});

check('desktop skills keep the example and the learned ones', () => {
  const rows = [
    { skill: { id: 'arm_touch_blue_bucket_01' }, app: { builtin: true } },
    { skill: { id: 'arm_locate_orange_screw_03' }, app: { builtin: true } },
    { skill: { id: 'arm_push_blue_bucket_01' }, app: { builtin: true } },
    { skill: { id: 'arm_overview' }, app: { builtin: true } },
    { skill: { id: 'arm_sim_screw_in_bucket' }, app: { builtin: true } },
    { skill: { id: 'skill_learned' }, app: { builtin: false } },
  ];
  assert.deepEqual(
    skillsOnPage(true, rows).map((s) => s.skill.id),
    ['arm_overview', 'arm_sim_screw_in_bucket', 'skill_learned'],
  );
  assert.equal(skillsOnPage(false, rows).length, rows.length);
});

check('voice on desktop is not offered the UR catalog', () => {
  const briefs = voiceSkillBriefs(true, [
    { skill: { id: 'arm_touch_blue_bucket_01', name: 'Touch', description: 'force sensor' }, app: { builtin: true } },
    { skill: { id: 'arm_overview', name: 'Overview', description: 'look' }, app: { builtin: true } },
    {
      skill: { id: 'learned', name: 'Mine', description: 'file' },
      app: { builtin: false },
      intent: { natural_language_instruction: 'put it away' },
    },
  ]);
  assert.deepEqual(briefs.map((b) => b.id), ['arm_overview', 'learned']);
  assert.equal(briefs[1].description, 'put it away');
  const offered = [
    { skill: { id: 'arm_touch_blue_bucket_01', name: 'Touch', description: 'force sensor' }, app: { builtin: true } },
    { skill: { id: 'learned', name: 'Mine', description: 'file' }, app: { builtin: false } },
  ];
  assert.equal(voiceMayRun(true, offered, 'arm_touch_blue_bucket_01'), false);
  assert.equal(voiceMayRun(true, offered, 'learned'), true);
  assert.equal(voiceMayRun(false, offered, 'arm_touch_blue_bucket_01'), true);
  assert.equal(voiceSkillBriefs(false, [
    { skill: { id: 'arm_touch_blue_bucket_01', name: 'Touch', description: 'force sensor' }, app: { builtin: true } },
  ]).length, 1);
});

check('desktop skills hide the cell tools', () => {
  assert.equal(showCellCards(true), false);
  assert.equal(showCellCards(false), true);
});

check('desktop ignores a voice key baked into the page', () => {
  const prev = process.env.EXPO_PUBLIC_XAI_API_KEY;
  const prevWindow = (globalThis as { window?: unknown }).window;
  process.env.EXPO_PUBLIC_XAI_API_KEY = 'xai-baked-into-the-bundle';
  (globalThis as { window?: unknown }).window = {
    __MOTIQ_DESKTOP__: {
      MOTIQ_DESKTOP: '1',
      EXPO_PUBLIC_XAI_API_KEY: 'xai-should-not-be-read',
      EXPO_PUBLIC_XAI_PROXY: 'http://127.0.0.1:9',
      MOTIQ_HAS_XAI_KEY: '1',
    },
  };
  try {
    assert.equal(env.xaiKey, '');
    assert.equal(env.xaiProxy, 'http://127.0.0.1:9');
    assert.equal(desktopHasVoiceKey(), true);
    assert.equal(JSON.stringify((globalThis as { window?: { __MOTIQ_DESKTOP__?: unknown } }).window?.__MOTIQ_DESKTOP__).includes('xai-baked-into-the-bundle'), false);
  } finally {
    if (prev === undefined) delete process.env.EXPO_PUBLIC_XAI_API_KEY;
    else process.env.EXPO_PUBLIC_XAI_API_KEY = prev;
    (globalThis as { window?: unknown }).window = prevWindow;
  }
});

check('desktop errors do not name a shell command', () => {
  const lines = [
    teachMissingHint(true),
    teachMissingTitle(true),
    cameraMissingHint(true),
    voiceKeyMissingHint(true),
    armMissingHint(true),
  ];
  for (const line of lines) {
    assert.equal(/python|npm |npx |run\.py|EXPO_PUBLIC|\.env|0\.0\.0\.0/.test(line), false, line);
  }
  assert.match(teachMissingHint(true), /still starting/);
  assert.equal(/python|run\.py/.test(teachMissingHint(false)), false);
});

check('a wrapped camera miss is still a miss', () => {
  const wrapped = 'The task (Grok\'s reading of the YOLO report):\nThe camera did not see a clear move. The skill uses what you said.';
  assert.equal(cameraMissedMove(wrapped), true);
  assert.equal(cameraMissedMove('Put the orange screw into the blue bucket.\nActions, in order:'), false);
});

check('desktop arm notices do not name the bridge', () => {
  assert.equal(/bridge/i.test(armMissingHint(true)), false);
  assert.equal(armOfflineHint(true), 'The arm is not answering.');
  assert.equal(/bridge/i.test(armOfflineHint(true)), false);
  assert.equal(catalogNotice(true, "Can't reach the bridge: failed"), 'The arm list is still starting.');
  assert.equal(armStatusLabel(true, 'Config incomplete'), 'Needs a check');
  assert.equal(armStatusLabel(true, 'Model missing'), 'Needs a RoboDK file');
  assert.equal(armStatusLabel(true, 'Ready'), 'Ready');
  assert.equal(armCanBeSelected('Ready'), true);
  assert.equal(armCanBeSelected('Model missing'), false);
  assert.equal(armCanBeSelected('Config incomplete'), false);
  assert.equal(armStatusLabel(false, 'Config incomplete'), 'Config incomplete');
});

check('desktop import asks for a RoboDK file and hides the shell', () => {
  assert.deepEqual(importArmBody('/tmp/Arm.robot'), { source: '/tmp/Arm.robot', select: true });
  const down = importFailureNotice(
    true,
    'robot-chooser not running (cd robot-chooser && ../robot_controller/.venv/bin/python -m robot_chooser serve): ConnectError',
  );
  assert.equal(/python|robot-chooser|\.venv|cd |20500/.test(down), false);
  assert.match(down, /still starting/);
  const closed = importFailureNotice(true, 'ConnectionRefusedError: [Errno 111] Connection refused to port 20500');
  assert.equal(closed, 'Start RoboDK, then import the arm.');
  assert.equal(/python|EXPO_PUBLIC/.test(catalogNotice(true, 'EXPO_PUBLIC_ARM_URL is not set')), false);
});

check('desktop settings never tell the user to start a server', () => {
  assert.equal(voiceKeyStatus(true), 'Voice key saved');
  assert.equal(voiceKeyStatus(false), 'No voice key');
  for (const line of [chooserMissingHint(true), chooserMissingHint(false), hardwareHint(true)]) {
    assert.equal(/python|0\.0\.0\.0|:\d{2,5}/.test(line), false);
  }
  assert.match(hardwareHint(true), /RoboDK/);
  assert.match(chooserMissingHint(true), /still starting/);
  assert.equal(armSelectNotice('UFACTORY xArm5', 'ready'), 'UFACTORY xArm5 is the active arm.');
  assert.equal(armSelectNotice('UFACTORY xArm5', 'starting', 'Show Motion is not ready yet'), 'UFACTORY xArm5 saved. Show Motion is not ready yet');
  assert.equal(armSelectNotice('UFACTORY xArm5', 'unavailable'), 'UFACTORY xArm5 saved. Restart Motiq to apply.');
  assert.equal(/python|bridge/i.test(armSelectNotice('UFACTORY xArm5', 'starting')), false);
});

check('an unclear sentence does not invent a skill', () => {
  assert.equal(goalToVoiceCommand('Move the arm a bit.'), null);
});

check('a color without a piece name is a guess, and the named piece is not', () => {
  const guessed = skillFromVoice({
    id: 'color',
    text: 'Put the orange object into the blue object.',
    calls: [{ name: 'arm_pick_and_place', args: { object: 'orange object', destination: 'blue object' } }],
  }, 'skill_color_guess');
  assert.ok(guessed);
  assert.deepEqual(guessed!.steps.map((s) => s.action), ['DETECT', 'PICK', 'PLACE']);
  assert.equal(guessed!.steps[1].target, 'orange_screw_03');
  assert.equal(guessed!.steps[2].target, 'blue_bucket_01');
  assert.match(guessed!.interpretation?.uncertainties?.join(' ') ?? '', /Teach the object/);
  const named = skillFromVoice({
    id: 'named',
    text: 'Put the orange screw into the blue bucket.',
    calls: [{ name: 'arm_pick_and_place', args: { object: 'orange screw', destination: 'blue bucket' } }],
  }, 'skill_named_piece');
  assert.equal((named!.interpretation?.uncertainties ?? []).length, 0);
  const mug = skillFromVoice({
    id: 'mug',
    text: 'Put the red mug into the blue bucket.',
    calls: [{ name: 'arm_pick_and_place', args: { object: 'red mug', destination: 'blue bucket' } }],
  }, 'skill_red_mug');
  const blocked = physicalBlock(mug!, true, true, false) ?? '';
  assert.match(blocked, /Teach the red mug in Settings/);
  assert.equal(/real arm|Grok|object_red_mug|orange_screw/i.test(blocked), false);
  assert.match(physicalBlock(mug!, true, false, false) ?? '', /Teach the red mug/);
  rememberTaughtObjects([{ id: 'red_mug', name: 'Red mug', aliases: ['mug'], role: 'pickable', spot: 'free', grasp_m: [-0.62, 0.32, 0.0575] }]);
  try {
    const taught = skillFromVoice({
      id: 'taught-mug',
      text: 'Put the red mug into the blue bucket.',
      calls: [{ name: 'arm_pick_and_place', args: { object: 'red mug', destination: 'blue bucket' } }],
    }, 'skill_taught_mug');
    assert.equal(taught!.steps[1].target, 'red_mug');
    assert.equal(taught!.steps[2].target, 'blue_bucket_01');
    const fromCamera = skillFromVoice({
      id: 'camera-mug',
      text: 'Put the Red mug into the blue object.',
      calls: [{ name: 'arm_pick_and_place', args: { object: 'Red mug', destination: 'blue object' } }],
    }, 'skill_camera_mug');
    assert.equal(fromCamera!.steps[1].target, 'red_mug');
    assert.equal(fromCamera!.steps[2].target, 'blue_bucket_01');
    assert.equal(worldFromEnv(taught!.environment.objects).red_mug.location.y, 0.32);
    assert.match((taught!.interpretation?.uncertainties ?? []).join(' '), /free spot/);
    assert.match((taught!.interpretation?.uncertainties ?? []).join(' '), /not a measured position/);
    assert.equal(physicalBlock(taught!, true, true, false), null);
  } finally {
    rememberTaughtObjects([]);
  }
});

check('a color names the one saved object of that color', () => {
  rememberTaughtObjects([
    { id: 'red_mug', name: 'Red mug', aliases: ['mug'], role: 'pickable', spot: 'free', grasp_m: [-0.62, 0.32, 0.0575] },
    { id: 'orange_mug', name: 'Orange mug', aliases: ['mug'], role: 'pickable', spot: 'free', grasp_m: [-0.62, 0.16, 0.0575] },
  ]);
  try {
    const red = skillFromVoice({
      id: 'color-red',
      text: 'Put the red object into the blue object.',
      calls: [{ name: 'arm_pick_and_place', args: { object: 'red object', destination: 'blue object' } }],
    }, 'skill_color_red');
    assert.equal(red!.steps[1].target, 'red_mug');
    assert.equal(red!.steps[2].target, 'blue_bucket_01');
    assert.equal(worldFromEnv(red!.environment.objects).red_mug.location.y, 0.32);
    const note = (red!.interpretation?.uncertainties ?? []).join(' ');
    assert.match(note, /free spot/);
    assert.equal(/orange screw/i.test(note), false);
    const orange = skillFromVoice({
      id: 'color-orange',
      text: 'Put the orange object into the blue bucket.',
      calls: [{ name: 'arm_pick_and_place', args: { object: 'orange object', destination: 'blue bucket' } }],
    }, 'skill_color_orange');
    assert.equal(orange!.steps[1].target, 'orange_mug');
    assert.equal(/orange_screw|Teach the object/i.test((orange!.interpretation?.uncertainties ?? []).join(' ')), false);
    rememberTaughtObjects([
      { id: 'red_mug', name: 'Red mug', aliases: ['mug'], role: 'pickable' },
      { id: 'red_cup', name: 'Red cup', aliases: [], role: 'pickable' },
    ]);
    const both = skillFromVoice({
      id: 'two-red',
      text: 'Put the red object into the blue bucket.',
      calls: [{ name: 'arm_pick_and_place', args: { object: 'red object', destination: 'blue bucket' } }],
    }, 'skill_two_red');
    assert.equal(both!.steps[1].target, 'object_red_object');
    const cube = skillFromVoice({
      id: 'cube',
      text: 'Pick up the red cube.',
      calls: [{ name: 'arm_pick', args: { object: 'red cube' } }],
    }, 'skill_red_cube_kept');
    assert.equal(cube!.steps[1].target, 'object_red_cube');
    rememberTaughtObjects([{ id: 'blue_cup', name: 'Blue cup', role: 'pickable' }]);
    const place = skillFromVoice({
      id: 'blue-place',
      text: 'Put the orange screw into the blue object.',
      calls: [{ name: 'arm_pick_and_place', args: { object: 'orange screw', destination: 'blue object' } }],
    }, 'skill_blue_place');
    assert.equal(place!.steps[1].target, 'orange_screw_03');
    assert.equal(place!.steps[2].target, 'blue_bucket_01');
  } finally {
    rememberTaughtObjects([]);
  }
});

check('a tap on a real arm still needs approval when full access is on', () => {
  const doc = typedSkill('Put the orange screw in the blue bucket.');
  assert.ok(doc);
  const prev = fullAccess();
  setFullAccess(true);
  try {
    assert.match(physicalBlock(doc!, true, false, false) ?? '', /Approve/);
    assert.equal(physicalBlock(doc!, true, false, true), null);
    assert.equal(physicalBlock(doc!, true, true, false), null);
  } finally {
    setFullAccess(prev);
  }
});

check('a mock simulation runs a new skill without approval', () => {
  const doc = typedSkill('Put the orange screw in the blue bucket.');
  assert.ok(doc);
  assert.equal(doc!.safety?.physical_execution_allowed, false);
  const prev = fullAccess();
  setFullAccess(false);
  try {
    assert.equal(physicalBlock(doc!, true, simulationSkipsApproval(true, 'mock', true)), null);
    assert.equal(physicalBlock(doc!, true, simulationSkipsApproval(true, 'robodk_sim', false)), null);
    assert.equal(physicalBlock(doc!, true, simulationSkipsApproval(false, '', true)), null);
    assert.match(physicalBlock(doc!, true, simulationSkipsApproval(true, '', false)) ?? '', /Approve/);
    assert.match(physicalBlock(doc!, true, simulationSkipsApproval(false, '', false)) ?? '', /Approve/);
  } finally {
    setFullAccess(prev);
  }
});

check('a video skill can run before the screen refreshes', () => {
  const doc = {
    skill: { id: 'skill_seen_run', name: 'Put the orange object into the blue object', description: 'from the camera' },
    app: { builtin: false },
  };
  assert.equal(voiceMayRun(true, [], doc.skill.id), false);
  const list = rememberSkill([], doc);
  assert.equal(voiceMayRun(true, list, doc.skill.id), true);
  const updated = rememberSkill(list, { ...doc, skill: { ...doc.skill, name: 'Updated' } });
  assert.equal(updated.length, 1);
  assert.equal(updated[0].skill.name, 'Updated');
});

check('a taught object can be approved for the real arm', () => {
  rememberTaughtObjects([{ id: 'red_mug', name: 'Red mug', aliases: ['mug'], role: 'pickable' }]);
  try {
    const doc = skillFromVoice({
      id: 'real-mug',
      text: 'Put the red mug into the blue bucket.',
      calls: [{ name: 'arm_pick_and_place', args: { object: 'red mug', destination: 'blue bucket' } }],
    }, 'skill_real_mug');
    assert.equal(realArmProblems(doc!).length, 0);
    const blocked = physicalBlock(doc!, true, false, false) ?? '';
    assert.match(blocked, /Approve/);
    assert.equal(/only pick/i.test(blocked), false);
  } finally {
    rememberTaughtObjects([]);
  }
});

check('unknown object is kept with uncertainty note', () => {
  const cmd: VoiceCommand = {
    id: 'c3',
    text: 'Pick up the red cube.',
    calls: [{ name: 'arm_pick', args: { object: 'red cube' } }],
  };
  const doc = skillFromVoice(cmd, 'skill_voice_test_3');
  assert.ok(doc);
  assert.ok((doc!.interpretation?.uncertainties?.length ?? 0) > 0);
});

async function selectedArmReachesTheBridge() {
  const step = {
    id: 'step_001',
    action: 'VISIT' as const,
    primitive_sequence: [{ primitive: 'MOVE_TO_POSE', parameters: { x: 2, y: 0, z: 0.3 } }],
  };
  const base = {
    id: 'bridge-far',
    name: 'Reach past the sketch',
    description: 'Move far',
    device: 'arm' as const,
    icon: 'flash-outline' as const,
    steps: [step],
  };
  const calls: string[] = [];
  const pose = await runArm(
    'MOVE_TO_POSE',
    { x: 2, y: 0, z: 0.3 },
    async () => {
      throw new Error('a jog must not reach the bridge for another arm');
    },
    armOpts(makeSkill({ ...base, robotModel: 'UFACTORY xArm5' })),
  );
  assert.equal(pose.ok, false);
  assert.match(pose.error ?? '', /home, pick, and place/);
  resetArm();
  const up = await runArm(
    'MOVE_UP',
    { distance_m: 0.05 },
    async () => {
      throw new Error('a small jog must not reach the bridge for another arm');
    },
    armOpts(makeSkill({ ...base, id: 'bridge-up', robotModel: 'UFACTORY xArm5' })),
  );
  assert.equal(up.ok, false);
  assert.match(up.error ?? '', /home, pick, and place/);
  resetArm();
  setWorld(
    worldFromEnv([
      {
        id: 'far_block',
        name: 'far block',
        category: 'object',
        initial_state: { location: { x: 2, y: 0, z: 0.2 } },
      },
    ]),
  );
  const above = await runArm(
    'MOVE_ABOVE',
    { target: 'far_block' },
    async (tool) => {
      calls.push(tool);
      return { ok: true };
    },
    armOpts(makeSkill({ ...base, id: 'bridge-above', robotModel: 'UFACTORY xArm5' })),
  );
  assert.equal(above.ok, true, above.error);
  assert.deepEqual(calls, ['move_above']);
  resetArm();
  const ur = await runArm(
    'MOVE_UP',
    { distance_m: 0.05 },
    async (tool) => {
      calls.push(tool);
      return { ok: true };
    },
    armOpts(makeSkill({ ...base, id: 'bridge-ur', robotModel: 'Universal Robots UR5e' })),
  );
  assert.equal(ur.ok, true, ur.error);
  assert.deepEqual(calls, ['move_above', 'move_up']);
}

check('a spoken color is the saved object before it reaches the arm', () => {
  rememberTaughtObjects([{ id: 'red_mug', name: 'Red mug', aliases: ['mug'], role: 'pickable' }]);
  assert.equal(knownSpokenId('red object', 'object'), 'red_mug');
  assert.equal(knownSpokenId('red_mug', 'object'), 'red_mug');
  assert.equal(knownSpokenId('widget', 'object'), undefined);
  assert.equal(knownSpokenId('blue object', 'dest'), 'blue_bucket_01');
  assert.deepEqual(
    armTaskArgs('pick_and_place', { object: 'red object', destination: 'blue object' }),
    { object: 'red_mug', destination: 'blue_bucket_01' },
  );
  rememberTaughtObjects([]);
});

async function catalogLoadsBeforeTheDraft() {
  rememberTaughtObjects([]);
  (globalThis as { window?: unknown }).window = {
    __MOTIQ_DESKTOP__: { EXPO_PUBLIC_ARM_URL: 'http://127.0.0.1:9', EXPO_PUBLIC_BRIDGE_KEY: 'test' },
  };
  const prev = globalThis.fetch;
  let posted: Record<string, unknown> | undefined;
  globalThis.fetch = (async (url: unknown, init?: { body?: string }) => {
    const path = String(url);
    if (path.endsWith('/robots/objects')) {
      return {
        ok: true,
        json: async () => ({
          ok: true,
          objects: [{ id: 'red_mug', name: 'Red mug', aliases: ['mug'], role: 'pickable', spot: 'free', grasp_m: [-0.62, 0.32, 0.0575] }],
        }),
      };
    }
    assert.match(path, /\/tools\/pick_and_place$/);
    posted = JSON.parse(String(init?.body ?? '{}')) as Record<string, unknown>;
    return { ok: true, json: async () => ({ ok: true, did: 'picked up the red mug' }) };
  }) as typeof fetch;
  try {
    const out = await generateSkill('Put the red object into the blue bucket.');
    assert.equal(out.doc.steps[1].target, 'red_mug');
    const place = out.doc.steps.find((s) => s.action === 'PLACE');
    assert.equal(place?.target, 'blue_bucket_01');
    rememberTaughtObjects([]);
    const ran = await runTool('arm_pick_and_place', { object: 'red object', destination: 'blue object' });
    assert.equal(ran.ok, true);
    assert.equal(posted?.object, 'red_mug');
    assert.equal(posted?.destination, 'blue_bucket_01');
  } finally {
    globalThis.fetch = prev;
    rememberTaughtObjects([]);
    delete (globalThis as { window?: unknown }).window;
  }
  console.log('ok  a skill loads saved objects before it is drafted');
}

async function clearSentenceSkipsTheModel() {
  rememberTaughtObjects([{ id: 'red_mug', name: 'Red mug', aliases: ['mug'], role: 'pickable', spot: 'free', grasp_m: [-0.62, 0.32, 0.0575] }]);
  (globalThis as { window?: unknown }).window = {
    __MOTIQ_DESKTOP__: { MOTIQ_DESKTOP: '1', EXPO_PUBLIC_XAI_PROXY: 'http://127.0.0.1:9' },
  };
  const prev = globalThis.fetch;
  let calls = 0;
  globalThis.fetch = (async () => {
    calls += 1;
    throw new Error('the model was called');
  }) as typeof fetch;
  try {
    const out = await generateSkill('Put the red object into the blue object.');
    assert.equal(calls, 0);
    assert.equal(out.doc.steps[1].target, 'red_mug');
    await assert.rejects(() => generateSkill('Wave at the table.'), /model was called|xAI|key/i);
    assert.equal(calls, 1);
  } finally {
    globalThis.fetch = prev;
    rememberTaughtObjects([]);
    delete (globalThis as { window?: unknown }).window;
  }
  console.log('ok  a clear sentence keeps the saved object when a model is configured');
}

async function unknownColorAsksToBeTaught() {
  rememberTaughtObjects([]);
  (globalThis as { window?: unknown }).window = {
    __MOTIQ_DESKTOP__: {
      MOTIQ_DESKTOP: '1',
      MOTIQ_BACKEND: 'mock',
      EXPO_PUBLIC_ARM_URL: 'http://127.0.0.1:9',
      EXPO_PUBLIC_BRIDGE_KEY: 'test',
    },
  };
  const prev = globalThis.fetch;
  globalThis.fetch = (async (url: unknown) => {
    if (String(url).endsWith('/robots/objects')) {
      return { ok: true, json: async () => ({ ok: true, objects: [] }) };
    }
    throw new Error('unexpected ' + String(url));
  }) as typeof fetch;
  try {
    const out = await generateSkill('Put the red object into the blue object.');
    assert.equal(out.doc.steps.find((s) => s.action === 'PICK')?.target, 'object_red_object');
    assert.match(out.problems.join('\n'), /Teach the red object in Settings/);
    assert.equal(/real arm/i.test(out.problems.join('\n')), false);
    const known = await generateSkill('Put the orange screw in the blue bucket.');
    assert.deepEqual(known.problems, []);
  } finally {
    globalThis.fetch = prev;
    rememberTaughtObjects([]);
    delete (globalThis as { window?: unknown }).window;
  }
  console.log('ok  an unknown red object asks to be taught');
}

check('a taught name replaces the unknown object on the saved skill', () => {
  rememberTaughtObjects([]);
  const draft = typedSkill('Put the red object into the blue object.');
  const italian = typedSkill("Metti l'oggetto rosso nel secchio blu.");
  const screw = typedSkill('Put the orange screw in the blue bucket.');
  assert.ok(draft && italian && screw);
  assert.equal(draft.steps.find((s) => s.action === 'PICK')?.target, 'object_red_object');
  assert.match(String(italian.steps.find((s) => s.action === 'PICK')?.target), /^object_/);
  assert.equal(retargetTaughtSkill(draft), draft);
  rememberTaughtObjects([{ id: 'red_mug', name: 'Red mug', role: 'pickable', aliases: ['red mug'] }]);
  const next = retargetTaughtSkill(draft);
  assert.notEqual(next, draft);
  assert.equal(next.steps.find((s) => s.action === 'PICK')?.target, 'red_mug');
  assert.equal(next.steps.find((s) => s.action === 'DETECT')?.target, 'red_mug');
  assert.equal(next.steps.find((s) => s.action === 'PLACE')?.target, 'blue_bucket_01');
  assert.equal(next.environment.objects.some((o) => o.id === 'red_mug'), true);
  assert.equal(retargetTaughtSkill(next), next);
  assert.equal(retargetTaughtSkill(screw), screw);
  assert.equal(retargetTaughtSkill(italian).steps.find((s) => s.action === 'PICK')?.target, 'red_mug');
  rememberTaughtObjects([]);
});

unknownColorAsksToBeTaught()
  .then(() => catalogLoadsBeforeTheDraft())
  .then(() => clearSentenceSkipsTheModel())
  .then(() => selectedArmReachesTheBridge())
  .then(() => {
    if (failed) {
      console.error(`\n${failed} failed`);
      process.exit(1);
    }
    console.log('ok  a selected arm sends a sketch refusal to the bridge');
    console.log('\nall voice→skill checks passed');
  })
  .catch((e) => {
    console.error('FAIL async voice check\n ', e?.message ?? e);
    process.exit(1);
  });
