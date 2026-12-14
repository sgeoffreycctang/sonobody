"""Author clean watertight lungs, parietal pleura, rectus sheaths & peritoneum for thorax_abd.

Reads .cache/thorax_abd_raw.npz -> writes .cache/thorax_abd_authored.{npz,json}.
"""
import json
import os
import sys
import numpy as np
import trimesh
from scipy.ndimage import distance_transform_edt
from skimage.measure import marching_cubes

PIPE_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(PIPE_DIR)
CACHE = os.path.join(ROOT, '.cache')
sys.path.insert(0, PIPE_DIR)

import catalog_thorax_abd as cat  # noqa: E402
from process_pod import crop_roi  # noqa: E402
from process_neck_bp import sdf_watertight_shell_or_solid, simplify_cap_watertight, repair_mesh  # noqa: E402


def patch_to_watertight_sheet(pts, nrms, offset=0.0012, half_thick=0.0011, pitch=0.0018):
    """Turn oriented surface samples into a crisp watertight thin fascial sheet via SDF."""
    if len(pts) < 16:
        return None, None
    c_pts = pts + offset * nrms
    lo = c_pts.min(0) - half_thick - 3 * pitch
    hi = c_pts.max(0) + half_thick + 3 * pitch
    shape = np.ceil((hi - lo) / pitch).astype(int) + 1
    # Cap resolution for speed while keeping <= 2.2 mm accuracy
    while np.prod(shape) > 14_000_000:
        pitch *= 1.15
        shape = np.ceil((hi - lo) / pitch).astype(int) + 1
    grid = np.zeros(shape, dtype=bool)
    idx = np.clip(np.floor((c_pts - lo) / pitch + 0.5).astype(int), 0, shape - 1)
    grid[idx[:, 0], idx[:, 1], idx[:, 2]] = True
    dist = distance_transform_edt(~grid) * pitch
    sdf = dist - half_thick
    sdf = np.pad(sdf, 2, constant_values=half_thick + pitch)
    lo_pad = lo - 2 * pitch
    V, F, _, _ = marching_cubes(sdf, level=0.0, spacing=(pitch, pitch, pitch))
    V = V + lo_pad
    m = trimesh.Trimesh(V, F, process=True, validate=False)
    repair_mesh(m)
    if m.volume < 0:
        m.faces = m.faces[:, ::-1]
    return np.asarray(m.vertices, np.float64), np.asarray(m.faces, np.int64)


def mesh_shell_outside(meshes, gap=0.0012, thick=0.0022, pitch=0.0020):
    """Build an outer conformal watertight shell enclosing the union of solid meshes."""
    comb = trimesh.util.concatenate(meshes)
    lo = comb.vertices.min(0) - gap - thick - 4 * pitch
    hi = comb.vertices.max(0) + gap + thick + 4 * pitch
    shape = np.ceil((hi - lo) / pitch).astype(int) + 1
    while np.prod(shape) > 12_000_000:
        pitch *= 1.15
        shape = np.ceil((hi - lo) / pitch).astype(int) + 1
    pts_list = []
    for m in meshes:
        pts, _ = trimesh.sample.sample_surface(m, max(4000, len(m.faces) * 2))
        pts_list.append(pts)
    all_pts = np.vstack(pts_list)
    occ = np.zeros(shape, dtype=bool)
    idx = np.clip(np.floor((all_pts - lo) / pitch + 0.5).astype(int), 0, shape - 1)
    occ[idx[:, 0], idx[:, 1], idx[:, 2]] = True
    # Fill interior per-Z slice by convex/watertight check or sample containment
    # Using surface distance shell directly around cropped solid lung surface:
    d_surf = distance_transform_edt(~occ) * pitch
    # Evaluate inside vs outside for voxels near lung using signed proximity to nearest combined mesh
    near_mask = d_surf <= (gap + thick + pitch * 2.5)
    # Offset surface points outward along local normals so the shell sits strictly outside ribs-facing side too
    pts_out = []
    for m in meshes:
        p, fi = trimesh.sample.sample_surface(m, max(5000, len(m.faces) * 2))
        fn = m.face_normals[fi]
        pts_out.append(p + (gap + 0.5 * thick) * fn)
    s_pts = np.vstack(pts_out)
    # Keep right side + inferiorly above diaphragm dome
    s_pts = s_pts[s_pts[:, 0] <= 0.006]
    s_occ = np.zeros(shape, dtype=bool)
    s_idx = np.clip(np.floor((s_pts - lo) / pitch + 0.5).astype(int), 0, shape - 1)
    s_occ[s_idx[:, 0], s_idx[:, 1], s_idx[:, 2]] = True
    sdf = distance_transform_edt(~s_occ) * pitch - (0.5 * thick)
    sdf = np.pad(sdf, 2, constant_values=thick + pitch)
    lo_pad = lo - 2 * pitch
    V, F, _, _ = marching_cubes(sdf, level=0.0, spacing=(pitch, pitch, pitch))
    V = V + lo_pad
    m = trimesh.Trimesh(V, F, process=True, validate=False)
    repair_mesh(m)
    if m.volume < 0:
        m.faces = m.faces[:, ::-1]
    return np.asarray(m.vertices, np.float64), np.asarray(m.faces, np.int64)


def main():
    raw = np.load(os.path.join(CACHE, 'thorax_abd_raw.npz'))
    raw_meta = json.load(open(os.path.join(CACHE, 'thorax_abd_raw.json')))
    by_id = {s['id']: s for s in raw_meta['structures']}

    arrays = {}
    meta_list = []

    def add(sid, name, category, V, F):
        arrays[f'{sid}__V'] = np.asarray(V, dtype=np.float32)
        arrays[f'{sid}__F'] = np.asarray(F, dtype=np.int32)
        arrays[f'{sid}__FL'] = np.zeros(len(F), dtype=np.uint8)
        meta_list.append({
            'id': sid, 'name': name, 'category': category, 'is_curve': False,
            'verts': int(len(V)), 'tris': int(len(F)), 'note': '',
        })
        print(f'[author_thorax_abd] {sid:22s} ({category}) V={len(V)} F={len(F)}')

    # 1. Right lung lobes cropped cleanly and wrapped watertight
    lung_meshes = []
    for sid, label in [
        ('lung_sup', 'Right lung (superior lobe)'),
        ('lung_mid', 'Right lung (middle lobe)'),
        ('lung_inf', 'Right lung (inferior lobe)'),
    ]:
        if f'{sid}__V' not in raw.files:
            continue
        V, F = crop_roi(raw[f'{sid}__V'], raw[f'{sid}__F'], True, bounds_mod=cat)
        if V is None or len(F) < 4:
            continue
        # Ensure capped & strictly right side (X <= 0.008)
        m = trimesh.Trimesh(V, F, process=True, validate=False)
        if m.vertices[:, 0].max() > 0.008:
            m = trimesh.intersections.slice_mesh_plane(m, [-1, 0, 0], [0.008, 0, 0], cap=True)
        repair_mesh(m)
        V2, F2 = sdf_watertight_shell_or_solid(
            np.asarray(m.vertices), np.asarray(m.faces), 'lung',
            cat.MAX_TRIS_OVERRIDE.get(sid, 2000), thin_shell=False,
        )
        m2 = trimesh.Trimesh(V2, F2, process=False)
        lung_meshes.append(m2)
        add(sid, label, 'lung', V2, F2)

    # 2. Parietal pleura outer conformal hyperechoic shell around right lung
    if lung_meshes:
        Vp, Fp = mesh_shell_outside(lung_meshes, gap=0.0014, thick=0.0020, pitch=0.0020)
        Vp, Fp = simplify_cap_watertight(Vp, Fp, cat.MAX_TRIS_OVERRIDE.get('parietal_pleura', 2800), require_wt=True, cat='pleura')
        add('parietal_pleura', 'Parietal pleura', 'pleura', Vp, Fp)

    # 3. Anterior & posterior rectus sheaths synthesized from Rectus abdominis + Linea alba
    if 'rectus_abd__V' in raw.files:
        Vr, Fr = crop_roi(raw['rectus_abd__V'], raw['rectus_abd__F'], True, bounds_mod=cat)
        mr = trimesh.Trimesh(Vr, Fr, process=True, validate=False)
        pts_r, fi_r = trimesh.sample.sample_surface(mr, 18000)
        fn_r = mr.face_normals[fi_r]

        # Anterior rectus sheath: anterior aspect of rectus_abd (Blender -Y normal)
        ant_mask = (fn_r[:, 1] < -0.22) & (pts_r[:, 2] >= cat.Z_MIN + 0.005) & (pts_r[:, 2] <= 1.245)
        pts_ant = pts_r[ant_mask]
        nrm_ant = fn_r[ant_mask]
        Va, Fa = patch_to_watertight_sheet(pts_ant, nrm_ant, offset=0.0014, half_thick=0.0010, pitch=0.0016)
        if Va is not None:
            Va, Fa = simplify_cap_watertight(Va, Fa, cat.MAX_TRIS_OVERRIDE.get('ant_rectus_sheath', 1800), require_wt=True, cat='fascia')
            add('ant_rectus_sheath', 'Anterior rectus sheath', 'fascia', Va, Fa)

        # Posterior rectus sheath: posterior aspect of rectus_abd above arcuate line (z >= 1.00)
        post_mask = (fn_r[:, 1] > 0.22) & (pts_r[:, 2] >= 1.000) & (pts_r[:, 2] <= 1.245)
        pts_post = pts_r[post_mask]
        nrm_post = fn_r[post_mask]
        Vpr, Fpr = patch_to_watertight_sheet(pts_post, nrm_post, offset=0.0014, half_thick=0.0010, pitch=0.0016)
        if Vpr is not None:
            Vpr, Fpr = simplify_cap_watertight(Vpr, Fpr, cat.MAX_TRIS_OVERRIDE.get('post_rectus_sheath', 1800), require_wt=True, cat='fascia')
            add('post_rectus_sheath', 'Posterior rectus sheath', 'fascia', Vpr, Fpr)

    # 4. Parietal peritoneum synthesized inside transversalis fascia + deep rectus aspect
    peri_pts = []
    peri_nrms = []
    if 'transversalis_fascia__V' in raw.files:
        Vt, Ft = crop_roi(raw['transversalis_fascia__V'], raw['transversalis_fascia__F'], False, bounds_mod=cat)
        if Vt is not None and len(Ft) >= 4:
            mt = trimesh.Trimesh(Vt, Ft, process=True, validate=False)
            pt_t, fi_t = trimesh.sample.sample_surface(mt, 18000)
            fn_t = mt.face_normals[fi_t]
            # Direct inward normal toward midline abdominal core (0, 0.01, z)
            inward = np.column_stack([-pt_t[:, 0], 0.01 - pt_t[:, 1], np.zeros(len(pt_t))])
            inward /= np.maximum(np.linalg.norm(inward, axis=1, keepdims=True), 1e-6)
            keep = (pt_t[:, 0] <= 0.025) & (pt_t[:, 2] >= cat.Z_MIN + 0.008) & (pt_t[:, 2] <= 1.21)
            peri_pts.append(pt_t[keep])
            peri_nrms.append(inward[keep])
    if peri_pts:
        Vpe, Fpe = patch_to_watertight_sheet(
            np.vstack(peri_pts), np.vstack(peri_nrms),
            offset=0.0026, half_thick=0.0009, pitch=0.0019,
        )
        if Vpe is not None:
            Vpe, Fpe = simplify_cap_watertight(Vpe, Fpe, cat.MAX_TRIS_OVERRIDE.get('peritoneum', 2600), require_wt=True, cat='fascia')
            add('peritoneum', 'Parietal peritoneum', 'fascia', Vpe, Fpe)

    np.savez_compressed(os.path.join(CACHE, 'thorax_abd_authored.npz'), **arrays)
    with open(os.path.join(CACHE, 'thorax_abd_authored.json'), 'w') as fp:
        json.dump({'structures': meta_list}, fp, indent=1)
    print(f'[author_thorax_abd] DONE {len(meta_list)} authored structures')


if __name__ == '__main__':
    main()
