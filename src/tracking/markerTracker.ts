import * as THREE from 'three';
import type { QuatTuple, RigidTransform3D, Vec3Tuple } from '../core/coordinateFrames';
import type { TrackingMeasurement } from '../core/contracts';
import type { CameraIntrinsics, Point2DLike } from './cameraCalibration';
import type { MarkerPhysicalCalibration } from './deviceCalibration';

/**
 * D2 Calibrated Planar Marker Tracker & Dual-Branch PnP Solver.
 *
 * - Consumes calibrated CameraIntrinsics (Brown-Conrady undistortion + projection)
 *   and independently calibrated MarkerPhysicalCalibration (`markerSizeM`, `markerSpacingM`).
 * - Evaluates both planar PnP pose branches (Branch A direct + Branch B weak-perspective
 *   normal reflection) via 6-DoF Levenberg-Marquardt pixel reprojection refinement and scores
 *   branches by reprojection RMS, positive tz, temporal continuity, and optional IMU prior.
 * - Reports partial occlusion, glare/saturation, corner blur, and oblique incidence angle.
 * - Generates printable rigid multi-marker accessory SVGs with 100 mm scale verification
 *   bar and contact-edge datum reference.
 */

export type MarkerIdLike = 0 | 1;

export interface MarkerDetectionInput {
  id: MarkerIdLike;
  /** Canonical corners [TL, TR, BR, BL] in pixels. */
  corners: [Point2DLike, Point2DLike, Point2DLike, Point2DLike];
  center?: Point2DLike;
  area?: number;
  hamming?: number;
}

export interface MarkerImuPrior {
  /** Expected camera-to-marker orientation quaternion [x, y, z, w] or gravity vector in camera frame. */
  qCamToMarkerPrior?: QuatTuple;
  /** Unit gravity vector measured in camera frame (points down along +Y_cam in standard upright webcam). */
  gravityCam?: Vec3Tuple;
  /** Unit gravity vector expected in marker local frame (e.g. [0, -1, 0] for upright card). */
  gravityMarker?: Vec3Tuple;
  /** Angular uncertainty (deg) of the IMU prior; smaller gives stronger disambiguation weight. */
  sigmaDeg?: number;
}

export interface MarkerQualityMetrics {
  markersDetectedCount: number;
  expectedMarkerCount: number;
  partialOcclusion: boolean;
  occlusionFraction: number;
  glareScore: number;         // [0..1], 0 = no glare
  blurScore: number;          // [0..1], 0 = crisp edges
  obliqueIncidenceDeg: number; // [0..90] angle between view ray and marker normal
  reprojectionRmsPx: number;
  overallQuality: number;     // [0..1]
}

export interface PlanarPnPBranch {
  branchId: 'A' | 'B';
  posCamM: Vec3Tuple;
  rotCamToMarker: number[]; // 3x3 row-major
  qCamToMarker: QuatTuple;
  rotRel: number[]; // 3x3 row-major relative to upright camera-facing pose
  euler: { rotate: number; tilt: number; rock: number };
  T_camera_marker: RigidTransform3D;
  reprojectionRmsPx: number;
  tzPositive: boolean;
  temporalScore: number;
  imuPriorScore: number;
  totalCost: number;
}

export interface MarkerPoseEstimateResult {
  selected: PlanarPnPBranch;
  branches: [PlanarPnPBranch, PlanarPnPBranch];
  ambiguityRatio: number;
  quality: MarkerQualityMetrics;
  usingCalibratedIntrinsics: boolean;
  usingCalibratedGeometry: boolean;
  intrinsicsSource: string;
  markerSizeM: number;
  markerSpacingM: number;
}

export interface MarkerPoseOptions {
  intrinsics: CameraIntrinsics;
  physicalCalibration: MarkerPhysicalCalibration;
  previousPose?: PlanarPnPBranch | null;
  imuPrior?: MarkerImuPrior | null;
  imageData?: { width: number; height: number; data: Uint8ClampedArray | Uint8Array } | null;
  expectedMarkerCount?: number;
  weightTemporal?: number;
  weightImu?: number;
}

export interface MultiMarkerAccessorySvgOptions {
  markerSizeMm?: number;
  markerSpacingMm?: number;
  tipOffsetMm?: number;
  quietZoneMm?: number;
  markerIds?: ReadonlyArray<MarkerIdLike>;
  title?: string;
  lightHex?: string;
}

const LOCAL_PATTERNS: Record<MarkerIdLike, readonly number[]> = {
  0: [
    1, 0, 1, 1,
    0, 1, 1, 0,
    0, 0, 0, 1,
    1, 0, 1, 0,
  ],
  1: [
    0, 0, 1, 0,
    1, 1, 0, 0,
    0, 1, 1, 1,
    1, 0, 0, 1,
  ],
};

/* ------------------------------------------------------------------ Distortion & Linear Algebra */

function projectWithIntrinsics(ptCam: Vec3Tuple, intr: CameraIntrinsics): Point2DLike | null {
  const z = ptCam[2];
  if (!Number.isFinite(z) || z <= 1e-5) return null;
  const xn = ptCam[0] / z;
  const yn = ptCam[1] / z;
  const r2 = xn * xn + yn * yn;
  const r4 = r2 * r2;
  const r6 = r4 * r2;
  const radial = 1 + intr.k1 * r2 + intr.k2 * r4 + intr.k3 * r6;
  const xy2 = 2 * xn * yn;
  const xd = xn * radial + intr.p1 * xy2 + intr.p2 * (r2 + 2 * xn * xn);
  const yd = yn * radial + intr.p1 * (r2 + 2 * yn * yn) + intr.p2 * xy2;
  return { x: intr.fx * xd + intr.cx, y: intr.fy * yd + intr.cy };
}

function undistortToNorm(px: Point2DLike, intr: CameraIntrinsics): Point2DLike {
  const xd = (px.x - intr.cx) / intr.fx;
  const yd = (px.y - intr.cy) / intr.fy;
  const { k1, k2, p1, p2, k3 } = intr;
  if (k1 === 0 && k2 === 0 && p1 === 0 && p2 === 0 && k3 === 0) {
    return { x: xd, y: yd };
  }
  let x = xd;
  let y = yd;
  for (let i = 0; i < 10; i++) {
    const r2 = x * x + y * y;
    const r4 = r2 * r2;
    const r6 = r4 * r2;
    const radial = 1 + k1 * r2 + k2 * r4 + k3 * r6;
    const xy2 = 2 * x * y;
    const fx = x * radial + p1 * xy2 + p2 * (r2 + 2 * x * x) - xd;
    const fy = y * radial + p1 * (r2 + 2 * y * y) + p2 * xy2 - yd;
    if (fx * fx + fy * fy < 1e-18) break;
    const dRad = k1 + 2 * k2 * r2 + 3 * k3 * r4;
    const j00 = radial + 2 * x * x * dRad + 2 * p1 * y + 6 * p2 * x;
    const j01 = 2 * x * y * dRad + 2 * p1 * x + 2 * p2 * y;
    const j11 = radial + 2 * y * y * dRad + 6 * p1 * y + 2 * p2 * x;
    const det = j00 * j11 - j01 * j01;
    if (Math.abs(det) < 1e-12) break;
    const dx = (j11 * fx - j01 * fy) / det;
    const dy = (-j01 * fx + j00 * fy) / det;
    x -= dx;
    y -= dy;
    if (dx * dx + dy * dy < 1e-18) break;
  }
  return { x, y };
}

function jacobiSym(AIn: Float64Array, n: number): { values: Float64Array; vectors: Float64Array } {
  const A = Float64Array.from(AIn);
  const V = new Float64Array(n * n);
  for (let i = 0; i < n; i++) V[i * n + i] = 1;
  for (let sweep = 0; sweep < 28; sweep++) {
    let off = 0;
    for (let p = 0; p < n - 1; p++) {
      for (let q = p + 1; q < n; q++) {
        const apq = A[p * n + q];
        off += apq * apq;
        if (Math.abs(apq) < 1e-14) continue;
        const app = A[p * n + p];
        const aqq = A[q * n + q];
        const tau = (aqq - app) / (2 * apq);
        const t = tau >= 0 ? 1 / (tau + Math.sqrt(1 + tau * tau)) : -1 / (-tau + Math.sqrt(1 + tau * tau));
        const c = 1 / Math.sqrt(1 + t * t);
        const s = t * c;
        A[p * n + p] = app - t * apq;
        A[q * n + q] = aqq + t * apq;
        A[p * n + q] = 0;
        A[q * n + p] = 0;
        for (let r = 0; r < n; r++) {
          if (r !== p && r !== q) {
            const mp = A[r * n + p];
            const mq = A[r * n + q];
            A[r * n + p] = c * mp - s * mq;
            A[p * n + r] = A[r * n + p];
            A[r * n + q] = s * mp + c * mq;
            A[q * n + r] = A[r * n + q];
          }
          const vp = V[r * n + p];
          const vq = V[r * n + q];
          V[r * n + p] = c * vp - s * vq;
          V[r * n + q] = s * vp + c * vq;
        }
      }
    }
    if (off < 1e-22) break;
  }
  const order = Array.from({ length: n }, (_, i) => i).sort((a, b) => A[a * n + a] - A[b * n + b]);
  const values = new Float64Array(n);
  const vectors = new Float64Array(n * n);
  for (let col = 0; col < n; col++) {
    const sc = order[col];
    values[col] = A[sc * n + sc];
    for (let r = 0; r < n; r++) vectors[r * n + col] = V[r * n + sc];
  }
  return { values, vectors };
}

function solveLin6(AIn: Float64Array, bIn: Float64Array): Float64Array | null {
  const n = 6;
  const M = new Float64Array(n * 7);
  for (let r = 0; r < n; r++) {
    for (let c = 0; c < n; c++) M[r * 7 + c] = AIn[r * n + c];
    M[r * 7 + 6] = bIn[r];
  }
  for (let col = 0; col < n; col++) {
    let piv = col;
    let best = Math.abs(M[col * 7 + col]);
    for (let r = col + 1; r < n; r++) {
      const v = Math.abs(M[r * 7 + col]);
      if (v > best) { best = v; piv = r; }
    }
    if (best < 1e-13) return null;
    if (piv !== col) {
      for (let c = col; c <= 6; c++) {
        const tmp = M[col * 7 + c];
        M[col * 7 + c] = M[piv * 7 + c];
        M[piv * 7 + c] = tmp;
      }
    }
    const diag = M[col * 7 + col];
    for (let r = col + 1; r < n; r++) {
      const f = M[r * 7 + col] / diag;
      for (let c = col; c <= 6; c++) M[r * 7 + c] -= f * M[col * 7 + c];
    }
  }
  const x = new Float64Array(6);
  for (let r = 5; r >= 0; r--) {
    let s = M[r * 7 + 6];
    for (let c = r + 1; c < 6; c++) s -= M[r * 7 + c] * x[c];
    x[r] = s / M[r * 7 + r];
  }
  return x;
}

function computeHomographyNorm(src: Point2DLike[], dst: Point2DLike[]): number[] | null {
  const k = src.length;
  if (k < 4 || k !== dst.length) return null;
  let msx = 0, msy = 0, mdx = 0, mdy = 0;
  for (let i = 0; i < k; i++) {
    msx += src[i].x; msy += src[i].y;
    mdx += dst[i].x; mdy += dst[i].y;
  }
  msx /= k; msy /= k; mdx /= k; mdy /= k;
  let ds = 0, dd = 0;
  for (let i = 0; i < k; i++) {
    ds += Math.hypot(src[i].x - msx, src[i].y - msy);
    dd += Math.hypot(dst[i].x - mdx, dst[i].y - mdy);
  }
  if (ds < 1e-9 || dd < 1e-9) return null;
  const ss = (Math.SQRT2 * k) / ds;
  const sd = (Math.SQRT2 * k) / dd;
  const M = new Float64Array(81);
  const r1 = new Float64Array(9);
  const r2 = new Float64Array(9);
  for (let i = 0; i < k; i++) {
    const x = (src[i].x - msx) * ss;
    const y = (src[i].y - msy) * ss;
    const u = (dst[i].x - mdx) * sd;
    const v = (dst[i].y - mdy) * sd;
    r1[0] = -x; r1[1] = -y; r1[2] = -1; r1[3] = 0; r1[4] = 0; r1[5] = 0; r1[6] = u * x; r1[7] = u * y; r1[8] = u;
    r2[0] = 0; r2[1] = 0; r2[2] = 0; r2[3] = -x; r2[4] = -y; r2[5] = -1; r2[6] = v * x; r2[7] = v * y; r2[8] = v;
    for (let r = 0; r < 9; r++) {
      for (let c = r; c < 9; c++) M[r * 9 + c] += r1[r] * r1[c] + r2[r] * r2[c];
    }
  }
  for (let r = 0; r < 9; r++) {
    for (let c = 0; c < r; c++) M[r * 9 + c] = M[c * 9 + r];
  }
  const eig = jacobiSym(M, 9);
  const h = new Float64Array(9);
  for (let r = 0; r < 9; r++) h[r] = eig.vectors[r * 9 + 0];
  const iSd = 1 / sd;
  const T = [
    iSd * h[0] + mdx * h[6], iSd * h[1] + mdx * h[7], iSd * h[2] + mdx * h[8],
    iSd * h[3] + mdy * h[6], iSd * h[4] + mdy * h[7], iSd * h[5] + mdy * h[8],
    h[6], h[7], h[8],
  ];
  const tx = -ss * msx, ty = -ss * msy;
  return [
    T[0] * ss, T[1] * ss, T[0] * tx + T[1] * ty + T[2],
    T[3] * ss, T[4] * ss, T[3] * tx + T[4] * ty + T[5],
    T[6] * ss, T[7] * ss, T[6] * tx + T[7] * ty + T[8],
  ];
}

function norm3(v: readonly [number, number, number]): Vec3Tuple {
  const l = Math.hypot(v[0], v[1], v[2]) || 1;
  return [v[0] / l, v[1] / l, v[2] / l];
}

function cross3(a: readonly [number, number, number], b: readonly [number, number, number]): Vec3Tuple {
  return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
}

function rodriguesToMat3(rx: number, ry: number, rz: number): number[] {
  const theta = Math.hypot(rx, ry, rz);
  if (theta < 1e-10) return [1, -rz, ry, rz, 1, -rx, -ry, rx, 1];
  const kx = rx / theta, ky = ry / theta, kz = rz / theta;
  const c = Math.cos(theta), s = Math.sin(theta), v = 1 - c;
  return [
    c + kx * kx * v, kx * ky * v - kz * s, kx * kz * v + ky * s,
    ky * kx * v + kz * s, c + ky * ky * v, ky * kz * v - kx * s,
    kz * kx * v - ky * s, kz * ky * v + kx * s, c + kz * kz * v,
  ];
}

function mat3ToRodrigues(R: readonly number[]): Vec3Tuple {
  const trace = R[0] + R[4] + R[8];
  const cosTheta = Math.max(-1, Math.min(1, (trace - 1) * 0.5));
  const theta = Math.acos(cosTheta);
  if (theta < 1e-8) return [0.5 * (R[7] - R[5]), 0.5 * (R[2] - R[6]), 0.5 * (R[3] - R[1])];
  if (Math.PI - theta < 1e-5) {
    let ax = Math.sqrt(Math.max(0, (R[0] + 1) * 0.5));
    let ay = Math.sqrt(Math.max(0, (R[4] + 1) * 0.5));
    let az = Math.sqrt(Math.max(0, (R[8] + 1) * 0.5));
    if (ax >= ay && ax >= az) { ay = (R[1] + R[3]) / (4 * ax); az = (R[2] + R[6]) / (4 * ax); }
    else if (ay >= ax && ay >= az) { ax = (R[1] + R[3]) / (4 * ay); az = (R[5] + R[7]) / (4 * ay); }
    else { ax = (R[2] + R[6]) / (4 * az); ay = (R[5] + R[7]) / (4 * az); }
    const l = Math.hypot(ax, ay, az) || 1;
    return [(ax / l) * theta, (ay / l) * theta, (az / l) * theta];
  }
  const s = theta / (2 * Math.sin(theta));
  return [(R[7] - R[5]) * s, (R[2] - R[6]) * s, (R[3] - R[1]) * s];
}

function mat3ToQuat(R: readonly number[]): QuatTuple {
  const m = new THREE.Matrix4().set(
    R[0], R[1], R[2], 0,
    R[3], R[4], R[5], 0,
    R[6], R[7], R[8], 0,
    0, 0, 0, 1,
  );
  const q = new THREE.Quaternion().setFromRotationMatrix(m).normalize();
  return [q.x, q.y, q.z, q.w];
}

function quatAngleDeg(a: QuatTuple, b: QuatTuple): number {
  const dot = Math.abs(a[0] * b[0] + a[1] * b[1] + a[2] * b[2] + a[3] * b[3]);
  return (2 * Math.acos(Math.min(1, dot)) * 180) / Math.PI;
}

function refinePose6DoF(
  modelPts: readonly Point2DLike[],
  obsPixels: readonly Point2DLike[],
  intr: CameraIntrinsics,
  initR: readonly number[],
  initT: Vec3Tuple,
  maxIters = 20,
): { R: number[]; t: Vec3Tuple; rmsPx: number } {
  const rod = mat3ToRodrigues(initR);
  const x = Float64Array.from([rod[0], rod[1], rod[2], initT[0], initT[1], initT[2]]);
  const n = modelPts.length;
  const r0 = new Float64Array(2 * n);
  const rTmp = new Float64Array(2 * n);

  const evalRes = (state: Float64Array, out: Float64Array): number => {
    const R = rodriguesToMat3(state[0], state[1], state[2]);
    let sq = 0;
    for (let i = 0; i < n; i++) {
      const X = modelPts[i].x, Y = modelPts[i].y;
      const xc = R[0] * X + R[1] * Y + state[3];
      const yc = R[3] * X + R[4] * Y + state[4];
      const zc = R[6] * X + R[7] * Y + state[5];
      const p = projectWithIntrinsics([xc, yc, zc], intr);
      const rx = p ? p.x - obsPixels[i].x : 1e3;
      const ry = p ? p.y - obsPixels[i].y : 1e3;
      out[2 * i] = rx;
      out[2 * i + 1] = ry;
      sq += rx * rx + ry * ry;
    }
    return sq;
  };

  let errSq = evalRes(x, r0);
  let lambda = 1e-3;
  const eps = 1e-5;

  for (let it = 0; it < maxIters; it++) {
    const J = new Float64Array(2 * n * 6);
    const xPert = Float64Array.from(x);
    for (let p = 0; p < 6; p++) {
      xPert[p] = x[p] + eps;
      evalRes(xPert, rTmp);
      xPert[p] = x[p];
      for (let i = 0; i < 2 * n; i++) J[i * 6 + p] = (rTmp[i] - r0[i]) / eps;
    }
    const H = new Float64Array(36);
    const g = new Float64Array(6);
    for (let i = 0; i < 2 * n; i++) {
      for (let a = 0; a < 6; a++) {
        const ja = J[i * 6 + a];
        g[a] += ja * r0[i];
        for (let b = a; b < 6; b++) H[a * 6 + b] += ja * J[i * 6 + b];
      }
    }
    for (let a = 0; a < 6; a++) {
      for (let b = 0; b < a; b++) H[a * 6 + b] = H[b * 6 + a];
      H[a * 6 + a] += lambda * Math.max(H[a * 6 + a], 1e-5);
    }
    const delta = solveLin6(H, g.map((v) => -v));
    if (!delta) {
      lambda *= 10;
      continue;
    }
    const next = Float64Array.from(x);
    let stepSq = 0;
    for (let p = 0; p < 6; p++) {
      next[p] += delta[p];
      stepSq += delta[p] * delta[p];
    }
    if (next[5] < 0.02) next[5] = 0.02;
    const nextSq = evalRes(next, rTmp);
    if (nextSq < errSq) {
      x.set(next);
      r0.set(rTmp);
      const rel = Math.abs(errSq - nextSq) / Math.max(1e-12, errSq);
      errSq = nextSq;
      lambda = Math.max(1e-7, lambda * 0.3);
      if (rel < 1e-9 || stepSq < 1e-13) break;
    } else {
      lambda = Math.min(1e6, lambda * 5);
    }
  }

  return {
    R: rodriguesToMat3(x[0], x[1], x[2]),
    t: [x[3], x[4], x[5]],
    rmsPx: Math.sqrt(errSq / n),
  };
}

function buildBranchSummary(
  branchId: 'A' | 'B',
  R: number[],
  t: Vec3Tuple,
  rmsPx: number,
  prevPose: PlanarPnPBranch | null | undefined,
  imuPrior: MarkerImuPrior | null | undefined,
  weightTemporal: number,
  weightImu: number,
): PlanarPnPBranch {
  const r1: Vec3Tuple = [R[0], R[3], R[6]];
  const r2: Vec3Tuple = [R[1], R[4], R[7]];
  const r3: Vec3Tuple = [R[2], R[5], R[8]];

  const rotRel = [
     r1[0],  r2[0],  r3[0],
    -r1[1], -r2[1], -r3[1],
    -r1[2], -r2[2], -r3[2],
  ];
  const RAD2DEG = 180 / Math.PI;
  const sinX = Math.max(-0.999, Math.min(0.999, -rotRel[5]));
  const tilt = Math.asin(sinX) * RAD2DEG;
  const rotate = Math.atan2(rotRel[2], rotRel[8]) * RAD2DEG;
  const rock = Math.atan2(rotRel[3], rotRel[4]) * RAD2DEG;
  const qCamToMarker = mat3ToQuat(R);

  const tzPositive = Number.isFinite(t[2]) && t[2] > 0.03 && t[2] < 6.0;
  // Marker normal (+r3) must face toward camera (-v), i.e., r3 · v < 0
  const vHat = norm3(t);
  const facingDot = -(r3[0] * vHat[0] + r3[1] * vHat[1] + r3[2] * vHat[2]);
  const facingOk = facingDot > 0.05;

  let temporalScore = 0;
  if (prevPose) {
    const angDeg = quatAngleDeg(qCamToMarker, prevPose.qCamToMarker);
    const posDiff = Math.hypot(
      t[0] - prevPose.posCamM[0],
      t[1] - prevPose.posCamM[1],
      t[2] - prevPose.posCamM[2],
    );
    temporalScore = Math.pow(angDeg / 18, 2) + Math.pow(posDiff / 0.08, 2);
  }

  let imuPriorScore = 0;
  if (imuPrior) {
    const sigmaDeg = Math.max(2, imuPrior.sigmaDeg ?? 12);
    if (imuPrior.qCamToMarkerPrior) {
      const angDeg = quatAngleDeg(qCamToMarker, imuPrior.qCamToMarkerPrior);
      imuPriorScore = Math.pow(angDeg / sigmaDeg, 2);
    } else if (imuPrior.gravityCam && imuPrior.gravityMarker) {
      const gCam = norm3(imuPrior.gravityCam);
      const gM = norm3(imuPrior.gravityMarker);
      const predGCam: Vec3Tuple = [
        R[0] * gM[0] + R[1] * gM[1] + R[2] * gM[2],
        R[3] * gM[0] + R[4] * gM[1] + R[5] * gM[2],
        R[6] * gM[0] + R[7] * gM[1] + R[8] * gM[2],
      ];
      const dot = Math.max(-1, Math.min(1, predGCam[0] * gCam[0] + predGCam[1] * gCam[1] + predGCam[2] * gCam[2]));
      const angDeg = (Math.acos(dot) * 180) / Math.PI;
      imuPriorScore = Math.pow(angDeg / sigmaDeg, 2);
    }
  }

  const reprojTerm = Math.pow(rmsPx / 0.75, 2);
  const invalidPenalty = tzPositive && facingOk ? 0 : 1e6;
  const totalCost =
    invalidPenalty +
    reprojTerm +
    weightTemporal * temporalScore +
    weightImu * imuPriorScore;

  return {
    branchId,
    posCamM: t,
    rotCamToMarker: R,
    qCamToMarker,
    rotRel,
    euler: { rotate, tilt, rock },
    T_camera_marker: {
      fromFrame: 'MARKER_LOCAL',
      toFrame: 'WEBCAM_CAM',
      translationM: t,
      rotationQuat: qCamToMarker,
      determinantSign: 1,
    },
    reprojectionRmsPx: rmsPx,
    tzPositive,
    temporalScore,
    imuPriorScore,
    totalCost,
  };
}

function estimateImageQualityForMarkers(
  markers: readonly MarkerDetectionInput[],
  imageData: { width: number; height: number; data: Uint8ClampedArray | Uint8Array } | null | undefined,
): { glareScore: number; blurScore: number } {
  if (!imageData || markers.length === 0) {
    return { glareScore: 0, blurScore: 0 };
  }
  const { width: w, height: h, data } = imageData;
  let totalSampled = 0;
  let saturatedCount = 0;
  let gradSum = 0;
  let gradCount = 0;

  for (const m of markers) {
    let minX = w, maxX = 0, minY = h, maxY = 0;
    for (const c of m.corners) {
      if (c.x < minX) minX = c.x;
      if (c.x > maxX) maxX = c.x;
      if (c.y < minY) minY = c.y;
      if (c.y > maxY) maxY = c.y;
    }
    const x0 = Math.max(1, Math.floor(minX));
    const x1 = Math.min(w - 2, Math.ceil(maxX));
    const y0 = Math.max(1, Math.floor(minY));
    const y1 = Math.min(h - 2, Math.ceil(maxY));
    const step = Math.max(1, Math.floor(Math.min(x1 - x0, y1 - y0) / 14));

    for (let y = y0; y <= y1; y += step) {
      for (let x = x0; x <= x1; x += step) {
        const i = (y * w + x) * 4;
        const luma = (77 * data[i] + 150 * data[i + 1] + 29 * data[i + 2]) >> 8;
        totalSampled++;
        if (luma >= 246) saturatedCount++;

        const ir = (y * w + (x + 1)) * 4;
        const id = ((y + 1) * w + x) * 4;
        const lr = (77 * data[ir] + 150 * data[ir + 1] + 29 * data[ir + 2]) >> 8;
        const ld = (77 * data[id] + 150 * data[id + 1] + 29 * data[id + 2]) >> 8;
        gradSum += Math.abs(lr - luma) + Math.abs(ld - luma);
        gradCount++;
      }
    }
  }

  const glareScore = totalSampled > 0 ? Math.min(1, (saturatedCount / totalSampled) * 2.2) : 0;
  const meanGrad = gradCount > 0 ? gradSum / gradCount : 40;
  // Crisp binary marker interior averages strong local gradients (> 28 luma/px); blurred frames drop < 15
  const blurScore = Math.max(0, Math.min(1, 1 - meanGrad / 32));
  return { glareScore, blurScore };
}

/* ------------------------------------------------------------------ Core Dual-Branch Solver */

export function estimateMarkerPoseWithAmbiguity(
  markers: readonly MarkerDetectionInput[],
  options: MarkerPoseOptions,
): MarkerPoseEstimateResult | null {
  if (!markers.length) return null;

  const { intrinsics, physicalCalibration } = options;
  const sizeM = physicalCalibration.markerSizeM;
  const baselineM = physicalCalibration.markerSpacingM;
  if (!(sizeM > 0)) return null;

  const halfS = sizeM * 0.5;
  const halfB = baselineM * 0.5;

  const srcModel: Point2DLike[] = [];
  const obsPixels: Point2DLike[] = [];
  const dstNorm: Point2DLike[] = [];

  for (const m of markers) {
    const customCenter = physicalCalibration.markerCentersM?.[m.id];
    const cxModel = customCenter ? customCenter[0] : 0;
    const cyModel = customCenter
      ? customCenter[1]
      : (physicalCalibration.layoutKind === 'single_marker' ? 0 : (m.id === 0 ? halfB : -halfB));

    const modelCorners: [Point2DLike, Point2DLike, Point2DLike, Point2DLike] = [
      { x: cxModel - halfS, y: cyModel + halfS }, // TL
      { x: cxModel + halfS, y: cyModel + halfS }, // TR
      { x: cxModel + halfS, y: cyModel - halfS }, // BR
      { x: cxModel - halfS, y: cyModel - halfS }, // BL
    ];
    for (let i = 0; i < 4; i++) {
      srcModel.push(modelCorners[i]);
      obsPixels.push(m.corners[i]);
      dstNorm.push(undistortToNorm(m.corners[i], intrinsics));
    }
  }

  const H = computeHomographyNorm(srcModel, dstNorm);
  if (!H) return null;

  const sign = H[8] < 0 ? -1 : 1;
  const h1: Vec3Tuple = [sign * H[0], sign * H[3], sign * H[6]];
  const h2: Vec3Tuple = [sign * H[1], sign * H[4], sign * H[7]];
  const h3: Vec3Tuple = [sign * H[2], sign * H[5], sign * H[8]];
  const n1 = Math.hypot(h1[0], h1[1], h1[2]);
  const n2 = Math.hypot(h2[0], h2[1], h2[2]);
  if (n1 < 1e-8 || n2 < 1e-8) return null;
  const lambda = 2 / (n1 + n2);
  const tInit: Vec3Tuple = [h3[0] * lambda, h3[1] * lambda, Math.max(0.04, h3[2] * lambda)];

  const a: Vec3Tuple = [h1[0] / n1, h1[1] / n1, h1[2] / n1];
  const b: Vec3Tuple = [h2[0] / n2, h2[1] / n2, h2[2] / n2];
  const u = norm3([a[0] + b[0], a[1] + b[1], a[2] + b[2]]);
  const v = norm3([a[0] - b[0], a[1] - b[1], a[2] - b[2]]);
  const r1A: Vec3Tuple = [(u[0] + v[0]) * Math.SQRT1_2, (u[1] + v[1]) * Math.SQRT1_2, (u[2] + v[2]) * Math.SQRT1_2];
  const r2A: Vec3Tuple = [(u[0] - v[0]) * Math.SQRT1_2, (u[1] - v[1]) * Math.SQRT1_2, (u[2] - v[2]) * Math.SQRT1_2];
  const r3A = norm3(cross3(r1A, r2A));
  const R_A_init = [
    r1A[0], r2A[0], r3A[0],
    r1A[1], r2A[1], r3A[1],
    r1A[2], r2A[2], r3A[2],
  ];

  // Exact weak-perspective alternate branch via reflection across viewing ray vHat:
  // R_B_init = (I - 2 vHat vHat^T) * R_A_init * diag(1, 1, -1)  (det = +1)
  const vHat = norm3(tInit);
  const reflectVec = (vec: Vec3Tuple): Vec3Tuple => {
    const d = vec[0] * vHat[0] + vec[1] * vHat[1] + vec[2] * vHat[2];
    return [vec[0] - 2 * d * vHat[0], vec[1] - 2 * d * vHat[1], vec[2] - 2 * d * vHat[2]];
  };
  const r1B = reflectVec(r1A);
  const r2B = reflectVec(r2A);
  const negR3B = reflectVec(r3A);
  const r3B: Vec3Tuple = [-negR3B[0], -negR3B[1], -negR3B[2]];
  const R_B_init = [
    r1B[0], r2B[0], r3B[0],
    r1B[1], r2B[1], r3B[1],
    r1B[2], r2B[2], r3B[2],
  ];

  const refA = refinePose6DoF(srcModel, obsPixels, intrinsics, R_A_init, tInit, 20);
  const refB = refinePose6DoF(srcModel, obsPixels, intrinsics, R_B_init, tInit, 20);

  const wTemp = options.weightTemporal ?? 0.65;
  const wImu = options.weightImu ?? 0.85;
  const branchA = buildBranchSummary('A', refA.R, refA.t, refA.rmsPx, options.previousPose, options.imuPrior, wTemp, wImu);
  const branchB = buildBranchSummary('B', refB.R, refB.t, refB.rmsPx, options.previousPose, options.imuPrior, wTemp, wImu);

  const selected = branchA.totalCost <= branchB.totalCost ? branchA : branchB;
  const other = selected === branchA ? branchB : branchA;
  const ambiguityRatio = other.reprojectionRmsPx / Math.max(1e-6, selected.reprojectionRmsPx);

  const expectedCount =
    options.expectedMarkerCount ?? (physicalCalibration.layoutKind === 'single_marker' ? 1 : 2);
  const maxHamming = markers.reduce((mx, m) => Math.max(mx, m.hamming ?? 0), 0);
  const occlusionFraction = Math.max(
    0,
    Math.min(1, (expectedCount - markers.length) / Math.max(1, expectedCount) + maxHamming * 0.08),
  );
  const partialOcclusion = markers.length < expectedCount || maxHamming > 0;

  const { glareScore, blurScore } = estimateImageQualityForMarkers(markers, options.imageData);

  const selR3: Vec3Tuple = [
    selected.rotCamToMarker[2],
    selected.rotCamToMarker[5],
    selected.rotCamToMarker[8],
  ];
  const selV = norm3(selected.posCamM);
  const cosInc = Math.max(-1, Math.min(1, -(selR3[0] * selV[0] + selR3[1] * selV[1] + selR3[2] * selV[2])));
  const obliqueIncidenceDeg = (Math.acos(cosInc) * 180) / Math.PI;

  const reprojPenalty = Math.min(0.6, selected.reprojectionRmsPx * 0.08);
  const obliquePenalty = obliqueIncidenceDeg > 45 ? Math.min(0.45, ((obliqueIncidenceDeg - 45) / 45) * 0.45) : 0;
  const overallQuality = Math.max(
    0.05,
    Math.min(
      1,
      1.0 - reprojPenalty - occlusionFraction * 0.35 - glareScore * 0.25 - blurScore * 0.25 - obliquePenalty,
    ),
  );

  return {
    selected,
    branches: [branchA, branchB],
    ambiguityRatio,
    quality: {
      markersDetectedCount: markers.length,
      expectedMarkerCount: expectedCount,
      partialOcclusion,
      occlusionFraction,
      glareScore,
      blurScore,
      obliqueIncidenceDeg,
      reprojectionRmsPx: selected.reprojectionRmsPx,
      overallQuality,
    },
    usingCalibratedIntrinsics: intrinsics.calibrated,
    usingCalibratedGeometry: physicalCalibration.calibrated,
    intrinsicsSource: intrinsics.source,
    markerSizeM: sizeM,
    markerSpacingM: baselineM,
  };
}

/* ------------------------------------------------------------------ Stateful MarkerTracker Class */

export class MarkerTracker {
  private intrinsics: CameraIntrinsics;
  private physicalCalibration: MarkerPhysicalCalibration;
  private previousBranch: PlanarPnPBranch | null = null;
  private sessionId: string;
  private sequence = 0;

  constructor(
    intrinsics: CameraIntrinsics,
    physicalCalibration: MarkerPhysicalCalibration,
    sessionId = 'marker_session_1',
  ) {
    this.intrinsics = intrinsics;
    this.physicalCalibration = physicalCalibration;
    this.sessionId = sessionId;
  }

  setCameraIntrinsics(intrinsics: CameraIntrinsics): void {
    this.intrinsics = intrinsics;
    this.previousBranch = null;
  }

  getCameraIntrinsics(): CameraIntrinsics {
    return this.intrinsics;
  }

  setPhysicalCalibration(cal: MarkerPhysicalCalibration): void {
    this.physicalCalibration = cal;
    this.previousBranch = null;
  }

  getPhysicalCalibration(): MarkerPhysicalCalibration {
    return this.physicalCalibration;
  }

  reset(sessionId?: string): void {
    this.previousBranch = null;
    if (sessionId) this.sessionId = sessionId;
  }

  estimate(
    markers: readonly MarkerDetectionInput[],
    imuPrior?: MarkerImuPrior | null,
    imageData?: { width: number; height: number; data: Uint8ClampedArray | Uint8Array } | null,
  ): MarkerPoseEstimateResult | null {
    const res = estimateMarkerPoseWithAmbiguity(markers, {
      intrinsics: this.intrinsics,
      physicalCalibration: this.physicalCalibration,
      previousPose: this.previousBranch,
      imuPrior,
      imageData,
    });
    if (res) {
      this.previousBranch = res.selected;
    }
    return res;
  }

  toTrackingMeasurement(
    markers: readonly MarkerDetectionInput[],
    captureTimestampMs: number,
    receiveTimestampMs: number,
    imuPrior?: MarkerImuPrior | null,
    imageData?: { width: number; height: number; data: Uint8ClampedArray | Uint8Array } | null,
  ): { estimate: MarkerPoseEstimateResult; measurement: TrackingMeasurement } | null {
    const estimate = this.estimate(markers, imuPrior, imageData);
    if (!estimate) return null;

    const q = estimate.quality;
    const isDegraded =
      q.partialOcclusion ||
      q.obliqueIncidenceDeg > 60 ||
      q.reprojectionRmsPx > 2.5 ||
      q.glareScore > 0.5 ||
      q.blurScore > 0.5;

    const posScale = (1 + q.obliqueIncidenceDeg / 45 + q.reprojectionRmsPx) * (q.partialOcclusion ? 2.0 : 1.0);
    const posVar = Math.pow(0.004 * posScale, 2);
    const zVar = Math.pow(0.010 * posScale, 2);
    const rotVar = Math.pow(0.03 * posScale, 2);

    const measurement: TrackingMeasurement = {
      schemaVersion: '4.0.0',
      source: 'webcam_aruco',
      sessionId: this.sessionId,
      sequence: ++this.sequence,
      captureTimestampMs,
      receiveTimestampMs,
      clockOffsetMs: 0,
      frameId: 'WEBCAM_CAM',
      positionM: estimate.selected.posCamM,
      orientation: estimate.selected.qCamToMarker,
      axesObserved: { position: true, orientation: true, depth: false },
      covariance: [posVar, posVar, zVar, rotVar, rotVar, rotVar],
      quality: q.overallQuality,
      status: isDegraded ? 'degraded' : 'ok',
      calibrationRevision: this.physicalCalibration.calibrationRevision,
      provenance: 'measured',
    };

    return { estimate, measurement };
  }
}

export interface ObliqueMarkerTip3DResult {
  tipCamM: Vec3Tuple;
  tipPx: Point2DLike;
  frameId: 'WEBCAM_CAM';
  branchSelected: 'A' | 'B';
  branches: [PlanarPnPBranch, PlanarPnPBranch];
  obliqueIncidenceDeg: number;
  ambiguityRatio: number;
  reprojectionRmsPx: number;
  usedImuDisambiguation: boolean;
  confidence: number;
  /** 6-element diagonal covariance [varX, varY, varZ (m^2), varRx, varRy, varRz (rad^2)]. */
  covariance: [number, number, number, number, number, number];
  estimate: MarkerPoseEstimateResult;
}

function normalizeImuQuatInput(imuQuat?: QuatTuple | THREE.Quaternion | null): QuatTuple | null {
  if (!imuQuat) return null;
  let x: number, y: number, z: number, w: number;
  if (Array.isArray(imuQuat)) {
    [x, y, z, w] = imuQuat;
  } else {
    x = imuQuat.x;
    y = imuQuat.y;
    z = imuQuat.z;
    w = imuQuat.w;
  }
  if (!Number.isFinite(x) || !Number.isFinite(y) || !Number.isFinite(z) || !Number.isFinite(w)) {
    return null;
  }
  const n = Math.hypot(x, y, z, w);
  if (n < 1e-8) return null;
  return [x / n, y / n, z / n, w / n];
}

function computeBranchIncidenceDeg(branch: PlanarPnPBranch): number {
  const R = branch.rotCamToMarker;
  const r3: Vec3Tuple = [R[2], R[5], R[8]];
  const v = norm3(branch.posCamM);
  const cosInc = Math.max(-1, Math.min(1, -(r3[0] * v[0] + r3[1] * v[1] + r3[2] * v[2])));
  return (Math.acos(cosInc) * 180) / Math.PI;
}

/**
 * Estimate 3D contact tip position in `WEBCAM_CAM` and projected image pixel coordinates from
 * oblique (`45°-82°`) or frontal planar ArUco markers using IPPE-style dual-branch PnP.
 * Disambiguates the reflected-normal branch against `imuQuat` when oblique and inflates
 * position/depth/rotation covariance smoothly at grazing incidence.
 */
export function estimateObliqueMarkerTip3D(
  markers: readonly MarkerDetectionInput[],
  intrinsics: CameraIntrinsics,
  markerCalibration: MarkerPhysicalCalibration,
  imuQuat?: QuatTuple | THREE.Quaternion | null,
): ObliqueMarkerTip3DResult | null {
  if (!markers.length) return null;
  const imuQ = normalizeImuQuatInput(imuQuat);

  const estimate = estimateMarkerPoseWithAmbiguity(markers, {
    intrinsics,
    physicalCalibration: markerCalibration,
    imuPrior: imuQ ? { qCamToMarkerPrior: imuQ, sigmaDeg: 10 } : null,
    weightImu: imuQ ? 1.5 : 0,
  });
  if (!estimate) return null;

  let selected = estimate.selected;
  let usedImuDisambiguation = false;

  const [bA, bB] = estimate.branches;
  const incA = computeBranchIncidenceDeg(bA);
  const incB = computeBranchIncidenceDeg(bB);
  const maxIncDeg = Math.max(incA, incB);

  // Under oblique incidence (45-82 deg), planar PnP dual branches often have nearly equal
  // reprojection error; prefer the valid branch whose normal/orientation aligns best with IMU.
  if (imuQ && bA.totalCost < 1e5 && bB.totalCost < 1e5 && maxIncDeg >= 45 && maxIncDeg <= 85) {
    if (Math.abs(bA.reprojectionRmsPx - bB.reprojectionRmsPx) < 2.5) {
      const angA = quatAngleDeg(bA.qCamToMarker, imuQ);
      const angB = quatAngleDeg(bB.qCamToMarker, imuQ);
      selected = angA <= angB ? bA : bB;
      usedImuDisambiguation = true;
    }
  } else if (imuQ) {
    usedImuDisambiguation = true;
  }

  const sizeM = markerCalibration.markerSizeM;
  const spacingM = markerCalibration.markerSpacingM;
  const halfS = sizeM * 0.5;
  const halfB = spacingM * 0.5;

  // Bottom-edge contact datum matching the dual-marker card layout (0.18 * markerSizeM below bottom edge).
  let tipLocalM: Vec3Tuple;
  if (markerCalibration.layoutKind === 'single_marker') {
    tipLocalM = [0, -halfS - 0.18 * sizeM, 0];
  } else if (markerCalibration.markerCentersM?.[1]) {
    const c1 = markerCalibration.markerCentersM[1];
    tipLocalM = [c1[0], c1[1] - halfS - 0.18 * sizeM, c1[2] ?? 0];
  } else {
    tipLocalM = [0, -halfB - halfS - 0.18 * sizeM, 0];
  }

  const R = selected.rotCamToMarker;
  const t = selected.posCamM;
  const tipCamM: Vec3Tuple = [
    R[0] * tipLocalM[0] + R[1] * tipLocalM[1] + R[2] * tipLocalM[2] + t[0],
    R[3] * tipLocalM[0] + R[4] * tipLocalM[1] + R[5] * tipLocalM[2] + t[1],
    R[6] * tipLocalM[0] + R[7] * tipLocalM[1] + R[8] * tipLocalM[2] + t[2],
  ];
  const tipPx = projectWithIntrinsics(tipCamM, intrinsics);
  if (!tipPx || !Number.isFinite(tipPx.x) || !Number.isFinite(tipPx.y)) return null;

  const obliqueIncidenceDeg = computeBranchIncidenceDeg(selected);
  const clampedIncDeg = Math.max(0, Math.min(85, obliqueIncidenceDeg));
  const cosInc = Math.max(0.08, Math.cos((clampedIncDeg * Math.PI) / 180));
  const grazingRatio = clampedIncDeg > 45 ? Math.min(1.08, (clampedIncDeg - 45) / 37) : 0;

  const posScale =
    ((1 + grazingRatio * 2.5 + selected.reprojectionRmsPx * 0.5) *
      (estimate.quality.partialOcclusion ? 1.5 : 1.0)) /
    Math.max(0.25, Math.sqrt(cosInc));
  const xyVar = Math.pow(0.004 * posScale, 2);
  const zVar = Math.pow(0.010 * posScale * (1 + grazingRatio), 2);
  const rotVar = Math.pow(0.03 * posScale, 2);

  const other = selected === bA ? bB : bA;
  const ambiguityRatio = other.reprojectionRmsPx / Math.max(1e-6, selected.reprojectionRmsPx);
  const incPenalty = clampedIncDeg <= 45 ? 0 : Math.min(0.68, ((clampedIncDeg - 45) / 40) * 0.62);
  const rmsPenalty = Math.min(0.25, selected.reprojectionRmsPx * 0.06);
  const confidence = Math.max(0.10, Math.min(1.0, 1.0 - incPenalty - rmsPenalty));

  const adjustedEstimate: MarkerPoseEstimateResult =
    selected === estimate.selected
      ? estimate
      : {
          ...estimate,
          selected,
          ambiguityRatio,
          quality: {
            ...estimate.quality,
            obliqueIncidenceDeg,
            reprojectionRmsPx: selected.reprojectionRmsPx,
          },
        };

  return {
    tipCamM,
    tipPx,
    frameId: 'WEBCAM_CAM',
    branchSelected: selected.branchId,
    branches: estimate.branches,
    obliqueIncidenceDeg,
    ambiguityRatio,
    reprojectionRmsPx: selected.reprojectionRmsPx,
    usedImuDisambiguation,
    confidence,
    covariance: [xyVar, xyVar, zVar, rotVar, rotVar, rotVar],
    estimate: adjustedEstimate,
  };
}

/* ------------------------------------------------------------------ Printable Rigid Multi-Marker Accessory SVG */

/**
 * Generate a printable, dimension-locked rigid multi-marker accessory SVG in real millimetres
 * with an explicit 100.0 mm verification scale bar and contact-edge datum reference.
 */
export function generateMultiMarkerAccessorySVG(options: MultiMarkerAccessorySvgOptions = {}): string {
  const markerSizeMm = options.markerSizeMm ?? 35;
  const markerSpacingMm = options.markerSpacingMm ?? 60;
  const tipOffsetMm = options.tipOffsetMm ?? 22;
  const quietZoneMm = options.quietZoneMm ?? 8;
  const markerIds: readonly MarkerIdLike[] = options.markerIds?.length ? options.markerIds : [0, 1];
  const lightHex = options.lightHex ?? '#d4dae0';
  const title = options.title ?? 'SonoBody v4.0 Rigid Multi-Marker Probe Accessory';

  const count = markerIds.length;
  const stackSpanMm = (count - 1) * markerSpacingMm + markerSizeMm;
  const cardWidthMm = Math.max(120, markerSizeMm + quietZoneMm * 2 + 24);
  const topMarginMm = 18;
  const datumHeightMm = 14;
  const totalHeightMm = topMarginMm + quietZoneMm + stackSpanMm + tipOffsetMm + datumHeightMm + 28;
  const cardCenterX = cardWidthMm * 0.5;
  const topMarkerCenterY = topMarginMm + quietZoneMm + markerSizeMm * 0.5;
  const bottomMarkerCenterY = topMarkerCenterY + (count - 1) * markerSpacingMm;
  const contactDatumY = bottomMarkerCenterY + markerSizeMm * 0.5 + tipOffsetMm;

  const parts: string[] = [];
  parts.push(`<rect x="0" y="0" width="${cardWidthMm}" height="${totalHeightMm}" fill="#ffffff" stroke="#1e293b" stroke-width="0.4"/>`);
  parts.push(`<text x="${cardCenterX}" y="9" text-anchor="middle" font-family="Inter, Arial, sans-serif" font-size="3.6" font-weight="700" fill="#0f172a">${title}</text>`);
  parts.push(`<text x="${cardCenterX}" y="13.5" text-anchor="middle" font-family="monospace" font-size="2.7" fill="#334155">size=${markerSizeMm.toFixed(1)}mm | spacing=${markerSpacingMm.toFixed(1)}mm | datum_offset=${tipOffsetMm.toFixed(1)}mm</text>`);

  // Rigid backing plate around markers
  const plateW = markerSizeMm + quietZoneMm * 2;
  const plateX = cardCenterX - plateW * 0.5;
  const plateY = topMarginMm;
  const plateH = quietZoneMm * 2 + stackSpanMm;
  parts.push(`<rect x="${plateX}" y="${plateY}" width="${plateW}" height="${plateH}" rx="2" fill="${lightHex}" stroke="#0f172a" stroke-width="0.5"/>`);

  const cellMm = markerSizeMm / 6;
  markerIds.forEach((id, idx) => {
    const cy = topMarkerCenterY + idx * markerSpacingMm;
    const x0 = cardCenterX - markerSizeMm * 0.5;
    const y0 = cy - markerSizeMm * 0.5;
    parts.push(`<rect x="${x0.toFixed(3)}" y="${y0.toFixed(3)}" width="${markerSizeMm.toFixed(3)}" height="${markerSizeMm.toFixed(3)}" fill="#000000"/>`);
    const pat = LOCAL_PATTERNS[id];
    for (let r = 0; r < 4; r++) {
      for (let c = 0; c < 4; c++) {
        if (pat[r * 4 + c] === 0) {
          parts.push(
            `<rect x="${(x0 + (c + 1) * cellMm).toFixed(3)}" y="${(y0 + (r + 1) * cellMm).toFixed(3)}" width="${cellMm.toFixed(3)}" height="${cellMm.toFixed(3)}" fill="${lightHex}"/>`,
          );
        }
      }
    }
    parts.push(`<text x="${(x0 - 2.5).toFixed(2)}" y="${(cy + 1).toFixed(2)}" text-anchor="end" font-family="monospace" font-size="2.6" fill="#0f172a">ID${id}</text>`);
  });

  // Dimension callout for spacing
  if (count >= 2) {
    const dimX = plateX + plateW + 5;
    parts.push(`<line x1="${dimX}" y1="${topMarkerCenterY}" x2="${dimX}" y2="${bottomMarkerCenterY}" stroke="#0284c7" stroke-width="0.4"/>`);
    parts.push(`<line x1="${dimX - 2}" y1="${topMarkerCenterY}" x2="${dimX + 2}" y2="${topMarkerCenterY}" stroke="#0284c7" stroke-width="0.4"/>`);
    parts.push(`<line x1="${dimX - 2}" y1="${bottomMarkerCenterY}" x2="${dimX + 2}" y2="${bottomMarkerCenterY}" stroke="#0284c7" stroke-width="0.4"/>`);
    parts.push(`<text x="${dimX + 1.5}" y="${((topMarkerCenterY + bottomMarkerCenterY) * 0.5).toFixed(2)}" font-family="monospace" font-size="2.5" fill="#0284c7">${markerSpacingMm.toFixed(1)}mm</text>`);
  }

  // Contact-edge datum reference line
  parts.push(`<line x1="8" y1="${contactDatumY.toFixed(2)}" x2="${(cardWidthMm - 8).toFixed(2)}" y2="${contactDatumY.toFixed(2)}" stroke="#dc2626" stroke-width="0.6" stroke-dasharray="2.5,1.5"/>`);
  parts.push(`<circle cx="${cardCenterX.toFixed(2)}" cy="${contactDatumY.toFixed(2)}" r="1.8" fill="none" stroke="#dc2626" stroke-width="0.5"/>`);
  parts.push(`<text x="${cardCenterX.toFixed(2)}" y="${(contactDatumY + 4.2).toFixed(2)}" text-anchor="middle" font-family="monospace" font-size="2.7" font-weight="700" fill="#dc2626">CONTACT-EDGE DATUM (PROBE FACE Z=0, +${tipOffsetMm.toFixed(1)} mm)</text>`);

  // Explicit 100.0 mm verification scale bar
  const barY = totalHeightMm - 14;
  const barX0 = cardCenterX - 50; // exact 100 mm centered
  parts.push(`<line x1="${barX0.toFixed(2)}" y1="${barY.toFixed(2)}" x2="${(barX0 + 100).toFixed(2)}" y2="${barY.toFixed(2)}" stroke="#0f172a" stroke-width="0.7"/>`);
  for (let mm = 0; mm <= 100; mm += 10) {
    const tickH = mm % 50 === 0 ? 3.5 : 2.0;
    parts.push(`<line x1="${(barX0 + mm).toFixed(2)}" y1="${(barY - tickH).toFixed(2)}" x2="${(barX0 + mm).toFixed(2)}" y2="${(barY + 0.5).toFixed(2)}" stroke="#0f172a" stroke-width="0.45"/>`);
  }
  parts.push(`<text x="${cardCenterX.toFixed(2)}" y="${(barY + 4.8).toFixed(2)}" text-anchor="middle" font-family="monospace" font-size="2.8" font-weight="700" fill="#0f172a">100.0 mm VERIFICATION SCALE BAR (PRINT AT 100% SCALE)</text>`);

  return `<svg xmlns="http://www.w3.org/2000/svg" width="${cardWidthMm}mm" height="${totalHeightMm}mm" viewBox="0 0 ${cardWidthMm} ${totalHeightMm}" shape-rendering="crispEdges">${parts.join('')}</svg>`;
}
