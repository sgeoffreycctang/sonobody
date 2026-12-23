"""Stage 2 (venv python): process Neck / BP / Shoulder meshes -> .cache/neck_bp_v1_raw.glb + public/models/neck_bp_v1_manifest.json."""
import json
import math
import os
import re
import sys
import numpy as np
import trimesh
from scipy import ndimage
from scipy.spatial import cKDTree
from skimage import measure
import fast_simplification
import manifold3d

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE = os.path.join(ROOT, '.cache')
OUT_DIR = os.path.join(ROOT, 'public', 'models')
os.makedirs(OUT_DIR, exist_ok=True)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import catalog_neck_bp as _cnb_mod  # noqa: E402
from catalog_neck_bp import Z_MIN, Z_MAX, X_MAX, ORIGIN, ATTACH_PREFIX  # noqa: E402
X_MIN = getattr(_cnb_mod, 'X_MIN', None)
from mesh_repair import (  # noqa: E402
    is_strictly_welded_manifold_watertight,
    quantization_safe_polish_scene,
    strip_nonmanifold_and_repair,
    welded_topology_stats,
)
from process import (  # noqa: E402
    GLB,
    cotan_laplacian,
    vertex_normals,
    smooth_scalar,
    pca_axis,
    fibre_field,
    tube_fibre,
    bake_ao,
)

ORIGIN_ARR = np.array(ORIGIN, dtype=np.float64)

# Prevent Z-Anatomy over-tagged aponeurotic patches from turning mid-belly cervical muscles white
NECK_TENDON_CAP = {
    'scm': (0.014, 0.018),
    'scalenus_ant': (0.008, 0.010),
    'scalenus_med': (0.008, 0.010),
    'scalenus_post': (0.008, 0.010),
    'omohyoid': (0.010, 0.010),
    'sternohyoid': (0.008, 0.010),
    'sternothyroid': (0.008, 0.010),
    'thyrohyoid': (0.006, 0.006),
    'levator_scap': (0.012, 0.014),
    'longus_colli': (0.006, 0.006),
    'longus_cap': (0.008, 0.008),
    'trapezius_desc': (0.012, 0.014),
    'trapezius_trans': (0.012, 0.014),
    'trapezius_asc': (0.012, 0.014),
    'pec_maj_clav': (0.010, 0.022),
    'pec_maj_stern': (0.010, 0.022),
    'pec_minor': (0.010, 0.018),
    'subclavius': (0.008, 0.010),
}


def to_three(V):
    p = V.astype(np.float64) - ORIGIN_ARR
    return np.stack([p[:, 0], p[:, 2], -p[:, 1]], axis=1)


MULTI_COMPONENT_SIDS = {
    'cauda_equina', 'bp_roots', 'vagus_n', 'accessory_n', 'suprascap_n',
    'lat_pec_n', 'intercostal_n', 'int_intercostal', 'ext_intercostal',
    'inner_intercostal', 'clavipect_fascia', 'saphenous_n', 'iliolumbar_lig',
    'ext_intercostal_mem', 'int_intercostal_mem', 'diaphragmatic_fascia',
    'small_bowel', 'jejunum', 'hepatic_veins', 'hepatic_portal_v',
    'pulmonary_v', 'pulmonary_a', 'orbital_muscles', 'brain_cerebrum',
    'brain_cerebellum', 'intracranial_veins_sinuses', 'intracranial_arteries',
    'cranial_nerve_branches', 'cn_trigeminal_branches', 'cn_facial_branches',
    'upper_teeth', 'lower_teeth', 'ethmoid_air_cells', 'nasal_septal_cart',
    'thyrohyoid_lig', 'arytenoid_cart', 'lacrimal_sac', 'arytenoid_m',
    'cricothyroid_m', 'thyroarytenoid_m', 'cervical_spinal_cord',
    'cervical_spinal_roots', 'cervical_drg', 'hypothalamus',
    'septum_pellucidum', 'midbrain_nuclei', 'trigeminal_roots',
    'intercavernous_sinus', 'shell_eyes',
    'aortic_valve', 'pulmonary_valve', 'mitral_valve', 'tricuspid_valve',
    'papillary_muscles_rv', 'papillary_muscles_lv', 'taeniae_coli',
    'lumbar_nuclei_pulposi', 'thoracic_nuclei_pulposi',
    'hoffa_fat_pad', 'plantar_aponeurosis', 'palmar_aponeurosis',
    'carpal_bones_prox', 'carpal_bones_dist', 'metacarpals',
    'tarsal_cuneiforms', 'metatarsals',
    'thoracic_spinal_cord_tracts', 'interspinales_lumb',
    'intertransversarii_lumb_dors', 'intertransversarii_lumb_vent',
    'transversus_thoracis', 'serratus_post_inf',
    'hand_intrinsic_deep', 'lumbricals_hand', 'interossei_hand',
    'cervical_nuclei_pulposi', 'interspinales_colli', 'interspinales_thor',
    'levatores_costarum_brev', 'levatores_costarum_long',
    'ethmoid_bone',
}


def keep_multi_for(sid, cat=''):
    import re as _re
    sid_base = _re.sub(r'_(r|l)$', '', sid)
    return (
        sid in MULTI_COMPONENT_SIDS
        or sid_base in MULTI_COMPONENT_SIDS
        or cat in (
            'muscle', 'ligament', 'cartilage', 'fascia', 'bursa', 'gland', 'viscus',
            'bowel', 'brain', 'meninges', 'airway', 'nerve', 'articular_nerve',
            'artery', 'vein', 'node', 'lymph', 'capsule', 'fluid_viscus',
        )
        or sid.startswith(('ln_', 'disc_', 'group_', 'foot_', 'hand_', 'phalang', 'metacarp', 'metatars', 'bronch', 'tendon_sheath'))
        or sid_base.startswith(('cn_', 'foot_', 'hand_', 'phalang', 'metacarp', 'metatars', 'carpal_', 'tarsal_', 'tendon_sheath', 'sesamoid', 'inteross'))
    )


def mesh_topology_stats(m, count_comps=True):
    if len(m.faces) < 4:
        return (len(m.faces), 0, 0, 0.0)
    V = np.asarray(m.vertices, dtype=np.float64)
    F = np.asarray(m.faces, dtype=np.int64)
    dup_v, degen_f, open_e, nonman_e, comps, vol = welded_topology_stats(V, F, count_comps=count_comps)
    # Report raw open/nm plus any welded pinches or degenerates as non-manifold/open defects
    e = np.sort(m.edges, axis=1)
    views = np.ascontiguousarray(e).view(np.dtype((np.void, e.dtype.itemsize * 2)))
    _, c = np.unique(views, return_counts=True)
    raw_open = int((c == 1).sum())
    raw_nm = int((c > 2).sum())
    return (max(open_e, raw_open), max(nonman_e, raw_nm) + degen_f + (1 if dup_v > 0 and nonman_e > 0 else 0), comps, vol)


def is_strictly_manifold_watertight(m):
    return is_strictly_welded_manifold_watertight(m)


def repair_mesh(m):
    if is_strictly_welded_manifold_watertight(m):
        return m
    m.update_faces(m.nondegenerate_faces(height=1e-10))
    m.merge_vertices()
    m.update_faces(m.unique_faces())
    m.remove_unreferenced_vertices()
    if not m.is_watertight:
        trimesh.repair.fill_holes(m)
    trimesh.repair.fix_normals(m)
    if m.is_watertight and m.volume < 0:
        m.invert()
    return m


def _dedup_raw_closed_shells(m):
    """Split without welding to drop exact duplicate closed shells (e.g. Z-Anatomy longus_colli)."""
    m_raw = trimesh.Trimesh(np.asarray(m.vertices, np.float64), np.asarray(m.faces, np.int64), process=False, validate=False)
    raw_parts = m_raw.split(only_watertight=False)
    if len(raw_parts) <= 1:
        return None
    seen = set()
    uniq = []
    wt_cnt = 0
    for c in raw_parts:
        if len(c.faces) < 4:
            continue
        sig = (
            len(c.faces),
            tuple(np.round(c.bounds[0], 4).tolist()),
            tuple(np.round(c.bounds[1], 4).tolist()),
        )
        if sig in seen:
            continue
        seen.add(sig)
        c2 = trimesh.Trimesh(np.asarray(c.vertices, np.float64), np.asarray(c.faces, np.int64), process=False, validate=False)
        if c2.is_watertight:
            wt_cnt += 1
        uniq.append(c2)
    # Only use raw-split path when duplicate shells were found AND at least one is cleanly watertight
    if len(uniq) < len(raw_parts) and wt_cnt > 0:
        return uniq
    return None


def clean_manifold_components(m, keep_multi=False, aggressive_repair=True):
    dedup_parts = _dedup_raw_closed_shells(m)
    if dedup_parts is not None:
        parts = [c for c in dedup_parts if len(c.faces) >= 12]
        mw = trimesh.util.concatenate(dedup_parts) if len(dedup_parts) > 1 else dedup_parts[0]
    else:
        mw = trimesh.Trimesh(np.asarray(m.vertices, np.float64), np.asarray(m.faces, np.int64), process=True, validate=False)
        mw.merge_vertices()
        mw.update_faces(mw.unique_faces())
        mw.remove_unreferenced_vertices()
        parts = [c for c in mw.split(only_watertight=False) if len(c.faces) >= 12]
    if not parts:
        return mw
    good = []
    for c in parts:
        c2 = trimesh.Trimesh(np.asarray(c.vertices, np.float64), np.asarray(c.faces, np.int64), process=True, validate=False)
        dup_v, degen_f, op, nm, _, vol = welded_topology_stats(c2.vertices, c2.faces, count_comps=False)
        if op == 0 and nm == 0 and degen_f == 0 and dup_v == 0 and abs(vol) > 1e-11:
            if vol < 0:
                c2.faces = c2.faces[:, ::-1].copy()
            good.append(c2)
            continue
        if aggressive_repair:
            c2 = strip_nonmanifold_and_repair(c2)
            dup_v, degen_f, op, nm, _, vol = welded_topology_stats(c2.vertices, c2.faces, count_comps=False)
            if op == 0 and nm == 0 and degen_f == 0 and dup_v == 0 and abs(vol) > 1e-11:
                if vol < 0:
                    c2.faces = c2.faces[:, ::-1].copy()
                good.append(c2)
    if not good:
        parts.sort(key=lambda x: len(x.faces), reverse=True)
        return parts[0]
    good.sort(key=lambda x: abs(float(x.volume)), reverse=True)
    max_vol = abs(float(good[0].volume))
    if not keep_multi:
        keep = [good[0]]
    else:
        vol_thresh = max(1.5e-9, 0.012 * max_vol)
        keep = [c for c in good if abs(float(c.volume)) >= vol_thresh or len(c.faces) >= 24][:64]
    if not keep:
        keep = [good[0]]
    if len(keep) == 1:
        return keep[0]
    # Keep separate closed manifold shells unless manifold3d boolean produces zero welded pinches
    mfs = []
    for c in keep:
        try:
            mm = manifold3d.Manifold(manifold3d.Mesh(np.asarray(c.vertices, np.float32), np.asarray(c.faces, np.uint32)))
            if mm.status() == manifold3d.Error.NoError and mm.num_tri() >= 4:
                mfs.append(mm)
        except Exception:
            pass
    if len(mfs) == len(keep):
        try:
            comb = manifold3d.Manifold.batch_boolean(mfs, manifold3d.OpType.Add)
            if comb.status() == manifold3d.Error.NoError and comb.num_tri() >= 4:
                om = comb.to_mesh()
                res = trimesh.Trimesh(om.vert_properties[:, :3], om.tri_verts, process=False)
                if res.volume < 0:
                    res.faces = res.faces[:, ::-1].copy()
                if is_strictly_welded_manifold_watertight(res):
                    return res
        except Exception:
            pass
    # Fallback: concatenate clean welded components directly (disjoint/overlapping shells, 0 pinched verts!)
    comb_clean = trimesh.util.concatenate(keep)
    return comb_clean


def manifold_simplify(m, target_tris, keep_multi=False):
    try:
        mm = manifold3d.Manifold(manifold3d.Mesh(np.asarray(m.vertices, np.float32), np.asarray(m.faces, np.uint32)))
    except Exception:
        return None
    if mm.status() != manifold3d.Error.NoError:
        return None
    if mm.num_tri() <= target_tris:
        return m
    orig_vol = abs(float(m.volume))
    tols = [2e-4, 4e-4, 6e-4, 9e-4, 1.2e-3]
    max_tol = 0.0012
    floor_tris = max(48, min(mm.num_tri() // 4, target_tris // 3))
    best_res = None
    best_tris = mm.num_tri()
    for tol in tols:
        if tol > max_tol:
            break
        cand = mm.simplify(tol)
        nt = cand.num_tri()
        if nt < floor_tris or nt >= best_tris:
            continue
        om = cand.to_mesh()
        res = trimesh.Trimesh(om.vert_properties[:, :3], om.tri_verts, process=False)
        if not is_strictly_manifold_watertight(res):
            res = clean_manifold_components(res, keep_multi=keep_multi, aggressive_repair=False)
        if is_strictly_manifold_watertight(res) and abs(float(res.volume)) >= 0.82 * orig_vol and len(res.faces) < best_tris:
            best_res = res
            best_tris = len(res.faces)
            if best_tris <= int(target_tris * 1.15):
                break
    return best_res


def sdf_watertight_shell_or_solid(V, F, cat, target_tris, coarse_div=None, thin_shell=False, sid=''):
    """Convert non-watertight or single-layer sheet meshes into 100% strictly manifold watertight solids."""
    m0 = trimesh.Trimesh(V.astype(np.float64), F, process=True)
    span = float(np.max(V.max(0) - V.min(0)))
    keep_m = keep_multi_for(sid, cat)
    if cat in ('fascia', 'pleura', 'capsule', 'meninges'):
        if thin_shell:
            h = float(np.clip(span / 95.0, 0.0013, 0.0021))
        else:
            div = coarse_div or 95.0
            h = float(np.clip(span / div, 0.0012, 0.0024))
    elif cat == 'bone':
        div = coarse_div or 72.0
        h = float(np.clip(span / div, 0.0014, 0.0026))
    elif cat in ('nerve', 'artery', 'vein', 'cartilage', 'node'):
        div = coarse_div or 140.0
        h = float(np.clip(span / div, 0.00075, 0.0014))
    else:
        div = coarse_div or 90.0
        h = float(np.clip(span / div, 0.0011, 0.0032))

    lo = V.min(0) - 3 * h
    hi = V.max(0) + 3 * h
    shape = np.ceil((hi - lo) / h).astype(int) + 1
    while np.prod(shape) > 12_000_000:
        h *= 1.12
        lo = V.min(0) - 3 * h
        hi = V.max(0) + 3 * h
        shape = np.ceil((hi - lo) / h).astype(int) + 1
    shape = tuple(shape)
    n_samp = int(min(6e5, max(2.5e4, m0.area / (0.42 * h) ** 2)))
    pts, _ = trimesh.sample.sample_surface(m0, n_samp, seed=2)
    pts = np.vstack([pts, V])
    ijk = np.floor((pts - lo) / h).astype(int)
    ok = np.all((ijk >= 0) & (ijk < np.asarray(shape)), axis=1)
    g = np.zeros(shape, dtype=bool)
    g[tuple(ijk[ok].T)] = True

    if cat in ('fascia', 'pleura', 'meninges'):
        edt = ndimage.distance_transform_edt(~g) * h
        pad_edt = np.pad(edt, 2, mode='constant', constant_values=1.0)
        half_t = max(0.00052 if thin_shell else 0.00065, (0.58 if thin_shell else 0.62) * h)
        verts, faces, _, _ = measure.marching_cubes(pad_edt, level=half_t, spacing=(h, h, h))
        verts = verts - 2 * h + lo + 0.5 * h
        ms = trimesh.Trimesh(verts, faces, process=True)
    else:
        g_c = ndimage.binary_closing(g, iterations=1)
        g_f = ndimage.binary_fill_holes(g_c)
        for axis in (2, 0, 1):
            if g_f.sum() > g.sum() * 1.15:
                break
            for k in range(g_f.shape[axis]):
                if axis == 2:
                    g_f[:, :, k] = ndimage.binary_fill_holes(g_c[:, :, k])
                elif axis == 0:
                    g_f[k, :, :] = ndimage.binary_fill_holes(g_c[k, :, :])
                else:
                    g_f[:, k, :] = ndimage.binary_fill_holes(g_c[:, k, :])
        g_f = ndimage.binary_fill_holes(g_f) | g
        if not keep_m:
            lab, ncc = ndimage.label(g_f)
            if ncc > 1:
                sz = ndimage.sum(g_f, lab, range(1, ncc + 1))
                g_f = lab == (1 + int(np.argmax(sz)))
        if not g_f.any():
            g_f = g.copy()
        mpad = np.pad(g_f.astype(np.float32), 2, mode='constant', constant_values=0.0)
        fld = ndimage.gaussian_filter(mpad, sigma=0.95)
        if float(fld.max()) < 0.55:
            g_f = ndimage.binary_dilation(g_f, iterations=1)
            mpad = np.pad(g_f.astype(np.float32), 2, mode='constant', constant_values=0.0)
            fld = ndimage.gaussian_filter(mpad, sigma=0.90)
        mc_level = float(min(0.45, max(0.15, 0.5 * float(fld.max()))))
        verts, faces, _, _ = measure.marching_cubes(fld, level=mc_level, spacing=(h, h, h))
        verts = verts - 2 * h + lo + 0.5 * h
        ms = trimesh.Trimesh(verts, faces, process=True)

    repair_mesh(ms)
    ms = clean_manifold_components(ms, keep_multi=keep_m)
    if not is_strictly_manifold_watertight(ms):
        ms = strip_nonmanifold_and_repair(ms)
        ms = clean_manifold_components(ms, keep_multi=keep_m)
    trimesh.smoothing.filter_taubin(ms, lamb=0.45, nu=-0.48, iterations=3)
    return simplify_cap_watertight(
        np.asarray(ms.vertices, np.float64), np.asarray(ms.faces, np.int64),
        target_tris, cat=cat, allow_remesh=False, sid=sid,
    )


def crop_roi(V, F, watertight):
    z = V[:, 2]
    x = V[:, 0]
    m = trimesh.Trimesh(V.astype(np.float64), F, process=True, validate=False)
    if watertight:
        repair_mesh(m)
    x_ok = (X_MIN is None or x.min() >= X_MIN) and (X_MAX is None or x.max() <= X_MAX)
    if z.min() >= Z_MIN and z.max() <= Z_MAX and x_ok:
        return np.asarray(m.vertices), np.asarray(m.faces)
    cap = watertight and m.is_watertight
    try:
        if m.vertices[:, 2].min() < Z_MIN:
            m = trimesh.intersections.slice_mesh_plane(m, [0, 0, 1], [0, 0, Z_MIN], cap=cap)
        if len(m.faces) and m.vertices[:, 2].max() > Z_MAX:
            m = trimesh.intersections.slice_mesh_plane(m, [0, 0, -1], [0, 0, Z_MAX], cap=cap)
        if X_MIN is not None and len(m.faces) and m.vertices[:, 0].min() < X_MIN:
            m = trimesh.intersections.slice_mesh_plane(m, [1, 0, 0], [X_MIN, 0, 0], cap=cap)
        if X_MAX is not None and len(m.faces) and m.vertices[:, 0].max() > X_MAX:
            m = trimesh.intersections.slice_mesh_plane(m, [-1, 0, 0], [X_MAX, 0, 0], cap=cap)
    except Exception:
        m = trimesh.Trimesh(V.astype(np.float64), F, process=True, validate=False)
        if m.vertices[:, 2].min() < Z_MIN:
            m = trimesh.intersections.slice_mesh_plane(m, [0, 0, 1], [0, 0, Z_MIN], cap=False)
        if len(m.faces) and m.vertices[:, 2].max() > Z_MAX:
            m = trimesh.intersections.slice_mesh_plane(m, [0, 0, -1], [0, 0, Z_MAX], cap=False)
        if X_MIN is not None and len(m.faces) and m.vertices[:, 0].min() < X_MIN:
            m = trimesh.intersections.slice_mesh_plane(m, [1, 0, 0], [X_MIN, 0, 0], cap=False)
        if X_MAX is not None and len(m.faces) and m.vertices[:, 0].max() > X_MAX:
            m = trimesh.intersections.slice_mesh_plane(m, [-1, 0, 0], [X_MAX, 0, 0], cap=False)
    if len(m.faces) == 0:
        return None, None
    if watertight:
        repair_mesh(m)
    return np.asarray(m.vertices, np.float64), np.asarray(m.faces, np.int64)


def has_zero_open_boundaries(m):
    return is_strictly_manifold_watertight(m)


def simplify_cap_watertight(V, F, max_tris, require_wt=True, cat='muscle', allow_remesh=True, sid=''):
    keep_m = keep_multi_for(sid, cat)
    m0 = trimesh.Trimesh(V.astype(np.float64), F.astype(np.int64), process=True, validate=False)
    if not require_wt:
        if len(m0.faces) <= max_tris:
            return np.asarray(m0.vertices, np.float64), np.asarray(m0.faces, np.int64)
        red0 = float(np.clip(1.0 - float(max_tris) / max(len(m0.faces), 1), 0.0, 0.96))
        Vs, Fs = fast_simplification.simplify(np.asarray(m0.vertices, np.float32), np.asarray(m0.faces, np.int32), red0)
        ms = trimesh.Trimesh(Vs, Fs, process=True, validate=False)
        return np.asarray(ms.vertices, np.float64), np.asarray(ms.faces, np.int64)

    repair_mesh(m0)
    m0 = clean_manifold_components(m0, keep_multi=keep_m)
    if len(m0.faces) <= max_tris and is_strictly_manifold_watertight(m0):
        return np.asarray(m0.vertices, np.float64), np.asarray(m0.faces, np.int64)

    if not is_strictly_manifold_watertight(m0):
        if allow_remesh:
            return sdf_watertight_shell_or_solid(
                np.asarray(m0.vertices, np.float64), np.asarray(m0.faces, np.int64),
                cat, max_tris, thin_shell=(cat in ('fascia', 'pleura', 'meninges')), sid=sid,
            )
        return np.asarray(m0.vertices, np.float64), np.asarray(m0.faces, np.int64)

    cur = m0
    orig_vol = abs(float(cur.volume))
    orig_comps = mesh_topology_stats(cur)[2]
    min_tris = max(48, min(len(cur.faces) // 4, max_tris // 6))

    # 1. For heavy meshes (>25k tris), run manifold3d simplification first to drop rapidly & stay manifold
    if len(cur.faces) > 25000:
        ms = manifold_simplify(cur, max_tris, keep_multi=keep_m)
        if ms is not None and is_strictly_manifold_watertight(ms) and len(ms.faces) >= min_tris and abs(float(ms.volume)) >= 0.45 * orig_vol and len(ms.faces) < len(cur.faces):
            cur = ms

    # 2. Try trimesh QEM directly if it stays single-component / clean manifold & preserves volume
    try:
        for _ in range(4):
            if len(cur.faces) <= int(max_tris * 1.15):
                break
            step_tgt = max(max_tris, len(cur.faces) // 2)
            cand = cur.simplify_quadric_decimation(face_count=step_tgt)
            cand = clean_manifold_components(cand, keep_multi=keep_m, aggressive_repair=False)
            op, nm, cc, vol = mesh_topology_stats(cand, count_comps=not keep_m)
            if op == 0 and nm == 0 and vol >= 0.45 * orig_vol and len(cand.faces) >= min_tris and (keep_m or cc <= max(1, orig_comps)) and len(cand.faces) < len(cur.faces):
                cur = cand
            else:
                break
    except Exception:
        pass

    # 3. If still over budget, try manifold3d simplification again
    if len(cur.faces) > int(max_tris * 1.25):
        ms = manifold_simplify(cur, max_tris, keep_multi=keep_m)
        if ms is not None and is_strictly_manifold_watertight(ms) and len(ms.faces) >= min_tris and abs(float(ms.volume)) >= 0.45 * orig_vol and len(ms.faces) < len(cur.faces):
            cur = ms

    # 4. Progressive fast_simplification loop strictly gated by is_strictly_manifold_watertight & volume
    if len(cur.faces) > int(max_tris * 1.25):
        for _pass in range(5):
            if len(cur.faces) <= int(max_tris * 1.15):
                break
            want = float(np.clip(1.0 - float(max_tris) / max(len(cur.faces), 1), 0.0, 0.60))
            if want < 0.04:
                break
            advanced = False
            for step_red in (want, want * 0.65, want * 0.35):
                if step_red < 0.04:
                    continue
                Vs, Fs = fast_simplification.simplify(np.asarray(cur.vertices, np.float32), np.asarray(cur.faces, np.int32), float(step_red))
                cand = trimesh.Trimesh(Vs, Fs, process=True, validate=False)
                cand = clean_manifold_components(cand, keep_multi=keep_m, aggressive_repair=False)
                if is_strictly_manifold_watertight(cand) and abs(float(cand.volume)) >= 0.45 * orig_vol and len(cand.faces) >= min_tris and len(cand.faces) < len(cur.faces):
                    cur = cand
                    advanced = True
                    break
            if not advanced:
                break

    # 5. If still much heavier than budget, coarse SDF remesh + clean
    if allow_remesh and len(cur.faces) > int(max_tris * 2.5):
        return sdf_watertight_shell_or_solid(
            np.asarray(cur.vertices, np.float64), np.asarray(cur.faces, np.int64),
            cat, max_tris, coarse_div=70.0 if cat in ('fascia', 'pleura', 'meninges') else 85.0,
            thin_shell=(cat in ('fascia', 'pleura', 'meninges')), sid=sid,
        )
    return np.asarray(cur.vertices, np.float64), np.asarray(cur.faces, np.int64)


def main():
    raw = np.load(os.path.join(CACHE, 'neck_bp_raw.npz'))
    meta = json.load(open(os.path.join(CACHE, 'neck_bp_raw.json')))
    att_all = {k[5:]: raw[k] for k in raw.files if k.startswith('att::')}
    extra = os.path.join(CACHE, 'neck_bp_authored.npz')
    authored = json.load(open(extra.replace('.npz', '.json'))) if os.path.exists(extra) else {'structures': []}
    auth_raw = np.load(extra) if os.path.exists(extra) else None
    fp = os.path.join(CACHE, 'neck_bp_filled.npz')
    filled = np.load(fp) if os.path.exists(fp) else None

    glb = GLB()
    manifest = []
    collected = []
    total = 0

    # Deduplicate by sid with authored overrides replacing raw Z-Anatomy structures cleanly
    ordered_sids = []
    by_sid = {}
    for s in meta['structures']:
        sid = s['id']
        ordered_sids.append(sid)
        by_sid[sid] = (s, raw, False)
    if auth_raw is not None:
        for s in authored['structures']:
            sid = s['id']
            if sid not in by_sid:
                ordered_sids.append(sid)
            by_sid[sid] = (s, auth_raw, True)

    non_wt_count = 0
    for sid in ordered_sids:
        s, src, is_authored = by_sid[sid]
        sid_base = re.sub(r'_(r|l)$', '', sid)
        cat = s['category']
        if filled is not None and f'{sid}__V' in filled.files:
            src = filled
        V = src[f'{sid}__V'].astype(np.float64)
        F = src[f'{sid}__F'].astype(np.int64)
        FL = src[f'{sid}__FL']
        m_orig = trimesh.Trimesh(V, F, process=True, validate=False)
        V_orig = np.asarray(m_orig.vertices)
        F_orig = np.asarray(m_orig.faces)
        if len(FL) != len(F_orig):
            FL = np.zeros(len(F_orig), np.uint8)

        watertight = cat != 'skin'
        max_t = 5500 if cat == 'bone' else 7500 if cat == 'skin' else 3200 if cat == 'muscle' else 2600
        import catalog_neck_bp as _cnb
        ov_map = getattr(_cnb, 'MAX_TRIS_OVERRIDE', {})
        cap_t = 6500 if cat == 'bone' else 7500 if cat == 'skin' else 4200
        max_t = int(min(ov_map.get(sid, ov_map.get(sid_base, max_t)), cap_t))

        if cat == 'fascia' and not is_authored:
            Vc, Fc = crop_roi(V_orig, F_orig, False)
            if Vc is None or len(Fc) == 0:
                print('   cropped away', sid)
                continue
            from sheet_utils import extrude_surface_to_thin_sheet
            V2, F2 = extrude_surface_to_thin_sheet(Vc, Fc, thickness=0.00065, target_tris=max_t, keep_multi=keep_multi_for(sid, cat), sid=sid)
        else:
            V2, F2 = crop_roi(V_orig, F_orig, watertight)
            if V2 is None or len(F2) == 0:
                print('   cropped away', sid)
                continue
            V2, F2 = simplify_cap_watertight(V2, F2, max_t, require_wt=watertight, cat=cat, sid=sid)
            if watertight:
                mc = trimesh.Trimesh(V2, F2, process=False)
                if not is_strictly_manifold_watertight(mc):
                    V2, F2 = sdf_watertight_shell_or_solid(V2, F2, cat, max_t, sid=sid)

        if len(F2) == 0:
            continue

        mc_check = trimesh.Trimesh(V2, F2, process=False)
        if watertight and mc_check.is_watertight and mc_check.volume < 0:
            F2 = F2[:, ::-1].copy()
            mc_check = trimesh.Trimesh(V2, F2, process=False)
        if watertight and not is_strictly_manifold_watertight(mc_check):
            non_wt_count += 1
            op, nm, cc, vol = mesh_topology_stats(mc_check)
            print(f'   WARN non-manifold/non-wt: {sid} ({cat}) open={op} nonman={nm} comps={cc} vol={vol:.2e}')

        n = len(V2)
        attrs = {}
        _, nn_fl = cKDTree(V_orig).query(V2)
        if cat == 'muscle':
            t = np.zeros(len(V_orig))
            c = np.zeros(len(V_orig))
            np.add.at(t, F_orig[FL == 1].ravel(), 1.0)
            np.add.at(c, F_orig.ravel(), 1.0)
            tend_v = np.clip(smooth_scalar(len(V_orig), F_orig, t / np.maximum(c, 1), iters=6), 0, 1)[nn_fl]
            # Cap over-tagged Z-Anatomy tendon flags to proximal/distal muscle ends
            cap_ends = NECK_TENDON_CAP.get(sid, NECK_TENDON_CAP.get(sid_base, (0.015, 0.015)))
            _, proj = pca_axis(V2)
            p_min, p_max = float(proj.min()), float(proj.max())
            d_low = proj - p_min
            d_high = p_max - proj
            w_end = np.maximum(
                1.0 - np.clip(d_low / max(cap_ends[0], 1e-4), 0.0, 1.0),
                1.0 - np.clip(d_high / max(cap_ends[1], 1e-4), 0.0, 1.0),
            )
            attrs['tendon'] = tend_v * w_end

        try:
            if cat == 'muscle':
                if sid in ATTACH_PREFIX:
                    prefs = ATTACH_PREFIX[sid]
                elif sid.endswith('_l') and sid_base in ATTACH_PREFIX:
                    prefs = [p[:-2] + '.l' if p.endswith('.r') else p.replace('.r.', '.l.') for p in ATTACH_PREFIX[sid_base]]
                else:
                    prefs = ATTACH_PREFIX.get(sid_base, [])
                att = {k: v for k, v in att_all.items() if any(k.startswith(p) for p in prefs)}
                fib, u = fibre_field(sid, V2, F2, np.zeros(len(F2), np.uint8), att)
                attrs['fiber'] = fib
                attrs['fiberu'] = u
            elif cat in ('nerve', 'artery', 'vein', 'ligament', 'fascia', 'pleura', 'capsule', 'bowel', 'heart', 'meninges'):
                fib, u = tube_fibre(V2, F2)
                attrs['fiber'] = fib
                attrs['fiberu'] = u
        except Exception as e:
            print('   fibre failed', sid, e)

        if cat == 'bone':
            L = cotan_laplacian(V2, F2)
            vn = vertex_normals(V2, F2)
            hn = -(L @ V2)
            H_curv = np.einsum('ij,ij->i', hn, vn)
            H_curv = smooth_scalar(n, F2, H_curv, iters=4)
            sc = np.quantile(np.abs(H_curv), 0.95) + 1e-12
            attrs['ao'] = np.clip(1.0 - 0.55 * np.clip(-H_curv / sc, 0, 1), 0, 1) ** 1.2
            cart = np.zeros(len(V_orig))
            cnt = np.zeros(len(V_orig))
            np.add.at(cart, F_orig[FL == 2].ravel(), 1.0)
            np.add.at(cnt, F_orig.ravel(), 1.0)
            attrs['aux'] = np.clip(smooth_scalar(len(V_orig), F_orig, cart / np.maximum(cnt, 1), iters=3), 0, 1)[nn_fl]

        Vt = to_three(V2)
        attrs2 = dict(attrs)
        if 'fiber' in attrs2:
            fb = attrs2['fiber']
            attrs2['fiber'] = np.stack([fb[:, 0], fb[:, 2], -fb[:, 1]], 1)
        attrs2['normal'] = vertex_normals(Vt, F2)
        collected.append((s, sid, cat, Vt, F2, attrs2))
        print(f'  {sid:22s} {cat:10s} tris={len(F2):6d}')

    print(f'Watertightness summary: non_watertight_non_skin={non_wt_count}')
    quantization_safe_polish_scene(collected, vp=16)
    bake_ao(collected)
    by_id = {}
    for s, sid, cat, Vt, F2, attrs2 in collected:
        lo, hi = Vt.min(0), Vt.max(0)
        glb.add_mesh(sid, Vt, F2, attrs2, {'id': sid, 'name': s['name'], 'category': cat})
        total += len(F2)
        entry = {
            'id': sid, 'name': s['name'], 'category': cat, 'tris': int(len(F2)),
            'center': ((lo + hi) / 2).round(5).tolist(), 'min': lo.round(5).tolist(), 'max': hi.round(5).tolist(),
            'note': s.get('note', ''),
        }
        manifest.append(entry)
        by_id[sid] = (Vt, entry)

    path = os.path.join(CACHE, 'neck_bp_v1_raw.glb')
    glb.write(path)

    pins = {k: to_three(np.array([v]))[0].round(5).tolist() for k, v in meta['pins'].items()}

    def cent(sid, fn=None):
        if sid not in by_id:
            return [0.0, 0.0, 0.0]
        V = by_id[sid][0]
        if fn is not None:
            V = V[fn(V)]
        return V.mean(0).round(5).tolist()

    if 'manubrium' in by_id:
        vm = by_id['manubrium'][0]
        top_m = vm[vm[:, 1] >= vm[:, 1].max() - 0.008]
        pins['Sternal notch'] = [0.0, round(float(top_m[:, 1].mean()), 5), round(float(top_m[:, 2].max()), 5)]
    if 'cricoid_cart' in by_id:
        pins['Cricoid (C6)'] = cent('cricoid_cart')
    if 'thyroid_cart' in by_id:
        pins['Thyroid cartilage (C4)'] = cent('thyroid_cart')
    if 'bp_c6' in by_id:
        pins['Interscalene groove (C6)'] = cent('bp_c6')
    if 'bp_sup_trunk' in by_id:
        pins['Superior trunk'] = cent('bp_sup_trunk')
    if 'subclavian_a' in by_id:
        va = by_id['subclavian_a'][0]
        sub_l = va[va[:, 0] < np.quantile(va[:, 0], 0.35)]
        pins['Supraclavicular pocket'] = sub_l.mean(0).round(5).tolist()
    if 'axillary_a' in by_id and 'bp_lat_cord' in by_id:
        vc = by_id['bp_lat_cord'][0]
        vc_top = vc[vc[:, 1] >= np.quantile(vc[:, 1], 0.55)]
        pins['Costoclavicular space'] = vc_top.mean(0).round(5).tolist()
        va2 = by_id['axillary_a'][0]
        va2_low = va2[va2[:, 1] <= np.quantile(va2[:, 1], 0.28)]
        pins['Axillary crease'] = va2_low.mean(0).round(5).tolist()
    if 'suprascap_n' in by_id and 'supraspinatus' in by_id:
        vs = by_id['suprascap_n'][0]
        vs_sup = vs[vs[:, 2] < np.quantile(vs[:, 2], 0.40)]
        pins['Supraspinous fossa'] = vs_sup.mean(0).round(5).tolist()

    with open(os.path.join(OUT_DIR, 'neck_bp_v1_manifest.json'), 'w') as fp:
        json.dump({'origin_blender': ORIGIN, 'structures': manifest, 'landmarks': pins}, fp, indent=1)
    print(f'TOTAL tris {total:,} ({len(manifest)} structures) -> {path} {os.path.getsize(path) / 1e6:.2f} MB')


if __name__ == '__main__':
    main()
