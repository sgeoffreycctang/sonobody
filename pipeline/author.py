"""Stage 1b (venv python): author structures that Z-Anatomy lacks.

python3 pipeline/author.py

All paths are expressed relative to trusted bony landmarks (AIIS, IPE, ASIS) and to
existing Z-Anatomy meshes, then snapped onto the relevant surfaces (bone, capsule,
fascia) so they follow the real geometry. Coordinates are Blender world space
(right side x < 0, medial = +x, anterior = -y, superior = +z, metres).

Anatomical basis (Short et al. 2018 RAPM; Gerhardt et al. 2012 CORR; Tran et al. 2019 RAPM;
Nielsen et al. 2018; Laumonerie et al. 2021):
  * femoral nerve high articular branches: leave the FN at / just below the inguinal
    ligament, pass deep through iliopsoas and reach the anterior capsule between the
    AIIS and the iliopubic eminence (the PENG target zone), distributing infero-laterally
  * accessory obturator nerve (~10-30 %): descends along the medial border of psoas,
    crosses the superior pubic ramus just medial to the IPE deep to pectineus, and
    supplies the anteromedial capsule
  * obturator nerve articular branch: from the nerve at/near the obturator canal to the
    inferomedial capsule (acetabular notch region)
  * nerve to quadratus femoris and superior gluteal nerve articular branches: posterior
    and posterosuperior capsule
  * deep circumflex iliac artery: from the distal EIA, runs laterally behind the inguinal
    ligament towards the ASIS, superficial to the fascia iliaca, then along the inner lip of
    the iliac crest (landmark for the supra-inguinal fascia iliaca block)
  * superficial circumflex iliac artery: from the FA ~1-2 cm below the inguinal ligament,
    runs laterally in the subcutaneous fat towards the ASIS, superficial to fascia lata
"""
import json, os
import numpy as np
import trimesh

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE = os.path.join(ROOT, '.cache')

raw = np.load(os.path.join(CACHE, 'zanat_raw.npz'))
meta = json.load(open(os.path.join(CACHE, 'zanat_raw.json')))
PIN = {k: np.array(v) for k, v in meta['pins'].items()}
AIIS, IPE, ASIS = PIN['Anterior inferior iliac spine'], PIN['Iliopubic eminence'], PIN['Anterior superior iliac spine']
ANT = np.array([0, -1.0, 0]); POST = -ANT; MED = np.array([1.0, 0, 0]); SUP = np.array([0, 0, 1.0])


def mesh(*ids):
    ms = [trimesh.Trimesh(raw[f'{i}__V'].astype(np.float64), raw[f'{i}__F'], process=False) for i in ids]
    return trimesh.util.concatenate(ms) if len(ms) > 1 else ms[0]


def verts(i):
    return raw[f'{i}__V'].astype(np.float64)


BONE_CAP = mesh('hip_bone', 'capsule')
CAPSULE = mesh('capsule')
FI = mesh('fascia_iliaca')
FL_ = mesh('fascia_lata')


def snap(q, m, off):
    """closest point on m to query q, pushed `off` metres back towards the query side"""
    c, d, _ = trimesh.proximity.closest_point(m, np.asarray([q]))
    c = c[0]; v = np.asarray(q) - c; n = np.linalg.norm(v)
    return c + (v / n if n > 1e-9 else np.zeros(3)) * off


def slab_center(i, z0, z1):
    V = verts(i); s = V[(V[:, 2] >= z0) & (V[:, 2] <= z1)]
    return s.mean(0) if len(s) else None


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
    T = np.gradient(C, axis=0); T /= np.linalg.norm(T, axis=1, keepdims=True) + 1e-12
    a = np.cross(T[0], [0, 0, 1.0])
    if np.linalg.norm(a) < 1e-3: a = np.cross(T[0], [1.0, 0, 0])
    N = [a / np.linalg.norm(a)]
    for i in range(1, n):
        v = N[-1] - T[i] * np.dot(N[-1], T[i]); N.append(v / (np.linalg.norm(v) + 1e-12))
    N = np.array(N); B = np.cross(T, N)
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
    return np.asarray(m.vertices), np.asarray(m.faces)


S = []          # structure metadata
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
    OUT[f'{sid}__V'] = V.astype(np.float32); OUT[f'{sid}__F'] = F.astype(np.int32)
    OUT[f'{sid}__FL'] = np.zeros(len(F), np.uint8)
    S.append({'id': sid, 'name': name, 'category': cat, 'note': note})
    L = np.linalg.norm(np.diff(catmull(P), axis=0), axis=1).sum()
    print(f'{sid:12s} {cat:16s} pts={len(P)} length={L*1000:.0f} mm  tris={len(F)}')
    r_end = r0 if r1 is None else r1
    _record_curve(sid, cat, [P], [np.linspace(r0, r_end, len(P))])


import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from scipy.ndimage import gaussian_filter
from process_neck_bp import simplify_cap_watertight, repair_mesh, is_strictly_manifold_watertight
from sheet_utils import _extrude_open_component, extrude_surface_to_thin_sheet, mean_sheet_thickness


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


# ---------------------------------------------------------------- Corrected Femoral Nerve (strictly 5-7 mm lateral to FA in iliopsoas groove)
fa_v = verts('fa'); eia_v = verts('eia'); fv_v = verts('fv'); fn_raw_v = verts('fn')
il_v = verts('iliacus'); ps_v = verts('psoas')
art_v = np.vstack([fa_v, eia_v])
ilps_v = np.vstack([il_v, ps_v])


def _near_mean(V_src, z, hw=0.016):
    sub = V_src[np.abs(V_src[:, 2] - z) < hw]
    if len(sub):
        return sub.mean(0), sub
    idx = np.argsort(np.abs(V_src[:, 2] - z))[:8]
    sub = V_src[idx]
    return sub.mean(0), sub


z_fn = np.linspace(0.72, 1.02, 31)
fn_c_pts = np.zeros((len(z_fn), 3), dtype=np.float64)
for i, z in enumerate(z_fn):
    ca, _ = _near_mean(art_v, z, 0.016)
    cfn_raw, _ = _near_mean(fn_raw_v, z, 0.016)
    ilps_loc = ilps_v[(np.abs(ilps_v[:, 2] - z) < 0.018) & (np.abs(ilps_v[:, 0] - (ca[0] - 0.0135)) < 0.014)]
    y_ilps_front = float(np.percentile(ilps_loc[:, 1], 5)) if len(ilps_loc) >= 4 else float(ca[1] + 0.004)
    # 13.5 mm center offset (>= 2 mm clear fascial gap lateral to FA wall), resting in anterior iliopsoas groove
    x_tgt = ca[0] - 0.0135
    y_tgt = float(np.clip(y_ilps_front - 0.0018, ca[1] + 0.0016, ca[1] + 0.0052))
    t_blend = float(np.clip((z - 0.90) / 0.06, 0.0, 1.0))
    w_raw = t_blend * t_blend * (3.0 - 2.0 * t_blend)
    fn_c_pts[i, 0] = (1.0 - w_raw) * x_tgt + w_raw * cfn_raw[0]
    fn_c_pts[i, 1] = (1.0 - w_raw) * y_tgt + w_raw * cfn_raw[1]
    fn_c_pts[i, 2] = z

fn_c_pts[:, 0] = gaussian_filter(fn_c_pts[:, 0], sigma=1.1)
fn_c_pts[:, 1] = gaussian_filter(fn_c_pts[:, 1], sigma=1.1)
V_fn, F_fn = elliptical_tube(fn_c_pts, rx=0.0042, ry=0.0024, seg=18)
V_fn, F_fn = simplify_cap_watertight(V_fn, F_fn, 1800, require_wt=True, cat='nerve', sid='fn')
OUT['fn__V'] = V_fn.astype(np.float32)
OUT['fn__F'] = F_fn.astype(np.int32)
OUT['fn__FL'] = np.zeros(len(F_fn), np.uint8)
S.append({'id': 'fn', 'name': 'Femoral nerve', 'category': 'nerve',
          'note': 'Flat-oval nerve trunk lateral to femoral artery inside the fascia iliaca / iliopsoas groove.'})
_record_curve('fn', 'nerve', [fn_c_pts], [np.full(len(fn_c_pts), np.sqrt(0.0042 * 0.0024))])
print(f'{"fn":12s} {"nerve":16s} tris={len(F_fn)} wt={is_strictly_manifold_watertight(trimesh.Trimesh(V_fn, F_fn, process=False))}')


# ---------------------------------------------------------------- Watertight 0.65 mm Fascia Iliaca
# Wraps anterior iliopsoas from lateral iliacus across FN (tenting >= 1.5 mm anterior to FN),
# then dips posteriorly medial to FN so it separates FN (compartmentalized) from FA/FV.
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
    x_lo = float(np.clip(min(sub_il[:, 0].min() - 0.002 if len(sub_il) else xfn - 0.036, xfn - 0.032), -0.125, -0.095))
    x_hi = float(np.clip(max(sub_ps[:, 0].max() + 0.002 if len(sub_ps) else ca[0] + 0.018, cfv[0] + 0.008), -0.048, -0.026))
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

        # Tent anteriorly over FN (>= 2.2 mm anterior clearance to FN front surface yfn - 0.0024)
        y_tent_fn = yfn - 0.0024 - 0.0022
        g_fn = float(np.exp(-((x - xfn) / 0.0095) ** 2))
        y_val = y_surf * (1.0 - g_fn) + min(y_surf, y_tent_fn) * g_fn

        # Below inguinal ligament (z <= 0.91): dip posteriorly medial to FN so FI separates FN from FA/FV
        if z <= 0.91 and x > xfn + 0.0045:
            t_med = float(np.clip((x - (xfn + 0.0045)) / max(ca[0] - (xfn + 0.0045), 0.004), 0.0, 1.0))
            s_med = t_med * t_med * (3.0 - 2.0 * t_med)
            z_w = float(np.clip((0.91 - z) / 0.04, 0.0, 1.0))
            y_val = max(y_val, (1.0 - z_w * s_med) * y_val + (z_w * s_med) * y_vas_post)
        y_grid[iz, ix] = y_val

y_grid = gaussian_filter(y_grid, sigma=(0.8, 0.8))
# Re-enforce exact FN anterior tent clearance and vessel posterior septum after smoothing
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
        if z <= 0.90 and x >= ca[0] - 0.002:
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
    V_fi, F_fi = extrude_surface_to_thin_sheet(V_fi_s, np.array(F_fi_s, dtype=np.int64), thickness=0.00065, target_tris=2800, keep_multi=False, sid='fascia_iliaca')
else:
    V_fi, F_fi = simplify_cap_watertight(np.asarray(m_fi.vertices, np.float64), np.asarray(m_fi.faces, np.int64), 2800, require_wt=True, cat='fascia', allow_remesh=False, sid='fascia_iliaca')
OUT['fascia_iliaca__V'] = np.asarray(V_fi, np.float32)
OUT['fascia_iliaca__F'] = np.asarray(F_fi, np.int32)
OUT['fascia_iliaca__FL'] = np.zeros(len(F_fi), np.uint8)
S.append({'id': 'fascia_iliaca', 'name': 'Fascia iliaca', 'category': 'fascia',
          'note': '0.65 mm watertight sheet covering iliopsoas & tenting anteriorly over the femoral nerve.'})
m_fi_chk = trimesh.Trimesh(V_fi, F_fi, process=False)
print(f'{"fascia_iliaca":12s} {"fascia":16s} tris={len(F_fi)} wt={is_strictly_manifold_watertight(m_fi_chk)} th={mean_sheet_thickness(m_fi_chk)*1000:.2f}mm')

# ---------------------------------------------------------------- Watertight 0.65 mm-0.99 mm simplified Fascia Lata
V_fl_raw = np.asarray(FL_.vertices, dtype=np.float64)
F_fl_raw = np.asarray(FL_.faces, dtype=np.int64)
V_fl, F_fl = extrude_surface_to_thin_sheet(V_fl_raw, F_fl_raw, thickness=0.00065, target_tris=3400, keep_multi=False, sid='fascia_lata')
OUT['fascia_lata__V'] = np.asarray(V_fl, np.float32)
OUT['fascia_lata__F'] = np.asarray(F_fl, np.int32)
OUT['fascia_lata__FL'] = np.zeros(len(F_fl), np.uint8)
S.append({'id': 'fascia_lata', 'name': 'Fascia lata', 'category': 'fascia',
          'note': 'Watertight thin fascial stocking superficial to femoral vessels and fascia iliaca.'})
m_fl_chk = trimesh.Trimesh(V_fl, F_fl, process=False)
print(f'{"fascia_lata":12s} {"fascia":16s} tris={len(F_fl)} wt={is_strictly_manifold_watertight(m_fl_chk)} th={mean_sheet_thickness(m_fl_chk)*1000:.2f}mm')

# ---------------------------------------------------------------- FN articular branches
fn_hi = fn_c_pts[np.argmin(np.abs(z_fn - 0.90))]
for k, (t, zdrop, name) in enumerate([(0.32, 0.020, 'lateral'), (0.62, 0.016, 'medial')]):
    on_bone = snap(AIIS + (IPE - AIIS) * t + ANT * 0.03, BONE_CAP, 0.0012)
    mid = fn_hi + (on_bone - fn_hi) * 0.5 + SUP * -0.002 + POST * 0.002
    cap1 = snap(on_bone - SUP * zdrop * 0.5 + ANT * 0.03, CAPSULE, 0.0009)
    cap2 = snap(on_bone - SUP * zdrop + ANT * 0.03 + MED * (-0.004 if k == 0 else 0.002), CAPSULE, 0.0008)
    add(f'fn_art_{k+1}', f'Femoral nerve articular branch ({name})', 'articular_nerve',
        [fn_hi, mid, on_bone, cap1, cap2], 0.00085, 0.00050,
        'High articular branch: deep through iliopsoas to the anterior capsule between AIIS and IPE (PENG target).')

# ---------------------------------------------------------------- accessory obturator nerve
ps = verts('psoas'); band = ps[(ps[:, 2] > 0.925) & (ps[:, 2] < 0.935)]
aon0 = band[np.argmax(band[:, 0])] + MED * 0.003
aon1 = snap(IPE + MED * 0.012 + SUP * 0.014 + ANT * 0.02, BONE_CAP, 0.0015)
aon2 = snap(IPE + MED * 0.010 + SUP * -0.003 + ANT * 0.03, BONE_CAP, 0.0012)
aon3 = snap(IPE + MED * 0.002 + SUP * -0.014 + ANT * 0.03, BONE_CAP, 0.0010)
aon4 = snap(IPE + MED * -0.006 + SUP * -0.024 + ANT * 0.03, CAPSULE, 0.0008)
add('aon', 'Accessory obturator nerve (variant, ~10-30%)', 'articular_nerve', [aon0, aon1, aon2, aon3, aon4], 0.00095, 0.00050,
    'Descends along the medial psoas border, crosses the superior pubic ramus medial to the IPE deep to pectineus.')

# ---------------------------------------------------------------- obturator nerve articular branch
obn = verts('obn'); sl = obn[(obn[:, 2] > 0.858) & (obn[:, 2] < 0.868)]
on0 = sl.mean(0)
on_t = snap(np.array([-0.078, 0.004, 0.842]) + ANT * 0.02, CAPSULE, 0.0008)
on_mid = snap((on0 + on_t) / 2 + ANT * 0.02, BONE_CAP, 0.0015)
add('obn_art', 'Obturator nerve articular branch', 'articular_nerve', [on0, on_mid, on_t], 0.00075, 0.00045,
    'From the obturator nerve at the obturator canal to the inferomedial capsule.')

# ---------------------------------------------------------------- NQF & SGN articular branches
cap_c = CAPSULE.vertices.mean(0)
for sid, src, name, side in [('nqf_art', 'nqf', 'Nerve to quadratus femoris articular branch', np.array([0, 1.0, -0.4])),
                             ('sgn_art', 'sgn', 'Superior gluteal nerve articular branch', np.array([0, 0.8, 0.8]))]:
    V = verts(src)
    d = trimesh.proximity.closest_point(CAPSULE, V[::4])[1]
    i = int(np.argmin(d)) * 4
    p0 = V[i]
    q = cap_c + side / np.linalg.norm(side) * 0.04
    t1 = snap(p0 + (q - p0) * 0.3, CAPSULE, 0.0008)
    t2 = snap(t1 + MED * -0.008 + SUP * -0.004 + POST * 0.02, CAPSULE, 0.0008)
    add(sid, name, 'articular_nerve', [p0, (p0 + t1) / 2 + POST * 0.001, t1, t2], 0.00075, 0.00045)

# ---------------------------------------------------------------- DCIA
eia = verts('eia'); e0 = eia[eia[:, 2] < eia[:, 2].min() + 0.004].mean(0)
pts = [e0]
for t, dz in [(0.3, 0.006), (0.6, 0.009), (0.85, 0.010)]:
    q = e0 + (ASIS - e0) * t + SUP * dz + POST * 0.012
    pts.append(snap(q + ANT * 0.03, m_fi_chk, 0.0016))
pts.append(snap(ASIS + MED * 0.010 + POST * 0.014 + SUP * 0.006 + ANT * 0.03, m_fi_chk, 0.0016))
pts.append(snap(ASIS + MED * 0.016 + POST * 0.034 + SUP * 0.014 + ANT * 0.03, m_fi_chk, 0.0016))
add('dcia', 'Deep circumflex iliac artery', 'artery', pts, 0.0011, 0.0008,
    'Superficial to fascia iliaca, cranial to the inguinal ligament, towards the ASIS (S-FICB landmark).')

# ---------------------------------------------------------------- SCIA
fa = verts('fa'); f0 = fa[(fa[:, 2] > 0.868) & (fa[:, 2] < 0.874)]
f0 = f0[np.argmin(f0[:, 1])] if len(f0) else fa.mean(0)
tgt = ASIS + MED * 0.012 + SUP * -0.022
pts = [f0]
for t in (0.25, 0.5, 0.75, 1.0):
    q = f0 + (tgt - f0) * t
    pts.append(snap(q + ANT * 0.03, m_fl_chk, 0.0028))
add('scia', 'Superficial circumflex iliac artery', 'artery', pts, 0.0008, 0.0005,
    'Subcutaneous, superficial to fascia lata, running from the femoral artery towards the ASIS.')

# ---------------------------------------------------------------- psoas major tendon
FEMUR = mesh('femur')
LT = PIN['Lesser trochanter']


def psoas_pt(z, fx, fy):
    b = ps[np.abs(ps[:, 2] - z) < 0.003]
    lo, hi = b.min(0), b.max(0)
    return np.array([lo[0] + (hi[0] - lo[0]) * fx, lo[1] + (hi[1] - lo[1]) * fy, z])


pt0 = psoas_pt(0.935, 0.35, 0.62)
pt1 = psoas_pt(0.912, 0.30, 0.66)
pt2 = snap(AIIS + (IPE - AIIS) * 0.68 + SUP * 0.004 + ANT * 0.03, BONE_CAP, 0.0036)
pt3 = snap(AIIS + (IPE - AIIS) * 0.66 - SUP * 0.022 + ANT * 0.03, BONE_CAP, 0.0038)
pt4 = snap(LT + ANT * 0.02 + SUP * 0.025, FEMUR, 0.004)
pt5 = snap(LT + ANT * 0.01, FEMUR, 0.002)
add('psoas_tendon', 'Psoas major tendon', 'ligament', [pt0, pt1, pt2, pt3, pt4, pt5], 0.0026, 0.0038,
    'Intramuscular tendon on the posterolateral psoas; lies on bone in the groove lateral to the IPE (PENG landmark).')

# ---------------------------------------------------------------- Seam-aligned Saphenous nerve in proximal adductor canal (z=0.66..0.81)
if 'saphenous__V' in raw.files and 'fa__V' in raw.files:
    V_sn = raw['saphenous__V'].astype(np.float64).copy()
    F_sn = raw['saphenous__F'].astype(np.int64)
    V_fa_s = raw['fa__V'].astype(np.float64)
    z_bins = np.linspace(0.51, 0.81, 31)
    deltas = np.zeros((len(z_bins), 2), dtype=np.float64)
    for i_zb, zb in enumerate(z_bins):
        sn_z = V_sn[np.abs(V_sn[:, 2] - zb) < 0.015]
        fa_z = V_fa_s[np.abs(V_fa_s[:, 2] - zb) < 0.016]
        if len(sn_z) >= 3 and len(fa_z) >= 3:
            w_lo = np.clip((zb - 0.53) / 0.04, 0.0, 1.0)
            w_hi = np.clip((0.79 - zb) / 0.04, 0.0, 1.0)
            w = 0.5 * (1.0 - np.cos(np.pi * min(w_lo, w_hi))) if min(w_lo, w_hi) < 1.0 else 1.0
            target_xy = fa_z[:, :2].mean(0) + np.array([-0.0060, -0.0062])
            cur_xy = sn_z[:, :2].mean(0)
            deltas[i_zb] = w * (target_xy - cur_xy)
    deltas[:, 0] = gaussian_filter(deltas[:, 0], sigma=1.1)
    deltas[:, 1] = gaussian_filter(deltas[:, 1], sigma=1.1)
    for vi in range(len(V_sn)):
        zv = V_sn[vi, 2]
        if 0.51 <= zv <= 0.81:
            V_sn[vi, 0] += float(np.interp(zv, z_bins, deltas[:, 0]))
            V_sn[vi, 1] += float(np.interp(zv, z_bins, deltas[:, 1]))
    V_sn, F_sn = simplify_cap_watertight(V_sn, F_sn, 2200, require_wt=True, cat='nerve', sid='saphenous')
    OUT['saphenous__V'] = V_sn.astype(np.float32)
    OUT['saphenous__F'] = F_sn.astype(np.int32)
    OUT['saphenous__FL'] = np.zeros(len(F_sn), np.uint8)
    S.append({'id': 'saphenous', 'name': 'Saphenous nerve', 'category': 'nerve',
              'note': 'Saphenous nerve descending into proximal adductor canal seam-aligned with lower_limb.'})

np.savez_compressed(os.path.join(CACHE, 'authored.npz'), **OUT)
json.dump({'structures': S}, open(os.path.join(CACHE, 'authored.json'), 'w'), indent=1)
json.dump({'curves': AUTHORED_CURVES}, open(os.path.join(CACHE, 'hip_authored_curves.json'), 'w'), indent=1)
print('authored', len(S), 'structures')
