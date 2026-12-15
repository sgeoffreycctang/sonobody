import * as THREE from 'three';
import { RoundedBoxGeometry } from 'three/examples/jsm/geometries/RoundedBoxGeometry.js';
import type { PlaneFrame } from './labelmap';
import type { ProbeSpec } from './usSim';
import type { BodyRegionId, PresetPositioning } from './regions';

export interface SweepStep {
  t: number; // 0..1
  slide: number; shift: number; rotate: number; tilt: number; rock: number;
  note: string;
}

export interface NeedleSpec {
  entry: [number, number];    // plane (u, v) metres
  tip: [number, number];      // plane (u, v) metres
  injRadii: [number, number]; // bolus semi-axes (ru, rv) metres at 20 mL
}

export interface Preset {
  id: string;
  region: BodyRegionId;
  name: string;
  short: string;
  probe: 'convex' | 'linear' | 'hockey';
  depth: number;               // m
  gain: number;
  press: number;               // mm
  // pose from landmarks (Right-side pod-local Three.js coords, metres)
  pose: (lm: Record<string, THREE.Vector3>) => { anchor: THREE.Vector3; lat: THREE.Vector3; beam: THREE.Vector3 };
  caption: string;
  labels: string[];            // structure ids to label (priority order)
  boneLabels: string[];        // bony landmark short names allowed for this preset
  camera: { pos: [number, number, number]; target: [number, number, number] }; // pod-local Three.js coords
  ready: boolean;
  positioning: PresetPositioning;
  sweep: SweepStep[];
  needle: NeedleSpec;
}

// True anatomical AIIS anterior ridge peak relative to the Z-Anatomy AIIS pin (hip pod-local)
const aiisPeak = (lm: Record<string, THREE.Vector3>) =>
  (lm['Anterior inferior iliac spine'] ?? new THREE.Vector3(-0.038, 0.015, 0.048))
    .clone()
    .add(new THREE.Vector3(0.0073, 0.0084, 0.0053));

const calHeadFaceDefault: Omit<PresetPositioning, 'postureTitle' | 'postureSteps' | 'nonNeutral'> = {
  regionId: 'head_face',
  calTap1Base: 'Nasion / Glabella',
  calTap2Base: 'Mastoid / Tragus',
  tap1SidePrefix: false,
  tap2SidePrefix: true,
  calWorld1: [0.0, 0.625, 0.088],
  calWorld2: [-0.072, 0.560, -0.015],
  tagHint: 'Upper manubrium or midline forehead headband',
};

const calNeckDefault: Omit<PresetPositioning, 'postureTitle' | 'postureSteps' | 'nonNeutral'> = {
  regionId: 'neck_bp',
  calTap1Base: 'Sternal Notch',
  calTap2Base: 'Acromion',
  tap1SidePrefix: false,
  tap2SidePrefix: true,
  calWorld1: [0.0, 0.404, 0.041],
  calWorld2: [-0.162, 0.415, -0.047],
  tagHint: 'Upper manubrium ~2 cm below sternal notch',
};

const calHipDefault: Omit<PresetPositioning, 'postureTitle' | 'postureSteps' | 'nonNeutral'> = {
  regionId: 'hip',
  calTap1Base: 'ASIS',
  calTap2Base: 'Pubic Symphysis',
  tap1SidePrefix: true,
  tap2SidePrefix: false,
  calWorld1: [-0.121, -0.055, 0.074],
  calWorld2: [0.0, -0.156, 0.042],
  tagHint: 'Waistband ~4 cm cranial to ASIS',
};

const calThoraxDefault: Omit<PresetPositioning, 'postureTitle' | 'postureSteps' | 'nonNeutral'> = {
  regionId: 'thorax_abd',
  calTap1Base: 'Xiphoid',
  calTap2Base: 'ASIS',
  tap1SidePrefix: false,
  tap2SidePrefix: true,
  calWorld1: [0.0, 0.232, 0.105],
  calWorld2: [-0.121, -0.055, 0.074],
  tagHint: 'Anterior lower ribcage / xiphoid ~3 cm inferior',
};

const calSpineDefault: Omit<PresetPositioning, 'postureTitle' | 'postureSteps' | 'nonNeutral'> = {
  regionId: 'spine_pain',
  calTap1Base: 'PSIS',
  calTap2Base: 'L3 Spinous',
  tap1SidePrefix: true,
  tap2SidePrefix: false,
  calWorld1: [-0.042, -0.045, -0.092],
  calWorld2: [0.0, 0.055, -0.082],
  tagHint: 'Posterior lumbar beltline (~2 cm above PSIS)',
};

const calLowerLimbDefault: Omit<PresetPositioning, 'postureTitle' | 'postureSteps' | 'nonNeutral'> = {
  regionId: 'lower_limb',
  calTap1Base: 'Med. Fem. Condyle',
  calTap2Base: 'Med. Malleolus',
  tap1SidePrefix: true,
  tap2SidePrefix: true,
  calWorld1: [-0.045, -0.545, 0.005],
  calWorld2: [-0.048, -0.910, -0.015],
  tagHint: 'Anteromedial thigh ~5 cm proximal to patella',
};

export const PRESETS: Preset[] = [
  /* ============================== POD 1: NECK, BRACHIAL PLEXUS & SHOULDER ============================== */
  {
    id: 'isb',
    region: 'neck_bp',
    name: 'Interscalene brachial plexus',
    short: 'ISB',
    probe: 'linear',
    depth: 0.042,
    gain: -5,
    press: 5,
    ready: true,
    pose: () => {
      const anchor = new THREE.Vector3(0.0335, 0.0541, 0.0228);
      const beam = new THREE.Vector3(0.62, -0.15, -0.77).normalize();
      const lat = new THREE.Vector3(-0.84, 0.14, -0.52);
      lat.addScaledVector(beam, -lat.dot(beam)).normalize();
      return { anchor, lat, beam };
    },
    caption: 'Transverse-oblique C6 interscalene & cervical view (Medial left, Lateral right). Medially: sternocleidomastoid overlies compressible oval IJV (with cervical LN) and round common carotid artery. Centrally in the groove between anterior & middle scalene deep to prevertebral fascia: stacked hypoechoic C5–C7 roots ("traffic-light" sign) over C6 TP.',
    labels: ['bp_c5', 'bp_c6', 'bp_c7', 'scalenus_ant', 'scalenus_med', 'phrenic_n', 'scm', 'prevert_fascia', 'cca', 'ijv', 'ejv', 'ln_ijv', 'ln_jug_inf', 'thyroid_gland', 'trachea', 'sternothyroid', 'sternohyoid', 'scp_n', 'c6'],
    boneLabels: ['C6 TP'],
    camera: { pos: [-0.18, 0.08, 0.25], target: [0.045, 0.052, 0.00] },
    positioning: {
      ...calNeckDefault,
      nonNeutral: true,
      postureTitle: 'Turn Head 35° Contralaterally Before Starting',
      postureSteps: 'Sit upright or semi-recumbent facing the webcam. Turn your head 30°–45° away from the scanned side and relax that shoulder downward before calibrating 6-DoF ToF.',
    },
    sweep: [
      { t: 0.0, slide: 0, shift: -26, rotate: 28, tilt: 0, rock: 0, note: '1. Start anteromedially at C6 level framing Trachea, Thyroid gland, Carotid artery, oval IJV & Cervical LN beneath SCM.' },
      { t: 0.5, slide: 0, shift: -13, rotate: 14, tilt: 0, rock: 0, note: '2. Slide posterolaterally across SCM, IJV & Carotid sheath over Anterior scalene (Phrenic n.).' },
      { t: 1.0, slide: 0, shift: 0, rotate: 0, tilt: 0, rock: 0, note: '3. Target ISB view: stacked round hypoechoic C5–C7 roots ("traffic-light" sign) between Anterior & Middle scalene.' },
    ],
    needle: { entry: [0.017, 0.009], tip: [0.002, 0.020], injRadii: [0.006, 0.003] },
  },
  {
    id: 'stb',
    region: 'neck_bp',
    name: 'Superior trunk block',
    short: 'STB',
    probe: 'linear',
    depth: 0.044,
    gain: -5,
    press: 6,
    ready: true,
    pose: () => {
      const anchor = new THREE.Vector3(0.0170, 0.0311, 0.0139);
      const beam = new THREE.Vector3(0.6799, -0.1400, -0.7199).normalize();
      const lat = new THREE.Vector3(0.7308, 0.0481, 0.6809).normalize();
      lat.addScaledVector(beam, -lat.dot(beam)).normalize();
      return { anchor, lat, beam };
    },
    caption: 'Transverse-oblique view slightly caudal to the interscalene groove where C5 and C6 coalesce into the Superior Trunk deep to omohyoid and prevertebral fascia, proximal to suprascapular nerve takeoff while phrenic nerve separates medially.',
    labels: ['bp_sup_trunk', 'bp_mid_trunk', 'bp_inf_trunk', 'bp_c8', 'bp_t1', 'suprascap_n', 'scalenus_ant', 'scalenus_med', 'omohyoid', 'scm', 'prevert_fascia', 'long_thor_n', 'trans_cerv_a', 'ln_jug_inf'],
    boneLabels: [],
    camera: { pos: [-0.20, 0.07, 0.28], target: [0.020, 0.026, 0.00] },
    positioning: {
      ...calNeckDefault,
      nonNeutral: true,
      postureTitle: 'Turn Head 30° Contralaterally · Relax Shoulder',
      postureSteps: 'Same neck exposure as ISB: turn chin 30° away from the scanned neck and drop the shoulder so the lower omohyoid / supraclavicular triangle opens cleanly.',
    },
    sweep: [
      { t: 0.0, slide: 20, shift: 8, rotate: 0, tilt: 0, rock: 0, note: '1. Begin slightly cranially at C6 identifying C5 and C6 roots between the scalene muscles.' },
      { t: 0.5, slide: 10, shift: 4, rotate: 0, tilt: 0, rock: 0, note: '2. Trace C5 and C6 caudally along the groove until they fuse beneath the inferior belly of omohyoid.' },
      { t: 1.0, slide: 0, shift: 0, rotate: 0, tilt: 0, rock: 0, note: '3. Target STB view: Superior Trunk prior to suprascapular nerve branching, safely lateral to phrenic nerve.' },
    ],
    needle: { entry: [-0.016, 0.010], tip: [0.000, 0.019], injRadii: [0.006, 0.003] },
  },
  {
    id: 'scb',
    region: 'neck_bp',
    name: 'Supraclavicular brachial plexus',
    short: 'SCB',
    probe: 'linear',
    depth: 0.045,
    gain: -5,
    press: 8,
    ready: true,
    pose: () => {
      const anchor = new THREE.Vector3(0.015, 0.0135, -0.006);
      const beam = new THREE.Vector3(0.08, -0.92, -0.38).normalize();
      const lat = new THREE.Vector3(0.52, -0.28, 0.80);
      lat.addScaledVector(beam, -lat.dot(beam)).normalize();
      return { anchor, lat, beam };
    },
    caption: 'Coronal-oblique supraclavicular fossa view looking caudally toward the thoracic apex. Pulsatile subclavian artery rests on the bright hyperechoic 1st rib above the shimmering parietal pleura and aerated lung (A-lines). Target: the "corner pocket" superolateral to subclavian artery on 1st rib.',
    labels: ['subclavian_a', 'subclavian_v', 'rib1', 'parietal_pleura', 'lung_sup', 'bp_sup_trunk', 'bp_mid_trunk', 'bp_inf_trunk', 'scalenus_ant', 'scalenus_med', 'omohyoid', 'ln_supraclav', 'clavicle'],
    boneLabels: ['1st rib', 'Clavicle'],
    camera: { pos: [-0.14, 0.14, 0.30], target: [0.020, 0.008, 0.005] },
    positioning: {
      ...calNeckDefault,
      nonNeutral: true,
      postureTitle: 'Head Turned Slightly Away · Clavicle Accessible',
      postureSteps: 'Sit upright, turn head 20°–30° contralaterally, and depress the scanned shoulder to expose the supraclavicular fossa immediately cranial to the clavicle.',
    },
    sweep: [
      { t: 0.0, slide: 0, shift: 0, rotate: 0, tilt: 22, rock: 0, note: '1. Place linear probe firmly in the supraclavicular fossa parallel and just posterior to the mid-clavicle.' },
      { t: 0.5, slide: 0, shift: 0, rotate: 0, tilt: 10, rock: 0, note: '2. Tilt beam caudally into the upper thorax until subclavian artery, bright 1st rib cortex, and pleura appear.' },
      { t: 1.0, slide: 0, shift: 0, rotate: 0, tilt: 0, rock: 0, note: '3. Target SCB corner-pocket view: trunk/division cluster superolateral to subclavian artery directly above 1st rib & pleura.' },
    ],
    needle: { entry: [-0.018, 0.012], tip: [-0.003, 0.020], injRadii: [0.007, 0.003] },
  },
  {
    id: 'ccb',
    region: 'neck_bp',
    name: 'Costoclavicular / Infraclavicular BP',
    short: 'CCB',
    probe: 'linear',
    depth: 0.050,
    gain: -5,
    press: 12,
    ready: true,
    pose: () => {
      const anchor = new THREE.Vector3(-0.024, -0.016, -0.002);
      const beam = new THREE.Vector3(-0.04, -0.12, -0.99).normalize();
      const lat = new THREE.Vector3(0.96, 0.12, 0.25);
      lat.addScaledVector(beam, -lat.dot(beam)).normalize();
      return { anchor, lat, beam };
    },
    caption: 'Transverse-oblique infraclavicular view in the costoclavicular space deep to pectoralis major, subclavius, and clavipectoral fascia. Lateral, posterior, and medial cords tightly cluster lateral to the axillary artery and vein above the 2nd rib and parietal pleura.',
    labels: ['bp_lat_cord', 'bp_post_cord', 'bp_med_cord', 'axillary_a', 'axillary_v', 'subclavian_v', 'pec_maj_clav', 'pec_minor', 'subclavius', 'clavipect_fascia', 'rib2', 'parietal_pleura', 'lung_sup'],
    boneLabels: ['Clavicle', '2nd rib'],
    camera: { pos: [-0.14, 0.04, 0.34], target: [-0.024, -0.020, 0.00] },
    positioning: {
      ...calNeckDefault,
      nonNeutral: false,
      postureTitle: 'Neutral Chest · Arm Gently Abducted 30°',
      postureSteps: 'Face webcam squarely with chest uncovered over the subclavicular fossa. Resting the scanned forearm across the lap opens the costoclavicular space.',
    },
    sweep: [
      { t: 0.0, slide: -24, shift: -10, rotate: 28, tilt: 0, rock: 0, note: '1. Start parasagittally medial to coracoid over pectoralis major & minor above axillary artery.' },
      { t: 0.5, slide: 12, shift: 4, rotate: 14, tilt: 0, rock: 0, note: '2. Slide cranially and rotate into the transverse costoclavicular plane right below mid-clavicle.' },
      { t: 1.0, slide: 0, shift: 0, rotate: 0, tilt: 0, rock: 0, note: '3. Target CCB view: all three cords grouped tightly lateral to axillary artery deep to subclavius & clavipectoral fascia.' },
    ],
    needle: { entry: [-0.018, 0.010], tip: [-0.004, 0.018], injRadii: [0.007, 0.003] },
  },
  {
    id: 'axb',
    region: 'neck_bp',
    name: 'Axillary brachial plexus',
    short: 'AXB',
    probe: 'linear',
    depth: 0.060,
    gain: -4,
    press: 6,
    ready: true,
    pose: () => {
      const anchor = new THREE.Vector3(-0.0962, -0.1150, 0.0220);
      const beam = new THREE.Vector3(0.2000, 0.0, -0.9798).normalize();
      const lat = new THREE.Vector3(0.9798, 0.0, 0.2000).normalize();
      lat.addScaledVector(beam, -lat.dot(beam)).normalize();
      return { anchor, lat, beam };
    },
    caption: 'Short-axis proximal arm / axillary crease view framing the axillary-brachial artery surrounded by median, ulnar, and radial nerves superficial to latissimus dorsi / teres major, while musculocutaneous nerve courses between biceps short head and coracobrachialis.',
    labels: ['brachial_a', 'brachial_v', 'basilic_v', 'median_n', 'ulnar_n', 'radial_n', 'mcn', 'mabcn', 'mbcn', 'coracobrach', 'biceps_sh', 'biceps_lh', 'lat_dorsi', 'humerus'],
    boneLabels: ['Humerus'],
    camera: { pos: [-0.26, -0.06, 0.28], target: [-0.085, -0.110, -0.01] },
    positioning: {
      ...calNeckDefault,
      nonNeutral: true,
      calTap2Base: 'Coracoid Process',
      tap2SidePrefix: true,
      calWorld2: [-0.175, 0.391, 0.000],
      postureTitle: 'Abduct Arm 90° + Flex Elbow 90° BEFORE Calibration',
      postureSteps: 'Important: Abduct your scanned arm 90° and flex elbow 90° (palm up / hand beside head) to expose the medial axillary crease BEFORE starting 6-DoF ToF Tap 1 → Tap 2.',
    },
    sweep: [
      { t: 0.0, slide: 20, shift: 0, rotate: 0, tilt: 0, rock: 0, note: '1. Place linear probe transversely high in the axillary crease over biceps-coracobrachialis.' },
      { t: 0.5, slide: 10, shift: 0, rotate: 0, tilt: 0, rock: 0, note: '2. Slide slightly distally along the neurovascular sheath to separate median, ulnar & radial nerves.' },
      { t: 1.0, slide: 0, shift: 0, rotate: 0, tilt: 0, rock: 0, note: '3. Target AXB view: terminal nerves around the artery + musculocutaneous nerve in biceps–coracobrachialis plane.' },
    ],
    needle: { entry: [-0.020, 0.016], tip: [0.004, 0.036], injRadii: [0.009, 0.003] },
  },
  {
    id: 'scp',
    region: 'neck_bp',
    name: 'Superficial cervical plexus',
    short: 'SCP',
    probe: 'hockey',
    depth: 0.032,
    gain: -4,
    press: 4,
    ready: true,
    pose: () => {
      const anchor = new THREE.Vector3(0.043, 0.070, 0.012);
      const beam = new THREE.Vector3(0.82, -0.06, -0.57).normalize();
      const lat = new THREE.Vector3(0.55, 0.05, 0.83);
      lat.addScaledVector(beam, -lat.dot(beam)).normalize();
      return { anchor, lat, beam };
    },
    caption: 'High-frequency transverse view at C4 (thyroid cartilage level) over the tapering posterior border of sternocleidomastoid (SCM). Superficial cervical plexus branches emerge deep to investing cervical fascia and superficial to prevertebral fascia over levator scapulae.',
    labels: ['scp_n', 'scm', 'inv_cerv_fascia', 'prevert_fascia', 'levator_scap', 'scalenus_med', 'ejv', 'cca', 'ijv', 'ln_ijv', 'ln_jug_sup', 'platysma'],
    boneLabels: [],
    camera: { pos: [-0.18, 0.10, 0.24], target: [0.043, 0.070, 0.01] },
    positioning: {
      ...calNeckDefault,
      nonNeutral: true,
      postureTitle: 'Head Turned 40° Contralaterally · Mid-Neck Exposed',
      postureSteps: 'Turn chin 40° toward the opposite shoulder to bring the posterior border of SCM (midpoint between mastoid and clavicle) into clear view of the webcam and probe.',
    },
    sweep: [
      { t: 0.0, slide: -22, shift: 0, rotate: 0, tilt: 0, rock: 0, note: '1. Start lower at C6 over the broad SCM belly and internal jugular vein.' },
      { t: 0.5, slide: -10, shift: 0, rotate: 0, tilt: 0, rock: 0, note: '2. Slide cranially along posterior border of SCM to C4 thyroid cartilage midpoint.' },
      { t: 1.0, slide: 0, shift: 0, rotate: 0, tilt: 0, rock: 0, note: '3. Target SCP view: tapered posterior SCM wedge lying directly over prevertebral fascia & levator scapulae.' },
    ],
    needle: { entry: [-0.012, 0.005], tip: [0.000, 0.008], injRadii: [0.006, 0.0025] },
  },
  {
    id: 'ssb',
    region: 'neck_bp',
    name: 'Suprascapular nerve (superior fossa)',
    short: 'SSB',
    probe: 'linear',
    depth: 0.065,
    gain: -4,
    press: 10,
    ready: true,
    pose: () => {
      const anchor = new THREE.Vector3(-0.0252, 0.0413, -0.0531);
      const beam = new THREE.Vector3(0.0200, -0.9815, 0.1903).normalize();
      const lat = new THREE.Vector3(0.9784, 0.0584, 0.1981).normalize();
      lat.addScaledVector(beam, -lat.dot(beam)).normalize();
      return { anchor, lat, beam };
    },
    caption: 'Superior coronal-oblique shoulder view inside the supraspinous fossa just anterior to the scapular spine. Trapezius and supraspinatus overlie the bright concave scapular floor where the suprascapular nerve and vessels travel beneath the superior transverse scapular ligament.',
    labels: ['suprascap_n', 'suprascap_a', 'suprascap_v', 'stsl', 'supraspinatus', 'trapezius_asc', 'trapezius_trans', 'trapezius_desc', 'omohyoid', 'scapula'],
    boneLabels: ['Scapula'],
    camera: { pos: [-0.14, 0.22, -0.32], target: [-0.025, -0.015, -0.05] },
    positioning: {
      ...calNeckDefault,
      nonNeutral: true,
      postureTitle: 'Place Scanned Hand on Opposite Shoulder Before Calibrating',
      postureSteps: 'Sit upright, reach your scanned hand across onto the opposite shoulder to tilt the scapula slightly forward, then angle camera/probe slightly over the top of the shoulder.',
    },
    sweep: [
      { t: 0.0, slide: -14, shift: 0, rotate: 0, tilt: 0, rock: 0, note: '1. Palpate scapular spine and place linear probe parallel to spine over its posterior ridge.' },
      { t: 0.5, slide: 6, shift: 0, rotate: 0, tilt: 0, rock: 0, note: '2. Slide slightly anteriorly into the concave supraspinous fossa between clavicle and scapular spine.' },
      { t: 1.0, slide: 0, shift: 0, rotate: 0, tilt: 0, rock: 0, note: '3. Target SSB view: suprascapular nerve & artery on the bony scapular floor deep to trapezius and supraspinatus.' },
    ],
    needle: { entry: [-0.018, 0.024], tip: [0.000, 0.050], injRadii: [0.007, 0.003] },
  },

  /* ============================== POD 2: HIP & PELVIS (CORE SUPINE/ANTERIOR BLOCKS) ============================== */
  {
    id: 'peng',
    region: 'hip',
    name: 'PENG block',
    short: 'PENG',
    probe: 'convex',
    depth: 0.065,
    gain: -6,
    press: 12,
    ready: true,
    pose: (lm) => {
      const aiis = aiisPeak(lm);
      const ipe = lm['Iliopubic eminence'] ?? new THREE.Vector3(0.012, 0.015, 0.042);
      const lat = ipe.clone().sub(aiis).normalize();
      const beam = new THREE.Vector3(0, -0.08, -1).normalize();
      beam.sub(lat.clone().multiplyScalar(beam.dot(lat))).normalize();
      const anchor = aiis.clone().lerp(ipe, 0.5);
      return { anchor, lat, beam };
    },
    caption: 'Transverse-oblique view along the superior pubic ramus. Bright cortical line runs from AIIS (lateral) to IPE (medial); psoas tendon sits on bone deep to iliopsoas, safely lateral to femoral nerve and vessels.',
    labels: ['fa', 'fv', 'fn', 'iliacus', 'psoas', 'psoas_tendon', 'pectineus', 'sartorius', 'rectus_fem', 'fascia_iliaca', 'fascia_lata', 'hip_bone'],
    boneLabels: ['ASIS', 'AIIS', 'IPE'],
    camera: { pos: [-0.16, 0.12, 0.42], target: [-0.005, 0.015, 0.03] },
    positioning: {
      ...calHipDefault,
      nonNeutral: false,
      postureTitle: 'Neutral Hip Exposure · Stand or Recline Slightly',
      postureSteps: 'Keep torso & upper pelvis visible in webcam (step ~1.5 m back or tilt camera slightly down for pelvic blocks). Calibrate 6-DoF ToF: Tap 1 ASIS → Tap 2 Pubic Symphysis.',
    },
    sweep: [
      { t: 0.0, slide: 52, shift: -26, rotate: -26, tilt: 0, rock: 0, note: '1. Start transverse over the palpable ASIS.' },
      { t: 0.35, slide: 10, shift: -16, rotate: -26, tilt: 0, rock: 0, note: '2. Slide caudally down the anterior ilium to identify the deeper AIIS shelf.' },
      { t: 0.70, slide: 3, shift: -5, rotate: -10, tilt: 0, rock: 0, note: '3. Keeping AIIS lateral, rotate ~45° parallel to inguinal crease to frame IPE medially.' },
      { t: 1.0, slide: 0, shift: 0, rotate: 0, tilt: 0, rock: 0, note: '4. Final PENG view: psoas tendon in AIIS–IPE groove; femoral vessels & nerve superficial-medial.' },
    ],
    needle: { entry: [-0.036, 0.020], tip: [-0.002, 0.048], injRadii: [0.011, 0.0038] },
  },
  {
    id: 'ificb',
    region: 'hip',
    name: 'Infra-inguinal fascia iliaca',
    short: 'I-FICB',
    probe: 'linear',
    depth: 0.045,
    gain: -5,
    press: 8,
    ready: true,
    pose: () => ({
      anchor: new THREE.Vector3(0.0032, -0.0080, 0.0760),
      lat: new THREE.Vector3(1, 0, 0),
      beam: new THREE.Vector3(0, 0, -1),
    }),
    caption: 'Transverse inguinal crease view. Two bright fascial planes (fascia lata superficially, fascia iliaca deeper) overlie wedge-shaped iliacus laterally and femoral nerve/vessels medially. Target: lateral to femoral nerve, deep to fascia iliaca.',
    labels: ['fa', 'fv', 'fn', 'iliacus', 'psoas', 'psoas_tendon', 'sartorius', 'rectus_fem', 'pectineus', 'fascia_iliaca', 'fascia_lata'],
    boneLabels: [],
    camera: { pos: [-0.14, 0.08, 0.42], target: [0.0, -0.005, 0.03] },
    positioning: {
      ...calHipDefault,
      nonNeutral: false,
      postureTitle: 'Neutral Inguinal Crease View',
      postureSteps: 'Expose the inguinal crease in neutral hip extension. Calibrate 6-DoF ToF: Tap 1 ASIS → Tap 2 Pubic Symphysis.',
    },
    sweep: [
      { t: 0.0, slide: 0, shift: 30, rotate: 0, tilt: 0, rock: 0, note: '1. Start medially at inguinal crease over pulsatile femoral artery & vein.' },
      { t: 0.5, slide: 0, shift: 15, rotate: 0, tilt: 0, rock: 0, note: '2. Slide laterally past femoral nerve beneath continuous fascia iliaca.' },
      { t: 1.0, slide: 0, shift: 0, rotate: 0, tilt: 0, rock: 0, note: '3. Target view lateral to femoral nerve: sartorius meeting iliacus under fascia iliaca.' },
    ],
    needle: { entry: [-0.019, 0.012], tip: [0.002, 0.028], injRadii: [0.009, 0.003] },
  },
  {
    id: 'sficb',
    region: 'hip',
    name: 'Supra-inguinal fascia iliaca',
    short: 'S-FICB',
    probe: 'linear',
    depth: 0.055,
    gain: -3,
    press: 6,
    ready: true,
    pose: (lm) => {
      const asis = lm['Anterior superior iliac spine'] ?? new THREE.Vector3(-0.0386, 0.080, 0.058);
      const anchor = asis.clone().add(new THREE.Vector3(0.012, -0.022, -0.015));
      const lat = new THREE.Vector3(0.18, 0.98, 0.0).normalize();
      const beam = new THREE.Vector3(-0.25, 0.0, -0.97).normalize();
      beam.sub(lat.clone().multiplyScalar(beam.dot(lat))).normalize();
      return { anchor, lat, beam };
    },
    caption: 'Parasagittal-oblique view just medial to ASIS showing the classic "bowtie sign": sartorius caudally (left) meeting internal oblique cranially (right) over iliacus, with DCIA superficial to fascia iliaca.',
    labels: ['sartorius', 'int_oblique', 'ext_oblique', 'iliacus', 'fascia_iliaca', 'fascia_lata', 'inguinal_lig', 'dcia', 'hip_bone'],
    boneLabels: ['ASIS'],
    camera: { pos: [-0.16, 0.16, 0.42], target: [-0.01, 0.04, 0.04] },
    positioning: {
      ...calHipDefault,
      nonNeutral: false,
      postureTitle: 'Neutral Iliac Fossa Exposure',
      postureSteps: 'Palpate ASIS just above the inguinal ligament. Calibrate 6-DoF ToF: Tap 1 ASIS → Tap 2 Pubic Symphysis.',
    },
    sweep: [
      { t: 0.0, slide: 22, shift: 18, rotate: -10, tilt: 0, rock: 0, note: '1. Start parasagittally directly over ASIS.' },
      { t: 0.5, slide: 10, shift: 8, rotate: -5, tilt: 0, rock: 0, note: '2. Slide medially off ASIS into iliac fossa as iliacus appears deep to fascia iliaca.' },
      { t: 1.0, slide: 0, shift: 0, rotate: 0, tilt: 0, rock: 0, note: '3. Rotate cranial end ~10° toward umbilicus for the Bowtie sign & DCIA.' },
    ],
    needle: { entry: [-0.018, 0.014], tip: [0.005, 0.032], injRadii: [0.010, 0.003] },
  },
  {
    id: 'fem',
    region: 'hip',
    name: 'Femoral nerve block',
    short: 'FEM',
    probe: 'linear',
    depth: 0.042,
    gain: -3,
    press: 8,
    ready: true,
    pose: () => ({
      anchor: new THREE.Vector3(0.0168, -0.0197, 0.0712),
      lat: new THREE.Vector3(1, 0, 0),
      beam: new THREE.Vector3(0, 0, -1),
    }),
    caption: 'Transverse femoral crease view directly centering the triangular hyperechoic femoral nerve immediately lateral to the pulsatile femoral artery and vein, beneath fascia iliaca over iliopsoas.',
    labels: ['fn', 'fa', 'fv', 'fascia_iliaca', 'fascia_lata', 'iliacus', 'psoas', 'pectineus', 'sartorius'],
    boneLabels: [],
    camera: { pos: [-0.12, 0.07, 0.40], target: [0.022, -0.02, 0.03] },
    positioning: {
      ...calHipDefault,
      nonNeutral: false,
      postureTitle: 'Neutral Inguinal Crease View',
      postureSteps: 'Keep leg in neutral rotation with slight external relaxation at the femoral crease. Calibrate 6-DoF ToF: Tap 1 ASIS → Tap 2 Pubic Symphysis.',
    },
    sweep: [
      { t: 0.0, slide: 0, shift: 18, rotate: 0, tilt: 0, rock: 0, note: '1. Identify pulsatile femoral artery & compressible medial femoral vein at inguinal crease.' },
      { t: 0.5, slide: 0, shift: 8, rotate: 0, tilt: 0, rock: 0, note: '2. Slide slightly laterally while optimizing beam tilt perpendicularly across fascia iliaca.' },
      { t: 1.0, slide: 0, shift: 0, rotate: 0, tilt: 0, rock: 0, note: '3. Target FEM view: bright honeycomb femoral nerve wedge deep to fascia iliaca just lateral to femoral artery.' },
    ],
    needle: { entry: [-0.019, 0.012], tip: [0.000, 0.022], injRadii: [0.008, 0.0028] },
  },

  /* ============================== POD 2: THORAX & ABDOMEN ============================== */
  {
    id: 'pecs',
    region: 'thorax_abd',
    name: 'PECS I & II pectoral plane block',
    short: 'PECS',
    probe: 'linear',
    depth: 0.062,
    gain: -2,
    press: 6,
    ready: true,
    pose: () => ({
      anchor: new THREE.Vector3(-0.0711, 0.1593, 0.0644),
      lat: new THREE.Vector3(0.8716, 0.4093, 0.2699).normalize(),
      beam: new THREE.Vector3(0.3597, -0.1599, -0.9193).normalize(),
    }),
    caption: 'Infraclavicular / anterior axillary fold view at ribs 3–4 showing Pectoralis major (sternal head), Clavipectoral fascia, Pectoralis minor, pectoral branch of thoracoacromial artery (PECS I interface), and Serratus anterior over the 4th rib & Parietal pleura (PECS II deep plane).',
    labels: ['pec_maj_stern', 'pec_minor', 'serratus_ant', 'clavipect_fascia', 'pectoral_branch_a', 'lat_pectoral_n', 'med_pectoral_n', 'lat_thoracic_a', 'lat_thoracic_v', 'intercostal_n', 'rib4', 'parietal_pleura', 'lung_sup'],
    boneLabels: ['4th rib'],
    camera: { pos: [-0.26, 0.22, 0.36], target: [-0.05, 0.15, 0.04] },
    positioning: {
      ...calThoraxDefault,
      nonNeutral: true,
      postureTitle: 'Supine with Arm Abducted 60°–90°',
      postureSteps: 'Position patient supine with the scanned arm abducted 60°–90° (or hand behind head) to open the anterior axillary fold before calibrating 6-DoF ToF.',
    },
    sweep: [
      { t: 0.0, slide: 14, shift: 16, rotate: 0, tilt: 0, rock: 0, note: '1. Begin medially beneath clavicle identifying Pectoralis major, Pectoralis minor, and pectoral branch artery (PECS I).' },
      { t: 0.5, slide: 7, shift: 8, rotate: 0, tilt: 0, rock: 0, note: '2. Slide inferolaterally toward the 3rd–4th rib counting ribs over hyperechoic Parietal pleura.' },
      { t: 1.0, slide: 0, shift: 0, rotate: 0, tilt: 0, rock: 0, note: '3. Target PECS II view: deep fascial plane between Pectoralis minor and Serratus anterior atop 4th rib.' },
    ],
    needle: { entry: [-0.022, 0.016], tip: [-0.004, 0.046], injRadii: [0.011, 0.003] },
  },
  {
    id: 'sap',
    region: 'thorax_abd',
    name: 'Serratus anterior plane block',
    short: 'SAP',
    probe: 'linear',
    depth: 0.056,
    gain: -2,
    press: 5,
    ready: true,
    pose: () => ({
      anchor: new THREE.Vector3(-0.0982, 0.1093, -0.0888),
      lat: new THREE.Vector3(-0.3951, 0.6828, 0.6146).normalize(),
      beam: new THREE.Vector3(0.8412, 0.0, 0.5408).normalize(),
    }),
    caption: 'Mid-axillary sagittal-oblique view at the 5th–7th rib level displaying superficial Latissimus dorsi overlying Serratus anterior (long thoracic & thoracodorsal nerves between fascia), intercostal muscles, hyperechoic ribs with posterior shadowing, and bright sliding Parietal pleura.',
    labels: ['lat_dorsi', 'serratus_ant', 'thoracodorsal_n', 'long_thoracic_n', 'thoracodorsal_a', 'ext_intercostal', 'int_intercostal', 'rib6', 'rib7', 'intercostal_n', 'parietal_pleura', 'lung_inf'],
    boneLabels: ['6th rib', '7th rib'],
    camera: { pos: [-0.36, 0.16, -0.22], target: [-0.06, 0.12, -0.06] },
    positioning: {
      ...calThoraxDefault,
      nonNeutral: true,
      postureTitle: 'Lateral Decubitus or Supine Arm Raised Overhead',
      postureSteps: 'Place scanned side up (lateral decubitus) or raise arm overhead in supine position to expose the mid-axillary 5th–6th rib window prior to 6-DoF ToF calibration.',
    },
    sweep: [
      { t: 0.0, slide: 0, shift: -18, rotate: 0, tilt: 0, rock: 0, note: '1. Place transducer posterolaterally over thick Latissimus dorsi belly.' },
      { t: 0.5, slide: 0, shift: -9, rotate: 0, tilt: 0, rock: 0, note: '2. Slide anteriorly across mid-axillary line tracking thinning Latissimus dorsi tapering over Serratus anterior.' },
      { t: 1.0, slide: 0, shift: 0, rotate: 0, tilt: 0, rock: 0, note: '3. Target SAP view: fascial interface between Latissimus dorsi & Serratus anterior superficial to 6th–7th ribs & pleura.' },
    ],
    needle: { entry: [-0.022, 0.015], tip: [0.002, 0.036], injRadii: [0.012, 0.003] },
  },
  {
    id: 'esp',
    region: 'thorax_abd',
    name: 'Thoracic erector spinae plane block',
    short: 'ESP',
    probe: 'linear',
    depth: 0.064,
    gain: -3,
    press: 8,
    ready: true,
    pose: () => ({
      anchor: new THREE.Vector3(0.0320, 0.2108, -0.1457),
      lat: new THREE.Vector3(0.0, 1.0, 0.0).normalize(),
      beam: new THREE.Vector3(0.0400, 0.0, 0.9992).normalize(),
    }),
    caption: 'Paramidian sagittal scan ~3 cm lateral to the T5 spinous process demonstrating the classic 3-muscle stack (Trapezius, Rhomboid major, Erector spinae / Longissimus) directly overlying the squared hyperechoic T5 transverse process tip and adjacent Parietal pleura.',
    labels: ['trapezius_desc', 'trapezius_trans', 'trapezius_asc', 'rhomboid_maj', 'rhomboid_min', 'longissimus_t', 'thoracic_dorsal_rami', 't5', 'rib5', 'rib6', 't6', 'parietal_pleura', 'lung_inf', 'intercostal_n'],
    boneLabels: ['T5 TP', '5th rib'],
    camera: { pos: [-0.14, 0.28, -0.44], target: [0.03, 0.20, -0.10] },
    positioning: {
      ...calThoraxDefault,
      nonNeutral: true,
      postureTitle: 'Sitting Flexed Forward or Prone Before Scan',
      postureSteps: 'Position patient sitting leaning forward or prone to protract the scapula and flatten thoracic erector spinae (~3 cm lateral to T5 spinous process).',
    },
    sweep: [
      { t: 0.0, slide: 0, shift: 22, rotate: 0, tilt: 0, rock: 0, note: '1. Start ~5 cm laterally identifying rounded curved ribs and bright sliding Parietal pleura.' },
      { t: 0.5, slide: 0, shift: 10, rotate: 0, tilt: 0, rock: 0, note: '2. Slide medially watching rounded ribs transition at the costotransverse junction.' },
      { t: 1.0, slide: 0, shift: 0, rotate: 0, tilt: 0, rock: 0, note: '3. Target ESP view: flat squared T5 transverse process deep to Erector spinae & Rhomboid major.' },
    ],
    needle: { entry: [0.020, 0.018], tip: [-0.002, 0.044], injRadii: [0.011, 0.003] },
  },
  {
    id: 'tap',
    region: 'thorax_abd',
    name: 'Transversus abdominis plane block',
    short: 'TAP',
    probe: 'linear',
    depth: 0.055,
    gain: -2,
    press: 6,
    ready: true,
    pose: () => ({
      anchor: new THREE.Vector3(-0.0459, -0.1150, 0.0600),
      lat: new THREE.Vector3(0.6222, 0.0, 0.7828).normalize(),
      beam: new THREE.Vector3(0.7828, 0.0, -0.6222).normalize(),
    }),
    caption: 'Lateral abdominal wall mid-axillary transverse scan between costal margin and iliac crest visualizing the three layered muscular bellies: External abdominal oblique, Internal abdominal oblique, and Transversus abdominis above transversalis fascia and parietal peritoneum.',
    labels: ['ext_obl', 'int_obl', 'trans_abd', 'intercostal_n', 'transversalis_fascia', 'peritoneum'],
    boneLabels: [],
    camera: { pos: [-0.30, -0.08, 0.34], target: [-0.03, -0.11, 0.04] },
    positioning: {
      ...calThoraxDefault,
      nonNeutral: false,
      postureTitle: 'Supine Lateral Abdominal Wall Window',
      postureSteps: 'Position patient supine with arms folded across the chest to expose the flank between lower costal margin and iliac crest. Calibrate 6-DoF ToF: Tap 1 Xiphoid → Tap 2 ASIS.',
    },
    sweep: [
      { t: 0.0, slide: 0, shift: 20, rotate: 0, tilt: 0, rock: 0, note: '1. Identify Rectus abdominis anteromedially and track its lateral aponeurosis (linea semilunaris).' },
      { t: 0.5, slide: 0, shift: 10, rotate: 0, tilt: 0, rock: 0, note: '2. Slide laterally across mid-axillary flank to reveal the 3-layered muscle triad.' },
      { t: 1.0, slide: 0, shift: 0, rotate: 0, tilt: 0, rock: 0, note: '3. Target TAP view: bright fascial plane between Internal oblique and Transversus abdominis.' },
    ],
    needle: { entry: [-0.022, 0.012], tip: [0.002, 0.026], injRadii: [0.012, 0.003] },
  },
  {
    id: 'rsb',
    region: 'thorax_abd',
    name: 'Rectus sheath block',
    short: 'RSB',
    probe: 'linear',
    depth: 0.050,
    gain: -2,
    press: 5,
    ready: true,
    pose: () => ({
      anchor: new THREE.Vector3(0.0395, -0.0350, 0.1076),
      lat: new THREE.Vector3(0.9968, 0.0, 0.0800).normalize(),
      beam: new THREE.Vector3(0.0800, 0.0, -0.9968).normalize(),
    }),
    caption: 'Transverse supraumbilical paramedian scan centering the oval hypoechoic Rectus abdominis bounded by Anterior rectus sheath superficially, Linea alba medially, and double hyperechoic Posterior rectus sheath & parietal peritoneum deeply alongside superior epigastric vessels.',
    labels: ['rectus_abd', 'ant_rectus_sheath', 'post_rectus_sheath', 'linea_alba', 'ant_cut_intercostal_n', 'sup_epigastric_a', 'sup_epigastric_v', 'transversalis_fascia', 'peritoneum', 'int_obl', 'ext_obl'],
    boneLabels: [],
    camera: { pos: [-0.14, 0.02, 0.36], target: [0.04, -0.035, 0.08] },
    positioning: {
      ...calThoraxDefault,
      nonNeutral: false,
      postureTitle: 'Supine Paramedian Anterior Abdominal View',
      postureSteps: 'Keep patient supine and relaxed just lateral to midline above the umbilicus before calibrating 6-DoF ToF: Tap 1 Xiphoid → Tap 2 ASIS.',
    },
    sweep: [
      { t: 0.0, slide: 0, shift: -16, rotate: 0, tilt: 0, rock: 0, note: '1. Center over Linea alba in midline and verify hyperechoic peritoneal stripe depth.' },
      { t: 0.5, slide: 0, shift: -8, rotate: 0, tilt: 0, rock: 0, note: '2. Slide laterally to outline full biconvex belly of Rectus abdominis.' },
      { t: 1.0, slide: 0, shift: 0, rotate: 0, tilt: 0, rock: 0, note: '3. Target RSB view: plane between Rectus belly and bright Posterior rectus sheath (protecting epigastric vessels).' },
    ],
    needle: { entry: [-0.020, 0.014], tip: [0.002, 0.032], injRadii: [0.011, 0.0028] },
  },
  {
    id: 'qlb',
    region: 'thorax_abd',
    name: 'Quadratus lumborum (Shamrock) block',
    short: 'QLB',
    probe: 'convex',
    depth: 0.110,
    gain: -5,
    press: 8,
    ready: true,
    pose: () => ({
      anchor: new THREE.Vector3(-0.0339, -0.1051, -0.1000),
      lat: new THREE.Vector3(-0.5408, 0.0, 0.8412).normalize(),
      beam: new THREE.Vector3(0.8412, 0.0, 0.5408).normalize(),
    }),
    caption: 'Curvilinear posterolateral flank transverse view at L3–L4 ("Shamrock Sign"): hyperechoic L3 transverse process forms the stem surrounded by Quadratus lumborum laterally, Erector spinae (iliocostalis/longissimus) posteriorly, and Psoas major anteriorly wrapped by thoracolumbar fascia.',
    labels: ['quad_lumb', 'psoas_major', 'iliocostalis_l', 'longissimus_t', 'l3', 'tlf_ant', 'tlf_mid', 'tlf_post', 'trans_abd', 'int_obl', 'ext_obl', 'lat_dorsi', 'kidney', 'iliohypogastric_n'],
    boneLabels: ['L3 TP'],
    camera: { pos: [-0.34, -0.05, -0.32], target: [0.01, -0.10, -0.02] },
    positioning: {
      ...calThoraxDefault,
      nonNeutral: true,
      postureTitle: 'Lateral Decubitus or Flank Cushion Elevated Before Scan',
      postureSteps: 'Position patient in lateral decubitus (scanned flank up) or place a roll beneath the flank to widen the space between iliac crest and 12th rib prior to 6-DoF ToF calibration.',
    },
    sweep: [
      { t: 0.0, slide: 0, shift: 18, rotate: 0, tilt: 0, rock: 0, note: '1. Begin anterolaterally over TAP 3-muscle layers and trace their posterior aponeurotic taper.' },
      { t: 0.5, slide: 0, shift: 9, rotate: 0, tilt: 0, rock: 0, note: '2. Sweep posteriorly above iliac crest until Quadratus lumborum appears lateral to L3 transverse process.' },
      { t: 1.0, slide: 0, shift: 0, rotate: 0, tilt: 0, rock: 0, note: '3. Target QLB Shamrock: L3 TP bordered by QL (lat), Erector spinae (post), and Psoas (ant).' },
    ],
    needle: { entry: [-0.030, 0.032], tip: [0.002, 0.068], injRadii: [0.014, 0.004] },
  },

  /* ============================== POD 3: LUMBAR SPINE & CHRONIC PAIN ============================== */
  {
    id: 'l_neur',
    region: 'spine_pain',
    name: 'Lumbar neuraxial (PSO) scan',
    short: 'NEUR',
    probe: 'convex',
    depth: 0.105,
    gain: -5,
    press: 10,
    ready: true,
    pose: () => ({
      anchor: new THREE.Vector3(-0.0267, 0.0640, -0.0533),
      lat: new THREE.Vector3(0.0, 1.0, 0.0).normalize(),
      beam: new THREE.Vector3(0.2800, 0.0, 0.9600).normalize(),
    }),
    caption: 'Paramedian sagittal oblique (PSO) L3–L4/L5 window angling slightly medially beneath lumbar laminae ("sawtooth" acoustic shadows) to reveal the hyperechoic Posterior Complex (ligamentum flavum + spinal dura), dark anechoic intrathecal CSF (thecal sac) containing cauda equina, and Anterior Complex (PLL/disc/body).',
    labels: ['thecal_sac', 'spinal_dura', 'lig_flavum', 'l4', 'l3', 'l5', 'cauda_equina', 'post_long_lig', 'disc_l34', 'disc_l45', 'multifidus_r', 'longissimus_r', 'tlf_post_r'],
    boneLabels: ['L3 lamina', 'L4 lamina'],
    camera: { pos: [-0.26, 0.12, -0.36], target: [-0.01, 0.05, 0.0] },
    positioning: {
      ...calSpineDefault,
      nonNeutral: true,
      postureTitle: 'Sitting Lumbar Flexion ("Arched Back") Before Scan',
      postureSteps: 'Have patient sit hugging a pillow with lumbar spine flexed (or lateral flexed) to open interspinous & interlaminar windows before 6-DoF ToF calibration.',
    },
    sweep: [
      { t: 0.0, slide: 0, shift: 20, rotate: 0, tilt: 0, rock: 0, note: '1. Start laterally over lumbar transverse processes ("trident sign") for level counting from sacrum.' },
      { t: 0.5, slide: 0, shift: 10, rotate: 0, tilt: 0, rock: 0, note: '2. Slide medially onto articular processes ("camel hump") then to sloping lumbar laminae ("sawtooth").' },
      { t: 1.0, slide: 0, shift: 0, rotate: 0, tilt: 0, rock: 0, note: '3. Target PSO view: bright Lig. flavum/Dura Posterior Complex above black CSF Thecal sac.' },
    ],
    needle: { entry: [0.026, 0.022], tip: [-0.002, 0.064], injRadii: [0.012, 0.004] },
  },
  {
    id: 'l_mbb',
    region: 'spine_pain',
    name: 'Lumbar medial branch (facet) block',
    short: 'L-MBB',
    probe: 'convex',
    depth: 0.095,
    gain: -5,
    press: 9,
    ready: true,
    pose: () => ({
      anchor: new THREE.Vector3(-0.0168, 0.0403, -0.0563),
      lat: new THREE.Vector3(0.9982, 0.0, -0.0601).normalize(),
      beam: new THREE.Vector3(0.0600, -0.0500, 0.9969).normalize(),
    }),
    caption: 'Transverse lumbar L4–L5 view centered on the hyperechoic "step-down" osseous groove formed where the L5 superior articular process meets the L5 transverse process root — harboring the L4 medial branch deep to multifidus & erector spinae.',
    labels: ['l4_medial_branch', 'l5', 'l4', 'multifidus_r', 'longissimus_r', 'iliocostalis_r', 'tlf_post_r', 'thecal_sac', 'spinal_dura'],
    boneLabels: ['L5 SAP/TP', 'L4 SP'],
    camera: { pos: [-0.22, 0.14, -0.34], target: [-0.01, 0.04, -0.02] },
    positioning: {
      ...calSpineDefault,
      nonNeutral: true,
      postureTitle: 'Prone with Abdominal Pillow Cushion Before Scan',
      postureSteps: 'Place patient prone with a pillow under the abdomen to flatten lumbar lordosis before calibrating 6-DoF ToF: Tap 1 PSIS → Tap 2 L3 Spinous Process.',
    },
    sweep: [
      { t: 0.0, slide: 14, shift: 0, rotate: 0, tilt: 0, rock: 0, note: '1. Begin cephalad at L4 spinous process midline and track hyperechoic lamina laterally.' },
      { t: 0.5, slide: 7, shift: 0, rotate: 0, tilt: 0, rock: 0, note: '2. Slide slightly caudad to identify the rounded L5 superior articular process stepping down to TP.' },
      { t: 1.0, slide: 0, shift: 0, rotate: 0, tilt: 0, rock: 0, note: '3. Target L-MBB view: periosteal SAP–TP junction housing L4 medial branch beneath multifidus.' },
    ],
    needle: { entry: [-0.028, 0.024], tip: [-0.008, 0.059], injRadii: [0.009, 0.003] },
  },
  {
    id: 'sij',
    region: 'spine_pain',
    name: 'Sacroiliac joint injection',
    short: 'SIJ',
    probe: 'convex',
    depth: 0.088,
    gain: -5,
    press: 9,
    ready: true,
    pose: () => ({
      anchor: new THREE.Vector3(-0.0291, -0.0358, -0.0808),
      lat: new THREE.Vector3(0.9927, 0.0, -0.1203).normalize(),
      beam: new THREE.Vector3(0.1203, 0.0, 0.9927).normalize(),
    }),
    caption: 'Transverse sacral S1–S2 scan bridging laterally from the midline sacral spinous crest toward the overhanging PSIS (ilium), delineating the hypoechoic posterior sacroiliac joint cleft sealed by Posterior sacroiliac & interosseous ligaments deep to gluteus maximus.',
    labels: ['post_si_lig', 'inteross_si_lig', 's1_s3_lat_branches', 'ilium_r', 'sacrum', 'glut_max_r', 'iliocostalis_r', 'longissimus_r', 'l5_dorsal_ramus'],
    boneLabels: ['PSIS', 'Sacrum'],
    camera: { pos: [-0.24, 0.06, -0.34], target: [-0.03, -0.03, -0.03] },
    positioning: {
      ...calSpineDefault,
      nonNeutral: true,
      postureTitle: 'Prone Neutral Pelvis Alignment Before Scan',
      postureSteps: 'Position patient prone with toes pointed inward slightly to relax gluteus maximus before calibrating 6-DoF ToF: Tap 1 PSIS → Tap 2 L3 Spinous Process.',
    },
    sweep: [
      { t: 0.0, slide: 18, shift: 16, rotate: 0, tilt: 0, rock: 0, note: '1. Start superiorly at L5–S1 midline ridge and glide inferolaterally toward the PSIS ridge.' },
      { t: 0.5, slide: 9, shift: 8, rotate: 0, tilt: 0, rock: 0, note: '2. Track PSIS overhanging shelf until the hypoechoic cleft above dorsal sacrum appears.' },
      { t: 1.0, slide: 0, shift: 0, rotate: 0, tilt: 0, rock: 0, note: '3. Target SIJ view: lower S2 posterior sacroiliac cleft & ligament between Ilium and Sacrum.' },
    ],
    needle: { entry: [0.028, 0.022], tip: [-0.015, 0.047], injRadii: [0.010, 0.003] },
  },
  {
    id: 'caudal',
    region: 'spine_pain',
    name: 'Caudal epidural sacral hiatus block',
    short: 'CAUDAL',
    probe: 'linear',
    depth: 0.055,
    gain: -5,
    press: 5,
    ready: true,
    pose: () => ({
      anchor: new THREE.Vector3(0.0012, -0.0830, -0.0869),
      lat: new THREE.Vector3(1.0, 0.0, 0.0).normalize(),
      beam: new THREE.Vector3(0.0, 0.1400, 0.9901).normalize(),
    }),
    caption: 'Transverse sacral hiatus ("Frog Sign"): symmetric hyperechoic sacral cornua flank the curved dorsal bone floor of the sacrum, bridged superficially by the taut hyperechoic Sacrococcygeal ligament enclosing the hypoechoic sacral epidural space & cauda equina roots.',
    labels: ['sacrococcygeal_lig', 'sacrum', 'cauda_equina', 'post_si_lig', 'post_si_lig_l', 'glut_max_l', 'glut_max_r', 'median_sacral_a'],
    boneLabels: ['Sacral cornua'],
    camera: { pos: [-0.14, 0.02, -0.32], target: [0.0, -0.08, -0.05] },
    positioning: {
      ...calSpineDefault,
      nonNeutral: true,
      postureTitle: 'Prone with Toes Pointed Medially ("Pigeon-Toed")',
      postureSteps: 'Position patient prone (or lateral Sims) with internal hip rotation to separate the gluteal cleft cleanly over the sacral hiatus before calibrating 6-DoF ToF.',
    },
    sweep: [
      { t: 0.0, slide: 14, shift: 0, rotate: 0, tilt: 0, rock: 0, note: '1. Begin slightly cranial over solid fused dorsal sacrum midline ridge.' },
      { t: 0.5, slide: 7, shift: 0, rotate: 0, tilt: 0, rock: 0, note: '2. Slide caudad into intergluteal crease watching dorsal sacral roof divide into two sacral cornua.' },
      { t: 1.0, slide: 0, shift: 0, rotate: 0, tilt: 0, rock: 0, note: '3. Target CAUDAL view: bright Sacrococcygeal ligament spanning sacral cornua above Cauda equina.' },
    ],
    needle: { entry: [-0.018, 0.016], tip: [-0.001, 0.039], injRadii: [0.009, 0.003] },
  },

  /* ============================== POD 4: LOWER LIMB (THIGH, KNEE & ANKLE) ============================== */
  {
    id: 'acb',
    region: 'lower_limb',
    name: 'Adductor canal block',
    short: 'ACB',
    probe: 'linear',
    depth: 0.060,
    gain: -2,
    press: 6,
    ready: true,
    pose: () => ({
      anchor: new THREE.Vector3(0.0363, 0.2382, 0.0555),
      lat: new THREE.Vector3(0.7317, 0.0, -0.6816).normalize(),
      beam: new THREE.Vector3(-0.6816, 0.0, -0.7317).normalize(),
    }),
    caption: 'Transverse mid-thigh subsartorial view centering the boat-shaped Sartorius muscle and bright hyperechoic Vastoadductor membrane roof bordering Vastus medialis & Adductor longus/magnus — framing the Saphenous nerve & Nerve to vastus medialis adjacent to the pulsatile Femoral artery.',
    labels: ['saphenous_n', 'nvm', 'vasoadductor_mem', 'femoral_a', 'femoral_v', 'sartorius', 'vastus_med', 'adductor_long', 'adductor_mag', 'ant_cut_fem_n', 'ant_obt_n', 'fascia_lata', 'gsv'],
    boneLabels: ['Femur'],
    camera: { pos: [0.22, 0.26, 0.28], target: [0.02, 0.24, 0.03] },
    positioning: {
      ...calLowerLimbDefault,
      nonNeutral: true,
      postureTitle: 'Supine with Knee Slightly Flexed & Leg Externally Rotated',
      postureSteps: 'Position patient supine with slight knee flexion and mild hip external rotation ("frog-leg" support) to expose the anteromedial mid-thigh before 6-DoF ToF calibration.',
    },
    sweep: [
      { t: 0.0, slide: 20, shift: 0, rotate: 0, tilt: 0, rock: 0, note: '1. Begin proximally in femoral triangle tracing Femoral artery medially beneath Sartorius.' },
      { t: 0.5, slide: 10, shift: 0, rotate: 0, tilt: 0, rock: 0, note: '2. Follow Femoral artery distally until Sartorius sits directly atop Vastus medialis & Adductor longus.' },
      { t: 1.0, slide: 0, shift: 0, rotate: 0, tilt: 0, rock: 0, note: '3. Target ACB view: hyperechoic Vastoadductor roof above Saphenous n., NVM & Femoral artery.' },
    ],
    needle: { entry: [-0.022, 0.010], tip: [0.003, 0.015], injRadii: [0.008, 0.003] },
  },
  {
    id: 'pop',
    region: 'lower_limb',
    name: 'Popliteal sciatic nerve block',
    short: 'POP',
    probe: 'linear',
    depth: 0.058,
    gain: -2,
    press: 7,
    ready: true,
    pose: () => ({
      anchor: new THREE.Vector3(-0.0027, 0.1334, -0.0492),
      lat: new THREE.Vector3(1.0, 0.0, 0.0).normalize(),
      beam: new THREE.Vector3(0.0, 0.0500, 0.9987).normalize(),
    }),
    caption: 'Posterior distal thigh transverse scan ~5 cm above the popliteal crease between Biceps femoris and Semimembranosus capturing the Tibial and Common fibular (peroneal) divisions diverging inside the shared bright figure-8 Vloka paraneural sheath superficial to Popliteal artery & vein.',
    labels: ['tibial_n', 'common_fibular_n', 'vl_paraneural', 'med_sural_cut_n', 'slgn', 'popliteal_a', 'popliteal_v', 'biceps_fem_long', 'biceps_fem_short', 'semimembranosus', 'popliteal_fascia', 'femur'],
    boneLabels: ['Femur'],
    camera: { pos: [-0.14, 0.18, -0.32], target: [0.0, 0.13, -0.02] },
    positioning: {
      ...calLowerLimbDefault,
      nonNeutral: true,
      postureTitle: 'Prone (or Supine with Calf Elevated on Pillow)',
      postureSteps: 'Position patient prone (or supine with lower leg elevated 15–20 cm on foam/pillow) to expose the posterior distal thigh above the popliteal crease prior to calibration.',
    },
    sweep: [
      { t: 0.0, slide: -18, shift: 0, rotate: 0, tilt: 0, rock: 0, note: '1. Start distally at popliteal crease locating pulsatile Popliteal artery & superficial Tibial nerve.' },
      { t: 0.5, slide: -9, shift: 0, rotate: 0, tilt: 0, rock: 0, note: '2. Sweep proximally ("traffic-cop sign") watching Common fibular nerve converge toward Tibial nerve.' },
      { t: 1.0, slide: 0, shift: 0, rotate: 0, tilt: 0, rock: 0, note: '3. Target POP view: shared Vloka paraneural sheath uniting Tibial & Common fibular nerves.' },
    ],
    needle: { entry: [-0.024, 0.022], tip: [-0.002, 0.031], injRadii: [0.009, 0.003] },
  },
  {
    id: 'ipack',
    region: 'lower_limb',
    name: 'iPACK posterior knee block',
    short: 'iPACK',
    probe: 'convex',
    depth: 0.062,
    gain: -5,
    press: 8,
    ready: true,
    pose: () => ({
      anchor: new THREE.Vector3(0.0107, 0.0900, -0.0530),
      lat: new THREE.Vector3(0.9798, 0.0, 0.2000).normalize(),
      beam: new THREE.Vector3(-0.2000, 0.0, 0.9798).normalize(),
    }),
    caption: 'Distal posteromedial femur–popliteal interspace scan above the femoral condyles delineating the bright flat posterior cortex of distal Femur & Posterior knee joint capsule deeply, clearly separated from the superficial Popliteal artery, vein, and Tibial nerve.',
    labels: ['knee_capsule', 'femur', 'popliteal_a', 'popliteal_v', 'tibial_n', 'vl_paraneural', 'gastroc_med', 'semimembranosus', 'popliteal_fascia', 'semitendinosus', 'gastroc_lat'],
    boneLabels: ['Distal femur'],
    camera: { pos: [0.16, 0.14, -0.30], target: [0.01, 0.09, -0.02] },
    positioning: {
      ...calLowerLimbDefault,
      nonNeutral: true,
      postureTitle: 'Supine with Knee Flexed 30° & Externally Rotated Before Scan',
      postureSteps: 'Keep patient supine with knee flexed 30°–40° and externally rotated to place the transducer posteromedially above the medial femoral condyle before 6-DoF ToF calibration.',
    },
    sweep: [
      { t: 0.0, slide: -16, shift: 0, rotate: 0, tilt: 0, rock: 0, note: '1. Start at distal femoral condyle level visualizing twin bulbous rounded condylar shadows.' },
      { t: 0.5, slide: -8, shift: 0, rotate: 0, tilt: 0, rock: 0, note: '2. Slide 2 cm proximally until the condyles merge into a flat bright posterior femoral cortex.' },
      { t: 1.0, slide: 0, shift: 0, rotate: 0, tilt: 0, rock: 0, note: '3. Target iPACK view: open potential space between Posterior knee capsule/Femur and Popliteal a.' },
    ],
    needle: { entry: [0.024, 0.025], tip: [-0.006, 0.028], injRadii: [0.011, 0.0032] },
  },
  {
    id: 'ankle_ptn',
    region: 'lower_limb',
    name: 'Ankle posterior tibial nerve block',
    short: 'PTN',
    probe: 'hockey',
    depth: 0.036,
    gain: -5,
    press: 4,
    ready: true,
    pose: () => ({
      anchor: new THREE.Vector3(0.0288, -0.2946, -0.0417),
      lat: new THREE.Vector3(0.6222, 0.0, 0.7828).normalize(),
      beam: new THREE.Vector3(-0.7828, 0.0, 0.6222).normalize(),
    }),
    caption: 'High-frequency hockey-stick view just posterior and cranial to the Medial malleolus ("Tom, Dick And Very Nervous Harry"): bright honeycomb Tibial nerve lies directly deep to the Flexor retinaculum right behind the pulsatile Posterior tibial artery & paired veins.',
    labels: ['tibial_n', 'post_tibial_a', 'post_tibial_v', 'flexor_ret', 'tibia', 'tibialis_post', 'fdl', 'fhl', 'achilles_tendon', 'crural_fascia'],
    boneLabels: ['Med. malleolus'],
    camera: { pos: [0.18, -0.24, -0.18], target: [0.01, -0.295, -0.02] },
    positioning: {
      ...calLowerLimbDefault,
      nonNeutral: true,
      postureTitle: 'Supine with Ankle Dorsiflexed & Externally Rotated',
      postureSteps: 'Externally rotate hip/ankle (or place ankle on lateral side) to expose the medial retromalleolar groove cleanly prior to 6-DoF ToF calibration.',
    },
    sweep: [
      { t: 0.0, slide: 0, shift: 12, rotate: 0, tilt: 0, rock: 0, note: '1. Anchor anteriorly on hyperechoic Medial malleolus bone cortex.' },
      { t: 0.5, slide: 0, shift: 6, rotate: 0, tilt: 0, rock: 0, note: '2. Slide posteriorly across flexor tendons (Tibialis posterior, FDL) beneath Flexor retinaculum.' },
      { t: 1.0, slide: 0, shift: 0, rotate: 0, tilt: 0, rock: 0, note: '3. Target PTN view: honeycomb Tibial nerve nested immediately beside Posterior tibial a./v.' },
    ],
    needle: { entry: [-0.014, 0.008], tip: [0.000, 0.012], injRadii: [0.005, 0.002] },
  },
  {
    id: 'ankle_dpn',
    region: 'lower_limb',
    name: 'Ankle deep peroneal nerve block',
    short: 'DPN',
    probe: 'hockey',
    depth: 0.030,
    gain: -4,
    press: 4,
    ready: true,
    pose: () => ({
      anchor: new THREE.Vector3(-0.0003, -0.2841, 0.0242),
      lat: new THREE.Vector3(0.9982, 0.0, 0.0601).normalize(),
      beam: new THREE.Vector3(0.0600, -0.0500, -0.9969).normalize(),
    }),
    caption: 'Transverse anterior ankle crease hockey-stick scan over the smooth hyperechoic dorsal cortex of distal Tibia/Talus visualizing the Anterior tibial artery flanked by Tibialis anterior and Extensor hallucis longus tendons — identifying the small Deep fibular (peroneal) nerve directly lateral to the artery beneath Inferior extensor retinaculum.',
    labels: ['deep_fibular_n', 'ant_tibial_a', 'tibia', 'talus', 'inf_ext_ret', 'ehl', 'tibialis_ant', 'edl', 'dorsalis_pedis_a', 'gsv'],
    boneLabels: ['Distal tibia', 'Talus'],
    camera: { pos: [-0.08, -0.22, 0.24], target: [0.0, -0.285, 0.01] },
    positioning: {
      ...calLowerLimbDefault,
      nonNeutral: false,
      postureTitle: 'Supine with Foot Resting Plantar-Flexed Neutrally',
      postureSteps: 'Support calf gently so the anterior ankle crease sits flat facing upwards before calibrating 6-DoF ToF: Tap 1 Med. Fem. Condyle → Tap 2 Med. Malleolus.',
    },
    sweep: [
      { t: 0.0, slide: -12, shift: 0, rotate: 0, tilt: 0, rock: 0, note: '1. Place hockey-stick transducer distally over midfoot Dorsalis pedis pulse.' },
      { t: 0.5, slide: -6, shift: 0, rotate: 0, tilt: 0, rock: 0, note: '2. Slide proximally to anterior intermalleolar crease over flat distal Tibia cortex.' },
      { t: 1.0, slide: 0, shift: 0, rotate: 0, tilt: 0, rock: 0, note: '3. Target DPN view: hyperechoic Deep fibular nerve lateral to Anterior tibial a. under extensor tendons.' },
    ],
    needle: { entry: [-0.015, 0.009], tip: [-0.008, 0.018], injRadii: [0.004, 0.0018] },
  },

  /* ============================== POD 5: HEAD & CRANIOFACIAL ============================== */
  {
    id: 'gon',
    region: 'head_face',
    name: 'Greater occipital nerve (C2)',
    short: 'GON',
    probe: 'linear',
    depth: 0.050,
    gain: -3,
    press: 4,
    ready: true,
    pose: () => {
      const anchor = new THREE.Vector3(0.0003, -0.0331, -0.0647);
      const beam = new THREE.Vector3(-0.0801, -0.1002, 0.9917).normalize();
      const lat = new THREE.Vector3(0.9968, 0.0, 0.0805).normalize();
      lat.addScaledVector(beam, -lat.dot(beam)).normalize();
      return { anchor, lat, beam };
    },
    caption: 'Transverse suboccipital C2 bifid-spinous scan delineating Semispinalis capitis superficially above the broad Obliquus capitis inferior muscle spanning C2 spinous process to C1 TP — framing the Greater occipital nerve in the intermuscular fascial plane alongside Occipital artery.',
    labels: ['greater_occipital_n', 'obliquus_inf_cap', 'semispinalis_cap', 'splenius_cap', 'rectus_cap_post_maj', 'c2_axis', 'c1_atlas', 'occipital_a', 'inv_cerv_fascia'],
    boneLabels: ['C2 spinous', 'C1 TP'],
    camera: { pos: [-0.08, 0.02, -0.28], target: [0.0, -0.035, -0.04] },
    positioning: {
      ...calHeadFaceDefault,
      nonNeutral: true,
      postureTitle: 'Sitting Neutral Chin Tucked or Prone Occiput Exposed',
      postureSteps: 'Slightly flex the craniocervical junction ("chin-tuck") so the suboccipital triangle below the occiput opens cleanly to ultrasound & webcam/ToF.',
    },
    sweep: [
      { t: 0.0, slide: 14, shift: 0, rotate: 0, tilt: 0, rock: 0, note: '1. Start high on the bright smooth Occipital bone shelf in the midline.' },
      { t: 0.5, slide: 7, shift: 0, rotate: 0, tilt: 0, rock: 0, note: '2. Slide caudally past the C1 arch down onto the forked C2 spinous process.' },
      { t: 1.0, slide: 0, shift: 0, rotate: 0, tilt: 0, rock: 0, note: '3. Target GON view: Greater occipital nerve in the plane between Semispinalis capitis & Obliquus capitis inferior.' },
    ],
    needle: { entry: [0.016, 0.010], tip: [-0.005, 0.015], injRadii: [0.006, 0.0022] },
  },
  {
    id: 'son',
    region: 'head_face',
    name: 'Supraorbital & supratrochlear n.',
    short: 'SON',
    probe: 'hockey',
    depth: 0.025,
    gain: -4,
    press: 2,
    ready: true,
    pose: () => {
      const anchor = new THREE.Vector3(-0.0116, 0.0556, 0.0928);
      const beam = new THREE.Vector3(0.2197, -0.1798, -0.9589).normalize();
      const lat = new THREE.Vector3(0.9747, 0.0004, 0.2233).normalize();
      lat.addScaledVector(beam, -lat.dot(beam)).normalize();
      return { anchor, lat, beam };
    },
    caption: 'High-frequency hockey-stick scan transversely along the superior orbital rim demonstrating the hyperechoic Frontal bone cortex with Supraorbital notch housing the Supraorbital nerve & artery deep to Frontalis muscle.',
    labels: ['supraorbital_n', 'supraorbital_a', 'supratrochlear_a', 'supratrochlear_n', 'ophthalmic_n', 'frontalis', 'orbicularis_oculi', 'frontal_bone'],
    boneLabels: ['Supraorbital notch'],
    camera: { pos: [-0.10, 0.10, 0.28], target: [-0.01, 0.05, 0.07] },
    positioning: {
      ...calHeadFaceDefault,
      nonNeutral: false,
      postureTitle: 'Supine or Upright Neutral Brow Window',
      postureSteps: 'Face webcam neutrally with brow relaxed; use generous gel cushion & light touch (2 mm) along the medial–central superior orbital rim.',
    },
    sweep: [
      { t: 0.0, slide: 8, shift: 0, rotate: 0, tilt: 0, rock: 0, note: '1. Start cranially over smooth continuous Frontal bone cortex above eyebrow.' },
      { t: 0.5, slide: 4, shift: 0, rotate: 0, tilt: 0, rock: 0, note: '2. Slide caudally down to the orbital rim noting the cortical break at the supraorbital notch.' },
      { t: 1.0, slide: 0, shift: 0, rotate: 0, tilt: 0, rock: 0, note: '3. Target SON view: Supraorbital & Supratrochlear neurovascular bundles deep to Frontalis.' },
    ],
    needle: { entry: [-0.012, 0.006], tip: [-0.004, 0.010], injRadii: [0.0035, 0.0015] },
  },
  {
    id: 'ion',
    region: 'head_face',
    name: 'Infraorbital nerve block',
    short: 'ION',
    probe: 'hockey',
    depth: 0.028,
    gain: -4,
    press: 2,
    ready: true,
    pose: () => {
      const anchor = new THREE.Vector3(-0.0214, 0.0086, 0.0786);
      const beam = new THREE.Vector3(0.3505, -0.1001, -0.9312).normalize();
      const lat = new THREE.Vector3(0.9359, 0.0, 0.3522).normalize();
      lat.addScaledVector(beam, -lat.dot(beam)).normalize();
      return { anchor, lat, beam };
    },
    caption: 'Transverse anterior maxillary scan ~1 cm below the infraorbital margin locating the focal cortical interruption of the Infraorbital foramen where the Infraorbital nerve and artery emerge deep to Levator labii superioris & Orbicularis oculi.',
    labels: ['infraorbital_n', 'infraorbital_a', 'maxillary_n', 'levator_labii_sup', 'orbicularis_oculi', 'zygomaticus_min', 'maxilla', 'zygomatic_bone'],
    boneLabels: ['Infraorbital foramen'],
    camera: { pos: [-0.14, 0.04, 0.26], target: [-0.02, 0.01, 0.06] },
    positioning: {
      ...calHeadFaceDefault,
      nonNeutral: false,
      postureTitle: 'Neutral Midface / Maxillary Window',
      postureSteps: 'Keep head neutral with light probe contact below the inferior orbital margin in line with the pupil; calibrate ToF Nasion → Mastoid/Tragus.',
    },
    sweep: [
      { t: 0.0, slide: 0, shift: -10, rotate: 0, tilt: 0, rock: 0, note: '1. Begin laterally over thick continuous Zygomatic bone cortex.' },
      { t: 0.5, slide: 0, shift: -5, rotate: 0, tilt: 0, rock: 0, note: '2. Slide medially across the anterior Maxilla watching for the focal foramen break.' },
      { t: 1.0, slide: 0, shift: 0, rotate: 0, tilt: 0, rock: 0, note: '3. Target ION view: hyperechoic Infraorbital nerve & pulsatile Infraorbital a. exiting maxilla.' },
    ],
    needle: { entry: [-0.012, 0.008], tip: [0.001, 0.014], injRadii: [0.004, 0.0018] },
  },
  {
    id: 'mn',
    region: 'head_face',
    name: 'Mental nerve block',
    short: 'MN',
    probe: 'hockey',
    depth: 0.025,
    gain: -4,
    press: 2,
    ready: true,
    pose: () => {
      const anchor = new THREE.Vector3(-0.0091, -0.0552, 0.0790);
      const beam = new THREE.Vector3(0.4185, -0.0498, -0.9068).normalize();
      const lat = new THREE.Vector3(0.9080, 0.0, 0.4191).normalize();
      lat.addScaledVector(beam, -lat.dot(beam)).normalize();
      return { anchor, lat, beam };
    },
    caption: 'Transverse high-frequency scan over the anterior mandibular body at the second premolar level highlighting the Mental foramen break in the bright Mandible cortex and exiting Mental nerve beneath facial mimetic musculature.',
    labels: ['mental_n', 'inf_alveolar_n', 'mandible', 'platysma', 'sublingual_gland', 'orbicularis_oris'],
    boneLabels: ['Mental foramen'],
    camera: { pos: [-0.12, -0.02, 0.26], target: [-0.01, -0.055, 0.06] },
    positioning: {
      ...calHeadFaceDefault,
      nonNeutral: false,
      postureTitle: 'Neutral Lower Face / Mandibular Body View',
      postureSteps: 'Relax jaw and lips; apply generous gel over the lateral chin/mandibular body below the commissure with 2 mm featherweight pressure.',
    },
    sweep: [
      { t: 0.0, slide: 8, shift: 0, rotate: 0, tilt: 0, rock: 0, note: '1. Place hockey probe near the inferior mandibular border.' },
      { t: 0.5, slide: 4, shift: 0, rotate: 0, tilt: 0, rock: 0, note: '2. Slide superiorly mid-way along the mandibular body toward the 2nd premolar root.' },
      { t: 1.0, slide: 0, shift: 0, rotate: 0, tilt: 0, rock: 0, note: '3. Target MN view: cortical cleft housing the emerging Mental nerve.' },
    ],
    needle: { entry: [-0.012, 0.006], tip: [0.000, 0.009], injRadii: [0.0035, 0.0015] },
  },
  {
    id: 'max_ppf',
    region: 'head_face',
    name: 'Maxillary nerve (V2) / PPF block',
    short: 'V2/PPF',
    probe: 'convex',
    depth: 0.068,
    gain: -4,
    press: 4,
    ready: true,
    pose: () => {
      const anchor = new THREE.Vector3(-0.0557, 0.0211, 0.0189);
      const beam = new THREE.Vector3(0.8511, -0.3004, 0.4306).normalize();
      const lat = new THREE.Vector3(-0.4514, 0.0, 0.8923).normalize();
      lat.addScaledVector(beam, -lat.dot(beam)).normalize();
      return { anchor, lat, beam };
    },
    caption: 'Suprazygomatic temporal-fossa view angling anteromedially over the zygomatic arch through Temporalis and Lateral pterygoid deep into the Pterygopalatine fossa (PPF) — framed between posterior Maxilla anteriorly and Sphenoid greater wing posteriorly housing Maxillary a. & V2 nerve.',
    labels: ['maxillary_n', 'maxillary_a', 'lat_pterygoid_sup', 'lat_pterygoid_inf', 'med_pterygoid', 'temporalis', 'deep_temp_fascia', 'temp_fascia_sup', 'maxilla', 'sphenoid_bone', 'zygomatic_bone'],
    boneLabels: ['Maxilla', 'Sphenoid'],
    camera: { pos: [-0.28, 0.08, 0.14], target: [-0.02, 0.01, 0.02] },
    positioning: {
      ...calHeadFaceDefault,
      nonNeutral: true,
      postureTitle: 'Head Turned 30° Contralaterally · Suprazygomatic Temple Window',
      postureSteps: 'Turn patient head 30° away so the frontozygomatic angle & suprazygomatic temporal fossa face the camera squarely before 6-DoF calibration.',
    },
    sweep: [
      { t: 0.0, slide: 0, shift: 0, rotate: 0, tilt: 14, rock: 0, note: '1. Place curved probe immediately above zygomatic arch behind lateral orbital rim.' },
      { t: 0.5, slide: 0, shift: 0, rotate: 0, tilt: 7, rock: 0, note: '2. Tilt beam anteroinferiorly past temporal bone acoustic shadow into the infratemporal corridor.' },
      { t: 1.0, slide: 0, shift: 0, rotate: 0, tilt: 0, rock: 0, note: '3. Target V2/PPF view: pulsatile Maxillary a. & Maxillary nerve inside funnel between Maxilla & Sphenoid.' },
    ],
    needle: { entry: [-0.022, 0.018], tip: [0.018, 0.052], injRadii: [0.008, 0.003] },
  },
  {
    id: 'tmj_atn',
    region: 'head_face',
    name: 'TMJ & auriculotemporal nerve',
    short: 'TMJ/ATN',
    probe: 'linear',
    depth: 0.036,
    gain: -4,
    press: 2,
    ready: true,
    pose: () => {
      const anchor = new THREE.Vector3(-0.0527, 0.0072, 0.0113);
      const beam = new THREE.Vector3(0.9739, 0.0406, -0.2232).normalize();
      const lat = new THREE.Vector3(0.2262, -0.2493, 0.9416).normalize();
      lat.addScaledVector(beam, -lat.dot(beam)).normalize();
      return { anchor, lat, beam };
    },
    caption: 'Preauricular transverse-oblique scan directly anterior to the tragus visualizing the bright mandibular condyle & Temporal glenoid fossa cradling the TMJ articular disc inside the hyperechoic TMJ capsule — beside the Superficial temporal a. & Auriculotemporal nerve.',
    labels: ['auriculotemporal_n', 'sup_temp_a', 'sup_temp_v', 'tmj_capsule', 'tmj_disc', 'mandible', 'temporal_bone', 'parotid_gland', 'facial_n', 'temporalis', 'deep_temp_fascia'],
    boneLabels: ['Mandibular condyle', 'Glenoid fossa'],
    camera: { pos: [-0.26, 0.06, 0.06], target: [-0.03, 0.015, 0.0] },
    positioning: {
      ...calHeadFaceDefault,
      nonNeutral: true,
      postureTitle: 'Head Turned 35° Contralaterally · Preauricular Window',
      postureSteps: 'Turn head away and optionally rest teeth slightly apart (~10 mm opening) to open the TMJ joint space right anterior to the tragus.',
    },
    sweep: [
      { t: 0.0, slide: 0, shift: -10, rotate: 0, tilt: 0, rock: 0, note: '1. Start along zygomatic arch tracking Superficial temporal a. & Auriculotemporal n. anteriorly.' },
      { t: 0.5, slide: 0, shift: -5, rotate: 0, tilt: 0, rock: 0, note: '2. Glide immediately anterior to tragus over rounded Mandibular condyle.' },
      { t: 1.0, slide: 0, shift: 0, rotate: 0, tilt: 0, rock: 0, note: '3. Target TMJ/ATN view: hypoechoic fibrocartilage TMJ disc, hyperechoic Capsule & Auriculotemporal n.' },
    ],
    needle: { entry: [-0.010, 0.006], tip: [0.008, 0.018], injRadii: [0.004, 0.0018] },
  },
  {
    id: 'parotid',
    region: 'head_face',
    name: 'Parotid gland, SMAS & facial n.',
    short: 'PAROTID',
    probe: 'linear',
    depth: 0.038,
    gain: -3,
    press: 3,
    ready: true,
    pose: () => {
      const anchor = new THREE.Vector3(-0.0496, -0.0112, 0.0226);
      const beam = new THREE.Vector3(0.9507, 0.0, -0.3102).normalize();
      const lat = new THREE.Vector3(0.3102, 0.0, 0.9507).normalize();
      lat.addScaledVector(beam, -lat.dot(beam)).normalize();
      return { anchor, lat, beam };
    },
    caption: 'Transverse preauricular/cheek scan framing the finely homogeneous echogenic Parotid gland beneath bright SMAS fascia, overlapping hypoechoic Masseter over Mandibular ramus — identifying intraparotid Facial nerve branches superficial to the Retromandibular vein & ECA.',
    labels: ['parotid_gland', 'facial_n', 'retromandibular_v', 'eca', 'smas_fascia', 'masseteric_fascia', 'masseter_sup', 'masseter_deep', 'mandible', 'med_pterygoid'],
    boneLabels: ['Mandibular ramus'],
    camera: { pos: [-0.28, 0.03, 0.16], target: [-0.035, -0.01, 0.02] },
    positioning: {
      ...calHeadFaceDefault,
      nonNeutral: true,
      postureTitle: 'Head Turned 35° Contralaterally · Cheek Exposed',
      postureSteps: 'Turn chin away to bring the preauricular parotidomasseteric region squarely toward the camera with gentle 3 mm contact.',
    },
    sweep: [
      { t: 0.0, slide: 12, shift: 0, rotate: 0, tilt: 0, rock: 0, note: '1. Begin below zygomatic arch over thick anterior Masseter belly & bright Masseteric fascia.' },
      { t: 0.5, slide: 6, shift: 0, rotate: 0, tilt: 0, rock: 0, note: '2. Slide caudally-posteriorly framing full Parotid gland parenchymal echogenicity over mandibular ramus.' },
      { t: 1.0, slide: 0, shift: 0, rotate: 0, tilt: 0, rock: 0, note: '3. Target PAROTID view: Retromandibular vein ("facial nerve plane marker") & Facial n. beneath SMAS.' },
    ],
    needle: { entry: [-0.018, 0.008], tip: [-0.004, 0.016], injRadii: [0.006, 0.0022] },
  },
  {
    id: 'submand',
    region: 'head_face',
    name: 'Submandibular gland & facial a.',
    short: 'SUBMAND',
    probe: 'linear',
    depth: 0.040,
    gain: -3,
    press: 3,
    ready: true,
    pose: () => {
      const anchor = new THREE.Vector3(-0.0154, -0.0695, 0.0492);
      const beam = new THREE.Vector3(0.3600, 0.8800, -0.3100).normalize();
      const lat = new THREE.Vector3(0.9137, -0.2654, 0.3077).normalize();
      lat.addScaledVector(beam, -lat.dot(beam)).normalize();
      return { anchor, lat, beam };
    },
    caption: 'Submandibular triangle oblique scan tucking beneath the inferior Mandible border looking cranially onto the encapsulated homogeneous Submandibular gland nested beside pulsatile Facial artery/vein, Mylohyoid sling, and Anterior belly of digastric.',
    labels: ['submand_gland', 'facial_a', 'facial_v', 'mylohyoid', 'digastric_ant', 'platysma', 'mandible', 'lingual_n', 'inf_alveolar_n'],
    boneLabels: ['Mandible'],
    camera: { pos: [-0.20, -0.18, 0.24], target: [-0.01, -0.055, 0.04] },
    positioning: {
      ...calHeadFaceDefault,
      nonNeutral: true,
      postureTitle: 'Head Extended & Turned 30° Away · Submandibular Triangle',
      postureSteps: 'Slightly extend chin upward and turn away to open the right submandibular triangle under the mandibular angle before ToF calibration.',
    },
    sweep: [
      { t: 0.0, slide: 0, shift: 12, rotate: 0, tilt: 0, rock: 0, note: '1. Start anteriorly beneath chin identifying Mylohyoid sling & Digastric bellies.' },
      { t: 0.5, slide: 0, shift: 6, rotate: 0, tilt: 0, rock: 0, note: '2. Slide posterolaterally beneath mandibular body into the submandibular triangle.' },
      { t: 1.0, slide: 0, shift: 0, rotate: 0, tilt: 0, rock: 0, note: '3. Target SUBMAND view: bright homogeneous Submandibular gland flanked by Facial a./v. & Mylohyoid.' },
    ],
    needle: { entry: [-0.016, 0.012], tip: [-0.002, 0.020], injRadii: [0.006, 0.0025] },
  },
];

/** Analytical inverse of ProbePose.applyAngles(baseLat, baseBeam) for exact 3D quaternion pose decomposition. */
export function decomposeProbeAngles(
  baseLat: THREE.Vector3,
  baseBeam: THREE.Vector3,
  targetLat: THREE.Vector3,
  targetBeam: THREE.Vector3
): { rotate: number; tilt: number; rock: number } {
  const L0 = baseLat.clone().normalize();
  const D0 = baseBeam.clone().normalize();
  const E0 = new THREE.Vector3().crossVectors(L0, D0).normalize();

  const D = targetBeam.clone().normalize();
  const L = targetLat.clone().addScaledVector(D, -targetLat.dot(D));
  if (L.lengthSq() < 1e-6) {
    L.copy(L0).addScaledVector(D, -L0.dot(D));
  }
  L.normalize();
  const E = new THREE.Vector3().crossVectors(L, D).normalize();

  const sinTilt = THREE.MathUtils.clamp(-E.dot(D0), -0.999, 0.999);
  const tiltRad = Math.asin(sinTilt);
  const rotRad = Math.atan2(E.dot(L0), E.dot(E0));

  const L1 = L0.clone().applyAxisAngle(D0, rotRad);
  const E1 = new THREE.Vector3().crossVectors(L1, D0).normalize();
  const D2 = D0.clone().multiplyScalar(Math.cos(tiltRad)).addScaledVector(E1, Math.sin(tiltRad));
  const rockRad = Math.atan2(-D.dot(L1), D.dot(D2));

  return {
    rotate: THREE.MathUtils.radToDeg(rotRad),
    tilt: THREE.MathUtils.radToDeg(tiltRad),
    rock: THREE.MathUtils.radToDeg(rockRad),
  };
}

/** Barycentrically interpolated outward skin normal at a Raycaster intersection. */
export function smoothSkinNormal(hit: THREE.Intersection, rayDir: THREE.Vector3): THREE.Vector3 {
  const mesh = hit.object as THREE.Mesh;
  const geom = mesh.geometry;
  const pos = geom.attributes.position;
  const norm = geom.attributes.normal;
  let out = new THREE.Vector3();
  if (hit.face && norm && pos) {
    const { a, b, c } = hit.face;
    const va = new THREE.Vector3().fromBufferAttribute(pos, a);
    const vb = new THREE.Vector3().fromBufferAttribute(pos, b);
    const vc = new THREE.Vector3().fromBufferAttribute(pos, c);
    const inv = new THREE.Matrix4().copy(mesh.matrixWorld).invert();
    const lp = hit.point.clone().applyMatrix4(inv);
    const bary = new THREE.Vector3();
    THREE.Triangle.getBarycoord(lp, va, vb, vc, bary);
    const na = new THREE.Vector3().fromBufferAttribute(norm, a);
    const nb = new THREE.Vector3().fromBufferAttribute(norm, b);
    const nc = new THREE.Vector3().fromBufferAttribute(norm, c);
    out.addScaledVector(na, bary.x).addScaledVector(nb, bary.y).addScaledVector(nc, bary.z);
    const nm = new THREE.Matrix3().getNormalMatrix(mesh.matrixWorld);
    out.applyMatrix3(nm).normalize();
  } else if (hit.face) {
    const nm = new THREE.Matrix3().getNormalMatrix(mesh.matrixWorld);
    out.copy(hit.face.normal).applyMatrix3(nm).normalize();
  } else {
    out.copy(rayDir).negate();
  }
  if (out.lengthSq() < 1e-6) out.copy(rayDir).negate();
  if (out.dot(rayDir) > 0) out.negate();
  return out;
}

/** Probe pose: surface-hugging local basis + free sliding, tilting, rocking, and rotating. */
export class ProbePose {
  anchor = new THREE.Vector3();
  lat = new THREE.Vector3(1, 0, 0);
  beam = new THREE.Vector3(0, 0, -1);
  podCenter = new THREE.Vector3(0, 0, 0);
  private sideSign = 1;
  private base = {
    anchor: new THREE.Vector3(),
    surfacePoint: new THREE.Vector3(),
    lat: new THREE.Vector3(1, 0, 0),
    beam: new THREE.Vector3(0, 0, -1),
    hasSurface: false,
  };
  slide = 0; shift = 0; rotate = 0; tilt = 0; rock = 0;   // mm, mm, deg, deg, deg
  press = 10;                                              // mm of subcutaneous compression under the probe

  setPodCenter(center: THREE.Vector3) {
    this.podCenter.copy(center);
  }

  setSideSign(side: 'right' | 'left') {
    this.sideSign = side === 'left' ? -1 : 1;
  }

  /** Resolve the closest skin entry point and outward normal along the current base beam (prevents far-wall misses). */
  resolveAnchorSurface(skin: THREE.Object3D | null): { point: THREE.Vector3; normal: THREE.Vector3 } {
    const usedDir = this.base.beam.clone().normalize();
    if (this.base.hasSurface) {
      let normal = usedDir.clone().negate();
      if (skin) {
        const rc = new THREE.Raycaster(this.base.surfacePoint.clone().addScaledVector(usedDir, -0.08), usedDir, 0, 0.25);
        const hits = rc.intersectObject(skin, true);
        if (hits.length) {
          let best = hits[0];
          let bestD = Math.abs(hits[0].distance - 0.08);
          for (let i = 1; i < hits.length; i++) {
            const d = Math.abs(hits[i].distance - 0.08);
            if (d < bestD) { best = hits[i]; bestD = d; }
          }
          normal = smoothSkinNormal(best, usedDir);
        }
      }
      return { point: this.base.surfacePoint.clone(), normal };
    }
    const p = this.base.anchor.clone();
    if (skin) {
      const rayBack = 0.22;
      const rc = new THREE.Raycaster(p.clone().addScaledVector(usedDir, -rayBack), usedDir, 0, 0.55);
      const hits = rc.intersectObject(skin, true);
      if (hits.length) {
        let best = hits[0];
        let bestDist = Math.abs(hits[0].distance - rayBack);
        for (let i = 1; i < hits.length; i++) {
          const d = Math.abs(hits[i].distance - rayBack);
          if (d < bestDist) { best = hits[i]; bestDist = d; }
        }
        return { point: best.point.clone(), normal: smoothSkinNormal(best, usedDir) };
      }
      const outXZ = new THREE.Vector3(p.x - this.podCenter.x, 0, p.z - this.podCenter.z);
      if (outXZ.lengthSq() > 1e-6) {
        outXZ.normalize();
        const inDir = outXZ.clone().negate();
        const rc2 = new THREE.Raycaster(p.clone().addScaledVector(outXZ, 0.25), inDir, 0, 0.5);
        const hits2 = rc2.intersectObject(skin, true);
        if (hits2.length) {
          return { point: hits2[0].point.clone(), normal: smoothSkinNormal(hits2[0], inDir) };
        }
      }
    }
    return {
      point: p.clone().addScaledVector(usedDir, -0.04),
      normal: usedDir.clone().negate(),
    };
  }

  setBase(anchor: THREE.Vector3, lat: THREE.Vector3, beam: THREE.Vector3, press = 10) {
    this.base.anchor.copy(anchor);
    this.base.beam.copy(beam).normalize();
    this.base.lat.copy(lat).addScaledVector(this.base.beam, -lat.dot(this.base.beam)).normalize();
    this.base.hasSurface = false;
    this.slide = this.shift = this.rotate = this.tilt = this.rock = 0;
    this.press = press;
    this.apply();
  }

  /** Place and orient the probe directly onto any clicked/dragged skin surface point. */
  placeOnSurface(point: THREE.Vector3, outwardNormal: THREE.Vector3, smooth = false) {
    const oldBeam = this.base.beam.clone().normalize();
    let newBeam = outwardNormal.clone().negate().normalize();
    if (smooth && this.base.hasSurface) {
      newBeam = oldBeam.clone().lerp(newBeam, 0.28).normalize();
    }
    const q = new THREE.Quaternion().setFromUnitVectors(oldBeam, newBeam);
    const newLat = this.base.lat.clone().applyQuaternion(q);
    newLat.addScaledVector(newBeam, -newLat.dot(newBeam));
    if (newLat.lengthSq() < 1e-6) {
      newLat.set(1, 0, 0).addScaledVector(newBeam, -newBeam.x);
    }
    newLat.normalize();
    this.base.beam.copy(newBeam);
    this.base.lat.copy(newLat);
    if (smooth && this.base.hasSurface && this.base.surfacePoint.distanceTo(point) < 0.14) {
      this.base.surfacePoint.lerp(point, 0.34);
    } else {
      this.base.surfacePoint.copy(point);
    }
    this.base.anchor.copy(this.base.surfacePoint).addScaledVector(newBeam, 0.04);
    this.base.hasSurface = true;
    this.slide = 0;
    this.shift = 0;
    this.apply();
  }

  /** Snap base lateral axis to the anatomical horizontal plane and set rotation (deg). */
  setAnatomicalAngle(deg: number) {
    const b = this.base.beam.clone().normalize();
    const ref = new THREE.Vector3().crossVectors(b, new THREE.Vector3(0, 1, 0));
    if (ref.lengthSq() < 1e-4) ref.set(1, 0, 0);
    ref.addScaledVector(b, -ref.dot(b)).normalize();
    this.base.lat.copy(ref);
    this.rotate = deg;
    this.apply();
  }

  /** Orient probe on any Anterior/Lateral/Posterior skin surface with consistent medial/lateral indicator direction. */
  setBodySurfacePose(
    point: THREE.Vector3,
    outwardNormal: THREE.Vector3,
    angleDeg: number,
    tiltDeg: number,
    rockDeg: number,
    pressMm?: number,
    _smooth = false
  ) {
    const newBeam = outwardNormal.clone().negate().normalize();
    const horiz = new THREE.Vector3().crossVectors(newBeam, new THREE.Vector3(0, 1, 0));
    if (horiz.lengthSq() < 1e-4) horiz.set(this.sideSign, 0, 0);
    horiz.normalize();
    if ((newBeam.z < -0.15 || newBeam.z > 0.25) && horiz.x * this.sideSign < 0) horiz.negate();
    this.base.beam.copy(newBeam);
    this.base.lat.copy(horiz);
    this.base.surfacePoint.copy(point);
    this.base.anchor.copy(point).addScaledVector(newBeam, 0.04);
    this.base.hasSurface = true;
    this.slide = 0;
    this.shift = 0;
    this.rotate = angleDeg;
    this.tilt = tiltDeg;
    this.rock = rockDeg;
    if (pressMm !== undefined) this.press = pressMm;
    this.apply();
  }

  private applyAngles(baseLat: THREE.Vector3, baseBeam: THREE.Vector3) {
    const L = baseLat.clone().normalize();
    const D = baseBeam.clone().normalize();
    const qRot = new THREE.Quaternion().setFromAxisAngle(D, THREE.MathUtils.degToRad(this.rotate));
    L.applyQuaternion(qRot);
    const E = new THREE.Vector3().crossVectors(L, D).normalize();
    const qTilt = new THREE.Quaternion().setFromAxisAngle(L, THREE.MathUtils.degToRad(this.tilt));   // fan
    D.applyQuaternion(qTilt); E.applyQuaternion(qTilt);
    const qRock = new THREE.Quaternion().setFromAxisAngle(E, THREE.MathUtils.degToRad(this.rock));    // heel-toe
    D.applyQuaternion(qRock); L.applyQuaternion(qRock);
    return {
      lat: L.normalize(),
      depth: D.normalize(),
      elev: new THREE.Vector3().crossVectors(L, D).normalize(),
    };
  }

  apply() {
    const { anchor, surfacePoint, hasSurface, lat, beam } = this.base;
    const baseElev = new THREE.Vector3().crossVectors(lat, beam).normalize();
    const ang = this.applyAngles(lat, beam);
    this.lat.copy(ang.lat);
    this.beam.copy(ang.depth);
    const ref = hasSurface ? surfacePoint : anchor;
    this.anchor.copy(ref).addScaledVector(baseElev, this.slide / 1000).addScaledVector(lat, this.shift / 1000);
  }

  frame(skin: THREE.Object3D | null, ext: { uMin: number; uMax: number; vMin: number; vMax: number }): PlaneFrame {
    const baseElev = new THREE.Vector3().crossVectors(this.base.lat, this.base.beam).normalize();
    let ang = this.applyAngles(this.base.lat, this.base.beam);

    if (this.slide === 0 && this.shift === 0 && this.base.hasSurface) {
      const origin = this.base.surfacePoint.clone().addScaledVector(ang.depth, this.press / 1000);
      this.lat.copy(ang.lat);
      this.beam.copy(ang.depth);
      return { origin, lat: ang.lat, depth: ang.depth, elev: ang.elev, ...ext };
    }

    const refPt = this.base.hasSurface ? this.base.surfacePoint : this.base.anchor;
    const p = refPt.clone().addScaledVector(baseElev, this.slide / 1000).addScaledVector(this.base.lat, this.shift / 1000);
    let hit: THREE.Intersection | null = null;
    let usedDir = this.base.beam.clone().normalize();

    if (skin) {
      const rayBack = 0.22;
      const rc = new THREE.Raycaster(p.clone().addScaledVector(usedDir, -rayBack), usedDir, 0, 0.55);
      const hits = rc.intersectObject(skin, true);
      if (hits.length) {
        // Pick skin surface intersection closest in distance to p (prevents far-wall chest hits on arm/supraclavicular beams)
        let best = hits[0];
        let bestDist = Math.abs(hits[0].distance - rayBack);
        for (let i = 1; i < hits.length; i++) {
          const d = Math.abs(hits[i].distance - rayBack);
          if (d < bestDist) {
            best = hits[i];
            bestDist = d;
          }
        }
        hit = best;
      } else {
        const outXZ = new THREE.Vector3(p.x - this.podCenter.x, 0, p.z - this.podCenter.z);
        if (outXZ.lengthSq() > 1e-6) {
          outXZ.normalize();
          const inDir = outXZ.clone().negate();
          const rc2 = new THREE.Raycaster(p.clone().addScaledVector(outXZ, 0.25), inDir, 0, 0.5);
          const hits2 = rc2.intersectObject(skin, true);
          if (hits2.length) { hit = hits2[0]; usedDir = inDir; }
        }
      }
    }

    let origin: THREE.Vector3;
    if (hit) {
      if (!this.base.hasSurface && this.slide === 0 && this.shift === 0) {
        this.base.surfacePoint.copy(hit.point);
        this.base.hasSurface = true;
      }
      const dist = Math.hypot(this.slide, this.shift);
      if (dist > 15) {
        const nOut = smoothSkinNormal(hit, usedDir);
        const surfBeam = nOut.clone().negate();
        const t = THREE.MathUtils.clamp((dist - 15) / 30, 0, 1);
        const blend = t * t * (3 - 2 * t);
        const adaptedBeam = this.base.beam.clone().lerp(surfBeam, blend).normalize();
        const q = new THREE.Quaternion().setFromUnitVectors(this.base.beam, adaptedBeam);
        const adaptedLat = this.base.lat.clone().applyQuaternion(q);
        adaptedLat.addScaledVector(adaptedBeam, -adaptedLat.dot(adaptedBeam)).normalize();
        ang = this.applyAngles(adaptedLat, adaptedBeam);
      }
      origin = hit.point.clone().addScaledVector(ang.depth, this.press / 1000);
    } else {
      origin = p.clone().addScaledVector(ang.depth, this.base.hasSurface ? this.press / 1000 : -0.035);
    }
    this.lat.copy(ang.lat);
    this.beam.copy(ang.depth);
    return { origin, lat: ang.lat, depth: ang.depth, elev: ang.elev, ...ext };
  }
}

/** Transducer 3D model: convex C5-2, linear L12-5, or compact hockey-stick L15-7. */
export function buildProbe(spec: ProbeSpec): THREE.Group {
  const g = new THREE.Group();
  const shell = new THREE.MeshPhysicalMaterial({ color: '#e9ecef', roughness: 0.32, clearcoat: 0.8, clearcoatRoughness: 0.2 });
  const grip = new THREE.MeshPhysicalMaterial({ color: '#9aa3ad', roughness: 0.55 });
  const lens = new THREE.MeshPhysicalMaterial({ color: '#2b3036', roughness: 0.4, clearcoat: 1 });
  const marker = new THREE.MeshStandardMaterial({ color: '#ff7a1a', emissive: '#ff5a00', emissiveIntensity: 0.6 });
  const ringMat = new THREE.MeshStandardMaterial({
    color: '#ff8a3d', emissive: '#ff6a1a', emissiveIntensity: 0.25, transparent: true, opacity: 0.38, roughness: 0.3,
  });
  const contactMat = new THREE.MeshBasicMaterial({
    color: '#ff8a3d', transparent: true, opacity: 0.5, side: THREE.DoubleSide, depthWrite: false,
  });

  const isCompact = spec.kind === 'linear' && spec.width < 0.04;
  const W = spec.kind === 'convex' ? 0.052 : isCompact ? 0.032 : 0.044;
  const T = spec.kind === 'convex' ? 0.020 : isCompact ? 0.011 : 0.014;
  if (spec.kind === 'convex') {
    const r = spec.radius;
    const geo = new THREE.CylinderGeometry(r, r, T * 0.92, 64, 1, false, -spec.thetaMax * 0.85, spec.thetaMax * 1.7);
    geo.rotateX(Math.PI / 2);
    const m = new THREE.Mesh(geo, lens);
    m.position.set(0, r - 0.0005, 0);
    m.rotation.z = Math.PI;
    g.add(m);
  } else {
    const m = new THREE.Mesh(new RoundedBoxGeometry(W * 0.9, 0.004, T * 0.9, 3, 0.0015), lens);
    m.position.y = 0.002; g.add(m);
  }
  const head = new THREE.Mesh(new RoundedBoxGeometry(W, isCompact ? 0.020 : 0.026, T, 6, 0.005), shell);
  head.position.y = isCompact ? 0.013 : 0.017; g.add(head);
  const neck = new THREE.Mesh(new RoundedBoxGeometry(W * 0.62, isCompact ? 0.022 : 0.03, T * 0.92, 6, 0.006), shell);
  neck.position.y = isCompact ? 0.032 : 0.042; g.add(neck);
  const handle = new THREE.Mesh(new RoundedBoxGeometry(W * 0.54, isCompact ? 0.048 : 0.06, T * 0.95, 6, 0.007), grip);
  handle.position.y = isCompact ? 0.064 : 0.084; g.add(handle);
  const tail = new THREE.Mesh(new THREE.CylinderGeometry(0.004, 0.0055, 0.018, 24), shell);
  tail.position.y = isCompact ? 0.095 : 0.122; g.add(tail);
  const c0 = isCompact ? 0.10 : 0.13;
  const cable = new THREE.Mesh(new THREE.TubeGeometry(new THREE.CatmullRomCurve3([
    new THREE.Vector3(0, c0, 0), new THREE.Vector3(0, c0 + 0.04, 0.01), new THREE.Vector3(0.02, c0 + 0.09, 0.04), new THREE.Vector3(0.05, c0 + 0.13, 0.10),
  ]), 36, 0.0025, 12, false), grip);
  g.add(cable);
  const dot = new THREE.Mesh(new THREE.SphereGeometry(isCompact ? 0.0020 : 0.0024, 16, 12), marker);
  dot.position.set(-W / 2 - 0.0006, isCompact ? 0.015 : 0.02, 0); g.add(dot);

  const ring = new THREE.Mesh(new THREE.TorusGeometry(isCompact ? 0.012 : 0.016, 0.0013, 12, 36), ringMat);
  ring.name = 'probeRing';
  ring.rotation.x = Math.PI / 2;
  ring.scale.set(1.15, 0.65, 1);
  ring.position.y = isCompact ? 0.024 : 0.032;
  g.add(ring);

  const cRing = new THREE.Mesh(new THREE.RingGeometry(isCompact ? 0.015 : 0.020, isCompact ? 0.0175 : 0.0225, 36), contactMat);
  cRing.name = 'contactRing';
  cRing.rotation.x = -Math.PI / 2;
  cRing.scale.set(spec.kind === 'convex' ? 1.18 : 1.0, spec.kind === 'convex' ? 0.52 : 0.40, 1);
  cRing.position.y = 0.0005;
  g.add(cRing);

  g.traverse((o) => {
    if ((o as THREE.Mesh).isMesh && o.name !== 'probeRing' && o.name !== 'contactRing') {
      o.castShadow = true;
    }
  });
  return g;
}

/** Place probe group so its face sits on the skin contact with axes (lat, -beam, elev). */
export function placeProbe(g: THREE.Group, f: PlaneFrame) {
  const y = f.depth.clone().negate();
  const m = new THREE.Matrix4().makeBasis(f.lat, y, f.elev).setPosition(f.origin);
  g.matrix.copy(m);
  g.matrixAutoUpdate = false;
  g.matrixWorldNeedsUpdate = true;
}
