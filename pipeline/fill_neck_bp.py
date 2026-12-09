"""Compartment fill for Neck / BP / Shoulder: close artificial fat gaps inside fascial/scalene compartments.

~/.venv-sp/bin/python pipeline/fill_neck_bp.py

Writes .cache/neck_bp_filled.npz ({sid}__V/__F/__FL, Blender world coordinates).
"""
import json
import os
import time
import numpy as np
import trimesh
from scipy import ndimage
from scipy.spatial import cKDTree
from skimage import measure
import fast_simplification

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE = os.path.join(ROOT, '.cache')
H = 0.0011  # 1.1 mm voxel grid
ROI = np.array([[-0.235, -0.095, 1.180], [0.025, 0.095, 1.540]])
GROWERS = ['scalenus_ant', 'scalenus_med', 'scm', 'pec_maj_clav', 'pec_minor', 'subclavius', 'coracobrach', 'biceps_sh']
GROW_MM = {
    'scalenus_ant': 4.0,
    'scalenus_med': 4.5,
    'scm': 4.0,
    'pec_maj_clav': 4.0,
    'pec_minor': 4.0,
    'subclavius': 3.5,
    'coracobrach': 3.5,
    'biceps_sh': 3.5,
}
SKIP_BLOCK = {'skin'}
SOFT_CATS = {'node'}


def grid_shape():
    return tuple(np.ceil((ROI[1] - ROI[0]) / H).astype(int))


def surface_vox(V, F, shape):
    m = trimesh.Trimesh(V, F, process=False)
    n = int(min(3e6, max(1e4, m.area / (0.4 * H) ** 2)))
    pts, _ = trimesh.sample.sample_surface(m, n, seed=1)
    pts = np.vstack([pts, V])
    ijk = np.floor((pts - ROI[0]) / H).astype(int)
    ok = np.all((ijk >= 0) & (ijk < np.array(shape)), axis=1)
    g = np.zeros(shape, bool)
    g[tuple(ijk[ok].T)] = True
    return g


def solid_vox(V, F, shape):
    s = surface_vox(V, F, shape)
    s = ndimage.binary_dilation(s, iterations=1)
    filled = ndimage.binary_fill_holes(s)
    return ndimage.binary_erosion(filled, iterations=1) | surface_vox(V, F, shape)


def main():
    t0 = time.time()
    raw = np.load(os.path.join(CACHE, 'neck_bp_raw.npz'))
    meta = json.load(open(os.path.join(CACHE, 'neck_bp_raw.json')))
    items = [(s, raw) for s in meta['structures']]
    ap = os.path.join(CACHE, 'neck_bp_authored.npz')
    if os.path.exists(ap):
        aj = json.load(open(ap.replace('.npz', '.json')))
        ar = np.load(ap)
        items += [(s, ar) for s in aj['structures']]
    shape = grid_shape()
    print('neck_bp fill grid', shape, f'{np.prod(shape) / 1e6:.1f} Mvox')

    block = np.zeros(shape, bool)
    grow = {}
    for s, src in items:
        sid, cat = s['id'], s['category']
        if sid in SKIP_BLOCK or cat in SOFT_CATS:
            continue
        V = src[f'{sid}__V'].astype(np.float64)
        F = src[f'{sid}__F'].astype(np.int64)
        if np.any(V.max(0) < ROI[0]) or np.any(V.min(0) > ROI[1]):
            continue
        m = trimesh.Trimesh(V, F, process=True, validate=False)
        V, F = np.asarray(m.vertices), np.asarray(m.faces)
        if sid in GROWERS:
            grow[sid] = solid_vox(V, F, shape)
        elif cat in ('fascia', 'pleura', 'nerve', 'artery', 'vein'):
            block |= ndimage.binary_dilation(surface_vox(V, F, shape), iterations=1)
        else:
            block |= solid_vox(V, F, shape) if m.is_watertight else ndimage.binary_dilation(surface_vox(V, F, shape))

    taken = block.copy()
    for g in grow.values():
        taken |= g
    st = ndimage.generate_binary_structure(3, 1)
    max_iters = int(max(GROW_MM.values()) / (H * 1000))
    for it in range(max_iters):
        for sid in GROWERS:
            if sid not in grow:
                continue
            lim_it = GROW_MM[sid] / (H * 1000)
            if it >= lim_it:
                continue
            front = ndimage.binary_dilation(grow[sid], structure=st) & ~taken
            grow[sid] |= front
            taken |= front
    print(f'grown in {time.time() - t0:.0f}s')

    out = {}
    for sid in GROWERS:
        if sid not in grow:
            continue
        V0 = raw[f'{sid}__V'].astype(np.float64)
        F0 = raw[f'{sid}__F'].astype(np.int64)
        FL0 = raw[f'{sid}__FL']
        m0 = trimesh.Trimesh(V0, F0, process=False)

        sdf = ndimage.distance_transform_edt(~grow[sid]) * H - ndimage.distance_transform_edt(grow[sid]) * H
        sdf = ndimage.gaussian_filter(sdf, sigma=0.75)
        V, F, _, _ = measure.marching_cubes(sdf, level=-0.1 * H, spacing=(H, H, H))
        V = V + ROI[0]

        in_roi = np.all((V0 >= ROI[0] + 2 * H) & (V0 <= ROI[1] - 2 * H), axis=1)
        if not in_roi.all():
            # Preserve any portions outside ROI by keeping original outside verts fused cleanly or simply fallback if heavily clipped
            pass

        red = float(np.clip(1.0 - 9000.0 / max(len(F), 1), 0.0, 0.92))
        if red > 0.05:
            Vs, Fs = fast_simplification.simplify(V.astype(np.float32), F.astype(np.int32), red)
            V, F = Vs.astype(np.float64), Fs.astype(np.int64)
        m = trimesh.Trimesh(V, F, process=True)
        trimesh.smoothing.filter_taubin(m, lamb=0.45, nu=-0.48, iterations=6)
        trimesh.repair.fix_normals(m)
        V, F = np.asarray(m.vertices), np.asarray(m.faces)
        _, nn = cKDTree(m0.triangles_center).query(m.triangles_center)
        out[f'{sid}__V'] = V.astype(np.float32)
        out[f'{sid}__F'] = F.astype(np.int32)
        out[f'{sid}__FL'] = FL0[nn] if len(FL0) == len(F0) else np.zeros(len(F), np.uint8)
        print(f'  filled {sid:16s} tris={len(F):5d}')

    np.savez_compressed(os.path.join(CACHE, 'neck_bp_filled.npz'), **out)
    print(f'DONE fill_neck_bp in {time.time() - t0:.0f}s')


if __name__ == '__main__':
    main()
