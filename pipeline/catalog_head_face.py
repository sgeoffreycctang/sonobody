"""Head & Craniofacial pod (bilateral cranial vault, brain, orbits, scalp, face & suboccipital GON)."""
from config import BLEND_PATH, POD_SPECS  # noqa: E402

ORIGIN = list(POD_SPECS['head_face']['origin_blender'])
X_MIN, X_MAX = -0.145, 0.145
Y_MIN, Y_MAX = -0.175, 0.135
Z_MIN, Z_MAX = 1.435, 1.740
SKIN_SUB = 0
KEEP_ALL_X_PINS = True
KEEP_X_PINS = ('Mastoid process.i',)

S = [
    # Skull, Facial Bones, Hyoid & Upper Cervical Vertebrae (midline + bilateral .r/.l)
    ('Mandible', 'mandible', 'Mandible', 'bone', 0),
    ('Maxilla.r', 'maxilla', 'Maxilla (R)', 'bone', 0),
    ('Maxilla.l', 'maxilla_l', 'Maxilla (L)', 'bone', 0),
    ('Zygomatic bone.r', 'zygomatic_bone', 'Zygomatic bone / arch (R)', 'bone', 0),
    ('Zygomatic bone.l', 'zygomatic_bone_l', 'Zygomatic bone / arch (L)', 'bone', 0),
    ('Frontal bone', 'frontal_bone', 'Frontal bone', 'bone', 0),
    ('Sphenoid bone', 'sphenoid_bone', 'Sphenoid bone', 'bone', 0),
    ('Ethmoid bone', 'ethmoid_bone', 'Ethmoid bone', 'bone', 0),
    ('Lacrimal bone.r', 'lacrimal_bone', 'Lacrimal bone (R)', 'bone', 0),
    ('Lacrimal bone.l', 'lacrimal_bone_l', 'Lacrimal bone (L)', 'bone', 0),
    ('Palatine bone.r', 'palatine_bone', 'Palatine bone (R)', 'bone', 0),
    ('Palatine bone.l', 'palatine_bone_l', 'Palatine bone (L)', 'bone', 0),
    ('Temporal bone.r', 'temporal_bone', 'Temporal bone (R)', 'bone', 0),
    ('Temporal bone.l', 'temporal_bone_l', 'Temporal bone (L)', 'bone', 0),
    ('Occipital bone', 'occipital_bone', 'Occipital bone', 'bone', 0),
    ('Parietal bone.r', 'parietal_bone', 'Parietal bone (R)', 'bone', 0),
    ('Parietal bone.l', 'parietal_bone_l', 'Parietal bone (L)', 'bone', 0),
    ('Nasal bone.r', 'nasal_bone', 'Nasal bone (R)', 'bone', 0),
    ('Nasal bone.l', 'nasal_bone_l', 'Nasal bone (L)', 'bone', 0),
    ('Vomer', 'vomer', 'Vomer', 'bone', 0),
    ('Hyoid bone', 'hyoid_bone', 'Hyoid bone', 'bone', 0),
    ('Atlas (C1)', 'c1_atlas', 'Atlas (C1)', 'bone', 0),
    ('Axis (C2)', 'c2_axis', 'Axis (C2)', 'bone', 0),
    ('Vertebra C3', 'c3_vert', 'C3 vertebra', 'bone', 0),
    ('Vertebra C4', 'c4_vert', 'C4 vertebra', 'bone', 0),
    ('Vertebra C5', 'c5_vert', 'C5 vertebra', 'bone', 0),
    ('Intervertebral disc C2-C3', 'disc_c23', 'C2–C3 disc', 'cartilage', 0),
    ('Intervertebral disc C3-C4', 'disc_c34', 'C3–C4 disc', 'cartilage', 0),
    ('Intervertebral disc C4-C5', 'disc_c45', 'C4–C5 disc', 'cartilage', 0),

    # TMJ, Salivary & Lacrimal Glands (bilateral)
    ('Articular capsule of temporomandibular joint.r', 'tmj_capsule', 'TMJ articular capsule (R)', 'capsule', 0),
    ('Articular capsule of temporomandibular joint.l', 'tmj_capsule_l', 'TMJ articular capsule (L)', 'capsule', 0),
    ('Articular disc of temporomandibular joint.r', 'tmj_disc', 'TMJ articular disc (R)', 'cartilage', 0),
    ('Articular disc of temporomandibular joint.l', 'tmj_disc_l', 'TMJ articular disc (L)', 'cartilage', 0),
    ('Parotid gland.r', 'parotid_gland', 'Parotid gland (R)', 'gland', 0),
    ('Parotid gland.l', 'parotid_gland_l', 'Parotid gland (L)', 'gland', 0),
    ('Parotid duct.r', 'parotid_duct', 'Parotid duct (Stensen R)', 'gland', 0),
    ('Parotid duct.l', 'parotid_duct_l', 'Parotid duct (Stensen L)', 'gland', 0),
    ('Submandibular gland.r', 'submand_gland', 'Submandibular gland (R)', 'gland', 0),
    ('Submandibular gland.l', 'submand_gland_l', 'Submandibular gland (L)', 'gland', 0),
    ('Sublingual gland.r', 'sublingual_gland', 'Sublingual gland (R)', 'gland', 0),
    ('Sublingual gland.l', 'sublingual_gland_l', 'Sublingual gland (L)', 'gland', 0),
    ('Lacrimal gland.r', 'lacrimal_gland_r', 'Lacrimal gland (R)', 'gland', 0),
    ('Lacrimal gland.l', 'lacrimal_gland_l', 'Lacrimal gland (L)', 'gland', 0),

    # Masticatory, Scalp, Suboccipital, Cervical, Suprahyoid & Facial Expression Muscles (bilateral)
    ('Superficial part of masseter.r', 'masseter_sup', 'Masseter (superficial R)', 'muscle', 1),
    ('Superficial part of masseter.l', 'masseter_sup_l', 'Masseter (superficial L)', 'muscle', 1),
    ('Deep part of masseter.r', 'masseter_deep', 'Masseter (deep R)', 'muscle', 1),
    ('Deep part of masseter.l', 'masseter_deep_l', 'Masseter (deep L)', 'muscle', 1),
    ('Temporalis muscle.r', 'temporalis', 'Temporalis (R)', 'muscle', 1),
    ('Temporalis muscle.l', 'temporalis_l', 'Temporalis (L)', 'muscle', 1),
    ('Superior head of lateral pterygoid muscle.r', 'lat_pterygoid_sup', 'Lateral pterygoid (sup. head R)', 'muscle', 0),
    ('Superior head of lateral pterygoid muscle.l', 'lat_pterygoid_sup_l', 'Lateral pterygoid (sup. head L)', 'muscle', 0),
    ('Inferior head of lateral pterygoid muscle.r', 'lat_pterygoid_inf', 'Lateral pterygoid (inf. head R)', 'muscle', 1),
    ('Inferior head of lateral pterygoid muscle.l', 'lat_pterygoid_inf_l', 'Lateral pterygoid (inf. head L)', 'muscle', 1),
    ('Medial pterygoid muscle.r', 'med_pterygoid', 'Medial pterygoid (R)', 'muscle', 1),
    ('Medial pterygoid muscle.l', 'med_pterygoid_l', 'Medial pterygoid (L)', 'muscle', 1),
    ('Bucinator.r', 'buccinator', 'Buccinator (R)', 'muscle', 0),
    ('Bucinator.l', 'buccinator_l', 'Buccinator (L)', 'muscle', 0),
    ('Sternocleidomastoid muscle.r', 'scm', 'Sternocleidomastoid (R)', 'muscle', 1),
    ('Sternocleidomastoid muscle.l', 'scm_l', 'Sternocleidomastoid (L)', 'muscle', 1),
    ('Descending part of trapezius muscle.r', 'trapezius_desc', 'Trapezius (descending R)', 'muscle', 0),
    ('Descending part of trapezius muscle.l', 'trapezius_desc_l', 'Trapezius (descending L)', 'muscle', 0),
    ('Splenius capitis muscle.r', 'splenius_cap', 'Splenius capitis (R)', 'muscle', 0),
    ('Splenius capitis muscle.l', 'splenius_cap_l', 'Splenius capitis (L)', 'muscle', 0),
    ('Semispinalis colli muscle.r', 'semispinalis_colli', 'Semispinalis colli (R)', 'muscle', 0),
    ('Semispinalis colli muscle.l', 'semispinalis_colli_l', 'Semispinalis colli (L)', 'muscle', 0),
    ('Longissimus capitis muscle.r', 'longissimus_cap', 'Longissimus capitis (R)', 'muscle', 0),
    ('Longissimus capitis muscle.l', 'longissimus_cap_l', 'Longissimus capitis (L)', 'muscle', 0),
    ('Obliquus inferior capitis muscle.r', 'obliquus_inf_cap', 'Obliquus capitis inferior (R)', 'muscle', 0),
    ('Obliquus inferior capitis muscle.l', 'obliquus_inf_cap_l', 'Obliquus capitis inferior (L)', 'muscle', 0),
    ('Obliquus superior capitis muscle.r', 'obliquus_sup_cap', 'Obliquus capitis superior (R)', 'muscle', 0),
    ('Obliquus superior capitis muscle.l', 'obliquus_sup_cap_l', 'Obliquus capitis superior (L)', 'muscle', 0),
    ('Rectus posterior major capitis muscle.r', 'rectus_cap_post_maj', 'Rectus capitis post. major (R)', 'muscle', 0),
    ('Rectus posterior major capitis muscle.l', 'rectus_cap_post_maj_l', 'Rectus capitis post. major (L)', 'muscle', 0),
    ('Rectus posterior minor capitis muscle.r', 'rectus_cap_post_min', 'Rectus capitis post. minor (R)', 'muscle', 0),
    ('Rectus posterior minor capitis muscle.l', 'rectus_cap_post_min_l', 'Rectus capitis post. minor (L)', 'muscle', 0),
    ('Anterior belly of digastric muscle.r', 'digastric_ant', 'Digastric (anterior belly R)', 'muscle', 0),
    ('Anterior belly of digastric muscle.l', 'digastric_ant_l', 'Digastric (anterior belly L)', 'muscle', 0),
    ('Posterior belly of digastric muscle.r', 'digastric_post', 'Digastric (posterior belly R)', 'muscle', 0),
    ('Posterior belly of digastric muscle.l', 'digastric_post_l', 'Digastric (posterior belly L)', 'muscle', 0),
    ('Mylohyoid muscle.r', 'mylohyoid', 'Mylohyoid (R)', 'muscle', 0),
    ('Mylohyoid muscle.l', 'mylohyoid_l', 'Mylohyoid (L)', 'muscle', 0),
    ('Frontalis muscle.r', 'frontalis', 'Frontalis (R)', 'muscle', 0),
    ('Frontalis muscle.l', 'frontalis_l', 'Frontalis (L)', 'muscle', 0),
    ('Occipitalis muscle.r', 'occipitalis', 'Occipitalis (R)', 'muscle', 0),
    ('Occipitalis muscle.l', 'occipitalis_l', 'Occipitalis (L)', 'muscle', 0),
    ('Temporoparietalis muscle.r', 'temporoparietalis', 'Temporoparietalis (R)', 'muscle', 0),
    ('Temporoparietalis muscle.l', 'temporoparietalis_l', 'Temporoparietalis (L)', 'muscle', 0),
    ('Orbital part of orbicularis oculi.r', 'orbicularis_oculi', 'Orbicularis oculi (R)', 'muscle', 0),
    ('Orbital part of orbicularis oculi.l', 'orbicularis_oculi_l', 'Orbicularis oculi (L)', 'muscle', 0),
    ('Orbicularis oris muscle.r', 'orbicularis_oris', 'Orbicularis oris (R)', 'muscle', 0),
    ('Orbicularis oris muscle.l', 'orbicularis_oris_l', 'Orbicularis oris (L)', 'muscle', 0),
    ('Zygomaticus major muscle.r', 'zygomaticus_maj', 'Zygomaticus major (R)', 'muscle', 0),
    ('Zygomaticus major muscle.l', 'zygomaticus_maj_l', 'Zygomaticus major (L)', 'muscle', 0),
    ('Zygomaticus minor muscle.r', 'zygomaticus_min', 'Zygomaticus minor (R)', 'muscle', 0),
    ('Zygomaticus minor muscle.l', 'zygomaticus_min_l', 'Zygomaticus minor (L)', 'muscle', 0),
    ('Levator labii superioris.r', 'levator_labii_sup', 'Levator labii superioris (R)', 'muscle', 0),
    ('Levator labii superioris.l', 'levator_labii_sup_l', 'Levator labii superioris (L)', 'muscle', 0),
    ('Levator nasolabialis.r', 'levator_labii_alae', 'Levator labii sup. alaeque nasi (R)', 'muscle', 0),
    ('Levator nasolabialis.l', 'levator_labii_alae_l', 'Levator labii sup. alaeque nasi (L)', 'muscle', 0),
    ('Platysma.r', 'platysma', 'Platysma (R)', 'muscle', 0),
    ('Platysma.l', 'platysma_l', 'Platysma (L)', 'muscle', 0),

    # Fasciae & Meninges (single-object entries; bilateral galea/tentorium are in GROUPS)
    ('Masseteric fascia.r', 'masseteric_fascia', 'Masseteric fascia (R)', 'fascia', 0),
    ('Masseteric fascia.l', 'masseteric_fascia_l', 'Masseteric fascia (L)', 'fascia', 0),
    ('Superficial layer of temporal fascia.r', 'temp_fascia_sup', 'Temporal fascia (superficial R)', 'fascia', 0),
    ('Superficial layer of temporal fascia.l', 'temp_fascia_sup_l', 'Temporal fascia (superficial L)', 'fascia', 0),
    ('Superficial investing cervical fascia.r', 'inv_cerv_fascia', 'Investing cervical fascia (R)', 'fascia', 0),
    ('Superficial investing cervical fascia.l', 'inv_cerv_fascia_l', 'Investing cervical fascia (L)', 'fascia', 0),
    ('Falx cerebri', 'falx_cerebri', 'Falx cerebri', 'meninges', 0),

    # Intracranial Brain Structures (single-object entries; composite groups in GROUPS)
    ('White matter of telencephalon.r', 'brain_white_matter_r', 'Cerebral white matter (R)', 'brain', 0),
    ('White matter of telencephalon.l', 'brain_white_matter_l', 'Cerebral white matter (L)', 'brain', 0),
    ('Corpus callosum', 'corpus_callosum', 'Corpus callosum', 'brain', 0),

    # Extracranial Vessels & Dural Venous Sinuses (bilateral + midline)
    ('External carotid artery.r', 'eca', 'External carotid artery (R)', 'artery', 0),
    ('External carotid artery.l', 'eca_l', 'External carotid artery (L)', 'artery', 0),
    ('Internal carotid artery.r', 'ica', 'Internal carotid artery (R)', 'artery', 0),
    ('Internal carotid artery.l', 'ica_l', 'Internal carotid artery (L)', 'artery', 0),
    ('Facial artery.r', 'facial_a', 'Facial artery (R)', 'artery', 0),
    ('Facial artery.l', 'facial_a_l', 'Facial artery (L)', 'artery', 0),
    ('Transverse facial artery.r', 'trans_facial_a', 'Transverse facial artery (R)', 'artery', 0),
    ('Transverse facial artery.l', 'trans_facial_a_l', 'Transverse facial artery (L)', 'artery', 0),
    ('Angular artery.r', 'angular_a', 'Angular artery (R)', 'artery', 0),
    ('Angular artery.l', 'angular_a_l', 'Angular artery (L)', 'artery', 0),
    ('Submental artery.r', 'submental_a', 'Submental artery (R)', 'artery', 0),
    ('Submental artery.l', 'submental_a_l', 'Submental artery (L)', 'artery', 0),
    ('Maxillary artery.r', 'maxillary_a', 'Maxillary artery (R)', 'artery', 0),
    ('Maxillary artery.l', 'maxillary_a_l', 'Maxillary artery (L)', 'artery', 0),
    ('Superficial temporal artery.r', 'sup_temp_a', 'Superficial temporal artery (R)', 'artery', 0),
    ('Superficial temporal artery.l', 'sup_temp_a_l', 'Superficial temporal artery (L)', 'artery', 0),
    ('Occipital artery.r', 'occipital_a', 'Occipital artery (R)', 'artery', 0),
    ('Occipital artery.l', 'occipital_a_l', 'Occipital artery (L)', 'artery', 0),
    ('Infra-orbital artery.r', 'infraorbital_a', 'Infraorbital artery (R)', 'artery', 0),
    ('Infra-orbital artery.l', 'infraorbital_a_l', 'Infraorbital artery (L)', 'artery', 0),
    ('Supra-orbital artery.r', 'supraorbital_a', 'Supraorbital artery (R)', 'artery', 0),
    ('Supra-orbital artery.l', 'supraorbital_a_l', 'Supraorbital artery (L)', 'artery', 0),
    ('Supratrochlear artery.r', 'supratrochlear_a', 'Supratrochlear artery (R)', 'artery', 0),
    ('Supratrochlear artery.l', 'supratrochlear_a_l', 'Supratrochlear artery (L)', 'artery', 0),

    ('Retromandibular vein.r', 'retromandibular_v', 'Retromandibular vein (R)', 'vein', 0),
    ('Retromandibular vein.l', 'retromandibular_v_l', 'Retromandibular vein (L)', 'vein', 0),
    ('Anterior division of retromandibular vein.r', 'retromandibular_ant_v', 'Retromandibular vein (ant. div. R)', 'vein', 0),
    ('Anterior division of retromandibular vein.l', 'retromandibular_ant_v_l', 'Retromandibular vein (ant. div. L)', 'vein', 0),
    ('Posterior division of retromandibular vein.r', 'retromandibular_post_v', 'Retromandibular vein (post. div. R)', 'vein', 0),
    ('Posterior division of retromandibular vein.l', 'retromandibular_post_v_l', 'Retromandibular vein (post. div. L)', 'vein', 0),
    ('Common facial vein.r', 'common_facial_v', 'Common facial vein (R)', 'vein', 0),
    ('Common facial vein.l', 'common_facial_v_l', 'Common facial vein (L)', 'vein', 0),
    ('Facial vein.r', 'facial_v', 'Facial vein (R)', 'vein', 0),
    ('Facial vein.l', 'facial_v_l', 'Facial vein (L)', 'vein', 0),
    ('Angular vein.r', 'angular_v', 'Angular vein (R)', 'vein', 0),
    ('Angular vein.l', 'angular_v_l', 'Angular vein (L)', 'vein', 0),
    ('Submental vein.r', 'submental_v', 'Submental vein (R)', 'vein', 0),
    ('Submental vein.l', 'submental_v_l', 'Submental vein (L)', 'vein', 0),
    ('External jugular vein.r', 'ejv', 'External jugular vein (R)', 'vein', 0),
    ('External jugular vein.l', 'ejv_l', 'External jugular vein (L)', 'vein', 0),
    ('Internal jugular vein.r', 'ijv', 'Internal jugular vein (R)', 'vein', 0),
    ('Internal jugular vein.l', 'ijv_l', 'Internal jugular vein (L)', 'vein', 0),
    ('Superficial temporal veins.r', 'sup_temp_v', 'Superficial temporal vein (R)', 'vein', 0),
    ('Superficial temporal veins.l', 'sup_temp_v_l', 'Superficial temporal vein (L)', 'vein', 0),
    ('Occipital vein.r', 'occipital_v', 'Occipital vein (R)', 'vein', 0),
    ('Occipital vein.l', 'occipital_v_l', 'Occipital vein (L)', 'vein', 0),

    ('Superior sagittal sinus', 'sup_sagittal_sinus', 'Superior sagittal sinus', 'vein', 0),
    ('Inferior sagittal sinus', 'inf_sagittal_sinus', 'Inferior sagittal sinus', 'vein', 0),
    ('Straight sinus', 'straight_sinus', 'Straight sinus', 'vein', 0),
    ('Cavernous sinus.r', 'cavernous_sinus_r', 'Cavernous sinus (R)', 'vein', 0),
    ('Cavernous sinus.l', 'cavernous_sinus_l', 'Cavernous sinus (L)', 'vein', 0),

    # Cranial & Cervical Nerves (bilateral)
    ('Olfactory nerve (I).r', 'olfactory_n', 'Olfactory nerve (I R)', 'nerve', 0),
    ('Olfactory nerve (I).l', 'olfactory_n_l', 'Olfactory nerve (I L)', 'nerve', 0),
    ('Optic nerve (II).r', 'optic_nerve_r', 'Optic nerve (II R)', 'nerve', 0),
    ('Optic nerve (II).l', 'optic_nerve_l', 'Optic nerve (II L)', 'nerve', 0),
    ('Oculomotor nerve (III).r', 'oculomotor_n', 'Oculomotor nerve (III R)', 'nerve', 0),
    ('Oculomotor nerve (III).l', 'oculomotor_n_l', 'Oculomotor nerve (III L)', 'nerve', 0),
    ('Trochlear nerve (IV).r', 'trochlear_n', 'Trochlear nerve (IV R)', 'nerve', 0),
    ('Trochlear nerve (IV).l', 'trochlear_n_l', 'Trochlear nerve (IV L)', 'nerve', 0),
    ('Trigeminal nerve (V).r', 'trigeminal_n', 'Trigeminal nerve (V R)', 'nerve', 0),
    ('Trigeminal nerve (V).l', 'trigeminal_n_l', 'Trigeminal nerve (V L)', 'nerve', 0),
    ('Ophthalmic nerve.r', 'ophthalmic_n', 'Ophthalmic nerve (V1 R)', 'nerve', 0),
    ('Ophthalmic nerve.l', 'ophthalmic_n_l', 'Ophthalmic nerve (V1 L)', 'nerve', 0),
    ('Maxillary nerve.r', 'maxillary_n', 'Maxillary nerve (V2 R)', 'nerve', 0),
    ('Maxillary nerve.l', 'maxillary_n_l', 'Maxillary nerve (V2 L)', 'nerve', 0),
    ('Anterior division of mandibular nerve.r', 'mandibular_ant_n', 'Mandibular nerve (V3 ant. R)', 'nerve', 0),
    ('Anterior division of mandibular nerve.l', 'mandibular_ant_n_l', 'Mandibular nerve (V3 ant. L)', 'nerve', 0),
    ('Posterior division of mandibular nerve.r', 'mandibular_post_n', 'Mandibular nerve (V3 post. R)', 'nerve', 0),
    ('Posterior division of mandibular nerve.l', 'mandibular_post_n_l', 'Mandibular nerve (V3 post. L)', 'nerve', 0),
    ('Inferior alveolar nerve.r', 'inf_alveolar_n', 'Inferior alveolar nerve (R)', 'nerve', 0),
    ('Inferior alveolar nerve.l', 'inf_alveolar_n_l', 'Inferior alveolar nerve (L)', 'nerve', 0),
    ('Nerve to mylohyoid muscle.r', 'mylohyoid_n', 'Nerve to mylohyoid (R)', 'nerve', 0),
    ('Nerve to mylohyoid muscle.l', 'mylohyoid_n_l', 'Nerve to mylohyoid (L)', 'nerve', 0),
    ('Lingual nerve.r', 'lingual_n', 'Lingual nerve (R)', 'nerve', 0),
    ('Lingual nerve.l', 'lingual_n_l', 'Lingual nerve (L)', 'nerve', 0),
    ('Mental nerve.r', 'mental_n', 'Mental nerve (R)', 'nerve', 0),
    ('Mental nerve.l', 'mental_n_l', 'Mental nerve (L)', 'nerve', 0),
    ('Buccal nerve.r', 'buccal_n', 'Buccal nerve (R)', 'nerve', 0),
    ('Buccal nerve.l', 'buccal_n_l', 'Buccal nerve (L)', 'nerve', 0),
    ('Abducens nerve (VI).r', 'abducens_n', 'Abducens nerve (VI R)', 'nerve', 0),
    ('Abducens nerve (VI).l', 'abducens_n_l', 'Abducens nerve (VI L)', 'nerve', 0),
    ('Facial nerve (VII).r', 'facial_n', 'Facial nerve (VII R)', 'nerve', 0),
    ('Facial nerve (VII).l', 'facial_n_l', 'Facial nerve (VII L)', 'nerve', 0),
    ('Glossopharyngeal nerve (IX).r', 'glossophar_n', 'Glossopharyngeal nerve (IX R)', 'nerve', 0),
    ('Glossopharyngeal nerve (IX).l', 'glossophar_n_l', 'Glossopharyngeal nerve (IX L)', 'nerve', 0),
    ('Vagus nerve (X).r', 'vagus_n', 'Vagus nerve (X R)', 'nerve', 0),
    ('Vagus nerve (X).l', 'vagus_n_l', 'Vagus nerve (X L)', 'nerve', 0),
    ('Accessory nerve (XI).r', 'accessory_n', 'Accessory nerve (XI R)', 'nerve', 0),
    ('Accessory nerve (XI).l', 'accessory_n_l', 'Accessory nerve (XI L)', 'nerve', 0),
    ('Hypoglossal nerve (XII).r', 'hypoglossal_n', 'Hypoglossal nerve (XII R)', 'nerve', 0),
    ('Hypoglossal nerve (XII).l', 'hypoglossal_n_l', 'Hypoglossal nerve (XII L)', 'nerve', 0),
]

_VERMIS_OBJS = [
    'Central lobule', 'Culmen', 'Declive', 'Folium of vermis',
    'Tuber of vermis', 'Pyramis of vermis', 'Uvula of vermis',
    'Nodule of vermis', 'Lingula of cerebellum',
]

GROUPS = [
    # Bilateral galea aponeurotica
    (
        ['Epicranial aponeurosis.r', 'Epicranial aponeurosis.l'],
        'epicranial_aponeurosis',
        'Epicranial aponeurosis (galea)',
        'fascia',
        0,
    ),
    # Cerebral hemispheres (Z-Anatomy collection names; note 'cerebal' typo in Right collection)
    (('COLLECTION', 'Right cerebal hemisphere'), 'brain_cerebrum_r', 'Cerebral hemisphere (R)', 'brain', 0),
    (('COLLECTION', 'Left cerebral hemisphere'), 'brain_cerebrum_l', 'Cerebral hemisphere (L)', 'brain', 0),
    # Cerebellar hemispheres (lobes + vermis, split cleanly across X=0 in author_head_face.py)
    (
        [
            'Anterior quadrangular lobule.r', 'Posterior quadrangular lobule.r',
            'Superior semilunar lobule.r', 'Inferior semilunar lobule.r',
            'Biventral lobule.r', 'Gracile lobule.r', 'Tonsil of cerebellum.r',
            'Flocculus.r', 'Peduncle of flocculus.r', 'Wing of central lobule.r',
            'Superior cerebellar peduncle.r',
        ] + _VERMIS_OBJS,
        'cerebellum_r',
        'Cerebellum (R)',
        'brain',
        0,
    ),
    (
        [
            'Anterior quadrangular lobule.l', 'Posterior quadrangular lobule.l',
            'Superior semilunar lobule.l', 'Inferior semilunar lobule.l',
            'Biventral lobule.l', 'Gracile lobule.l', 'Tonsil of cerebellum.l',
            'Flocculus.l', 'Peduncle of flocculus.l', 'Wing of central lobule.l',
            'Superior cerebellar peduncle.l',
        ] + _VERMIS_OBJS,
        'cerebellum_l',
        'Cerebellum (L)',
        'brain',
        0,
    ),
    # Brainstem
    (
        [
            'Midbrain.r', 'Midbrain.l', 'Base of peduncle.r', 'Base of peduncle.l',
            'Pons.r', 'Pons.l', 'Medulla oblongata.r', 'Medulla oblongata.l',
            'Olive.r', 'Olive.l', 'Pyramid of medulla oblongata.r', 'Pyramid of medulla oblongata.l',
        ],
        'brainstem',
        'Brainstem (midbrain, pons, medulla)',
        'brain',
        0,
    ),
    # Deep gray nuclei, thalamus & hippocampus (bilateral)
    (
        [
            'Thalamus.r', 'Caudate nucleus.r', 'Lentiform nucleus.r',
            'Putamen.r', 'Globus pallidus.r', 'Hippocampus.r',
            'Amygdaloid body.r', 'Fornix.r',
        ],
        'thalamus_basal_r',
        'Thalamus & basal ganglia (R)',
        'brain',
        0,
    ),
    (
        [
            'Thalamus.l', 'Caudate nucleus.l', 'Lentiform nucleus.l',
            'Putamen.l', 'Globus pallidus.l', 'Hippocampus.l',
            'Amygdaloid body.l', 'Fornix.l',
        ],
        'thalamus_basal_l',
        'Thalamus & basal ganglia (L)',
        'brain',
        0,
    ),
    # Ventricles & CSF
    (
        ['Lateral ventricle.r', 'Lateral ventricle.l'],
        'lateral_ventricles',
        'Lateral ventricles',
        'fluid_viscus',
        0,
    ),
    (
        ['Third ventricle', 'Aqueduct of midbrain', 'Fourth ventricle'],
        'third_fourth_ventricle',
        'Third & fourth ventricles',
        'fluid_viscus',
        0,
    ),
    # Meninges
    (
        ['Tentorium cerebelli.r', 'Tentorium cerebelli.l'],
        'tentorium_cerebelli',
        'Tentorium cerebelli',
        'meninges',
        0,
    ),
    # Dural venous sinuses (paired transverse/sigmoid/petrosal)
    (
        ['Transverse sinus.r', 'Sigmoid sinus.r', 'Superior petrosal sinus.r', 'Inferior petrosal sinus.r'],
        'transverse_sigmoid_sinus_r',
        'Transverse & sigmoid sinus (R)',
        'vein',
        0,
    ),
    (
        ['Transverse sinus.l', 'Sigmoid sinus.l', 'Superior petrosal sinus.l', 'Inferior petrosal sinus.l'],
        'transverse_sigmoid_sinus_l',
        'Transverse & sigmoid sinus (L)',
        'vein',
        0,
    ),
    # Intracranial arteries (Circle of Willis, ACA/MCA M1-M3/PCA, Basilar, Vertebral, Middle meningeal, Cerebellar)
    (
        [
            'Anterior cerebral artery.r', 'Anterior cerebral artery.l',
            'Anterior communicating artery',
            'Pericallosal artery.r', 'Pericallosal artery.l',
            'Callosomarginal artery.r', 'Callosomarginal artery.l',
            'Middle cerebral artery (M1-segment).r', 'Middle cerebral artery (M1-segment).l',
            'Insular branches of middle cerebral artery (M2).r',
            'Insular branches of middle cerebral artery (M2-segment).l',
            'Middle cerebral artery (M3-segment).r', 'Middle cerebral artery (M3 segment).l',
            'Posterior cerebral artery.r', 'Posterior cerebral artery.l',
            'Posterior communicating artery.r', 'Posterior communicating artery.l',
            'Basilar artery',
            'Vertebral artery.r', 'Vertebral artery.l',
            'Middle meningeal artery.r', 'Middle meningeal artery.l',
            'Superior cerebellar artery.r', 'Superior cerebellar artery.l',
            'Anterior inferior cerebellar artery.r', 'Anterior inferior cerebellar artery.l',
            'Posterior inferior cerebellar artery.r', 'Posterior inferior cerebellar artery.l',
            'Ophthalmic artery.r', 'Ophthalmic artery.l',
        ],
        'intracranial_arteries',
        'Intracranial arteries (Circle of Willis)',
        'artery',
        0,
    ),
    # Bilateral Orbits (optic chiasm, eyeballs & extraocular muscles)
    (
        ['Optic chiasm.r', 'Optic chiasm.l'],
        'optic_chiasm',
        'Optic chiasm',
        'nerve',
        0,
    ),
    (
        ['Sclera.r', 'Vitreous body.r', 'Lens.r', 'Cornea.r'],
        'eyeball_r',
        'Eyeball (R)',
        'eye',
        0,
    ),
    (
        ['Sclera.l', 'Vitreous body.l', 'Lens.l', 'Cornea.l'],
        'eyeball_l',
        'Eyeball (L)',
        'eye',
        0,
    ),
    (
        [
            'Superior rectus muscle.r', 'Inferior rectus muscle.r',
            'Medial rectus muscle.r', 'Lateral rectus muscle.r',
            'Superior oblique muscle.r', 'Inferior oblique muscle.r',
            'Levator palpebrae superioris.r',
        ],
        'orbital_muscles_r',
        'Extraocular muscles (R)',
        'muscle',
        0,
    ),
    (
        [
            'Superior rectus muscle.l', 'Inferior rectus muscle.l',
            'Medial rectus muscle.l', 'Lateral rectus muscle.l',
            'Superior oblique muscle.l', 'Inferior oblique muscle.l',
            'Levator palpebrae superioris.l',
        ],
        'orbital_muscles_l',
        'Extraocular muscles (L)',
        'muscle',
        0,
    ),
]

SKIN_REGIONS = [
    # Bilateral scalp & vertex dome
    'Frontal region.r', 'Frontal region.l',
    'Parietal region.r', 'Parietal region.l',
    'Occipital region.r', 'Occipital region.l',
    'Temporal region.r', 'Temporal region.l',
    'Auricular region.r', 'Auricular region.l',
    'Helix.r', 'Helix.l',
    'Antihelix.r', 'Antihelix.l',
    'Antitragus.r', 'Antitragus.l',
    'Concha of auricle.r', 'Concha of auricle.l',
    'Cavity of concha.r', 'Cavity of concha.l',
    'Cymba conchae.r', 'Cymba conchae.l',
    'Lobule of auricle.r', 'Lobule of auricle.l',
    'Scapha.r', 'Scapha.l',
    'Triangular fossa.r', 'Triangular fossa.l',
    'Crura of antihelix.r', 'Crura of antihelix.l',
    'Posterior auricular groove.r', 'Posterior auricular groove.l',
    'Anterior notch of auricle.r', 'Anterior notch of auricle.l',
    'Apex of auricle.r', 'Apex of auricle.l',
    'Auricular tubercle.r', 'Auricular tubercle.l',
    'Intertragic incisure.r', 'Intertragic incisure.l',
    'Eminentia conchae.r', 'Eminentia conchae.l',
    'Eminentia fossae triangularis.r', 'Eminentia fossae triangularis.l',
    'Eminentia scaphae.r', 'Eminentia scaphae.l',
    'Fossa antihelica.r', 'Fossa antihelica.l',
    'Mastoid region.r', 'Mastoid region.l',
    'Tragus.r', 'Tragus.l',
    # Bilateral face, orbits, nose, mouth & chin
    'Eyebrow.r', 'Eyebrow.l',
    'Orbital region.r', 'Orbital region.l',
    'Infra-orbital region.r', 'Infra-orbital region.l',
    'Buccal region.r', 'Buccal region.l',
    'Parotideomasseteric region.r', 'Parotideomasseteric region.l',
    'Zygomatic region.r', 'Zygomatic region.l',
    'Nasal region.r', 'Nasal region.l',
    'Nasolabial sulcus.r', 'Nasolabial sulcus.l',
    'Oral region.r', 'Oral region.l',
    'Angle of mouth.r', 'Angle of mouth.l',
    'Philtrum.r', 'Philtrum.l',
    'Labial commissure.r', 'Labial commissure.l',
    'Tubercle of upper lip.r', 'Tubercle of upper lip.l',
    'Mentolabial sulcus.r', 'Mentolabial sulcus.l',
    'Mental region.r', 'Mental region.l',
    # Bilateral neck continuity
    'Sternocleidomastoid region.r', 'Sternocleidomastoid region.l',
    'Lateral region of neck.r', 'Lateral region of neck.l',
    'Posterior region of neck.r', 'Posterior region of neck.l',
    'Submandibular triangle.r', 'Submandibular triangle.l',
    'Carotid triangle.r', 'Carotid triangle.l',
    'Submental triangle.r', 'Submental triangle.l',
    'Muscular triangle.r', 'Muscular triangle.l',
    'Greater supraclavicular fossa.r', 'Greater supraclavicular fossa.l',
    'Lesser supraclavicular fossa.r', 'Lesser supraclavicular fossa.l',
]

PIN_NAMES = [
    'Mastoid process.i',
]

ATTACH_PREFIX = {
    'masseter_sup': ('Masseter.or', 'Masseter.o1r', 'Masseter.er'),
    'masseter_sup_l': ('Masseter.ol', 'Masseter.o1l', 'Masseter.el'),
    'masseter_deep': ('Masseter.or', 'Masseter.o1r', 'Masseter.er'),
    'masseter_deep_l': ('Masseter.ol', 'Masseter.o1l', 'Masseter.el'),
    'temporalis': (
        'Temporalis muscle.or', 'Temporalis muscle.o1r', 'Temporalis muscle.o2r',
        'Temporalis muscle.o3r', 'Temporalis muscle.o4r', 'Temporalis muscle.er',
    ),
    'temporalis_l': (
        'Temporalis muscle.ol', 'Temporalis muscle.o1l', 'Temporalis muscle.o2l',
        'Temporalis muscle.o3l', 'Temporalis muscle.o4l', 'Temporalis muscle.el',
    ),
    'lat_pterygoid_inf': ('Lateral pterygoid muscle.or', 'Lateral pterygoid muscle.o1r', 'Lateral pterygoid muscle.er'),
    'lat_pterygoid_inf_l': ('Lateral pterygoid muscle.ol', 'Lateral pterygoid muscle.o1l', 'Lateral pterygoid muscle.el'),
    'med_pterygoid': ('Medial pterygoid muscle.or', 'Medial pterygoid muscle.er'),
    'med_pterygoid_l': ('Medial pterygoid muscle.ol', 'Medial pterygoid muscle.el'),
    'scm': ('Sternocleidomastoid muscle.or', 'Sternocleidomastoid muscle.o1r', 'Sternocleidomastoid muscle.er'),
    'scm_l': ('Sternocleidomastoid muscle.ol', 'Sternocleidomastoid muscle.o1l', 'Sternocleidomastoid muscle.el'),
}

TENDON_CAP = {
    'temporalis': (0.010, 0.014),
    'temporalis_l': (0.010, 0.014),
    'masseter_sup': (0.010, 0.010),
    'masseter_sup_l': (0.010, 0.010),
    'scm': (0.012, 0.014),
    'scm_l': (0.012, 0.014),
}

# Triangle budgets tuned to keep compressed head_face_v1.glb compact (~3.5-5.0 MB)
MAX_TRIS_OVERRIDE = {
    'skin': 18000,
    # Bones & discs
    'mandible': 8000,
    'maxilla': 4000, 'maxilla_l': 4000,
    'zygomatic_bone': 1800, 'zygomatic_bone_l': 1800,
    'frontal_bone': 7000,
    'sphenoid_bone': 6000,
    'ethmoid_bone': 3200,
    'lacrimal_bone': 600, 'lacrimal_bone_l': 600,
    'palatine_bone': 1000, 'palatine_bone_l': 1000,
    'temporal_bone': 5500, 'temporal_bone_l': 5500,
    'occipital_bone': 6500,
    'parietal_bone': 5000, 'parietal_bone_l': 5000,
    'nasal_bone': 700, 'nasal_bone_l': 700,
    'vomer': 800,
    'hyoid_bone': 1200,
    'c1_atlas': 2200, 'c2_axis': 2200, 'c3_vert': 1800, 'c4_vert': 1800, 'c5_vert': 1800,
    'disc_c23': 600, 'disc_c34': 600, 'disc_c45': 600,

    # TMJ, glands & orbits
    'tmj_capsule': 1400, 'tmj_capsule_l': 1400,
    'tmj_disc': 900, 'tmj_disc_l': 900,
    'parotid_gland': 1800, 'parotid_gland_l': 1800,
    'parotid_duct': 900, 'parotid_duct_l': 900,
    'submand_gland': 1400, 'submand_gland_l': 1400,
    'sublingual_gland': 1100, 'sublingual_gland_l': 1100,
    'lacrimal_gland_r': 1100, 'lacrimal_gland_l': 1100,
    'eyeball_r': 2400, 'eyeball_l': 2400,
    'orbital_fat_r': 2200, 'orbital_fat_l': 2200,
    'orbital_muscles_r': 4500, 'orbital_muscles_l': 4500,

    # Intracranial brain, CSF, meninges & scalp layers
    'brain_cerebrum_r': 14000, 'brain_cerebrum_l': 14000,
    'brain_white_matter_r': 9000, 'brain_white_matter_l': 9000,
    'cerebellum_r': 7000, 'cerebellum_l': 7000,
    'brainstem': 6000,
    'corpus_callosum': 2800,
    'thalamus_basal_r': 4200, 'thalamus_basal_l': 4200,
    'lateral_ventricles': 3800,
    'third_fourth_ventricle': 3200,
    'cranial_dura': 10200,
    'csf_subarachnoid': 8000,
    'falx_cerebri': 2800,
    'tentorium_cerebelli': 3400,
    'pericranium': 4000,
    'loose_areolar_scalp': 4000,
    'epicranial_aponeurosis': 4000,
    'scalp_subcutis': 4500,

    # Muscles (bilateral)
    'masseter_sup': 1800, 'masseter_sup_l': 1800,
    'masseter_deep': 1500, 'masseter_deep_l': 1500,
    'temporalis': 3200, 'temporalis_l': 3200,
    'lat_pterygoid_sup': 1100, 'lat_pterygoid_sup_l': 1100,
    'lat_pterygoid_inf': 1400, 'lat_pterygoid_inf_l': 1400,
    'med_pterygoid': 1600, 'med_pterygoid_l': 1600,
    'buccinator': 1200, 'buccinator_l': 1200,
    'scm': 2400, 'scm_l': 2400,
    'trapezius_desc': 2200, 'trapezius_desc_l': 2200,
    'splenius_cap': 1800, 'splenius_cap_l': 1800,
    'semispinalis_cap': 2200, 'semispinalis_cap_l': 2200,
    'semispinalis_colli': 1500, 'semispinalis_colli_l': 1500,
    'longissimus_cap': 1400, 'longissimus_cap_l': 1400,
    'obliquus_inf_cap': 1500, 'obliquus_inf_cap_l': 1500,
    'obliquus_sup_cap': 1200, 'obliquus_sup_cap_l': 1200,
    'rectus_cap_post_maj': 1200, 'rectus_cap_post_maj_l': 1200,
    'rectus_cap_post_min': 1000, 'rectus_cap_post_min_l': 1000,
    'digastric_ant': 1000, 'digastric_ant_l': 1000,
    'digastric_post': 1100, 'digastric_post_l': 1100,
    'mylohyoid': 1300, 'mylohyoid_l': 1300,
    'frontalis': 1300, 'frontalis_l': 1300,
    'occipitalis': 1300, 'occipitalis_l': 1300,
    'temporoparietalis': 1600, 'temporoparietalis_l': 1600,
    'orbicularis_oculi': 1200, 'orbicularis_oculi_l': 1200,
    'orbicularis_oris': 1200, 'orbicularis_oris_l': 1200,
    'zygomaticus_maj': 1000, 'zygomaticus_maj_l': 1000,
    'zygomaticus_min': 900, 'zygomaticus_min_l': 900,
    'levator_labii_sup': 900, 'levator_labii_sup_l': 900,
    'levator_labii_alae': 800, 'levator_labii_alae_l': 800,
    'platysma': 1400, 'platysma_l': 1400,

    # Fasciae
    'masseteric_fascia': 1400, 'masseteric_fascia_l': 1400,
    'temp_fascia_sup': 1400, 'temp_fascia_sup_l': 1400,
    'deep_temp_fascia': 1600, 'deep_temp_fascia_l': 1600,
    'inv_cerv_fascia': 1600, 'inv_cerv_fascia_l': 1600,
    'suboccipital_fascia': 1400, 'suboccipital_fascia_l': 1400,
    'smas_fascia': 1800, 'smas_fascia_l': 1800,
    'parotid_fascia': 1400, 'parotid_fascia_l': 1400,
    'occipital_fascia': 1400, 'occipital_fascia_l': 1400,

    # Vessels & sinuses
    'intracranial_arteries': 14000,
    'sup_sagittal_sinus': 2600, 'inf_sagittal_sinus': 1400, 'straight_sinus': 1400,
    'transverse_sigmoid_sinus_r': 3200, 'transverse_sigmoid_sinus_l': 3200,
    'cavernous_sinus_r': 1200, 'cavernous_sinus_l': 1200,
    'eca': 1400, 'eca_l': 1400,
    'ica': 1600, 'ica_l': 1600,
    'facial_a': 1400, 'facial_a_l': 1400,
    'trans_facial_a': 1000, 'trans_facial_a_l': 1000,
    'angular_a': 900, 'angular_a_l': 900,
    'submental_a': 900, 'submental_a_l': 900,
    'maxillary_a': 1800, 'maxillary_a_l': 1800,
    'sup_temp_a': 2200, 'sup_temp_a_l': 2200,
    'occipital_a': 2000, 'occipital_a_l': 2000,
    'infraorbital_a': 900, 'infraorbital_a_l': 900,
    'supraorbital_a': 1200, 'supraorbital_a_l': 1200,
    'supratrochlear_a': 1100, 'supratrochlear_a_l': 1100,
    'retromandibular_v': 1100, 'retromandibular_v_l': 1100,
    'retromandibular_ant_v': 800, 'retromandibular_ant_v_l': 800,
    'retromandibular_post_v': 800, 'retromandibular_post_v_l': 800,
    'common_facial_v': 800, 'common_facial_v_l': 800,
    'facial_v': 1400, 'facial_v_l': 1400,
    'angular_v': 1000, 'angular_v_l': 1000,
    'submental_v': 900, 'submental_v_l': 900,
    'ejv': 1200, 'ejv_l': 1200,
    'ijv': 1500, 'ijv_l': 1500,
    'sup_temp_v': 1200, 'sup_temp_v_l': 1200,
    'occipital_v': 1200, 'occipital_v_l': 1200,

    # Nerves
    'olfactory_n': 1400, 'olfactory_n_l': 1400,
    'optic_nerve_r': 1200, 'optic_nerve_l': 1200,
    'optic_chiasm': 900,
    'oculomotor_n': 1400, 'oculomotor_n_l': 1400,
    'trochlear_n': 1000, 'trochlear_n_l': 1000,
    'abducens_n': 1100, 'abducens_n_l': 1100,
    'facial_n': 2400, 'facial_n_l': 2400,
    'trigeminal_n': 1200, 'trigeminal_n_l': 1200,
    'ophthalmic_n': 1400, 'ophthalmic_n_l': 1400,
    'maxillary_n': 1500, 'maxillary_n_l': 1500,
    'mandibular_ant_n': 1000, 'mandibular_ant_n_l': 1000,
    'mandibular_post_n': 1000, 'mandibular_post_n_l': 1000,
    'inf_alveolar_n': 1600, 'inf_alveolar_n_l': 1600,
    'mylohyoid_n': 1000, 'mylohyoid_n_l': 1000,
    'lingual_n': 1100, 'lingual_n_l': 1100,
    'mental_n': 900, 'mental_n_l': 900,
    'buccal_n': 900, 'buccal_n_l': 900,
    'glossophar_n': 1400, 'glossophar_n_l': 1400,
    'vagus_n': 2200, 'vagus_n_l': 2200,
    'accessory_n': 1500, 'accessory_n_l': 1500,
    'hypoglossal_n': 1400, 'hypoglossal_n_l': 1400,
    'supraorbital_n': 900, 'supraorbital_n_l': 900,
    'supratrochlear_n': 900, 'supratrochlear_n_l': 900,
    'infraorbital_n': 900, 'infraorbital_n_l': 900,
    'auriculotemporal_n': 900, 'auriculotemporal_n_l': 900,
    'greater_occipital_n': 1200, 'greater_occipital_n_l': 1200,
    'third_occipital_n': 900, 'third_occipital_n_l': 900,
    'lesser_occipital_n': 900, 'lesser_occipital_n_l': 900,
    'great_auricular_n': 900, 'great_auricular_n_l': 900,
}


def LANDMARK_RULES(by_id, pins, cent):
    import numpy as np
    out = dict(pins)

    # Preserved right-side preset landmarks + bilateral left counterparts
    out['supraorbital_notch'] = cent('supraorbital_a', lambda v: v[:, 2] < v[:, 2].max() - 0.008)
    out['supraorbital_notch_l'] = cent('supraorbital_a_l', lambda v: v[:, 2] < v[:, 2].max() - 0.008)
    out['infraorbital_foramen'] = cent('infraorbital_a')
    out['infraorbital_foramen_l'] = cent('infraorbital_a_l')
    out['mental_foramen'] = cent('mental_n')
    out['mental_foramen_l'] = cent('mental_n_l')
    out['tmj_condyle'] = cent('tmj_capsule')
    out['tmj_condyle_l'] = cent('tmj_capsule_l')
    out['maxillary_ppf'] = cent('maxillary_n')
    out['maxillary_ppf_l'] = cent('maxillary_n_l')
    out['parotid_center'] = cent('parotid_gland')
    out['parotid_center_l'] = cent('parotid_gland_l')
    out['submand_center'] = cent('submand_gland')
    out['submand_center_l'] = cent('submand_gland_l')
    out['occiput_c2'] = cent('obliquus_inf_cap')
    out['occiput_c2_l'] = cent('obliquus_inf_cap_l')

    # Midline X=0 landmarks (Three.js coords: X=R/L, Y=Sup/Inf relative to Z=1.565, Z=Ant/Post)
    nas = cent('nasal_bone', lambda v: v[:, 1] > v[:, 1].max() - 0.004)
    out['nasion'] = [0.0, nas[1], nas[2]]

    if 'skin' in by_id:
        v_top = cent('skin', lambda v: (np.abs(v[:, 0]) < 0.015) & (v[:, 1] > v[:, 1].max() - 0.004))
    else:
        v_top = cent('parietal_bone', lambda v: (np.abs(v[:, 0]) < 0.015) & (v[:, 1] > v[:, 1].max() - 0.004))
    out['vertex'] = [0.0, v_top[1], v_top[2]]

    ini = cent('occipital_bone', lambda v: (np.abs(v[:, 0]) < 0.008) & (v[:, 2] < v[:, 2].min() + 0.018) & (v[:, 1] < 0.04))
    out['inion'] = [0.0, ini[1], ini[2]]

    ment = cent('mandible', lambda v: (np.abs(v[:, 0]) < 0.008) & (v[:, 1] < -0.052) & (v[:, 2] > v[:, 2].max() - 0.018))
    out['mental_protuberance'] = [0.0, ment[1], ment[2]]

    neck_c = cent('c3_vert')
    out['neck_continuity'] = [0.0, neck_c[1], neck_c[2]]

    # Bilateral landmarks (gonion, tragus, mastoid)
    out['gonion_r'] = cent('mandible', lambda v: (v[:, 0] < -0.036) & (v[:, 1] < -0.030) & (v[:, 2] < 0.026))
    out['gonion_l'] = cent('mandible', lambda v: (v[:, 0] > 0.036) & (v[:, 1] < -0.030) & (v[:, 2] < 0.026))

    if 'skin' in by_id:
        tr_r = cent('skin', lambda v: (v[:, 0] < -0.064) & (np.abs(v[:, 1] - 0.012) < 0.012) & (np.abs(v[:, 2] - 0.004) < 0.010))
        tr_l = cent('skin', lambda v: (v[:, 0] > 0.064) & (np.abs(v[:, 1] - 0.012) < 0.012) & (np.abs(v[:, 2] - 0.004) < 0.010))
    else:
        tr_r = cent('temporal_bone', lambda v: (v[:, 0] < -0.058) & (v[:, 1] > -0.002) & (v[:, 1] < 0.022) & (v[:, 2] > -0.015) & (v[:, 2] < 0.012))
        tr_l = cent('temporal_bone_l', lambda v: (v[:, 0] > 0.058) & (v[:, 1] > -0.002) & (v[:, 1] < 0.022) & (v[:, 2] > -0.015) & (v[:, 2] < 0.012))
    out['tragus_r'] = tr_r
    out['tragus_l'] = tr_l

    out['mastoid_r'] = cent('temporal_bone', lambda v: (v[:, 0] < -0.045) & (v[:, 1] < v[:, 1].min() + 0.014) & (v[:, 2] < -0.005))
    out['mastoid_l'] = cent('temporal_bone_l', lambda v: (v[:, 0] > 0.045) & (v[:, 1] < v[:, 1].min() + 0.014) & (v[:, 2] < -0.005))

    return out
