"""Compartment fill for Neck / BP / Shoulder: close artificial fat gaps inside cervical/axillary compartments.

~/.venv-sp/bin/python pipeline/fill_neck_bp.py

Writes .cache/neck_bp_filled.npz ({sid}__V/__F/__FL, Blender world coordinates, 100% watertight).
"""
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
H = 0.0012  # 1.2 mm voxel grid covering entire SCM (up to z=1.58) down to axilla (z=1.18)
ROI = np.array([[-0.240, -0.105, 1.180], [0.045, 0.110, 1.585]])
GROWERS = [
    'scm', 'scalenus_ant', 'scalenus_med', 'scalenus_post',
    'sternohyoid', 'sternothyroid', 'omohyoid',
    'levator_scap', 'longus_colli', 'longus_capitis',
    'pec_maj_clav', 'pec_minor', 'subclavius', 'coracobrach',
    'biceps_sh', 'biceps_lh', 'deltoid', 'supraspinatus', 'trapezius_desc',
]
GROW_MM = {
    'scm': 4.8,
    'scalenus_ant': 3.6,
    'scalenus_med': 4.2,
    'scalenus_post': 3.4,
    'sternohyoid': 3.0,
    'sternothyroid': 3.0,
    'omohyoid': 2.8,
    'levator_scap': 4.2,
    'longus_colli': 3.2,
    'longus_capitis': 3.2,
    'pec_maj_clav': 4.2,
    'pec_minor': 4.2,
    'subclavius': 3.6,
    'coracobrach': 3.6,
    'biceps_sh': 3.6,
    'biceps_lh': 3.6,
    'deltoid': 4.5,
    'supraspinatus': 4.2,
    'trapezius_desc': 4.2,
}
SKIP_BLOCK = {'skin', 'bp_roots', 'platysma'}


def grid_shape():
    return tuple(np.ceil((ROI[1] - ROI[0]) / H).astype(int))


def surface_vox(V, F, shape):
    m = trimesh.Trimesh(V, F, process=False)
    n = int(min(3e6, max(1.2e4, m.area / (0.42 * H) ** 2)))
    pts, _ = trimesh.sample.sample_surface(m, n, seed=1)
    pts = np.vstack([pts, V])
    ijk = np.floor((pts - ROI[0]) / H).astype(int)
    ok = np.all((ijk >= 0) & (ijk < np.array(shape)), axis=1)
    g = np.zeros(shape, bool)
    g[tuple(ijk[ok].T)] = True
    return g


def solid_vox(V, F, shape):
    s = surface_vox(V, F, shape)
    s_dil = ndimage.binary_dilation(s, iterations=1)
    filled = ndimage.binary_fill_holes(s_dil)
    return ndimage.binary_erosion(filled, iterations=1) | s


def add_interscalene_cleft(block, by_sid, shape):
    """Preserve a continuous ~2.4 mm fat-filled groove around & between C5-C7 roots."""
    if not all(k in by_sid for k in ('bp_c5', 'bp_c6', 'bp_c7')):
        return
    vs = {}
    for k in ('bp_c5', 'bp_c6', 'bp_c7'):
        _, src = by_sid[k]
        vs[k] = src[f'{k}__V'].astype(np.float64)
    cleft_pts = []
    for zv in np.linspace(1.448, 1.484, 30):
        pts_z = []
        for k in ('bp_c5', 'bp_c6', 'bp_c7'):
            sub = vs[k][np.abs(vs[k][:, 2] - zv) < 0.004]
            if len(sub):
                pts_z.append(sub.mean(0))
        if len(pts_z) >= 2:
            for a, b in zip(pts_z[:-1], pts_z[1:]):
                for t in np.linspace(0.0, 1.0, 8):
                    cleft_pts.append((1.0 - t) * a + t * b)
            # Extend slightly anterior/posterior along the interscalene fascia plane
            p0, p1 = pts_z[0], pts_z[-1]
            dp = p1 - p0
            dn = np.linalg.norm(dp)
            if dn > 1e-4:
                d_u = dp / dn
                cleft_pts.append(p0 - d_u * 0.0025)
                cleft_pts.append(p1 + d_u * 0.0025)
    if cleft_pts:
        ijk = np.floor((np.asarray(cleft_pts) - ROI[0]) / H).astype(int)
        ok = np.all((ijk >= 0) & (ijk < np.array(shape)), axis=1)
        cg = np.zeros(shape, bool)
        cg[tuple(ijk[ok].T)] = True
        block |= ndimage.binary_dilation(cg, iterations=1)


def main():
    t0 = time.time()
    raw = np.load(os.path.join(CACHE, 'neck_bp_raw.npz'))
    meta = json.load(open(os.path.join(CACHE, 'neck_bp_raw.json')))
    by_sid = {s['id']: (s, raw) for s in meta['structures']}

    ap = os.path.join(CACHE, 'neck_bp_authored.npz')
    if os.path.exists(ap):
        aj = json.load(open(ap.replace('.npz', '.json')))
        ar = np.load(ap)
        for s in aj['structures']:
            by_sid[s['id']] = (s, ar)

    shape = grid_shape()
    print('neck_bp fill grid', shape, f'{np.prod(shape) / 1e6:.1f} Mvox')

    block = np.zeros(shape, bool)
    grow = {}
    for sid, (s, src) in by_sid.items():
        cat = s['category']
        if sid in SKIP_BLOCK:
            continue
        V = src[f'{sid}__V'].astype(np.float64)
        F = src[f'{sid}__F'].astype(np.int64)
        if np.any(V.max(0) < ROI[0]) or np.any(V.min(0) > ROI[1]):
            continue
        m = trimesh.Trimesh(V, F, process=True, validate=False)
        V, F = np.asarray(m.vertices), np.asarray(m.faces)
        if sid in GROWERS:
            grow[sid] = solid_vox(V, F, shape)
        elif sid in ('bp_c5', 'bp_c6', 'bp_c7'):
            block |= ndimage.binary_dilation(solid_vox(V, F, shape), iterations=1)
        elif cat in ('fascia', 'pleura'):
            block |= ndimage.binary_dilation(surface_vox(V, F, shape), iterations=1)
        elif cat in ('nerve', 'artery', 'vein', 'node', 'gland', 'airway'):
            block |= solid_vox(V, F, shape)
        else:
            block |= solid_vox(V, F, shape) if m.is_watertight else ndimage.binary_dilation(surface_vox(V, F, shape), iterations=1)

    add_interscalene_cleft(block, by_sid, shape)

    taken = block.copy()
    for g in grow.values():
        taken |= g
    st = ndimage.generate_binary_structure(3, 1)
    max_iters = int(np.ceil(max(GROW_MM.values()) / (H * 1000)))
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
        _, src0 = by_sid[sid]
        V0 = src0[f'{sid}__V'].astype(np.float64)
        F0 = src0[f'{sid}__F'].astype(np.int64)
        FL0 = src0[f'{sid}__FL']
        m0 = trimesh.Trimesh(V0, F0, process=False)

        g = ndimage.binary_closing(grow[sid], structure=st, iterations=1)
        g = ndimage.binary_fill_holes(g)
        lab, n_cc = ndimage.label(g)
        if n_cc > 1:
            sizes = ndimage.sum(g, lab, range(1, n_cc + 1))
            g = lab == (1 + int(np.argmax(sizes)))

        # Zero-pad by 2 voxels so marching_cubes NEVER leaves open boundary holes!
        fld = ndimage.gaussian_filter(np.pad(g, 2).astype(np.float32), sigma=0.95)
        verts, faces, _, _ = measure.marching_cubes(fld, level=0.5, spacing=(H, H, H))
        verts = verts - 2 * H + ROI[0] + 0.5 * H
        m = trimesh.Trimesh(verts, faces, process=True)
        trimesh.repair.fill_holes(m)
        trimesh.repair.fix_normals(m)
        if m.volume < 0:
            m.invert()
        m = clean_manifold_components(m, keep_multi=False)
        trimesh.smoothing.filter_taubin(m, lamb=0.46, nu=-0.49, iterations=5)

        V, F = simplify_cap_watertight(
            np.asarray(m.vertices, np.float64), np.asarray(m.faces, np.int64),
            6500, require_wt=True, cat='muscle', allow_remesh=True, sid=sid,
        )
        m_out = trimesh.Trimesh(V, F, process=False)
        _, nn = cKDTree(m0.triangles_center).query(m_out.triangles_center)
        out[f'{sid}__V'] = V.astype(np.float32)
        out[f'{sid}__F'] = F.astype(np.int32)
        out[f'{sid}__FL'] = FL0[nn] if len(FL0) == len(F0) else np.zeros(len(F), np.uint8)
        print(f'  filled {sid:16s} tris={len(F):5d} wt={m_out.is_watertight}')

    np.savez_compressed(os.path.join(CACHE, 'neck_bp_filled.npz'), **out)
    print(f'DONE fill_neck_bp in {time.time() - t0:.0f}s')


if __name__ == '__main__':
    main()
