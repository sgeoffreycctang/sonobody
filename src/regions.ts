import * as THREE from 'three';

export type BodyRegionId = 'head_face' | 'neck_bp' | 'thorax_abd' | 'spine_pain' | 'hip' | 'lower_limb' | 'upper_limb';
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
  asymmetricBilateral: boolean;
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
  target: [0.0, 0.04, 0.0],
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
    provenanceSummary: 'Z-Anatomy Startup.blend craniofacial, cranial nerves, cerebral/cerebellar/brainstem & CSF spaces + UW Brainder/White Matter Atlas (CC BY-SA 3.0) white-matter reference & reconstructed vertex scalp/SMAS sheets.',
    validationStatusLabel: 'IMPLEMENTED — CLINICAL VALIDATION PENDING',
    clinicalValidationPending: true,
    hardwareTrackingValidationPending: true,
    educationNotice: 'Synthetic anatomical simulation for educational training only; phone poses drive model slicing rather than live volunteer imaging.',
  },
  neck_bp: {
    regionId: 'neck_bp',
    provenanceSummary: 'Primary benchmark: bilateral midline Z-Anatomy Startup.blend + reconstructed C5-T1/trunk/cord/terminal junctions, asymmetric bilateral pleura/lung & CCB posture.',
    validationStatusLabel: 'IMPLEMENTED — CLINICAL VALIDATION PENDING',
    clinicalValidationPending: true,
    hardwareTrackingValidationPending: true,
    educationNotice: 'Synthetic anatomical simulation for educational training only; not patient-specific or clinical procedure guidance.',
  },
  thorax_abd: {
    regionId: 'thorax_abd',
    provenanceSummary: 'Asymmetric bilateral Z-Anatomy thoracic/abdominal wall, 3-lobe R / 2-lobe L lungs, myocardium/4-chamber heart, liver/spleen/stomach/pancreas/bowel + clean-room NLM Visible Human Female bilateral kidneys.',
    validationStatusLabel: 'IMPLEMENTED — CLINICAL VALIDATION PENDING',
    clinicalValidationPending: true,
    hardwareTrackingValidationPending: true,
    educationNotice: 'Synthetic anatomical simulation for educational training only; not patient-specific or clinical procedure guidance.',
  },
  spine_pain: {
    regionId: 'spine_pain',
    provenanceSummary: 'Bilateral Z-Anatomy neuraxial/lumbar/sacral anatomy + swept-tube dorsal rami, medial branches & ligamentous layers.',
    validationStatusLabel: 'IMPLEMENTED — CLINICAL VALIDATION PENDING',
    clinicalValidationPending: true,
    hardwareTrackingValidationPending: true,
    educationNotice: 'Synthetic anatomical simulation for educational training only; not patient-specific or clinical procedure guidance.',
  },
  hip: {
    regionId: 'hip',
    provenanceSummary: 'Bilateral midline Z-Anatomy pelvic/femoral model (R05 open sheets repaired watertight) + urinary bladder, rectum, pelvic fascia & PENG/IFICB/SFICB/FEM targets.',
    validationStatusLabel: 'IMPLEMENTED — CLINICAL VALIDATION PENDING',
    clinicalValidationPending: true,
    hardwareTrackingValidationPending: true,
    educationNotice: 'Synthetic anatomical simulation for educational training only; not patient-specific or clinical procedure guidance.',
  },
  lower_limb: {
    regionId: 'lower_limb',
    provenanceSummary: 'Bilateral midline Z-Anatomy thigh/popliteal/ankle structures + peripheral cutaneous/genicular branches, Hoffa fat pad, bursae & intrinsic plantar foot anatomy.',
    validationStatusLabel: 'IMPLEMENTED — CLINICAL VALIDATION PENDING',
    clinicalValidationPending: true,
    hardwareTrackingValidationPending: true,
    educationNotice: 'Synthetic anatomical simulation for educational training only; not patient-specific or clinical procedure guidance.',
  },
  upper_limb: {
    regionId: 'upper_limb',
    provenanceSummary: 'Bilateral midline Z-Anatomy arm, cubital fossa, forearm, wrist & hand bones/muscles/fasciae/retinaculum/vessels/nerves continuing from neck_bp.',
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
    asymmetricBilateral: true,
    manifestPath: 'models/head_face_v1_manifest.json',
    glbPath: 'models/head_face_v1.glb',
    podOriginBlender: [0.0, 0.000, 1.565],
    podWorldOffset: [0.0, 0.565, 0.000],
    overviewCam: { pos: [-0.24, 0.64, 0.50], target: [0.0, 0.585, 0.0] },
    layerDefs: [
      { name: 'Skull & Spine', cats: ['bone'], ids: ['gingiva'], color: '#ece1c8', on: true },
      { name: 'Brain & Meninges', cats: ['brain', 'meninges', 'fluid_viscus'], color: '#d7a4ae', on: true },
      {
        name: 'Orbits & Eyes',
        cats: ['eye'],
        ids: [
          'sclera_r', 'sclera_l', 'cornea_r', 'cornea_l', 'iris_r', 'iris_l',
          'lens_r', 'lens_l', 'eyeball_r', 'eyeball_l', 'anterior_chamber_r', 'anterior_chamber_l',
          'retina_r', 'retina_l', 'suspensory_lig_eye_r', 'suspensory_lig_eye_l',
          'optic_nerve_r', 'optic_nerve_l', 'optic_chiasm', 'optic_tract_r', 'optic_tract_l',
          'sup_rectus_r', 'sup_rectus_l', 'inf_rectus_r', 'inf_rectus_l',
          'med_rectus_r', 'med_rectus_l', 'lat_rectus_r', 'lat_rectus_l',
          'sup_oblique_r', 'sup_oblique_l', 'inf_oblique_r', 'inf_oblique_l',
          'levator_palpebrae_r', 'levator_palpebrae_l',
          'common_tendinous_ring_r', 'common_tendinous_ring_l', 'trochlea_so_r', 'trochlea_so_l',
          'lacrimal_gland_r', 'lacrimal_gland_l', 'lacrimal_sac_r', 'lacrimal_sac_l',
          'nasolacrimal_duct_r', 'nasolacrimal_duct_l',
        ],
        color: '#7fc7e8',
        on: true,
      },
      {
        name: 'Tongue, Oral & Pharynx',
        cats: [],
        ids: [
          'tongue', 'genioglossus', 'genioglossus_l', 'hyoglossus', 'hyoglossus_l',
          'geniohyoid', 'geniohyoid_l', 'stylohyoid', 'stylohyoid_l',
          'soft_palate', 'uvula', 'palatine_tonsil', 'palatine_tonsil_l',
          'sup_pharyngeal_constrictor', 'sup_pharyngeal_constrictor_l',
          'mid_pharyngeal_constrictor', 'mid_pharyngeal_constrictor_l',
          'inf_pharyngeal_constrictor', 'inf_pharyngeal_constrictor_l',
          'palatopharyngeus', 'palatopharyngeus_l', 'stylopharyngeus', 'stylopharyngeus_l',
          'submand_duct', 'submand_duct_l',
        ],
        color: '#d96b70',
        on: true,
      },
      { name: 'TMJ, Cartilage & Lig.', cats: ['cartilage', 'capsule', 'ligament'], color: '#a9d2e6', on: true },
      { name: 'Muscles', cats: ['muscle'], color: '#b8473f', on: true },
      { name: 'Glands (Salivary / Pit.)', cats: ['gland'], color: '#d67a72', on: true },
      { name: 'Lymph Nodes', cats: ['node'], color: '#c8a3c2', on: true },
      { name: 'Arteries', cats: ['artery'], color: '#c42f29', on: true },
      { name: 'Veins', cats: ['vein'], color: '#3553a3', on: true },
      { name: 'Cranial & Cervical Nerves', cats: ['nerve', 'articular_nerve'], color: '#efc531', on: true },
      {
        name: 'Eyelids & Tarsi',
        cats: [],
        ids: ['orbicularis_oculi_palp', 'orbicularis_oculi_palp_l', 'sup_tarsus_r', 'sup_tarsus_l', 'inf_tarsus_r', 'inf_tarsus_l'],
        color: '#c97165',
        on: true,
      },
      { name: 'Scalp & Orbital Fat', cats: ['fat'], color: '#e6c86e', on: false },
      { name: 'SMAS & Fasciae', cats: ['fascia'], color: '#dfe8ef', on: false },
      { name: 'Airway & Sinuses', cats: ['airway'], color: '#8ac5e0', on: true },
      { name: 'Skin', cats: ['skin'], color: '#e9c4aa', on: false },
    ],
    dissectHide: [
      [],
      [
        'platysma', 'inv_cerv_fascia', 'smas_fascia', 'masseteric_fascia', 'temp_fascia_sup',
        'scalp_subcutis', 'epicranial_aponeurosis', 'galea_aponeurotica', 'loose_areolar_scalp',
        'frontalis', 'orbicularis_oculi', 'orbicularis_oculi_palp', 'orbicularis_oris',
        'zygomaticus_maj', 'zygomaticus_min', 'levator_labii_sup', 'levator_labii_alae',
        'depressor_anguli_oris', 'depressor_labii_inf', 'mentalis', 'risorius', 'buccinator',
        'parotid_gland', 'scm',
      ],
      [
        'platysma', 'inv_cerv_fascia', 'smas_fascia', 'masseteric_fascia', 'temp_fascia_sup',
        'scalp_subcutis', 'epicranial_aponeurosis', 'galea_aponeurotica', 'loose_areolar_scalp', 'pericranium',
        'deep_temp_fascia', 'frontalis', 'orbicularis_oculi', 'orbicularis_oculi_palp', 'orbicularis_oris',
        'zygomaticus_maj', 'zygomaticus_min', 'levator_labii_sup', 'levator_labii_alae',
        'depressor_anguli_oris', 'depressor_labii_inf', 'levator_anguli_oris', 'mentalis', 'risorius', 'buccinator', 'nasalis',
        'parotid_gland', 'scm', 'masseter_sup', 'masseter_deep', 'temporalis', 'trapezius_desc', 'splenius_cap',
        'semispinalis_cap', 'digastric_ant', 'digastric_post', 'mylohyoid', 'submand_gland',
      ],
    ],
  },
  neck_bp: {
    id: 'neck_bp',
    label: 'Neck · BP · Shoulder',
    shortLabel: 'Neck · BP',
    ready: true,
    asymmetricBilateral: true,
    manifestPath: 'models/neck_bp_v1_manifest.json',
    glbPath: 'models/neck_bp_v1.glb',
    podOriginBlender: [0.0, 0.005, 1.410],
    podWorldOffset: [0.0, 0.410, -0.005],
    overviewCam: { pos: [-0.26, 0.56, 0.64], target: [0.0, 0.425, 0.0] },
    layerDefs: [
      { name: 'Bone & Rib', cats: ['bone', 'cartilage'], color: '#ece1c8', on: true },
      { name: 'Muscle & Tongue', cats: ['muscle'], color: '#b8473f', on: true },
      { name: 'Fasciae', cats: ['fascia'], color: '#dfe8ef', on: false },
      { name: 'Pleura & Lung', cats: ['pleura', 'lung'], color: '#9ee6ff', on: true },
      { name: 'Airway, Larynx & Glands', cats: ['airway', 'gland'], color: '#d67a72', on: true },
      { name: 'Spinal Cord & Dura', cats: ['brain', 'meninges'], color: '#efe5d6', on: true },
      { name: 'Capsule, Labrum & Lig.', cats: ['labrum', 'ligament', 'capsule'], color: '#e3dac4', on: true },
      { name: 'Arteries', cats: ['artery'], color: '#c42f29', on: true },
      { name: 'Veins', cats: ['vein'], color: '#3553a3', on: true },
      { name: 'Nerves / Plexus', cats: ['nerve'], color: '#efc531', on: true },
      { name: 'Lymph nodes', cats: ['node'], color: '#c8a3c2', on: true },
      { name: 'Bursae', cats: ['bursa'], color: '#9fd7ee', on: false },
      { name: 'Skin', cats: ['skin'], color: '#e9c4aa', on: false },
    ],
    dissectHide: [
      [],
      ['platysma', 'inv_cerv_fascia', 'pec_fascia', 'deltoid_fascia', 'scm', 'pec_maj_clav', 'pec_maj_stern', 'pec_maj_abd', 'deltoid_clav', 'deltoid_acrom', 'trapezius_desc'],
      [
        'platysma', 'inv_cerv_fascia', 'pec_fascia', 'deltoid_fascia', 'scm', 'pec_maj_clav', 'pec_maj_stern',
        'pec_maj_abd', 'deltoid_clav', 'deltoid_acrom', 'deltoid_spin', 'omohyoid', 'sternohyoid', 'digastric_ant',
        'pec_minor', 'subclavius', 'clavipect_fascia', 'trapezius_asc', 'trapezius_trans', 'trapezius_desc', 'splenius_cap',
      ],
    ],
  },
  thorax_abd: {
    id: 'thorax_abd',
    label: 'Thorax & Abdomen',
    shortLabel: 'Thorax · Abd',
    ready: true,
    asymmetricBilateral: true,
    manifestPath: 'models/thorax_abd_v1_manifest.json',
    glbPath: 'models/thorax_abd_v1.glb',
    podOriginBlender: [0.0, -0.020, 1.150],
    podWorldOffset: [0.0, 0.150, 0.020],
    overviewCam: { pos: [-0.32, 0.24, 0.78], target: [0.0, 0.14, 0.02] },
    layerDefs: [
      { name: 'Bone & Rib', cats: ['bone', 'cartilage'], color: '#ece1c8', on: true },
      { name: 'Muscle', cats: ['muscle'], color: '#b8473f', on: true },
      { name: 'Fasciae & Sheaths', cats: ['fascia'], color: '#dfe8ef', on: false },
      { name: 'Pleura & Lung', cats: ['pleura', 'lung'], color: '#9ee6ff', on: true },
      {
        name: 'Thoracic & Abdominal Viscera',
        cats: ['heart', 'blood', 'viscus', 'gland', 'fluid_viscus', 'fat', 'brain'],
        ids: ['renal_sinus_r', 'renal_sinus_l', 'greater_omentum', 'lesser_omentum', 'mesocolon', 'meso_appendix'],
        color: '#a84745',
        on: true,
      },
      { name: 'Bronchial Tree & Airway', cats: ['airway'], color: '#8ac5e0', on: true },
      { name: 'GI & Bowel', cats: ['bowel'], color: '#d48d7a', on: true },
      { name: 'Valves & Ligaments', cats: ['ligament'], color: '#e3dac4', on: true },
      { name: 'Arteries', cats: ['artery'], color: '#c42f29', on: true },
      { name: 'Veins', cats: ['vein'], color: '#3553a3', on: true },
      { name: 'Nerves', cats: ['nerve'], color: '#efc531', on: true },
      { name: 'Lymph nodes', cats: ['node'], color: '#c8a3c2', on: false },
      { name: 'Skin', cats: ['skin'], color: '#e9c4aa', on: false },
    ],
    dissectHide: [
      [],
      [
        'pec_fascia', 'pec_fascia_l', 'pec_maj_clav', 'pec_maj_clav_l', 'pec_maj_stern', 'pec_maj_stern_l',
        'ext_obl', 'ext_obl_l', 'ant_rectus_sheath', 'ant_rectus_sheath_l', 'lat_dorsi', 'lat_dorsi_l',
        'trapezius_desc', 'trapezius_desc_l', 'trapezius_trans', 'trapezius_trans_l', 'trapezius_asc', 'trapezius_asc_l',
      ],
      [
        'pec_fascia', 'pec_fascia_l', 'clavipect_fascia', 'clavipect_fascia_l',
        'pec_maj_clav', 'pec_maj_clav_l', 'pec_maj_stern', 'pec_maj_stern_l', 'pec_minor', 'pec_minor_l',
        'ext_obl', 'ext_obl_l', 'int_obl', 'int_obl_l', 'ant_rectus_sheath', 'ant_rectus_sheath_l',
        'rectus_abd', 'rectus_abd_l', 'lat_dorsi', 'lat_dorsi_l',
        'trapezius_desc', 'trapezius_desc_l', 'trapezius_trans', 'trapezius_trans_l',
        'trapezius_asc', 'trapezius_asc_l', 'rhomboid_maj', 'rhomboid_maj_l', 'rhomboid_min', 'rhomboid_min_l',
      ],
    ],
  },
  spine_pain: {
    id: 'spine_pain',
    label: 'Spine & Chronic Pain',
    shortLabel: 'Spine · Pain',
    ready: true,
    asymmetricBilateral: true,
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
      { name: 'Retroperitoneal Viscera', cats: ['viscus', 'fluid_viscus', 'gland', 'bowel', 'fat'], color: '#a84745', on: true },
      { name: 'Arteries', cats: ['artery'], color: '#c42f29', on: true },
      { name: 'Veins', cats: ['vein'], color: '#3553a3', on: true },
      { name: 'Nerves & Cauda', cats: ['nerve', 'articular_nerve'], color: '#efc531', on: true },
      { name: 'Lymph nodes', cats: ['node'], color: '#c8a3c2', on: false },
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
    asymmetricBilateral: true,
    manifestPath: 'models/hip_v2_manifest.json',
    glbPath: 'models/hip_v2.glb',
    podOriginBlender: [0.0, 0.002, 0.865],
    podWorldOffset: [0.0, -0.135, -0.002],
    overviewCam: { pos: [-0.26, -0.04, 0.62], target: [0.0, -0.135, 0.0] },
    layerDefs: [
      { name: 'Bone', cats: ['bone', 'cartilage'], color: '#ece1c8', on: true },
      { name: 'Muscle', cats: ['muscle'], color: '#b8473f', on: true },
      {
        name: 'Abdominal wall',
        cats: [],
        ids: ['ext_oblique', 'int_oblique', 'transversus', 'rectus_abd', 'pyramidalis'],
        color: '#9a4a42',
        on: true,
      },
      {
        name: 'Pelvic Viscera',
        cats: ['viscus', 'fluid_viscus', 'bowel', 'gland'],
        ids: ['urinary_bladder', 'rectum', 'prostate', 'seminal_vesicle_r', 'seminal_vesicle_l', 'urethra', 'ureter_r', 'ureter_l'],
        color: '#79b8d9',
        on: true,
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
      [
        'sartorius', 'rectus_fem', 'tfl', 'gracilis', 'add_longus', 'fascia_iliaca', 'iliopect_arch',
        'ext_oblique', 'int_oblique', 'transversus', 'rectus_abd', 'pyramidalis',
      ],
      [
        'sartorius', 'rectus_fem', 'tfl', 'gracilis', 'add_longus', 'fascia_iliaca', 'iliopect_arch',
        'ext_oblique', 'int_oblique', 'transversus', 'rectus_abd', 'pyramidalis',
        'iliacus', 'psoas', 'psoas_tendon', 'pectineus', 'add_brevis', 'vastus_med', 'vastus_int', 'inguinal_lig',
      ],
    ],
  },
  lower_limb: {
    id: 'lower_limb',
    label: 'Lower Limb',
    shortLabel: 'Lower Limb',
    ready: true,
    asymmetricBilateral: true,
    manifestPath: 'models/lower_limb_v1_manifest.json',
    glbPath: 'models/lower_limb_v1.glb',
    podOriginBlender: [0.0, 0.025, 0.380],
    podWorldOffset: [0.0, -0.620, -0.025],
    overviewCam: { pos: [-0.36, -0.56, 0.96], target: [0.0, -0.60, -0.025] },
    layerDefs: [
      { name: 'Bone', cats: ['bone'], color: '#ece1c8', on: true },
      { name: 'Menisci', cats: ['cartilage'], color: '#a9d2e6', on: true },
      { name: 'Muscle', cats: ['muscle'], color: '#b8473f', on: true },
      { name: "Hoffa's Fat Pad", cats: ['fat'], color: '#e6c86e', on: true },
      { name: 'Fasciae & Retinacula', cats: ['fascia'], color: '#dfe8ef', on: false },
      { name: 'Capsule / Ligament', cats: ['capsule', 'ligament'], color: '#e3dac4', on: true },
      { name: 'Bursae & Sheaths', cats: ['bursa'], color: '#9fd7ee', on: false },
      { name: 'Arteries', cats: ['artery'], color: '#c42f29', on: true },
      { name: 'Veins', cats: ['vein'], color: '#3553a3', on: true },
      { name: 'Nerves', cats: ['nerve', 'articular_nerve'], color: '#efc531', on: true },
      { name: 'Lymph nodes', cats: ['node'], color: '#c8a3c2', on: false },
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
  upper_limb: {
    id: 'upper_limb',
    label: 'Upper Limb & Hand',
    shortLabel: 'Upper Limb',
    ready: true,
    asymmetricBilateral: true,
    manifestPath: 'models/upper_limb_v1_manifest.json',
    glbPath: 'models/upper_limb_v1.glb',
    podOriginBlender: [0.0, 0.025, 0.960],
    podWorldOffset: [0.0, -0.040, -0.025],
    overviewCam: { pos: [-0.46, -0.02, 0.54], target: [-0.14, -0.04, -0.025] },
    layerDefs: [
      { name: 'Bone', cats: ['bone', 'cartilage'], color: '#ece1c8', on: true },
      { name: 'Muscle', cats: ['muscle'], color: '#b8473f', on: true },
      { name: 'Fasciae & Retinacula', cats: ['fascia'], color: '#dfe8ef', on: false },
      { name: 'Capsules & Ligaments', cats: ['capsule', 'ligament'], color: '#e3dac4', on: true },
      { name: 'Bursae & Tendon Sheaths', cats: ['bursa'], color: '#9fd7ee', on: false },
      { name: 'Arteries', cats: ['artery'], color: '#c42f29', on: true },
      { name: 'Veins', cats: ['vein'], color: '#3553a3', on: true },
      { name: 'Nerves', cats: ['nerve', 'articular_nerve'], color: '#efc531', on: true },
      { name: 'Lymph nodes', cats: ['node'], color: '#c8a3c2', on: false },
      { name: 'Skin', cats: ['skin'], color: '#e9c4aa', on: false },
    ],
    dissectHide: [
      [],
      ['deltoid_fascia', 'brachial_fascia', 'antebrachial_fascia', 'palmar_aponeurosis', 'flexor_retinaculum_hand'],
      [
        'deltoid_fascia', 'brachial_fascia', 'antebrachial_fascia', 'palmar_aponeurosis', 'dorsal_fascia_hand',
        'deltoid_clav', 'deltoid_acrom', 'deltoid_spin', 'biceps_sh', 'biceps_lh', 'brachioradialis', 'palmaris_longus', 'fcr',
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
