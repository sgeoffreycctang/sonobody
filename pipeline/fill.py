"""Compartment fill: close the artificial fat gaps around under-filled Z-Anatomy muscles.

Z-Anatomy muscles are modelled as slender bellies; in the groin, iliacus / psoas / pectineus float
in ~1-1.5 cm of "fat" between fascia iliaca, the pubic ramus and the capsule. In vivo the
iliopsoas fills its osteofascial compartment and lies directly on the superior pubic ramus and
capsule (this is exactly what a PENG view shows). We therefore:

  1. voxelise the groin region (0.8 mm) - growers, blockers (bone, fascia, ligaments, capsule,
     bursae, nerves, vessels, all other muscles);
  2. grow each grower geodesically (6-connected, competing) into free space by up to GROW_MM,
     only below the pelvic brim (tapered to 0 above it), never through blockers;
  3. smooth + marching cubes + Taubin + decimate, transfer tendon flags from the original mesh.

Writes .cache/filled.npz ({sid}__V/__F/__FL, Blender coordinates). process.py prefers these meshes.
"""
import os, json, time
import numpy as np
import trimesh
from scipy import ndimage
from scipy.spatial import cKDTree
from skimage import measure
import fast_simplification

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE = os.path.join(ROOT, '.cache')
H = 0.0008                                   # voxel size (m)
ROI = np.array([[-0.140, -0.070, 0.715], [0.004, 0.052, 1.165]])
GROWERS = ['iliacus', 'psoas', 'pectineus']
GROW_MM = {'iliacus': 5.0, 'psoas': 5.0, 'pectineus': 3.5}   # outside the fascia-iliaca compartment
DEEP_MM = {'iliacus': 20.0, 'psoas': 20.0}                  # inside it (deep to fascia iliaca, down to bone/capsule)
Z_FULL, Z_ZERO = 0.930, 0.965                # growth tapers to zero above the pelvic brim
SKIP_BLOCK = {'skin', 'psoas_tendon'}        # never a blocker (tendon embeds inside psoas)
SOFT_CATS = {'node'}                         # lymph nodes: growth may displace them (fat-like)


def grid_shape():
    return tuple(np.ceil((ROI[1] - ROI[0]) / H).astype(int))


def surface_vox(V, F, shape):
    """Voxels touched by the surface (dense barycentric sampling, area-proportional)."""
    m = trimesh.Trimesh(V, F, process=False)
    n = int(min(6e6, max(2e4, m.area / (0.35 * H) ** 2)))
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
    raw = np.load(os.path.join(CACHE, 'zanat_raw.npz'))
    meta = json.load(open(os.path.join(CACHE, 'zanat_raw.json')))
    items = [(s, raw) for s in meta['structures']]
    ap = os.path.join(CACHE, 'authored.npz')
    if os.path.exists(ap):
        aj = json.load(open(ap.replace('.npz', '.json'))); ar = np.load(ap)
        items += [(s, ar) for s in aj['structures'] if s['category'] not in ('articular_nerve',)]
    shape = grid_shape()
    print('grid', shape, f'{np.prod(shape) / 1e6:.1f} Mvox')

    vox_cache = os.path.join(CACHE, 'fill_vox.npz')
    if os.environ.get('FILL_REUSE') == '1' and os.path.exists(vox_cache):
        vc = np.load(vox_cache)
        block, fi = vc['block'], vc['fi']
        grow = {sid: vc[f'g_{sid}'] for sid in GROWERS}
        print('voxel grids reused')
    else:
        block = np.zeros(shape, bool); fi = np.zeros(shape, bool)
        grow = {}
        for s, src in items:
            sid, cat = s['id'], s['category']
            if sid in SKIP_BLOCK or cat in SOFT_CATS:
                continue
            V = src[f'{sid}__V'].astype(np.float64); F = src[f'{sid}__F'].astype(np.int64)
            if np.any(V.max(0) < ROI[0]) or np.any(V.min(0) > ROI[1]):
                continue
            m = trimesh.Trimesh(V, F, process=True, validate=False)
            V, F = np.asarray(m.vertices), np.asarray(m.faces)
            if sid in GROWERS:
                grow[sid] = solid_vox(V, F, shape)
            elif cat in ('fascia',):
                sv = ndimage.binary_dilation(surface_vox(V, F, shape), iterations=1)  # sheets: leak-proof
                block |= sv
                if sid == 'fascia_iliaca':
                    fi = sv
            else:
                block |= solid_vox(V, F, shape) if m.is_watertight else ndimage.binary_dilation(surface_vox(V, F, shape))
        np.savez_compressed(vox_cache, block=block, fi=fi, **{f'g_{k}': v for k, v in grow.items()})
    print(f'voxelised in {time.time() - t0:.0f}s', {k: int(v.sum()) for k, v in grow.items()})

    # compartment = voxels deep (posterior, Blender +y) to the anterior-most fascia iliaca voxel of each (x, z) column
    has = fi.any(axis=1)
    jfi = np.where(has, np.argmax(fi, axis=1), shape[1] + 1)            # (nx, nz)
    deep = np.arange(shape[1])[None, :, None] > jfi[:, None, :]
    z = ROI[0][2] + (np.arange(shape[2]) + 0.5) * H
    taper = np.clip((Z_ZERO - z) / (Z_ZERO - Z_FULL), 0, 1)[None, None, :]
    taken = block.copy()
    for g in grow.values():
        taken |= g
    st = ndimage.generate_binary_structure(3, 1)
    lim = {sid: (taper * np.where(deep, DEEP_MM.get(sid, GROW_MM[sid]), GROW_MM[sid]) / (H * 1000)) for sid in GROWERS}
    N = int(max(max(DEEP_MM.values()), max(GROW_MM.values())) / (H * 1000))
    for it in range(N):
        for sid in GROWERS:
            front = ndimage.binary_dilation(grow[sid], structure=st) & ~taken & (lim[sid] > it)
            grow[sid] |= front
            taken |= front
    print(f'grown in {time.time() - t0:.0f}s', {k: int(v.sum()) for k, v in grow.items()})

    out = {}
    for sid in GROWERS:
        V0 = raw[f'{sid}__V'].astype(np.float64); F0 = raw[f'{sid}__F'].astype(np.int64); FL0 = raw[f'{sid}__FL']
        g = ndimage.binary_closing(grow[sid], structure=st, iterations=2)
        g = ndimage.binary_fill_holes(g)
        lab, n = ndimage.label(g)
        if n > 1:                                               # keep the main body only
            sizes = ndimage.sum(g, lab, range(1, n + 1)); g = lab == (1 + int(np.argmax(sizes)))
        fld = ndimage.gaussian_filter(np.pad(g, 2).astype(np.float32), 1.1)
        verts, faces, _, _ = measure.marching_cubes(fld, 0.5, spacing=(H, H, H))
        verts = verts - 2 * H + ROI[0] + 0.5 * H
        faces = faces[:, ::-1]                                  # outward normals
        m = trimesh.Trimesh(verts, faces, process=True)
        trimesh.smoothing.filter_taubin(m, lamb=0.5, nu=-0.53, iterations=12)
        target = max(len(F0) * 1.3, 8000)
        red0 = float(np.clip(1 - target / len(m.faces), 0, 0.97))
        m_out = None
        for scale in (1.0, 0.7, 0.4, 0.0):
            if scale > 0.0:
                V, F = fast_simplification.simplify(np.asarray(m.vertices, np.float32), np.asarray(m.faces, np.int32), red0 * scale)
                cand = trimesh.Trimesh(V, F, process=True)
            else:
                cand = m.copy()
            trimesh.repair.fill_holes(cand); trimesh.repair.fix_normals(cand)
            if cand.volume < 0:
                cand.invert()
            if cand.is_watertight:
                m_out = cand
                break
        m = m_out if m_out is not None else cand
        # tendon flags from nearest original face
        c0 = trimesh.Trimesh(V0, F0, process=False).triangles_center
        _, idx = cKDTree(c0).query(m.triangles_center)
        FL = FL0[idx] if len(FL0) == len(F0) else np.zeros(len(m.faces), np.uint8)
        vol0 = abs(trimesh.Trimesh(V0, F0, process=False).volume)
        print(f'  {sid}: {len(F0)} -> {len(m.faces)} tris, volume {vol0 * 1e6:.0f} -> {abs(m.volume) * 1e6:.0f} cm3,'
              f' watertight={m.is_watertight}')
        out[f'{sid}__V'] = np.asarray(m.vertices, np.float32)
        out[f'{sid}__F'] = np.asarray(m.faces, np.int32)
        out[f'{sid}__FL'] = np.asarray(FL, np.uint8)
    np.savez_compressed(os.path.join(CACHE, 'filled.npz'), **out)
    print(f'filled.npz written in {time.time() - t0:.0f}s')


if __name__ == '__main__':
    main()
