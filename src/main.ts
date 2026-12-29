import './style.css';
import * as THREE from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import {
  loadAnatomy,
  setPodCutSide,
  bindBranchEmphasisControl,
  setBranchEmphasisMm,
  getBranchEmphasisMm,
  type Structure,
} from './anatomy';
import { getModelsBaseOverride, loadRegionalGlbScene, resolveModelsUrl } from './anatomy/anatomyLoader';
import {
  AnalyticTubeFieldPacker,
  loadNeurovascularCurves,
  getCachedNeurovascularCurves,
  querySubResolutionBranches,
} from './anatomy/localAcousticField';
import { tissueFor, type StructureMeta } from './tissues';
import {
  MODEL,
  buildImmutableTissueTable,
  decodeHalfFloatId,
  getRespiratoryExcursionWeight,
  type ImmutableTissueTable,
} from './anatomy/tissueProperties';
import {
  computeVariantDisplacementM,
  listAnatomicalVariants,
  type AnatomicalVariantId,
} from './anatomy/anatomicalVariants';
import { LabelMap, type PlaneFrame } from './labelmap';
import { USSim, PROBES, LABEL_W, LABEL_H, NL, NS, type AcousticsMode, type ProbeSpec } from './usSim';
import { buildPhysicalMediumTable, createPhysicalMediumTexture } from './ultrasound/physicalMedium';
import { USDisplay, MODES, HEAD_FACE_V3_LABEL_OVERRIDES, type DebugModeName } from './display';
import { PRESETS, ProbePose, buildProbe, placeProbe, smoothSkinNormal, type Preset } from './probe';
import { isControllerMode, HostPhoneTracker } from './phoneProbe';
import {
  REGION_DEFS,
  REGION_VALIDATION_DISCLOSURES,
  WHOLE_BODY_CAM,
  resolvePositioning,
  type BodyLaterality,
  type BodyRegionId,
  type RegionLayerDef,
} from './regions';
import { SCHEMA_VERSION, type ContactMetrics, type QualityTier, type SimulationFrame, type VisualStyle } from './core/contracts';
import { SimulationClock } from './core/simulationClock';
import { SimulationStateStore } from './core/simulationState';
import { probeCapabilities } from './core/capabilities';
import { createHostPlatformBridge, type HostPlatformBridge } from './core/hostBridge';
import { DIAGNOSTIC_VIEWS, getDiagnosticView, type DiagnosticViewSpec } from './education/diagnosticViews';
import { createRefOverlayController, type RefOverlayController } from './education/refOverlay';
import { RuntimeProfiler } from './core/profiler';
import { AnatomicalRenderer, applyVisualStyle } from './rendering/anatomicalRenderer';
import {
  extractStructureContours,
  hitTestSliceStructure,
  renderOverlayContours,
  type ClassifiedSliceStructure,
  type ContourRenderMode,
  type StructureContour,
} from './rendering/overlayRenderer';
import { ExamModeController, type ExamEvaluationReport } from './rendering/labelRenderer';
import {
  StructureHighlightController,
  hitTestRenderedLabelBox,
  resolveHighlightedStructureIds,
  type RenderedLabelBox,
} from './rendering/structureHighlight';
import {
  FiniteFootprintContactSolver,
  createMeshSkinSampler,
  type SkinSurfaceSampler,
} from './biomechanics/contactSolver';
import {
  DeformationField,
  buildBiomechanicsFeaturesFromStructures,
  type RigidBoneCollider,
  type CompliantVesselFeature,
} from './biomechanics/deformationField';
import {
  DEFAULT_PHYSIOLOGICAL_TOGGLES,
  computePhysiologicalMotion,
  visceralExcursionM,
  type PhysiologicalMotionToggles,
} from './biomechanics/physiologicalMotion';
import {
  evaluateMultiPresetTrajectory,
  evaluatePresetSweep,
  getBrachialPlexusTrajectory,
} from './education/guidedSweeps';
import {
  WholeBodyStreamManager,
  computeScanPlaneAABBWorldM,
  mergeActivePodTables,
  resolveActivePodWindow,
} from './anatomy/wholeBodyStream';
import { planeToBeam, pxToPlaneCss } from './ultrasound/scanConversion';

type ProbeKind = 'convex' | 'linear' | 'hockey';

/* ------------------------------------------------------------------ data */
interface Manifest {
  origin_blender?: number[];
  world_offset?: number[];
  structures: StructureMeta[];
  landmarks: Record<string, number[]>;
}
interface WholeBodyBundle {
  manifests: Record<string, Manifest>;
  glbsGzB64: Record<string, string>;
}
declare global {
  interface Window {
    __SB_BUNDLE?: WholeBodyBundle;
    __SP_GLB_B64?: string;
    __SP_GLB_GZ_B64?: string;
    __SP_MANIFEST?: Manifest;
    __SP_STATE?: any;
    __SP_APP?: any;
    __SP_FRAMES?: number;
    __SP_T_FRAME?: number;
    __SP_T_SIM?: number;
  }
}

interface LoadedPod {
  region: BodyRegionId;
  structs: StructureMeta[];
  landmarks: Record<string, THREE.Vector3>;
  root: THREE.Group;
  structures: Structure[];
  skin: THREE.Mesh | null;
  tissueTable: ImmutableTissueTable;
  tissueTex: Float32Array;
  mirroredX: boolean;
  basePositions: Map<THREE.BufferGeometry, Float32Array>;
  rigidBones: RigidBoneCollider[];
  vessels: CompliantVesselFeature[];
}

const $ = <T extends HTMLElement>(id: string) => document.getElementById(id) as T;
const loadMsg = (m: string) => { $('loadMsg').textContent = m; };
const wrapDeg = (d: number) => ((((d + 180) % 360) + 360) % 360) - 180;

const SHORT: Record<string, string> = {
  // Hip & Pelvis
  fa: 'Femoral a.', fv: 'Femoral v.', fn: 'Femoral n.', iliacus: 'Iliacus', psoas: 'Psoas major',
  psoas_tendon: 'Psoas tendon', pectineus: 'Pectineus', sartorius: 'Sartorius', rectus_fem: 'Rectus femoris',
  fascia_iliaca: 'Fascia iliaca', fascia_lata: 'Fascia lata', hip_bone: 'Pelvis', tfl: 'TFL',
  glut_min: 'Gluteus minimus', glut_med: 'Gluteus medius', glut_max: 'Gluteus max.',
  capsule: 'Capsule', labrum: 'Labrum', femur: 'Femur', lfcn: 'LFCN', obn: 'Obturator n.',
  dfa: 'Deep femoral a.', deep_femoral_a: 'Deep femoral a.', lcfa: 'Lat. circumflex a.', iliopect_bursa: 'Iliopectineal bursa',
  it_tract: 'IT tract', inguinal_lig: 'Inguinal lig.', int_oblique: 'Int. oblique',
  ext_oblique: 'Ext. oblique', transversus: 'Transv. abd.', transversus_abd: 'Transv. abd.',
  transversalis: 'Transversalis f.', dcia: 'DCIA', scia: 'SCIA',
  sciatic: 'Sciatic n.', qf: 'Quadratus femoris', obt_ext: 'Obturator externus', obt_int: 'Obturator internus',
  piriformis: 'Piriformis', piriformis_fascia: 'Piriformis fascia', gem_sup: 'Superior gemellus', gem_inf: 'Inferior gemellus',
  sgn: 'Sup. gluteal n.', sup_gluteal_n: 'Sup. gluteal n.', nqf: 'N. to quadratus fem.', pfcn: 'Post. fem. cut. n.',
  obn_ant: 'Obturator n. (ant.)', obn_post: 'Obturator n. (post.)',
  add_longus: 'Add. longus', add_brevis: 'Adductor brevis',
  add_magnus: 'Add. magnus', gracilis: 'Gracilis', vastus_lat: 'Vastus lateralis',
  vastus_int: 'Vastus intermedius', vastus_med: 'Vastus medialis', eia: 'Ext. iliac a.', eiv: 'Ext. iliac v.',
  sga: 'Sup. gluteal a.', sup_gluteal_a: 'Sup. gluteal a.', iga: 'Inf. gluteal a.', inf_gluteal_a: 'Inf. gluteal a.', gsv: 'Great saphenous v.',
  gfn: 'Genitofemoral n.', iliohypogastric: 'Iliohypogastric n.', pudendal: 'Pudendal n.',
  iea: 'Inf. epigastric a.', iev: 'Inf. epigastric v.',
  lat_thor_a: 'Lat. thoracic a.', lat_thor_v: 'Lat. thoracic v.',
  obliquus_cap_inf: 'Obliquus capitis inf.', obliquus_cap_sup: 'Obliquus capitis sup.',
  intermuscular_septum_lumbar_l: 'Lumbar IM septum',
  iflig_t: 'Iliofemoral lig.', iflig_d: 'Iliofemoral lig.', pflig: 'Pubofemoral lig.', isflig: 'Ischiofemoral lig.',
  fn_art_1: 'FN art. br.', fn_art_2: 'FN art. br.', aon: 'Acc. obturator n.',
  obn_art: 'Obturator art. br.', nqf_art: 'NQF art. br.', sgn_art: 'SGN art. br.',

  // Neck, Brachial Plexus & Shoulder
  bp_c5: 'C5 root', bp_c6: 'C6 root', bp_c7: 'C7 root',
  bp_sup_trunk: 'Sup. trunk', bp_mid_trunk: 'Mid. trunk', bp_inf_trunk: 'Inf. trunk',
  bp_ant_div_sup: 'Ant. div.', bp_ant_div_mid: 'Ant. div.', bp_ant_div_inf: 'Ant. div.',
  bp_post_div_sup: 'Post. div.', bp_post_div_mid: 'Post. div.', bp_post_div_inf: 'Post. div.',
  bp_lat_cord: 'Lateral cord', bp_post_cord: 'Posterior cord', bp_med_cord: 'Medial cord',
  phrenic_n: 'Phrenic n.', suprascap_n: 'Suprascapular n.', dorsal_scap_n: 'Dorsal scap. n.',
  long_thor_n: 'Long thoracic n.', axillary_n: 'Axillary n.', mcn: 'Musculocutaneous n.',
  median_n: 'Median n.', ulnar_n: 'Ulnar n.', radial_n: 'Radial n.',
  scp_n: 'Sup. cervical plexus', vagus_n: 'Vagus n.', accessory_n: 'Spinal acc. n.',
  mbcn: 'Med. brach. cut. n.', mabcn: 'Med. antebrach. cut. n.', n_subclavius: 'N. to subclavius',
  lat_pec_n: 'Lat. pectoral n.', med_pec_n: 'Med. pectoral n.', thoracodorsal_n: 'Thoracodorsal n.',
  scalenus_ant: 'Ant. scalene', scalenus_med: 'Mid. scalene', scalenus_post: 'Post. scalene',
  scm: 'SCM', omohyoid: 'Omohyoid', platysma: 'Platysma',
  sternohyoid: 'Sternohyoid', sternothyroid: 'Sternothyroid', thyrohyoid: 'Thyrohyoid',
  longus_colli: 'Longus colli', longus_cap: 'Longus capitis', levator_scap: 'Levator scapulae',
  trapezius_desc: 'Trapezius', trapezius_trans: 'Trapezius', trapezius_asc: 'Trapezius',
  pec_maj_clav: 'Pectoralis major', pec_maj_stern: 'Pectoralis major', pec_minor: 'Pectoralis minor',
  subclavius: 'Subclavius', serratus_ant: 'Serratus anterior',
  deltoid_clav: 'Deltoid', deltoid_acrom: 'Deltoid', deltoid_spin: 'Deltoid',
  supraspinatus: 'Supraspinatus', infraspinatus: 'Infraspinatus',
  teres_minor: 'Teres minor', teres_major: 'Teres major', subscapularis: 'Subscapularis',
  coracobrach: 'Coracobrachialis', biceps_sh: 'Biceps (short hd.)', biceps_lh: 'Biceps (long hd.)',
  triceps_lh: 'Triceps (long hd.)', triceps_lat: 'Triceps (lat. hd.)', triceps_med: 'Triceps (med. hd.)',
  lat_dorsi: 'Latissimus dorsi',
  cca: 'Common carotid a.', ica: 'Int. carotid a.', eca: 'Ext. carotid a.',
  vert_a: 'Vertebral a.', subclavian_a: 'Subclavian a.', thyrocerv_t: 'Thyrocervical trunk',
  inf_thyroid_a: 'Inf. thyroid a.', trans_cerv_a: 'Trans. cervical a.', suprascap_a: 'Suprascapular a.',
  axillary_a: 'Axillary a.', brachial_a: 'Brachial a.', prof_brach_a: 'Profunda brachii a.',
  ijv: 'IJV', ejv: 'EJV', ajv: 'Ant. jugular v.', vert_v: 'Vertebral v.',
  subclavian_v: 'Subclavian v.', brachioceph_v: 'Brachiocephalic v.', suprascap_v: 'Suprascapular v.',
  axillary_v: 'Axillary v.', brachial_v: 'Brachial v.', cephalic_v: 'Cephalic v.', basilic_v: 'Basilic v.',
  parietal_pleura: 'Parietal pleura', lung_sup: 'Lung (A-lines)', lung_mid: 'Lung',
  // Thorax & Abdomen
  lung_inf: 'Lung (A-lines)', sternum_manubrium: 'Manubrium', sternum_body: 'Sternum', xiphoid: 'Xiphoid',
  rib4: '4th rib', rib5: '5th rib', rib6: '6th rib', rib7: '7th rib', t4: 'T4', t5: 'T5 TP', t6: 'T6',
  l1: 'L1', l2: 'L2', l3: 'L3 TP', l4: 'L4', l5: 'L5', sacrum: 'Sacrum', coccyx: 'Coccyx', ilium_r: 'Ilium',
  rhomboid_maj: 'Rhomboid maj.', rhomboid_min: 'Rhomboid min.',
  iliocostalis_t: 'Erector spinae', iliocostalis_l: 'Erector spinae', longissimus_t: 'Erector spinae',
  iliocostalis_lumb_r: 'Iliocostalis lumb.', iliocostalis_lumb_l: 'Iliocostalis lumb.',
  multifidus_lumb_r: 'Multifidus lumb.', multifidus_lumb_l: 'Multifidus lumb.',
  ext_intercostal: 'Ext. intercostal', int_intercostal: 'Int. intercostal', inner_intercostal: 'Inner intercostal',
  ext_obl: 'Ext. oblique', int_obl: 'Int. oblique', trans_abd: 'Transv. abd.', rectus_abd: 'Rectus abd.',
  ql: 'Quad. lumborum', quad_lumb: 'Quad. lumborum', psoas_major: 'Psoas major', diaphragm: 'Diaphragm',
  liver: 'Liver', kidney: 'Right kidney', linea_alba: 'Linea alba',
  ant_rectus_sheath: 'Ant. rectus sheath', post_rectus_sheath: 'Post. rectus sheath',
  transversalis_fascia: 'Transversalis f.', peritoneum: 'Peritoneum',
  tlf_ant: 'Ant. TLF', tlf_mid: 'Mid. TLF', tlf_post: 'Post. TLF',
  costotransverse_lig: 'Costotrans. lig.', pectoral_branch_a: 'Pectoral br. a.',
  lat_pectoral_n: 'Lat. pectoral n.', med_pectoral_n: 'Med. pectoral n.',
  lat_thoracic_a: 'Lat. thoracic a.', lat_thoracic_v: 'Lat. thoracic v.',
  thoracodorsal_a: 'Thoracodorsal a.',
  long_thoracic_n: 'Long thoracic n.', sup_epigastric_a: 'Sup. epigastric a.', sup_epigastric_v: 'Sup. epigastric v.',
  inf_epigastric_a: 'Inf. epigastric a.', inf_epigastric_v: 'Inf. epigastric v.',
  intercostal_n: 'Intercostal n.', iliohypogastric_n: 'Iliohypogastric n.', ilioinguinal_n: 'Ilioinguinal n.',
  // Lumbar Spine & Chronic Pain
  thecal_sac: 'Thecal sac (CSF)', spinal_dura: 'Spinal dura', lig_flavum: 'Lig. flavum',
  post_long_lig: 'Ant. complex (PLL)', sacrococcygeal_lig: 'Sacrococcygeal lig.',
  post_si_lig: 'Post. SI lig.', post_si_lig_l: 'Post. SI lig.', inteross_si_lig: 'Inteross. SI lig.',
  cauda_equina: 'Cauda equina', l4_medial_branch: 'L4 medial branch', l5_dorsal_ramus: 'L5 dorsal ramus',
  multifidus_r: 'Multifidus', multifidus_l: 'Multifidus', multifidus_lumb: 'Multifidus', longissimus_r: 'Longissimus', iliocostalis_r: 'Iliocostalis',
  glut_max_r: 'Gluteus max.', glut_max_l: 'Gluteus max.', tlf_post_r: 'Post. TLF', median_sacral_a: 'Med. sacral a.',
  disc_l34: 'L3–L4 disc', disc_l45: 'L4–L5 disc', disc_l5s1: 'L5–S1 disc',
  // Lower Limb
  tibia: 'Tibia', fibula: 'Fibula', talus: 'Talus', calcaneus: 'Calcaneus', patella: 'Patella',
  adductor_long: 'Add. longus', adductor_mag: 'Add. magnus', vasoadductor_mem: 'Vastoadductor m.',
  nvm: 'Nerve to VM', saphenous: 'Saphenous n.', saphenous_n: 'Saphenous n.', femoral_a: 'Femoral a.', femoral_v: 'Femoral v.', ssv: 'SSV',
  sciatic_n: 'Sciatic n.', tibial_n: 'Tibial n.', common_fibular_n: 'Common fibular n.',
  vl_paraneural: 'Paraneural sheath', popliteal_a: 'Popliteal a.', popliteal_v: 'Popliteal v.',
  popliteal_fascia: 'Popliteal fascia', biceps_fem_long: 'Biceps fem. (L)', biceps_fem_short: 'Biceps fem. (S)',
  semimembranosus: 'Semimembranosus', semitendinosus: 'Semitendinosus',
  gastroc_med: 'Gastroc. (med.)', gastroc_lat: 'Gastroc. (lat.)', soleus: 'Soleus', plantaris: 'Plantaris',
  knee_capsule: 'Post. capsule', achilles_tendon: 'Achilles tendon', crural_fascia: 'Crural fascia',
  flexor_ret: 'Flexor retinac.', sup_ext_ret: 'Sup. ext. retinac.', inf_ext_ret: 'Inf. ext. retinac.',
  post_tibial_a: 'Post. tibial a.', post_tibial_v: 'Post. tibial v.', ant_tibial_a: 'Ant. tibial a.',
  dorsalis_pedis_a: 'Dorsalis pedis a.', deep_fibular_n: 'Deep fibular n.', sup_fibular_n: 'Sup. fibular n.', sural_n: 'Sural n.',
  tibialis_ant: 'Tibialis ant.', tibialis_post: 'Tibialis post.', fdl: 'FDL tendon', fhl: 'FHL tendon', ehl: 'EHL tendon', edl: 'EDL tendon',
  trachea: 'Trachea', esophagus: 'Esophagus', thyroid_gland: 'Thyroid gland',
  thyroid_cart: 'Thyroid cart.', cricoid_cart: 'Cricoid cart.', hyoid: 'Hyoid',
  c5: 'C5 TP', c6: 'C6 TP (Chassaignac)', c7: 'C7 TP', t1: 'T1',
  rib1: '1st rib', rib2: '2nd rib', clavicle: 'Clavicle', scapula: 'Scapula', humerus: 'Humerus',
  manubrium: 'Manubrium',
  prevert_fascia: 'Prevertebral fascia', pretracheal_fascia: 'Pretracheal fascia', inv_cerv_fascia: 'Investing fascia',
  clavipect_fascia: 'Clavipectoral fascia', pec_fascia: 'Pectoral fascia',
  deltoid_fascia: 'Deltoid fascia', brachial_fascia: 'Brachial fascia',
  gh_capsule: 'GH capsule', ac_capsule: 'AC capsule',
  stsl: 'Sup. trans. scap. lig.', itsl: 'Spinoglenoid lig.',
  subacromial_bursa: 'Subacromial bursa', subdeltoid_bursa: 'Subdeltoid bursa',
  ln_ijv: 'Cervical LN', ln_jug_sup: 'Jugular LN', ln_jug_inf: 'Jugular LN',
  ln_cerv_deep: 'Deep cervical LN', ln_cerv_sup: 'Cervical LN',
  ln_supraclav: 'Supraclav. LN', ln_pretrach: 'Pretracheal LN', ln_ax_cent: 'Axillary LN',
  // Expanded small peripheral nerves, sympathetic ganglia & genicular/spinal branches
  bp_c8: 'C8 root', bp_t1: 'T1 root', rec_laryngeal_n: 'Recurrent laryngeal n.',
  symp_trunk: 'Sympathetic trunk', symp_ganglia: 'Sympathetic ganglion',
  stellate_ganglion: 'Stellate ganglion',
  glossophar_n: 'Glossopharyngeal n. (IX)', hypoglossal_n: 'Hypoglossal n. (XII)',
  sup_lat_brach_cut_n: 'Sup. lat. brach. cut. n.',
  post_intercostal_a: 'Post. intercostal a.', subcostal_n: 'Subcostal n.',
  thoracic_dorsal_rami: 'Thoracic dorsal rami', lat_cut_intercostal_n: 'Lat. cut. intercostal n.',
  ant_cut_intercostal_n: 'Ant. cut. thoracoabd. n.', genitofemoral_n: 'Genitofemoral n.',
  l2_medial_branch: 'L2 medial branch', l3_medial_branch: 'L3 medial branch',
  c3_medial_branch: 'C3 MBB', c4_medial_branch: 'C4 MBB', c5_medial_branch: 'C5 MBB',
  c6_medial_branch: 'C6 MBB', c7_medial_branch: 'C7 MBB',
  s1_lat_branch: 'S1 lat. br.', s2_lat_branch: 'S2 lat. br.', s3_lat_branch: 'S3 lat. br.',
  spinal_drg_r: 'Spinal DRG', spinal_drg_l: 'Spinal DRG',
  pudendal_n: 'Pudendal n.', post_fem_cut_n: 'Post. fem. cut. n.', n_piriformis: 'N. to piriformis',
  femoral_n: 'Femoral n.', ant_cut_fem_n: 'Ant. cut. fem. n.', obturator_n: 'Obturator n.',
  ant_obt_n: 'Ant. obturator n.', post_obt_n: 'Post. obturator n.',
  infrapatellar_n: 'Infrapatellar n.', med_crural_cut_n: 'Med. crural cut. n.',
  med_sural_cut_n: 'Med. sural cut. n.', sural_comm_n: 'Sural comm. br.',
  med_plantar_n: 'Med. plantar n.', lat_plantar_n: 'Lat. plantar n.',
  inf_med_gen_a: 'Inf. med. genicular a.', inf_lat_gen_a: 'Inf. lat. genicular a.', mid_gen_a: 'Mid. genicular a.',
  smgn: 'SMGN', slgn: 'SLGN', imgn: 'IMGN',
  // Head & Craniofacial
  mandible: 'Mandible', maxilla: 'Maxilla', zygomatic_bone: 'Zygomatic arch', frontal_bone: 'Frontal bone',
  sphenoid_bone: 'Sphenoid (greater wing)', temporal_bone: 'Temporal bone', occipital_bone: 'Occipital bone',
  parietal_bone: 'Parietal bone', nasal_bone: 'Nasal bone', hyoid_bone: 'Hyoid bone',
  c1_atlas: 'C1 (Atlas)', c2_axis: 'C2 (Axis)', c3_vert: 'C3',
  tmj_capsule: 'TMJ capsule', tmj_disc: 'TMJ disc',
  parotid_gland: 'Parotid gland', submand_gland: 'Submandibular gland', sublingual_gland: 'Sublingual gland',
  masseter_sup: 'Masseter', masseter_deep: 'Masseter (deep)', temporalis: 'Temporalis',
  lat_pterygoid_sup: 'Lat. pterygoid (sup.)', lat_pterygoid_inf: 'Lat. pterygoid (inf.)',
  med_pterygoid: 'Med. pterygoid', splenius_cap: 'Splenius capitis', semispinalis_cap: 'Semispinalis capitis',
  obliquus_inf_cap: 'Obliquus capitis inf.', obliquus_sup_cap: 'Obliquus capitis sup.',
  rectus_cap_post_maj: 'Rectus cap. post. maj.', rectus_cap_post_min: 'Rectus cap. post. min.',
  digastric_ant: 'Digastric (ant.)', digastric_post: 'Digastric (post.)', mylohyoid: 'Mylohyoid',
  frontalis: 'Frontalis', orbicularis_oculi: 'Orbicularis oculi', orbicularis_oris: 'Orbicularis oris',
  zygomaticus_maj: 'Zygomaticus maj.', zygomaticus_min: 'Zygomaticus min.',
  levator_labii_sup: 'Levator labii sup.', masseteric_fascia: 'Masseteric fascia',
  temp_fascia_sup: 'Temp. fascia (sup.)', deep_temp_fascia: 'Deep temporal fascia', smas_fascia: 'SMAS fascia',
  facial_a: 'Facial a.', maxillary_a: 'Maxillary a.', sup_temp_a: 'Sup. temporal a.',
  occipital_a: 'Occipital a.', infraorbital_a: 'Infraorbital a.', supraorbital_a: 'Supraorbital a.',
  supratrochlear_a: 'Supratrochlear a.', retromandibular_v: 'Retromandibular v.', facial_v: 'Facial v.',
  sup_temp_v: 'Sup. temporal v.', facial_n: 'Facial n. (VII)', trigeminal_n: 'Trigeminal n. (V)',
  ophthalmic_n: 'Ophthalmic n. (V1)', maxillary_n: 'Maxillary n. (V2)',
  ...HEAD_FACE_V3_LABEL_OVERRIDES,
  inf_alveolar_n: 'Inf. alveolar n.', lingual_n: 'Lingual n.', mental_n: 'Mental n.', buccal_n: 'Buccal n.',
  supraorbital_n: 'Supraorbital n.', supratrochlear_n: 'Supratrochlear n.', infraorbital_n: 'Infraorbital n.',
  auriculotemporal_n: 'Auriculotemporal n.', greater_occipital_n: 'Greater occipital n.',
  lesser_occipital_n: 'Lesser occipital n.', great_auricular_n: 'Great auricular n.',
  // v5.0 Recovered Structures
  parotid_duct: 'Parotid duct (Stensen)', suboccipital_fascia: 'Suboccipital fascia',
  epicranial_aponeurosis: 'Epicranial aponeurosis', semispinalis_colli: 'Semispinalis cervicis',
  third_occipital_n: 'Third occipital n. (TON)', mylohyoid_n: 'Mylohyoid n.',
  trans_facial_a: 'Trans. facial a.', angular_a: 'Angular a.', angular_v: 'Angular v.',
  common_facial_v: 'Common facial v.', occipital_v: 'Occipital v.',
  submental_a: 'Submental a.', submental_v: 'Submental v.',
  retromandibular_ant_v: 'Retromandib. v. (ant.)', retromandibular_post_v: 'Retromandib. v. (post.)',
  trans_cerv_deep_a: 'Trans. cervical a. (deep)', trans_cerv_sup_a: 'Trans. cervical a. (sup.)',
  deep_cervical_a: 'Deep cervical a.', subscapular_a: 'Subscapular a.', subscapular_v: 'Subscapular v.',
  achv: 'Ant. circumflex hum. v.', lat_im_septum_arm: 'Lat. IM septum (arm)', med_im_septum_arm: 'Med. IM septum (arm)',
  symp_nerves: 'Sympathetic branches', axillary_musc_n: 'Axillary muscular br.',
  inf_lat_brach_cut_n: 'Inf. lat. brach. cut. n.', sup_intercostal_v: 'Sup. intercostal v.',
  ext_intercostal_mem: 'Ext. intercostal memb.', int_intercostal_mem: 'Int. intercostal memb.',
  diaphragmatic_fascia: 'Diaphragmatic fascia', musculophrenic_a: 'Musculophrenic a.',
  musculophrenic_v: 'Musculophrenic v.', lumbar_a: 'Lumbar a.', lumbar_v: 'Lumbar v.',
  asc_lumbar_v: 'Ascending lumbar v.', semispinalis_thoracis: 'Semispinalis thoracis',
  l1_medial_branch: 'L1 medial branch', intermuscular_septum_lumbar_r: 'Lumbar IM septum',
  lat_sacral_v: 'Lat. sacral v.', iliolumbar_lumbar_a: 'Iliolumbar a. (lumbar br.)',
  iliolumbar_spinal_a: 'Iliolumbar a. (spinal br.)', pfcn_ant_root: 'PFCN ant. root',
  pfcn_post_root: 'PFCN post. root', iia_ant: 'Int. iliac a. (ant. div.)',
  iia_post: 'Int. iliac a. (post. div.)', genicular_v: 'Genicular vv.',
  lat_patellar_ret: 'Lat. patellar retinac.', med_patellar_ret: 'Med. patellar retinac.',
  sup_fibular_ret: 'Sup. fibular retinac.', inf_fibular_ret: 'Inf. fibular retinac.',
  ant_im_septum_leg: 'Ant. IM septum (leg)', post_im_septum_leg: 'Post. IM septum (leg)',
  oblique_popliteal_lig: 'Oblique popliteal lig.',
  // v5.1 Cranial, Scalp, Orbit, Thoracic, Abdominal & Pelvic Structures
  scalp_skin: 'Scalp skin', scalp_subcutis: 'Scalp subcutis', galea_aponeurotica: 'Galea aponeurotica',
  loose_areolar_scalp: 'Loose areolar plane', pericranium: 'Pericranium',
  brain_cerebrum: 'Cerebrum', brain_cerebrum_r: 'R. cerebral hemisphere', brain_cerebrum_l: 'L. cerebral hemisphere',
  brain_white_matter: 'White matter', brain_white_matter_r: 'R. white matter', brain_white_matter_l: 'L. white matter',
  cerebellum: 'Cerebellum', cerebellum_r: 'R. cerebellum', cerebellum_l: 'L. cerebellum',
  brainstem: 'Brainstem', corpus_callosum: 'Corpus callosum',
  thalamus_basal: 'Thalamus / basal ganglia', thalamus_basal_r: 'R. thalamus / BG', thalamus_basal_l: 'L. thalamus / BG',
  lateral_ventricles: 'Lateral ventricles (CSF)', third_fourth_ventricle: '3rd/4th ventricle (CSF)',
  csf_subarachnoid: 'Subarachnoid CSF', cranial_dura: 'Cranial dura mater',
  falx_cerebri: 'Falx cerebri', tentorium_cerebelli: 'Tentorium cerebelli',
  eyeball: 'Globe (vitreous)', eyeball_r: 'R. globe', eyeball_l: 'L. globe',
  optic_nerve: 'Optic n. (II)', optic_nerve_r: 'R. optic n.', optic_nerve_l: 'L. optic n.',
  orbital_fat: 'Orbital fat', orbital_fat_r: 'R. orbital fat', orbital_fat_l: 'L. orbital fat',
  orbital_muscles: 'Extraocular mm.', orbital_muscles_r: 'R. extraocular mm.', orbital_muscles_l: 'L. extraocular mm.',
  lacrimal_gland: 'Lacrimal gland', lacrimal_gland_r: 'R. lacrimal gland', lacrimal_gland_l: 'L. lacrimal gland',
  parietal_pleura_l: 'L. parietal pleura', lung_sup_l: 'L. upper lobe', lung_inf_l: 'L. lower lobe',
  lung_l_sup: 'L. upper lobe', lung_l_inf: 'L. lower lobe',
  myocardium: 'Myocardium', pericardium: 'Pericardium',
  heart_ra: 'Right atrium', heart_rv: 'Right ventricle', heart_la: 'Left atrium', heart_lv: 'Left ventricle',
  hepatic_portal_v: 'Portal vein', hepatic_veins: 'Hepatic veins', gallbladder: 'Gallbladder', bile_duct: 'Common bile duct',
  spleen: 'Spleen', pancreas: 'Pancreas', pancreatic_duct: 'Pancreatic duct',
  stomach: 'Stomach', duodenum: 'Duodenum', small_bowel: 'Small bowel', cecum_appendix: 'Cecum / appendix',
  ascending_colon: 'Ascending colon', transverse_colon: 'Transverse colon', descending_colon: 'Descending colon',
  sigmoid_colon: 'Sigmoid colon', rectum: 'Rectum',
  kidney_r: 'Right kidney', kidney_l: 'Left kidney',
  renal_sinus_r: 'R. renal sinus', renal_sinus_l: 'L. renal sinus',
  renal_pelvis_r: 'R. renal pelvis', renal_pelvis_l: 'L. renal pelvis',
  perirenal_fascia_r: 'R. Gerota fascia', perirenal_fascia_l: 'L. Gerota fascia',
  adrenal_r: 'R. adrenal gland', adrenal_l: 'L. adrenal gland',
  urinary_bladder: 'Urinary bladder', prostate: 'Prostate',
  seminal_vesicle_r: 'R. seminal vesicle', seminal_vesicle_l: 'L. seminal vesicle',
  urethra: 'Urethra', ureter_r: 'R. ureter', ureter_l: 'L. ureter',
  endopelvic_fascia: 'Endopelvic fascia', peritoneum_pelvic: 'Pelvic peritoneum',
  external_anal_sphincter: 'Ext. anal sphincter',
  abd_aorta: 'Abdominal aorta', ivc: 'IVC', ivc_thoracic: 'Thoracic IVC',
  thoracic_aorta: 'Thoracic aorta', ascending_aorta: 'Asc. aorta', aortic_arch: 'Aortic arch',
  pulmonary_trunk: 'Pulmonary trunk', pulmonary_a: 'Pulmonary a.', pulmonary_v: 'Pulmonary v.',
  splenic_a: 'Splenic a.', splenic_v: 'Splenic v.', celiac_trunk: 'Celiac trunk', sma: 'SMA', smv: 'SMV',
  thymus: 'Thymus', sup_sagittal_sinus: 'Sup. sagittal sinus', inf_sagittal_sinus: 'Inf. sagittal sinus',
  straight_sinus: 'Straight sinus', transverse_sigmoid_sinus: 'Transverse sinus',
  ica_intracranial: 'Intracranial ICA', mca: 'MCA (M1)', aca: 'ACA', pca: 'PCA',
  basilar_a: 'Basilar a.', pcoma: 'PComA', acoma: 'AComA', optic_chiasm: 'Optic chiasm',
  // v5.2 Multi-part Eye, Tongue/Oral/Airway, Spinal & Small Vessels
  sclera: 'Sclera', sclera_r: 'R. sclera', sclera_l: 'L. sclera',
  cornea: 'Cornea', cornea_r: 'R. cornea', cornea_l: 'L. cornea',
  iris: 'Iris', iris_r: 'R. iris', iris_l: 'L. iris',
  lens: 'Lens', lens_r: 'R. lens', lens_l: 'L. lens',
  retina: 'Retina', retina_r: 'R. retina', retina_l: 'L. retina',
  anterior_chamber: 'Ant. chamber', anterior_chamber_r: 'R. ant. chamber', anterior_chamber_l: 'L. ant. chamber',
  suspensory_lig_eye: 'Zonular lig.', suspensory_lig_eye_r: 'R. zonular lig.', suspensory_lig_eye_l: 'L. zonular lig.',
  sup_rectus: 'Sup. rectus m.', sup_rectus_r: 'R. sup. rectus m.', sup_rectus_l: 'L. sup. rectus m.',
  inf_rectus: 'Inf. rectus m.', inf_rectus_r: 'R. inf. rectus m.', inf_rectus_l: 'L. inf. rectus m.',
  med_rectus: 'Med. rectus m.', med_rectus_r: 'R. med. rectus m.', med_rectus_l: 'L. med. rectus m.',
  lat_rectus: 'Lat. rectus m.', lat_rectus_r: 'R. lat. rectus m.', lat_rectus_l: 'L. lat. rectus m.',
  sup_oblique: 'Sup. oblique m.', sup_oblique_r: 'R. sup. oblique m.', sup_oblique_l: 'L. sup. oblique m.',
  inf_oblique: 'Inf. oblique m.', inf_oblique_r: 'R. inf. oblique m.', inf_oblique_l: 'L. inf. oblique m.',
  levator_palpebrae: 'Levator palpebrae', levator_palpebrae_r: 'R. levator palpebrae', levator_palpebrae_l: 'L. levator palpebrae',
  common_tendinous_ring_r: 'R. annulus of Zinn', common_tendinous_ring_l: 'L. annulus of Zinn',
  trochlea_so_r: 'R. trochlea', trochlea_so_l: 'L. trochlea',
  sup_tarsus_r: 'R. sup. tarsus', sup_tarsus_l: 'L. sup. tarsus',
  inf_tarsus_r: 'R. inf. tarsus', inf_tarsus_l: 'L. inf. tarsus',
  lacrimal_sac_r: 'R. lacrimal sac', lacrimal_sac_l: 'L. lacrimal sac',
  nasolacrimal_duct_r: 'R. nasolacrimal duct', nasolacrimal_duct_l: 'L. nasolacrimal duct',
  ophthalmic_a_r: 'R. ophthalmic a.', ophthalmic_a_l: 'L. ophthalmic a.',
  central_retinal_a_r: 'R. central retinal a.', central_retinal_a_l: 'L. central retinal a.',
  lacrimal_a_r: 'R. lacrimal a.', lacrimal_a_l: 'L. lacrimal a.',
  post_ciliary_a_r: 'R. post. ciliary a.', post_ciliary_a_l: 'L. post. ciliary a.',
  ant_ethmoidal_a_r: 'R. ant. ethmoidal a.', ant_ethmoidal_a_l: 'L. ant. ethmoidal a.',
  post_ethmoidal_a_r: 'R. post. ethmoidal a.', post_ethmoidal_a_l: 'L. post. ethmoidal a.',
  sup_ophthalmic_v_r: 'R. sup. ophthalmic v.', sup_ophthalmic_v_l: 'L. sup. ophthalmic v.',
  inf_ophthalmic_v_r: 'R. inf. ophthalmic v.', inf_ophthalmic_v_l: 'L. inf. ophthalmic v.',
  tongue: 'Tongue', genioglossus: 'Genioglossus m.', hyoglossus: 'Hyoglossus m.',
  geniohyoid: 'Geniohyoid m.', stylohyoid: 'Stylohyoid m.', digastric_tendon: 'Digastric tendon',
  submand_duct: 'Wharton duct', soft_palate: 'Soft palate', uvula: 'Uvula',
  gingiva: 'Gingiva', palatine_tonsil: 'Palatine tonsil',
  upper_teeth: 'Maxillary teeth', lower_teeth: 'Mandibular teeth',
  sup_pharyngeal_constrictor: 'Sup. constrictor', mid_pharyngeal_constrictor: 'Mid. constrictor', inf_pharyngeal_constrictor: 'Inf. constrictor',
  palatopharyngeus: 'Palatopharyngeus', stylopharyngeus: 'Stylopharyngeus',
  nasopharynx: 'Nasopharynx', oropharynx: 'Oropharynx', laryngopharynx: 'Laryngopharynx',
  frontal_sinus: 'Frontal sinus', sphenoid_sinus: 'Sphenoid sinus', ethmoid_air_cells: 'Ethmoid air cells', nasal_mucosa: 'Nasal mucosa',
  epiglottis: 'Epiglottis', arytenoid_cart: 'Arytenoid cart.', cricothyroid_lig: 'Cricothyroid lig.', thyrohyoid_lig: 'Thyrohyoid memb.',
  cricothyroid_m: 'Cricothyroid m.', thyroarytenoid_m: 'Vocal fold (TA) m.', lat_cricoarytenoid_m: 'Lat. cricoarytenoid', post_cricoarytenoid_m: 'Post. cricoarytenoid', arytenoid_m: 'Arytenoid m.',
  lingual_a: 'Lingual a.', lingual_v: 'Lingual v.', sup_thyroid_a: 'Sup. thyroid a.', sup_thyroid_v: 'Sup. thyroid v.',
  mid_meningeal_a: 'Mid. meningeal a.', asc_pharyngeal_a: 'Asc. pharyngeal a.',
  buccal_a: 'Buccal a.', deep_temp_ant_a: 'Deep temp. a. (ant.)', deep_temp_post_a: 'Deep temp. a. (post.)',
  pterygoid_canal_a: 'Pterygoid canal a.', buccinator: 'Buccinator m.',
  costocervical_t: 'Costocervical trunk', ant_spinal_a: 'Ant. spinal a.',
  cervical_spinal_cord: 'Cervical spinal cord', cervical_spinal_dura: 'Spinal dura', cervical_spinal_roots: 'Spinal nerve roots', cervical_drg: 'Cervical DRG',
  pituitary_gland: 'Pituitary gland', pineal_gland: 'Pineal gland', glenoid_labrum: 'Glenoid labrum',
  // v5.3 Upper Limb, Foot/Knee, Cardiac Valves, Bronchi & Pelvic Organ Additions
  radius: 'Radius', ulna: 'Ulna', scaphoid: 'Scaphoid', lunate: 'Lunate', triquetrum: 'Triquetrum',
  pisiform: 'Pisiform', trapezium: 'Trapezium', trapezoid: 'Trapezoid', capitate: 'Capitate', hamate: 'Hamate',
  elbow_capsule: 'Elbow capsule', wrist_capsule: 'Wrist capsule', inteross_mem_forearm: 'Interosseous memb.',
  antebrachial_fascia: 'Antebrachial fascia', flexor_retinaculum_hand: 'Flexor retinaculum (TCL)',
  extensor_retinaculum_hand: 'Extensor retinaculum', palmar_aponeurosis: 'Palmar aponeurosis',
  dorsal_fascia_hand: 'Dorsal hand fascia',
  brachialis: 'Brachialis', brachioradialis: 'Brachioradialis', anconeus: 'Anconeus',
  pronator_teres_hum: 'Pronator teres', pronator_teres_uln: 'Pronator teres (deep)',
  supinator: 'Supinator', pronator_quadratus: 'Pronator quadratus',
  fcr: 'FCR', palmaris_longus: 'Palmaris longus', fcu_hum: 'FCU', fcu_uln: 'FCU (ulnar)',
  fds_hu: 'FDS', fds_rad: 'FDS (radial)', fdp: 'FDP', fpl: 'FPL',
  ecrl: 'ECRL', ecrb: 'ECRB', extensor_digitorum: 'Ext. digitorum',
  extensor_digiti_min: 'EDM', ecu_hum: 'ECU', ecu_uln: 'ECU (ulnar)',
  apl: 'APL', epb: 'EPB', epl: 'EPL', extensor_indicis: 'Ext. indicis',
  apb: 'Thenar (APB)', adm_hand: 'Hypothenar (ADM)',
  bicipitoradial_bursa: 'Bicipitoradial bursa', triceps_bursa: 'Olecranon bursa',
  carpal_flexor_sheath: 'Carpal flexor sheath',
  radial_a: 'Radial a.', ulnar_a: 'Ulnar a.', comm_inteross_a: 'Common inteross. a.', post_inteross_a: 'Post. inteross. a.',
  radial_v: 'Radial vv.', ulnar_v: 'Ulnar vv.', med_cubital_v: 'Med. cubital v.', med_antebrach_v: 'Med. antebrachial v.',
  deep_radial_n: 'PIN (deep radial n.)', sup_radial_n: 'Superficial radial n.',
  ant_inteross_n: 'AIN', lat_antebrach_cut_n: 'LABCN', post_antebrach_cut_n: 'PABCN',
  palmar_cut_median_n: 'Palmar cut. median n.', dorsal_cut_ulnar_n: 'Dorsal cut. ulnar n.',
  hoffa_fat_pad: 'Hoffa fat pad', suprapatellar_bursa: 'Suprapatellar bursa',
  plantar_aponeurosis: 'Plantar aponeurosis', tendon_sheaths_foot: 'Foot tendon sheaths',
  tendon_sheaths_hand: 'Hand tendon sheaths',
  aortic_valve: 'Aortic valve', mitral_valve: 'Mitral valve', tricuspid_valve: 'Tricuspid valve', pulmonary_valve: 'Pulmonary valve',
  papillary_muscles_rv: 'RV papillary mm.', papillary_muscles_lv: 'LV papillary mm.',
  main_lobar_bronchi_r: 'R. bronchi', main_lobar_bronchi_l: 'L. bronchi',
  segmental_bronchi_r: 'R. seg. bronchi', segmental_bronchi_l: 'L. seg. bronchi',
  pubic_symphysis: 'Pubic symphysis', biceps_fem_sup_bursa: 'Biceps fem. bursa',
  corpus_cavernosum_r: 'R. corpus cavernosum', corpus_cavernosum_l: 'L. corpus cavernosum',
  corpus_spongiosum: 'Corpus spongiosum', testis_r: 'R. testis', testis_l: 'L. testis',
  // v5.6 Stage 1 Precision & Ungrouped Structures
  iliopect_arch: 'Iliopectineal arch',
  ansa_cervicalis: 'Ansa cervicalis', anterior_jugular_v: 'Ant. jugular v.',
  dorsal_scap_a: 'Dorsal scapular a.', scm_sternal: 'Sternal SCM', scm_clavicular: 'Clavicular SCM',
  suprapleural_membrane: 'Suprapleural mem.', thoracic_duct_l: 'Thoracic duct',
  ppg: 'Pterygopalatine g.', greater_palatine_n: 'Greater palatine n.', psa_n: 'Post. sup. alveolar n.',
  masseter_tendinous_septa: 'Masseter septa',
  eye_anterior_segment: 'Eye ant. segment', eye_posterior_segment: 'Eye post. segment', ciliary_body: 'Ciliary body',
  sbrn: 'SBRN', deltoid_intramuscular_septa: 'Deltoid septa',
  dciv: 'DCIV', ipgn: 'IPGN', rfn: 'RFN',
  vl_tn_cpn_septum: 'Vloka septum',
  rectus_femoris_central_apo: 'RF central apo.', gastroc_soleus_apo: 'Gastroc-soleus apo.',
  interpectoral_fascia: 'Interpectoral f.', pectoserratus_fascia: 'Pectoserratus f.', subserratus_fascia: 'Subserratus f.',
  gallbladder_lumen: 'GB lumen (bile)', stomach_lumen: 'Stomach lumen', colon_lumen: 'Colon lumen', bladder_lumen: 'Bladder lumen',
};

async function decodeGzB64(b64: string): Promise<ArrayBuffer> {
  const bin = atob(b64);
  const buf = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) buf[i] = bin.charCodeAt(i);
  const stream = new Blob([buf]).stream().pipeThrough(new DecompressionStream('gzip'));
  return new Response(stream).arrayBuffer();
}

async function loadDataSource(
  bundleKey: 'shell' | BodyRegionId,
  manifestPath: string,
  glbPath: string
): Promise<{ manifest: Manifest; glb: string | ArrayBuffer }> {
  const baseOverride = getModelsBaseOverride();
  if (!baseOverride) {
    const sb = window.__SB_BUNDLE;
    if (sb?.manifests?.[bundleKey] && sb?.glbsGzB64?.[bundleKey]) {
      return {
        manifest: sb.manifests[bundleKey],
        glb: await decodeGzB64(sb.glbsGzB64[bundleKey]),
      };
    }
    if (bundleKey === 'hip' && window.__SP_GLB_GZ_B64 && window.__SP_MANIFEST) {
      return { manifest: window.__SP_MANIFEST, glb: await decodeGzB64(window.__SP_GLB_GZ_B64) };
    }
    if (bundleKey === 'hip' && window.__SP_GLB_B64 && window.__SP_MANIFEST) {
      const bin = atob(window.__SP_GLB_B64);
      const buf = new Uint8Array(bin.length);
      for (let i = 0; i < bin.length; i++) buf[i] = bin.charCodeAt(i);
      return { manifest: window.__SP_MANIFEST, glb: buf.buffer };
    }
  }
  const resolvedManifest = resolveModelsUrl(manifestPath, baseOverride);
  const resolvedGlb = resolveModelsUrl(glbPath, baseOverride);
  const manifest = await (await fetch(resolvedManifest)).json();
  return { manifest, glb: resolvedGlb };
}

/* ------------------------------------------------------------- renderer */
const canvas = $<HTMLCanvasElement>('gl');
const IS_TOUCH_TABLET = (navigator.maxTouchPoints || 0) > 1 || /iPad|iPhone|Android/i.test(navigator.userAgent);
const INIT_QP = new URLSearchParams(location.search);
const INITIAL_QUALITY_TIER: QualityTier = (
  IS_TOUCH_TABLET && !INIT_QP.has('tier') && !INIT_QP.has('quality') && !INIT_QP.has('static')
) ? 'standard' : 'high';
const DPR = Math.min(window.devicePixelRatio || 1, IS_TOUCH_TABLET ? 1.5 : 2);
let renderer!: THREE.WebGLRenderer;
const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(28, 1, 0.005, 8);
let controls!: OrbitControls;
function markShadowDirty() {
  if (renderer) renderer.shadowMap.needsUpdate = true;
  dirty3D = true;
}

let cachedCanvasW = window.innerWidth;
let cachedCanvasH = window.innerHeight;
function initRenderer() {
  const preserveDrawingBuffer = !IS_TOUCH_TABLET || INIT_QP.has('static') || INIT_QP.has('capture');
  renderer = new THREE.WebGLRenderer({ canvas, antialias: DPR < 1.5, alpha: true, powerPreference: 'high-performance', preserveDrawingBuffer });
  renderer.setPixelRatio(DPR);
  cachedCanvasW = canvas.clientWidth || window.innerWidth;
  cachedCanvasH = canvas.clientHeight || window.innerHeight;
  renderer.setSize(cachedCanvasW, cachedCanvasH, false);
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.NeutralToneMapping;
  renderer.toneMappingExposure = 1.05;
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.autoUpdate = false;
  renderer.shadowMap.needsUpdate = true;
  renderer.shadowMap.type = THREE.BasicShadowMap;
  renderer.localClippingEnabled = true;
  renderer.autoClear = false;
  controls = new OrbitControls(camera, $('view3d'));
  controls.enableDamping = true;
  controls.dampingFactor = 0.22;
  controls.zoomSpeed = 0.8;
}

scene.add(new THREE.HemisphereLight(0xf4f1ec, 0x5c4a40, 0.85));
const key = new THREE.DirectionalLight(0xfff4e6, 2.7);
key.position.set(-0.35, 0.75, 0.85);
key.castShadow = true;
key.shadow.mapSize.set(1024, 1024);
key.shadow.bias = -0.0004;
key.shadow.normalBias = 0.0015;
(key.shadow as any).intensity = 0.55;
Object.assign(key.shadow.camera, { left: -0.45, right: 0.45, top: 0.55, bottom: -0.45, near: 0.05, far: 3.2 });
scene.add(key, key.target);
const fill = new THREE.DirectionalLight(0xdfe8ff, 0.78);
fill.position.set(0.5, 0.2, 0.5);
scene.add(fill);
const rim = new THREE.DirectionalLight(0xffffff, 0.85);
rim.position.set(0.1, 0.5, -0.7);
scene.add(rim);

const clipPlane = new THREE.Plane(new THREE.Vector3(0, 1, 0), 1e3);

/* ----------------------------------------------------------------- state */
let activeRegion: BodyRegionId = 'neck_bp';
let activeSide: BodyLaterality = 'right';
let wholeBodyOverview = false;

let shellGroup: THREE.Group | null = null;
let shellMeshes: Record<string, THREE.Mesh> = {};
const pods = new Map<BodyRegionId, LoadedPod>();
const podPromises = new Map<BodyRegionId, Promise<LoadedPod>>();

let structs: StructureMeta[] = [];
let anatomy: { root: THREE.Group; structures: Structure[] };
let label: LabelMap, boneLabel: LabelMap, sim: USSim, display: USDisplay;
let skin: THREE.Mesh | null = null;
let landmarks: Record<string, THREE.Vector3> = {};
const pose = new ProbePose();
let preset: Preset = PRESETS[0];
let frame: PlaneFrame | null = null;
let probeGroup = new THREE.Group();
let builtProbeKind: ProbeKind | null = null;
const probeHolder = new THREE.Group();
scene.add(probeHolder);

function disposeObject3D(root: THREE.Object3D) {
  root.traverse((o) => {
    const m = o as THREE.Mesh;
    if (m.geometry) m.geometry.dispose();
    if (m.material) {
      if (Array.isArray(m.material)) m.material.forEach((mt) => mt.dispose());
      else m.material.dispose();
    }
  });
}

let rtPlane = new THREE.WebGLRenderTarget(16, 16, {
  minFilter: THREE.LinearFilter, magFilter: THREE.LinearFilter, depthBuffer: false,
});
const planeMat = new THREE.RawShaderMaterial({
  glslVersion: THREE.GLSL3,
  uniforms: { tMap: { value: rtPlane.texture } },
  vertexShader: /* glsl */ `
    precision highp float;
    uniform mat4 modelMatrix, viewMatrix, projectionMatrix;
    in vec3 position; in vec2 uv; out vec2 vUv;
    void main(){ vUv = uv; gl_Position = projectionMatrix * (viewMatrix * (modelMatrix * vec4(position, 1.0))); }`,
  fragmentShader: /* glsl */ `
    precision highp float; precision highp sampler2D;
    uniform sampler2D tMap; in vec2 vUv; out vec4 fragColor;
    void main(){ fragColor = texture(tMap, vUv); }`,
  transparent: true, side: THREE.DoubleSide, depthWrite: false,
  polygonOffset: true, polygonOffsetFactor: -2, polygonOffsetUnits: -2,
});
const planeMesh = new THREE.Mesh(new THREE.PlaneGeometry(1, 1), planeMat);
planeMesh.matrixAutoUpdate = false;
planeMesh.renderOrder = 5;
scene.add(planeMesh);

const OUTLINE_N = 48;
const outlinePos = new Float32Array((OUTLINE_N + 1) * 2 * 3);
const outlineAttr = new THREE.BufferAttribute(outlinePos, 3);
outlineAttr.setUsage(THREE.DynamicDrawUsage);
const outlineGeo = new THREE.BufferGeometry();
outlineGeo.setAttribute('position', outlineAttr);
const outline = new THREE.LineLoop(outlineGeo, new THREE.LineBasicMaterial({ color: 0xff8a3d, transparent: true, opacity: 0.85 }));
outline.matrixAutoUpdate = false;
outline.frustumCulled = false;
scene.add(outline);

// 3D needle + local anaesthetic fluid bolus meshes
const needleGeo = new THREE.CylinderGeometry(0.00055, 0.00055, 1, 12);
const needleMesh = new THREE.Mesh(needleGeo, new THREE.MeshStandardMaterial({ color: '#eef3f7', metalness: 0.30, roughness: 0.22 }));
const needleHub = new THREE.Mesh(new THREE.CylinderGeometry(0.0022, 0.0018, 0.012, 14), new THREE.MeshStandardMaterial({ color: '#2ea86f', roughness: 0.35 }));
needleMesh.add(needleHub);
needleMesh.visible = false;
needleMesh.renderOrder = 6;
scene.add(needleMesh);

const injMesh = new THREE.Mesh(new THREE.SphereGeometry(1, 24, 16), new THREE.MeshPhysicalMaterial({
  color: '#46cfff', emissive: '#10506b', emissiveIntensity: 0.25, transparent: true, opacity: 0.45, roughness: 0.15, depthWrite: false,
}));
injMesh.visible = false;
injMesh.renderOrder = 6;
scene.add(injMesh);

let dirty3D = true, dirtySim = true, dirtyUS = true, dirtyAnim = false;
let activePhysTex: THREE.DataTexture | null = null;
let lastPhysStatsMs = 0;
let physFpsEma = 60;
let orbitActive = false, lastLabelReadMs = 0;
let labelTimer: number | null = null;
let showLabels = true, cutOn = false, camAuto = true;
let probeMode: 'orbit' | 'probe' = 'orbit';
let draggingProbe = false, hoveringProbe = false, userMovedProbe = false;
let sweepPlaying = false, sweepT = 1, lastTick = performance.now(), lastLungAnimMs = performance.now();
let phoneTracker: HostPhoneTracker | null = null;
let frozen = false;
const ui = { depthCm: 3.4, gain: -6, kind: 'hockey' as ProbeKind, focusCm: 2.2 };
const needleState = { on: false, adv: 95, injMl: 0 };
let infoBuf = new Uint8Array(LABEL_W * LABEL_H * 4);
const centralIdsBuf = new Uint16Array(LABEL_W * LABEL_H);
let hasLabelBuf = false;
let structIdxMap = new Map<string, number>();
const seenBone = new Uint8Array(LABEL_W);
const firstBoneRow = new Int16Array(LABEL_W);
const boneRun = new Uint8Array(LABEL_W);
const seenLung = new Uint8Array(LABEL_W);
const labelWidthCache = new Map<string, number>();

// SonoBody v4.0 Core State, Profiler, Biomechanics, Overlays & Sweeps
const stateStore = new SimulationStateStore();
const simClock = new SimulationClock();
let qualityTier: QualityTier = INITIAL_QUALITY_TIER;
let visualStyle: VisualStyle = 'atlas';
let activeVariantId: AnatomicalVariantId = 'canonical';
let bpContinuousSweep = false;
let showContours = false;
let contourMode: ContourRenderMode = 'outline';
let contourOpacity = 0.55;
let cleanImage = false;
let extraIndentMm = 0;
let tgcBandsDb: [number, number, number] = [0, 0, 0];
let sriStrength = 1.0;
let randomSeed = 1337;
let elecNoiseEnabled = true;
let physSlowMo = false;
const physToggles: PhysiologicalMotionToggles = { ...DEFAULT_PHYSIOLOGICAL_TOGGLES };

let pendingForceSim = false;
let controlsSettling = false;
let diagnosticViewGen = 0;
let sliceHasPleura = false;
let sliceMaxRespWeight = 0;
let sliceHasArtery = false;
let sliceHasHeart = false;
let cachedProfilerSnap: ReturnType<RuntimeProfiler['snapshot']> | null = null;
let cachedProfilerSnapAtMs = -Infinity;
const worldFeaturesCache = new Map<string, { rigidBones: RigidBoneCollider[]; vessels: CompliantVesselFeature[] }>();
const groupedIdsBuf = new Uint16Array(LABEL_W * LABEL_H);
let parentIdLut = new Uint16Array(1);
let respWeightLut = new Float32Array(1);
let parentIdLutTupleKey = '';
let structWorldCenters = new Float32Array(0);
let labelReadRev = 0;
let cachedSelContoursKey = '';
let cachedSelContours: Map<string, StructureContour> | null = null;
let sortedActiveStructuresInSlice: string[] = [];
let lastTubeRespExcursionM = 0;
let cachedContours = new Map<string, StructureContour>();
let cachedContoursReady = false;
let shellSkinMat: THREE.MeshStandardMaterial | null = null;
const shellLandmarkMats = new Map<string, THREE.MeshStandardMaterial>();
let probeSphereDirty = true;
const _probeWorldSphere = new THREE.Sphere();
const _probeWorldBox = new THREE.Box3();

const profiler = new RuntimeProfiler({
  initialTier: INITIAL_QUALITY_TIER,
  autoAdapt: false,
  onContextLost: () => {
    dirty3D = false;
    dirtySim = false;
    dirtyUS = false;
  },
  onContextRestored: () => {
    if (sim) sim.invalidateGpuState();
    if (display) display.invalidateGpuState();
    markShadowDirty();
    pendingForceSim = true;
    dirtySim = true;
    dirtyUS = true;
  },
});
const anatomicalRenderer = new AnatomicalRenderer('atlas');
const contactSolver = new FiniteFootprintContactSolver();
let activeSkinSampler: SkinSurfaceSampler | null = null;
const deformField = new DeformationField();
const examController = new ExamModeController();
let lastExamReport: ExamEvaluationReport | null = null;
let lastContactMetrics: ContactMetrics = {
  state: 'FULL_CONTACT',
  contactAreaFrac: 1,
  couplingQuality: 1,
  indentationM: 0,
  heelToeAngleDeg: 0,
  tangentialSlideM: 0,
  leftContactFrac: 1,
  rightContactFrac: 1,
};
let lastOfflineStatus: { verified: boolean; missing: string[]; version: string } = {
  verified: false,
  missing: ['unverified'],
  version: '6.2.0',
};
const MOBILE_SPLIT_MQ = '(max-width: 900px), (orientation: portrait), ((pointer: coarse) and (max-width: 1180px))';
const DESKTOP_SITE_PHONE_MQ = '(orientation: portrait) and (min-width: 600px) and (max-aspect-ratio: 3/5)';
const isMobileViewport = () => window.matchMedia(MOBILE_SPLIT_MQ).matches;
const isDesktopSitePhoneViewport = () => window.matchMedia(DESKTOP_SITE_PHONE_MQ).matches;
let rightTab: 'controls' | 'phone' = 'controls';
let mobileDrawerOpen = false;
let desktopDrawerCollapsed = false;
let overlaysHidden = false;
let lastViewportMobile = isMobileViewport();
let classifiedStructures: ClassifiedSliceStructure[] = [];
let lastAppliedDeformRev = -1;
const bpTraj = getBrachialPlexusTrajectory();
const wholeBodyStream = new WholeBodyStreamManager<LoadedPod>({
  initialRegion: 'neck_bp',
  maxResidentPods: (IS_TOUCH_TABLET || window.innerWidth <= 980) ? 3 : 4,
});
let diagnosticOverrideActive = false;
let activeDiagnosticView: DiagnosticViewSpec | null = null;
let refOverlay: RefOverlayController | null = null;
function rebuildStructIdxMap() {
  structIdxMap = new Map(structs.map((s, i) => [s.id, i + 1]));
}
type Lab = { text: string; ax: number; ay: number; color: string; pri: number; visibilityClass?: string; sid?: string; category?: string; area?: number; isRequired?: boolean; fullName?: string; landmarkWorld?: [number, number, number] };
let labels: Lab[] = [];
const prevLabelState = new Map<string, { ax: number; ay: number; dirIdx: number; dist: number }>();
const structureHighlighter = new StructureHighlightController();
let selectedStructureId: string | null = null;
let selectedLabelText: string | null = null;
let selectedLandmarkWorld: [number, number, number] | null = null;
let selectedMatchedMeshes: THREE.Mesh[] = [];
let selectedTemporarilyRevealed = false;
let applyingHighlight = false;
let hoveredLabelId: string | null = null;
let hoveredLabelText: string | null = null;
let renderedLabelBoxes: RenderedLabelBox[] = [];
const _beaconVec = new THREE.Vector3();
const _beaconBox = new THREE.Box3();
const _beaconCenter = new THREE.Vector3();
const _beaconNdc = new THREE.Vector3();
const _catColorMap: Record<string, string> = {
  nerve: '#ffd84a', articular_nerve: '#4ce69e', artery: '#ff6a5c', vein: '#7aa2ff',
  muscle: '#ffb1a1', fascia: '#bfe7ff', bone: '#fff2d6', ligament: '#f1e6cc',
  capsule: '#f1e6cc', labrum: '#d3eef7', pleura: '#7ee8ff', lung: '#5bc8f5',
  airway: '#b8e2f2', gland: '#ffa89e', cartilage: '#d9eef7', bursa: '#9fd7ee',
  viscus: '#e59a8e', bowel: '#dfaa94', heart: '#ef767a', blood: '#d94854', brain: '#ebc1ba',
  eye: '#9de0fa', meninges: '#d8edf9', fluid_viscus: '#7fd4f7', fat: '#f2dfa6',
};

const RANK: Record<string, number> = {
  skin: -1, fat: 0, bursa: 0.5, muscle: 1, lung: 2, node: 2, cartilage: 4,
  capsule: 4, ligament: 4, labrum: 5, fascia: 5, gland: 5, viscus: 5, bowel: 5, brain: 5,
  articular_nerve: 6, pleura: 6, nerve: 6, heart: 6, eye: 6, meninges: 6, fluid_viscus: 6,
  airway: 7, blood: 7, vein: 7, artery: 7, bone: 8,
};

function labelEntriesForPod(pod: LoadedPod) {
  return pod.structures.map((s) => ({
    mesh: s.mesh,
    index: s.index,
    rank: s.meta.id === 'psoas_tendon' || s.meta.id === 'psoas_tendon_l' ? 5 : (RANK[s.meta.category] ?? 1),
  }));
}

function boneEntriesForPod(pod: LoadedPod) {
  return pod.structures.filter((s) => s.meta.category === 'bone').map((s) => ({ mesh: s.mesh, index: s.index }));
}

let hostBridge: HostPlatformBridge | null = null;
let activePodIds: BodyRegionId[] = [];
let activeTupleKey = '';
let activePodWindowGen = 0;
const tubeFieldPacker = new AnalyticTubeFieldPacker();
const inFlightActivePodFetch = new Set<BodyRegionId>();

function hasAnalyticCurveForId(id: string): boolean {
  const ds = getCachedNeurovascularCurves();
  if (!ds.allCurves.length) return false;
  for (const c of ds.allCurves) {
    if (c.primitiveType === 'analytic_tube' && (c.id === id || c.masterId === id)) return true;
  }
  return false;
}

function rankForStructure(meta: StructureMeta): number {
  return (meta.id === 'psoas_tendon' || meta.id === 'psoas_tendon_l') ? 5 : (RANK[meta.category] ?? 1);
}

function bindActivePodWindow(windowIds: BodyRegionId[], force = false): boolean {
  const loadedPods: LoadedPod[] = [];
  for (const rid of windowIds) {
    const p = pods.get(rid);
    if (p) loadedPods.push(p);
  }
  if (loadedPods.length === 0) return false;
  const loadedIds = loadedPods.map((p) => p.region);
  const tupleKey = loadedIds.join('+');
  if (!force && tupleKey === activeTupleKey) return false;

  const merged = mergeActivePodTables(loadedPods, {
    rankFor: rankForStructure,
    hasAnalyticCurveForId: (id) => hasAnalyticCurveForId(id),
  });
  structs = merged.structs;
  structIdxMap = merged.structIdxMap;
  structWorldCenters = new Float32Array(merged.structs.length * 3);
  for (let i = 0; i < merged.structs.length; i++) {
    const meta = merged.structs[i];
    if (meta.center && meta.center.length >= 3) {
      const pReg = merged.structPodRegions[i] ?? loadedPods[0].region;
      const [ox, oy, oz] = REGION_DEFS[pReg].podWorldOffset;
      const cOff = i * 3;
      structWorldCenters[cOff] = meta.center[0] + ox;
      structWorldCenters[cOff + 1] = meta.center[1] + oy;
      structWorldCenters[cOff + 2] = meta.center[2] + oz;
    }
  }
  hasLabelBuf = false;
  cachedContoursReady = false;
  cachedContours.clear();
  cachedSelContoursKey = '';
  cachedSelContours = null;
  sortedActiveStructuresInSlice = [];
  parentIdLutTupleKey = '';
  sliceHasPleura = false;
  sliceMaxRespWeight = 0;
  sliceHasArtery = false;
  sliceHasHeart = false;
  worldFeaturesCache.clear();
  label.setEntries(merged.solidEntries);
  label.setSheetEntries(merged.sheetEntries);
  label.setVisibility((m) => m.userData.sid !== 'skin' && m.userData.category !== 'pleura');
  label.syncTransforms();
  boneLabel.setEntries(merged.boneEntries);
  boneLabel.syncTransforms();
  const physTable = buildPhysicalMediumTable(merged.structs);
  const nextPhysTex = createPhysicalMediumTexture(THREE, physTable);
  const prevPhysTex = activePhysTex;
  activePhysTex = nextPhysTex;
  sim.updatePod(merged.tissueTex, label, boneLabel, nextPhysTex);
  prevPhysTex?.dispose();
  let hasThoracicAir = false;
  for (let i = 0; i < merged.structs.length; i++) {
    const mdl = tissueFor(merged.structs[i]).model;
    if (mdl === MODEL.LUNG || mdl === MODEL.AIRWAY) {
      hasThoracicAir = true;
      break;
    }
  }
  (sim as unknown as { setHasThoracicAir?: (hasAir: boolean) => void }).setHasThoracicAir?.(hasThoracicAir);
  activePodIds = loadedIds;
  activeTupleKey = tupleKey;
  featuresForWorldSide(loadedPods[0], activeSide);
  return true;
}

function syncAnalyticTubeFieldForFrame(curFrame: PlaneFrame) {
  const ds = getCachedNeurovascularCurves();
  const hasAnalytic = ds.allCurves.some((c) => c.primitiveType === 'analytic_tube');
  const respExcursionM = sim.getRespiratoryExcursionM();
  lastTubeRespExcursionM = respExcursionM;
  if (!hasAnalytic) {
    if (Number(sim.common.uTubeSegCount.value) > 0) sim.setAnalyticTubes(0);
    return;
  }
  const curves: typeof ds.allCurves = [];
  for (const rid of activePodIds) {
    const list = ds.curvesByRegion[rid];
    if (list) curves.push(...list);
  }
  const excludedSids = new Set<string>(['skin', ...sim.getExcludedSids()]);
  const priorityById = new Map<string, number>();
  const respWeightById = new Map<string, number>();
  for (const c of curves) {
    const sid = structIdxMap.get(c.id) ?? (c.masterId ? structIdxMap.get(c.masterId) : undefined);
    const meta = sid ? structs[sid - 1] : undefined;
    if (meta) priorityById.set(c.id, rankForStructure(meta));
    const rw = getRespiratoryExcursionWeight(c.id, meta?.category ?? c.category);
    if (rw > 0) respWeightById.set(c.id, rw);
  }
  const curVariant = activeVariantId;
  const variantOffsetFn = curVariant === 'canonical'
    ? undefined
    : (structureId: string, region: BodyRegionId, ptLocalM: readonly [number, number, number]): [number, number, number] =>
        computeVariantDisplacementM(curVariant, region, structureId, [ptLocalM[0], ptLocalM[1], ptLocalM[2]]);
  const cDefOn = Number(sim.common.uDeformOn.value) > 0.5;
  const cDefIndent = Number(sim.common.uDeformIndent.value) || 0;
  const deform = cDefOn && cDefIndent > 1e-6
    ? {
        enabled: true,
        origin: sim.common.uDeformOrigin.value as THREE.Vector3,
        dir: sim.common.uDeformDir.value as THREE.Vector3,
        indentM: cDefIndent,
        radiusM: Number(sim.common.uDeformRadius.value) || 0.024,
      }
    : undefined;
  const packOpts = {
    side: activeSide,
    bilateralNative: Boolean(ds.bilateralNative),
    elevSlabM: 0.008,
    excludedSids,
    priorityById,
    respWeightById,
    variantOffsetFn,
    deform,
    respExcursionM,
  };
  const packed = tubeFieldPacker.pack(curves, curFrame, structIdxMap, packOpts);
  sim.setAnalyticTubes(packed.segCount, packed.segData, packed.tileData);
}

function syncActivePodWindowForFrame(curFrame: PlaneFrame) {
  if (wholeBodyOverview) return;
  const aabb = computeScanPlaneAABBWorldM(curFrame);
  const desired = resolveActivePodWindow(activeRegion, aabb);
  const desiredLoaded = desired.filter((r) => pods.has(r));
  if (desiredLoaded.length > 0 && desiredLoaded[0] === activeRegion) {
    if (bindActivePodWindow(desiredLoaded, false)) {
      dirtySim = true;
      dirtyUS = true;
    }
  }
  const curGen = activePodWindowGen;
  for (const rid of desired) {
    if (pods.has(rid) || inFlightActivePodFetch.has(rid)) continue;
    inFlightActivePodFetch.add(rid);
    void ensurePodLoaded(rid).then(() => {
      inFlightActivePodFetch.delete(rid);
      if (wholeBodyOverview || curGen !== activePodWindowGen || !frame) return;
      const reAabb = computeScanPlaneAABBWorldM(frame);
      const reDesired = resolveActivePodWindow(activeRegion, reAabb);
      if (reDesired.includes(rid)) {
        const reLoaded = reDesired.filter((r) => pods.has(r));
        if (reLoaded.length > 0 && bindActivePodWindow(reLoaded, false)) {
          evictPodsFromCandidates(wholeBodyStream.getEvictionCandidates(activePodIds));
          syncAnalyticTubeFieldForFrame(frame);
          dirtySim = true;
          dirtyUS = true;
        }
      }
    }).catch(() => {
      inFlightActivePodFetch.delete(rid);
    });
  }
  syncAnalyticTubeFieldForFrame(curFrame);
}

/** Pure pod-local -> Three.js world anatomical placement (NO X mirroring across midline). */
function anatomyLocalToWorld(v: THREE.Vector3, region: BodyRegionId = activeRegion): THREE.Vector3 {
  const [ox, oy, oz] = REGION_DEFS[region].podWorldOffset;
  return new THREE.Vector3(v.x + ox, v.y + oy, v.z + oz);
}

/** Canonical Right-side local pose / right-canonical landmark -> active side probe world coords (reflects probe only). */
function podLocalToWorld(v: THREE.Vector3, region: BodyRegionId = activeRegion, side: BodyLaterality = activeSide): THREE.Vector3 {
  const [ox, oy, oz] = REGION_DEFS[region].podWorldOffset;
  const s = side === 'left' ? -1 : 1;
  return new THREE.Vector3(s * (v.x + ox), v.y + oy, v.z + oz);
}

function podVecToWorld(v: THREE.Vector3, side: BodyLaterality = activeSide): THREE.Vector3 {
  return new THREE.Vector3(side === 'left' ? -v.x : v.x, v.y, v.z);
}

function syncPodLaterality(pod: LoadedPod, _side: BodyLaterality) {
  // v5.1: All pods are native bilateral midline asymmetric meshes (X=0); NEVER scale X by -1.
  pod.mirroredX = false;
  const [ox, oy, oz] = REGION_DEFS[pod.region].podWorldOffset;
  pod.root.scale.set(1, 1, 1);
  pod.root.position.set(ox, oy, oz);
  pod.root.updateMatrixWorld(true);
}

async function loadBodyShell(): Promise<void> {
  try {
    const { manifest, glb } = await loadDataSource('shell', 'models/body_shell_manifest.json', 'models/body_shell.glb');
    const root = await loadRegionalGlbScene(glb);
    shellGroup = root;
    shellMeshes = {};
    const shellColors: Record<string, string> = {
      shell_skeleton: '#e6dac4',
      shell_lungs: '#7fcbe9',
      shell_trachea: '#8fc2dc',
      shell_heart: '#b03030',
      shell_liver: '#8a352b',
      shell_kidneys: '#7d3330',
      shell_spleen: '#6d2c48',
      shell_stomach: '#d18374',
      shell_bladder: '#d2ab7e',
      shell_eyes: '#edf4fa',
      shell_tongue: '#cf6c6b',
      shell_skin: '#dfb89e',
    };
    const knownIds = new Set(manifest.structures.map((s) => s.id));
    if (shellSkinMat) {
      shellSkinMat.dispose();
    }
    for (const m of shellLandmarkMats.values()) {
      m.dispose();
    }
    shellLandmarkMats.clear();
    shellSkinMat = new THREE.MeshStandardMaterial({
      color: '#dfb89e',
      roughness: 0.72,
      transparent: true,
      opacity: 0.0,
      depthWrite: false,
      side: THREE.FrontSide,
    });
    const disposedGltfMats = new Set<THREE.Material>();
    root.traverse((obj) => {
      const mesh = obj as THREE.Mesh;
      if (!mesh.isMesh) return;
      const oldMats = Array.isArray(mesh.material) ? mesh.material : (mesh.material ? [mesh.material] : []);
      for (const om of oldMats) {
        if (!disposedGltfMats.has(om)) {
          disposedGltfMats.add(om);
          om.dispose();
        }
      }
      const sid =
        (mesh.userData?.id as string | undefined) ||
        mesh.name ||
        (mesh.parent?.userData?.id as string | undefined) ||
        mesh.parent?.name ||
        '';
      if (!sid || !knownIds.has(sid)) return;
      mesh.castShadow = false;
      mesh.receiveShadow = false;
      if (sid === 'shell_skin') {
        mesh.renderOrder = 2;
        mesh.material = shellSkinMat!;
      } else {
        mesh.renderOrder = 1;
        const colorHex = shellColors[sid] ?? '#cfd6dc';
        let mat = shellLandmarkMats.get(colorHex);
        if (!mat) {
          mat = new THREE.MeshStandardMaterial({
            color: colorHex,
            vertexColors: false,
            roughness: 0.42,
            transparent: true,
            opacity: 0.16,
            depthWrite: false,
            side: THREE.DoubleSide,
          });
          shellLandmarkMats.set(colorHex, mat);
        }
        mesh.material = mat;
      }
      shellMeshes[sid] = mesh;
    });
    scene.add(shellGroup);
    updateShellAppearance();
  } catch (err) {
    console.warn('Whole-body shell unavailable:', err);
  }
}

function updateShellAppearance() {
  if (!shellGroup) return;
  if (shellSkinMat) {
    shellSkinMat.opacity = wholeBodyOverview ? 0.16 : 0.0;
  }
  const landmarkOpacity = wholeBodyOverview ? 0.78 : 0.16;
  for (const mat of shellLandmarkMats.values()) {
    mat.opacity = landmarkOpacity;
  }
  for (const [sid, mesh] of Object.entries(shellMeshes)) {
    mesh.visible = sid === 'shell_skeleton' ? true : wholeBodyOverview;
  }
}

function featuresForWorldSide(
  pod: LoadedPod,
  side: BodyLaterality,
): { rigidBones: RigidBoneCollider[]; vessels: CompliantVesselFeature[] } {
  const key = `${activeTupleKey || pod.region}|${side}`;
  const cached = worldFeaturesCache.get(key);
  if (cached) return cached;
  const rigidBones: RigidBoneCollider[] = [];
  const vessels: CompliantVesselFeature[] = [];
  const sourcePods: LoadedPod[] = [];
  if (activePodIds.length > 0) {
    for (const pid of activePodIds) {
      const p = pods.get(pid);
      if (p) sourcePods.push(p);
    }
  }
  if (sourcePods.length === 0) sourcePods.push(pod);
  for (const p of sourcePods) {
    const [ox, oy, oz] = REGION_DEFS[p.region].podWorldOffset;
    for (const b of p.rigidBones) {
      rigidBones.push({
        ...b,
        centerM: [b.centerM[0] + ox, b.centerM[1] + oy, b.centerM[2] + oz],
      });
    }
    for (const v of p.vessels) {
      vessels.push({
        ...v,
        centerM: [v.centerM[0] + ox, v.centerM[1] + oy, v.centerM[2] + oz],
        axisDir: v.axisDir ? [v.axisDir[0], v.axisDir[1], v.axisDir[2]] : undefined,
      });
    }
  }
  const built = { rigidBones, vessels };
  worldFeaturesCache.set(key, built);
  return built;
}

function evictPodsFromCandidates(candidates: readonly BodyRegionId[]): void {
  if (wholeBodyOverview || !candidates.length) return;
  const disposedGeos = new Set<THREE.BufferGeometry>();
  const disposedMats = new Set<THREE.Material>();
  const disposeMesh = (mesh: THREE.Mesh | null | undefined) => {
    if (!mesh) return;
    if (mesh.geometry && !disposedGeos.has(mesh.geometry)) {
      disposedGeos.add(mesh.geometry);
      mesh.geometry.dispose();
    }
    if (mesh.material) {
      const mats = Array.isArray(mesh.material) ? mesh.material : [mesh.material];
      for (const mt of mats) {
        if (mt && !disposedMats.has(mt)) {
          disposedMats.add(mt);
          mt.dispose();
        }
      }
    }
  };
  for (const evictId of candidates) {
    if (evictId === activeRegion) continue;
    if (activePodIds.includes(evictId)) continue;
    if (podPromises.has(evictId) || inFlightActivePodFetch.has(evictId)) continue;
    const pod = pods.get(evictId);
    if (!pod) continue;
    structureHighlighter.clearForMeshes(pod.structures.map((s) => s.mesh));
    selectedMatchedMeshes = selectedMatchedMeshes.filter((m) => !pod.structures.some((s) => s.mesh === m));
    scene.remove(pod.root);
    pod.root.traverse((obj) => {
      const m = obj as THREE.Mesh;
      if (m.geometry || m.material) disposeMesh(m);
    });
    if (pod.skin) disposeMesh(pod.skin);
    const maybeTex = pod.tissueTex as unknown as { dispose?: () => void };
    if (typeof maybeTex?.dispose === 'function') maybeTex.dispose();
    pod.basePositions.clear();
    pods.delete(evictId);
    for (const wk of Array.from(worldFeaturesCache.keys())) {
      if (wk.includes(evictId)) worldFeaturesCache.delete(wk);
    }
    wholeBodyStream.markEvicted(evictId);
  }
}

function syncSkinSamplerFromActiveSkin() {
  activeSkinSampler = skin ? createMeshSkinSampler(skin) : null;
}

async function ensurePodLoaded(regionId: BodyRegionId): Promise<LoadedPod> {
  const cached = pods.get(regionId);
  if (cached) return cached;
  const inflight = podPromises.get(regionId);
  if (inflight) return inflight;

  const p = (async () => {
    try {
      const def = REGION_DEFS[regionId];
      const { manifest, glb } = await loadDataSource(regionId, def.manifestPath, def.glbPath);
      const loaded = await loadAnatomy(glb, manifest.structures, [clipPlane]);
      const lm: Record<string, THREE.Vector3> = {};
      for (const [k, v] of Object.entries(manifest.landmarks)) {
        lm[k] = new THREE.Vector3(v[0], v[1], v[2]);
      }
      loaded.root.position.set(...def.podWorldOffset);
      loaded.root.visible = false;
      scene.add(loaded.root);
      loaded.root.updateMatrixWorld(true);

      let podSkin: THREE.Mesh | null = null;
      for (const s of loaded.structures) {
        if (s.meta.id === 'skin') podSkin = s.mesh;
      }
      const tissueTable = buildImmutableTissueTable(manifest.structures);
      const tissueTex = tissueTable.data;
      const basePositions = new Map<THREE.BufferGeometry, Float32Array>();
      const { rigidBones, vessels } = buildBiomechanicsFeaturesFromStructures(manifest.structures);

      const pod: LoadedPod = {
        region: regionId,
        structs: manifest.structures,
        landmarks: lm,
        root: loaded.root,
        structures: loaded.structures,
        skin: podSkin,
        tissueTable,
        tissueTex,
        mirroredX: false,
        basePositions,
        rigidBones,
        vessels,
      };
      if (visualStyle !== 'atlas') {
        applyVisualStyle(pod.structures, visualStyle, undefined, wholeBodyOverview ? false : cutOn, null);
      }
      pods.set(regionId, pod);
      wholeBodyStream.markPodLoaded(regionId, pod);
      return pod;
    } catch (err) {
      wholeBodyStream.markPodError(regionId, err instanceof Error ? err.message : String(err));
      throw err;
    } finally {
      podPromises.delete(regionId);
    }
  })();
  podPromises.set(regionId, p);
  return p;
}

/* ------------------------------------------------------------------ boot */
async function boot() {
  if (isControllerMode()) {
    window.location.replace('./sonobody_phone_probe.html' + window.location.search + window.location.hash);
    return;
  }
  const qp = new URLSearchParams(location.search);
  const qPresetId = qp.get('preset');
  const qRegion = qp.get('region');
  const qSide = qp.get('side');
  const qTier = qp.get('tier') ?? qp.get('quality');
  const qCompound = qp.get('compound');
  const qSeed = qp.get('seed');
  const qStatic = qp.get('static');
  if (qSide === 'left' || qSide === 'right') activeSide = qSide;

  let initPreset = PRESETS.find((x) => x.id === qPresetId) ?? PRESETS[0];
  let startWholeBody = false;
  if (qRegion === 'whole_body') {
    startWholeBody = true;
  } else if (!qPresetId && qRegion && qRegion in REGION_DEFS) {
    initPreset = PRESETS.find((x) => x.region === qRegion) ?? initPreset;
  }
  activeRegion = initPreset.region;

  initRenderer();
  hostBridge = createHostPlatformBridge(canvas);
  profiler.attachWebGL2(renderer.getContext() as WebGL2RenderingContext, canvas);
  loadMsg('Loading whole-body anatomy shell & pod…');
  const [pod] = await Promise.all([ensurePodLoaded(activeRegion), loadBodyShell(), loadNeurovascularCurves()]);
  syncPodLaterality(pod, activeSide);
  pod.root.visible = true;
  structs = pod.structs;
  rebuildStructIdxMap();
  landmarks = pod.landmarks;
  anatomy = { root: pod.root, structures: pod.structures };
  skin = pod.skin;
  syncSkinSamplerFromActiveSkin();
  const [ox, oy, oz] = REGION_DEFS[activeRegion].podWorldOffset;
  pose.setPodCenter(new THREE.Vector3(ox, oy, oz));
  pose.setSideSign(activeSide);

  LAYERS = REGION_DEFS[activeRegion].layerDefs.map((d) => ({ ...d }));
  DISSECT_HIDE = REGION_DEFS[activeRegion].dissectHide;
  anatomicalRenderer.bindStructures(pod.structures);
  anatomicalRenderer.setCutOn(cutOn);
  applySkinDisplay();
  setPodCutSide(anatomy.structures, cutOn);

  loadMsg('Building ultrasound simulator…');
  label = new LabelMap([], 512, false);
  boneLabel = new LabelMap([], 512, true);
  sim = new USSim(pod.tissueTex, label, boneLabel);
  bindActivePodWindow([activeRegion], true);
  display = new USDisplay(sim);

  buildUI();
  initProbeDrag();
  initSplitDrag();
  initPhysicsBar();
  initUSInspector();

  const validTiers: QualityTier[] = ['compat', 'standard', 'high', 'research'];
  if (qTier && validTiers.includes(qTier as QualityTier)) {
    applyQualityTier(qTier as QualityTier);
  } else {
    applyQualityTier(INITIAL_QUALITY_TIER);
  }
  if (qCompound === 'off' || qCompound === 'medium' || qCompound === 'high') {
    sim.compoundMode = qCompound;
    const cSel = document.getElementById('compoundSel') as HTMLSelectElement | null;
    if (cSel) cSel.value = qCompound;
  }
  if (qStatic === '1' || qSeed !== null) {
    const parsedSeed = qSeed !== null && Number.isFinite(Number(qSeed)) ? Number(qSeed) : 1337;
    applyDeterministicSeed(parsedSeed);
  }

  const phoneBtn = $('phoneBtn');
  if (skin) {
    phoneTracker = new HostPhoneTracker($('phoneDrawer'), {
      pose,
      skin,
      camera,
      onUserMovedProbe: () => {
        userMovedProbe = true;
        camAuto = false;
        syncSliders();
      },
      onPoseChanged: () => {
        if (frozen) return;
        dirtySim = true;
        dirty3D = true;
        dirtyUS = true;
      },
      onFreezeChanged: (f) => {
        frozen = f;
        dirtyUS = true;
      },
      onTrackingChanged: () => {
        applySkinDisplay();
        syncDrawerUI(false);
        dirty3D = true;
      },
      onBodyAspectChanged: (_aspect, pos, target) => {
        camera.position.fromArray(pos);
        controls.target.fromArray(target);
        controls.update();
        dirty3D = true;
      },
    });
    $('phoneDrawer').querySelector('#ppClose')?.addEventListener('click', () => {
      if (isMobileViewport()) mobileDrawerOpen = false;
      else rightTab = 'controls';
      syncDrawerUI();
    });
    $('phoneDrawer').querySelector('#ppHideBtn')?.addEventListener('click', () => {
      if (isMobileViewport()) mobileDrawerOpen = false;
      else desktopDrawerCollapsed = true;
      syncDrawerUI();
    });
  }
  window.matchMedia(MOBILE_SPLIT_MQ).addEventListener?.('change', () => syncDrawerUI());
  const openDrawerTab = (tab: 'controls' | 'phone', toggleIfActive = false) => {
    const mobile = isMobileViewport();
    const currentlyShown = mobile ? mobileDrawerOpen : !desktopDrawerCollapsed;
    if (toggleIfActive && currentlyShown && rightTab === tab) {
      if (mobile) mobileDrawerOpen = false;
      else desktopDrawerCollapsed = true;
    } else {
      rightTab = tab;
      if (mobile) mobileDrawerOpen = true;
      else desktopDrawerCollapsed = false;
    }
    syncDrawerUI();
  };
  $('tabControlsBtn').onclick = () => openDrawerTab('controls');
  $('tabPhoneBtn').onclick = () => openDrawerTab('phone');
  $('controlsBtn').onclick = () => openDrawerTab('controls', true);
  phoneBtn.onclick = () => {
    if (!phoneTracker) return;
    openDrawerTab('phone', true);
  };
  $('hideControlsBtn').onclick = () => {
    if (isMobileViewport()) mobileDrawerOpen = false;
    else desktopDrawerCollapsed = true;
    syncDrawerUI();
  };
  $('drawerBackdrop').onclick = () => {
    mobileDrawerOpen = false;
    syncDrawerUI();
  };
  $('toggleOverlaysBtn').onclick = () => setOverlaysHidden(!overlaysHidden);
  $('restoreOverlaysFab').onclick = () => setOverlaysHidden(false);
  syncDrawerUI(false);

  applyLayers();
  await applyPreset(initPreset);
  updateEducationDisclosure();
  populateVariantSelector(activeRegion);
  if (startWholeBody) {
    enterWholeBodyOverview();
  }

  const studio = qp.get('studio');
  if (studio) {
    document.body.classList.add('studio');
    cutOn = false; planeMesh.visible = false; outline.visible = false; probeHolder.visible = false;
    camAuto = false;
    const cams: Record<string, [number[], number[]]> = {
      ant: [[-0.025, 0.02, 0.60], [-0.025, -0.025, 0.0]],
      antlat: [[-0.26, 0.06, 0.30], [0.0, 0.0, 0.0]],
      close: [[-0.05, 0.03, 0.24], [0.0, 0.0, 0.01]],
      deep: [[-0.06, 0.03, 0.30], [-0.005, 0.005, 0.0]],
      sup: [[-0.08, 0.36, 0.20], [0.0, 0.0, 0.0]],
    };
    const [pos, tgt] = cams[studio] ?? cams.ant;
    camera.position.fromArray(pos.map((v, idx) => (idx === 1 ? v + oy : v)));
    controls.target.fromArray([tgt[0] + ox, tgt[1] + oy, tgt[2] + oz]);
    controls.update();
    setTimeout(() => window.dispatchEvent(new Event('resize')), 50);
  }
  $('loading').style.display = 'none';
  window.addEventListener('resize', () => {
    cachedCanvasW = canvas.clientWidth || window.innerWidth;
    cachedCanvasH = canvas.clientHeight || window.innerHeight;
    renderer.setSize(cachedCanvasW, cachedCanvasH, false);
    if (isMobileViewport() !== lastViewportMobile) {
      syncDrawerUI();
    } else {
      layoutUS();
      dirty3D = dirtyUS = true;
    }
  });
  controls.addEventListener('start', () => { orbitActive = true; controlsSettling = true; });
  controls.addEventListener('end', () => { orbitActive = false; controlsSettling = true; });
  controls.addEventListener('change', () => { dirty3D = true; });
  markShadowDirty();

  initOfflineSupport();

  window.__SP_APP = {
    setPreset: (id: string) => { const p = PRESETS.find((x) => x.id === id); if (p) return applyPreset(p); },
    setRegion: (r: BodyRegionId) => activateRegion(r),
    setWholeBody: () => enterWholeBodyOverview(),
    setSide: (s: BodyLaterality) => setLaterality(s),
    getRegion: () => activeRegion,
    getSide: () => activeSide,
    isWholeBody: () => wholeBodyOverview,
    setMode: (m: number) => {
      display.mode = m;
      document.querySelectorAll('#modes button').forEach((b, i) => b.classList.toggle('on', i === m));
      if (frame) {
        if (planeMesh.visible) display.renderPlane(renderer, rtPlane);
        if (shouldReadLabels()) {
          computeLabels(false);
          publishSimulationSnapshot();
        }
        dirtyUS = true; dirty3D = true;
      } else {
        dirtySim = true; dirtyUS = true;
      }
    },
    setProbeMode: (m: 'orbit' | 'probe') => setProbeMode(m),
    setNeedle: (on: boolean, adv = 95, injMl = 0) => {
      needleState.on = on; needleState.adv = adv; needleState.injMl = injMl;
      ($('needleOn') as HTMLInputElement).checked = on;
      ($('needleAdv') as HTMLInputElement).value = String(adv); $('needleAdvOut').textContent = `${adv}%`;
      ($('injMl') as HTMLInputElement).value = String(injMl); $('injMlOut').textContent = `${injMl}mL`;
      syncNeedle(); dirtySim = true; dirtyUS = true; dirty3D = true;
    },
    pose, sim, display, presets: PRESETS, phoneTracker,
    store: stateStore, clock: simClock, profiler,
    anatomicalRenderer, contactSolver, deformField, examController,
    setQualityTier: (t: QualityTier) => applyQualityTier(t),
    getQualityTier: () => qualityTier,
    setVisualStyle: (s: VisualStyle) => applyVisualStyleMode(s),
    getVisualStyle: () => visualStyle,
    selectStructure: (id: string | null) => selectStructureForIdentification(id),
    getSelectedStructureId: () => selectedStructureId,
    getRenderedLabelBoxes: () => renderedLabelBoxes.map((b) => ({ ...b })),
    setIndentationMm: (mm: number) => applyIndentationMm(mm),
    getIndentationMm: () => extraIndentMm,
    setPhysiology: (opts: { paused?: boolean; slowMo?: boolean; reset?: boolean; respiration?: boolean; cardiac?: boolean; vein?: boolean }) => {
      if (opts.respiration !== undefined) {
        physToggles.respirationEnabled = opts.respiration;
        const el = document.getElementById('physResp') as HTMLInputElement | null;
        if (el) el.checked = opts.respiration;
      }
      if (opts.cardiac !== undefined) {
        physToggles.cardiacPulseEnabled = opts.cardiac;
        const el = document.getElementById('physCardiac') as HTMLInputElement | null;
        if (el) el.checked = opts.cardiac;
      }
      if (opts.vein !== undefined) {
        physToggles.veinCompressionEnabled = opts.vein;
        const el = document.getElementById('physVein') as HTMLInputElement | null;
        if (el) el.checked = opts.vein;
      }
      if (opts.reset) simClock.resetPhase();
      if (opts.slowMo !== undefined) {
        physSlowMo = opts.slowMo;
        simClock.setTimeScale(physSlowMo ? 0.25 : 1.0);
        document.getElementById('physSlowBtn')?.classList.toggle('on', physSlowMo);
      }
      if (opts.paused !== undefined) {
        simClock.setPaused(opts.paused);
        const btn = document.getElementById('physPauseBtn');
        if (btn) btn.textContent = simClock.isPaused() ? '▶ Resume Motion' : '⏸ Pause Motion';
      }
      dirtySim = true; dirtyUS = true;
    },
    setExamMode: (on: boolean, reveal = false) => setExamModeActive(on, reveal),
    getLastExamReport: () => lastExamReport,
    setCleanImage: (on: boolean) => applyCleanImage(on),
    setContours: (on: boolean, mode?: ContourRenderMode, opacity?: number) => {
      showContours = on;
      if (mode) contourMode = mode;
      if (opacity !== undefined) contourOpacity = Math.max(0, Math.min(1, opacity));
      const chk = document.getElementById('contourToggle') as HTMLInputElement | null;
      if (chk) chk.checked = on;
      if (frame && shouldReadLabels()) computeLabels(true);
      dirtyUS = true;
      publishSimulationSnapshot();
    },
    setThreeBandTgc: (nearDb: number, midDb: number, farDb: number) => {
      tgcBandsDb = [nearDb, midDb, farDb];
      sim.setThreeBandTgc(nearDb, midDb, farDb);
      dirtySim = true; dirtyUS = true;
    },
    setSriStrength: (s: number) => {
      sriStrength = Math.max(0, Math.min(1, s));
      sim.setSriStrength(sriStrength);
      dirtySim = true; dirtyUS = true;
    },
    setVariant: (id: AnatomicalVariantId) => applyActiveVariant(id),
    setDeterministicSeed: (seed: number | null) => applyDeterministicSeed(seed),
    setBpContinuousSweep: (on: boolean) => setBpTrajectoryEnabled(on),
    applySweep: (t: number) => { sweepT = t; applySweep(t); },
    getCapabilities: () => probeCapabilities(canvas),
    getHostCapabilities: () => hostBridge ? hostBridge.getCapabilities() : Promise.reject(new Error('hostBridge uninitialized')),
    getHostBridge: () => hostBridge,
    getActivePods: () => [...activePodIds],
    getProfilerSummary: () => profiler.snapshot(),
    getOfflineStatus: () => ({ ...lastOfflineStatus }),
    getPodTissueIntegrity: (r?: BodyRegionId) => {
      const target = r ? pods.get(r) : pods.get(activeRegion);
      if (!target) return null;
      return {
        region: target.region,
        hash: target.tissueTable.hash,
        intact: target.tissueTable.verifyIntegrity(),
        simWorkingHash: sim.getTissueTableHash(),
        floatLen: target.tissueTable.data.length,
        sourceC5Sample: target.structs.findIndex((s) => s.id === 'bp_c5'),
      };
    },
    simulateDelayedRegionLoad: async (staleRegionId: BodyRegionId, delayMs = 150) => {
      const staleGen = stateStore.beginAsyncLoad();
      const stalePod = await ensurePodLoaded(staleRegionId);
      await new Promise((res) => setTimeout(res, Math.max(20, delayMs)));
      const dropped = !stateStore.isLoadCurrent(staleGen);
      if (!dropped) {
        await activateRegion(staleRegionId);
      }
      return {
        dropped,
        staleGen,
        staleRegion: stalePod.region,
        currentActiveGen: stateStore.getActiveLoadGeneration(),
        activeRegion,
        activeSimHash: sim.getTissueTableHash(),
      };
    },
    debug: {
      setMode: (mode: DebugModeName) => {
        display.setDebugMode(mode);
        const sel = document.getElementById('debugModeSel') as HTMLSelectElement | null;
        if (sel) sel.value = mode;
        dirtyUS = true;
      },
      getMode: () => {
        const names: DebugModeName[] = ['off', 'impedance', 'atten', 'reflectivity', 'label', 'fibre', 'lamella', 'normals', 'scatter', 'envelope'];
        return names[display.debugMode] ?? 'off';
      },
      setCompound: (mode: 'high' | 'medium' | 'off') => {
        sim.compoundMode = mode;
        const sel = document.getElementById('compoundSel') as HTMLSelectElement | null;
        if (sel) sel.value = mode;
        dirtySim = true;
      },
      getCompound: () => sim.compoundMode,
      setElevSlices: (n: 1 | 3) => {
        sim.elevSlices = n;
        dirtySim = true;
      },
    },
    setAcousticsMode: (mode: AcousticsMode) => {
      applyAcousticsModeUI(mode);
    },
    getAcousticsMode: () => sim.getAcousticsMode(),
    setCompareSplit: (on: boolean, rightMode?: AcousticsMode, splitX?: number) => {
      applyCompareSplitUI(on, rightMode, splitX);
    },
    getCompareSplit: () => display.getCompareSplit(),
    getPhysTableHash: () => sim.getPhysTableHash(),
    setBranchEmphasisMm: (mm: number) => {
      const val = setBranchEmphasisMm(mm);
      dirty3D = true;
      return val;
    },
    getBranchEmphasisMm: () => getBranchEmphasisMm(),
    getLoadedCurveCount: () => getCachedNeurovascularCurves().allCurves.length,
    querySubResolutionBranches: () => {
      if (!frame) return [];
      const ext = sim.planeExtents();
      return querySubResolutionBranches(
        activeRegion,
        { origin: frame.origin, lat: frame.lat, depth: frame.depth, elev: frame.elev },
        Math.max(0.02, ext.uMax - ext.uMin),
        Math.max(0.02, ext.vMax - ext.vMin),
        sim.probe.freq,
        { side: activeSide, frameInPodLocal: false },
      );
    },
    setExcludedSids: (sids: string[]) => {
      const expanded = new Set<string>(sids);
      let added = true;
      while (added) {
        added = false;
        for (const s of structs) {
          if (s.parentOrganId && expanded.has(s.parentOrganId) && !expanded.has(s.id)) {
            expanded.add(s.id);
            added = true;
          }
        }
      }
      sim.setExcludedSids(Array.from(expanded));
      if (frame && !wholeBodyOverview) syncAnalyticTubeFieldForFrame(frame);
      dirtySim = true;
      dirtyUS = true;
    },
    getPodTransform: () => {
      const pod = pods.get(activeRegion);
      return {
        scaleX: pod?.root.scale.x ?? 1,
        mirroredX: pod?.mirroredX ?? false,
        position: pod?.root.position.toArray() ?? [0, 0, 0],
      };
    },
    getStreamState: () => ({
      activeRegion: wholeBodyStream.getActiveRegion(),
      loadedRegions: wholeBodyStream.getLoadedRegions(),
      lastProbeWorld: wholeBodyStream.getLastProbeWorld(),
    }),
    diagnosticViews: DIAGNOSTIC_VIEWS,
    setDiagnosticView: (id: string) => applyDiagnosticView(id),
    get3DVisibility: (sid: string) => {
      const checkAncestors = (obj: THREE.Object3D | null | undefined): boolean => {
        let cur: THREE.Object3D | null | undefined = obj;
        while (cur) {
          if (!cur.visible) return false;
          cur = cur.parent;
        }
        return Boolean(obj);
      };
      const st = anatomy?.structures.find((s) => s.meta.id === sid);
      if (st) return checkAncestors(st.mesh);
      const named = scene.getObjectByName(sid);
      return named ? checkAncestors(named) : false;
    },
    setDissect: (level: number) => {
      dissect = Math.max(0, Math.min(DISSECT_LEVELS.length - 1, Math.round(level)));
      document.querySelectorAll('.seg.dissect button').forEach((b) => {
        b.classList.toggle('on', (b as HTMLElement).dataset.v === String(dissect));
      });
      applyLayers();
      dirty3D = true;
    },
    getLayerStates: () => LAYERS.map((l) => ({ name: l.name, on: l.on })),
    setLayerOn: (name: string, on: boolean) => {
      const idx = LAYERS.findIndex((l) => l.name === name);
      if (idx < 0) return false;
      LAYERS[idx].on = on;
      rebuildLayerControls();
      applyLayers();
      dirty3D = true;
      return true;
    },
    setCameraPosTarget: (pos: [number, number, number], target: [number, number, number]) => {
      camera.position.set(pos[0], pos[1], pos[2]);
      controls.target.set(target[0], target[1], target[2]);
      controls.update();
      dirty3D = true;
    },
    inspectUsAtPlane: (uM: number, vM: number) => lookupSliceHitAtPlane(uM, vM),
    getSliceLabels: () =>
      labels.map((l) => ({
        text: l.text,
        sid: l.sid ?? '',
        category: l.category ?? '',
        area: l.area ?? 0,
        pri: Number(l.pri.toFixed(2)),
        ax: l.ax,
        ay: l.ay,
      })),
    setOverlaysHidden: (hidden: boolean) => setOverlaysHidden(hidden),
    setDrawerOpen: (open: boolean, tab?: 'controls' | 'phone') => {
      if (tab) rightTab = tab;
      if (isMobileViewport()) mobileDrawerOpen = open;
      else desktopDrawerCollapsed = !open;
      syncDrawerUI();
    },
  };
  updateViewportRects();
  requestAnimationFrame(loop);
}

function shouldReadLabels(): boolean {
  return !cleanImage && (showLabels || showContours || examController.isActive() || display.mode === MODES.OVERLAY);
}

function syncDrawerUI(relayout = true) {
  const mobile = isMobileViewport();
  lastViewportMobile = mobile;
  const isTracking = Boolean(phoneTracker?.isTracking());
  const drawerVisible = mobile ? mobileDrawerOpen : !desktopDrawerCollapsed;
  const isPhoneVisible = drawerVisible && rightTab === 'phone';
  const controlsPane = document.getElementById('controlsPane');
  if (controlsPane) controlsPane.hidden = (rightTab === 'phone');
  if (phoneTracker && phoneTracker.isOpen() !== isPhoneVisible) {
    phoneTracker.setOpen(isPhoneVisible);
  }
  document.getElementById('tabControlsBtn')?.classList.toggle('on', rightTab === 'controls');
  document.getElementById('tabPhoneBtn')?.classList.toggle('on', rightTab === 'phone');
  const backdrop = document.getElementById('drawerBackdrop');
  const controlsBtn = document.getElementById('controlsBtn');
  const phoneBtn = document.getElementById('phoneBtn');
  if (mobile) {
    document.body.classList.toggle('mobile-drawer-open', mobileDrawerOpen);
    document.body.classList.remove('drawer-collapsed');
    if (backdrop) backdrop.hidden = !mobileDrawerOpen;
    controlsBtn?.classList.toggle('on', mobileDrawerOpen && rightTab === 'controls');
    phoneBtn?.classList.toggle('on', (mobileDrawerOpen && rightTab === 'phone') || isTracking);
  } else {
    document.body.classList.toggle('drawer-collapsed', desktopDrawerCollapsed);
    document.body.classList.remove('mobile-drawer-open');
    if (backdrop) backdrop.hidden = true;
    controlsBtn?.classList.toggle('on', !desktopDrawerCollapsed && rightTab === 'controls');
    phoneBtn?.classList.toggle('on', (!desktopDrawerCollapsed && rightTab === 'phone') || isTracking);
  }
  if (relayout) {
    const prevW3 = cachedR3.w, prevH3 = cachedR3.h, prevWU = cachedRU.w, prevHU = cachedRU.h;
    layoutUS();
    if (!mobile || cachedR3.w !== prevW3 || cachedR3.h !== prevH3 || cachedRU.w !== prevWU || cachedRU.h !== prevHU) {
      dirty3D = dirtyUS = true;
    }
  }
}

function setOverlaysHidden(hidden: boolean) {
  overlaysHidden = hidden;
  document.body.classList.toggle('overlays-hidden', hidden);
  const btn = document.getElementById('toggleOverlaysBtn');
  if (btn) {
    btn.classList.toggle('on', hidden);
    btn.setAttribute('aria-pressed', hidden ? 'true' : 'false');
  }
  const fab = document.getElementById('restoreOverlaysFab');
  if (fab) fab.hidden = !hidden;
  layoutUS();
  dirty3D = dirtyUS = true;
}

function updateOfflineBadgeUI(status: { verified: boolean; missing: string[]; version: string }) {
  lastOfflineStatus = status;
  const badge = document.getElementById('offlineBadge');
  if (!badge) return;
  if (window.__SB_BUNDLE) {
    badge.textContent = '📦 Offline Bundle';
    badge.classList.add('ok');
    badge.title = 'Self-contained offline HTML with all 7 anatomical pods embedded.';
    return;
  }
  if (status.verified && status.missing.length === 0) {
    badge.textContent = '✓ Offline Verified';
    badge.classList.add('ok');
    badge.title = `Service Worker verified all core assets in Cache Storage (${status.version}).`;
  } else {
    badge.textContent = '⚠ Cache Incomplete';
    badge.classList.remove('ok');
    badge.title = status.missing.length
      ? `Missing offline assets: ${status.missing.slice(0, 4).join(', ')}`
      : 'Verifying Service Worker cache completeness…';
  }
}

function initOfflineSupport() {
  const badge = $('offlineBadge');
  if (window.__SB_BUNDLE) {
    updateOfflineBadgeUI({ verified: true, missing: [], version: '6.2.0-standalone' });
    return;
  }
  if ('serviceWorker' in navigator && location.protocol.startsWith('http')) {
    navigator.serviceWorker.addEventListener('message', (ev) => {
      const data = ev.data;
      if (data && data.type === 'SONOBODY_OFFLINE_STATUS') {
        updateOfflineBadgeUI({
          verified: !!data.verified,
          missing: Array.isArray(data.missing) ? data.missing : [],
          version: String(data.version ?? '6.2.0'),
        });
        if (window.__SP_STATE) window.__SP_STATE.offlineStatus = lastOfflineStatus;
      }
    });
    navigator.serviceWorker.register('./sw.js').then((reg) => {
      void reg.update();
      const askStatus = () => {
        const target = navigator.serviceWorker.controller || reg.active;
        if (target) target.postMessage({ type: 'SONOBODY_CHECK_OFFLINE' });
      };
      const watchWorker = (worker: ServiceWorker | null) => {
        if (!worker) return;
        if (worker.state === 'activated') {
          askStatus();
          return;
        }
        worker.addEventListener('statechange', () => {
          if (worker.state === 'activated') askStatus();
        });
      };
      if (navigator.serviceWorker.controller || reg.active) {
        askStatus();
      } else {
        badge.textContent = '⏳ Caching…';
        badge.classList.remove('ok');
        watchWorker(reg.installing || reg.waiting);
        reg.addEventListener('updatefound', () => watchWorker(reg.installing));
      }
      void navigator.serviceWorker.ready.then(() => askStatus());
    }).catch(() => {
      updateOfflineBadgeUI({ verified: false, missing: ['sw_registration_failed'], version: '6.2.0' });
    });
  }
}

function updateEducationDisclosure() {
  const disc = REGION_VALIDATION_DISCLOSURES[activeRegion];
  const valEl = document.getElementById('modelValStatus');
  const txtEl = document.getElementById('eduNoticeText');
  const provEl = document.getElementById('modelProvenanceSummary');
  if (valEl) valEl.textContent = disc.validationStatusLabel;
  if (txtEl) txtEl.textContent = `${disc.educationNotice} Phone poses control slice sampling only.`;
  if (provEl) provEl.textContent = `${disc.provenanceSummary} · Status: ${disc.validationStatusLabel}`;
}

function applyQualityTier(tier: QualityTier) {
  qualityTier = tier;
  const qpPreset = profiler.setQualityTier(tier);
  sim.elevSlices = qpPreset.elevSlices;
  sim.compoundMode = qpPreset.compoundMode;
  document.querySelectorAll('#qualityTier button').forEach((b) => {
    b.classList.toggle('on', (b as HTMLElement).dataset.v === tier);
  });
  const cSel = document.getElementById('compoundSel') as HTMLSelectElement | null;
  if (cSel) cSel.value = qpPreset.compoundMode;
  dirtySim = true; dirtyUS = true;
}

function applyVisualStyleMode(style: VisualStyle) {
  visualStyle = style;
  if (structureHighlighter.getActiveCount() > 0) {
    structureHighlighter.clearAll();
    selectedMatchedMeshes = [];
    selectedTemporarilyRevealed = false;
  }
  anatomicalRenderer.setStyle(style);
  const activePod = pods.get(activeRegion);
  const podCut = wholeBodyOverview ? false : cutOn;
  for (const p of pods.values()) {
    if (p === activePod) continue;
    applyVisualStyle(p.structures, style, undefined, podCut, null);
  }
  applyLayers();
  document.querySelectorAll('#visualStyle button').forEach((b) => {
    b.classList.toggle('on', (b as HTMLElement).dataset.v === style);
  });
  dirty3D = true;
}

const VARIANT_ELIGIBLE_BASE_IDS = new Set([
  'bp_c5',
  'median_n',
  'ulnar_n',
  'tibial_n',
  'common_fibular_n',
]);

function applyVariantToPod(pod: LoadedPod, variantId: AnatomicalVariantId) {
  let changed = false;
  const tmpPt = new THREE.Vector3();
  const qInv = new THREE.Quaternion();
  for (const s of pod.structures) {
    const geom = s.mesh.geometry;
    const posAttr = geom.attributes.position as
      | THREE.BufferAttribute
      | THREE.InterleavedBufferAttribute
      | undefined;
    if (!posAttr) continue;
    const isWritableFloat =
      !('isInterleavedBufferAttribute' in posAttr && posAttr.isInterleavedBufferAttribute) &&
      posAttr.array instanceof Float32Array;
    const existingBase = pod.basePositions.get(geom);
    if (variantId === 'canonical') {
      if (!existingBase) continue;
      if (isWritableFloat) {
        (posAttr.array as Float32Array).set(existingBase);
        posAttr.needsUpdate = true;
      } else {
        geom.setAttribute('position', new THREE.BufferAttribute(new Float32Array(existingBase), 3));
      }
      pod.basePositions.delete(geom);
      geom.computeBoundingSphere();
      geom.computeBoundingBox();
      changed = true;
      continue;
    }
    const baseId = s.meta.id.endsWith('_l') ? s.meta.id.slice(0, -2) : s.meta.id;
    if (!existingBase && !VARIANT_ELIGIBLE_BASE_IDS.has(baseId)) continue;

    const count = posAttr.count;
    let baseArr = existingBase ?? null;
    if (!baseArr) {
      // Unpack once so KHR_mesh_quantization InterleavedBufferAttribute meshes evaluate cleanly.
      const unpacked = new Float32Array(count * 3);
      for (let i = 0; i < count; i++) {
        unpacked[i * 3] = posAttr.getX(i);
        unpacked[i * 3 + 1] = posAttr.getY(i);
        unpacked[i * 3 + 2] = posAttr.getZ(i);
      }
      baseArr = unpacked;
    }

    const sx = s.mesh.scale.x || 1;
    const sy = s.mesh.scale.y || 1;
    const sz = s.mesh.scale.z || 1;
    const px = s.mesh.position.x;
    const py = s.mesh.position.y;
    const pz = s.mesh.position.z;
    const hasRot =
      Math.abs(s.mesh.quaternion.x) > 1e-6 ||
      Math.abs(s.mesh.quaternion.y) > 1e-6 ||
      Math.abs(s.mesh.quaternion.z) > 1e-6;
    if (hasRot) qInv.copy(s.mesh.quaternion).invert();

    let floatAttr: THREE.BufferAttribute | null = existingBase && isWritableFloat ? (posAttr as THREE.BufferAttribute) : null;
    let dst: Float32Array | null = floatAttr ? (floatAttr.array as Float32Array) : null;
    let meshChanged = false;
    let anyDisp = false;

    for (let i = 0; i < count; i++) {
      const i3 = i * 3;
      const bx = baseArr[i3];
      const by = baseArr[i3 + 1];
      const bz = baseArr[i3 + 2];
      let lx = px + bx * sx;
      let ly = py + by * sy;
      let lz = pz + bz * sz;
      if (hasRot) {
        tmpPt.set(bx * sx, by * sy, bz * sz).applyQuaternion(s.mesh.quaternion);
        lx = px + tmpPt.x;
        ly = py + tmpPt.y;
        lz = pz + tmpPt.z;
      }
      const d = computeVariantDisplacementM(variantId, pod.region, s.meta.id, [lx, ly, lz]);
      if (d[0] !== 0 || d[1] !== 0 || d[2] !== 0) {
        if (!floatAttr || !dst) {
          floatAttr = new THREE.BufferAttribute(new Float32Array(baseArr), 3);
          geom.setAttribute('position', floatAttr);
          dst = floatAttr.array as Float32Array;
          pod.basePositions.set(geom, baseArr);
        }
        if (hasRot) {
          tmpPt.set(d[0], d[1], d[2]).applyQuaternion(qInv);
          dst[i3] = bx + tmpPt.x / sx;
          dst[i3 + 1] = by + tmpPt.y / sy;
          dst[i3 + 2] = bz + tmpPt.z / sz;
        } else {
          dst[i3] = bx + d[0] / sx;
          dst[i3 + 1] = by + d[1] / sy;
          dst[i3 + 2] = bz + d[2] / sz;
        }
        meshChanged = true;
        anyDisp = true;
      } else if (dst) {
        dst[i3] = bx;
        dst[i3 + 1] = by;
        dst[i3 + 2] = bz;
        meshChanged = true;
      }
    }
    if (existingBase && !anyDisp) {
      pod.basePositions.delete(geom);
    }
    if (meshChanged && floatAttr) {
      floatAttr.needsUpdate = true;
      geom.computeBoundingSphere();
      geom.computeBoundingBox();
      changed = true;
    }
  }
  if (changed) {
    label?.syncTransforms();
    boneLabel?.syncTransforms();
    markShadowDirty();
  }
}

function applyActiveVariant(variantId: AnatomicalVariantId) {
  activeVariantId = variantId;
  let anyPod = false;
  for (const pod of pods.values()) {
    applyVariantToPod(pod, variantId);
    anyPod = true;
  }
  if (anyPod) {
    stateStore.bumpAnatomyRevision();
  }
  const sel = document.getElementById('variantSel') as HTMLSelectElement | null;
  if (sel) sel.value = variantId;
  dirtySim = true; dirtyUS = true; dirty3D = true;
}

function applyIndentationMm(mm: number) {
  extraIndentMm = THREE.MathUtils.clamp(mm, -8, 15);
  const el = document.getElementById('indentMm') as HTMLInputElement | null;
  const out = document.getElementById('indentMmOut');
  if (el) el.value = String(Math.round(extraIndentMm * 10) / 10);
  if (out) out.textContent = `${extraIndentMm.toFixed(1)}mm`;
  if (extraIndentMm < 0) {
    pose.press = extraIndentMm;
  } else {
    pose.press = preset.press;
  }
  pose.apply();
  dirtySim = true; dirtyUS = true; dirty3D = true;
}

function applyCleanImage(on: boolean) {
  cleanImage = on;
  const chk = document.getElementById('cleanImgToggle') as HTMLInputElement | null;
  if (chk) chk.checked = on;
  if (on) {
    labels = [];
    renderedLabelBoxes = [];
    sortedActiveStructuresInSlice = classifiedStructures.map((c) => c.id).sort();
    selectStructureForIdentification(null);
  } else if (frame && shouldReadLabels()) {
    computeLabels(true);
  }
  dirtyUS = true;
  publishSimulationSnapshot();
}

function resolveActiveSideTargetIds(ids: readonly string[]): string[] {
  if (activeSide !== 'left') return [...ids];
  const out: string[] = [];
  const seen = new Set<string>();
  for (const lid of ids) {
    let resolved = lid;
    if (lid.endsWith('_r')) {
      const lCounter = `${lid.slice(0, -2)}_l`;
      if (structIdxMap.has(lCounter)) resolved = lCounter;
    } else if (structIdxMap.has(`${lid}_l`)) {
      resolved = `${lid}_l`;
    }
    if (!seen.has(resolved)) {
      seen.add(resolved);
      out.push(resolved);
    }
  }
  return out;
}

function setExamModeActive(on: boolean, reveal = false) {
  if (on) {
    if (!examController.isActive() || !reveal) {
      examController.startExam(
        resolveActiveSideTargetIds(preset.requiredTargets ?? preset.labels),
        resolveActiveSideTargetIds(preset.conditionalTargets ?? []),
      );
    }
    if (reveal) {
      if (frame && !hasLabelBuf) computeLabels(true);
      lastExamReport = examController.submitAndReveal(classifiedStructures);
      if (frame && shouldReadLabels()) computeLabels(true);
    } else {
      lastExamReport = null;
      selectStructureForIdentification(null);
      if (frame && shouldReadLabels()) computeLabels(true);
      labels = [];
      renderedLabelBoxes = [];
      sortedActiveStructuresInSlice = classifiedStructures.map((c) => c.id).sort();
    }
  } else {
    examController.stopExam();
    lastExamReport = null;
    if (frame && shouldReadLabels()) computeLabels(true);
    else {
      labels = [];
      sortedActiveStructuresInSlice = classifiedStructures.map((c) => c.id).sort();
    }
  }
  const panel = document.getElementById('examPanel');
  const btn = document.getElementById('examModeBtn');
  document.body.classList.toggle('exam', on);
  if (panel) panel.hidden = !on;
  if (btn) btn.classList.toggle('on', on);
  if (examController.areLabelsAndCaptionsHidden()) {
    $('caption').textContent = 'Exam Mode active — click structures on the B-mode slice before revealing answers.';
  } else {
    $('caption').textContent = preset.caption;
  }
  updateExamPanelUI();
  dirtyUS = true;
  publishSimulationSnapshot();
}

function updateExamPanelUI() {
  const scoreEl = document.getElementById('examScoreOut');
  const promptEl = document.getElementById('examPromptText');
  if (!scoreEl || !promptEl) return;
  if (!examController.isActive()) return;
  const sel = examController.getSelectedIds();
  if (lastExamReport) {
    scoreEl.textContent = `${lastExamReport.scorePct.toFixed(0)}% (${lastExamReport.hitsRequiredCount}/${lastExamReport.requiredCount})`;
    promptEl.textContent = lastExamReport.missedRequiredIds.length
      ? `Revealed! Missed required: ${lastExamReport.missedRequiredIds.join(', ')}`
      : `All ${lastExamReport.requiredCount} required structures identified!`;
  } else {
    const reqs = resolveActiveSideTargetIds(preset.requiredTargets ?? []);
    scoreEl.textContent = `${sel.length} picked`;
    promptEl.textContent = `Identify ${reqs.length} key targets: click directly on structures inside the ultrasound image.`;
  }
}

function applyDeterministicSeed(seed: number | null) {
  if (seed === null) {
    elecNoiseEnabled = true;
    display?.setElecNoise(true);
    const chk = document.getElementById('deterministicSeedChk') as HTMLInputElement | null;
    if (chk) chk.checked = false;
  } else {
    randomSeed = Math.floor(seed);
    simClock.setPaused(true);
    simClock.resetPhase();
    elecNoiseEnabled = false;
    sim.setRandomSeed(randomSeed);
    display?.setSeed(randomSeed);
    display?.setElecNoise(false);
    const chk = document.getElementById('deterministicSeedChk') as HTMLInputElement | null;
    if (chk) chk.checked = true;
  }
  dirtySim = true; dirtyUS = true;
}

function setBpTrajectoryEnabled(on: boolean) {
  bpContinuousSweep = on && activeRegion === 'neck_bp';
  const btn = document.getElementById('bpSweepToggle');
  if (btn) btn.classList.toggle('on', bpContinuousSweep);
  if (bpContinuousSweep) {
    sweepPlaying = false;
    updateSweepBtn();
    sweepT = 0;
    applySweep(0);
  } else {
    applySweep(sweepT);
  }
}

const _snapMat4 = new THREE.Matrix4();
const _snapQuat = new THREE.Quaternion();
const _negDepth = new THREE.Vector3();
let lastBeaconX = -9999;
let lastBeaconY = -9999;

function publishSimulationSnapshot(): SimulationFrame | null {
  const pod = pods.get(activeRegion);
  if (!pod || !frame || !sim) return null;
  const profile = sim.getTransducerProfile();
  const revs = stateStore.getRevisions();
  _negDepth.copy(frame.depth).negate();
  _snapMat4.makeBasis(frame.lat, _negDepth, frame.elev);
  _snapQuat.setFromRotationMatrix(_snapMat4);
  const trState = phoneTracker?.getTrackingState() ?? 'UNINITIALISED';
  const phase = simClock.snapshotPhase();
  const snap = stateStore.publish({
    timestampMs: simClock.nowMs(),
    regionId: activeRegion,
    side: activeSide,
    presetId: preset.id,
    anatomyRevision: revs.anatomyRevision,
    tissueTableRevision: revs.tissueTableRevision,
    tissueTableHash: sim.getTissueTableHash(),
    calibrationRevision: revs.calibrationRevision,
    deformationRevision: revs.deformationRevision,
    pose: {
      timestampMs: simClock.nowMs(),
      frame: 'WHOLE_BODY',
      positionM: [frame.origin.x, frame.origin.y, frame.origin.z],
      orientation: [_snapQuat.x, _snapQuat.y, _snapQuat.z, _snapQuat.w],
      contactPointM: [frame.origin.x, frame.origin.y, frame.origin.z],
      beamDirection: [frame.depth.x, frame.depth.y, frame.depth.z],
      lateralDirection: [frame.lat.x, frame.lat.y, frame.lat.z],
      elevationDirection: [frame.elev.x, frame.elev.y, frame.elev.z],
      contactDisplacementM: lastContactMetrics.indentationM,
      trackingConfidence: trState === 'TRACKED' ? 1 : (trState === 'DEGRADED' || trState === 'PREDICTED' ? 0.6 : 1),
    },
    contact: lastContactMetrics,
    trackingState: trState,
    transducerProfile: profile,
    physiologicalPhase: phase,
    visualStyle,
    qualityTier,
    randomSeed,
  });

  const activePodForState = pods.get(activeRegion);
  window.__SP_STATE = {
    schemaVersion: SCHEMA_VERSION,
    frameId: snap.frameId,
    anatomyRevision: snap.anatomyRevision,
    tissueTableRevision: snap.tissueTableRevision,
    tissueTableHash: snap.tissueTableHash,
    calibrationRevision: snap.calibrationRevision,
    deformationRevision: snap.deformationRevision,
    region: activeRegion,
    side: activeSide,
    wholeBody: wholeBodyOverview,
    presetId: preset.id,
    podScaleX: activePodForState?.root.scale.x ?? 1,
    mirroredX: activePodForState?.mirroredX ?? false,
    qualityTier,
    visualStyle,
    randomSeed,
    contact: lastContactMetrics,
    trackingState: trState,
    frame: { o: frame.origin.toArray(), l: frame.lat.toArray(), d: frame.depth.toArray(), e: frame.elev.toArray() },
    labels,
    selectedStructureId,
    classifiedStructures,
    activeStructuresInSlice: sortedActiveStructuresInSlice,
    profilerSummary: (() => {
      const nowMs = performance.now();
      if (!cachedProfilerSnap || nowMs - cachedProfilerSnapAtMs >= 250) {
        cachedProfilerSnap = profiler.snapshot();
        cachedProfilerSnapAtMs = nowMs;
      }
      return cachedProfilerSnap;
    })(),
    offlineStatus: lastOfflineStatus,
  };
  return snap;
}

/* -------------------------------------------------------------------- UI */
let LAYERS: RegionLayerDef[] = [];
let DISSECT_HIDE: string[][] = [[]];
const DISSECT_LEVELS: [string, string][] = [['0', 'Superficial'], ['1', 'Intermediate'], ['2', 'Deep']];
const DEEP_HIDE_CATS = ['node'];
let dissect = Number(new URLSearchParams(location.search).get('dissect') ?? 0);

function applySkinDisplay() {
  if (!skin) return;
  const anyOn = LAYERS.some((l) => l.on);
  const skinLayerOn = LAYERS.find((l) => l.name === 'Skin')?.on ?? false;
  const ghost = anyOn && !skinLayerOn && (probeMode === 'probe' || draggingProbe || (phoneTracker?.isTracking() ?? false));
  skin.visible = skinLayerOn || ghost;
  (skin.material as THREE.MeshPhysicalMaterial).opacity = ghost ? 0.13 : 0.22;
}

function getActiveVisiblePodsForHighlight(matchSid?: string | null): LoadedPod[] {
  const out: LoadedPod[] = [];
  const seen = new Set<BodyRegionId>();
  for (const pid of activePodIds) {
    const p = pods.get(pid);
    if (p && p.root.visible) {
      out.push(p);
      seen.add(pid);
    }
  }
  const activePod = pods.get(activeRegion);
  if (activePod && activePod.root.visible && !seen.has(activeRegion)) {
    out.push(activePod);
    seen.add(activeRegion);
  }
  if (matchSid) {
    const inVisible = out.some((p) => p.structures.some((s) => s.meta.id === matchSid));
    if (!inVisible) {
      for (const pid of activePodIds) {
        if (seen.has(pid)) continue;
        const p = pods.get(pid);
        if (p && p.structures.some((s) => s.meta.id === matchSid)) {
          out.push(p);
          seen.add(pid);
        }
      }
    }
  }
  return out;
}

function updateStructIdCardUI(temporarilyRevealed: boolean) {
  const ovl = document.getElementById('structIdOverlay3d') as HTMLElement | null;
  const titleEl = document.getElementById('structIdTitle3d') as HTMLElement | null;
  const subEl = document.getElementById('structIdSub3d') as HTMLElement | null;
  const dotEl = document.getElementById('structIdDot3d') as HTMLElement | null;
  if (!ovl || !titleEl || !subEl || !dotEl) return;

  const canShow = !!selectedStructureId && !cleanImage && examController.isRevealed() && !wholeBodyOverview;
  if (!canShow || !selectedStructureId) {
    ovl.hidden = true;
    const beacon = document.getElementById('structIdBeacon3d') as HTMLElement | null;
    if (beacon) beacon.hidden = true;
    return;
  }

  const lab = labels.find((l) => l.sid === selectedStructureId && (!selectedLabelText || l.text === selectedLabelText))
    ?? labels.find((l) => l.sid === selectedStructureId);
  const meta = structs[(structIdxMap.get(selectedStructureId) ?? 0) - 1];
  const fullName = lab?.fullName ?? meta?.name ?? selectedLabelText ?? selectedStructureId;
  const cat = lab?.category ?? meta?.category ?? 'structure';
  const color = lab?.color ?? _catColorMap[cat] ?? '#38e2ff';
  const parts: string[] = [cat.replace(/_/g, ' ')];
  if (lab) {
    parts.push(`${(lab.ay * 1000).toFixed(1)} mm`);
  }
  if (temporarilyRevealed) {
    parts.push('Revealed in 3D');
  }
  ovl.style.setProperty('--beacon-color', color);
  dotEl.style.background = color;
  titleEl.textContent = fullName;
  subEl.textContent = parts.join(' · ');
  ovl.hidden = false;
}

function updateStructIdBeacon3D() {
  const beacon = document.getElementById('structIdBeacon3d') as HTMLElement | null;
  const ovl = document.getElementById('structIdOverlay3d') as HTMLElement | null;
  if (!beacon || !ovl || ovl.hidden || !selectedStructureId || wholeBodyOverview) {
    if (beacon) beacon.hidden = true;
    return;
  }

  let hasPoint = false;
  if (selectedLandmarkWorld) {
    _beaconVec.set(selectedLandmarkWorld[0], selectedLandmarkWorld[1], selectedLandmarkWorld[2]);
    hasPoint = true;
  } else if (frame) {
    const lab = labels.find((l) => l.sid === selectedStructureId && (!selectedLabelText || l.text === selectedLabelText))
      ?? labels.find((l) => l.sid === selectedStructureId);
    if (lab) {
      _beaconVec.copy(frame.origin).addScaledVector(frame.lat, lab.ax).addScaledVector(frame.depth, lab.ay);
      hasPoint = true;
    } else {
      const cls = classifiedStructures.find((c) => c.id === selectedStructureId);
      if (cls) {
        _beaconVec.copy(frame.origin).addScaledVector(frame.lat, cls.anchorUv[0]).addScaledVector(frame.depth, cls.anchorUv[1]);
        hasPoint = true;
      }
    }
  }
  if (!hasPoint && selectedMatchedMeshes.length) {
    _beaconBox.makeEmpty();
    for (const m of selectedMatchedMeshes) {
      if (m.visible) _beaconBox.expandByObject(m);
    }
    if (!_beaconBox.isEmpty()) {
      _beaconBox.getCenter(_beaconCenter);
      _beaconVec.copy(_beaconCenter);
      hasPoint = true;
    }
  }
  if (!hasPoint) {
    beacon.hidden = true;
    return;
  }

  _beaconNdc.copy(_beaconVec).project(camera);
  if (_beaconNdc.z < -1 || _beaconNdc.z > 1) {
    beacon.hidden = true;
    return;
  }
  const r3 = cachedR3;
  const sx = (_beaconNdc.x * 0.5 + 0.5) * r3.w;
  const sy = (-_beaconNdc.y * 0.5 + 0.5) * r3.h;
  if (sx < -12 || sx > r3.w + 12 || sy < -12 || sy > r3.h + 12) {
    beacon.hidden = true;
    return;
  }
  if (Math.abs(sx - lastBeaconX) > 0.1 || Math.abs(sy - lastBeaconY) > 0.1) {
    lastBeaconX = sx;
    lastBeaconY = sy;
    beacon.style.left = '0px';
    beacon.style.top = '0px';
    beacon.style.animation = 'none';
    beacon.style.transform = `translate3d(${sx.toFixed(1)}px, ${sy.toFixed(1)}px, 0) translate(-50%, -50%)`;
  }
  beacon.hidden = false;
}

function syncSelectedStructure3D() {
  if (applyingHighlight) return;
  applyingHighlight = true;
  try {
    if (!selectedStructureId || cleanImage || (examController.isActive() && !examController.isRevealed()) || wholeBodyOverview) {
      structureHighlighter.clearAll();
      selectedMatchedMeshes = [];
      selectedTemporarilyRevealed = false;
      updateStructIdCardUI(false);
      dirty3D = true;
      return;
    }
    const visiblePods = getActiveVisiblePodsForHighlight(selectedStructureId);
    const res = structureHighlighter.applyToPods(selectedStructureId, visiblePods, cutOn);
    selectedMatchedMeshes = res.matchedMeshes;
    selectedTemporarilyRevealed = res.temporarilyRevealed;
    updateStructIdCardUI(res.temporarilyRevealed);
    updateStructIdBeacon3D();
    dirty3D = true;
    markShadowDirty();
  } finally {
    applyingHighlight = false;
  }
}

function selectStructureForIdentification(
  id: string | null,
  opts?: { labelText?: string | null; landmarkWorld?: [number, number, number] | null },
) {
  const nextId = id || null;
  const nextLabel = nextId ? (opts?.labelText ?? null) : null;
  const nextLm = nextId ? (opts?.landmarkWorld ?? null) : null;
  const changed =
    selectedStructureId !== nextId ||
    selectedLabelText !== nextLabel ||
    (!!selectedLandmarkWorld !== !!nextLm);
  selectedStructureId = nextId;
  selectedLabelText = nextLabel;
  selectedLandmarkWorld = nextLm;
  // Clear prior highlight before applyLayers() so layer visibility baseline stays authoritative.
  structureHighlighter.clearAll();
  selectedMatchedMeshes = [];
  selectedTemporarilyRevealed = false;
  if (anatomy) {
    applyLayers();
    if (!selectedStructureId) updateStructIdCardUI(false);
  } else {
    syncSelectedStructure3D();
  }
  if (changed) {
    const tip = document.getElementById('usHoverTip');
    if (tip) tip.hidden = true;
    if (window.__SP_STATE) window.__SP_STATE.selectedStructureId = selectedStructureId;
    // Pure 2D HUD redraw + 3D material highlight only — NEVER marks dirtySim (0.0 B-mode leak).
    if (frame && sim) drawHUD();
    dirty3D = true;
  }
}

function applyLayers() {
  if (!anatomy) return;
  // Restore shared materials before updating visibility so cleared wasVisible cannot revert user toggles.
  const prevSelected = selectedStructureId;
  if (!applyingHighlight && structureHighlighter.getActiveCount() > 0) {
    structureHighlighter.clearAll();
    selectedMatchedMeshes = [];
    selectedTemporarilyRevealed = false;
  }
  const vis = new Map<string, boolean>(), visId = new Map<string, boolean>();
  for (const l of LAYERS) { for (const c of l.cats) vis.set(c, l.on); for (const i of l.ids ?? []) visId.set(i, l.on); }
  const hide = new Set(DISSECT_HIDE[dissect] ?? []);
  for (const s of anatomy.structures) {
    const sid = s.meta.id;
    const baseId = sid.replace(/_(r|l)$/, '');
    let v = visId.get(sid) ?? visId.get(baseId) ?? vis.get(s.meta.category) ?? true;
    if (
      hide.has(sid) ||
      hide.has(baseId) ||
      (dissect >= 2 && DEEP_HIDE_CATS.includes(s.meta.category))
    ) v = false;
    s.mesh.visible = v;
  }
  applySkinDisplay();
  if (!applyingHighlight && prevSelected) {
    syncSelectedStructure3D();
  }
  markShadowDirty();
}

function seg(host: HTMLElement, items: [string, string][], cur: string, on: (v: string) => void) {
  host.innerHTML = '';
  for (const [v, t] of items) {
    const b = document.createElement('button');
    b.textContent = t; b.dataset.v = v;
    if (v === cur) b.classList.add('on');
    b.onclick = () => { host.querySelectorAll('button').forEach((x) => x.classList.toggle('on', x === b)); on(v); };
    host.appendChild(b);
  }
}

function setProbeMode(m: 'orbit' | 'probe') {
  probeMode = m;
  document.querySelectorAll('#viewMode button').forEach((b) => b.classList.toggle('on', (b as HTMLElement).dataset.v === m));
  $('view3d').classList.toggle('probe-mode', m === 'probe');
  $('probeHint').textContent = m === 'probe'
    ? 'Click/drag anywhere on body to scan · Right-drag or wheel to rotate · [P] Orbit mode'
    : 'Drag probe to move · Right-drag or wheel on probe to rotate · [P] Move Probe mode';
  applySkinDisplay();
  dirty3D = true;
}

function setProbeGlow(on: boolean) {
  const ring = probeGroup.getObjectByName('probeRing') as THREE.Mesh | undefined;
  if (ring) {
    const mat = ring.material as THREE.MeshStandardMaterial;
    mat.opacity = on ? 0.92 : 0.38;
    mat.emissiveIntensity = on ? 1.1 : 0.25;
  }
  const cRing = probeGroup.getObjectByName('contactRing') as THREE.Mesh | undefined;
  if (cRing) (cRing.material as THREE.MeshBasicMaterial).opacity = on ? 0.85 : 0.45;
  dirty3D = true;
}

const SLIDERS: { key: string; label: string; min: number; max: number; step: number; unit: string }[] = [
  { key: 'slide', label: 'Slide', min: -120, max: 120, step: 1, unit: 'mm' },
  { key: 'shift', label: 'Shift', min: -120, max: 120, step: 1, unit: 'mm' },
  { key: 'rotate', label: 'Rotate', min: -180, max: 180, step: 1, unit: '°' },
  { key: 'tilt', label: 'Tilt', min: -45, max: 45, step: 0.5, unit: '°' },
  { key: 'rock', label: 'Rock', min: -35, max: 35, step: 0.5, unit: '°' },
  { key: 'press', label: 'Pressure', min: 0, max: 25, step: 1, unit: 'mm' },
  { key: 'depthCm', label: 'Depth', min: 2, max: 12, step: 0.5, unit: 'cm' },
  { key: 'gain', label: 'Gain', min: -24, max: 16, step: 1, unit: 'dB' },
];
const sliderEls: Record<string, { input: HTMLInputElement; out: HTMLOutputElement }> = {};

function updateRegionTabsUI() {
  const activeKey = wholeBodyOverview ? 'whole_body' : activeRegion;
  document.querySelectorAll('#regionTabs button').forEach((b) => {
    b.classList.toggle('on', (b as HTMLElement).dataset.v === activeKey);
  });
}

function updateSideBtnUI() {
  const b = $('sideBtn');
  b.textContent = activeSide === 'left' ? '⇄ Left Side' : '⇄ Right Side';
  b.classList.toggle('left', activeSide === 'left');
}

function rebuildPresetChips() {
  const nav = $('presets');
  nav.innerHTML = '';
  const list = wholeBodyOverview ? PRESETS : PRESETS.filter((p) => p.region === activeRegion);
  for (const p of list) {
    const b = document.createElement('button');
    b.className = 'chip';
    b.dataset.id = p.id;
    const rIcon: Record<BodyRegionId, string> = {
      head_face: '🧠',
      neck_bp: '🦴',
      thorax_abd: '🫁',
      spine_pain: '⚡',
      hip: '🩺',
      lower_limb: '🦵',
      upper_limb: '💪',
    };
    b.textContent = wholeBodyOverview ? `${rIcon[p.region]} ${p.short}` : p.short;
    b.title = `${p.name} (${REGION_DEFS[p.region].shortLabel})`;
    if (!wholeBodyOverview && !diagnosticOverrideActive && p.id === preset.id) b.classList.add('on');
    b.onclick = () => void applyPreset(p);
    nav.appendChild(b);
  }
  if (!wholeBodyOverview) {
    const diagViews = DIAGNOSTIC_VIEWS.filter((v) => v.region === activeRegion);
    if (diagViews.length) {
      const sep = document.createElement('span');
      sep.className = 'diag-sep';
      nav.appendChild(sep);
      for (const dv of diagViews) {
        const b = document.createElement('button');
        b.className = 'chip diag-chip';
        b.dataset.diagId = dv.id;
        b.textContent = dv.shortLabel ?? dv.title.split('—')[0].trim();
        b.title = `${dv.title} — ${dv.description}`;
        if (diagnosticOverrideActive && activeDiagnosticView?.id === dv.id) b.classList.add('on');
        b.onclick = () => void applyDiagnosticView(dv.id);
        nav.appendChild(b);
      }
    }
  }
}

function rebuildLayerControls() {
  const lay = $('layers');
  lay.innerHTML = '';
  const ds = document.createElement('div');
  ds.className = 'seg dissect';
  ds.title = 'Layered dissection (3D view only)';
  lay.appendChild(ds);
  seg(ds, DISSECT_LEVELS, String(dissect), (v) => { dissect = Number(v); applyLayers(); });

  const allSeg = document.createElement('div');
  allSeg.className = 'seg';
  allSeg.title = 'Select or remove all 3D anatomy layers';
  const btnAll = document.createElement('button');
  btnAll.id = 'layersAllBtn';
  btnAll.textContent = '☑ Select All';
  const btnNone = document.createElement('button');
  btnNone.id = 'layersNoneBtn';
  btnNone.textContent = '✕ Clear All';
  allSeg.append(btnAll, btnNone);
  lay.appendChild(allSeg);

  const layerChecks: HTMLInputElement[] = [];
  const syncLayerAllBtns = () => {
    const allOn = LAYERS.every((x) => x.on) && dissect === 0;
    const allOff = LAYERS.every((x) => !x.on);
    btnAll.classList.toggle('on', allOn);
    btnNone.classList.toggle('on', allOff);
  };
  const setAllLayers = (on: boolean) => {
    if (on) {
      dissect = 0;
      ds.querySelectorAll('button').forEach((b) => b.classList.toggle('on', (b as HTMLElement).dataset.v === '0'));
    }
    LAYERS.forEach((x, idx) => {
      x.on = on;
      if (layerChecks[idx]) layerChecks[idx].checked = on;
    });
    syncLayerAllBtns();
    applyLayers();
  };
  btnAll.onclick = () => {
    const alreadyAll = LAYERS.every((x) => x.on) && dissect === 0;
    setAllLayers(!alreadyAll);
  };
  btnNone.onclick = () => {
    const alreadyNone = LAYERS.every((x) => !x.on);
    setAllLayers(alreadyNone);
  };

  for (const l of LAYERS) {
    const lb = document.createElement('label');
    lb.innerHTML = `<input type="checkbox" ${l.on ? 'checked' : ''}><i style="background:${l.color}"></i>${l.name}`;
    const inp = lb.querySelector('input')!;
    inp.onchange = (e) => {
      l.on = (e.target as HTMLInputElement).checked;
      syncLayerAllBtns();
      applyLayers();
    };
    layerChecks.push(inp);
    lay.appendChild(lb);
  }
  syncLayerAllBtns();
}

function populateVariantSelector(regionId: BodyRegionId) {
  const sel = document.getElementById('variantSel') as HTMLSelectElement | null;
  if (sel) {
    const list = listAnatomicalVariants(regionId);
    sel.innerHTML = '';
    for (const v of list) {
      const opt = document.createElement('option');
      opt.value = v.id;
      opt.textContent = `${v.label} (${Math.round(v.prevalenceFrac * 100)}%)`;
      opt.title = v.clinicalSignificance;
      sel.appendChild(opt);
    }
    sel.value = activeVariantId;
  }
  const bpBtn = document.getElementById('bpSweepToggle') as HTMLButtonElement | null;
  if (bpBtn) {
    bpBtn.hidden = regionId !== 'neck_bp' || wholeBodyOverview;
    bpBtn.classList.toggle('on', bpContinuousSweep && regionId === 'neck_bp');
  }
}

function updatePosBanner(p: Preset) {
  const banner = $('posBanner');
  const titleEl = $('posTitle');
  const tagEl = $('posTag');
  const bodyEl = $('posBody');
  const calEl = $('posCal');

  if (wholeBodyOverview) {
    banner.className = 'pos-banner';
    titleEl.textContent = 'Whole-Body Sonoanatomy — 38 Core Blocks Live (7 Pods)';
    tagEl.textContent = '38 Core Blocks Live';
    bodyEl.textContent = 'Full 7-pod anatomical atlas spanning Head & Craniofacial, Neck & BP, Thorax & Abdomen, Lumbar Spine & Pain, Hip & Pelvis, Lower Limb, and Upper Limb.';
    calEl.textContent = 'Click any region pod tab above (or preset chip) to enter high-resolution 3D & B-mode scanning.';
    return;
  }

  const res = resolvePositioning(p.positioning, activeSide);
  const sideWord = activeSide === 'left' ? 'Left' : 'Right';
  banner.className = p.positioning.nonNeutral ? 'pos-banner warn' : 'pos-banner';
  titleEl.textContent = `${p.short} (${sideWord}): ${p.positioning.postureTitle}`;
  tagEl.textContent = p.positioning.nonNeutral ? 'Position First' : 'Neutral Ready';
  bodyEl.textContent = res.postureSteps;
  calEl.textContent = `6-DoF VIO / Marker Cal: Tap 1 ${res.tap1Label} → Tap 2 ${res.tap2Label}`;
}

async function activateRegion(regionId: BodyRegionId, presetToApply?: Preset, fromDiagnosticView = false): Promise<void> {
  const genId = stateStore.beginAsyncLoad();
  if (!fromDiagnosticView) diagnosticViewGen++;
  const wasOverview = wholeBodyOverview;

  if (regionId === activeRegion && pods.has(regionId)) {
    const pod = pods.get(regionId)!;
    wholeBodyOverview = false;
    updateRegionTabsUI();
    if (!pod.tissueTable.verifyIntegrity()) {
      console.error('[R01] Source tissue table integrity check failed on cached region:', regionId);
    }
    syncPodLaterality(pod, activeSide);
    if (wasOverview) setPodCutSide(pod.structures, cutOn);
    for (const [rid, p] of pods) p.root.visible = rid === regionId;
    updateShellAppearance();
    updateEducationDisclosure();
    populateVariantSelector(regionId);
    markShadowDirty();
    $('loading').style.display = 'none';
    if (wasOverview || presetToApply) {
      await applyPreset(presetToApply ?? PRESETS.find((x) => x.region === regionId)!, fromDiagnosticView);
    }
    return;
  }

  const needsFetch = !pods.has(regionId);
  if (needsFetch) {
    loadMsg(`Loading ${REGION_DEFS[regionId].label} pod…`);
    $('loading').style.display = 'flex';
  }
  try {
    const pod = await ensurePodLoaded(regionId);
    if (!stateStore.isLoadCurrent(genId)) {
      return;
    }
    if (!pod.tissueTable.verifyIntegrity()) {
      console.error('[R01] Source tissue table integrity check failed on region:', regionId);
    }

    wholeBodyOverview = false;
    activeRegion = regionId;
    selectStructureForIdentification(null);
    activeVariantId = 'canonical';
    for (const p of pods.values()) applyVariantToPod(p, 'canonical');
    bpContinuousSweep = false;
    extraIndentMm = 0;
    lastAppliedDeformRev = -1;
    contactSolver.reset();

    syncPodLaterality(pod, activeSide);
    for (const [rid, p] of pods) p.root.visible = rid === regionId;
    updateShellAppearance();

    structs = pod.structs;
    rebuildStructIdxMap();
    hasLabelBuf = false;
    classifiedStructures = [];
    sortedActiveStructuresInSlice = [];
    landmarks = pod.landmarks;
    anatomy = { root: pod.root, structures: pod.structures };
    skin = pod.skin;
    syncSkinSamplerFromActiveSkin();
    const [ox, oy, oz] = REGION_DEFS[regionId].podWorldOffset;
    pose.setPodCenter(new THREE.Vector3(ox, oy, oz));
    pose.setSideSign(activeSide);
    wholeBodyStream.setActiveRegion(regionId);

    dissect = 0;
    LAYERS = REGION_DEFS[regionId].layerDefs.map((d) => ({ ...d }));
    DISSECT_HIDE = REGION_DEFS[regionId].dissectHide;
    anatomicalRenderer.bindStructures(pod.structures);
    anatomicalRenderer.setCutOn(cutOn);
    rebuildLayerControls();
    setPodCutSide(anatomy.structures, cutOn);
    applyLayers();

    // Acoustic LabelMap visibility stays strictly independent of 3D anatomical layer toggles
    activePodWindowGen++;
    bindActivePodWindow([regionId], true);
    evictPodsFromCandidates(wholeBodyStream.getEvictionCandidates(activePodIds));
    stateStore.bumpAnatomyRevision();

    updateRegionTabsUI();
    updateEducationDisclosure();
    populateVariantSelector(regionId);
    const targetPreset = presetToApply ?? PRESETS.find((x) => x.region === regionId)!;
    rebuildPresetChips();
    await applyPreset(targetPreset, fromDiagnosticView);
  } finally {
    if (stateStore.isLoadCurrent(genId) || !needsFetch) {
      $('loading').style.display = 'none';
    }
  }
}

function enterWholeBodyOverview() {
  stateStore.beginAsyncLoad();
  diagnosticViewGen++;
  activePodWindowGen++;
  $('loading').style.display = 'none';
  wholeBodyOverview = true;
  selectStructureForIdentification(null);
  updateRegionTabsUI();
  for (const p of pods.values()) {
    syncPodLaterality(p, activeSide);
    setPodCutSide(p.structures, false);
    p.root.visible = true;
  }
  updateShellAppearance();
  rebuildPresetChips();
  updatePosBanner(preset);
  populateVariantSelector(activeRegion);

  const s = activeSide === 'left' ? -1 : 1;
  camera.position.set(WHOLE_BODY_CAM.pos[0] * s, WHOLE_BODY_CAM.pos[1], WHOLE_BODY_CAM.pos[2]);
  controls.target.set(WHOLE_BODY_CAM.target[0] * s, WHOLE_BODY_CAM.target[1], WHOLE_BODY_CAM.target[2]);
  controls.update();
  camAuto = false;
  markShadowDirty();
}

async function setLaterality(side: BodyLaterality): Promise<void> {
  if (activeSide === side) return;
  activeSide = side;
  lastAppliedDeformRev = -1;
  contactSolver.reset();
  updateSideBtnUI();
  for (const p of pods.values()) syncPodLaterality(p, side);
  const [ox, oy, oz] = REGION_DEFS[activeRegion].podWorldOffset;
  pose.setPodCenter(new THREE.Vector3(ox, oy, oz));
  pose.setSideSign(side);
  syncSkinSamplerFromActiveSkin();
  label.syncTransforms();
  boneLabel.syncTransforms();
  stateStore.bumpAnatomyRevision();
  markShadowDirty();

  if (wholeBodyOverview) {
    enterWholeBodyOverview();
    const b = preset.pose(landmarks);
    pose.setBase(podLocalToWorld(b.anchor), podVecToWorld(b.lat), podVecToWorld(b.beam), preset.press);
    if (phoneTracker && skin) {
      const res = resolvePositioning(preset.positioning, activeSide);
      phoneTracker.setRegionContext({
        region: activeRegion,
        side: activeSide,
        skin,
        podWorldOffset: new THREE.Vector3(...REGION_DEFS[activeRegion].podWorldOffset),
        podCenter: pose.podCenter.clone(),
        presetId: preset.id,
        presetShort: preset.short,
        postureTitle: preset.positioning.postureTitle,
        postureSteps: res.postureSteps,
        nonNeutral: !!preset.positioning.nonNeutral,
        tap1Label: res.tap1Label,
        tap2Label: res.tap2Label,
        calWorld1: res.calWorld1,
        calWorld2: res.calWorld2,
        tagHint: preset.positioning.tagHint,
      });
    }
    dirtySim = true;
    return;
  }
  if (diagnosticOverrideActive && activeDiagnosticView) {
    await applyDiagnosticView(activeDiagnosticView.id);
    return;
  }
  const prevBpSweep = bpContinuousSweep;
  const prevSweepT = sweepT;
  await applyPreset(preset);
  if (prevBpSweep && activeRegion === 'neck_bp') {
    bpContinuousSweep = true;
    const bpBtn = document.getElementById('bpSweepToggle');
    if (bpBtn) bpBtn.classList.add('on');
    sweepT = prevSweepT;
    applySweep(prevSweepT);
  } else if (prevSweepT < 0.999) {
    sweepT = prevSweepT;
    applySweep(prevSweepT);
  }
}

function buildUI() {
  seg(
    $('regionTabs'),
    [
      ['whole_body', '🧍 Body'],
      ['head_face', 'Head·Face'],
      ['neck_bp', 'Neck·BP'],
      ['thorax_abd', 'Thorax·Abd'],
      ['spine_pain', 'Spine·Pain'],
      ['hip', 'Hip'],
      ['lower_limb', 'Lower Limb'],
      ['upper_limb', 'Upper Limb'],
    ],
    wholeBodyOverview ? 'whole_body' : activeRegion,
    (v) => {
      if (v === 'whole_body') enterWholeBodyOverview();
      else void activateRegion(v as BodyRegionId);
    }
  );
  updateSideBtnUI();
  $('sideBtn').onclick = () => void setLaterality(activeSide === 'right' ? 'left' : 'right');

  rebuildPresetChips();

  seg($('viewMode'), [['orbit', '🔄 Orbit'], ['probe', '✋ Move Probe']], probeMode, (v) => setProbeMode(v as 'orbit' | 'probe'));
  seg($('visualStyle'), [['atlas', 'Atlas'], ['dissection', 'Dissection'], ['clinical', 'Clinical']], visualStyle, (v) => {
    applyVisualStyleMode(v as VisualStyle);
  });
  seg($('qualityTier'), [['compat', 'Compat'], ['standard', 'Std'], ['high', 'High'], ['research', 'Research']], qualityTier, (v) => {
    applyQualityTier(v as QualityTier);
  });
  seg($('modes'), [['0', 'SONO'], ['1', 'ANATOMY'], ['2', 'OVERLAY'], ['3', 'SPLIT']], '0', (v) => {
    display.mode = Number(v);
    if (frame) {
      if (planeMesh.visible) display.renderPlane(renderer, rtPlane);
      if (shouldReadLabels()) {
        computeLabels(false);
        publishSimulationSnapshot();
      }
      dirtyUS = true; dirty3D = true;
    } else {
      dirtySim = true; dirtyUS = true;
    }
  });
  seg($('probeKind'), [['convex', 'Curvilinear 2–5'], ['linear', 'Linear 6–13'], ['hockey', 'Hockey 13 MHz']], ui.kind, (v) => {
    ui.kind = v as ProbeKind;
    ui.depthCm = ui.kind === 'hockey' ? 3.2 : ui.kind === 'linear' ? 4.5 : 6.5;
    ui.focusCm = Number((Math.min((ui.depthCm / 100) * 0.68, PROBES[ui.kind].focus * 1.4) * 100).toFixed(1));
    const fEl = document.getElementById('focusCm') as HTMLInputElement | null;
    const fOut = document.getElementById('focusCmOut');
    if (fEl) fEl.value = String(ui.focusCm);
    if (fOut) fOut.textContent = `${ui.focusCm.toFixed(1)}cm`;
    syncSliders(); setProbe(); dirtySim = true;
  });
  const ori = $('oriBtns');
  const oriItems: [string, () => void][] = [
    ['Transverse', () => { pose.setAnatomicalAngle(0); }],
    ['Oblique', () => { pose.setAnatomicalAngle(35); }],
    ['Sagittal', () => { pose.setAnatomicalAngle(90); }],
    ['Flip 180°', () => { pose.rotate = wrapDeg(pose.rotate + 180); pose.apply(); }],
  ];
  for (const [labelTxt, fn] of oriItems) {
    const b = document.createElement('button');
    b.textContent = labelTxt;
    b.onclick = () => { sweepPlaying = false; updateSweepBtn(); fn(); syncSliders(); dirtySim = true; };
    ori.appendChild(b);
  }

  const host = $('sliders');
  for (const s of SLIDERS) {
    const row = document.createElement('div'); row.className = 'sl';
    row.innerHTML = `<span>${s.label}</span><input type="range" min="${s.min}" max="${s.max}" step="${s.step}"><output></output>`;
    const input = row.querySelector('input')!, out = row.querySelector('output')!;
    input.oninput = () => {
      sweepPlaying = false; updateSweepBtn();
      const v = Number(input.value);
      if (s.key === 'depthCm' || s.key === 'gain') { (ui as any)[s.key] = v; if (s.key === 'depthCm') setProbe(); }
      else { (pose as any)[s.key] = v; pose.apply(); }
      out.textContent = `${v}${s.unit}`;
      if (s.key === 'gain') { display.gain = v; dirtyUS = true; } else dirtySim = true;
    };
    sliderEls[s.key] = { input, out };
    host.appendChild(row);
  }
  const reset = document.createElement('button');
  reset.textContent = 'Reset probe'; reset.className = 'chip';
  reset.onclick = () => void applyPreset(preset);
  host.appendChild(reset);

  // Physics & Signal Formation controls
  const cSel = document.getElementById('compoundSel') as HTMLSelectElement | null;
  if (cSel) {
    cSel.value = sim.compoundMode;
    cSel.onchange = () => {
      sim.compoundMode = cSel.value as 'off' | 'medium' | 'high';
      dirtySim = true; dirtyUS = true;
    };
  }
  const dbgSel = document.getElementById('debugModeSel') as HTMLSelectElement | null;
  if (dbgSel) {
    dbgSel.onchange = () => {
      display.setDebugMode(dbgSel.value as DebugModeName);
      if (planeMesh.visible && frame) display.renderPlane(renderer, rtPlane);
      dirtyUS = true; dirty3D = true;
    };
  }
  const focusEl = document.getElementById('focusCm') as HTMLInputElement | null;
  const focusOut = document.getElementById('focusCmOut');
  if (focusEl) {
    focusEl.value = String(ui.focusCm);
    if (focusOut) focusOut.textContent = `${ui.focusCm.toFixed(1)}cm`;
    focusEl.oninput = () => {
      ui.focusCm = Number(focusEl.value);
      if (focusOut) focusOut.textContent = `${ui.focusCm.toFixed(1)}cm`;
      setProbe();
      dirtySim = true; dirtyUS = true;
    };
  }
  const bindTgc = (elId: string, outId: string, bandIdx: 0 | 1 | 2) => {
    const el = document.getElementById(elId) as HTMLInputElement | null;
    const out = document.getElementById(outId);
    if (!el) return;
    el.oninput = () => {
      const val = Number(el.value);
      tgcBandsDb[bandIdx] = val;
      if (out) out.textContent = `${val}dB`;
      sim.setThreeBandTgc(tgcBandsDb[0], tgcBandsDb[1], tgcBandsDb[2]);
      dirtySim = true; dirtyUS = true;
    };
  };
  bindTgc('tgcNear', 'tgcNearOut', 0);
  bindTgc('tgcMid', 'tgcMidOut', 1);
  bindTgc('tgcFar', 'tgcFarOut', 2);

  const sriEl = document.getElementById('sriStrength') as HTMLInputElement | null;
  const sriOut = document.getElementById('sriStrengthOut');
  if (sriEl) {
    sriEl.oninput = () => {
      sriStrength = Number(sriEl.value);
      if (sriOut) sriOut.textContent = `${Math.round(sriStrength * 100)}%`;
      sim.setSriStrength(sriStrength);
      dirtySim = true; dirtyUS = true;
    };
  }
  const contourChk = document.getElementById('contourToggle') as HTMLInputElement | null;
  if (contourChk) {
    contourChk.checked = showContours;
    contourChk.onchange = () => {
      showContours = contourChk.checked;
      if (showContours && frame && shouldReadLabels()) computeLabels(true);
      dirtyUS = true;
    };
  }
  const contourModeSel = document.getElementById('contourModeSel') as HTMLSelectElement | null;
  if (contourModeSel) {
    contourModeSel.value = contourMode;
    contourModeSel.onchange = () => {
      contourMode = contourModeSel.value as ContourRenderMode;
      dirtyUS = true;
    };
  }
  const contourOpEl = document.getElementById('contourOpacity') as HTMLInputElement | null;
  if (contourOpEl) {
    contourOpEl.value = String(contourOpacity);
    contourOpEl.oninput = () => {
      contourOpacity = Number(contourOpEl.value);
      dirtyUS = true;
    };
  }
  const cleanChk = document.getElementById('cleanImgToggle') as HTMLInputElement | null;
  if (cleanChk) {
    cleanChk.checked = cleanImage;
    cleanChk.onchange = () => applyCleanImage(cleanChk.checked);
  }
  const examBtn = document.getElementById('examModeBtn');
  if (examBtn) {
    examBtn.onclick = () => setExamModeActive(!examController.isActive(), false);
  }
  const examRevBtn = document.getElementById('examRevealBtn');
  if (examRevBtn) {
    examRevBtn.onclick = () => setExamModeActive(true, true);
  }
  const examNextBtn = document.getElementById('examNextBtn');
  if (examNextBtn) {
    examNextBtn.onclick = () => {
      const list = PRESETS.filter((x) => x.region === activeRegion);
      const curIdx = list.findIndex((x) => x.id === preset.id);
      const next = list[(curIdx + 1) % Math.max(1, list.length)] ?? preset;
      void applyPreset(next).then(() => setExamModeActive(true, false));
    };
  }
  const seedChk = document.getElementById('deterministicSeedChk') as HTMLInputElement | null;
  if (seedChk) {
    seedChk.onchange = () => applyDeterministicSeed(seedChk.checked ? 1337 : null);
  }

  // Biomechanics & physiological motion controls
  const indentEl = document.getElementById('indentMm') as HTMLInputElement | null;
  if (indentEl) {
    indentEl.oninput = () => applyIndentationMm(Number(indentEl.value));
  }
  const physPause = document.getElementById('physPauseBtn');
  if (physPause) {
    physPause.onclick = () => {
      simClock.setPaused(!simClock.isPaused());
      physPause.textContent = simClock.isPaused() ? '▶ Resume Motion' : '⏸ Pause Motion';
      dirtySim = true; dirtyUS = true;
    };
  }
  const physSlow = document.getElementById('physSlowBtn');
  if (physSlow) {
    physSlow.onclick = () => {
      physSlowMo = !physSlowMo;
      simClock.setTimeScale(physSlowMo ? 0.25 : 1.0);
      physSlow.classList.toggle('on', physSlowMo);
    };
  }
  const physReset = document.getElementById('physResetBtn');
  if (physReset) {
    physReset.onclick = () => {
      simClock.resetPhase(0);
      dirtySim = true; dirtyUS = true;
    };
  }
  const bindPhysToggle = (id: string, key: keyof PhysiologicalMotionToggles) => {
    const chk = document.getElementById(id) as HTMLInputElement | null;
    if (!chk) return;
    chk.checked = physToggles[key];
    chk.onchange = () => {
      physToggles[key] = chk.checked;
      dirtySim = true; dirtyUS = true;
    };
  };
  bindPhysToggle('physResp', 'respirationEnabled');
  bindPhysToggle('physCardiac', 'cardiacPulseEnabled');
  bindPhysToggle('physVein', 'veinCompressionEnabled');

  const varSel = document.getElementById('variantSel') as HTMLSelectElement | null;
  if (varSel) {
    varSel.onchange = () => applyActiveVariant(varSel.value as AnatomicalVariantId);
  }
  bindBranchEmphasisControl(() => { dirty3D = true; });
  refOverlay = createRefOverlayController({
    drawerParent: document.getElementById('physicsGrp'),
    usPanel: $('viewUS'),
  });

  // Needle & injectate controls (optional, OFF by default)
  ($('needleOn') as HTMLInputElement).onchange = (e) => {
    needleState.on = (e.target as HTMLInputElement).checked;
    syncNeedle(); dirtySim = true; dirtyUS = true; dirty3D = true;
  };
  ($('needleAdv') as HTMLInputElement).oninput = (e) => {
    needleState.adv = Number((e.target as HTMLInputElement).value);
    $('needleAdvOut').textContent = `${needleState.adv}%`;
    syncNeedle(); if (needleState.on) { dirtySim = true; dirtyUS = true; dirty3D = true; }
  };
  ($('injMl') as HTMLInputElement).oninput = (e) => {
    needleState.injMl = Number((e.target as HTMLInputElement).value);
    $('injMlOut').textContent = `${needleState.injMl}mL`;
    syncNeedle(); if (needleState.on) { dirtySim = true; dirtyUS = true; dirty3D = true; }
  };

  // Sweep controls
  const bpBtn = document.getElementById('bpSweepToggle');
  if (bpBtn) {
    bpBtn.onclick = () => setBpTrajectoryEnabled(!bpContinuousSweep);
  }
  $('sweepPlay').onclick = () => {
    if (sweepPlaying) { sweepPlaying = false; updateSweepBtn(); return; }
    if (sweepT >= 0.995) { sweepT = 0; applySweep(0); }
    sweepPlaying = true; lastTick = performance.now(); updateSweepBtn();
  };
  ($('sweepScrub') as HTMLInputElement).oninput = (e) => {
    sweepPlaying = false; updateSweepBtn();
    sweepT = Number((e.target as HTMLInputElement).value);
    applySweep(sweepT);
  };

  // Exam mode interactive hit-testing on the ultrasound viewport
  $('viewUS').addEventListener('pointerdown', (e) => {
    if (refOverlay?.handleSimPointerDown(e)) {
      e.stopImmediatePropagation();
      return;
    }
    if (!examController.isActive() || examController.isRevealed()) return;
    if ((e.target as HTMLElement).closest('.panel-tools, .sweep-bar')) return;
    if (!hasLabelBuf || !frame) return;
    const ru = cachedRU;
    const rect = display.planeRect();
    const layout = {
      w: ru.w,
      h: Math.max(16, ru.h - 30),
      pxPerM: display.pxPerM,
      vTop: rect.vTop,
      padTop: display.padTop,
    };
    const uv = pxToPlaneCss(e.clientX - ru.left, e.clientY - ru.top, layout);
    const b = planeToBeam(uv.uM, uv.vM, sim.getTransducerProfile(), sim.probe.depth);
    if (!b.inside) return;
    const hit = hitTestSliceStructure(
      b.s,
      b.t,
      centralIdsBuf,
      LABEL_W,
      LABEL_H,
      { uMin: 0, uMax: 1, vMin: 0, vMax: 1 },
      structs,
    );
    if (hit) {
      const pLut = ensureParentIdLut();
      const parentIdx = hit.index < pLut.length ? pLut[hit.index] : hit.index;
      const parentMeta = parentIdx > 0 && parentIdx <= structs.length ? structs[parentIdx - 1] : null;
      examController.toggleSelection(parentMeta ? parentMeta.id : hit.id);
      updateExamPanelUI();
      dirtyUS = true;
    }
  });

  const structCard = document.getElementById('structIdCard3d');
  if (structCard) {
    for (const evt of ['pointerdown', 'pointerup', 'touchstart', 'wheel']) {
      structCard.addEventListener(evt, (e) => e.stopPropagation(), { passive: evt === 'wheel' });
    }
  }
  const structClearBtn = document.getElementById('structIdClearBtn');
  if (structClearBtn) {
    structClearBtn.addEventListener('pointerdown', (e) => e.stopPropagation());
    structClearBtn.addEventListener('pointerup', (e) => e.stopPropagation());
    structClearBtn.onclick = (e) => {
      e.stopPropagation();
      selectStructureForIdentification(null);
    };
  }

  // Click / tap on rendered #hud label pills to highlight that structure in 3D + 2D
  let labelTapDown: { id: number; x: number; y: number; type: string } | null = null;
  $('viewUS').addEventListener('pointerdown', (e) => {
    if (e.button !== 0 && e.pointerType === 'mouse') return;
    if ((e.target as HTMLElement).closest('.panel-tools, .sweep-bar, .us-physics-bar, .us-phys-curtain')) return;
    if ($('viewUS').classList.contains('ref-placing')) return;
    if (examController.isActive() && !examController.isRevealed()) return;
    if (display.mode === MODES.SPLIT) {
      const r = cachedRU;
      const splitX = r.left + display.split * r.w;
      if (Math.abs(e.clientX - splitX) < 18) return;
    }
    labelTapDown = { id: e.pointerId, x: e.clientX, y: e.clientY, type: e.pointerType };
  });
  $('viewUS').addEventListener('pointerup', (e) => {
    if (!labelTapDown || labelTapDown.id !== e.pointerId) return;
    const dist = Math.hypot(e.clientX - labelTapDown.x, e.clientY - labelTapDown.y);
    const pType = labelTapDown.type;
    labelTapDown = null;
    if (dist >= 8) return;
    if (cleanImage || wholeBodyOverview || (examController.isActive() && !examController.isRevealed())) return;
    if ((e.target as HTMLElement).closest('.panel-tools, .sweep-bar, .us-physics-bar, .us-phys-curtain')) return;
    const ru = cachedRU;
    const px = e.clientX - ru.left;
    const py = e.clientY - ru.top;
    const hitBox = hitTestRenderedLabelBox(renderedLabelBoxes, px, py, pType === 'touch' ? 6 : 3);
    if (hitBox) {
      if (selectedStructureId === hitBox.id && selectedLabelText === hitBox.text) {
        selectStructureForIdentification(null);
      } else {
        selectStructureForIdentification(hitBox.id, {
          labelText: hitBox.text,
          landmarkWorld: hitBox.landmarkWorld ?? null,
        });
      }
    } else if (selectedStructureId) {
      selectStructureForIdentification(null);
    }
  });
  $('viewUS').addEventListener('pointercancel', () => { labelTapDown = null; });

  rebuildLayerControls();

  const cutEl = $('cut') as HTMLInputElement;
  cutEl.checked = cutOn;
  cutEl.closest('.tool-pill')?.classList.toggle('on', cutOn);
  cutEl.onchange = () => {
    cutOn = cutEl.checked;
    cutEl.closest('.tool-pill')?.classList.toggle('on', cutOn);
    anatomicalRenderer.setCutOn(cutOn);
    if (anatomy) setPodCutSide(anatomy.structures, cutOn);
    structureHighlighter.syncCutSide(cutOn);
    markShadowDirty();
  };
  const showPlaneEl = $('showPlane') as HTMLInputElement;
  showPlaneEl.closest('.tool-pill')?.classList.toggle('on', showPlaneEl.checked);
  showPlaneEl.onchange = () => {
    planeMesh.visible = showPlaneEl.checked;
    showPlaneEl.closest('.tool-pill')?.classList.toggle('on', planeMesh.visible);
    if (planeMesh.visible && frame) display.renderPlane(renderer, rtPlane);
    dirty3D = true;
  };
  ($('labels') as HTMLInputElement).onchange = (e) => {
    showLabels = (e.target as HTMLInputElement).checked;
    if (shouldReadLabels() && frame) {
      computeLabels(true);
      publishSimulationSnapshot();
    }
    dirtyUS = true;
  };
  $('resetCam').onclick = () => {
    if (wholeBodyOverview) enterWholeBodyOverview();
    else setCamera(preset);
  };

  const dlBtn = $('dlHtml');
  if (window.__SB_BUNDLE || window.__SP_GLB_GZ_B64 || window.__SP_GLB_B64) {
    dlBtn.onclick = () => {
      const clone = document.documentElement.cloneNode(true) as HTMLElement;
      clone.querySelectorAll('#refOverlayGrp, [class*="ref-ovl-"], #ppQrZoomModal, #ppArTagModal').forEach((el) => el.remove());
      for (const id of ['regionTabs', 'presets', 'viewMode', 'visualStyle', 'qualityTier', 'modes', 'probeKind', 'oriBtns', 'sliders', 'layers', 'phoneDrawer']) {
        const el = clone.querySelector('#' + id);
        if (el) el.innerHTML = '';
      }
      const pd = clone.querySelector('#phoneDrawer') as HTMLElement | null;
      if (pd) pd.hidden = true;
      const pb = clone.querySelector('#phoneBtn');
      pb?.classList.remove('on');
      const ep = clone.querySelector('#examPanel') as HTMLElement | null;
      if (ep) ep.hidden = true;
      clone.querySelector('#examModeBtn')?.classList.remove('on');
      const ppBtn = clone.querySelector('#physPauseBtn');
      if (ppBtn) {
        ppBtn.textContent = '⏸ Pause Motion';
        ppBtn.classList.remove('on');
      }
      clone.querySelector('#physSlowBtn')?.classList.remove('on');
      const bpBtn = clone.querySelector('#bpSweepToggle') as HTMLElement | null;
      if (bpBtn) {
        bpBtn.hidden = true;
        bpBtn.classList.remove('on');
      }
      const tip = clone.querySelector('#usHoverTip') as HTMLElement | null;
      if (tip) tip.hidden = true;
      const vs = clone.querySelector('#variantSel');
      if (vs) vs.innerHTML = '';
      clone.querySelector('#viewUS')?.classList.remove('ref-placing');
      const cloneBody = clone.querySelector('body');
      cloneBody?.classList.remove('mobile-drawer-open', 'drawer-collapsed', 'overlays-hidden', 'studio');
      const db = clone.querySelector('#drawerBackdrop') as HTMLElement | null;
      if (db) db.hidden = true;
      const rf = clone.querySelector('#restoreOverlaysFab') as HTMLElement | null;
      if (rf) rf.hidden = true;
      const sio = clone.querySelector('#structIdOverlay3d') as HTMLElement | null;
      if (sio) sio.hidden = true;
      const sib = clone.querySelector('#structIdBeacon3d') as HTMLElement | null;
      if (sib) sib.hidden = true;
      const tob = clone.querySelector('#toggleOverlaysBtn');
      tob?.classList.remove('on');
      tob?.setAttribute('aria-pressed', 'false');
      const ld = clone.querySelector('#loading') as HTMLElement | null;
      if (ld) ld.style.display = '';
      const blob = new Blob(['<!doctype html>\n' + clone.outerHTML], { type: 'text/html;charset=utf-8' });
      const a = document.createElement('a');
      a.href = URL.createObjectURL(blob);
      a.download = 'sonobody.html';
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 5000);
    };
  } else {
    dlBtn.onclick = () => {
      const a = document.createElement('a');
      a.href = './sonobody.html';
      a.download = 'sonobody.html';
      document.body.appendChild(a);
      a.click();
      a.remove();
    };
  }
  for (const el of $('view3d').querySelectorAll('.panel-tools, .layers, .probe-hint')) {
    el.addEventListener('pointerdown', (e) => e.stopPropagation());
    el.addEventListener('wheel', (e) => e.stopPropagation());
  }
}

function updateSweepBtn() {
  $('sweepPlay').textContent = sweepPlaying ? '❚❚' : '▶';
}

function applySweep(t: number) {
  if (bpContinuousSweep && activeRegion === 'neck_bp') {
    const sample = evaluateMultiPresetTrajectory(bpTraj, t, activeSide);
    const aW = anatomyLocalToWorld(new THREE.Vector3(...sample.anchorLocalM), 'neck_bp');
    const lW = new THREE.Vector3(...sample.lat);
    const bW = new THREE.Vector3(...sample.beam);
    pose.setExplicitWorldFrame(aW, lW, bW, sample.pressMm, skin);
    const stUpd = wholeBodyStream.updateProbePosition(aW.x, aW.y, aW.z);
    if (wholeBodyStream.getActiveRegion() !== activeRegion) wholeBodyStream.setActiveRegion(activeRegion);
    for (const qReg of stUpd.prefetchQueue.slice(0, 1)) void ensurePodLoaded(qReg);
    evictPodsFromCandidates(wholeBodyStream.getEvictionCandidates(activePodIds));
    const nextDepthCm = Number((sample.depthM * 100).toFixed(2));
    if (Math.abs(ui.depthCm - nextDepthCm) > 0.05) {
      ui.depthCm = nextDepthCm;
      setProbe();
    }
    ui.gain = sample.gainDb;
    display.gain = sample.gainDb;
    syncSliders();
    $('sweepNote').textContent = sample.acousticWindow.status !== 'clear'
      ? `${sample.acousticWindow.annotation} | ${sample.instructionNote}`
      : sample.instructionNote;
    ($('sweepScrub') as HTMLInputElement).value = String(t);
    if (needleState.on) syncNeedle();
    dirtySim = true;
    return;
  }

  const keys = preset.sweep;
  if (!keys.length) return;
  const s = evaluatePresetSweep(keys, t, activeSide, { interpolation: 'hermite' });
  pose.slide = s.slideMm;
  pose.shift = s.shiftMm;
  pose.rotate = s.rotateDeg;
  pose.tilt = s.tiltDeg;
  pose.rock = s.rockDeg;
  pose.apply();
  syncSliders();
  $('sweepNote').textContent = s.note;
  ($('sweepScrub') as HTMLInputElement).value = String(t);
  if (needleState.on) syncNeedle();
  dirtySim = true;
}

function syncSliders() {
  for (const s of SLIDERS) {
    const v = s.key === 'depthCm' || s.key === 'gain' ? (ui as any)[s.key] : (pose as any)[s.key];
    sliderEls[s.key].input.value = String(Math.round(v * 100) / 100);
    sliderEls[s.key].out.textContent = `${Math.round(v * 10) / 10}${s.unit}`;
  }
}

/* --------------------------------------------------- interactive 3D probe */
function initProbeDrag() {
  const view3d = $('view3d');
  const rc = new THREE.Raycaster();
  const ndc = new THREE.Vector2();
  let dragAction: null | 'move' | 'rot' | 'rock' = null;
  let startXY: [number, number] = [0, 0];
  let startPose = { rotate: 0, tilt: 0, rock: 0, press: 10 };
  let orbitTapDown: { id: number; x: number; y: number; t: number } | null = null;

  const setRay = (clientX: number, clientY: number) => {
    const r = cachedR3;
    ndc.set(((clientX - r.left) / r.w) * 2 - 1, -((clientY - r.top) / r.h) * 2 + 1);
    rc.setFromCamera(ndc, camera);
  };

  const castSkin = (clientX: number, clientY: number) => {
    if (!skin) return null;
    setRay(clientX, clientY);
    const prevVis = skin.visible;
    skin.visible = true;
    const hits = rc.intersectObject(skin, false);
    skin.visible = prevVis;
    return hits.length ? hits[0] : null;
  };

  view3d.addEventListener('pointerdown', (e) => {
    if ((e.target as HTMLElement).closest('.panel-tools, .layers, .probe-hint, .struct-id-card')) return;
    setRay(e.clientX, e.clientY);
    const probeHits = probeHolder.visible ? rc.intersectObject(probeHolder, true) : [];
    const onProbe = probeHits.length > 0;
    let action: typeof dragAction = null;
    if (e.button === 0 && (onProbe || probeMode === 'probe')) {
      action = e.altKey ? 'rock' : e.shiftKey ? 'rot' : 'move';
    } else if ((e.button === 2 || e.button === 1) && (onProbe || probeMode === 'probe')) {
      action = 'rot';
    }
    if (!action) {
      if (e.button === 0 && probeMode === 'orbit') {
        orbitTapDown = { id: e.pointerId, x: e.clientX, y: e.clientY, t: performance.now() };
      }
      return;
    }

    e.stopPropagation();
    e.preventDefault();
    orbitTapDown = null;
    dragAction = action;
    draggingProbe = true;
    sweepPlaying = false; updateSweepBtn();
    controls.enabled = false;
    view3d.classList.add('probe-dragging');
    applySkinDisplay();
    setProbeGlow(true);
    try { view3d.setPointerCapture(e.pointerId); } catch {}
    startXY = [e.clientX, e.clientY];
    startPose = { rotate: pose.rotate, tilt: pose.tilt, rock: pose.rock, press: pose.press };
    if (action === 'move') {
      const hit = castSkin(e.clientX, e.clientY);
      if (hit) {
        userMovedProbe = true;
        pose.placeOnSurface(hit.point, smoothSkinNormal(hit, rc.ray.direction), false);
        syncSliders(); dirtySim = true;
      }
    }
  }, { capture: true });

  view3d.addEventListener('pointermove', (e) => {
    if (dragAction) {
      e.stopPropagation();
      if (dragAction === 'move') {
        const hit = castSkin(e.clientX, e.clientY);
        if (hit) {
          pose.placeOnSurface(hit.point, smoothSkinNormal(hit, rc.ray.direction), true);
          syncSliders(); dirtySim = true;
        }
      } else if (dragAction === 'rot') {
        pose.rotate = Number(wrapDeg(startPose.rotate + (e.clientX - startXY[0]) * 0.65).toFixed(2));
        pose.tilt = Number(THREE.MathUtils.clamp(startPose.tilt + (e.clientY - startXY[1]) * 0.35, -45, 45).toFixed(2));
        pose.apply(); syncSliders(); dirtySim = true;
      } else {
        pose.rock = Number(THREE.MathUtils.clamp(startPose.rock + (e.clientX - startXY[0]) * 0.35, -35, 35).toFixed(2));
        pose.press = Number(THREE.MathUtils.clamp(startPose.press + (e.clientY - startXY[1]) * 0.15, -8, 25).toFixed(2));
        pose.apply(); syncSliders(); dirtySim = true;
      }
      return;
    }
    if ((e.target as HTMLElement).closest('.panel-tools, .layers, .struct-id-card')) {
      if (hoveringProbe) { hoveringProbe = false; view3d.classList.remove('probe-hover'); setProbeGlow(false); }
      return;
    }
    if (orbitActive || e.buttons !== 0) return;
    setRay(e.clientX, e.clientY);
    let over = false;
    if (probeHolder.visible) {
      if (probeSphereDirty) {
        _probeWorldBox.setFromObject(probeHolder);
        _probeWorldBox.getBoundingSphere(_probeWorldSphere);
        probeSphereDirty = false;
      }
      if (rc.ray.intersectsSphere(_probeWorldSphere)) {
        over = rc.intersectObject(probeHolder, true).length > 0;
      }
    }
    if (over !== hoveringProbe) {
      hoveringProbe = over;
      view3d.classList.toggle('probe-hover', over);
      setProbeGlow(over);
    }
  });

  const endDrag = (e: PointerEvent) => {
    if (!dragAction) {
      if (orbitTapDown && orbitTapDown.id === e.pointerId) {
        const travel = Math.hypot(e.clientX - orbitTapDown.x, e.clientY - orbitTapDown.y);
        const elapsed = performance.now() - orbitTapDown.t;
        orbitTapDown = null;
        if (
          travel < 4 &&
          elapsed < 300 &&
          !wholeBodyOverview &&
          !cleanImage &&
          examController.isRevealed() &&
          !(e.target as HTMLElement).closest('.panel-tools, .layers, .probe-hint, .struct-id-card')
        ) {
          setRay(e.clientX, e.clientY);
          const pickTargets: THREE.Mesh[] = [];
          for (const p of getActiveVisiblePodsForHighlight()) {
            for (const s of p.structures) {
              if (s.mesh.visible && s.meta.category !== 'skin') pickTargets.push(s.mesh);
            }
          }
          const hits = pickTargets.length ? rc.intersectObjects(pickTargets, false) : [];
          const wantClip = !!frame && cutOn && !wholeBodyOverview;
          const validHit = hits.find((h) => !wantClip || clipPlane.distanceToPoint(h.point) >= 0);
          if (validHit) {
            const hitSid = validHit.object.userData?.sid as string | undefined;
            if (hitSid) {
              if (selectedStructureId === hitSid) selectStructureForIdentification(null);
              else selectStructureForIdentification(hitSid);
            }
          } else if (selectedStructureId) {
            selectStructureForIdentification(null);
          }
        }
      }
      return;
    }
    dragAction = null;
    draggingProbe = false;
    controls.enabled = true;
    view3d.classList.remove('probe-dragging');
    applySkinDisplay();
    setProbeGlow(hoveringProbe);
    try { view3d.releasePointerCapture(e.pointerId); } catch {}
    dirtySim = true;
    dirty3D = true;
  };
  view3d.addEventListener('pointerup', endDrag);
  view3d.addEventListener('pointercancel', (e) => { orbitTapDown = null; endDrag(e); });

  view3d.addEventListener('wheel', (e) => {
    if (!(hoveringProbe || probeMode === 'probe')) return;
    if ((e.target as HTMLElement).closest('.layers, .panel-tools, .struct-id-card')) return;
    e.preventDefault(); e.stopPropagation();
    sweepPlaying = false; updateSweepBtn();
    const step = Math.sign(e.deltaY);
    if (e.shiftKey) pose.tilt = Number(THREE.MathUtils.clamp(pose.tilt - step * 2, -45, 45).toFixed(2));
    else pose.rotate = Number(wrapDeg(pose.rotate + step * 5).toFixed(2));
    pose.apply(); syncSliders(); dirtySim = true;
  }, { capture: true, passive: false });

  view3d.addEventListener('contextmenu', (e) => {
    if (hoveringProbe || probeMode === 'probe' || dragAction) e.preventDefault();
  });

  window.addEventListener('keydown', (e) => {
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    const ae = document.activeElement as HTMLElement | null;
    if (ae && (ae.tagName === 'INPUT' || ae.tagName === 'TEXTAREA' || ae.tagName === 'SELECT' || ae.isContentEditable)) return;
    if (e.key === 'Escape' && selectedStructureId) {
      selectStructureForIdentification(null);
      return;
    }
    const k = e.key.toLowerCase();
    if (k === 'p') { setProbeMode(probeMode === 'orbit' ? 'probe' : 'orbit'); return; }
    let used = true;
    if (k === 'w' || e.key === 'ArrowUp') pose.slide = THREE.MathUtils.clamp(pose.slide + 3, -120, 120);
    else if (k === 's' || e.key === 'ArrowDown') pose.slide = THREE.MathUtils.clamp(pose.slide - 3, -120, 120);
    else if (k === 'd' || e.key === 'ArrowRight') pose.shift = THREE.MathUtils.clamp(pose.shift + 3, -120, 120);
    else if (k === 'a' || e.key === 'ArrowLeft') pose.shift = THREE.MathUtils.clamp(pose.shift - 3, -120, 120);
    else if (k === 'e') pose.rotate = wrapDeg(pose.rotate + 5);
    else if (k === 'q') pose.rotate = wrapDeg(pose.rotate - 5);
    else if (k === 'r') pose.tilt = THREE.MathUtils.clamp(pose.tilt + 2, -45, 45);
    else if (k === 'f') pose.tilt = THREE.MathUtils.clamp(pose.tilt - 2, -45, 45);
    else used = false;
    if (used) {
      e.preventDefault();
      sweepPlaying = false; updateSweepBtn();
      pose.apply(); syncSliders(); dirtySim = true;
    }
  });
}

function initSplitDrag() {
  const viewUS = $('viewUS');
  let down = false;
  const upd = (clientX: number) => {
    const r = viewUS.getBoundingClientRect();
    display.split = THREE.MathUtils.clamp((clientX - r.left) / r.width, 0.05, 0.95);
    dirtyUS = true;
  };
  viewUS.addEventListener('pointerdown', (e) => {
    if (display.mode !== MODES.SPLIT || examController.isActive() || (e.target as HTMLElement).closest('.panel-tools, .sweep-bar, .us-physics-bar, .us-phys-curtain')) return;
    const r = viewUS.getBoundingClientRect();
    const splitX = r.left + display.split * r.width;
    if (Math.abs(e.clientX - splitX) >= 18) return;
    down = true;
    try { viewUS.setPointerCapture(e.pointerId); } catch {}
    upd(e.clientX);
  });
  viewUS.addEventListener('pointermove', (e) => { if (down) upd(e.clientX); });
  const stop = (e: PointerEvent) => { if (!down) return; down = false; try { viewUS.releasePointerCapture(e.pointerId); } catch {} };
  viewUS.addEventListener('pointerup', stop);
  viewUS.addEventListener('pointercancel', stop);
}

function physicsModeLabel(mode: AcousticsMode): string {
  if (mode === 'iq') return 'IQ Physics';
  if (mode === 'hybrid') return 'Hybrid';
  if (mode === 'v5') return 'v5';
  return 'v4';
}

function pickDefaultCompareRight(left: AcousticsMode): AcousticsMode {
  if (left === 'iq') return 'v5';
  if (left === 'hybrid') return 'v5';
  if (left === 'v5') return 'iq';
  return 'iq';
}

function syncPhysicsBarUI() {
  const bar = document.getElementById('usPhysicsBar');
  if (!bar || !sim || !display) return;
  const activeMode = sim.getAcousticsMode();
  bar.querySelectorAll<HTMLButtonElement>('button[data-phys-mode]').forEach((btn) => {
    btn.classList.toggle('on', btn.dataset.physMode === activeMode);
  });
  const cmp = display.getCompareSplit();
  const splitBtn = document.getElementById('usPhysicsSplitBtn') as HTMLButtonElement | null;
  if (splitBtn) {
    splitBtn.classList.toggle('on', cmp.on);
    splitBtn.setAttribute('aria-pressed', cmp.on ? 'true' : 'false');
  }
  const rightSel = document.getElementById('usPhysicsRightSel') as HTMLSelectElement | null;
  if (rightSel) {
    rightSel.hidden = !cmp.on;
    rightSel.value = cmp.rightMode;
  }
  const curtain = document.getElementById('usPhysicsCurtain');
  if (curtain) {
    curtain.hidden = !cmp.on;
    curtain.style.left = `${(cmp.splitX * 100).toFixed(2)}%`;
  }
  const leftTag = document.getElementById('usPhysicsLeftTag');
  const rightTag = document.getElementById('usPhysicsRightTag');
  if (leftTag) leftTag.textContent = physicsModeLabel(activeMode);
  if (rightTag) rightTag.textContent = physicsModeLabel(cmp.rightMode);
}

function applyAcousticsModeUI(mode: AcousticsMode) {
  if (!sim || !display) return;
  const next: AcousticsMode = (mode === 'v4' || mode === 'v5' || mode === 'hybrid' || mode === 'iq') ? mode : 'iq';
  sim.setAcousticsMode(next);
  const cmp = display.getCompareSplit();
  if (cmp.on) {
    const right = cmp.rightMode === next ? pickDefaultCompareRight(next) : cmp.rightMode;
    sim.setCompareAcousticsMode(right);
    display.setCompareSplit(true, cmp.splitX, right);
  }
  syncPhysicsBarUI();
  dirtySim = true;
  dirtyUS = true;
}

function applyCompareSplitUI(on: boolean, rightMode?: AcousticsMode, splitX?: number) {
  if (!sim || !display) return;
  const primary = sim.getAcousticsMode();
  const cur = display.getCompareSplit();
  let nextRight: AcousticsMode = rightMode ?? cur.rightMode;
  if (on && nextRight === primary) {
    nextRight = pickDefaultCompareRight(primary);
  }
  const nextX = splitX !== undefined && Number.isFinite(splitX)
    ? THREE.MathUtils.clamp(splitX, 0.08, 0.92)
    : cur.splitX;
  sim.setCompareAcousticsMode(on ? nextRight : null);
  display.setCompareSplit(on, nextX, nextRight);
  syncPhysicsBarUI();
  dirtySim = true;
  dirtyUS = true;
}

function initPhysicsBar() {
  const bar = document.getElementById('usPhysicsBar');
  const splitBtn = document.getElementById('usPhysicsSplitBtn') as HTMLButtonElement | null;
  const rightSel = document.getElementById('usPhysicsRightSel') as HTMLSelectElement | null;
  const curtainGrip = document.getElementById('usPhysicsCurtainGrip');
  const viewUS = $('viewUS');

  if (bar) {
    bar.addEventListener('pointerdown', (e) => e.stopPropagation());
    bar.addEventListener('pointerup', (e) => e.stopPropagation());
    bar.addEventListener('click', (e) => e.stopPropagation());
    bar.querySelectorAll<HTMLButtonElement>('button[data-phys-mode]').forEach((btn) => {
      btn.onclick = (e) => {
        e.stopPropagation();
        const m = btn.dataset.physMode as AcousticsMode | undefined;
        if (m) applyAcousticsModeUI(m);
      };
    });
  }
  if (splitBtn) {
    splitBtn.onclick = (e) => {
      e.stopPropagation();
      const cur = display.getCompareSplit();
      applyCompareSplitUI(!cur.on);
    };
  }
  if (rightSel) {
    rightSel.onchange = (e) => {
      e.stopPropagation();
      const rm = rightSel.value as AcousticsMode;
      applyCompareSplitUI(true, rm);
    };
  }
  if (curtainGrip) {
    let dragging = false;
    const updX = (clientX: number) => {
      const r = viewUS.getBoundingClientRect();
      const frac = THREE.MathUtils.clamp((clientX - r.left) / Math.max(r.width, 1), 0.08, 0.92);
      const cur = display.getCompareSplit();
      display.setCompareSplit(cur.on, frac, cur.rightMode);
      const curtain = document.getElementById('usPhysicsCurtain');
      if (curtain) curtain.style.left = `${(frac * 100).toFixed(2)}%`;
      dirtyUS = true;
    };
    curtainGrip.addEventListener('pointerdown', (e) => {
      e.stopPropagation();
      e.preventDefault();
      dragging = true;
      try { curtainGrip.setPointerCapture(e.pointerId); } catch {}
      updX(e.clientX);
    });
    curtainGrip.addEventListener('pointermove', (e) => {
      if (!dragging) return;
      e.stopPropagation();
      updX(e.clientX);
    });
    const stop = (e: PointerEvent) => {
      if (!dragging) return;
      e.stopPropagation();
      dragging = false;
      try { curtainGrip.releasePointerCapture(e.pointerId); } catch {}
    };
    curtainGrip.addEventListener('pointerup', stop);
    curtainGrip.addEventListener('pointercancel', stop);
  }

  const cmpParam = INIT_QP.get('compare')?.trim().toLowerCase();
  if (cmpParam === 'v4' || cmpParam === 'v5' || cmpParam === 'hybrid' || cmpParam === 'iq') {
    applyCompareSplitUI(true, cmpParam as AcousticsMode, 0.5);
  } else {
    syncPhysicsBarUI();
  }
}

function lookupSliceHitAtPlane(uM: number, vM: number) {
  if (!hasLabelBuf || !frame || !sim) return null;
  const b = planeToBeam(uM, vM, sim.getTransducerProfile(), sim.probe.depth);
  if (!b.inside) return null;
  const hit = hitTestSliceStructure(
    b.s,
    b.t,
    centralIdsBuf,
    LABEL_W,
    LABEL_H,
    { uMin: 0, uMax: 1, vMin: 0, vMax: 1 },
    structs,
  );
  if (!hit) return null;
  const baseKey = hit.id.replace(/_(r|l)$/, '');
  const shortLabel = SHORT[hit.id] ?? SHORT[baseKey] ?? hit.name.replace(/\s+\((R|L)\)$/, '');
  return {
    id: hit.id,
    name: hit.name,
    shortLabel,
    category: hit.category,
    depthMm: Number((vM * 1000).toFixed(2)),
    uMm: Number((uM * 1000).toFixed(2)),
  };
}

function initUSInspector() {
  const viewUS = $('viewUS');
  const tip = document.getElementById('usHoverTip') as HTMLElement | null;
  if (!tip) return;
  const tipMain = document.createElement('span');
  const tipMeta = document.createElement('small');
  tip.replaceChildren(tipMain, tipMeta);
  let lastMain = '';
  let lastMeta = '';
  let lastTipW = 160;
  let lastTipHidden = tip.hidden;
  const setTip = (mainText: string, metaText: string, fallbackW: number, ruW: number, ruH: number, px: number, py: number) => {
    const textChanged = mainText !== lastMain || metaText !== lastMeta;
    if (mainText !== lastMain) { tipMain.textContent = mainText; lastMain = mainText; }
    if (metaText !== lastMeta) { tipMeta.textContent = metaText; lastMeta = metaText; }
    if (lastTipHidden) { tip.hidden = false; lastTipHidden = false; }
    if (textChanged) { lastTipW = tip.offsetWidth || fallbackW; }
    const left = Math.max(8, Math.min(ruW - lastTipW - 10, px + 14));
    const top = Math.max(54, Math.min(ruH - 70, py - 28));
    tip.style.left = `${left}px`;
    tip.style.top = `${top}px`;
  };
  const hide = () => {
    if (!lastTipHidden) { tip.hidden = true; lastTipHidden = true; }
    viewUS.style.cursor = '';
    if (hoveredLabelId !== null || hoveredLabelText !== null) {
      hoveredLabelId = null;
      hoveredLabelText = null;
      if (frame && sim) drawHUD();
    }
  };
  viewUS.addEventListener('pointerleave', hide);
  viewUS.addEventListener('pointercancel', hide);
  viewUS.addEventListener('pointermove', (e) => {
    if (
      cleanImage ||
      !examController.isRevealed() ||
      wholeBodyOverview ||
      !hasLabelBuf ||
      !frame ||
      !display ||
      (e.buttons & 1) ||
      (e.target as HTMLElement).closest('.panel-tools, .sweep-bar')
    ) {
      hide();
      return;
    }
    const ru = cachedRU;
    const px = e.clientX - ru.left;
    const py = e.clientY - ru.top;
    const hitLabel = hitTestRenderedLabelBox(renderedLabelBoxes, px, py, 2);
    if (hitLabel) {
      viewUS.style.cursor = 'pointer';
      if (hoveredLabelId !== hitLabel.id || hoveredLabelText !== hitLabel.text) {
        hoveredLabelId = hitLabel.id;
        hoveredLabelText = hitLabel.text;
        drawHUD();
      }
      const depthStr = Number.isFinite(hitLabel.ay) ? ` · ${(hitLabel.ay * 1000).toFixed(1)} mm` : '';
      const isActive = selectedStructureId === hitLabel.id && selectedLabelText === hitLabel.text;
      setTip(
        `${hitLabel.name} `,
        `· ${hitLabel.category.replace(/_/g, ' ')}${depthStr} · ${isActive ? 'Click to clear' : 'Click to highlight'}`,
        180,
        ru.w,
        ru.h,
        px,
        py,
      );
      return;
    }
    viewUS.style.cursor = '';
    if (hoveredLabelId !== null || hoveredLabelText !== null) {
      hoveredLabelId = null;
      hoveredLabelText = null;
      drawHUD();
    }
    const rect = display.planeRect();
    const layout = {
      w: ru.w,
      h: Math.max(16, ru.h - 30),
      pxPerM: display.pxPerM,
      vTop: rect.vTop,
      padTop: display.padTop,
    };
    const uv = pxToPlaneCss(px, py, layout);
    const info = lookupSliceHitAtPlane(uv.uM, uv.vM);
    if (!info) {
      if (!lastTipHidden) { tip.hidden = true; lastTipHidden = true; }
      return;
    }
    setTip(
      `${info.shortLabel} `,
      `· ${info.category} · ${info.depthMm.toFixed(1)} mm`,
      160,
      ru.w,
      ru.h,
      px,
      py,
    );
  });
}

/* ------------------------------------------------------ needle & injectate */
function syncNeedle() {
  if (!sim || !frame) return;
  const c = sim.common;
  const on = needleState.on && !sweepPlaying && sweepT >= 0.96;
  const [eu, ev] = preset.needle.entry;
  const [tu, tv] = preset.needle.tip;
  const t = THREE.MathUtils.clamp(needleState.adv / 100, 0.1, 1);
  const bu = THREE.MathUtils.lerp(eu, tu, t);
  const bv = THREE.MathUtils.lerp(ev, tv, t);

  c.uNeedleOn.value = on ? 1 : 0;
  (c.uNeedleA.value as THREE.Vector2).set(eu, ev);
  (c.uNeedleB.value as THREE.Vector2).set(bu, bv);

  const sc = Math.cbrt(Math.max(0, needleState.injMl) / 20);
  const injOn = on && needleState.injMl > 0.1;
  c.uInjOn.value = injOn ? 1 : 0;
  (c.uInjC.value as THREE.Vector2).set(bu, bv);
  (c.uInjR.value as THREE.Vector2).set(preset.needle.injRadii[0] * sc, preset.needle.injRadii[1] * sc);

  if (on) {
    const pA = frame.origin.clone().addScaledVector(frame.lat, eu).addScaledVector(frame.depth, ev);
    const pB = frame.origin.clone().addScaledVector(frame.lat, bu).addScaledVector(frame.depth, bv);
    const dir = pB.clone().sub(pA);
    const len = Math.max(dir.length(), 1e-4);
    needleMesh.position.copy(pA).addScaledVector(dir, 0.5);
    needleMesh.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), dir.normalize());
    needleMesh.scale.set(1, len, 1);
    needleHub.scale.set(1, 1 / len, 1);
    needleHub.position.set(0, -0.5 - 0.006 / len, 0);
    needleMesh.visible = true;
    if (injOn) {
      const [ru, rv] = preset.needle.injRadii;
      const m = new THREE.Matrix4().makeBasis(frame.lat, frame.depth, frame.elev).setPosition(pB);
      m.multiply(new THREE.Matrix4().makeScale(ru * sc, rv * sc, Math.max(ru, rv) * 0.75 * sc));
      injMesh.matrixAutoUpdate = false;
      injMesh.matrix.copy(m);
      injMesh.matrixWorldNeedsUpdate = true;
      injMesh.visible = true;
    } else {
      injMesh.visible = false;
    }
  } else {
    needleMesh.visible = false;
    injMesh.visible = false;
  }
}

/* ------------------------------------------------------------------ camera */
function setCamera(_p: Preset) {
  camAuto = true;
  dirtySim = true;
}

function autoCamera(f: PlaneFrame) {
  const cp = (new URLSearchParams(location.search).get('cam') || '').split(',').map(Number);
  if (cp.length === 4 && cp.every(isFinite)) {
    const [ce, cd, cl, ct] = cp;
    const tgt = f.origin.clone().addScaledVector(f.depth, ct);
    const pos = tgt.clone().addScaledVector(f.elev, ce).addScaledVector(f.depth, cd).addScaledVector(f.lat, cl);
    camera.position.copy(pos);
    controls.target.copy(tgt);
    controls.update();
    dirty3D = true;
    return;
  }
  const s = activeSide === 'left' ? -1 : 1;
  const tgt = f.origin.clone().addScaledVector(f.depth, 0.036);
  const pos = tgt.clone();
  const scale = preset.probe === 'hockey' ? 0.56 : 1.0;
  if (activeRegion === 'neck_bp' && preset.id === 'ssb') {
    pos.addScaledVector(f.elev, 0.24).addScaledVector(f.depth, -0.34).add(new THREE.Vector3(s * -0.14, 0.14, -0.18));
  } else if (Math.abs(f.elev.y) > 0.5) {
    const upElev = f.elev.y >= 0 ? f.elev : f.elev.clone().negate();
    const latSide = f.lat.x * s >= 0 ? f.lat.clone().negate() : f.lat;
    pos.addScaledVector(upElev, 0.34 * scale).addScaledVector(f.depth, -0.46 * scale).addScaledVector(latSide, 0.32 * scale);
  } else {
    const latNorm = f.elev.x * s <= 0 ? f.elev : f.elev.clone().negate();
    const cran = f.lat.y >= 0 ? f.lat : f.lat.clone().negate();
    pos.addScaledVector(latNorm, 0.38 * scale).addScaledVector(cran, 0.22 * scale).addScaledVector(f.depth, -0.46 * scale);
  }
  camera.position.copy(pos);
  controls.target.copy(tgt);
  controls.update();
  dirty3D = true;
}

function setProbe() {
  const depthM = ui.depthCm / 100;
  const focusM = THREE.MathUtils.clamp(ui.focusCm / 100, 0.005, depthM * 0.92);
  const spec: ProbeSpec = { ...PROBES[ui.kind], depth: depthM, focus: focusM };
  sim.probe = spec;
  if (builtProbeKind !== ui.kind) {
    disposeObject3D(probeGroup);
    probeHolder.remove(probeGroup);
    probeGroup = buildProbe(spec);
    probeHolder.add(probeGroup);
    builtProbeKind = ui.kind;
    probeSphereDirty = true;
  }
  setProbeGlow(hoveringProbe || draggingProbe);
  const r = display.planeRect();
  const W = 512, H = Math.max(16, Math.round(W * (r.vBot - r.vTop) / (r.uMax - r.uMin)));
  if (rtPlane.width !== W || rtPlane.height !== H) {
    rtPlane.setSize(W, H);
  }
  display.invalidateAnatomy();
  layoutUS();
  dirtySim = true;
}

async function applyPreset(p: Preset, fromDiagnosticView = false): Promise<void> {
  if (!fromDiagnosticView) diagnosticViewGen++;
  if (p.region !== activeRegion || wholeBodyOverview) {
    await activateRegion(p.region, p, fromDiagnosticView);
    return;
  }
  preset = p;
  selectStructureForIdentification(null);
  diagnosticOverrideActive = false;
  activeDiagnosticView = null;
  sim?.setExcludedSids([]);
  userMovedProbe = false;
  extraIndentMm = 0;
  bpContinuousSweep = false;
  contactSolver.reset();
  prevLabelState.clear();
  sweepPlaying = false; sweepT = 1; updateSweepBtn();
  document.querySelectorAll('#presets .chip').forEach((c) => c.classList.toggle('on', (c as HTMLElement).dataset.id === p.id));

  const indEl = document.getElementById('indentMm') as HTMLInputElement | null;
  const indOut = document.getElementById('indentMmOut');
  if (indEl) indEl.value = '0';
  if (indOut) indOut.textContent = '0.0mm';

  const bpBtn = document.getElementById('bpSweepToggle') as HTMLButtonElement | null;
  if (bpBtn) {
    bpBtn.hidden = activeRegion !== 'neck_bp' || wholeBodyOverview;
    bpBtn.classList.remove('on');
  }

  const b = p.pose(landmarks);
  pose.setBase(podLocalToWorld(b.anchor), podVecToWorld(b.lat), podVecToWorld(b.beam), p.press);
  const qp = (new URLSearchParams(location.search).get('pose') || '').split(',').map(Number);
  if (qp.length === 6 && qp.every(isFinite)) {
    [pose.slide, pose.shift, pose.rotate, pose.tilt, pose.rock, pose.press] = qp;
    pose.apply();
  }
  ui.kind = p.probe;
  ui.depthCm = p.depth * 100;
  ui.gain = p.gain;
  ui.focusCm = Number((Math.min(p.depth * 0.68, PROBES[p.probe].focus * 1.4) * 100).toFixed(1));
  const fEl = document.getElementById('focusCm') as HTMLInputElement | null;
  const fOut = document.getElementById('focusCmOut');
  if (fEl) fEl.value = String(ui.focusCm);
  if (fOut) fOut.textContent = `${ui.focusCm.toFixed(1)}cm`;

  display.gain = p.gain;
  document.querySelectorAll('#probeKind button').forEach((btn) => {
    btn.classList.toggle('on', (btn as HTMLElement).dataset.v === ui.kind);
  });
  syncSliders();
  setProbe();
  setCamera(p);
  updatePosBanner(p);
  updateEducationDisclosure();
  $('capTitle').textContent = p.name;
  $('caption').textContent = examController.areLabelsAndCaptionsHidden()
    ? 'Exam Mode active — click structures on the B-mode slice before revealing answers.'
    : p.caption;
  ($('sweepScrub') as HTMLInputElement).value = '1';
  $('sweepNote').textContent = p.sweep[p.sweep.length - 1]?.note ?? '';

  if (examController.isActive()) {
    setExamModeActive(true, false);
  }

  if (phoneTracker && skin) {
    const res = resolvePositioning(p.positioning, activeSide);
    phoneTracker.setRegionContext({
      region: activeRegion,
      side: activeSide,
      skin,
      podWorldOffset: new THREE.Vector3(...REGION_DEFS[activeRegion].podWorldOffset),
      podCenter: pose.podCenter.clone(),
      presetId: p.id,
      presetShort: p.short,
      postureTitle: p.positioning.postureTitle,
      postureSteps: res.postureSteps,
      nonNeutral: !!p.positioning.nonNeutral,
      tap1Label: res.tap1Label,
      tap2Label: res.tap2Label,
      calWorld1: res.calWorld1,
      calWorld2: res.calWorld2,
      tagHint: p.positioning.tagHint,
    });
  }
}

async function applyDiagnosticView(id: string): Promise<{ id: string; region: BodyRegionId }> {
  const v = getDiagnosticView(id);
  if (!v) throw new Error(`Unknown diagnostic view: ${id}`);
  const myGen = ++diagnosticViewGen;
  if (v.region !== activeRegion || wholeBodyOverview) {
    await activateRegion(v.region, undefined, true);
    if (myGen !== diagnosticViewGen || activeRegion !== v.region || wholeBodyOverview) {
      return { id: v.id, region: v.region };
    }
  }
  diagnosticOverrideActive = true;
  selectStructureForIdentification(null);
  activeDiagnosticView = v;
  document.querySelectorAll('#presets .chip').forEach((c) => c.classList.toggle('on', (c as HTMLElement).dataset.diagId === v.id));
  sim?.setExcludedSids([]);
  userMovedProbe = false;
  extraIndentMm = 0;
  bpContinuousSweep = false;
  contactSolver.reset();
  prevLabelState.clear();
  sweepPlaying = false;
  sweepT = 1;
  updateSweepBtn();
  ui.kind = v.probe;
  ui.depthCm = v.depthM * 100;
  ui.gain = v.gainDb;
  ui.focusCm = Number((v.focusM * 100).toFixed(1));
  const fEl = document.getElementById('focusCm') as HTMLInputElement | null;
  const fOut = document.getElementById('focusCmOut');
  if (fEl) fEl.value = String(ui.focusCm);
  if (fOut) fOut.textContent = `${ui.focusCm.toFixed(1)}cm`;
  display.gain = v.gainDb;
  document.querySelectorAll('#probeKind button').forEach((btn) => {
    btn.classList.toggle('on', (btn as HTMLElement).dataset.v === ui.kind);
  });
  syncSliders();
  setProbe();
  const isMidline = Math.abs(v.anchorLocalM[0]) < 0.002 && Math.abs(v.beam[0]) < 0.02;
  const mirrorX = activeSide === 'left' && !isMidline ? -1 : 1;
  const aW = anatomyLocalToWorld(new THREE.Vector3(v.anchorLocalM[0] * mirrorX, v.anchorLocalM[1], v.anchorLocalM[2]), v.region);
  const latW = new THREE.Vector3(v.lat[0] * mirrorX, v.lat[1], v.lat[2]);
  const beamW = new THREE.Vector3(v.beam[0] * mirrorX, v.beam[1], v.beam[2]);
  pose.setExplicitWorldFrame(aW, latW, beamW, v.pressMm, skin);
  wholeBodyStream.updateProbePosition(aW.x, aW.y, aW.z);
  if (wholeBodyStream.getActiveRegion() !== activeRegion) wholeBodyStream.setActiveRegion(activeRegion);
  evictPodsFromCandidates(wholeBodyStream.getEvictionCandidates(activePodIds));
  $('capTitle').textContent = v.title;
  $('caption').textContent = v.description;
  camAuto = !v.camera;
  dirtySim = true;
  dirty3D = true;
  dirtyUS = true;
  runSim(true);
  if (v.camera) {
    camera.position.set(v.camera.pos[0] * mirrorX, v.camera.pos[1], v.camera.pos[2]);
    controls.target.set(v.camera.target[0] * mirrorX, v.camera.target[1], v.camera.target[2]);
    controls.update();
    dirty3D = true;
  }
  return { id: v.id, region: v.region };
}

/* ---------------------------------------------------------------- layout */
function rectOf(el: HTMLElement) {
  const r = el.getBoundingClientRect();
  const ch = cachedCanvasH || window.innerHeight;
  return { x: r.left, y: ch - r.bottom, w: r.width, h: r.height, top: r.top, left: r.left };
}
let cachedR3 = { x: 0, y: 0, w: 640, h: 740, top: 52, left: 0 };
let cachedRU = { x: 640, y: 0, w: 640, h: 740, top: 52, left: 640 };
function updateViewportRects() {
  cachedR3 = rectOf($('view3d'));
  cachedRU = rectOf($('viewUS'));
}
function layoutUS() {
  if (!display) return;
  updateViewportRects();
  const r = cachedRU;
  if (isMobileViewport()) {
    if (isDesktopSitePhoneViewport()) {
      const s = 1.85;
      if (overlaysHidden) {
        display.layout(r.w, r.h, { padX: Math.round(16 * s), minTop: Math.round(32 * s), padBot: Math.round(16 * s) });
      } else {
        display.layout(r.w, r.h - Math.round(38 * s), { padX: Math.round(18 * s), minTop: Math.round(23 * s), padBot: Math.round(34 * s) });
        display.padTop += Math.round(38 * s);
      }
    } else if (overlaysHidden) {
      display.layout(r.w, r.h, { padX: 16, minTop: 22, padBot: 16 });
    } else {
      display.layout(r.w, r.h - 32, { padX: 18, minTop: 24, padBot: 34 });
      display.padTop += 32;
    }
  } else if (overlaysHidden) {
    display.layout(r.w, r.h);
  } else {
    display.layout(r.w, r.h - 34);
    display.padTop += 34;
  }
  const hud = $<HTMLCanvasElement>('hud');
  hud.width = Math.round(r.w * DPR); hud.height = Math.round(r.h * DPR);
  refOverlay?.resize();
}

/* --------------------------------------------------------- simulation run */
const _planeCenter = new THREE.Vector3();
const _planeNegD = new THREE.Vector3();
const _planeMat4 = new THREE.Matrix4();
const _planeScale = new THREE.Matrix4();
function planeFromBeam(p: ProbeSpec, s: number, r: number): [number, number] {
  if (p.kind === 'convex') { const th = (s - 0.5) * 2 * p.thetaMax; return [(p.radius + r) * Math.sin(th), (p.radius + r) * Math.cos(th) - p.radius]; }
  return [(s - 0.5) * p.width, r];
}
function beamFromPlane(p: ProbeSpec, u: number, v: number): [number, number] {
  if (p.kind === 'convex') {
    const th = Math.atan2(u, v + p.radius);
    const r = Math.hypot(u, v + p.radius) - p.radius;
    return [th / (2 * p.thetaMax) + 0.5, r];
  }
  return [u / p.width + 0.5, v];
}
function isRayBoneShadowed(p: ProbeSpec, u: number, v: number): boolean {
  const [s, r] = beamFromPlane(p, u, v);
  if (s < 0 || s > 1 || r <= 0) return false;
  const col = Math.min(LABEL_W - 1, Math.max(0, Math.floor(s * LABEL_W)));
  const row = Math.min(LABEL_H - 1, Math.max(0, Math.floor((r / p.depth) * LABEL_H)));
  for (let j = 1; j <= row - 2; j++) {
    const cid = centralIdsBuf[j * LABEL_W + col];
    if (cid > 0 && structs[cid - 1]?.category === 'bone') return true;
  }
  return false;
}

let was3DDeformed = false;
let lastContactPillText = '';
let lastContactPillClass = '';

function updateContactPillUI() {
  const el = document.getElementById('contactStatusPill');
  if (!el) return;
  const tr = phoneTracker?.getTrackingState();
  const st = lastContactMetrics.state;
  let labelText = st.replace(/_/g, ' ');
  if (tr && tr !== 'UNINITIALISED' && tr !== 'TRACKED') {
    labelText = `${labelText} · ${tr}`;
  }
  const nextClass = 'status-pill ' + (
    st === 'FULL_CONTACT' ? 'ok' : (st === 'PARTIAL_CONTACT' || st === 'INITIAL_CONTACT' ? 'warn' : 'err')
  );
  if (labelText !== lastContactPillText) {
    lastContactPillText = labelText;
    el.textContent = labelText;
  }
  if (nextClass !== lastContactPillClass) {
    lastContactPillClass = nextClass;
    el.className = nextClass;
  }
}

function runSim(sliceChanged = true, forceEvenIfFrozen = false) {
  if (frozen && !forceEvenIfFrozen) {
    dirtySim = false;
    dirtyAnim = false;
    return;
  }
  const pod = pods.get(activeRegion);
  if (sliceChanged || !frame) {
    if (skin) skin.visible = true;
    frame = pose.frame(skin, sim.planeExtents());
    applySkinDisplay();
    placeProbe(probeHolder, frame);
    probeSphereDirty = true;
    if (camAuto) { autoCamera(frame); camAuto = false; }
    syncNeedle();
    probeHolder.updateMatrixWorld(true);
    if (needleMesh.visible) needleMesh.updateMatrixWorld(true);
    if (injMesh.visible) injMesh.updateMatrixWorld(true);
    display.invalidateAnatomy();
  }

  // Biomechanical finite-footprint contact, physiological phase & unified deformation
  const isAirGap = extraIndentMm < 0 || pose.press < 0;
  if (sliceChanged && frame && activeSkinSampler && skin) {
    const prevSkinVis = skin.visible;
    skin.visible = true;
    lastContactMetrics = contactSolver.step({
      faceOriginM: [frame.origin.x, frame.origin.y, frame.origin.z],
      latDir: [frame.lat.x, frame.lat.y, frame.lat.z],
      beamDir: [frame.depth.x, frame.depth.y, frame.depth.z],
      elevDir: [frame.elev.x, frame.elev.y, frame.elev.z],
      transducer: sim.getTransducerProfile(),
      skinSampler: activeSkinSampler,
      lateralSamples: 9,
      elevationSamples: 3,
      gelFilmM: isAirGap ? 0.0004 : 0.014,
    });
    skin.visible = prevSkinVis;
    if (isAirGap && lastContactMetrics.contactAreaFrac <= 0.1) {
      lastContactMetrics = {
        ...lastContactMetrics,
        state: lastContactMetrics.state === 'FREE_SPACE' ? 'FREE_SPACE' : 'LIFT_OFF',
      };
    }
  }

  const phase = simClock.snapshotPhase();
  const phys = computePhysiologicalMotion(phase, physToggles, Math.max(0, extraIndentMm / 1000), activeRegion);
  if (frame) {
    const worldFeat = pod ? featuresForWorldSide(pod, activeSide) : { rigidBones: [], vessels: [] };
    // Zero-double-shift invariant: nominal preset contact keeps uDeformOn = 0; positive extraIndentMm drives DeformationField
    const deformIndentM = extraIndentMm > 0 ? extraIndentMm / 1000 : 0;
    deformField.updateFromContact(
      { ...lastContactMetrics, indentationM: deformIndentM },
      [frame.origin.x, frame.origin.y, frame.origin.z],
      [frame.depth.x, frame.depth.y, frame.depth.z],
      [frame.lat.x, frame.lat.y, frame.lat.z],
      [frame.elev.x, frame.elev.y, frame.elev.z],
      {
        rigidBones: worldFeat.rigidBones,
        vessels: worldFeat.vessels,
        veinCollapse01: phys.venousCollapse01,
        arterialPulse01: phys.arterialPulse01,
        respirationExcursion01: phys.respirationExcursion01,
        pleuralSlideM: phys.pleuralSlideMm / 1000,
        chestWallLiftM: phys.chestWallLiftMm / 1000,
      },
    );
  }
  const du = deformField.uniforms();
  const deformRev = deformField.getRevision();
  let tubeDeformChanged = false;
  if (deformRev !== lastAppliedDeformRev) {
    const isReset = lastAppliedDeformRev === -1;
    lastAppliedDeformRev = deformRev;
    const wantDeform = extraIndentMm > 0 && du.uDeformOn > 0.5;
    if (wantDeform || was3DDeformed) {
      tubeDeformChanged = true;
      stateStore.bumpDeformationRevision();
    }
    if (wantDeform || was3DDeformed || isReset) {
      sim.setDeformation({
        enabled: wantDeform,
        origin: du.uDeformOrigin,
        dir: du.uDeformDir,
        indentM: du.uDeformIndent,
        radiusM: du.uDeformRadius,
        veinCompress: du.uVeinCompress,
        arteryPulse: du.uArteryPulse,
      });
      label.setDeformationUniforms(wantDeform ? du : null);
      boneLabel.setDeformationUniforms(wantDeform ? du : null);
      if (wantDeform || was3DDeformed) {
        anatomicalRenderer.setDeformationUniforms(wantDeform ? du : null);
        applySkinDisplay();
        was3DDeformed = wantDeform;
      }
    }
  }
  const visc = physToggles.respirationEnabled
    ? visceralExcursionM(phys.respirationCycle, activeRegion)
    : { dyM: 0, dzM: 0 };
  sim.setPhysiologicalPhase({
    respirationCycle: phys.respirationCycle,
    cardiacCycle: phys.cardiacCycle,
    veinCompress: phys.venousCollapse01,
    arteryPulse: phys.arterialRadialStrain,
    respExcursionM: visc.dyM,
  });
  if (frame && sliceChanged && !wholeBodyOverview) {
    syncActivePodWindowForFrame(frame);
    const stUpd = wholeBodyStream.updateProbePosition(frame.origin.x, frame.origin.y, frame.origin.z);
    if (wholeBodyStream.getActiveRegion() !== activeRegion) wholeBodyStream.setActiveRegion(activeRegion);
    for (const qReg of stUpd.prefetchQueue.slice(0, 1)) {
      if ((userMovedProbe || bpContinuousSweep) && (stUpd.prefetchHints[0]?.urgency ?? 0) >= 0.45) {
        void ensurePodLoaded(qReg);
      }
    }
    evictPodsFromCandidates(wholeBodyStream.getEvictionCandidates(activePodIds));
  } else if (frame && !wholeBodyOverview && (tubeDeformChanged || Math.abs(visc.dyM - lastTubeRespExcursionM) > 1e-6)) {
    syncAnalyticTubeFieldForFrame(frame);
  }

  const loseCoupling = isAirGap || (!diagnosticOverrideActive && (lastContactMetrics.state === 'LIFT_OFF' || lastContactMetrics.state === 'FREE_SPACE'));
  if (loseCoupling) {
    sim.setCoupling(
      isAirGap ? 0.0 : lastContactMetrics.leftContactFrac,
      isAirGap ? 0.0 : lastContactMetrics.rightContactFrac,
      isAirGap ? 0.0 : lastContactMetrics.couplingQuality,
    );
  } else {
    sim.setCoupling(1, 1, 1);
  }

  anatomicalRenderer.updateContactFootprint(probeGroup, lastContactMetrics, true);
  updateContactPillUI();

  profiler.beginGpuPass('us_sim');
  sim.run(renderer, frame, phase.elapsedSimSec, sliceChanged);
  profiler.endGpuPass();
  profiler.pollGpuQueries();

  if (elecNoiseEnabled) display.bumpSeed();
  if (planeMesh.visible) display.renderPlane(renderer, rtPlane);
  if (sliceChanged) {
    // 3D scan-plane quad
    const r = display.planeRect();
    const w = r.uMax - r.uMin, h = r.vBot - r.vTop;
    _planeCenter.copy(frame.origin).addScaledVector(frame.lat, (r.uMin + r.uMax) / 2).addScaledVector(frame.depth, (r.vTop + r.vBot) / 2);
    _planeNegD.copy(frame.depth).negate();
    _planeMat4.makeBasis(frame.lat, _planeNegD, frame.elev).setPosition(_planeCenter);
    _planeScale.makeScale(w, h, 1);
    planeMesh.matrix.copy(_planeMat4).multiply(_planeScale);
    planeMesh.matrixWorldNeedsUpdate = true;
    // sector outline in pre-allocated VBO
    const ox = frame.origin.x, oy = frame.origin.y, oz = frame.origin.z;
    const lx = frame.lat.x, ly = frame.lat.y, lz = frame.lat.z;
    const dx = frame.depth.x, dy = frame.depth.y, dz = frame.depth.z;
    let ptr = 0;
    for (let i = 0; i <= OUTLINE_N; i++) {
      const [u, v] = planeFromBeam(sim.probe, i / OUTLINE_N, 0);
      outlinePos[ptr++] = ox + lx * u + dx * v;
      outlinePos[ptr++] = oy + ly * u + dy * v;
      outlinePos[ptr++] = oz + lz * u + dz * v;
    }
    for (let i = OUTLINE_N; i >= 0; i--) {
      const [u, v] = planeFromBeam(sim.probe, i / OUTLINE_N, sim.probe.depth);
      outlinePos[ptr++] = ox + lx * u + dx * v;
      outlinePos[ptr++] = oy + ly * u + dy * v;
      outlinePos[ptr++] = oz + lz * u + dz * v;
    }
    outlineAttr.needsUpdate = true;

    if (shouldReadLabels()) {
      const now = performance.now();
      const continuous = draggingProbe || sweepPlaying || (phoneTracker?.isTracking() ?? false);
      if (!continuous || now - lastLabelReadMs >= 90) {
        if (labelTimer !== null) { clearTimeout(labelTimer); labelTimer = null; }
        computeLabels(true);
        lastLabelReadMs = now;
      } else if (labelTimer === null) {
        labelTimer = window.setTimeout(() => {
          labelTimer = null;
          if (shouldReadLabels() && frame) {
            computeLabels(true);
            lastLabelReadMs = performance.now();
            publishSimulationSnapshot();
            dirtyUS = true;
          }
        }, 95);
      }
    } else {
      labels = [];
      classifiedStructures = [];
      sortedActiveStructuresInSlice = [];
    }
    dirty3D = true;
  } else if (planeMesh.visible) {
    dirty3D = true;
  }
  dirtySim = false;
  dirtyAnim = false;
  dirtyUS = true;
  if (sliceChanged) {
    publishSimulationSnapshot();
  }
}

function ensureParentIdLut(): Uint16Array {
  const key = `${activeTupleKey}:${structs.length}`;
  if (parentIdLutTupleKey === key && parentIdLut.length === structs.length + 1 && respWeightLut.length === structs.length + 1) {
    return parentIdLut;
  }
  const lut = new Uint16Array(structs.length + 1);
  const rwLut = new Float32Array(structs.length + 1);
  for (let i = 0; i < structs.length; i++) {
    const id = i + 1;
    lut[id] = id;
    const s = structs[i];
    rwLut[id] = getRespiratoryExcursionWeight(s.id, s.category);
    if (!s.id.includes('_lumen')) continue;
    let pIdx: number | undefined;
    if (s.parentOrganId) pIdx = structIdxMap.get(s.parentOrganId);
    if (!pIdx) {
      const stripped = s.id.replace(/_lumen(_l)?$/, '$1');
      pIdx = structIdxMap.get(stripped)
        ?? structIdxMap.get(`urinary_${stripped}`)
        ?? structIdxMap.get(s.id.replace(/_thoracic_lumen(_l)?$/, '$1'));
    }
    if (pIdx && pIdx > 0 && pIdx <= structs.length) {
      lut[id] = pIdx;
    }
  }
  parentIdLut = lut;
  respWeightLut = rwLut;
  parentIdLutTupleKey = key;
  return lut;
}

const firstOccRowCol = new Int32Array(LABEL_W);
const firstOccIdCol = new Int32Array(LABEL_W);

function computeLabels(readGpu = true) {
  if (readGpu || !hasLabelBuf) {
    const rb0 = performance.now();
    renderer.readRenderTargetPixels(sim.rtLabel, 0, 0, LABEL_W, LABEL_H, infoBuf);
    profiler.recordPassTimings({ readbackMs: performance.now() - rb0 });
    hasLabelBuf = true;
  }
  const p = sim.probe;
  const idx = structIdxMap;
  const pLut = ensureParentIdLut();
  const activeLabelList = diagnosticOverrideActive && activeDiagnosticView ? activeDiagnosticView.labels : preset.labels;
  const activeReqList = diagnosticOverrideActive && activeDiagnosticView ? activeDiagnosticView.labels : (preset.requiredTargets ?? []);
  const wantSet = new Set(activeLabelList);
  const reqSet = new Set(activeReqList);
  if (activeSide === 'left') {
    for (const lid of activeLabelList) {
      if (idx.has(`${lid}_l`)) wantSet.add(`${lid}_l`);
      if (lid.endsWith('_r')) {
        const lCounter = `${lid.slice(0, -2)}_l`;
        if (idx.has(lCounter)) wantSet.add(lCounter);
      }
    }
    for (const lid of activeReqList) {
      if (idx.has(`${lid}_l`)) reqSet.add(`${lid}_l`);
      if (lid.endsWith('_r')) {
        const lCounter = `${lid.slice(0, -2)}_l`;
        if (idx.has(lCounter)) reqSet.add(lCounter);
      }
    }
  }
  const psoasK = idx.get('psoas') ?? -9, psoasLK = idx.get('psoas_l') ?? -9;
  const boneK = idx.get('hip_bone') ?? -9, boneLK = idx.get('hip_bone_l') ?? -9;
  const femurK = idx.get('femur') ?? -9, femurLK = idx.get('femur_l') ?? -9;
  const pleuraK = idx.get('parietal_pleura') ?? -9;
  const pleuraLK = idx.get('parietal_pleura_l') ?? idx.get('pleura_l') ?? -9;
  const pleuraLId = idx.has('parietal_pleura_l') ? 'parietal_pleura_l' : (idx.has('pleura_l') ? 'pleura_l' : 'parietal_pleura');
  type Acc = { su: number; sv: number; n: number; pts: number[] };
  type ClsAcc = { centralCount: number; obscuredPxCount: number; su: number; sv: number };
  const acc = new Map<string, Acc>();
  const clsAccMap = new Map<number, ClsAcc>();
  const buildContoursNow = showContours && !cleanImage;
  const cBMap = buildContoursNow ? new Map<number, number[]>() : null;
  const cIMap = buildContoursNow ? new Map<number, number[]>() : null;
  const bonePts: number[] = [];
  seenBone.fill(0);
  firstBoneRow.fill(-1);
  boneRun.fill(0);
  seenLung.fill(0);
  firstOccRowCol.fill(LABEL_H + 1);
  firstOccIdCol.fill(0);
  centralIdsBuf.fill(0);
  groupedIdsBuf.fill(0);
  sliceHasPleura = false;
  sliceMaxRespWeight = 0;
  sliceHasArtery = false;
  sliceHasHeart = false;
  const add = (key: string, u: number, v: number) => {
    let a = acc.get(key); if (!a) { a = { su: 0, sv: 0, n: 0, pts: [] }; acc.set(key, a); }
    a.su += u; a.sv += v; a.n++; a.pts.push(u, v);
  };
  const emitContourCell = (ci: number, cj: number) => {
    if (!cIMap || !cBMap) return;
    const ck = cj * LABEL_W + ci;
    const gid = groupedIdsBuf[ck];
    if (gid <= 0 || gid > structs.length) return;
    let iArr = cIMap.get(gid);
    if (!iArr) { iArr = []; cIMap.set(gid, iArr); }
    iArr.push(ci, cj);
    const left = ci > 0 ? groupedIdsBuf[ck - 1] : 0;
    const right = ci + 1 < LABEL_W ? groupedIdsBuf[ck + 1] : 0;
    const down = cj > 0 ? groupedIdsBuf[ck - LABEL_W] : 0;
    const up = cj + 1 < LABEL_H ? groupedIdsBuf[ck + LABEL_W] : 0;
    if (left !== gid || right !== gid || down !== gid || up !== gid) {
      let bArr = cBMap.get(gid);
      if (!bArr) { bArr = []; cBMap.set(gid, bArr); }
      bArr.push(ci, cj);
    }
  };
  // Single fused LABEL_W x LABEL_H pass: IDs, lumen grouping, label anchors,
  // slice classification stats, physiological activity flags, and row-lagged contours.
  for (let j = 0; j < LABEL_H; j++) {
    const r = (j + 0.5) / LABEL_H * p.depth;
    for (let i = 0; i < LABEL_W; i++) {
      const k = j * LABEL_W + i;
      const o = k * 4;
      const id = infoBuf[o] + (infoBuf[o + 1] << 8);
      centralIdsBuf[k] = id;
      const gid = id < pLut.length ? pLut[id] : id;
      groupedIdsBuf[k] = gid;
      if (j > 0 && buildContoursNow) emitContourCell(i, j - 1);
      if (!id || id > structs.length) continue;
      const s = structs[id - 1];
      if (!s) continue;
      const cat = s.category;
      const [u, v] = planeFromBeam(p, (i + 0.5) / LABEL_W, r);

      // Update classifySliceStructures occluder & stats (matches overlayRenderer.ts)
      if (firstOccIdCol[i] === 0 && (cat === 'bone' || cat === 'lung' || cat === 'airway')) {
        firstOccRowCol[i] = j;
        firstOccIdCol[i] = id;
      }
      if (cat !== 'skin') {
        let ca = clsAccMap.get(id);
        if (!ca) {
          ca = { centralCount: 0, obscuredPxCount: 0, su: 0, sv: 0 };
          clsAccMap.set(id, ca);
        }
        ca.centralCount++;
        ca.su += u;
        ca.sv += v;
        const isSelfOcc = firstOccIdCol[i] === id || cat === 'pleura';
        if (!isSelfOcc && j > firstOccRowCol[i] + 1) {
          ca.obscuredPxCount++;
        }
      }

      if (j === 0 || cat === 'skin') continue;

      // Track physiological motion activity in the active slice
      if (cat === 'pleura' || cat === 'lung') sliceHasPleura = true;
      else if (cat === 'artery') sliceHasArtery = true;
      else if (cat === 'heart') sliceHasHeart = true;
      const rw = id < respWeightLut.length ? respWeightLut[id] : getRespiratoryExcursionWeight(s.id, cat);
      if (rw > sliceMaxRespWeight) sliceMaxRespWeight = rw;

      if (cat === 'bone') {
        if (firstBoneRow[i] < 0) {
          boneRun[i] = Math.min(255, boneRun[i] + 1);
          if (boneRun[i] >= 2) firstBoneRow[i] = j - 1;
        }
      } else {
        if (firstBoneRow[i] < 0) boneRun[i] = 0;
        const periostealExempt = (cat === 'articular_nerve' || reqSet.has(s.id)) && j < firstBoneRow[i] + 5;
        if (firstBoneRow[i] >= 0 && j >= firstBoneRow[i] + 2 && !periostealExempt) {
          continue;
        }
      }
      if (cat === 'lung' && firstBoneRow[i] < 0 && !seenLung[i]) {
        const isLeftLung = s.id.endsWith('_l') || s.id.includes('_l_');
        const plK = isLeftLung && pleuraLK > 0 ? pleuraLK : pleuraK;
        const plId = isLeftLung && pleuraLK > 0 ? pleuraLId : 'parietal_pleura';
        if (plK > 0) {
          seenLung[i] = 1;
          add(plId, u, v);
        }
      }
      if ((id === boneK || id === boneLK || id === femurK || id === femurLK) && !seenBone[i]) {
        bonePts.push(u, v); seenBone[i] = 1;
      }
      if ((id === psoasK || id === psoasLK) && infoBuf[o + 2] > 140 && (activeLabelList.includes('psoas_tendon') || userMovedProbe)) {
        add(id === psoasLK && idx.has('psoas_tendon_l') ? 'psoas_tendon_l' : 'psoas_tendon', u, v);
      }
      add(s.id, u, v);
    }
  }
  labelReadRev++;
  if (buildContoursNow && cIMap && cBMap) {
    for (let i = 0; i < LABEL_W; i++) emitContourCell(i, LABEL_H - 1);
    const nextContours = new Map<string, StructureContour>();
    for (const [gid, iArr] of cIMap) {
      const sid = structs[gid - 1].id;
      const bArr = cBMap.get(gid) ?? [];
      nextContours.set(sid, {
        index: gid,
        id: sid,
        boundaryPixels: new Uint16Array(bArr),
        interiorPixels: new Uint16Array(iArr),
      });
    }
    cachedContours = nextContours;
    cachedContoursReady = true;
  } else {
    cachedContours.clear();
    cachedContoursReady = false;
  }

  // Finalize classifiedStructures (equivalent to classifySliceStructures with zero extra pixel scan)
  if (frame) {
    const pfRect = display.planeRect();
    const uMin = pfRect.uMin, uMax = pfRect.uMax, vMin = pfRect.vTop, vMax = pfRect.vBot;
    const fOrig = frame.origin, fLat = frame.lat, fDepth = frame.depth, fElev = frame.elev;
    const minCentral = 2;
    const nearbyElevWindow = 0.018;
    const clsOut: ClassifiedSliceStructure[] = [];
    const seenIndices = new Set<number>();
    const hasWorldCenters = structWorldCenters.length >= structs.length * 3;
    for (const [id, ca] of clsAccMap) {
      const meta = structs[id - 1];
      if (!meta || meta.category === 'skin') continue;
      seenIndices.add(id);
      const shadowedFrac = ca.centralCount > 0 ? ca.obscuredPxCount / ca.centralCount : 0;
      let elevDistM = 0;
      if (meta.center?.length >= 3) {
        const cOff = (id - 1) * 3;
        const cx = hasWorldCenters ? structWorldCenters[cOff] : meta.center[0];
        const cy = hasWorldCenters ? structWorldCenters[cOff + 1] : meta.center[1];
        const cz = hasWorldCenters ? structWorldCenters[cOff + 2] : meta.center[2];
        elevDistM = Math.abs(
          (cx - fOrig.x) * fElev.x
          + (cy - fOrig.y) * fElev.y
          + (cz - fOrig.z) * fElev.z,
        );
      }
      const isSurfaceOccluder = meta.category === 'bone' || meta.category === 'lung' || meta.category === 'airway' || meta.category === 'pleura';
      const isShadowed = (!isSurfaceOccluder && shadowedFrac >= 0.65) || (isSurfaceOccluder && shadowedFrac >= 0.85);
      let visibilityClass: ClassifiedSliceStructure['visibilityClass'];
      if (isShadowed && ca.centralCount > 0) {
        visibilityClass = 'acoustically_obscured';
      } else if (ca.centralCount >= minCentral) {
        visibilityClass = 'central_plane_visible';
      } else {
        continue;
      }
      clsOut.push({
        index: id,
        id: meta.id,
        name: meta.name,
        category: meta.category,
        visibilityClass,
        centralPixelCount: ca.centralCount,
        elevOnlyPixelCount: 0,
        meanShadowAmp: 1.0,
        shadowedFraction: shadowedFrac,
        anchorUv: [ca.su / Math.max(1, ca.centralCount), ca.sv / Math.max(1, ca.centralCount)],
        elevDistanceM: elevDistM,
      });
    }
    const padLat = 0.012, padDepth = 0.010;
    for (let idx0 = 0; idx0 < structs.length; idx0++) {
      const id = idx0 + 1;
      if (seenIndices.has(id)) continue;
      const meta = structs[idx0];
      if (!meta || meta.category === 'skin' || !meta.center || meta.center.length < 3) continue;
      const cOff = idx0 * 3;
      const cx = hasWorldCenters ? structWorldCenters[cOff] : meta.center[0];
      const cy = hasWorldCenters ? structWorldCenters[cOff + 1] : meta.center[1];
      const cz = hasWorldCenters ? structWorldCenters[cOff + 2] : meta.center[2];
      const rx = cx - fOrig.x, ry = cy - fOrig.y, rz = cz - fOrig.z;
      const u = rx * fLat.x + ry * fLat.y + rz * fLat.z;
      const v = rx * fDepth.x + ry * fDepth.y + rz * fDepth.z;
      const eDist = Math.abs(rx * fElev.x + ry * fElev.y + rz * fElev.z);
      let halfElev = 0;
      if (meta.min?.length >= 3 && meta.max?.length >= 3) {
        halfElev = Math.abs(fElev.x) * (meta.max[0] - meta.min[0]) * 0.5
          + Math.abs(fElev.y) * (meta.max[1] - meta.min[1]) * 0.5
          + Math.abs(fElev.z) * (meta.max[2] - meta.min[2]) * 0.5;
      }
      const clearanceM = Math.max(0, eDist - halfElev);
      if (clearanceM > nearbyElevWindow || u < uMin - padLat || u > uMax + padLat || v < vMin - padDepth || v > vMax + padDepth) continue;
      clsOut.push({
        index: id,
        id: meta.id,
        name: meta.name,
        category: meta.category,
        visibilityClass: 'nearby_context',
        centralPixelCount: 0,
        elevOnlyPixelCount: 0,
        meanShadowAmp: 1.0,
        shadowedFraction: 0,
        anchorUv: [Math.min(uMax, Math.max(uMin, u)), Math.min(vMax, Math.max(vMin, v))],
        elevDistanceM: clearanceM,
      });
    }
    classifiedStructures = clsOut;
  } else {
    classifiedStructures = [];
  }
  const classById = new Map(classifiedStructures.map((c) => [c.id, c.visibilityClass]));

  const nearest = (pts: number[], cu: number, cv: number) => {
    let best = -1, bd = 1e9;
    for (let k = 0; k < pts.length; k += 2) { const d = (pts[k] - cu) ** 2 + (pts[k + 1] - cv) ** 2; if (d < bd) { bd = d; best = k; } }
    return best < 0 ? null : [pts[best], pts[best + 1], Math.sqrt(bd)];
  };
  const catColor: Record<string, string> = {
    nerve: '#ffd84a', articular_nerve: '#4ce69e', artery: '#ff6a5c', vein: '#7aa2ff',
    muscle: '#ffb1a1', fascia: '#bfe7ff', bone: '#fff2d6', ligament: '#f1e6cc',
    capsule: '#f1e6cc', labrum: '#d3eef7', pleura: '#7ee8ff', lung: '#5bc8f5',
    airway: '#b8e2f2', gland: '#ffa89e', cartilage: '#d9eef7', bursa: '#9fd7ee',
    viscus: '#e59a8e', bowel: '#dfaa94', heart: '#ef767a', blood: '#d94854', brain: '#ebc1ba',
    eye: '#9de0fa', meninges: '#d8edf9', fluid_viscus: '#7fd4f7', fat: '#f2dfa6',
  };
  const soft: Lab[] = [];
  let totalSlicePixels = 0;
  for (const [key, a] of acc) {
    if (key === 'hip_bone' || key === 'hip_bone_l' || key === 'femur' || key === 'femur_l') continue;
    totalSlicePixels += a.n;
  }
  const minDominantArea = Math.max(140, totalSlicePixels * 0.01);
  const DOMINANT_CATS = new Set(['muscle', 'viscus', 'heart', 'lung', 'brain', 'gland', 'bowel', 'fluid_viscus', 'eye']);
  for (const [key, a] of acc) {
    if (key === 'hip_bone' || key === 'hip_bone_l' || key === 'femur' || key === 'femur_l') continue;
    const meta = structs[(idx.get(key) ?? 1) - 1];
    if (!meta) continue;
    if (meta.category === 'articular_nerve' && display.mode === MODES.SONO) continue;
    const baseKey = key.replace(/_(r|l)$/, '');
    const inPreset = wantSet.has(key);
    const isRequired = reqSet.has(key) || (activeSide === 'left' && reqSet.has(baseKey));
    const minN = isRequired ? 2 : (inPreset ? 3 : (meta.category === 'artery' || meta.category === 'vein' || meta.category === 'nerve' ? 8 : 10));
    if (a.n < minN) continue;
    const q = nearest(a.pts, a.su / a.n, a.sv / a.n)!;
    const t = tissueFor(meta);
    const basePri = key === 'psoas_tendon' || key === 'psoas_tendon_l' ? 9.5 : (t.priority ?? 1);
    const directLabelIdx = activeLabelList.indexOf(key);
    const labelIdx = directLabelIdx >= 0 ? directLabelIdx : (inPreset ? activeLabelList.indexOf(baseKey) : -1);
    const orderBoost = labelIdx >= 0 && !userMovedProbe ? Math.max(0, 1.8 - labelIdx * 0.14) : 0;
    const areaBoost = Math.min(3.4, Math.log1p(a.n / 35) * 1.15);
    const isNamedFat = meta.category === 'fat' && (meta.id.startsWith('orbital_fat') || meta.id.startsWith('infrapatellar_fat'));
    const dominantBoost = (DOMINANT_CATS.has(meta.category) || isNamedFat) && a.n >= minDominantArea ? 2.2 : 0;
    const requiredBoost = isRequired ? 2.0 : 0;
    const pri = basePri + (inPreset && !userMovedProbe ? 3.0 : (inPreset ? 1.0 : 0)) + orderBoost + areaBoost + dominantBoost + requiredBoost;
    soft.push({
      text: SHORT[key] ?? SHORT[baseKey] ?? meta.name.replace(/\s+\((R|L)\)$/, ''),
      ax: q[0], ay: q[1],
      color: key === 'psoas_tendon' || key === 'psoas_tendon_l' ? '#f6f0e0' : (catColor[meta.category] ?? '#ffffff'),
      pri,
      visibilityClass: classById.get(key) ?? 'central_plane_visible',
      sid: meta.id,
      category: meta.category,
      area: a.n,
      isRequired,
      fullName: meta.name,
    });
  }
  const seenSoftText = new Set<string>();
  const out: Lab[] = [];
  for (const l of soft.sort((a, b) => b.pri - a.pri)) {
    if (seenSoftText.has(l.text)) continue;
    seenSoftText.add(l.text);
    out.push(l);
    if (out.length >= 22) break;
  }

  // cortical bony landmarks for hip pod transformed into active side probe coordinates over shared bilateral pelvis
  const wideScan = userMovedProbe || sweepPlaying || sweepT < 0.98 || Math.hypot(pose.slide, pose.shift) > 20;
  if (activeRegion === 'hip' && frame && bonePts.length && (preset.boneLabels.length || wideScan)) {
    const aiisTrue = landmarks['Anterior inferior iliac spine']?.clone().add(new THREE.Vector3(0.0073, 0.0084, 0.0053));
    const LMS: [string, THREE.Vector3 | undefined][] = [
      ['AIIS', aiisTrue],
      ['IPE', landmarks['Iliopubic eminence']],
      ['ASIS', landmarks['Anterior superior iliac spine']],
      ['Greater troch.', new THREE.Vector3(-0.130, -0.012, -0.025)],
      ['Greater troch.', new THREE.Vector3(-0.117, -0.042, -0.037)],
      ['Ischial tub.', new THREE.Vector3(-0.054, -0.045, -0.054)],
      ['Post. ilium', new THREE.Vector3(-0.096, 0.050, -0.036)],
      ['Post. acetabulum', new THREE.Vector3(-0.090, 0.006, -0.022)],
      ['Inf.-med. acetabulum', new THREE.Vector3(-0.057, -0.018, 0.010)],
      ['Femoral head', new THREE.Vector3(-0.075, 0.012, 0.020)],
      ['Femoral neck', new THREE.Vector3(-0.094, -0.024, 0.012)],
    ];
    const FEMUR_LMS = new Set(['Greater troch.', 'Femoral head', 'Femoral neck']);
    const seenLm = new Set<string>();
    for (const [short, Ploc] of LMS) {
      if (seenLm.has(short)) continue;
      if (!wideScan && !preset.boneLabels.includes(short)) continue;
      if (!Ploc) continue;
      const PwWorld = podLocalToWorld(Ploc, 'hip', activeSide);
      const savedWorld: [number, number, number] = [PwWorld.x, PwWorld.y, PwWorld.z];
      const d = PwWorld.sub(frame.origin);
      if (Math.abs(d.dot(frame.elev)) > 0.018) continue;
      const q = nearest(bonePts, d.dot(frame.lat), d.dot(frame.depth));
      if (q && q[2] < 0.018) {
        seenLm.add(short);
        const isFemur = FEMUR_LMS.has(short);
        const baseBoneId = isFemur ? 'femur' : 'hip_bone';
        const boneSid = (activeSide === 'left' && idx.has(`${baseBoneId}_l`)) ? `${baseBoneId}_l` : baseBoneId;
        const boneMeta = structs[(idx.get(boneSid) ?? 0) - 1];
        out.push({
          text: short,
          ax: q[0],
          ay: q[1],
          color: '#fff2d6',
          pri: preset.boneLabels.includes(short) ? 14 : 11,
          visibilityClass: 'central_plane_visible',
          sid: boneSid,
          category: 'bone',
          fullName: `${short} (${boneMeta?.name ?? (isFemur ? 'Femur' : 'Hip bone')})`,
          landmarkWorld: savedWorld,
        });
      }
    }
  }
  for (const l of out) {
    const prev = prevLabelState.get(l.text);
    if (prev && Math.hypot(l.ax - prev.ax, l.ay - prev.ay) < 0.025) {
      const smAx = prev.ax * 0.42 + l.ax * 0.58;
      const smAy = prev.ay * 0.42 + l.ay * 0.58;
      if (l.category === 'bone' || !isRayBoneShadowed(p, smAx, smAy)) {
        l.ax = smAx;
        l.ay = smAy;
      }
      prev.ax = l.ax;
      prev.ay = l.ay;
    } else {
      prevLabelState.set(l.text, { ax: l.ax, ay: l.ay, dirIdx: prev?.dirIdx ?? -1, dist: prev?.dist ?? 36 });
    }
  }
  if (prevLabelState.size > 48) {
    const keep = new Set(out.map((l) => l.text));
    for (const k of prevLabelState.keys()) if (!keep.has(k)) prevLabelState.delete(k);
  }
  labels = (cleanImage || examController.areLabelsAndCaptionsHidden())
    ? []
    : out.sort((a, b) => b.pri - a.pri);
  const activeSet = new Set<string>();
  for (const c of classifiedStructures) activeSet.add(c.id);
  for (const l of labels) {
    if (l.sid && idx.has(l.sid)) activeSet.add(l.sid);
  }
  sortedActiveStructuresInSlice = Array.from(activeSet).sort();
}

/* ------------------------------------------------- calibration statistics */
(window as any).__spStats = () => {
  const env = new Uint16Array(NL * NS * 4);
  const fullInfo = new Uint16Array(NL * NS * 4);
  renderer.readRenderTargetPixels(sim.rtEnv, 0, 0, NL, NS, env);
  renderer.readRenderTargetPixels(sim.rtScat, 0, 0, NL, NS, fullInfo, undefined, 1);
  const groups = new Map<string, number[]>();
  for (let j = 0; j < NS; j += 2) {
    for (let i = 0; i < NL; i += 2) {
      const o = (j * NL + i) * 4;
      const e = THREE.DataUtils.fromHalfFloat(env[o]);
      const v5Gain = (Number(sim.common.uAcousticsV5.value) > 0.5) ? 5.0 : 0.0;
      const db = 20 * Math.log10(Math.max(e, 1e-7)) + display.gain + v5Gain;
      const g0 = Math.min(1, Math.max(0, (db + display.dr) / display.dr));
      const ss = (a: number, b: number, x: number) => { const t = Math.min(1, Math.max(0, (x - a) / (b - a))); return t * t * (3 - 2 * t); };
      const lutBase = 0.028;
      const loToe = lutBase + ss(0, 0.20, g0) * 0.068;
      const lut = lutBase + (Math.pow(g0, 1.88) * 0.92 + g0 * g0 * (3 - 2 * g0) * 0.08) * (0.965 - lutBase);
      const g = Math.min(0.965, Math.max(0, loToe + (lut - loToe) * ss(0.06, 0.28, g0)));
      const id = decodeHalfFloatId(THREE.DataUtils.fromHalfFloat(fullInfo[o]));
      const ten = THREE.DataUtils.fromHalfFloat(fullInfo[o + 1]);
      const st = id > 0 ? structs[id - 1] : undefined;
      const key = st ? st.category + (ten > 0.55 ? '+tendon' : '') : 'fat(bg)';
      (groups.get(key) ?? groups.set(key, []).get(key)!).push(g);
    }
  }
  const out: Record<string, string> = {};
  for (const [k, v] of groups) {
    v.sort((a, b) => a - b);
    const q = (f: number) => v[Math.min(v.length - 1, Math.floor(f * v.length))].toFixed(4);
    out[k] = `n=${v.length} mean=${(v.reduce((a, b) => a + b, 0) / v.length).toFixed(4)} p50=${q(0.5)} p95=${q(0.95)} p99=${q(0.99)}`;
  }
  return out;
};

/* ------------------------------------------------------------------- HUD */
function oriLabels(lat: THREE.Vector3): [string, string] {
  const ax = Math.abs(lat.x), ay = Math.abs(lat.y), az = Math.abs(lat.z);
  if (ay >= ax && ay >= az) return lat.y > 0 ? ['CAUDAL', 'CRANIAL'] : ['CRANIAL', 'CAUDAL'];
  if (az >= ax && az >= ay) return lat.z > 0 ? ['POSTERIOR', 'ANTERIOR'] : ['ANTERIOR', 'POSTERIOR'];
  const s = activeSide === 'left' ? -1 : 1;
  return (lat.x * s) > 0 ? ['LATERAL', 'MEDIAL'] : ['MEDIAL', 'LATERAL'];
}

function drawHUD() {
  renderedLabelBoxes = [];
  const hud = $<HTMLCanvasElement>('hud');
  const g = hud.getContext('2d')!;
  g.setTransform(DPR, 0, 0, DPR, 0, 0);
  const W = hud.width / DPR, H = hud.height / DPR;
  g.clearRect(0, 0, W, H);
  const p = sim.probe;
  const hudScale = isDesktopSitePhoneViewport() ? 1.85 : 1.0;
  const baseFont = `600 ${Math.round(11 * hudScale)}px Inter, system-ui, sans-serif`;
  const boldFont = `700 ${Math.round(11 * hudScale)}px Inter, system-ui, sans-serif`;
  g.font = baseFont;
  g.fillStyle = '#9fb0c0';
  g.textBaseline = 'middle';
  const name = p.kind === 'convex' ? 'C5-2' : ui.kind === 'hockey' ? 'L15-7' : 'L12-5';
  const sideTag = activeSide === 'left' ? 'L' : 'R';
  const infoY = hudScale > 1 ? (overlaysHidden ? Math.round(12 * hudScale) : Math.round(39 * hudScale)) : (isMobileViewport() ? (overlaysHidden ? 12 : 35) : 44);
  if (!cleanImage) {
    const viewTag = diagnosticOverrideActive && activeDiagnosticView
      ? (activeDiagnosticView.shortLabel ?? activeDiagnosticView.title.split('—')[0].trim())
      : `${sideTag} ${preset.short}`;
    g.fillText(`${name} · ${viewTag} · ${p.freq.toFixed(1)} MHz · D ${(p.depth * 100).toFixed(1)} cm · G ${display.gain} dB · DR ${display.dr}`, Math.round(12 * hudScale), infoY);
  }
  if (frozen && !cleanImage) {
    const fw = Math.round(76 * hudScale);
    const fh = Math.round(19 * hudScale);
    g.fillStyle = '#49b6ff';
    g.fillRect(W - Math.round(12 * hudScale) - fw, Math.round(infoY - fh * 0.5), fw, fh);
    g.fillStyle = '#07131e';
    g.font = boldFont;
    g.fillText('❄ FROZEN', W - Math.round(6 * hudScale) - fw, infoY);
    g.font = baseFont;
  }

  // Lift-off / acoustic coupling warning banner
  if (lastContactMetrics.state === 'LIFT_OFF' || lastContactMetrics.state === 'FREE_SPACE') {
    const msg = '⚠ PROBE LIFT-OFF — ACOUSTIC COUPLING LOST';
    g.font = boldFont;
    const mw = g.measureText(msg).width + Math.round(20 * hudScale);
    const mh = Math.round(22 * hudScale);
    const my = Math.round(infoY + 12 * hudScale);
    const mx = Math.max(Math.round(12 * hudScale), (W - mw) * 0.5);
    g.fillStyle = 'rgba(180, 42, 42, 0.88)';
    g.beginPath(); g.roundRect(mx, my, mw, mh, Math.round(5 * hudScale)); g.fill();
    g.fillStyle = '#fff5f5';
    g.fillText(msg, mx + Math.round(10 * hudScale), my + mh * 0.5);
    g.font = baseFont;
  }

  // depth scale (along the central beam)
  const r = display.planeRect();
  const right = display.planeToCss(r.uMax, 0, W).x + Math.round(8 * hudScale);
  g.strokeStyle = '#7d8a96'; g.fillStyle = '#9fb0c0'; g.lineWidth = hudScale > 1 ? 1.5 : 1;
  g.beginPath();
  const y0 = display.planeToCss(0, 0, W).y, y1 = display.planeToCss(0, p.depth, W).y;
  g.moveTo(right, y0); g.lineTo(right, y1);
  for (let mm = 0; mm <= p.depth * 1000 + 0.1; mm += 5) {
    const y = display.planeToCss(0, mm / 1000, W).y;
    const big = mm % 10 === 0;
    g.moveTo(right, y); g.lineTo(right + Math.round((big ? 7 : 4) * hudScale), y);
    if (big) g.fillText(`${mm / 10}`, right + Math.round(10 * hudScale), y);
  }
  g.stroke();
  // focus marker
  const fy = display.planeToCss(0, p.focus, W).y;
  g.fillStyle = '#ff8a3d';
  g.beginPath();
  g.moveTo(right - 2 * hudScale, fy);
  g.lineTo(right - 9 * hudScale, fy - 5 * hudScale);
  g.lineTo(right - 9 * hudScale, fy + 5 * hudScale);
  g.fill();
  // orientation derived from current transducer lateral vector
  const [leftLab, rightLab] = frame ? oriLabels(frame.lat) : ['LATERAL', 'MEDIAL'];
  const tl = display.planeToCss(r.uMin, r.vTop, W);
  const oriY = y0 - Math.round(8 * hudScale);
  g.fillStyle = '#ff8a3d';
  g.beginPath(); g.arc(tl.x + 6 * hudScale, oriY, 4 * hudScale, 0, Math.PI * 2); g.fill();
  g.fillStyle = '#9fb0c0';
  g.fillText(leftLab, tl.x + Math.round(14 * hudScale), oriY);
  const tr = display.planeToCss(r.uMax, r.vTop, W);
  g.textAlign = 'right'; g.fillText(rightLab, tr.x, oriY); g.textAlign = 'left';

  if (showContours && !cleanImage && examController.isRevealed() && hasLabelBuf && classifiedStructures.length) {
    const contours = cachedContoursReady
      ? cachedContours
      : extractStructureContours(groupedIdsBuf, LABEL_W, LABEL_H, structs);
    const cellW = Math.max(1.5, ((r.uMax - r.uMin) * display.pxPerM) / LABEL_W);
    const cellH = Math.max(1.5, (p.depth * display.pxPerM) / LABEL_H);
    renderOverlayContours(
      g,
      classifiedStructures,
      contours,
      (i, j) => {
        const [u, v] = planeFromBeam(p, (i + 0.5) / LABEL_W, ((j + 0.5) / LABEL_H) * p.depth);
        return display.planeToCss(u, v, W);
      },
      { w: cellW, h: cellH },
      {
        contourOpacity,
        contourMode,
        cleanImage,
        examMode: examController.isActive(),
        examRevealed: examController.isRevealed(),
        revealOnDemand: false,
      },
    );
  }

  if (selectedStructureId && !cleanImage && examController.isRevealed() && hasLabelBuf && structs.length) {
    const activePod = pods.get(activeRegion);
    const matchedIds = resolveHighlightedStructureIds(selectedStructureId, structs, Boolean(activePod?.mirroredX));
    const targetIndices: number[] = [];
    for (const mid of matchedIds) {
      const idx1 = structIdxMap.get(mid);
      if (idx1) targetIndices.push(idx1);
    }
    if (targetIndices.length) {
      const selKey = `${labelReadRev}|${selectedStructureId}|${activeTupleKey}`;
      let selContours = cachedSelContoursKey === selKey ? cachedSelContours : null;
      if (!selContours) {
        selContours = extractStructureContours(centralIdsBuf, LABEL_W, LABEL_H, structs, targetIndices);
        cachedSelContours = selContours;
        cachedSelContoursKey = selKey;
      }
      const cellW = Math.max(1.5, ((r.uMax - r.uMin) * display.pxPerM) / LABEL_W);
      const cellH = Math.max(1.5, (p.depth * display.pxPerM) / LABEL_H);
      const selMeta = structs[(structIdxMap.get(selectedStructureId) ?? 0) - 1];
      const selColor = _catColorMap[selMeta?.category ?? ''] ?? '#38e2ff';
      g.save();
      for (const c of selContours.values()) {
        g.fillStyle = selColor;
        g.globalAlpha = 0.22;
        const iPts = c.interiorPixels;
        for (let k = 0; k < iPts.length; k += 2) {
          const [u, v] = planeFromBeam(p, (iPts[k] + 0.5) / LABEL_W, ((iPts[k + 1] + 0.5) / LABEL_H) * p.depth);
          const pos = display.planeToCss(u, v, W);
          g.fillRect(pos.x - cellW * 0.5, pos.y - cellH * 0.5, cellW + 0.4, cellH + 0.4);
        }
        g.globalAlpha = 0.96;
        const bPts = c.boundaryPixels;
        const dotW = Math.max(2.0, cellW * 0.95);
        const dotH = Math.max(2.0, cellH * 0.95);
        for (let k = 0; k < bPts.length; k += 2) {
          const [u, v] = planeFromBeam(p, (bPts[k] + 0.5) / LABEL_W, ((bPts[k + 1] + 0.5) / LABEL_H) * p.depth);
          const pos = display.planeToCss(u, v, W);
          g.fillRect(pos.x - dotW * 0.5, pos.y - dotH * 0.5, dotW, dotH);
        }
      }
      g.restore();
    }
  }

  if (showLabels && !cleanImage && examController.isRevealed() && labels.length) {
    drawLabels(g, W, H, hudScale);
  }
  if (selectedStructureId) {
    updateStructIdCardUI(selectedTemporarilyRevealed);
  }
}

function drawLabels(g: CanvasRenderingContext2D, W: number, H: number, hudScale = 1.0) {
  const compact = labels.length > 12;
  const fPx = Math.round((compact ? 11 : 12) * hudScale);
  const baseLabelFont = `600 ${fPx}px Inter, system-ui, sans-serif`;
  const boldLabelFont = `700 ${fPx}px Inter, system-ui, sans-serif`;
  g.font = baseLabelFont;
  const activePod = pods.get(activeRegion);
  const matchedSelectedSet = selectedStructureId
    ? resolveHighlightedStructureIds(selectedStructureId, structs, Boolean(activePod?.mirroredX))
    : null;
  const boxes: { x: number; y: number; w: number; h: number }[] = [];
  const nextHitBoxes: RenderedLabelBox[] = [];
  const anchors = labels.map((l) => display.planeToCss(l.ax, l.ay, W));
  const mL = 4 * hudScale, mT = 58 * hudScale, mR = 30 * hudScale, mB = 48 * hudScale;
  const gX = 3 * hudScale, gY = 2 * hudScale;
  const hit = (b: { x: number; y: number; w: number; h: number }, skipAnchorIdx = -1) =>
    b.x < mL || b.y < mT || b.x + b.w > W - mR || b.y + b.h > H - mB ||
    boxes.some((o) => !(b.x + b.w + gX < o.x || o.x + o.w + gX < b.x || b.y + b.h + gY < o.y || o.y + o.h + gY < b.y)) ||
    anchors.some((an, ai) => ai !== skipAnchorIdx && an.x > b.x - gX && an.x < b.x + b.w + gX && an.y > b.y - gY && an.y < b.y + b.h + gY);
  const dirs = [
    [1, -1], [-1, -1], [1, 1], [-1, 1],
    [1, 0], [-1, 0], [0, -1], [0, 1],
    [1, -0.45], [-1, -0.45], [1, 0.45], [-1, 0.45],
  ];
  const padX = Math.round((compact ? 8 : 10) * hudScale);
  const th = Math.round((compact ? 16 : 18) * hudScale);
  const dists = hudScale > 1 ? [16, 28, 42, 60, 82, 108].map((d) => Math.round(d * hudScale)) : [16, 28, 42, 60, 82, 108];
  labels.forEach((l, i) => {
    const a = anchors[i];
    const cacheKey = `${fPx}:${l.text}`;
    let tw = labelWidthCache.get(cacheKey);
    if (tw === undefined) {
      tw = g.measureText(l.text).width + padX;
      labelWidthCache.set(cacheKey, tw);
    }
    const makeBox = (di: number, dist: number) => {
      const [dx, dy] = dirs[di];
      const cx = a.x + dx * dist, cy = a.y + dy * dist * 0.72;
      return { x: dx > 0 ? cx : dx < 0 ? cx - tw : cx - tw / 2, y: cy - th / 2, w: tw, h: th };
    };
    const st = prevLabelState.get(l.text);
    let placed: { x: number; y: number; w: number; h: number } | null = null;
    let isDirect = false;
    if ((l.area ?? 0) >= 240) {
      const bDirect = { x: a.x - tw * 0.5, y: a.y - th * 0.5, w: tw, h: th };
      if (!hit(bDirect, i)) {
        placed = bDirect;
        isDirect = true;
      }
    }
    if (!placed && st && st.dirIdx >= 0 && st.dirIdx < dirs.length) {
      const bPrev = makeBox(st.dirIdx, hudScale > 1 ? Math.round(st.dist * hudScale) : st.dist);
      if (!hit(bPrev)) placed = bPrev;
    }
    if (!placed) {
      for (const dist of dists) {
        for (let di = 0; di < dirs.length; di++) {
          const b = makeBox(di, dist);
          if (!hit(b)) {
            placed = b;
            if (st) { st.dirIdx = di; st.dist = dist / hudScale; }
            break;
          }
        }
        if (placed) break;
      }
    }
    if (!placed && l.isRequired) {
      const hitNoAnchor = (b: { x: number; y: number; w: number; h: number }) =>
        b.x < mL || b.y < mT || b.x + b.w > W - mR || b.y + b.h > H - mB ||
        boxes.some((o) => !(b.x + b.w + gX < o.x || o.x + o.w + gX < b.x || b.y + b.h + gY < o.y || o.y + o.h + gY < b.y));
      const extDists = hudScale > 1 ? [16, 28, 42, 60, 82, 108, 134, 162].map((d) => Math.round(d * hudScale)) : [16, 28, 42, 60, 82, 108, 134, 162];
      for (const dist of extDists) {
        for (let di = 0; di < dirs.length; di++) {
          const b = makeBox(di, dist);
          if (!hitNoAnchor(b)) {
            placed = b;
            if (st) { st.dirIdx = di; st.dist = dist / hudScale; }
            break;
          }
        }
        if (placed) break;
      }
    }
    if (!placed) return;
    boxes.push(placed);
    if (l.sid) {
      nextHitBoxes.push({
        id: l.sid,
        text: l.text,
        name: l.fullName ?? l.text,
        category: l.category ?? 'structure',
        color: l.color,
        x: placed.x,
        y: placed.y,
        w: placed.w,
        h: placed.h,
        ax: l.ax,
        ay: l.ay,
        anchorCssX: a.x,
        anchorCssY: a.y,
        landmarkWorld: l.landmarkWorld,
      });
    }
    const isBoneLandmark = l.sid === 'hip_bone' || l.sid === 'hip_bone_l' || l.sid === 'femur' || l.sid === 'femur_l';
    const isSelected = Boolean(
      selectedStructureId &&
      l.sid &&
      (l.sid === selectedStructureId || matchedSelectedSet?.has(l.sid)) &&
      (!selectedLabelText || !isBoneLandmark || l.text === selectedLabelText),
    );
    const isHovered = Boolean(
      !isSelected &&
      hoveredLabelId &&
      l.sid === hoveredLabelId &&
      (!hoveredLabelText || l.text === hoveredLabelText),
    );

    g.save();
    if (selectedStructureId && !isSelected) {
      g.globalAlpha = 0.68;
    }
    if (!isDirect || isSelected) {
      const ex = Math.max(placed.x, Math.min(a.x, placed.x + placed.w)), ey = Math.max(placed.y, Math.min(a.y, placed.y + placed.h));
      if (!isDirect) {
        g.strokeStyle = isSelected ? l.color : 'rgba(255,255,255,0.75)';
        g.lineWidth = isSelected ? 2 * hudScale : (hudScale > 1 ? 1.5 : 1);
        g.beginPath(); g.moveTo(a.x, a.y); g.lineTo(ex, ey); g.stroke();
      }
      g.fillStyle = l.color;
      g.beginPath(); g.arc(a.x, a.y, (compact ? 2.1 : 2.4) * hudScale, 0, Math.PI * 2); g.fill();
      if (isSelected) {
        g.strokeStyle = l.color;
        g.lineWidth = 1.6 * hudScale;
        g.beginPath(); g.arc(a.x, a.y, 5.5 * hudScale, 0, Math.PI * 2); g.stroke();
      }
    }
    g.fillStyle = isSelected
      ? 'rgba(12, 22, 36, 0.95)'
      : (isDirect ? 'rgba(10,13,17,0.62)' : 'rgba(10,13,17,0.74)');
    if (isSelected) {
      g.shadowColor = l.color;
      g.shadowBlur = 8 * hudScale;
    }
    g.beginPath(); g.roundRect(placed.x, placed.y, placed.w, placed.h, 4 * hudScale); g.fill();
    if (isSelected || isHovered) {
      g.shadowBlur = 0;
      g.strokeStyle = isSelected ? l.color : 'rgba(255,255,255,0.68)';
      g.lineWidth = (isSelected ? 1.8 : 1.2) * hudScale;
      g.stroke();
    }
    g.shadowBlur = 0;
    g.font = isSelected ? boldLabelFont : baseLabelFont;
    g.fillStyle = isSelected ? '#ffffff' : l.color;
    g.textBaseline = 'middle';
    g.fillText(l.text, placed.x + padX * 0.5, placed.y + th / 2 + 0.5);
    g.restore();
  });
  renderedLabelBoxes = nextHitBoxes;
}

/* ------------------------------------------------------------------ loop */
const _clipDefaultN = new THREE.Vector3(0, 1, 0);
const _clipDelta = new THREE.Vector3();
const _clipNorm = new THREE.Vector3();
const _clipPt = new THREE.Vector3();
function updateClip() {
  const wantClip = !!frame && cutOn && !wholeBodyOverview;
  if (renderer.localClippingEnabled !== wantClip) {
    renderer.localClippingEnabled = wantClip;
  }
  if (!wantClip || !frame) { clipPlane.set(_clipDefaultN, 1e3); return; }
  const s = Math.sign(_clipDelta.subVectors(camera.position, frame.origin).dot(frame.elev)) || 1;
  _clipNorm.copy(frame.elev).multiplyScalar(-s);
  _clipPt.copy(frame.origin).addScaledVector(_clipNorm, -0.0004);
  clipPlane.setFromNormalAndCoplanarPoint(_clipNorm, _clipPt);
}

function loop() {
  requestAnimationFrame(loop);
  const now = performance.now();
  const dt = Math.min(0.1, (now - lastTick) / 1000);
  lastTick = now;
  if (!frozen) {
    simClock.advance(dt);
  }
  if (sweepPlaying) {
    sweepT = Math.min(1, sweepT + dt * 0.18);
    applySweep(sweepT);
    if (sweepT >= 1) { sweepPlaying = false; updateSweepBtn(); syncNeedle(); dirtySim = true; }
  }
  const simMs = (window as any).__SP_T_SIM ?? 0;
  const sliceNeedsPhys = !hasLabelBuf
    ? (activeRegion === 'thorax_abd' || activeRegion === 'neck_bp' || physToggles.cardiacPulseEnabled)
    : (
        (physToggles.respirationEnabled && (sliceHasPleura || sliceMaxRespWeight > 0))
        || (physToggles.cardiacPulseEnabled && (sliceHasArtery || sliceHasHeart))
      );
  if (
    !frozen &&
    !simClock.isPaused() &&
    !wholeBodyOverview &&
    !orbitActive &&
    !draggingProbe &&
    !(phoneTracker?.isTracking() ?? false) &&
    sliceNeedsPhys &&
    simMs > 0 &&
    simMs < 40 &&
    now - lastLungAnimMs > Math.max(260, simMs * 6)
  ) {
    lastLungAnimMs = now;
    dirtyAnim = true;
  }
  if (orbitActive || controlsSettling) {
    const moved = controls.update();
    if (!orbitActive && !moved) controlsSettling = false;
  }
  let simCpuMs: number | undefined;
  const t0 = performance.now();
  if (dirtySim || pendingForceSim) {
    const forceSim = pendingForceSim;
    pendingForceSim = false;
    runSim(true, forceSim);
    simCpuMs = performance.now() - t0;
    (window as any).__SP_T_SIM = simCpuMs;
  } else if (dirtyAnim && frame) {
    runSim(false);
    simCpuMs = performance.now() - t0;
    (window as any).__SP_T_SIM = simCpuMs;
  }
  if (!dirty3D && !dirtyUS) {
    if (simCpuMs !== undefined) {
      profiler.recordPassTimings({ simCpuMs, frameDeltaMs: dt * 1000 });
    }
    return;
  }
  const t1 = performance.now();
  const full = { w: cachedCanvasW || window.innerWidth, h: cachedCanvasH || window.innerHeight };
  renderer.setRenderTarget(null);
  renderer.setScissorTest(false);
  renderer.setViewport(0, 0, full.w, full.h);
  renderer.setClearColor(0x000000, 0);
  renderer.clear();
  // 3D
  const r3 = cachedR3;
  updateClip();
  const nextAspect = r3.w / Math.max(1, r3.h);
  if (Math.abs(camera.aspect - nextAspect) > 1e-5) {
    camera.aspect = nextAspect;
    camera.updateProjectionMatrix();
  }
  key.target.position.copy(controls.target);
  renderer.setViewport(r3.x, r3.y, r3.w, r3.h);
  renderer.setScissor(r3.x, r3.y, r3.w, r3.h);
  renderer.setScissorTest(true);
  renderer.render(scene, camera);
  if (selectedStructureId) updateStructIdBeacon3D();
  // US (cached offscreen rtCache when only 3D camera orbits)
  const ru = cachedRU;
  const needUSRedraw = dirtyUS;
  display.renderCached(renderer, ru, DPR, needUSRedraw);
  if (needUSRedraw) drawHUD();
  dirty3D = dirtyUS = false;
  const frameCpuMs = performance.now() - t1;
  (window as any).__SP_T_FRAME = frameCpuMs;
  (window as any).__SP_FRAMES = ((window as any).__SP_FRAMES ?? 0) + 1;
  if (dt > 0.001) {
    const instFps = Math.min(120, 1 / dt);
    physFpsEma = physFpsEma * 0.85 + instFps * 0.15;
  }
  const snrThrottleMs = 1500;
  if (now - lastPhysStatsMs >= 500 && !overlaysHidden && !document.body.classList.contains('exam')) {
    const snrEl = display as unknown as { __cachedSnr?: number | null; __lastSnrAt?: number; __snrDirty?: boolean };
    if (needUSRedraw) snrEl.__snrDirty = true;
    const drawerOpen = document.body.classList.contains('mobile-drawer-open');
    if (
      display && !drawerOpen &&
      (snrEl.__cachedSnr === undefined || (snrEl.__snrDirty && now - (snrEl.__lastSnrAt ?? -Infinity) >= snrThrottleMs))
    ) {
      snrEl.__lastSnrAt = now;
      snrEl.__snrDirty = false;
      snrEl.__cachedSnr = display.requestCachedRoiSnrAsync(renderer, (s) => {
        snrEl.__cachedSnr = s;
        const el = document.getElementById('usPhysicsStats');
        if (el) {
          const fpsTxt = `${Math.round(physFpsEma)} fps`;
          el.textContent = s !== null ? `${fpsTxt} · SNR ${s.toFixed(1)}` : fpsTxt;
        }
      });
    }
    lastPhysStatsMs = now;
    const statsEl = document.getElementById('usPhysicsStats');
    if (statsEl && display) {
      const snr = snrEl.__cachedSnr ?? null;
      const fpsTxt = `${Math.round(physFpsEma)} fps`;
      statsEl.textContent = snr !== null ? `${fpsTxt} · SNR ${snr.toFixed(1)}` : fpsTxt;
    }
  }
  profiler.recordPassTimings({ simCpuMs, frameCpuMs, frameDeltaMs: dt * 1000 });
}

boot().catch((e) => { console.error(e); loadMsg('Failed to load: ' + (e?.message ?? e)); });
