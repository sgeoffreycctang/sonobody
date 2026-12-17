import type { ProbeKind } from '../core/contracts';
import type { BodyRegionId } from '../regions';

export interface DiagnosticViewSpec {
  id: string;
  region: BodyRegionId;
  title: string;
  description: string;
  probe: ProbeKind;
  depthM: number;
  focusM: number;
  gainDb: number;
  pressMm: number;
  anchorLocalM: [number, number, number];
  lat: [number, number, number];
  beam: [number, number, number];
  labels: string[];
}

export const DIAGNOSTIC_VIEWS: DiagnosticViewSpec[] = [
  {
    id: 'head_vertex_scalp',
    region: 'head_face',
    title: 'Vertex Scalp — Continuous Layers & Calvarium',
    description:
      'Coronal high-frequency view across the vertex showing continuous scalp layers (subcutis, galea aponeurotica, loose areolar plane, pericranium) over outer calvarial table and superior sagittal sinus.',
    probe: 'linear',
    depthM: 0.045,
    focusM: 0.018,
    gainDb: 2,
    pressMm: 3,
    anchorLocalM: [0.0, 0.1437, -0.02],
    lat: [1, 0, 0],
    beam: [0, -1, 0],
    labels: [
      'scalp_subcutis',
      'epicranial_aponeurosis',
      'loose_areolar_scalp',
      'pericranium',
      'parietal_bone',
      'parietal_bone_l',
      'sup_sagittal_sinus',
      'cranial_dura',
      'csf_subarachnoid',
      'brain_cerebrum_r',
      'brain_cerebrum_l',
      'falx_cerebri',
    ],
  },
  {
    id: 'head_orbit',
    region: 'head_face',
    title: 'Transorbital — Globe, Optic Nerve & Retrobulbar Fat',
    description:
      'Oblique transorbital scan across the right globe toward the orbital apex showing intraocular fluid space, extraocular muscles, retrobulbar fat, and optic nerve course.',
    probe: 'linear',
    depthM: 0.06,
    focusM: 0.03,
    gainDb: -2,
    pressMm: 2,
    anchorLocalM: [-0.03, 0.026, 0.0785],
    lat: [0.93016, 0.0, 0.36717],
    beam: [0.35857, 0.21514, -0.90837],
    labels: [
      'eyeball_r',
      'optic_nerve_r',
      'orbital_fat_r',
      'orbital_muscles_r',
      'sphenoid_bone',
      'cranial_dura',
    ],
  },
  {
    id: 'head_transcranial',
    region: 'head_face',
    title: 'Transtemporal Cranial — Calvarial Shadow vs Intracranial Anatomy',
    description:
      'Transtemporal B-mode preserves calvarial cortical reflection and posterior acoustic shadowing; switch to ANATOMY or Dissection to inspect cerebral hemispheres, ventricles, thalamus, brainstem, and meninges.',
    probe: 'convex',
    depthM: 0.14,
    focusM: 0.075,
    gainDb: 4,
    pressMm: 4,
    anchorLocalM: [-0.0805, 0.055, -0.015],
    lat: [0, 0, 1],
    beam: [0.99504, -0.0995, 0],
    labels: [
      'temporal_bone',
      'parietal_bone',
      'temporalis',
      'cranial_dura',
      'csf_subarachnoid',
      'brain_cerebrum_r',
      'brain_cerebrum_l',
      'thalamus_basal_r',
      'thalamus_basal_l',
      'lateral_ventricles',
      'third_fourth_ventricle',
      'brainstem',
      'cerebellum_r',
      'tentorium_cerebelli',
      'falx_cerebri',
      'intracranial_arteries',
    ],
  },
  {
    id: 'thorax_cardiac',
    region: 'thorax_abd',
    title: 'Parasternal Cardiac Window — Myocardium & Four Chambers',
    description:
      'Asymmetric left thoracic parasternal oblique view showing right and left ventricles, atria, myocardium, pericardium, and adjacent left lung and pleural border.',
    probe: 'convex',
    depthM: 0.14,
    focusM: 0.07,
    gainDb: 4,
    pressMm: 6,
    anchorLocalM: [0.01, 0.14, 0.0909],
    lat: [0.84078, 0.52617, 0.12739],
    beam: [0.14981, 0, -0.98872],
    labels: [
      'myocardium',
      'heart_rv',
      'heart_lv',
      'heart_ra',
      'heart_la',
      'parietal_pleura_l',
      'lung_l_sup',
      'parietal_pleura',
    ],
  },
  {
    id: 'thorax_lung_r',
    region: 'thorax_abd',
    title: 'Right Anterior Thorax — Pleural Line & Upper/Middle Lung',
    description:
      'Longitudinal right anterior intercostal window demonstrating rib acoustic shadows, intercostal muscle, pleural line, and right upper/middle lobes.',
    probe: 'linear',
    depthM: 0.06,
    focusM: 0.025,
    gainDb: 0,
    pressMm: 5,
    anchorLocalM: [-0.064, 0.145, 0.0965],
    lat: [0, 1, 0],
    beam: [0, 0, -1],
    labels: ['rib3', 'rib4', 'int_intercostal', 'parietal_pleura', 'lung_sup', 'lung_mid'],
  },
  {
    id: 'thorax_lung_l',
    region: 'thorax_abd',
    title: 'Left Anterior Thorax — Left Pleural Line & Cardiac Notch',
    description:
      'Longitudinal left anterior intercostal window demonstrating distinct left two-lobed lung anatomy, left parietal pleura, and adjacent myocardial border.',
    probe: 'linear',
    depthM: 0.06,
    focusM: 0.025,
    gainDb: 0,
    pressMm: 5,
    anchorLocalM: [0.07, 0.145, 0.0962],
    lat: [0, 1, 0],
    beam: [0, 0, -1],
    labels: ['rib4_l', 'parietal_pleura_l', 'lung_l_sup', 'myocardium'],
  },
  {
    id: 'ruq_morison',
    region: 'thorax_abd',
    title: 'Right Upper Quadrant (Morison Pouch) — Liver & Right Kidney',
    description:
      'Right coronal oblique abdominal view demonstrating hepatic parenchyma, hepatorenal interface, lower-lying right kidney, right adrenal, and ascending colon.',
    probe: 'convex',
    depthM: 0.14,
    focusM: 0.08,
    gainDb: 2,
    pressMm: 8,
    anchorLocalM: [-0.1407, -0.035, 0.013],
    lat: [0, 1, 0],
    beam: [0.95067, 0, -0.31022],
    labels: ['liver', 'kidney', 'adrenal_r', 'ascending_colon', 'duodenum', 'renal_v_r', 'ureter_r'],
  },
  {
    id: 'luq_splenorenal',
    region: 'thorax_abd',
    title: 'Left Upper Quadrant — Spleen, Left Kidney & Stomach',
    description:
      'Left coronal oblique abdominal view confirming true organ asymmetry: homogeneous spleen, higher left kidney and renal pelvis, stomach, left adrenal, and left pleura/lower lung without mirrored liver.',
    probe: 'convex',
    depthM: 0.14,
    focusM: 0.08,
    gainDb: 2,
    pressMm: 8,
    anchorLocalM: [0.1479, -0.01, -0.0062],
    lat: [0, 1, 0],
    beam: [-0.95067, 0, -0.31022],
    labels: ['spleen', 'kidney_l', 'renal_pelvis_l', 'stomach', 'adrenal_l', 'parietal_pleura_l', 'lung_l_inf'],
  },
  {
    id: 'epigastric_pancreas',
    region: 'thorax_abd',
    title: 'Epigastric Transverse — Pancreas, Duct, Liver, IVC & Aorta',
    description:
      'Midline transverse epigastric scan showing left hepatic lobe, gallbladder, duodenum, pancreas and pancreatic duct anterior to SMV, SMA, IVC (right), and abdominal aorta (left).',
    probe: 'convex',
    depthM: 0.14,
    focusM: 0.075,
    gainDb: 2,
    pressMm: 8,
    anchorLocalM: [0.006, -0.022, 0.1032],
    lat: [1, 0, 0],
    beam: [0, 0, -1],
    labels: [
      'liver',
      'gallbladder',
      'stomach',
      'duodenum',
      'pancreas',
      'pancreatic_duct',
      'bile_duct',
      'smv',
      'sma',
      'ivc',
      'abd_aorta',
    ],
  },
  {
    id: 'pelvis_bladder',
    region: 'hip',
    title: 'Anterior Pelvis — Urinary Bladder, Prostate & Rectum',
    description:
      'Suprapubic sagittal midline view showing anechoic urinary bladder with posterior enhancement anterior to urethra, prostate, rectum, endopelvic fascia, and pelvic peritoneum.',
    probe: 'convex',
    depthM: 0.13,
    focusM: 0.065,
    gainDb: 0,
    pressMm: 8,
    anchorLocalM: [0.0, 0.0068, 0.0845],
    lat: [0, 0.96823, -0.25006],
    beam: [0, -0.25006, -0.96823],
    labels: ['urinary_bladder', 'urethra', 'prostate', 'rectum', 'endopelvic_fascia', 'peritoneum_pelvic'],
  },
];

export function getDiagnosticView(id: string): DiagnosticViewSpec | undefined {
  return DIAGNOSTIC_VIEWS.find((v) => v.id === id);
}
