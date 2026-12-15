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

export const MODEL = {
  FAT: 0, MUSCLE: 1, FIBROUS: 2, NERVE: 3, BLOOD: 4, BONE: 5, HYALINE: 6, FIBROCART: 7, FLUID: 8, NODE: 9,
  LUNG: 10, AIRWAY: 11, GLAND: 12, ROOT: 13, FASCIA: 14,
} as const;

export const TISSUE_TABLE_W = 1024;
export const TISSUE_TABLE_ROWS = 4;
export const TISSUE_TABLE_FLOATS = TISSUE_TABLE_W * TISSUE_TABLE_ROWS * 4;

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
  muscle:    { echo: 0.026, model: MODEL.MUSCLE, cell: 1.35, elong: 5.5, atten: 0.76, z: 1.68, bgain: 0.85, diffuse: 0.04, color: hex('#b8473f'), spec: 3.4, priority: 3, soundSpeed: 1580 },
  bone:      { echo: 0.15, model: MODEL.BONE, cell: 1.5, elong: 1, atten: 22.0, z: 7.8, bgain: 1.75, diffuse: 0.05, color: hex('#efe5cf'), spec: 1.8, priority: 5, soundSpeed: 3200 },
  cartilage: { echo: 0.026, model: MODEL.HYALINE, cell: 1, elong: 1, atten: 0.85, z: 1.74, bgain: 1.25, diffuse: 0.14, color: hex('#a9d2e6'), spec: 2.0, priority: 2, soundSpeed: 1660 },
  labrum:    { echo: 0.24, model: MODEL.FIBROCART, cell: 0.5, elong: 2, atten: 1.1, z: 1.84, bgain: 1.35, diffuse: 0.20, color: hex('#d3e6ee'), spec: 2.0, priority: 6, soundSpeed: 1640 },
  capsule:   { echo: 0.24, model: MODEL.FIBROUS, cell: 0.45, elong: 8, atten: 1.25, z: 1.88, bgain: 1.35, diffuse: 0.07, color: hex('#e2dccd'), spec: 2.8, priority: 5, soundSpeed: 1630 },
  ligament:  { echo: 0.24, model: MODEL.FIBROUS, cell: 0.42, elong: 9, atten: 1.25, z: 1.88, bgain: 1.35, diffuse: 0.07, color: hex('#ddd5c2'), spec: 2.8, priority: 3, soundSpeed: 1630 },
  fascia:    { echo: 0.21, model: MODEL.FASCIA, cell: 0.42, elong: 6, atten: 0.95, z: 1.86, bgain: 1.35, diffuse: 0.06, color: hex('#e9eef3'), spec: 3.0, priority: 3, soundSpeed: 1620 },
  pleura:    { echo: 0.26, model: MODEL.FIBROUS, cell: 0.36, elong: 10, atten: 1.00, z: 1.90, bgain: 1.65, diffuse: 0.12, color: hex('#9ee6ff'), spec: 1.8, priority: 8, soundSpeed: 1620 },
  lung:      { echo: 0.004, model: MODEL.LUNG, cell: 1.5, elong: 1, atten: 0.70, z: 0.025, bgain: 1.50, diffuse: 0.06, color: hex('#d996ad'), spec: 1.6, priority: 6, soundSpeed: 650 },
  airway:    { echo: 0.004, model: MODEL.AIRWAY, cell: 1.4, elong: 1, atten: 4.0, z: 0.030, bgain: 1.50, diffuse: 0.08, color: hex('#9bc7e6'), spec: 1.6, priority: 6, soundSpeed: 343 },
  gland:     { echo: 0.076, model: MODEL.GLAND, cell: 0.35, elong: 1.1, atten: 0.65, z: 1.66, bgain: 0.95, diffuse: 0.06, color: hex('#d67a72'), spec: 2.8, priority: 6, soundSpeed: 1560 },
  bursa:     { echo: 0.0012, model: MODEL.FLUID, cell: 1, elong: 1, atten: 0.05, z: 1.48, bgain: 1.05, diffuse: 0.08, color: hex('#8fd0ea'), spec: 2.4, priority: 2, soundSpeed: 1480 },
  artery:    { echo: 0.0003, model: MODEL.BLOOD, cell: 1, elong: 1, atten: 0.05, z: 1.58, bgain: 1.35, diffuse: 0.015, color: hex('#c62f2b'), spec: 4.2, priority: 6, soundSpeed: 1575 },
  vein:      { echo: 0.0003, model: MODEL.BLOOD, cell: 1, elong: 1, atten: 0.05, z: 1.55, bgain: 1.05, diffuse: 0.015, color: hex('#3557a8'), spec: 4.2, priority: 6, soundSpeed: 1575 },
  nerve:     { echo: 0.176, model: MODEL.NERVE, cell: 0.50, elong: 14, atten: 0.85, z: 1.68, bgain: 1.15, diffuse: 0.14, color: hex('#f2cd38'), spec: 2.4, priority: 7, soundSpeed: 1560 },
  articular_nerve: { echo: 0.135, model: MODEL.NERVE, cell: 0.44, elong: 14, atten: 0.80, z: 1.65, bgain: 0.85, diffuse: 0.10, color: hex('#2fd08a'), spec: 2.4, priority: 8, soundSpeed: 1555 },
  node:      { echo: 0.022, model: MODEL.NODE, cell: 1.2, elong: 1, atten: 0.65, z: 1.61, bgain: 0.95, diffuse: 0.06, color: hex('#c9a4c4'), spec: 2.8, priority: 4, soundSpeed: 1550 },
  skin:      { echo: 0.15, model: MODEL.FIBROUS, cell: 0.4, elong: 3, atten: 0.9, z: 1.62, bgain: 1.1, diffuse: 0.20, color: hex('#e8c4ad'), spec: 1.6, priority: 0, soundSpeed: 1590 },
};

// Per-structure overrides (true anatomical fascicle sizes & clinical acoustic hierarchy)
export const BY_ID: Record<string, Partial<Tissue>> = {
  // Hip & Pelvis
  it_tract: { echo: 0.26, bgain: 1.60 },
  fascia_lata: { echo: 0.23, bgain: 1.50, z: 1.86 },
  fascia_iliaca: { echo: 0.24, bgain: 1.55, z: 1.88 },
  inguinal_lig: { echo: 0.26, cell: 0.38 },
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
  prevert_fascia: { echo: 0.21, bgain: 1.40, z: 1.82, priority: 6 },
  inv_cerv_fascia: { echo: 0.18, bgain: 1.30, z: 1.78, priority: 5 },
  clavipect_fascia: { echo: 0.22, bgain: 1.45, z: 1.84, priority: 6 },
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
  omohyoid: { priority: 5 },
  sternothyroid: { priority: 5 },
  sternohyoid: { priority: 5 },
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
  // Thorax & Abdomen
  lung_inf: { priority: 7 },
  liver: { echo: 0.092, model: MODEL.GLAND, cell: 0.38, elong: 1.1, atten: 0.60, z: 1.66, bgain: 1.25, color: hex('#9e4b45'), priority: 7 },
  kidney: { echo: 0.068, model: MODEL.GLAND, cell: 0.42, elong: 1.1, atten: 0.65, z: 1.64, bgain: 1.30, color: hex('#a6544e'), priority: 7 },
  ant_rectus_sheath: { echo: 0.25, model: MODEL.FASCIA, bgain: 1.60, z: 1.88, priority: 8 },
  post_rectus_sheath: { echo: 0.26, model: MODEL.FASCIA, bgain: 1.65, z: 1.90, priority: 9 },
  peritoneum: { echo: 0.25, model: MODEL.FASCIA, bgain: 1.60, z: 1.86, priority: 8 },
  transversalis_fascia: { echo: 0.22, model: MODEL.FASCIA, bgain: 1.45, z: 1.84, priority: 7 },
  linea_alba: { echo: 0.28, model: MODEL.FASCIA, bgain: 1.70, z: 1.92, priority: 8 },
  tlf_ant: { echo: 0.23, model: MODEL.FASCIA, bgain: 1.50, z: 1.86, priority: 7 },
  tlf_mid: { echo: 0.25, model: MODEL.FASCIA, bgain: 1.55, z: 1.88, priority: 7 },
  tlf_post: { echo: 0.26, model: MODEL.FASCIA, bgain: 1.65, z: 1.90, priority: 7 },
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
  spinal_dura: { model: MODEL.FASCIA, echo: 0.27, bgain: 1.65, z: 1.90, diffuse: 0.18, color: hex('#d9eef8'), priority: 9 },
  lig_flavum: { echo: 0.26, bgain: 1.60, z: 1.90, priority: 9 },
  sacrococcygeal_lig: { echo: 0.26, bgain: 1.60, z: 1.90, priority: 9 },
  post_si_lig: { echo: 0.24, bgain: 1.55, z: 1.88, priority: 8 },
  inteross_si_lig: { echo: 0.23, bgain: 1.50, z: 1.86, priority: 8 },
  l4_medial_branch: { echo: 0.148, cell: 0.44, elong: 14, bgain: 0.92, priority: 10 },
  l5_dorsal_ramus: { echo: 0.148, cell: 0.44, elong: 14, bgain: 0.92, priority: 10 },
  cauda_equina: { model: MODEL.NERVE, echo: 0.175, cell: 0.48, elong: 14, bgain: 1.15, priority: 9 },
  sacrum: { priority: 9 },
  ilium_r: { priority: 8 },
  l4: { priority: 8 },
  l5: { priority: 8 },
  multifidus_r: { priority: 7 },
  // Lower Limb
  vasoadductor_mem: { echo: 0.26, model: MODEL.FASCIA, bgain: 1.60, z: 1.88, priority: 9 },
  vl_paraneural: { echo: 0.25, model: MODEL.FASCIA, bgain: 1.55, z: 1.86, priority: 9 },
  flexor_ret: { echo: 0.25, model: MODEL.FASCIA, bgain: 1.55, z: 1.86, priority: 9 },
  sup_ext_ret: { echo: 0.24, model: MODEL.FASCIA, bgain: 1.50, z: 1.84, priority: 8 },
  inf_ext_ret: { echo: 0.24, model: MODEL.FASCIA, bgain: 1.50, z: 1.84, priority: 8 },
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
  s1_s3_lat_branches: { echo: 0.148, model: MODEL.NERVE, cell: 0.44, elong: 14, bgain: 0.92, priority: 10 },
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
  c1_atlas: { priority: 9 },
  c2_axis: { priority: 9 },
  parotid_gland: { echo: 0.105, model: MODEL.GLAND, cell: 0.34, elong: 1.1, atten: 0.58, z: 1.66, bgain: 1.25, color: hex('#df8d84'), priority: 9 },
  submand_gland: { echo: 0.102, model: MODEL.GLAND, cell: 0.34, elong: 1.1, atten: 0.58, z: 1.66, bgain: 1.25, color: hex('#da8278'), priority: 9 },
  sublingual_gland: { echo: 0.095, model: MODEL.GLAND, cell: 0.36, elong: 1.1, atten: 0.60, z: 1.65, bgain: 1.18, color: hex('#d67a72'), priority: 8 },
  tmj_disc: { echo: 0.24, model: MODEL.FIBROCART, cell: 0.45, elong: 2.0, atten: 1.05, z: 1.84, bgain: 1.45, diffuse: 0.18, color: hex('#a9d2e6'), spec: 2.0, priority: 9 },
  tmj_capsule: { echo: 0.25, model: MODEL.FIBROUS, bgain: 1.50, z: 1.88, priority: 8 },
  masseteric_fascia: { echo: 0.24, model: MODEL.FASCIA, bgain: 1.55, z: 1.86, priority: 7 },
  temp_fascia_sup: { echo: 0.24, model: MODEL.FASCIA, bgain: 1.55, z: 1.86, priority: 7 },
  deep_temp_fascia: { echo: 0.25, model: MODEL.FASCIA, bgain: 1.60, z: 1.88, priority: 7 },
  smas_fascia: { echo: 0.25, model: MODEL.FASCIA, bgain: 1.60, z: 1.88, priority: 8 },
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
  masseter_sup: { priority: 7 }, temporalis: { priority: 7 }, lat_pterygoid_inf: { priority: 7 },
  med_pterygoid: { priority: 6 }, mylohyoid: { priority: 6 }, digastric_ant: { priority: 6 },
  // v5.0 Recovered Neurovascular, Ductal, Fascial & Retinacular Structures
  parotid_duct: { echo: 0.0025, model: MODEL.FLUID, cell: 0.4, elong: 1.0, atten: 0.08, z: 1.50, bgain: 1.25, diffuse: 0.04, color: hex('#7bc8d9'), spec: 3.0, priority: 9, soundSpeed: 1490 },
  suboccipital_fascia: { echo: 0.23, model: MODEL.FASCIA, cell: 0.40, elong: 7.0, atten: 0.92, z: 1.86, bgain: 1.58, diffuse: 0.05, priority: 9 },
  epicranial_aponeurosis: { echo: 0.25, model: MODEL.FASCIA, cell: 0.40, elong: 8.0, bgain: 1.60, z: 1.88, priority: 8 },
  lat_im_septum_arm: { model: MODEL.FASCIA, bgain: 1.50, priority: 7 },
  med_im_septum_arm: { model: MODEL.FASCIA, bgain: 1.50, priority: 7 },
  ant_im_septum_leg: { model: MODEL.FASCIA, bgain: 1.50, priority: 7 },
  post_im_septum_leg: { model: MODEL.FASCIA, bgain: 1.50, priority: 7 },
  intermuscular_septum_lumbar_r: { model: MODEL.FASCIA, bgain: 1.48, priority: 7 },
  lat_patellar_ret: { model: MODEL.FASCIA, bgain: 1.55, priority: 7 },
  med_patellar_ret: { model: MODEL.FASCIA, bgain: 1.55, priority: 7 },
  sup_fibular_ret: { model: MODEL.FASCIA, bgain: 1.55, priority: 7 },
  inf_fibular_ret: { model: MODEL.FASCIA, bgain: 1.55, priority: 7 },
  ext_intercostal_mem: { model: MODEL.FASCIA, bgain: 1.45, priority: 6 },
  int_intercostal_mem: { model: MODEL.FASCIA, bgain: 1.45, priority: 6 },
  diaphragmatic_fascia: { model: MODEL.FASCIA, bgain: 1.52, priority: 7 },
  oblique_popliteal_lig: { priority: 6 },
  third_occipital_n: { echo: 0.165, cell: 0.44, elong: 14, bgain: 1.08, priority: 10 },
  mylohyoid_n: { echo: 0.155, cell: 0.42, elong: 14, bgain: 0.96, priority: 9 },
  l1_medial_branch: { echo: 0.148, model: MODEL.NERVE, cell: 0.44, elong: 14, bgain: 0.92, priority: 10 },
  axillary_musc_n: { echo: 0.155, cell: 0.42, elong: 14, bgain: 0.95, priority: 8 },
  inf_lat_brach_cut_n: { echo: 0.145, cell: 0.40, elong: 14, bgain: 0.90, priority: 8 },
  symp_nerves: { echo: 0.148, cell: 0.42, elong: 14, bgain: 0.92, priority: 8 },
  pfcn_ant_root: { echo: 0.156, cell: 0.42, elong: 14, bgain: 0.96, priority: 8 },
  pfcn_post_root: { echo: 0.156, cell: 0.42, elong: 14, bgain: 0.96, priority: 8 },
  trans_facial_a: { priority: 9 }, angular_a: { priority: 8 }, angular_v: { priority: 8 },
  common_facial_v: { priority: 8 }, occipital_v: { priority: 7 },
  submental_a: { priority: 8 }, submental_v: { priority: 7 },
  retromandibular_ant_v: { priority: 8 }, retromandibular_post_v: { priority: 8 },
  trans_cerv_deep_a: { priority: 9 }, trans_cerv_sup_a: { priority: 9 }, deep_cervical_a: { priority: 8 },
  subscapular_a: { priority: 8 }, subscapular_v: { priority: 8 }, achv: { priority: 7 },
  sup_intercostal_v: { priority: 7 }, musculophrenic_a: { priority: 7 }, musculophrenic_v: { priority: 7 },
  lumbar_a: { priority: 7 }, lumbar_v: { priority: 7 }, asc_lumbar_v: { priority: 7 },
  lat_sacral_v: { priority: 7 }, iliolumbar_lumbar_a: { priority: 7 }, iliolumbar_spinal_a: { priority: 7 },
  iia_ant: { priority: 7 }, iia_post: { priority: 7 }, genicular_v: { priority: 7 },
  semispinalis_colli: { priority: 6 }, semispinalis_thoracis: { priority: 6 },
};

export interface StructureMeta {
  id: string; name: string; category: string; tris: number;
  center: number[]; min: number[]; max: number[]; note?: string;
}

export function tissueFor(s: StructureMeta): Tissue {
  const base = BY_CATEGORY[s.category] ?? BACKGROUND;
  return { ...base, ...(BY_ID[s.id] ?? {}) };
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

/** Pack tissues into a fresh independent float data texture buffer: width = 1024 ids, 4 rows (RGBA each). */
export function buildTissueTable(structs: readonly StructureMeta[]): Float32Array {
  const W = TISSUE_TABLE_W;
  const data = new Float32Array(TISSUE_TABLE_FLOATS);
  const put = (id: number, t: Tissue, c: readonly number[]) => {
    if (id < 0 || id >= W) return;
    const r = (row: number, a: number, b: number, cc: number, d: number) => {
      const o = (row * W + id) * 4;
      data[o] = a; data[o + 1] = b; data[o + 2] = cc; data[o + 3] = d;
    };
    r(0, t.echo, t.model, t.cell, t.elong);
    r(1, t.atten, t.z, t.bgain, t.diffuse);
    r(2, t.color[0], t.color[1], t.color[2], t.spec);
    r(3, c[0] ?? 0, c[1] ?? 0, c[2] ?? 0, t.priority);
  };
  put(0, BACKGROUND, [0, 0, 0]);
  for (let i = 0; i < structs.length; i++) {
    const s = structs[i];
    put(i + 1, tissueFor(s), s.center);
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
