import test from 'node:test';
import assert from 'node:assert/strict';
import * as THREE from 'three';

import {
  fitHeadEllipsoidFromObject,
  projectHeadFaceToEllipsoid,
} from '../../src/tracking/headProjection.ts';
import {
  assessMarkerEdgeQuality,
  ImuArucoCarryOver,
  shouldResetLearnedHandOffset,
  validateTwoPointCalibration,
} from '../../src/tracking/lateralFusion.ts';

function makeSyntheticHeadSkinMesh(podWorldOffset) {
  const geom = new THREE.SphereGeometry(1, 32, 24);
  geom.scale(0.078, 0.115, 0.095);
  const mesh = new THREE.Mesh(geom, new THREE.MeshBasicMaterial({ side: THREE.DoubleSide }));
  mesh.position.set(0, podWorldOffset.y + 0.015, podWorldOffset.z - 0.005);
  mesh.updateMatrixWorld(true);
  return mesh;
}

test('Phase B1: IMU beam-direction fusion maps lateral cheek scans within 25 deg of -beam on both sides', () => {
  const podOffset = new THREE.Vector3(0, 0.565, 0);
  const skin = makeSyntheticHeadSkinMesh(podOffset);
  const ellipsoid = fitHeadEllipsoidFromObject(skin, podOffset);
  const pxPerMeter = 800;
  const headCenterPx = { x: 320, y: 200 };

  // Right side cheek scan: phone held flat on Right cheek -> beam points medially (+1, 0, 0)
  const rightProj = projectHeadFaceToEllipsoid({
    probeTipPx: { x: headCenterPx.x - 0.068 * pxPerMeter, y: headCenterPx.y },
    headCenterPx,
    uMedPx: { x: 1, y: 0 },
    uCranPx: { x: 0, y: -1 },
    pxPerMeter,
    side: 'right',
    aspect: 'ANTERIOR',
    ellipsoid,
    headYawRad: 0,
    tareOffsetM: new THREE.Vector3(),
    imuLive: true,
    imuBeamWorld: new THREE.Vector3(1, 0, 0),
    arucoConfidence: 0.2,
    preferFingertip: true,
  });
  assert.ok(rightProj.outDir.x < -0.8, `Right lateral normal outDir.x=${rightProj.outDir.x.toFixed(3)} must be < -0.8`);
  const rightHoriz = new THREE.Vector3(rightProj.outDir.x, 0, rightProj.outDir.z).normalize();
  const rightAngleDeg = rightHoriz.angleTo(new THREE.Vector3(-1, 0, 0)) * (180 / Math.PI);
  assert.ok(rightAngleDeg < 25, `Right lateral beam angle error=${rightAngleDeg.toFixed(1)}° must be < 25°`);

  // Left side cheek scan: phone held on Left cheek -> beam points medially (-1, 0, 0)
  const leftProj = projectHeadFaceToEllipsoid({
    probeTipPx: { x: headCenterPx.x + 0.068 * pxPerMeter, y: headCenterPx.y },
    headCenterPx,
    uMedPx: { x: 1, y: 0 },
    uCranPx: { x: 0, y: -1 },
    pxPerMeter,
    side: 'left',
    aspect: 'ANTERIOR',
    ellipsoid,
    headYawRad: 0,
    tareOffsetM: new THREE.Vector3(),
    imuLive: true,
    imuBeamWorld: new THREE.Vector3(-1, 0, 0),
    arucoConfidence: 0.2,
    preferFingertip: true,
  });
  assert.ok(leftProj.outDir.x > 0.8, `Left lateral normal outDir.x=${leftProj.outDir.x.toFixed(3)} must be > 0.8`);
  const leftHoriz = new THREE.Vector3(leftProj.outDir.x, 0, leftProj.outDir.z).normalize();
  const leftAngleDeg = leftHoriz.angleTo(new THREE.Vector3(1, 0, 0)) * (180 / Math.PI);
  assert.ok(leftAngleDeg < 25, `Left lateral beam angle error=${leftAngleDeg.toFixed(1)}° must be < 25°`);
});

test('Phase B2: 60-frame ArUco edge-on ImuArucoCarryOver maintains tip jitter < 8mm RMS', () => {
  const pxPerMeter = 800;
  const baseHand = { x: 245, y: 215 };
  const baseOffset = { x: 10, y: -22 };
  const baseTip = { x: baseHand.x + baseOffset.x, y: baseHand.y + baseOffset.y };
  const q0 = new THREE.Quaternion();

  const frontalQual = assessMarkerEdgeQuality([
    {
      id: 0,
      corners: [
        { x: 230, y: 180 },
        { x: 270, y: 180 },
        { x: 270, y: 220 },
        { x: 230, y: 220 },
      ],
    },
    {
      id: 1,
      corners: [
        { x: 230, y: 225 },
        { x: 270, y: 225 },
        { x: 270, y: 265 },
        { x: 230, y: 265 },
      ],
    },
  ], 1600);
  assert.equal(frontalQual.state, 'frontal');

  const carry = new ImuArucoCarryOver();
  carry.updateFromFrontalMarker({
    tipPx: baseTip,
    qImu: q0,
    handAnchorPx: baseHand,
    nowMs: 1000,
    pxPerMeter,
  });

  // Edge-on grazing marker quad (height foreshortened 80%)
  const edgeQual = assessMarkerEdgeQuality([
    {
      id: 0,
      corners: [
        { x: 235, y: 196 },
        { x: 275, y: 196 },
        { x: 275, y: 204 },
        { x: 235, y: 204 },
      ],
    },
  ], 1600);
  assert.equal(edgeQual.state, 'edge_on');
  assert.ok(edgeQual.confidence < 0.35);

  let sqErrM = 0;
  for (let i = 0; i < 60; i++) {
    const tMs = 1000 + (i + 1) * 33;
    const tiltRad = 0.1 * Math.sin(i * 0.2);
    const qNow = new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0, 0, 1), tiltRad);
    // Simulate sub-millimeter hand tremor (±0.8 px) on top of smooth sweep
    const handNow = {
      x: baseHand.x + 0.8 * Math.sin(i * 1.7),
      y: baseHand.y + 0.8 * Math.cos(i * 1.3),
    };
    const carried = carry.carryTip({
      qNow,
      handAnchorPx: handNow,
      nowMs: tMs,
      maxHoldMs: 2500,
    });
    assert.ok(carried !== null, `Carry frame ${i} must stay active within 2.5s hold`);

    // Ideal jitter-free rotated tip position
    const idealVec = new THREE.Vector3(baseOffset.x, baseOffset.y, 0).applyQuaternion(qNow);
    const idealTip = { x: baseHand.x + idealVec.x, y: baseHand.y + idealVec.y };
    const errPx = Math.hypot(carried.x - idealTip.x, carried.y - idealTip.y);
    const errM = errPx / pxPerMeter;
    sqErrM += errM * errM;
  }

  const rmsM = Math.sqrt(sqErrM / 60);
  assert.ok(rmsM < 0.008, `60-frame edge-on carry RMS error ${(rmsM * 1000).toFixed(2)} mm must be < 8 mm`);
});

test('Phase B3: shouldResetLearnedHandOffset returns false at 20 deg and true at 40 deg', () => {
  const qPrev = new THREE.Quaternion();
  const q20 = new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0, 1, 0), (20 * Math.PI) / 180);
  const q40 = new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0, 1, 0), (40 * Math.PI) / 180);

  assert.equal(shouldResetLearnedHandOffset(qPrev, q20, 35), false);
  assert.equal(shouldResetLearnedHandOffset(qPrev, q40, 35), true);
  assert.equal(shouldResetLearnedHandOffset(null, q40, 35), false);
});

test('Phase B4: validateTwoPointCalibration(' + "'head_face'" + ') rejects 4cm & 18cm and accepts 12cm', () => {
  const tooClose = validateTwoPointCalibration('head_face', [0, 0, 0], [0.04, 0, 0]);
  assert.equal(tooClose.valid, false);
  assert.equal(tooClose.code, 'TOO_CLOSE');

  const tooFar = validateTwoPointCalibration('head_face', [0, 0, 0], [0.18, 0, 0]);
  assert.equal(tooFar.valid, false);
  assert.equal(tooFar.code, 'TOO_FAR');

  const valid = validateTwoPointCalibration('head_face', [0, 0, 0], [0.12, 0, 0]);
  assert.equal(valid.valid, true);
  assert.ok(Math.abs(valid.distM - 0.12) < 1e-6);

  const invalidCoords = validateTwoPointCalibration('head_face', [0, Number.NaN, 0], [0.12, 0, 0]);
  assert.equal(invalidCoords.valid, false);
  assert.equal(invalidCoords.code, 'INVALID_COORDS');
});
