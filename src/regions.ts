import * as THREE from 'three';

export type BodyRegionId = 'head_face' | 'neck_bp' | 'thorax_abd' | 'spine_pain' | 'hip' | 'lower_limb';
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

export interface RegionValidationDisclosure {
  regionId: BodyRegionId;
  provenanceSummary: string;
  validationStatusLabel: string;
  clinicalValidationPending: boolean;
  hardwareTrackingValidationPending: boolean;
  educationNotice: string;
}

export const REGION_VALIDATION_DISCLOSURES: Readonly<Record<BodyRegionId, RegionValidationDisclosure>> = {
  head_face: {
    regionId: 'head_face',
    provenanceSummary: 'Z-Anatomy Startup.blend craniofacial structures + reconstructed peripheral branches & SMAS sheets.',
    validationStatusLabel: 'IMPLEMENTED — CLINICAL VALIDATION PENDING',
    clinicalValidationPending: true,
    hardwareTrackingValidationPending: true,
    educationNotice: 'Synthetic anatomical simulation for educational training only; phone poses drive model slicing rather than live volunteer imaging.',
  },
  neck_bp: {
    regionId: 'neck_bp',
    provenanceSummary: 'Primary benchmark: Z-Anatomy Startup.blend + reconstructed C5-T1/trunk/cord/terminal junctions & CCB posture.',
    validationStatusLabel: 'IMPLEMENTED — CLINICAL VALIDATION PENDING',
    clinicalValidationPending: true,
    hardwareTrackingValidationPending: true,
    educationNotice: 'Synthetic anatomical simulation for educational training only; not patient-specific or clinical procedure guidance.',
  },
  thorax_abd: {
    regionId: 'thorax_abd',
    provenanceSummary: 'Z-Anatomy thoracic/abdominal wall, fascial sheets & pleural dome + compartment-filled musculature.',
    validationStatusLabel: 'IMPLEMENTED — CLINICAL VALIDATION PENDING',
    clinicalValidationPending: true,
    hardwareTrackingValidationPending: true,
    educationNotice: 'Synthetic anatomical simulation for educational training only; not patient-specific or clinical procedure guidance.',
  },
  spine_pain: {
    regionId: 'spine_pain',
    provenanceSummary: 'Z-Anatomy neuraxial/lumbar/sacral anatomy + swept-tube dorsal rami, medial branches & ligamentous layers.',
    validationStatusLabel: 'IMPLEMENTED — CLINICAL VALIDATION PENDING',
    clinicalValidationPending: true,
    hardwareTrackingValidationPending: true,
    educationNotice: 'Synthetic anatomical simulation for educational training only; not patient-specific or clinical procedure guidance.',
  },
  hip: {
    regionId: 'hip',
    provenanceSummary: 'Z-Anatomy pelvic/femoral model (R05 open sheets repaired watertight in v4.0) + PENG/IFICB/SFICB/FEM targets.',
    validationStatusLabel: 'IMPLEMENTED — CLINICAL VALIDATION PENDING',
    clinicalValidationPending: true,
    hardwareTrackingValidationPending: true,
    educationNotice: 'Synthetic anatomical simulation for educational training only; not patient-specific or clinical procedure guidance.',
  },
  lower_limb: {
    regionId: 'lower_limb',
    provenanceSummary: 'Z-Anatomy thigh/popliteal/ankle structures + peripheral cutaneous/genicular branches & retinacula.',
    validationStatusLabel: 'IMPLEMENTED — CLINICAL VALIDATION PENDING',
    clinicalValidationPending: true,
    hardwareTrackingValidationPending: true,
    educationNotice: 'Synthetic anatomical simulation for educational training only; not patient-specific or clinical procedure guidance.',
  },
};

export const UPCOMING_REGIONS: ReadonlyArray<{ id: string; label: string; note: string }> = [];

export const REGION_DEFS: Record<BodyRegionId, RegionDef> = {
  head_face: {
    id: 'head_face',
    label: 'Head & Craniofacial',
    shortLabel: 'Head · Face',
    ready: true,
    manifestPath: 'models/head_face_v1_manifest.json',
    glbPath: 'models/head_face_v1.glb',
    podOriginBlender: [-0.015, 0.000, 1.565],
    podWorldOffset: [-0.015, 0.565, 0.000],
    overviewCam: { pos: [-0.22, 0.62, 0.48], target: [-0.015, 0.575, 0.0] },
    layerDefs: [
      { name: 'Skull & Spine', cats: ['bone'], color: '#ece1c8', on: true },
      { name: 'TMJ Disc & Capsule', cats: ['cartilage', 'capsule'], color: '#a9d2e6', on: true },
      { name: 'Muscles', cats: ['muscle'], color: '#b8473f', on: true },
      { name: 'Salivary Glands', cats: ['gland'], color: '#d67a72', on: true },
      { name: 'SMAS & Fasciae', cats: ['fascia'], color: '#dfe8ef', on: false },
      { name: 'Arteries', cats: ['artery'], color: '#c42f29', on: true },
      { name: 'Veins', cats: ['vein'], color: '#3553a3', on: true },
      { name: 'Cranial Nerves', cats: ['nerve', 'articular_nerve'], color: '#efc531', on: true },
      { name: 'Skin', cats: ['skin'], color: '#e9c4aa', on: false },
    ],
    dissectHide: [
      [],
      [
        'platysma', 'inv_cerv_fascia', 'smas_fascia', 'masseteric_fascia', 'temp_fascia_sup',
        'frontalis', 'orbicularis_oculi', 'orbicularis_oris', 'zygomaticus_maj', 'zygomaticus_min',
        'levator_labii_sup', 'levator_labii_alae', 'parotid_gland', 'scm',
      ],
      [
        'platysma', 'inv_cerv_fascia', 'smas_fascia', 'masseteric_fascia', 'temp_fascia_sup',
        'deep_temp_fascia', 'frontalis', 'orbicularis_oculi', 'orbicularis_oris', 'zygomaticus_maj',
        'zygomaticus_min', 'levator_labii_sup', 'levator_labii_alae', 'parotid_gland', 'scm',
        'masseter_sup', 'masseter_deep', 'temporalis', 'trapezius_desc', 'splenius_cap',
        'semispinalis_cap', 'digastric_ant', 'digastric_post', 'mylohyoid', 'submand_gland',
      ],
    ],
  },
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
  thorax_abd: {
    id: 'thorax_abd',
    label: 'Thorax & Abdomen',
    shortLabel: 'Thorax · Abd',
    ready: true,
    manifestPath: 'models/thorax_abd_v1_manifest.json',
    glbPath: 'models/thorax_abd_v1.glb',
    podOriginBlender: [-0.065, -0.020, 1.150],
    podWorldOffset: [-0.065, 0.150, 0.020],
    overviewCam: { pos: [-0.30, 0.22, 0.72], target: [-0.065, 0.14, 0.02] },
    layerDefs: [
      { name: 'Bone & Rib', cats: ['bone', 'cartilage'], color: '#ece1c8', on: true },
      { name: 'Muscle', cats: ['muscle'], color: '#b8473f', on: true },
      { name: 'Fasciae & Sheaths', cats: ['fascia'], color: '#dfe8ef', on: false },
      { name: 'Pleura & Lung', cats: ['pleura', 'lung'], color: '#9ee6ff', on: true },
      { name: 'Liver & Kidney', cats: ['gland'], color: '#c46b64', on: true },
      { name: 'Ligaments', cats: ['ligament'], color: '#e3dac4', on: true },
      { name: 'Arteries', cats: ['artery'], color: '#c42f29', on: true },
      { name: 'Veins', cats: ['vein'], color: '#3553a3', on: true },
      { name: 'Nerves', cats: ['nerve'], color: '#efc531', on: true },
      { name: 'Skin', cats: ['skin'], color: '#e9c4aa', on: false },
    ],
    dissectHide: [
      [],
      ['pec_fascia', 'pec_maj_clav', 'pec_maj_stern', 'ext_obl', 'ant_rectus_sheath', 'lat_dorsi', 'trapezius_desc', 'trapezius_trans', 'trapezius_asc'],
      [
        'pec_fascia', 'clavipect_fascia', 'pec_maj_clav', 'pec_maj_stern', 'pec_minor',
        'ext_obl', 'int_obl', 'ant_rectus_sheath', 'rectus_abd', 'lat_dorsi',
        'trapezius_desc', 'trapezius_trans', 'trapezius_asc', 'rhomboid_maj', 'rhomboid_min',
      ],
    ],
  },
  spine_pain: {
    id: 'spine_pain',
    label: 'Spine & Chronic Pain',
    shortLabel: 'Spine · Pain',
    ready: true,
    manifestPath: 'models/spine_pain_v1_manifest.json',
    glbPath: 'models/spine_pain_v1.glb',
    podOriginBlender: [0.0, 0.040, 0.960],
    podWorldOffset: [0.0, -0.040, -0.040],
    overviewCam: { pos: [-0.22, 0.06, -0.58], target: [0.0, -0.04, -0.04] },
    layerDefs: [
      { name: 'Vertebrae & Sacrum', cats: ['bone'], color: '#ece1c8', on: true },
      { name: 'Discs & Symphysis', cats: ['cartilage'], color: '#a9d2e6', on: true },
      { name: 'Muscle', cats: ['muscle'], color: '#b8473f', on: true },
      { name: 'Dura & Fascia', cats: ['fascia'], color: '#dfe8ef', on: false },
      { name: 'Thecal Sac (CSF)', cats: ['capsule'], color: '#73c6ea', on: true },
      { name: 'Ligaments', cats: ['ligament'], color: '#e3dac4', on: true },
      { name: 'Arteries', cats: ['artery'], color: '#c42f29', on: true },
      { name: 'Nerves & Cauda', cats: ['nerve', 'articular_nerve'], color: '#efc531', on: true },
      { name: 'Skin', cats: ['skin'], color: '#e9c4aa', on: false },
    ],
    dissectHide: [
      [],
      ['glut_max_r', 'glut_max_l', 'tlf_post_r', 'tlf_post_l', 'iliocostalis_r', 'iliocostalis_l'],
      [
        'glut_max_r', 'glut_max_l', 'glut_med_r', 'glut_med_l', 'tlf_post_r', 'tlf_post_l',
        'tlf_mid_r', 'tlf_mid_l', 'iliocostalis_r', 'iliocostalis_l', 'longissimus_r', 'longissimus_l',
        'multifidus_r', 'multifidus_l',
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
  lower_limb: {
    id: 'lower_limb',
    label: 'Lower Limb',
    shortLabel: 'Lower Limb',
    ready: true,
    manifestPath: 'models/lower_limb_v1_manifest.json',
    glbPath: 'models/lower_limb_v1.glb',
    podOriginBlender: [-0.078, 0.025, 0.380],
    podWorldOffset: [-0.078, -0.620, -0.025],
    overviewCam: { pos: [-0.34, -0.56, 0.92], target: [-0.078, -0.60, -0.025] },
    layerDefs: [
      { name: 'Bone', cats: ['bone'], color: '#ece1c8', on: true },
      { name: 'Menisci', cats: ['cartilage'], color: '#a9d2e6', on: true },
      { name: 'Muscle', cats: ['muscle'], color: '#b8473f', on: true },
      { name: 'Fasciae & Sheaths', cats: ['fascia'], color: '#dfe8ef', on: false },
      { name: 'Capsule / Ligament', cats: ['capsule', 'ligament'], color: '#e3dac4', on: true },
      { name: 'Arteries', cats: ['artery'], color: '#c42f29', on: true },
      { name: 'Veins', cats: ['vein'], color: '#3553a3', on: true },
      { name: 'Nerves', cats: ['nerve', 'articular_nerve'], color: '#efc531', on: true },
      { name: 'Skin', cats: ['skin'], color: '#e9c4aa', on: false },
    ],
    dissectHide: [
      [],
      ['fascia_lata', 'crural_fascia', 'popliteal_fascia', 'sartorius', 'gastroc_med', 'gastroc_lat'],
      [
        'fascia_lata', 'it_tract', 'crural_fascia', 'popliteal_fascia', 'vasoadductor_mem',
        'sartorius', 'rectus_fem', 'gracilis', 'biceps_fem_long', 'semitendinosus', 'gastroc_med', 'gastroc_lat', 'soleus',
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
