import * as THREE from 'three';

export type BodyRegionId = 'neck_bp' | 'hip';
export type BodyLaterality = 'right' | 'left';

export interface PresetPositioning {
  regionId: BodyRegionId;
  postureTitle: string;
  postureSteps: string;
  nonNeutral?: boolean;
  calTap1Base: string;
  calTap2Base: string;
  tap1SidePrefix?: boolean;
  tap2SidePrefix?: boolean;
  /** Unified Whole-Body Three.js world coords (metres) for Right side; X is mirrored when side==='left'. */
  calWorld1: [number, number, number];
  calWorld2: [number, number, number];
  tagHint: string;
}

export interface RegionLayerDef {
  name: string;
  cats: string[];
  ids?: string[];
  color: string;
  on: boolean;
}

export interface RegionDef {
  id: BodyRegionId;
  label: string;
  shortLabel: string;
  ready: boolean;
  manifestPath: string;
  glbPath: string;
  podOriginBlender: [number, number, number];
  podWorldOffset: [number, number, number];
  overviewCam: { pos: [number, number, number]; target: [number, number, number] };
  layerDefs: RegionLayerDef[];
  dissectHide: string[][];
}

export const WHOLE_BODY_CAM: { pos: [number, number, number]; target: [number, number, number] } = {
  pos: [-0.36, 0.24, 2.25],
  target: [-0.03, 0.04, 0.0],
};

export const UPCOMING_REGIONS = [
  { id: 'thorax_abd', label: 'Thorax & Abdomen', note: 'PECS I/II, SAP, ESP, TAP, Rectus, QL (Phase 2)' },
  { id: 'spine_pain', label: 'Spine & Chronic Pain', note: 'Lumbar Neuraxial, Facet/MBB, SIJ, Posterior Blocks (Phase 3)' },
  { id: 'lower_limb', label: 'Lower Limb', note: 'Adductor Canal, Popliteal Sciatic, iPACK, Ankle (Phase 3)' },
] as const;

export const REGION_DEFS: Record<BodyRegionId, RegionDef> = {
  neck_bp: {
    id: 'neck_bp',
    label: 'Neck · BP · Shoulder',
    shortLabel: 'Neck · BP',
    ready: true,
    manifestPath: 'models/neck_bp_v1_manifest.json',
    glbPath: 'models/neck_bp_v1.glb',
    podOriginBlender: [-0.085, 0.005, 1.410],
    podWorldOffset: [-0.085, 0.410, -0.005],
    overviewCam: { pos: [-0.24, 0.56, 0.62], target: [-0.085, 0.425, 0.0] },
    layerDefs: [
      { name: 'Bone & Rib', cats: ['bone', 'cartilage'], color: '#ece1c8', on: true },
      { name: 'Muscle', cats: ['muscle'], color: '#b8473f', on: true },
      { name: 'Fasciae', cats: ['fascia'], color: '#dfe8ef', on: false },
      { name: 'Pleura & Lung', cats: ['pleura', 'lung'], color: '#9ee6ff', on: true },
      { name: 'Airway & Thyroid', cats: ['airway', 'gland'], color: '#d67a72', on: true },
      { name: 'Capsule / Ligament', cats: ['ligament', 'capsule'], color: '#e3dac4', on: true },
      { name: 'Arteries', cats: ['artery'], color: '#c42f29', on: true },
      { name: 'Veins', cats: ['vein'], color: '#3553a3', on: true },
      { name: 'Nerves / Plexus', cats: ['nerve'], color: '#efc531', on: true },
      { name: 'Lymph nodes', cats: ['node'], color: '#c8a3c2', on: true },
      { name: 'Bursae', cats: ['bursa'], color: '#9fd7ee', on: false },
      { name: 'Skin', cats: ['skin'], color: '#e9c4aa', on: false },
    ],
    dissectHide: [
      [],
      ['platysma', 'inv_cerv_fascia', 'pec_fascia', 'deltoid_fascia', 'scm', 'pec_maj_clav', 'pec_maj_stern', 'deltoid_clav', 'deltoid_acrom'],
      [
        'platysma', 'inv_cerv_fascia', 'pec_fascia', 'deltoid_fascia', 'scm', 'pec_maj_clav', 'pec_maj_stern',
        'deltoid_clav', 'deltoid_acrom', 'deltoid_spin', 'omohyoid', 'sternohyoid', 'sternothyroid',
        'pec_minor', 'subclavius', 'clavipect_fascia', 'trapezius_asc', 'trapezius_trans', 'trapezius_desc',
      ],
    ],
  },
  hip: {
    id: 'hip',
    label: 'Hip & Pelvis',
    shortLabel: 'Hip · Pelvis',
    ready: true,
    manifestPath: 'models/hip_v2_manifest.json',
    glbPath: 'models/hip_v2.glb',
    podOriginBlender: [-0.082, 0.002, 0.865],
    podWorldOffset: [-0.082, -0.135, -0.002],
    overviewCam: { pos: [-0.24, -0.04, 0.56], target: [-0.082, -0.135, 0.0] },
    layerDefs: [
      { name: 'Bone', cats: ['bone', 'cartilage'], color: '#ece1c8', on: true },
      { name: 'Muscle', cats: ['muscle'], color: '#b8473f', on: true },
      {
        name: 'Abdominal wall',
        cats: [],
        ids: ['ext_oblique', 'int_oblique', 'transversus', 'rectus_abd', 'pyramidalis'],
        color: '#9a4a42',
        on: false,
      },
      { name: 'Fascia iliaca', cats: [], ids: ['fascia_iliaca', 'iliopect_arch'], color: '#cfe0f0', on: true },
      { name: 'Fascia lata & septa', cats: ['fascia'], color: '#dfe8ef', on: false },
      { name: 'Ligament / capsule', cats: ['ligament', 'capsule', 'labrum'], color: '#e3dac4', on: true },
      { name: 'Arteries', cats: ['artery'], color: '#c42f29', on: true },
      { name: 'Veins', cats: ['vein'], color: '#3553a3', on: true },
      { name: 'Nerves', cats: ['nerve', 'articular_nerve'], color: '#efc531', on: true },
      { name: 'Bursae', cats: ['bursa'], color: '#9fd7ee', on: false },
      { name: 'Lymph nodes', cats: ['node'], color: '#c8a3c2', on: false },
      { name: 'Skin', cats: ['skin'], color: '#e9c4aa', on: false },
    ],
    dissectHide: [
      [],
      ['sartorius', 'rectus_fem', 'tfl', 'gracilis', 'add_longus', 'fascia_iliaca', 'iliopect_arch'],
      [
        'sartorius', 'rectus_fem', 'tfl', 'gracilis', 'add_longus', 'fascia_iliaca', 'iliopect_arch',
        'iliacus', 'psoas', 'psoas_tendon', 'pectineus', 'add_brevis', 'vastus_med', 'vastus_int', 'inguinal_lig',
      ],
    ],
  },
};

export function resolvePositioning(pos: PresetPositioning, side: BodyLaterality) {
  const sideWord = side === 'left' ? 'Left' : 'Right';
  const sign = side === 'left' ? -1 : 1;
  const tap1Label = pos.tap1SidePrefix ? `${sideWord} ${pos.calTap1Base}` : pos.calTap1Base;
  const tap2Label = pos.tap2SidePrefix ? `${sideWord} ${pos.calTap2Base}` : pos.calTap2Base;
  const calWorld1 = new THREE.Vector3(pos.calWorld1[0] * sign, pos.calWorld1[1], pos.calWorld1[2]);
  const calWorld2 = new THREE.Vector3(pos.calWorld2[0] * sign, pos.calWorld2[1], pos.calWorld2[2]);
  const postureSteps = pos.postureSteps.replace(/\bscanned\b/g, `${sideWord.toLowerCase()}`);
  return { tap1Label, tap2Label, calWorld1, calWorld2, postureSteps };
}
