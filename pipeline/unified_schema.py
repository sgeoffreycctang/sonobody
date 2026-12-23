"""Unified schema-driven Z-Anatomy mapping for ARCH-3D (Phase 2: neck_bp + upper_limb pilot).

Provides:
- Strict _NC_BLOCKED_RE matching all 132/132 CC-BY-NC / CC-BY-NC-SA objects in Startup.blend.
- TA2.csv taxonomy loader/joiner.
- Default-include / explicit-exclude object classifier across all 7,184 Startup.blend objects.
- Exact license classifier ('CC BY-SA 4.0', 'CC BY-SA 3.0', 'CC BY 4.0', 'NLM VH PD', 'original_authored').
- Pod ownership & seam table (incl. neck_bp <-> upper_limb axillary/deltopectoral seam at Z=1360 mm, |X|=255 mm).
- Canonical sid/masterId preservation + sono-relevant GROUPS un-merging with anatomical_graph hierarchy edges.
- ROI-weighted landmark bone budgets (8k-18k tris where source/Loop supports, < 65,535 verts/prim).
- 4-primitive metadata classification (volumetric_solid, acoustic_sheet, analytic_tube, layered_organ).
"""
from __future__ import annotations

import csv
import re
from pathlib import Path
from typing import Any

import catalog_neck_bp as cat_neck_bp
import catalog_upper_limb as cat_upper_limb
from config import CACHE_DIR, POD_SPECS

NC_BLOCKED_RE = re.compile(
    r'(kidney|renal\s+pelvis|cochlea|vestibul|semicircular|malleus|incus|stapes|tympanic|'
    r'bony\s+labyrinth|membranous\s+labyrinth|inner\s+ear)',
    re.I,
)
UNEXPECTED_LIC_RE = re.compile(r'(by-nc|non-?commercial|cowley|dundee)', re.I)
ANN_SUFFIX_RE = re.compile(r'\.(j|t|g|s|i|ol|or|el|er|o|e)$', re.I)

# Exact axillary/deltopectoral seam shared between neck_bp and upper_limb.
SEAM_NECK_UPPER_Z_MM = 1360.0
SEAM_NECK_UPPER_HALF_OVERLAP_MM = 15.0
SEAM_NECK_UPPER_ABS_X_MM = 255.0

POD_OWNERSHIP_AND_SEAMS: dict[str, dict[str, Any]] = {
    'head_face': {'z_min': 1470.0, 'z_max': 1800.0, 'seams': ['neck_bp']},
    'neck_bp': {
        'z_min': 1180.0,
        'z_max': 1600.0,
        'x_min': -255.0,
        'x_max': 255.0,
        'y_min': -180.0,
        'y_max': 180.0,
        'seams': ['head_face', 'thorax_abd', 'upper_limb'],
    },
    'thorax_abd': {'z_min': 880.0, 'z_max': 1440.0, 'seams': ['neck_bp', 'spine_pain', 'hip']},
    'spine_pain': {'z_min': 680.0, 'z_max': 1480.0, 'seams': ['thorax_abd', 'hip']},
    'hip': {'z_min': 650.0, 'z_max': 1060.0, 'seams': ['thorax_abd', 'spine_pain', 'lower_limb']},
    'lower_limb': {'z_min': 0.0, 'z_max': 780.0, 'seams': ['hip']},
    'upper_limb': {
        'z_min': 680.0,
        'z_max': 1375.0,
        'x_min': -380.0,
        'x_max': 380.0,
        'y_min': -180.0,
        'y_max': 180.0,
        'seams': ['neck_bp'],
    },
}

# Landmark bones receiving ROI-weighted Loop subdivision (only when coarse) & higher budgets (<=18k tris, <65k verts).
# Note: sized to keep neck_bp + upper_limb comfortably within the 38.0 MB raw GLB & 42.0 MB standalone HTML budgets.
LANDMARK_BONE_TARGETS: dict[str, dict[str, Any]] = {
    'c5': {'target_tris': 8500, 'max_tris': 12000, 'sub_if_below': 4500},
    'c6': {'target_tris': 9500, 'max_tris': 14000, 'sub_if_below': 5000},
    'c7': {'target_tris': 9500, 'max_tris': 14000, 'sub_if_below': 5000},
    'rib1': {'target_tris': 8200, 'max_tris': 12000, 'sub_if_below': 4000},
    'rib2': {'target_tris': 8000, 'max_tris': 12000, 'sub_if_below': 4000},
    'clavicle': {'target_tris': 8200, 'max_tris': 12000, 'sub_if_below': 4000},
    'scapula': {'target_tris': 12000, 'max_tris': 16000, 'sub_if_below': 6000},
    'humerus': {'target_tris': 9500, 'max_tris': 14000, 'sub_if_below': 4500},
    'radius': {'target_tris': 8200, 'max_tris': 12000, 'sub_if_below': 4000},
    'ulna': {'target_tris': 8200, 'max_tris': 12000, 'sub_if_below': 4000},
    'scaphoid': {'target_tris': 4000, 'max_tris': 8500, 'sub_if_below': 2000},
    'lunate': {'target_tris': 3600, 'max_tris': 8000, 'sub_if_below': 1800},
    'triquetrum': {'target_tris': 3600, 'max_tris': 8000, 'sub_if_below': 1800},
    'pisiform': {'target_tris': 3600, 'max_tris': 8000, 'sub_if_below': 1800},
    'trapezium': {'target_tris': 3600, 'max_tris': 8000, 'sub_if_below': 1800},
    'trapezoid': {'target_tris': 3600, 'max_tris': 8000, 'sub_if_below': 1800},
    'capitate': {'target_tris': 4000, 'max_tris': 8500, 'sub_if_below': 2000},
    'hamate': {'target_tris': 4000, 'max_tris': 8500, 'sub_if_below': 2000},
}

# Set of landmark bone base IDs checked for <= 0.35 mm Hausdorff drift against un-decimated Startup.blend.
HAUSDORFF_LANDMARK_BONES = tuple(LANDMARK_BONE_TARGETS.keys())

# Sono-relevant GROUPS un-merged into individual child meshes with anatomical_graph hierarchy edges.
# (Keeping tiny multi-component distal ligaments/cord micro-tracts grouped prevents bloat & preserves 4,096 ID headroom.)
UNMERGE_GROUP_SIDS: dict[str, set[str]] = {
    'neck_bp': {
        'ln_axillary_grp', 'ln_axillary_grp_l',
        'ln_interpect_brach', 'ln_interpect_brach_l',
        'cervical_spinal_roots', 'cervical_spinal_roots_l',
    },
    'upper_limb': {
        'elbow_ligs', 'elbow_ligs_l',
        'ln_upper_limb', 'ln_upper_limb_l',
    },
}

# Existing Z-Anatomy fasciae converted to crisp open 2-manifold ACOUSTIC_SHEET primitives.
ACOUSTIC_SHEET_SPECS: dict[str, dict[str, Any]] = {
    'carotid_sheath': {'thicknessMm': 0.35, 'anisotropy': 0.85, 'continuityId': 'carotid_sheath_cont'},
    'interscalene_sheath': {'thicknessMm': 0.30, 'anisotropy': 0.82, 'continuityId': 'interscalene_sheath_cont'},
    'axillary_nv_sheath': {'thicknessMm': 0.35, 'anisotropy': 0.85, 'continuityId': 'axillary_nv_sheath_cont'},
    'prevert_fascia': {'thicknessMm': 0.45, 'anisotropy': 0.88, 'continuityId': 'prevert_c5_t2'},
    'pretracheal_fascia': {'thicknessMm': 0.26, 'anisotropy': 0.82, 'continuityId': 'pretracheal_fascia_cont'},
    'inv_cerv_fascia': {'thicknessMm': 0.40, 'anisotropy': 0.84, 'continuityId': 'inv_cerv_fascia_cont'},
    'pec_fascia': {'thicknessMm': 0.45, 'anisotropy': 0.80, 'continuityId': 'pec_fascia_cont'},
    'clavipect_fascia': {'thicknessMm': 0.50, 'anisotropy': 0.86, 'continuityId': 'clavipect_fascia_cont'},
    'deltoid_fascia': {'thicknessMm': 0.45, 'anisotropy': 0.80, 'continuityId': 'deltoid_fascia_cont'},
    'brachial_fascia': {'thicknessMm': 0.50, 'anisotropy': 0.84, 'continuityId': 'brachial_fascia_cont'},
    'antebrachial_fascia': {'thicknessMm': 0.50, 'anisotropy': 0.84, 'continuityId': 'antebrachial_fascia_cont'},
    'lacertus_fibrosus': {'thicknessMm': 0.65, 'anisotropy': 0.92, 'continuityId': 'lacertus_fibrosus_cont'},
    'volar_carpal_lig': {'thicknessMm': 0.70, 'anisotropy': 0.90, 'continuityId': 'guyon_roof_cont'},
    'arcade_of_frohse': {'thicknessMm': 0.55, 'anisotropy': 0.90, 'continuityId': 'arcade_of_frohse_cont'},
    'flexor_retinaculum_hand': {'thicknessMm': 1.10, 'anisotropy': 0.92, 'continuityId': 'carpal_tunnel_roof_cont'},
    'extensor_retinaculum_hand': {'thicknessMm': 0.75, 'anisotropy': 0.90, 'continuityId': 'extensor_retinaculum_cont'},
    'lat_im_septum_arm': {'thicknessMm': 0.55, 'anisotropy': 0.88, 'continuityId': 'lat_im_septum_arm_cont'},
    'med_im_septum_arm': {'thicknessMm': 0.55, 'anisotropy': 0.88, 'continuityId': 'med_im_septum_arm_cont'},
    'palmar_aponeurosis': {'thicknessMm': 0.80, 'anisotropy': 0.90, 'continuityId': 'palmar_aponeurosis_cont'},
    'dorsal_fascia_hand': {'thicknessMm': 0.40, 'anisotropy': 0.82, 'continuityId': 'dorsal_fascia_hand_cont'},
    'biceps_central_aponeurosis': {'thicknessMm': 0.60, 'anisotropy': 0.92, 'continuityId': 'biceps_aponeurosis_cont'},
    'supraspinatus_aponeurosis': {'thicknessMm': 0.65, 'anisotropy': 0.92, 'continuityId': 'supraspinatus_aponeurosis_cont'},
    'infraspinatus_aponeurosis': {'thicknessMm': 0.60, 'anisotropy': 0.90, 'continuityId': 'infraspinatus_aponeurosis_cont'},
    'subscapularis_aponeurosis': {'thicknessMm': 0.60, 'anisotropy': 0.90, 'continuityId': 'subscapularis_aponeurosis_cont'},
}

# True-calibre elliptical ANALYTIC_TUBE_FIELD structures in neck_bp & upper_limb.
# Note: preserve existing canonical sids (`pin_n`, `sup_radial_n`).
ANALYTIC_TUBE_BASES: set[str] = {
    'bp_c5', 'bp_c6', 'bp_c7', 'bp_c8', 'bp_t1',
    'bp_sup_trunk', 'bp_mid_trunk', 'bp_inf_trunk',
    'bp_ant_div_sup', 'bp_ant_div_mid', 'bp_ant_div_inf',
    'bp_post_div_sup', 'bp_post_div_mid', 'bp_post_div_inf',
    'bp_lat_cord', 'bp_post_cord', 'bp_med_cord',
    'mcn', 'axillary_n', 'median_n', 'recurrent_thenar_n', 'ulnar_n', 'radial_n', 'pin_n', 'sup_radial_n',
    'scp_n', 'supraclav_med_n', 'supraclav_int_n', 'supraclav_lat_n',
    'sup_thyroid_a', 'lingual_a', 'trans_cerv_a', 'suprascap_a',
    'brachial_a', 'prof_brach_a', 'axillary_a', 'subclavian_a',
    'radial_a', 'ulnar_a', 'comm_inteross_a', 'post_inteross_a',
    'brachial_v', 'axillary_v', 'subclavian_v', 'cephalic_v', 'basilic_v',
    'mbcn', 'mabcn', 'labcn', 'pabcn', 'ain_n', 'deep_radial_n',
    'phrenic_n', 'rec_laryngeal_n', 'dorsal_scap_n', 'long_thor_n', 'symp_trunk',
    'lat_pec_n', 'med_pec_n', 'sup_subscap_n', 'inf_subscap_n', 'thoracodorsal_n',
    'suprascap_n', 'n_subclavius',
}

# Cross-seam shared structures clipped deterministically from a single master spline across Z=1360 ± 15 mm.
CROSS_SEAM_NECK_UPPER_BASES: set[str] = {
    'brachial_a', 'brachial_v', 'prof_brach_a', 'cephalic_v', 'basilic_v',
    'mcn', 'median_n', 'ulnar_n', 'radial_n', 'mbcn', 'mabcn',
    'axillary_nv_sheath', 'brachial_fascia', 'deltoid_fascia',
    'lat_im_septum_arm', 'med_im_septum_arm',
}

# Layered organs & cartilage caps
LAYERED_ORGAN_SPECS: dict[str, dict[str, str]] = {
    'trachea': {'layerRole': 'wall', 'parentOrganId': 'trachea'},
    'trachea_lumen': {'layerRole': 'lumen', 'parentOrganId': 'trachea'},
    'esophagus': {'layerRole': 'wall', 'parentOrganId': 'esophagus'},
    'esophagus_lumen': {'layerRole': 'lumen', 'parentOrganId': 'esophagus'},
    'glenohumeral_cart': {'layerRole': 'articular_cartilage', 'parentOrganId': 'humerus'},
    'elbow_articular_cart': {'layerRole': 'articular_cartilage', 'parentOrganId': 'humerus'},
    'radiocarpal_cart': {'layerRole': 'articular_cartilage', 'parentOrganId': 'radius'},
}


def strip_side_suffix(sid: str) -> str:
    if sid.endswith('_l') or sid.endswith('_r'):
        return sid[:-2]
    return sid


def infer_vessel_kind(category: str, sid: str = '') -> str:
    cat = (category or '').lower()
    if cat == 'artery':
        return 'artery'
    if cat == 'vein':
        return 'vein'
    s = sid.lower()
    if s in ('aortic_arch', 'brachiocephalic_trunk') or s.endswith(('_a', '_a_l', '_a_r')):
        return 'artery'
    if s == 'svc' or s.endswith(('_v', '_v_l', '_v_r')):
        return 'vein'
    return 'none'


def classify_license(z_obj: str | None, provenance_class: str = '', region: str = '') -> str:
    """Return exact SPDX-friendly license string for asset governance."""
    if z_obj and NC_BLOCKED_RE.search(z_obj):
        raise RuntimeError(f'NC-blocked Z-Anatomy object encountered in license classifier: {z_obj}')
    if provenance_class in ('original_authored', 'original_authored_vh_reference', 'procedural_sheet', 'reconstructed_from_references'):
        if not z_obj:
            return 'original_authored'
    if provenance_class == 'original_authored_vh_reference':
        return 'NLM VH PD'
    if not z_obj:
        return 'original_authored'
    if region == 'head_face' and re.search(r'(cerebr|cortex|thalam|striat|hippocamp|corpus callosum|brain)', z_obj, re.I):
        return 'CC BY-SA 3.0'
    if re.search(r'\(I{1,3}|IV|V|VI{1,3}|IX|X|XI{1,2}\)|cranial nerve', z_obj, re.I):
        return 'CC BY 4.0'
    return 'CC BY-SA 4.0'


def get_primitive_metadata(sid: str, category: str) -> dict[str, Any]:
    """Return ARCH-3D 4-primitive metadata fields to mirror on GLB node/mesh extras and manifest."""
    base = strip_side_suffix(sid)
    is_left = sid.endswith('_l')
    side_tag = '_l' if is_left else '_r'
    vk = infer_vessel_kind(category, sid)

    # Keep parietal_pleura strictly volumetric_solid so PLEURA_FS aerated-lung reflection stays pixel-accurate.
    if base == 'parietal_pleura' or category == 'pleura':
        return {
            'primitiveType': 'volumetric_solid',
            'vesselKind': 'none',
        }

    if base in ACOUSTIC_SHEET_SPECS:
        sp = ACOUSTIC_SHEET_SPECS[base]
        return {
            'primitiveType': 'acoustic_sheet',
            'vesselKind': 'none',
            'sheetThicknessMm': float(sp['thicknessMm']),
            'sheetAnisotropy': float(sp['anisotropy']),
            'continuityId': f"{sp['continuityId']}{side_tag}",
        }

    if base in LAYERED_ORGAN_SPECS:
        sp = LAYERED_ORGAN_SPECS[base]
        parent = sp['parentOrganId']
        if is_left and parent not in ('trachea', 'esophagus'):
            parent = f'{parent}_l'
        return {
            'primitiveType': 'layered_organ',
            'vesselKind': 'none',
            'layerRole': sp['layerRole'],
            'parentOrganId': parent,
        }

    if base in ANALYTIC_TUBE_BASES:
        return {
            'primitiveType': 'analytic_tube',
            'vesselKind': vk,
        }

    return {
        'primitiveType': 'volumetric_solid',
        'vesselKind': vk,
    }


def load_ta2_taxonomy(ta2_path: Path | None = None) -> dict[str, dict[str, str]]:
    """Load TA2.csv taxonomy indexed by normalized lowercase English name."""
    p = ta2_path or (CACHE_DIR / 'z_anatomy' / 'TA2.csv')
    idx: dict[str, dict[str, str]] = {}
    if not p.is_file():
        return idx
    with p.open('r', encoding='utf-8-sig', errors='replace') as f:
        header_cols: list[str] | None = None
        for raw_line in f:
            line = raw_line.strip().strip('"').strip()
            if not line:
                continue
            parts = [c.strip().strip('"') for c in line.split(';')]
            if header_cols is None:
                header_cols = [c.lower() for c in parts]
                continue
            if len(parts) < 2:
                continue
            ta2_id = parts[0]
            eng = parts[1]
            lat = parts[2] if len(parts) > 2 else ''
            if not eng:
                continue
            norm = re.sub(r'\s+', ' ', eng.lower().strip())
            if norm not in idx:
                idx[norm] = {'ta2Id': ta2_id, 'english': eng, 'latin': lat, 'parent': ''}
    return idx


def lookup_ta2(obj_name: str, ta2_idx: dict[str, dict[str, str]]) -> dict[str, str] | None:
    if not ta2_idx:
        return None
    clean = re.sub(r'\.(r|l|i|j|t|g|s|o|e|ol|or|el|er)$', '', obj_name.strip(), flags=re.I)
    clean = re.sub(r'[()]', '', clean).strip().lower()
    clean = re.sub(r'\s+', ' ', clean)
    if clean in ta2_idx:
        return ta2_idx[clean]
    clean_no_m = re.sub(r'\s+(muscle|bone)$', '', clean)
    if clean_no_m in ta2_idx:
        return ta2_idx[clean_no_m]
    return None


def _slugify(name: str) -> str:
    s = re.sub(r'\.(r|l)$', '', name.strip(), flags=re.I)
    s = re.sub(r'[^a-z0-9]+', '_', s.lower()).strip('_')
    if len(s) > 42:
        s = s[:42].rstrip('_')
    return s


def build_pilot_entries(pod: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], list[str], list[str], dict[str, list[str]]]:
    """Build schema entries preserving 100% of existing canonical sids and un-merging sono-relevant GROUPS.

    Returns:
      (singles, groups_keep, unmerged_hierarchy_edges, skin_regions, pin_names, attach_prefix)
    """
    cat_mod = cat_neck_bp if pod == 'neck_bp' else cat_upper_limb
    unmerge_set = UNMERGE_GROUP_SIDS.get(pod, set())

    singles: list[dict[str, Any]] = []
    seen_sids: set[str] = set()
    for src, sid, name, cat, sub in cat_mod.S:
        if NC_BLOCKED_RE.search(src):
            raise RuntimeError(f'NC-blocked source in {pod} catalog: {src}')
        base = strip_side_suffix(sid)
        lb = LANDMARK_BONE_TARGETS.get(base)
        entry = {
            'src': src,
            'sid': sid,
            'name': name,
            'category': cat,
            'sub': int(sub),
            'is_unmerged_child': False,
            'parent_group_id': None,
            'keep_whole': pod in ('neck_bp', 'upper_limb') and (cat in ('bone', 'cartilage', 'node', 'bursa', 'gland', 'labrum') or base in ('scapula', 'clavicle', 'rib1', 'rib2')),
            'landmark_budget': lb,
        }
        singles.append(entry)
        seen_sids.add(sid)

    groups_keep: list[dict[str, Any]] = []
    unmerged_edges: list[dict[str, Any]] = []
    for spec, gsid, gname, gcat, gsub in list(getattr(cat_mod, 'GROUPS', [])):
        if isinstance(spec, (list, tuple)) and not (len(spec) == 2 and spec[0] == 'COLLECTION'):
            for oname in spec:
                if NC_BLOCKED_RE.search(oname):
                    raise RuntimeError(f'NC-blocked source in {pod} GROUPS: {oname}')
            if gsid in unmerge_set:
                is_left = gsid.endswith('_l')
                parent_base = gsid[:-2] if is_left else gsid
                side_sfx = '_l' if is_left else ''
                for oname in dict.fromkeys(spec):
                    slug = _slugify(oname)
                    csid = f'{parent_base}__{slug}{side_sfx}'
                    if csid in seen_sids:
                        csid = f'{csid}_{len(seen_sids)}'
                    seen_sids.add(csid)
                    disp = re.sub(r'\.(r|l)$', '', oname, flags=re.I)
                    if is_left and '(L)' not in disp:
                        disp = f'{disp} (L)'
                    singles.append({
                        'src': oname,
                        'sid': csid,
                        'name': disp,
                        'category': gcat,
                        'sub': 0,
                        'is_unmerged_child': True,
                        'parent_group_id': gsid,
                        'keep_whole': True,
                        'landmark_budget': None,
                    })
                    unmerged_edges.append({
                        'region': pod,
                        'parentId': gsid,
                        'parentName': gname,
                        'childId': csid,
                        'relationship': 'contains_substructure',
                        'zAnatomyObject': oname,
                    })
            else:
                groups_keep.append({
                    'spec': list(spec),
                    'sid': gsid,
                    'name': gname,
                    'category': gcat,
                    'sub': int(gsub),
                })
        else:
            groups_keep.append({
                'spec': list(spec),
                'sid': gsid,
                'name': gname,
                'category': gcat,
                'sub': int(gsub),
            })

    # Additional canonical Z-Anatomy curves/structures for Phase 2 pilot when present in Startup.blend
    if pod == 'neck_bp':
        for src, sid, name, cat in [
            ('Superior thyroid artery.r', 'sup_thyroid_a', 'Superior thyroid artery', 'artery'),
            ('Superior thyroid artery.l', 'sup_thyroid_a_l', 'Superior thyroid artery (L)', 'artery'),
            ('Lingual artery.r', 'lingual_a', 'Lingual artery', 'artery'),
            ('Lingual artery.l', 'lingual_a_l', 'Lingual artery (L)', 'artery'),
        ]:
            if sid not in seen_sids:
                singles.append({
                    'src': src, 'sid': sid, 'name': name, 'category': cat, 'sub': 0,
                    'is_unmerged_child': False, 'parent_group_id': None, 'keep_whole': False, 'landmark_budget': None,
                })
                seen_sids.add(sid)

    skin_regions = list(cat_mod.SKIN_REGIONS)
    pin_names = list(cat_mod.PIN_NAMES)
    attach_prefix = {k: list(v) for k, v in cat_mod.ATTACH_PREFIX.items()}
    return singles, groups_keep, unmerged_edges, skin_regions, pin_names, attach_prefix


def default_include_pod_for_object(name: str, obj_type: str, bbox_mm: tuple[list[float], list[float]] | None) -> tuple[str, str]:
    """Default-include / explicit-exclude pod routing across all 7,184 Startup.blend objects."""
    if NC_BLOCKED_RE.search(name):
        return ('EXCLUDED_NC', 'CC-BY-NC / CC-BY-NC-SA compliance block')
    if obj_type in ('FONT', 'LIGHT', 'CAMERA', 'EMPTY'):
        return ('EXCLUDED_HELPER', f'non-geometric Blender {obj_type}')
    if ANN_SUFFIX_RE.search(name):
        return ('EXCLUDED_ANNOTATION', 'annotation/attachment helper suffix')
    if name.endswith('-profile') or 'reference' in name.lower():
        return ('EXCLUDED_HELPER', 'curve bevel profile or reference helper')
    if bbox_mm is None or bbox_mm[0] is None:
        return ('EXCLUDED_EMPTY', 'empty mesh or curve')
    lo, hi = bbox_mm
    cz = 0.5 * (lo[2] + hi[2])
    ax = 0.5 * abs(lo[0] + hi[0])
    if cz >= 1490.0 and ax < 140.0:
        return ('head_face', 'default_include_bbox')
    if 1180.0 <= cz <= 1600.0 and ax <= 255.0:
        return ('neck_bp', 'default_include_bbox')
    if 680.0 <= cz <= 1375.0 and ax > 155.0:
        return ('upper_limb', 'default_include_bbox')
    if 880.0 <= cz <= 1440.0:
        return ('thorax_abd', 'default_include_bbox')
    if 650.0 <= cz < 1060.0:
        return ('hip', 'default_include_bbox')
    if cz < 780.0:
        return ('lower_limb', 'default_include_bbox')
    return ('spine_pain', 'default_include_bbox')
