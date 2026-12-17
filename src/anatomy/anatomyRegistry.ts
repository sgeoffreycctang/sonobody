import type { BodyRegionId, ValidationStatus } from '../core/contracts';
import type { Vec3Tuple } from '../core/coordinateFrames';

export interface RegionPodSpec {
  id: BodyRegionId;
  stem: string;
  label: string;
  glbPath: string;
  manifestPath: string;
  originBlender: Vec3Tuple;
  podWorldOffset: Vec3Tuple;
  asymmetricBilateral: boolean;
  expectedMinimumStructures: number;
}

export const REGION_POD_SPECS: Record<BodyRegionId, RegionPodSpec> = {
  head_face: {
    id: 'head_face',
    stem: 'head_face_v1',
    label: 'Head & Craniofacial',
    glbPath: 'models/head_face_v1.glb',
    manifestPath: 'models/head_face_v1_manifest.json',
    originBlender: [0.0, 0.0, 1.565],
    podWorldOffset: [0.0, 0.565, 0.0],
    asymmetricBilateral: true,
    expectedMinimumStructures: 75,
  },
  neck_bp: {
    id: 'neck_bp',
    stem: 'neck_bp_v1',
    label: 'Neck · BP · Shoulder',
    glbPath: 'models/neck_bp_v1.glb',
    manifestPath: 'models/neck_bp_v1_manifest.json',
    originBlender: [0.0, 0.005, 1.41],
    podWorldOffset: [0.0, 0.41, -0.005],
    asymmetricBilateral: true,
    expectedMinimumStructures: 175,
  },
  thorax_abd: {
    id: 'thorax_abd',
    stem: 'thorax_abd_v1',
    label: 'Thorax & Abdomen',
    glbPath: 'models/thorax_abd_v1.glb',
    manifestPath: 'models/thorax_abd_v1_manifest.json',
    originBlender: [0.0, -0.02, 1.15],
    podWorldOffset: [0.0, 0.15, 0.02],
    asymmetricBilateral: true,
    expectedMinimumStructures: 115,
  },
  spine_pain: {
    id: 'spine_pain',
    stem: 'spine_pain_v1',
    label: 'Spine & Chronic Pain',
    glbPath: 'models/spine_pain_v1.glb',
    manifestPath: 'models/spine_pain_v1_manifest.json',
    originBlender: [0.0, 0.04, 0.96],
    podWorldOffset: [0.0, -0.04, -0.04],
    asymmetricBilateral: true,
    expectedMinimumStructures: 88,
  },
  hip: {
    id: 'hip',
    stem: 'hip_v2',
    label: 'Hip & Pelvis',
    glbPath: 'models/hip_v2.glb',
    manifestPath: 'models/hip_v2_manifest.json',
    originBlender: [0.0, 0.002, 0.865],
    podWorldOffset: [0.0, -0.135, -0.002],
    asymmetricBilateral: true,
    expectedMinimumStructures: 150,
  },
  lower_limb: {
    id: 'lower_limb',
    stem: 'lower_limb_v1',
    label: 'Lower Limb',
    glbPath: 'models/lower_limb_v1.glb',
    manifestPath: 'models/lower_limb_v1_manifest.json',
    originBlender: [0.0, 0.025, 0.38],
    podWorldOffset: [0.0, -0.62, -0.025],
    asymmetricBilateral: true,
    expectedMinimumStructures: 120,
  },
  upper_limb: {
    id: 'upper_limb',
    stem: 'upper_limb_v1',
    label: 'Upper Limb & Hand',
    glbPath: 'models/upper_limb_v1.glb',
    manifestPath: 'models/upper_limb_v1_manifest.json',
    originBlender: [0.0, 0.025, 0.96],
    podWorldOffset: [0.0, -0.04, -0.025],
    asymmetricBilateral: true,
    expectedMinimumStructures: 120,
  },
};

export const ALL_REGION_IDS: readonly BodyRegionId[] = [
  'head_face',
  'neck_bp',
  'thorax_abd',
  'spine_pain',
  'hip',
  'lower_limb',
  'upper_limb',
];

export interface StructureProvenanceRecord {
  id: string;
  region: BodyRegionId;
  sourceObject?: string;
  provenanceClass: string;
  validationStatus: ValidationStatus;
}

export class AnatomyRegistry {
  private readonly recordsByKey: Map<string, StructureProvenanceRecord>;

  constructor(records: readonly StructureProvenanceRecord[] = []) {
    this.recordsByKey = new Map<string, StructureProvenanceRecord>();
    for (const r of records) {
      this.recordsByKey.set(`${r.region}:${r.id}`, r);
    }
  }

  register(record: StructureProvenanceRecord): void {
    this.recordsByKey.set(`${record.region}:${record.id}`, record);
  }

  getPodSpec(region: BodyRegionId): RegionPodSpec {
    return REGION_POD_SPECS[region];
  }

  getRecord(region: BodyRegionId, structureId: string): StructureProvenanceRecord | undefined {
    return this.recordsByKey.get(`${region}:${structureId}`);
  }

  listRegionRecords(region: BodyRegionId): StructureProvenanceRecord[] {
    const out: StructureProvenanceRecord[] = [];
    for (const r of this.recordsByKey.values()) {
      if (r.region === region) out.push(r);
    }
    return out;
  }

  count(): number {
    return this.recordsByKey.size;
  }
}
