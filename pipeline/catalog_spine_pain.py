"""Lumbar Spine & Chronic Pain pod (Lumbar Neuraxial, L-MBB, SIJ, Caudal) catalog — Bilateral with R-side target nerves."""
BLEND_PATH = '/home/antigravity/hip-3d-sonoanatomy/.cache/z_anatomy/Z-Anatomy/Startup.blend'
ORIGIN = [0.0, 0.040, 0.960]
Z_MIN, Z_MAX = 0.80, 1.15
X_MIN, X_MAX = -0.22, 0.22
Y_MIN, Y_MAX = -0.14, 0.18
SKIN_SUB = 0

S = [
    # Axial spine & pelvis bones/discs
    ('Vertebra T12', 't12', 'T12 vertebra', 'bone', 0),
    ('Vertebra L1', 'l1', 'L1 vertebra', 'bone', 0),
    ('Vertebra L2', 'l2', 'L2 vertebra', 'bone', 0),
    ('Vertebra L3', 'l3', 'L3 vertebra', 'bone', 0),
    ('Vertebra L4', 'l4', 'L4 vertebra', 'bone', 0),
    ('Vertebra L5', 'l5', 'L5 vertebra', 'bone', 0),
    ('Intervertebral disc T12-L1', 'disc_t12l1', 'T12-L1 intervertebral disc', 'cartilage', 0),
    ('Intervertebral disc L1-L2', 'disc_l12', 'L1-L2 intervertebral disc', 'cartilage', 0),
    ('Intervertebral disc L2-L3', 'disc_l23', 'L2-L3 intervertebral disc', 'cartilage', 0),
    ('Intervertebral disc L3-L4', 'disc_l34', 'L3-L4 intervertebral disc', 'cartilage', 0),
    ('Intervertebral disc L4-L5', 'disc_l45', 'L4-L5 intervertebral disc', 'cartilage', 0),
    ('Intervertebral disc L5-S1', 'disc_l5s1', 'L5-S1 intervertebral disc', 'cartilage', 0),
    ('Sacrum', 'sacrum', 'Sacrum', 'bone', 0),
    ('Coccyx', 'coccyx', 'Coccyx', 'bone', 0),
    ('Hip bone.r', 'ilium_r', 'Ilium (PSIS / iliac crest)', 'bone', 0),
    ('Hip bone.l', 'ilium_l', 'Ilium (contralateral)', 'bone', 0),

    # Spinal ligaments & neuraxial dura/canal
    ('Ligamenta flava', 'lig_flavum', 'Ligamentum flavum', 'ligament', 0),
    ('Supraspinous ligament', 'supraspinous_lig', 'Supraspinous ligament', 'ligament', 0),
    ('Interspinous ligaments', 'interspinous_lig', 'Interspinous ligament', 'ligament', 0),
    ('Intertransverse ligaments.r', 'intertransverse_lig_r', 'Intertransverse ligament', 'ligament', 0),
    ('Intertransverse ligaments.l', 'intertransverse_lig_l', 'Intertransverse ligament', 'ligament', 0),
    ('Anterior longitudinal ligament', 'ant_long_lig', 'Anterior longitudinal ligament', 'ligament', 0),
    ('Posterior longitudinal ligament', 'post_long_lig', 'Posterior longitudinal ligament', 'ligament', 0),
    ('Posterior sacro-iliac ligament.r', 'post_si_lig', 'Posterior sacroiliac ligament', 'ligament', 0),
    ('Posterior sacro-iliac ligament.l', 'post_si_lig_l', 'Posterior sacroiliac ligament', 'ligament', 0),
    ('Interosseous sacro-iliac ligament.r', 'inteross_si_lig', 'Interosseous sacroiliac ligament', 'ligament', 0),
    ('Interosseous sacro-iliac ligament.l', 'inteross_si_lig_l', 'Interosseous sacroiliac ligament', 'ligament', 0),
    ('Anterior sacro-iliac ligament.r', 'ant_si_lig', 'Anterior sacroiliac ligament', 'ligament', 0),
    ('Anterior sacro-iliac ligament.l', 'ant_si_lig_l', 'Anterior sacroiliac ligament', 'ligament', 0),
    ('Iliolumbar ligament.r', 'iliolumbar_lig', 'Iliolumbar ligament', 'ligament', 0),
    ('Iliolumbar ligament.l', 'iliolumbar_lig_l', 'Iliolumbar ligament', 'ligament', 0),
    ('Sacrotuberous ligament.r', 'sacrotuberous_lig', 'Sacrotuberous ligament', 'ligament', 0),
    ('Sacrotuberous ligament.l', 'sacrotuberous_lig_l', 'Sacrotuberous ligament', 'ligament', 0),
    ('Sacrospinous ligament.r', 'sacrospinous_lig', 'Sacrospinous ligament', 'ligament', 0),
    ('Sacrospinous ligament.l', 'sacrospinous_lig_l', 'Sacrospinous ligament', 'ligament', 0),
    ('Sacrococcygeal symphysis', 'sacrococcygeal_sym', 'Sacrococcygeal symphysis', 'cartilage', 0),
    ('Cauda equina', 'cauda_equina', 'Cauda equina', 'nerve', 0),
    ('Anterior root of spinal nerve.r', 'ant_root_r', 'Anterior spinal nerve root', 'nerve', 0),
    ('Posterior root of spinal nerve.r', 'post_root_r', 'Posterior spinal nerve root', 'nerve', 0),
    ('Anterior root of spinal nerve.l', 'ant_root_l', 'Anterior spinal nerve root', 'nerve', 0),
    ('Posterior root of spinal nerve.l', 'post_root_l', 'Posterior spinal nerve root', 'nerve', 0),

    # Paraspinal & gluteal muscles (bilateral pairs)
    ('Multifidus lumborum muscle.r', 'multifidus_r', 'Multifidus lumborum', 'muscle', 0),
    ('Multifidus lumborum muscle.l', 'multifidus_l', 'Multifidus lumborum', 'muscle', 0),
    ('Iliocostalis lumborum muscle.r', 'iliocostalis_r', 'Erector spinae (iliocostalis)', 'muscle', 0),
    ('Iliocostalis lumborum muscle.l', 'iliocostalis_l', 'Erector spinae (iliocostalis)', 'muscle', 0),
    ('Longissimus thoracis muscle.r', 'longissimus_r', 'Erector spinae (longissimus)', 'muscle', 0),
    ('Longissimus thoracis muscle.l', 'longissimus_l', 'Erector spinae (longissimus)', 'muscle', 0),
    ('Quadratus lumborum muscle.r', 'quad_lumb_r', 'Quadratus lumborum', 'muscle', 0),
    ('Quadratus lumborum muscle.l', 'quad_lumb_l', 'Quadratus lumborum', 'muscle', 0),
    ('Psoas major.r', 'psoas_r', 'Psoas major', 'muscle', 0),
    ('Psoas major.l', 'psoas_l', 'Psoas major', 'muscle', 0),
    ('Gluteus maximus muscle.r', 'glut_max_r', 'Gluteus maximus', 'muscle', 0),
    ('Gluteus maximus muscle.l', 'glut_max_l', 'Gluteus maximus', 'muscle', 0),
    ('Gluteus medius muscle.r', 'glut_med_r', 'Gluteus medius', 'muscle', 0),
    ('Gluteus medius muscle.l', 'glut_med_l', 'Gluteus medius', 'muscle', 0),
    ('Piriformis muscle.r', 'piriformis_r', 'Piriformis', 'muscle', 0),
    ('Piriformis muscle.l', 'piriformis_l', 'Piriformis', 'muscle', 0),
    ('Piriformis fascia.r', 'piriformis_fascia_r', 'Piriformis fascia', 'fascia', 0),
    ('Piriformis fascia.l', 'piriformis_fascia_l', 'Piriformis fascia', 'fascia', 0),
    ('Posterior layer of thoracolumbar fascia.r', 'tlf_post_r', 'Thoracolumbar fascia (posterior)', 'fascia', 0),
    ('Posterior layer of thoracolumbar fascia.l', 'tlf_post_l', 'Thoracolumbar fascia (posterior)', 'fascia', 0),
    ('Middle layer of thoracolumbar fascia.r', 'tlf_mid_r', 'Thoracolumbar fascia (middle)', 'fascia', 0),
    ('Middle layer of thoracolumbar fascia.l', 'tlf_mid_l', 'Thoracolumbar fascia (middle)', 'fascia', 0),

    # Active-side neural/vascular structures (mirrored cleanly with Left laterality)
    ('Sciatic nerve.r', 'sciatic_n', 'Sciatic nerve', 'nerve', 0),
    ('Spinal ganglion.r', 'spinal_drg_r', 'Dorsal root ganglia (R)', 'nerve', 0),
    ('Spinal ganglion.l', 'spinal_drg_l', 'Dorsal root ganglia (L)', 'nerve', 0),
    ('Sympathetic trunk.r', 'symp_trunk', 'Lumbar sympathetic trunk', 'nerve', 0),
    ('Ganglia of sympathetic trunk.r', 'symp_ganglia', 'Lumbar sympathetic ganglia', 'nerve', 0),
    ('Femoral nerve.r', 'femoral_n', 'Femoral nerve', 'nerve', 0),
    ('Obturator nerve.r', 'obturator_n', 'Obturator nerve', 'nerve', 0),
    ('Lateral femoral cutaneous nerve.r', 'lfcn', 'Lateral femoral cutaneous nerve', 'nerve', 0),
    ('Genitofemoral nerve.r', 'genitofemoral_n', 'Genitofemoral nerve', 'nerve', 0),
    ('Iliohypogastric nerve.r', 'iliohypogastric_n', 'Iliohypogastric nerve', 'nerve', 0),
    ('Ilio-inguinal nerve.r', 'ilioinguinal_n', 'Ilioinguinal nerve', 'nerve', 0),
    ('Pudendal nerve.r', 'pudendal_n', 'Pudendal nerve', 'nerve', 0),
    ('Posterior femoral cutaneous nerve.r', 'post_fem_cut_n', 'Posterior femoral cutaneous nerve', 'nerve', 0),
    ('Nerve to piriformis muscle.r', 'n_piriformis', 'Nerve to piriformis', 'nerve', 0),
    ('Nerve to quadratus femoris muscle.r', 'nqf', 'Nerve to quadratus femoris', 'nerve', 0),
    ('Superior gluteal artery.r', 'sup_gluteal_a', 'Superior gluteal artery', 'artery', 0),
    ('Inferior gluteal artery.r', 'inf_gluteal_a', 'Inferior gluteal artery', 'artery', 0),
    ('Superior gluteal nerve.r', 'sup_gluteal_n', 'Superior gluteal nerve', 'nerve', 0),
    ('Median sacral artery', 'median_sacral_a', 'Median sacral artery', 'artery', 0),
]

SKIN_REGIONS = [
    'Lumbar region.r', 'Lumbar region.l',
    'Vertebral region.r', 'Vertebral region.l',
    'Sacral region.r', 'Sacral region.l',
    'Gluteal region.r', 'Gluteal region.l',
    'Anal region.r', 'Anal region.l',
    'Lateral region of abdomen.r', 'Lateral region of abdomen.l',
    'Hip region.r', 'Hip region.l',
]

PIN_NAMES = [
    'Posterior superior iliac spine.i',
    'Anterior superior iliac spine.i',
]
KEEP_X_PINS = ()

ATTACH_PREFIX = {
    'multifidus_r': ('Multifidus lumborum',),
    'multifidus_l': ('Multifidus lumborum',),
    'iliocostalis_r': ('Iliocostalis lumborum',),
    'iliocostalis_l': ('Iliocostalis lumborum',),
    'longissimus_r': ('Longissimus thoracis',),
    'longissimus_l': ('Longissimus thoracis',),
    'glut_max_r': ('Gluteus maximus',),
    'glut_max_l': ('Gluteus maximus',),
}

TENDON_CAP = {
    'longissimus_r': (0.015, 0.015),
    'longissimus_l': (0.015, 0.015),
    'psoas_r': (0.014, 0.014),
    'psoas_l': (0.014, 0.014),
}

DEFAULT_MIN_R = {'nerve': 0.0014, 'artery': 0.0014, 'vein': 0.0014}
MIN_R = {
    'cauda_equina': 0.0013,
    'ant_root_r': 0.0014, 'post_root_r': 0.0014,
    'ant_root_l': 0.0014, 'post_root_l': 0.0014,
    'spinal_drg_r': 0.0020, 'spinal_drg_l': 0.0020,
    'symp_trunk': 0.0014, 'symp_ganglia': 0.0016,
    'femoral_n': 0.0028, 'obturator_n': 0.0018, 'lfcn': 0.0015,
    'genitofemoral_n': 0.0014, 'iliohypogastric_n': 0.0014, 'ilioinguinal_n': 0.0014,
    'pudendal_n': 0.0015, 'post_fem_cut_n': 0.0015,
    'n_piriformis': 0.0014, 'nqf': 0.0014,
    'sciatic_n': 0.0038,
    'sup_gluteal_n': 0.0016,
    'sup_gluteal_a': 0.0017,
    'inf_gluteal_a': 0.0016,
    'median_sacral_a': 0.0015,
}

MAX_TRIS_OVERRIDE = {
    'skin': 6200,
    'sacrum': 4800,
    'coccyx': 1200,
    'ilium_r': 3600,
    'ilium_l': 3600,
    't12': 2200, 'l1': 2400, 'l2': 2400, 'l3': 2600, 'l4': 2800, 'l5': 2800,
    'disc_t12l1': 800, 'disc_l12': 900, 'disc_l23': 900,
    'disc_l34': 1000, 'disc_l45': 1000, 'disc_l5s1': 1000,
    'lig_flavum': 2200,
    'supraspinous_lig': 1400,
    'interspinous_lig': 1600,
    'post_si_lig': 1600, 'post_si_lig_l': 1400,
    'inteross_si_lig': 1500, 'inteross_si_lig_l': 1300,
    'ant_si_lig': 1400, 'ant_si_lig_l': 1200,
    'iliolumbar_lig': 1400, 'iliolumbar_lig_l': 1200,
    'sacrotuberous_lig': 1400, 'sacrotuberous_lig_l': 1200,
    'sacrospinous_lig': 1200, 'sacrospinous_lig_l': 1000,
    'sacrococcygeal_sym': 900,
    'sacrococcygeal_lig': 1600,
    'thecal_sac': 2400,
    'spinal_dura': 2400,
    'cauda_equina': 2200,
    'l2_medial_branch': 1400,
    'l3_medial_branch': 1400,
    'l4_medial_branch': 1400,
    'l5_dorsal_ramus': 1400,
    's1_s3_lat_branches': 1600,
    'spinal_drg_r': 1400, 'spinal_drg_l': 1400,
    'symp_trunk': 1400, 'symp_ganglia': 1200,
    'femoral_n': 1500, 'obturator_n': 1400, 'lfcn': 1300,
    'genitofemoral_n': 1200, 'iliohypogastric_n': 1300, 'ilioinguinal_n': 1200,
    'pudendal_n': 1300, 'post_fem_cut_n': 1300,
    'n_piriformis': 1100, 'nqf': 1200, 'inf_gluteal_a': 1200,
    'multifidus_r': 2400, 'multifidus_l': 2400,
    'iliocostalis_r': 2200, 'iliocostalis_l': 2200,
    'longissimus_r': 2200, 'longissimus_l': 2200,
    'quad_lumb_r': 1800, 'quad_lumb_l': 1800,
    'psoas_r': 1800, 'psoas_l': 1800,
    'glut_max_r': 2600, 'glut_max_l': 2400,
    'glut_med_r': 2200, 'glut_med_l': 2000,
    'piriformis_r': 1600, 'piriformis_l': 1400,
    'piriformis_fascia_r': 1200, 'piriformis_fascia_l': 1000,
    'tlf_post_r': 1600, 'tlf_post_l': 1600,
    'tlf_mid_r': 1400, 'tlf_mid_l': 1400,
    'sciatic_n': 1600,
    'sup_gluteal_a': 1200,
    'sup_gluteal_n': 1200,
    'median_sacral_a': 1000,
}


def LANDMARK_RULES(by_id, pins, cent):
    import numpy as np
    out = dict(pins)
    out['l3_sp'] = cent('l3', lambda v: v[:, 2] < v[:, 2].min() + 0.016)
    out['l4_sp'] = cent('l4', lambda v: v[:, 2] < v[:, 2].min() + 0.016)
    out['l5_sp'] = cent('l5', lambda v: v[:, 2] < v[:, 2].min() + 0.016)
    out['tuffier_line'] = cent('ilium_r', lambda v: v[:, 1] > v[:, 1].max() - 0.025)
    out['psis_r'] = cent('ilium_r', lambda v: (v[:, 2] < v[:, 2].min() + 0.025) & (v[:, 1] > -0.02))
    out['sacral_hiatus'] = cent('sacrum', lambda v: (v[:, 1] < v[:, 1].min() + 0.024) & (np.abs(v[:, 0]) < 0.022))
    out['coccyx_tip'] = cent('coccyx', lambda v: v[:, 1] < v[:, 1].min() + 0.012)
    return out
