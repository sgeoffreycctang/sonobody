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


# ---------------- Bones, Cartilage & Laryngeal/Spinal Ligaments ----------------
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
    ('Intervertebral disc C2-C3', 'disc_c23', 'C2–C3 disc', 'cartilage', 0),
    ('Intervertebral disc C3-C4', 'disc_c34', 'C3–C4 disc', 'cartilage', 0),
    ('Intervertebral disc C4-C5', 'disc_c45', 'C4–C5 disc', 'cartilage', 0),
    ('Intervertebral disc C5-C6', 'disc_c56', 'C5–C6 disc', 'cartilage', 0),
    ('Intervertebral disc C6-C7', 'disc_c67', 'C6–C7 disc', 'cartilage', 0),
    ('Intervertebral disc C7-T1', 'disc_c7t1', 'C7–T1 disc', 'cartilage', 0),
    ('Intervertebral disc T1-T2', 'disc_t12', 'T1–T2 disc', 'cartilage', 0),
    ('Intervertebral disc T2-T3', 'disc_t23', 'T2–T3 disc', 'cartilage', 0),
    ('Intervertebral disc T3-T4', 'disc_t34', 'T3–T4 disc', 'cartilage', 0),
    ('Hyoid bone', 'hyoid', 'Hyoid bone', 'bone', 1),
    ('Thyroid cartilage', 'thyroid_cart', 'Thyroid cartilage', 'cartilage', 1),
    ('Cricoid cartilage', 'cricoid_cart', 'Cricoid cartilage', 'cartilage', 1),
    ('Epiglottis', 'epiglottis', 'Epiglottis', 'cartilage', 0),
    ('Median cricothyroid ligament', 'cricothyroid_lig', 'Median cricothyroid lig.', 'ligament', 0),
    ('Nuchal ligament', 'nuchal_lig', 'Nuchal ligament', 'ligament', 0),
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

# ---------------- Glands, Airway, Oral Floor, Esophagus, Lungs & Lymph Nodes ----------------
add('Thyroid gland', 'thyroid_gland', 'Thyroid gland', 'gland', 1)
add('Superior parathyroid gland.r', 'parathyroid_sup_r', 'Superior parathyroid gland (R)', 'gland', 0)
add('Inferior parathyroid gland.r', 'parathyroid_inf_r', 'Inferior parathyroid gland (R)', 'gland', 0)
add('Superior parathyroid gland.l', 'parathyroid_sup_l', 'Superior parathyroid gland (L)', 'gland', 0)
add('Inferior parathyroid gland.l', 'parathyroid_inf_l', 'Inferior parathyroid gland (L)', 'gland', 0)
add('Trachea', 'trachea', 'Trachea', 'airway', 0)
add('Oropharynx', 'oropharynx', 'Oropharynx (airway)', 'airway', 0)
add('Laryngopharynx', 'laryngopharynx', 'Laryngopharynx (airway)', 'airway', 0)
add('Tongue', 'tongue', 'Tongue (body & intrinsic m.)', 'muscle', 0)
add('Oesophagus', 'esophagus', 'Esophagus', 'muscle', 0)
add('Superior lobe of right lung', 'lung_sup', 'Right lung (superior lobe)', 'lung', 0)
add('Middle lobe of right lung', 'lung_mid', 'Right lung (middle lobe)', 'lung', 0)
add('Superior lobe of left lung', 'lung_sup_l', 'Left lung (superior lobe)', 'lung', 0)
add('Inferior lobe of left lung', 'lung_inf_l', 'Left lung (inferior lobe)', 'lung', 0)
add('Paratracheal cervical nodes', 'ln_paratrach_cerv', 'Paratracheal cervical lymph nodes', 'node', 0)
add('Superficial anterior cervical nodes', 'ln_sup_ant_cerv', 'Sup. ant. cervical lymph nodes', 'node', 0)
add('Brachiocephalic nodes', 'ln_brachioceph', 'Brachiocephalic lymph nodes', 'node', 0)

for src_base, sid, name, cat, sub in [
    ('Submandibular gland', 'submand_gland', 'Submandibular gland', 'gland', 0),
    ('Sublingual gland', 'sublingual_gland', 'Sublingual gland', 'gland', 0),
    ('Submandibular duct', 'submand_duct', 'Submandibular duct', 'gland', 0),
]:
    add_pair(src_base, sid, name, cat, sub)

for src_base, sid, name in [
    ('Lateral superior jugular node', 'ln_jug_sup', 'Deep cervical lymph node'),
    ('Anterior inferior jugular nodes', 'ln_jug_inf', 'Jugular chain lymph nodes'),
    ('Inferior deep lateral cervical nodes', 'ln_cerv_deep', 'Deep cervical lymph nodes'),
    ('Superficial lateral cervical nodes', 'ln_cerv_sup', 'Superficial cervical nodes'),
    ('Supraclavicular nodes', 'ln_supraclav', 'Supraclavicular lymph nodes'),
    ('Pretracheal nodes', 'ln_pretrach', 'Pretracheal lymph nodes'),
    ('Central axillary nodes', 'ln_ax_cent', 'Axillary lymph nodes'),
    ('Jugulodigastric node', 'ln_jugulodigastric', 'Jugulodigastric lymph node'),
    ('Thyroid nodes', 'ln_thyroid', 'Thyroid lymph nodes'),
    ('Submandibular nodes', 'ln_submand', 'Submandibular lymph nodes'),
    ('Submental nodes', 'ln_submental', 'Submental lymph nodes'),
    ('Infraclavicular nodes', 'ln_infraclav', 'Infraclavicular lymph nodes'),
]:
    add_pair(src_base, sid, name, 'node', 1)

# ---------------- Joint Capsules, Labrum, Ligaments & Bursae ----------------
for src_base, sid, name, cat, sub in [
    ('Articular capsule of glenohumeral joint', 'gh_capsule', 'Glenohumeral capsule', 'capsule', 1),
    ('Glenoid labrum', 'glenoid_labrum', 'Glenoid labrum', 'labrum', 0),
    ('Superior glenohumeral ligament', 'sghl', 'Superior glenohumeral lig.', 'ligament', 0),
    ('Middle glenohumeral ligament', 'mghl', 'Middle glenohumeral lig.', 'ligament', 0),
    ('Inferior glenohumeral ligament', 'ighl', 'Inferior glenohumeral lig.', 'ligament', 0),
    ('Coracohumeral ligament', 'coracohumeral_lig', 'Coracohumeral ligament', 'ligament', 0),
    ('Transverse humeral ligament', 'transverse_humeral_lig', 'Transverse humeral ligament', 'ligament', 0),
    ('Articular capsule of acromioclavicular joint', 'ac_capsule', 'AC joint capsule', 'capsule', 0),
    ('Acromioclavicular ligament', 'ac_lig', 'Acromioclavicular lig.', 'ligament', 0),
    ('Articular disc of acromioclavicular joint', 'ac_disc', 'AC joint articular disc', 'cartilage', 0),
    ('Conoid ligament', 'conoid_lig', 'Conoid ligament', 'ligament', 0),
    ('Trapezoid ligament', 'trapezoid_lig', 'Trapezoid ligament', 'ligament', 0),
    ('Coraco-acromial ligament', 'coracoacromial_lig', 'Coracoacromial ligament', 'ligament', 0),
    ('Articular capsule of sternoclavicular joint', 'sc_capsule', 'SC joint capsule', 'capsule', 0),
    ('Anterior sternoclavicular ligament', 'sc_ant_lig', 'Ant. sternoclavicular lig.', 'ligament', 0),
    ('Posterior sternoclavicular ligament', 'sc_post_lig', 'Post. sternoclavicular lig.', 'ligament', 0),
    ('Interclavicular ligament', 'interclav_lig', 'Interclavicular ligament', 'ligament', 0),
    ('Articular disc of sternoclavicular joint', 'sc_disc', 'SC joint articular disc', 'cartilage', 0),
    ('Costoclavicular ligament', 'cc_lig', 'Costoclavicular lig.', 'ligament', 0),
    ('Superior transverse scapular ligament', 'stsl', 'Sup. transverse scapular lig.', 'ligament', 1),
    ('Inferior transverse scapular ligament', 'itsl', 'Spinoglenoid lig.', 'ligament', 0),
    ('Quadrangular membrane', 'quadrangular_mem', 'Quadrangular membrane', 'ligament', 0),
    ('Cricopharyngeal ligament', 'cricopharyn_lig', 'Cricopharyngeal ligament', 'ligament', 0),
    ('Stylohyoid ligament', 'stylohyoid_lig', 'Stylohyoid ligament', 'ligament', 0),
    ('Intermediate tendon of digastric muscle', 'digastric_tendon', 'Digastric intermediate tendon', 'ligament', 0),
    ('Subacromial bursa', 'subacromial_bursa', 'Subacromial bursa', 'bursa', 0),
    ('Subdeltoid bursa', 'subdeltoid_bursa', 'Subdeltoid bursa', 'bursa', 0),
    ('Coracobrachial bursa', 'coracobrach_bursa', 'Coracobrachial bursa', 'bursa', 0),
    ('Subcutaneous acromial bursa', 'subcut_acrom_bursa', 'Subcutaneous acromial bursa', 'bursa', 0),
    ('Subtendinous bursa of infraspinatus muscle', 'subtend_infra_bursa', 'Infraspinatus subtendinous bursa', 'bursa', 0),
    ('Subtendinous bursa of trapezius muscle', 'subtend_trap_bursa', 'Trapezius subtendinous bursa', 'bursa', 0),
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
add('Iliocostalis colli muscle.r', 'iliocostalis_colli', 'Iliocostalis colli', 'muscle', 0)
add('Iliocostalis colli muscle', 'iliocostalis_colli_l', 'Iliocostalis colli (L)', 'muscle', 0)

for src_base, sid, name, sub in [
    ('Scalenus anterior muscle', 'scalenus_ant', 'Scalenus anterior', 1),
    ('Scalenus medius muscle', 'scalenus_med', 'Scalenus medius', 1),
    ('Scalenus posterior muscle', 'scalenus_post', 'Scalenus posterior', 1),
    ('Sternocleidomastoid muscle', 'scm', 'Sternocleidomastoid', 1),
    ('Omohyoid muscle', 'omohyoid', 'Omohyoid', 1),
    ('Sternohyoid muscle', 'sternohyoid', 'Sternohyoid', 1),
    ('Sternothyroid muscle', 'sternothyroid', 'Sternothyroid', 1),
    ('Thyrohyoid muscle', 'thyrohyoid', 'Thyrohyoid', 1),
    ('Anterior belly of digastric muscle', 'digastric_ant', 'Digastric (anterior belly)', 0),
    ('Posterior belly of digastric muscle', 'digastric_post', 'Digastric (posterior belly)', 0),
    ('Mylohyoid muscle', 'mylohyoid', 'Mylohyoid', 0),
    ('Geniohyoid muscle', 'geniohyoid', 'Geniohyoid', 0),
    ('Stylohyoid muscle', 'stylohyoid', 'Stylohyoid', 0),
    ('Genioglossus muscle', 'genioglossus', 'Genioglossus', 0),
    ('Hyoglossus muscle', 'hyoglossus', 'Hyoglossus', 0),
    ('Superior pharyngeal constrictor', 'sup_pharyngeal_constrictor', 'Sup. pharyngeal constrictor', 0),
    ('Middle pharyngeal constrictor', 'mid_pharyngeal_constrictor', 'Mid. pharyngeal constrictor', 0),
    ('Inferior pharyngeal constrictor', 'inf_pharyngeal_constrictor', 'Inf. pharyngeal constrictor', 0),
    ('Palatopharyngeus muscle', 'palatopharyngeus', 'Palatopharyngeus', 0),
    ('Stylopharyngeus muscle', 'stylopharyngeus', 'Stylopharyngeus', 0),
    ('Lateral crico-arytenoid muscle', 'lat_cricoarytenoid_m', 'Lateral cricoarytenoid m.', 0),
    ('Posterior crico-arytenoid muscle', 'post_cricoarytenoid_m', 'Posterior cricoarytenoid m.', 0),
    ('Longus colli muscle', 'longus_colli', 'Longus colli', 1),
    ('Longus capitis muscle', 'longus_cap', 'Longus capitis', 1),
    ('Semispinalis colli muscle', 'semispinalis_colli', 'Semispinalis colli', 0),
    ('Longissimus colli muscle', 'longissimus_colli', 'Longissimus colli', 0),
    ('Spinalis colli muscle', 'spinalis_colli', 'Spinalis colli', 0),
    ('Spinalis capitis muscle', 'spinalis_cap', 'Spinalis capitis', 0),
    ('Splenius colli muscle', 'splenius_colli', 'Splenius colli', 0),
    ('Multifidus colli muscle', 'multifidus_colli', 'Multifidus colli', 0),
    ('Interspinales colli muscles', 'interspinales_colli', 'Interspinales colli', 0),
    ('Interspinales thoracis muscles', 'interspinales_thor', 'Interspinales thoracis', 0),
    ('Rotatores', 'rotatores_cerv', 'Rotatores colli/thoracis', 0),
    ('Serratus posterior superior muscle', 'serratus_post_sup', 'Serratus post. superior', 0),
    ('Levatores breves costarum', 'levatores_costarum_brev', 'Levatores costarum breves', 0),
    ('Levatores longi costarum', 'levatores_costarum_long', 'Levatores costarum longi', 0),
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
    ('Splenius capitis muscle', 'splenius_cap', 'Splenius capitis', 0),
    ('Longissimus capitis muscle', 'longissimus_cap', 'Longissimus capitis', 0),
    ('Obliquus inferior capitis muscle', 'obliquus_cap_inf', 'Obliquus capitis inferior', 0),
    ('Obliquus superior capitis muscle', 'obliquus_cap_sup', 'Obliquus capitis superior', 0),
    ('Rectus posterior major capitis muscle', 'rectus_cap_post_maj', 'Rectus capitis posterior major', 0),
    ('Rectus posterior minor capitis muscle', 'rectus_cap_post_min', 'Rectus capitis posterior minor', 0),
    ('Rectus lateralis capitis muscle', 'rectus_cap_lat', 'Rectus capitis lateralis', 0),
    ('Rectus anterior capitis muscle', 'rectus_cap_ant', 'Rectus capitis anterior', 0),
    ('Rhomboid minor muscle', 'rhomboid_min', 'Rhomboid minor', 0),
    ('Rhomboid major muscle', 'rhomboid_maj', 'Rhomboid major', 0),
    ('(Abdominal part of pectoralis major muscle)', 'pec_maj_abd', 'Pectoralis major (abdominal)', 0),
    ('Transversus thoracis muscle', 'transversus_thoracis', 'Transversus thoracis', 0),
    ('Innermost intercostal muscles', 'innermost_intercostal', 'Innermost intercostal m.', 0),
]:
    add_pair(src_base, sid, name, 'muscle', sub)

# Additional cranial/cervical boundary bones in ROI
add('Mandible', 'mandible', 'Mandible', 'bone', 0)
add('Occipital bone', 'occipital_bone', 'Occipital bone', 'bone', 0)
add_pair('Temporal bone', 'temporal_bone', 'Temporal bone', 'bone', 0)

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
    ('Ascending pharyngeal artery', 'asc_pharyngeal_a', 'Ascending pharyngeal artery'),
    ('Vertebral artery', 'vert_a', 'Vertebral artery'),
    ('Anterior spinal artery', 'ant_spinal_a', 'Anterior spinal artery'),
    ('Thyrocervical trunk', 'thyrocerv_t', 'Thyrocervical trunk'),
    ('Inferior thyroid artery', 'inf_thyroid_a', 'Inferior thyroid artery'),
    ('Transverse cervical artery', 'trans_cerv_a', 'Transverse cervical artery'),
    ('(Deep branch of transverse cervical artery)', 'trans_cerv_deep_a', 'Transverse cervical a. (deep / dorsal scapular br.)'),
    ('(Superficial branch of transverse cervical artery)', 'trans_cerv_sup_a', 'Transverse cervical a. (superficial br.)'),
    ('Costocervical trunk', 'costocervical_t', 'Costocervical trunk'),
    ('Deep cervical artery', 'deep_cervical_a', 'Deep cervical artery'),
    ('Supreme intercostal artery', 'supreme_intercostal_a', 'Supreme intercostal artery'),
    ('First posterior intercostal artery', 'post_intercostal_1_a', '1st posterior intercostal artery'),
    ('Second posterior intercostal artery', 'post_intercostal_2_a', '2nd posterior intercostal artery'),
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
    ('Superior thyroid vein', 'sup_thyroid_v', 'Superior thyroid vein'),
    ('Lingual vein', 'lingual_v', 'Lingual vein'),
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

# ---------------- Nerves & Cervical Spinal Meninges ----------------
add('Spinal dura', 'cervical_spinal_dura', 'Cervical spinal dura mater', 'meninges', 0)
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
    ('Spinal ganglion', 'cervical_drg', 'Cervical dorsal root ganglia'),
    ('Superior lateral brachial cutaneous nerve', 'sup_lat_brach_cut_n', 'Superior lateral brachial cutaneous nerve'),
    ('Inferior lateral brachial cutaneous nerve', 'inf_lat_brach_cut_n', 'Inferior lateral brachial cutaneous nerve'),
    ('Intercostal nerves', 'intercostal_n', 'Intercostal nerves'),
]:
    add_pair(src_base, sid, name, 'nerve', 0)

# ---------------- Composite Anatomical Groups (Larynx, Spinal Cord, Roots, Nuclei Pulposi) ----------------
GROUPS = [
    (['Arytenoid cartilage.r', 'Corniculate cartilage.r'], 'arytenoid_cart', 'Arytenoid & corniculate cartilages', 'cartilage', 0),
    (['Arytenoid cartilage.l', 'Corniculate cartilage.l'], 'arytenoid_cart_l', 'Arytenoid & corniculate cartilages (L)', 'cartilage', 0),
    (['Median thyrohyoid ligament', 'Lateral thyrohyoid ligament.r', 'Lateral thyrohyoid ligament.l'], 'thyrohyoid_lig', 'Thyrohyoid membrane & ligs.', 'ligament', 0),
    (['Oblique part of cricothyroid muscle.r', 'Straight part of cricothyroid muscle.r'], 'cricothyroid_m', 'Cricothyroid muscle', 'muscle', 0),
    (['Oblique part of cricothyroid muscle.l', 'Straight part of cricothyroid muscle.l'], 'cricothyroid_m_l', 'Cricothyroid muscle (L)', 'muscle', 0),
    (['External part of thyro-arytenoid muscle.r', 'Thyro-epiglottic part of thyro-arytenoid muscle.r'], 'thyroarytenoid_m', 'Thyroarytenoid (vocal fold) m.', 'muscle', 0),
    (['External part of thyro-arytenoid muscle.l', 'Thyro-epiglottic part of thyro-arytenoid muscle.l'], 'thyroarytenoid_m_l', 'Thyroarytenoid (vocal fold) m. (L)', 'muscle', 0),
    (['Transverse arytenoid muscle', 'Ary-epiglottic part of oblique arytenoid muscle.r', 'Ary-epiglottic part of oblique arytenoid muscle.l'], 'arytenoid_m', 'Arytenoid & aryepiglottic mm.', 'muscle', 0),
    (
        [
            'White matter of spinal cord', 'Anterior horn of spinal cord', 'Posterior horn of spinal cord',
            'Anterior corticospinal tract', 'Lateral corticospinal tract',
            'Anterior spinothalamic tract', 'Lateral spinothalamic tract',
            'Anterior spinocerebellar tract', 'Posterior spinocerebellar tract',
            'Gracile fasciculus', 'Cuneate fasciculus',
            'Anterior fasciculus proprius', 'Lateral fasciculus proprius', 'Posterior fasciculus proprius',
            'Rubrospinal tract', 'Spinotectal tract', 'Tectospinal tract',
            'Lateral reticulospinal tract', 'Medial reticulospinal tract', 'Central canal',
        ],
        'cervical_spinal_cord', 'Cervical spinal cord', 'brain', 0,
    ),
    (['Anterior root of spinal nerve.r', 'Posterior root of spinal nerve.r'], 'cervical_spinal_roots', 'Cervical spinal nerve roots', 'nerve', 0),
    (['Anterior root of spinal nerve.l', 'Posterior root of spinal nerve.l'], 'cervical_spinal_roots_l', 'Cervical spinal nerve roots (L)', 'nerve', 0),
    (
        [
            'Nucleus pulposus C2-C3', 'Nucleus pulposus C3-C4', 'Nucleus pulposus C4-C5', 'Nucleus pulposus C5-C6',
            'Nucleus pulposus C6-C7', 'Nucleus pulposus C7-T1', 'Nucleus pulposus T1-T2',
            'Nucleus pulposus T2-T3', 'Nucleus pulposus T3-T4',
        ],
        'cervical_nuclei_pulposi', 'Cervical/upper-thoracic nuclei pulposi', 'cartilage', 0,
    ),
    (['Anterior axillary nodes.r', 'Posterior axillary nodes.r', 'Lateral axillary nodes.r', 'Apical axillary nodes.r'], 'ln_axillary_grp', 'Axillary lymph nodes (all groups)', 'node', 0),
    (['Anterior axillary nodes.l', 'Posterior axillary nodes.l', 'Lateral axillary nodes.l', 'Apical axillary nodes.l'], 'ln_axillary_grp_l', 'Axillary lymph nodes (all groups L)', 'node', 0),
    (['Interpectoral nodes.r', 'Brachial nodes.r'], 'ln_interpect_brach', 'Interpectoral & brachial nodes', 'node', 0),
    (['Interpectoral nodes.l', 'Brachial nodes.l'], 'ln_interpect_brach_l', 'Interpectoral & brachial nodes (L)', 'node', 0),
]

add('Anterior longitudinal ligament', 'cerv_ant_long_lig', 'Anterior longitudinal ligament', 'ligament', 0)
add('Posterior longitudinal ligament', 'cerv_post_long_lig', 'Posterior longitudinal ligament', 'ligament', 0)
add('Supraspinous ligament', 'cerv_supraspinous_lig', 'Supraspinous ligament', 'ligament', 0)
add('Interspinous ligaments', 'cerv_interspinous_lig', 'Interspinous ligaments', 'ligament', 0)
add_pair('Circumflex scapular artery', 'circumflex_scap_a', 'Circumflex scapular artery', 'artery', 0)
add_pair('Circumflex scapular vein', 'circumflex_scap_v', 'Circumflex scapular vein', 'vein', 0)
add_pair('Subtendinous bursa of teres major muscle', 'subtend_teres_maj_bursa', 'Subtendinous bursa of teres major', 'bursa', 0)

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
    # Lean budgets for expanded v5.2 Head/Neck/Shoulder completeness
    'submand_gland': 700, 'sublingual_gland': 450, 'submand_duct': 450,
    'digastric_ant': 600, 'digastric_post': 600, 'digastric_tendon': 320,
    'mylohyoid': 750, 'geniohyoid': 550, 'stylohyoid': 500, 'stylohyoid_lig': 350,
    'genioglossus': 700, 'hyoglossus': 600,
    'sup_pharyngeal_constrictor': 750, 'mid_pharyngeal_constrictor': 700,
    'inf_pharyngeal_constrictor': 800, 'palatopharyngeus': 550, 'stylopharyngeus': 450,
    'arytenoid_cart': 380, 'quadrangular_mem': 360, 'cricopharyn_lig': 320,
    'cricothyroid_m': 450, 'thyroarytenoid_m': 500,
    'lat_cricoarytenoid_m': 360, 'post_cricoarytenoid_m': 400,
    'iliocostalis_colli': 700, 'longissimus_colli': 750, 'spinalis_colli': 600,
    'spinalis_cap': 700, 'splenius_colli': 750, 'multifidus_colli': 800,
    'interspinales_colli': 550, 'interspinales_thor': 450, 'rotatores_cerv': 750,
    'serratus_post_sup': 700, 'levatores_costarum_brev': 550, 'levatores_costarum_long': 550,
    'asc_pharyngeal_a': 550, 'sup_thyroid_a': 800, 'lingual_a': 800,
    'sup_thyroid_v': 650, 'lingual_v': 650, 'ant_spinal_a': 600,
    'costocervical_t': 500, 'supreme_intercostal_a': 550,
    'post_intercostal_1_a': 500, 'post_intercostal_2_a': 500,
    'cervical_spinal_roots': 1200, 'cervical_drg': 650,
    'ln_jugulodigastric': 320, 'ln_thyroid': 320, 'ln_submand': 400,
    'ln_submental': 360, 'ln_infraclav': 420,
    'glenoid_labrum': 650, 'conoid_lig': 360, 'trapezoid_lig': 360,
    'coracoacromial_lig': 420, 'coracohumeral_lig': 420, 'transverse_humeral_lig': 300,
    'sc_ant_lig': 320, 'sc_post_lig': 320, 'interclav_lig': 320,
    'sc_disc': 350, 'ac_disc': 320, 'coracobrach_bursa': 320,
    'subcut_acrom_bursa': 300, 'subtend_infra_bursa': 320, 'subtend_trap_bursa': 320,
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
    'disc_c23': 450, 'disc_t23': 450, 'disc_t34': 450,
    'epiglottis': 550, 'cricothyroid_lig': 360, 'thyrohyoid_lig': 550,
    'nuchal_lig': 750, 'arytenoid_m': 480,
    'tongue': 1200, 'oropharynx': 650, 'laryngopharynx': 650,
    'cervical_spinal_dura': 1400, 'cervical_spinal_cord': 1400,
    'cervical_nuclei_pulposi': 600,
    'ln_paratrach_cerv': 380, 'ln_sup_ant_cerv': 360, 'ln_brachioceph': 400,
    'ln_axillary_grp': 420, 'ln_axillary_grp_l': 420,
    'ln_interpect_brach': 360, 'ln_interpect_brach_l': 360,
    'cerv_ant_long_lig': 450, 'cerv_post_long_lig': 450,
    'cerv_supraspinous_lig': 400, 'cerv_interspinous_lig': 450,
    'circumflex_scap_a': 450, 'circumflex_scap_a_l': 450,
    'circumflex_scap_v': 450, 'circumflex_scap_v_l': 450,
    'subtend_teres_maj_bursa': 320, 'subtend_teres_maj_bursa_l': 320,
    'skin': 10000,
})
