import test from 'node:test';
import assert from 'node:assert/strict';
import { register } from 'node:module';
import * as THREE from 'three';

import { PhoneOnboardingMachine } from '../../src/companion/onboarding.ts';
import { SequenceDeduplicator } from '../../src/companion/protocol.ts';
import { MultimodalPoseEstimator } from '../../src/tracking/sensorFusion.ts';
import {
  computeDecoupledImuBeamAzimuthRad,
  computePostureInvariantXrToModel,
  computeRegionalXrCore,
} from '../../src/tracking/xrTracker.ts';
import {
  REGION_ANATOMICAL_CORE_X_RIGHT,
  REGION_MIDLINE_POD_WORLD_OFFSETS,
} from '../../src/tracking/bodyRegistration.ts';
import {
  REGIONAL_CROSS_SECTIONS,
  unwrapRegionalLateralProjection,
} from '../../src/tracking/headProjection.ts';
import {
  assessMarkerEdgeQuality,
  ImuArucoCarryOver,
} from '../../src/tracking/lateralFusion.ts';
import {
  detectMarkers,
  MARKER_PATTERNS,
} from '../../src/aruco.ts';
import { estimateObliqueMarkerTip3D } from '../../src/tracking/markerTracker.ts';
import {
  computeWorkerCanvasDims,
  createVisionBudgetState,
  updateVisionBudget,
} from '../../src/poseWorker.ts';

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

function makeReadyAndroidOnboarding(t0 = 10000) {
  const ob = new PhoneOnboardingMachine();
  ob.evaluateChecks({
    secureContext: true,
    platform: 'android',
    xrSupported: true,
    hasMotionApi: true,
    nowMs: t0,
  });
  ob.onRoomSelected('V61-LAT', t0);
  ob.onPeerOpen(t0 + 20);
  ob.onHostHelloAck({ hostVersion: '6.1.0', region: 'hip', side: 'right', nowMs: t0 + 40 });
  for (let i = 0; i < 6; i++) {
    ob.onImuSample({ hz: 60, nowMs: t0 + 60 + i * 20 });
  }
  for (let i = 0; i < 12; i++) {
    ob.onTareStillness({ omegaMagRadS: 0.005, dtMs: 100 });
  }
  ob.onTareCaptured();
  ob.onXrStarted({ depthSource: 'unavailable' });
  ob.onXrPoseState({ hasPose: true, emulated: false, nowMs: t0 + 300 });
  ob.onCalTap(1, undefined, undefined);
  ob.onCalTap(2, 0.14, true);
  return ob;
}

/**
 * Compute bilinear inverse mapping from a target image quad [TL, TR, BR, BL]
 * to normalized marker cell coordinates (u, v) in [0, 6] x [0, 6] (with quiet zone padding).
 */
function renderSyntheticMarkerImage({
  width = 320,
  height = 240,
  id = 0,
  quad,
  mirrorX = false,
  bg = 232,
  fg = 22,
}) {
  const data = new Uint8ClampedArray(width * height * 4);
  for (let i = 0; i < width * height; i++) {
    data[i * 4] = bg;
    data[i * 4 + 1] = bg;
    data[i * 4 + 2] = bg;
    data[i * 4 + 3] = 255;
  }

  // Solve planar homography H mapping unit square (0,0)-(1,0)-(1,1)-(0,1) -> quad
  const src = [
    [0, 0],
    [1, 0],
    [1, 1],
    [0, 1],
  ];
  const dst = quad.map((p) => [p.x, p.y]);
  const A = [];
  const b = [];
  for (let i = 0; i < 4; i++) {
    const [u, v] = src[i];
    const [x, y] = dst[i];
    A.push([u, v, 1, 0, 0, 0, -u * x, -v * x]);
    b.push(x);
    A.push([0, 0, 0, u, v, 1, -u * y, -v * y]);
    b.push(y);
  }
  const h = solveLinear8(A, b);
  const H = [
    [h[0], h[1], h[2]],
    [h[3], h[4], h[5]],
    [h[6], h[7], 1],
  ];
  const Hinv = invert3x3(H);

  const pat = MARKER_PATTERNS[id];
  const xs = quad.map((p) => p.x);
  const ys = quad.map((p) => p.y);
  const minX = Math.max(0, Math.floor(Math.min(...xs)) - 3);
  const maxX = Math.min(width - 1, Math.ceil(Math.max(...xs)) + 3);
  const minY = Math.max(0, Math.floor(Math.min(...ys)) - 3);
  const maxY = Math.min(height - 1, Math.ceil(Math.max(...ys)) + 3);

  const sample = (sx, sy) => {
    const u = Hinv[0][0] * sx + Hinv[0][1] * sy + Hinv[0][2];
    const v = Hinv[1][0] * sx + Hinv[1][1] * sy + Hinv[1][2];
    const w = Hinv[2][0] * sx + Hinv[2][1] * sy + Hinv[2][2];
    if (Math.abs(w) < 1e-8) return bg;
    let un = u / w;
    const vn = v / w;
    if (un < 0 || un >= 1 || vn < 0 || vn >= 1) return bg;
    if (mirrorX) un = 1 - un;
    const gx = Math.floor(un * 6);
    const gy = Math.floor(vn * 6);
    if (gx === 0 || gx === 5 || gy === 0 || gy === 5) return fg;
    const bit = pat[(gy - 1) * 4 + (gx - 1)];
    return bit ? fg : bg;
  };

  for (let y = minY; y <= maxY; y++) {
    for (let x = minX; x <= maxX; x++) {
      // 2x2 supersampling to mimic real webcam anti-aliasing on grazing edges
      const val =
        (sample(x + 0.25, y + 0.25) +
          sample(x + 0.75, y + 0.25) +
          sample(x + 0.25, y + 0.75) +
          sample(x + 0.75, y + 0.75)) *
        0.25;
      const g = Math.round(val);
      const idx = (y * width + x) * 4;
      data[idx] = g;
      data[idx + 1] = g;
      data[idx + 2] = g;
      data[idx + 3] = 255;
    }
  }

  return { width, height, data };
}

function solveLinear8(A, b) {
  const n = 8;
  const M = A.map((row, i) => [...row, b[i]]);
  for (let col = 0; col < n; col++) {
    let pivot = col;
    for (let r = col + 1; r < n; r++) {
      if (Math.abs(M[r][col]) > Math.abs(M[pivot][col])) pivot = r;
    }
    [M[col], M[pivot]] = [M[pivot], M[col]];
    const diag = M[col][col];
    for (let c = col; c <= n; c++) M[col][c] /= diag;
    for (let r = 0; r < n; r++) {
      if (r === col) continue;
      const factor = M[r][col];
      for (let c = col; c <= n; c++) M[r][c] -= factor * M[col][c];
    }
  }
  return M.map((row) => row[n]);
}

function invert3x3(m) {
  const [a, b, c] = m[0];
  const [d, e, f] = m[1];
  const [g, h, i] = m[2];
  const A = e * i - f * h;
  const B = -(d * i - f * g);
  const C = d * h - e * g;
  const D = -(b * i - c * h);
  const E = a * i - c * g;
  const F = -(a * h - b * g);
  const G = b * f - c * e;
  const H = -(a * f - c * d);
  const I = a * e - b * d;
  const det = a * A + b * B + c * C;
  return [
    [A / det, D / det, G / det],
    [B / det, E / det, H / det],
    [C / det, F / det, I / det],
  ];
}

function canonicalTapOutwardNormal(region, side) {
  const sign = side === 'left' ? -1 : 1;
  switch (region) {
    case 'spine_pain':
      return new THREE.Vector3(0, 0, -1).normalize();
    case 'head_face':
      return new THREE.Vector3(-sign * 0.42, 0.05, 0.90).normalize();
    case 'neck_bp':
      return new THREE.Vector3(-sign * 0.22, 0.16, 0.96).normalize();
    case 'thorax_abd':
      return new THREE.Vector3(-sign * 0.12, 0, 0.99).normalize();
    case 'hip':
      return new THREE.Vector3(-sign * 0.15, 0, 0.99).normalize();
    case 'lower_limb':
      return new THREE.Vector3(sign * 0.30, 0, 0.95).normalize();
    case 'upper_limb':
      return new THREE.Vector3(-sign * 0.35, 0, 0.94).normalize();
    default:
      return new THREE.Vector3(-sign * 0.15, 0, 0.99).normalize();
  }
}

// ---------------------------------------------------------------------------
// L1: WebXR VIO emulatedPosition 4.5s coasting & XR_TRACKING_LOST recovery
// ---------------------------------------------------------------------------

test('L1: PhoneOnboardingMachine coasts 3.5s emulatedPosition, expires >4.5s, and auto-recovers from XR_TRACKING_LOST', () => {
  const t0 = 10000;
  const ob = makeReadyAndroidOnboarding(t0);
  assert.equal(ob.state.step, 'S7_READY');
  assert.equal(ob.state.xrActive, true);
  assert.equal(ob.state.trackingState, 'tracking');
  assert.equal(ob.state.depth.available, false);
  assert.equal(ob.state.depth.source, 'unavailable');

  // Emulated close-skin WebXR VIO coasting for 3.5 s stays S7_READY + xrActive + limited
  const emuStart = t0 + 1000;
  ob.onXrPoseState({ hasPose: true, emulated: true, nowMs: emuStart });
  ob.onHostActivity(emuStart + 3500);
  ob.onImuSample({ hz: 60, nowMs: emuStart + 3500 });
  ob.onXrPoseState({ hasPose: true, emulated: true, nowMs: emuStart + 3500 });
  ob.tickWatchdogs(emuStart + 3500);
  assert.equal(ob.state.trackingState, 'limited');
  assert.equal(ob.state.step, 'S7_READY');
  assert.equal(ob.state.xrActive, true);
  assert.equal(ob.state.errors.some((e) => e.code === 'XR_TRACKING_LOST'), false);

  // Brief real pose resumes and clears emulated timer; next test verifies > 1.1 s hasPose:false -> XR_TRACKING_LOST -> auto-recover
  ob.onXrPoseState({ hasPose: true, emulated: false, nowMs: emuStart + 3700 });
  assert.equal(ob.state.trackingState, 'tracking');

  const lostStart = emuStart + 4000;
  ob.onXrPoseState({ hasPose: false, emulated: false, nowMs: lostStart });
  ob.onHostActivity(lostStart + 1200);
  ob.onImuSample({ hz: 60, nowMs: lostStart + 1200 });
  ob.onXrPoseState({ hasPose: false, emulated: false, nowMs: lostStart + 1200 });
  ob.tickWatchdogs(lostStart + 1200);
  assert.ok(ob.state.errors.some((e) => e.code === 'XR_TRACKING_LOST'));
  assert.equal(ob.state.xrActive, false);

  // Auto-recovery back to S7_READY when real pose resumes while xrSessionLive is true
  ob.onXrPoseState({ hasPose: true, emulated: false, nowMs: lostStart + 1400 });
  assert.equal(ob.state.step, 'S7_READY');
  assert.equal(ob.state.xrActive, true);
  assert.equal(ob.state.trackingState, 'tracking');
  assert.equal(ob.state.errors.some((e) => e.code === 'XR_TRACKING_LOST'), false);

  // Exceeding 4.5 s emulated grace transitions out of active tracking cleanly
  const longEmu = lostStart + 2000;
  ob.onXrPoseState({ hasPose: true, emulated: true, nowMs: longEmu });
  ob.onHostActivity(longEmu + 4700);
  ob.onImuSample({ hz: 60, nowMs: longEmu + 4700 });
  ob.onXrPoseState({ hasPose: true, emulated: true, nowMs: longEmu + 4700 });
  ob.tickWatchdogs(longEmu + 4700);
  assert.ok(ob.state.errors.some((e) => e.code === 'XR_TRACKING_LOST'));
});

// ---------------------------------------------------------------------------
// L2: 7-region elliptic-cylinder lateral unwrapping (both R and L, 0->95 deg)
// ---------------------------------------------------------------------------

test('L2: unwrapRegionalLateralProjection sweeps 0->45->75->95 deg across all 7 regions (R & L) with 0 dropouts, monotonic azimuth, < 4 mm surface error', () => {
  const regions = [
    'head_face',
    'neck_bp',
    'thorax_abd',
    'spine_pain',
    'hip',
    'lower_limb',
    'upper_limb',
  ];
  const anglesDeg = [0, 45, 75, 95];

  for (const region of regions) {
    const spec = REGIONAL_CROSS_SECTIONS[region];
    assert.ok(spec, `Missing REGIONAL_CROSS_SECTIONS spec for ${region}`);
    const podArr = REGION_MIDLINE_POD_WORLD_OFFSETS[region];
    const podOffset = new THREE.Vector3(podArr[0], podArr[1], podArr[2]);

    for (const side of ['right', 'left']) {
      // WHOLE_BODY: right side sweeps toward -X, left side sweeps toward +X
      const latSign = side === 'left' ? 1 : -1;
      const isPost = Boolean(spec.posteriorPrimary);
      let prevMag = -1;

      for (const deg of anglesDeg) {
        const rad = THREE.MathUtils.degToRad(deg);
        // Posterior primary centers at PI; anterior centers at 0
        const thetaTrue = isPost ? Math.PI - latSign * rad : latSign * rad;
        const xFromCoreM = spec.rLatM * Math.sin(thetaTrue);
        // Match inward beam convention: outward = [sin(theta), 0, cos(theta)], inward beam = [-sin(theta), 0, -cos(theta)]
        const imuBeamWorld = new THREE.Vector3(-Math.sin(thetaTrue), 0, -Math.cos(thetaTrue)).normalize();

        const res = unwrapRegionalLateralProjection({
          region,
          side,
          xFromCoreM,
          yModelM: podOffset.y,
          podWorldOffset: podOffset,
          imuLive: true,
          imuBeamWorld,
        });

        assert.ok(Number.isFinite(res.surfaceTarget.x) && Number.isFinite(res.surfaceTarget.z));
        assert.ok(Number.isFinite(res.outDir.x) && Number.isFinite(res.outDir.z));
        assert.ok(Number.isFinite(res.relThetaRad));

        // Monotonic azimuth magnitude away from primary midline
        const mag = Math.abs(res.relThetaRad);
        assert.ok(
          mag > prevMag,
          `${region}/${side}/${deg}°: expected monotonic |relThetaRad| (${mag.toFixed(4)} > ${prevMag.toFixed(4)})`,
        );
        prevMag = mag;

        // Lateral side sign check at 75° and 95°
        if (deg >= 75) {
          assert.ok(
            latSign * res.outDir.x > 0.7,
            `${region}/${side}/${deg}°: outward normal X=${res.outDir.x.toFixed(3)} wrong lateral sign`,
          );
        }

        // Elliptic-cylinder surface error < 4 mm
        const dx = res.surfaceTarget.x - res.corePoint.x;
        const dz = res.surfaceTarget.z - res.corePoint.z;
        const ellipNorm = Math.hypot(dx / res.rLatM, dz / res.rApM);
        const radialErrM = Math.abs(ellipNorm - 1) * Math.max(res.rLatM, res.rApM);
        assert.ok(
          radialErrM < 0.004,
          `${region}/${side}/${deg}°: synthetic surface error ${(radialErrM * 1000).toFixed(3)} mm >= 4 mm`,
        );
      }
    }
  }
});

// ---------------------------------------------------------------------------
// L3: 7-region hand workspace gate + 30s hand-coupled ImuArucoCarryOver
// ---------------------------------------------------------------------------

test('L3: isHandCandidateInRegionWorkspace accepts valid regional hands and rejects face/background false positives', async () => {
  const hookSrc = `
    export async function resolve(specifier, context, nextResolve) {
      if (specifier.includes('?worker')) {
        return { shortCircuit: true, url: 'data:text/javascript,export default class MockWorker {}' };
      }
      if (specifier === './aruco' || specifier.startsWith('./tracking/') || specifier.startsWith('./companion/')) {
        return nextResolve(specifier + '.ts', context);
      }
      return nextResolve(specifier, context);
    }
  `;
  register(`data:text/javascript,${encodeURIComponent(hookSrc)}`);
  const { isHandCandidateInRegionWorkspace } = await import('../../src/bodyScan.ts');

  const pxPerMeter = 500;
  const uMedPx = { x: 1, y: 0 }; // +X = patient left
  const uCranPx = { x: 0, y: -1 }; // image Y up = cranial
  const hipCenterPx = { x: 320, y: 400 };
  const rightHipPx = { x: 320 - 0.09 * pxPerMeter, y: 400 };
  const leftHipPx = { x: 320 + 0.09 * pxPerMeter, y: 400 };
  const shoulderCenterPx = { x: 320, y: 400 - 0.48 * pxPerMeter };
  const rightShoulderPx = { x: 320 - 0.20 * pxPerMeter, y: 400 - 0.48 * pxPerMeter };
  const rightElbowPx = { x: 320 - 0.25 * pxPerMeter, y: 400 - 0.22 * pxPerMeter };
  const rightWristPx = { x: 320 - 0.28 * pxPerMeter, y: 400 + 0.04 * pxPerMeter };
  const rightKneePx = { x: 320 - 0.09 * pxPerMeter, y: 400 + 0.42 * pxPerMeter };
  const rightAnklePx = { x: 320 - 0.09 * pxPerMeter, y: 400 + 0.80 * pxPerMeter };

  const base = {
    side: 'right',
    pxPerMeter,
    uCranPx,
    uMedPx,
    shoulderCenterPx,
    hipCenterPx,
    leftHipPx,
    activeShoulderPx: rightShoulderPx,
    activeElbowPx: rightElbowPx,
    activeWristPx: rightWristPx,
    activeKneePx: rightKneePx,
    activeAnklePx: rightAnklePx,
  };

  // Upper thorax_abd (+0.32 m above hip)
  const thoraxUp = isHandCandidateInRegionWorkspace({
    ...base,
    region: 'thorax_abd',
    ptPx: { x: hipCenterPx.x - 0.12 * pxPerMeter, y: hipCenterPx.y - 0.32 * pxPerMeter },
  });
  assert.equal(thoraxUp.accepted, true, 'upper thorax_abd hand (+0.32 m above hip) must be accepted');

  // upper_limb (-0.38 m lateral)
  const upperLat = isHandCandidateInRegionWorkspace({
    ...base,
    region: 'upper_limb',
    ptPx: { x: hipCenterPx.x - 0.38 * pxPerMeter, y: rightElbowPx.y },
  });
  assert.equal(upperLat.accepted, true, 'upper_limb hand (-0.38 m lateral) must be accepted');

  // Distal lower_limb (-0.68 m below hip)
  const lowerDist = isHandCandidateInRegionWorkspace({
    ...base,
    region: 'lower_limb',
    ptPx: { x: rightHipPx.x - 0.05 * pxPerMeter, y: rightHipPx.y + 0.68 * pxPerMeter },
  });
  assert.equal(lowerDist.accepted, true, 'distal lower_limb hand (-0.68 m below hip) must be accepted');

  // Wide lateral hip/flank (-0.42 m lateral from midline)
  const hipFlank = isHandCandidateInRegionWorkspace({
    ...base,
    region: 'hip',
    ptPx: { x: hipCenterPx.x - 0.42 * pxPerMeter, y: hipCenterPx.y },
  });
  assert.equal(hipFlank.accepted, true, 'wide lateral hip/flank hand (-0.42 m lateral) must be accepted');

  // Reject face false positive on hip & lower_limb
  const facePt = { x: hipCenterPx.x, y: hipCenterPx.y - 0.68 * pxPerMeter };
  assert.equal(
    isHandCandidateInRegionWorkspace({ ...base, region: 'hip', ptPx: facePt }).accepted,
    false,
    'face candidate must be rejected on hip scan',
  );
  assert.equal(
    isHandCandidateInRegionWorkspace({ ...base, region: 'lower_limb', ptPx: facePt }).accepted,
    false,
    'face candidate must be rejected on lower_limb scan',
  );

  // Reject distant background false positive on lower_limb
  assert.equal(
    isHandCandidateInRegionWorkspace({
      ...base,
      region: 'lower_limb',
      ptPx: { x: hipCenterPx.x + 0.95 * pxPerMeter, y: hipCenterPx.y + 0.40 * pxPerMeter },
    }).accepted,
    false,
    'far background candidate must be rejected on lower_limb scan',
  );
});

test('L3: ImuArucoCarryOver coasts 30s when hand-coupled and mirrors screen delta with selfieMirror', () => {
  const carry = new ImuArucoCarryOver();
  const q0 = new THREE.Quaternion();
  const hand0 = { x: 240, y: 200 };
  const tip0 = { x: 240, y: 170 }; // offset (0, -30) px
  carry.updateFromFrontalMarker({
    tipPx: tip0,
    qImu: q0,
    handAnchorPx: hand0,
    nowMs: 1000,
    pxPerMeter: 800,
  });

  // Hand-coupled coasting at 30 s (30000 ms > 2500 ms) remains active with finite confidence
  const at30s = carry.carryTip({
    qNow: q0,
    handAnchorPx: hand0,
    nowMs: 31000,
  });
  assert.ok(at30s !== null, 'Hand-coupled carryOver must remain active at 30 s');
  const conf30 = carry.getLastCarryConfidence();
  assert.ok(Number.isFinite(conf30) && conf30 > 0 && conf30 < 1, `Expected decaying confidence at 30s, got ${conf30}`);

  // Beyond 30 s expires cleanly
  const past30s = carry.carryTip({
    qNow: q0,
    handAnchorPx: hand0,
    nowMs: 31500,
  });
  assert.equal(past30s, null, 'CarryOver must expire past 30 s hand-coupled limit');

  // Uncoupled (no hand) expires past 2.5 s
  carry.updateFromFrontalMarker({
    tipPx: tip0,
    qImu: q0,
    handAnchorPx: hand0,
    nowMs: 1000,
    pxPerMeter: 800,
  });
  const uncoupled = carry.carryTip({
    qNow: q0,
    handAnchorPx: null,
    nowMs: 4000,
  });
  assert.equal(uncoupled, null, 'Uncoupled carryOver must expire past 2.5 s default hold');

  // selfieMirror option flips horizontal X displacement component for a 3D ENU roll/yaw delta
  const qRoll = new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0, 1, 0), THREE.MathUtils.degToRad(35));
  const rawDelta = carry.carryTip({
    qNow: qRoll,
    handAnchorPx: hand0,
    nowMs: 1200,
    selfieMirror: false,
  });
  const mirroredDelta = carry.carryTip({
    qNow: qRoll,
    handAnchorPx: hand0,
    nowMs: 1200,
    selfieMirror: true,
  });
  assert.ok(rawDelta !== null && mirroredDelta !== null);
  const dxRaw = rawDelta.x - hand0.x;
  const dxMir = mirroredDelta.x - hand0.x;
  assert.ok(Math.abs(dxRaw) > 1, `Expected non-trivial horizontal delta, got ${dxRaw}`);
  assert.ok(Math.abs(dxRaw + dxMir) < 1e-6, `selfieMirror must negate dx: raw=${dxRaw}, mirrored=${dxMir}`);
});

// ---------------------------------------------------------------------------
// L4: Decoupled IMU beam azimuth (0->65->95 deg continuous, <2 deg spin leak)
// ---------------------------------------------------------------------------

test('L4: computeDecoupledImuBeamAzimuthRad sweeps 0->65->95 deg without 55 deg reset and ignores 90 deg in-plane beam spin', () => {
  // Flat body-grip tare: beam axis [0, -1, 0] lies horizontally in Earth ENU XY plane
  const qTare = new THREE.Quaternion();
  const zAxis = new THREE.Vector3(0, 0, 1);
  const beamLocal = new THREE.Vector3(0, -1, 0);

  const sweepDeg = [0, 65, 95, -65, -95];
  for (const deg of sweepDeg) {
    const qCur = new THREE.Quaternion().setFromAxisAngle(zAxis, THREE.MathUtils.degToRad(deg)).multiply(qTare);
    const { azimuthRad, beamWorld } = computeDecoupledImuBeamAzimuthRad(qTare, qCur);
    const azDeg = THREE.MathUtils.radToDeg(azimuthRad);
    assert.ok(
      Math.abs(azDeg - deg) < 1.0,
      `Expected azimuth ${deg}° without 55° reset, got ${azDeg.toFixed(3)}°`,
    );
    assert.ok(Math.abs(beamWorld.length() - 1) < 1e-5);
  }

  // Pure 90° in-plane spin around the phone's own beam axis [0, -1, 0]
  for (const baseDeg of [0, 65]) {
    const qBase = new THREE.Quaternion().setFromAxisAngle(zAxis, THREE.MathUtils.degToRad(baseDeg)).multiply(qTare);
    const qSpin90 = qBase.clone().multiply(
      new THREE.Quaternion().setFromAxisAngle(beamLocal, THREE.MathUtils.degToRad(90)),
    );
    const azBase = THREE.MathUtils.radToDeg(computeDecoupledImuBeamAzimuthRad(qTare, qBase).azimuthRad);
    const azSpin = THREE.MathUtils.radToDeg(computeDecoupledImuBeamAzimuthRad(qTare, qSpin90).azimuthRad);
    assert.ok(
      Math.abs(azSpin - azBase) < 2.0,
      `Pure 90° in-plane beam spin at base=${baseDeg}° leaked ${(azSpin - azBase).toFixed(3)}° (>= 2°)`,
    );
  }
});

// ---------------------------------------------------------------------------
// L5: Oblique & mirrored ArUco detection + grazing edge quality + 3D tip
// ---------------------------------------------------------------------------

test('L5: detectMarkers decodes steep oblique & mirrored markers (strict when allowMirrored=false) and assessMarkerEdgeQuality keeps ~70 deg usable', () => {
  // Steep oblique (~70° grazing perspective: width=64, height=20 => ratio ~0.31, plus mild trapezoid skew)
  const obliqueQuad = [
    { x: 128, y: 110 },
    { x: 192, y: 110 },
    { x: 198, y: 130 },
    { x: 122, y: 130 },
  ];
  const obliqueImg = renderSyntheticMarkerImage({
    width: 320,
    height: 240,
    id: 0,
    quad: obliqueQuad,
    mirrorX: false,
  });
  const obliqueHits = detectMarkers(obliqueImg);
  assert.ok(
    obliqueHits.some((m) => m.id === 0),
    `Expected steep oblique marker id=0 to decode, got ${JSON.stringify(obliqueHits)}`,
  );

  // Mirrored marker: rejected strictly when allowMirrored=false, decoded when allowMirrored=true
  const mirroredQuad = [
    { x: 115, y: 75 },
    { x: 205, y: 75 },
    { x: 205, y: 165 },
    { x: 115, y: 165 },
  ];
  const mirroredImg = renderSyntheticMarkerImage({
    width: 320,
    height: 240,
    id: 0,
    quad: mirroredQuad,
    mirrorX: true,
  });
  const strictHits = detectMarkers(mirroredImg, { allowMirrored: false });
  assert.equal(strictHits.length, 0, 'allowMirrored: false must strictly reject horizontally mirrored marker');

  const mirHits = detectMarkers(mirroredImg, { allowMirrored: true });
  assert.ok(mirHits.some((m) => m.id === 0), 'allowMirrored: true must decode horizontally mirrored marker');

  // assessMarkerEdgeQuality: ~70° grazing quad (aspect ratio cos(70°) ≈ 0.342) stays usable (not hard-suppressed)
  const q70 = [
    {
      id: 0,
      corners: [
        { x: 120, y: 100 },
        { x: 180, y: 100 },
        { x: 180, y: 121 }, // 21 / 60 = 0.35 (≈69.5°)
        { x: 120, y: 121 },
      ],
    },
  ];
  const qual70 = assessMarkerEdgeQuality(q70, 1600);
  assert.equal(qual70.state, 'single', `~70° oblique quad must stay usable as 'single', got '${qual70.state}'`);
  assert.ok(qual70.confidence > 0.25, `~70° confidence ${qual70.confidence.toFixed(3)} must remain usable`);

  // Extreme edge-on (~78.5°, ratio 0.20) stays finite >= 0.14
  const qEdge = [
    {
      id: 0,
      corners: [
        { x: 120, y: 100 },
        { x: 180, y: 100 },
        { x: 180, y: 112 },
        { x: 120, y: 112 },
      ],
    },
  ];
  const qualEdge = assessMarkerEdgeQuality(qEdge, 1600);
  assert.equal(qualEdge.state, 'edge_on');
  assert.ok(qualEdge.confidence >= 0.14 && qualEdge.confidence < 0.35);

  // estimateObliqueMarkerTip3D produces finite WEBCAM_CAM coords & inflated covariance on 65° grazing view
  const intrinsics = {
    schemaVersion: '4.0.0',
    cameraKey: 'test',
    imageWidth: 1280,
    imageHeight: 720,
    fx: 1177.6,
    fy: 1177.6,
    cx: 640,
    cy: 360,
    k1: 0,
    k2: 0,
    p1: 0,
    p2: 0,
    k3: 0,
    mirror: false,
    calibrated: false,
    source: 'uncalibrated_default',
  };
  const markerCal = {
    markerSizeM: 0.042,
    markerSpacingM: 0.077,
    tipOffsetM: 0.0,
    source: 'synthetic',
  };
  const projectQuad = (tiltDeg) => {
    const half = markerCal.markerSizeM * 0.5;
    const th = THREE.MathUtils.degToRad(tiltDeg);
    const local = [
      [-half, -half, 0],
      [half, -half, 0],
      [half, half, 0],
      [-half, half, 0],
    ];
    const corners = local.map(([lx, ly]) => {
      const x = lx;
      const y = ly * Math.cos(th);
      const z = 0.45 + ly * Math.sin(th);
      return {
        x: intrinsics.cx + (intrinsics.fx * x) / z,
        y: intrinsics.cy + (intrinsics.fy * y) / z,
      };
    });
    const center = {
      x: corners.reduce((s, p) => s + p.x, 0) / 4,
      y: corners.reduce((s, p) => s + p.y, 0) / 4,
    };
    return { id: 0, corners, center, area: 1200, hamming: 0 };
  };
  const tipFrontal = estimateObliqueMarkerTip3D([projectQuad(0)], intrinsics, markerCal, null);
  const tip65 = estimateObliqueMarkerTip3D(
    [projectQuad(65)],
    intrinsics,
    markerCal,
    new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(1, 0, 0), THREE.MathUtils.degToRad(65)),
  );
  assert.ok(tipFrontal !== null && tip65 !== null);
  assert.equal(tip65.frameId, 'WEBCAM_CAM');
  assert.ok(tip65.tipCamM.every((v) => Number.isFinite(v)));
  assert.ok(
    tip65.covariance[0] >= tipFrontal.covariance[0],
    'Oblique grazing covariance must inflate monotonically vs frontal',
  );
});

// ---------------------------------------------------------------------------
// L6 & A3: Side-signed regional XR cores & posture-invariant 2-tap antHint triad
// ---------------------------------------------------------------------------

test('L6: computeRegionalXrCore places right-side cores at X < 0 and left-side cores at X > 0', () => {
  const lateralRegions = ['neck_bp', 'thorax_abd', 'hip', 'lower_limb', 'upper_limb'];
  for (const region of lateralRegions) {
    const podArr = REGION_MIDLINE_POD_WORLD_OFFSETS[region];
    assert.equal(podArr[0], 0, `${region} midline pod world offset must be X=0`);
    const podCenter = new THREE.Vector3(podArr[0], podArr[1], podArr[2]);

    const coreR = computeRegionalXrCore(region, 'right', podCenter, new THREE.Vector3(-0.10, podCenter.y, 0.05));
    const coreL = computeRegionalXrCore(region, 'left', podCenter, new THREE.Vector3(0.10, podCenter.y, 0.05));
    assert.ok(coreR.x < 0, `${region} right core.x=${coreR.x} must be < 0`);
    assert.ok(coreL.x > 0, `${region} left core.x=${coreL.x} must be > 0`);
    assert.ok(REGION_ANATOMICAL_CORE_X_RIGHT[region] < 0);
  }

  for (const midline of ['head_face', 'spine_pain']) {
    const podArr = REGION_MIDLINE_POD_WORLD_OFFSETS[midline];
    const podCenter = new THREE.Vector3(podArr[0], podArr[1], podArr[2]);
    assert.equal(computeRegionalXrCore(midline, 'right', podCenter, new THREE.Vector3(0.02, podCenter.y, 0.05)).x, 0);
    assert.equal(computeRegionalXrCore(midline, 'left', podCenter, new THREE.Vector3(-0.02, podCenter.y, 0.05)).x, 0);
  }
});

test('A3: computePostureInvariantXrToModel maps lateral & anterior probes with < 2 mm error in upright and supine postures', () => {
  const cases = [
    // Horizontal baselines
    { region: 'hip', side: 'right', p1: new THREE.Vector3(-0.127, -0.055, 0.088), p2: new THREE.Vector3(0, -0.156, 0.072) },
    { region: 'neck_bp', side: 'left', p1: new THREE.Vector3(0, 0.404, 0.036), p2: new THREE.Vector3(0.172, 0.422, 0.015) },
    // Vertical baselines
    { region: 'lower_limb', side: 'right', p1: new THREE.Vector3(-0.038, -0.548, 0.010), p2: new THREE.Vector3(-0.032, -0.915, -0.010) },
    { region: 'upper_limb', side: 'right', p1: new THREE.Vector3(-0.205, 0.340, 0.000), p2: new THREE.Vector3(-0.255, -0.110, 0.015) },
    { region: 'spine_pain', side: 'right', p1: new THREE.Vector3(-0.049, -0.042, -0.095), p2: new THREE.Vector3(0, 0.030, -0.105) },
  ];

  // Upright (identity + yaw) and supine (-90° around X pitch + yaw)
  const postures = [
    { name: 'upright', q: new THREE.Quaternion().setFromEuler(new THREE.Euler(0, 0.42, 0, 'YXZ')) },
    { name: 'supine', q: new THREE.Quaternion().setFromEuler(new THREE.Euler(-Math.PI / 2, 0.35, 0.08, 'YXZ')) },
  ];
  const xrOrigin = new THREE.Vector3(0.25, -0.18, 0.60);

  for (const tc of cases) {
    const nTap = canonicalTapOutwardNormal(tc.region, tc.side);
    const chord = tc.p2.clone().sub(tc.p1).normalize();
    const latAxis = new THREE.Vector3().crossVectors(chord, nTap).normalize();

    for (const posture of postures) {
      const qInv = posture.q.clone().invert();
      const modelToXr = (ptM) => ptM.clone().sub(tc.p1).applyQuaternion(qInv).add(xrOrigin);
      const pTap1Xr = modelToXr(tc.p1);
      const pTap2Xr = modelToXr(tc.p2);
      const antHintXr = nTap.clone().applyQuaternion(qInv).normalize();

      const fit = computePostureInvariantXrToModel(
        tc.p1,
        tc.p2,
        pTap1Xr,
        pTap2Xr,
        antHintXr,
        tc.region,
        tc.side,
      );

      // Test both lateral (+5 cm) and anterior/outward (+4 cm) probe placements
      const mid = tc.p1.clone().lerp(tc.p2, 0.5);
      const ptLatGt = mid.clone().addScaledVector(latAxis, 0.05);
      const ptAntGt = mid.clone().addScaledVector(nTap, 0.04);

      const errLatMm = fit.mapPoint(modelToXr(ptLatGt)).distanceTo(ptLatGt) * 1000;
      const errAntMm = fit.mapPoint(modelToXr(ptAntGt)).distanceTo(ptAntGt) * 1000;
      assert.ok(errLatMm < 2.0, `${tc.region}/${posture.name} lateral err=${errLatMm.toFixed(4)} mm >= 2 mm`);
      assert.ok(errAntMm < 2.0, `${tc.region}/${posture.name} anterior err=${errAntMm.toFixed(4)} mm >= 2 mm`);
    }
  }
});

// ---------------------------------------------------------------------------
// A2 & A5: Out-of-order deduper, finite clock offset, 16:9 worker canvas, budget recovery
// ---------------------------------------------------------------------------

test('A2: SequenceDeduplicator(32) accepts out-of-order seq 3 -> seq 2 while rejecting duplicates and stale packets', () => {
  const deduper = new SequenceDeduplicator(32);
  assert.equal(deduper.accept('s1', 'phone_imu', 1, 's1'), true);
  assert.equal(deduper.accept('s1', 'phone_imu', 3, 's1'), true);
  assert.equal(deduper.accept('s1', 'phone_imu', 2, 's1'), true); // out-of-order within window
  assert.equal(deduper.accept('s1', 'phone_imu', 2, 's1'), false); // duplicate
  assert.equal(deduper.accept('s1', 'phone_imu', 3, 's1'), false); // duplicate
  assert.equal(deduper.accept('s1', 'phone_imu', 0, 's1'), false); // invalid seq <= 0
  assert.equal(deduper.accept('s1', 'phone_imu', Number.NaN, 's1'), false);
  assert.equal(deduper.accept('s2', 'phone_imu', 4, 's1'), false); // wrong activeSessionId
  assert.equal(deduper.accept('s1', 'phone_imu', 40, 's1'), true);
  assert.equal(deduper.accept('s1', 'phone_imu', 8, 's1'), false); // evicted (<= 40 - 32)
  assert.equal(deduper.accept('s1', 'phone_imu', 9, 's1'), true); // oldest valid in window
});

test('A2: MultimodalPoseEstimator.setClockOffset stays finite even with malformed non-numeric drift', () => {
  const est = new MultimodalPoseEstimator({ activeSessionId: 's-clock' });
  est.setClockOffset('phone_imu', 37.5, 's-clock', 1200, 's-clock');
  const legacyEntry = est.getClockOffset('phone_imu', 's-clock');
  assert.ok(legacyEntry !== null);
  assert.ok(Number.isFinite(legacyEntry.offsetMs) && !Number.isNaN(legacyEntry.offsetMs));
  assert.ok(Number.isFinite(legacyEntry.driftMsPerSec) && !Number.isNaN(legacyEntry.driftMsPerSec));
  assert.equal(legacyEntry.driftMsPerSec, 0);

  est.setClockOffset('phone_webxr', Number.NaN, Number.POSITIVE_INFINITY, Number.NaN, 's-clock');
  const badEntry = est.getClockOffset('phone_webxr', 's-clock');
  assert.ok(badEntry !== null);
  assert.ok(Number.isFinite(badEntry.offsetMs) && !Number.isNaN(badEntry.offsetMs));
  assert.ok(Number.isFinite(badEntry.driftMsPerSec) && !Number.isNaN(badEntry.driftMsPerSec));
  assert.ok(Number.isFinite(badEntry.refRemoteMs) && !Number.isNaN(badEntry.refRemoteMs));
});

test('A5: computeWorkerCanvasDims preserves 16:9 (384x216) and updateVisionBudget recovers after 8 fast frames (<30 ms)', () => {
  assert.deepEqual(computeWorkerCanvasDims(1280, 720), { width: 384, height: 216 });
  assert.deepEqual(computeWorkerCanvasDims(640, 480), { width: 384, height: 288 });

  let state = createVisionBudgetState();
  for (let i = 0; i < 6; i++) {
    state = updateVisionBudget(state, 52);
  }
  assert.equal(state.degraded, true, '6 consecutive >45 ms frames must degrade');

  // 7 fast frames stay degraded; 8th recovers
  for (let i = 0; i < 7; i++) {
    state = updateVisionBudget(state, 25);
    assert.equal(state.degraded, true, `Must remain degraded until 8th fast frame (i=${i})`);
  }
  state = updateVisionBudget(state, 25);
  assert.equal(state.degraded, false, '8th consecutive fast frame (<30 ms) must recover');
  assert.equal(state.consecOverBudget, 0);
});
