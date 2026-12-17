"""Author neuraxial & pain structures for spine_pain pod:
  - thecal_sac: CSF-filled dural sac extending L1..S2 strictly inside vertebral canal
  - spinal_dura: outer hyperechoic dura mater envelope wrapping thecal_sac
  - sacrococcygeal_lig: superficial posterior sacrococcygeal ligament spanning sacral hiatus
  - l4_medial_branch: L4 medial branch coursing at L5 SAP / L5 TP junction groove
  - l5_dorsal_ramus: L5 dorsal ramus coursing at S1 SAP / sacral ala groove
  - cauda_equina: mirrored bilaterally so caudal/neuraxial planes show symmetric rootlets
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

import catalog_spine_pain as cat  # noqa: E402
from process_pod import crop_roi  # noqa: E402
from process_neck_bp import simplify_cap_watertight, repair_mesh, clean_manifold_components  # noqa: E402


def swept_hollow_tube(pts, r_in, r_out, n_seg=24):
    """Build 100% closed strictly manifold hollow elliptical annulus tube along polyline pts."""
    pts = np.asarray(pts, dtype=np.float64)
    ri = np.asarray(r_in, dtype=np.float64)
    ro = np.asarray(r_out, dtype=np.float64)
    tang = np.zeros_like(pts)
    tang[0] = pts[1] - pts[0]
    tang[-1] = pts[-1] - pts[-2]
    if len(pts) > 2:
        tang[1:-1] = pts[2:] - pts[:-2]
    tang /= np.maximum(np.linalg.norm(tang, axis=1, keepdims=True), 1e-9)

    thetas = np.linspace(0, 2 * np.pi, n_seg, endpoint=False)
    rings_out, rings_in = [], []
    for i, (p, t) in enumerate(zip(pts, tang)):
        ref_u = np.array([1.0, 0.0, 0.0]) if abs(t[0]) < 0.7 else np.array([0.0, 1.0, 0.0])
        u = ref_u - np.dot(ref_u, t) * t
        u /= np.linalg.norm(u)
        v = np.cross(t, u)
        v /= np.linalg.norm(v)
        c, s = np.cos(thetas)[:, None], np.sin(thetas)[:, None]
        rings_out.append(p[None, :] + ro[i, 0] * c * u[None, :] + ro[i, 1] * s * v[None, :])
        rings_in.append(p[None, :] + ri[i, 0] * c * u[None, :] + ri[i, 1] * s * v[None, :])

    n_rings = len(pts)
    V_out = np.vstack(rings_out)
    V_in = np.vstack(rings_in)
    off = len(V_out)
    V = np.vstack([V_out, V_in])
    faces = []
    for r in range(n_rings - 1):
        b0, b1 = r * n_seg, (r + 1) * n_seg
        i0, i1 = off + b0, off + b1
        for j in range(n_seg):
            jn = (j + 1) % n_seg
            faces.append([b0 + j, b1 + j, b1 + jn])
            faces.append([b0 + j, b1 + jn, b0 + jn])
            faces.append([i0 + j, i1 + jn, i1 + j])
            faces.append([i0 + j, i0 + jn, i1 + jn])
    top_o = (n_rings - 1) * n_seg
    top_i = off + top_o
    for j in range(n_seg):
        jn = (j + 1) % n_seg
        faces.append([j, jn, off + jn])
        faces.append([j, off + jn, off + j])
        faces.append([top_o + j, top_i + j, top_i + jn])
        faces.append([top_o + j, top_i + jn, top_o + jn])

    m = trimesh.Trimesh(V, np.array(faces, dtype=np.int64), process=True, validate=False)
    repair_mesh(m)
    if m.volume < 0:
        m.faces = m.faces[:, ::-1].copy()
    return np.asarray(m.vertices, np.float64), np.asarray(m.faces, np.int64)


def swept_tube(pts, radii, n_seg=18):
    """Build closed watertight tube mesh along polyline pts with per-point radius (rx, ry)."""
    pts = np.asarray(pts, dtype=np.float64)
    if np.ndim(radii[0]) == 0:
        rx = np.asarray(radii, dtype=np.float64)
        ry = rx
    else:
        arr = np.asarray(radii, dtype=np.float64)
        rx, ry = arr[:, 0], arr[:, 1]

    tang = np.zeros_like(pts)
    tang[0] = pts[1] - pts[0]
    tang[-1] = pts[-1] - pts[-2]
    if len(pts) > 2:
        tang[1:-1] = pts[2:] - pts[:-2]
    tang /= np.maximum(np.linalg.norm(tang, axis=1, keepdims=True), 1e-9)

    ref = np.array([1.0, 0.0, 0.0])
    verts = []
    faces = []
    thetas = np.linspace(0, 2 * np.pi, n_seg, endpoint=False)
    for i, (p, t) in enumerate(zip(pts, tang)):
        if abs(np.dot(t, ref)) > 0.9:
            ref_u = np.array([0.0, 1.0, 0.0])
        else:
            ref_u = ref
        if abs(t[0]) < 0.7:
            u = np.array([1.0, 0.0, 0.0]) - np.dot([1.0, 0.0, 0.0], t) * t
        else:
            u = ref_u - np.dot(ref_u, t) * t
        u /= np.linalg.norm(u)
        v = np.cross(t, u)
        v /= np.linalg.norm(v)
        ring = p[None, :] + (rx[i] * np.cos(thetas))[:, None] * u[None, :] + (ry[i] * np.sin(thetas))[:, None] * v[None, :]
        verts.append(ring)

    n_rings = len(pts)
    for r in range(n_rings - 1):
        b0 = r * n_seg
        b1 = (r + 1) * n_seg
        for j in range(n_seg):
            jn = (j + 1) % n_seg
            faces.append([b0 + j, b1 + jn, b1 + j])
            faces.append([b0 + j, b0 + jn, b1 + jn])

    V = np.vstack(verts)
    c_bot = len(V)
    c_top = len(V) + 1
    V = np.vstack([V, pts[0:1], pts[-1:]])
    for j in range(n_seg):
        jn = (j + 1) % n_seg
        faces.append([c_bot, j, jn])
        b = (n_rings - 1) * n_seg
        faces.append([c_top, b + j, b + jn])

    m = trimesh.Trimesh(V, np.array(faces, dtype=np.int64), process=True, validate=False)
    trimesh.repair.fix_normals(m)
    repair_mesh(m)
    if not m.is_winding_consistent:
        trimesh.repair.fix_normals(m)
    if m.volume < 0:
        m.faces = m.faces[:, ::-1].copy()
    return np.asarray(m.vertices, np.float64), np.asarray(m.faces, np.int64)


def canal_center_y(raw, z_samples):
    """Compute true spinal canal Y directly between post_long_lig (anterior wall) and lig_flavum / cauda_equina (posterior wall)."""
    v_pll = raw['post_long_lig__V'] if 'post_long_lig__V' in raw.files else None
    v_lf = raw['lig_flavum__V'] if 'lig_flavum__V' in raw.files else None
    v_ce = raw['cauda_equina__V'] if 'cauda_equina__V' in raw.files else None
    ys = []
    for z in z_samples:
        y_ant = None
        y_post = None
        if v_pll is not None:
            b = v_pll[(np.abs(v_pll[:, 2] - z) < 0.018) & (np.abs(v_pll[:, 0]) < 0.014)]
            if len(b):
                y_ant = float(np.median(b[:, 1]))
        if v_lf is not None:
            b = v_lf[(np.abs(v_lf[:, 2] - z) < 0.018) & (np.abs(v_lf[:, 0]) < 0.014)]
            if len(b):
                y_post = float(np.quantile(b[:, 1], 0.25))
        if y_ant is not None and y_post is not None:
            yc = 0.5 * (y_ant + y_post)
        elif y_ant is not None:
            yc = y_ant + 0.0065
        elif v_ce is not None:
            b = v_ce[np.abs(v_ce[:, 2] - z) < 0.018]
            yc = float(np.quantile(b[:, 1], 0.55)) if len(b) else 0.045
        else:
            yc = 0.032
        ys.append(float(np.clip(yc, 0.022, 0.064)))
    return np.array(ys)


def main():
    raw = np.load(os.path.join(CACHE, 'spine_pain_raw.npz'))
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
        print(f'[author_spine_pain] {sid:22s} ({category}) V={len(V)} F={len(F)}')

    vert_verts = []
    bones = {}
    for k in ('t12', 'l1', 'l2', 'l3', 'l4', 'l5', 'sacrum', 'coccyx'):
        if f'{k}__V' in raw.files:
            V, F = crop_roi(raw[f'{k}__V'], raw[f'{k}__F'], True, bounds_mod=cat)
            bones[k] = trimesh.Trimesh(V, F, process=True, validate=False)
            vert_verts.append(np.asarray(bones[k].vertices))

    # 1. Thecal sac (CSF) & outer Spinal Dura (z = 0.918 [S2] -> 1.148 [T12])
    if vert_verts:
        zs = np.linspace(0.918, 1.148, 28)
        ys = canal_center_y(raw, zs)
        for _ in range(3):
            ys[1:-1] = 0.25 * ys[:-2] + 0.5 * ys[1:-1] + 0.25 * ys[2:]
        pts = np.column_stack([np.zeros_like(zs), ys, zs])

        t = (zs - 0.918) / (1.148 - 0.918)
        rx_in = 0.0038 + 0.0044 * np.clip(t * 2.2, 0.0, 1.0)
        ry_in = 0.0030 + 0.0032 * np.clip(t * 2.2, 0.0, 1.0)
        r_in = np.column_stack([rx_in, ry_in])

        Vt, Ft = swept_tube(pts, r_in, n_seg=20)
        Vt, Ft = simplify_cap_watertight(Vt, Ft, cat.MAX_TRIS_OVERRIDE.get('thecal_sac', 2400), require_wt=True, cat='capsule', sid='thecal_sac')
        add('thecal_sac', 'Thecal sac (CSF)', 'capsule', Vt, Ft)

        # Analytic strictly manifold hollow dural tube (+0.15 mm .. +0.85 mm outside thecal_sac)
        r_d_in = np.column_stack([rx_in + 0.00015, ry_in + 0.00015])
        r_d_out = np.column_stack([rx_in + 0.00085, ry_in + 0.00085])
        Vsd, Fsd = swept_hollow_tube(pts, r_d_in, r_d_out, n_seg=24)
        Vsd, Fsd = simplify_cap_watertight(Vsd, Fsd, cat.MAX_TRIS_OVERRIDE.get('spinal_dura', 2400), require_wt=True, cat='fascia', sid='spinal_dura')
        add('spinal_dura', 'Spinal dura mater', 'fascia', Vsd, Fsd)

    # 2. Posterior sacrococcygeal ligament over sacral hiatus (Z ~ 0.855..0.908), thin 0.85 mm sheet
    if 'sacrum' in bones:
        from sheet_utils import extrude_surface_to_thin_sheet
        sv = np.asarray(bones['sacrum'].vertices)
        hiatus = sv[(sv[:, 2] >= 0.862) & (sv[:, 2] <= 0.912) & (np.abs(sv[:, 0]) < 0.020)]
        y_hiatus = float(np.quantile(hiatus[:, 1], 0.92)) if len(hiatus) else 0.088
        nu, nz = 24, 24
        us = np.linspace(-1.0, 1.0, nu)
        zs_sc = np.linspace(0.858, 0.904, nz)
        U, Zg = np.meshgrid(us, zs_sc, indexing='ij')
        wg = 0.0125 - 0.0025 * ((0.905 - Zg) / 0.050)
        Xg = U * wg
        Yg = y_hiatus + 0.0022 * np.maximum(0.0, 1.0 - U * U)
        V_mid = np.column_stack([Xg.ravel(), Yg.ravel(), Zg.ravel()])
        F_mid = []
        for i in range(nu - 1):
            for j in range(nz - 1):
                a, b = i * nz + j, (i + 1) * nz + j
                c, d = a + 1, b + 1
                F_mid += [[a, b, d], [a, d, c]]
        Vscl, Fscl = extrude_surface_to_thin_sheet(
            V_mid, np.asarray(F_mid, dtype=np.int64),
            thickness=0.00085, target_tris=cat.MAX_TRIS_OVERRIDE.get('sacrococcygeal_lig', 1600),
            keep_multi=False, sid='sacrococcygeal_lig',
        )
        add('sacrococcygeal_lig', 'Sacrococcygeal ligament', 'ligament', Vscl, Fscl)

    # 3. Mirror Cauda Equina bilaterally (.r + mirrored .l) cleanly inside lower canal
    if 'cauda_equina__V' in raw.files:
        Vc, Fc = crop_roi(raw['cauda_equina__V'], raw['cauda_equina__F'], True, bounds_mod=cat)
        if Vc is not None and len(Fc) >= 4:
            mc_r = clean_manifold_components(trimesh.Trimesh(Vc, Fc, process=True, validate=False), keep_multi=True)
            Vr, Fr = np.asarray(mc_r.vertices, np.float64), np.asarray(mc_r.faces, np.int64)
            Vc_l = Vr.copy()
            Vc_l[:, 0] = -Vc_l[:, 0]
            Fc_l = Fr[:, ::-1].copy()
            m_both = trimesh.util.concatenate([
                trimesh.Trimesh(Vr, Fr, process=False),
                trimesh.Trimesh(Vc_l, Fc_l, process=False),
            ])
            Vce, Fce = simplify_cap_watertight(
                np.asarray(m_both.vertices), np.asarray(m_both.faces),
                cat.MAX_TRIS_OVERRIDE.get('cauda_equina', 2200), require_wt=True, cat='nerve', sid='cauda_equina',
            )
            add('cauda_equina', 'Cauda equina', 'nerve', Vce, Fce)

    # 4. L4 Medial Branch (bilateral: L5 SAP-TP groove)
    if 'l5' in bones:
        v5 = np.asarray(bones['l5'].vertices)
        for side in ('r', 'l'):
            sx = -1.0 if side == 'r' else 1.0
            m_side = (v5[:, 0] < -0.016) & (v5[:, 0] > -0.032) if side == 'r' else (v5[:, 0] > 0.016) & (v5[:, 0] < 0.032)
            tp5 = v5[m_side & (v5[:, 2] > 0.975)]
            y_tp = float(np.median(tp5[:, 1])) if len(tp5) else 0.056
            z_tp = float(np.median(tp5[:, 2])) if len(tp5) else 0.986
            p_mbb = np.array([
                [sx * 0.016, y_tp - 0.008, z_tp + 0.022],
                [sx * 0.020, y_tp - 0.002, z_tp + 0.012],
                [sx * 0.022, y_tp + 0.002, z_tp + 0.003],
                [sx * 0.021, y_tp + 0.006, z_tp - 0.006],
                [sx * 0.018, y_tp + 0.010, z_tp - 0.015],
            ])
            r_mbb = [0.00145, 0.00140, 0.00135, 0.00125, 0.00110]
            sid = 'l4_medial_branch' if side == 'r' else 'l4_medial_branch_l'
            lbl = 'L4 medial branch (R)' if side == 'r' else 'L4 medial branch (L)'
            Vmb, Fmb = swept_tube(p_mbb, r_mbb, n_seg=14)
            Vmb, Fmb = simplify_cap_watertight(Vmb, Fmb, cat.MAX_TRIS_OVERRIDE.get(sid, 1400), require_wt=True, cat='nerve', sid=sid)
            record_curve(sid, 'nerve', [p_mbb], [r_mbb])
            add(sid, lbl, 'nerve', Vmb, Fmb)

    # 5. L5 Dorsal Ramus (bilateral: S1 SAP / sacral ala groove)
    if 'sacrum' in bones:
        vs = np.asarray(bones['sacrum'].vertices)
        for side in ('r', 'l'):
            sx = -1.0 if side == 'r' else 1.0
            m_side = (vs[:, 0] < -0.016) & (vs[:, 0] > -0.034) if side == 'r' else (vs[:, 0] > 0.016) & (vs[:, 0] < 0.034)
            ala = vs[m_side & (vs[:, 2] > 0.950)]
            y_ala = float(np.median(ala[:, 1])) if len(ala) else 0.048
            z_ala = float(np.median(ala[:, 2])) if len(ala) else 0.966
            p_l5 = np.array([
                [sx * 0.017, y_ala - 0.006, z_ala + 0.018],
                [sx * 0.021, y_ala - 0.001, z_ala + 0.008],
                [sx * 0.023, y_ala + 0.003, z_ala + 0.000],
                [sx * 0.022, y_ala + 0.007, z_ala - 0.010],
                [sx * 0.019, y_ala + 0.010, z_ala - 0.018],
            ])
            r_l5 = [0.00145, 0.00140, 0.00135, 0.00125, 0.00110]
            sid = 'l5_dorsal_ramus' if side == 'r' else 'l5_dorsal_ramus_l'
            lbl = 'L5 dorsal ramus (R)' if side == 'r' else 'L5 dorsal ramus (L)'
            Vl5, Fl5 = swept_tube(p_l5, r_l5, n_seg=14)
            Vl5, Fl5 = simplify_cap_watertight(Vl5, Fl5, cat.MAX_TRIS_OVERRIDE.get(sid, 1400), require_wt=True, cat='nerve', sid=sid)
            record_curve(sid, 'nerve', [p_l5], [r_l5])
            add(sid, lbl, 'nerve', Vl5, Fl5)

    # 6. L1, L2 & L3 Medial Branches (bilateral L2, L3 & L4 SAP-TP grooves)
    for mb_base, mb_label_base, bone_key, z_def in (
        ('l1_medial_branch', 'L1 medial branch', 'l2', 1.084),
        ('l2_medial_branch', 'L2 medial branch', 'l3', 1.051),
        ('l3_medial_branch', 'L3 medial branch', 'l4', 1.016),
    ):
        if bone_key in bones:
            vb = np.asarray(bones[bone_key].vertices)
            for side in ('r', 'l'):
                sx = -1.0 if side == 'r' else 1.0
                m_side = (vb[:, 0] < -0.015) & (vb[:, 0] > -0.034) if side == 'r' else (vb[:, 0] > 0.015) & (vb[:, 0] < 0.034)
                tp = vb[m_side]
                y_tp_b = float(np.median(tp[:, 1])) if len(tp) else 0.036
                z_tp_b = float(np.median(tp[:, 2])) if len(tp) else z_def
                p_b = np.array([
                    [sx * 0.016, y_tp_b - 0.008, z_tp_b + 0.020],
                    [sx * 0.020, y_tp_b - 0.002, z_tp_b + 0.011],
                    [sx * 0.022, y_tp_b + 0.002, z_tp_b + 0.002],
                    [sx * 0.021, y_tp_b + 0.006, z_tp_b - 0.007],
                    [sx * 0.018, y_tp_b + 0.010, z_tp_b - 0.015],
                ])
                r_b = [0.00135, 0.00130, 0.00125, 0.00115, 0.00105]
                mb_sid = mb_base if side == 'r' else f'{mb_base}_l'
                mb_label = f'{mb_label_base} (R)' if side == 'r' else f'{mb_label_base} (L)'
                V_mb, F_mb = swept_tube(p_b, r_b, n_seg=12)
                V_mb, F_mb = simplify_cap_watertight(
                    V_mb, F_mb, cat.MAX_TRIS_OVERRIDE.get(mb_sid, 1400),
                    require_wt=True, cat='articular_nerve', sid=mb_sid,
                )
                record_curve(mb_sid, 'articular_nerve', [p_b], [r_b])
                add(mb_sid, mb_label, 'articular_nerve', V_mb, F_mb)

    # 7. S1-S3 Lateral Sacral Branches (bilateral dorsal sacral foramina lateral edge toward SIJ)
    if 'sacrum' in bones:
        vs = np.asarray(bones['sacrum'].vertices)
        for side in ('r', 'l'):
            sx = -1.0 if side == 'r' else 1.0
            lat_parts = []
            lat_pts_all, lat_rad_all = [], []
            for z_sac in (0.946, 0.928, 0.910):
                m_side = (vs[:, 0] < -0.018) & (vs[:, 0] > -0.048) if side == 'r' else (vs[:, 0] > 0.018) & (vs[:, 0] < 0.048)
                s_band = vs[(np.abs(vs[:, 2] - z_sac) < 0.008) & m_side]
                if len(s_band):
                    y_sac = float(np.percentile(s_band[:, 1], 88)) + 0.0018
                    p_lat = np.array([
                        [sx * 0.021, y_sac - 0.002, z_sac + 0.002],
                        [sx * 0.030, y_sac + 0.001, z_sac],
                        [sx * 0.039, y_sac + 0.002, z_sac - 0.003],
                        [sx * 0.046, y_sac - 0.001, z_sac - 0.006],
                    ])
                    r_lat = [0.00135, 0.00125, 0.00115, 0.00100]
                    Vl_b, Fl_b = swept_tube(p_lat, r_lat, n_seg=12)
                    lat_parts.append(trimesh.Trimesh(Vl_b, Fl_b, process=False))
                    lat_pts_all.append(p_lat)
                    lat_rad_all.append(r_lat)
            if lat_parts:
                sid = 's1_s3_lat_branches' if side == 'r' else 's1_s3_lat_branches_l'
                lbl = 'S1-S3 lateral sacral branches (R)' if side == 'r' else 'S1-S3 lateral sacral branches (L)'
                m_lat = trimesh.util.concatenate(lat_parts) if len(lat_parts) > 1 else lat_parts[0]
                Vsl, Fsl = simplify_cap_watertight(
                    np.asarray(m_lat.vertices, np.float64), np.asarray(m_lat.faces, np.int64),
                    cat.MAX_TRIS_OVERRIDE.get(sid, 1600),
                    require_wt=True, cat='articular_nerve', sid=sid,
                )
                record_curve(sid, 'articular_nerve', lat_pts_all, lat_rad_all)
                add(sid, lbl, 'articular_nerve', Vsl, Fsl)

    # 8. Lumbar paraspinal intermuscular septum (bilateral: separates Multifidus from Longissimus)
    from sheet_utils import extract_submesh_and_extrude
    for side in ('r', 'l'):
        m_key = f'multifidus_{side}'
        sid = f'intermuscular_septum_lumbar_{side}'
        lbl = f'Lumbar intermuscular septum ({side.upper()})'
        if f'{m_key}__V' in raw.files:
            Vm, Fm = crop_roi(raw[f'{m_key}__V'], raw[f'{m_key}__F'], True, bounds_mod=cat)
            if Vm is not None and len(Fm) >= 12:
                mm = trimesh.Trimesh(Vm, Fm, process=True, validate=False)
                repair_mesh(mm)
                try:
                    if side == 'r':
                        mask_fn = lambda fc, fn: (fn[:, 0] < -0.25) & (fc[:, 2] >= 0.92) & (fc[:, 2] <= 1.12)
                    else:
                        mask_fn = lambda fc, fn: (fn[:, 0] > 0.25) & (fc[:, 2] >= 0.92) & (fc[:, 2] <= 1.12)
                    Vis, Fis = extract_submesh_and_extrude(
                        mm,
                        mask_fn,
                        offset=0.0004,
                        thickness=0.00055,
                        target_tris=cat.MAX_TRIS_OVERRIDE.get(sid, 1400),
                        smooth_iters=3,
                        keep_multi=False,
                        sid=sid,
                    )
                    add(sid, lbl, 'fascia', Vis, Fis)
                except Exception as e:
                    print(f'[author_spine_pain] {sid} skipped:', e)

    # 9. Clean-room bilateral Kidneys, Renal Sinus, Renal Pelvis & Perirenal (Gerota's) Fascia
    # Lazily imported inside main() only so top-level `from author_spine_pain import swept_tube` has zero circular imports.
    try:
        from author_thorax_abd import build_cleanroom_kidney
    except Exception as e:
        build_cleanroom_kidney = None
        print('[author_spine_pain] clean-room kidney helper unavailable:', e)

    if build_cleanroom_kidney is not None:
        neighbor_meshes = {}
        for nb_sid in (
            'quad_lumb_r', 'quad_lumb_l', 'psoas_r', 'psoas_l',
            'l1', 'l2', 'l3', 'ascending_colon', 'descending_colon', 'duodenum', 'pancreas',
        ):
            if f'{nb_sid}__V' in raw.files:
                Vnb, Fnb = crop_roi(raw[f'{nb_sid}__V'], raw[f'{nb_sid}__F'], True, bounds_mod=cat)
                if Vnb is not None and len(Fnb) >= 4:
                    neighbor_meshes[nb_sid] = trimesh.Trimesh(Vnb, Fnb, process=True, validate=False)
        for side in ('r', 'l'):
            k_structs, k_arrays = [], {}
            build_cleanroom_kidney(
                side, k_structs, k_arrays, raw=raw, neighbor_meshes=neighbor_meshes,
            )
            for ks in k_structs:
                raw_id = ks['id']
                out_id = 'kidney_r' if raw_id == 'kidney' else raw_id
                Vk = k_arrays[f'{raw_id}__V']
                Fk = k_arrays[f'{raw_id}__F']
                add(out_id, ks['name'], ks['category'], Vk, Fk)

    np.savez_compressed(os.path.join(CACHE, 'spine_pain_authored.npz'), **arrays)
    with open(os.path.join(CACHE, 'spine_pain_authored.json'), 'w') as fp:
        json.dump({'structures': meta_list}, fp, indent=1)
    with open(os.path.join(CACHE, 'spine_pain_authored_curves.json'), 'w') as fp:
        json.dump({'curves': authored_curves}, fp, indent=1)
    print(f'[author_spine_pain] DONE {len(meta_list)} authored structures')


if __name__ == '__main__':
    main()
