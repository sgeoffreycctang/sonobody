"""Author craniofacial specialty targets for head_face pod:
  - semispinalis_cap: dorsal suboccipital capitis belly roofing Obliquus capitis inferior (GON plane)
  - greater_occipital_n: C2 dorsal ramus between Obliquus capitis inferior and Semispinalis capitis
  - lesser_occipital_n & great_auricular_n: ascending along posterior SCM margin
  - supraorbital_n & supratrochlear_n: superior orbital rim companions to supraorbital/supratrochlear a.
  - infraorbital_n: emerging onto anterior maxillary face companion to infraorbital_a
  - auriculotemporal_n: ascending posterior to TMJ capsule alongside superficial temporal artery
  - smas_fascia: watertight 0.55 mm SMAS/parotid-masseteric superficial fascia sheet
  - deep_temp_fascia: watertight 0.55 mm deep temporal fascia over temporalis toward zygomatic arch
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

import catalog_head_face as cat  # noqa: E402
from process_pod import crop_roi  # noqa: E402
from process_neck_bp import clean_manifold_components, repair_mesh, simplify_cap_watertight  # noqa: E402
from sheet_utils import extract_submesh_and_extrude  # noqa: E402
from author_spine_pain import swept_tube  # noqa: E402


def _companion_nerve(Va, offset, radius, n_pts=10):
    rel = Va - Va.mean(0)
    _, vecs = np.linalg.eigh(np.cov(rel.T))
    axis = vecs[:, -1]
    proj = rel @ axis
    qs = np.linspace(proj.min(), proj.max(), n_pts + 1)
    pts = []
    for k in range(len(qs) - 1):
        m = (proj >= qs[k] - 1e-4) & (proj <= qs[k + 1] + 1e-4)
        if m.sum() >= 1:
            pts.append(Va[m].mean(0) + np.asarray(offset, dtype=np.float64))
    return np.asarray(pts, dtype=np.float64)


def _rasterize(mesh_obj, lo, shape, h, n_s=90000):
    pts, _ = trimesh.sample.sample_surface(mesh_obj, n_s, seed=2)
    pts = np.vstack([pts, np.asarray(mesh_obj.vertices)])
    ijk = np.floor((pts - lo) / h).astype(int)
    ok = np.all((ijk >= 0) & (ijk < np.asarray(shape)), axis=1)
    g = np.zeros(shape, dtype=bool)
    g[tuple(ijk[ok].T)] = True
    g = binary_closing(g, iterations=1)
    for kz in range(shape[2]):
        g[:, :, kz] = binary_fill_holes(g[:, :, kz])
    return binary_fill_holes(g)


def main():
    raw = np.load(os.path.join(CACHE, 'head_face_raw.npz'))
    arrays = {}
    meta_list = []

    def add(sid, name, category, V, F):
        arrays[f'{sid}__V'] = np.asarray(V, dtype=np.float32)
        arrays[f'{sid}__F'] = np.asarray(F, dtype=np.int32)
        arrays[f'{sid}__FL'] = np.zeros(len(F), dtype=np.uint8)
        meta_list.append({
            'id': sid, 'name': name, 'category': category, 'is_curve': False,
            'verts': int(len(V)), 'tris': int(len(F)), 'note': '',
        })
        print(f'[author_head_face] {sid:22s} ({category}) V={len(V)} F={len(F)}')

    def get_cropped(sid, wt=True):
        if f'{sid}__V' not in raw.files:
            return None
        V, F = crop_roi(raw[f'{sid}__V'], raw[f'{sid}__F'], wt, bounds_mod=cat)
        if V is None or len(F) < 4:
            return None
        m = trimesh.Trimesh(V, F, process=True, validate=False)
        if wt:
            repair_mesh(m)
        return m

    occ = get_cropped('occipital_bone', True)
    c1 = get_cropped('c1_atlas', True)
    c2 = get_cropped('c2_axis', True)
    oic = get_cropped('obliquus_inf_cap', True)
    spl = get_cropped('splenius_cap', True)
    scm = get_cropped('scm', True)
    par = get_cropped('parotid_gland', True)
    mas = get_cropped('masseter_sup', True)
    tem = get_cropped('temporalis', True)

    # 1. Semispinalis capitis (right suboccipital muscle belly roofing Obliquus capitis inferior)
    if oic is not None and occ is not None:
        v_oic = np.asarray(oic.vertices)
        x_lo = float(min(v_oic[:, 0].min() - 0.008, -0.048))
        x_hi = float(-0.004)
        y_lo = float(v_oic[:, 1].mean() - 0.002)
        y_hi = float(v_oic[:, 1].max() + 0.018)
        z_lo = float(max(cat.Z_MIN + 0.004, v_oic[:, 2].min() - 0.045))
        z_hi = float(min(cat.Z_MAX - 0.010, v_oic[:, 2].max() + 0.032))
        h = 0.0014
        lo = np.array([x_lo, y_lo, z_lo])
        hi = np.array([x_hi, y_hi, z_hi])
        sh = tuple(np.ceil((hi - lo) / h).astype(int) + 1)
        xs = lo[0] + (np.arange(sh[0]) + 0.5) * h
        ys = lo[1] + (np.arange(sh[1]) + 0.5) * h
        zs = lo[2] + (np.arange(sh[2]) + 0.5) * h
        X, Y, Z = np.meshgrid(xs, ys, zs, indexing='ij')
        tz = np.clip((Z - z_lo) / max(z_hi - z_lo, 1e-4), 0.0, 1.0)
        xc = float(v_oic[:, 0].mean() + 0.005)
        yc = float(v_oic[:, 1].max() + 0.0045) - 0.004 * tz
        rx = 0.017 - 0.003 * tz
        ry = 0.0055
        g_sc = (((X - xc) / rx) ** 2 + ((Y - yc) / ry) ** 2 <= 1.0) & (Z >= z_lo + 0.002) & (Z <= z_hi - 0.002)
        # Carve cleanly around bone, OIC, and splenius capitis
        block = np.zeros(sh, dtype=bool)
        for bm in (occ, c1, c2, oic, spl):
            if bm is not None:
                gb = _rasterize(bm, lo, sh, h, 70000)
                block |= binary_dilation(gb, iterations=1)
        g_sc = binary_closing(g_sc & ~block, iterations=1)
        g_sc = binary_fill_holes(g_sc)
        if g_sc.sum() > 24:
            fld = gaussian_filter(np.pad(g_sc, 2).astype(np.float32), sigma=0.85)
            verts, faces, _, _ = marching_cubes(fld, level=0.5, spacing=(h, h, h))
            verts = verts - 2 * h + lo + 0.5 * h
            msc = trimesh.Trimesh(verts, faces, process=True, validate=False)
            repair_mesh(msc)
            msc = clean_manifold_components(msc, keep_multi=False)
            Vsc, Fsc = simplify_cap_watertight(
                np.asarray(msc.vertices, np.float64), np.asarray(msc.faces, np.int64),
                cat.MAX_TRIS_OVERRIDE.get('semispinalis_cap', 2000),
                require_wt=True, cat='muscle', sid='semispinalis_cap',
            )
            add('semispinalis_cap', 'Semispinalis capitis', 'muscle', Vsc, Fsc)

    # 2. Greater Occipital Nerve (GON) coursing between Obliquus capitis inferior & Semispinalis capitis
    if oic is not None:
        v_oic = np.asarray(oic.vertices)
        z_mid = float(v_oic[:, 2].mean())
        y_oic_post = float(np.percentile(v_oic[:, 1], 88))
        x_oic_mid = float(np.median(v_oic[:, 0]))
        pts_gon = np.array([
            [x_oic_mid - 0.004, y_oic_post + 0.0020, z_mid - 0.014],
            [x_oic_mid - 0.001, y_oic_post + 0.0024, z_mid - 0.002],
            [x_oic_mid + 0.004, y_oic_post + 0.0026, z_mid + 0.012],
            [x_oic_mid + 0.008, y_oic_post + 0.0050, z_mid + 0.028],
            [x_oic_mid + 0.011, y_oic_post + 0.0065, min(z_mid + 0.048, cat.Z_MAX - 0.012)],
        ])
        Vg, Fg = swept_tube(pts_gon, [0.0016] * len(pts_gon), n_seg=14)
        Vg, Fg = simplify_cap_watertight(Vg, Fg, cat.MAX_TRIS_OVERRIDE.get('greater_occipital_n', 1200), require_wt=True, cat='nerve', sid='greater_occipital_n')
        add('greater_occipital_n', 'Greater occipital nerve', 'nerve', Vg, Fg)

    # 3. Lesser occipital nerve & Great auricular nerve along posterior SCM
    if scm is not None:
        v_scm = np.asarray(scm.vertices)
        lo_pts, ga_pts = [], []
        for zv in np.linspace(max(cat.Z_MIN + 0.012, float(v_scm[:, 2].min()) + 0.010), min(float(v_scm[:, 2].max()) - 0.004, 1.565), 6):
            sub = v_scm[np.abs(v_scm[:, 2] - zv) < 0.012]
            if len(sub) >= 4:
                xb = float(np.percentile(sub[:, 0], 10))
                yb_post = float(np.percentile(sub[:, 1], 82))
                yb_ant = float(np.percentile(sub[:, 1], 32))
                t_up = (zv - 1.44) / 0.12
                lo_pts.append([xb - 0.0015, yb_post + 0.0022 + 0.012 * max(0.0, t_up), zv + 0.012])
                ga_pts.append([xb - 0.0018, yb_post * (1.0 - 0.55 * max(0.0, t_up)) + yb_ant * (0.55 * max(0.0, t_up)) - 0.0015, zv])
        if len(lo_pts) >= 4:
            Vlo, Flo = swept_tube(np.asarray(lo_pts), [0.0013] * len(lo_pts), n_seg=12)
            Vlo, Flo = simplify_cap_watertight(Vlo, Flo, cat.MAX_TRIS_OVERRIDE.get('lesser_occipital_n', 1000), require_wt=True, cat='nerve', sid='lesser_occipital_n')
            add('lesser_occipital_n', 'Lesser occipital nerve', 'nerve', Vlo, Flo)
        if len(ga_pts) >= 4:
            Vga, Fga = swept_tube(np.asarray(ga_pts), [0.0014] * len(ga_pts), n_seg=12)
            Vga, Fga = simplify_cap_watertight(Vga, Fga, cat.MAX_TRIS_OVERRIDE.get('great_auricular_n', 1000), require_wt=True, cat='nerve', sid='great_auricular_n')
            add('great_auricular_n', 'Great auricular nerve', 'nerve', Vga, Fga)

    # 4. Craniofacial cutaneous & auriculotemporal nerves companion to arteries
    for sid_a, sid_n, title_n, off, rad in (
        ('supraorbital_a', 'supraorbital_n', 'Supraorbital nerve', [-0.0024, 0.0, 0.0], 0.0014),
        ('supratrochlear_a', 'supratrochlear_n', 'Supratrochlear nerve', [-0.0022, 0.0, 0.0], 0.0013),
        ('infraorbital_a', 'infraorbital_n', 'Infraorbital nerve', [-0.0025, 0.0, 0.0015], 0.0015),
        ('sup_temp_a', 'auriculotemporal_n', 'Auriculotemporal nerve', [0.0010, 0.0024, 0.0], 0.0014),
    ):
        ma = get_cropped(sid_a, True)
        if ma is not None and len(ma.vertices) >= 10:
            pts = _companion_nerve(np.asarray(ma.vertices), off, rad, n_pts=9)
            if len(pts) >= 4:
                Vn, Fn = swept_tube(pts, [rad] * len(pts), n_seg=12)
                Vn, Fn = simplify_cap_watertight(Vn, Fn, cat.MAX_TRIS_OVERRIDE.get(sid_n, 1000), require_wt=True, cat='nerve', sid=sid_n)
                add(sid_n, title_n, 'nerve', Vn, Fn)

    # 5. SMAS fascia (0.55 mm watertight sheet draping lateral parotid & masseter)
    smas_parts = [m for m in (par, mas) if m is not None]
    if smas_parts:
        comb_sm = trimesh.util.concatenate(smas_parts) if len(smas_parts) > 1 else smas_parts[0]
        try:
            Vsm, Fsm = extract_submesh_and_extrude(
                comb_sm,
                lambda fc, fn: fn[:, 0] < -0.25,
                offset=0.0010,
                thickness=0.00055,
                target_tris=cat.MAX_TRIS_OVERRIDE.get('smas_fascia', 1800),
                smooth_iters=3,
                keep_multi=False,
                sid='smas_fascia',
            )
            add('smas_fascia', 'SMAS / parotidomasseteric fascia', 'fascia', Vsm, Fsm)
        except Exception as e:
            print('[author_head_face] smas_fascia skipped:', e)

    # 6. Deep temporal fascia (0.55 mm watertight sheet over lateral temporalis belly)
    if tem is not None:
        try:
            Vdt, Fdt = extract_submesh_and_extrude(
                tem,
                lambda fc, fn: (fn[:, 0] < -0.28) & (fc[:, 2] >= 1.565),
                offset=0.0008,
                thickness=0.00055,
                target_tris=cat.MAX_TRIS_OVERRIDE.get('deep_temp_fascia', 1600),
                smooth_iters=3,
                keep_multi=False,
                sid='deep_temp_fascia',
            )
            add('deep_temp_fascia', 'Deep temporal fascia', 'fascia', Vdt, Fdt)
        except Exception as e:
            print('[author_head_face] deep_temp_fascia skipped:', e)

    # 7. Thickened watertight TMJ articular capsule (0.70 mm wall for clean US slicing)
    tmj_raw = get_cropped('tmj_capsule', True)
    if tmj_raw is not None:
        ctr = tmj_raw.centroid
        try:
            Vtc, Ftc = extract_submesh_and_extrude(
                tmj_raw,
                lambda fc, fn: np.einsum('ij,ij->i', fc - ctr[None, :], fn) >= -0.0005,
                offset=0.0002,
                thickness=0.00070,
                target_tris=cat.MAX_TRIS_OVERRIDE.get('tmj_capsule', 1400),
                smooth_iters=2,
                keep_multi=False,
                sid='tmj_capsule',
            )
            add('tmj_capsule', 'TMJ articular capsule', 'capsule', Vtc, Ftc)
        except Exception as e:
            print('[author_head_face] tmj_capsule skipped:', e)

    np.savez_compressed(os.path.join(CACHE, 'head_face_authored.npz'), **arrays)
    with open(os.path.join(CACHE, 'head_face_authored.json'), 'w') as fp:
        json.dump({'structures': meta_list}, fp, indent=1)
    print(f'[author_head_face] DONE {len(meta_list)} authored structures')


if __name__ == '__main__':
    main()
