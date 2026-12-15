import type { Vec3Tuple } from '../core/coordinateFrames';

export interface IndexedTriangleMesh {
  id: string;
  positions: Float32Array;
  indices: Uint16Array | Uint32Array;
}

export interface PlaneSliceFrame {
  anchor: Vec3Tuple;
  lat: Vec3Tuple;
  beam: Vec3Tuple;
  widthM: number;
  depthM: number;
  elevationSlabM?: number;
}

export interface SliceHitSummary {
  id: string;
  hitCount: number;
  minDepthMm: number;
  maxDepthMm: number;
  minLateralMm: number;
  maxLateralMm: number;
}

function sub(a: Vec3Tuple, b: Vec3Tuple): Vec3Tuple {
  return [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
}

function dot(a: Vec3Tuple, b: Vec3Tuple): number {
  return a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
}

function cross(a: Vec3Tuple, b: Vec3Tuple): Vec3Tuple {
  return [
    a[1] * b[2] - a[2] * b[1],
    a[2] * b[0] - a[0] * b[2],
    a[0] * b[1] - a[1] * b[0],
  ];
}

function normalize(v: Vec3Tuple): Vec3Tuple {
  const l = Math.hypot(v[0], v[1], v[2]);
  if (l < 1e-12) return [0, 0, 1];
  return [v[0] / l, v[1] / l, v[2] / l];
}

export function pointToTriangleDistanceSq(
  p: Vec3Tuple,
  a: Vec3Tuple,
  b: Vec3Tuple,
  c: Vec3Tuple,
): number {
  const ab = sub(b, a);
  const ac = sub(c, a);
  const ap = sub(p, a);

  const d1 = dot(ab, ap);
  const d2 = dot(ac, ap);
  if (d1 <= 0 && d2 <= 0) {
    return dot(ap, ap);
  }

  const bp = sub(p, b);
  const d3 = dot(ab, bp);
  const d4 = dot(ac, bp);
  if (d3 >= 0 && d4 <= d3) {
    return dot(bp, bp);
  }

  const vc = d1 * d4 - d3 * d2;
  if (vc <= 0 && d1 >= 0 && d3 <= 0) {
    const v = d1 / (d1 - d3);
    const proj: Vec3Tuple = [a[0] + v * ab[0], a[1] + v * ab[1], a[2] + v * ab[2]];
    const d = sub(p, proj);
    return dot(d, d);
  }

  const cp = sub(p, c);
  const d5 = dot(ab, cp);
  const d6 = dot(ac, cp);
  if (d6 >= 0 && d5 <= d6) {
    return dot(cp, cp);
  }

  const vb = d5 * d2 - d1 * d6;
  if (vb <= 0 && d2 >= 0 && d6 <= 0) {
    const w = d2 / (d2 - d6);
    const proj: Vec3Tuple = [a[0] + w * ac[0], a[1] + w * ac[1], a[2] + w * ac[2]];
    const d = sub(p, proj);
    return dot(d, d);
  }

  const va = d3 * d6 - d5 * d4;
  if (va <= 0 && d4 - d3 >= 0 && d5 - d6 >= 0) {
    const bc = sub(c, b);
    const w = (d4 - d3) / (d4 - d3 + (d5 - d6));
    const proj: Vec3Tuple = [b[0] + w * bc[0], b[1] + w * bc[1], b[2] + w * bc[2]];
    const d = sub(p, proj);
    return dot(d, d);
  }

  const denom = 1 / (va + vb + vc);
  const v = vb * denom;
  const w = vc * denom;
  const closest: Vec3Tuple = [
    a[0] + ab[0] * v + ac[0] * w,
    a[1] + ab[1] * v + ac[1] * w,
    a[2] + ab[2] * v + ac[2] * w,
  ];
  const diff = sub(p, closest);
  return dot(diff, diff);
}

export function pointToMeshSurfaceDistanceM(p: Vec3Tuple, mesh: IndexedTriangleMesh): number {
  let minSq = Infinity;
  const pos = mesh.positions;
  const idx = mesh.indices;
  for (let f = 0; f < idx.length; f += 3) {
    const i0 = idx[f] * 3;
    const i1 = idx[f + 1] * 3;
    const i2 = idx[f + 2] * 3;
    const dSq = pointToTriangleDistanceSq(
      p,
      [pos[i0], pos[i0 + 1], pos[i0 + 2]],
      [pos[i1], pos[i1 + 1], pos[i1 + 2]],
      [pos[i2], pos[i2 + 1], pos[i2 + 2]],
    );
    if (dSq < minSq) minSq = dSq;
  }
  return Math.sqrt(minSq);
}

export function computeMeshBounds(mesh: IndexedTriangleMesh): { min: Vec3Tuple; max: Vec3Tuple } {
  const pos = mesh.positions;
  const min: Vec3Tuple = [Infinity, Infinity, Infinity];
  const max: Vec3Tuple = [-Infinity, -Infinity, -Infinity];
  for (let i = 0; i < pos.length; i += 3) {
    const x = pos[i], y = pos[i + 1], z = pos[i + 2];
    if (x < min[0]) min[0] = x;
    if (y < min[1]) min[1] = y;
    if (z < min[2]) min[2] = z;
    if (x > max[0]) max[0] = x;
    if (y > max[1]) max[1] = y;
    if (z > max[2]) max[2] = z;
  }
  return { min, max };
}

export function computeMeshMinSurfaceDistanceM(
  meshA: IndexedTriangleMesh,
  meshB: IndexedTriangleMesh,
  maxSamples = 512,
): number {
  const strideA = Math.max(1, Math.floor(meshA.positions.length / 3 / maxSamples));
  const strideB = Math.max(1, Math.floor(meshB.positions.length / 3 / maxSamples));
  let minDist = Infinity;
  for (let i = 0; i < meshA.positions.length / 3; i += strideA) {
    const p: Vec3Tuple = [meshA.positions[i * 3], meshA.positions[i * 3 + 1], meshA.positions[i * 3 + 2]];
    const d = pointToMeshSurfaceDistanceM(p, meshB);
    if (d < minDist) minDist = d;
  }
  for (let i = 0; i < meshB.positions.length / 3; i += strideB) {
    const p: Vec3Tuple = [meshB.positions[i * 3], meshB.positions[i * 3 + 1], meshB.positions[i * 3 + 2]];
    const d = pointToMeshSurfaceDistanceM(p, meshA);
    if (d < minDist) minDist = d;
  }
  return minDist;
}

/**
 * Sample which triangles/vertices of a mesh intersect an ultrasound slice plane frame
 * (central plane plus optional elevational slab tolerance).
 */
export function sampleMeshSliceHit(
  mesh: IndexedTriangleMesh,
  frame: PlaneSliceFrame,
  tolM = 0.0014,
): SliceHitSummary | null {
  const b = normalize(frame.beam);
  const rawLat = frame.lat;
  const proj = dot(rawLat, b);
  const l = normalize([rawLat[0] - proj * b[0], rawLat[1] - proj * b[1], rawLat[2] - proj * b[2]]);
  const elev = normalize(cross(l, b));
  const elevTol = frame.elevationSlabM ?? tolM;

  let hitCount = 0;
  let minD = Infinity;
  let maxD = -Infinity;
  let minU = Infinity;
  let maxU = -Infinity;

  const pos = mesh.positions;
  const idx = mesh.indices;
  const halfW = frame.widthM * 0.5;

  for (let f = 0; f < idx.length; f += 3) {
    const i0 = idx[f] * 3;
    const i1 = idx[f + 1] * 3;
    const i2 = idx[f + 2] * 3;
    const p0: Vec3Tuple = [pos[i0], pos[i0 + 1], pos[i0 + 2]];
    const p1: Vec3Tuple = [pos[i1], pos[i1 + 1], pos[i1 + 2]];
    const p2: Vec3Tuple = [pos[i2], pos[i2 + 1], pos[i2 + 2]];

    const e0 = dot(sub(p0, frame.anchor), elev);
    const e1 = dot(sub(p1, frame.anchor), elev);
    const e2 = dot(sub(p2, frame.anchor), elev);

    const crosses =
      (e0 <= elevTol && e1 >= -elevTol) ||
      (e1 <= elevTol && e2 >= -elevTol) ||
      (e2 <= elevTol && e0 >= -elevTol) ||
      (e0 >= -elevTol && e1 <= elevTol) ||
      (e1 >= -elevTol && e2 <= elevTol) ||
      (e2 >= -elevTol && e0 <= elevTol);

    if (!crosses) continue;

    // Collect vertices/centroid inside elevTol plus exact edge-plane intersections (e = 0)
    const pts: Vec3Tuple[] = [];
    if (Math.abs(e0) <= elevTol) pts.push(p0);
    if (Math.abs(e1) <= elevTol) pts.push(p1);
    if (Math.abs(e2) <= elevTol) pts.push(p2);
    const ec = (e0 + e1 + e2) / 3;
    if (Math.abs(ec) <= elevTol) {
      pts.push([(p0[0] + p1[0] + p2[0]) / 3, (p0[1] + p1[1] + p2[1]) / 3, (p0[2] + p1[2] + p2[2]) / 3]);
    }
    const edgeCross = (pa: Vec3Tuple, ea: number, pb: Vec3Tuple, eb: number) => {
      if ((ea <= 0 && eb >= 0) || (ea >= 0 && eb <= 0)) {
        const denom = ea - eb;
        const t = Math.abs(denom) > 1e-12 ? ea / denom : 0.5;
        if (t >= 0 && t <= 1) {
          pts.push([
            pa[0] + t * (pb[0] - pa[0]),
            pa[1] + t * (pb[1] - pa[1]),
            pa[2] + t * (pb[2] - pa[2]),
          ]);
        }
      }
    };
    edgeCross(p0, e0, p1, e1);
    edgeCross(p1, e1, p2, e2);
    edgeCross(p2, e2, p0, e0);

    for (const pt of pts) {
      const rel = sub(pt, frame.anchor);
      const u = dot(rel, l);
      const d = dot(rel, b);
      if (u >= -halfW - tolM && u <= halfW + tolM && d >= 0.0 && d <= frame.depthM + tolM) {
        hitCount++;
        const dMm = d * 1000;
        const uMm = u * 1000;
        if (dMm < minD) minD = dMm;
        if (dMm > maxD) maxD = dMm;
        if (uMm < minU) minU = uMm;
        if (uMm > maxU) maxU = uMm;
      }
    }
  }

  if (hitCount === 0) return null;
  return {
    id: mesh.id,
    hitCount,
    minDepthMm: minD,
    maxDepthMm: maxD,
    minLateralMm: minU,
    maxLateralMm: maxU,
  };
}

export function computeDepthSpanMm(hits: readonly SliceHitSummary[]): number {
  if (hits.length === 0) return 0;
  let lo = Infinity;
  let hi = -Infinity;
  for (const h of hits) {
    if (h.minDepthMm < lo) lo = h.minDepthMm;
    if (h.maxDepthMm > hi) hi = h.maxDepthMm;
  }
  return Math.max(0, hi - lo);
}
