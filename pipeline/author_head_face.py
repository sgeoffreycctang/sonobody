"""Author bilateral cranial, intracranial, orbital, scalp & suboccipital/craniofacial structures for head_face pod:
  - Cranial meninges & CSF: cranial_dura (watertight hollow ~1.5 mm dural shell), csf_subarachnoid, falx_cerebri, tentorium_cerebelli
  - Brain & ventricular clipping (cleanly nested inside cranial_dura, 1-component watertight where required):
    brain_cerebrum_r/l, brain_white_matter_r/l, cerebellum_r/l, brainstem, thalamus_basal_r/l,
    lateral_ventricles, third_fourth_ventricle
  - Scalp continuity layers over calvarium (strictly between outer skull table and skin):
    pericranium (fascia), loose_areolar_scalp (fascia), epicranial_aponeurosis (fascia), scalp_subcutis (fat)
  - Bilateral orbits: eyeball_r/l (1-comp watertight), orbital_fat_r/l (retrobulbar cone with eyeball clearance)
  - Bilateral suboccipital & craniofacial muscles/fasciae/nerves/vessels/TMJ (.r preserved IDs + _l counterparts):
    suboccipital_fascia/_l, semispinalis_cap/_l, trapezius_desc/_l, greater_occipital_n/_l,
    occipital_a/_l, third_occipital_n/_l, lesser_occipital_n/_l, great_auricular_n/_l,
    supraorbital_n/_l, supratrochlear_n/_l, infraorbital_n/_l, auriculotemporal_n/_l,
    smas_fascia/_l, parotid_fascia/_l, deep_temp_fascia/_l, occipital_fascia/_l, tmj_capsule/_l
"""
import json
import os
import sys
import numpy as np
import trimesh
from scipy.ndimage import (
    binary_closing,
    binary_dilation,
    binary_fill_holes,
    distance_transform_edt,
    gaussian_filter,
    label as nd_label,
    sum as nd_sum,
)
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree
from skimage.measure import marching_cubes

PIPE_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(PIPE_DIR)
CACHE = os.path.join(ROOT, '.cache')
sys.path.insert(0, PIPE_DIR)

import catalog_head_face as cat  # noqa: E402
from process_pod import crop_roi  # noqa: E402
from process_neck_bp import (  # noqa: E402
    clean_manifold_components,
    repair_mesh,
    sdf_watertight_shell_or_solid,
    simplify_cap_watertight,
)
from sheet_utils import (  # noqa: E402
    _extrude_open_component,
    extract_submesh_and_extrude,
)
from author_spine_pain import swept_tube  # noqa: E402


def union_or_concat(meshes, keep_multi=True):
    """Boolean-union watertight meshes via manifold3d, falling back safely to concatenation."""
    valid = [m for m in meshes if m is not None and len(m.faces) >= 4]
    if not valid:
        return None
    if len(valid) == 1:
        return valid[0].copy()
    try:
        import manifold3d
        mans = []
        for m in valid:
            mc = m.copy()
            repair_mesh(mc)
            if mc.is_watertight and abs(mc.volume) > 1e-12:
                if mc.volume < 0:
                    mc.faces = mc.faces[:, [0, 2, 1]]
                mans.append(
                    manifold3d.Manifold(
                        manifold3d.Mesh(
                            vert_properties=np.asarray(mc.vertices, dtype=np.float32),
                            tri_verts=np.asarray(mc.faces, dtype=np.uint32),
                        )
                    )
                )
        if len(mans) == len(valid):
            res = manifold3d.Manifold.batch_boolean(mans, manifold3d.OpType.Add)
            rm = res.to_mesh()
            if len(rm.tri_verts) >= 4:
                out = trimesh.Trimesh(
                    np.asarray(rm.vert_properties[:, :3], dtype=np.float64),
                    np.asarray(rm.tri_verts, dtype=np.int64),
                    process=True,
                    validate=False,
                )
                return clean_manifold_components(out, keep_multi=keep_multi)
    except Exception:
        pass
    comb = trimesh.util.concatenate(valid)
    return clean_manifold_components(comb, keep_multi=keep_multi)


def _largest_bool_component(g):
    lab, n = nd_label(g)
    if n == 0:
        return g
    if n == 1:
        return g
    sz = nd_sum(g, lab, range(1, n + 1))
    return lab == (1 + int(np.argmax(sz)))


def _mc_to_mesh(fld, lo, h, pad=2, level=0.5, keep_multi=False):
    if pad > 0:
        fld_p = np.pad(fld.astype(np.float32), pad)
    else:
        fld_p = fld.astype(np.float32)
    verts, faces, _, _ = marching_cubes(fld_p, level=level, spacing=(h, h, h))
    verts = verts - pad * h + lo + 0.5 * h
    m = trimesh.Trimesh(verts, faces, process=True, validate=False)
    repair_mesh(m)
    m = clean_manifold_components(m, keep_multi=keep_multi)
    if m.is_watertight and m.volume < 0:
        m.faces = m.faces[:, [0, 2, 1]]
    return m


def _rasterize(mesh_obj, lo, shape, h, n_s=90000):
    pts, _ = trimesh.sample.sample_surface(mesh_obj, n_s, seed=2)
    pts = np.vstack([pts, np.asarray(mesh_obj.vertices)])
    ijk = np.floor((pts - lo) / h).astype(int)
    ok = np.all((ijk >= 0) & (ijk < np.asarray(shape)), axis=1)
    g = np.zeros(shape, dtype=bool)
    g[tuple(ijk[ok].T)] = True
    g = binary_closing(g, iterations=1)
    for kz in range(shape[2]):
        g[:, :, kz] = binary_fill_holes(g[:, :, kz])
    return binary_fill_holes(g)


def _rasterize_surface_only(mesh_obj, lo, shape, h, n_s=120000):
    pts, _ = trimesh.sample.sample_surface(mesh_obj, n_s, seed=3)
    pts = np.vstack([pts, np.asarray(mesh_obj.vertices)])
    ijk = np.floor((pts - lo) / h).astype(int)
    ok = np.all((ijk >= 0) & (ijk < np.asarray(shape)), axis=1)
    g = np.zeros(shape, dtype=bool)
    g[tuple(ijk[ok].T)] = True
    return g


def _companion_nerve(Va, offset, n_pts=10):
    rel = Va - Va.mean(0)
    _, vecs = np.linalg.eigh(np.cov(rel.T))
    axis = vecs[:, -1]
    proj = rel @ axis
    qs = np.linspace(proj.min(), proj.max(), n_pts + 1)
    pts = []
    for k in range(len(qs) - 1):
        m = (proj >= qs[k] - 1e-4) & (proj <= qs[k + 1] + 1e-4)
        if m.sum() >= 1:
            pts.append(Va[m].mean(0) + np.asarray(offset, dtype=np.float64))
    return np.asarray(pts, dtype=np.float64)


def _ensure_positive_normals(m):
    if m is None or len(m.faces) < 4:
        return m
    mc = m.copy()
    repair_mesh(mc)
    if mc.is_watertight and mc.volume < 0:
        mc.faces = mc.faces[:, [0, 2, 1]]
        mc.fix_normals()
    elif not mc.is_watertight:
        # Ensure faces are outward relative to centroid for open/partially closed surfaces
        c = mc.vertices.mean(0)
        fc = mc.triangles_center
        fn = mc.face_normals
        if np.median(np.einsum('ij,ij->i', fc - c[None, :], fn)) < 0:
            mc.faces = mc.faces[:, [0, 2, 1]]
            mc.fix_normals()
    return mc


def _build_stitched_shell(dirs, center, cap_faces, r_in, r_out):
    """Build a watertight 2-sided stitched shell from inner/outer radii on an oriented cap patch."""
    p_in = center[None, :] + dirs * r_in[:, None]
    p_out = center[None, :] + dirs * r_out[:, None]
    used_v = np.unique(cap_faces.ravel())
    remap = np.full(len(dirs), -1, dtype=np.int64)
    remap[used_v] = np.arange(len(used_v), dtype=np.int64)
    cf = remap[cap_faces]
    nv = len(used_v)

    V_in = p_in[used_v]
    V_out = p_out[used_v]
    V = np.vstack([V_in, V_out])

    # Determine directed boundary edges (u -> v appearing once in cap_faces)
    edges_dir = np.vstack([cf[:, [0, 1]], cf[:, [1, 2]], cf[:, [2, 0]]])
    edges_sort = np.sort(edges_dir, axis=1)
    _, inv, counts = np.unique(edges_sort, axis=0, return_inverse=True, return_counts=True)
    bnd_mask = counts[inv] == 1
    bnd_edges = edges_dir[bnd_mask]

    F_out = cf.copy()
    F_in = cf[:, [0, 2, 1]] + nv
    F_side = []
    for u, v in bnd_edges:
        # Outer edge is u -> v; wall quad connects u_out, v_out, v_in, u_in
        F_side.append([u, u + nv, v + nv])
        F_side.append([u, v + nv, v])
    F_all = np.vstack([F_out, F_in, np.asarray(F_side, dtype=np.int64)])

    m = trimesh.Trimesh(V, F_all, process=True, validate=False)
    repair_mesh(m)
    m = clean_manifold_components(m, keep_multi=False)
    if m.is_watertight and m.volume < 0:
        m.faces = m.faces[:, [0, 2, 1]]
    return m


def _compute_scalp_cap(skull_meshes, skin_m):
    """Raycast icosphere from cranial center to build clean vertex radii & face patch for scalp dome."""
    valid_sk = [m for m in skull_meshes if m is not None and len(m.faces) >= 4]
    if not valid_sk or skin_m is None:
        return None
    skull_comb = trimesh.util.concatenate(valid_sk)
    ico = trimesh.creation.icosphere(subdivisions=4, radius=1.0)
    dirs = np.asarray(ico.vertices, dtype=np.float64)
    faces = np.asarray(ico.faces, dtype=np.int64)
    n_v = len(dirs)
    center = np.array([0.0, 0.015, 1.572], dtype=np.float64)
    origins = np.broadcast_to(center, (n_v, 3)).copy()

    # Raycast skull outer table (max hit in cranial radius range)
    r_sk = np.full(n_v, np.nan, dtype=np.float64)
    locs_k, idx_r_k, _ = skull_comb.ray.intersects_location(origins, dirs, multiple_hits=True)
    if len(locs_k):
        dist_k = np.linalg.norm(locs_k - center[None, :], axis=1)
        for ri, dk in zip(idx_r_k, dist_k):
            if 0.035 <= dk <= 0.135:
                if np.isnan(r_sk[ri]) or dk > r_sk[ri]:
                    r_sk[ri] = dk

    # Raycast outer skin envelope
    r_sn = np.full(n_v, np.nan, dtype=np.float64)
    locs_s, idx_r_s, _ = skin_m.ray.intersects_location(origins, dirs, multiple_hits=True)
    if len(locs_s):
        dist_s = np.linalg.norm(locs_s - center[None, :], axis=1)
        for ri, ds in zip(idx_r_s, dist_s):
            if 0.040 <= ds <= 0.145:
                if np.isnan(r_sn[ri]) or ds > r_sn[ri]:
                    r_sn[ri] = ds

    # Build vertex neighbor list for smoothing & gap filling
    adj = [set() for _ in range(n_v)]
    for f in faces:
        adj[f[0]].update((f[1], f[2]))
        adj[f[1]].update((f[0], f[2]))
        adj[f[2]].update((f[0], f[1]))
    adj = [list(s) for s in adj]

    for arr in (r_sk, r_sn):
        for _ in range(4):
            miss = np.where(np.isnan(arr))[0]
            if not len(miss):
                break
            upd = arr.copy()
            for vi in miss:
                vals = arr[adj[vi]]
                vals = vals[~np.isnan(vals)]
                if len(vals):
                    upd[vi] = float(np.median(vals))
            arr[:] = upd

    ok_v = (~np.isnan(r_sk)) & (~np.isnan(r_sn))
    p_sk = center[None, :] + dirs * np.nan_to_num(r_sk, nan=0.08)[:, None]

    # Calvarial scalp boundary: above supraorbital rim frontally, above auricle laterally, down to superior nuchal line posteriorly
    y_norm = np.clip((p_sk[:, 1] + 0.045) / 0.140, 0.0, 1.0)
    z_floor = 1.606 * (1.0 - y_norm) + 1.564 * y_norm
    # Extra lateral clearance above external ear helix (|x| > 0.055, y in [-0.02, 0.045])
    ear_zone = (np.abs(p_sk[:, 0]) > 0.052) & (p_sk[:, 1] > -0.025) & (p_sk[:, 1] < 0.048)
    z_floor = np.where(ear_zone, np.maximum(z_floor, 1.610), z_floor)
    v_keep = ok_v & (p_sk[:, 2] >= z_floor) & ((r_sn - r_sk) >= 0.0022)

    f_mask = np.all(v_keep[faces], axis=1)
    if f_mask.sum() < 50:
        return None
    cand_faces = faces[f_mask]

    # Trim to largest connected face component and prune ear triangles (boundary degree > 1)
    for _ in range(3):
        if len(cand_faces) < 20:
            return None
        nf = len(cand_faces)
        # Connected components via shared vertices
        vr = cand_faces.ravel()
        fr = np.repeat(np.arange(nf), 3)
        g_fv = csr_matrix((np.ones(len(vr)), (fr, vr)), shape=(nf, n_v))
        g_ff = g_fv @ g_fv.T
        nc, flab = connected_components(g_ff, directed=False)
        if nc > 1:
            cnts = np.bincount(flab)
            cand_faces = cand_faces[flab == int(np.argmax(cnts))]
        # Prune vertices that belong to only 1 triangle in cand_faces (pinched ears)
        v_deg = np.bincount(cand_faces.ravel(), minlength=n_v)
        keep_f = np.all(v_deg[cand_faces] >= 2, axis=1)
        if keep_f.all():
            break
        cand_faces = cand_faces[keep_f]

    if len(cand_faces) < 50:
        return None

    # Smooth r_sk and r_sn gently within cap while preserving strict skull/skin bounds
    raw_sk = r_sk.copy()
    raw_sn = r_sn.copy()
    cap_v = np.zeros(n_v, dtype=bool)
    cap_v[cand_faces.ravel()] = True
    for _ in range(3):
        sk_new, sn_new = r_sk.copy(), r_sn.copy()
        for vi in np.where(cap_v)[0]:
            nb = [n for n in adj[vi] if cap_v[n]]
            if nb:
                sk_new[vi] = 0.5 * r_sk[vi] + 0.5 * float(np.mean(r_sk[nb]))
                sn_new[vi] = 0.5 * r_sn[vi] + 0.5 * float(np.mean(r_sn[nb]))
        r_sk = np.maximum(sk_new, raw_sk + 0.00010)
        r_sn = np.minimum(sn_new, raw_sn - 0.00018)

    gap = np.maximum(r_sn - r_sk, 0.0024)
    return {
        'dirs': dirs,
        'center': center,
        'cap_faces': cand_faces,
        'r_sk': r_sk,
        'r_sn': r_sn,
        'gap': gap,
    }


def main():
    raw_path = os.path.join(CACHE, 'head_face_raw.npz')
    if not os.path.exists(raw_path):
        raise FileNotFoundError(f'Missing {raw_path}; run extract_pod.py --pod head_face first.')
    raw = np.load(raw_path)

    neck_raw = None
    neck_raw_path = os.path.join(CACHE, 'neck_bp_raw.npz')
    if os.path.exists(neck_raw_path):
        try:
            neck_raw = np.load(neck_raw_path)
        except Exception as exc:
            print(f'[author_head_face] WARNING: could not load {neck_raw_path}: {exc}')

    neck_fill = None
    neck_fill_path = os.path.join(CACHE, 'neck_bp_filled.npz')
    if os.path.exists(neck_fill_path):
        try:
            neck_fill = np.load(neck_fill_path)
        except Exception as exc:
            print(f'[author_head_face] WARNING: could not load {neck_fill_path}: {exc}')

    arrays = {}
    meta_list = []
    authored_curves = {}

    def record_curve(sid, category, branch_pts, branch_radii, source='reviewed_clinical_profile'):
        splines = []
        for sp_i, (pts, rads) in enumerate(zip(branch_pts, branch_radii)):
            pts_a = np.asarray(pts, dtype=np.float64)
            r_a = np.asarray(rads, dtype=np.float64)
            splines.append({
                'splineIndex': sp_i,
                'pointsMasterMm': [[round(float(v) * 1000.0, 4) for v in p] for p in pts_a],
                'radiiMm': [round(float(r) * 1000.0, 4) for r in r_a],
            })
        authored_curves[sid] = {
            'id': sid,
            'category': category,
            'reviewedCalibreSource': source,
            'splines': splines,
        }

    def add(sid, name, category, V, F):
        arrays[f'{sid}__V'] = np.asarray(V, dtype=np.float32)
        arrays[f'{sid}__F'] = np.asarray(F, dtype=np.int32)
        arrays[f'{sid}__FL'] = np.zeros(len(F), dtype=np.uint8)
        meta_list.append({
            'id': sid, 'name': name, 'category': category, 'is_curve': False,
            'verts': int(len(V)), 'tris': int(len(F)), 'note': '',
        })
        print(f'[author_head_face] {sid:26s} ({category:12s}) V={len(V):5d} F={len(F):5d}')

    def get_cropped(sid, wt=True):
        if f'{sid}__V' not in raw.files:
            return None
        V0 = np.asarray(raw[f'{sid}__V'], dtype=np.float64)
        F0 = np.asarray(raw[f'{sid}__F'], dtype=np.int64)
        if len(F0) < 4:
            return None
        inside = (
            V0[:, 0].min() >= cat.X_MIN and V0[:, 0].max() <= cat.X_MAX
            and V0[:, 1].min() >= cat.Y_MIN and V0[:, 1].max() <= cat.Y_MAX
            and V0[:, 2].min() >= cat.Z_MIN and V0[:, 2].max() <= cat.Z_MAX
        )
        if inside:
            m = trimesh.Trimesh(V0, F0, process=True, validate=False)
            if wt:
                m = _ensure_positive_normals(m)
            return m
        V, F = crop_roi(V0, F0, wt, bounds_mod=cat)
        if V is None or len(F) < 4:
            return None
        m = trimesh.Trimesh(V, F, process=True, validate=False)
        if wt:
            m = _ensure_positive_normals(m)
        return m

    occ = get_cropped('occipital_bone', True)
    fro = get_cropped('frontal_bone', True)
    par_b_r = get_cropped('parietal_bone', True)
    par_b_l = get_cropped('parietal_bone_l', True)
    tem_b_r = get_cropped('temporal_bone', True)
    tem_b_l = get_cropped('temporal_bone_l', True)
    sph = get_cropped('sphenoid_bone', True)
    eth = get_cropped('ethmoid_bone', True)
    zyg_r = get_cropped('zygomatic_bone', True)
    zyg_l = get_cropped('zygomatic_bone_l', True)
    max_r = get_cropped('maxilla', True)
    max_l = get_cropped('maxilla_l', True)
    lac_r = get_cropped('lacrimal_bone', True)
    lac_l = get_cropped('lacrimal_bone_l', True)
    pal_r = get_cropped('palatine_bone', True)
    pal_l = get_cropped('palatine_bone_l', True)
    c1 = get_cropped('c1_atlas', True)
    c2 = get_cropped('c2_axis', True)
    c3 = get_cropped('c3_vert', True)
    skin_m = get_cropped('skin', False)

    # =========================================================================
    # SECTION A: Intracranial Dura, Subarachnoid CSF, Ventricles, Meninges & Clipped Brain
    # =========================================================================
    cr_r = get_cropped('brain_cerebrum_r', False)
    cr_l = get_cropped('brain_cerebrum_l', False)
    wm_r = get_cropped('brain_white_matter_r', True)
    wm_l = get_cropped('brain_white_matter_l', True)
    cb_r = get_cropped('cerebellum_r', False)
    cb_l = get_cropped('cerebellum_l', False)
    bs_m = get_cropped('brainstem', False)
    cc_m = get_cropped('corpus_callosum', True)
    tb_r = get_cropped('thalamus_basal_r', False)
    tb_l = get_cropped('thalamus_basal_l', False)
    lv_m = get_cropped('lateral_ventricles', False)
    tv_m = get_cropped('third_fourth_ventricle', False)
    falx_m = get_cropped('falx_cerebri', False)
    tent_m = get_cropped('tentorium_cerebelli', False)

    skull_vault = [m for m in (fro, par_b_r, par_b_l, occ, tem_b_r, tem_b_l, sph, eth) if m is not None]
    if skull_vault and cr_r is not None and cr_l is not None:
        h_icv = 0.00135
        lo_i = np.array([-0.088, -0.102, 1.520], dtype=np.float64)
        hi_i = np.array([0.088, 0.114, 1.720], dtype=np.float64)
        sh_i = tuple(np.ceil((hi_i - lo_i) / h_icv).astype(int) + 1)
        xi = lo_i[0] + (np.arange(sh_i[0]) + 0.5) * h_icv
        yi = lo_i[1] + (np.arange(sh_i[1]) + 0.5) * h_icv
        zi = lo_i[2] + (np.arange(sh_i[2]) + 0.5) * h_icv
        Xi, Yi, Zi = np.meshgrid(xi, yi, zi, indexing='ij')

        # Build leak-proof inner cranial vault radii via icosphere inner-table raycasting
        skull_comb = trimesh.util.concatenate(skull_vault)
        ico_i = trimesh.creation.icosphere(subdivisions=4, radius=1.0)
        dirs_i = np.asarray(ico_i.vertices, dtype=np.float64)
        faces_i = np.asarray(ico_i.faces, dtype=np.int64)
        ctr_i = np.array([0.0, 0.015, 1.618], dtype=np.float64)
        r_in = np.full(len(dirs_i), np.nan, dtype=np.float64)
        locs_i, ir_i, _ = skull_comb.ray.intersects_location(
            np.broadcast_to(ctr_i, (len(dirs_i), 3)).copy(), dirs_i, multiple_hits=True
        )
        if len(locs_i):
            dk_i = np.linalg.norm(locs_i - ctr_i[None, :], axis=1)
            for ri, dk in zip(ir_i, dk_i):
                if 0.032 <= dk <= 0.115:
                    if np.isnan(r_in[ri]) or dk < r_in[ri]:
                        r_in[ri] = dk
        adj_i = [set() for _ in range(len(dirs_i))]
        for f_i in faces_i:
            adj_i[f_i[0]].update((f_i[1], f_i[2]))
            adj_i[f_i[1]].update((f_i[0], f_i[2]))
            adj_i[f_i[2]].update((f_i[0], f_i[1]))
        adj_i = [list(s) for s in adj_i]
        for _ in range(8):
            miss = np.where(np.isnan(r_in))[0]
            if not len(miss):
                break
            upd = r_in.copy()
            for vi in miss:
                vals = r_in[adj_i[vi]]
                vals = vals[~np.isnan(vals)]
                if len(vals):
                    upd[vi] = float(np.median(vals))
            r_in[:] = upd

        # Smooth r_in lightly while staying strictly <= raw inner-table hit radius
        raw_r_in = r_in.copy()
        for _ in range(2):
            rn2 = r_in.copy()
            for vi in range(len(dirs_i)):
                rn2[vi] = 0.5 * r_in[vi] + 0.5 * float(np.mean(r_in[adj_i[vi]]))
            r_in = np.minimum(rn2, raw_r_in)

        # 1. Cranial dura mater (~1.5 mm watertight 1-component hollow shell with foramen magnum opening)
        p_d = ctr_i[None, :] + dirs_i * r_in[:, None]
        fm_v = (p_d[:, 2] <= 1.564) & (((p_d[:, 0] / 0.016) ** 2 + ((p_d[:, 1] - 0.028) / 0.019) ** 2) <= 1.0)
        cand_fd = faces_i[~np.any(fm_v[faces_i], axis=1)]
        for _ in range(3):
            v_deg = np.bincount(cand_fd.ravel(), minlength=len(dirs_i))
            kf = np.all(v_deg[cand_fd] >= 2, axis=1)
            if kf.all():
                break
            cand_fd = cand_fd[kf]
        r_dura_out = r_in - 0.00015
        r_dura_in = np.maximum(r_dura_out - 0.00150, 0.025)
        m_dura = _build_stitched_shell(dirs_i, ctr_i, cand_fd, r_dura_in, r_dura_out)
        Vdu, Fdu = simplify_cap_watertight(
            np.asarray(m_dura.vertices, np.float64), np.asarray(m_dura.faces, np.int64),
            cat.MAX_TRIS_OVERRIDE.get('cranial_dura', 10200), require_wt=True, cat='meninges', allow_remesh=False, sid='cranial_dura',
        )
        add('cranial_dura', 'Cranial dura mater', 'meninges', Vdu, Fdu)

        # Build volumetric intracranial region strictly inside cranial_dura inner wall
        dv = np.stack([Xi - ctr_i[0], Yi - ctr_i[1], Zi - ctr_i[2]], axis=-1)
        rn = np.linalg.norm(dv, axis=-1)
        g_hull = np.zeros(sh_i, dtype=bool)
        cand = rn <= (float(np.nanmax(r_in)) + 0.002)
        u_vec = dv[cand] / np.maximum(rn[cand, None], 1e-8)
        dk_tree, idx_tree = cKDTree(dirs_i).query(u_vec, k=3)
        w_tree = 1.0 / np.maximum(dk_tree, 1e-5)
        r_est = (w_tree * r_in[idx_tree]).sum(axis=1) / w_tree.sum(axis=1)
        g_hull[cand] = rn[cand] <= (r_est - 0.00175)

        g_skull = np.zeros(sh_i, dtype=bool)
        for sm in skull_vault:
            g_skull |= _rasterize_surface_only(sm, lo_i, sh_i, h_icv, n_s=110000)
        g_skull = binary_closing(g_skull, iterations=1)

        g_icv = _largest_bool_component(binary_fill_holes(g_hull & ~g_skull & (Zi >= 1.546)))
        d_in = distance_transform_edt(g_icv) * h_icv

        # Brainstem (1-component watertight)
        g_bs = np.zeros(sh_i, dtype=bool)
        if bs_m is not None:
            g_bs = _rasterize(bs_m, lo_i, sh_i, h_icv, n_s=70000)
            g_bs = _largest_bool_component(binary_fill_holes(binary_closing(g_bs, iterations=2)))
            m_bs = _mc_to_mesh(gaussian_filter(np.pad(g_bs, 2).astype(np.float32), sigma=0.75), lo_i, h_icv, pad=2, level=0.5, keep_multi=False)
            Vbs, Fbs = simplify_cap_watertight(
                np.asarray(m_bs.vertices, np.float64), np.asarray(m_bs.faces, np.int64),
                cat.MAX_TRIS_OVERRIDE.get('brainstem', 6000), require_wt=True, cat='brain', sid='brainstem',
            )
            add('brainstem', 'Brainstem (midbrain, pons, medulla)', 'brain', Vbs, Fbs)

        # 2. Falx cerebri (clean 1-component watertight falx clipped strictly inside dura inner wall)
        g_falx = np.zeros(sh_i, dtype=bool)
        if falx_m is not None:
            g_fx_seed = _rasterize_surface_only(falx_m, lo_i, sh_i, h_icv, n_s=110000) & g_icv
            d_fx = distance_transform_edt(~g_fx_seed) * h_icv
            g_falx = _largest_bool_component((d_fx <= 0.00080) & g_icv)
            if g_falx.sum() > 24:
                m_fx = _mc_to_mesh(gaussian_filter(np.pad(g_falx, 2).astype(np.float32), sigma=0.55), lo_i, h_icv, pad=2, level=0.38, keep_multi=False)
                Vfx, Ffx = simplify_cap_watertight(
                    np.asarray(m_fx.vertices, np.float64), np.asarray(m_fx.faces, np.int64),
                    cat.MAX_TRIS_OVERRIDE.get('falx_cerebri', 2800), require_wt=True, cat='meninges', allow_remesh=False, sid='falx_cerebri',
                )
                add('falx_cerebri', 'Falx cerebri', 'meninges', Vfx, Ffx)

        # 3. Tentorium cerebelli (1-component watertight sheet bridged cleanly across posterior midline incisura)
        g_tent = np.zeros(sh_i, dtype=bool)
        if tent_m is not None:
            g_tt_seed = _rasterize_surface_only(tent_m, lo_i, sh_i, h_icv, n_s=110000) & g_icv
            post_bridge = (np.abs(Xi) <= 0.005) & (Yi >= 0.024) & (Yi <= 0.095) & (Zi >= 1.584) & (Zi <= 1.628)
            g_tt_seed |= post_bridge & binary_dilation(g_tt_seed, iterations=2)
            g_tt_seed = _largest_bool_component(binary_closing(g_tt_seed, iterations=1))
            d_tt = distance_transform_edt(~g_tt_seed) * h_icv
            g_tent = _largest_bool_component((d_tt <= 0.00080) & g_icv)
            if g_tent.sum() > 24:
                m_tt = _mc_to_mesh(gaussian_filter(np.pad(g_tent, 2).astype(np.float32), sigma=0.55), lo_i, h_icv, pad=2, level=0.38, keep_multi=False)
                Vtt, Ftt = simplify_cap_watertight(
                    np.asarray(m_tt.vertices, np.float64), np.asarray(m_tt.faces, np.int64),
                    cat.MAX_TRIS_OVERRIDE.get('tentorium_cerebelli', 3400), require_wt=True, cat='meninges', allow_remesh=False, sid='tentorium_cerebelli',
                )
                add('tentorium_cerebelli', 'Tentorium cerebelli', 'meninges', Vtt, Ftt)

        # 4. Clipped cerebrum, white matter & cerebellum (zero skull/dura piercing, clean falx & tentorium separation)
        g_cr_clip = np.zeros(sh_i, dtype=bool)
        for sid_c, name_c, m_c, x_mask in (
            ('brain_cerebrum_r', 'Cerebral hemisphere (R)', cr_r, Xi <= -0.0012),
            ('brain_cerebrum_l', 'Cerebral hemisphere (L)', cr_l, Xi >= +0.0012),
        ):
            if m_c is not None:
                gc = _rasterize(m_c, lo_i, sh_i, h_icv, n_s=110000) & (d_in >= 0.0011) & x_mask
                gc = _largest_bool_component(binary_fill_holes(binary_closing(gc, iterations=1)))
                g_cr_clip |= gc
                mc = _mc_to_mesh(gaussian_filter(np.pad(gc, 2).astype(np.float32), sigma=0.70), lo_i, h_icv, pad=2, level=0.5, keep_multi=False)
                Vc, Fc = simplify_cap_watertight(
                    np.asarray(mc.vertices, np.float64), np.asarray(mc.faces, np.int64),
                    cat.MAX_TRIS_OVERRIDE.get(sid_c, 14000), require_wt=True, cat='brain', sid=sid_c,
                )
                add(sid_c, name_c, 'brain', Vc, Fc)

        for sid_w, name_w, m_w, x_mask in (
            ('brain_white_matter_r', 'Cerebral white matter (R)', wm_r, Xi <= -0.0016),
            ('brain_white_matter_l', 'Cerebral white matter (L)', wm_l, Xi >= +0.0016),
        ):
            if m_w is not None:
                gw = _rasterize(m_w, lo_i, sh_i, h_icv, n_s=100000) & (d_in >= 0.0022) & x_mask
                gw = _largest_bool_component(binary_fill_holes(binary_closing(gw, iterations=2)))
                mw = _mc_to_mesh(gaussian_filter(np.pad(gw, 2).astype(np.float32), sigma=0.70), lo_i, h_icv, pad=2, level=0.5, keep_multi=False)
                max_tw = cat.MAX_TRIS_OVERRIDE.get(sid_w, 9000)
                if len(mw.faces) > int(max_tw * 1.25):
                    gw_c = _largest_bool_component(gw[::2, ::2, ::2])
                    lo_wc = lo_i + 0.5 * h_icv
                    mw = _mc_to_mesh(gaussian_filter(np.pad(gw_c, 2).astype(np.float32), sigma=0.70), lo_wc, h_icv * 2.0, pad=2, level=0.5, keep_multi=False)
                Vw, Fw = simplify_cap_watertight(
                    np.asarray(mw.vertices, np.float64), np.asarray(mw.faces, np.int64),
                    max_tw, require_wt=True, cat='brain', sid=sid_w,
                )
                add(sid_w, name_w, 'brain', Vw, Fw)

        g_cb_clip = np.zeros(sh_i, dtype=bool)
        for sid_b, name_b, m_b, x_mask in (
            ('cerebellum_r', 'Cerebellum (R)', cb_r, Xi <= -0.0002),
            ('cerebellum_l', 'Cerebellum (L)', cb_l, Xi >= +0.0002),
        ):
            if m_b is not None:
                gb = _rasterize(m_b, lo_i, sh_i, h_icv, n_s=90000) & (d_in >= 0.0011) & ~g_tent & x_mask
                gb = _largest_bool_component(binary_fill_holes(binary_closing(gb, iterations=2)))
                g_cb_clip |= gb
                mb = _mc_to_mesh(gaussian_filter(np.pad(gb, 2).astype(np.float32), sigma=0.70), lo_i, h_icv, pad=2, level=0.5, keep_multi=False)
                Vb, Fb = simplify_cap_watertight(
                    np.asarray(mb.vertices, np.float64), np.asarray(mb.faces, np.int64),
                    cat.MAX_TRIS_OVERRIDE.get(sid_b, 7000), require_wt=True, cat='brain', sid=sid_b,
                )
                add(sid_b, name_b, 'brain', Vb, Fb)

        # 5. Deep gray nuclei / thalamus / hippocampus (guaranteed 1-component watertight)
        for sid_t, name_t, m_t in (
            ('thalamus_basal_r', 'Thalamus & basal ganglia (R)', tb_r),
            ('thalamus_basal_l', 'Thalamus & basal ganglia (L)', tb_l),
        ):
            if m_t is not None:
                gt = _rasterize(m_t, lo_i, sh_i, h_icv, n_s=65000) & (d_in >= 0.0014)
                gt = _largest_bool_component(binary_fill_holes(binary_closing(gt, iterations=2)))
                mt = _mc_to_mesh(gaussian_filter(np.pad(gt, 2).astype(np.float32), sigma=0.70), lo_i, h_icv, pad=2, level=0.5, keep_multi=False)
                Vt, Ft = simplify_cap_watertight(
                    np.asarray(mt.vertices, np.float64), np.asarray(mt.faces, np.int64),
                    cat.MAX_TRIS_OVERRIDE.get(sid_t, 4200), require_wt=True, cat='brain', sid=sid_t,
                )
                add(sid_t, name_t, 'brain', Vt, Ft)

        # 6. Lateral ventricles & Third/Fourth ventricles (guaranteed 1-component watertight positive volume)
        if lv_m is not None:
            glv = _rasterize(lv_m, lo_i, sh_i, h_icv, n_s=65000)
            monro = (np.abs(Xi) <= 0.0055) & (Yi >= -0.014) & (Yi <= -0.002) & (Zi >= 1.618) & (Zi <= 1.630)
            glv = _largest_bool_component(binary_fill_holes(binary_closing(glv | monro, iterations=1)))
            mlv = _mc_to_mesh(gaussian_filter(np.pad(glv, 2).astype(np.float32), sigma=0.65), lo_i, h_icv, pad=2, level=0.5, keep_multi=False)
            Vlv, Flv = simplify_cap_watertight(
                np.asarray(mlv.vertices, np.float64), np.asarray(mlv.faces, np.int64),
                cat.MAX_TRIS_OVERRIDE.get('lateral_ventricles', 3800), require_wt=True, cat='fluid_viscus', sid='lateral_ventricles',
            )
            add('lateral_ventricles', 'Lateral ventricles', 'fluid_viscus', Vlv, Flv)

        if tv_m is not None:
            gtv = _rasterize(tv_m, lo_i, sh_i, h_icv, n_s=55000)
            aqueduct = (np.abs(Xi) <= 0.0030) & (Yi >= 0.007) & (Yi <= 0.025) & (Zi >= 1.594) & (Zi <= 1.622)
            gtv = _largest_bool_component(binary_fill_holes(binary_closing(gtv | (aqueduct & binary_dilation(gtv, iterations=2)), iterations=1)))
            mtv = _mc_to_mesh(gaussian_filter(np.pad(gtv, 2).astype(np.float32), sigma=0.65), lo_i, h_icv, pad=2, level=0.5, keep_multi=False)
            Vtv, Ftv = simplify_cap_watertight(
                np.asarray(mtv.vertices, np.float64), np.asarray(mtv.faces, np.int64),
                cat.MAX_TRIS_OVERRIDE.get('third_fourth_ventricle', 3200), require_wt=True, cat='fluid_viscus', sid='third_fourth_ventricle',
            )
            add('third_fourth_ventricle', 'Third & fourth ventricles', 'fluid_viscus', Vtv, Ftv)

        # 7. Subarachnoid CSF envelope filling space between brain surface and cranial_dura inner wall
        g_cc = _rasterize(cc_m, lo_i, sh_i, h_icv, n_s=40000) if cc_m is not None else np.zeros(sh_i, dtype=bool)
        g_brain_all = g_cr_clip | g_cb_clip | g_bs | g_cc | g_falx | g_tent
        g_csf = _largest_bool_component(g_icv & (Zi >= 1.548) & ~g_brain_all)
        if g_csf.sum() > 24:
            mcsf = _mc_to_mesh(gaussian_filter(np.pad(g_csf, 2).astype(np.float32), sigma=0.75), lo_i, h_icv, pad=2, level=0.5, keep_multi=False)
            Vcsf, Fcsf = simplify_cap_watertight(
                np.asarray(mcsf.vertices, np.float64), np.asarray(mcsf.faces, np.int64),
                cat.MAX_TRIS_OVERRIDE.get('csf_subarachnoid', 8000), require_wt=True, cat='fluid_viscus', allow_remesh=False, sid='csf_subarachnoid',
            )
            add('csf_subarachnoid', 'Subarachnoid CSF space', 'fluid_viscus', Vcsf, Fcsf)

    # =========================================================================
    # SECTION B: Calvarial Scalp Continuity Layers (nested cleanly between skull outer & skin)
    # =========================================================================
    scalp_cap = _compute_scalp_cap([fro, par_b_r, par_b_l, occ, tem_b_r, tem_b_l], skin_m)
    if scalp_cap is not None:
        r_sk = scalp_cap['r_sk']
        r_sn = scalp_cap['r_sn']
        gap = scalp_cap['gap']
        dirs = scalp_cap['dirs']
        ctr_s = scalp_cap['center']
        cf = scalp_cap['cap_faces']

        # Strictly ordered radial layers fitting even inside the 3.7 mm vertex gap with non-zero spacing
        # Note: clamp upper outer radius strictly <= r_sn - 0.00018 to prevent any bulge outside skin
        scalp_specs = (
            ('pericranium', 'Pericranium (calvarial periosteum)', 'fascia',
             r_sk + 0.04 * gap, r_sk + 0.22 * gap),
            ('loose_areolar_scalp', 'Loose areolar tissue of scalp (subgaleal)', 'fascia',
             r_sk + 0.26 * gap, r_sk + 0.44 * gap),
            ('epicranial_aponeurosis', 'Epicranial aponeurosis (galea)', 'fascia',
             r_sk + 0.48 * gap, r_sk + 0.68 * gap),
            ('scalp_subcutis', 'Scalp dense subcutis (fibrofatty)', 'fat',
             r_sk + 0.72 * gap, np.minimum(r_sn - 0.00018, np.maximum(r_sk + 0.72 * gap + 0.00055, r_sk + 0.94 * gap))),
        )
        for sid_sc, name_sc, cat_sc, r_in, r_out in scalp_specs:
            r_in_c = np.maximum(r_in, r_sk + 0.00008)
            r_out_c = np.minimum(np.maximum(r_out, r_in_c + 0.00042), r_sn - 0.00015)
            r_in_c = np.minimum(r_in_c, r_out_c - 0.00038)
            ms = _build_stitched_shell(dirs, ctr_s, cf, r_in_c, r_out_c)
            Vs, Fs = simplify_cap_watertight(
                np.asarray(ms.vertices, np.float64), np.asarray(ms.faces, np.int64),
                cat.MAX_TRIS_OVERRIDE.get(sid_sc, 2400),
                require_wt=True, cat=cat_sc, allow_remesh=False, sid=sid_sc,
            )
            add(sid_sc, name_sc, cat_sc, Vs, Fs)

    # =========================================================================
    # SECTION C: Bilateral Orbits (multi-part eye solids/shells & retrobulbar fat)
    # =========================================================================
    def _author_eye_solid(sid_s, name_s, cat_s, h_s=0.00050, n_s=60000, default_t=900):
        m_raw = get_cropped(sid_s, False)
        if m_raw is None:
            return None
        vs = np.asarray(m_raw.vertices)
        lo_s = vs.min(0) - 0.0025
        hi_s = vs.max(0) + 0.0025
        sh_s = tuple(np.ceil((hi_s - lo_s) / h_s).astype(int) + 1)
        gs = _largest_bool_component(binary_fill_holes(_rasterize(m_raw, lo_s, sh_s, h_s, n_s=n_s)))
        if gs.sum() < 12:
            return None
        ms = _mc_to_mesh(gaussian_filter(np.pad(gs, 2).astype(np.float32), sigma=0.68), lo_s, h_s, pad=2, level=0.5, keep_multi=False)
        Vs, Fs = simplify_cap_watertight(
            np.asarray(ms.vertices, np.float64), np.asarray(ms.faces, np.int64),
            cat.MAX_TRIS_OVERRIDE.get(sid_s, default_t), require_wt=True, cat=cat_s, sid=sid_s,
        )
        add(sid_s, name_s, cat_s, Vs, Fs)
        return trimesh.Trimesh(Vs, Fs, process=False)

    def _author_eye_shell(sid_h, name_h, cat_h='eye', h_h=0.00042, n_s=90000, dil_iter=1, level=0.45, default_t=900):
        m_raw = get_cropped(sid_h, False)
        if m_raw is None:
            return None
        vh = np.asarray(m_raw.vertices)
        lo_h = vh.min(0) - 0.0025
        hi_h = vh.max(0) + 0.0025
        sh_h = tuple(np.ceil((hi_h - lo_h) / h_h).astype(int) + 1)
        gh = _rasterize_surface_only(m_raw, lo_h, sh_h, h_h, n_s=n_s)
        gh = binary_closing(gh, iterations=1)
        if dil_iter > 0:
            gh = binary_dilation(gh, iterations=dil_iter)
        gh = _largest_bool_component(gh)
        if gh.sum() < 12:
            return None
        mh = _mc_to_mesh(gaussian_filter(np.pad(gh, 2).astype(np.float32), sigma=0.60), lo_h, h_h, pad=2, level=level, keep_multi=False)
        Vh, Fh = simplify_cap_watertight(
            np.asarray(mh.vertices, np.float64), np.asarray(mh.faces, np.int64),
            cat.MAX_TRIS_OVERRIDE.get(sid_h, default_t), require_wt=True, cat=cat_h, sid=sid_h,
        )
        add(sid_h, name_h, cat_h, Vh, Fh)
        return trimesh.Trimesh(Vh, Fh, process=False)

    orb_bones = [m for m in (fro, sph, eth, zyg_r, zyg_l, max_r, max_l, lac_r, lac_l, pal_r, pal_l) if m is not None]
    for side, sx, sfx, tag in (('r', -1.0, '_r', '(R)'), ('l', 1.0, '_l', '(L)')):
        eye_wt = _author_eye_solid(f'eyeball{sfx}', f'Vitreous body / globe {tag}', 'eye', h_s=0.00055, n_s=60000, default_t=900)
        _author_eye_solid(f'lens{sfx}', f'Lens {tag}', 'eye', h_s=0.00042, n_s=45000, default_t=600)
        _author_eye_solid(f'anterior_chamber{sfx}', f'Anterior chamber {tag}', 'fluid_viscus', h_s=0.00042, n_s=45000, default_t=550)
        sclera_wt = _author_eye_shell(f'sclera{sfx}', f'Sclera {tag}', 'eye', h_h=0.00042, n_s=90000, dil_iter=1, level=0.46, default_t=1100)
        cornea_wt = _author_eye_shell(f'cornea{sfx}', f'Cornea {tag}', 'eye', h_h=0.00040, n_s=70000, dil_iter=1, level=0.45, default_t=750)
        _author_eye_shell(f'iris{sfx}', f'Iris {tag}', 'eye', h_h=0.00038, n_s=70000, dil_iter=1, level=0.44, default_t=900)
        _author_eye_shell(f'retina{sfx}', f'Retina & posterior cup {tag}', 'eye', h_h=0.00042, n_s=80000, dil_iter=1, level=0.46, default_t=850)

        fat_ref = sclera_wt if sclera_wt is not None else eye_wt
        if fat_ref is not None and orb_bones:
            ce = np.asarray(fat_ref.vertices).mean(0)
            ho = 0.00095
            lo_o = np.array([min(ce[0] - 0.024, sx * 0.008) - 0.003, min(ce[1] - 0.010, -0.074), 1.568], dtype=np.float64)
            hi_o = np.array([max(ce[0] + 0.024, sx * 0.008) + 0.003, -0.022, 1.622], dtype=np.float64)
            sh_o = tuple(np.ceil((hi_o - lo_o) / ho).astype(int) + 1)
            xo = lo_o[0] + (np.arange(sh_o[0]) + 0.5) * ho
            yo = lo_o[1] + (np.arange(sh_o[1]) + 0.5) * ho
            zo = lo_o[2] + (np.arange(sh_o[2]) + 0.5) * ho
            Xo, Yo, Zo = np.meshgrid(xo, yo, zo, indexing='ij')

            y_apex = -0.025
            y_ant = float(ce[1] + 0.002)
            t_cone = np.clip((y_apex - Yo) / max(0.015, y_apex - y_ant), 0.0, 1.0)
            xc_o = sx * 0.015 * (1.0 - t_cone) + ce[0] * t_cone
            zc_o = 1.594 * (1.0 - t_cone) + ce[2] * t_cone
            rad_o = 0.0052 + 0.0145 * t_cone
            g_fat = (
                (((Xo - xc_o) ** 2 + (Zo - zc_o) ** 2) <= rad_o ** 2)
                & (Yo >= y_ant)
                & (Yo <= y_apex - 0.001)
            )

            block_o = np.zeros(sh_o, dtype=bool)
            for bm in orb_bones:
                block_o |= binary_dilation(_rasterize(bm, lo_o, sh_o, ho, n_s=45000), iterations=1)
            for ew in (eye_wt, sclera_wt, cornea_wt):
                if ew is not None:
                    block_o |= binary_dilation(_rasterize(ew, lo_o, sh_o, ho, n_s=45000), iterations=2)
            for sid_o in (
                f'optic_nerve{sfx}',
                f'sup_rectus{sfx}', f'inf_rectus{sfx}', f'med_rectus{sfx}', f'lat_rectus{sfx}',
                f'sup_oblique{sfx}', f'inf_oblique{sfx}', f'levator_palpebrae{sfx}',
                f'common_tendinous_ring{sfx}', f'lacrimal_gland{sfx}',
                f'ophthalmic_a{sfx}', f'sup_ophthalmic_v{sfx}', f'inf_ophthalmic_v{sfx}',
            ):
                om = get_cropped(sid_o, False)
                if om is not None:
                    block_o |= binary_dilation(_rasterize(om, lo_o, sh_o, ho, n_s=35000), iterations=1)

            g_fat = _largest_bool_component(binary_fill_holes(binary_closing(g_fat & ~block_o, iterations=1)))
            if g_fat.sum() > 24:
                mf = _mc_to_mesh(gaussian_filter(np.pad(g_fat, 2).astype(np.float32), sigma=0.75), lo_o, ho, pad=2, level=0.5, keep_multi=False)
                Vf, Ff = simplify_cap_watertight(
                    np.asarray(mf.vertices, np.float64), np.asarray(mf.faces, np.int64),
                    cat.MAX_TRIS_OVERRIDE.get(f'orbital_fat{sfx}', 1600), require_wt=True, cat='fat', sid=f'orbital_fat{sfx}',
                )
                add(f'orbital_fat{sfx}', f'Orbital retrobulbar fat {tag}', 'fat', Vf, Ff)

    # =========================================================================
    # SECTION D: Bilateral Extracranial Soft Tissue, Suboccipital GON Window, Fasciae & TMJ
    # =========================================================================
    skin_v = np.asarray(skin_m.vertices, dtype=np.float64) if skin_m is not None else None
    neck_skin_v = (
        neck_raw['skin__V'].astype(np.float64)
        if (neck_raw is not None and 'skin__V' in neck_raw.files)
        else None
    )
    comb_skin_v = np.vstack([skin_v, neck_skin_v]) if (skin_v is not None and neck_skin_v is not None) else skin_v

    def skin_y_post(x, z):
        if skin_v is None:
            return 0.068
        sub = skin_v[(np.abs(skin_v[:, 0] - x) < 0.012) & (np.abs(skin_v[:, 2] - z) < 0.012) & (skin_v[:, 1] > 0.02)]
        if len(sub) >= 3:
            return float(np.percentile(sub[:, 1], 60))
        sub2 = skin_v[(np.abs(skin_v[:, 2] - z) < 0.020) & (skin_v[:, 1] > 0.02)]
        return float(np.percentile(sub2[:, 1], 55)) if len(sub2) else 0.068

    def skin_y_trap(x, z):
        if comb_skin_v is None:
            return skin_y_post(x, z)
        sub = comb_skin_v[(np.abs(comb_skin_v[:, 0] - x) < 0.012) & (np.abs(comb_skin_v[:, 2] - z) < 0.012) & (comb_skin_v[:, 1] > 0.02)]
        if len(sub) >= 3:
            return float(np.percentile(sub[:, 1], 65))
        return skin_y_post(x, z)

    for side, sx, sfx, tag in (('r', -1.0, '', '(R)'), ('l', 1.0, '_l', '(L)')):
        oic = get_cropped(f'obliquus_inf_cap{sfx}', True)
        spl = get_cropped(f'splenius_cap{sfx}', True)
        scol = get_cropped(f'semispinalis_colli{sfx}', True)
        rcpm = get_cropped(f'rectus_cap_post_maj{sfx}', True)
        scm = get_cropped(f'scm{sfx}', True)
        par = get_cropped(f'parotid_gland{sfx}', True)
        mas = get_cropped(f'masseter_sup{sfx}', True)
        tem = get_cropped(f'temporalis{sfx}', True)
        occm = get_cropped(f'occipitalis{sfx}', True)

        # 1. Suboccipital intermuscular fascia (0.55 mm watertight plane)
        sub_fasc_mesh = None
        if oic is not None:
            v_oic = np.asarray(oic.vertices)
            v_scol = np.asarray(scol.vertices) if scol is not None else v_oic
            v_c2 = np.asarray(c2.vertices) if c2 is not None else v_oic
            v_rc = np.asarray(rcpm.vertices) if rcpm is not None else v_oic

            nz_f, nx_f = 24, 22
            zf_arr = np.linspace(1.482, 1.552, nz_f)
            xf_arr = np.sort(sx * np.linspace(0.004, 0.042, nx_f))
            xg, zg = np.meshgrid(xf_arr, zf_arr, indexing='ij')
            yg = np.zeros_like(xg)

            deep_pts = np.vstack([v_oic, v_scol, v_c2, v_rc])
            for ix in range(nx_f):
                for iz in range(nz_f):
                    xv = xg[ix, iz]
                    zv = zg[ix, iz]
                    loc = deep_pts[(np.abs(deep_pts[:, 0] - xv) < 0.008) & (np.abs(deep_pts[:, 2] - zv) < 0.010)]
                    if len(loc) >= 3:
                        yd = float(np.percentile(loc[:, 1], 92)) + 0.0011
                    else:
                        yd = 0.0498 - 0.10 * (zv - 1.525)
                    ys_lim = skin_y_post(xv, zv) - 0.0125
                    yg[ix, iz] = min(yd, ys_lim)
            yg = gaussian_filter(yg, sigma=(0.9, 0.9))

            V_sf = np.column_stack([xg.ravel(), yg.ravel(), zg.ravel()])
            F_sf = []
            for ix in range(nx_f - 1):
                for iz in range(nz_f - 1):
                    a = ix * nz_f + iz
                    b = (ix + 1) * nz_f + iz
                    c = a + 1
                    d = b + 1
                    F_sf += [[a, b, d], [a, d, c]]
            m_sf_open = trimesh.Trimesh(V_sf, np.asarray(F_sf, dtype=np.int64), process=True, validate=False)
            m_sf = _extrude_open_component(m_sf_open, thickness=0.00055, smooth_iters=2)
            sid_sf = f'suboccipital_fascia{sfx}'
            if m_sf is None or not m_sf.is_watertight:
                Vsf, Fsf = extract_submesh_and_extrude(
                    m_sf_open, lambda fc, fn: np.ones(len(fc), dtype=bool),
                    offset=0.0, thickness=0.00055,
                    target_tris=cat.MAX_TRIS_OVERRIDE.get(sid_sf, 1300),
                    smooth_iters=2, keep_multi=False, sid=sid_sf,
                )
            else:
                Vsf, Fsf = simplify_cap_watertight(
                    np.asarray(m_sf.vertices, np.float64), np.asarray(m_sf.faces, np.int64),
                    cat.MAX_TRIS_OVERRIDE.get(sid_sf, 1300),
                    require_wt=True, cat='fascia', allow_remesh=False, sid=sid_sf,
                )
            sub_fasc_mesh = trimesh.Trimesh(Vsf, Fsf, process=False)
            add(sid_sf, f'Suboccipital intermuscular fascia {tag}', 'fascia', Vsf, Fsf)

        # 2. Semispinalis capitis
        semisp_mesh = None
        if oic is not None and occ is not None:
            x_a, x_b = sx * 0.044, sx * 0.003
            x_lo, x_hi = min(x_a, x_b), max(x_a, x_b)
            h = 0.0013
            lo = np.array([x_lo, 0.032, 1.426], dtype=np.float64)
            hi = np.array([x_hi, 0.088, 1.560], dtype=np.float64)
            sh = tuple(np.ceil((hi - lo) / h).astype(int) + 1)
            xs = lo[0] + (np.arange(sh[0]) + 0.5) * h
            ys = lo[1] + (np.arange(sh[1]) + 0.5) * h
            zs = lo[2] + (np.arange(sh[2]) + 0.5) * h
            X, Y, Z = np.meshgrid(xs, ys, zs, indexing='ij')

            Y_skin = np.zeros((sh[0], sh[2]), dtype=np.float64)
            Y_fasc = np.zeros((sh[0], sh[2]), dtype=np.float64)
            for ix, xv in enumerate(xs):
                for iz, zv in enumerate(zs):
                    Y_skin[ix, iz] = skin_y_post(xv, zv)
                    if sub_fasc_mesh is not None and 1.482 <= zv <= 1.552 and min(sx * 0.004, sx * 0.042) <= xv <= max(sx * 0.004, sx * 0.042):
                        sub_f = sub_fasc_mesh.vertices[
                            (np.abs(sub_fasc_mesh.vertices[:, 0] - xv) < 0.0045)
                            & (np.abs(sub_fasc_mesh.vertices[:, 2] - zv) < 0.0055)
                        ]
                        Y_fasc[ix, iz] = (float(sub_f[:, 1].max()) + 0.0008) if len(sub_f) else 0.0508
                    else:
                        Y_fasc[ix, iz] = Y_skin[ix, iz] - 0.0135

            Y_skin_3 = Y_skin[:, None, :]
            Y_fasc_3 = Y_fasc[:, None, :]
            y_back_semi = Y_skin_3 - 0.0084
            y_front_semi = np.minimum(Y_fasc_3 + 0.0005, y_back_semi - 0.0046)
            xc_s = sx * (0.0195 - 0.0015 * np.clip((Z - 1.44) / 0.11, 0.0, 1.0))
            rx_s = 0.0175 - 0.0020 * np.clip((Z - 1.50) / 0.06, 0.0, 1.0)
            ymid_s = 0.5 * (y_front_semi + y_back_semi)
            ry_s = np.maximum(0.5 * (y_back_semi - y_front_semi), 0.0024)

            g_sc = (
                (((X - xc_s) / rx_s) ** 2 + ((Y - ymid_s) / ry_s) ** 2 <= 1.0)
                & (Z >= lo[2] + 0.002)
                & (Z <= hi[2] - 0.002)
                & (Y <= y_back_semi)
            )
            block = np.zeros(sh, dtype=bool)
            for bm in (occ, c1, c2, c3, oic, scol, rcpm, sub_fasc_mesh):
                if bm is not None:
                    gb = _rasterize(bm, lo, sh, h, 65000) if bm is not sub_fasc_mesh else _rasterize_surface_only(bm, lo, sh, h, 65000)
                    block |= binary_dilation(gb, iterations=1)
            g_sc = _largest_bool_component(binary_fill_holes(binary_closing(g_sc & ~block, iterations=1)))
            if g_sc.sum() > 24:
                msc = _mc_to_mesh(gaussian_filter(np.pad(g_sc, 2).astype(np.float32), sigma=0.85), lo, h, pad=2, level=0.5, keep_multi=False)
                sid_sc = f'semispinalis_cap{sfx}'
                Vsc, Fsc = simplify_cap_watertight(
                    np.asarray(msc.vertices, np.float64), np.asarray(msc.faces, np.int64),
                    cat.MAX_TRIS_OVERRIDE.get(sid_sc, 1900),
                    require_wt=True, cat='muscle', sid=sid_sc,
                )
                semisp_mesh = trimesh.Trimesh(Vsc, Fsc, process=False)
                add(sid_sc, f'Semispinalis capitis {tag}', 'muscle', Vsc, Fsc)

        # 3. Upper Descending Trapezius extending neck_bp seamlessly to superior nuchal line
        if skin_m is not None and occ is not None:
            h_t = 0.0013
            xt_a, xt_b = sx * 0.072, sx * 0.002
            lo_t = np.array([min(xt_a, xt_b), 0.045, 1.406], dtype=np.float64)
            hi_t = np.array([max(xt_a, xt_b), 0.108, 1.568], dtype=np.float64)
            sh_t = tuple(np.ceil((hi_t - lo_t) / h_t).astype(int) + 1)
            xt = lo_t[0] + (np.arange(sh_t[0]) + 0.5) * h_t
            yt = lo_t[1] + (np.arange(sh_t[1]) + 0.5) * h_t
            zt = lo_t[2] + (np.arange(sh_t[2]) + 0.5) * h_t
            Xt, Yt, Zt = np.meshgrid(xt, yt, zt, indexing='ij')

            Y_sk_t = np.zeros((sh_t[0], sh_t[2]), dtype=np.float64)
            for ix, xv in enumerate(xt):
                for iz, zv in enumerate(zt):
                    Y_sk_t[ix, iz] = skin_y_trap(xv, zv)
            Y_sk_t = gaussian_filter(Y_sk_t, sigma=1.0)
            Y_sk_3 = Y_sk_t[:, None, :]

            tz_t = np.clip((Zt - 1.408) / (1.564 - 1.408), 0.0, 1.0)
            abs_lat = 0.058 - 0.024 * tz_t
            seam_ramp = np.clip((1.428 - Zt) / 0.018, 0.0, 1.0)
            g_trap = (
                (sx * Xt <= abs_lat)
                & (sx * Xt >= 0.0020)
                & (Yt >= Y_sk_3 - (0.0072 + 0.0045 * seam_ramp))
                & (Yt <= Y_sk_3 - 0.0018)
                & (Zt >= 1.408)
                & (Zt <= 1.562)
            )
            g_ntd = np.zeros(sh_t, dtype=bool)
            ntd_key = f'trapezius_desc{sfx}__V' if f'trapezius_desc{sfx}__V' in (neck_fill.files if neck_fill is not None else []) else 'trapezius_desc__V'
            if neck_fill is not None and ntd_key in neck_fill.files:
                v_ntd = neck_fill[ntd_key].astype(np.float64)
                f_ntd = neck_fill[ntd_key.replace('__V', '__F')].astype(np.int64)
                m_ntd = trimesh.Trimesh(v_ntd, f_ntd, process=True, validate=False)
                g_ntd = binary_dilation(_rasterize(m_ntd, lo_t, sh_t, h_t, 50000), iterations=1) & (Zt >= 1.408) & (Zt <= 1.420) & (sx * Xt >= 0.0020)
                g_trap |= g_ntd

            block_t = np.zeros(sh_t, dtype=bool)
            for bm in (occ, semisp_mesh, spl, c2, c3):
                if bm is not None:
                    block_t |= binary_dilation(_rasterize(bm, lo_t, sh_t, h_t, 55000), iterations=1)
            block_t |= _rasterize_surface_only(skin_m, lo_t, sh_t, h_t, 90000)
            g_trap = _largest_bool_component(binary_fill_holes(binary_closing((g_trap & ~block_t) | g_ntd, iterations=1)))
            if g_trap.sum() > 24:
                mtr = _mc_to_mesh(gaussian_filter(np.pad(g_trap, 2).astype(np.float32), sigma=0.85), lo_t, h_t, pad=2, level=0.5, keep_multi=False)
                sid_tr = f'trapezius_desc{sfx}'
                Vtr, Ftr = simplify_cap_watertight(
                    np.asarray(mtr.vertices, np.float64), np.asarray(mtr.faces, np.int64),
                    cat.MAX_TRIS_OVERRIDE.get(sid_tr, 1800),
                    require_wt=True, cat='muscle', sid=sid_tr,
                )
                add(sid_tr, f'Trapezius (descending {tag})', 'muscle', Vtr, Ftr)

        # 4. Greater Occipital Nerve (GON)
        if oic is not None:
            v_oic = np.asarray(oic.vertices)
            z_mid = float(v_oic[:, 2].mean())
            y_oic_post = float(np.percentile(v_oic[:, 1], 88))
            x_oic_mid = float(np.median(v_oic[:, 0]))
            y_plane = float(np.median(sub_fasc_mesh.vertices[:, 1])) if sub_fasc_mesh is not None else (y_oic_post + 0.0022)
            pts_gon = np.array([
                [x_oic_mid + sx * 0.005, y_oic_post + 0.0012, z_mid - 0.014],
                [x_oic_mid + sx * 0.001, max(y_oic_post + 0.0018, y_plane - 0.0002), z_mid - 0.002],
                [x_oic_mid - sx * 0.004, max(y_oic_post + 0.0022, y_plane), z_mid + 0.011],
                [x_oic_mid - sx * 0.007, max(y_oic_post + 0.0038, y_plane + 0.0012), z_mid + 0.026],
                [x_oic_mid - sx * 0.010, max(y_oic_post + 0.0052, y_plane + 0.0025), min(z_mid + 0.046, cat.Z_MAX - 0.012)],
            ], dtype=np.float64)
            r_gon = [0.00170, 0.00162, 0.00155, 0.00142, 0.00125]
            Vg, Fg = swept_tube(pts_gon, r_gon, n_seg=14)
            sid_g = f'greater_occipital_n{sfx}'
            Vg, Fg = simplify_cap_watertight(Vg, Fg, cat.MAX_TRIS_OVERRIDE.get(sid_g, 1200), require_wt=True, cat='nerve', sid=sid_g)
            record_curve(sid_g, 'nerve', [pts_gon], [r_gon])
            add(sid_g, f'Greater occipital nerve {tag}', 'nerve', Vg, Fg)

        # 5. Occipital artery + descending suboccipital branch alongside GON
        oa_m = get_cropped(f'occipital_a{sfx}', True)
        if oa_m is not None and oic is not None:
            v_oic = np.asarray(oic.vertices)
            z_mid = float(v_oic[:, 2].mean())
            y_plane = float(np.median(sub_fasc_mesh.vertices[:, 1])) if sub_fasc_mesh is not None else float(np.percentile(v_oic[:, 1], 88)) + 0.0020
            x_lat_gon = float(np.median(v_oic[:, 0])) + sx * 0.0085
            pts_oa_br = np.array([
                [sx * 0.0525, 0.0260, 1.5665],
                [sx * 0.0440, 0.0405, 1.5560],
                [x_lat_gon + sx * 0.005, y_plane - 0.0005, z_mid + 0.015],
                [x_lat_gon + sx * 0.001, y_plane + 0.0002, z_mid + 0.002],
                [x_lat_gon - sx * 0.003, y_plane - 0.0002, z_mid - 0.010],
            ], dtype=np.float64)
            r_oa_br = [0.00070, 0.00065, 0.00060, 0.00056, 0.00050]
            Voa_b, Foa_b = swept_tube(pts_oa_br, r_oa_br, n_seg=12)
            comb_oa = union_or_concat([oa_m, trimesh.Trimesh(Voa_b, Foa_b, process=False)], keep_multi=True)
            sid_oa = f'occipital_a{sfx}'
            Voa, Foa = simplify_cap_watertight(
                np.asarray(comb_oa.vertices, np.float64), np.asarray(comb_oa.faces, np.int64),
                cat.MAX_TRIS_OVERRIDE.get(sid_oa, 1400), require_wt=True, cat='artery', allow_remesh=False, sid=sid_oa,
            )
            record_curve(sid_oa, 'artery', [pts_oa_br], [r_oa_br], source='source_curve_preserved')
            add(sid_oa, f'Occipital artery {tag}', 'artery', Voa, Foa)

        # 6. Third Occipital Nerve (TON)
        if c2 is not None and c3 is not None:
            vc2 = np.asarray(c2.vertices)
            vc3 = np.asarray(c3.vertices)
            z_c23 = 0.5 * (float(vc2[:, 2].min()) + float(vc3[:, 2].max())) + 0.002
            lat_p = vc2[(sx * vc2[:, 0] > 0.012) & (sx * vc2[:, 0] < 0.028) & (vc2[:, 2] <= z_c23 + 0.010)]
            y_pillar = float(np.percentile(lat_p[:, 1], 88)) if len(lat_p) else 0.036
            pts_ton = np.array([
                [sx * 0.025, y_pillar - 0.005, z_c23 - 0.006],
                [sx * 0.023, y_pillar + 0.001, z_c23 - 0.002],
                [sx * 0.020, y_pillar + 0.006, z_c23 + 0.001],
                [sx * 0.015, y_pillar + 0.010, z_c23 + 0.004],
                [sx * 0.011, y_pillar + 0.013, z_c23 + 0.008],
            ], dtype=np.float64)
            r_ton = [0.00115, 0.00110, 0.00105, 0.00095, 0.00085]
            Vton, Fton = swept_tube(pts_ton, r_ton, n_seg=12)
            sid_ton = f'third_occipital_n{sfx}'
            Vton, Fton = simplify_cap_watertight(
                Vton, Fton, cat.MAX_TRIS_OVERRIDE.get(sid_ton, 900),
                require_wt=True, cat='nerve', sid=sid_ton,
            )
            record_curve(sid_ton, 'nerve', [pts_ton], [r_ton])
            add(sid_ton, f'Third occipital nerve {tag}', 'nerve', Vton, Fton)

        # 7. Lesser occipital nerve & Great auricular nerve along posterior SCM
        if scm is not None:
            v_scm = np.asarray(scm.vertices)
            lo_pts, ga_pts = [], []
            pct_lat = 10 if sx < 0 else 90
            for zv in np.linspace(max(cat.Z_MIN + 0.012, float(v_scm[:, 2].min()) + 0.010), min(float(v_scm[:, 2].max()) - 0.004, 1.565), 6):
                sub = v_scm[np.abs(v_scm[:, 2] - zv) < 0.012]
                if len(sub) >= 4:
                    xb = float(np.percentile(sub[:, 0], pct_lat))
                    yb_post = float(np.percentile(sub[:, 1], 82))
                    yb_ant = float(np.percentile(sub[:, 1], 32))
                    t_up = (zv - 1.44) / 0.12
                    lo_pts.append([xb + sx * 0.0015, yb_post + 0.0022 + 0.012 * max(0.0, t_up), zv + 0.012])
                    ga_pts.append([xb + sx * 0.0018, yb_post * (1.0 - 0.55 * max(0.0, t_up)) + yb_ant * (0.55 * max(0.0, t_up)) - 0.0015, zv])
            if len(lo_pts) >= 4:
                r_lo = np.linspace(0.00135, 0.00095, len(lo_pts))
                Vlo, Flo = swept_tube(np.asarray(lo_pts), r_lo, n_seg=12)
                sid_lo = f'lesser_occipital_n{sfx}'
                Vlo, Flo = simplify_cap_watertight(Vlo, Flo, cat.MAX_TRIS_OVERRIDE.get(sid_lo, 900), require_wt=True, cat='nerve', sid=sid_lo)
                record_curve(sid_lo, 'nerve', [lo_pts], [r_lo])
                add(sid_lo, f'Lesser occipital nerve {tag}', 'nerve', Vlo, Flo)
            if len(ga_pts) >= 4:
                r_ga = np.linspace(0.00145, 0.00105, len(ga_pts))
                Vga, Fga = swept_tube(np.asarray(ga_pts), r_ga, n_seg=12)
                sid_ga = f'great_auricular_n{sfx}'
                Vga, Fga = simplify_cap_watertight(Vga, Fga, cat.MAX_TRIS_OVERRIDE.get(sid_ga, 900), require_wt=True, cat='nerve', sid=sid_ga)
                record_curve(sid_ga, 'nerve', [ga_pts], [r_ga])
                add(sid_ga, f'Great auricular nerve {tag}', 'nerve', Vga, Fga)

        # 8. Craniofacial cutaneous & auriculotemporal nerves companion to arteries
        for base_a, base_n, title_n, off_r, rad in (
            ('supraorbital_a', 'supraorbital_n', 'Supraorbital nerve', [-0.0024, 0.0, 0.0], 0.00135),
            ('supratrochlear_a', 'supratrochlear_n', 'Supratrochlear nerve', [-0.0022, 0.0, 0.0], 0.00120),
            ('infraorbital_a', 'infraorbital_n', 'Infraorbital nerve', [-0.0025, 0.0, 0.0015], 0.00145),
            ('sup_temp_a', 'auriculotemporal_n', 'Auriculotemporal nerve', [0.0010, 0.0024, 0.0], 0.00135),
        ):
            sid_a = f'{base_a}{sfx}'
            sid_n = f'{base_n}{sfx}'
            off = [-sx * off_r[0], off_r[1], off_r[2]]
            ma = get_cropped(sid_a, True)
            if ma is not None and len(ma.vertices) >= 10:
                pts = _companion_nerve(np.asarray(ma.vertices), off, n_pts=9)
                if len(pts) >= 4:
                    r_arr = np.linspace(rad * 1.08, rad * 0.85, len(pts))
                    Vn, Fn = swept_tube(pts, r_arr, n_seg=12)
                    Vn, Fn = simplify_cap_watertight(Vn, Fn, cat.MAX_TRIS_OVERRIDE.get(sid_n, 900), require_wt=True, cat='nerve', sid=sid_n)
                    record_curve(sid_n, 'nerve', [pts], [r_arr])
                    add(sid_n, f'{title_n} {tag}', 'nerve', Vn, Fn)

        # 9. SMAS / parotidomasseteric fascia (0.55 mm watertight sheet over lateral parotid & masseter)
        smas_parts = [m for m in (par, mas) if m is not None]
        if smas_parts:
            comb_sm = trimesh.util.concatenate(smas_parts) if len(smas_parts) > 1 else smas_parts[0]
            sid_sm = f'smas_fascia{sfx}'
            try:
                Vsm, Fsm = extract_submesh_and_extrude(
                    comb_sm,
                    lambda fc, fn, s_x=sx: (s_x * fn[:, 0]) > 0.25,
                    offset=0.0010,
                    thickness=0.00055,
                    target_tris=cat.MAX_TRIS_OVERRIDE.get(sid_sm, 1500),
                    smooth_iters=3,
                    keep_multi=False,
                    sid=sid_sm,
                )
                add(sid_sm, f'SMAS / parotidomasseteric fascia {tag}', 'fascia', Vsm, Fsm)
            except Exception as exc:
                print(f'[author_head_face] {sid_sm} skipped:', exc)

        # 10. Parotid fascia / capsule (0.50 mm sheet snugly enclosing lateral parotid gland deep to SMAS)
        if par is not None:
            sid_pf = f'parotid_fascia{sfx}'
            try:
                Vpf, Fpf = extract_submesh_and_extrude(
                    par,
                    lambda fc, fn, s_x=sx: ((s_x * fn[:, 0]) > 0.10) | (fn[:, 1] > 0.20),
                    offset=0.0003,
                    thickness=0.00050,
                    target_tris=cat.MAX_TRIS_OVERRIDE.get(sid_pf, 1200),
                    smooth_iters=3,
                    keep_multi=False,
                    sid=sid_pf,
                )
                add(sid_pf, f'Parotid fascia {tag}', 'fascia', Vpf, Fpf)
            except Exception as exc:
                print(f'[author_head_face] {sid_pf} skipped:', exc)

        # 11. Deep temporal fascia (0.55 mm watertight sheet over lateral temporalis belly)
        if tem is not None:
            sid_dt = f'deep_temp_fascia{sfx}'
            try:
                Vdt, Fdt = extract_submesh_and_extrude(
                    tem,
                    lambda fc, fn, s_x=sx: ((s_x * fn[:, 0]) > 0.28) & (fc[:, 2] >= 1.565),
                    offset=0.0008,
                    thickness=0.00055,
                    target_tris=cat.MAX_TRIS_OVERRIDE.get(sid_dt, 1400),
                    smooth_iters=3,
                    keep_multi=False,
                    sid=sid_dt,
                )
                add(sid_dt, f'Deep temporal fascia {tag}', 'fascia', Vdt, Fdt)
            except Exception as exc:
                print(f'[author_head_face] {sid_dt} skipped:', exc)

        # 12. Occipital / upper nuchal fascia (0.55 mm watertight sheet over occipitalis & upper splenius/nuchal plane)
        if occ is not None:
            nz_of, nx_of = 18, 18
            z_of = np.linspace(1.554, 1.612, nz_of)
            x_of = np.sort(sx * np.linspace(0.006, 0.048, nx_of))
            xgo, zgo = np.meshgrid(x_of, z_of, indexing='ij')
            ygo = np.zeros_like(xgo)
            occ_ref_pts = np.vstack([
                np.asarray(occ.vertices),
                np.asarray(occm.vertices) if occm is not None else np.asarray(occ.vertices),
                np.asarray(spl.vertices) if spl is not None else np.asarray(occ.vertices),
            ])
            for ix in range(nx_of):
                for iz in range(nz_of):
                    xv, zv = xgo[ix, iz], zgo[ix, iz]
                    loc = occ_ref_pts[(np.abs(occ_ref_pts[:, 0] - xv) < 0.010) & (np.abs(occ_ref_pts[:, 2] - zv) < 0.010)]
                    yb = float(np.percentile(loc[:, 1], 95)) + 0.0008 if len(loc) >= 3 else 0.095
                    ygo[ix, iz] = min(yb, skin_y_post(xv, zv) - 0.0014)
            ygo = gaussian_filter(ygo, sigma=(0.9, 0.9))
            V_of = np.column_stack([xgo.ravel(), ygo.ravel(), zgo.ravel()])
            F_of = []
            for ix in range(nx_of - 1):
                for iz in range(nz_of - 1):
                    a = ix * nz_of + iz
                    b = (ix + 1) * nz_of + iz
                    c = a + 1
                    d = b + 1
                    F_of += [[a, b, d], [a, d, c]]
            m_of_open = trimesh.Trimesh(V_of, np.asarray(F_of, dtype=np.int64), process=True, validate=False)
            m_of = _extrude_open_component(m_of_open, thickness=0.00055, smooth_iters=2)
            sid_of = f'occipital_fascia{sfx}'
            if m_of is None or not m_of.is_watertight:
                Vof, Fof = extract_submesh_and_extrude(
                    m_of_open, lambda fc, fn: np.ones(len(fc), dtype=bool),
                    offset=0.0, thickness=0.00055,
                    target_tris=cat.MAX_TRIS_OVERRIDE.get(sid_of, 1200),
                    smooth_iters=2, keep_multi=False, sid=sid_of,
                )
            else:
                Vof, Fof = simplify_cap_watertight(
                    np.asarray(m_of.vertices, np.float64), np.asarray(m_of.faces, np.int64),
                    cat.MAX_TRIS_OVERRIDE.get(sid_of, 1200),
                    require_wt=True, cat='fascia', allow_remesh=False, sid=sid_of,
                )
            add(sid_of, f'Occipital fascia {tag}', 'fascia', Vof, Fof)

        # 13. Thickened watertight TMJ articular capsule (0.70 mm wall)
        sid_tc = f'tmj_capsule{sfx}'
        tmj_raw = get_cropped(sid_tc, True)
        if tmj_raw is not None:
            ctr = tmj_raw.centroid
            try:
                Vtc, Ftc = extract_submesh_and_extrude(
                    tmj_raw,
                    lambda fc, fn, c_t=ctr: np.einsum('ij,ij->i', fc - c_t[None, :], fn) >= -0.0005,
                    offset=0.0002,
                    thickness=0.00070,
                    target_tris=cat.MAX_TRIS_OVERRIDE.get(sid_tc, 1200),
                    smooth_iters=2,
                    keep_multi=False,
                    sid=sid_tc,
                )
                add(sid_tc, f'TMJ articular capsule {tag}', 'capsule', Vtc, Ftc)
            except Exception as exc:
                print(f'[author_head_face] {sid_tc} skipped:', exc)

        # 14. Reuse neck_bp_authored bilateral IJV & lingual_a meshes/curves for 0mm skull-base seam continuity
        neck_auth_npz = os.path.join(CACHE, 'neck_bp_authored.npz')
        neck_auth_cv = os.path.join(CACHE, 'neck_bp_authored_curves.json')
        nac = json.loads(open(neck_auth_cv).read()).get('curves', {}) if os.path.exists(neck_auth_cv) else {}
        if os.path.exists(neck_auth_npz):
            with np.load(neck_auth_npz) as na:
                for sid_shared, name_shared, cat_shared, def_t in (
                    (f'ijv{sfx}', f'Internal jugular vein {tag}', 'vein', 1500),
                    (f'lingual_a{sfx}', f'Lingual artery {tag}', 'artery', 800),
                ):
                    if f'{sid_shared}__V' in na.files and f'{sid_shared}__F' in na.files:
                        V_sh, F_sh = simplify_cap_watertight(
                            na[f'{sid_shared}__V'].astype(np.float64),
                            na[f'{sid_shared}__F'].astype(np.int64),
                            cat.MAX_TRIS_OVERRIDE.get(sid_shared, def_t),
                            require_wt=True,
                            cat=cat_shared,
                            allow_remesh=False,
                            sid=sid_shared,
                        )
                        add(sid_shared, name_shared, cat_shared, V_sh, F_sh)
                    if sid_shared in nac:
                        authored_curves[sid_shared] = nac[sid_shared]

    # =========================================================================
    # SECTION E: Midline Cervical Spinal Dura Thin-Shell Watertight Tube
    # =========================================================================
    dura_raw = get_cropped('cervical_spinal_dura', False)
    if dura_raw is not None:
        Vd, Fd = sdf_watertight_shell_or_solid(
            np.asarray(dura_raw.vertices, dtype=np.float64),
            np.asarray(dura_raw.faces, dtype=np.int64),
            'meninges',
            cat.MAX_TRIS_OVERRIDE.get('cervical_spinal_dura', 1400),
            thin_shell=True,
            sid='cervical_spinal_dura',
        )
        add('cervical_spinal_dura', 'Cervical spinal dura mater', 'meninges', Vd, Fd)

    np.savez_compressed(os.path.join(CACHE, 'head_face_authored.npz'), **arrays)
    with open(os.path.join(CACHE, 'head_face_authored.json'), 'w') as fp:
        json.dump({'structures': meta_list}, fp, indent=1)
    with open(os.path.join(CACHE, 'head_face_authored_curves.json'), 'w') as fp:
        json.dump({'curves': authored_curves}, fp, indent=1)
    print(f'[author_head_face] DONE {len(meta_list)} authored structures')


if __name__ == '__main__':
    main()
