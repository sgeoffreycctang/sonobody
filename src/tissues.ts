// Acoustic + illustration tissue model shared by the ultrasound simulator and the ANATOMY view.
// Values are literature-informed (impedance in MRayl, attenuation in dB/cm/MHz) and then tuned
// visually against clinical hip sonograms.

export const MODEL = {
  FAT: 0, MUSCLE: 1, FIBROUS: 2, NERVE: 3, BLOOD: 4, BONE: 5, HYALINE: 6, FIBROCART: 7, FLUID: 8, NODE: 9,
  LUNG: 10, AIRWAY: 11, GLAND: 12, ROOT: 13, FASCIA: 14,
} as const;

export const TISSUE_TABLE_W = 1024;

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
}

const hex = (h: string): [number, number, number] => {
  const n = parseInt(h.slice(1), 16);
  return [((n >> 16) & 255) / 255, ((n >> 8) & 255) / 255, (n & 255) / 255];
};

export const BACKGROUND: Tissue = {
  // loose areolar + inter-fascial connective tissue filling inter-structure spaces
  echo: 0.082, model: MODEL.FAT, cell: 2.2, elong: 1.6, atten: 0.72, z: 1.58, bgain: 0.75, diffuse: 0.12,
  color: hex('#f2dfa6'), spec: 2.0, priority: 0,
};

const BY_CATEGORY: Record<string, Tissue> = {
  muscle:    { echo: 0.130, model: MODEL.MUSCLE, cell: 1.25, elong: 4.8, atten: 0.80, z: 1.68, bgain: 1.55, diffuse: 0.16, color: hex('#b8473f'), spec: 2.2, priority: 3 },
  bone:      { echo: 1.85, model: MODEL.BONE, cell: 1.6, elong: 1, atten: 22.0, z: 7.8, bgain: 2.6, diffuse: 0.42, color: hex('#efe5cf'), spec: 1.2, priority: 5 },
  cartilage: { echo: 0.045, model: MODEL.HYALINE, cell: 1, elong: 1, atten: 0.85, z: 1.76, bgain: 1.55, diffuse: 0.20, color: hex('#a9d2e6'), spec: 1.8, priority: 2 },
  labrum:    { echo: 0.38, model: MODEL.FIBROCART, cell: 0.5, elong: 2, atten: 1.1, z: 1.84, bgain: 1.4, diffuse: 0.30, color: hex('#d3e6ee'), spec: 1.8, priority: 6 },
  capsule:   { echo: 0.34, model: MODEL.FIBROUS, cell: 0.45, elong: 8, atten: 1.25, z: 1.88, bgain: 2.1, diffuse: 0.24, color: hex('#e2dccd'), spec: 2.2, priority: 5 },
  ligament:  { echo: 0.36, model: MODEL.FIBROUS, cell: 0.42, elong: 9, atten: 1.25, z: 1.88, bgain: 2.1, diffuse: 0.24, color: hex('#ddd5c2'), spec: 2.2, priority: 3 },
  fascia:    { echo: 0.42, model: MODEL.FASCIA, cell: 0.45, elong: 5, atten: 0.95, z: 1.76, bgain: 1.15, diffuse: 0.28, color: hex('#e9eef3'), spec: 1.8, priority: 3 },
  pleura:    { echo: 0.92, model: MODEL.FIBROUS, cell: 0.36, elong: 10, atten: 1.20, z: 2.45, bgain: 3.8, diffuse: 0.38, color: hex('#9ee6ff'), spec: 1.5, priority: 8 },
  lung:      { echo: 0.34, model: MODEL.LUNG, cell: 1.5, elong: 1, atten: 3.8, z: 0.22, bgain: 3.4, diffuse: 0.42, color: hex('#d996ad'), spec: 1.4, priority: 6 },
  airway:    { echo: 0.22, model: MODEL.AIRWAY, cell: 1.4, elong: 1, atten: 5.2, z: 0.20, bgain: 3.6, diffuse: 0.34, color: hex('#9bc7e6'), spec: 1.6, priority: 6 },
  gland:     { echo: 0.105, model: MODEL.GLAND, cell: 0.35, elong: 1.1, atten: 0.65, z: 1.65, bgain: 1.45, diffuse: 0.18, color: hex('#d67a72'), spec: 2.0, priority: 6 },
  bursa:     { echo: 0.002, model: MODEL.FLUID, cell: 1, elong: 1, atten: 0.05, z: 1.50, bgain: 0.8, diffuse: 0.12, color: hex('#8fd0ea'), spec: 2.2, priority: 2 },
  artery:    { echo: 0.0004, model: MODEL.BLOOD, cell: 1, elong: 1, atten: 0.05, z: 1.60, bgain: 2.95, diffuse: 0.025, color: hex('#c62f2b'), spec: 3.6, priority: 6 },
  vein:      { echo: 0.0004, model: MODEL.BLOOD, cell: 1, elong: 1, atten: 0.05, z: 1.59, bgain: 2.25, diffuse: 0.025, color: hex('#3557a8'), spec: 3.6, priority: 6 },
  nerve:     { echo: 0.32, model: MODEL.NERVE, cell: 1.35, elong: 14, atten: 0.85, z: 1.66, bgain: 0.85, diffuse: 0.42, color: hex('#f2cd38'), spec: 1.4, priority: 7 },
  articular_nerve: { echo: 0.082, model: MODEL.FAT, cell: 2.2, elong: 1.6, atten: 0.72, z: 1.58, bgain: 0.0, diffuse: 0.0, color: hex('#2fd08a'), spec: 2.0, priority: 8 },
  node:      { echo: 0.052, model: MODEL.NODE, cell: 1.2, elong: 1, atten: 0.65, z: 1.61, bgain: 1.35, diffuse: 0.14, color: hex('#c9a4c4'), spec: 2.2, priority: 4 },
  skin:      { echo: 0.22, model: MODEL.FIBROUS, cell: 0.4, elong: 3, atten: 0.9, z: 1.68, bgain: 1.1, diffuse: 0.30, color: hex('#e8c4ad'), spec: 1.4, priority: 0 },
};

// Per-structure overrides (thicker/brighter/specific microstructure)
const BY_ID: Record<string, Partial<Tissue>> = {
  // Hip & Pelvis
  it_tract: { echo: 0.46, bgain: 2.5 },
  fascia_lata: { echo: 0.48, bgain: 1.35, z: 1.80 },
  fascia_iliaca: { echo: 0.52, bgain: 1.45, z: 1.82 },
  inguinal_lig: { echo: 0.40, cell: 0.38 },
  psoas_tendon: { echo: 0.54, cell: 0.32, elong: 12, bgain: 2.55, z: 1.96, diffuse: 0.22, color: hex('#f6f1e4'), priority: 7 },
  fn: { echo: 0.35, cell: 1.40, elong: 14, priority: 9 },
  sciatic: { echo: 0.35, cell: 1.55, elong: 14, priority: 9 },
  fa: { priority: 8 }, fv: { priority: 8 }, dcia: { priority: 7 },
  psoas: { priority: 4 }, iliacus: { priority: 4 }, pectineus: { priority: 4 },
  sartorius: { priority: 4 }, rectus_fem: { priority: 4 },
  int_oblique: { priority: 4 }, ext_oblique: { priority: 4 }, qf: { priority: 4 }, obt_ext: { priority: 4 },
  piriformis: { priority: 5 }, glut_med: { priority: 4 }, glut_min: { priority: 4 }, isflig: { priority: 5 },
  glut_max: { cell: 1.4, priority: 4 },
  ln_sl: { echo: 0.055 }, ln_sm: { echo: 0.055 }, ln_inf: { echo: 0.055 },
  // Neck, Brachial Plexus & Shoulder
  parietal_pleura: { echo: 0.98, bgain: 3.9, priority: 9 },
  prevert_fascia: { echo: 0.44, bgain: 1.20, z: 1.77, priority: 6 },
  inv_cerv_fascia: { echo: 0.36, bgain: 1.08, z: 1.74, priority: 5 },
  clavipect_fascia: { echo: 0.44, bgain: 1.20, z: 1.77, priority: 6 },
  bp_c5: { model: MODEL.ROOT, echo: 0.125, cell: 2.1, elong: 14, bgain: 0.85, z: 1.66, diffuse: 0.45, priority: 10 },
  bp_c6: { model: MODEL.ROOT, echo: 0.125, cell: 2.1, elong: 14, bgain: 0.85, z: 1.66, diffuse: 0.45, priority: 10 },
  bp_c7: { model: MODEL.ROOT, echo: 0.125, cell: 2.1, elong: 14, bgain: 0.85, z: 1.66, diffuse: 0.45, priority: 10 },
  bp_sup_trunk: { model: MODEL.NERVE, echo: 0.30, cell: 1.65, elong: 14, bgain: 0.85, z: 1.66, diffuse: 0.45, priority: 10 },
  bp_mid_trunk: { model: MODEL.NERVE, echo: 0.30, cell: 1.65, elong: 14, bgain: 0.85, z: 1.66, diffuse: 0.45, priority: 9 },
  bp_inf_trunk: { model: MODEL.NERVE, echo: 0.30, cell: 1.65, elong: 14, bgain: 0.85, z: 1.66, diffuse: 0.45, priority: 9 },
  bp_ant_div_sup: { model: MODEL.NERVE, echo: 0.30, cell: 1.55, elong: 14, bgain: 0.85, z: 1.66, diffuse: 0.45, priority: 8 },
  bp_ant_div_mid: { model: MODEL.NERVE, echo: 0.30, cell: 1.55, elong: 14, bgain: 0.85, z: 1.66, diffuse: 0.45, priority: 8 },
  bp_ant_div_inf: { model: MODEL.NERVE, echo: 0.30, cell: 1.55, elong: 14, bgain: 0.85, z: 1.66, diffuse: 0.45, priority: 8 },
  bp_post_div_sup: { model: MODEL.NERVE, echo: 0.30, cell: 1.55, elong: 14, bgain: 0.85, z: 1.66, diffuse: 0.45, priority: 8 },
  bp_post_div_mid: { model: MODEL.NERVE, echo: 0.30, cell: 1.55, elong: 14, bgain: 0.85, z: 1.66, diffuse: 0.45, priority: 8 },
  bp_post_div_inf: { model: MODEL.NERVE, echo: 0.30, cell: 1.55, elong: 14, bgain: 0.85, z: 1.66, diffuse: 0.45, priority: 8 },
  bp_lat_cord: { echo: 0.33, cell: 1.40, elong: 14, priority: 10 },
  bp_post_cord: { echo: 0.33, cell: 1.40, elong: 14, priority: 10 },
  bp_med_cord: { echo: 0.33, cell: 1.40, elong: 14, priority: 10 },
  phrenic_n: { model: MODEL.ROOT, echo: 0.115, cell: 1.6, elong: 14, bgain: 0.85, z: 1.66, diffuse: 0.45, priority: 9 },
  scp_n: { echo: 0.30, cell: 1.10, elong: 14, priority: 9 },
  vagus_n: { echo: 0.28, cell: 1.10, elong: 14, bgain: 0.90, priority: 7 },
  suprascap_n: { echo: 0.32, cell: 1.25, elong: 14, priority: 10 },
  median_n: { echo: 0.33, cell: 1.30, elong: 14, priority: 9 },
  ulnar_n: { echo: 0.33, cell: 1.30, elong: 14, priority: 9 },
  radial_n: { echo: 0.33, cell: 1.30, elong: 14, priority: 9 },
  mcn: { echo: 0.34, cell: 1.30, elong: 14, priority: 10 },
  axillary_n: { echo: 0.32, cell: 1.25, elong: 14, priority: 9 },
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
  thyroid_gland: { priority: 8 },
  trachea: { priority: 7 },
  ln_ijv: { priority: 7 },
  ln_jug_inf: { priority: 6 },
  ln_jug_sup: { priority: 6 },
  lung_sup: { priority: 7 },
  // Thorax & Abdomen
  lung_inf: { priority: 7 },
  liver: { echo: 0.145, model: MODEL.GLAND, cell: 0.38, elong: 1.1, atten: 0.60, z: 1.65, bgain: 1.5, color: hex('#9e4b45'), priority: 7 },
  kidney: { echo: 0.095, model: MODEL.GLAND, cell: 0.42, elong: 1.1, atten: 0.65, z: 1.64, bgain: 1.6, color: hex('#a6544e'), priority: 7 },
  ant_rectus_sheath: { echo: 0.54, model: MODEL.FASCIA, bgain: 1.75, z: 1.84, priority: 8 },
  post_rectus_sheath: { echo: 0.56, model: MODEL.FASCIA, bgain: 1.85, z: 1.86, priority: 9 },
  peritoneum: { echo: 0.54, model: MODEL.FASCIA, bgain: 1.70, z: 1.82, priority: 8 },
  transversalis_fascia: { echo: 0.48, model: MODEL.FASCIA, bgain: 1.45, z: 1.80, priority: 7 },
  linea_alba: { echo: 0.58, model: MODEL.FASCIA, bgain: 1.95, z: 1.88, priority: 8 },
  tlf_ant: { echo: 0.50, model: MODEL.FASCIA, bgain: 1.55, z: 1.82, priority: 7 },
  tlf_mid: { echo: 0.54, model: MODEL.FASCIA, bgain: 1.75, z: 1.84, priority: 7 },
  tlf_post: { echo: 0.56, model: MODEL.FASCIA, bgain: 1.85, z: 1.86, priority: 7 },
  pectoral_branch_a: { priority: 9 },
  thoracoacromial_a: { priority: 8 },
  thoracodorsal_a: { priority: 8 },
  thoracodorsal_v: { priority: 7 },
  sup_epigastric_a: { priority: 8 },
  sup_epigastric_v: { priority: 7 },
  inf_epigastric_a: { priority: 9 },
  inf_epigastric_v: { priority: 8 },
  intercostal_n: { echo: 0.34, cell: 1.25, elong: 14, priority: 9 },
  long_thoracic_n: { echo: 0.34, cell: 1.25, elong: 14, priority: 9 },
  thoracodorsal_n: { echo: 0.34, cell: 1.25, elong: 14, priority: 9 },
  lat_pectoral_n: { echo: 0.33, cell: 1.20, elong: 14, priority: 9 },
  med_pectoral_n: { echo: 0.33, cell: 1.20, elong: 14, priority: 8 },
  iliohypogastric_n: { echo: 0.34, cell: 1.25, elong: 14, priority: 9 },
  ilioinguinal_n: { echo: 0.34, cell: 1.25, elong: 14, priority: 9 },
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
  thecal_sac: { model: MODEL.FLUID, echo: 0.0015, cell: 1.0, elong: 1.0, atten: 0.05, z: 1.50, bgain: 1.60, diffuse: 0.12, color: hex('#73c6ea'), priority: 9 },
  spinal_dura: { model: MODEL.FASCIA, echo: 0.72, bgain: 2.80, z: 1.92, diffuse: 0.35, color: hex('#d9eef8'), priority: 9 },
  lig_flavum: { echo: 0.62, bgain: 2.60, z: 1.90, priority: 9 },
  sacrococcygeal_lig: { echo: 0.58, bgain: 2.50, z: 1.92, priority: 9 },
  post_si_lig: { echo: 0.50, bgain: 2.30, z: 1.88, priority: 8 },
  inteross_si_lig: { echo: 0.46, bgain: 2.20, z: 1.86, priority: 8 },
  l4_medial_branch: { echo: 0.35, cell: 1.25, elong: 14, priority: 10 },
  l5_dorsal_ramus: { echo: 0.35, cell: 1.25, elong: 14, priority: 10 },
  cauda_equina: { model: MODEL.NERVE, echo: 0.34, cell: 1.25, elong: 14, bgain: 1.2, priority: 9 },
  sacrum: { priority: 9 },
  ilium_r: { priority: 8 },
  l4: { priority: 8 },
  l5: { priority: 8 },
  multifidus_r: { priority: 7 },
  // Lower Limb
  vasoadductor_mem: { echo: 0.56, model: MODEL.FASCIA, bgain: 1.85, z: 1.86, priority: 9 },
  vl_paraneural: { echo: 0.54, model: MODEL.FASCIA, bgain: 1.80, z: 1.84, priority: 9 },
  flexor_ret: { echo: 0.52, model: MODEL.FASCIA, bgain: 1.75, z: 1.84, priority: 9 },
  sup_ext_ret: { echo: 0.50, model: MODEL.FASCIA, bgain: 1.65, z: 1.82, priority: 8 },
  inf_ext_ret: { echo: 0.50, model: MODEL.FASCIA, bgain: 1.65, z: 1.82, priority: 8 },
  knee_capsule: { echo: 0.52, bgain: 2.40, z: 1.90, priority: 8 },
  achilles_tendon: { echo: 0.56, cell: 0.32, elong: 12, bgain: 2.60, z: 1.96, color: hex('#f6f1e4'), priority: 7 },
  saphenous_n: { echo: 0.36, cell: 1.30, elong: 14, priority: 10 },
  nvm: { echo: 0.35, cell: 1.25, elong: 14, priority: 9 },
  sciatic_n: { echo: 0.36, cell: 1.65, elong: 14, priority: 10 },
  tibial_n: { echo: 0.36, cell: 1.50, elong: 14, priority: 10 },
  common_fibular_n: { echo: 0.35, cell: 1.40, elong: 14, priority: 10 },
  deep_fibular_n: { echo: 0.35, cell: 1.20, elong: 14, priority: 10 },
  sup_fibular_n: { echo: 0.34, cell: 1.20, elong: 14, priority: 9 },
  sural_n: { echo: 0.34, cell: 1.20, elong: 14, priority: 9 },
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
};

export interface StructureMeta {
  id: string; name: string; category: string; tris: number;
  center: number[]; min: number[]; max: number[]; note?: string;
}

export function tissueFor(s: StructureMeta): Tissue {
  const base = BY_CATEGORY[s.category] ?? BACKGROUND;
  return { ...base, ...(BY_ID[s.id] ?? {}) };
}

// Pack tissues into a float data texture: width = 1024 ids, 4 rows (RGBA each).
export function buildTissueTable(structs: StructureMeta[]): Float32Array {
  const W = TISSUE_TABLE_W, H = 4;
  const data = new Float32Array(W * H * 4);
  const put = (id: number, t: Tissue, c: number[]) => {
    const r = (row: number, a: number, b: number, cc: number, d: number) => {
      const o = (row * W + id) * 4;
      data[o] = a; data[o + 1] = b; data[o + 2] = cc; data[o + 3] = d;
    };
    r(0, t.echo, t.model, t.cell, t.elong);
    r(1, t.atten, t.z, t.bgain, t.diffuse);
    r(2, t.color[0], t.color[1], t.color[2], t.spec);
    r(3, c[0], c[1], c[2], t.priority);
  };
  put(0, BACKGROUND, [0, 0, 0]);
  structs.forEach((s, i) => put(i + 1, tissueFor(s), s.center));
  return data;
}
