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

    np.savez_compressed(os.path.join(CACHE, 'thorax_abd_authored.npz'), **arrays)
    with open(os.path.join(CACHE, 'thorax_abd_authored.json'), 'w') as fp:
        json.dump({'structures': meta_list}, fp, indent=1)
    print(f'[author_thorax_abd] DONE {len(meta_list)} authored structures')


if __name__ == '__main__':
    main()
