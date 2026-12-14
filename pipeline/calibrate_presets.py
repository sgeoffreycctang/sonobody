"""Calibrate & clinically verify probe skin-contact poses and ultrasound slice hits for all 15 v2 presets.

Usage:
  ~/.venv-sp/bin/python pipeline/calibrate_presets.py --pod thorax_abd
  ~/.venv-sp/bin/python pipeline/calibrate_presets.py --pod spine_pain
  ~/.venv-sp/bin/python pipeline/calibrate_presets.py --pod lower_limb
"""
import argparse
import json
import os
import sys
import numpy as np
import trimesh

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE = os.path.join(ROOT, '.cache')
MODELS = os.path.join(ROOT, 'public', 'models')


def load_pod_meshes(pod):
    manifest = json.load(open(os.path.join(MODELS, f'{pod}_v1_manifest.json')))
    scene = trimesh.load(os.path.join(CACHE, f'{pod}_v1_raw.glb'))
    meshes = {}
    # trimesh loads glTF nodes/geometries keyed by node/mesh name
    for name, g in scene.geometry.items():
        # Geometry name or metadata id
        meshes[name] = g
    # Map by manifest id too if node names differ
    by_id = {}
    struct_meta = {s['id']: s for s in manifest['structures']}
    for node_name in scene.graph.nodes_geometry:
        transform, geom_name = scene.graph[node_name]
        sid = geom_name
        if sid not in struct_meta:
            sid = node_name
        g = scene.geometry[geom_name].copy()
        if not np.allclose(transform, np.eye(4)):
            g.apply_transform(transform)
        by_id[sid] = g
    # Fall back directly on matching manifest index/name order if needed
    if 'skin' not in by_id:
        for k, g in scene.geometry.items():
            for sid in struct_meta:
                if sid not in by_id and (k == sid or k.startswith(sid)):
                    by_id[sid] = g
                    break
    return manifest, by_id


def b2t(origin, xyz):
    xyz = np.asarray(xyz, dtype=np.float64)
    orig = np.asarray(origin, dtype=np.float64)
    p = xyz - orig
    return np.array([p[0], p[2], -p[1]], dtype=np.float64)


def ray_skin_anchor(skin_mesh, target_pt, beam_dir, out_bias=0.0):
    """Find outer skin contact point by casting ray from outside toward target_pt along beam_dir."""
    beam = np.asarray(beam_dir, dtype=np.float64)
    beam /= np.linalg.norm(beam)
    ray_orig = np.asarray(target_pt, dtype=np.float64) - beam * 0.25
    locs, _, _ = skin_mesh.ray.intersects_location(
        ray_origins=ray_orig[None, :],
        ray_directions=beam[None, :],
    )
    if len(locs) == 0:
        # Fallback: try closest point on skin
        closest, _, _ = trimesh.proximity.closest_point(skin_mesh, [target_pt - beam * 0.04])
        return closest[0] - beam * out_bias
    # Pick outermost hit (smallest projection along beam from ray_orig)
    dists = np.einsum('ij,j->i', locs - ray_orig[None, :], beam)
    hit = locs[np.argmin(dists)]
    return hit - beam * out_bias


def slice_check(meshes, manifest, anchor, lat, beam, width, depth, must_hit):
    lat = np.asarray(lat, dtype=np.float64)
    beam = np.asarray(beam, dtype=np.float64)
    beam /= np.linalg.norm(beam)
    lat = lat - beam * np.dot(lat, beam)
    lat /= np.linalg.norm(lat)

    us = np.linspace(-width * 0.5, width * 0.5, 45)
    ds = np.linspace(0.002, depth - 0.002, 55)
    UU, DD = np.meshgrid(us, ds, indexing='ij')
    pts = anchor[None, :] + UU.ravel()[:, None] * lat[None, :] + DD.ravel()[:, None] * beam[None, :]
    u_flat = UU.ravel()
    d_flat = DD.ravel()
    lo_p, hi_p = pts.min(0) - 0.002, pts.max(0) + 0.002

    hits = {}
    for s in manifest['structures']:
        sid = s['id']
        if sid == 'skin' or sid not in meshes:
            continue
        m = meshes[sid]
        b = m.bounds
        if np.any(b[1] < lo_p) or np.any(b[0] > hi_p):
            continue
        # Test only points inside structure AABB
        mask = np.all((pts >= b[0] - 0.001) & (pts <= b[1] + 0.001), axis=1)
        sub_pts = pts[mask]
        if len(sub_pts) == 0:
            continue
        try:
            inside = m.contains(sub_pts)
        except Exception:
            inside = np.zeros(len(sub_pts), dtype=bool)
        # If thin structure (nerve/vessel/fascia) missed discrete samples, also check near-surface < 1.2 mm
        if not np.any(inside) and s['category'] in ('nerve', 'artery', 'vein', 'fascia', 'ligament', 'pleura', 'capsule'):
            _, dist, _ = trimesh.proximity.closest_point(m, sub_pts)
            inside = dist < 0.0015
        if np.any(inside):
            d_hit = d_flat[mask][inside]
            u_hit = u_flat[mask][inside]
            hits[sid] = (
                int(inside.sum()),
                float(d_hit.min() * 1000), float(d_hit.max() * 1000),
                float(u_hit.min() * 1000), float(u_hit.max() * 1000),
            )
    miss = [t for t in must_hit if t not in hits]
    return hits, miss


def pt_center(meshes, sid, z_band=None):
    v = np.asarray(meshes[sid].vertices)
    if z_band is not None:
        sub = v[(v[:, 1] >= z_band[0]) & (v[:, 1] <= z_band[1])]
        if len(sub):
            v = sub
    return v.mean(0)


def calibrate_pod(pod):
    manifest, meshes = load_pod_meshes(pod)
    skin = meshes['skin']
    orig = manifest['origin_blender']

    specs = []
    if pod == 'thorax_abd':
        # PECS I & II: lateral pectoralis minor / 3rd-4th rib anterior axillary fold
        pec_min_c = pt_center(meshes, 'pec_minor', (0.11, 0.19))
        pecs_tgt = np.array([pec_min_c[0] - 0.016, pec_min_c[1] - 0.006, pec_min_c[2]])
        pecs_beam = np.array([0.36, -0.16, -0.92])
        pecs_lat = np.array([0.84, 0.42, 0.34])

        # SAP: mid-axillary chest wall over 5th rib capturing LD over Serratus Anterior
        rib5_v = np.asarray(meshes['rib5'].vertices)
        lat_r5 = rib5_v[rib5_v[:, 0] < np.quantile(rib5_v[:, 0], 0.18)].mean(0)
        sap_tgt = np.array([lat_r5[0], lat_r5[1] + 0.015, -0.042])
        sap_beam = np.array([0.89, -0.05, 0.45])
        sap_lat = np.array([0.04, 0.99, 0.08])

        # ESP: posterior parasagittal ~3.5 cm lateral to T5 midline right over T5 TP tip + rib5 + pleura
        t5_c = pt_center(meshes, 't5')
        esp_tgt = np.array([t5_c[0] - 0.035, t5_c[1] + 0.010, t5_c[2]])
        esp_beam = np.array([0.04, 0.0, 0.999])
        esp_lat = np.array([0.0, 1.0, 0.0])

        # TAP: lateral abdominal flank midway between costal margin and iliac crest
        io_c = pt_center(meshes, 'int_obl', (-0.15, -0.07))
        tap_tgt = np.array([io_c[0] - 0.018, -0.115, io_c[2]])
        tap_beam = np.array([0.78, 0.0, -0.62])
        tap_lat = np.array([0.62, 0.0, 0.78])

        # RSB: paramedian right Rectus Abdominis just above umbilicus with Linea Alba medial edge
        ra_c = pt_center(meshes, 'rectus_abd', (-0.07, 0.01))
        rsb_tgt = np.array([ra_c[0] + 0.014, -0.035, ra_c[2]])
        rsb_beam = np.array([0.08, 0.0, -0.997])
        rsb_lat = np.array([0.997, 0.0, 0.08])

        # QLB: posterolateral flank above iliac crest at L3 level ("shamrock": QL + Psoas + Erector spinae + L3 TP)
        l3_c = pt_center(meshes, 'l3')
        ql_c = pt_center(meshes, 'quad_lumb', (l3_c[1] - 0.02, l3_c[1] + 0.02))
        qlb_tgt = np.array([ql_c[0] - 0.006, l3_c[1], ql_c[2]])
        qlb_beam = np.array([0.84, 0.0, 0.54])
        qlb_lat = np.array([-0.54, 0.0, 0.84])

        specs = [
            ('pecs', 'linear', 0.054, 0.062, pecs_tgt, pecs_lat, pecs_beam, ['pec_maj_stern', 'pec_minor', 'serratus_ant', 'clavipect_fascia', 'rib4', 'parietal_pleura']),
            ('sap',  'linear', 0.052, 0.056, sap_tgt,  sap_lat,  sap_beam,  ['lat_dorsi', 'serratus_ant', 'rib5', 'parietal_pleura']),
            ('esp',  'linear', 0.054, 0.064, esp_tgt,  esp_lat,  esp_beam,  ['rhomboid_maj', 'longissimus_t', 't5', 'rib5', 'parietal_pleura']),
            ('tap',  'linear', 0.052, 0.055, tap_tgt,  tap_lat,  tap_beam,  ['ext_obl', 'int_obl', 'trans_abd', 'peritoneum']),
            ('rsb',  'linear', 0.050, 0.050, rsb_tgt,  rsb_lat,  rsb_beam,  ['linea_alba', 'rectus_abd', 'ant_rectus_sheath', 'post_rectus_sheath', 'peritoneum']),
            ('qlb',  'convex', 0.072, 0.110, qlb_tgt,  qlb_lat,  qlb_beam,  ['quad_lumb', 'psoas_major', 'iliocostalis_l', 'l3', 'tlf_ant']),
        ]

    elif pod == 'spine_pain':
        # L_NEUR: Right paramedian sagittal oblique through L3-L4 interlaminar window (LF -> Dura -> Thecal Sac -> L4 body)
        l3_c = pt_center(meshes, 'l3')
        l4_c = pt_center(meshes, 'l4')
        neur_tgt = np.array([-0.008, 0.5 * (l3_c[1] + l4_c[1]) - 0.006, 0.5 * (l3_c[2] + l4_c[2])])
        neur_beam = np.array([0.28, 0.0, 0.96])
        neur_lat = np.array([0.0, 1.0, 0.0])

        # L_MBB: Transverse-oblique L5 SAP-TP junction capturing Multifidus + L5 TP/SAP + L4 medial branch
        mb_c = pt_center(meshes, 'l4_medial_branch') if 'l4_medial_branch' in meshes else pt_center(meshes, 'l5')
        mbb_tgt = np.array([mb_c[0] + 0.006, mb_c[1] + 0.004, mb_c[2]])
        mbb_beam = np.array([0.06, -0.05, 0.997])
        mbb_lat = np.array([0.998, 0.0, -0.06])

        # SIJ: Posterior sacroiliac joint cleft between PSIS (ilium_r) & dorsal sacrum at S1-S2
        ps_c = pt_center(meshes, 'post_si_lig') if 'post_si_lig' in meshes else pt_center(meshes, 'sacrum')
        sij_beam = np.array([0.12, 0.0, 0.99])
        sij_lat = np.array([0.99, 0.0, -0.12])

        # CAUDAL: Transverse sacral hiatus ("frog sign": sacral cornua + sacrococcygeal lig + cauda)
        sc_c = pt_center(meshes, 'sacrococcygeal_lig') if 'sacrococcygeal_lig' in meshes else pt_center(meshes, 'sacrum', (-0.09, -0.05))
        caud_beam = np.array([0.0, 0.14, 0.99])
        caud_lat = np.array([1.0, 0.0, 0.0])

        specs = [
            ('l_neur', 'convex', 0.072, 0.105, neur_tgt, neur_lat, neur_beam, ['multifidus_r', 'lig_flavum', 'spinal_dura', 'thecal_sac', 'l4']),
            ('l_mbb',  'convex', 0.068, 0.095, mbb_tgt,  mbb_lat,  mbb_beam,  ['multifidus_r', 'l5', 'l4_medial_branch']),
            ('sij',    'convex', 0.064, 0.088, ps_c,     sij_lat,  sij_beam,  ['glut_max_r', 'ilium_r', 'sacrum', 'post_si_lig']),
            ('caudal', 'linear', 0.048, 0.055, sc_c,     caud_lat, caud_beam, ['sacrum', 'sacrococcygeal_lig', 'cauda_equina']),
        ]

    elif pod == 'lower_limb':
        # ACB: Anteromedial mid-thigh adductor canal (Y ~ +0.22..+0.26 in pod coords)
        fa_c = pt_center(meshes, 'femoral_a', (0.20, 0.27))
        acb_beam = np.array([-0.68, 0.0, -0.73])
        acb_lat = np.array([0.73, 0.0, -0.68])

        # POP: Posterior distal thigh right above popliteal crease (y=0.135, continuous skin, both TN & CFN present)
        tn_c = pt_center(meshes, 'tibial_n', (0.125, 0.155))
        pop_tgt = np.array([tn_c[0], 0.135, tn_c[2]])
        pop_beam = np.array([0.0, 0.05, 0.999])
        pop_lat = np.array([1.0, 0.0, 0.0])

        # IPACK: Posteromedial popliteal window just above femoral condyles between Femur/Post. capsule & Popliteal a.
        ipack_tgt = np.array([0.004, 0.090, -0.020])
        ipack_beam = np.array([-0.2000, 0.0, 0.9798])
        ipack_lat = np.array([0.9798, 0.0, 0.2000])

        # ANKLE_PTN: Posteromedial (+X, -Z) retromalleolar groove looking anterolaterally (-X, +Z) toward tibia
        ptn_c = pt_center(meshes, 'post_tibial_a', (-0.31, -0.27))
        ptn_beam = np.array([-0.78, 0.0, 0.62])
        ptn_lat = np.array([0.62, 0.0, 0.78])

        # ANKLE_DPN: Anterior ankle crease (+Z -> -Z) over tibia/talus dome capturing ATA/DPA + Deep Fibular Nerve
        ata_c = pt_center(meshes, 'ant_tibial_a', (-0.31, -0.26))
        dpn_tgt = np.array([ata_c[0], -0.285, ata_c[2]])
        dpn_beam = np.array([0.06, -0.05, -0.997])
        dpn_lat = np.array([0.998, 0.0, 0.06])

        specs = [
            ('acb',       'linear', 0.048, 0.060, fa_c,      acb_lat,   acb_beam,   ['sartorius', 'vasoadductor_mem', 'vastus_med', 'femoral_a', 'saphenous_n']),
            ('pop',       'linear', 0.050, 0.058, pop_tgt,   pop_lat,   pop_beam,   ['biceps_fem_long', 'semimembranosus', 'tibial_n', 'common_fibular_n', 'vl_paraneural', 'popliteal_a']),
            ('ipack',     'convex', 0.060, 0.062, ipack_tgt, ipack_lat, ipack_beam, ['femur', 'knee_capsule', 'popliteal_a', 'tibial_n']),
            ('ankle_ptn', 'hockey', 0.034, 0.036, ptn_c,     ptn_lat,   ptn_beam,   ['flexor_ret', 'post_tibial_a', 'tibial_n', 'tibia']),
            ('ankle_dpn', 'hockey', 0.034, 0.030, dpn_tgt,   dpn_lat,   dpn_beam,   ['ant_tibial_a', 'deep_fibular_n', 'tibia']),
        ]

    print(f'=== CALIBRATION REPORT: {pod} ===')
    for pid, probe, w, d, tgt, lat, beam, must_hit in specs:
        anchor = ray_skin_anchor(skin, tgt, beam, out_bias=0.0)
        hits, miss = slice_check(meshes, manifest, anchor, lat, beam, w, d, must_hit)
        b_n = beam / np.linalg.norm(beam)
        l_n = lat - b_n * np.dot(lat, b_n)
        l_n /= np.linalg.norm(l_n)
        print(f'\n[{pid}] probe={probe} width={w*1000:.0f}mm depth={d*1000:.0f}mm miss={miss}')
        print(f'  anchor: [{anchor[0]:.4f}, {anchor[1]:.4f}, {anchor[2]:.4f}]')
        print(f'  lat:    [{l_n[0]:.4f}, {l_n[1]:.4f}, {l_n[2]:.4f}]')
        print(f'  beam:   [{b_n[0]:.4f}, {b_n[1]:.4f}, {b_n[2]:.4f}]')
        top_hits = sorted(hits.items(), key=lambda kv: kv[1][1])[:22]
        for sid, (cnt, d0, d1, u0, u1) in top_hits:
            mark = '*' if sid in must_hit else ' '
            print(f'   {mark} {sid:22s}: n={cnt:4d} depth=[{d0:5.1f},{d1:5.1f}]mm u=[{u0:+5.1f},{u1:+5.1f}]mm')


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--pod', required=True, choices=['thorax_abd', 'spine_pain', 'lower_limb'])
    args = ap.parse_args()
    calibrate_pod(args.pod)
