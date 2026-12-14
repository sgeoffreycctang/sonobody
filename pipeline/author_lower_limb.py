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
from author_thorax_abd import patch_to_watertight_sheet  # noqa: E402
from author_spine_pain import swept_tube  # noqa: E402


def main():
    raw = np.load(os.path.join(CACHE, 'lower_limb_raw.npz'))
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
        print(f'[author_lower_limb] {sid:22s} ({category}) V={len(V)} F={len(F)}')

    # 1. Vastoadductor membrane: subsartorial aponeurotic roof between sartorius, VM, and adductors (z = 0.56..0.69)
    if 'sartorius__V' in raw.files and 'femoral_a__V' in raw.files:
        Vs, Fs = crop_roi(raw['sartorius__V'], raw['sartorius__F'], True, bounds_mod=cat)
        Vfa, Ffa = crop_roi(raw['femoral_a__V'], raw['femoral_a__F'], True, bounds_mod=cat)
        ms = trimesh.Trimesh(Vs, Fs, process=True, validate=False)
        pts_s, fi_s = trimesh.sample.sample_surface(ms, 18000)
        fn_s = ms.face_normals[fi_s]
        # Nearest femoral artery XY per Z band
        fa_pts = Vfa
        keep = (pts_s[:, 2] >= 0.555) & (pts_s[:, 2] <= 0.700)
        p = pts_s[keep]
        fn = fn_s[keep]
        # Check which sartorius normals point inward/posterolaterally toward femoral_a (distal mid-thigh core [-0.075, -0.015, z])
        fa_target = []
        for pz in p[:, 2]:
            sub = fa_pts[np.abs(fa_pts[:, 2] - pz) < 0.025]
            if len(sub):
                fa_target.append(sub.mean(0))
            else:
                fa_target.append([-0.062, -0.015, pz])
        fa_target = np.array(fa_target)
        to_fa = fa_target - p
        to_fa_n = to_fa / np.maximum(np.linalg.norm(to_fa, axis=1, keepdims=True), 1e-6)
        deep_mask = (np.einsum('ij,ij->i', fn, to_fa_n) > 0.28) & (np.linalg.norm(to_fa[:, :2], axis=1) < 0.032)
        if deep_mask.sum() >= 30:
            Vm, Fm = patch_to_watertight_sheet(
                p[deep_mask], fn[deep_mask],
                offset=0.0014, half_thick=0.0009, pitch=0.0014,
            )
            if Vm is not None:
                Vm, Fm = simplify_cap_watertight(Vm, Fm, cat.MAX_TRIS_OVERRIDE.get('vasoadductor_mem', 1800), require_wt=True, cat='fascia')
                add('vasoadductor_mem', 'Vastoadductor membrane', 'fascia', Vm, Fm)

    # 2. Nerve to vastus medialis (NVM): runs 8-12 mm anterolateral to femoral artery along VM medial fascial septum
    if 'femoral_a__V' in raw.files and 'vastus_med__V' in raw.files:
        Vfa, _ = crop_roi(raw['femoral_a__V'], raw['femoral_a__F'], True, bounds_mod=cat)
        Vvm, _ = crop_roi(raw['vastus_med__V'], raw['vastus_med__F'], True, bounds_mod=cat)
        zs = np.linspace(0.555, 0.740, 14)
        nvm_pts = []
        for z in zs:
            fa_z = Vfa[np.abs(Vfa[:, 2] - z) < 0.016]
            vm_z = Vvm[np.abs(Vvm[:, 2] - z) < 0.016]
            if len(fa_z) and len(vm_z):
                cf = fa_z.mean(0)
                # Shift 9 mm lateral (-X in R thigh) and 6 mm anterior (-Y in Blender) onto VM medial face
                p_n = np.array([cf[0] - 0.009, cf[1] - 0.006, z])
                # Clamp softly toward VM medial edge if needed
                vm_near = vm_z[np.argmin(np.linalg.norm(vm_z[:, :2] - p_n[:2], axis=1))]
                p_n[:2] = 0.6 * p_n[:2] + 0.4 * (vm_near[:2] + np.array([0.004, -0.002]))
                nvm_pts.append(p_n)
        if len(nvm_pts) >= 4:
            Vnv, Fnv = swept_tube(nvm_pts, [0.0014] * len(nvm_pts), n_seg=14)
            Vnv, Fnv = simplify_cap_watertight(Vnv, Fnv, cat.MAX_TRIS_OVERRIDE.get('nvm', 1400), require_wt=True, cat='nerve')
            add('nvm', 'Nerve to vastus medialis', 'nerve', Vnv, Fnv)

    # 3. Vloka's paraneural sheath enveloping sciatic bifurcation (z = 0.465..0.640)
    env_meshes = []
    for k in ('sciatic_n', 'tibial_n', 'common_fibular_n'):
        if f'{k}__V' in raw.files:
            V, F = crop_roi(raw[f'{k}__V'], raw[f'{k}__F'], True, bounds_mod=cat)
            if V is not None and len(F) >= 4:
                m = trimesh.Trimesh(V, F, process=True, validate=False)
                env_meshes.append(m)
    if env_meshes:
        comb = trimesh.util.concatenate(env_meshes)
        pts_all, fi_all = trimesh.sample.sample_surface(comb, 20000)
        z_mask = (pts_all[:, 2] >= 0.465) & (pts_all[:, 2] <= 0.640)
        p_env = pts_all[z_mask]
        if len(p_env) >= 50:
            pitch = 0.0011
            lo = p_env.min(0) - 0.006
            hi = p_env.max(0) + 0.006
            shape = np.ceil((hi - lo) / pitch).astype(int) + 1
            while np.prod(shape) > 10_000_000:
                pitch *= 1.12
                shape = np.ceil((hi - lo) / pitch).astype(int) + 1
            occ = np.zeros(shape, dtype=bool)
            idx = np.clip(np.floor((p_env - lo) / pitch + 0.5).astype(int), 0, shape - 1)
            occ[idx[:, 0], idx[:, 1], idx[:, 2]] = True
            dist = distance_transform_edt(~occ) * pitch
            # Hollow paraneural figure-8 envelope between 1.6 mm and 3.1 mm from enclosed nerve surfaces
            shell = (dist >= 0.0016) & (dist <= 0.0031)
            sdf = np.where(shell, -pitch * 0.5, pitch * 0.5).astype(np.float32)
            sdf = np.pad(gaussian_filter(sdf, sigma=0.7), 2, constant_values=pitch)
            Vv, Fv, _, _ = marching_cubes(sdf, level=0.0, spacing=(pitch, pitch, pitch))
            Vv = Vv + lo - 2 * pitch
            Vv, Fv = simplify_cap_watertight(Vv, Fv, cat.MAX_TRIS_OVERRIDE.get('vl_paraneural', 2200), require_wt=True, cat='fascia')
            add('vl_paraneural', "Vloka's paraneural sheath", 'fascia', Vv, Fv)

    np.savez_compressed(os.path.join(CACHE, 'lower_limb_authored.npz'), **arrays)
    with open(os.path.join(CACHE, 'lower_limb_authored.json'), 'w') as fp:
        json.dump({'structures': meta_list}, fp, indent=1)
    print(f'[author_lower_limb] DONE {len(meta_list)} authored structures')


if __name__ == '__main__':
    main()
