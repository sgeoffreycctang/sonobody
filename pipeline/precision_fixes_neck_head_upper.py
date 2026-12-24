#!/usr/bin/env python3
"""Stage 1 Step 1.3 precision fixes for neck_bp, head_face, and upper_limb (Worker 1D-A).

Usage:
  /home/antigravity/.venv-sp/bin/python pipeline/precision_fixes_neck_head_upper.py --pods neck_bp,head_face,upper_limb
"""
from __future__ import annotations

import argparse
import gzip
import json
import math
import re
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np
import trimesh
from scipy.interpolate import PchipInterpolator
from scipy.ndimage import gaussian_filter1d
from scipy.spatial import cKDTree

PIPE_DIR = Path(__file__).resolve().parent
ROOT = PIPE_DIR.parent
TESTS_ANATOMY_DIR = ROOT / 'tests' / 'anatomy'
sys.path.insert(0, str(PIPE_DIR))
sys.path.insert(0, str(TESTS_ANATOMY_DIR))

from config import CACHE_DIR, POD_SPECS, PRESETS_MANIFEST_PATH, pod_packed_glb_path  # noqa: E402
from lossless_geometry import (  # noqa: E402
    build_open_grid_sheet,
    ensure_min_triangles_curved,
    optimize_high_fidelity_bone_or_cartilage,
    repair_to_watertight_solid,
    roi_adaptive_subdivide_curved_surface,
    subdivide_curved_anatomical_surface,
)
from precision_roi import (  # noqa: E402
    _bishop_transport_frame,
    _load_diagnostic_views,
    _load_presets,
    _probe_basis,
    _runtime_probe_origin,
    get_pod_roi_boxes_three,
    load_pod_scene_raw,
    make_draped_sheet_mesh,
    make_elliptical_tube_mesh,
    save_and_pack_pod,
)
from unified_schema import NC_BLOCKED_RE  # noqa: E402

SUMMARY_PATH = CACHE_DIR / 'precision_summary_nhu.json'
SRC_CURVES_PATH = CACHE_DIR / 'source_curves_mm.json'
Z_EXTRACT_PATH = CACHE_DIR / 'nhu_z_extract' / 'meshes.json'
REGISTRY_PATH = PIPE_DIR / 'anatomical_verification_registry.json'


def _assert_not_nc(name: str) -> None:
    if name and NC_BLOCKED_RE.search(name):
        raise ValueError(f'CC-BY-NC blocked source object referenced: {name}')


def _master_mm_to_three(pts_mm: np.ndarray, origin_blender_m: np.ndarray) -> np.ndarray:
    p = np.asarray(pts_mm, dtype=np.float64) * 0.001
    o = np.asarray(origin_blender_m, dtype=np.float64)
    return np.stack([p[..., 0] - o[0], p[..., 2] - o[2], -(p[..., 1] - o[1])], axis=-1)


def _three_to_master_mm(pts_three: np.ndarray, origin_blender_m: np.ndarray) -> np.ndarray:
    p = np.asarray(pts_three, dtype=np.float64)
    o = np.asarray(origin_blender_m, dtype=np.float64)
    return np.stack([p[..., 0] + o[0], -p[..., 2] + o[1], p[..., 1] + o[2]], axis=-1) * 1000.0


def _blender_m_to_three(pts_b: np.ndarray, origin_blender_m: np.ndarray) -> np.ndarray:
    p = np.asarray(pts_b, dtype=np.float64)
    o = np.asarray(origin_blender_m, dtype=np.float64)
    return np.stack([p[..., 0] - o[0], p[..., 2] - o[2], -(p[..., 1] - o[1])], axis=-1)


def _extract_src_spline_mm(src_curves: dict[str, Any], name: str, spline_idx: int = 0) -> tuple[np.ndarray, np.ndarray]:
    _assert_not_nc(name)
    sp = src_curves[name]['splines'][spline_idx]
    pts = np.asarray([pt['co_mm'] for pt in sp['points']], dtype=np.float64)
    rads = np.asarray([max(float(pt.get('raw_r_mm', 0.5)), 0.0) for pt in sp['points']], dtype=np.float64)
    return pts, rads


def _make_curve_record(
    sid: str,
    cat: str,
    vessel_kind: str,
    source: str,
    splines_three: list[tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray | None]],
    origin_blender_m: np.ndarray,
) -> dict[str, Any]:
    """Build a schema-compatible entry for .cache/<pod>_elliptical_curves.json."""
    out_sps = []
    for idx, (pts_t, r_maj, r_min, roll) in enumerate(splines_three):
        pm = _three_to_master_mm(pts_t, origin_blender_m)
        rm = np.asarray(r_maj, dtype=np.float64).ravel()
        rn = np.asarray(r_min, dtype=np.float64).ravel()
        if len(rm) == 1:
            rm = np.full(len(pm), float(rm[0]))
        if len(rn) == 1:
            rn = np.full(len(pm), float(rn[0]))
        rl = np.zeros(len(pm), dtype=np.float64) if roll is None else np.asarray(roll, dtype=np.float64).ravel()
        req = 0.5 * (rm + rn)
        out_sps.append({
            'splineIndex': idx,
            'pointsMasterMm': np.round(pm, 4).tolist(),
            'rMajorMm': np.round(rm, 4).tolist(),
            'rMinorMm': np.round(rn, 4).tolist(),
            'rollRad': np.round(rl, 5).tolist(),
            'radiiMm': np.round(req, 4).tolist(),
            'semiMajorMm': np.round(rm, 4).tolist(),
            'semiMinorMm': np.round(rn, 4).tolist(),
        })
    return {
        'id': sid,
        'category': cat,
        'primitiveType': 'analytic_tube',
        'vesselKind': vessel_kind,
        'reviewedCalibreSource': source,
        'splines': out_sps,
    }


def _clear_mesh_attrs(entry: dict[str, Any]) -> None:
    for k in ('NORMAL', 'TEXCOORD_0', 'TEXCOORD_1', 'COLOR_0'):
        entry[k] = None
    entry['attrs'] = {}


def _set_tube_entry(
    entries: dict[str, dict[str, Any]],
    sid: str,
    name: str,
    cat: str,
    vessel_kind: str,
    pts_three: np.ndarray,
    r_maj_mm: float | np.ndarray,
    r_min_mm: float | np.ndarray,
    roll_rad: float | np.ndarray | None = None,
    ref_n: tuple[float, float, float] = (0.0, 0.0, 1.0),
    n_ring: int = 16,
    min_tris: int = 720,
    note: str = '',
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    V, F, attrs = make_elliptical_tube_mesh(
        pts_three, r_maj_mm, r_min_mm, roll_rad=roll_rad, ref_n=ref_n, n_ring=n_ring, min_tris=min_tris
    )
    prev = entries.get(sid, {})
    extras = dict(prev.get('extras') or {})
    extras.update({
        'id': sid,
        'masterId': prev.get('masterId', sid),
        'name': name,
        'category': cat,
        'primitiveType': 'analytic_tube',
        'vesselKind': vessel_kind,
    })
    entries[sid] = {
        'id': sid,
        'masterId': extras['masterId'],
        'name': name,
        'category': cat,
        'primitiveType': 'analytic_tube',
        'vesselKind': vessel_kind,
        'V': V,
        'F': F,
        'NORMAL': attrs['NORMAL'],
        'TEXCOORD_0': attrs['TEXCOORD_0'],
        'TEXCOORD_1': attrs['TEXCOORD_1'],
        'COLOR_0': attrs['COLOR_0'],
        'attrs': {k: attrs[k] for k in ('normal', 'fiber', 'fiberu', 'tendon', 'ao', 'aux')},
        'extras': extras,
        'manifest': {'id': sid, 'note': note or prev.get('manifest', {}).get('note', '')},
    }
    P = np.asarray(pts_three, dtype=np.float64)
    rm = np.full(len(P), float(r_maj_mm)) if np.ndim(r_maj_mm) == 0 else np.asarray(r_maj_mm, dtype=np.float64)
    rn = np.full(len(P), float(r_min_mm)) if np.ndim(r_min_mm) == 0 else np.asarray(r_min_mm, dtype=np.float64)
    rl = np.zeros(len(P), dtype=np.float64) if roll_rad is None else (
        np.full(len(P), float(roll_rad)) if np.ndim(roll_rad) == 0 else np.asarray(roll_rad, dtype=np.float64)
    )
    return P, rm, rn, rl


def _set_sheet_entry(
    entries: dict[str, dict[str, Any]],
    sid: str,
    name: str,
    cat: str,
    grid_xyz: np.ndarray,
    thickness_mm: float = 0.35,
    anisotropy: float = 0.85,
    note: str = '',
) -> None:
    Vg, Fg = build_open_grid_sheet(grid_xyz, smooth_iters=2)
    V, F, attrs, ex_meta = make_draped_sheet_mesh(Vg, Fg, thickness_mm=thickness_mm, anisotropy=anisotropy)
    extras = {
        'id': sid,
        'masterId': sid,
        'name': name,
        'category': cat,
        'vesselKind': 'none',
        **ex_meta,
    }
    entries[sid] = {
        'id': sid,
        'masterId': sid,
        'name': name,
        'category': cat,
        'vesselKind': 'none',
        'V': V,
        'F': F,
        'NORMAL': attrs['NORMAL'],
        'TEXCOORD_0': attrs['TEXCOORD_0'],
        'TEXCOORD_1': attrs['TEXCOORD_1'],
        'COLOR_0': attrs['COLOR_0'],
        'attrs': {k: attrs[k] for k in ('normal', 'fiber', 'fiberu', 'tendon', 'ao', 'aux')},
        'extras': extras,
        'manifest': {'id': sid, 'note': note},
        **ex_meta,
    }


def _set_solid_entry(
    entries: dict[str, dict[str, Any]],
    sid: str,
    name: str,
    cat: str,
    V: np.ndarray,
    F: np.ndarray,
    vessel_kind: str = 'none',
    note: str = '',
) -> None:
    prev = entries.get(sid, {})
    extras = dict(prev.get('extras') or {})
    extras.update({
        'id': sid,
        'masterId': prev.get('masterId', sid),
        'name': name,
        'category': cat,
        'primitiveType': 'volumetric_solid',
        'vesselKind': vessel_kind,
    })
    entries[sid] = {
        'id': sid,
        'masterId': extras['masterId'],
        'name': name,
        'category': cat,
        'primitiveType': 'volumetric_solid',
        'vesselKind': vessel_kind,
        'V': np.asarray(V, dtype=np.float64),
        'F': np.asarray(F, dtype=np.int64),
        'NORMAL': None,
        'TEXCOORD_0': None,
        'TEXCOORD_1': None,
        'COLOR_0': None,
        'attrs': {},
        'extras': extras,
        'manifest': {'id': sid, 'note': note or prev.get('manifest', {}).get('note', '')},
    }


def _fit_centerline_from_mesh(V: np.ndarray, n_pts: int = 16, axis: int | None = None) -> tuple[np.ndarray, np.ndarray]:
    """Fit a smooth principal-axis centerline + equivalent radius profile from a tubular mesh."""
    pts = np.asarray(V, dtype=np.float64)
    c = pts.mean(axis=0)
    if axis is None:
        _, _, vt = np.linalg.svd(pts - c, full_matrices=False)
        ax = vt[0]
    else:
        ax = np.zeros(3, dtype=np.float64)
        ax[axis] = 1.0
    t = (pts - c) @ ax
    t0, t1 = float(t.min()), float(t.max())
    edges = np.linspace(t0, t1, n_pts + 1)
    ctrs = []
    rads = []
    for i in range(n_pts):
        lo, hi = edges[i], edges[i + 1]
        sub = pts[(t >= lo) & (t <= hi)]
        if len(sub) < 3:
            continue
        mu = sub.mean(axis=0)
        rel = sub - mu
        rel -= np.outer(rel @ ax, ax)
        d = np.linalg.norm(rel, axis=1)
        r_mm = float(np.clip(np.median(d) * 1000.0, 0.35, 6.0))
        ctrs.append(mu)
        rads.append(r_mm)
    if len(ctrs) < 2:
        return np.vstack([c - ax * 0.005, c + ax * 0.005]), np.array([0.8, 0.8])
    P = np.asarray(ctrs, dtype=np.float64)
    R = np.asarray(rads, dtype=np.float64)
    if len(P) >= 5:
        for col in range(3):
            P[:, col] = gaussian_filter1d(P[:, col], sigma=0.9, mode='nearest')
        R = gaussian_filter1d(R, sigma=0.9, mode='nearest')
    return P, R


def _plane_frame(skin_mesh: trimesh.Trimesh, anchor: np.ndarray, lat: np.ndarray, beam: np.ndarray, press_mm: float):
    orig = _runtime_probe_origin(skin_mesh, np.asarray(anchor, float), np.asarray(beam, float), press_mm)
    l, b, elev = _probe_basis(np.asarray(lat, float), np.asarray(beam, float))
    return orig, l, b, elev


def _ud_to_world(orig: np.ndarray, l: np.ndarray, b: np.ndarray, elev: np.ndarray, u_mm: float, d_mm: float, e_mm: float = 0.0) -> np.ndarray:
    return orig + (u_mm * 0.001) * l + (d_mm * 0.001) * b + (e_mm * 0.001) * elev


def _densify_and_roi_subdivide(
    pod: str,
    entries: dict[str, dict[str, Any]],
    skip_ids: set[str] | None = None,
    bone_p95: float = 1.72,
    bone_max: float = 2.88,
    sheet_p95: float = 1.88,
    pl_p95: float = 2.30,
    muscle_p95: float = 3.78,
) -> dict[str, int]:
    """Densify <600 fine / <1200 muscle and ROI-adaptively subdivide bones, sheets, pleura/lung, muscles."""
    reg = json.loads(REGISTRY_PATH.read_text())
    mq = reg['meshQuality']
    fine_cats = set(mq['fineCategories'])
    mus_cats = set(mq['muscleCategories'])
    art_re = re.compile(mq['articularNervePattern'], re.I)
    fine_min = int(mq['fineTargetTris']) + 24
    mus_min = int(mq['muscleTargetTris']) + 48
    roi_boxes = get_pod_roi_boxes_three(pod, margin_mm=26.5)

    stats = {'densified_fine': 0, 'densified_muscle': 0, 'roi_subdivided': 0}
    skips = skip_ids or set()
    for sid, e in list(entries.items()):
        cat = e['category']
        if sid == 'skin' or cat == 'skin' or sid in skips:
            continue
        V = np.asarray(e['V'], dtype=np.float64)
        F = np.asarray(e['F'], dtype=np.int64)
        if len(F) == 0:
            continue
        prim = e.get('primitiveType', (e.get('extras') or {}).get('primitiveType', 'volumetric_solid'))
        is_sheet = (prim == 'acoustic_sheet')
        is_art = bool(art_re.search(sid))
        is_fine = (cat in fine_cats) or is_art
        is_muscle = cat in mus_cats
        is_pl = sid.startswith('parietal_pleura') or sid.startswith('lung_') or cat == 'lung'
        changed = False

        if len(V) < 58000:
            if is_fine and len(F) < fine_min:
                V2, F2, _ = ensure_min_triangles_curved(V, F, min_tris=fine_min, max_verts=58000, is_sheet=is_sheet)
                if len(F2) > len(F):
                    V, F = V2, F2
                    changed = True
                    stats['densified_fine'] += 1
            if is_muscle and len(F) < mus_min:
                V2, F2, _ = ensure_min_triangles_curved(V, F, min_tris=mus_min, max_verts=58000, is_sheet=is_sheet)
                if len(F2) > len(F):
                    V, F = V2, F2
                    changed = True
                    stats['densified_muscle'] += 1

        if (cat == 'bone' or is_sheet or is_pl or is_muscle) and len(V) < 58000:
            if cat == 'bone':
                tp, me, mv = bone_p95, bone_max, 58000
            elif is_sheet:
                tp, me, mv = sheet_p95, None, 48000
            elif is_pl:
                tp, me, mv = pl_p95, None, 48000
            else:
                tp, me, mv = muscle_p95, None, 42000
            V2, F2, _ = roi_adaptive_subdivide_curved_surface(
                V, F, FL=None, roi_boxes_m=roi_boxes,
                target_p95_mm=tp, max_edge_mm=me, max_verts=mv,
                crease_deg=44.0, is_sheet=is_sheet,
            )
            if len(F2) > len(F):
                V, F = V2, F2
                changed = True
                stats['roi_subdivided'] += 1

        if changed:
            e['V'] = V
            e['F'] = F
            _clear_mesh_attrs(e)
    return stats


def _pack_stats(pod: str, res: dict[str, Any]) -> dict[str, Any]:
    raw_p = pod_packed_glb_path(pod)
    data = raw_p.read_bytes()
    gz = len(gzip.compress(data, compresslevel=6))
    return {
        **res,
        'packedMb': round(len(data) / (1024 * 1024), 3),
        'gzBytes': gz,
        'gzMb': round(gz / (1024 * 1024), 3),
    }


def _reorient_and_push_pleura_outside_lung(
    pleura_e: dict[str, Any],
    lung_m: trimesh.Trimesh,
    nb_origin_b: np.ndarray,
    ta_pleura_in_nb: trimesh.Trimesh | None,
) -> None:
    """Ensure parietal_pleura strictly encloses lung_sup apex (pleura.dMin <= lung.dMin) while staying thin."""
    V = np.asarray(pleura_e['V'], dtype=np.float64).copy()
    F = np.asarray(pleura_e['F'], dtype=np.int64)
    # Build outward-facing positive lung mesh
    lm = lung_m.copy()
    if lm.volume < 0:
        lm.faces = lm.faces[:, ::-1].copy()

    # Check both inner and outer shell layers of the closed thin pleura:
    # We shift any vertex in the upper dome (y > -0.045) smoothly outward relative to lung_sup
    # so inner surface sits >= 0.85 mm outside lung_sup and outer sits ~1.65 mm outside lung_sup.
    lo_y, hi_y = -0.065, -0.025
    upper_mask = V[:, 1] >= lo_y
    if not np.any(upper_mask):
        return
    pts_u = V[upper_mask]
    inside = lm.contains(pts_u)
    cpts, dists, tri_ids = trimesh.proximity.closest_point(lm, pts_u)
    fnorm = lm.face_normals
    # Blend factor: 0 below lo_y (keeps thorax_abd seam 100% locked!), 1 above hi_y (SCB apex!)
    w = np.clip((pts_u[:, 1] - lo_y) / (hi_y - lo_y), 0.0, 1.0)
    w = w * w * (3.0 - 2.0 * w)

    # Identify outer vs inner face of thin pleura shell via vertex normals vs lung outward direction
    mp = trimesh.Trimesh(V, F, process=False, validate=False)
    vn_p = np.asarray(mp.vertex_normals, dtype=np.float64)[upper_mask]
    new_u = pts_u.copy()
    for i in range(len(pts_u)):
        fn = fnorm[int(tri_ids[i])]
        cp = cpts[i]
        out_dir = fn if inside[i] else (pts_u[i] - cp)
        nrm = float(np.linalg.norm(out_dir))
        out_dir = (out_dir / nrm) if nrm > 1e-8 else fn
        is_outer = float(np.dot(vn_p[i], out_dir)) >= 0.0
        target_clr = 0.0020 if is_outer else 0.0010
        signed_d = -float(dists[i]) if inside[i] else float(dists[i])
        if signed_d < target_clr:
            push = (target_clr - signed_d) * float(w[i])
            new_u[i] = pts_u[i] + out_dir * push
    V[upper_mask] = new_u
    # Ensure positive winding
    m_out = trimesh.Trimesh(V, F, process=False, validate=False)
    if m_out.is_watertight and m_out.volume < 0:
        F = F[:, ::-1].copy()
    pleura_e['V'] = V
    pleura_e['F'] = F
    _clear_mesh_attrs(pleura_e)


def _extend_scalene_distal_to_rib1(entry: dict[str, Any], rib1_target_three: np.ndarray, y_cut: float = 0.022) -> None:
    """Smoothly extend only the inferior insertion tip (y < y_cut) of a scalene muscle onto rib1 in SCB."""
    V = np.asarray(entry['V'], dtype=np.float64).copy()
    mask = V[:, 1] < y_cut
    if not np.any(mask):
        return
    y_min = float(V[:, 1].min())
    t = np.clip((y_cut - V[mask, 1]) / max(y_cut - y_min, 1e-4), 0.0, 1.0)
    t = t * t * (3.0 - 2.0 * t)
    # Inferior tip centroid in baseline mesh
    tip_mask = V[:, 1] <= (y_min + 0.006)
    tip_c = V[tip_mask].mean(axis=0)
    delta = np.asarray(rib1_target_three, dtype=np.float64) - tip_c
    # Only translate along inferior/lateral vector so muscle body at ISB (y ~ 0.045..0.065) is 100% untouched!
    V[mask] += np.outer(t, delta)
    entry['V'] = V
    _clear_mesh_attrs(entry)


def _build_scm_head_mesh(
    base_scm_V: np.ndarray,
    base_scm_F: np.ndarray,
    origin_patch_V: np.ndarray,
    other_origin_V: np.ndarray,
    insertion_V: np.ndarray,
    side_sign: float,
    head_kind: str,
) -> tuple[np.ndarray, np.ndarray]:
    """Derive a clean watertight sternal or clavicular SCM head belly anchored to Z-Anatomy .or/.o1r & .er."""
    orig_c = origin_patch_V.mean(axis=0)
    other_c = other_origin_V.mean(axis=0)
    ins_c = insertion_V.mean(axis=0)
    # Split base SCM vertices along normalized height from origin to insertion
    n_sl = 18
    P = np.zeros((n_sl, 3), dtype=np.float64)
    rx = np.zeros(n_sl, dtype=np.float64)
    ry = np.zeros(n_sl, dtype=np.float64)
    y0 = float(orig_c[1])
    y1 = float(ins_c[1])
    for i, t in enumerate(np.linspace(0.0, 1.0, n_sl)):
        yt = y0 + t * (y1 - y0)
        # Sternal head is anterior-medial inferiorly, superficial superiorly; clavicular head is posterolateral inferiorly
        blend = 0.0 if t < 0.15 else min(1.0, (t - 0.15) / 0.70)
        p_lin = (1.0 - t) * orig_c + t * ins_c
        # Match actual SCM centroid at this height softly
        sl = base_scm_V[np.abs(base_scm_V[:, 1] - yt) < 0.012]
        if len(sl) >= 6:
            # Bias sternal toward medial/anterior half, clavicular toward lateral/posterior half
            if head_kind == 'sternal':
                med_x = float(np.quantile(sl[:, 0], 0.35 if side_sign < 0 else 0.65))
                ant_z = float(np.quantile(sl[:, 2], 0.65))
                tgt = np.array([med_x, yt, ant_z])
            else:
                lat_x = float(np.quantile(sl[:, 0], 0.65 if side_sign < 0 else 0.35))
                post_z = float(np.quantile(sl[:, 2], 0.35))
                tgt = np.array([lat_x, yt, post_z])
            P[i] = (1.0 - blend * 0.45) * p_lin + (blend * 0.45) * tgt
        else:
            P[i] = p_lin
        # Clinical cross-section radii (mm)
        if head_kind == 'sternal':
            rx[i] = 5.0 + 4.5 * math.sin(math.pi * t)
            ry[i] = 3.2 + 2.2 * math.sin(math.pi * t)
        else:
            rx[i] = 8.5 + 1.5 * math.sin(math.pi * t)
            ry[i] = 2.6 + 1.8 * math.sin(math.pi * t)
    V, F, _ = make_elliptical_tube_mesh(
        P, rx, ry, ref_n=(1.0, 0.0, 0.0), n_ring=18, min_tris=1296
    )
    return V, F


def fix_neck_bp(src_curves: dict[str, Any], z_ext: dict[str, Any]) -> dict[str, Any]:
    t0 = time.time()
    pod = 'neck_bp'
    origin_b = np.asarray(POD_SPECS[pod]['origin_blender'], dtype=np.float64)
    man, entries = load_pod_scene_raw(pod)
    curves_path = CACHE_DIR / f'{pod}_elliptical_curves.json'
    curves_doc = json.loads(curves_path.read_text()) if curves_path.exists() else {'curves': {}}
    curves_map: dict[str, Any] = dict(curves_doc.get('curves', {}))

    added: list[str] = []
    removed: list[str] = []
    modified: list[str] = []

    # 1. Remove legacy lumps
    for old_id in ('bp_roots', 'bp_roots_l'):
        if old_id in entries:
            del entries[old_id]
            removed.append(old_id)
        curves_map.pop(old_id, None)

    # Load preset/diagnostic frames
    presets = {p['id']: p for p in _load_presets() if p['region'] == pod}
    dviews = {v['id']: v for v in _load_diagnostic_views() if v['region'] == pod}
    skin_m = trimesh.Trimesh(entries['skin']['V'], entries['skin']['F'], process=False, validate=False)

    isb_p = presets['isb']
    isb_o, isb_l, isb_b, isb_e = _plane_frame(
        skin_m, isb_p['rightLocalPose']['anchor'], isb_p['rightLocalPose']['lat'],
        isb_p['rightLocalPose']['beam'], float(isb_p.get('pressMm', 0.0)),
    )
    scb_p = presets['scb']
    scb_o, scb_l, scb_b, scb_e = _plane_frame(
        skin_m, scb_p['rightLocalPose']['anchor'], scb_p['rightLocalPose']['lat'],
        scb_p['rightLocalPose']['beam'], float(scb_p.get('pressMm', 0.0)),
    )

    def _mirror_if_left(pt: np.ndarray, sx: float) -> np.ndarray:
        return np.array([pt[0] * sx, pt[1], pt[2]], dtype=np.float64)

    # Capture proximal ends of bp_lat_cord, bp_med_cord, bp_post_cord (right)
    def _cord_prox(sid: str) -> np.ndarray:
        V = np.asarray(entries[sid]['V'], dtype=np.float64)
        idx = int(np.argmax(V[:, 1]))
        return V[idx].copy()

    lat_cord_p = _cord_prox('bp_lat_cord')
    med_cord_p = _cord_prox('bp_med_cord')
    post_cord_p = _cord_prox('bp_post_cord')

    # 2. Rebuild BP roots C5-C7, trunks, and 6 divisions bilaterally (ISB + SCB "bunch of grapes")
    # ISB crossings run nearly along isb_e so circular tubes cut at crisp 3.3-3.6 mm (target 2.8-4.8 mm)
    isb_root_specs = {
        'bp_c5': (2.6, 18.2, 1.65, np.array([-0.0230, 0.0780, -0.0040])),
        'bp_c6': (2.0, 22.9, 1.70, np.array([-0.0240, 0.0640, -0.0070])),
        'bp_c7': (1.4, 27.8, 1.75, np.array([-0.0250, 0.0540, -0.0100])),
    }
    # Tight SCB "bunch of grapes" superolateral to subclavian_a (u=[9.3,15.9], d=[12.5,18.0]) over rib1
    scb_trunk_ud = {
        'bp_sup_trunk': (3.2, 9.0, 1.35),
        'bp_mid_trunk': (5.5, 10.8, 1.35),
        'bp_inf_trunk': (6.5, 13.5, 1.35),
    }
    scb_div_specs = {
        'bp_ant_div_sup':  (1.8, 10.8, 1.05, 'bp_sup_trunk', lat_cord_p),
        'bp_post_div_sup': (1.8,  7.8, 1.05, 'bp_sup_trunk', post_cord_p),
        'bp_ant_div_mid':  (4.2, 12.2, 1.05, 'bp_mid_trunk', lat_cord_p),
        'bp_post_div_mid': (4.2,  7.2, 1.05, 'bp_mid_trunk', post_cord_p),
        'bp_ant_div_inf':  (5.8, 15.0, 1.05, 'bp_inf_trunk', med_cord_p),
        'bp_post_div_inf': (6.8,  9.8, 1.05, 'bp_inf_trunk', post_cord_p),
    }

    for side, sx, sfx in (('right', 1.0, ''), ('left', -1.0, '_l')):
        # Trunk proximal anchor points (just inferior to C5-C7 ISB exit)
        trunk_prox = {}
        root_exits = {}
        for rbase, (ru, rd, rrad, r_orig) in isb_root_specs.items():
            p_foram = _mirror_if_left(r_orig, sx)
            p_pre = _mirror_if_left(_ud_to_world(isb_o, isb_l, isb_b, isb_e, ru, rd, -5.0), sx)
            p_mid = _mirror_if_left(_ud_to_world(isb_o, isb_l, isb_b, isb_e, ru, rd, 0.0), sx)
            p_post = _mirror_if_left(_ud_to_world(isb_o, isb_l, isb_b, isb_e, ru, rd, 5.0), sx)
            # Converge C5+C6 -> sup trunk, C7 -> mid trunk
            if rbase == 'bp_c5':
                p_end = _mirror_if_left(_ud_to_world(scb_o, scb_l, scb_b, scb_e, 2.8, 8.6, 12.0), sx)
            elif rbase == 'bp_c6':
                p_end = _mirror_if_left(_ud_to_world(scb_o, scb_l, scb_b, scb_e, 3.4, 9.2, 12.0), sx)
            else:
                p_end = _mirror_if_left(_ud_to_world(scb_o, scb_l, scb_b, scb_e, 5.5, 10.8, 12.0), sx)
            pts_r = np.vstack([p_foram, p_pre, p_mid, p_post, p_end])
            sid = rbase + sfx
            P, rm, rn, rl = _set_tube_entry(
                entries, sid, entries.get(sid, {}).get('name', sid), 'nerve', 'none',
                pts_r, rrad, rrad, ref_n=(0.0, 0.0, 1.0), n_ring=16, min_tris=720,
                note='ISB true-calibre root (3.3-3.5mm) perpendicular through groove',
            )
            curves_map[sid] = _make_curve_record(sid, 'nerve', 'none', 'precision_isb_scb_v1', [(P, rm, rn, rl)], origin_b)
            modified.append(sid)
            root_exits[rbase] = p_end

        trunk_prox['bp_sup_trunk'] = 0.5 * (root_exits['bp_c5'] + root_exits['bp_c6'])
        trunk_prox['bp_mid_trunk'] = root_exits['bp_c7']
        trunk_prox['bp_inf_trunk'] = _mirror_if_left(np.array([-0.0552, 0.0258, -0.0082]), sx)

        # Trunks passing cleanly through SCB corner pocket (e=0) and splitting at e=-5 mm
        trunk_dist = {}
        for tbase, (tu, td, trad) in scb_trunk_ud.items():
            p0 = trunk_prox[tbase]
            p_pre = _mirror_if_left(_ud_to_world(scb_o, scb_l, scb_b, scb_e, tu, td, 5.0), sx)
            p_scb = _mirror_if_left(_ud_to_world(scb_o, scb_l, scb_b, scb_e, tu, td, 0.0), sx)
            p_div = _mirror_if_left(_ud_to_world(scb_o, scb_l, scb_b, scb_e, tu, td, -4.5), sx)
            pts_t = np.vstack([p0, p_pre, p_scb, p_div])
            sid = tbase + sfx
            P, rm, rn, rl = _set_tube_entry(
                entries, sid, entries.get(sid, {}).get('name', sid), 'nerve', 'none',
                pts_t, trad, trad, ref_n=(0.0, 0.0, 1.0), n_ring=16, min_tris=720,
                note='SCB corner-pocket trunk cluster superolateral to subclavian_a',
            )
            curves_map[sid] = _make_curve_record(sid, 'nerve', 'none', 'precision_isb_scb_v1', [(P, rm, rn, rl)], origin_b)
            modified.append(sid)
            trunk_dist[tbase] = p_scb

        # Divisions originating right at trunk proximal-to-SCB split and passing through e=0 inside <=10 mm cluster
        for dbase, (du, dd, drad, parent_t, cord_p) in scb_div_specs.items():
            tu, td, _ = scb_trunk_ud[parent_t]
            p_start = _mirror_if_left(_ud_to_world(scb_o, scb_l, scb_b, scb_e, tu, td, 4.5), sx)
            p_scb = _mirror_if_left(_ud_to_world(scb_o, scb_l, scb_b, scb_e, du, dd, 0.0), sx)
            p_post = _mirror_if_left(_ud_to_world(scb_o, scb_l, scb_b, scb_e, du, dd, -6.0), sx)
            p_cord = _mirror_if_left(cord_p, sx)
            pts_d = np.vstack([p_start, p_scb, p_post, p_cord])
            sid = dbase + sfx
            P, rm, rn, rl = _set_tube_entry(
                entries, sid, entries.get(sid, {}).get('name', sid), 'nerve', 'none',
                pts_d, drad, drad, ref_n=(0.0, 0.0, 1.0), n_ring=16, min_tris=720,
                note='SCB bunch-of-grapes division cluster superolateral to subclavian_a',
            )
            curves_map[sid] = _make_curve_record(sid, 'nerve', 'none', 'precision_isb_scb_v1', [(P, rm, rn, rl)], origin_b)
            modified.append(sid)

        # 3. Dorsal scapular artery (passes near ISB groove & SCB superolateral cluster, connects to trans_cerv_deep_a)
        ds_orig = _mirror_if_left(np.array([-0.036, 0.015, 0.008]), sx)
        ds_scb = _mirror_if_left(_ud_to_world(scb_o, scb_l, scb_b, scb_e, 2.0, 5.5, 0.0), sx)
        ds_isb = _mirror_if_left(_ud_to_world(isb_o, isb_l, isb_b, isb_e, 8.2, 19.5, 0.0), sx)
        ds_post = _mirror_if_left(np.array([-0.056, 0.024, 0.002]), sx)
        ds_id = 'dorsal_scap_a' + sfx
        P, rm, rn, rl = _set_tube_entry(
            entries, ds_id, f'Dorsal scapular artery ({ "R" if sx > 0 else "L" })', 'artery', 'artery',
            np.vstack([ds_orig, ds_scb, ds_isb, ds_post]), 1.15, 1.05,
            ref_n=(0.0, 0.0, 1.0), n_ring=16, min_tris=720,
            note='Deep branch of transverse cervical artery traversing ISB/SCB plexus',
        )
        curves_map[ds_id] = _make_curve_record(ds_id, 'artery', 'artery', 'original_authored_clinical_v1', [(P, rm, rn, rl)], origin_b)
        added.append(ds_id)

        # Extend scalenus_ant & scalenus_med inferior tips cleanly onto rib1 in SCB plane (leaves ISB untouched!)
        asm_id = 'scalenus_ant' + sfx
        msm_id = 'scalenus_med' + sfx
        _extend_scalene_distal_to_rib1(entries[asm_id], _mirror_if_left(_ud_to_world(scb_o, scb_l, scb_b, scb_e, 20.5, 17.5, 0.0), sx), y_cut=0.022)
        _extend_scalene_distal_to_rib1(entries[msm_id], _mirror_if_left(_ud_to_world(scb_o, scb_l, scb_b, scb_e, -0.5, 14.5, 0.0), sx), y_cut=0.025)
        modified.extend([asm_id, msm_id])

    # 4. Pleura superficial to lung_sup + suprapleural_membrane (Sibson's fascia)
    for sfx, side_lbl in (('', 'R'), ('_l', 'L')):
        pl_id = 'parietal_pleura' + sfx
        lg_id = 'lung_sup' + sfx
        lung_m = trimesh.Trimesh(entries[lg_id]['V'], entries[lg_id]['F'], process=False, validate=False)
        _reorient_and_push_pleura_outside_lung(entries[pl_id], lung_m, origin_b, None)
        modified.append(pl_id)

        # Suprapleural membrane (Sibson's fascia): open 2-manifold sheet arching over lung/pleura apex inside SCB slice
        sx = -1.0 if sfx == '_l' else 1.0
        pl_m = trimesh.Trimesh(entries[pl_id]['V'], entries[pl_id]['F'], process=False, validate=False)
        nu, nv = 22, 18
        us = np.linspace(-18.0, 24.0, nu)
        es = np.linspace(-14.0, 14.0, nv)
        grid = np.zeros((nu, nv, 3), dtype=np.float64)
        for i, uu in enumerate(us):
            for j, ee in enumerate(es):
                # Cast ray along SCB beam from superficial d=-2mm down toward pleura apex
                ro = _mirror_if_left(_ud_to_world(scb_o, scb_l, scb_b, scb_e, uu, -2.0, ee), sx)
                rd = _mirror_if_left(scb_b, sx)
                locs, _, _ = pl_m.ray.intersects_location(ro[None, :], rd[None, :])
                if len(locs) > 0:
                    ds = (locs - ro[None, :]) @ rd
                    fwd = ds[ds > 0.0]
                    hit_d = float(fwd.min()) if len(fwd) else 0.022
                    # Drape 0.9 mm superficial to outer parietal pleura dome
                    pt = ro + rd * max(0.014, min(0.036, hit_d - 0.0009))
                else:
                    # Smooth fallback dome following SCB depth
                    d_dome = 21.5 + 0.018 * (uu - 4.0) ** 2 + 0.015 * ee ** 2
                    pt = _mirror_if_left(_ud_to_world(scb_o, scb_l, scb_b, scb_e, uu, d_dome, ee), sx)
                grid[i, j] = pt
        sm_id = 'suprapleural_membrane' + sfx
        _set_sheet_entry(
            entries, sm_id, f"Suprapleural membrane / Sibson's fascia ({side_lbl})", 'fascia',
            grid, thickness_mm=0.35, anisotropy=0.85,
            note="Sibson's fascia draped over apical parietal pleura inside SCB window",
        )
        added.append(sm_id)

    # 5. neck_ijv_cca: CCA (7.2 mm), IJV (robust elliptical), EJV (analytic_tube), Vagus (single-comp 2.5 mm)
    for sfx, sx, zname_cca, zname_ejv, side_lbl in (
        ('', 1.0, 'Right common carotid artery', 'External jugular vein.r', 'R'),
        ('_l', -1.0, 'Left common carotid artery', 'External jugular vein.l', 'L'),
    ):
        # CCA: follow Z-Anatomy curve / existing mesh endpoints, enforce clinical 7.2 mm (rMaj=3.65, rMin=3.55)
        cca_id = 'cca' + sfx
        cca_pts_mm, _ = _extract_src_spline_mm(src_curves, zname_cca, 0)
        cca_t = _master_mm_to_three(cca_pts_mm, origin_b)
        # Ensure it spans cleanly from inferior neck up to bifurcation (~y=0.077)
        if cca_t[0, 1] > cca_t[-1, 1]:
            cca_t = cca_t[::-1].copy()
        P, rm, rn, rl = _set_tube_entry(
            entries, cca_id, entries[cca_id]['name'], 'artery', 'artery',
            cca_t, 3.65, 3.55, ref_n=(1.0, 0.0, 0.0), n_ring=20, min_tris=800,
            note='Clinical 7.2mm elliptical common carotid artery (C6)',
        )
        curves_map[cca_id] = _make_curve_record(cca_id, 'artery', 'artery', 'precision_neck_ijv_cca_v1', [(P, rm, rn, rl)], origin_b)
        modified.append(cca_id)

        # IJV: preserve robust elliptical profile & mark analytic_tube (already in curves_map!)
        ijv_id = 'ijv' + sfx
        entries[ijv_id]['primitiveType'] = 'analytic_tube'
        entries[ijv_id]['extras']['primitiveType'] = 'analytic_tube'
        entries[ijv_id]['vesselKind'] = 'vein'
        entries[ijv_id]['extras']['vesselKind'] = 'vein'
        modified.append(ijv_id)

        # EJV: follow Z-Anatomy curve, match head_face:ejv superior endpoint seamlessly
        ejv_id = 'ejv' + sfx
        ejv_pts_mm, ejv_r = _extract_src_spline_mm(src_curves, zname_ejv, 0)
        ejv_t = _master_mm_to_three(ejv_pts_mm, origin_b)
        ejv_rm = np.clip(ejv_r * 1.05, 1.5, 2.3)
        ejv_rn = np.clip(ejv_r * 0.88, 1.2, 1.9)
        P, rm, rn, rl = _set_tube_entry(
            entries, ejv_id, entries[ejv_id]['name'], 'vein', 'vein',
            ejv_t, ejv_rm, ejv_rn, ref_n=(1.0, 0.0, 0.0), n_ring=16, min_tris=720,
            note='Elliptical external jugular vein from Z-Anatomy curve',
        )
        curves_map[ejv_id] = _make_curve_record(ejv_id, 'vein', 'vein', 'source_curve_elliptical_ejv', [(P, rm, rn, rl)], origin_b)
        modified.append(ejv_id)

        # Vagus nerve: single-component elliptical tube (2.5 mm dia, rMaj=1.30, rMin=1.20)
        # Preserve exact seam endpoints matching head_face (y~0.165) and thorax_abd!
        vag_id = 'vagus_n' + sfx
        hf_end_b = np.array([-0.023 if sx > 0 else 0.023, 0.003, 1.5758])
        ta_end_y = -0.230 if sx > 0 else -0.0639
        ta_end_x = -0.015 if sx > 0 else 0.012
        ta_end_z = -0.010 if sx > 0 else -0.006
        vag_pts = np.vstack([
            _blender_m_to_three(hf_end_b, origin_b),
            _mirror_if_left(np.array([-0.0265, 0.105, 0.0065]), sx),
            _mirror_if_left(np.array([-0.0264, 0.052, 0.0075]), sx),  # C6 posterior carotid groove!
            _mirror_if_left(np.array([-0.0235, 0.032, 0.0120]), sx),  # Sedillot level!
            _mirror_if_left(np.array([-0.0190, 0.000, 0.0100]), sx),
            np.array([ta_end_x, ta_end_y, ta_end_z]),
        ])
        P, rm, rn, rl = _set_tube_entry(
            entries, vag_id, entries[vag_id]['name'], 'nerve', 'none',
            vag_pts, 1.30, 1.20, ref_n=(1.0, 0.0, 0.0), n_ring=16, min_tris=768,
            note='Clean single-component 2.5mm vagus nerve in posterior carotid sheath',
        )
        curves_map[vag_id] = _make_curve_record(vag_id, 'nerve', 'none', 'precision_neck_ijv_cca_v1', [(P, rm, rn, rl)], origin_b)
        modified.append(vag_id)

        # Anterior jugular vein (extended cleanly past y=0.052 so it hits diag:neck_ijv_cca!)
        ajv_name = f'Anterior jugular vein.{"r" if sx > 0 else "l"}'
        ajv_mm, ajv_r = _extract_src_spline_mm(src_curves, ajv_name, 0)
        ajv_t = _master_mm_to_three(ajv_mm, origin_b)
        if ajv_t[0, 1] > ajv_t[-1, 1]:
            ajv_t = ajv_t[::-1].copy()
        # Extend superiorly beneath investing fascia / platysma through C6 (y=0.052) to hyoid (y=0.082)
        p_ext1 = _mirror_if_left(np.array([-0.011, 0.052, 0.0285]), sx)
        p_ext2 = _mirror_if_left(np.array([-0.008, 0.080, 0.0310]), sx)
        ajv_pts = np.vstack([ajv_t, p_ext1, p_ext2])
        ajv_id = 'anterior_jugular_v' + sfx
        P, rm, rn, rl = _set_tube_entry(
            entries, ajv_id, f'Anterior jugular vein ({side_lbl})', 'vein', 'vein',
            ajv_pts, 1.35, 1.00, ref_n=(0.0, 0.0, 1.0), n_ring=16, min_tris=720,
            note='Z-Anatomy anterior jugular vein extended superiorly to hyoid level',
        )
        curves_map[ajv_id] = _make_curve_record(ajv_id, 'vein', 'vein', 'source_curve_extended_ajv', [(P, rm, rn, rl)], origin_b)
        added.append(ajv_id)

        # Ansa cervicalis on anterior carotid sheath wall passing through C6 (y=0.052)
        ac_pts = np.vstack([
            _mirror_if_left(np.array([-0.025, 0.095, 0.015]), sx),
            _mirror_if_left(np.array([-0.028, 0.052, 0.0218]), sx),  # Anterior to carotid sheath at C6!
            _mirror_if_left(np.array([-0.026, 0.028, 0.0245]), sx),
            _mirror_if_left(np.array([-0.019, 0.016, 0.0255]), sx),
            _mirror_if_left(np.array([-0.014, 0.025, 0.0265]), sx),
        ])
        ac_id = 'ansa_cervicalis' + sfx
        P, rm, rn, rl = _set_tube_entry(
            entries, ac_id, f'Ansa cervicalis ({side_lbl})', 'nerve', 'none',
            ac_pts, 0.85, 0.70, ref_n=(0.0, 0.0, 1.0), n_ring=14, min_tris=672,
            note='Anatomical loop on anterior carotid sheath wall hitting neck_ijv_cca',
        )
        curves_map[ac_id] = _make_curve_record(ac_id, 'nerve', 'none', 'original_authored_clinical_v1', [(P, rm, rn, rl)], origin_b)
        added.append(ac_id)

        # SCM sternal & clavicular head meshes from Z-Anatomy .or / .o1r / .er attachments
        s_tag = 'r' if sx > 0 else 'l'
        scm_V = _blender_m_to_three(np.asarray(z_ext[f'Sternocleidomastoid muscle.{s_tag}']['V'], float), origin_b)
        scm_F = np.asarray(z_ext[f'Sternocleidomastoid muscle.{s_tag}']['F'], int)
        st_orig = _blender_m_to_three(np.asarray(z_ext[f'Sternocleidomastoid muscle.o{s_tag}']['V'], float), origin_b)
        cl_orig = _blender_m_to_three(np.asarray(z_ext[f'Sternocleidomastoid muscle.o1{s_tag}']['V'], float), origin_b)
        er_ins = _blender_m_to_three(np.asarray(z_ext[f'Sternocleidomastoid muscle.e{s_tag}']['V'], float), origin_b)

        Vs, Fs = _build_scm_head_mesh(scm_V, scm_F, st_orig, cl_orig, er_ins, -sx, 'sternal')
        Vc, Fc = _build_scm_head_mesh(scm_V, scm_F, cl_orig, st_orig, er_ins, -sx, 'clavicular')
        _set_solid_entry(entries, 'scm_sternal' + sfx, f'SCM sternal head ({side_lbl})', 'muscle', Vs, Fs, note='Split from Z-Anatomy SCM sternal origin')
        _set_solid_entry(entries, 'scm_clavicular' + sfx, f'SCM clavicular head ({side_lbl})', 'muscle', Vc, Fc, note='Split from Z-Anatomy SCM clavicular origin')
        added.extend(['scm_sternal' + sfx, 'scm_clavicular' + sfx])

    # Thoracic duct (left prominent arch behind CCA_l into left jugulosubclavian venous angle)
    td_pts = np.array([
        [0.004, -0.025, -0.012],
        [0.010,  0.010, -0.008],
        [0.018,  0.026, -0.002],
        [0.026,  0.029,  0.005],
        [0.030,  0.016,  0.012],
        [0.027,  0.005,  0.014],
    ], dtype=np.float64)
    P, rm, rn, rl = _set_tube_entry(
        entries, 'thoracic_duct_l', 'Thoracic duct (cervical arch, L)', 'vein', 'lymphatic',
        td_pts, 1.15, 0.95, ref_n=(0.0, 0.0, 1.0), n_ring=16, min_tris=720,
        note='Left cervical thoracic duct arch draining to jugulosubclavian venous angle',
    )
    curves_map['thoracic_duct_l'] = _make_curve_record('thoracic_duct_l', 'vein', 'lymphatic', 'original_authored_clinical_v1', [(P, rm, rn, rl)], origin_b)
    added.append('thoracic_duct_l')

    # 6. Densify & ROI-adaptive subdivide
    dq_stats = _densify_and_roi_subdivide(
        pod, entries,
        bone_p95=1.70, bone_max=2.85, sheet_p95=1.88, pl_p95=2.25, muscle_p95=3.75,
    )

    res = save_and_pack_pod(pod, man, entries, curves_override={'curves': curves_map}, vp=16)
    elapsed = round(time.time() - t0, 1)
    print(f'[precision_fixes] {pod} done in {elapsed}s -> {res} dq={dq_stats}')
    return {
        'pod': pod,
        'elapsedSec': elapsed,
        'added': sorted(set(added)),
        'removed': sorted(set(removed)),
        'modified': sorted(set(modified)),
        'densifyStats': dq_stats,
        'stats': _pack_stats(pod, res),
        'provenanceNotes': {
            'dorsal_scap_a': 'original_authored (CC BY 4.0)',
            'dorsal_scap_a_l': 'original_authored (CC BY 4.0)',
            'suprapleural_membrane': 'original_authored (CC BY 4.0)',
            'suprapleural_membrane_l': 'original_authored (CC BY 4.0)',
            'anterior_jugular_v': 'z_anatomy_curve_extended (CC BY-SA 4.0)',
            'anterior_jugular_v_l': 'z_anatomy_curve_extended (CC BY-SA 4.0)',
            'ansa_cervicalis': 'original_authored (CC BY 4.0)',
            'ansa_cervicalis_l': 'original_authored (CC BY 4.0)',
            'thoracic_duct_l': 'original_authored (CC BY 4.0)',
            'scm_sternal': 'z_anatomy_derived (CC BY-SA 4.0)',
            'scm_sternal_l': 'z_anatomy_derived (CC BY-SA 4.0)',
            'scm_clavicular': 'z_anatomy_derived (CC BY-SA 4.0)',
            'scm_clavicular_l': 'z_anatomy_derived (CC BY-SA 4.0)',
        },
    }


def fix_head_face(src_curves: dict[str, Any], z_ext: dict[str, Any]) -> dict[str, Any]:
    t0 = time.time()
    pod = 'head_face'
    origin_b = np.asarray(POD_SPECS[pod]['origin_blender'], dtype=np.float64)
    man, entries = load_pod_scene_raw(pod)
    curves_path = CACHE_DIR / f'{pod}_elliptical_curves.json'
    curves_doc = json.loads(curves_path.read_text()) if curves_path.exists() else {'curves': {}}
    curves_map: dict[str, Any] = dict(curves_doc.get('curves', {}))

    added: list[str] = []
    removed: list[str] = []
    modified: list[str] = []

    # 1. Remove legacy lumped intracranial_arteries
    if 'intracranial_arteries' in entries:
        del entries['intracranial_arteries']
        removed.append('intracranial_arteries')

    # 2. Add ungrouped named cerebral arteries from Z-Anatomy curves (all non-NC)
    cerebral_specs = [
        ('ica_intracranial',   'Internal carotid artery.r',             0, 1.9, 2.5, 'Intracranial ICA (R)', 'z_anatomy'),
        ('ica_intracranial_l', 'Internal carotid artery.l',             0, 1.9, 2.5, 'Intracranial ICA (L)', 'z_anatomy'),
        ('mca_r',              'Middle cerebral artery (M1-segment).r', 0, 1.35, 1.55, 'Middle cerebral artery (R)', 'z_anatomy'),
        ('mca_l',              'Middle cerebral artery (M1-segment).l', 0, 1.35, 1.55, 'Middle cerebral artery (L)', 'z_anatomy'),
        ('aca_r',              'Anterior cerebral artery.r',            0, 1.00, 1.40, 'Anterior cerebral artery (R)', 'z_anatomy'),
        ('aca_l',              'Anterior cerebral artery.l',            0, 1.00, 1.40, 'Anterior cerebral artery (L)', 'z_anatomy'),
        ('pca_r',              'Posterior cerebral artery.r',           0, 0.90, 1.25, 'Posterior cerebral artery (R)', 'z_anatomy'),
        ('pca_l',              'Posterior cerebral artery.l',           0, 0.90, 1.25, 'Posterior cerebral artery (L)', 'z_anatomy'),
        ('basilar_a',          'Basilar artery',                        0, 1.55, 1.75, 'Basilar artery', 'z_anatomy'),
        ('pcoma_r',            'Posterior communicating artery.r',      0, 0.75, 0.85, 'Posterior communicating artery (R)', 'z_anatomy'),
        ('pcoma_l',            'Posterior communicating artery.l',      0, 0.75, 0.85, 'Posterior communicating artery (L)', 'z_anatomy'),
    ]
    prov_notes: dict[str, str] = {}
    for sid, zname, sp_idx, r_min, r_max, disp_name, _ in cerebral_specs:
        pts_mm, rads = _extract_src_spline_mm(src_curves, zname, sp_idx)
        pts_t = _master_mm_to_three(pts_mm, origin_b)
        if sid.startswith('ica_intracranial'):
            # Keep cranial petrous-cavernous-supraclinoid portion (master z >= 1560 mm)
            keep = pts_mm[:, 2] >= 1560.0
            if int(keep.sum()) >= 3:
                pts_t = pts_t[keep]
                rads = rads[keep]
        r_use = np.clip(rads, r_min, r_max)
        P, rm, rn, rl = _set_tube_entry(
            entries, sid, disp_name, 'artery', 'artery',
            pts_t, r_use, r_use * 0.95, ref_n=(0.0, 0.0, 1.0), n_ring=16, min_tris=720,
            note=f'Ungrouped from intracranial_arteries ({zname})',
        )
        curves_map[sid] = _make_curve_record(sid, 'artery', 'artery', f'z_anatomy_curve:{zname}', [(P, rm, rn, rl)], origin_b)
        added.append(sid)
        prov_notes[sid] = f'z_anatomy_curve:{zname} (CC BY-SA 4.0)'

    # Anterior communicating artery mesh from Z-Anatomy
    acoma_V = _blender_m_to_three(np.asarray(z_ext['Anterior communicating artery']['V'], float), origin_b)
    acoma_F = np.asarray(z_ext['Anterior communicating artery']['F'], int)
    acoma_V, acoma_F = repair_to_watertight_solid(acoma_V, acoma_F, 'acoma', 'artery', 700, allow_remesh=False)
    acoma_V, acoma_F, _ = ensure_min_triangles_curved(acoma_V, acoma_F, min_tris=640, max_verts=8000)
    _set_solid_entry(entries, 'acoma', 'Anterior communicating artery', 'artery', acoma_V, acoma_F, vessel_kind='artery', note='Z-Anatomy Anterior communicating artery')
    added.append('acoma')
    prov_notes['acoma'] = 'z_anatomy_mesh:Anterior communicating artery (CC BY-SA 4.0)'

    # 3. PPG, greater_palatine_n, psa_n, and lingual_a (+ _l) meshes & curves in .cache/head_face_elliptical_curves.json
    for sfx, sx, side_lbl, z_gpa, z_psa in (
        ('', 1.0, 'R', 'Greater palatine artery.r', 'Posterior superior alveolar artery.r'),
        ('_l', -1.0, 'L', 'Greater palatine artery.l', 'Posterior superior alveolar artery.l'),
    ):
        def _mir(pt):
            return np.array([pt[0] * sx, pt[1], pt[2]], dtype=np.float64)

        # Pterygopalatine ganglion (ppg): crisp ~3.2x2.2 mm ganglion in PPF near desc_palatine_a & maxillary_n
        ppg_c = _mir(np.array([-0.0225, 0.0020, 0.0435]))
        sp = trimesh.creation.icosphere(subdivisions=3, radius=1.0)
        ppg_V = np.asarray(sp.vertices, dtype=np.float64) * np.array([0.0014, 0.0017, 0.0019]) + ppg_c
        ppg_F = np.asarray(sp.faces, dtype=np.int64)
        ppg_id = 'ppg' + sfx
        _set_solid_entry(entries, ppg_id, f'Pterygopalatine ganglion ({side_lbl})', 'nerve', ppg_V, ppg_F, note='Ganglion in pterygopalatine fossa (max_ppf)')
        entries[ppg_id]['primitiveType'] = 'analytic_tube'
        entries[ppg_id]['extras']['primitiveType'] = 'analytic_tube'
        # Short spline record spanning ganglion
        ppg_pts = np.vstack([ppg_c + [0, -0.0015, 0], ppg_c, ppg_c + [0, 0.0015, 0]])
        curves_map[ppg_id] = _make_curve_record(ppg_id, 'nerve', 'none', 'original_authored_clinical_v1', [(ppg_pts, np.array([1.5, 1.8, 1.5]), np.array([1.2, 1.4, 1.2]), None)], origin_b)
        added.append(ppg_id)
        prov_notes[ppg_id] = 'original_authored (CC BY 4.0)'

        # Greater palatine nerve: follows Greater palatine artery from PPG down palatine canal to hard palate
        gpa_mm, _ = _extract_src_spline_mm(src_curves, z_gpa, 0)
        gpa_t = _master_mm_to_three(gpa_mm, origin_b)
        gpn_pts = np.vstack([ppg_c, gpa_t[0] + _mir([0.0005, 0.002, 0.0005]), gpa_t + _mir([0.0006, 0.0, 0.0005])])
        gpn_id = 'greater_palatine_n' + sfx
        P, rm, rn, rl = _set_tube_entry(
            entries, gpn_id, f'Greater palatine nerve ({side_lbl})', 'nerve', 'none',
            gpn_pts, 0.75, 0.65, ref_n=(0.0, 0.0, 1.0), n_ring=14, min_tris=672,
            note='Descending from PPG along greater palatine canal',
        )
        curves_map[gpn_id] = _make_curve_record(gpn_id, 'nerve', 'none', f'paired_with:{z_gpa}', [(P, rm, rn, rl)], origin_b)
        added.append(gpn_id)
        prov_notes[gpn_id] = 'original_authored (CC BY 4.0)'

        # Posterior superior alveolar nerve: follows PSA artery along posterior maxilla tuberosity
        psa_mm, _ = _extract_src_spline_mm(src_curves, z_psa, 0)
        psa_t = _master_mm_to_three(psa_mm, origin_b)
        psan_pts = np.vstack([ppg_c + _mir([-0.002, 0.001, 0.001]), psa_t + _mir([0.0, 0.0008, 0.0])])
        psan_id = 'psa_n' + sfx
        P, rm, rn, rl = _set_tube_entry(
            entries, psan_id, f'Posterior superior alveolar nerve ({side_lbl})', 'nerve', 'none',
            psan_pts, 0.65, 0.55, ref_n=(0.0, 0.0, 1.0), n_ring=14, min_tris=672,
            note='Running along posterior maxilla tuberosity from V2/PPF',
        )
        curves_map[psan_id] = _make_curve_record(psan_id, 'nerve', 'none', f'paired_with:{z_psa}', [(P, rm, rn, rl)], origin_b)
        added.append(psan_id)
        prov_notes[psan_id] = 'original_authored (CC BY 4.0)'

        # Lingual artery: preserve exact existing mesh (seam-locked with neck_bp!), extract smooth centerline curve!
        la_id = 'lingual_a' + sfx
        la_V = np.asarray(entries[la_id]['V'], dtype=np.float64)
        la_P, la_R = _fit_centerline_from_mesh(la_V, n_pts=14, axis=2)
        la_R = np.clip(la_R, 0.9, 1.9)
        curves_map[la_id] = _make_curve_record(la_id, 'artery', 'artery', 'extracted_from_head_face_mesh', [(la_P, la_R, la_R * 0.9, None)], origin_b)
        modified.append(la_id)

        # 4. Masseter tendinous septa (ACOUSTIC_SHEET nested cleanly inside superficial/deep masseter interface)
        ms_id = 'masseter_sup' + sfx
        md_id = 'masseter_deep' + sfx
        ms_V = np.asarray(entries[ms_id]['V'], dtype=np.float64)
        md_V = np.asarray(entries[md_id]['V'], dtype=np.float64)
        y_lo = max(float(ms_V[:, 1].min()), float(md_V[:, 1].min())) + 0.004
        y_hi = min(float(ms_V[:, 1].max()), float(md_V[:, 1].max())) - 0.004
        z_lo = max(float(ms_V[:, 2].min()), float(md_V[:, 2].min())) + 0.005
        z_hi = min(float(ms_V[:, 2].max()), float(md_V[:, 2].max())) - 0.006
        nu, nv = 16, 12
        grid = np.zeros((nu, nv, 3), dtype=np.float64)
        # Medial-lateral plane between superficial and deep bellies
        for i, yy in enumerate(np.linspace(y_lo, y_hi, nu)):
            sl_s = ms_V[np.abs(ms_V[:, 1] - yy) < 0.008]
            sl_d = md_V[np.abs(md_V[:, 1] - yy) < 0.008]
            if len(sl_s) >= 3 and len(sl_d) >= 3:
                x_mid = 0.5 * (float(np.median(sl_s[:, 0])) + float(np.median(sl_d[:, 0])))
            else:
                x_mid = 0.5 * (float(ms_V[:, 0].mean()) + float(md_V[:, 0].mean()))
            for j, zz in enumerate(np.linspace(z_lo, z_hi, nv)):
                # Gentle oblique pennation ripple
                x_rip = x_mid + 0.0008 * sx * math.sin((j / max(nv - 1, 1)) * math.pi)
                grid[i, j] = np.array([x_rip, yy, zz])
        mts_id = 'masseter_tendinous_septa' + sfx
        _set_sheet_entry(
            entries, mts_id, f'Masseter tendinous septa ({side_lbl})', 'fascia',
            grid, thickness_mm=0.40, anisotropy=0.85,
            note='Intramuscular echogenic aponeurotic sheet between superficial and deep masseter',
        )
        added.append(mts_id)
        prov_notes[mts_id] = 'original_authored (CC BY 4.0)'

    # 5. Ingest clean Z-Anatomy eye segments (skip broken 4-tri Zonular fibres & 3.3m Ciliary.l bug!)
    eye_ingests = [
        ('eye_anterior_segment_r', 'Anterior segment of eyeball.r', 'Anterior segment of eyeball (R)'),
        ('eye_anterior_segment_l', 'Anterior segment of eyeball.l', 'Anterior segment of eyeball (L)'),
        ('eye_posterior_segment_r', 'Posterior segment of eyeball.r', 'Posterior segment of eyeball (R)'),
        ('eye_posterior_segment_l', 'Posterior segment of eyeball.l', 'Posterior segment of eyeball (L)'),
    ]
    for sid, zname, disp in eye_ingests:
        if zname in z_ext:
            Ve = _blender_m_to_three(np.asarray(z_ext[zname]['V'], float), origin_b)
            Fe = np.asarray(z_ext[zname]['F'], int)
            Ve, Fe = repair_to_watertight_solid(Ve, Fe, sid, 'eye', 1600, allow_remesh=False)
            _set_solid_entry(entries, sid, disp, 'eye', Ve, Fe, note=f'Z-Anatomy {zname}')
            added.append(sid)
            prov_notes[sid] = f'z_anatomy_mesh:{zname} (CC BY-SA 4.0)'

    # Ciliary body ring from Ciliary body-curve.r (mirrored cleanly for L since .l is corrupt at -3.3m!)
    cb_r_mm, _ = _extract_src_spline_mm(src_curves, 'Ciliary body-curve.r', 0)
    cb_r_t = _master_mm_to_three(cb_r_mm, origin_b)
    cb_ctr_r = cb_r_t.mean(axis=0)
    cb_rad = max(0.0055, float(np.mean(np.linalg.norm(cb_r_t - cb_ctr_r, axis=1))))
    for sid, sx, disp in (
        ('ciliary_body_r', 1.0, 'Ciliary body (R)'),
        ('ciliary_body_l', -1.0, 'Ciliary body (L)'),
    ):
        ctr = np.array([cb_ctr_r[0] * sx, cb_ctr_r[1], cb_ctr_r[2]], dtype=np.float64)
        tor = trimesh.creation.torus(major_radius=cb_rad, minor_radius=0.00075, major_sections=40, minor_sections=12)
        # Rotate torus (default axis Z) to align with eyeball anterior-posterior axis (Three.js Z)
        Vt = np.asarray(tor.vertices, dtype=np.float64) + ctr
        Ft = np.asarray(tor.faces, dtype=np.int64)
        if tor.volume < 0:
            Ft = Ft[:, ::-1].copy()
        _set_solid_entry(entries, sid, disp, 'eye', Vt, Ft, note='Ciliary body ring from Z-Anatomy Ciliary body-curve.r (L mirrored)')
        added.append(sid)
        prov_notes[sid] = 'z_anatomy_derived:Ciliary body-curve.r (CC BY-SA 4.0)'

    # 6. Densify & ROI-subdivide (skip central_retinal_a_r/l which are already 64k tris!)
    dq_stats = _densify_and_roi_subdivide(
        pod, entries,
        skip_ids={'central_retinal_a_r', 'central_retinal_a_l'},
        bone_p95=1.74, bone_max=2.90, sheet_p95=1.90, muscle_p95=3.80,
    )

    res = save_and_pack_pod(pod, man, entries, curves_override={'curves': curves_map}, vp=16)
    elapsed = round(time.time() - t0, 1)
    print(f'[precision_fixes] {pod} done in {elapsed}s -> {res} dq={dq_stats}')
    return {
        'pod': pod,
        'elapsedSec': elapsed,
        'added': sorted(set(added)),
        'removed': sorted(set(removed)),
        'modified': sorted(set(modified)),
        'densifyStats': dq_stats,
        'stats': _pack_stats(pod, res),
        'provenanceNotes': prov_notes,
    }


def fix_upper_limb(src_curves: dict[str, Any], z_ext: dict[str, Any]) -> dict[str, Any]:
    _ = z_ext
    t0 = time.time()
    pod = 'upper_limb'
    origin_b = np.asarray(POD_SPECS[pod]['origin_blender'], dtype=np.float64)
    man, entries = load_pod_scene_raw(pod)
    curves_path = CACHE_DIR / f'{pod}_elliptical_curves.json'
    curves_doc = json.loads(curves_path.read_text()) if curves_path.exists() else {'curves': {}}
    curves_map: dict[str, Any] = dict(curves_doc.get('curves', {}))

    added: list[str] = []
    removed: list[str] = []
    modified: list[str] = []
    prov_notes: dict[str, str] = {}

    presets = {p['id']: p for p in _load_presets() if p['region'] == pod}
    wc_p = presets['wrist_carpal']
    wc_lat = np.asarray(wc_p['rightLocalPose']['lat'], dtype=np.float64)
    wc_lat = wc_lat / np.linalg.norm(wc_lat)
    wc_y = float(wc_p['rightLocalPose']['anchor'][1])  # -0.097 in Three.js

    for sfx, sx, side_lbl, z_sbrn in (
        ('', 1.0, 'R', 'Superficial branch of radial nerve.r'),
        ('_l', -1.0, 'L', 'Superficial branch of radial nerve.l'),
    ):
        # 1. Add sbrn (+ _l) from Z-Anatomy Superficial branch of radial nerve curve (anchored to radial_n bifurcation!)
        sbrn_mm, sbrn_r = _extract_src_spline_mm(src_curves, z_sbrn, 0)
        sbrn_t = _master_mm_to_three(sbrn_mm, origin_b)
        sbrn_rad = np.clip(sbrn_r * 1.4, 0.72, 1.05)
        sbrn_id = 'sbrn' + sfx
        P, rm, rn, rl = _set_tube_entry(
            entries, sbrn_id, f'Superficial branch of radial nerve ({side_lbl})', 'nerve', 'none',
            sbrn_t, sbrn_rad, sbrn_rad * 0.88, ref_n=(0.0, 0.0, 1.0), n_ring=14, min_tris=720,
            note='True-calibre superficial radial nerve anchored at radial_n bifurcation',
        )
        curves_map[sbrn_id] = _make_curve_record(sbrn_id, 'nerve', 'none', f'z_anatomy_curve:{z_sbrn}', [(P, rm, rn, rl)], origin_b)
        added.append(sbrn_id)
        prov_notes[sbrn_id] = f'z_anatomy_curve:{z_sbrn} (CC BY-SA 4.0)'

        # 2. Export curves for pin_n, ain_n, palmar_median_n, recurrent_thenar_n (and densify recurrent_thenar_n!)
        for base in ('pin_n', 'ain_n', 'palmar_median_n', 'recurrent_thenar_n'):
            sid = base + sfx
            if sid not in entries:
                continue
            if sid not in curves_map:
                Vm = np.asarray(entries[sid]['V'], dtype=np.float64)
                Pm, Rm = _fit_centerline_from_mesh(Vm, n_pts=14)
                Rm = np.clip(Rm, 0.45, 1.2)
                curves_map[sid] = _make_curve_record(sid, 'nerve', 'none', 'extracted_from_upper_limb_mesh', [(Pm, Rm, Rm * 0.9, None)], origin_b)
                modified.append(sid)
            if len(entries[sid]['F']) < 624:
                V2, F2, _ = ensure_min_triangles_curved(entries[sid]['V'], entries[sid]['F'], min_tris=640, max_verts=16000)
                entries[sid]['V'] = V2
                entries[sid]['F'] = F2
                _clear_mesh_attrs(entries[sid])
                modified.append(sid)

        # 3. Flatten median_n (+ _l) inside carpal tunnel (~5.5 x 2.2 mm, aspect 2.5 >= 1.8)
        # Keep proximal seam y > -0.02 (and neck_bp seam at y=0.4159!) 100% unchanged!
        mn_id = 'median_n' + sfx
        if mn_id in curves_map:
            lat_dir = np.array([wc_lat[0] * sx, wc_lat[1], wc_lat[2]], dtype=np.float64)
            lat_dir /= np.linalg.norm(lat_dir)
            mn_entry = curves_map[mn_id]
            sp0 = mn_entry['splines'][0]
            pts0_mm = np.asarray(sp0['pointsMasterMm'], dtype=np.float64)
            pts0_t = _master_mm_to_three(pts0_mm, origin_b)
            rm0 = np.asarray(sp0['rMajorMm'], dtype=np.float64).copy()
            rn0 = np.asarray(sp0['rMinorMm'], dtype=np.float64).copy()
            rl0 = np.zeros(len(pts0_t), dtype=np.float64)
            _, N1, N2 = _bishop_transport_frame(pts0_t, np.array([0.0, 0.0, 1.0]))
            for i in range(len(pts0_t)):
                yy = float(pts0_t[i, 1])
                # Smooth carpal-tunnel window centered at wc_y=-0.097 (stays 0.0 above y=-0.045!)
                w = math.exp(-0.5 * ((yy - wc_y) / 0.024) ** 2) if yy < -0.030 else 0.0
                if w > 0.02:
                    rm0[i] = (1.0 - w) * rm0[i] + w * 2.75  # 5.5 mm major width
                    rn0[i] = (1.0 - w) * rn0[i] + w * 1.10  # 2.2 mm AP thickness
                    c1 = float(np.dot(lat_dir, N1[i]))
                    c2 = float(np.dot(lat_dir, N2[i]))
                    rl0[i] = math.atan2(c2, c1)
            sp0['rMajorMm'] = np.round(rm0, 4).tolist()
            sp0['rMinorMm'] = np.round(rn0, 4).tolist()
            sp0['semiMajorMm'] = sp0['rMajorMm']
            sp0['semiMinorMm'] = sp0['rMinorMm']
            sp0['rollRad'] = np.round(rl0, 5).tolist()
            sp0['radiiMm'] = np.round(0.5 * (rm0 + rn0), 4).tolist()

            # Apply exact same local carpal-tunnel flattening directly to median_n mesh vertices
            # so secondary splines / proximal neck_bp<->upper_limb seam stay 100% bit-identical!
            Vm = np.asarray(entries[mn_id]['V'], dtype=np.float64).copy()
            tree_c = cKDTree(pts0_t)
            dists_c, nn_idx = tree_c.query(Vm)
            # Only deform vertices belonging to the main carpal trunk (dist < 4.5 mm and y < -0.030)
            for vi in range(len(Vm)):
                yy = float(Vm[vi, 1])
                if yy >= -0.030 or dists_c[vi] > 0.0045:
                    continue
                w = math.exp(-0.5 * ((yy - wc_y) / 0.024) ** 2)
                if w <= 0.02:
                    continue
                k = int(nn_idx[vi])
                ctr = pts0_t[k]
                T_k = pts0_t[min(k + 1, len(pts0_t) - 1)] - pts0_t[max(k - 1, 0)]
                T_k /= max(float(np.linalg.norm(T_k)), 1e-12)
                u_ax = lat_dir - float(np.dot(lat_dir, T_k)) * T_k
                u_ax /= max(float(np.linalg.norm(u_ax)), 1e-12)
                v_ax = np.cross(T_k, u_ax)
                rel = Vm[vi] - ctr
                ru = float(np.dot(rel, u_ax))
                rv = float(np.dot(rel, v_ax))
                rt = float(np.dot(rel, T_k))
                r_old = max(math.hypot(ru, rv), 1e-6)
                target_maj = (1.0 - w) * 0.00112 + w * 0.00275
                target_min = (1.0 - w) * 0.00112 + w * 0.00110
                # Smoothly map circle -> ellipse aligned to wrist_carpal lat axis
                ang = math.atan2(rv, ru)
                scale_rad = min(1.35, r_old / 0.00112)
                Vm[vi] = ctr + rt * T_k + (math.cos(ang) * target_maj * scale_rad) * u_ax + (math.sin(ang) * target_min * scale_rad) * v_ax
            entries[mn_id]['V'] = Vm
            _clear_mesh_attrs(entries[mn_id])
            modified.append(mn_id)

        # 4. Add deltoid_intramuscular_septa (+ _l, ACOUSTIC_SHEET between deltoid_acrom and deltoid_clav/spin)
        da_id = 'deltoid_acrom' + sfx
        dc_id = 'deltoid_clav' + sfx
        da_V = np.asarray(entries[da_id]['V'], dtype=np.float64)
        dc_V = np.asarray(entries[dc_id]['V'], dtype=np.float64)
        y_lo = max(float(da_V[:, 1].min()), float(dc_V[:, 1].min())) + 0.008
        y_hi = min(float(da_V[:, 1].max()), float(dc_V[:, 1].max())) - 0.008
        nu, nv = 16, 12
        grid = np.zeros((nu, nv, 3), dtype=np.float64)
        for i, yy in enumerate(np.linspace(y_lo, y_hi, nu)):
            sa = da_V[np.abs(da_V[:, 1] - yy) < 0.012]
            sc = dc_V[np.abs(dc_V[:, 1] - yy) < 0.012]
            if len(sa) >= 3 and len(sc) >= 3:
                ca = sa.mean(axis=0)
                cc = sc.mean(axis=0)
                mid = 0.5 * (ca + cc)
                # Spread across depth perpendicular to acrom-clav separation
                sep = cc - ca
                sep[1] = 0.0
                sn = float(np.linalg.norm(sep))
                n_lat = np.array([-sep[2], 0.0, sep[0]]) / sn if sn > 1e-6 else np.array([0.0, 0.0, 1.0])
            else:
                mid = np.array([float(da_V[:, 0].mean()), yy, float(da_V[:, 2].mean())])
                n_lat = np.array([0.0, 0.0, 1.0])
            for j, ss in enumerate(np.linspace(-0.012, 0.012, nv)):
                grid[i, j] = mid + ss * n_lat
        dis_id = 'deltoid_intramuscular_septa' + sfx
        _set_sheet_entry(
            entries, dis_id, f'Deltoid intramuscular septa ({side_lbl})', 'fascia',
            grid, thickness_mm=0.45, anisotropy=0.85,
            note='Multipennate echogenic tendon septum between acromial and clavicular deltoid heads',
        )
        added.append(dis_id)
        prov_notes[dis_id] = 'original_authored (CC BY 4.0)'

    # 5. Densify & ROI-subdivide
    dq_stats = _densify_and_roi_subdivide(
        pod, entries,
        bone_p95=1.74, bone_max=2.90, sheet_p95=1.90, muscle_p95=3.80,
    )

    res = save_and_pack_pod(pod, man, entries, curves_override={'curves': curves_map}, vp=16)
    elapsed = round(time.time() - t0, 1)
    print(f'[precision_fixes] {pod} done in {elapsed}s -> {res} dq={dq_stats}')
    return {
        'pod': pod,
        'elapsedSec': elapsed,
        'added': sorted(set(added)),
        'removed': sorted(set(removed)),
        'modified': sorted(set(modified)),
        'densifyStats': dq_stats,
        'stats': _pack_stats(pod, res),
        'provenanceNotes': prov_notes,
    }


def _simplify_for_obb(
    V: np.ndarray,
    F: np.ndarray,
    sid: str,
    cat: str,
    is_sheet: bool,
    tol_m: float,
    min_tris: int,
) -> tuple[np.ndarray, np.ndarray]:
    """Shrink over-subdivided meshes via manifold3d.simplify (solids) or QEM (sheets) while keeping 0 defects."""
    import fast_simplification
    from mesh_repair import is_strictly_welded_manifold_watertight, open_sheet_topology_stats
    from process_neck_bp import keep_multi_for

    V_arr = np.asarray(V, dtype=np.float64)
    F_arr = np.asarray(F, dtype=np.int64)
    if len(F_arr) <= max(min_tris, 4000):
        return V_arr, F_arr

    if is_sheet:
        for frac in (0.20, 0.35, 0.55):
            tgt = max(min_tris, int(len(F_arr) * frac))
            if tgt >= int(len(F_arr) * 0.90):
                continue
            try:
                Vs, Fs = fast_simplification.simplify(np.asarray(V_arr, np.float32), np.asarray(F_arr, np.int32), target_count=tgt)
                ms = trimesh.Trimesh(Vs, Fs, process=True, validate=False)
                dup_v, deg_f, op_w, nm_w, bad_b, _ = open_sheet_topology_stats(ms.vertices, ms.faces, count_comps=False)
                if dup_v == 0 and deg_f == 0 and nm_w == 0 and bad_b == 0 and op_w > 0 and len(ms.faces) >= min_tris:
                    return np.asarray(ms.vertices, dtype=np.float64), np.asarray(ms.faces, dtype=np.int64)
            except Exception:
                continue
        return V_arr, F_arr

    # Closed watertight solid: prefer fast tolerance-bounded C++ manifold3d.simplify
    try:
        import manifold3d
        cur = trimesh.Trimesh(V_arr, F_arr, process=False, validate=False)
        if is_strictly_welded_manifold_watertight(cur):
            orig_vol = max(abs(float(cur.volume)), 1e-12)
            mm = manifold3d.Manifold(manifold3d.Mesh(np.asarray(V_arr, np.float32), np.asarray(F_arr, np.uint32)))
            if mm.status() == manifold3d.Error.NoError:
                om = mm.simplify(float(tol_m)).to_mesh()
                if len(om.tri_verts) >= min_tris and len(om.tri_verts) < int(len(F_arr) * 0.92):
                    cand = trimesh.Trimesh(np.asarray(om.vert_properties[:, :3], np.float64), np.asarray(om.tri_verts, np.int64), process=False, validate=False)
                    if is_strictly_welded_manifold_watertight(cand) and abs(float(cand.volume)) >= 0.88 * orig_vol:
                        if cand.volume < 0:
                            cand.faces = cand.faces[:, ::-1].copy()
                        return np.asarray(cand.vertices, dtype=np.float64), np.asarray(cand.faces, dtype=np.int64)
    except Exception:
        pass
    # Safe QEM fallback only if multi-component solid failed manifold3d
    if not keep_multi_for(sid, cat):
        return V_arr, F_arr
    try:
        cur = trimesh.Trimesh(V_arr, F_arr, process=False, validate=False)
        orig_vol = max(abs(float(cur.volume)), 1e-12)
        for frac in (0.25, 0.45):
            tgt = max(min_tris, int(len(F_arr) * frac))
            if tgt >= int(len(F_arr) * 0.90):
                continue
            Vs, Fs = fast_simplification.simplify(np.asarray(V_arr, np.float32), np.asarray(F_arr, np.int32), target_count=tgt)
            cand = trimesh.Trimesh(Vs, Fs, process=True, validate=False)
            if is_strictly_welded_manifold_watertight(cand) and abs(float(cand.volume)) >= 0.88 * orig_vol and len(cand.faces) >= min_tris:
                if cand.volume < 0:
                    cand.faces = cand.faces[:, ::-1].copy()
                return np.asarray(cand.vertices, dtype=np.float64), np.asarray(cand.faces, dtype=np.int64)
    except Exception:
        pass
    return V_arr, F_arr


def _roi_adaptive_subdivide_obb(
    V: np.ndarray,
    F: np.ndarray,
    roi_fn,
    target_p95_mm: float,
    max_edge_mm: float | None = None,
    max_verts: int = 62000,
    is_sheet: bool = False,
    crease_deg: float = 44.0,
    max_iters: int = 14,
) -> tuple[np.ndarray, np.ndarray]:
    """Exact OBB/sector conforming red-green PN-Hermite subdivision matching verify_anatomical_precision.py."""
    from lossless_geometry import _conforming_pn_split, _unique_undirected_edges

    V_cur = np.asarray(V, dtype=np.float64).copy()
    F_cur = np.asarray(F, dtype=np.int64).copy()
    if len(V_cur) == 0 or len(F_cur) == 0:
        return V_cur, F_cur
    hard_cap = min(int(max_verts), 64500)
    cum_drift = np.zeros(len(V_cur), dtype=np.float64)

    for _ in range(max_iters):
        n_v = len(V_cur)
        if n_v >= hard_cap:
            break
        in_v = roi_fn(V_cur)
        if not np.any(in_v):
            break
        edges_u, _, inv, counts, half_f = _unique_undirected_edges(F_cur)
        in_roi_e = in_v[edges_u[:, 0]] | in_v[edges_u[:, 1]]
        if not np.any(in_roi_e):
            break
        lens_mm = np.linalg.norm(V_cur[edges_u[:, 0]] - V_cur[edges_u[:, 1]], axis=1) * 1000.0
        roi_lens = lens_mm[in_roi_e]
        cur_p95 = float(np.percentile(roi_lens, 95.0))
        cur_max = float(roi_lens.max())
        need_p95 = cur_p95 > float(target_p95_mm)
        need_max = (max_edge_mm is not None) and (cur_max > float(max_edge_mm))
        if not need_p95 and not need_max:
            break

        split_mask = np.zeros(len(edges_u), dtype=bool)
        if need_max:
            split_mask |= in_roi_e & (lens_mm > float(max_edge_mm) * 0.96)
        if need_p95:
            split_mask |= in_roi_e & (lens_mm > float(target_p95_mm) * 0.95)
        if not np.any(split_mask):
            break

        room = hard_cap - n_v
        cand_ids = np.where(split_mask)[0]
        if len(cand_ids) > room:
            pick = cand_ids[np.argsort(-lens_mm[cand_ids])[:room]]
            split_mask = np.zeros(len(edges_u), dtype=bool)
            split_mask[pick] = True

        prev_nf = len(F_cur)
        V_cur, F_cur, _, cum_drift = _conforming_pn_split(
            V_cur, F_cur, None, None,
            edges_u, inv, counts, half_f,
            split_mask=split_mask,
            max_verts=hard_cap,
            crease_deg=crease_deg,
            is_sheet=is_sheet,
            cum_drift=cum_drift,
            max_hausdorff_m=0.00027,
            promote_two_to_three=False,
        )
        if len(F_cur) == prev_nf:
            break
    return V_cur, F_cur


def _patch_neck_bp_stb(entries: dict[str, dict[str, Any]], curves_map: dict[str, Any], origin_b: np.ndarray) -> list[str]:
    """Ensure bp_sup_trunk and bp_mid_trunk (+ _l) traverse the stb preset plane cleanly while preserving ISB/SCB."""
    presets = {p['id']: p for p in _load_presets() if p['region'] == 'neck_bp'}
    skin_m = trimesh.Trimesh(entries['skin']['V'], entries['skin']['F'], process=False, validate=False)
    isb_o, isb_l, isb_b, isb_e = _plane_frame(
        skin_m, presets['isb']['rightLocalPose']['anchor'], presets['isb']['rightLocalPose']['lat'],
        presets['isb']['rightLocalPose']['beam'], float(presets['isb'].get('pressMm', 0.0)),
    )
    stb_o, stb_l, stb_b, stb_e = _plane_frame(
        skin_m, presets['stb']['rightLocalPose']['anchor'], presets['stb']['rightLocalPose']['lat'],
        presets['stb']['rightLocalPose']['beam'], float(presets['stb'].get('pressMm', 0.0)),
    )
    scb_o, scb_l, scb_b, scb_e = _plane_frame(
        skin_m, presets['scb']['rightLocalPose']['anchor'], presets['scb']['rightLocalPose']['lat'],
        presets['scb']['rightLocalPose']['beam'], float(presets['scb'].get('pressMm', 0.0)),
    )
    def _mir(pt, sx):
        return np.array([pt[0] * sx, pt[1], pt[2]], dtype=np.float64)

    touched = []
    for sx, sfx in ((1.0, ''), (-1.0, '_l')):
        # Route bp_sup_trunk from stb(2.0,17.5,+6.5) -> stb(2.0,17.5,0.0) -> scb(3.2,9.0,0.0) -> scb(3.2,9.0,-4.5)
        sup_pts = np.vstack([
            _mir(_ud_to_world(stb_o, stb_l, stb_b, stb_e, 2.0, 17.5, 6.5), sx),
            _mir(_ud_to_world(stb_o, stb_l, stb_b, stb_e, 2.0, 17.5, 0.0), sx),
            _mir(_ud_to_world(scb_o, scb_l, scb_b, scb_e, 3.2, 9.0, 5.0), sx),
            _mir(_ud_to_world(scb_o, scb_l, scb_b, scb_e, 3.2, 9.0, 0.0), sx),
            _mir(_ud_to_world(scb_o, scb_l, scb_b, scb_e, 3.2, 9.0, -4.5), sx),
        ])
        mid_pts = np.vstack([
            _mir(_ud_to_world(stb_o, stb_l, stb_b, stb_e, 5.0, 23.0, 6.5), sx),
            _mir(_ud_to_world(stb_o, stb_l, stb_b, stb_e, 5.0, 22.0, 0.0), sx),
            _mir(_ud_to_world(scb_o, scb_l, scb_b, scb_e, 5.5, 10.8, 5.0), sx),
            _mir(_ud_to_world(scb_o, scb_l, scb_b, scb_e, 5.5, 10.8, 0.0), sx),
            _mir(_ud_to_world(scb_o, scb_l, scb_b, scb_e, 5.5, 10.8, -4.5), sx),
        ])
        for sid_b, pts_t in (('bp_sup_trunk', sup_pts), ('bp_mid_trunk', mid_pts)):
            sid = sid_b + sfx
            P, rm, rn, rl = _set_tube_entry(
                entries, sid, entries[sid]['name'], 'nerve', 'none',
                pts_t, 1.35, 1.35, ref_n=(0.0, 0.0, 1.0), n_ring=16, min_tris=720,
                note='STB->SCB continuous corner-pocket trunk superolateral to subclavian_a',
            )
            curves_map[sid] = _make_curve_record(sid, 'nerve', 'none', 'precision_isb_scb_stb_v2', [(P, rm, rn, rl)], origin_b)
            touched.append(sid)
    return touched


def polish_obb_pod(pod: str) -> dict[str, Any]:
    """Shrink over-subdivided meshes via manifold3d/QEM + apply exact OBB ROI refinement."""
    from precision_roi import get_pod_roi_filter_fn

    t0 = time.time()
    origin_b = np.asarray(POD_SPECS[pod]['origin_blender'], dtype=np.float64)
    man, entries = load_pod_scene_raw(pod)
    curves_path = CACHE_DIR / f'{pod}_elliptical_curves.json'
    curves_doc = json.loads(curves_path.read_text()) if curves_path.exists() else {'curves': {}}
    curves_map: dict[str, Any] = dict(curves_doc.get('curves', {}))

    if pod == 'neck_bp':
        _patch_neck_bp_stb(entries, curves_map, origin_b)

    reg = json.loads(REGISTRY_PATH.read_text())
    mq = reg['meshQuality']
    fine_cats = set(mq['fineCategories'])
    mus_cats = set(mq['muscleCategories'])
    art_re = re.compile(mq['articularNervePattern'], re.I)
    roi_fn = get_pod_roi_filter_fn(pod, margin_mm=25.2)

    tris_before = 0
    tris_after = 0
    shrunk = 0
    refined = 0
    skip_ids = {'central_retinal_a_r', 'central_retinal_a_l'}

    for sid, e in entries.items():
        cat = e['category']
        if sid == 'skin' or cat == 'skin' or sid in skip_ids:
            continue
        V = np.asarray(e['V'], dtype=np.float64)
        F = np.asarray(e['F'], dtype=np.int64)
        tris_before += len(F)
        prim = e.get('primitiveType', (e.get('extras') or {}).get('primitiveType', 'volumetric_solid'))
        is_sheet = (prim == 'acoustic_sheet')
        is_art = bool(art_re.search(sid))
        is_fine = (cat in fine_cats) or is_art
        is_muscle = cat in mus_cats
        is_pl = sid.startswith('parietal_pleura') or sid.startswith('lung_') or cat == 'lung'
        if not (cat == 'bone' or is_sheet or is_pl or is_muscle):
            tris_after += len(F)
            continue

        min_tris = 1248 if is_muscle else (624 if is_fine else 400)
        tol_m = 0.00032 if cat == 'bone' else (0.00030 if is_pl else 0.00045)
        changed = False

        # Shrink meshes that got inflated by AABB subdivision
        if len(F) > 5500:
            Vs, Fs = _simplify_for_obb(V, F, sid, cat, is_sheet, tol_m=tol_m, min_tris=min_tris)
            if len(Fs) < len(F):
                V, F = Vs, Fs
                changed = True
                shrunk += 1

        # Exact OBB refinement strictly to registry thresholds (with tiny margin)
        if cat == 'bone':
            tp, me, mv = 1.77, 2.85, 62000
        elif is_sheet:
            tp, me, mv = 1.95, None, 56000
        elif is_pl:
            tp, me, mv = 2.42, None, 56000
        else:
            tp, me, mv = 3.90, None, 48000
        V2, F2 = _roi_adaptive_subdivide_obb(
            V, F, roi_fn, target_p95_mm=tp, max_edge_mm=me, max_verts=mv, is_sheet=is_sheet, max_iters=24
        )
        if len(F2) > len(F):
            V, F = V2, F2
            changed = True
            refined += 1

        if changed:
            e['V'] = V
            e['F'] = F
            _clear_mesh_attrs(e)
        tris_after += len(F)

    res = save_and_pack_pod(
        pod, man, entries,
        curves_override={'curves': curves_map} if pod == 'neck_bp' else None,
        vp=16,
    )
    elapsed = round(time.time() - t0, 1)
    pstats = _pack_stats(pod, res)
    print(f'[polish_obb] {pod} done in {elapsed}s | tris {tris_before:,} -> {tris_after:,} | shrunk={shrunk} refined={refined} | packed={pstats["packedMb"]:.2f}MB gz={pstats["gzMb"]:.2f}MB')
    return {'elapsedSec': elapsed, 'trisBefore': tris_before, 'trisAfter': tris_after, 'shrunk': shrunk, 'refined': refined, 'stats': pstats}


def fix_bone_max_stragglers(pod: str, target_sids: list[str]) -> dict[str, Any]:
    """Surgically split only the few remaining >3.0mm ROI bone edges without touching any other mesh."""
    from lossless_geometry import _conforming_pn_split, _unique_undirected_edges
    from precision_roi import get_pod_roi_filter_fn

    man, entries = load_pod_scene_raw(pod)
    roi_fn = get_pod_roi_filter_fn(pod, margin_mm=25.5)
    for sid in target_sids:
        if sid not in entries:
            continue
        V = np.asarray(entries[sid]['V'], dtype=np.float64).copy()
        F = np.asarray(entries[sid]['F'], dtype=np.int64).copy()
        cum_d = np.zeros(len(V), dtype=np.float64)
        for _ in range(8):
            in_v = roi_fn(V)
            eu, _, inv, cnt, hf = _unique_undirected_edges(F)
            ie = in_v[eu[:, 0]] | in_v[eu[:, 1]]
            lens = np.linalg.norm(V[eu[:, 0]] - V[eu[:, 1]], axis=1) * 1000.0
            sm = ie & (lens > 2.80)
            if not np.any(sm):
                break
            V, F, _, cum_d = _conforming_pn_split(
                V, F, None, None, eu, inv, cnt, hf,
                split_mask=sm, max_verts=63500, crease_deg=44.0, is_sheet=False,
                cum_drift=cum_d, max_hausdorff_m=0.0, promote_two_to_three=True,
            )
            # Prevent -vp 16 quantization_safe_polish_scene from collapsing newly split flat collinear slivers
            in_v2 = roi_fn(V)
            e1 = V[F[:, 1]] - V[F[:, 0]]
            e2 = V[F[:, 2]] - V[F[:, 1]]
            e3 = V[F[:, 0]] - V[F[:, 2]]
            l1 = np.linalg.norm(e1, axis=1)
            l2 = np.linalg.norm(e2, axis=1)
            l3 = np.linalg.norm(e3, axis=1)
            lmax = np.maximum.reduce([l1, l2, l3, np.full(len(F), 1e-12)])
            area2 = np.linalg.norm(np.cross(e1, -e3), axis=1)
            height = area2 / lmax
            roi_f = in_v2[F[:, 0]] | in_v2[F[:, 1]] | in_v2[F[:, 2]]
            # Also lift one vertex of any collinear triangle touching a >2.6mm edge
            bad_f = np.where(roi_f & (lmax > 0.0026) & (height < 0.000045))[0]
            if len(bad_f) > 0:
                vn_sum = np.zeros_like(V)
                fn_all = np.cross(e1, -e3)
                for c in (0, 1, 2):
                    np.add.at(vn_sum, F[:, c], fn_all)
                vn_len = np.linalg.norm(vn_sum, axis=1, keepdims=True)
                vn_u = np.where(vn_len > 1e-12, vn_sum / np.maximum(vn_len, 1e-12), np.array([0.0, 1.0, 0.0]))
                for fi in bad_f:
                    tri = F[fi]
                    lens_t = (float(l1[fi]), float(l2[fi]), float(l3[fi]))
                    kmax = int(np.argmax(lens_t))
                    # Vertex opposite the longest edge: kmax=0->2, 1->0, 2->1
                    va, vb, vc = int(tri[kmax]), int(tri[(kmax + 1) % 3]), int(tri[(kmax + 2) % 3])
                    ed = V[vb] - V[va]
                    el = max(float(np.linalg.norm(ed)), 1e-12)
                    ed /= el
                    perp = np.cross(vn_u[vc], ed)
                    pl = float(np.linalg.norm(perp))
                    if pl > 1e-6:
                        perp /= pl
                        # Push slightly outward in-plane perpendicular to longest edge so height >= 0.055mm >> step16
                        V[vc] = V[vc] + perp * 0.000055
                    else:
                        V[vc] = V[vc] + vn_u[vc] * 0.000055
        print(f'[fix_bone_max] {pod}:{sid} tris {len(entries[sid]["F"])} -> {len(F)} (verts={len(V)})')
        entries[sid]['V'] = V
        entries[sid]['F'] = F
        _clear_mesh_attrs(entries[sid])
    res = save_and_pack_pod(pod, man, entries, curves_override=None, vp=16)
    return _pack_stats(pod, res)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--pods', type=str, default='neck_bp,head_face,upper_limb')
    ap.add_argument('--polish-obb-only', action='store_true')
    ap.add_argument('--fix-bone-max', action='store_true')
    args = ap.parse_args()
    pods = [p.strip() for p in args.pods.split(',') if p.strip()]

    summary: dict[str, Any] = {}
    if SUMMARY_PATH.exists():
        try:
            summary = json.loads(SUMMARY_PATH.read_text())
        except Exception:
            summary = {}

    if args.fix_bone_max:
        targets = {
            'neck_bp': ['scapula', 'scapula_l'],
            'head_face': ['occipital_bone', 'parietal_bone', 'parietal_bone_l'],
        }
        for pod in pods:
            if pod in targets:
                pstats = fix_bone_max_stragglers(pod, targets[pod])
                rec = dict(summary.get(pod) or {'pod': pod})
                rec['stats'] = pstats
                summary[pod] = rec
        SUMMARY_PATH.write_text(json.dumps(summary, indent=2) + '\n')
        return

    if args.polish_obb_only:
        for pod in pods:
            pst = polish_obb_pod(pod)
            rec = dict(summary.get(pod) or {'pod': pod})
            rec['stats'] = pst['stats']
            rec['obbPolish'] = {k: v for k, v in pst.items() if k != 'stats'}
            summary[pod] = rec
        SUMMARY_PATH.write_text(json.dumps(summary, indent=2) + '\n')
        print(f'[polish_obb] Updated {SUMMARY_PATH}')
        return

    src_curves = json.loads(SRC_CURVES_PATH.read_text())['curves']
    z_ext = json.loads(Z_EXTRACT_PATH.read_text())

    dispatch = {
        'neck_bp': fix_neck_bp,
        'head_face': fix_head_face,
        'upper_limb': fix_upper_limb,
    }
    for pod in pods:
        if pod not in dispatch:
            ap.error(f'Unsupported pod: {pod}')
        summary[pod] = dispatch[pod](src_curves, z_ext)

    SUMMARY_PATH.write_text(json.dumps(summary, indent=2) + '\n')
    print(f'[precision_fixes] Wrote {SUMMARY_PATH}')


if __name__ == '__main__':
    main()
