"""Thorax & Abdomen pod (PECS I/II, SAP, Thoracic ESP, TAP, RSB, QLB) catalog — Right side."""
from config import BLEND_PATH  # noqa: E402
ORIGIN = [-0.065, -0.020, 1.150]
Z_MIN, Z_MAX = 0.89, 1.43
X_MIN, X_MAX = -0.22, 0.035
Y_MIN, Y_MAX = -0.18, 0.18
SKIN_SUB = 0

S = [
    # Bones & cartilages
    ('Manubrium of sternum', 'sternum_manubrium', 'Manubrium of sternum', 'bone', 0),
    ('Body of sternum', 'sternum_body', 'Body of sternum', 'bone', 0),
    ('Xiphoid process', 'xiphoid', 'Xiphoid process', 'bone', 0),
    ('First rib.r', 'rib1', '1st rib', 'bone', 0),
    ('Second rib.r', 'rib2', '2nd rib', 'bone', 0),
    ('Third rib.r', 'rib3', '3rd rib', 'bone', 0),
    ('Fourth rib.r', 'rib4', '4th rib', 'bone', 0),
    ('Fifth rib.r', 'rib5', '5th rib', 'bone', 0),
    ('Sixth rib.r', 'rib6', '6th rib', 'bone', 0),
    ('Seventh rib.r', 'rib7', '7th rib', 'bone', 0),
    ('Eighth rib.r', 'rib8', '8th rib', 'bone', 0),
    ('Ninth rib.r', 'rib9', '9th rib', 'bone', 0),
    ('Tenth rib.r', 'rib10', '10th rib', 'bone', 0),
    ('Eleventh rib.r', 'rib11', '11th rib', 'bone', 0),
    ('Twelfth rib.r', 'rib12', '12th rib', 'bone', 0),
    ('Costal cartilage of third rib.r', 'cc_rib3', '3rd costal cartilage', 'cartilage', 0),
    ('Costal cartilage of fourth rib.r', 'cc_rib4', '4th costal cartilage', 'cartilage', 0),
    ('Costal cartilage of fifth rib.r', 'cc_rib5', '5th costal cartilage', 'cartilage', 0),
    ('Costal cartilage of sixth rib.r', 'cc_rib6', '6th costal cartilage', 'cartilage', 0),
    ('Costal cartilage of seventh rib.r', 'cc_rib7', '7th costal cartilage', 'cartilage', 0),
    ('Costal cartilage of eighth rib.r', 'cc_rib8', '8th costal cartilage', 'cartilage', 0),
    ('Costal cartilage of ninth rib.r', 'cc_rib9', '9th costal cartilage', 'cartilage', 0),
    ('Costal cartilage of tenth rib.r', 'cc_rib10', '10th costal cartilage', 'cartilage', 0),
    ('Vertebra T3', 't3', 'T3 vertebra', 'bone', 0),
    ('Vertebra T4', 't4', 'T4 vertebra', 'bone', 0),
    ('Vertebra T5', 't5', 'T5 vertebra', 'bone', 0),
    ('Vertebra T6', 't6', 'T6 vertebra', 'bone', 0),
    ('Vertebra T7', 't7', 'T7 vertebra', 'bone', 0),
    ('Vertebra T8', 't8', 'T8 vertebra', 'bone', 0),
    ('Vertebra T9', 't9', 'T9 vertebra', 'bone', 0),
    ('Vertebra T10', 't10', 'T10 vertebra', 'bone', 0),
    ('Vertebra T11', 't11', 'T11 vertebra', 'bone', 0),
    ('Vertebra T12', 't12', 'T12 vertebra', 'bone', 0),
    ('Vertebra L1', 'l1', 'L1 vertebra', 'bone', 0),
    ('Vertebra L2', 'l2', 'L2 vertebra', 'bone', 0),
    ('Vertebra L3', 'l3', 'L3 vertebra', 'bone', 0),
    ('Vertebra L4', 'l4', 'L4 vertebra', 'bone', 0),
    ('Vertebra L5', 'l5', 'L5 vertebra', 'bone', 0),
    ('Intervertebral disc T4-T5', 'disc_t45', 'T4-T5 intervertebral disc', 'cartilage', 0),
    ('Intervertebral disc T5-T6', 'disc_t56', 'T5-T6 intervertebral disc', 'cartilage', 0),
    ('Intervertebral disc T6-T7', 'disc_t67', 'T6-T7 intervertebral disc', 'cartilage', 0),
    ('Intervertebral disc L1-L2', 'disc_l12', 'L1-L2 intervertebral disc', 'cartilage', 0),
    ('Intervertebral disc L2-L3', 'disc_l23', 'L2-L3 intervertebral disc', 'cartilage', 0),
    ('Intervertebral disc L3-L4', 'disc_l34', 'L3-L4 intervertebral disc', 'cartilage', 0),
    ('Intervertebral disc L4-L5', 'disc_l45', 'L4-L5 intervertebral disc', 'cartilage', 0),
    ('Hip bone.r', 'ilium_r', 'Ilium (iliac crest)', 'bone', 0),

    # Thoracic & abdominal wall muscles
    ('Clavicular head of pectoralis major muscle.r', 'pec_maj_clav', 'Pectoralis major (clavicular)', 'muscle', 0),
    ('Sternocostal head of pectoralis major muscle.r', 'pec_maj_stern', 'Pectoralis major (sternocostal)', 'muscle', 0),
    ('Pectoralis minor muscle.r', 'pec_minor', 'Pectoralis minor', 'muscle', 0),
    ('Serratus anterior muscle.r', 'serratus_ant', 'Serratus anterior', 'muscle', 0),
    ('Latissimus dorsi muscle.r', 'lat_dorsi', 'Latissimus dorsi', 'muscle', 0),
    ('Rhomboid major muscle.r', 'rhomboid_maj', 'Rhomboid major', 'muscle', 0),
    ('Rhomboid minor muscle.r', 'rhomboid_min', 'Rhomboid minor', 'muscle', 0),
    ('Ascending part of trapezius muscle.r', 'trapezius_asc', 'Trapezius (ascending)', 'muscle', 0),
    ('Transverse part of trapezius muscle.r', 'trapezius_trans', 'Trapezius (transverse)', 'muscle', 0),
    ('Iliocostalis thoracis muscle.r', 'iliocostalis_t', 'Erector spinae (iliocostalis thoracis)', 'muscle', 0),
    ('Iliocostalis lumborum muscle.r', 'iliocostalis_l', 'Erector spinae (iliocostalis lumborum)', 'muscle', 0),
    ('Longissimus thoracis muscle.r', 'longissimus_t', 'Erector spinae (longissimus)', 'muscle', 0),
    ('Spinalis thoracis muscle.r', 'spinalis_t', 'Erector spinae (spinalis)', 'muscle', 0),
    ('Semispinalis thoracis muscle.r', 'semispinalis_thoracis', 'Semispinalis thoracis', 'muscle', 0),
    ('External intercostal muscles.r', 'ext_intercostal', 'External intercostal', 'muscle', 0),
    ('Internal intercostal muscles.r', 'int_intercostal', 'Internal intercostal', 'muscle', 0),
    ('Innermost intercostal muscles.r', 'inner_intercostal', 'Innermost intercostal', 'muscle', 0),
    ('External abdominal oblique muscle.r', 'ext_obl', 'External abdominal oblique', 'muscle', 0),
    ('Internal abdominal oblique muscle.r', 'int_obl', 'Internal abdominal oblique', 'muscle', 0),
    ('Transversus abdominis muscle.r', 'trans_abd', 'Transversus abdominis', 'muscle', 0),
    ('Rectus abdominis muscle.r', 'rectus_abd', 'Rectus abdominis', 'muscle', 0),
    ('Quadratus lumborum muscle.r', 'quad_lumb', 'Quadratus lumborum', 'muscle', 0),
    ('Psoas major.r', 'psoas_major', 'Psoas major', 'muscle', 0),
    ('Diaphragm', 'diaphragm', 'Diaphragm', 'muscle', 0),

    # Organs & lung lobes (lungs & VH-referenced procedural kidney authored cleanly in author_thorax_abd.py)
    ('Superior lobe of right lung', 'lung_sup', 'Right lung (superior lobe)', 'lung', 0),
    ('Middle lobe of right lung', 'lung_mid', 'Right lung (middle lobe)', 'lung', 0),
    ('Inferior lobe of right lung', 'lung_inf', 'Right lung (inferior lobe)', 'lung', 0),
    ('Liver', 'liver', 'Liver', 'gland', 0),

    # Fasciae, membranes & ligaments
    ('Linea alba', 'linea_alba', 'Linea alba', 'fascia', 0),
    ('Pectoral fascia.r', 'pec_fascia', 'Pectoral fascia', 'fascia', 0),
    ('Clavipectoral fascia.r', 'clavipect_fascia', 'Clavipectoral fascia', 'fascia', 0),
    ('External intercostal membrane.r', 'ext_intercostal_mem', 'External intercostal membrane', 'fascia', 0),
    ('Internal intercostal membrane.r', 'int_intercostal_mem', 'Internal intercostal membrane', 'fascia', 0),
    ('Diaphragmatic fascia', 'diaphragmatic_fascia', 'Diaphragmatic fascia', 'fascia', 0),
    ('Anterior layer of thoracolumbar fascia.r', 'tlf_ant', 'Anterior thoracolumbar fascia', 'fascia', 0),
    ('Middle layer of thoracolumbar fascia.r', 'tlf_mid', 'Middle thoracolumbar fascia', 'fascia', 0),
    ('Posterior layer of thoracolumbar fascia.r', 'tlf_post', 'Posterior thoracolumbar fascia', 'fascia', 0),
    ('Transversalis fascia', 'transversalis_fascia', 'Transversalis fascia', 'fascia', 0),
    ('Costotransverse ligament.r', 'costotransverse_lig', 'Costotransverse ligament', 'ligament', 0),

    # Vessels & nerves
    ('Thoraco-acromial artery.r', 'thoracoacromial_a', 'Thoracoacromial artery', 'artery', 0),
    ('Pectoral branches of thoraco-acromial artery.r', 'pectoral_branch_a', 'Pectoral branch (thoracoacromial a.)', 'artery', 0),
    ('Lateral thoracic artery.r', 'lat_thoracic_a', 'Lateral thoracic artery', 'artery', 0),
    ('Lateral thoracic vein.r', 'lat_thoracic_v', 'Lateral thoracic vein', 'vein', 0),
    ('Thoracodorsal artery.r', 'thoracodorsal_a', 'Thoracodorsal artery', 'artery', 0),
    ('Thoracodorsal vein.r', 'thoracodorsal_v', 'Thoracodorsal vein', 'vein', 0),
    ('Thoracodorsal nerve.r', 'thoracodorsal_n', 'Thoracodorsal nerve', 'nerve', 0),
    ('Long thoracic nerve.r', 'long_thoracic_n', 'Long thoracic nerve', 'nerve', 0),
    ('Lateral pectoral nerve.r', 'lat_pectoral_n', 'Lateral pectoral nerve', 'nerve', 0),
    ('Medial pectoral nerve.r', 'med_pectoral_n', 'Medial pectoral nerve', 'nerve', 0),
    ('Internal thoracic artery.r', 'int_thoracic_a', 'Internal thoracic artery', 'artery', 0),
    ('Internal thoracic veins.r', 'int_thoracic_v', 'Internal thoracic vein', 'vein', 0),
    ('Musculophrenic artery.r', 'musculophrenic_a', 'Musculophrenic artery', 'artery', 0),
    ('Musculophrenic veins.r', 'musculophrenic_v', 'Musculophrenic veins', 'vein', 0),
    ('Superior epigastric artery.r', 'sup_epigastric_a', 'Superior epigastric artery', 'artery', 0),
    ('Inferior epigastric artery.r', 'inf_epigastric_a', 'Inferior epigastric artery', 'artery', 0),
    ('Superior epigastric veins.r', 'sup_epigastric_v', 'Superior epigastric vein', 'vein', 0),
    ('Inferior epigastric vein.r', 'inf_epigastric_v', 'Inferior epigastric vein', 'vein', 0),
    ('Intercostal nerves.r', 'intercostal_n', 'Intercostal nerves', 'nerve', 0),
    ('Right superior intercostal vein', 'sup_intercostal_v', 'Right superior intercostal vein', 'vein', 0),
    ('Subcostal artery.r', 'subcostal_a', 'Subcostal artery', 'artery', 0),
    ('Right subcostal vein', 'subcostal_v', 'Subcostal vein', 'vein', 0),
    ('Iliohypogastric nerve.r', 'iliohypogastric_n', 'Iliohypogastric nerve', 'nerve', 0),
    ('Ilio-inguinal nerve.r', 'ilioinguinal_n', 'Ilioinguinal nerve', 'nerve', 0),
    ('Genitofemoral nerve.r', 'genitofemoral_n', 'Genitofemoral nerve', 'nerve', 0),
    ('Sympathetic trunk.r', 'symp_trunk', 'Thoracic sympathetic trunk', 'nerve', 0),
    ('Ganglia of sympathetic trunk.r', 'symp_ganglia', 'Sympathetic ganglia', 'nerve', 0),
    ('Vagus nerve (X).r', 'vagus_n', 'Vagus nerve (X)', 'nerve', 0),
    ('Posterior intercostal arteries.r', 'post_intercostal_a', 'Posterior intercostal arteries', 'artery', 0),
    ('Lumbar arteries.r', 'lumbar_a', 'Lumbar arteries', 'artery', 0),
    ('Lumbar veins.r', 'lumbar_v', 'Lumbar veins', 'vein', 0),
    ('Right ascending lumbar vein', 'asc_lumbar_v', 'Ascending lumbar vein (R)', 'vein', 0),
    ('Abdominal aorta', 'abd_aorta', 'Abdominal aorta', 'artery', 0),
    ('Inferior vena cava (abdominal part)', 'ivc', 'Inferior vena cava', 'vein', 0),
]

SKIN_REGIONS = [
    'Pectoral region.r', 'Mammary region.r', 'Inframammary region.r', 'Presternal region.r',
    'Lateral region of thorax.r', 'Epigastric region.r', 'Hypochondriac region.r',
    'Umbilical region.r', 'Lateral region of abdomen.r', 'Hypogastric region.r', 'Inguinal region.r',
    'Scapular region.r', 'Infrascapular region.r', 'Interscapular region.r',
    'Lumbar region.r', 'Vertebral region.r', 'Gluteal region.r',
]

PIN_NAMES = [
    'Inferior angle of scapula.i',
    'Posterior superior iliac spine.i',
    'Anterior superior iliac spine.i',
]

ATTACH_PREFIX = {
    'pec_maj_clav': ('Clavicular head of pectoralis major',),
    'pec_maj_stern': ('Sternocostal head of pectoralis major',),
    'pec_minor': ('Pectoralis minor muscle.r',),
    'serratus_ant': ('Serratus anterior',),
    'ext_obl': ('External abdominal oblique',),
    'int_obl': ('Internal abdominal oblique',),
    'trans_abd': ('Transversus abdominis',),
    'rectus_abd': ('Rectus abdominis',),
    'quad_lumb': ('Quadratus lumborum',),
}

TENDON_CAP = {
    'rectus_abd': (0.014, 0.014),
    'lat_dorsi': (0.018, 0.015),
    'psoas_major': (0.016, 0.016),
}

# Source curve radii preserved without blanket floors (see pipeline/reviewed_calibre_profiles.json)

MAX_TRIS_OVERRIDE = {
    'skin': 6500,
    'ilium_r': 4200,
    'serratus_ant': 3800,
    'ext_obl': 3600,
    'int_obl': 3600,
    'trans_abd': 3600,
    'rectus_abd': 3200,
    'pec_maj_stern': 3400,
    'pec_maj_clav': 2600,
    'lat_dorsi': 3200,
    'quad_lumb': 2800,
    'semispinalis_thoracis': 2200,
    'liver': 3000,
    'kidney': 2200,
    'diaphragm': 2800,
    'lung_sup': 2000,
    'lung_mid': 1600,
    'lung_inf': 2200,
    'parietal_pleura': 2800,
    'ant_rectus_sheath': 1800,
    'post_rectus_sheath': 1800,
    'peritoneum': 2600,
    'ext_intercostal_mem': 2200,
    'int_intercostal_mem': 2000,
    'diaphragmatic_fascia': 2400,
    'rib1': 2000, 'rib2': 2200, 'rib3': 2400, 'rib4': 2600, 'rib5': 2600, 'rib6': 2600,
    'rib7': 2400, 'rib8': 2400, 'rib9': 2200, 'rib10': 2000, 'rib11': 1600, 'rib12': 1600,
    't3': 2400, 't4': 2400, 't5': 2600, 't6': 2400, 't7': 2200, 't8': 2200,
    't9': 2200, 't10': 2200, 't11': 2200, 't12': 2400,
    'l1': 2400, 'l2': 2400, 'l3': 2600, 'l4': 2600, 'l5': 2400,
    'cc_rib3': 1000, 'cc_rib4': 1000, 'cc_rib5': 1000, 'cc_rib6': 1000,
    'cc_rib7': 1000, 'cc_rib8': 1000, 'cc_rib9': 1000, 'cc_rib10': 1000,
    'disc_t45': 800, 'disc_t56': 800, 'disc_t67': 800,
    'disc_l12': 800, 'disc_l23': 800, 'disc_l34': 800, 'disc_l45': 800,
    'sternum_manubrium': 1600, 'sternum_body': 2000, 'xiphoid': 800,
    'pectoral_branch_a': 1400, 'thoracoacromial_a': 1400,
    'lat_thoracic_a': 1500, 'lat_thoracic_v': 1500,
    'thoracodorsal_a': 1500, 'thoracodorsal_v': 1500, 'thoracodorsal_n': 1600,
    'long_thoracic_n': 1600, 'lat_pectoral_n': 1400, 'med_pectoral_n': 1400,
    'musculophrenic_a': 1200, 'musculophrenic_v': 1200,
    'sup_intercostal_v': 2200, 'lumbar_a': 1600, 'lumbar_v': 1600, 'asc_lumbar_v': 1500,
    'sup_epigastric_a': 1600, 'sup_epigastric_v': 1600,
    'inf_epigastric_a': 1600, 'inf_epigastric_v': 1600,
    'intercostal_n': 2200, 'post_intercostal_a': 2200, 'subcostal_a': 1400, 'subcostal_v': 1400,
    'iliohypogastric_n': 1600, 'ilioinguinal_n': 1600, 'genitofemoral_n': 1200,
    'symp_trunk': 1400, 'symp_ganglia': 1200, 'vagus_n': 1400,
    'subcostal_n': 1200, 'thoracic_dorsal_rami': 2000,
    'lat_cut_intercostal_n': 1600, 'ant_cut_intercostal_n': 1600,
}


def LANDMARK_RULES(by_id, pins, cent):
    import numpy as np
    out = dict(pins)
    out['sternal_notch'] = cent('sternum_manubrium', lambda v: v[:, 1] > v[:, 1].max() - 0.012)
    out['xiphoid'] = cent('xiphoid')
    out['umbilicus'] = cent('linea_alba', lambda v: np.abs(v[:, 1] - (-0.070)) < 0.025)
    out['rib5_ax'] = cent('rib5', lambda v: v[:, 0] < v[:, 0].min() + 0.018)
    out['t5_sp'] = cent('t5', lambda v: v[:, 2] < v[:, 2].min() + 0.016)
    out['l3_sp'] = cent('l3', lambda v: v[:, 2] < v[:, 2].min() + 0.016)
    out['iliac_crest'] = cent('ilium_r', lambda v: v[:, 1] > v[:, 1].max() - 0.025)
    return out
