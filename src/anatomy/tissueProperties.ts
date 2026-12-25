/**
 * Acoustic + illustration tissue property model and immutable tissue table builder (v4.0).
 *
 * Values are literature-informed (impedance in MRayl, attenuation in dB/(cm·MHz),
 * speed of sound in m/s) and calibrated against clinical sonograms.
 *
 * R01 safety invariant:
 * - `buildTissueTable(structs)` always returns a fresh, independent `Float32Array`.
 * - `buildImmutableTissueTable(structs)` returns a frozen descriptor with an FNV-1a
 *   64-bit integrity hash, private snapshot backing, and `cloneData()` / `verifyIntegrity()`.
 * - Consumers like `USSim` must NEVER hand a caller's buffer directly to `THREE.DataTexture`;
 *   they must copy into an internal working buffer and zero tail slots before upload.
 */

import type { SonoPrimitiveType, VesselKind } from '../core/contracts';

export const MODEL = {
  FAT: 0, MUSCLE: 1, FIBROUS: 2, NERVE: 3, BLOOD: 4, BONE: 5, HYALINE: 6, FIBROCART: 7, FLUID: 8, NODE: 9,
  LUNG: 10, AIRWAY: 11, GLAND: 12, ROOT: 13, FASCIA: 14,
  LIVER: 15, SPLEEN: 16, KIDNEY: 17, PANCREAS: 18, FLUID_VISCUS: 19, BOWEL_GAS: 20, MYOCARDIUM: 21, BRAIN: 22,
} as const;

export const TISSUE_TABLE_W = 4096;
export const TISSUE_TABLE_ROWS = 5;
export const TISSUE_TABLE_FLOATS = TISSUE_TABLE_W * TISSUE_TABLE_ROWS * 4;

// Kept in sync with src/core/contracts.ts so pure Node --experimental-strip-types tests need zero hooks.
const PRIMITIVE_CODE_LUT: Record<SonoPrimitiveType, number> = {
  volumetric_solid: 0,
  acoustic_sheet: 1,
  analytic_tube: 2,
  layered_organ: 3,
};

const VESSEL_KIND_CODE_LUT: Record<VesselKind, number> = {
  none: 0,
  artery: 1,
  vein: 2,
};

export interface Tissue {
  echo: number;      // mean diffuse backscatter amplitude (relative)
  model: number;     // texture / microstructure model (MODEL.*)
  cell: number;      // microstructure cell size (mm): fascicle, fat lobule, fibril bundle
  elong: number;     // elongation of cells along the fibre direction
  atten: number;     // dB / cm / MHz
  z: number;         // acoustic impedance (MRayl)
  bgain: number;     // boundary (specular) gain multiplier
  diffuse: number;   // fraction of specular echo that survives at oblique incidence (surface roughness)
  color: [number, number, number];  // ANATOMY illustration colour (sRGB 0..1)
  spec: number;      // specular exponent for |cos(incidence)|
  priority: number;  // label priority (higher = labelled first)
  soundSpeed?: number; // m/s (optional per-tissue longitudinal wave speed)
}

const hex = (h: string): [number, number, number] => {
  const n = parseInt(h.slice(1), 16);
  return [((n >> 16) & 255) / 255, ((n >> 8) & 255) / 255, (n & 255) / 255];
};

export const MODEL_SOUND_SPEED_M_S: Record<number, number> = {
  [MODEL.FAT]: 1450,
  [MODEL.MUSCLE]: 1580,
  [MODEL.FIBROUS]: 1630,
  [MODEL.NERVE]: 1560,
  [MODEL.BLOOD]: 1575,
  [MODEL.BONE]: 3200,
  [MODEL.HYALINE]: 1660,
  [MODEL.FIBROCART]: 1640,
  [MODEL.FLUID]: 1480,
  [MODEL.NODE]: 1550,
  [MODEL.LUNG]: 650,
  [MODEL.AIRWAY]: 343,
  [MODEL.GLAND]: 1560,
  [MODEL.ROOT]: 1555,
  [MODEL.FASCIA]: 1620,
  [MODEL.LIVER]: 1570,
  [MODEL.SPLEEN]: 1566,
  [MODEL.KIDNEY]: 1560,
  [MODEL.PANCREAS]: 1562,
  [MODEL.FLUID_VISCUS]: 1540,
  [MODEL.BOWEL_GAS]: 420,
  [MODEL.MYOCARDIUM]: 1576,
  [MODEL.BRAIN]: 1550,
};

export function soundSpeedForTissue(t: Tissue): number {
  return t.soundSpeed ?? MODEL_SOUND_SPEED_M_S[t.model] ?? 1540;
}

export const BACKGROUND: Tissue = {
  // loose areolar + subcutis fat matrix; subcutis retinacula and deep inter-fascial septa added spatially
  echo: 0.041, model: MODEL.FAT, cell: 2.4, elong: 1.6, atten: 0.62, z: 1.42, bgain: 0.72, diffuse: 0.04,
  color: hex('#f2dfa6'), spec: 3.2, priority: 0, soundSpeed: 1450,
};

export const BY_CATEGORY: Record<string, Tissue> = {
  muscle:       { echo: 0.026, model: MODEL.MUSCLE, cell: 1.35, elong: 5.5, atten: 0.76, z: 1.68, bgain: 0.85, diffuse: 0.04, color: hex('#b8473f'), spec: 3.4, priority: 3, soundSpeed: 1580 },
  bone:         { echo: 0.15, model: MODEL.BONE, cell: 1.5, elong: 1, atten: 22.0, z: 7.8, bgain: 1.75, diffuse: 0.05, color: hex('#efe5cf'), spec: 1.8, priority: 5, soundSpeed: 3200 },
  cartilage:    { echo: 0.026, model: MODEL.HYALINE, cell: 1, elong: 1, atten: 0.85, z: 1.74, bgain: 1.25, diffuse: 0.14, color: hex('#a9d2e6'), spec: 2.0, priority: 2, soundSpeed: 1660 },
  labrum:       { echo: 0.24, model: MODEL.FIBROCART, cell: 0.5, elong: 2, atten: 1.1, z: 1.84, bgain: 1.35, diffuse: 0.20, color: hex('#d3e6ee'), spec: 2.0, priority: 6, soundSpeed: 1640 },
  capsule:      { echo: 0.24, model: MODEL.FIBROUS, cell: 0.45, elong: 8, atten: 1.25, z: 1.88, bgain: 1.35, diffuse: 0.07, color: hex('#e2dccd'), spec: 2.8, priority: 5, soundSpeed: 1630 },
  ligament:     { echo: 0.24, model: MODEL.FIBROUS, cell: 0.42, elong: 9, atten: 1.25, z: 1.88, bgain: 1.35, diffuse: 0.07, color: hex('#ddd5c2'), spec: 2.8, priority: 3, soundSpeed: 1630 },
  fascia:       { echo: 0.21, model: MODEL.FASCIA, cell: 0.42, elong: 6, atten: 0.95, z: 1.86, bgain: 1.35, diffuse: 0.06, color: hex('#e9eef3'), spec: 3.0, priority: 3, soundSpeed: 1620 },
  pleura:       { echo: 0.26, model: MODEL.FIBROUS, cell: 0.36, elong: 10, atten: 1.00, z: 1.90, bgain: 1.65, diffuse: 0.12, color: hex('#9ee6ff'), spec: 1.8, priority: 8, soundSpeed: 1620 },
  lung:         { echo: 0.004, model: MODEL.LUNG, cell: 1.5, elong: 1, atten: 0.70, z: 0.025, bgain: 1.50, diffuse: 0.06, color: hex('#d996ad'), spec: 1.6, priority: 6, soundSpeed: 650 },
  airway:       { echo: 0.004, model: MODEL.AIRWAY, cell: 1.4, elong: 1, atten: 4.0, z: 0.030, bgain: 1.50, diffuse: 0.08, color: hex('#9bc7e6'), spec: 1.6, priority: 6, soundSpeed: 343 },
  gland:        { echo: 0.076, model: MODEL.GLAND, cell: 0.35, elong: 1.1, atten: 0.65, z: 1.66, bgain: 0.95, diffuse: 0.06, color: hex('#d67a72'), spec: 2.8, priority: 6, soundSpeed: 1560 },
  bursa:        { echo: 0.0012, model: MODEL.FLUID, cell: 1, elong: 1, atten: 0.05, z: 1.48, bgain: 1.05, diffuse: 0.08, color: hex('#8fd0ea'), spec: 2.4, priority: 2, soundSpeed: 1480 },
  artery:       { echo: 0.0003, model: MODEL.BLOOD, cell: 1, elong: 1, atten: 0.05, z: 1.58, bgain: 1.35, diffuse: 0.015, color: hex('#c62f2b'), spec: 4.2, priority: 6, soundSpeed: 1575 },
  vein:         { echo: 0.0003, model: MODEL.BLOOD, cell: 1, elong: 1, atten: 0.05, z: 1.55, bgain: 1.05, diffuse: 0.015, color: hex('#3557a8'), spec: 4.2, priority: 6, soundSpeed: 1575 },
  nerve:        { echo: 0.176, model: MODEL.NERVE, cell: 0.50, elong: 14, atten: 0.85, z: 1.68, bgain: 1.15, diffuse: 0.14, color: hex('#f2cd38'), spec: 2.4, priority: 7, soundSpeed: 1560 },
  articular_nerve: { echo: 0.135, model: MODEL.NERVE, cell: 0.44, elong: 14, atten: 0.80, z: 1.65, bgain: 0.85, diffuse: 0.10, color: hex('#2fd08a'), spec: 2.4, priority: 8, soundSpeed: 1555 },
  node:         { echo: 0.022, model: MODEL.NODE, cell: 1.2, elong: 1, atten: 0.65, z: 1.61, bgain: 0.95, diffuse: 0.06, color: hex('#c9a4c4'), spec: 2.8, priority: 4, soundSpeed: 1550 },
  skin:         { echo: 0.15, model: MODEL.FIBROUS, cell: 0.4, elong: 3, atten: 0.9, z: 1.62, bgain: 1.1, diffuse: 0.20, color: hex('#e8c4ad'), spec: 1.6, priority: 0, soundSpeed: 1590 },
  fat:          { echo: 0.041, model: MODEL.FAT, cell: 2.4, elong: 1.6, atten: 0.62, z: 1.42, bgain: 0.72, diffuse: 0.04, color: hex('#f2dfa6'), spec: 3.2, priority: 1, soundSpeed: 1450 },
  viscus:       { echo: 0.098, model: MODEL.LIVER, cell: 0.42, elong: 1.15, atten: 0.54, z: 1.65, bgain: 1.24, diffuse: 0.08, color: hex('#8f3f39'), spec: 2.8, priority: 7, soundSpeed: 1570 },
  bowel:        { echo: 0.140, model: MODEL.BOWEL_GAS, cell: 0.85, elong: 2.1, atten: 1.20, z: 0.10, bgain: 1.68, diffuse: 0.14, color: hex('#c98e7c'), spec: 1.8, priority: 7, soundSpeed: 420 },
  heart:        { echo: 0.048, model: MODEL.MYOCARDIUM, cell: 0.92, elong: 4.6, atten: 0.68, z: 1.68, bgain: 1.28, diffuse: 0.06, color: hex('#8f292c'), spec: 3.2, priority: 8, soundSpeed: 1576 },
  blood:        { echo: 0.0005, model: MODEL.BLOOD, cell: 1.0, elong: 1.0, atten: 0.05, z: 1.58, bgain: 1.32, diffuse: 0.02, color: hex('#9e2932'), spec: 4.0, priority: 8, soundSpeed: 1575 },
  brain:        { echo: 0.058, model: MODEL.BRAIN, cell: 0.72, elong: 1.4, atten: 0.58, z: 1.58, bgain: 1.06, diffuse: 0.09, color: hex('#dfb0a8'), spec: 2.2, priority: 7, soundSpeed: 1550 },
  eye:          { echo: 0.0005, model: MODEL.FLUID_VISCUS, cell: 1.0, elong: 1.0, atten: 0.04, z: 1.51, bgain: 1.42, diffuse: 0.05, color: hex('#cce8f4'), spec: 3.4, priority: 8, soundSpeed: 1532 },
  meninges:     { echo: 0.25, model: MODEL.FASCIA, cell: 0.36, elong: 9.0, atten: 0.96, z: 1.89, bgain: 1.64, diffuse: 0.08, color: hex('#d9e8f2'), spec: 3.0, priority: 8, soundSpeed: 1620 },
  fluid_viscus: { echo: 0.0007, model: MODEL.FLUID_VISCUS, cell: 1.0, elong: 1.0, atten: 0.03, z: 1.50, bgain: 1.40, diffuse: 0.05, color: hex('#73c6ea'), spec: 3.2, priority: 8, soundSpeed: 1540 },
};

// Per-structure overrides (true anatomical fascicle sizes & clinical acoustic hierarchy)
export const BY_ID: Record<string, Partial<Tissue>> = {
  // Hip & Pelvis
  it_tract: { echo: 0.26, bgain: 1.48 },
  fascia_lata: { echo: 0.23, bgain: 1.42, z: 1.86 },
  fascia_iliaca: { echo: 0.24, bgain: 1.44, z: 1.88 },
  transversalis: { echo: 0.19, model: MODEL.FASCIA, bgain: 1.30, z: 1.84, priority: 7 },
  endopelvic_fascia: { echo: 0.17, model: MODEL.FASCIA, bgain: 1.25, z: 1.80, priority: 6 },
  peritoneum_pelvic: { echo: 0.18, model: MODEL.FASCIA, bgain: 1.28, z: 1.82, priority: 7 },
  piriformis_fascia: { echo: 0.22, model: MODEL.FASCIA, bgain: 1.38, z: 1.84, priority: 6 },
  inguinal_lig: { echo: 0.185, bgain: 1.18, cell: 0.38 },
  psoas_tendon: { echo: 0.32, cell: 0.32, elong: 12, bgain: 1.75, z: 1.98, diffuse: 0.18, color: hex('#f6f1e4'), priority: 7 },
  fn: { echo: 0.175, cell: 0.56, elong: 14, priority: 9 },
  sciatic: { echo: 0.180, cell: 0.60, elong: 14, priority: 9 },
  fa: { priority: 8 }, fv: { priority: 8 }, dcia: { priority: 7 },
  psoas: { priority: 4 }, iliacus: { priority: 4 }, pectineus: { priority: 4 },
  sartorius: { priority: 4 }, rectus_fem: { priority: 4 },
  int_oblique: { priority: 4 }, ext_oblique: { priority: 4 }, qf: { priority: 4 }, obt_ext: { priority: 4 },
  piriformis: { priority: 5 }, glut_med: { priority: 4 }, glut_min: { priority: 4 }, isflig: { priority: 5 },
  glut_max: { cell: 1.4, priority: 4 },
  ln_sl: { echo: 0.024 }, ln_sm: { echo: 0.024 }, ln_inf: { echo: 0.024 },
  // Neck, Brachial Plexus & Shoulder
  parietal_pleura: { echo: 0.26, bgain: 1.65, priority: 9 },
  parietal_pleura_l: { echo: 0.26, model: MODEL.FIBROUS, cell: 0.36, elong: 10, atten: 1.00, z: 1.90, bgain: 1.65, diffuse: 0.12, color: hex('#9ee6ff'), spec: 1.8, priority: 9, soundSpeed: 1620 },
  pleura_l: { echo: 0.26, model: MODEL.FIBROUS, cell: 0.36, elong: 10, atten: 1.00, z: 1.90, bgain: 1.65, diffuse: 0.12, color: hex('#9ee6ff'), spec: 1.8, priority: 9, soundSpeed: 1620 },
  prevert_fascia: { echo: 0.21, bgain: 1.40, z: 1.82, priority: 6 },
  inv_cerv_fascia: { echo: 0.18, bgain: 1.30, z: 1.78, priority: 5 },
  pretracheal_fascia: { model: MODEL.FASCIA, echo: 0.19, bgain: 1.35, z: 1.80, priority: 6 },
  clavipect_fascia: { echo: 0.22, bgain: 1.38, z: 1.84, priority: 6 },
  carotid_sheath: { echo: 0.18, model: MODEL.FASCIA, bgain: 1.28, z: 1.80, priority: 7 },
  interscalene_sheath: { echo: 0.16, model: MODEL.FASCIA, bgain: 1.20, z: 1.78, priority: 6 },
  axillary_nv_sheath: { echo: 0.17, model: MODEL.FASCIA, bgain: 1.24, z: 1.78, priority: 6 },
  bp_c5: { model: MODEL.ROOT, echo: 0.017, cell: 0.85, elong: 14, bgain: 0.95, z: 1.60, diffuse: 0.07, priority: 10 },
  bp_c6: { model: MODEL.ROOT, echo: 0.017, cell: 0.85, elong: 14, bgain: 0.95, z: 1.60, diffuse: 0.07, priority: 10 },
  bp_c7: { model: MODEL.ROOT, echo: 0.017, cell: 0.85, elong: 14, bgain: 0.95, z: 1.60, diffuse: 0.07, priority: 10 },
  // Transitional brachial plexus trunks: oligofascicular (larger dark fascicle cores + intermediate stroma)
  bp_sup_trunk: { model: MODEL.NERVE, echo: 0.118, cell: 0.66, elong: 14, bgain: 0.96, z: 1.63, diffuse: 0.09, priority: 10 },
  bp_mid_trunk: { model: MODEL.NERVE, echo: 0.118, cell: 0.66, elong: 14, bgain: 0.96, z: 1.63, diffuse: 0.09, priority: 9 },
  bp_inf_trunk: { model: MODEL.NERVE, echo: 0.118, cell: 0.66, elong: 14, bgain: 0.96, z: 1.63, diffuse: 0.09, priority: 9 },
  // Transitional divisions: bridging oligofascicular trunks to polyfascicular cords
  bp_ant_div_sup: { model: MODEL.NERVE, echo: 0.142, cell: 0.58, elong: 14, bgain: 0.98, z: 1.65, diffuse: 0.09, priority: 8 },
  bp_ant_div_mid: { model: MODEL.NERVE, echo: 0.142, cell: 0.58, elong: 14, bgain: 0.98, z: 1.65, diffuse: 0.09, priority: 8 },
  bp_ant_div_inf: { model: MODEL.NERVE, echo: 0.142, cell: 0.58, elong: 14, bgain: 0.98, z: 1.65, diffuse: 0.09, priority: 8 },
  bp_post_div_sup: { model: MODEL.NERVE, echo: 0.142, cell: 0.58, elong: 14, bgain: 0.98, z: 1.65, diffuse: 0.09, priority: 8 },
  bp_post_div_mid: { model: MODEL.NERVE, echo: 0.142, cell: 0.58, elong: 14, bgain: 0.98, z: 1.65, diffuse: 0.09, priority: 8 },
  bp_post_div_inf: { model: MODEL.NERVE, echo: 0.142, cell: 0.58, elong: 14, bgain: 0.98, z: 1.65, diffuse: 0.09, priority: 8 },
  // Polyfascicular peripheral cords & terminal nerves
  bp_lat_cord: { echo: 0.170, cell: 0.52, elong: 14, priority: 10 },
  bp_post_cord: { echo: 0.170, cell: 0.52, elong: 14, priority: 10 },
  bp_med_cord: { echo: 0.170, cell: 0.52, elong: 14, priority: 10 },
  phrenic_n: { model: MODEL.ROOT, echo: 0.017, cell: 0.80, elong: 14, bgain: 0.95, z: 1.60, diffuse: 0.07, priority: 9 },
  scp_n: { echo: 0.142, cell: 0.42, elong: 14, bgain: 0.90, priority: 9 },
  vagus_n: { echo: 0.148, cell: 0.48, elong: 14, bgain: 1.10, priority: 7 },
  suprascap_n: { echo: 0.165, cell: 0.48, elong: 14, priority: 10 },
  median_n: { echo: 0.175, cell: 0.52, elong: 14, priority: 9 },
  ulnar_n: { echo: 0.175, cell: 0.50, elong: 14, priority: 9 },
  radial_n: { echo: 0.175, cell: 0.52, elong: 14, priority: 9 },
  mcn: { echo: 0.175, cell: 0.50, elong: 14, priority: 10 },
  axillary_n: { echo: 0.170, cell: 0.48, elong: 14, priority: 9 },
  subclavian_a: { priority: 9 },
  axillary_a: { priority: 9 },
  axillary_v: { priority: 8 },
  cca: { priority: 9 },
  ijv: { priority: 9 },
  ejv: { priority: 7 },
  suprascap_a: { priority: 8 },
  scalenus_ant: { priority: 7 },
  scalenus_med: { priority: 7 },
  scm: { priority: 7 },
  stellate_ganglion: { model: MODEL.NERVE, echo: 0.148, cell: 0.42, elong: 14, bgain: 0.92, priority: 8 },
  omohyoid: { priority: 6 },
  sternothyroid: { priority: 6 },
  sternohyoid: { priority: 6 },
  thyrohyoid: { priority: 6 },
  longus_colli: { priority: 6 },
  pec_maj_clav: { priority: 5 },
  pec_minor: { priority: 5 },
  subclavius: { priority: 5 },
  coracobrach: { priority: 5 },
  biceps_sh: { priority: 5 },
  trapezius_desc: { priority: 5 },
  supraspinatus: { priority: 6 },
  rib1: { priority: 8 },
  rib2: { priority: 7 },
  clavicle: { priority: 7 },
  c6: { priority: 8 },
  thyroid_gland: { echo: 0.088, bgain: 1.30, priority: 8 },
  trachea: { priority: 7 },
  ln_ijv: { priority: 7 },
  ln_jug_inf: { priority: 6 },
  ln_jug_sup: { priority: 6 },
  lung_sup: { priority: 7 },
  lung_l_sup: { model: MODEL.LUNG, echo: 0.004, atten: 0.70, z: 0.025, bgain: 1.50, color: hex('#d996ad'), priority: 7, soundSpeed: 650 },
  // Thorax & Abdomen
  lung_inf: { priority: 7 },
  lung_l_inf: { model: MODEL.LUNG, echo: 0.004, atten: 0.70, z: 0.025, bgain: 1.50, color: hex('#d996ad'), priority: 7, soundSpeed: 650 },
  diaphragm: { echo: 0.145, model: MODEL.MUSCLE, cell: 0.90, elong: 7.5, atten: 0.88, z: 1.78, bgain: 1.55, diffuse: 0.08, color: hex('#b5463e'), spec: 3.2, priority: 8, soundSpeed: 1595 },
  // Cardiac & Pericardium
  myocardium: { echo: 0.048, model: MODEL.MYOCARDIUM, cell: 0.92, elong: 4.8, atten: 0.68, z: 1.68, bgain: 1.32, diffuse: 0.06, color: hex('#8f292c'), spec: 3.2, priority: 8, soundSpeed: 1576 },
  heart_ra: { echo: 0.0004, model: MODEL.BLOOD, cell: 1.0, elong: 1.0, atten: 0.04, z: 1.56, bgain: 1.12, diffuse: 0.02, color: hex('#375296'), spec: 4.0, priority: 9, soundSpeed: 1575 },
  heart_rv: { echo: 0.0004, model: MODEL.BLOOD, cell: 1.0, elong: 1.0, atten: 0.04, z: 1.56, bgain: 1.14, diffuse: 0.02, color: hex('#375296'), spec: 4.0, priority: 9, soundSpeed: 1575 },
  heart_la: { echo: 0.0004, model: MODEL.BLOOD, cell: 1.0, elong: 1.0, atten: 0.04, z: 1.58, bgain: 1.26, diffuse: 0.02, color: hex('#a6282a'), spec: 4.0, priority: 9, soundSpeed: 1575 },
  heart_lv: { echo: 0.0004, model: MODEL.BLOOD, cell: 1.0, elong: 1.0, atten: 0.04, z: 1.58, bgain: 1.28, diffuse: 0.02, color: hex('#a6282a'), spec: 4.0, priority: 9, soundSpeed: 1575 },
  pericardium: { echo: 0.27, model: MODEL.FASCIA, cell: 0.36, elong: 10.0, atten: 1.00, z: 1.90, bgain: 1.68, diffuse: 0.08, color: hex('#d8eef8'), spec: 3.0, priority: 9, soundSpeed: 1620 },
  // Hepatobiliary, Splenic & Pancreatic Viscera
  liver: { echo: 0.112, model: MODEL.LIVER, cell: 0.42, elong: 1.15, atten: 0.52, z: 1.66, bgain: 1.28, diffuse: 0.08, color: hex('#8f3f39'), spec: 2.8, priority: 8, soundSpeed: 1570 },
  hepatic_portal_v: { echo: 0.0004, model: MODEL.BLOOD, cell: 1.0, elong: 1.0, atten: 0.05, z: 1.57, bgain: 1.52, diffuse: 0.03, color: hex('#4e4d9e'), spec: 4.0, priority: 8, soundSpeed: 1575 },
  hepatic_veins: { echo: 0.0003, model: MODEL.BLOOD, cell: 1.0, elong: 1.0, atten: 0.05, z: 1.55, bgain: 1.02, diffuse: 0.015, color: hex('#3557a8'), spec: 4.2, priority: 8, soundSpeed: 1575 },
  gallbladder: { echo: 0.0006, model: MODEL.FLUID_VISCUS, cell: 1.0, elong: 1.0, atten: 0.03, z: 1.49, bgain: 1.48, diffuse: 0.06, color: hex('#5c7b3b'), spec: 3.4, priority: 9, soundSpeed: 1540 },
  bile_duct: { echo: 0.0008, model: MODEL.FLUID_VISCUS, cell: 0.8, elong: 1.2, atten: 0.04, z: 1.50, bgain: 1.38, diffuse: 0.05, color: hex('#6c8b44'), spec: 3.2, priority: 8, soundSpeed: 1540 },
  spleen: { echo: 0.098, model: MODEL.SPLEEN, cell: 0.34, elong: 1.10, atten: 0.48, z: 1.65, bgain: 1.24, diffuse: 0.07, color: hex('#6e2b45'), spec: 2.8, priority: 8, soundSpeed: 1566 },
  pancreas: { echo: 0.132, model: MODEL.PANCREAS, cell: 0.56, elong: 1.25, atten: 0.56, z: 1.67, bgain: 1.22, diffuse: 0.09, color: hex('#dfad6d'), spec: 2.5, priority: 8, soundSpeed: 1562 },
  pancreatic_duct: { echo: 0.0011, model: MODEL.FLUID_VISCUS, cell: 0.5, elong: 1.0, atten: 0.04, z: 1.50, bgain: 1.36, diffuse: 0.05, color: hex('#82cde8'), spec: 3.2, priority: 9, soundSpeed: 1540 },
  // Gastrointestinal Tract
  stomach: { echo: 0.125, model: MODEL.BOWEL_GAS, cell: 0.85, elong: 2.0, atten: 1.15, z: 0.14, bgain: 1.62, diffuse: 0.14, color: hex('#cf8c7e'), spec: 2.0, priority: 7, soundSpeed: 420 },
  duodenum: { echo: 0.135, model: MODEL.BOWEL_GAS, cell: 0.80, elong: 2.0, atten: 1.18, z: 0.12, bgain: 1.65, diffuse: 0.14, color: hex('#cc887a'), spec: 1.9, priority: 7, soundSpeed: 420 },
  small_bowel: { echo: 0.140, model: MODEL.BOWEL_GAS, cell: 0.78, elong: 2.2, atten: 1.20, z: 0.11, bgain: 1.68, diffuse: 0.14, color: hex('#d19182'), spec: 1.8, priority: 7, soundSpeed: 420 },
  cecum_appendix: { echo: 0.138, model: MODEL.BOWEL_GAS, cell: 0.82, elong: 2.0, atten: 1.22, z: 0.11, bgain: 1.68, diffuse: 0.14, color: hex('#c78778'), spec: 1.8, priority: 7, soundSpeed: 420 },
  ascending_colon: { echo: 0.148, model: MODEL.BOWEL_GAS, cell: 0.95, elong: 2.2, atten: 1.25, z: 0.09, bgain: 1.72, diffuse: 0.15, color: hex('#bf8072'), spec: 1.7, priority: 7, soundSpeed: 420 },
  transverse_colon: { echo: 0.148, model: MODEL.BOWEL_GAS, cell: 0.95, elong: 2.2, atten: 1.25, z: 0.09, bgain: 1.72, diffuse: 0.15, color: hex('#bf8072'), spec: 1.7, priority: 7, soundSpeed: 420 },
  descending_colon: { echo: 0.148, model: MODEL.BOWEL_GAS, cell: 0.95, elong: 2.2, atten: 1.25, z: 0.09, bgain: 1.72, diffuse: 0.15, color: hex('#bf8072'), spec: 1.7, priority: 7, soundSpeed: 420 },
  sigmoid_colon: { echo: 0.148, model: MODEL.BOWEL_GAS, cell: 0.95, elong: 2.2, atten: 1.25, z: 0.09, bgain: 1.72, diffuse: 0.15, color: hex('#bf8072'), spec: 1.7, priority: 7, soundSpeed: 420 },
  rectum: { echo: 0.148, model: MODEL.BOWEL_GAS, cell: 0.95, elong: 2.2, atten: 1.25, z: 0.09, bgain: 1.72, diffuse: 0.15, color: hex('#b8786b'), spec: 1.7, priority: 7, soundSpeed: 420 },
  // Renal, Adrenal & Pelvic Genitourinary
  kidney: { echo: 0.068, model: MODEL.KIDNEY, cell: 0.44, elong: 1.15, atten: 0.58, z: 1.64, bgain: 1.34, diffuse: 0.07, color: hex('#8e4144'), spec: 2.8, priority: 8, soundSpeed: 1560 },
  kidney_r: { echo: 0.068, model: MODEL.KIDNEY, cell: 0.44, elong: 1.15, atten: 0.58, z: 1.64, bgain: 1.34, diffuse: 0.07, color: hex('#8e4144'), spec: 2.8, priority: 8, soundSpeed: 1560 },
  kidney_l: { echo: 0.068, model: MODEL.KIDNEY, cell: 0.44, elong: 1.15, atten: 0.58, z: 1.64, bgain: 1.34, diffuse: 0.07, color: hex('#8e4144'), spec: 2.8, priority: 8, soundSpeed: 1560 },
  renal_sinus: { echo: 0.185, model: MODEL.GLAND, cell: 0.65, elong: 1.2, atten: 0.68, z: 1.50, bgain: 1.18, diffuse: 0.14, color: hex('#e8cb68'), spec: 2.4, priority: 7, soundSpeed: 1465 },
  renal_sinus_r: { echo: 0.185, model: MODEL.GLAND, cell: 0.65, elong: 1.2, atten: 0.68, z: 1.50, bgain: 1.18, diffuse: 0.14, color: hex('#e8cb68'), spec: 2.4, priority: 7, soundSpeed: 1465 },
  renal_sinus_l: { echo: 0.185, model: MODEL.GLAND, cell: 0.65, elong: 1.2, atten: 0.68, z: 1.50, bgain: 1.18, diffuse: 0.14, color: hex('#e8cb68'), spec: 2.4, priority: 7, soundSpeed: 1465 },
  renal_pelvis: { echo: 0.0009, model: MODEL.FLUID_VISCUS, cell: 0.8, elong: 1.0, atten: 0.04, z: 1.50, bgain: 1.32, diffuse: 0.05, color: hex('#73c6ea'), spec: 3.0, priority: 8, soundSpeed: 1540 },
  renal_pelvis_r: { echo: 0.0009, model: MODEL.FLUID_VISCUS, cell: 0.8, elong: 1.0, atten: 0.04, z: 1.50, bgain: 1.32, diffuse: 0.05, color: hex('#73c6ea'), spec: 3.0, priority: 8, soundSpeed: 1540 },
  renal_pelvis_l: { echo: 0.0009, model: MODEL.FLUID_VISCUS, cell: 0.8, elong: 1.0, atten: 0.04, z: 1.50, bgain: 1.32, diffuse: 0.05, color: hex('#73c6ea'), spec: 3.0, priority: 8, soundSpeed: 1540 },
  renal_pyramids_r: { echo: 0.032, model: MODEL.LIVER, cell: 0.42, elong: 1.15, atten: 0.58, z: 1.61, bgain: 0.92, diffuse: 0.06, color: hex('#6f2c34'), spec: 2.6, priority: 9, soundSpeed: 1560 },
  renal_pyramids_l: { echo: 0.032, model: MODEL.LIVER, cell: 0.42, elong: 1.15, atten: 0.58, z: 1.61, bgain: 0.92, diffuse: 0.06, color: hex('#6f2c34'), spec: 2.6, priority: 9, soundSpeed: 1560 },
  perirenal_fascia: { echo: 0.22, model: MODEL.FASCIA, cell: 0.38, elong: 8.0, atten: 0.95, z: 1.88, bgain: 1.40, diffuse: 0.06, color: hex('#eaeff3'), spec: 3.0, priority: 7, soundSpeed: 1620 },
  perirenal_fascia_r: { echo: 0.22, model: MODEL.FASCIA, cell: 0.38, elong: 8.0, atten: 0.95, z: 1.88, bgain: 1.40, diffuse: 0.06, color: hex('#eaeff3'), spec: 3.0, priority: 7, soundSpeed: 1620 },
  perirenal_fascia_l: { echo: 0.22, model: MODEL.FASCIA, cell: 0.38, elong: 8.0, atten: 0.95, z: 1.88, bgain: 1.40, diffuse: 0.06, color: hex('#eaeff3'), spec: 3.0, priority: 7, soundSpeed: 1620 },
  adrenal: { echo: 0.062, model: MODEL.GLAND, cell: 0.36, elong: 1.2, atten: 0.62, z: 1.63, bgain: 1.15, diffuse: 0.06, color: hex('#d9a457'), spec: 2.6, priority: 7, soundSpeed: 1555 },
  adrenal_r: { echo: 0.062, model: MODEL.GLAND, cell: 0.36, elong: 1.2, atten: 0.62, z: 1.63, bgain: 1.15, diffuse: 0.06, color: hex('#d9a457'), spec: 2.6, priority: 7, soundSpeed: 1555 },
  adrenal_l: { echo: 0.062, model: MODEL.GLAND, cell: 0.36, elong: 1.2, atten: 0.62, z: 1.63, bgain: 1.15, diffuse: 0.06, color: hex('#d9a457'), spec: 2.6, priority: 7, soundSpeed: 1555 },
  urinary_bladder: { echo: 0.0005, model: MODEL.FLUID_VISCUS, cell: 1.0, elong: 1.0, atten: 0.03, z: 1.50, bgain: 1.46, diffuse: 0.06, color: hex('#73c6ea'), spec: 3.4, priority: 9, soundSpeed: 1540 },
  prostate: { echo: 0.082, model: MODEL.GLAND, cell: 0.40, elong: 1.15, atten: 0.62, z: 1.65, bgain: 1.18, diffuse: 0.07, color: hex('#c77a78'), spec: 2.6, priority: 8, soundSpeed: 1560 },
  seminal_vesicle: { echo: 0.045, model: MODEL.GLAND, cell: 0.55, elong: 1.4, atten: 0.45, z: 1.60, bgain: 1.12, diffuse: 0.08, color: hex('#bf8c86'), spec: 2.4, priority: 7, soundSpeed: 1550 },
  seminal_vesicle_r: { echo: 0.045, model: MODEL.GLAND, cell: 0.55, elong: 1.4, atten: 0.45, z: 1.60, bgain: 1.12, diffuse: 0.08, color: hex('#bf8c86'), spec: 2.4, priority: 7, soundSpeed: 1550 },
  seminal_vesicle_l: { echo: 0.045, model: MODEL.GLAND, cell: 0.55, elong: 1.4, atten: 0.45, z: 1.60, bgain: 1.12, diffuse: 0.08, color: hex('#bf8c86'), spec: 2.4, priority: 7, soundSpeed: 1550 },
  urethra: { echo: 0.0016, model: MODEL.FLUID_VISCUS, cell: 0.5, elong: 1.2, atten: 0.06, z: 1.52, bgain: 1.28, diffuse: 0.06, color: hex('#82cde8'), spec: 3.0, priority: 8, soundSpeed: 1540 },
  ureter: { echo: 0.0013, model: MODEL.FLUID_VISCUS, cell: 0.5, elong: 1.2, atten: 0.05, z: 1.51, bgain: 1.26, diffuse: 0.05, color: hex('#7ecbe8'), spec: 3.0, priority: 8, soundSpeed: 1540 },
  ureter_r: { echo: 0.0013, model: MODEL.FLUID_VISCUS, cell: 0.5, elong: 1.2, atten: 0.05, z: 1.51, bgain: 1.26, diffuse: 0.05, color: hex('#7ecbe8'), spec: 3.0, priority: 8, soundSpeed: 1540 },
  ureter_l: { echo: 0.0013, model: MODEL.FLUID_VISCUS, cell: 0.5, elong: 1.2, atten: 0.05, z: 1.51, bgain: 1.26, diffuse: 0.05, color: hex('#7ecbe8'), spec: 3.0, priority: 8, soundSpeed: 1540 },
  ant_rectus_sheath: { echo: 0.24, model: MODEL.FASCIA, bgain: 1.44, z: 1.88, priority: 8 },
  post_rectus_sheath: { echo: 0.25, model: MODEL.FASCIA, bgain: 1.46, z: 1.90, priority: 9 },
  peritoneum: { echo: 0.19, model: MODEL.FASCIA, bgain: 1.32, z: 1.84, priority: 8 },
  transversalis_fascia: { echo: 0.19, model: MODEL.FASCIA, bgain: 1.30, z: 1.84, priority: 7 },
  linea_alba: { echo: 0.27, model: MODEL.FASCIA, bgain: 1.50, z: 1.92, priority: 8 },
  linea_semilunaris: { echo: 0.24, model: MODEL.FASCIA, bgain: 1.44, z: 1.88, priority: 8 },
  scarpas_fascia: { echo: 0.22, model: MODEL.FASCIA, bgain: 1.38, z: 1.84, priority: 7 },
  pec_fascia: { echo: 0.21, model: MODEL.FASCIA, bgain: 1.34, z: 1.84, priority: 6 },
  sctl: { echo: 0.24, model: MODEL.FASCIA, bgain: 1.44, z: 1.88, priority: 8 },
  tlf_ant: { echo: 0.22, model: MODEL.FASCIA, bgain: 1.38, z: 1.86, priority: 7 },
  tlf_mid: { echo: 0.24, model: MODEL.FASCIA, bgain: 1.44, z: 1.88, priority: 7 },
  tlf_post: { echo: 0.26, model: MODEL.FASCIA, bgain: 1.48, z: 1.90, priority: 7 },
  pectoral_branch_a: { priority: 9 },
  thoracoacromial_a: { priority: 8 },
  thoracodorsal_a: { priority: 8 },
  thoracodorsal_v: { priority: 7 },
  sup_epigastric_a: { priority: 8 },
  sup_epigastric_v: { priority: 7 },
  inf_epigastric_a: { priority: 9 },
  inf_epigastric_v: { priority: 8 },
  intercostal_n: { echo: 0.165, cell: 0.45, elong: 14, priority: 9 },
  long_thoracic_n: { echo: 0.165, cell: 0.45, elong: 14, priority: 9 },
  thoracodorsal_n: { echo: 0.165, cell: 0.45, elong: 14, priority: 9 },
  lat_pectoral_n: { echo: 0.150, cell: 0.44, elong: 14, bgain: 0.92, priority: 9 },
  med_pectoral_n: { echo: 0.150, cell: 0.44, elong: 14, bgain: 0.92, priority: 8 },
  iliohypogastric_n: { echo: 0.165, cell: 0.45, elong: 14, priority: 9 },
  ilioinguinal_n: { echo: 0.165, cell: 0.45, elong: 14, priority: 9 },
  pec_maj_stern: { priority: 6 },
  serratus_ant: { priority: 7 },
  lat_dorsi: { priority: 6 },
  rhomboid_maj: { priority: 6 },
  iliocostalis_t: { priority: 6 },
  iliocostalis_l: { priority: 6 },
  longissimus_t: { priority: 6 },
  ext_obl: { priority: 7 },
  int_obl: { priority: 7 },
  trans_abd: { priority: 7 },
  quad_lumb: { priority: 8 },
  psoas_major: { priority: 7 },
  rib3: { priority: 8 },
  rib4: { priority: 8 },
  rib5: { priority: 8 },
  t5: { priority: 8 },
  l3: { priority: 8 },
  // Lumbar Spine & Chronic Pain
  thecal_sac: { model: MODEL.FLUID, echo: 0.0012, cell: 1.0, elong: 1.0, atten: 0.05, z: 1.48, bgain: 1.35, diffuse: 0.08, color: hex('#73c6ea'), priority: 9 },
  spinal_dura: { model: MODEL.FASCIA, echo: 0.26, bgain: 1.48, z: 1.90, diffuse: 0.18, color: hex('#d9eef8'), priority: 9 },
  lumbar_epidural_fat: { echo: 0.095, model: MODEL.FAT, cell: 1.4, elong: 1.6, atten: 0.60, z: 1.44, bgain: 0.88, diffuse: 0.07, color: hex('#f2dfa6'), spec: 2.8, priority: 6, soundSpeed: 1455 },
  c_facet_capsules_r: { echo: 0.23, model: MODEL.FIBROUS, bgain: 1.35, z: 1.88, priority: 7 },
  c_facet_capsules_l: { echo: 0.23, model: MODEL.FIBROUS, bgain: 1.35, z: 1.88, priority: 7 },
  l_facet_capsules_r: { echo: 0.24, model: MODEL.FIBROUS, bgain: 1.36, z: 1.88, priority: 7 },
  l_facet_capsules_l: { echo: 0.24, model: MODEL.FIBROUS, bgain: 1.36, z: 1.88, priority: 7 },
  lig_flavum: { echo: 0.26, bgain: 1.60, z: 1.90, priority: 9 },
  sacrococcygeal_lig: { echo: 0.26, bgain: 1.60, z: 1.90, priority: 9 },
  post_si_lig: { echo: 0.24, bgain: 1.55, z: 1.88, priority: 8 },
  inteross_si_lig: { echo: 0.23, bgain: 1.50, z: 1.86, priority: 8 },
  l4_medial_branch: { echo: 0.148, cell: 0.44, elong: 14, bgain: 0.92, priority: 10 },
  l5_dorsal_ramus: { echo: 0.148, cell: 0.44, elong: 14, bgain: 0.92, priority: 10 },
  cauda_equina: { model: MODEL.NERVE, echo: 0.175, cell: 0.48, elong: 14, bgain: 1.15, priority: 9 },
  sacrum: { priority: 9 },
  ilium_r: { priority: 8 },
  ilium_l: { priority: 8 },
  l4: { priority: 8 },
  l5: { priority: 8 },
  multifidus_r: { priority: 7 },
  multifidus_l: { priority: 7 },
  // Lower Limb
  vasoadductor_mem: { echo: 0.25, model: MODEL.FASCIA, bgain: 1.46, z: 1.88, priority: 9 },
  vl_paraneural: { echo: 0.23, model: MODEL.FASCIA, bgain: 1.42, z: 1.86, priority: 9 },
  crural_fascia: { echo: 0.23, model: MODEL.FASCIA, bgain: 1.40, z: 1.86, priority: 7 },
  popliteal_fascia: { echo: 0.19, model: MODEL.FASCIA, bgain: 1.30, z: 1.82, priority: 6 },
  flexor_ret: { echo: 0.25, model: MODEL.FASCIA, bgain: 1.45, z: 1.86, priority: 9 },
  sup_ext_ret: { echo: 0.23, model: MODEL.FASCIA, bgain: 1.42, z: 1.84, priority: 8 },
  inf_ext_ret: { echo: 0.23, model: MODEL.FASCIA, bgain: 1.42, z: 1.84, priority: 8 },
  kagers_fat_pad: { echo: 0.090, model: MODEL.FAT, cell: 1.5, elong: 1.4, atten: 0.62, z: 1.44, bgain: 0.86, diffuse: 0.07, color: hex('#f2dfa6'), spec: 2.8, priority: 5, soundSpeed: 1455 },
  popliteal_fat_pad: { echo: 0.082, model: MODEL.FAT, cell: 1.8, elong: 1.4, atten: 0.62, z: 1.43, bgain: 0.82, diffuse: 0.06, color: hex('#f2dfa6'), spec: 2.8, priority: 4, soundSpeed: 1450 },
  hip_articular_cart: { echo: 0.018, model: MODEL.HYALINE, cell: 0.8, elong: 1.0, atten: 0.82, z: 1.74, bgain: 1.32, diffuse: 0.10, color: hex('#a9d2e6'), spec: 2.0, priority: 6, soundSpeed: 1660 },
  knee_articular_cart: { echo: 0.018, model: MODEL.HYALINE, cell: 0.8, elong: 1.0, atten: 0.82, z: 1.74, bgain: 1.34, diffuse: 0.10, color: hex('#a9d2e6'), spec: 2.0, priority: 6, soundSpeed: 1660 },
  talocrural_cart: { echo: 0.018, model: MODEL.HYALINE, cell: 0.8, elong: 1.0, atten: 0.82, z: 1.74, bgain: 1.32, diffuse: 0.10, color: hex('#a9d2e6'), spec: 2.0, priority: 6, soundSpeed: 1660 },
  knee_capsule: { echo: 0.26, bgain: 1.60, z: 1.90, priority: 8 },
  achilles_tendon: { echo: 0.32, cell: 0.32, elong: 12, bgain: 1.75, z: 1.98, color: hex('#f6f1e4'), priority: 7 },
  saphenous_n: { echo: 0.168, cell: 0.46, elong: 14, priority: 10 },
  nvm: { echo: 0.165, cell: 0.46, elong: 14, priority: 9 },
  sciatic_n: { echo: 0.185, cell: 0.60, elong: 14, priority: 10 },
  tibial_n: { echo: 0.185, cell: 0.56, elong: 14, priority: 10 },
  common_fibular_n: { echo: 0.175, cell: 0.52, elong: 14, priority: 10 },
  deep_fibular_n: { echo: 0.165, cell: 0.44, elong: 14, priority: 10 },
  sup_fibular_n: { echo: 0.160, cell: 0.44, elong: 14, priority: 9 },
  sural_n: { echo: 0.155, cell: 0.44, elong: 14, priority: 9 },
  femoral_a: { priority: 9 },
  femoral_v: { priority: 8 },
  popliteal_a: { priority: 9 },
  popliteal_v: { priority: 8 },
  ant_tibial_a: { priority: 9 },
  post_tibial_a: { priority: 9 },
  dorsalis_pedis_a: { priority: 9 },
  vastus_med: { priority: 6 },
  adductor_long: { priority: 6 },
  adductor_mag: { priority: 5 },
  biceps_fem_long: { priority: 6 },
  semimembranosus: { priority: 6 },
  femur: { priority: 8 },
  tibia: { priority: 8 },
  talus: { priority: 8 },
  femoral_n: { echo: 0.180, cell: 0.52, elong: 14, priority: 9 },
  ant_cut_fem_n: { echo: 0.142, cell: 0.42, elong: 14, bgain: 0.90, priority: 8 },
  lfcn: { echo: 0.168, cell: 0.44, elong: 14, priority: 9 },
  obturator_n: { echo: 0.175, cell: 0.46, elong: 14, priority: 9 },
  ant_obt_n: { echo: 0.165, cell: 0.44, elong: 14, priority: 8 },
  post_obt_n: { echo: 0.165, cell: 0.44, elong: 14, priority: 8 },
  post_fem_cut_n: { echo: 0.148, cell: 0.42, elong: 14, bgain: 0.90, priority: 8 },
  infrapatellar_n: { echo: 0.145, cell: 0.42, elong: 14, bgain: 0.90, priority: 8 },
  med_crural_cut_n: { echo: 0.142, cell: 0.42, elong: 14, bgain: 0.90, priority: 8 },
  med_sural_cut_n: { echo: 0.148, cell: 0.42, elong: 14, bgain: 0.90, priority: 8 },
  sural_comm_n: { echo: 0.148, cell: 0.42, elong: 14, bgain: 0.90, priority: 8 },
  med_plantar_n: { echo: 0.175, cell: 0.46, elong: 14, priority: 9 },
  lat_plantar_n: { echo: 0.175, cell: 0.46, elong: 14, priority: 9 },
  smgn: { echo: 0.150, model: MODEL.NERVE, cell: 0.42, elong: 14, bgain: 0.92, priority: 9 },
  slgn: { echo: 0.150, model: MODEL.NERVE, cell: 0.42, elong: 14, bgain: 0.92, priority: 9 },
  imgn: { echo: 0.150, model: MODEL.NERVE, cell: 0.42, elong: 14, bgain: 0.92, priority: 9 },
  inf_med_gen_a: { priority: 8 }, inf_lat_gen_a: { priority: 8 }, mid_gen_a: { priority: 8 },
  // New neck / thorax / spine nerves & ganglia
  bp_c8: { model: MODEL.ROOT, echo: 0.017, cell: 0.85, elong: 14, bgain: 0.95, z: 1.60, diffuse: 0.07, priority: 10 },
  bp_t1: { model: MODEL.ROOT, echo: 0.017, cell: 0.85, elong: 14, bgain: 0.95, z: 1.60, diffuse: 0.07, priority: 10 },
  rec_laryngeal_n: { echo: 0.158, cell: 0.42, elong: 14, priority: 10 },
  symp_ganglia: { echo: 0.032, model: MODEL.NODE, cell: 0.9, elong: 1.5, bgain: 1.05, priority: 8 },
  glossophar_n: { echo: 0.165, cell: 0.44, elong: 14, priority: 8 },
  hypoglossal_n: { echo: 0.168, cell: 0.44, elong: 14, priority: 8 },
  sup_lat_brach_cut_n: { echo: 0.142, cell: 0.42, elong: 14, bgain: 0.90, priority: 8 },
  subcostal_n: { echo: 0.168, cell: 0.44, elong: 14, priority: 9 },
  thoracic_dorsal_rami: { echo: 0.152, cell: 0.44, elong: 14, bgain: 0.92, priority: 10 },
  lat_cut_intercostal_n: { echo: 0.148, cell: 0.42, elong: 14, bgain: 0.90, priority: 10 },
  ant_cut_intercostal_n: { echo: 0.148, cell: 0.42, elong: 14, bgain: 0.90, priority: 10 },
  post_intercostal_a: { priority: 8 },
  l2_medial_branch: { echo: 0.148, model: MODEL.NERVE, cell: 0.44, elong: 14, bgain: 0.92, priority: 10 },
  l3_medial_branch: { echo: 0.148, model: MODEL.NERVE, cell: 0.44, elong: 14, bgain: 0.92, priority: 10 },
  c3_medial_branch: { echo: 0.148, model: MODEL.NERVE, cell: 0.44, elong: 14, bgain: 0.92, priority: 10 },
  c4_medial_branch: { echo: 0.148, model: MODEL.NERVE, cell: 0.44, elong: 14, bgain: 0.92, priority: 10 },
  c5_medial_branch: { echo: 0.148, model: MODEL.NERVE, cell: 0.44, elong: 14, bgain: 0.92, priority: 10 },
  c6_medial_branch: { echo: 0.148, model: MODEL.NERVE, cell: 0.44, elong: 14, bgain: 0.92, priority: 10 },
  c7_medial_branch: { echo: 0.148, model: MODEL.NERVE, cell: 0.44, elong: 14, bgain: 0.92, priority: 10 },
  s1_lat_branch: { echo: 0.148, model: MODEL.NERVE, cell: 0.44, elong: 14, bgain: 0.92, priority: 10 },
  s2_lat_branch: { echo: 0.148, model: MODEL.NERVE, cell: 0.44, elong: 14, bgain: 0.92, priority: 10 },
  s3_lat_branch: { echo: 0.148, model: MODEL.NERVE, cell: 0.44, elong: 14, bgain: 0.92, priority: 10 },
  spinal_drg_r: { echo: 0.036, model: MODEL.NODE, cell: 0.85, elong: 1.6, bgain: 1.05, priority: 9 },
  spinal_drg_l: { echo: 0.036, model: MODEL.NODE, cell: 0.85, elong: 1.6, bgain: 1.05, priority: 9 },
  // Head & Craniofacial
  mandible: { priority: 9 },
  maxilla: { priority: 9 },
  zygomatic_bone: { priority: 9 },
  frontal_bone: { priority: 9 },
  sphenoid_bone: { priority: 9 },
  temporal_bone: { priority: 8 },
  occipital_bone: { priority: 9 },
  parietal_bone: { priority: 9 },
  c1_atlas: { priority: 9 },
  c2_axis: { priority: 9 },
  parotid_gland: { echo: 0.105, model: MODEL.GLAND, cell: 0.34, elong: 1.1, atten: 0.58, z: 1.66, bgain: 1.25, color: hex('#df8d84'), priority: 9 },
  submand_gland: { echo: 0.102, model: MODEL.GLAND, cell: 0.34, elong: 1.1, atten: 0.58, z: 1.66, bgain: 1.25, color: hex('#da8278'), priority: 9 },
  sublingual_gland: { echo: 0.095, model: MODEL.GLAND, cell: 0.36, elong: 1.1, atten: 0.60, z: 1.65, bgain: 1.18, color: hex('#d67a72'), priority: 8 },
  tmj_disc: { echo: 0.24, model: MODEL.FIBROCART, cell: 0.45, elong: 2.0, atten: 1.05, z: 1.84, bgain: 1.45, diffuse: 0.18, color: hex('#a9d2e6'), spec: 2.0, priority: 9 },
  tmj_capsule: { echo: 0.25, model: MODEL.FIBROUS, bgain: 1.50, z: 1.88, priority: 8 },
  masseteric_fascia: { echo: 0.23, model: MODEL.FASCIA, bgain: 1.42, z: 1.86, priority: 7 },
  parotid_fascia: { echo: 0.18, model: MODEL.FASCIA, bgain: 1.26, z: 1.80, priority: 6 },
  temp_fascia_sup: { echo: 0.19, model: MODEL.FASCIA, bgain: 1.30, z: 1.82, priority: 7 },
  deep_temp_fascia: { echo: 0.24, model: MODEL.FASCIA, bgain: 1.44, z: 1.88, priority: 7 },
  smas_fascia: { echo: 0.19, model: MODEL.FASCIA, bgain: 1.32, z: 1.84, priority: 8 },
  tenons_capsule: { echo: 0.19, model: MODEL.FASCIA, cell: 0.36, elong: 8.5, atten: 0.85, z: 1.66, bgain: 1.34, diffuse: 0.06, priority: 8, soundSpeed: 1600 },
  greater_occipital_n: { echo: 0.182, cell: 0.46, elong: 14, bgain: 1.20, priority: 10 },
  lesser_occipital_n: { echo: 0.150, cell: 0.42, elong: 14, bgain: 0.92, priority: 9 },
  great_auricular_n: { echo: 0.168, cell: 0.44, elong: 14, priority: 9 },
  supraorbital_n: { echo: 0.172, cell: 0.44, elong: 14, bgain: 1.14, priority: 10 },
  supratrochlear_n: { echo: 0.150, cell: 0.42, elong: 14, bgain: 0.92, priority: 9 },
  infraorbital_n: { echo: 0.172, cell: 0.44, elong: 14, bgain: 1.14, priority: 10 },
  mental_n: { echo: 0.172, cell: 0.44, elong: 14, bgain: 1.14, priority: 10 },
  maxillary_n: { echo: 0.180, cell: 0.48, elong: 14, bgain: 1.18, priority: 10 },
  auriculotemporal_n: { echo: 0.170, cell: 0.44, elong: 14, bgain: 1.12, priority: 10 },
  facial_n: { echo: 0.178, cell: 0.46, elong: 14, bgain: 1.18, priority: 10 },
  trigeminal_n: { echo: 0.180, cell: 0.50, elong: 14, priority: 9 },
  ophthalmic_n: { echo: 0.174, cell: 0.44, elong: 14, priority: 9 },
  mandibular_ant_n: { echo: 0.174, cell: 0.46, elong: 14, priority: 9 },
  mandibular_post_n: { echo: 0.176, cell: 0.46, elong: 14, priority: 9 },
  inf_alveolar_n: { echo: 0.174, cell: 0.44, elong: 14, priority: 9 },
  lingual_n: { echo: 0.172, cell: 0.44, elong: 14, priority: 9 },
  buccal_n: { echo: 0.150, cell: 0.42, elong: 14, bgain: 0.92, priority: 9 },
  sup_temp_a: { priority: 9 }, maxillary_a: { priority: 9 }, facial_a: { priority: 9 },
  occipital_a: { priority: 8 }, infraorbital_a: { priority: 8 }, supraorbital_a: { priority: 8 },
  retromandibular_v: { priority: 9 }, facial_v: { priority: 8 },
  obliquus_inf_cap: { priority: 8 }, semispinalis_cap: { priority: 7 },
  masseter_sup: { priority: 7 }, masseter_deep: { priority: 7 }, temporalis: { priority: 7 },
  lat_pterygoid_sup: { priority: 7 }, lat_pterygoid_inf: { priority: 7 },
  med_pterygoid: { priority: 7 }, buccinator: { priority: 6 }, mylohyoid: { priority: 6 }, digastric_ant: { priority: 6 },
  pterygoid_canal_a: { priority: 6 },
  // Cranial, Meningeal, Orbital & Scalp Neuroanatomy
  brain_cerebrum: { echo: 0.058, model: MODEL.BRAIN, cell: 0.72, elong: 1.3, atten: 0.56, z: 1.58, bgain: 1.08, diffuse: 0.09, color: hex('#dfb0a8'), spec: 2.2, priority: 7, soundSpeed: 1550 },
  brain_cerebrum_r: { echo: 0.058, model: MODEL.BRAIN, cell: 0.72, elong: 1.3, atten: 0.56, z: 1.58, bgain: 1.08, diffuse: 0.09, color: hex('#dfb0a8'), spec: 2.2, priority: 7, soundSpeed: 1550 },
  brain_cerebrum_l: { echo: 0.058, model: MODEL.BRAIN, cell: 0.72, elong: 1.3, atten: 0.56, z: 1.58, bgain: 1.08, diffuse: 0.09, color: hex('#dfb0a8'), spec: 2.2, priority: 7, soundSpeed: 1550 },
  brain_white_matter: { echo: 0.076, model: MODEL.BRAIN, cell: 0.60, elong: 2.6, atten: 0.62, z: 1.60, bgain: 1.02, diffuse: 0.08, color: hex('#ede4dc'), spec: 2.2, priority: 7, soundSpeed: 1552 },
  brain_white_matter_r: { echo: 0.076, model: MODEL.BRAIN, cell: 0.60, elong: 2.6, atten: 0.62, z: 1.60, bgain: 1.02, diffuse: 0.08, color: hex('#ede4dc'), spec: 2.2, priority: 7, soundSpeed: 1552 },
  brain_white_matter_l: { echo: 0.076, model: MODEL.BRAIN, cell: 0.60, elong: 2.6, atten: 0.62, z: 1.60, bgain: 1.02, diffuse: 0.08, color: hex('#ede4dc'), spec: 2.2, priority: 7, soundSpeed: 1552 },
  cerebellum: { echo: 0.086, model: MODEL.BRAIN, cell: 0.46, elong: 2.4, atten: 0.60, z: 1.59, bgain: 1.12, diffuse: 0.10, color: hex('#d49e96'), spec: 2.2, priority: 7, soundSpeed: 1550 },
  cerebellum_r: { echo: 0.086, model: MODEL.BRAIN, cell: 0.46, elong: 2.4, atten: 0.60, z: 1.59, bgain: 1.12, diffuse: 0.10, color: hex('#d49e96'), spec: 2.2, priority: 7, soundSpeed: 1550 },
  cerebellum_l: { echo: 0.086, model: MODEL.BRAIN, cell: 0.46, elong: 2.4, atten: 0.60, z: 1.59, bgain: 1.12, diffuse: 0.10, color: hex('#d49e96'), spec: 2.2, priority: 7, soundSpeed: 1550 },
  brainstem: { echo: 0.044, model: MODEL.BRAIN, cell: 0.68, elong: 3.0, atten: 0.58, z: 1.58, bgain: 1.05, diffuse: 0.08, color: hex('#e2cbc2'), spec: 2.2, priority: 8, soundSpeed: 1550 },
  corpus_callosum: { echo: 0.082, model: MODEL.BRAIN, cell: 0.52, elong: 4.0, atten: 0.60, z: 1.60, bgain: 1.14, diffuse: 0.08, color: hex('#eee6df'), spec: 2.4, priority: 8, soundSpeed: 1554 },
  thalamus_basal: { echo: 0.064, model: MODEL.BRAIN, cell: 0.64, elong: 1.3, atten: 0.58, z: 1.59, bgain: 1.04, diffuse: 0.08, color: hex('#d7aba5'), spec: 2.2, priority: 7, soundSpeed: 1550 },
  thalamus_basal_r: { echo: 0.064, model: MODEL.BRAIN, cell: 0.64, elong: 1.3, atten: 0.58, z: 1.59, bgain: 1.04, diffuse: 0.08, color: hex('#d7aba5'), spec: 2.2, priority: 7, soundSpeed: 1550 },
  thalamus_basal_l: { echo: 0.064, model: MODEL.BRAIN, cell: 0.64, elong: 1.3, atten: 0.58, z: 1.59, bgain: 1.04, diffuse: 0.08, color: hex('#d7aba5'), spec: 2.2, priority: 7, soundSpeed: 1550 },
  lateral_ventricles: { echo: 0.0005, model: MODEL.FLUID_VISCUS, cell: 1.0, elong: 1.0, atten: 0.02, z: 1.49, bgain: 1.38, diffuse: 0.05, color: hex('#73c6ea'), spec: 3.2, priority: 9, soundSpeed: 1540 },
  third_fourth_ventricle: { echo: 0.0005, model: MODEL.FLUID_VISCUS, cell: 1.0, elong: 1.0, atten: 0.02, z: 1.49, bgain: 1.38, diffuse: 0.05, color: hex('#73c6ea'), spec: 3.2, priority: 9, soundSpeed: 1540 },
  csf_subarachnoid: { echo: 0.0006, model: MODEL.FLUID_VISCUS, cell: 1.0, elong: 1.0, atten: 0.02, z: 1.49, bgain: 1.24, diffuse: 0.05, color: hex('#7ecbe8'), spec: 3.0, priority: 8, soundSpeed: 1540 },
  cranial_dura: { echo: 0.25, model: MODEL.FASCIA, cell: 0.36, elong: 9.0, atten: 0.98, z: 1.90, bgain: 1.64, diffuse: 0.08, color: hex('#d9e8f2'), spec: 3.0, priority: 9, soundSpeed: 1620 },
  falx_cerebri: { echo: 0.27, model: MODEL.FASCIA, cell: 0.35, elong: 10.0, atten: 1.00, z: 1.92, bgain: 1.72, diffuse: 0.08, color: hex('#e2eff7'), spec: 3.2, priority: 9, soundSpeed: 1620 },
  tentorium_cerebelli: { echo: 0.26, model: MODEL.FASCIA, cell: 0.35, elong: 9.0, atten: 0.98, z: 1.91, bgain: 1.68, diffuse: 0.08, color: hex('#dfedf6'), spec: 3.1, priority: 9, soundSpeed: 1620 },
  eyeball: { echo: 0.0005, model: MODEL.FLUID_VISCUS, cell: 1.0, elong: 1.0, atten: 0.04, z: 1.51, bgain: 1.44, diffuse: 0.05, color: hex('#cce8f4'), spec: 3.4, priority: 9, soundSpeed: 1532 },
  eyeball_r: { echo: 0.0005, model: MODEL.FLUID_VISCUS, cell: 1.0, elong: 1.0, atten: 0.04, z: 1.51, bgain: 1.44, diffuse: 0.05, color: hex('#cce8f4'), spec: 3.4, priority: 9, soundSpeed: 1532 },
  eyeball_l: { echo: 0.0005, model: MODEL.FLUID_VISCUS, cell: 1.0, elong: 1.0, atten: 0.04, z: 1.51, bgain: 1.44, diffuse: 0.05, color: hex('#cce8f4'), spec: 3.4, priority: 9, soundSpeed: 1532 },
  sclera: { echo: 0.22, model: MODEL.FASCIA, cell: 0.34, elong: 9.0, atten: 0.88, z: 1.66, bgain: 1.68, diffuse: 0.07, color: hex('#f0f4f8'), spec: 3.2, priority: 9, soundSpeed: 1620 },
  cornea: { echo: 0.14, model: MODEL.FASCIA, cell: 0.30, elong: 7.0, atten: 0.22, z: 1.62, bgain: 1.52, diffuse: 0.04, color: hex('#d9f0fc'), spec: 3.3, priority: 9, soundSpeed: 1586 },
  anterior_chamber: { echo: 0.0004, model: MODEL.FLUID_VISCUS, cell: 1.0, elong: 1.0, atten: 0.03, z: 1.50, bgain: 1.38, diffuse: 0.04, color: hex('#bae4f7'), spec: 3.4, priority: 9, soundSpeed: 1532 },
  iris: { echo: 0.12, model: MODEL.MUSCLE, cell: 0.40, elong: 4.5, atten: 0.42, z: 1.58, bgain: 1.36, diffuse: 0.06, color: hex('#5b8eb8'), spec: 2.8, priority: 9, soundSpeed: 1560 },
  lens: { echo: 0.003, model: MODEL.FLUID_VISCUS, cell: 0.8, elong: 1.5, atten: 0.35, z: 1.64, bgain: 1.65, diffuse: 0.05, color: hex('#d4ecf7'), spec: 3.4, priority: 9, soundSpeed: 1640 },
  retina: { echo: 0.24, model: MODEL.FASCIA, cell: 0.32, elong: 8.5, atten: 0.52, z: 1.64, bgain: 1.64, diffuse: 0.06, color: hex('#d97c62'), spec: 3.1, priority: 9, soundSpeed: 1580 },
  suspensory_lig_eye: { echo: 0.11, model: MODEL.FIBROUS, cell: 0.36, elong: 5.0, atten: 0.45, z: 1.58, bgain: 1.30, diffuse: 0.05, priority: 7 },
  sup_rectus: { echo: 0.062, model: MODEL.MUSCLE, cell: 0.60, elong: 6.5, atten: 0.85, z: 1.64, bgain: 1.05, priority: 7 },
  inf_rectus: { echo: 0.062, model: MODEL.MUSCLE, cell: 0.60, elong: 6.5, atten: 0.85, z: 1.64, bgain: 1.05, priority: 7 },
  med_rectus: { echo: 0.062, model: MODEL.MUSCLE, cell: 0.60, elong: 6.5, atten: 0.85, z: 1.64, bgain: 1.05, priority: 7 },
  lat_rectus: { echo: 0.062, model: MODEL.MUSCLE, cell: 0.60, elong: 6.5, atten: 0.85, z: 1.64, bgain: 1.05, priority: 7 },
  sup_oblique: { echo: 0.064, model: MODEL.MUSCLE, cell: 0.55, elong: 7.0, atten: 0.85, z: 1.64, bgain: 1.06, priority: 7 },
  inf_oblique: { echo: 0.064, model: MODEL.MUSCLE, cell: 0.55, elong: 6.5, atten: 0.85, z: 1.64, bgain: 1.06, priority: 7 },
  levator_palpebrae: { echo: 0.066, model: MODEL.MUSCLE, cell: 0.55, elong: 6.5, atten: 0.85, z: 1.64, bgain: 1.06, priority: 6 },
  tongue: { echo: 0.068, model: MODEL.MUSCLE, cell: 0.62, elong: 4.2, atten: 0.92, z: 1.65, bgain: 1.24, diffuse: 0.09, color: hex('#cc686e'), spec: 2.3, priority: 7, soundSpeed: 1580 },
  genioglossus: { echo: 0.060, model: MODEL.MUSCLE, cell: 0.68, elong: 6.5, atten: 0.90, z: 1.65, bgain: 1.10, priority: 6 },
  hyoglossus: { echo: 0.062, model: MODEL.MUSCLE, cell: 0.68, elong: 6.5, atten: 0.90, z: 1.65, bgain: 1.10, priority: 6 },
  geniohyoid: { echo: 0.060, model: MODEL.MUSCLE, cell: 0.68, elong: 7.0, atten: 0.90, z: 1.65, bgain: 1.12, priority: 6 },
  stylohyoid: { echo: 0.062, model: MODEL.MUSCLE, cell: 0.66, elong: 7.0, atten: 0.90, z: 1.65, bgain: 1.10, priority: 6 },
  soft_palate: { echo: 0.088, model: MODEL.MUSCLE, cell: 0.55, elong: 4.5, atten: 0.85, z: 1.63, bgain: 1.28, priority: 6 },
  uvula: { echo: 0.085, model: MODEL.MUSCLE, cell: 0.50, elong: 3.5, atten: 0.82, z: 1.62, bgain: 1.22, priority: 6 },
  gingiva: { echo: 0.14, model: MODEL.FASCIA, cell: 0.42, elong: 4.0, atten: 0.95, z: 1.68, bgain: 1.38, priority: 6 },
  palatine_tonsil: { echo: 0.048, model: MODEL.NODE, cell: 0.45, elong: 1.6, atten: 0.68, z: 1.59, bgain: 1.15, priority: 7 },
  upper_teeth: { echo: 0.68, model: MODEL.BONE, cell: 0.35, elong: 3.0, atten: 8.5, z: 7.4, bgain: 1.92, diffuse: 0.05, color: hex('#f5f1e6'), priority: 9, soundSpeed: 3400 },
  lower_teeth: { echo: 0.68, model: MODEL.BONE, cell: 0.35, elong: 3.0, atten: 8.5, z: 7.4, bgain: 1.92, diffuse: 0.05, color: hex('#f5f1e6'), priority: 9, soundSpeed: 3400 },
  frontal_sinus: { echo: 0.72, model: MODEL.AIRWAY, cell: 0.6, elong: 1.0, atten: 12.0, z: 0.0004, bgain: 2.00, priority: 9 },
  sphenoid_sinus: { echo: 0.72, model: MODEL.AIRWAY, cell: 0.6, elong: 1.0, atten: 12.0, z: 0.0004, bgain: 2.00, priority: 9 },
  ethmoid_air_cells: { echo: 0.72, model: MODEL.AIRWAY, cell: 0.6, elong: 1.0, atten: 12.0, z: 0.0004, bgain: 2.00, priority: 9 },
  nasopharynx: { echo: 0.68, model: MODEL.AIRWAY, cell: 0.6, elong: 1.0, atten: 12.0, z: 0.0004, bgain: 1.90, priority: 8 },
  oropharynx: { echo: 0.68, model: MODEL.AIRWAY, cell: 0.6, elong: 1.0, atten: 12.0, z: 0.0004, bgain: 1.90, priority: 8 },
  laryngopharynx: { echo: 0.68, model: MODEL.AIRWAY, cell: 0.6, elong: 1.0, atten: 12.0, z: 0.0004, bgain: 1.90, priority: 8 },
  nasal_mucosa: { echo: 0.16, model: MODEL.FASCIA, cell: 0.40, elong: 4.5, atten: 0.90, z: 1.66, bgain: 1.45, priority: 6 },
  epiglottis: { echo: 0.018, model: MODEL.HYALINE, cell: 0.45, elong: 3.0, atten: 0.55, z: 1.66, bgain: 1.38, priority: 8 },
  arytenoid_cart: { echo: 0.022, model: MODEL.HYALINE, cell: 0.45, elong: 2.0, atten: 0.58, z: 1.68, bgain: 1.42, priority: 8 },
  cricothyroid_m: { echo: 0.060, model: MODEL.MUSCLE, cell: 0.58, elong: 6.5, atten: 0.88, z: 1.64, bgain: 1.08, priority: 7 },
  thyroarytenoid_m: { echo: 0.056, model: MODEL.MUSCLE, cell: 0.52, elong: 7.5, atten: 0.86, z: 1.64, bgain: 1.16, priority: 8 },
  lat_cricoarytenoid_m: { echo: 0.058, model: MODEL.MUSCLE, cell: 0.55, elong: 6.0, atten: 0.86, z: 1.64, bgain: 1.06, priority: 7 },
  post_cricoarytenoid_m: { echo: 0.058, model: MODEL.MUSCLE, cell: 0.55, elong: 6.0, atten: 0.86, z: 1.64, bgain: 1.06, priority: 7 },
  arytenoid_m: { echo: 0.058, model: MODEL.MUSCLE, cell: 0.55, elong: 5.5, atten: 0.86, z: 1.64, bgain: 1.06, priority: 7 },
  cervical_spinal_cord: { echo: 0.042, model: MODEL.BRAIN, cell: 0.55, elong: 6.0, atten: 0.62, z: 1.60, bgain: 1.18, priority: 8 },
  cervical_spinal_dura: { echo: 0.24, model: MODEL.FASCIA, cell: 0.36, elong: 9.0, atten: 0.96, z: 1.88, bgain: 1.60, priority: 9 },
  cervical_spinal_roots: { echo: 0.145, model: MODEL.NERVE, cell: 0.44, elong: 14, atten: 0.72, z: 1.65, bgain: 1.16, priority: 9 },
  cervical_drg: { echo: 0.125, model: MODEL.NERVE, cell: 0.48, elong: 6.0, atten: 0.70, z: 1.64, bgain: 1.12, priority: 9 },
  pituitary_gland: { echo: 0.072, model: MODEL.GLAND, cell: 0.48, elong: 1.2, atten: 0.62, z: 1.62, bgain: 1.18, priority: 8 },
  pineal_gland: { echo: 0.088, model: MODEL.GLAND, cell: 0.48, elong: 1.2, atten: 0.65, z: 1.64, bgain: 1.22, priority: 8 },
  optic_nerve: { echo: 0.032, model: MODEL.NERVE, cell: 0.55, elong: 14, atten: 0.72, z: 1.64, bgain: 1.24, diffuse: 0.08, color: hex('#eed45b'), spec: 2.6, priority: 9, soundSpeed: 1560 },
  optic_nerve_r: { echo: 0.032, model: MODEL.NERVE, cell: 0.55, elong: 14, atten: 0.72, z: 1.64, bgain: 1.24, diffuse: 0.08, color: hex('#eed45b'), spec: 2.6, priority: 9, soundSpeed: 1560 },
  optic_nerve_l: { echo: 0.032, model: MODEL.NERVE, cell: 0.55, elong: 14, atten: 0.72, z: 1.64, bgain: 1.24, diffuse: 0.08, color: hex('#eed45b'), spec: 2.6, priority: 9, soundSpeed: 1560 },
  orbital_fat: { echo: 0.095, model: MODEL.FAT, cell: 1.6, elong: 1.3, atten: 0.62, z: 1.44, bgain: 0.85, diffuse: 0.08, color: hex('#f2dfa6'), spec: 2.8, priority: 4, soundSpeed: 1450 },
  orbital_fat_r: { echo: 0.095, model: MODEL.FAT, cell: 1.6, elong: 1.3, atten: 0.62, z: 1.44, bgain: 0.85, diffuse: 0.08, color: hex('#f2dfa6'), spec: 2.8, priority: 4, soundSpeed: 1450 },
  orbital_fat_l: { echo: 0.095, model: MODEL.FAT, cell: 1.6, elong: 1.3, atten: 0.62, z: 1.44, bgain: 0.85, diffuse: 0.08, color: hex('#f2dfa6'), spec: 2.8, priority: 4, soundSpeed: 1450 },
  scalp_subcutis: { echo: 0.052, model: MODEL.FAT, cell: 1.8, elong: 1.6, atten: 0.64, z: 1.44, bgain: 0.80, diffuse: 0.05, color: hex('#f0da9e'), spec: 3.0, priority: 2, soundSpeed: 1460 },
  pericranium: { echo: 0.24, model: MODEL.FASCIA, cell: 0.36, elong: 8.0, atten: 0.95, z: 1.88, bgain: 1.44, diffuse: 0.06, color: hex('#e8eef2'), spec: 3.0, priority: 7, soundSpeed: 1620 },
  loose_areolar_scalp: { echo: 0.024, model: MODEL.FAT, cell: 2.2, elong: 2.0, atten: 0.55, z: 1.43, bgain: 0.75, diffuse: 0.04, color: hex('#ecdcb4'), spec: 2.8, priority: 2, soundSpeed: 1460 },
  // v5.0 Recovered Neurovascular, Ductal, Fascial & Retinacular Structures
  parotid_duct: { echo: 0.0025, model: MODEL.FLUID, cell: 0.4, elong: 1.0, atten: 0.08, z: 1.50, bgain: 1.25, diffuse: 0.04, color: hex('#7bc8d9'), spec: 3.0, priority: 9, soundSpeed: 1490 },
  submand_duct: { echo: 0.0025, model: MODEL.FLUID, cell: 0.4, elong: 1.0, atten: 0.08, z: 1.50, bgain: 1.25, diffuse: 0.04, priority: 9, soundSpeed: 1490 },
  suboccipital_fascia: { echo: 0.20, model: MODEL.FASCIA, cell: 0.40, elong: 7.0, atten: 0.92, z: 1.86, bgain: 1.34, diffuse: 0.05, priority: 9 },
  epicranial_aponeurosis: { echo: 0.25, model: MODEL.FASCIA, cell: 0.40, elong: 8.0, bgain: 1.46, z: 1.88, priority: 8, soundSpeed: 1620 },
  lat_im_septum_arm: { echo: 0.22, model: MODEL.FASCIA, bgain: 1.42, priority: 7 },
  med_im_septum_arm: { echo: 0.22, model: MODEL.FASCIA, bgain: 1.42, priority: 7 },
  ant_im_septum_leg: { echo: 0.22, model: MODEL.FASCIA, bgain: 1.42, priority: 7 },
  post_im_septum_leg: { echo: 0.22, model: MODEL.FASCIA, bgain: 1.42, priority: 7 },
  intermuscular_septum_lumbar_r: { echo: 0.22, model: MODEL.FASCIA, bgain: 1.40, priority: 7 },
  lat_patellar_ret: { echo: 0.24, model: MODEL.FASCIA, bgain: 1.44, priority: 7 },
  med_patellar_ret: { echo: 0.24, model: MODEL.FASCIA, bgain: 1.44, priority: 7 },
  sup_fibular_ret: { echo: 0.24, model: MODEL.FASCIA, bgain: 1.44, priority: 7 },
  inf_fibular_ret: { echo: 0.24, model: MODEL.FASCIA, bgain: 1.44, priority: 7 },
  ext_intercostal_mem: { echo: 0.21, model: MODEL.FASCIA, bgain: 1.36, priority: 6 },
  int_intercostal_mem: { echo: 0.21, model: MODEL.FASCIA, bgain: 1.36, priority: 6 },
  diaphragmatic_fascia: { echo: 0.22, model: MODEL.FASCIA, bgain: 1.40, priority: 7 },
  oblique_popliteal_lig: { priority: 6 },
  third_occipital_n: { echo: 0.165, cell: 0.44, elong: 14, bgain: 1.08, priority: 10 },
  mylohyoid_n: { echo: 0.155, cell: 0.42, elong: 14, bgain: 0.96, priority: 9 },
  l1_medial_branch: { echo: 0.148, model: MODEL.NERVE, cell: 0.44, elong: 14, bgain: 0.92, priority: 10 },
  axillary_musc_n: { echo: 0.155, cell: 0.42, elong: 14, bgain: 0.95, priority: 8 },
  inf_lat_brach_cut_n: { echo: 0.145, cell: 0.40, elong: 14, bgain: 0.90, priority: 8 },
  symp_nerves: { echo: 0.148, cell: 0.42, elong: 14, bgain: 0.92, priority: 8 },
  pfcn_ant_root: { echo: 0.156, cell: 0.42, elong: 14, bgain: 0.96, priority: 8 },
  pfcn_post_root: { echo: 0.156, cell: 0.42, elong: 14, bgain: 0.96, priority: 8 },
  ophthalmic_a: { priority: 9 }, central_retinal_a: { priority: 8 }, lacrimal_a: { priority: 6 },
  post_ciliary_a: { priority: 6 }, ant_ethmoidal_a: { priority: 6 }, post_ethmoidal_a: { priority: 6 },
  sup_ophthalmic_v: { priority: 8 }, inf_ophthalmic_v: { priority: 7 },
  lingual_a: { priority: 9 }, lingual_v: { priority: 8 },
  sup_thyroid_a: { priority: 9 }, sup_thyroid_v: { priority: 8 },
  mid_meningeal_a: { priority: 6 }, asc_pharyngeal_a: { priority: 6 },
  sup_labial_a: { priority: 6 }, sup_labial_v: { priority: 6 },
  inf_labial_a: { priority: 6 }, inf_labial_v: { priority: 6 },
  inf_alveolar_a: { priority: 6 }, mental_a: { priority: 6 }, mylohyoid_a: { priority: 6 },
  post_sup_alveolar_a: { priority: 6 }, buccal_a: { priority: 6 },
  deep_temp_ant_a: { priority: 6 }, deep_temp_post_a: { priority: 6 },
  desc_palatine_a: { priority: 6 }, greater_palatine_a: { priority: 6 }, sphenopalatine_a: { priority: 6 },
  sup_temp_frontal_a: { priority: 6 },
  costocervical_t: { priority: 8 }, supreme_intercostal_a: { priority: 7 },
  post_intercostal_1_a: { priority: 6 }, post_intercostal_2_a: { priority: 6 },
  ant_spinal_a: { priority: 7 },
  trans_facial_a: { priority: 8 }, angular_a: { priority: 7 }, angular_v: { priority: 7 },
  common_facial_v: { priority: 8 }, occipital_v: { priority: 7 },
  submental_a: { priority: 7 }, submental_v: { priority: 6 },
  retromandibular_ant_v: { priority: 8 }, retromandibular_post_v: { priority: 8 },
  trans_cerv_deep_a: { priority: 9 }, trans_cerv_sup_a: { priority: 8 }, deep_cervical_a: { priority: 8 },
  subscapular_a: { priority: 8 }, subscapular_v: { priority: 8 }, achv: { priority: 7 },
  sup_intercostal_v: { priority: 7 }, musculophrenic_a: { priority: 7 }, musculophrenic_v: { priority: 7 },
  lumbar_a: { priority: 7 }, lumbar_v: { priority: 7 }, asc_lumbar_v: { priority: 7 },
  lat_sacral_v: { priority: 7 }, iliolumbar_lumbar_a: { priority: 7 }, iliolumbar_spinal_a: { priority: 7 },
  iia_ant: { priority: 7 }, iia_post: { priority: 7 }, genicular_v: { priority: 7 },
  semispinalis_colli: { priority: 6 }, semispinalis_thoracis: { priority: 6 },
  // v5.3 Upper Limb, MSK Fat Pads/Bursae/Sheaths, Valves, Bronchi & Pelvic Structures
  flexor_retinaculum_hand: { echo: 0.27, model: MODEL.FASCIA, cell: 0.34, elong: 11.0, atten: 1.02, z: 1.92, bgain: 1.50, diffuse: 0.05, priority: 9, soundSpeed: 1640 },
  extensor_retinaculum_hand: { echo: 0.25, model: MODEL.FASCIA, cell: 0.36, elong: 10.0, atten: 0.98, z: 1.90, bgain: 1.46, diffuse: 0.05, priority: 8, soundSpeed: 1630 },
  palmar_aponeurosis: { echo: 0.27, model: MODEL.FASCIA, cell: 0.35, elong: 11.0, atten: 1.04, z: 1.94, bgain: 1.50, diffuse: 0.05, priority: 9, soundSpeed: 1640 },
  plantar_aponeurosis: { echo: 0.28, model: MODEL.FASCIA, cell: 0.32, elong: 12.0, atten: 1.08, z: 1.96, bgain: 1.52, diffuse: 0.05, priority: 9, soundSpeed: 1650 },
  antebrachial_fascia: { echo: 0.22, model: MODEL.FASCIA, cell: 0.40, elong: 8.5, atten: 0.90, z: 1.85, bgain: 1.38, diffuse: 0.05, priority: 7 },
  dorsal_fascia_hand: { echo: 0.18, model: MODEL.FASCIA, cell: 0.40, elong: 7.0, atten: 0.88, z: 1.80, bgain: 1.26, diffuse: 0.05, priority: 6 },
  hoffa_fat_pad: { echo: 0.088, model: MODEL.FAT, cell: 1.5, elong: 1.4, atten: 0.62, z: 1.44, bgain: 0.86, diffuse: 0.07, priority: 5, soundSpeed: 1455 },
  pubic_symphysis: { echo: 0.055, model: MODEL.FIBROCART, cell: 0.45, elong: 4.5, atten: 1.10, z: 1.78, bgain: 0.92, diffuse: 0.08, priority: 7, soundSpeed: 1600 },
  aortic_valve: { echo: 0.24, model: MODEL.FIBROUS, cell: 0.36, elong: 6.5, atten: 0.92, z: 1.84, bgain: 1.62, diffuse: 0.06, priority: 9 },
  mitral_valve: { echo: 0.24, model: MODEL.FIBROUS, cell: 0.36, elong: 6.5, atten: 0.92, z: 1.84, bgain: 1.62, diffuse: 0.06, priority: 9 },
  tricuspid_valve: { echo: 0.23, model: MODEL.FIBROUS, cell: 0.38, elong: 6.0, atten: 0.90, z: 1.82, bgain: 1.58, diffuse: 0.06, priority: 9 },
  pulmonary_valve: { echo: 0.23, model: MODEL.FIBROUS, cell: 0.38, elong: 6.0, atten: 0.90, z: 1.82, bgain: 1.58, diffuse: 0.06, priority: 9 },
  suprapatellar_bursa: { echo: 0.0022, model: MODEL.FLUID, cell: 0.35, elong: 1.0, atten: 0.06, z: 1.50, bgain: 1.24, diffuse: 0.04, priority: 8, soundSpeed: 1495 },
  carpal_flexor_sheath: { echo: 0.0030, model: MODEL.FLUID, cell: 0.38, elong: 2.0, atten: 0.09, z: 1.51, bgain: 1.28, diffuse: 0.04, priority: 7, soundSpeed: 1495 },
  bicipitoradial_bursa: { echo: 0.0022, model: MODEL.FLUID, cell: 0.35, elong: 1.0, atten: 0.06, z: 1.50, bgain: 1.24, diffuse: 0.04, priority: 7 },
  triceps_bursa: { echo: 0.0022, model: MODEL.FLUID, cell: 0.35, elong: 1.0, atten: 0.06, z: 1.50, bgain: 1.24, diffuse: 0.04, priority: 7 },
  main_lobar_bronchi: { echo: 0.42, model: MODEL.AIRWAY, cell: 0.35, elong: 3.0, atten: 8.5, z: 0.22, bgain: 1.95, diffuse: 0.06, priority: 9, soundSpeed: 343 },
  segmental_bronchi: { echo: 0.40, model: MODEL.AIRWAY, cell: 0.35, elong: 3.0, atten: 7.5, z: 0.25, bgain: 1.90, diffuse: 0.06, priority: 8, soundSpeed: 343 },
  radial_a: { priority: 9 }, ulnar_a: { priority: 9 }, med_cubital_v: { priority: 8 },
  deep_radial_n: { priority: 10 }, sup_radial_n: { priority: 10 }, ant_inteross_n: { priority: 9 },
  // v5.6 Stage 1 Precision & Ungrouped Structures
  ansa_cervicalis: { echo: 0.148, cell: 0.42, elong: 14, bgain: 0.92, priority: 9 },
  anterior_jugular_v: { priority: 8 },
  dorsal_scap_a: { priority: 9 },
  scm_sternal: { priority: 7 },
  scm_clavicular: { priority: 7 },
  suprapleural_membrane: { echo: 0.25, model: MODEL.FASCIA, cell: 0.36, elong: 9.0, atten: 0.98, z: 1.90, bgain: 1.58, diffuse: 0.08, priority: 9, soundSpeed: 1620 },
  thoracic_duct_l: { echo: 0.0004, model: MODEL.FLUID, cell: 1.0, elong: 1.0, atten: 0.04, z: 1.50, bgain: 1.12, diffuse: 0.02, color: hex('#7eb8c9'), spec: 3.6, priority: 8, soundSpeed: 1500 },
  ica_intracranial: { priority: 9 },
  mca: { priority: 9 },
  aca: { priority: 8 },
  pca: { priority: 8 },
  basilar_a: { priority: 9 },
  pcoma: { priority: 7 },
  acoma: { priority: 7 },
  ppg: { echo: 0.110, model: MODEL.NODE, cell: 0.55, elong: 1.5, bgain: 1.06, priority: 9 },
  greater_palatine_n: { echo: 0.155, cell: 0.42, elong: 14, bgain: 0.96, priority: 8 },
  psa_n: { echo: 0.152, cell: 0.42, elong: 14, bgain: 0.94, priority: 8 },
  masseter_tendinous_septa: { echo: 0.24, model: MODEL.FASCIA, cell: 0.36, elong: 9.0, bgain: 1.44, z: 1.88, priority: 7 },
  eye_anterior_segment: { echo: 0.0005, model: MODEL.FLUID_VISCUS, cell: 1.0, elong: 1.0, atten: 0.03, z: 1.50, bgain: 1.40, diffuse: 0.04, color: hex('#bae4f7'), spec: 3.4, priority: 8, soundSpeed: 1532 },
  eye_posterior_segment: { echo: 0.0005, model: MODEL.FLUID_VISCUS, cell: 1.0, elong: 1.0, atten: 0.04, z: 1.51, bgain: 1.42, diffuse: 0.05, color: hex('#cce8f4'), spec: 3.4, priority: 8, soundSpeed: 1532 },
  ciliary_body: { echo: 0.14, model: MODEL.MUSCLE, cell: 0.42, elong: 4.5, atten: 0.50, z: 1.60, bgain: 1.38, diffuse: 0.06, color: hex('#7c4a58'), spec: 2.8, priority: 8, soundSpeed: 1565 },
  sbrn: { echo: 0.156, cell: 0.42, elong: 14, bgain: 0.96, priority: 10 },
  deltoid_intramuscular_septa: { echo: 0.22, model: MODEL.FASCIA, cell: 0.38, elong: 8.5, bgain: 1.38, z: 1.86, priority: 6 },
  dciv: { priority: 8 },
  ipgn: { echo: 0.142, model: MODEL.NERVE, cell: 0.42, elong: 14, bgain: 0.90, priority: 9 },
  rfn: { echo: 0.142, model: MODEL.NERVE, cell: 0.42, elong: 14, bgain: 0.90, priority: 9 },
  vl_tn_cpn_septum: { echo: 0.23, model: MODEL.FASCIA, cell: 0.36, elong: 9.0, bgain: 1.42, z: 1.86, priority: 9 },
  rectus_femoris_central_apo: { echo: 0.27, model: MODEL.FASCIA, cell: 0.34, elong: 11.0, bgain: 1.50, z: 1.92, priority: 8 },
  gastroc_soleus_apo: { echo: 0.27, model: MODEL.FASCIA, cell: 0.34, elong: 11.0, bgain: 1.50, z: 1.92, priority: 8 },
  interpectoral_fascia: { echo: 0.22, model: MODEL.FASCIA, cell: 0.38, elong: 8.5, bgain: 1.40, z: 1.86, priority: 8 },
  pectoserratus_fascia: { echo: 0.23, model: MODEL.FASCIA, cell: 0.38, elong: 8.5, bgain: 1.42, z: 1.88, priority: 8 },
  subserratus_fascia: { echo: 0.23, model: MODEL.FASCIA, cell: 0.38, elong: 8.5, bgain: 1.42, z: 1.88, priority: 8 },
  gallbladder_lumen: { echo: 0.0004, model: MODEL.FLUID_VISCUS, cell: 1.0, elong: 1.0, atten: 0.02, z: 1.49, bgain: 1.18, diffuse: 0.04, color: hex('#4f7332'), spec: 3.2, priority: 8, soundSpeed: 1540 },
  stomach_lumen: { echo: 0.095, model: MODEL.BOWEL_GAS, cell: 0.90, elong: 1.8, atten: 1.10, z: 0.12, bgain: 1.42, diffuse: 0.14, color: hex('#b87467'), spec: 1.8, priority: 7, soundSpeed: 420 },
  colon_lumen: { echo: 0.115, model: MODEL.BOWEL_GAS, cell: 0.95, elong: 2.0, atten: 1.20, z: 0.08, bgain: 1.48, diffuse: 0.15, color: hex('#aa6b5e'), spec: 1.7, priority: 7, soundSpeed: 420 },
  bladder_lumen: { echo: 0.0003, model: MODEL.FLUID_VISCUS, cell: 1.0, elong: 1.0, atten: 0.02, z: 1.49, bgain: 1.18, diffuse: 0.04, color: hex('#5fbde6'), spec: 3.2, priority: 8, soundSpeed: 1540 },
  // v6.0.0 Waves A-C additions & fixes
  iliocostalis_lumb: { priority: 6 },
  multifidus_lumb: { priority: 7 },
  ductus_deferens: { echo: 0.068, model: MODEL.MUSCLE, cell: 0.55, elong: 5.0, atten: 0.55, z: 1.60, bgain: 0.92, priority: 6 },
  liver_seg_i_caudate: { echo: 0.062, model: MODEL.LIVER, cell: 0.50, elong: 1.2, atten: 0.55, z: 1.65, bgain: 1.06, color: hex('#863529'), priority: 7, soundSpeed: 1570 },
  liver_seg_ii: { echo: 0.062, model: MODEL.LIVER, cell: 0.50, elong: 1.2, atten: 0.55, z: 1.65, bgain: 1.06, color: hex('#8d392d'), priority: 7, soundSpeed: 1570 },
  liver_seg_iii: { echo: 0.062, model: MODEL.LIVER, cell: 0.50, elong: 1.2, atten: 0.55, z: 1.65, bgain: 1.06, color: hex('#923c2f'), priority: 7, soundSpeed: 1570 },
  liver_seg_iv: { echo: 0.062, model: MODEL.LIVER, cell: 0.50, elong: 1.2, atten: 0.55, z: 1.65, bgain: 1.06, color: hex('#88362a'), priority: 7, soundSpeed: 1570 },
  liver_seg_v: { echo: 0.062, model: MODEL.LIVER, cell: 0.50, elong: 1.2, atten: 0.55, z: 1.65, bgain: 1.06, color: hex('#903a2d'), priority: 7, soundSpeed: 1570 },
  liver_seg_vi: { echo: 0.062, model: MODEL.LIVER, cell: 0.50, elong: 1.2, atten: 0.55, z: 1.65, bgain: 1.06, color: hex('#853227'), priority: 7, soundSpeed: 1570 },
  liver_seg_vii: { echo: 0.062, model: MODEL.LIVER, cell: 0.50, elong: 1.2, atten: 0.55, z: 1.65, bgain: 1.06, color: hex('#812f25'), priority: 7, soundSpeed: 1570 },
  liver_seg_viii: { echo: 0.062, model: MODEL.LIVER, cell: 0.50, elong: 1.2, atten: 0.55, z: 1.65, bgain: 1.06, color: hex('#8a372b'), priority: 7, soundSpeed: 1570 },
  myocardium_lv: { echo: 0.048, model: MODEL.MYOCARDIUM, cell: 0.92, elong: 4.8, atten: 0.68, z: 1.68, bgain: 1.32, color: hex('#922a2e'), spec: 3.2, priority: 8, soundSpeed: 1576 },
  myocardium_rv: { echo: 0.048, model: MODEL.MYOCARDIUM, cell: 0.92, elong: 4.8, atten: 0.68, z: 1.68, bgain: 1.32, color: hex('#8c282b'), spec: 3.2, priority: 8, soundSpeed: 1576 },
  myocardium_la: { echo: 0.046, model: MODEL.MYOCARDIUM, cell: 0.90, elong: 4.4, atten: 0.65, z: 1.67, bgain: 1.28, color: hex('#9a3338'), spec: 3.0, priority: 8, soundSpeed: 1576 },
  myocardium_ra: { echo: 0.046, model: MODEL.MYOCARDIUM, cell: 0.90, elong: 4.4, atten: 0.65, z: 1.67, bgain: 1.28, color: hex('#943035'), spec: 3.0, priority: 8, soundSpeed: 1576 },
  interventricular_septum: { echo: 0.050, model: MODEL.MYOCARDIUM, cell: 0.92, elong: 5.0, atten: 0.70, z: 1.69, bgain: 1.35, color: hex('#882529'), spec: 3.2, priority: 9, soundSpeed: 1576 },
  vestibulocochlear_n: { echo: 0.148, model: MODEL.NERVE, cell: 0.42, elong: 14, bgain: 0.94, priority: 9 },
  cochlear_n: { echo: 0.145, model: MODEL.NERVE, cell: 0.42, elong: 14, bgain: 0.92, priority: 9 },
  vestibular_n: { echo: 0.145, model: MODEL.NERVE, cell: 0.42, elong: 14, bgain: 0.92, priority: 9 },
  tympanic_membrane: { echo: 0.24, model: MODEL.FASCIA, bgain: 1.44, z: 1.86, priority: 8 },
  cochlea: { echo: 0.002, model: MODEL.FLUID_VISCUS, cell: 1.0, elong: 1.0, atten: 0.05, z: 1.52, bgain: 1.15, color: hex('#80c4e0'), priority: 7 },
  vestibule_semicircular_canals: { echo: 0.002, model: MODEL.FLUID_VISCUS, cell: 1.0, elong: 1.0, atten: 0.05, z: 1.52, bgain: 1.15, color: hex('#7ebbd8'), priority: 7 },
  zonular_fibres: { echo: 0.18, model: MODEL.FIBROUS, bgain: 1.24, z: 1.72, priority: 6 },
  falx_cerebelli: { echo: 0.22, model: MODEL.FASCIA, bgain: 1.38, z: 1.84, priority: 7 },
  alar_fascia: { echo: 0.21, model: MODEL.FASCIA, bgain: 1.36, z: 1.84, priority: 7 },
  buccopharyngeal_fascia: { echo: 0.20, model: MODEL.FASCIA, bgain: 1.34, z: 1.82, priority: 7 },
  right_lymphatic_duct: { echo: 0.015, model: MODEL.FLUID, atten: 0.05, z: 1.50, priority: 7 },
  thoracic_duct: { echo: 0.015, model: MODEL.FLUID, atten: 0.05, z: 1.50, priority: 7 },
  cisterna_chyli: { echo: 0.012, model: MODEL.FLUID, atten: 0.04, z: 1.50, priority: 7 },
  thoracic_thecal_sac: { model: MODEL.FLUID, echo: 0.0012, atten: 0.05, z: 1.48, bgain: 1.35, color: hex('#73c6ea'), priority: 9 },
  thoracic_spinal_dura: { model: MODEL.FASCIA, echo: 0.26, bgain: 1.48, z: 1.90, priority: 9 },
  thoracic_epidural_fat: { echo: 0.095, model: MODEL.FAT, atten: 0.60, z: 1.44, bgain: 0.88, priority: 6, soundSpeed: 1455 },
  celiac_ganglia: { echo: 0.115, model: MODEL.NODE, cell: 0.55, elong: 1.8, bgain: 1.05, priority: 8 },
  sma_ganglion: { echo: 0.115, model: MODEL.NODE, cell: 0.55, elong: 1.8, bgain: 1.05, priority: 8 },
  sup_hypogastric_plexus: { echo: 0.138, model: MODEL.NERVE, cell: 0.45, elong: 10, bgain: 0.96, priority: 8 },
  inf_hypogastric_plexus: { echo: 0.138, model: MODEL.NERVE, cell: 0.45, elong: 10, bgain: 0.96, priority: 8 },
  esophagus_thoracic_lumen: { echo: 0.095, model: MODEL.BOWEL_GAS, atten: 1.05, z: 0.18, bgain: 1.35, priority: 7, soundSpeed: 420 },
  duodenum_lumen: { echo: 0.100, model: MODEL.BOWEL_GAS, atten: 1.12, z: 0.14, bgain: 1.38, priority: 7, soundSpeed: 420 },
  small_bowel_lumen: { echo: 0.098, model: MODEL.BOWEL_GAS, atten: 1.10, z: 0.14, bgain: 1.36, priority: 7, soundSpeed: 420 },
  cecum_appendix_lumen: { echo: 0.110, model: MODEL.BOWEL_GAS, atten: 1.18, z: 0.10, bgain: 1.44, priority: 7, soundSpeed: 420 },
  sigmoid_lumen: { echo: 0.115, model: MODEL.BOWEL_GAS, atten: 1.20, z: 0.08, bgain: 1.46, priority: 7, soundSpeed: 420 },
  rectum_lumen: { echo: 0.115, model: MODEL.BOWEL_GAS, atten: 1.20, z: 0.08, bgain: 1.46, priority: 7, soundSpeed: 420 },
  retroareolar_mammary_bud: { echo: 0.088, model: MODEL.GLAND, cell: 0.60, elong: 1.8, atten: 0.62, z: 1.56, bgain: 0.96, priority: 6 },
  retromammary_fat: { echo: 0.082, model: MODEL.FAT, atten: 0.58, z: 1.44, bgain: 0.86, priority: 5, soundSpeed: 1455 },
  perineal_membrane: { echo: 0.24, model: MODEL.FASCIA, bgain: 1.45, z: 1.88, priority: 8 },
  alcocks_pudendal_canal: { echo: 0.23, model: MODEL.FASCIA, bgain: 1.42, z: 1.86, priority: 8 },
  internal_spermatic_fascia: { echo: 0.21, model: MODEL.FASCIA, bgain: 1.35, z: 1.82, priority: 7 },
  tunica_vaginalis: { echo: 0.20, model: MODEL.FASCIA, bgain: 1.32, z: 1.82, priority: 7 },
  patellar_tendon: { echo: 0.25, model: MODEL.FIBROUS, cell: 0.32, elong: 12.0, bgain: 1.50, z: 1.90, priority: 9 },
  quadriceps_tendon: { echo: 0.25, model: MODEL.FIBROUS, cell: 0.32, elong: 12.0, bgain: 1.50, z: 1.90, priority: 9 },
  tfcc_disc: { echo: 0.068, model: MODEL.FIBROCART, cell: 0.55, elong: 2.2, atten: 0.42, z: 1.72, bgain: 1.12, priority: 9 },
  atfl: { echo: 0.24, model: MODEL.FIBROUS, cell: 0.34, elong: 10.0, bgain: 1.45, z: 1.88, priority: 9 },
  cfl: { echo: 0.24, model: MODEL.FIBROUS, cell: 0.34, elong: 10.0, bgain: 1.45, z: 1.88, priority: 9 },
  ptfl: { echo: 0.23, model: MODEL.FIBROUS, cell: 0.34, elong: 9.0, bgain: 1.42, z: 1.86, priority: 8 },
  deltoid_lig: { echo: 0.24, model: MODEL.FIBROUS, cell: 0.34, elong: 10.0, bgain: 1.45, z: 1.88, priority: 9 },
  scapholunate_lig: { echo: 0.24, model: MODEL.FIBROUS, cell: 0.34, elong: 9.0, bgain: 1.44, z: 1.88, priority: 9 },
  lunotriquetral_lig: { echo: 0.24, model: MODEL.FIBROUS, cell: 0.34, elong: 9.0, bgain: 1.44, z: 1.88, priority: 9 },
  fds_tendons_2_5: { echo: 0.24, model: MODEL.FIBROUS, cell: 0.32, elong: 12.0, bgain: 1.46, z: 1.90, priority: 8 },
  fdp_tendons_2_5: { echo: 0.24, model: MODEL.FIBROUS, cell: 0.32, elong: 12.0, bgain: 1.46, z: 1.90, priority: 8 },
  annular_pulleys_a1_a5: { echo: 0.22, model: MODEL.FIBROUS, cell: 0.36, elong: 8.0, bgain: 1.38, z: 1.86, priority: 8 },
  extensor_compartments_septa: { echo: 0.22, model: MODEL.FASCIA, cell: 0.36, elong: 8.5, bgain: 1.38, z: 1.86, priority: 7 },
  plantar_plates_pulleys: { echo: 0.22, model: MODEL.FIBROUS, cell: 0.36, elong: 8.0, bgain: 1.38, z: 1.86, priority: 8 },
  nail_plate_hand: { echo: 0.34, model: MODEL.HYALINE, cell: 0.40, elong: 6.0, atten: 0.90, z: 2.10, bgain: 1.55, priority: 8 },
  nail_plate_foot: { echo: 0.34, model: MODEL.HYALINE, cell: 0.40, elong: 6.0, atten: 0.90, z: 2.10, bgain: 1.55, priority: 8 },
};

export interface StructureMeta {
  id: string; name: string; category: string; tris: number;
  center: number[]; min: number[]; max: number[]; note?: string;
  masterId?: string;
  primitiveType?: SonoPrimitiveType;
  vesselKind?: VesselKind;
  sheetThicknessMm?: number;
  sheetAnisotropy?: number;
  continuityId?: string;
  layerRole?: string;
  parentOrganId?: string;
}

export function resolvePrimitiveType(s: Pick<StructureMeta, 'primitiveType'>): SonoPrimitiveType {
  const p = s.primitiveType;
  if (p === 'acoustic_sheet' || p === 'analytic_tube' || p === 'layered_organ' || p === 'volumetric_solid') {
    return p;
  }
  return 'volumetric_solid';
}

export function resolveVesselKind(s: Pick<StructureMeta, 'category' | 'vesselKind'>, t: Pick<Tissue, 'model'>): VesselKind {
  if (s.vesselKind === 'none' || s.vesselKind === 'artery' || s.vesselKind === 'vein') {
    return s.vesselKind;
  }
  if (t.model !== MODEL.BLOOD) return 'none';
  if (s.category === 'artery') return 'artery';
  if (s.category === 'vein') return 'vein';
  return 'none';
}

/** Lossless signed-float16 encoding for integer structure IDs 0..4095 (0..2048 -> +id, 2049..4095 -> -(id-2048)). */
export function encodeHalfFloatId(id: number): number {
  const n = Math.max(0, Math.min(4095, Math.round(id)));
  return n <= 2048 ? n : -(n - 2048);
}

/** Inverse of encodeHalfFloatId (also idempotent on unsigned 0..4095). */
export function decodeHalfFloatId(enc: number): number {
  if (!Number.isFinite(enc)) return 0;
  return enc < -0.25 ? Math.max(0, Math.min(4095, Math.round(2048 - enc))) : Math.max(0, Math.min(4095, Math.round(enc)));
}

function resolveIdOverride(id: string): Partial<Tissue> | undefined {
  if (BY_ID[id]) return BY_ID[id];
  const base = id.replace(/_(l|r)$/, '');
  if (base !== id) {
    if (BY_ID[base]) return BY_ID[base];
    const contra = id.endsWith('_l') ? `${base}_r` : `${base}_l`;
    if (BY_ID[contra]) return BY_ID[contra];
  }
  return undefined;
}

export function tissueFor(s: StructureMeta): Tissue {
  const base = BY_CATEGORY[s.category] ?? BACKGROUND;
  const override = resolveIdOverride(s.id);
  return override ? { ...base, ...override } : { ...base };
}

const RESPIRATORY_EXCURSION_WEIGHTS: Record<string, number> = {
  diaphragm: 1.0,
  diaphragmatic_fascia: 1.0,
  parietal_pleura: 1.0,
  parietal_pleura_l: 1.0,
  pleura_l: 1.0,
  lung_sup: 1.0,
  lung_mid: 1.0,
  lung_inf: 1.0,
  lung_sup_l: 1.0,
  lung_inf_l: 1.0,
  lung_l_sup: 1.0,
  lung_l_inf: 1.0,
  liver: 0.95,
  gallbladder: 0.95,
  bile_duct: 0.90,
  hepatic_portal_v: 0.92,
  hepatic_veins: 0.92,
  spleen: 0.92,
  stomach: 0.85,
  adrenal: 0.80,
  kidney: 0.76,
  renal_sinus: 0.76,
  renal_pelvis: 0.76,
  perirenal_fascia: 0.76,
  pancreas: 0.55,
  pancreatic_duct: 0.55,
  duodenum: 0.50,
  transverse_colon: 0.40,
  pericardium: 0.35,
  myocardium: 0.35,
  heart_ra: 0.35,
  heart_rv: 0.35,
  heart_la: 0.35,
  heart_lv: 0.35,
};

export function getRespiratoryExcursionWeight(id: string, category?: string): number {
  const norm = id.trim().toLowerCase();
  const base = norm.replace(/_(l|r)$/, '');
  if (norm in RESPIRATORY_EXCURSION_WEIGHTS) return RESPIRATORY_EXCURSION_WEIGHTS[norm];
  if (base in RESPIRATORY_EXCURSION_WEIGHTS) return RESPIRATORY_EXCURSION_WEIGHTS[base];
  if (
    norm.startsWith('lung_') ||
    norm.startsWith('pleura') ||
    norm.startsWith('kidney_') ||
    norm.startsWith('adrenal_') ||
    norm.startsWith('renal_sinus') ||
    norm.startsWith('renal_pelvis') ||
    norm.startsWith('perirenal_fascia')
  ) {
    if (norm.startsWith('lung_') || norm.startsWith('pleura')) return 1.0;
    if (norm.startsWith('adrenal_')) return 0.80;
    return 0.76;
  }
  const cat = category?.trim().toLowerCase();
  if (cat === 'lung' || cat === 'pleura') return 1.0;
  return 0.0;
}

export function isRespiratoryMobileStructure(id: string, category?: string): boolean {
  return getRespiratoryExcursionWeight(id, category) > 0;
}

export function getStructureAcousticModel(s: StructureMeta): number {
  return tissueFor(s).model;
}

export function cloneTissueTable(src: ArrayLike<number>): Float32Array {
  const dst = new Float32Array(TISSUE_TABLE_FLOATS);
  const n = Math.min(src.length, TISSUE_TABLE_FLOATS);
  for (let i = 0; i < n; i++) dst[i] = src[i];
  return dst;
}

/** Deterministic 64-bit FNV-1a hash over IEEE-754 bit words of a packed tissue table. */
export function hashTissueTable(data: Float32Array): string {
  const FNV64_OFFSET = 0xcbf29ce484222325n;
  const FNV64_PRIME = 0x100000001b3n;
  const MASK64 = 0xffffffffffffffffn;
  const words = new Uint32Array(data.buffer, data.byteOffset, Math.floor(data.byteLength / 4));
  let h = FNV64_OFFSET;
  for (let i = 0; i < words.length; i++) {
    const w = words[i] === 0x80000000 ? 0 : words[i];
    h ^= BigInt(w & 0xff);
    h = (h * FNV64_PRIME) & MASK64;
    h ^= BigInt((w >>> 8) & 0xff);
    h = (h * FNV64_PRIME) & MASK64;
    h ^= BigInt((w >>> 16) & 0xff);
    h = (h * FNV64_PRIME) & MASK64;
    h ^= BigInt((w >>> 24) & 0xff);
    h = (h * FNV64_PRIME) & MASK64;
  }
  return `fnv1a64:${h.toString(16).padStart(16, '0')}`;
}

/** Pack tissues into a fresh independent float data texture buffer: width = 4096 ids, 5 rows (RGBA each). */
export function buildTissueTable(structs: readonly StructureMeta[]): Float32Array {
  const W = TISSUE_TABLE_W;
  const data = new Float32Array(TISSUE_TABLE_FLOATS);
  const put = (
    id: number,
    t: Tissue,
    c: readonly number[],
    meta?: StructureMeta,
  ) => {
    if (id < 0 || id >= W) return;
    const r = (row: number, a: number, b: number, cc: number, d: number) => {
      const o = (row * W + id) * 4;
      data[o] = a; data[o + 1] = b; data[o + 2] = cc; data[o + 3] = d;
    };
    r(0, t.echo, t.model, t.cell, t.elong);
    r(1, t.atten, t.z, t.bgain, t.diffuse);
    r(2, t.color[0], t.color[1], t.color[2], t.spec);
    r(3, c[0] ?? 0, c[1] ?? 0, c[2] ?? 0, t.priority);
    const prim = meta ? resolvePrimitiveType(meta) : 'volumetric_solid';
    const vKind = meta ? resolveVesselKind(meta, t) : 'none';
    const thicknessMm = (meta && typeof meta.sheetThicknessMm === 'number' && Number.isFinite(meta.sheetThicknessMm))
      ? meta.sheetThicknessMm
      : 0.25;
    const anisotropy = (meta && typeof meta.sheetAnisotropy === 'number' && Number.isFinite(meta.sheetAnisotropy))
      ? meta.sheetAnisotropy
      : 0.80;
    r(4, PRIMITIVE_CODE_LUT[prim], VESSEL_KIND_CODE_LUT[vKind], thicknessMm, anisotropy);
  };
  put(0, BACKGROUND, [0, 0, 0]);
  for (let i = 0; i < structs.length; i++) {
    const s = structs[i];
    put(i + 1, tissueFor(s), s.center, s);
  }
  return data;
}

export interface ImmutableTissueTable {
  readonly data: Readonly<Float32Array>;
  readonly hash: string;
  readonly structureCount: number;
  readonly width: number;
  readonly rows: number;
  cloneData(): Float32Array;
  verifyIntegrity(): boolean;
  equals(other: ImmutableTissueTable | Float32Array): boolean;
}

export function buildImmutableTissueTable(structs: readonly StructureMeta[]): ImmutableTissueTable {
  const snapshot = buildTissueTable(structs);
  const exposed = cloneTissueTable(snapshot);
  const hash = hashTissueTable(snapshot);
  const structureCount = structs.length;

  const tbl: ImmutableTissueTable = {
    data: exposed,
    hash,
    structureCount,
    width: TISSUE_TABLE_W,
    rows: TISSUE_TABLE_ROWS,
    cloneData() {
      return cloneTissueTable(snapshot);
    },
    verifyIntegrity() {
      return hashTissueTable(exposed) === hash;
    },
    equals(other) {
      const buf = other instanceof Float32Array ? other : other.data;
      if (buf.length !== snapshot.length) return false;
      for (let i = 0; i < snapshot.length; i++) {
        if (buf[i] !== snapshot[i]) return false;
      }
      return true;
    },
  };
  return Object.freeze(tbl);
}
