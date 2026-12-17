#!/usr/bin/env python3
"""CI validation gate for SonoBody v4.0 anatomical graph, R02/R03/R04 presets, and R05 provenance parity.

python3 tests/anatomy/validate_graph_and_presets.py
"""
from __future__ import annotations

import json
import math
import os
import sys
from pathlib import Path

import numpy as np
import trimesh
from scipy.spatial import cKDTree

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / 'pipeline'))

from config import (  # noqa: E402
    GRAPH_V4_PATH,
    PRESETS_MANIFEST_PATH,
    PROVENANCE_PATH,
    STARTUP_BLEND_SHA256,
    STARTUP_BLEND_SIZE,
    TESTS_ANATOMY_DIR,
    pod_manifest_path,
    pod_raw_glb_path,
)

ALL_REGIONS = ('head_face', 'neck_bp', 'thorax_abd', 'spine_pain', 'hip', 'lower_limb', 'upper_limb')
NON_BP_CERVICAL = {
    'phrenic_n', 'vagus_n', 'symp_trunk', 'symp_ganglia', 'rec_laryngeal_n',
    'scp_n', 'accessory_n', 'glossophar_n', 'hypoglossal_n',
}
CCB_REQUIRED_9 = (
    'bp_lat_cord', 'bp_post_cord', 'bp_med_cord',
    'axillary_a', 'axillary_v',
    'subclavius', 'clavipect_fascia', 'rib2', 'parietal_pleura',
)


def runtime_probe_origin(skin_mesh: trimesh.Trimesh, anchor: np.ndarray, beam: np.ndarray, press_mm: float) -> np.ndarray:
    """Replicate src/probe.ts ProbePose.frame() skin raycast + pressMm advance."""
    b = beam / np.linalg.norm(beam)
    ray_back = 0.22
    ray_orig = anchor - b * ray_back
    locs, _, _ = skin_mesh.ray.intersects_location(
        ray_origins=ray_orig[None, :],
        ray_directions=b[None, :],
    )
    if len(locs) > 0:
        dists = np.linalg.norm(locs - ray_orig[None, :], axis=1)
        best = locs[int(np.argmin(np.abs(dists - ray_back)))]
        return best + b * (press_mm / 1000.0)
    return anchor + b * (press_mm / 1000.0)


def check_slice_hits(meshes: dict, cats: dict, origin: np.ndarray, lat: np.ndarray, beam: np.ndarray,
                     probe_kind: str, width_m: float, depth_m: float, theta_max: float = 0.5, radius_m: float = 0.05) -> dict:
    b = beam / np.linalg.norm(beam)
    l = lat - b * np.dot(lat, b)
    l /= np.linalg.norm(l)
    elev = np.cross(l, b)
    elev /= np.linalg.norm(elev)

    tol = 0.0014
    hw = width_m * 0.5
    hits = {}
    for sid, m in meshes.items():
        if sid == 'skin' or cats.get(sid) == 'skin':
            continue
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
        u = rp @ l
        d = rp @ b

        if probe_kind == 'convex':
            r_tot = d + radius_m
            r_rad = np.hypot(u, r_tot)
            th = np.arctan2(u, r_tot)
            r_depth = r_rad - radius_m
            in_fov = (np.abs(th) <= theta_max + 0.02) & (r_depth >= 0.0) & (r_depth <= depth_m + tol)
            if np.any(in_fov):
                dh = r_depth[in_fov] * 1000.0
                uh = u[in_fov] * 1000.0
                hits[sid] = {
                    'count': int(in_fov.sum()),
                    'dMinMm': round(float(dh.min()), 2),
                    'dMaxMm': round(float(dh.max()), 2),
                    'uMinMm': round(float(uh.min()), 2),
                    'uMaxMm': round(float(uh.max()), 2),
                }
        else:
            in_fov = (u >= -hw - tol) & (u <= hw + tol) & (d >= 0.0) & (d <= depth_m + tol)
            if np.any(in_fov):
                dh = d[in_fov] * 1000.0
                uh = u[in_fov] * 1000.0
                hits[sid] = {
                    'count': int(in_fov.sum()),
                    'dMinMm': round(float(dh.min()), 2),
                    'dMaxMm': round(float(dh.max()), 2),
                    'uMinMm': round(float(uh.min()), 2),
                    'uMaxMm': round(float(uh.max()), 2),
                }
    return hits


def validate_provenance_and_graph() -> list[str]:
    errors = []
    prov = json.loads(PROVENANCE_PATH.read_text())
    sa = prov['sourceAsset']
    if sa['sha256'] != STARTUP_BLEND_SHA256:
        errors.append(f'Provenance sha256 mismatch: {sa["sha256"]} != {STARTUP_BLEND_SHA256}')
    if sa['sizeBytes'] != STARTUP_BLEND_SIZE:
        errors.append(f'Provenance sizeBytes mismatch: {sa["sizeBytes"]} != {STARTUP_BLEND_SIZE}')

    prov_keys = {(s['region'], s['id']) for s in prov['structures']}
    expected_keys = set()
    for r in ALL_REGIONS:
        man = json.loads(pod_manifest_path(r).read_text())
        for s in man['structures']:
            expected_keys.add((r, s['id']))
    missing_prov = expected_keys - prov_keys
    if missing_prov:
        errors.append(f'Provenance missing {len(missing_prov)} structure entries: {sorted(missing_prov)[:5]}')

    graph = json.loads(GRAPH_V4_PATH.read_text())
    if set(graph['regions'].keys()) != set(ALL_REGIONS):
        errors.append(f'Graph regions mismatch: {set(graph["regions"].keys())}')
    nodes_by_key = {(n['region'], n['id']): n for n in graph['nodes']}
    if expected_keys - set(nodes_by_key.keys()):
        errors.append('Graph nodes missing manifest structures')

    # Verify BP vs non-BP separation
    for nid in NON_BP_CERVICAL:
        node = nodes_by_key.get(('neck_bp', nid))
        if not node:
            errors.append(f'Missing non-BP node neck_bp:{nid}')
        elif node['isBrachialPlexus']:
            errors.append(f'Non-BP node neck_bp:{nid} erroneously flagged as isBrachialPlexus')

    for e in graph['edges']:
        if e['expectedConnected'] and not e['fovExit'] and e['minSurfaceDistMm'] >= 1.0:
            errors.append(
                f'R02 graph gap >= 1.0 mm: {e["id"]} ({e["minSurfaceDistMm"]:.3f} mm)'
            )
        if e['region'] == 'neck_bp' and e['plexusTrack'] == 'brachial_plexus':
            if e['parentId'] in NON_BP_CERVICAL or e['childId'] in NON_BP_CERVICAL:
                errors.append(f'BP vs non-BP separation violated in edge {e["id"]}')

    # Independently re-measure every BP junction on built neck_bp_v1_raw.glb
    sc_neck = trimesh.load(str(pod_raw_glb_path('neck_bp')), force='scene', process=False)
    pts_cache = {}
    tree_cache = {}

    def get_pts(sid):
        if sid not in pts_cache:
            m = sc_neck.geometry[sid]
            s, _ = trimesh.sample.sample_surface(m, min(12000, max(3000, len(m.faces) * 2)), seed=7)
            pts_cache[sid] = np.vstack([np.asarray(m.vertices, np.float64), s])
        return pts_cache[sid]

    bp_edges = [e for e in graph['edges'] if e['region'] == 'neck_bp' and e['plexusTrack'] == 'brachial_plexus']
    max_bp_mm = 0.0
    for e in bp_edges:
        pa = get_pts(e['parentId'])
        pb = get_pts(e['childId'])
        if e['childId'] not in tree_cache:
            tree_cache[e['childId']] = cKDTree(pb)
        d_mm = float(tree_cache[e['childId']].query(pa)[0].min()) * 1000.0
        max_bp_mm = max(max_bp_mm, d_mm)
        if d_mm >= 1.0:
            errors.append(f'R02 mesh verification gap >= 1.0 mm: {e["parentId"]} -> {e["childId"]} = {d_mm:.3f} mm')

    # Verify fill_neck_bp_audit.json
    audit_path = TESTS_ANATOMY_DIR / 'fill_neck_bp_audit.json'
    if not audit_path.exists():
        errors.append('Missing tests/anatomy/fill_neck_bp_audit.json')
    else:
        audit = json.loads(audit_path.read_text())
        if audit.get('growthOverlapVoxels'):
            errors.append(f'fill_neck_bp growth overlapped protected structures: {audit["growthOverlapVoxels"]}')
        if 'growthOverlapVoxels' not in audit:
            errors.append('fill_neck_bp_audit.json missing growthOverlapVoxels field')
        if len(audit.get('muscles', {})) < 15 or len(audit.get('clearances', {})) < 10:
            errors.append('fill_neck_bp_audit.json incomplete muscle/clearance telemetry')

    print(f'[validate_graph] Provenance={len(prov_keys)} structs, Graph={len(nodes_by_key)} nodes / {len(graph["edges"])} edges, BP max junction gap={max_bp_mm:.3f}mm')
    return errors


def validate_presets_and_ccb() -> list[str]:
    errors = []
    manifest = json.loads(PRESETS_MANIFEST_PATH.read_text())
    presets = manifest['presets']
    print(f'[validate_presets] Checking {len(presets)} presets across {len(ALL_REGIONS)} regions...')

    meshes_by_region = {}
    cats_by_region = {}
    for r in ALL_REGIONS:
        man = json.loads(pod_manifest_path(r).read_text())
        cats_by_region[r] = {s['id']: s['category'] for s in man['structures']}
        sc = trimesh.load(str(pod_raw_glb_path(r)), force='scene', process=False)
        meshes_by_region[r] = {sid: m for sid, m in sc.geometry.items() if isinstance(m, trimesh.Trimesh)}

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

    for p in presets:
        pid = p['id']
        r = p['region']
        meshes = meshes_by_region[r]
        cats = cats_by_region[r]

        for req_id in p.get('requiredTargets', []):
            if req_id not in cats:
                errors.append(f'R04 {r}:{pid} requiredTarget {req_id} missing from {r} manifest')
        for cond_id in p.get('conditionalTargets', []):
            if cond_id not in cats:
                errors.append(f'R04 {r}:{pid} conditionalTarget {cond_id} missing from {r} manifest')

        pose = p['rightLocalPose']
        width_m = float(p.get('apertureWidthM', p.get('transducerWidthM', 0.048)))
        depth_m = float(p['depthM'])
        skin = meshes['skin']

        for side in ('right', 'left'):
            sx = -1.0 if side == 'left' else 1.0
            anchor = np.asarray([pose['anchor'][0] * sx, pose['anchor'][1], pose['anchor'][2]], dtype=np.float64)
            lat = np.asarray([pose['lat'][0] * sx, pose['lat'][1], pose['lat'][2]], dtype=np.float64)
            beam = np.asarray([pose['beam'][0] * sx, pose['beam'][1], pose['beam'][2]], dtype=np.float64)
            origin = runtime_probe_origin(skin, anchor, beam, float(p.get('pressMm', 0.0)))

            hits = check_slice_hits(
                meshes, cats, origin, lat, beam,
                p['probe'], width_m, depth_m,
                float(p.get('thetaMaxRad', 0.5)), float(p.get('radiusM', 0.05)),
            )

            side_req = [resolve_side_id(t, side, cats) for t in p.get('requiredTargets', [])]
            miss_req = [t for t in side_req if t not in hits]
            if miss_req:
                errors.append(f'R04 {r}:{pid} ({side}) missing requiredTargets in runtime slice: {miss_req}')

            if pid == 'ccb':
                ccb_targets = [resolve_side_id(t, side, cats) for t in CCB_REQUIRED_9]
                miss_ccb9 = [t for t in ccb_targets if t not in hits]
                if miss_ccb9:
                    errors.append(f'R03 CCB ({side}) runtime ({width_m*1000:.0f}x{depth_m*1000:.0f}mm) missed targets: {miss_ccb9}')
                else:
                    cords = [resolve_side_id(c, side, cats) for c in ('bp_lat_cord', 'bp_post_cord', 'bp_med_cord')]
                    cord_dmins = [hits[c]['dMinMm'] for c in cords]
                    cord_dmaxs = [hits[c]['dMaxMm'] for c in cords]
                    cord_span = max(cord_dmaxs) - min(cord_dmins)
                    if cord_span > 18.0:
                        errors.append(f'R03 CCB ({side}) cords spread too wide: depth span={cord_span:.1f}mm > 18.0mm')
                    print(f'  [R03 CCB {side.upper()} PASS] {width_m*1000:.0f}x{depth_m*1000:.0f}mm press={p.get("pressMm")}mm cord_depth_span={cord_span:.1f}mm:')
                    for t in ccb_targets:
                        h = hits[t]
                        print(f'    {t:18s}: n={h["count"]:4d} d=[{h["dMinMm"]:5.1f},{h["dMaxMm"]:5.1f}]mm u=[{h["uMinMm"]:+5.1f},{h["uMaxMm"]:+5.1f}]mm')

    return errors


def main() -> None:
    all_errors = []
    all_errors.extend(validate_provenance_and_graph())
    all_errors.extend(validate_presets_and_ccb())
    if all_errors:
        print('\n[validate_graph_and_presets] FAILURES:')
        for err in all_errors:
            print('  -', err)
        sys.exit(1)
    print('\n[validate_graph_and_presets] ALL GATES PASSED (R02, R03, R04, R05 provenance & graph integrity)!')


if __name__ == '__main__':
    main()
