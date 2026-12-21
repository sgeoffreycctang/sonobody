"""Parameterized Stage 2 (venv python): process regional pod -> .cache/<pod>_v1_raw.glb + public/models/<pod>_v1_manifest.json."""
import argparse
import importlib
import json
import os
import re
import sys
import numpy as np
import trimesh
from scipy.spatial import cKDTree

PIPE_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(PIPE_DIR)
CACHE = os.path.join(ROOT, '.cache')
OUT_DIR = os.path.join(ROOT, 'public', 'models')
os.makedirs(OUT_DIR, exist_ok=True)
sys.path.insert(0, PIPE_DIR)

POD = ''
cat_mod = None
Z_MIN = 0.0
Z_MAX = 2.0
X_MIN = None
X_MAX = None
Y_MIN = None
Y_MAX = None
ORIGIN_ARR = np.zeros(3, dtype=np.float64)
ATTACH_PREFIX = {}
TENDON_CAP = {}
MAX_TRIS_OVERRIDE = {}
LANDMARK_RULES = None
SKIP_ROI_CROP_SIDS = set()
SUBDIV_LOOP = {}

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
from mesh_repair import quantization_safe_polish_scene  # noqa: E402
from process_neck_bp import (  # noqa: E402
    repair_mesh,
    sdf_watertight_shell_or_solid,
    has_zero_open_boundaries,
    is_strictly_manifold_watertight,
    mesh_topology_stats,
    simplify_cap_watertight,
    keep_multi_for,
)

MAX_TRIS_BY_CAT = {
    'bone': 5500,
    'skin': 7000,
    'muscle': 3000,
    'brain': 4200,
    'heart': 3800,
    'fascia': 2800,
    'pleura': 2800,
    'capsule': 2800,
    'ligament': 2800,
    'viscus': 2800,
    'bowel': 2800,
    'meninges': 2800,
    'fluid_viscus': 2200,
    'fat': 2200,
    'eye': 2000,
}
DEFAULT_MAX_TRIS = 2400


def to_three(V):
    p = V.astype(np.float64) - ORIGIN_ARR
    return np.stack([p[:, 0], p[:, 2], -p[:, 1]], axis=1)


def apply_planes(m, planes, cap):
    for normal, origin in planes:
        if len(m.faces) == 0:
            break
        m = trimesh.intersections.slice_mesh_plane(m, normal, origin, cap=cap)
    return m


def crop_roi(V, F, watertight, bounds_mod=None):
    bm = bounds_mod if bounds_mod is not None else cat_mod
    z_min = float(bm.Z_MIN) if bm is not None else Z_MIN
    z_max = float(bm.Z_MAX) if bm is not None else Z_MAX
    x_min = getattr(bm, 'X_MIN', X_MIN) if bm is not None else X_MIN
    x_max = getattr(bm, 'X_MAX', X_MAX) if bm is not None else X_MAX
    y_min = getattr(bm, 'Y_MIN', Y_MIN) if bm is not None else Y_MIN
    y_max = getattr(bm, 'Y_MAX', Y_MAX) if bm is not None else Y_MAX
    m = trimesh.Trimesh(V.astype(np.float64), F, process=True, validate=False)
    if watertight:
        repair_mesh(m)
    planes = []
    if m.vertices[:, 2].min() < z_min:
        planes.append(([0, 0, 1], [0, 0, z_min]))
    if m.vertices[:, 2].max() > z_max:
        planes.append(([0, 0, -1], [0, 0, z_max]))
    if x_min is not None and m.vertices[:, 0].min() < x_min:
        planes.append(([1, 0, 0], [x_min, 0, 0]))
    if x_max is not None and m.vertices[:, 0].max() > x_max:
        planes.append(([-1, 0, 0], [x_max, 0, 0]))
    if y_min is not None and m.vertices[:, 1].min() < y_min:
        planes.append(([0, 1, 0], [0, y_min, 0]))
    if y_max is not None and m.vertices[:, 1].max() > y_max:
        planes.append(([0, -1, 0], [0, y_max, 0]))
    if not planes:
        return np.asarray(m.vertices, np.float64), np.asarray(m.faces, np.int64)

    cap = watertight and m.is_watertight
    try:
        m2 = apply_planes(m, planes, cap=cap)
    except Exception:
        m = trimesh.Trimesh(V.astype(np.float64), F, process=True, validate=False)
        m2 = apply_planes(m, planes, cap=False)
    if len(m2.faces) == 0:
        return None, None
    if watertight:
        repair_mesh(m2)
    return np.asarray(m2.vertices, np.float64), np.asarray(m2.faces, np.int64)


def main():
    global POD, cat_mod, Z_MIN, Z_MAX, X_MIN, X_MAX, Y_MIN, Y_MAX, ORIGIN_ARR
    global ATTACH_PREFIX, TENDON_CAP, MAX_TRIS_OVERRIDE, LANDMARK_RULES, SKIP_ROI_CROP_SIDS, SUBDIV_LOOP
    ap = argparse.ArgumentParser()
    ap.add_argument('--pod', required=True)
    args = ap.parse_args()
    POD = args.pod
    cat_mod = importlib.import_module(f'catalog_{POD}')
    Z_MIN = float(cat_mod.Z_MIN)
    Z_MAX = float(cat_mod.Z_MAX)
    X_MIN = getattr(cat_mod, 'X_MIN', None)
    X_MAX = getattr(cat_mod, 'X_MAX', None)
    Y_MIN = getattr(cat_mod, 'Y_MIN', None)
    Y_MAX = getattr(cat_mod, 'Y_MAX', None)
    ORIGIN_ARR = np.array(cat_mod.ORIGIN, dtype=np.float64)
    ATTACH_PREFIX = getattr(cat_mod, 'ATTACH_PREFIX', {})
    TENDON_CAP = getattr(cat_mod, 'TENDON_CAP', {})
    MAX_TRIS_OVERRIDE = getattr(cat_mod, 'MAX_TRIS_OVERRIDE', {})
    LANDMARK_RULES = getattr(cat_mod, 'LANDMARK_RULES', None)
    SKIP_ROI_CROP_SIDS = set(getattr(cat_mod, 'SKIP_ROI_CROP_SIDS', ()))
    SUBDIV_LOOP = dict(getattr(cat_mod, 'SUBDIV_LOOP', {}))

    raw = np.load(os.path.join(CACHE, f'{POD}_raw.npz'))
    meta = json.load(open(os.path.join(CACHE, f'{POD}_raw.json')))
    att_all = {k[5:]: raw[k] for k in raw.files if k.startswith('att::')}
    extra = os.path.join(CACHE, f'{POD}_authored.npz')
    authored = json.load(open(extra.replace('.npz', '.json'))) if os.path.exists(extra) else {'structures': []}
    auth_raw = np.load(extra) if os.path.exists(extra) else None
    fill_path = os.path.join(CACHE, f'{POD}_filled.npz')
    fill_raw = np.load(fill_path) if os.path.exists(fill_path) else None

    glb = GLB()
    manifest = []
    collected = []
    total = 0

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
    if fill_raw is not None:
        for sid in ordered_sids:
            if f'{sid}__V' in fill_raw.files:
                s_old, _, _ = by_sid[sid]
                by_sid[sid] = (s_old, fill_raw, True)

    non_wt_count = 0
    for sid in ordered_sids:
        s, src, is_authored = by_sid[sid]
        cat = s['category']
        V = src[f'{sid}__V'].astype(np.float64)
        F = src[f'{sid}__F'].astype(np.int64)
        FL = src[f'{sid}__FL'] if f'{sid}__FL' in src.files else np.zeros(len(F), np.uint8)
        m_orig = trimesh.Trimesh(V, F, process=True, validate=False)
        if cat != 'skin' and m_orig.is_watertight and m_orig.volume < 0:
            m_orig.invert()
        V_orig = np.asarray(m_orig.vertices)
        F_orig = np.asarray(m_orig.faces)
        if len(F_orig) < 4:
            continue
        if len(FL) != len(F_orig):
            FL = np.zeros(len(F_orig), np.uint8)

        sid_base = re.sub(r'_(r|l)$', '', sid)
        watertight = cat != 'skin'
        max_t = int(MAX_TRIS_OVERRIDE.get(sid, MAX_TRIS_OVERRIDE.get(sid_base, MAX_TRIS_BY_CAT.get(cat, DEFAULT_MAX_TRIS))))

        # v5.4.0: smooth low-poly SubD-cage bones (Loop) before decimation so the shipped
        # surface is smooth rather than faceted. Attribute transfer below still uses V_orig/F_orig.
        V_g, F_g = V_orig, F_orig
        n_loop = int(SUBDIV_LOOP.get(sid, 0))
        if n_loop > 0 and cat in ('bone', 'cartilage'):
            try:
                V_s, F_s = trimesh.remesh.subdivide_loop(V_orig, F_orig, iterations=n_loop)
                V_g, F_g = np.asarray(V_s, np.float64), np.asarray(F_s, np.int64)
                print(f'  [{POD}] loop-subdiv x{n_loop} {sid}: {len(F_orig)} -> {len(F_g)} tris')
            except Exception as e:
                try:
                    V_s, F_s = V_orig, F_orig
                    for _ in range(n_loop):
                        V_s, F_s = trimesh.remesh.subdivide(V_s, F_s)
                    m_s = trimesh.Trimesh(V_s, F_s, process=True, validate=False)
                    trimesh.smoothing.filter_taubin(m_s, lamb=0.5, nu=-0.53, iterations=12)
                    V_g, F_g = np.asarray(m_s.vertices, np.float64), np.asarray(m_s.faces, np.int64)
                    print(f'  [{POD}] loop-subdiv failed {sid} ({e!s:.40}); taubin fallback -> {len(F_g)} tris')
                except Exception as e2:
                    print(f'  [{POD}] smoothing failed {sid}: {e2}')
            if V_g is not V_orig:
                drift = max(float(np.abs(V_g.min(0) - V_orig.min(0)).max()), float(np.abs(V_g.max(0) - V_orig.max(0)).max()))
                if drift > 0.002 or not np.isfinite(V_g).all():
                    print(f'  [{POD}] smoothing rejected {sid}: bbox drift {drift * 1000:.1f} mm > 2 mm; using source mesh')
                    V_g, F_g = V_orig, F_orig

        if is_authored or sid in SKIP_ROI_CROP_SIDS:
            Vc, Fc = V_g, F_g
            if watertight:
                mc_pre = trimesh.Trimesh(Vc, Fc, process=True, validate=False)
                repair_mesh(mc_pre)
                Vc, Fc = np.asarray(mc_pre.vertices, np.float64), np.asarray(mc_pre.faces, np.int64)
            V2, F2 = simplify_cap_watertight(Vc, Fc, max_t, require_wt=watertight, cat=cat, allow_remesh=watertight, sid=sid)
        elif cat in ('fascia', 'meninges') or (cat in ('capsule', 'ligament', 'bursa') and not m_orig.is_watertight) or (sid_base == 'oblique_popliteal_lig' and not m_orig.is_watertight):
            Vc, Fc = crop_roi(V_g, F_g, False)
            if Vc is None or len(Fc) < 4:
                print(f'  [{POD}] cropped away {sid}')
                continue
            from sheet_utils import extrude_surface_to_thin_sheet
            thick_s = 0.00120 if sid_base == 'oblique_popliteal_lig' else (0.00090 if cat in ('ligament', 'bursa', 'capsule') else 0.00065)
            V2, F2 = extrude_surface_to_thin_sheet(
                Vc, Fc, thickness=thick_s, target_tris=max_t, keep_multi=keep_multi_for(sid, cat), sid=sid,
            )
        else:
            V2, F2 = crop_roi(V_g, F_g, watertight)
            if V2 is None or len(F2) < 4:
                print(f'  [{POD}] cropped away {sid}')
                continue
            V2, F2 = simplify_cap_watertight(V2, F2, max_t, require_wt=watertight, cat=cat, sid=sid)
            if watertight:
                mc = trimesh.Trimesh(V2, F2, process=False)
                if not is_strictly_manifold_watertight(mc):
                    V2, F2 = sdf_watertight_shell_or_solid(V2, F2, cat, max_t, thin_shell=(cat in ('fascia', 'pleura', 'meninges', 'ligament', 'bursa', 'capsule')), sid=sid)

        if watertight and not is_strictly_manifold_watertight(trimesh.Trimesh(V2, F2, process=False)):
            V2, F2 = sdf_watertight_shell_or_solid(V2, F2, cat, max_t, thin_shell=(cat in ('fascia', 'pleura', 'meninges', 'ligament', 'bursa', 'capsule')), sid=sid)

        if watertight and cat not in ('fascia', 'pleura', 'meninges') and len(F2) > int(max_t * 1.5):
            Vd, Fd = simplify_cap_watertight(V2, F2, max_t, require_wt=True, cat=cat, allow_remesh=False, sid=sid)
            if len(Fd) >= 4 and is_strictly_manifold_watertight(trimesh.Trimesh(Vd, Fd, process=False)):
                V2, F2 = Vd, Fd

        if len(F2) < 4:
            continue

        mc_check = trimesh.Trimesh(V2, F2, process=False)
        if watertight and mc_check.is_watertight:
            if not keep_multi_for(sid, cat) and mc_check.body_count > 1:
                sp_wt = [c for c in mc_check.split(only_watertight=True) if len(c.faces) >= 4]
                if len(sp_wt) > 1:
                    vols = [abs(float(c.volume)) for c in sp_wt]
                    tot_v = sum(vols)
                    best_i = int(np.argmax(vols))
                    if tot_v > 0 and vols[best_i] / tot_v >= 0.98:
                        best_c = sp_wt[best_i]
                        V2 = np.asarray(best_c.vertices, np.float64)
                        F2 = np.asarray(best_c.faces, np.int64)
                        mc_check = trimesh.Trimesh(V2, F2, process=False)
            if not mc_check.is_winding_consistent:
                trimesh.repair.fix_normals(mc_check)
                F2 = np.asarray(mc_check.faces, np.int64)
            if mc_check.volume < 0:
                F2 = F2[:, ::-1].copy()
                mc_check = trimesh.Trimesh(V2, F2, process=False)
        if watertight and not is_strictly_manifold_watertight(mc_check):
            non_wt_count += 1
            op, nm, cc, vol = mesh_topology_stats(mc_check)
            print(f'  [{POD}] WARN non-manifold/non-wt: {sid} ({cat}) open={op} nonman={nm} comps={cc} vol={vol:.2e}')

        n = len(V2)
        attrs = {}
        _, nn_fl = cKDTree(V_orig).query(V2)
        if cat == 'muscle':
            t = np.zeros(len(V_orig))
            c = np.zeros(len(V_orig))
            np.add.at(t, F_orig[FL == 1].ravel(), 1.0)
            np.add.at(c, F_orig.ravel(), 1.0)
            tend_v = np.clip(smooth_scalar(len(V_orig), F_orig, t / np.maximum(c, 1), iters=6), 0, 1)[nn_fl]
            cap_ends = TENDON_CAP.get(sid, TENDON_CAP.get(sid_base, (0.015, 0.015)))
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
                if sid in ATTACH_PREFIX:
                    prefs = ATTACH_PREFIX[sid]
                elif sid.endswith('_l') and sid_base in ATTACH_PREFIX:
                    prefs = [p[:-2] + '.l' if p.endswith('.r') else p.replace('.r.', '.l.') for p in ATTACH_PREFIX[sid_base]]
                else:
                    prefs = ATTACH_PREFIX.get(sid_base, [])
                att = {k: v for k, v in att_all.items() if any(k.startswith(p) for p in prefs)}
                fib, u = fibre_field(sid, V2, F2, np.zeros(len(F2), np.uint8), att)
                bad = ~np.isfinite(fib).all(axis=1) | (np.linalg.norm(fib, axis=1) < 1e-3)
                if np.any(bad):
                    ax, proj_fb = pca_axis(V2)
                    fib[bad] = ax
                    u[~np.isfinite(u)] = 0.5
                attrs['fiber'] = fib
                attrs['fiberu'] = np.nan_to_num(u, nan=0.5)
            elif cat in ('nerve', 'artery', 'vein', 'ligament', 'fascia', 'pleura', 'capsule', 'bowel', 'heart', 'meninges'):
                fib, u = tube_fibre(V2, F2)
                attrs['fiber'] = np.nan_to_num(fib, nan=0.0)
                attrs['fiberu'] = np.nan_to_num(u, nan=0.5)
        except Exception as e:
            print(f'  [{POD}] fibre failed {sid}: {e}')
            if cat == 'muscle':
                ax, proj_fb = pca_axis(V2)
                attrs['fiber'] = np.tile(ax, (n, 1))
                span_fb = max(float(proj_fb.max() - proj_fb.min()), 1e-6)
                attrs['fiberu'] = (proj_fb - proj_fb.min()) / span_fb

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
        print(f'  [{POD}] {sid:22s} {cat:10s} tris={len(F2):6d}')

    print(f'[{POD}] Watertightness summary: non_watertight_non_skin={non_wt_count}')
    quantization_safe_polish_scene(collected, vp=16)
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

    path = os.path.join(CACHE, f'{POD}_v1_raw.glb')
    glb.write(path)

    pins = {k: to_three(np.array([v]))[0].round(5).tolist() for k, v in meta['pins'].items()}
    def cent(sid, fn=None):
        if sid not in by_id:
            return [0.0, 0.0, 0.0]
        Vv = by_id[sid][0]
        if fn is not None:
            Vv = Vv[fn(Vv)]
        return Vv.mean(0).round(5).tolist() if len(Vv) else [0.0, 0.0, 0.0]

    if LANDMARK_RULES is not None:
        pins = LANDMARK_RULES(by_id, pins, cent)

    with open(os.path.join(OUT_DIR, f'{POD}_v1_manifest.json'), 'w') as fp:
        json.dump({'origin_blender': cat_mod.ORIGIN, 'structures': manifest, 'landmarks': pins}, fp, indent=1)
    print(f'[{POD}] TOTAL tris={total:,} ({len(manifest)} structures) -> {path} {os.path.getsize(path) / 1e6:.2f} MB')


if __name__ == '__main__':
    main()
