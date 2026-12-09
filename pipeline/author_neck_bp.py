"""Stage 1b (venv python): author anatomical structures missing or under-resolved in Z-Anatomy for Neck / BP / Shoulder.

~/.venv-sp/bin/python pipeline/author_neck_bp.py

Authors:
  * parietal_pleura (1.0 mm solidified pleural cap hugging superior & middle lobes of right lung)
  * bp_c5, bp_c6, bp_c7 (distinct nerve roots in the interscalene groove between scalenus ant & med)
  * bp_lat_cord, bp_med_cord (lateral and medial cords clustering with bp_post_cord beside axillary a.)
  * phrenic_n (descending obliquely across the anterior belly of scalenus anterior)
  * scp_n (superficial cervical plexus emerging at C4 posterior border of SCM)
  * prevert_fascia (0.7 mm prevertebral fascial sheet carpeting the scalene muscles)
"""
import json
import os
import numpy as np
import trimesh
from scipy import ndimage
from skimage import measure
import fast_simplification

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE = os.path.join(ROOT, '.cache')

raw = np.load(os.path.join(CACHE, 'neck_bp_raw.npz'))
meta = json.load(open(os.path.join(CACHE, 'neck_bp_raw.json')))


def get_mesh(sid):
    return trimesh.Trimesh(raw[f'{sid}__V'].astype(np.float64), raw[f'{sid}__F'], process=False)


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


def tube(P, r0, r1=None, seg=14):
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
        nv = np.linalg.norm(v)
        if nv < 1e-9:
            v = np.cross(T[i], [1.0, 0, 0])
            if np.linalg.norm(v) < 1e-3:
                v = np.cross(T[i], [0, 1.0, 0])
            nv = np.linalg.norm(v)
        N.append(v / nv)
    N = np.array(N)
    B = np.cross(T, N)
    ang = np.linspace(0, 2 * np.pi, seg, endpoint=False)
    rad = np.linspace(r0, r1, n)
    V = (
        C[:, None, :]
        + rad[:, None, None] * (np.cos(ang)[None, :, None] * N[:, None, :] + np.sin(ang)[None, :, None] * B[:, None, :])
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
    trimesh.repair.fix_normals(m)
    return np.asarray(m.vertices), np.asarray(m.faces)


S = []
OUT = {}


def add_mesh(sid, name, cat, V, F, note=''):
    OUT[f'{sid}__V'] = V.astype(np.float32)
    OUT[f'{sid}__F'] = F.astype(np.int32)
    OUT[f'{sid}__FL'] = np.zeros(len(F), np.uint8)
    S.append({'id': sid, 'name': name, 'category': cat, 'is_curve': False, 'verts': int(len(V)), 'tris': int(len(F)), 'note': note})
    print(f'  authored {sid:18s} ({cat:8s}) tris={len(F):6d}')


def z_band_x_mean(V, z_val, y_tol=0.04, z_tol=0.012):
    m = np.abs(V[:, 2] - z_val) <= z_tol
    if not m.any():
        m = np.argsort(np.abs(V[:, 2] - z_val))[:40]
    sub = V[m]
    return sub.mean(0)


# 1. Parietal Pleura shell around right superior + middle lung lobes (voxel shell -> marching cubes -> decimate)
lung_sup = get_mesh('lung_sup')
lung_mid = get_mesh('lung_mid')
lung_all = trimesh.util.concatenate([lung_sup, lung_mid])
lv = lung_all.vertices
pad = 0.008
lo = np.array([max(-0.14, lv[:, 0].min() - pad), lv[:, 1].min() - pad, 1.24])
hi = np.array([min(0.03, lv[:, 0].max() + pad), lv[:, 1].max() + pad, lv[:, 2].max() + pad])
h_pl = 0.0012
shape = np.ceil((hi - lo) / h_pl).astype(int) + 1
pts_surf, _ = trimesh.sample.sample_surface(lung_all, 180000, seed=3)
ijk = np.floor((pts_surf - lo) / h_pl).astype(int)
ok = np.all((ijk >= 0) & (ijk < shape), axis=1)
occ = np.zeros(tuple(shape), dtype=bool)
occ[tuple(ijk[ok].T)] = True
occ = ndimage.binary_dilation(occ, iterations=1)
occ = ndimage.binary_fill_holes(occ)
# Smooth signed distance field of right lung apex/upper chest so thin 1.2 mm pleural shell extracts cleanly
d_out = ndimage.distance_transform_edt(~occ) * h_pl
d_in = ndimage.distance_transform_edt(occ) * h_pl
sdf = ndimage.gaussian_filter(d_out - d_in, sigma=0.8)
shell_f = np.abs(sdf - 0.0011) - 0.0008
vp, fp, _, _ = measure.marching_cubes(shell_f, level=0.0, spacing=(h_pl, h_pl, h_pl))
vp = vp + lo
mp = trimesh.Trimesh(vp.astype(np.float32), fp.astype(np.int32), process=True)
if len(mp.faces) > 6500:
    vs, fs = fast_simplification.simplify(np.asarray(mp.vertices, np.float32), np.asarray(mp.faces, np.int32), 1.0 - 6000.0 / len(mp.faces))
    mp = trimesh.Trimesh(vs, fs, process=True)
trimesh.repair.fix_normals(mp)
add_mesh('parietal_pleura', 'Parietal pleura (cervical/apical)', 'pleura', np.asarray(mp.vertices), np.asarray(mp.faces))

# 2. Stacked Interscalene C5, C6, C7 nerve roots strictly inside the groove between scalenus_ant & scalenus_med
sa = get_mesh('scalenus_ant')
sm = get_mesh('scalenus_med')
sup_tr = get_mesh('bp_sup_trunk')
mid_tr = get_mesh('bp_mid_trunk')
subcl_a = get_mesh('subclavian_a')
ax_a = get_mesh('axillary_a')
post_c = get_mesh('bp_post_cord')
mcn = get_mesh('mcn')
med_n = get_mesh('median_n')
uln_n = get_mesh('ulnar_n')
scm = get_mesh('scm')


def interscalene_point(z_val, extra_x=0.0, extra_y=0.0):
    sa_v = sa.vertices[np.abs(sa.vertices[:, 2] - z_val) < 0.010]
    sm_v = sm.vertices[np.abs(sm.vertices[:, 2] - z_val) < 0.010]
    if not len(sa_v):
        sa_v = sa.vertices
    if not len(sm_v):
        sm_v = sm.vertices
    # posterior-lateral edge of scalenus_ant & anterior-lateral edge of scalenus_med
    x_groove = 0.5 * (np.quantile(sa_v[:, 0], 0.15) + np.quantile(sm_v[:, 0], 0.25)) + extra_x
    y_groove = 0.5 * (np.quantile(sa_v[:, 1], 0.85) + np.quantile(sm_v[:, 1], 0.18)) + extra_y
    return np.array([x_groove, y_groove, z_val], dtype=np.float64)


# Sup trunk superior-medial entry
st_top = sup_tr.vertices[np.argmax(sup_tr.vertices[:, 2])]
st_lat = sup_tr.vertices[np.argmin(sup_tr.vertices[:, 0])]
mt_top = mid_tr.vertices[np.argmax(mid_tr.vertices[:, 2])]

p_c5 = [
    [-0.022, 0.011, 1.490],
    interscalene_point(1.478, extra_x=-0.002, extra_y=-0.001),
    interscalene_point(1.462, extra_x=-0.004, extra_y=0.000),
    st_top + np.array([-0.003, 0.0, 0.001]),
]
p_c6 = [
    [-0.023, 0.013, 1.474],
    interscalene_point(1.464, extra_x=-0.003, extra_y=0.001),
    interscalene_point(1.448, extra_x=-0.006, extra_y=0.002),
    st_top + np.array([-0.004, 0.002, -0.003]),
]
p_c7 = [
    [-0.024, 0.016, 1.458],
    interscalene_point(1.448, extra_x=-0.002, extra_y=0.004),
    interscalene_point(1.434, extra_x=-0.006, extra_y=0.004),
    mt_top + np.array([-0.002, 0.0, 0.001]),
]
for sid, lbl, pts, r in [
    ('bp_c5', 'C5 nerve root', p_c5, 0.0021),
    ('bp_c6', 'C6 nerve root', p_c6, 0.0022),
    ('bp_c7', 'C7 nerve root', p_c7, 0.0022),
]:
    v, f = tube(pts, r)
    add_mesh(sid, lbl, 'nerve', v, f)

# 3. Lateral cord & Medial cord around Axillary artery (connecting anterior divisions to MCN/Median/Ulnar)
aa_v = ax_a.vertices
pc_v = post_c.vertices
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

# 4. Phrenic nerve (anterior belly of scalenus anterior, coursing medially toward subclavian vessels)
ph_pts = []
for frac, zv in [(0.0, 1.490), (0.33, 1.468), (0.66, 1.445), (1.0, 1.418)]:
    sub = sa.vertices[np.abs(sa.vertices[:, 2] - zv) < 0.008]
    if not len(sub):
        sub = sa.vertices
    # superficial/anterior aspect (-y), migrating slightly more medial (+x) caudally
    y_front = np.quantile(sub[:, 1], 0.08) - 0.0014
    x_pos = np.quantile(sub[:, 0], 0.35 + 0.45 * frac)
    ph_pts.append([x_pos, y_front, zv])
v_ph, f_ph = tube(snap_outside(ph_pts, sa, 0.0013), 0.0012)
add_mesh('phrenic_n', 'Phrenic nerve', 'nerve', v_ph, f_ph)

# 5. Superficial Cervical Plexus along posterior border of SCM at C4 level
scm_v = scm.vertices
scp_pts = []
for zv in [1.500, 1.488, 1.474, 1.460]:
    sub = scm_v[np.abs(scm_v[:, 2] - zv) < 0.008]
    if not len(sub):
        sub = scm_v
    # posterior-lateral tapering border of SCM (larger y, negative x)
    x_post = np.quantile(sub[:, 0], 0.14) - 0.0012
    y_post = np.quantile(sub[:, 1], 0.72)
    scp_pts.append([x_post, y_post, zv])
v_scp, f_scp = tube(scp_pts, 0.0013)
add_mesh('scp_n', 'Superficial cervical plexus', 'nerve', v_scp, f_scp)

# 6. Prevertebral Fascia (0.7 mm thin sheet draping anteriorly across scalenus ant & med)
prevert_pts = []
zs = np.linspace(1.418, 1.512, 16)
ugrid = np.linspace(0.0, 1.0, 14)
pv_V = []
for zv in zs:
    sub = np.vstack([sa.vertices, sm.vertices])
    sub = sub[np.abs(sub[:, 2] - zv) < 0.009]
    if len(sub) < 10:
        sub = sa.vertices
    x_lo = sub[:, 0].min() - 0.004
    x_hi = sub[:, 0].max() + 0.003
    row = []
    for u in ugrid:
        xq = x_hi + u * (x_lo - x_hi)
        near = sub[np.abs(sub[:, 0] - xq) < 0.008]
        yq = (near[:, 1].min() if len(near) else sub[:, 1].min()) - 0.0016
        row.append([xq, yq, zv])
    pv_V.append(row)
pv_V = np.array(pv_V, dtype=np.float64)
nr, nc = pv_V.shape[0], pv_V.shape[1]
top_v = pv_V.reshape(-1, 3)
bot_v = top_v + np.array([0.0, 0.0007, 0.0])  # 0.7 mm thick fascial sheet
all_v = np.vstack([top_v, bot_v])
off = nr * nc
pf_F = []
for i in range(nr - 1):
    for j in range(nc - 1):
        a0, a1, a2, a3 = i * nc + j, i * nc + j + 1, (i + 1) * nc + j, (i + 1) * nc + j + 1
        pf_F += [[a0, a2, a1], [a1, a2, a3]]
        b0, b1, b2, b3 = a0 + off, a1 + off, a2 + off, a3 + off
        pf_F += [[b0, b1, b2], [b1, b3, b2]]
# stitch boundary rim so prevertebral fascia is closed/watertight for LabelMap!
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
trimesh.repair.fix_normals(mpv)
add_mesh('prevert_fascia', 'Prevertebral fascia', 'fascia', np.asarray(mpv.vertices), np.asarray(mpv.faces))

np.savez_compressed(os.path.join(CACHE, 'neck_bp_authored.npz'), **OUT)
with open(os.path.join(CACHE, 'neck_bp_authored.json'), 'w') as fp:
    json.dump({'structures': S}, fp, indent=1)
print(f'AUTHORED {len(S)} neck/BP structures -> .cache/neck_bp_authored.npz')
