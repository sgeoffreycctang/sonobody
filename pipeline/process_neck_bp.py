"""Stage 2 (venv python): process Neck / BP / Shoulder meshes -> .cache/neck_bp_v1_raw.glb + public/models/neck_bp_v1_manifest.json."""
import json
import os
import sys
import numpy as np
import trimesh
from scipy.spatial import cKDTree
import fast_simplification

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE = os.path.join(ROOT, '.cache')
OUT_DIR = os.path.join(ROOT, 'public', 'models')
os.makedirs(OUT_DIR, exist_ok=True)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from catalog_neck_bp import Z_MIN, Z_MAX, X_MAX, ORIGIN, ATTACH_PREFIX  # noqa: E402
from process import (  # noqa: E402
    GLB,
    cotan_laplacian,
    vertex_normals,
    smooth_scalar,
    pca_axis,
    fibre_field,
    tube_fibre,
    bake_ao,
)

ORIGIN_ARR = np.array(ORIGIN, dtype=np.float64)


def to_three(V):
    p = V.astype(np.float64) - ORIGIN_ARR
    return np.stack([p[:, 0], p[:, 2], -p[:, 1]], axis=1)


def crop_roi(V, F, attrs, watertight):
    z = V[:, 2]
    x = V[:, 0]
    if z.min() >= Z_MIN and z.max() <= Z_MAX and x.max() <= X_MAX:
        return V, F, attrs
    m = trimesh.Trimesh(V.astype(np.float64), F, process=False)
    cap = watertight and m.is_watertight
    try:
        if z.min() < Z_MIN:
            m = trimesh.intersections.slice_mesh_plane(m, [0, 0, 1], [0, 0, Z_MIN], cap=cap)
        if len(m.faces) and m.vertices[:, 2].max() > Z_MAX:
            m = trimesh.intersections.slice_mesh_plane(m, [0, 0, -1], [0, 0, Z_MAX], cap=cap)
        if len(m.faces) and m.vertices[:, 0].max() > X_MAX:
            m = trimesh.intersections.slice_mesh_plane(m, [-1, 0, 0], [X_MAX, 0, 0], cap=cap)
    except Exception:
        m = trimesh.Trimesh(V.astype(np.float64), F, process=False)
        if z.min() < Z_MIN:
            m = trimesh.intersections.slice_mesh_plane(m, [0, 0, 1], [0, 0, Z_MIN], cap=False)
        if len(m.faces) and m.vertices[:, 2].max() > Z_MAX:
            m = trimesh.intersections.slice_mesh_plane(m, [0, 0, -1], [0, 0, Z_MAX], cap=False)
        if len(m.faces) and m.vertices[:, 0].max() > X_MAX:
            m = trimesh.intersections.slice_mesh_plane(m, [-1, 0, 0], [X_MAX, 0, 0], cap=False)
    if len(m.faces) == 0:
        return None, None, None
    nv = np.asarray(m.vertices)
    nf = np.asarray(m.faces)
    _, nn = cKDTree(V).query(nv)
    return nv, nf, {k: a[nn] for k, a in attrs.items()}


def simplify_cap(V, F, attrs, max_tris):
    if len(F) <= max_tris:
        return V, F, attrs
    red = float(np.clip(1.0 - float(max_tris) / len(F), 0.0, 0.96))
    Vs, Fs = fast_simplification.simplify(V.astype(np.float32), F.astype(np.int32), red)
    ms = trimesh.Trimesh(Vs, Fs, process=True, validate=False)
    V2, F2 = np.asarray(ms.vertices, np.float64), np.asarray(ms.faces, np.int64)
    if not attrs:
        return V2, F2, {}
    _, nn = cKDTree(V).query(V2)
    return V2, F2, {k: a[nn] for k, a in attrs.items()}


def main():
    raw = np.load(os.path.join(CACHE, 'neck_bp_raw.npz'))
    meta = json.load(open(os.path.join(CACHE, 'neck_bp_raw.json')))
    att_all = {k[5:]: raw[k] for k in raw.files if k.startswith('att::')}
    extra = os.path.join(CACHE, 'neck_bp_authored.npz')
    authored = json.load(open(extra.replace('.npz', '.json'))) if os.path.exists(extra) else {'structures': []}
    auth_raw = np.load(extra) if os.path.exists(extra) else None
    fp = os.path.join(CACHE, 'neck_bp_filled.npz')
    filled = np.load(fp) if os.path.exists(fp) else None

    glb = GLB()
    manifest = []
    collected = []
    total = 0

    items = [(s, raw) for s in meta['structures']] + [(s, auth_raw) for s in authored['structures']]
    for s, src in items:
        sid, cat = s['id'], s['category']
        if filled is not None and f'{sid}__V' in filled.files:
            src = filled
        V = src[f'{sid}__V'].astype(np.float64)
        F = src[f'{sid}__F'].astype(np.int64)
        FL = src[f'{sid}__FL']
        m = trimesh.Trimesh(V, F, process=True, validate=False)
        V = np.asarray(m.vertices)
        F = np.asarray(m.faces)
        if len(FL) != len(F):
            FL = np.zeros(len(F), np.uint8)
        watertight = cat != 'skin'
        V2, F2, attrs2 = crop_roi(V, F, {}, watertight)
        if V2 is None:
            print('   cropped away', sid)
            continue
        max_t = 12000 if cat == 'bone' else 9000 if cat == 'skin' else 8500
        V2, F2, _ = simplify_cap(V2, F2, {}, max_t)
        if len(F2) == 0:
            continue
        n = len(V2)
        attrs = {}
        _, nn_fl = cKDTree(V).query(V2)
        if cat == 'muscle':
            t = np.zeros(len(V))
            c = np.zeros(len(V))
            np.add.at(t, F[FL == 1].ravel(), 1.0)
            np.add.at(c, F.ravel(), 1.0)
            tend_orig = np.clip(smooth_scalar(len(V), F, t / np.maximum(c, 1), iters=6), 0, 1)
            attrs['tendon'] = tend_orig[nn_fl]
        try:
            if cat == 'muscle':
                prefs = ATTACH_PREFIX.get(sid, [])
                att = {k: v for k, v in att_all.items() if any(k.startswith(p) for p in prefs)}
                fib, u = fibre_field(sid, V2, F2, np.zeros(len(F2), np.uint8), att)
                attrs['fiber'] = fib
                attrs['fiberu'] = u
            elif cat in ('nerve', 'artery', 'vein', 'ligament'):
                fib, u = tube_fibre(V2, F2)
                attrs['fiber'] = fib
                attrs['fiberu'] = u
        except Exception as e:
            print('   fibre failed', sid, e)

        if cat == 'bone':
            L = cotan_laplacian(V2, F2)
            vn = vertex_normals(V2, F2)
            hn = -(L @ V2)
            H_curv = np.einsum('ij,ij->i', hn, vn)
            H_curv = smooth_scalar(n, F2, H_curv, iters=4)
            sc = np.quantile(np.abs(H_curv), 0.95) + 1e-12
            attrs['ao'] = np.clip(1.0 - 0.55 * np.clip(-H_curv / sc, 0, 1), 0, 1) ** 1.2
            cart = np.zeros(len(V))
            cnt = np.zeros(len(V))
            np.add.at(cart, F[FL == 2].ravel(), 1.0)
            np.add.at(cnt, F.ravel(), 1.0)
            attrs['aux'] = np.clip(smooth_scalar(len(V), F, cart / np.maximum(cnt, 1), iters=3), 0, 1)[nn_fl]

        if cat not in ('skin', 'fascia'):
            mc = trimesh.Trimesh(V2, F2, process=False)
            if mc.is_watertight and mc.volume < 0:
                F2 = F2[:, ::-1].copy()

        Vt = to_three(V2)
        attrs2 = dict(attrs)
        if 'fiber' in attrs2:
            fb = attrs2['fiber']
            attrs2['fiber'] = np.stack([fb[:, 0], fb[:, 2], -fb[:, 1]], 1)
        attrs2['normal'] = vertex_normals(Vt, F2)
        collected.append((s, sid, cat, Vt, F2, attrs2))
        print(f'  {sid:22s} {cat:10s} tris={len(F2):6d}')

    bake_ao(collected)
    by_id = {}
    for s, sid, cat, Vt, F2, attrs2 in collected:
        lo, hi = Vt.min(0), Vt.max(0)
        glb.add_mesh(sid, Vt, F2, attrs2, {'id': sid, 'name': s['name'], 'category': cat})
        total += len(F2)
        entry = {
            'id': sid, 'name': s['name'], 'category': cat, 'tris': int(len(F2)),
            'center': ((lo + hi) / 2).round(5).tolist(), 'min': lo.round(5).tolist(), 'max': hi.round(5).tolist(),
            'note': s.get('note', ''),
        }
        manifest.append(entry)
        by_id[sid] = (Vt, entry)

    path = os.path.join(CACHE, 'neck_bp_v1_raw.glb')
    glb.write(path)

    pins = {k: to_three(np.array([v]))[0].round(5).tolist() for k, v in meta['pins'].items()}
    # Derived clinical landmarks directly from extracted meshes in pod-local Three.js coords
    def cent(sid, fn=None):
        if sid not in by_id:
            return [0.0, 0.0, 0.0]
        V = by_id[sid][0]
        if fn is not None:
            V = V[fn(V)]
        return V.mean(0).round(5).tolist()

    if 'manubrium' in by_id:
        vm = by_id['manubrium'][0]
        top_m = vm[vm[:, 1] >= vm[:, 1].max() - 0.008]
        pins['Sternal notch'] = [0.0, round(float(top_m[:, 1].mean()), 5), round(float(top_m[:, 2].max()), 5)]
    if 'cricoid_cart' in by_id:
        pins['Cricoid (C6)'] = cent('cricoid_cart')
    if 'thyroid_cart' in by_id:
        pins['Thyroid cartilage (C4)'] = cent('thyroid_cart')
    if 'bp_c6' in by_id:
        pins['Interscalene groove (C6)'] = cent('bp_c6')
    if 'bp_sup_trunk' in by_id:
        pins['Superior trunk'] = cent('bp_sup_trunk')
    if 'subclavian_a' in by_id:
        va = by_id['subclavian_a'][0]
        # Lateral end over 1st rib (corner pocket region)
        sub_l = va[va[:, 0] < np.quantile(va[:, 0], 0.35)]
        pins['Supraclavicular pocket'] = sub_l.mean(0).round(5).tolist()
    if 'axillary_a' in by_id and 'bp_lat_cord' in by_id:
        vc = by_id['bp_lat_cord'][0]
        vc_top = vc[vc[:, 1] >= np.quantile(vc[:, 1], 0.55)]
        pins['Costoclavicular space'] = vc_top.mean(0).round(5).tolist()
        va2 = by_id['axillary_a'][0]
        va2_low = va2[va2[:, 1] <= np.quantile(va2[:, 1], 0.28)]
        pins['Axillary crease'] = va2_low.mean(0).round(5).tolist()
    if 'suprascap_n' in by_id and 'supraspinatus' in by_id:
        vs = by_id['suprascap_n'][0]
        vs_sup = vs[vs[:, 2] < np.quantile(vs[:, 2], 0.40)]  # posterior (-z in Three) over supraspinous fossa
        pins['Supraspinous fossa'] = vs_sup.mean(0).round(5).tolist()

    with open(os.path.join(OUT_DIR, 'neck_bp_v1_manifest.json'), 'w') as fp:
        json.dump({'origin_blender': ORIGIN, 'structures': manifest, 'landmarks': pins}, fp, indent=1)
    print(f'TOTAL tris {total:,} ({len(manifest)} structures) -> {path} {os.path.getsize(path) / 1e6:.2f} MB')


if __name__ == '__main__':
    main()
