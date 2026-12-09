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

export const PRESETS: Preset[] = [
  /* ============================== POD 1: NECK, BRACHIAL PLEXUS & SHOULDER ============================== */
  {
    id: 'isb',
    region: 'neck_bp',
    name: 'Interscalene brachial plexus',
    short: 'ISB',
    probe: 'linear',
    depth: 0.038,
    gain: -4,
    press: 5,
    ready: true,
    pose: () => {
      const anchor = new THREE.Vector3(0.045, 0.052, -0.004);
      const beam = new THREE.Vector3(0.34, -0.20, -0.919).normalize();
      const lat = new THREE.Vector3(0.73, -0.57, 0.375);
      lat.addScaledVector(beam, -lat.dot(beam)).normalize();
      return { anchor, lat, beam };
    },
    caption: 'Transverse-oblique C6 interscalene & cervical view. Medially (Step 1): sternocleidomastoid overlies compressible oval IJV (with deep cervical LN), round common carotid artery, homogeneous thyroid gland, strap muscles, and trachea. Posterolaterally (Target): stacked round hypoechoic C5–C7 roots ("traffic-light" sign) lie between anterior & middle scalene deep to prevertebral fascia.',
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
      { t: 0.0, slide: 10, shift: 29, rotate: -38, tilt: 0, rock: 0, note: '1. Start anteromedially at C6 level framing Trachea, Thyroid gland, Carotid artery, oval IJV & Cervical LN beneath SCM.' },
      { t: 0.5, slide: 5, shift: 14, rotate: -19, tilt: 0, rock: 0, note: '2. Slide posterolaterally across SCM, IJV & Carotid sheath over Anterior scalene (Phrenic n.).' },
      { t: 1.0, slide: 0, shift: 0, rotate: 0, tilt: 0, rock: 0, note: '3. Target ISB view: stacked round hypoechoic C5–C7 roots ("traffic-light" sign) between Anterior & Middle scalene.' },
    ],
    needle: { entry: [-0.015, 0.008], tip: [0.000, 0.020], injRadii: [0.006, 0.003] },
  },
  {
    id: 'stb',
    region: 'neck_bp',
    name: 'Superior trunk block',
    short: 'STB',
    probe: 'linear',
    depth: 0.038,
    gain: -4,
    press: 6,
    ready: true,
    pose: () => {
      const anchor = new THREE.Vector3(0.018, 0.026, -0.008);
      const beam = new THREE.Vector3(0.72, -0.14, -0.68).normalize();
      const lat = new THREE.Vector3(0.66, 0.05, 0.75);
      lat.addScaledVector(beam, -lat.dot(beam)).normalize();
      return { anchor, lat, beam };
    },
    caption: 'Transverse-oblique view slightly caudal to the interscalene groove where C5 and C6 coalesce into the Superior Trunk deep to omohyoid and prevertebral fascia, proximal to suprascapular nerve takeoff while phrenic nerve separates medially.',
    labels: ['bp_sup_trunk', 'bp_mid_trunk', 'bp_inf_trunk', 'suprascap_n', 'scalenus_ant', 'scalenus_med', 'omohyoid', 'scm', 'prevert_fascia', 'trans_cerv_a', 'ln_jug_inf'],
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
    gain: -4,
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
    depth: 0.045,
    gain: -5,
    press: 6,
    ready: true,
    pose: () => {
      const anchor = new THREE.Vector3(-0.088, -0.110, -0.012);
      const beam = new THREE.Vector3(0.50, 0.00, -0.86).normalize();
      const lat = new THREE.Vector3(0.85, 0.00, 0.52);
      lat.addScaledVector(beam, -lat.dot(beam)).normalize();
      return { anchor, lat, beam };
    },
    caption: 'Short-axis proximal arm / axillary crease view framing the axillary-brachial artery surrounded by median, ulnar, and radial nerves superficial to latissimus dorsi / teres major, while musculocutaneous nerve courses between biceps short head and coracobrachialis.',
    labels: ['brachial_a', 'axillary_v', 'brachial_v', 'median_n', 'ulnar_n', 'radial_n', 'mcn', 'coracobrach', 'biceps_sh', 'biceps_lh', 'lat_dorsi', 'ln_ax_cent', 'humerus'],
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
    needle: { entry: [-0.018, 0.014], tip: [-0.002, 0.028], injRadii: [0.008, 0.003] },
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
    depth: 0.050,
    gain: -6,
    press: 10,
    ready: true,
    pose: () => {
      const anchor = new THREE.Vector3(-0.024, -0.022, -0.052);
      const beam = new THREE.Vector3(-0.04, -0.88, 0.47).normalize();
      const lat = new THREE.Vector3(0.97, 0.10, 0.22);
      lat.addScaledVector(beam, -lat.dot(beam)).normalize();
      return { anchor, lat, beam };
    },
    caption: 'Superior coronal-oblique shoulder view inside the supraspinous fossa just anterior to the scapular spine. Trapezius and supraspinatus overlie the bright concave scapular floor where the suprascapular nerve and vessels travel beneath the superior transverse scapular ligament.',
    labels: ['suprascap_n', 'suprascap_a', 'stsl', 'supraspinatus', 'trapezius_asc', 'trapezius_trans', 'trapezius_desc', 'scapula'],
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
    needle: { entry: [-0.018, 0.022], tip: [0.002, 0.045], injRadii: [0.007, 0.003] },
  },

  /* ============================== POD 2: HIP & PELVIS (CORE SUPINE/ANTERIOR BLOCKS) ============================== */
  {
    id: 'peng',
    region: 'hip',
    name: 'PENG block',
    short: 'PENG',
    probe: 'convex',
    depth: 0.065,
    gain: -4,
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
    gain: -3,
    press: 8,
    ready: true,
    pose: () => ({
      anchor: new THREE.Vector3(-0.006, -0.008, 0.025),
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
      anchor: new THREE.Vector3(0.022, -0.020, 0.028),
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
