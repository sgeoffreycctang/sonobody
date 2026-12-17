import type { BodyRegionId, ValidationStatus } from '../core/contracts';
import type { Vec3Tuple } from '../core/coordinateFrames';

export interface FasciaFieldPrior {
  region: BodyRegionId;
  structureId: string;
  label: string;
  category: 'fascia' | 'pleura' | 'capsule' | 'ligament';
  thicknessMm: number;
  thicknessVarianceMm: number;
  collagenAnglesDeg: number[];       // primary / secondary lamina angles relative to longitudinal axis
  collagenDispersion: number;        // 0 = perfectly aligned aponeurotic sheet, 1 = isotropic
  attachmentZones: string[];         // anatomical osseous/muscular anchor landmarks
  slidingAllowanceMm: number;        // physiological inter-fascial plane shear/glide envelope
  acousticBoundaryGain: number;      // specular prominence multiplier
  validationStatus: ValidationStatus;
}

const FASCIA_FIELD_PRIORS: readonly FasciaFieldPrior[] = [
  // head_face
  {
    region: 'head_face',
    structureId: 'smas_fascia',
    label: 'SMAS / parotidomasseteric fascia',
    category: 'fascia',
    thicknessMm: 0.55,
    thicknessVarianceMm: 0.15,
    collagenAnglesDeg: [15, -25],
    collagenDispersion: 0.42,
    attachmentZones: ['zygomatic_arch', 'parotid_capsule', 'masseter_anterior_border'],
    slidingAllowanceMm: 2.2,
    acousticBoundaryGain: 1.6,
    validationStatus: 'procedural_sheet',
  },
  {
    region: 'head_face',
    structureId: 'masseteric_fascia',
    label: 'Masseteric fascia',
    category: 'fascia',
    thicknessMm: 0.65,
    thicknessVarianceMm: 0.12,
    collagenAnglesDeg: [0, 90],
    collagenDispersion: 0.35,
    attachmentZones: ['zygomatic_arch', 'mandibular_angle'],
    slidingAllowanceMm: 1.5,
    acousticBoundaryGain: 1.55,
    validationStatus: 'z_anatomy_measured',
  },
  {
    region: 'head_face',
    structureId: 'temp_fascia_sup',
    label: 'Superficial temporal fascia',
    category: 'fascia',
    thicknessMm: 0.65,
    thicknessVarianceMm: 0.12,
    collagenAnglesDeg: [10, -20],
    collagenDispersion: 0.38,
    attachmentZones: ['superior_temporal_line', 'zygomatic_arch'],
    slidingAllowanceMm: 2.0,
    acousticBoundaryGain: 1.55,
    validationStatus: 'z_anatomy_measured',
  },
  {
    region: 'head_face',
    structureId: 'deep_temp_fascia',
    label: 'Deep temporal fascia',
    category: 'fascia',
    thicknessMm: 0.55,
    thicknessVarianceMm: 0.10,
    collagenAnglesDeg: [0, 45],
    collagenDispersion: 0.25,
    attachmentZones: ['temporal_line', 'zygomatic_arch_bilaminar'],
    slidingAllowanceMm: 1.0,
    acousticBoundaryGain: 1.6,
    validationStatus: 'procedural_sheet',
  },
  {
    region: 'head_face',
    structureId: 'tmj_capsule',
    label: 'TMJ articular capsule',
    category: 'capsule',
    thicknessMm: 0.70,
    thicknessVarianceMm: 0.15,
    collagenAnglesDeg: [0, 75],
    collagenDispersion: 0.28,
    attachmentZones: ['mandibular_fossa', 'mandibular_neck'],
    slidingAllowanceMm: 1.8,
    acousticBoundaryGain: 1.5,
    validationStatus: 'reconstructed_from_references',
  },

  // neck_bp
  {
    region: 'neck_bp',
    structureId: 'prevert_fascia',
    label: 'Prevertebral fascia (cervical)',
    category: 'fascia',
    thicknessMm: 0.50,
    thicknessVarianceMm: 0.10,
    collagenAnglesDeg: [0, 90],
    collagenDispersion: 0.30,
    attachmentZones: ['c1_c7_transverse_processes', 'scalenus_ant', 'scalenus_med'],
    slidingAllowanceMm: 1.6,
    acousticBoundaryGain: 1.4,
    validationStatus: 'procedural_sheet',
  },
  {
    region: 'neck_bp',
    structureId: 'inv_cerv_fascia',
    label: 'Investing layer of deep cervical fascia',
    category: 'fascia',
    thicknessMm: 0.65,
    thicknessVarianceMm: 0.12,
    collagenAnglesDeg: [18, -18],
    collagenDispersion: 0.36,
    attachmentZones: ['scm', 'trapezius_desc', 'clavicle', 'hyoid'],
    slidingAllowanceMm: 2.5,
    acousticBoundaryGain: 1.3,
    validationStatus: 'z_anatomy_measured',
  },
  {
    region: 'neck_bp',
    structureId: 'clavipect_fascia',
    label: 'Clavipectoral fascia',
    category: 'fascia',
    thicknessMm: 0.65,
    thicknessVarianceMm: 0.15,
    collagenAnglesDeg: [0, 60],
    collagenDispersion: 0.28,
    attachmentZones: ['clavicle_subclavius', 'coracoid_process', 'pec_minor', 'axillary_sheath'],
    slidingAllowanceMm: 1.4,
    acousticBoundaryGain: 1.45,
    validationStatus: 'z_anatomy_measured',
  },
  {
    region: 'neck_bp',
    structureId: 'pec_fascia',
    label: 'Pectoral fascia',
    category: 'fascia',
    thicknessMm: 0.65,
    thicknessVarianceMm: 0.12,
    collagenAnglesDeg: [15, -35],
    collagenDispersion: 0.38,
    attachmentZones: ['clavicle', 'sternum', 'pec_maj_clav'],
    slidingAllowanceMm: 2.4,
    acousticBoundaryGain: 1.35,
    validationStatus: 'z_anatomy_measured',
  },
  {
    region: 'neck_bp',
    structureId: 'parietal_pleura',
    label: 'Cervical / apical parietal pleura',
    category: 'pleura',
    thicknessMm: 0.65,
    thicknessVarianceMm: 0.10,
    collagenAnglesDeg: [0, 90],
    collagenDispersion: 0.45,
    attachmentZones: ['rib1_inner_border', 'sibson_suprapleural_membrane', 'rib2'],
    slidingAllowanceMm: 3.5,
    acousticBoundaryGain: 1.65,
    validationStatus: 'procedural_sheet',
  },

  // thorax_abd
  {
    region: 'thorax_abd',
    structureId: 'parietal_pleura',
    label: 'Thoracic parietal pleura',
    category: 'pleura',
    thicknessMm: 0.65,
    thicknessVarianceMm: 0.10,
    collagenAnglesDeg: [0, 90],
    collagenDispersion: 0.45,
    attachmentZones: ['endothoracic_fascia', 'ribs_1_12', 'diaphragm'],
    slidingAllowanceMm: 4.5,
    acousticBoundaryGain: 1.65,
    validationStatus: 'procedural_sheet',
  },
  {
    region: 'thorax_abd',
    structureId: 'ant_rectus_sheath',
    label: 'Anterior rectus sheath',
    category: 'fascia',
    thicknessMm: 0.65,
    thicknessVarianceMm: 0.12,
    collagenAnglesDeg: [28, -28],
    collagenDispersion: 0.18,
    attachmentZones: ['linea_alba', 'semilunar_line', 'rectus_abd_tendinous_intersections'],
    slidingAllowanceMm: 1.4,
    acousticBoundaryGain: 1.6,
    validationStatus: 'procedural_sheet',
  },
  {
    region: 'thorax_abd',
    structureId: 'post_rectus_sheath',
    label: 'Posterior rectus sheath',
    category: 'fascia',
    thicknessMm: 0.65,
    thicknessVarianceMm: 0.12,
    collagenAnglesDeg: [32, -32],
    collagenDispersion: 0.16,
    attachmentZones: ['linea_alba', 'arcuate_line', 'trans_abd_aponeurosis'],
    slidingAllowanceMm: 1.2,
    acousticBoundaryGain: 1.65,
    validationStatus: 'procedural_sheet',
  },
  {
    region: 'thorax_abd',
    structureId: 'linea_alba',
    label: 'Linea alba',
    category: 'fascia',
    thicknessMm: 1.60,
    thicknessVarianceMm: 0.40,
    collagenAnglesDeg: [35, -35],
    collagenDispersion: 0.14,
    attachmentZones: ['xiphoid', 'pubic_symphysis', 'rectus_sheaths'],
    slidingAllowanceMm: 0.4,
    acousticBoundaryGain: 1.7,
    validationStatus: 'z_anatomy_measured',
  },
  {
    region: 'thorax_abd',
    structureId: 'tlf_ant',
    label: 'Anterior thoracolumbar fascia',
    category: 'fascia',
    thicknessMm: 0.65,
    thicknessVarianceMm: 0.12,
    collagenAnglesDeg: [22, -22],
    collagenDispersion: 0.24,
    attachmentZones: ['l1_l4_transverse_processes', 'quad_lumb', 'iliac_crest'],
    slidingAllowanceMm: 1.6,
    acousticBoundaryGain: 1.5,
    validationStatus: 'z_anatomy_measured',
  },
  {
    region: 'thorax_abd',
    structureId: 'peritoneum',
    label: 'Parietal peritoneum',
    category: 'fascia',
    thicknessMm: 0.60,
    thicknessVarianceMm: 0.10,
    collagenAnglesDeg: [0, 90],
    collagenDispersion: 0.50,
    attachmentZones: ['transversalis_fascia', 'abdominal_wall'],
    slidingAllowanceMm: 3.5,
    acousticBoundaryGain: 1.6,
    validationStatus: 'procedural_sheet',
  },

  // spine_pain
  {
    region: 'spine_pain',
    structureId: 'spinal_dura',
    label: 'Spinal dura mater',
    category: 'fascia',
    thicknessMm: 0.70,
    thicknessVarianceMm: 0.10,
    collagenAnglesDeg: [0, 80],
    collagenDispersion: 0.22,
    attachmentZones: ['foramen_magnum', 's2_thecal_cul_de_sac', 'nerve_root_sleeves'],
    slidingAllowanceMm: 1.8,
    acousticBoundaryGain: 1.65,
    validationStatus: 'procedural_sheet',
  },
  {
    region: 'spine_pain',
    structureId: 'tlf_post_r',
    label: 'Posterior thoracolumbar fascia (R)',
    category: 'fascia',
    thicknessMm: 0.75,
    thicknessVarianceMm: 0.15,
    collagenAnglesDeg: [35, -35],
    collagenDispersion: 0.18,
    attachmentZones: ['supraspinous_lig', 'psis_r', 'sacrum'],
    slidingAllowanceMm: 1.2,
    acousticBoundaryGain: 1.55,
    validationStatus: 'z_anatomy_measured',
  },
  {
    region: 'spine_pain',
    structureId: 'lig_flavum',
    label: 'Ligamentum flavum',
    category: 'ligament',
    thicknessMm: 2.60,
    thicknessVarianceMm: 0.60,
    collagenAnglesDeg: [0],
    collagenDispersion: 0.12,
    attachmentZones: ['superior_lamina_ventral_surface', 'inferior_lamina_dorsal_margin', 'facet_joint_capsules'],
    slidingAllowanceMm: 0.3,
    acousticBoundaryGain: 1.6,
    validationStatus: 'z_anatomy_measured',
  },
  {
    region: 'spine_pain',
    structureId: 'sacrococcygeal_lig',
    label: 'Superficial posterior sacrococcygeal ligament',
    category: 'ligament',
    thicknessMm: 0.85,
    thicknessVarianceMm: 0.15,
    collagenAnglesDeg: [0, 45],
    collagenDispersion: 0.20,
    attachmentZones: ['sacral_cornua', 'coccyx'],
    slidingAllowanceMm: 0.4,
    acousticBoundaryGain: 1.6,
    validationStatus: 'procedural_sheet',
  },

  // hip
  {
    region: 'hip',
    structureId: 'fascia_iliaca',
    label: 'Fascia iliaca (iliopsoas fascia)',
    category: 'fascia',
    thicknessMm: 0.65,
    thicknessVarianceMm: 0.12,
    collagenAnglesDeg: [18, -22],
    collagenDispersion: 0.22,
    attachmentZones: ['iliac_crest', 'inguinal_lig', 'iliopect_arch', 'psoas_arcade'],
    slidingAllowanceMm: 2.0,
    acousticBoundaryGain: 1.55,
    validationStatus: 'procedural_sheet',
  },
  {
    region: 'hip',
    structureId: 'fascia_lata',
    label: 'Fascia lata',
    category: 'fascia',
    thicknessMm: 0.70,
    thicknessVarianceMm: 0.15,
    collagenAnglesDeg: [25, -25],
    collagenDispersion: 0.20,
    attachmentZones: ['iliac_crest', 'inguinal_lig', 'it_tract'],
    slidingAllowanceMm: 1.8,
    acousticBoundaryGain: 1.5,
    validationStatus: 'z_anatomy_measured',
  },
  {
    region: 'hip',
    structureId: 'it_tract',
    label: 'Iliotibial tract',
    category: 'fascia',
    thicknessMm: 2.80,
    thicknessVarianceMm: 0.80,
    collagenAnglesDeg: [0],
    collagenDispersion: 0.10,
    attachmentZones: ['iliac_tubercle', 'tfl', 'gerdy_tubercle'],
    slidingAllowanceMm: 0.9,
    acousticBoundaryGain: 1.6,
    validationStatus: 'z_anatomy_measured',
  },
  {
    region: 'hip',
    structureId: 'capsule',
    label: 'Hip joint capsule',
    category: 'capsule',
    thicknessMm: 1.20,
    thicknessVarianceMm: 0.35,
    collagenAnglesDeg: [20, -40],
    collagenDispersion: 0.22,
    attachmentZones: ['acetabular_rim', 'intertrochanteric_line'],
    slidingAllowanceMm: 0.6,
    acousticBoundaryGain: 1.35,
    validationStatus: 'reconstructed_from_references',
  },

  // lower_limb
  {
    region: 'lower_limb',
    structureId: 'vasoadductor_mem',
    label: 'Vastoadductor (subsartorial) membrane',
    category: 'fascia',
    thicknessMm: 0.65,
    thicknessVarianceMm: 0.12,
    collagenAnglesDeg: [35, -35],
    collagenDispersion: 0.18,
    attachmentZones: ['vastus_med', 'adductor_long', 'adductor_mag'],
    slidingAllowanceMm: 1.2,
    acousticBoundaryGain: 1.6,
    validationStatus: 'procedural_sheet',
  },
  {
    region: 'lower_limb',
    structureId: 'vl_paraneural',
    label: "Vloka's paraneural sheath",
    category: 'fascia',
    thicknessMm: 0.55,
    thicknessVarianceMm: 0.08,
    collagenAnglesDeg: [12, -12],
    collagenDispersion: 0.24,
    attachmentZones: ['sciatic_epimysium', 'tibial_n', 'common_fibular_n'],
    slidingAllowanceMm: 2.6,
    acousticBoundaryGain: 1.55,
    validationStatus: 'procedural_sheet',
  },
  {
    region: 'lower_limb',
    structureId: 'flexor_ret',
    label: 'Flexor retinaculum (ankle)',
    category: 'fascia',
    thicknessMm: 0.65,
    thicknessVarianceMm: 0.15,
    collagenAnglesDeg: [85, -15],
    collagenDispersion: 0.16,
    attachmentZones: ['med_malleolus', 'calcaneus_medial_tubercle'],
    slidingAllowanceMm: 0.8,
    acousticBoundaryGain: 1.55,
    validationStatus: 'z_anatomy_measured',
  },
  {
    region: 'lower_limb',
    structureId: 'knee_capsule',
    label: 'Posterior knee joint capsule',
    category: 'capsule',
    thicknessMm: 1.25,
    thicknessVarianceMm: 0.30,
    collagenAnglesDeg: [15, -30],
    collagenDispersion: 0.22,
    attachmentZones: ['femoral_condyles', 'tibial_plateau'],
    slidingAllowanceMm: 0.7,
    acousticBoundaryGain: 1.6,
    validationStatus: 'z_anatomy_measured',
  },

  // upper_limb
  {
    region: 'upper_limb',
    structureId: 'antebrachial_fascia',
    label: 'Antebrachial fascia',
    category: 'fascia',
    thicknessMm: 0.65,
    thicknessVarianceMm: 0.12,
    collagenAnglesDeg: [32, -32],
    collagenDispersion: 0.20,
    attachmentZones: ['ulna_posterior_border', 'radius', 'bicipital_aponeurosis'],
    slidingAllowanceMm: 1.6,
    acousticBoundaryGain: 1.55,
    validationStatus: 'z_anatomy_measured',
  },
  {
    region: 'upper_limb',
    structureId: 'flexor_retinaculum_hand',
    label: 'Flexor retinaculum (transverse carpal lig.)',
    category: 'fascia',
    thicknessMm: 1.15,
    thicknessVarianceMm: 0.20,
    collagenAnglesDeg: [88, 2],
    collagenDispersion: 0.14,
    attachmentZones: ['pisiform', 'hamate_hook', 'scaphoid_tubercle', 'trapezium_ridge'],
    slidingAllowanceMm: 0.5,
    acousticBoundaryGain: 1.75,
    validationStatus: 'z_anatomy_measured',
  },
  {
    region: 'upper_limb',
    structureId: 'palmar_aponeurosis',
    label: 'Palmar aponeurosis',
    category: 'fascia',
    thicknessMm: 0.90,
    thicknessVarianceMm: 0.18,
    collagenAnglesDeg: [4, -4],
    collagenDispersion: 0.16,
    attachmentZones: ['palmaris_longus_tendon', 'flexor_retinaculum_hand'],
    slidingAllowanceMm: 0.9,
    acousticBoundaryGain: 1.65,
    validationStatus: 'z_anatomy_measured',
  },
];

const BY_KEY = new Map<string, FasciaFieldPrior>(
  FASCIA_FIELD_PRIORS.map((f) => [`${f.region}:${f.structureId}`, f]),
);

export function listFasciaFields(): readonly FasciaFieldPrior[] {
  return FASCIA_FIELD_PRIORS;
}

export function getFasciaField(region: BodyRegionId, structureId: string): FasciaFieldPrior | undefined {
  return BY_KEY.get(`${region}:${structureId}`);
}

export function getRegionFasciaFields(region: BodyRegionId): FasciaFieldPrior[] {
  return FASCIA_FIELD_PRIORS.filter((f) => f.region === region);
}

export function estimateBoundaryThicknessM(region: BodyRegionId, structureId: string): number {
  const f = getFasciaField(region, structureId);
  return f ? f.thicknessMm * 0.001 : 0.00065;
}

export function estimateSlidingAllowanceM(region: BodyRegionId, structureId: string): number {
  const f = getFasciaField(region, structureId);
  return f ? f.slidingAllowanceMm * 0.001 : 0.0015;
}

export function primaryCollagenDirectionLocal(
  region: BodyRegionId,
  structureId: string,
  longitudinalAxis: Vec3Tuple = [0, 1, 0],
): Vec3Tuple {
  const f = getFasciaField(region, structureId);
  const angleRad = ((f?.collagenAnglesDeg[0] ?? 0) * Math.PI) / 180;
  const [lx, ly, lz] = longitudinalAxis;
  const len = Math.hypot(lx, ly, lz) || 1;
  const ux = lx / len;
  const uy = ly / len;
  const uz = lz / len;
  // Rotate gently in the X-Y local sheet plane
  const c = Math.cos(angleRad);
  const s = Math.sin(angleRad);
  return [ux * c - uy * s, ux * s + uy * c, uz];
}
