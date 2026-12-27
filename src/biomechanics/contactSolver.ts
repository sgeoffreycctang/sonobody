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

const _skinGridCache = new WeakMap<THREE.BufferGeometry, SkinTriangleGrid>();

const GRID_MAX_DIM = 64;

function posAttrVersion(pos: THREE.BufferAttribute | THREE.InterleavedBufferAttribute | undefined): number {
  if (!pos) return 0;
  return 'isInterleavedBufferAttribute' in pos && pos.isInterleavedBufferAttribute
    ? pos.data.version
    : (pos as THREE.BufferAttribute).version;
}

/**
 * Compact 2D `(X, Y)` CSR spatial triangle index over a `THREE.BufferGeometry`'s
 * local-space triangles. Accelerates `contactSolver.step()` ray-triangle queries
 * >10x while maintaining exact Möller–Trumbore hit/normal parity with `THREE.Raycaster`.
 */
export class SkinTriangleGrid {
  readonly nx: number;
  readonly ny: number;
  readonly minX: number;
  readonly minY: number;
  readonly maxX: number;
  readonly maxY: number;
  readonly invCellX: number;
  readonly invCellY: number;
  readonly posVersion: number;
  readonly triCount: number;
  readonly cellOffsets: Uint32Array;
  readonly triIndices: Uint32Array;
  private readonly visitedStamp: Uint32Array;
  private stamp = 1;
  private readonly posArray: Float32Array;
  private readonly normArray: Float32Array | null;
  private readonly indexArray: ArrayLike<number> | null;

  constructor(geom: THREE.BufferGeometry, maxDim = GRID_MAX_DIM) {
    const pos = geom.attributes?.position;
    const norm = geom.attributes?.normal;
    const idx = geom.index;
    this.posVersion = posAttrVersion(pos);
    this.indexArray = idx ? idx.array : null;

    const totalVerts = pos ? pos.count : 0;
    const triCount = idx ? Math.floor(idx.count / 3) : Math.floor(totalVerts / 3);
    this.triCount = triCount;

    // Unpack via getX/getY/getZ so stride-4 InterleavedBufferAttribute and normalized
    // integer attributes from gltfpack KHR_mesh_quantization read accurately.
    const pArr = new Float32Array(totalVerts * 3);
    if (pos) {
      for (let i = 0; i < totalVerts; i++) {
        pArr[i * 3] = pos.getX(i);
        pArr[i * 3 + 1] = pos.getY(i);
        pArr[i * 3 + 2] = pos.getZ(i);
      }
    }
    let nArr: Float32Array | null = null;
    if (norm && norm.count >= totalVerts) {
      nArr = new Float32Array(totalVerts * 3);
      for (let i = 0; i < totalVerts; i++) {
        nArr[i * 3] = norm.getX(i);
        nArr[i * 3 + 1] = norm.getY(i);
        nArr[i * 3 + 2] = norm.getZ(i);
      }
    }
    this.posArray = pArr;
    this.normArray = nArr;

    let minX = Infinity, minY = Infinity;
    let maxX = -Infinity, maxY = -Infinity;
    for (let i = 0; i < totalVerts; i++) {
      const x = pArr[i * 3];
      const y = pArr[i * 3 + 1];
      if (!Number.isFinite(x) || !Number.isFinite(y)) continue;
      if (x < minX) minX = x;
      if (x > maxX) maxX = x;
      if (y < minY) minY = y;
      if (y > maxY) maxY = y;
    }

    if (triCount === 0 || !Number.isFinite(minX)) {
      this.nx = 1;
      this.ny = 1;
      this.minX = 0;
      this.minY = 0;
      this.maxX = 1;
      this.maxY = 1;
      this.invCellX = 1;
      this.invCellY = 1;
      this.cellOffsets = new Uint32Array(2);
      this.triIndices = new Uint32Array(0);
      this.visitedStamp = new Uint32Array(0);
      return;
    }

    const pad = 1e-5;
    minX -= pad; maxX += pad;
    minY -= pad; maxY += pad;
    const spanX = Math.max(1e-5, maxX - minX);
    const spanY = Math.max(1e-5, maxY - minY);
    const targetCells = Math.max(4, Math.min(maxDim * maxDim, Math.ceil(triCount / 8)));
    const aspect = spanX / spanY;
    const ny = Math.max(1, Math.min(maxDim, Math.round(Math.sqrt(targetCells / Math.max(0.1, aspect)))));
    const nx = Math.max(1, Math.min(maxDim, Math.round(targetCells / ny)));

    this.nx = nx;
    this.ny = ny;
    this.minX = minX;
    this.minY = minY;
    this.maxX = maxX;
    this.maxY = maxY;
    this.invCellX = nx / spanX;
    this.invCellY = ny / spanY;

    const numCells = nx * ny;
    const counts = new Uint32Array(numCells);
    const iArr = this.indexArray;
    const clampX = (c: number) => (c < 0 ? 0 : c >= nx ? nx - 1 : c);
    const clampY = (c: number) => (c < 0 ? 0 : c >= ny ? ny - 1 : c);

    // Pass 1: count triangle-cell overlaps
    for (let t = 0; t < triCount; t++) {
      const a = iArr ? iArr[t * 3] : t * 3;
      const b = iArr ? iArr[t * 3 + 1] : t * 3 + 1;
      const c = iArr ? iArr[t * 3 + 2] : t * 3 + 2;
      const ax = pArr[a * 3], ay = pArr[a * 3 + 1];
      const bx = pArr[b * 3], by = pArr[b * 3 + 1];
      const cx = pArr[c * 3], cy = pArr[c * 3 + 1];
      if (
        !Number.isFinite(ax) || !Number.isFinite(ay)
        || !Number.isFinite(bx) || !Number.isFinite(by)
        || !Number.isFinite(cx) || !Number.isFinite(cy)
      ) continue;
      const loX = clampX(Math.floor((Math.min(ax, bx, cx) - minX) * this.invCellX));
      const hiX = clampX(Math.floor((Math.max(ax, bx, cx) - minX) * this.invCellX));
      const loY = clampY(Math.floor((Math.min(ay, by, cy) - minY) * this.invCellY));
      const hiY = clampY(Math.floor((Math.max(ay, by, cy) - minY) * this.invCellY));
      for (let iy = loY; iy <= hiY; iy++) {
        const rowOff = iy * nx;
        for (let ix = loX; ix <= hiX; ix++) {
          counts[rowOff + ix]++;
        }
      }
    }

    const cellOffsets = new Uint32Array(numCells + 1);
    for (let k = 0; k < numCells; k++) cellOffsets[k + 1] = cellOffsets[k] + counts[k];
    const triIndices = new Uint32Array(cellOffsets[numCells]);
    const writeCursor = new Uint32Array(cellOffsets.subarray(0, numCells));

    // Pass 2: fill CSR list
    for (let t = 0; t < triCount; t++) {
      const a = iArr ? iArr[t * 3] : t * 3;
      const b = iArr ? iArr[t * 3 + 1] : t * 3 + 1;
      const c = iArr ? iArr[t * 3 + 2] : t * 3 + 2;
      const ax = pArr[a * 3], ay = pArr[a * 3 + 1];
      const bx = pArr[b * 3], by = pArr[b * 3 + 1];
      const cx = pArr[c * 3], cy = pArr[c * 3 + 1];
      if (
        !Number.isFinite(ax) || !Number.isFinite(ay)
        || !Number.isFinite(bx) || !Number.isFinite(by)
        || !Number.isFinite(cx) || !Number.isFinite(cy)
      ) continue;
      const loX = clampX(Math.floor((Math.min(ax, bx, cx) - minX) * this.invCellX));
      const hiX = clampX(Math.floor((Math.max(ax, bx, cx) - minX) * this.invCellX));
      const loY = clampY(Math.floor((Math.min(ay, by, cy) - minY) * this.invCellY));
      const hiY = clampY(Math.floor((Math.max(ay, by, cy) - minY) * this.invCellY));
      for (let iy = loY; iy <= hiY; iy++) {
        const rowOff = iy * nx;
        for (let ix = loX; ix <= hiX; ix++) {
          triIndices[writeCursor[rowOff + ix]++] = t;
        }
      }
    }

    this.cellOffsets = cellOffsets;
    this.triIndices = triIndices;
    this.visitedStamp = new Uint32Array(triCount);
  }

  static forGeometry(geom: THREE.BufferGeometry): SkinTriangleGrid {
    const pos = geom.attributes?.position;
    const curVer = posAttrVersion(pos);
    const cached = _skinGridCache.get(geom);
    if (cached && cached.posVersion === curVer) {
      return cached;
    }
    const built = new SkinTriangleGrid(geom);
    _skinGridCache.set(geom, built);
    return built;
  }

  /**
   * Intersect a local-space ray `originL + t * dirL` (with `t` in `[near, far]`)
   * selecting the hit closest to `targetT` (exact match to `THREE.Raycaster` hit/normal).
   * NOTE: pass `dirL = M_inv_3x3 * dirW` (unnormalized) so `t` equals world-space distance.
   */
  raycastClosestTo(
    ox: number, oy: number, oz: number,
    dx: number, dy: number, dz: number,
    near: number,
    far: number,
    targetT: number,
    side: THREE.Side,
    outHit: {
      t: number;
      nx: number; ny: number; nz: number;
      hasSmoothNormal: boolean;
    },
  ): boolean {
    if (this.triCount === 0) return false;

    // Clip ray segment [near, far] to 2D grid bounds (minX..maxX, minY..maxY)
    let tEnter = near;
    let tExit = far;
    if (Math.abs(dx) < 1e-12) {
      if (ox < this.minX || ox > this.maxX) return false;
    } else {
      const inv = 1 / dx;
      let t0 = (this.minX - ox) * inv;
      let t1 = (this.maxX - ox) * inv;
      if (t0 > t1) { const tmp = t0; t0 = t1; t1 = tmp; }
      if (t0 > tEnter) tEnter = t0;
      if (t1 < tExit) tExit = t1;
      if (tEnter > tExit) return false;
    }
    if (Math.abs(dy) < 1e-12) {
      if (oy < this.minY || oy > this.maxY) return false;
    } else {
      const inv = 1 / dy;
      let t0 = (this.minY - oy) * inv;
      let t1 = (this.maxY - oy) * inv;
      if (t0 > t1) { const tmp = t0; t0 = t1; t1 = tmp; }
      if (t0 > tEnter) tEnter = t0;
      if (t1 < tExit) tExit = t1;
      if (tEnter > tExit) return false;
    }

    const sx = ox + dx * tEnter;
    const sy = oy + dy * tEnter;
    const nx = this.nx;
    const ny = this.ny;
    let ix = Math.floor((sx - this.minX) * this.invCellX);
    let iy = Math.floor((sy - this.minY) * this.invCellY);
    if (ix < 0) ix = 0; else if (ix >= nx) ix = nx - 1;
    if (iy < 0) iy = 0; else if (iy >= ny) iy = ny - 1;

    const ex = ox + dx * tExit;
    const ey = oy + dy * tExit;
    let endIx = Math.floor((ex - this.minX) * this.invCellX);
    let endIy = Math.floor((ey - this.minY) * this.invCellY);
    if (endIx < 0) endIx = 0; else if (endIx >= nx) endIx = nx - 1;
    if (endIy < 0) endIy = 0; else if (endIy >= ny) endIy = ny - 1;

    const stepX = dx > 0 ? 1 : (dx < 0 ? -1 : 0);
    const stepY = dy > 0 ? 1 : (dy < 0 ? -1 : 0);
    const cellW = 1 / this.invCellX;
    const cellH = 1 / this.invCellY;

    let tMaxX = Infinity;
    let tDeltaX = Infinity;
    if (stepX !== 0) {
      const nextEdgeX = this.minX + (stepX > 0 ? ix + 1 : ix) * cellW;
      tMaxX = (nextEdgeX - ox) / dx;
      tDeltaX = Math.abs(cellW / dx);
    }
    let tMaxY = Infinity;
    let tDeltaY = Infinity;
    if (stepY !== 0) {
      const nextEdgeY = this.minY + (stepY > 0 ? iy + 1 : iy) * cellH;
      tMaxY = (nextEdgeY - oy) / dy;
      tDeltaY = Math.abs(cellH / dy);
    }

    const stamp = ++this.stamp;
    if (stamp === 0xffffffff) {
      this.visitedStamp.fill(0);
      this.stamp = 1;
    }
    const curStamp = this.stamp;
    const pArr = this.posArray;
    const nArr = this.normArray;
    const iArr = this.indexArray;
    const visited = this.visitedStamp;
    const offsets = this.cellOffsets;
    const tris = this.triIndices;

    let found = false;
    let bestT = 0;
    let bestDelta = Infinity;
    let bestA = 0, bestB = 0, bestC = 0;
    let bestU = 0, bestV = 0;
    let bestFaceNx = 0, bestFaceNy = 0, bestFaceNz = 0;

    // 2D Amanatides & Woo DDA over clipped segment
    const maxSteps = nx + ny + 4;
    for (let step = 0; step < maxSteps; step++) {
      const cellId = iy * nx + ix;
      const start = offsets[cellId];
      const end = offsets[cellId + 1];
      for (let p = start; p < end; p++) {
        const tri = tris[p];
        if (visited[tri] === curStamp) continue;
        visited[tri] = curStamp;

        const a = iArr ? iArr[tri * 3] : tri * 3;
        const b = iArr ? iArr[tri * 3 + 1] : tri * 3 + 1;
        const c = iArr ? iArr[tri * 3 + 2] : tri * 3 + 2;

        const ax = pArr[a * 3], ay = pArr[a * 3 + 1], az = pArr[a * 3 + 2];
        const e1x = pArr[b * 3] - ax, e1y = pArr[b * 3 + 1] - ay, e1z = pArr[b * 3 + 2] - az;
        const e2x = pArr[c * 3] - ax, e2y = pArr[c * 3 + 1] - ay, e2z = pArr[c * 3 + 2] - az;

        // Möller–Trumbore: h = dir x e2; det = e1 . h = -dir . (e1 x e2)
        const hx = dy * e2z - dz * e2y;
        const hy = dz * e2x - dx * e2z;
        const hz = dx * e2y - dy * e2x;
        const det = e1x * hx + e1y * hy + e1z * hz;

        if (side === THREE.FrontSide) {
          if (det <= 1e-12) continue;
        } else if (side === THREE.BackSide) {
          if (det >= -1e-12) continue;
        } else if (det > -1e-12 && det < 1e-12) {
          continue;
        }

        const invDet = 1 / det;
        const sxT = ox - ax, syT = oy - ay, szT = oz - az;
        const u = (sxT * hx + syT * hy + szT * hz) * invDet;
        if (u < 0 || u > 1) continue;

        const qx = syT * e1z - szT * e1y;
        const qy = szT * e1x - sxT * e1z;
        const qz = sxT * e1y - syT * e1x;
        const v = (dx * qx + dy * qy + dz * qz) * invDet;
        if (v < 0 || u + v > 1) continue;

        const t = (e2x * qx + e2y * qy + e2z * qz) * invDet;
        if (t < near || t > far) continue;

        const delta = Math.abs(t - targetT);
        if (delta < bestDelta) {
          bestDelta = delta;
          bestT = t;
          bestA = a; bestB = b; bestC = c;
          bestU = u; bestV = v;
          bestFaceNx = e1y * e2z - e1z * e2y;
          bestFaceNy = e1z * e2x - e1x * e2z;
          bestFaceNz = e1x * e2y - e1y * e2x;
          found = true;
        }
      }

      if (ix === endIx && iy === endIy) break;
      if (tMaxX < tMaxY) {
        if (tMaxX > tExit) break;
        ix += stepX;
        tMaxX += tDeltaX;
        if (ix < 0 || ix >= nx) break;
      } else {
        if (tMaxY > tExit) break;
        iy += stepY;
        tMaxY += tDeltaY;
        if (iy < 0 || iy >= ny) break;
      }
    }

    if (!found) return false;
    outHit.t = bestT;
    if (nArr) {
      const w = 1 - bestU - bestV;
      outHit.nx = nArr[bestA * 3] * w + nArr[bestB * 3] * bestU + nArr[bestC * 3] * bestV;
      outHit.ny = nArr[bestA * 3 + 1] * w + nArr[bestB * 3 + 1] * bestU + nArr[bestC * 3 + 1] * bestV;
      outHit.nz = nArr[bestA * 3 + 2] * w + nArr[bestB * 3 + 2] * bestU + nArr[bestC * 3 + 2] * bestV;
      outHit.hasSmoothNormal = true;
    } else {
      outHit.nx = bestFaceNx;
      outHit.ny = bestFaceNy;
      outHit.nz = bestFaceNz;
      outHit.hasSmoothNormal = false;
    }
    return true;
  }
}

function getSkinTriangleGrid(mesh: THREE.Mesh): SkinTriangleGrid {
  const geom = mesh.geometry;
  const curVer = posAttrVersion(geom.attributes?.position);
  const uCached = mesh.userData?.__skinTriGrid as { geom?: THREE.BufferGeometry; grid?: SkinTriangleGrid } | undefined;
  if (uCached?.geom === geom && uCached.grid && uCached.grid.posVersion === curVer) {
    return uCached.grid;
  }
  const grid = SkinTriangleGrid.forGeometry(geom);
  if (mesh.userData) {
    mesh.userData.__skinTriGrid = { geom, grid };
  }
  return grid;
}

export interface SkinMeshRaycastHit {
  distance: number;
  point: THREE.Vector3;
  normal: THREE.Vector3;
}

const _rcOriginL = new THREE.Vector3();
const _rcInv = new THREE.Matrix4();
const _rcNormMat = new THREE.Matrix3();
const _rcOutN = new THREE.Vector3();
const _rcHitBuf = { t: 0, nx: 0, ny: 0, nz: 0, hasSmoothNormal: false };

/**
 * Fast SkinTriangleGrid-backed raycast matching exact Möller–Trumbore hit and
 * smooth barycentric normal parity with `THREE.Raycaster` (supports stride-4
 * `KHR_mesh_quantization` `InterleavedBufferAttribute` via `getX/Y/Z`).
 */
export function raycastSkinMesh(
  skin: THREE.Object3D,
  origin: THREE.Vector3,
  dir: THREE.Vector3,
  maxDist: number,
  targetT = 0,
): SkinMeshRaycastHit | null {
  let bestT = 0;
  let bestDelta = Infinity;
  let bestNx = 0, bestNy = 0, bestNz = 0;
  let found = false;

  const visit = (obj: THREE.Object3D) => {
    const mesh = obj as THREE.Mesh;
    if (mesh.isMesh && mesh.geometry?.attributes?.position) {
      const mat = Array.isArray(mesh.material) ? mesh.material[0] : mesh.material;
      const side: THREE.Side = mat?.side ?? THREE.FrontSide;
      _rcInv.copy(mesh.matrixWorld).invert();
      _rcNormMat.getNormalMatrix(mesh.matrixWorld);
      _rcOriginL.copy(origin).applyMatrix4(_rcInv);
      const ie = _rcInv.elements;
      const dlx = ie[0] * dir.x + ie[4] * dir.y + ie[8] * dir.z;
      const dly = ie[1] * dir.x + ie[5] * dir.y + ie[9] * dir.z;
      const dlz = ie[2] * dir.x + ie[6] * dir.y + ie[10] * dir.z;
      const grid = getSkinTriangleGrid(mesh);
      if (grid.raycastClosestTo(_rcOriginL.x, _rcOriginL.y, _rcOriginL.z, dlx, dly, dlz, 0, maxDist, targetT, side, _rcHitBuf)) {
        const delta = Math.abs(_rcHitBuf.t - targetT);
        if (delta < bestDelta) {
          bestDelta = delta;
          bestT = _rcHitBuf.t;
          _rcOutN.set(_rcHitBuf.nx, _rcHitBuf.ny, _rcHitBuf.nz).applyMatrix3(_rcNormMat).normalize();
          bestNx = _rcOutN.x; bestNy = _rcOutN.y; bestNz = _rcOutN.z;
          found = true;
        }
      }
    }
    for (let i = 0; i < obj.children.length; i++) {
      visit(obj.children[i]);
    }
  };
  visit(skin);
  if (!found) return null;

  const normal = new THREE.Vector3(bestNx, bestNy, bestNz);
  if (normal.lengthSq() < 1e-6) normal.copy(dir).negate();
  if (normal.dot(dir) > 0) normal.negate();
  const point = new THREE.Vector3(
    origin.x + dir.x * bestT,
    origin.y + dir.y * bestT,
    origin.z + dir.z * bestT,
  );
  return { distance: bestT, point, normal };
}

/** Create a fast SkinTriangleGrid-backed skin sampler with exact smooth barycentric normals. */
export function createMeshSkinSampler(
  skinObject: THREE.Object3D,
  fallbackNormal: Vec3Tuple = [0, 0, 1],
): SkinSurfaceSampler {
  const meshes: THREE.Mesh[] = [];
  if ((skinObject as THREE.Mesh).isMesh) {
    meshes.push(skinObject as THREE.Mesh);
  } else {
    skinObject.traverse((obj) => {
      if ((obj as THREE.Mesh).isMesh) meshes.push(obj as THREE.Mesh);
    });
  }
  for (let mi = 0; mi < meshes.length; mi++) {
    const geom = meshes[mi].geometry;
    if (geom?.attributes?.position) getSkinTriangleGrid(meshes[mi]);
  }

  const origin = new THREE.Vector3();
  const dir = new THREE.Vector3();
  const originL = new THREE.Vector3();
  const outN = new THREE.Vector3();
  const hitBuf = { t: 0, nx: 0, ny: 0, nz: 0, hasSmoothNormal: false };
  const rayBack = 0.08;
  const rayFar = 0.25;
  const normFallback = normalize3(fallbackNormal);

  // Per-mesh cached inverse/normal matrices keyed by matrixWorld elements
  const cachedMats = meshes.map(() => ({
    elems: new Float32Array(16),
    inv: new THREE.Matrix4(),
    norm: new THREE.Matrix3(),
    valid: false,
  }));

  return (samplePt, beamDir) => {
    const bLen2 = beamDir[0] * beamDir[0] + beamDir[1] * beamDir[1] + beamDir[2] * beamDir[2];
    const b = Math.abs(bLen2 - 1) < 1e-6 ? beamDir : normalize3(beamDir, [0, 0, -1]);
    dir.set(b[0], b[1], b[2]);
    origin.set(
      samplePt[0] - b[0] * rayBack,
      samplePt[1] - b[1] * rayBack,
      samplePt[2] - b[2] * rayBack,
    );

    let bestT = 0;
    let bestDelta = Infinity;
    let bestNx = 0, bestNy = 0, bestNz = 0;
    let found = false;

    for (let mi = 0; mi < meshes.length; mi++) {
      const mesh = meshes[mi];
      if (!mesh.visible) continue;
      const geom = mesh.geometry;
      if (!geom?.attributes?.position) continue;
      const mat = Array.isArray(mesh.material) ? mesh.material[0] : mesh.material;
      const side: THREE.Side = mat?.side ?? THREE.FrontSide;

      const mc = cachedMats[mi];
      const mwElems = mesh.matrixWorld.elements;
      let changed = !mc.valid;
      if (!changed) {
        for (let k = 0; k < 16; k++) {
          if (mc.elems[k] !== mwElems[k]) { changed = true; break; }
        }
      }
      if (changed) {
        for (let k = 0; k < 16; k++) mc.elems[k] = mwElems[k];
        mc.inv.copy(mesh.matrixWorld).invert();
        mc.norm.getNormalMatrix(mesh.matrixWorld);
        mc.valid = true;
      }

      originL.copy(origin).applyMatrix4(mc.inv);
      // Exact M_inv_3x3 * dirW (unnormalized) so hit t equals world-space ray distance
      const ie = mc.inv.elements;
      const dlx = ie[0] * dir.x + ie[4] * dir.y + ie[8] * dir.z;
      const dly = ie[1] * dir.x + ie[5] * dir.y + ie[9] * dir.z;
      const dlz = ie[2] * dir.x + ie[6] * dir.y + ie[10] * dir.z;

      const grid = getSkinTriangleGrid(mesh);
      if (grid.raycastClosestTo(originL.x, originL.y, originL.z, dlx, dly, dlz, 0, rayFar, rayBack, side, hitBuf)) {
        const d = Math.abs(hitBuf.t - rayBack);
        if (d < bestDelta) {
          bestDelta = d;
          bestT = hitBuf.t;
          outN.set(hitBuf.nx, hitBuf.ny, hitBuf.nz).applyMatrix3(mc.norm).normalize();
          bestNx = outN.x; bestNy = outN.y; bestNz = outN.z;
          found = true;
        }
      }
    }

    if (!found) {
      return {
        hit: false,
        pointM: [...samplePt],
        outwardNormal: normFallback,
        signedDistanceM: -0.05,
      };
    }

    outN.set(bestNx, bestNy, bestNz);
    if (outN.lengthSq() < 1e-6) outN.set(-b[0], -b[1], -b[2]);
    if (outN.dot(dir) > 0) outN.negate();

    const hx = origin.x + b[0] * bestT;
    const hy = origin.y + b[1] * bestT;
    const hz = origin.z + b[2] * bestT;
    const nTuple: Vec3Tuple = [outN.x, outN.y, outN.z];
    const signedDist = (hx - samplePt[0]) * nTuple[0]
      + (hy - samplePt[1]) * nTuple[1]
      + (hz - samplePt[2]) * nTuple[2];

    return {
      hit: true,
      pointM: [hx, hy, hz],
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

  const pt: Vec3Tuple = [0, 0, 0];
  const fOrg = input.faceOriginM;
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

    const bx0 = fOrg[0] + lat[0] * latOffset + beam[0] * beamOffset;
    const by0 = fOrg[1] + lat[1] * latOffset + beam[1] * beamOffset;
    const bz0 = fOrg[2] + lat[2] * latOffset + beam[2] * beamOffset;
    let lineContactAcc = 0;
    for (let k = 0; k < nElev; k++) {
      const wNorm = nElev === 1 ? 0 : (-1 + (2 * (k + 0.5)) / nElev);
      const elevOffset = wNorm * halfElev;

      pt[0] = bx0 + elev[0] * elevOffset;
      pt[1] = by0 + elev[1] * elevOffset;
      pt[2] = bz0 + elev[2] * elevOffset;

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
