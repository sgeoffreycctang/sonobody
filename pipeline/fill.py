"""Bilateral compartment fill for Hip & Pelvis: close artificial fat gaps around under-filled Z-Anatomy muscles.

Runs side-local high-resolution (0.85 mm) geodesic voxel dilation for BOTH right (iliacus, psoas, pectineus)
and left (iliacus_l, psoas_l, pectineus_l) groin osteofascial compartments while strictly protecting all
pelvic viscera (bladder, prostate, seminal vesicles, rectum, sigmoid colon, cecum/appendix, ureters,
urethra, ductus deferens), endopelvic/pelvic peritoneal sheets, bones, vessels, nerves, and fascia iliaca.

Writes .cache/filled.npz ({sid}__V/__F/__FL, Blender coordinates). process.py prefers these meshes.
"""
import json
import os
import sys
import time

import fast_simplification
import numpy as np
import trimesh
from scipy import ndimage
from scipy.spatial import cKDTree
from skimage import measure

PIPE_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(PIPE_DIR)
CACHE = os.path.join(ROOT, '.cache')
sys.path.insert(0, PIPE_DIR)

from config import POD_SPECS  # noqa: E402

ORIGIN = list(POD_SPECS['hip']['origin_blender'])
H = 0.00085  # voxel size (m)
Z_FULL, Z_ZERO = 0.930, 0.965  # growth tapers to zero above the pelvic brim
SKIP_BLOCK = {'skin', 'psoas_tendon', 'psoas_tendon_l'}
SOFT_CATS = {'node'}  # lymph nodes: growth may displace them (fat-like)
PROTECTED_VISCERAL_CATS = {'viscus', 'bowel', 'fluid_viscus', 'gland', 'fat'}

SIDE_SPECS = [
    {
        'side': 'r',
        'roi': np.array([[-0.155, -0.070, 0.715], [0.015, 0.056, 1.165]]),
        'growers': ['iliacus', 'psoas', 'pectineus'],
        'grow_mm': {'iliacus': 5.0, 'psoas': 5.0, 'pectineus': 3.5},
        'deep_mm': {'iliacus': 20.0, 'psoas': 20.0},
        'fi_sid': 'fascia_iliaca',
    },
    {
        'side': 'l',
        'roi': np.array([[-0.015, -0.070, 0.715], [0.155, 0.056, 1.165]]),
        'growers': ['iliacus_l', 'psoas_l', 'pectineus_l'],
        'grow_mm': {'iliacus_l': 5.0, 'psoas_l': 5.0, 'pectineus_l': 3.5},
        'deep_mm': {'iliacus_l': 20.0, 'psoas_l': 20.0},
        'fi_sid': 'fascia_iliaca_l',
    },
]


def surface_vox(V, F, roi, shape):
    m = trimesh.Trimesh(V, F, process=False)
    if len(m.faces) < 4 or m.area < 1e-8:
        return np.zeros(shape, bool)
    n = int(min(5e6, max(1.5e4, m.area / (0.38 * H) ** 2)))
    pts, _ = trimesh.sample.sample_surface(m, n, seed=1)
    pts = np.vstack([pts, V])
    ijk = np.floor((pts - roi[0]) / H).astype(int)
    ok = np.all((ijk >= 0) & (ijk < np.array(shape)), axis=1)
    g = np.zeros(shape, bool)
    g[tuple(ijk[ok].T)] = True
    return g


def solid_vox(V, F, roi, shape):
    s = surface_vox(V, F, roi, shape)
    nz = np.argwhere(s)
    if len(nz) == 0:
        return s
    lo = np.maximum(0, nz.min(0) - 2)
    hi = np.minimum(np.asarray(shape), nz.max(0) + 3)
    sub = s[lo[0]:hi[0], lo[1]:hi[1], lo[2]:hi[2]]
    filled = ndimage.binary_fill_holes(ndimage.binary_dilation(sub, iterations=1))
    res = ndimage.binary_erosion(filled, iterations=1) | sub
    out = np.zeros(shape, bool)
    out[lo[0]:hi[0], lo[1]:hi[1], lo[2]:hi[2]] = res
    return out


def main():
    t0 = time.time()
    raw = np.load(os.path.join(CACHE, 'zanat_raw.npz'))
    meta = json.load(open(os.path.join(CACHE, 'zanat_raw.json')))
    by_sid = {s['id']: (s, raw) for s in meta['structures']}

    ap = os.path.join(CACHE, 'authored.npz')
    if os.path.exists(ap):
        aj = json.load(open(ap.replace('.npz', '.json')))
        ar = np.load(ap)
        for s in aj['structures']:
            if s['category'] in ('articular_nerve',):
                continue
            by_sid[s['id']] = (s, ar)

    out = {}
    st = ndimage.generate_binary_structure(3, 1)

    for spec in SIDE_SPECS:
        roi = spec['roi']
        growers = spec['growers']
        grow_mm = spec['grow_mm']
        deep_mm = spec['deep_mm']
        fi_sid = spec['fi_sid']
        shape = tuple(np.ceil((roi[1] - roi[0]) / H).astype(int))
        print(f'[fill:{spec["side"]}] grid {shape} ({np.prod(shape) / 1e6:.1f} Mvox)')

        block = np.zeros(shape, bool)
        fi = np.zeros(shape, bool)
        grow = {}

        for sid, (s, src) in by_sid.items():
            cat = s['category']
            if sid in SKIP_BLOCK or cat in SOFT_CATS:
                continue
            V = src[f'{sid}__V'].astype(np.float64)
            F = src[f'{sid}__F'].astype(np.int64)
            if np.any(V.max(0) < roi[0]) or np.any(V.min(0) > roi[1]):
                continue
            m = trimesh.Trimesh(V, F, process=True, validate=False)
            V, F = np.asarray(m.vertices), np.asarray(m.faces)
            if sid in growers:
                grow[sid] = solid_vox(V, F, roi, shape)
            elif cat in ('fascia',):
                sv = ndimage.binary_dilation(surface_vox(V, F, roi, shape), iterations=1)
                block |= sv
                if sid == fi_sid:
                    fi = sv
            elif cat in PROTECTED_VISCERAL_CATS:
                # Strictly guard all pelvic viscera, bladder, prostate, rectum, bowel, ureters from muscle growth
                sv = solid_vox(V, F, roi, shape) if m.is_watertight else surface_vox(V, F, roi, shape)
                block |= ndimage.binary_dilation(sv, structure=st, iterations=1)
            else:
                block |= solid_vox(V, F, roi, shape) if m.is_watertight else ndimage.binary_dilation(surface_vox(V, F, roi, shape))

        has = fi.any(axis=1)
        jfi = np.where(has, np.argmax(fi, axis=1), shape[1] + 1)
        deep = np.arange(shape[1])[None, :, None] > jfi[:, None, :]
        z = roi[0][2] + (np.arange(shape[2]) + 0.5) * H
        taper = np.clip((Z_ZERO - z) / (Z_ZERO - Z_FULL), 0, 1)[None, None, :]
        taken = block.copy()
        for g in grow.values():
            taken |= g

        lim = {sid: (taper * np.where(deep, deep_mm.get(sid, grow_mm[sid]), grow_mm[sid]) / (H * 1000)) for sid in growers}
        N = int(max(max(deep_mm.values()), max(grow_mm.values())) / (H * 1000))
        for it in range(N):
            for sid in growers:
                if sid not in grow:
                    continue
                front = ndimage.binary_dilation(grow[sid], structure=st) & ~taken & (lim[sid] > it)
                grow[sid] |= front
                taken |= front

        for sid in growers:
            if sid not in grow:
                continue
            V0 = raw[f'{sid}__V'].astype(np.float64)
            F0 = raw[f'{sid}__F'].astype(np.int64)
            FL0 = raw[f'{sid}__FL']
            g = ndimage.binary_closing(grow[sid], structure=st, iterations=2)
            g = ndimage.binary_fill_holes(g)
            lab, n_cc = ndimage.label(g)
            if n_cc > 1:
                sizes = ndimage.sum(g, lab, range(1, n_cc + 1))
                g = lab == (1 + int(np.argmax(sizes)))
            fld = ndimage.gaussian_filter(np.pad(g, 2).astype(np.float32), 1.1)
            verts, faces, _, _ = measure.marching_cubes(fld, 0.5, spacing=(H, H, H))
            verts = verts - 2 * H + roi[0] + 0.5 * H
            faces = faces[:, ::-1]
            m = trimesh.Trimesh(verts, faces, process=True)
            trimesh.smoothing.filter_taubin(m, lamb=0.5, nu=-0.53, iterations=12)
            target = max(len(F0) * 1.3, 8000)
            red0 = float(np.clip(1 - target / len(m.faces), 0, 0.97))
            m_out = None
            cand = m
            for scale in (1.0, 0.7, 0.4, 0.0):
                if scale > 0.0:
                    V, F = fast_simplification.simplify(np.asarray(m.vertices, np.float32), np.asarray(m.faces, np.int32), red0 * scale)
                    cand = trimesh.Trimesh(V, F, process=True)
                else:
                    cand = m.copy()
                trimesh.repair.fill_holes(cand)
                trimesh.repair.fix_normals(cand)
                if cand.volume < 0:
                    cand.invert()
                if cand.is_watertight:
                    m_out = cand
                    break
            m = m_out if m_out is not None else cand
            c0 = trimesh.Trimesh(V0, F0, process=False).triangles_center
            _, idx = cKDTree(c0).query(m.triangles_center)
            FL = FL0[idx] if len(FL0) == len(F0) else np.zeros(len(m.faces), np.uint8)
            vol0 = abs(trimesh.Trimesh(V0, F0, process=False).volume)
            print(f'  {sid}: {len(F0)} -> {len(m.faces)} tris, volume {vol0 * 1e6:.0f} -> {abs(m.volume) * 1e6:.0f} cm3, wt={m.is_watertight}')
            out[f'{sid}__V'] = np.asarray(m.vertices, np.float32)
            out[f'{sid}__F'] = np.asarray(m.faces, np.int32)
            out[f'{sid}__FL'] = np.asarray(FL, np.uint8)

    np.savez_compressed(os.path.join(CACHE, 'filled.npz'), **out)
    print(f'filled.npz written in {time.time() - t0:.0f}s')


if __name__ == '__main__':
    main()
