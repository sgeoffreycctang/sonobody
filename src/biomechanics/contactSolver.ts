import * as THREE from 'three';
import type { ContactMetrics, ContactState, TransducerProfile } from '../core/contracts';
import type { Vec3Tuple } from '../core/coordinateFrames';
import type { ProbeSpec } from '../usSim';

export interface SkinSurfaceSample {
  hit: boolean;
  pointM: Vec3Tuple;
  outwardNormal: Vec3Tuple;
  /** Positive when probe sample point is pressed inside skin tissue; negative in air gap. */
  signedDistanceM: number;
}

export type SkinSurfaceSampler = (
  samplePointM: readonly [number, number, number],
  beamDir: readonly [number, number, number],
) => SkinSurfaceSample | null;

export interface FootprintDimensions {
  kind: 'convex' | 'linear' | 'hockey';
  apertureWidthM: number;
  elevationApertureM: number;
  radiusOfCurvatureM: number;
  sectorHalfAngleRad: number;
}

export interface ContactSolverInput {
  /** Active transducer face center in body/world coordinates (metres). */
  faceOriginM: Vec3Tuple;
  /** Probe lateral axis (+X_probe toward indicator dot). */
  latDir: Vec3Tuple;
  /** Probe central beam axis (+Y_probe into tissue). */
  beamDir: Vec3Tuple;
  /** Optional probe elevation axis (lat x beam). Computed automatically if omitted. */
  elevDir?: Vec3Tuple;
  transducer: FootprintDimensions | TransducerProfile | ProbeSpec;
  skinSampler: SkinSurfaceSampler;
  /** Optional lateral/elevation sample counts (default 20 x 5). */
  lateralSamples?: number;
  elevationSamples?: number;
  /** Acoustic coupling gel film allowance (m, default 0.0004 m = 0.4 mm). */
  gelFilmM?: number;
  /** Previous contact snapshot for state transitions (LIFT_OFF) & tangentialSlideM. */
  previous?: {
    state: ContactState;
    contactPointM: Vec3Tuple;
  } | null;
}

export interface ExtendedContactMetrics extends ContactMetrics {
  /** Per-beamline coupling fraction [0..1] across lateral samples (length = lateralSamples). */
  beamlineContact: number[];
  /** Average contact point on skin surface (metres). */
  centerPointM: Vec3Tuple;
  /** Average outward skin normal across footprint. */
  averageNormal: Vec3Tuple;
  /** Out-of-plane fan tilt angle relative to skin surface tangent (deg). */
  outOfPlaneTiltDeg: number;
  /** Mean positive geometric indentation across contacting samples (metres). */
  meanPositiveIndentationM: number;
  /** Total footprint grid samples evaluated. */
  sampledPointsCount: number;
}

const RAD_TO_DEG = 180 / Math.PI;

function dot3(a: readonly [number, number, number], b: readonly [number, number, number]): number {
  return a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
}

function normalize3(v: readonly [number, number, number], fallback: Vec3Tuple = [0, 0, 1]): Vec3Tuple {
  const len = Math.hypot(v[0], v[1], v[2]);
  if (!Number.isFinite(len) || len < 1e-9) return [...fallback];
  return [v[0] / len, v[1] / len, v[2] / len];
}

function cross3(a: readonly [number, number, number], b: readonly [number, number, number]): Vec3Tuple {
  return [
    a[1] * b[2] - a[2] * b[1],
    a[2] * b[0] - a[0] * b[2],
    a[0] * b[1] - a[1] * b[0],
  ];
}

function clamp(v: number, lo: number, hi: number): number {
  return Math.min(hi, Math.max(lo, Number.isFinite(v) ? v : lo));
}

function smoothstep(edge0: number, edge1: number, x: number): number {
  const span = edge1 - edge0;
  if (Math.abs(span) < 1e-12) return x >= edge1 ? 1 : 0;
  const t = clamp((x - edge0) / span, 0, 1);
  return t * t * (3 - 2 * t);
}

export function extractFootprintDimensions(
  spec: FootprintDimensions | TransducerProfile | ProbeSpec,
): FootprintDimensions {
  if ('id' in spec && 'apertureWidthM' in spec && 'elevationApertureM' in spec) {
    return {
      kind: spec.id === 'convex' ? 'convex' : (spec.id === 'hockey' ? 'hockey' : 'linear'),
      apertureWidthM: spec.apertureWidthM,
      elevationApertureM: spec.elevationApertureM,
      radiusOfCurvatureM: spec.radiusOfCurvatureM,
      sectorHalfAngleRad: spec.sectorHalfAngleRad,
    };
  }
  if ('apertureWidthM' in spec && 'elevationApertureM' in spec && 'radiusOfCurvatureM' in spec) {
    return spec;
  }
  const ps = spec as ProbeSpec;
  const isConvex = ps.kind === 'convex';
  const isHockey = !isConvex && ps.width < 0.04;
  return {
    kind: isConvex ? 'convex' : (isHockey ? 'hockey' : 'linear'),
    apertureWidthM: isConvex ? 2 * ps.radius * Math.sin(ps.thetaMax) : ps.width,
    elevationApertureM: isConvex ? 0.014 : (isHockey ? 0.008 : 0.010),
    radiusOfCurvatureM: isConvex ? ps.radius : 0,
    sectorHalfAngleRad: isConvex ? ps.thetaMax : 0,
  };
}

/** Create an analytical planar skin surface sampler for tests and idealized phantoms. */
export function createPlaneSkinSampler(
  surfacePointM: Vec3Tuple,
  outwardNormal: Vec3Tuple,
): SkinSurfaceSampler {
  const n = normalize3(outwardNormal, [0, 0, 1]);
  return (samplePt) => {
    const dx = samplePt[0] - surfacePointM[0];
    const dy = samplePt[1] - surfacePointM[1];
    const dz = samplePt[2] - surfacePointM[2];
    const heightAbove = dx * n[0] + dy * n[1] + dz * n[2];
    const proj: Vec3Tuple = [
      samplePt[0] - heightAbove * n[0],
      samplePt[1] - heightAbove * n[1],
      samplePt[2] - heightAbove * n[2],
    ];
    return {
      hit: true,
      pointM: proj,
      outwardNormal: n,
      signedDistanceM: -heightAbove,
    };
  };
}

/**
 * Create an analytical cylindrical/spherical curved skin surface sampler
 * (useful for testing partial contact of flat linear probes on curved necks/limbs).
 */
export function createCurvedSkinSampler(
  centerM: Vec3Tuple,
  radiusM: number,
  cylinderAxis?: Vec3Tuple,
): SkinSurfaceSampler {
  const R = Math.max(0.01, radiusM);
  const axis = cylinderAxis ? normalize3(cylinderAxis, [0, 1, 0]) : null;
  return (samplePt) => {
    let rel: Vec3Tuple = [
      samplePt[0] - centerM[0],
      samplePt[1] - centerM[1],
      samplePt[2] - centerM[2],
    ];
    if (axis) {
      const along = dot3(rel, axis);
      rel = [
        rel[0] - along * axis[0],
        rel[1] - along * axis[1],
        rel[2] - along * axis[2],
      ];
    }
    const dist = Math.hypot(rel[0], rel[1], rel[2]);
    const n: Vec3Tuple = dist > 1e-7
      ? [rel[0] / dist, rel[1] / dist, rel[2] / dist]
      : [0, 0, 1];
    const surfacePt: Vec3Tuple = [
      samplePt[0] + (R - dist) * n[0],
      samplePt[1] + (R - dist) * n[1],
      samplePt[2] + (R - dist) * n[2],
    ];
    return {
      hit: true,
      pointM: surfacePt,
      outwardNormal: n,
      signedDistanceM: R - dist,
    };
  };
}

/** Create a Three.js mesh raycaster skin sampler with smooth barycentric normals. */
export function createMeshSkinSampler(
  skinObject: THREE.Object3D,
  fallbackNormal: Vec3Tuple = [0, 0, 1],
): SkinSurfaceSampler {
  const rc = new THREE.Raycaster();
  const origin = new THREE.Vector3();
  const dir = new THREE.Vector3();
  const invMat = new THREE.Matrix4();
  const normMat = new THREE.Matrix3();
  const va = new THREE.Vector3();
  const vb = new THREE.Vector3();
  const vc = new THREE.Vector3();
  const na = new THREE.Vector3();
  const nb = new THREE.Vector3();
  const nc = new THREE.Vector3();
  const lp = new THREE.Vector3();
  const bary = new THREE.Vector3();
  const outN = new THREE.Vector3();
  const rayBack = 0.08;

  return (samplePt, beamDir) => {
    const b = normalize3(beamDir, [0, 0, -1]);
    dir.set(b[0], b[1], b[2]);
    origin.set(
      samplePt[0] - b[0] * rayBack,
      samplePt[1] - b[1] * rayBack,
      samplePt[2] - b[2] * rayBack,
    );
    rc.set(origin, dir);
    rc.near = 0;
    rc.far = 0.25;
    const hits = rc.intersectObject(skinObject, true);
    if (!hits.length) {
      return {
        hit: false,
        pointM: [...samplePt],
        outwardNormal: normalize3(fallbackNormal),
        signedDistanceM: -0.05,
      };
    }

    let best = hits[0];
    let bestDelta = Math.abs(hits[0].distance - rayBack);
    for (let i = 1; i < hits.length; i++) {
      const d = Math.abs(hits[i].distance - rayBack);
      if (d < bestDelta) {
        best = hits[i];
        bestDelta = d;
      }
    }

    const mesh = best.object as THREE.Mesh;
    const geom = mesh.geometry;
    const pos = geom?.attributes?.position;
    const norm = geom?.attributes?.normal;
    if (best.face && pos && norm) {
      va.fromBufferAttribute(pos, best.face.a);
      vb.fromBufferAttribute(pos, best.face.b);
      vc.fromBufferAttribute(pos, best.face.c);
      invMat.copy(mesh.matrixWorld).invert();
      lp.copy(best.point).applyMatrix4(invMat);
      THREE.Triangle.getBarycoord(lp, va, vb, vc, bary);
      na.fromBufferAttribute(norm, best.face.a);
      nb.fromBufferAttribute(norm, best.face.b);
      nc.fromBufferAttribute(norm, best.face.c);
      outN.set(0, 0, 0)
        .addScaledVector(na, bary.x)
        .addScaledVector(nb, bary.y)
        .addScaledVector(nc, bary.z);
      normMat.getNormalMatrix(mesh.matrixWorld);
      outN.applyMatrix3(normMat).normalize();
    } else if (best.face) {
      normMat.getNormalMatrix(mesh.matrixWorld);
      outN.copy(best.face.normal).applyMatrix3(normMat).normalize();
    } else {
      outN.set(-b[0], -b[1], -b[2]);
    }
    if (outN.lengthSq() < 1e-6) outN.set(-b[0], -b[1], -b[2]);
    if (outN.dot(dir) > 0) outN.negate();

    const nTuple: Vec3Tuple = [outN.x, outN.y, outN.z];
    const signedDist = (best.point.x - samplePt[0]) * nTuple[0]
      + (best.point.y - samplePt[1]) * nTuple[1]
      + (best.point.z - samplePt[2]) * nTuple[2];

    return {
      hit: true,
      pointM: [best.point.x, best.point.y, best.point.z],
      outwardNormal: nTuple,
      signedDistanceM: signedDist,
    };
  };
}

/**
 * Stateless finite-footprint contact solver.
 * Evaluates discrete beamlines across lateral width & elevation against skin surface/normal,
 * producing purely geometric ContactMetrics (never claiming Newtons from pose).
 */
export function solveFootprintContact(input: ContactSolverInput): ExtendedContactMetrics {
  const fp = extractFootprintDimensions(input.transducer);
  const beam = normalize3(input.beamDir, [0, 0, -1]);
  const latRaw = input.latDir;
  const latProj: Vec3Tuple = [
    latRaw[0] - dot3(latRaw, beam) * beam[0],
    latRaw[1] - dot3(latRaw, beam) * beam[1],
    latRaw[2] - dot3(latRaw, beam) * beam[2],
  ];
  const lat = normalize3(latProj, [1, 0, 0]);
  const elev = input.elevDir
    ? normalize3(input.elevDir, cross3(lat, beam))
    : normalize3(cross3(lat, beam), [0, 1, 0]);

  const nLat = Math.max(4, Math.floor(input.lateralSamples ?? 20));
  const nElev = Math.max(1, Math.floor(input.elevationSamples ?? 5));
  const gelFilmM = Math.max(0.0, input.gelFilmM ?? 0.0004);

  const beamlineContact: number[] = new Array(nLat).fill(0);
  let totalContactSum = 0;
  let leftContactSum = 0;
  let rightContactSum = 0;
  let leftCount = 0;
  let rightCount = 0;

  let indentMax = 0;
  let indentWeightedSum = 0;
  let indentWeightTotal = 0;

  let hitCount = 0;
  let normSumX = 0;
  let normSumY = 0;
  let normSumZ = 0;
  let ptSumX = 0;
  let ptSumY = 0;
  let ptSumZ = 0;
  let ptWeightTotal = 0;

  const isConvex = fp.kind === 'convex' && fp.radiusOfCurvatureM > 0 && fp.sectorHalfAngleRad > 0;
  const halfW = fp.apertureWidthM * 0.5;
  const halfElev = fp.elevationApertureM * 0.5;

  for (let i = 0; i < nLat; i++) {
    // Symmetric midpoint quadrature in [-1, 1] so half are < 0 and half > 0 when nLat is even
    const uNorm = -1 + (2 * (i + 0.5)) / nLat;
    let latOffset = 0;
    let beamOffset = 0;
    if (isConvex) {
      const th = uNorm * fp.sectorHalfAngleRad;
      latOffset = fp.radiusOfCurvatureM * Math.sin(th);
      beamOffset = fp.radiusOfCurvatureM * Math.cos(th) - fp.radiusOfCurvatureM;
    } else {
      latOffset = uNorm * halfW;
    }

    let lineContactAcc = 0;
    for (let k = 0; k < nElev; k++) {
      const wNorm = nElev === 1 ? 0 : (-1 + (2 * (k + 0.5)) / nElev);
      const elevOffset = wNorm * halfElev;

      const pt: Vec3Tuple = [
        input.faceOriginM[0] + lat[0] * latOffset + beam[0] * beamOffset + elev[0] * elevOffset,
        input.faceOriginM[1] + lat[1] * latOffset + beam[1] * beamOffset + elev[1] * elevOffset,
        input.faceOriginM[2] + lat[2] * latOffset + beam[2] * beamOffset + elev[2] * elevOffset,
      ];

      const sample = input.skinSampler(pt, beam);
      let cFrac = 0;
      if (sample && sample.hit) {
        hitCount++;
        // Soft acoustic gel transition from -gelFilmM to +0.0002 m
        cFrac = smoothstep(-gelFilmM, 0.00015, sample.signedDistanceM);
        const posIndent = Math.max(0, sample.signedDistanceM);
        if (posIndent > indentMax) indentMax = posIndent;

        if (cFrac > 0.01) {
          indentWeightedSum += posIndent * cFrac;
          indentWeightTotal += cFrac;
          ptSumX += sample.pointM[0] * cFrac;
          ptSumY += sample.pointM[1] * cFrac;
          ptSumZ += sample.pointM[2] * cFrac;
          ptWeightTotal += cFrac;
        }
        const nW = Math.max(0.05, cFrac);
        normSumX += sample.outwardNormal[0] * nW;
        normSumY += sample.outwardNormal[1] * nW;
        normSumZ += sample.outwardNormal[2] * nW;
      }

      lineContactAcc += cFrac;
      totalContactSum += cFrac;
      if (uNorm < -1e-6) {
        leftContactSum += cFrac;
        leftCount++;
      } else if (uNorm > 1e-6) {
        rightContactSum += cFrac;
        rightCount++;
      }
    }
    beamlineContact[i] = lineContactAcc / nElev;
  }

  const totalSamples = nLat * nElev;
  const contactAreaFrac = clamp(totalContactSum / totalSamples, 0, 1);
  const leftContactFrac = leftCount > 0 ? clamp(leftContactSum / leftCount, 0, 1) : contactAreaFrac;
  const rightContactFrac = rightCount > 0 ? clamp(rightContactSum / rightCount, 0, 1) : contactAreaFrac;

  const meanPositiveIndentationM = indentWeightTotal > 1e-6 ? indentWeightedSum / indentWeightTotal : 0;
  // Geometric indentation: maximum positive surface displacement inside footprint (0 in free space)
  const indentationM = contactAreaFrac > 0.01 ? indentMax : 0;

  const avgNorm: Vec3Tuple = hitCount > 0
    ? normalize3([normSumX, normSumY, normSumZ], [-beam[0], -beam[1], -beam[2]])
    : [-beam[0], -beam[1], -beam[2]];

  const centerPointM: Vec3Tuple = ptWeightTotal > 1e-6
    ? [ptSumX / ptWeightTotal, ptSumY / ptWeightTotal, ptSumZ / ptWeightTotal]
    : [...input.faceOriginM];

  // Heel-toe rock angle: +angle when +lat dips into skin (-avgNorm)
  const heelToeSin = clamp(-dot3(lat, avgNorm), -1, 1);
  const heelToeAngleDeg = Math.asin(heelToeSin) * RAD_TO_DEG;

  const tiltSin = clamp(-dot3(elev, avgNorm), -1, 1);
  const outOfPlaneTiltDeg = Math.asin(tiltSin) * RAD_TO_DEG;

  // Coupling quality combines contact area, beam-normal alignment, and compression gel seating
  const cosIncidence = clamp(-dot3(beam, avgNorm), 0, 1);
  const angularFactor = Math.pow(cosIncidence, 0.8);
  const seatingFactor = contactAreaFrac <= 0.01
    ? 0
    : (0.72 + 0.28 * smoothstep(0, 0.0015, indentationM + gelFilmM * 0.5));
  const couplingQuality = contactAreaFrac <= 0.01
    ? 0
    : clamp(contactAreaFrac * angularFactor * seatingFactor, 0, 1);

  // Tangential slide along skin tangent plane from previous contact point
  let tangentialSlideM = 0;
  if (contactAreaFrac > 0.02 && input.previous && input.previous.state !== 'FREE_SPACE' && input.previous.state !== 'LIFT_OFF') {
    const dx = centerPointM[0] - input.previous.contactPointM[0];
    const dy = centerPointM[1] - input.previous.contactPointM[1];
    const dz = centerPointM[2] - input.previous.contactPointM[2];
    const alongN = dx * avgNorm[0] + dy * avgNorm[1] + dz * avgNorm[2];
    const tx = dx - alongN * avgNorm[0];
    const ty = dy - alongN * avgNorm[1];
    const tz = dz - alongN * avgNorm[2];
    tangentialSlideM = Math.hypot(tx, ty, tz);
  }

  // Contact FSM
  const prevState = input.previous?.state ?? 'FREE_SPACE';
  const wasInContact = prevState === 'INITIAL_CONTACT' || prevState === 'PARTIAL_CONTACT' || prevState === 'FULL_CONTACT';
  let state: ContactState;
  if (contactAreaFrac <= 0.02) {
    state = wasInContact ? 'LIFT_OFF' : 'FREE_SPACE';
  } else if (contactAreaFrac >= 0.85) {
    if (indentationM < 0.00025 && (prevState === 'FREE_SPACE' || prevState === 'LIFT_OFF')) {
      state = 'INITIAL_CONTACT';
    } else {
      state = 'FULL_CONTACT';
    }
  } else if (contactAreaFrac < 0.35 || (indentationM < 0.0005 && (prevState === 'FREE_SPACE' || prevState === 'LIFT_OFF'))) {
    state = 'INITIAL_CONTACT';
  } else {
    state = 'PARTIAL_CONTACT';
  }

  return {
    state,
    contactAreaFrac,
    couplingQuality,
    indentationM,
    heelToeAngleDeg,
    tangentialSlideM,
    leftContactFrac,
    rightContactFrac,
    beamlineContact,
    centerPointM,
    averageNormal: avgNorm,
    outOfPlaneTiltDeg,
    meanPositiveIndentationM,
    sampledPointsCount: totalSamples,
  };
}

/**
 * Stateful wrapper around `solveFootprintContact` tracking LIFT_OFF transitions
 * and tangential displacement across frames.
 */
export class FiniteFootprintContactSolver {
  private prevState: ContactState = 'FREE_SPACE';
  private prevContactPointM: Vec3Tuple | null = null;
  private lastMetrics: ExtendedContactMetrics | null = null;

  constructor() {}

  reset() {
    this.prevState = 'FREE_SPACE';
    this.prevContactPointM = null;
    this.lastMetrics = null;
  }

  step(input: Omit<ContactSolverInput, 'previous'>): ExtendedContactMetrics {
    const metrics = solveFootprintContact({
      ...input,
      previous: this.prevContactPointM
        ? { state: this.prevState, contactPointM: this.prevContactPointM }
        : null,
    });
    this.prevState = metrics.state;
    this.prevContactPointM = metrics.contactAreaFrac > 0.02
      ? [...metrics.centerPointM]
      : null;
    this.lastMetrics = metrics;
    return metrics;
  }

  getLastMetrics(): ExtendedContactMetrics | null {
    return this.lastMetrics;
  }
}
