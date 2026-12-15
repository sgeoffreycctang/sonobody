import rawMaterials from './biomechanicalMaterials.json' with { type: 'json' };
import type { StructureMeta } from '../tissues';

/**
 * Per-category and per-structure mechanical property model for SonoBody v4.0.
 *
 * Supplies soft-tissue compressibility, myofascial sliding coefficient, venous lumen
 * collapsibility, arterial systolic pulsatility, respiratory coupling, and the
 * zero-displacement rigid bone mask.
 *
 * NOTE: `stiffnessKPa` is strictly a relative geometric strain-weighting reference.
 * Contact metrics and deformation fields are strictly geometric displacement-driven
 * and NEVER infer or claim Newton forces from pose alone.
 */
export interface MechanicalProperties {
  category: string;
  structureId: string;
  compressibility: number;      // [0..1], 0 = rigid
  stiffnessKPa: number;         // reference relative modulus (kPa)
  fasciaSlidingCoeff: number;   // [0..1], tangential myofascial shear slip
  venousCompliance: number;     // [0..1], lumen collapsibility under indentation
  arterialPulsatility: number;  // [0..1], radial systolic distensibility
  respiratoryCoupling: number;  // [0..1], pleural/diaphragmatic motion coupling
  isRigidBone: boolean;
  rigidMask: 0 | 1;             // 1 = rigid bone zero-displacement mask
  poissonsRatio: number;        // [0.3..0.495]
}

type RawCategoryEntry = Omit<MechanicalProperties, 'category' | 'structureId' | 'rigidMask'> & {
  rigidMask: number;
};

const CATEGORIES = rawMaterials.categories as Record<string, RawCategoryEntry>;
const STRUCTURES = rawMaterials.structures as Record<string, Partial<RawCategoryEntry>>;

const DEFAULT_CATEGORY: RawCategoryEntry = CATEGORIES.fat ?? {
  compressibility: 0.75,
  stiffnessKPa: 12.0,
  fasciaSlidingCoeff: 0.5,
  venousCompliance: 0.0,
  arterialPulsatility: 0.0,
  respiratoryCoupling: 0.2,
  isRigidBone: false,
  rigidMask: 0,
  poissonsRatio: 0.48,
};

function clamp01(v: number): number {
  return Math.min(1, Math.max(0, Number.isFinite(v) ? v : 0));
}

export function listMechanicalCategories(): string[] {
  return Object.keys(CATEGORIES);
}

export function isRigidBoneCategory(category: string, structureId?: string): boolean {
  if (category === 'bone') return true;
  if (structureId && STRUCTURES[structureId]?.isRigidBone) return true;
  return !!CATEGORIES[category]?.isRigidBone;
}

export function mechanicalPropertiesForCategory(category: string): MechanicalProperties {
  const base = CATEGORIES[category] ?? DEFAULT_CATEGORY;
  const rigid = base.isRigidBone || category === 'bone';
  return {
    category,
    structureId: '',
    compressibility: rigid ? 0 : clamp01(base.compressibility),
    stiffnessKPa: Math.max(0.5, base.stiffnessKPa),
    fasciaSlidingCoeff: rigid ? 0 : clamp01(base.fasciaSlidingCoeff),
    venousCompliance: rigid ? 0 : clamp01(base.venousCompliance),
    arterialPulsatility: rigid ? 0 : clamp01(base.arterialPulsatility),
    respiratoryCoupling: rigid ? 0 : clamp01(base.respiratoryCoupling),
    isRigidBone: rigid,
    rigidMask: rigid ? 1 : 0,
    poissonsRatio: Math.min(0.495, Math.max(0.25, base.poissonsRatio)),
  };
}

export function mechanicalPropertiesFor(
  structureOrCategory: Pick<StructureMeta, 'id' | 'category'> | string,
  optionalStructureId?: string,
): MechanicalProperties {
  const category = typeof structureOrCategory === 'string'
    ? structureOrCategory
    : structureOrCategory.category;
  const structureId = typeof structureOrCategory === 'string'
    ? (optionalStructureId ?? '')
    : structureOrCategory.id;

  const base = CATEGORIES[category] ?? DEFAULT_CATEGORY;
  const over = structureId ? (STRUCTURES[structureId] ?? {}) : {};
  const merged = { ...base, ...over };
  const rigid = Boolean(merged.isRigidBone || category === 'bone' || merged.rigidMask === 1);

  return {
    category,
    structureId,
    compressibility: rigid ? 0 : clamp01(merged.compressibility),
    stiffnessKPa: Math.max(0.5, merged.stiffnessKPa),
    fasciaSlidingCoeff: rigid ? 0 : clamp01(merged.fasciaSlidingCoeff),
    venousCompliance: rigid ? 0 : clamp01(merged.venousCompliance),
    arterialPulsatility: rigid ? 0 : clamp01(merged.arterialPulsatility),
    respiratoryCoupling: rigid ? 0 : clamp01(merged.respiratoryCoupling),
    isRigidBone: rigid,
    rigidMask: rigid ? 1 : 0,
    poissonsRatio: Math.min(0.495, Math.max(0.25, merged.poissonsRatio)),
  };
}

/**
 * Pack mechanical properties for a structure manifest into a GPU-friendly Float32Array.
 * Stride = 8 floats per structure (index 0 = background fat matrix, 1..N = structures):
 *   [0] compressibility, [1] fasciaSlidingCoeff, [2] venousCompliance, [3] arterialPulsatility,
 *   [4] respiratoryCoupling, [5] rigidMask (0|1), [6] stiffnessKPa, [7] poissonsRatio
 */
export const MECHANICAL_TABLE_STRIDE = 8;

export function buildMechanicalTable(structs: ReadonlyArray<Pick<StructureMeta, 'id' | 'category'>>): Float32Array {
  const out = new Float32Array((structs.length + 1) * MECHANICAL_TABLE_STRIDE);
  const put = (slot: number, m: MechanicalProperties) => {
    const o = slot * MECHANICAL_TABLE_STRIDE;
    out[o] = m.compressibility;
    out[o + 1] = m.fasciaSlidingCoeff;
    out[o + 2] = m.venousCompliance;
    out[o + 3] = m.arterialPulsatility;
    out[o + 4] = m.respiratoryCoupling;
    out[o + 5] = m.rigidMask;
    out[o + 6] = m.stiffnessKPa;
    out[o + 7] = m.poissonsRatio;
  };
  put(0, mechanicalPropertiesForCategory('fat'));
  for (let i = 0; i < structs.length; i++) {
    put(i + 1, mechanicalPropertiesFor(structs[i]));
  }
  return out;
}
