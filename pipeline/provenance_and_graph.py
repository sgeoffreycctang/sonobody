"""Generate pipeline/provenance.json and public/models/anatomical_graph_v4.json across all 6 regions.

python3 pipeline/provenance_and_graph.py
"""
from __future__ import annotations

import datetime
import json
import os
import sys
from pathlib import Path
from typing import Any

import numpy as np
import trimesh
from scipy.spatial import cKDTree

PIPE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(PIPE_DIR))

from config import (  # noqa: E402
    CACHE_DIR,
    GRAPH_V4_PATH,
    POD_SPECS,
    PROVENANCE_PATH,
    STARTUP_BLEND_SHA256,
    STARTUP_BLEND_SIZE,
    Z_ANATOMY_ATTRIBUTION,
    pod_manifest_path,
    pod_raw_glb_path,
)

NON_BP_CERVICAL = {
    'phrenic_n', 'vagus_n', 'symp_trunk', 'symp_ganglia', 'rec_laryngeal_n',
    'scp_n', 'accessory_n', 'glossophar_n', 'hypoglossal_n',
}

BP_ROOTS = {'bp_c5', 'bp_c6', 'bp_c7', 'bp_c8', 'bp_t1'}
BP_TRUNKS = {'bp_sup_trunk', 'bp_mid_trunk', 'bp_inf_trunk'}
BP_DIVISIONS = {
    'bp_ant_div_sup', 'bp_ant_div_mid', 'bp_ant_div_inf',
    'bp_post_div_sup', 'bp_post_div_mid', 'bp_post_div_inf',
}
BP_CORDS = {'bp_lat_cord', 'bp_post_cord', 'bp_med_cord'}
BP_TERMINALS = {'mcn', 'median_n', 'ulnar_n', 'radial_n', 'axillary_n'}
BP_COLLATERALS = {
    'suprascap_n', 'n_subclavius', 'dorsal_scap_n', 'long_thor_n',
    'lat_pec_n', 'med_pec_n', 'sup_subscap_n', 'inf_subscap_n',
    'thoracodorsal_n', 'mbcn', 'mabcn', 'sup_lat_brach_cut_n',
}
BP_ALL = BP_ROOTS | BP_TRUNKS | BP_DIVISIONS | BP_CORDS | BP_TERMINALS | BP_COLLATERALS

# Directed parent -> child anatomical graph edges across all 6 regions
# Tuple: (region, parent_id, child_id, relationship, plexus_track, expected_connected)
GRAPH_EDGE_SPECS: list[tuple[str, str, str, str, str, bool]] = [
    # ---- neck_bp: Brachial Plexus (C5-T1 -> trunks -> divisions -> cords -> terminal & collateral) ----
    ('neck_bp', 'bp_c5', 'bp_sup_trunk', 'root_to_trunk', 'brachial_plexus', True),
    ('neck_bp', 'bp_c6', 'bp_sup_trunk', 'root_to_trunk', 'brachial_plexus', True),
    ('neck_bp', 'bp_c7', 'bp_mid_trunk', 'root_to_trunk', 'brachial_plexus', True),
    ('neck_bp', 'bp_c8', 'bp_inf_trunk', 'root_to_trunk', 'brachial_plexus', True),
    ('neck_bp', 'bp_t1', 'bp_inf_trunk', 'root_to_trunk', 'brachial_plexus', True),

    ('neck_bp', 'bp_sup_trunk', 'bp_ant_div_sup', 'trunk_to_division', 'brachial_plexus', True),
    ('neck_bp', 'bp_sup_trunk', 'bp_post_div_sup', 'trunk_to_division', 'brachial_plexus', True),
    ('neck_bp', 'bp_sup_trunk', 'suprascap_n', 'trunk_to_branch', 'brachial_plexus', True),
    ('neck_bp', 'bp_sup_trunk', 'n_subclavius', 'trunk_to_branch', 'brachial_plexus', True),

    ('neck_bp', 'bp_mid_trunk', 'bp_ant_div_mid', 'trunk_to_division', 'brachial_plexus', True),
    ('neck_bp', 'bp_mid_trunk', 'bp_post_div_mid', 'trunk_to_division', 'brachial_plexus', True),

    ('neck_bp', 'bp_inf_trunk', 'bp_ant_div_inf', 'trunk_to_division', 'brachial_plexus', True),
    ('neck_bp', 'bp_inf_trunk', 'bp_post_div_inf', 'trunk_to_division', 'brachial_plexus', True),

    ('neck_bp', 'bp_ant_div_sup', 'bp_lat_cord', 'division_to_cord', 'brachial_plexus', True),
    ('neck_bp', 'bp_ant_div_mid', 'bp_lat_cord', 'division_to_cord', 'brachial_plexus', True),
    ('neck_bp', 'bp_ant_div_inf', 'bp_med_cord', 'division_to_cord', 'brachial_plexus', True),

    ('neck_bp', 'bp_post_div_sup', 'bp_post_cord', 'division_to_cord', 'brachial_plexus', True),
    ('neck_bp', 'bp_post_div_mid', 'bp_post_cord', 'division_to_cord', 'brachial_plexus', True),
    ('neck_bp', 'bp_post_div_inf', 'bp_post_cord', 'division_to_cord', 'brachial_plexus', True),

    ('neck_bp', 'bp_lat_cord', 'mcn', 'cord_to_branch', 'brachial_plexus', True),
    ('neck_bp', 'bp_lat_cord', 'median_n', 'cord_to_branch', 'brachial_plexus', True),
    ('neck_bp', 'bp_lat_cord', 'lat_pec_n', 'cord_to_branch', 'brachial_plexus', True),

    ('neck_bp', 'bp_med_cord', 'median_n', 'cord_to_branch', 'brachial_plexus', True),
    ('neck_bp', 'bp_med_cord', 'ulnar_n', 'cord_to_branch', 'brachial_plexus', True),
    ('neck_bp', 'bp_med_cord', 'med_pec_n', 'cord_to_branch', 'brachial_plexus', True),
    ('neck_bp', 'bp_med_cord', 'mbcn', 'cord_to_branch', 'brachial_plexus', True),
    ('neck_bp', 'bp_med_cord', 'mabcn', 'cord_to_branch', 'brachial_plexus', True),

    ('neck_bp', 'bp_post_cord', 'radial_n', 'cord_to_branch', 'brachial_plexus', True),
    ('neck_bp', 'bp_post_cord', 'axillary_n', 'cord_to_branch', 'brachial_plexus', True),
    ('neck_bp', 'bp_post_cord', 'sup_subscap_n', 'cord_to_branch', 'brachial_plexus', True),
    ('neck_bp', 'bp_post_cord', 'inf_subscap_n', 'cord_to_branch', 'brachial_plexus', True),
    ('neck_bp', 'bp_post_cord', 'thoracodorsal_n', 'cord_to_branch', 'brachial_plexus', True),

    ('neck_bp', 'bp_c5', 'dorsal_scap_n', 'root_to_branch', 'brachial_plexus', True),
    ('neck_bp', 'bp_c5', 'long_thor_n', 'root_to_branch', 'brachial_plexus', True),
    ('neck_bp', 'bp_c6', 'long_thor_n', 'root_to_branch', 'brachial_plexus', True),
    ('neck_bp', 'bp_c7', 'long_thor_n', 'root_to_branch', 'brachial_plexus', True),
    ('neck_bp', 'axillary_n', 'sup_lat_brach_cut_n', 'continuation', 'brachial_plexus', True),

    # ---- neck_bp: Distinct Non-BP Autonomic & Vascular ----
    ('neck_bp', 'symp_trunk', 'symp_ganglia', 'continuation', 'non_bp', True),
    ('neck_bp', 'subclavian_a', 'axillary_a', 'continuation', 'vascular', True),
    ('neck_bp', 'axillary_a', 'brachial_a', 'continuation', 'vascular', True),
    ('neck_bp', 'brachial_a', 'prof_brach_a', 'vascular_branch', 'vascular', True),
    ('neck_bp', 'subclavian_a', 'thyrocerv_t', 'vascular_branch', 'vascular', True),
    ('neck_bp', 'thyrocerv_t', 'inf_thyroid_a', 'vascular_branch', 'vascular', True),
    ('neck_bp', 'thyrocerv_t', 'trans_cerv_a', 'vascular_branch', 'vascular', True),
    ('neck_bp', 'thyrocerv_t', 'suprascap_a', 'vascular_branch', 'vascular', True),
    ('neck_bp', 'axillary_a', 'thoracoacrom_a', 'vascular_branch', 'vascular', True),
    ('neck_bp', 'thoracoacrom_a', 'taa_pec', 'vascular_branch', 'vascular', True),
    ('neck_bp', 'axillary_a', 'lat_thor_a', 'vascular_branch', 'vascular', True),
    ('neck_bp', 'axillary_a', 'pcha', 'vascular_branch', 'vascular', True),
    ('neck_bp', 'brachial_a', 'acha', 'vascular_branch', 'vascular', True),
    ('neck_bp', 'cca', 'ica', 'bifurcation', 'vascular', True),
    ('neck_bp', 'cca', 'eca', 'bifurcation', 'vascular', True),
    ('neck_bp', 'brachial_v', 'axillary_v', 'continuation', 'vascular', True),
    ('neck_bp', 'axillary_v', 'subclavian_v', 'continuation', 'vascular', True),
    ('neck_bp', 'subclavian_v', 'brachioceph_v', 'continuation', 'vascular', True),
    ('neck_bp', 'ijv', 'brachioceph_v', 'continuation', 'vascular', True),

    # ---- head_face ----
    ('head_face', 'trigeminal_n', 'ophthalmic_n', 'plexus_branch', 'non_bp', True),
    ('head_face', 'trigeminal_n', 'maxillary_n', 'plexus_branch', 'non_bp', True),
    ('head_face', 'trigeminal_n', 'mandibular_ant_n', 'plexus_branch', 'non_bp', True),
    ('head_face', 'trigeminal_n', 'mandibular_post_n', 'plexus_branch', 'non_bp', True),
    ('head_face', 'mandibular_post_n', 'inf_alveolar_n', 'continuation', 'non_bp', True),
    ('head_face', 'inf_alveolar_n', 'mental_n', 'continuation', 'non_bp', True),
    ('head_face', 'mandibular_post_n', 'lingual_n', 'plexus_branch', 'non_bp', True),
    ('head_face', 'mandibular_ant_n', 'buccal_n', 'plexus_branch', 'non_bp', True),
    ('head_face', 'eca', 'maxillary_a', 'vascular_branch', 'vascular', True),
    ('head_face', 'eca', 'sup_temp_a', 'vascular_branch', 'vascular', True),
    ('head_face', 'eca', 'facial_a', 'vascular_branch', 'vascular', True),
    ('head_face', 'eca', 'occipital_a', 'vascular_branch', 'vascular', True),

    # ---- thorax_abd ----
    ('thorax_abd', 'thoracoacromial_a', 'pectoral_branch_a', 'vascular_branch', 'vascular', True),
    ('thorax_abd', 'int_thoracic_a', 'sup_epigastric_a', 'continuation', 'vascular', True),
    ('thorax_abd', 'symp_trunk', 'symp_ganglia', 'continuation', 'non_bp', True),

    # ---- spine_pain ----
    ('spine_pain', 'symp_trunk', 'symp_ganglia', 'continuation', 'non_bp', True),
    ('spine_pain', 'ant_root_r', 'spinal_drg_r', 'neuraxial_continuation', 'spinal', True),
    ('spine_pain', 'post_root_r', 'spinal_drg_r', 'neuraxial_continuation', 'spinal', True),
    ('spine_pain', 'ant_root_l', 'spinal_drg_l', 'neuraxial_continuation', 'spinal', True),
    ('spine_pain', 'post_root_l', 'spinal_drg_l', 'neuraxial_continuation', 'spinal', True),

    # ---- hip ----
    ('hip', 'fn', 'fn_art_1', 'articular_branch', 'lumbosacral', True),
    ('hip', 'fn', 'fn_art_2', 'articular_branch', 'lumbosacral', True),
    ('hip', 'obn', 'obn_art', 'articular_branch', 'lumbosacral', True),
    ('hip', 'obn', 'obn_ant', 'bifurcation', 'lumbosacral', True),
    ('hip', 'obn', 'obn_post', 'bifurcation', 'lumbosacral', True),
    ('hip', 'nqf', 'nqf_art', 'articular_branch', 'lumbosacral', True),
    ('hip', 'sgn', 'sgn_art', 'articular_branch', 'lumbosacral', True),
    ('hip', 'gfn', 'gfn_fem', 'bifurcation', 'lumbosacral', True),
    ('hip', 'gfn', 'gfn_gen', 'bifurcation', 'lumbosacral', True),
    ('hip', 'eia', 'fa', 'continuation', 'vascular', True),
    ('hip', 'eia', 'dcia', 'vascular_branch', 'vascular', True),
    ('hip', 'fa', 'dfa', 'vascular_branch', 'vascular', True),
    ('hip', 'fa', 'scia', 'vascular_branch', 'vascular', True),
    ('hip', 'dfa', 'lcfa', 'vascular_branch', 'vascular', True),
    ('hip', 'lcfa', 'lcfa_desc', 'vascular_branch', 'vascular', True),
    ('hip', 'dfa', 'mcfa', 'vascular_branch', 'vascular', True),
    ('hip', 'fv', 'eiv', 'continuation', 'vascular', True),
    ('hip', 'dfv', 'fv', 'vascular_branch', 'vascular', True),
    ('hip', 'gsv', 'fv', 'vascular_branch', 'vascular', True),
    ('hip', 'eiv', 'civ', 'continuation', 'vascular', True),

    # ---- lower_limb ----
    ('lower_limb', 'sciatic_n', 'tibial_n', 'bifurcation', 'lumbosacral', True),
    ('lower_limb', 'sciatic_n', 'common_fibular_n', 'bifurcation', 'lumbosacral', True),
    ('lower_limb', 'tibial_n', 'med_sural_cut_n', 'plexus_branch', 'lumbosacral', True),
    ('lower_limb', 'tibial_n', 'med_plantar_n', 'bifurcation', 'lumbosacral', True),
    ('lower_limb', 'tibial_n', 'lat_plantar_n', 'bifurcation', 'lumbosacral', True),
    ('lower_limb', 'common_fibular_n', 'deep_fibular_n', 'bifurcation', 'lumbosacral', True),
    ('lower_limb', 'common_fibular_n', 'sup_fibular_n', 'bifurcation', 'lumbosacral', True),
    ('lower_limb', 'common_fibular_n', 'sural_comm_n', 'plexus_branch', 'lumbosacral', True),
    ('lower_limb', 'med_sural_cut_n', 'sural_n', 'continuation', 'lumbosacral', True),
    ('lower_limb', 'sural_comm_n', 'sural_n', 'continuation', 'lumbosacral', True),
    ('lower_limb', 'femoral_n', 'saphenous_n', 'continuation', 'lumbosacral', True),
    ('lower_limb', 'saphenous_n', 'infrapatellar_n', 'plexus_branch', 'lumbosacral', True),
    ('lower_limb', 'saphenous_n', 'med_crural_cut_n', 'plexus_branch', 'lumbosacral', False),
    ('lower_limb', 'obturator_n', 'ant_obt_n', 'bifurcation', 'lumbosacral', True),
    ('lower_limb', 'obturator_n', 'post_obt_n', 'bifurcation', 'lumbosacral', True),
    ('lower_limb', 'femoral_a', 'popliteal_a', 'continuation', 'vascular', True),
    ('lower_limb', 'popliteal_a', 'ant_tibial_a', 'bifurcation', 'vascular', True),
    ('lower_limb', 'popliteal_a', 'post_tibial_a', 'bifurcation', 'vascular', True),
    ('lower_limb', 'popliteal_a', 'fibular_a', 'vascular_branch', 'vascular', True),
    ('lower_limb', 'ant_tibial_a', 'dorsalis_pedis_a', 'continuation', 'vascular', True),
    ('lower_limb', 'fibular_v', 'post_tibial_v', 'vascular_branch', 'vascular', True),
    ('lower_limb', 'ant_tibial_v', 'popliteal_v', 'continuation', 'vascular', True),
    ('lower_limb', 'popliteal_v', 'femoral_v', 'continuation', 'vascular', True),
]

# Explicit FOV / Cross-Regional boundary exit annotations
FOV_EXIT_SPECS: dict[tuple[str, str], list[dict[str, Any]]] = {
    # neck_bp -> upper limb distal exit (Z_MIN=1.18)
    ('neck_bp', 'median_n'): [{'boundary': 'distal_fov', 'targetRegion': 'upper_limb_distal', 'note': 'Exits neck_bp inferior arm ROI toward cubital fossa/forearm.'}],
    ('neck_bp', 'ulnar_n'): [{'boundary': 'distal_fov', 'targetRegion': 'upper_limb_distal', 'note': 'Exits neck_bp inferior arm ROI along medial arm.'}],
    ('neck_bp', 'radial_n'): [{'boundary': 'distal_fov', 'targetRegion': 'upper_limb_distal', 'note': 'Exits neck_bp inferior arm ROI in spiral groove.'}],
    ('neck_bp', 'mcn'): [{'boundary': 'distal_fov', 'targetRegion': 'upper_limb_distal', 'note': 'Exits neck_bp inferior arm ROI toward lateral forearm (LABCN).'}],
    ('neck_bp', 'mabcn'): [{'boundary': 'distal_fov', 'targetRegion': 'upper_limb_distal', 'note': 'Exits neck_bp inferior arm ROI along basilic vein.'}],
    ('neck_bp', 'mbcn'): [{'boundary': 'distal_fov', 'targetRegion': 'upper_limb_distal', 'note': 'Exits neck_bp inferior arm ROI.'}],
    ('neck_bp', 'brachial_a'): [{'boundary': 'distal_fov', 'targetRegion': 'upper_limb_distal', 'note': 'Exits neck_bp inferior arm ROI.'}],
    ('neck_bp', 'brachial_v'): [{'boundary': 'distal_fov', 'targetRegion': 'upper_limb_distal', 'note': 'Exits neck_bp inferior arm ROI.'}],
    ('neck_bp', 'long_thor_n'): [{'boundary': 'inferior', 'targetRegion': 'thorax_abd', 'note': 'Descends onto serratus anterior into thorax_abd pod.'}],
    ('neck_bp', 'thoracodorsal_n'): [{'boundary': 'inferior', 'targetRegion': 'thorax_abd', 'note': 'Descends to latissimus dorsi in thorax_abd pod.'}],
    ('neck_bp', 'phrenic_n'): [{'boundary': 'inferior', 'targetRegion': 'thorax_abd', 'note': 'Enters superior thoracic aperture anterior to subclavian artery.'}],
    ('neck_bp', 'vagus_n'): [
        {'boundary': 'superior', 'targetRegion': 'head_face', 'note': 'Ascends in carotid sheath toward jugular foramen.'},
        {'boundary': 'inferior', 'targetRegion': 'thorax_abd', 'note': 'Descends into mediastinum/thorax.'},
    ],
    ('neck_bp', 'rec_laryngeal_n'): [{'boundary': 'inferior', 'targetRegion': 'thorax_abd', 'note': 'Loops around right subclavian artery at thoracic inlet.'}],
    ('neck_bp', 'scp_n'): [{'boundary': 'superior', 'targetRegion': 'head_face', 'note': 'Great auricular & lesser occipital branches ascend toward parotid/mastoid.'}],
    ('neck_bp', 'cca'): [{'boundary': 'superior', 'targetRegion': 'head_face', 'note': 'Bifurcates into ICA/ECA ascending into head_face.'}],
    ('neck_bp', 'ijv'): [{'boundary': 'superior', 'targetRegion': 'head_face', 'note': 'Continuous with sigmoid sinus / upper neck in head_face.'}],

    # head_face <-> neck_bp
    ('head_face', 'eca'): [{'boundary': 'inferior', 'targetRegion': 'neck_bp', 'note': 'Originates from CCA bifurcation at upper neck_bp.'}],
    ('head_face', 'ica'): [{'boundary': 'inferior', 'targetRegion': 'neck_bp', 'note': 'Ascends from CCA bifurcation in neck_bp.'}],
    ('head_face', 'ejv'): [{'boundary': 'inferior', 'targetRegion': 'neck_bp', 'note': 'Descends across SCM into neck_bp.'}],
    ('head_face', 'great_auricular_n'): [{'boundary': 'inferior', 'targetRegion': 'neck_bp', 'note': 'Originates from Erb point (SCP) in neck_bp.'}],
    ('head_face', 'lesser_occipital_n'): [{'boundary': 'inferior', 'targetRegion': 'neck_bp', 'note': 'Originates from Erb point (SCP) in neck_bp.'}],

    # thorax_abd <-> neck_bp & spine_pain/hip
    ('thorax_abd', 'long_thoracic_n'): [{'boundary': 'superior', 'targetRegion': 'neck_bp', 'note': 'Originates from C5-C7 roots in neck_bp.'}],
    ('thorax_abd', 'thoracodorsal_n'): [{'boundary': 'superior', 'targetRegion': 'neck_bp', 'note': 'Originates from posterior cord in neck_bp.'}],
    ('thorax_abd', 'parietal_pleura'): [{'boundary': 'superior', 'targetRegion': 'neck_bp', 'note': 'Continuous cranially with cervical apical pleura.'}],
    ('thorax_abd', 'iliohypogastric_n'): [{'boundary': 'inferior', 'targetRegion': 'hip', 'note': 'Courses inferomedially above iliac crest toward hip/groin.'}],
    ('thorax_abd', 'ilioinguinal_n'): [{'boundary': 'inferior', 'targetRegion': 'hip', 'note': 'Courses toward inguinal canal in hip pod.'}],

    # spine_pain <-> hip & lower_limb
    ('spine_pain', 'sciatic_n'): [{'boundary': 'inferior', 'targetRegion': 'hip', 'note': 'Exits greater sciatic notch into hip & lower_limb pods.'}],
    ('spine_pain', 'femoral_n'): [{'boundary': 'inferior', 'targetRegion': 'hip', 'note': 'Descends through psoas into hip pod.'}],
    ('spine_pain', 'lfcn'): [{'boundary': 'inferior', 'targetRegion': 'hip', 'note': 'Courses toward ASIS in hip pod.'}],
    ('spine_pain', 'obturator_n'): [{'boundary': 'inferior', 'targetRegion': 'hip', 'note': 'Courses toward obturator canal in hip pod.'}],

    # hip <-> spine_pain & lower_limb
    ('hip', 'fn'): [{'boundary': 'inferior', 'targetRegion': 'lower_limb', 'note': 'Continues distally as femoral_n / saphenous_n in lower_limb.'}],
    ('hip', 'fa'): [{'boundary': 'inferior', 'targetRegion': 'lower_limb', 'note': 'Continues distally into adductor canal in lower_limb.'}],
    ('hip', 'fv'): [{'boundary': 'inferior', 'targetRegion': 'lower_limb', 'note': 'Continuous distally with femoral_v in lower_limb.'}],
    ('hip', 'sciatic'): [{'boundary': 'inferior', 'targetRegion': 'lower_limb', 'note': 'Continues down posterior thigh into lower_limb.'}],
    ('hip', 'saphenous'): [{'boundary': 'inferior', 'targetRegion': 'lower_limb', 'note': 'Continues through adductor canal into lower_limb.'}],

    # lower_limb <-> hip
    ('lower_limb', 'femoral_n'): [{'boundary': 'superior', 'targetRegion': 'hip', 'note': 'Continuous proximally with fn in hip pod.'}],
    ('lower_limb', 'femoral_a'): [{'boundary': 'superior', 'targetRegion': 'hip', 'note': 'Continuous proximally with fa in hip pod.'}],
    ('lower_limb', 'femoral_v'): [{'boundary': 'superior', 'targetRegion': 'hip', 'note': 'Continuous proximally with fv in hip pod.'}],
    ('lower_limb', 'sciatic_n'): [{'boundary': 'superior', 'targetRegion': 'hip', 'note': 'Continuous proximally with sciatic in hip pod.'}],
    ('lower_limb', 'saphenous_n'): [{'boundary': 'superior', 'targetRegion': 'hip', 'note': 'Continuous proximally with saphenous in hip pod.'}],
}


def classify_system_and_track(region: str, sid: str, cat: str) -> tuple[str, str, bool]:
    if region == 'neck_bp':
        if sid in BP_ROOTS:
            return 'brachial_plexus', 'bp_root', True
        if sid in BP_TRUNKS:
            return 'brachial_plexus', 'bp_trunk', True
        if sid in BP_DIVISIONS:
            return 'brachial_plexus', 'bp_division', True
        if sid in BP_CORDS:
            return 'brachial_plexus', 'bp_cord', True
        if sid in BP_TERMINALS:
            return 'brachial_plexus', 'bp_terminal', True
        if sid in BP_COLLATERALS:
            return 'brachial_plexus', 'bp_collateral', True
        if sid in NON_BP_CERVICAL:
            if sid in ('symp_trunk', 'symp_ganglia'):
                return 'autonomic', 'non_bp_autonomic', False
            if sid in ('vagus_n', 'accessory_n', 'glossophar_n', 'hypoglossal_n'):
                return 'cranial', 'non_bp_cranial', False
            return 'cervical_non_bp', 'non_bp_cervical', False

    if cat == 'artery':
        return 'vascular_arterial', 'vascular', False
    if cat == 'vein':
        return 'vascular_venous', 'vascular', False
    if cat in ('fascia', 'pleura'):
        return 'fascial', 'fascia_plane', False
    if cat == 'skin':
        return 'cutaneous', 'other', False
    if cat in ('lung', 'airway', 'gland', 'node'):
        return 'visceral', 'other', False
    if cat in ('nerve', 'articular_nerve'):
        if region == 'head_face':
            return 'cranial', 'non_bp_cranial', False
        if region == 'spine_pain' and sid in ('cauda_equina', 'ant_root_r', 'post_root_r', 'ant_root_l', 'post_root_l', 'spinal_drg_r', 'spinal_drg_l', 'l2_medial_branch', 'l3_medial_branch', 'l4_medial_branch', 'l5_dorsal_ramus', 's1_s3_lat_branches'):
            return 'spinal_neuraxial', 'spinal', False
        if region in ('hip', 'lower_limb'):
            return 'lumbosacral', 'lumbosacral', False
        if sid in ('symp_trunk', 'symp_ganglia'):
            return 'autonomic', 'non_bp_autonomic', False
        return 'thoracoabdominal_nerve', 'other', False
    return 'musculoskeletal', 'other', False


def load_region_sources(region: str) -> tuple[dict[str, str], set[str], set[str]]:
    raw_json_name = 'zanat_raw.json' if region == 'hip' else f'{region}_raw.json'
    auth_json_name = 'authored.json' if region == 'hip' else f'{region}_authored.json'
    fill_npz_name = 'filled.npz' if region == 'hip' else f'{region}_filled.npz'

    z_obj_by_id: dict[str, str] = {}
    raw_jp = CACHE_DIR / raw_json_name
    if raw_jp.exists():
        rj = json.loads(raw_jp.read_text())
        for s in rj.get('structures', []):
            if s.get('src'):
                z_obj_by_id[s['id']] = s['src']

    authored_ids: set[str] = set()
    auth_jp = CACHE_DIR / auth_json_name
    if auth_jp.exists():
        aj = json.loads(auth_jp.read_text())
        for s in aj.get('structures', []):
            authored_ids.add(s['id'])

    filled_ids: set[str] = set()
    fill_np = CACHE_DIR / fill_npz_name
    if fill_np.exists():
        fz = np.load(fill_np)
        for k in fz.files:
            if k.endswith('__V'):
                filled_ids.add(k[:-3])

    return z_obj_by_id, authored_ids, filled_ids


def classify_provenance(region: str, sid: str, cat: str, z_obj: str | None, authored_ids: set[str], filled_ids: set[str]) -> tuple[str, str]:
    if sid in authored_ids:
        if cat in ('fascia', 'pleura') or sid in ('thecal_sac', 'spinal_dura', 'sacrococcygeal_lig', 'vasoadductor_mem', 'vl_paraneural'):
            return 'procedural_sheet', 'procedural_sheet'
        return 'reconstructed_from_references', 'reconstructed_from_references'
    if sid in filled_ids:
        return 'z_anatomy_compartment_filled', 'z_anatomy_measured'
    if cat == 'fascia':
        return 'z_anatomy_extruded_sheet', 'z_anatomy_measured'
    if z_obj:
        return 'z_anatomy_direct', 'z_anatomy_measured'
    return 'reconstructed_from_references', 'reconstructed_from_references'


def bbox_lower_bound_mm(a: dict, b: dict) -> float:
    amin = np.asarray(a['min'], dtype=np.float64)
    amax = np.asarray(a['max'], dtype=np.float64)
    bmin = np.asarray(b['min'], dtype=np.float64)
    bmax = np.asarray(b['max'], dtype=np.float64)
    gap = np.maximum(0.0, np.maximum(amin - bmax, bmin - amax))
    return float(np.linalg.norm(gap) * 1000.0)


def main() -> None:
    profiles_path = CACHE_DIR / 'neck_bp_profiles.json'
    profiles_map: dict[str, Any] = {}
    if profiles_path.exists():
        profiles_map = json.loads(profiles_path.read_text()).get('profiles', {})

    prov_structures: list[dict[str, Any]] = []
    prov_regions: dict[str, Any] = {}

    graph_regions: dict[str, Any] = {}
    graph_nodes_by_key: dict[str, dict[str, Any]] = {}
    pts_by_key: dict[str, np.ndarray] = {}
    meta_by_key: dict[str, dict[str, Any]] = {}

    for region, spec in POD_SPECS.items():
        man = json.loads(pod_manifest_path(region).read_text())
        raw_glb = pod_raw_glb_path(region)
        sc = trimesh.load(str(raw_glb), force='scene', process=False)

        z_obj_by_id, authored_ids, filled_ids = load_region_sources(region)
        structs = man['structures']
        non_skin_cnt = sum(1 for s in structs if s['id'] != 'skin' and s['category'] != 'skin')
        prov_regions[region] = {
            'stem': spec['stem'],
            'structureCount': len(structs),
            'nonSkinCount': non_skin_cnt,
            'manifest': str(pod_manifest_path(region).relative_to(PIPE_DIR.parent)),
        }
        graph_regions[region] = {
            'regionId': region,
            'stem': spec['stem'],
            'originBlender': spec['origin_blender'],
            'podWorldOffset': spec['pod_world_offset'],
            'structureCount': len(structs),
            'nonSkinCount': non_skin_cnt,
        }

        for s in structs:
            sid = s['id']
            cat = s['category']
            z_obj = z_obj_by_id.get(sid)
            p_cls, val_status = classify_provenance(region, sid, cat, z_obj, authored_ids, filled_ids)

            prov_structures.append({
                'region': region,
                'id': sid,
                'name': s['name'],
                'category': cat,
                'tris': s['tris'],
                'zAnatomyObject': z_obj,
                'provenanceClass': p_cls,
                'validationStatus': val_status,
            })

            sys_id, track, is_bp = classify_system_and_track(region, sid, cat)
            key = f'{region}:{sid}'
            exits_raw = FOV_EXIT_SPECS.get((region, sid), [])
            exits = []
            for ex in exits_raw:
                pt_exit = s['min'] if ex['boundary'] in ('inferior', 'distal_fov') else s['max']
                exits.append({
                    'boundary': ex['boundary'],
                    'targetRegion': ex['targetRegion'],
                    'exitPointLocalM': pt_exit,
                    'note': ex['note'],
                })

            node = {
                'key': key,
                'id': sid,
                'region': region,
                'name': s['name'],
                'category': cat,
                'system': sys_id,
                'plexusTrack': track,
                'isBrachialPlexus': is_bp,
                'parents': [],
                'children': [],
                'validationStatus': val_status,
                'provenanceClass': p_cls,
                'fovExit': len(exits) > 0,
                'crossRegionalExits': exits,
                'boundsLocalM': {
                    'min': s['min'],
                    'max': s['max'],
                    'center': s['center'],
                },
            }
            if region == 'neck_bp' and sid in profiles_map:
                node['calibreProfile'] = profiles_map[sid]

            graph_nodes_by_key[key] = node
            meta_by_key[key] = s

            # Cache sampled surface points for fast exact min surface distance on graph edges
            if sid in sc.geometry and cat != 'skin':
                m = sc.geometry[sid]
                if len(m.faces) >= 4:
                    samp, _ = trimesh.sample.sample_surface(m, min(10000, max(2500, len(m.faces) * 2)), seed=11)
                    pts_by_key[key] = np.vstack([np.asarray(m.vertices, dtype=np.float64), samp])

    # Build graph edges & compute exact minSurfaceDistMm
    graph_edges: list[dict[str, Any]] = []
    tree_cache: dict[str, cKDTree] = {}
    for idx_e, (region, pid, cid, rel, track, exp_conn) in enumerate(GRAPH_EDGE_SPECS):
        pk = f'{region}:{pid}'
        ck = f'{region}:{cid}'
        if pk not in graph_nodes_by_key or ck not in graph_nodes_by_key:
            continue
        pnode = graph_nodes_by_key[pk]
        cnode = graph_nodes_by_key[ck]
        if cid not in pnode['children']:
            pnode['children'].append(cid)
        if pid not in cnode['parents']:
            cnode['parents'].append(pid)

        pa = pts_by_key.get(pk)
        pb = pts_by_key.get(ck)
        if pa is not None and pb is not None:
            if ck not in tree_cache:
                tree_cache[ck] = cKDTree(pb)
            d_min, _ = tree_cache[ck].query(pa)
            sdist_mm = round(float(d_min.min()) * 1000.0, 3)
        else:
            sdist_mm = 0.0
        bbox_mm = round(bbox_lower_bound_mm(meta_by_key[pk], meta_by_key[ck]), 3)
        val_st = cnode['validationStatus'] if cnode['validationStatus'] != 'z_anatomy_measured' else pnode['validationStatus']

        graph_edges.append({
            'id': f'{region}__{pid}__to__{cid}',
            'region': region,
            'parentId': pid,
            'childId': cid,
            'relationship': rel,
            'plexusTrack': track,
            'minSurfaceDistMm': sdist_mm,
            'bboxLowerBoundMm': bbox_mm,
            'expectedConnected': exp_conn,
            'fovExit': False,
            'validationStatus': val_st,
        })

    provenance_doc = {
        'schemaVersion': '4.0.0',
        'generatedAt': datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
        'sourceAsset': {
            'name': 'Startup.blend',
            'attribution': Z_ANATOMY_ATTRIBUTION,
            'license': 'GPLv3 (Z-Anatomy Startup.blend) / CC-BY-SA-4.0 (mesh & derivative anatomical data)',
            'sha256': STARTUP_BLEND_SHA256,
            'sizeBytes': STARTUP_BLEND_SIZE,
        },
        'totalStructures': len(prov_structures),
        'regions': prov_regions,
        'structures': prov_structures,
    }
    PROVENANCE_PATH.write_text(json.dumps(provenance_doc, indent=1))

    graph_doc = {
        'schemaVersion': '4.0.0',
        'generatedAt': provenance_doc['generatedAt'],
        'regions': graph_regions,
        'nodes': list(graph_nodes_by_key.values()),
        'edges': graph_edges,
    }
    GRAPH_V4_PATH.write_text(json.dumps(graph_doc, indent=1))

    bp_edges = [e for e in graph_edges if e['region'] == 'neck_bp' and e['plexusTrack'] == 'brachial_plexus']
    max_bp_gap = max((e['minSurfaceDistMm'] for e in bp_edges), default=0.0)
    print(f'[provenance_and_graph] Wrote {len(prov_structures)} structures -> {PROVENANCE_PATH}')
    print(f'[provenance_and_graph] Wrote {len(graph_doc["nodes"])} nodes, {len(graph_edges)} edges (BP max gap={max_bp_gap:.3f}mm) -> {GRAPH_V4_PATH}')


if __name__ == '__main__':
    main()
