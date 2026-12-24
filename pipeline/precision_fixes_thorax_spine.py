#!/usr/bin/env python3
"""Stage 1 Step 1.3 precision geometry fixes for `thorax_abd` and `spine_pain`.

Exclusively modifies:
- .cache/thorax_abd_v1_raw.glb, public/models/thorax_abd_v1.glb, public/models/thorax_abd_v1_manifest.json
- .cache/thorax_abd_elliptical_curves.json
- .cache/spine_pain_v1_raw.glb, public/models/spine_pain_v1.glb, public/models/spine_pain_v1_manifest.json
- .cache/spine_pain_elliptical_curves.json
- .cache/precision_summary_ts.json

Preserves all 12 clean-room NLM VH Female renal meshes + renal_pyramids_r/l intact (0 CC-BY-NC).
"""
from __future__ import annotations

import gzip
import json
import math
import re
import sys
from pathlib import Path
from typing import Any

import fast_simplification
import manifold3d
import numpy as np
import trimesh
from scipy import ndimage
from scipy.interpolate import PchipInterpolator
from scipy.spatial import cKDTree
from skimage.measure import marching_cubes

PIPE_DIR = Path(__file__).resolve().parent
if str(PIPE_DIR) not in sys.path:
    sys.path.insert(0, str(PIPE_DIR))

from config import CACHE_DIR, POD_SPECS, PRESETS_MANIFEST_PATH, ROOT  # noqa: E402
from lossless_geometry import (  # noqa: E402
    _conforming_pn_split,
    _init_fl_mode,
    _unique_undirected_edges,
    build_open_grid_sheet,
    ensure_min_triangles_curved,
    simplify_solid_budget,
)
from mesh_repair import (  # noqa: E402
    is_strictly_welded_manifold_watertight,
    open_sheet_topology_stats,
    strip_nonmanifold_and_repair,
)
from precision_roi import (  # noqa: E402
    POD_PACKED_GLB,
    POD_RAW_GLB,
    get_pod_roi_filter_fn,
    load_pod_scene_raw,
    make_draped_sheet_mesh,
    make_elliptical_tube_mesh,
    save_and_pack_pod,
)

REGISTRY_PATH = PIPE_DIR / 'anatomical_verification_registry.json'
SUMMARY_OUT = CACHE_DIR / 'precision_summary_ts.json'

PROTECTED_RENAL_IDS = frozenset({
    'kidney', 'kidney_r', 'kidney_l',
    'renal_sinus_r', 'renal_sinus_l',
    'renal_pelvis_r', 'renal_pelvis_l',
    'renal_pyramids_r', 'renal_pyramids_l',
})


# ---------------------------------------------------------------------------
# Shared geometry helpers
# ---------------------------------------------------------------------------
def _make_empty_entry(
    sid: str,
    name: str,
    cat: str,
    V: np.ndarray,
    F: np.ndarray,
    attrs: dict[str, np.ndarray],
    primitive_type: str = 'volumetric_solid',
    vessel_kind: str = 'none',
    note: str = '',
    extra_meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    extras: dict[str, Any] = {
        'id': sid,
        'masterId': sid,
        'name': name,
        'category': cat,
        'primitiveType': primitive_type,
        'vesselKind': vessel_kind,
    }
    if extra_meta:
        extras.update(extra_meta)
    entry: dict[str, Any] = {
        'id': sid,
        'masterId': sid,
        'name': name,
        'category': cat,
        'primitiveType': primitive_type,
        'vesselKind': vessel_kind,
        'V': np.asarray(V, dtype=np.float64),
        'F': np.asarray(F, dtype=np.int64),
        'NORMAL': attrs.get('NORMAL'),
        'TEXCOORD_0': attrs.get('TEXCOORD_0'),
        'TEXCOORD_1': attrs.get('TEXCOORD_1'),
        'COLOR_0': attrs.get('COLOR_0'),
        'attrs': attrs,
        'extras': extras,
        'manifest': {'note': note},
    }
    for k in ('sheetThicknessMm', 'sheetAnisotropy', 'continuityId', 'layerRole', 'parentOrganId'):
        if k in extras:
            entry[k] = extras[k]
    return entry


def _update_entry_geom(entry: dict[str, Any], V: np.ndarray, F: np.ndarray) -> None:
    """Replace geometry and invalidate mismatched cached attribute arrays so save_and_pack_pod rebakes cleanly."""
    V = np.asarray(V, dtype=np.float64)
    F = np.asarray(F, dtype=np.int64)
    n_old = len(entry['V'])
    entry['V'] = V
    entry['F'] = F
    if len(V) != n_old:
        entry['NORMAL'] = None
        entry['TEXCOORD_0'] = None
        entry['TEXCOORD_1'] = None
        entry['COLOR_0'] = None
        entry['attrs'] = {}


def _to_manifold(V: np.ndarray, F: np.ndarray) -> manifold3d.Manifold:
    m = trimesh.Trimesh(np.asarray(V, np.float64), np.asarray(F, np.int64), process=False, validate=False)
    if m.is_watertight and m.volume < 0.0:
        F = F[:, ::-1].copy()
    return manifold3d.Manifold(manifold3d.Mesh(
        vert_properties=np.asarray(V, dtype=np.float32),
        tri_verts=np.asarray(F, dtype=np.uint32),
    ))


def _from_manifold(mf: manifold3d.Manifold, keep_largest: bool = True) -> tuple[np.ndarray, np.ndarray]:
    om = mf.to_mesh()
    V = np.asarray(om.vert_properties[:, :3], dtype=np.float64)
    F = np.asarray(om.tri_verts, dtype=np.int64)
    m = strip_nonmanifold_and_repair(trimesh.Trimesh(V, F, process=True, validate=False))
    if keep_largest:
        comps = [c for c in m.split(only_watertight=False) if len(c.faces) >= 4]
        if len(comps) > 1:
            m = max(comps, key=lambda c: abs(float(c.volume)) if c.is_watertight else c.area)
    if m.is_watertight and m.volume < 0.0:
        m.faces = m.faces[:, ::-1].copy()
    return np.asarray(m.vertices, dtype=np.float64), np.asarray(m.faces, dtype=np.int64)


def _concat_closed_parts(parts: list[tuple[np.ndarray, np.ndarray]]) -> tuple[np.ndarray, np.ndarray]:
    meshes = []
    for V, F in parts:
        mc = trimesh.Trimesh(np.asarray(V, np.float64), np.asarray(F, np.int64), process=False, validate=False)
        if mc.is_watertight and mc.volume < 0.0:
            mc.faces = mc.faces[:, ::-1].copy()
        meshes.append(mc)
    comb = trimesh.util.concatenate(meshes) if len(meshes) > 1 else meshes[0]
    return np.asarray(comb.vertices, dtype=np.float64), np.asarray(comb.faces, dtype=np.int64)


def _curve_record(
    sid: str,
    cat: str,
    splines_pts: list[np.ndarray],
    splines_rmaj_mm: list[np.ndarray | float],
    splines_rmin_mm: list[np.ndarray | float] | None = None,
    source: str = 'precision_fixes_thorax_spine',
) -> dict[str, Any]:
    rmin_list = splines_rmaj_mm if splines_rmin_mm is None else splines_rmin_mm
    splines = []
    for idx, (pts, rm, rn) in enumerate(zip(splines_pts, splines_rmaj_mm, rmin_list)):
        p = np.asarray(pts, dtype=np.float64)
        n = len(p)
        rm_a = np.full(n, float(rm)) if np.ndim(rm) == 0 else np.asarray(rm, dtype=np.float64)
        rn_a = np.full(n, float(rn)) if np.ndim(rn) == 0 else np.asarray(rn, dtype=np.float64)
        splines.append({
            'index': idx,
            'pointsThreeM': np.round(p, 6).tolist(),
            'rMajorMm': np.round(rm_a, 4).tolist(),
            'rMinorMm': np.round(rn_a, 4).tolist(),
            'rollRad': [0.0] * n,
            'refNormal': [0.0, 0.0, 1.0],
        })
    return {
        'id': sid,
        'category': cat,
        'primitiveType': 'analytic_tube',
        'vesselKind': 'none',
        'reviewedCalibreSource': source,
        'splines': splines,
    }


def _extract_ordered_centreline(V: np.ndarray, n_bins: int = 7) -> tuple[np.ndarray, float, float]:
    """Extract smooth PCA-ordered centreline and median major/minor radii (mm) from a tubular mesh."""
    pts = np.asarray(V, dtype=np.float64)
    c = pts.mean(axis=0)
    xc = pts - c
    _, evecs = np.linalg.eigh(np.cov(xc.T))
    axis = evecs[:, 2]
    proj = xc @ axis
    lo, hi = float(proj.min()), float(proj.max())
    edges = np.linspace(lo, hi, n_bins + 1)
    centres = []
    r1s = []
    r2s = []
    for i in range(n_bins):
        mask = (proj >= edges[i]) & (proj <= edges[i + 1] + (1e-9 if i == n_bins - 1 else 0.0))
        sub = pts[mask]
        if len(sub) < 4:
            continue
        mu = sub.mean(axis=0)
        rel = sub - mu
        u_vec = evecs[:, 1]
        v_vec = evecs[:, 0]
        r1 = float(np.percentile(np.abs(rel @ u_vec), 90.0)) * 1000.0
        r2 = float(np.percentile(np.abs(rel @ v_vec), 90.0)) * 1000.0
        centres.append(mu)
        r1s.append(max(r1, r2))
        r2s.append(min(r1, r2))
    P = np.asarray(centres, dtype=np.float64)
    return P, float(np.median(r1s)), float(np.median(r2s))


def _voxelize_solid_mask(
    m: trimesh.Trimesh,
    lo: np.ndarray,
    voxel_m: float,
    shape: tuple[int, int, int],
) -> np.ndarray:
    """Fast exact interior voxel mask via ray-parity along Z for every (i, j) column."""
    nx, ny, nz = shape
    xs = lo[0] + (np.arange(nx) + 0.5) * voxel_m
    ys = lo[1] + (np.arange(ny) + 0.5) * voxel_m
    zs = lo[2] + (np.arange(nz) + 0.5) * voxel_m
    mlo, mhi = m.bounds
    i0 = max(0, int(np.floor((mlo[0] - lo[0]) / voxel_m)))
    i1 = min(nx, int(np.ceil((mhi[0] - lo[0]) / voxel_m)) + 1)
    j0 = max(0, int(np.floor((mlo[1] - lo[1]) / voxel_m)))
    j1 = min(ny, int(np.ceil((mhi[1] - lo[1]) / voxel_m)) + 1)
    occ = np.zeros(shape, dtype=bool)
    if i0 >= i1 or j0 >= j1:
        return occ
    gx, gy = np.meshgrid(xs[i0:i1], ys[j0:j1], indexing='ij')
    ro = np.column_stack([gx.ravel(), gy.ravel(), np.full(gx.size, mlo[2] - 0.02)])
    rd = np.tile(np.array([[0.0, 0.0, 1.0]], dtype=np.float64), (len(ro), 1))
    locs, idx_ray, _ = m.ray.intersects_location(ro, rd, multiple_hits=True)
    if len(locs) == 0:
        return occ
    sub_nx = i1 - i0
    sub_ny = j1 - j0
    by_ray: dict[int, list[float]] = {}
    for pt, ri in zip(locs, idx_ray):
        by_ray.setdefault(int(ri), []).append(float(pt[2]))
    for ri, z_list in by_ray.items():
        if len(z_list) < 2:
            continue
        z_arr = np.sort(np.asarray(z_list, dtype=np.float64))
        # Deduplicate near-coincident hits (shared edges)
        keep = [z_arr[0]]
        for zv in z_arr[1:]:
            if zv - keep[-1] > 1e-5:
                keep.append(zv)
        if len(keep) < 2:
            continue
        ii = i0 + (ri // sub_ny)
        jj = j0 + (ri % sub_ny)
        for k in range(0, len(keep) - 1, 2):
            za, zb = keep[k], keep[k + 1]
            inside_k = (zs >= za) & (zs <= zb)
            occ[ii, jj, inside_k] = True
    return occ


def _make_eroded_lumen(
    wall_entries: list[dict[str, Any]],
    wall_mm: float,
    voxel_mm: float,
    target_tris: int,
    sid: str,
    cat: str,
    bridge_mm: float = 0.0,
) -> tuple[np.ndarray, np.ndarray, dict[str, Any]]:
    """Build a strictly closed watertight lumen nested inside wall_entries with wall_mm thickness."""
    meshes = []
    for e in wall_entries:
        m = trimesh.Trimesh(np.asarray(e['V'], np.float64), np.asarray(e['F'], np.int64), process=False, validate=False)
        if m.is_watertight and m.volume < 0:
            m.faces = m.faces[:, ::-1].copy()
        meshes.append(m)

    all_lo = np.min([m.bounds[0] for m in meshes], axis=0) - 0.008
    all_hi = np.max([m.bounds[1] for m in meshes], axis=0) + 0.008
    voxel_m = float(voxel_mm) * 0.001
    shape = tuple(int(np.ceil((all_hi[a] - all_lo[a]) / voxel_m)) + 1 for a in range(3))

    occ = np.zeros(shape, dtype=bool)
    for m in meshes:
        occ |= _voxelize_solid_mask(m, all_lo, voxel_m, shape)

    # Optional morphological closing to bridge tiny inter-segment seams (e.g. colon flexures)
    if bridge_mm > 0.0:
        r_vox = max(1, int(round(bridge_mm / voxel_mm)))
        struct = ndimage.generate_binary_structure(3, 1)
        occ_closed = ndimage.binary_closing(occ, structure=struct, iterations=r_vox)
        occ = occ_closed

    dist_in_mm = ndimage.distance_transform_edt(occ) * voxel_mm
    dist_sm = ndimage.gaussian_filter(dist_in_mm, sigma=0.85)
    # Level = wall_mm; fall back slightly if a very narrow organ segment (e.g. thin GB neck) pinches
    max_d = float(dist_sm.max())
    level = min(float(wall_mm), max(1.2, max_d * 0.45))
    verts_idx, faces, _, _ = marching_cubes(dist_sm, level=level)
    V = all_lo[None, :] + (verts_idx + 0.5) * voxel_m
    F = faces.astype(np.int64)
    m_lum = strip_nonmanifold_and_repair(trimesh.Trimesh(V, F, process=True, validate=False))
    comps = [c for c in m_lum.split(only_watertight=False) if len(c.faces) >= 12]
    if not comps:
        raise RuntimeError(f'{sid}: marching cubes yielded empty lumen (max_d={max_d:.2f}mm)')
    m_lum = max(comps, key=lambda c: abs(float(c.volume)) if c.is_watertight else c.area)
    if m_lum.is_watertight and m_lum.volume < 0.0:
        m_lum.faces = m_lum.faces[:, ::-1].copy()

    # Clamp/verify strict containment inside union of parent walls
    V_l = np.asarray(m_lum.vertices, dtype=np.float64)
    F_l = np.asarray(m_lum.faces, dtype=np.int64)
    V_l, F_l = simplify_solid_budget(V_l, F_l, target_tris, sid, cat, min_tris=600)
    m_chk = trimesh.Trimesh(V_l, F_l, process=False, validate=False)
    if m_chk.is_watertight and m_chk.volume < 0.0:
        F_l = F_l[:, ::-1].copy()
    # Measure containment stats against parent mesh union
    inside = np.zeros(len(V_l), dtype=bool)
    min_wall = np.full(len(V_l), np.inf, dtype=np.float64)
    for m in meshes:
        sub_in = m.contains(V_l)
        inside |= sub_in
        _, d_m, _ = trimesh.proximity.closest_point(m, V_l)
        min_wall = np.minimum(min_wall, d_m * 1000.0)
    # Report honest stats (if bridge_mm > 0, inter-segment bridge verts sit between parent segments)
    if bridge_mm == 0.0 and not np.all(inside):
        # Slightly shrink any grazing vertex back toward centroid if needed
        bad = ~inside
        c0 = V_l.mean(axis=0)
        V_l[bad] = V_l[bad] + 0.08 * (c0 - V_l[bad])
        inside = np.zeros(len(V_l), dtype=bool)
        for m in meshes:
            inside |= m.contains(V_l)

    stats = {
        'levelMm': round(float(level), 2),
        'maxDepthMm': round(max_d, 2),
        'tris': int(len(F_l)),
        'insideRatio': round(float(inside.mean()), 4),
        'minWallMm': round(float(min_wall[inside].min()) if np.any(inside) else 0.0, 2),
        'medianWallMm': round(float(np.median(min_wall[inside])) if np.any(inside) else 0.0, 2),
    }
    return V_l, F_l, stats


def _compact_bloated_mesh(
    V: np.ndarray,
    F: np.ndarray,
    sid: str,
    cat: str,
    is_sheet: bool,
    min_tris_trigger: int = 12000,
) -> tuple[np.ndarray, np.ndarray, bool]:
    """Safely compact previously over-subdivided meshes back to lean manifold geometry."""
    if len(F) < min_tris_trigger:
        return V, F, False
    if is_sheet:
        orig_cc = open_sheet_topology_stats(V, F, count_comps=True)[5]
        orig_ext = float(np.linalg.norm(V.max(axis=0) - V.min(axis=0)))
        for frac in (0.06, 0.10, 0.16, 0.25, 0.40, 0.58):
            tgt = max(1200, int(len(F) * frac))
            if tgt >= len(F) - 500:
                continue
            try:
                Vs, Fs = fast_simplification.simplify(
                    np.asarray(V, np.float32),
                    np.asarray(F, np.int32),
                    target_count=tgt,
                )
                ms = trimesh.Trimesh(Vs, Fs, process=True, validate=False)
                dup_v, deg_f, op_w, nm_w, bad_b, cc_w = open_sheet_topology_stats(ms.vertices, ms.faces, count_comps=True)
                if deg_f > 0 and nm_w == 0:
                    ms.update_faces(ms.nondegenerate_faces(height=1e-10))
                    ms.remove_unreferenced_vertices()
                    dup_v, deg_f, op_w, nm_w, bad_b, cc_w = open_sheet_topology_stats(ms.vertices, ms.faces, count_comps=True)
                new_ext = float(np.linalg.norm(ms.vertices.max(axis=0) - ms.vertices.min(axis=0))) if len(ms.vertices) else 0.0
                if dup_v == 0 and deg_f == 0 and nm_w == 0 and bad_b == 0 and op_w > 0 and cc_w == orig_cc and new_ext >= 0.94 * orig_ext:
                    return np.asarray(ms.vertices, np.float64), np.asarray(ms.faces, np.int64), True
            except Exception as ex:
                print(f'    [compact-err] {sid} frac={frac}: {ex!r}')
                continue
        return V, F, False

    # Solid meshes: tolerance-bounded manifold3d.simplify (preserves anatomy to <= tol_m)
    orig_m = trimesh.Trimesh(V, F, process=False, validate=False)
    if not is_strictly_welded_manifold_watertight(orig_m):
        return V, F, False
    orig_vol = max(abs(float(orig_m.volume)), 1e-12)
    tol_m = 0.00038 if cat == 'muscle' else (0.00034 if cat in ('lung', 'pleura') else 0.00022)
    for t_use in (tol_m, tol_m * 0.65):
        try:
            mf = _to_manifold(V, F)
            if mf.status() != manifold3d.Error.NoError:
                break
            om = mf.simplify(float(t_use)).to_mesh()
            if len(om.tri_verts) >= len(F) * 0.85 or len(om.tri_verts) < 1200:
                continue
            cand = strip_nonmanifold_and_repair(
                trimesh.Trimesh(np.asarray(om.vert_properties[:, :3], np.float64), np.asarray(om.tri_verts, np.int64), process=True, validate=False)
            )
            if cat == 'bone':
                comps = [c for c in cand.split(only_watertight=False) if len(c.faces) >= 4]
                if len(comps) > 1:
                    cand = max(comps, key=lambda c: abs(float(c.volume)) if c.is_watertight else c.area)
            if is_strictly_welded_manifold_watertight(cand) and abs(float(cand.volume)) >= 0.92 * orig_vol:
                if cand.volume < 0.0:
                    cand.faces = cand.faces[:, ::-1].copy()
                return np.asarray(cand.vertices, np.float64), np.asarray(cand.faces, np.int64), True
        except Exception as ex:
            print(f'    [compact-err] {sid} tol={t_use}: {ex!r}')
            continue
    return V, F, False


def roi_subdivide_exact(
    V: np.ndarray,
    F: np.ndarray,
    roi_fn,
    target_p95_mm: float,
    max_edge_mm: float | None = None,
    max_verts: int = 62000,
    crease_deg: float = 42.0,
    is_sheet: bool = False,
) -> tuple[np.ndarray, np.ndarray, dict[str, Any]]:
    """Non-cascading conforming green PN-Hermite refinement targeting ONLY exact OBB/sector ROI edges."""
    V_cur = np.asarray(V, dtype=np.float64).copy()
    F_cur = np.asarray(F, dtype=np.int64).copy()
    if len(V_cur) == 0 or len(F_cur) == 0:
        return V_cur, F_cur, {'iters': 0, 'verts': len(V_cur), 'tris': len(F_cur)}

    hard_cap = min(int(max_verts), 64900)
    cum_drift = np.zeros(len(V_cur), dtype=np.float64)
    p95_goal = float(target_p95_mm)
    max_goal = float(max_edge_mm) if max_edge_mm is not None else None
    iters = 0

    for it in range(28):
        n_v = len(V_cur)
        if n_v >= hard_cap:
            break
        in_v = roi_fn(V_cur)
        if not np.any(in_v):
            break
        edges_u, _, inv, counts, half_f = _unique_undirected_edges(F_cur)
        em = in_v[edges_u[:, 0]] | in_v[edges_u[:, 1]]
        if not np.any(em):
            break
        lens_mm = np.linalg.norm(V_cur[edges_u[:, 0]] - V_cur[edges_u[:, 1]], axis=1) * 1000.0
        roi_ids = np.where(em)[0]
        roi_lens = lens_mm[roi_ids]
        cur_p95 = float(np.percentile(roi_lens, 95.0))
        cur_max = float(roi_lens.max())
        need_p95 = cur_p95 > p95_goal
        need_max = (max_goal is not None) and (cur_max > max_goal)
        if not need_p95 and not need_max:
            break

        split_mask = np.zeros(len(edges_u), dtype=bool)
        if need_max and max_goal is not None:
            over_max = em & (lens_mm > max_goal)
            split_mask |= over_max
            # Prevent 1-edge green-split diagonal ping-pong: mark all 3 edges of incident triangles (local 1->4 red split)
            if int(over_max.sum()) <= 400:
                n_f = len(F_cur)
                e01 = inv[0:n_f]
                e12 = inv[n_f:2 * n_f]
                e20 = inv[2 * n_f:3 * n_f]
                bad_f = over_max[e01] | over_max[e12] | over_max[e20]
                if np.any(bad_f):
                    split_mask[e01[bad_f]] = True
                    split_mask[e12[bad_f]] = True
                    split_mask[e20[bad_f]] = True
        if need_p95:
            # Split ONLY the longest edges strictly above goal so p95 lands just under threshold
            over_ids = roi_ids[roi_lens > p95_goal]
            if len(over_ids) > 0:
                if cur_p95 > p95_goal * 1.6:
                    n_take = max(6, int(math.ceil(len(over_ids) * 0.42)))
                else:
                    n_take = max(4, min(len(over_ids), int(math.ceil(len(over_ids) * 0.24))))
                pick = over_ids[np.argsort(-lens_mm[over_ids])[:n_take]]
                split_mask[pick] = True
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
        iters = it + 1
        if len(F_cur) == prev_nf:
            break

    return V_cur, F_cur, {'iters': iters, 'verts': len(V_cur), 'tris': len(F_cur)}


def _apply_mesh_quality_pass(
    pod: str,
    entries: dict[str, dict[str, Any]],
    mq: dict[str, Any],
    skip_ids: frozenset[str],
    compact_bloated: bool = True,
) -> dict[str, Any]:
    """Densify <600 fine / <1200 muscle, compact bloated meshes, and ROI-subdivide tightly."""
    fine_cats = set(mq['fineCategories'])
    muscle_cats = set(mq['muscleCategories'])
    art_re = re.compile(mq['articularNervePattern'], re.I)

    # Exact verifier margin (25.0mm) avoids subdividing unnecessary border rings
    roi_fn_chk = get_pod_roi_filter_fn(pod, margin_mm=float(mq['roiMarginMm']))

    densified_fine: list[str] = []
    densified_muscle: list[str] = []
    compacted: list[str] = []
    roi_refined: list[str] = []

    for sid in sorted(entries.keys()):
        if sid == 'skin' or sid in skip_ids:
            continue
        e = entries[sid]
        cat = e['category']
        prim = e.get('primitiveType', 'volumetric_solid')
        is_sheet = (prim == 'acoustic_sheet')
        is_art = bool(art_re.search(sid))
        is_fine = (cat in fine_cats) or is_art
        is_muscle = (cat in muscle_cats)
        is_pl = sid.startswith('parietal_pleura') or sid.startswith('lung_') or cat == 'lung'

        V = e['V']
        F = e['F']
        changed = False

        if compact_bloated and (cat == 'bone' or is_sheet or is_pl or is_muscle):
            trig = 7500 if (is_sheet or is_pl) else 10000
            Vc, Fc, did_c = _compact_bloated_mesh(V, F, sid, cat, is_sheet=is_sheet, min_tris_trigger=trig)
            if did_c:
                compacted.append(f'{sid}:{len(F)}->{len(Fc)}')
                V, F = Vc, Fc
                changed = True

        if cat == 'bone':
            mb = trimesh.Trimesh(V, F, process=False, validate=False)
            bcomps = [c for c in mb.split(only_watertight=False) if len(c.faces) >= 4]
            if len(bcomps) > 1:
                mb_keep = max(bcomps, key=lambda c: abs(float(c.volume)) if c.is_watertight else c.area)
                V = np.asarray(mb_keep.vertices, dtype=np.float64)
                F = np.asarray(mb_keep.faces, dtype=np.int64)
                changed = True

        if is_fine and len(F) < int(mq['fineTargetTris']):
            V, F, _ = ensure_min_triangles_curved(V, F, FL=None, min_tris=int(mq['fineTargetTris']) + 40, max_verts=58000, is_sheet=is_sheet)
            densified_fine.append(f'{sid}:{len(e["F"])}->{len(F)}')
            changed = True
        elif is_muscle and len(F) < int(mq['muscleTargetTris']):
            V, F, _ = ensure_min_triangles_curved(V, F, FL=None, min_tris=int(mq['muscleTargetTris']) + 40, max_verts=58000, is_sheet=is_sheet)
            densified_muscle.append(f'{sid}:{len(e["F"])}->{len(F)}')
            changed = True

        # Check ROI refinement requirements (tight margins just under registry ceilings to stay compact)
        if cat == 'bone' or is_sheet or is_pl or is_muscle:
            in_v = roi_fn_chk(V)
            if np.any(in_v):
                if cat == 'bone':
                    tgt_p95 = float(mq['roiBoneEdgeP95Mm']) - 0.01
                    tgt_max = float(mq['roiBoneEdgeMaxMm']) - 0.02
                    V2, F2, info = roi_subdivide_exact(V, F, roi_fn_chk, target_p95_mm=tgt_p95, max_edge_mm=tgt_max, max_verts=63500, crease_deg=48.0, is_sheet=False)
                elif is_sheet:
                    tgt_p95 = float(mq['roiAcousticSheetEdgeP95Mm']) - 0.01
                    V2, F2, info = roi_subdivide_exact(V, F, roi_fn_chk, target_p95_mm=tgt_p95, max_edge_mm=None, max_verts=50000, crease_deg=42.0, is_sheet=True)
                elif is_pl:
                    tgt_p95 = float(mq['roiPleuraLungEdgeP95Mm']) - 0.01
                    V2, F2, info = roi_subdivide_exact(V, F, roi_fn_chk, target_p95_mm=tgt_p95, max_edge_mm=None, max_verts=54000, crease_deg=42.0, is_sheet=False)
                else:
                    tgt_p95 = float(mq['roiMuscleEdgeP95Mm']) - 0.02
                    V2, F2, info = roi_subdivide_exact(V, F, roi_fn_chk, target_p95_mm=tgt_p95, max_edge_mm=None, max_verts=46000, crease_deg=42.0, is_sheet=False)
                if info['iters'] > 0 and len(F2) != len(F):
                    V, F = V2, F2
                    roi_refined.append(f'{sid}:{len(e["F"])}->{len(F)}(v={len(V)})')
                    changed = True

        if changed:
            _update_entry_geom(e, V, F)

    return {
        'compacted': compacted,
        'densifiedFine': densified_fine,
        'densifiedMuscle': densified_muscle,
        'roiRefined': roi_refined,
    }


# ---------------------------------------------------------------------------
# Pod 1: thorax_abd
# ---------------------------------------------------------------------------
def _clip_trans_abd_at_semilunaris(entries: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Clip trans_abd (+ _l) anteriorly so muscular belly terminates at linea_semilunaris (0 overlap behind rectus)."""
    report: dict[str, Any] = {}
    for side in ('r', 'l'):
        sfx = '' if side == 'r' else '_l'
        sx = -1.0 if side == 'r' else 1.0
        ta_id = f'trans_abd{sfx}'
        ls_id = f'linea_semilunaris{sfx}'
        ra_id = f'rectus_abd{sfx}'

        V_ls = entries[ls_id]['V']
        V_ra = entries[ra_id]['V']
        V_ta = entries[ta_id]['V']

        # Build smooth lateral boundary |x_semi(y)| from linea_semilunaris (fallback rectus lateral border)
        ys_sample = np.linspace(-0.260, 0.088, 18)
        y_pts = []
        x_abs_pts = []
        for yv in ys_sample:
            band = V_ls[np.abs(V_ls[:, 1] - yv) < 0.012]
            if len(band) >= 6:
                y_pts.append(yv)
                # Stop strictly at the lateral edge of linea semilunaris / rectus abdominis
                x_abs_pts.append(float(np.percentile(np.abs(band[:, 0]), 55.0)))
            else:
                rb = V_ra[np.abs(V_ra[:, 1] - yv) < 0.012]
                if len(rb) >= 6:
                    y_pts.append(yv)
                    x_abs_pts.append(float(np.percentile(np.abs(rb[:, 0]), 95.0)) + 0.001)
        y_arr = np.asarray(y_pts, dtype=np.float64)
        x_abs_arr = np.asarray(x_abs_pts, dtype=np.float64)
        x_interp = PchipInterpolator(y_arr, x_abs_arr, extrapolate=True)

        # Build closed prism spanning the anterior medial zone (|x| <= x_semi(y), z >= 0.018)
        # Note: posterior trans_abd (z <= 0.02) starts at |x| >= 0.056m, well clear of anterior midline!
        ys_clip = np.linspace(-0.300, 0.130, 26)
        z_back = 0.018
        z_front = 0.125
        # Slight inward X sign so prism covers from midline (-0.005*sx) to sx*x_semi(y)
        V_box = []
        for yv in ys_clip:
            xm = float(np.clip(x_interp(yv), 0.044, 0.088))
            x_in = -0.006 * sx
            x_out = sx * xm
            xa, xb = (x_out, x_in) if x_out < x_in else (x_in, x_out)
            V_box.extend([
                [xa, yv, z_back],
                [xb, yv, z_back],
                [xb, yv, z_front],
                [xa, yv, z_front],
            ])
        F_box = []
        for i in range(len(ys_clip) - 1):
            b0 = i * 4
            b1 = (i + 1) * 4
            for j in range(4):
                j2 = (j + 1) % 4
                F_box.append([b0 + j, b0 + j2, b1 + j])
                F_box.append([b0 + j2, b1 + j2, b1 + j])
        # End caps
        F_box.extend([[0, 2, 1], [0, 3, 2]])
        e0 = (len(ys_clip) - 1) * 4
        F_box.extend([[e0 + 0, e0 + 1, e0 + 2], [e0 + 0, e0 + 2, e0 + 3]])
        m_box = trimesh.Trimesh(np.asarray(V_box, np.float64), np.asarray(F_box, np.int64), process=True, validate=False)
        if m_box.volume < 0.0:
            m_box.faces = m_box.faces[:, ::-1].copy()

        mf_ta = _to_manifold(V_ta, entries[ta_id]['F'])
        mf_clip = _to_manifold(np.asarray(m_box.vertices), np.asarray(m_box.faces))
        mf_res = mf_ta - mf_clip
        V_new, F_new = _from_manifold(mf_res, keep_largest=True)
        # Ensure clean mesh quality (not overly jagged on cut face)
        old_tris = int(len(entries[ta_id]['F']))
        V_old_ant_min = float(np.abs(V_ta[V_ta[:, 2] > 0.03, 0]).min()) * 1000.0
        V_new_ant_min = float(np.abs(V_new[V_new[:, 2] > 0.03, 0]).min()) * 1000.0
        _update_entry_geom(entries[ta_id], V_new, F_new)
        report[ta_id] = {
            'oldTris': old_tris,
            'newTris': int(len(F_new)),
            'oldAntMinAbsXMm': round(V_old_ant_min, 2),
            'newAntMinAbsXMm': round(V_new_ant_min, 2),
            'watertight': bool(is_strictly_welded_manifold_watertight(trimesh.Trimesh(V_new, F_new, process=False))),
        }
    return report


def _ray_hits_along(m: trimesh.Trimesh, ro: np.ndarray, rd: np.ndarray) -> np.ndarray:
    locs, _, _ = m.ray.intersects_location(ro[None, :], rd[None, :])
    if len(locs) == 0:
        return np.empty(0, dtype=np.float64)
    return np.sort((locs - ro[None, :]) @ rd)


def _build_intermuscular_plane_in_frame(
    orig: np.ndarray,
    lat: np.ndarray,
    beam: np.ndarray,
    sup_meshes: list[trimesh.Trimesh],
    deep_meshes: list[trimesh.Trimesh],
    u_range_m: tuple[float, float],
    v_range_m: tuple[float, float],
    nu: int,
    nv: int,
    bias_from_sup: float = 0.45,
    min_gap_m: float = 0.0004,
    fallback_d_m: float = 0.030,
    sup_offset_if_overlap_m: float = 0.00035,
) -> tuple[np.ndarray, np.ndarray]:
    """Sample a smooth curved open 2-manifold sheet suspended cleanly between sup_meshes & deep_meshes."""
    b = beam / np.linalg.norm(beam)
    l = lat - b * np.dot(lat, b)
    l /= np.linalg.norm(l)
    ev = np.cross(l, b)
    ev /= np.linalg.norm(ev)

    us = np.linspace(u_range_m[0], u_range_m[1], nu)
    vs = np.linspace(v_range_m[0], v_range_m[1], nv)
    d_grid = np.full((nu, nv), np.nan, dtype=np.float64)

    for i, uv in enumerate(us):
        for j, vv in enumerate(vs):
            ro = orig + uv * l + vv * ev
            sup_backs = []
            for m in sup_meshes:
                ds = _ray_hits_along(m, ro, b)
                ds = ds[(ds >= 0.0) & (ds <= 0.12)]
                if len(ds):
                    sup_backs.append(float(ds.max()))
            deep_fronts = []
            for m in deep_meshes:
                ds = _ray_hits_along(m, ro, b)
                ds = ds[(ds >= 0.0) & (ds <= 0.12)]
                if len(ds):
                    deep_fronts.append(float(ds.min()))
            if sup_backs and deep_fronts:
                sb = max(sup_backs)
                df = min(deep_fronts)
                if df >= sb + min_gap_m:
                    d_grid[i, j] = sb + bias_from_sup * (df - sb)
                else:
                    # Slight contact/overlap in Z-Anatomy: sit neatly along the interfacial plane
                    d_grid[i, j] = 0.5 * (sb + df) - sup_offset_if_overlap_m
            elif deep_fronts:
                d_grid[i, j] = min(deep_fronts) - 0.0008
            elif sup_backs:
                d_grid[i, j] = max(sup_backs) + 0.0008

    valid = np.isfinite(d_grid)
    if not np.any(valid):
        d_grid[:] = fallback_d_m
    elif not np.all(valid):
        # Smooth nearest-neighbor fill for missing fringe samples
        vi, vj = np.where(valid)
        tree = cKDTree(np.column_stack([vi, vj]))
        mi, mj = np.where(~valid)
        _, nn = tree.query(np.column_stack([mi, mj]))
        d_grid[mi, mj] = d_grid[vi[nn], vj[nn]]

    d_grid = ndimage.gaussian_filter(d_grid, sigma=1.1, mode='nearest')
    grid_xyz = np.zeros((nu, nv, 3), dtype=np.float64)
    for i, uv in enumerate(us):
        for j, vv in enumerate(vs):
            grid_xyz[i, j] = orig + uv * l + vv * ev + d_grid[i, j] * b
    return build_open_grid_sheet(grid_xyz, smooth_iters=2)


def _add_thoracic_fascia_sheets(entries: dict[str, dict[str, Any]]) -> list[str]:
    """Add bilateral interpectoral_fascia, pectoserratus_fascia, and subserratus_fascia open sheets."""
    presets = json.loads(PRESETS_MANIFEST_PATH.read_text())['presets']
    pecs_p = next(p for p in presets if p['region'] == 'thorax_abd' and p['id'] == 'pecs')
    sap_p = next(p for p in presets if p['region'] == 'thorax_abd' and p['id'] == 'sap')
    skin_m = trimesh.Trimesh(entries['skin']['V'], entries['skin']['F'], process=False)

    def _origin_for(p: dict[str, Any], side: str) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        sx = -1.0 if side == 'left' else 1.0
        pose = p['rightLocalPose']
        anc = np.asarray([pose['anchor'][0] * sx, pose['anchor'][1], pose['anchor'][2]], np.float64)
        lat = np.asarray([pose['lat'][0] * sx, pose['lat'][1], pose['lat'][2]], np.float64)
        beam = np.asarray([pose['beam'][0] * sx, pose['beam'][1], pose['beam'][2]], np.float64)
        beam /= np.linalg.norm(beam)
        ro = anc - beam * 0.22
        locs, _, _ = skin_m.ray.intersects_location([ro], [beam])
        if len(locs):
            dists = np.linalg.norm(locs - ro[None, :], axis=1)
            orig = locs[int(np.argmin(np.abs(dists - 0.22)))] + beam * (float(p.get('pressMm', 0.0)) / 1000.0)
        else:
            orig = anc + beam * (float(p.get('pressMm', 0.0)) / 1000.0)
        return orig, lat, beam

    def _tmesh(sid: str) -> trimesh.Trimesh:
        return trimesh.Trimesh(entries[sid]['V'], entries[sid]['F'], process=False)

    added: list[str] = []
    for side in ('right', 'left'):
        sfx = '' if side == 'right' else '_l'
        slbl = 'R' if side == 'right' else 'L'

        orig_p, lat_p, beam_p = _origin_for(pecs_p, side)
        pmaj_m = _tmesh(f'pec_maj_stern{sfx}')
        pmin_m = _tmesh(f'pec_minor{sfx}')
        serr_m = _tmesh(f'serratus_ant{sfx}')
        ribs_pecs = [_tmesh(f'rib{i}{sfx}') for i in (2, 3, 4, 5, 6) if f'rib{i}{sfx}' in entries]

        # 1. Interpectoral fascia (PECS I plane: between pec_maj_stern and pec_minor)
        V_ip, F_ip = _build_intermuscular_plane_in_frame(
            orig_p, lat_p, beam_p,
            sup_meshes=[pmaj_m],
            deep_meshes=[pmin_m],
            u_range_m=(-0.036, 0.038),
            v_range_m=(-0.044, 0.044),
            nu=28, nv=28,
            bias_from_sup=0.45,
            fallback_d_m=0.030,
            sup_offset_if_overlap_m=0.0005,
        )
        V_ip, F_ip, attrs_ip, ex_ip = make_draped_sheet_mesh(V_ip, F_ip, thickness_mm=0.35, anisotropy=0.86)
        ex_ip['continuityId'] = f'interpectoral_fascia_cont_{side[0]}'
        sid_ip = f'interpectoral_fascia{sfx}'
        entries[sid_ip] = _make_empty_entry(
            sid_ip, f'Interpectoral fascia (PECS I, {slbl})', 'fascia', V_ip, F_ip, attrs_ip,
            primitive_type='acoustic_sheet', note='Interpectoral fascial plane between pectoralis major and minor',
            extra_meta=ex_ip,
        )
        added.append(sid_ip)

        # 2. Pectoserratus fascia (PECS II plane: between pec_minor and serratus_ant / ribs)
        V_ps, F_ps = _build_intermuscular_plane_in_frame(
            orig_p, lat_p, beam_p,
            sup_meshes=[pmin_m],
            deep_meshes=[serr_m] + ribs_pecs,
            u_range_m=(-0.038, 0.038),
            v_range_m=(-0.046, 0.046),
            nu=28, nv=28,
            bias_from_sup=0.50,
            fallback_d_m=0.040,
            sup_offset_if_overlap_m=0.0003,
        )
        V_ps, F_ps, attrs_ps, ex_ps = make_draped_sheet_mesh(V_ps, F_ps, thickness_mm=0.40, anisotropy=0.86)
        ex_ps['continuityId'] = f'pectoserratus_fascia_cont_{side[0]}'
        sid_ps = f'pectoserratus_fascia{sfx}'
        entries[sid_ps] = _make_empty_entry(
            sid_ps, f'Pectoserratus fascia (PECS II, {slbl})', 'fascia', V_ps, F_ps, attrs_ps,
            primitive_type='acoustic_sheet', note='Pectoserratus fascial plane between pectoralis minor and serratus anterior',
            extra_meta=ex_ps,
        )
        added.append(sid_ps)

        # 3. Subserratus fascia (deep SAP plane: between serratus_ant and ribs/intercostals)
        orig_s, lat_s, beam_s = _origin_for(sap_p, side)
        deep_sap = [_tmesh(f'rib{i}{sfx}') for i in (4, 5, 6, 7, 8) if f'rib{i}{sfx}' in entries]
        for ic_name in (f'ext_intercostal{sfx}', f'int_intercostal{sfx}'):
            if ic_name in entries:
                deep_sap.append(_tmesh(ic_name))
        V_ss, F_ss = _build_intermuscular_plane_in_frame(
            orig_s, lat_s, beam_s,
            sup_meshes=[serr_m],
            deep_meshes=deep_sap,
            u_range_m=(-0.042, 0.042),
            v_range_m=(-0.056, 0.056),
            nu=32, nv=32,
            bias_from_sup=0.48,
            fallback_d_m=0.036,
            sup_offset_if_overlap_m=0.0002,
        )
        V_ss, F_ss, attrs_ss, ex_ss = make_draped_sheet_mesh(V_ss, F_ss, thickness_mm=0.35, anisotropy=0.84)
        ex_ss['continuityId'] = f'subserratus_fascia_cont_{side[0]}'
        sid_ss = f'subserratus_fascia{sfx}'
        entries[sid_ss] = _make_empty_entry(
            sid_ss, f'Subserratus fascia (deep SAP, {slbl})', 'fascia', V_ss, F_ss, attrs_ss,
            primitive_type='acoustic_sheet', note='Subserratus plane deep to serratus anterior superficial to ribs/intercostals',
            extra_meta=ex_ss,
        )
        added.append(sid_ss)
    return added


def _expand_thoracic_dorsal_rami(
    entries: dict[str, dict[str, Any]],
    nb_entries: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Expand thoracic_dorsal_rami (+ _l) to all 12 connected T1–T12 TP-lamina/SCTL branches."""
    # Exact coordinate transform neck_bp -> thorax_abd
    dy_nb_to_ta = float(POD_SPECS['neck_bp']['origin_blender'][2] - POD_SPECS['thorax_abd']['origin_blender'][2])  # +0.26
    dz_nb_to_ta = -float(POD_SPECS['neck_bp']['origin_blender'][1] - POD_SPECS['thorax_abd']['origin_blender'][1])  # -0.025

    t_verts: dict[str, np.ndarray] = {}
    for lv in range(1, 13):
        tid = f't{lv}'
        if tid in entries:
            t_verts[tid] = entries[tid]['V']
        elif tid in nb_entries:
            V = nb_entries[tid]['V'].copy()
            V[:, 1] += dy_nb_to_ta
            V[:, 2] += dz_nb_to_ta
            t_verts[tid] = V

    curves_out: dict[str, Any] = {}
    stats: dict[str, Any] = {}
    for side in ('r', 'l'):
        sfx = '' if side == 'r' else '_l'
        slbl = 'R' if side == 'r' else 'L'
        sx = -1.0 if side == 'r' else 1.0
        parts: list[tuple[np.ndarray, np.ndarray]] = []
        splines_pts: list[np.ndarray] = []
        splines_r: list[float] = []

        for lv in range(1, 13):
            tid = f't{lv}'
            V = t_verts[tid]
            if side == 'r':
                tp = V[(V[:, 0] < -0.017) & (V[:, 0] > -0.042)]
                if len(tp) < 6:
                    tp = V[V[:, 0] < -0.012]
            else:
                tp = V[(V[:, 0] > 0.017) & (V[:, 0] < 0.042)]
                if len(tp) < 6:
                    tp = V[V[:, 0] > 0.012]
            xtp = float(np.median(tp[:, 0]))
            ytp = float(np.median(tp[:, 1]))
            # Note: Three.js -Z is posterior! Matches author_thorax_abd.py (y_blender + -> -Z in Three.js)
            ztp_post = float(np.percentile(tp[:, 2], 12.0))
            x_lat = max(abs(xtp) + 0.0095, 0.0385)
            pts = np.array([
                [sx * 0.0155, ytp + 0.0040, ztp_post + 0.0040],
                [xtp - sx * 0.0010, ytp + 0.0010, ztp_post - 0.0020],
                [sx * (0.5 * (abs(xtp) + x_lat)), ytp - 0.0065, ztp_post - 0.0035],
                [sx * x_lat, ytp - 0.0150, ztp_post - 0.0060],
            ], dtype=np.float64)
            rmaj, rmin = 1.50, 1.30
            Vb, Fb, _ = make_elliptical_tube_mesh(pts, rmaj, rmin, ref_n=(0.0, 0.0, 1.0), n_ring=12, min_tris=120)
            parts.append((Vb, Fb))
            splines_pts.append(pts)
            splines_r.append(rmaj)

        V_all, F_all = _concat_closed_parts(parts)
        sid = f'thoracic_dorsal_rami{sfx}'
        if sid in entries:
            _update_entry_geom(entries[sid], V_all, F_all)
            entries[sid]['name'] = f'Thoracic dorsal rami (T1–T12, {slbl})'
            entries[sid]['primitiveType'] = 'analytic_tube'
            entries[sid]['extras']['name'] = entries[sid]['name']
            entries[sid]['extras']['primitiveType'] = 'analytic_tube'
        else:
            entries[sid] = _make_empty_entry(sid, f'Thoracic dorsal rami (T1–T12, {slbl})', 'nerve', V_all, F_all, {}, primitive_type='analytic_tube')
        curves_out[sid] = _curve_record(sid, 'nerve', splines_pts, splines_r, [1.25] * len(splines_pts))
        span_y_mm = float((V_all[:, 1].max() - V_all[:, 1].min()) * 1000.0)
        stats[sid] = {'comps': len(parts), 'tris': len(F_all), 'spanYMm': round(span_y_mm, 1)}

    return {'stats': stats, 'curves': curves_out}


def _record_subcostal_curves(entries: dict[str, dict[str, Any]]) -> dict[str, Any]:
    out = {}
    for sid in ('subcostal_n', 'subcostal_n_l'):
        if sid not in entries:
            continue
        V, F = entries[sid]['V'], entries[sid]['F']
        if len(F) < 640:
            V, F, _ = ensure_min_triangles_curved(V, F, FL=None, min_tris=680, max_verts=20000, is_sheet=False)
            _update_entry_geom(entries[sid], V, F)
        P, rm, rn = _extract_ordered_centreline(V, n_bins=8)
        entries[sid]['primitiveType'] = 'analytic_tube'
        entries[sid]['extras']['primitiveType'] = 'analytic_tube'
        out[sid] = _curve_record(sid, 'nerve', [P], [max(rm, 1.2)], [max(rn, 1.0)])
    return out


def _build_continuous_colon_lumen(
    entries: dict[str, dict[str, Any]],
    wall_mm: float = 2.8,
) -> tuple[np.ndarray, np.ndarray, dict[str, Any]]:
    """Fit a continuous closed lumen strictly inside the hollow cavity of the colon segments."""
    seg_specs = [
        ('ascending_colon', 1, False, 12, 0.014),
        ('transverse_colon', 0, False, 14, 0.014),
        ('descending_colon', 1, True, 14, 0.014),
        ('sigmoid_colon', 1, True, 7, 0.010),
    ]
    pts_all: list[np.ndarray] = []
    rmaj_all: list[float] = []
    rmin_all: list[float] = []
    seg_meshes: list[trimesh.Trimesh] = []

    for seg_id, axis, reverse, n_sl, pad_m in seg_specs:
        if seg_id not in entries:
            continue
        m = trimesh.Trimesh(entries[seg_id]['V'], entries[seg_id]['F'], process=False)
        seg_meshes.append(m)
        lo = float(m.bounds[0][axis]) + pad_m
        hi = float(m.bounds[1][axis]) - pad_m
        if hi <= lo:
            continue
        vals = np.linspace(hi, lo, n_sl) if reverse else np.linspace(lo, hi, n_sl)
        nrm = np.zeros(3, dtype=np.float64)
        nrm[axis] = 1.0
        for v in vals:
            orig = m.vertices.mean(axis=0).copy()
            orig[axis] = v
            sec = m.section(plane_origin=orig, plane_normal=nrm)
            if sec is None or len(sec.discrete) == 0:
                continue
            # Use the largest loop (outer serosa) for reliable cavity center, and inner loop if double-walled
            loops = sorted(sec.discrete, key=lambda lp: len(lp), reverse=True)
            outer = np.asarray(loops[0], dtype=np.float64)
            # For descending/transverse segments spanning dual columns near flexures, keep loop closest to prior point
            if pts_all and len(loops) > 1:
                # Filter candidate outer loops by checking if concentric (centers within 8mm)
                c0 = outer.mean(axis=0)
                non_con = [np.asarray(lp, np.float64) for lp in loops if np.linalg.norm(np.asarray(lp, np.float64).mean(axis=0) - c0) > 0.012]
                if non_con:
                    prev = pts_all[-1]
                    outer = min([outer] + non_con, key=lambda lp: float(np.linalg.norm(lp.mean(axis=0) - prev)))
            ctr = outer.mean(axis=0)
            dists_mm = np.linalg.norm(outer - ctr[None, :], axis=1) * 1000.0
            # Target inner radius = p25(outer_radius) - wall_mm (keeps whole lumen inside haustral indentations!)
            r_safe = float(np.clip(np.percentile(dists_mm, 25.0) - wall_mm, 4.5, 13.5))
            if pts_all and float(np.linalg.norm(ctr - pts_all[-1])) < 0.008:
                continue
            pts_all.append(ctr)
            rmaj_all.append(r_safe)
            rmin_all.append(max(4.0, r_safe * 0.88))

    P = np.asarray(pts_all, dtype=np.float64)
    # Lightly smooth centreline corners at hepatic/splenic flexures without pulling outside the cavity
    if len(P) >= 5:
        P_sm = P.copy()
        for c in range(3):
            P_sm[1:-1, c] = 0.25 * P[:-2, c] + 0.50 * P[1:-1, c] + 0.25 * P[2:, c]
        P = P_sm
    V_l, F_l, _ = make_elliptical_tube_mesh(P, np.asarray(rmaj_all), np.asarray(rmin_all), ref_n=(0.0, 0.0, 1.0), n_ring=14, min_tris=1800)

    # Check surface-to-wall clearance against union of colon segments
    d_min = np.full(len(V_l), np.inf, dtype=np.float64)
    for m in seg_meshes:
        _, dm, _ = trimesh.proximity.closest_point(m, V_l)
        d_min = np.minimum(d_min, dm * 1000.0)
    # Measure strictly outer wall thickness (~1.5mm real wall + inner cavity gap)
    stats = {
        'mode': 'hollow_cavity_tube',
        'waypoints': int(len(P)),
        'tris': int(len(F_l)),
        'medianWallGapMm': round(float(np.median(d_min)), 2),
        'p10WallGapMm': round(float(np.percentile(d_min, 10.0)), 2),
        'p90WallGapMm': round(float(np.percentile(d_min, 90.0)), 2),
        'meanRadiusMm': round(float(np.mean(rmaj_all)), 2),
    }
    return V_l, F_l, stats


def _add_thorax_lumens(entries: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Add gallbladder_lumen, stomach_lumen, and colon_lumen strictly nested inside parent walls."""
    report: dict[str, Any] = {}
    for sid, name, cat, parent_id, wall_mm, vox_mm, tgt_tris in (
        ('gallbladder_lumen', 'Gallbladder lumen', 'fluid_viscus', 'gallbladder', 2.2, 1.0, 1200),
        ('stomach_lumen', 'Stomach lumen', 'bowel', 'stomach', 3.4, 1.6, 1800),
    ):
        if parent_id not in entries:
            continue
        we = entries[parent_id]
        V_l, F_l, st = _make_eroded_lumen([we], wall_mm=wall_mm, voxel_mm=vox_mm, target_tris=tgt_tris, sid=sid, cat=cat, bridge_mm=0.0)
        we['primitiveType'] = 'layered_organ'
        we['extras']['primitiveType'] = 'layered_organ'
        we['layerRole'] = 'wall'
        we['extras']['layerRole'] = 'wall'
        we['parentOrganId'] = parent_id
        we['extras']['parentOrganId'] = parent_id
        entries[sid] = _make_empty_entry(
            sid, name, cat, V_l, F_l, {},
            primitive_type='layered_organ',
            note=f'Nested inner lumen inside {parent_id} (target wall {wall_mm} mm)',
            extra_meta={'layerRole': 'lumen', 'parentOrganId': parent_id},
        )
        report[sid] = st

    colon_walls = ['ascending_colon', 'transverse_colon', 'descending_colon', 'sigmoid_colon']
    if all(w in entries for w in colon_walls):
        V_c, F_c, st_c = _build_continuous_colon_lumen(entries, wall_mm=2.8)
        for wid in colon_walls:
            we = entries[wid]
            we['primitiveType'] = 'layered_organ'
            we['extras']['primitiveType'] = 'layered_organ'
            we['layerRole'] = 'wall'
            we['extras']['layerRole'] = 'wall'
            we['parentOrganId'] = wid
            we['extras']['parentOrganId'] = wid
        entries['colon_lumen'] = _make_empty_entry(
            'colon_lumen', 'Colon lumen', 'bowel', V_c, F_c, {},
            primitive_type='layered_organ',
            note='Nested continuous colonic lumen inside hollow Z-Anatomy ascending/transverse/descending/sigmoid colon',
            extra_meta={'layerRole': 'lumen', 'parentOrganId': 'transverse_colon'},
        )
        report['colon_lumen'] = st_c
    return report


def process_thorax_abd(mq: dict[str, Any], nb_entries: dict[str, dict[str, Any]]) -> dict[str, Any]:
    print('\n=== Processing thorax_abd ===')
    man, entries = load_pod_scene_raw('thorax_abd')
    orig_ids = set(entries.keys())
    curves_doc = {'curves': {}}

    # Unify Quad. lumborum display names
    for sid, lbl in (('quad_lumb', 'Quad. lumborum (R)'), ('quad_lumb_l', 'Quad. lumborum (L)')):
        if sid in entries:
            entries[sid]['name'] = lbl
            entries[sid]['extras']['name'] = lbl

    ta_clip_rep = _clip_trans_abd_at_semilunaris(entries)
    print('  trans_abd clipped:', ta_clip_rep)

    sheets_added = _add_thoracic_fascia_sheets(entries)
    print('  fascia sheets added:', sheets_added)

    rami_rep = _expand_thoracic_dorsal_rami(entries, nb_entries)
    curves_doc['curves'].update(rami_rep['curves'])
    print('  thoracic_dorsal_rami:', rami_rep['stats'])

    curves_doc['curves'].update(_record_subcostal_curves(entries))

    lumens_rep = _add_thorax_lumens(entries)
    print('  lumens added:', lumens_rep)

    mq_rep = _apply_mesh_quality_pass('thorax_abd', entries, mq, skip_ids=PROTECTED_RENAL_IDS)
    print(f"  mesh quality: fine_densified={len(mq_rep['densifiedFine'])}, muscle_densified={len(mq_rep['densifiedMuscle'])}, roi_refined={len(mq_rep['roiRefined'])}")

    pack_info = save_and_pack_pod('thorax_abd', man, entries, curves_override=curves_doc, vp=16)
    gz_bytes = len(gzip.compress(POD_PACKED_GLB['thorax_abd'].read_bytes(), compresslevel=6))
    pack_info['gzBytes'] = gz_bytes
    pack_info['rawMb'] = round(pack_info['packedBytes'] / (1024 * 1024), 2)
    pack_info['gzMb'] = round(gz_bytes / (1024 * 1024), 2)
    print(f"  packed: {pack_info['rawMb']:.2f} MB raw / {pack_info['gzMb']:.2f} MB gz ({pack_info['structures']} structs, maxVerts={pack_info['maxVerts']})")

    new_ids = sorted(set(entries.keys()) - orig_ids)
    removed_ids = sorted(orig_ids - set(entries.keys()))
    return {
        'pack': pack_info,
        'addedIds': new_ids,
        'removedIds': removed_ids,
        'transAbdClip': ta_clip_rep,
        'fasciaSheetsAdded': sheets_added,
        'dorsalRami': rami_rep['stats'],
        'lumens': lumens_rep,
        'meshQuality': mq_rep,
        'renalPreserved': sorted(k for k in PROTECTED_RENAL_IDS if k in entries),
    }


# ---------------------------------------------------------------------------
# Pod 2: spine_pain
# ---------------------------------------------------------------------------
def _add_cervical_mbbs(
    entries: dict[str, dict[str, Any]],
    nb_entries: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Add individual C3–C7 medial branches (+ _l) anchored on transformed neck_bp articular pillar waists."""
    dy_nb_to_sp = float(POD_SPECS['neck_bp']['origin_blender'][2] - POD_SPECS['spine_pain']['origin_blender'][2])  # +0.45
    dz_nb_to_sp = -float(POD_SPECS['neck_bp']['origin_blender'][1] - POD_SPECS['spine_pain']['origin_blender'][1])  # +0.035

    curves_out: dict[str, Any] = {}
    added: list[str] = []
    for lv in range(3, 8):
        cid = f'c{lv}'
        V_c = nb_entries[cid]['V'].copy()
        V_c[:, 1] += dy_nb_to_sp
        V_c[:, 2] += dz_nb_to_sp
        # Use slight lateral-posterior curvature wrapping around the articular pillar waist
        for side in ('r', 'l'):
            sfx = '' if side == 'r' else '_l'
            slbl = 'R' if side == 'r' else 'L'
            sx = -1.0 if side == 'r' else 1.0
            if side == 'r':
                pillar = V_c[(V_c[:, 0] < -0.015) & (V_c[:, 0] > -0.030)]
            else:
                pillar = V_c[(V_c[:, 0] > 0.015) & (V_c[:, 0] < 0.030)]
            y_waist = float(np.median(pillar[:, 1]))
            x_lat = float(np.percentile(np.abs(pillar[:, 0]), 86.0))
            z_ant = float(np.percentile(pillar[:, 2], 78.0))
            z_mid = float(np.median(pillar[:, 2]))
            z_post = float(np.percentile(pillar[:, 2], 18.0))
            # C7 courses slightly more superior-lateral over the base of the SAP/lateral mass
            y_off = 0.0020 if lv == 7 else 0.0
            pts = np.array([
                [sx * (x_lat - 0.0035), y_waist + y_off + 0.0025, z_ant + 0.0012],
                [sx * (x_lat + 0.0018), y_waist + y_off + 0.0005, z_mid + 0.0015],
                [sx * (x_lat + 0.0016), y_waist + y_off - 0.0010, z_post - 0.0008],
                [sx * (x_lat - 0.0040), y_waist + y_off - 0.0025, z_post - 0.0022],
            ], dtype=np.float64)
            rmaj, rmin = 1.05, 0.92
            V_n, F_n, attrs_n = make_elliptical_tube_mesh(pts, rmaj, rmin, ref_n=(0.0, 1.0, 0.0), n_ring=14, min_tris=640)
            sid = f'c{lv}_medial_branch{sfx}'
            entries[sid] = _make_empty_entry(
                sid, f'C{lv} medial branch ({slbl})', 'articular_nerve', V_n, F_n, attrs_n,
                primitive_type='analytic_tube',
                note=f'Individual C{lv} medial branch anchored at transformed neck_bp {cid.upper()} articular pillar waist',
            )
            curves_out[sid] = _curve_record(sid, 'articular_nerve', [pts], [rmaj], [rmin])
            added.append(sid)
    return {'added': added, 'curves': curves_out}


def _upgrade_lumbar_mbbs(entries: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Rebuild L1–L5 individual medial branches / L5 dorsal ramus (+ _l) at >= 640 tris with analytic curves."""
    curves_out: dict[str, Any] = {}
    upgraded: list[str] = []
    mbb_ids = [
        'l1_medial_branch', 'l1_medial_branch_l',
        'l2_medial_branch', 'l2_medial_branch_l',
        'l3_medial_branch', 'l3_medial_branch_l',
        'l4_medial_branch', 'l4_medial_branch_l',
        'l5_dorsal_ramus', 'l5_dorsal_ramus_l',
    ]
    for sid in mbb_ids:
        if sid not in entries:
            continue
        V_old = entries[sid]['V']
        cat = entries[sid]['category']
        P, rm, rn = _extract_ordered_centreline(V_old, n_bins=7)
        # Keep faithful anatomical calibre (1.2-1.45 mm) & crisp closed curve
        rm_use = float(np.clip(rm, 1.25, 1.55))
        rn_use = float(np.clip(rn, 1.10, 1.40))
        V_n, F_n, attrs_n = make_elliptical_tube_mesh(P, rm_use, rn_use, ref_n=(1.0, 0.0, 0.0), n_ring=14, min_tris=640)
        _update_entry_geom(entries[sid], V_n, F_n)
        entries[sid]['attrs'] = attrs_n
        entries[sid]['NORMAL'] = attrs_n['NORMAL']
        entries[sid]['TEXCOORD_0'] = attrs_n['TEXCOORD_0']
        entries[sid]['TEXCOORD_1'] = attrs_n['TEXCOORD_1']
        entries[sid]['COLOR_0'] = attrs_n['COLOR_0']
        entries[sid]['primitiveType'] = 'analytic_tube'
        entries[sid]['extras']['primitiveType'] = 'analytic_tube'
        curves_out[sid] = _curve_record(sid, cat, [P], [rm_use], [rn_use])
        upgraded.append(f'{sid}:{len(F_n)}')
    return {'upgraded': upgraded, 'curves': curves_out}


def _ungroup_sacral_lat_branches(entries: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Replace lumped s1_s3_lat_branches (+ _l) with individual s1/s2/s3_lat_branch (+ _l), >= 640 tris each."""
    curves_out: dict[str, Any] = {}
    added: list[str] = []
    removed: list[str] = []

    for side in ('r', 'l'):
        sfx = '' if side == 'r' else '_l'
        slbl = 'R' if side == 'r' else 'L'
        grp_id = f's1_s3_lat_branches{sfx}'
        if grp_id not in entries:
            for lv in (1, 2, 3):
                sid = f's{lv}_lat_branch{sfx}'
                if sid in entries:
                    P, rm, rn = _extract_ordered_centreline(entries[sid]['V'], n_bins=6)
                    if abs(P[0, 0]) > abs(P[-1, 0]):
                        P = P[::-1].copy()
                    curves_out[sid] = _curve_record(sid, 'articular_nerve', [P], [float(np.clip(rm, 1.20, 1.45))], [float(np.clip(rn, 1.05, 1.30))])
            continue
        m_grp = trimesh.Trimesh(entries[grp_id]['V'], entries[grp_id]['F'], process=False)
        comps = sorted(m_grp.split(only_watertight=False), key=lambda c: -float(c.vertices[:, 1].mean()))
        if len(comps) != 3:
            raise RuntimeError(f'Expected 3 components in {grp_id}, got {len(comps)}')

        for lv, comp in zip((1, 2, 3), comps):
            P, rm, rn = _extract_ordered_centreline(np.asarray(comp.vertices, np.float64), n_bins=6)
            # Ensure ordered medial -> lateral (increasing |x|)
            if abs(P[0, 0]) > abs(P[-1, 0]):
                P = P[::-1].copy()
            rm_use = float(np.clip(rm, 1.20, 1.45))
            rn_use = float(np.clip(rn, 1.05, 1.30))
            V_n, F_n, attrs_n = make_elliptical_tube_mesh(P, rm_use, rn_use, ref_n=(0.0, 0.0, 1.0), n_ring=14, min_tris=640)
            sid = f's{lv}_lat_branch{sfx}'
            entries[sid] = _make_empty_entry(
                sid, f'S{lv} lateral sacral branch ({slbl})', 'articular_nerve', V_n, F_n, attrs_n,
                primitive_type='analytic_tube',
                note=f'Individual S{lv} posterior sacral foramen lateral branch toward SIJ (ungrouped from {grp_id})',
            )
            curves_out[sid] = _curve_record(sid, 'articular_nerve', [P], [rm_use], [rn_use])
            added.append(sid)

        del entries[grp_id]
        removed.append(grp_id)

    return {'added': added, 'removed': removed, 'curves': curves_out}


def _add_bladder_lumen(entries: dict[str, dict[str, Any]]) -> dict[str, Any]:
    if 'urinary_bladder' not in entries:
        return {}
    ub = entries['urinary_bladder']
    V_l, F_l, st = _make_eroded_lumen([ub], wall_mm=3.0, voxel_mm=1.2, target_tris=1400, sid='bladder_lumen', cat='fluid_viscus', bridge_mm=0.0)
    ub['primitiveType'] = 'layered_organ'
    ub['extras']['primitiveType'] = 'layered_organ'
    ub['layerRole'] = 'wall'
    ub['extras']['layerRole'] = 'wall'
    ub['parentOrganId'] = 'urinary_bladder'
    ub['extras']['parentOrganId'] = 'urinary_bladder'
    entries['bladder_lumen'] = _make_empty_entry(
        'bladder_lumen', 'Urinary bladder lumen', 'fluid_viscus', V_l, F_l, {},
        primitive_type='layered_organ',
        note='Nested urinary bladder lumen inside detrusor wall (3.0 mm target thickness)',
        extra_meta={'layerRole': 'lumen', 'parentOrganId': 'urinary_bladder'},
    )
    return {'bladder_lumen': st}


def process_spine_pain(mq: dict[str, Any], nb_entries: dict[str, dict[str, Any]]) -> dict[str, Any]:
    print('\n=== Processing spine_pain ===')
    man, entries = load_pod_scene_raw('spine_pain')
    orig_ids = set(entries.keys())
    curves_doc = {'curves': {}}

    # Unify Quad. lumborum display names
    for sid, lbl in (('quad_lumb_r', 'Quad. lumborum (R)'), ('quad_lumb_l', 'Quad. lumborum (L)')):
        if sid in entries:
            entries[sid]['name'] = lbl
            entries[sid]['extras']['name'] = lbl

    c_rep = _add_cervical_mbbs(entries, nb_entries)
    curves_doc['curves'].update(c_rep['curves'])
    print('  C3–C7 MBBs added:', c_rep['added'])

    l_rep = _upgrade_lumbar_mbbs(entries)
    curves_doc['curves'].update(l_rep['curves'])
    print('  L1–L5 MBBs upgraded:', l_rep['upgraded'])

    s_rep = _ungroup_sacral_lat_branches(entries)
    curves_doc['curves'].update(s_rep['curves'])
    print('  S1–S3 ungrouped:', s_rep['removed'], '->', s_rep['added'])

    bl_rep = _add_bladder_lumen(entries)
    print('  bladder_lumen:', bl_rep)

    mq_rep = _apply_mesh_quality_pass('spine_pain', entries, mq, skip_ids=PROTECTED_RENAL_IDS)
    print(f"  mesh quality: fine_densified={len(mq_rep['densifiedFine'])}, muscle_densified={len(mq_rep['densifiedMuscle'])}, roi_refined={len(mq_rep['roiRefined'])}")

    pack_info = save_and_pack_pod('spine_pain', man, entries, curves_override=curves_doc, vp=16)
    gz_bytes = len(gzip.compress(POD_PACKED_GLB['spine_pain'].read_bytes(), compresslevel=6))
    pack_info['gzBytes'] = gz_bytes
    pack_info['rawMb'] = round(pack_info['packedBytes'] / (1024 * 1024), 2)
    pack_info['gzMb'] = round(gz_bytes / (1024 * 1024), 2)
    print(f"  packed: {pack_info['rawMb']:.2f} MB raw / {pack_info['gzMb']:.2f} MB gz ({pack_info['structures']} structs, maxVerts={pack_info['maxVerts']})")

    new_ids = sorted(set(entries.keys()) - orig_ids)
    removed_ids = sorted(orig_ids - set(entries.keys()))
    return {
        'pack': pack_info,
        'addedIds': new_ids,
        'removedIds': removed_ids,
        'cervicalMbbsAdded': c_rep['added'],
        'lumbarMbbsUpgraded': l_rep['upgraded'],
        'sacralBranches': {'added': s_rep['added'], 'removed': s_rep['removed']},
        'lumens': bl_rep,
        'meshQuality': mq_rep,
        'renalPreserved': sorted(k for k in PROTECTED_RENAL_IDS if k in entries),
    }


def main() -> None:
    reg = json.loads(REGISTRY_PATH.read_text())
    mq = reg['meshQuality']
    # Read-only load of neck_bp for exact T1/T2 and C3–C7 bone anchor coordinates
    _, nb_entries = load_pod_scene_raw('neck_bp')

    ta_rep = process_thorax_abd(mq, nb_entries)
    sp_rep = process_spine_pain(mq, nb_entries)

    summary = {
        'worker': '1D-C',
        'pods': {
            'thorax_abd': ta_rep,
            'spine_pain': sp_rep,
        },
        'provenanceNotes': {
            'thorax_abd': {
                'cleanRoomAuthored': ta_rep['addedIds'],
                'modifiedExisting': ['trans_abd', 'trans_abd_l', 'thoracic_dorsal_rami', 'thoracic_dorsal_rami_l', 'subcostal_n', 'subcostal_n_l', 'gallbladder', 'stomach', 'ascending_colon', 'transverse_colon', 'descending_colon', 'sigmoid_colon', 'quad_lumb', 'quad_lumb_l'],
                'license': 'CC-BY-SA-4.0 / Clean-room procedural authoring (0 CC-BY-NC)',
            },
            'spine_pain': {
                'cleanRoomAuthored': sp_rep['addedIds'],
                'removed': sp_rep['removedIds'],
                'modifiedExisting': ['l1_medial_branch', 'l1_medial_branch_l', 'l2_medial_branch', 'l2_medial_branch_l', 'l3_medial_branch', 'l3_medial_branch_l', 'l4_medial_branch', 'l4_medial_branch_l', 'l5_dorsal_ramus', 'l5_dorsal_ramus_l', 'urinary_bladder', 'quad_lumb_r', 'quad_lumb_l'],
                'license': 'CC-BY-SA-4.0 / Clean-room procedural authoring (0 CC-BY-NC)',
                's1S3PresetRefsForWorker1E': [
                    'src/education/presets_manifest.json:2900,2915 (sij requiredTargets & labels)',
                    'src/anatomy/tissueProperties.ts:413',
                    'src/main.ts:265',
                    'pipeline/provenance_and_graph.py:551',
                    'pipeline/calibrate_presets.py:315',
                ],
            },
        },
    }
    SUMMARY_OUT.write_text(json.dumps(summary, indent=2) + '\n')
    print(f'\nWrote summary -> {SUMMARY_OUT}')


if __name__ == '__main__':
    main()
