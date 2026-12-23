"""Patch missing continuity structures and component-dropped solids/sheets across 5 pods:
  head_face (head_face_v1), thorax_abd (thorax_abd_v1), spine_pain (spine_pain_v1),
  hip (hip_v2), lower_limb (lower_limb_v1).

Two reproducible modes:
  1. Blender extraction (reads Startup.blend, enforces SHA-256 + NC_BLOCKED_RE, keeps FL flags):
       /usr/bin/blender -b .cache/z_anatomy/Z-Anatomy/Startup.blend \
         --python pipeline/patch_missing_whole_body.py -- --mode blender-extract
  2. Geometry patch & lossless GLB merge (leaves untouched meshes' attributes/extras verbatim):
       /home/antigravity/.venv-sp/bin/python pipeline/patch_missing_whole_body.py --mode patch
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import struct
import sys
from pathlib import Path
from typing import Any

try:
    import numpy as np
except ModuleNotFoundError:
    _sp = Path('/home/antigravity/.venv-sp/lib/python3.12/site-packages')
    if _sp.is_dir():
        sys.path.append(str(_sp))
    import numpy as np

PIPE_DIR = Path(__file__).resolve().parent
ROOT = PIPE_DIR.parent
sys.path.insert(0, str(PIPE_DIR))

CACHE_DIR = ROOT / '.cache'
MODELS_DIR = ROOT / 'public' / 'models'
RAW_NPZ = CACHE_DIR / 'patch_whole_body_raw.npz'
RAW_JSON = CACHE_DIR / 'patch_whole_body_raw.json'
AUDIT_JSON = CACHE_DIR / 'patch_whole_body_audit.json'

# Keep identical compliance regex to unified_schema.py (works inside Blender without importing catalog_neck_bp).
NC_BLOCKED_RE = re.compile(
    r'(kidney|renal\s+pelvis|cochlea|vestibul|semicircular|malleus|incus|stapes|tympanic|'
    r'bony\s+labyrinth|membranous\s+labyrinth|inner\s+ear)',
    re.I,
)

STARTUP_BLEND_SHA256 = '9f08a17ea0115fed80b2a73ecdf0a1bc2ab2f6956f37c593ce23d513ea35afcd'
STARTUP_BLEND_SIZE = 306838281

# Midbrain nuclei exact 32 objects (from Z-Anatomy / existing provenance.json).
MIDBRAIN_NUCLEI_OBJS = [
    'Superior colliculus.r', 'Superior colliculus.l',
    'Inferior colliculus.r', 'Inferior colliculus.l',
    'Red nucleus.r', 'Red nucleus.l',
    'Interpeduncular fossa.r', 'Interpeduncular fossa.l',
    'Accessory nucleus of oculomotor nerve.r', 'Accessory nucleus of oculomotor nerve.l',
    'Nucleus of oculomotor nerve.r', 'Nucleus of oculomotor nerve.l',
    'Nucleus of trochlear nerve.r', 'Nucleus of trochlear nerve.l',
    'Nucleus of abducens nerve.r', 'Nucleus of abducens nerve.l',
    'Motor nucleus of facial nerve.r', 'Motor nucleus of facial nerve.l',
    'Superior salivatory nucleus.r', 'Superior salivatory nucleus.l',
    'Inferior salivatory nucleus.r', 'Inferior salivatory nucleus.l',
    'Nucleus ambiguus.r', 'Nucleus ambiguus.l',
    'Nucleus of hypoglossal nerve.r', 'Nucleus of hypoglossal nerve.l',
    'Posterior nucleus of vagus nerve.r', 'Posterior nucleus of vagus nerve.l',
    'Nucleus of accessory nerve.r', 'Nucleus of accessory nerve.l',
    'Nucleus of solitary tract.r', 'Nucleus of solitary tract.l',
]

SEPTUM_PELLUCIDUM_OBJS = [
    'Septum pellucidum',
    'Anterior commissure',
    'Posterior commissure',
    'Hippocampal commissure',
    'Stria medullaris thalami.r',
    'Stria medullaris thalami.l',
]

# All patch specifications:
#   mode: 'repair' (replace existing sid in raw GLB) or 'add' (append new sid)
#   source: 'blend' (from Startup.blend objects list), 'neck_bp' (from fixed neck_bp_v1_raw.glb), or 'mirror_zona'
#   bounds: Blender-world crop bounds in metres (None = keep whole)
PATCH_SPECS: dict[str, list[dict[str, Any]]] = {
    'head_face': [
        # Repairs (restore bilateral / multi-component solids)
        {'mode': 'repair', 'source': 'blend', 'sid': 'ethmoid_bone', 'name': 'Ethmoid bone', 'category': 'bone',
         'objs': ['Ethmoid bone'], 'bounds': None, 'target_tris': 1800, 'per_comp': True, 'lic': 'CC BY-SA 4.0'},
        {'mode': 'repair', 'source': 'blend', 'sid': 'frontal_sinus', 'name': 'Frontal sinus', 'category': 'airway',
         'objs': ['Sinus of frontal bone'], 'bounds': None, 'target_tris': 1000, 'per_comp': True, 'lic': 'CC BY-SA 4.0'},
        {'mode': 'repair', 'source': 'blend', 'sid': 'sphenoid_sinus', 'name': 'Sphenoid sinus', 'category': 'airway',
         'objs': ['Sinus of sphenoid bone'], 'bounds': None, 'target_tris': 900, 'per_comp': True, 'lic': 'CC BY-SA 4.0'},
        {'mode': 'repair', 'source': 'blend', 'sid': 'septum_pellucidum', 'name': 'Septum pellucidum & commissures', 'category': 'brain',
         'objs': SEPTUM_PELLUCIDUM_OBJS, 'bounds': None, 'target_tris': 1800, 'per_obj': True, 'lic': 'CC BY-SA 3.0'},
        {'mode': 'repair', 'source': 'blend', 'sid': 'midbrain_nuclei', 'name': 'Midbrain & brainstem nuclei', 'category': 'brain',
         'objs': MIDBRAIN_NUCLEI_OBJS, 'bounds': None, 'target_tris': 2800, 'per_obj': True, 'lic': 'CC BY-SA 3.0'},
        {'mode': 'repair', 'source': 'blend', 'sid': 'pituitary_gland', 'name': 'Pituitary gland (hypophysis)', 'category': 'gland',
         'objs': ['Adenohypophysis', 'Neurohypophysis'], 'bounds': None, 'target_tris': 700, 'per_obj': True, 'lic': 'CC BY-SA 4.0'},
        # Additions: infrahyoid / laryngeal / prevertebral neck continuity from fixed Step 1 neck_bp_v1_raw.glb
        # (ensures exact alignment and 0.0% sternothyroid overlap with non-bloated thyroid_gland!)
        {'mode': 'add', 'source': 'neck_bp', 'sid': 'thyrohyoid', 'name': 'Thyrohyoid (R)', 'category': 'muscle',
         'neck_sid': 'thyrohyoid', 'bounds': {'z_min': 1.458, 'z_max': 1.568, 'x_min': -0.145, 'x_max': 0.145, 'y_min': -0.175, 'y_max': 0.135}, 'target_tris': 750},
        {'mode': 'add', 'source': 'neck_bp', 'sid': 'thyrohyoid_l', 'name': 'Thyrohyoid (L)', 'category': 'muscle',
         'neck_sid': 'thyrohyoid_l', 'bounds': {'z_min': 1.458, 'z_max': 1.568, 'x_min': -0.145, 'x_max': 0.145, 'y_min': -0.175, 'y_max': 0.135}, 'target_tris': 750},
        {'mode': 'add', 'source': 'neck_bp', 'sid': 'sternohyoid', 'name': 'Sternohyoid (R)', 'category': 'muscle',
         'neck_sid': 'sternohyoid', 'bounds': {'z_min': 1.458, 'z_max': 1.568, 'x_min': -0.145, 'x_max': 0.145, 'y_min': -0.175, 'y_max': 0.135}, 'target_tris': 850},
        {'mode': 'add', 'source': 'neck_bp', 'sid': 'sternohyoid_l', 'name': 'Sternohyoid (L)', 'category': 'muscle',
         'neck_sid': 'sternohyoid_l', 'bounds': {'z_min': 1.458, 'z_max': 1.568, 'x_min': -0.145, 'x_max': 0.145, 'y_min': -0.175, 'y_max': 0.135}, 'target_tris': 850},
        {'mode': 'add', 'source': 'neck_bp', 'sid': 'sternothyroid', 'name': 'Sternothyroid (R)', 'category': 'muscle',
         'neck_sid': 'sternothyroid', 'bounds': {'z_min': 1.458, 'z_max': 1.568, 'x_min': -0.145, 'x_max': 0.145, 'y_min': -0.175, 'y_max': 0.135}, 'target_tris': 800},
        {'mode': 'add', 'source': 'neck_bp', 'sid': 'sternothyroid_l', 'name': 'Sternothyroid (L)', 'category': 'muscle',
         'neck_sid': 'sternothyroid_l', 'bounds': {'z_min': 1.458, 'z_max': 1.568, 'x_min': -0.145, 'x_max': 0.145, 'y_min': -0.175, 'y_max': 0.135}, 'target_tris': 800},
        {'mode': 'add', 'source': 'neck_bp', 'sid': 'omohyoid', 'name': 'Omohyoid (R)', 'category': 'muscle',
         'neck_sid': 'omohyoid', 'bounds': {'z_min': 1.458, 'z_max': 1.568, 'x_min': -0.145, 'x_max': 0.145, 'y_min': -0.175, 'y_max': 0.135}, 'target_tris': 950},
        {'mode': 'add', 'source': 'neck_bp', 'sid': 'omohyoid_l', 'name': 'Omohyoid (L)', 'category': 'muscle',
         'neck_sid': 'omohyoid_l', 'bounds': {'z_min': 1.458, 'z_max': 1.568, 'x_min': -0.145, 'x_max': 0.145, 'y_min': -0.175, 'y_max': 0.135}, 'target_tris': 950},
        {'mode': 'add', 'source': 'neck_bp', 'sid': 'cricothyroid_m', 'name': 'Cricothyroid muscle (R)', 'category': 'muscle',
         'neck_sid': 'cricothyroid_m', 'bounds': {'z_min': 1.458, 'z_max': 1.568, 'x_min': -0.145, 'x_max': 0.145, 'y_min': -0.175, 'y_max': 0.135}, 'target_tris': 900},
        {'mode': 'add', 'source': 'neck_bp', 'sid': 'cricothyroid_m_l', 'name': 'Cricothyroid muscle (L)', 'category': 'muscle',
         'neck_sid': 'cricothyroid_m_l', 'bounds': {'z_min': 1.458, 'z_max': 1.568, 'x_min': -0.145, 'x_max': 0.145, 'y_min': -0.175, 'y_max': 0.135}, 'target_tris': 900},
        {'mode': 'add', 'source': 'neck_bp', 'sid': 'thyroid_cart', 'name': 'Thyroid cartilage', 'category': 'cartilage',
         'neck_sid': 'thyroid_cart', 'bounds': {'z_min': 1.458, 'z_max': 1.568, 'x_min': -0.145, 'x_max': 0.145, 'y_min': -0.175, 'y_max': 0.135}, 'target_tris': 900},
        {'mode': 'add', 'source': 'neck_bp', 'sid': 'cricoid_cart', 'name': 'Cricoid cartilage', 'category': 'cartilage',
         'neck_sid': 'cricoid_cart', 'bounds': {'z_min': 1.458, 'z_max': 1.568, 'x_min': -0.145, 'x_max': 0.145, 'y_min': -0.175, 'y_max': 0.135}, 'target_tris': 900},
        {'mode': 'add', 'source': 'neck_bp', 'sid': 'thyroid_gland', 'name': 'Thyroid gland', 'category': 'gland',
         'neck_sid': 'thyroid_gland', 'bounds': {'z_min': 1.458, 'z_max': 1.568, 'x_min': -0.145, 'x_max': 0.145, 'y_min': -0.175, 'y_max': 0.135}, 'target_tris': 1100},
        {'mode': 'add', 'source': 'neck_bp', 'sid': 'longus_colli', 'name': 'Longus colli (R)', 'category': 'muscle',
         'neck_sid': 'longus_colli', 'bounds': {'z_min': 1.458, 'z_max': 1.568, 'x_min': -0.145, 'x_max': 0.145, 'y_min': -0.175, 'y_max': 0.135}, 'target_tris': 950},
        {'mode': 'add', 'source': 'neck_bp', 'sid': 'longus_colli_l', 'name': 'Longus colli (L)', 'category': 'muscle',
         'neck_sid': 'longus_colli_l', 'bounds': {'z_min': 1.458, 'z_max': 1.568, 'x_min': -0.145, 'x_max': 0.145, 'y_min': -0.175, 'y_max': 0.135}, 'target_tris': 950},
        {'mode': 'add', 'source': 'neck_bp', 'sid': 'longus_cap', 'name': 'Longus capitis (R)', 'category': 'muscle',
         'neck_sid': 'longus_cap', 'bounds': {'z_min': 1.458, 'z_max': 1.568, 'x_min': -0.145, 'x_max': 0.145, 'y_min': -0.175, 'y_max': 0.135}, 'target_tris': 950},
        {'mode': 'add', 'source': 'neck_bp', 'sid': 'longus_cap_l', 'name': 'Longus capitis (L)', 'category': 'muscle',
         'neck_sid': 'longus_cap_l', 'bounds': {'z_min': 1.458, 'z_max': 1.568, 'x_min': -0.145, 'x_max': 0.145, 'y_min': -0.175, 'y_max': 0.135}, 'target_tris': 950},
    ],
    'thorax_abd': [
        # Repairs
        {'mode': 'repair', 'source': 'blend', 'sid': 'thymus', 'name': 'Thymus', 'category': 'gland',
         'objs': ['Right lobe of thymus', 'Left lobe of thymus'], 'bounds': None, 'target_tris': 1400, 'per_obj': True, 'lic': 'CC BY-SA 4.0'},
        {'mode': 'repair', 'source': 'blend', 'sid': 'ext_intercostal_mem', 'name': 'External intercostal membrane (R)', 'category': 'fascia',
         'objs': ['External intercostal membrane.r'], 'bounds': {'z_min': 0.875, 'z_max': 1.430, 'x_min': -0.265, 'x_max': 0.265, 'y_min': -0.175, 'y_max': 0.165},
         'target_tris': 1200, 'sheet_thickness': 0.00070, 'lic': 'CC BY-SA 4.0'},
        {'mode': 'repair', 'source': 'blend', 'sid': 'ext_intercostal_mem_l', 'name': 'External intercostal membrane (L)', 'category': 'fascia',
         'objs': ['External intercostal membrane.l'], 'bounds': {'z_min': 0.875, 'z_max': 1.430, 'x_min': -0.265, 'x_max': 0.265, 'y_min': -0.175, 'y_max': 0.165},
         'target_tris': 1200, 'sheet_thickness': 0.00070, 'lic': 'CC BY-SA 4.0'},
        # Additions: thoracic inlet & scapular cuff continuity
        {'mode': 'add', 'source': 'blend', 'sid': 'sternohyoid', 'name': 'Sternohyoid (R)', 'category': 'muscle',
         'objs': ['Sternohyoid muscle.r'], 'bounds': {'z_min': 0.875, 'z_max': 1.430, 'x_min': -0.265, 'x_max': 0.265, 'y_min': -0.175, 'y_max': 0.165}, 'target_tris': 850, 'lic': 'CC BY-SA 4.0'},
        {'mode': 'add', 'source': 'blend', 'sid': 'sternohyoid_l', 'name': 'Sternohyoid (L)', 'category': 'muscle',
         'objs': ['Sternohyoid muscle.l'], 'bounds': {'z_min': 0.875, 'z_max': 1.430, 'x_min': -0.265, 'x_max': 0.265, 'y_min': -0.175, 'y_max': 0.165}, 'target_tris': 850, 'lic': 'CC BY-SA 4.0'},
        {'mode': 'add', 'source': 'blend', 'sid': 'sternothyroid', 'name': 'Sternothyroid (R)', 'category': 'muscle',
         'objs': ['Sternothyroid muscle.r'], 'bounds': {'z_min': 0.875, 'z_max': 1.430, 'x_min': -0.265, 'x_max': 0.265, 'y_min': -0.175, 'y_max': 0.165}, 'target_tris': 850, 'lic': 'CC BY-SA 4.0'},
        {'mode': 'add', 'source': 'blend', 'sid': 'sternothyroid_l', 'name': 'Sternothyroid (L)', 'category': 'muscle',
         'objs': ['Sternothyroid muscle.l'], 'bounds': {'z_min': 0.875, 'z_max': 1.430, 'x_min': -0.265, 'x_max': 0.265, 'y_min': -0.175, 'y_max': 0.165}, 'target_tris': 850, 'lic': 'CC BY-SA 4.0'},
        {'mode': 'add', 'source': 'blend', 'sid': 'scm', 'name': 'Sternocleidomastoid (R)', 'category': 'muscle',
         'objs': ['Sternocleidomastoid muscle.r'], 'bounds': {'z_min': 0.875, 'z_max': 1.430, 'x_min': -0.265, 'x_max': 0.265, 'y_min': -0.175, 'y_max': 0.165}, 'target_tris': 900, 'lic': 'CC BY-SA 4.0'},
        {'mode': 'add', 'source': 'blend', 'sid': 'scm_l', 'name': 'Sternocleidomastoid (L)', 'category': 'muscle',
         'objs': ['Sternocleidomastoid muscle.l'], 'bounds': {'z_min': 0.875, 'z_max': 1.430, 'x_min': -0.265, 'x_max': 0.265, 'y_min': -0.175, 'y_max': 0.165}, 'target_tris': 900, 'lic': 'CC BY-SA 4.0'},
        {'mode': 'add', 'source': 'blend', 'sid': 'subscapularis', 'name': 'Subscapularis (R)', 'category': 'muscle',
         'objs': ['Subscapularis muscle.r'], 'bounds': {'z_min': 0.875, 'z_max': 1.430, 'x_min': -0.265, 'x_max': 0.265, 'y_min': -0.175, 'y_max': 0.165}, 'target_tris': 950, 'lic': 'CC BY-SA 4.0'},
        {'mode': 'add', 'source': 'blend', 'sid': 'subscapularis_l', 'name': 'Subscapularis (L)', 'category': 'muscle',
         'objs': ['Subscapularis muscle.l'], 'bounds': {'z_min': 0.875, 'z_max': 1.430, 'x_min': -0.265, 'x_max': 0.265, 'y_min': -0.175, 'y_max': 0.165}, 'target_tris': 950, 'lic': 'CC BY-SA 4.0'},
        {'mode': 'add', 'source': 'blend', 'sid': 'infraspinatus', 'name': 'Infraspinatus (R)', 'category': 'muscle',
         'objs': ['Infraspinatus muscle.r'], 'bounds': {'z_min': 0.875, 'z_max': 1.430, 'x_min': -0.265, 'x_max': 0.265, 'y_min': -0.175, 'y_max': 0.165}, 'target_tris': 950, 'lic': 'CC BY-SA 4.0'},
        {'mode': 'add', 'source': 'blend', 'sid': 'infraspinatus_l', 'name': 'Infraspinatus (L)', 'category': 'muscle',
         'objs': ['Infraspinatus muscle.l'], 'bounds': {'z_min': 0.875, 'z_max': 1.430, 'x_min': -0.265, 'x_max': 0.265, 'y_min': -0.175, 'y_max': 0.165}, 'target_tris': 950, 'lic': 'CC BY-SA 4.0'},
        {'mode': 'add', 'source': 'blend', 'sid': 'teres_major', 'name': 'Teres major (R)', 'category': 'muscle',
         'objs': ['Teres major muscle.r'], 'bounds': {'z_min': 0.875, 'z_max': 1.430, 'x_min': -0.265, 'x_max': 0.265, 'y_min': -0.175, 'y_max': 0.165}, 'target_tris': 900, 'lic': 'CC BY-SA 4.0'},
        {'mode': 'add', 'source': 'blend', 'sid': 'teres_major_l', 'name': 'Teres major (L)', 'category': 'muscle',
         'objs': ['Teres major muscle.l'], 'bounds': {'z_min': 0.875, 'z_max': 1.430, 'x_min': -0.265, 'x_max': 0.265, 'y_min': -0.175, 'y_max': 0.165}, 'target_tris': 900, 'lic': 'CC BY-SA 4.0'},
    ],
    'spine_pain': [
        {'mode': 'add', 'source': 'blend', 'sid': 'lat_dorsi', 'name': 'Latissimus dorsi (R)', 'category': 'muscle',
         'objs': ['Latissimus dorsi muscle.r'], 'bounds': {'z_min': 0.800, 'z_max': 1.160, 'x_min': -0.245, 'x_max': 0.245, 'y_min': -0.150, 'y_max': 0.170}, 'target_tris': 950, 'lic': 'CC BY-SA 4.0'},
        {'mode': 'add', 'source': 'blend', 'sid': 'lat_dorsi_l', 'name': 'Latissimus dorsi (L)', 'category': 'muscle',
         'objs': ['Latissimus dorsi muscle.l'], 'bounds': {'z_min': 0.800, 'z_max': 1.160, 'x_min': -0.245, 'x_max': 0.245, 'y_min': -0.150, 'y_max': 0.170}, 'target_tris': 950, 'lic': 'CC BY-SA 4.0'},
        {'mode': 'add', 'source': 'blend', 'sid': 'ext_obl', 'name': 'External oblique (R)', 'category': 'muscle',
         'objs': ['External abdominal oblique muscle.r'], 'bounds': {'z_min': 0.800, 'z_max': 1.160, 'x_min': -0.245, 'x_max': 0.245, 'y_min': -0.150, 'y_max': 0.170}, 'target_tris': 1000, 'lic': 'CC BY-SA 4.0'},
        {'mode': 'add', 'source': 'blend', 'sid': 'ext_obl_l', 'name': 'External oblique (L)', 'category': 'muscle',
         'objs': ['External abdominal oblique muscle.l'], 'bounds': {'z_min': 0.800, 'z_max': 1.160, 'x_min': -0.245, 'x_max': 0.245, 'y_min': -0.150, 'y_max': 0.170}, 'target_tris': 1000, 'lic': 'CC BY-SA 4.0'},
        {'mode': 'add', 'source': 'blend', 'sid': 'int_obl', 'name': 'Internal oblique (R)', 'category': 'muscle',
         'objs': ['Internal abdominal oblique muscle.r'], 'bounds': {'z_min': 0.800, 'z_max': 1.160, 'x_min': -0.245, 'x_max': 0.245, 'y_min': -0.150, 'y_max': 0.170}, 'target_tris': 1000, 'lic': 'CC BY-SA 4.0'},
        {'mode': 'add', 'source': 'blend', 'sid': 'int_obl_l', 'name': 'Internal oblique (L)', 'category': 'muscle',
         'objs': ['Internal abdominal oblique muscle.l'], 'bounds': {'z_min': 0.800, 'z_max': 1.160, 'x_min': -0.245, 'x_max': 0.245, 'y_min': -0.150, 'y_max': 0.170}, 'target_tris': 1000, 'lic': 'CC BY-SA 4.0'},
        {'mode': 'add', 'source': 'blend', 'sid': 'transversus_abd', 'name': 'Transversus abdominis (R)', 'category': 'muscle',
         'objs': ['Transversus abdominis muscle.r'], 'bounds': {'z_min': 0.800, 'z_max': 1.160, 'x_min': -0.245, 'x_max': 0.245, 'y_min': -0.150, 'y_max': 0.170}, 'target_tris': 1000, 'lic': 'CC BY-SA 4.0'},
        {'mode': 'add', 'source': 'blend', 'sid': 'transversus_abd_l', 'name': 'Transversus abdominis (L)', 'category': 'muscle',
         'objs': ['Transversus abdominis muscle.l'], 'bounds': {'z_min': 0.800, 'z_max': 1.160, 'x_min': -0.245, 'x_max': 0.245, 'y_min': -0.150, 'y_max': 0.170}, 'target_tris': 1000, 'lic': 'CC BY-SA 4.0'},
        {'mode': 'add', 'source': 'blend', 'sid': 'iliacus', 'name': 'Iliacus (R)', 'category': 'muscle',
         'objs': ['Iliacus muscle.r'], 'bounds': {'z_min': 0.800, 'z_max': 1.160, 'x_min': -0.245, 'x_max': 0.245, 'y_min': -0.150, 'y_max': 0.170}, 'target_tris': 950, 'lic': 'CC BY-SA 4.0'},
        {'mode': 'add', 'source': 'blend', 'sid': 'iliacus_l', 'name': 'Iliacus (L)', 'category': 'muscle',
         'objs': ['Iliacus muscle.l'], 'bounds': {'z_min': 0.800, 'z_max': 1.160, 'x_min': -0.245, 'x_max': 0.245, 'y_min': -0.150, 'y_max': 0.170}, 'target_tris': 950, 'lic': 'CC BY-SA 4.0'},
        {'mode': 'add', 'source': 'blend', 'sid': 'glut_min', 'name': 'Gluteus minimus (R)', 'category': 'muscle',
         'objs': ['Gluteus minimus muscle.r'], 'bounds': {'z_min': 0.800, 'z_max': 1.160, 'x_min': -0.245, 'x_max': 0.245, 'y_min': -0.150, 'y_max': 0.170}, 'target_tris': 950, 'lic': 'CC BY-SA 4.0'},
        {'mode': 'add', 'source': 'blend', 'sid': 'glut_min_l', 'name': 'Gluteus minimus (L)', 'category': 'muscle',
         'objs': ['Gluteus minimus muscle.l'], 'bounds': {'z_min': 0.800, 'z_max': 1.160, 'x_min': -0.245, 'x_max': 0.245, 'y_min': -0.150, 'y_max': 0.170}, 'target_tris': 950, 'lic': 'CC BY-SA 4.0'},
        {'mode': 'add', 'source': 'blend', 'sid': 'diaphragm', 'name': 'Diaphragm', 'category': 'muscle',
         'objs': ['Diaphragm'], 'bounds': {'z_min': 0.800, 'z_max': 1.160, 'x_min': -0.245, 'x_max': 0.245, 'y_min': -0.150, 'y_max': 0.170}, 'target_tris': 1200, 'lic': 'CC BY-SA 4.0'},
    ],
    'hip': [
        # Repairs
        {'mode': 'repair', 'source': 'blend', 'sid': 'external_anal_sphincter', 'name': 'External anal sphincter', 'category': 'muscle',
         'objs': ['External anal sphincter.r', 'External anal sphincter.l'], 'bounds': None, 'target_tris': 900, 'per_obj': True, 'lic': 'CC BY-SA 4.0'},
        {'mode': 'repair', 'source': 'blend', 'sid': 'sacrotuberous', 'name': 'Sacrotuberous ligament', 'category': 'ligament',
         'objs': ['Sacrotuberous ligament.r'], 'bounds': None, 'target_tris': 1100, 'lic': 'CC BY-SA 4.0'},
        {'mode': 'repair', 'source': 'blend', 'sid': 'sacrotuberous_l', 'name': 'Sacrotuberous ligament (L)', 'category': 'ligament',
         'objs': ['Sacrotuberous ligament.l'], 'bounds': None, 'target_tris': 1100, 'lic': 'CC BY-SA 4.0'},
        {'mode': 'repair', 'source': 'blend', 'sid': 'sacrospinous', 'name': 'Sacrospinous ligament', 'category': 'ligament',
         'objs': ['Sacrospinous ligament.r'], 'bounds': None, 'target_tris': 900, 'lic': 'CC BY-SA 4.0'},
        {'mode': 'repair', 'source': 'blend', 'sid': 'sacrospinous_l', 'name': 'Sacrospinous ligament (L)', 'category': 'ligament',
         'objs': ['Sacrospinous ligament.l'], 'bounds': None, 'target_tris': 900, 'lic': 'CC BY-SA 4.0'},
        {'mode': 'repair', 'source': 'blend', 'sid': 'triradiate', 'name': 'Triradiate cartilage', 'category': 'cartilage',
         'objs': ['Triradiate cartilage.r'], 'bounds': None, 'target_tris': 1100, 'lic': 'CC BY-SA 4.0'},
        {'mode': 'repair', 'source': 'blend', 'sid': 'triradiate_l', 'name': 'Triradiate cartilage (L)', 'category': 'cartilage',
         'objs': ['Triradiate cartilage.l'], 'bounds': None, 'target_tris': 1100, 'lic': 'CC BY-SA 4.0'},
        # Additions: mirrored zona_l + L3-L5 lumbar paraspinals
        {'mode': 'add', 'source': 'mirror_zona', 'sid': 'zona_l', 'name': 'Zona orbicularis (L)', 'category': 'ligament', 'lic': 'CC BY-SA 4.0'},
        {'mode': 'add', 'source': 'blend', 'sid': 'multifidus_lumb', 'name': 'Multifidus lumborum (R)', 'category': 'muscle',
         'objs': ['Multifidus lumborum muscle.r'], 'bounds': {'z_min': 0.850, 'z_max': 1.125, 'x_min': -0.250, 'x_max': 0.250, 'y_min': -0.160, 'y_max': 0.180}, 'target_tris': 950, 'lic': 'CC BY-SA 4.0'},
        {'mode': 'add', 'source': 'blend', 'sid': 'multifidus_lumb_l', 'name': 'Multifidus lumborum (L)', 'category': 'muscle',
         'objs': ['Multifidus lumborum muscle.l'], 'bounds': {'z_min': 0.850, 'z_max': 1.125, 'x_min': -0.250, 'x_max': 0.250, 'y_min': -0.160, 'y_max': 0.180}, 'target_tris': 950, 'lic': 'CC BY-SA 4.0'},
        {'mode': 'add', 'source': 'blend', 'sid': 'longissimus_thor', 'name': 'Longissimus thoracis (R)', 'category': 'muscle',
         'objs': ['Longissimus thoracis muscle.r'], 'bounds': {'z_min': 0.850, 'z_max': 1.125, 'x_min': -0.250, 'x_max': 0.250, 'y_min': -0.160, 'y_max': 0.180}, 'target_tris': 950, 'lic': 'CC BY-SA 4.0'},
        {'mode': 'add', 'source': 'blend', 'sid': 'longissimus_thor_l', 'name': 'Longissimus thoracis (L)', 'category': 'muscle',
         'objs': ['Longissimus thoracis muscle.l'], 'bounds': {'z_min': 0.850, 'z_max': 1.125, 'x_min': -0.250, 'x_max': 0.250, 'y_min': -0.160, 'y_max': 0.180}, 'target_tris': 950, 'lic': 'CC BY-SA 4.0'},
        {'mode': 'add', 'source': 'blend', 'sid': 'iliocostalis_lumb', 'name': 'Iliocostalis lumborum (R)', 'category': 'muscle',
         'objs': ['Iliocostalis lumborum muscle.r'], 'bounds': {'z_min': 0.850, 'z_max': 1.125, 'x_min': -0.250, 'x_max': 0.250, 'y_min': -0.160, 'y_max': 0.180}, 'target_tris': 950, 'lic': 'CC BY-SA 4.0'},
        {'mode': 'add', 'source': 'blend', 'sid': 'iliocostalis_lumb_l', 'name': 'Iliocostalis lumborum (L)', 'category': 'muscle',
         'objs': ['Iliocostalis lumborum muscle.l'], 'bounds': {'z_min': 0.850, 'z_max': 1.125, 'x_min': -0.250, 'x_max': 0.250, 'y_min': -0.160, 'y_max': 0.180}, 'target_tris': 950, 'lic': 'CC BY-SA 4.0'},
    ],
    'lower_limb': [
        # Repairs
        {'mode': 'repair', 'source': 'blend', 'sid': 'ext_digitorum_brev', 'name': 'Extensor digitorum brevis (R)', 'category': 'muscle',
         'objs': ['Extensor digitorum brevis.r'], 'bounds': None, 'target_tris': 1200, 'per_comp': True, 'lic': 'CC BY-SA 4.0'},
        {'mode': 'repair', 'source': 'blend', 'sid': 'ext_digitorum_brev_l', 'name': 'Extensor digitorum brevis (L)', 'category': 'muscle',
         'objs': ['Extensor digitorum brevis.l'], 'bounds': None, 'target_tris': 1200, 'per_comp': True, 'lic': 'CC BY-SA 4.0'},
        # Additions: proximal thigh / hip continuity (z_max=0.840 matches catalog_lower_limb.py Z_MAX to preserve pod vp16 grid)
        {'mode': 'add', 'source': 'blend', 'sid': 'add_brevis', 'name': 'Adductor brevis (R)', 'category': 'muscle',
         'objs': ['Adductor brevis.r'], 'bounds': {'z_min': 0.000, 'z_max': 0.840, 'x_min': -0.230, 'x_max': 0.230, 'y_min': -0.180, 'y_max': 0.180}, 'target_tris': 950, 'lic': 'CC BY-SA 4.0'},
        {'mode': 'add', 'source': 'blend', 'sid': 'add_brevis_l', 'name': 'Adductor brevis (L)', 'category': 'muscle',
         'objs': ['Adductor brevis.l'], 'bounds': {'z_min': 0.000, 'z_max': 0.840, 'x_min': -0.230, 'x_max': 0.230, 'y_min': -0.180, 'y_max': 0.180}, 'target_tris': 950, 'lic': 'CC BY-SA 4.0'},
        {'mode': 'add', 'source': 'blend', 'sid': 'pectineus', 'name': 'Pectineus (R)', 'category': 'muscle',
         'objs': ['Pectineus muscle.r'], 'bounds': {'z_min': 0.000, 'z_max': 0.840, 'x_min': -0.230, 'x_max': 0.230, 'y_min': -0.180, 'y_max': 0.180}, 'target_tris': 900, 'lic': 'CC BY-SA 4.0'},
        {'mode': 'add', 'source': 'blend', 'sid': 'pectineus_l', 'name': 'Pectineus (L)', 'category': 'muscle',
         'objs': ['Pectineus muscle.l'], 'bounds': {'z_min': 0.000, 'z_max': 0.840, 'x_min': -0.230, 'x_max': 0.230, 'y_min': -0.180, 'y_max': 0.180}, 'target_tris': 900, 'lic': 'CC BY-SA 4.0'},
        {'mode': 'add', 'source': 'blend', 'sid': 'glut_max', 'name': 'Gluteus maximus (R)', 'category': 'muscle',
         'objs': ['Gluteus maximus muscle.r'], 'bounds': {'z_min': 0.000, 'z_max': 0.840, 'x_min': -0.230, 'x_max': 0.230, 'y_min': -0.180, 'y_max': 0.180}, 'target_tris': 950, 'lic': 'CC BY-SA 4.0'},
        {'mode': 'add', 'source': 'blend', 'sid': 'glut_max_l', 'name': 'Gluteus maximus (L)', 'category': 'muscle',
         'objs': ['Gluteus maximus muscle.l'], 'bounds': {'z_min': 0.000, 'z_max': 0.840, 'x_min': -0.230, 'x_max': 0.230, 'y_min': -0.180, 'y_max': 0.180}, 'target_tris': 950, 'lic': 'CC BY-SA 4.0'},
        {'mode': 'add', 'source': 'blend', 'sid': 'quadratus_fem', 'name': 'Quadratus femoris (R)', 'category': 'muscle',
         'objs': ['Quadratus femoris muscle.r'], 'bounds': {'z_min': 0.000, 'z_max': 0.840, 'x_min': -0.230, 'x_max': 0.230, 'y_min': -0.180, 'y_max': 0.180}, 'target_tris': 850, 'lic': 'CC BY-SA 4.0'},
        {'mode': 'add', 'source': 'blend', 'sid': 'quadratus_fem_l', 'name': 'Quadratus femoris (L)', 'category': 'muscle',
         'objs': ['Quadratus femoris muscle.l'], 'bounds': {'z_min': 0.000, 'z_max': 0.840, 'x_min': -0.230, 'x_max': 0.230, 'y_min': -0.180, 'y_max': 0.180}, 'target_tris': 850, 'lic': 'CC BY-SA 4.0'},
        {'mode': 'add', 'source': 'blend', 'sid': 'med_fem_im_septum', 'name': 'Medial femoral intermuscular septum (R)', 'category': 'fascia',
         'objs': ['Medial femoral intermuscular septum.r'], 'bounds': {'z_min': 0.000, 'z_max': 0.840, 'x_min': -0.230, 'x_max': 0.230, 'y_min': -0.180, 'y_max': 0.180},
         'target_tris': 900, 'sheet_thickness': 0.00065, 'lic': 'CC BY-SA 4.0'},
        {'mode': 'add', 'source': 'blend', 'sid': 'med_fem_im_septum_l', 'name': 'Medial femoral intermuscular septum (L)', 'category': 'fascia',
         'objs': ['Medial femoral intermuscular septum.l'], 'bounds': {'z_min': 0.000, 'z_max': 0.840, 'x_min': -0.230, 'x_max': 0.230, 'y_min': -0.180, 'y_max': 0.180},
         'target_tris': 900, 'sheet_thickness': 0.00065, 'lic': 'CC BY-SA 4.0'},
        {'mode': 'add', 'source': 'blend', 'sid': 'lat_fem_im_septum', 'name': 'Lateral femoral intermuscular septum (R)', 'category': 'fascia',
         'objs': ['Lateral femoral intermuscular septum.r'], 'bounds': {'z_min': 0.000, 'z_max': 0.840, 'x_min': -0.230, 'x_max': 0.230, 'y_min': -0.180, 'y_max': 0.180},
         'target_tris': 900, 'sheet_thickness': 0.00065, 'lic': 'CC BY-SA 4.0'},
        {'mode': 'add', 'source': 'blend', 'sid': 'lat_fem_im_septum_l', 'name': 'Lateral femoral intermuscular septum (L)', 'category': 'fascia',
         'objs': ['Lateral femoral intermuscular septum.l'], 'bounds': {'z_min': 0.000, 'z_max': 0.840, 'x_min': -0.230, 'x_max': 0.230, 'y_min': -0.180, 'y_max': 0.180},
         'target_tris': 900, 'sheet_thickness': 0.00065, 'lic': 'CC BY-SA 4.0'},
    ],
}

# ---------------------------------------------------------------------------
# Mode 1: Blender extraction
# ---------------------------------------------------------------------------
def run_blender_extract() -> None:
    import bmesh
    import bpy

    blend_path = Path(bpy.data.filepath)
    if not blend_path.exists():
        raise FileNotFoundError(f'Startup.blend not open: {blend_path}')
    size = blend_path.stat().st_size
    h = hashlib.sha256()
    with blend_path.open('rb') as fp:
        for chunk in iter(lambda: fp.read(1024 * 1024), b''):
            h.update(chunk)
    if size != STARTUP_BLEND_SIZE or h.hexdigest() != STARTUP_BLEND_SHA256:
        raise RuntimeError(f'Startup.blend mismatch: size={size}, sha256={h.hexdigest()}')

    want_objs: set[str] = set()
    for pod, specs in PATCH_SPECS.items():
        for sp in specs:
            if sp['source'] == 'blend':
                for nm in sp['objs']:
                    if NC_BLOCKED_RE.search(nm):
                        raise RuntimeError(f'CC-BY-NC blocked object requested in {pod}:{sp["sid"]}: {nm}')
                    want_objs.add(nm)

    # Also grab muscle attachment helper objects (.o*/.e*) for fibre orientation
    all_names = list(bpy.data.objects.keys())
    att_prefixes = tuple(sorted({
        re.sub(r'\.(r|l)$', '', nm) + '.' for nm in want_objs if 'muscle' in nm.lower() or nm in (
            'Diaphragm', 'Adductor brevis.r', 'Adductor brevis.l',
            'Extensor digitorum brevis.r', 'Extensor digitorum brevis.l',
        )
    }))
    att_names = [
        nm for nm in all_names
        if nm.startswith(att_prefixes)
        and re.search(r'\.(o|e|ol|or|el|er)\d*[rl]?$', nm, re.I)
        and not NC_BLOCKED_RE.search(nm)
    ]

    deps = bpy.context.evaluated_depsgraph_get()
    arrays: dict[str, np.ndarray] = {}
    meta_objs: dict[str, Any] = {}
    meta_atts: list[str] = []

    for nm in sorted(want_objs):
        o = bpy.data.objects.get(nm)
        if o is None:
            raise RuntimeError(f'Missing object in Startup.blend: {nm}')
        eo = o.evaluated_get(deps)
        me = bpy.data.meshes.new_from_object(eo)
        me.transform(o.matrix_world)
        mat_names = [m.name if m else '' for m in o.data.materials] if hasattr(o.data, 'materials') else []
        bm = bmesh.new()
        bm.from_mesh(me)
        bmesh.ops.triangulate(bm, faces=bm.faces[:])
        bm.verts.ensure_lookup_table()
        V = np.array([v.co[:] for v in bm.verts], dtype=np.float32)
        F = np.array([[v.index for v in f.verts] for f in bm.faces], dtype=np.int32)
        FL = np.zeros(len(bm.faces), dtype=np.uint8)
        for fi, f in enumerate(bm.faces):
            mn = mat_names[f.material_index].lower() if f.material_index < len(mat_names) else ''
            if 'tendon' in mn or 'aponeur' in mn:
                FL[fi] = 1
            elif 'cartilage' in mn:
                FL[fi] = 2
        bm.free()
        bpy.data.meshes.remove(me)
        if len(V) == 0 or len(F) == 0:
            raise RuntimeError(f'Empty triangulated mesh for {nm}')
        key = hashlib.md5(nm.encode('utf-8')).hexdigest()[:12]
        arrays[f'obj_{key}__V'] = V
        arrays[f'obj_{key}__F'] = F
        arrays[f'obj_{key}__FL'] = FL
        meta_objs[nm] = {
            'key': key,
            'nv': int(len(V)),
            'nf': int(len(F)),
            'fl1': int((FL == 1).sum()),
            'fl2': int((FL == 2).sum()),
            'bmin': [round(float(x), 5) for x in V.min(0)],
            'bmax': [round(float(x), 5) for x in V.max(0)],
        }

    for nm in sorted(att_names):
        o = bpy.data.objects.get(nm)
        if o is None or o.type != 'MESH' or not o.data or len(o.data.vertices) == 0:
            continue
        mw = o.matrix_world
        pts = np.array([(mw @ v.co)[:] for v in o.data.vertices], dtype=np.float32)
        key = hashlib.md5(nm.encode('utf-8')).hexdigest()[:12]
        arrays[f'att_{key}'] = pts
        meta_atts.append(nm)

    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(RAW_NPZ, **arrays)
    RAW_JSON.write_text(json.dumps({
        'blendSha256': STARTUP_BLEND_SHA256,
        'blendSize': STARTUP_BLEND_SIZE,
        'objects': meta_objs,
        'attachments': {nm: hashlib.md5(nm.encode('utf-8')).hexdigest()[:12] for nm in meta_atts},
    }, indent=2))
    print(f'[patch_whole_body:blender] Exported {len(meta_objs)} objects + {len(meta_atts)} attachments -> {RAW_NPZ}')


# ---------------------------------------------------------------------------
# Mode 2: Patch raw GLBs losslessly + update manifests + provenance + pack
# ---------------------------------------------------------------------------
def _read_glb(path: Path) -> tuple[dict[str, Any], bytes]:
    with path.open('rb') as f:
        magic, ver, _ = struct.unpack('<4sII', f.read(12))
        if magic != b'glTF' or ver != 2:
            raise RuntimeError(f'Bad GLB header: {path}')
        clen, ctype = struct.unpack('<II', f.read(8))
        assert ctype == 0x4E4F534A
        j = json.loads(f.read(clen))
        blen, btype = struct.unpack('<II', f.read(8))
        assert btype == 0x004E4942
        bn = f.read(blen)
    return j, bn


def _extract_acc(j: dict[str, Any], bn: bytes, acc_idx: int) -> np.ndarray:
    acc = j['accessors'][acc_idx]
    bv = j['bufferViews'][acc['bufferView']]
    off = bv.get('byteOffset', 0) + acc.get('byteOffset', 0)
    cc = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4}[acc['type']]
    dt = {5126: np.float32, 5123: np.uint16, 5125: np.uint32}[acc['componentType']]
    arr = np.frombuffer(bn, dtype=dt, count=acc['count'] * cc, offset=off).copy()
    return arr.reshape(acc['count'], cc) if cc > 1 else arr


def _read_mesh_record(j: dict[str, Any], bn: bytes, node_idx: int) -> dict[str, Any]:
    node = j['nodes'][node_idx]
    mesh = j['meshes'][node['mesh']]
    pr = mesh['primitives'][0]
    attrs_raw = {}
    for k, aidx in pr['attributes'].items():
        attrs_raw[k] = (_extract_acc(j, bn, aidx), dict(j['accessors'][aidx]))
    indices = _extract_acc(j, bn, pr['indices'])
    idx_meta = dict(j['accessors'][pr['indices']])
    return {
        'name': node.get('name', mesh.get('name', '')),
        'node_extras': dict(node.get('extras') or {}),
        'mesh_extras': dict(mesh.get('extras')) if isinstance(mesh.get('extras'), dict) else None,
        'attrs_raw': attrs_raw,
        'indices': indices,
        'idx_meta': idx_meta,
    }


def _write_glb_records(records: list[dict[str, Any]], path: Path, generator: str = 'sonobody-v5.5.3-patched') -> None:
    bin_buf = bytearray()
    views: list[dict[str, Any]] = []
    accs: list[dict[str, Any]] = []
    meshes: list[dict[str, Any]] = []
    nodes: list[dict[str, Any]] = []

    def add_acc(arr: np.ndarray, meta: dict[str, Any], target: int = 34962) -> int:
        while len(bin_buf) % 4:
            bin_buf.append(0)
        off = len(bin_buf)
        raw_b = np.ascontiguousarray(arr).tobytes()
        bin_buf.extend(raw_b)
        v = {'buffer': 0, 'byteOffset': off, 'byteLength': len(raw_b), 'target': target}
        views.append(v)
        a = {
            'bufferView': len(views) - 1,
            'componentType': int(meta['componentType']),
            'count': int(meta['count']),
            'type': meta['type'],
        }
        if meta.get('normalized'):
            a['normalized'] = True
        if 'min' in meta:
            a['min'] = meta['min']
        if 'max' in meta:
            a['max'] = meta['max']
        accs.append(a)
        return len(accs) - 1

    for rec in records:
        pr_attrs = {}
        for k in ('POSITION', 'NORMAL', 'TEXCOORD_0', 'TEXCOORD_1', 'COLOR_0'):
            if k in rec['attrs_raw']:
                arr, meta = rec['attrs_raw'][k]
                pr_attrs[k] = add_acc(arr, meta, target=34962)
        idx_acc = add_acc(rec['indices'], rec['idx_meta'], target=34963)
        m_obj: dict[str, Any] = {'name': rec['name'], 'primitives': [{'attributes': pr_attrs, 'indices': idx_acc, 'mode': 4}]}
        if rec['mesh_extras'] is not None:
            m_obj['extras'] = dict(rec['mesh_extras'])
        meshes.append(m_obj)
        nodes.append({'name': rec['name'], 'mesh': len(meshes) - 1, 'extras': dict(rec['node_extras'])})

    gltf = {
        'asset': {'version': '2.0', 'generator': generator},
        'scene': 0,
        'scenes': [{'nodes': list(range(len(nodes)))}],
        'nodes': nodes,
        'meshes': meshes,
        'accessors': accs,
        'bufferViews': views,
        'buffers': [{'byteLength': len(bin_buf)}],
    }
    js = json.dumps(gltf, separators=(',', ':')).encode('utf-8')
    js += b' ' * ((4 - len(js) % 4) % 4)
    bn = bytes(bin_buf) + b'\x00' * ((4 - len(bin_buf) % 4) % 4)
    with path.open('wb') as f:
        f.write(struct.pack('<III', 0x46546C67, 2, 12 + 8 + len(js) + 8 + len(bn)))
        f.write(struct.pack('<II', len(js), 0x4E4F534A))
        f.write(js)
        f.write(struct.pack('<II', len(bn), 0x004E4942))
        f.write(bn)


def _pack_new_record(sid: str, name: str, cat: str, Vt: np.ndarray, F: np.ndarray, attrs: dict[str, np.ndarray], keep_mesh_extras: bool = False) -> dict[str, Any]:
    V32 = np.asarray(Vt, dtype=np.float32)
    N32 = np.asarray(attrs['normal'], dtype=np.float32)
    fib = np.asarray(attrs.get('fiber', np.zeros((len(V32), 3))), dtype=np.float32)
    fu = np.asarray(attrs.get('fiberu', np.zeros(len(V32))), dtype=np.float32)
    col = np.stack([
        np.asarray(attrs.get('tendon', np.zeros(len(V32))), dtype=np.float32),
        np.asarray(attrs.get('ao', np.ones(len(V32))), dtype=np.float32),
        np.asarray(attrs.get('aux', np.zeros(len(V32))), dtype=np.float32),
        np.ones(len(V32), dtype=np.float32),
    ], axis=1)
    col = np.clip(col, 0.0, 1.0).astype(np.float32)
    uv0 = fib[:, :2].astype(np.float32)
    uv1 = np.stack([fib[:, 2], fu], axis=1).astype(np.float32)
    idx_dt = np.uint32 if len(V32) > 65535 else np.uint16
    idx = np.asarray(F, dtype=idx_dt).ravel()
    idx_ct = 5125 if idx_dt == np.uint32 else 5123
    extras = {'id': sid, 'name': name, 'category': cat}
    return {
        'name': sid,
        'node_extras': dict(extras),
        'mesh_extras': dict(extras) if keep_mesh_extras else None,
        'attrs_raw': {
            'POSITION': (V32, {'componentType': 5126, 'count': len(V32), 'type': 'VEC3', 'min': V32.min(0).tolist(), 'max': V32.max(0).tolist()}),
            'NORMAL': (N32, {'componentType': 5126, 'count': len(N32), 'type': 'VEC3'}),
            'TEXCOORD_0': (uv0, {'componentType': 5126, 'count': len(uv0), 'type': 'VEC2'}),
            'TEXCOORD_1': (uv1, {'componentType': 5126, 'count': len(uv1), 'type': 'VEC2'}),
            'COLOR_0': (col, {'componentType': 5126, 'count': len(col), 'type': 'VEC4'}),
        },
        'indices': idx,
        'idx_meta': {'componentType': idx_ct, 'count': len(idx), 'type': 'SCALAR'},
    }


def _to_three(V: np.ndarray, orig: np.ndarray) -> np.ndarray:
    p = np.asarray(V, dtype=np.float64) - orig
    return np.stack([p[:, 0], p[:, 2], -p[:, 1]], axis=1)


def _to_blender(Vt: np.ndarray, orig: np.ndarray) -> np.ndarray:
    p = np.asarray(Vt, dtype=np.float64)
    return np.stack([p[:, 0] + orig[0], -p[:, 2] + orig[1], p[:, 1] + orig[2]], axis=1)


def _combine_watertight(parts: list[Any]) -> Any:
    import manifold3d
    import trimesh
    from mesh_repair import is_strictly_welded_manifold_watertight

    good = []
    for p in parts:
        if len(p.faces) < 4:
            continue
        if p.is_watertight and p.volume < 0:
            p = p.copy()
            p.faces = p.faces[:, ::-1].copy()
        good.append(p)
    if not good:
        raise RuntimeError('No valid components to combine')
    if len(good) == 1:
        return good[0]
    mfs = []
    for p in good:
        try:
            mm = manifold3d.Manifold(manifold3d.Mesh(np.asarray(p.vertices, np.float32), np.asarray(p.faces, np.uint32)))
            if mm.status() == manifold3d.Error.NoError and mm.num_tri() >= 4:
                mfs.append(mm)
        except Exception:
            pass
    if len(mfs) == len(good):
        try:
            comb = manifold3d.Manifold.batch_boolean(mfs, manifold3d.OpType.Add)
            if comb.status() == manifold3d.Error.NoError and comb.num_tri() >= 4:
                om = comb.to_mesh()
                res = trimesh.Trimesh(om.vert_properties[:, :3], om.tri_verts, process=False, validate=False)
                if res.volume < 0:
                    res.faces = res.faces[:, ::-1].copy()
                if is_strictly_welded_manifold_watertight(res):
                    return res
        except Exception:
            pass
    return trimesh.util.concatenate(good)


def _repair_multicomp_raw(V: np.ndarray, F: np.ndarray, sid: str, cat: str, total_budget: int, min_comp_faces: int = 8) -> tuple[np.ndarray, np.ndarray]:
    """Split raw mesh without destroying bilateral shells, repair each component cleanly, and combine."""
    import trimesh
    from lossless_geometry import repair_to_watertight_solid, simplify_solid_budget

    m_raw = trimesh.Trimesh(V, F, process=True, validate=False)
    comps = [c for c in m_raw.split(only_watertight=False) if len(c.faces) >= min_comp_faces]
    if not comps:
        comps = [m_raw]
    comps.sort(key=lambda c: len(c.faces), reverse=True)
    # Allocate budget proportionally with floor so small bilateral cavities/slips are preserved
    sum_f = max(sum(len(c.faces) for c in comps), 1)
    repaired = []
    for ci, c in enumerate(comps):
        share = max(64, int(round(total_budget * (len(c.faces) / sum_f))))
        Vc, Fc = repair_to_watertight_solid(np.asarray(c.vertices), np.asarray(c.faces), f'{sid}__c{ci}', cat, max(share, 120), allow_remesh=True)
        if len(Fc) >= 4:
            mc = trimesh.Trimesh(Vc, Fc, process=False, validate=False)
            if mc.is_watertight and mc.volume < 0:
                Fc = Fc[:, ::-1].copy()
                mc = trimesh.Trimesh(Vc, Fc, process=False, validate=False)
            repaired.append(mc)
    comb = _combine_watertight(repaired)
    if len(comb.faces) > int(total_budget * 1.15):
        V2, F2 = simplify_solid_budget(np.asarray(comb.vertices), np.asarray(comb.faces), total_budget, sid, cat, min_tris=max(64, min(total_budget // 2, len(comb.faces) // 3)))
        return V2, F2
    return np.asarray(comb.vertices, dtype=np.float64), np.asarray(comb.faces, dtype=np.int64)


def _bake_single_ao(Vt: np.ndarray, F: np.ndarray, normals: np.ndarray, other_meshes: list[Any], n_rays: int = 12) -> np.ndarray:
    """Lightweight ray AO for a single patched/added mesh without mutating untouched meshes."""
    import trimesh
    if not other_meshes:
        return np.ones(len(Vt), dtype=np.float64)
    # Filter to nearby meshes only
    lo = Vt.min(0) - 0.08
    hi = Vt.max(0) + 0.08
    near = [m for m in other_meshes if np.all(m.bounds[1] >= lo) and np.all(m.bounds[0] <= hi)]
    if not near:
        return np.ones(len(Vt), dtype=np.float64)
    try:
        occ = trimesh.util.concatenate(near)
        # Hemisphere rays around vertex normal (Fibonacci cap)
        phi = np.pi * (3.0 - np.sqrt(5.0))
        dirs_ref = []
        for i in range(n_rays):
            z = 0.25 + 0.72 * (i + 0.5) / n_rays
            r = np.sqrt(max(0.0, 1.0 - z * z))
            th = phi * i
            dirs_ref.append([r * np.cos(th), r * np.sin(th), z])
        dirs_ref = np.asarray(dirs_ref, dtype=np.float64)

        # Subsample vertices for speed, interpolate via KDTree
        stride = max(1, len(Vt) // 300)
        sub_i = np.arange(0, len(Vt), stride)
        Vp = Vt[sub_i]
        Np = normals[sub_i]
        # Build tangent frames
        ref = np.where(np.abs(Np[:, 0:1]) < 0.85, np.array([[1.0, 0.0, 0.0]]), np.array([[0.0, 1.0, 0.0]]))
        T1 = np.cross(Np, ref)
        T1 /= np.maximum(np.linalg.norm(T1, axis=1, keepdims=True), 1e-12)
        T2 = np.cross(Np, T1)

        hits = np.zeros(len(sub_i), dtype=np.float64)
        origins = Vp + Np * 0.0012
        # Sample 6 rays per vertex to keep runtime fast
        sel_dirs = dirs_ref[::2]
        for dr in sel_dirs:
            ray_d = dr[0] * T1 + dr[1] * T2 + dr[2] * Np
            _, idx_ray, _ = occ.ray.intersects_id(origins, ray_d, multiple_hits=False, return_locations=True)
            # Note: treat any hit within 55 mm as occluded
            if len(idx_ray) > 0:
                hits[idx_ray] += 1.0
        ao_sub = np.clip(1.0 - 0.55 * (hits / len(sel_dirs)), 0.35, 1.0)
        if len(sub_i) == len(Vt):
            return ao_sub
        from scipy.spatial import cKDTree
        _, nn = cKDTree(Vp).query(Vt)
        return ao_sub[nn]
    except Exception:
        return np.ones(len(Vt), dtype=np.float64)


def _vp16_stats(V: np.ndarray, F: np.ndarray, all_lo: np.ndarray, step16: float, is_sheet: bool = False) -> tuple[int, int, int]:
    Vq = np.round((V - all_lo) / step16)
    _, invq = np.unique(Vq, axis=0, return_inverse=True)
    fq = invq[F]
    q_degen = int(np.sum((fq[:, 0] == fq[:, 1]) | (fq[:, 1] == fq[:, 2]) | (fq[:, 2] == fq[:, 0])))
    qcross = np.cross(Vq[F[:, 1]] - Vq[F[:, 0]], Vq[F[:, 2]] - Vq[F[:, 0]])
    q_coll = int(np.sum(np.sum(qcross * qcross, axis=1) < 0.25))
    eq = np.sort(np.vstack([fq[:, [0, 1]], fq[:, [1, 2]], fq[:, [2, 0]]]), axis=1)
    _, cq = np.unique(eq, axis=0, return_counts=True)
    q_nm = int((cq > 2).sum())
    q_op = 0 if is_sheet else int((cq == 1).sum())
    return q_degen + q_coll, q_op, q_nm


def run_patch(only_pods: list[str] | None = None) -> None:
    import trimesh
    from scipy.spatial import cKDTree

    from config import POD_SPECS, PROVENANCE_PATH, pod_manifest_path, pod_raw_glb_path
    from lossless_geometry import (
        compute_fl_vertex_weights,
        crop_watertight_or_whole,
        load_mesh_preserve_fl,
        repair_to_watertight_solid,
        simplify_solid_budget,
        transfer_vertex_scalar_nearest,
    )
    from mesh_repair import (
        is_strictly_welded_manifold_watertight,
        quantization_safe_polish_scene,
        welded_topology_stats,
    )
    from process import cotan_laplacian, fibre_field, smooth_scalar, tube_fibre, vertex_normals
    from process_neck_bp import keep_multi_for
    from sheet_utils import extrude_surface_to_thin_sheet, mean_sheet_thickness

    if not RAW_NPZ.exists() or not RAW_JSON.exists():
        raise FileNotFoundError(f'Missing {RAW_NPZ}. Run Blender extraction first.')

    raw_npz = np.load(RAW_NPZ)
    raw_meta = json.loads(RAW_JSON.read_text())
    obj_meta = raw_meta['objects']
    att_map = raw_meta['attachments']
    att_all = {nm: raw_npz[f'att_{k}'].astype(np.float64) for nm, k in att_map.items()}

    # Load fixed Step 1 neck_bp_v1_raw.glb once for head_face copies
    neck_orig = np.asarray(POD_SPECS['neck_bp']['origin_blender'], dtype=np.float64)
    neck_j, neck_bn = _read_glb(pod_raw_glb_path('neck_bp'))
    neck_by_sid: dict[str, dict[str, Any]] = {}
    for ni in range(len(neck_j['nodes'])):
        rec = _read_mesh_record(neck_j, neck_bn, ni)
        neck_by_sid[rec['name']] = rec

    prov_doc = json.loads(PROVENANCE_PATH.read_text())
    prov_by_key = {(s['region'], s['id']): s for s in prov_doc['structures']}
    neck_lossless = json.loads((CACHE_DIR / 'neck_bp_lossless.json').read_text())
    neck_lossless_by_id = {s['id']: s for s in neck_lossless['structures']}

    audit_out: dict[str, Any] = json.loads(AUDIT_JSON.read_text()) if AUDIT_JSON.exists() else {'pods': {}}
    audit_out.setdefault('pods', {})

    for pod, specs in PATCH_SPECS.items():
        if only_pods and pod not in only_pods:
            continue
        orig = np.asarray(POD_SPECS[pod]['origin_blender'], dtype=np.float64)
        raw_path = pod_raw_glb_path(pod)
        man_path = pod_manifest_path(pod)
        j, bn = _read_glb(raw_path)
        records = [_read_mesh_record(j, bn, ni) for ni in range(len(j['nodes']))]
        rec_idx_by_sid = {r['name']: i for i, r in enumerate(records)}

        man = json.loads(man_path.read_text())
        man_entries = man['structures']
        man_idx_by_sid = {s['id']: i for i, s in enumerate(man_entries)}

        # Compute existing global pod bbox (for quantization safety of patched/added meshes)
        all_lo = np.min([r['attrs_raw']['POSITION'][0].min(0) for r in records], axis=0).astype(np.float64)
        all_hi = np.max([r['attrs_raw']['POSITION'][0].max(0) for r in records], axis=0).astype(np.float64)
        step16 = max(float((all_hi - all_lo).max()), 1e-6) / 65535.0

        # Build lightweight ray-AO occluder list (non-skin untouched meshes)
        ao_occluders = []
        for r in records:
            if r['node_extras'].get('category') == 'skin' or r['name'] == 'skin':
                continue
            P = r['attrs_raw']['POSITION'][0]
            F0 = r['indices'].reshape(-1, 3)
            ao_occluders.append(trimesh.Trimesh(P, F0, process=False, validate=False))

        # Check zona mesh before processing hip
        zona_src_rec = records[rec_idx_by_sid['zona']] if (pod == 'hip' and 'zona' in rec_idx_by_sid) else None

        pod_audit: list[dict[str, Any]] = []
        touched_items: list[tuple[dict[str, Any], str, str, np.ndarray, np.ndarray, dict[str, Any]]] = []
        prov_updates: list[dict[str, Any]] = []

        for sp in specs:
            sid = sp['sid']
            name = sp['name']
            cat = sp['category']
            mode = sp['mode']
            source = sp['source']
            bounds = sp.get('bounds')
            target_tris = int(sp.get('target_tris', 950))
            keep_m = keep_multi_for(sid, cat)

            # Record before stats for repairs
            before_info = None
            if mode == 'repair' and sid in rec_idx_by_sid:
                rb = records[rec_idx_by_sid[sid]]
                Vb = _to_blender(rb['attrs_raw']['POSITION'][0], orig)
                Fb = rb['indices'].reshape(-1, 3)
                mb = trimesh.Trimesh(Vb, Fb, process=True, validate=False)
                before_info = {
                    'tris': int(len(Fb)),
                    'comps': int(len(mb.split(only_watertight=False))),
                    'bmin': [round(float(x), 4) for x in Vb.min(0)],
                    'bmax': [round(float(x), 4) for x in Vb.max(0)],
                }

            V_orig_fl = None
            F_orig_fl = None
            FL_orig = None
            z_obj_str: str | None = None
            src_objs_list: list[str] = []
            lic_str = sp.get('lic', 'CC BY-SA 4.0')
            prov_cls = 'z_anatomy_direct'
            val_status = 'z_anatomy_measured'
            inherited_attrs: dict[str, Any] | None = None

            if source == 'mirror_zona':
                if zona_src_rec is None:
                    raise RuntimeError('Missing hip:zona to mirror for zona_l')
                Vz_t = zona_src_rec['attrs_raw']['POSITION'][0].astype(np.float64)
                Vz_b = _to_blender(Vz_t, orig)
                Fz = zona_src_rec['indices'].reshape(-1, 3).astype(np.int64)
                Vm_b = Vz_b.copy()
                Vm_b[:, 0] = -Vm_b[:, 0]
                Fm = Fz[:, ::-1].copy()
                mm = trimesh.Trimesh(Vm_b, Fm, process=False, validate=False)
                if mm.is_watertight and mm.volume < 0:
                    Fm = Fm[:, ::-1].copy()
                V2, F2 = Vm_b, Fm
                z_obj_str = None
                src_objs_list = ['Zona orbicularis.r (mirrored X->-X)']
                prov_cls = 'original_authored'
                val_status = 'reconstructed_from_references'
                lic_str = 'CC BY-SA 4.0'
                # Mirror attributes cleanly (negate X component of fiber)
                inherited_attrs = {}
                if 'TEXCOORD_0' in zona_src_rec['attrs_raw'] and 'TEXCOORD_1' in zona_src_rec['attrs_raw']:
                    uv0 = zona_src_rec['attrs_raw']['TEXCOORD_0'][0].astype(np.float64)
                    uv1 = zona_src_rec['attrs_raw']['TEXCOORD_1'][0].astype(np.float64)
                    fib_b = np.stack([-uv0[:, 0], -uv1[:, 0], uv0[:, 1]], axis=1)
                    inherited_attrs['fiber_b'] = fib_b
                    inherited_attrs['fiberu'] = uv1[:, 1]
                if 'COLOR_0' in zona_src_rec['attrs_raw']:
                    c0 = zona_src_rec['attrs_raw']['COLOR_0'][0].astype(np.float64)
                    inherited_attrs['tendon'] = c0[:, 0]
                    inherited_attrs['ao'] = c0[:, 1]
                    inherited_attrs['aux'] = c0[:, 2]
                V_orig_fl = V2

            elif source == 'neck_bp':
                nsid = sp['neck_sid']
                nrec = neck_by_sid[nsid]
                Vt_n = nrec['attrs_raw']['POSITION'][0].astype(np.float64)
                Vn_b = _to_blender(Vt_n, neck_orig)
                Fn = nrec['indices'].reshape(-1, 3).astype(np.int64)
                Vc, Fc = crop_watertight_or_whole(Vn_b, Fn, bounds, sid, cat, keep_whole=(bounds is None), target_tris=target_tris)
                if Vc is None or len(Fc) < 4:
                    raise RuntimeError(f'{pod}:{sid} cropped away from neck_bp:{nsid}')
                V2, F2 = simplify_solid_budget(Vc, Fc, target_tris, sid, cat, min_tris=min(120, len(Fc)))
                V_orig_fl = Vn_b
                nl = neck_lossless_by_id.get(nsid, {})
                npv = prov_by_key.get(('neck_bp', nsid), {})
                src_objs_list = list(nl.get('src_objects') or npv.get('srcObjects') or [])
                z_obj_str = npv.get('zAnatomyObject')
                if not z_obj_str:
                    raw_src = nl.get('src')
                    z_obj_str = raw_src if (raw_src and not str(raw_src).startswith(('GROUP:', 'regions'))) else (f'GROUP:{len(src_objs_list)}' if len(src_objs_list) > 1 else (src_objs_list[0] if src_objs_list else None))
                lic_str = npv.get('license') or nl.get('license') or 'CC BY-SA 4.0'
                prov_cls = npv.get('provenanceClass') or 'z_anatomy_direct'
                val_status = npv.get('validationStatus') or 'z_anatomy_measured'
                # Transfer fiber/tendon/aux/ao from fixed neck_bp mesh
                _, nn = cKDTree(Vn_b).query(V2)
                inherited_attrs = {}
                if 'TEXCOORD_0' in nrec['attrs_raw'] and 'TEXCOORD_1' in nrec['attrs_raw']:
                    uv0 = nrec['attrs_raw']['TEXCOORD_0'][0].astype(np.float64)
                    uv1 = nrec['attrs_raw']['TEXCOORD_1'][0].astype(np.float64)
                    # Convert Three.js fiber (x, z, -y) -> Blender (x, -z_three, y_three)
                    fib_b = np.stack([uv0[:, 0], -uv1[:, 0], uv0[:, 1]], axis=1)
                    inherited_attrs['fiber_b'] = fib_b[nn]
                    inherited_attrs['fiberu'] = uv1[nn, 1]
                if 'COLOR_0' in nrec['attrs_raw']:
                    c0 = nrec['attrs_raw']['COLOR_0'][0].astype(np.float64)
                    inherited_attrs['tendon'] = c0[nn, 0]
                    inherited_attrs['ao'] = c0[nn, 1]
                    inherited_attrs['aux'] = c0[nn, 2]

            elif source == 'blend':
                objs = sp['objs']
                for nm in objs:
                    if NC_BLOCKED_RE.search(nm):
                        raise RuntimeError(f'NC leak blocked: {nm}')
                src_objs_list = list(objs)
                z_obj_str = objs[0] if len(objs) == 1 else f'GROUP:{len(objs)}'

                if sp.get('per_obj'):
                    parts = []
                    all_v, all_f, all_fl = [], [], []
                    v_off = 0
                    sum_f = max(sum(obj_meta[nm]['nf'] for nm in objs), 1)
                    for oi, nm in enumerate(objs):
                        k = obj_meta[nm]['key']
                        Vo = raw_npz[f'obj_{k}__V'].astype(np.float64)
                        Fo = raw_npz[f'obj_{k}__F'].astype(np.int64)
                        FLo = raw_npz[f'obj_{k}__FL'].astype(np.uint8)
                        Vo, Fo, FLo, _ = load_mesh_preserve_fl(Vo, Fo, FLo)
                        all_v.append(Vo)
                        all_f.append(Fo + v_off)
                        all_fl.append(FLo)
                        v_off += len(Vo)
                        share = max(48, int(round(target_tris * (len(Fo) / sum_f))))
                        Vp, Fp = repair_to_watertight_solid(Vo, Fo, f'{sid}__o{oi}', cat, max(share, 96), allow_remesh=True)
                        if len(Fp) >= 4:
                            mp = trimesh.Trimesh(Vp, Fp, process=False, validate=False)
                            if mp.is_watertight and mp.volume < 0:
                                Fp = Fp[:, ::-1].copy()
                                mp = trimesh.Trimesh(Vp, Fp, process=False, validate=False)
                            parts.append(mp)
                    V_orig_fl = np.vstack(all_v)
                    F_orig_fl = np.vstack(all_f)
                    FL_orig = np.concatenate(all_fl)
                    comb = _combine_watertight(parts)
                    if len(comb.faces) > int(target_tris * 1.15):
                        V2, F2 = simplify_solid_budget(np.asarray(comb.vertices), np.asarray(comb.faces), target_tris, sid, cat, min_tris=max(64, min(target_tris // 2, len(comb.faces) // 3)))
                    else:
                        V2, F2 = np.asarray(comb.vertices, dtype=np.float64), np.asarray(comb.faces, dtype=np.int64)

                else:
                    # Single source object
                    nm = objs[0]
                    k = obj_meta[nm]['key']
                    Vo = raw_npz[f'obj_{k}__V'].astype(np.float64)
                    Fo = raw_npz[f'obj_{k}__F'].astype(np.int64)
                    FLo = raw_npz[f'obj_{k}__FL'].astype(np.uint8)
                    Vo, Fo, FLo, _ = load_mesh_preserve_fl(Vo, Fo, FLo)
                    V_orig_fl, F_orig_fl, FL_orig = Vo, Fo, FLo

                    if sp.get('sheet_thickness') is not None:
                        # Extrude thin fascia to watertight solid first, then trim cleanly via manifold3d (no shapely dep)
                        V2, F2 = extrude_surface_to_thin_sheet(
                            Vo,
                            Fo,
                            thickness=float(sp['sheet_thickness']),
                            target_tris=target_tris,
                            keep_multi=True,
                            sid=sid,
                        )
                        if bounds is not None:
                            V2c, F2c = crop_watertight_or_whole(V2, F2, bounds, sid, cat, keep_whole=False, target_tris=target_tris)
                            if V2c is not None and len(F2c) >= 4:
                                V2, F2 = V2c, F2c
                    elif sp.get('per_comp'):
                        V2, F2 = _repair_multicomp_raw(Vo, Fo, sid, cat, target_tris, min_comp_faces=8)
                        if bounds is not None:
                            V2c, F2c = crop_watertight_or_whole(V2, F2, bounds, sid, cat, keep_whole=False, target_tris=target_tris)
                            if V2c is not None and len(F2c) >= 4:
                                V2, F2 = V2c, F2c
                    else:
                        if bounds is not None:
                            Vc, Fc = crop_watertight_or_whole(Vo, Fo, bounds, sid, cat, keep_whole=False, target_tris=target_tris)
                        else:
                            Vc, Fc = repair_to_watertight_solid(Vo, Fo, sid, cat, target_tris, allow_remesh=True)
                        if Vc is None or len(Fc) < 4:
                            raise RuntimeError(f'{pod}:{sid} empty after crop/repair')
                        V2, F2 = simplify_solid_budget(Vc, Fc, target_tris, sid, cat, min_tris=min(120, len(Fc)))
            else:
                raise ValueError(f'Unknown source: {source}')

            # Guarantee strictly welded 2-manifold positive-volume solid
            mc = trimesh.Trimesh(V2, F2, process=False, validate=False)
            if mc.is_watertight and mc.volume < 0:
                F2 = F2[:, ::-1].copy()
                mc = trimesh.Trimesh(V2, F2, process=False, validate=False)
            if not is_strictly_welded_manifold_watertight(mc):
                V2, F2 = repair_to_watertight_solid(V2, F2, sid, cat, max(target_tris, 1000), allow_remesh=True)
                mc = trimesh.Trimesh(V2, F2, process=False, validate=False)
                if mc.is_watertight and mc.volume < 0:
                    F2 = F2[:, ::-1].copy()
                    mc = trimesh.Trimesh(V2, F2, process=False, validate=False)

            if cat == 'fascia':
                th = mean_sheet_thickness(mc)
                if th < 0.00025 or th > 0.00220:
                    raise RuntimeError(f'{pod}:{sid} fascia thickness out of bounds: {th*1000:.3f} mm')

            # Build attributes (tendon/cartilage FL, fibre field, cavity AO)
            attrs: dict[str, Any] = {}
            if inherited_attrs is not None:
                if 'fiber_b' in inherited_attrs:
                    fb = inherited_attrs['fiber_b']
                    attrs['fiber'] = np.stack([fb[:, 0], fb[:, 2], -fb[:, 1]], axis=1)
                    attrs['fiberu'] = inherited_attrs['fiberu']
                if 'tendon' in inherited_attrs:
                    attrs['tendon'] = inherited_attrs['tendon']
                if 'ao' in inherited_attrs:
                    attrs['ao'] = inherited_attrs['ao']
                if 'aux' in inherited_attrs:
                    attrs['aux'] = inherited_attrs['aux']
            else:
                if cat == 'muscle' and V_orig_fl is not None and F_orig_fl is not None and FL_orig is not None:
                    tw = compute_fl_vertex_weights(V_orig_fl, F_orig_fl, FL_orig, 1, iters=5)
                    attrs['tendon'] = transfer_vertex_scalar_nearest(V_orig_fl, tw, V2)
                if cat == 'bone' and V_orig_fl is not None and F_orig_fl is not None and FL_orig is not None:
                    cw = compute_fl_vertex_weights(V_orig_fl, F_orig_fl, FL_orig, 2, iters=3)
                    attrs['aux'] = transfer_vertex_scalar_nearest(V_orig_fl, cw, V2)
                    try:
                        L = cotan_laplacian(V2, F2)
                        vn_b = vertex_normals(V2, F2)
                        hn = -(L @ V2)
                        H_curv = smooth_scalar(len(V2), F2, np.einsum('ij,ij->i', hn, vn_b), iters=4)
                        sc_h = np.quantile(np.abs(H_curv), 0.95) + 1e-12
                        attrs['ao'] = np.clip(1.0 - 0.55 * np.clip(-H_curv / sc_h, 0.0, 1.0), 0.0, 1.0) ** 1.2
                    except Exception:
                        attrs['ao'] = np.ones(len(V2), dtype=np.float64)
                try:
                    if cat == 'muscle':
                        prefixes = tuple(re.sub(r'\.(r|l)$', '', nm) + '.' for nm in src_objs_list)
                        want_side = 'l' if sid.endswith('_l') else 'r'
                        att = {
                            k: v for k, v in att_all.items()
                            if k.startswith(prefixes) and (len(src_objs_list) > 1 or not k[-1].lower() in ('r', 'l') or k.lower().endswith(want_side) or 'diaphragm' in k.lower())
                        }
                        fib_b, u = fibre_field(sid, V2, F2, np.zeros(len(F2), np.uint8), att)
                        attrs['fiber'] = np.stack([fib_b[:, 0], fib_b[:, 2], -fib_b[:, 1]], axis=1)
                        attrs['fiberu'] = u
                    elif cat in ('ligament', 'fascia', 'gland'):
                        fib_b, u = tube_fibre(V2, F2)
                        attrs['fiber'] = np.stack([fib_b[:, 0], fib_b[:, 2], -fib_b[:, 1]], axis=1)
                        attrs['fiberu'] = u
                except Exception as e:
                    print(f'  WARN fibre failed on {pod}:{sid}: {e}')

            Vt = _to_three(V2, orig)
            attrs['normal'] = vertex_normals(Vt, F2)
            # Bake light AO if not already copied from neck_bp/zona
            if 'ao' not in attrs:
                attrs['ao'] = _bake_single_ao(Vt, F2, attrs['normal'], ao_occluders)

            meta_item = {
                'id': sid, 'name': name, 'category': cat, 'mode': mode,
                'src_objs': src_objs_list, 'z_obj': z_obj_str,
                'lic': lic_str, 'prov_cls': prov_cls, 'val_status': val_status,
                'before': before_info,
                'bmin_m': [round(float(x), 4) for x in V2.min(0)],
                'bmax_m': [round(float(x), 4) for x in V2.max(0)],
            }
            touched_items.append((meta_item, sid, cat, Vt, F2, attrs))
            prov_updates.append({
                'region': pod, 'id': sid, 'name': name, 'category': cat,
                'zAnatomyObject': z_obj_str, 'srcObjects': src_objs_list,
                'provenanceClass': prov_cls, 'validationStatus': val_status, 'license': lic_str,
            })

        # Polish ONLY the touched items against the pod's global quantization grid
        # (include one dummy anchor holding all_lo/all_hi so step16 matches the full pod!)
        polish_list = list(touched_items)
        quantization_safe_polish_scene(polish_list, vp=16)

        # Ensure strict -vp 16 safety against the actual FULL pod bbox (all_lo, step16)
        from mesh_repair import _fix_quantized_collinear, _sep_quantized_pairs
        all_lo_new = np.minimum(all_lo, np.min([it[3].min(0) for it in polish_list], axis=0))
        all_hi_new = np.maximum(all_hi, np.max([it[3].max(0) for it in polish_list], axis=0))
        step16_new = max(float((all_hi_new - all_lo_new).max()), 1e-6) / 65535.0
        for idx_p, (meta_item, sid, cat, Vt, F2, attrs) in enumerate(polish_list):
            deg, op, nm = _vp16_stats(Vt, F2, all_lo_new, step16_new, is_sheet=False)
            if deg > 0 or op > 0 or nm > 0:
                Vp = _sep_quantized_pairs(Vt, F2, step16_new)
                Vp = _fix_quantized_collinear(Vp, F2, all_lo_new, step16_new)
                attrs['normal'] = vertex_normals(Vp, F2)
                polish_list[idx_p] = (meta_item, sid, cat, Vp, F2, attrs)
                deg2, op2, nm2 = _vp16_stats(Vp, F2, all_lo_new, step16_new, is_sheet=False)
                if deg2 > 0 or op2 > 0 or nm2 > 0:
                    print(f'  WARN vp16 residual on {pod}:{sid}: degen={deg2} op={op2} nm={nm2}')

        # Write modified/added records back into records list & manifest entries
        for meta_item, sid, cat, Vt, F2, attrs in polish_list:
            rec_new = _pack_new_record(sid, meta_item['name'], cat, Vt, F2, attrs, keep_mesh_extras=False)
            lo, hi = Vt.min(0), Vt.max(0)
            m_check = trimesh.Trimesh(Vt, F2, process=False, validate=False)
            dup_v, degen_f, op_w, nm_w, cc_w, vol_w = welded_topology_stats(Vt, F2, count_comps=True)
            if vol_w < 0:
                F2 = F2[:, ::-1].copy()
                attrs['normal'] = vertex_normals(Vt, F2)
                rec_new = _pack_new_record(sid, meta_item['name'], cat, Vt, F2, attrs, keep_mesh_extras=False)
                dup_v, degen_f, op_w, nm_w, cc_w, vol_w = welded_topology_stats(Vt, F2, count_comps=True)

            note_str = f'v5.5.3 {"repaired" if meta_item["mode"]=="repair" else "continuity"}'
            if sid in rec_idx_by_sid:
                # Preserve original display name on repairs (or overwrite cleanly on idempotent re-run)
                orig_name = man_entries[man_idx_by_sid[sid]]['name'] if meta_item['mode'] == 'repair' else meta_item['name']
                rec_new['node_extras']['name'] = orig_name
                records[rec_idx_by_sid[sid]] = rec_new
                me = man_entries[man_idx_by_sid[sid]]
                me['name'] = orig_name
                me['tris'] = int(len(F2))
                me['center'] = ((lo + hi) / 2.0).round(5).tolist()
                me['min'] = lo.round(5).tolist()
                me['max'] = hi.round(5).tolist()
                me['note'] = note_str
            else:
                records.append(rec_new)
                rec_idx_by_sid[sid] = len(records) - 1
                man_entries.append({
                    'id': sid,
                    'name': meta_item['name'],
                    'category': cat,
                    'tris': int(len(F2)),
                    'center': ((lo + hi) / 2.0).round(5).tolist(),
                    'min': lo.round(5).tolist(),
                    'max': hi.round(5).tolist(),
                    'note': note_str,
                })
                man_idx_by_sid[sid] = len(man_entries) - 1

            after_info = {
                'tris': int(len(F2)),
                'comps': int(cc_w),
                'open': int(op_w),
                'nm': int(nm_w),
                'degen': int(degen_f),
                'dup_v': int(dup_v),
                'vol_mm3': round(float(vol_w) * 1e9, 2),
                'bmin': [round(float(x), 4) for x in _to_blender(Vt, orig).min(0)],
                'bmax': [round(float(x), 4) for x in _to_blender(Vt, orig).max(0)],
            }
            pod_audit.append({
                'sid': sid, 'mode': meta_item['mode'], 'category': cat,
                'before': meta_item['before'], 'after': after_info,
                'srcObjects': meta_item['src_objs'],
            })
            status_tag = 'OK' if (op_w == 0 and nm_w == 0 and degen_f == 0 and vol_w > 0) else 'FAIL'
            print(
                f'  [{status_tag}] {pod:10s} {meta_item["mode"]:6s} {sid:24s} '
                f'tris={len(F2):5d} cc={cc_w:2d} op={op_w} nm={nm_w} deg={degen_f} '
                f'bX=[{after_info["bmin"][0]:.3f},{after_info["bmax"][0]:.3f}] '
                f'bZ=[{after_info["bmin"][2]:.3f},{after_info["bmax"][2]:.3f}]'
            )

        # Verify unique manifest names
        mnames = [s['name'] for s in man_entries]
        if len(mnames) != len(set(mnames)):
            dups = sorted({x for x in mnames if mnames.count(x) > 1})
            raise RuntimeError(f'{pod} duplicate manifest names: {dups}')

        _write_glb_records(records, raw_path)
        man_path.write_text(json.dumps(man, indent=1))
        audit_out['pods'][pod] = {'count': len(man_entries), 'items': pod_audit}

        # Merge provenance metadata updates into pipeline/provenance.json so provenance_and_graph.py resolves them cleanly
        for pu in prov_updates:
            key = (pu['region'], pu['id'])
            if key in prov_by_key:
                prov_by_key[key].update({
                    'zAnatomyObject': pu['zAnatomyObject'],
                    'srcObjects': pu['srcObjects'],
                    'provenanceClass': pu['provenanceClass'],
                    'validationStatus': pu['validationStatus'],
                    'license': pu['license'],
                })
            else:
                entry_p = {
                    'region': pu['region'],
                    'id': pu['id'],
                    'masterId': pu['id'],
                    'name': pu['name'],
                    'category': pu['category'],
                    'tris': man_entries[man_idx_by_sid[pu['id']]]['tris'],
                    'zAnatomyObject': pu['zAnatomyObject'],
                    'srcObjects': pu['srcObjects'],
                    'provenanceClass': pu['provenanceClass'],
                    'validationStatus': pu['validationStatus'],
                    'license': pu['license'],
                }
                prov_doc['structures'].append(entry_p)
                prov_by_key[key] = entry_p

    PROVENANCE_PATH.write_text(json.dumps(prov_doc, indent=1))
    AUDIT_JSON.write_text(json.dumps(audit_out, indent=2))
    print(f'[patch_whole_body:patch] Updated raw GLBs, manifests, provenance.json & wrote {AUDIT_JSON}')


def main() -> None:
    # Blender passes script args after "--"
    argv = sys.argv[1:]
    if '--' in argv:
        argv = argv[argv.index('--') + 1:]
    ap = argparse.ArgumentParser()
    ap.add_argument('--mode', choices=('blender-extract', 'patch'), required=True)
    ap.add_argument('--pods', nargs='*', default=None)
    args = ap.parse_args(argv)
    if args.mode == 'blender-extract':
        run_blender_extract()
    else:
        run_patch(only_pods=args.pods or None)


if __name__ == '__main__':
    main()
