import test from 'node:test';
import assert from 'node:assert/strict';

import {
  PhoneOnboardingMachine,
  detectPlatformFromUA,
} from '../../src/companion/onboarding.ts';
import {
  ONBOARDING_PROTOCOL_VERSION,
  parseOnboardingPacket,
} from '../../src/companion/protocol.ts';

test('PhoneOnboardingMachine Android XR path enforces all steps and validates 2-pt calibration bounds', () => {
  const ob = new PhoneOnboardingMachine();
  assert.equal(ob.state.step, 'S0_CHECK');
  assert.equal(ob.isDeckUnlocked(), false);

  ob.evaluateChecks({
    secureContext: true,
    platform: 'android',
    xrSupported: true,
    hasMotionApi: true,
    nowMs: 1000,
  });
  assert.equal(ob.state.step, 'S1_LINK');
  assert.equal(ob.isDeckUnlocked(), false);

  ob.onRoomSelected('SB-9001', 1100);
  ob.onPeerOpen(1200);
  assert.equal(ob.state.step, 'S2_LINKED');
  assert.equal(ob.state.linked, true);

  ob.onHostHelloAck({ hostVersion: '5.4.0', region: 'head_face', side: 'left', nowMs: 1300 });
  assert.equal(ob.state.step, 'S3_MOTION');
  assert.equal(ob.state.hostAcked, true);
  assert.equal(ob.state.region, 'head_face');
  assert.equal(ob.state.side, 'left');

  ob.startMotionCheck(1350);
  for (let i = 0; i < 6; i++) {
    ob.onImuSample({ hz: 60, nowMs: 1400 + i * 20 });
  }
  assert.equal(ob.state.step, 'S4_TARE');
  assert.equal(ob.state.imuLive, true);

  // Jitter resets stillness progress, steady >= 1 s unlocks Tare
  for (let i = 0; i < 6; i++) {
    ob.onTareStillness({ omegaMagRadS: 0.01, dtMs: 100 });
  }
  assert.equal(ob.canFinishTare(), false);
  ob.onTareStillness({ omegaMagRadS: 0.45, dtMs: 100 });
  assert.equal(ob.canFinishTare(), false);

  for (let i = 0; i < 12; i++) {
    ob.onTareStillness({ omegaMagRadS: 0.01, dtMs: 100 });
  }
  assert.equal(ob.canFinishTare(), true);

  ob.onTareCaptured();
  assert.equal(ob.state.step, 'S5_XR');
  assert.equal(ob.state.tared, true);
  assert.equal(ob.isDeckUnlocked(), false);

  ob.onXrStarted({ depthSource: 'unavailable' });
  assert.equal(ob.state.step, 'S6_CAL');
  assert.equal(ob.state.xrActive, true);
  assert.equal(ob.state.depth.available, false);
  assert.equal(ob.state.depth.source, 'unavailable');

  // Reject too-close 2-pt calibration (e.g. 0.03 m)
  ob.onCalTap(1, undefined, undefined);
  assert.equal(ob.state.step, 'S6_CAL');
  ob.onCalTap(2, 0.03, false, 'Two calibration points too close (3.0 cm).');
  assert.equal(ob.state.step, 'S6_CAL');
  assert.equal(ob.state.calValid, false);
  assert.equal(ob.isDeckUnlocked(), false);

  // Accept valid 2-pt span (0.14 m)
  ob.onCalTap(1, undefined, undefined);
  ob.onCalTap(2, 0.14, true);
  assert.equal(ob.state.step, 'S7_READY');
  assert.equal(ob.state.calValid, true);
  assert.equal(ob.state.calDistanceM, 0.14);
  assert.equal(ob.isDeckUnlocked(), true);
});

test('PhoneOnboardingMachine iOS Showcase path records no_webxr_ios degradation and unlocks S7_READY', () => {
  assert.equal(detectPlatformFromUA('Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15'), 'ios');
  assert.equal(detectPlatformFromUA('Mozilla/5.0 (Linux; Android 14; Pixel 7) AppleWebKit/537.36 Chrome/131.0'), 'android');

  const ios = new PhoneOnboardingMachine();
  ios.evaluateChecks({
    secureContext: true,
    platform: 'ios',
    xrSupported: false,
    hasMotionApi: true,
    nowMs: 100,
  });
  assert.equal(ios.state.step, 'S1_LINK');

  ios.onRoomSelected('IOS-1', 110);
  ios.onPeerOpen(120);
  ios.onHostHelloAck({ hostVersion: '5.4.0', region: 'neck_bp', side: 'right', nowMs: 130 });
  for (let i = 0; i < 6; i++) {
    ios.onImuSample({ hz: 60, nowMs: 140 + i * 20 });
  }
  for (let i = 0; i < 12; i++) {
    ios.onTareStillness({ omegaMagRadS: 0.005, dtMs: 100 });
  }
  ios.onTareCaptured();
  assert.equal(ios.state.step, 'S5_XR');
  assert.equal(ios.isDeckUnlocked(), false);

  ios.confirmShowcaseMode('no_webxr_ios');
  assert.equal(ios.state.step, 'S7_READY');
  assert.equal(ios.state.showcaseMode, true);
  assert.ok(ios.state.degraded.includes('no_webxr_ios'));
  assert.equal(ios.isDeckUnlocked(), true);
});

test('PhoneOnboardingMachine watchdogs, visibilitychange, and recalibrate_required surface actionable errors', () => {
  const ob = new PhoneOnboardingMachine();
  const t0 = Date.now();
  ob.evaluateChecks({
    secureContext: true,
    platform: 'android',
    xrSupported: true,
    hasMotionApi: true,
    nowMs: t0,
  });
  ob.onRoomSelected('WD-1', t0);
  ob.onPeerOpen(t0);

  // HOST_NO_ACK triggers after host ack timeout
  assert.equal(ob.tickWatchdogs(t0 + 3500), true);
  assert.ok(ob.state.errors.some((e) => e.code === 'HOST_NO_ACK'));

  // Host ack arrives -> clears HOST_NO_ACK; start motion check without samples -> MOTION_BLOCKED
  ob.onHostHelloAck({ hostVersion: '5.4.0', region: 'hip_inguinal', side: 'right', nowMs: t0 + 3600 });
  ob.startMotionCheck(t0 + 3600);
  assert.equal(ob.tickWatchdogs(t0 + 7200), true);
  assert.ok(ob.state.errors.some((e) => e.code === 'MOTION_BLOCKED'));

  // Complete motion -> tare -> XR
  for (let i = 0; i < 6; i++) ob.onImuSample({ hz: 60, nowMs: t0 + 7300 + i * 20 });
  for (let i = 0; i < 12; i++) ob.onTareStillness({ omegaMagRadS: 0.01, dtMs: 100 });
  ob.onTareCaptured();
  ob.onXrStarted({ depthSource: 'webxr_depth' });
  assert.equal(ob.state.depth.available, true);
  ob.onXrPoseState({ hasPose: true, nowMs: t0 + 7500 });
  ob.onCalTap(1, undefined, undefined);
  ob.onCalTap(2, 0.25, true);
  assert.equal(ob.isDeckUnlocked(), true);

  // IMU_STALL + LINK_LOST triggers when stalled beyond timeout
  ob.tickWatchdogs(t0 + 12000);
  assert.ok(ob.state.errors.some((e) => e.code === 'IMU_STALL'));
  assert.ok(ob.state.errors.some((e) => e.code === 'LINK_LOST'));
  assert.equal(ob.isDeckUnlocked(), false);

  // XR_TRACKING_LOST when active XR has pose then loses pose beyond timeout
  ob.onPeerOpen(t0 + 12100);
  ob.onHostHelloAck({ hostVersion: '5.4.0', region: 'hip_inguinal', side: 'right', nowMs: t0 + 12100 });
  ob.onImuSample({ hz: 60, nowMs: t0 + 12100 });
  ob.onXrStarted({ depthSource: 'unavailable' });
  ob.onXrPoseState({ hasPose: true, nowMs: t0 + 12150 });
  ob.onXrPoseState({ hasPose: false, nowMs: t0 + 15200 });
  ob.onHostActivity(t0 + 16200);
  ob.onImuSample({ hz: 60, nowMs: t0 + 16200 });
  ob.tickWatchdogs(t0 + 16250);
  assert.ok(ob.state.errors.some((e) => e.code === 'XR_TRACKING_LOST'));

  // visibilitychange pauses XR session and drops back to S5_XR
  ob.onVisibilityHidden();
  assert.equal(ob.state.xrActive, false);
  assert.equal(ob.state.trackingState, 'lost');
  assert.equal(ob.firstFailedStep(), 'S5_XR');
  assert.equal(ob.reopenAtFailedStep(), 'S5_XR');

  // recalibrate_required forces re-calibration on region switch
  ob.onRecalibrateRequired({ region: 'neck_bp', side: 'left', reason: 'region_changed' });
  assert.equal(ob.state.recalRequired, true);
  assert.equal(ob.state.region, 'neck_bp');
  assert.equal(ob.state.side, 'left');
  assert.ok(ob.state.errors.some((e) => e.code === 'RECALIBRATE_REQUIRED'));
});

test('parseOnboardingPacket handles Protocol v2 round-trip and marks v1 legacy packets as outdated', () => {
  const ob = new PhoneOnboardingMachine();
  ob.evaluateChecks({ secureContext: true, platform: 'ios', xrSupported: false, hasMotionApi: true, nowMs: 10 });
  ob.onRoomSelected('PROTO-2', 10);
  ob.onPeerOpen(20);
  ob.onHostHelloAck({ hostVersion: '5.4.0', region: 'spine_pain', side: 'right', nowMs: 30 });
  for (let i = 0; i < 6; i++) ob.onImuSample({ hz: 60, nowMs: 40 + i * 20 });
  for (let i = 0; i < 12; i++) ob.onTareStillness({ omegaMagRadS: 0.01, dtMs: 100 });
  ob.onTareCaptured();
  ob.confirmShowcaseMode('no_webxr_ios');

  const pkt = ob.toPacket('PROTO-2', 'sess-xyz');
  assert.equal(pkt.v, ONBOARDING_PROTOCOL_VERSION);
  assert.equal(pkt.type, 'onboarding_state');

  const parsedV2 = parseOnboardingPacket(JSON.parse(JSON.stringify(pkt)));
  assert.equal(parsedV2.ok, true);
  assert.equal(parsedV2.version, 2);
  assert.equal(parsedV2.legacyOutdated, false);
  assert.equal(parsedV2.state?.step, 'S7_READY');
  assert.deepEqual(parsedV2.state?.degraded, ['no_webxr_ios']);

  // Legacy v1 hello handshake compatibility check
  const parsedV1 = parseOnboardingPacket({
    v: 1,
    type: 'hello',
    room: 'LEGACY-1',
    t: 1234,
  });
  assert.equal(parsedV1.ok, true);
  assert.equal(parsedV1.version, 1);
  assert.equal(parsedV1.legacyOutdated, true);
});

test('PhoneOnboardingMachine recovers from LINK_LOST/S2_LINKED via host_heartbeat onHostHelloAck and restores progress', () => {
  const ob = new PhoneOnboardingMachine();
  const t0 = 10000;
  ob.evaluateChecks({ secureContext: true, platform: 'android', xrSupported: true, hasMotionApi: true, nowMs: t0 });
  ob.onRoomSelected('REC1', t0);
  ob.onPeerOpen(t0);
  ob.onHostHelloAck({ hostVersion: '5.4.0', region: 'neck_bp', side: 'right', nowMs: t0 + 10 });
  for (let i = 0; i < 6; i++) ob.onImuSample({ hz: 60, nowMs: t0 + 20 + i * 20 });
  for (let i = 0; i < 12; i++) ob.onTareStillness({ omegaMagRadS: 0.005, dtMs: 150 });
  ob.onTareCaptured();
  assert.equal(ob.state.step, 'S5_XR');

  // Simulate > 2.5 s host heartbeat gap causing LINK_LOST -> S2_LINKED (+ subsequent HOST_NO_ACK)
  assert.equal(ob.tickWatchdogs(t0 + 4000), true);
  assert.equal(ob.state.step, 'S2_LINKED');
  assert.equal(ob.state.hostAcked, false);
  assert.ok(ob.state.errors.some((e) => e.code === 'LINK_LOST'));

  // Subsequent host_heartbeat invokes onHostActivity + onHostHelloAck -> clears errors & restores S5_XR
  ob.onHostActivity(t0 + 4200);
  ob.onImuSample({ hz: 60, nowMs: t0 + 4200 });
  ob.onHostHelloAck({ region: 'neck_bp', side: 'right', nowMs: t0 + 4200 });
  assert.equal(ob.state.hostAcked, true);
  assert.equal(ob.state.linked, true);
  assert.equal(ob.state.step, 'S5_XR');
  assert.equal(ob.state.errors.some((e) => e.code === 'LINK_LOST' || e.code === 'HOST_NO_ACK'), false);
});
