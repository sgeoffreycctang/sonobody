import test from 'node:test';
import assert from 'node:assert/strict';
import * as THREE from 'three';

import {
  computeRawHeadOverlayPoints,
  estimateHeadYawFromLandmarks,
  fitHeadEllipsoidFromObject,
  projectHeadFaceToEllipsoid,
} from '../../src/tracking/headProjection.ts';
import { REGION_POD_OFFSETS_RIGHT } from '../../src/tracking/bodyRegistration.ts';

function makeSyntheticHeadSkinMesh(podWorldOffset) {
  const geom = new THREE.SphereGeometry(1, 32, 24);
  geom.scale(0.078, 0.115, 0.095);
  const mesh = new THREE.Mesh(geom, new THREE.MeshBasicMaterial({ side: THREE.DoubleSide }));
  mesh.position.set(0, podWorldOffset.y + 0.015, podWorldOffset.z - 0.005);
  mesh.updateMatrixWorld(true);
  return mesh;
}

test('Phase A1: head_face has zero -15mm lateral bias and midline nose projects cleanly to x ≈ 0', () => {
  assert.equal(REGION_POD_OFFSETS_RIGHT.head_face[0], 0, 'head_face X offset must be 0 (no -15mm bias)');

  const podOffset = new THREE.Vector3(0, 0.565, 0);
  const skin = makeSyntheticHeadSkinMesh(podOffset);
  const ellipsoid = fitHeadEllipsoidFromObject(skin, podOffset);

  assert.equal(ellipsoid.center.x, 0);
  assert.ok(Math.abs(ellipsoid.aLat - 0.078) < 0.003);
  assert.ok(Math.abs(ellipsoid.aAp - 0.095) < 0.003);

  const pxPerMeter = 800;
  const headCenterPx = { x: 320, y: 200 };
  const proj = projectHeadFaceToEllipsoid({
    probeTipPx: { x: 320, y: 200 },
    headCenterPx,
    uMedPx: { x: 1, y: 0 },
    uCranPx: { x: 0, y: -1 },
    pxPerMeter,
    side: 'right',
    aspect: 'ANTERIOR',
    ellipsoid,
    headYawRad: 0,
    tareOffsetM: new THREE.Vector3(),
  });

  assert.ok(Math.abs(proj.surfacePoint.x) < 0.003, `Midline nose x=${proj.surfacePoint.x} must be within ±3mm of 0`);
  assert.ok(proj.outDir.z > 0.9, `Midline anterior normal z=${proj.outDir.z} must face anteriorly`);
});

test('Phase A2: Lateral face edge maps around curved head ellipsoid (|nx| > 0.8) on both sides & hits mesh radially', () => {
  const podOffset = new THREE.Vector3(0, 0.565, 0);
  const skin = makeSyntheticHeadSkinMesh(podOffset);
  const ellipsoid = fitHeadEllipsoidFromObject(skin, podOffset);
  const pxPerMeter = 800;
  const headCenterPx = { x: 320, y: 200 };
  const ray = new THREE.Raycaster();

  // Right side lateral cheek / TMJ (uMed points toward Left +X, so Right cheek is -uMed)
  const rightProj = projectHeadFaceToEllipsoid({
    probeTipPx: { x: 320 - 0.078 * pxPerMeter, y: 200 },
    headCenterPx,
    uMedPx: { x: 1, y: 0 },
    uCranPx: { x: 0, y: -1 },
    pxPerMeter,
    side: 'right',
    aspect: 'ANTERIOR',
    ellipsoid,
    headYawRad: 0,
    tareOffsetM: new THREE.Vector3(),
  });
  assert.ok(rightProj.outDir.x < -0.8, `Right lateral normal x=${rightProj.outDir.x} must be < -0.8`);

  const rayStartR = rightProj.surfacePoint.clone().addScaledVector(rightProj.outDir, 0.25);
  ray.set(rayStartR, rightProj.outDir.clone().negate());
  const hitsR = ray.intersectObject(skin, true);
  assert.ok(hitsR.length > 0, 'Outside-in radial ray must hit right lateral head skin mesh');
  assert.ok(hitsR[0].face.normal.x < -0.8, `Mesh hit normal x=${hitsR[0].face.normal.x} must be < -0.8`);

  // Left side lateral cheek / TMJ (+uMed)
  const leftProj = projectHeadFaceToEllipsoid({
    probeTipPx: { x: 320 + 0.078 * pxPerMeter, y: 200 },
    headCenterPx,
    uMedPx: { x: 1, y: 0 },
    uCranPx: { x: 0, y: -1 },
    pxPerMeter,
    side: 'left',
    aspect: 'ANTERIOR',
    ellipsoid,
    headYawRad: 0,
    tareOffsetM: new THREE.Vector3(),
  });
  assert.ok(leftProj.outDir.x > 0.8, `Left lateral normal x=${leftProj.outDir.x} must be > 0.8`);
});

test('Phase A3: Head yaw ±30 deg keeps probe anchored on head surface with < 5mm drift', () => {
  const podOffset = new THREE.Vector3(0, 0.565, 0);
  const skin = makeSyntheticHeadSkinMesh(podOffset);
  const ellipsoid = fitHeadEllipsoidFromObject(skin, podOffset);
  const pxPerMeter = 800;
  const earMidPx = { x: 320, y: 200 };

  // Test two clinical positions:
  // 1) Right zygoma/anterior-lateral cheek at theta = -60 deg under +30 deg left head turn (exposes right cheek)
  // 2) Nose tip at theta = 0 deg under +30 deg and -30 deg turns
  for (const [thetaTrue, yawDeg] of [
    [(-60 * Math.PI) / 180, 30],
    [(60 * Math.PI) / 180, -30],
    [0, 30],
    [0, -30],
  ]) {
    const yaw = (yawDeg * Math.PI) / 180;
    const xCamM = ellipsoid.aLat * Math.sin(thetaTrue) * Math.cos(yaw) + ellipsoid.aAp * Math.cos(thetaTrue) * Math.sin(yaw);
    const noseXCamM = ellipsoid.aAp * Math.sin(yaw);
    const rEarXCamM = -ellipsoid.aLat * Math.cos(yaw);
    const lEarXCamM = ellipsoid.aLat * Math.cos(yaw);

    const estYaw = estimateHeadYawFromLandmarks({
      nose: { x: earMidPx.x + noseXCamM * pxPerMeter, y: earMidPx.y, visibility: 0.99 },
      rEar: { x: earMidPx.x + rEarXCamM * pxPerMeter, y: earMidPx.y, visibility: 0.99 },
      lEar: { x: earMidPx.x + lEarXCamM * pxPerMeter, y: earMidPx.y, visibility: 0.99 },
      uMedPx: { x: 1, y: 0 },
      pxPerMeter,
    });
    assert.ok(Math.abs(estYaw.yawRad - yaw) < THREE.MathUtils.degToRad(3), `Yaw estimate drift too large for yaw=${yawDeg}`);

    const proj = projectHeadFaceToEllipsoid({
      probeTipPx: { x: earMidPx.x + xCamM * pxPerMeter, y: earMidPx.y },
      headCenterPx: estYaw.headCenterPx,
      uMedPx: { x: 1, y: 0 },
      uCranPx: { x: 0, y: -1 },
      pxPerMeter,
      side: thetaTrue <= 0 ? 'right' : 'left',
      aspect: 'ANTERIOR',
      ellipsoid,
      headYawRad: estYaw.yawRad,
      tareOffsetM: new THREE.Vector3(),
    });

    const truePt = new THREE.Vector3(
      ellipsoid.center.x + ellipsoid.aLat * Math.sin(thetaTrue),
      ellipsoid.center.y,
      ellipsoid.center.z + ellipsoid.aAp * Math.cos(thetaTrue),
    );
    const driftM = proj.surfacePoint.distanceTo(truePt);
    assert.ok(driftM < 0.005, `Head yaw ${yawDeg}deg theta=${thetaTrue.toFixed(2)} drift=${(driftM * 1000).toFixed(2)}mm >= 5mm`);
  }
});

test('Phase A4: Mirror overlay places TMJ/Zyg dot on same side as active ear landmark after mapPt()', () => {
  const outW = 320;
  const rawW = 640;
  const sx = outW / rawW;
  const mapPt = (p, mirror) => ({ x: mirror ? outW - p.x * sx : p.x * sx, y: p.y });

  const noseRaw = { x: 320, y: 120 };
  const rEarRaw = { x: 260, y: 125 }; // unmirrored raw image: Subject Right ear is at smaller X
  const lEarRaw = { x: 380, y: 125 }; // unmirrored raw image: Subject Left ear is at larger X

  for (const side of ['right', 'left']) {
    const rawPts = computeRawHeadOverlayPoints({
      headPtRaw: noseRaw,
      side,
      uMedPx: { x: 1, y: 0 },
      uCranPx: { x: 0, y: -1 },
      pxPerMeter: 800,
      rEar: rEarRaw,
      lEar: lEarRaw,
    });
    for (const mirror of [false, true]) {
      const headMapped = mapPt(rawPts.headPtRaw, mirror);
      const templeMapped = mapPt(rawPts.templePtRaw, mirror);
      const activeEarMapped = mapPt(side === 'right' ? rEarRaw : lEarRaw, mirror);
      const templeSign = Math.sign(templeMapped.x - headMapped.x);
      const earSign = Math.sign(activeEarMapped.x - headMapped.x);
      assert.equal(templeSign, earSign, `side=${side} mirror=${mirror}: TMJ dot must be on same side as active ear`);
    }
  }
});
