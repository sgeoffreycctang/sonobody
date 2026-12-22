"""Stage 2 (system Python, numpy/scipy/trimesh): bilateral hip anatomy processing + GLB export.

python3 pipeline/process.py

- converts Blender world coords -> three.js (x, z, -y), centred on X=0.0 bilateral hip origin
- harmonic fibre field per muscle / nerve / vessel / ligament (Laplace solve between
  origin and insertion boundaries) -> per-vertex fibre direction (_FIBER) + coordinate (_FIBERU)
- smooth tendon / aponeurosis mask from Z-Anatomy tendon material slots (_TENDON)
- bone cavity shading (_AO) and articular-cartilage split
- cropping to the bilateral region of interest (X, Y, Z) with capped, watertight cuts
- custom GLB writer (float32 positions, normals/fibre, masks)
"""
import json
import os
import struct
import sys

import numpy as np
import scipy.sparse as sp
import scipy.sparse.linalg as spla
from scipy.spatial import cKDTree
import trimesh

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE = os.path.join(ROOT, '.cache')
OUT_DIR = os.path.join(ROOT, 'public', 'models')
os.makedirs(OUT_DIR, exist_ok=True)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import catalog as _cat_hip  # noqa: E402
from catalog import Z_MIN, Z_MAX, ATTACH_PREFIX  # noqa: E402
from config import POD_SPECS  # noqa: E402
from mesh_repair import quantization_safe_polish_scene  # noqa: E402

ORIGIN = np.array(getattr(_cat_hip, 'ORIGIN', POD_SPECS['hip']['origin_blender']), dtype=np.float64)
X_MIN = getattr(_cat_hip, 'X_MIN', -0.250)
X_MAX = getattr(_cat_hip, 'X_MAX', 0.250)
Y_MIN = getattr(_cat_hip, 'Y_MIN', -0.160)
Y_MAX = getattr(_cat_hip, 'Y_MAX', 0.180)


def to_three(V):
    p = V.astype(np.float64) - ORIGIN
    return np.stack([p[:, 0], p[:, 2], -p[:, 1]], axis=1)


# ------------------------------------------------------------------ mesh utils
def cotan_laplacian(V, F):
    n = len(V)
    I, J, W = [], [], []
    for k in range(3):
        i, j, o = F[:, k], F[:, (k + 1) % 3], F[:, (k + 2) % 3]
        u = V[i] - V[o]
        v = V[j] - V[o]
        cross = np.linalg.norm(np.cross(u, v), axis=1)
        cot = np.einsum('ij,ij->i', u, v) / np.maximum(cross, 1e-12)
        cot = np.clip(cot, -10, 10) * 0.5
        I += [i, j]
        J += [j, i]
        W += [cot, cot]
    I = np.concatenate(I)
    J = np.concatenate(J)
    W = np.concatenate(W)
    W = np.maximum(W, 1e-6)  # keep the system well conditioned on poor triangles
    A = sp.coo_matrix((W, (I, J)), shape=(n, n)).tocsr()
    L = sp.diags(np.asarray(A.sum(axis=1)).ravel()) - A
    return L.tocsr()


def harmonic(V, F, a_idx, b_idx):
    n = len(V)
    L = cotan_laplacian(V, F)
    fixed = np.zeros(n, bool)
    val = np.zeros(n)
    fixed[a_idx] = True
    fixed[b_idx] = True
    val[b_idx] = 1.0
    val[a_idx] = 0.0
    free = ~fixed
    if free.sum() == 0:
        return val
    Lff = L[free][:, free]
    rhs = -L[free][:, fixed] @ val[fixed]
    Lff = Lff + sp.identity(Lff.shape[0]) * 1e-9
    val[free] = spla.spsolve(Lff.tocsc(), rhs)
    return np.clip(val, 0, 1)


def face_gradient(V, F, u):
    v0, v1, v2 = V[F[:, 0]], V[F[:, 1]], V[F[:, 2]]
    n = np.cross(v1 - v0, v2 - v0)
    area2 = np.linalg.norm(n, axis=1, keepdims=True)
    nn = n / np.maximum(area2, 1e-12)
    g = (
        np.cross(nn, v2 - v1) * u[F[:, 0], None]
        + np.cross(nn, v0 - v2) * u[F[:, 1], None]
        + np.cross(nn, v1 - v0) * u[F[:, 2], None]
    ) / np.maximum(area2, 1e-12)
    return g, area2.ravel() * 0.5


def vertex_average(n, F, face_vals, w):
    out = np.zeros((n, face_vals.shape[1]))
    for k in range(3):
        np.add.at(out, F[:, k], face_vals * w[:, None])
    return out


def vertex_normals(V, F):
    fn = np.cross(V[F[:, 1]] - V[F[:, 0]], V[F[:, 2]] - V[F[:, 0]])
    vn = np.zeros_like(V)
    for k in range(3):
        np.add.at(vn, F[:, k], fn)
    return vn / np.maximum(np.linalg.norm(vn, axis=1, keepdims=True), 1e-12)


def adjacency(n, F):
    I = np.concatenate([F[:, 0], F[:, 1], F[:, 2], F[:, 1], F[:, 2], F[:, 0]])
    J = np.concatenate([F[:, 1], F[:, 2], F[:, 0], F[:, 0], F[:, 1], F[:, 2]])
    A = sp.coo_matrix((np.ones(len(I)), (I, J)), shape=(n, n)).tocsr()
    A.data[:] = 1
    deg = np.asarray(A.sum(axis=1)).ravel()
    return sp.diags(1.0 / np.maximum(deg, 1)) @ A


def smooth_scalar(n, F, s, iters=6, lam=0.6):
    P = adjacency(n, F)
    for _ in range(iters):
        s = (1 - lam) * s + lam * (P @ s)
    return s


def pca_axis(V):
    c = V - V.mean(0)
    _, e = np.linalg.eigh(np.cov(c.T))
    return e[:, 2], c @ e[:, 2]


# Max tendon/aponeurosis length (proximal, distal) in metres, measured from each end of the muscle.
TENDON_CAP = {
    'sartorius': (0.025, 0.06), 'pectineus': (0.012, 0.012), 'rectus_fem': (0.07, 0.08),
    'tfl': (0.015, 0.0), 'gracilis': (0.03, 0.08), 'add_longus': (0.035, 0.01),
    'add_brevis': (0.015, 0.01), 'iliacus': (0.0, 0.05), 'psoas': (0.0, 0.06),
    'vastus_lat': (0.02, 0.08), 'vastus_med': (0.01, 0.06), 'vastus_int': (0.01, 0.06),
}


# ------------------------------------------------------------------ fibre field
def fibre_field(sid, V, F, FL, attach):
    """Return per-vertex unit fibre direction + harmonic coordinate (both in Blender space)."""
    n = len(V)
    tree = cKDTree(V)
    A, B = set(), set()
    for name, pts in attach.items():
        idx = tree.query_ball_point(pts, r=0.004)
        s = set(i for l in idx for i in l)
        is_origin = '.o' in name[name.rfind(' '):] or name.split('.')[-1].startswith('o')
        (A if is_origin else B).update(s)
    axis, proj = pca_axis(V)
    lo, hi = np.quantile(proj, [0.04, 0.96])
    if not A and not B:
        tv = np.unique(F[FL == 1].ravel()) if (FL == 1).any() else np.array([], int)
        if len(tv) > 20:
            mid = np.median(proj)
            A = set(tv[proj[tv] < mid - 0.25 * (hi - lo)])
            B = set(tv[proj[tv] > mid + 0.25 * (hi - lo)])
    if not A:
        if B:
            bmean = proj[list(B)].mean()
            A = set(np.where(proj < lo)[0]) if bmean > np.median(proj) else set(np.where(proj > hi)[0])
        else:
            A = set(np.where(proj < lo)[0])
    if not B:
        amean = proj[list(A)].mean()
        B = set(np.where(proj > hi)[0]) if amean < np.median(proj) else set(np.where(proj < lo)[0])
    B -= A
    if len(A) < 3 or len(B) < 3:
        A = set(np.where(proj < lo)[0])
        B = set(np.where(proj > hi)[0])
    u = harmonic(V, F, np.array(sorted(A)), np.array(sorted(B)))
    g, area = face_gradient(V, F, u)
    vg = vertex_average(n, F, g, area)
    norm = np.linalg.norm(vg, axis=1)
    bad = norm < 1e-9
    vg[bad] = axis
    vg /= np.maximum(np.linalg.norm(vg, axis=1, keepdims=True), 1e-12)
    vn = vertex_normals(V, F)
    vg = vg - vn * np.einsum('ij,ij->i', vg, vn)[:, None]
    vg /= np.maximum(np.linalg.norm(vg, axis=1, keepdims=True), 1e-12)
    return vg, u


def tube_fibre(V, F):
    """Fibre = local tube axis per connected component (nerves, vessels, viscera)."""
    m = trimesh.Trimesh(V, F, process=False)
    out = np.zeros_like(V)
    U = np.zeros(len(V))
    labels = trimesh.graph.connected_component_labels(m.face_adjacency, len(F))
    for lab in np.unique(labels):
        fi = np.where(labels == lab)[0]
        vi = np.unique(F[fi].ravel())
        if len(vi) < 12:
            out[vi] = pca_axis(V)[0]
            continue
        remap = -np.ones(len(V), int)
        remap[vi] = np.arange(len(vi))
        sub_F = remap[F[fi]]
        sub_V = V[vi]
        axis, proj = pca_axis(sub_V)
        lo, hi = np.quantile(proj, [0.02, 0.98])
        a = np.where(proj <= lo)[0]
        b = np.where(proj >= hi)[0]
        try:
            u = harmonic(sub_V, sub_F, a, b)
            g, area = face_gradient(sub_V, sub_F, u)
            vg = vertex_average(len(sub_V), sub_F, g, area)
            vg /= np.maximum(np.linalg.norm(vg, axis=1, keepdims=True), 1e-12)
        except Exception:
            vg = np.tile(axis, (len(sub_V), 1))
            u = (proj - lo) / max(hi - lo, 1e-9)
        out[vi] = vg
        U[vi] = u
    return np.nan_to_num(out, nan=0.0), np.nan_to_num(U, nan=0.5)


# ------------------------------------------------------------------ cropping
def crop(V, F, attrs, watertight):
    """Crop to bilateral X/Y/Z bounds. Caps closed meshes; attributes via nearest vertex."""
    m = trimesh.Trimesh(V.astype(np.float64), F, process=False)
    planes = []
    if V[:, 2].min() < Z_MIN:
        planes.append(([0, 0, 1], [0, 0, Z_MIN]))
    if V[:, 2].max() > Z_MAX:
        planes.append(([0, 0, -1], [0, 0, Z_MAX]))
    if X_MIN is not None and V[:, 0].min() < X_MIN:
        planes.append(([1, 0, 0], [X_MIN, 0, 0]))
    if X_MAX is not None and V[:, 0].max() > X_MAX:
        planes.append(([-1, 0, 0], [X_MAX, 0, 0]))
    if Y_MIN is not None and V[:, 1].min() < Y_MIN:
        planes.append(([0, 1, 0], [0, Y_MIN, 0]))
    if Y_MAX is not None and V[:, 1].max() > Y_MAX:
        planes.append(([0, -1, 0], [0, Y_MAX, 0]))
    if not planes:
        return V, F, attrs

    cap = watertight and m.is_watertight
    try:
        for norm, orig in planes:
            if len(m.faces) == 0:
                break
            m = trimesh.intersections.slice_mesh_plane(m, norm, orig, cap=cap)
    except Exception as e:
        print('   cap failed, uncapped crop:', e)
        m = trimesh.Trimesh(V.astype(np.float64), F, process=False)
        for norm, orig in planes:
            if len(m.faces) == 0:
                break
            m = trimesh.intersections.slice_mesh_plane(m, norm, orig, cap=False)
    if len(m.faces) == 0:
        return None, None, None
    nv = np.asarray(m.vertices)
    nf = np.asarray(m.faces)
    _, nn = cKDTree(V).query(nv)
    return nv, nf, {k: a[nn] for k, a in attrs.items()}


# ------------------------------------------------------------------ GLB writer
class GLB:
    def __init__(self):
        self.bin = bytearray()
        self.views = []
        self.acc = []
        self.meshes = []
        self.nodes = []

    def _view(self, data, target=None):
        while len(self.bin) % 4:
            self.bin += b'\0'
        off = len(self.bin)
        self.bin += data
        v = {'buffer': 0, 'byteOffset': off, 'byteLength': len(data)}
        if target:
            v['target'] = target
        self.views.append(v)
        return len(self.views) - 1

    def accessor(self, arr, ctype, typ, normalized=False, target=34962, minmax=False):
        view = self._view(arr.tobytes(), target)
        a = {'bufferView': view, 'componentType': ctype, 'count': int(arr.shape[0]), 'type': typ}
        if normalized:
            a['normalized'] = True
        if minmax:
            a['min'] = arr.min(0).tolist()
            a['max'] = arr.max(0).tolist()
        self.acc.append(a)
        return len(self.acc) - 1

    def add_mesh(self, name, V, F, attrs, extras):
        prim = {'attributes': {}, 'mode': 4}
        prim['attributes']['POSITION'] = self.accessor(V.astype(np.float32), 5126, 'VEC3', minmax=True)
        prim['attributes']['NORMAL'] = self.accessor(attrs['normal'].astype(np.float32), 5126, 'VEC3')
        fib = attrs.get('fiber', np.zeros((len(V), 3)))
        fu = attrs.get('fiberu', np.zeros(len(V)))
        prim['attributes']['TEXCOORD_0'] = self.accessor(fib[:, :2].astype(np.float32), 5126, 'VEC2')
        prim['attributes']['TEXCOORD_1'] = self.accessor(np.stack([fib[:, 2], fu], 1).astype(np.float32), 5126, 'VEC2')
        col = np.stack([
            attrs.get('tendon', np.zeros(len(V))),
            attrs.get('ao', np.ones(len(V))),
            attrs.get('aux', np.zeros(len(V))),
            np.ones(len(V)),
        ], 1)
        prim['attributes']['COLOR_0'] = self.accessor(np.clip(col, 0, 1).astype(np.float32), 5126, 'VEC4')
        idx = F.astype(np.uint32 if len(V) > 65535 else np.uint16).ravel()
        prim['indices'] = self.accessor(idx.reshape(-1, 1), 5125 if idx.dtype == np.uint32 else 5123, 'SCALAR', target=34963)
        self.acc[prim['indices']]['count'] = int(len(idx))
        self.meshes.append({'name': name, 'primitives': [prim], 'extras': dict(extras)})
        self.nodes.append({'name': name, 'mesh': len(self.meshes) - 1, 'extras': dict(extras)})

    def write(self, path):
        gltf = {
            'asset': {'version': '2.0', 'generator': 'sonopelvis-v5.1'},
            'scene': 0,
            'scenes': [{'nodes': list(range(len(self.nodes)))}],
            'nodes': self.nodes,
            'meshes': self.meshes,
            'accessors': self.acc,
            'bufferViews': self.views,
            'buffers': [{'byteLength': len(self.bin)}],
        }
        js = json.dumps(gltf, separators=(',', ':')).encode()
        js += b' ' * ((4 - len(js) % 4) % 4)
        bn = bytes(self.bin) + b'\0' * ((4 - len(self.bin) % 4) % 4)
        with open(path, 'wb') as f:
            f.write(struct.pack('<III', 0x46546C67, 2, 12 + 8 + len(js) + 8 + len(bn)))
            f.write(struct.pack('<II', len(js), 0x4E4F534A))
            f.write(js)
            f.write(struct.pack('<II', len(bn), 0x004E4942))
            f.write(bn)


# ------------------------------------------------------------------ main
def main():
    raw = np.load(os.path.join(CACHE, 'zanat_raw.npz'))
    meta = json.load(open(os.path.join(CACHE, 'zanat_raw.json')))
    att_all = {k[5:]: raw[k] for k in raw.files if k.startswith('att::')}
    extra = os.path.join(CACHE, 'authored.npz')
    authored = json.load(open(extra.replace('.npz', '.json'))) if os.path.exists(extra) else {'structures': []}
    auth_raw = np.load(extra) if os.path.exists(extra) else None

    glb = GLB()
    manifest = []
    total = 0
    collected = []
    fp = os.path.join(CACHE, 'filled.npz')

    from process_neck_bp import (
        clean_manifold_components,
        is_strictly_manifold_watertight,
        keep_multi_for,
        mesh_topology_stats,
        repair_mesh,
        sdf_watertight_shell_or_solid,
        simplify_cap_watertight,
    )
    from sheet_utils import extract_submesh_and_extrude, extrude_surface_to_thin_sheet

    HIP_MAX_TRIS = {
        'bone': 5500, 'muscle': 3000, 'fascia': 2800, 'skin': 7000,
        'cartilage': 2400, 'labrum': 2400, 'capsule': 2800,
        'ligament': 2400, 'bursa': 1500, 'artery': 2000, 'vein': 2000,
        'nerve': 2000, 'articular_nerve': 1400,
        'viscus': 2800, 'bowel': 2800, 'fluid_viscus': 2200,
        'fat': 2200, 'gland': 2200, 'node': 1400,
    }
    filled = np.load(fp) if os.path.exists(fp) else None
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
    if filled is not None:
        for sid in ordered_sids:
            if f'{sid}__V' in filled.files and not by_sid[sid][2]:
                s_old, _, _ = by_sid[sid]
                by_sid[sid] = (s_old, filled, False)

    for sid in ordered_sids:
        s, src, is_authored = by_sid[sid]
        cat = s['category']
        V = src[f'{sid}__V'].astype(np.float64)
        F = src[f'{sid}__F'].astype(np.int64)
        FL = src[f'{sid}__FL']
        m = trimesh.Trimesh(V, F, process=True, validate=False)
        V = np.asarray(m.vertices)
        F = np.asarray(m.faces)
        if len(FL) != len(F):
            FL = np.zeros(len(F), np.uint8)
        n = len(V)
        attrs = {}
        if cat in ('muscle',):
            t = np.zeros(n)
            c = np.zeros(n)
            np.add.at(t, F[FL == 1].ravel(), 1.0)
            np.add.at(c, F.ravel(), 1.0)
            attrs['tendon'] = np.clip(smooth_scalar(n, F, t / np.maximum(c, 1), iters=8), 0, 1)
        try:
            if cat == 'muscle':
                prefs = ATTACH_PREFIX.get(sid, [])
                want_end = 'l' if sid.endswith('_l') else 'r'
                att = {
                    k: v for k, v in att_all.items()
                    if any(k.startswith(p) for p in prefs) and k.endswith(want_end)
                }
                fib, u = fibre_field(sid, V, F, FL, att)
                attrs['fiber'] = fib
                attrs['fiberu'] = u
            elif cat in ('nerve', 'artery', 'vein', 'ligament', 'articular_nerve', 'viscus', 'bowel', 'fluid_viscus', 'fat', 'gland'):
                fib, u = tube_fibre(V, F)
                attrs['fiber'] = fib
                attrs['fiberu'] = u
        except Exception as e:
            print('   fibre failed', sid, e)

        base_sid = sid[:-2] if sid.endswith('_l') else sid
        if cat == 'muscle' and base_sid in TENDON_CAP and 'tendon' in attrs:
            ax, pr = pca_axis(V)
            if np.corrcoef(pr, V[:, 2])[0, 1] < 0:
                pr = -pr
            cp, cd = TENDON_CAP[base_sid]
            dp, dd = pr.max() - pr, pr - pr.min()
            win = np.maximum(np.clip((cp - dp) / 0.008 + 1, 0, 1), np.clip((cd - dd) / 0.008 + 1, 0, 1))
            attrs['tendon'] = attrs['tendon'] * win

        if cat == 'bone':
            L = cotan_laplacian(V, F)
            vn = vertex_normals(V, F)
            hn = -(L @ V)
            H = np.einsum('ij,ij->i', hn, vn)
            H = smooth_scalar(n, F, H, iters=4)
            sc = np.quantile(np.abs(H), 0.95) + 1e-12
            attrs['ao'] = np.clip(1.0 - 0.55 * np.clip(-H / sc, 0, 1), 0, 1) ** 1.2
            cart = np.zeros(n)
            cnt = np.zeros(n)
            np.add.at(cart, F[FL == 2].ravel(), 1.0)
            np.add.at(cnt, F.ravel(), 1.0)
            attrs['aux'] = np.clip(smooth_scalar(n, F, cart / np.maximum(cnt, 1), iters=3), 0, 1)

        watertight = cat != 'skin'
        max_tris_ovr = getattr(_cat_hip, 'MAX_TRIS_OVERRIDE', {})
        sid_base = sid[:-2] if sid.endswith('_l') else sid
        max_t = int(max_tris_ovr.get(sid, max_tris_ovr.get(sid_base, HIP_MAX_TRIS.get(cat, 3000))))
        if watertight:
            m_pre = trimesh.Trimesh(V, F, process=True, validate=False)
            if sid in ('piriformis_fascia', 'piriformis_fascia_l'):
                parts_pf = sorted(m_pre.split(only_watertight=False), key=lambda p: abs(p.volume), reverse=True)
                if parts_pf:
                    Vp_f, Fp_f = extract_submesh_and_extrude(
                        parts_pf[0],
                        lambda fc, fn: fc[:, 1] <= float(np.quantile(fc[:, 1], 0.85)),
                        offset=0.0,
                        thickness=0.00060,
                        target_tris=max_t,
                        smooth_iters=2,
                        keep_multi=False,
                        sid=sid,
                    )
                    V, F = Vp_f, Fp_f
                    if attrs:
                        _, nn_p = cKDTree(np.asarray(m.vertices, np.float64)).query(V)
                        attrs = {k: a[nn_p] for k, a in attrs.items()}
            elif (not is_strictly_manifold_watertight(m_pre) or sid in ('iliopect_arch', 'iliopect_arch_l')) and len(m_pre.split(only_watertight=False)) > 1:
                m_pre = clean_manifold_components(m_pre, keep_multi=keep_multi_for(sid, cat))
                if is_strictly_manifold_watertight(m_pre):
                    V, F = np.asarray(m_pre.vertices, np.float64), np.asarray(m_pre.faces, np.int64)
                    if attrs:
                        _, nn_p = cKDTree(np.asarray(m.vertices, np.float64)).query(V)
                        attrs = {k: a[nn_p] for k, a in attrs.items()}

        V2, F2, attrs2 = crop(V, F, attrs, watertight)
        if V2 is None:
            print('   cropped away', sid)
            continue

        if watertight:
            mc0 = trimesh.Trimesh(V2, F2, process=True, validate=False)
            if not is_strictly_manifold_watertight(mc0):
                repair_mesh(mc0)
                if is_strictly_manifold_watertight(mc0):
                    V2_r = np.asarray(mc0.vertices, np.float64)
                    F2_r = np.asarray(mc0.faces, np.int64)
                    if attrs2:
                        _, nn = cKDTree(V2).query(V2_r)
                        attrs2 = {k: a[nn] for k, a in attrs2.items()}
                    V2, F2 = V2_r, F2_r
            if not is_strictly_manifold_watertight(mc0):
                if cat in ('fascia', 'capsule', 'ligament', 'bursa') and not mc0.is_watertight:
                    thick = 0.0012 if cat == 'capsule' else (0.0009 if cat in ('ligament', 'bursa') else (0.0022 if sid in ('it_tract', 'it_tract_l') else 0.0007))
                    V2_s, F2_s = extrude_surface_to_thin_sheet(
                        np.asarray(mc0.vertices, np.float64), np.asarray(mc0.faces, np.int64),
                        thickness=thick, target_tris=max_t, keep_multi=keep_multi_for(sid, cat), sid=sid,
                    )
                else:
                    V2_s, F2_s = simplify_cap_watertight(
                        np.asarray(mc0.vertices, np.float64), np.asarray(mc0.faces, np.int64),
                        max_t, require_wt=True, cat=cat, allow_remesh=True, sid=sid,
                    )
                    if not is_strictly_manifold_watertight(trimesh.Trimesh(V2_s, F2_s, process=False)):
                        V2_s, F2_s = sdf_watertight_shell_or_solid(
                            np.asarray(mc0.vertices, np.float64), np.asarray(mc0.faces, np.int64),
                            cat, max_t, thin_shell=(cat in ('fascia', 'capsule', 'ligament', 'bursa')), sid=sid,
                        )
                if len(F2_s) >= 8:
                    if attrs2:
                        _, nn = cKDTree(V2).query(V2_s)
                        attrs2 = {k: a[nn] for k, a in attrs2.items()}
                    V2, F2 = V2_s, F2_s

        if len(F2) > int(max_t * 1.08):
            try:
                if watertight:
                    V_s, F_s = simplify_cap_watertight(V2, F2, max_t, require_wt=True, cat=cat, allow_remesh=(cat not in ('fascia', 'pleura', 'meninges')), sid=sid)
                else:
                    import fast_simplification
                    red = float(np.clip(1.0 - float(max_t) / len(F2), 0.0, 0.96))
                    Vs, Fs = fast_simplification.simplify(V2.astype(np.float32), F2.astype(np.int32), red)
                    ms = trimesh.Trimesh(Vs, Fs, process=True)
                    trimesh.repair.fix_normals(ms)
                    V_s, F_s = np.asarray(ms.vertices, np.float64), np.asarray(ms.faces, np.int64)
                if len(F_s) >= 8:
                    if attrs2:
                        _, nn = cKDTree(V2).query(V_s)
                        attrs2 = {k: a[nn] for k, a in attrs2.items()}
                    V2, F2 = V_s, F_s
            except Exception as e:
                print('   simplify skipped', sid, e)

        if cat != 'skin':
            mc = trimesh.Trimesh(V2, F2, process=False)
            if mc.volume < 0:
                F2 = F2[:, ::-1].copy()
            if not is_strictly_manifold_watertight(trimesh.Trimesh(V2, F2, process=False)):
                op, nm, cc, vol = mesh_topology_stats(trimesh.Trimesh(V2, F2, process=False))
                print(f'   WARN hip non-wt: {sid} ({cat}) op={op} nm={nm} cc={cc} vol={vol:.2e}')

        Vt = to_three(V2)
        attrs2 = dict(attrs2)
        if 'fiber' in attrs2:
            fb = attrs2['fiber']
            attrs2['fiber'] = np.stack([fb[:, 0], fb[:, 2], -fb[:, 1]], 1)
        attrs2['normal'] = vertex_normals(Vt, F2)
        collected.append((s, sid, cat, Vt, F2, attrs2))
        print(f'{sid:24s} {cat:12s} tris={len(F2):7d} fibre={"fiber" in attrs2}')

    quantization_safe_polish_scene(collected, vp=16)
    bake_ao(collected)
    for s, sid, cat, Vt, F2, attrs2 in collected:
        lo, hi = Vt.min(0), Vt.max(0)
        extras = {'id': sid, 'name': s['name'], 'category': cat}
        glb.add_mesh(sid, Vt, F2, attrs2, extras)
        total += len(F2)
        manifest.append({
            'id': sid, 'name': s['name'], 'category': cat, 'tris': int(len(F2)),
            'center': ((lo + hi) / 2).round(5).tolist(), 'min': lo.round(5).tolist(), 'max': hi.round(5).tolist(),
            'note': s.get('note', ''),
        })
    path = os.path.join(CACHE, 'hip_v2_raw.glb')
    glb.write(path)
    pins = {k: to_three(np.array([v]))[0].round(5).tolist() for k, v in meta['pins'].items()}
    with open(os.path.join(OUT_DIR, 'hip_v2_manifest.json'), 'w') as fp:
        json.dump({'origin_blender': ORIGIN.tolist(), 'structures': manifest, 'landmarks': pins}, fp, indent=1)
    print(f'TOTAL tris {total:,}  -> {path} {os.path.getsize(path)/1e6:.1f} MB')


def bake_ao(collected, R=0.014, nray=20):
    """Ray-traced ambient occlusion over the whole assembly (occluders: opaque structures)."""
    import time
    try:
        from trimesh.ray.ray_pyembree import RayMeshIntersector
    except Exception as e:
        print('   AO skipped (no embree):', e)
        return
    t0 = time.time()
    occ = [
        trimesh.Trimesh(Vt, F2, process=False)
        for s, sid, cat, Vt, F2, a in collected
        if cat not in ('skin', 'fascia', 'bursa', 'articular_nerve')
    ]
    scene = trimesh.util.concatenate(occ)
    rmi = RayMeshIntersector(scene)
    rng = np.random.default_rng(7)
    u1, u2 = rng.random(nray), rng.random(nray)
    r = np.sqrt(u1)
    ph = 2 * np.pi * u2
    local = np.stack([r * np.cos(ph), r * np.sin(ph), np.sqrt(1 - u1)], 1)
    for s, sid, cat, Vt, F2, attrs in collected:
        if cat == 'skin':
            continue
        N = attrs['normal']
        n = len(Vt)
        a = np.where(np.abs(N[:, 1:2]) < 0.9, np.array([[0, 1.0, 0]]), np.array([[1.0, 0, 0]]))
        T = np.cross(N, a)
        T /= np.linalg.norm(T, axis=1, keepdims=True) + 1e-12
        B = np.cross(N, T)
        occl = np.zeros(n)
        step = max(1, 400000 // nray)
        for i0 in range(0, n, step):
            sl = slice(i0, min(n, i0 + step))
            D = (
                local[None, :, 0:1] * T[sl, None, :]
                + local[None, :, 1:2] * B[sl, None, :]
                + local[None, :, 2:3] * N[sl, None, :]
            ).reshape(-1, 3)
            O = np.repeat(Vt[sl] + N[sl] * 0.00025, nray, axis=0)
            loc, iray, _ = rmi.intersects_location(O, D, multiple_hits=False)
            if len(iray):
                d = np.linalg.norm(loc - O[iray], axis=1)
                w = np.clip(1 - d / R, 0, 1)
                np.add.at(occl, sl.start + iray // nray, w)
        occl /= nray
        ao = np.clip(1 - 1.15 * occl, 0.12, 1.0)
        ao = smooth_scalar(n, F2, ao, iters=2)
        attrs['ao'] = np.minimum(attrs.get('ao', np.ones(n)), ao)
    print(f'   AO baked in {time.time() - t0:.0f}s')


if __name__ == '__main__':
    main()
