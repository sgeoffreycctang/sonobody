import test from 'node:test';
import assert from 'node:assert/strict';
import { register } from 'node:module';
import * as THREE from 'three';

import {
  createDefaultUncalibratedIntrinsics,
  deserializeCameraIntrinsics,
  evaluateCameraIntrinsics,
  fitPlanarCameraIntrinsics,
  isCameraIntrinsicsValidForFrame,
  projectPoint,
  serializeCameraIntrinsics,
  transformIntrinsicsForCropResize,
  undistortPoint,
} from '../../src/tracking/cameraCalibration.ts';
import {
  calibrateMarkerPhysicalDimensions,
  computeMarkerDepthScaleError,
  createDefaultMarkerPhysicalCalibration,
  deserializeMarkerCalibration,
  invalidateMarkerCalibrationOnLayoutChange,
  serializeMarkerCalibration,
  validateMarkerPhysicalCalibration,
} from '../../src/tracking/deviceCalibration.ts';
import {
  estimateMarkerPoseWithAmbiguity,
  generateMultiMarkerAccessorySVG,
  MarkerTracker,
} from '../../src/tracking/markerTracker.ts';
import {
  DUAL_MARKER_BASELINE_M,
  DUAL_MARKER_SIZE_M,
  estimatePhonePose,
  generateMultiMarkerAccessorySVG as generateArucoSvg,
} from '../../src/aruco.ts';
import {
  calibrateProbeAxes,
  composeWorldToProbeTransform,
  evaluatePivotOnHeldOut,
  solvePivotCalibration,
} from '../../src/tracking/pivotCalibration.ts';
import {
  alignXrAndWebcamFrames,
  BodyRegistrationManager,
  computePatientProbeTransform,
  fitBoundedUmeyama,
  fitKabschRigid,
  getRegionExternalLandmarks,
  REGION_EXTERNAL_SKIN_LANDMARKS,
} from '../../src/tracking/bodyRegistration.ts';
import { ImuTracker } from '../../src/tracking/imuTracker.ts';
import { ClockSyncTracker, XrTracker } from '../../src/tracking/xrTracker.ts';
import { TrackingQualityMonitor } from '../../src/tracking/trackingQuality.ts';
import { MultimodalPoseEstimator } from '../../src/tracking/sensorFusion.ts';
import { SessionRecorder, SessionReplayer } from '../../src/tracking/sessionRecorder.ts';
import { buildPoseWorkerResponse, evaluatePoseWorkerFrame } from '../../src/poseWorker.ts';

function mulberry32(seed) {
  let a = seed >>> 0;
  return () => {
    a |= 0;
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function makePlanarGrid(nx = 5, ny = 4, stepM = 0.03) {
  const pts = [];
  for (let r = 0; r < ny; r++) {
    for (let c = 0; c < nx; c++) {
      pts.push({
        x: (c - (nx - 1) * 0.5) * stepM,
        y: (r - (ny - 1) * 0.5) * stepM,
      });
    }
  }
  return pts;
}

function projectPlanarView(objPts, intr, eulerDeg, transM, noiseRng = null, noisePx = 0) {
  const q = new THREE.Quaternion().setFromEuler(
    new THREE.Euler(
      THREE.MathUtils.degToRad(eulerDeg[0]),
      THREE.MathUtils.degToRad(eulerDeg[1]),
      THREE.MathUtils.degToRad(eulerDeg[2]),
      'XYZ',
    ),
  );
  const imgPts = [];
  for (const p of objPts) {
    const v = new THREE.Vector3(p.x, p.y, 0).applyQuaternion(q);
    v.x += transM[0];
    v.y += transM[1];
    v.z += transM[2];
    const proj = projectPoint([v.x, v.y, v.z], intr);
    assert.ok(proj, 'Synthetic planar point must project in front of camera');
    const nx = noiseRng && noisePx > 0 ? (noiseRng() + noiseRng() - 1) * noisePx : 0;
    const ny = noiseRng && noisePx > 0 ? (noiseRng() + noiseRng() - 1) * noisePx : 0;
    imgPts.push({ x: proj.x + nx, y: proj.y + ny });
  }
  return imgPts;
}

/* ================================================================ D1: Camera Intrinsics Calibration */

test('D1: Multi-view planar camera intrinsics calibration + held-out RMS + undistortion + crop/zoom invalidation', () => {
  const gtIntr = {
    cameraKey: 'cam_logitech_1280x720',
    widthPx: 1280,
    heightPx: 720,
    fx: 1140,
    fy: 1135,
    cx: 648,
    cy: 356,
    k1: -0.18,
    k2: 0.045,
    p1: 0.0012,
    p2: -0.0008,
    k3: -0.006,
    reprojectionRmsPx: 0,
    calibrated: true,
    source: 'planar_calibration',
  };

  const rng = mulberry32(42);
  const grid = makePlanarGrid(6, 5, 0.025);
  const trainPoses = [
    [[24, -18, 8], [-0.04, 0.02, 0.42]],
    [[-26, 20, -12], [0.05, -0.03, 0.46]],
    [[18, 28, 35], [-0.02, 0.04, 0.50]],
    [[-30, -22, -28], [0.06, 0.02, 0.44]],
    [[32, 8, -50], [-0.05, -0.04, 0.48]],
    [[-12, 34, 62], [0.02, 0.05, 0.52]],
    [[8, -32, 18], [0.0, -0.02, 0.39]],
    [[-22, 12, 85], [-0.03, 0.01, 0.45]],
  ];
  const heldOutPoses = [
    [[28, -24, 42], [0.04, -0.03, 0.47]],
    [[-25, 29, -35], [-0.04, 0.02, 0.43]],
    [[15, 22, 12], [0.01, 0.03, 0.55]],
  ];

  const trainViews = trainPoses.map(([e, t], idx) => ({
    viewId: `train_${idx}`,
    objectPointsM: grid,
    imagePointsPx: projectPlanarView(grid, gtIntr, e, t, rng, 0.22),
  }));
  const heldOutViews = heldOutPoses.map(([e, t], idx) => ({
    viewId: `held_${idx}`,
    objectPointsM: grid,
    imagePointsPx: projectPlanarView(grid, gtIntr, e, t, rng, 0.22),
  }));

  const cal = fitPlanarCameraIntrinsics(trainViews, {
    cameraKey: gtIntr.cameraKey,
    widthPx: 1280,
    heightPx: 720,
    fitDistortion: true,
    heldOutViews,
  });

  assert.equal(cal.conditioningOk, true);
  assert.equal(cal.intrinsics.calibrated, true);
  assert.ok(cal.overallRmsPx < 0.35, `Expected train RMS < 0.35 px, got ${cal.overallRmsPx}`);
  assert.ok(cal.heldOutRmsPx !== null && cal.heldOutRmsPx < 0.45, `Expected held-out RMS < 0.45 px, got ${cal.heldOutRmsPx}`);

  const fxRelErr = Math.abs(cal.intrinsics.fx - gtIntr.fx) / gtIntr.fx;
  const fyRelErr = Math.abs(cal.intrinsics.fy - gtIntr.fy) / gtIntr.fy;
  assert.ok(fxRelErr < 0.015, `fx relative error ${fxRelErr}`);
  assert.ok(fyRelErr < 0.015, `fy relative error ${fyRelErr}`);
  assert.ok(Math.abs(cal.intrinsics.k1 - gtIntr.k1) < 0.03, `k1 error ${cal.intrinsics.k1} vs ${gtIntr.k1}`);

  // Round-trip projection <-> undistortion accuracy
  const testCamPt = [0.12, -0.07, 0.45];
  const distPx = projectPoint(testCamPt, gtIntr);
  const undistPx = undistortPoint(distPx, gtIntr);
  const idealX = gtIntr.fx * (testCamPt[0] / testCamPt[2]) + gtIntr.cx;
  const idealY = gtIntr.fy * (testCamPt[1] / testCamPt[2]) + gtIntr.cy;
  assert.ok(Math.hypot(undistPx.x - idealX, undistPx.y - idealY) < 1e-4);

  // Serialization round-trip
  const rt = deserializeCameraIntrinsics(serializeCameraIntrinsics(cal.intrinsics));
  assert.ok(rt && Math.abs(rt.fx - cal.intrinsics.fx) < 1e-9);

  // Crop / resize / zoom / mirror / rotation transforms & invalidation
  const zoomed = transformIntrinsicsForCropResize(cal.intrinsics, {
    outputW: 1280,
    outputH: 720,
    zoomFactor: 1.5,
  });
  assert.ok(Math.abs(zoomed.fx - cal.intrinsics.fx * 1.5) < 1e-6);
  assert.equal(isCameraIntrinsicsValidForFrame(cal.intrinsics, { cameraKey: gtIntr.cameraKey, widthPx: 1280, heightPx: 720 }).valid, true);
  assert.equal(isCameraIntrinsicsValidForFrame(cal.intrinsics, { cameraKey: gtIntr.cameraKey, widthPx: 640, heightPx: 360 }).valid, false);
  assert.equal(isCameraIntrinsicsValidForFrame(cal.intrinsics, { cameraKey: 'other_cam', widthPx: 1280, heightPx: 720 }).valid, false);
  assert.equal(isCameraIntrinsicsValidForFrame(cal.intrinsics, { cameraKey: gtIntr.cameraKey, widthPx: 1280, heightPx: 720, zoomFactor: 1.5 }).valid, false);
  assert.equal(isCameraIntrinsicsValidForFrame(cal.intrinsics, { cameraKey: gtIntr.cameraKey, widthPx: 1280, heightPx: 720, mirroredX: true }).valid, false);
  assert.equal(isCameraIntrinsicsValidForFrame(createDefaultUncalibratedIntrinsics('c', 1280, 720), { cameraKey: 'c', widthPx: 1280, heightPx: 720 }).valid, false);

  const evalStandalone = evaluateCameraIntrinsics(cal.intrinsics, heldOutViews);
  assert.ok(Math.abs(evalStandalone.overallRmsPx - cal.heldOutRmsPx) < 1e-9);

  // Mirror + 90 deg rotation transform checks
  const mirrored = transformIntrinsicsForCropResize(cal.intrinsics, {
    outputW: 1280,
    outputH: 720,
    mirroredX: true,
  });
  assert.ok(Math.abs(mirrored.cx - (1280 - cal.intrinsics.cx)) < 1e-6);
  assert.ok(Math.abs(mirrored.p2 + cal.intrinsics.p2) < 1e-9);
  const rot90 = transformIntrinsicsForCropResize(cal.intrinsics, {
    outputW: 1280,
    outputH: 720,
    rotationDeg: 90,
  });
  assert.equal(rot90.widthPx, 720);
  assert.equal(rot90.heightPx, 1280);
  assert.ok(Math.abs(rot90.fx - cal.intrinsics.fy) < 1e-6);

  console.log(
    `[D1] CameraIntrinsics: trainRMS=${cal.overallRmsPx.toFixed(4)}px, heldOutRMS=${cal.heldOutRmsPx.toFixed(4)}px, fx=${cal.intrinsics.fx.toFixed(2)} (gt ${gtIntr.fx}), k1=${cal.intrinsics.k1.toFixed(4)} (gt ${gtIntr.k1})`,
  );
});

/* ================================================================ D2: Marker Geometry, Dual-Branch PnP & SVG */

test('D2: 35mm vs 42mm marker scale error elimination + dual-branch PnP disambiguation + quality metrics + 100mm SVG', () => {
  const intr = {
    cameraKey: 'cam_1280',
    widthPx: 1280,
    heightPx: 720,
    fx: 1080,
    fy: 1080,
    cx: 640,
    cy: 360,
    k1: -0.15,
    k2: 0.03,
    p1: 0,
    p2: 0,
    k3: 0,
    reprojectionRmsPx: 0.1,
    calibrated: true,
    source: 'planar_calibration',
  };

  // True physical target: 35 mm markers at 60 mm spacing (NOT 42/77 mm!)
  const physCal35 = calibrateMarkerPhysicalDimensions({
    deviceId: 'probe_tag_35',
    layoutKind: 'printed_accessory',
    measuredMarkerEdgeMm: 35,
    measuredMarkerSpacingMm: 60,
    displayContext: { browserZoom: 1.0, devicePixelRatio: 2.0, cardCssWidthPx: 140 },
  });
  assert.equal(physCal35.calibrated, true);
  assert.ok(Math.abs(physCal35.markerSizeM - 0.035) < 1e-9);
  assert.ok(Math.abs(physCal35.markerSpacingM - 0.060) < 1e-9);

  // Project true 35 mm dual-marker card at Z = 0.55 m with realistic tilt & rotation
  const trueZ = 0.55;
  const truePos = new THREE.Vector3(0.06, -0.03, trueZ);
  // Facing camera: R_upright = diag(1, -1, -1), plus 18 deg tilt & 12 deg yaw
  const qUpright = new THREE.Quaternion().setFromRotationMatrix(
    new THREE.Matrix4().makeBasis(
      new THREE.Vector3(1, 0, 0),
      new THREE.Vector3(0, -1, 0),
      new THREE.Vector3(0, 0, -1),
    ),
  );
  const qTilt = new THREE.Quaternion().setFromEuler(
    new THREE.Euler(THREE.MathUtils.degToRad(18), THREE.MathUtils.degToRad(12), THREE.MathUtils.degToRad(-6), 'YXZ'),
  );
  const qTrue = qUpright.clone().multiply(qTilt).normalize();

  const halfS = 0.035 * 0.5;
  const halfB = 0.060 * 0.5;
  const projectCorner = (mx, my) => {
    const v = new THREE.Vector3(mx, my, 0).applyQuaternion(qTrue).add(truePos);
    return projectPoint([v.x, v.y, v.z], intr);
  };
  const markers35 = [0, 1].map((id) => {
    const cy = id === 0 ? halfB : -halfB;
    const corners = [
      projectCorner(-halfS, cy + halfS),
      projectCorner(halfS, cy + halfS),
      projectCorner(halfS, cy - halfS),
      projectCorner(-halfS, cy - halfS),
    ];
    return {
      id,
      corners,
      center: {
        x: corners.reduce((s, p) => s + p.x, 0) / 4,
        y: corners.reduce((s, p) => s + p.y, 0) / 4,
      },
      area: 2500,
      hamming: 0,
    };
  });

  // Uncalibrated baseline (assumes 42/77mm & fx=0.92*1280=1177.6)
  const uncalPose = estimatePhonePose(markers35, 1280, 720, DUAL_MARKER_BASELINE_M, DUAL_MARKER_SIZE_M);
  assert.ok(uncalPose);
  const uncalDepthErrMm = Math.abs(uncalPose.pos[2] - trueZ) * 1000;
  const expectedTheoreticalRatio = computeMarkerDepthScaleError(0.042, 0.035);
  assert.ok(Math.abs(expectedTheoreticalRatio - 1.2) < 1e-9);
  assert.ok(uncalDepthErrMm > 100, `Expected uncalibrated 42/77mm depth error > 100 mm, got ${uncalDepthErrMm.toFixed(1)} mm`);

  // Calibrated tracker + calibrated estimatePhonePose
  const tracker = new MarkerTracker(intr, physCal35, 'd2_sess');
  const calResult = tracker.estimate(markers35);
  assert.ok(calResult);
  assert.equal(calResult.usingCalibratedIntrinsics, true);
  assert.equal(calResult.usingCalibratedGeometry, true);
  const calDepthErrMm = Math.abs(calResult.selected.posCamM[2] - trueZ) * 1000;
  assert.ok(calDepthErrMm < 1.0, `Expected calibrated depth error < 1.0 mm, got ${calDepthErrMm.toFixed(3)} mm`);
  assert.ok(calResult.quality.reprojectionRmsPx < 0.05);

  const arucoCalPose = estimatePhonePose(markers35, 1280, 720, 0.060, 0.035, {
    intrinsics: intr,
    markerSizeM: 0.035,
    markerSpacingM: 0.060,
    calibratedGeometry: true,
  });
  assert.ok(arucoCalPose);
  assert.ok(Math.abs(arucoCalPose.pos[2] - trueZ) * 1000 < 1.0);
  assert.equal(arucoCalPose.calibratedIntrinsics, true);
  assert.equal(arucoCalPose.calibratedGeometry, true);

  // Partial occlusion metric check (1 of 2 markers occluded) + TrackingMeasurement provenance
  const partialWrap = tracker.toTrackingMeasurement([markers35[0]], 1000, 1012);
  assert.ok(partialWrap);
  const partialRes = partialWrap.estimate;
  assert.equal(partialRes.quality.partialOcclusion, true);
  assert.equal(partialRes.quality.occlusionFraction, 0.5);
  assert.equal(partialWrap.measurement.status, 'degraded');
  assert.equal(partialWrap.measurement.provenance, 'measured');
  assert.equal(partialWrap.measurement.axesObserved.depth, false);

  // Glare & blur image metrics
  const glareImg = { width: 1280, height: 720, data: new Uint8ClampedArray(1280 * 720 * 4).fill(255) };
  const glareRes = tracker.estimate(markers35, null, glareImg);
  assert.ok(glareRes && glareRes.quality.glareScore > 0.8 && glareRes.quality.blurScore > 0.8);

  // Dual-branch planar PnP ambiguity scoring with IMU gravity prior
  // Build weak-perspective far single marker (Z = 0.90 m, +25 deg tilt) and confirm IMU prior resolves branch!
  const qFar = qUpright.clone().multiply(
    new THREE.Quaternion().setFromEuler(new THREE.Euler(THREE.MathUtils.degToRad(25), 0, 0, 'YXZ')),
  );
  const farPos = [0, 0, 0.90];
  const farCorners = [
    [-halfS, halfS],
    [halfS, halfS],
    [halfS, -halfS],
    [-halfS, -halfS],
  ].map(([mx, my]) => {
    const v = new THREE.Vector3(mx, my, 0).applyQuaternion(qFar);
    return projectPoint([v.x + farPos[0], v.y + farPos[1], v.z + farPos[2]], intr);
  });
  const farMarker = [{ id: 0, corners: farCorners, center: { x: 640, y: 360 }, area: 400, hamming: 0 }];
  // Expected gravity in camera frame when marker +Y aligns with world up (-Y_cam): R * [0, -1, 0]
  const mFar = new THREE.Matrix4().makeRotationFromQuaternion(qFar).elements;
  const trueGravCam = [-mFar[4], -mFar[5], -mFar[6]];
  const ambigRes = estimateMarkerPoseWithAmbiguity(farMarker, {
    intrinsics: intr,
    physicalCalibration: calibrateMarkerPhysicalDimensions({
      deviceId: 'single_35',
      layoutKind: 'single_marker',
      measuredMarkerEdgeMm: 35,
    }),
    imuPrior: {
      qCamToMarkerPrior: [qFar.x, qFar.y, qFar.z, qFar.w],
      sigmaDeg: 5,
    },
  });
  assert.ok(ambigRes);
  const qSel = new THREE.Quaternion(...ambigRes.selected.qCamToMarker);
  const angToTrueDeg = (2 * Math.acos(Math.min(1, Math.abs(qSel.dot(qFar)))) * 180) / Math.PI;
  assert.ok(angToTrueDeg < 2.0, `Expected IMU prior to select true branch (< 2 deg), got ${angToTrueDeg.toFixed(2)} deg`);
  assert.ok(ambigRes.quality.obliqueIncidenceDeg > 15 && ambigRes.quality.obliqueIncidenceDeg < 40);

  // Layout / zoom invalidation + persistence
  assert.equal(
    validateMarkerPhysicalCalibration(physCal35, { browserZoom: 1.0, devicePixelRatio: 2.0, cardCssWidthPx: 140 }).valid,
    true,
  );
  assert.equal(
    validateMarkerPhysicalCalibration(physCal35, { browserZoom: 1.25, devicePixelRatio: 2.0, cardCssWidthPx: 140 }).valid,
    false,
  );
  assert.equal(
    validateMarkerPhysicalCalibration(physCal35, { browserZoom: 1.0, devicePixelRatio: 3.0, cardCssWidthPx: 140 }).valid,
    false,
  );
  assert.equal(
    validateMarkerPhysicalCalibration(invalidateMarkerCalibrationOnLayoutChange(physCal35)).valid,
    false,
  );
  const rtCal = deserializeMarkerCalibration(serializeMarkerCalibration(physCal35));
  assert.ok(rtCal && Math.abs(rtCal.markerSizeM - 0.035) < 1e-9);
  assert.equal(validateMarkerPhysicalCalibration(createDefaultMarkerPhysicalCalibration()).valid, false);

  // Printable rigid multi-marker SVG with 100 mm scale bar + contact-edge datum
  const svg1 = generateMultiMarkerAccessorySVG({ markerSizeMm: 35, markerSpacingMm: 60, tipOffsetMm: 22 });
  const svg2 = generateArucoSvg({ markerSizeMm: 35, markerSpacingMm: 60, tipOffsetMm: 22 });
  assert.equal(svg1, svg2);
  assert.ok(svg1.includes('100.0 mm VERIFICATION SCALE BAR'));
  assert.ok(svg1.includes('CONTACT-EDGE DATUM'));
  assert.ok(svg1.includes('width="35.000"'));
  assert.ok(svg1.includes('60.0mm'));
  // Verify exact 100 mm scale bar segment length
  const barMatch = /x1="([\d.]+)" y1="[\d.]+" x2="([\d.]+)" y2="[\d.]+" stroke="#0f172a" stroke-width="0.7"/.exec(svg1);
  assert.ok(barMatch && Math.abs(Number(barMatch[2]) - Number(barMatch[1]) - 100) < 1e-3);

  console.log(
    `[D2] 35mm Marker Depth Error: uncalibrated=${uncalDepthErrMm.toFixed(1)}mm -> calibrated=${calDepthErrMm.toFixed(3)}mm (reprojRMS=${calResult.quality.reprojectionRmsPx.toFixed(4)}px, imuBranchErr=${angToTrueDeg.toFixed(2)}deg)`,
  );
});

/* ================================================================ D3: Pivot & Axis Calibration */

test('D3: Pivot calibration SVD conditioning gate, RMS/p95/max, held-out evaluation, axis fixture, zero phantom tip translation', () => {
  const rTrue = [0.014, -0.118, 0.009];
  const cTrue = [0.045, -0.032, 0.480];
  const rng = mulberry32(101);

  const makePivotSample = (rxDeg, ryDeg, rzDeg, noiseM = 0) => {
    const q = new THREE.Quaternion().setFromEuler(
      new THREE.Euler(
        THREE.MathUtils.degToRad(rxDeg),
        THREE.MathUtils.degToRad(ryDeg),
        THREE.MathUtils.degToRad(rzDeg),
        'YXZ',
      ),
    ).normalize();
    const rRot = new THREE.Vector3(...rTrue).applyQuaternion(q);
    const nx = noiseM > 0 ? (rng() + rng() - 1) * noiseM : 0;
    const ny = noiseM > 0 ? (rng() + rng() - 1) * noiseM : 0;
    const nz = noiseM > 0 ? (rng() + rng() - 1) * noiseM : 0;
    return {
      positionM: [cTrue[0] - rRot.x + nx, cTrue[1] - rRot.y + ny, cTrue[2] - rRot.z + nz],
      orientation: [q.x, q.y, q.z, q.w],
    };
  };

  // Healthy multi-axis cone (36 train samples + 12 held-out samples)
  const trainSamples = [];
  for (let i = 0; i < 36; i++) {
    const phi = (i / 36) * Math.PI * 2;
    const rx = 28 * Math.sin(phi) + 8 * Math.cos(2 * phi);
    const ry = 26 * Math.cos(phi) + 10 * Math.sin(3 * phi);
    const rz = 22 * Math.sin(phi + 0.7);
    trainSamples.push(makePivotSample(rx, ry, rz, 0.0003));
  }
  const heldOutSamples = [];
  for (let i = 0; i < 12; i++) {
    const phi = ((i + 0.5) / 12) * Math.PI * 2;
    heldOutSamples.push(makePivotSample(32 * Math.cos(phi), 24 * Math.sin(phi), 18 * Math.cos(2 * phi), 0.0003));
  }

  const pivotRes = solvePivotCalibration(trainSamples);
  assert.equal(pivotRes.accepted, true, pivotRes.reason);
  assert.ok(pivotRes.conditionNumber < 25, `Unexpectedly high kappa=${pivotRes.conditionNumber}`);
  const tipErrM = Math.hypot(
    pivotRes.tipOffsetDeviceM[0] - rTrue[0],
    pivotRes.tipOffsetDeviceM[1] - rTrue[1],
    pivotRes.tipOffsetDeviceM[2] - rTrue[2],
  );
  assert.ok(tipErrM < 0.0005, `Expected tip error < 0.5 mm, got ${(tipErrM * 1000).toFixed(3)} mm`);
  assert.ok(pivotRes.residualRmsM < 0.0005);
  assert.ok(pivotRes.residualP95M < 0.0008);

  const heldEval = evaluatePivotOnHeldOut(pivotRes, heldOutSamples);
  assert.ok(heldEval.residualRmsM < 0.0006, `Held-out pivot RMS ${(heldEval.residualRmsM * 1000).toFixed(3)} mm`);

  // Conditioning gate rejections
  const noRotSamples = Array.from({ length: 16 }, () => makePivotSample(0, 0, 0, 0.0002));
  assert.equal(solvePivotCalibration(noRotSamples).accepted, false);

  const singleAxisSamples = Array.from({ length: 20 }, (_, i) => makePivotSample(0, 0, -40 + i * 4, 0));
  const singleAxisRes = solvePivotCalibration(singleAxisSamples);
  assert.equal(singleAxisRes.accepted, false);

  const tinyWobbleSamples = Array.from({ length: 20 }, (_, i) =>
    makePivotSample(2 * Math.sin(i), 2 * Math.cos(i), 1.5 * Math.sin(2 * i), 0),
  );
  assert.equal(solvePivotCalibration(tinyWobbleSamples).accepted, false);

  // Axis / line fixture calibration (rotated mounted phone relative to probe beam & lateral notch)
  const qDeviceFromProbeTrue = new THREE.Quaternion().setFromEuler(
    new THREE.Euler(THREE.MathUtils.degToRad(5), THREE.MathUtils.degToRad(-8), THREE.MathUtils.degToRad(3), 'YXZ'),
  ).normalize();
  const rLatTrue = new THREE.Vector3(1, 0, 0).applyQuaternion(qDeviceFromProbeTrue);
  const rBeamTrue = new THREE.Vector3(0, 1, 0).applyQuaternion(qDeviceFromProbeTrue);

  // Simulate moving probe along world +Z (beam) and world +X (lateral) in fixture
  const worldBeamDir = [0, 0, 1];
  const worldLatDir = [1, 0, 0];
  const worldPoseBeam = new THREE.Quaternion().setFromUnitVectors(
    rBeamTrue.clone().normalize(),
    new THREE.Vector3(...worldBeamDir),
  );
  const beamFixtureSamples = Array.from({ length: 8 }, (_, k) => {
    const pTipWorld = new THREE.Vector3(0.1, 0.2, 0.3 + k * 0.02);
    const rOff = new THREE.Vector3(...rTrue).applyQuaternion(worldPoseBeam);
    return {
      positionM: [pTipWorld.x - rOff.x, pTipWorld.y - rOff.y, pTipWorld.z - rOff.z],
      orientation: [worldPoseBeam.x, worldPoseBeam.y, worldPoseBeam.z, worldPoseBeam.w],
    };
  });
  const worldPoseLat = new THREE.Quaternion().setFromUnitVectors(
    rLatTrue.clone().normalize(),
    new THREE.Vector3(...worldLatDir),
  );
  const latFixtureSamples = Array.from({ length: 8 }, (_, k) => {
    const pTipWorld = new THREE.Vector3(0.1 + k * 0.02, 0.2, 0.3);
    const rOff = new THREE.Vector3(...rTrue).applyQuaternion(worldPoseLat);
    return {
      positionM: [pTipWorld.x - rOff.x, pTipWorld.y - rOff.y, pTipWorld.z - rOff.z],
      orientation: [worldPoseLat.x, worldPoseLat.y, worldPoseLat.z, worldPoseLat.w],
    };
  });

  const axisCal = calibrateProbeAxes({
    tipOffsetDeviceM: rTrue,
    beamSamples: beamFixtureSamples,
    lateralSamples: latFixtureSamples,
  });
  assert.equal(axisCal.accepted, true);
  const beamAngErr = (Math.acos(Math.min(1, Math.abs(new THREE.Vector3(...axisCal.r_beam).dot(rBeamTrue)))) * 180) / Math.PI;
  const latAngErr = (Math.acos(Math.min(1, Math.abs(new THREE.Vector3(...axisCal.r_lat).dot(rLatTrue)))) * 180) / Math.PI;
  assert.ok(beamAngErr < 0.05 && latAngErr < 0.05);

  // Single-extrinsic-application check: pure rotation around exact calibrated tip produces < 1e-6 m phantom translation
  const qCamDev = new THREE.Quaternion().setFromEuler(new THREE.Euler(0.1, -0.2, 0.05)).normalize();
  const tCamDev = [0.015, -0.025, 0.008];
  const T_camera_device = {
    fromFrame: 'PHONE_CAM',
    toFrame: 'WEBCAM_CAM',
    translationM: tCamDev,
    rotationQuat: [qCamDev.x, qCamDev.y, qCamDev.z, qCamDev.w],
    determinantSign: 1,
  };
  const T_device_probe = {
    fromFrame: 'PROBE_FACE',
    toFrame: 'PHONE_CAM',
    translationM: rTrue,
    rotationQuat: axisCal.rotationQuatDeviceFromProbe,
    determinantSign: 1,
  };
  // Compute combined probe tip in camera space: t_cam_probe = t_cam_dev + qCamDev * rTrue
  const qCamProbe = qCamDev.clone().multiply(new THREE.Quaternion(...T_device_probe.rotationQuat));
  const rCam = new THREE.Vector3(...rTrue).applyQuaternion(qCamDev).add(new THREE.Vector3(...tCamDev));

  let maxPhantomTransM = 0;
  for (let k = 0; k < 24; k++) {
    const qRot = new THREE.Quaternion().setFromEuler(
      new THREE.Euler(0.4 * Math.sin(k), 0.35 * Math.cos(k), 0.3 * Math.sin(2 * k)),
    ).normalize();
    // Place camera in world so world contact point stays fixed at cTrue
    const rRotated = rCam.clone().applyQuaternion(qRot);
    const T_world_camera = {
      fromFrame: 'WEBCAM_CAM',
      toFrame: 'WHOLE_BODY',
      translationM: [cTrue[0] - rRotated.x, cTrue[1] - rRotated.y, cTrue[2] - rRotated.z],
      rotationQuat: [qRot.x, qRot.y, qRot.z, qRot.w],
      determinantSign: 1,
    };
    const T_world_probe = composeWorldToProbeTransform(T_world_camera, T_camera_device, T_device_probe);
    const phantom = Math.hypot(
      T_world_probe.translationM[0] - cTrue[0],
      T_world_probe.translationM[1] - cTrue[1],
      T_world_probe.translationM[2] - cTrue[2],
    );
    if (phantom > maxPhantomTransM) maxPhantomTransM = phantom;
  }
  assert.ok(maxPhantomTransM < 1e-6, `Expected phantom translation < 1e-6 m, got ${maxPhantomTransM}`);

  // Guard against double-application / frame mismatch
  assert.throws(() =>
    composeWorldToProbeTransform(
      { fromFrame: 'WHOLE_BODY', toFrame: 'WHOLE_BODY', translationM: [0, 0, 0], rotationQuat: [0, 0, 0, 1] },
      T_camera_device,
      T_device_probe,
    ),
  );

  console.log(
    `[D3] Pivot: tipErr=${(tipErrM * 1000).toFixed(3)}mm, trainRMS=${(pivotRes.residualRmsM * 1000).toFixed(3)}mm, p95=${(pivotRes.residualP95M * 1000).toFixed(3)}mm, heldOutRMS=${(heldEval.residualRmsM * 1000).toFixed(3)}mm, kappa=${pivotRes.conditionNumber.toFixed(2)}, maxPhantomTipTrans=${maxPhantomTransM.toExponential(2)}m`,
  );
});

/* ================================================================ D4: 6-Region External Skin Registration & bodyScan.ts Audit */

test('D4: 7-region external skin registration (Kabsch, Umeyama, T_patient_probe, XR-webcam, invalidation) + bodyScan 7-region fix', async () => {
  const regions = ['head_face', 'neck_bp', 'thorax_abd', 'spine_pain', 'hip', 'lower_limb', 'upper_limb'];
  const rng = mulberry32(2026);
  const qTrue = new THREE.Quaternion().setFromEuler(new THREE.Euler(0.18, -0.42, 0.09)).normalize();
  const qInv = qTrue.clone().invert();
  const tTrue = new THREE.Vector3(0.15, -0.22, 1.35);

  const regionErrors = {};
  for (const reg of regions) {
    const lms = getRegionExternalLandmarks(reg, 'right');
    const regLms = lms.filter((l) => l.validationRole === 'registration');
    const heldLms = lms.filter((l) => l.validationRole === 'held_out_validation');
    assert.ok(regLms.length >= 3, `${reg} must have >= 3 registration skin landmarks`);
    assert.ok(heldLms.length >= 1, `${reg} must have >= 1 held-out validation landmark`);

    // Verify external skin coordinates are strictly distinct from internal bony coordinates
    for (const lm of lms) {
      assert.equal(lm.anatomicalKind, 'external_skin');
      assert.ok(lm.subcutaneousOffsetM > 0.005);
      const sep = Math.hypot(
        lm.positionWorldM[0] - lm.internalBoneRefWorldM[0],
        lm.positionWorldM[1] - lm.internalBoneRefWorldM[1],
        lm.positionWorldM[2] - lm.internalBoneRefWorldM[2],
      );
      assert.ok(sep > 0.005, `${reg}:${lm.id} external skin must differ from internal bone`);
    }

    // Generate synthetic noisy observed physical subject points mapped from canonical by inverse rigid transform
    const toObserved = (wPt, noiseM = 0.0008) => {
      const v = new THREE.Vector3(...wPt).sub(tTrue).applyQuaternion(qInv);
      return [
        v.x + (rng() + rng() - 1) * noiseM,
        v.y + (rng() + rng() - 1) * noiseM,
        v.z + (rng() + rng() - 1) * noiseM,
      ];
    };

    const fit = fitKabschRigid(
      regLms.map((l) => toObserved(l.positionWorldM)),
      regLms.map((l) => l.positionWorldM),
      {
        heldOutSource: heldLms.map((l) => toObserved(l.positionWorldM)),
        heldOutTarget: heldLms.map((l) => l.positionWorldM),
      },
    );
    assert.equal(fit.valid, true, `${reg} Kabsch failed: ${fit.reason}`);
    assert.equal(fit.transform.determinantSign, 1);
    assert.ok(fit.rmsErrorM < 0.002, `${reg} RMS ${(fit.rmsErrorM * 1000).toFixed(2)}mm`);
    assert.ok(fit.heldOutRmsM !== null && fit.heldOutRmsM < 0.004, `${reg} heldOut RMS ${(fit.heldOutRmsM * 1000).toFixed(2)}mm`);
    regionErrors[reg] = { rmsMm: fit.rmsErrorM * 1000, heldOutMm: fit.heldOutRmsM * 1000 };
  }

  // Bounded Umeyama scale recovery + clamp
  const hipRegLms = REGION_EXTERNAL_SKIN_LANDMARKS.hip.filter((l) => l.validationRole === 'registration');
  const scaleTrue = 1.18;
  const scaledSrc = hipRegLms.map((l) => {
    const v = new THREE.Vector3(...l.canonicalWorldRightM).sub(tTrue).applyQuaternion(qInv).multiplyScalar(1 / scaleTrue);
    return [v.x, v.y, v.z];
  });
  const umFit = fitBoundedUmeyama(
    scaledSrc,
    hipRegLms.map((l) => l.canonicalWorldRightM),
  );
  assert.equal(umFit.valid, true);
  assert.equal(umFit.scaleClamped, false);
  assert.ok(Math.abs(umFit.scale - scaleTrue) < 1e-6);

  const extremeScaledSrc = hipRegLms.map((l) => [
    l.canonicalWorldRightM[0] * 0.2,
    l.canonicalWorldRightM[1] * 0.2,
    l.canonicalWorldRightM[2] * 0.2,
  ]);
  const clampedUm = fitBoundedUmeyama(
    extremeScaledSrc,
    hipRegLms.map((l) => l.canonicalWorldRightM),
    { minScale: 0.70, maxScale: 1.45 },
  );
  assert.equal(clampedUm.scaleClamped, true);
  assert.equal(clampedUm.scale, 1.45);

  // Collinear rejection check
  const collinearFit = fitKabschRigid(
    [[0, 0, 0], [0.1, 0, 0], [0.2, 0, 0]],
    [[1, 0, 0], [1.1, 0, 0], [1.2, 0, 0]],
  );
  assert.equal(collinearFit.valid, false);

  // Explicit T_patient_probe = inv(T_camera_patient) * T_camera_probe
  const T_camera_patient = {
    fromFrame: 'WHOLE_BODY',
    toFrame: 'WEBCAM_CAM',
    translationM: [0.1, -0.05, 1.2],
    rotationQuat: [qTrue.x, qTrue.y, qTrue.z, qTrue.w],
    determinantSign: 1,
  };
  const patientProbeTrue = [0.02, -0.10, 0.08];
  const probeInCam = new THREE.Vector3(...patientProbeTrue).applyQuaternion(qTrue).add(new THREE.Vector3(0.1, -0.05, 1.2));
  const T_camera_probe = {
    fromFrame: 'PROBE_FACE',
    toFrame: 'WEBCAM_CAM',
    translationM: [probeInCam.x, probeInCam.y, probeInCam.z],
    rotationQuat: [qTrue.x, qTrue.y, qTrue.z, qTrue.w],
    determinantSign: 1,
  };
  const T_patient_probe = computePatientProbeTransform(T_camera_patient, T_camera_probe);
  assert.equal(T_patient_probe.fromFrame, 'PROBE_FACE');
  assert.equal(T_patient_probe.toFrame, 'WHOLE_BODY');
  assert.ok(
    Math.hypot(
      T_patient_probe.translationM[0] - patientProbeTrue[0],
      T_patient_probe.translationM[1] - patientProbeTrue[1],
      T_patient_probe.translationM[2] - patientProbeTrue[2],
    ) < 1e-12,
  );

  // XR-to-webcam frame alignment
  const qXrCam = new THREE.Quaternion().setFromEuler(new THREE.Euler(-0.3, 0.5, 0.12)).normalize();
  const tXrCam = new THREE.Vector3(-0.25, 0.14, 0.85);
  const xrPts = [
    [0, 0, 0],
    [0.18, 0.02, -0.04],
    [0.04, 0.22, 0.06],
    [-0.12, 0.08, 0.14],
  ];
  const camPts = xrPts.map((p) => {
    const v = new THREE.Vector3(...p).applyQuaternion(qXrCam).add(tXrCam);
    return [v.x, v.y, v.z];
  });
  const xrCamFit = alignXrAndWebcamFrames(xrPts, camPts);
  assert.equal(xrCamFit.valid, true);
  assert.ok(xrCamFit.rmsErrorM < 1e-12);

  // Drift / posture / side / landmark-set invalidation
  const regMgr = new BodyRegistrationManager();
  const neckLms = getRegionExternalLandmarks('neck_bp', 'right').filter((l) => l.validationRole === 'registration');
  const neckObs = neckLms.map((l) => l.positionWorldM);
  const regOk = regMgr.registerRegion(
    { regionId: 'neck_bp', side: 'right', postureKey: 'neutral', landmarkIds: neckLms.map((l) => l.id) },
    neckObs,
  );
  assert.equal(regOk.valid, true);
  assert.equal(
    regMgr.validate({ regionId: 'neck_bp', side: 'right', postureKey: 'neutral', landmarkIds: neckLms.map((l) => l.id) }).valid,
    true,
  );
  // Invalidate on side switch
  assert.equal(
    regMgr.validate({ regionId: 'neck_bp', side: 'left', postureKey: 'neutral', landmarkIds: neckLms.map((l) => l.id) }).valid,
    false,
  );
  // Re-register & invalidate on posture change (e.g. AXB arm abducted 90 deg)
  regMgr.registerRegion(
    { regionId: 'neck_bp', side: 'right', postureKey: 'neutral', landmarkIds: neckLms.map((l) => l.id) },
    neckObs,
  );
  assert.equal(
    regMgr.validate({ regionId: 'neck_bp', side: 'right', postureKey: 'arm_abducted_90', landmarkIds: neckLms.map((l) => l.id) }).valid,
    false,
  );
  // Re-register & invalidate on held-out drift > 25 mm
  regMgr.registerRegion(
    { regionId: 'neck_bp', side: 'right', postureKey: 'neutral', landmarkIds: neckLms.map((l) => l.id) },
    neckObs,
  );
  const heldClav = getRegionExternalLandmarks('neck_bp', 'right').find((l) => l.id === 'clavicle_mid_skin');
  assert.equal(
    regMgr.validate(
      { regionId: 'neck_bp', side: 'right', postureKey: 'neutral', landmarkIds: neckLms.map((l) => l.id) },
      {
        heldOutLandmarkId: 'clavicle_mid_skin',
        heldOutObservedM: [
          heldClav.positionWorldM[0] + 0.04,
          heldClav.positionWorldM[1],
          heldClav.positionWorldM[2],
        ],
        maxDriftM: 0.025,
      },
    ).valid,
    false,
  );

  // Audit bodyScan.ts directly in Node using a lightweight register hook for ?worker&inline & extensionless ./aruco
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
  const { BodyHipMapper } = await import('../../src/bodyScan.ts');
  const mapper = new BodyHipMapper();
  const pxScaleTrue = 500; // 500 px / m
  const toScreen = (wx, wy) => ({ x: 640 + wx * pxScaleTrue, y: 360 - wy * pxScaleTrue });

  // Verify each of the 6 regions + Acromion vs Coracoid yield distinct accurate pxPerMeter (within 0.1%)
  const tests6 = [
    { reg: 'head_face', p1: [0, 0.625], p2: [-0.078, 0.562], expectedAspect: 'ANTERIOR', pair: 'nasion_to_tragus_skin' },
    { reg: 'neck_bp', p1: [0, 0.404], p2: [-0.172, 0.422], opts: { presetId: 'isb' }, expectedAspect: 'ANTERIOR', pair: 'sternal_notch_to_acromion_skin' },
    { reg: 'neck_bp', p1: [0, 0.404], p2: [-0.175, 0.391], opts: { presetId: 'axb', landmark2Kind: 'coracoid' }, expectedAspect: 'ANTERIOR', pair: 'sternal_notch_to_coracoid_skin' },
    { reg: 'thorax_abd', p1: [0, 0.235], p2: [-0.127, -0.055], expectedAspect: 'ANTERIOR', pair: 'xiphoid_to_asis_skin' },
    { reg: 'spine_pain', p1: [-0.049, -0.042], p2: [0, 0.030], expectedAspect: 'POSTERIOR', pair: 'psis_to_l3_spinous_skin' },
    { reg: 'hip', p1: [-0.127, -0.055], p2: [0, -0.156], expectedAspect: 'ANTERIOR', pair: 'asis_to_pubis_skin' },
    { reg: 'lower_limb', p1: [-0.038, -0.548], p2: [-0.032, -0.915], expectedAspect: 'ANTERIOR', pair: 'med_fem_condyle_to_med_malleolus_skin' },
  ];

  for (const tc of tests6) {
    mapper.setActiveRegion(tc.reg, new THREE.Vector3(0, 0, 0), 'right');
    // spine_pain posterior view mirrors X on screen in unflipped rear view
    const sp1 = tc.expectedAspect === 'POSTERIOR' ? toScreen(-tc.p1[0], tc.p1[1]) : toScreen(tc.p1[0], tc.p1[1]);
    const sp2 = tc.expectedAspect === 'POSTERIOR' ? toScreen(-tc.p2[0], tc.p2[1]) : toScreen(tc.p2[0], tc.p2[1]);
    mapper.setLapCalibration(sp1, sp2, 1280, 720, tc.opts);
    const est = mapper.estimate(null, null, [], 1280, 720, 10);
    assert.ok(est && est.valid);
    assert.equal(est.lapLandmarkPair, tc.pair);
    assert.equal(est.aspect, tc.expectedAspect);
    assert.ok(
      Math.abs(est.pxPerMeter - pxScaleTrue) < 1.0,
      `${tc.pair}: expected pxPerMeter=${pxScaleTrue}, got ${est.pxPerMeter.toFixed(2)}`,
    );
  }

  // Verify left-side mirroring + projectToActiveSkin against a synthetic skin mesh across regions
  const skinMesh = new THREE.Mesh(
    new THREE.SphereGeometry(0.18, 16, 12),
    new THREE.MeshBasicMaterial(),
  );
  const smoothNorm = (hit, rayDir) => hit.face.normal.clone().normalize();
  mapper.setActiveRegion('spine_pain', new THREE.Vector3(0, 0, 0), 'left');
  mapper.setLapCalibration(toScreen(0.049, -0.042), toScreen(0, 0.030), 1280, 720);
  const spineLeftEst = mapper.estimate(null, null, [], 1280, 720, 11);
  assert.ok(spineLeftEst && spineLeftEst.valid && spineLeftEst.side === 'left' && spineLeftEst.aspect === 'POSTERIOR');
  // Also project probe tip near PSIS onto synthetic sphere skin
  skinMesh.position.set(0, 0, 0);
  skinMesh.updateMatrixWorld(true);
  const synthProbeEst = { ...spineLeftEst, probeTipPx: toScreen(0.02, 0.0) };
  const projHit = mapper.projectToActiveSkin(synthProbeEst, skinMesh, smoothNorm, 11);
  assert.ok(projHit && projHit.point.z < 0, `Expected posterior spine skin hit z < 0, got ${projHit?.point.z}`);

  // Verify switching region invalidates previous lapCal cleanly
  mapper.setActiveRegion('hip', new THREE.Vector3(), 'right');
  assert.equal(mapper.hasLapCalibration(), false);

  console.log('[D4] 6-Region Kabsch RMS & Held-Out Errors (mm):', JSON.stringify(regionErrors));
});

/* ================================================================ D5: Transport, Clock Sync, Fusion, 8-State Machine, Worker & Replay */

test('D5: Deduplication, zero/negative clock offsets, correlation prevention, outlier gate, 8-state machine, poseWorker & replay determinism', async () => {
  // 1. RTT Clock sync with positive, 0, and negative offsets + drift
  const clkNeg = new ClockSyncTracker();
  // Phone clock is 4200 ms AHEAD of host: host=1000, phoneSend=5190, phoneRecv=5210 (rtt=20 -> mid=5200 -> offset=-4200)
  const sNeg = clkNeg.recordPhonePingHost(5190, 1000, 5210);
  assert.equal(sNeg.rttMs, 20);
  assert.equal(sNeg.offsetMs, -4200);
  assert.equal(clkNeg.toHostTimeMs(5350), 1150);

  const clkZero = new ClockSyncTracker();
  const sZero = clkZero.recordPhonePingHost(990, 1000, 1010);
  assert.equal(sZero.offsetMs, 0);
  assert.equal(clkZero.toHostTimeMs(1234), 1234);

  // Clock drift tracking (+2.0 ms/s over 10 seconds)
  const clkDrift = new ClockSyncTracker();
  for (let sec = 0; sec <= 10; sec += 2) {
    const tClient = 1000 + sec * 1000;
    const trueOffset = -500 + 2.0 * sec;
    clkDrift.recordPhonePingHost(tClient - 10, tClient + trueOffset, tClient + 10);
  }
  const driftState = clkDrift.getState();
  assert.ok(Math.abs(driftState.driftMsPerSec - 2.0) < 0.05, `Expected drift ~2.0 ms/s, got ${driftState.driftMsPerSec}`);
  assert.ok(Math.abs(clkDrift.toHostTimeMs(15000) - (15000 + (-500 + 2.0 * 14))) < 0.5);

  // 2. Estimator transport dedup, obsolete session rejection, out-of-order within window, clock alignment
  const est = new MultimodalPoseEstimator({
    activeSessionId: 'sess_A',
    trackedTimeoutMs: 120,
    maxPredictionHorizonMs: 320,
    heldTimeoutMs: 900,
    reacquireDurationMs: 180,
    mahalanobisGateSq: 16,
  });

  // Calibration state transition UNINITIALISED -> CALIBRATING
  assert.equal(est.getState(), 'UNINITIALISED');
  est.beginCalibration(900);
  assert.equal(est.getState(), 'CALIBRATING');
  est.finishCalibration(950);

  const mkMeas = (overrides) => ({
    schemaVersion: '4.0.0',
    source: 'webcam_aruco',
    sessionId: 'sess_A',
    sequence: 1,
    captureTimestampMs: 1000,
    receiveTimestampMs: 1020,
    clockOffsetMs: 0,
    frameId: 'WEBCAM_CAM',
    positionM: [0.1, 0.0, 0.5],
    orientation: [0, 0, 0, 1],
    axesObserved: { position: true, orientation: true, depth: false },
    covariance: [1e-4, 1e-4, 1e-4, 1e-3, 1e-3, 1e-3],
    quality: 0.92,
    status: 'ok',
    calibrationRevision: 1,
    provenance: 'measured',
    ...overrides,
  });

  // Seq 1 accepted -> TRACKED
  const r1 = est.ingest(mkMeas({ sequence: 1, captureTimestampMs: 1000, receiveTimestampMs: 1015, clockOffsetMs: 0 }));
  assert.equal(r1.accepted, true);
  assert.equal(r1.state, 'TRACKED');
  assert.equal(r1.latencyMs, 15);

  // Obsolete session rejected
  const rObs = est.ingest(mkMeas({ sessionId: 'sess_OLD', sequence: 1, captureTimestampMs: 1030 }));
  assert.equal(rObs.accepted, false);
  assert.equal(rObs.rejectReason, 'obsolete_session');

  // Out-of-order seq 3 arrives before seq 2, then seq 2 arrives -> both accepted; duplicate seq 2 rejected!
  const r3 = est.ingest(mkMeas({ sequence: 3, captureTimestampMs: 1060, receiveTimestampMs: 1080, positionM: [0.12, 0, 0.5] }));
  assert.equal(r3.accepted, true);
  const r2 = est.ingest(mkMeas({ sequence: 2, captureTimestampMs: 1030, receiveTimestampMs: 1085, positionM: [0.11, 0, 0.5] }));
  assert.equal(r2.accepted, true);
  const r2Dup = est.ingest(mkMeas({ sequence: 2, captureTimestampMs: 1030, receiveTimestampMs: 1090 }));
  assert.equal(r2Dup.accepted, false);
  assert.equal(r2Dup.rejectReason, 'duplicate_sequence');

  // Negative clock offset on WebXR packet (remote capture 5120 with offset -4000 -> aligned 1120 ms, recv 1145 -> latency 25 ms)
  const xrTracker = new XrTracker({ calibrationRevision: 1 });
  xrTracker.recordClockPingPong(5090, 1100, 5110); // offset = -4000 ms
  assert.equal(xrTracker.getClockSync().getState().offsetMs, -4000);
  const xrMeas = xrTracker.processCompanionPacket(
    {
      v: 4,
      type: 'pose',
      room: 'r1',
      sessionId: 'sess_A',
      seq: 1,
      captureTimestampMs: 5120,
      xr: {
        mode: 'asis_pubis',
        tip: [0.13, 0, 0.5],
        q: [0, 0, 0, 1],
        depthProvenance: 'webxr_vio_pose',
      },
    },
    1145,
  );
  assert.ok(xrMeas);
  assert.equal(xrMeas.axesObserved.depth, false);
  const rXr = est.ingest(xrMeas);
  assert.equal(rXr.accepted, true);
  assert.equal(rXr.alignedCaptureMs, 1120);
  assert.equal(rXr.latencyMs, 25);

  // Correlated IMU prevention: phone_imu while phone_webxr is live (< 250 ms) must NOT double-count
  const imuTracker = new ImuTracker('sess_A');
  const qRot45 = new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0, 1, 0), Math.PI / 4);
  const imu1 = imuTracker.processSample({
    sessionId: 'sess_A',
    sequence: 1,
    captureTimestampMs: 1130,
    receiveTimestampMs: 1140,
    clockOffsetMs: 0,
    quaternion: [0, 0, 0, 1],
  });
  const imu2 = imuTracker.processSample({
    sessionId: 'sess_A',
    sequence: 2,
    captureTimestampMs: 1150,
    receiveTimestampMs: 1160,
    clockOffsetMs: 0,
    quaternion: [qRot45.x, qRot45.y, qRot45.z, qRot45.w],
  });
  const rImuSuppressed1 = est.ingest(imu1.measurement);
  const rImuSuppressed2 = est.ingest(imu2.measurement);
  assert.equal(rImuSuppressed1.applied, false);
  assert.equal(rImuSuppressed2.applied, false);
  assert.equal(rImuSuppressed2.rejectReason, 'suppressed_correlated_with_webxr_vio');

  // Body pose measurement updates T_camera_patient ONLY (never T_camera_probe), and honors inferred flag
  const bodyMeas = mkMeas({
    source: 'webcam_body_pose',
    sequence: 1,
    captureTimestampMs: 1160,
    receiveTimestampMs: 1180,
    positionM: [0.02, 0.01, 0.9],
    status: 'inferred',
    provenance: 'inferred',
    quality: 0.7,
  });
  const posBeforeBody = est.getPoseSnapshot().positionM;
  est.ingest(bodyMeas);
  const posAfterBody = est.getPoseSnapshot().positionM;
  assert.deepEqual(posAfterBody, posBeforeBody);
  assert.equal(est.isPatientEstimateInferred(), true);
  assert.ok(est.getPatientPoseTransform());
  assert.ok(est.getPatientProbeTransform());

  // Explicit XR-to-Webcam alignment unlocks T_patient_probe directly from XR_LOCAL poses
  est.setXrToWebcamAlignment({
    fromFrame: 'XR_LOCAL',
    toFrame: 'WEBCAM_CAM',
    translationM: [0.05, 0.02, 0.0],
    rotationQuat: [0, 0, 0, 1],
    determinantSign: 1,
  });
  assert.equal(est.getPatientProbeTransform()?.toFrame, 'WHOLE_BODY');

  // When WebXR VIO times out (> 250 ms), uncorrelated IMU orientation deltas actively predict orientation!
  const qRot60 = new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0, 1, 0), Math.PI / 3);
  const imuUnassoc = imuTracker.processSample({
    sessionId: 'sess_A',
    sequence: 3,
    captureTimestampMs: 1450,
    receiveTimestampMs: 1460,
    clockOffsetMs: 0,
    quaternion: [qRot60.x, qRot60.y, qRot60.z, qRot60.w],
  });
  // Keep estimator in PREDICTED at 1450 ms (last absolute was 1120 -> age 330 ms? Wait: advance absolute first)
  const rAbsForImu = est.ingest(mkMeas({ sequence: 30, captureTimestampMs: 1440, receiveTimestampMs: 1450, positionM: [0.135, 0, 0.5] }));
  assert.equal(rAbsForImu.accepted, true);
  const oriBeforeImu = [...est.getPoseSnapshot().orientation];
  const rImuActive = est.ingest(imuUnassoc.measurement);
  assert.equal(rImuActive.applied, true);
  assert.notDeepEqual(est.getPoseSnapshot().orientation, oriBeforeImu);

  // Restore lastAbsolute baseline at 1120/1200 timeline via direct standalone TrackingQualityMonitor check
  const qMon = new TrackingQualityMonitor(50);
  qMon.recordAccepted({
    source: 'webcam_aruco',
    alignedCaptureMs: 1000,
    receiveMs: 1012,
    latencyMs: 12,
    residualPosM: 0.002,
    residualDeg: 0.5,
    effectiveWeight: 0.85,
    status: 'active',
  });
  qMon.recordDuplicate('webcam_aruco');
  const monSnap = qMon.snapshot({
    timestampMs: 1015,
    state: 'TRACKED',
    overallConfidence: 0.9,
    positionSigmaM: 0.004,
    orientationSigmaRad: 0.015,
  });
  assert.equal(monSnap.totalDuplicates, 1);
  assert.equal(monSnap.latencyP50Ms, 12);

  // Mahalanobis outlier gate rejects sudden 0.8m spike
  const rSpike = est.ingest(
    mkMeas({
      sequence: 4,
      captureTimestampMs: 1470,
      receiveTimestampMs: 1485,
      positionM: [0.95, 0.80, 1.40],
    }),
  );
  assert.equal(rSpike.accepted, false);
  assert.equal(rSpike.rejectReason, 'mahalanobis_outlier_gated');

  // Degraded state check (capture 1500 ms so subsequent dropout timings match)
  const rDeg = est.ingest(
    mkMeas({
      sequence: 5,
      captureTimestampMs: 1500,
      receiveTimestampMs: 1515,
      positionM: [0.135, 0, 0.5],
      orientation: [...est.getPoseSnapshot().orientation],
      quality: 0.35,
      status: 'degraded',
    }),
  );
  assert.equal(rDeg.accepted, true);
  assert.equal(rDeg.state, 'DEGRADED');

  // Dropout transitions: PREDICTED -> HELD -> LOST
  // Last absolute was 1500 ms.
  est.step(1680); // age 180 ms in (120, 320] -> PREDICTED
  assert.equal(est.getState(), 'PREDICTED');
  assert.equal(est.getQualitySummary(1680).isPredicted, true);

  // Move beyond prediction horizon (320 ms) -> HELD, pose freezes and stale flag is true!
  const snapHeld1 = est.step(1900); // age 400 ms in (320, 900] -> HELD
  assert.equal(est.getState(), 'HELD');
  const qHeld = est.getQualitySummary(1900);
  assert.equal(qHeld.isHeld, true);
  assert.equal(qHeld.isStale, true);
  const snapHeld2 = est.step(2050);
  assert.deepEqual(snapHeld2.positionM, snapHeld1.positionM);

  // Move beyond held timeout (900 ms) -> LOST
  est.step(2500); // age 1000 ms > 900 -> LOST
  assert.equal(est.getState(), 'LOST');
  assert.equal(est.getQualitySummary(2500).isLost, true);
  assert.equal(est.getQualitySummary(2500).overallConfidence, 0);

  // Bumpless smooth recovery: REACQUIRING -> TRACKED (first step must NOT jump full 100% in 1 frame)
  const targetRecovPos = [0.22, 0.05, 0.56];
  const heldDistBefore = Math.hypot(
    snapHeld2.positionM[0] - targetRecovPos[0],
    snapHeld2.positionM[1] - targetRecovPos[1],
    snapHeld2.positionM[2] - targetRecovPos[2],
  );
  const rRec1 = est.ingest(
    mkMeas({
      sequence: 6,
      captureTimestampMs: 2550,
      receiveTimestampMs: 2565,
      positionM: targetRecovPos,
      quality: 0.95,
      status: 'ok',
    }),
  );
  assert.equal(rRec1.state, 'REACQUIRING');
  const step1Dist = Math.hypot(
    rRec1.pose.positionM[0] - snapHeld2.positionM[0],
    rRec1.pose.positionM[1] - snapHeld2.positionM[1],
    rRec1.pose.positionM[2] - snapHeld2.positionM[2],
  );
  assert.ok(step1Dist < heldDistBefore * 0.4, `Expected bumpless step1 < 40% of gap, got ${(step1Dist / heldDistBefore).toFixed(2)}`);

  // Converge smoothly over reacquireDurationMs (180 ms)
  est.ingest(mkMeas({ sequence: 7, captureTimestampMs: 2630, receiveTimestampMs: 2645, positionM: targetRecovPos }));
  const rRecDone = est.ingest(mkMeas({ sequence: 8, captureTimestampMs: 2750, receiveTimestampMs: 2765, positionM: targetRecovPos }));
  assert.equal(rRecDone.state, 'TRACKED');

  // Verify all 8 states were visited
  const visited = new Set(['UNINITIALISED', ...est.getStateHistory().map((h) => h.to)]);
  for (const st of ['UNINITIALISED', 'CALIBRATING', 'TRACKED', 'DEGRADED', 'PREDICTED', 'HELD', 'LOST', 'REACQUIRING']) {
    assert.ok(visited.has(st), `Missing state transition into ${st}`);
  }

  // Quality metrics readout
  const qSum = est.getQualitySummary(2765);
  assert.ok(qSum.latencyP50Ms > 0 && qSum.latencyP95Ms >= qSum.latencyP50Ms);
  assert.ok(qSum.totalDropouts >= 1);
  assert.ok(qSum.totalOutliers >= 1);
  assert.ok(qSum.totalDuplicates >= 1);
  assert.ok(qSum.totalObsoleteSessionRejects >= 1);

  // Explicit reset on mode/region/side/recenter/disconnect
  est.reset('recenter');
  assert.equal(est.getState(), 'UNINITIALISED');
  assert.equal(est.getResetCount(), 1);

  // 3. poseWorker timestamp preservation & inferred headless seeding audit
  const workerState = { lastVideoTs: -1, lastSeededAttemptMs: -9999, lastSeededCache: null };
  const exactCaptureMs = 43210.75;
  const mockUprightLm = Array.from({ length: 33 }, (_, i) => ({ x: 0.5, y: 0.5, z: 0, visibility: 0.1 }));
  mockUprightLm[0] = { x: 0.5, y: 0.18, z: -0.1, visibility: 0.9 };
  mockUprightLm[11] = { x: 0.62, y: 0.35, z: 0, visibility: 0.9 };
  mockUprightLm[12] = { x: 0.38, y: 0.35, z: 0, visibility: 0.9 };
  mockUprightLm[23] = { x: 0.58, y: 0.68, z: 0, visibility: 0.9 };
  mockUprightLm[24] = { x: 0.42, y: 0.68, z: 0, visibility: 0.9 };

  const respMeas = await evaluatePoseWorkerFrame({
    seq: 10,
    captureTimestampMs: exactCaptureMs,
    hintTorsoX: 0.5,
    detectVideo: () => ({ landmarks: [mockUprightLm], worldLandmarks: [mockUprightLm] }),
    state: workerState,
  });
  assert.equal(respMeas.captureTimestampMs, exactCaptureMs);
  assert.equal(respMeas.tsMs, exactCaptureMs);
  assert.equal(respMeas.seeded, false);
  assert.equal(respMeas.inferred, false);
  assert.equal(respMeas.provenance, 'measured');

  const respSeeded = await evaluatePoseWorkerFrame({
    seq: 11,
    captureTimestampMs: exactCaptureMs + 45.25,
    hintTorsoX: 0.5,
    detectVideo: () => ({ landmarks: [] }),
    detectSeeded: async () => ({ lm: mockUprightLm, worldLm: mockUprightLm }),
    state: workerState,
  });
  assert.equal(respSeeded.captureTimestampMs, exactCaptureMs + 45.25);
  assert.equal(respSeeded.seeded, true);
  assert.equal(respSeeded.inferred, true);
  assert.equal(respSeeded.provenance, 'inferred');

  const respHelper = buildPoseWorkerResponse(12, 99999.125, mockUprightLm, mockUprightLm, true);
  assert.equal(respHelper.captureTimestampMs, 99999.125);
  assert.equal(respHelper.inferred, true);
  assert.equal(respHelper.provenance, 'inferred');

  // 4. Opt-in SessionRecorder + deterministic SessionReplayer
  const recorder = new SessionRecorder({ recordingId: 'replay_test_1' });
  assert.equal(recorder.isEnabled(), false);
  recorder.recordMeasurement(mkMeas({ sequence: 1 })); // ignored while opt-in is disabled!
  assert.equal(recorder.getRecording().events.length, 0);

  recorder.start({ recordingId: 'replay_test_1' });
  recorder.recordBeginCalibration(900);
  recorder.recordFinishCalibration(950);
  for (let i = 1; i <= 6; i++) {
    recorder.recordMeasurement(
      mkMeas({
        sessionId: 'replay_sess',
        sequence: i,
        captureTimestampMs: 1000 + i * 33,
        receiveTimestampMs: 1000 + i * 33 + 18,
        positionM: [0.1 + i * 0.01, 0.02 * Math.sin(i), 0.5],
      }),
    );
  }
  recorder.recordStep(1400);
  recorder.recordStep(1700);
  recorder.recordMeasurement(
    mkMeas({
      sessionId: 'replay_sess',
      sequence: 7,
      captureTimestampMs: 1750,
      receiveTimestampMs: 1765,
      positionM: [0.20, 0.01, 0.5],
    }),
  );
  const savedJson = recorder.toJSON();
  recorder.stop();

  const rep1 = SessionReplayer.fromJSON(savedJson).replayAll(new MultimodalPoseEstimator());
  const rep2 = SessionReplayer.fromJSON(savedJson).replayAll(new MultimodalPoseEstimator());
  assert.equal(rep1.length, rep2.length);
  assert.equal(JSON.stringify(rep1), JSON.stringify(rep2), 'Session replay must be bitwise-identical');

  console.log(
    `[D5] StatesVisited=8/8, latencyP50=${qSum.latencyP50Ms.toFixed(1)}ms, p95=${qSum.latencyP95Ms.toFixed(1)}ms, dropouts=${qSum.totalDropouts}, outliers=${qSum.totalOutliers}, dups=${qSum.totalDuplicates}, obsolete=${qSum.totalObsoleteSessionRejects}, replayFrames=${rep1.length} (bitwise identical=true)`,
  );
});
