"""Stage 1b: author & upgrade anatomical structures for Neck / BP / Shoulder.

python3 pipeline/author_neck_bp.py

Authors & upgrades (100% strictly welded-manifold watertight, variable-calibre Bishop+PCHIP swept tubes):
  * lung_sup, lung_mid (watertight closed lung lobes)
  * parietal_pleura (watertight 0.65 mm pleural dome strictly over thoracic apex)
  * trachea (watertight closed D-shaped tracheal air column)
  * thyroid_gland (paratracheal lobes + C6-C7 tracheal isthmus abutting CCA)
  * ijv, ln_ijv (elliptical IJV + jugular chain lymph nodes)
  * bp_c5, bp_c6, bp_c7, bp_c8, bp_t1 (stacked interscalene / lower roots)
  * bp_ant_div_sup/mid/inf, bp_post_div_sup/mid/inf (continuous division continuations)
  * bp_lat_cord, bp_post_cord, bp_med_cord (costoclavicular cluster lateral to axillary_a deep to subclavius + clavipect_fascia)
  * mcn, median_n, ulnar_n, radial_n, axillary_n + collateral BP branches (seamless <1.0 mm proximal junctions)
  * rec_laryngeal_n, phrenic_n, scp_n, prevert_fascia (distinct non-BP cervical tracks)
"""
import json
import os
import sys
import numpy as np
import trimesh
from scipy import ndimage
from skimage import measure
import manifold3d

PIPE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, PIPE_DIR)
from config import CACHE_DIR  # noqa: E402
from nerve_profiles import NerveProfile, build_variable_tube, sweep_variable_elliptical_tube  # noqa: E402
from process_neck_bp import clean_manifold_components, is_strictly_manifold_watertight, repair_mesh, simplify_cap_watertight  # noqa: E402
from sheet_utils import extract_submesh_and_extrude  # noqa: E402

CACHE = str(CACHE_DIR)
raw = np.load(os.path.join(CACHE, 'neck_bp_raw.npz'))
meta = json.load(open(os.path.join(CACHE, 'neck_bp_raw.json')))


def get_mesh(sid):
    return trimesh.Trimesh(raw[f'{sid}__V'].astype(np.float64), raw[f'{sid}__F'], process=True, validate=False)


def simplify_watertight(m, target_tris, sid='', cat='muscle'):
    """Decimate while guaranteeing a strictly welded-manifold watertight mesh."""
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
    repair_mesh(m)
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


def snap_interior_only(pts, mesh_obj, clearance):
    """Snap interior waypoints outside mesh_obj while preserving exact proximal/distal junction endpoints."""
    q = np.asarray(pts, dtype=np.float64).copy()
    if len(q) <= 2:
        return q
    q[1:-1] = snap_outside(q[1:-1], mesh_obj, clearance)
    return q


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
    """Watertight swept elliptical tube with Bishop frames + PCHIP taper (used for vessels and legacy callers)."""
    rx1 = rx0 if rx1 is None else rx1
    ry1 = ry0 if ry1 is None else ry1
    pts = np.asarray(P, dtype=np.float64)
    n = len(pts)
    u = np.linspace(0.0, 1.0, n)
    prof = NerveProfile(
        structureId='tube',
        waypoints=pts,
        semiMajorM=rx0 + (rx1 - rx0) * u,
        semiMinorM=ry0 + (ry1 - ry0) * u,
        rollRad=np.zeros(n),
        refNormal=tuple(float(v) for v in major_axis),
    )
    V, F, _ = sweep_variable_elliptical_tube(prof, ds=0.00075, n_seg=seg, min_samples=16)
    return V, F


S = []
OUT = {}
PROFILES = {}
AUTHORED_CURVES = {}


def _record_curve(sid, cat, pts_list, a_list, b_list, source='reviewed_clinical_profile'):
    splines = []
    for sp_i, (pts, a_arr, b_arr) in enumerate(zip(pts_list, a_list, b_list)):
        pts_a = np.asarray(pts, dtype=np.float64)
        n = len(pts_a)
        aa = np.full(n, float(a_arr), dtype=np.float64) if np.ndim(a_arr) == 0 else np.asarray(a_arr, dtype=np.float64)
        bb = np.full(n, float(b_arr), dtype=np.float64) if np.ndim(b_arr) == 0 else np.asarray(b_arr, dtype=np.float64)
        rr = np.sqrt(np.maximum(aa * bb, 1e-12))
        splines.append({
            'splineIndex': sp_i,
            'pointsMasterMm': [[round(float(v) * 1000.0, 4) for v in p] for p in pts_a],
            'radiiMm': [round(float(r) * 1000.0, 4) for r in rr],
            'semiMajorMm': [round(float(x) * 1000.0, 4) for x in aa],
            'semiMinorMm': [round(float(x) * 1000.0, 4) for x in bb],
        })
    AUTHORED_CURVES[sid] = {
        'id': sid,
        'category': cat,
        'reviewedCalibreSource': source,
        'splines': splines,
    }


def add_mesh(sid, name, cat, V, F, note=''):
    m = trimesh.Trimesh(V, F, process=True)
    repair_mesh(m)
    m = clean_manifold_components(m, keep_multi=True)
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
    print(f'  authored {sid:18s} ({cat:10s}) tris={len(F2):6d} wt={is_strictly_manifold_watertight(m)}')


def add_variable_nerve(sid, name, pts, semi_major, semi_minor, roll_rad=0.0, ref_normal=(0.0, -1.0, 0.0), n_seg=18, ds=0.0007, note=''):
    V, F, summary = build_variable_tube(
        sid, pts, semi_major, semi_minor, roll_rad=roll_rad,
        ref_normal=ref_normal, ds=ds, n_seg=n_seg,
    )
    PROFILES[sid] = summary
    _record_curve(sid, 'nerve', [pts], [semi_major], [semi_minor])
    add_mesh(sid, name, 'nerve', V, F, note=note)
    return trimesh.Trimesh(V, F, process=False)


def union_or_concat(parts, keep_multi=True):
    """Combine clean closed manifold shells without creating welded pinches."""
    clean_parts = []
    for p in parts:
        pm = clean_manifold_components(p, keep_multi=keep_multi)
        if len(pm.faces) >= 4:
            clean_parts.append(pm)
    if not clean_parts:
        raise RuntimeError('union_or_concat: empty parts')
    if len(clean_parts) == 1:
        return clean_parts[0]
    mfs = []
    for p in clean_parts:
        mm = manifold3d.Manifold(manifold3d.Mesh(np.asarray(p.vertices, np.float32), np.asarray(p.faces, np.uint32)))
        if mm.status() == manifold3d.Error.NoError and mm.num_tri() >= 4:
            mfs.append(mm)
    if len(mfs) == len(clean_parts):
        try:
            comb = manifold3d.Manifold.batch_boolean(mfs, manifold3d.OpType.Add)
            if comb.status() == manifold3d.Error.NoError and comb.num_tri() >= 4:
                om = comb.to_mesh()
                res = trimesh.Trimesh(om.vert_properties[:, :3], om.tri_verts, process=False)
                if res.volume < 0:
                    res.faces = res.faces[:, ::-1].copy()
                if is_strictly_manifold_watertight(res):
                    return res
        except Exception:
            pass
    return trimesh.util.concatenate(clean_parts)


def slice_keep_distal(mesh_obj, plane_normal, plane_origin):
    """Slice Z-Anatomy nerve mesh cleanly with cap=True and repair if needed."""
    m = mesh_obj.copy()
    repair_mesh(m)
    m = clean_manifold_components(m, keep_multi=True)
    try:
        ms = trimesh.intersections.slice_mesh_plane(m, plane_normal, plane_origin, cap=m.is_watertight)
        if len(ms.faces) >= 12:
            repair_mesh(ms)
            ms = clean_manifold_components(ms, keep_multi=True)
            if is_strictly_manifold_watertight(ms):
                return ms
    except Exception:
        pass
    return m


def join_nerve_continuations(sid, name, base_mesh, branch_specs, slice_plane=None, target_tris=2400, note=''):
    """Combine trimmed Z-Anatomy distal nerve with Bishop+PCHIP variable-calibre proximal continuations."""
    base = slice_keep_distal(base_mesh, slice_plane[0], slice_plane[1]) if slice_plane is not None else clean_manifold_components(base_mesh, keep_multi=True)
    parts = [base]
    prof_list = []
    for idx_b, (pts, a_arr, b_arr, roll_arr, ref_n) in enumerate(branch_specs):
        Vb, Fb, summ = build_variable_tube(
            f'{sid}__br{idx_b}', pts, a_arr, b_arr, roll_rad=roll_arr,
            ref_normal=ref_n, ds=0.00075, n_seg=16,
        )
        parts.append(trimesh.Trimesh(Vb, Fb, process=False))
        prof_list.append(summ)
    if prof_list:
        PROFILES[sid] = dict(prof_list[0])
        if len(prof_list) > 1:
            PROFILES[sid]['branches'] = [dict(p) for p in prof_list]
        _record_curve(
            sid, 'nerve',
            [sp[0] for sp in branch_specs],
            [sp[1] for sp in branch_specs],
            [sp[2] for sp in branch_specs],
        )
    comb = union_or_concat(parts, keep_multi=True)
    if len(comb.faces) > int(target_tris * 1.25):
        Vc, Fc = simplify_cap_watertight(
            np.asarray(comb.vertices, np.float64), np.asarray(comb.faces, np.int64),
            target_tris, require_wt=True, cat='nerve', allow_remesh=False, sid=sid,
        )
        comb = trimesh.Trimesh(Vc, Fc, process=False)
    add_mesh(sid, name, 'nerve', np.asarray(comb.vertices), np.asarray(comb.faces), note=note)
    return comb


def rasterize_surface(mesh_obj, lo, shape, h, n_samples=220000):
    pts, _ = trimesh.sample.sample_surface(mesh_obj, n_samples, seed=3)
    pts = np.vstack([pts, np.asarray(mesh_obj.vertices)])
    ijk = np.floor((pts - lo) / h).astype(int)
    ok = np.all((ijk >= 0) & (ijk < np.asarray(shape)), axis=1)
    g = np.zeros(shape, dtype=bool)
    g[tuple(ijk[ok].T)] = True
    return g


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
# 2. Watertight Closed Tracheal Air Column (trachea)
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
    sl_c = ndimage.binary_closing(sl, structure=st2d, iterations=6)
    sl_f = ndimage.binary_fill_holes(sl_c)
    g_tr_solid[:, :, kz] = ndimage.binary_erosion(sl_f, iterations=1) | sl
g_tr_solid = ndimage.binary_closing(g_tr_solid, iterations=3)
for kz in range(sh_tr[2]):
    g_tr_solid[:, :, kz] = ndimage.binary_fill_holes(g_tr_solid[:, :, kz])
g_tr_solid[:, :, :2] = False
g_tr_solid[:, :, -2:] = False
m_tr = mask_to_watertight_mesh(g_tr_solid, lo_tr, h_tr, sigma=1.05, taubin_iters=5, target_tris=4500, sid='trachea', cat='airway')
add_mesh('trachea', 'Trachea', 'airway', np.asarray(m_tr.vertices), np.asarray(m_tr.faces))

# ---------------------------------------------------------------------------
# 3. Anatomically Complete Thyroid Gland
# ---------------------------------------------------------------------------
th_raw = get_mesh('thyroid_gland')
h_th = 0.0008
lo_th = np.array([-0.036, -0.040, 1.422])
hi_th = np.array([0.036, 0.012, 1.490])
sh_th = tuple(np.ceil((hi_th - lo_th) / h_th).astype(int) + 1)

xs = lo_th[0] + (np.arange(sh_th[0]) + 0.5) * h_th
ys = lo_th[1] + (np.arange(sh_th[1]) + 0.5) * h_th
zs = lo_th[2] + (np.arange(sh_th[2]) + 0.5) * h_th
X, Y, Z = np.meshgrid(xs, ys, zs, indexing='ij')

g_th_orig = rasterize_surface(th_raw, lo_th, sh_th, h_th, 160000)
g_th_orig = ndimage.binary_closing(g_th_orig, iterations=2)
for kz in range(sh_th[2]):
    g_th_orig[:, :, kz] = ndimage.binary_fill_holes(g_th_orig[:, :, kz])

t_z = np.clip((Z - 1.427) / (1.474 - 1.427), 0.0, 1.0)
xc_lobe = 0.0148 + 0.0038 * t_z
yc_lobe = -0.0135 + 0.0020 * t_z
rx_lobe = 0.0072 + 0.0010 * np.sin(np.pi * t_z)
ry_lobe = 0.0086 + 0.0016 * np.sin(np.pi * t_z)
right_lobe = (((X + xc_lobe) / rx_lobe) ** 2 + ((Y - yc_lobe) / ry_lobe) ** 2 <= 1.0) & (Z >= 1.427) & (Z <= 1.476)
left_lobe = (((X - xc_lobe) / rx_lobe) ** 2 + ((Y - yc_lobe) / ry_lobe) ** 2 <= 1.0) & (Z >= 1.427) & (Z <= 1.476)
yc_isth = -0.0182
isthmus = (np.abs(X) <= 0.0145) & (((Y - yc_isth) / 0.0026) ** 2 + ((Z - 1.4455) / 0.0085) ** 2 <= 1.0)
g_th = g_th_orig | right_lobe | left_lobe | isthmus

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
# 4. Anatomical Elliptical IJV & Jugular Chain Lymph Nodes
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
    w_neck = float(np.clip(1.0 - abs(zv - 1.462) / 0.055, 0.0, 1.0))
    sub_a = cca_v[np.abs(cca_v[:, 2] - zv) < 0.007]
    if len(sub_a) and w_neck > 0.0:
        ca_c = sub_a.mean(0)
        target_xy = np.array([ca_c[0] - 0.0086, ca_c[1] - 0.0056])
        c_pt[:2] = (1.0 - 0.72 * w_neck) * c_pt[:2] + (0.72 * w_neck) * target_xy
    c_pt[2] = zv
    ijv_pts.append(c_pt)

v_ijv, f_ijv = elliptical_tube(
    ijv_pts, rx0=0.0068, ry0=0.0044, rx1=0.0054, ry1=0.0038,
    major_axis=(0.92, -0.39, 0.0), seg=24,
)
m_ijv = trimesh.Trimesh(v_ijv, f_ijv, process=True)
cpts_ca, dists_ca, _ = trimesh.proximity.closest_point(cca, m_ijv.vertices)
inside_ca = cca.contains(m_ijv.vertices) if cca.is_watertight else np.zeros(len(m_ijv.vertices), dtype=bool)
need_push = inside_ca | (dists_ca < 0.0009)
if np.any(need_push):
    vv = m_ijv.vertices.copy()
    for idx_v in np.where(need_push)[0]:
        dv = vv[idx_v] - cpts_ca[idx_v]
        if inside_ca[idx_v] or np.linalg.norm(dv) < 1e-6:
            dv = vv[idx_v] - np.array([cpts_ca[idx_v][0], cpts_ca[idx_v][1], vv[idx_v][2]])
        nrm = np.linalg.norm(dv) + 1e-9
        vv[idx_v] = cpts_ca[idx_v] + (dv / nrm) * 0.0010
    m_ijv = trimesh.Trimesh(vv, m_ijv.faces, process=True)
    trimesh.smoothing.filter_taubin(m_ijv, lamb=0.45, nu=-0.48, iterations=4)
_record_curve('ijv', 'vein', [ijv_pts], [np.linspace(0.0068, 0.0054, len(ijv_pts))], [np.linspace(0.0044, 0.0038, len(ijv_pts))])
add_mesh('ijv', 'Internal jugular vein', 'vein', np.asarray(m_ijv.vertices), np.asarray(m_ijv.faces))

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
    ang = -0.38
    rot = np.array([[np.cos(ang), -np.sin(ang), 0], [np.sin(ang), np.cos(ang), 0], [0, 0, 1]])
    sp.vertices = sp.vertices @ rot.T + np.array([c_ijv[0] + dx_ln, c_ijv[1] + dy_ln, z_ln])
    ln_meshes.append(sp)
m_ln_ijv = union_or_concat(ln_meshes, keep_multi=True)
add_mesh('ln_ijv', 'Cervical lymph node', 'node', np.asarray(m_ln_ijv.vertices), np.asarray(m_ln_ijv.faces))

# ---------------------------------------------------------------------------
# 5. Brachial Plexus Roots (C5-T1), Trunks, Divisions, Costoclavicular Cords & Terminal Continuations
# ---------------------------------------------------------------------------
sa = get_mesh('scalenus_ant')
sm = get_mesh('scalenus_med')
sup_tr = get_mesh('bp_sup_trunk')
mid_tr = get_mesh('bp_mid_trunk')
inf_tr = get_mesh('bp_inf_trunk')
rib1_m = get_mesh('rib1')
rib2_m = get_mesh('rib2')
clav_m = get_mesh('clavicle')
subcl_m = get_mesh('subclavius')
subcl_a = get_mesh('subclavian_a')
ax_a = get_mesh('axillary_a')
ax_v = get_mesh('axillary_v')

st_top = sup_tr.vertices[np.argmax(sup_tr.vertices[:, 2])]
mt_top = mid_tr.vertices[np.argmax(mid_tr.vertices[:, 2])]
it_top = inf_tr.vertices[np.argmax(inf_tr.vertices[:, 2])]

# Z-Anatomy exact distal trunk junction anchors
SUP_TRUNK_END = np.array([-0.0876, 0.0274, 1.4184], dtype=np.float64)
MID_TRUNK_END = np.array([-0.0841, 0.0233, 1.4193], dtype=np.float64)
INF_TRUNK_END = np.array([-0.0834, 0.0163, 1.4167], dtype=np.float64)

p_c5 = np.array([
    [-0.0230, 0.0090, 1.4880],
    [-0.0315, 0.0040, 1.4720],
    [-0.0388, 0.0010, 1.4610],
    [-0.0470, 0.0055, 1.4580],
    [-0.0542, 0.0130, 1.4533],
], dtype=np.float64)
p_c6 = np.array([
    [-0.0240, 0.0120, 1.4740],
    [-0.0305, 0.0070, 1.4670],
    [-0.0363, 0.0032, 1.4600],
    [-0.0455, 0.0085, 1.4565],
    [-0.0542, 0.0130, 1.4533],
], dtype=np.float64)
p_c7 = np.array([
    [-0.0250, 0.0150, 1.4640],
    [-0.0290, 0.0100, 1.4620],
    [-0.0334, 0.0060, 1.4588],
    [-0.0440, 0.0135, 1.4525],
    [-0.0522, 0.0258, 1.4418],
], dtype=np.float64)
p_c8 = snap_interior_only(snap_interior_only([
    [-0.0255, 0.0170, 1.4480],
    [-0.0355, 0.0135, 1.4445],
    [-0.0460, 0.0130, 1.4405],
    [-0.0552, 0.0132, 1.4358],
], rib1_m, 0.0022), subcl_a, 0.0035)
p_t1 = snap_interior_only(snap_interior_only([
    [-0.0235, 0.0215, 1.4285],
    [-0.0350, 0.0180, 1.4350],
    [-0.0465, 0.0155, 1.4370],
    [-0.0552, 0.0132, 1.4358],
], rib1_m, 0.0026), subcl_a, 0.0035)

add_variable_nerve('bp_c5', 'C5 nerve root', p_c5, [0.00145, 0.00155, 0.00160, 0.00170, 0.00190], [0.00125, 0.00135, 0.00138, 0.00145, 0.00160], ref_normal=(0.9, -0.4, 0.0))
add_variable_nerve('bp_c6', 'C6 nerve root', p_c6, [0.00150, 0.00160, 0.00165, 0.00175, 0.00195], [0.00130, 0.00140, 0.00142, 0.00150, 0.00165], ref_normal=(0.9, -0.4, 0.0))
add_variable_nerve('bp_c7', 'C7 nerve root', p_c7, [0.00150, 0.00162, 0.00170, 0.00185, 0.00205], [0.00132, 0.00142, 0.00148, 0.00158, 0.00172], ref_normal=(0.9, -0.4, 0.0))
add_variable_nerve('bp_c8', 'C8 nerve root', p_c8, [0.00170, 0.00190, 0.00200, 0.00210], [0.00145, 0.00160, 0.00165, 0.00175], ref_normal=(0.9, -0.4, 0.0))
add_variable_nerve('bp_t1', 'T1 nerve root', p_t1, [0.00160, 0.00180, 0.00195, 0.00205], [0.00140, 0.00155, 0.00160, 0.00170], ref_normal=(0.9, -0.4, 0.0))

# Costoclavicular space cord cluster & retropectoral divergence around axillary_a
# Immediately caudal to clavicle/subclavius, deep to clavipect_fascia, lateral to axillary_a above rib2/pleura
P_LC0 = np.array([-0.1005, 0.0025, 1.4020], dtype=np.float64)
P_PC0 = np.array([-0.1018, 0.0088, 1.4032], dtype=np.float64)
P_MC0 = np.array([-0.0975, 0.0098, 1.3970], dtype=np.float64)

P_LC_END = np.array([-0.1445, 0.0040, 1.3610], dtype=np.float64)
P_PC_END = np.array([-0.1375, 0.0225, 1.3680], dtype=np.float64)
P_MC_END = np.array([-0.1390, 0.0072, 1.3592], dtype=np.float64)

lat_cord_pts = np.array([
    P_LC0,
    [-0.1068, 0.0014, 1.3992],
    [-0.1140, 0.0012, 1.3932],
    [-0.1230, 0.0016, 1.3845],
    [-0.1338, 0.0026, 1.3735],
    P_LC_END,
], dtype=np.float64)
post_cord_pts = np.array([
    P_PC0,
    [-0.1078, 0.0092, 1.4002],
    [-0.1152, 0.0112, 1.3940],
    [-0.1235, 0.0155, 1.3852],
    [-0.1312, 0.0205, 1.3760],
    P_PC_END,
], dtype=np.float64)
med_cord_pts = np.array([
    P_MC0,
    [-0.1045, 0.0105, 1.3945],
    [-0.1128, 0.0112, 1.3880],
    [-0.1222, 0.0110, 1.3790],
    [-0.1315, 0.0092, 1.3685],
    P_MC_END,
], dtype=np.float64)

# Keep >= 1.2 mm wall clearance from axillary artery, rib1, rib2, and subclavius without displacing endpoints
for arr_ref in (lat_cord_pts, post_cord_pts, med_cord_pts):
    arr_ref[1:-1] = snap_outside(arr_ref[1:-1], ax_a, 0.0030)
    arr_ref[1:-1] = snap_outside(arr_ref[1:-1], rib2_m, 0.0024)
    arr_ref[1:-1] = snap_outside(arr_ref[1:-1], subcl_m, 0.0026)

add_variable_nerve(
    'bp_lat_cord', 'Lateral cord', lat_cord_pts,
    [0.0022, 0.0022, 0.0021, 0.0020, 0.0019, 0.0018],
    [0.0016, 0.0016, 0.00155, 0.0015, 0.00145, 0.0014],
    roll_rad=[0.0, 0.1, 0.15, 0.1, 0.05, 0.0],
    note='Costoclavicular lateral cord lateral-anterior to axillary artery deep to subclavius & clavipectoral fascia.',
)
add_variable_nerve(
    'bp_post_cord', 'Posterior cord', post_cord_pts,
    [0.0022, 0.0022, 0.0021, 0.0021, 0.0020, 0.00195],
    [0.0017, 0.00165, 0.0016, 0.0016, 0.00155, 0.0015],
    roll_rad=[0.0, 0.05, 0.12, 0.15, 0.1, 0.0],
    note='Costoclavicular posterior cord clustered posterolateral to axillary artery before sweeping posterior under pec minor.',
)
add_variable_nerve(
    'bp_med_cord', 'Medial cord', med_cord_pts,
    [0.0021, 0.00205, 0.0020, 0.00195, 0.00185, 0.0018],
    [0.0016, 0.00155, 0.0015, 0.00148, 0.00142, 0.00138],
    roll_rad=[0.0, -0.08, -0.12, -0.1, -0.05, 0.0],
    note='Costoclavicular medial cord clustered posterior-inferior in lateral artery cluster before sweeping medial under pec minor.',
)

# All 6 BP Divisions smoothly reconstructed from Z-Anatomy trunk endpoints to costoclavicular cord junctions
div_specs = [
    ('bp_ant_div_sup', 'Ant. division (sup. trunk)',
     [SUP_TRUNK_END, [-0.0920, 0.0175, 1.4128], [-0.0965, 0.0085, 1.4068], P_LC0],
     [0.0017, 0.0016, 0.00155, 0.0016], [0.0014, 0.00135, 0.0013, 0.00135]),
    ('bp_ant_div_mid', 'Ant. division (mid. trunk)',
     [MID_TRUNK_END, [-0.0902, 0.0145, 1.4125], [-0.0955, 0.0075, 1.4068], P_LC0],
     [0.0017, 0.0016, 0.00155, 0.0016], [0.0014, 0.00135, 0.0013, 0.00135]),
    ('bp_ant_div_inf', 'Ant. division (inf. trunk)',
     [INF_TRUNK_END, [-0.0885, 0.0142, 1.4100], [-0.0932, 0.0120, 1.4032], P_MC0],
     [0.0017, 0.0016, 0.00155, 0.0016], [0.0014, 0.00135, 0.0013, 0.00135]),
    ('bp_post_div_sup', 'Post. division (sup. trunk)',
     [SUP_TRUNK_END, [-0.0930, 0.0205, 1.4130], [-0.0978, 0.0138, 1.4078], P_PC0],
     [0.0017, 0.0016, 0.00155, 0.0016], [0.0014, 0.00135, 0.0013, 0.00135]),
    ('bp_post_div_mid', 'Post. division (mid. trunk)',
     [MID_TRUNK_END, [-0.0910, 0.0178, 1.4132], [-0.0968, 0.0128, 1.4080], P_PC0],
     [0.0017, 0.0016, 0.00155, 0.0016], [0.0014, 0.00135, 0.0013, 0.00135]),
    ('bp_post_div_inf', 'Post. division (inf. trunk)',
     [INF_TRUNK_END, [-0.0902, 0.0140, 1.4125], [-0.0962, 0.0112, 1.4078], P_PC0],
     [0.0017, 0.0016, 0.00155, 0.0016], [0.0014, 0.00135, 0.0013, 0.00135]),
]
for d_sid, d_name, d_pts, d_a, d_b in div_specs:
    pts_s = snap_interior_only(snap_interior_only(d_pts, subcl_a, 0.0026), ax_a, 0.0026)
    add_variable_nerve(d_sid, d_name, pts_s, d_a, d_b, note='Reconstructed continuous division segment from trunk to costoclavicular cord.')

# Terminal & Collateral BP continuations (eliminating all >1mm gaps while keeping distal courses intact)
mcn_raw = get_mesh('mcn')
join_nerve_continuations(
    'mcn', 'Musculocutaneous nerve', mcn_raw,
    [(
        [P_LC_END, [-0.1545, 0.0052, 1.3460], [-0.1650, 0.0070, 1.3290], [-0.1754, 0.0085, 1.3104], [-0.1790, 0.0095, 1.3040]],
        [0.0018, 0.00175, 0.0017, 0.00168, 0.00165],
        [0.0015, 0.00145, 0.0014, 0.00138, 0.00135],
        0.0, (0.0, -1.0, 0.0),
    )],
    slice_plane=None,
    target_tris=2400,
    note='Reconstructed proximal anatomical course from lateral cord through coracobrachialis into Z-Anatomy MCN.',
)

med_raw = get_mesh('median_n')
join_nerve_continuations(
    'median_n', 'Median nerve', med_raw,
    [
        # Lateral root from bp_lat_cord
        (
            [P_LC_END, [-0.1495, 0.0052, 1.3568], [-0.1545, 0.0072, 1.3528], [-0.1590, 0.0090, 1.3485]],
            [0.0018, 0.00175, 0.0018, 0.0020],
            [0.0014, 0.0014, 0.0015, 0.0016],
            0.0, (0.0, -1.0, 0.0),
        ),
        # Medial root from bp_med_cord curving anteriorly around axillary_a
        (
            [P_MC_END, [-0.1455, 0.0042, 1.3568], [-0.1525, 0.0056, 1.3536], [-0.1574, 0.0083, 1.3516]],
            [0.00175, 0.0017, 0.00175, 0.0019],
            [0.0014, 0.00138, 0.00142, 0.00155],
            0.0, (0.0, -1.0, 0.0),
        ),
    ],
    slice_plane=([0.0, 0.0, -1.0], [0.0, 0.0, 1.356]),
    target_tris=2800,
)

ulnar_raw = get_mesh('ulnar_n')
join_nerve_continuations(
    'ulnar_n', 'Ulnar nerve', ulnar_raw,
    [(
        [P_MC_END, [-0.1425, 0.0072, 1.3565], [-0.1475, 0.0085, 1.3500]],
        [0.0018, 0.00185, 0.0019], [0.00145, 0.0015, 0.00155], 0.0, (0.0, -1.0, 0.0),
    )],
    slice_plane=([0.0, 0.0, -1.0], [0.0, 0.0, 1.358]),
    target_tris=2600,
)

rad_raw = get_mesh('radial_n')
join_nerve_continuations(
    'radial_n', 'Radial nerve', rad_raw,
    [(
        [P_PC_END, [-0.1408, 0.0238, 1.3605], [-0.1445, 0.0252, 1.3525]],
        [0.00195, 0.0020, 0.0021], [0.00155, 0.0016, 0.00165], 0.0, (0.0, -1.0, 0.0),
    )],
    slice_plane=([0.0, 0.0, -1.0], [0.0, 0.0, 1.356]),
    target_tris=2600,
)

axn_raw = get_mesh('axillary_n')
join_nerve_continuations(
    'axillary_n', 'Axillary nerve', axn_raw,
    [(
        [P_PC_END, [-0.1415, 0.0236, 1.3642], [-0.1465, 0.0255, 1.3590]],
        [0.00175, 0.0017, 0.00165], [0.00145, 0.0014, 0.00135], 0.0, (0.0, -1.0, 0.0),
    )],
    slice_plane=([-1.0, 0.0, 0.0], [-0.143, 0.0, 0.0]),
    target_tris=2000,
)

# Collateral BP branches
dsn_raw = get_mesh('dorsal_scap_n')
join_nerve_continuations(
    'dorsal_scap_n', 'Dorsal scapular nerve', dsn_raw,
    [(
        [[-0.0295, 0.0052, 1.4755], [-0.0278, 0.0085, 1.4795], [-0.0265, 0.0120, 1.4833]],
        [0.0011, 0.00105, 0.0010], [0.0009, 0.00088, 0.00085], 0.0, (0.0, -1.0, 0.0),
    )],
    target_tris=1800,
)

ltn_raw = get_mesh('long_thor_n')
join_nerve_continuations(
    'long_thor_n', 'Long thoracic nerve', ltn_raw,
    [
        # C5 rootlet bridge
        (
            [[-0.0315, 0.0040, 1.4720], [-0.0292, 0.0082, 1.4780], [-0.0276, 0.0121, 1.4831]],
            [0.0011, 0.00105, 0.0010], [0.0009, 0.00088, 0.00085], 0.0, (0.0, -1.0, 0.0),
        ),
        # C6 rootlet bridge
        (
            [[-0.0305, 0.0070, 1.4670], [-0.0275, 0.0125, 1.4685], [-0.0330, 0.0225, 1.4685]],
            [0.00105, 0.0010, 0.0010], [0.00088, 0.00085, 0.00085], 0.0, (0.0, -1.0, 0.0),
        ),
        # C7 rootlet bridge to descending trunk
        (
            [[-0.0334, 0.0060, 1.4588], [-0.0365, 0.0155, 1.4555], [-0.0410, 0.0260, 1.4505]],
            [0.00105, 0.0010, 0.0010], [0.00088, 0.00085, 0.00085], 0.0, (0.0, -1.0, 0.0),
        ),
    ],
    target_tris=3200,
)

lpn_raw = get_mesh('lat_pec_n')
join_nerve_continuations(
    'lat_pec_n', 'Lateral pectoral nerve', lpn_raw,
    [(
        [[-0.1140, 0.0012, 1.3932], [-0.1155, -0.0025, 1.3933], [-0.1172, -0.0065, 1.3936]],
        [0.0013, 0.00125, 0.0012], [0.00105, 0.0010, 0.00095], 0.0, (0.0, 0.0, 1.0),
    )],
    slice_plane=([0.0, -1.0, 0.0], [0.0, -0.004, 0.0]),
    target_tris=2600,
)

mpn_raw = get_mesh('med_pec_n')
join_nerve_continuations(
    'med_pec_n', 'Medial pectoral nerve', mpn_raw,
    [(
        [[-0.1045, 0.0105, 1.3945], [-0.0940, 0.0015, 1.3922], [-0.0835, -0.0110, 1.3898], [-0.0795, -0.0185, 1.3865]],
        [0.0012, 0.00115, 0.0011, 0.00105], [0.00095, 0.00092, 0.0009, 0.00088], 0.0, (0.0, 0.0, 1.0),
    )],
    slice_plane=([0.0, -1.0, 0.0], [0.0, -0.016, 0.0]),
    target_tris=2000,
)

mbcn_raw = get_mesh('mbcn')
join_nerve_continuations(
    'mbcn', 'Medial brachial cut. nerve', mbcn_raw,
    [(
        [[-0.1128, 0.0112, 1.3880], [-0.1175, 0.0095, 1.3805], [-0.1235, 0.0078, 1.3715]],
        [0.00115, 0.0011, 0.00105], [0.00095, 0.0009, 0.00088], 0.0, (0.0, -1.0, 0.0),
    )],
    slice_plane=([0.0, 0.0, -1.0], [0.0, 0.0, 1.374]),
    target_tris=1800,
)

mabcn_raw = get_mesh('mabcn')
join_nerve_continuations(
    'mabcn', 'Medial antebrachial cut. n.', mabcn_raw,
    [(
        [[-0.1222, 0.0110, 1.3790], [-0.1268, 0.0092, 1.3735], [-0.1325, 0.0070, 1.3655]],
        [0.0012, 0.00115, 0.0011], [0.00098, 0.00094, 0.0009], 0.0, (0.0, -1.0, 0.0),
    )],
    target_tris=1800,
)

ssn_raw = get_mesh('sup_subscap_n')
join_nerve_continuations(
    'sup_subscap_n', 'Sup. subscapular nerve', ssn_raw,
    [(
        [[-0.1152, 0.0112, 1.3940], [-0.1120, 0.0255, 1.3845], [-0.1081, 0.0496, 1.3705]],
        [0.0012, 0.00115, 0.0011], [0.00095, 0.00092, 0.0009], 0.0, (1.0, 0.0, 0.0),
    )],
    slice_plane=([0.0, 1.0, 0.0], [0.0, 0.032, 0.0]),
    target_tris=1600,
)

isn_raw = get_mesh('inf_subscap_n')
join_nerve_continuations(
    'inf_subscap_n', 'Inf. subscapular nerve', isn_raw,
    [(
        [[-0.1235, 0.0155, 1.3852], [-0.1188, 0.0280, 1.3760], [-0.1148, 0.0462, 1.3637]],
        [0.0012, 0.00115, 0.0011], [0.00095, 0.00092, 0.0009], 0.0, (1.0, 0.0, 0.0),
    )],
    slice_plane=([0.0, 1.0, 0.0], [0.0, 0.032, 0.0]),
    target_tris=1800,
)

tdn_raw = get_mesh('thoracodorsal_n')
join_nerve_continuations(
    'thoracodorsal_n', 'Thoracodorsal nerve', tdn_raw,
    [(
        [[-0.1312, 0.0205, 1.3760], [-0.1258, 0.0305, 1.3690], [-0.1204, 0.0413, 1.3610]],
        [0.00125, 0.0012, 0.00115], [0.0010, 0.00095, 0.00092], 0.0, (1.0, 0.0, 0.0),
    )],
    slice_plane=([0.0, 0.0, -1.0], [0.0, 0.0, 1.365]),
    target_tris=2200,
)

# ---------------------------------------------------------------------------
# 6. Distinct Non-BP Neck Nerves (Recurrent Laryngeal, Phrenic, Superficial Cervical Plexus)
# ---------------------------------------------------------------------------
rln_pts = []
for zr in (1.385, 1.410, 1.435, 1.452, 1.470):
    tr_z = m_tr.vertices[np.abs(m_tr.vertices[:, 2] - zr) < 0.007]
    if not len(tr_z):
        tr_z = m_tr.vertices[np.argsort(np.abs(m_tr.vertices[:, 2] - zr))[:20]]
    x_te = float(np.quantile(tr_z[:, 0], 0.06)) + 0.0010
    y_te = float(np.quantile(tr_z[:, 1], 0.90)) + 0.0018
    rln_pts.append([x_te, y_te, zr])
rln_pts = snap_outside(snap_outside(rln_pts, m_tr, 0.0015), m_th, 0.0014)
add_variable_nerve('rec_laryngeal_n', 'Recurrent laryngeal nerve', rln_pts, [0.0012, 0.00115, 0.0011, 0.00105, 0.0010], [0.00105, 0.0010, 0.00095, 0.00092, 0.00088], n_seg=14)

ph_pts = []
for frac, zv in [(0.0, 1.490), (0.33, 1.468), (0.66, 1.445), (1.0, 1.418)]:
    sub = sa.vertices[np.abs(sa.vertices[:, 2] - zv) < 0.008]
    if not len(sub):
        sub = sa.vertices
    y_front = np.quantile(sub[:, 1], 0.08) - 0.0013
    x_pos = np.quantile(sub[:, 0], 0.35 + 0.45 * frac)
    ph_pts.append([x_pos, y_front, zv])
ph_pts = snap_outside(ph_pts, sa, 0.0012)
add_variable_nerve('phrenic_n', 'Phrenic nerve', ph_pts, [0.00105, 0.0010, 0.00098, 0.00095], [0.00095, 0.00092, 0.00090, 0.00088], n_seg=16)

scm_v = scm.vertices
def _scm_pt(zv, qx=0.14, qy=0.72, dx=0.0005, dy=0.0):
    sub = scm_v[np.abs(scm_v[:, 2] - zv) < 0.008]
    if not len(sub):
        sub = scm_v
    return np.array([float(np.quantile(sub[:, 0], qx)) + dx, float(np.quantile(sub[:, 1], qy)) + dy, zv], dtype=np.float64)

p_erb0 = _scm_pt(1.474, qx=0.22, qy=0.78, dx=0.0018, dy=0.0008)
p_erb  = _scm_pt(1.478, qx=0.14, qy=0.72, dx=-0.0004, dy=0.0)
twig_ga = [p_erb0, p_erb, _scm_pt(1.490, qx=0.12, qy=0.68, dx=-0.0006), _scm_pt(1.504, qx=0.12, qy=0.62, dx=-0.0008)]
twig_tc = [p_erb0, p_erb, _scm_pt(1.474, qx=0.18, qy=0.45, dx=-0.0012, dy=-0.0010), _scm_pt(1.471, qx=0.35, qy=0.22, dx=-0.0005, dy=-0.0016)]
twig_sc = [p_erb0, p_erb, _scm_pt(1.466, qx=0.12, qy=0.76, dx=-0.0008, dy=0.0008), _scm_pt(1.454, qx=0.10, qy=0.80, dx=-0.0010, dy=0.0015)]

scp_parts = []
for idx_tw, tw_pts in enumerate((twig_ga, twig_tc, twig_sc)):
    vt, ft, summ_tw = build_variable_tube(
        f'scp_n__tw{idx_tw}', tw_pts, [0.00095, 0.00090, 0.00082, 0.00075], [0.00082, 0.00078, 0.00072, 0.00068],
        ds=0.0007, n_seg=14,
    )
    scp_parts.append(trimesh.Trimesh(vt, ft, process=False))
    if idx_tw == 0:
        PROFILES['scp_n'] = summ_tw
m_scp = union_or_concat(scp_parts, keep_multi=True)
_record_curve(
    'scp_n', 'nerve',
    [twig_ga, twig_tc, twig_sc],
    [[0.00095, 0.00090, 0.00082, 0.00075]] * 3,
    [[0.00082, 0.00078, 0.00072, 0.00068]] * 3,
)
add_mesh('scp_n', 'Superficial cervical plexus', 'nerve', np.asarray(m_scp.vertices), np.asarray(m_scp.faces))

# ---------------------------------------------------------------------------
# 7. Smooth Watertight Prevertebral Fascia Sheet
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
with open(os.path.join(CACHE, 'neck_bp_profiles.json'), 'w') as fp:
    json.dump({'profiles': PROFILES}, fp, indent=1)
with open(os.path.join(CACHE, 'neck_bp_authored_curves.json'), 'w') as fp:
    json.dump({'curves': AUTHORED_CURVES}, fp, indent=1)
print(f'AUTHORED {len(S)} neck/BP structures ({len(PROFILES)} variable-calibre profiles) -> .cache/neck_bp_authored.npz')
