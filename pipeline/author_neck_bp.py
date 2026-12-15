"""Stage 1b (venv python): author & upgrade anatomical structures for Neck / BP / Shoulder.

~/.venv-sp/bin/python pipeline/author_neck_bp.py

Authors & upgrades (100% watertight, zero open-end phantom projections):
  * lung_sup, lung_mid (watertight closed lung lobes)
  * parietal_pleura (watertight 1.2 mm pleural dome strictly over thoracic apex)
  * trachea (watertight closed D-shaped tracheal air column) + tracheal_rings (anterior cartilage crescent)
  * thyroid_gland (anatomically complete paratracheal right/left lobes + C6-C7 tracheal isthmus abutting CCA)
  * ijv (anatomical elliptical/teardrop internal jugular vein anterolateral to round CCA beneath SCM)
  * ln_ijv_c5 (oval jugular chain lymph nodes adjacent to IJV, matching clinical cervical sonograms)
  * bp_c5, bp_c6, bp_c7 (stacked hypoechoic nerve roots in the C6 interscalene groove)
  * bp_lat_cord, bp_med_cord, phrenic_n, scp_n, prevert_fascia
"""
import json
import os
import sys
import numpy as np
import trimesh
from scipy import ndimage
from skimage import measure
import fast_simplification

PIPE_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(PIPE_DIR)
CACHE = os.path.join(ROOT, '.cache')
sys.path.insert(0, PIPE_DIR)
from process_neck_bp import clean_manifold_components, simplify_cap_watertight  # noqa: E402
from sheet_utils import extract_submesh_and_extrude  # noqa: E402

raw = np.load(os.path.join(CACHE, 'neck_bp_raw.npz'))
meta = json.load(open(os.path.join(CACHE, 'neck_bp_raw.json')))


def get_mesh(sid):
    return trimesh.Trimesh(raw[f'{sid}__V'].astype(np.float64), raw[f'{sid}__F'], process=True, validate=False)


def simplify_watertight(m, target_tris, sid='', cat='muscle'):
    """Decimate while guaranteeing a strictly manifold single/clean watertight mesh."""
    V, F = simplify_cap_watertight(
        np.asarray(m.vertices, np.float64),
        np.asarray(m.faces, np.int64),
        target_tris,
        require_wt=True,
        cat=cat,
        allow_remesh=True,
        sid=sid,
    )
    out = trimesh.Trimesh(V, F, process=False)
    if out.volume < 0:
        out.faces = out.faces[:, ::-1].copy()
    return out


def mask_to_watertight_mesh(mask, origin, h, sigma=0.95, taubin_iters=8, target_tris=6000, sid='', cat='muscle'):
    """Extract a guaranteed strictly manifold surface from a 3D boolean voxel mask using zero-padding."""
    pad = 3
    mpad = np.pad(mask.astype(np.float32), pad, mode='constant', constant_values=0.0)
    fld = ndimage.gaussian_filter(mpad, sigma=sigma)
    verts, faces, _, _ = measure.marching_cubes(fld, level=0.5, spacing=(h, h, h))
    verts = verts - pad * h + np.asarray(origin, dtype=np.float64) + 0.5 * h
    m = trimesh.Trimesh(verts, faces, process=True)
    trimesh.repair.fill_holes(m)
    trimesh.repair.fix_normals(m)
    if m.volume < 0:
        m.invert()
    m = clean_manifold_components(m, keep_multi=False)
    if taubin_iters > 0:
        trimesh.smoothing.filter_taubin(m, lamb=0.48, nu=-0.51, iterations=min(taubin_iters, 5))
    return simplify_watertight(m, target_tris, sid=sid, cat=cat)


def snap_outside(pts, mesh_obj, clearance):
    """Ensure every control point lies at least `clearance` metres outside mesh_obj."""
    out = []
    q = np.asarray(pts, dtype=np.float64)
    cpts, dists, tri_ids = trimesh.proximity.closest_point(mesh_obj, q)
    inside = mesh_obj.contains(q) if mesh_obj.is_watertight else np.zeros(len(q), dtype=bool)
    fnorm = mesh_obj.face_normals
    for i, p in enumerate(q):
        nvec = p - cpts[i]
        nl = np.linalg.norm(nvec)
        dir_out = (nvec / nl) if nl > 1e-8 else fnorm[tri_ids[i]]
        if inside[i]:
            dir_out = fnorm[tri_ids[i]]
            out.append(cpts[i] + dir_out * clearance)
        elif dists[i] < clearance:
            out.append(cpts[i] + dir_out * clearance)
        else:
            out.append(p)
    return np.array(out, dtype=np.float64)


def catmull(P, step=0.0007):
    P = np.asarray(P, float)
    P = np.vstack([2 * P[0] - P[1], P, 2 * P[-1] - P[-2]])
    out = []
    for i in range(1, len(P) - 2):
        p0, p1, p2, p3 = P[i - 1], P[i], P[i + 1], P[i + 2]
        n = max(3, int(np.linalg.norm(p2 - p1) / step))
        for t in np.linspace(0, 1, n, endpoint=False):
            t2, t3 = t * t, t * t * t
            out.append(0.5 * (
                (2 * p1) + (-p0 + p2) * t
                + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t2
                + (-p0 + 3 * p1 - 3 * p2 + p3) * t3
            ))
    out.append(P[-2])
    return np.array(out)


def elliptical_tube(P, rx0, ry0, rx1=None, ry1=None, major_axis=(1.0, -0.35, 0.0), seg=20):
    """Watertight swept elliptical tube with smooth endcaps."""
    C = catmull(P)
    rx1 = rx0 if rx1 is None else rx1
    ry1 = ry0 if ry1 is None else ry1
    n = len(C)
    T = np.gradient(C, axis=0)
    T /= np.linalg.norm(T, axis=1, keepdims=True) + 1e-12
    pref = np.asarray(major_axis, dtype=np.float64)
    pref /= np.linalg.norm(pref) + 1e-12
    N = []
    for i in range(n):
        v = pref - T[i] * np.dot(pref, T[i])
        nv = np.linalg.norm(v)
        if nv < 1e-5:
            v = np.cross(T[i], [0.0, 0.0, 1.0])
            if np.linalg.norm(v) < 1e-4:
                v = np.cross(T[i], [1.0, 0.0, 0.0])
            nv = np.linalg.norm(v)
        N.append(v / nv)
    N = np.array(N)
    B = np.cross(T, N)
    ang = np.linspace(0, 2 * np.pi, seg, endpoint=False)
    rx = np.linspace(rx0, rx1, n)
    ry = np.linspace(ry0, ry1, n)
    V = (
        C[:, None, :]
        + rx[:, None, None] * np.cos(ang)[None, :, None] * N[:, None, :]
        + ry[:, None, None] * np.sin(ang)[None, :, None] * B[:, None, :]
    ).reshape(-1, 3)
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
    trimesh.repair.fill_holes(m)
    trimesh.repair.fix_normals(m)
    if m.volume < 0:
        m.invert()
    return np.asarray(m.vertices), np.asarray(m.faces)


def tube(P, r0, r1=None, seg=16):
    return elliptical_tube(P, r0, r0, r0 if r1 is None else r1, r0 if r1 is None else r1, seg=seg)


S = []
OUT = {}


def add_mesh(sid, name, cat, V, F, note=''):
    m = trimesh.Trimesh(V, F, process=True)
    trimesh.repair.fill_holes(m)
    trimesh.repair.fix_normals(m)
    if m.is_watertight and m.volume < 0:
        m.invert()
    V2, F2 = np.asarray(m.vertices, np.float32), np.asarray(m.faces, np.int32)
    OUT[f'{sid}__V'] = V2
    OUT[f'{sid}__F'] = F2
    OUT[f'{sid}__FL'] = np.zeros(len(F2), np.uint8)
    S.append({
        'id': sid, 'name': name, 'category': cat, 'is_curve': False,
        'verts': int(len(V2)), 'tris': int(len(F2)), 'note': note,
    })
    print(f'  authored {sid:18s} ({cat:10s}) tris={len(F2):6d} wt={m.is_watertight}')


def rasterize_surface(mesh_obj, lo, shape, h, n_samples=220000):
    pts, _ = trimesh.sample.sample_surface(mesh_obj, n_samples, seed=3)
    pts = np.vstack([pts, np.asarray(mesh_obj.vertices)])
    ijk = np.floor((pts - lo) / h).astype(int)
    ok = np.all((ijk >= 0) & (ijk < np.asarray(shape)), axis=1)
    g = np.zeros(shape, dtype=bool)
    g[tuple(ijk[ok].T)] = True
    return g


def z_band_x_mean(V, z_val, z_tol=0.012):
    m = np.abs(V[:, 2] - z_val) <= z_tol
    if not m.any():
        m = np.argsort(np.abs(V[:, 2] - z_val))[:40]
    return V[m].mean(0)


# ---------------------------------------------------------------------------
# 1. Watertight Lung Lobes (lung_sup, lung_mid) & Padded Watertight Parietal Pleura
# ---------------------------------------------------------------------------
lung_sup_raw = get_mesh('lung_sup')
lung_mid_raw = get_mesh('lung_mid')
h_lung = 0.0014

for sid_l, lbl_l, ml in [
    ('lung_sup', 'Right lung (superior lobe)', lung_sup_raw),
    ('lung_mid', 'Right lung (middle lobe)', lung_mid_raw),
]:
    lv = ml.vertices
    lo_l = np.array([lv[:, 0].min() - 0.005, lv[:, 1].min() - 0.005, max(1.19, lv[:, 2].min() - 0.005)])
    hi_l = lv.max(0) + 0.005
    sh_l = tuple(np.ceil((hi_l - lo_l) / h_lung).astype(int) + 1)
    g_l = rasterize_surface(ml, lo_l, sh_l, h_lung, 200000)
    g_l = ndimage.binary_closing(g_l, iterations=2)
    g_l = ndimage.binary_fill_holes(g_l)
    # Also fill per-axial slice in case hilum opening broke 3D hole-fill
    for kz in range(sh_l[2]):
        g_l[:, :, kz] = ndimage.binary_fill_holes(g_l[:, :, kz])
    g_l = ndimage.binary_fill_holes(g_l)
    lab_l, ncc_l = ndimage.label(g_l)
    if ncc_l > 1:
        sz_l = ndimage.sum(g_l, lab_l, range(1, ncc_l + 1))
        g_l = lab_l == (1 + int(np.argmax(sz_l)))
    m_closed = mask_to_watertight_mesh(g_l, lo_l, h_lung, sigma=1.0, taubin_iters=5, target_tris=4500, sid=sid_l, cat='lung')
    add_mesh(sid_l, lbl_l, 'lung', np.asarray(m_closed.vertices), np.asarray(m_closed.faces))

lung_sup_wt = trimesh.Trimesh(OUT['lung_sup__V'], OUT['lung_sup__F'], process=False)
Vp, Fp = extract_submesh_and_extrude(
    lung_sup_wt,
    lambda fc, fn: ~((fc[:, 0] > -0.042) & (fc[:, 2] < 1.365)),
    offset=0.0007,
    thickness=0.00065,
    target_tris=3200,
    smooth_iters=3,
    keep_multi=False,
    sid='parietal_pleura',
)
add_mesh('parietal_pleura', 'Parietal pleura (cervical/apical)', 'pleura', Vp, Fp)

# ---------------------------------------------------------------------------
# 2. Watertight Closed Tracheal Air Column (trachea) + Anterior Tracheal Cartilage Crescent
# ---------------------------------------------------------------------------
tr_raw = get_mesh('trachea')
cric_raw = get_mesh('cricoid_cart')
thyr_cart_raw = get_mesh('thyroid_cart')
cca = get_mesh('cca')
esoph_raw = get_mesh('esophagus')

h_tr = 0.0008
tv = tr_raw.vertices
lo_tr = np.array([-0.020, -0.025, max(1.345, tv[:, 2].min() - 0.003)])
hi_tr = np.array([0.020, 0.026, tv[:, 2].max() + 0.003])
sh_tr = tuple(np.ceil((hi_tr - lo_tr) / h_tr).astype(int) + 1)
g_tr_wall = rasterize_surface(tr_raw, lo_tr, sh_tr, h_tr, 180000)
g_tr_solid = np.zeros_like(g_tr_wall)
st2d = ndimage.generate_binary_structure(2, 2)
for kz in range(sh_tr[2]):
    sl = g_tr_wall[:, :, kz]
    if not sl.any():
        continue
    # Close any posterior pars-membranacea gap so axial lumen fills completely into a smooth D-shaped column
    sl_c = ndimage.binary_closing(sl, structure=st2d, iterations=6)
    sl_f = ndimage.binary_fill_holes(sl_c)
    g_tr_solid[:, :, kz] = ndimage.binary_erosion(sl_f, iterations=1) | sl
# Smooth vertical continuity across inter-ring gaps via 3D morphological closing
g_tr_solid = ndimage.binary_closing(g_tr_solid, iterations=3)
for kz in range(sh_tr[2]):
    g_tr_solid[:, :, kz] = ndimage.binary_fill_holes(g_tr_solid[:, :, kz])
# Zero top and bottom 2 slices inside grid so padding caps ends cleanly
g_tr_solid[:, :, :2] = False
g_tr_solid[:, :, -2:] = False
m_tr = mask_to_watertight_mesh(g_tr_solid, lo_tr, h_tr, sigma=1.05, taubin_iters=5, target_tris=4500, sid='trachea', cat='airway')
add_mesh('trachea', 'Trachea', 'airway', np.asarray(m_tr.vertices), np.asarray(m_tr.faces))

# ---------------------------------------------------------------------------
# 3. Anatomically Complete Thyroid Gland (Right/Left Paratracheal Lobes + C6-C7 Tracheal Isthmus)
# ---------------------------------------------------------------------------
th_raw = get_mesh('thyroid_gland')
sternothyr = get_mesh('sternothyroid')
longus_c = get_mesh('longus_colli')

h_th = 0.0008
lo_th = np.array([-0.036, -0.040, 1.422])
hi_th = np.array([0.036, 0.012, 1.490])
sh_th = tuple(np.ceil((hi_th - lo_th) / h_th).astype(int) + 1)

# Coordinate grids for sculpting the lower C6-C7 paratracheal lobes & anterior tracheal isthmus
xs = lo_th[0] + (np.arange(sh_th[0]) + 0.5) * h_th
ys = lo_th[1] + (np.arange(sh_th[1]) + 0.5) * h_th
zs = lo_th[2] + (np.arange(sh_th[2]) + 0.5) * h_th
X, Y, Z = np.meshgrid(xs, ys, zs, indexing='ij')

# Existing Z-Anatomy upper thyroid solid voxels
g_th_orig = rasterize_surface(th_raw, lo_th, sh_th, h_th, 160000)
g_th_orig = ndimage.binary_closing(g_th_orig, iterations=2)
for kz in range(sh_th[2]):
    g_th_orig[:, :, kz] = ndimage.binary_fill_holes(g_th_orig[:, :, kz])

# Sculpt anatomical right & left thyroid lobes extending caudally from z=1.474 down to z=1.427
# tracking the paratracheal groove between trachea (|x|~0.011) and CCA (|x|~0.022..0.028)
t_z = np.clip((Z - 1.427) / (1.474 - 1.427), 0.0, 1.0)
xc_lobe = 0.0148 + 0.0038 * t_z          # 14.8 mm at C7 -> 18.6 mm at C5
yc_lobe = -0.0135 + 0.0020 * t_z         # centered between strap muscles (-19mm) and prevertebral plane (-3mm)
rx_lobe = 0.0072 + 0.0010 * np.sin(np.pi * t_z)   # reaches laterally to medial CCA wall (~22-25 mm)
ry_lobe = 0.0086 + 0.0016 * np.sin(np.pi * t_z)   # ~18-20 mm AP depth

right_lobe = (((X + xc_lobe) / rx_lobe) ** 2 + ((Y - yc_lobe) / ry_lobe) ** 2 <= 1.0) & (Z >= 1.427) & (Z <= 1.476)
left_lobe = (((X - xc_lobe) / rx_lobe) ** 2 + ((Y - yc_lobe) / ry_lobe) ** 2 <= 1.0) & (Z >= 1.427) & (Z <= 1.476)

# Anterior thyroid isthmus draping across tracheal rings 2-4 (z = 1.437 .. 1.454)
yc_isth = -0.0182
isthmus = (np.abs(X) <= 0.0145) & (((Y - yc_isth) / 0.0026) ** 2 + ((Z - 1.4455) / 0.0085) ** 2 <= 1.0)

g_th = g_th_orig | right_lobe | left_lobe | isthmus

# Carve clean 0.8 mm anatomical clearance around trachea, cricoid, thyroid cartilage, CCA, and esophagus
block_th = np.zeros(sh_th, dtype=bool)
for bm in [m_tr, cric_raw, thyr_cart_raw, cca, esoph_raw]:
    gb = rasterize_surface(bm, lo_th, sh_th, h_th, 120000)
    gb = ndimage.binary_closing(gb, iterations=1)
    for kz in range(sh_th[2]):
        gb[:, :, kz] = ndimage.binary_fill_holes(gb[:, :, kz])
    block_th |= ndimage.binary_dilation(gb, iterations=1)

g_th = g_th & ~block_th
g_th = ndimage.binary_opening(g_th, iterations=1)
g_th = ndimage.binary_closing(g_th, iterations=2)
lab_th, n_th = ndimage.label(g_th)
if n_th > 1:
    sizes = ndimage.sum(g_th, lab_th, range(1, n_th + 1))
    g_th = lab_th == (1 + int(np.argmax(sizes)))
m_th = mask_to_watertight_mesh(g_th, lo_th, h_th, sigma=1.0, taubin_iters=5, target_tris=5500, sid='thyroid_gland', cat='gland')
add_mesh('thyroid_gland', 'Thyroid gland', 'gland', np.asarray(m_th.vertices), np.asarray(m_th.faces))

# ---------------------------------------------------------------------------
# 4. Anatomical Elliptical/Teardrop IJV (ijv) & Jugular Chain Lymph Nodes (ln_ijv)
# ---------------------------------------------------------------------------
ijv_raw = get_mesh('ijv')
scm = get_mesh('scm')
cca_v = cca.vertices
ijv_v = ijv_raw.vertices

z_samples = np.linspace(1.413, 1.574, 28)
ijv_pts = []
for zv in z_samples:
    sub_v = ijv_v[np.abs(ijv_v[:, 2] - zv) < 0.007]
    if not len(sub_v):
        sub_v = ijv_v[np.argsort(np.abs(ijv_v[:, 2] - zv))[:24]]
    c_pt = sub_v.mean(0).copy()
    # In the C4-C7 clinical scan window (1.42..1.51), ensure IJV sits cleanly anterolateral to CCA beneath SCM
    w_neck = float(np.clip(1.0 - abs(zv - 1.462) / 0.055, 0.0, 1.0))
    sub_a = cca_v[np.abs(cca_v[:, 2] - zv) < 0.007]
    if len(sub_a) and w_neck > 0.0:
        ca_c = sub_a.mean(0)
        # Anterolateral offset from CCA center: ~8.5 mm lateral (-x), ~5.5 mm anterior (-y)
        target_xy = np.array([ca_c[0] - 0.0086, ca_c[1] - 0.0056])
        c_pt[:2] = (1.0 - 0.72 * w_neck) * c_pt[:2] + (0.72 * w_neck) * target_xy
    c_pt[2] = zv
    ijv_pts.append(c_pt)

v_ijv, f_ijv = elliptical_tube(
    ijv_pts,
    rx0=0.0068, ry0=0.0044,
    rx1=0.0054, ry1=0.0038,
    major_axis=(0.92, -0.39, 0.0),
    seg=24,
)
# Ensure zero overlap with CCA via fast SDF carve if within 0.6 mm of CCA
m_ijv = trimesh.Trimesh(v_ijv, f_ijv, process=True)
cpts_ca, dists_ca, _ = trimesh.proximity.closest_point(cca, m_ijv.vertices)
inside_ca = cca.contains(m_ijv.vertices) if cca.is_watertight else np.zeros(len(m_ijv.vertices), dtype=bool)
need_push = inside_ca | (dists_ca < 0.0009)
if np.any(need_push):
    vv = m_ijv.vertices.copy()
    ca_cent = cca.vertices.mean(0)
    for idx_v in np.where(need_push)[0]:
        dv = vv[idx_v] - cpts_ca[idx_v]
        if inside_ca[idx_v] or np.linalg.norm(dv) < 1e-6:
            dv = vv[idx_v] - np.array([cpts_ca[idx_v][0], cpts_ca[idx_v][1], vv[idx_v][2]])
        nrm = np.linalg.norm(dv) + 1e-9
        vv[idx_v] = cpts_ca[idx_v] + (dv / nrm) * 0.0010
    m_ijv = trimesh.Trimesh(vv, m_ijv.faces, process=True)
    trimesh.smoothing.filter_taubin(m_ijv, lamb=0.45, nu=-0.48, iterations=4)
add_mesh('ijv', 'Internal jugular vein', 'vein', np.asarray(m_ijv.vertices), np.asarray(m_ijv.faces))

# Classic oval jugular-chain cervical lymph nodes adjacent/lateral to IJV at C5-C6 (matching clinical cervical views)
ln_meshes = []
for z_ln, dx_ln, dy_ln, rx_ln, ry_ln, rz_ln in [
    (1.447, -0.0072, -0.0014, 0.0035, 0.0020, 0.0050),
    (1.458, -0.0082, -0.0008, 0.0034, 0.0021, 0.0052),
    (1.470, -0.0076,  0.0030, 0.0030, 0.0019, 0.0046),
]:
    sub_v = m_ijv.vertices[np.abs(m_ijv.vertices[:, 2] - z_ln) < 0.005]
    c_ijv = sub_v.mean(0) if len(sub_v) else np.array([-0.032, -0.015, z_ln])
    sp = trimesh.creation.icosphere(subdivisions=2, radius=1.0)
    sp.vertices *= np.array([rx_ln, ry_ln, rz_ln])
    # Slight anatomical tilt parallel to SCM deep border
    ang = -0.38
    rot = np.array([[np.cos(ang), -np.sin(ang), 0], [np.sin(ang), np.cos(ang), 0], [0, 0, 1]])
    sp.vertices = sp.vertices @ rot.T + np.array([c_ijv[0] + dx_ln, c_ijv[1] + dy_ln, z_ln])
    ln_meshes.append(sp)
m_ln_ijv = trimesh.util.concatenate(ln_meshes)
add_mesh('ln_ijv', 'Cervical lymph node', 'node', np.asarray(m_ln_ijv.vertices), np.asarray(m_ln_ijv.faces))

# ---------------------------------------------------------------------------
# 5. Stacked Interscalene C5, C6, C7 Nerve Roots inside the Groove Between Scalenus Ant & Med
# ---------------------------------------------------------------------------
sa = get_mesh('scalenus_ant')
sm = get_mesh('scalenus_med')
sup_tr = get_mesh('bp_sup_trunk')
mid_tr = get_mesh('bp_mid_trunk')
ax_a = get_mesh('axillary_a')


def interscalene_point(z_val, extra_x=0.0, extra_y=0.0):
    sa_v = sa.vertices[np.abs(sa.vertices[:, 2] - z_val) < 0.010]
    sm_v = sm.vertices[np.abs(sm.vertices[:, 2] - z_val) < 0.010]
    if not len(sa_v):
        sa_v = sa.vertices
    if not len(sm_v):
        sm_v = sm.vertices
    x_groove = 0.5 * (np.quantile(sa_v[:, 0], 0.16) + np.quantile(sm_v[:, 0], 0.26)) + extra_x
    y_groove = 0.5 * (np.quantile(sa_v[:, 1], 0.86) + np.quantile(sm_v[:, 1], 0.16)) + extra_y
    return np.array([x_groove, y_groove, z_val], dtype=np.float64)


st_top = sup_tr.vertices[np.argmax(sup_tr.vertices[:, 2])]
mt_top = mid_tr.vertices[np.argmax(mid_tr.vertices[:, 2])]

# At C6 transverse-oblique scan level (z ~ 1.458..1.463), C5 (superficial), C6 (middle), and C7 (deep)
# align compactly within ~8 mm inside the fat interscalene groove between anterior & middle scalene
p_c5 = [
    [-0.0230, 0.0090, 1.4880],
    [-0.0315, 0.0040, 1.4720],
    [-0.0388, 0.0010, 1.4610],
    [-0.0470, 0.0055, 1.4580],
    st_top + np.array([-0.0025, -0.0010, 0.0010]),
]
p_c6 = [
    [-0.0240, 0.0120, 1.4740],
    [-0.0305, 0.0070, 1.4670],
    [-0.0363, 0.0032, 1.4600],
    [-0.0455, 0.0085, 1.4565],
    st_top + np.array([-0.0035, 0.0015, -0.0025]),
]
p_c7 = [
    [-0.0250, 0.0150, 1.4640],
    [-0.0290, 0.0100, 1.4620],
    [-0.0334, 0.0060, 1.4588],
    [-0.0440, 0.0135, 1.4525],
    mt_top + np.array([-0.0020, 0.0000, 0.0010]),
]
for sid, lbl, pts, rx, ry in [
    ('bp_c5', 'C5 nerve root', p_c5, 0.00145, 0.00128),
    ('bp_c6', 'C6 nerve root', p_c6, 0.00150, 0.00135),
    ('bp_c7', 'C7 nerve root', p_c7, 0.00150, 0.00135),
]:
    v, f = elliptical_tube(pts, rx, ry, seg=18)
    add_mesh(sid, lbl, 'nerve', v, f)

# C8, T1 roots (entering inferior trunk over 1st rib behind subclavian artery) & Recurrent laryngeal nerve (TE groove)
inf_tr = get_mesh('bp_inf_trunk')
rib1_m = get_mesh('rib1')
subcl_a = get_mesh('subclavian_a')
it_top = inf_tr.vertices[np.argmax(inf_tr.vertices[:, 2])]
p_c8 = [
    [-0.0255, 0.0170, 1.4480],
    [-0.0355, 0.0135, 1.4445],
    [-0.0460, 0.0130, 1.4405],
    it_top + np.array([-0.0015, -0.0005, 0.0015]),
]
p_c8 = snap_outside(snap_outside(p_c8, rib1_m, 0.0022), subcl_a, 0.0035)
v_c8, f_c8 = tube(p_c8, 0.0021, seg=16)
add_mesh('bp_c8', 'C8 nerve root', 'nerve', v_c8, f_c8)

p_t1 = [
    [-0.0235, 0.0215, 1.4285],
    [-0.0350, 0.0180, 1.4350],
    [-0.0465, 0.0155, 1.4370],
    it_top + np.array([-0.0020, 0.0015, -0.0018]),
]
p_t1 = snap_outside(snap_outside(p_t1, rib1_m, 0.0026), subcl_a, 0.0035)
v_t1, f_t1 = tube(p_t1, 0.0020, seg=16)
add_mesh('bp_t1', 'T1 nerve root', 'nerve', v_t1, f_t1)

rln_pts = []
for zr in (1.385, 1.410, 1.435, 1.452, 1.470):
    tr_z = m_tr.vertices[np.abs(m_tr.vertices[:, 2] - zr) < 0.007]
    if not len(tr_z):
        tr_z = m_tr.vertices[np.argsort(np.abs(m_tr.vertices[:, 2] - zr))[:20]]
    x_te = float(np.quantile(tr_z[:, 0], 0.06)) + 0.0010
    y_te = float(np.quantile(tr_z[:, 1], 0.90)) + 0.0018
    rln_pts.append([x_te, y_te, zr])
rln_pts = snap_outside(snap_outside(rln_pts, m_tr, 0.0015), m_th, 0.0014)
v_rln, f_rln = tube(rln_pts, 0.0013, seg=14)
add_mesh('rec_laryngeal_n', 'Recurrent laryngeal nerve', 'nerve', v_rln, f_rln)

# ---------------------------------------------------------------------------
# 6. Lateral Cord & Medial Cord around Axillary Artery
# ---------------------------------------------------------------------------
aa_v = ax_a.vertices
aa_z1 = z_band_x_mean(aa_v, 1.410)
aa_z2 = z_band_x_mean(aa_v, 1.392)
aa_z3 = z_band_x_mean(aa_v, 1.372)
aa_z4 = z_band_x_mean(aa_v, 1.350)

lat_pts = snap_outside([
    aa_z1 + np.array([-0.009, -0.006, 0.004]),
    aa_z2 + np.array([-0.010, -0.007, 0.0]),
    aa_z3 + np.array([-0.009, -0.007, 0.0]),
    aa_z4 + np.array([-0.008, -0.006, -0.004]),
], ax_a, 0.0048)
med_pts = snap_outside([
    aa_z1 + np.array([0.006, 0.007, 0.002]),
    aa_z2 + np.array([0.007, 0.008, 0.0]),
    aa_z3 + np.array([0.008, 0.007, 0.0]),
    aa_z4 + np.array([0.009, 0.005, -0.004]),
], ax_a, 0.0048)
v_lc, f_lc = tube(lat_pts, 0.0021)
v_mc, f_mc = tube(med_pts, 0.0021)
add_mesh('bp_lat_cord', 'Lateral cord', 'nerve', v_lc, f_lc)
add_mesh('bp_med_cord', 'Medial cord', 'nerve', v_mc, f_mc)

# ---------------------------------------------------------------------------
# 7. Phrenic Nerve & Superficial Cervical Plexus
# ---------------------------------------------------------------------------
ph_pts = []
for frac, zv in [(0.0, 1.490), (0.33, 1.468), (0.66, 1.445), (1.0, 1.418)]:
    sub = sa.vertices[np.abs(sa.vertices[:, 2] - zv) < 0.008]
    if not len(sub):
        sub = sa.vertices
    y_front = np.quantile(sub[:, 1], 0.08) - 0.0013
    x_pos = np.quantile(sub[:, 0], 0.35 + 0.45 * frac)
    ph_pts.append([x_pos, y_front, zv])
v_ph, f_ph = tube(snap_outside(ph_pts, sa, 0.0012), 0.0010)
add_mesh('phrenic_n', 'Phrenic nerve', 'nerve', v_ph, f_ph)

scm_v = scm.vertices
def _scm_pt(zv, qx=0.14, qy=0.72, dx=0.0005, dy=0.0):
    sub = scm_v[np.abs(scm_v[:, 2] - zv) < 0.008]
    if not len(sub):
        sub = scm_v
    return np.array([float(np.quantile(sub[:, 0], qx)) + dx, float(np.quantile(sub[:, 1], qy)) + dy, zv], dtype=np.float64)

p_erb0 = _scm_pt(1.474, qx=0.22, qy=0.78, dx=0.0018, dy=0.0008)
p_erb  = _scm_pt(1.478, qx=0.14, qy=0.72, dx=-0.0004, dy=0.0)
# Twig 1: Great auricular ascending cranially along posterior SCM border
twig_ga = [p_erb0, p_erb, _scm_pt(1.490, qx=0.12, qy=0.68, dx=-0.0006), _scm_pt(1.504, qx=0.12, qy=0.62, dx=-0.0008)]
# Twig 2: Transverse cervical curving anteriorly around SCM border deep to investing fascia
twig_tc = [p_erb0, p_erb, _scm_pt(1.474, qx=0.18, qy=0.45, dx=-0.0012, dy=-0.0010), _scm_pt(1.471, qx=0.35, qy=0.22, dx=-0.0005, dy=-0.0016)]
# Twig 3: Supraclavicular trunk descending caudally behind SCM
twig_sc = [p_erb0, p_erb, _scm_pt(1.466, qx=0.12, qy=0.76, dx=-0.0008, dy=0.0008), _scm_pt(1.454, qx=0.10, qy=0.80, dx=-0.0010, dy=0.0015)]

import manifold3d  # noqa: E402
scp_mf = None
for tw_pts in (twig_ga, twig_tc, twig_sc):
    vt, ft = tube(tw_pts, 0.00085, seg=14)
    mf = manifold3d.Manifold(manifold3d.Mesh(vert_properties=np.asarray(vt, np.float32), tri_verts=np.asarray(ft, np.uint32)))
    scp_mf = mf if scp_mf is None else (scp_mf + mf)
scp_mesh_out = scp_mf.to_mesh()
v_scp = np.asarray(scp_mesh_out.vert_properties[:, :3], dtype=np.float64)
f_scp = np.asarray(scp_mesh_out.tri_verts, dtype=np.int64)
add_mesh('scp_n', 'Superficial cervical plexus', 'nerve', v_scp, f_scp)

# ---------------------------------------------------------------------------
# 8. Smooth Watertight Prevertebral Fascia Sheet (thin 0.65 mm, strictly posterior to carotid sheath)
# ---------------------------------------------------------------------------
zs_pf = np.linspace(1.420, 1.510, 28)
ugrid = np.linspace(0.0, 1.0, 24)
pv_V = []
sheath_v = np.vstack([cca.vertices, m_ijv.vertices, m_th.vertices])
for zv in zs_pf:
    sub = np.vstack([sa.vertices, sm.vertices])
    sub = sub[np.abs(sub[:, 2] - zv) < 0.006]
    if len(sub) < 10:
        sub = sa.vertices
    sh_z = sheath_v[np.abs(sheath_v[:, 2] - zv) < 0.006]
    x_lo = sub[:, 0].min() - 0.002
    x_hi = min(sub[:, 0].max() + 0.001, -0.024)
    row = []
    for u in ugrid:
        xq = x_hi + u * (x_lo - x_hi)
        near = sub[np.abs(sub[:, 0] - xq) < 0.0038]
        if not len(near):
            near = sub[np.argsort(np.abs(sub[:, 0] - xq))[:16]]
        yq = float(np.quantile(near[:, 1], 0.05)) - 0.0004
        # Never intrude anterior to (-y) the posterior wall of CCA, IJV, or Thyroid
        if len(sh_z):
            near_sh = sh_z[np.abs(sh_z[:, 0] - xq) < 0.005]
            if len(near_sh):
                yq = max(yq, float(near_sh[:, 1].max()) + 0.0009)
        row.append([xq, yq, zv])
    pv_V.append(row)
pv_V = np.array(pv_V, dtype=np.float64)
pv_V[:, :, 1] = ndimage.gaussian_filter(pv_V[:, :, 1], sigma=0.9)
nr, nc = pv_V.shape[0], pv_V.shape[1]
top_v = pv_V.reshape(-1, 3)
bot_v = top_v + np.array([0.0, 0.00050, 0.0])
all_v = np.vstack([top_v, bot_v])
off = nr * nc
pf_F = []
for i in range(nr - 1):
    for j in range(nc - 1):
        a0, a1, a2, a3 = i * nc + j, i * nc + j + 1, (i + 1) * nc + j, (i + 1) * nc + j + 1
        pf_F += [[a0, a2, a1], [a1, a2, a3]]
        b0, b1, b2, b3 = a0 + off, a1 + off, a2 + off, a3 + off
        pf_F += [[b0, b1, b2], [b1, b3, b2]]
for i in range(nr - 1):
    for j in (0, nc - 1):
        a0, a2 = i * nc + j, (i + 1) * nc + j
        b0, b2 = a0 + off, a2 + off
        if j == 0:
            pf_F += [[a0, b0, a2], [a2, b0, b2]]
        else:
            pf_F += [[a0, a2, b0], [a2, b2, b0]]
for j in range(nc - 1):
    for i in (0, nr - 1):
        a0, a1 = i * nc + j, i * nc + j + 1
        b0, b1 = a0 + off, a1 + off
        if i == 0:
            pf_F += [[a0, a1, b0], [a1, b1, b0]]
        else:
            pf_F += [[a0, b0, a1], [a1, b0, b1]]
mpv = trimesh.Trimesh(all_v, np.array(pf_F, dtype=np.int32), process=True)
trimesh.smoothing.filter_taubin(mpv, lamb=0.45, nu=-0.48, iterations=5)
add_mesh('prevert_fascia', 'Prevertebral fascia', 'fascia', np.asarray(mpv.vertices), np.asarray(mpv.faces))

np.savez_compressed(os.path.join(CACHE, 'neck_bp_authored.npz'), **OUT)
with open(os.path.join(CACHE, 'neck_bp_authored.json'), 'w') as fp:
    json.dump({'structures': S}, fp, indent=1)
print(f'AUTHORED {len(S)} neck/BP structures -> .cache/neck_bp_authored.npz')
