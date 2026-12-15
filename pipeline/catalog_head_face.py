"""Head & Craniofacial pod (GON, SON, ION, Mental, Maxillary V2/PPF, TMJ/ATN, Parotid, Submandibular) — Right side."""
from config import BLEND_PATH  # noqa: E402
ORIGIN = [-0.015, 0.000, 1.565]
Z_MIN, Z_MAX = 1.42, 1.73
X_MIN, X_MAX = -0.14, 0.12
Y_MIN, Y_MAX = -0.16, 0.15
SKIN_SUB = 0

S = [
    # Skull, Facial Bones, Hyoid & Upper Cervical Vertebrae
    ('Mandible', 'mandible', 'Mandible', 'bone', 0),
    ('Maxilla.r', 'maxilla', 'Maxilla', 'bone', 0),
    ('Zygomatic bone.r', 'zygomatic_bone', 'Zygomatic bone / arch', 'bone', 0),
    ('Frontal bone', 'frontal_bone', 'Frontal bone', 'bone', 0),
    ('Sphenoid bone', 'sphenoid_bone', 'Sphenoid bone', 'bone', 0),
    ('Temporal bone.r', 'temporal_bone', 'Temporal bone', 'bone', 0),
    ('Occipital bone', 'occipital_bone', 'Occipital bone', 'bone', 0),
    ('Parietal bone.r', 'parietal_bone', 'Parietal bone', 'bone', 0),
    ('Nasal bone.r', 'nasal_bone', 'Nasal bone', 'bone', 0),
    ('Hyoid bone', 'hyoid_bone', 'Hyoid bone', 'bone', 0),
    ('Atlas (C1)', 'c1_atlas', 'Atlas (C1)', 'bone', 0),
    ('Axis (C2)', 'c2_axis', 'Axis (C2)', 'bone', 0),
    ('Vertebra C3', 'c3_vert', 'C3 vertebra', 'bone', 0),

    # TMJ & Salivary Glands
    ('Articular capsule of temporomandibular joint.r', 'tmj_capsule', 'TMJ articular capsule', 'capsule', 0),
    ('Articular disc of temporomandibular joint.r', 'tmj_disc', 'TMJ articular disc', 'cartilage', 0),
    ('Parotid gland.r', 'parotid_gland', 'Parotid gland', 'gland', 0),
    ('Parotid duct.r', 'parotid_duct', 'Parotid duct (Stensen)', 'gland', 0),
    ('Submandibular gland.r', 'submand_gland', 'Submandibular gland', 'gland', 0),
    ('Sublingual gland.r', 'sublingual_gland', 'Sublingual gland', 'gland', 0),

    # Masticatory, Suboccipital, Cervical, Suprahyoid & Facial Expression Muscles
    ('Superficial part of masseter.r', 'masseter_sup', 'Masseter (superficial)', 'muscle', 1),
    ('Deep part of masseter.r', 'masseter_deep', 'Masseter (deep)', 'muscle', 1),
    ('Temporalis muscle.r', 'temporalis', 'Temporalis', 'muscle', 1),
    ('Superior head of lateral pterygoid muscle.r', 'lat_pterygoid_sup', 'Lateral pterygoid (sup. head)', 'muscle', 0),
    ('Inferior head of lateral pterygoid muscle.r', 'lat_pterygoid_inf', 'Lateral pterygoid (inf. head)', 'muscle', 1),
    ('Medial pterygoid muscle.r', 'med_pterygoid', 'Medial pterygoid', 'muscle', 1),
    ('Sternocleidomastoid muscle.r', 'scm', 'Sternocleidomastoid', 'muscle', 1),
    ('Descending part of trapezius muscle.r', 'trapezius_desc', 'Trapezius (descending)', 'muscle', 0),
    ('Splenius capitis muscle.r', 'splenius_cap', 'Splenius capitis', 'muscle', 0),
    ('Semispinalis colli muscle.r', 'semispinalis_colli', 'Semispinalis colli', 'muscle', 0),
    ('Obliquus inferior capitis muscle.r', 'obliquus_inf_cap', 'Obliquus capitis inferior', 'muscle', 0),
    ('Obliquus superior capitis muscle.r', 'obliquus_sup_cap', 'Obliquus capitis superior', 'muscle', 0),
    ('Rectus posterior major capitis muscle.r', 'rectus_cap_post_maj', 'Rectus capitis post. major', 'muscle', 0),
    ('Rectus posterior minor capitis muscle.r', 'rectus_cap_post_min', 'Rectus capitis post. minor', 'muscle', 0),
    ('Anterior belly of digastric muscle.r', 'digastric_ant', 'Digastric (anterior belly)', 'muscle', 0),
    ('Posterior belly of digastric muscle.r', 'digastric_post', 'Digastric (posterior belly)', 'muscle', 0),
    ('Mylohyoid muscle.r', 'mylohyoid', 'Mylohyoid', 'muscle', 0),
    ('Frontalis muscle.r', 'frontalis', 'Frontalis', 'muscle', 0),
    ('Orbital part of orbicularis oculi.r', 'orbicularis_oculi', 'Orbicularis oculi', 'muscle', 0),
    ('Orbicularis oris muscle.r', 'orbicularis_oris', 'Orbicularis oris', 'muscle', 0),
    ('Zygomaticus major muscle.r', 'zygomaticus_maj', 'Zygomaticus major', 'muscle', 0),
    ('Zygomaticus minor muscle.r', 'zygomaticus_min', 'Zygomaticus minor', 'muscle', 0),
    ('Levator labii superioris.r', 'levator_labii_sup', 'Levator labii superioris', 'muscle', 0),
    ('Levator nasolabialis.r', 'levator_labii_alae', 'Levator labii sup. alaeque nasi', 'muscle', 0),
    ('Platysma.r', 'platysma', 'Platysma', 'muscle', 0),

    # Fasciae & Aponeuroses
    ('Epicranial aponeurosis.r', 'epicranial_aponeurosis', 'Epicranial aponeurosis (galea)', 'fascia', 0),
    ('Masseteric fascia.r', 'masseteric_fascia', 'Masseteric fascia', 'fascia', 0),
    ('Superficial layer of temporal fascia.r', 'temp_fascia_sup', 'Temporal fascia (superficial)', 'fascia', 0),
    ('Superficial investing cervical fascia.r', 'inv_cerv_fascia', 'Investing cervical fascia', 'fascia', 0),

    # Vessels
    ('External carotid artery.r', 'eca', 'External carotid artery', 'artery', 0),
    ('Internal carotid artery.r', 'ica', 'Internal carotid artery', 'artery', 0),
    ('Facial artery.r', 'facial_a', 'Facial artery', 'artery', 0),
    ('Transverse facial artery.r', 'trans_facial_a', 'Transverse facial artery', 'artery', 0),
    ('Angular artery.r', 'angular_a', 'Angular artery', 'artery', 0),
    ('Submental artery.r', 'submental_a', 'Submental artery', 'artery', 0),
    ('Maxillary artery.r', 'maxillary_a', 'Maxillary artery', 'artery', 0),
    ('Superficial temporal artery.r', 'sup_temp_a', 'Superficial temporal artery', 'artery', 0),
    ('Occipital artery.r', 'occipital_a', 'Occipital artery', 'artery', 0),
    ('Infra-orbital artery.r', 'infraorbital_a', 'Infraorbital artery', 'artery', 0),
    ('Supra-orbital artery.r', 'supraorbital_a', 'Supraorbital artery', 'artery', 0),
    ('Supratrochlear artery.r', 'supratrochlear_a', 'Supratrochlear artery', 'artery', 0),
    ('Retromandibular vein.r', 'retromandibular_v', 'Retromandibular vein', 'vein', 0),
    ('Anterior division of retromandibular vein.r', 'retromandibular_ant_v', 'Retromandibular vein (ant. div.)', 'vein', 0),
    ('Posterior division of retromandibular vein.r', 'retromandibular_post_v', 'Retromandibular vein (post. div.)', 'vein', 0),
    ('Common facial vein.r', 'common_facial_v', 'Common facial vein', 'vein', 0),
    ('Facial vein.r', 'facial_v', 'Facial vein', 'vein', 0),
    ('Angular vein.r', 'angular_v', 'Angular vein', 'vein', 0),
    ('Submental vein.r', 'submental_v', 'Submental vein', 'vein', 0),
    ('External jugular vein.r', 'ejv', 'External jugular vein', 'vein', 0),
    ('Superficial temporal veins.r', 'sup_temp_v', 'Superficial temporal vein', 'vein', 0),
    ('Occipital vein.r', 'occipital_v', 'Occipital vein', 'vein', 0),

    # Cranial & Cervical Nerves
    ('Facial nerve (VII).r', 'facial_n', 'Facial nerve (VII)', 'nerve', 0),
    ('Trigeminal nerve (V).r', 'trigeminal_n', 'Trigeminal nerve (V)', 'nerve', 0),
    ('Ophthalmic nerve.r', 'ophthalmic_n', 'Ophthalmic nerve (V1)', 'nerve', 0),
    ('Maxillary nerve.r', 'maxillary_n', 'Maxillary nerve (V2)', 'nerve', 0),
    ('Anterior division of mandibular nerve.r', 'mandibular_ant_n', 'Mandibular nerve (V3 ant.)', 'nerve', 0),
    ('Posterior division of mandibular nerve.r', 'mandibular_post_n', 'Mandibular nerve (V3 post.)', 'nerve', 0),
    ('Inferior alveolar nerve.r', 'inf_alveolar_n', 'Inferior alveolar nerve', 'nerve', 0),
    ('Nerve to mylohyoid muscle.r', 'mylohyoid_n', 'Nerve to mylohyoid', 'nerve', 0),
    ('Lingual nerve.r', 'lingual_n', 'Lingual nerve', 'nerve', 0),
    ('Mental nerve.r', 'mental_n', 'Mental nerve', 'nerve', 0),
    ('Buccal nerve.r', 'buccal_n', 'Buccal nerve', 'nerve', 0),
]

SKIN_REGIONS = [
    'Frontal region.r', 'Parietal region.r', 'Occipital region.r',
    'Temporal region.r', 'Auricular region.r', 'Mastoid region.r',
    'Orbital region.r', 'Infra-orbital region.r', 'Buccal region.r',
    'Parotideomasseteric region.r', 'Zygomatic region.r', 'Nasal region.r',
    'Oral region.r', 'Mental region.r',
    'Sternocleidomastoid region.r', 'Lateral region of neck.r', 'Posterior region of neck.r',
    'Submandibular triangle.r', 'Carotid triangle.r', 'Submental triangle.r', 'Muscular triangle.r',
]

PIN_NAMES = [
    'Mastoid process.i',
]
KEEP_X_PINS = ()

ATTACH_PREFIX = {
    'masseter_sup': ('Masseter.o', 'Masseter.e'),
    'masseter_deep': ('Masseter.o', 'Masseter.e'),
    'temporalis': ('Temporalis muscle.o', 'Temporalis muscle.e'),
    'lat_pterygoid_inf': ('Lateral pterygoid muscle.o', 'Lateral pterygoid muscle.e'),
    'med_pterygoid': ('Medial pterygoid muscle.o', 'Medial pterygoid muscle.e'),
    'scm': ('Sternocleidomastoid muscle.o', 'Sternocleidomastoid muscle.e'),
}

TENDON_CAP = {
    'temporalis': (0.010, 0.014),
    'masseter_sup': (0.010, 0.010),
    'scm': (0.012, 0.014),
}

# Source curve radii preserved without blanket floors (see pipeline/reviewed_calibre_profiles.json)

MAX_TRIS_OVERRIDE = {
    'skin': 6500,
    'mandible': 3800,
    'maxilla': 3000,
    'zygomatic_bone': 2000,
    'frontal_bone': 3200,
    'sphenoid_bone': 3400,
    'temporal_bone': 3200,
    'occipital_bone': 3200,
    'parietal_bone': 2400,
    'nasal_bone': 900,
    'hyoid_bone': 1200,
    'c1_atlas': 2200,
    'c2_axis': 2200,
    'c3_vert': 2000,
    'tmj_capsule': 1400,
    'tmj_disc': 1000,
    'parotid_gland': 1800,
    'parotid_duct': 900,
    'submand_gland': 1600,
    'sublingual_gland': 1200,
    'masseter_sup': 2000,
    'masseter_deep': 1800,
    'temporalis': 2000,
    'lat_pterygoid_sup': 1400,
    'lat_pterygoid_inf': 1600,
    'med_pterygoid': 1800,
    'scm': 2000,
    'trapezius_desc': 1800,
    'splenius_cap': 1800,
    'semispinalis_cap': 2200,
    'semispinalis_colli': 1600,
    'obliquus_inf_cap': 1600,
    'obliquus_sup_cap': 1400,
    'rectus_cap_post_maj': 1400,
    'rectus_cap_post_min': 1200,
    'digastric_ant': 1200,
    'digastric_post': 1200,
    'mylohyoid': 1400,
    'frontalis': 1200,
    'orbicularis_oculi': 1200,
    'orbicularis_oris': 1200,
    'zygomaticus_maj': 1000,
    'zygomaticus_min': 1000,
    'levator_labii_sup': 1000,
    'levator_labii_alae': 1000,
    'platysma': 1400,
    'epicranial_aponeurosis': 1800,
    'masseteric_fascia': 1600,
    'temp_fascia_sup': 1600,
    'deep_temp_fascia': 1600,
    'inv_cerv_fascia': 1600,
    'suboccipital_fascia': 1500,
    'smas_fascia': 1800,
    'eca': 1400, 'ica': 1400, 'facial_a': 1400, 'trans_facial_a': 1100,
    'angular_a': 1100, 'submental_a': 1000, 'maxillary_a': 1500,
    'sup_temp_a': 1300, 'occipital_a': 1500,
    'infraorbital_a': 1000, 'supraorbital_a': 1000, 'supratrochlear_a': 1000,
    'retromandibular_v': 1300, 'retromandibular_ant_v': 900, 'retromandibular_post_v': 900,
    'common_facial_v': 900, 'facial_v': 1400, 'angular_v': 1100, 'submental_v': 1000,
    'ejv': 1400, 'sup_temp_v': 1200, 'occipital_v': 1200,
    'facial_n': 1400, 'trigeminal_n': 1400, 'ophthalmic_n': 1200, 'maxillary_n': 1300,
    'mandibular_ant_n': 1200, 'mandibular_post_n': 1200, 'inf_alveolar_n': 1200,
    'mylohyoid_n': 1000, 'lingual_n': 1100, 'mental_n': 1000, 'buccal_n': 1000,
    'supraorbital_n': 1000, 'supratrochlear_n': 1000, 'infraorbital_n': 1000,
    'auriculotemporal_n': 1000, 'greater_occipital_n': 1300, 'third_occipital_n': 1000,
    'lesser_occipital_n': 1000, 'great_auricular_n': 1000,
}


def LANDMARK_RULES(by_id, pins, cent):
    import numpy as np
    out = dict(pins)
    out['supraorbital_notch'] = cent('supraorbital_a', lambda v: v[:, 2] < v[:, 2].max() - 0.008)
    out['infraorbital_foramen'] = cent('infraorbital_a')
    out['mental_foramen'] = cent('mental_n')
    out['tmj_condyle'] = cent('tmj_capsule')
    out['maxillary_ppf'] = cent('maxillary_n')
    out['parotid_center'] = cent('parotid_gland')
    out['submand_center'] = cent('submand_gland')
    out['occiput_c2'] = cent('obliquus_inf_cap')
    return out
