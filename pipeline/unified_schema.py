"""Unified schema-driven Z-Anatomy mapping for ARCH-3D (all 7 SonoBody pods).

Provides:
- Strict NC_BLOCKED_RE matching all 132/132 CC-BY-NC / CC-BY-NC-SA objects in Startup.blend.
- TA2.csv taxonomy loader/joiner.
- Default-include / explicit-exclude object classifier across all 7,184 Startup.blend objects.
- Exact license classifier ('CC BY-SA 4.0', 'CC BY-SA 3.0', 'CC BY 4.0', 'NLM VH PD', 'original_authored').
- Pod ownership & seam table across all 7 pods matching catalog ROI bounds.
- Canonical sid/masterId preservation + sono-relevant GROUPS un-merging with anatomical_graph hierarchy edges.
- Whole-body tiered high-fidelity bone/cartilage/disc budgets (10k-32k major, 4k-10k medium, 1.6k-4.5k small).
- 4-primitive metadata classification (volumetric_solid, acoustic_sheet, analytic_tube, layered_organ).
"""
from __future__ import annotations

import csv
import re
from pathlib import Path
from typing import Any

import catalog as cat_hip
import catalog_head_face as cat_head_face
import catalog_lower_limb as cat_lower_limb
import catalog_neck_bp as cat_neck_bp
import catalog_spine_pain as cat_spine_pain
import catalog_thorax_abd as cat_thorax_abd
import catalog_upper_limb as cat_upper_limb
from config import CACHE_DIR, POD_SPECS

ALL_PODS: tuple[str, ...] = (
    'head_face', 'neck_bp', 'thorax_abd', 'spine_pain', 'hip', 'lower_limb', 'upper_limb',
)

CATALOG_BY_POD: dict[str, Any] = {
    'head_face': cat_head_face,
    'neck_bp': cat_neck_bp,
    'thorax_abd': cat_thorax_abd,
    'spine_pain': cat_spine_pain,
    'hip': cat_hip,
    'lower_limb': cat_lower_limb,
    'upper_limb': cat_upper_limb,
}

NC_BLOCKED_RE = re.compile(
    r'(kidney|renal\s+pelvis|cochlea|vestibul|semicircular|malleus|incus|stapes|tympanic|'
    r'bony\s+labyrinth|membranous\s+labyrinth|inner\s+ear)',
    re.I,
)
UNEXPECTED_LIC_RE = re.compile(r'(by-nc|non-?commercial|cowley|dundee)', re.I)
ANN_SUFFIX_RE = re.compile(r'\.(j|t|g|s|i|ol|or|el|er|o|e)$', re.I)

# Exact axillary/deltopectoral seam shared between neck_bp and upper_limb.
SEAM_NECK_UPPER_Z_MM = 1360.0
SEAM_NECK_UPPER_HALF_OVERLAP_MM = 15.0
SEAM_NECK_UPPER_ABS_X_MM = 255.0

POD_OWNERSHIP_AND_SEAMS: dict[str, dict[str, Any]] = {
    'head_face': {
        'z_min': 1435.0, 'z_max': 1740.0,
        'x_min': -145.0, 'x_max': 145.0,
        'y_min': -175.0, 'y_max': 135.0,
        'seams': ['neck_bp'],
    },
    'neck_bp': {
        'z_min': 1180.0, 'z_max': 1600.0,
        'x_min': -255.0, 'x_max': 255.0,
        'y_min': -180.0, 'y_max': 180.0,
        'seams': ['head_face', 'thorax_abd', 'upper_limb'],
    },
    'thorax_abd': {
        'z_min': 875.0, 'z_max': 1430.0,
        'x_min': -265.0, 'x_max': 265.0,
        'y_min': -175.0, 'y_max': 165.0,
        'seams': ['neck_bp', 'spine_pain', 'hip'],
    },
    'spine_pain': {
        'z_min': 800.0, 'z_max': 1160.0,
        'x_min': -245.0, 'x_max': 245.0,
        'y_min': -150.0, 'y_max': 170.0,
        'seams': ['thorax_abd', 'hip'],
    },
    'hip': {
        'z_min': 660.0, 'z_max': 1130.0,
        'x_min': -250.0, 'x_max': 250.0,
        'y_min': -160.0, 'y_max': 180.0,
        'seams': ['thorax_abd', 'spine_pain', 'lower_limb'],
    },
    'lower_limb': {
        'z_min': -2.0, 'z_max': 840.0,
        'x_min': -230.0, 'x_max': 230.0,
        'y_min': -180.0, 'y_max': 180.0,
        'seams': ['hip'],
    },
    'upper_limb': {
        'z_min': 680.0, 'z_max': 1375.0,
        'x_min': -380.0, 'x_max': 380.0,
        'y_min': -180.0, 'y_max': 180.0,
        'seams': ['neck_bp'],
    },
}

# Major pelvic / long / cranial landmark bones (10,000-32,000 tris, p95 <= 7.2 mm, landmark <= 5.5 mm).
MAJOR_BONE_BASES: set[str] = {
    'hip_bone', 'ilium', 'femur', 'tibia', 'fibula',
    'humerus', 'radius', 'ulna', 'scapula', 'sacrum',
    'parietal_bone', 'occipital_bone', 'frontal_bone', 'mandible',
}

# Medium bones (4,000-10,000 tris): vertebrae, ribs, clavicle, sternum, patella, calcaneus, talus, facial/cranial bones.
MEDIUM_BONE_BASES: set[str] = {
    'c1', 'c1_atlas', 'c2', 'c2_axis', 'c3', 'c3_vert', 'c4', 'c4_vert', 'c5', 'c5_vert', 'c6', 'c7',
    't1', 't2', 't3', 't4', 't5', 't6', 't7', 't8', 't9', 't10', 't11', 't12',
    'l1', 'l2', 'l3', 'l4', 'l5', 'coccyx',
    'rib1', 'rib2', 'rib3', 'rib4', 'rib5', 'rib6', 'rib7', 'rib8', 'rib9', 'rib10', 'rib11', 'rib12',
    'clavicle', 'sternum', 'manubrium', 'sternum_manubrium', 'sternum_body', 'xiphoid',
    'patella', 'calcaneus', 'talus', 'navicular', 'cuboid',
    'maxilla', 'zygomatic_bone', 'temporal_bone', 'sphenoid_bone', 'ethmoid_bone',
}

# Explicit landmark bone targets (used for Hausdorff audit & ROI subdivision).
# Balanced to land total packed raw GLBs across all 7 pods + body_shell right in ~52-68 MB (< 72 MB target).
LANDMARK_BONE_TARGETS: dict[str, dict[str, Any]] = {
    # Major pelvic / lower limb
    'hip_bone': {'target_tris': 18000, 'max_tris': 28000, 'sub_if_below': 10000, 'p95_limit_mm': 5.5},
    'ilium': {'target_tris': 14000, 'max_tris': 22000, 'sub_if_below': 8000, 'p95_limit_mm': 5.5},
    'femur': {'target_tris': 15000, 'max_tris': 26000, 'sub_if_below': 8000, 'p95_limit_mm': 7.2},
    'tibia': {'target_tris': 14000, 'max_tris': 24000, 'sub_if_below': 8000, 'p95_limit_mm': 7.2},
    'fibula': {'target_tris': 10000, 'max_tris': 18000, 'sub_if_below': 6000, 'p95_limit_mm': 7.2},
    'sacrum': {'target_tris': 14000, 'max_tris': 22000, 'sub_if_below': 7000, 'p95_limit_mm': 5.5},
    # Major cranial
    'parietal_bone': {'target_tris': 11000, 'max_tris': 18000, 'sub_if_below': 6000, 'p95_limit_mm': 5.5},
    'occipital_bone': {'target_tris': 13000, 'max_tris': 22000, 'sub_if_below': 7000, 'p95_limit_mm': 5.5},
    'frontal_bone': {'target_tris': 14000, 'max_tris': 22000, 'sub_if_below': 7000, 'p95_limit_mm': 5.5},
    'mandible': {'target_tris': 12000, 'max_tris': 20000, 'sub_if_below': 6500, 'p95_limit_mm': 5.5},
    # Major upper limb / neck_bp
    'humerus': {'target_tris': 12000, 'max_tris': 20000, 'sub_if_below': 6000, 'p95_limit_mm': 7.2},
    'radius': {'target_tris': 10000, 'max_tris': 16000, 'sub_if_below': 5000, 'p95_limit_mm': 7.2},
    'ulna': {'target_tris': 10000, 'max_tris': 16000, 'sub_if_below': 5000, 'p95_limit_mm': 7.2},
    'scapula': {'target_tris': 14000, 'max_tris': 22000, 'sub_if_below': 7000, 'p95_limit_mm': 6.5},
    # Pilot landmark cervical/thoracic/shoulder bones + medium landmarks
    'c5': {'target_tris': 8500, 'max_tris': 12000, 'sub_if_below': 4500, 'p95_limit_mm': 5.5},
    'c6': {'target_tris': 9500, 'max_tris': 14000, 'sub_if_below': 5000, 'p95_limit_mm': 5.5},
    'c7': {'target_tris': 9500, 'max_tris': 14000, 'sub_if_below': 5000, 'p95_limit_mm': 5.5},
    'rib1': {'target_tris': 8200, 'max_tris': 12000, 'sub_if_below': 4000, 'p95_limit_mm': 6.5},
    'rib2': {'target_tris': 8000, 'max_tris': 12000, 'sub_if_below': 4000, 'p95_limit_mm': 6.5},
    'clavicle': {'target_tris': 8200, 'max_tris': 12000, 'sub_if_below': 4000, 'p95_limit_mm': 6.5},
    'patella': {'target_tris': 4200, 'max_tris': 6500, 'sub_if_below': 2200, 'p95_limit_mm': 5.5},
    'calcaneus': {'target_tris': 5600, 'max_tris': 8500, 'sub_if_below': 2800, 'p95_limit_mm': 5.5},
    'talus': {'target_tris': 4800, 'max_tris': 7500, 'sub_if_below': 2400, 'p95_limit_mm': 5.5},
    'l1': {'target_tris': 6500, 'max_tris': 10000, 'sub_if_below': 3500, 'p95_limit_mm': 6.0},
    'l2': {'target_tris': 6500, 'max_tris': 10000, 'sub_if_below': 3500, 'p95_limit_mm': 6.0},
    'l3': {'target_tris': 6500, 'max_tris': 10000, 'sub_if_below': 3500, 'p95_limit_mm': 6.0},
    'l4': {'target_tris': 6500, 'max_tris': 10000, 'sub_if_below': 3500, 'p95_limit_mm': 6.0},
    'l5': {'target_tris': 6800, 'max_tris': 10000, 'sub_if_below': 3500, 'p95_limit_mm': 6.0},
    'scaphoid': {'target_tris': 4000, 'max_tris': 8500, 'sub_if_below': 2000, 'p95_limit_mm': 5.0},
    'lunate': {'target_tris': 3600, 'max_tris': 8000, 'sub_if_below': 1800, 'p95_limit_mm': 5.0},
    'triquetrum': {'target_tris': 3600, 'max_tris': 8000, 'sub_if_below': 1800, 'p95_limit_mm': 5.0},
    'pisiform': {'target_tris': 3600, 'max_tris': 8000, 'sub_if_below': 1800, 'p95_limit_mm': 5.0},
    'trapezium': {'target_tris': 3600, 'max_tris': 8000, 'sub_if_below': 1800, 'p95_limit_mm': 5.0},
    'trapezoid': {'target_tris': 3600, 'max_tris': 8000, 'sub_if_below': 1800, 'p95_limit_mm': 5.0},
    'capitate': {'target_tris': 4000, 'max_tris': 8500, 'sub_if_below': 2000, 'p95_limit_mm': 5.0},
    'hamate': {'target_tris': 4000, 'max_tris': 8500, 'sub_if_below': 2000, 'p95_limit_mm': 5.0},
}

HAUSDORFF_LANDMARK_BONES = tuple(LANDMARK_BONE_TARGETS.keys())


def strip_side_suffix(sid: str) -> str:
    if sid.endswith('_l') or sid.endswith('_r'):
        return sid[:-2]
    return sid


def bone_cartilage_budget(sid: str, cat: str) -> dict[str, Any]:
    """Return high-fidelity bone/cartilage/disc optimization budget for any structure across all 7 pods."""
    base = strip_side_suffix(sid)
    if base in LANDMARK_BONE_TARGETS:
        return dict(LANDMARK_BONE_TARGETS[base])
    if cat == 'bone':
        if base in MAJOR_BONE_BASES:
            return {'target_tris': 14000, 'max_tris': 24000, 'sub_if_below': 7000, 'p95_limit_mm': 7.2}
        if base in MEDIUM_BONE_BASES or re.match(r'^(c[1-7]|t\d+|l[1-5]|rib\d+)(_vert)?$', base):
            return {'target_tris': 5400, 'max_tris': 8800, 'sub_if_below': 2800, 'p95_limit_mm': 7.2}
        return {'target_tris': 2600, 'max_tris': 4500, 'sub_if_below': 1600, 'p95_limit_mm': 6.5}
    # cartilages / discs / labra
    if 'disc_' in base or 'meniscus' in base or 'symphysis' in base or 'costal_cart' in base:
        return {'target_tris': 2600, 'max_tris': 4500, 'sub_if_below': 1600, 'p95_limit_mm': 6.5}
    if base in ('thyroid_cart', 'cricoid_cart', 'triradiate', 'epiglottis', 'labrum', 'glenoid_labrum'):
        return {'target_tris': 2800, 'max_tris': 4500, 'sub_if_below': 1600, 'p95_limit_mm': 6.0}
    return {'target_tris': 2000, 'max_tris': 4000, 'sub_if_below': 1200, 'p95_limit_mm': 6.0}


# Sono-relevant GROUPS un-merged into individual child meshes with anatomical_graph hierarchy edges.
UNMERGE_GROUP_SIDS: dict[str, set[str]] = {
    'neck_bp': {
        'ln_axillary_grp', 'ln_axillary_grp_l',
        'ln_interpect_brach', 'ln_interpect_brach_l',
        'cervical_spinal_roots', 'cervical_spinal_roots_l',
    },
    'upper_limb': {
        'elbow_ligs', 'elbow_ligs_l',
        'ln_upper_limb', 'ln_upper_limb_l',
    },
}

# ALL fasciae converted to crisp open 2-manifold ACOUSTIC_SHEET primitives across ALL 7 pods.
# Exceptions kept volumetric_solid: parietal_pleura (PLEURA_FS), thecal_sac (CSF fluid), loose_areolar_scalp (fat cleavage layer).
ACOUSTIC_SHEET_SPECS: dict[str, dict[str, Any]] = {
    # neck_bp & upper_limb (existing pilot specs preserved)
    'carotid_sheath': {'thicknessMm': 0.35, 'anisotropy': 0.85, 'continuityId': 'carotid_sheath_cont'},
    'interscalene_sheath': {'thicknessMm': 0.30, 'anisotropy': 0.82, 'continuityId': 'interscalene_sheath_cont'},
    'axillary_nv_sheath': {'thicknessMm': 0.35, 'anisotropy': 0.85, 'continuityId': 'axillary_nv_sheath_cont'},
    'prevert_fascia': {'thicknessMm': 0.45, 'anisotropy': 0.88, 'continuityId': 'prevert_c5_t2'},
    'pretracheal_fascia': {'thicknessMm': 0.26, 'anisotropy': 0.82, 'continuityId': 'pretracheal_fascia_cont'},
    'inv_cerv_fascia': {'thicknessMm': 0.40, 'anisotropy': 0.84, 'continuityId': 'inv_cerv_fascia_cont'},
    'pec_fascia': {'thicknessMm': 0.45, 'anisotropy': 0.80, 'continuityId': 'pec_fascia_cont'},
    'clavipect_fascia': {'thicknessMm': 0.50, 'anisotropy': 0.86, 'continuityId': 'clavipect_fascia_cont'},
    'deltoid_fascia': {'thicknessMm': 0.45, 'anisotropy': 0.80, 'continuityId': 'deltoid_fascia_cont'},
    'brachial_fascia': {'thicknessMm': 0.50, 'anisotropy': 0.84, 'continuityId': 'brachial_fascia_cont'},
    'antebrachial_fascia': {'thicknessMm': 0.50, 'anisotropy': 0.84, 'continuityId': 'antebrachial_fascia_cont'},
    'lacertus_fibrosus': {'thicknessMm': 0.65, 'anisotropy': 0.92, 'continuityId': 'lacertus_fibrosus_cont'},
    'volar_carpal_lig': {'thicknessMm': 0.70, 'anisotropy': 0.90, 'continuityId': 'guyon_roof_cont'},
    'arcade_of_frohse': {'thicknessMm': 0.55, 'anisotropy': 0.90, 'continuityId': 'arcade_of_frohse_cont'},
    'flexor_retinaculum_hand': {'thicknessMm': 1.10, 'anisotropy': 0.92, 'continuityId': 'carpal_tunnel_roof_cont'},
    'extensor_retinaculum_hand': {'thicknessMm': 0.75, 'anisotropy': 0.90, 'continuityId': 'extensor_retinaculum_cont'},
    'lat_im_septum_arm': {'thicknessMm': 0.55, 'anisotropy': 0.88, 'continuityId': 'lat_im_septum_arm_cont'},
    'med_im_septum_arm': {'thicknessMm': 0.55, 'anisotropy': 0.88, 'continuityId': 'med_im_septum_arm_cont'},
    'palmar_aponeurosis': {'thicknessMm': 0.80, 'anisotropy': 0.90, 'continuityId': 'palmar_aponeurosis_cont'},
    'dorsal_fascia_hand': {'thicknessMm': 0.40, 'anisotropy': 0.82, 'continuityId': 'dorsal_fascia_hand_cont'},
    'biceps_central_aponeurosis': {'thicknessMm': 0.60, 'anisotropy': 0.92, 'continuityId': 'biceps_aponeurosis_cont'},
    'supraspinatus_aponeurosis': {'thicknessMm': 0.65, 'anisotropy': 0.92, 'continuityId': 'supraspinatus_aponeurosis_cont'},
    'infraspinatus_aponeurosis': {'thicknessMm': 0.60, 'anisotropy': 0.90, 'continuityId': 'infraspinatus_aponeurosis_cont'},
    'subscapularis_aponeurosis': {'thicknessMm': 0.60, 'anisotropy': 0.90, 'continuityId': 'subscapularis_aponeurosis_cont'},
    # head_face
    'masseteric_fascia': {'thicknessMm': 0.42, 'anisotropy': 0.84, 'continuityId': 'masseteric_fascia_cont'},
    'temp_fascia_sup': {'thicknessMm': 0.38, 'anisotropy': 0.82, 'continuityId': 'temp_fascia_sup_cont'},
    'deep_temp_fascia': {'thicknessMm': 0.48, 'anisotropy': 0.86, 'continuityId': 'deep_temp_fascia_cont'},
    'epicranial_aponeurosis': {'thicknessMm': 0.68, 'anisotropy': 0.88, 'continuityId': 'galea_cont'},
    'pericranium': {'thicknessMm': 0.34, 'anisotropy': 0.82, 'continuityId': 'pericranium_cont'},
    'suboccipital_fascia': {'thicknessMm': 0.44, 'anisotropy': 0.84, 'continuityId': 'suboccipital_fascia_cont'},
    'smas_fascia': {'thicknessMm': 0.36, 'anisotropy': 0.80, 'continuityId': 'smas_fascia_cont'},
    'parotid_fascia': {'thicknessMm': 0.38, 'anisotropy': 0.82, 'continuityId': 'parotid_fascia_cont'},
    'occipital_fascia': {'thicknessMm': 0.42, 'anisotropy': 0.82, 'continuityId': 'occipital_fascia_cont'},
    'tenons_capsule': {'thicknessMm': 0.32, 'anisotropy': 0.82, 'continuityId': 'tenons_capsule_cont'},
    # thorax_abd
    'linea_alba': {'thicknessMm': 0.92, 'anisotropy': 0.88, 'continuityId': 'linea_alba_cont'},
    'ext_intercostal_mem': {'thicknessMm': 0.48, 'anisotropy': 0.86, 'continuityId': 'ext_intercostal_mem_cont'},
    'int_intercostal_mem': {'thicknessMm': 0.45, 'anisotropy': 0.85, 'continuityId': 'int_intercostal_mem_cont'},
    'diaphragmatic_fascia': {'thicknessMm': 0.36, 'anisotropy': 0.80, 'continuityId': 'diaphragmatic_fascia_cont'},
    'tlf_ant': {'thicknessMm': 0.42, 'anisotropy': 0.85, 'continuityId': 'tlf_ant_cont'},
    'tlf_mid': {'thicknessMm': 0.52, 'anisotropy': 0.87, 'continuityId': 'tlf_mid_cont'},
    'tlf_post': {'thicknessMm': 0.65, 'anisotropy': 0.88, 'continuityId': 'tlf_post_cont'},
    'transversalis_fascia': {'thicknessMm': 0.38, 'anisotropy': 0.82, 'continuityId': 'transversalis_cont'},
    'transversalis': {'thicknessMm': 0.38, 'anisotropy': 0.82, 'continuityId': 'transversalis_cont'},
    'ant_rectus_sheath': {'thicknessMm': 0.52, 'anisotropy': 0.87, 'continuityId': 'ant_rectus_sheath_cont'},
    'post_rectus_sheath': {'thicknessMm': 0.46, 'anisotropy': 0.86, 'continuityId': 'post_rectus_sheath_cont'},
    'peritoneum': {'thicknessMm': 0.28, 'anisotropy': 0.78, 'continuityId': 'peritoneum_cont'},
    'pericardium': {'thicknessMm': 0.54, 'anisotropy': 0.84, 'continuityId': 'pericardium_cont'},
    'perirenal_fascia': {'thicknessMm': 0.34, 'anisotropy': 0.80, 'continuityId': 'perirenal_fascia_cont'},
    'sctl': {'thicknessMm': 0.55, 'anisotropy': 0.88, 'continuityId': 'sctl_cont'},
    'linea_semilunaris': {'thicknessMm': 0.68, 'anisotropy': 0.88, 'continuityId': 'linea_semilunaris_cont'},
    'scarpas_fascia': {'thicknessMm': 0.36, 'anisotropy': 0.80, 'continuityId': 'scarpas_fascia_cont'},
    # spine_pain
    'piriformis_fascia': {'thicknessMm': 0.40, 'anisotropy': 0.83, 'continuityId': 'piriformis_fascia_cont'},
    'spinal_dura': {'thicknessMm': 0.46, 'anisotropy': 0.86, 'continuityId': 'spinal_dura_cont'},
    'intermuscular_septum_lumbar': {'thicknessMm': 0.48, 'anisotropy': 0.84, 'continuityId': 'lumbar_septum_cont'},
    # hip
    'fascia_iliaca': {'thicknessMm': 0.46, 'anisotropy': 0.86, 'continuityId': 'fascia_iliaca_cont'},
    'iliopect_arch': {'thicknessMm': 0.62, 'anisotropy': 0.87, 'continuityId': 'iliopect_arch_cont'},
    'fascia_lata': {'thicknessMm': 0.55, 'anisotropy': 0.86, 'continuityId': 'fascia_lata_cont'},
    'it_tract': {'thicknessMm': 0.90, 'anisotropy': 0.88, 'continuityId': 'it_tract_cont'},
    'investing_abd': {'thicknessMm': 0.38, 'anisotropy': 0.81, 'continuityId': 'investing_abd_cont'},
    'lat_im_septum': {'thicknessMm': 0.52, 'anisotropy': 0.85, 'continuityId': 'lat_fem_septum_cont'},
    'med_im_septum': {'thicknessMm': 0.52, 'anisotropy': 0.85, 'continuityId': 'med_fem_septum_cont'},
    'endopelvic_fascia': {'thicknessMm': 0.38, 'anisotropy': 0.80, 'continuityId': 'endopelvic_fascia_cont'},
    'peritoneum_pelvic': {'thicknessMm': 0.28, 'anisotropy': 0.78, 'continuityId': 'peritoneum_pelvic_cont'},
    # lower_limb
    'popliteal_fascia': {'thicknessMm': 0.46, 'anisotropy': 0.84, 'continuityId': 'popliteal_fascia_cont'},
    'crural_fascia': {'thicknessMm': 0.52, 'anisotropy': 0.85, 'continuityId': 'crural_fascia_cont'},
    'lat_patellar_ret': {'thicknessMm': 0.68, 'anisotropy': 0.87, 'continuityId': 'lat_patellar_ret_cont'},
    'med_patellar_ret': {'thicknessMm': 0.68, 'anisotropy': 0.87, 'continuityId': 'med_patellar_ret_cont'},
    'ant_im_septum_leg': {'thicknessMm': 0.48, 'anisotropy': 0.84, 'continuityId': 'ant_im_septum_leg_cont'},
    'post_im_septum_leg': {'thicknessMm': 0.48, 'anisotropy': 0.84, 'continuityId': 'post_im_septum_leg_cont'},
    'trans_im_septum': {'thicknessMm': 0.46, 'anisotropy': 0.84, 'continuityId': 'trans_im_septum_cont'},
    'flexor_ret': {'thicknessMm': 0.82, 'anisotropy': 0.88, 'continuityId': 'ankle_flexor_ret_cont'},
    'sup_ext_ret': {'thicknessMm': 0.66, 'anisotropy': 0.87, 'continuityId': 'sup_ext_ret_cont'},
    'inf_ext_ret': {'thicknessMm': 0.70, 'anisotropy': 0.87, 'continuityId': 'inf_ext_ret_cont'},
    'sup_fibular_ret': {'thicknessMm': 0.62, 'anisotropy': 0.86, 'continuityId': 'sup_fibular_ret_cont'},
    'inf_fibular_ret': {'thicknessMm': 0.62, 'anisotropy': 0.86, 'continuityId': 'inf_fibular_ret_cont'},
    'plantar_aponeurosis': {'thicknessMm': 0.88, 'anisotropy': 0.88, 'continuityId': 'plantar_aponeurosis_cont'},
    'vasoadductor_mem': {'thicknessMm': 0.44, 'anisotropy': 0.84, 'continuityId': 'vasoadductor_mem_cont'},
    'vl_paraneural': {'thicknessMm': 0.30, 'anisotropy': 0.80, 'continuityId': 'vl_paraneural_cont'},
    'med_fem_im_septum': {'thicknessMm': 0.50, 'anisotropy': 0.85, 'continuityId': 'med_fem_septum_cont'},
    'lat_fem_im_septum': {'thicknessMm': 0.50, 'anisotropy': 0.85, 'continuityId': 'lat_fem_septum_cont'},
}

# True-calibre elliptical ANALYTIC_TUBE_FIELD structures in neck_bp & upper_limb.
ANALYTIC_TUBE_BASES: set[str] = {
    'bp_c5', 'bp_c6', 'bp_c7', 'bp_c8', 'bp_t1',
    'bp_sup_trunk', 'bp_mid_trunk', 'bp_inf_trunk',
    'bp_ant_div_sup', 'bp_ant_div_mid', 'bp_ant_div_inf',
    'bp_post_div_sup', 'bp_post_div_mid', 'bp_post_div_inf',
    'bp_lat_cord', 'bp_post_cord', 'bp_med_cord',
    'mcn', 'axillary_n', 'median_n', 'recurrent_thenar_n', 'ulnar_n', 'radial_n', 'pin_n', 'sup_radial_n',
    'scp_n', 'supraclav_med_n', 'supraclav_int_n', 'supraclav_lat_n',
    'sup_thyroid_a', 'lingual_a', 'trans_cerv_a', 'suprascap_a',
    'brachial_a', 'prof_brach_a', 'axillary_a', 'subclavian_a',
    'radial_a', 'ulnar_a', 'comm_inteross_a', 'post_inteross_a',
    'brachial_v', 'axillary_v', 'subclavian_v', 'cephalic_v', 'basilic_v',
    'mbcn', 'mabcn', 'labcn', 'pabcn', 'ain_n', 'deep_radial_n',
    'phrenic_n', 'rec_laryngeal_n', 'dorsal_scap_n', 'long_thor_n', 'symp_trunk',
    'lat_pec_n', 'med_pec_n', 'sup_subscap_n', 'inf_subscap_n', 'thoracodorsal_n',
    'suprascap_n', 'n_subclavius',
}

CROSS_SEAM_NECK_UPPER_BASES: set[str] = {
    'brachial_a', 'brachial_v', 'prof_brach_a', 'cephalic_v', 'basilic_v',
    'mcn', 'median_n', 'ulnar_n', 'radial_n', 'mbcn', 'mabcn',
    'axillary_nv_sheath', 'brachial_fascia', 'deltoid_fascia',
    'lat_im_septum_arm', 'med_im_septum_arm',
}

# Layered organs & hyaline articular cartilage caps across all 7 pods.
LAYERED_ORGAN_SPECS: dict[str, dict[str, str]] = {
    'trachea': {'layerRole': 'wall', 'parentOrganId': 'trachea'},
    'trachea_lumen': {'layerRole': 'lumen', 'parentOrganId': 'trachea'},
    'esophagus': {'layerRole': 'wall', 'parentOrganId': 'esophagus'},
    'esophagus_lumen': {'layerRole': 'lumen', 'parentOrganId': 'esophagus'},
    'glenohumeral_cart': {'layerRole': 'articular_cartilage', 'parentOrganId': 'humerus'},
    'elbow_articular_cart': {'layerRole': 'articular_cartilage', 'parentOrganId': 'humerus'},
    'radiocarpal_cart': {'layerRole': 'articular_cartilage', 'parentOrganId': 'radius'},
    'hip_articular_cart': {'layerRole': 'articular_cartilage', 'parentOrganId': 'femur'},
    'knee_articular_cart': {'layerRole': 'articular_cartilage', 'parentOrganId': 'femur'},
    'talocrural_cart': {'layerRole': 'articular_cartilage', 'parentOrganId': 'talus'},
    'renal_pyramids': {'layerRole': 'inner_parenchyma', 'parentOrganId': 'kidney_r'},
}

# Extra clean-room Z-Anatomy entries (non-catalog) pulled by patch_missing_whole_body or Phase 3 sheets.
EXTRA_Z_ENTRIES: dict[str, list[tuple[Any, str, str, str]]] = {
    'spine_pain': [
        ('Anterior layer of thoracolumbar fascia.r', 'tlf_ant_r', 'Anterior layer of thoracolumbar fascia (R)', 'fascia'),
        ('Anterior layer of thoracolumbar fascia.l', 'tlf_ant_l', 'Anterior layer of thoracolumbar fascia (L)', 'fascia'),
    ],
    'thorax_abd': [
        ('Costotransverse ligament.r', 'sctl_r', 'Superior costotransverse ligament sheet (R)', 'fascia'),
        ('Costotransverse ligament.l', 'sctl_l', 'Superior costotransverse ligament sheet (L)', 'fascia'),
    ],
}


def infer_vessel_kind(category: str, sid: str = '') -> str:
    cat = (category or '').lower()
    if cat == 'artery':
        return 'artery'
    if cat == 'vein':
        return 'vein'
    s = sid.lower()
    if s in ('aortic_arch', 'brachiocephalic_trunk', 'abd_aorta', 'thor_aorta') or s.endswith(('_a', '_a_l', '_a_r')):
        return 'artery'
    if s in ('svc', 'ivc') or s.endswith(('_v', '_v_l', '_v_r')):
        return 'vein'
    return 'none'


def classify_license(z_obj: str | None, provenance_class: str = '', region: str = '') -> str:
    """Return exact SPDX-friendly license string for asset governance."""
    if z_obj and NC_BLOCKED_RE.search(z_obj):
        raise RuntimeError(f'NC-blocked Z-Anatomy object encountered in license classifier: {z_obj}')
    if provenance_class == 'original_authored_vh_reference':
        return 'NLM VH PD'
    if not z_obj:
        return 'original_authored'
    if region == 'head_face' and re.search(r'(cerebr|cortex|thalam|striat|hippocamp|corpus callosum|brain)', z_obj, re.I):
        return 'CC BY-SA 3.0'
    if re.search(r'\((?:I{1,3}|IV|V|VI{1,3}|IX|X|XI{1,2})\)|(?i:cranial nerve)', z_obj):
        return 'CC BY 4.0'
    return 'CC BY-SA 4.0'


def get_primitive_metadata(sid: str, category: str, pod: str = '') -> dict[str, Any]:
    """Return ARCH-3D 4-primitive metadata fields to mirror on GLB node/mesh extras and manifest."""
    base = strip_side_suffix(sid)
    is_left = sid.endswith('_l')
    side_tag = '_l' if is_left else '_r'
    vk = infer_vessel_kind(category, sid)

    # Keep parietal_pleura, thecal_sac, and loose_areolar_scalp strictly volumetric_solid.
    if base in ('parietal_pleura', 'thecal_sac', 'loose_areolar_scalp') or category in ('pleura', 'fat'):
        return {
            'primitiveType': 'volumetric_solid',
            'vesselKind': 'none',
        }

    if base in ACOUSTIC_SHEET_SPECS and category == 'fascia':
        sp = ACOUSTIC_SHEET_SPECS[base]
        return {
            'primitiveType': 'acoustic_sheet',
            'vesselKind': 'none',
            'sheetThicknessMm': float(sp['thicknessMm']),
            'sheetAnisotropy': float(sp['anisotropy']),
            'continuityId': f"{sp['continuityId']}{side_tag}",
        }

    if base in LAYERED_ORGAN_SPECS:
        sp = LAYERED_ORGAN_SPECS[base]
        parent = sp['parentOrganId']
        if base == 'renal_pyramids':
            parent = 'kidney_l' if is_left else ('kidney' if pod == 'thorax_abd' else 'kidney_r')
        elif is_left and parent not in ('trachea', 'esophagus'):
            parent = f'{parent}_l'
        return {
            'primitiveType': 'layered_organ',
            'vesselKind': 'none',
            'layerRole': sp['layerRole'],
            'parentOrganId': parent,
        }

    if base in ANALYTIC_TUBE_BASES:
        return {
            'primitiveType': 'analytic_tube',
            'vesselKind': vk,
        }

    return {
        'primitiveType': 'volumetric_solid',
        'vesselKind': vk,
    }


def load_ta2_taxonomy(ta2_path: Path | None = None) -> dict[str, dict[str, str]]:
    """Load TA2.csv taxonomy indexed by normalized lowercase English name."""
    p = ta2_path or (CACHE_DIR / 'z_anatomy' / 'TA2.csv')
    idx: dict[str, dict[str, str]] = {}
    if not p.is_file():
        return idx
    with p.open('r', encoding='utf-8-sig', errors='replace') as f:
        header_cols: list[str] | None = None
        for raw_line in f:
            line = raw_line.strip().strip('"').strip()
            if not line:
                continue
            parts = [c.strip().strip('"') for c in line.split(';')]
            if header_cols is None:
                header_cols = [c.lower() for c in parts]
                continue
            if len(parts) < 2:
                continue
            ta2_id = parts[0]
            eng = parts[1]
            lat = parts[2] if len(parts) > 2 else ''
            if not eng:
                continue
            norm = re.sub(r'\s+', ' ', eng.lower().strip())
            if norm not in idx:
                idx[norm] = {'ta2Id': ta2_id, 'english': eng, 'latin': lat, 'parent': ''}
    return idx


def lookup_ta2(obj_name: str, ta2_idx: dict[str, dict[str, str]]) -> dict[str, str] | None:
    if not ta2_idx:
        return None
    clean = re.sub(r'\.(r|l|i|j|t|g|s|o|e|ol|or|el|er)$', '', obj_name.strip(), flags=re.I)
    clean = re.sub(r'[()]', '', clean).strip().lower()
    clean = re.sub(r'\s+', ' ', clean)
    if clean in ta2_idx:
        return ta2_idx[clean]
    clean_no_m = re.sub(r'\s+(muscle|bone)$', '', clean)
    if clean_no_m in ta2_idx:
        return ta2_idx[clean_no_m]
    return None


def _slugify(name: str) -> str:
    s = re.sub(r'\.(r|l)$', '', name.strip(), flags=re.I)
    s = re.sub(r'[^a-z0-9]+', '_', s.lower()).strip('_')
    if len(s) > 42:
        s = s[:42].rstrip('_')
    return s


def _patch_blend_specs_for_pod(pod: str) -> list[dict[str, Any]]:
    if pod in ('neck_bp', 'upper_limb'):
        return []
    import patch_missing_whole_body as pm
    return [sp for sp in pm.PATCH_SPECS.get(pod, []) if sp.get('source') == 'blend']


def build_pod_entries(pod: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], list[str], list[str], dict[str, list[str]]]:
    """Build schema entries for any of the 7 pods preserving canonical sids and un-merging pilot GROUPS."""
    if pod not in CATALOG_BY_POD:
        raise ValueError(f'Unknown pod: {pod}')
    cat_mod = CATALOG_BY_POD[pod]
    unmerge_set = UNMERGE_GROUP_SIDS.get(pod, set())

    singles: list[dict[str, Any]] = []
    seen_sids: set[str] = set()
    for src, sid, name, cat, sub in cat_mod.S:
        if NC_BLOCKED_RE.search(src):
            raise RuntimeError(f'NC-blocked source in {pod} catalog: {src}')
        base = strip_side_suffix(sid)
        lb = LANDMARK_BONE_TARGETS.get(base)
        entry = {
            'src': src,
            'sid': sid,
            'name': name,
            'category': cat,
            'sub': int(sub),
            'is_unmerged_child': False,
            'parent_group_id': None,
            'keep_whole': pod in ('neck_bp', 'upper_limb') and (cat in ('bone', 'cartilage', 'node', 'bursa', 'gland', 'labrum') or base in ('scapula', 'clavicle', 'rib1', 'rib2')),
            'landmark_budget': lb,
        }
        singles.append(entry)
        seen_sids.add(sid)

    groups_keep: list[dict[str, Any]] = []
    unmerged_edges: list[dict[str, Any]] = []
    seen_group_sids: set[str] = set()
    for spec, gsid, gname, gcat, gsub in list(getattr(cat_mod, 'GROUPS', [])):
        if isinstance(spec, (list, tuple)) and not (len(spec) == 2 and spec[0] == 'COLLECTION'):
            for oname in spec:
                if NC_BLOCKED_RE.search(oname):
                    raise RuntimeError(f'NC-blocked source in {pod} GROUPS: {oname}')
            if gsid in unmerge_set:
                is_left = gsid.endswith('_l')
                parent_base = gsid[:-2] if is_left else gsid
                side_sfx = '_l' if is_left else ''
                for oname in dict.fromkeys(spec):
                    slug = _slugify(oname)
                    csid = f'{parent_base}__{slug}{side_sfx}'
                    if csid in seen_sids:
                        csid = f'{csid}_{len(seen_sids)}'
                    seen_sids.add(csid)
                    disp = re.sub(r'\.(r|l)$', '', oname, flags=re.I)
                    if is_left and '(L)' not in disp:
                        disp = f'{disp} (L)'
                    singles.append({
                        'src': oname,
                        'sid': csid,
                        'name': disp,
                        'category': gcat,
                        'sub': 0,
                        'is_unmerged_child': True,
                        'parent_group_id': gsid,
                        'keep_whole': True,
                        'landmark_budget': None,
                    })
                    unmerged_edges.append({
                        'region': pod,
                        'parentId': gsid,
                        'parentName': gname,
                        'childId': csid,
                        'relationship': 'contains_substructure',
                        'zAnatomyObject': oname,
                    })
            else:
                groups_keep.append({
                    'spec': list(spec),
                    'sid': gsid,
                    'name': gname,
                    'category': gcat,
                    'sub': int(gsub),
                })
                seen_group_sids.add(gsid)
        else:
            groups_keep.append({
                'spec': list(spec),
                'sid': gsid,
                'name': gname,
                'category': gcat,
                'sub': int(gsub),
            })
            seen_group_sids.add(gsid)

    # Extra canonical Z-Anatomy curves/structures for neck_bp
    if pod == 'neck_bp':
        for src, sid, name, cat in [
            ('Superior thyroid artery.r', 'sup_thyroid_a', 'Superior thyroid artery', 'artery'),
            ('Superior thyroid artery.l', 'sup_thyroid_a_l', 'Superior thyroid artery (L)', 'artery'),
            ('Lingual artery.r', 'lingual_a', 'Lingual artery', 'artery'),
            ('Lingual artery.l', 'lingual_a_l', 'Lingual artery (L)', 'artery'),
        ]:
            if sid not in seen_sids:
                singles.append({
                    'src': src, 'sid': sid, 'name': name, 'category': cat, 'sub': 0,
                    'is_unmerged_child': False, 'parent_group_id': None, 'keep_whole': False, 'landmark_budget': None,
                })
                seen_sids.add(sid)

    # Include patch_missing_whole_body Z-Anatomy repairs/additions for the 5 migrated pods so they extract losslessly
    for psp in _patch_blend_specs_for_pod(pod):
        psid = psp['sid']
        objs = list(psp['objs'])
        for oname in objs:
            if NC_BLOCKED_RE.search(oname):
                raise RuntimeError(f'NC-blocked source in PATCH_SPECS[{pod}]: {oname}')
        if psp.get('mode') == 'repair':
            # Store clean lossless backup under __patch__{sid} only if already present, else add normally
            if len(objs) == 1:
                if psid not in seen_sids:
                    singles.append({
                        'src': objs[0], 'sid': psid, 'name': psp['name'], 'category': psp['category'], 'sub': 0,
                        'is_unmerged_child': False, 'parent_group_id': None, 'keep_whole': psp.get('bounds') is None,
                        'landmark_budget': LANDMARK_BONE_TARGETS.get(strip_side_suffix(psid)),
                    })
                    seen_sids.add(psid)
            else:
                if psid not in seen_group_sids:
                    groups_keep.append({
                        'spec': objs, 'sid': psid, 'name': psp['name'], 'category': psp['category'], 'sub': 0,
                    })
                    seen_group_sids.add(psid)
        else:
            if psid not in seen_sids and psid not in seen_group_sids:
                if len(objs) == 1:
                    singles.append({
                        'src': objs[0], 'sid': psid, 'name': psp['name'], 'category': psp['category'], 'sub': 0,
                        'is_unmerged_child': False, 'parent_group_id': None, 'keep_whole': psp.get('bounds') is None,
                        'landmark_budget': LANDMARK_BONE_TARGETS.get(strip_side_suffix(psid)),
                    })
                    seen_sids.add(psid)
                else:
                    groups_keep.append({
                        'spec': objs, 'sid': psid, 'name': psp['name'], 'category': psp['category'], 'sub': 0,
                    })
                    seen_group_sids.add(psid)

    # Extra Phase 3 clean-room Z-Anatomy sheets
    for src, sid, name, cat in EXTRA_Z_ENTRIES.get(pod, []):
        if NC_BLOCKED_RE.search(src):
            raise RuntimeError(f'NC-blocked source in EXTRA_Z_ENTRIES[{pod}]: {src}')
        if sid not in seen_sids and sid not in seen_group_sids:
            singles.append({
                'src': src, 'sid': sid, 'name': name, 'category': cat, 'sub': 0,
                'is_unmerged_child': False, 'parent_group_id': None, 'keep_whole': False, 'landmark_budget': None,
            })
            seen_sids.add(sid)

    skin_regions = list(getattr(cat_mod, 'SKIN_REGIONS', []))
    pin_names = list(getattr(cat_mod, 'PIN_NAMES', []))
    attach_prefix = {k: list(v) for k, v in getattr(cat_mod, 'ATTACH_PREFIX', {}).items()}
    return singles, groups_keep, unmerged_edges, skin_regions, pin_names, attach_prefix


def build_pilot_entries(pod: str):
    """Backwards-compatible alias for build_pod_entries."""
    return build_pod_entries(pod)


def default_include_pod_for_object(name: str, obj_type: str, bbox_mm: tuple[list[float], list[float]] | None) -> tuple[str, str]:
    """Default-include / explicit-exclude pod routing across all 7,184 Startup.blend objects."""
    if NC_BLOCKED_RE.search(name):
        return ('EXCLUDED_NC', 'CC-BY-NC / CC-BY-NC-SA compliance block')
    if obj_type in ('FONT', 'LIGHT', 'CAMERA', 'EMPTY'):
        return ('EXCLUDED_HELPER', f'non-geometric Blender {obj_type}')
    if ANN_SUFFIX_RE.search(name):
        return ('EXCLUDED_ANNOTATION', 'annotation/attachment helper suffix')
    if name.endswith('-profile') or 'reference' in name.lower():
        return ('EXCLUDED_HELPER', 'curve bevel profile or reference helper')
    if bbox_mm is None or bbox_mm[0] is None:
        return ('EXCLUDED_EMPTY', 'empty mesh or curve')
    lo, hi = bbox_mm
    cz = 0.5 * (lo[2] + hi[2])
    ax = 0.5 * abs(lo[0] + hi[0])
    if cz >= 1490.0 and ax < 140.0:
        return ('head_face', 'default_include_bbox')
    if 1180.0 <= cz <= 1600.0 and ax <= 255.0:
        return ('neck_bp', 'default_include_bbox')
    if 680.0 <= cz <= 1375.0 and ax > 155.0:
        return ('upper_limb', 'default_include_bbox')
    if 880.0 <= cz <= 1440.0:
        return ('thorax_abd', 'default_include_bbox')
    if 650.0 <= cz < 1060.0:
        return ('hip', 'default_include_bbox')
    if cz < 840.0:
        return ('lower_limb', 'default_include_bbox')
    return ('spine_pain', 'default_include_bbox')
