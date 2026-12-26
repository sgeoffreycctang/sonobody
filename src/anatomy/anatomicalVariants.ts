import type { BodyRegionId, ValidationStatus } from '../core/contracts';
import type { Vec3Tuple } from '../core/coordinateFrames';
import type { AnatomicalGraphData } from './anatomicalGraph';

export type AnatomicalVariantId =
  | 'canonical'
  | 'c5_anterior_scalene_piercing'
  | 'high_median_ulnar_bifurcation'
  | 'high_sciatic_bifurcation';

export interface AnatomicalVariantSpec {
  id: AnatomicalVariantId;
  label: string;
  region: BodyRegionId | 'all';
  prevalenceFrac: number;
  clinicalSignificance: string;
  affectedStructures: string[];
  validationStatus: ValidationStatus;
}

const VARIANTS: readonly AnatomicalVariantSpec[] = [
  {
    id: 'canonical',
    label: 'Canonical Textbook Anatomy',
    region: 'all',
    prevalenceFrac: 0.72,
    clinicalSignificance: 'Standard textbook neurovascular & fascial course derived from Z-Anatomy.',
    affectedStructures: [],
    validationStatus: 'z_anatomy_measured',
  },
  {
    id: 'c5_anterior_scalene_piercing',
    label: 'C5 Anterior Scalene Piercing Variant',
    region: 'neck_bp',
    prevalenceFrac: 0.14,
    clinicalSignificance:
      'C5 ventral ramus pierces or courses anterior to the anterior scalene muscle belly (~13–15% prevalence), separating superficially from C6/C7 in the interscalene block view.',
    affectedStructures: ['bp_c5', 'scalenus_ant'],
    validationStatus: 'reconstructed_from_references',
  },
  {
    id: 'high_median_ulnar_bifurcation',
    label: 'High Median / Ulnar Cord Takeoff Variant',
    region: 'neck_bp',
    prevalenceFrac: 0.08,
    clinicalSignificance:
      'Early proximal union/division of lateral & medial roots of median nerve and ulnar nerve within the infraclavicular / proximal axillary space (~8% prevalence).',
    affectedStructures: ['bp_lat_cord', 'bp_med_cord', 'median_n', 'ulnar_n'],
    validationStatus: 'reconstructed_from_references',
  },
  {
    id: 'high_sciatic_bifurcation',
    label: 'High Sciatic Bifurcation Variant',
    region: 'lower_limb',
    prevalenceFrac: 0.12,
    clinicalSignificance:
      'Tibial and common fibular divisions separate high in the thigh / subgluteal space rather than distal popliteal fossa (~12% prevalence); requires dual-sheath local anesthetic spread.',
    affectedStructures: ['sciatic_n', 'tibial_n', 'common_fibular_n', 'vl_paraneural'],
    validationStatus: 'reconstructed_from_references',
  },
];

export function listAnatomicalVariants(region?: BodyRegionId): AnatomicalVariantSpec[] {
  if (!region) return [...VARIANTS];
  return VARIANTS.filter((v) => v.region === 'all' || v.region === region);
}

export function getAnatomicalVariant(id: AnatomicalVariantId): AnatomicalVariantSpec {
  return VARIANTS.find((v) => v.id === id) ?? VARIANTS[0];
}

/**
 * Compute smooth deterministic spatial displacement (metres, pod-local Three.js frame)
 * for a given anatomical variant without mutating base geometry buffers.
 */
export function computeVariantDisplacementM(
  variantId: AnatomicalVariantId,
  region: BodyRegionId,
  structureId: string,
  pointLocalM: Vec3Tuple,
): Vec3Tuple {
  if (variantId === 'canonical') return [0, 0, 0];

  const isLeft = structureId.endsWith('_l');
  const baseId = isLeft ? structureId.slice(0, -2) : structureId;
  const xSign = isLeft ? -1 : 1;

  if (variantId === 'c5_anterior_scalene_piercing' && region === 'neck_bp' && baseId === 'bp_c5') {
    // At interscalene level (Three.js y in [0.040..0.075], centered around C6 y=0.050),
    // shift C5 anteriorly (+Z_three) and slightly medially (+X_three right / -X_three left) into/through scalenus_ant belly
    const y = pointLocalM[1];
    const w = Math.max(0, Math.min(1, 1 - Math.abs(y - 0.055) / 0.024));
    const smoothW = w * w * (3 - 2 * w);
    return [xSign * 0.0038 * smoothW, 0, 0.0062 * smoothW];
  }

  if (variantId === 'high_median_ulnar_bifurcation' && region === 'neck_bp') {
    if (baseId === 'median_n') {
      const y = pointLocalM[1];
      const w = Math.max(0, Math.min(1, 1 - Math.abs(y + 0.045) / 0.035));
      return [xSign * 0.0025 * w, 0.0040 * w, 0.0020 * w];
    }
    if (baseId === 'ulnar_n') {
      const y = pointLocalM[1];
      const w = Math.max(0, Math.min(1, 1 - Math.abs(y + 0.045) / 0.035));
      return [xSign * 0.0032 * w, 0.0035 * w, -0.0025 * w];
    }
  }

  if (variantId === 'high_sciatic_bifurcation' && region === 'lower_limb') {
    // Separate tibial (medial) and common fibular (lateral) higher in mid/distal thigh (Three.js y > 0.14)
    const y = pointLocalM[1];
    const w = Math.max(0, Math.min(1, (y - 0.12) / 0.16));
    if (baseId === 'tibial_n') return [xSign * 0.0045 * w, 0, 0];
    if (baseId === 'common_fibular_n') return [xSign * -0.0055 * w, 0, -0.0020 * w];
  }

  return [0, 0, 0];
}

export function applyVariantToPoint(
  variantId: AnatomicalVariantId,
  region: BodyRegionId,
  structureId: string,
  pointLocalM: Vec3Tuple,
): Vec3Tuple {
  const [dx, dy, dz] = computeVariantDisplacementM(variantId, region, structureId, pointLocalM);
  return [pointLocalM[0] + dx, pointLocalM[1] + dy, pointLocalM[2] + dz];
}

export function describeVariantGraphImpact(
  graphData: AnatomicalGraphData,
  variantId: AnatomicalVariantId,
): { variant: AnatomicalVariantSpec; affectedNodeCount: number; regionNodes: string[] } {
  const spec = getAnatomicalVariant(variantId);
  const matching = graphData.nodes.filter(
    (n) => (spec.region === 'all' || n.region === spec.region) && spec.affectedStructures.includes(n.id),
  );
  return {
    variant: spec,
    affectedNodeCount: matching.length,
    regionNodes: matching.map((n) => `${n.region}:${n.id}`),
  };
}
