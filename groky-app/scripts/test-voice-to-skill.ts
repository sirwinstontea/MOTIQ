// Voice tool calls → skill.json (no Expo / network).
// Run: npx tsx scripts/test-voice-to-skill.ts
import assert from 'node:assert/strict';
import { goalToVoiceCommand, skillFromVoice, voiceSignature, isRobotTool, type VoiceCommand } from '../src/skills/fromVoice';
import { armLabel } from '../src/lib/activeArm';
import { cameraStartsOn } from '../src/lib/desktopConfig';
import { armMotionHeaders, learnedSkillRunsNow, simFromHealth, stackIsSimulation } from '../src/lib/simStack';
import { validateSkill } from '../src/skills/index';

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

check('a put-in sentence becomes a pick and place skill', () => {
  const cmd = goalToVoiceCommand('Put the orange screw in the blue bucket.');
  assert.ok(cmd);
  assert.equal(cmd!.calls[0].args.object, 'orange screw');
  assert.equal(cmd!.calls[0].args.destination, 'blue bucket');
  const doc = skillFromVoice(cmd!, 'skill_goal_text');
  assert.ok(doc);
  assert.equal(validateSkill(doc!).errors.length, 0);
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
});

check('synthetic desktop leaves the camera off', () => {
  assert.equal(cameraStartsOn(true, null, 'synthetic'), false);
  assert.equal(cameraStartsOn(true, null, 'webcam'), true);
  assert.equal(cameraStartsOn(true, 'off', 'webcam'), false);
  assert.equal(cameraStartsOn(true, 'on', 'synthetic'), true);
  assert.equal(cameraStartsOn(false, null, 'synthetic'), true);
});

check('an unclear sentence does not invent a skill', () => {
  assert.equal(goalToVoiceCommand('Move the arm a bit.'), null);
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

if (failed) {
  console.error(`\n${failed} failed`);
  process.exit(1);
}
console.log('\nall voice→skill checks passed');
