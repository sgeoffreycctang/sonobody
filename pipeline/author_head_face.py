"""Author craniofacial & suboccipital GON ultrasound window structures for head_face pod:
  - trapezius_desc: upper descending trapezius extending to superior nuchal line (seamless with neck_bp)
  - semispinalis_cap: dorsal suboccipital belly between trapezius_desc & suboccipital_fascia / OCI
  - suboccipital_fascia: watertight 0.55 mm fascial plane separating semispinalis_cap from obliquus_inf_cap & semispinalis_colli
  - greater_occipital_n: C2 dorsal ramus in suboccipital_fascia plane over obliquus_inf_cap / C2
  - occipital_a: Z-Anatomy ascending trunk + descending suboccipital branch alongside GON
  - third_occipital_n: C3 dorsal ramus medial branch crossing C2-C3 articular pillar
  - epicranial_aponeurosis: crisp 0.65 mm watertight galea aponeurotica sheet
  - lesser_occipital_n & great_auricular_n: ascending along posterior SCM margin
  - supraorbital_n, supratrochlear_n, infraorbital_n, auriculotemporal_n: cutaneous cranial nerves
  - smas_fascia & deep_temp_fascia: watertight 0.55 mm craniofacial fascial planes
  - tmj_capsule: watertight 0.70 mm TMJ articular capsule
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
from sheet_utils import _extrude_open_component, extract_submesh_and_extrude  # noqa: E402
from author_spine_pain import swept_tube  # noqa: E402


def _companion_nerve(Va, offset, n_pts=10):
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


def _rasterize_surface_only(mesh_obj, lo, shape, h, n_s=120000):
    pts, _ = trimesh.sample.sample_surface(mesh_obj, n_s, seed=3)
    pts = np.vstack([pts, np.asarray(mesh_obj.vertices)])
    ijk = np.floor((pts - lo) / h).astype(int)
    ok = np.all((ijk >= 0) & (ijk < np.asarray(shape)), axis=1)
    g = np.zeros(shape, dtype=bool)
    g[tuple(ijk[ok].T)] = True
    return g


def main():
    raw = np.load(os.path.join(CACHE, 'head_face_raw.npz'))
    neck_raw_path = os.path.join(CACHE, 'neck_bp_raw.npz')
    neck_raw = np.load(neck_raw_path) if os.path.exists(neck_raw_path) else None
    arrays = {}
    meta_list = []
    authored_curves = {}

    def record_curve(sid, category, branch_pts, branch_radii, source='reviewed_clinical_profile'):
        splines = []
        for sp_i, (pts, rads) in enumerate(zip(branch_pts, branch_radii)):
            pts_a = np.asarray(pts, dtype=np.float64)
            r_a = np.asarray(rads, dtype=np.float64)
            splines.append({
                'splineIndex': sp_i,
                'pointsMasterMm': [[round(float(v) * 1000.0, 4) for v in p] for p in pts_a],
                'radiiMm': [round(float(r) * 1000.0, 4) for r in r_a],
            })
        authored_curves[sid] = {
            'id': sid,
            'category': category,
            'reviewedCalibreSource': source,
            'splines': splines,
        }

    def add(sid, name, category, V, F):
        arrays[f'{sid}__V'] = np.asarray(V, dtype=np.float32)
        arrays[f'{sid}__F'] = np.asarray(F, dtype=np.int32)
        arrays[f'{sid}__FL'] = np.zeros(len(F), dtype=np.uint8)
        meta_list.append({
            'id': sid, 'name': name, 'category': category, 'is_curve': False,
            'verts': int(len(V)), 'tris': int(len(F)), 'note': '',
        })
        print(f'[author_head_face] {sid:24s} ({category}) V={len(V)} F={len(F)}')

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
    c3 = get_cropped('c3_vert', True)
    oic = get_cropped('obliquus_inf_cap', True)
    spl = get_cropped('splenius_cap', True)
    scol = get_cropped('semispinalis_colli', True)
    rcpm = get_cropped('rectus_cap_post_maj', True)
    scm = get_cropped('scm', True)
    par = get_cropped('parotid_gland', True)
    mas = get_cropped('masseter_sup', True)
    tem = get_cropped('temporalis', True)
    skin_m = get_cropped('skin', False)

    # Precompute posterior skin envelope limit Y_skin(x, z) so suboccipital muscles stay >= 1.8 mm deep to skin
    skin_v = np.asarray(skin_m.vertices, dtype=np.float64) if skin_m is not None else None

    def skin_y_post(x, z):
        if skin_v is None:
            return 0.068
        sub = skin_v[(np.abs(skin_v[:, 0] - x) < 0.012) & (np.abs(skin_v[:, 2] - z) < 0.012) & (skin_v[:, 1] > 0.02)]
        if len(sub) >= 3:
            return float(np.percentile(sub[:, 1], 60))
        sub2 = skin_v[(np.abs(skin_v[:, 2] - z) < 0.020) & (skin_v[:, 1] > 0.02)]
        return float(np.percentile(sub2[:, 1], 55)) if len(sub2) else 0.068

    # 1. Suboccipital Intermuscular Fascia (0.55 mm watertight plane separating Semispinalis capitis from OCI & Semispinalis colli)
    sub_fasc_mesh = None
    if oic is not None:
        v_oic = np.asarray(oic.vertices)
        v_scol = np.asarray(scol.vertices) if scol is not None else v_oic
        v_c2 = np.asarray(c2.vertices) if c2 is not None else v_oic
        v_rc = np.asarray(rcpm.vertices) if rcpm is not None else v_oic

        nz_f, nx_f = 24, 22
        zf_arr = np.linspace(1.482, 1.552, nz_f)
        xf_arr = np.linspace(-0.042, -0.004, nx_f)
        xg, zg = np.meshgrid(xf_arr, zf_arr, indexing='ij')
        yg = np.zeros_like(xg)

        deep_pts = np.vstack([v_oic, v_scol, v_c2, v_rc])
        for ix in range(nx_f):
            for iz in range(nz_f):
                xv = xg[ix, iz]
                zv = zg[ix, iz]
                loc = deep_pts[(np.abs(deep_pts[:, 0] - xv) < 0.008) & (np.abs(deep_pts[:, 2] - zv) < 0.010)]
                if len(loc) >= 3:
                    yd = float(np.percentile(loc[:, 1], 92)) + 0.0011
                else:
                    yd = 0.0498 - 0.10 * (zv - 1.525)
                ys_lim = skin_y_post(xv, zv) - 0.0125
                yg[ix, iz] = min(yd, ys_lim)
        yg = gaussian_filter(yg, sigma=(0.9, 0.9))

        V_sf = np.column_stack([xg.ravel(), yg.ravel(), zg.ravel()])
        F_sf = []
        for ix in range(nx_f - 1):
            for iz in range(nz_f - 1):
                a = ix * nz_f + iz
                b = (ix + 1) * nz_f + iz
                c = a + 1
                d = b + 1
                F_sf += [[a, b, d], [a, d, c]]
        m_sf_open = trimesh.Trimesh(V_sf, np.asarray(F_sf, dtype=np.int64), process=True, validate=False)
        m_sf = _extrude_open_component(m_sf_open, thickness=0.00055, smooth_iters=2)
        if m_sf is None or not m_sf.is_watertight:
            Vsf, Fsf = extract_submesh_and_extrude(
                m_sf_open, lambda fc, fn: np.ones(len(fc), dtype=bool),
                offset=0.0, thickness=0.00055,
                target_tris=cat.MAX_TRIS_OVERRIDE.get('suboccipital_fascia', 1500),
                smooth_iters=2, keep_multi=False, sid='suboccipital_fascia',
            )
        else:
            Vsf, Fsf = simplify_cap_watertight(
                np.asarray(m_sf.vertices, np.float64), np.asarray(m_sf.faces, np.int64),
                cat.MAX_TRIS_OVERRIDE.get('suboccipital_fascia', 1500),
                require_wt=True, cat='fascia', allow_remesh=False, sid='suboccipital_fascia',
            )
        sub_fasc_mesh = trimesh.Trimesh(Vsf, Fsf, process=False)
        add('suboccipital_fascia', 'Suboccipital intermuscular fascia', 'fascia', Vsf, Fsf)

    # 2. Semispinalis capitis (cleanly layered between suboccipital_fascia [deep] and trapezius_desc [superficial])
    semisp_mesh = None
    if oic is not None and occ is not None:
        v_oic = np.asarray(oic.vertices)
        x_lo = -0.044
        x_hi = -0.003
        y_lo = 0.032
        y_hi = 0.088
        z_lo = 1.426
        z_hi = 1.560
        h = 0.0013
        lo = np.array([x_lo, y_lo, z_lo])
        hi = np.array([x_hi, y_hi, z_hi])
        sh = tuple(np.ceil((hi - lo) / h).astype(int) + 1)
        xs = lo[0] + (np.arange(sh[0]) + 0.5) * h
        ys = lo[1] + (np.arange(sh[1]) + 0.5) * h
        zs = lo[2] + (np.arange(sh[2]) + 0.5) * h
        X, Y, Z = np.meshgrid(xs, ys, zs, indexing='ij')

        # Build skin posterior limit and fascial plane surface on (X, Z) grid
        Y_skin = np.zeros((sh[0], sh[2]), dtype=np.float64)
        Y_fasc = np.zeros((sh[0], sh[2]), dtype=np.float64)
        for ix, xv in enumerate(xs):
            for iz, zv in enumerate(zs):
                Y_skin[ix, iz] = skin_y_post(xv, zv)
                if sub_fasc_mesh is not None and 1.482 <= zv <= 1.552 and -0.042 <= xv <= -0.004:
                    Y_fasc[ix, iz] = float(np.interp(
                        zv,
                        np.linspace(1.482, 1.552, 24),
                        [0.0500] * 24,
                    ))
                    sub_f = sub_fasc_mesh.vertices[
                        (np.abs(sub_fasc_mesh.vertices[:, 0] - xv) < 0.0045) &
                        (np.abs(sub_fasc_mesh.vertices[:, 2] - zv) < 0.0055)
                    ]
                    if len(sub_f):
                        Y_fasc[ix, iz] = float(sub_f[:, 1].max()) + 0.0008
                else:
                    Y_fasc[ix, iz] = Y_skin[ix, iz] - 0.0135

        Y_skin_3 = Y_skin[:, None, :]
        Y_fasc_3 = Y_fasc[:, None, :]
        # Semispinalis capitis sits from Y_fasc + 0.5 mm up to Y_skin - 8.4 mm (leaving ~4.5 mm for trapezius_desc + ~2 mm subcutis)
        y_back_semi = Y_skin_3 - 0.0084
        y_front_semi = np.minimum(Y_fasc_3 + 0.0005, y_back_semi - 0.0046)
        xc_s = -0.0195 + 0.0015 * np.clip((Z - 1.44) / 0.11, 0.0, 1.0)
        rx_s = 0.0175 - 0.0020 * np.clip((Z - 1.50) / 0.06, 0.0, 1.0)
        ymid_s = 0.5 * (y_front_semi + y_back_semi)
        ry_s = np.maximum(0.5 * (y_back_semi - y_front_semi), 0.0024)

        g_sc = (
            (((X - xc_s) / rx_s) ** 2 + ((Y - ymid_s) / ry_s) ** 2 <= 1.0)
            & (Z >= z_lo + 0.002)
            & (Z <= z_hi - 0.002)
            & (Y <= y_back_semi)
        )
        block = np.zeros(sh, dtype=bool)
        for bm in (occ, c1, c2, c3, oic, scol, rcpm, sub_fasc_mesh):
            if bm is not None:
                gb = _rasterize(bm, lo, sh, h, 65000) if bm is not sub_fasc_mesh else _rasterize_surface_only(bm, lo, sh, h, 65000)
                block |= binary_dilation(gb, iterations=1)
        g_sc = binary_closing(g_sc & ~block, iterations=1)
        g_sc = binary_fill_holes(g_sc)
        lab_sc, n_sc = __import__('scipy.ndimage', fromlist=['label']).label(g_sc)
        if n_sc > 1:
            sz_sc = __import__('scipy.ndimage', fromlist=['sum']).sum(g_sc, lab_sc, range(1, n_sc + 1))
            g_sc = lab_sc == (1 + int(np.argmax(sz_sc)))
        if g_sc.sum() > 24:
            fld = gaussian_filter(np.pad(g_sc, 2).astype(np.float32), sigma=0.85)
            verts, faces, _, _ = marching_cubes(fld, level=0.5, spacing=(h, h, h))
            verts = verts - 2 * h + lo + 0.5 * h
            msc = trimesh.Trimesh(verts, faces, process=True, validate=False)
            repair_mesh(msc)
            msc = clean_manifold_components(msc, keep_multi=False)
            Vsc, Fsc = simplify_cap_watertight(
                np.asarray(msc.vertices, np.float64), np.asarray(msc.faces, np.int64),
                cat.MAX_TRIS_OVERRIDE.get('semispinalis_cap', 2200),
                require_wt=True, cat='muscle', sid='semispinalis_cap',
            )
            semisp_mesh = trimesh.Trimesh(Vsc, Fsc, process=False)
            add('semispinalis_cap', 'Semispinalis capitis', 'muscle', Vsc, Fsc)

    # 3. Upper Descending Trapezius (trapezius_desc) seamlessly extending neck_bp:trapezius_desc to superior nuchal line
    if skin_m is not None and occ is not None:
        neck_fill_path = os.path.join(CACHE, 'neck_bp_filled.npz')
        neck_fill = np.load(neck_fill_path) if os.path.exists(neck_fill_path) else None
        neck_skin_v = neck_raw['skin__V'].astype(np.float64) if (neck_raw is not None and 'skin__V' in neck_raw.files) else None
        comb_skin_v = np.vstack([skin_v, neck_skin_v]) if (skin_v is not None and neck_skin_v is not None) else skin_v

        def skin_y_trap(x, z):
            if comb_skin_v is None:
                return skin_y_post(x, z)
            sub = comb_skin_v[(np.abs(comb_skin_v[:, 0] - x) < 0.012) & (np.abs(comb_skin_v[:, 2] - z) < 0.012) & (comb_skin_v[:, 1] > 0.02)]
            if len(sub) >= 3:
                return float(np.percentile(sub[:, 1], 65))
            return skin_y_post(x, z)

        h_t = 0.0013
        lo_t = np.array([-0.072, 0.045, 1.406], dtype=np.float64)
        hi_t = np.array([-0.002, 0.108, 1.568], dtype=np.float64)
        sh_t = tuple(np.ceil((hi_t - lo_t) / h_t).astype(int) + 1)
        xt = lo_t[0] + (np.arange(sh_t[0]) + 0.5) * h_t
        yt = lo_t[1] + (np.arange(sh_t[1]) + 0.5) * h_t
        zt = lo_t[2] + (np.arange(sh_t[2]) + 0.5) * h_t
        Xt, Yt, Zt = np.meshgrid(xt, yt, zt, indexing='ij')

        Y_sk_t = np.zeros((sh_t[0], sh_t[2]), dtype=np.float64)
        for ix, xv in enumerate(xt):
            for iz, zv in enumerate(zt):
                Y_sk_t[ix, iz] = skin_y_trap(xv, zv)
        Y_sk_t = gaussian_filter(Y_sk_t, sigma=1.0)
        Y_sk_3 = Y_sk_t[:, None, :]

        tz_t = np.clip((Zt - 1.408) / (1.564 - 1.408), 0.0, 1.0)
        x_lim_lat = -0.058 + 0.024 * tz_t
        y_outer = Y_sk_3 - 0.0018
        y_inner = Y_sk_3 - 0.0072
        g_trap = (
            (Xt >= x_lim_lat)
            & (Xt <= -0.0025)
            & (Yt >= y_inner)
            & (Yt <= y_outer)
            & (Zt >= 1.408)
            & (Zt <= 1.562)
        )
        # Union bottom seam overlap with neck_bp filled trapezius_desc near z=1.406..1.417
        g_ntd = np.zeros(sh_t, dtype=bool)
        if neck_fill is not None and 'trapezius_desc__V' in neck_fill.files:
            m_ntd = trimesh.Trimesh(neck_fill['trapezius_desc__V'], neck_fill['trapezius_desc__F'], process=True, validate=False)
            g_ntd = _rasterize(m_ntd, lo_t, sh_t, h_t, 50000) & (Zt >= 1.408) & (Zt <= 1.418)
            g_trap |= g_ntd

        block_t = np.zeros(sh_t, dtype=bool)
        for bm in (occ, semisp_mesh, spl, c2, c3):
            if bm is not None:
                gb = _rasterize(bm, lo_t, sh_t, h_t, 55000)
                block_t |= binary_dilation(gb, iterations=1)
        if skin_m is not None:
            g_sk_s = _rasterize_surface_only(skin_m, lo_t, sh_t, h_t, 90000)
            block_t |= g_sk_s
        g_trap = binary_closing((g_trap & ~block_t) | g_ntd, iterations=1)
        g_trap = binary_fill_holes(g_trap)
        lab_t, n_t = __import__('scipy.ndimage', fromlist=['label']).label(g_trap)
        if n_t > 1:
            sz_t = __import__('scipy.ndimage', fromlist=['sum']).sum(g_trap, lab_t, range(1, n_t + 1))
            g_trap = lab_t == (1 + int(np.argmax(sz_t)))
        if g_trap.sum() > 24:
            fld_t = gaussian_filter(np.pad(g_trap, 2).astype(np.float32), sigma=0.85)
            vt_m, ft_m, _, _ = marching_cubes(fld_t, level=0.5, spacing=(h_t, h_t, h_t))
            vt_m = vt_m - 2 * h_t + lo_t + 0.5 * h_t
            mtr = trimesh.Trimesh(vt_m, ft_m, process=True, validate=False)
            repair_mesh(mtr)
            mtr = clean_manifold_components(mtr, keep_multi=False)
            Vtr, Ftr = simplify_cap_watertight(
                np.asarray(mtr.vertices, np.float64), np.asarray(mtr.faces, np.int64),
                cat.MAX_TRIS_OVERRIDE.get('trapezius_desc', 1800),
                require_wt=True, cat='muscle', sid='trapezius_desc',
            )
            add('trapezius_desc', 'Trapezius (descending)', 'muscle', Vtr, Ftr)

    # 4. Greater Occipital Nerve (GON) coursing inside suboccipital_fascia plane between OCI & Semispinalis capitis
    if oic is not None:
        v_oic = np.asarray(oic.vertices)
        z_mid = float(v_oic[:, 2].mean())
        y_oic_post = float(np.percentile(v_oic[:, 1], 88))
        x_oic_mid = float(np.median(v_oic[:, 0]))
        y_plane = float(np.median(sub_fasc_mesh.vertices[:, 1])) if sub_fasc_mesh is not None else (y_oic_post + 0.0022)
        pts_gon = np.array([
            [x_oic_mid - 0.005, y_oic_post + 0.0012, z_mid - 0.014],
            [x_oic_mid - 0.001, max(y_oic_post + 0.0018, y_plane - 0.0002), z_mid - 0.002],
            [x_oic_mid + 0.004, max(y_oic_post + 0.0022, y_plane), z_mid + 0.011],
            [x_oic_mid + 0.007, max(y_oic_post + 0.0038, y_plane + 0.0012), z_mid + 0.026],
            [x_oic_mid + 0.010, max(y_oic_post + 0.0052, y_plane + 0.0025), min(z_mid + 0.046, cat.Z_MAX - 0.012)],
        ])
        r_gon = [0.00170, 0.00162, 0.00155, 0.00142, 0.00125]
        Vg, Fg = swept_tube(pts_gon, r_gon, n_seg=14)
        Vg, Fg = simplify_cap_watertight(Vg, Fg, cat.MAX_TRIS_OVERRIDE.get('greater_occipital_n', 1300), require_wt=True, cat='nerve', sid='greater_occipital_n')
        record_curve('greater_occipital_n', 'nerve', [pts_gon], [r_gon])
        add('greater_occipital_n', 'Greater occipital nerve', 'nerve', Vg, Fg)

    # 5. Occipital artery: Z-Anatomy ascending trunk + descending suboccipital branch in GON fascial plane
    oa_m = get_cropped('occipital_a', True)
    if oa_m is not None and oic is not None:
        v_oic = np.asarray(oic.vertices)
        z_mid = float(v_oic[:, 2].mean())
        y_plane = float(np.median(sub_fasc_mesh.vertices[:, 1])) if sub_fasc_mesh is not None else float(np.percentile(v_oic[:, 1], 88)) + 0.0020
        x_lat_gon = float(np.median(v_oic[:, 0])) - 0.0085
        # Branch smoothly off Z-Anatomy Occipital artery sp0 around mastoid/suboccipital groove [-0.0527, 0.0256, 1.5667]
        pts_oa_br = np.array([
            [-0.0525, 0.0260, 1.5665],
            [-0.0440, 0.0405, 1.5560],
            [x_lat_gon - 0.005, y_plane - 0.0005, z_mid + 0.015],
            [x_lat_gon - 0.001, y_plane + 0.0002, z_mid + 0.002],
            [x_lat_gon + 0.003, y_plane - 0.0002, z_mid - 0.010],
        ], dtype=np.float64)
        r_oa_br = [0.00070, 0.00065, 0.00060, 0.00056, 0.00050]
        Voa_b, Foa_b = swept_tube(pts_oa_br, r_oa_br, n_seg=12)
        from author_neck_bp import union_or_concat
        comb_oa = union_or_concat([oa_m, trimesh.Trimesh(Voa_b, Foa_b, process=False)], keep_multi=True)
        Voa, Foa = simplify_cap_watertight(
            np.asarray(comb_oa.vertices, np.float64), np.asarray(comb_oa.faces, np.int64),
            cat.MAX_TRIS_OVERRIDE.get('occipital_a', 1500), require_wt=True, cat='artery', allow_remesh=False, sid='occipital_a',
        )
        record_curve('occipital_a', 'artery', [pts_oa_br], [r_oa_br], source='source_curve_preserved')
        add('occipital_a', 'Occipital artery', 'artery', Voa, Foa)

    # 6. Third Occipital Nerve (C3 dorsal ramus superficial medial branch at C2-C3 articular pillar)
    if c2 is not None and c3 is not None:
        vc2 = np.asarray(c2.vertices)
        vc3 = np.asarray(c3.vertices)
        z_c23 = 0.5 * (float(vc2[:, 2].min()) + float(vc3[:, 2].max())) + 0.002
        lat_p = vc2[(vc2[:, 0] < -0.012) & (vc2[:, 0] > -0.028) & (vc2[:, 2] <= z_c23 + 0.010)]
        y_pillar = float(np.percentile(lat_p[:, 1], 88)) if len(lat_p) else 0.036
        pts_ton = np.array([
            [-0.025, y_pillar - 0.005, z_c23 - 0.006],
            [-0.023, y_pillar + 0.001, z_c23 - 0.002],
            [-0.020, y_pillar + 0.006, z_c23 + 0.001],
            [-0.015, y_pillar + 0.010, z_c23 + 0.004],
            [-0.011, y_pillar + 0.013, z_c23 + 0.008],
        ], dtype=np.float64)
        r_ton = [0.00115, 0.00110, 0.00105, 0.00095, 0.00085]
        Vton, Fton = swept_tube(pts_ton, r_ton, n_seg=12)
        Vton, Fton = simplify_cap_watertight(
            Vton, Fton, cat.MAX_TRIS_OVERRIDE.get('third_occipital_n', 1000),
            require_wt=True, cat='nerve', sid='third_occipital_n',
        )
        record_curve('third_occipital_n', 'nerve', [pts_ton], [r_ton])
        add('third_occipital_n', 'Third occipital nerve', 'nerve', Vton, Fton)

    # 7. Lesser occipital nerve & Great auricular nerve along posterior SCM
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
            r_lo = np.linspace(0.00135, 0.00095, len(lo_pts))
            Vlo, Flo = swept_tube(np.asarray(lo_pts), r_lo, n_seg=12)
            Vlo, Flo = simplify_cap_watertight(Vlo, Flo, cat.MAX_TRIS_OVERRIDE.get('lesser_occipital_n', 1000), require_wt=True, cat='nerve', sid='lesser_occipital_n')
            record_curve('lesser_occipital_n', 'nerve', [lo_pts], [r_lo])
            add('lesser_occipital_n', 'Lesser occipital nerve', 'nerve', Vlo, Flo)
        if len(ga_pts) >= 4:
            r_ga = np.linspace(0.00145, 0.00105, len(ga_pts))
            Vga, Fga = swept_tube(np.asarray(ga_pts), r_ga, n_seg=12)
            Vga, Fga = simplify_cap_watertight(Vga, Fga, cat.MAX_TRIS_OVERRIDE.get('great_auricular_n', 1000), require_wt=True, cat='nerve', sid='great_auricular_n')
            record_curve('great_auricular_n', 'nerve', [ga_pts], [r_ga])
            add('great_auricular_n', 'Great auricular nerve', 'nerve', Vga, Fga)

    # 8. Craniofacial cutaneous & auriculotemporal nerves companion to arteries
    for sid_a, sid_n, title_n, off, rad in (
        ('supraorbital_a', 'supraorbital_n', 'Supraorbital nerve', [-0.0024, 0.0, 0.0], 0.00135),
        ('supratrochlear_a', 'supratrochlear_n', 'Supratrochlear nerve', [-0.0022, 0.0, 0.0], 0.00120),
        ('infraorbital_a', 'infraorbital_n', 'Infraorbital nerve', [-0.0025, 0.0, 0.0015], 0.00145),
        ('sup_temp_a', 'auriculotemporal_n', 'Auriculotemporal nerve', [0.0010, 0.0024, 0.0], 0.00135),
    ):
        ma = get_cropped(sid_a, True)
        if ma is not None and len(ma.vertices) >= 10:
            pts = _companion_nerve(np.asarray(ma.vertices), off, n_pts=9)
            if len(pts) >= 4:
                r_arr = np.linspace(rad * 1.08, rad * 0.85, len(pts))
                Vn, Fn = swept_tube(pts, r_arr, n_seg=12)
                Vn, Fn = simplify_cap_watertight(Vn, Fn, cat.MAX_TRIS_OVERRIDE.get(sid_n, 1000), require_wt=True, cat='nerve', sid=sid_n)
                record_curve(sid_n, 'nerve', [pts], [r_arr])
                add(sid_n, title_n, 'nerve', Vn, Fn)

    # 9. Epicranial aponeurosis (0.65 mm outer galea aponeurotica sheet)
    ea_raw = get_cropped('epicranial_aponeurosis', True)
    if ea_raw is not None:
        ctr_ea = np.array([-0.030, 0.010, 1.610], dtype=np.float64)
        try:
            Vea, Fea = extract_submesh_and_extrude(
                ea_raw,
                lambda fc, fn: np.einsum('ij,ij->i', fc - ctr_ea[None, :], fn) > 0.0,
                offset=0.0,
                thickness=0.00065,
                target_tris=cat.MAX_TRIS_OVERRIDE.get('epicranial_aponeurosis', 1800),
                smooth_iters=2,
                keep_multi=False,
                sid='epicranial_aponeurosis',
            )
            add('epicranial_aponeurosis', 'Epicranial aponeurosis (galea)', 'fascia', Vea, Fea)
        except Exception as e:
            print('[author_head_face] epicranial_aponeurosis skipped:', e)

    # 10. SMAS fascia (0.55 mm watertight sheet draping lateral parotid & masseter)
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

    # 11. Deep temporal fascia (0.55 mm watertight sheet over lateral temporalis belly)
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

    # 12. Thickened watertight TMJ articular capsule (0.70 mm wall for clean US slicing)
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
    with open(os.path.join(CACHE, 'head_face_authored_curves.json'), 'w') as fp:
        json.dump({'curves': authored_curves}, fp, indent=1)
    print(f'[author_head_face] DONE {len(meta_list)} authored structures')


if __name__ == '__main__':
    main()
