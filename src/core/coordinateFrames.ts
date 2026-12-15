import * as THREE from 'three';

/**
 * Explicit named coordinate frames for SonoBody v4.0.
 *
 * Every vector and rigid transform declares its source/target frame using the
 * convention: `T_A_B` maps points from frame `B` into frame `A`:
 *   p_A = R_A_B * p_B + t_A_B
 *
 * Handedness & axes:
 * - BLENDER_WORLD: right-handed Z-up metres (+X subject Left? No: in Z-Anatomy
 *   Startup.blend, -X is subject RIGHT lateral, +X is subject LEFT lateral,
 *   -Y is ANTERIOR, +Y is POSTERIOR, +Z is CRANIAL/superior).
 * - WHOLE_BODY / REGIONAL_MODEL (Three.js world): right-handed Y-up metres:
 *     (x_three, y_three, z_three) = (x_blender - origin_x, z_blender - origin_z, -(y_blender - origin_y))
 *   In WHOLE_BODY (for Right side):
 *     -X = Right lateral, +X = Left lateral, +Y = Cranial, +Z = Anterior, -Z = Posterior.
 * - PROBE_FACE: right-handed metres with origin at active transducer face center:
 *     +X_probe (lat) = toward indicator dot (screen LEFT in ultrasound display!)
 *     +Y_probe (beam/depth) = into patient tissue along central acoustic axis
 *     +Z_probe (elev) = lat x beam (elevation slice normal)
 * - DISPLAY_PX: 2D canvas CSS pixels (+X right across image, +Y downward with depth).
 *
 * Laterality reflection (Right <-> Left) mirrors across sagittal plane X=0.
 * It is an improper orthogonal reflection (det = -1), NEVER represented inside a
 * proper quaternion (det = +1). Reflection must flip triangle winding / gl.frontFace
 * and invert X components of normals and fibre vectors separately from quaternion pose.
 */
export type CoordinateFrameId =
  | 'BLENDER_WORLD'
  | 'REGIONAL_MODEL'
  | 'WHOLE_BODY'
  | 'PHYSICAL_SUBJECT'
  | 'WEBCAM_PX'
  | 'WEBCAM_CAM'
  | 'PHONE_CAM'
  | 'PHONE_IMU'
  | 'MARKER_LOCAL'
  | 'XR_LOCAL'
  | 'PROBE_FACE'
  | 'BEAM_POLAR'
  | 'DISPLAY_PX';

export type Vec3Tuple = [number, number, number];
export type QuatTuple = [number, number, number, number]; // [x, y, z, w]

export interface RigidTransform3D {
  fromFrame: CoordinateFrameId;
  toFrame: CoordinateFrameId;
  translationM: Vec3Tuple;
  rotationQuat: QuatTuple;
  determinantSign?: 1 | -1;
}

export function blenderToThree(
  blenderPt: readonly [number, number, number],
  originBlender: readonly [number, number, number] = [0, 0, 0],
): Vec3Tuple {
  const dx = blenderPt[0] - originBlender[0];
  const dy = blenderPt[1] - originBlender[1];
  const dz = blenderPt[2] - originBlender[2];
  return [dx, dz, -dy];
}

export function threeToBlender(
  threePt: readonly [number, number, number],
  originBlender: readonly [number, number, number] = [0, 0, 0],
): Vec3Tuple {
  return [
    threePt[0] + originBlender[0],
    -threePt[2] + originBlender[1],
    threePt[1] + originBlender[2],
  ];
}

export function blenderVecToThree(v: readonly [number, number, number]): Vec3Tuple {
  return [v[0], v[2], -v[1]];
}

/**
 * Reflect a 3D point or direction vector across the sagittal plane X = 0
 * when switching between canonical Right side and Left side.
 */
export function mirrorLateralityX(v: readonly [number, number, number], side: 'right' | 'left'): Vec3Tuple {
  return side === 'left' ? [-v[0], v[1], v[2]] : [v[0], v[1], v[2]];
}

/**
 * Keep laterality reflection strictly separate from proper SO(3) quaternions:
 * reflection across X=0 transforms a right-handed basis (lat, beam) by mirroring
 * X components; `elev = lat x beam` is negated so the mirrored screen maintains
 * consistent anatomical orientation without inverting ultrasound depth (+beam).
 */
export function mirrorProbeBasisX(
  lat: THREE.Vector3,
  beam: THREE.Vector3,
  side: 'right' | 'left',
): { lat: THREE.Vector3; beam: THREE.Vector3; elev: THREE.Vector3; determinant: 1 | -1 } {
  const sx = side === 'left' ? -1 : 1;
  const l = new THREE.Vector3(lat.x * sx, lat.y, lat.z).normalize();
  const b = new THREE.Vector3(beam.x * sx, beam.y, beam.z).normalize();
  // Ensure strict orthogonality
  l.addScaledVector(b, -l.dot(b)).normalize();
  const e = new THREE.Vector3().crossVectors(l, b).normalize();
  return { lat: l, beam: b, elev: e, determinant: sx };
}

/** Compute screen left/right anatomical orientation labels from world-space lateral vector. */
export function anatomicalScreenLabels(
  latWorld: readonly [number, number, number],
  side: 'right' | 'left',
): [string, string] {
  const [lx, ly, lz] = latWorld;
  const ax = Math.abs(lx);
  const ay = Math.abs(ly);
  const az = Math.abs(lz);
  if (ay >= ax && ay >= az) return ly > 0 ? ['CAUDAL', 'CRANIAL'] : ['CRANIAL', 'CAUDAL'];
  if (az >= ax && az >= ay) return lz > 0 ? ['POSTERIOR', 'ANTERIOR'] : ['ANTERIOR', 'POSTERIOR'];
  const s = side === 'left' ? -1 : 1;
  return lx * s > 0 ? ['LATERAL', 'MEDIAL'] : ['MEDIAL', 'LATERAL'];
}

export function composeRigidTransform(
  a: RigidTransform3D,
  b: RigidTransform3D,
): RigidTransform3D {
  const qa = new THREE.Quaternion(...a.rotationQuat);
  const qb = new THREE.Quaternion(...b.rotationQuat);
  const tb = new THREE.Vector3(...b.translationM).applyQuaternion(qa).add(new THREE.Vector3(...a.translationM));
  const q = qa.multiply(qb).normalize();
  return {
    fromFrame: b.fromFrame,
    toFrame: a.toFrame,
    translationM: [tb.x, tb.y, tb.z],
    rotationQuat: [q.x, q.y, q.z, q.w],
    determinantSign: ((a.determinantSign ?? 1) * (b.determinantSign ?? 1)) as 1 | -1,
  };
}

export function invertRigidTransform(t: RigidTransform3D): RigidTransform3D {
  const qInv = new THREE.Quaternion(...t.rotationQuat).invert().normalize();
  const posInv = new THREE.Vector3(...t.translationM).negate().applyQuaternion(qInv);
  return {
    fromFrame: t.toFrame,
    toFrame: t.fromFrame,
    translationM: [posInv.x, posInv.y, posInv.z],
    rotationQuat: [qInv.x, qInv.y, qInv.z, qInv.w],
    determinantSign: t.determinantSign ?? 1,
  };
}

export function applyRigidTransformPoint(t: RigidTransform3D, p: readonly [number, number, number]): Vec3Tuple {
  const q = new THREE.Quaternion(...t.rotationQuat);
  const v = new THREE.Vector3(p[0], p[1], p[2]).applyQuaternion(q);
  return [v.x + t.translationM[0], v.y + t.translationM[1], v.z + t.translationM[2]];
}
