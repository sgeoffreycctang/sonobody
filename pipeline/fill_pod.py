"""Generalized compartment fill for regional pods (thorax_abd, spine_pain, lower_limb).

Closes artificial inter-muscular fat voids via bounded geodesic voxel dilation inside the pod's
skin minus a 1.3 mm subcutaneous layer, blocked by bone, vessels, nerves, glands, lungs, and fasciae.
Writes .cache/<pod>_filled.npz ({sid}__V/__F/__FL in Blender world coords, 100% watertight).
"""
import argparse
import importlib
import json
import os
import sys
import time
import numpy as np
import trimesh
from scipy import ndimage
from scipy.spatial import cKDTree
from skimage import measure

PIPE_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(PIPE_DIR)
CACHE = os.path.join(ROOT, '.cache')
sys.path.insert(0, PIPE_DIR)

from process_neck_bp import clean_manifold_components, simplify_cap_watertight  # noqa: E402
from process_pod import crop_roi  # noqa: E402

POD_GROWERS = {
    'head_face': {
        'masseter_sup': 3.5, 'masseter_deep': 3.2, 'temporalis': 3.5,
        'lat_pterygoid_inf': 3.0, 'med_pterygoid': 3.2, 'scm': 3.5,
        'trapezius_desc': 3.5, 'splenius_cap': 3.5, 'semispinalis_cap': 3.5,
        'obliquus_inf_cap': 3.2,
    },
    'thorax_abd': {
        'pec_maj_stern': 4.8, 'pec_maj_clav': 4.8, 'pec_minor': 4.2, 'serratus_ant': 4.5,
        'lat_dorsi': 4.5, 'trapezius_desc': 4.8, 'trapezius_trans': 4.2,
        'rhomboid_maj': 4.5, 'rhomboid_min': 4.0,
        'iliocostalis_t': 5.2, 'iliocostalis_l': 5.5, 'longissimus_t': 5.5, 'spinalis_t': 4.2,
        'ext_obl': 4.2, 'int_obl': 4.2, 'trans_abd': 4.0, 'rectus_abd': 5.0,
        'quad_lumb': 5.0, 'psoas_major': 5.2,
    },
    'spine_pain': {
        'multifidus_r': 6.5, 'multifidus_l': 6.5,
        'longissimus_r': 6.0, 'longissimus_l': 6.0,
        'iliocostalis_r': 5.8, 'iliocostalis_l': 5.8,
        'glut_max_r': 5.8, 'glut_max_l': 5.8,
        'psoas_r': 5.2, 'psoas_l': 5.2,
    },
    'lower_limb': {
        'sartorius': 4.5, 'vastus_med': 5.8, 'vastus_lat': 5.8, 'vastus_int': 5.5, 'rectus_fem': 5.2,
        'adductor_long': 5.5, 'adductor_mag': 5.8, 'gracilis': 4.5,
        'biceps_fem_long': 5.2, 'biceps_fem_short': 4.8, 'semimembranosus': 5.2, 'semitendinosus': 4.8,
        'gastroc_med': 5.2, 'gastroc_lat': 5.0, 'soleus': 5.2,
        'tibialis_post': 4.5, 'fdl': 4.0, 'fhl': 4.0,
    },
}


def compute_roi(cat_mod, by_sid, pad=0.008):
    """Derive voxel ROI matching catalog bounds / authored muscles."""
    pts = []
    for sid, (s, src) in by_sid.items():
        if s['category'] in ('muscle', 'bone'):
            V = src[f'{sid}__V']
            if len(V):
                pts.append(V.min(0))
                pts.append(V.max(0))
    arr = np.vstack(pts)
    lo = arr.min(0) - pad
    hi = arr.max(0) + pad
    if getattr(cat_mod, 'X_MIN', None) is not None:
        lo[0] = max(lo[0], float(cat_mod.X_MIN) - pad)
    if getattr(cat_mod, 'X_MAX', None) is not None:
        hi[0] = min(hi[0], float(cat_mod.X_MAX) + pad)
    if getattr(cat_mod, 'Y_MIN', None) is not None:
        lo[1] = max(lo[1], float(cat_mod.Y_MIN) - pad)
    if getattr(cat_mod, 'Y_MAX', None) is not None:
        hi[1] = min(hi[1], float(cat_mod.Y_MAX) + pad)
    lo[2] = max(lo[2], float(cat_mod.Z_MIN) - pad)
    hi[2] = min(hi[2], float(cat_mod.Z_MAX) + pad)
    return np.vstack([lo, hi])


def surface_vox(V, F, roi, H, shape):
    m = trimesh.Trimesh(V, F, process=False)
    if len(m.faces) < 4 or m.area < 1e-8:
        return np.zeros(shape, bool)
    n = int(min(1.5e6, max(8000, m.area / (0.45 * H) ** 2)))
    pts, _ = trimesh.sample.sample_surface(m, n, seed=1)
    pts = np.vstack([pts, V])
    ijk = np.floor((pts - roi[0]) / H).astype(int)
    ok = np.all((ijk >= 0) & (ijk < np.array(shape)), axis=1)
    g = np.zeros(shape, bool)
    g[tuple(ijk[ok].T)] = True
    return g


def solid_vox(V, F, roi, H, shape):
    s = surface_vox(V, F, roi, H, shape)
    s_dil = ndimage.binary_dilation(s, iterations=1)
    filled = ndimage.binary_fill_holes(s_dil)
    # Per-Z slice hole fill too in case ROI crop opened axial ends
    for kz in range(shape[2]):
        filled[:, :, kz] = ndimage.binary_fill_holes(filled[:, :, kz])
    return ndimage.binary_erosion(filled, iterations=1) | s


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--pod', required=True, choices=list(POD_GROWERS.keys()))
    args = ap.parse_args()
    pod = args.pod
    t0 = time.time()

    cat_mod = importlib.import_module(f'catalog_{pod}')
    raw = np.load(os.path.join(CACHE, f'{pod}_raw.npz'))
    meta = json.load(open(os.path.join(CACHE, f'{pod}_raw.json')))
    by_sid = {s['id']: (s, raw) for s in meta['structures']}

    ap_path = os.path.join(CACHE, f'{pod}_authored.npz')
    if os.path.exists(ap_path):
        aj = json.load(open(ap_path.replace('.npz', '.json')))
        ar = np.load(ap_path)
        for s in aj['structures']:
            by_sid[s['id']] = (s, ar)

    grow_spec = POD_GROWERS[pod]
    roi = compute_roi(cat_mod, by_sid)
    # Pick voxel pitch H (1.3-1.7 mm) keeping grid <= 16 Mvox so fill completes in <20s per pod
    H = 0.0014
    span = roi[1] - roi[0]
    shape = tuple(np.ceil(span / H).astype(int) + 1)
    while int(np.prod(shape)) > 16_000_000:
        H *= 1.08
        shape = tuple(np.ceil(span / H).astype(int) + 1)
    print(f'[fill_pod:{pod}] grid={shape} ({np.prod(shape) / 1e6:.1f} Mvox) H={H*1000:.2f}mm')

    block = np.zeros(shape, bool)
    skin_guard = np.zeros(shape, bool)
    grow = {}
    st = ndimage.generate_binary_structure(3, 1)

    for sid, (s, src) in by_sid.items():
        cat = s['category']
        V0 = src[f'{sid}__V'].astype(np.float64)
        F0 = src[f'{sid}__F'].astype(np.int64)
        watertight = cat != 'skin'
        if sid not in by_sid or len(F0) < 4:
            continue
        # Crop to ROI cleanly so non-local long bones/nerves don't spill outside
        if pod == 'head_face' and sid == 'trapezius_desc':
            Vc, Fc = V0, F0
        else:
            Vc, Fc = crop_roi(V0, F0, watertight, bounds_mod=cat_mod)
        if Vc is None or len(Fc) < 4:
            continue
        m = trimesh.Trimesh(Vc, Fc, process=True, validate=False)
        V, F = np.asarray(m.vertices, np.float64), np.asarray(m.faces, np.int64)

        if sid == 'skin' or cat == 'skin':
            # Prevent muscles from expanding through superficial ~1.5 mm subcutis skin wall
            skin_surf = surface_vox(V, F, roi, H, shape)
            skin_guard |= ndimage.binary_dilation(skin_surf, structure=st, iterations=1)
            continue

        if sid in grow_spec:
            g = solid_vox(V, F, roi, H, shape)
            if g.any():
                grow[sid] = g
        elif cat in ('fascia', 'pleura', 'ligament', 'capsule'):
            block |= ndimage.binary_dilation(surface_vox(V, F, roi, H, shape), structure=st, iterations=1)
        elif cat in ('nerve', 'artery', 'vein'):
            block |= ndimage.binary_dilation(solid_vox(V, F, roi, H, shape), structure=st, iterations=1)
        else:
            block |= solid_vox(V, F, roi, H, shape) if m.is_watertight else ndimage.binary_dilation(
                surface_vox(V, F, roi, H, shape), structure=st, iterations=1
            )

    block |= skin_guard
    taken = block.copy()
    for g in grow.values():
        taken |= g

    max_iters = int(np.ceil(max(grow_spec.values()) / (H * 1000.0)))
    ordered_growers = [sid for sid in grow_spec if sid in grow]
    for it in range(max_iters):
        for sid in ordered_growers:
            lim_it = grow_spec[sid] / (H * 1000.0)
            if it >= lim_it:
                continue
            front = ndimage.binary_dilation(grow[sid], structure=st) & ~taken
            grow[sid] |= front
            taken |= front

    out = {}
    for sid in ordered_growers:
        _, src0 = by_sid[sid]
        V0 = src0[f'{sid}__V'].astype(np.float64)
        F0 = src0[f'{sid}__F'].astype(np.int64)
        FL0 = src0[f'{sid}__FL'] if f'{sid}__FL' in src0.files else np.zeros(len(F0), np.uint8)
        m0 = trimesh.Trimesh(V0, F0, process=False)

        nz = np.argwhere(grow[sid])
        if len(nz) < 8:
            continue
        pad_b = 4
        lo_ijk = np.maximum(0, nz.min(0) - pad_b)
        hi_ijk = np.minimum(np.array(shape), nz.max(0) + pad_b + 1)
        g = grow[sid][lo_ijk[0]:hi_ijk[0], lo_ijk[1]:hi_ijk[1], lo_ijk[2]:hi_ijk[2]]

        g = ndimage.binary_closing(g, structure=st, iterations=1)
        g = ndimage.binary_fill_holes(g)
        lab, n_cc = ndimage.label(g)
        if n_cc > 1:
            sizes = ndimage.sum(g, lab, range(1, n_cc + 1))
            g = lab == (1 + int(np.argmax(sizes)))

        fld = ndimage.gaussian_filter(np.pad(g, 2).astype(np.float32), sigma=0.90)
        try:
            verts, faces, _, _ = measure.marching_cubes(fld, level=0.5, spacing=(H, H, H))
        except Exception as e:
            print(f'  [fill_pod:{pod}] skip {sid}: {e}')
            continue
        verts = verts - 2 * H + roi[0] + lo_ijk * H + 0.5 * H
        m = trimesh.Trimesh(verts, faces, process=True, validate=False)
        trimesh.repair.fill_holes(m)
        trimesh.repair.fix_normals(m)
        if m.volume < 0:
            m.invert()
        m = clean_manifold_components(m, keep_multi=False)
        if len(m.faces) < 12 or m.volume <= 1e-9:
            continue
        trimesh.smoothing.filter_taubin(m, lamb=0.45, nu=-0.48, iterations=4)

        max_t = int(getattr(cat_mod, 'MAX_TRIS_OVERRIDE', {}).get(sid, 4500))
        Vf, Ff = simplify_cap_watertight(
            np.asarray(m.vertices, np.float64), np.asarray(m.faces, np.int64),
            max_t, require_wt=True, cat='muscle', allow_remesh=True, sid=sid,
        )
        m_out = trimesh.Trimesh(Vf, Ff, process=False)
        if not m_out.is_watertight or m_out.volume <= 0:
            continue
        _, nn = cKDTree(m0.triangles_center).query(m_out.triangles_center)
        out[f'{sid}__V'] = Vf.astype(np.float32)
        out[f'{sid}__F'] = Ff.astype(np.int32)
        out[f'{sid}__FL'] = FL0[nn] if len(FL0) == len(F0) else np.zeros(len(Ff), np.uint8)
        print(f'  [fill_pod:{pod}] {sid:18s} tris={len(Ff):5d} wt={m_out.is_watertight} vol={m_out.volume*1e6:.1f}cm3')

    np.savez_compressed(os.path.join(CACHE, f'{pod}_filled.npz'), **out)
    print(f'[fill_pod:{pod}] DONE {len(out)//3} muscles in {time.time() - t0:.1f}s')


if __name__ == '__main__':
    main()
