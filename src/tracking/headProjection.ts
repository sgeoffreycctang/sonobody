import * as THREE from 'three';
import type { BodyLaterality } from '../core/contracts';

export interface Point2D {
  x: number;
  y: number;
}

export interface LandmarkPoint2D extends Point2D {
  z?: number;
  visibility?: number;
}

export interface HeadEllipsoid {
  center: THREE.Vector3;
  aLat: number;
  aAp: number;
  aVert: number;
}

export interface FaceHeadPose {
  R: number[];
  t: [number, number, number];
  yaw: number;
  pitch: number;
  roll: number;
  confidence: number;
  source: 'face_matrix' | 'face_landmarks' | 'pose_ears';
}

export interface HeadEllipsoidProjectionParams {
  probeTipPx: Point2D;
  headCenterPx: Point2D;
  uMedPx: Point2D;
  uCranPx: Point2D;
  pxPerMeter: number;
  side: BodyLaterality;
  aspect: 'ANTERIOR' | 'LATERAL' | 'POSTERIOR';
  ellipsoid: HeadEllipsoid;
  headYawRad: number;
  tareOffsetM: THREE.Vector3;
  imuBeamWorld?: THREE.Vector3 | null;
  imuAzimuthRad?: number | null;
  imuLive?: boolean;
  arucoConfidence?: number;
  preferFingertip?: boolean;
}

export interface HeadEllipsoidProjectionResult {
  surfacePoint: THREE.Vector3;
  outDir: THREE.Vector3;
  corePoint: THREE.Vector3;
  thetaRad: number;
  thetaCamRad: number;
  thetaImuRad: number | null;
  xCamM: number;
  yRelM: number;
}

function clamp(v: number, lo: number, hi: number): number {
  return v < lo ? lo : v > hi ? hi : v;
}

export function wrapAnglePi(rad: number): number {
  let a = (rad + Math.PI) % (Math.PI * 2);
  if (a < 0) a += Math.PI * 2;
  return a - Math.PI;
}

export function angularDiffRad(a: number, b: number): number {
  return Math.abs(wrapAnglePi(a - b));
}

/**
 * Derive adult head ellipsoid half-extents directly from active head skin Object3D bounding box.
 * Midline x is pinned at 0 so there is zero unintended lateral bias (-15 mm bug removed).
 */
export function fitHeadEllipsoidFromObject(
  skin: THREE.Object3D | null | undefined,
  podWorldOffset: THREE.Vector3,
): HeadEllipsoid {
  const defaultCenter = new THREE.Vector3(0, podWorldOffset.y + 0.015, podWorldOffset.z - 0.005);
  let aLat = 0.078;
  let aAp = 0.095;
  let aVert = 0.115;

  if (skin) {
    const prevVis = skin.visible;
    skin.visible = true;
    const box = new THREE.Box3().setFromObject(skin);
    skin.visible = prevVis;
    if (!box.isEmpty()) {
      const size = new THREE.Vector3();
      const boxCenter = new THREE.Vector3();
      box.getSize(size);
      box.getCenter(boxCenter);
      if (Number.isFinite(size.x) && size.x > 0.08 && Number.isFinite(size.z) && size.z > 0.08) {
        aLat = clamp(size.x * 0.5, 0.068, 0.095);
        aAp = clamp(size.z * 0.5, 0.082, 0.115);
        aVert = clamp(size.y * 0.5, 0.095, 0.145);
        defaultCenter.y = clamp(boxCenter.y, podWorldOffset.y - 0.025, podWorldOffset.y + 0.055);
        defaultCenter.z = clamp(boxCenter.z, podWorldOffset.z - 0.035, podWorldOffset.z + 0.025);
      }
    }
  }

  return {
    center: defaultCenter,
    aLat,
    aAp,
    aVert,
  };
}

/**
 * Extract head pose (yaw/pitch/roll in radians) from MediaPipe FaceLandmarker 4x4 column-major matrix.
 * Convention: +yaw = subject turns head toward their anatomical Left (+X WHOLE_BODY), exposing Right cheek.
 */
export function extractHeadPoseFromFaceMatrix(
  matrixData: ArrayLike<number> | null | undefined,
  flipLR = false,
  confidence = 0.92,
): FaceHeadPose | null {
  if (!matrixData || matrixData.length < 16) return null;
  for (let i = 0; i < 16; i++) {
    if (!Number.isFinite(Number(matrixData[i]))) return null;
  }
  const m = new THREE.Matrix4().fromArray(Array.from(matrixData, Number));
  const e = new THREE.Euler().setFromRotationMatrix(m, 'YXZ');
  const pos = new THREE.Vector3().setFromMatrixPosition(m);
  const flipSign = flipLR ? -1 : 1;
  const yaw = clamp(e.y * flipSign, -1.45, 1.45);
  const pitch = clamp(e.x, -1.1, 1.1);
  const roll = clamp(e.z * flipSign, -1.1, 1.1);
  const me = m.elements;
  const R = [
    me[0], me[4], me[8],
    me[1], me[5], me[9],
    me[2], me[6], me[10],
  ];
  return {
    R,
    t: [pos.x, pos.y, pos.z],
    yaw,
    pitch,
    roll,
    confidence: clamp(confidence, 0, 1),
    source: 'face_matrix',
  };
}

/**
 * Estimate head-local yaw (radians) and head ellipsoid center in pixels from face matrix or ear/eye/nose landmarks.
 * Independent of torso yaw (`phiRad`), preventing torso posture from skewing face tracking.
 */
export function estimateHeadYawFromLandmarks(opts: {
  nose?: LandmarkPoint2D | null;
  lEar?: LandmarkPoint2D | null;
  rEar?: LandmarkPoint2D | null;
  lEye?: LandmarkPoint2D | null;
  rEye?: LandmarkPoint2D | null;
  nasionPx?: Point2D | null;
  tragionL?: Point2D | null;
  tragionR?: Point2D | null;
  uMedPx: Point2D;
  pxPerMeter: number;
  faceHeadPose?: FaceHeadPose | null;
  flipLR?: boolean;
}): {
  yawRad: number;
  headCenterPx: Point2D | null;
  source: 'face_matrix' | 'face_landmarks' | 'pose_ears' | 'none';
} {
  const {
    nose,
    lEar,
    rEar,
    lEye,
    rEye,
    nasionPx,
    tragionL,
    tragionR,
    uMedPx,
    pxPerMeter,
    faceHeadPose,
  } = opts;

  const scale = Math.max(40, pxPerMeter);

  if (faceHeadPose && faceHeadPose.confidence >= 0.4 && Number.isFinite(faceHeadPose.yaw)) {
    const yawRad = clamp(faceHeadPose.yaw, -1.45, 1.45);
    let headCenterPx: Point2D | null = null;
    if (tragionL && tragionR) {
      headCenterPx = { x: (tragionL.x + tragionR.x) * 0.5, y: (tragionL.y + tragionR.y) * 0.5 };
    } else if (lEar && rEar && (lEar.visibility ?? 1) >= 0.25 && (rEar.visibility ?? 1) >= 0.25) {
      headCenterPx = { x: (lEar.x + rEar.x) * 0.5, y: (lEar.y + rEar.y) * 0.5 };
    } else if (nasionPx) {
      headCenterPx = {
        x: nasionPx.x - uMedPx.x * (0.095 * Math.sin(yawRad)) * scale,
        y: nasionPx.y - uMedPx.y * (0.095 * Math.sin(yawRad)) * scale,
      };
    } else if (nose && (nose.visibility ?? 1) >= 0.3) {
      headCenterPx = {
        x: nose.x - uMedPx.x * (0.095 * Math.sin(yawRad)) * scale,
        y: nose.y - uMedPx.y * (0.095 * Math.sin(yawRad)) * scale,
      };
    }
    return { yawRad, headCenterPx, source: faceHeadPose.source };
  }

  // Face landmarks (tragions + nasion) when transformation matrix wasn't emitted
  const refNose = nasionPx ?? (nose && (nose.visibility ?? 1) >= 0.3 ? nose : null);
  if (tragionL && tragionR && refNose) {
    const earMid = { x: (tragionL.x + tragionR.x) * 0.5, y: (tragionL.y + tragionR.y) * 0.5 };
    const noseOffsetM = ((refNose.x - earMid.x) * uMedPx.x + (refNose.y - earMid.y) * uMedPx.y) / scale;
    const yawRad = Math.asin(clamp(noseOffsetM / 0.095, -0.996, 0.996));
    return { yawRad, headCenterPx: earMid, source: 'face_landmarks' };
  }

  const lEarOk = !!lEar && (lEar.visibility ?? 1) >= 0.25;
  const rEarOk = !!rEar && (rEar.visibility ?? 1) >= 0.25;

  if (lEarOk && rEarOk && lEar && rEar && refNose) {
    const earMid = { x: (lEar.x + rEar.x) * 0.5, y: (lEar.y + rEar.y) * 0.5 };
    const noseOffsetM = ((refNose.x - earMid.x) * uMedPx.x + (refNose.y - earMid.y) * uMedPx.y) / scale;
    const yawRad = Math.asin(clamp(noseOffsetM / 0.095, -0.996, 0.996));
    return { yawRad, headCenterPx: earMid, source: 'pose_ears' };
  }

  // Single visible ear + nose: reconstruct earMid using half-head width 0.078 m and nasal projection 0.095 m
  if (refNose && (lEarOk || rEarOk)) {
    const visEar = lEarOk ? lEar! : rEar!;
    const sEar = lEarOk ? 1 : -1; // +1 for Left ear (+uMed), -1 for Right ear (-uMed)
    const dxM = ((refNose.x - visEar.x) * uMedPx.x + (refNose.y - visEar.y) * uMedPx.y) / scale;
    // dxM ≈ 0.095 * sin(yaw) - sEar * 0.078 * cos(yaw)
    const R = Math.hypot(0.095, 0.078);
    const phi = Math.atan2(sEar * 0.078, 0.095);
    const yawRad = clamp(Math.asin(clamp(dxM / R, -0.96, 0.96)) + phi, -1.35, 1.35);
    const headCenterPx = {
      x: refNose.x - uMedPx.x * (0.095 * Math.sin(yawRad)) * scale,
      y: refNose.y - uMedPx.y * (0.095 * Math.sin(yawRad)) * scale,
    };
    return { yawRad, headCenterPx, source: 'pose_ears' };
  }

  const lEyeOk = !!lEye && (lEye.visibility ?? 1) >= 0.28;
  const rEyeOk = !!rEye && (rEye.visibility ?? 1) >= 0.28;
  if (lEyeOk && rEyeOk && lEye && rEye && refNose) {
    const eyeMid = { x: (lEye.x + rEye.x) * 0.5, y: (lEye.y + rEye.y) * 0.5 };
    const noseOffsetM = ((refNose.x - eyeMid.x) * uMedPx.x + (refNose.y - eyeMid.y) * uMedPx.y) / scale;
    const yawRad = clamp(Math.asin(clamp(noseOffsetM / 0.045, -0.92, 0.92)), -1.2, 1.2);
    const headCenterPx = {
      x: refNose.x - uMedPx.x * (0.095 * Math.sin(yawRad)) * scale,
      y: refNose.y - uMedPx.y * (0.095 * Math.sin(yawRad)) * scale,
    };
    return { yawRad, headCenterPx, source: 'pose_ears' };
  }

  return { yawRad: 0, headCenterPx: refNose ? { x: refNose.x, y: refNose.y } : null, source: 'none' };
}

/**
 * Curved head-ellipsoid projection with closed-form head-yaw inversion and optional IMU/6-DoF circular beam fusion.
 * - theta = 0 is anterior midline (+Z)
 * - theta = -pi/2 is right lateral (-X WHOLE_BODY)
 * - theta = +pi/2 is left lateral (+X WHOLE_BODY)
 */
export function projectHeadFaceToEllipsoid(params: HeadEllipsoidProjectionParams): HeadEllipsoidProjectionResult {
  const {
    probeTipPx,
    headCenterPx,
    uMedPx,
    uCranPx,
    pxPerMeter,
    aspect,
    ellipsoid,
    headYawRad,
    tareOffsetM,
    imuBeamWorld,
    imuAzimuthRad,
    imuLive = false,
    arucoConfidence = 0,
    preferFingertip = false,
  } = params;

  const scale = Math.max(40, pxPerMeter);
  const dxPx = probeTipPx.x - headCenterPx.x;
  const dyPx = probeTipPx.y - headCenterPx.y;

  // xCamM in camera-right (+X WHOLE_BODY / subject Left) and yRelM along cranial +Y
  const xCamM = (dxPx * uMedPx.x + dyPx * uMedPx.y) / scale + tareOffsetM.x;
  const yRelM = (dxPx * uCranPx.x + dyPx * uCranPx.y) / scale + tareOffsetM.y;

  const cosY = Math.cos(headYawRad);
  const sinY = Math.sin(headYawRad);
  const A = ellipsoid.aLat * cosY;
  const B = ellipsoid.aAp * sinY;
  const R = Math.max(0.04, Math.hypot(A, B));
  const alpha = Math.atan2(B, A);
  const ratio = xCamM / R;
  const u = clamp(ratio, -0.996, 0.996);

  const phi1 = Math.asin(u);
  const phi2 = (u >= 0 ? Math.PI : -Math.PI) - phi1;
  const cand1 = wrapAnglePi(phi1 - alpha);
  const cand2 = wrapAnglePi(phi2 - alpha);

  let thetaImu: number | null = null;
  if (imuLive) {
    if (imuBeamWorld && (Math.abs(imuBeamWorld.x) > 1e-4 || Math.abs(imuBeamWorld.z) > 1e-4)) {
      // Outward surface normal target ≈ -beam
      thetaImu = Math.atan2(-imuBeamWorld.x, -imuBeamWorld.z);
    } else if (imuAzimuthRad !== undefined && imuAzimuthRad !== null && Number.isFinite(imuAzimuthRad)) {
      thetaImu = wrapAnglePi(imuAzimuthRad - headYawRad);
    }
  }

  const camDepth = (th: number): number =>
    -ellipsoid.aLat * Math.sin(th) * sinY + ellipsoid.aAp * Math.cos(th) * cosY;

  let thetaCam: number;
  if (aspect === 'POSTERIOR') {
    thetaCam = camDepth(cand1) <= camDepth(cand2) ? cand1 : cand2;
  } else if (thetaImu !== null) {
    thetaCam = angularDiffRad(cand1, thetaImu) <= angularDiffRad(cand2, thetaImu) ? cand1 : cand2;
  } else {
    thetaCam = camDepth(cand1) >= camDepth(cand2) ? cand1 : cand2;
  }

  let theta = thetaCam;
  if (thetaImu !== null) {
    const outOfEdge = Math.abs(ratio) > 0.96;
    const wImu = (outOfEdge || preferFingertip || arucoConfidence < 0.65) ? 0.65 : 0.40;
    const wCam = 1 - wImu;
    const sx = wImu * Math.sin(thetaImu) + wCam * Math.sin(thetaCam);
    const sz = wImu * Math.cos(thetaImu) + wCam * Math.cos(thetaCam);
    if (sx * sx + sz * sz > 1e-6) {
      theta = Math.atan2(sx, sz);
    }
  }

  const maxFrontRad = (110 * Math.PI) / 180;
  if (aspect !== 'POSTERIOR') {
    theta = clamp(theta, -maxFrontRad, maxFrontRad);
  } else {
    theta = wrapAnglePi(theta);
  }

  const modelY = clamp(
    ellipsoid.center.y + yRelM,
    ellipsoid.center.y - 0.145,
    ellipsoid.center.y + 0.145,
  );
  const surfX = ellipsoid.center.x + ellipsoid.aLat * Math.sin(theta);
  const surfZ = ellipsoid.center.z + ellipsoid.aAp * Math.cos(theta) + tareOffsetM.z;

  const dyNorm = clamp(((modelY - ellipsoid.center.y) / (ellipsoid.aVert * ellipsoid.aVert)) * 0.28, -0.35, 0.35);
  const outDir = new THREE.Vector3(
    Math.sin(theta) / ellipsoid.aLat,
    dyNorm,
    Math.cos(theta) / ellipsoid.aAp,
  ).normalize();

  return {
    surfacePoint: new THREE.Vector3(surfX, modelY, surfZ),
    outDir,
    corePoint: new THREE.Vector3(ellipsoid.center.x, modelY, ellipsoid.center.z),
    thetaRad: theta,
    thetaCamRad: thetaCam,
    thetaImuRad: thetaImu,
    xCamM,
    yRelM,
  };
}

/**
 * Compute raw camera-pixel coordinates for Head/Nose and TMJ/Zygoma BEFORE mirror mapping (`mapPt`).
 * Fixes mirror double-flip where +16/-16 was previously applied after `mapPt`.
 */
export function computeRawHeadOverlayPoints(params: {
  headPtRaw: Point2D;
  side: BodyLaterality;
  uMedPx: Point2D;
  uCranPx: Point2D;
  pxPerMeter: number;
  tragionL?: Point2D | null;
  tragionR?: Point2D | null;
  lEar?: Point2D | null;
  rEar?: Point2D | null;
}): { headPtRaw: Point2D; templePtRaw: Point2D } {
  const { headPtRaw, side, uMedPx, uCranPx, pxPerMeter, tragionL, tragionR, lEar, rEar } = params;
  const activeTragion = side === 'left' ? (tragionL ?? lEar) : (tragionR ?? rEar);
  if (activeTragion && Number.isFinite(activeTragion.x) && Number.isFinite(activeTragion.y)) {
    return {
      headPtRaw,
      templePtRaw: { x: activeTragion.x, y: activeTragion.y },
    };
  }
  const sMed = side === 'left' ? 1 : -1; // +uMed = Left (+X), -uMed = Right (-X)
  const earSpanPx = 0.075 * Math.max(40, pxPerMeter);
  return {
    headPtRaw,
    templePtRaw: {
      x: headPtRaw.x + uMedPx.x * sMed * earSpanPx + uCranPx.x * (-0.01 * Math.max(40, pxPerMeter)),
      y: headPtRaw.y + uMedPx.y * sMed * earSpanPx + uCranPx.y * (-0.01 * Math.max(40, pxPerMeter)),
    },
  };
}
