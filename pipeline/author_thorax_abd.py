"""Author clean watertight lungs, parietal pleura, rectus sheaths & peritoneum for thorax_abd.

Reads .cache/thorax_abd_raw.npz -> writes .cache/thorax_abd_authored.{npz,json}.
"""
import json
import os
import sys
import numpy as np
import trimesh
from scipy.ndimage import distance_transform_edt
from skimage.measure import marching_cubes

PIPE_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(PIPE_DIR)
CACHE = os.path.join(ROOT, '.cache')
sys.path.insert(0, PIPE_DIR)

import catalog_thorax_abd as cat  # noqa: E402
from process_pod import crop_roi  # noqa: E402
from process_neck_bp import sdf_watertight_shell_or_solid, simplify_cap_watertight, repair_mesh  # noqa: E402
from sheet_utils import extract_submesh_and_extrude  # noqa: E402


def main():
    raw = np.load(os.path.join(CACHE, 'thorax_abd_raw.npz'))
    raw_meta = json.load(open(os.path.join(CACHE, 'thorax_abd_raw.json')))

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
        print(f'[author_thorax_abd] {sid:22s} ({category}) V={len(V)} F={len(F)}')

    # 1. Right lung lobes cropped cleanly and wrapped watertight
    lung_meshes = []
    for sid, label in [
        ('lung_sup', 'Right lung (superior lobe)'),
        ('lung_mid', 'Right lung (middle lobe)'),
        ('lung_inf', 'Right lung (inferior lobe)'),
    ]:
        if f'{sid}__V' not in raw.files:
            continue
        V, F = crop_roi(raw[f'{sid}__V'], raw[f'{sid}__F'], True, bounds_mod=cat)
        if V is None or len(F) < 4:
            continue
        m = trimesh.Trimesh(V, F, process=True, validate=False)
        if m.vertices[:, 0].max() > 0.008:
            m = trimesh.intersections.slice_mesh_plane(m, [-1, 0, 0], [0.008, 0, 0], cap=True)
        repair_mesh(m)
        V2, F2 = sdf_watertight_shell_or_solid(
            np.asarray(m.vertices), np.asarray(m.faces), 'lung',
            cat.MAX_TRIS_OVERRIDE.get(sid, 2600), thin_shell=False, sid=sid,
        )
        m2 = trimesh.Trimesh(V2, F2, process=False)
        lung_meshes.append(m2)
        add(sid, label, 'lung', V2, F2)

    # 2. Parietal pleura outer thin conformal hyperechoic sheet around right lung (0.65 mm)
    if lung_meshes:
        import manifold3d
        lung_mf = None
        for lm_ in lung_meshes:
            mf = manifold3d.Manifold(
                manifold3d.Mesh(
                    vert_properties=np.asarray(lm_.vertices, np.float32),
                    tri_verts=np.asarray(lm_.faces, np.uint32),
                )
            )
            lung_mf = mf if lung_mf is None else (lung_mf + mf)
        lm_out = lung_mf.to_mesh()
        lung_comb = trimesh.Trimesh(
            np.asarray(lm_out.vert_properties[:, :3], np.float64),
            np.asarray(lm_out.tri_verts, np.int64),
            process=True,
            validate=False,
        )
        Vp, Fp = extract_submesh_and_extrude(
            lung_comb,
            lambda fc, fn: fc[:, 0] <= -0.025,
            offset=0.0008,
            thickness=0.00065,
            target_tris=cat.MAX_TRIS_OVERRIDE.get('parietal_pleura', 2800),
            smooth_iters=3,
            keep_multi=False,
            sid='parietal_pleura',
        )
        add('parietal_pleura', 'Parietal pleura', 'pleura', Vp, Fp)

    # 3. Anterior & posterior rectus sheaths extracted directly from Rectus abdominis surfaces (0.65 mm)
    if 'rectus_abd__V' in raw.files:
        Vr, Fr = crop_roi(raw['rectus_abd__V'], raw['rectus_abd__F'], True, bounds_mod=cat)
        mr = trimesh.Trimesh(Vr, Fr, process=True, validate=False)
        repair_mesh(mr)
        Va, Fa = extract_submesh_and_extrude(
            mr,
            lambda fc, fn: (fn[:, 1] < -0.20) & (fc[:, 2] >= cat.Z_MIN + 0.005) & (fc[:, 2] <= 1.245),
            offset=0.00065,
            thickness=0.00065,
            target_tris=cat.MAX_TRIS_OVERRIDE.get('ant_rectus_sheath', 2000),
            smooth_iters=3,
            keep_multi=False,
            sid='ant_rectus_sheath',
        )
        add('ant_rectus_sheath', 'Anterior rectus sheath', 'fascia', Va, Fa)

        Vpr, Fpr = extract_submesh_and_extrude(
            mr,
            lambda fc, fn: (fn[:, 1] > 0.20) & (fc[:, 2] >= 1.000) & (fc[:, 2] <= 1.245),
            offset=0.00065,
            thickness=0.00065,
            target_tris=cat.MAX_TRIS_OVERRIDE.get('post_rectus_sheath', 2000),
            smooth_iters=3,
            keep_multi=False,
            sid='post_rectus_sheath',
        )
        add('post_rectus_sheath', 'Posterior rectus sheath', 'fascia', Vpr, Fpr)

    # 4. Parietal peritoneum extracted deep to transversalis fascia (0.60 mm)
    if 'transversalis_fascia__V' in raw.files:
        Vt, Ft = crop_roi(raw['transversalis_fascia__V'], raw['transversalis_fascia__F'], False, bounds_mod=cat)
        if Vt is not None and len(Ft) >= 4:
            mt = trimesh.Trimesh(Vt, Ft, process=True, validate=False)
            trimesh.repair.fix_winding(mt)
            fc_t = np.asarray(mt.triangles_center, np.float64)
            fn_t = np.asarray(mt.face_normals, np.float64)
            # Orient normals inward toward abdominal cavity (origin ~[0, 0.01, z])
            inward = np.column_stack([-fc_t[:, 0], 0.01 - fc_t[:, 1], np.zeros(len(fc_t))])
            flip = np.einsum('ij,ij->i', fn_t, inward) < 0
            if np.mean(flip) > 0.5:
                mt.faces = mt.faces[:, ::-1].copy()
            Vpe, Fpe = extract_submesh_and_extrude(
                mt,
                lambda fc, fn: (fc[:, 0] <= 0.025) & (fc[:, 2] >= cat.Z_MIN + 0.008) & (fc[:, 2] <= 1.21),
                offset=0.0014,
                thickness=0.00060,
                target_tris=cat.MAX_TRIS_OVERRIDE.get('peritoneum', 2600),
                smooth_iters=3,
                keep_multi=False,
                sid='peritoneum',
            )
            add('peritoneum', 'Parietal peritoneum', 'fascia', Vpe, Fpe)

    # 5. Lower/thoracic trapezius (Z-Anatomy 'Descending part of trapezius muscle.r', z=1.12..1.41)
    #    covers T4-T6 over rhomboid_maj in the ESP block view.
    neck_raw_path = os.path.join(CACHE, 'neck_bp_raw.npz')
    if os.path.exists(neck_raw_path):
        neck_raw = np.load(neck_raw_path)
        if 'trapezius_desc__V' in neck_raw.files:
            Vtd, Ftd = crop_roi(neck_raw['trapezius_desc__V'], neck_raw['trapezius_desc__F'], True, bounds_mod=cat)
            if Vtd is not None and len(Ftd) >= 4:
                Vtd, Ftd = simplify_cap_watertight(
                    Vtd, Ftd, cat.MAX_TRIS_OVERRIDE.get('trapezius_desc', 4000),
                    require_wt=True, cat='muscle', sid='trapezius_desc',
                )
                add('trapezius_desc', 'Trapezius', 'muscle', Vtd, Ftd)

    # 6. Segmental peripheral nerves: Subcostal n. (T12), Thoracic dorsal rami (T4-T8),
    #    Lateral cutaneous intercostal branches (SAP/PECS plane), Anterior cutaneous intercostal branches (RSB plane)
    from author_spine_pain import swept_tube

    def add_multi_nerve(sid, title, branch_pts, radius):
        parts = []
        rad_lists = []
        for pts in branch_pts:
            if len(pts) >= 2:
                r_arr = np.linspace(radius * 1.08, radius * 0.88, len(pts))
                Vt_b, Ft_b = swept_tube(pts, r_arr, n_seg=12)
                parts.append(trimesh.Trimesh(Vt_b, Ft_b, process=False))
                rad_lists.append(r_arr)
        if not parts:
            return
        comb = trimesh.util.concatenate(parts) if len(parts) > 1 else parts[0]
        Vc_n, Fc_n = simplify_cap_watertight(
            np.asarray(comb.vertices, np.float64), np.asarray(comb.faces, np.int64),
            cat.MAX_TRIS_OVERRIDE.get(sid, 1800), require_wt=True, cat='nerve', allow_remesh=False, sid=sid,
        )
        record_curve(sid, 'nerve', [p for p in branch_pts if len(p) >= 2], rad_lists)
        add(sid, title, 'nerve', Vc_n, Fc_n)

    if 'rib12__V' in raw.files:
        Vr12, _ = crop_roi(raw['rib12__V'], raw['rib12__F'], True, bounds_mod=cat)
        if Vr12 is not None and len(Vr12) >= 12:
            xs12 = np.linspace(float(Vr12[:, 0].max()) - 0.004, float(Vr12[:, 0].min()) + 0.004, 8)
            pts12 = []
            for x0 in xs12:
                m = Vr12[np.abs(Vr12[:, 0] - x0) < 0.010]
                if len(m):
                    pts12.append([x0, float(np.median(m[:, 1])) - 0.0020, float(np.percentile(m[:, 2], 12)) - 0.0042])
            if len(pts12) >= 4:
                add_multi_nerve('subcostal_n', 'Subcostal nerve (T12)', [pts12], 0.0015)

    dorsal_branches = []
    for tv_id in ('t4', 't5', 't6', 't7', 't8'):
        if f'{tv_id}__V' in raw.files:
            Vt_v, _ = crop_roi(raw[f'{tv_id}__V'], raw[f'{tv_id}__F'], True, bounds_mod=cat)
            if Vt_v is not None and len(Vt_v):
                tp = Vt_v[(Vt_v[:, 0] < -0.018) & (Vt_v[:, 0] > -0.038)]
                if len(tp) >= 6:
                    ytp = float(np.percentile(tp[:, 1], 88))
                    ztp = float(np.median(tp[:, 2]))
                    xtp = float(np.median(tp[:, 0]))
                    dorsal_branches.append([
                        [-0.016, ytp - 0.0035, ztp + 0.0025],
                        [xtp + 0.002, ytp + 0.0022, ztp + 0.0005],
                        [xtp - 0.003, ytp + 0.0030, ztp - 0.0065],
                        [xtp - 0.006, ytp + 0.0055, ztp - 0.0135],
                    ])
    add_multi_nerve('thoracic_dorsal_rami', 'Thoracic dorsal rami (T4-T8)', dorsal_branches, 0.0014)

    if 'serratus_ant__V' in raw.files:
        Vsa, _ = crop_roi(raw['serratus_ant__V'], raw['serratus_ant__F'], True, bounds_mod=cat)
        if Vsa is not None and len(Vsa):
            lat_branches = []
            for rb_id in ('rib3', 'rib4', 'rib5', 'rib6'):
                if f'{rb_id}__V' not in raw.files:
                    continue
                Vrb, _ = crop_roi(raw[f'{rb_id}__V'], raw[f'{rb_id}__F'], True, bounds_mod=cat)
                if Vrb is None or not len(Vrb):
                    continue
                r_lat = Vrb[Vrb[:, 0] < -0.105]
                if len(r_lat) < 6:
                    continue
                zr = float(np.median(r_lat[:, 2])) - 0.003
                sa_z = Vsa[(np.abs(Vsa[:, 2] - zr) < 0.018) & (Vsa[:, 1] > -0.04) & (Vsa[:, 1] < 0.04)]
                if len(sa_z) >= 8:
                    xl = float(np.percentile(sa_z[:, 0], 4))
                    yc = float(np.median(sa_z[:, 1]))
                    lat_branches.append([
                        [xl + 0.006, yc + 0.012, zr - 0.001],
                        [xl - 0.0022, yc + 0.002, zr - 0.003],
                        [xl - 0.0028, yc - 0.012, zr - 0.005],
                        [xl + 0.005, yc - 0.025, zr - 0.007],
                    ])
            add_multi_nerve('lat_cut_intercostal_n', 'Lateral cutaneous intercostal nerves', lat_branches, 0.0014)

    if 'rectus_abd__V' in raw.files:
        Vra, _ = crop_roi(raw['rectus_abd__V'], raw['rectus_abd__F'], True, bounds_mod=cat)
        if Vra is not None and len(Vra):
            ant_branches = []
            for za in (1.185, 1.150, 1.115, 1.080):
                ra_z = Vra[np.abs(Vra[:, 2] - za) < 0.016]
                if len(ra_z) >= 8:
                    x_lat = float(np.percentile(ra_z[:, 0], 6))
                    x_med = float(np.percentile(ra_z[:, 0], 62))
                    y_post = float(np.percentile(ra_z[:, 1], 88))
                    y_ant = float(np.percentile(ra_z[:, 1], 16))
                    ant_branches.append([
                        [x_lat - 0.006, y_post - 0.001, za + 0.003],
                        [x_lat + 0.008, y_post - 0.0018, za],
                        [x_med, y_post - 0.0025, za - 0.002],
                        [x_med + 0.006, y_ant + 0.002, za - 0.004],
                    ])
            add_multi_nerve('ant_cut_intercostal_n', 'Anterior cutaneous thoracoabdominal nerves', ant_branches, 0.0014)

    # 7. Original Visible-Human-Female-referenced Procedural Right Kidney (clean-room, zero Z-Anatomy asset)
    #    Positioned strictly retroperitoneally against quadratus lumborum, psoas major, 12th rib & subhepatic recess:
    #    adult dimensions ~104 mm length x 55 mm width x 43 mm AP thickness, concave medial renal hilum.
    from scipy.ndimage import binary_closing, binary_dilation, binary_fill_holes, gaussian_filter
    from process_neck_bp import clean_manifold_components

    h_k = 0.0014
    lo_k = np.array([-0.105, -0.032, 1.028], dtype=np.float64)
    hi_k = np.array([-0.015, 0.048, 1.158], dtype=np.float64)
    sh_k = tuple(np.ceil((hi_k - lo_k) / h_k).astype(int) + 1)
    xk = lo_k[0] + (np.arange(sh_k[0]) + 0.5) * h_k
    yk = lo_k[1] + (np.arange(sh_k[1]) + 0.5) * h_k
    zk = lo_k[2] + (np.arange(sh_k[2]) + 0.5) * h_k
    Xk, Yk, Zk = np.meshgrid(xk, yk, zk, indexing='ij')

    # Local anatomical kidney frame: centered at [-0.056, 0.006, 1.094], tilted superior-medial & anterior-medial
    kc = np.array([-0.056, 0.006, 1.094], dtype=np.float64)
    dX, dY, dZ = Xk - kc[0], Yk - kc[1], Zk - kc[2]
    # Rotate around Y (lateral tilt ~12 deg so upper pole sits closer to T12/L1) and around Z (~24 deg hilum forward)
    cy, sy = np.cos(-0.21), np.sin(-0.21)
    u1 = cy * dX + sy * dZ
    w1 = -sy * dX + cy * dZ
    v1 = dY
    cz, sz = np.cos(0.42), np.sin(0.42)
    u = cz * u1 - sz * v1   # +u = medial (toward IVC/hilum), -u = lateral convex border
    v = sz * u1 + cz * v1   # +v = posterior, -v = anterior
    w = w1                  # +w = superior pole, -w = inferior pole

    # Bean curvature: center bowed laterally (-u) near poles and concave medial renal hilum at u > 0, |w| < 0.025
    wn = np.clip(w / 0.052, -1.0, 1.0)
    u_bow = u + 0.0075 * (1.0 - wn * wn)
    rx_k = 0.0265 * (1.0 - 0.14 * wn * wn)
    ry_k = 0.0215 * (1.0 - 0.12 * wn * wn)
    rz_k = 0.0520
    # Smooth ellipsoidal cortex
    f_ell = (u_bow / rx_k) ** 2 + (v / ry_k) ** 2 + (w / rz_k) ** 2
    # Medial renal hilum notch indentation (u > 0.004, |v| < 0.012, |w| < 0.022)
    hilum = np.exp(-((np.maximum(0.0, 0.018 - u_bow)) / 0.010) ** 2 - (v / 0.010) ** 2 - (w / 0.017) ** 2)
    g_kid = (f_ell + 0.72 * hilum) <= 1.0

    # Carve >= 1.2 mm clearance against neighboring bones, liver, diaphragm, and retroperitoneal muscles
    block_k = np.zeros(sh_k, dtype=bool)
    for b_sid in ('quad_lumb', 'psoas_major', 'liver', 'diaphragm', 'rib11', 'rib12', 'l1', 'l2', 'l3'):
        if f'{b_sid}__V' in raw.files:
            Vb, Fb = crop_roi(raw[f'{b_sid}__V'], raw[f'{b_sid}__F'], True, bounds_mod=cat)
            if Vb is not None and len(Fb) >= 4:
                mb = trimesh.Trimesh(Vb, Fb, process=True, validate=False)
                pts_b, _ = trimesh.sample.sample_surface(mb, 50000, seed=5)
                pts_b = np.vstack([pts_b, np.asarray(mb.vertices)])
                ijk_b = np.floor((pts_b - lo_k) / h_k).astype(int)
                ok_b = np.all((ijk_b >= 0) & (ijk_b < np.asarray(sh_k)), axis=1)
                gb = np.zeros(sh_k, dtype=bool)
                gb[tuple(ijk_b[ok_b].T)] = True
                gb = binary_closing(gb, iterations=1)
                for kz in range(sh_k[2]):
                    gb[:, :, kz] = binary_fill_holes(gb[:, :, kz])
                block_k |= binary_dilation(gb, iterations=1)
    g_kid = binary_closing(g_kid & ~block_k, iterations=1)
    g_kid = binary_fill_holes(g_kid)
    if g_kid.sum() > 100:
        fld_k = gaussian_filter(np.pad(g_kid, 2).astype(np.float32), sigma=0.95)
        Vk, Fk, _, _ = marching_cubes(fld_k, level=0.5, spacing=(h_k, h_k, h_k))
        Vk = Vk - 2 * h_k + lo_k + 0.5 * h_k
        mk = trimesh.Trimesh(Vk, Fk, process=True, validate=False)
        repair_mesh(mk)
        if mk.volume < 0:
            mk.faces = mk.faces[:, ::-1].copy()
        mk = clean_manifold_components(mk, keep_multi=False)
        trimesh.smoothing.filter_taubin(mk, lamb=0.45, nu=-0.48, iterations=5)
        Vk, Fk = simplify_cap_watertight(
            np.asarray(mk.vertices, np.float64), np.asarray(mk.faces, np.int64),
            cat.MAX_TRIS_OVERRIDE.get('kidney', 2200), require_wt=True, cat='gland', sid='kidney',
        )
        add('kidney', 'Right kidney', 'gland', Vk, Fk)

    np.savez_compressed(os.path.join(CACHE, 'thorax_abd_authored.npz'), **arrays)
    with open(os.path.join(CACHE, 'thorax_abd_authored.json'), 'w') as fp:
        json.dump({'structures': meta_list}, fp, indent=1)
    with open(os.path.join(CACHE, 'thorax_abd_authored_curves.json'), 'w') as fp:
        json.dump({'curves': authored_curves}, fp, indent=1)
    print(f'[author_thorax_abd] DONE {len(meta_list)} authored structures')


if __name__ == '__main__':
    main()
