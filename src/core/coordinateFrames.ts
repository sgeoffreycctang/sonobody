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
