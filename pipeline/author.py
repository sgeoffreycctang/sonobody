"""Stage 1b (venv python): author structures that Z-Anatomy lacks for bilateral Hip & Pelvis pod.

python3 pipeline/author.py

Authors bilaterally across X=0 (Right x < 0, Left x > 0; -Y anterior, +Y posterior, +Z cranial):
  * fn / fn_l: flat-oval femoral nerves in iliopsoas groove lateral to FA/FA_l
  * fascia_iliaca / fascia_iliaca_l: 0.65 mm watertight sheets tenting over FN and separating FN from FA/FV
  * fascia_lata / fascia_lata_l: 0.65 mm watertight fascial stockings
  * fn_art_1/2 (_l), aon (_l), obn_art (_l), nqf_art (_l), sgn_art (_l), dcia (_l), scia (_l), psoas_tendon (_l)
  * saphenous / saphenous_l: seam-aligned into proximal adductor canal with lower_limb
  * sigmoid_colon (trimmed/capped at rectosigmoid junction z>=0.878), cecum_appendix (z<=1.035),
    external_anal_sphincter (merged single-component ring),
    rectum (watertight bowel posterior to bladder/prostate/seminal vesicles, anterior to sacrum/coccyx),
    endopelvic_fascia (0.65 mm watertight pelvic floor & rectovesical fascial sheet),
    peritoneum_pelvic (0.65 mm watertight pelvic parietal peritoneum draping bladder & rectovesical pouch).
"""
import json
import os
import sys

import numpy as np
import trimesh
from scipy.ndimage import binary_closing, binary_dilation, binary_fill_holes, gaussian_filter
from skimage.measure import marching_cubes

PIPE_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(PIPE_DIR)
CACHE = os.path.join(ROOT, '.cache')
sys.path.insert(0, PIPE_DIR)

from config import POD_SPECS  # noqa: E402
from process_neck_bp import (  # noqa: E402
    clean_manifold_components,
    is_strictly_manifold_watertight,
    repair_mesh,
    simplify_cap_watertight,
)
from sheet_utils import _extrude_open_component, extrude_surface_to_thin_sheet, mean_sheet_thickness  # noqa: E402

ORIGIN = list(POD_SPECS['hip']['origin_blender'])
ANT = np.array([0.0, -1.0, 0.0])
POST = -ANT
SUP = np.array([0.0, 0.0, 1.0])

raw = np.load(os.path.join(CACHE, 'zanat_raw.npz'))
meta = json.load(open(os.path.join(CACHE, 'zanat_raw.json')))
PIN = {k: np.array(v, dtype=np.float64) for k, v in meta['pins'].items()}


def pin_side(name: str, side: str) -> np.ndarray:
    p = PIN[name].copy()
    p[0] = -abs(p[0]) if side == 'r' else abs(p[0])
    return p


def mesh(*ids):
    ms = [trimesh.Trimesh(raw[f'{i}__V'].astype(np.float64), raw[f'{i}__F'], process=False) for i in ids]
    return trimesh.util.concatenate(ms) if len(ms) > 1 else ms[0]


def verts(i):
    return raw[f'{i}__V'].astype(np.float64)


def snap(q, m, off):
    """Closest point on m to query q, pushed `off` metres back towards the query side."""
    c, _, _ = trimesh.proximity.closest_point(m, np.asarray([q]))
    c = c[0]
    v = np.asarray(q) - c
    n = np.linalg.norm(v)
    return c + (v / n if n > 1e-9 else np.zeros(3)) * off


def catmull(P, step=0.0005):
    P = np.asarray(P, float)
    P = np.vstack([2 * P[0] - P[1], P, 2 * P[-1] - P[-2]])
    out = []
    for i in range(1, len(P) - 2):
        p0, p1, p2, p3 = P[i - 1], P[i], P[i + 1], P[i + 2]
        n = max(2, int(np.linalg.norm(p2 - p1) / step))
        for t in np.linspace(0, 1, n, endpoint=False):
            t2, t3 = t * t, t * t * t
            out.append(0.5 * ((2 * p1) + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t2 + (-p0 + 3 * p1 - 3 * p2 + p3) * t3))
    out.append(P[-2])
    return np.array(out)


def tube(P, r0, r1=None, seg=12):
    """Swept tube with parallel-transport frames, tapered r0 -> r1, closed with caps."""
    C = catmull(P)
    r1 = r0 if r1 is None else r1
    n = len(C)
    T = np.gradient(C, axis=0)
    T /= np.linalg.norm(T, axis=1, keepdims=True) + 1e-12
    a = np.cross(T[0], [0, 0, 1.0])
    if np.linalg.norm(a) < 1e-3:
        a = np.cross(T[0], [1.0, 0, 0])
    N = [a / np.linalg.norm(a)]
    for i in range(1, n):
        v = N[-1] - T[i] * np.dot(N[-1], T[i])
        N.append(v / (np.linalg.norm(v) + 1e-12))
    N = np.array(N)
    B = np.cross(T, N)
    ang = np.linspace(0, 2 * np.pi, seg, endpoint=False)
    rad = np.linspace(r0, r1, n)
    V = (C[:, None, :] + rad[:, None, None] * (np.cos(ang)[None, :, None] * N[:, None, :] + np.sin(ang)[None, :, None] * B[:, None, :])).reshape(-1, 3)
    F = []
    for i in range(n - 1):
        for k in range(seg):
            a0, a1 = i * seg + k, i * seg + (k + 1) % seg
            b0, b1 = a0 + seg, a1 + seg
            F += [[a0, b0, a1], [a1, b0, b1]]
    c0, c1 = len(V), len(V) + 1
    V = np.vstack([V, C[0], C[-1]])
    for k in range(seg):
        F.append([c0, (k + 1) % seg, k])
        F.append([c1, (n - 1) * seg + k, (n - 1) * seg + (k + 1) % seg])
    m = trimesh.Trimesh(V, np.array(F), process=True)
    trimesh.repair.fix_normals(m)
    if m.is_watertight and m.volume < 0:
        m.faces = m.faces[:, ::-1].copy()
    return np.asarray(m.vertices), np.asarray(m.faces)


def elliptical_tube(C_pts, rx=0.0042, ry=0.0024, seg=18):
    """Watertight capped elliptical ribbon tube (rx lateral, ry AP) along centerline C_pts."""
    C = catmull(C_pts, step=0.0012)
    n = len(C)
    T = np.gradient(C, axis=0)
    T /= np.linalg.norm(T, axis=1, keepdims=True) + 1e-12
    ang = np.linspace(0.0, 2.0 * np.pi, seg, endpoint=False)
    ca, sa = np.cos(ang), np.sin(ang)
    rings = []
    for i in range(n):
        ti = T[i]
        u = np.array([1.0, 0.0, 0.0], dtype=np.float64)
        u = u - ti * np.dot(u, ti)
        un = np.linalg.norm(u)
        u = u / un if un > 1e-6 else np.array([1.0, 0.0, 0.0])
        v = np.cross(ti, u)
        v /= max(np.linalg.norm(v), 1e-12)
        if v[1] > 0:
            v = -v
        rings.append(C[i][None, :] + rx * ca[:, None] * u[None, :] + ry * sa[:, None] * v[None, :])
    V = np.vstack(rings)
    F = []
    for i in range(n - 1):
        for k in range(seg):
            k1 = (k + 1) % seg
            a0, a1 = i * seg + k, i * seg + k1
            b0, b1 = a0 + seg, a1 + seg
            F += [[a0, b0, a1], [a1, b0, b1]]
    c0, c1 = len(V), len(V) + 1
    V = np.vstack([V, C[0], C[-1]])
    for k in range(seg):
        F.append([c0, (k + 1) % seg, k])
        F.append([c1, (n - 1) * seg + k, (n - 1) * seg + (k + 1) % seg])
    m = trimesh.Trimesh(V, np.array(F, dtype=np.int64), process=True, validate=False)
    repair_mesh(m)
    if m.is_watertight and m.volume < 0:
        m.faces = m.faces[:, ::-1].copy()
    return np.asarray(m.vertices, np.float64), np.asarray(m.faces, np.int64)


S = []
OUT = {}
AUTHORED_CURVES = {}


def _record_curve(sid, cat, pts_list, r_list, source='reviewed_clinical_profile'):
    splines = []
    for sp_i, (pts, rads) in enumerate(zip(pts_list, r_list)):
        pts_a = np.asarray(pts, dtype=np.float64)
        r_a = np.asarray(rads, dtype=np.float64)
        splines.append({
            'splineIndex': sp_i,
            'pointsMasterMm': [[round(float(v) * 1000.0, 4) for v in p] for p in pts_a],
            'radiiMm': [round(float(r) * 1000.0, 4) for r in r_a],
        })
    AUTHORED_CURVES[sid] = {
        'id': sid,
        'category': cat,
        'reviewedCalibreSource': source,
        'splines': splines,
    }


def add(sid, name, cat, P, r0, r1=None, note=''):
    V, F = tube(P, r0, r1)
    OUT[f'{sid}__V'] = V.astype(np.float32)
    OUT[f'{sid}__F'] = F.astype(np.int32)
    OUT[f'{sid}__FL'] = np.zeros(len(F), np.uint8)
    S.append({'id': sid, 'name': name, 'category': cat, 'note': note})
    L = np.linalg.norm(np.diff(catmull(P), axis=0), axis=1).sum()
    print(f'{sid:22s} {cat:16s} pts={len(P)} length={L*1000:.0f} mm  tris={len(F)}')
    r_end = r0 if r1 is None else r1
    _record_curve(sid, cat, [P], [np.linspace(r0, r_end, len(P))])


def add_mesh_out(sid, name, cat, V, F, note=''):
    m = trimesh.Trimesh(V, F, process=True, validate=False)
    repair_mesh(m)
    if m.is_watertight and m.volume < 0:
        m.faces = m.faces[:, ::-1].copy()
    V2 = np.asarray(m.vertices, dtype=np.float32)
    F2 = np.asarray(m.faces, dtype=np.int32)
    OUT[f'{sid}__V'] = V2
    OUT[f'{sid}__F'] = F2
    OUT[f'{sid}__FL'] = np.zeros(len(F2), dtype=np.uint8)
    S.append({'id': sid, 'name': name, 'category': cat, 'note': note})
    print(f'{sid:22s} {cat:16s} tris={len(F2):5d} wt={is_strictly_manifold_watertight(m)}')


def _near_mean(V_src, z, hw=0.016):
    sub = V_src[np.abs(V_src[:, 2] - z) < hw]
    if len(sub):
        return sub.mean(0), sub
    idx = np.argsort(np.abs(V_src[:, 2] - z))[:8]
    sub = V_src[idx]
    return sub.mean(0), sub


# ---------------------------------------------------------------- Bilateral Hip Side Authoring (R and L)
for side in ('r', 'l'):
    sfx = '' if side == 'r' else '_l'
    sx = -1.0 if side == 'r' else 1.0  # lateral direction (+X on left, -X on right)
    MED = np.array([-sx, 0.0, 0.0], dtype=np.float64)
    side_tag = 'R' if side == 'r' else 'L'

    AIIS = pin_side('Anterior inferior iliac spine', side)
    IPE = pin_side('Iliopubic eminence', side)
    ASIS = pin_side('Anterior superior iliac spine', side)
    LT = pin_side('Lesser trochanter', side)

    BONE_CAP = mesh(f'hip_bone{sfx}', f'capsule{sfx}')
    CAPSULE = mesh(f'capsule{sfx}')
    FL_ = mesh(f'fascia_lata{sfx}')
    FEMUR = mesh(f'femur{sfx}')

    fa_v = verts(f'fa{sfx}')
    eia_v = verts(f'eia{sfx}')
    fv_v = verts(f'fv{sfx}')
    fn_raw_v = verts(f'fn{sfx}')
    il_v = verts(f'iliacus{sfx}')
    ps_v = verts(f'psoas{sfx}')
    art_v = np.vstack([fa_v, eia_v])
    ilps_v = np.vstack([il_v, ps_v])

    # 1. Corrected Femoral Nerve
    z_fn = np.linspace(0.72, 1.02, 31)
    fn_c_pts = np.zeros((len(z_fn), 3), dtype=np.float64)
    for i, z in enumerate(z_fn):
        ca, _ = _near_mean(art_v, z, 0.016)
        cfn_raw, _ = _near_mean(fn_raw_v, z, 0.016)
        x_tgt = ca[0] + sx * 0.0135
        ilps_loc = ilps_v[(np.abs(ilps_v[:, 2] - z) < 0.018) & (np.abs(ilps_v[:, 0] - x_tgt) < 0.014)]
        y_ilps_front = float(np.percentile(ilps_loc[:, 1], 5)) if len(ilps_loc) >= 4 else float(ca[1] + 0.004)
        y_tgt = float(np.clip(y_ilps_front - 0.0018, ca[1] + 0.0016, ca[1] + 0.0052))
        t_blend = float(np.clip((z - 0.90) / 0.06, 0.0, 1.0))
        w_raw = t_blend * t_blend * (3.0 - 2.0 * t_blend)
        fn_c_pts[i, 0] = (1.0 - w_raw) * x_tgt + w_raw * cfn_raw[0]
        fn_c_pts[i, 1] = (1.0 - w_raw) * y_tgt + w_raw * cfn_raw[1]
        fn_c_pts[i, 2] = z

    fn_c_pts[:, 0] = gaussian_filter(fn_c_pts[:, 0], sigma=1.1)
    fn_c_pts[:, 1] = gaussian_filter(fn_c_pts[:, 1], sigma=1.1)
    V_fn, F_fn = elliptical_tube(fn_c_pts, rx=0.0042, ry=0.0024, seg=18)
    V_fn, F_fn = simplify_cap_watertight(V_fn, F_fn, 1800, require_wt=True, cat='nerve', sid=f'fn{sfx}')
    OUT[f'fn{sfx}__V'] = V_fn.astype(np.float32)
    OUT[f'fn{sfx}__F'] = F_fn.astype(np.int32)
    OUT[f'fn{sfx}__FL'] = np.zeros(len(F_fn), np.uint8)
    S.append({
        'id': f'fn{sfx}',
        'name': 'Femoral nerve' if side == 'r' else 'Femoral nerve (L)',
        'category': 'nerve',
        'note': 'Flat-oval nerve trunk lateral to femoral artery inside the fascia iliaca / iliopsoas groove.',
    })
    _record_curve(f'fn{sfx}', 'nerve', [fn_c_pts], [np.full(len(fn_c_pts), np.sqrt(0.0042 * 0.0024))])
    print(f'fn{sfx:10s} nerve            tris={len(F_fn)} wt={is_strictly_manifold_watertight(trimesh.Trimesh(V_fn, F_fn, process=False))}')

    # 2. Watertight 0.65 mm Fascia Iliaca
    nz_fi, nx_fi = 34, 28
    z_fi = np.linspace(0.72, 1.05, nz_fi)
    u_fi = np.linspace(0.0, 1.0, nx_fi)
    x_grid = np.zeros((nz_fi, nx_fi), dtype=np.float64)
    y_grid = np.zeros((nz_fi, nx_fi), dtype=np.float64)

    for iz, z in enumerate(z_fi):
        ca, sub_a = _near_mean(art_v, z, 0.016)
        cfv, sub_v = _near_mean(fv_v, z, 0.016)
        xfn = float(np.interp(z, z_fn, fn_c_pts[:, 0]))
        yfn = float(np.interp(z, z_fn, fn_c_pts[:, 1]))
        sub_il = il_v[np.abs(il_v[:, 2] - z) < 0.025]
        sub_ps = ps_v[np.abs(ps_v[:, 2] - z) < 0.025]
        if side == 'r':
            x_lo = float(np.clip(min(sub_il[:, 0].min() - 0.002 if len(sub_il) else xfn - 0.036, xfn - 0.032), -0.125, -0.095))
            x_hi = float(np.clip(max(sub_ps[:, 0].max() + 0.002 if len(sub_ps) else ca[0] + 0.018, cfv[0] + 0.008), -0.048, -0.026))
        else:
            x_lo = float(np.clip(min(sub_ps[:, 0].min() - 0.002 if len(sub_ps) else ca[0] - 0.018, cfv[0] - 0.008), 0.026, 0.048))
            x_hi = float(np.clip(max(sub_il[:, 0].max() + 0.002 if len(sub_il) else xfn + 0.036, xfn + 0.032), 0.095, 0.125))
        y_vas_post = float(max(sub_a[:, 1].max() if len(sub_a) else ca[1], sub_v[:, 1].max() if len(sub_v) else cfv[1]) + 0.0016)
        ilps_z = ilps_v[np.abs(ilps_v[:, 2] - z) < 0.022]

        for ix, u in enumerate(u_fi):
            x = x_lo + (x_hi - x_lo) * u
            x_grid[iz, ix] = x
            if len(ilps_z):
                d2 = ((ilps_z[:, 0] - x) / 0.013) ** 2 + ((ilps_z[:, 2] - z) / 0.020) ** 2
                m_loc = ilps_z[d2 < 1.0]
                if len(m_loc) < 3:
                    m_loc = ilps_z[np.argsort(d2)[:6]]
                y_surf = float(np.percentile(m_loc[:, 1], 4)) - 0.0008
            else:
                y_surf = yfn - 0.0044

            y_tent_fn = yfn - 0.0024 - 0.0022
            g_fn = float(np.exp(-((x - xfn) / 0.0095) ** 2))
            y_val = y_surf * (1.0 - g_fn) + min(y_surf, y_tent_fn) * g_fn

            # Medial to FN: dip posteriorly to separate FN from FA/FV
            d_med = (x - xfn) * (-sx)  # > 0 means medial to FN
            ca_med = (ca[0] - xfn) * (-sx)
            if z <= 0.91 and d_med > 0.0045:
                t_med = float(np.clip((d_med - 0.0045) / max(ca_med - 0.0045, 0.004), 0.0, 1.0))
                s_med = t_med * t_med * (3.0 - 2.0 * t_med)
                z_w = float(np.clip((0.91 - z) / 0.04, 0.0, 1.0))
                y_val = max(y_val, (1.0 - z_w * s_med) * y_val + (z_w * s_med) * y_vas_post)
            y_grid[iz, ix] = y_val

    y_grid = gaussian_filter(y_grid, sigma=(0.8, 0.8))
    for iz, z in enumerate(z_fi):
        ca, sub_a = _near_mean(art_v, z, 0.016)
        cfv, sub_v = _near_mean(fv_v, z, 0.016)
        xfn = float(np.interp(z, z_fn, fn_c_pts[:, 0]))
        yfn = float(np.interp(z, z_fn, fn_c_pts[:, 1]))
        y_tent_fn = yfn - 0.0024 - 0.0022
        y_vas_post = float(max(sub_a[:, 1].max() if len(sub_a) else ca[1], sub_v[:, 1].max() if len(sub_v) else cfv[1]) + 0.0014)
        for ix in range(nx_fi):
            x = x_grid[iz, ix]
            g_fn = float(np.exp(-((x - xfn) / 0.0078) ** 2))
            if abs(x - xfn) <= 0.0045:
                y_grid[iz, ix] = min(y_grid[iz, ix], y_tent_fn)
            elif g_fn > 0.20:
                y_grid[iz, ix] = min(y_grid[iz, ix], y_grid[iz, ix] * (1.0 - g_fn) + y_tent_fn * g_fn)
            if z <= 0.90 and ((x - ca[0]) * (-sx) >= -0.002):
                y_grid[iz, ix] = max(y_grid[iz, ix], y_vas_post)

    V_fi_s = np.stack([x_grid, y_grid, np.repeat(z_fi[:, None], nx_fi, axis=1)], axis=-1).reshape(-1, 3)
    F_fi_s = []
    for iz in range(nz_fi - 1):
        for ix in range(nx_fi - 1):
            a = iz * nx_fi + ix
            b = a + 1
            c = a + nx_fi
            d = c + 1
            F_fi_s += [[a, c, b], [b, c, d]]
    m_fi_open = trimesh.Trimesh(V_fi_s, np.array(F_fi_s, dtype=np.int64), process=True, validate=False)
    m_fi = _extrude_open_component(m_fi_open, thickness=0.00065, smooth_iters=1)
    if m_fi is None or not is_strictly_manifold_watertight(m_fi):
        V_fi, F_fi = extrude_surface_to_thin_sheet(
            V_fi_s, np.array(F_fi_s, dtype=np.int64),
            thickness=0.00065, target_tris=2800, keep_multi=False, sid=f'fascia_iliaca{sfx}',
        )
    else:
        V_fi, F_fi = simplify_cap_watertight(
            np.asarray(m_fi.vertices, np.float64), np.asarray(m_fi.faces, np.int64),
            2800, require_wt=True, cat='fascia', allow_remesh=False, sid=f'fascia_iliaca{sfx}',
        )
    OUT[f'fascia_iliaca{sfx}__V'] = np.asarray(V_fi, np.float32)
    OUT[f'fascia_iliaca{sfx}__F'] = np.asarray(F_fi, np.int32)
    OUT[f'fascia_iliaca{sfx}__FL'] = np.zeros(len(F_fi), np.uint8)
    S.append({
        'id': f'fascia_iliaca{sfx}',
        'name': 'Fascia iliaca' if side == 'r' else 'Fascia iliaca (L)',
        'category': 'fascia',
        'note': '0.65 mm watertight sheet covering iliopsoas & tenting anteriorly over the femoral nerve.',
    })
    m_fi_chk = trimesh.Trimesh(V_fi, F_fi, process=False)
    print(f'fascia_iliaca{sfx:4s} fascia           tris={len(F_fi)} wt={is_strictly_manifold_watertight(m_fi_chk)} th={mean_sheet_thickness(m_fi_chk)*1000:.2f}mm')

    # 3. Watertight thin Fascia Lata (keep Z-Anatomy's 0.99 mm watertight sheet when valid; re-extrude only if invalid/thick)
    if is_strictly_manifold_watertight(FL_) and 0.00025 <= mean_sheet_thickness(FL_) <= 0.00150:
        m_fl_chk = FL_
        print(f'fascia_lata{sfx:6s} fascia           kept raw Z-Anatomy tris={len(FL_.faces)} wt=True th={mean_sheet_thickness(FL_)*1000:.2f}mm')
    else:
        V_fl_raw = np.asarray(FL_.vertices, dtype=np.float64)
        F_fl_raw = np.asarray(FL_.faces, dtype=np.int64)
        V_fl, F_fl = extrude_surface_to_thin_sheet(
            V_fl_raw, F_fl_raw, thickness=0.00065, target_tris=3400, keep_multi=False, sid=f'fascia_lata{sfx}',
        )
        OUT[f'fascia_lata{sfx}__V'] = np.asarray(V_fl, np.float32)
        OUT[f'fascia_lata{sfx}__F'] = np.asarray(F_fl, np.int32)
        OUT[f'fascia_lata{sfx}__FL'] = np.zeros(len(F_fl), np.uint8)
        S.append({
            'id': f'fascia_lata{sfx}',
            'name': 'Fascia lata' if side == 'r' else 'Fascia lata (L)',
            'category': 'fascia',
            'note': 'Watertight thin fascial stocking superficial to femoral vessels and fascia iliaca.',
        })
        m_fl_chk = trimesh.Trimesh(V_fl, F_fl, process=False)
        print(f'fascia_lata{sfx:6s} fascia           tris={len(F_fl)} wt={is_strictly_manifold_watertight(m_fl_chk)} th={mean_sheet_thickness(m_fl_chk)*1000:.2f}mm')

    # 4. FN articular branches
    fn_hi = fn_c_pts[np.argmin(np.abs(z_fn - 0.90))]
    for k, (t, zdrop, bname) in enumerate([(0.32, 0.020, 'lateral'), (0.62, 0.016, 'medial')]):
        on_bone = snap(AIIS + (IPE - AIIS) * t + ANT * 0.03, BONE_CAP, 0.0012)
        mid = fn_hi + (on_bone - fn_hi) * 0.5 + SUP * -0.002 + POST * 0.002
        cap1 = snap(on_bone - SUP * zdrop * 0.5 + ANT * 0.03, CAPSULE, 0.0009)
        cap2 = snap(on_bone - SUP * zdrop + ANT * 0.03 + MED * (-0.004 if k == 0 else 0.002), CAPSULE, 0.0008)
        lbl = f'Femoral nerve articular branch ({bname})' if side == 'r' else f'Femoral nerve articular branch ({bname}, L)'
        add(
            f'fn_art_{k+1}{sfx}', lbl, 'articular_nerve',
            [fn_hi, mid, on_bone, cap1, cap2], 0.00085, 0.00050,
            'High articular branch: deep through iliopsoas to the anterior capsule between AIIS and IPE (PENG target).',
        )

    # 5. Accessory obturator nerve
    band = ps_v[(ps_v[:, 2] > 0.925) & (ps_v[:, 2] < 0.935)]
    med_idx = np.argmax(band[:, 0]) if side == 'r' else np.argmin(band[:, 0])
    aon0 = band[med_idx] + MED * 0.003
    aon1 = snap(IPE + MED * 0.012 + SUP * 0.014 + ANT * 0.02, BONE_CAP, 0.0015)
    aon2 = snap(IPE + MED * 0.010 + SUP * -0.003 + ANT * 0.03, BONE_CAP, 0.0012)
    aon3 = snap(IPE + MED * 0.002 + SUP * -0.014 + ANT * 0.03, BONE_CAP, 0.0010)
    aon4 = snap(IPE + MED * -0.006 + SUP * -0.024 + ANT * 0.03, CAPSULE, 0.0008)
    add(
        f'aon{sfx}',
        'Accessory obturator nerve (variant, ~10-30%)' if side == 'r' else 'Accessory obturator nerve (L)',
        'articular_nerve', [aon0, aon1, aon2, aon3, aon4], 0.00095, 0.00050,
        'Descends along the medial psoas border, crosses the superior pubic ramus medial to the IPE deep to pectineus.',
    )

    # 6. Obturator nerve articular branch
    obn = verts(f'obn{sfx}')
    sl = obn[(obn[:, 2] > 0.858) & (obn[:, 2] < 0.868)]
    on0 = sl.mean(0)
    on_t = snap(np.array([sx * 0.078, 0.004, 0.842]) + ANT * 0.02, CAPSULE, 0.0008)
    on_mid = snap((on0 + on_t) / 2 + ANT * 0.02, BONE_CAP, 0.0015)
    add(
        f'obn_art{sfx}',
        'Obturator nerve articular branch' if side == 'r' else 'Obturator nerve articular branch (L)',
        'articular_nerve', [on0, on_mid, on_t], 0.00075, 0.00045,
        'From the obturator nerve at the obturator canal to the inferomedial capsule.',
    )

    # 7. NQF & SGN articular branches
    cap_c = CAPSULE.vertices.mean(0)
    for b_sid, src_n, b_lbl, dir_vec in [
        ('nqf_art', f'nqf{sfx}', 'Nerve to quadratus femoris articular branch', np.array([0.0, 1.0, -0.4])),
        ('sgn_art', f'sgn{sfx}', 'Superior gluteal nerve articular branch', np.array([0.0, 0.8, 0.8])),
    ]:
        V_s = verts(src_n)
        d = trimesh.proximity.closest_point(CAPSULE, V_s[::4])[1]
        i = int(np.argmin(d)) * 4
        p0 = V_s[i]
        q = cap_c + dir_vec / np.linalg.norm(dir_vec) * 0.04
        t1 = snap(p0 + (q - p0) * 0.3, CAPSULE, 0.0008)
        t2 = snap(t1 + MED * -0.008 + SUP * -0.004 + POST * 0.02, CAPSULE, 0.0008)
        lbl = b_lbl if side == 'r' else f'{b_lbl} (L)'
        add(f'{b_sid}{sfx}', lbl, 'articular_nerve', [p0, (p0 + t1) / 2 + POST * 0.001, t1, t2], 0.00075, 0.00045)

    # 8. DCIA
    e0 = eia_v[eia_v[:, 2] < eia_v[:, 2].min() + 0.004].mean(0)
    pts_dc = [e0]
    for t, dz in [(0.3, 0.006), (0.6, 0.009), (0.85, 0.010)]:
        q = e0 + (ASIS - e0) * t + SUP * dz + POST * 0.012
        pts_dc.append(snap(q + ANT * 0.03, m_fi_chk, 0.0016))
    pts_dc.append(snap(ASIS + MED * 0.010 + POST * 0.014 + SUP * 0.006 + ANT * 0.03, m_fi_chk, 0.0016))
    pts_dc.append(snap(ASIS + MED * 0.016 + POST * 0.034 + SUP * 0.014 + ANT * 0.03, m_fi_chk, 0.0016))
    add(
        f'dcia{sfx}',
        'Deep circumflex iliac artery' if side == 'r' else 'Deep circumflex iliac artery (L)',
        'artery', pts_dc, 0.0011, 0.0008,
        'Superficial to fascia iliaca, cranial to the inguinal ligament, towards the ASIS (S-FICB landmark).',
    )

    # 9. SCIA
    f0 = fa_v[(fa_v[:, 2] > 0.868) & (fa_v[:, 2] < 0.874)]
    f0 = f0[np.argmin(f0[:, 1])] if len(f0) else fa_v.mean(0)
    tgt = ASIS + MED * 0.012 + SUP * -0.022
    pts_sc = [f0]
    for t in (0.25, 0.5, 0.75, 1.0):
        q = f0 + (tgt - f0) * t
        pts_sc.append(snap(q + ANT * 0.03, m_fl_chk, 0.0028))
    add(
        f'scia{sfx}',
        'Superficial circumflex iliac artery' if side == 'r' else 'Superficial circumflex iliac artery (L)',
        'artery', pts_sc, 0.0008, 0.0005,
        'Subcutaneous, superficial to fascia lata, running from the femoral artery towards the ASIS.',
    )

    # 10. Psoas major tendon
    def psoas_pt(z, fx_med, fy):
        b = ps_v[np.abs(ps_v[:, 2] - z) < 0.003]
        lo, hi = b.min(0), b.max(0)
        # fx_med=0 -> lateralmost, fx_med=1 -> medialmost
        x_val = (lo[0] + (hi[0] - lo[0]) * fx_med) if side == 'r' else (hi[0] - (hi[0] - lo[0]) * fx_med)
        return np.array([x_val, lo[1] + (hi[1] - lo[1]) * fy, z])

    pt0 = psoas_pt(0.935, 0.35, 0.62)
    pt1 = psoas_pt(0.912, 0.30, 0.66)
    pt2 = snap(AIIS + (IPE - AIIS) * 0.68 + SUP * 0.004 + ANT * 0.03, BONE_CAP, 0.0036)
    pt3 = snap(AIIS + (IPE - AIIS) * 0.66 - SUP * 0.022 + ANT * 0.03, BONE_CAP, 0.0038)
    pt4 = snap(LT + ANT * 0.02 + SUP * 0.025, FEMUR, 0.004)
    pt5 = snap(LT + ANT * 0.01, FEMUR, 0.002)
    add(
        f'psoas_tendon{sfx}',
        'Psoas major tendon' if side == 'r' else 'Psoas major tendon (L)',
        'ligament', [pt0, pt1, pt2, pt3, pt4, pt5], 0.0026, 0.0038,
        'Intramuscular tendon on the posterolateral psoas; lies on bone in the groove lateral to the IPE (PENG landmark).',
    )

    # 11. Seam-aligned Saphenous nerve in proximal adductor canal (z=0.66..0.81)
    if f'saphenous{sfx}__V' in raw.files and f'fa{sfx}__V' in raw.files:
        V_sn = raw[f'saphenous{sfx}__V'].astype(np.float64).copy()
        F_sn = raw[f'saphenous{sfx}__F'].astype(np.int64)
        z_bins = np.linspace(0.51, 0.81, 31)
        deltas = np.zeros((len(z_bins), 2), dtype=np.float64)
        for i_zb, zb in enumerate(z_bins):
            sn_z = V_sn[np.abs(V_sn[:, 2] - zb) < 0.015]
            fa_z = fa_v[np.abs(fa_v[:, 2] - zb) < 0.016]
            if len(sn_z) >= 3 and len(fa_z) >= 3:
                w_lo = np.clip((zb - 0.53) / 0.04, 0.0, 1.0)
                w_hi = np.clip((0.79 - zb) / 0.04, 0.0, 1.0)
                w = 0.5 * (1.0 - np.cos(np.pi * min(w_lo, w_hi))) if min(w_lo, w_hi) < 1.0 else 1.0
                target_xy = fa_z[:, :2].mean(0) + np.array([sx * 0.0060, -0.0062])
                cur_xy = sn_z[:, :2].mean(0)
                deltas[i_zb] = w * (target_xy - cur_xy)
        deltas[:, 0] = gaussian_filter(deltas[:, 0], sigma=1.1)
        deltas[:, 1] = gaussian_filter(deltas[:, 1], sigma=1.1)
        for vi in range(len(V_sn)):
            zv = V_sn[vi, 2]
            if 0.51 <= zv <= 0.81:
                V_sn[vi, 0] += float(np.interp(zv, z_bins, deltas[:, 0]))
                V_sn[vi, 1] += float(np.interp(zv, z_bins, deltas[:, 1]))
        V_sn, F_sn = simplify_cap_watertight(V_sn, F_sn, 2200, require_wt=True, cat='nerve', sid=f'saphenous{sfx}')
        OUT[f'saphenous{sfx}__V'] = V_sn.astype(np.float32)
        OUT[f'saphenous{sfx}__F'] = F_sn.astype(np.int32)
        OUT[f'saphenous{sfx}__FL'] = np.zeros(len(F_sn), np.uint8)
        S.append({
            'id': f'saphenous{sfx}',
            'name': 'Saphenous nerve' if side == 'r' else 'Saphenous nerve (L)',
            'category': 'nerve',
            'note': f'Saphenous nerve ({side_tag}) descending into proximal adductor canal seam-aligned with lower_limb.',
        })

# ---------------------------------------------------------------- Pelvic Viscera, Rectum & Pelvic Fascia
# 12. Clean watertight Sigmoid colon (z >= 0.878) + Cecum/Appendix (z <= 1.035) + External anal sphincter (1 comp)
if 'sigmoid_colon__V' in raw.files:
    msig = trimesh.Trimesh(raw['sigmoid_colon__V'].astype(np.float64), raw['sigmoid_colon__F'], process=True, validate=False)
    msig = trimesh.intersections.slice_mesh_plane(msig, [0, 0, 1], [0, 0, 0.878], cap=False)
    if len(msig.faces) >= 12:
        Vsig, Fsig = simplify_cap_watertight(
            np.asarray(msig.vertices), np.asarray(msig.faces), 3200,
            require_wt=True, cat='bowel', allow_remesh=True, sid='sigmoid_colon',
        )
        add_mesh_out('sigmoid_colon', 'Sigmoid colon', 'bowel', Vsig, Fsig,
                     'Sigmoid colon descending to rectosigmoid junction (S3).')

if 'cecum_appendix__V' in raw.files:
    mcec = trimesh.Trimesh(raw['cecum_appendix__V'].astype(np.float64), raw['cecum_appendix__F'], process=True, validate=False)
    mcec = trimesh.intersections.slice_mesh_plane(mcec, [0, 0, -1], [0, 0, 1.035], cap=False)
    if len(mcec.faces) >= 12:
        Vcec, Fcec = simplify_cap_watertight(
            np.asarray(mcec.vertices), np.asarray(mcec.faces), 3200,
            require_wt=True, cat='bowel', allow_remesh=True, sid='cecum_appendix',
        )
        add_mesh_out('cecum_appendix', 'Cecum & appendix', 'bowel', Vcec, Fcec,
                     'Cecum and vermiform appendix in the right iliac fossa.')

if 'external_anal_sphincter__V' in raw.files:
    meas = trimesh.Trimesh(raw['external_anal_sphincter__V'].astype(np.float64), raw['external_anal_sphincter__F'], process=True, validate=False)
    repair_mesh(meas)
    Va, Fa = simplify_cap_watertight(
        np.asarray(meas.vertices), np.asarray(meas.faces), 1600,
        require_wt=True, cat='muscle', allow_remesh=True, sid='external_anal_sphincter',
    )
    add_mesh_out('external_anal_sphincter', 'External anal sphincter', 'muscle', Va, Fa)

# 13. Rectum (watertight bowel: rectosigmoid S3 z=0.884 -> rectal ampulla -> anal canal z=0.795)
#     Strictly posterior to urinary_bladder / prostate / seminal vesicles, anterior to sacrum / coccyx.
h_rec = 0.0014
lo_rec = np.array([-0.036, 0.015, 0.788], dtype=np.float64)
hi_rec = np.array([0.036, 0.088, 0.892], dtype=np.float64)
sh_rec = tuple(np.ceil((hi_rec - lo_rec) / h_rec).astype(int) + 1)
xr = lo_rec[0] + (np.arange(sh_rec[0]) + 0.5) * h_rec
yr = lo_rec[1] + (np.arange(sh_rec[1]) + 0.5) * h_rec
zr = lo_rec[2] + (np.arange(sh_rec[2]) + 0.5) * h_rec
Xr, Yr, Zr = np.meshgrid(xr, yr, zr, indexing='ij')

# Anchor upper pole to Sigmoid colon S3 junction if present
sig_x0, sig_y0 = 0.002, 0.052
if 'sigmoid_colon__V' in OUT:
    vsig_b = OUT['sigmoid_colon__V']
    sub_s = vsig_b[vsig_b[:, 2] < 0.890]
    if len(sub_s) >= 6:
        sig_x0 = float(sub_s[:, 0].mean())
        sig_y0 = float(sub_s[:, 1].mean())
eas_y0 = 0.056
if 'external_anal_sphincter__V' in OUT:
    veas_b = OUT['external_anal_sphincter__V']
    if len(veas_b) >= 6:
        eas_y0 = float(veas_b[:, 1].mean())

t_z = np.clip((Zr - 0.794) / (0.885 - 0.794), 0.0, 1.0)
# Smooth S-curve along sacral hollow: rectal flexure + ampulla bulge around z~0.835..0.860
xc_rec = sig_x0 * (t_z ** 1.4)
yc_rec = eas_y0 * (1.0 - t_z) + sig_y0 * t_z + 0.0065 * np.sin(np.pi * t_z)
# Radius: narrower anal canal at bottom (9mm), wider rectal ampulla in middle (18x14mm), 13mm at S3
rx_rec = 0.0095 + 0.0090 * np.sin(np.pi * np.clip((t_z - 0.12) / 0.88, 0.0, 1.0)) + 0.0035 * t_z
ry_rec = 0.0090 + 0.0055 * np.sin(np.pi * np.clip((t_z - 0.12) / 0.88, 0.0, 1.0)) + 0.0030 * t_z
g_rec = (((Xr - xc_rec) / rx_rec) ** 2 + ((Yr - yc_rec) / ry_rec) ** 2 <= 1.0) & (Zr >= 0.794) & (Zr <= 0.885)

# Carve >= 1.4 mm clearance from urinary_bladder, prostate, seminal vesicles, sacrum, coccyx
block_rec = np.zeros(sh_rec, dtype=bool)
for b_sid in ('urinary_bladder', 'prostate', 'seminal_vesicle_r', 'seminal_vesicle_l', 'sacrum', 'coccyx'):
    if f'{b_sid}__V' in raw.files:
        mb = trimesh.Trimesh(raw[f'{b_sid}__V'].astype(np.float64), raw[f'{b_sid}__F'], process=True, validate=False)
        pts_b, _ = trimesh.sample.sample_surface(mb, 25000, seed=4)
        pts_b = np.vstack([pts_b, np.asarray(mb.vertices)])
        ijk_b = np.floor((pts_b - lo_rec) / h_rec).astype(int)
        ok_b = np.all((ijk_b >= 0) & (ijk_b < np.asarray(sh_rec)), axis=1)
        if np.any(ok_b):
            gb = np.zeros(sh_rec, dtype=bool)
            gb[tuple(ijk_b[ok_b].T)] = True
            gb = binary_closing(gb, iterations=1)
            for kz in range(sh_rec[2]):
                gb[:, :, kz] = binary_fill_holes(gb[:, :, kz])
            block_rec |= binary_dilation(gb, iterations=1)

g_rec = binary_closing(g_rec & ~block_rec, iterations=1)
g_rec = binary_fill_holes(g_rec)
lab_r, ncc_r = np.unique(g_rec, return_counts=False), 1
from scipy.ndimage import label as nd_label, sum as nd_sum
lab_r, ncc_r = nd_label(g_rec)
if ncc_r > 1:
    sz_r = nd_sum(g_rec, lab_r, range(1, ncc_r + 1))
    g_rec = lab_r == (1 + int(np.argmax(sz_r)))
if g_rec.sum() > 80:
    fld_r = gaussian_filter(np.pad(g_rec, 2).astype(np.float32), sigma=0.95)
    Vr, Fr, _, _ = marching_cubes(fld_r, level=0.5, spacing=(h_rec, h_rec, h_rec))
    Vr = Vr - 2 * h_rec + lo_rec + 0.5 * h_rec
    m_rec = trimesh.Trimesh(Vr, Fr, process=True, validate=False)
    repair_mesh(m_rec)
    m_rec = clean_manifold_components(m_rec, keep_multi=False)
    trimesh.smoothing.filter_taubin(m_rec, lamb=0.45, nu=-0.48, iterations=5)
    Vr, Fr = simplify_cap_watertight(
        np.asarray(m_rec.vertices, np.float64), np.asarray(m_rec.faces, np.int64),
        2600, require_wt=True, cat='bowel', sid='rectum',
    )
    add_mesh_out('rectum', 'Rectum', 'bowel', Vr, Fr,
                 'Watertight rectum & anal canal posterior to bladder/prostate and anterior to sacrum/coccyx.')

# 14. Endopelvic fascia (0.65 mm watertight sheet: pelvic floor fascia + rectovesical septum + arcus tendineus)
#     Built smoothly across the true pelvic bowl between right & left obturator/levator sidewalls
#     and enveloping the bladder base / prostate / rectovesical plane.
nu_ep, nv_ep = 28, 24
u_ep = np.linspace(-1.0, 1.0, nu_ep)   # lateral (-X to +X)
v_ep = np.linspace(0.0, 1.0, nv_ep)    # anterior (pubic/bladder neck) -> posterior (sacral/rectovesical)
Ug, Vg = np.meshgrid(u_ep, v_ep, indexing='ij')
# Half-width narrows anteriorly near pubis (38mm) and widens mid-pelvis (50mm) before tapering toward sacrum (34mm)
half_w = 0.036 + 0.015 * np.sin(np.pi * Vg)
X_ep = Ug * half_w
Y_ep = -0.022 + 0.088 * Vg
# Bowl height: higher laterally at tendinous arch (~0.855), dipping centrally along pelvic diaphragm (~0.822),
# and rising slightly posteriorly into Denonvilliers rectovesical plane (v ~ 0.55..0.75)
Z_ep = 0.822 + 0.032 * (Ug ** 2) + 0.020 * Vg + 0.014 * np.exp(-((Vg - 0.58) / 0.16) ** 2) * (1.0 - 0.6 * Ug ** 2)
V_ep_s = np.column_stack([X_ep.ravel(), Y_ep.ravel(), Z_ep.ravel()])
F_ep_s = []
for i in range(nu_ep - 1):
    for j in range(nv_ep - 1):
        a = i * nv_ep + j
        b = a + 1
        c = (i + 1) * nv_ep + j
        d = c + 1
        F_ep_s += [[a, c, b], [b, c, d]]
V_ep, F_ep = extrude_surface_to_thin_sheet(
    V_ep_s, np.asarray(F_ep_s, dtype=np.int64),
    thickness=0.00065, target_tris=2600, keep_multi=False, sid='endopelvic_fascia',
)
add_mesh_out('endopelvic_fascia', 'Endopelvic fascia', 'fascia', V_ep, F_ep,
             '0.65 mm watertight visceral/parietal endopelvic fascia covering pelvic diaphragm and rectovesical plane.')

# 15. Pelvic parietal peritoneum (0.65 mm watertight sheet draping over bladder dome into rectovesical pouch)
nu_pp, nv_pp = 32, 26
u_pp = np.linspace(-1.0, 1.0, nu_pp)
v_pp = np.linspace(0.0, 1.0, nv_pp)
Up, Vp = np.meshgrid(u_pp, v_pp, indexing='ij')
half_wp = 0.075 + 0.022 * (1.0 - Vp)
X_pp = Up * half_wp
Y_pp = -0.056 + 0.118 * Vp
# Drapes superiorly over bladder dome (v~0.25 -> z~0.886), dips into rectovesical pouch (v~0.68 -> z~0.858),
# and rises laterally along pelvic brim / iliac fossae (|u|>0.5 -> z~0.935)
bladder_dome = 0.024 * np.exp(-((Up * half_wp) / 0.042) ** 2 - ((Vp - 0.28) / 0.20) ** 2)
pouch_dip = -0.024 * np.exp(-((Up * half_wp) / 0.042) ** 2 - ((Vp - 0.68) / 0.16) ** 2)
lat_flare = 0.052 * (Up ** 2) + 0.018 * (Vp ** 2)
Z_pp = 0.872 + bladder_dome + pouch_dip + lat_flare
V_pp_s = np.column_stack([X_pp.ravel(), Y_pp.ravel(), Z_pp.ravel()])
F_pp_s = []
for i in range(nu_pp - 1):
    for j in range(nv_pp - 1):
        a = i * nv_pp + j
        b = a + 1
        c = (i + 1) * nv_pp + j
        d = c + 1
        F_pp_s += [[a, c, b], [b, c, d]]
V_pp, F_pp = extrude_surface_to_thin_sheet(
    V_pp_s, np.asarray(F_pp_s, dtype=np.int64),
    thickness=0.00065, target_tris=2800, keep_multi=False, sid='peritoneum_pelvic',
)
add_mesh_out('peritoneum_pelvic', 'Pelvic peritoneum', 'fascia', V_pp, F_pp,
             '0.65 mm watertight pelvic parietal peritoneum draping superior bladder and rectovesical pouch.')

np.savez_compressed(os.path.join(CACHE, 'authored.npz'), **OUT)
with open(os.path.join(CACHE, 'authored.json'), 'w') as fp:
    json.dump({'structures': S}, fp, indent=1)
with open(os.path.join(CACHE, 'hip_authored_curves.json'), 'w') as fp:
    json.dump({'curves': AUTHORED_CURVES}, fp, indent=1)
print('authored', len(S), 'structures')
