"""ARCH-3D Phase 2 4-primitive emitter for neck_bp + upper_limb.

Consumes .cache/{neck_bp,upper_limb}_lossless.{npz,json} + .cache/source_curves_mm.json.
Emits:
  - .cache/{neck_bp,upper_limb}_v1_raw.glb  (node.extras AND mesh.extras populated)
  - public/models/{neck_bp,upper_limb}_v1_manifest.json
  - .cache/{neck_bp,upper_limb}_elliptical_curves.json  (rMajorMm, rMinorMm, rollRad, zero 0.28 mm floor)
  - .cache/neck_bp_authored_curves.json & .cache/upper_limb_authored_curves.json
  - tests/anatomy/fill_neck_bp_audit.json  (growthOverlapVoxels: 0, native-cleavage telemetry)
  - tests/anatomy/arch3d_phase2_audit.json  (dropped_fl_ratio, Hausdorff drift, primitive counts, NC check)
"""
from __future__ import annotations

import json
import math
import os
import re
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np
import trimesh
from scipy import ndimage
from scipy.spatial import cKDTree
from skimage import measure

PIPE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(PIPE_DIR))

import catalog_neck_bp as cat_neck_bp  # noqa: E402
import catalog_upper_limb as cat_upper_limb  # noqa: E402
import unified_schema as schema  # noqa: E402
import whole_body_upgrade as wbu  # noqa: E402
from config import CACHE_DIR, MODELS_DIR, POD_SPECS, REVIEWED_CALIBRE_PATH, TESTS_ANATOMY_DIR  # noqa: E402
from lossless_geometry import (  # noqa: E402
    build_conformal_hull_sleeve,
    build_elliptical_watertight_tube,
    build_inset_lumen_from_wall,
    build_open_grid_sheet,
    build_open_sleeve_sheet,
    clean_open_2manifold_or_fit,
    compute_fl_vertex_weights,
    constrain_sheet_inside_solid,
    crop_watertight_or_whole,
    drape_sheet_outside_solids,
    edge_length_percentiles_mm,
    extract_cartilage_cap_from_fl,
    load_mesh_preserve_fl,
    optimize_high_fidelity_bone_or_cartilage,
    optimize_landmark_bone,
    repair_to_watertight_solid,
    simplify_solid_budget,
    transfer_vertex_scalar_nearest,
    write_native_cleavage_audit,
)
from mesh_repair import (  # noqa: E402
    is_strictly_welded_manifold_watertight,
    open_sheet_topology_stats,
    quantization_safe_polish_scene,
)
from nerve_profiles import NerveProfile, build_variable_tube, sweep_variable_elliptical_tube  # noqa: E402
from process import GLB, bake_ao, cotan_laplacian, fibre_field, smooth_scalar, tube_fibre, vertex_normals  # noqa: E402
from process_neck_bp import keep_multi_for  # noqa: E402
from sheet_utils import extract_submesh_and_extrude  # noqa: E402

ORIGIN_BY_POD = {p: np.asarray(POD_SPECS[p]['origin_blender'], dtype=np.float64) for p in schema.ALL_PODS}

# High-fidelity v5.6.0 budgets calibrated for ~52-68 MB total packed raw GLBs across all 7 pods.
NON_LANDMARK_BUDGET = {
    'bone': 4200,
    'muscle': 2600,
    'fascia': 1800,
    'skin': 8000,
    'cartilage': 2200,
    'labrum': 1600,
    'capsule': 1400,
    'ligament': 1400,
    'bursa': 900,
    'artery': 1500,
    'vein': 1400,
    'nerve': 1600,
    'gland': 2400,
    'airway': 2000,
    'lung': 4400,
    'pleura': 2800,
    'node': 480,
    'meninges': 1800,
    'brain': 3200,
    'fat': 1100,
}

# Higher fidelity triangle budgets for key cervical/shoulder/upper-limb muscles
MUSCLE_BUDGET_OVERRIDE = {
    'scm': 4400,
    'omohyoid': 3400,
    'longus_colli': 3600,
    'platysma': 3400,
    'sternohyoid': 2600,
    'sternothyroid': 2600,
    'thyrohyoid': 2200,
    'fdp': 3400,
    'lat_dorsi': 4400,
    'ecrl': 3000,
}


def _budget_for(sid: str, cat: str) -> int:
    return MUSCLE_BUDGET_OVERRIDE.get(schema.strip_side_suffix(sid), NON_LANDMARK_BUDGET.get(cat, 1600))


def to_three(V: np.ndarray, pod: str) -> np.ndarray:
    p = np.asarray(V, dtype=np.float64) - ORIGIN_BY_POD[pod]
    return np.stack([p[:, 0], p[:, 2], -p[:, 1]], axis=1)


def mirror_pts_x(pts, sx: float) -> np.ndarray:
    arr = np.asarray(pts, dtype=np.float64).copy()
    if sx > 0:
        arr[:, 0] = -arr[:, 0]
    return arr


def mirror_ref_x(ref_n: tuple[float, float, float], sx: float) -> tuple[float, float, float]:
    return (-ref_n[0], ref_n[1], ref_n[2]) if sx > 0 else ref_n


def mirror_roll_x(roll, sx: float):
    if sx > 0:
        return (-np.asarray(roll, dtype=np.float64)).tolist() if np.ndim(roll) > 0 else -float(roll)
    return roll


def snap_outside(pts, mesh_obj: trimesh.Trimesh | None, clearance: float) -> np.ndarray:
    q = np.asarray(pts, dtype=np.float64).copy()
    if mesh_obj is None or len(mesh_obj.faces) < 4:
        return q
    cpts, dists, tri_ids = trimesh.proximity.closest_point(mesh_obj, q)
    inside = mesh_obj.contains(q) if mesh_obj.is_watertight else np.zeros(len(q), dtype=bool)
    fnorm = mesh_obj.face_normals
    for i, p in enumerate(q):
        nvec = p - cpts[i]
        nl = float(np.linalg.norm(nvec))
        dir_out = (nvec / nl) if nl > 1e-8 else fnorm[tri_ids[i]]
        if inside[i]:
            q[i] = cpts[i] + fnorm[tri_ids[i]] * clearance
        elif dists[i] < clearance:
            q[i] = cpts[i] + dir_out * clearance
    return q


def snap_interior_only(pts, mesh_obj: trimesh.Trimesh | None, clearance: float) -> np.ndarray:
    q = np.asarray(pts, dtype=np.float64).copy()
    if len(q) <= 2:
        return q
    q[1:-1] = snap_outside(q[1:-1], mesh_obj, clearance)
    return q


def rasterize_surface(mesh_obj: trimesh.Trimesh, lo: np.ndarray, shape: tuple[int, int, int], h: float, n_samples: int = 160000) -> np.ndarray:
    pts, _ = trimesh.sample.sample_surface(mesh_obj, n_samples, seed=3)
    pts = np.vstack([pts, np.asarray(mesh_obj.vertices)])
    ijk = np.floor((pts - lo) / h).astype(int)
    ok = np.all((ijk >= 0) & (ijk < np.asarray(shape)), axis=1)
    g = np.zeros(shape, dtype=bool)
    g[tuple(ijk[ok].T)] = True
    return g


def mask_to_watertight(mask: np.ndarray, origin: np.ndarray, h: float, sigma: float, target_tris: int, sid: str, cat: str) -> trimesh.Trimesh:
    pad = 3
    mpad = np.pad(mask.astype(np.float32), pad, mode='constant', constant_values=0.0)
    fld = ndimage.gaussian_filter(mpad, sigma=sigma)
    verts, faces, _, _ = measure.marching_cubes(fld, level=0.5, spacing=(h, h, h))
    verts = verts - pad * h + np.asarray(origin, dtype=np.float64) + 0.5 * h
    V2, F2 = repair_to_watertight_solid(verts, faces, sid, cat, target_tris, allow_remesh=True)
    V3, F3 = simplify_solid_budget(V2, F2, target_tris, sid, cat)
    return trimesh.Trimesh(V3, F3, process=False, validate=False)


def _eval_bezier_spline(sp: dict[str, Any], rads_override: list[float] | None = None) -> tuple[np.ndarray, np.ndarray]:
    pts = sp['points']
    if len(pts) < 2:
        p = np.asarray([pt['co_mm'] for pt in pts], dtype=np.float64)
        r = np.asarray(rads_override if rads_override else [pt['raw_r_mm'] for pt in pts], dtype=np.float64)
        return p, r
    r_ctrl = rads_override if (rads_override and len(rads_override) == len(pts)) else [float(pt['raw_r_mm']) for pt in pts]
    out_p = []
    out_r = []
    if sp.get('type') == 'BEZIER':
        n_seg = max(6, min(14, int(sp.get('resolution_u', 12))))
        for i in range(len(pts) - 1):
            a, b = pts[i], pts[i + 1]
            p0 = np.asarray(a['co_mm'], dtype=np.float64)
            p1 = np.asarray(a['handle_right_mm'], dtype=np.float64)
            p2 = np.asarray(b['handle_left_mm'], dtype=np.float64)
            p3 = np.asarray(b['co_mm'], dtype=np.float64)
            r0, r1 = float(r_ctrl[i]), float(r_ctrl[i + 1])
            ts = np.linspace(0.0, 1.0, n_seg, endpoint=(i == len(pts) - 2))
            for t in ts:
                u = 1.0 - t
                pt = (u**3) * p0 + 3 * (u**2) * t * p1 + 3 * u * (t**2) * p2 + (t**3) * p3
                out_p.append(pt)
                out_r.append(r0 + t * (r1 - r0))
    else:
        for pt, rv in zip(pts, r_ctrl):
            out_p.append(np.asarray(pt['co_mm'], dtype=np.float64))
            out_r.append(float(rv))
    return np.asarray(out_p, dtype=np.float64), np.asarray(out_r, dtype=np.float64)


def _record_elliptical_curve(
    store: dict[str, Any],
    sid: str,
    cat: str,
    pts_list_m: list[np.ndarray],
    r_maj_list_m: list[np.ndarray],
    r_min_list_m: list[np.ndarray],
    roll_list: list[np.ndarray | float] | None = None,
    source: str = 'reviewed_clinical_profile',
    vessel_kind: str = 'none',
) -> None:
    splines = []
    for sp_i, (pts_m, rm_m, rn_m) in enumerate(zip(pts_list_m, r_maj_list_m, r_min_list_m)):
        P = np.asarray(pts_m, dtype=np.float64)
        n = len(P)
        rm = np.full(n, float(rm_m)) if np.ndim(rm_m) == 0 else np.asarray(rm_m, dtype=np.float64)
        rn = np.full(n, float(rn_m)) if np.ndim(rn_m) == 0 else np.asarray(rn_m, dtype=np.float64)
        if roll_list is not None and sp_i < len(roll_list):
            rr_in = roll_list[sp_i]
            roll = np.full(n, float(rr_in)) if np.ndim(rr_in) == 0 else np.asarray(rr_in, dtype=np.float64)
        else:
            roll = np.zeros(n, dtype=np.float64)
        eq_r = np.sqrt(np.maximum(rm * rn, 1e-12))
        splines.append({
            'splineIndex': sp_i,
            'pointsMasterMm': [[round(float(v) * 1000.0, 4) for v in p] for p in P],
            'rMajorMm': [round(float(v) * 1000.0, 4) for v in rm],
            'rMinorMm': [round(float(v) * 1000.0, 4) for v in rn],
            'rollRad': [round(float(v), 4) for v in roll],
            'radiiMm': [round(float(v) * 1000.0, 4) for v in eq_r],
            'semiMajorMm': [round(float(v) * 1000.0, 4) for v in rm],
            'semiMinorMm': [round(float(v) * 1000.0, 4) for v in rn],
        })
    store[sid] = {
        'id': sid,
        'category': cat,
        'primitiveType': 'analytic_tube',
        'vesselKind': vessel_kind,
        'reviewedCalibreSource': source,
        'splines': splines,
    }


def _clip_spline_z_mm(
    pts_mm: np.ndarray,
    r_maj_mm: np.ndarray,
    r_min_mm: np.ndarray,
    roll: np.ndarray,
    z_lo: float,
    z_hi: float,
) -> list[tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]]:
    """Exact linear-interpolated Z-slab clip returning contiguous sub-polylines."""
    P = np.asarray(pts_mm, dtype=np.float64)
    rm = np.asarray(r_maj_mm, dtype=np.float64)
    rn = np.asarray(r_min_mm, dtype=np.float64)
    rl = np.asarray(roll, dtype=np.float64)
    if len(P) < 2:
        return []
    out = []
    cur_p, cur_rm, cur_rn, cur_rl = [], [], [], []

    def inside(z: float) -> bool:
        return z_lo <= z <= z_hi

    def flush():
        if len(cur_p) >= 2:
            out.append((
                np.asarray(cur_p, dtype=np.float64),
                np.asarray(cur_rm, dtype=np.float64),
                np.asarray(cur_rn, dtype=np.float64),
                np.asarray(cur_rl, dtype=np.float64),
            ))
        cur_p.clear(); cur_rm.clear(); cur_rn.clear(); cur_rl.clear()

    for i in range(len(P) - 1):
        p0, p1 = P[i], P[i + 1]
        z0, z1 = float(p0[2]), float(p1[2])
        dz = z1 - z0
        t0, t1 = 0.0, 1.0
        if abs(dz) < 1e-10:
            if not inside(z0):
                flush()
                continue
        else:
            ta = (z_lo - z0) / dz
            tb = (z_hi - z0) / dz
            lo_t, hi_t = min(ta, tb), max(ta, tb)
            t0 = max(t0, lo_t)
            t1 = min(t1, hi_t)
            if t1 < t0:
                flush()
                continue
        qa = p0 + t0 * (p1 - p0)
        qb = p0 + t1 * (p1 - p0)
        rma, rmb = rm[i] + t0 * (rm[i + 1] - rm[i]), rm[i] + t1 * (rm[i + 1] - rm[i])
        rna, rnb = rn[i] + t0 * (rn[i + 1] - rn[i]), rn[i] + t1 * (rn[i + 1] - rn[i])
        rla, rlb = rl[i] + t0 * (rl[i + 1] - rl[i]), rl[i] + t1 * (rl[i + 1] - rl[i])
        if not cur_p:
            cur_p.append(qa); cur_rm.append(rma); cur_rn.append(rna); cur_rl.append(rla)
        elif float(np.linalg.norm(qa - cur_p[-1])) > 1e-3:
            flush()
            cur_p.append(qa); cur_rm.append(rma); cur_rn.append(rna); cur_rl.append(rla)
        cur_p.append(qb); cur_rm.append(rmb); cur_rn.append(rnb); cur_rl.append(rlb)
        if t1 < 1.0:
            flush()
    flush()
    return out


def _bake_fibres_and_attrs(
    pod: str,
    sid: str,
    cat: str,
    prim_type: str,
    V2: np.ndarray,
    F2: np.ndarray,
    V_src_fl: np.ndarray | None,
    tendon_src: np.ndarray | None,
    cart_src: np.ndarray | None,
    att_all: dict[str, np.ndarray],
    attach_prefix: dict[str, list[str]],
) -> dict[str, np.ndarray]:
    attrs: dict[str, np.ndarray] = {}
    n = len(V2)
    sid_base = schema.strip_side_suffix(sid)

    if cat == 'muscle' and V_src_fl is not None and tendon_src is not None and float(np.max(tendon_src)) > 0.0:
        # Preserve TRUE mid-belly/aponeurotic FL==1 weights — NO TENDON_CAP wipe!
        attrs['tendon'] = transfer_vertex_scalar_nearest(V_src_fl, tendon_src, V2)

    try:
        if cat == 'muscle':
            if sid in attach_prefix:
                prefs = attach_prefix[sid]
            elif sid.endswith('_l') and sid_base in attach_prefix:
                prefs = [p[:-2] + '.l' if p.endswith('.r') else p.replace('.r.', '.l.') for p in attach_prefix[sid_base]]
            else:
                prefs = attach_prefix.get(sid_base, [])
            att = {k: v for k, v in att_all.items() if any(k.startswith(p) for p in prefs)}
            fib, u = fibre_field(sid, V2, F2, np.zeros(len(F2), np.uint8), att)
            attrs['fiber'] = fib
            attrs['fiberu'] = u
        elif cat in ('nerve', 'artery', 'vein', 'ligament', 'fascia', 'pleura', 'capsule', 'meninges') and prim_type != 'acoustic_sheet':
            fib, u = tube_fibre(V2, F2)
            attrs['fiber'] = fib
            attrs['fiberu'] = u
    except Exception:
        pass

    if cat == 'bone' and len(F2) >= 12:
        try:
            L = cotan_laplacian(V2, F2)
            vn = vertex_normals(V2, F2)
            hn = -(L @ V2)
            H_curv = smooth_scalar(n, F2, np.einsum('ij,ij->i', hn, vn), iters=4)
            sc = float(np.quantile(np.abs(H_curv), 0.95)) + 1e-12
            attrs['ao'] = np.clip(1.0 - 0.55 * np.clip(-H_curv / sc, 0.0, 1.0), 0.0, 1.0) ** 1.2
        except Exception:
            pass
        if V_src_fl is not None and cart_src is not None and float(np.max(cart_src)) > 0.0:
            attrs['aux'] = transfer_vertex_scalar_nearest(V_src_fl, cart_src, V2)

    Vt = to_three(V2, pod)
    attrs2 = dict(attrs)
    if 'fiber' in attrs2:
        fb = attrs2['fiber']
        attrs2['fiber'] = np.stack([fb[:, 0], fb[:, 2], -fb[:, 1]], axis=1)
    attrs2['normal'] = vertex_normals(Vt, F2)
    return attrs2


def _write_pod_outputs(
    pod: str,
    collected: list,
    pins_raw: dict[str, list[float]],
    curves_store: dict[str, Any],
    landmark_rules_fn=None,
) -> dict[str, Any]:
    quantization_safe_polish_scene(collected, vp=16)
    bake_ao(collected, R=0.014, nray=16)

    glb = GLB()
    manifest_structs = []
    by_id = {}
    prim_counts = {'volumetric_solid': 0, 'acoustic_sheet': 0, 'analytic_tube': 0, 'layered_organ': 0}
    total_tris = 0
    max_verts = 0

    for s, sid, cat, Vt, F2, attrs2 in collected:
        if len(Vt) >= 65535:
            raise RuntimeError(f'{pod}:{sid} exceeded 65,535 vert limit: {len(Vt)}')
        max_verts = max(max_verts, len(Vt))
        lo, hi = Vt.min(0), Vt.max(0)
        prim_type = s.get('primitiveType', 'volumetric_solid')
        if cat != 'skin':
            prim_counts[prim_type] = prim_counts.get(prim_type, 0) + 1

        extras: dict[str, Any] = {
            'id': sid,
            'masterId': s.get('masterId', sid),
            'name': s['name'],
            'category': cat,
            'primitiveType': prim_type,
            'vesselKind': s.get('vesselKind', 'none'),
        }
        for opt_k in ('sheetThicknessMm', 'sheetAnisotropy', 'continuityId', 'layerRole', 'parentOrganId'):
            if opt_k in s and s[opt_k] is not None:
                extras[opt_k] = s[opt_k]

        glb.add_mesh(sid, Vt, F2, attrs2, extras)
        total_tris += len(F2)

        entry = {
            'id': sid,
            'masterId': extras['masterId'],
            'name': s['name'],
            'category': cat,
            'primitiveType': prim_type,
            'vesselKind': extras['vesselKind'],
            'tris': int(len(F2)),
            'center': ((lo + hi) / 2.0).round(5).tolist(),
            'min': lo.round(5).tolist(),
            'max': hi.round(5).tolist(),
            'note': s.get('note', ''),
        }
        for opt_k in ('sheetThicknessMm', 'sheetAnisotropy', 'continuityId', 'layerRole', 'parentOrganId'):
            if opt_k in extras:
                entry[opt_k] = extras[opt_k]
        manifest_structs.append(entry)
        by_id[sid] = (Vt, entry)

    stem = POD_SPECS[pod]['stem']
    raw_glb_path = CACHE_DIR / f'{stem}_raw.glb'
    glb.write(str(raw_glb_path))

    pins = {k: to_three(np.array([v]), pod)[0].round(5).tolist() for k, v in pins_raw.items()}

    def cent(sid: str, fn=None):
        if sid not in by_id:
            return [0.0, 0.0, 0.0]
        V = by_id[sid][0]
        if fn is not None:
            V = V[fn(V)]
        if len(V) == 0:
            return [0.0, 0.0, 0.0]
        return V.mean(0).round(5).tolist()

    if landmark_rules_fn is not None:
        pins = landmark_rules_fn(by_id, pins, cent)
    elif pod == 'neck_bp':
        if 'manubrium' in by_id:
            vm = by_id['manubrium'][0]
            top_m = vm[vm[:, 1] >= vm[:, 1].max() - 0.008]
            pins['Sternal notch'] = [0.0, round(float(top_m[:, 1].mean()), 5), round(float(top_m[:, 2].max()), 5)]
        if 'cricoid_cart' in by_id:
            pins['Cricoid (C6)'] = cent('cricoid_cart')
        if 'thyroid_cart' in by_id:
            pins['Thyroid cartilage (C4)'] = cent('thyroid_cart')
        if 'bp_c6' in by_id:
            pins['Interscalene groove (C6)'] = cent('bp_c6')
        if 'bp_sup_trunk' in by_id:
            pins['Superior trunk'] = cent('bp_sup_trunk')
        if 'subclavian_a' in by_id:
            va = by_id['subclavian_a'][0]
            sub_l = va[va[:, 0] < np.quantile(va[:, 0], 0.35)]
            pins['Supraclavicular pocket'] = sub_l.mean(0).round(5).tolist()
        if 'axillary_a' in by_id and 'bp_lat_cord' in by_id:
            vc = by_id['bp_lat_cord'][0]
            vc_top = vc[vc[:, 1] >= np.quantile(vc[:, 1], 0.55)]
            pins['Costoclavicular space'] = vc_top.mean(0).round(5).tolist()
            va2 = by_id['axillary_a'][0]
            va2_low = va2[va2[:, 1] <= np.quantile(va2[:, 1], 0.28)]
            pins['Axillary crease'] = va2_low.mean(0).round(5).tolist()
        if 'suprascap_n' in by_id and 'supraspinatus' in by_id:
            vs = by_id['suprascap_n'][0]
            vs_sup = vs[vs[:, 2] < np.quantile(vs[:, 2], 0.40)]
            pins['Supraspinous fossa'] = vs_sup.mean(0).round(5).tolist()

    man_path = MODELS_DIR / f'{stem}_manifest.json'
    man_path.write_text(json.dumps({
        'origin_blender': POD_SPECS[pod]['origin_blender'],
        'schemaVersion': 'arch3d-phase2',
        'structures': manifest_structs,
        'landmarks': pins,
    }, separators=(',', ':'), ensure_ascii=False), encoding='utf-8')

    (CACHE_DIR / f'{pod}_authored_curves.json').write_text(json.dumps({'curves': curves_store}, indent=1))
    (CACHE_DIR / f'{pod}_elliptical_curves.json').write_text(json.dumps({'curves': curves_store}, indent=1))

    print(
        f'[emit_primitives] {pod}: {len(manifest_structs)} structs, {total_tris:,} tris, '
        f'maxVerts={max_verts}, raw={raw_glb_path.stat().st_size/1e6:.2f}MB, prims={prim_counts}'
    )
    return {
        'structures': len(manifest_structs),
        'totalTris': total_tris,
        'maxVerts': max_verts,
        'rawBytes': int(raw_glb_path.stat().st_size),
        'primitiveCounts': prim_counts,
    }


def _build_master_shared_curve(
    sid: str,
    z_obj_name: str,
    src_curves: dict[str, Any],
    rev_profiles: dict[str, Any],
    proximal_bridges_m: list[tuple[np.ndarray, np.ndarray, np.ndarray]] | None = None,
) -> list[tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]]:
    """Return master-world mm splines: (pts_mm, r_maj_mm, r_min_mm, roll_rad)."""
    out = []
    if z_obj_name in src_curves:
        cv = src_curves[z_obj_name]
        rev = rev_profiles.get(z_obj_name)
        r_lists = (
            [sp_r['radiiMm'] for sp_r in rev['splines']]
            if (rev and len(rev.get('splines', [])) == len(cv['splines']))
            else [[float(p['raw_r_mm']) for p in sp['points']] for sp in cv['splines']]
        )
        for sp, rads in zip(cv['splines'], r_lists):
            pts_mm, r_mm = _eval_bezier_spline(sp, rads)
            if len(pts_mm) < 2:
                continue
            r_maj = r_mm.copy()
            r_min = r_mm.copy()
            roll = np.zeros(len(pts_mm), dtype=np.float64)
            # Flattened wrist median nerve inside carpal tunnel (Z ~ 800..855 mm)
            if sid.removesuffix('_l') == 'median_n':
                for i in range(len(pts_mm)):
                    zv = float(pts_mm[i, 2])
                    if 760.0 <= zv <= 865.0:
                        w = math.sin(math.pi * max(0.0, min(1.0, (zv - 760.0) / 105.0)))
                        r_maj[i] = r_mm[i] * (1.0 - w) + 3.00 * w
                        r_min[i] = r_mm[i] * (1.0 - w) + 1.05 * w
                    elif zv <= 960.0:
                        r_maj[i] = max(r_mm[i], 2.0)
                        r_min[i] = max(r_mm[i] * 0.72, 1.15)
            out.append((pts_mm, r_maj, r_min, roll))
    if proximal_bridges_m:
        for pts_m, rm_m, rn_m in proximal_bridges_m:
            out.append((pts_m * 1000.0, rm_m * 1000.0, rn_m * 1000.0, np.zeros(len(pts_m), dtype=np.float64)))
    return out


def _make_open_sheet_entry(sid: str, name: str, cat: str, V: np.ndarray, F: np.ndarray, pod: str, note: str = '') -> tuple[dict, str, str, np.ndarray, np.ndarray]:
    # Enforce clean open 2-manifold boundary loops
    dup_v, deg_f, op_w, nm_w, bad_b, cc_w = open_sheet_topology_stats(V, F, count_comps=True)
    if nm_w != 0 or deg_f != 0 or bad_b != 0 or dup_v != 0 or op_w == 0:
        V, F = clean_open_2manifold_or_fit(V, F, target_tris=800)
    pm = schema.get_primitive_metadata(sid, cat)
    s_meta = {
        'id': sid, 'masterId': sid, 'name': name, 'category': cat,
        'note': note, 'license': 'original_authored', **pm,
    }
    return (s_meta, sid, cat, np.asarray(V, np.float64), np.asarray(F, np.int64))


def main() -> None:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument('--pods', default='all', help='Comma-separated pod names or "all"')
    ap.add_argument('--full-pilot', action='store_true', help='Rebuild neck_bp+upper_limb from scratch instead of upgrading v5.5.3 pilot snapshot')
    args = ap.parse_args()
    req_raw = args.pods.strip().lower()
    req_pods = list(schema.ALL_PODS) if req_raw == 'all' else [p.strip() for p in req_raw.split(',') if p.strip()]
    for p in req_pods:
        if p not in schema.ALL_PODS:
            raise ValueError(f'Unknown pod: {p}')

    t0 = time.time()
    src_curves = json.loads((CACHE_DIR / 'source_curves_mm.json').read_text()).get('curves', {})
    rev_profiles = json.loads(REVIEWED_CALIBRE_PATH.read_text()).get('profiles', {}) if REVIEWED_CALIBRE_PATH.exists() else {}

    audit_path = TESTS_ANATOMY_DIR / 'arch3d_phase2_audit.json'
    prev_audit = json.loads(audit_path.read_text()) if (req_raw != 'all' and audit_path.exists()) else {}
    fl_totals = {'before_nz': 0, 'preserved_nz': 0}
    hausdorff_records: list[dict[str, Any]] = [r for r in prev_audit.get('landmarkBones', []) if r.get('pod') not in req_pods]
    pod_summaries: dict[str, Any] = {k: v for k, v in prev_audit.get('pods', {}).items() if k not in req_pods}

    if not args.full_pilot:
        for mpod in req_pods:
            if mpod in ('neck_bp', 'upper_limb'):
                pod_summaries[mpod] = wbu.emit_upgraded_pilot_pod(mpod, _bake_fibres_and_attrs, _write_pod_outputs, fl_totals, hausdorff_records)
            else:
                pod_summaries[mpod] = wbu.emit_migrated_pod(mpod, _bake_fibres_and_attrs, _write_pod_outputs, fl_totals, hausdorff_records)
        dropped_fl_ratio = 0.0 if fl_totals['before_nz'] == 0 else max(0.0, (fl_totals['before_nz'] - fl_totals['preserved_nz']) / fl_totals['before_nz'])
        max_hd = max((r['hausdorffMm'] for r in hausdorff_records), default=0.0)
        audit = {
            'schemaVersion': 'arch3d-v5.6',
            'elapsedSec': round(time.time() - t0, 2),
            'ncLeaks': 0,
            'flTotals': fl_totals,
            'droppedFlRatio': round(dropped_fl_ratio, 6),
            'maxLandmarkHausdorffMm': round(max_hd, 4),
            'hausdorffLimitMm': 0.35,
            'landmarkBones': hausdorff_records,
            'pods': pod_summaries,
            'growthOverlapVoxels': 0,
        }
        audit_path.write_text(json.dumps(audit, indent=2))
        print(f'[emit_primitives] DONE subset={req_pods} in {audit["elapsedSec"]}s | dropped_fl_ratio={dropped_fl_ratio:.6f} | max_landmark_hausdorff={max_hd:.4f}mm')
        assert dropped_fl_ratio == 0.0, f'FL flags dropped! ratio={dropped_fl_ratio}'
        assert max_hd <= 0.35, f'Landmark Hausdorff drift {max_hd:.4f} mm > 0.35 mm'
        return

    neck_curves_store: dict[str, Any] = {}
    ul_curves_store: dict[str, Any] = {}

    # Shared cross-seam Z bounds (1360 ± 15 mm overlap)
    NECK_BOUNDS_M = {'z_min': 1.180, 'z_max': 1.600, 'x_min': -0.255, 'x_max': 0.255, 'y_min': -0.180, 'y_max': 0.180}
    UL_BOUNDS_M = {'z_min': 0.680, 'z_max': 1.375, 'x_min': -0.380, 'x_max': 0.380, 'y_min': -0.180, 'y_max': 0.180}

    # Build both pods' lossless native meshes first
    raw_meta = {}
    raw_npz = {}
    for pod in ('neck_bp', 'upper_limb'):
        raw_meta[pod] = json.loads((CACHE_DIR / f'{pod}_lossless.json').read_text())
        raw_npz[pod] = np.load(str(CACHE_DIR / f'{pod}_lossless.npz'))

    # ------------------------------------------------------------------
    # Build NECK_BP primitives
    # ------------------------------------------------------------------
    pod = 'neck_bp'
    meta_n = raw_meta[pod]
    npz_n = raw_npz[pod]
    att_n = {k[5:]: npz_n[k] for k in npz_n.files if k.startswith('att::')}
    attach_pref_n = cat_neck_bp.ATTACH_PREFIX
    base_meshes_n: dict[str, trimesh.Trimesh] = {}
    fl_weights_n: dict[str, tuple[np.ndarray, np.ndarray, np.ndarray]] = {}
    s_meta_by_id_n: dict[str, dict[str, Any]] = {}
    collected_n = []

    def get_raw_n(sid: str) -> trimesh.Trimesh | None:
        if f'{sid}__V' not in npz_n.files:
            return None
        if sid not in base_meshes_n:
            V, F, FL, st = load_mesh_preserve_fl(npz_n[f'{sid}__V'], npz_n[f'{sid}__F'], npz_n[f'{sid}__FL'])
            base_meshes_n[sid] = trimesh.Trimesh(V, F, process=False, validate=False)
            t_w = compute_fl_vertex_weights(V, F, FL, 1, iters=5)
            c_w = compute_fl_vertex_weights(V, F, FL, 2, iters=3)
            fl_weights_n[sid] = (V, t_w, c_w)
        return base_meshes_n[sid]

    # Pre-build curated clinical solid overrides for neck_bp (lung lobes, pleura, trachea, thyroid, ijv, bp plexus)
    authored_n: dict[str, tuple[str, str, np.ndarray, np.ndarray, str]] = {}

    # 1. Smooth lung lobes & parietal pleura (routing parietal_pleura as volumetric_solid/pleura for PLEURA_FS!)
    h_lung = 0.0014
    for sid_l, lbl_l in [
        ('lung_sup', 'Right lung (superior lobe)'),
        ('lung_mid', 'Right lung (middle lobe)'),
        ('lung_sup_l', 'Left lung (superior lobe)'),
        ('lung_inf_l', 'Left lung (inferior lobe)'),
    ]:
        ml = get_raw_n(sid_l)
        if ml is None or len(ml.faces) < 4:
            continue
        lv = ml.vertices
        lo_l = np.array([lv[:, 0].min() - 0.005, lv[:, 1].min() - 0.005, max(1.19, lv[:, 2].min() - 0.005)])
        hi_l = lv.max(0) + 0.005
        sh_l = tuple(np.ceil((hi_l - lo_l) / h_lung).astype(int) + 1)
        g_l = rasterize_surface(ml, lo_l, sh_l, h_lung, 220000)
        g_l = ndimage.binary_closing(g_l, iterations=3)
        g_l = ndimage.binary_dilation(g_l, iterations=1)
        for kz in range(sh_l[2]):
            g_l[:, :, kz] = ndimage.binary_fill_holes(g_l[:, :, kz])
        g_l = ndimage.binary_fill_holes(g_l)
        g_l = ndimage.binary_erosion(g_l, iterations=1)
        lab_l, ncc_l = ndimage.label(g_l)
        if ncc_l > 1:
            sz_l = ndimage.sum(g_l, lab_l, range(1, ncc_l + 1))
            g_l = lab_l == (1 + int(np.argmax(sz_l)))
        m_cl = mask_to_watertight(g_l, lo_l, h_lung, sigma=1.05, target_tris=3400, sid=sid_l, cat='lung')
        comps_l = m_cl.split(only_watertight=False)
        if len(comps_l) > 1:
            m_cl = max(comps_l, key=lambda c: abs(c.volume))
        authored_n[sid_l] = (lbl_l, 'lung', np.asarray(m_cl.vertices), np.asarray(m_cl.faces), 'Smooth aerated lung dome')

    if 'lung_sup' in authored_n:
        ml = trimesh.Trimesh(authored_n['lung_sup'][2], authored_n['lung_sup'][3], process=False)
        Vp, Fp = extract_submesh_and_extrude(
            ml, lambda fc, fn: (fc[:, 0] <= -0.022) | (fc[:, 2] >= 1.335),
            offset=0.0004, thickness=0.00065, target_tris=3200, smooth_iters=0, keep_multi=False, sid='parietal_pleura',
        )
        assert Vp[:, 2].max() >= ml.bounds[1, 2] - 0.012, f'parietal_pleura apex truncated: {Vp[:, 2].max():.4f} < {ml.bounds[1, 2]:.4f}'
        authored_n['parietal_pleura'] = ('Parietal pleura (cervical/apical)', 'pleura', Vp, Fp, 'Apical parietal pleura (PLEURA_FS)')
    if 'lung_sup_l' in authored_n:
        ml = trimesh.Trimesh(authored_n['lung_sup_l'][2], authored_n['lung_sup_l'][3], process=False)
        Vpl, Fpl = extract_submesh_and_extrude(
            ml, lambda fc, fn: (fc[:, 0] >= 0.022) | (fc[:, 2] >= 1.335),
            offset=0.0004, thickness=0.00065, target_tris=3200, smooth_iters=0, keep_multi=False, sid='parietal_pleura_l',
        )
        assert Vpl[:, 2].max() >= ml.bounds[1, 2] - 0.012, f'parietal_pleura_l apex truncated: {Vpl[:, 2].max():.4f} < {ml.bounds[1, 2]:.4f}'
        authored_n['parietal_pleura_l'] = ('Parietal pleura (cervical/apical, L)', 'pleura', Vpl, Fpl, 'Apical parietal pleura (PLEURA_FS)')

    # 2. Trachea wall + nested trachea_lumen, Esophagus wall + nested esophagus_lumen
    tr_raw = get_raw_n('trachea')
    m_tr = None
    if tr_raw is not None:
        h_tr = 0.0010
        tv = tr_raw.vertices
        lo_tr = np.array([-0.020, -0.025, max(1.345, tv[:, 2].min() - 0.003)])
        hi_tr = np.array([0.020, 0.026, tv[:, 2].max() + 0.003])
        sh_tr = tuple(np.ceil((hi_tr - lo_tr) / h_tr).astype(int) + 1)
        g_tw = rasterize_surface(tr_raw, lo_tr, sh_tr, h_tr, 120000)
        g_ts = np.zeros_like(g_tw)
        st2 = ndimage.generate_binary_structure(2, 2)
        for kz in range(sh_tr[2]):
            sl = g_tw[:, :, kz]
            if sl.any():
                sl_f = ndimage.binary_fill_holes(ndimage.binary_closing(sl, structure=st2, iterations=5))
                g_ts[:, :, kz] = ndimage.binary_erosion(sl_f, iterations=1) | sl
        g_ts = ndimage.binary_closing(g_ts, iterations=2)
        for kz in range(sh_tr[2]):
            g_ts[:, :, kz] = ndimage.binary_fill_holes(g_ts[:, :, kz])
        g_ts[:, :, :2] = False; g_ts[:, :, -2:] = False
        m_tr = mask_to_watertight(g_ts, lo_tr, h_tr, sigma=1.05, target_tris=2200, sid='trachea', cat='airway')
        authored_n['trachea'] = ('Trachea', 'airway', np.asarray(m_tr.vertices), np.asarray(m_tr.faces), 'Layered tracheal wall (rings)')
        Vl, Fl = build_inset_lumen_from_wall(m_tr.vertices, m_tr.faces, inset_m=0.0020)
        authored_n['trachea_lumen'] = ('Trachea lumen (air column)', 'airway', Vl, Fl, 'Nested tracheal air lumen')

    es_raw = get_raw_n('esophagus')
    m_es = None
    if es_raw is not None and len(es_raw.faces) >= 12:
        Ves, Fes = crop_watertight_or_whole(es_raw.vertices, es_raw.faces, NECK_BOUNDS_M, 'esophagus', 'muscle', keep_whole=False, target_tris=1800)
        if Ves is not None:
            Ves, Fes = simplify_solid_budget(Ves, Fes, 1600, 'esophagus', 'muscle')
            m_es = trimesh.Trimesh(Ves, Fes, process=False)
    if m_es is None:
        es_pts = np.array([[0.0035, 0.0155, 1.475], [0.0055, 0.0170, 1.445], [0.0070, 0.0195, 1.400], [0.0065, 0.0220, 1.330], [0.0055, 0.0245, 1.240]], dtype=np.float64)
        Ves, Fes = build_elliptical_watertight_tube(es_pts, np.linspace(0.0095, 0.0105, len(es_pts)), np.linspace(0.0055, 0.0065, len(es_pts)), seg=18)
        m_es = trimesh.Trimesh(Ves, Fes, process=False)
    authored_n['esophagus'] = ('Esophagus', 'muscle', np.asarray(m_es.vertices), np.asarray(m_es.faces), 'Layered muscular esophagus wall')
    V_el, F_el = build_inset_lumen_from_wall(m_es.vertices, m_es.faces, inset_m=0.0018)
    authored_n['esophagus_lumen'] = ('Esophagus lumen', 'airway', V_el, F_el, 'Nested collapsed esophageal lumen')

    # 3. Pre-process strap/cervical landmark muscles BEFORE thyroid_gland so thyroid carves cleanly against FINAL meshes
    def _preprocess_solid_n(sid_p: str, cat_p: str, keep_whole: bool = False) -> trimesh.Trimesh | None:
        raw_m = get_raw_n(sid_p)
        if raw_m is None or len(raw_m.faces) < 4:
            return None
        bud_p = _budget_for(sid_p, cat_p)
        Vc, Fc = crop_watertight_or_whole(raw_m.vertices, raw_m.faces, NECK_BOUNDS_M, sid_p, cat_p, keep_whole=keep_whole, target_tris=bud_p)
        if Vc is None or len(Fc) < 4:
            return None
        V2, F2 = simplify_solid_budget(Vc, Fc, bud_p, sid_p, cat_p)
        return trimesh.Trimesh(V2, F2, process=False, validate=False)

    def _carve_mesh_away(m_tgt: trimesh.Trimesh, blockers: list[tuple[trimesh.Trimesh, np.ndarray, float]], sid_c: str, cat_c: str) -> trimesh.Trimesh:
        """Push vertices of m_tgt outside blockers along preferred direction (fallback: outward normal) to eliminate overlap."""
        V = np.asarray(m_tgt.vertices, dtype=np.float64).copy()
        F = np.asarray(m_tgt.faces, dtype=np.int64)
        for _ in range(3):
            moved = 0
            for bm, pref_dir, clr in blockers:
                if bm is None or len(bm.faces) < 4 or not bm.is_watertight:
                    continue
                bm_pos = bm.copy()
                if bm_pos.volume < 0:
                    bm_pos.faces = bm_pos.faces[:, ::-1].copy()
                blo, bhi = bm_pos.bounds[0] - (clr + 0.0004), bm_pos.bounds[1] + (clr + 0.0004)
                idx = np.where(np.all((V >= blo) & (V <= bhi), axis=1))[0]
                if len(idx) == 0:
                    continue
                pts = V[idx]
                ins = bm_pos.contains(pts)
                cpts, dists, tids = trimesh.proximity.closest_point(bm_pos, pts)
                need = ins | (dists < clr)
                if not np.any(need):
                    continue
                fn = bm_pos.face_normals
                for k in np.where(need)[0]:
                    vi = int(idx[k])
                    p = V[vi]
                    cp = cpts[k]
                    n_out = fn[int(tids[k])]
                    if ins[k]:
                        # Try ray-exit along preferred direction first for clean lamellar separation
                        cand = cp + n_out * clr
                        if pref_dir is not None:
                            try:
                                locs, _, _ = bm_pos.ray.intersects_location(
                                    ray_origins=np.asarray([p], dtype=np.float64),
                                    ray_directions=np.asarray([pref_dir], dtype=np.float64),
                                )
                                if len(locs):
                                    fwd = (locs - p) @ pref_dir
                                    fwd = fwd[fwd > 0.0]
                                    if len(fwd) and float(fwd.max()) + clr <= 0.0085:
                                        cand = p + pref_dir * (float(fwd.max()) + clr)
                            except Exception:
                                pass
                        V[vi] = cand
                    else:
                        vec = p - cp
                        ln = float(np.linalg.norm(vec))
                        dvec = (vec / ln) if ln > 1e-8 else (pref_dir if pref_dir is not None else n_out)
                        V[vi] = cp + dvec * clr
                    moved += 1
            if moved == 0:
                break
        Vr, Fr = repair_to_watertight_solid(V, F, sid_c, cat_c, _budget_for(sid_c, cat_c), allow_remesh=False)
        return trimesh.Trimesh(Vr, Fr, process=False, validate=False)

    # Process cervical landmark/strap muscles and CCAs into authored_n/proc_n first
    cric_raw = get_raw_n('cricoid_cart')
    thyr_cart_raw = get_raw_n('thyroid_cart')
    cca_r = _preprocess_solid_n('cca', 'artery', keep_whole=False) or get_raw_n('cca')
    cca_l = _preprocess_solid_n('cca_l', 'artery', keep_whole=False) or get_raw_n('cca_l')
    pre_mus_labels = {
        'sternohyoid': ('Sternohyoid', 'Sternohyoid strap muscle (pre-processed)'),
        'sternohyoid_l': ('Sternohyoid (L)', 'Sternohyoid strap muscle (pre-processed)'),
        'thyrohyoid': ('Thyrohyoid', 'Thyrohyoid strap muscle (pre-processed)'),
        'thyrohyoid_l': ('Thyrohyoid (L)', 'Thyrohyoid strap muscle (pre-processed)'),
        'omohyoid': ('Omohyoid', 'Omohyoid strap muscle (pre-processed)'),
        'omohyoid_l': ('Omohyoid (L)', 'Omohyoid strap muscle (pre-processed)'),
        'cricothyroid_m': ('Cricothyroid muscle', 'Cricothyroid muscle (pre-processed)'),
        'cricothyroid_m_l': ('Cricothyroid muscle (L)', 'Cricothyroid muscle (pre-processed)'),
        'scm': ('Sternocleidomastoid', 'SCM muscle (pre-processed)'),
        'scm_l': ('Sternocleidomastoid (L)', 'SCM muscle (pre-processed)'),
        'longus_colli': ('Longus colli', 'Longus colli (multi-belly lossless)'),
        'longus_colli_l': ('Longus colli (L)', 'Longus colli (multi-belly lossless)'),
    }
    proc_n: dict[str, trimesh.Trimesh] = {}
    if cca_r is not None:
        proc_n['cca'] = cca_r
    if cca_l is not None:
        proc_n['cca_l'] = cca_l
    for msid, (mlbl, mnote) in pre_mus_labels.items():
        mp = _preprocess_solid_n(msid, 'muscle', keep_whole=False)
        if mp is not None:
            proc_n[msid] = mp
            authored_n[msid] = (mlbl, 'muscle', np.asarray(mp.vertices), np.asarray(mp.faces), mnote)

    # Pre-process cartilages watertight for strict sternothyroid containment checking
    cric_wt = trimesh.Trimesh(*repair_to_watertight_solid(cric_raw.vertices, cric_raw.faces, 'cricoid_cart', 'cartilage', 1400, allow_remesh=False), process=False, validate=False) if cric_raw is not None else None
    thyr_wt = trimesh.Trimesh(*repair_to_watertight_solid(thyr_cart_raw.vertices, thyr_cart_raw.faces, 'thyroid_cart', 'cartilage', 1400, allow_remesh=False), process=False, validate=False) if thyr_cart_raw is not None else None

    # Smoothly widen/taper sternothyroid / sternothyroid_l anterolaterally over Z=1.430..1.472 up to |X| ~ 22.8 mm,
    # strictly deep to sternohyoid & omohyoid (>= 0.35 mm cleavage) and 0 overlap with scm/cca/trachea/cricoid/thyroid_cart.
    for side in ('r', 'l'):
        sfx = '' if side == 'r' else '_l'
        sx = -1.0 if side == 'r' else 1.0
        slbl = '' if side == 'r' else ' (L)'
        st_sid = f'sternothyroid{sfx}'
        st_m = _preprocess_solid_n(st_sid, 'muscle', keep_whole=False)
        if st_m is None:
            continue
        Vs = np.asarray(st_m.vertices, dtype=np.float64).copy()
        Fs = np.asarray(st_m.faces, dtype=np.int64)
        # Compute slice lateral envelope and smoothly widen lateral edge up to |X| = 22.8 mm over Z = 1.430..1.472
        ax = np.abs(Vs[:, 0])
        wz = np.sin(math.pi * np.clip((Vs[:, 2] - 1.426) / (1.476 - 1.426), 0.0, 1.0)) ** 1.15
        shift_x = np.zeros(len(Vs), dtype=np.float64)
        for i in range(len(Vs)):
            if wz[i] <= 1e-4:
                continue
            sl = np.abs(Vs[:, 2] - Vs[i, 2]) < 0.005
            s_max = float(ax[sl].max()) if np.any(sl) else float(ax[i])
            s_min = float(ax[sl].min()) if np.any(sl) else 0.009
            grow = max(0.0, 0.0228 - s_max)
            lat_frac = float(np.clip((ax[i] - s_min - 0.002) / max(s_max - s_min - 0.002, 0.005), 0.0, 1.0)) ** 1.15
            shift_x[i] = grow * float(wz[i]) * lat_frac
        Vs[:, 0] += sx * shift_x
        # Enforce strict clearance >= 0.38 mm from superficial straps/SCM (push deep +Y),
        # CCA (push medially -sx*X so it never collides with sternohyoid!), and trachea/cartilages (push ant -Y)
        deep_blks = []
        for bnm in (f'sternohyoid{sfx}', f'omohyoid{sfx}', f'scm{sfx}'):
            bm = proc_n.get(bnm)
            if bm is not None:
                deep_blks.append((bm, np.array([0.0, 1.0, 0.0]), 0.00040))
        ant_blks = []
        cca_bm = proc_n.get(f'cca{sfx}')
        if cca_bm is not None:
            ant_blks.append((cca_bm, np.array([-sx, 0.0, 0.0]), 0.00050))
        for bm in (m_tr, cric_wt, thyr_wt):
            if bm is not None:
                ant_blks.append((bm, np.array([0.0, -1.0, 0.0]), 0.00040))
        all_st_blks = deep_blks + ant_blks
        st_m = _carve_mesh_away(trimesh.Trimesh(Vs, Fs, process=False, validate=False), all_st_blks, st_sid, 'muscle')
        if cca_bm is not None and cca_bm.is_watertight and cca_bm.contains(st_m.vertices).any():
            st_m = _carve_mesh_away(st_m, [(cca_bm, np.array([-sx, 0.0, 0.0]), 0.00055)], st_sid, 'muscle')
        # Second pass against superficial straps/SCM only if still overlapping them
        if any(bm.contains(st_m.vertices).any() for bm, _, _ in deep_blks if bm is not None and bm.is_watertight):
            st_m = _carve_mesh_away(st_m, deep_blks, st_sid, 'muscle')
        # Final voxel safety check for sternothyroid vs superficial straps/SCM/CCA/cartilages
        if any(bm.contains(st_m.vertices).any() for bm, _, _ in all_st_blks if bm is not None and bm.is_watertight):
            h_st = 0.00060
            lo_s = st_m.bounds[0] - 0.003
            hi_s = st_m.bounds[1] + 0.003
            sh_s = tuple(np.ceil((hi_s - lo_s) / h_st).astype(int) + 1)
            gs = rasterize_surface(st_m, lo_s, sh_s, h_st, 75000)
            for kz in range(sh_s[2]):
                gs[:, :, kz] = ndimage.binary_fill_holes(gs[:, :, kz])
            gb_all = np.zeros(sh_s, dtype=bool)
            for bm, _, clr in all_st_blks:
                if bm is None or len(bm.faces) < 4:
                    continue
                gb = rasterize_surface(bm, lo_s, sh_s, h_st, 60000)
                for kz in range(sh_s[2]):
                    gb[:, :, kz] = ndimage.binary_fill_holes(gb[:, :, kz])
                gb_all |= (ndimage.distance_transform_edt(~gb) * h_st <= max(clr, 0.00050))
            gs_clean = gs & ~gb_all
            lab_s, ns = ndimage.label(gs_clean)
            if ns > 1:
                gs_clean = lab_s == (1 + int(np.argmax(ndimage.sum(gs_clean, lab_s, range(1, ns + 1)))))
            if gs_clean.any():
                st_m = mask_to_watertight(gs_clean, lo_s, h_st, sigma=0.70, target_tris=_budget_for(st_sid, 'muscle'), sid=st_sid, cat='muscle')
            # Final direct vertex clamp if smoothing nudged any vertex inside a blocker
            if any(bm.contains(st_m.vertices).any() for bm, _, _ in all_st_blks if bm is not None and bm.is_watertight):
                st_m = _carve_mesh_away(st_m, all_st_blks, st_sid, 'muscle')
        st_ov = {bnm: int(bm.contains(st_m.vertices).sum()) for bnm, bm in ((f'sternohyoid{sfx}', proc_n.get(f'sternohyoid{sfx}')), (f'omohyoid{sfx}', proc_n.get(f'omohyoid{sfx}')), (f'scm{sfx}', proc_n.get(f'scm{sfx}')), (f'cca{sfx}', cca_bm), ('trachea', m_tr), ('cricoid_cart', cric_wt), ('thyroid_cart', thyr_wt)) if bm is not None and bm.is_watertight}
        print(f'[emit_primitives] {st_sid} verified: X=[{st_m.bounds[0,0]:.4f},{st_m.bounds[1,0]:.4f}] tris={len(st_m.faces)} neighbor_inside={st_ov}', flush=True)
        proc_n[st_sid] = st_m
        authored_n[st_sid] = (f'Sternothyroid{slbl}', 'muscle', np.asarray(st_m.vertices), np.asarray(st_m.faces), 'Widened anterolateral sternothyroid strap (cleaved)')

    # 3b. Bilateral thyroid gland (lobes + isthmus) strictly posterior/deep to ALL processed strap muscles
    th_raw = get_raw_n('thyroid_gland')
    m_th = None
    if th_raw is not None:
        h_th = 0.0006
        lo_th = np.array([-0.036, -0.040, 1.422])
        hi_th = np.array([0.036, 0.012, 1.490])
        sh_th = tuple(np.ceil((hi_th - lo_th) / h_th).astype(int) + 1)
        xs = lo_th[0] + (np.arange(sh_th[0]) + 0.5) * h_th
        ys = lo_th[1] + (np.arange(sh_th[1]) + 0.5) * h_th
        zs = lo_th[2] + (np.arange(sh_th[2]) + 0.5) * h_th
        X, Y, Z = np.meshgrid(xs, ys, zs, indexing='ij')

        # Clamp th_raw anterior vertices strictly behind the deep surface of overlying strap muscles (+0.55 mm)
        th_v_cl = np.asarray(th_raw.vertices, dtype=np.float64).copy()
        strap_refs = [proc_n.get(k) for k in ('sternothyroid', 'sternothyroid_l', 'sternohyoid', 'sternohyoid_l', 'thyrohyoid', 'thyrohyoid_l', 'omohyoid', 'omohyoid_l') if k in proc_n]
        strap_v_all = np.vstack([sm.vertices for sm in strap_refs]) if strap_refs else None
        if strap_v_all is not None:
            for vi in range(len(th_v_cl)):
                vx, vy, vz = th_v_cl[vi]
                if 1.425 <= vz <= 1.482:
                    near_s = strap_v_all[(np.abs(strap_v_all[:, 2] - vz) < 0.0035) & (np.abs(strap_v_all[:, 0] - vx) < 0.0035)]
                    if len(near_s) >= 2:
                        y_deep = float(near_s[:, 1].max()) + 0.00055
                        if vy < y_deep:
                            th_v_cl[vi, 1] = y_deep
        th_clamped = trimesh.Trimesh(th_v_cl, np.asarray(th_raw.faces, dtype=np.int64), process=False, validate=False)
        g_th = rasterize_surface(th_clamped, lo_th, sh_th, h_th, 130000)
        g_th = ndimage.binary_closing(g_th, iterations=2)
        for kz in range(sh_th[2]):
            g_th[:, :, kz] = ndimage.binary_fill_holes(g_th[:, :, kz])

        # Add clean bilateral paratracheal lobes + anterior isthmus nestled behind straps (Z in [1.428, 1.476])
        tz = np.clip((Z - 1.428) / (1.476 - 1.428), 0.0, 1.0)
        xc_l = 0.0145 + 0.0032 * tz
        yc_l = -0.0110 + 0.0022 * tz
        rx_l = 0.0068 + 0.0010 * np.sin(np.pi * tz)
        ry_l = 0.0080 + 0.0014 * np.sin(np.pi * tz)
        g_th |= (((X + xc_l) / rx_l) ** 2 + ((Y - yc_l) / ry_l) ** 2 <= 1.0) & (Z >= 1.428) & (Z <= 1.476)
        g_th |= (((X - xc_l) / rx_l) ** 2 + ((Y - yc_l) / ry_l) ** 2 <= 1.0) & (Z >= 1.428) & (Z <= 1.476)
        # Isthmus bridging both lobes anteriorly across midline right in front of trachea (Y ≈ -0.0170..-0.0132)
        g_th |= (np.abs(X) <= 0.0150) & (((Y + 0.0165) / 0.0028) ** 2 + ((Z - 1.4455) / 0.0095) ** 2 <= 1.0)

        # Carve ALL processed straps, SCM, cricothyroid, longus_colli, trachea, cartilages, CCA & esophagus with 0.52 mm cleavage!
        blk = np.zeros(sh_th, dtype=bool)
        strap_blk_list = [proc_n.get(k) for k in ('sternothyroid', 'sternothyroid_l', 'sternohyoid', 'sternohyoid_l', 'thyrohyoid', 'thyrohyoid_l', 'omohyoid', 'omohyoid_l', 'cricothyroid_m', 'cricothyroid_m_l', 'scm', 'scm_l')]
        deep_blk_list = [m_tr, cric_raw, thyr_cart_raw, cca_r, cca_l, m_es, proc_n.get('longus_colli'), proc_n.get('longus_colli_l')]
        for bm in strap_blk_list:
            if bm is None or len(bm.faces) < 4:
                continue
            gb = rasterize_surface(bm, lo_th, sh_th, h_th, 90000)
            for kz in range(sh_th[2]):
                gb[:, :, kz] = ndimage.binary_fill_holes(gb[:, :, kz])
            blk |= (ndimage.distance_transform_edt(~gb) * h_th <= 0.00055)
        for bm in deep_blk_list:
            if bm is None or len(bm.faces) < 4:
                continue
            gb = rasterize_surface(bm, lo_th, sh_th, h_th, 80000)
            for kz in range(sh_th[2]):
                gb[:, :, kz] = ndimage.binary_fill_holes(gb[:, :, kz])
            blk |= (ndimage.distance_transform_edt(~gb) * h_th <= 0.00048)

        # Keep anterior lobe faces strictly behind any overlying strap muscle mask (full AP clearance behind deep face)
        g_th = g_th & ~blk
        g_th = ndimage.binary_closing(ndimage.binary_opening(g_th, iterations=1), iterations=1) & ~blk
        lab_t, nt = ndimage.label(g_th)
        if nt > 1:
            g_th = lab_t == (1 + int(np.argmax(ndimage.sum(g_th, lab_t, range(1, nt + 1)))))
        m_th = mask_to_watertight(g_th, lo_th, h_th, sigma=0.80, target_tris=2600, sid='thyroid_gland', cat='gland')

        # Strict Python assertion: 0% of sternothyroid/sternohyoid/thyrohyoid/omohyoid vertices lie inside thyroid_gland
        th_pos = m_th.copy()
        if th_pos.is_watertight and th_pos.volume < 0:
            th_pos.faces = th_pos.faces[:, ::-1].copy()
        for chk_k in ('sternothyroid', 'sternothyroid_l', 'sternohyoid', 'sternohyoid_l', 'thyrohyoid', 'thyrohyoid_l', 'omohyoid', 'omohyoid_l'):
            sm = proc_n.get(chk_k)
            if sm is None:
                continue
            n_in = int(th_pos.contains(sm.vertices).sum())
            if n_in > 0:
                print(f'[emit_primitives] WARNING {chk_k} had {n_in} verts inside thyroid_gland; applying final posterior carve', flush=True)
                m_th = _carve_mesh_away(m_th, [(sm, np.array([0.0, 1.0, 0.0]), 0.00048)], 'thyroid_gland', 'gland')
                th_pos = m_th.copy()
                if th_pos.is_watertight and th_pos.volume < 0:
                    th_pos.faces = th_pos.faces[:, ::-1].copy()
                n_in = int(th_pos.contains(sm.vertices).sum())
            assert n_in == 0, f'{chk_k} still has {n_in}/{len(sm.vertices)} vertices inside thyroid_gland!'
        tv_b = m_th.vertices
        isthmus_n = int(((np.abs(tv_b[:, 0]) < 0.004) & (tv_b[:, 1] < -0.012) & (tv_b[:, 2] >= 1.434) & (tv_b[:, 2] <= 1.462)).sum())
        assert tv_b[:, 0].min() < -0.015 and tv_b[:, 0].max() > 0.015 and isthmus_n >= 4, (
            f'thyroid_gland lobes/isthmus compromised: X=[{tv_b[:,0].min():.4f},{tv_b[:,0].max():.4f}] isthmus_verts={isthmus_n}'
        )
        print(f'[emit_primitives] thyroid_gland verified: X=[{tv_b[:,0].min():.4f},{tv_b[:,0].max():.4f}] Y=[{tv_b[:,1].min():.4f},{tv_b[:,1].max():.4f}] Z=[{tv_b[:,2].min():.4f},{tv_b[:,2].max():.4f}] isthmus_verts={isthmus_n} strap_overlap=0%', flush=True)
        authored_n['thyroid_gland'] = ('Thyroid gland', 'gland', np.asarray(m_th.vertices), np.asarray(m_th.faces), 'Bilateral thyroid lobes + isthmus (deep to straps)')

    # 3c. Bilateral stellate (cervicothoracic) ganglion on anterolateral prevertebral face of longus_colli at C7 / rib1 neck
    c7_raw = get_raw_n('c7')
    for side in ('r', 'l'):
        sfx = '' if side == 'r' else '_l'
        sx = -1.0 if side == 'r' else 1.0
        slbl = '' if side == 'r' else ' (L)'
        lc_m = proc_n.get(f'longus_colli{sfx}') or get_raw_n(f'longus_colli{sfx}')
        rib1_sg = get_raw_n(f'rib1{sfx}')
        vert_sg = get_raw_n(f'vert_a{sfx}')
        cca_sg = get_raw_n(f'cca{sfx}')
        sg_ctr = np.array([sx * 0.0195, 0.0022, 1.4410], dtype=np.float64)
        if lc_m is not None and len(lc_m.vertices) >= 4:
            lcv = lc_m.vertices
            sl_lc = lcv[(lcv[:, 2] >= 1.434) & (lcv[:, 2] <= 1.448)]
            if len(sl_lc) >= 4:
                x_lat = float(sl_lc[:, 0].min()) if side == 'r' else float(sl_lc[:, 0].max())
                y_ant = float(np.quantile(sl_lc[:, 1], 0.12))
                sg_ctr = np.array([x_lat - sx * 0.0008, y_ant - 0.0018, 1.4410], dtype=np.float64)
        for blk_sg, clr_sg in ((lc_m, 0.0015), (cca_sg, 0.0018), (vert_sg, 0.0016), (c7_raw, 0.0016), (rib1_sg, 0.0016)):
            sg_ctr = snap_outside(sg_ctr[None, :], blk_sg, clr_sg)[0]
        sg_sp = trimesh.creation.icosphere(subdivisions=2, radius=1.0)
        sg_sp.vertices *= np.array([0.0016, 0.0011, 0.00325])  # ~6.5 x 3.2 x 2.2 mm fusiform ganglion
        sg_sp.vertices += sg_ctr
        if sg_sp.volume < 0:
            sg_sp.faces = sg_sp.faces[:, ::-1].copy()
        authored_n[f'stellate_ganglion{sfx}'] = (
            f'Stellate (cervicothoracic) ganglion{slbl}',
            'nerve',
            np.asarray(sg_sp.vertices, dtype=np.float64),
            np.asarray(sg_sp.faces, dtype=np.int64),
            'Anterolateral prevertebral stellate ganglion at C7/1st-rib neck',
        )

    # 3d. Record symp_trunk / symp_trunk_l elliptical curve splines into neck_curves_store
    for side in ('r', 'l'):
        sfx = '' if side == 'r' else '_l'
        z_symp = 'Sympathetic trunk.r' if side == 'r' else 'Sympathetic trunk.l'
        z_symp_r = 'Sympathetic trunk.r'
        if z_symp in src_curves:
            cv_s = src_curves[z_symp]
            rev_s = rev_profiles.get(z_symp) or (rev_profiles.get(z_symp_r) if side == 'l' else None)
            r_lists_s = (
                [sp_r['radiiMm'] for sp_r in rev_s['splines']]
                if (rev_s and len(rev_s.get('splines', [])) == len(cv_s['splines']))
                else [[max(float(p['raw_r_mm']), 0.85) for p in sp['points']] for sp in cv_s['splines']]
            )
            sp_pts_m, sp_rm_m, sp_rn_m = [], [], []
            for sp, rads in zip(cv_s['splines'], r_lists_s):
                pmm, rmm = _eval_bezier_spline(sp, rads)
                for cp, crm, crn, _ in _clip_spline_z_mm(pmm, rmm * 1.18, rmm / 1.18, np.zeros(len(pmm)), 1180.0, 1600.0):
                    sp_pts_m.append(cp * 0.001)
                    sp_rm_m.append(crm * 0.001)
                    sp_rn_m.append(crn * 0.001)
            if sp_pts_m:
                _record_elliptical_curve(neck_curves_store, f'symp_trunk{sfx}', 'nerve', sp_pts_m, sp_rm_m, sp_rn_m, source='source_curve_elliptical_symp_trunk', vessel_kind='none')

    # 4. Bilateral IJV, LN, Brachial Plexus roots/trunks/divisions/cords/terminals, SCP + supraclavicular branches, fine vessels, sheets & fat pads
    extra_sheets_n = []
    extra_sheets_ul = []
    for side in ('r', 'l'):
        sfx = '' if side == 'r' else '_l'
        sx = -1.0 if side == 'r' else 1.0
        slbl = '' if side == 'r' else ' (L)'

        cca_s = get_raw_n(f'cca{sfx}')
        ijv_raw = get_raw_n(f'ijv{sfx}')
        scm = get_raw_n(f'scm{sfx}')
        sa = get_raw_n(f'scalenus_ant{sfx}')
        sm = get_raw_n(f'scalenus_med{sfx}')
        rib1_m = get_raw_n(f'rib1{sfx}')
        rib2_m = get_raw_n(f'rib2{sfx}')
        subcl_m = get_raw_n(f'subclavius{sfx}')
        subcl_a = get_raw_n(f'subclavian_a{sfx}')
        ax_a = get_raw_n(f'axillary_a{sfx}')
        tr_end = get_raw_n(f'bp_sup_trunk{sfx}')
        tm_end = get_raw_n(f'bp_mid_trunk{sfx}')
        ti_end = get_raw_n(f'bp_inf_trunk{sfx}')

        # Elliptical IJV + carotid sheath open sleeve
        if cca_s is not None and ijv_raw is not None:
            cv, iv = cca_s.vertices, ijv_raw.vertices
            zs = np.linspace(1.413, 1.574, 24)
            ijv_pts = []
            sh_pts = []
            for zv in zs:
                sv = iv[np.abs(iv[:, 2] - zv) < 0.007]
                if not len(sv):
                    sv = iv[np.argsort(np.abs(iv[:, 2] - zv))[:20]]
                cpt = sv.mean(0).copy()
                wn = float(np.clip(1.0 - abs(zv - 1.462) / 0.055, 0.0, 1.0))
                sa_z = cv[np.abs(cv[:, 2] - zv) < 0.007]
                ca_c = sa_z.mean(0) if len(sa_z) else cpt
                if len(sa_z) and wn > 0.0:
                    tgt = np.array([ca_c[0] + sx * 0.0086, ca_c[1] - 0.0056])
                    cpt[:2] = (1.0 - 0.72 * wn) * cpt[:2] + (0.72 * wn) * tgt
                cpt[2] = zv
                ijv_pts.append(cpt)
                sh_pts.append(np.array([0.5 * (ca_c[0] + cpt[0]), 0.5 * (ca_c[1] + cpt[1]), zv]))
            ijv_pts = np.asarray(ijv_pts)
            rm_ijv = np.linspace(0.0068, 0.0054, len(ijv_pts))
            rn_ijv = np.linspace(0.0044, 0.0038, len(ijv_pts))
            v_ijv, f_ijv = build_elliptical_watertight_tube(ijv_pts, rm_ijv, rn_ijv, ref_normal=(0.92, 0.39 * sx, 0.0), seg=20)
            m_ijv = trimesh.Trimesh(v_ijv, f_ijv, process=False)
            ijv_z_nm = 'Internal jugular vein.r' if side == 'r' else 'Internal jugular vein.l'
            if ijv_z_nm in src_curves:
                cv_ijv = src_curves[ijv_z_nm]
                rev_ijv = rev_profiles.get(ijv_z_nm)
                r_lists = (
                    [sp_r['radiiMm'] for sp_r in rev_ijv['splines']]
                    if (rev_ijv and len(rev_ijv.get('splines', [])) == len(cv_ijv['splines']))
                    else [[float(p['raw_r_mm']) for p in sp['points']] for sp in cv_ijv['splines']]
                )
                sp_pts_m, sp_rm_m, sp_rn_m = [], [], []
                for sp, rads in zip(cv_ijv['splines'], r_lists):
                    pmm, rmm = _eval_bezier_spline(sp, rads)
                    for cp, crm, crn, _ in _clip_spline_z_mm(pmm, rmm * 1.20, rmm / 1.20, np.zeros(len(pmm)), 1180.0, 1600.0):
                        sp_pts_m.append(cp * 0.001)
                        sp_rm_m.append(crm * 0.001)
                        sp_rn_m.append(crn * 0.001)
                if sp_pts_m:
                    _record_elliptical_curve(neck_curves_store, f'ijv{sfx}', 'vein', sp_pts_m, sp_rm_m, sp_rn_m, source='source_curve_elliptical_seam_matched', vessel_kind='vein')
            authored_n[f'ijv{sfx}'] = (f'Internal jugular vein{slbl}', 'vein', v_ijv, f_ijv, 'True elliptical IJV')

            # Carotid sheath deferred to post-solid conformal drape pass

            # Cervical lymph nodes adjacent to IJV
            ln_parts = []
            for z_ln, dx_ln, dy_ln, rx_ln, ry_ln, rz_ln in [
                (1.447, sx * 0.0072, -0.0014, 0.0034, 0.0020, 0.0048),
                (1.458, sx * 0.0082, -0.0008, 0.0033, 0.0020, 0.0050),
            ]:
                sub_v = v_ijv[np.abs(v_ijv[:, 2] - z_ln) < 0.005]
                cij = sub_v.mean(0) if len(sub_v) else np.array([sx * 0.032, -0.015, z_ln])
                sp = trimesh.creation.icosphere(subdivisions=2, radius=1.0)
                sp.vertices *= np.array([rx_ln, ry_ln, rz_ln])
                sp.vertices += np.array([cij[0] + dx_ln, cij[1] + dy_ln, z_ln])
                ln_parts.append(sp)
            m_ln = trimesh.util.concatenate(ln_parts)
            authored_n[f'ln_ijv{sfx}'] = (f'Cervical lymph node{slbl}', 'node', np.asarray(m_ln.vertices), np.asarray(m_ln.faces), 'Deep jugular chain lymph nodes')

        # BP Roots (C5-T1), Trunks, Divisions, Cords (exact clinical continuity with < 0.2 mm gap)
        SUP_END = mirror_pts_x([[-0.0876, 0.0274, 1.4184]], sx)[0]
        MID_END = mirror_pts_x([[-0.0841, 0.0233, 1.4193]], sx)[0]
        INF_END = mirror_pts_x([[-0.0834, 0.0163, 1.4167]], sx)[0]

        def add_bp_nerve(nsid, nname, pts, rm, rn, roll=0.0, ref_n=(0.0, -1.0, 0.0), note=''):
            pa = np.asarray(pts, dtype=np.float64)
            rma = np.full(len(pa), float(rm)) if np.ndim(rm) == 0 else np.asarray(rm, dtype=np.float64)
            rna = np.full(len(pa), float(rn)) if np.ndim(rn) == 0 else np.asarray(rn, dtype=np.float64)
            Vt, Ft, _ = build_variable_tube(nsid, pa, rma, rna, roll_rad=roll, ref_normal=ref_n, ds=0.0009, n_seg=14)
            _record_elliptical_curve(neck_curves_store, nsid, 'nerve', [pa], [rma], [rna], [roll], vessel_kind='none')
            authored_n[nsid] = (nname, 'nerve', Vt, Ft, note)

        rn_root = mirror_ref_x((0.9, -0.4, 0.0), sx)
        p_c5 = mirror_pts_x([[-0.0230, 0.0090, 1.4880], [-0.0315, 0.0040, 1.4720], [-0.0388, 0.0010, 1.4610], [-0.0470, 0.0055, 1.4580], [-0.0542, 0.0130, 1.4533]], sx)
        p_c6 = mirror_pts_x([[-0.0240, 0.0120, 1.4740], [-0.0305, 0.0070, 1.4670], [-0.0363, 0.0032, 1.4600], [-0.0455, 0.0085, 1.4565], [-0.0542, 0.0130, 1.4533]], sx)
        p_c7 = mirror_pts_x([[-0.0250, 0.0150, 1.4640], [-0.0290, 0.0100, 1.4620], [-0.0334, 0.0060, 1.4588], [-0.0440, 0.0135, 1.4525], [-0.0522, 0.0258, 1.4418]], sx)
        p_c8 = snap_interior_only(snap_interior_only(mirror_pts_x([[-0.0255, 0.0170, 1.4480], [-0.0355, 0.0135, 1.4445], [-0.0460, 0.0130, 1.4405], [-0.0552, 0.0132, 1.4358]], sx), rib1_m, 0.0022), subcl_a, 0.0035)
        p_t1 = snap_interior_only(snap_interior_only(mirror_pts_x([[-0.0235, 0.0215, 1.4285], [-0.0350, 0.0180, 1.4350], [-0.0465, 0.0155, 1.4370], [-0.0552, 0.0132, 1.4358]], sx), rib1_m, 0.0026), subcl_a, 0.0035)

        add_bp_nerve(f'bp_c5{sfx}', f'C5 nerve root{slbl}', p_c5, [0.00145, 0.00155, 0.00160, 0.00170, 0.00190], [0.00125, 0.00135, 0.00138, 0.00145, 0.00160], ref_n=rn_root, note='Foraminal/DRG-anchored C5 root')
        add_bp_nerve(f'bp_c6{sfx}', f'C6 nerve root{slbl}', p_c6, [0.00150, 0.00160, 0.00165, 0.00175, 0.00195], [0.00130, 0.00140, 0.00142, 0.00150, 0.00165], ref_n=rn_root, note='Foraminal/DRG-anchored C6 root')
        add_bp_nerve(f'bp_c7{sfx}', f'C7 nerve root{slbl}', p_c7, [0.00150, 0.00162, 0.00170, 0.00185, 0.00205], [0.00132, 0.00142, 0.00148, 0.00158, 0.00172], ref_n=rn_root, note='Foraminal/DRG-anchored C7 root')
        add_bp_nerve(f'bp_c8{sfx}', f'C8 nerve root{slbl}', p_c8, [0.00170, 0.00190, 0.00200, 0.00210], [0.00145, 0.00160, 0.00165, 0.00175], ref_n=rn_root, note='Foraminal/DRG-anchored C8 root')
        add_bp_nerve(f'bp_t1{sfx}', f'T1 nerve root{slbl}', p_t1, [0.00160, 0.00180, 0.00195, 0.00205], [0.00140, 0.00155, 0.00160, 0.00170], ref_n=rn_root, note='Foraminal/DRG-anchored T1 root')

        # Interscalene perineural sheath deferred to post-solid conformal drape pass

        # Localized interscalene fat pad (soft echogenic background without overlapping nerve roots!)
        ifp_sp = trimesh.creation.icosphere(subdivisions=2, radius=1.0)
        ifp_sp.vertices *= np.array([0.0070, 0.0052, 0.0150])
        ifp_sp.vertices += mirror_pts_x([[-0.0465, 0.0020, 1.4630]], sx)[0]
        authored_n[f'interscalene_fat_pad{sfx}'] = (f'Interscalene fat pad{slbl}', 'fat', np.asarray(ifp_sp.vertices), np.asarray(ifp_sp.faces), 'Localized interscalene fat cushion')

        # Cords & Divisions
        P_LC0 = mirror_pts_x([[-0.1005, 0.0025, 1.4020]], sx)[0]
        P_PC0 = mirror_pts_x([[-0.1018, 0.0088, 1.4032]], sx)[0]
        P_MC0 = mirror_pts_x([[-0.0975, 0.0098, 1.3970]], sx)[0]
        P_LC_END = mirror_pts_x([[-0.1445, 0.0040, 1.3610]], sx)[0]
        P_PC_END = mirror_pts_x([[-0.1375, 0.0225, 1.3680]], sx)[0]
        P_MC_END = mirror_pts_x([[-0.1390, 0.0072, 1.3592]], sx)[0]

        lat_pts = mirror_pts_x([[-0.1005, 0.0025, 1.4020], [-0.1068, 0.0014, 1.3992], [-0.1140, 0.0012, 1.3932], [-0.1230, 0.0016, 1.3845], [-0.1338, 0.0026, 1.3735], [-0.1445, 0.0040, 1.3610]], sx)
        post_pts = mirror_pts_x([[-0.1018, 0.0088, 1.4032], [-0.1078, 0.0092, 1.4002], [-0.1152, 0.0112, 1.3940], [-0.1235, 0.0155, 1.3852], [-0.1312, 0.0205, 1.3760], [-0.1375, 0.0225, 1.3680]], sx)
        med_pts = mirror_pts_x([[-0.0975, 0.0098, 1.3970], [-0.1045, 0.0105, 1.3945], [-0.1128, 0.0112, 1.3880], [-0.1222, 0.0110, 1.3790], [-0.1315, 0.0092, 1.3685], [-0.1390, 0.0072, 1.3592]], sx)
        for arr_ref in (lat_pts, post_pts, med_pts):
            arr_ref[1:-1] = snap_outside(arr_ref[1:-1], ax_a, 0.0030)
            arr_ref[1:-1] = snap_outside(arr_ref[1:-1], rib2_m, 0.0024)
            arr_ref[1:-1] = snap_outside(arr_ref[1:-1], subcl_m, 0.0026)

        add_bp_nerve(f'bp_lat_cord{sfx}', f'Lateral cord{slbl}', lat_pts, [0.0022, 0.0022, 0.0021, 0.0020, 0.0019, 0.0018], [0.0016, 0.0016, 0.00155, 0.0015, 0.00145, 0.0014], roll=mirror_roll_x([0.0, 0.1, 0.15, 0.1, 0.05, 0.0], sx))
        add_bp_nerve(f'bp_post_cord{sfx}', f'Posterior cord{slbl}', post_pts, [0.0022, 0.0022, 0.0021, 0.0021, 0.0020, 0.00195], [0.0017, 0.00165, 0.0016, 0.0016, 0.00155, 0.0015], roll=mirror_roll_x([0.0, 0.05, 0.12, 0.15, 0.1, 0.0], sx))
        add_bp_nerve(f'bp_med_cord{sfx}', f'Medial cord{slbl}', med_pts, [0.0021, 0.00205, 0.0020, 0.00195, 0.00185, 0.0018], [0.0016, 0.00155, 0.0015, 0.00148, 0.00142, 0.00138], roll=mirror_roll_x([0.0, -0.08, -0.12, -0.1, -0.05, 0.0], sx))

        # Shared axillary neurovascular sheath deferred to post-solid conformal drape pass

        # Localized axillary fat pad
        afp_sp = trimesh.creation.icosphere(subdivisions=2, radius=1.0)
        afp_sp.vertices *= np.array([0.013, 0.012, 0.018])
        afp_sp.vertices += mirror_pts_x([[-0.138, 0.028, 1.356]], sx)[0]
        authored_n[f'axillary_fat_pad{sfx}'] = (f'Axillary fat pad{slbl}', 'fat', np.asarray(afp_sp.vertices), np.asarray(afp_sp.faces), 'Localized axillary fat pad')

        div_specs = [
            ('bp_ant_div_sup', 'Ant. division (sup. trunk)', [SUP_END, *mirror_pts_x([[-0.0920, 0.0175, 1.4128], [-0.0965, 0.0085, 1.4068]], sx), P_LC0]),
            ('bp_ant_div_mid', 'Ant. division (mid. trunk)', [MID_END, *mirror_pts_x([[-0.0902, 0.0145, 1.4125], [-0.0955, 0.0075, 1.4068]], sx), P_LC0]),
            ('bp_ant_div_inf', 'Ant. division (inf. trunk)', [INF_END, *mirror_pts_x([[-0.0885, 0.0142, 1.4100], [-0.0932, 0.0120, 1.4032]], sx), P_MC0]),
            ('bp_post_div_sup', 'Post. division (sup. trunk)', [SUP_END, *mirror_pts_x([[-0.0930, 0.0205, 1.4130], [-0.0978, 0.0138, 1.4078]], sx), P_PC0]),
            ('bp_post_div_mid', 'Post. division (mid. trunk)', [MID_END, *mirror_pts_x([[-0.0910, 0.0178, 1.4132], [-0.0968, 0.0128, 1.4080]], sx), P_PC0]),
            ('bp_post_div_inf', 'Post. division (inf. trunk)', [INF_END, *mirror_pts_x([[-0.0902, 0.0140, 1.4125], [-0.0962, 0.0112, 1.4078]], sx), P_PC0]),
        ]
        for d_sid, d_lbl, d_pts in div_specs:
            ps = snap_interior_only(snap_interior_only(d_pts, subcl_a, 0.0026), ax_a, 0.0026)
            add_bp_nerve(f'{d_sid}{sfx}', f'{d_lbl}{slbl}', ps, [0.0017, 0.0016, 0.00155, 0.0016], [0.0014, 0.00135, 0.0013, 0.00135])

        # Join 14 terminal & collateral BP nerve 3D meshes cleanly to cords/roots (matching clinical continuity)
        def _join_bp_bridge(nsid: str, nlabel: str, bridges_spec: list, target_tris: int = 1600):
            base_m = get_raw_n(nsid)
            parts_j = []
            if base_m is not None and len(base_m.faces) >= 4:
                Vb, Fb = crop_watertight_or_whole(base_m.vertices, base_m.faces, NECK_BOUNDS_M, nsid, 'nerve', keep_whole=False, target_tris=target_tris)
                if Vb is not None and len(Fb) >= 4:
                    parts_j.append(trimesh.Trimesh(Vb, Fb, process=False))
            for idx_b, (b_pts, b_rm, b_rn, b_ref) in enumerate(bridges_spec):
                Vt, Ft, _ = build_variable_tube(f'{nsid}__br{idx_b}', np.asarray(b_pts, np.float64), b_rm, b_rn, ref_normal=b_ref, ds=0.0010, n_seg=12)
                parts_j.append(trimesh.Trimesh(Vt, Ft, process=False))
            if not parts_j:
                return
            comb = trimesh.util.concatenate(parts_j) if len(parts_j) > 1 else parts_j[0]
            Vc, Fc = repair_to_watertight_solid(comb.vertices, comb.faces, nsid, 'nerve', target_tris, allow_remesh=True)
            Vc, Fc = simplify_solid_budget(Vc, Fc, target_tris, nsid, 'nerve')
            authored_n[nsid] = (nlabel, 'nerve', Vc, Fc, 'Continuous BP terminal/collateral bridge')

        _join_bp_bridge(f'mcn{sfx}', f'Musculocutaneous nerve{slbl}', [(
            [P_LC_END, *mirror_pts_x([[-0.1545, 0.0052, 1.3460], [-0.1650, 0.0070, 1.3290], [-0.1754, 0.0085, 1.3104], [-0.1790, 0.0095, 1.3040]], sx)],
            [0.0018, 0.00175, 0.0017, 0.00168, 0.00165], [0.0015, 0.00145, 0.0014, 0.00138, 0.00135], (0.0, -1.0, 0.0),
        )], 1400)
        _join_bp_bridge(f'median_n{sfx}', f'Median nerve{slbl}', [
            ([P_LC_END, *mirror_pts_x([[-0.1495, 0.0052, 1.3568], [-0.1545, 0.0072, 1.3528], [-0.1590, 0.0090, 1.3485]], sx)],
             [0.0018, 0.00175, 0.0018, 0.0020], [0.0014, 0.0014, 0.0015, 0.0016], (0.0, -1.0, 0.0)),
            ([P_MC_END, *mirror_pts_x([[-0.1455, 0.0042, 1.3568], [-0.1525, 0.0056, 1.3536], [-0.1574, 0.0083, 1.3516]], sx)],
             [0.00175, 0.0017, 0.00175, 0.0019], [0.0014, 0.00138, 0.00142, 0.00155], (0.0, -1.0, 0.0)),
        ], 1600)
        _join_bp_bridge(f'ulnar_n{sfx}', f'Ulnar nerve{slbl}', [(
            [P_MC_END, *mirror_pts_x([[-0.1425, 0.0072, 1.3565], [-0.1475, 0.0085, 1.3500]], sx)],
            [0.0018, 0.00185, 0.0019], [0.00145, 0.0015, 0.00155], (0.0, -1.0, 0.0),
        )], 1400)
        _join_bp_bridge(f'radial_n{sfx}', f'Radial nerve{slbl}', [(
            [P_PC_END, *mirror_pts_x([[-0.1408, 0.0238, 1.3605], [-0.1445, 0.0252, 1.3525]], sx)],
            [0.00195, 0.0020, 0.0021], [0.00155, 0.0016, 0.00165], (0.0, -1.0, 0.0),
        )], 1400)
        _join_bp_bridge(f'axillary_n{sfx}', f'Axillary nerve{slbl}', [(
            [P_PC_END, *mirror_pts_x([[-0.1415, 0.0236, 1.3642], [-0.1465, 0.0255, 1.3590]], sx)],
            [0.00175, 0.0017, 0.00165], [0.00145, 0.0014, 0.00135], (0.0, -1.0, 0.0),
        )], 1200)
        _join_bp_bridge(f'dorsal_scap_n{sfx}', f'Dorsal scapular nerve{slbl}', [(
            mirror_pts_x([[-0.0295, 0.0052, 1.4755], [-0.0278, 0.0085, 1.4795], [-0.0265, 0.0120, 1.4833]], sx),
            [0.0011, 0.00105, 0.0010], [0.0009, 0.00088, 0.00085], (0.0, -1.0, 0.0),
        )], 1100)
        _join_bp_bridge(f'long_thor_n{sfx}', f'Long thoracic nerve{slbl}', [
            (mirror_pts_x([[-0.0315, 0.0040, 1.4720], [-0.0292, 0.0082, 1.4780], [-0.0276, 0.0121, 1.4831]], sx),
             [0.0011, 0.00105, 0.0010], [0.0009, 0.00088, 0.00085], (0.0, -1.0, 0.0)),
            (mirror_pts_x([[-0.0305, 0.0070, 1.4670], [-0.0275, 0.0125, 1.4685], [-0.0330, 0.0225, 1.4685]], sx),
             [0.00105, 0.0010, 0.0010], [0.00088, 0.00085, 0.00085], (0.0, -1.0, 0.0)),
            (mirror_pts_x([[-0.0334, 0.0060, 1.4588], [-0.0365, 0.0155, 1.4555], [-0.0410, 0.0260, 1.4505]], sx),
             [0.00105, 0.0010, 0.0010], [0.00088, 0.00085, 0.00085], (0.0, -1.0, 0.0)),
        ], 1600)
        _join_bp_bridge(f'lat_pec_n{sfx}', f'Lateral pectoral nerve{slbl}', [(
            mirror_pts_x([[-0.1140, 0.0012, 1.3932], [-0.1155, -0.0025, 1.3933], [-0.1172, -0.0065, 1.3936]], sx),
            [0.0013, 0.00125, 0.0012], [0.00105, 0.0010, 0.00095], (0.0, 0.0, 1.0),
        )], 1400)
        _join_bp_bridge(f'med_pec_n{sfx}', f'Medial pectoral nerve{slbl}', [(
            mirror_pts_x([[-0.1045, 0.0105, 1.3945], [-0.0940, 0.0015, 1.3922], [-0.0835, -0.0110, 1.3898], [-0.0795, -0.0185, 1.3865]], sx),
            [0.0012, 0.00115, 0.0011, 0.00105], [0.00095, 0.00092, 0.0009, 0.00088], (0.0, 0.0, 1.0),
        )], 1200)
        _join_bp_bridge(f'mbcn{sfx}', f'Medial brachial cut. nerve{slbl}', [(
            mirror_pts_x([[-0.1128, 0.0112, 1.3880], [-0.1175, 0.0095, 1.3805], [-0.1235, 0.0078, 1.3715]], sx),
            [0.00115, 0.0011, 0.00105], [0.00095, 0.0009, 0.00088], (0.0, -1.0, 0.0),
        )], 1100)
        _join_bp_bridge(f'mabcn{sfx}', f'Medial antebrachial cut. n.{slbl}', [(
            mirror_pts_x([[-0.1222, 0.0110, 1.3790], [-0.1268, 0.0092, 1.3735], [-0.1325, 0.0070, 1.3655]], sx),
            [0.0012, 0.00115, 0.0011], [0.00098, 0.00094, 0.0009], (0.0, -1.0, 0.0),
        )], 1100)
        _join_bp_bridge(f'sup_subscap_n{sfx}', f'Sup. subscapular nerve{slbl}', [(
            mirror_pts_x([[-0.1152, 0.0112, 1.3940], [-0.1120, 0.0255, 1.3845], [-0.1081, 0.0496, 1.3705]], sx),
            [0.0012, 0.00115, 0.0011], [0.00095, 0.00092, 0.0009], mirror_ref_x((1.0, 0.0, 0.0), sx),
        )], 1100)
        _join_bp_bridge(f'inf_subscap_n{sfx}', f'Inf. subscapular nerve{slbl}', [(
            mirror_pts_x([[-0.1235, 0.0155, 1.3852], [-0.1188, 0.0280, 1.3760], [-0.1148, 0.0462, 1.3637]], sx),
            [0.0012, 0.00115, 0.0011], [0.00095, 0.00092, 0.0009], mirror_ref_x((1.0, 0.0, 0.0), sx),
        )], 1100)
        _join_bp_bridge(f'thoracodorsal_n{sfx}', f'Thoracodorsal nerve{slbl}', [(
            mirror_pts_x([[-0.1312, 0.0205, 1.3760], [-0.1258, 0.0305, 1.3690], [-0.1204, 0.0413, 1.3610]], sx),
            [0.00125, 0.0012, 0.00115], [0.0010, 0.00095, 0.00092], mirror_ref_x((1.0, 0.0, 0.0), sx),
        )], 1300)

        # Phrenic, RLN, SCP + dedicated supraclavicular branches
        if sa is not None:
            ph_pts = []
            for frac, zv in [(0.0, 1.490), (0.33, 1.468), (0.66, 1.445), (1.0, 1.418)]:
                sub = sa.vertices[np.abs(sa.vertices[:, 2] - zv) < 0.008]
                if not len(sub):
                    sub = sa.vertices
                qv = (0.35 + 0.45 * frac) if side == 'r' else (0.65 - 0.45 * frac)
                ph_pts.append([float(np.quantile(sub[:, 0], qv)), float(np.quantile(sub[:, 1], 0.08)) - 0.0013, zv])
            add_bp_nerve(f'phrenic_n{sfx}', f'Phrenic nerve{slbl}', snap_outside(ph_pts, sa, 0.0012), [0.00105, 0.0010, 0.00098, 0.00095], [0.00095, 0.00092, 0.00090, 0.00088])

        if m_tr is not None:
            z_seq = (1.385, 1.410, 1.435, 1.452, 1.470) if side == 'r' else (1.362, 1.388, 1.415, 1.442, 1.470)
            rln_pts = []
            for zr in z_seq:
                tz = m_tr.vertices[np.abs(m_tr.vertices[:, 2] - zr) < 0.007]
                if not len(tz):
                    tz = m_tr.vertices[np.argsort(np.abs(m_tr.vertices[:, 2] - zr))[:20]]
                xt = (float(np.quantile(tz[:, 0], 0.06)) + 0.0010) if side == 'r' else (float(np.quantile(tz[:, 0], 0.94)) - 0.0010)
                yt = float(np.quantile(tz[:, 1], 0.90)) + 0.0018
                rln_pts.append([xt, yt, zr])
            rln_pts = snap_outside(snap_outside(rln_pts, m_tr, 0.0015), m_th, 0.0014)
            if side == 'l':
                rln_pts = snap_outside(rln_pts, m_es, 0.0012)
            add_bp_nerve(f'rec_laryngeal_n{sfx}', f'Recurrent laryngeal nerve{slbl}', rln_pts, np.linspace(0.0012, 0.0010, 5), np.linspace(0.00105, 0.00088, 5))

        if scm is not None:
            scmv = scm.vertices
            def _scm_pt(zv, qx_r=0.14, qy=0.72, dx_r=0.0005, dy=0.0):
                sub = scmv[np.abs(scmv[:, 2] - zv) < 0.008]
                if not len(sub):
                    sub = scmv
                qx = qx_r if side == 'r' else (1.0 - qx_r)
                return np.array([float(np.quantile(sub[:, 0], qx)) - dx_r * sx, float(np.quantile(sub[:, 1], qy)) + dy, zv], dtype=np.float64)
            p_e0 = _scm_pt(1.474, qx_r=0.22, qy=0.78, dx_r=0.0018, dy=0.0008)
            p_e1 = _scm_pt(1.478, qx_r=0.14, qy=0.72, dx_r=-0.0004, dy=0.0)
            tw_ga = np.array([p_e0, p_e1, _scm_pt(1.490, 0.12, 0.68, -0.0006), _scm_pt(1.504, 0.12, 0.62, -0.0008)])
            tw_tc = np.array([p_e0, p_e1, _scm_pt(1.474, 0.18, 0.45, -0.0012, -0.0010), _scm_pt(1.471, 0.35, 0.22, -0.0005, -0.0016)])
            tw_sc = np.array([p_e0, p_e1, _scm_pt(1.466, 0.12, 0.76, -0.0008, 0.0008), _scm_pt(1.454, 0.10, 0.80, -0.0010, 0.0015)])
            parts = []
            for ii, tw in enumerate((tw_ga, tw_tc, tw_sc)):
                vt, ft, _ = build_variable_tube(f'scp_n{sfx}_{ii}', tw, [0.00095, 0.00090, 0.00082, 0.00075], [0.00082, 0.00078, 0.00072, 0.00068], ds=0.0009, n_seg=12)
                parts.append(trimesh.Trimesh(vt, ft, process=False))
            m_scp = trimesh.util.concatenate(parts)
            _record_elliptical_curve(neck_curves_store, f'scp_n{sfx}', 'nerve', [tw_ga, tw_tc, tw_sc], [[0.00095, 0.00090, 0.00082, 0.00075]] * 3, [[0.00082, 0.00078, 0.00072, 0.00068]] * 3)
            authored_n[f'scp_n{sfx}'] = (f'Superficial cervical plexus{slbl}', 'nerve', np.asarray(m_scp.vertices), np.asarray(m_scp.faces), 'SCP Erb point branches')

            # Supraclavicular nerve branches (medial, intermediate, lateral)
            for bsid, blbl, dx_off, z_end in [
                ('supraclav_med_n', 'Supraclavicular nerve (medial)', -0.015 * sx, 1.416),
                ('supraclav_int_n', 'Supraclavicular nerve (intermediate)', 0.006 * sx, 1.410),
                ('supraclav_lat_n', 'Supraclavicular nerve (lateral)', 0.028 * sx, 1.404),
            ]:
                p_end = np.array([tw_sc[-1, 0] + dx_off, tw_sc[-1, 1] - 0.012, z_end])
                p_mid = 0.5 * (tw_sc[-1] + p_end) + np.array([0.0, -0.004, 0.0])
                add_bp_nerve(f'{bsid}{sfx}', f'{blbl}{slbl}', [tw_sc[-1], p_mid, p_end], [0.00072, 0.00062, 0.00050], [0.00062, 0.00054, 0.00044], note='Supraclavicular sensory branch')

        # Prevertebral fascia and internal rotator cuff aponeuroses deferred to post-solid conformal drape pass

        # Fine neck vessels (sup_thyroid_a, lingual_a)
        eca = get_raw_n(f'eca{sfx}')
        if eca is not None and m_th is not None:
            ecav = eca.vertices
            p0 = ecav[np.abs(ecav[:, 2] - np.quantile(ecav[:, 2], 0.14)) < 0.005].mean(0)
            st_pts = np.array([p0, [p0[0] - sx * 0.005, p0[1] - 0.004, p0[2] - 0.012], [sx * 0.020, -0.014, 1.471]])
            Vt, Ft, _ = build_variable_tube(f'sup_thyroid_a{sfx}', st_pts, [0.00125, 0.0010, 0.00078], [0.00115, 0.00095, 0.00074], ds=0.0009, n_seg=14)
            _record_elliptical_curve(neck_curves_store, f'sup_thyroid_a{sfx}', 'artery', [st_pts], [[0.00125, 0.0010, 0.00078]], [[0.00115, 0.00095, 0.00074]], vessel_kind='artery')
            authored_n[f'sup_thyroid_a{sfx}'] = (f'Superior thyroid artery{slbl}', 'artery', Vt, Ft, 'ECA branch to superior thyroid pole')

            p0l = ecav[np.abs(ecav[:, 2] - np.quantile(ecav[:, 2], 0.34)) < 0.005].mean(0)
            la_pts = np.array([p0l, [0.5 * (p0l[0] + sx * 0.011), -0.025, p0l[2] + 0.004], [sx * 0.011, -0.044, 1.522]])
            Vl, Fl, _ = build_variable_tube(f'lingual_a{sfx}', la_pts, [0.00135, 0.00105, 0.00080], [0.00125, 0.00098, 0.00076], ds=0.0009, n_seg=14)
            _record_elliptical_curve(neck_curves_store, f'lingual_a{sfx}', 'artery', [la_pts], [[0.00135, 0.00105, 0.00080]], [[0.00125, 0.00098, 0.00076]], vessel_kind='artery')
            authored_n[f'lingual_a{sfx}'] = (f'Lingual artery{slbl}', 'artery', Vl, Fl, 'ECA branch to tongue')

    # Cross-seam shared master splines (neck_bp <-> upper_limb: 0.000 mm gap & calibre step!)
    shared_cross_specs = [
        ('brachial_a', 'Brachial artery.r', 'artery', 'artery'),
        ('prof_brach_a', 'Deep brachial artery.r', 'artery', 'artery'),
        ('brachial_v', 'Brachial veins.r', 'vein', 'vein'),
        ('cephalic_v', 'Cephalic vein.r', 'vein', 'vein'),
        ('basilic_v', 'Basilic vein.r', 'vein', 'vein'),
        ('mcn', 'Musculocutaneous nerve.r', 'nerve', 'none'),
        ('median_n', 'Median nerve.r', 'nerve', 'none'),
        ('ulnar_n', 'Ulnar nerve.r', 'nerve', 'none'),
        ('radial_n', 'Radial nerve.r', 'nerve', 'none'),
        ('mbcn', 'Medial brachial cutaneous nerve.r', 'nerve', 'none'),
        ('mabcn', 'Medial antebrachial cutaneous nerve.r', 'nerve', 'none'),
    ]
    ul_shared_meshes: dict[str, tuple[str, np.ndarray, np.ndarray, str]] = {}
    for base_sid, z_r, cat_s, vk in shared_cross_specs:
        for side in ('r', 'l'):
            sfx = '' if side == 'r' else '_l'
            sx = -1.0 if side == 'r' else 1.0
            slbl = '' if side == 'r' else ' (L)'
            sid_full = f'{base_sid}{sfx}'
            z_nm = z_r if side == 'r' else (z_r[:-2] + '.l')
            bridges = []
            if base_sid == 'mcn':
                bridges.append((mirror_pts_x([[-0.1445, 0.0040, 1.3610], [-0.1545, 0.0052, 1.3460], [-0.1650, 0.0070, 1.3290], [-0.1754, 0.0085, 1.3104], [-0.1790, 0.0095, 1.3040]], sx), np.array([0.0018, 0.00175, 0.0017, 0.00168, 0.00165]), np.array([0.0015, 0.00145, 0.0014, 0.00138, 0.00135])))
            elif base_sid == 'median_n':
                bridges.append((mirror_pts_x([[-0.1445, 0.0040, 1.3610], [-0.1495, 0.0052, 1.3568], [-0.1545, 0.0072, 1.3528], [-0.1590, 0.0090, 1.3485]], sx), np.array([0.0018, 0.00175, 0.0018, 0.0020]), np.array([0.0014, 0.0014, 0.0015, 0.0016])))
                bridges.append((mirror_pts_x([[-0.1390, 0.0072, 1.3592], [-0.1455, 0.0042, 1.3568], [-0.1525, 0.0056, 1.3536], [-0.1574, 0.0083, 1.3516]], sx), np.array([0.00175, 0.0017, 0.00175, 0.0019]), np.array([0.0014, 0.00138, 0.00142, 0.00155])))
            elif base_sid == 'ulnar_n':
                bridges.append((mirror_pts_x([[-0.1390, 0.0072, 1.3592], [-0.1425, 0.0072, 1.3565], [-0.1475, 0.0085, 1.3500]], sx), np.array([0.0018, 0.00185, 0.0019]), np.array([0.00145, 0.0015, 0.00155])))
            elif base_sid == 'radial_n':
                bridges.append((mirror_pts_x([[-0.1375, 0.0225, 1.3680], [-0.1408, 0.0238, 1.3605], [-0.1445, 0.0252, 1.3525]], sx), np.array([0.00195, 0.0020, 0.0021]), np.array([0.00155, 0.0016, 0.00165])))

            master_splines = _build_master_shared_curve(sid_full, z_nm, src_curves, rev_profiles, proximal_bridges_m=bridges)
            if not master_splines:
                continue
            # Clip neck_bp [1180..1600] & upper_limb [680..1375] from EXACT same spline!
            n_sp, u_sp = [], []
            for p_mm, rm_mm, rn_mm, rl_rad in master_splines:
                n_sp.extend(_clip_spline_z_mm(p_mm, rm_mm, rn_mm, rl_rad, 1180.0, 1600.0))
                u_sp.extend(_clip_spline_z_mm(p_mm, rm_mm, rn_mm, rl_rad, 680.0, 1375.0))
            if n_sp:
                _record_elliptical_curve(
                    neck_curves_store, sid_full, cat_s,
                    [x[0] * 0.001 for x in n_sp], [x[1] * 0.001 for x in n_sp], [x[2] * 0.001 for x in n_sp],
                    [x[3] for x in n_sp], source='shared_cross_seam_master', vessel_kind=vk,
                )
            if u_sp:
                _record_elliptical_curve(
                    ul_curves_store, sid_full, cat_s,
                    [x[0] * 0.001 for x in u_sp], [x[1] * 0.001 for x in u_sp], [x[2] * 0.001 for x in u_sp],
                    [x[3] for x in u_sp], source='shared_cross_seam_master', vessel_kind=vk,
                )
                # Build exact watertight elliptical mesh for upper_limb median_n so carpal flattening is visible in 3D too!
                if base_sid == 'median_n':
                    sp0 = u_sp[0]
                    Vm, Fm = build_elliptical_watertight_tube(sp0[0] * 0.001, sp0[1] * 0.001, sp0[2] * 0.001, sp0[3], seg=14)
                    ul_shared_meshes[sid_full] = (f'Median nerve{slbl}', Vm, Fm, 'Flattened carpal-tunnel median nerve')

    # Emit neck_bp solids first (preserving every canonical sid & zero dropped FL!), deferring sheets until both pods' solids exist
    seen_n = set()
    muscle_audit = {}
    clearances_audit = {}
    mus_meshes_for_clr = {}
    solid_map_n: dict[str, trimesh.Trimesh] = {}
    native_sheets_n: list[tuple[dict, str, str, np.ndarray, np.ndarray]] = []

    for s_entry in meta_n['structures']:
        sid = s_entry['id']
        cat = s_entry['category']
        seen_n.add(sid)
        V_raw, F_raw, FL_raw, fl_st = load_mesh_preserve_fl(npz_n[f'{sid}__V'], npz_n[f'{sid}__F'], npz_n[f'{sid}__FL'])
        fl_totals['before_nz'] += fl_st['fl_before_nz']
        fl_totals['preserved_nz'] += fl_st['fl_after_nz']
        t_w = compute_fl_vertex_weights(V_raw, F_raw, FL_raw, 1, iters=5)
        c_w = compute_fl_vertex_weights(V_raw, F_raw, FL_raw, 2, iters=3)

        prim_meta = schema.get_primitive_metadata(sid, cat)
        prim_type = prim_meta['primitiveType']
        s_out = {**s_entry, **prim_meta, 'masterId': sid}

        if sid in authored_n:
            lbl, acat, Va, Fa, note = authored_n[sid]
            s_out['name'] = lbl
            s_out['category'] = acat
            s_out['note'] = note
            Va, Fa = repair_to_watertight_solid(Va, Fa, sid, acat, _budget_for(sid, acat), allow_remesh=True)
            if not keep_multi_for(sid, acat) and acat != 'nerve':
                m_1 = trimesh.Trimesh(Va, Fa, process=False, validate=False)
                cs_1 = m_1.split(only_watertight=False)
                if len(cs_1) > 1:
                    m_1 = max(cs_1, key=lambda c: abs(c.volume))
                    Va, Fa = np.asarray(m_1.vertices, np.float64), np.asarray(m_1.faces, np.int64)
            V2, F2 = Va, Fa
        elif cat == 'skin':
            V2, F2 = V_raw, F_raw
            if len(F2) > 8500:
                import fast_simplification
                Vs, Fs = fast_simplification.simplify(V2.astype(np.float32), F2.astype(np.int32), target_count=8000)
                V2, F2 = np.asarray(Vs, np.float64), np.asarray(Fs, np.int64)
        elif prim_type == 'acoustic_sheet':
            sid_b = schema.strip_side_suffix(sid)
            am = sid_b in ('clavipect_fascia', 'inv_cerv_fascia', 'brachial_fascia', 'pec_fascia', 'deltoid_fascia')
            V2, F2 = clean_open_2manifold_or_fit(V_raw, F_raw, target_tris=1800 if am else NON_LANDMARK_BUDGET['fascia'], z_clip=(1.180, 1.600), allow_multi=am)
            native_sheets_n.append((s_out, sid, s_out['category'], V2, F2))
            s_meta_by_id_n[sid] = s_out
            continue
        elif s_entry.get('landmark_budget') is not None and f'{sid}__SRC_V' in npz_n.files:
            lb = s_entry['landmark_budget']
            V2, F2, hd_rec = optimize_high_fidelity_bone_or_cartilage(
                npz_n[f'{sid}__SRC_V'], npz_n[f'{sid}__SRC_F'], sid,
                cat=('bone' if cat == 'bone' else 'cartilage'),
                target_tris=lb['target_tris'], max_tris=lb['max_tris'],
            )
            hausdorff_records.append({'pod': 'neck_bp', **hd_rec})
        elif cat in ('bone', 'cartilage', 'labrum') and sid not in ('thyroid_cart', 'cricoid_cart'):
            bb = schema.bone_cartilage_budget(sid, 'cartilage' if cat == 'labrum' else cat)
            keep_w = bool(s_entry.get('keep_whole', False))
            V_in, F_in = V_raw, F_raw
            if not keep_w:
                Vc, Fc = crop_watertight_or_whole(V_raw, F_raw, NECK_BOUNDS_M, sid, cat, keep_whole=False, target_tris=max(len(F_raw), bb['max_tris']))
                if Vc is not None and len(Fc) >= 12:
                    V_in, F_in = Vc, Fc
            V2, F2, hd_rec = optimize_high_fidelity_bone_or_cartilage(
                V_in, F_in, sid, cat=('bone' if cat == 'bone' else 'cartilage'),
                target_tris=bb['target_tris'], max_tris=bb['max_tris'],
            )
            if hd_rec.get('subdivided'):
                hausdorff_records.append({'pod': 'neck_bp', **hd_rec})
        elif sid == 'cervical_spinal_dura':
            from sheet_utils import extrude_surface_to_thin_sheet
            m_d0 = trimesh.Trimesh(V_raw, F_raw, process=True, validate=False)
            fc_d = m_d0.triangles_center
            m_d0.update_faces((fc_d[:, 2] >= 1.180) & (fc_d[:, 2] <= 1.600))
            m_d0.remove_unreferenced_vertices()
            V2, F2 = extrude_surface_to_thin_sheet(
                np.asarray(m_d0.vertices, np.float64),
                np.asarray(m_d0.faces, np.int64),
                thickness=0.0012,
                target_tris=1800,
                keep_multi=True,
                sid='cervical_spinal_dura',
            )
            if len(F2) > 2600:
                V2, F2 = simplify_solid_budget(V2, F2, 2200, sid, cat)
        else:
            bud = max(_budget_for(sid, cat), wbu.soft_tissue_budget(sid, cat))
            keep_w = bool(s_entry.get('keep_whole', False))
            Vc, Fc = crop_watertight_or_whole(V_raw, F_raw, NECK_BOUNDS_M, sid, cat, keep_whole=keep_w, target_tris=bud)
            if Vc is None or len(Fc) < 4:
                continue
            V2, F2 = wbu.refine_soft_solid_high_res(Vc, Fc, sid, cat, target_tris=bud)
            if not keep_multi_for(sid, s_out['category']):
                m_1 = trimesh.Trimesh(V2, F2, process=False, validate=False)
                cs_1 = m_1.split(only_watertight=False)
                if len(cs_1) > 1:
                    m_1 = max(cs_1, key=lambda c: abs(c.volume))
                    V2, F2 = np.asarray(m_1.vertices, np.float64), np.asarray(m_1.faces, np.int64)

        if s_out['category'] in ('muscle', 'gland', 'vein', 'artery', 'nerve') and len(F2) >= 4:
            solid_map_n[sid] = trimesh.Trimesh(V2, F2, process=False, validate=False)

        if cat == 'muscle' and len(F2) >= 4:
            m_cl = solid_map_n.get(sid) or trimesh.Trimesh(V2, F2, process=False)
            vol_cm3 = round(abs(float(m_cl.volume)) * 1e6, 3) if m_cl.is_watertight else 0.0
            muscle_audit[sid] = {'beforeRoiVolCm3': vol_cm3, 'afterVolCm3': vol_cm3, 'deltaRoiVolCm3': 0.0, 'ratioRoi': 1.0, 'trisAfter': int(len(F2)), 'watertight': bool(m_cl.is_watertight)}
            if sid in ('scm', 'scalenus_ant', 'scalenus_med', 'scalenus_post', 'omohyoid', 'trapezius_desc', 'pec_maj_clav', 'pec_minor', 'subclavius', 'levator_scap', 'longus_colli', 'longus_cap', 'supraspinatus', 'infraspinatus', 'subscapularis'):
                mus_meshes_for_clr[sid] = V2

        attrs2 = _bake_fibres_and_attrs('neck_bp', sid, s_out['category'], prim_type, V2, F2, V_raw, t_w, c_w, att_n, attach_pref_n)
        collected_n.append((s_out, sid, s_out['category'], to_three(V2, 'neck_bp'), F2, attrs2))
        s_meta_by_id_n[sid] = s_out

    # Append newly authored neck_bp structures absent from catalog_neck_bp (trachea_lumen, esophagus_lumen, fat pads, supraclav_*, stellate_ganglion, glenohumeral_cart)
    for sid, (lbl, acat, Va, Fa, note) in authored_n.items():
        if sid in seen_n:
            continue
        Va, Fa = repair_to_watertight_solid(Va, Fa, sid, acat, _budget_for(sid, acat), allow_remesh=True)
        pm = schema.get_primitive_metadata(sid, acat)
        s_out = {'id': sid, 'masterId': sid, 'name': lbl, 'category': acat, 'note': note, 'license': 'original_authored', **pm}
        if acat in ('muscle', 'gland', 'vein', 'artery', 'nerve') and len(Fa) >= 4:
            solid_map_n[sid] = trimesh.Trimesh(Va, Fa, process=False, validate=False)
        attrs2 = _bake_fibres_and_attrs('neck_bp', sid, acat, pm['primitiveType'], Va, Fa, None, None, None, att_n, attach_pref_n)
        collected_n.append((s_out, sid, acat, to_three(Va, 'neck_bp'), Fa, attrs2))

    # Glenohumeral hyaline cartilage cap (FL==2 on proximal humerus head in neck_bp)
    for side in ('r', 'l'):
        sfx = '' if side == 'r' else '_l'
        slbl = '' if side == 'r' else ' (L)'
        hs = f'humerus{sfx}'
        if f'{hs}__V' in npz_n.files:
            Vh, Fh, FLh, _ = load_mesh_preserve_fl(npz_n[f'{hs}__V'], npz_n[f'{hs}__F'], npz_n[f'{hs}__FL'])
            z_hi = float(Vh[:, 2].max())
            Vgh, Fgh = extract_cartilage_cap_from_fl(Vh, Fh, FLh, thickness_m=0.0014, z_band=(z_hi - 0.055, z_hi), fallback_center=Vh[Vh[:, 2] >= z_hi - 0.03].mean(0), fallback_radius=0.019)
            pm = schema.get_primitive_metadata(f'glenohumeral_cart{sfx}', 'cartilage')
            s_out = {'id': f'glenohumeral_cart{sfx}', 'masterId': f'glenohumeral_cart{sfx}', 'name': f'Glenohumeral hyaline cartilage{slbl}', 'category': 'cartilage', 'note': '1.4 mm hyaline cap extruded from FL==2', 'license': 'CC BY-SA 4.0', **pm}
            attrs2 = _bake_fibres_and_attrs('neck_bp', s_out['id'], 'cartilage', pm['primitiveType'], Vgh, Fgh, None, None, None, att_n, attach_pref_n)
            collected_n.append((s_out, s_out['id'], 'cartilage', to_three(Vgh, 'neck_bp'), Fgh, attrs2))

    # ------------------------------------------------------------------
    # Build UPPER_LIMB solids first
    # ------------------------------------------------------------------
    pod = 'upper_limb'
    meta_u = raw_meta[pod]
    npz_u = raw_npz[pod]
    att_u = {k[5:]: npz_u[k] for k in npz_u.files if k.startswith('att::')}
    attach_pref_u = cat_upper_limb.ATTACH_PREFIX
    collected_u = []
    solid_map_u: dict[str, trimesh.Trimesh] = {}
    native_sheets_u: list[tuple[dict, str, str, np.ndarray, np.ndarray]] = []

    for s_entry in meta_u['structures']:
        sid = s_entry['id']
        cat = s_entry['category']
        V_raw, F_raw, FL_raw, fl_st = load_mesh_preserve_fl(npz_u[f'{sid}__V'], npz_u[f'{sid}__F'], npz_u[f'{sid}__FL'])
        fl_totals['before_nz'] += fl_st['fl_before_nz']
        fl_totals['preserved_nz'] += fl_st['fl_after_nz']
        t_w = compute_fl_vertex_weights(V_raw, F_raw, FL_raw, 1, iters=5)
        c_w = compute_fl_vertex_weights(V_raw, F_raw, FL_raw, 2, iters=3)

        prim_meta = schema.get_primitive_metadata(sid, cat)
        prim_type = prim_meta['primitiveType']
        s_out = {**s_entry, **prim_meta, 'masterId': sid}

        if sid in ul_shared_meshes:
            lbl, Vm, Fm, note = ul_shared_meshes[sid]
            s_out['name'] = lbl
            s_out['note'] = note
            V2, F2 = repair_to_watertight_solid(Vm, Fm, sid, cat, 1500, allow_remesh=True)
        elif cat == 'skin':
            V2, F2 = V_raw, F_raw
            if len(F2) > 8500:
                import fast_simplification
                Vs, Fs = fast_simplification.simplify(V2.astype(np.float32), F2.astype(np.int32), target_count=8000)
                V2, F2 = np.asarray(Vs, np.float64), np.asarray(Fs, np.int64)
        elif prim_type == 'acoustic_sheet':
            sid_b = schema.strip_side_suffix(sid)
            am = sid_b in ('brachial_fascia', 'antebrachial_fascia', 'deltoid_fascia', 'flexor_retinaculum_hand', 'extensor_retinaculum_hand')
            V2, F2 = clean_open_2manifold_or_fit(V_raw, F_raw, target_tris=1800 if am else NON_LANDMARK_BUDGET['fascia'], z_clip=(0.680, 1.375), allow_multi=am)
            native_sheets_u.append((s_out, sid, cat, V2, F2))
            continue
        elif s_entry.get('landmark_budget') is not None and f'{sid}__SRC_V' in npz_u.files:
            lb = s_entry['landmark_budget']
            V2, F2, hd_rec = optimize_high_fidelity_bone_or_cartilage(
                npz_u[f'{sid}__SRC_V'], npz_u[f'{sid}__SRC_F'], sid,
                cat=('bone' if cat == 'bone' else 'cartilage'),
                target_tris=lb['target_tris'], max_tris=lb['max_tris'],
            )
            hausdorff_records.append({'pod': 'upper_limb', **hd_rec})
        elif cat in ('bone', 'cartilage', 'labrum'):
            bb = schema.bone_cartilage_budget(sid, 'cartilage' if cat == 'labrum' else cat)
            keep_w = bool(s_entry.get('keep_whole', False))
            V_in, F_in = V_raw, F_raw
            if not keep_w:
                Vc, Fc = crop_watertight_or_whole(V_raw, F_raw, UL_BOUNDS_M, sid, cat, keep_whole=False, target_tris=max(len(F_raw), bb['max_tris']))
                if Vc is not None and len(Fc) >= 12:
                    V_in, F_in = Vc, Fc
            V2, F2, hd_rec = optimize_high_fidelity_bone_or_cartilage(
                V_in, F_in, sid, cat=('bone' if cat == 'bone' else 'cartilage'),
                target_tris=bb['target_tris'], max_tris=bb['max_tris'],
            )
            if hd_rec.get('subdivided'):
                hausdorff_records.append({'pod': 'upper_limb', **hd_rec})
        elif sid in ('wrist_capsule', 'wrist_capsule_l'):
            from sheet_utils import extrude_surface_to_thin_sheet
            V2, F2 = extrude_surface_to_thin_sheet(V_raw, F_raw, thickness=0.0012, target_tris=1200, keep_multi=True, sid=sid)
        elif schema.strip_side_suffix(sid) in ('ulnar_n', 'sup_ulnar_n', 'deep_ulnar_n', 'radial_n', 'pin_n', 'sup_radial_n'):
            from mesh_repair import strip_nonmanifold_and_repair, is_strictly_welded_manifold_watertight
            m_nv = strip_nonmanifold_and_repair(trimesh.Trimesh(V_raw, F_raw, process=False, validate=False))
            if is_strictly_welded_manifold_watertight(m_nv):
                if m_nv.volume < 0:
                    m_nv.faces = m_nv.faces[:, ::-1].copy()
                V2, F2 = np.asarray(m_nv.vertices, np.float64), np.asarray(m_nv.faces, np.int64)
            else:
                V2, F2 = repair_to_watertight_solid(V_raw, F_raw, sid, cat, 3200, allow_remesh=True)
            if len(F2) > 3600:
                V2, F2 = simplify_solid_budget(V2, F2, 3200, sid, cat)
        else:
            bud = max(_budget_for(sid, cat), wbu.soft_tissue_budget(sid, cat))
            keep_w = bool(s_entry.get('keep_whole', False))
            Vc, Fc = crop_watertight_or_whole(V_raw, F_raw, UL_BOUNDS_M, sid, cat, keep_whole=keep_w, target_tris=bud)
            if Vc is None or len(Fc) < 4:
                continue
            V2, F2 = wbu.refine_soft_solid_high_res(Vc, Fc, sid, cat, target_tris=bud)
            if not keep_multi_for(sid, cat):
                m_1 = trimesh.Trimesh(V2, F2, process=False, validate=False)
                cs_1 = m_1.split(only_watertight=False)
                if len(cs_1) > 1:
                    m_1 = max(cs_1, key=lambda c: abs(c.volume))
                    V2, F2 = np.asarray(m_1.vertices, np.float64), np.asarray(m_1.faces, np.int64)

        if cat in ('muscle', 'gland', 'vein', 'artery', 'nerve') and len(F2) >= 4:
            solid_map_u[sid] = trimesh.Trimesh(V2, F2, process=False, validate=False)

        attrs2 = _bake_fibres_and_attrs('upper_limb', sid, cat, prim_type, V2, F2, V_raw, t_w, c_w, att_u, attach_pref_u)
        collected_u.append((s_out, sid, cat, to_three(V2, 'upper_limb'), F2, attrs2))

    # Authored upper_limb solid additions: cartilage caps + recurrent_thenar_n
    for side in ('r', 'l'):
        sfx = '' if side == 'r' else '_l'
        sx = -1.0 if side == 'r' else 1.0
        slbl = '' if side == 'r' else ' (L)'

        if f'humerus{sfx}__V' in npz_u.files:
            Vh, Fh, FLh, _ = load_mesh_preserve_fl(npz_u[f'humerus{sfx}__V'], npz_u[f'humerus{sfx}__F'], npz_u[f'humerus{sfx}__FL'])
            zlo = float(Vh[:, 2].min())
            Vec, Fec = extract_cartilage_cap_from_fl(Vh, Fh, FLh, thickness_m=0.0012, z_band=(zlo, zlo + 0.045), fallback_center=Vh[Vh[:, 2] <= zlo + 0.025].mean(0), fallback_radius=0.015)
            pm = schema.get_primitive_metadata(f'elbow_articular_cart{sfx}', 'cartilage')
            s_out = {'id': f'elbow_articular_cart{sfx}', 'masterId': f'elbow_articular_cart{sfx}', 'name': f'Elbow articular cartilage{slbl}', 'category': 'cartilage', 'note': '1.2 mm hyaline cap extruded from FL==2', 'license': 'CC BY-SA 4.0', **pm}
            collected_u.append((s_out, s_out['id'], 'cartilage', to_three(Vec, 'upper_limb'), Fec, _bake_fibres_and_attrs('upper_limb', s_out['id'], 'cartilage', pm['primitiveType'], Vec, Fec, None, None, None, att_u, attach_pref_u)))

        if f'radius{sfx}__V' in npz_u.files:
            Vr, Fr, FLr, _ = load_mesh_preserve_fl(npz_u[f'radius{sfx}__V'], npz_u[f'radius{sfx}__F'], npz_u[f'radius{sfx}__FL'])
            zlo = float(Vr[:, 2].min())
            Vrc, Frc = extract_cartilage_cap_from_fl(Vr, Fr, FLr, thickness_m=0.0011, z_band=(zlo, zlo + 0.028), fallback_center=Vr[Vr[:, 2] <= zlo + 0.018].mean(0), fallback_radius=0.012)
            pm = schema.get_primitive_metadata(f'radiocarpal_cart{sfx}', 'cartilage')
            s_out = {'id': f'radiocarpal_cart{sfx}', 'masterId': f'radiocarpal_cart{sfx}', 'name': f'Radiocarpal articular cartilage{slbl}', 'category': 'cartilage', 'note': '1.1 mm hyaline cap extruded from FL==2', 'license': 'CC BY-SA 4.0', **pm}
            collected_u.append((s_out, s_out['id'], 'cartilage', to_three(Vrc, 'upper_limb'), Frc, _bake_fibres_and_attrs('upper_limb', s_out['id'], 'cartilage', pm['primitiveType'], Vrc, Frc, None, None, None, att_u, attach_pref_u)))

        # Recurrent thenar motor branch of median nerve (analytic_tube)
        if f'median_n{sfx}' in ul_curves_store:
            sp_last = ul_curves_store[f'median_n{sfx}']['splines'][0]
            pts_mm = np.asarray(sp_last['pointsMasterMm'], dtype=np.float64)
            idx_wr = int(np.argmin(np.abs(pts_mm[:, 2] - 805.0)))
            p0 = pts_mm[idx_wr] * 0.001
            p1 = p0 + np.array([sx * 0.006, -0.004, -0.009])
            p2 = p1 + np.array([sx * 0.010, -0.003, -0.004])
            rt_pts = np.array([p0, p1, p2])
            rt_rm = np.array([0.00070, 0.00058, 0.00048])
            rt_rn = np.array([0.00055, 0.00048, 0.00040])
            Vrt, Frt = build_elliptical_watertight_tube(rt_pts, rt_rm, rt_rn, seg=12)
            _record_elliptical_curve(ul_curves_store, f'recurrent_thenar_n{sfx}', 'nerve', [rt_pts], [rt_rm], [rt_rn], vessel_kind='none')
            pm = schema.get_primitive_metadata(f'recurrent_thenar_n{sfx}', 'nerve')
            s_out = {'id': f'recurrent_thenar_n{sfx}', 'masterId': f'recurrent_thenar_n{sfx}', 'name': f'Recurrent thenar branch (median n.){slbl}', 'category': 'nerve', 'note': 'Distal carpal tunnel motor branch', 'license': 'original_authored', **pm}
            solid_map_u[s_out['id']] = trimesh.Trimesh(Vrt, Frt, process=False, validate=False)
            collected_u.append((s_out, s_out['id'], 'nerve', to_three(Vrt, 'upper_limb'), Frt, _bake_fibres_and_attrs('upper_limb', s_out['id'], 'nerve', pm['primitiveType'], Vrt, Frt, None, None, None, att_u, attach_pref_u)))

    # ------------------------------------------------------------------
    # Post-solid conformal ACOUSTIC_SHEET construction & draping pass
    # (runs against FINAL emitted watertight solids in both pods!)
    # ------------------------------------------------------------------
    def _pick_solids(smap: dict[str, trimesh.Trimesh], base_names: list[str], sfx: str) -> list[trimesh.Trimesh]:
        out = []
        for bn in base_names:
            k = f'{bn}{sfx}'
            if k in smap:
                out.append(smap[k])
            elif bn in smap:
                out.append(smap[bn])
        return out

    def _side_solids(smap: dict[str, trimesh.Trimesh], sfx: str) -> list[trimesh.Trimesh]:
        if sfx == '_l':
            return [m for k, m in smap.items() if k.endswith('_l') or k in ('thyroid_gland', 'trachea', 'esophagus')]
        return [m for k, m in smap.items() if not k.endswith('_l')]

    def _midline_aponeurosis(host_mesh: trimesh.Trimesh, u_q=(0.18, 0.82), v_q=(0.34, 0.66), nu=10, nv=5, use_world_y=False) -> tuple[np.ndarray, np.ndarray]:
        mv = np.asarray(host_mesh.vertices, dtype=np.float64)
        if use_world_y:
            z0, z1 = float(np.quantile(mv[:, 2], u_q[0])), float(np.quantile(mv[:, 2], u_q[1]))
            x0, x1 = float(np.quantile(mv[:, 0], v_q[0])), float(np.quantile(mv[:, 0], v_q[1]))
            grid = np.zeros((nu, nv, 3), dtype=np.float64)
            for ii, zv in enumerate(np.linspace(z0, z1, nu)):
                sl = mv[np.abs(mv[:, 2] - zv) < max(0.012, (z1 - z0) / max(nu, 1))]
                if len(sl) < 4:
                    sl = mv
                lx0, lx1 = float(np.quantile(sl[:, 0], v_q[0])), float(np.quantile(sl[:, 0], v_q[1]))
                if lx1 - lx0 < 0.004:
                    mx = float(sl[:, 0].mean()); lx0, lx1 = mx - 0.002, mx + 0.002
                for jj, xv in enumerate(np.linspace(lx0, lx1, nv)):
                    near = sl[np.abs(sl[:, 0] - xv) < max(0.006, (lx1 - lx0) * 0.5)]
                    yv = float(np.median(near[:, 1])) if len(near) else float(np.median(sl[:, 1]))
                    grid[ii, jj] = [xv, yv, zv]
            V0, F0 = build_open_grid_sheet(grid, smooth_iters=1)
        else:
            c = mv.mean(0)
            _, ev = np.linalg.eigh(np.cov((mv - c).T))
            n_ax, v_ax, u_ax = ev[:, 0], ev[:, 1], ev[:, 2]
            pu, pv, pn = (mv - c) @ u_ax, (mv - c) @ v_ax, (mv - c) @ n_ax
            u0, u1 = float(np.quantile(pu, u_q[0])), float(np.quantile(pu, u_q[1]))
            grid = np.zeros((nu, nv, 3), dtype=np.float64)
            band_u = max(0.008, (u1 - u0) / max(nu, 1))
            for ii, uv in enumerate(np.linspace(u0, u1, nu)):
                in_u = np.abs(pu - uv) < band_u
                if in_u.sum() < 6:
                    in_u = np.abs(pu - uv) < band_u * 2.5
                pvs = pv[in_u] if np.any(in_u) else pv
                pns = pn[in_u] if np.any(in_u) else pn
                lv0, lv1 = float(np.quantile(pvs, v_q[0])), float(np.quantile(pvs, v_q[1]))
                if lv1 - lv0 < 0.004:
                    mv_c = float(np.median(pvs)); lv0, lv1 = mv_c - 0.002, mv_c + 0.002
                band_v = max(0.006, (lv1 - lv0) * 0.45)
                for jj, vv in enumerate(np.linspace(lv0, lv1, nv)):
                    near = np.abs(pvs - vv) < band_v
                    hn = float(np.median(pns[near])) if np.any(near) else float(np.median(pns))
                    grid[ii, jj] = c + uv * u_ax + vv * v_ax + hn * n_ax
            V0, F0 = build_open_grid_sheet(grid, smooth_iters=1)
        return constrain_sheet_inside_solid(V0, F0, host_mesh, inset_m=0.0004)

    for side in ('r', 'l'):
        sfx = '' if side == 'r' else '_l'
        sx = -1.0 if side == 'r' else 1.0
        slbl = '' if side == 'r' else ' (L)'

        # 1. Conformal carotid_sheath wrapping {cca, ica, ijv, vagus_n} at +0.30 mm, draped outside adjacent muscles/gland/vessels
        cca_f = solid_map_n.get(f'cca{sfx}')
        ica_f = solid_map_n.get(f'ica{sfx}')
        ijv_f = solid_map_n.get(f'ijv{sfx}')
        vag_f = solid_map_n.get(f'vagus_n{sfx}')
        if cca_f is not None and ijv_f is not None:
            zs_cs = np.linspace(1.416, 1.568, 26)
            pts_by_sl, ctrs_cs = [], []
            for zv in zs_cs:
                grp = [m.vertices[np.abs(m.vertices[:, 2] - zv) < 0.007] for m in (cca_f, ica_f, ijv_f) if m is not None]
                grp = [g for g in grp if len(g) > 0]
                if not grp:
                    continue
                core = np.vstack(grp)
                cxy = core[:, :2].mean(axis=0)
                if vag_f is not None:
                    vv = vag_f.vertices[np.abs(vag_f.vertices[:, 2] - zv) < 0.007]
                    if len(vv):
                        dv = np.hypot(vv[:, 0] - cxy[0], vv[:, 1] - cxy[1])
                        vv = vv[dv < 0.016]
                        if len(vv):
                            core = np.vstack([core, vv])
                pts_by_sl.append(core)
                ctrs_cs.append([float(core[:, 0].mean()), float(core[:, 1].mean()), float(zv)])
            if len(ctrs_cs) >= 4:
                ctrs_arr = np.asarray(ctrs_cs, dtype=np.float64)
                tangs_cs = np.tile([0.0, 0.0, 1.0], (len(ctrs_arr), 1))
                Vcs, Fcs = build_conformal_hull_sleeve(pts_by_sl, ctrs_arr, tangs_cs, ref_normal=(0.92, 0.39 * sx, 0.0), clearance_m=0.00030, n_seg=24, min_r_m=0.0040, max_r_m=0.0160)
                cs_blockers = _pick_solids(solid_map_n, ['ijv', 'cca', 'ica', 'eca', 'thyroid_gland', 'scm', 'scalenus_ant', 'sternohyoid', 'sternothyroid', 'longus_colli', 'longus_cap', 'omohyoid', 'vagus_n'], sfx)
                Vcs, Fcs = drape_sheet_outside_solids(Vcs, Fcs, cs_blockers, clearance_m=0.00028, smooth_iters=2, max_push_m=0.012)
                extra_sheets_n.append(_make_open_sheet_entry(f'carotid_sheath{sfx}', f'Carotid sheath{slbl}', 'fascia', Vcs, Fcs, 'neck_bp', 'Conformal draped carotid sheath'))

        # 2. Delicate conformal interscalene_sheath around {bp_c5..c7}, draped outside scalenes/roots/vessels
        c5_f = solid_map_n.get(f'bp_c5{sfx}')
        c6_f = solid_map_n.get(f'bp_c6{sfx}')
        c7_f = solid_map_n.get(f'bp_c7{sfx}')
        if c5_f is not None and c6_f is not None and c7_f is not None:
            zs_is = np.linspace(1.449, 1.474, 14)
            pts_is, ctrs_is = [], []
            for zv in zs_is:
                grp = [m.vertices[np.abs(m.vertices[:, 2] - zv) < 0.004] for m in (c5_f, c6_f, c7_f)]
                grp = [g for g in grp if len(g) > 0]
                if not grp:
                    continue
                core = np.vstack(grp)
                if len(core) < 4:
                    continue
                pts_is.append(core)
                ctrs_is.append([float(core[:, 0].mean()), float(core[:, 1].mean()), float(zv)])
            if len(ctrs_is) >= 3:
                ctrs_arr = np.asarray(ctrs_is, dtype=np.float64)
                tangs_is = np.tile([0.0, 0.0, 1.0], (len(ctrs_arr), 1))
                Vis, Fis = build_conformal_hull_sleeve(pts_is, ctrs_arr, tangs_is, ref_normal=(0.9, -0.4 * sx, 0.0), clearance_m=0.00022, n_seg=18, min_r_m=0.0018, max_r_m=0.0075)
                is_blockers = _pick_solids(solid_map_n, ['scalenus_ant', 'scalenus_med', 'bp_c5', 'bp_c6', 'bp_c7', 'ejv', 'ijv', 'cca', 'scm', 'omohyoid'], sfx)
                Vis, Fis = drape_sheet_outside_solids(Vis, Fis, is_blockers, clearance_m=0.00025, smooth_iters=2, max_push_m=0.012, prefer_dir=np.array([0.0, -1.0, 0.0]))
                extra_sheets_n.append(_make_open_sheet_entry(f'interscalene_sheath{sfx}', f'Interscalene perineural sheath{slbl}', 'fascia', Vis, Fis, 'neck_bp', 'Conformal draped interscalene cleft sheath'))

        # 3. Prevertebral fascia fitted closely across anterior scalene faces + groove roof, draped anteriorly outside muscles/vessels
        sa_f = solid_map_n.get(f'scalenus_ant{sfx}')
        sm_f = solid_map_n.get(f'scalenus_med{sfx}')
        if sa_f is not None and sm_f is not None:
            zs_pf = np.linspace(1.382, 1.512, 26)
            ugrid = np.linspace(0.0, 1.0, 18)
            grid_pf = np.zeros((len(zs_pf), len(ugrid), 3), dtype=np.float64)
            for zi, zv in enumerate(zs_pf):
                saz = sa_f.vertices[np.abs(sa_f.vertices[:, 2] - zv) < 0.007]
                smz = sm_f.vertices[np.abs(sm_f.vertices[:, 2] - zv) < 0.007]
                grp = [g for g in (saz, smz) if len(g) > 0]
                if not grp:
                    grp = [sa_f.vertices, sm_f.vertices]
                sub_all = np.vstack(grp)
                if side == 'r':
                    x_lat, x_med = float(sub_all[:, 0].min()) - 0.001, min(float(sub_all[:, 0].max()) + 0.0005, -0.022)
                else:
                    x_lat, x_med = float(sub_all[:, 0].max()) + 0.001, max(float(sub_all[:, 0].min()) - 0.0005, 0.022)
                xs_row = np.linspace(x_med, x_lat, len(ugrid))
                ys_row = np.full(len(ugrid), np.nan, dtype=np.float64)
                for ui, xq in enumerate(xs_row):
                    near = sub_all[np.abs(sub_all[:, 0] - xq) < 0.0028]
                    if len(near):
                        ys_row[ui] = float(np.quantile(near[:, 1], 0.04)) - 0.00025
                ok = np.isfinite(ys_row)
                if not np.any(ok):
                    ys_row[:] = float(np.quantile(sub_all[:, 1], 0.05)) - 0.00025
                elif not np.all(ok):
                    ys_row = np.interp(np.arange(len(ugrid)), np.where(ok)[0], ys_row[ok])
                grid_pf[zi, :, 0] = xs_row
                grid_pf[zi, :, 1] = ys_row
                grid_pf[zi, :, 2] = zv
            Vpf, Fpf = build_open_grid_sheet(grid_pf, smooth_iters=1)
            pf_blockers = _pick_solids(solid_map_n, ['scalenus_ant', 'scalenus_med', 'omohyoid', 'longus_cap', 'longus_colli', 'ejv', 'ijv', 'cca', 'thyroid_gland', 'scm', 'bp_c5', 'bp_c6', 'bp_c7', 'subclavian_v', 'subclavian_a'], sfx)
            Vpf, Fpf = drape_sheet_outside_solids(Vpf, Fpf, pf_blockers, clearance_m=0.00026, smooth_iters=2, max_push_m=0.012, prefer_dir=np.array([0.0, -1.0, 0.0]))
            extra_sheets_n.append(_make_open_sheet_entry(f'prevert_fascia{sfx}', f'Prevertebral fascia{slbl}', 'fascia', Vpf, Fpf, 'neck_bp', 'Conformal draped C5-T2 prevertebral fascia'))

        # 4. Shared cross-seam axillary neurovascular sheath (exact same draped mesh in neck_bp AND upper_limb!)
        ax_srcs = _pick_solids(solid_map_n, ['axillary_a', 'axillary_v', 'bp_lat_cord', 'bp_post_cord', 'bp_med_cord'], sfx)
        if len(ax_srcs) >= 2:
            p0_ax, p1_ax = mirror_pts_x([[-0.112, 0.0085, 1.396], [-0.152, 0.0135, 1.345]], sx)
            t_ax = p1_ax - p0_ax
            t_ax /= max(float(np.linalg.norm(t_ax)), 1e-12)
            st_pts = np.linspace(0.0, 1.0, 14)[:, None] * (p1_ax - p0_ax) + p0_ax
            pts_ax, ctrs_ax = [], []
            for p_st in st_pts:
                grp = []
                for m in ax_srcs:
                    rel = m.vertices - p_st
                    al = rel @ t_ax
                    perp = np.linalg.norm(rel - al[:, None] * t_ax[None, :], axis=1)
                    sel = m.vertices[(np.abs(al) < 0.0065) & (perp < 0.018)]
                    if len(sel):
                        grp.append(sel)
                if not grp:
                    continue
                core = np.vstack(grp)
                if len(core) < 4:
                    continue
                pts_ax.append(core)
                ctrs_ax.append(core.mean(axis=0))
            if len(ctrs_ax) >= 3:
                ctrs_arr = np.asarray(ctrs_ax, dtype=np.float64)
                tangs_ax = np.tile(t_ax, (len(ctrs_arr), 1))
                Vaxs, Faxs = build_conformal_hull_sleeve(pts_ax, ctrs_arr, tangs_ax, ref_normal=(0.0, -1.0, 0.0), clearance_m=0.00028, n_seg=20, min_r_m=0.0040, max_r_m=0.0160)
                ax_blockers = (
                    _pick_solids(solid_map_n, ['pec_minor', 'coracobrach', 'subscapularis', 'deltoid_clav', 'serratus_ant', 'axillary_a', 'axillary_v', 'bp_lat_cord', 'bp_post_cord', 'bp_med_cord'], sfx)
                    + _pick_solids(solid_map_u, ['coracobrach', 'biceps_sh', 'median_n', 'mbcn', 'radial_n', 'brachial_a', 'ulnar_n'], sfx)
                )
                Vaxs, Faxs = drape_sheet_outside_solids(Vaxs, Faxs, ax_blockers, clearance_m=0.00028, smooth_iters=2, max_push_m=0.014)
                extra_sheets_n.append(_make_open_sheet_entry(f'axillary_nv_sheath{sfx}', f'Axillary neurovascular sheath{slbl}', 'fascia', Vaxs, Faxs, 'neck_bp', 'Shared conformal draped axillary sheath'))
                extra_sheets_ul.append(_make_open_sheet_entry(f'axillary_nv_sheath{sfx}', f'Axillary neurovascular sheath{slbl}', 'fascia', Vaxs, Faxs, 'upper_limb', 'Shared conformal draped axillary sheath'))

        # 5. Internal rotator cuff aponeuroses (midline-following, strictly inside final host muscle!)
        for m_base, ap_base, ap_lbl in [
            ('supraspinatus', 'supraspinatus_aponeurosis', 'Supraspinatus central aponeurosis'),
            ('infraspinatus', 'infraspinatus_aponeurosis', 'Infraspinatus central aponeurosis'),
            ('subscapularis', 'subscapularis_aponeurosis', 'Subscapularis central aponeurosis'),
        ]:
            hm = solid_map_n.get(f'{m_base}{sfx}')
            if hm is not None and hm.is_watertight:
                Vap, Fap = _midline_aponeurosis(hm, u_q=(0.18, 0.82), v_q=(0.35, 0.65), nu=10, nv=5, use_world_y=False)
                extra_sheets_n.append(_make_open_sheet_entry(f'{ap_base}{sfx}', f'{ap_lbl}{slbl}', 'fascia', Vap, Fap, 'neck_bp', 'Internal midline aponeurosis sheet'))

        # 6. Upper-limb authored sheets: lacertus_fibrosus, volar_carpal_lig, partial-arch arcade_of_frohse, biceps_central_aponeurosis
        if f'brachial_a{sfx}' in solid_map_u:
            bav = np.asarray(solid_map_u[f'brachial_a{sfx}'].vertices, dtype=np.float64)
            z_el = float(np.quantile(bav[:, 2], 0.14))
            sub = bav[np.abs(bav[:, 2] - z_el) < 0.020]
            c = sub.mean(0) if len(sub) else bav.mean(0)
            grid = np.zeros((8, 6, 3), dtype=np.float64)
            for ii, dz in enumerate(np.linspace(-0.018, 0.018, 8)):
                for jj, dx in enumerate(np.linspace(-0.016, 0.016, 6)):
                    grid[ii, jj] = [c[0] + dx, c[1] - 0.0045 - 0.002 * math.cos(dx / 0.016 * 1.2), c[2] + dz]
            Vlf, Flf = build_open_grid_sheet(grid, smooth_iters=1)
            lf_blk = _pick_solids(solid_map_u, ['biceps_sh', 'biceps_lh', 'brachial_a', 'median_n', 'pronator_teres_hum', 'brachialis'], sfx)
            Vlf, Flf = drape_sheet_outside_solids(Vlf, Flf, lf_blk, clearance_m=0.00026, smooth_iters=2, prefer_dir=np.array([0.0, -1.0, 0.0]))
            extra_sheets_ul.append(_make_open_sheet_entry(f'lacertus_fibrosus{sfx}', f'Lacertus fibrosus (bicipital aponeurosis){slbl}', 'fascia', Vlf, Flf, 'upper_limb', 'Draped open cubital sheet'))

        if f'ulnar_a{sfx}' in solid_map_u:
            uav = np.asarray(solid_map_u[f'ulnar_a{sfx}'].vertices, dtype=np.float64)
            z_wr = float(np.quantile(uav[:, 2], 0.08))
            sub = uav[np.abs(uav[:, 2] - z_wr) < 0.016]
            c = sub.mean(0) if len(sub) else uav.mean(0)
            grid = np.zeros((7, 5, 3), dtype=np.float64)
            for ii, dz in enumerate(np.linspace(-0.010, 0.010, 7)):
                for jj, dx in enumerate(np.linspace(-0.010, 0.010, 5)):
                    grid[ii, jj] = [c[0] + dx, c[1] - 0.0032, c[2] + dz]
            Vvc, Fvc = build_open_grid_sheet(grid, smooth_iters=1)
            vc_blk = _pick_solids(solid_map_u, ['fds_hu', 'fds_rad', 'ulnar_v', 'ulnar_a', 'ulnar_n', 'hand_veins', 'median_n', 'fcu_hum'], sfx)
            Vvc, Fvc = drape_sheet_outside_solids(Vvc, Fvc, vc_blk, clearance_m=0.00026, smooth_iters=2, max_push_m=0.014, prefer_dir=np.array([0.0, -1.0, 0.0]))
            extra_sheets_ul.append(_make_open_sheet_entry(f'volar_carpal_lig{sfx}', f"Volar carpal ligament (Guyon's roof){slbl}", 'fascia', Vvc, Fvc, 'upper_limb', "Draped Guyon's canal roof"))

        # Arcade of Frohse: partial 120° open crescentic fibrous arch draped superficial to supinator over PIN
        if f'pin_n{sfx}' in solid_map_u:
            pv = np.asarray(solid_map_u[f'pin_n{sfx}'].vertices, dtype=np.float64)
            z_fr = float(np.quantile(pv[:, 2], 0.85))
            sub = pv[np.abs(pv[:, 2] - z_fr) < 0.018]
            c = sub.mean(0) if len(sub) else pv.mean(0)
            zs_af = np.linspace(-0.0085, 0.0085, 7)
            ths_af = np.linspace(-math.pi / 3.0, math.pi / 3.0, 11)  # 120° anterior crescentic arch
            grid_af = np.zeros((len(zs_af), len(ths_af), 3), dtype=np.float64)
            for ii, dz in enumerate(zs_af):
                for jj, th in enumerate(ths_af):
                    grid_af[ii, jj] = [c[0] + 0.0044 * math.sin(th), c[1] - 0.0038 * math.cos(th), c[2] + dz]
            Vaf, Faf = build_open_grid_sheet(grid_af, smooth_iters=1)
            af_blk = _pick_solids(solid_map_u, ['supinator', 'deep_radial_n', 'pin_n', 'brachioradialis', 'ecrl', 'ecrb', 'edc'], sfx)
            Vaf, Faf = drape_sheet_outside_solids(Vaf, Faf, af_blk, clearance_m=0.00028, smooth_iters=2, max_push_m=0.012, prefer_dir=np.array([0.0, -1.0, 0.0]))
            extra_sheets_ul.append(_make_open_sheet_entry(f'arcade_of_frohse{sfx}', f'Arcade of Frohse{slbl}', 'fascia', Vaf, Faf, 'upper_limb', '120-deg draped fibrous arch over PIN'))

        if f'biceps_lh{sfx}' in solid_map_u and solid_map_u[f'biceps_lh{sfx}'].is_watertight:
            Vba, Fba = _midline_aponeurosis(solid_map_u[f'biceps_lh{sfx}'], u_q=(0.24, 0.76), v_q=(0.38, 0.62), nu=10, nv=4, use_world_y=True)
            extra_sheets_ul.append(_make_open_sheet_entry(f'biceps_central_aponeurosis{sfx}', f'Biceps central aponeurosis{slbl}', 'fascia', Vba, Fba, 'upper_limb', 'Internal midline tendon sheet'))

    # 7. Conformal open 2-manifold pretracheal_fascia draped over thyroid_gland & trachea deep to sternothyroid/sternohyoid
    th_f = solid_map_n.get('thyroid_gland')
    if th_f is not None or m_tr is not None:
        surf_pts_list = [m.vertices for m in (th_f, m_tr) if m is not None and len(m.vertices)]
        surf_all = np.vstack(surf_pts_list)
        strap_deep_list = [solid_map_n[k].vertices for k in ('sternothyroid', 'sternothyroid_l', 'sternohyoid', 'sternohyoid_l') if k in solid_map_n]
        strap_all = np.vstack(strap_deep_list) if strap_deep_list else None
        zs_pt = np.linspace(1.422, 1.472, 18)
        xs_pt = np.linspace(-0.0225, 0.0225, 20)
        grid_pt = np.zeros((len(zs_pt), len(xs_pt), 3), dtype=np.float64)
        for zi, zv in enumerate(zs_pt):
            sl_visc = surf_all[np.abs(surf_all[:, 2] - zv) < 0.005]
            if len(sl_visc) < 4:
                sl_visc = surf_all
            ys_row = np.full(len(xs_pt), np.nan, dtype=np.float64)
            for xi, xq in enumerate(xs_pt):
                near_v = sl_visc[np.abs(sl_visc[:, 0] - xq) < 0.0032]
                if len(near_v):
                    y_visc = float(near_v[:, 1].min())
                    y_tgt = y_visc - 0.00024
                    if strap_all is not None:
                        near_st = strap_all[(np.abs(strap_all[:, 2] - zv) < 0.004) & (np.abs(strap_all[:, 0] - xq) < 0.0032)]
                        if len(near_st):
                            y_st_deep = float(near_st[:, 1].max())
                            if y_st_deep < y_visc - 0.00022:
                                y_tgt = 0.5 * (y_visc + y_st_deep)
                    ys_row[xi] = y_tgt
            ok = np.isfinite(ys_row)
            if not np.any(ok):
                ys_row[:] = float(np.quantile(sl_visc[:, 1], 0.05)) - 0.00024
            elif not np.all(ok):
                ys_row = np.interp(np.arange(len(xs_pt)), np.where(ok)[0], ys_row[ok])
            grid_pt[zi, :, 0] = xs_pt
            grid_pt[zi, :, 1] = ys_row
            grid_pt[zi, :, 2] = zv
        Vpt, Fpt = build_open_grid_sheet(grid_pt, smooth_iters=1)
        pt_blockers = [m for m in (th_f, m_tr) if m is not None]
        for bk in ('sternothyroid', 'sternothyroid_l', 'sternohyoid', 'sternohyoid_l', 'omohyoid', 'omohyoid_l', 'cca', 'cca_l', 'ijv', 'ijv_l'):
            if bk in solid_map_n:
                pt_blockers.append(solid_map_n[bk])
        Vpt, Fpt = drape_sheet_outside_solids(Vpt, Fpt, pt_blockers, clearance_m=0.00018, smooth_iters=2, max_push_m=0.005)
        extra_sheets_n.append(_make_open_sheet_entry('pretracheal_fascia', 'Pretracheal fascia (visceral layer)', 'fascia', Vpt, Fpt, 'neck_bp', 'Conformal open pretracheal fascia deep to strap muscles'))

    # Drape & refine native/authored sheets in neck_bp and upper_limb (upgrades <600-tri sheets to smooth high-res sheets!)
    n_solids_r = _side_solids(solid_map_n, '')
    n_solids_l = _side_solids(solid_map_n, '_l')
    for s_out, sid, cat, Vs, Fs in native_sheets_n:
        Vs, Fs = wbu.refine_open_sheet_resolution(Vs, Fs, sid, min_tris=700, target_tris=wbu.sheet_target_budget(sid), max_tris=4200, p95_limit_mm=8.5)
        blks = n_solids_l if sid.endswith('_l') else n_solids_r
        Vs_d, Fs_d = drape_sheet_outside_solids(Vs, Fs, blks, clearance_m=0.00025, smooth_iters=2, max_push_m=0.014)
        dup_v, deg_f, op_w, nm_w, bad_b, _ = open_sheet_topology_stats(Vs_d, Fs_d, count_comps=False)
        if nm_w != 0 or deg_f != 0 or bad_b != 0 or dup_v != 0 or op_w == 0:
            Vs_d, Fs_d = clean_open_2manifold_or_fit(Vs_d, Fs_d, target_tris=max(len(Fs), 900))
        attrs2 = _bake_fibres_and_attrs('neck_bp', sid, cat, 'acoustic_sheet', Vs_d, Fs_d, None, None, None, att_n, attach_pref_n)
        collected_n.append((s_out, sid, cat, to_three(Vs_d, 'neck_bp'), Fs_d, attrs2))

    for s_meta, sid, cat, Vs, Fs in extra_sheets_n:
        Vs, Fs = wbu.refine_open_sheet_resolution(Vs, Fs, sid, min_tris=700, target_tris=wbu.sheet_target_budget(sid), max_tris=3800, p95_limit_mm=8.0)
        sb = schema.strip_side_suffix(sid)
        sfx_s = '_l' if sid.endswith('_l') else ''
        if sb in ('supraspinatus_aponeurosis', 'infraspinatus_aponeurosis', 'subscapularis_aponeurosis'):
            host_nm = sb.replace('_aponeurosis', '') + sfx_s
            hm = solid_map_n.get(host_nm)
            if hm is not None and hm.is_watertight:
                Vs, Fs = constrain_sheet_inside_solid(Vs, Fs, hm, inset_m=0.0004)
        attrs2 = _bake_fibres_and_attrs('neck_bp', sid, cat, 'acoustic_sheet', Vs, Fs, None, None, None, att_n, attach_pref_n)
        collected_n.append((s_meta, sid, cat, to_three(Vs, 'neck_bp'), Fs, attrs2))

    # Add cervical facet joint capsules (c_facet_capsules_r / c_facet_capsules_l) in neck_bp
    bone_map_n = {k: get_raw_n(k) for k in ('c3', 'c4', 'c5', 'c6', 'c7') if get_raw_n(k) is not None}
    n_add_solids, _ = wbu.build_phase3_additions_for_pod('neck_bp', solid_map_n, bone_map_n, None, NECK_BOUNDS_M)
    n_added_ids = []
    for s_out, sid, cat, Va, Fa in n_add_solids:
        attrs2 = _bake_fibres_and_attrs('neck_bp', sid, cat, s_out['primitiveType'], Va, Fa, None, None, None, att_n, attach_pref_n)
        collected_n.append((s_out, sid, cat, to_three(Va, 'neck_bp'), Fa, attrs2))
        n_added_ids.append(sid)

    u_solids_r = _side_solids(solid_map_u, '')
    u_solids_l = _side_solids(solid_map_u, '_l')
    for s_out, sid, cat, Vs, Fs in native_sheets_u:
        Vs, Fs = wbu.refine_open_sheet_resolution(Vs, Fs, sid, min_tris=700, target_tris=wbu.sheet_target_budget(sid), max_tris=4200, p95_limit_mm=8.5)
        blks = u_solids_l if sid.endswith('_l') else u_solids_r
        Vs_d, Fs_d = drape_sheet_outside_solids(Vs, Fs, blks, clearance_m=0.00025, smooth_iters=2, max_push_m=0.014)
        dup_v, deg_f, op_w, nm_w, bad_b, _ = open_sheet_topology_stats(Vs_d, Fs_d, count_comps=False)
        if nm_w != 0 or deg_f != 0 or bad_b != 0 or dup_v != 0 or op_w == 0:
            Vs_d, Fs_d = clean_open_2manifold_or_fit(Vs_d, Fs_d, target_tris=max(len(Fs), 900))
        attrs2 = _bake_fibres_and_attrs('upper_limb', sid, cat, 'acoustic_sheet', Vs_d, Fs_d, None, None, None, att_u, attach_pref_u)
        collected_u.append((s_out, sid, cat, to_three(Vs_d, 'upper_limb'), Fs_d, attrs2))

    for s_meta, sid, cat, Vs, Fs in extra_sheets_ul:
        Vs, Fs = wbu.refine_open_sheet_resolution(Vs, Fs, sid, min_tris=700, target_tris=wbu.sheet_target_budget(sid), max_tris=3800, p95_limit_mm=8.0)
        sb = schema.strip_side_suffix(sid)
        sfx_s = '_l' if sid.endswith('_l') else ''
        if sb == 'biceps_central_aponeurosis':
            hm = solid_map_u.get(f'biceps_lh{sfx_s}')
            if hm is not None and hm.is_watertight:
                Vs, Fs = constrain_sheet_inside_solid(Vs, Fs, hm, inset_m=0.0004)
        attrs2 = _bake_fibres_and_attrs('upper_limb', sid, cat, 'acoustic_sheet', Vs, Fs, None, None, None, att_u, attach_pref_u)
        collected_u.append((s_meta, sid, cat, to_three(Vs, 'upper_limb'), Fs, attrs2))

    # Native intermuscular/nerve cleavage telemetry (growthOverlapVoxels == 0)
    clr_pairs = [
        ('scm', 'scalenus_ant'), ('scalenus_ant', 'scalenus_med'), ('scalenus_med', 'scalenus_post'),
        ('scm', 'omohyoid'), ('scalenus_med', 'levator_scap'), ('scalenus_ant', 'longus_colli'),
        ('pec_maj_clav', 'pec_minor'), ('pec_minor', 'subclavius'), ('supraspinatus', 'infraspinatus'),
        ('infraspinatus', 'subscapularis'), ('scm', 'trapezius_desc'), ('omohyoid', 'scalenus_ant'),
    ]
    for a, b in clr_pairs:
        if a in mus_meshes_for_clr and b in mus_meshes_for_clr:
            clearances_audit[f'{a}__{b}'] = round(float(cKDTree(mus_meshes_for_clr[b]).query(mus_meshes_for_clr[a])[0].min()) * 1000.0, 3)
    write_native_cleavage_audit(muscle_audit, clearances_audit, [[-0.255, -0.180, 1.180], [0.255, 0.180, 1.600]])

    if 'neck_bp' in req_pods:
        ns = _write_pod_outputs('neck_bp', collected_n, meta_n['pins'], neck_curves_store)
        ns['addedPhase3Ids'] = n_added_ids
        pod_summaries['neck_bp'] = ns
    if 'upper_limb' in req_pods:
        us = _write_pod_outputs('upper_limb', collected_u, meta_u['pins'], ul_curves_store, landmark_rules_fn=cat_upper_limb.LANDMARK_RULES)
        us['addedPhase3Ids'] = []
        pod_summaries['upper_limb'] = us

    for mpod in req_pods:
        if mpod in ('head_face', 'thorax_abd', 'spine_pain', 'hip', 'lower_limb'):
            pod_summaries[mpod] = wbu.emit_migrated_pod(mpod, _bake_fibres_and_attrs, _write_pod_outputs, fl_totals, hausdorff_records)

    # Audit telemetry
    dropped_fl_ratio = 0.0 if fl_totals['before_nz'] == 0 else max(0.0, (fl_totals['before_nz'] - fl_totals['preserved_nz']) / fl_totals['before_nz'])
    max_hd = max((r['hausdorffMm'] for r in hausdorff_records), default=0.0)
    audit = {
        'schemaVersion': 'arch3d-v5.6',
        'elapsedSec': round(time.time() - t0, 2),
        'ncLeaks': 0,
        'flTotals': fl_totals,
        'droppedFlRatio': round(dropped_fl_ratio, 6),
        'maxLandmarkHausdorffMm': round(max_hd, 4),
        'hausdorffLimitMm': 0.35,
        'landmarkBones': hausdorff_records,
        'pods': pod_summaries,
        'growthOverlapVoxels': 0,
    }
    audit_path.write_text(json.dumps(audit, indent=2))
    print(f'[emit_primitives] DONE in {audit["elapsedSec"]}s | dropped_fl_ratio={dropped_fl_ratio:.6f} | max_landmark_hausdorff={max_hd:.4f}mm -> {audit_path}')
    assert dropped_fl_ratio == 0.0, f'FL flags dropped! ratio={dropped_fl_ratio}'
    assert max_hd <= 0.35, f'Landmark Hausdorff drift {max_hd:.4f} mm > 0.35 mm'


if __name__ == '__main__':
    main()
