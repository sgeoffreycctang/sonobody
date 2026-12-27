import type { Vec3Tuple } from '../core/coordinateFrames';

/**
 * D1 Camera Intrinsics & Lens Distortion Calibration.
 *
 * Implements:
 * - Brown-Conrady projection (`projectPoint`) and iterative inversion (`undistortPoint`)
 * - Multi-view planar homography intrinsics fitting (`fitPlanarCameraIntrinsics`: Zhang DLT + Schur-complement LM)
 * - Held-out view reprojection RMS evaluation (`evaluateCameraIntrinsics`)
 * - Native vs crop/resize/zoom/rotation/mirror transforms & invalidation helpers
 */

export type CameraIntrinsicsSource =
  | 'planar_calibration'
  | 'default_uncalibrated'
  | 'imported'
  | 'crop_adjusted';

export interface CameraIntrinsics {
  cameraKey: string;
  widthPx: number;
  heightPx: number;
  fx: number;
  fy: number;
  cx: number;
  cy: number;
  k1: number;
  k2: number;
  p1: number;
  p2: number;
  k3: number;
  reprojectionRmsPx: number;
  calibrated: boolean;
  source: CameraIntrinsicsSource;
  calibrationRevision?: number;
  calibratedAtMs?: number;
  mirroredX?: boolean;
  rotationDeg?: 0 | 90 | 180 | 270;
  zoomFactor?: number;
}

export interface Point2DLike {
  x: number;
  y: number;
}

export interface PlanarCalibrationView {
  viewId?: string;
  /** Coplanar Z = 0 target points in metres. */
  objectPointsM: ReadonlyArray<Point2DLike>;
  /** Observed pixel coordinates in the native camera image. */
  imagePointsPx: ReadonlyArray<Point2DLike>;
}

export interface PlanarCalibrationOptions {
  cameraKey: string;
  widthPx: number;
  heightPx: number;
  fitDistortion?: boolean;
  maxLmIters?: number;
  calibrationRevision?: number;
  calibratedAtMs?: number;
  heldOutViews?: ReadonlyArray<PlanarCalibrationView>;
}

export interface PlanarCalibrationResult {
  intrinsics: CameraIntrinsics;
  perViewRmsPx: number[];
  overallRmsPx: number;
  heldOutRmsPx: number | null;
  heldOutPerViewRmsPx: number[];
  viewCount: number;
  conditioningOk: boolean;
  reason?: string;
}

export interface CameraFrameDescriptor {
  cameraKey: string;
  widthPx: number;
  heightPx: number;
  mirroredX?: boolean;
  rotationDeg?: number;
  zoomFactor?: number;
}

export interface CropResizeTransformParams {
  cropX?: number;
  cropY?: number;
  cropW?: number;
  cropH?: number;
  outputW: number;
  outputH: number;
  zoomFactor?: number;
  rotationDeg?: 0 | 90 | 180 | 270;
  mirroredX?: boolean;
}

/* ------------------------------------------------------------------ Default / Factory */

export function createDefaultUncalibratedIntrinsics(
  cameraKey: string,
  widthPx: number,
  heightPx: number,
): CameraIntrinsics {
  const f = 0.92 * widthPx;
  return {
    cameraKey,
    widthPx,
    heightPx,
    fx: f,
    fy: f,
    cx: widthPx * 0.5,
    cy: heightPx * 0.5,
    k1: 0,
    k2: 0,
    p1: 0,
    p2: 0,
    k3: 0,
    reprojectionRmsPx: Number.POSITIVE_INFINITY,
    calibrated: false,
    source: 'default_uncalibrated',
    calibrationRevision: 0,
    calibratedAtMs: 0,
    mirroredX: false,
    rotationDeg: 0,
    zoomFactor: 1,
  };
}

/* ------------------------------------------------------------------ Projection & Distortion */

/** Project a 3D point in camera space (+X right, +Y down, +Z forward) into distorted pixel coordinates. */
export function projectPoint(
  pointCamM: Vec3Tuple | readonly [number, number, number],
  intrinsics: CameraIntrinsics,
): Point2DLike | null {
  const z = pointCamM[2];
  if (!Number.isFinite(z) || z <= 1e-6) return null;
  const xn = pointCamM[0] / z;
  const yn = pointCamM[1] / z;
  const r2 = xn * xn + yn * yn;
  const r4 = r2 * r2;
  const r6 = r4 * r2;
  const radial = 1 + intrinsics.k1 * r2 + intrinsics.k2 * r4 + intrinsics.k3 * r6;
  const xy2 = 2 * xn * yn;
  const xd = xn * radial + intrinsics.p1 * xy2 + intrinsics.p2 * (r2 + 2 * xn * xn);
  const yd = yn * radial + intrinsics.p1 * (r2 + 2 * yn * yn) + intrinsics.p2 * xy2;
  return {
    x: intrinsics.fx * xd + intrinsics.cx,
    y: intrinsics.fy * yd + intrinsics.cy,
  };
}

/** Invert Brown-Conrady distortion from normalized distorted coords (xd, yd) to normalized pinhole coords (xn, yn). */
export function undistortNormalizedPoint(
  xd: number,
  yd: number,
  intrinsics: CameraIntrinsics,
  maxIters = 12,
): Point2DLike {
  const { k1, k2, p1, p2, k3 } = intrinsics;
  if (k1 === 0 && k2 === 0 && p1 === 0 && p2 === 0 && k3 === 0) {
    return { x: xd, y: yd };
  }
  let x = xd;
  let y = yd;
  for (let iter = 0; iter < maxIters; iter++) {
    const r2 = x * x + y * y;
    const r4 = r2 * r2;
    const r6 = r4 * r2;
    const radial = 1 + k1 * r2 + k2 * r4 + k3 * r6;
    const xy2 = 2 * x * y;
    const fx = x * radial + p1 * xy2 + p2 * (r2 + 2 * x * x) - xd;
    const fy = y * radial + p1 * (r2 + 2 * y * y) + p2 * xy2 - yd;
    if (fx * fx + fy * fy < 1e-20) break;

    const dRadDr2 = k1 + 2 * k2 * r2 + 3 * k3 * r4;
    const j00 = radial + 2 * x * x * dRadDr2 + 2 * p1 * y + 6 * p2 * x;
    const j01 = 2 * x * y * dRadDr2 + 2 * p1 * x + 2 * p2 * y;
    const j10 = j01;
    const j11 = radial + 2 * y * y * dRadDr2 + 6 * p1 * y + 2 * p2 * x;
    const det = j00 * j11 - j01 * j10;
    if (Math.abs(det) < 1e-12) {
      x = (xd - (p1 * xy2 + p2 * (r2 + 2 * x * x))) / (Math.abs(radial) > 1e-4 ? radial : 1);
      y = (yd - (p1 * (r2 + 2 * y * y) + p2 * xy2)) / (Math.abs(radial) > 1e-4 ? radial : 1);
    } else {
      const dx = (j11 * fx - j01 * fy) / det;
      const dy = (-j10 * fx + j00 * fy) / det;
      x -= dx;
      y -= dy;
      if (dx * dx + dy * dy < 1e-20) break;
    }
  }
  return { x, y };
}

/** Undistort an observed pixel coordinate into normalized pinhole coordinates (x/z, y/z). */
export function undistortToNormalized(pixel: Point2DLike, intrinsics: CameraIntrinsics): Point2DLike {
  const xd = (pixel.x - intrinsics.cx) / intrinsics.fx;
  const yd = (pixel.y - intrinsics.cy) / intrinsics.fy;
  return undistortNormalizedPoint(xd, yd, intrinsics);
}

/** Undistort an observed pixel coordinate into ideal pinhole pixel coordinates under (fx, fy, cx, cy). */
export function undistortPoint(pixel: Point2DLike, intrinsics: CameraIntrinsics): Point2DLike {
  const norm = undistortToNormalized(pixel, intrinsics);
  return {
    x: intrinsics.fx * norm.x + intrinsics.cx,
    y: intrinsics.fy * norm.y + intrinsics.cy,
  };
}

/* ------------------------------------------------------------------ Linear Algebra Helpers */

function jacobiEigenSymmetric(AIn: Float64Array, n: number): { values: Float64Array; vectors: Float64Array } {
  const A = Float64Array.from(AIn);
  const V = new Float64Array(n * n);
  for (let i = 0; i < n; i++) V[i * n + i] = 1;

  for (let sweep = 0; sweep < 40; sweep++) {
    let off = 0;
    for (let p = 0; p < n - 1; p++) {
      for (let q = p + 1; q < n; q++) {
        const apq = A[p * n + q];
        off += apq * apq;
        if (Math.abs(apq) < 1e-15) continue;
        const app = A[p * n + p];
        const aqq = A[q * n + q];
        const tau = (aqq - app) / (2 * apq);
        const t = tau >= 0
          ? 1 / (tau + Math.sqrt(1 + tau * tau))
          : -1 / (-tau + Math.sqrt(1 + tau * tau));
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
    if (off < 1e-24) break;
  }

  const order = Array.from({ length: n }, (_, i) => i).sort((i, j) => A[i * n + i] - A[j * n + j]);
  const values = new Float64Array(n);
  const vectors = new Float64Array(n * n);
  for (let col = 0; col < n; col++) {
    const srcCol = order[col];
    values[col] = A[srcCol * n + srcCol];
    for (let r = 0; r < n; r++) {
      vectors[r * n + col] = V[r * n + srcCol];
    }
  }
  return { values, vectors };
}

function solveLinearSystem(AIn: Float64Array, bIn: Float64Array, n: number): Float64Array | null {
  const M = new Float64Array(n * (n + 1));
  for (let r = 0; r < n; r++) {
    for (let c = 0; c < n; c++) M[r * (n + 1) + c] = AIn[r * n + c];
    M[r * (n + 1) + n] = bIn[r];
  }
  for (let col = 0; col < n; col++) {
    let piv = col;
    let best = Math.abs(M[col * (n + 1) + col]);
    for (let r = col + 1; r < n; r++) {
      const v = Math.abs(M[r * (n + 1) + col]);
      if (v > best) {
        best = v;
        piv = r;
      }
    }
    if (best < 1e-14) return null;
    if (piv !== col) {
      for (let c = col; c <= n; c++) {
        const tmp = M[col * (n + 1) + c];
        M[col * (n + 1) + c] = M[piv * (n + 1) + c];
        M[piv * (n + 1) + c] = tmp;
      }
    }
    const diag = M[col * (n + 1) + col];
    for (let r = col + 1; r < n; r++) {
      const f = M[r * (n + 1) + col] / diag;
      if (f === 0) continue;
      for (let c = col; c <= n; c++) M[r * (n + 1) + c] -= f * M[col * (n + 1) + c];
    }
  }
  const x = new Float64Array(n);
  for (let r = n - 1; r >= 0; r--) {
    let sum = M[r * (n + 1) + n];
    for (let c = r + 1; c < n; c++) sum -= M[r * (n + 1) + c] * x[c];
    x[r] = sum / M[r * (n + 1) + r];
  }
  return x;
}

function invertMatrix(AIn: Float64Array, n: number): Float64Array | null {
  const M = new Float64Array(n * 2 * n);
  for (let r = 0; r < n; r++) {
    for (let c = 0; c < n; c++) M[r * 2 * n + c] = AIn[r * n + c];
    M[r * 2 * n + n + r] = 1;
  }
  for (let col = 0; col < n; col++) {
    let piv = col;
    let best = Math.abs(M[col * 2 * n + col]);
    for (let r = col + 1; r < n; r++) {
      const v = Math.abs(M[r * 2 * n + col]);
      if (v > best) {
        best = v;
        piv = r;
      }
    }
    if (best < 1e-14) return null;
    if (piv !== col) {
      for (let c = 0; c < 2 * n; c++) {
        const tmp = M[col * 2 * n + c];
        M[col * 2 * n + c] = M[piv * 2 * n + c];
        M[piv * 2 * n + c] = tmp;
      }
    }
    const diag = M[col * 2 * n + col];
    for (let c = 0; c < 2 * n; c++) M[col * 2 * n + c] /= diag;
    for (let r = 0; r < n; r++) {
      if (r === col) continue;
      const f = M[r * 2 * n + col];
      if (f === 0) continue;
      for (let c = 0; c < 2 * n; c++) M[r * 2 * n + c] -= f * M[col * 2 * n + c];
    }
  }
  const inv = new Float64Array(n * n);
  for (let r = 0; r < n; r++) {
    for (let c = 0; c < n; c++) inv[r * n + c] = M[r * 2 * n + n + c];
  }
  return inv;
}

function computeHomographyDLT(
  src: ReadonlyArray<Point2DLike>,
  dst: ReadonlyArray<Point2DLike>,
): number[] | null {
  const k = src.length;
  if (k < 4 || k !== dst.length) return null;
  let msx = 0, msy = 0, mdx = 0, mdy = 0;
  for (let i = 0; i < k; i++) {
    msx += src[i].x;
    msy += src[i].y;
    mdx += dst[i].x;
    mdy += dst[i].y;
  }
  msx /= k;
  msy /= k;
  mdx /= k;
  mdy /= k;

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
      for (let c = r; c < 9; c++) {
        M[r * 9 + c] += r1[r] * r1[c] + r2[r] * r2[c];
      }
    }
  }
  for (let r = 0; r < 9; r++) {
    for (let c = 0; c < r; c++) M[r * 9 + c] = M[c * 9 + r];
  }
  const eig = jacobiEigenSymmetric(M, 9);
  const h = new Float64Array(9);
  for (let r = 0; r < 9; r++) h[r] = eig.vectors[r * 9 + 0];

  const iSd = 1 / sd;
  const T = [
    iSd * h[0] + mdx * h[6], iSd * h[1] + mdx * h[7], iSd * h[2] + mdx * h[8],
    iSd * h[3] + mdy * h[6], iSd * h[4] + mdy * h[7], iSd * h[5] + mdy * h[8],
    h[6], h[7], h[8],
  ];
  const tx = -ss * msx;
  const ty = -ss * msy;
  return [
    T[0] * ss, T[1] * ss, T[0] * tx + T[1] * ty + T[2],
    T[3] * ss, T[4] * ss, T[3] * tx + T[4] * ty + T[5],
    T[6] * ss, T[7] * ss, T[6] * tx + T[7] * ty + T[8],
  ];
}

function orthogonalizeRotation3x3(M: readonly number[]): number[] {
  // Closest proper SO(3) matrix via eigendecomposition of M^T M
  const G = new Float64Array(9);
  for (let r = 0; r < 3; r++) {
    for (let c = 0; c < 3; c++) {
      let s = 0;
      for (let k = 0; k < 3; k++) s += M[k * 3 + r] * M[k * 3 + c];
      G[r * 3 + c] = s;
    }
  }
  const eig = jacobiEigenSymmetric(G, 3); // ascending eigenvalues: 0, 1, 2
  const V = eig.vectors;
  const col = (idx: number): [number, number, number] => [V[idx], V[3 + idx], V[6 + idx]];
  const v2 = col(2);
  const v1 = col(1);
  const v0 = col(0);

  const mulMv = (v: [number, number, number]): [number, number, number] => [
    M[0] * v[0] + M[1] * v[1] + M[2] * v[2],
    M[3] * v[0] + M[4] * v[1] + M[5] * v[2],
    M[6] * v[0] + M[7] * v[1] + M[8] * v[2],
  ];
  const normV = (v: [number, number, number]): [number, number, number] => {
    const l = Math.hypot(v[0], v[1], v[2]) || 1;
    return [v[0] / l, v[1] / l, v[2] / l];
  };
  const crossV = (a: [number, number, number], b: [number, number, number]): [number, number, number] => [
    a[1] * b[2] - a[2] * b[1],
    a[2] * b[0] - a[0] * b[2],
    a[0] * b[1] - a[1] * b[0],
  ];

  const u2 = normV(mulMv(v2));
  const rawU1 = mulMv(v1);
  const dot12 = rawU1[0] * u2[0] + rawU1[1] * u2[1] + rawU1[2] * u2[2];
  const u1 = normV([rawU1[0] - dot12 * u2[0], rawU1[1] - dot12 * u2[1], rawU1[2] - dot12 * u2[2]]);
  let u0 = crossV(u1, u2);
  const detV =
    v0[0] * (v1[1] * v2[2] - v1[2] * v2[1]) -
    v0[1] * (v1[0] * v2[2] - v1[2] * v2[0]) +
    v0[2] * (v1[0] * v2[1] - v1[1] * v2[0]);
  const detU =
    u0[0] * (u1[1] * u2[2] - u1[2] * u2[1]) -
    u0[1] * (u1[0] * u2[2] - u1[2] * u2[0]) +
    u0[2] * (u1[0] * u2[1] - u1[1] * u2[0]);
  if (detU * detV < 0) {
    u0 = [-u0[0], -u0[1], -u0[2]];
  }
  // R = [u0 u1 u2] * [v0 v1 v2]^T
  const R = new Array<number>(9);
  for (let r = 0; r < 3; r++) {
    for (let c = 0; c < 3; c++) {
      R[r * 3 + c] = u0[r] * v0[c] + u1[r] * v1[c] + u2[r] * v2[c];
    }
  }
  return R;
}

function rodriguesToMat3(rx: number, ry: number, rz: number): number[] {
  const theta = Math.hypot(rx, ry, rz);
  if (theta < 1e-10) {
    return [
      1, -rz, ry,
      rz, 1, -rx,
      -ry, rx, 1,
    ];
  }
  const kx = rx / theta;
  const ky = ry / theta;
  const kz = rz / theta;
  const c = Math.cos(theta);
  const s = Math.sin(theta);
  const v = 1 - c;
  return [
    c + kx * kx * v, kx * ky * v - kz * s, kx * kz * v + ky * s,
    ky * kx * v + kz * s, c + ky * ky * v, ky * kz * v - kx * s,
    kz * kx * v - ky * s, kz * ky * v + kx * s, c + kz * kz * v,
  ];
}

function mat3ToRodrigues(R: readonly number[]): [number, number, number] {
  const trace = R[0] + R[4] + R[8];
  const cosTheta = Math.max(-1, Math.min(1, (trace - 1) * 0.5));
  const theta = Math.acos(cosTheta);
  if (theta < 1e-8) {
    return [
      0.5 * (R[7] - R[5]),
      0.5 * (R[2] - R[6]),
      0.5 * (R[3] - R[1]),
    ];
  }
  if (Math.PI - theta < 1e-5) {
    const xx = Math.max(0, (R[0] + 1) * 0.5);
    const yy = Math.max(0, (R[4] + 1) * 0.5);
    const zz = Math.max(0, (R[8] + 1) * 0.5);
    let ax = Math.sqrt(xx), ay = Math.sqrt(yy), az = Math.sqrt(zz);
    if (ax >= ay && ax >= az) {
      ay = (R[1] + R[3]) / (4 * ax);
      az = (R[2] + R[6]) / (4 * ax);
    } else if (ay >= ax && ay >= az) {
      ax = (R[1] + R[3]) / (4 * ay);
      az = (R[5] + R[7]) / (4 * ay);
    } else {
      ax = (R[2] + R[6]) / (4 * az);
      ay = (R[5] + R[7]) / (4 * az);
    }
    const len = Math.hypot(ax, ay, az) || 1;
    return [(ax / len) * theta, (ay / len) * theta, (az / len) * theta];
  }
  const s = theta / (2 * Math.sin(theta));
  return [
    (R[7] - R[5]) * s,
    (R[2] - R[6]) * s,
    (R[3] - R[1]) * s,
  ];
}

function decomposeHomographyExtrinsics(
  H: readonly number[],
  fx: number,
  fy: number,
  cx: number,
  cy: number,
): [number, number, number, number, number, number] | null {
  // Map columns of H by K^-1
  const kInvH = (col: number): [number, number, number] => [
    (H[0 * 3 + col] - cx * H[2 * 3 + col]) / fx,
    (H[1 * 3 + col] - cy * H[2 * 3 + col]) / fy,
    H[2 * 3 + col],
  ];
  let c1 = kInvH(0);
  let c2 = kInvH(1);
  let t = kInvH(2);
  if (t[2] < 0) {
    c1 = [-c1[0], -c1[1], -c1[2]];
    c2 = [-c2[0], -c2[1], -c2[2]];
    t = [-t[0], -t[1], -t[2]];
  }
  const n1 = Math.hypot(c1[0], c1[1], c1[2]);
  const n2 = Math.hypot(c2[0], c2[1], c2[2]);
  if (n1 < 1e-9 || n2 < 1e-9) return null;
  const lambda = 2 / (n1 + n2);
  const r1: [number, number, number] = [c1[0] / n1, c1[1] / n1, c1[2] / n1];
  const r2: [number, number, number] = [c2[0] / n2, c2[1] / n2, c2[2] / n2];
  const r3: [number, number, number] = [
    r1[1] * r2[2] - r1[2] * r2[1],
    r1[2] * r2[0] - r1[0] * r2[2],
    r1[0] * r2[1] - r1[1] * r2[0],
  ];
  const R = orthogonalizeRotation3x3([
    r1[0], r2[0], r3[0],
    r1[1], r2[1], r3[1],
    r1[2], r2[2], r3[2],
  ]);
  const rod = mat3ToRodrigues(R);
  const tz = Math.max(0.05, t[2] * lambda);
  return [rod[0], rod[1], rod[2], t[0] * lambda, t[1] * lambda, tz];
}

/* ------------------------------------------------------------------ Multi-View Planar Calibration */

function computeViewResiduals(
  view: PlanarCalibrationView,
  intrinsics: CameraIntrinsics,
  ext: ArrayLike<number>,
  outResid: Float64Array,
): number {
  const R = rodriguesToMat3(ext[0], ext[1], ext[2]);
  const tx = ext[3], ty = ext[4], tz = ext[5];
  let sq = 0;
  for (let i = 0; i < view.objectPointsM.length; i++) {
    const X = view.objectPointsM[i].x;
    const Y = view.objectPointsM[i].y;
    const xc = R[0] * X + R[1] * Y + tx;
    const yc = R[3] * X + R[4] * Y + ty;
    const zc = R[6] * X + R[7] * Y + tz;
    const proj = projectPoint([xc, yc, zc], intrinsics);
    const rx = proj ? proj.x - view.imagePointsPx[i].x : 1e3;
    const ry = proj ? proj.y - view.imagePointsPx[i].y : 1e3;
    outResid[2 * i] = rx;
    outResid[2 * i + 1] = ry;
    sq += rx * rx + ry * ry;
  }
  return sq;
}

/** Estimate 6-DoF extrinsic pose [rx,ry,rz,tx,ty,tz] for a single planar view using fixed intrinsics. */
export function fitPlanarViewExtrinsics(
  view: PlanarCalibrationView,
  intrinsics: CameraIntrinsics,
  maxLmIters = 25,
): { extrinsics: [number, number, number, number, number, number]; rmsPx: number } | null {
  if (view.objectPointsM.length < 4 || view.objectPointsM.length !== view.imagePointsPx.length) {
    return null;
  }
  const undistPts = view.imagePointsPx.map((p) => undistortPoint(p, intrinsics));
  const H = computeHomographyDLT(view.objectPointsM, undistPts);
  if (!H) return null;
  const initExt = decomposeHomographyExtrinsics(H, intrinsics.fx, intrinsics.fy, intrinsics.cx, intrinsics.cy);
  if (!initExt) return null;

  const nPts = view.objectPointsM.length;
  const r0 = new Float64Array(2 * nPts);
  const rPert = new Float64Array(2 * nPts);
  const ext = Float64Array.from(initExt);
  let errSq = computeViewResiduals(view, intrinsics, ext, r0);
  let lambda = 1e-3;
  const eps = 1e-6;

  for (let it = 0; it < maxLmIters; it++) {
    const J = new Float64Array(2 * nPts * 6);
    const candExt = Float64Array.from(ext);
    for (let p = 0; p < 6; p++) {
      candExt[p] = ext[p] + eps;
      computeViewResiduals(view, intrinsics, candExt, rPert);
      candExt[p] = ext[p];
      for (let i = 0; i < 2 * nPts; i++) {
        J[i * 6 + p] = (rPert[i] - r0[i]) / eps;
      }
    }
    const Hmat = new Float64Array(36);
    const g = new Float64Array(6);
    for (let i = 0; i < 2 * nPts; i++) {
      for (let a = 0; a < 6; a++) {
        const ja = J[i * 6 + a];
        g[a] += ja * r0[i];
        for (let b = a; b < 6; b++) {
          Hmat[a * 6 + b] += ja * J[i * 6 + b];
        }
      }
    }
    for (let a = 0; a < 6; a++) {
      for (let b = 0; b < a; b++) Hmat[a * 6 + b] = Hmat[b * 6 + a];
      Hmat[a * 6 + a] += lambda * Math.max(Hmat[a * 6 + a], 1e-4);
    }
    const negG = g.map((v) => -v);
    const delta = solveLinearSystem(Hmat, negG, 6);
    if (!delta) {
      lambda *= 10;
      continue;
    }
    const nextExt = Float64Array.from(ext);
    let stepSq = 0;
    for (let p = 0; p < 6; p++) {
      nextExt[p] += delta[p];
      stepSq += delta[p] * delta[p];
    }
    if (nextExt[5] < 0.02) nextExt[5] = 0.02;
    const nextSq = computeViewResiduals(view, intrinsics, nextExt, rPert);
    if (nextSq < errSq) {
      ext.set(nextExt);
      r0.set(rPert);
      const rel = Math.abs(errSq - nextSq) / Math.max(1e-12, errSq);
      errSq = nextSq;
      lambda = Math.max(1e-7, lambda * 0.3);
      if (rel < 1e-10 || stepSq < 1e-14) break;
    } else {
      lambda = Math.min(1e6, lambda * 5);
    }
  }

  return {
    extrinsics: [ext[0], ext[1], ext[2], ext[3], ext[4], ext[5]],
    rmsPx: Math.sqrt(errSq / nPts),
  };
}

/** Evaluate calibrated intrinsics on held-out views without modifying the intrinsics. */
export function evaluateCameraIntrinsics(
  intrinsics: CameraIntrinsics,
  views: ReadonlyArray<PlanarCalibrationView>,
): { overallRmsPx: number; perViewRmsPx: number[] } {
  const perViewRmsPx: number[] = [];
  let totalSq = 0;
  let totalPts = 0;
  for (const v of views) {
    const res = fitPlanarViewExtrinsics(v, intrinsics, 25);
    if (!res) {
      perViewRmsPx.push(Number.POSITIVE_INFINITY);
      return { overallRmsPx: Number.POSITIVE_INFINITY, perViewRmsPx };
    }
    perViewRmsPx.push(res.rmsPx);
    totalSq += res.rmsPx * res.rmsPx * v.objectPointsM.length;
    totalPts += v.objectPointsM.length;
  }
  return {
    overallRmsPx: totalPts > 0 ? Math.sqrt(totalSq / totalPts) : Number.POSITIVE_INFINITY,
    perViewRmsPx,
  };
}

/**
 * Multi-view planar homography intrinsics fitter (Zhang initialization + Schur-complement LM).
 */
export function fitPlanarCameraIntrinsics(
  views: ReadonlyArray<PlanarCalibrationView>,
  options: PlanarCalibrationOptions,
): PlanarCalibrationResult {
  const { cameraKey, widthPx, heightPx } = options;
  const fitDistortion = options.fitDistortion !== false;
  const maxLmIters = options.maxLmIters ?? 40;
  const validViews = views.filter(
    (v) => v.objectPointsM.length >= 4 && v.objectPointsM.length === v.imagePointsPx.length,
  );

  if (validViews.length < 3) {
    const def = createDefaultUncalibratedIntrinsics(cameraKey, widthPx, heightPx);
    return {
      intrinsics: def,
      perViewRmsPx: [],
      overallRmsPx: Number.POSITIVE_INFINITY,
      heldOutRmsPx: null,
      heldOutPerViewRmsPx: [],
      viewCount: validViews.length,
      conditioningOk: false,
      reason: 'requires_at_least_3_valid_planar_views',
    };
  }

  // 1. Centered, scaled image coordinates for well-conditioned Zhang V*b = 0
  const S = 0.5 * Math.max(widthPx, heightPx);
  const uHalf = 0.5 * widthPx;
  const vHalf = 0.5 * heightPx;
  const rawHomographies: number[][] = [];
  const Vrows: number[][] = [];

  for (const view of validViews) {
    const normImg = view.imagePointsPx.map((p) => ({ x: (p.x - uHalf) / S, y: (p.y - vHalf) / S }));
    const Hn = computeHomographyDLT(view.objectPointsM, normImg);
    if (!Hn) continue;
    const fNorm = Math.hypot(...Hn) || 1;
    const H = Hn.map((x) => x / fNorm);
    rawHomographies.push(H);

    // v_ij row for symmetric B = K^-T K^-1
    const vRow = (a: number, b: number): number[] => {
      const ha0 = H[0 * 3 + a], ha1 = H[1 * 3 + a], ha2 = H[2 * 3 + a];
      const hb0 = H[0 * 3 + b], hb1 = H[1 * 3 + b], hb2 = H[2 * 3 + b];
      return [
        ha0 * hb0,
        ha0 * hb1 + ha1 * hb0,
        ha1 * hb1,
        ha2 * hb0 + ha0 * hb2,
        ha2 * hb1 + ha1 * hb2,
        ha2 * hb2,
      ];
    };
    const v12 = vRow(0, 1);
    const v11 = vRow(0, 0);
    const v22 = vRow(1, 1);
    Vrows.push(v12);
    Vrows.push(v11.map((val, idx) => val - v22[idx]));
  }

  if (rawHomographies.length < 3) {
    const def = createDefaultUncalibratedIntrinsics(cameraKey, widthPx, heightPx);
    return {
      intrinsics: def,
      perViewRmsPx: [],
      overallRmsPx: Number.POSITIVE_INFINITY,
      heldOutRmsPx: null,
      heldOutPerViewRmsPx: [],
      viewCount: rawHomographies.length,
      conditioningOk: false,
      reason: 'degenerate_view_homographies',
    };
  }

  const VtV = new Float64Array(36);
  for (const row of Vrows) {
    for (let r = 0; r < 6; r++) {
      for (let c = r; c < 6; c++) VtV[r * 6 + c] += row[r] * row[c];
    }
  }
  for (let r = 0; r < 6; r++) {
    for (let c = 0; c < r; c++) VtV[r * 6 + c] = VtV[c * 6 + r];
  }
  const eigB = jacobiEigenSymmetric(VtV, 6);
  // Check whether smallest eigenvalue is separated from noise/second smallest
  const conditioningOk = eigB.values[5] > 1e-12 && eigB.values[1] / Math.max(eigB.values[5], 1e-15) > 1e-6;
  const b = new Float64Array(6);
  for (let r = 0; r < 6; r++) b[r] = eigB.vectors[r * 6 + 0];
  if (b[0] < 0) {
    for (let r = 0; r < 6; r++) b[r] = -b[r];
  }

  const [B11, B12, B22, B13, B23, B33] = b;
  const denom = B11 * B22 - B12 * B12;
  let fxInit = widthPx * 1.0;
  let fyInit = widthPx * 1.0;
  let cxInit = uHalf;
  let cyInit = vHalf;

  if (Math.abs(denom) > 1e-12 && B11 > 1e-12) {
    const v0 = (B12 * B13 - B11 * B23) / denom;
    const lambda = B33 - (B13 * B13 + v0 * (B12 * B13 - B11 * B23)) / B11;
    if (lambda > 1e-12 && (lambda * B11) / denom > 0) {
      const alpha = Math.sqrt(lambda / B11);
      const beta = Math.sqrt((lambda * B11) / denom);
      const skew = (-B12 * alpha * alpha * beta) / lambda;
      const u0 = (skew * v0) / beta - (B13 * alpha * alpha) / lambda;
      if (alpha > 0.2 && alpha < 15 && beta > 0.2 && beta < 15 && Math.abs(u0) < 1.5 && Math.abs(v0) < 1.5) {
        fxInit = alpha * S;
        fyInit = beta * S;
        cxInit = u0 * S + uHalf;
        cyInit = v0 * S + vHalf;
      }
    }
  }

  // Convert normalized homographies back to raw pixel homographies for initial extrinsics
  // H_px = T_px * H_norm where T_px = [[S,0,uHalf],[0,S,vHalf],[0,0,1]]
  const extVecs: Float64Array[] = [];
  const usedViews: PlanarCalibrationView[] = [];
  for (let vi = 0; vi < validViews.length; vi++) {
    const normImg = validViews[vi].imagePointsPx;
    const Hpx = computeHomographyDLT(validViews[vi].objectPointsM, normImg);
    if (!Hpx) continue;
    const ext = decomposeHomographyExtrinsics(Hpx, fxInit, fyInit, cxInit, cyInit);
    if (!ext) continue;
    extVecs.push(Float64Array.from(ext));
    usedViews.push(validViews[vi]);
  }

  if (usedViews.length < 3) {
    const def = createDefaultUncalibratedIntrinsics(cameraKey, widthPx, heightPx);
    return {
      intrinsics: def,
      perViewRmsPx: [],
      overallRmsPx: Number.POSITIVE_INFINITY,
      heldOutRmsPx: null,
      heldOutPerViewRmsPx: [],
      viewCount: usedViews.length,
      conditioningOk: false,
      reason: 'failed_extrinsic_initialization',
    };
  }

  // 2. Joint Schur-complement Levenberg-Marquardt over intrinsics + per-view extrinsics
  const nK = fitDistortion ? 9 : 4;
  const K = new Float64Array(nK);
  K[0] = fxInit;
  K[1] = fyInit;
  K[2] = cxInit;
  K[3] = cyInit;

  const makeIntr = (vec: Float64Array): CameraIntrinsics => ({
    cameraKey,
    widthPx,
    heightPx,
    fx: vec[0],
    fy: vec[1],
    cx: vec[2],
    cy: vec[3],
    k1: fitDistortion ? vec[4] : 0,
    k2: fitDistortion ? vec[5] : 0,
    p1: fitDistortion ? vec[6] : 0,
    p2: fitDistortion ? vec[7] : 0,
    k3: fitDistortion ? vec[8] : 0,
    reprojectionRmsPx: 0,
    calibrated: true,
    source: 'planar_calibration',
    calibrationRevision: options.calibrationRevision ?? 1,
    calibratedAtMs: options.calibratedAtMs ?? 0,
    mirroredX: false,
    rotationDeg: 0,
    zoomFactor: 1,
  });

  const evalAll = (kVec: Float64Array, eVecs: Float64Array[]): { totalSq: number; resids: Float64Array[] } => {
    const intr = makeIntr(kVec);
    let totalSq = 0;
    const resids: Float64Array[] = [];
    for (let i = 0; i < usedViews.length; i++) {
      const r = new Float64Array(2 * usedViews[i].objectPointsM.length);
      totalSq += computeViewResiduals(usedViews[i], intr, eVecs[i], r);
      resids.push(r);
    }
    return { totalSq, resids };
  };

  let curState = evalAll(K, extVecs);
  let lambda = 1e-2;
  const kEps = [1e-2, 1e-2, 1e-2, 1e-2, 1e-5, 1e-5, 1e-6, 1e-6, 1e-5];
  const eEps = 1e-5;

  for (let iter = 0; iter < maxLmIters; iter++) {
    const Hkk = new Float64Array(nK * nK);
    const gk = new Float64Array(nK);
    const HkeList: Float64Array[] = [];
    const HeeInvList: Float64Array[] = [];
    const geList: Float64Array[] = [];

    let singularView = false;
    for (let vi = 0; vi < usedViews.length; vi++) {
      const view = usedViews[vi];
      const nRes = 2 * view.objectPointsM.length;
      const r0 = curState.resids[vi];
      const Jk = new Float64Array(nRes * nK);
      const Je = new Float64Array(nRes * 6);
      const rTmp = new Float64Array(nRes);

      const kPert = Float64Array.from(K);
      for (let p = 0; p < nK; p++) {
        kPert[p] = K[p] + kEps[p];
        computeViewResiduals(view, makeIntr(kPert), extVecs[vi], rTmp);
        kPert[p] = K[p];
        for (let r = 0; r < nRes; r++) Jk[r * nK + p] = (rTmp[r] - r0[r]) / kEps[p];
      }

      const ePert = Float64Array.from(extVecs[vi]);
      for (let p = 0; p < 6; p++) {
        ePert[p] = extVecs[vi][p] + eEps;
        computeViewResiduals(view, makeIntr(K), ePert, rTmp);
        ePert[p] = extVecs[vi][p];
        for (let r = 0; r < nRes; r++) Je[r * 6 + p] = (rTmp[r] - r0[r]) / eEps;
      }

      const Hke = new Float64Array(nK * 6);
      const Hee = new Float64Array(36);
      const ge = new Float64Array(6);

      for (let r = 0; r < nRes; r++) {
        const resVal = r0[r];
        for (let a = 0; a < nK; a++) {
          const jka = Jk[r * nK + a];
          gk[a] += jka * resVal;
          for (let b = a; b < nK; b++) Hkk[a * nK + b] += jka * Jk[r * nK + b];
          for (let b = 0; b < 6; b++) Hke[a * 6 + b] += jka * Je[r * 6 + b];
        }
        for (let a = 0; a < 6; a++) {
          const jea = Je[r * 6 + a];
          ge[a] += jea * resVal;
          for (let b = a; b < 6; b++) Hee[a * 6 + b] += jea * Je[r * 6 + b];
        }
      }
      for (let a = 0; a < 6; a++) {
        for (let b = 0; b < a; b++) Hee[a * 6 + b] = Hee[b * 6 + a];
        Hee[a * 6 + a] += lambda * Math.max(Hee[a * 6 + a], 1e-4);
      }
      const HeeInv = invertMatrix(Hee, 6);
      if (!HeeInv) {
        singularView = true;
        break;
      }
      HkeList.push(Hke);
      HeeInvList.push(HeeInv);
      geList.push(ge);
    }

    if (singularView) {
      lambda *= 10;
      continue;
    }

    for (let a = 0; a < nK; a++) {
      for (let b = 0; b < a; b++) Hkk[a * nK + b] = Hkk[b * nK + a];
      Hkk[a * nK + a] += lambda * Math.max(Hkk[a * nK + a], 1e-4);
    }

    // Schur complement: S = Hkk - sum(Hke * Hee^-1 * Hke^T), rhs = -(gk - sum(Hke * Hee^-1 * ge))
    const Smat = Float64Array.from(Hkk);
    const rhs = new Float64Array(nK);
    for (let a = 0; a < nK; a++) rhs[a] = -gk[a];

    for (let vi = 0; vi < usedViews.length; vi++) {
      const Hke = HkeList[vi];
      const HeeInv = HeeInvList[vi];
      const ge = geList[vi];
      // tmpMat = Hke * HeeInv (nK x 6)
      const tmpMat = new Float64Array(nK * 6);
      for (let a = 0; a < nK; a++) {
        for (let c = 0; c < 6; c++) {
          let sum = 0;
          for (let m = 0; m < 6; m++) sum += Hke[a * 6 + m] * HeeInv[m * 6 + c];
          tmpMat[a * 6 + c] = sum;
        }
      }
      for (let a = 0; a < nK; a++) {
        let gCorr = 0;
        for (let c = 0; c < 6; c++) gCorr += tmpMat[a * 6 + c] * ge[c];
        rhs[a] += gCorr;
        for (let b = 0; b < nK; b++) {
          let sCorr = 0;
          for (let c = 0; c < 6; c++) sCorr += tmpMat[a * 6 + c] * Hke[b * 6 + c];
          Smat[a * nK + b] -= sCorr;
        }
      }
    }

    const dK = solveLinearSystem(Smat, rhs, nK);
    if (!dK) {
      lambda *= 10;
      continue;
    }

    const nextK = Float64Array.from(K);
    for (let a = 0; a < nK; a++) nextK[a] += dK[a];
    // Physical sanity clamps
    nextK[0] = Math.max(20, Math.min(widthPx * 12, nextK[0]));
    nextK[1] = Math.max(20, Math.min(heightPx * 12, nextK[1]));
    nextK[2] = Math.max(-widthPx * 0.5, Math.min(widthPx * 1.5, nextK[2]));
    nextK[3] = Math.max(-heightPx * 0.5, Math.min(heightPx * 1.5, nextK[3]));

    const nextExts = extVecs.map((ev, vi) => {
      const Hke = HkeList[vi];
      const HeeInv = HeeInvList[vi];
      const ge = geList[vi];
      const v6 = new Float64Array(6);
      for (let m = 0; m < 6; m++) {
        let acc = ge[m];
        for (let a = 0; a < nK; a++) acc += Hke[a * 6 + m] * dK[a];
        v6[m] = -acc;
      }
      const next = Float64Array.from(ev);
      for (let m = 0; m < 6; m++) {
        let dEm = 0;
        for (let c = 0; c < 6; c++) dEm += HeeInv[m * 6 + c] * v6[c];
        next[m] += dEm;
      }
      if (next[5] < 0.02) next[5] = 0.02;
      return next;
    });

    const nextState = evalAll(nextK, nextExts);
    if (nextState.totalSq < curState.totalSq) {
      const rel = Math.abs(curState.totalSq - nextState.totalSq) / Math.max(1e-12, curState.totalSq);
      K.set(nextK);
      for (let vi = 0; vi < usedViews.length; vi++) extVecs[vi] = nextExts[vi];
      curState = nextState;
      lambda = Math.max(1e-7, lambda * 0.3);
      if (rel < 1e-10) break;
    } else {
      lambda = Math.min(1e6, lambda * 5);
      if (lambda >= 1e6) break;
    }
  }

  let totalPts = 0;
  const perViewRmsPx = usedViews.map((v, vi) => {
    const r = curState.resids[vi];
    let s = 0;
    for (let i = 0; i < r.length; i++) s += r[i] * r[i];
    totalPts += v.objectPointsM.length;
    return Math.sqrt(s / v.objectPointsM.length);
  });
  const overallRmsPx = totalPts > 0 ? Math.sqrt(curState.totalSq / totalPts) : Number.POSITIVE_INFINITY;

  const intrinsics = makeIntr(K);
  intrinsics.reprojectionRmsPx = overallRmsPx;

  let heldOutRmsPx: number | null = null;
  let heldOutPerViewRmsPx: number[] = [];
  if (options.heldOutViews && options.heldOutViews.length > 0) {
    const ho = evaluateCameraIntrinsics(intrinsics, options.heldOutViews);
    heldOutRmsPx = ho.overallRmsPx;
    heldOutPerViewRmsPx = ho.perViewRmsPx;
  }

  return {
    intrinsics,
    perViewRmsPx,
    overallRmsPx,
    heldOutRmsPx,
    heldOutPerViewRmsPx,
    viewCount: usedViews.length,
    conditioningOk,
  };
}

/* ------------------------------------------------------------------ Crop / Resize / Zoom / Mirror / Rotation Transforms */

/**
 * Derive derived intrinsics for an explicit crop/resize/zoom/mirror/rotation pipeline
 * from native-pixel intrinsics. Never mutates the input object.
 */
export function transformIntrinsicsForCropResize(
  native: CameraIntrinsics,
  params: CropResizeTransformParams,
): CameraIntrinsics {
  const cropX = params.cropX ?? 0;
  const cropY = params.cropY ?? 0;
  const zoom = params.zoomFactor && params.zoomFactor > 0 ? params.zoomFactor : 1;

  // Digital zoom crops a centered sub-rectangle of size (W/zoom, H/zoom) if cropW/H are omitted
  const baseCropW = params.cropW ?? native.widthPx / zoom;
  const baseCropH = params.cropH ?? native.heightPx / zoom;
  const effCropX = params.cropW === undefined && zoom !== 1
    ? cropX + (native.widthPx - baseCropW) * 0.5
    : cropX;
  const effCropY = params.cropH === undefined && zoom !== 1
    ? cropY + (native.heightPx - baseCropH) * 0.5
    : cropY;

  const sx = params.outputW / Math.max(1e-6, baseCropW);
  const sy = params.outputH / Math.max(1e-6, baseCropH);

  let fx = native.fx * sx;
  let fy = native.fy * sy;
  let cx = (native.cx - effCropX) * sx;
  let cy = (native.cy - effCropY) * sy;
  let p1 = native.p1;
  let p2 = native.p2;
  let outW = params.outputW;
  let outH = params.outputH;

  if (params.mirroredX) {
    cx = outW - cx;
    p2 = -p2;
  }

  const rot = params.rotationDeg ?? 0;
  if (rot === 90) {
    const nFx = fy, nFy = fx;
    const nCx = outH - cy, nCy = cx;
    const nP1 = p2, nP2 = -p1;
    fx = nFx; fy = nFy; cx = nCx; cy = nCy; p1 = nP1; p2 = nP2;
    [outW, outH] = [outH, outW];
  } else if (rot === 180) {
    cx = outW - cx;
    cy = outH - cy;
    p1 = -p1;
    p2 = -p2;
  } else if (rot === 270) {
    const nFx = fy, nFy = fx;
    const nCx = cy, nCy = outW - cx;
    const nP1 = -p2, nP2 = p1;
    fx = nFx; fy = nFy; cx = nCx; cy = nCy; p1 = nP1; p2 = nP2;
    [outW, outH] = [outH, outW];
  }

  return {
    ...native,
    widthPx: outW,
    heightPx: outH,
    fx,
    fy,
    cx,
    cy,
    p1,
    p2,
    source: native.calibrated ? 'crop_adjusted' : native.source,
    mirroredX: params.mirroredX ?? native.mirroredX ?? false,
    rotationDeg: rot,
    zoomFactor: (native.zoomFactor ?? 1) * zoom,
  };
}

/**
 * Validate whether cached intrinsics still apply to the current video frame geometry.
 * Invalidates silently reused intrinsics across camera switches, resolution changes,
 * unadjusted crops/zooms, mirror flips, or rotation changes.
 */
export function isCameraIntrinsicsValidForFrame(
  intrinsics: CameraIntrinsics | null | undefined,
  frame: CameraFrameDescriptor,
): { valid: boolean; reason?: string } {
  if (!intrinsics) return { valid: false, reason: 'missing_intrinsics' };
  if (!intrinsics.calibrated) return { valid: false, reason: 'uncalibrated_default' };
  if (intrinsics.cameraKey !== frame.cameraKey) {
    return { valid: false, reason: 'camera_key_mismatch' };
  }
  if (Math.abs(intrinsics.widthPx - frame.widthPx) > 0.5 || Math.abs(intrinsics.heightPx - frame.heightPx) > 0.5) {
    return { valid: false, reason: 'resolution_mismatch' };
  }
  if (
    !Number.isFinite(intrinsics.fx) ||
    !Number.isFinite(intrinsics.fy) ||
    intrinsics.fx <= 10 ||
    intrinsics.fy <= 10
  ) {
    return { valid: false, reason: 'invalid_focal_length' };
  }
  if (frame.mirroredX !== undefined && Boolean(intrinsics.mirroredX) !== Boolean(frame.mirroredX)) {
    return { valid: false, reason: 'mirror_state_mismatch' };
  }
  if (frame.rotationDeg !== undefined && (intrinsics.rotationDeg ?? 0) !== frame.rotationDeg) {
    return { valid: false, reason: 'rotation_state_mismatch' };
  }
  if (
    frame.zoomFactor !== undefined &&
    Math.abs((intrinsics.zoomFactor ?? 1) - frame.zoomFactor) > 0.02
  ) {
    return { valid: false, reason: 'digital_zoom_mismatch' };
  }
  return { valid: true };
}

/* ------------------------------------------------------------------ Persistence Helpers */

const CAM_CAL_STORAGE_PREFIX = 'sonobody.v4.cameraIntrinsics.';

export function serializeCameraIntrinsics(intrinsics: CameraIntrinsics): string {
  return JSON.stringify(intrinsics);
}

export function deserializeCameraIntrinsics(raw: string): CameraIntrinsics | null {
  try {
    const parsed = JSON.parse(raw);
    if (
      !parsed ||
      typeof parsed.cameraKey !== 'string' ||
      !Number.isFinite(parsed.widthPx) ||
      !Number.isFinite(parsed.heightPx) ||
      parsed.widthPx <= 0 ||
      parsed.heightPx <= 0 ||
      !Number.isFinite(parsed.fx) ||
      !Number.isFinite(parsed.fy) ||
      parsed.fx <= 0 ||
      parsed.fy <= 0 ||
      !Number.isFinite(parsed.cx) ||
      !Number.isFinite(parsed.cy) ||
      !Number.isFinite(parsed.k1) ||
      !Number.isFinite(parsed.k2) ||
      !Number.isFinite(parsed.p1) ||
      !Number.isFinite(parsed.p2) ||
      !Number.isFinite(parsed.k3)
    ) {
      return null;
    }
    return parsed as CameraIntrinsics;
  } catch {
    return null;
  }
}

export function saveCameraIntrinsicsToStorage(
  intrinsics: CameraIntrinsics,
  storage: Pick<Storage, 'setItem'> | null | undefined =
    typeof localStorage !== 'undefined' ? localStorage : null,
): boolean {
  if (!storage) return false;
  try {
    storage.setItem(`${CAM_CAL_STORAGE_PREFIX}${intrinsics.cameraKey}`, serializeCameraIntrinsics(intrinsics));
    return true;
  } catch {
    return false;
  }
}

export function loadCameraIntrinsicsFromStorage(
  cameraKey: string,
  storage: Pick<Storage, 'getItem'> | null | undefined =
    typeof localStorage !== 'undefined' ? localStorage : null,
): CameraIntrinsics | null {
  if (!storage) return null;
  try {
    const raw = storage.getItem(`${CAM_CAL_STORAGE_PREFIX}${cameraKey}`);
    return raw ? deserializeCameraIntrinsics(raw) : null;
  } catch {
    return null;
  }
}
