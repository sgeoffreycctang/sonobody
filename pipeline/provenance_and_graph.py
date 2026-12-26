"""Generate pipeline/master_id_map.json, pipeline/provenance.json, public/models/anatomical_graph_v4.json,
and public/models/neurovascular_curves_v5.json across all 6 regional pods.

python3 pipeline/provenance_and_graph.py
"""
from __future__ import annotations

import datetime
import importlib
import json
import re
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
    MASTER_ID_MAP_PATH,
    NEUROVASCULAR_CURVES_PATH,
    POD_SPECS,
    PROVENANCE_PATH,
    REVIEWED_CALIBRE_PATH,
    STARTUP_BLEND_SHA256,
    STARTUP_BLEND_SIZE,
    Z_ANATOMY_ATTRIBUTION,
    master_mm_to_pod_local_m,
    origin_master_mm,
    pod_local_m_to_master_mm,
    pod_manifest_path,
    pod_raw_glb_path,
)

NON_BP_CERVICAL = {
    'phrenic_n', 'vagus_n', 'symp_trunk', 'symp_ganglia', 'symp_nerves',
    'rec_laryngeal_n', 'scp_n', 'accessory_n', 'glossophar_n', 'hypoglossal_n',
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
    'axillary_musc_n', 'inf_lat_brach_cut_n',
}
BP_ALL = BP_ROOTS | BP_TRUNKS | BP_DIVISIONS | BP_CORDS | BP_TERMINALS | BP_COLLATERALS

# Canonical persistent masterId mapping for Z-Anatomy objects shared across pods or needing standard names
CANONICAL_ZOBJ_MASTER_ID: dict[str, str] = {
    'Atlas (C1)': 'c1',
    'Axis (C2)': 'c2',
    'Vertebra C3': 'c3',
    'Vertebra T3': 't3',
    'Vertebra T4': 't4',
    'Vertebra T12': 't12',
    'Vertebra L1': 'l1',
    'Vertebra L2': 'l2',
    'Vertebra L3': 'l3',
    'Vertebra L4': 'l4',
    'Vertebra L5': 'l5',
    'Sacrum': 'sacrum',
    'Coccyx': 'coccyx',
    'Hyoid bone': 'hyoid',
    'Manubrium of sternum': 'sternum_manubrium',
    'Body of sternum': 'sternum_body',
    'Xiphoid process': 'xiphoid',
    'Hip bone.r': 'hip_bone',
    'Hip bone.l': 'hip_bone_l',
    'Femur.r': 'femur',
    'First rib.r': 'rib1',
    'Second rib.r': 'rib2',
    'Third rib.r': 'rib3',
    'Fourth rib.r': 'rib4',
    'Fifth rib.r': 'rib5',
    'Costal cartilage of third rib.r': 'cc_rib3',
    'Intervertebral disc L1-L2': 'disc_l12',
    'Intervertebral disc L2-L3': 'disc_l23',
    'Intervertebral disc L3-L4': 'disc_l34',
    'Intervertebral disc L4-L5': 'disc_l45',
    'Intervertebral disc L5-S1': 'disc_l5s1',
    'Right common carotid artery': 'common_carotid_a',
    'Internal carotid artery.r': 'internal_carotid_a',
    'External carotid artery.r': 'external_carotid_a',
    'Internal jugular vein.r': 'ijv',
    'External jugular vein.r': 'ejv',
    'Right subclavian artery': 'subclavian_a',
    'Right subclavian vein': 'subclavian_v',
    'Axillary artery.r': 'axillary_a',
    'Axillary vein.r': 'axillary_v',
    'Suprascapular artery.r': 'suprascapular_a',
    'Suprascapular nerve.r': 'suprascapular_n',
    'Thoraco-acromial artery.r': 'thoracoacromial_a',
    'Pectoral branches of thoraco-acromial artery.r': 'pectoral_branch_a',
    'Lateral thoracic artery.r': 'lat_thoracic_a',
    'Lateral thoracic vein.r': 'lat_thoracic_v',
    'Internal thoracic artery.r': 'int_thoracic_a',
    'Internal thoracic veins.r': 'int_thoracic_v',
    'Femoral artery.r': 'femoral_a',
    'Femoral vein.r': 'femoral_v',
    'Deep femoral artery.r': 'deep_femoral_a',
    'Great saphenous vein.r': 'gsv',
    'Inferior epigastric artery.r': 'inf_epigastric_a',
    'Inferior epigastric artery.l': 'inf_epigastric_a_l',
    'Inferior epigastric vein.r': 'inf_epigastric_v',
    'Inferior epigastric vein.l': 'inf_epigastric_v_l',
    'Superior gluteal artery.r': 'sup_gluteal_a',
    'Inferior gluteal artery.r': 'inf_gluteal_a',
    'Superior gluteal nerve.r': 'sup_gluteal_n',
    'Lumbar arteries.r': 'lumbar_a',
    'Lumbar veins.r': 'lumbar_v',
    'Right ascending lumbar vein': 'asc_lumbar_v',
    'Femoral nerve.r': 'femoral_n',
    'Anterior cutaneous branches of femoral nerve.r': 'ant_cut_fem_n',
    'Saphenous nerve.r': 'saphenous_n',
    'Sciatic nerve.r': 'sciatic_n',
    'Obturator nerve.r': 'obturator_n',
    'Anterior branch of obturator nerve.r': 'obturator_n_ant',
    'Posterior branch of obturator nerve.r': 'obturator_n_post',
    'Lateral femoral cutaneous nerve.r': 'lfcn',
    'Genitofemoral nerve.r': 'genitofemoral_n',
    'Genitofemoral nerve.l': 'genitofemoral_n_l',
    'Iliohypogastric nerve.r': 'iliohypogastric_n',
    'Iliohypogastric nerve.l': 'iliohypogastric_n_l',
    'Ilio-inguinal nerve.r': 'ilioinguinal_n',
    'Ilio-inguinal nerve.l': 'ilioinguinal_n_l',
    'Pudendal nerve.r': 'pudendal_n',
    'Posterior femoral cutaneous nerve.r': 'pfcn',
    'Anterior root of posterior femoral cutaneous nerve.r': 'pfcn_ant_root',
    'Posterior root of posterior femoral cutaneous nerve.r': 'pfcn_post_root',
    'Nerve to piriformis muscle.r': 'n_piriformis',
    'Nerve to quadratus femoris muscle.r': 'nqf',
    'Vagus nerve (X).r': 'vagus_n',
    'Sympathetic trunk.r': 'symp_trunk',
    'Ganglia of sympathetic trunk.r': 'symp_ganglia',
    'Long thoracic nerve.r': 'long_thoracic_n',
    'Thoracodorsal nerve.r': 'thoracodorsal_n',
    'Lateral pectoral nerve.r': 'lat_pectoral_n',
    'Medial pectoral nerve.r': 'med_pectoral_n',
    'Intercostal nerves.r': 'intercostal_n',
    'Sternocleidomastoid muscle.r': 'scm',
    'Platysma.r': 'platysma',
    'Descending part of trapezius muscle.r': 'trapezius_desc_r',
    'Transverse part of trapezius muscle.r': 'trapezius_trans_r',
    'Ascending part of trapezius muscle.r': 'trapezius_asc_r',
    'Semispinalis colli muscle.r': 'semispinalis_colli',
    'Clavicular head of pectoralis major muscle.r': 'pec_maj_clav',
    'Sternocostal head of pectoralis major muscle.r': 'pec_maj_stern',
    'Pectoralis minor muscle.r': 'pec_minor',
    'Serratus anterior muscle.r': 'serratus_ant',
    'Latissimus dorsi muscle.r': 'lat_dorsi',
    'External intercostal muscles.r': 'ext_intercostal',
    'Internal intercostal muscles.r': 'int_intercostal',
    'External abdominal oblique muscle.r': 'ext_oblique',
    'Internal abdominal oblique muscle.r': 'int_oblique',
    'Transversus abdominis muscle.r': 'transversus_abd',
    'Rectus abdominis muscle.r': 'rectus_abd',
    'Quadratus lumborum muscle.r': 'quadratus_lumborum_r',
    'Quadratus lumborum muscle.l': 'quadratus_lumborum_l',
    'Psoas major.r': 'psoas_major_r',
    'Psoas major.l': 'psoas_major_l',
    'Iliocostalis lumborum muscle.r': 'iliocostalis_lumborum_r',
    'Iliocostalis lumborum muscle.l': 'iliocostalis_lumborum_l',
    'Longissimus thoracis muscle.r': 'longissimus_thoracis_r',
    'Longissimus thoracis muscle.l': 'longissimus_thoracis_l',
    'Gluteus maximus muscle.r': 'gluteus_maximus_r',
    'Gluteus maximus muscle.l': 'gluteus_maximus_l',
    'Gluteus medius muscle.r': 'gluteus_medius_r',
    'Gluteus medius muscle.l': 'gluteus_medius_l',
    'Piriformis muscle.r': 'piriformis_r',
    'Piriformis muscle.l': 'piriformis_l',
    'Long head of biceps brachii.r': 'biceps_brachii_lh',
    'Long head of biceps femoris.r': 'biceps_femoris_lh',
    'Sartorius muscle.r': 'sartorius',
    'Rectus femoris muscle.r': 'rectus_femoris',
    'Vastus lateralis muscle.r': 'vastus_lateralis',
    'Vastus medialis muscle.r': 'vastus_medialis',
    'Vastus intermedius muscle.r': 'vastus_intermedius',
    'Adductor longus.r': 'adductor_longus',
    'Adductor magnus.r': 'adductor_magnus',
    'Gracilis muscle.r': 'gracilis',
    'Semimembranosus muscle.r': 'semimembranosus',
    'Semitendinosus muscle.r': 'semitendinosus',
    'Superficial investing cervical fascia.r': 'inv_cerv_fascia',
    'Pectoral fascia.r': 'pec_fascia',
    'Clavipectoral fascia.r': 'clavipect_fascia',
    'Transversalis fascia': 'transversalis_fascia',
    'Posterior layer of thoracolumbar fascia.r': 'tlf_post_r',
    'Posterior layer of thoracolumbar fascia.l': 'tlf_post_l',
    'Middle layer of thoracolumbar fascia.r': 'tlf_mid_r',
    'Middle layer of thoracolumbar fascia.l': 'tlf_mid_l',
    'Piriformis fascia.r': 'piriformis_fascia_r',
    'Piriformis fascia.l': 'piriformis_fascia_l',
    'Fascia lata.r': 'fascia_lata',
    'Iliotibial tract.r': 'it_tract',
    'Anterior sacro-iliac ligament.r': 'ant_si_lig_r',
    'Posterior sacro-iliac ligament.r': 'post_si_lig_r',
    'Iliolumbar ligament.r': 'iliolumbar_lig_r',
    'Sacrospinous ligament.r': 'sacrospinous_lig_r',
    'Sacrotuberous ligament.r': 'sacrotuberous_lig_r',
    'Superior lobe of right lung': 'lung_sup_r',
    'Middle lobe of right lung': 'lung_mid_r',
    'Occipital artery.r': 'occipital_a',
    'Epicranial aponeurosis.r': 'epicranial_aponeurosis',
    'Articular capsule of temporomandibular joint.r': 'tmj_capsule',
    'Cauda equina': 'cauda_equina',
    'Humerus.r': 'humerus',
    'Humerus.l': 'humerus_l',
    'Deltoid fascia.r': 'deltoid_fascia',
    'Deltoid fascia.l': 'deltoid_fascia_l',
    'Brachial fascia.r': 'brachial_fascia',
    'Brachial fascia.l': 'brachial_fascia_l',
    'Brachial artery.r': 'brachial_a',
    'Brachial artery.l': 'brachial_a_l',
    'Brachial veins.r': 'brachial_v',
    'Brachial veins.l': 'brachial_v_l',
    'Cephalic vein.r': 'cephalic_v',
    'Cephalic vein.l': 'cephalic_v_l',
    'Basilic vein.r': 'basilic_v',
    'Basilic vein.l': 'basilic_v_l',
    'Median nerve.r': 'median_n',
    'Median nerve.l': 'median_n_l',
    'Ulnar nerve.r': 'ulnar_n',
    'Ulnar nerve.l': 'ulnar_n_l',
    'Radial nerve.r': 'radial_n',
    'Radial nerve.l': 'radial_n_l',
    'Musculocutaneous nerve.r': 'mcn',
    'Musculocutaneous nerve.l': 'mcn_l',
    'Medial brachial cutaneous nerve.r': 'mbcn',
    'Medial brachial cutaneous nerve.l': 'mbcn_l',
    'Medial antebrachial cutaneous nerve.r': 'mabcn',
    'Medial antebrachial cutaneous nerve.l': 'mabcn_l',
    'Latissimus dorsi muscle.l': 'lat_dorsi_l',
    'External abdominal oblique muscle.l': 'ext_oblique_l',
    'Internal abdominal oblique muscle.l': 'int_oblique_l',
    'Transversus abdominis muscle.l': 'transversus_abd_l',
    'Sternocleidomastoid muscle.l': 'scm_l',
    'Multifidus lumborum muscle.r': 'multifidus_r',
    'Multifidus lumborum muscle.l': 'multifidus_l',
    'Iliacus muscle.r': 'iliacus',
    'Iliacus muscle.l': 'iliacus_l',
    'Gluteus minimus muscle.r': 'gluteus_minimus_r',
    'Gluteus minimus muscle.l': 'gluteus_minimus_l',
    'Adductor brevis.r': 'add_brevis',
    'Adductor brevis.l': 'add_brevis_l',
    'Pectineus muscle.r': 'pectineus',
    'Pectineus muscle.l': 'pectineus_l',
    'Quadratus femoris muscle.r': 'qf',
    'Quadratus femoris muscle.l': 'qf_l',
    'Medial femoral intermuscular septum.r': 'med_im_septum',
    'Medial femoral intermuscular septum.l': 'med_im_septum_l',
    'Lateral femoral intermuscular septum.r': 'lat_im_septum',
    'Lateral femoral intermuscular septum.l': 'lat_im_septum_l',
}

# Directed parent -> child anatomical graph edges across all 6 regions
GRAPH_EDGE_SPECS: list[tuple[str, str, str, str, str, bool]] = [
    # ---- neck_bp: Brachial Plexus ----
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
    ('neck_bp', 'axillary_n', 'axillary_musc_n', 'plexus_branch', 'brachial_plexus', True),
    ('neck_bp', 'radial_n', 'inf_lat_brach_cut_n', 'plexus_branch', 'brachial_plexus', False),

    # ---- neck_bp: Distinct Non-BP Autonomic & Vascular ----
    ('neck_bp', 'symp_trunk', 'symp_ganglia', 'continuation', 'non_bp', True),
    ('neck_bp', 'symp_trunk', 'symp_nerves', 'plexus_branch', 'non_bp', False),
    ('neck_bp', 'subclavian_a', 'axillary_a', 'continuation', 'vascular', True),
    ('neck_bp', 'axillary_a', 'brachial_a', 'continuation', 'vascular', True),
    ('neck_bp', 'brachial_a', 'prof_brach_a', 'vascular_branch', 'vascular', True),
    ('neck_bp', 'subclavian_a', 'thyrocerv_t', 'vascular_branch', 'vascular', True),
    ('neck_bp', 'thyrocerv_t', 'inf_thyroid_a', 'vascular_branch', 'vascular', True),
    ('neck_bp', 'thyrocerv_t', 'trans_cerv_a', 'vascular_branch', 'vascular', True),
    ('neck_bp', 'trans_cerv_a', 'trans_cerv_deep_a', 'bifurcation', 'vascular', True),
    ('neck_bp', 'trans_cerv_a', 'trans_cerv_sup_a', 'bifurcation', 'vascular', False),
    ('neck_bp', 'thyrocerv_t', 'suprascap_a', 'vascular_branch', 'vascular', True),
    ('neck_bp', 'axillary_a', 'thoracoacrom_a', 'vascular_branch', 'vascular', True),
    ('neck_bp', 'thoracoacrom_a', 'taa_pec', 'vascular_branch', 'vascular', True),
    ('neck_bp', 'axillary_a', 'lat_thor_a', 'vascular_branch', 'vascular', True),
    ('neck_bp', 'axillary_a', 'subscapular_a', 'vascular_branch', 'vascular', True),
    ('neck_bp', 'axillary_a', 'pcha', 'vascular_branch', 'vascular', True),
    ('neck_bp', 'brachial_a', 'acha', 'vascular_branch', 'vascular', True),
    ('neck_bp', 'cca', 'ica', 'bifurcation', 'vascular', True),
    ('neck_bp', 'cca', 'eca', 'bifurcation', 'vascular', True),
    ('neck_bp', 'brachial_v', 'axillary_v', 'continuation', 'vascular', True),
    ('neck_bp', 'subscapular_v', 'axillary_v', 'vascular_branch', 'vascular', True),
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
    ('head_face', 'inf_alveolar_n', 'mylohyoid_n', 'plexus_branch', 'non_bp', True),
    ('head_face', 'mandibular_post_n', 'lingual_n', 'plexus_branch', 'non_bp', True),
    ('head_face', 'mandibular_ant_n', 'buccal_n', 'plexus_branch', 'non_bp', True),
    ('head_face', 'eca', 'maxillary_a', 'vascular_branch', 'vascular', True),
    ('head_face', 'eca', 'sup_temp_a', 'vascular_branch', 'vascular', True),
    ('head_face', 'sup_temp_a', 'trans_facial_a', 'vascular_branch', 'vascular', True),
    ('head_face', 'eca', 'facial_a', 'vascular_branch', 'vascular', True),
    ('head_face', 'facial_a', 'angular_a', 'continuation', 'vascular', True),
    ('head_face', 'facial_a', 'submental_a', 'vascular_branch', 'vascular', True),
    ('head_face', 'eca', 'occipital_a', 'vascular_branch', 'vascular', True),
    ('head_face', 'angular_v', 'facial_v', 'continuation', 'vascular', True),
    ('head_face', 'facial_v', 'common_facial_v', 'continuation', 'vascular', True),
    ('head_face', 'retromandibular_v', 'retromandibular_ant_v', 'bifurcation', 'vascular', True),
    ('head_face', 'retromandibular_v', 'retromandibular_post_v', 'bifurcation', 'vascular', True),
    ('head_face', 'retromandibular_ant_v', 'common_facial_v', 'continuation', 'vascular', True),
    ('head_face', 'retromandibular_post_v', 'ejv', 'continuation', 'vascular', True),

    # ---- thorax_abd ----
    ('thorax_abd', 'thoracoacromial_a', 'pectoral_branch_a', 'vascular_branch', 'vascular', True),
    ('thorax_abd', 'int_thoracic_a', 'sup_epigastric_a', 'continuation', 'vascular', True),
    ('thorax_abd', 'int_thoracic_a', 'musculophrenic_a', 'bifurcation', 'vascular', True),
    ('thorax_abd', 'musculophrenic_v', 'int_thoracic_v', 'continuation', 'vascular', True),
    ('thorax_abd', 'abd_aorta', 'lumbar_a', 'vascular_branch', 'vascular', True),
    ('thorax_abd', 'lumbar_v', 'asc_lumbar_v', 'continuation', 'vascular', True),
    ('thorax_abd', 'symp_trunk', 'symp_ganglia', 'continuation', 'non_bp', True),

    # ---- spine_pain ----
    ('spine_pain', 'symp_trunk', 'symp_ganglia', 'continuation', 'non_bp', True),
    ('spine_pain', 'lumbar_v', 'asc_lumbar_v', 'continuation', 'vascular', True),
    ('spine_pain', 'pfcn_ant_root', 'post_fem_cut_n', 'continuation', 'lumbosacral', True),
    ('spine_pain', 'pfcn_post_root', 'post_fem_cut_n', 'continuation', 'lumbosacral', False),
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
    ('hip', 'pfcn_ant_root', 'pfcn', 'continuation', 'lumbosacral', True),
    ('hip', 'pfcn_post_root', 'pfcn', 'continuation', 'lumbosacral', False),
    ('hip', 'gfn', 'gfn_fem', 'bifurcation', 'lumbosacral', True),
    ('hip', 'gfn', 'gfn_gen', 'bifurcation', 'lumbosacral', True),
    ('hip', 'eia', 'fa', 'continuation', 'vascular', True),
    ('hip', 'eia', 'dcia', 'vascular_branch', 'vascular', True),
    ('hip', 'iia', 'iia_ant', 'bifurcation', 'vascular', True),
    ('hip', 'iia', 'iia_post', 'bifurcation', 'vascular', True),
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
    ('lower_limb', 'genicular_v', 'popliteal_v', 'vascular_branch', 'vascular', True),
    ('lower_limb', 'fibular_v', 'post_tibial_v', 'vascular_branch', 'vascular', True),
    ('lower_limb', 'ant_tibial_v', 'popliteal_v', 'continuation', 'vascular', True),
    ('lower_limb', 'popliteal_v', 'femoral_v', 'continuation', 'vascular', True),

    # ---- upper_limb ----
    ('upper_limb', 'brachial_a', 'radial_a', 'bifurcation', 'vascular', True),
    ('upper_limb', 'brachial_a', 'ulnar_a', 'bifurcation', 'vascular', True),
    ('upper_limb', 'brachial_a', 'prof_brach_a', 'vascular_branch', 'vascular', True),
    ('upper_limb', 'ulnar_a', 'comm_inteross_a', 'vascular_branch', 'vascular', True),
    ('upper_limb', 'radial_n', 'deep_radial_n', 'bifurcation', 'brachial_terminal', True),
    ('upper_limb', 'radial_n', 'sup_radial_n', 'bifurcation', 'brachial_terminal', True),
    ('upper_limb', 'deep_radial_n', 'pin_n', 'continuation', 'brachial_terminal', True),
    ('upper_limb', 'median_n', 'ain_n', 'plexus_branch', 'brachial_terminal', True),
    ('upper_limb', 'median_n', 'palmar_median_n', 'plexus_branch', 'brachial_terminal', False),
    ('upper_limb', 'ulnar_n', 'palmar_ulnar_n', 'plexus_branch', 'brachial_terminal', False),
    ('upper_limb', 'ulnar_n', 'dorsal_ulnar_n', 'plexus_branch', 'brachial_terminal', False),
    ('upper_limb', 'ulnar_n', 'sup_ulnar_n', 'bifurcation', 'brachial_terminal', True),
    ('upper_limb', 'sup_ulnar_n', 'deep_ulnar_n', 'bifurcation', 'brachial_terminal', True),
    ('upper_limb', 'mcn', 'labcn', 'continuation', 'brachial_terminal', True),
]

FOV_EXIT_SPECS: dict[tuple[str, str], list[dict[str, Any]]] = {
    ('neck_bp', 'median_n'): [{'boundary': 'distal_fov', 'targetRegion': 'upper_limb', 'note': 'Continues distally from neck_bp arm into upper_limb cubital fossa/forearm/carpal tunnel.'}],
    ('neck_bp', 'ulnar_n'): [{'boundary': 'distal_fov', 'targetRegion': 'upper_limb', 'note': 'Continues distally from neck_bp medial arm into upper_limb cubital tunnel/forearm/wrist.'}],
    ('neck_bp', 'radial_n'): [{'boundary': 'distal_fov', 'targetRegion': 'upper_limb', 'note': 'Continues distally through spiral groove into upper_limb elbow/forearm.'}],
    ('neck_bp', 'mcn'): [{'boundary': 'distal_fov', 'targetRegion': 'upper_limb', 'note': 'Continues distally into upper_limb lateral forearm (LABCN).'}],
    ('neck_bp', 'mabcn'): [{'boundary': 'distal_fov', 'targetRegion': 'upper_limb', 'note': 'Continues distally along basilic vein in upper_limb.'}],
    ('neck_bp', 'mbcn'): [{'boundary': 'distal_fov', 'targetRegion': 'upper_limb', 'note': 'Continues distally into upper_limb arm.'}],
    ('neck_bp', 'brachial_a'): [{'boundary': 'distal_fov', 'targetRegion': 'upper_limb', 'note': 'Continues distally into upper_limb cubital fossa (radial/ulnar bifurcation).'}],
    ('neck_bp', 'brachial_v'): [{'boundary': 'distal_fov', 'targetRegion': 'upper_limb', 'note': 'Continuous distally with brachial veins in upper_limb.'}],
    ('upper_limb', 'median_n'): [{'boundary': 'superior', 'targetRegion': 'neck_bp', 'note': 'Continuous proximally with median_n from brachial plexus cords in neck_bp.'}],
    ('upper_limb', 'ulnar_n'): [{'boundary': 'superior', 'targetRegion': 'neck_bp', 'note': 'Continuous proximally with ulnar_n from medial cord in neck_bp.'}],
    ('upper_limb', 'radial_n'): [{'boundary': 'superior', 'targetRegion': 'neck_bp', 'note': 'Continuous proximally with radial_n from posterior cord in neck_bp.'}],
    ('upper_limb', 'mcn'): [{'boundary': 'superior', 'targetRegion': 'neck_bp', 'note': 'Continuous proximally with mcn from lateral cord in neck_bp.'}],
    ('upper_limb', 'brachial_a'): [{'boundary': 'superior', 'targetRegion': 'neck_bp', 'note': 'Continuous proximally with axillary/brachial artery in neck_bp.'}],
    ('upper_limb', 'brachial_v'): [{'boundary': 'superior', 'targetRegion': 'neck_bp', 'note': 'Continuous proximally with brachial/axillary vein in neck_bp.'}],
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
    ('head_face', 'eca'): [{'boundary': 'inferior', 'targetRegion': 'neck_bp', 'note': 'Originates from CCA bifurcation at upper neck_bp.'}],
    ('head_face', 'ica'): [{'boundary': 'inferior', 'targetRegion': 'neck_bp', 'note': 'Ascends from CCA bifurcation in neck_bp.'}],
    ('head_face', 'ejv'): [{'boundary': 'inferior', 'targetRegion': 'neck_bp', 'note': 'Descends across SCM into neck_bp.'}],
    ('head_face', 'great_auricular_n'): [{'boundary': 'inferior', 'targetRegion': 'neck_bp', 'note': 'Originates from Erb point (SCP) in neck_bp.'}],
    ('head_face', 'lesser_occipital_n'): [{'boundary': 'inferior', 'targetRegion': 'neck_bp', 'note': 'Originates from Erb point (SCP) in neck_bp.'}],
    ('head_face', 'trapezius_desc'): [{'boundary': 'inferior', 'targetRegion': 'neck_bp', 'note': 'Continuous inferiorly with neck_bp trapezius_desc at Z=1.42m.'}],
    ('thorax_abd', 'long_thoracic_n'): [{'boundary': 'superior', 'targetRegion': 'neck_bp', 'note': 'Originates from C5-C7 roots in neck_bp.'}],
    ('thorax_abd', 'thoracodorsal_n'): [{'boundary': 'superior', 'targetRegion': 'neck_bp', 'note': 'Originates from posterior cord in neck_bp.'}],
    ('thorax_abd', 'parietal_pleura'): [{'boundary': 'superior', 'targetRegion': 'neck_bp', 'note': 'Continuous cranially with cervical apical pleura.'}],
    ('thorax_abd', 'iliohypogastric_n'): [{'boundary': 'inferior', 'targetRegion': 'hip', 'note': 'Courses inferomedially above iliac crest toward hip/groin.'}],
    ('thorax_abd', 'ilioinguinal_n'): [{'boundary': 'inferior', 'targetRegion': 'hip', 'note': 'Courses toward inguinal canal in hip pod.'}],
    ('spine_pain', 'sciatic_n'): [{'boundary': 'inferior', 'targetRegion': 'hip', 'note': 'Exits greater sciatic notch into hip & lower_limb pods.'}],
    ('spine_pain', 'femoral_n'): [{'boundary': 'inferior', 'targetRegion': 'hip', 'note': 'Descends through psoas into hip pod.'}],
    ('spine_pain', 'lfcn'): [{'boundary': 'inferior', 'targetRegion': 'hip', 'note': 'Courses toward ASIS in hip pod.'}],
    ('spine_pain', 'obturator_n'): [{'boundary': 'inferior', 'targetRegion': 'hip', 'note': 'Courses toward obturator canal in hip pod.'}],
    ('hip', 'fn'): [{'boundary': 'inferior', 'targetRegion': 'lower_limb', 'note': 'Continues distally as femoral_n / saphenous_n in lower_limb.'}],
    ('hip', 'fa'): [{'boundary': 'inferior', 'targetRegion': 'lower_limb', 'note': 'Continues distally into adductor canal in lower_limb.'}],
    ('hip', 'fv'): [{'boundary': 'inferior', 'targetRegion': 'lower_limb', 'note': 'Continuous distally with femoral_v in lower_limb.'}],
    ('hip', 'sciatic'): [{'boundary': 'inferior', 'targetRegion': 'lower_limb', 'note': 'Continues down posterior thigh into lower_limb.'}],
    ('hip', 'saphenous'): [{'boundary': 'inferior', 'targetRegion': 'lower_limb', 'note': 'Continues through adductor canal into lower_limb.'}],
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
            if sid in ('symp_trunk', 'symp_ganglia', 'symp_nerves'):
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
        if region == 'upper_limb':
            return 'brachial_plexus_distal', 'brachial_terminal', False
        if region == 'head_face':
            return 'cranial', 'non_bp_cranial', False
        if region == 'spine_pain' and sid in (
            'cauda_equina', 'ant_root_r', 'post_root_r', 'ant_root_l', 'post_root_l',
            'spinal_drg_r', 'spinal_drg_l',
            'c3_medial_branch', 'c4_medial_branch', 'c5_medial_branch', 'c6_medial_branch', 'c7_medial_branch',
            'l1_medial_branch', 'l2_medial_branch', 'l3_medial_branch', 'l4_medial_branch', 'l5_dorsal_ramus',
            's1_lat_branch', 's2_lat_branch', 's3_lat_branch',
        ):
            return 'spinal_neuraxial', 'spinal', False
        if region in ('hip', 'lower_limb'):
            return 'lumbosacral', 'lumbosacral', False
        if sid in ('symp_trunk', 'symp_ganglia', 'symp_nerves'):
            return 'autonomic', 'non_bp_autonomic', False
        return 'thoracoabdominal_nerve', 'other', False
    return 'musculoskeletal', 'other', False


_PRIOR_PROV_CACHE: dict[tuple[str, str], dict[str, Any]] | None = None


def _load_prior_provenance() -> dict[tuple[str, str], dict[str, Any]]:
    global _PRIOR_PROV_CACHE
    if _PRIOR_PROV_CACHE is None:
        _PRIOR_PROV_CACHE = {}
        if PROVENANCE_PATH.exists():
            doc = json.loads(PROVENANCE_PATH.read_text())
            for s in doc.get('structures', []):
                _PRIOR_PROV_CACHE[(s['region'], s['id'])] = s
    return _PRIOR_PROV_CACHE


def load_region_sources(region: str) -> tuple[dict[str, str], dict[str, list[str]], set[str], set[str]]:
    lossless_jp = CACHE_DIR / f'{region}_lossless.json'
    if lossless_jp.exists():
        lj = json.loads(lossless_jp.read_text())
        z_obj_by_id = {s['id']: s['src'] for s in lj.get('structures', []) if s.get('src') and not str(s['src']).startswith(('GROUP:', 'regions'))}
        src_objs_by_id = {s['id']: list(s.get('src_objects', [])) for s in lj.get('structures', [])}
        # Unified lossless pipeline uses zero muscle dilation (filled_ids is empty).
        return z_obj_by_id, src_objs_by_id, set(), set()

    raw_json_name = 'zanat_raw.json' if region == 'hip' else f'{region}_raw.json'
    auth_json_name = 'authored.json' if region == 'hip' else f'{region}_authored.json'
    fill_npz_name = 'filled.npz' if region == 'hip' else f'{region}_filled.npz'

    z_obj_by_id = {}
    src_objs_by_id = {}
    raw_jp = CACHE_DIR / raw_json_name
    if raw_jp.exists():
        rj = json.loads(raw_jp.read_text())
        for s in rj.get('structures', []):
            if s.get('src'):
                z_obj_by_id[s['id']] = s['src']
            if s.get('src_objects'):
                src_objs_by_id[s['id']] = list(s['src_objects'])
    else:
        # Fresh-VM fallback for unchanged legacy pods whose *_raw.json is not cached
        prior = _load_prior_provenance()
        for (r, sid), entry in prior.items():
            if r != region:
                continue
            if entry.get('zAnatomyObject'):
                z_obj_by_id[sid] = entry['zAnatomyObject']
            if entry.get('srcObjects'):
                src_objs_by_id[sid] = list(entry['srcObjects'])

    authored_ids: set[str] = set()
    auth_jp = CACHE_DIR / auth_json_name
    if auth_jp.exists():
        aj = json.loads(auth_jp.read_text())
        for s in aj.get('structures', []):
            authored_ids.add(s['id'])

    # Explicit overrides for cross-pod authored assets vs clean-room procedural assets
    if region == 'thorax_abd':
        z_obj_by_id['trapezius_desc'] = 'Descending part of trapezius muscle.r'
    if region in ('thorax_abd', 'spine_pain'):
        for k_id in ('kidney', 'kidney_r', 'kidney_l', 'renal_sinus', 'renal_sinus_r', 'renal_sinus_l', 'renal_pelvis', 'renal_pelvis_r', 'renal_pelvis_l', 'renal_pyramids', 'renal_pyramids_r', 'renal_pyramids_l'):
            z_obj_by_id.pop(k_id, None)  # VH-Female-referenced procedural clean-room kidneys
            src_objs_by_id.pop(k_id, None)

    filled_ids: set[str] = set()
    fill_np = CACHE_DIR / fill_npz_name
    if fill_np.exists():
        fz = np.load(fill_np)
        for k in fz.files:
            if k.endswith('__V'):
                filled_ids.add(k[:-3])

    return z_obj_by_id, src_objs_by_id, authored_ids, filled_ids


CLEANROOM_RENAL_IDS = {
    'kidney', 'kidney_r', 'kidney_l',
    'renal_sinus', 'renal_sinus_r', 'renal_sinus_l',
    'renal_pelvis', 'renal_pelvis_r', 'renal_pelvis_l',
    'renal_pyramids', 'renal_pyramids_r', 'renal_pyramids_l',
}

PRECISION_ZOBJ_OVERRIDES: dict[tuple[str, str], str] = {
    ('neck_bp', 'anterior_jugular_v'): 'Anterior jugular vein.r',
    ('neck_bp', 'anterior_jugular_v_l'): 'Anterior jugular vein.l',
    ('neck_bp', 'scm_sternal'): 'Sternocleidomastoid muscle.r',
    ('neck_bp', 'scm_sternal_l'): 'Sternocleidomastoid muscle.l',
    ('neck_bp', 'scm_clavicular'): 'Sternocleidomastoid muscle.r',
    ('neck_bp', 'scm_clavicular_l'): 'Sternocleidomastoid muscle.l',
    ('head_face', 'ica_intracranial'): 'Internal carotid artery.r',
    ('head_face', 'ica_intracranial_l'): 'Internal carotid artery.l',
    ('head_face', 'mca_r'): 'Middle cerebral artery (M1-segment).r',
    ('head_face', 'mca_l'): 'Middle cerebral artery (M1-segment).l',
    ('head_face', 'aca_r'): 'Anterior cerebral artery.r',
    ('head_face', 'aca_l'): 'Anterior cerebral artery.l',
    ('head_face', 'pca_r'): 'Posterior cerebral artery.r',
    ('head_face', 'pca_l'): 'Posterior cerebral artery.l',
    ('head_face', 'basilar_a'): 'Basilar artery',
    ('head_face', 'pcoma_r'): 'Posterior communicating artery.r',
    ('head_face', 'pcoma_l'): 'Posterior communicating artery.l',
    ('head_face', 'acoma'): 'Anterior communicating artery',
    ('head_face', 'eye_anterior_segment_r'): 'Anterior segment of eyeball.r',
    ('head_face', 'eye_anterior_segment_l'): 'Anterior segment of eyeball.l',
    ('head_face', 'eye_posterior_segment_r'): 'Posterior segment of eyeball.r',
    ('head_face', 'eye_posterior_segment_l'): 'Posterior segment of eyeball.l',
    ('head_face', 'ciliary_body_r'): 'Ciliary body-curve.r',
    ('head_face', 'ciliary_body_l'): 'Ciliary body-curve.l',
    ('upper_limb', 'sbrn'): 'Superficial branch of radial nerve.r',
    ('upper_limb', 'sbrn_l'): 'Superficial branch of radial nerve.l',
}


def classify_provenance(region: str, sid: str, cat: str, z_obj: str | None, authored_ids: set[str], filled_ids: set[str]) -> tuple[str, str]:
    if region in ('thorax_abd', 'spine_pain') and sid in CLEANROOM_RENAL_IDS:
        return 'original_authored_vh_reference', 'reconstructed_from_references'
    if sid in authored_ids:
        if cat in ('fascia', 'pleura', 'meninges') or sid in ('thecal_sac', 'spinal_dura', 'sacrococcygeal_lig', 'vasoadductor_mem', 'vl_paraneural'):
            return 'procedural_sheet', 'procedural_sheet'
        return 'reconstructed_from_references', 'reconstructed_from_references'
    if sid in filled_ids:
        return 'z_anatomy_compartment_filled', 'z_anatomy_measured'
    if cat == 'fascia':
        return 'z_anatomy_extruded_sheet', 'z_anatomy_measured'
    if z_obj:
        return 'z_anatomy_direct', 'z_anatomy_measured'
    return 'reconstructed_from_references', 'reconstructed_from_references'


def infer_side(z_obj: str | None, sid: str) -> str:
    if z_obj:
        zl = z_obj.lower()
        if zl.endswith('.r') or 'right ' in zl:
            return 'r'
        if zl.endswith('.l') or 'left ' in zl:
            return 'l'
        return 'mid'
    if sid.endswith('_l'):
        return 'l'
    if sid.endswith('_r'):
        return 'r'
    return 'r'


def canonical_master_id(region: str, sid: str, z_obj: str | None) -> str:
    if sid == 'skin':
        return f'skin_{region}'
    if region in ('thorax_abd', 'spine_pain') and sid in ('kidney', 'kidney_r'):
        return 'kidney_vh_r'
    if region in ('thorax_abd', 'spine_pain') and sid == 'kidney_l':
        return 'kidney_vh_l'
    if sid in ('ica_intracranial', 'ica_intracranial_l', 'scm_sternal', 'scm_sternal_l', 'scm_clavicular', 'scm_clavicular_l'):
        return sid
    if sid == 'parietal_pleura':
        return 'parietal_pleura_r'
    if sid == 'parietal_pleura_l':
        return 'parietal_pleura_l'
    if z_obj and z_obj in CANONICAL_ZOBJ_MASTER_ID:
        return CANONICAL_ZOBJ_MASTER_ID[z_obj]
    return sid


def bbox_lower_bound_mm(a: dict, b: dict) -> float:
    amin = np.asarray(a['min'], dtype=np.float64)
    amax = np.asarray(a['max'], dtype=np.float64)
    bmin = np.asarray(b['min'], dtype=np.float64)
    bmax = np.asarray(b['max'], dtype=np.float64)
    gap = np.maximum(0.0, np.maximum(amin - bmax, bmin - amax))
    return float(np.linalg.norm(gap) * 1000.0)


# ------------------------------------------------------------------ Curve evaluation & ROI clipping for v5
def _eval_bezier_spline(sp: dict, radii_mm: list[float], step_mm: float = 6.0) -> tuple[np.ndarray, np.ndarray]:
    pts_in = sp['points']
    n = len(pts_in)
    if n == 0:
        return np.zeros((0, 3), dtype=np.float64), np.zeros(0, dtype=np.float64)
    if n == 1:
        return np.array([pts_in[0]['co_mm']], dtype=np.float64), np.array([radii_mm[0]], dtype=np.float64)

    out_pts: list[np.ndarray] = []
    out_rads: list[float] = []
    for i in range(n - 1):
        p0 = np.asarray(pts_in[i]['co_mm'], dtype=np.float64)
        h0 = np.asarray(pts_in[i]['handle_right_mm'], dtype=np.float64)
        h1 = np.asarray(pts_in[i + 1]['handle_left_mm'], dtype=np.float64)
        p1 = np.asarray(pts_in[i + 1]['co_mm'], dtype=np.float64)
        r0 = float(radii_mm[i])
        r1 = float(radii_mm[i + 1])
        chord = float(np.linalg.norm(p1 - p0))
        sub = max(2, min(28, int(np.ceil(chord / step_mm))))
        ts = np.linspace(0.0, 1.0, sub, endpoint=(i == n - 2))
        for t in ts:
            omt = 1.0 - t
            pt = (omt ** 3) * p0 + 3.0 * (omt ** 2) * t * h0 + 3.0 * omt * (t ** 2) * h1 + (t ** 3) * p1
            out_pts.append(pt)
            out_rads.append(r0 + (r1 - r0) * float(t))
    return np.asarray(out_pts, dtype=np.float64), np.asarray(out_rads, dtype=np.float64)


def _clip_polyline_halfspace(
    pts: np.ndarray, rads: np.ndarray, axis: int, bound_val: float, keep_ge: bool
) -> list[tuple[np.ndarray, np.ndarray]]:
    """Exact Sutherland-Hodgman style polyline clipping against x_axis >= bound_val (or <=)."""
    if len(pts) < 2:
        if len(pts) == 1:
            ok = pts[0, axis] >= bound_val - 1e-6 if keep_ge else pts[0, axis] <= bound_val + 1e-6
            return [(pts, rads)] if ok else []
        return []

    def is_in(val: float) -> bool:
        return (val >= bound_val) if keep_ge else (val <= bound_val)

    pieces: list[tuple[list[np.ndarray], list[float]]] = []
    cur_p: list[np.ndarray] = []
    cur_r: list[float] = []

    for i in range(len(pts)):
        p = pts[i]
        r = float(rads[i])
        inside = is_in(float(p[axis]))
        if i == 0:
            if inside:
                cur_p.append(p)
                cur_r.append(r)
            continue

        p_prev = pts[i - 1]
        r_prev = float(rads[i - 1])
        prev_in = is_in(float(p_prev[axis]))
        if prev_in and inside:
            cur_p.append(p)
            cur_r.append(r)
        elif prev_in and not inside:
            denom = float(p[axis] - p_prev[axis])
            t = (bound_val - float(p_prev[axis])) / denom if abs(denom) > 1e-12 else 0.0
            t = float(np.clip(t, 0.0, 1.0))
            p_cut = p_prev + t * (p - p_prev)
            p_cut[axis] = bound_val
            r_cut = r_prev + t * (r - r_prev)
            cur_p.append(p_cut)
            cur_r.append(r_cut)
            if len(cur_p) >= 2:
                pieces.append((cur_p, cur_r))
            cur_p, cur_r = [], []
        elif not prev_in and inside:
            denom = float(p[axis] - p_prev[axis])
            t = (bound_val - float(p_prev[axis])) / denom if abs(denom) > 1e-12 else 0.0
            t = float(np.clip(t, 0.0, 1.0))
            p_cut = p_prev + t * (p - p_prev)
            p_cut[axis] = bound_val
            r_cut = r_prev + t * (r - r_prev)
            cur_p = [p_cut, p]
            cur_r = [r_cut, r]

    if len(cur_p) >= 2:
        pieces.append((cur_p, cur_r))
    return [(np.asarray(ps, dtype=np.float64), np.asarray(rs, dtype=np.float64)) for ps, rs in pieces]


def _pod_roi_bounds_mm(pod: str) -> dict[str, float | None]:
    mod_name = 'catalog' if pod == 'hip' else f'catalog_{pod}'
    cm = importlib.import_module(mod_name)
    return {
        'x_min': float(cm.X_MIN) * 1000.0 if getattr(cm, 'X_MIN', None) is not None else None,
        'x_max': float(cm.X_MAX) * 1000.0 if getattr(cm, 'X_MAX', None) is not None else None,
        'y_min': float(cm.Y_MIN) * 1000.0 if getattr(cm, 'Y_MIN', None) is not None else None,
        'y_max': float(cm.Y_MAX) * 1000.0 if getattr(cm, 'Y_MAX', None) is not None else None,
        'z_min': float(cm.Z_MIN) * 1000.0 if getattr(cm, 'Z_MIN', None) is not None else None,
        'z_max': float(cm.Z_MAX) * 1000.0 if getattr(cm, 'Z_MAX', None) is not None else None,
    }


def _clip_polyline_to_roi(pts: np.ndarray, rads: np.ndarray, roi_mm: dict[str, float | None]) -> list[tuple[np.ndarray, np.ndarray]]:
    segs = [(pts, rads)]
    checks = [
        (0, roi_mm['x_min'], True),
        (0, roi_mm['x_max'], False),
        (1, roi_mm['y_min'], True),
        (1, roi_mm['y_max'], False),
        (2, roi_mm['z_min'], True),
        (2, roi_mm['z_max'], False),
    ]
    for axis, bval, keep_ge in checks:
        if bval is None:
            continue
        nxt: list[tuple[np.ndarray, np.ndarray]] = []
        for p_seg, r_seg in segs:
            nxt.extend(_clip_polyline_halfspace(p_seg, r_seg, axis, bval, keep_ge))
        segs = nxt
        if not segs:
            break
    return [(p, r) for p, r in segs if len(p) >= 2]


def _apply_saphenous_adductor_shift(pts_mm: np.ndarray, fa_raw_v_m: np.ndarray | None) -> np.ndarray:
    """Replicate exact deterministic saphenous adductor-canal xy shift from author.py / author_lower_limb.py."""
    if fa_raw_v_m is None or len(fa_raw_v_m) == 0:
        return pts_mm
    from scipy.ndimage import gaussian_filter
    pts_m = pts_mm * 0.001
    z_bins = np.linspace(0.51, 0.81, 31)
    deltas = np.zeros((len(z_bins), 2), dtype=np.float64)
    for i_zb, zb in enumerate(z_bins):
        sn_z = pts_m[np.abs(pts_m[:, 2] - zb) < 0.015]
        fa_z = fa_raw_v_m[np.abs(fa_raw_v_m[:, 2] - zb) < 0.016]
        if len(sn_z) >= 1 and len(fa_z) >= 3:
            w_lo = np.clip((zb - 0.53) / 0.04, 0.0, 1.0)
            w_hi = np.clip((0.79 - zb) / 0.04, 0.0, 1.0)
            w = 0.5 * (1.0 - np.cos(np.pi * min(w_lo, w_hi))) if min(w_lo, w_hi) < 1.0 else 1.0
            target_xy = fa_z[:, :2].mean(0) + np.array([-0.0060, -0.0062])
            deltas[i_zb] = w * (target_xy - sn_z[:, :2].mean(0))
    deltas[:, 0] = gaussian_filter(deltas[:, 0], sigma=1.1)
    deltas[:, 1] = gaussian_filter(deltas[:, 1], sigma=1.1)
    out = pts_m.copy()
    for vi in range(len(out)):
        zv = out[vi, 2]
        if 0.51 <= zv <= 0.81:
            out[vi, 0] += float(np.interp(zv, z_bins, deltas[:, 0]))
            out[vi, 1] += float(np.interp(zv, z_bins, deltas[:, 1]))
    return out * 1000.0


def build_neurovascular_curves_v5(
    master_by_pod_sid: dict[str, dict[str, str]],
    z_obj_by_pod: dict[str, dict[str, str | None]],
) -> dict[str, Any]:
    src_curves_path = CACHE_DIR / 'source_curves_mm.json'
    src_curves = json.loads(src_curves_path.read_text()).get('curves', {}) if src_curves_path.exists() else {}
    rev_profiles = json.loads(REVIEWED_CALIBRE_PATH.read_text()).get('profiles', {}) if REVIEWED_CALIBRE_PATH.exists() else {}

    # Load FA raw vertices for saphenous shift matching if available
    ll_raw_path = CACHE_DIR / 'lower_limb_raw.npz'
    fa_raw_v = np.load(ll_raw_path)['femoral_a__V'].astype(np.float64) if ll_raw_path.exists() else None
    hip_auth_path = CACHE_DIR / 'authored.npz'
    fn_hip_v = np.load(hip_auth_path)['fn__V'].astype(np.float64) if hip_auth_path.exists() else None

    pods_out: dict[str, Any] = {}
    for pod in POD_SPECS:
        man = json.loads(pod_manifest_path(pod).read_text())
        roi_mm = _pod_roi_bounds_mm(pod)
        ac_path = CACHE_DIR / f'{pod}_authored_curves.json'
        auth_curves = json.loads(ac_path.read_text()).get('curves', {}) if ac_path.exists() else {}
        ec_path = CACHE_DIR / f'{pod}_elliptical_curves.json'
        ell_curves = json.loads(ec_path.read_text()).get('curves', {}) if ec_path.exists() else {}

        structs_out: list[dict[str, Any]] = []
        for s in man['structures']:
            sid = s['id']
            raw_cat = s['category']
            if raw_cat not in ('nerve', 'articular_nerve', 'artery', 'vein', 'fascia'):
                continue
            if raw_cat == 'fascia':
                if sid not in auth_curves and sid not in ell_curves and z_obj_by_pod[pod].get(sid) not in src_curves:
                    continue
            out_cat = 'nerve' if raw_cat == 'articular_nerve' else raw_cat
            z_obj = z_obj_by_pod[pod].get(sid)
            mid = master_by_pod_sid[pod][sid]
            prim_type = s.get('primitiveType')
            v_kind = s.get('vesselKind')

            # Preferred path: exact pre-clipped elliptical curves from emit_primitives.py (0.000 mm seam gap!)
            if sid in ell_curves:
                ec = ell_curves[sid]
                spline_objs = []
                all_rads: list[float] = []
                for sp_i, sp in enumerate(ec['splines']):
                    if 'pointsMasterMm' in sp:
                        pts_mm = np.asarray(sp['pointsMasterMm'], dtype=np.float64)
                        pts_local = [master_mm_to_pod_local_m(pt, pod) for pt in pts_mm]
                    elif 'pointsThreeM' in sp:
                        pts_local = [[float(v) for v in pt] for pt in sp['pointsThreeM']]
                        pts_mm = np.asarray([pod_local_m_to_master_mm(pt, pod) for pt in pts_local], dtype=np.float64)
                    else:
                        continue
                    raw_r_maj = sp.get('rMajorMm', sp.get('radiiMm'))
                    raw_r_min = sp.get('rMinorMm', sp.get('radiiMm', raw_r_maj))
                    r_maj = [round(float(x), 4) for x in raw_r_maj]
                    r_min = [round(float(x), 4) for x in raw_r_min]
                    roll = [round(float(x), 4) for x in sp.get('rollRad', [0.0] * len(pts_mm))]
                    if 'radiiMm' in sp:
                        rads_list = [round(float(x), 4) for x in sp['radiiMm']]
                    else:
                        rads_list = [round(0.5 * (a + b), 4) for a, b in zip(r_maj, r_min)]
                    all_rads.extend(rads_list)
                    spline_objs.append({
                        'splineIndex': sp_i,
                        'pointsLocalM': [[round(v, 6) for v in lp] for lp in pts_local],
                        'radiiMm': rads_list,
                        'rMajorMm': r_maj,
                        'rMinorMm': r_min,
                        'rollRad': roll,
                        'pointsMasterMm': [[round(float(v), 4) for v in pt] for pt in pts_mm],
                    })
                if spline_objs:
                    entry_c: dict[str, Any] = {
                        'id': sid,
                        'masterId': mid,
                        'name': s['name'],
                        'category': out_cat,
                        'splines': spline_objs,
                        'minRadiusMm': round(float(min(all_rads)), 4),
                        'maxRadiusMm': round(float(max(all_rads)), 4),
                        'reviewedCalibreSource': ec.get('reviewedCalibreSource', 'reviewed_clinical_profile'),
                    }
                    if prim_type or ec.get('primitiveType'):
                        entry_c['primitiveType'] = prim_type or ec.get('primitiveType')
                    if v_kind or ec.get('vesselKind'):
                        entry_c['vesselKind'] = v_kind or ec.get('vesselKind')
                    structs_out.append(entry_c)
                    continue

            splines_eval: list[tuple[np.ndarray, np.ndarray]] = []
            cal_source = 'source_curve_preserved'

            if z_obj and z_obj in src_curves and sid not in auth_curves:
                cv = src_curves[z_obj]
                rev = rev_profiles.get(z_obj) or (rev_profiles.get('Sympathetic trunk.r') if z_obj == 'Sympathetic trunk.l' else None)
                if rev and len(rev.get('splines', [])) == len(cv['splines']):
                    cal_source = 'reviewed_clinical_profile'
                    r_lists = [sp_r['radiiMm'] for sp_r in rev['splines']]
                else:
                    cal_source = 'source_curve_preserved'
                    r_lists = [[float(p['raw_r_mm']) for p in sp['points']] for sp in cv['splines']]

                raw_evals = [_eval_bezier_spline(sp, rads) for sp, rads in zip(cv['splines'], r_lists)]
                if sid in ('saphenous', 'saphenous_n'):
                    all_pts = [p for p, _ in raw_evals if len(p)]
                    if all_pts:
                        shifted = _apply_saphenous_adductor_shift(np.vstack(all_pts), fa_raw_v)
                        off = 0
                        new_evals = []
                        for p, r in raw_evals:
                            new_evals.append((shifted[off:off + len(p)], r))
                            off += len(p)
                        raw_evals = new_evals
                if pod == 'lower_limb' and sid == 'femoral_n' and fn_hip_v is not None:
                    from scipy.ndimage import gaussian_filter
                    zs_ll = np.linspace(0.64, 0.84, 21)
                    d_fn = np.zeros((len(zs_ll), 2), dtype=np.float64)
                    all_p = np.vstack([p for p, _ in raw_evals if len(p)]) * 0.001
                    for i_z, zb in enumerate(zs_ll):
                        sub_h = fn_hip_v[np.abs(fn_hip_v[:, 2] - zb) < 0.015]
                        sub_l = all_p[np.abs(all_p[:, 2] - zb) < 0.015]
                        if len(sub_h) >= 3 and len(sub_l) >= 1:
                            w = float(np.clip((zb - 0.66) / 0.06, 0.0, 1.0))
                            w = w * w * (3.0 - 2.0 * w)
                            d_fn[i_z] = w * (sub_h[:, :2].mean(0) - sub_l[:, :2].mean(0))
                    d_fn[:, 0] = gaussian_filter(d_fn[:, 0], sigma=0.9)
                    d_fn[:, 1] = gaussian_filter(d_fn[:, 1], sigma=0.9)
                    for idx_s, (p, r) in enumerate(raw_evals):
                        pm = p * 0.001
                        for vi in range(len(pm)):
                            if pm[vi, 2] >= 0.64:
                                pm[vi, 0] += float(np.interp(pm[vi, 2], zs_ll, d_fn[:, 0]))
                                pm[vi, 1] += float(np.interp(pm[vi, 2], zs_ll, d_fn[:, 1]))
                        raw_evals[idx_s] = (pm * 1000.0, r)

                for p, r in raw_evals:
                    splines_eval.extend(_clip_polyline_to_roi(p, r, roi_mm))

            elif sid in auth_curves:
                ac = auth_curves[sid]
                cal_source = ac.get('reviewedCalibreSource', 'reviewed_clinical_profile')
                MERGE_DISTAL_ZOBJ_SIDS = {
                    'occipital_a', 'mcn', 'median_n', 'ulnar_n', 'radial_n', 'axillary_n',
                    'dorsal_scap_n', 'long_thor_n', 'lat_pec_n', 'med_pec_n', 'mbcn', 'mabcn',
                    'sup_subscap_n', 'inf_subscap_n', 'thoracodorsal_n',
                }
                if z_obj and z_obj in src_curves and sid.removesuffix('_l') in MERGE_DISTAL_ZOBJ_SIDS:
                    cv = src_curves[z_obj]
                    rev = rev_profiles.get(z_obj)
                    r_lists = (
                        [sp_r['radiiMm'] for sp_r in rev['splines']]
                        if (rev and len(rev.get('splines', [])) == len(cv['splines']))
                        else [[float(p['raw_r_mm']) for p in sp['points']] for sp in cv['splines']]
                    )
                    for sp, rads in zip(cv['splines'], r_lists):
                        p, r = _eval_bezier_spline(sp, rads)
                        if sid in ('saphenous', 'saphenous_n'):
                            p = _apply_saphenous_adductor_shift(p, fa_raw_v)
                        splines_eval.extend(_clip_polyline_to_roi(p, r, roi_mm))
                if sid not in ('saphenous', 'saphenous_n'):
                    for sp in ac['splines']:
                        p = np.asarray(sp['pointsMasterMm'], dtype=np.float64)
                        r = np.asarray(sp['radiiMm'], dtype=np.float64)
                        splines_eval.extend(_clip_polyline_to_roi(p, r, roi_mm))
            else:
                continue

            if not splines_eval:
                continue

            spline_objs = []
            all_rads = []
            for sp_i, (pts_mm, rads_mm) in enumerate(splines_eval):
                pts_local = [master_mm_to_pod_local_m(pt, pod) for pt in pts_mm]
                rads_list = [round(float(x), 4) for x in rads_mm]
                all_rads.extend(rads_list)
                sp_obj: dict[str, Any] = {
                    'splineIndex': sp_i,
                    'pointsLocalM': [[round(v, 6) for v in lp] for lp in pts_local],
                    'radiiMm': rads_list,
                    'pointsMasterMm': [[round(float(v), 4) for v in pt] for pt in pts_mm],
                }
                if prim_type == 'analytic_tube':
                    sp_obj['rMajorMm'] = rads_list
                    sp_obj['rMinorMm'] = rads_list
                    sp_obj['rollRad'] = [0.0] * len(pts_mm)
                spline_objs.append(sp_obj)

            entry_c = {
                'id': sid,
                'masterId': mid,
                'name': s['name'],
                'category': out_cat,
                'splines': spline_objs,
                'minRadiusMm': round(float(min(all_rads)), 4),
                'maxRadiusMm': round(float(max(all_rads)), 4),
                'reviewedCalibreSource': cal_source,
            }
            if prim_type:
                entry_c['primitiveType'] = prim_type
            if v_kind:
                entry_c['vesselKind'] = v_kind
            structs_out.append(entry_c)

        pods_out[pod] = {
            'podOriginMasterMm': origin_master_mm(pod),
            'structures': structs_out,
        }

    return {
        'version': '5.1.0',
        'schemaVersion': '5.1.0',
        'bilateralNative': True,
        'units': 'mm',
        'coordinateFrame': 'pod_local_threejs_m_plus_master_mm',
        'pods': pods_out,
    }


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
    meshes_by_key: dict[str, trimesh.Trimesh] = {}
    edge_keys = {f'{r}:{p}' for r, p, *_ in GRAPH_EDGE_SPECS} | {f'{r}:{c}' for r, _, c, *_ in GRAPH_EDGE_SPECS}
    meta_by_key: dict[str, dict[str, Any]] = {}
    unmerged_edges_all: list[dict[str, Any]] = []

    master_entries: dict[str, dict[str, Any]] = {}
    master_by_pod_sid: dict[str, dict[str, str]] = {p: {} for p in POD_SPECS}
    z_obj_by_pod: dict[str, dict[str, str | None]] = {p: {} for p in POD_SPECS}

    prior_prov = _load_prior_provenance()

    for region, spec in POD_SPECS.items():
        man = json.loads(pod_manifest_path(region).read_text())
        raw_glb = pod_raw_glb_path(region)
        sc = trimesh.load(str(raw_glb), force='scene', process=False)

        lossless_jp = CACHE_DIR / f'{region}_lossless.json'
        lossless_meta = json.loads(lossless_jp.read_text()) if lossless_jp.exists() else None
        if lossless_meta:
            unmerged_edges_all.extend(lossless_meta.get('unmergedHierarchyEdges', []))
        lossless_by_id = {x['id']: x for x in lossless_meta.get('structures', [])} if lossless_meta else {}

        z_obj_by_id, src_objs_by_id, authored_ids, filled_ids = load_region_sources(region)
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
            if not z_obj:
                z_obj = PRECISION_ZOBJ_OVERRIDES.get((region, sid))
            src_objs = src_objs_by_id.get(sid, [])
            z_obj_by_pod[region][sid] = z_obj
            p_old = prior_prov.get((region, sid))
            if lossless_meta:
                lm = lossless_by_id.get(sid, {})
                p_cls = 'z_anatomy_direct' if z_obj else 'original_authored'
                val_status = 'z_anatomy_measured' if z_obj else 'reconstructed_from_references'
            elif p_old and not (CACHE_DIR / ('zanat_raw.json' if region == 'hip' else f'{region}_raw.json')).exists():
                p_cls = p_old.get('provenanceClass', 'z_anatomy_direct')
                val_status = p_old.get('validationStatus', 'z_anatomy_measured')
            else:
                p_cls, val_status = classify_provenance(region, sid, cat, z_obj, authored_ids, filled_ids)

            if region in ('thorax_abd', 'spine_pain') and (sid in CLEANROOM_RENAL_IDS or sid.startswith('perirenal_fascia')):
                p_cls = 'original_authored_vh_reference'
                lic_str = 'NLM VH PD'
            else:
                from unified_schema import classify_license  # noqa: E402
                lic_str = classify_license(z_obj, p_cls, region)
                if region == 'head_face' and cat in ('brain', 'fluid_viscus', 'meninges'):
                    lic_str = 'CC BY-SA 3.0'

            mid = canonical_master_id(region, sid, z_obj)
            if mid in master_entries and master_entries[mid]['zAnatomyObject'] != z_obj:
                if not (mid in ('parietal_pleura_r', 'parietal_pleura_l', 'trapezius_desc_r', 'axillary_nv_sheath', 'axillary_nv_sheath_l')):
                    mid = f'{region}__{sid}'

            master_by_pod_sid[region][sid] = mid
            if mid not in master_entries:
                master_entries[mid] = {
                    'masterId': mid,
                    'name': s['name'],
                    'category': cat,
                    'side': infer_side(z_obj, sid),
                    'zAnatomyObject': z_obj,
                    'provenanceClass': p_cls,
                    'podMembers': {region: sid},
                }
            else:
                master_entries[mid]['podMembers'][region] = sid

            prov_entry: dict[str, Any] = {
                'region': region,
                'id': sid,
                'masterId': mid,
                'name': s['name'],
                'category': cat,
                'tris': s['tris'],
                'zAnatomyObject': z_obj,
                'srcObjects': src_objs,
                'provenanceClass': p_cls,
                'validationStatus': val_status,
                'license': lic_str,
            }
            for opt_k in ('primitiveType', 'vesselKind', 'sheetThicknessMm', 'sheetAnisotropy', 'continuityId', 'layerRole', 'parentOrganId'):
                if opt_k in s:
                    prov_entry[opt_k] = s[opt_k]
            prov_structures.append(prov_entry)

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

            node: dict[str, Any] = {
                'key': key,
                'id': sid,
                'masterId': mid,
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
                'license': lic_str,
                'fovExit': len(exits) > 0,
                'crossRegionalExits': exits,
                'boundsLocalM': {
                    'min': s['min'],
                    'max': s['max'],
                    'center': s['center'],
                },
            }
            for opt_k in ('primitiveType', 'vesselKind', 'sheetThicknessMm', 'sheetAnisotropy', 'continuityId', 'layerRole', 'parentOrganId'):
                if opt_k in s:
                    node[opt_k] = s[opt_k]
            if region == 'neck_bp' and sid in profiles_map:
                node['calibreProfile'] = profiles_map[sid]

            graph_nodes_by_key[key] = node
            meta_by_key[key] = s

            if sid in sc.geometry and cat != 'skin':
                m = sc.geometry[sid]
                if len(m.faces) >= 4:
                    samp, _ = trimesh.sample.sample_surface(m, min(10000, max(2500, len(m.faces) * 2)), seed=11)
                    pts_by_key[key] = np.vstack([np.asarray(m.vertices, dtype=np.float64), samp])
                    if key in edge_keys:
                        meshes_by_key[key] = m

    # Compliance check: assert zero CC-BY-NC Z-Anatomy Kidney or Inner Ear objects anywhere
    NC_TOKENS = (
        'kidney', 'renal pelvis', 'cochlea', 'semicircular', 'vestibul',
        'malleus', 'incus', 'stapes', 'bony labyrinth', 'membranous labyrinth',
        'inner ear', 'tympanic',
    )
    for ps in prov_structures:
        names_to_check = [ps.get('zAnatomyObject') or ''] + list(ps.get('srcObjects') or [])
        for raw_nm in names_to_check:
            z_str = str(raw_nm).lower()
            for tok in NC_TOKENS:
                assert tok not in z_str, f'CC-BY-NC Z-Anatomy leak ({tok}) in {ps}'

    # Build graph edges & compute exact minSurfaceDistMm
    graph_edges: list[dict[str, Any]] = []
    tree_cache: dict[str, cKDTree] = {}
    for region, pid, cid, rel, track, exp_conn in GRAPH_EDGE_SPECS:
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
            sdist_m = float(d_min.min())
            if 0.0001 < sdist_m < 0.005:
                ma = meshes_by_key.get(pk)
                mb = meshes_by_key.get(ck)
                if mb is not None:
                    top_a = pa[np.argsort(d_min)[:min(64, len(pa))]]
                    _, d_tb, _ = trimesh.proximity.closest_point(mb, top_a)
                    sdist_m = min(sdist_m, float(d_tb.min()))
                if ma is not None:
                    if pk not in tree_cache:
                        tree_cache[pk] = cKDTree(pa)
                    d_ba, _ = tree_cache[pk].query(pb)
                    top_b = pb[np.argsort(d_ba)[:min(64, len(pb))]]
                    _, d_ta, _ = trimesh.proximity.closest_point(ma, top_b)
                    sdist_m = min(sdist_m, float(d_ta.min()))
            sdist_mm = round(sdist_m * 1000.0, 3)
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

    # Keep un-merged logical GROUPS parent->child hierarchy edges under top-level
    # groupHierarchy[] so every edge in edges[] resolves strictly to shipped mesh nodes.
    group_hierarchy_edges: list[dict[str, Any]] = []
    for ue in unmerged_edges_all:
        pk = f"{ue['region']}:{ue['parentId']}"
        ck = f"{ue['region']}:{ue['childId']}"
        entry = {
            'id': f"{ue['region']}__{ue['parentId']}__contains__{ue['childId']}",
            'region': ue['region'],
            'parentId': ue['parentId'],
            'childId': ue['childId'],
            'relationship': ue.get('relationship', 'contains_substructure'),
            'plexusTrack': 'group_hierarchy',
            'minSurfaceDistMm': 0.0,
            'bboxLowerBoundMm': 0.0,
            'expectedConnected': False,
            'fovExit': False,
            'validationStatus': 'z_anatomy_measured',
        }
        if pk in graph_nodes_by_key and ck in graph_nodes_by_key:
            graph_edges.append(entry)
        else:
            group_hierarchy_edges.append(entry)

    # Add supraclavicular branch edges from scp_n
    for sfx in ('', '_l'):
        for child_sc in (f'supraclav_med_n{sfx}', f'supraclav_int_n{sfx}', f'supraclav_lat_n{sfx}'):
            pk, ck = f'neck_bp:scp_n{sfx}', f'neck_bp:{child_sc}'
            if pk in graph_nodes_by_key and ck in graph_nodes_by_key:
                pa, pb = pts_by_key.get(pk), pts_by_key.get(ck)
                d_mm = round(float(cKDTree(pb).query(pa)[0].min()) * 1000.0, 3) if (pa is not None and pb is not None) else 0.0
                graph_nodes_by_key[pk]['children'].append(child_sc)
                graph_nodes_by_key[ck]['parents'].append(f'scp_n{sfx}')
                graph_edges.append({
                    'id': f'neck_bp__scp_n{sfx}__to__{child_sc}',
                    'region': 'neck_bp', 'parentId': f'scp_n{sfx}', 'childId': child_sc,
                    'relationship': 'plexus_branch', 'plexusTrack': 'non_bp_cervical',
                    'minSurfaceDistMm': d_mm, 'bboxLowerBoundMm': 0.0,
                    'expectedConnected': True, 'fovExit': False,
                    'validationStatus': 'reconstructed_from_references',
                })
        # recurrent thenar branch from median_n
        pk, ck = f'upper_limb:median_n{sfx}', f'upper_limb:recurrent_thenar_n{sfx}'
        if pk in graph_nodes_by_key and ck in graph_nodes_by_key:
            pa, pb = pts_by_key.get(pk), pts_by_key.get(ck)
            d_mm = round(float(cKDTree(pb).query(pa)[0].min()) * 1000.0, 3) if (pa is not None and pb is not None) else 0.0
            graph_nodes_by_key[pk]['children'].append(f'recurrent_thenar_n{sfx}')
            graph_nodes_by_key[ck]['parents'].append(f'median_n{sfx}')
            graph_edges.append({
                'id': f'upper_limb__median_n{sfx}__to__recurrent_thenar_n{sfx}',
                'region': 'upper_limb', 'parentId': f'median_n{sfx}', 'childId': f'recurrent_thenar_n{sfx}',
                'relationship': 'nerve_branch', 'plexusTrack': 'brachial_plexus_terminal',
                'minSurfaceDistMm': d_mm, 'bboxLowerBoundMm': 0.0,
                'expectedConnected': True, 'fovExit': False,
                'validationStatus': 'reconstructed_from_references',
            })

    now_iso = datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')

    master_doc = {
        'version': '5.1.0',
        'generatedAt': now_iso,
        'coordinateFrame': 'Z-Anatomy master world mm (-X right, +X left, -Y anterior, +Y posterior, +Z cranial)',
        'podSpecs': {
            pod: {
                'stem': spec['stem'],
                'originMasterMm': origin_master_mm(pod),
                'originBlenderM': spec['origin_blender'],
                'podWorldOffsetThreeM': spec['pod_world_offset'],
            }
            for pod, spec in POD_SPECS.items()
        },
        'totalUniqueMasterIds': len(master_entries),
        'sharedCrossPodCount': sum(1 for e in master_entries.values() if len(e['podMembers']) > 1),
        'entries': master_entries,
        'byPodAndSid': master_by_pod_sid,
    }
    MASTER_ID_MAP_PATH.write_text(json.dumps(master_doc, indent=1))

    provenance_doc = {
        'schemaVersion': '5.2.0',
        'generatedAt': now_iso,
        'sourceAsset': {
            'name': 'Startup.blend',
            'attribution': f'{Z_ANATOMY_ATTRIBUTION}; UW Brainder & White Matter Atlas (CC BY-SA 3.0)',
            'license': 'GPLv3 (Z-Anatomy Startup.blend) / CC BY-SA 4.0 / CC BY-SA 3.0 / CC BY 4.0 / NLM VH PD; CC-BY-NC excluded',
            'sha256': STARTUP_BLEND_SHA256,
            'sizeBytes': STARTUP_BLEND_SIZE,
        },
        'totalStructures': len(prov_structures),
        'regions': prov_regions,
        'structures': prov_structures,
    }
    PROVENANCE_PATH.write_text(json.dumps(provenance_doc, indent=1))

    graph_doc = {
        'schemaVersion': '4.1.0',
        'generatedAt': now_iso,
        'regions': graph_regions,
        'nodes': list(graph_nodes_by_key.values()),
        'edges': graph_edges,
        'groupHierarchy': group_hierarchy_edges,
    }
    GRAPH_V4_PATH.write_text(json.dumps(graph_doc, separators=(',', ':'), ensure_ascii=False), encoding='utf-8')

    curves_doc = build_neurovascular_curves_v5(master_by_pod_sid, z_obj_by_pod)
    NEUROVASCULAR_CURVES_PATH.write_text(json.dumps(curves_doc, separators=(',', ':'), ensure_ascii=False), encoding='utf-8')
    total_curve_structs = sum(len(p['structures']) for p in curves_doc['pods'].values())

    bp_edges = [e for e in graph_edges if e['region'] == 'neck_bp' and e['plexusTrack'] == 'brachial_plexus']
    max_bp_gap = max((e['minSurfaceDistMm'] for e in bp_edges), default=0.0)
    print(f'[provenance_and_graph] Wrote {len(master_entries)} master IDs ({master_doc["sharedCrossPodCount"]} cross-pod shared) -> {MASTER_ID_MAP_PATH}')
    print(f'[provenance_and_graph] Wrote {len(prov_structures)} structures -> {PROVENANCE_PATH}')
    print(f'[provenance_and_graph] Wrote {len(graph_doc["nodes"])} nodes, {len(graph_edges)} edges, {len(group_hierarchy_edges)} groupHierarchy edges (BP max gap={max_bp_gap:.3f}mm) -> {GRAPH_V4_PATH}')
    print(f'[provenance_and_graph] Wrote {total_curve_structs} curve structures -> {NEUROVASCULAR_CURVES_PATH}')


if __name__ == '__main__':
    main()
