import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

import {
  estimateHeadYawFromLandmarks,
  extractHeadPoseFromFaceMatrix,
} from '../../src/tracking/headProjection.ts';
import { BodyRegistrationManager } from '../../src/tracking/bodyRegistration.ts';
import {
  createVisionBudgetState,
  updateVisionBudget,
} from '../../src/poseWorker.ts';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const fixturePath = path.resolve(__dirname, '../fixtures/landmarks/head_turns.json');
const fixture = JSON.parse(fs.readFileSync(fixturePath, 'utf8'));

test('Phase C1: FaceLandmarker 4x4 pose matrix and landmark yaw agree within ±10 deg across 0, ±45, +85 deg turns', () => {
  for (const frame of fixture.frames) {
    const pose = extractHeadPoseFromFaceMatrix(frame.matrix, false, 0.92);
    assert.ok(pose !== null, `Pose matrix must parse for ${frame.id}`);
    const yawDeg = pose.yaw * (180 / Math.PI);
    const errMatrix = Math.abs(yawDeg - frame.groundTruthYawDeg);
    assert.ok(
      errMatrix <= 10,
      `${frame.id}: matrix yaw=${yawDeg.toFixed(2)}° vs gt=${frame.groundTruthYawDeg}° (err=${errMatrix.toFixed(2)}° > 10°)`
    );

    const estMatrix = estimateHeadYawFromLandmarks({
      nasionPx: frame.landmarksPx.nasion,
      tragionL: frame.landmarksPx.tragionL,
      tragionR: frame.landmarksPx.tragionR,
      faceHeadPose: pose,
      uMedPx: { x: 1, y: 0 },
      pxPerMeter: frame.pxPerMeter,
    });
    assert.equal(estMatrix.source, 'face_matrix');
    const estMatrixDeg = estMatrix.yawRad * (180 / Math.PI);
    assert.ok(Math.abs(estMatrixDeg - frame.groundTruthYawDeg) <= 10);

    // Also verify geometric landmark fallback (without transformation matrix) stays within ±10 deg
    const estLm = estimateHeadYawFromLandmarks({
      nasionPx: frame.landmarksPx.nasion,
      tragionL: frame.landmarksPx.tragionL,
      tragionR: frame.landmarksPx.tragionR,
      uMedPx: { x: 1, y: 0 },
      pxPerMeter: frame.pxPerMeter,
    });
    assert.equal(estLm.source, 'face_landmarks');
    const estLmDeg = estLm.yawRad * (180 / Math.PI);
    assert.ok(
      Math.abs(estLmDeg - frame.groundTruthYawDeg) <= 10,
      `${frame.id}: landmark fallback yaw=${estLmDeg.toFixed(2)}° vs gt=${frame.groundTruthYawDeg}°`
    );
  }
});

test('Phase C2: Vision frame budget governor degrades to Pose-only after 6 consecutive frames > 45ms and stays active at 30ms', () => {
  let okState = createVisionBudgetState();
  for (let i = 0; i < 10; i++) {
    okState = updateVisionBudget(okState, 30);
    assert.equal(okState.degraded, false);
  }

  let slowState = createVisionBudgetState();
  for (let i = 0; i < 5; i++) {
    slowState = updateVisionBudget(slowState, 52);
    assert.equal(slowState.degraded, false, `Must wait for 6th consecutive >45ms frame (i=${i})`);
  }
  slowState = updateVisionBudget(slowState, 52);
  assert.equal(slowState.degraded, true, '6th frame averaging >45ms must trigger Pose-only degradation');
  assert.ok(slowState.avgInferMs > 45);
});

test('Phase C3: head_face BodyRegistrationManager fits nasion_glabella_skin, tragus_skin, and menton_chin_skin with < 2mm RMS', () => {
  const frontal = fixture.frames.find((f) => f.id === 'frontal_0deg');
  const mgr = new BodyRegistrationManager();
  const fit = mgr.registerRegion(
    {
      regionId: 'head_face',
      side: 'right',
      postureKey: 'ANTERIOR',
      landmarkIds: ['nasion_glabella_skin', 'tragus_skin', 'menton_chin_skin'],
    },
    [
      frontal.observedWholeBodyM.nasion_glabella_skin,
      frontal.observedWholeBodyM.tragus_right_skin,
      frontal.observedWholeBodyM.menton_chin_skin,
    ],
    { useUmeyama: false, fromFrame: 'PHYSICAL_SUBJECT', timestampMs: 1000 },
  );
  assert.equal(fit.valid, true, 'Rigid fit for head_face landmarks must succeed');
  assert.ok(fit.rmsErrorM < 0.002, `head_face registration RMS ${(fit.rmsErrorM * 1000).toFixed(2)} mm must be < 2 mm`);
});
