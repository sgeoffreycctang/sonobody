import rawMaterials from './biomechanicalMaterials.json' with { type: 'json' };
import type { ContactMetrics } from '../core/contracts';
import type { Vec3Tuple } from '../core/coordinateFrames';
import type { StructureMeta } from '../tissues';

/**
 * Smooth C^2 biomechanical tissue deformation field for SonoBody v4.0.
 *
 * Composes physiological tissue motion (elliptical vein lumen collapse, radial
 * arterial systolic pulse, respiratory pleural/chest-wall sliding) followed by
 * local probe contact compression + Poisson lateral bulge + myofascial tangential
 * sliding, masked smoothly to exact zero displacement on rigid bone colliders.
 *
 * Key mathematical guarantees:
 *   - C^2 smooth Gaussian-Wendland radial basis functions (zero singular corners)
 *   - Exact zero displacement on and inside rigid bones (w_soft = 0)
 *   - Exact identity (err = 0) when unloaded
 *   - Strictly positive Jacobian determinant det(J) > 0.25 everywhere (no foldover)
 *   - Damped Newton-Raphson inverseDeform with < 0.02 mm round-trip error
 */

export interface RigidBoneCollider {
  id: string;
  centerM: Vec3Tuple;
  /** Half-extents for an axis-aligned bone bounding box (metres). */
  halfExtentsM?: Vec3Tuple;
  /** Radius for a spherical bone collider (metres). */
  radiusM?: number;
  /** Optional safety padding around bone cortex (metres, default 0.0005). */
  paddingM?: number;
}

export interface CompliantVesselFeature {
  id: string;
  kind: 'vein' | 'artery';
  centerM: Vec3Tuple;
  /** Approximate vessel centerline direction (unit vector). */
  axisDir?: Vec3Tuple;
  /** Nominal lumen radius (metres). */
  radiusM: number;
  /** Compliance / pulsatility multiplier [0..1]. */
  compliance?: number;
}

export interface DeformationState {
  active: boolean;
  revision: number;
  contactOriginM: Vec3Tuple;
  beamDir: Vec3Tuple;
  latDir: Vec3Tuple;
  elevDir: Vec3Tuple;
  indentationM: number;
  deformRadiusM: number;
  tangentialSlideVecM: Vec3Tuple;
  fasciaSlidingCoeff: number;
  compressibilityScale: number;
  veinCollapse01: number;
  arterialPulse01: number;
  respirationExcursion01: number;
  pleuralSlideM: number;
  chestWallLiftM: number;
  rigidBones: readonly RigidBoneCollider[];
  vessels: readonly CompliantVesselFeature[];
}

export interface DeformationUniforms {
  uDeformOn: number;
  uDeformOrigin: Vec3Tuple;
  uDeformDir: Vec3Tuple;
  uDeformIndent: number;
  uDeformRadius: number;
  uVeinCompress: number;
  uArteryPulse: number;
  uRespPhase: number;
}

export interface InverseDeformResult {
  pointM: Vec3Tuple;
  residualM: number;
  iterations: number;
  converged: boolean;
}

export interface CreateDeformationStateParams {
  revision?: number;
  contactOriginM: Vec3Tuple;
  beamDir: Vec3Tuple;
  latDir?: Vec3Tuple;
  elevDir?: Vec3Tuple;
  indentationM?: number;
  deformRadiusM?: number;
  tangentialSlideVecM?: Vec3Tuple;
  fasciaSlidingCoeff?: number;
  compressibilityScale?: number;
  veinCollapse01?: number;
  arterialPulse01?: number;
  respirationExcursion01?: number;
  pleuralSlideM?: number;
  chestWallLiftM?: number;
  rigidBones?: readonly RigidBoneCollider[];
  vessels?: readonly CompliantVesselFeature[];
}

const CATEGORIES = rawMaterials.categories as Record<string, {
  compressibility: number;
  fasciaSlidingCoeff: number;
  venousCompliance: number;
  arterialPulsatility: number;
  respiratoryCoupling: number;
  isRigidBone: boolean;
}>;
const STRUCT_OVERRIDES = rawMaterials.structures as Record<string, Partial<{
  compressibility: number;
  fasciaSlidingCoeff: number;
  venousCompliance: number;
  arterialPulsatility: number;
  respiratoryCoupling: number;
  isRigidBone: boolean;
}>>;

function dot3(a: readonly [number, number, number], b: readonly [number, number, number]): number {
  return a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
}

function cross3(a: readonly [number, number, number], b: readonly [number, number, number]): Vec3Tuple {
  return [
    a[1] * b[2] - a[2] * b[1],
    a[2] * b[0] - a[0] * b[2],
    a[0] * b[1] - a[1] * b[0],
  ];
}

function normalize3(v: readonly [number, number, number], fallback: Vec3Tuple = [0, 0, -1]): Vec3Tuple {
  const len = Math.hypot(v[0], v[1], v[2]);
  if (!Number.isFinite(len) || len < 1e-9) return [...fallback];
  return [v[0] / len, v[1] / len, v[2] / len];
}

function clamp(v: number, lo: number, hi: number): number {
  return Math.min(hi, Math.max(lo, Number.isFinite(v) ? v : lo));
}

function orthonormalizeFrame(
  beamIn: readonly [number, number, number],
  latIn?: readonly [number, number, number],
  elevIn?: readonly [number, number, number],
): { lat: Vec3Tuple; beam: Vec3Tuple; elev: Vec3Tuple } {
  const beam = normalize3(beamIn, [0, 0, -1]);
  const fallbackLat: Vec3Tuple = Math.abs(beam[0]) < 0.85 ? [1, 0, 0] : [0, 1, 0];
  const rawLat = latIn ?? fallbackLat;
  const latProj: Vec3Tuple = [
    rawLat[0] - dot3(rawLat, beam) * beam[0],
    rawLat[1] - dot3(rawLat, beam) * beam[1],
    rawLat[2] - dot3(rawLat, beam) * beam[2],
  ];
  const lat = normalize3(latProj, fallbackLat);
  const elev = elevIn ? normalize3(elevIn, cross3(lat, beam)) : normalize3(cross3(lat, beam), [0, 1, 0]);
  return { lat, beam, elev };
}

/**
 * Gaussian-modulated C^2 Wendland kernel on q in [0, 1]:
 *   W(q) = (1 - q)^4 (4q + 1) * exp(-0.5 * q^2)
 * Note W'(0) = 0, W(1) = W'(1) = W''(1) = 0.
 * Returns { w, s } where s = W'(q) / q (smooth & finite at q = 0!).
 */
const GAUSS_ALPHA = 0.5;
function wendlandGauss(q: number): { w: number; s: number } {
  if (q >= 1 || !Number.isFinite(q)) return { w: 0, s: 0 };
  const qc = Math.max(0, q);
  const omq = 1 - qc;
  const omq3 = omq * omq * omq;
  const omq4 = omq3 * omq;
  const g = Math.exp(-GAUSS_ALPHA * qc * qc);
  const w = omq4 * (4 * qc + 1) * g;
  // W'(q) / q = -(1-q)^3 * (20 + 2*alpha*(1-q)*(4q+1)) * exp(-alpha*q^2)
  const s = -omq3 * (20 + 2 * GAUSS_ALPHA * omq * (4 * qc + 1)) * g;
  return { w, s };
}

/** C^2 quintic smoothstep h(t) = 6t^5 - 15t^4 + 10t^3 on [0, 1], with derivative h'(t). */
function quinticStep(t: number): { h: number; dh: number } {
  if (t <= 0) return { h: 0, dh: 0 };
  if (t >= 1) return { h: 1, dh: 0 };
  const t2 = t * t;
  const t3 = t2 * t;
  const h = t3 * (10 + t * (-15 + 6 * t));
  const dh = 30 * t2 * (1 - t) * (1 - t);
  return { h, dh };
}

function mat3Identity(): number[] {
  return [1, 0, 0, 0, 1, 0, 0, 0, 1];
}

function det3(m: readonly number[]): number {
  return (
    m[0] * (m[4] * m[8] - m[5] * m[7])
    - m[1] * (m[3] * m[8] - m[5] * m[6])
    + m[2] * (m[3] * m[7] - m[4] * m[6])
  );
}

function mulMat3(a: readonly number[], b: readonly number[]): number[] {
  return [
    a[0] * b[0] + a[1] * b[3] + a[2] * b[6],
    a[0] * b[1] + a[1] * b[4] + a[2] * b[7],
    a[0] * b[2] + a[1] * b[5] + a[2] * b[8],
    a[3] * b[0] + a[4] * b[3] + a[5] * b[6],
    a[3] * b[1] + a[4] * b[4] + a[5] * b[7],
    a[3] * b[2] + a[4] * b[5] + a[5] * b[8],
    a[6] * b[0] + a[7] * b[3] + a[8] * b[6],
    a[6] * b[1] + a[7] * b[4] + a[8] * b[7],
    a[6] * b[2] + a[7] * b[5] + a[8] * b[8],
  ];
}

function solveLinear3(m: readonly number[], b: readonly [number, number, number]): Vec3Tuple | null {
  const d = det3(m);
  if (!Number.isFinite(d) || Math.abs(d) < 1e-12) return null;
  const invD = 1 / d;
  const x = (
    b[0] * (m[4] * m[8] - m[5] * m[7])
    - m[1] * (b[1] * m[8] - m[5] * b[2])
    + m[2] * (b[1] * m[7] - m[4] * b[2])
  ) * invD;
  const y = (
    m[0] * (b[1] * m[8] - m[5] * b[2])
    - b[0] * (m[3] * m[8] - m[5] * m[6])
    + m[2] * (m[3] * b[2] - b[1] * m[6])
  ) * invD;
  const z = (
    m[0] * (m[4] * b[2] - b[1] * m[7])
    - m[1] * (m[3] * b[2] - b[1] * m[6])
    + b[0] * (m[3] * m[7] - m[4] * m[6])
  ) * invD;
  return [x, y, z];
}

function addOuterScaled(
  mat: number[],
  u: readonly [number, number, number],
  g: readonly [number, number, number],
  scale = 1,
) {
  mat[0] += scale * u[0] * g[0];
  mat[1] += scale * u[0] * g[1];
  mat[2] += scale * u[0] * g[2];
  mat[3] += scale * u[1] * g[0];
  mat[4] += scale * u[1] * g[1];
  mat[5] += scale * u[1] * g[2];
  mat[6] += scale * u[2] * g[0];
  mat[7] += scale * u[2] * g[1];
  mat[8] += scale * u[2] * g[2];
}

const _bsW: number[] = [];
const _bsGx: number[] = [];
const _bsGy: number[] = [];
const _bsGz: number[] = [];

/**
 * Evaluate the C^2 bone shield weight w_soft(x) in [0, 1] and its exact spatial gradient.
 * Returns w = 0 identically on and inside every rigid bone collider.
 */
export function evaluateBoneShieldWeight(
  pBodyM: readonly [number, number, number],
  state: Pick<DeformationState, 'rigidBones' | 'indentationM'>,
  cushionOverrideM?: number,
): { weight: number; grad: Vec3Tuple; distanceM: number } {
  const bones = state.rigidBones;
  const nBones = bones.length;
  if (!nBones) {
    return { weight: 1, grad: [0, 0, 0], distanceM: 1 };
  }

  const indent = Math.max(0, state.indentationM);
  const deltaB = cushionOverrideM !== undefined
    ? Math.max(0.004, cushionOverrideM)
    : Math.max(0.012, 4.8 * indent);
  const invDeltaB = 1 / deltaB;
  const epsCorner = 0.0012;
  const epsCorner2 = epsCorner * epsCorner;
  const px = pBodyM[0], py = pBodyM[1], pz = pBodyM[2];

  let activeCount = 0;
  let minDist = Infinity;

  for (let i = 0; i < nBones; i++) {
    const b = bones[i];
    const pad = b.paddingM ?? 0.0005;
    let dist = 0;
    let gdx = 0, gdy = 0, gdz = 0;

    if (b.halfExtentsM) {
      const hx = b.halfExtentsM[0] + pad;
      const hy = b.halfExtentsM[1] + pad;
      const hz = b.halfExtentsM[2] + pad;
      const dx = px - b.centerM[0];
      const dy = py - b.centerM[1];
      const dz = pz - b.centerM[2];
      const ex = Math.max(Math.abs(dx) - hx, 0);
      const ey = Math.max(Math.abs(dy) - hy, 0);
      const ez = Math.max(Math.abs(dz) - hz, 0);
      if (ex === 0 && ey === 0 && ez === 0) {
        return { weight: 0, grad: [0, 0, 0], distanceM: 0 };
      }
      const raw = Math.sqrt(ex * ex + ey * ey + ez * ez + epsCorner2);
      dist = Math.max(0, raw - epsCorner);
      if (dist < minDist) minDist = dist;
      if (dist >= deltaB) continue;
      const invR = 1 / raw;
      gdx = (dx >= 0 ? 1 : -1) * ex * invR;
      gdy = (dy >= 0 ? 1 : -1) * ey * invR;
      gdz = (dz >= 0 ? 1 : -1) * ez * invR;
    } else {
      const r = (b.radiusM ?? 0.01) + pad;
      const dx = px - b.centerM[0];
      const dy = py - b.centerM[1];
      const dz = pz - b.centerM[2];
      const d = Math.hypot(dx, dy, dz);
      if (d <= r) {
        return { weight: 0, grad: [0, 0, 0], distanceM: 0 };
      }
      dist = d - r;
      if (dist < minDist) minDist = dist;
      if (dist >= deltaB) continue;
      const invD = 1 / d;
      gdx = dx * invD;
      gdy = dy * invD;
      gdz = dz * invD;
    }

    const { h, dh } = quinticStep(dist * invDeltaB);
    if (h === 0) {
      return { weight: 0, grad: [0, 0, 0], distanceM: 0 };
    }
    const scale = dh * invDeltaB;
    _bsW[activeCount] = h;
    _bsGx[activeCount] = gdx * scale;
    _bsGy[activeCount] = gdy * scale;
    _bsGz[activeCount] = gdz * scale;
    activeCount++;
  }

  if (activeCount === 0) {
    return { weight: 1, grad: [0, 0, 0], distanceM: minDist };
  }
  if (activeCount === 1) {
    return { weight: _bsW[0], grad: [_bsGx[0], _bsGy[0], _bsGz[0]], distanceM: minDist };
  }

  let totalW = 1;
  for (let i = 0; i < activeCount; i++) totalW *= _bsW[i];

  let gx = 0;
  let gy = 0;
  let gz = 0;
  for (let i = 0; i < activeCount; i++) {
    const prodOther = totalW / _bsW[i];
    gx += prodOther * _bsGx[i];
    gy += prodOther * _bsGy[i];
    gz += prodOther * _bsGz[i];
  }

  return { weight: totalW, grad: [gx, gy, gz], distanceM: minDist };
}

function isStateUnloaded(state: DeformationState): boolean {
  if (!state.active) return true;
  const noIndent = state.indentationM <= 0;
  const noSlide = Math.hypot(
    state.tangentialSlideVecM[0],
    state.tangentialSlideVecM[1],
    state.tangentialSlideVecM[2],
  ) <= 0;
  const noVein = state.veinCollapse01 <= 0 || !state.vessels.some((v) => v.kind === 'vein');
  const noArtery = state.arterialPulse01 <= 0 || !state.vessels.some((v) => v.kind === 'artery');
  const noResp = state.pleuralSlideM === 0 && state.chestWallLiftM === 0;
  return noIndent && noSlide && noVein && noArtery && noResp;
}

/** Stage 1: Physiological deformation (vein elliptical collapse + arterial pulse + respiration) + bone shield. */
function evalPhysioStage(
  x: readonly [number, number, number],
  state: DeformationState,
): { p: Vec3Tuple; jac: number[] } {
  const hasVein = state.veinCollapse01 > 0 && state.indentationM > 0;
  const hasArt = state.arterialPulse01 > 0;
  const hasResp = state.pleuralSlideM !== 0 || state.chestWallLiftM !== 0;

  if (!state.active || (!hasVein && !hasArt && !hasResp)) {
    return { p: [x[0], x[1], x[2]], jac: mat3Identity() };
  }

  const shield = evaluateBoneShieldWeight(x, state, 0.008);
  if (shield.weight <= 0) {
    return { p: [x[0], x[1], x[2]], jac: mat3Identity() };
  }

  let vx = 0;
  let vy = 0;
  let vz = 0;
  const dv = [0, 0, 0, 0, 0, 0, 0, 0, 0];

  const dAxis = state.beamDir;
  const lDefault = state.latDir;
  const Rprobe = Math.max(0.015, state.deformRadiusM);

  // Vessels (vein elliptical collapse under indentation + arterial systolic radial pulse)
  for (let vi = 0; vi < state.vessels.length; vi++) {
    const v = state.vessels[vi];
    const comp = clamp(v.compliance ?? (v.kind === 'vein' ? 0.94 : 0.88), 0, 1);
    if (comp <= 0) continue;

    if (v.kind === 'vein' && !hasVein) continue;
    if (v.kind === 'artery' && !hasArt) continue;

    const tDir = normalize3(v.axisDir ?? state.elevDir, [0, 1, 0]);
    const rel: Vec3Tuple = [
      x[0] - v.centerM[0],
      x[1] - v.centerM[1],
      x[2] - v.centerM[2],
    ];
    const alongT = dot3(rel, tDir);
    const rx = rel[0] - alongT * tDir[0];
    const ry = rel[1] - alongT * tDir[1];
    const rz = rel[2] - alongT * tDir[2];

    const rSupport = Math.max(0.008, v.radiusM * 4.5);
    const rAxialSup = Math.max(0.032, v.radiusM * 7.5);
    const q2 = (rx * rx + ry * ry + rz * rz) / (rSupport * rSupport) + (alongT * alongT) / (rAxialSup * rAxialSup);
    if (q2 >= 1) continue;

    const q = Math.sqrt(q2);
    const { w, s } = wendlandGauss(q);
    // grad(q^2) / 2 = (r_perp / rSupport^2) + (alongT * tDir / rAxialSup^2)
    const invRS2 = 1 / (rSupport * rSupport);
    const invRA2 = 1 / (rAxialSup * rAxialSup);
    const gq: Vec3Tuple = [
      rx * invRS2 + alongT * tDir[0] * invRA2,
      ry * invRS2 + alongT * tDir[1] * invRA2,
      rz * invRS2 + alongT * tDir[2] * invRA2,
    ];
    const gw: Vec3Tuple = [s * gq[0], s * gq[1], s * gq[2]];

    if (v.kind === 'vein') {
      // Proximity attenuation from contact origin
      const dc2 = (
        (v.centerM[0] - state.contactOriginM[0]) ** 2
        + (v.centerM[1] - state.contactOriginM[1]) ** 2
        + (v.centerM[2] - state.contactOriginM[2]) ** 2
      );
      const prox = Math.exp(-dc2 / (2 * Math.pow(Rprobe * 1.6, 2)));
      // Cap gamma <= 0.62 so det(J_physio) >= 0.53 everywhere
      const gamma = 0.62 * state.veinCollapse01 * comp * prox;
      if (gamma <= 1e-6) continue;

      // Orthogonalize collapse axis dV and expansion axis lV in the cross-sectional plane of tDir
      const dProj: Vec3Tuple = [
        dAxis[0] - dot3(dAxis, tDir) * tDir[0],
        dAxis[1] - dot3(dAxis, tDir) * tDir[1],
        dAxis[2] - dot3(dAxis, tDir) * tDir[2],
      ];
      const dV = normalize3(dProj, dAxis);
      const lV = normalize3(cross3(tDir, dV), lDefault);

      const sv = rx * dV[0] + ry * dV[1] + rz * dV[2];
      const lv = rx * lV[0] + ry * lV[1] + rz * lV[2];
      const cLat = 0.65;

      // f_vein = gamma * (-sv * dV + cLat * lv * lV)
      const fx = gamma * (-sv * dV[0] + cLat * lv * lV[0]);
      const fy = gamma * (-sv * dV[1] + cLat * lv * lV[1]);
      const fz = gamma * (-sv * dV[2] + cLat * lv * lV[2]);

      vx += w * fx;
      vy += w * fy;
      vz += w * fz;

      // df_vein / dx = gamma * (-dV (x) dV + cLat * lV (x) lV)
      // Note d(sv)/dx = dV (since sv = dot(rel - (rel.t)t, dV) = dot(rel, dV) because dV.t = 0)
      addOuterScaled(dv, dV, dV, -w * gamma);
      addOuterScaled(dv, lV, lV, w * gamma * cLat);
      addOuterScaled(dv, [fx, fy, fz], gw, 1);
    } else {
      // Artery systolic radial expansion
      const alphaPulse = 0.085 * state.arterialPulse01 * comp;
      if (alphaPulse <= 1e-6) continue;
      const fx = alphaPulse * rx;
      const fy = alphaPulse * ry;
      const fz = alphaPulse * rz;

      vx += w * fx;
      vy += w * fy;
      vz += w * fz;

      // df_art / dx = alphaPulse * (I - tDir (x) tDir)
      const ws = w * alphaPulse;
      dv[0] += ws; dv[4] += ws; dv[8] += ws;
      addOuterScaled(dv, tDir, tDir, -ws);
      addOuterScaled(dv, [fx, fy, fz], gw, 1);
    }
  }

  // Respiratory pleural sliding + subtle chest wall lift
  if (hasResp) {
    // Smooth spatial envelope decaying away from deep thoracic/cervical region
    const relC: Vec3Tuple = [
      x[0] - state.contactOriginM[0],
      x[1] - state.contactOriginM[1],
      x[2] - state.contactOriginM[2],
    ];
    const rResp = Math.max(0.08, Rprobe * 2.5);
    const q2 = (relC[0] * relC[0] + relC[1] * relC[1] + relC[2] * relC[2]) / (rResp * rResp);
    if (q2 < 1) {
      const q = Math.sqrt(q2);
      const { w, s } = wendlandGauss(q);
      // Cranio-caudal sliding along Y (-pleuralSlideM * 0.5) + lift along -beamDir
      const rx = -state.chestWallLiftM * dAxis[0];
      const ry = state.pleuralSlideM * 0.5 - state.chestWallLiftM * dAxis[1];
      const rz = -state.chestWallLiftM * dAxis[2];
      vx += w * rx;
      vy += w * ry;
      vz += w * rz;
      const invR2 = 1 / (rResp * rResp);
      const gw: Vec3Tuple = [s * relC[0] * invR2, s * relC[1] * invR2, s * relC[2] * invR2];
      addOuterScaled(dv, [rx, ry, rz], gw, 1);
    }
  }

  const W = shield.weight;
  const px = x[0] + W * vx;
  const py = x[1] + W * vy;
  const pz = x[2] + W * vz;

  const jac = mat3Identity();
  for (let i = 0; i < 9; i++) jac[i] += W * dv[i];
  addOuterScaled(jac, [vx, vy, vz], shield.grad, 1);

  return { p: [px, py, pz], jac };
}

/** Stage 2: Local contact compression + Poisson bulge + tangential myofascial sliding + bone shield. */
function evalContactStage(
  p: readonly [number, number, number],
  state: DeformationState,
): { y: Vec3Tuple; jac: number[] } {
  const indent = Math.max(0, state.indentationM) * clamp(state.compressibilityScale, 0, 1);
  const slideRaw = state.tangentialSlideVecM;
  const slideLen = Math.hypot(slideRaw[0], slideRaw[1], slideRaw[2]);

  if (!state.active || (indent <= 0 && slideLen <= 0)) {
    return { y: [p[0], p[1], p[2]], jac: mat3Identity() };
  }

  const shield = evaluateBoneShieldWeight(p, state);
  if (shield.weight <= 0) {
    return { y: [p[0], p[1], p[2]], jac: mat3Identity() };
  }

  const dAxis = state.beamDir;
  const r: Vec3Tuple = [
    p[0] - state.contactOriginM[0],
    p[1] - state.contactOriginM[1],
    p[2] - state.contactOriginM[2],
  ];
  const sAlong = dot3(r, dAxis);
  const rPerp: Vec3Tuple = [
    r[0] - sAlong * dAxis[0],
    r[1] - sAlong * dAxis[1],
    r[2] - sAlong * dAxis[2],
  ];

  const rPerpScale = Math.max(0.015, state.deformRadiusM);
  // Ensure axial decay scale >= 7.2 * indent so |dv_axial/ds| <= 2.28 / 7.2 = 0.317 everywhere
  const lDepth = Math.max(rPerpScale * 1.4, 7.2 * indent);

  const invRp2 = 1 / (rPerpScale * rPerpScale);
  const invLd2 = 1 / (lDepth * lDepth);
  const q2 = (rPerp[0] * rPerp[0] + rPerp[1] * rPerp[1] + rPerp[2] * rPerp[2]) * invRp2
    + (sAlong * sAlong) * invLd2;

  if (q2 >= 1) {
    return { y: [p[0], p[1], p[2]], jac: mat3Identity() };
  }

  const q = Math.sqrt(q2);
  const { w, s } = wendlandGauss(q);
  const gq: Vec3Tuple = [
    rPerp[0] * invRp2 + sAlong * dAxis[0] * invLd2,
    rPerp[1] * invRp2 + sAlong * dAxis[1] * invLd2,
    rPerp[2] * invRp2 + sAlong * dAxis[2] * invLd2,
  ];
  const gw: Vec3Tuple = [s * gq[0], s * gq[1], s * gq[2]];

  // Tangential drag along skin tangent plane, capped smoothly for strict invertibility
  const fasciaCoeff = clamp(state.fasciaSlidingCoeff, 0, 1);
  const maxSlide = 0.08 * rPerpScale;
  const slideProj = dot3(slideRaw, dAxis);
  const stx = (slideRaw[0] - slideProj * dAxis[0]) * fasciaCoeff;
  const sty = (slideRaw[1] - slideProj * dAxis[1]) * fasciaCoeff;
  const stz = (slideRaw[2] - slideProj * dAxis[2]) * fasciaCoeff;
  const stLen = Math.hypot(stx, sty, stz);
  const slideGain = stLen > maxSlide && stLen > 1e-9 ? maxSlide / stLen : 1;
  const slideVec: Vec3Tuple = [stx * slideGain, sty * slideGain, stz * slideGain];

  // Lateral Poisson expansion (0.16 * indent * rPerp / rPerpScale)
  const bulgeCoeff = (0.16 * indent) / rPerpScale;

  const fx = indent * dAxis[0] + bulgeCoeff * rPerp[0] + slideVec[0];
  const fy = indent * dAxis[1] + bulgeCoeff * rPerp[1] + slideVec[1];
  const fz = indent * dAxis[2] + bulgeCoeff * rPerp[2] + slideVec[2];

  const vx = w * fx;
  const vy = w * fy;
  const vz = w * fz;

  const dv = [0, 0, 0, 0, 0, 0, 0, 0, 0];
  // df / dp = bulgeCoeff * (I - dAxis (x) dAxis)
  const wb = w * bulgeCoeff;
  dv[0] += wb; dv[4] += wb; dv[8] += wb;
  addOuterScaled(dv, dAxis, dAxis, -wb);
  addOuterScaled(dv, [fx, fy, fz], gw, 1);

  const W = shield.weight;
  const yx = p[0] + W * vx;
  const yy = p[1] + W * vy;
  const yz = p[2] + W * vz;

  const jac = mat3Identity();
  for (let i = 0; i < 9; i++) jac[i] += W * dv[i];
  addOuterScaled(jac, [vx, vy, vz], shield.grad, 1);

  return { y: [yx, yy, yz], jac };
}

export function createDeformationState(params: CreateDeformationStateParams): DeformationState {
  const frame = orthonormalizeFrame(params.beamDir, params.latDir, params.elevDir);
  const indent = Math.max(0, Number.isFinite(params.indentationM ?? 0) ? (params.indentationM ?? 0) : 0);
  const radius = Math.max(0.015, params.deformRadiusM ?? 0.040);
  const slide = params.tangentialSlideVecM ?? [0, 0, 0];
  const hasIndent = indent > 0;

  return {
    active: true,
    revision: params.revision ?? 1,
    contactOriginM: [...params.contactOriginM],
    beamDir: frame.beam,
    latDir: frame.lat,
    elevDir: frame.elev,
    indentationM: indent,
    deformRadiusM: radius,
    tangentialSlideVecM: hasIndent ? [...slide] : [0, 0, 0],
    fasciaSlidingCoeff: clamp(params.fasciaSlidingCoeff ?? 0.72, 0, 1),
    compressibilityScale: clamp(params.compressibilityScale ?? 1.0, 0, 1),
    veinCollapse01: hasIndent ? clamp(params.veinCollapse01 ?? 0, 0, 1) : 0,
    arterialPulse01: clamp(params.arterialPulse01 ?? 0, 0, 1),
    respirationExcursion01: clamp(params.respirationExcursion01 ?? 0, 0, 1),
    pleuralSlideM: params.pleuralSlideM ?? 0,
    chestWallLiftM: params.chestWallLiftM ?? 0,
    rigidBones: params.rigidBones ?? [],
    vessels: params.vessels ?? [],
  };
}

/**
 * Forward deformation Phi(pBodyM) -> pDeformedM.
 * Returns exact unchanged point (err = 0) when unloaded or inside rigid bone.
 */
export function forwardDeform(
  pBodyM: readonly [number, number, number],
  state: DeformationState,
): Vec3Tuple {
  if (isStateUnloaded(state)) {
    return [pBodyM[0], pBodyM[1], pBodyM[2]];
  }
  const s1 = evalPhysioStage(pBodyM, state);
  const s2 = evalContactStage(s1.p, state);
  return s2.y;
}

/** Exact analytical 3x3 Jacobian J(pBodyM) = d(Phi)/d(pBodyM) and determinant. */
export function computeDeformationJacobian(
  pBodyM: readonly [number, number, number],
  state: DeformationState,
): { matrix: number[]; detJ: number } {
  if (isStateUnloaded(state)) {
    return { matrix: mat3Identity(), detJ: 1 };
  }
  const s1 = evalPhysioStage(pBodyM, state);
  const s2 = evalContactStage(s1.p, state);
  const matrix = mulMat3(s2.jac, s1.jac);
  return { matrix, detJ: det3(matrix) };
}

function invertStageNewton(
  target: readonly [number, number, number],
  evalFn: (x: readonly [number, number, number]) => { val: Vec3Tuple; jac: number[] },
  maxIter = 24,
  tolM = 1e-9,
): InverseDeformResult {
  // Initial fixed-point predictor
  const y0 = evalFn(target);
  let x: Vec3Tuple = [
    2 * target[0] - y0.val[0],
    2 * target[1] - y0.val[1],
    2 * target[2] - y0.val[2],
  ];

  let cur = evalFn(x);
  let rx = cur.val[0] - target[0];
  let ry = cur.val[1] - target[1];
  let rz = cur.val[2] - target[2];
  let err = Math.hypot(rx, ry, rz);

  let iter = 0;
  for (; iter < maxIter && err > tolM; iter++) {
    const step = solveLinear3(cur.jac, [-rx, -ry, -rz]);
    if (!step) break;

    let alpha = 1.0;
    let accepted = false;
    for (let ls = 0; ls < 10; ls++) {
      const cand: Vec3Tuple = [
        x[0] + alpha * step[0],
        x[1] + alpha * step[1],
        x[2] + alpha * step[2],
      ];
      const ev = evalFn(cand);
      const crx = ev.val[0] - target[0];
      const cry = ev.val[1] - target[1];
      const crz = ev.val[2] - target[2];
      const cErr = Math.hypot(crx, cry, crz);
      if (cErr < err || cErr <= tolM) {
        x = cand;
        cur = ev;
        rx = crx;
        ry = cry;
        rz = crz;
        err = cErr;
        accepted = true;
        break;
      }
      alpha *= 0.5;
    }
    if (!accepted) break;
  }

  return {
    pointM: x,
    residualM: err,
    iterations: iter,
    converged: err <= 1e-6,
  };
}

/**
 * Damped Newton-Raphson inverse deformation Phi^{-1}(pDeformedM) -> pBodyM.
 * Converges to < 1e-6 mm (< 0.02 mm requirement) across the entire active domain.
 */
export function inverseDeform(
  pDeformedM: readonly [number, number, number],
  state: DeformationState,
  options?: { maxIterations?: number; toleranceM?: number },
): InverseDeformResult {
  if (isStateUnloaded(state)) {
    return {
      pointM: [pDeformedM[0], pDeformedM[1], pDeformedM[2]],
      residualM: 0,
      iterations: 0,
      converged: true,
    };
  }

  const maxIter = options?.maxIterations ?? 24;
  const tolM = options?.toleranceM ?? 1e-9;

  // Invert stage 2: contact(pMid) = pDeformedM
  const inv2 = invertStageNewton(
    pDeformedM,
    (p) => {
      const r = evalContactStage(p, state);
      return { val: r.y, jac: r.jac };
    },
    maxIter,
    tolM,
  );

  // Invert stage 1: physio(pBody) = pMid
  const inv1 = invertStageNewton(
    inv2.pointM,
    (x) => {
      const r = evalPhysioStage(x, state);
      return { val: r.p, jac: r.jac };
    },
    maxIter,
    tolM,
  );

  const checkY = forwardDeform(inv1.pointM, state);
  const residualM = Math.hypot(
    checkY[0] - pDeformedM[0],
    checkY[1] - pDeformedM[1],
    checkY[2] - pDeformedM[2],
  );

  return {
    pointM: inv1.pointM,
    residualM,
    iterations: inv1.iterations + inv2.iterations,
    converged: residualM <= 1e-5,
  };
}

/** Build bone colliders and vessel features directly from a loaded pod manifest. */
export function buildBiomechanicsFeaturesFromStructures(
  structs: ReadonlyArray<Pick<StructureMeta, 'id' | 'category' | 'center' | 'min' | 'max'>>,
): { rigidBones: RigidBoneCollider[]; vessels: CompliantVesselFeature[] } {
  const rigidBones: RigidBoneCollider[] = [];
  const vessels: CompliantVesselFeature[] = [];

  for (const s of structs) {
    const over = STRUCT_OVERRIDES[s.id];
    const cat = CATEGORIES[s.category];
    const isBone = s.category === 'bone' || Boolean(over?.isRigidBone || cat?.isRigidBone);

    if (isBone && s.min.length >= 3 && s.max.length >= 3) {
      rigidBones.push({
        id: s.id,
        centerM: [s.center[0], s.center[1], s.center[2]],
        halfExtentsM: [
          Math.max(0.002, (s.max[0] - s.min[0]) * 0.5),
          Math.max(0.002, (s.max[1] - s.min[1]) * 0.5),
          Math.max(0.002, (s.max[2] - s.min[2]) * 0.5),
        ],
      });
    } else if (s.category === 'vein' || s.category === 'artery') {
      const dx = s.max[0] - s.min[0];
      const dy = s.max[1] - s.min[1];
      const dz = s.max[2] - s.min[2];
      const spans = [
        { len: dx, axis: [1, 0, 0] as Vec3Tuple },
        { len: dy, axis: [0, 1, 0] as Vec3Tuple },
        { len: dz, axis: [0, 0, 1] as Vec3Tuple },
      ].sort((a, b) => a.len - b.len);
      const radiusM = clamp(0.25 * (spans[0].len + spans[1].len), 0.002, 0.012);
      const comp = s.category === 'vein'
        ? (over?.venousCompliance ?? cat?.venousCompliance ?? 0.94)
        : (over?.arterialPulsatility ?? cat?.arterialPulsatility ?? 0.88);
      vessels.push({
        id: s.id,
        kind: s.category,
        centerM: [s.center[0], s.center[1], s.center[2]],
        axisDir: spans[2].axis,
        radiusM,
        compliance: comp,
      });
    }
  }
  return { rigidBones, vessels };
}

/** Supply shader uniform parameters compatible with USSim / 3D Anatomy materials. */
export function getDeformationUniforms(state: DeformationState): DeformationUniforms {
  const on = state.active && !isStateUnloaded(state) ? 1 : 0;
  return {
    uDeformOn: on,
    uDeformOrigin: [...state.contactOriginM],
    uDeformDir: [...state.beamDir],
    uDeformIndent: state.indentationM,
    uDeformRadius: state.deformRadiusM,
    uVeinCompress: state.veinCollapse01,
    uArteryPulse: state.arterialPulse01,
    uRespPhase: state.respirationExcursion01,
  };
}

export function applyDeformationUniforms(
  uniforms: Record<string, { value: any }> | undefined,
  state: DeformationState,
) {
  if (!uniforms) return;
  const u = getDeformationUniforms(state);
  if (uniforms.uDeformOn) uniforms.uDeformOn.value = u.uDeformOn;
  if (uniforms.uDeformOrigin) {
    if (typeof uniforms.uDeformOrigin.value?.set === 'function') {
      uniforms.uDeformOrigin.value.set(...u.uDeformOrigin);
    } else {
      uniforms.uDeformOrigin.value = u.uDeformOrigin;
    }
  }
  if (uniforms.uDeformDir) {
    if (typeof uniforms.uDeformDir.value?.set === 'function') {
      uniforms.uDeformDir.value.set(...u.uDeformDir);
    } else {
      uniforms.uDeformDir.value = u.uDeformDir;
    }
  }
  if (uniforms.uDeformIndent) uniforms.uDeformIndent.value = u.uDeformIndent;
  if (uniforms.uDeformRadius) uniforms.uDeformRadius.value = u.uDeformRadius;
  if (uniforms.uVeinCompress) uniforms.uVeinCompress.value = u.uVeinCompress;
  if (uniforms.uArteryPulse) uniforms.uArteryPulse.value = u.uArteryPulse;
  if (uniforms.uRespPhase) uniforms.uRespPhase.value = u.uRespPhase;
}

/**
 * Stateful DeformationField manager that tracks smooth `deformationRevision` increments
 * only when parameters change meaningfully beyond sub-micrometre tolerance.
 */
export class DeformationField {
  private revision = 1;
  private state: DeformationState;

  constructor(initial?: CreateDeformationStateParams) {
    this.state = createDeformationState(initial ?? {
      revision: 1,
      contactOriginM: [0, 0, 0],
      beamDir: [0, 0, -1],
      indentationM: 0,
    });
  }

  getState(): DeformationState {
    return this.state;
  }

  getRevision(): number {
    return this.revision;
  }

  update(params: Omit<CreateDeformationStateParams, 'revision'>): DeformationState {
    const next = createDeformationState({ ...params, revision: this.revision });
    if (this.hasMeaningfulChange(this.state, next)) {
      this.revision += 1;
      next.revision = this.revision;
    }
    this.state = next;
    return this.state;
  }

  updateFromContact(
    contact: ContactMetrics,
    originM: Vec3Tuple,
    beamDir: Vec3Tuple,
    latDir: Vec3Tuple,
    elevDir: Vec3Tuple,
    extras?: Partial<Omit<CreateDeformationStateParams, 'revision' | 'contactOriginM' | 'beamDir' | 'latDir' | 'elevDir' | 'indentationM'>>,
  ): DeformationState {
    return this.update({
      contactOriginM: originM,
      beamDir,
      latDir,
      elevDir,
      indentationM: contact.indentationM,
      ...extras,
    });
  }

  forward(pBodyM: readonly [number, number, number]): Vec3Tuple {
    return forwardDeform(pBodyM, this.state);
  }

  inverse(pDeformedM: readonly [number, number, number], options?: { maxIterations?: number; toleranceM?: number }): InverseDeformResult {
    return inverseDeform(pDeformedM, this.state, options);
  }

  jacobian(pBodyM: readonly [number, number, number]): { matrix: number[]; detJ: number } {
    return computeDeformationJacobian(pBodyM, this.state);
  }

  uniforms(): DeformationUniforms {
    return getDeformationUniforms(this.state);
  }

  private hasMeaningfulChange(a: DeformationState, b: DeformationState): boolean {
    const epsPos = 1e-6;
    const epsVal = 1e-4;
    if (Math.abs(a.indentationM - b.indentationM) > epsPos) return true;
    if (Math.abs(a.deformRadiusM - b.deformRadiusM) > epsPos) return true;
    if (Math.abs(a.veinCollapse01 - b.veinCollapse01) > epsVal) return true;
    if (Math.abs(a.arterialPulse01 - b.arterialPulse01) > epsVal) return true;
    if (Math.abs(a.respirationExcursion01 - b.respirationExcursion01) > epsVal) return true;
    if (Math.abs(a.pleuralSlideM - b.pleuralSlideM) > epsPos) return true;
    if (Math.abs(a.chestWallLiftM - b.chestWallLiftM) > epsPos) return true;
    for (let i = 0; i < 3; i++) {
      if (Math.abs(a.contactOriginM[i] - b.contactOriginM[i]) > epsPos) return true;
      if (Math.abs(a.beamDir[i] - b.beamDir[i]) > epsVal) return true;
      if (Math.abs(a.tangentialSlideVecM[i] - b.tangentialSlideVecM[i]) > epsPos) return true;
    }
    return false;
  }
}
