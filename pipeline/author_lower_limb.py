"""Author lower_limb specialty fascia/sheath/nerve targets:
  - vasoadductor_mem: subsartorial (vastoadductor) membrane roofing the adductor canal
  - nvm: nerve to vastus medialis anterolateral to femoral artery in adductor canal
  - vl_paraneural: Vloka's common paraneural sheath enveloping tibial & common fibular divisions
"""
import json
import os
import sys
import numpy as np
import trimesh
from scipy.ndimage import distance_transform_edt, gaussian_filter
from skimage.measure import marching_cubes

PIPE_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(PIPE_DIR)
CACHE = os.path.join(ROOT, '.cache')
sys.path.insert(0, PIPE_DIR)

import catalog_lower_limb as cat  # noqa: E402
from process_pod import crop_roi  # noqa: E402
from process_neck_bp import simplify_cap_watertight, repair_mesh  # noqa: E402
from sheet_utils import extract_submesh_and_extrude  # noqa: E402
from author_spine_pain import swept_tube  # noqa: E402


def hollow_ellipse_sheath(slices, wall_thick=0.00055, n_seg=24):
    """Build a closed watertight hollow elliptical sheath around aligned nerve slices.

    slices: list of (center3, major_dir2, r_in_major, r_in_minor)
    """
    n = len(slices)
    ang = np.linspace(0.0, 2.0 * np.pi, n_seg, endpoint=False)
    ca, sa = np.cos(ang), np.sin(ang)
    rings_in, rings_out = [], []
    for c, u2, rx_in, ry_in in slices:
        u = np.array([u2[0], u2[1], 0.0], dtype=np.float64)
        u /= max(np.linalg.norm(u), 1e-9)
        v = np.array([-u[1], u[0], 0.0], dtype=np.float64)
        rx_out = rx_in + wall_thick
        ry_out = ry_in + wall_thick
        rings_in.append(c[None, :] + rx_in * ca[:, None] * u[None, :] + ry_in * sa[:, None] * v[None, :])
        rings_out.append(c[None, :] + rx_out * ca[:, None] * u[None, :] + ry_out * sa[:, None] * v[None, :])

    V_in = np.vstack(rings_in)
    V_out = np.vstack(rings_out)
    V = np.vstack([V_out, V_in])
    off = len(V_out)
    F = []
    for i in range(n - 1):
        for k in range(n_seg):
            k1 = (k + 1) % n_seg
            a0, a1 = i * n_seg + k, i * n_seg + k1
            b0, b1 = (i + 1) * n_seg + k, (i + 1) * n_seg + k1
            F += [[a0, b0, a1], [a1, b0, b1]]
            ia0, ia1, ib0, ib1 = a0 + off, a1 + off, b0 + off, b1 + off
            F += [[ia0, ia1, ib0], [ia1, ib1, ib0]]
    # Cap both annular ends
    for k in range(n_seg):
        k1 = (k + 1) % n_seg
        F += [[k, k1, off + k1], [k, off + k1, off + k]]
        r0 = (n - 1) * n_seg
        F += [[r0 + k, off + r0 + k1, r0 + k1], [r0 + k, off + r0 + k, off + r0 + k1]]
    m = trimesh.Trimesh(V, np.array(F, dtype=np.int64), process=True, validate=False)
    repair_mesh(m)
    if m.is_watertight and m.volume < 0:
        m.faces = m.faces[:, ::-1].copy()
    return np.asarray(m.vertices, np.float64), np.asarray(m.faces, np.int64)


def main():
    raw = np.load(os.path.join(CACHE, 'lower_limb_raw.npz'))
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
        print(f'[author_lower_limb] {sid:22s} ({category}) V={len(V)} F={len(F)}')

    # 6. Pre-load hip authored femoral nerves if present for proximal seam alignment
    hip_auth_path = os.path.join(CACHE, 'authored.npz')
    hip_auth = np.load(hip_auth_path) if os.path.exists(hip_auth_path) else None

    for side in ('r', 'l'):
        sfx = '' if side == 'r' else '_l'
        sx = -1.0 if side == 'r' else 1.0
        slbl = side.upper()

        # 1. Vastoadductor membrane: subsartorial aponeurotic roof between sartorius, VM, and adductors (z = 0.54..0.71)
        sart_key = f'sartorius{sfx}'
        fa_key = f'femoral_a{sfx}'
        if f'{sart_key}__V' in raw.files and f'{fa_key}__V' in raw.files:
            Vs, Fs = crop_roi(raw[f'{sart_key}__V'], raw[f'{sart_key}__F'], True, bounds_mod=cat)
            Vfa, _ = crop_roi(raw[f'{fa_key}__V'], raw[f'{fa_key}__F'], True, bounds_mod=cat)
            ms = trimesh.Trimesh(Vs, Fs, process=True, validate=False)
            repair_mesh(ms)

            def _vaso_mask(fc, fn, _Vfa=Vfa, _sx=sx):
                z_ok = (fc[:, 2] >= 0.540) & (fc[:, 2] <= 0.710)
                fa_t = np.zeros_like(fc)
                for i in range(len(fc)):
                    sub = _Vfa[np.abs(_Vfa[:, 2] - fc[i, 2]) < 0.030]
                    fa_t[i] = sub.mean(0) if len(sub) else np.array([_sx * 0.062, -0.025, fc[i, 2]])
                to_fa = fa_t - fc
                to_fa_n = to_fa / np.maximum(np.linalg.norm(to_fa, axis=1, keepdims=True), 1e-6)
                return z_ok & (np.einsum('ij,ij->i', fn, to_fa_n) > 0.15) & (np.linalg.norm(to_fa[:, :2], axis=1) < 0.040)

            vm_sid = f'vasoadductor_mem{sfx}'
            Vm, Fm = extract_submesh_and_extrude(
                ms,
                _vaso_mask,
                offset=0.0009,
                thickness=0.00065,
                target_tris=cat.MAX_TRIS_OVERRIDE.get(vm_sid, 1800),
                smooth_iters=3,
                keep_multi=False,
                sid=vm_sid,
            )
            add(vm_sid, f'Vastoadductor membrane ({slbl})', 'fascia', Vm, Fm)

        # 2. Nerve to vastus medialis (NVM): runs 8-12 mm anterolateral to femoral artery along VM medial fascial septum
        vm_key = f'vastus_med{sfx}'
        if f'{fa_key}__V' in raw.files and f'{vm_key}__V' in raw.files:
            Vfa, _ = crop_roi(raw[f'{fa_key}__V'], raw[f'{fa_key}__F'], True, bounds_mod=cat)
            Vvm, _ = crop_roi(raw[f'{vm_key}__V'], raw[f'{vm_key}__F'], True, bounds_mod=cat)
            zs = np.linspace(0.555, 0.740, 14)
            nvm_pts = []
            for z in zs:
                fa_z = Vfa[np.abs(Vfa[:, 2] - z) < 0.016]
                vm_z = Vvm[np.abs(Vvm[:, 2] - z) < 0.016]
                if len(fa_z) and len(vm_z):
                    cf = fa_z.mean(0)
                    p_n = np.array([cf[0] + sx * 0.009, cf[1] - 0.006, z])
                    vm_near = vm_z[np.argmin(np.linalg.norm(vm_z[:, :2] - p_n[:2], axis=1))]
                    p_n[:2] = 0.6 * p_n[:2] + 0.4 * (vm_near[:2] + np.array([-sx * 0.004, -0.002]))
                    nvm_pts.append(p_n)
            if len(nvm_pts) >= 4:
                nvm_sid = f'nvm{sfx}'
                Vnv, Fnv = swept_tube(nvm_pts, [0.0014] * len(nvm_pts), n_seg=14)
                Vnv, Fnv = simplify_cap_watertight(Vnv, Fnv, cat.MAX_TRIS_OVERRIDE.get(nvm_sid, 1400), require_wt=True, cat='nerve', sid=nvm_sid)
                record_curve(nvm_sid, 'nerve', [nvm_pts], [[0.0014] * len(nvm_pts)])
                add(nvm_sid, f'Nerve to vastus medialis ({slbl})', 'nerve', Vnv, Fnv)

        # 3. Vloka's hollow paraneural sheath enveloping sciatic bifurcation -> tibial & CPN (z = 0.465..0.640)
        env_verts = []
        for k in (f'sciatic_n{sfx}', f'tibial_n{sfx}', f'common_fibular_n{sfx}'):
            if f'{k}__V' in raw.files:
                V, F = crop_roi(raw[f'{k}__V'], raw[f'{k}__F'], True, bounds_mod=cat)
                if V is not None and len(F) >= 4:
                    env_verts.append(V)
        if env_verts:
            p_all = np.vstack(env_verts)
            zs_vl = np.linspace(0.465, 0.640, 22)
            raw_slices = []
            prev_u = np.array([1.0, 0.0])
            for zv in zs_vl:
                sub = p_all[np.abs(p_all[:, 2] - zv) < 0.014]
                if len(sub) < 8:
                    continue
                xy = sub[:, :2]
                c2 = xy.mean(0)
                rel = xy - c2
                cov = np.cov(rel.T) if len(rel) >= 3 else np.eye(2)
                vals, vecs = np.linalg.eigh(cov)
                u = vecs[:, 1]
                if np.dot(u, prev_u) < 0:
                    u = -u
                prev_u = u
                v = np.array([-u[1], u[0]])
                pu = rel @ u
                pv = rel @ v
                rx_in = float(max(0.5 * (pu.max() - pu.min()) + 0.00075, 0.0052))
                ry_in = float(max(0.5 * (pv.max() - pv.min()) + 0.00075, 0.0040))
                raw_slices.append([c2[0], c2[1], zv, u[0], u[1], rx_in, ry_in])
            if len(raw_slices) >= 4:
                arr = np.asarray(raw_slices, dtype=np.float64)
                for col in range(arr.shape[1]):
                    arr[:, col] = gaussian_filter(arr[:, col], sigma=0.9)
                slices = []
                for row in arr:
                    c3 = row[:3]
                    u2 = row[3:5]
                    slices.append((c3, u2, row[5], row[6]))
                vl_sid = f'vl_paraneural{sfx}'
                Vv, Fv = hollow_ellipse_sheath(slices, wall_thick=0.00055, n_seg=26)
                Vv, Fv = simplify_cap_watertight(
                    Vv, Fv, cat.MAX_TRIS_OVERRIDE.get(vl_sid, 2200),
                    require_wt=True, cat='fascia', sid=vl_sid,
                )
                add(vl_sid, f"Vloka's paraneural sheath ({slbl})", 'fascia', Vv, Fv)

        # 4. Separate Saphenous nerve cleanly ~2 mm anterolateral to Femoral artery in adductor canal (z = 0.54..0.78)
        sn_key = f'saphenous_n{sfx}'
        if f'{sn_key}__V' in raw.files and f'{fa_key}__V' in raw.files:
            Vsn, Fsn = crop_roi(raw[f'{sn_key}__V'], raw[f'{sn_key}__F'], True, bounds_mod=cat)
            Vfa, _ = crop_roi(raw[f'{fa_key}__V'], raw[f'{fa_key}__F'], True, bounds_mod=cat)
            if Vsn is not None and len(Fsn) >= 4 and Vfa is not None and len(Vfa):
                Vsn2 = Vsn.copy()
                zs_sn = Vsn2[:, 2]
                z_bins = np.linspace(0.51, 0.81, 31)
                deltas = np.zeros((len(z_bins), 2), dtype=np.float64)
                for i, zb in enumerate(z_bins):
                    sn_z = Vsn2[np.abs(zs_sn - zb) < 0.015]
                    fa_z = Vfa[np.abs(Vfa[:, 2] - zb) < 0.016]
                    if len(sn_z) >= 3 and len(fa_z) >= 3:
                        w_lo = np.clip((zb - 0.53) / 0.04, 0.0, 1.0)
                        w_hi = np.clip((0.79 - zb) / 0.04, 0.0, 1.0)
                        w = 0.5 * (1.0 - np.cos(np.pi * min(w_lo, w_hi))) if min(w_lo, w_hi) < 1.0 else 1.0
                        # Target: 6.0 mm lateral (sx * X) and 6.2 mm anterior (-Y) from FA center (~2.0 mm wall clearance)
                        target_xy = fa_z[:, :2].mean(0) + np.array([sx * 0.0060, -0.0062])
                        cur_xy = sn_z[:, :2].mean(0)
                        deltas[i] = w * (target_xy - cur_xy)
                deltas[:, 0] = gaussian_filter(deltas[:, 0], sigma=1.1)
                deltas[:, 1] = gaussian_filter(deltas[:, 1], sigma=1.1)
                for vi in range(len(Vsn2)):
                    zv = Vsn2[vi, 2]
                    if 0.51 <= zv <= 0.81:
                        Vsn2[vi, 0] += float(np.interp(zv, z_bins, deltas[:, 0]))
                        Vsn2[vi, 1] += float(np.interp(zv, z_bins, deltas[:, 1]))
                Vsn2, Fsn2 = simplify_cap_watertight(
                    Vsn2, Fsn, cat.MAX_TRIS_OVERRIDE.get(sn_key, 2200),
                    require_wt=True, cat='nerve', sid=sn_key,
                )
                add(sn_key, f'Saphenous nerve ({slbl})', 'nerve', Vsn2, Fsn2)

        # 5. Articular genicular nerves (SMGN, SLGN, IMGN) running 3.0 mm companion to their genicular arteries
        for g_base, g_name, art_base, z_off in (
            ('smgn', 'Superior medial genicular nerve', 'sup_med_gen_a', 0.0032),
            ('slgn', 'Superior lateral genicular nerve', 'sup_lat_gen_a', 0.0032),
            ('imgn', 'Inferior medial genicular nerve', 'inf_med_gen_a', -0.0030),
        ):
            g_sid = f'{g_base}{sfx}'
            art_sid = f'{art_base}{sfx}'
            if f'{art_sid}__V' in raw.files:
                Va, _ = crop_roi(raw[f'{art_sid}__V'], raw[f'{art_sid}__F'], True, bounds_mod=cat)
                if Va is not None and len(Va) >= 12:
                    rel = Va - Va.mean(0)
                    _, vecs = np.linalg.eigh(np.cov(rel.T))
                    axis = vecs[:, -1]
                    proj = rel @ axis
                    qs = np.linspace(proj.min(), proj.max(), 13)
                    pts = []
                    for k in range(len(qs) - 1):
                        m = (proj >= qs[k] - 1e-4) & (proj <= qs[k + 1] + 1e-4)
                        if m.sum() >= 1:
                            p = Va[m].mean(0) + np.array([0.0, 0.0, z_off])
                            pts.append(p)
                    if len(pts) >= 4:
                        pa = np.asarray(pts, dtype=np.float64)
                        for col in range(3):
                            pa[:, col] = gaussian_filter(pa[:, col], sigma=0.7)
                        Vg, Fg = swept_tube([p for p in pa], [0.0014] * len(pa), n_seg=12)
                        Vg, Fg = simplify_cap_watertight(
                            Vg, Fg, cat.MAX_TRIS_OVERRIDE.get(g_sid, 1000),
                            require_wt=True, cat='articular_nerve', sid=g_sid,
                        )
                        record_curve(g_sid, 'articular_nerve', [pa], [[0.0014] * len(pa)])
                        add(g_sid, f'{g_name} ({slbl})', 'articular_nerve', Vg, Fg)

        # 6. Align lower_limb:femoral_n(_l) seamlessly with hip:fn(_l) across z=0.72..0.84
        fn_key = f'femoral_n{sfx}'
        hip_fn_key = f'fn{sfx}__V'
        if f'{fn_key}__V' in raw.files and hip_auth is not None and hip_fn_key in hip_auth.files:
            V_fn_hip = hip_auth[hip_fn_key].astype(np.float64)
            V_fn_ll, F_fn_ll = crop_roi(raw[f'{fn_key}__V'], raw[f'{fn_key}__F'], True, bounds_mod=cat)
            if V_fn_ll is not None and len(F_fn_ll) >= 4:
                zs_ll = np.linspace(0.64, 0.84, 21)
                d_fn = np.zeros((len(zs_ll), 2), dtype=np.float64)
                for i_z, zb in enumerate(zs_ll):
                    sub_h = V_fn_hip[np.abs(V_fn_hip[:, 2] - zb) < 0.015]
                    sub_l = V_fn_ll[np.abs(V_fn_ll[:, 2] - zb) < 0.015]
                    if len(sub_h) >= 3 and len(sub_l) >= 3:
                        w = float(np.clip((zb - 0.66) / 0.06, 0.0, 1.0))
                        w = w * w * (3.0 - 2.0 * w)
                        d_fn[i_z] = w * (sub_h[:, :2].mean(0) - sub_l[:, :2].mean(0))
                d_fn[:, 0] = gaussian_filter(d_fn[:, 0], sigma=0.9)
                d_fn[:, 1] = gaussian_filter(d_fn[:, 1], sigma=0.9)
                V_fn2 = V_fn_ll.copy()
                for vi in range(len(V_fn2)):
                    zv = V_fn2[vi, 2]
                    if zv >= 0.64:
                        V_fn2[vi, 0] += float(np.interp(zv, zs_ll, d_fn[:, 0]))
                        V_fn2[vi, 1] += float(np.interp(zv, zs_ll, d_fn[:, 1]))
                V_fn2, F_fn2 = simplify_cap_watertight(
                    V_fn2, F_fn_ll, cat.MAX_TRIS_OVERRIDE.get(fn_key, 1600),
                    require_wt=True, cat='nerve', sid=fn_key,
                )
                add(fn_key, f'Femoral nerve ({slbl})', 'nerve', V_fn2, F_fn2)

    np.savez_compressed(os.path.join(CACHE, 'lower_limb_authored.npz'), **arrays)
    with open(os.path.join(CACHE, 'lower_limb_authored.json'), 'w') as fp:
        json.dump({'structures': meta_list}, fp, indent=1)
    with open(os.path.join(CACHE, 'lower_limb_authored_curves.json'), 'w') as fp:
        json.dump({'curves': authored_curves}, fp, indent=1)
    print(f'[author_lower_limb] DONE {len(meta_list)} authored structures')


if __name__ == '__main__':
    main()
