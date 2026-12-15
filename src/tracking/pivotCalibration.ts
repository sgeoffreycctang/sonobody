import * as THREE from 'three';
import type { CoordinateFrameId, QuatTuple, RigidTransform3D, Vec3Tuple } from '../core/coordinateFrames';

/**
 * D3 Pivot & Probe Axis Calibration.
 *
 * - Solves `p_device(i) + R_device(i) * r = c` via stacked `[R_i | -I] [r; c] = -p_i`
 *   using one-sided Jacobi SVD (preserving full numerical precision without squaring kappa).
 * - Enforces a singular-value conditioning & rotation-span gate to reject ill-conditioned
 *   sample sets spanning too little rotation range or single-axis rotations.
 * - Reports RMS / p95 / max residuals and held-out rotation residual evaluation.
 * - Calibrates probe lateral & beam directions (`r_lat`, `r_beam`, `r_elev`) from
 *   axis/line fixtures into a proper right-handed SO(3) frame (`T_device_probe`).
 * - Applies camera-to-device extrinsic strictly once with frame verification so pure
 *   rotation around `r` produces zero (< 1e-6 m) phantom contact translation.
 */

export interface PivotPoseSample {
  positionM: Vec3Tuple;
  orientation: QuatTuple; // [x, y, z, w] mapping device -> world/camera
  timestampMs?: number;
}

export interface PivotCalibrationOptions {
  deviceFrameId?: CoordinateFrameId;
  worldFrameId?: CoordinateFrameId;
  minSamples?: number;
  minRotationSpanDeg?: number;
  maxConditionNumber?: number;
  minCenteredSigma?: number;
  maxAllowedRmsM?: number;
}

export interface PivotCalibrationResult {
  accepted: boolean;
  reason?: string;
  sampleCount: number;
  /** Calibrated pivot tip offset `r` in device frame (metres). */
  tipOffsetDeviceM: Vec3Tuple;
  /** Stationary pivot contact point `c` in world/camera frame (metres). */
  pivotPointWorldM: Vec3Tuple;
  /** Singular values of stacked `[R_i | -I] / sqrt(N)` sorted descending. */
  singularValuesNormalized: number[];
  /** Singular values of centered rotation differences `(R_i - R_mean) / sqrt(N)`. */
  centeredRotationSingularValues: number[];
  conditionNumber: number;
  rotationSpanDeg: number;
  residualRmsM: number;
  residualP95M: number;
  residualMaxM: number;
  perSampleErrorsM: number[];
  deviceFrameId: CoordinateFrameId;
  worldFrameId: CoordinateFrameId;
}

export interface PivotHeldOutEvaluation {
  sampleCount: number;
  pivotPointUsedWorldM: Vec3Tuple;
  residualRmsM: number;
  residualP95M: number;
  residualMaxM: number;
  perSampleErrorsM: number[];
}

export interface ProbeAxisCalibrationInput {
  tipOffsetDeviceM: Vec3Tuple;
  /** Samples with probe aligned/slid along a known world/fixture beam axis, OR direct direction vectors. */
  beamSamples: ReadonlyArray<PivotPoseSample>;
  /** Known fixture beam unit direction in world/camera space (if omitted, extracted via PCA of tip motion). */
  beamDirectionWorld?: Vec3Tuple;
  /** Samples with probe aligned/slid along a known lateral indicator axis. */
  lateralSamples?: ReadonlyArray<PivotPoseSample>;
  /** Known fixture lateral unit direction in world/camera space (if omitted, extracted via PCA of tip motion). */
  lateralDirectionWorld?: Vec3Tuple;
  deviceFrameId?: CoordinateFrameId;
}

export interface ProbeAxisCalibrationResult {
  accepted: boolean;
  reason?: string;
  r_lat: Vec3Tuple;
  r_beam: Vec3Tuple;
  r_elev: Vec3Tuple;
  /** Rotation matrix columns [r_lat | r_beam | r_elev] mapping PROBE_FACE -> device frame. */
  rotationQuatDeviceFromProbe: QuatTuple;
  T_device_probe: RigidTransform3D;
  beamAngularRmsDeg: number;
  beamAngularMaxDeg: number;
  lateralAngularRmsDeg: number;
  lateralAngularMaxDeg: number;
  orthogonalityAdjustmentDeg: number;
}

/* ------------------------------------------------------------------ Math Helpers */

function quatToMat3(q: QuatTuple): number[] {
  const qNorm = new THREE.Quaternion(q[0], q[1], q[2], q[3]).normalize();
  const m = new THREE.Matrix4().makeRotationFromQuaternion(qNorm).elements;
  // THREE Matrix4 is column-major -> convert to row-major 3x3
  return [
    m[0], m[4], m[8],
    m[1], m[5], m[9],
    m[2], m[6], m[10],
  ];
}

function norm3(v: readonly [number, number, number]): Vec3Tuple {
  const l = Math.hypot(v[0], v[1], v[2]);
  if (!(l > 1e-12)) return [0, 0, 1];
  return [v[0] / l, v[1] / l, v[2] / l];
}

function cross3(a: readonly [number, number, number], b: readonly [number, number, number]): Vec3Tuple {
  return [
    a[1] * b[2] - a[2] * b[1],
    a[2] * b[0] - a[0] * b[2],
    a[0] * b[1] - a[1] * b[0],
  ];
}

function dot3(a: readonly [number, number, number], b: readonly [number, number, number]): number {
  return a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
}

/**
 * One-sided Jacobi SVD for tall matrix A (rows x cols, row-major).
 * Returns descending singular values `sigma`, right singular matrix `V` (cols x cols),
 * and left singular columns `U` (rows x cols).
 */
function oneSidedJacobiSVD(
  AIn: Float64Array,
  rows: number,
  cols: number,
): { sigma: number[]; V: Float64Array; U: Float64Array } {
  // Store columns contiguously in W[col * rows + r] for cache locality
  const W = new Float64Array(cols * rows);
  for (let r = 0; r < rows; r++) {
    for (let c = 0; c < cols; c++) {
      W[c * rows + r] = AIn[r * cols + c];
    }
  }
  const V = new Float64Array(cols * cols);
  for (let i = 0; i < cols; i++) V[i * cols + i] = 1;

  for (let sweep = 0; sweep < 36; sweep++) {
    let converged = true;
    for (let p = 0; p < cols - 1; p++) {
      for (let q = p + 1; q < cols; q++) {
        let alpha = 0;
        let beta = 0;
        let gamma = 0;
        const pOff = p * rows;
        const qOff = q * rows;
        for (let r = 0; r < rows; r++) {
          const wp = W[pOff + r];
          const wq = W[qOff + r];
          alpha += wp * wp;
          beta += wq * wq;
          gamma += wp * wq;
        }
        const denom = Math.sqrt(alpha * beta);
        if (!(denom > 1e-24) || Math.abs(gamma) <= 1e-13 * denom) continue;
        converged = false;

        const zeta = (beta - alpha) / (2 * gamma);
        const t = zeta >= 0
          ? 1 / (zeta + Math.sqrt(1 + zeta * zeta))
          : -1 / (-zeta + Math.sqrt(1 + zeta * zeta));
        const c = 1 / Math.sqrt(1 + t * t);
        const s = t * c;

        for (let r = 0; r < rows; r++) {
          const wp = W[pOff + r];
          const wq = W[qOff + r];
          W[pOff + r] = c * wp - s * wq;
          W[qOff + r] = s * wp + c * wq;
        }
        for (let r = 0; r < cols; r++) {
          const vp = V[r * cols + p];
          const vq = V[r * cols + q];
          V[r * cols + p] = c * vp - s * vq;
          V[r * cols + q] = s * vp + c * vq;
        }
      }
    }
    if (converged) break;
  }

  const rawSigma = new Array<number>(cols);
  for (let c = 0; c < cols; c++) {
    let ss = 0;
    const off = c * rows;
    for (let r = 0; r < rows; r++) ss += W[off + r] * W[off + r];
    rawSigma[c] = Math.sqrt(ss);
  }
  const order = Array.from({ length: cols }, (_, i) => i).sort((a, b) => rawSigma[b] - rawSigma[a]);

  const sigma = new Array<number>(cols);
  const Vsorted = new Float64Array(cols * cols);
  const U = new Float64Array(rows * cols);
  for (let k = 0; k < cols; k++) {
    const srcCol = order[k];
    const sig = rawSigma[srcCol];
    sigma[k] = sig;
    for (let r = 0; r < cols; r++) Vsorted[r * cols + k] = V[r * cols + srcCol];
    const invS = sig > 1e-14 ? 1 / sig : 0;
    const off = srcCol * rows;
    for (let r = 0; r < rows; r++) U[r * cols + k] = W[off + r] * invS;
  }
  return { sigma, V: Vsorted, U };
}

function computePercentile(sortedAsc: readonly number[], p: number): number {
  if (!sortedAsc.length) return 0;
  const idx = Math.min(sortedAsc.length - 1, Math.max(0, Math.ceil(p * sortedAsc.length) - 1));
  return sortedAsc[idx];
}

function summarizeResiduals(errors: readonly number[]): { rmsM: number; p95M: number; maxM: number } {
  if (!errors.length) return { rmsM: 0, p95M: 0, maxM: 0 };
  let sq = 0;
  let maxM = 0;
  for (const e of errors) {
    sq += e * e;
    if (e > maxM) maxM = e;
  }
  const sorted = [...errors].sort((a, b) => a - b);
  return {
    rmsM: Math.sqrt(sq / errors.length),
    p95M: computePercentile(sorted, 0.95),
    maxM,
  };
}

function computeMaxRotationSpanDeg(samples: readonly PivotPoseSample[]): number {
  const quats = samples.map((s) => new THREE.Quaternion(s.orientation[0], s.orientation[1], s.orientation[2], s.orientation[3]).normalize());
  let maxDeg = 0;
  // Compare every pair when N <= 250, else subsample stride for O(1) bounded work
  const stride = quats.length > 250 ? Math.ceil(quats.length / 250) : 1;
  for (let i = 0; i < quats.length; i += stride) {
    for (let j = i + stride; j < quats.length; j += stride) {
      const dot = Math.min(1, Math.abs(quats[i].dot(quats[j])));
      const ang = (2 * Math.acos(dot) * 180) / Math.PI;
      if (ang > maxDeg) maxDeg = ang;
    }
  }
  return maxDeg;
}

/* ------------------------------------------------------------------ D3 Pivot Solver */

export function solvePivotCalibration(
  samples: readonly PivotPoseSample[],
  options: PivotCalibrationOptions = {},
): PivotCalibrationResult {
  const deviceFrameId = options.deviceFrameId ?? 'PHONE_CAM';
  const worldFrameId = options.worldFrameId ?? 'WEBCAM_CAM';
  const minSamples = options.minSamples ?? 12;
  const minRotationSpanDeg = options.minRotationSpanDeg ?? 15;
  const maxConditionNumber = options.maxConditionNumber ?? 35;
  const minCenteredSigma = options.minCenteredSigma ?? 0.06;

  if (samples.length < minSamples) {
    return {
      accepted: false,
      reason: `insufficient_samples:${samples.length}<${minSamples}`,
      sampleCount: samples.length,
      tipOffsetDeviceM: [0, 0, 0],
      pivotPointWorldM: [0, 0, 0],
      singularValuesNormalized: [0, 0, 0, 0, 0, 0],
      centeredRotationSingularValues: [0, 0, 0],
      conditionNumber: Number.POSITIVE_INFINITY,
      rotationSpanDeg: samples.length >= 2 ? computeMaxRotationSpanDeg(samples) : 0,
      residualRmsM: Number.POSITIVE_INFINITY,
      residualP95M: Number.POSITIVE_INFINITY,
      residualMaxM: Number.POSITIVE_INFINITY,
      perSampleErrorsM: [],
      deviceFrameId,
      worldFrameId,
    };
  }

  const N = samples.length;
  const rows = 3 * N;
  const A = new Float64Array(rows * 6);
  const b = new Float64Array(rows);
  const Rmats: number[][] = new Array(N);
  const Rmean = new Float64Array(9);

  for (let i = 0; i < N; i++) {
    const R = quatToMat3(samples[i].orientation);
    Rmats[i] = R;
    for (let k = 0; k < 9; k++) Rmean[k] += R[k] / N;

    const p = samples[i].positionM;
    for (let r = 0; r < 3; r++) {
      const rowOff = (3 * i + r) * 6;
      A[rowOff + 0] = R[r * 3 + 0];
      A[rowOff + 1] = R[r * 3 + 1];
      A[rowOff + 2] = R[r * 3 + 2];
      A[rowOff + 3] = r === 0 ? -1 : 0;
      A[rowOff + 4] = r === 1 ? -1 : 0;
      A[rowOff + 5] = r === 2 ? -1 : 0;
      b[3 * i + r] = -p[r];
    }
  }

  // Centered rotation difference singular values (3N x 3) directly reveal rotational rank/axis degeneracy
  const D = new Float64Array(rows * 3);
  for (let i = 0; i < N; i++) {
    const R = Rmats[i];
    for (let r = 0; r < 3; r++) {
      for (let c = 0; c < 3; c++) {
        D[(3 * i + r) * 3 + c] = R[r * 3 + c] - Rmean[r * 3 + c];
      }
    }
  }
  const svdD = oneSidedJacobiSVD(D, rows, 3);
  const sqrtN = Math.sqrt(N);
  const centeredRotationSingularValues = svdD.sigma.map((s) => s / sqrtN);

  const svd = oneSidedJacobiSVD(A, rows, 6);
  const singularValuesNormalized = svd.sigma.map((s) => s / sqrtN);
  const s1 = svd.sigma[0];
  const s6 = svd.sigma[5];
  const conditionNumber = s6 > 1e-12 ? s1 / s6 : Number.POSITIVE_INFINITY;
  const rotationSpanDeg = computeMaxRotationSpanDeg(samples);

  // Solve x = V * Sigma^+ * U^T * b
  const x = new Float64Array(6);
  const tol = s1 * 1e-10;
  for (let k = 0; k < 6; k++) {
    if (svd.sigma[k] <= tol) continue;
    let utb = 0;
    for (let r = 0; r < rows; r++) utb += svd.U[r * 6 + k] * b[r];
    const coeff = utb / svd.sigma[k];
    for (let r = 0; r < 6; r++) x[r] += coeff * svd.V[r * 6 + k];
  }

  const tipOffsetDeviceM: Vec3Tuple = [x[0], x[1], x[2]];
  const pivotPointWorldM: Vec3Tuple = [x[3], x[4], x[5]];

  const perSampleErrorsM = new Array<number>(N);
  for (let i = 0; i < N; i++) {
    const R = Rmats[i];
    const p = samples[i].positionM;
    const cx = p[0] + R[0] * x[0] + R[1] * x[1] + R[2] * x[2];
    const cy = p[1] + R[3] * x[0] + R[4] * x[1] + R[5] * x[2];
    const cz = p[2] + R[6] * x[0] + R[7] * x[1] + R[8] * x[2];
    perSampleErrorsM[i] = Math.hypot(cx - x[3], cy - x[4], cz - x[5]);
  }
  const { rmsM, p95M, maxM } = summarizeResiduals(perSampleErrorsM);

  let accepted = true;
  let reason: string | undefined;
  if (rotationSpanDeg < minRotationSpanDeg) {
    accepted = false;
    reason = `ill_conditioned_insufficient_rotation_span:${rotationSpanDeg.toFixed(1)}deg<${minRotationSpanDeg}deg`;
  } else if (centeredRotationSingularValues[2] < minCenteredSigma) {
    accepted = false;
    reason = `ill_conditioned_degenerate_rotation_axes:sigma3=${centeredRotationSingularValues[2].toFixed(4)}<${minCenteredSigma}`;
  } else if (!Number.isFinite(conditionNumber) || conditionNumber > maxConditionNumber) {
    accepted = false;
    reason = `ill_conditioned_high_condition_number:kappa=${conditionNumber.toFixed(2)}>${maxConditionNumber}`;
  } else if (options.maxAllowedRmsM !== undefined && rmsM > options.maxAllowedRmsM) {
    accepted = false;
    reason = `residual_rms_exceeded:${(rmsM * 1000).toFixed(2)}mm>${(options.maxAllowedRmsM * 1000).toFixed(2)}mm`;
  }

  return {
    accepted,
    reason,
    sampleCount: N,
    tipOffsetDeviceM,
    pivotPointWorldM,
    singularValuesNormalized,
    centeredRotationSingularValues,
    conditionNumber,
    rotationSpanDeg,
    residualRmsM: rmsM,
    residualP95M: p95M,
    residualMaxM: maxM,
    perSampleErrorsM,
    deviceFrameId,
    worldFrameId,
  };
}

/**
 * Evaluate a calibrated pivot offset `r` on held-out rotation samples.
 * By default compares against the fitted `pivotPointWorldM` (or re-estimates pivot center
 * for held-out sets collected at a separate divot location if `estimateNewPivotCenter = true`).
 */
export function evaluatePivotOnHeldOut(
  calibration: PivotCalibrationResult,
  heldOutSamples: readonly PivotPoseSample[],
  estimateNewPivotCenter = false,
): PivotHeldOutEvaluation {
  const r = calibration.tipOffsetDeviceM;
  const tips: Vec3Tuple[] = heldOutSamples.map((s) => {
    const R = quatToMat3(s.orientation);
    const p = s.positionM;
    return [
      p[0] + R[0] * r[0] + R[1] * r[1] + R[2] * r[2],
      p[1] + R[3] * r[0] + R[4] * r[1] + R[5] * r[2],
      p[2] + R[6] * r[0] + R[7] * r[1] + R[8] * r[2],
    ];
  });

  let refPivot: Vec3Tuple = [...calibration.pivotPointWorldM];
  if (estimateNewPivotCenter && tips.length > 0) {
    refPivot = [
      tips.reduce((s, t) => s + t[0], 0) / tips.length,
      tips.reduce((s, t) => s + t[1], 0) / tips.length,
      tips.reduce((s, t) => s + t[2], 0) / tips.length,
    ];
  }

  const errors = tips.map((t) => Math.hypot(t[0] - refPivot[0], t[1] - refPivot[1], t[2] - refPivot[2]));
  const { rmsM, p95M, maxM } = summarizeResiduals(errors);
  return {
    sampleCount: heldOutSamples.length,
    pivotPointUsedWorldM: refPivot,
    residualRmsM: rmsM,
    residualP95M: p95M,
    residualMaxM: maxM,
    perSampleErrorsM: errors,
  };
}

/* ------------------------------------------------------------------ Axis / Line Fixture Calibration */

function extractDirectionFromSamples(
  samples: readonly PivotPoseSample[],
  rTip: Vec3Tuple,
  worldDir?: Vec3Tuple,
): { unitDirDevice: Vec3Tuple; rmsDeg: number; maxDeg: number } | null {
  if (samples.length < 2 && !worldDir) return null;
  if (samples.length < 1) return null;

  let refWorldDir: Vec3Tuple;
  if (worldDir) {
    refWorldDir = norm3(worldDir);
  } else {
    // PCA principal line direction of tip positions `c_i = p_i + R_i * rTip`
    const pts = samples.map((s) => {
      const R = quatToMat3(s.orientation);
      return [
        s.positionM[0] + R[0] * rTip[0] + R[1] * rTip[1] + R[2] * rTip[2],
        s.positionM[1] + R[3] * rTip[0] + R[4] * rTip[1] + R[5] * rTip[2],
        s.positionM[2] + R[6] * rTip[0] + R[7] * rTip[1] + R[8] * rTip[2],
      ] as Vec3Tuple;
    });
    const mean: Vec3Tuple = [
      pts.reduce((a, p) => a + p[0], 0) / pts.length,
      pts.reduce((a, p) => a + p[1], 0) / pts.length,
      pts.reduce((a, p) => a + p[2], 0) / pts.length,
    ];
    const D = new Float64Array(pts.length * 3);
    for (let i = 0; i < pts.length; i++) {
      D[i * 3 + 0] = pts[i][0] - mean[0];
      D[i * 3 + 1] = pts[i][1] - mean[1];
      D[i * 3 + 2] = pts[i][2] - mean[2];
    }
    const svd = oneSidedJacobiSVD(D, pts.length, 3);
    if (svd.sigma[0] < 1e-4) return null;
    refWorldDir = norm3([svd.V[0 * 3 + 0], svd.V[1 * 3 + 0], svd.V[2 * 3 + 0]]);
    // Orient along end-to-start motion
    const span: Vec3Tuple = [
      pts[pts.length - 1][0] - pts[0][0],
      pts[pts.length - 1][1] - pts[0][1],
      pts[pts.length - 1][2] - pts[0][2],
    ];
    if (dot3(refWorldDir, span) < 0) {
      refWorldDir = [-refWorldDir[0], -refWorldDir[1], -refWorldDir[2]];
    }
  }

  // Transform world axis direction into device local frame: d_i = R_i^T * refWorldDir
  const localDirs: Vec3Tuple[] = samples.map((s) => {
    const R = quatToMat3(s.orientation);
    return norm3([
      R[0] * refWorldDir[0] + R[3] * refWorldDir[1] + R[6] * refWorldDir[2],
      R[1] * refWorldDir[0] + R[4] * refWorldDir[1] + R[7] * refWorldDir[2],
      R[2] * refWorldDir[0] + R[5] * refWorldDir[1] + R[8] * refWorldDir[2],
    ]);
  });

  const avg: Vec3Tuple = [
    localDirs.reduce((a, d) => a + d[0], 0),
    localDirs.reduce((a, d) => a + d[1], 0),
    localDirs.reduce((a, d) => a + d[2], 0),
  ];
  const unitDirDevice = norm3(avg);
  let sqDeg = 0;
  let maxDeg = 0;
  for (const d of localDirs) {
    const ang = (Math.acos(Math.max(-1, Math.min(1, dot3(d, unitDirDevice)))) * 180) / Math.PI;
    sqDeg += ang * ang;
    if (ang > maxDeg) maxDeg = ang;
  }
  return {
    unitDirDevice,
    rmsDeg: Math.sqrt(sqDeg / localDirs.length),
    maxDeg,
  };
}

/**
 * Calibrate probe `r_lat` (+X_probe toward indicator dot) and `r_beam` (+Y_probe into tissue)
 * directions in the device frame from line/axis fixtures, projecting onto proper SO(3).
 */
export function calibrateProbeAxes(input: ProbeAxisCalibrationInput): ProbeAxisCalibrationResult {
  const deviceFrameId = input.deviceFrameId ?? 'PHONE_CAM';
  const beamEst = extractDirectionFromSamples(
    input.beamSamples,
    input.tipOffsetDeviceM,
    input.beamDirectionWorld,
  );
  if (!beamEst) {
    const idQ: QuatTuple = [0, 0, 0, 1];
    return {
      accepted: false,
      reason: 'invalid_beam_fixture_samples',
      r_lat: [1, 0, 0],
      r_beam: [0, 1, 0],
      r_elev: [0, 0, 1],
      rotationQuatDeviceFromProbe: idQ,
      T_device_probe: {
        fromFrame: 'PROBE_FACE',
        toFrame: deviceFrameId,
        translationM: [...input.tipOffsetDeviceM],
        rotationQuat: idQ,
        determinantSign: 1,
      },
      beamAngularRmsDeg: Number.POSITIVE_INFINITY,
      beamAngularMaxDeg: Number.POSITIVE_INFINITY,
      lateralAngularRmsDeg: Number.POSITIVE_INFINITY,
      lateralAngularMaxDeg: Number.POSITIVE_INFINITY,
      orthogonalityAdjustmentDeg: 0,
    };
  }

  let latEst = input.lateralSamples?.length
    ? extractDirectionFromSamples(input.lateralSamples, input.tipOffsetDeviceM, input.lateralDirectionWorld)
    : null;
  if (!latEst) {
    // Fallback nominal lateral axis orthogonalized against calibrated beam axis
    const fallbackLat: Vec3Tuple = Math.abs(beamEst.unitDirDevice[0]) < 0.9 ? [1, 0, 0] : [0, 0, 1];
    latEst = { unitDirDevice: fallbackLat, rmsDeg: 0, maxDeg: 0 };
  }

  const rawLat = latEst.unitDirDevice;
  const rBeam = beamEst.unitDirDevice;
  const proj = dot3(rawLat, rBeam);
  const orthoRaw: Vec3Tuple = [
    rawLat[0] - proj * rBeam[0],
    rawLat[1] - proj * rBeam[1],
    rawLat[2] - proj * rBeam[2],
  ];
  const rLat = Math.hypot(orthoRaw[0], orthoRaw[1], orthoRaw[2]) > 1e-4
    ? norm3(orthoRaw)
    : norm3(cross3(rBeam, Math.abs(rBeam[2]) < 0.9 ? [0, 0, 1] : [1, 0, 0]));
  const rElev = norm3(cross3(rLat, rBeam));
  const orthogonalityAdjustmentDeg =
    (Math.acos(Math.max(-1, Math.min(1, dot3(rawLat, rLat)))) * 180) / Math.PI;

  // Build proper rotation matrix [r_lat | r_beam | r_elev] mapping PROBE_FACE -> device frame
  const basisMat = new THREE.Matrix4().makeBasis(
    new THREE.Vector3(...rLat),
    new THREE.Vector3(...rBeam),
    new THREE.Vector3(...rElev),
  );
  const q = new THREE.Quaternion().setFromRotationMatrix(basisMat).normalize();
  const quat: QuatTuple = [q.x, q.y, q.z, q.w];

  return {
    accepted: orthogonalityAdjustmentDeg < 35,
    reason: orthogonalityAdjustmentDeg >= 35 ? 'beam_and_lateral_axes_not_orthogonal' : undefined,
    r_lat: rLat,
    r_beam: rBeam,
    r_elev: rElev,
    rotationQuatDeviceFromProbe: quat,
    T_device_probe: {
      fromFrame: 'PROBE_FACE',
      toFrame: deviceFrameId,
      translationM: [...input.tipOffsetDeviceM],
      rotationQuat: quat,
      determinantSign: 1,
    },
    beamAngularRmsDeg: beamEst.rmsDeg,
    beamAngularMaxDeg: beamEst.maxDeg,
    lateralAngularRmsDeg: latEst.rmsDeg,
    lateralAngularMaxDeg: latEst.maxDeg,
    orthogonalityAdjustmentDeg,
  };
}

/* ------------------------------------------------------------------ Single-Application Extrinsic Composition */

/**
 * Compose `T_world_probe = T_world_camera * T_camera_device * T_device_probe` strictly ONCE.
 * Verifies frame chaining (`fromFrame` -> `toFrame`) so camera-to-device extrinsics cannot
 * be double-applied and pure rotation around `r` produces zero phantom tip translation.
 */
export function composeWorldToProbeTransform(
  T_world_camera: RigidTransform3D,
  T_camera_device: RigidTransform3D,
  T_device_probe: RigidTransform3D,
): RigidTransform3D {
  if (T_world_camera.fromFrame !== T_camera_device.toFrame) {
    throw new Error(
      `Frame mismatch: T_world_camera.fromFrame (${T_world_camera.fromFrame}) !== T_camera_device.toFrame (${T_camera_device.toFrame})`,
    );
  }
  if (T_camera_device.fromFrame !== T_device_probe.toFrame) {
    throw new Error(
      `Frame mismatch: T_camera_device.fromFrame (${T_camera_device.fromFrame}) !== T_device_probe.toFrame (${T_device_probe.toFrame})`,
    );
  }

  const compose = (a: RigidTransform3D, b: RigidTransform3D): RigidTransform3D => {
    const qa = new THREE.Quaternion(...a.rotationQuat).normalize();
    const qb = new THREE.Quaternion(...b.rotationQuat).normalize();
    const tb = new THREE.Vector3(...b.translationM)
      .applyQuaternion(qa)
      .add(new THREE.Vector3(...a.translationM));
    const q = qa.multiply(qb).normalize();
    return {
      fromFrame: b.fromFrame,
      toFrame: a.toFrame,
      translationM: [tb.x, tb.y, tb.z],
      rotationQuat: [q.x, q.y, q.z, q.w],
      determinantSign: ((a.determinantSign ?? 1) * (b.determinantSign ?? 1)) as 1 | -1,
    };
  };

  return compose(compose(T_world_camera, T_camera_device), T_device_probe);
}
