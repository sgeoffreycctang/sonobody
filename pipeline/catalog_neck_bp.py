"""SonoBody v5.1 bilateral Neck / Brachial Plexus / Shoulder structure catalog (X=0)."""

from config import BLEND_PATH, POD_SPECS  # noqa: E402

# Generous bilateral upper-body ROI covering C1..T4, midline viscera, aortic arch, and bilateral BP + shoulders
ORIGIN = list(POD_SPECS['neck_bp']['origin_blender'])
Z_MIN = 1.18
Z_MAX = 1.60
X_MIN = -0.255
X_MAX = 0.255
Y_MIN = -0.180
Y_MAX = 0.180
KEEP_ALL_X_PINS = True
SKIN_SUB = 1

S = []
GROUPS = []


def add(src, sid, name, cat, sub=0):
    S.append((src, sid, name, cat, sub))


def add_pair(src_base, sid_base, name, cat, sub=0, src_right=None, src_left=None):
    r_src = src_right if src_right is not None else f'{src_base}.r'
    l_src = src_left if src_left is not None else f'{src_base}.l'
    add(r_src, sid_base, name, cat, sub)
    add(l_src, f'{sid_base}_l', f'{name} (L)', cat, sub)


# ---------------- Bones & Cartilage ----------------
for src, sid, name, cat, sub in [
    ('Atlas (C1)', 'c1', 'Atlas (C1)', 'bone', 1),
    ('Axis (C2)', 'c2', 'Axis (C2)', 'bone', 1),
    ('Vertebra C3', 'c3', 'C3 vertebra', 'bone', 2),
    ('Vertebra C4', 'c4', 'C4 vertebra', 'bone', 2),
    ('Vertebra C5', 'c5', 'C5 vertebra', 'bone', 2),
    ('Vertebra C6', 'c6', 'C6 vertebra', 'bone', 2),
    ('Vertebra C7', 'c7', 'C7 vertebra', 'bone', 2),
    ('Vertebra T1', 't1', 'T1 vertebra', 'bone', 2),
    ('Vertebra T2', 't2', 'T2 vertebra', 'bone', 1),
    ('Vertebra T3', 't3', 'T3 vertebra', 'bone', 1),
    ('Vertebra T4', 't4', 'T4 vertebra', 'bone', 1),
    ('Intervertebral disc C3-C4', 'disc_c34', 'C3–C4 disc', 'cartilage', 0),
    ('Intervertebral disc C4-C5', 'disc_c45', 'C4–C5 disc', 'cartilage', 0),
    ('Intervertebral disc C5-C6', 'disc_c56', 'C5–C6 disc', 'cartilage', 0),
    ('Intervertebral disc C6-C7', 'disc_c67', 'C6–C7 disc', 'cartilage', 0),
    ('Intervertebral disc C7-T1', 'disc_c7t1', 'C7–T1 disc', 'cartilage', 0),
    ('Intervertebral disc T1-T2', 'disc_t12', 'T1–T2 disc', 'cartilage', 0),
    ('Hyoid bone', 'hyoid', 'Hyoid bone', 'bone', 1),
    ('Thyroid cartilage', 'thyroid_cart', 'Thyroid cartilage', 'cartilage', 1),
    ('Cricoid cartilage', 'cricoid_cart', 'Cricoid cartilage', 'cartilage', 1),
    ('Manubrium of sternum', 'manubrium', 'Manubrium of sternum', 'bone', 1),
    ('Body of sternum', 'sternum_body', 'Body of sternum', 'bone', 0),
]:
    add(src, sid, name, cat, sub)

for src_base, sid, name, cat, sub in [
    ('Clavicle', 'clavicle', 'Clavicle', 'bone', 1),
    ('Scapula', 'scapula', 'Scapula', 'bone', 1),
    ('Humerus', 'humerus', 'Humerus', 'bone', 1),
    ('First rib', 'rib1', '1st rib', 'bone', 1),
    ('Second rib', 'rib2', '2nd rib', 'bone', 1),
    ('Third rib', 'rib3', '3rd rib', 'bone', 1),
    ('Fourth rib', 'rib4', '4th rib', 'bone', 0),
    ('Fifth rib', 'rib5', '5th rib', 'bone', 0),
    ('Costal cartilage of first rib', 'cc_rib1', '1st costal cartilage', 'cartilage', 0),
    ('Costal cartilage of second rib', 'cc_rib2', '2nd costal cartilage', 'cartilage', 0),
    ('Costal cartilage of third rib', 'cc_rib3', '3rd costal cartilage', 'cartilage', 0),
]:
    add_pair(src_base, sid, name, cat, sub)

# ---------------- Glands, Airway, Esophagus, Lungs & Lymph Nodes ----------------
add('Thyroid gland', 'thyroid_gland', 'Thyroid gland', 'gland', 1)
add('Superior parathyroid gland.r', 'parathyroid_sup_r', 'Superior parathyroid gland (R)', 'gland', 0)
add('Inferior parathyroid gland.r', 'parathyroid_inf_r', 'Inferior parathyroid gland (R)', 'gland', 0)
add('Superior parathyroid gland.l', 'parathyroid_sup_l', 'Superior parathyroid gland (L)', 'gland', 0)
add('Inferior parathyroid gland.l', 'parathyroid_inf_l', 'Inferior parathyroid gland (L)', 'gland', 0)
add('Trachea', 'trachea', 'Trachea', 'airway', 0)
add('Oesophagus', 'esophagus', 'Esophagus', 'muscle', 0)
add('Superior lobe of right lung', 'lung_sup', 'Right lung (superior lobe)', 'lung', 0)
add('Middle lobe of right lung', 'lung_mid', 'Right lung (middle lobe)', 'lung', 0)
add('Superior lobe of left lung', 'lung_sup_l', 'Left lung (superior lobe)', 'lung', 0)
add('Inferior lobe of left lung', 'lung_inf_l', 'Left lung (inferior lobe)', 'lung', 0)

for src_base, sid, name in [
    ('Lateral superior jugular node', 'ln_jug_sup', 'Deep cervical lymph node'),
    ('Anterior inferior jugular nodes', 'ln_jug_inf', 'Jugular chain lymph nodes'),
    ('Inferior deep lateral cervical nodes', 'ln_cerv_deep', 'Deep cervical lymph nodes'),
    ('Superficial lateral cervical nodes', 'ln_cerv_sup', 'Superficial cervical nodes'),
    ('Supraclavicular nodes', 'ln_supraclav', 'Supraclavicular lymph nodes'),
    ('Pretracheal nodes', 'ln_pretrach', 'Pretracheal lymph nodes'),
    ('Central axillary nodes', 'ln_ax_cent', 'Axillary lymph nodes'),
]:
    add_pair(src_base, sid, name, 'node', 1)

# ---------------- Joint Capsules, Ligaments & Bursae ----------------
for src_base, sid, name, cat, sub in [
    ('Articular capsule of glenohumeral joint', 'gh_capsule', 'Glenohumeral capsule', 'capsule', 1),
    ('Superior glenohumeral ligament', 'sghl', 'Superior glenohumeral lig.', 'ligament', 0),
    ('Middle glenohumeral ligament', 'mghl', 'Middle glenohumeral lig.', 'ligament', 0),
    ('Inferior glenohumeral ligament', 'ighl', 'Inferior glenohumeral lig.', 'ligament', 0),
    ('Articular capsule of acromioclavicular joint', 'ac_capsule', 'AC joint capsule', 'capsule', 0),
    ('Acromioclavicular ligament', 'ac_lig', 'Acromioclavicular lig.', 'ligament', 0),
    ('Articular capsule of sternoclavicular joint', 'sc_capsule', 'SC joint capsule', 'capsule', 0),
    ('Costoclavicular ligament', 'cc_lig', 'Costoclavicular lig.', 'ligament', 0),
    ('Superior transverse scapular ligament', 'stsl', 'Sup. transverse scapular lig.', 'ligament', 1),
    ('Inferior transverse scapular ligament', 'itsl', 'Spinoglenoid lig.', 'ligament', 0),
    ('Subacromial bursa', 'subacromial_bursa', 'Subacromial bursa', 'bursa', 0),
    ('Subdeltoid bursa', 'subdeltoid_bursa', 'Subdeltoid bursa', 'bursa', 0),
]:
    add_pair(src_base, sid, name, cat, sub)

# ---------------- Fasciae ----------------
for src_base, sid, name in [
    ('Superficial investing cervical fascia', 'inv_cerv_fascia', 'Investing cervical fascia'),
    ('Pectoral fascia', 'pec_fascia', 'Pectoral fascia'),
    ('Clavipectoral fascia', 'clavipect_fascia', 'Clavipectoral fascia'),
    ('Deltoid fascia', 'deltoid_fascia', 'Deltoid fascia'),
    ('Brachial fascia', 'brachial_fascia', 'Brachial fascia'),
]:
    add_pair(src_base, sid, name, 'fascia', 0)

for src_base, sid, name in [
    ('Lateral intermuscular septum of arm', 'lat_im_septum_arm', 'Lateral intermuscular septum of arm'),
    ('Medial intermuscular septum of arm', 'med_im_septum_arm', 'Medial intermuscular septum of arm'),
]:
    add_pair(src_base, sid, name, 'fascia', 1)

# ---------------- Muscles ----------------
for src_base, sid, name, sub in [
    ('Scalenus anterior muscle', 'scalenus_ant', 'Scalenus anterior', 1),
    ('Scalenus medius muscle', 'scalenus_med', 'Scalenus medius', 1),
    ('Scalenus posterior muscle', 'scalenus_post', 'Scalenus posterior', 1),
    ('Sternocleidomastoid muscle', 'scm', 'Sternocleidomastoid', 1),
    ('Omohyoid muscle', 'omohyoid', 'Omohyoid', 1),
    ('Sternohyoid muscle', 'sternohyoid', 'Sternohyoid', 1),
    ('Sternothyroid muscle', 'sternothyroid', 'Sternothyroid', 1),
    ('Thyrohyoid muscle', 'thyrohyoid', 'Thyrohyoid', 1),
    ('Longus colli muscle', 'longus_colli', 'Longus colli', 1),
    ('Longus capitis muscle', 'longus_cap', 'Longus capitis', 1),
    ('Semispinalis colli muscle', 'semispinalis_colli', 'Semispinalis colli', 0),
    ('Levator scapulae', 'levator_scap', 'Levator scapulae', 1),
    ('Platysma', 'platysma', 'Platysma', 0),
    ('Descending part of trapezius muscle', 'trapezius_desc', 'Trapezius (descending)', 0),
    ('Transverse part of trapezius muscle', 'trapezius_trans', 'Trapezius (transverse)', 0),
    ('Ascending part of trapezius muscle', 'trapezius_asc', 'Trapezius (ascending)', 0),
    ('Clavicular head of pectoralis major muscle', 'pec_maj_clav', 'Pectoralis major (clavicular)', 1),
    ('Sternocostal head of pectoralis major muscle', 'pec_maj_stern', 'Pectoralis major (sternocostal)', 0),
    ('Pectoralis minor muscle', 'pec_minor', 'Pectoralis minor', 1),
    ('Subclavius muscle', 'subclavius', 'Subclavius', 1),
    ('Serratus anterior muscle', 'serratus_ant', 'Serratus anterior', 0),
    ('Clavicular part of deltoid muscle', 'deltoid_clav', 'Deltoid (clavicular)', 0),
    ('Acromial part of deltoid muscle', 'deltoid_acrom', 'Deltoid (acromial)', 0),
    ('Scapular spinal part of deltoid muscle', 'deltoid_spin', 'Deltoid (spinal)', 0),
    ('Supraspinatus muscle', 'supraspinatus', 'Supraspinatus', 1),
    ('Infraspinatus muscle', 'infraspinatus', 'Infraspinatus', 0),
    ('Teres minor muscle', 'teres_minor', 'Teres minor', 0),
    ('Teres major muscle', 'teres_major', 'Teres major', 0),
    ('Subscapularis muscle', 'subscapularis', 'Subscapularis', 0),
    ('Coracobrachialis muscle', 'coracobrach', 'Coracobrachialis', 1),
    ('Short head of biceps brachii', 'biceps_sh', 'Biceps brachii (short head)', 1),
    ('Long head of biceps brachii', 'biceps_lh', 'Biceps brachii (long head)', 1),
    ('Long head of triceps brachii', 'triceps_lh', 'Triceps (long head)', 0),
    ('Lateral head of triceps brachii', 'triceps_lat', 'Triceps (lateral head)', 0),
    ('Medial head of triceps brachii', 'triceps_med', 'Triceps (medial head)', 0),
    ('Latissimus dorsi muscle', 'lat_dorsi', 'Latissimus dorsi', 0),
    ('External intercostal muscles', 'ext_intercostal', 'External intercostal m.', 0),
    ('Internal intercostal muscles', 'int_intercostal', 'Internal intercostal m.', 0),
]:
    add_pair(src_base, sid, name, 'muscle', sub)

# ---------------- Asymmetric Mediastinal & Bilateral Arteries ----------------
add('Aortic arch', 'aortic_arch', 'Aortic arch', 'artery', 0)
add('Brachiocephalic trunk', 'brachiocephalic_trunk', 'Brachiocephalic trunk', 'artery', 0)
add_pair('', 'cca', 'Common carotid artery', 'artery', 0,
         src_right='Right common carotid artery', src_left='Left common carotid artery')
add_pair('', 'subclavian_a', 'Subclavian artery', 'artery', 0,
         src_right='Right subclavian artery', src_left='Left subclavian artery')
for src_base, sid, name in [
    ('Internal carotid artery', 'ica', 'Internal carotid artery'),
    ('External carotid artery', 'eca', 'External carotid artery'),
    ('Vertebral artery', 'vert_a', 'Vertebral artery'),
    ('Thyrocervical trunk', 'thyrocerv_t', 'Thyrocervical trunk'),
    ('Inferior thyroid artery', 'inf_thyroid_a', 'Inferior thyroid artery'),
    ('Transverse cervical artery', 'trans_cerv_a', 'Transverse cervical artery'),
    ('(Deep branch of transverse cervical artery)', 'trans_cerv_deep_a', 'Transverse cervical a. (deep / dorsal scapular br.)'),
    ('(Superficial branch of transverse cervical artery)', 'trans_cerv_sup_a', 'Transverse cervical a. (superficial br.)'),
    ('Deep cervical artery', 'deep_cervical_a', 'Deep cervical artery'),
    ('Suprascapular artery', 'suprascap_a', 'Suprascapular artery'),
    ('Axillary artery', 'axillary_a', 'Axillary artery'),
    ('Thoraco-acromial artery', 'thoracoacrom_a', 'Thoracoacromial artery'),
    ('Pectoral branches of thoraco-acromial artery', 'taa_pec', 'Thoracoacromial a. (pec. br.)'),
    ('Lateral thoracic artery', 'lat_thor_a', 'Lateral thoracic artery'),
    ('Internal thoracic artery', 'int_thor_a', 'Internal thoracic artery'),
    ('Subscapular artery', 'subscapular_a', 'Subscapular artery'),
    ('Posterior circumflex humeral artery', 'pcha', 'Post. circumflex humeral a.'),
    ('Anterior circumflex humeral artery', 'acha', 'Ant. circumflex humeral a.'),
    ('Brachial artery', 'brachial_a', 'Brachial artery'),
    ('Deep brachial artery', 'prof_brach_a', 'Profunda brachii artery'),
]:
    add_pair(src_base, sid, name, 'artery', 0)

# ---------------- Veins ----------------
add('Superior vena cava', 'svc', 'Superior vena cava', 'vein', 0)
add_pair('', 'subclavian_v', 'Subclavian vein', 'vein', 0,
         src_right='Right subclavian vein', src_left='Left subclavian vein')
add_pair('', 'brachioceph_v', 'Brachiocephalic vein', 'vein', 0,
         src_right='Right brachiocephalic vein', src_left='Left brachiocephalic vein')
for src_base, sid, name in [
    ('Internal jugular vein', 'ijv', 'Internal jugular vein'),
    ('External jugular vein', 'ejv', 'External jugular vein'),
    ('Anterior jugular vein', 'ajv', 'Anterior jugular vein'),
    ('Vertebral vein', 'vert_v', 'Vertebral vein'),
    ('Suprascapular vein', 'suprascap_v', 'Suprascapular vein'),
    ('Axillary vein', 'axillary_v', 'Axillary vein'),
    ('Lateral thoracic vein', 'lat_thor_v', 'Lateral thoracic vein'),
    ('Internal thoracic veins', 'int_thor_v', 'Internal thoracic veins'),
    ('Subscapular vein', 'subscapular_v', 'Subscapular vein'),
    ('Anterior circumflex humeral vein', 'achv', 'Ant. circumflex humeral v.'),
    ('Posterior circumflex humeral vein', 'pchv', 'Post. circumflex humeral v.'),
    ('Brachial veins', 'brachial_v', 'Brachial veins'),
    ('Cephalic vein', 'cephalic_v', 'Cephalic vein'),
    ('Basilic vein', 'basilic_v', 'Basilic vein'),
]:
    add_pair(src_base, sid, name, 'vein', 0)

# ---------------- Nerves ----------------
for src_base, sid, name in [
    ('Roots of brachial plexus', 'bp_roots', 'Brachial plexus roots (Z-Anat)'),
    ('Superior trunk of brachial plexus', 'bp_sup_trunk', 'Superior trunk'),
    ('Middle trunk of brachial plexus', 'bp_mid_trunk', 'Middle trunk'),
    ('Inferior trunk of brachial plexus', 'bp_inf_trunk', 'Inferior trunk'),
    ('Anterior division of superior trunk of brachial plexus', 'bp_ant_div_sup', 'Ant. division (sup. trunk)'),
    ('Anterior division of middle trunk of brachial plexus', 'bp_ant_div_mid', 'Ant. division (mid. trunk)'),
    ('Anterior division of inferior trunk of brachial plexus', 'bp_ant_div_inf', 'Ant. division (inf. trunk)'),
    ('Posterior division of superior trunk of brachial plexus', 'bp_post_div_sup', 'Post. division (sup. trunk)'),
    ('Posterior division of middle trunk of brachial plexus', 'bp_post_div_mid', 'Post. division (mid. trunk)'),
    ('Posterior division of inferior trunk of brachial plexus', 'bp_post_div_inf', 'Post. division (inf. trunk)'),
    ('Posterior cord of brachial plexus', 'bp_post_cord', 'Posterior cord'),
    ('Suprascapular nerve', 'suprascap_n', 'Suprascapular nerve'),
    ('Subclavian nerve', 'n_subclavius', 'Nerve to subclavius'),
    ('Dorsal scapular nerve', 'dorsal_scap_n', 'Dorsal scapular nerve'),
    ('Long thoracic nerve', 'long_thor_n', 'Long thoracic nerve'),
    ('Lateral pectoral nerve', 'lat_pec_n', 'Lateral pectoral nerve'),
    ('Medial pectoral nerve', 'med_pec_n', 'Medial pectoral nerve'),
    ('Superior subscapular nerve', 'sup_subscap_n', 'Sup. subscapular nerve'),
    ('Inferior subscapular nerve', 'inf_subscap_n', 'Inf. subscapular nerve'),
    ('Thoracodorsal nerve', 'thoracodorsal_n', 'Thoracodorsal nerve'),
    ('Axillary nerve', 'axillary_n', 'Axillary nerve'),
    ('Muscular branches of axillary nerve', 'axillary_musc_n', 'Axillary n. (muscular br.)'),
    ('Musculocutaneous nerve', 'mcn', 'Musculocutaneous nerve'),
    ('Median nerve', 'median_n', 'Median nerve'),
    ('Ulnar nerve', 'ulnar_n', 'Ulnar nerve'),
    ('Radial nerve', 'radial_n', 'Radial nerve'),
    ('Medial brachial cutaneous nerve', 'mbcn', 'Medial brachial cut. nerve'),
    ('Medial antebrachial cutaneous nerve', 'mabcn', 'Medial antebrachial cut. n.'),
    ('Vagus nerve (X)', 'vagus_n', 'Vagus nerve (X)'),
    ('Accessory nerve (XI)', 'accessory_n', 'Spinal accessory n. (XI)'),
    ('Sympathetic trunk', 'symp_trunk', 'Cervical sympathetic trunk'),
    ('Ganglia of sympathetic trunk', 'symp_ganglia', 'Cervical sympathetic ganglia'),
    ('Sympathetic nerves', 'symp_nerves', 'Cervicothoracic sympathetic branches'),
    ('Glossopharyngeal nerve (IX)', 'glossophar_n', 'Glossopharyngeal nerve (IX)'),
    ('Hypoglossal nerve (XII)', 'hypoglossal_n', 'Hypoglossal nerve (XII)'),
    ('Superior lateral brachial cutaneous nerve', 'sup_lat_brach_cut_n', 'Superior lateral brachial cutaneous nerve'),
    ('Inferior lateral brachial cutaneous nerve', 'inf_lat_brach_cut_n', 'Inferior lateral brachial cutaneous nerve'),
    ('Intercostal nerves', 'intercostal_n', 'Intercostal nerves'),
]:
    add_pair(src_base, sid, name, 'nerve', 0)

_SKIN_BASES = [
    'Carotid triangle', 'Muscular triangle', 'Submandibular triangle', 'Submental triangle',
    'Sternocleidomastoid region', 'Lateral region of neck', 'Posterior region of neck',
    'Greater supraclavicular fossa', 'Lesser supraclavicular fossa',
    'Presternal region', 'Infraclavicular fossa', 'Deltopectoral triangle',
    'Pectoral region', 'Mammary region', 'Inframammary region',
    'Deltoid region', 'Scapular region', 'Infrascapular region', 'Interscapular region',
    'Vertebral region', 'Lateral region of thorax',
    'Anterior region of arm', 'Posterior region of arm', 'Cubital fossa',
    'Mastoid region', 'Occipital region', 'Parotideomasseteric region',
]
SKIN_REGIONS = [f'{b}.{side}' for b in _SKIN_BASES for side in ('r', 'l')]

PIN_NAMES = [
    'Acromion.i', 'Acromial angle.i', 'Coracoid process.i',
    'Scapular notch.i', 'Spinoglenoid notch.i', 'Spine of scapula.i', 'Supraspinous fossa.i',
    'Greater tubercle.i', 'Lesser tubercle.i', 'Intertubercular sulcus.i',
    'Sternal end.i', 'Acromial end.i', 'Body of clavicle.i',
]

_BASE_ATTACH_PREFIX = {
    'scalenus_ant': ['Scalenus anterior muscle.o', 'Scalenus anterior muscle.e'],
    'scalenus_med': ['Scalenus medius muscle.o', 'Scalenus medius muscle.e'],
    'scalenus_post': ['Scalenus posterior muscle.e'],
    'scm': ['Sternocleidomastoid muscle.o', 'Sternocleidomastoid muscle.e'],
    'omohyoid': ['Omohyoid muscle.o', 'Omohyoid muscle.e'],
    'pec_maj_clav': ['Clavicular head of pectoralis major muscle.e'],
    'pec_minor': ['Pectoralis minor muscle.o', 'Pectoralis minor muscle.e'],
    'subclavius': ['Subclavius muscle.o', 'Subclavius muscle.e'],
    'supraspinatus': ['Supraspinatus muscle.o', 'Supraspinatus muscle.e'],
    'infraspinatus': ['Infraspinatus muscle.o', 'Infraspinatus muscle.e'],
    'subscapularis': ['Subscapularis muscle.o', 'Subscapularis muscle.e'],
    'coracobrach': ['Coracobrachialis muscle.o', 'Coracobrachialis muscle.e'],
    'biceps_sh': ['Short head of biceps brachii.o', 'Biceps brachii muscle.e'],
    'biceps_lh': ['Long head of biceps brachii.o', 'Biceps brachii muscle.e'],
}
ATTACH_PREFIX = dict(_BASE_ATTACH_PREFIX)
for _k, _v in _BASE_ATTACH_PREFIX.items():
    ATTACH_PREFIX[f'{_k}_l'] = list(_v)

_BASE_MAX_TRIS = {
    'symp_ganglia': 1200,
    'glossophar_n': 1200,
    'hypoglossal_n': 1200,
    'sup_lat_brach_cut_n': 1200,
    'inf_lat_brach_cut_n': 1100,
    'axillary_musc_n': 1100,
    'symp_nerves': 1800,
    'trans_cerv_deep_a': 1400,
    'trans_cerv_sup_a': 1200,
    'deep_cervical_a': 1200,
    'subscapular_a': 1100,
    'subscapular_v': 1200,
    'achv': 1200,
    'lat_im_septum_arm': 1400,
    'med_im_septum_arm': 1400,
    'semispinalis_colli': 1800,
    'bp_c8': 1400,
    'bp_t1': 1400,
    'rec_laryngeal_n': 1200,
    'parietal_pleura': 3200,
    'prevert_fascia': 2600,
    'lung_sup': 4500,
}
MAX_TRIS_OVERRIDE = dict(_BASE_MAX_TRIS)
for _k, _v in _BASE_MAX_TRIS.items():
    MAX_TRIS_OVERRIDE[f'{_k}_l'] = _v
MAX_TRIS_OVERRIDE.update({
    'lung_inf_l': 4200,
    'aortic_arch': 1600,
    'brachiocephalic_trunk': 1200,
    'svc': 1400,
    'parathyroid_sup_r': 700,
    'parathyroid_inf_r': 700,
    'parathyroid_sup_l': 700,
    'parathyroid_inf_l': 700,
    'skin': 10000,
})
