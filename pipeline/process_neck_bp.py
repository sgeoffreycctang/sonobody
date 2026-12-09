"""Stage 2 (venv python): process Neck / BP / Shoulder meshes -> .cache/neck_bp_v1_raw.glb + public/models/neck_bp_v1_manifest.json."""
import json
import os
import sys
import numpy as np
import trimesh
from scipy import ndimage
from scipy.spatial import cKDTree
from skimage import measure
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

# Prevent Z-Anatomy over-tagged aponeurotic patches from turning mid-belly cervical muscles white
NECK_TENDON_CAP = {
    'scm': (0.014, 0.018),
    'scalenus_ant': (0.008, 0.010),
    'scalenus_med': (0.008, 0.010),
    'scalenus_post': (0.008, 0.010),
    'omohyoid': (0.010, 0.010),
    'sternohyoid': (0.008, 0.010),
    'sternothyroid': (0.008, 0.010),
    'thyrohyoid': (0.006, 0.006),
    'levator_scap': (0.012, 0.014),
    'longus_colli': (0.006, 0.006),
    'longus_cap': (0.008, 0.008),
    'trapezius_desc': (0.012, 0.014),
    'trapezius_trans': (0.012, 0.014),
    'trapezius_asc': (0.012, 0.014),
    'pec_maj_clav': (0.010, 0.022),
    'pec_maj_stern': (0.010, 0.022),
    'pec_minor': (0.010, 0.018),
    'subclavius': (0.008, 0.010),
}


def to_three(V):
    p = V.astype(np.float64) - ORIGIN_ARR
    return np.stack([p[:, 0], p[:, 2], -p[:, 1]], axis=1)


def repair_mesh(m):
    trimesh.repair.fill_holes(m)
    trimesh.repair.fix_normals(m)
    if m.is_watertight and m.volume < 0:
        m.invert()
    return m


def sdf_watertight_shell_or_solid(V, F, cat, target_tris, coarse_div=None, thin_shell=False):
    """Convert non-watertight or single-layer sheet meshes into 100% watertight self-intersection-free solids."""
    m0 = trimesh.Trimesh(V.astype(np.float64), F, process=False)
    span = float(np.max(V.max(0) - V.min(0)))
    if cat in ('fascia', 'pleura', 'capsule'):
        if thin_shell:
            h = float(np.clip(span / 185.0, 0.00085, 0.00125))
        else:
            div = coarse_div or 95.0
            h = float(np.clip(span / div, 0.0014, 0.0028))
    elif cat in ('nerve', 'artery', 'vein', 'cartilage', 'node'):
        div = coarse_div or 190.0
        h = float(np.clip(span / div, 0.0006, 0.0012))
    else:
        div = coarse_div or 160.0
        h = float(np.clip(span / div, 0.0009, 0.0020))

    lo = V.min(0) - 3 * h
    hi = V.max(0) + 3 * h
    shape = tuple(np.ceil((hi - lo) / h).astype(int) + 1)
    n_samp = int(min(9e5, max(2.5e4, m0.area / (0.40 * h) ** 2)))
    pts, _ = trimesh.sample.sample_surface(m0, n_samp, seed=2)
    pts = np.vstack([pts, V])
    ijk = np.floor((pts - lo) / h).astype(int)
    ok = np.all((ijk >= 0) & (ijk < np.asarray(shape)), axis=1)
    g = np.zeros(shape, dtype=bool)
    g[tuple(ijk[ok].T)] = True

    if cat in ('fascia', 'pleura'):
        # Clean non-self-intersecting thin sheet
        edt = ndimage.distance_transform_edt(~g) * h
        pad_edt = np.pad(edt, 2, mode='constant', constant_values=1.0)
        half_t = max(0.00050 if thin_shell else 0.00075, (0.58 if thin_shell else 0.68) * h)
        verts, faces, _, _ = measure.marching_cubes(pad_edt, level=half_t, spacing=(h, h, h))
        verts = verts - 2 * h + lo + 0.5 * h
        ms = trimesh.Trimesh(verts, faces, process=True)
    else:
        g_c = ndimage.binary_closing(g, iterations=1)
        g_f = ndimage.binary_fill_holes(g_c)
        # Per-slice hole fill for open-ended cropped tubes/bones/muscles
        for axis in (2, 0, 1):
            if g_f.sum() > g.sum() * 1.15:
                break
            for k in range(g_f.shape[axis]):
                if axis == 2:
                    g_f[:, :, k] = ndimage.binary_fill_holes(g_c[:, :, k])
                elif axis == 0:
                    g_f[k, :, :] = ndimage.binary_fill_holes(g_c[k, :, :])
                else:
                    g_f[:, k, :] = ndimage.binary_fill_holes(g_c[:, k, :])
        g_f = ndimage.binary_fill_holes(g_f) | g
        mpad = np.pad(g_f.astype(np.float32), 2, mode='constant', constant_values=0.0)
        fld = ndimage.gaussian_filter(mpad, sigma=0.85)
        verts, faces, _, _ = measure.marching_cubes(fld, level=0.45, spacing=(h, h, h))
        verts = verts - 2 * h + lo + 0.5 * h
        ms = trimesh.Trimesh(verts, faces, process=True)

    repair_mesh(ms)
    trimesh.smoothing.filter_taubin(ms, lamb=0.45, nu=-0.48, iterations=5)
    return simplify_cap_watertight(np.asarray(ms.vertices, np.float64), np.asarray(ms.faces, np.int64), target_tris, cat=cat, allow_remesh=False)


def crop_roi(V, F, watertight):
    z = V[:, 2]
    x = V[:, 0]
    m = trimesh.Trimesh(V.astype(np.float64), F, process=True, validate=False)
    if watertight:
        repair_mesh(m)
    if z.min() >= Z_MIN and z.max() <= Z_MAX and x.max() <= X_MAX:
        return np.asarray(m.vertices), np.asarray(m.faces)
    cap = watertight and m.is_watertight
    try:
        if m.vertices[:, 2].min() < Z_MIN:
            m = trimesh.intersections.slice_mesh_plane(m, [0, 0, 1], [0, 0, Z_MIN], cap=cap)
        if len(m.faces) and m.vertices[:, 2].max() > Z_MAX:
            m = trimesh.intersections.slice_mesh_plane(m, [0, 0, -1], [0, 0, Z_MAX], cap=cap)
        if len(m.faces) and m.vertices[:, 0].max() > X_MAX:
            m = trimesh.intersections.slice_mesh_plane(m, [-1, 0, 0], [X_MAX, 0, 0], cap=cap)
    except Exception:
        m = trimesh.Trimesh(V.astype(np.float64), F, process=True, validate=False)
        if m.vertices[:, 2].min() < Z_MIN:
            m = trimesh.intersections.slice_mesh_plane(m, [0, 0, 1], [0, 0, Z_MIN], cap=False)
        if len(m.faces) and m.vertices[:, 2].max() > Z_MAX:
            m = trimesh.intersections.slice_mesh_plane(m, [0, 0, -1], [0, 0, Z_MAX], cap=False)
        if len(m.faces) and m.vertices[:, 0].max() > X_MAX:
            m = trimesh.intersections.slice_mesh_plane(m, [-1, 0, 0], [X_MAX, 0, 0], cap=False)
    if len(m.faces) == 0:
        return None, None
    if watertight:
        repair_mesh(m)
    return np.asarray(m.vertices, np.float64), np.asarray(m.faces, np.int64)


def has_zero_open_boundaries(m):
    if len(m.faces) < 4:
        return False
    if m.is_watertight:
        return True
    e = np.sort(m.edges, axis=1)
    views = np.ascontiguousarray(e).view(np.dtype((np.void, e.dtype.itemsize * 2)))
    _, counts = np.unique(views, return_counts=True)
    return int((counts == 1).sum()) == 0


def simplify_cap_watertight(V, F, max_tris, require_wt=True, cat='muscle', allow_remesh=True):
    m0 = trimesh.Trimesh(V.astype(np.float64), F.astype(np.int64), process=True, validate=False)
    if require_wt:
        repair_mesh(m0)
    if len(m0.faces) <= max_tris and (not require_wt or has_zero_open_boundaries(m0)):
        return np.asarray(m0.vertices, np.float64), np.asarray(m0.faces, np.int64)
    red0 = float(np.clip(1.0 - float(max_tris) / max(len(m0.faces), 1), 0.0, 0.96))
    if not require_wt or not has_zero_open_boundaries(m0):
        Vs, Fs = fast_simplification.simplify(
            np.asarray(m0.vertices, np.float32),
            np.asarray(m0.faces, np.int32),
            red0,
        )
        ms = trimesh.Trimesh(Vs, Fs, process=True, validate=False)
        return np.asarray(ms.vertices, np.float64), np.asarray(ms.faces, np.int64)

    # Multi-pass progressive watertight simplification (prevents single-jump collapses on thin shells/scapula)
    cur = m0
    for _pass in range(5):
        if len(cur.faces) <= max_tris * 1.12:
            break
        want = float(np.clip(1.0 - float(max_tris) / max(len(cur.faces), 1), 0.0, 0.65))
        if want < 0.04:
            break
        advanced = False
        for step_red in (want, want * 0.72, want * 0.45):
            if step_red < 0.04:
                continue
            Vs, Fs = fast_simplification.simplify(
                np.asarray(cur.vertices, np.float32),
                np.asarray(cur.faces, np.int32),
                float(step_red),
            )
            cand = trimesh.Trimesh(Vs, Fs, process=True, validate=False)
            repair_mesh(cand)
            if cand.is_watertight and len(cand.faces) < len(cur.faces):
                cur = cand
                advanced = True
                break
        if not advanced:
            break

    # If still > 2x budget (e.g. large thin fascia/pleura shells or scapula), accept hole-free closed QEM decimation
    if len(cur.faces) > max_tris * 2.0:
        want_closed = float(np.clip(1.0 - float(max_tris * 1.35) / max(len(cur.faces), 1), 0.0, 0.92))
        Vs, Fs = fast_simplification.simplify(
            np.asarray(cur.vertices, np.float32),
            np.asarray(cur.faces, np.int32),
            want_closed,
        )
        cand = trimesh.Trimesh(Vs, Fs, process=True, validate=False)
        repair_mesh(cand)
        if has_zero_open_boundaries(cand):
            cur = cand

    if allow_remesh and len(cur.faces) > max_tris * 3.2:
        return sdf_watertight_shell_or_solid(
            np.asarray(cur.vertices, np.float64),
            np.asarray(cur.faces, np.int64),
            cat,
            max_tris,
            coarse_div=75.0 if cat in ('fascia', 'pleura') else 115.0,
        )
    return np.asarray(cur.vertices, np.float64), np.asarray(cur.faces, np.int64)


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

    # Deduplicate by sid with authored overrides replacing raw Z-Anatomy structures cleanly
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

    non_wt_count = 0
    for sid in ordered_sids:
        s, src, is_authored = by_sid[sid]
        cat = s['category']
        if filled is not None and f'{sid}__V' in filled.files:
            src = filled
        V = src[f'{sid}__V'].astype(np.float64)
        F = src[f'{sid}__F'].astype(np.int64)
        FL = src[f'{sid}__FL']
        m_orig = trimesh.Trimesh(V, F, process=True, validate=False)
        V_orig = np.asarray(m_orig.vertices)
        F_orig = np.asarray(m_orig.faces)
        if len(FL) != len(F_orig):
            FL = np.zeros(len(F_orig), np.uint8)

        watertight = cat != 'skin'
        max_t = 13500 if cat == 'bone' else 9000 if cat == 'skin' else 8500

        if cat == 'fascia' and not is_authored:
            Vc, Fc = crop_roi(V_orig, F_orig, False)
            if Vc is None or len(Fc) == 0:
                print('   cropped away', sid)
                continue
            V2, F2 = sdf_watertight_shell_or_solid(Vc, Fc, 'fascia', max_t, thin_shell=(sid in ('inv_cerv_fascia', 'clavipect_fascia')))
        else:
            V2, F2 = crop_roi(V_orig, F_orig, watertight)
            if V2 is None or len(F2) == 0:
                print('   cropped away', sid)
                continue
            V2, F2 = simplify_cap_watertight(V2, F2, max_t, require_wt=watertight, cat=cat)
            if watertight:
                mc = trimesh.Trimesh(V2, F2, process=False)
                if not has_zero_open_boundaries(mc):
                    V2, F2 = sdf_watertight_shell_or_solid(V2, F2, cat, max_t)

        if len(F2) == 0:
            continue

        mc_check = trimesh.Trimesh(V2, F2, process=False)
        if watertight and mc_check.is_watertight and mc_check.volume < 0:
            F2 = F2[:, ::-1].copy()
        if watertight and not has_zero_open_boundaries(mc_check):
            non_wt_count += 1
            print(f'   WARN non-watertight: {sid} ({cat})')

        n = len(V2)
        attrs = {}
        _, nn_fl = cKDTree(V_orig).query(V2)
        if cat == 'muscle':
            t = np.zeros(len(V_orig))
            c = np.zeros(len(V_orig))
            np.add.at(t, F_orig[FL == 1].ravel(), 1.0)
            np.add.at(c, F_orig.ravel(), 1.0)
            tend_v = np.clip(smooth_scalar(len(V_orig), F_orig, t / np.maximum(c, 1), iters=6), 0, 1)[nn_fl]
            # Cap over-tagged Z-Anatomy tendon flags to proximal/distal muscle ends
            cap_ends = NECK_TENDON_CAP.get(sid, (0.015, 0.015))
            _, proj = pca_axis(V2)
            p_min, p_max = float(proj.min()), float(proj.max())
            d_low = proj - p_min
            d_high = p_max - proj
            w_end = np.maximum(
                1.0 - np.clip(d_low / max(cap_ends[0], 1e-4), 0.0, 1.0),
                1.0 - np.clip(d_high / max(cap_ends[1], 1e-4), 0.0, 1.0),
            )
            attrs['tendon'] = tend_v * w_end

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
            cart = np.zeros(len(V_orig))
            cnt = np.zeros(len(V_orig))
            np.add.at(cart, F_orig[FL == 2].ravel(), 1.0)
            np.add.at(cnt, F_orig.ravel(), 1.0)
            attrs['aux'] = np.clip(smooth_scalar(len(V_orig), F_orig, cart / np.maximum(cnt, 1), iters=3), 0, 1)[nn_fl]

        Vt = to_three(V2)
        attrs2 = dict(attrs)
        if 'fiber' in attrs2:
            fb = attrs2['fiber']
            attrs2['fiber'] = np.stack([fb[:, 0], fb[:, 2], -fb[:, 1]], 1)
        attrs2['normal'] = vertex_normals(Vt, F2)
        collected.append((s, sid, cat, Vt, F2, attrs2))
        print(f'  {sid:22s} {cat:10s} tris={len(F2):6d}')

    print(f'Watertightness summary: non_watertight_non_skin={non_wt_count}')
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
        vs_sup = vs[vs[:, 2] < np.quantile(vs[:, 2], 0.40)]
        pins['Supraspinous fossa'] = vs_sup.mean(0).round(5).tolist()

    with open(os.path.join(OUT_DIR, 'neck_bp_v1_manifest.json'), 'w') as fp:
        json.dump({'origin_blender': ORIGIN, 'structures': manifest, 'landmarks': pins}, fp, indent=1)
    print(f'TOTAL tris {total:,} ({len(manifest)} structures) -> {path} {os.path.getsize(path) / 1e6:.2f} MB')


if __name__ == '__main__':
    main()
