"""Calibrate & clinically verify probe skin-contact poses and ultrasound slice hits for all 15 v2 presets.

Usage:
  python3 pipeline/calibrate_presets.py --pod thorax_abd
  python3 pipeline/calibrate_presets.py --pod spine_pain
  python3 pipeline/calibrate_presets.py --pod lower_limb
"""
import argparse
import json
import os
import sys
import numpy as np
import trimesh

SYS_PIPE = os.path.dirname(os.path.abspath(__file__))
if SYS_PIPE not in sys.path:
    sys.path.insert(0, SYS_PIPE)
from config import CACHE_DIR, MODELS_DIR, PRESETS_MANIFEST_PATH  # noqa: E402

ROOT = os.path.dirname(SYS_PIPE)
CACHE = str(CACHE_DIR)
MODELS = str(MODELS_DIR)


def load_pod_meshes(pod):
    if pod == 'hip':
        manifest = json.load(open(os.path.join(MODELS, 'hip_v2_manifest.json')))
        scene = trimesh.load(os.path.join(CACHE, 'hip_v2_raw.glb'))
    else:
        manifest = json.load(open(os.path.join(MODELS, f'{pod}_v1_manifest.json')))
        scene = trimesh.load(os.path.join(CACHE, f'{pod}_v1_raw.glb'))
    meshes = {}
    for name, g in scene.geometry.items():
        meshes[name] = g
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


def ray_skin_anchor(skin_mesh, target_pt, beam_dir, out_bias=0.0, ray_len=0.075):
    """Find outer skin contact point by casting ray from outside toward target_pt along beam_dir."""
    beam = np.asarray(beam_dir, dtype=np.float64)
    beam /= np.linalg.norm(beam)
    ray_orig = np.asarray(target_pt, dtype=np.float64) - beam * ray_len
    locs, _, _ = skin_mesh.ray.intersects_location(
        ray_origins=ray_orig[None, :],
        ray_directions=beam[None, :],
    )
    if len(locs) == 0:
        ray_orig = np.asarray(target_pt, dtype=np.float64) - beam * 0.25
        locs, _, _ = skin_mesh.ray.intersects_location(
            ray_origins=ray_orig[None, :],
            ray_directions=beam[None, :],
        )
    if len(locs) == 0:
        closest, _, _ = trimesh.proximity.closest_point(skin_mesh, [target_pt - beam * 0.04])
        return closest[0] - beam * out_bias
    dists = np.einsum('ij,j->i', locs - ray_orig[None, :], beam)
    hit = locs[np.argmin(dists)]
    return hit - beam * out_bias


def slice_check(meshes, manifest, anchor, lat, beam, width, depth, must_hit, press_mm=0.0, probe_kind='linear'):
    lat = np.asarray(lat, dtype=np.float64)
    beam = np.asarray(beam, dtype=np.float64)
    beam /= np.linalg.norm(beam)
    lat = lat - beam * np.dot(lat, beam)
    lat /= np.linalg.norm(lat)
    elev = np.cross(lat, beam)
    elev /= np.linalg.norm(elev)

    origin = np.asarray(anchor, dtype=np.float64) + beam * (float(press_mm) / 1000.0)
    tol = 0.0014
    hw = width * 0.5
    hits = {}
    for s in manifest['structures']:
        sid = s['id']
        if sid == 'skin' or sid not in meshes:
            continue
        m = meshes[sid]
        V = m.vertices
        F = m.faces
        e = (V - origin[None, :]) @ elev
        ef = e[F]
        cross = (ef.min(axis=1) <= tol) & (ef.max(axis=1) >= -tol)
        if not np.any(cross):
            continue
        Fc = F[cross]
        pts_list = []
        near_v = Fc[np.abs(ef[cross]) <= tol]
        if len(near_v):
            pts_list.append(V[near_v])
        for i0, i1 in ((0, 1), (1, 2), (2, 0)):
            ea = e[Fc[:, i0]]
            eb = e[Fc[:, i1]]
            me = ((ea <= 0) & (eb >= 0)) | ((ea >= 0) & (eb <= 0))
            if np.any(me):
                dn = ea[me] - eb[me]
                safe_dn = np.where(np.abs(dn) > 1e-12, dn, 1.0)
                t = np.where(np.abs(dn) > 1e-12, ea[me] / safe_dn, 0.5)
                pts_list.append(V[Fc[me, i0]] + t[:, None] * (V[Fc[me, i1]] - V[Fc[me, i0]]))
        if not pts_list:
            continue
        pts = np.vstack(pts_list)
        rp = pts - origin[None, :]
        u = rp @ lat
        d = rp @ beam
        in_fov = (u >= -hw - tol) & (u <= hw + tol) & (d >= 0.0) & (d <= depth + tol)
        if np.any(in_fov):
            d_hit = d[in_fov] * 1000.0
            u_hit = u[in_fov] * 1000.0
            hits[sid] = (
                int(in_fov.sum()),
                float(d_hit.min()), float(d_hit.max()),
                float(u_hit.min()), float(u_hit.max()),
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
    if pod == 'head_face':
        # 1. GON: Posterior suboccipital oblique over C2 Bifid Spinous / Obliquus capitis inferior / Semispinalis capitis
        gon_c = np.array([-0.017, -0.036, -0.036])
        gon_beam = np.array([-0.08, -0.10, 0.99])
        gon_lat = np.array([0.99, 0.0, 0.08])

        # 2. SON: Superior orbital rim transverse/oblique capturing Supraorbital & Supratrochlear n./a.
        son_c = pt_center(meshes, 'supraorbital_n')
        son_beam = np.array([0.22, -0.18, -0.96])
        son_lat = np.array([0.97, 0.0, 0.22])

        # 3. ION: Anterior maxillary infraorbital foramen
        ion_c = pt_center(meshes, 'infraorbital_n')
        ion_beam = np.array([0.35, -0.10, -0.93])
        ion_lat = np.array([0.93, 0.0, 0.35])

        # 4. MN: Anterior/lateral mandibular body at mental foramen
        mn_c = pt_center(meshes, 'mental_n')
        mn_beam = np.array([0.42, -0.05, -0.91])
        mn_lat = np.array([0.91, 0.0, 0.42])

        # 5. MAX_PPF: Suprazygomatic maxillary nerve (V2) & maxillary artery in pterygopalatine fossa
        max_c = np.array([-0.025, 0.005, 0.042])
        max_beam = np.array([0.85, -0.30, 0.43])
        max_lat = np.array([-0.43, 0.0, 0.85])

        # 6. TMJ_ATN: Preauricular TMJ condyle/disc + Auriculotemporal n. + Superficial temporal a.
        tmj_c = np.array([-0.049, 0.008, 0.007])
        tmj_beam = np.array([0.96, 0.04, -0.22])
        tmj_lat = np.array([0.0, -0.25, 0.96])

        # 7. PAROTID: Preauricular / cheek Parotid gland, SMAS, Retromandibular vein & Facial nerve
        par_c = pt_center(meshes, 'parotid_gland')
        par_beam = np.array([0.95, 0.0, -0.31])
        par_lat = np.array([0.31, 0.0, 0.95])

        # 8. SUBMAND: Submandibular triangle capturing Submandibular gland, Facial a./v., Digastric & Mylohyoid
        sub_c = pt_center(meshes, 'submand_gland')
        sub_beam = np.array([0.36, 0.88, -0.31])
        sub_lat = np.array([0.90, -0.30, 0.32])

        specs = [
            ('gon',     'linear', 0.044, 0.050, gon_c, gon_lat, gon_beam, ['greater_occipital_n', 'obliquus_inf_cap', 'semispinalis_cap', 'c2_axis']),
            ('son',     'hockey', 0.032, 0.025, son_c, son_lat, son_beam, ['supraorbital_n', 'supraorbital_a', 'frontalis', 'frontal_bone']),
            ('ion',     'hockey', 0.032, 0.028, ion_c, ion_lat, ion_beam, ['infraorbital_n', 'infraorbital_a', 'levator_labii_sup', 'maxilla']),
            ('mn',      'hockey', 0.032, 0.025, mn_c,  mn_lat,  mn_beam,  ['mental_n', 'mandible']),
            ('max_ppf', 'convex', 0.064, 0.068, max_c, max_lat, max_beam, ['maxillary_n', 'maxillary_a', 'lat_pterygoid_sup', 'temporalis', 'maxilla']),
            ('tmj_atn', 'linear', 0.044, 0.036, tmj_c, tmj_lat, tmj_beam, ['tmj_capsule', 'tmj_disc', 'auriculotemporal_n', 'sup_temp_a', 'mandible', 'temporal_bone']),
            ('parotid', 'linear', 0.044, 0.038, par_c, par_lat, par_beam, ['parotid_gland', 'facial_n', 'retromandibular_v', 'smas_fascia', 'masseter_sup']),
            ('submand', 'linear', 0.044, 0.040, sub_c, sub_lat, sub_beam, ['submand_gland', 'facial_a', 'facial_v', 'mylohyoid', 'digastric_ant', 'mandible']),
        ]

    elif pod == 'neck_bp':
        isb_c = pt_center(meshes, 'bp_c6')
        stb_c = np.array([-0.053, 0.028, -0.002])
        scb_c = np.array([-0.061, 0.012, -0.002])
        ccb_c = np.array([-0.0907, -0.0008, 0.0351])
        axb_c = np.array([-0.173, -0.115, -0.018])
        scp_c = pt_center(meshes, 'scp_n')
        ssb_c = np.array([-0.109, -0.016, -0.042])
        specs = [
            ('isb', 'linear', 0.048, 0.042, isb_c, np.array([-0.84, 0.14, -0.52]), np.array([0.62, -0.15, -0.77]), ['bp_c5', 'bp_c6', 'bp_c7', 'scalenus_ant', 'scalenus_med', 'phrenic_n', 'scm', 'cca', 'ijv']),
            ('stb', 'linear', 0.048, 0.044, stb_c, np.array([0.72, 0.05, 0.69]),  np.array([0.68, -0.14, -0.72]), ['bp_sup_trunk', 'bp_mid_trunk', 'suprascap_n', 'scalenus_ant', 'scalenus_med', 'omohyoid']),
            ('scb', 'linear', 0.048, 0.045, scb_c, np.array([0.52, -0.28, 0.80]), np.array([0.08, -0.92, -0.38]), ['subclavian_a', 'rib1', 'parietal_pleura', 'bp_sup_trunk', 'bp_mid_trunk', 'bp_inf_trunk']),
            ('ccb', 'linear', 0.048, 0.050, ccb_c, np.array([0.971705, -0.213211, 0.101643]), np.array([0.028392, -0.321773, -0.946391]), ['bp_lat_cord', 'bp_post_cord', 'bp_med_cord', 'axillary_a', 'axillary_v', 'subclavius', 'clavipect_fascia', 'rib2', 'parietal_pleura']),
            ('axb', 'linear', 0.048, 0.060, axb_c, np.array([0.98, 0.0, 0.20]),  np.array([0.20, 0.0, -0.98]),   ['brachial_a', 'brachial_v', 'median_n', 'ulnar_n', 'radial_n', 'mcn', 'coracobrach', 'biceps_sh', 'humerus']),
            ('scp', 'hockey', 0.032, 0.032, scp_c, np.array([0.55, 0.05, 0.83]),  np.array([0.82, -0.06, -0.57]), ['scp_n', 'scm', 'inv_cerv_fascia', 'prevert_fascia']),
            ('ssb', 'linear', 0.048, 0.065, ssb_c, np.array([0.98, 0.05, 0.20]),  np.array([0.02, -0.98, 0.19]),  ['suprascap_n', 'suprascap_a', 'stsl', 'supraspinatus', 'scapula']),
        ]

    elif pod == 'hip':
        fn_c = pt_center(meshes, 'fn', (-0.030, -0.010))
        fa_c = pt_center(meshes, 'fa', (-0.030, -0.010))
        fem_tgt = 0.6 * fn_c + 0.4 * fa_c
        ificb_tgt = np.array([fn_c[0] - 0.008, -0.008, fn_c[2]])
        peng_tgt = np.array([-0.082, 0.015, 0.044])
        sficb_tgt = np.array([-0.106, 0.056, 0.044])
        specs = [
            ('peng',  'convex', 0.072, 0.065, peng_tgt,  np.array([0.98, 0.0, -0.18]),  np.array([0.0, -0.08, -1.0]), ['hip_bone', 'psoas_tendon', 'psoas', 'iliacus', 'fa', 'fv', 'fn']),
            ('ificb', 'linear', 0.044, 0.045, ificb_tgt, np.array([1.0, 0.0, 0.0]),    np.array([0.0, 0.0, -1.0]),   ['fn', 'fa', 'iliacus', 'sartorius', 'fascia_iliaca', 'fascia_lata']),
            ('sficb', 'linear', 0.044, 0.055, sficb_tgt, np.array([0.18, 0.98, 0.0]),   np.array([-0.25, 0.0, -0.97]),['sartorius', 'int_oblique', 'iliacus', 'fascia_iliaca', 'fascia_lata', 'dcia']),
            ('fem',   'linear', 0.044, 0.042, fem_tgt,   np.array([1.0, 0.0, 0.0]),    np.array([0.0, 0.0, -1.0]),   ['fn', 'fa', 'fv', 'fascia_iliaca', 'fascia_lata', 'iliacus', 'psoas']),
        ]

    elif pod == 'thorax_abd':
        # PECS I & II: lateral pectoralis minor / 3rd-4th rib anterior axillary fold
        pec_min_c = pt_center(meshes, 'pec_minor', (0.11, 0.19))
        pecs_tgt = np.array([pec_min_c[0] - 0.016, pec_min_c[1] - 0.006, pec_min_c[2]])
        pecs_beam = np.array([0.36, -0.16, -0.92])
        pecs_lat = np.array([0.84, 0.42, 0.34])

        # SAP: mid-axillary chest wall over 5th-6th rib capturing LD over Serratus Anterior + long thoracic & thoracodorsal nerves
        sap_tgt = np.array([-0.127, 0.140, -0.055])
        sap_beam = np.array([0.84, 0.0, 0.54])
        sap_lat = np.array([-0.35, 0.68, 0.64])

        # ESP: posterior parasagittal ~3.1 cm lateral to T5 midline right over T5 TP tip + rib5 + pleura + dorsal rami
        t5_c = pt_center(meshes, 't5')
        esp_tgt = np.array([t5_c[0] - 0.031, t5_c[1] + 0.010, t5_c[2]])
        esp_beam = np.array([0.04, 0.0, 0.999])
        esp_lat = np.array([0.0, 1.0, 0.0])

        # TAP: lateral abdominal flank midway between costal margin and iliac crest
        io_c = pt_center(meshes, 'int_obl', (-0.15, -0.07))
        tap_tgt = np.array([io_c[0] - 0.018, -0.115, io_c[2]])
        tap_beam = np.array([0.78, 0.0, -0.62])
        tap_lat = np.array([0.62, 0.0, 0.78])

        # RSB: paramedian right Rectus Abdominis just above umbilicus with Linea Alba medial edge
        ra_c = pt_center(meshes, 'rectus_abd', (-0.07, 0.01))
        rsb_tgt = np.array([ra_c[0] + 0.024, -0.035, ra_c[2]])
        rsb_beam = np.array([0.08, 0.0, -0.997])
        rsb_lat = np.array([0.997, 0.0, 0.08])

        # QLB: posterolateral flank above iliac crest at L3 level ("shamrock": QL + Psoas + Erector spinae + L3 TP)
        l3_c = pt_center(meshes, 'l3')
        ql_c = pt_center(meshes, 'quad_lumb', (l3_c[1] - 0.02, l3_c[1] + 0.02))
        qlb_tgt = np.array([ql_c[0] - 0.006, l3_c[1], ql_c[2]])
        qlb_beam = np.array([0.84, 0.0, 0.54])
        qlb_lat = np.array([-0.54, 0.0, 0.84])

        specs = [
            ('pecs', 'linear', 0.054, 0.062, pecs_tgt, pecs_lat, pecs_beam, ['pec_maj_stern', 'pec_minor', 'serratus_ant', 'clavipect_fascia', 'lat_pectoral_n', 'pectoral_branch_a', 'rib4', 'parietal_pleura']),
            ('sap',  'linear', 0.056, 0.056, sap_tgt,  sap_lat,  sap_beam,  ['lat_dorsi', 'serratus_ant', 'long_thoracic_n', 'thoracodorsal_n', 'rib6', 'parietal_pleura']),
            ('esp',  'linear', 0.054, 0.064, esp_tgt,  esp_lat,  esp_beam,  ['rhomboid_maj', 'longissimus_t', 'thoracic_dorsal_rami', 't5', 'rib5', 'parietal_pleura']),
            ('tap',  'linear', 0.052, 0.055, tap_tgt,  tap_lat,  tap_beam,  ['ext_obl', 'int_obl', 'trans_abd', 'intercostal_n', 'peritoneum']),
            ('rsb',  'linear', 0.050, 0.050, rsb_tgt,  rsb_lat,  rsb_beam,  ['linea_alba', 'rectus_abd', 'ant_rectus_sheath', 'post_rectus_sheath', 'ant_cut_intercostal_n', 'peritoneum']),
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
            ('sij',    'convex', 0.064, 0.088, ps_c,     sij_lat,  sij_beam,  ['glut_max_r', 'ilium_r', 'sacrum', 'post_si_lig', 's1_s3_lat_branches']),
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
        ipack_tgt = np.array([-0.074, 0.090, -0.020])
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
            ('acb',       'linear', 0.048, 0.060, fa_c,      acb_lat,   acb_beam,   ['sartorius', 'vasoadductor_mem', 'vastus_med', 'femoral_a', 'saphenous_n', 'nvm']),
            ('pop',       'linear', 0.050, 0.058, pop_tgt,   pop_lat,   pop_beam,   ['biceps_fem_long', 'semimembranosus', 'tibial_n', 'common_fibular_n', 'vl_paraneural', 'popliteal_a']),
            ('ipack',     'convex', 0.060, 0.062, ipack_tgt, ipack_lat, ipack_beam, ['femur', 'knee_capsule', 'popliteal_a', 'tibial_n']),
            ('ankle_ptn', 'hockey', 0.034, 0.036, ptn_c,     ptn_lat,   ptn_beam,   ['flexor_ret', 'post_tibial_a', 'tibial_n', 'tibia']),
            ('ankle_dpn', 'hockey', 0.034, 0.030, dpn_tgt,   dpn_lat,   dpn_beam,   ['ant_tibial_a', 'deep_fibular_n', 'tibia']),
        ]

    elif pod == 'upper_limb':
        # ELBOW_MEDIAN: Anterior cubital fossa transverse (median n., brachial a., pronator teres, brachialis, humerus)
        em_med = pt_center(meshes, 'median_n', (0.11, 0.16))
        em_bra = pt_center(meshes, 'brachial_a', (0.11, 0.16))
        em_tgt = 0.5 * em_med + 0.5 * em_bra
        em_beam = np.array([0.08, 0.0, -0.997])
        em_lat = np.array([0.997, 0.0, 0.08])

        # ELBOW_RADIAL: Anterolateral distal humerus / radial spiral groove (radial n., brachioradialis, brachialis, humerus)
        er_rad = pt_center(meshes, 'radial_n', (0.13, 0.19))
        er_tgt = np.array([er_rad[0], er_rad[1], er_rad[2]])
        er_beam = np.array([0.74, 0.0, -0.67])
        er_lat = np.array([0.67, 0.0, 0.74])

        # FOREARM_ULNAR: Anteromedial mid-forearm (ulnar n., ulnar a., FCU, FDS, FDP, ulna)
        fu_uln = pt_center(meshes, 'ulnar_n', (0.00, 0.06))
        fu_ua = pt_center(meshes, 'ulnar_a', (0.00, 0.06))
        fu_tgt = 0.5 * fu_uln + 0.5 * fu_ua
        fu_beam = np.array([-0.38, 0.0, -0.925])
        fu_lat = np.array([0.925, 0.0, -0.38])

        # WRIST_CARPAL: Volar proximal carpal tunnel crease (median n., flexor retinaculum, FDS, FDP, FPL, ulnar a., scaphoid/radius/ulna)
        wc_med = pt_center(meshes, 'median_n', (-0.102, -0.092))
        wc_ua = pt_center(meshes, 'ulnar_a', (-0.102, -0.092))
        wc_tgt = np.array([0.55 * wc_med[0] + 0.45 * wc_ua[0], -0.097, 0.5 * (wc_med[2] + wc_ua[2])])
        wc_beam = np.array([0.05, 0.0, -0.9987])
        wc_lat = np.array([0.9987, 0.0, 0.05])

        specs = [
            ('elbow_median',  'linear', 0.044, 0.042, em_tgt, em_lat, em_beam, ['median_n', 'brachial_a', 'brachialis', 'pronator_teres_hum', 'humerus']),
            ('elbow_radial',  'linear', 0.044, 0.040, er_tgt, er_lat, er_beam, ['radial_n', 'brachioradialis', 'brachialis', 'humerus']),
            ('forearm_ulnar', 'linear', 0.044, 0.042, fu_tgt, fu_lat, fu_beam, ['ulnar_n', 'ulnar_a', 'fcu_hum', 'fds_hu', 'fdp', 'ulna']),
            ('wrist_carpal',  'hockey', 0.034, 0.034, wc_tgt, wc_lat, wc_beam, ['median_n', 'flexor_retinaculum_hand', 'fds_hu', 'fdp', 'fpl', 'ulnar_a']),
        ]

    press_by_id = {}
    if os.path.exists(str(PRESETS_MANIFEST_PATH)):
        pm = json.load(open(str(PRESETS_MANIFEST_PATH)))
        press_by_id = {p['id']: float(p.get('pressMm', 0.0)) for p in pm.get('presets', [])}

    print(f'=== CALIBRATION REPORT: {pod} ===')
    for pid, probe, w, d, tgt, lat, beam, must_hit in specs:
        press_mm = press_by_id.get(pid, 12.0 if pid == 'ccb' else 0.0)
        anchor = ray_skin_anchor(skin, tgt, beam, out_bias=0.0)
        hits, miss = slice_check(meshes, manifest, anchor, lat, beam, w, d, must_hit, press_mm=press_mm, probe_kind=probe)
        b_n = beam / np.linalg.norm(beam)
        l_n = lat - b_n * np.dot(lat, b_n)
        l_n /= np.linalg.norm(l_n)
        print(f'\n[{pid}] probe={probe} width={w*1000:.0f}mm depth={d*1000:.0f}mm press={press_mm:.0f}mm miss={miss}')
        print(f'  anchor: [{anchor[0]:.4f}, {anchor[1]:.4f}, {anchor[2]:.4f}]')
        print(f'  lat:    [{l_n[0]:.4f}, {l_n[1]:.4f}, {l_n[2]:.4f}]')
        print(f'  beam:   [{b_n[0]:.4f}, {b_n[1]:.4f}, {b_n[2]:.4f}]')
        top_hits = sorted(hits.items(), key=lambda kv: kv[1][1])[:22]
        for sid, (cnt, d0, d1, u0, u1) in top_hits:
            mark = '*' if sid in must_hit else ' '
            print(f'   {mark} {sid:22s}: n={cnt:4d} depth=[{d0:5.1f},{d1:5.1f}]mm u=[{u0:+5.1f},{u1:+5.1f}]mm')


def verify_and_write_presets_manifest() -> int:
    from config import POD_PRESETS_MANIFEST_PATH, POD_SPECS, pod_manifest_path, pod_raw_glb_path

    if not os.path.exists(str(PRESETS_MANIFEST_PATH)):
        print('Missing src/education/presets_manifest.json', file=sys.stderr)
        return 1

    pm = json.loads(open(str(PRESETS_MANIFEST_PATH)).read())
    out_pm = json.loads(json.dumps(pm))
    out_pm['schemaVersion'] = '5.3.0'
    out_pm['generatedFrom'] = 'pipeline/calibrate_presets.py + public/models/*_manifest.json'

    meshes_by_region = {}
    cats_by_region = {}
    for r in POD_SPECS:
        man = json.loads(pod_manifest_path(r).read_text())
        cats_by_region[r] = {s['id']: s['category'] for s in man['structures']}
        sc = trimesh.load(str(pod_raw_glb_path(r)), force='scene', process=False)
        meshes_by_region[r] = {sid: m for sid, m in sc.geometry.items() if isinstance(m, trimesh.Trimesh)}

    # Enrichments for newly recovered/authored v5 structures when genuinely visible inside slice
    CANDIDATE_ENRICH = {
        'gon': ['trapezius_desc', 'suboccipital_fascia', 'semispinalis_colli', 'third_occipital_n', 'occipital_a'],
        'son': ['angular_v'],
        'ion': ['angular_a'],
        'mn': ['mylohyoid_n', 'submental_a', 'submental_v'],
        'max_ppf': ['trans_facial_a', 'angular_v'],
        'parotid': ['parotid_duct', 'trans_facial_a', 'retromandibular_post_v', 'occipital_v', 'occipital_a'],
        'submand': ['mylohyoid_n', 'submental_a', 'submental_v', 'common_facial_v'],
        'isb': ['trans_cerv_deep_a', 'deep_cervical_a', 'semispinalis_colli'],
        'stb': ['trans_cerv_deep_a', 'trans_cerv_sup_a'],
        'axb': ['lat_im_septum_arm', 'med_im_septum_arm', 'axillary_musc_n', 'subscapular_a', 'subscapular_v'],
        'pecs': ['ext_intercostal_mem', 'int_intercostal_mem', 'sup_intercostal_v'],
        'sap': ['ext_intercostal_mem', 'int_intercostal_mem'],
        'esp': ['semispinalis_thoracis', 'ext_intercostal_mem', 'int_intercostal_mem'],
        'tap': ['diaphragmatic_fascia', 'musculophrenic_a', 'musculophrenic_v'],
        'rsb': ['musculophrenic_a', 'musculophrenic_v'],
        'qlb': ['kidney', 'lumbar_a', 'lumbar_v', 'asc_lumbar_v'],
        'l_mbb': ['intermuscular_septum_lumbar_r', 'l1_medial_branch', 'lumbar_a', 'lumbar_v'],
        'l_neur': ['intermuscular_septum_lumbar_r', 'l1_medial_branch'],
        'ipack': ['oblique_popliteal_lig', 'genicular_v'],
        'pop': ['genicular_v', 'post_im_septum_leg'],
        'ankle_ptn': ['sup_fibular_ret', 'post_im_septum_leg'],
        'ankle_dpn': ['ant_im_septum_leg', 'sup_fibular_ret', 'inf_fibular_ret'],
    }

    def resolve_side_id(sid: str, side: str, cats: dict) -> str:
        if side == 'right':
            return sid
        if sid.endswith('_r') and (sid[:-2] + '_l') in cats:
            return sid[:-2] + '_l'
        if (sid + '_l') in cats:
            return sid + '_l'
        if sid in ('lung_sup', 'lung_mid') and 'lung_l_sup' in cats:
            return 'lung_l_sup'
        if sid == 'lung_inf' and 'lung_l_inf' in cats:
            return 'lung_l_inf'
        return sid

    errors = []
    for p in out_pm['presets']:
        pid = p['id']
        r = p['region']
        meshes = meshes_by_region[r]
        cats = cats_by_region[r]
        pose = p['rightLocalPose']
        press_mm = float(p.get('pressMm', 0.0))
        skin = meshes['skin']
        w = float(p.get('apertureWidthM', p.get('transducerWidthM', 0.048)))
        d = float(p['depthM'])
        req = p.get('requiredTargets', [])

        hits_right = {}
        left_miss = []
        right_miss = []
        for side in ('right', 'left'):
            sx = -1.0 if side == 'left' else 1.0
            anchor = np.asarray([pose['anchor'][0] * sx, pose['anchor'][1], pose['anchor'][2]], dtype=np.float64)
            lat = np.asarray([pose['lat'][0] * sx, pose['lat'][1], pose['lat'][2]], dtype=np.float64)
            beam = np.asarray([pose['beam'][0] * sx, pose['beam'][1], pose['beam'][2]], dtype=np.float64)

            # Match runtime ProbePose.frame() skin raycast + pressMm advance
            b = beam / np.linalg.norm(beam)
            ray_back = 0.22
            ray_orig = anchor - b * ray_back
            locs, _, _ = skin.ray.intersects_location(ray_origins=ray_orig[None, :], ray_directions=b[None, :])
            if len(locs) > 0:
                dists = np.linalg.norm(locs - ray_orig[None, :], axis=1)
                best = locs[int(np.argmin(np.abs(dists - ray_back)))]
                origin = best + b * (press_mm / 1000.0)
            else:
                origin = anchor + b * (press_mm / 1000.0)

            side_req = [resolve_side_id(t, side, cats) for t in req]
            hits, miss = slice_check(meshes, {'structures': [{'id': k} for k in cats]}, origin, lat, beam, w, d, side_req, press_mm=0.0, probe_kind=p['probe'])
            if p['probe'] == 'convex':
                theta_max = float(p.get('thetaMaxRad', 0.5))
                radius_m = float(p.get('radiusM', 0.05))
                l_n = lat - b * np.dot(lat, b)
                l_n /= np.linalg.norm(l_n)
                elev = np.cross(l_n, b)
                elev /= np.linalg.norm(elev)
                tol = 0.0014
                hits = {}
                for sid, m in meshes.items():
                    if sid == 'skin' or cats.get(sid) == 'skin':
                        continue
                    V, F = m.vertices, m.faces
                    e = (V - origin[None, :]) @ elev
                    ef = e[F]
                    cross = (ef.min(axis=1) <= tol) & (ef.max(axis=1) >= -tol)
                    if not np.any(cross):
                        continue
                    Fc = F[cross]
                    pts_list = []
                    near_v = Fc[np.abs(ef[cross]) <= tol]
                    if len(near_v):
                        pts_list.append(V[near_v])
                    for i0, i1 in ((0, 1), (1, 2), (2, 0)):
                        ea, eb = e[Fc[:, i0]], e[Fc[:, i1]]
                        me = ((ea <= 0) & (eb >= 0)) | ((ea >= 0) & (eb <= 0))
                        if np.any(me):
                            dn = ea[me] - eb[me]
                            t = np.where(np.abs(dn) > 1e-12, ea[me] / np.where(np.abs(dn) > 1e-12, dn, 1.0), 0.5)
                            pts_list.append(V[Fc[me, i0]] + t[:, None] * (V[Fc[me, i1]] - V[Fc[me, i0]]))
                    if not pts_list:
                        continue
                    pts = np.vstack(pts_list)
                    rp = pts - origin[None, :]
                    u = rp @ l_n
                    dv = rp @ b
                    r_tot = dv + radius_m
                    r_rad = np.hypot(u, r_tot)
                    th = np.arctan2(u, r_tot)
                    r_depth = r_rad - radius_m
                    in_fov = (np.abs(th) <= theta_max + 0.02) & (r_depth >= 0.0) & (r_depth <= d + tol)
                    if np.any(in_fov):
                        dh = r_depth[in_fov] * 1000.0
                        uh = u[in_fov] * 1000.0
                        hits[sid] = (int(in_fov.sum()), float(dh.min()), float(dh.max()), float(uh.min()), float(uh.max()))
                miss = [t for t in side_req if t not in hits]

            if side == 'right':
                hits_right = hits
                right_miss = miss
                if miss:
                    errors.append(f'{r}:{pid} (right) missing required targets: {miss}')
            else:
                left_miss = miss
                if miss:
                    errors.append(f'{r}:{pid} (left) missing required targets: {miss}')

        # Add genuinely hit new structures into conditionalTargets & labels in public/models/presets_manifest.json
        for cand in CANDIDATE_ENRICH.get(pid, []):
            if cand in hits_right and cand in cats:
                if cand not in p['conditionalTargets'] and cand not in p['requiredTargets']:
                    p['conditionalTargets'].append(cand)
                if cand not in p['labels']:
                    p['labels'].append(cand)

        status = 'PASS (R+L)' if (not right_miss and not left_miss) else f'FAIL R={right_miss} L={left_miss}'
        extra_hits = [c for c in CANDIDATE_ENRICH.get(pid, []) if c in hits_right]
        print(f'  [{r:10s}] {pid:10s} ({p["probe"]:6s}) hitsR={len(hits_right):2d} {status} new_hits={extra_hits}')

    POD_PRESETS_MANIFEST_PATH.write_text(json.dumps(out_pm, indent=2))
    print(f'[calibrate_presets] Wrote {POD_PRESETS_MANIFEST_PATH} ({len(out_pm["presets"])} presets)')
    if errors:
        for e in errors:
            print('  ERROR:', e, file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--pod', required=False, choices=['head_face', 'neck_bp', 'hip', 'thorax_abd', 'spine_pain', 'lower_limb', 'upper_limb'])
    ap.add_argument('--all', action='store_true')
    args = ap.parse_args()
    if args.all:
        for p in ['head_face', 'neck_bp', 'hip', 'thorax_abd', 'spine_pain', 'lower_limb', 'upper_limb']:
            calibrate_pod(p)
        sys.exit(verify_and_write_presets_manifest())
    elif args.pod:
        calibrate_pod(args.pod)
