"""Author bilateral lungs, parietal pleura, rectus sheaths, bilateral peritoneum, diaphragmatic fascia,
watertight myocardium + 4 cardiac blood chambers + pericardium, cecum_appendix, esophagus fallback,
bilateral peripheral nerves, and clean-room bilateral kidneys (parenchyma + renal sinus + renal pelvis
+ Gerota's perirenal fascia) for thorax_abd.

Reads .cache/thorax_abd_raw.npz -> writes .cache/thorax_abd_authored.{npz,json}.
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
    label,
)
from skimage.measure import marching_cubes

PIPE_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(PIPE_DIR)
CACHE = os.path.join(ROOT, '.cache')
sys.path.insert(0, PIPE_DIR)

import catalog_thorax_abd as cat  # noqa: E402
from process_pod import crop_roi  # noqa: E402
from process_neck_bp import (  # noqa: E402
    clean_manifold_components,
    mesh_topology_stats,
    repair_mesh,
    sdf_watertight_shell_or_solid,
    simplify_cap_watertight,
)
from sheet_utils import extract_submesh_and_extrude, extrude_surface_to_thin_sheet  # noqa: E402
from author_spine_pain import swept_tube  # noqa: E402


def _rasterize_mesh_solid(mesh_obj, lo, shape, h, n_s=60000, fill_all_axes=False):
    pts, _ = trimesh.sample.sample_surface(mesh_obj, n_s, seed=5)
    pts = np.vstack([pts, np.asarray(mesh_obj.vertices, dtype=np.float64)])
    ijk = np.floor((pts - lo) / h).astype(int)
    ok = np.all((ijk >= 0) & (ijk < np.asarray(shape)), axis=1)
    g = np.zeros(shape, dtype=bool)
    g[tuple(ijk[ok].T)] = True
    g = binary_closing(g, iterations=1)
    if fill_all_axes:
        fx = np.zeros_like(g)
        fy = np.zeros_like(g)
        fz = np.zeros_like(g)
        for i in range(shape[0]):
            fx[i, :, :] = binary_fill_holes(g[i, :, :])
        for j in range(shape[1]):
            fy[:, j, :] = binary_fill_holes(g[:, j, :])
        for k in range(shape[2]):
            fz[:, :, k] = binary_fill_holes(g[:, :, k])
        return binary_fill_holes(fx | fy | fz) | g
    gf = binary_fill_holes(g)
    for axis in (2, 0, 1):
        if gf.sum() > g.sum() * 1.15:
            break
        for k in range(shape[axis]):
            if axis == 2:
                gf[:, :, k] = binary_fill_holes(g[:, :, k])
            elif axis == 0:
                gf[k, :, :] = binary_fill_holes(g[k, :, :])
            else:
                gf[:, k, :] = binary_fill_holes(g[:, k, :])
    return binary_fill_holes(gf) | g


def _strict_simplify_to_budget(V, F, max_tris, category, sid, keep_multi=False):
    V2, F2 = simplify_cap_watertight(
        np.asarray(V, np.float64),
        np.asarray(F, np.int64),
        max_tris,
        require_wt=True,
        cat=category,
        allow_remesh=False,
        sid=sid,
    )
    if len(F2) <= int(max_tris * 1.35):
        return V2, F2
    cur = trimesh.Trimesh(V2, F2, process=True, validate=False)
    orig_vol = max(abs(float(cur.volume)), 1e-12)
    for tgt in (max(max_tris, len(cur.faces) // 2), max_tris):
        if len(cur.faces) <= int(max_tris * 1.2):
            break
        try:
            cand = cur.simplify_quadric_decimation(face_count=int(tgt))
            cand = clean_manifold_components(cand, keep_multi=keep_multi, aggressive_repair=True)
            op, nm, cc, vol = mesh_topology_stats(cand, count_comps=not keep_multi)
            if op == 0 and nm == 0 and (keep_multi or cc == 1) and vol >= 0.45 * orig_vol and len(cand.faces) < len(cur.faces):
                cur = cand
        except Exception:
            pass
    if len(cur.faces) > int(max_tris * 1.35):
        import fast_simplification
        for _ in range(4):
            if len(cur.faces) <= int(max_tris * 1.15):
                break
            red = float(np.clip(1.0 - float(max_tris) / max(len(cur.faces), 1), 0.05, 0.55))
            Vs, Fs = fast_simplification.simplify(np.asarray(cur.vertices, np.float32), np.asarray(cur.faces, np.int32), red)
            cand = trimesh.Trimesh(Vs, Fs, process=True, validate=False)
            cand = clean_manifold_components(cand, keep_multi=keep_multi, aggressive_repair=True)
            op, nm, cc, vol = mesh_topology_stats(cand, count_comps=not keep_multi)
            if op == 0 and nm == 0 and (keep_multi or cc == 1) and vol >= 0.45 * orig_vol and len(cand.faces) < len(cur.faces):
                cur = cand
            else:
                break
    return np.asarray(cur.vertices, np.float64), np.asarray(cur.faces, np.int64)


def _grid_to_watertight_mesh(g, lo, h, max_tris, category, sid, sigma=0.90, keep_multi=False):
    if int(g.sum()) < 24:
        return None
    fld = gaussian_filter(np.pad(g, 2).astype(np.float32), sigma=sigma)
    mc_lvl = float(min(0.48, max(0.18, 0.50 * float(fld.max()))))
    V, F, _, _ = marching_cubes(fld, level=mc_lvl, spacing=(h, h, h))
    V = V - 2 * h + lo + 0.5 * h
    m = trimesh.Trimesh(V, F, process=True, validate=False)
    repair_mesh(m)
    if m.is_watertight and m.volume < 0:
        m.faces = m.faces[:, ::-1].copy()
    m = clean_manifold_components(m, keep_multi=keep_multi)
    if len(m.faces) < 12:
        return None
    trimesh.smoothing.filter_taubin(m, lamb=0.45, nu=-0.48, iterations=4)
    return _strict_simplify_to_budget(m.vertices, m.faces, max_tris, category, sid, keep_multi=keep_multi)


def _add_authored(sid, name, category, V, F, out_structures, out_arrays):
    out_arrays[f'{sid}__V'] = np.asarray(V, dtype=np.float32)
    out_arrays[f'{sid}__F'] = np.asarray(F, dtype=np.int32)
    out_arrays[f'{sid}__FL'] = np.zeros(len(F), dtype=np.uint8)
    out_structures.append({
        'id': sid,
        'name': name,
        'category': category,
        'is_curve': False,
        'verts': int(len(V)),
        'tris': int(len(F)),
        'note': '',
    })
    print(f'[author_thorax_abd] {sid:24s} ({category:12s}) V={len(V):5d} F={len(F):5d}')


def _extrude_strictly_outward_shell(
    parent_mesh: trimesh.Trimesh,
    face_mask_fn,
    gap: float,
    thickness: float,
    target_tris: int,
    sid: str,
):
    """Extract an oriented open surface from a closed outward mesh and extrude strictly outside it."""
    from sheet_utils import (
        _clean_open_manifold_patch,
        _is_valid_manifold_solid,
        _simplify_open_patch,
        _extrude_open_component,
        mean_sheet_thickness,
    )
    from process_neck_bp import clean_manifold_components

    p_mesh = parent_mesh.copy()
    if p_mesh.is_watertight and float(p_mesh.volume) < 0.0:
        p_mesh.faces = p_mesh.faces[:, ::-1].copy()

    fc = np.asarray(p_mesh.triangles_center, dtype=np.float64)
    fn = np.asarray(p_mesh.face_normals, dtype=np.float64)
    sel = np.asarray(face_mask_fn(fc, fn), dtype=bool)
    if sel.sum() < 8:
        raise RuntimeError(f'_extrude_strictly_outward_shell selected too few faces ({sel.sum()}) for {sid}')

    adj = p_mesh.face_adjacency
    nbr = np.zeros(len(p_mesh.faces), dtype=int)
    np.add.at(nbr, adj[:, 0], sel[adj[:, 1]].astype(int))
    np.add.at(nbr, adj[:, 1], sel[adj[:, 0]].astype(int))
    sel = sel | (nbr >= 2)

    sub = p_mesh.submesh([sel], append=True)
    if isinstance(sub, list):
        sub = sub[0]
    comps = list(sub.split(only_watertight=False))
    if comps:
        sub = _clean_open_manifold_patch(max(comps, key=lambda c: c.area))

    trimesh.repair.fix_winding(sub)
    # Orient strictly outward using nearest parent mesh outward normals
    _, _, tri_ids = trimesh.proximity.closest_point(p_mesh, np.asarray(sub.triangles_center, dtype=np.float64))
    out_dot = np.einsum(
        'ij,ij->i',
        np.asarray(sub.face_normals, dtype=np.float64),
        np.asarray(p_mesh.face_normals[tri_ids], dtype=np.float64),
    )
    if float(np.mean(out_dot)) < 0.0:
        sub.faces = sub.faces[:, ::-1].copy()

    vn = np.asarray(sub.vertex_normals, dtype=np.float64)
    vn = vn / np.maximum(np.linalg.norm(vn, axis=1, keepdims=True), 1e-9)
    mid_offset = float(gap) + 0.5 * float(thickness)
    sub_off = trimesh.Trimesh(
        np.asarray(sub.vertices, dtype=np.float64) + mid_offset * vn,
        np.asarray(sub.faces, dtype=np.int64),
        process=True,
        validate=False,
    )

    # Simplify first, enforce clearance against p_mesh on decimated mid-surface, and extrude with smooth_iters=0
    mid_budget = max(80, int(int(target_tris) * 0.43))
    mid = _simplify_open_patch(sub_off, mid_budget)
    trimesh.repair.fix_winding(mid)
    _, _, mid_tri_ids = trimesh.proximity.closest_point(p_mesh, np.asarray(mid.triangles_center, dtype=np.float64))
    if float(np.mean(np.einsum('ij,ij->i', np.asarray(mid.face_normals, dtype=np.float64), np.asarray(p_mesh.face_normals[mid_tri_ids], dtype=np.float64)))) < 0.0:
        mid.faces = mid.faces[:, ::-1].copy()

    v_mid = np.asarray(mid.vertices, dtype=np.float64).copy()
    cp_pts, cp_dist, cp_tris = trimesh.proximity.closest_point(p_mesh, v_mid)
    is_in = p_mesh.contains(v_mid)
    min_mid_clear = float(gap) + 0.55 * float(thickness)
    need_push = is_in | (cp_dist < min_mid_clear)
    if np.any(need_push):
        out_dir = np.asarray(p_mesh.face_normals[cp_tris], dtype=np.float64)
        d_vec = v_mid - cp_pts
        d_norm = np.linalg.norm(d_vec, axis=1, keepdims=True)
        use_d = (~is_in) & (d_norm[:, 0] > 1e-7)
        push_dir = out_dir.copy()
        push_dir[use_d] = d_vec[use_d] / d_norm[use_d]
        push_dir /= np.maximum(np.linalg.norm(push_dir, axis=1, keepdims=True), 1e-9)
        v_mid[need_push] = cp_pts[need_push] + (float(gap) + 0.60 * float(thickness)) * push_dir[need_push]
        mid = trimesh.Trimesh(v_mid, np.asarray(mid.faces, dtype=np.int64), process=False, validate=False)

    max_t_allow = 0.00150
    for scale in (1.0, 0.85, 0.70):
        cand = _extrude_open_component(mid, float(thickness) * scale, smooth_iters=0)
        if cand is not None and _is_valid_manifold_solid(cand):
            th = mean_sheet_thickness(cand)
            if 0.00022 <= th <= max_t_allow and float(cand.extents.max()) >= 0.70 * float(sub_off.extents.max()):
                cand = clean_manifold_components(cand, keep_multi=False)
                if cand.is_watertight and float(cand.volume) < 0.0:
                    cand.faces = cand.faces[:, ::-1].copy()
                return np.asarray(cand.vertices, dtype=np.float64), np.asarray(cand.faces, dtype=np.int64)

    return extrude_surface_to_thin_sheet(
        np.asarray(mid.vertices, dtype=np.float64),
        np.asarray(mid.faces, dtype=np.int64),
        thickness=thickness,
        target_tris=target_tris,
        keep_multi=False,
        sid=sid,
    )


def build_cleanroom_kidney(
    side: str,
    out_structures: list,
    out_arrays: dict,
    raw=None,
    neighbor_meshes: dict | None = None,
):
    """Build clean-room bilateral kidney parametrization (ZERO Z-Anatomy Kidney/Renal pelvis data).

    Based on NLM Visible Human Female anthropometric renal proportions (~108mm H x 58mm W x 38mm AP,
    right kidney inferior to left due to liver, tilted ~12 deg lateral-downward & ~10 deg anterior-downward,
    ~22 deg anterior-medial hilum yaw). Generates 4 watertight manifold meshes from the same parametrization:
      - kidney / kidney_l (viscus): cortical & medullary parenchyma with concave medial sinus
      - renal_sinus_r / renal_sinus_l (fat): echogenic adipose sinus nested in medial hilum
      - renal_pelvis_r / renal_pelvis_l (fluid_viscus): collecting system nested inside renal sinus
      - perirenal_fascia_r / perirenal_fascia_l (fascia): Gerota's thin (~1.1 mm) perirenal fascia
    """
    side = side.lower()
    if side not in ('r', 'l'):
        raise ValueError(f'side must be "r" or "l", got {side}')

    sx = -1.0 if side == 'r' else 1.0
    side_lbl = 'Right' if side == 'r' else 'Left'
    kid_id = 'kidney' if side == 'r' else 'kidney_l'
    sin_id = f'renal_sinus_{side}'
    pel_id = f'renal_pelvis_{side}'
    fas_id = f'perirenal_fascia_{side}'

    # Retroperitoneal fossa centers in Blender coords (m):
    # Right is 19 mm inferior to left due to right hepatic lobe; Y sits cleanly anterior to QL/12th rib
    # and posterior to duodenum/pancreas/liver/spleen aligned with suprarenal glands & renal pedicles.
    kc = np.array([-0.055, 0.010, 1.094], dtype=np.float64) if side == 'r' else np.array([0.055, 0.014, 1.113], dtype=np.float64)

    h_k = 0.00135
    lo_k = kc + np.array([-0.052, -0.044, -0.068], dtype=np.float64)
    hi_k = kc + np.array([0.052, 0.044, 0.068], dtype=np.float64)
    sh_k = tuple(np.ceil((hi_k - lo_k) / h_k).astype(int) + 1)
    xk = lo_k[0] + (np.arange(sh_k[0]) + 0.5) * h_k
    yk = lo_k[1] + (np.arange(sh_k[1]) + 0.5) * h_k
    zk = lo_k[2] + (np.arange(sh_k[2]) + 0.5) * h_k
    Xk, Yk, Zk = np.meshgrid(xk, yk, zk, indexing='ij')

    dX, dY, dZ = Xk - kc[0], Yk - kc[1], Zk - kc[2]
    # 1. Lateral-downward tilt (~12 deg = 0.21 rad): upper pole closer to midline
    ay = sx * 0.21
    cy, sy_ang = np.cos(ay), np.sin(ay)
    u1 = cy * dX + sy_ang * dZ
    w1 = -sy_ang * dX + cy * dZ
    v1 = dY
    # 2. Anterior-downward tilt (~10 deg = 0.175 rad): lower pole slightly anterior
    ax = -0.175
    cx, sx_ang = np.cos(ax), np.sin(ax)
    v2 = cx * v1 - sx_ang * w1
    w2 = sx_ang * v1 + cx * w1
    u2 = u1
    # 3. Axial rotation (~22 deg = 0.38 rad) so medial hilum faces anteromedially
    az = -sx * 0.38
    cz, sz = np.cos(az), np.sin(az)
    u = cz * u2 - sz * v2
    v = sz * u2 + cz * v2
    w = w2

    # Normalized local coords: +u_med = medial (hilum), -u_med = lateral convex border, +v = posterior
    u_med = -sx * u

    # Bean proportions (~108 mm H x 58 mm W x 38 mm AP)
    rz_k = 0.0540
    wn = np.clip(w / rz_k, -1.0, 1.0)
    u_bow = u_med + 0.0080 * (1.0 - wn * wn)
    rx_k = 0.0290 * (1.0 - 0.14 * wn * wn)
    ry_k = 0.0190 * (1.0 - 0.12 * wn * wn)

    f_ell = (u_bow / rx_k) ** 2 + (v / ry_k) ** 2 + (w / rz_k) ** 2
    hilum = np.exp(
        -((np.maximum(0.0, 0.020 - u_bow)) / 0.010) ** 2
        - (v / 0.010) ** 2
        - (w / 0.018) ** 2
    )
    g_bean_raw = (f_ell + 0.72 * hilum) <= 1.0

    # Carve >= 1.2 mm clearance against adjacent retroperitoneal muscles, ribs, spine, and viscera
    block_k = np.zeros(sh_k, dtype=bool)
    if neighbor_meshes:
        for b_sid, mb in neighbor_meshes.items():
            if mb is None or len(mb.faces) < 4:
                continue
            gb = _rasterize_mesh_solid(mb, lo_k, sh_k, h_k, n_s=40000)
            block_k |= binary_dilation(gb, iterations=1)
    elif raw is not None:
        sfx = '' if side == 'r' else '_l'
        for b_sid in (
            f'quad_lumb{sfx}', f'psoas_major{sfx}', 'liver', 'spleen', 'pancreas', 'duodenum',
            'diaphragm', f'rib11{sfx}', f'rib12{sfx}', 'l1', 'l2', 'l3',
            'ascending_colon', 'descending_colon',
        ):
            if f'{b_sid}__V' in raw.files:
                Vb, Fb = crop_roi(raw[f'{b_sid}__V'], raw[f'{b_sid}__F'], True, bounds_mod=cat)
                if Vb is not None and len(Fb) >= 4:
                    mb = trimesh.Trimesh(Vb, Fb, process=True, validate=False)
                    gb = _rasterize_mesh_solid(mb, lo_k, sh_k, h_k, n_s=40000)
                    block_k |= binary_dilation(gb, iterations=1)

    g_bean = binary_closing(g_bean_raw & ~block_k, iterations=1)
    g_bean = binary_fill_holes(g_bean)
    lab_b, n_b = label(g_bean)
    if n_b > 1:
        sz_b = [int((lab_b == i).sum()) for i in range(1, n_b + 1)]
        g_bean = lab_b == (1 + int(np.argmax(sz_b)))

    # Renal sinus adipose tissue nested inside medial hilum & central sinus cavity (opens medially)
    u_sin = u_bow - 0.0085
    calyx_wave = 1.0 + 0.08 * np.cos(w / 0.009)
    f_sinus = (u_sin / (0.0175 * calyx_wave)) ** 2 + (v / 0.0102) ** 2 + (w / 0.0290) ** 2
    # Keep strictly inside lateral/AP bean cortex while allowing clean medial opening at hilum
    g_sinus_cand = (f_sinus <= 1.0) & (g_bean | ((u_bow > 0.012) & (u_med <= 0.025) & (np.abs(v) < 0.011) & (np.abs(w) < 0.022)))
    g_sinus_cand &= ~block_k
    lab_s, n_s = label(g_sinus_cand)
    if n_s > 1:
        sz_s = [int((lab_s == i).sum()) for i in range(1, n_s + 1)]
        g_sinus_cand = lab_s == (1 + int(np.argmax(sz_s)))

    # Renal pelvis & major calyceal infundibula nested inside renal sinus, exiting medially at UPJ
    w_upj = w + 0.0045 * np.clip((u_bow - 0.008) / 0.016, 0.0, 1.0)
    rz_pel = 0.0150 - 0.0065 * np.clip((u_bow - 0.006) / 0.018, 0.0, 1.0)
    f_pel_main = ((u_bow - 0.0135) / 0.0125) ** 2 + (v / 0.0052) ** 2 + (w_upj / np.maximum(rz_pel, 0.0055)) ** 2
    # Upper & lower major calyceal branches fanning laterally into sinus
    f_cal_sup = ((u_bow - 0.003) / 0.0095) ** 2 + (v / 0.0042) ** 2 + ((w - 0.015 - 0.35 * (0.008 - u_bow)) / 0.0055) ** 2
    f_cal_inf = ((u_bow - 0.003) / 0.0095) ** 2 + (v / 0.0042) ** 2 + ((w + 0.015 + 0.35 * (0.008 - u_bow)) / 0.0055) ** 2
    g_pelvis = ((f_pel_main <= 1.0) | (f_cal_sup <= 1.0) | (f_cal_inf <= 1.0)) & (g_sinus_cand | ((u_bow > 0.015) & (u_med <= 0.026)))
    g_pelvis &= ~block_k
    g_pelvis = binary_closing(g_pelvis, iterations=1)
    lab_p, n_p = label(g_pelvis)
    if n_p > 1:
        sz_p = [int((lab_p == i).sum()) for i in range(1, n_p + 1)]
        g_pelvis = lab_p == (1 + int(np.argmax(sz_p)))

    # Carve disjoint cortex (with medial sinus notch) and sinus fat (with medial pelvis/UPJ notch)
    g_kid = g_bean & ~binary_dilation(g_sinus_cand, iterations=1)
    g_kid = binary_closing(g_kid, iterations=1)
    g_kid = binary_fill_holes(g_kid)
    lab_k, n_k = label(g_kid)
    if n_k > 1:
        sz_k = [int((lab_k == i).sum()) for i in range(1, n_k + 1)]
        g_kid = lab_k == (1 + int(np.argmax(sz_k)))

    g_sin = g_sinus_cand & ~binary_dilation(g_pelvis, iterations=1)
    g_sin = binary_closing(g_sin, iterations=1)
    lab_sf, n_sf = label(g_sin)
    if n_sf > 1:
        sz_sf = [int((lab_sf == i).sum()) for i in range(1, n_sf + 1)]
        g_sin = lab_sf == (1 + int(np.argmax(sz_sf)))

    # 1. Kidney outer capsule mesh (used to construct Gerota's fascia cleanly before carving sinus)
    res_bean = _grid_to_watertight_mesh(g_bean, lo_k, h_k, cat.MAX_TRIS_OVERRIDE.get(kid_id, 2400), 'viscus', kid_id)
    if res_bean is None:
        return
    m_bean = trimesh.Trimesh(res_bean[0], res_bean[1], process=False)

    # 2. Parenchyma (cortex + medulla)
    res_kid = _grid_to_watertight_mesh(g_kid, lo_k, h_k, cat.MAX_TRIS_OVERRIDE.get(kid_id, 2400), 'viscus', kid_id)
    if res_kid is not None:
        _add_authored(kid_id, f'{side_lbl} kidney', 'viscus', res_kid[0], res_kid[1], out_structures, out_arrays)

    # 3. Renal sinus (adipose)
    res_sin = _grid_to_watertight_mesh(g_sin, lo_k, h_k, cat.MAX_TRIS_OVERRIDE.get(sin_id, 1400), 'fat', sin_id, sigma=0.80)
    if res_sin is not None:
        _add_authored(sin_id, f'{side_lbl} renal sinus', 'fat', res_sin[0], res_sin[1], out_structures, out_arrays)

    # 4. Renal pelvis (fluid_viscus)
    res_pel = _grid_to_watertight_mesh(g_pelvis, lo_k, h_k, cat.MAX_TRIS_OVERRIDE.get(pel_id, 1400), 'fluid_viscus', pel_id, sigma=0.75)
    if res_pel is not None:
        _add_authored(pel_id, f'{side_lbl} renal pelvis', 'fluid_viscus', res_pel[0], res_pel[1], out_structures, out_arrays)

    # 5. Perirenal (Gerota's) fascia enclosing kidney + perirenal fat, opening medially at vascular hilum
    def _gerota_mask(fc, fn):
        d_c = fc - kc[None, :]
        u1_f = cy * d_c[:, 0] + sy_ang * d_c[:, 2]
        w1_f = -sy_ang * d_c[:, 0] + cy * d_c[:, 2]
        v2_f = cx * d_c[:, 1] - sx_ang * w1_f
        u_f = cz * u1_f - sz * v2_f
        u_med_f = -sx * u_f
        return u_med_f < 0.008

    V_gf, F_gf = _extrude_strictly_outward_shell(
        m_bean,
        _gerota_mask,
        gap=0.0024,
        thickness=0.0011,
        target_tris=cat.MAX_TRIS_OVERRIDE.get(fas_id, 2200),
        sid=fas_id,
    )
    _add_authored(fas_id, f"{side_lbl} perirenal (Gerota's) fascia", 'fascia', V_gf, F_gf, out_structures, out_arrays)


def _author_heart_and_pericardium(raw, out_structures, out_arrays):
    chambers = [
        ('heart_ra', 'Right atrium (blood)', 0.0028),
        ('heart_rv', 'Right ventricle (blood)', 0.0042),
        ('heart_la', 'Left atrium (blood)', 0.0028),
        ('heart_lv', 'Left ventricle (blood)', 0.0072),
    ]
    raw_meshes = {}
    for cid, _, _ in chambers:
        if f'{cid}__V' not in raw.files:
            continue
        Vc, Fc = crop_roi(raw[f'{cid}__V'], raw[f'{cid}__F'], True, bounds_mod=cat)
        if Vc is not None and len(Fc) >= 4:
            mc = trimesh.Trimesh(Vc, Fc, process=True, validate=False)
            repair_mesh(mc)
            raw_meshes[cid] = mc

    if len(raw_meshes) < 4:
        return

    all_v = np.vstack([np.asarray(m.vertices, dtype=np.float64) for m in raw_meshes.values()])
    h_h = 0.00145
    lo_h = all_v.min(0) - 0.012
    hi_h = all_v.max(0) + 0.012
    sh_h = tuple(np.ceil((hi_h - lo_h) / h_h).astype(int) + 1)

    g_raw = {cid: _rasterize_mesh_solid(m, lo_h, sh_h, h_h, n_s=55000, fill_all_axes=True) for cid, m in raw_meshes.items()}
    g_union = np.zeros(sh_h, dtype=bool)
    for g_c in g_raw.values():
        g_union |= g_c
    g_heart = binary_closing(g_union, iterations=2)
    g_heart = binary_fill_holes(g_heart)
    lab_h, n_h = label(g_heart)
    if n_h > 1:
        sz_h = [int((lab_h == i).sum()) for i in range(1, n_h + 1)]
        g_heart = lab_h == (1 + int(np.argmax(sz_h)))

    d_epi = distance_transform_edt(g_heart) * h_h

    # Signed EDT for each chamber so overlaps split cleanly along the midline of any Z-Anatomy overlap
    sdf_ch = {}
    for cid, g_c in g_raw.items():
        sdf_ch[cid] = (distance_transform_edt(g_c) - distance_transform_edt(~g_c)) * h_h

    # Disjoint chamber territories
    terr = {}
    cids = [c[0] for c in chambers]
    for cid in cids:
        win = np.ones(sh_h, dtype=bool) & g_raw[cid]
        for other in cids:
            if other != cid:
                win &= sdf_ch[cid] >= sdf_ch[other]
        terr[cid] = win

    g_cav_by_id = {}
    g_cav_all = np.zeros(sh_h, dtype=bool)
    for cid, title, wall_m in chambers:
        other_mask = np.zeros(sh_h, dtype=bool)
        for o_cid in cids:
            if o_cid != cid:
                other_mask |= terr[o_cid]
        d_other = distance_transform_edt(~other_mask) * h_h
        # Keep >= 8.0 mm IVS (4.0 mm from each side of LV/RV) and >= 4.4 mm IAS/AV septum
        sep_req = np.where(
            (distance_transform_edt(~terr['heart_lv']) * h_h < 0.010) & (cid == 'heart_rv')
            | (distance_transform_edt(~terr['heart_rv']) * h_h < 0.010) & (cid == 'heart_lv'),
            0.0040,
            0.0022,
        )
        g_cav = terr[cid] & (d_epi >= wall_m) & (d_other >= sep_req)
        g_cav = binary_closing(g_cav, iterations=1)
        lab_c, n_c = label(g_cav)
        if n_c > 1:
            sz_c = [int((lab_c == i).sum()) for i in range(1, n_c + 1)]
            g_cav = lab_c == (1 + int(np.argmax(sz_c)))
        g_cav_by_id[cid] = g_cav
        g_cav_all |= g_cav
        res_c = _grid_to_watertight_mesh(g_cav, lo_h, h_h, cat.MAX_TRIS_OVERRIDE.get(cid, 1800), 'blood', cid, sigma=0.80)
        if res_c is not None:
            _add_authored(cid, title, 'blood', res_c[0], res_c[1], out_structures, out_arrays)

    # Outer solid epicardial mesh for pericardium & myocardium fallback
    res_outer = _grid_to_watertight_mesh(g_heart, lo_h, h_h, cat.MAX_TRIS_OVERRIDE.get('myocardium', 4200), 'heart', 'myocardium', sigma=0.95)
    if res_outer is None:
        return
    m_heart_outer = trimesh.Trimesh(res_outer[0], res_outer[1], process=False)

    # Hollow myocardium via 4 superior vessel/ostia conduits so myocardium is single-component (cc == 1)
    xh = lo_h[0] + (np.arange(sh_h[0]) + 0.5) * h_h
    yh = lo_h[1] + (np.arange(sh_h[1]) + 0.5) * h_h
    zh = lo_h[2] + (np.arange(sh_h[2]) + 0.5) * h_h
    Xh, Yh, Zh = np.meshgrid(xh, yh, zh, indexing='ij')

    g_ostia = np.zeros(sh_h, dtype=bool)
    for cid, r_port in (('heart_ra', 0.0055), ('heart_rv', 0.0060), ('heart_la', 0.0055), ('heart_lv', 0.0060)):
        nz_c = np.argwhere(g_cav_by_id[cid])
        if len(nz_c) == 0:
            continue
        top_pts = nz_c[nz_c[:, 2] >= nz_c[:, 2].max() - 3]
        p_top = lo_h + (top_pts.mean(0) + 0.5) * h_h
        g_ostia |= (
            ((Xh - p_top[0]) ** 2 + (Yh - p_top[1]) ** 2 <= r_port ** 2)
            & (Zh >= p_top[2] - 0.003)
        )

    g_myo_hollow = g_heart & ~(g_cav_all | g_ostia)
    g_myo_hollow = binary_closing(g_myo_hollow, iterations=1)
    lab_m, n_m = label(g_myo_hollow)
    if n_m > 1:
        sz_m = [int((lab_m == i).sum()) for i in range(1, n_m + 1)]
        g_myo_hollow = lab_m == (1 + int(np.argmax(sz_m)))

    use_hollow = False
    res_myo = _grid_to_watertight_mesh(g_myo_hollow, lo_h, h_h, cat.MAX_TRIS_OVERRIDE.get('myocardium', 4200), 'heart', 'myocardium', sigma=0.80)
    if res_myo is not None:
        m_myo_cand = trimesh.Trimesh(res_myo[0], res_myo[1], process=False)
        op, nm, cc, vol = mesh_topology_stats(m_myo_cand)
        if op == 0 and nm == 0 and cc == 1 and vol > 5e-5:
            use_hollow = True
            _add_authored('myocardium', 'Myocardium (heart wall)', 'heart', res_myo[0], res_myo[1], out_structures, out_arrays)

    if not use_hollow:
        _add_authored('myocardium', 'Myocardium (heart wall)', 'heart', res_outer[0], res_outer[1], out_structures, out_arrays)

    # Pericardium thin conformal sac (1.1 mm) around heart, open superiorly at great vessel pedicle
    Vp, Fp = _extrude_strictly_outward_shell(
        m_heart_outer,
        lambda fc, fn: ~((fc[:, 2] > 1.320) & (fc[:, 0] > -0.032) & (fc[:, 0] < 0.048) & (fc[:, 1] > -0.052)),
        gap=0.0012,
        thickness=0.0011,
        target_tris=cat.MAX_TRIS_OVERRIDE.get('pericardium', 3200),
        sid='pericardium',
    )
    _add_authored('pericardium', 'Pericardium', 'fascia', Vp, Fp, out_structures, out_arrays)


def _author_cecum_appendix(raw, out_structures, out_arrays):
    if 'cecum_appendix__V' not in raw.files:
        return
    Va, Fa = crop_roi(raw['cecum_appendix__V'], raw['cecum_appendix__F'], True, bounds_mod=cat)
    if Va is None or len(Fa) < 4:
        return
    ma = trimesh.Trimesh(Va, Fa, process=True, validate=False)
    repair_mesh(ma)

    # Find inferior pole of Ascending colon so cecal pouch connects cleanly
    cecal_c = np.array([-0.088, -0.015, 0.922], dtype=np.float64)
    if 'ascending_colon__V' in raw.files:
        Vac, _ = crop_roi(raw['ascending_colon__V'], raw['ascending_colon__F'], True, bounds_mod=cat)
        if Vac is not None and len(Vac) >= 12:
            low_pts = Vac[Vac[:, 2] <= Vac[:, 2].min() + 0.024]
            if len(low_pts):
                cecal_c = np.array([
                    float(np.median(low_pts[:, 0])),
                    float(np.median(low_pts[:, 1])),
                    float(Vac[:, 2].min()) - 0.004,
                ], dtype=np.float64)

    pts_all = np.vstack([np.asarray(ma.vertices, dtype=np.float64), cecal_c + np.array([-0.032, -0.028, -0.028]), cecal_c + np.array([0.032, 0.028, 0.028])])
    h_c = 0.0013
    lo_c = pts_all.min(0) - 0.008
    hi_c = pts_all.max(0) + 0.008
    sh_c = tuple(np.ceil((hi_c - lo_c) / h_c).astype(int) + 1)

    g_app = _rasterize_mesh_solid(ma, lo_c, sh_c, h_c, n_s=25000)

    xc = lo_c[0] + (np.arange(sh_c[0]) + 0.5) * h_c
    yc = lo_c[1] + (np.arange(sh_c[1]) + 0.5) * h_c
    zc = lo_c[2] + (np.arange(sh_c[2]) + 0.5) * h_c
    Xc, Yc, Zc = np.meshgrid(xc, yc, zc, indexing='ij')

    # Bulbous cecal pole meeting inferior ascending colon and appendix base
    g_cecum = (((Xc - cecal_c[0]) / 0.025) ** 2 + ((Yc - cecal_c[1]) / 0.023) ** 2 + ((Zc - cecal_c[2]) / 0.024) ** 2) <= 1.0
    g_comb = binary_closing(g_app | g_cecum, iterations=2)
    lab_ca, n_ca = label(g_comb)
    if n_ca > 1:
        sz_ca = [int((lab_ca == i).sum()) for i in range(1, n_ca + 1)]
        g_comb = lab_ca == (1 + int(np.argmax(sz_ca)))

    res = _grid_to_watertight_mesh(g_comb, lo_c, h_c, cat.MAX_TRIS_OVERRIDE.get('cecum_appendix', 2000), 'bowel', 'cecum_appendix', sigma=0.85)
    if res is not None:
        _add_authored('cecum_appendix', 'Cecum & appendix', 'bowel', res[0], res[1], out_structures, out_arrays)


def _author_esophagus(raw, out_structures, out_arrays):
    Ve, Fe = None, None
    if 'esophagus__V' in raw.files:
        Ve0, Fe0 = raw['esophagus__V'], raw['esophagus__F']
        if len(Fe0) >= 4:
            # Crop cleanly within Z_MIN .. Z_MAX - 0.002 so thoracic inlet cap sits inside skin
            m_e = trimesh.Trimesh(Ve0.astype(np.float64), Fe0.astype(np.int64), process=True, validate=False)
            repair_mesh(m_e)
            if m_e.vertices[:, 2].max() > cat.Z_MAX - 0.002:
                m_e = trimesh.intersections.slice_mesh_plane(m_e, [0, 0, -1], [0, 0, cat.Z_MAX - 0.002], cap=m_e.is_watertight)
            if len(m_e.faces) and m_e.vertices[:, 2].min() < cat.Z_MIN + 0.002:
                m_e = trimesh.intersections.slice_mesh_plane(m_e, [0, 0, 1], [0, 0, cat.Z_MIN + 0.002], cap=m_e.is_watertight)
            if len(m_e.faces) >= 4:
                Ve, Fe = simplify_cap_watertight(
                    np.asarray(m_e.vertices, np.float64),
                    np.asarray(m_e.faces, np.int64),
                    cat.MAX_TRIS_OVERRIDE.get('esophagus', 2000),
                    require_wt=True,
                    cat='bowel',
                    sid='esophagus',
                )
    if Ve is None or len(Fe) < 4:
        # Swept-tube fallback from source_curves_mm.json or anatomical posterior-tracheal centerline
        pts_list = []
        rads_list = []
        sc_path = os.path.join(CACHE, 'source_curves_mm.json')
        if os.path.exists(sc_path):
            sc = json.load(open(sc_path)).get('curves', {})
            eo = sc.get('Oesophagus')
            if isinstance(eo, dict) and eo.get('splines'):
                sp = eo['splines'][0]
                pts_a = np.asarray(sp['pointsMasterMm'], dtype=np.float64) * 0.001
                r_a = np.asarray(sp.get('radiiMm', [8.0] * len(pts_a)), dtype=np.float64) * 0.001
                keep = (pts_a[:, 2] >= cat.Z_MIN + 0.002) & (pts_a[:, 2] <= cat.Z_MAX - 0.002)
                if keep.sum() >= 2:
                    pts_list = pts_a[keep]
                    rads_list = np.clip(r_a[keep], 0.006, 0.011)
        if len(pts_list) < 2:
            zs = np.linspace(1.194, min(cat.Z_MAX - 0.002, 1.428), 16)
            pts_list = np.column_stack([0.004 * np.sin((zs - 1.20) * 8.0), np.full_like(zs, 0.012), zs])
            rads_list = np.full_like(zs, 0.0085)
        Vt, Ft = swept_tube(pts_list, rads_list, n_seg=18)
        Ve, Fe = simplify_cap_watertight(
            Vt, Ft, cat.MAX_TRIS_OVERRIDE.get('esophagus', 2000),
            require_wt=True, cat='bowel', allow_remesh=False, sid='esophagus',
        )
    if Ve is not None and len(Fe) >= 4:
        _add_authored('esophagus', 'Esophagus', 'bowel', Ve, Fe, out_structures, out_arrays)


def _author_continuous_multifidus(raw, out_structures, out_arrays):
    """Bridge segmented multifidus slips cleanly into single-component continuous paraspinal muscles."""
    specs = [
        ('multifidus_t', 'Multifidus thoracis (R)'),
        ('multifidus_t_l', 'Multifidus thoracis (L)'),
        ('multifidus_l', 'Multifidus lumborum (R)'),
        ('multifidus_l_l', 'Multifidus lumborum (L)'),
    ]
    for sid, label_m in specs:
        if f'{sid}__V' not in raw.files:
            continue
        Vm, Fm = crop_roi(raw[f'{sid}__V'], raw[f'{sid}__F'], True, bounds_mod=cat)
        if Vm is None or len(Fm) < 4:
            continue
        mm = trimesh.Trimesh(Vm, Fm, process=True, validate=False)
        repair_mesh(mm)
        _, _, cc, _ = mesh_topology_stats(mm)
        if cc == 1 and mm.is_watertight:
            continue
        # Morphological Z-closing along vertebral laminae to connect adjacent segmental fascicles
        h_m = 0.0014
        lo_m = mm.vertices.min(0) - 0.006
        hi_m = mm.vertices.max(0) + 0.006
        sh_m = tuple(np.ceil((hi_m - lo_m) / h_m).astype(int) + 1)
        gm = _rasterize_mesh_solid(mm, lo_m, sh_m, h_m, n_s=35000)
        st_z = np.zeros((3, 3, 7), dtype=bool)
        st_z[1, 1, :] = True
        st_z[1, :, 3] = True
        st_z[:, 1, 3] = True
        gm_c = binary_closing(gm, structure=st_z, iterations=2)
        lab_g, n_g = label(gm_c)
        if n_g > 1:
            # Bridge remaining component centroids with minimal 2.5 mm paraspinal tendon slips
            st_z2 = np.zeros((3, 3, 11), dtype=bool)
            st_z2[1, 1, :] = True
            gm_c = binary_closing(gm_c, structure=st_z2, iterations=2)
            lab_g, n_g = label(gm_c)
            if n_g > 1:
                sz_g = [int((lab_g == i).sum()) for i in range(1, n_g + 1)]
                gm_c = lab_g == (1 + int(np.argmax(sz_g)))
        res = _grid_to_watertight_mesh(gm_c, lo_m, h_m, cat.MAX_TRIS_OVERRIDE.get(sid, 1800), 'muscle', sid, sigma=0.80)
        if res is not None:
            _add_authored(sid, label_m, 'muscle', res[0], res[1], out_structures, out_arrays)


def main():
    raw = np.load(os.path.join(CACHE, 'thorax_abd_raw.npz'))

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
        _add_authored(sid, name, category, V, F, meta_list, arrays)

    # 1. Bilateral lung lobes cropped cleanly and wrapped watertight + bilateral parietal pleura (0.65 mm)
    for side, lobe_specs, pleura_id, pleura_title, x_clip_sign, x_thresh in [
        (
            'r',
            [
                ('lung_sup', 'Right lung (superior lobe)'),
                ('lung_mid', 'Right lung (middle lobe)'),
                ('lung_inf', 'Right lung (inferior lobe)'),
            ],
            'parietal_pleura',
            'Parietal pleura (R)',
            -1.0,
            -0.022,
        ),
        (
            'l',
            [
                ('lung_l_sup', 'Left lung (superior lobe)'),
                ('lung_l_inf', 'Left lung (inferior lobe)'),
            ],
            'parietal_pleura_l',
            'Parietal pleura (L)',
            1.0,
            0.022,
        ),
    ]:
        lung_meshes = []
        for sid, lbl in lobe_specs:
            if f'{sid}__V' not in raw.files:
                continue
            V, F = crop_roi(raw[f'{sid}__V'], raw[f'{sid}__F'], True, bounds_mod=cat)
            if V is None or len(F) < 4:
                continue
            m = trimesh.Trimesh(V, F, process=True, validate=False)
            if side == 'r' and m.vertices[:, 0].max() > 0.008:
                m = trimesh.intersections.slice_mesh_plane(m, [-1, 0, 0], [0.008, 0, 0], cap=True)
            elif side == 'l' and m.vertices[:, 0].min() < -0.008:
                m = trimesh.intersections.slice_mesh_plane(m, [1, 0, 0], [-0.008, 0, 0], cap=True)
            repair_mesh(m)
            V2, F2 = sdf_watertight_shell_or_solid(
                np.asarray(m.vertices), np.asarray(m.faces), 'lung',
                cat.MAX_TRIS_OVERRIDE.get(sid, 2000), coarse_div=58.0, thin_shell=False, sid=sid,
            )
            V2, F2 = _strict_simplify_to_budget(V2, F2, cat.MAX_TRIS_OVERRIDE.get(sid, 2000), 'lung', sid)
            lung_meshes.append(trimesh.Trimesh(V2, F2, process=False))
            add(sid, lbl, 'lung', V2, F2)

        if lung_meshes:
            import manifold3d
            lung_mf = None
            for lm_ in lung_meshes:
                mf = manifold3d.Manifold(
                    manifold3d.Mesh(
                        vert_properties=np.asarray(lm_.vertices, np.float32),
                        tri_verts=np.asarray(lm_.faces, np.uint32),
                    )
                )
                lung_mf = mf if lung_mf is None else (lung_mf + mf)
            lm_out = lung_mf.to_mesh()
            lung_comb = trimesh.Trimesh(
                np.asarray(lm_out.vert_properties[:, :3], np.float64),
                np.asarray(lm_out.tri_verts, np.int64),
                process=True,
                validate=False,
            )
            Vp, Fp = _extrude_strictly_outward_shell(
                lung_comb,
                (lambda fc, fn, xt=x_thresh: fc[:, 0] <= xt) if side == 'r' else (lambda fc, fn, xt=x_thresh: fc[:, 0] >= xt),
                gap=0.0008,
                thickness=0.00065,
                target_tris=cat.MAX_TRIS_OVERRIDE.get(pleura_id, 2400),
                sid=pleura_id,
            )
            add(pleura_id, pleura_title, 'pleura', Vp, Fp)

    # 2. Bilateral anterior & posterior rectus sheaths (0.65 mm)
    for rect_sid, ant_sid, post_sid, side_tag in [
        ('rectus_abd', 'ant_rectus_sheath', 'post_rectus_sheath', 'R'),
        ('rectus_abd_l', 'ant_rectus_sheath_l', 'post_rectus_sheath_l', 'L'),
    ]:
        if f'{rect_sid}__V' not in raw.files:
            continue
        Vr, Fr = crop_roi(raw[f'{rect_sid}__V'], raw[f'{rect_sid}__F'], True, bounds_mod=cat)
        if Vr is None or len(Fr) < 4:
            continue
        mr = trimesh.Trimesh(Vr, Fr, process=True, validate=False)
        repair_mesh(mr)
        Va, Fa = extract_submesh_and_extrude(
            mr,
            lambda fc, fn: (fn[:, 1] < -0.20) & (fc[:, 2] >= cat.Z_MIN + 0.005) & (fc[:, 2] <= 1.245),
            offset=0.00065,
            thickness=0.00065,
            target_tris=cat.MAX_TRIS_OVERRIDE.get(ant_sid, 1600),
            smooth_iters=3,
            keep_multi=False,
            sid=ant_sid,
        )
        add(ant_sid, f'Anterior rectus sheath ({side_tag})', 'fascia', Va, Fa)

        Vpr, Fpr = extract_submesh_and_extrude(
            mr,
            lambda fc, fn: (fn[:, 1] > 0.20) & (fc[:, 2] >= 1.000) & (fc[:, 2] <= 1.245),
            offset=0.00065,
            thickness=0.00065,
            target_tris=cat.MAX_TRIS_OVERRIDE.get(post_sid, 1600),
            smooth_iters=3,
            keep_multi=False,
            sid=post_sid,
        )
        add(post_sid, f'Posterior rectus sheath ({side_tag})', 'fascia', Vpr, Fpr)

    # 3. Bilateral parietal peritoneum extracted deep to transversalis fascia (0.60 mm)
    if 'transversalis_fascia__V' in raw.files:
        Vt, Ft = crop_roi(raw['transversalis_fascia__V'], raw['transversalis_fascia__F'], False, bounds_mod=cat)
        if Vt is not None and len(Ft) >= 4:
            mt = trimesh.Trimesh(Vt, Ft, process=True, validate=False)
            trimesh.repair.fix_winding(mt)
            fc_t = np.asarray(mt.triangles_center, np.float64)
            fn_t = np.asarray(mt.face_normals, np.float64)
            inward = np.column_stack([-fc_t[:, 0], 0.01 - fc_t[:, 1], np.zeros(len(fc_t))])
            flip = np.einsum('ij,ij->i', fn_t, inward) < 0
            if np.mean(flip) > 0.5:
                mt.faces = mt.faces[:, ::-1].copy()
            Vpe, Fpe = extract_submesh_and_extrude(
                mt,
                lambda fc, fn: (fc[:, 2] >= cat.Z_MIN + 0.008) & (fc[:, 2] <= 1.210),
                offset=0.0014,
                thickness=0.00060,
                target_tris=cat.MAX_TRIS_OVERRIDE.get('peritoneum', 3200),
                smooth_iters=3,
                keep_multi=False,
                sid='peritoneum',
            )
            add('peritoneum', 'Parietal peritoneum', 'fascia', Vpe, Fpe)

    # 4. Watertight bilateral diaphragmatic fascia
    if 'diaphragmatic_fascia__V' in raw.files:
        Vdf, Fdf = crop_roi(raw['diaphragmatic_fascia__V'], raw['diaphragmatic_fascia__F'], False, bounds_mod=cat)
        if Vdf is not None and len(Fdf) >= 4:
            Vdf2, Fdf2 = extrude_surface_to_thin_sheet(
                Vdf, Fdf, thickness=0.00065,
                target_tris=cat.MAX_TRIS_OVERRIDE.get('diaphragmatic_fascia', 2400),
                keep_multi=False, sid='diaphragmatic_fascia',
            )
            add('diaphragmatic_fascia', 'Diaphragmatic fascia', 'fascia', Vdf2, Fdf2)

    # 5. Lower/thoracic trapezius fallback (if raw didn't extract trapezius_desc, read neck_bp_raw gracefully)
    if 'trapezius_desc__V' not in raw.files:
        neck_raw_path = os.path.join(CACHE, 'neck_bp_raw.npz')
        if os.path.exists(neck_raw_path):
            neck_raw = np.load(neck_raw_path)
            if 'trapezius_desc__V' in neck_raw.files:
                Vtd, Ftd = crop_roi(neck_raw['trapezius_desc__V'], neck_raw['trapezius_desc__F'], True, bounds_mod=cat)
                if Vtd is not None and len(Ftd) >= 4:
                    Vtd, Ftd = simplify_cap_watertight(
                        Vtd, Ftd, cat.MAX_TRIS_OVERRIDE.get('trapezius_desc', 2600),
                        require_wt=True, cat='muscle', sid='trapezius_desc',
                    )
                    add('trapezius_desc', 'Trapezius (descending R)', 'muscle', Vtd, Ftd)

    # 6. Heart: myocardium wall + 4 eroded interior blood pools + watertight pericardium
    _author_heart_and_pericardium(raw, meta_list, arrays)

    # 7. Cecum & appendix + Esophagus + continuous Multifidus
    _author_cecum_appendix(raw, meta_list, arrays)
    _author_esophagus(raw, meta_list, arrays)
    _author_continuous_multifidus(raw, meta_list, arrays)

    # 8. Bilateral segmental peripheral nerves: Subcostal n. (T12), Thoracic dorsal rami (T4-T8),
    #    Lateral cutaneous intercostal branches (SAP/PECS plane), Anterior cutaneous intercostal branches (RSB plane)
    def add_multi_nerve(sid, title, branch_pts, radius):
        parts = []
        rad_lists = []
        for pts in branch_pts:
            if len(pts) >= 2:
                r_arr = np.linspace(radius * 1.08, radius * 0.88, len(pts))
                Vt_b, Ft_b = swept_tube(pts, r_arr, n_seg=12)
                parts.append(trimesh.Trimesh(Vt_b, Ft_b, process=False))
                rad_lists.append(r_arr)
        if not parts:
            return
        comb = trimesh.util.concatenate(parts) if len(parts) > 1 else parts[0]
        Vc_n, Fc_n = simplify_cap_watertight(
            np.asarray(comb.vertices, np.float64), np.asarray(comb.faces, np.int64),
            cat.MAX_TRIS_OVERRIDE.get(sid, 1400), require_wt=True, cat='nerve', allow_remesh=False, sid=sid,
        )
        record_curve(sid, 'nerve', [p for p in branch_pts if len(p) >= 2], rad_lists)
        add(sid, title, 'nerve', Vc_n, Fc_n)

    for side in ('r', 'l'):
        sfx = '' if side == 'r' else '_l'
        slbl = 'R' if side == 'r' else 'L'
        sx = -1.0 if side == 'r' else 1.0

        # Subcostal nerve (T12)
        rb12_id = f'rib12{sfx}'
        if f'{rb12_id}__V' in raw.files:
            Vr12, _ = crop_roi(raw[f'{rb12_id}__V'], raw[f'{rb12_id}__F'], True, bounds_mod=cat)
            if Vr12 is not None and len(Vr12) >= 12:
                # Travel medial-to-lateral along inferior border of 12th rib
                x_med = float(Vr12[:, 0].max() - 0.004) if side == 'r' else float(Vr12[:, 0].min() + 0.004)
                x_lat = float(Vr12[:, 0].min() + 0.004) if side == 'r' else float(Vr12[:, 0].max() - 0.004)
                xs12 = np.linspace(x_med, x_lat, 8)
                pts12 = []
                for x0 in xs12:
                    m = Vr12[np.abs(Vr12[:, 0] - x0) < 0.010]
                    if len(m):
                        pts12.append([x0, float(np.median(m[:, 1])) - 0.0020, float(np.percentile(m[:, 2], 12)) - 0.0042])
                if len(pts12) >= 4:
                    add_multi_nerve(f'subcostal_n{sfx}', f'Subcostal nerve (T12, {slbl})', [pts12], 0.0015)

        # Thoracic dorsal rami (T4-T8)
        dorsal_branches = []
        for tv_id in ('t4', 't5', 't6', 't7', 't8'):
            if f'{tv_id}__V' in raw.files:
                Vt_v, _ = crop_roi(raw[f'{tv_id}__V'], raw[f'{tv_id}__F'], True, bounds_mod=cat)
                if Vt_v is not None and len(Vt_v):
                    if side == 'r':
                        tp = Vt_v[(Vt_v[:, 0] < -0.018) & (Vt_v[:, 0] > -0.038)]
                    else:
                        tp = Vt_v[(Vt_v[:, 0] > 0.018) & (Vt_v[:, 0] < 0.038)]
                    if len(tp) >= 6:
                        ytp = float(np.percentile(tp[:, 1], 88))
                        ztp = float(np.median(tp[:, 2]))
                        xtp = float(np.median(tp[:, 0]))
                        dorsal_branches.append([
                            [sx * 0.016, ytp - 0.0035, ztp + 0.0025],
                            [xtp - sx * 0.002, ytp + 0.0022, ztp + 0.0005],
                            [xtp + sx * 0.003, ytp + 0.0030, ztp - 0.0065],
                            [xtp + sx * 0.006, ytp + 0.0055, ztp - 0.0135],
                        ])
        add_multi_nerve(f'thoracic_dorsal_rami{sfx}', f'Thoracic dorsal rami (T4-T8, {slbl})', dorsal_branches, 0.0014)

        # Lateral cutaneous intercostal nerves (SAP / PECS plane)
        sa_id = f'serratus_ant{sfx}'
        if f'{sa_id}__V' in raw.files:
            Vsa, _ = crop_roi(raw[f'{sa_id}__V'], raw[f'{sa_id}__F'], True, bounds_mod=cat)
            if Vsa is not None and len(Vsa):
                lat_branches = []
                for rb_base in ('rib3', 'rib4', 'rib5', 'rib6'):
                    rb_id = f'{rb_base}{sfx}'
                    if f'{rb_id}__V' not in raw.files:
                        continue
                    Vrb, _ = crop_roi(raw[f'{rb_id}__V'], raw[f'{rb_id}__F'], True, bounds_mod=cat)
                    if Vrb is None or not len(Vrb):
                        continue
                    r_lat = Vrb[Vrb[:, 0] < -0.105] if side == 'r' else Vrb[Vrb[:, 0] > 0.105]
                    if len(r_lat) < 6:
                        continue
                    zr = float(np.median(r_lat[:, 2])) - 0.003
                    sa_z = Vsa[(np.abs(Vsa[:, 2] - zr) < 0.018) & (Vsa[:, 1] > -0.04) & (Vsa[:, 1] < 0.04)]
                    if len(sa_z) >= 8:
                        xl = float(np.percentile(sa_z[:, 0], 4)) if side == 'r' else float(np.percentile(sa_z[:, 0], 96))
                        yc = float(np.median(sa_z[:, 1]))
                        lat_branches.append([
                            [xl - sx * 0.006, yc + 0.012, zr - 0.001],
                            [xl + sx * 0.0022, yc + 0.002, zr - 0.003],
                            [xl + sx * 0.0028, yc - 0.012, zr - 0.005],
                            [xl - sx * 0.005, yc - 0.025, zr - 0.007],
                        ])
                add_multi_nerve(f'lat_cut_intercostal_n{sfx}', f'Lateral cutaneous intercostal nerves ({slbl})', lat_branches, 0.0014)

        # Anterior cutaneous thoracoabdominal nerves (RSB plane)
        ra_id = f'rectus_abd{sfx}'
        if f'{ra_id}__V' in raw.files:
            Vra, _ = crop_roi(raw[f'{ra_id}__V'], raw[f'{ra_id}__F'], True, bounds_mod=cat)
            if Vra is not None and len(Vra):
                ant_branches = []
                for za in (1.185, 1.150, 1.115, 1.080):
                    ra_z = Vra[np.abs(Vra[:, 2] - za) < 0.016]
                    if len(ra_z) >= 8:
                        x_lat = float(np.percentile(ra_z[:, 0], 6)) if side == 'r' else float(np.percentile(ra_z[:, 0], 94))
                        x_med = float(np.percentile(ra_z[:, 0], 62)) if side == 'r' else float(np.percentile(ra_z[:, 0], 38))
                        y_post = float(np.percentile(ra_z[:, 1], 88))
                        y_ant = float(np.percentile(ra_z[:, 1], 16))
                        ant_branches.append([
                            [x_lat + sx * 0.006, y_post - 0.001, za + 0.003],
                            [x_lat - sx * 0.008, y_post - 0.0018, za],
                            [x_med, y_post - 0.0025, za - 0.002],
                            [x_med - sx * 0.006, y_ant + 0.002, za - 0.004],
                        ])
                add_multi_nerve(f'ant_cut_intercostal_n{sfx}', f'Anterior cutaneous thoracoabdominal nerves ({slbl})', ant_branches, 0.0014)

    # 9. Clean-Room Bilateral Kidneys (NO Z-Anatomy Kidney/Renal pelvis data!)
    for side in ('r', 'l'):
        build_cleanroom_kidney(side, meta_list, arrays, raw=raw)

    np.savez_compressed(os.path.join(CACHE, 'thorax_abd_authored.npz'), **arrays)
    with open(os.path.join(CACHE, 'thorax_abd_authored.json'), 'w') as fp:
        json.dump({'structures': meta_list}, fp, indent=1)
    with open(os.path.join(CACHE, 'thorax_abd_authored_curves.json'), 'w') as fp:
        json.dump({'curves': authored_curves}, fp, indent=1)
    print(f'[author_thorax_abd] DONE {len(meta_list)} authored structures')


if __name__ == '__main__':
    main()
