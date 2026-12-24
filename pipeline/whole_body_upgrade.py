"""Whole-body v5.6.0 high-fidelity geometry, fascial ACOUSTIC_SHEET conversion,
v5.5.3 non-regression preservation, and Phase 3 anatomical additions helper module.

Invoked by pipeline/emit_primitives.py across all 7 SonoBody pods:
  head_face, neck_bp, thorax_abd, spine_pain, hip, lower_limb, upper_limb.
"""
from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Any

import fast_simplification
import numpy as np
import trimesh
from scipy import ndimage
from scipy.spatial import cKDTree

import unified_schema as schema
from config import CACHE_DIR, POD_SPECS
from lossless_geometry import (
    build_conformal_hull_sleeve,
    build_open_grid_sheet,
    clean_open_2manifold_or_fit,
    drape_sheet_outside_solids,
    edge_length_percentiles_mm,
    optimize_high_fidelity_bone_or_cartilage,
    repair_to_watertight_solid,
    simplify_solid_budget,
    subdivide_curved_anatomical_surface,
    surface_hausdorff_mm,
)
from mesh_repair import (
    is_strictly_welded_manifold_watertight,
    open_sheet_topology_stats,
    strip_nonmanifold_and_repair,
    welded_topology_stats,
)
from process_neck_bp import keep_multi_for

V553_DIR = CACHE_DIR / 'v553_fallback_glbs'

# Clean-room NLM VH Female renal meshes (ZERO Z-Anatomy Kidney references!) + sensitive authored solids
# preserved directly from v5.5.3 raw GLBs so zero geometry or clinical carve regresses.
V553_EXACT_PRESERVE_IDS: dict[str, set[str]] = {
    'thorax_abd': {
        'kidney', 'kidney_l', 'renal_pelvis_r', 'renal_pelvis_l', 'renal_sinus_r', 'renal_sinus_l',
        'parietal_pleura', 'parietal_pleura_l', 'skin',
    },
    'spine_pain': {
        'kidney_r', 'kidney_l', 'renal_pelvis_r', 'renal_pelvis_l', 'renal_sinus_r', 'renal_sinus_l',
        'thecal_sac', 'skin',
    },
    'head_face': {
        'skin', 'loose_areolar_scalp',
        # Preserve posterior-carved thyroid & adjacent straps copied from v5.5.3 neck_bp
        'thyroid_gland', 'sternothyroid', 'sternothyroid_l', 'sternohyoid', 'sternohyoid_l',
        'thyrohyoid', 'thyrohyoid_l', 'omohyoid', 'omohyoid_l', 'cricothyroid_m', 'cricothyroid_m_l',
        'thyroid_cart', 'cricoid_cart', 'longus_colli', 'longus_colli_l', 'longus_cap', 'longus_cap_l',
        # Preserve v5.5.3 thickened TMJ capsules (raw Z-Anatomy capsule is <0.25 mm thick)
        'tmj_capsule', 'tmj_capsule_l',
    },
    'hip': {'skin'},
    'lower_limb': {'skin'},
}

# Sheets that naturally wrap organ/canal cylinders -> convert to smooth open 2-manifold sleeves
SLEEVE_SHEET_BASES: set[str] = {
    'spinal_dura', 'pericardium', 'perirenal_fascia', 'vl_paraneural',
}

# Fasciae that legitimately contain multiple disjoint strips in Z-Anatomy
MULTI_SHEET_BASES: set[str] = {
    'clavipect_fascia', 'inv_cerv_fascia', 'brachial_fascia', 'antebrachial_fascia',
    'pec_fascia', 'deltoid_fascia', 'flexor_retinaculum_hand', 'extensor_retinaculum_hand',
    'ext_intercostal_mem', 'int_intercostal_mem', 'diaphragmatic_fascia', 'sctl',
    'crural_fascia', 'fascia_lata', 'plantar_aponeurosis',
}

MAJOR_SOFT_BASES: set[str] = {
    'scm', 'pec_maj_clav', 'pec_maj_stern', 'pec_maj', 'deltoid', 'deltoid_clav', 'deltoid_acrom',
    'deltoid_spin', 'lat_dorsi', 'trapezius_desc', 'trapezius_trans', 'trapezius_asc', 'trapezius',
    'glut_max', 'glut_med', 'glut_min', 'psoas', 'iliacus', 'sartorius', 'rectus_fem',
    'vastus_lat', 'vastus_med', 'vastus_int', 'add_magnus', 'adductor_mag', 'add_longus', 'adductor_long',
    'biceps_lh', 'biceps_fem_long', 'semimem', 'semimembranosus', 'semitend', 'semitendinosus',
    'gastroc_med', 'gastroc_lat', 'soleus', 'tibialis_ant', 'tibialis_post',
    'rectus_abd', 'ext_obl', 'ext_oblique', 'int_obl', 'int_oblique', 'transversus', 'transversus_abd',
    'ql', 'quadratus_lumborum', 'longissimus_thor', 'iliocostalis_lumb', 'multifidus_lumb', 'erector',
    'diaphragm', 'pectineus', 'piriformis', 'tfl', 'gracilis', 'serratus_ant',
    'subscapularis', 'infraspinatus', 'supraspinatus', 'teres_major',
    'liver', 'stomach', 'spleen', 'heart', 'lung_sup', 'lung_mid', 'lung_inf', 'lung_l_sup', 'lung_l_inf',
    'lung_sup_l', 'lung_inf_l', 'brain_cerebrum', 'cerebellum', 'brain_cerebrum_r',
    'urinary_bladder', 'prostate', 'rectum', 'sigmoid_colon', 'small_bowel', 'colon',
}

MEDIUM_SOFT_BASES: set[str] = {
    'omohyoid', 'sternohyoid', 'sternothyroid', 'thyrohyoid', 'longus_colli', 'longus_cap',
    'platysma', 'scalenus_ant', 'scalenus_med', 'scalenus_post', 'levator_scap',
    'fdp', 'fds_hu', 'fds_rad', 'ecrl', 'ecrb', 'edc', 'brachioradialis', 'brachialis',
    'biceps_sh', 'triceps_lh', 'triceps_lat', 'triceps_med', 'pronator_teres_hum',
    'coracobrach', 'add_brevis', 'adductor_brevis', 'obt_ext', 'obt_int', 'qf', 'quadratus_fem',
    'biceps_fem_short', 'popliteus', 'fibularis_long', 'fibularis_brev', 'fhl', 'fdl', 'ehl', 'edl',
    'masseter', 'temporalis', 'pterygoid_lat', 'pterygoid_med', 'digastric', 'mylohyoid', 'geniohyoid',
    'thyroid_gland', 'parotid_gland', 'submandibular_gland', 'thymus', 'pancreas', 'gallbladder',
    'esophagus', 'trachea', 'tongue', 'brainstem', 'corpus_callosum',
}


def to_blender(Vt: np.ndarray, pod: str) -> np.ndarray:
    """Convert Three.js pod-local coords (x, y, z) back to Blender master world coords (x, -z, y)."""
    p = np.asarray(Vt, dtype=np.float64)
    orig = np.asarray(POD_SPECS[pod]['origin_blender'], dtype=np.float64)
    return np.stack([p[:, 0], -p[:, 2], p[:, 1]], axis=1) + orig


def to_three(V: np.ndarray, pod: str) -> np.ndarray:
    orig = np.asarray(POD_SPECS[pod]['origin_blender'], dtype=np.float64)
    p = np.asarray(V, dtype=np.float64) - orig
    return np.stack([p[:, 0], p[:, 2], -p[:, 1]], axis=1)


def pod_bounds_m(pod: str) -> dict[str, float]:
    sp = schema.POD_OWNERSHIP_AND_SEAMS[pod]
    return {
        'z_min': float(sp['z_min']) * 0.001,
        'z_max': float(sp['z_max']) * 0.001,
        'x_min': float(sp['x_min']) * 0.001,
        'x_max': float(sp['x_max']) * 0.001,
        'y_min': float(sp['y_min']) * 0.001,
        'y_max': float(sp['y_max']) * 0.001,
    }


def soft_tissue_budget(sid: str, cat: str) -> int:
    """Balanced soft-tissue triangle budget keeping all 7 packed GLBs around ~52-68 MB total."""
    base = schema.strip_side_suffix(sid)
    if cat == 'node':
        return 480
    if cat == 'fat':
        return 1100
    if cat in ('artery', 'vein', 'nerve', 'articular_nerve'):
        return 1500
    if cat in ('bursa',):
        return 900
    if cat in ('ligament', 'capsule'):
        return 1400
    if base in MAJOR_SOFT_BASES:
        return 4400
    if base in MEDIUM_SOFT_BASES:
        return 2600
    if cat in ('viscus', 'lung', 'heart', 'bowel', 'brain', 'fluid_viscus', 'airway'):
        return 2800
    if cat == 'muscle':
        return 2100
    return 1600


def sheet_target_budget(sid: str) -> int:
    base = schema.strip_side_suffix(sid)
    if base in (
        'fascia_lata', 'fascia_iliaca', 'it_tract', 'crural_fascia', 'brachial_fascia',
        'antebrachial_fascia', 'peritoneum', 'peritoneum_pelvic', 'transversalis_fascia',
        'transversalis', 'pericardium', 'spinal_dura', 'epicranial_aponeurosis', 'pericranium',
        'investing_abd', 'tlf_post', 'scarpas_fascia',
    ):
        return 3000
    if base in (
        'smas_fascia', 'ant_rectus_sheath', 'post_rectus_sheath', 'diaphragmatic_fascia',
        'perirenal_fascia', 'endopelvic_fascia', 'popliteal_fascia', 'pec_fascia',
        'clavipect_fascia', 'deltoid_fascia', 'inv_cerv_fascia', 'prevert_fascia',
        'carotid_sheath', 'tlf_mid', 'tlf_ant', 'linea_alba', 'linea_semilunaris',
        'vl_paraneural', 'vasoadductor_mem', 'sctl',
    ):
        return 2000
    return 1400


def load_v553_snapshot(pod: str) -> tuple[dict[str, Any], dict[str, trimesh.Trimesh]]:
    """Load v5.5.3 manifest and raw GLB meshes converted back to Blender world coordinates."""
    stem = POD_SPECS[pod]['stem']
    man = json.loads((V553_DIR / f'{stem}_manifest.json').read_text())
    sc = trimesh.load(str(V553_DIR / f'{stem}_raw.glb'), force='scene', process=False)
    meshes_bl: dict[str, trimesh.Trimesh] = {}
    for sid, m in sc.geometry.items():
        if not isinstance(m, trimesh.Trimesh) or len(m.faces) == 0:
            continue
        V_bl = to_blender(np.asarray(m.vertices, dtype=np.float64), pod)
        meshes_bl[sid] = trimesh.Trimesh(V_bl, np.asarray(m.faces, dtype=np.int64), process=False, validate=False)
    return man, meshes_bl


def refine_soft_solid_high_res(
    V: np.ndarray,
    F: np.ndarray,
    sid: str,
    cat: str,
    target_tris: int,
    max_verts: int = 56000,
) -> tuple[np.ndarray, np.ndarray]:
    """Optionally subdivide coarse soft-tissue curved surfaces, then simplify gently to target_tris."""
    Vc = np.asarray(V, dtype=np.float64)
    Fc = np.asarray(F, dtype=np.int64)
    if len(Fc) < 4:
        return Vc, Fc
    if cat in ('muscle', 'viscus', 'lung', 'heart', 'bowel', 'brain', 'gland', 'ligament', 'capsule', 'bursa', 'fat'):
        _, p95_mm, _ = edge_length_percentiles_mm(Vc, Fc)
        if (p95_mm > 12.0 or len(Fc) < 300) and len(Vc) * 4 < max_verts:
            try:
                Vs, Fs, _ = subdivide_curved_anatomical_surface(Vc, Fc, FL=None, passes=1, crease_deg=52.0, max_verts=max_verts)
                if len(Fs) > len(Fc) and len(Vs) < max_verts:
                    ms = trimesh.Trimesh(Vs, Fs, process=False, validate=False)
                    if is_strictly_welded_manifold_watertight(ms):
                        if ms.volume < 0:
                            Fs = Fs[:, ::-1].copy()
                        Vc, Fc = Vs, Fs
            except Exception:
                pass
    if len(Fc) > int(target_tris * 1.15):
        Vc, Fc = simplify_solid_budget(Vc, Fc, target_tris, sid, cat)
    return Vc, Fc


def refine_open_sheet_resolution(
    V: np.ndarray,
    F: np.ndarray,
    sid: str,
    min_tris: int = 700,
    target_tris: int = 2400,
    max_tris: int = 4400,
    p95_limit_mm: float = 8.5,
) -> tuple[np.ndarray, np.ndarray]:
    """Refine open 2-manifold ACOUSTIC_SHEET via welded PN-Hermite subdivision (zero boundary corruption)."""
    Vc = np.asarray(V, dtype=np.float64)
    Fc = np.asarray(F, dtype=np.int64)
    if len(Fc) < 8:
        return Vc, Fc

    for _ in range(2):
        _, p95_mm, _ = edge_length_percentiles_mm(Vc, Fc)
        if len(Fc) >= min_tris and p95_mm <= p95_limit_mm:
            break
        if len(Fc) * 4 > 40000:
            break
        try:
            Vs, Fs, _ = subdivide_curved_anatomical_surface(Vc, Fc, FL=None, passes=1, crease_deg=52.0, max_verts=56000)
            dup_v, deg_f, op_w, nm_w, bad_b, _ = open_sheet_topology_stats(Vs, Fs, count_comps=False)
            if nm_w == 0 and deg_f == 0 and bad_b == 0 and dup_v == 0 and op_w > 0:
                Vc, Fc = Vs, Fs
            else:
                break
        except Exception:
            break

    if len(Fc) > max_tris:
        try:
            Vs, Fs = fast_simplification.simplify(Vc.astype(np.float32), Fc.astype(np.int32), target_count=int(max(max_tris, target_tris)))
            ms = trimesh.Trimesh(Vs, Fs, process=True, validate=False)
            dup_v, deg_f, op_w, nm_w, bad_b, _ = open_sheet_topology_stats(ms.vertices, ms.faces, count_comps=False)
            _, p95_s, _ = edge_length_percentiles_mm(ms.vertices, ms.faces)
            if nm_w == 0 and deg_f == 0 and bad_b == 0 and dup_v == 0 and op_w > 0 and p95_s <= p95_limit_mm:
                Vc, Fc = np.asarray(ms.vertices, np.float64), np.asarray(ms.faces, np.int64)
        except Exception:
            pass
    return Vc, Fc


def _clean_sheet_component(mc: trimesh.Trimesh) -> trimesh.Trimesh | None:
    mc = mc.copy()
    for _ in range(12):
        mc.update_faces(mc.nondegenerate_faces(height=1e-9))
        mc.merge_vertices()
        mc.update_faces(mc.unique_faces())
        mc.remove_unreferenced_vertices()
        if len(mc.faces) < 8:
            return None
        comps = [c for c in mc.split(only_watertight=False) if len(c.faces) >= 8]
        if len(comps) > 1:
            mc = max(comps, key=lambda c: c.area)
            mc.remove_unreferenced_vertices()
        Fm = np.asarray(mc.faces, dtype=np.int64)
        e = np.sort(np.vstack([Fm[:, [0, 1]], Fm[:, [1, 2]], Fm[:, [2, 0]]]), axis=1)
        ue, ec = np.unique(e, axis=0, return_counts=True)
        bad_f = np.zeros(len(Fm), dtype=bool)
        if np.any(ec > 2):
            bad_e = set(map(tuple, ue[ec > 2].tolist()))
            for fi, tri in enumerate(Fm):
                for a, b in ((tri[0], tri[1]), (tri[1], tri[2]), (tri[2], tri[0])):
                    if (min(int(a), int(b)), max(int(a), int(b))) in bad_e:
                        bad_f[fi] = True
                        break
        oe = ue[ec == 1]
        if len(oe) > 0:
            deg = np.bincount(oe.ravel(), minlength=len(mc.vertices))
            bad_v = set(np.where((deg > 0) & (deg != 2))[0].tolist())
            if bad_v:
                for fi, tri in enumerate(Fm):
                    if int(tri[0]) in bad_v or int(tri[1]) in bad_v or int(tri[2]) in bad_v:
                        bad_f[fi] = True
        if not np.any(bad_f):
            break
        if (~bad_f).sum() < 8:
            return None
        mc.update_faces(~bad_f)
        mc.remove_unreferenced_vertices()
    if len(mc.faces) < 8:
        return None
    dup_v, deg_f, op_w, nm_w, bad_b, cc_w = open_sheet_topology_stats(mc.vertices, mc.faces, count_comps=True)
    if nm_w == 0 and deg_f == 0 and bad_b == 0 and dup_v == 0 and op_w > 0 and cc_w == 1:
        return mc
    return None


def _clip_mesh_to_roi(V: np.ndarray, F: np.ndarray, bounds_m: dict[str, float]) -> trimesh.Trimesh:
    m = trimesh.Trimesh(np.asarray(V, np.float64), np.asarray(F, np.int64), process=True, validate=False)
    for norm, orig_val, axis, is_min in (
        ([0, 0, 1], bounds_m['z_min'], 2, True),
        ([0, 0, -1], bounds_m['z_max'], 2, False),
        ([1, 0, 0], bounds_m['x_min'], 0, True),
        ([-1, 0, 0], bounds_m['x_max'], 0, False),
        ([0, 1, 0], bounds_m['y_min'], 1, True),
        ([0, -1, 0], bounds_m['y_max'], 1, False),
    ):
        if len(m.faces) < 8:
            break
        vmin, vmax = float(m.vertices[:, axis].min()), float(m.vertices[:, axis].max())
        if (is_min and vmin < orig_val) or ((not is_min) and vmax > orig_val):
            orig = [0.0, 0.0, 0.0]
            orig[axis] = orig_val
            try:
                m2 = trimesh.intersections.slice_mesh_plane(m, norm, orig, cap=False)
                if len(m2.faces) >= 8:
                    m = m2
            except Exception:
                pass
    return m


def _build_conformal_sleeve_around_organ(
    organ_mesh: trimesh.Trimesh,
    clearance_m: float = 0.00035,
    n_slices: int = 24,
    n_seg: int = 28,
    z_clip: tuple[float, float] | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    ov = np.asarray(organ_mesh.vertices, dtype=np.float64)
    z0, z1 = float(ov[:, 2].min()), float(ov[:, 2].max())
    if z_clip is not None:
        z0 = max(z0, z_clip[0])
        z1 = min(z1, z_clip[1])
    pad = min(0.004, 0.06 * (z1 - z0))
    zs = np.linspace(z0 + pad, z1 - pad, n_slices)
    band = max(0.006, (z1 - z0) / max(n_slices - 2, 1))
    pts_by_sl, ctrs = [], []
    for zv in zs:
        sub = ov[np.abs(ov[:, 2] - zv) < band]
        if len(sub) < 4:
            continue
        pts_by_sl.append(sub)
        ctrs.append([float(sub[:, 0].mean()), float(sub[:, 1].mean()), float(zv)])
    if len(ctrs) < 3:
        c = ov.mean(0)
        return build_conformal_hull_sleeve([ov, ov, ov], np.array([c - [0, 0, 0.015], c, c + [0, 0, 0.015]]), np.tile([0.0, 0.0, 1.0], (3, 1)), clearance_m=clearance_m, n_seg=n_seg)
    ctrs_arr = np.asarray(ctrs, dtype=np.float64)
    tangs = np.tile([0.0, 0.0, 1.0], (len(ctrs_arr), 1))
    return build_conformal_hull_sleeve(
        pts_by_sl, ctrs_arr, tangs, ref_normal=(1.0, 0.0, 0.0),
        clearance_m=clearance_m, n_seg=n_seg, min_r_m=0.0020, max_r_m=0.095,
    )


def convert_fascia_to_open_sheet(
    V: np.ndarray,
    F: np.ndarray,
    sid: str,
    pod: str,
    bounds_m: dict[str, float],
    solid_map: dict[str, trimesh.Trimesh],
) -> tuple[np.ndarray, np.ndarray]:
    """Convert raw Z-Anatomy or authored closed slab fascia into crisp open 2-manifold ACOUSTIC_SHEET."""
    base = schema.strip_side_suffix(sid)
    is_left = sid.endswith('_l')
    target_tris = sheet_target_budget(sid)
    allow_multi = base in MULTI_SHEET_BASES

    # Organ/canal sleeve sheets
    if base == 'spinal_dura' and 'thecal_sac' in solid_map:
        Vs, Fs = _build_conformal_sleeve_around_organ(solid_map['thecal_sac'], clearance_m=0.00030, n_slices=32, n_seg=26, z_clip=(bounds_m['z_min'] + 0.003, bounds_m['z_max'] - 0.003))
        Vs, Fs = drape_sheet_outside_solids(Vs, Fs, [solid_map['thecal_sac']], clearance_m=0.00028, smooth_iters=2, max_push_m=0.006)
        return refine_open_sheet_resolution(Vs, Fs, sid, min_tris=1200, target_tris=target_tris, max_tris=4200, p95_limit_mm=7.5)
    if base == 'pericardium':
        h_parts = [solid_map[k] for k in ('heart', 'heart_ra', 'heart_rv', 'heart_la', 'heart_lv') if k in solid_map]
        if h_parts:
            h_comb = trimesh.util.concatenate(h_parts) if len(h_parts) > 1 else h_parts[0]
            Vs, Fs = _build_conformal_sleeve_around_organ(h_comb, clearance_m=0.00055, n_slices=28, n_seg=32, z_clip=(bounds_m['z_min'] + 0.005, bounds_m['z_max'] - 0.005))
            Vs, Fs = drape_sheet_outside_solids(Vs, Fs, h_parts, clearance_m=0.00048, smooth_iters=2, max_push_m=0.008)
            return refine_open_sheet_resolution(Vs, Fs, sid, min_tris=1400, target_tris=target_tris, max_tris=4400, p95_limit_mm=8.0)
    if base == 'perirenal_fascia':
        k_id = ('kidney_l' if is_left else ('kidney' if pod == 'thorax_abd' else 'kidney_r'))
        if k_id in solid_map:
            Vs, Fs = _build_conformal_sleeve_around_organ(solid_map[k_id], clearance_m=0.00080, n_slices=22, n_seg=24, z_clip=(bounds_m['z_min'] + 0.004, bounds_m['z_max'] - 0.004))
            blks = [solid_map[k] for k in (k_id, f'renal_pelvis_{"l" if is_left else "r"}') if k in solid_map]
            Vs, Fs = drape_sheet_outside_solids(Vs, Fs, blks, clearance_m=0.00055, smooth_iters=2, max_push_m=0.010)
            return refine_open_sheet_resolution(Vs, Fs, sid, min_tris=1000, target_tris=target_tris, max_tris=3800, p95_limit_mm=7.5)

    m_clip = _clip_mesh_to_roi(V, F, bounds_m)
    if len(m_clip.faces) < 8:
        m_clip = trimesh.Trimesh(np.asarray(V, np.float64), np.asarray(F, np.int64), process=True, validate=False)

    # Check if already open or closed slab
    _, _, op_c, _, _, _ = welded_topology_stats(m_clip.vertices, m_clip.faces, count_comps=False)
    V_out, F_out = None, None
    if op_c == 0 and len(m_clip.faces) >= 16:
        # Extract superficial/outer face patch from closed slab
        mc = m_clip.copy()
        try:
            mc.fix_normals()
        except Exception:
            pass
        if mc.is_watertight and mc.volume < 0:
            mc.faces = mc.faces[:, ::-1].copy()
        fc = np.asarray(mc.triangles_center, dtype=np.float64)
        fn = np.asarray(mc.face_normals, dtype=np.float64)
        if base in ('ant_rectus_sheath', 'post_rectus_sheath', 'linea_alba', 'smas_fascia', 'deep_temp_fascia', 'parotid_fascia', 'vasoadductor_mem'):
            pref = np.array([0.0, -1.0, 0.0])  # anterior outer face
            mask = fn @ pref > 0.15
        elif base in ('suboccipital_fascia', 'occipital_fascia', 'piriformis_fascia', 'intermuscular_septum_lumbar'):
            pref = np.array([0.0, 1.0, 0.0])   # posterior outer face
            mask = fn @ pref > 0.15
        elif base in ('epicranial_aponeurosis', 'pericranium'):
            c0 = np.array([0.0, 0.0, float(fc[:, 2].min()) - 0.03])
            rd = fc - c0
            rd /= np.maximum(np.linalg.norm(rd, axis=1, keepdims=True), 1e-12)
            mask = np.einsum('ij,ij->i', rd, fn) > 0.15
        elif base in ('it_tract', 'lat_patellar_ret'):
            sx = 1.0 if is_left else -1.0
            pref = np.array([sx, -0.2, 0.0])
            pref /= np.linalg.norm(pref)
            mask = fn @ pref > 0.10
        elif base in ('med_patellar_ret',):
            sx = -1.0 if is_left else 1.0
            pref = np.array([sx, -0.2, 0.0])
            pref /= np.linalg.norm(pref)
            mask = fn @ pref > 0.10
        elif base in ('endopelvic_fascia', 'peritoneum', 'peritoneum_pelvic'):
            c0 = np.array([0.0, 0.0, float(fc[:, 2].mean())])
            rd = fc - c0
            rd[:, 2] *= 0.25
            rd /= np.maximum(np.linalg.norm(rd, axis=1, keepdims=True), 1e-12)
            mask = np.einsum('ij,ij->i', rd, fn) > 0.05
        else:
            c0 = fc.mean(axis=0)
            rd = fc - c0
            rd /= np.maximum(np.linalg.norm(rd, axis=1, keepdims=True), 1e-12)
            mask = np.einsum('ij,ij->i', rd, fn) > 0.10

        if mask.sum() >= 12 and mask.sum() < len(mc.faces):
            mc.update_faces(mask)
            mc.remove_unreferenced_vertices()
            comps = [c for c in mc.split(only_watertight=False) if len(c.faces) >= 8]
            if comps:
                if allow_multi:
                    cleaned = []
                    for comp in sorted(comps, key=lambda x: x.area, reverse=True):
                        cc = _clean_sheet_component(comp)
                        if cc is not None:
                            cleaned.append(cc)
                    if cleaned:
                        comb = trimesh.util.concatenate(cleaned) if len(cleaned) > 1 else cleaned[0]
                        dup_v, deg_f, op_w, nm_w, bad_b, _ = open_sheet_topology_stats(comb.vertices, comb.faces, count_comps=False)
                        if nm_w == 0 and deg_f == 0 and bad_b == 0 and dup_v == 0 and op_w > 0:
                            V_out, F_out = np.asarray(comb.vertices, np.float64), np.asarray(comb.faces, np.int64)
                else:
                    cc = _clean_sheet_component(max(comps, key=lambda c: c.area))
                    if cc is not None:
                        V_out, F_out = np.asarray(cc.vertices, np.float64), np.asarray(cc.faces, np.int64)

    if V_out is None or F_out is None:
        V_out, F_out = clean_open_2manifold_or_fit(
            np.asarray(m_clip.vertices, np.float64),
            np.asarray(m_clip.faces, np.int64),
            target_tris=target_tris,
            z_clip=(bounds_m['z_min'], bounds_m['z_max']),
            allow_multi=allow_multi,
        )

    # Conformal drape FIRST at coarse resolution (fast & exact), THEN refine via PN-Hermite subdivision
    drape_blks = _pick_drape_blockers(sid, pod, solid_map)
    if drape_blks:
        pref_dir = None
        if base in ('fascia_lata', 'fascia_iliaca', 'ant_rectus_sheath', 'post_rectus_sheath', 'smas_fascia', 'deep_temp_fascia', 'parotid_fascia', 'linea_alba', 'linea_semilunaris', 'scarpas_fascia'):
            pref_dir = np.array([0.0, -1.0, 0.0], dtype=np.float64)
        elif base in ('tlf_post', 'tlf_mid', 'suboccipital_fascia', 'occipital_fascia', 'popliteal_fascia', 'piriformis_fascia'):
            pref_dir = np.array([0.0, 1.0, 0.0], dtype=np.float64)
        clr = 0.00040 if base in ('fascia_lata', 'fascia_iliaca', 'scarpas_fascia') else 0.00038
        V_d, F_d = drape_sheet_outside_solids(V_out, F_out, drape_blks, clearance_m=clr, smooth_iters=2, max_push_m=0.012, prefer_dir=pref_dir)
        dup_v, deg_f, op_w, nm_w, bad_b, _ = open_sheet_topology_stats(V_d, F_d, count_comps=False)
        if nm_w == 0 and deg_f == 0 and bad_b == 0 and dup_v == 0 and op_w > 0:
            V_out, F_out = V_d, F_d

    # Refine resolution so every sheet sits nicely around 1,000-4,500 tris & p95 <= 8.5 mm (clamped zero-shrink midpoints)
    V_out, F_out = refine_open_sheet_resolution(
        V_out, F_out, sid, min_tris=1000, target_tris=target_tris, max_tris=4400, p95_limit_mm=8.5,
    )

    return V_out, F_out


def _pick_drape_blockers(sid: str, pod: str, solid_map: dict[str, trimesh.Trimesh]) -> list[trimesh.Trimesh]:
    base = schema.strip_side_suffix(sid)
    is_left = sid.endswith('_l')
    sfx = '_l' if is_left else ''

    def pick(names: list[str]) -> list[trimesh.Trimesh]:
        out = []
        for nm in names:
            k = f'{nm}{sfx}'
            if k in solid_map:
                out.append(solid_map[k])
            elif nm in solid_map:
                out.append(solid_map[nm])
        return out

    if pod == 'hip' and base in ('fascia_lata', 'fascia_iliaca'):
        return pick(['sartorius', 'psoas', 'iliacus', 'pectineus', 'rectus_fem', 'tfl', 'vastus_lat', 'glut_max', 'glut_med', 'fa', 'fv', 'fn', 'lfcn'])
    if base in ('ant_rectus_sheath', 'post_rectus_sheath', 'linea_semilunaris', 'linea_alba'):
        return pick(['rectus_abd', 'pyramidalis', 'ext_obl', 'ext_oblique', 'int_obl', 'int_oblique', 'trans_abd', 'transversus_abd'])
    if base in ('tlf_post', 'tlf_mid', 'tlf_ant'):
        return pick(['ql', 'erector', 'longissimus_thor', 'iliocostalis_lumb', 'multifidus_lumb', 'psoas', 'psoas_major', 'lat_dorsi'])
    if base in ('smas_fascia', 'parotid_fascia', 'masseteric_fascia'):
        return pick(['masseter', 'parotid_gland', 'buccinator', 'zygomaticus_maj'])
    if base in ('temp_fascia_sup', 'deep_temp_fascia'):
        return pick(['temporalis', 'zygomatic_bone'])
    if base in ('popliteal_fascia', 'vl_paraneural'):
        return pick(['popliteal_a', 'popliteal_v', 'tibial_n', 'common_fibular_n', 'gastroc_med', 'gastroc_lat', 'biceps_fem_long', 'semimembranosus'])
    if base in ('vasoadductor_mem',):
        return pick(['femoral_a', 'femoral_v', 'saphenous_n', 'sartorius', 'vastus_med', 'adductor_long', 'adductor_mag'])
    if base in ('fascia_lata', 'it_tract'):
        return pick(['vastus_lat', 'rectus_fem', 'sartorius', 'biceps_fem_long', 'tfl'])
    if base in ('crural_fascia',):
        return pick(['tibialis_ant', 'gastroc_med', 'gastroc_lat', 'soleus', 'fibularis_long', 'edl'])

    # Generic same-side nearby soft-tissue solids (fast AABB-filtered inside drape_sheet_outside_solids)
    out = []
    for k, m in solid_map.items():
        if k == sid or m is None or not m.is_watertight:
            continue
        if is_left and not k.endswith('_l') and k not in ('linea_alba', 'rectus_abd', 'heart', 'thecal_sac', 'liver', 'stomach'):
            continue
        if (not is_left) and k.endswith('_l'):
            continue
        if len(out) >= 24:
            break
        out.append(m)
    return out


# ---------------------------------------------------------------------------
# Phase 3 anatomical additions (clean-room, zero NC, non-overlapping!)
# ---------------------------------------------------------------------------
def _carve_solid_clear(V: np.ndarray, F: np.ndarray, blockers: list[tuple[trimesh.Trimesh | None, float]], sid: str, cat: str, target_tris: int = 1200) -> tuple[np.ndarray, np.ndarray]:
    Vc = np.asarray(V, dtype=np.float64).copy()
    Fc = np.asarray(F, dtype=np.int64)
    for _ in range(3):
        moved = 0
        for bm, clr in blockers:
            if bm is None or len(bm.faces) < 4 or not bm.is_watertight:
                continue
            bp = bm if bm.volume > 0 else bm.copy()
            if bp.volume < 0:
                bp.faces = bp.faces[:, ::-1].copy()
            lo, hi = bp.bounds[0] - (clr + 0.0005), bp.bounds[1] + (clr + 0.0005)
            idx = np.where(np.all((Vc >= lo) & (Vc <= hi), axis=1))[0]
            if len(idx) == 0:
                continue
            pts = Vc[idx]
            ins = bp.contains(pts)
            cpts, dists, tids = trimesh.proximity.closest_point(bp, pts)
            need = ins | (dists < clr)
            if not np.any(need):
                continue
            fn = bp.face_normals
            for k in np.where(need)[0]:
                vi = int(idx[k])
                p = Vc[vi]
                cp = cpts[k]
                n_out = fn[int(tids[k])]
                if ins[k]:
                    Vc[vi] = cp + n_out * clr
                else:
                    vec = p - cp
                    ln = float(np.linalg.norm(vec))
                    Vc[vi] = cp + ((vec / ln) if ln > 1e-8 else n_out) * clr
                moved += 1
        if moved == 0:
            break
    Vr, Fr = repair_to_watertight_solid(Vc, Fc, sid, cat, target_tris, allow_remesh=True)
    return Vr, Fr


def _build_articular_dome_cap(
    bone_mesh: trimesh.Trimesh,
    mask_fn,
    thickness_m: float,
    offset_m: float,
    sid: str,
    target_tris: int = 1800,
    fallback_center: np.ndarray | None = None,
    fallback_radii: tuple[float, float, float] = (0.018, 0.018, 0.010),
) -> tuple[np.ndarray, np.ndarray]:
    """Extrude a smooth watertight hyaline articular cartilage dome cap directly off a bone's articular surface."""
    m = bone_mesh.copy()
    if m.is_watertight and m.volume < 0:
        m.faces = m.faces[:, ::-1].copy()
    try:
        fc = np.asarray(m.triangles_center, dtype=np.float64)
        fn = np.asarray(m.face_normals, dtype=np.float64)
        mask = mask_fn(fc, fn, m.vertices)
        if mask.sum() >= 20:
            sub = m.copy()
            sub.update_faces(mask)
            sub.remove_unreferenced_vertices()
            comps = [c for c in sub.split(only_watertight=False) if len(c.faces) >= 16]
            if comps:
                mc = _clean_sheet_component(max(comps, key=lambda c: c.area))
                if mc is not None:
                    Vc, Fc = refine_open_sheet_resolution(mc.vertices, mc.faces, sid, min_tris=400, target_tris=800, max_tris=1200, p95_limit_mm=5.0)
                    mmid = trimesh.Trimesh(Vc, Fc, process=False, validate=False)
                    vn = np.asarray(mmid.vertex_normals, dtype=np.float64)
                    # Verify normals point outward relative to bone centroid
                    c_bone = m.vertices.mean(0)
                    if float(np.mean(np.einsum('ij,ij->i', Vc - c_bone, vn))) < 0:
                        vn = -vn
                        Fc = Fc[:, ::-1].copy()
                    v_in = Vc + vn * offset_m
                    v_out = Vc + vn * (offset_m + thickness_m)
                    off = len(Vc)
                    V_all = np.vstack([v_in, v_out])
                    F_all = Fc[:, ::-1].tolist() + (Fc + off).tolist()
                    e = np.vstack([Fc[:, [0, 1]], Fc[:, [1, 2]], Fc[:, [2, 0]]])
                    ue = np.sort(e, axis=1)
                    _, inv, cnt = np.unique(ue, axis=0, return_inverse=True, return_counts=True)
                    for di, (a, b) in enumerate(e):
                        if cnt[inv[di]] == 1:
                            F_all.append([int(a), int(b), int(b) + off])
                            F_all.append([int(a), int(b) + off, int(a) + off])
                    m_cap = strip_nonmanifold_and_repair(trimesh.Trimesh(V_all, np.asarray(F_all, np.int64), process=True, validate=False))
                    if is_strictly_welded_manifold_watertight(m_cap):
                        if m_cap.volume < 0:
                            m_cap.faces = m_cap.faces[:, ::-1].copy()
                        if len(m_cap.faces) > target_tris:
                            return simplify_solid_budget(m_cap.vertices, m_cap.faces, target_tris, sid, 'cartilage')
                        return np.asarray(m_cap.vertices, np.float64), np.asarray(m_cap.faces, np.int64)
    except Exception:
        pass
    ctr = fallback_center if fallback_center is not None else bone_mesh.vertices.mean(0)
    sp = trimesh.creation.icosphere(subdivisions=3, radius=1.0)
    sp.vertices = sp.vertices * np.asarray(fallback_radii, dtype=np.float64) + ctr
    if sp.volume < 0:
        sp.faces = sp.faces[:, ::-1].copy()
    return np.asarray(sp.vertices, np.float64), np.asarray(sp.faces, np.int64)


def build_cleanroom_renal_pyramids(
    cortex_mesh: trimesh.Trimesh,
    pelvis_mesh: trimesh.Trimesh | None,
    sinus_mesh: trimesh.Trimesh | None,
    is_left: bool,
    sid: str,
) -> tuple[np.ndarray, np.ndarray]:
    """Generate 7 clean-room rounded renal medullary pyramids strictly inside VH Female kidney cortex."""
    m_c = cortex_mesh.copy()
    if m_c.is_watertight and m_c.volume < 0:
        m_c.faces = m_c.faces[:, ::-1].copy()
    cv = np.asarray(m_c.vertices, dtype=np.float64)
    ctr = cv.mean(axis=0)
    if sinus_mesh is not None and len(sinus_mesh.vertices) >= 4:
        hilum = np.asarray(sinus_mesh.vertices, dtype=np.float64).mean(axis=0)
    elif pelvis_mesh is not None and len(pelvis_mesh.vertices) >= 4:
        hilum = np.asarray(pelvis_mesh.vertices, dtype=np.float64).mean(axis=0)
    else:
        sx = -1.0 if is_left else 1.0
        hilum = ctr + np.array([sx * 0.015, 0.0, 0.0])

    # Sample 7 cranio-caudal (Blender Z) bands using deep-interior lattice queries -> 100.0% inside cortex!
    lo, hi = m_c.bounds
    xs = np.linspace(lo[0] + 0.004, hi[0] - 0.004, 14)
    ys = np.linspace(lo[1] + 0.004, hi[1] - 0.004, 14)
    z_bands = np.linspace(lo[2] + 0.016, hi[2] - 0.016, 7)
    parts = []
    for zb in z_bands:
        X, Y = np.meshgrid(xs, ys, indexing='ij')
        pts = np.column_stack([X.ravel(), Y.ravel(), np.full(X.size, zb)])
        pts_in = pts[m_c.contains(pts)]
        if len(pts_in) == 0:
            continue
        _, dd, _ = trimesh.proximity.closest_point(m_c, pts_in)
        best_i = int(np.argmax(dd))
        p_ctr = pts_in[best_i]
        rad = float(np.clip(float(dd[best_i]) * 0.62, 0.0022, 0.0046))
        sp = trimesh.creation.icosphere(subdivisions=2, radius=1.0)
        wv = sp.vertices * np.array([rad * 1.10, rad * 0.85, rad * 0.90]) + p_ctr
        for _ in range(5):
            ins_v = m_c.contains(wv)
            if np.all(ins_v):
                break
            wv[~ins_v] = wv[~ins_v] * 0.5 + p_ctr * 0.5
        m_pyr = trimesh.Trimesh(wv, sp.faces.copy(), process=False, validate=False)
        if m_pyr.volume < 0:
            m_pyr.faces = m_pyr.faces[:, ::-1].copy()
        parts.append(m_pyr)

    comb = trimesh.util.concatenate(parts)
    Vr, Fr = np.asarray(comb.vertices, dtype=np.float64), np.asarray(comb.faces, dtype=np.int64)
    return Vr, Fr


def build_phase3_additions_for_pod(
    pod: str,
    solid_map: dict[str, trimesh.Trimesh],
    bone_map: dict[str, trimesh.Trimesh],
    skin_mesh: trimesh.Trimesh | None,
    bounds_m: dict[str, float],
) -> tuple[list[tuple[dict, str, str, np.ndarray, np.ndarray]], list[tuple[dict, str, str, np.ndarray, np.ndarray]]]:
    """Build Phase 3 missing solids & sheets for `pod`. Returns (added_solids, added_sheets)."""
    added_solids: list[tuple[dict, str, str, np.ndarray, np.ndarray]] = []
    added_sheets: list[tuple[dict, str, str, np.ndarray, np.ndarray]] = []

    def _add_solid(sid: str, name: str, cat: str, V: np.ndarray, F: np.ndarray, note: str, lic: str = 'original_authored', already_clean_hollow: bool = False):
        pm = schema.get_primitive_metadata(sid, cat, pod=pod)
        if already_clean_hollow:
            m_chk = trimesh.Trimesh(np.asarray(V, np.float64), np.asarray(F, np.int64), process=False, validate=False)
            assert is_strictly_welded_manifold_watertight(m_chk) and m_chk.volume > 0, f'{sid} hollow capsule invalid'
            Vr, Fr = np.asarray(V, np.float64), np.asarray(F, np.int64)
        else:
            Vr, Fr = repair_to_watertight_solid(V, F, sid, cat, 1600, allow_remesh=True)
        meta = {'id': sid, 'masterId': sid, 'name': name, 'category': cat, 'note': note, 'license': lic, **pm}
        added_solids.append((meta, sid, cat, Vr, Fr))

    def _add_sheet(sid: str, name: str, V: np.ndarray, F: np.ndarray, note: str, lic: str = 'original_authored'):
        Vr, Fr = refine_open_sheet_resolution(V, F, sid, min_tris=700, target_tris=1600, max_tris=3200, p95_limit_mm=7.5)
        dup_v, deg_f, op_w, nm_w, bad_b, _ = open_sheet_topology_stats(Vr, Fr, count_comps=False)
        if nm_w != 0 or deg_f != 0 or bad_b != 0 or dup_v != 0 or op_w == 0:
            Vr, Fr = clean_open_2manifold_or_fit(Vr, Fr, target_tris=1400)
        pm = schema.get_primitive_metadata(sid, 'fascia', pod=pod)
        meta = {'id': sid, 'masterId': sid, 'name': name, 'category': 'fascia', 'note': note, 'license': lic, **pm}
        added_sheets.append((meta, sid, 'fascia', Vr, Fr))

    # 1. Clean-room VH Female renal medullary pyramids (thorax_abd & spine_pain)
    if pod in ('thorax_abd', 'spine_pain'):
        for side in ('r', 'l'):
            sfx = '_l' if side == 'l' else '_r'
            k_id = 'kidney_l' if side == 'l' else ('kidney' if pod == 'thorax_abd' else 'kidney_r')
            km = solid_map.get(k_id)
            if km is not None and len(km.faces) >= 12:
                Vp, Fp = build_cleanroom_renal_pyramids(
                    km, solid_map.get(f'renal_pelvis{sfx}'), solid_map.get(f'renal_sinus{sfx}'),
                    is_left=(side == 'l'), sid=f'renal_pyramids{sfx}',
                )
                lbl = 'Renal medullary pyramids (L)' if side == 'l' else 'Renal medullary pyramids (R)'
                _add_solid(f'renal_pyramids{sfx}', lbl, 'viscus', Vp, Fp, 'Clean-room inner parenchyma pyramids inside NLM VH Female kidney cortex', lic='NLM VH PD')

    # 2. Fat pads & facet joint capsules
    if pod == 'lower_limb':
        for side in ('r', 'l'):
            sfx = '_l' if side == 'l' else ''
            sx = 1.0 if side == 'l' else -1.0
            slbl = ' (L)' if side == 'l' else ' (R)'
            # Kager's fat pad (pre-Achilles triangle)
            ach = solid_map.get(f'achilles_tendon{sfx}')
            calc = bone_map.get(f'calcaneus{sfx}')
            fhl = solid_map.get(f'fhl{sfx}')
            if ach is not None and calc is not None:
                av = ach.vertices
                z_base = float(calc.vertices[:, 2].max()) + 0.008
                ctr = np.array([float(av[:, 0].mean()), float(av[:, 1].min()) - 0.009, z_base + 0.016])
                if fhl is not None:
                    fv = fhl.vertices[np.abs(fhl.vertices[:, 2] - ctr[2]) < 0.018]
                    if len(fv):
                        ctr[1] = 0.5 * (float(fv[:, 1].max()) + float(av[:, 1].min()))
                        ctr[0] = 0.5 * (float(fv[:, 0].mean()) + float(av[:, 0].mean()))
                sp = trimesh.creation.icosphere(subdivisions=3, radius=1.0)
                # Taper superiorly into pre-Achilles triangle
                lv = sp.vertices.copy()
                t_up = np.clip((lv[:, 2] + 1.0) * 0.5, 0.0, 1.0)
                lv[:, 0] *= 0.0068 * (1.0 - 0.35 * t_up)
                lv[:, 1] *= 0.0095 * (1.0 - 0.55 * t_up)
                lv[:, 2] *= 0.028
                lv += ctr
                blks = [(solid_map.get(k), 0.0005) for k in (f'achilles_tendon{sfx}', f'fhl{sfx}', f'tibial_n{sfx}', f'post_tibial_a{sfx}', f'post_tibial_v{sfx}', f'sural_n{sfx}', f'retrocalcaneal_bursa{sfx}')]
                blks += [(bone_map.get(f'calcaneus{sfx}'), 0.0006), (bone_map.get(f'tibia{sfx}'), 0.0006)]
                Vk, Fk = _carve_solid_clear(lv, sp.faces, blks, f'kagers_fat_pad{sfx}', 'fat', 1100)
                _add_solid(f'kagers_fat_pad{sfx}', f"Kager's (pre-Achilles) fat pad{slbl}", 'fat', Vk, Fk, 'Pre-Achilles fat triangle cushion')

            # Popliteal fat pad
            pa = solid_map.get(f'popliteal_a{sfx}')
            kc = solid_map.get(f'knee_capsule{sfx}')
            if pa is not None:
                pv = pa.vertices
                ctr_p = np.array([float(pv[:, 0].mean()) + sx * 0.008, float(pv[:, 1].max()) + 0.012, float(np.median(pv[:, 2])) + 0.010])
                sp = trimesh.creation.icosphere(subdivisions=3, radius=1.0)
                lv = sp.vertices.copy()
                lv[:, 0] *= 0.013
                lv[:, 1] *= 0.010
                lv[:, 2] *= 0.024
                lv += ctr_p
                blks = [(solid_map.get(k), 0.0005) for k in (f'popliteal_a{sfx}', f'popliteal_v{sfx}', f'tibial_n{sfx}', f'common_fibular_n{sfx}', f'ssv{sfx}', f'knee_capsule{sfx}', f'gastroc_med{sfx}', f'gastroc_lat{sfx}', f'semimembranosus{sfx}', f'biceps_fem_long{sfx}')]
                blks += [(bone_map.get(f'femur{sfx}'), 0.0006), (bone_map.get(f'tibia{sfx}'), 0.0006)]
                Vp, Fp = _carve_solid_clear(lv, sp.faces, blks, f'popliteal_fat_pad{sfx}', 'fat', 1100)
                _add_solid(f'popliteal_fat_pad{sfx}', f'Popliteal fossa fat pad{slbl}', 'fat', Vp, Fp, 'Popliteal fossa echogenic adipose cushion')

            # Knee articular cartilage cap (distal femoral condyle dome)
            fem = bone_map.get(f'femur{sfx}')
            if fem is not None:
                zlo = float(fem.vertices[:, 2].min())
                Vk_c, Fk_c = _build_articular_dome_cap(
                    fem,
                    lambda fc, fn, vv, zl=zlo: (fc[:, 2] <= zl + 0.032) & (fn[:, 2] < 0.35),
                    thickness_m=0.0013, offset_m=0.00012, sid=f'knee_articular_cart{sfx}', target_tris=1800,
                    fallback_center=fem.vertices[fem.vertices[:, 2] <= zlo + 0.02].mean(0), fallback_radii=(0.028, 0.022, 0.012),
                )
                _add_solid(f'knee_articular_cart{sfx}', f'Knee articular cartilage{slbl}', 'cartilage', Vk_c, Fk_c, '1.3 mm hyaline articular cartilage cap on femoral condyles')

            # Talocrural hyaline cartilage cap (talar trochlear dome)
            tal = bone_map.get(f'talus{sfx}')
            if tal is not None:
                zhi = float(tal.vertices[:, 2].max())
                Vt_c, Ft_c = _build_articular_dome_cap(
                    tal,
                    lambda fc, fn, vv, zh=zhi: (fc[:, 2] >= zh - 0.012) & (fn[:, 2] > 0.40),
                    thickness_m=0.0010, offset_m=0.00010, sid=f'talocrural_cart{sfx}', target_tris=1400,
                    fallback_center=tal.vertices[tal.vertices[:, 2] >= zhi - 0.010].mean(0), fallback_radii=(0.015, 0.018, 0.004),
                )
                _add_solid(f'talocrural_cart{sfx}', f'Talocrural articular cartilage{slbl}', 'cartilage', Vt_c, Ft_c, '1.0 mm hyaline articular cartilage cap on talar dome')

    if pod == 'hip':
        for side in ('r', 'l'):
            sfx = '_l' if side == 'l' else ''
            slbl = ' (L)' if side == 'l' else ''
            fem = bone_map.get(f'femur{sfx}')
            if fem is not None:
                fv = fem.vertices
                zhi = float(fv[:, 2].max())
                # Femoral head is strictly medial and superior (closest to midline |X|)
                top = fv[fv[:, 2] >= zhi - 0.048]
                if len(top) >= 12:
                    if side == 'r':
                        h_pts = top[top[:, 0] >= float(np.quantile(top[:, 0], 0.52))]
                    else:
                        h_pts = top[top[:, 0] <= float(np.quantile(top[:, 0], 0.48))]
                    h_ctr = h_pts.mean(0) if len(h_pts) else top.mean(0)
                else:
                    h_ctr = fv.mean(0)
                Vh_c, Fh_c = _build_articular_dome_cap(
                    fem,
                    lambda fc, fn, vv, hc=h_ctr, sd=side: (np.linalg.norm(fc - hc, axis=1) <= 0.025) & (fc[:, 2] >= hc[2] - 0.012) & ((fn[:, 0] > -0.15) if sd == 'r' else (fn[:, 0] < 0.15)),
                    thickness_m=0.0012, offset_m=0.00012, sid=f'hip_articular_cart{sfx}', target_tris=1800,
                    fallback_center=h_ctr, fallback_radii=(0.020, 0.020, 0.016),
                )
                _add_solid(f'hip_articular_cart{sfx}', f'Hip articular cartilage{slbl}', 'cartilage', Vh_c, Fh_c, '1.2 mm hyaline cartilage cap on femoral head dome (clear of AIIS/IPE)')

        # Bilateral Scarpa's fascia in hip ROI (superficial membranous layer anterior to fascia lata / abdominal obliques, deep to skin)
        if skin_mesh is not None:
            for side in ('r', 'l'):
                sfx = '_l' if side == 'l' else ''
                sx = 1.0 if side == 'l' else -1.0
                slbl = ' (L)' if side == 'l' else ''
                zs = np.linspace(0.84, 1.11, 20)
                xs = np.linspace(sx * 0.012, sx * 0.140, 14)
                if side == 'r':
                    xs = xs[::-1]
                grid = np.zeros((len(zs), len(xs), 3), dtype=np.float64)
                skv = skin_mesh.vertices
                for zi, zv in enumerate(zs):
                    sl = skv[(np.abs(skv[:, 2] - zv) < 0.015) & (np.abs(skv[:, 0]) <= 0.16)]
                    if len(sl) < 6:
                        sl = skv
                    y_ref = float(np.quantile(sl[:, 1], 0.06)) + 0.0055
                    for xi, xv in enumerate(xs):
                        near = sl[np.abs(sl[:, 0] - xv) < 0.022]
                        yv = (float(np.quantile(near[:, 1], 0.05)) + 0.0055) if len(near) >= 3 else y_ref
                        yv = float(np.clip(yv, y_ref - 0.012, y_ref + 0.032))
                        grid[zi, xi] = [xv, yv, zv]
                grid[:, :, 1] = ndimage.gaussian_filter(grid[:, :, 1], sigma=1.4, mode='nearest')
                Vs, Fs = build_open_grid_sheet(grid, smooth_iters=2)
                blks = [solid_map[k] for k in (f'ext_oblique{sfx}', f'int_oblique{sfx}', f'rectus_abd{sfx}', f'sartorius{sfx}', f'rectus_fem{sfx}', f'fa{sfx}', f'fv{sfx}', f'fn{sfx}') if k in solid_map]
                Vs, Fs = drape_sheet_outside_solids(Vs, Fs, blks, clearance_m=0.00050, smooth_iters=2, max_push_m=0.012, prefer_dir=np.array([0.0, -1.0, 0.0]))
                _add_sheet(f'scarpas_fascia{sfx}', f"Scarpa's fascia{slbl}", Vs, Fs, "Membranous superficial abdominal/inguinal fascia deep to skin")

    if pod == 'spine_pain':
        tsac = solid_map.get('thecal_sac')
        if tsac is not None:
            tv = tsac.vertices
            z0, z1 = float(tv[:, 2].min()) + 0.02, float(tv[:, 2].max()) - 0.02
            sp_parts = []
            for zv in np.linspace(z0, z1, 6):
                sl = tv[np.abs(tv[:, 2] - zv) < 0.014]
                if len(sl) < 4:
                    continue
                sp = trimesh.creation.icosphere(subdivisions=2, radius=1.0)
                sp.vertices *= np.array([0.0062, 0.0024, 0.0095])
                sp.vertices += np.array([float(sl[:, 0].mean()), float(sl[:, 1].max()) + 0.0030, float(zv)])
                sp_parts.append(sp)
            if sp_parts:
                comb = trimesh.util.concatenate(sp_parts)
                blks = [(tsac, 0.00045)] + [(bone_map.get(k), 0.00040) for k in ('l1', 'l2', 'l3', 'l4', 'l5', 'sacrum')]
                Ve, Fe = _carve_solid_clear(comb.vertices, comb.faces, blks, 'lumbar_epidural_fat', 'fat', 1200)
                _add_solid('lumbar_epidural_fat', 'Lumbar epidural fat pad', 'fat', Ve, Fe, 'Posterior epidural adipose pad between thecal sac and ligamentum flavum')

        # Bilateral lumbar facet joint capsules (L1-L5 zygapophyseal joints, thin hollow/shell capsules)
        for side in ('r', 'l'):
            sfx = '_l' if side == 'l' else '_r'
            sx = 1.0 if side == 'l' else -1.0
            slbl = ' (L)' if side == 'l' else ' (R)'
            parts = []
            for lv_nm in ('l1', 'l2', 'l3', 'l4', 'l5'):
                bm = bone_map.get(lv_nm)
                if bm is None:
                    continue
                bv = bm.vertices
                post_lat = bv[(bv[:, 1] >= float(np.quantile(bv[:, 1], 0.50))) & ((bv[:, 0] > 0.010) if side == 'l' else (bv[:, 0] < -0.010)) & (np.abs(bv[:, 0]) < 0.032)]
                ctr = post_lat.mean(0) if len(post_lat) >= 6 else np.array([sx * 0.018, 0.048, float(bv[:, 2].mean())])
                sp_o = trimesh.creation.icosphere(subdivisions=2, radius=1.0)
                sp_o.vertices = sp_o.vertices * np.array([0.0065, 0.0060, 0.0072]) + ctr
                sp_i = trimesh.creation.icosphere(subdivisions=2, radius=1.0)
                sp_i.vertices = sp_i.vertices * np.array([0.0052, 0.0047, 0.0059]) + ctr
                sp_i.faces = sp_i.faces[:, ::-1].copy()
                parts.append(trimesh.util.concatenate([sp_o, sp_i]))
            if parts:
                mc = trimesh.util.concatenate(parts)
                _add_solid(f'l_facet_capsules{sfx}', f'Lumbar facet joint capsules (L1–L5){slbl}', 'capsule', mc.vertices, mc.faces, 'Thin-walled zygapophyseal joint capsule shells (L1–L5)', already_clean_hollow=True)

        # Bilateral T12 superior costotransverse ligament sheet (sctl_r / sctl_l) inside spine_pain ROI
        t12_m = bone_map.get('t12')
        if t12_m is not None:
            tv = t12_m.vertices
            for side in ('r', 'l'):
                sfx = '_l' if side == 'l' else '_r'
                sx = 1.0 if side == 'l' else -1.0
                slbl = ' (L)' if side == 'l' else ' (R)'
                tp = tv[((tv[:, 0] > 0.015) if side == 'l' else (tv[:, 0] < -0.015)) & (tv[:, 1] >= float(np.quantile(tv[:, 1], 0.45)))]
                c_tp = tp.mean(0) if len(tp) >= 4 else np.array([sx * 0.028, 0.048, float(tv[:, 2].mean())])
                zs = np.linspace(max(bounds_m['z_min'] + 0.02, c_tp[2] - 0.018), min(bounds_m['z_max'] - 0.004, c_tp[2] + 0.018), 10)
                xs = np.linspace(sx * 0.018, sx * 0.044, 10)
                if side == 'r':
                    xs = xs[::-1]
                grid = np.zeros((len(zs), len(xs), 3), dtype=np.float64)
                for zi, zv in enumerate(zs):
                    for xi, xv in enumerate(xs):
                        grid[zi, xi] = [xv, c_tp[1] + 0.0045 - 0.0020 * math.sin((xi / 9.0) * math.pi), zv]
                Vs, Fs = build_open_grid_sheet(grid, smooth_iters=1)
                blks = [t12_m] + [bone_map[k] for k in ('l1',) if k in bone_map]
                Vs, Fs = drape_sheet_outside_solids(Vs, Fs, blks, clearance_m=0.00040, smooth_iters=2, prefer_dir=np.array([0.0, 1.0, 0.0]))
                _add_sheet(f'sctl{sfx}', f'Superior costotransverse ligament sheet{slbl}', Vs, Fs, 'T12 costotransverse fibrous sheet (paravertebral acoustic landmark)')

    if pod == 'neck_bp':
        # Bilateral cervical facet joint capsules (C3-C7 articular pillars)
        for side in ('r', 'l'):
            sfx = '_l' if side == 'l' else '_r'
            sx = 1.0 if side == 'l' else -1.0
            slbl = ' (L)' if side == 'l' else ' (R)'
            parts = []
            for cv_nm in ('c3', 'c4', 'c5', 'c6', 'c7'):
                bm = bone_map.get(cv_nm)
                if bm is None:
                    continue
                bv = bm.vertices
                art = bv[(bv[:, 1] >= float(np.quantile(bv[:, 1], 0.45))) & ((bv[:, 0] > 0.012) if side == 'l' else (bv[:, 0] < -0.012)) & (np.abs(bv[:, 0]) < 0.030)]
                ctr = art.mean(0) if len(art) >= 6 else np.array([sx * 0.019, 0.025, float(bv[:, 2].mean())])
                sp_o = trimesh.creation.icosphere(subdivisions=2, radius=1.0)
                sp_o.vertices = sp_o.vertices * np.array([0.0050, 0.0048, 0.0054]) + ctr
                sp_i = trimesh.creation.icosphere(subdivisions=2, radius=1.0)
                sp_i.vertices = sp_i.vertices * np.array([0.0039, 0.0037, 0.0043]) + ctr
                sp_i.faces = sp_i.faces[:, ::-1].copy()
                parts.append(trimesh.util.concatenate([sp_o, sp_i]))
            if parts:
                mc = trimesh.util.concatenate(parts)
                _add_solid(f'c_facet_capsules{sfx}', f'Cervical facet joint capsules (C3–C7){slbl}', 'capsule', mc.vertices, mc.faces, 'Thin-walled zygapophyseal joint capsule shells (C3–C7)', already_clean_hollow=True)

    if pod == 'thorax_abd':
        for side in ('r', 'l'):
            sfx = '_l' if side == 'l' else ''
            sx = 1.0 if side == 'l' else -1.0
            slbl = ' (L)' if side == 'l' else ' (R)'
            # Linea semilunaris along lateral border of rectus abdominis
            ra = solid_map.get(f'rectus_abd{sfx}')
            if ra is not None:
                rv = ra.vertices
                z0, z1 = max(bounds_m['z_min'] + 0.015, float(rv[:, 2].min()) + 0.01), min(bounds_m['z_max'] - 0.02, float(rv[:, 2].max()) - 0.02)
                zs = np.linspace(z0, z1, 28)
                grid = np.zeros((len(zs), 9, 3), dtype=np.float64)
                for zi, zv in enumerate(zs):
                    sl = rv[np.abs(rv[:, 2] - zv) < 0.015]
                    if len(sl) < 4:
                        sl = rv
                    x_lat = float(sl[:, 0].max()) if side == 'l' else float(sl[:, 0].min())
                    y_ant = float(np.quantile(sl[:, 1], 0.12)) - 0.0008
                    y_post = float(np.quantile(sl[:, 1], 0.88)) + 0.0008
                    for ji, t in enumerate(np.linspace(0.0, 1.0, 9)):
                        grid[zi, ji] = [x_lat + sx * 0.0012 * math.sin(t * math.pi), y_ant * (1.0 - t) + y_post * t, zv]
                Vl, Fl = build_open_grid_sheet(grid, smooth_iters=1)
                blks = [solid_map[k] for k in (f'rectus_abd{sfx}', f'ext_obl{sfx}', f'int_obl{sfx}', f'trans_abd{sfx}') if k in solid_map]
                Vl, Fl = drape_sheet_outside_solids(Vl, Fl, blks, clearance_m=0.00038, smooth_iters=2, max_push_m=0.008)
                _add_sheet(f'linea_semilunaris{sfx}', f'Linea semilunaris{slbl}', Vl, Fl, 'Aponeurotic lateral border of rectus abdominis sheath')

            # Scarpa's fascia (lower anterior abdomen)
            if skin_mesh is not None:
                zs = np.linspace(bounds_m['z_min'] + 0.010, min(1.18, bounds_m['z_max'] - 0.05), 22)
                xs = np.linspace(sx * 0.012, sx * 0.145, 16)
                if side == 'r':
                    xs = xs[::-1]
                grid = np.zeros((len(zs), len(xs), 3), dtype=np.float64)
                skv = skin_mesh.vertices
                for zi, zv in enumerate(zs):
                    sl = skv[(np.abs(skv[:, 2] - zv) < 0.015) & (np.abs(skv[:, 0]) <= 0.16)]
                    if len(sl) < 6:
                        sl = skv
                    y_ref = float(np.quantile(sl[:, 1], 0.06)) + 0.0055
                    for xi, xv in enumerate(xs):
                        near = sl[np.abs(sl[:, 0] - xv) < 0.022]
                        yv = (float(np.quantile(near[:, 1], 0.05)) + 0.0055) if len(near) >= 3 else y_ref
                        yv = float(np.clip(yv, y_ref - 0.012, y_ref + 0.032))
                        grid[zi, xi] = [xv, yv, zv]
                grid[:, :, 1] = ndimage.gaussian_filter(grid[:, :, 1], sigma=1.4, mode='nearest')
                Vs, Fs = build_open_grid_sheet(grid, smooth_iters=2)
                blks = [solid_map[k] for k in (f'rectus_abd{sfx}', f'ext_obl{sfx}', f'int_obl{sfx}', f'trans_abd{sfx}') if k in solid_map]
                Vs, Fs = drape_sheet_outside_solids(Vs, Fs, blks, clearance_m=0.00050, smooth_iters=2, max_push_m=0.012, prefer_dir=np.array([0.0, -1.0, 0.0]))
                _add_sheet(f'scarpas_fascia{sfx}', f"Scarpa's fascia{slbl}", Vs, Fs, 'Membranous superficial abdominal fascia deep to skin')

    if pod == 'head_face':
        for side in ('r', 'l'):
            sfx = '_l' if side == 'l' else ''
            r_sfx = '_l' if side == 'l' else '_r'
            slbl = ' (L)' if side == 'l' else ' (R)'
            sc_m = solid_map.get(f'sclera{r_sfx}') or solid_map.get(f'eyeball{r_sfx}')
            if sc_m is not None:
                sv = sc_m.vertices
                ctr = sv.mean(0)
                rad = float(np.linalg.norm(sv - ctr, axis=1).max()) + 0.00055
                # Open spherical cup covering posterior-equatorial globe (anterior cornea stays completely unobstructed!)
                n_phi, n_th = 12, 24
                phis = np.linspace(0.38 * math.pi, 0.90 * math.pi, n_phi)  # from slightly behind anterior pole to posterior
                ths = np.linspace(0.0, 2.0 * math.pi, n_th, endpoint=False)
                V_t = []
                for ph in phis:
                    for th in ths:
                        # Local -Y = anterior gaze direction
                        x = math.sin(ph) * math.cos(th)
                        y = -math.cos(ph)
                        z = math.sin(ph) * math.sin(th)
                        V_t.append(ctr + rad * np.array([x, y, z]))
                F_t = []
                for i in range(n_phi - 1):
                    for j in range(n_th):
                        j2 = (j + 1) % n_th
                        a, b = i * n_th + j, i * n_th + j2
                        c, d = (i + 1) * n_th + j, (i + 1) * n_th + j2
                        F_t.append([a, c, b])
                        F_t.append([b, c, d])
                Vt = np.asarray(V_t, dtype=np.float64)
                Ft = np.asarray(F_t, dtype=np.int64)
                blks = [solid_map[k] for k in (f'sclera{r_sfx}', f'eyeball{r_sfx}', f'optic_nerve{r_sfx}') if k in solid_map]
                Vt, Ft = drape_sheet_outside_solids(Vt, Ft, blks, clearance_m=0.00035, smooth_iters=1, max_push_m=0.004)
                _add_sheet(f'tenons_capsule{sfx}', f"Tenon's capsule (bulbar sheath){slbl}", Vt, Ft, "Open bulbar sheath draping posterior-equatorial sclera")

    return added_solids, added_sheets


def make_migrated_pod_landmarks(pod: str, v553_man: dict[str, Any]) -> dict[str, list[float]]:
    """Preserve exact v5.5.3 landmark anchor dictionary for migrated pods."""
    return dict(v553_man.get('landmarks', {}))


def emit_migrated_pod(
    pod: str,
    bake_attrs_fn,
    write_outputs_fn,
    fl_totals: dict[str, int],
    hausdorff_records: list[dict[str, Any]],
) -> dict[str, Any]:
    """Emit a migrated whole-body pod from <pod>_lossless.npz + v5.5.3 fallback snapshot."""
    from lossless_geometry import compute_fl_vertex_weights, crop_watertight_or_whole, load_mesh_preserve_fl

    bounds_m = pod_bounds_m(pod)
    lossless_meta = json.loads((CACHE_DIR / f'{pod}_lossless.json').read_text())
    lossless_npz = np.load(str(CACHE_DIR / f'{pod}_lossless.npz'))
    lossless_by_id = {s['id']: s for s in lossless_meta['structures']}
    att_all = {k[5:]: lossless_npz[k] for k in lossless_npz.files if k.startswith('att::')}
    cat_mod = schema.CATALOG_BY_POD[pod]
    attach_pref = dict(getattr(cat_mod, 'ATTACH_PREFIX', {}))

    v553_man, v553_meshes = load_v553_snapshot(pod)
    v553_by_id = {s['id']: s for s in v553_man['structures']}
    exact_keep = V553_EXACT_PRESERVE_IDS.get(pod, set())

    # Union of all v5.5.3 shipped IDs (0 drops!) + new EXTRA_Z_ENTRIES for this pod
    ordered_ids: list[str] = [s['id'] for s in v553_man['structures']]
    seen_ord = set(ordered_ids)
    for _, esid, _, _ in schema.EXTRA_Z_ENTRIES.get(pod, []):
        if esid not in seen_ord and f'{esid}__V' in lossless_npz.files:
            ordered_ids.append(esid)
            seen_ord.add(esid)

    solid_map: dict[str, trimesh.Trimesh] = {}
    bone_map: dict[str, trimesh.Trimesh] = {}
    skin_mesh_bl: trimesh.Trimesh | None = None
    deferred_sheets: list[tuple[dict[str, Any], str, np.ndarray, np.ndarray]] = []
    collected: list[Any] = []
    emitted_ids: set[str] = set()
    bone_p95_worst = 0.0
    bone_p95_worst_id = ''
    sheet_p95_worst = 0.0
    sheet_p95_worst_id = ''

    for sid in ordered_ids:
        v5_meta = v553_by_id.get(sid, {})
        l_meta = lossless_by_id.get(sid, {})
        cat = v5_meta.get('category') or l_meta.get('category') or 'muscle'
        name = v5_meta.get('name') or l_meta.get('name') or sid
        note = v5_meta.get('note') or ''
        lic = l_meta.get('license') or v5_meta.get('license') or 'CC BY-SA 4.0'

        # Keep loose_areolar_scalp as hypoechoic MODEL.FAT solid cleavage layer
        if sid == 'loose_areolar_scalp':
            cat = 'fat'

        prim_meta = schema.get_primitive_metadata(sid, cat, pod=pod)
        prim_type = prim_meta['primitiveType']

        # Defer ALL fascia ACOUSTIC_SHEETs until solids & bones are built so draping is conformal
        if prim_type == 'acoustic_sheet':
            if f'{sid}__V' in lossless_npz.files and sid not in exact_keep:
                if pod == 'hip' and sid == 'fascia_iliaca_l' and 'fascia_iliaca__V' in lossless_npz.files:
                    # Upstream Z-Anatomy Startup.blend Iliopsoas fascia.l is flipped 180 deg around Y (57.11 mm posterior/superior error vs 0.56 mm unflipped).
                    V_raw, F_raw, FL_raw, fl_st = load_mesh_preserve_fl(
                        lossless_npz['fascia_iliaca__V'], lossless_npz['fascia_iliaca__F'], lossless_npz['fascia_iliaca__FL'],
                    )
                    V_raw = V_raw.copy()
                    V_raw[:, 0] *= -1.0
                    F_raw = F_raw[:, ::-1].copy()
                else:
                    V_raw, F_raw, FL_raw, fl_st = load_mesh_preserve_fl(
                        lossless_npz[f'{sid}__V'], lossless_npz[f'{sid}__F'], lossless_npz[f'{sid}__FL'],
                    )
                fl_totals['before_nz'] += fl_st['fl_before_nz']
                fl_totals['preserved_nz'] += fl_st['fl_after_nz']
                deferred_sheets.append(({'id': sid, 'masterId': sid, 'name': name, 'category': cat, 'note': note, 'license': lic, **prim_meta}, sid, V_raw, F_raw))
            elif sid in v553_meshes:
                vm = v553_meshes[sid]
                deferred_sheets.append(({'id': sid, 'masterId': sid, 'name': name, 'category': cat, 'note': note, 'license': 'original_authored', **prim_meta}, sid, np.asarray(vm.vertices, np.float64), np.asarray(vm.faces, np.int64)))
            continue

        # 1. Exact v5.5.3 preservation (skin, 12 clean-room VH renal meshes, pleura, thecal_sac, head_face thyroid+straps)
        if sid in exact_keep and sid in v553_meshes:
            vm = v553_meshes[sid]
            V2 = np.asarray(vm.vertices, dtype=np.float64)
            F2 = np.asarray(vm.faces, dtype=np.int64)
            if sid == 'skin':
                skin_mesh_bl = trimesh.Trimesh(V2, F2, process=False, validate=False)
                attrs2 = bake_attrs_fn(pod, sid, 'skin', 'volumetric_solid', V2, F2, None, None, None, att_all, attach_pref)
                s_out = {'id': sid, 'masterId': sid, 'name': name, 'category': 'skin', 'note': note, 'license': lic, 'primitiveType': 'volumetric_solid', 'vesselKind': 'none'}
                collected.append((s_out, sid, 'skin', to_three(V2, pod), F2, attrs2))
                emitted_ids.add(sid)
                continue
            # Ensure strict watertight positive volume
            if not is_strictly_welded_manifold_watertight(vm):
                V2, F2 = repair_to_watertight_solid(V2, F2, sid, cat, max(len(F2), 1600), allow_remesh=True)
            else:
                if vm.volume < 0:
                    F2 = F2[:, ::-1].copy()
            s_out = {'id': sid, 'masterId': sid, 'name': name, 'category': cat, 'note': note, 'license': lic, **prim_meta}
            if cat in ('bone', 'cartilage'):
                bone_map[sid] = trimesh.Trimesh(V2, F2, process=False, validate=False)
            else:
                solid_map[sid] = trimesh.Trimesh(V2, F2, process=False, validate=False)
            attrs2 = bake_attrs_fn(pod, sid, cat, prim_type, V2, F2, None, None, None, att_all, attach_pref)
            collected.append((s_out, sid, cat, to_three(V2, pod), F2, attrs2))
            emitted_ids.add(sid)
            continue

        # 2. Load raw geometry losslessly from <pod>_lossless.npz (0% FL drop!), else fallback to v5.5.3 raw GLB
        V_raw = F_raw = V_src_fl = t_w = c_w = None
        from_lossless = f'{sid}__V' in lossless_npz.files
        if from_lossless:
            V_raw, F_raw, FL_raw, fl_st = load_mesh_preserve_fl(
                lossless_npz[f'{sid}__V'], lossless_npz[f'{sid}__F'], lossless_npz[f'{sid}__FL'],
            )
            fl_totals['before_nz'] += fl_st['fl_before_nz']
            fl_totals['preserved_nz'] += fl_st['fl_after_nz']
            V_src_fl = V_raw
            t_w = compute_fl_vertex_weights(V_raw, F_raw, FL_raw, 1, iters=5)
            c_w = compute_fl_vertex_weights(V_raw, F_raw, FL_raw, 2, iters=3)
        elif sid in v553_meshes:
            vm = v553_meshes[sid]
            V_raw = np.asarray(vm.vertices, dtype=np.float64)
            F_raw = np.asarray(vm.faces, dtype=np.int64)
        else:
            continue

        # 3. High-fidelity bone / cartilage / disc optimization
        if cat in ('bone', 'cartilage', 'labrum'):
            bb = schema.bone_cartilage_budget(sid, 'cartilage' if cat == 'labrum' else cat)
            # Crop only if structure extends beyond pod ROI bounds (e.g., hip:femur, lower_limb:femur, hip:l4/l5)
            ext_out = (
                V_raw[:, 2].min() < bounds_m['z_min'] - 0.002 or V_raw[:, 2].max() > bounds_m['z_max'] + 0.002
                or V_raw[:, 0].min() < bounds_m['x_min'] - 0.002 or V_raw[:, 0].max() > bounds_m['x_max'] + 0.002
                or V_raw[:, 1].min() < bounds_m['y_min'] - 0.002 or V_raw[:, 1].max() > bounds_m['y_max'] + 0.002
            )
            V_in, F_in = V_raw, F_raw
            if ext_out:
                Vc, Fc = crop_watertight_or_whole(V_raw, F_raw, bounds_m, sid, cat, keep_whole=False, target_tris=max(len(F_raw), bb['max_tris']))
                if Vc is not None and len(Fc) >= 12:
                    V_in, F_in = Vc, Fc
                elif sid in v553_meshes:
                    vm = v553_meshes[sid]
                    V_in, F_in = np.asarray(vm.vertices, np.float64), np.asarray(vm.faces, np.int64)
            # Use optimize_high_fidelity_bone_or_cartilage for crisp curved cortical surfaces
            try:
                V2, F2, hd_rec = optimize_high_fidelity_bone_or_cartilage(
                    V_in, F_in, sid, cat=('bone' if cat == 'bone' else 'cartilage'),
                    target_tris=bb['target_tris'], max_tris=bb['max_tris'],
                    hausdorff_limit_mm=0.35, max_verts=58000,
                )
                if schema.strip_side_suffix(sid) in schema.LANDMARK_BONE_TARGETS or hd_rec.get('subdivided'):
                    hausdorff_records.append({'pod': pod, **hd_rec})
                if cat == 'bone' and hd_rec['p95EdgeMm'] > bone_p95_worst:
                    bone_p95_worst = float(hd_rec['p95EdgeMm'])
                    bone_p95_worst_id = sid
            except Exception as exc:
                print(f'  [whole_body_upgrade] WARN bone opt fallback {pod}:{sid}: {exc}', flush=True)
                V2, F2 = repair_to_watertight_solid(V_in, F_in, sid, cat, bb['target_tris'], allow_remesh=True)
                V2, F2 = simplify_solid_budget(V2, F2, bb['target_tris'], sid, cat)
            if not keep_multi_for(sid, cat):
                m_1 = trimesh.Trimesh(V2, F2, process=False, validate=False)
                cs_1 = m_1.split(only_watertight=False)
                if len(cs_1) > 1:
                    m_1 = max(cs_1, key=lambda c: abs(c.volume))
                    V2, F2 = np.asarray(m_1.vertices, np.float64), np.asarray(m_1.faces, np.int64)
            bone_map[sid] = trimesh.Trimesh(V2, F2, process=False, validate=False)
        else:
            # 4. Soft tissue (lossless, zero Marching-Cubes dilation bloat!)
            bud = soft_tissue_budget(sid, cat)
            if from_lossless and sid in v553_meshes and (
                len(F_raw) > 28000
                or (len(F_raw) > 14000 and cat in ('blood', 'artery', 'vein', 'nerve', 'fluid_viscus', 'airway', 'fat', 'node', 'bowel', 'heart', 'lung', 'gland', 'ligament'))
            ):
                # Ultra-dense vessel/blood/duct/nerve/airway/bowel plexuses (p95 ~0.2-3.8 mm): reuse verified watertight v5.5.3 mesh cleanly
                vm = v553_meshes[sid]
                Vc, Fc = np.asarray(vm.vertices, dtype=np.float64), np.asarray(vm.faces, dtype=np.int64)
            elif from_lossless:
                bounds_crop = {**bounds_m, 'z_max': max(bounds_m['z_max'], 0.860)} if (pod == 'lower_limb' and sid in ('femoral_n', 'saphenous_n')) else bounds_m
                Vc, Fc = crop_watertight_or_whole(V_raw, F_raw, bounds_crop, sid, cat, keep_whole=False, target_tris=max(bud, 1800))
                if Vc is None or len(Fc) < 4:
                    if sid in v553_meshes:
                        vm = v553_meshes[sid]
                        Vc, Fc = repair_to_watertight_solid(np.asarray(vm.vertices, np.float64), np.asarray(vm.faces, np.int64), sid, cat, bud, allow_remesh=True)
                    else:
                        continue
            else:
                Vc, Fc = repair_to_watertight_solid(V_raw, F_raw, sid, cat, bud, allow_remesh=True)
            # Keep v5.5.3 authored multi-component structures intact if crop dropped them
            if sid in v553_meshes and not keep_multi_for(sid, cat):
                pass
            V2, F2 = refine_soft_solid_high_res(Vc, Fc, sid, cat, target_tris=bud)
            # Guard positive watertight volume
            m_chk = trimesh.Trimesh(V2, F2, process=False, validate=False)
            if not is_strictly_welded_manifold_watertight(m_chk):
                V2, F2 = repair_to_watertight_solid(V2, F2, sid, cat, bud, allow_remesh=True)
                m_chk = trimesh.Trimesh(V2, F2, process=False, validate=False)
            if m_chk.is_watertight and m_chk.volume < 0:
                F2 = F2[:, ::-1].copy()
                m_chk = trimesh.Trimesh(V2, F2, process=False, validate=False)
            if not keep_multi_for(sid, cat):
                cs_1 = m_chk.split(only_watertight=False)
                if len(cs_1) > 1:
                    m_chk = max(cs_1, key=lambda c: abs(c.volume))
                    V2, F2 = np.asarray(m_chk.vertices, np.float64), np.asarray(m_chk.faces, np.int64)
            solid_map[sid] = trimesh.Trimesh(V2, F2, process=False, validate=False)

        s_out = {'id': sid, 'masterId': sid, 'name': name, 'category': cat, 'note': note, 'license': lic, **prim_meta}
        attrs2 = bake_attrs_fn(pod, sid, cat, prim_type, V2, F2, V_src_fl, t_w, c_w, att_all, attach_pref)
        collected.append((s_out, sid, cat, to_three(V2, pod), F2, attrs2))
        emitted_ids.add(sid)

    # 4b. Re-root v5.5.3-authored hip femoral articular branches smoothly onto lossless hip:fn(_l) (zero distal capsule drift)
    if pod == 'hip':
        from scipy.spatial import cKDTree as _cKDTree
        for fn_id, art_id in (('fn', 'fn_art_1'), ('fn', 'fn_art_2'), ('fn_l', 'fn_art_1_l'), ('fn_l', 'fn_art_2_l')):
            fn_m = solid_map.get(fn_id)
            art_m = solid_map.get(art_id)
            if fn_m is None or art_m is None:
                continue
            va = np.asarray(fn_m.vertices, dtype=np.float64)
            vb = np.asarray(art_m.vertices, dtype=np.float64).copy()
            ds, idx = _cKDTree(va).query(vb)
            bi = int(np.argmin(ds))
            gap_m = float(ds[bi])
            if gap_m <= 0.0006:
                continue
            b_pt = vb[bi]
            a_pt = va[idx[bi]]
            dir_u = a_pt - b_pt
            dn = float(np.linalg.norm(dir_u))
            target_shift = dir_u + (dir_u / max(dn, 1e-9)) * 0.00020  # seat 0.2 mm inside parent nerve
            d_from_b = np.linalg.norm(vb - b_pt[None, :], axis=1)
            d_max = max(float(d_from_b.max()), 1e-6)
            w = np.clip(1.0 - d_from_b / d_max, 0.0, 1.0) ** 1.5
            vb = vb + w[:, None] * target_shift[None, :]
            fb = np.asarray(art_m.faces, dtype=np.int64)
            solid_map[art_id] = trimesh.Trimesh(vb, fb, process=False, validate=False)
            for ci, item in enumerate(collected):
                if item[1] == art_id:
                    s_old, _, cat_old, _, _, _ = item
                    attrs_new = bake_attrs_fn(pod, art_id, cat_old, s_old['primitiveType'], vb, fb, None, None, None, att_all, attach_pref)
                    collected[ci] = (s_old, art_id, cat_old, to_three(vb, pod), fb, attrs_new)
                    break

    # 5. Convert ALL deferred fascia entries into crisp open 2-manifold ACOUSTIC_SHEETs
    for s_out, sid, Vf, Ff in deferred_sheets:
        Vs, Fs = convert_fascia_to_open_sheet(Vf, Ff, sid, pod, bounds_m, {**solid_map, **bone_map})
        # Z-Anatomy Costotransverse ligament ends above T12 (z=1.1776m); append the matching T12 SCTL sheet in thorax_abd so sctl spans T1-T12 with 0.0 mm seam gap to spine_pain
        if pod == 'thorax_abd' and sid in ('sctl_r', 'sctl_l') and 't12' in bone_map:
            t12_m = bone_map['t12']
            tv = t12_m.vertices
            side_c = 'l' if sid == 'sctl_l' else 'r'
            sx = 1.0 if side_c == 'l' else -1.0
            tp = tv[((tv[:, 0] > 0.015) if side_c == 'l' else (tv[:, 0] < -0.015)) & (tv[:, 1] >= float(np.quantile(tv[:, 1], 0.45)))]
            c_tp = tp.mean(0) if len(tp) >= 4 else np.array([sx * 0.028, 0.048, float(tv[:, 2].mean())])
            zs = np.linspace(max(0.820, c_tp[2] - 0.018), min(1.156, c_tp[2] + 0.018), 10)
            xs = np.linspace(sx * 0.018, sx * 0.044, 10)
            if side_c == 'r':
                xs = xs[::-1]
            grid = np.zeros((len(zs), len(xs), 3), dtype=np.float64)
            for zi, zv in enumerate(zs):
                for xi, xv in enumerate(xs):
                    grid[zi, xi] = [xv, c_tp[1] + 0.0045 - 0.0020 * math.sin((xi / 9.0) * math.pi), zv]
            Vt, Ft = build_open_grid_sheet(grid, smooth_iters=1)
            blks_t = [t12_m] + [bone_map[k] for k in ('l1',) if k in bone_map]
            Vt, Ft = drape_sheet_outside_solids(Vt, Ft, blks_t, clearance_m=0.00040, smooth_iters=2, prefer_dir=np.array([0.0, 1.0, 0.0]))
            mc_sctl = trimesh.util.concatenate([
                trimesh.Trimesh(Vs, Fs, process=False, validate=False),
                trimesh.Trimesh(Vt, Ft, process=False, validate=False),
            ])
            Vs, Fs = np.asarray(mc_sctl.vertices, dtype=np.float64), np.asarray(mc_sctl.faces, dtype=np.int64)
        _, p95_s, _ = edge_length_percentiles_mm(Vs, Fs)
        if p95_s > sheet_p95_worst:
            sheet_p95_worst = float(p95_s)
            sheet_p95_worst_id = sid
        attrs2 = bake_attrs_fn(pod, sid, 'fascia', 'acoustic_sheet', Vs, Fs, None, None, None, att_all, attach_pref)
        collected.append((s_out, sid, 'fascia', to_three(Vs, pod), Fs, attrs2))
        emitted_ids.add(sid)

    # 6. Build Phase 3 missing structures (clean-room VH pyramids, fat pads, cartilage caps, new sheets)
    added_solids, added_sheets = build_phase3_additions_for_pod(pod, solid_map, bone_map, skin_mesh_bl, bounds_m)
    added_ids: list[str] = []
    for s_out, sid, cat, Va, Fa in added_solids:
        if sid in emitted_ids:
            continue
        attrs2 = bake_attrs_fn(pod, sid, cat, s_out['primitiveType'], Va, Fa, None, None, None, att_all, attach_pref)
        collected.append((s_out, sid, cat, to_three(Va, pod), Fa, attrs2))
        emitted_ids.add(sid)
        added_ids.append(sid)
    for s_out, sid, cat, Vs, Fs in added_sheets:
        if sid in emitted_ids:
            continue
        _, p95_s, _ = edge_length_percentiles_mm(Vs, Fs)
        if p95_s > sheet_p95_worst:
            sheet_p95_worst = float(p95_s)
            sheet_p95_worst_id = sid
        attrs2 = bake_attrs_fn(pod, sid, cat, 'acoustic_sheet', Vs, Fs, None, None, None, att_all, attach_pref)
        collected.append((s_out, sid, cat, to_three(Vs, pod), Fs, attrs2))
        emitted_ids.add(sid)
        added_ids.append(sid)

    # Non-regression assertion: ZERO dropped structures from v5.5.3 manifest!
    dropped = sorted(set(v553_by_id.keys()) - emitted_ids)
    assert not dropped, f'{pod} dropped v5.5.3 structures: {dropped}'

    pins_three = make_migrated_pod_landmarks(pod, v553_man)
    def _keep_v553_pins(by_id, pins, cent):
        return pins_three

    # Pass empty pins_raw (already in Three.js space) and return exact v5.5.3 landmarks
    summary = write_outputs_fn(pod, collected, {}, {}, landmark_rules_fn=_keep_v553_pins)
    summary['worstBoneP95Mm'] = round(bone_p95_worst, 3)
    summary['worstBoneP95Id'] = bone_p95_worst_id
    summary['worstSheetP95Mm'] = round(sheet_p95_worst, 3)
    summary['worstSheetP95Id'] = sheet_p95_worst_id
    summary['addedPhase3Ids'] = added_ids
    summary['v553Dropped'] = dropped
    print(
        f'[whole_body_upgrade] {pod}: worstBoneP95={bone_p95_worst:.2f}mm ({bone_p95_worst_id}) '
        f'worstSheetP95={sheet_p95_worst:.2f}mm ({sheet_p95_worst_id}) addedPhase3={added_ids}',
        flush=True,
    )
    return summary


def emit_upgraded_pilot_pod(
    pod: str,
    bake_attrs_fn,
    write_outputs_fn,
    fl_totals: dict[str, int],
    hausdorff_records: list[dict[str, Any]],
) -> dict[str, Any]:
    """Upgrade neck_bp or upper_limb from v5.5.3 lossless pilot snapshot + <pod>_lossless.npz.

    Preserves 100% of Phase 2 clinical fidelity (thyroid 0% overlap, 3-belly longus_colli,
    pretracheal_fascia, stellate_ganglion, symp_trunk, cross-seam analytic tubes & curves,
    exact landmarks) while upgrading ALL bones/cartilages and <700-tri/coarse sheets + muscles
    and adding c_facet_capsules_r/_l in neck_bp.
    """
    from lossless_geometry import compute_fl_vertex_weights, crop_watertight_or_whole, load_mesh_preserve_fl, constrain_sheet_inside_solid

    bounds_m = pod_bounds_m(pod)
    lossless_meta = json.loads((CACHE_DIR / f'{pod}_lossless.json').read_text())
    lossless_npz = np.load(str(CACHE_DIR / f'{pod}_lossless.npz'))
    lossless_by_id = {s['id']: s for s in lossless_meta['structures']}
    att_all = {k[5:]: lossless_npz[k] for k in lossless_npz.files if k.startswith('att::')}
    cat_mod = schema.CATALOG_BY_POD[pod]
    attach_pref = dict(getattr(cat_mod, 'ATTACH_PREFIX', {}))

    v553_man, v553_meshes = load_v553_snapshot(pod)
    v553_by_id = {s['id']: s for s in v553_man['structures']}
    # Preserve existing elliptical curves store verbatim!
    curves_path = CACHE_DIR / f'{pod}_elliptical_curves.json'
    curves_store = json.loads(curves_path.read_text()).get('curves', {}) if curves_path.exists() else {}

    # Exact-preserve sensitive clinical carves & authored vessels/organs
    neck_keep = {
        'skin', 'thyroid_gland', 'thyroid_cart', 'cricoid_cart',
        'sternohyoid', 'sternohyoid_l', 'sternothyroid', 'sternothyroid_l',
        'thyrohyoid', 'thyrohyoid_l', 'omohyoid', 'omohyoid_l',
        'cricothyroid_m', 'cricothyroid_m_l', 'scm', 'scm_l',
        'longus_colli', 'longus_colli_l', 'longus_cap', 'longus_cap_l',
        'trachea', 'trachea_lumen', 'esophagus', 'esophagus_lumen',
        'parietal_pleura', 'parietal_pleura_l', 'stellate_ganglion', 'stellate_ganglion_l',
        'cca', 'cca_l', 'ica', 'ica_l', 'eca', 'eca_l', 'ijv', 'ijv_l',
        'glenohumeral_cart', 'glenohumeral_cart_l',
        'lung_sup', 'lung_mid', 'lung_sup_l', 'lung_inf_l',
        'interscalene_fat_pad', 'interscalene_fat_pad_l', 'axillary_fat_pad', 'axillary_fat_pad_l',
    }
    ul_keep = {'skin', 'elbow_articular_cart', 'elbow_articular_cart_l', 'radiocarpal_cart', 'radiocarpal_cart_l'}
    exact_keep = neck_keep if pod == 'neck_bp' else ul_keep

    bone_map: dict[str, trimesh.Trimesh] = {}
    solid_map: dict[str, trimesh.Trimesh] = {}
    collected: list[Any] = []
    emitted_ids: set[str] = set()
    deferred_sheets: list[tuple[dict[str, Any], str, np.ndarray, np.ndarray]] = []
    bone_p95_worst = 0.0
    bone_p95_worst_id = ''
    sheet_p95_worst = 0.0
    sheet_p95_worst_id = ''

    for s_v5 in v553_man['structures']:
        sid = s_v5['id']
        cat = s_v5['category']
        name = s_v5.get('name', sid)
        note = s_v5.get('note', '')
        l_meta = lossless_by_id.get(sid, {})
        lic = l_meta.get('license') or 'CC BY-SA 4.0'
        prim_type = s_v5.get('primitiveType', schema.get_primitive_metadata(sid, cat, pod=pod)['primitiveType'])
        s_out = {**s_v5, 'masterId': s_v5.get('masterId', sid), 'license': lic}

        if sid not in v553_meshes:
            continue
        vm = v553_meshes[sid]
        V_v5 = np.asarray(vm.vertices, dtype=np.float64)
        F_v5 = np.asarray(vm.faces, dtype=np.int64)

        if prim_type == 'acoustic_sheet':
            deferred_sheets.append((s_out, sid, V_v5, F_v5))
            continue

        # Preserve exact v5.5.3 geometry for skin, analytic_tubes, layered_organs, thyroid carve & straps
        if sid in exact_keep or prim_type in ('analytic_tube', 'layered_organ'):
            if sid != 'skin':
                if not is_strictly_welded_manifold_watertight(vm):
                    V_v5, F_v5 = repair_to_watertight_solid(V_v5, F_v5, sid, cat, max(len(F_v5), 1400), allow_remesh=True)
                elif vm.volume < 0:
                    F_v5 = F_v5[:, ::-1].copy()
                if cat in ('bone', 'cartilage'):
                    bone_map[sid] = trimesh.Trimesh(V_v5, F_v5, process=False, validate=False)
                else:
                    solid_map[sid] = trimesh.Trimesh(V_v5, F_v5, process=False, validate=False)
            attrs2 = bake_attrs_fn(pod, sid, cat, prim_type, V_v5, F_v5, None, None, None, att_all, attach_pref)
            collected.append((s_out, sid, cat, to_three(V_v5, pod), F_v5, attrs2))
            emitted_ids.add(sid)
            continue

        # Track FL preservation when present in lossless npz
        V_src_fl = t_w = c_w = None
        if f'{sid}__V' in lossless_npz.files:
            V_raw, F_raw, FL_raw, fl_st = load_mesh_preserve_fl(
                lossless_npz[f'{sid}__V'], lossless_npz[f'{sid}__F'], lossless_npz[f'{sid}__FL'],
            )
            fl_totals['before_nz'] += fl_st['fl_before_nz']
            fl_totals['preserved_nz'] += fl_st['fl_after_nz']
            V_src_fl = V_raw
            t_w = compute_fl_vertex_weights(V_raw, F_raw, FL_raw, 1, iters=5)
            c_w = compute_fl_vertex_weights(V_raw, F_raw, FL_raw, 2, iters=3)
        else:
            V_raw, F_raw = V_v5, F_v5

        if cat in ('bone', 'cartilage', 'labrum'):
            bb = schema.bone_cartilage_budget(sid, 'cartilage' if cat == 'labrum' else cat)
            if f'{sid}__SRC_V' in lossless_npz.files:
                V_in = np.asarray(lossless_npz[f'{sid}__SRC_V'], dtype=np.float64)
                F_in = np.asarray(lossless_npz[f'{sid}__SRC_F'], dtype=np.int64)
            else:
                V_in, F_in = V_raw, F_raw
            try:
                V2, F2, hd_rec = optimize_high_fidelity_bone_or_cartilage(
                    V_in, F_in, sid, cat=('bone' if cat == 'bone' else 'cartilage'),
                    target_tris=bb['target_tris'], max_tris=bb['max_tris'],
                    hausdorff_limit_mm=0.35, max_verts=58000,
                )
                if schema.strip_side_suffix(sid) in schema.LANDMARK_BONE_TARGETS or hd_rec.get('subdivided'):
                    hausdorff_records.append({'pod': pod, **hd_rec})
                if cat == 'bone' and hd_rec['p95EdgeMm'] > bone_p95_worst:
                    bone_p95_worst = float(hd_rec['p95EdgeMm'])
                    bone_p95_worst_id = sid
            except Exception as exc:
                print(f'  [whole_body_upgrade] WARN pilot bone opt fallback {pod}:{sid}: {exc}', flush=True)
                V2, F2 = V_v5, F_v5
            bone_map[sid] = trimesh.Trimesh(V2, F2, process=False, validate=False)
        else:
            # Refine coarse soft tissue (preserve v5.5.3 watertight solids; subdivide only if p95 > 12 mm or < 300 tris)
            bud = soft_tissue_budget(sid, cat)
            V2, F2 = refine_soft_solid_high_res(V_v5, F_v5, sid, cat, target_tris=max(bud, len(F_v5)))
            m_chk = trimesh.Trimesh(V2, F2, process=False, validate=False)
            if not is_strictly_welded_manifold_watertight(m_chk):
                V2, F2 = V_v5, F_v5
                m_chk = trimesh.Trimesh(V2, F2, process=False, validate=False)
            if m_chk.is_watertight and m_chk.volume < 0:
                F2 = F2[:, ::-1].copy()
            solid_map[sid] = trimesh.Trimesh(V2, F2, process=False, validate=False)

        attrs2 = bake_attrs_fn(pod, sid, cat, prim_type, V2, F2, V_src_fl, t_w, c_w, att_all, attach_pref)
        collected.append((s_out, sid, cat, to_three(V2, pod), F2, attrs2))
        emitted_ids.add(sid)

    # Refine ALL low-tri (<700) or coarse (p95 > 8.5 mm) ACOUSTIC_SHEETs while preserving exact draping
    for s_out, sid, Vs, Fs in deferred_sheets:
        base = schema.strip_side_suffix(sid)
        sfx_s = '_l' if sid.endswith('_l') else ''
        Vr, Fr = refine_open_sheet_resolution(Vs, Fs, sid, min_tris=700, target_tris=sheet_target_budget(sid), max_tris=4200, p95_limit_mm=8.5)
        if base in ('supraspinatus_aponeurosis', 'infraspinatus_aponeurosis', 'subscapularis_aponeurosis'):
            hm = solid_map.get(base.replace('_aponeurosis', '') + sfx_s)
            if hm is not None and hm.is_watertight:
                Vr, Fr = constrain_sheet_inside_solid(Vr, Fr, hm, inset_m=0.0004)
        elif base == 'biceps_central_aponeurosis':
            hm = solid_map.get(f'biceps_lh{sfx_s}')
            if hm is not None and hm.is_watertight:
                Vr, Fr = constrain_sheet_inside_solid(Vr, Fr, hm, inset_m=0.0004)
        _, p95_s, _ = edge_length_percentiles_mm(Vr, Fr)
        if p95_s > sheet_p95_worst:
            sheet_p95_worst = float(p95_s)
            sheet_p95_worst_id = sid
        attrs2 = bake_attrs_fn(pod, sid, 'fascia', 'acoustic_sheet', Vr, Fr, None, None, None, att_all, attach_pref)
        collected.append((s_out, sid, 'fascia', to_three(Vr, pod), Fr, attrs2))
        emitted_ids.add(sid)

    # Add cervical facet joint capsules in neck_bp
    added_ids: list[str] = []
    if pod == 'neck_bp':
        add_solids, _ = build_phase3_additions_for_pod('neck_bp', solid_map, bone_map, None, bounds_m)
        for s_out, sid, cat, Va, Fa in add_solids:
            if sid in emitted_ids:
                continue
            attrs2 = bake_attrs_fn(pod, sid, cat, s_out['primitiveType'], Va, Fa, None, None, None, att_all, attach_pref)
            collected.append((s_out, sid, cat, to_three(Va, pod), Fa, attrs2))
            emitted_ids.add(sid)
            added_ids.append(sid)

    dropped = sorted(set(v553_by_id.keys()) - emitted_ids)
    assert not dropped, f'{pod} dropped v5.5.3 structures: {dropped}'

    pins_three = make_migrated_pod_landmarks(pod, v553_man)
    summary = write_outputs_fn(pod, collected, {}, curves_store, landmark_rules_fn=lambda b, p, c: pins_three)
    summary['worstBoneP95Mm'] = round(bone_p95_worst, 3)
    summary['worstBoneP95Id'] = bone_p95_worst_id
    summary['worstSheetP95Mm'] = round(sheet_p95_worst, 3)
    summary['worstSheetP95Id'] = sheet_p95_worst_id
    summary['addedPhase3Ids'] = added_ids
    summary['v553Dropped'] = dropped
    print(
        f'[whole_body_upgrade] PILOT {pod}: worstBoneP95={bone_p95_worst:.2f}mm ({bone_p95_worst_id}) '
        f'worstSheetP95={sheet_p95_worst:.2f}mm ({sheet_p95_worst_id}) addedPhase3={added_ids}',
        flush=True,
    )
    return summary


