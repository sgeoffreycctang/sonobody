import * as THREE from 'three';
import type { BodyLaterality, BodyRegionId } from '../core/contracts';
import type { CoordinateFrameId, QuatTuple, RigidTransform3D, Vec3Tuple } from '../core/coordinateFrames';

/**
 * D4 Region-Specific External Skin Registration.
 *
 * - Stores validated EXTERNAL SKIN landmark correspondences (explicitly separated from
 *   internal bony coordinates via subcutaneous soft-tissue offsets) for all 6 regions:
 *   `head_face`, `neck_bp`, `thorax_abd`, `spine_pain`, `hip`, `lower_limb`.
 * - Every region provides >= 3 non-collinear registration landmarks + held-out validation landmark(s).
 * - Implements weighted rigid Kabsch (`fitKabschRigid`, proper SO(3) det=+1 via Horn 4x4 eigen),
 *   bounded Umeyama similarity (`fitBoundedUmeyama`), explicit `T_patient_probe = inv(T_camera_patient) * T_camera_probe`,
 *   XR-to-webcam frame alignment, and drift/posture/side/landmark-set invalidation.
 */

export type LandmarkValidationRole = 'registration' | 'held_out_validation';

export interface ExternalSkinLandmarkDef {
  id: string;
  label: string;
  regionId: BodyRegionId;
  anatomicalKind: 'external_skin';
  validationRole: LandmarkValidationRole;
  /** Canonical Right-side WHOLE_BODY external skin position in metres. */
  canonicalWorldRightM: Vec3Tuple;
  /** Underlying internal bony coordinate (Right-side WHOLE_BODY metres) for audit separation. */
  internalBoneRefWorldRightM: Vec3Tuple;
  /** Outward soft-tissue thickness offset from internal bony reference to palpable skin (metres). */
  subcutaneousOffsetM: number;
  sideDependent: boolean;
  postureSensitive?: boolean;
}

export interface ResolvedSkinLandmark {
  id: string;
  label: string;
  regionId: BodyRegionId;
  side: BodyLaterality;
  anatomicalKind: 'external_skin';
  validationRole: LandmarkValidationRole;
  positionWorldM: Vec3Tuple;
  internalBoneRefWorldM: Vec3Tuple;
  subcutaneousOffsetM: number;
}

export interface KabschFitOptions {
  fromFrame?: CoordinateFrameId;
  toFrame?: CoordinateFrameId;
  weights?: ReadonlyArray<number>;
  heldOutSource?: ReadonlyArray<Vec3Tuple>;
  heldOutTarget?: ReadonlyArray<Vec3Tuple>;
  minCollinearityRatio?: number;
}

export interface UmeyamaFitOptions extends KabschFitOptions {
  minScale?: number;
  maxScale?: number;
}

export interface RegistrationFitResult {
  valid: boolean;
  reason?: string;
  transform: RigidTransform3D;
  scale: number;
  scaleClamped: boolean;
  pointCount: number;
  perPointErrorsM: number[];
  rmsErrorM: number;
  p95ErrorM: number;
  maxErrorM: number;
  heldOutErrorsM: number[];
  heldOutRmsM: number | null;
  collinearityRatio: number;
}

export interface BodyRegistrationContext {
  regionId: BodyRegionId;
  side: BodyLaterality;
  postureKey: string;
  landmarkIds: ReadonlyArray<string>;
}

export interface RegistrationValidityReport {
  valid: boolean;
  reason?: string;
  rmsErrorM: number;
  maxErrorM: number;
  heldOutRmsM: number | null;
}

export const REGION_POD_OFFSETS_RIGHT: Record<BodyRegionId, Vec3Tuple> = {
  head_face: [0.0, 0.565, 0.0],
  neck_bp: [-0.085, 0.41, -0.005],
  thorax_abd: [-0.065, 0.15, 0.02],
  spine_pain: [0.0, -0.04, -0.04],
  hip: [-0.082, -0.135, -0.002],
  lower_limb: [-0.078, -0.62, -0.025],
  upper_limb: [-0.235, 0.10, -0.025],
};

/**
 * Post-v5.1 midline pod world offsets matching `src/regions.ts` (`x = 0` for all 7 pods).
 */
export const REGION_MIDLINE_POD_WORLD_OFFSETS: Record<BodyRegionId, Vec3Tuple> = {
  head_face: [0.0, 0.565, 0.0],
  neck_bp: [0.0, 0.410, -0.005],
  thorax_abd: [0.0, 0.150, 0.020],
  spine_pain: [0.0, -0.040, -0.040],
  hip: [0.0, -0.135, -0.002],
  lower_limb: [0.0, -0.620, -0.025],
  upper_limb: [0.0, -0.040, -0.025],
};

/**
 * Canonical Right-side WHOLE_BODY anatomical radial core X offset (metres; negate for Left side).
 */
export const REGION_ANATOMICAL_CORE_X_RIGHT: Record<BodyRegionId, number> = {
  head_face: 0.0,
  neck_bp: -0.055,
  thorax_abd: -0.065,
  spine_pain: 0.0,
  hip: -0.088,
  lower_limb: -0.088,
  upper_limb: -0.235,
};

/**
 * Validated external palpable skin correspondences per region (Right side canonical WHOLE_BODY).
 * Every point includes its underlying internal bony reference so skin vs bone are never conflated.
 */
export const REGION_EXTERNAL_SKIN_LANDMARKS: Record<BodyRegionId, ReadonlyArray<ExternalSkinLandmarkDef>> = {
  head_face: [
    {
      id: 'nasion_glabella_skin',
      label: 'Nasion / Glabella (Skin)',
      regionId: 'head_face',
      anatomicalKind: 'external_skin',
      validationRole: 'registration',
      canonicalWorldRightM: [0.0, 0.625, 0.095],
      internalBoneRefWorldRightM: [0.0, 0.625, 0.088],
      subcutaneousOffsetM: 0.007,
      sideDependent: false,
    },
    {
      id: 'tragus_skin',
      label: 'Tragus (Pre-auricular Skin)',
      regionId: 'head_face',
      anatomicalKind: 'external_skin',
      validationRole: 'registration',
      canonicalWorldRightM: [-0.078, 0.562, 0.002],
      internalBoneRefWorldRightM: [-0.071, 0.560, -0.004],
      subcutaneousOffsetM: 0.009,
      sideDependent: true,
      postureSensitive: true,
    },
    {
      id: 'menton_chin_skin',
      label: 'Menton / Chin Symphysis (Skin)',
      regionId: 'head_face',
      anatomicalKind: 'external_skin',
      validationRole: 'registration',
      canonicalWorldRightM: [0.0, 0.498, 0.082],
      internalBoneRefWorldRightM: [0.0, 0.501, 0.073],
      subcutaneousOffsetM: 0.009,
      sideDependent: false,
      postureSensitive: true,
    },
    {
      id: 'mastoid_skin',
      label: 'Mastoid Tip (Post-auricular Skin)',
      regionId: 'head_face',
      anatomicalKind: 'external_skin',
      validationRole: 'registration',
      canonicalWorldRightM: [-0.076, 0.528, -0.028],
      internalBoneRefWorldRightM: [-0.073, 0.528, -0.016],
      subcutaneousOffsetM: 0.012,
      sideDependent: true,
      postureSensitive: true,
    },
    {
      id: 'supraorbital_rim_skin',
      label: 'Supraorbital Rim (Skin · Held-Out)',
      regionId: 'head_face',
      anatomicalKind: 'external_skin',
      validationRole: 'held_out_validation',
      canonicalWorldRightM: [-0.025, 0.628, 0.089],
      internalBoneRefWorldRightM: [-0.023, 0.627, 0.082],
      subcutaneousOffsetM: 0.007,
      sideDependent: true,
    },
  ],
  neck_bp: [
    {
      id: 'sternal_notch_skin',
      label: 'Suprasternal Notch (Skin)',
      regionId: 'neck_bp',
      anatomicalKind: 'external_skin',
      validationRole: 'registration',
      canonicalWorldRightM: [0.0, 0.404, 0.049],
      internalBoneRefWorldRightM: [0.0, 0.4039, 0.0408],
      subcutaneousOffsetM: 0.008,
      sideDependent: false,
    },
    {
      id: 'acromion_skin',
      label: 'Acromion Lateral Tip (Skin)',
      regionId: 'neck_bp',
      anatomicalKind: 'external_skin',
      validationRole: 'registration',
      canonicalWorldRightM: [-0.172, 0.422, -0.047],
      internalBoneRefWorldRightM: [-0.1617, 0.415, -0.0473],
      subcutaneousOffsetM: 0.012,
      sideDependent: true,
      postureSensitive: true,
    },
    {
      id: 'coracoid_skin',
      label: 'Coracoid Process (Anterior Skin)',
      regionId: 'neck_bp',
      anatomicalKind: 'external_skin',
      validationRole: 'registration',
      canonicalWorldRightM: [-0.175, 0.391, 0.020],
      internalBoneRefWorldRightM: [-0.1749, 0.3907, 0.0004],
      subcutaneousOffsetM: 0.020,
      sideDependent: true,
      postureSensitive: true,
    },
    {
      id: 'c6_cricoid_skin',
      label: 'Cricoid / C6 Anterior (Skin)',
      regionId: 'neck_bp',
      anatomicalKind: 'external_skin',
      validationRole: 'registration',
      canonicalWorldRightM: [0.0, 0.464, 0.024],
      internalBoneRefWorldRightM: [0.0, 0.464, 0.0096],
      subcutaneousOffsetM: 0.014,
      sideDependent: false,
      postureSensitive: true,
    },
    {
      id: 'clavicle_mid_skin',
      label: 'Mid-Clavicle (Skin · Held-Out)',
      regionId: 'neck_bp',
      anatomicalKind: 'external_skin',
      validationRole: 'held_out_validation',
      canonicalWorldRightM: [-0.078, 0.408, 0.028],
      internalBoneRefWorldRightM: [-0.078, 0.406, 0.019],
      subcutaneousOffsetM: 0.009,
      sideDependent: true,
    },
  ],
  thorax_abd: [
    {
      id: 'xiphoid_skin',
      label: 'Xiphisternal Junction (Skin)',
      regionId: 'thorax_abd',
      anatomicalKind: 'external_skin',
      validationRole: 'registration',
      canonicalWorldRightM: [0.0, 0.235, 0.118],
      internalBoneRefWorldRightM: [0.0, 0.235, 0.1036],
      subcutaneousOffsetM: 0.014,
      sideDependent: false,
    },
    {
      id: 'sternal_notch_thorax_skin',
      label: 'Sternal Notch (Thorax Upper Skin)',
      regionId: 'thorax_abd',
      anatomicalKind: 'external_skin',
      validationRole: 'registration',
      canonicalWorldRightM: [0.0, 0.404, 0.049],
      internalBoneRefWorldRightM: [0.0, 0.4039, 0.0408],
      subcutaneousOffsetM: 0.008,
      sideDependent: false,
    },
    {
      id: 'asis_thorax_skin',
      label: 'ASIS Prominence (Skin)',
      regionId: 'thorax_abd',
      anatomicalKind: 'external_skin',
      validationRole: 'registration',
      canonicalWorldRightM: [-0.127, -0.055, 0.074],
      internalBoneRefWorldRightM: [-0.12065, -0.05496, 0.0559],
      subcutaneousOffsetM: 0.019,
      sideDependent: true,
    },
    {
      id: 'rib5_midaxillary_skin',
      label: '5th Rib Mid-Axillary (Skin)',
      regionId: 'thorax_abd',
      anatomicalKind: 'external_skin',
      validationRole: 'registration',
      canonicalWorldRightM: [-0.142, 0.296, 0.002],
      internalBoneRefWorldRightM: [-0.124, 0.297, 0.002],
      subcutaneousOffsetM: 0.018,
      sideDependent: true,
    },
    {
      id: 'umbilicus_skin',
      label: 'Umbilicus (Skin · Held-Out)',
      regionId: 'thorax_abd',
      anatomicalKind: 'external_skin',
      validationRole: 'held_out_validation',
      canonicalWorldRightM: [0.0, 0.039, 0.116],
      internalBoneRefWorldRightM: [0.0, 0.0394, 0.100],
      subcutaneousOffsetM: 0.016,
      sideDependent: false,
    },
  ],
  spine_pain: [
    {
      id: 'psis_skin',
      label: 'PSIS Dimple (Skin)',
      regionId: 'spine_pain',
      anatomicalKind: 'external_skin',
      validationRole: 'registration',
      canonicalWorldRightM: [-0.049, -0.042, -0.098],
      internalBoneRefWorldRightM: [-0.0474, -0.0419, -0.0744],
      subcutaneousOffsetM: 0.024,
      sideDependent: true,
    },
    {
      id: 'l3_spinous_skin',
      label: 'L3 Spinous Process (Skin)',
      regionId: 'spine_pain',
      anatomicalKind: 'external_skin',
      validationRole: 'registration',
      canonicalWorldRightM: [0.0, 0.030, -0.086],
      internalBoneRefWorldRightM: [0.0004, 0.0295, -0.0585],
      subcutaneousOffsetM: 0.028,
      sideDependent: false,
    },
    {
      id: 'sacral_hiatus_skin',
      label: 'Sacral Hiatus (Skin)',
      regionId: 'spine_pain',
      anatomicalKind: 'external_skin',
      validationRole: 'registration',
      canonicalWorldRightM: [0.0, -0.119, -0.102],
      internalBoneRefWorldRightM: [-0.0009, -0.1193, -0.0822],
      subcutaneousOffsetM: 0.020,
      sideDependent: false,
    },
    {
      id: 'tuffier_iliac_crest_skin',
      label: 'Iliac Crest Tuffier Line (Skin · Held-Out)',
      regionId: 'spine_pain',
      anatomicalKind: 'external_skin',
      validationRole: 'held_out_validation',
      canonicalWorldRightM: [-0.108, 0.001, -0.056],
      internalBoneRefWorldRightM: [-0.0975, 0.0006, -0.0233],
      subcutaneousOffsetM: 0.034,
      sideDependent: true,
    },
  ],
  hip: [
    {
      id: 'asis_hip_skin',
      label: 'ASIS Prominence (Skin)',
      regionId: 'hip',
      anatomicalKind: 'external_skin',
      validationRole: 'registration',
      canonicalWorldRightM: [-0.127, -0.055, 0.074],
      internalBoneRefWorldRightM: [-0.12065, -0.05496, 0.0559],
      subcutaneousOffsetM: 0.019,
      sideDependent: true,
    },
    {
      id: 'pubic_symphysis_skin',
      label: 'Pubic Symphysis (External Skin)',
      regionId: 'hip',
      anatomicalKind: 'external_skin',
      validationRole: 'registration',
      canonicalWorldRightM: [0.0, -0.156, 0.062],
      internalBoneRefWorldRightM: [0.0, -0.15625, 0.04244],
      subcutaneousOffsetM: 0.020,
      sideDependent: false,
    },
    {
      id: 'greater_trochanter_skin',
      label: 'Greater Trochanter (Lateral Skin)',
      regionId: 'hip',
      anatomicalKind: 'external_skin',
      validationRole: 'registration',
      canonicalWorldRightM: [-0.168, -0.157, -0.014],
      internalBoneRefWorldRightM: [-0.1455, -0.1568, -0.0145],
      subcutaneousOffsetM: 0.023,
      sideDependent: true,
    },
    {
      id: 'aiis_inguinal_mid_skin',
      label: 'Inguinal Crease Midpoint (Skin · Held-Out)',
      regionId: 'hip',
      anatomicalKind: 'external_skin',
      validationRole: 'held_out_validation',
      canonicalWorldRightM: [-0.072, -0.112, 0.068],
      internalBoneRefWorldRightM: [-0.07479, -0.11808, 0.00011],
      subcutaneousOffsetM: 0.068,
      sideDependent: true,
    },
  ],
  lower_limb: [
    {
      id: 'med_fem_condyle_skin',
      label: 'Medial Femoral Condyle (Skin)',
      regionId: 'lower_limb',
      anatomicalKind: 'external_skin',
      validationRole: 'registration',
      canonicalWorldRightM: [-0.038, -0.548, 0.008],
      internalBoneRefWorldRightM: [-0.0337, -0.5482, -0.0119],
      subcutaneousOffsetM: 0.020,
      sideDependent: true,
    },
    {
      id: 'patella_apex_skin',
      label: 'Patella Anterior Apex (Skin)',
      regionId: 'lower_limb',
      anatomicalKind: 'external_skin',
      validationRole: 'registration',
      canonicalWorldRightM: [-0.086, -0.556, 0.040],
      internalBoneRefWorldRightM: [-0.0863, -0.5566, 0.0075],
      subcutaneousOffsetM: 0.033,
      sideDependent: true,
    },
    {
      id: 'med_malleolus_skin',
      label: 'Medial Malleolus (Skin)',
      regionId: 'lower_limb',
      anatomicalKind: 'external_skin',
      validationRole: 'registration',
      canonicalWorldRightM: [-0.032, -0.915, -0.010],
      internalBoneRefWorldRightM: [-0.0261, -0.9104, -0.0372],
      subcutaneousOffsetM: 0.028,
      sideDependent: true,
    },
    {
      id: 'fibular_head_skin',
      label: 'Fibular Head (Lateral Skin · Held-Out)',
      regionId: 'lower_limb',
      anatomicalKind: 'external_skin',
      validationRole: 'held_out_validation',
      canonicalWorldRightM: [-0.125, -0.592, -0.019],
      internalBoneRefWorldRightM: [-0.1125, -0.5926, -0.0441],
      subcutaneousOffsetM: 0.028,
      sideDependent: true,
    },
  ],
  upper_limb: [
    {
      id: 'acromion_ul_skin',
      label: 'Acromion Lateral Tip (Skin)',
      regionId: 'upper_limb',
      anatomicalKind: 'external_skin',
      validationRole: 'registration',
      canonicalWorldRightM: [-0.172, 0.422, -0.047],
      internalBoneRefWorldRightM: [-0.1617, 0.415, -0.0473],
      subcutaneousOffsetM: 0.012,
      sideDependent: true,
      postureSensitive: true,
    },
    {
      id: 'lat_epicondyle_skin',
      label: 'Lateral Humeral Epicondyle (Skin)',
      regionId: 'upper_limb',
      anatomicalKind: 'external_skin',
      validationRole: 'registration',
      canonicalWorldRightM: [-0.255, 0.115, -0.032],
      internalBoneRefWorldRightM: [-0.246, 0.115, -0.032],
      subcutaneousOffsetM: 0.009,
      sideDependent: true,
      postureSensitive: true,
    },
    {
      id: 'ulnar_styloid_skin',
      label: 'Ulnar Styloid / Distal Wrist (Skin)',
      regionId: 'upper_limb',
      anatomicalKind: 'external_skin',
      validationRole: 'registration',
      canonicalWorldRightM: [-0.265, -0.145, -0.025],
      internalBoneRefWorldRightM: [-0.259, -0.145, -0.025],
      subcutaneousOffsetM: 0.006,
      sideDependent: true,
      postureSensitive: true,
    },
    {
      id: 'pisiform_carpal_skin',
      label: 'Pisiform / Palmar Wrist Crease (Skin · Held-Out)',
      regionId: 'upper_limb',
      anatomicalKind: 'external_skin',
      validationRole: 'held_out_validation',
      canonicalWorldRightM: [-0.245, -0.148, -0.005],
      internalBoneRefWorldRightM: [-0.244, -0.148, -0.011],
      subcutaneousOffsetM: 0.006,
      sideDependent: true,
      postureSensitive: true,
    },
  ],
};

export function getRegionExternalLandmarks(
  regionId: BodyRegionId,
  side: BodyLaterality = 'right',
): ResolvedSkinLandmark[] {
  const sx = side === 'left' ? -1 : 1;
  return REGION_EXTERNAL_SKIN_LANDMARKS[regionId].map((lm) => ({
    id: lm.id,
    label: lm.label,
    regionId: lm.regionId,
    side,
    anatomicalKind: 'external_skin',
    validationRole: lm.validationRole,
    positionWorldM: [
      lm.canonicalWorldRightM[0] * sx,
      lm.canonicalWorldRightM[1],
      lm.canonicalWorldRightM[2],
    ],
    internalBoneRefWorldM: [
      lm.internalBoneRefWorldRightM[0] * sx,
      lm.internalBoneRefWorldRightM[1],
      lm.internalBoneRefWorldRightM[2],
    ],
    subcutaneousOffsetM: lm.subcutaneousOffsetM,
  }));
}

/* ------------------------------------------------------------------ Linear Algebra & Horn 4x4 Solver */

function jacobiSym(AIn: Float64Array, n: number): { values: Float64Array; vectors: Float64Array } {
  const A = Float64Array.from(AIn);
  const V = new Float64Array(n * n);
  for (let i = 0; i < n; i++) V[i * n + i] = 1;
  for (let sweep = 0; sweep < 32; sweep++) {
    let off = 0;
    for (let p = 0; p < n - 1; p++) {
      for (let q = p + 1; q < n; q++) {
        const apq = A[p * n + q];
        off += apq * apq;
        if (Math.abs(apq) < 1e-15) continue;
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
    if (off < 1e-24) break;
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

function solveWeightedAlignment(
  sourcePoints: ReadonlyArray<Vec3Tuple>,
  targetPoints: ReadonlyArray<Vec3Tuple>,
  options: KabschFitOptions,
  allowScale: boolean,
  minScale = 0.70,
  maxScale = 1.45,
): RegistrationFitResult {
  const fromFrame = options.fromFrame ?? 'PHYSICAL_SUBJECT';
  const toFrame = options.toFrame ?? 'WHOLE_BODY';
  const minCollinearityRatio = options.minCollinearityRatio ?? 1e-4;
  const n = sourcePoints.length;

  const fail = (reason: string, colRatio = 0): RegistrationFitResult => ({
    valid: false,
    reason,
    transform: {
      fromFrame,
      toFrame,
      translationM: [0, 0, 0],
      rotationQuat: [0, 0, 0, 1],
      determinantSign: 1,
    },
    scale: 1,
    scaleClamped: false,
    pointCount: n,
    perPointErrorsM: [],
    rmsErrorM: Number.POSITIVE_INFINITY,
    p95ErrorM: Number.POSITIVE_INFINITY,
    maxErrorM: Number.POSITIVE_INFINITY,
    heldOutErrorsM: [],
    heldOutRmsM: null,
    collinearityRatio: colRatio,
  });

  if (n < 3 || n !== targetPoints.length) {
    return fail(`requires_at_least_3_matching_points:got_${n}`);
  }

  const weights = new Array<number>(n);
  let wSum = 0;
  for (let i = 0; i < n; i++) {
    const w = options.weights ? options.weights[i] : 1;
    if (!Number.isFinite(w) || w <= 0) return fail('invalid_non_positive_weight');
    weights[i] = w;
    wSum += w;
  }
  const wn = weights.map((w) => w / wSum);

  const pMean: Vec3Tuple = [0, 0, 0];
  const qMean: Vec3Tuple = [0, 0, 0];
  for (let i = 0; i < n; i++) {
    pMean[0] += wn[i] * sourcePoints[i][0];
    pMean[1] += wn[i] * sourcePoints[i][1];
    pMean[2] += wn[i] * sourcePoints[i][2];
    qMean[0] += wn[i] * targetPoints[i][0];
    qMean[1] += wn[i] * targetPoints[i][1];
    qMean[2] += wn[i] * targetPoints[i][2];
  }

  // Check source collinearity via 3x3 weighted scatter matrix eigenvalues
  const Pcov = new Float64Array(9);
  const S = new Float64Array(9); // sum w_i * p'_i * q'_i^T
  let varP = 0;
  for (let i = 0; i < n; i++) {
    const px = sourcePoints[i][0] - pMean[0];
    const py = sourcePoints[i][1] - pMean[1];
    const pz = sourcePoints[i][2] - pMean[2];
    const qx = targetPoints[i][0] - qMean[0];
    const qy = targetPoints[i][1] - qMean[1];
    const qz = targetPoints[i][2] - qMean[2];
    const w = wn[i];
    varP += w * (px * px + py * py + pz * pz);

    Pcov[0] += w * px * px; Pcov[1] += w * px * py; Pcov[2] += w * px * pz;
    Pcov[4] += w * py * py; Pcov[5] += w * py * pz; Pcov[8] += w * pz * pz;

    S[0] += w * px * qx; S[1] += w * px * qy; S[2] += w * px * qz;
    S[3] += w * py * qx; S[4] += w * py * qy; S[5] += w * py * qz;
    S[6] += w * pz * qx; S[7] += w * pz * qy; S[8] += w * pz * qz;
  }
  Pcov[3] = Pcov[1];
  Pcov[6] = Pcov[2];
  Pcov[7] = Pcov[5];

  const eigP = jacobiSym(Pcov, 3); // ascending: index 2 largest, index 1 second
  const collinearityRatio = eigP.values[2] > 1e-12 ? eigP.values[1] / eigP.values[2] : 0;
  if (eigP.values[2] < 1e-7 || collinearityRatio < minCollinearityRatio) {
    return fail(`collinear_or_degenerate_landmarks:ratio=${collinearityRatio.toExponential(2)}`, collinearityRatio);
  }

  // Horn's 4x4 symmetric matrix N for quaternion (w, x, y, z) maximizing q'^T R p'
  const Sxx = S[0], Sxy = S[1], Sxz = S[2];
  const Syx = S[3], Syy = S[4], Syz = S[5];
  const Szx = S[6], Szy = S[7], Szz = S[8];
  const N = Float64Array.from([
    Sxx + Syy + Szz, Syz - Szy,       Szx - Sxz,       Sxy - Syx,
    Syz - Szy,       Sxx - Syy - Szz, Sxy + Syx,       Szx + Sxz,
    Szx - Sxz,       Sxy + Syx,      -Sxx + Syy - Szz, Syz + Szy,
    Sxy - Syx,       Szx + Sxz,       Syz + Szy,      -Sxx - Syy + Szz,
  ]);
  const eigN = jacobiSym(N, 4);
  // Largest eigenvalue is column 3
  let qw = eigN.vectors[0 * 4 + 3];
  let qx = eigN.vectors[1 * 4 + 3];
  let qy = eigN.vectors[2 * 4 + 3];
  let qz = eigN.vectors[3 * 4 + 3];
  if (qw < 0) {
    qw = -qw; qx = -qx; qy = -qy; qz = -qz;
  }
  const quat = new THREE.Quaternion(qx, qy, qz, qw).normalize();
  const rotQuat: QuatTuple = [quat.x, quat.y, quat.z, quat.w];

  let scale = 1;
  let scaleClamped = false;
  if (allowScale && varP > 1e-12) {
    const m = new THREE.Matrix4().makeRotationFromQuaternion(quat).elements;
    // trace(R * S) where R is 3x3 rotation (column-major in THREE m)
    const R = [
      m[0], m[4], m[8],
      m[1], m[5], m[9],
      m[2], m[6], m[10],
    ];
    let trRS = 0;
    for (let r = 0; r < 3; r++) {
      for (let c = 0; c < 3; c++) trRS += R[r * 3 + c] * S[c * 3 + r];
    }
    const rawScale = trRS / varP;
    if (rawScale < minScale) {
      scale = minScale;
      scaleClamped = true;
    } else if (rawScale > maxScale) {
      scale = maxScale;
      scaleClamped = true;
    } else {
      scale = rawScale;
    }
  }

  const pMeanRot = new THREE.Vector3(...pMean).applyQuaternion(quat).multiplyScalar(scale);
  const t: Vec3Tuple = [
    qMean[0] - pMeanRot.x,
    qMean[1] - pMeanRot.y,
    qMean[2] - pMeanRot.z,
  ];

  const applyPt = (pt: Vec3Tuple): Vec3Tuple => {
    const v = new THREE.Vector3(...pt).applyQuaternion(quat).multiplyScalar(scale);
    return [v.x + t[0], v.y + t[1], v.z + t[2]];
  };

  const perPointErrorsM = sourcePoints.map((pt, i) => {
    const pred = applyPt(pt);
    const tgt = targetPoints[i];
    return Math.hypot(pred[0] - tgt[0], pred[1] - tgt[1], pred[2] - tgt[2]);
  });
  const sortedErr = [...perPointErrorsM].sort((a, b) => a - b);
  const rmsErrorM = Math.sqrt(perPointErrorsM.reduce((a, e) => a + e * e, 0) / n);
  const p95ErrorM = sortedErr[Math.min(n - 1, Math.ceil(0.95 * n) - 1)];
  const maxErrorM = sortedErr[n - 1];

  let heldOutErrorsM: number[] = [];
  let heldOutRmsM: number | null = null;
  if (
    options.heldOutSource &&
    options.heldOutTarget &&
    options.heldOutSource.length > 0 &&
    options.heldOutSource.length === options.heldOutTarget.length
  ) {
    heldOutErrorsM = options.heldOutSource.map((pt, i) => {
      const pred = applyPt(pt);
      const tgt = options.heldOutTarget![i];
      return Math.hypot(pred[0] - tgt[0], pred[1] - tgt[1], pred[2] - tgt[2]);
    });
    heldOutRmsM = Math.sqrt(
      heldOutErrorsM.reduce((a, e) => a + e * e, 0) / heldOutErrorsM.length,
    );
  }

  return {
    valid: true,
    transform: {
      fromFrame,
      toFrame,
      translationM: t,
      rotationQuat: rotQuat,
      determinantSign: 1,
    },
    scale,
    scaleClamped,
    pointCount: n,
    perPointErrorsM,
    rmsErrorM,
    p95ErrorM,
    maxErrorM,
    heldOutErrorsM,
    heldOutRmsM,
    collinearityRatio,
  };
}

/** Weighted rigid Kabsch alignment (det = +1 proper SO(3), scale = 1.0). */
export function fitKabschRigid(
  sourcePoints: ReadonlyArray<Vec3Tuple>,
  targetPoints: ReadonlyArray<Vec3Tuple>,
  options: KabschFitOptions = {},
): RegistrationFitResult {
  return solveWeightedAlignment(sourcePoints, targetPoints, options, false, 1, 1);
}

/** Weighted bounded Umeyama similarity alignment (det = +1, scale clamped to physiological bounds). */
export function fitBoundedUmeyama(
  sourcePoints: ReadonlyArray<Vec3Tuple>,
  targetPoints: ReadonlyArray<Vec3Tuple>,
  options: UmeyamaFitOptions = {},
): RegistrationFitResult {
  return solveWeightedAlignment(
    sourcePoints,
    targetPoints,
    options,
    true,
    options.minScale ?? 0.70,
    options.maxScale ?? 1.45,
  );
}

/* ------------------------------------------------------------------ Frame Composition & XR-to-Webcam Alignment */

/**
 * Explicitly compute `T_patient_probe = inv(T_camera_patient) * T_camera_probe`.
 * Enforces matching camera reference frames so patient and probe transforms never silently drift apart.
 */
export function computePatientProbeTransform(
  T_camera_patient: RigidTransform3D,
  T_camera_probe: RigidTransform3D,
): RigidTransform3D {
  if (T_camera_patient.toFrame !== T_camera_probe.toFrame) {
    throw new Error(
      `Camera frame mismatch: T_camera_patient.toFrame (${T_camera_patient.toFrame}) !== T_camera_probe.toFrame (${T_camera_probe.toFrame})`,
    );
  }
  // inv(T_camera_patient) maps toFrame -> fromFrame (camera -> patient)
  const qPInv = new THREE.Quaternion(...T_camera_patient.rotationQuat).invert().normalize();
  const tPInv = new THREE.Vector3(...T_camera_patient.translationM).negate().applyQuaternion(qPInv);

  const qProbe = new THREE.Quaternion(...T_camera_probe.rotationQuat).normalize();
  const tRes = new THREE.Vector3(...T_camera_probe.translationM).applyQuaternion(qPInv).add(tPInv);
  const qRes = qPInv.multiply(qProbe).normalize();

  return {
    fromFrame: T_camera_probe.fromFrame,
    toFrame: T_camera_patient.fromFrame,
    translationM: [tRes.x, tRes.y, tRes.z],
    rotationQuat: [qRes.x, qRes.y, qRes.z, qRes.w],
    determinantSign: ((T_camera_patient.determinantSign ?? 1) * (T_camera_probe.determinantSign ?? 1)) as 1 | -1,
  };
}

/** Align XR local frame (`XR_LOCAL`) to webcam camera frame (`WEBCAM_CAM`) using paired 3D anchor points. */
export function alignXrAndWebcamFrames(
  xrPointsM: ReadonlyArray<Vec3Tuple>,
  webcamPointsM: ReadonlyArray<Vec3Tuple>,
  options: KabschFitOptions = {},
): RegistrationFitResult {
  return fitKabschRigid(xrPointsM, webcamPointsM, {
    ...options,
    fromFrame: options.fromFrame ?? 'XR_LOCAL',
    toFrame: options.toFrame ?? 'WEBCAM_CAM',
  });
}

/* ------------------------------------------------------------------ Drift / Posture / Side / Landmark-Set Manager */

export class BodyRegistrationManager {
  private activeContext: BodyRegistrationContext | null = null;
  private activeFit: RegistrationFitResult | null = null;
  private calibratedAtMs = 0;
  private calibrationRevision = 0;
  private invalidatedReason: string | null = null;

  registerRegion(
    context: BodyRegistrationContext,
    observedPointsM: ReadonlyArray<Vec3Tuple>,
    options: {
      useUmeyama?: boolean;
      weights?: ReadonlyArray<number>;
      heldOutLandmarkId?: string;
      heldOutObservedM?: Vec3Tuple;
      fromFrame?: CoordinateFrameId;
      timestampMs?: number;
      minScale?: number;
      maxScale?: number;
    } = {},
  ): RegistrationFitResult {
    const resolved = getRegionExternalLandmarks(context.regionId, context.side);
    const byId = new Map(resolved.map((l) => [l.id, l]));
    const targetPoints: Vec3Tuple[] = [];
    for (const id of context.landmarkIds) {
      const lm = byId.get(id);
      if (!lm) {
        this.activeContext = null;
        this.activeFit = null;
        this.invalidatedReason = `unknown_landmark_for_region:${context.regionId}:${id}`;
        return fitKabschRigid([], [], {});
      }
      targetPoints.push(lm.positionWorldM);
    }

    let heldOutSource: Vec3Tuple[] | undefined;
    let heldOutTarget: Vec3Tuple[] | undefined;
    if (options.heldOutLandmarkId && options.heldOutObservedM) {
      const hoLm = byId.get(options.heldOutLandmarkId);
      if (hoLm) {
        heldOutSource = [options.heldOutObservedM];
        heldOutTarget = [hoLm.positionWorldM];
      }
    }

    const fit = options.useUmeyama
      ? fitBoundedUmeyama(observedPointsM, targetPoints, {
          fromFrame: options.fromFrame ?? 'PHYSICAL_SUBJECT',
          toFrame: 'WHOLE_BODY',
          weights: options.weights,
          heldOutSource,
          heldOutTarget,
          minScale: options.minScale,
          maxScale: options.maxScale,
        })
      : fitKabschRigid(observedPointsM, targetPoints, {
          fromFrame: options.fromFrame ?? 'PHYSICAL_SUBJECT',
          toFrame: 'WHOLE_BODY',
          weights: options.weights,
          heldOutSource,
          heldOutTarget,
        });

    if (fit.valid) {
      this.activeContext = {
        regionId: context.regionId,
        side: context.side,
        postureKey: context.postureKey,
        landmarkIds: [...context.landmarkIds],
      };
      this.activeFit = fit;
      this.calibratedAtMs = options.timestampMs ?? 0;
      this.calibrationRevision++;
      this.invalidatedReason = null;
    } else {
      this.activeFit = null;
      this.invalidatedReason = fit.reason ?? 'registration_fit_failed';
    }
    return fit;
  }

  validate(
    current: BodyRegistrationContext,
    driftCheck?: {
      observedPointsM?: ReadonlyArray<Vec3Tuple>;
      heldOutLandmarkId?: string;
      heldOutObservedM?: Vec3Tuple;
      currentTimestampMs?: number;
      maxDriftM?: number;
      maxAgeMs?: number;
    },
  ): RegistrationValidityReport {
    if (!this.activeContext || !this.activeFit || !this.activeFit.valid) {
      return {
        valid: false,
        reason: this.invalidatedReason ?? 'unregistered',
        rmsErrorM: Number.POSITIVE_INFINITY,
        maxErrorM: Number.POSITIVE_INFINITY,
        heldOutRmsM: null,
      };
    }

    if (this.activeContext.regionId !== current.regionId) {
      this.invalidate(`region_changed:${this.activeContext.regionId}->${current.regionId}`);
    } else if (this.activeContext.side !== current.side) {
      this.invalidate(`laterality_changed:${this.activeContext.side}->${current.side}`);
    } else if (this.activeContext.postureKey !== current.postureKey) {
      this.invalidate(`posture_changed:${this.activeContext.postureKey}->${current.postureKey}`);
    } else if (
      this.activeContext.landmarkIds.length !== current.landmarkIds.length ||
      this.activeContext.landmarkIds.some((id, idx) => id !== current.landmarkIds[idx])
    ) {
      this.invalidate('landmark_set_changed');
    }

    if (this.invalidatedReason) {
      return {
        valid: false,
        reason: this.invalidatedReason,
        rmsErrorM: Number.POSITIVE_INFINITY,
        maxErrorM: Number.POSITIVE_INFINITY,
        heldOutRmsM: null,
      };
    }

    const priorFit = this.activeFit;
    const maxDriftM = driftCheck?.maxDriftM ?? 0.025;
    if (
      driftCheck?.maxAgeMs !== undefined &&
      driftCheck.currentTimestampMs !== undefined &&
      driftCheck.currentTimestampMs - this.calibratedAtMs > driftCheck.maxAgeMs
    ) {
      this.invalidate('registration_age_exceeded');
      return {
        valid: false,
        reason: 'registration_age_exceeded',
        rmsErrorM: priorFit.rmsErrorM,
        maxErrorM: priorFit.maxErrorM,
        heldOutRmsM: priorFit.heldOutRmsM,
      };
    }

    if (driftCheck?.heldOutLandmarkId && driftCheck.heldOutObservedM) {
      const resolved = getRegionExternalLandmarks(current.regionId, current.side);
      const lm = resolved.find((l) => l.id === driftCheck.heldOutLandmarkId);
      if (lm) {
        const q = new THREE.Quaternion(...priorFit.transform.rotationQuat);
        const v = new THREE.Vector3(...driftCheck.heldOutObservedM)
          .applyQuaternion(q)
          .multiplyScalar(priorFit.scale);
        const pred: Vec3Tuple = [
          v.x + priorFit.transform.translationM[0],
          v.y + priorFit.transform.translationM[1],
          v.z + priorFit.transform.translationM[2],
        ];
        const drift = Math.hypot(
          pred[0] - lm.positionWorldM[0],
          pred[1] - lm.positionWorldM[1],
          pred[2] - lm.positionWorldM[2],
        );
        if (drift > maxDriftM) {
          this.invalidate(`held_out_drift_exceeded:${(drift * 1000).toFixed(1)}mm`);
          return {
            valid: false,
            reason: this.invalidatedReason ?? 'held_out_drift_exceeded',
            rmsErrorM: priorFit.rmsErrorM,
            maxErrorM: Math.max(priorFit.maxErrorM, drift),
            heldOutRmsM: drift,
          };
        }
      }
    }

    return {
      valid: true,
      rmsErrorM: this.activeFit.rmsErrorM,
      maxErrorM: this.activeFit.maxErrorM,
      heldOutRmsM: this.activeFit.heldOutRmsM,
    };
  }

  invalidate(reason: string): void {
    this.invalidatedReason = reason;
    this.activeFit = null;
  }

  getActiveRegistration(): {
    context: BodyRegistrationContext | null;
    fit: RegistrationFitResult | null;
    calibrationRevision: number;
    invalidatedReason: string | null;
  } {
    return {
      context: this.activeContext,
      fit: this.activeFit,
      calibrationRevision: this.calibrationRevision,
      invalidatedReason: this.invalidatedReason,
    };
  }
}
