"""Bilateral compartment fill for Neck / BP / Shoulder: close artificial fat gaps inside cervical/axillary compartments.

python3 pipeline/fill_neck_bp.py

Protects trachea, esophagus, thyroid, parathyroids, lungs, pleura, all nerves, vessels, bones, fasciae,
bilateral interscalene clefts, and bilateral costoclavicular cord clusters, and writes:
  - .cache/neck_bp_filled.npz
  - tests/anatomy/fill_neck_bp_audit.json (before/after volumes & neurovascular clearances)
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
sys.path.insert(0, PIPE_DIR)
from config import CACHE_DIR, TESTS_ANATOMY_DIR  # noqa: E402
from process_neck_bp import clean_manifold_components, simplify_cap_watertight  # noqa: E402

CACHE = str(CACHE_DIR)
AUDIT_PATH = os.path.join(str(TESTS_ANATOMY_DIR), 'fill_neck_bp_audit.json')

ROI = np.array([[-0.255, -0.105, 1.180], [0.255, 0.110, 1.585]])
_BASE_GROW_MM = {
    'scm': 4.8,
    'scalenus_ant': 3.6,
    'scalenus_med': 4.2,
    'scalenus_post': 3.4,
    'sternohyoid': 3.0,
    'sternothyroid': 3.0,
    'omohyoid': 2.8,
    'levator_scap': 4.2,
    'longus_colli': 3.2,
    'longus_cap': 3.2,
    'pec_maj_clav': 4.2,
    'pec_minor': 4.2,
    'subclavius': 3.6,
    'coracobrach': 3.6,
    'biceps_sh': 3.6,
    'biceps_lh': 3.6,
    'deltoid_clav': 4.5,
    'deltoid_acrom': 4.5,
    'supraspinatus': 4.2,
    'trapezius_desc': 4.2,
}
GROWERS = []
GROW_MM = {}
for _k, _mm in _BASE_GROW_MM.items():
    GROWERS.extend([_k, f'{_k}_l'])
    GROW_MM[_k] = _mm
    GROW_MM[f'{_k}_l'] = _mm

SKIP_BLOCK = {'skin', 'bp_roots', 'bp_roots_l', 'platysma', 'platysma_l'}


def compute_h_and_shape():
    h = 0.0012
    span = ROI[1] - ROI[0]
    shape = tuple(np.ceil(span / h).astype(int))
    while int(np.prod(shape)) > 22_000_000:
        h *= 1.04
        shape = tuple(np.ceil(span / h).astype(int))
    return h, shape


def surface_vox(V, F, h, shape):
    m = trimesh.Trimesh(V, F, process=False)
    if len(m.faces) < 4 or m.area < 1e-8:
        return np.zeros(shape, bool)
    n = int(min(3e6, max(1.2e4, m.area / (0.42 * h) ** 2)))
    pts, _ = trimesh.sample.sample_surface(m, n, seed=1)
    pts = np.vstack([pts, V])
    ijk = np.floor((pts - ROI[0]) / h).astype(int)
    ok = np.all((ijk >= 0) & (ijk < np.array(shape)), axis=1)
    g = np.zeros(shape, bool)
    g[tuple(ijk[ok].T)] = True
    return g


def solid_vox(V, F, h, shape):
    s = surface_vox(V, F, h, shape)
    nz = np.argwhere(s)
    if len(nz) == 0:
        return s
    lo = np.maximum(0, nz.min(0) - 2)
    hi = np.minimum(np.asarray(shape), nz.max(0) + 3)
    sub = s[lo[0]:hi[0], lo[1]:hi[1], lo[2]:hi[2]]
    sub_dil = ndimage.binary_dilation(sub, iterations=1)
    filled = ndimage.binary_fill_holes(sub_dil)
    res_sub = ndimage.binary_erosion(filled, iterations=1) | sub
    out = np.zeros(shape, bool)
    out[lo[0]:hi[0], lo[1]:hi[1], lo[2]:hi[2]] = res_sub
    return out


def dilate_local(mask: np.ndarray, iterations: int = 1) -> np.ndarray:
    nz = np.argwhere(mask)
    if len(nz) == 0:
        return mask
    lo = np.maximum(0, nz.min(0) - iterations - 1)
    hi = np.minimum(np.asarray(mask.shape), nz.max(0) + iterations + 2)
    sub = mask[lo[0]:hi[0], lo[1]:hi[1], lo[2]:hi[2]]
    out = np.zeros_like(mask)
    out[lo[0]:hi[0], lo[1]:hi[1], lo[2]:hi[2]] = ndimage.binary_dilation(sub, iterations=iterations)
    return out


def add_interscalene_cleft(block, by_sid, h, shape, sfx=''):
    """Preserve a continuous ~2.4 mm fat-filled groove around & between C5-C7 roots."""
    keys = (f'bp_c5{sfx}', f'bp_c6{sfx}', f'bp_c7{sfx}')
    if not all(k in by_sid for k in keys):
        return
    vs = {k: by_sid[k][1][f'{k}__V'].astype(np.float64) for k in keys}
    cleft_pts = []
    for zv in np.linspace(1.448, 1.484, 30):
        pts_z = []
        for k in keys:
            sub = vs[k][np.abs(vs[k][:, 2] - zv) < 0.004]
            if len(sub):
                pts_z.append(sub.mean(0))
        if len(pts_z) >= 2:
            for a, b in zip(pts_z[:-1], pts_z[1:]):
                for t in np.linspace(0.0, 1.0, 8):
                    cleft_pts.append((1.0 - t) * a + t * b)
            p0, p1 = pts_z[0], pts_z[-1]
            dp = p1 - p0
            dn = np.linalg.norm(dp)
            if dn > 1e-4:
                d_u = dp / dn
                cleft_pts.append(p0 - d_u * 0.0025)
                cleft_pts.append(p1 + d_u * 0.0025)
    if cleft_pts:
        ijk = np.floor((np.asarray(cleft_pts) - ROI[0]) / h).astype(int)
        ok = np.all((ijk >= 0) & (ijk < np.array(shape)), axis=1)
        cg = np.zeros(shape, bool)
        cg[tuple(ijk[ok].T)] = True
        block |= dilate_local(cg, iterations=1)


def add_costoclavicular_cleft(block, by_sid, h, shape, sfx='', side='r'):
    """Preserve a ~2.0 mm fat cleft enveloping the costoclavicular cord cluster & axillary vessels."""
    cords = (f'bp_lat_cord{sfx}', f'bp_post_cord{sfx}', f'bp_med_cord{sfx}')
    if not all(k in by_sid for k in cords):
        return
    vs = {k: by_sid[k][1][f'{k}__V'].astype(np.float64) for k in cords}
    cleft_pts = []
    x_vals = np.linspace(-0.130, -0.096, 26) if side == 'r' else np.linspace(0.096, 0.130, 26)
    for xv in x_vals:
        pts_x = []
        for k in cords:
            sub = vs[k][np.abs(vs[k][:, 0] - xv) < 0.0045]
            if len(sub):
                pts_x.append(sub.mean(0))
        if len(pts_x) >= 2:
            cent = np.mean(pts_x, axis=0)
            for p in pts_x:
                for t in np.linspace(0.0, 1.0, 6):
                    cleft_pts.append((1.0 - t) * p + t * cent)
    if cleft_pts:
        ijk = np.floor((np.asarray(cleft_pts) - ROI[0]) / h).astype(int)
        ok = np.all((ijk >= 0) & (ijk < np.array(shape)), axis=1)
        cg = np.zeros(shape, bool)
        cg[tuple(ijk[ok].T)] = True
        block |= dilate_local(cg, iterations=1)


def min_mesh_surface_dist_mm(V_a, V_b):
    if len(V_a) == 0 or len(V_b) == 0:
        return None
    d, _ = cKDTree(V_b).query(V_a)
    return round(float(d.min()) * 1000.0, 3)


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

    H, shape = compute_h_and_shape()
    print(f'neck_bp fill grid {shape} ({np.prod(shape) / 1e6:.1f} Mvox) H={H*1000:.2f}mm', flush=True)

    block = np.zeros(shape, bool)
    grow = {}
    protected_voxels = {}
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
            grow[sid] = solid_vox(V, F, H, shape)
        elif cat in ('nerve', 'artery', 'vein'):
            sv = solid_vox(V, F, H, shape)
            protected_voxels[sid] = sv
            block |= dilate_local(sv, iterations=1)
        elif cat in ('fascia', 'pleura'):
            sv = surface_vox(V, F, H, shape)
            protected_voxels[sid] = sv
            block |= dilate_local(sv, iterations=1)
        elif cat in ('node', 'gland', 'airway', 'lung', 'bowel') or sid == 'esophagus':
            sv = solid_vox(V, F, H, shape)
            protected_voxels[sid] = sv
            block |= dilate_local(sv, iterations=1)
        else:
            block |= solid_vox(V, F, H, shape) if m.is_watertight else dilate_local(surface_vox(V, F, H, shape), iterations=1)

    add_interscalene_cleft(block, by_sid, H, shape, sfx='')
    add_interscalene_cleft(block, by_sid, H, shape, sfx='_l')
    add_costoclavicular_cleft(block, by_sid, H, shape, sfx='', side='r')
    add_costoclavicular_cleft(block, by_sid, H, shape, sfx='_l', side='l')
    print(f'voxelised {len(grow)} growers + {len(protected_voxels)} protected in {time.time() - t0:.1f}s', flush=True)

    taken = block.copy()
    grow_initial = {}
    for sid_g, g in grow.items():
        grow_initial[sid_g] = g.copy()
        taken |= g
    st = ndimage.generate_binary_structure(3, 1)
    max_iters = int(np.ceil(max(GROW_MM.values()) / (H * 1000)))
    grow_boxes = {}
    for sid, g_arr in grow.items():
        nz = np.argwhere(g_arr)
        if len(nz) == 0:
            continue
        pad_g = max_iters + 3
        grow_boxes[sid] = (
            np.maximum(0, nz.min(0) - pad_g),
            np.minimum(np.asarray(shape), nz.max(0) + pad_g + 1),
        )

    for it in range(max_iters):
        for sid in GROWERS:
            if sid not in grow_boxes:
                continue
            lim_it = GROW_MM[sid] / (H * 1000)
            if it >= lim_it:
                continue
            lo_b, hi_b = grow_boxes[sid]
            g_sub = grow[sid][lo_b[0]:hi_b[0], lo_b[1]:hi_b[1], lo_b[2]:hi_b[2]]
            t_sub = taken[lo_b[0]:hi_b[0], lo_b[1]:hi_b[1], lo_b[2]:hi_b[2]]
            front = ndimage.binary_dilation(g_sub, structure=st) & ~t_sub
            g_sub |= front
            t_sub |= front
    print(f'grown in {time.time() - t0:.1f}s', flush=True)

    out = {}
    muscle_audits = {}
    for sid in GROWERS:
        if sid not in grow_boxes:
            continue
        _, src0 = by_sid[sid]
        V0 = src0[f'{sid}__V'].astype(np.float64)
        F0 = src0[f'{sid}__F'].astype(np.int64)
        FL0 = src0[f'{sid}__FL']
        m0 = trimesh.Trimesh(V0, F0, process=False)
        vol_before_cm3 = abs(float(m0.volume)) * 1e6

        nz = np.argwhere(grow[sid])
        if len(nz) < 8:
            continue
        lo_ijk = np.maximum(0, nz.min(0) - 4)
        hi_ijk = np.minimum(np.asarray(shape), nz.max(0) + 5)
        g = grow[sid][lo_ijk[0]:hi_ijk[0], lo_ijk[1]:hi_ijk[1], lo_ijk[2]:hi_ijk[2]]

        g = ndimage.binary_closing(g, structure=st, iterations=1)
        g = ndimage.binary_fill_holes(g)
        lab, n_cc = ndimage.label(g)
        if n_cc > 1:
            sizes = ndimage.sum(g, lab, range(1, n_cc + 1))
            g = lab == (1 + int(np.argmax(sizes)))

        fld = ndimage.gaussian_filter(np.pad(g, 2).astype(np.float32), sigma=0.95)
        verts, faces, _, _ = measure.marching_cubes(fld, level=0.5, spacing=(H, H, H))
        verts = verts - 2 * H + ROI[0] + lo_ijk * H + 0.5 * H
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
        vol_after_cm3 = abs(float(m_out.volume)) * 1e6
        vol_before_roi_cm3 = float(np.sum(grow_initial[sid])) * ((H * 100.0) ** 3)
        _, nn = cKDTree(m0.triangles_center).query(m_out.triangles_center)
        out[f'{sid}__V'] = V.astype(np.float32)
        out[f'{sid}__F'] = F.astype(np.int32)
        out[f'{sid}__FL'] = FL0[nn] if len(FL0) == len(F0) else np.zeros(len(F), np.uint8)
        muscle_audits[sid] = {
            'beforeFullVolCm3': round(vol_before_cm3, 3),
            'beforeRoiVolCm3': round(vol_before_roi_cm3, 3),
            'afterVolCm3': round(vol_after_cm3, 3),
            'deltaRoiVolCm3': round(vol_after_cm3 - vol_before_roi_cm3, 3),
            'ratioRoi': round(vol_after_cm3 / max(vol_before_roi_cm3, 1e-6), 4),
            'trisAfter': int(len(F)),
            'watertight': bool(m_out.is_watertight),
        }
        print(f'  filled {sid:18s} vol_roi={vol_before_roi_cm3:6.1f}->{vol_after_cm3:6.1f}cm3 tris={len(F):5d} wt={m_out.is_watertight}')

    def get_verts(s_id, after=True):
        if after and f'{s_id}__V' in out:
            return out[f'{s_id}__V'].astype(np.float64)
        return by_sid[s_id][1][f'{s_id}__V'].astype(np.float64)

    clearance_pairs = []
    for sfx in ('', '_l'):
        clearance_pairs.extend([
            (f'bp_c5{sfx}', f'scalenus_ant{sfx}'),
            (f'bp_c5{sfx}', f'scalenus_med{sfx}'),
            (f'bp_c6{sfx}', f'scalenus_ant{sfx}'),
            (f'bp_c6{sfx}', f'scalenus_med{sfx}'),
            (f'bp_c7{sfx}', f'scalenus_ant{sfx}'),
            (f'bp_c7{sfx}', f'scalenus_med{sfx}'),
            (f'bp_lat_cord{sfx}', f'subclavius{sfx}'),
            (f'bp_lat_cord{sfx}', f'pec_maj_clav{sfx}'),
            (f'bp_lat_cord{sfx}', f'pec_minor{sfx}'),
            (f'bp_post_cord{sfx}', f'subclavius{sfx}'),
            (f'bp_post_cord{sfx}', f'pec_minor{sfx}'),
            (f'bp_med_cord{sfx}', f'subclavius{sfx}'),
            (f'bp_med_cord{sfx}', f'pec_minor{sfx}'),
        ])
    clearances = {}
    for a, b in clearance_pairs:
        if a in by_sid and b in by_sid:
            va = get_verts(a, after=False)
            vb0 = get_verts(b, after=False)
            vb1 = get_verts(b, after=True)
            clearances[f'{a}__vs__{b}'] = {
                'beforeMinDistMm': min_mesh_surface_dist_mm(va, vb0),
                'afterMinDistMm': min_mesh_surface_dist_mm(va, vb1),
            }

    init_count = np.zeros(shape, dtype=np.uint16)
    grow_count = np.zeros(shape, dtype=np.uint16)
    for g_sid, g_mask in grow.items():
        g_init = grow_initial[g_sid]
        init_count += g_init
        grow_count += (g_mask & ~g_init)
    initial_overlap_vox = {}
    growth_overlap_vox = {}
    for p_sid, p_mask in protected_voxels.items():
        ov_init = int(init_count[p_mask].sum())
        ov_grow = int(grow_count[p_mask].sum())
        if ov_init > 0:
            initial_overlap_vox[p_sid] = ov_init
        if ov_grow > 0:
            growth_overlap_vox[p_sid] = ov_grow

    os.makedirs(os.path.dirname(AUDIT_PATH), exist_ok=True)
    with open(AUDIT_PATH, 'w') as fp:
        json.dump({
            'gridResolutionMm': round(H * 1000.0, 2),
            'roiBlenderM': ROI.tolist(),
            'muscles': muscle_audits,
            'clearances': clearances,
            'growthOverlapVoxels': growth_overlap_vox,
            'initialOverlapVoxels': initial_overlap_vox,
            'protectedStructuresChecked': len(protected_voxels),
        }, fp, indent=2)

    np.savez_compressed(os.path.join(CACHE, 'neck_bp_filled.npz'), **out)
    print(f'DONE fill_neck_bp in {time.time() - t0:.0f}s (audit -> {AUDIT_PATH})')


if __name__ == '__main__':
    main()
