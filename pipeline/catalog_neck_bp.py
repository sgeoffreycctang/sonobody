"""SonoBody Neck / Brachial Plexus / Shoulder structure catalog (Right side + midline neck/thorax)."""

from config import BLEND_PATH  # noqa: E402

# Generous upper-body ROI covering C3..T4, full midline thyroid/trachea/vertebrae, right BP, shoulder, axilla & proximal arm
Z_MIN = 1.18
Z_MAX = 1.60
X_MAX = 0.065
ORIGIN = [-0.085, 0.005, 1.410]  # Three.js podWorldOffset = [-0.085, 0.410, -0.005]

S = []


def add(src, sid, name, cat, sub=0):
    S.append((src, sid, name, cat, sub))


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
    ('Clavicle.r', 'clavicle', 'Clavicle', 'bone', 1),
    ('Scapula.r', 'scapula', 'Scapula', 'bone', 1),
    ('Humerus.r', 'humerus', 'Humerus', 'bone', 1),
    ('First rib.r', 'rib1', '1st rib', 'bone', 1),
    ('Second rib.r', 'rib2', '2nd rib', 'bone', 1),
    ('Third rib.r', 'rib3', '3rd rib', 'bone', 1),
    ('Fourth rib.r', 'rib4', '4th rib', 'bone', 0),
    ('Fifth rib.r', 'rib5', '5th rib', 'bone', 0),
    ('Costal cartilage of first rib.r', 'cc_rib1', '1st costal cartilage', 'cartilage', 0),
    ('Costal cartilage of second rib.r', 'cc_rib2', '2nd costal cartilage', 'cartilage', 0),
    ('Costal cartilage of third rib.r', 'cc_rib3', '3rd costal cartilage', 'cartilage', 0),
]:
    add(src, sid, name, cat, sub)

# ---------------- Glands, Airway, Lung & Lymph Nodes ----------------
for src, sid, name, cat, sub in [
    ('Thyroid gland', 'thyroid_gland', 'Thyroid gland', 'gland', 1),
    ('Trachea', 'trachea', 'Trachea', 'airway', 0),
    ('Oesophagus', 'esophagus', 'Esophagus', 'muscle', 0),
    ('Superior lobe of right lung', 'lung_sup', 'Right lung (superior lobe)', 'lung', 0),
    ('Middle lobe of right lung', 'lung_mid', 'Right lung (middle lobe)', 'lung', 0),
    ('Lateral superior jugular node.r', 'ln_jug_sup', 'Deep cervical lymph node', 'node', 1),
    ('Anterior inferior jugular nodes.r', 'ln_jug_inf', 'Jugular chain lymph nodes', 'node', 1),
    ('Inferior deep lateral cervical nodes.r', 'ln_cerv_deep', 'Deep cervical lymph nodes', 'node', 1),
    ('Superficial lateral cervical nodes.r', 'ln_cerv_sup', 'Superficial cervical nodes', 'node', 1),
    ('Supraclavicular nodes.r', 'ln_supraclav', 'Supraclavicular lymph nodes', 'node', 1),
    ('Pretracheal nodes.r', 'ln_pretrach', 'Pretracheal lymph nodes', 'node', 1),
    ('Central axillary nodes.r', 'ln_ax_cent', 'Axillary lymph nodes', 'node', 1),
]:
    add(src, sid, name, cat, sub)

# ---------------- Joint Capsules, Ligaments & Bursae ----------------
for src, sid, name, cat, sub in [
    ('Articular capsule of glenohumeral joint.r', 'gh_capsule', 'Glenohumeral capsule', 'capsule', 1),
    ('Superior glenohumeral ligament.r', 'sghl', 'Superior glenohumeral lig.', 'ligament', 0),
    ('Middle glenohumeral ligament.r', 'mghl', 'Middle glenohumeral lig.', 'ligament', 0),
    ('Inferior glenohumeral ligament.r', 'ighl', 'Inferior glenohumeral lig.', 'ligament', 0),
    ('Articular capsule of acromioclavicular joint.r', 'ac_capsule', 'AC joint capsule', 'capsule', 0),
    ('Acromioclavicular ligament.r', 'ac_lig', 'Acromioclavicular lig.', 'ligament', 0),
    ('Articular capsule of sternoclavicular joint.r', 'sc_capsule', 'SC joint capsule', 'capsule', 0),
    ('Costoclavicular ligament.r', 'cc_lig', 'Costoclavicular lig.', 'ligament', 0),
    ('Superior transverse scapular ligament.r', 'stsl', 'Sup. transverse scapular lig.', 'ligament', 1),
    ('Inferior transverse scapular ligament.r', 'itsl', 'Spinoglenoid lig.', 'ligament', 0),
    ('Subacromial bursa.r', 'subacromial_bursa', 'Subacromial bursa', 'bursa', 0),
    ('Subdeltoid bursa.r', 'subdeltoid_bursa', 'Subdeltoid bursa', 'bursa', 0),
]:
    add(src, sid, name, cat, sub)

# ---------------- Fasciae ----------------
for src, sid, name in [
    ('Superficial investing cervical fascia.r', 'inv_cerv_fascia', 'Investing cervical fascia'),
    ('Pectoral fascia.r', 'pec_fascia', 'Pectoral fascia'),
    ('Clavipectoral fascia.r', 'clavipect_fascia', 'Clavipectoral fascia'),
    ('Deltoid fascia.r', 'deltoid_fascia', 'Deltoid fascia'),
    ('Brachial fascia.r', 'brachial_fascia', 'Brachial fascia'),
]:
    add(src, sid, name, 'fascia', 0)

for src, sid, name in [
    ('Lateral intermuscular septum of arm.r', 'lat_im_septum_arm', 'Lateral intermuscular septum of arm'),
    ('Medial intermuscular septum of arm.r', 'med_im_septum_arm', 'Medial intermuscular septum of arm'),
]:
    add(src, sid, name, 'fascia', 1)

# ---------------- Muscles ----------------
for src, sid, name, sub in [
    ('Scalenus anterior muscle.r', 'scalenus_ant', 'Scalenus anterior', 1),
    ('Scalenus medius muscle.r', 'scalenus_med', 'Scalenus medius', 1),
    ('Scalenus posterior muscle.r', 'scalenus_post', 'Scalenus posterior', 1),
    ('Sternocleidomastoid muscle.r', 'scm', 'Sternocleidomastoid', 1),
    ('Omohyoid muscle.r', 'omohyoid', 'Omohyoid', 1),
    ('Sternohyoid muscle.r', 'sternohyoid', 'Sternohyoid', 1),
    ('Sternothyroid muscle.r', 'sternothyroid', 'Sternothyroid', 1),
    ('Thyrohyoid muscle.r', 'thyrohyoid', 'Thyrohyoid', 1),
    ('Longus colli muscle.r', 'longus_colli', 'Longus colli', 1),
    ('Longus capitis muscle.r', 'longus_cap', 'Longus capitis', 1),
    ('Semispinalis colli muscle.r', 'semispinalis_colli', 'Semispinalis colli', 0),
    ('Levator scapulae.r', 'levator_scap', 'Levator scapulae', 1),
    ('Platysma.r', 'platysma', 'Platysma', 0),
    ('Descending part of trapezius muscle.r', 'trapezius_desc', 'Trapezius (descending)', 0),
    ('Transverse part of trapezius muscle.r', 'trapezius_trans', 'Trapezius (transverse)', 0),
    ('Ascending part of trapezius muscle.r', 'trapezius_asc', 'Trapezius (ascending)', 0),
    ('Clavicular head of pectoralis major muscle.r', 'pec_maj_clav', 'Pectoralis major (clavicular)', 1),
    ('Sternocostal head of pectoralis major muscle.r', 'pec_maj_stern', 'Pectoralis major (sternocostal)', 0),
    ('Pectoralis minor muscle.r', 'pec_minor', 'Pectoralis minor', 1),
    ('Subclavius muscle.r', 'subclavius', 'Subclavius', 1),
    ('Serratus anterior muscle.r', 'serratus_ant', 'Serratus anterior', 0),
    ('Clavicular part of deltoid muscle.r', 'deltoid_clav', 'Deltoid (clavicular)', 0),
    ('Acromial part of deltoid muscle.r', 'deltoid_acrom', 'Deltoid (acromial)', 0),
    ('Scapular spinal part of deltoid muscle.r', 'deltoid_spin', 'Deltoid (spinal)', 0),
    ('Supraspinatus muscle.r', 'supraspinatus', 'Supraspinatus', 1),
    ('Infraspinatus muscle.r', 'infraspinatus', 'Infraspinatus', 0),
    ('Teres minor muscle.r', 'teres_minor', 'Teres minor', 0),
    ('Teres major muscle.r', 'teres_major', 'Teres major', 0),
    ('Subscapularis muscle.r', 'subscapularis', 'Subscapularis', 0),
    ('Coracobrachialis muscle.r', 'coracobrach', 'Coracobrachialis', 1),
    ('Short head of biceps brachii.r', 'biceps_sh', 'Biceps brachii (short head)', 1),
    ('Long head of biceps brachii.r', 'biceps_lh', 'Biceps brachii (long head)', 1),
    ('Long head of triceps brachii.r', 'triceps_lh', 'Triceps (long head)', 0),
    ('Lateral head of triceps brachii.r', 'triceps_lat', 'Triceps (lateral head)', 0),
    ('Medial head of triceps brachii.r', 'triceps_med', 'Triceps (medial head)', 0),
    ('Latissimus dorsi muscle.r', 'lat_dorsi', 'Latissimus dorsi', 0),
    ('External intercostal muscles.r', 'ext_intercostal', 'External intercostal m.', 0),
    ('Internal intercostal muscles.r', 'int_intercostal', 'Internal intercostal m.', 0),
]:
    add(src, sid, name, 'muscle', sub)

# ---------------- Arteries ----------------
for src, sid, name in [
    ('Right common carotid artery', 'cca', 'Common carotid artery'),
    ('Internal carotid artery.r', 'ica', 'Internal carotid artery'),
    ('External carotid artery.r', 'eca', 'External carotid artery'),
    ('Vertebral artery.r', 'vert_a', 'Vertebral artery'),
    ('Right subclavian artery', 'subclavian_a', 'Subclavian artery'),
    ('Thyrocervical trunk.r', 'thyrocerv_t', 'Thyrocervical trunk'),
    ('Inferior thyroid artery.r', 'inf_thyroid_a', 'Inferior thyroid artery'),
    ('Transverse cervical artery.r', 'trans_cerv_a', 'Transverse cervical artery'),
    ('(Deep branch of transverse cervical artery).r', 'trans_cerv_deep_a', 'Transverse cervical a. (deep / dorsal scapular br.)'),
    ('(Superficial branch of transverse cervical artery).r', 'trans_cerv_sup_a', 'Transverse cervical a. (superficial br.)'),
    ('Deep cervical artery.r', 'deep_cervical_a', 'Deep cervical artery'),
    ('Suprascapular artery.r', 'suprascap_a', 'Suprascapular artery'),
    ('Axillary artery.r', 'axillary_a', 'Axillary artery'),
    ('Thoraco-acromial artery.r', 'thoracoacrom_a', 'Thoracoacromial artery'),
    ('Pectoral branches of thoraco-acromial artery.r', 'taa_pec', 'Thoracoacromial a. (pec. br.)'),
    ('Lateral thoracic artery.r', 'lat_thor_a', 'Lateral thoracic artery'),
    ('Internal thoracic artery.r', 'int_thor_a', 'Internal thoracic artery'),
    ('Subscapular artery.r', 'subscapular_a', 'Subscapular artery'),
    ('Posterior circumflex humeral artery.r', 'pcha', 'Post. circumflex humeral a.'),
    ('Anterior circumflex humeral artery.r', 'acha', 'Ant. circumflex humeral a.'),
    ('Brachial artery.r', 'brachial_a', 'Brachial artery'),
    ('Deep brachial artery.r', 'prof_brach_a', 'Profunda brachii artery'),
]:
    add(src, sid, name, 'artery', 0)

# ---------------- Veins ----------------
for src, sid, name in [
    ('Internal jugular vein.r', 'ijv', 'Internal jugular vein'),
    ('External jugular vein.r', 'ejv', 'External jugular vein'),
    ('Anterior jugular vein.r', 'ajv', 'Anterior jugular vein'),
    ('Vertebral vein.r', 'vert_v', 'Vertebral vein'),
    ('Right subclavian vein', 'subclavian_v', 'Subclavian vein'),
    ('Right brachiocephalic vein', 'brachioceph_v', 'Brachiocephalic vein'),
    ('Suprascapular vein.r', 'suprascap_v', 'Suprascapular vein'),
    ('Axillary vein.r', 'axillary_v', 'Axillary vein'),
    ('Lateral thoracic vein.r', 'lat_thor_v', 'Lateral thoracic vein'),
    ('Internal thoracic veins.r', 'int_thor_v', 'Internal thoracic veins'),
    ('Subscapular vein.r', 'subscapular_v', 'Subscapular vein'),
    ('Anterior circumflex humeral vein.r', 'achv', 'Ant. circumflex humeral v.'),
    ('Posterior circumflex humeral vein.r', 'pchv', 'Post. circumflex humeral v.'),
    ('Brachial veins.r', 'brachial_v', 'Brachial veins'),
    ('Cephalic vein.r', 'cephalic_v', 'Cephalic vein'),
    ('Basilic vein.r', 'basilic_v', 'Basilic vein'),
]:
    add(src, sid, name, 'vein', 0)

# ---------------- Nerves ----------------
for src, sid, name in [
    ('Roots of brachial plexus.r', 'bp_roots', 'Brachial plexus roots (Z-Anat)'),
    ('Superior trunk of brachial plexus.r', 'bp_sup_trunk', 'Superior trunk'),
    ('Middle trunk of brachial plexus.r', 'bp_mid_trunk', 'Middle trunk'),
    ('Inferior trunk of brachial plexus.r', 'bp_inf_trunk', 'Inferior trunk'),
    ('Anterior division of superior trunk of brachial plexus.r', 'bp_ant_div_sup', 'Ant. division (sup. trunk)'),
    ('Anterior division of middle trunk of brachial plexus.r', 'bp_ant_div_mid', 'Ant. division (mid. trunk)'),
    ('Anterior division of inferior trunk of brachial plexus.r', 'bp_ant_div_inf', 'Ant. division (inf. trunk)'),
    ('Posterior division of superior trunk of brachial plexus.r', 'bp_post_div_sup', 'Post. division (sup. trunk)'),
    ('Posterior division of middle trunk of brachial plexus.r', 'bp_post_div_mid', 'Post. division (mid. trunk)'),
    ('Posterior division of inferior trunk of brachial plexus.r', 'bp_post_div_inf', 'Post. division (inf. trunk)'),
    ('Posterior cord of brachial plexus.r', 'bp_post_cord', 'Posterior cord'),
    ('Suprascapular nerve.r', 'suprascap_n', 'Suprascapular nerve'),
    ('Subclavian nerve.r', 'n_subclavius', 'Nerve to subclavius'),
    ('Dorsal scapular nerve.r', 'dorsal_scap_n', 'Dorsal scapular nerve'),
    ('Long thoracic nerve.r', 'long_thor_n', 'Long thoracic nerve'),
    ('Lateral pectoral nerve.r', 'lat_pec_n', 'Lateral pectoral nerve'),
    ('Medial pectoral nerve.r', 'med_pec_n', 'Medial pectoral nerve'),
    ('Superior subscapular nerve.r', 'sup_subscap_n', 'Sup. subscapular nerve'),
    ('Inferior subscapular nerve.r', 'inf_subscap_n', 'Inf. subscapular nerve'),
    ('Thoracodorsal nerve.r', 'thoracodorsal_n', 'Thoracodorsal nerve'),
    ('Axillary nerve.r', 'axillary_n', 'Axillary nerve'),
    ('Muscular branches of axillary nerve.r', 'axillary_musc_n', 'Axillary n. (muscular br.)'),
    ('Musculocutaneous nerve.r', 'mcn', 'Musculocutaneous nerve'),
    ('Median nerve.r', 'median_n', 'Median nerve'),
    ('Ulnar nerve.r', 'ulnar_n', 'Ulnar nerve'),
    ('Radial nerve.r', 'radial_n', 'Radial nerve'),
    ('Medial brachial cutaneous nerve.r', 'mbcn', 'Medial brachial cut. nerve'),
    ('Medial antebrachial cutaneous nerve.r', 'mabcn', 'Medial antebrachial cut. n.'),
    ('Vagus nerve (X).r', 'vagus_n', 'Vagus nerve (X)'),
    ('Accessory nerve (XI).r', 'accessory_n', 'Spinal accessory n. (XI)'),
    ('Sympathetic trunk.r', 'symp_trunk', 'Cervical sympathetic trunk'),
    ('Ganglia of sympathetic trunk.r', 'symp_ganglia', 'Cervical sympathetic ganglia'),
    ('Sympathetic nerves.r', 'symp_nerves', 'Cervicothoracic sympathetic branches'),
    ('Glossopharyngeal nerve (IX).r', 'glossophar_n', 'Glossopharyngeal nerve (IX)'),
    ('Hypoglossal nerve (XII).r', 'hypoglossal_n', 'Hypoglossal nerve (XII)'),
    ('Superior lateral brachial cutaneous nerve.r', 'sup_lat_brach_cut_n', 'Superior lateral brachial cutaneous nerve'),
    ('Inferior lateral brachial cutaneous nerve.r', 'inf_lat_brach_cut_n', 'Inferior lateral brachial cutaneous nerve'),
    ('Intercostal nerves.r', 'intercostal_n', 'Intercostal nerves'),
]:
    add(src, sid, name, 'nerve', 0)

SKIN_REGIONS = [
    'Carotid triangle.r', 'Muscular triangle.r', 'Submandibular triangle.r', 'Submental triangle.r',
    'Sternocleidomastoid region.r', 'Lateral region of neck.r', 'Posterior region of neck.r',
    'Greater supraclavicular fossa.r', 'Lesser supraclavicular fossa.r',
    'Presternal region.r', 'Infraclavicular fossa.r', 'Deltopectoral triangle.r',
    'Pectoral region.r', 'Mammary region.r', 'Inframammary region.r',
    'Deltoid region.r', 'Scapular region.r', 'Infrascapular region.r', 'Interscapular region.r',
    'Vertebral region.r', 'Lateral region of thorax.r',
    'Anterior region of arm.r', 'Posterior region of arm.r', 'Cubital fossa.r',
    'Mastoid region.r', 'Occipital region.r', 'Parotideomasseteric region.r',
    # slight contralateral strip for midline trachea/sternal probes
    'Presternal region.l', 'Muscular triangle.r', 'Sternocleidomastoid region.l',
]

PIN_NAMES = [
    'Acromion.i', 'Acromial angle.i', 'Coracoid process.i',
    'Scapular notch.i', 'Spinoglenoid notch.i', 'Spine of scapula.i', 'Supraspinous fossa.i',
    'Greater tubercle.i', 'Lesser tubercle.i', 'Intertubercular sulcus.i',
    'Sternal end.i', 'Acromial end.i', 'Body of clavicle.i',
]

ATTACH_PREFIX = {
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

MAX_TRIS_OVERRIDE = {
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
}
