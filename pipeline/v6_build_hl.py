#!/usr/bin/env python3
"""SonoBody v6.0.0 Waves A-D rebuild for Shard 3: `hip` and `lower_limb` ONLY.

Idempotent from `.cache/v570_backup/` + `.cache/v6_zanatomy_delta.{json,npz}`.
Never touches other pods, `src/`, or `neurovascular_curves_v5.json`.

Outputs:
  - .cache/hip_v2_raw.glb, public/models/hip_v2.glb, public/models/hip_v2_manifest.json
  - .cache/lower_limb_v1_raw.glb, public/models/lower_limb_v1.glb, public/models/lower_limb_v1_manifest.json
  - .cache/v6_meta_hl.json
  - .cache/v6_curves_hl.json
"""
from __future__ import annotations

import gzip
import json
import math
import re
import sys
import time
from pathlib import Path
from typing import Any, Callable

import fast_simplification
import numpy as np
import trimesh
from scipy.interpolate import PchipInterpolator
from scipy.spatial import cKDTree

PIPE_DIR = Path(__file__).resolve().parent
if str(PIPE_DIR) not in sys.path:
    sys.path.insert(0, str(PIPE_DIR))

from config import (  # noqa: E402
    CACHE_DIR,
    MIN_MESH_R_MM,
    POD_SPECS,
    PRESETS_MANIFEST_PATH,
    master_mm_to_pod_local_m,
    pod_local_m_to_master_mm,
    pod_packed_glb_path,
)
from emit_primitives import to_three  # noqa: E402
from lossless_geometry import (  # noqa: E402
    _conforming_pn_split,
    _unique_undirected_edges,
    build_inset_lumen_from_wall,
    build_open_grid_sheet,
    ensure_min_triangles_curved,
    repair_to_watertight_solid,
)
from mesh_repair import (  # noqa: E402
    _edge_open_degree_map,
    is_strictly_welded_manifold_watertight,
    open_sheet_topology_stats,
    strip_nonmanifold_and_repair,
    welded_topology_stats,
)
from precision_fixes_hip_lower import (  # noqa: E402
    _make_new_entry,
    _preset_frame,
    _roi_subdivide_exact,
    _set_entry_geom,
    _shader_roll_for_major_dir,
)
from precision_roi import (  # noqa: E402
    _bishop_transport_frame,
    _read_accessor,
    _read_glb_chunks,
    get_pod_roi_filter_fn,
    get_pod_roi_specs_three,
    make_draped_sheet_mesh,
    make_elliptical_tube_mesh,
    save_and_pack_pod,
)
from process import vertex_normals  # noqa: E402

BACKUP_DIR = CACHE_DIR / 'v570_backup'
DELTA_JSON = CACHE_DIR / 'v6_zanatomy_delta.json'
DELTA_NPZ = CACHE_DIR / 'v6_zanatomy_delta.npz'
META_OUT = CACHE_DIR / 'v6_meta_hl.json'
CURVES_OUT = CACHE_DIR / 'v6_curves_hl.json'

OPT_EXTRAS = ('sheetThicknessMm', 'sheetAnisotropy', 'continuityId', 'layerRole', 'parentOrganId')


# ---------------------------------------------------------------------------
# Baseline loading (strictly read-only from .cache/v570_backup)
# ---------------------------------------------------------------------------
def load_backup_pod(pod: str) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    stem = POD_SPECS[pod]['stem']
    raw_bak = BACKUP_DIR / f'{stem}_raw.glb'
    man_bak = BACKUP_DIR / f'{stem}_manifest.json'
    if not raw_bak.exists() or not man_bak.exists():
        raise FileNotFoundError(f'Missing backup for {pod}: {raw_bak} / {man_bak}')

    manifest_dict = json.loads(man_bak.read_text())
    man_by_id = {s['id']: dict(s) for s in manifest_dict.get('structures', [])}
    gltf, blob = _read_glb_chunks(raw_bak)
    meshes = gltf.get('meshes', [])
    entries: dict[str, dict[str, Any]] = {}

    for node in gltf.get('nodes', []):
        m_idx = node.get('mesh')
        if m_idx is None:
            continue
        mesh = meshes[m_idx]
        prim = mesh['primitives'][0]
        p_attrs = prim['attributes']
        ex: dict[str, Any] = {}
        if isinstance(mesh.get('extras'), dict):
            ex.update(mesh['extras'])
        if isinstance(node.get('extras'), dict):
            ex.update(node['extras'])
        sid = str(ex.get('id') or node.get('name') or mesh.get('name'))
        me = man_by_id.get(sid, {})
        for k in ('masterId', 'name', 'category', 'primitiveType', 'vesselKind', *OPT_EXTRAS):
            if k not in ex and k in me and me[k] is not None:
                ex[k] = me[k]
        ex.setdefault('id', sid)
        ex.setdefault('masterId', sid)
        ex.setdefault('name', sid)
        ex.setdefault('category', 'unknown')
        ex.setdefault('primitiveType', 'volumetric_solid')
        ex.setdefault('vesselKind', 'none')

        V = _read_accessor(gltf, blob, p_attrs['POSITION']).astype(np.float64)
        F = _read_accessor(gltf, blob, prim['indices']).reshape(-1, 3).astype(np.int64)
        norm = _read_accessor(gltf, blob, p_attrs['NORMAL']).astype(np.float32) if 'NORMAL' in p_attrs else None
        uv0 = _read_accessor(gltf, blob, p_attrs['TEXCOORD_0']).astype(np.float32) if 'TEXCOORD_0' in p_attrs else None
        uv1 = _read_accessor(gltf, blob, p_attrs['TEXCOORD_1']).astype(np.float32) if 'TEXCOORD_1' in p_attrs else None
        col0 = _read_accessor(gltf, blob, p_attrs['COLOR_0']).astype(np.float32) if 'COLOR_0' in p_attrs else None

        attrs: dict[str, np.ndarray] = {}
        if norm is not None:
            attrs['normal'] = norm.astype(np.float64)
        if uv0 is not None and uv1 is not None and len(uv0) == len(V) and len(uv1) == len(V):
            attrs['fiber'] = np.column_stack([uv0[:, 0], uv0[:, 1], uv1[:, 0]]).astype(np.float64)
            attrs['fiberu'] = uv1[:, 1].astype(np.float64)
        if col0 is not None and len(col0) == len(V):
            attrs['tendon'] = col0[:, 0].astype(np.float64)
            attrs['ao'] = col0[:, 1].astype(np.float64)
            attrs['aux'] = col0[:, 2].astype(np.float64)

        entry: dict[str, Any] = {
            'id': sid,
            'masterId': ex['masterId'],
            'name': ex['name'],
            'category': ex['category'],
            'primitiveType': ex['primitiveType'],
            'vesselKind': ex['vesselKind'],
            'V': V,
            'F': F,
            'NORMAL': norm,
            'TEXCOORD_0': uv0,
            'TEXCOORD_1': uv1,
            'COLOR_0': col0,
            'attrs': attrs,
            'extras': ex,
            'manifest': me,
        }
        for k in OPT_EXTRAS:
            if k in ex and ex[k] is not None:
                entry[k] = ex[k]
        entries[sid] = entry
    return manifest_dict, entries


def _new_entry(
    sid: str,
    name: str,
    cat: str,
    prim_type: str,
    vessel_kind: str,
    V: np.ndarray,
    F: np.ndarray,
    attrs: dict[str, np.ndarray] | None = None,
    note: str = '',
    parent_organ_id: str | None = None,
    layer_role: str | None = None,
    sheet_extras: dict[str, Any] | None = None,
    tendon_flag: float | None = None,
) -> dict[str, Any]:
    extras_d = dict(sheet_extras) if sheet_extras else {}
    if parent_organ_id:
        extras_d['parentOrganId'] = parent_organ_id
    if layer_role:
        extras_d['layerRole'] = layer_role
    a = dict(attrs) if attrs else {}
    if tendon_flag is not None:
        nv = len(V)
        t_arr = np.full(nv, float(tendon_flag), dtype=np.float64)
        ao_arr = a.get('ao', np.ones(nv, dtype=np.float64))
        aux_arr = a.get('aux', np.zeros(nv, dtype=np.float64))
        a['tendon'] = t_arr
        a['ao'] = ao_arr
        a['aux'] = aux_arr
        a['COLOR_0'] = np.column_stack([
            t_arr.astype(np.float32),
            ao_arr.astype(np.float32),
            aux_arr.astype(np.float32),
            np.ones(nv, dtype=np.float32),
        ])
    return _make_new_entry(
        sid, name, cat, prim_type, vessel_kind, V, F, a,
        note=note, sheet_extras=extras_d if extras_d else None,
    )


# ---------------------------------------------------------------------------
# Geometry builders (strictly closed 2-manifold solids & clean open sheets)
# ---------------------------------------------------------------------------
def _ensure_solid_clean(V: np.ndarray, F: np.ndarray, sid: str, cat: str, min_tris: int = 0) -> tuple[np.ndarray, np.ndarray]:
    V2 = np.asarray(V, dtype=np.float64)
    F2 = np.asarray(F, dtype=np.int64)
    m = trimesh.Trimesh(V2, F2, process=False, validate=False)
    if not is_strictly_welded_manifold_watertight(m):
        V2, F2 = repair_to_watertight_solid(V2, F2, sid, cat, max(min_tris, 640), allow_remesh=True)
    m2 = trimesh.Trimesh(V2, F2, process=False, validate=False)
    if m2.volume < 0.0:
        F2 = F2[:, ::-1].copy()
    if min_tris > 0 and len(F2) < min_tris:
        V2, F2, _ = ensure_min_triangles_curved(V2, F2, None, min_tris=min_tris, max_verts=48000, is_sheet=False)
        m3 = trimesh.Trimesh(V2, F2, process=False, validate=False)
        if m3.volume < 0.0:
            F2 = F2[:, ::-1].copy()
    return V2, F2


def _combine_solids(parts: list[tuple[np.ndarray, np.ndarray]], sid: str, cat: str, min_tris: int = 0) -> tuple[np.ndarray, np.ndarray]:
    clean_parts: list[trimesh.Trimesh] = []
    for V, F in parts:
        Vc, Fc = _ensure_solid_clean(V, F, sid, cat, min_tris=0)
        if len(Fc) >= 4:
            # Tiny jitter only if exact duplicate vertices could collide across distinct components?
            # Check exact XYZ overlap with previous parts via dict? Usually zero; validate after concat.
            clean_parts.append(trimesh.Trimesh(Vc, Fc, process=False, validate=False))
    if not clean_parts:
        raise RuntimeError(f'No valid components for {sid}')
    if len(clean_parts) == 1:
        V_out = np.asarray(clean_parts[0].vertices, dtype=np.float64)
        F_out = np.asarray(clean_parts[0].faces, dtype=np.int64)
    else:
        # Ensure no accidental exact-XYZ vertex collisions across disconnected components
        seen: set[tuple[float, float, float]] = set()
        for mi, mc in enumerate(clean_parts):
            Vm = np.asarray(mc.vertices, dtype=np.float64).copy()
            for vi in range(len(Vm)):
                key = (float(Vm[vi, 0]), float(Vm[vi, 1]), float(Vm[vi, 2]))
                if key in seen:
                    Vm[vi, 0] += 1.5e-6 * (mi + 1)
                    key = (float(Vm[vi, 0]), float(Vm[vi, 1]), float(Vm[vi, 2]))
                seen.add(key)
            mc.vertices = Vm
        comb = trimesh.util.concatenate(clean_parts)
        V_out = np.asarray(comb.vertices, dtype=np.float64)
        F_out = np.asarray(comb.faces, dtype=np.int64)
    return _ensure_solid_clean(V_out, F_out, sid, cat, min_tris=min_tris)


def _make_torus_ring_solid(
    center: np.ndarray,
    axis: np.ndarray,
    r_major_m: float,
    r_radial_m: float,
    r_axial_m: float,
    n_u: int = 36,
    n_v: int = 18,
    arc_start: float = 0.0,
    arc_end: float = 2.0 * math.pi,
    x_scale: float = 1.0,
    z_scale: float = 1.0,
) -> tuple[np.ndarray, np.ndarray]:
    """Closed watertight positive-volume full torus (or capped C-arc ring) aligned to `axis`."""
    ax = np.asarray(axis, dtype=np.float64)
    ax /= max(float(np.linalg.norm(ax)), 1e-12)
    ref = np.array([1.0, 0.0, 0.0]) if abs(ax[0]) < 0.85 else np.array([0.0, 0.0, 1.0])
    e1 = np.cross(ax, ref)
    e1 /= np.linalg.norm(e1)
    e2 = np.cross(ax, e1)

    full = abs((arc_end - arc_start) - 2.0 * math.pi) < 1e-4
    us = np.linspace(arc_start, arc_end, n_u, endpoint=(not full))
    vs = np.linspace(0.0, 2.0 * math.pi, n_v, endpoint=False)
    verts = []
    for u in us:
        cu, su = math.cos(u), math.sin(u)
        rdir = cu * e1 + su * e2
        for v in vs:
            cv, sv = math.cos(v), math.sin(v)
            p = center + (r_major_m + r_radial_m * cv) * rdir + (r_axial_m * sv) * ax
            if x_scale != 1.0 or z_scale != 1.0:
                rel = p - center
                rel[0] *= x_scale
                rel[2] *= z_scale
                p = center + rel
            verts.append(p)
    faces = []
    n_rings = len(us)
    limit = n_rings if full else (n_rings - 1)
    for i in range(limit):
        i2 = (i + 1) % n_rings
        b0, b1 = i * n_v, i2 * n_v
        for j in range(n_v):
            j2 = (j + 1) % n_v
            faces.append([b0 + j, b1 + j, b1 + j2])
            faces.append([b0 + j, b1 + j2, b0 + j2])
    if not full:
        c0 = len(verts)
        c1 = c0 + 1
        u0, u1 = us[0], us[-1]
        p0 = center + r_major_m * (math.cos(u0) * e1 + math.sin(u0) * e2)
        p1 = center + r_major_m * (math.cos(u1) * e1 + math.sin(u1) * e2)
        if x_scale != 1.0 or z_scale != 1.0:
            r0 = p0 - center; r0[0] *= x_scale; r0[2] *= z_scale; p0 = center + r0
            r1 = p1 - center; r1[0] *= x_scale; r1[2] *= z_scale; p1 = center + r1
        verts.append(p0)
        verts.append(p1)
        for j in range(n_v):
            j2 = (j + 1) % n_v
            faces.append([c0, j2, j])
            faces.append([c1, (n_rings - 1) * n_v + j, (n_rings - 1) * n_v + j2])
    V = np.asarray(verts, dtype=np.float64)
    F = np.asarray(faces, dtype=np.int64)
    m = trimesh.Trimesh(V, F, process=False, validate=False)
    if m.volume < 0.0:
        F = F[:, ::-1].copy()
    return V, F


def _make_hollow_tube_solid(
    P_center: np.ndarray,
    r_outer: np.ndarray | float,
    r_inner: np.ndarray | float,
    n_seg: int = 24,
    ref_n: tuple[float, float, float] = (0.0, 0.0, 1.0),
) -> tuple[np.ndarray, np.ndarray]:
    """Strictly watertight thin-walled cylindrical muscular sleeve (outer + inner wall + annular caps)."""
    P = np.asarray(P_center, dtype=np.float64)
    M = len(P)
    ro = np.full(M, float(r_outer)) if np.ndim(r_outer) == 0 else np.asarray(r_outer, dtype=np.float64)
    ri = np.full(M, float(r_inner)) if np.ndim(r_inner) == 0 else np.asarray(r_inner, dtype=np.float64)
    _, N1, N2 = _bishop_transport_frame(P, np.asarray(ref_n, dtype=np.float64))
    th = np.linspace(0.0, 2.0 * math.pi, n_seg, endpoint=False)
    ct, st = np.cos(th), np.sin(th)
    verts = []
    for i in range(M):
        verts.append(P[i][None, :] + (ct * ro[i])[:, None] * N1[i][None, :] + (st * ro[i])[:, None] * N2[i][None, :])
    off_in = M * n_seg
    for i in range(M):
        verts.append(P[i][None, :] + (ct * ri[i])[:, None] * N1[i][None, :] + (st * ri[i])[:, None] * N2[i][None, :])
    V = np.vstack(verts).astype(np.float64)
    F = []
    for i in range(M - 1):
        b0, b1 = i * n_seg, (i + 1) * n_seg
        i0, i1 = off_in + b0, off_in + b1
        for j in range(n_seg):
            j2 = (j + 1) % n_seg
            F.append([b0 + j, b0 + j2, b1 + j])
            F.append([b0 + j2, b1 + j2, b1 + j])
            F.append([i0 + j, i1 + j, i0 + j2])
            F.append([i0 + j2, i1 + j, i1 + j2])
    # Annular end caps
    for j in range(n_seg):
        j2 = (j + 1) % n_seg
        # Start cap (i=0)
        F.append([j, off_in + j, j2])
        F.append([j2, off_in + j, off_in + j2])
        # End cap (i=M-1)
        eo = (M - 1) * n_seg
        ei = off_in + eo
        F.append([eo + j, eo + j2, ei + j])
        F.append([eo + j2, ei + j2, ei + j])
    F_arr = np.asarray(F, dtype=np.int64)
    m = trimesh.Trimesh(V, F_arr, process=False, validate=False)
    if m.volume < 0.0:
        F_arr = F_arr[:, ::-1].copy()
    return V, F_arr


def _make_pillow_slab(
    grid_xyz: np.ndarray,
    thickness_m: float | np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    """Build a strictly closed positive-volume contoured fibrocartilage/tendon/cartilage slab from an (M, N, 3) mid-surface."""
    G = np.asarray(grid_xyz, dtype=np.float64)
    M, N, _ = G.shape
    t = np.full((M, N), float(thickness_m)) if np.ndim(thickness_m) == 0 else np.asarray(thickness_m, dtype=np.float64)
    # Taper edges slightly (still >= 0.45 mm half-thickness so -vp 16 safe & non-degenerate)
    u_t = np.sin(np.linspace(0.18, 0.82, M) * math.pi)
    v_t = np.sin(np.linspace(0.18, 0.82, N) * math.pi)
    t_prof = np.maximum(0.5 * t * (0.45 + 0.55 * np.outer(u_t, v_t)), 0.00032)

    # Surface normals via central differences
    du = np.zeros_like(G)
    du[0] = G[1] - G[0]
    du[-1] = G[-1] - G[-2]
    if M > 2:
        du[1:-1] = G[2:] - G[:-2]
    dv = np.zeros_like(G)
    dv[:, 0] = G[:, 1] - G[:, 0]
    dv[:, -1] = G[:, -1] - G[:, -2]
    if N > 2:
        dv[:, 1:-1] = G[:, 2:] - G[:, :-2]
    nrm = np.cross(du, dv)
    nrm /= np.maximum(np.linalg.norm(nrm, axis=2, keepdims=True), 1e-12)

    top = (G + nrm * t_prof[:, :, None]).reshape(-1, 3)
    bot = (G - nrm * t_prof[:, :, None]).reshape(-1, 3)
    V = np.vstack([top, bot]).astype(np.float64)
    off = M * N
    F = []
    for i in range(M - 1):
        for j in range(N - 1):
            a = i * N + j
            b = a + 1
            c = (i + 1) * N + j
            d = c + 1
            F.append([a, c, b])
            F.append([b, c, d])
            F.append([off + a, off + b, off + c])
            F.append([off + b, off + d, off + c])
    # Stitch 4 side rims
    for j in range(N - 1):
        a, b = j, j + 1
        F.append([a, b, off + a])
        F.append([b, off + b, off + a])
        a2, b2 = (M - 1) * N + j, (M - 1) * N + j + 1
        F.append([a2, off + a2, b2])
        F.append([b2, off + a2, off + b2])
    for i in range(M - 1):
        a, c = i * N, (i + 1) * N
        F.append([a, off + a, c])
        F.append([c, off + a, off + c])
        a2, c2 = i * N + (N - 1), (i + 1) * N + (N - 1)
        F.append([a2, c2, off + a2])
        F.append([c2, off + c2, off + a2])
    F_arr = np.asarray(F, dtype=np.int64)
    m = trimesh.Trimesh(V, F_arr, process=False, validate=False)
    if m.volume < 0.0:
        F_arr = F_arr[:, ::-1].copy()
    return V, F_arr


def _make_buried_anchor(center: np.ndarray, radius_m: float = 0.0014) -> tuple[np.ndarray, np.ndarray]:
    """Tiny closed positive-volume icosphere strictly buried inside child bone (0 bogus acoustic surface)."""
    ico = trimesh.creation.icosphere(subdivisions=1, radius=radius_m)
    V = np.asarray(ico.vertices, dtype=np.float64) + np.asarray(center, dtype=np.float64)[None, :]
    F = np.asarray(ico.faces, dtype=np.int64)
    if trimesh.Trimesh(V, F, process=False, validate=False).volume < 0.0:
        F = F[:, ::-1].copy()
    return V, F


def _make_curve_record(
    sid: str,
    cat: str,
    vessel_kind: str,
    pod: str,
    splines_three: list[tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]],
    source: str,
) -> dict[str, Any]:
    sp_out = []
    r_mins, r_maxs = [], []
    for idx, (P_loc, rm_mm, rn_mm, roll) in enumerate(splines_three):
        P_loc = np.asarray(P_loc, dtype=np.float64)
        rm = np.asarray(rm_mm, dtype=np.float64)
        rn = np.asarray(rn_mm, dtype=np.float64)
        rl = np.asarray(roll, dtype=np.float64)
        eq_r = np.sqrt(np.maximum(rm * rn, 1e-12))
        r_mins.append(float(eq_r.min()))
        r_maxs.append(float(eq_r.max()))
        P_mm = [pod_local_m_to_master_mm(p, pod) for p in P_loc]
        sp_out.append({
            'splineIndex': idx,
            'pointsLocalM': [[round(float(x), 6) for x in p] for p in P_loc],
            'radiiMm': [round(float(x), 4) for x in eq_r],
            'rMajorMm': [round(float(x), 4) for x in rm],
            'rMinorMm': [round(float(x), 4) for x in rn],
            'rollRad': [round(float(x), 4) for x in rl],
            'pointsMasterMm': [[round(float(x), 4) for x in p] for p in P_mm],
        })
    return {
        'id': sid,
        'masterId': sid,
        'name': sid,
        'category': cat,
        'primitiveType': 'analytic_tube',
        'vesselKind': vessel_kind,
        'minRadiusMm': round(min(r_mins), 4) if r_mins else 0.0,
        'maxRadiusMm': round(max(r_maxs), 4) if r_maxs else 0.0,
        'reviewedCalibreSource': source,
        'splines': sp_out,
    }


def _resample_spline_pts(
    pts_three: np.ndarray,
    rm_mm: np.ndarray,
    rn_mm: np.ndarray,
    roll: np.ndarray,
    n_out: int,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    P = np.asarray(pts_three, dtype=np.float64)
    rm = np.asarray(rm_mm, dtype=np.float64)
    rn = np.asarray(rn_mm, dtype=np.float64)
    rl = np.asarray(roll, dtype=np.float64)
    keep = [0]
    for i in range(1, len(P)):
        if float(np.linalg.norm(P[i] - P[keep[-1]])) > 1e-7:
            keep.append(i)
    P, rm, rn, rl = P[keep], rm[keep], rn[keep], rl[keep]
    if len(P) < 2:
        raise ValueError('Degenerate spline')
    arc = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
    tot = float(arc[-1])
    s_new = np.linspace(0.0, tot, max(2, int(n_out)))
    if len(P) >= 3:
        Pn = np.column_stack([PchipInterpolator(arc, P[:, c])(s_new) for c in range(3)])
    else:
        Pn = np.column_stack([np.interp(s_new, arc, P[:, c]) for c in range(3)])
    rm_n = np.interp(s_new, arc, rm)
    rn_n = np.interp(s_new, arc, rn)
    rl_n = np.interp(s_new, arc, rl)
    return Pn, rm_n, rn_n, rl_n


def _build_capped_multi_spline_tube(
    splines_three: list[tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]],
    sid: str,
    cat: str,
    target_total_tris: int = 1600,
    max_total_tris: int = 1960,
    min_total_tris: int = 800,
    n_ring_pref: int = 12,
) -> tuple[np.ndarray, np.ndarray, dict[str, np.ndarray], list[tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]]]:
    """Build strictly closed positive-volume elliptical multi-spline tube capped inside [min_total_tris, max_total_tris]."""
    n_sp = len(splines_three)
    n_ring = n_ring_pref
    if n_sp >= 6:
        n_ring = 8
    elif n_sp >= 4:
        n_ring = 10
    elif n_sp == 1:
        n_ring = 14

    # 2 * M * n_ring tris per spline (2*(M-1)*n_ring body + 2*n_ring caps = 2*M*n_ring)
    per_sp_tris = max(80, min(target_total_tris, max_total_tris) // max(1, n_sp))
    if per_sp_tris * n_sp < min_total_tris:
        per_sp_tris = int(math.ceil(min_total_tris / float(n_sp)))
    if per_sp_tris * n_sp > max_total_tris:
        n_ring = max(8, n_ring - 2)
        per_sp_tris = max_total_tris // max(1, n_sp)

    # Compute spline arc lengths to allocate rings proportionally
    lens = []
    for P, _, _, _ in splines_three:
        if len(P) >= 2:
            lens.append(max(float(np.linalg.norm(np.diff(P, axis=0), axis=1).sum()), 1e-4))
        else:
            lens.append(1e-4)
    tot_len = sum(lens)
    total_rings_budget = max(n_sp * 4, int(min(max_total_tris, max(min_total_tris, target_total_tris)) // (2 * n_ring)))

    # Proportional allocation clamped so sum <= max_rings_allowed
    max_rings_allowed = max_total_tris // (2 * n_ring)
    min_rings_allowed = int(math.ceil(min_total_tris / float(2 * n_ring)))
    alloc = [max(3, int(round(total_rings_budget * (L / tot_len)))) for L in lens]
    while sum(alloc) > max_rings_allowed:
        idx_max = int(np.argmax(alloc))
        if alloc[idx_max] <= 3:
            break
        alloc[idx_max] -= 1
    while sum(alloc) < min_rings_allowed:
        idx_max = int(np.argmax(lens))
        alloc[idx_max] += 1

    V_all, F_all = [], []
    fib_all, fu_all = [], []
    v_off = 0
    out_splines = []
    for sp_i, ((P_in, rm_in, rn_in, rl_in), M) in enumerate(zip(splines_three, alloc)):
        P_s, rm_s, rn_s, rl_s = _resample_spline_pts(P_in, rm_in, rn_in, rl_in, M)
        # Ensure min radius for quantization survival
        rm_s = np.maximum(rm_s, MIN_MESH_R_MM * 1.15)
        rn_s = np.maximum(rn_s, MIN_MESH_R_MM * 1.10)
        # Build exact ring count (pass min_tris=2*M*n_ring)
        V_t, F_t, A_t = make_elliptical_tube_mesh(
            P_s, rm_s, rn_s, roll_rad=rl_s, ref_n=(0.0, 0.0, 1.0),
            n_ring=n_ring, min_tris=2 * M * n_ring,
        )
        # Slight unique jitter across disconnected components to guarantee 0 accidental exact-XYZ welds
        if sp_i > 0:
            V_t = V_t + np.array([1.7e-6 * sp_i, 0.0, 0.0], dtype=np.float64)
        V_all.append(V_t)
        F_all.append(F_t + v_off)
        fib_all.append(A_t['fiber'])
        fu_all.append(A_t['fiberu'])
        v_off += len(V_t)
        out_splines.append((P_s, rm_s, rn_s, rl_s))

    V_cat = np.vstack(V_all)
    F_cat = np.vstack(F_all)
    fib_cat = np.vstack(fib_all)
    fu_cat = np.concatenate(fu_all)
    vn = vertex_normals(V_cat, F_cat)
    attrs = {
        'normal': vn,
        'fiber': fib_cat,
        'fiberu': fu_cat,
        'tendon': np.zeros(len(V_cat), dtype=np.float64),
        'ao': np.ones(len(V_cat), dtype=np.float64),
        'aux': np.zeros(len(V_cat), dtype=np.float64),
        'NORMAL': vn.astype(np.float32),
        'TEXCOORD_0': fib_cat[:, :2].astype(np.float32),
        'TEXCOORD_1': np.column_stack([fib_cat[:, 2], fu_cat]).astype(np.float32),
        'COLOR_0': np.column_stack([
            np.zeros(len(V_cat), np.float32),
            np.ones(len(V_cat), np.float32),
            np.zeros(len(V_cat), np.float32),
            np.ones(len(V_cat), np.float32),
        ]),
    }
    return V_cat, F_cat, attrs, out_splines


def _delta_curve_splines_three(obj_meta: dict[str, Any], pod: str) -> list[tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]]:
    out = []
    for sp in obj_meta['curve']['splines']:
        pts_raw = sp['points']
        if len(pts_raw) < 2:
            continue
        if sp.get('type') == 'BEZIER':
            out_p, out_r = [], []
            for i in range(len(pts_raw) - 1):
                a, b = pts_raw[i], pts_raw[i + 1]
                p0 = np.asarray(a['co_mm'], dtype=np.float64)
                p1 = np.asarray(a['handle_right_mm'], dtype=np.float64)
                p2 = np.asarray(b['handle_left_mm'], dtype=np.float64)
                p3 = np.asarray(b['co_mm'], dtype=np.float64)
                r0 = max(float(a['raw_r_mm']), 0.42)
                r1 = max(float(b['raw_r_mm']), 0.42)
                ts = np.linspace(0.0, 1.0, 6, endpoint=(i == len(pts_raw) - 2))
                for t in ts:
                    u = 1.0 - t
                    out_p.append((u**3) * p0 + 3 * (u**2) * t * p1 + 3 * u * (t**2) * p2 + (t**3) * p3)
                    out_r.append(r0 + t * (r1 - r0))
            P_mm = np.asarray(out_p, dtype=np.float64)
            R_mm = np.asarray(out_r, dtype=np.float64)
        else:
            P_mm = np.asarray([pt['co_mm'] for pt in pts_raw], dtype=np.float64)
            R_mm = np.asarray([max(float(pt['raw_r_mm']), 0.42) for pt in pts_raw], dtype=np.float64)
        P_loc = np.asarray([master_mm_to_pod_local_m(p, pod) for p in P_mm], dtype=np.float64)
        rm = np.maximum(R_mm * 1.12, 0.48)
        rn = np.maximum(R_mm * 0.90, 0.40)
        rl = np.zeros(len(P_loc), dtype=np.float64)
        out.append((P_loc, rm, rn, rl))
    return out


# ---------------------------------------------------------------------------
# Wave D: Two-tier PN-Hermite (ROI precision + off-ROI edge caps + size trim)
# ---------------------------------------------------------------------------
def _collapse_interior_flat_sheet_edges(
    V: np.ndarray,
    F: np.ndarray,
    roi_filter: Callable[[np.ndarray], np.ndarray] | None,
    target_tris: int,
    max_edge_mm: float = 5.4,
    min_dot: float = 0.92,
    max_passes: int = 4,
) -> tuple[np.ndarray, np.ndarray]:
    """Strictly topology-preserving interior flat-edge collapse for bloated open acoustic sheets.

    Never touches open-boundary vertices (and skips ROI vertices when `roi_filter` is given).
    Preserves 0 nonman, 0 degen, bad_bnd == 0.
    """
    V = np.asarray(V, dtype=np.float64).copy()
    F = np.asarray(F, dtype=np.int64).copy()
    max_edge_m = max_edge_mm * 0.001

    for _pass in range(max_passes):
        if len(F) <= target_tris:
            break
        n_v = len(V)
        open_deg = _edge_open_degree_map(F, n_v)
        protected = open_deg > 0
        if roi_filter is not None:
            protected = protected | roi_filter(V)

        e_all = np.vstack([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]])
        e_uniq = np.unique(np.sort(e_all, axis=1), axis=0)
        lens = np.linalg.norm(V[e_uniq[:, 0]] - V[e_uniq[:, 1]], axis=1)
        cand_mask = (~protected[e_uniq[:, 0]]) & (~protected[e_uniq[:, 1]]) & (lens < max_edge_m)
        cands = e_uniq[cand_mask]
        if len(cands) == 0:
            break
        clens = lens[cand_mask]
        order = np.argsort(clens)

        v_faces: list[list[int]] = [[] for _ in range(n_v)]
        for fi, (a, b, c) in enumerate(F):
            v_faces[int(a)].append(fi)
            v_faces[int(b)].append(fi)
            v_faces[int(c)].append(fi)

        alive_f = np.ones(len(F), dtype=bool)
        alive_v = np.ones(n_v, dtype=bool)
        collapsed = 0
        need_drop = max(0, (len(F) - target_tris) // 2)
        cap_edge_m = max_edge_m * 1.18

        for idx_s in order:
            if collapsed >= need_drop:
                break
            u, v = int(cands[idx_s, 0]), int(cands[idx_s, 1])
            if not (alive_v[u] and alive_v[v]) or u == v:
                continue
            if float(np.linalg.norm(V[u] - V[v])) >= max_edge_m:
                continue
            fu = [fi for fi in v_faces[u] if alive_f[fi]]
            fv = [fi for fi in v_faces[v] if alive_f[fi]]
            if not fu or not fv:
                continue
            shared = set(fu) & set(fv)
            if len(shared) != 2:
                continue
            nu = {int(x) for fi in fu for x in F[fi] if x != u}
            nv = {int(x) for fi in fv for x in F[fi] if x != v}
            if len(nu & nv) != 2:
                continue
            mid = 0.5 * (V[u] + V[v])
            ok = True
            for fi in set(fu) | set(fv):
                if fi in shared:
                    continue
                tri = F[fi]
                p_old = [V[int(x)] for x in tri]
                p_new = [mid if (x == u or x == v) else V[int(x)] for x in tri]
                if (
                    float(np.linalg.norm(p_new[1] - p_new[0])) > cap_edge_m
                    or float(np.linalg.norm(p_new[2] - p_new[1])) > cap_edge_m
                    or float(np.linalg.norm(p_new[0] - p_new[2])) > cap_edge_m
                ):
                    ok = False
                    break
                n_old = np.cross(p_old[1] - p_old[0], p_old[2] - p_old[0])
                n_new = np.cross(p_new[1] - p_new[0], p_new[2] - p_new[0])
                lo_n = float(np.linalg.norm(n_old))
                ln_n = float(np.linalg.norm(n_new))
                if ln_n < 1e-14 or lo_n < 1e-14 or float(np.dot(n_old, n_new)) <= min_dot * lo_n * ln_n:
                    ok = False
                    break
            if not ok:
                continue
            V[u] = mid
            for fi in shared:
                alive_f[fi] = False
            for fi in fv:
                if alive_f[fi]:
                    F[fi] = np.where(F[fi] == v, u, F[fi])
                    v_faces[u].append(fi)
            alive_v[v] = False
            collapsed += 1

        if collapsed == 0:
            break
        F = F[alive_f]
        used = np.unique(F.ravel())
        remap = np.full(n_v, -1, dtype=np.int64)
        remap[used] = np.arange(len(used), dtype=np.int64)
        V = V[used]
        F = remap[F]

    return V, F


def _global_cap_edges_pn(
    V: np.ndarray,
    F: np.ndarray,
    target_p95_mm: float,
    max_verts: int,
    is_sheet: bool,
    crease_deg: float = 42.0,
) -> tuple[np.ndarray, np.ndarray]:
    """Incremental longest-edge PN-Hermite cap (NO 1-to-4 explosion) until global edge p95 <= target_p95_mm."""
    V_cur = np.asarray(V, dtype=np.float64).copy()
    F_cur = np.asarray(F, dtype=np.int64).copy()
    if len(F_cur) == 0:
        return V_cur, F_cur
    hard_cap = min(int(max_verts), 64800)
    cum_drift = np.zeros(len(V_cur), dtype=np.float64)

    for _ in range(28):
        n_v = len(V_cur)
        if n_v >= hard_cap:
            break
        edges_u, _, inv, counts, half_f = _unique_undirected_edges(F_cur)
        lens_mm = np.linalg.norm(V_cur[edges_u[:, 0]] - V_cur[edges_u[:, 1]], axis=1) * 1000.0
        cur_p95 = float(np.percentile(lens_mm, 95.0))
        if cur_p95 <= float(target_p95_mm):
            break
        cands = np.where(lens_mm > float(target_p95_mm))[0]
        if len(cands) == 0:
            break
        # Split only a gentle batch of the longest edges so p95 lands tightly below target_p95_mm!
        n_batch = max(1, min(len(cands), int(math.ceil(0.035 * len(edges_u)))))
        room = hard_cap - n_v
        n_pick = min(n_batch, max(1, int(room * 0.85)))
        pick = cands[np.argsort(-lens_mm[cands])[:n_pick]]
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


def _bump_min_tris_tight(
    V: np.ndarray,
    F: np.ndarray,
    min_tris: int,
    max_verts: int = 48000,
    is_sheet: bool = False,
) -> tuple[np.ndarray, np.ndarray]:
    """Longest-edge conforming PN-Hermite bump (NO 1-to-4 explosion) until len(F) >= min_tris."""
    V_cur = np.asarray(V, dtype=np.float64).copy()
    F_cur = np.asarray(F, dtype=np.int64).copy()
    if len(F_cur) >= min_tris or len(F_cur) == 0:
        return V_cur, F_cur
    hard_cap = min(int(max_verts), 64800)
    cum_drift = np.zeros(len(V_cur), dtype=np.float64)
    for _ in range(12):
        n_v, n_f = len(V_cur), len(F_cur)
        if n_f >= min_tris or n_v >= hard_cap:
            break
        edges_u, _, inv, counts, half_f = _unique_undirected_edges(F_cur)
        lens = np.linalg.norm(V_cur[edges_u[:, 0]] - V_cur[edges_u[:, 1]], axis=1)
        need_f = min_tris - n_f
        n_pick = max(1, min(len(edges_u), hard_cap - n_v, int(math.ceil(need_f * 0.52))))
        pick = np.argsort(-lens)[:n_pick]
        split_mask = np.zeros(len(edges_u), dtype=bool)
        split_mask[pick] = True
        prev_nf = n_f
        V_cur, F_cur, _, cum_drift = _conforming_pn_split(
            V_cur, F_cur, None, None,
            edges_u, inv, counts, half_f,
            split_mask=split_mask,
            max_verts=hard_cap,
            crease_deg=42.0,
            is_sheet=is_sheet,
            cum_drift=cum_drift,
            max_hausdorff_m=0.00027,
            promote_two_to_three=False,
        )
        if len(F_cur) == prev_nf:
            break
    return V_cur, F_cur


def _roi_subdivide_tight(
    V: np.ndarray,
    F: np.ndarray,
    roi_filter: Callable[[np.ndarray], np.ndarray],
    target_p95_mm: float,
    max_edge_mm: float | None,
    max_verts: int,
    is_sheet: bool,
    crease_deg: float = 42.0,
) -> tuple[np.ndarray, np.ndarray]:
    """Incremental longest-edge ROI-adaptive PN-Hermite (promote_two_to_three=False) so r95 lands tightly near target."""
    V_cur = np.asarray(V, dtype=np.float64).copy()
    F_cur = np.asarray(F, dtype=np.int64).copy()
    if len(V_cur) == 0 or len(F_cur) == 0:
        return V_cur, F_cur
    hard_cap = min(int(max_verts), 64800)
    cum_drift = np.zeros(len(V_cur), dtype=np.float64)

    for _ in range(48):
        n_v = len(V_cur)
        if n_v >= hard_cap:
            break
        in_v = roi_filter(V_cur)
        if not np.any(in_v):
            break
        edges_u, _, inv, counts, half_f = _unique_undirected_edges(F_cur)
        in_e = in_v[edges_u[:, 0]] | in_v[edges_u[:, 1]]
        if not np.any(in_e):
            break
        lens_mm = np.linalg.norm(V_cur[edges_u[:, 0]] - V_cur[edges_u[:, 1]], axis=1) * 1000.0
        roi_lens = lens_mm[in_e]
        cur_p95 = float(np.percentile(roi_lens, 95.0))
        cur_max = float(roi_lens.max())
        need_p95 = cur_p95 > float(target_p95_mm)
        need_max = (max_edge_mm is not None) and (cur_max > float(max_edge_mm))
        if not need_p95 and not need_max:
            break

        split_mask = np.zeros(len(edges_u), dtype=bool)
        if need_max:
            max_cands = np.where(in_e & (lens_mm > float(max_edge_mm) * 0.99))[0]
            split_mask[max_cands] = True
            if 0 < len(max_cands) <= 16:
                e01, e12, e20 = inv[:len(F_cur)], inv[len(F_cur):2 * len(F_cur)], inv[2 * len(F_cur):]
                bflag = np.zeros(len(edges_u), dtype=bool)
                bflag[max_cands] = True
                f_adj = bflag[e01] | bflag[e12] | bflag[e20]
                if np.any(f_adj):
                    adj_e = np.unique(np.concatenate([e01[f_adj], e12[f_adj], e20[f_adj]]))
                    split_mask[adj_e[lens_mm[adj_e] > float(max_edge_mm) * 0.94]] = True
        if need_p95:
            p95_cands = np.where(in_e & (lens_mm > float(target_p95_mm)))[0]
            if len(p95_cands) > 0:
                n_batch = max(1, min(len(p95_cands), int(math.ceil(0.045 * len(roi_lens)))))
                pick = p95_cands[np.argsort(-lens_mm[p95_cands])[:n_batch]]
                split_mask[pick] = True
        if not np.any(split_mask):
            break
        cand_ids = np.where(split_mask)[0]
        room = hard_cap - n_v
        if len(cand_ids) > max(1, int(room * 0.85)):
            pick = cand_ids[np.argsort(-lens_mm[cand_ids])[:max(1, int(room * 0.85))]]
            split_mask = np.zeros(len(edges_u), dtype=bool)
            split_mask[pick] = True
        promote_tiny_max = bool(need_max and (not need_p95) and int(split_mask.sum()) <= 16)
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
            promote_two_to_three=promote_tiny_max,
        )
        if len(F_cur) == prev_nf:
            break
    return V_cur, F_cur


def _gentle_qem_solid(V: np.ndarray, F: np.ndarray, target_tris: int, sid: str, min_vol_ratio: float = 0.92) -> tuple[np.ndarray, np.ndarray]:
    if len(F) <= target_tris:
        return V, F
    m0 = trimesh.Trimesh(V, F, process=False, validate=False)
    if not is_strictly_welded_manifold_watertight(m0):
        return V, F
    v0 = float(m0.volume)
    for t_try in (int(target_tris), int(target_tris * 1.08), int(target_tris * 0.92)):
        if t_try >= len(F) or t_try < 400:
            continue
        try:
            Vs, Fs = fast_simplification.simplify(
                np.asarray(V, np.float32),
                np.asarray(F, np.int32),
                target_count=t_try,
            )
            cand = strip_nonmanifold_and_repair(trimesh.Trimesh(Vs, Fs, process=False, validate=False))
            if not is_strictly_welded_manifold_watertight(cand):
                Vc_r, Fc_r = repair_to_watertight_solid(
                    np.asarray(cand.vertices, np.float64), np.asarray(cand.faces, np.int64),
                    sid, 'nerve', t_try, allow_remesh=False,
                )
                cand = trimesh.Trimesh(Vc_r, Fc_r, process=False, validate=False)
            if is_strictly_welded_manifold_watertight(cand) and abs(float(cand.volume)) >= min_vol_ratio * v0 and len(cand.faces) >= 400:
                Vc = np.asarray(cand.vertices, dtype=np.float64)
                Fc = np.asarray(cand.faces, dtype=np.int64)
                if cand.volume < 0.0:
                    Fc = Fc[:, ::-1].copy()
                return Vc, Fc
        except Exception:
            pass
    # Deterministic fallback via manifold3d tolerance simplification for tricky multi-component tubes
    try:
        import manifold3d
        mm = manifold3d.Manifold(manifold3d.Mesh(np.asarray(V, np.float32), np.asarray(F, np.uint32)))
        for tol in (0.00015, 0.00025, 0.00040, 0.00060):
            om = mm.simplify(tol).to_mesh()
            if 800 <= len(om.tri_verts) <= int(target_tris * 1.15):
                cand = trimesh.Trimesh(np.asarray(om.vert_properties[:, :3], np.float64), np.asarray(om.tri_verts, np.int64), process=False, validate=False)
                if is_strictly_welded_manifold_watertight(cand) and abs(float(cand.volume)) >= min_vol_ratio * v0:
                    Fc = np.asarray(cand.faces, np.int64)
                    if cand.volume < 0.0:
                        Fc = Fc[:, ::-1].copy()
                    return np.asarray(cand.vertices, dtype=np.float64), Fc
    except Exception as ex:
        print(f'  [WARN] QEM+manifold skip on {sid}: {ex}')
    return V, F


def _edge_p95_max_mm(V: np.ndarray, F: np.ndarray) -> tuple[float, float]:
    edges_u, _, _, _, _ = _unique_undirected_edges(F)
    lens = np.linalg.norm(V[edges_u[:, 0]] - V[edges_u[:, 1]], axis=1) * 1000.0
    return float(np.percentile(lens, 95.0)), float(lens.max())


def apply_wave_d_pod(
    pod: str,
    entries: dict[str, dict[str, Any]],
    bone_qem_targets: dict[str, int],
    sheet_collapse_targets: dict[str, tuple[int, float, bool]],
    roi_margin_mm: float = 25.0,
) -> None:
    """Two-tier Wave D PN-Hermite: trim bloated geometry, tight ROI refine (25mm & 14mm), incremental global caps."""
    roi_fn = get_pod_roi_filter_fn(pod, margin_mm=roi_margin_mm)
    roi14_fn = get_pod_roi_filter_fn(pod, margin_mm=14.0)
    reg_mq = json.loads((PIPE_DIR / 'anatomical_verification_registry.json').read_text())['meshQuality']
    art_re = re.compile(reg_mq['articularNervePattern'], re.I)
    fine_cats = set(reg_mq['fineCategories'])
    mus_cats = set(reg_mq['muscleCategories'])

    # Step 1: Gentle QEM on bloated giant bones before ROI subdivision
    for sid, tgt in bone_qem_targets.items():
        if sid in entries and entries[sid]['category'] == 'bone':
            e = entries[sid]
            old_t = len(e['F'])
            V2, F2 = _gentle_qem_solid(e['V'], e['F'], tgt, f'{pod}:{sid}')
            if len(F2) < old_t:
                _set_entry_geom(e, V2, F2, attrs=None)
                print(f'  [WaveD:QEM] {pod}:{sid} {old_t} -> {len(F2)} tris')

    # Step 1b: Gentle QEM on oversized (>5,200-tri) muscles before Step 4 ROI muscle refinement (<=4.0 mm)
    mus_trimmed = 0
    mus_saved = 0
    for sid, e in entries.items():
        if e['category'] in mus_cats and e.get('primitiveType', 'volumetric_solid') == 'volumetric_solid' and len(e['F']) > 5200:
            old_t = len(e['F'])
            tgt_m = min(4400, int(old_t * 0.55))
            tgt_m = max(tgt_m, 2600)
            V2, F2 = _gentle_qem_solid(e['V'], e['F'], tgt_m, f'{pod}:{sid}', min_vol_ratio=0.92)
            if len(F2) < old_t:
                _set_entry_geom(e, V2, F2, attrs=None)
                mus_trimmed += 1
                mus_saved += (old_t - len(F2))
    if mus_trimmed:
        print(f'  [WaveD:MusQEM] {pod}: trimmed {mus_trimmed} muscles (-{mus_saved:,} tris)')

    # Step 2: Topology-preserving interior-edge collapse on bloated giant acoustic sheets
    for sid, (tgt, max_e_mm, allow_flat_roi) in sheet_collapse_targets.items():
        if sid in entries and entries[sid].get('primitiveType') == 'acoustic_sheet':
            e = entries[sid]
            old_t = len(e['F'])
            filt = None if allow_flat_roi else roi_fn
            V2, F2 = _collapse_interior_flat_sheet_edges(
                e['V'], e['F'], filt, target_tris=tgt, max_edge_mm=max_e_mm,
                min_dot=0.955 if allow_flat_roi else 0.90, max_passes=4,
            )
            st = open_sheet_topology_stats(V2, F2, count_comps=False)
            if len(F2) < old_t and st[0] == 0 and st[1] == 0 and st[2] > 0 and st[3] == 0 and st[4] == 0:
                _set_entry_geom(e, V2, F2, attrs=None)
                print(f'  [WaveD:SheetTrim] {pod}:{sid} {old_t} -> {len(F2)} tris (allow_roi={allow_flat_roi})')

    # Step 3: Guarantee min triangle floors cleanly (NO 1-to-4 explosion on 784-tri tubes!)
    for sid, e in entries.items():
        cat = e['category']
        if sid == 'skin' or cat == 'skin':
            continue
        is_sheet = e.get('primitiveType') == 'acoustic_sheet'
        is_tube = e.get('primitiveType') == 'analytic_tube'
        is_fine = (cat in fine_cats) or bool(art_re.search(sid))
        is_mus = cat in mus_cats
        target = 820 if is_tube else (640 if is_fine else (1240 if is_mus else 0))
        if target > 0 and len(e['F']) < target:
            V2, F2 = _bump_min_tris_tight(e['V'], e['F'], min_tris=target, max_verts=48000, is_sheet=is_sheet)
            if len(F2) != len(e['F']):
                _set_entry_geom(e, V2, F2, attrs=None)

    # Step 4: Tight non-promoting ROI-adaptive PN-Hermite (margin_mm=25.0 + margin_mm=14.0 guard)
    for sid, e in entries.items():
        cat = e['category']
        if sid == 'skin' or cat == 'skin':
            continue
        prim = e.get('primitiveType', 'volumetric_solid')
        if cat == 'bone':
            V2, F2 = _roi_subdivide_tight(e['V'], e['F'], roi_fn, target_p95_mm=1.77, max_edge_mm=2.94, max_verts=64400, is_sheet=False)
            if len(F2) != len(e['F']):
                _set_entry_geom(e, V2, F2, attrs=None)
            V3, F3 = _roi_subdivide_tight(e['V'], e['F'], roi14_fn, target_p95_mm=1.77, max_edge_mm=2.94, max_verts=64400, is_sheet=False)
            if len(F3) != len(e['F']):
                _set_entry_geom(e, V3, F3, attrs=None)
        elif prim == 'acoustic_sheet':
            V2, F2 = _roi_subdivide_tight(e['V'], e['F'], roi_fn, target_p95_mm=1.96, max_edge_mm=None, max_verts=56000, is_sheet=True)
            if len(F2) != len(e['F']):
                _set_entry_geom(e, V2, F2, attrs=None)
            V3, F3 = _roi_subdivide_tight(e['V'], e['F'], roi14_fn, target_p95_mm=1.96, max_edge_mm=None, max_verts=56000, is_sheet=True)
            if len(F3) != len(e['F']):
                _set_entry_geom(e, V3, F3, attrs=None)
        elif cat in mus_cats:
            V2, F2 = _roi_subdivide_tight(e['V'], e['F'], roi_fn, target_p95_mm=3.92, max_edge_mm=None, max_verts=48000, is_sheet=False)
            if len(F2) != len(e['F']):
                _set_entry_geom(e, V2, F2, attrs=None)
            V3, F3 = _roi_subdivide_tight(e['V'], e['F'], roi14_fn, target_p95_mm=3.92, max_edge_mm=None, max_verts=48000, is_sheet=False)
            if len(F3) != len(e['F']):
                _set_entry_geom(e, V3, F3, attrs=None)

    # Step 5: Incremental global off-ROI edge caps (ALL bones p95 <= 4.74 mm, ALL sheets p95 <= 6.40 mm)
    for sid, e in entries.items():
        cat = e['category']
        if sid == 'skin' or cat == 'skin':
            continue
        prim = e.get('primitiveType', 'volumetric_solid')
        if cat == 'bone':
            p95, _ = _edge_p95_max_mm(e['V'], e['F'])
            if p95 > 4.76:
                V2, F2 = _global_cap_edges_pn(e['V'], e['F'], target_p95_mm=4.74, max_verts=64400, is_sheet=False)
                p95_new, _ = _edge_p95_max_mm(V2, F2)
                if len(F2) != len(e['F']):
                    _set_entry_geom(e, V2, F2, attrs=None)
                    print(f'  [WaveD:BoneCap] {pod}:{sid} p95 {p95:.2f} -> {p95_new:.2f}mm ({len(F2)} tris)')
        elif prim == 'acoustic_sheet':
            p95, _ = _edge_p95_max_mm(e['V'], e['F'])
            if p95 > 6.44:
                V2, F2 = _global_cap_edges_pn(e['V'], e['F'], target_p95_mm=6.40, max_verts=56000, is_sheet=True)
                p95_new, _ = _edge_p95_max_mm(V2, F2)
                if len(F2) != len(e['F']):
                    _set_entry_geom(e, V2, F2, attrs=None)
                    print(f'  [WaveD:SheetCap] {pod}:{sid} p95 {p95:.2f} -> {p95_new:.2f}mm ({len(F2)} tris)')


# ---------------------------------------------------------------------------
# Cap existing analytic_tube display meshes > 2,000 tris via gentle QEM
# (preserves EXACT baseline elliptical orientation, e.g. hip:fn & lfcn!)
# ---------------------------------------------------------------------------
def cap_existing_analytic_tubes(
    pod: str,
    entries: dict[str, dict[str, Any]],
    cv5_pod: dict[str, dict[str, Any]],
    out_curves: dict[str, dict[str, Any]],
    max_tris: int = 1920,
    target_tris: int = 1720,
) -> list[str]:
    capped: list[str] = []
    for sid, e in list(entries.items()):
        if e.get('primitiveType') != 'analytic_tube':
            continue
        c_rec = cv5_pod.get(sid)
        if c_rec is not None:
            out_curves[sid] = json.loads(json.dumps(c_rec))
        if len(e['F']) <= max_tris:
            continue
        old_t = len(e['F'])
        V2, F2 = _gentle_qem_solid(e['V'], e['F'], target_tris, f'{pod}:{sid}', min_vol_ratio=0.72)
        if not (len(F2) < old_t and 800 <= len(F2) <= 2000):
            # Per-component QEM fallback (handles inverted/tiny sub-components cleanly)
            m_src = trimesh.Trimesh(e['V'], e['F'], process=False, validate=False)
            comps = [c for c in m_src.split(only_watertight=False) if len(c.faces) >= 4]
            if comps:
                tot_f = sum(len(c.faces) for c in comps)
                out_parts = []
                for ci, c in enumerate(comps):
                    Vc = np.asarray(c.vertices, dtype=np.float64)
                    Fc = np.asarray(c.faces, dtype=np.int64)
                    if c.is_watertight and c.volume < 0:
                        Fc = Fc[:, ::-1].copy()
                    t_c = max(48, int(round(target_tris * (len(Fc) / float(tot_f)))))
                    if len(Fc) > t_c + 24:
                        try:
                            Vs, Fs = fast_simplification.simplify(np.asarray(Vc, np.float32), np.asarray(Fc, np.int32), target_count=t_c)
                            cs = strip_nonmanifold_and_repair(trimesh.Trimesh(Vs, Fs, process=False, validate=False))
                            if is_strictly_welded_manifold_watertight(cs) and len(cs.faces) >= 24:
                                Vc = np.asarray(cs.vertices, dtype=np.float64)
                                Fc = np.asarray(cs.faces, dtype=np.int64)
                                if cs.volume < 0:
                                    Fc = Fc[:, ::-1].copy()
                        except Exception:
                            pass
                    out_parts.append((Vc, Fc))
                V2, F2 = _combine_solids(out_parts, sid, e['category'], min_tris=820 if sum(len(p[1]) for p in out_parts) < 820 else 0)
        if len(F2) < old_t and 800 <= len(F2) <= 2000:
            _set_entry_geom(e, V2, F2, attrs=None)
            capped.append(f'{sid}:{old_t}->{len(F2)}')
            print(f'  [TubeCap:QEM] {pod}:{sid} {old_t} -> {len(F2)} tris')
        else:
            if c_rec is not None:
                print(f'  [TubeCap:WARN] {pod}:{sid} stayed {old_t} tris (QEM gave {len(F2)})')
    return capped


# ---------------------------------------------------------------------------
# HIP: Wave A + Wave C (male pelvis, perineum, spermatic cord, lumens) + Wave D
# ---------------------------------------------------------------------------
def build_hip(
    entries: dict[str, dict[str, Any]],
    cv5_hip: dict[str, dict[str, Any]],
    out_curves: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    meta: dict[str, Any] = {'reclassified': [], 'added': [], 'modified': [], 'tubesCapped': [], 'warnings': []}

    # Wave A: Reclassify ductus_deferens_r/l ligament -> viscus
    for dd in ('ductus_deferens_r', 'ductus_deferens_l'):
        if dd in entries:
            old_cat = entries[dd]['category']
            entries[dd]['category'] = 'viscus'
            entries[dd]['extras']['category'] = 'viscus'
            if 'manifest' in entries[dd]:
                entries[dd]['manifest']['category'] = 'viscus'
            meta['reclassified'].append({'id': dd, 'from': old_cat, 'to': 'viscus', 'wave': 'A'})

    # Sanity guard: confirm triradiate/_l remain absent
    for rem in ('triradiate', 'triradiate_l'):
        if rem in entries:
            del entries[rem]

    # Cap existing analytic_tubes > 2000 tris
    meta['tubesCapped'] = cap_existing_analytic_tubes('hip', entries, cv5_hip, out_curves, max_tris=1900, target_tris=1680)

    # Wave C helpers anchored directly to existing male pelvic landmarks
    skin_mesh = trimesh.Trimesh(entries['skin']['V'], entries['skin']['F'], process=False, validate=False)
    peng_frames = {s: _preset_frame('hip', 'peng', s, skin_mesh) for s in ('right', 'left')}

    def _add_hip_c(
        sid: str, name: str, cat: str, prim: str, V: np.ndarray, F: np.ndarray,
        note: str, attrs: dict[str, np.ndarray] | None = None,
        parent_id: str | None = None, layer_role: str | None = None,
        sheet_extras: dict[str, Any] | None = None, min_tris: int = 0,
    ) -> None:
        if prim == 'acoustic_sheet':
            st = open_sheet_topology_stats(V, F, count_comps=False)
            assert st[0] == 0 and st[1] == 0 and st[2] > 0 and st[3] == 0 and st[4] == 0, f'{sid} bad sheet {st}'
        else:
            V, F = _ensure_solid_clean(V, F, sid, cat, min_tris=min_tris)
        entries[sid] = _new_entry(
            sid, name, cat, prim, 'none', V, F, attrs=attrs,
            note=note, parent_organ_id=parent_id, layer_role=layer_role, sheet_extras=sheet_extras,
        )
        meta['added'].append({
            'id': sid, 'category': cat, 'primitiveType': prim,
            'parentOrganId': parent_id, 'provenanceClass': 'original_authored',
            'license': 'original_authored', 'wave': 'C', 'tris': int(len(F)),
        })

    # 1. puborectalis & puborectalis_l (U-sling completing levator ani around anorectal junction)
    rect_V = entries['rectum']['V']
    eas_V = entries['external_anal_sphincter']['V']
    eas_ctr = eas_V.mean(axis=0)
    anorect_z = float(rect_V[rect_V[:, 1] < -0.032, 2].mean())
    for side in ('right', 'left'):
        sfx = '' if side == 'right' else '_l'
        slbl = '' if side == 'right' else ' (L)'
        sx = -1.0 if side == 'right' else 1.0
        # From posterior pubic body (x=sx*0.014, y=-0.030, z=+0.024) sweeping posteroinferiorly around rectum
        P_pr = np.array([
            [sx * 0.013, -0.030, 0.028],
            [sx * 0.019, -0.037, 0.008],
            [sx * 0.022, -0.042, -0.018],
            [sx * 0.021, -0.045, -0.046],
            [sx * 0.016, -0.045, -0.064],
            [sx * 0.007, -0.045, -0.072],
            [sx * 0.001, -0.044, -0.073],
        ], dtype=np.float64)
        P_pr, rm_pr, rn_pr, rl_pr = _resample_spline_pts(P_pr, np.full(len(P_pr), 5.6), np.full(len(P_pr), 3.4), np.zeros(len(P_pr)), 32)
        V_pr, F_pr, A_pr = make_elliptical_tube_mesh(P_pr, rm_pr, rn_pr, roll_rad=rl_pr, ref_n=(0.0, 1.0, 0.0), n_ring=20, min_tris=1280)
        _add_hip_c(
            f'puborectalis{sfx}', f'Puborectalis muscle{slbl}', 'muscle', 'volumetric_solid',
            V_pr, F_pr, 'U-sling component of levator ani wrapping posteriorly behind anorectal junction.',
            attrs=A_pr, min_tris=1240,
        )

    # 2. perineal_membrane (acoustic_sheet, 0.55 mm spanning urogenital triangle between ischiopubic rami)
    ny_pm, nx_pm = 18, 22
    grid_pm = np.zeros((ny_pm, nx_pm, 3), dtype=np.float64)
    vs_pm = np.linspace(0.0, 1.0, ny_pm)  # 0=posterior (perineal body, z=-0.031), 1=anterior (pubic arch, z=+0.029)
    for i, t in enumerate(vs_pm):
        zv = -0.031 + t * 0.060
        half_w = 0.035 * (1.0 - 0.72 * t)  # triangular UG hiatus taper
        half_w = max(half_w, 0.009)
        yv = -0.0565 + 0.0115 * t
        xs = np.linspace(-half_w, half_w, nx_pm)
        for j, xv in enumerate(xs):
            arch = 0.0020 * math.cos((xv / half_w) * math.pi * 0.5)
            grid_pm[i, j] = [xv, yv + arch, zv]
    Vg_pm, Fg_pm = build_open_grid_sheet(grid_pm, smooth_iters=1)
    Vs_pm, Fs_pm, As_pm, ex_pm = make_draped_sheet_mesh(Vg_pm, Fg_pm, thickness_mm=0.55, anisotropy=0.88)
    _add_hip_c(
        'perineal_membrane', 'Perineal membrane', 'fascia', 'acoustic_sheet',
        Vs_pm, Fs_pm, 'Dense fibrous triangular membrane spanning the adult male urogenital triangle.',
        attrs=As_pm, sheet_extras=ex_pm,
    )

    # 3. bulbospongiosus (muscle hugging corpus spongiosum bulb)
    P_bs = np.array([
        [0.0, -0.059, -0.024],
        [0.0, -0.062, -0.010],
        [0.0, -0.064, 0.006],
        [0.0, -0.068, 0.022],
        [0.0, -0.075, 0.034],
    ], dtype=np.float64)
    ro_bs = np.array([0.0125, 0.0145, 0.0140, 0.0120, 0.0105])
    ri_bs = ro_bs - 0.0030
    P_bs, ro_bs_s, ri_bs_s, _ = _resample_spline_pts(P_bs, ro_bs, ri_bs, np.zeros(len(P_bs)), 20)
    V_bs, F_bs = _make_hollow_tube_solid(P_bs, ro_bs_s, ri_bs_s, n_seg=22, ref_n=(0.0, 1.0, 0.0))
    _add_hip_c(
        'bulbospongiosus', 'Bulbospongiosus muscle', 'muscle', 'volumetric_solid',
        V_bs, F_bs, 'Midline superficial perineal muscle investing the bulb of corpus spongiosum.',
        min_tris=1240,
    )

    # 4. ischiocavernosus_r / _l (along medial ischiopubic rami covering penile crura)
    for side in ('right', 'left'):
        r_sfx = '_r' if side == 'right' else '_l'
        slbl = ' (R)' if side == 'right' else ' (L)'
        sx = -1.0 if side == 'right' else 1.0
        P_ic = np.array([
            [sx * 0.034, -0.058, -0.028],
            [sx * 0.029, -0.056, -0.012],
            [sx * 0.024, -0.052, 0.006],
            [sx * 0.018, -0.049, 0.024],
            [sx * 0.013, -0.051, 0.038],
        ], dtype=np.float64)
        P_ic, rm_ic, rn_ic, rl_ic = _resample_spline_pts(P_ic, np.full(5, 5.2), np.full(5, 3.6), np.zeros(5), 28)
        V_ic, F_ic, A_ic = make_elliptical_tube_mesh(P_ic, rm_ic, rn_ic, roll_rad=rl_ic, ref_n=(0.0, 1.0, 0.0), n_ring=20, min_tris=1280)
        _add_hip_c(
            f'ischiocavernosus{r_sfx}', f'Ischiocavernosus muscle{slbl}', 'muscle', 'volumetric_solid',
            V_ic, F_ic, 'Paired perineal muscle enveloping the crus of corpus cavernosum along the ischiopubic ramus.',
            attrs=A_ic, min_tris=1240,
        )

    # 5. sup_transverse_perineal_r / _l & deep_transverse_perineal_r / _l
    for side in ('right', 'left'):
        r_sfx = '_r' if side == 'right' else '_l'
        slbl = ' (R)' if side == 'right' else ' (L)'
        sx = -1.0 if side == 'right' else 1.0
        P_stp = np.array([
            [sx * 0.036, -0.059, -0.032],
            [sx * 0.022, -0.059, -0.032],
            [sx * 0.010, -0.058, -0.031],
            [sx * 0.001, -0.058, -0.031],
        ], dtype=np.float64)
        P_stp, rm_s, rn_s, rl_s = _resample_spline_pts(P_stp, np.full(4, 3.8), np.full(4, 2.4), np.zeros(4), 28)
        V_stp, F_stp, A_stp = make_elliptical_tube_mesh(P_stp, rm_s, rn_s, roll_rad=rl_s, ref_n=(0.0, 1.0, 0.0), n_ring=20, min_tris=1280)
        _add_hip_c(
            f'sup_transverse_perineal{r_sfx}', f'Superficial transverse perineal muscle{slbl}', 'muscle', 'volumetric_solid',
            V_stp, F_stp, 'Paired superficial perineal muscle bridging medial ischial tuberosity to perineal body.',
            attrs=A_stp, min_tris=1240,
        )

        P_dtp = np.array([
            [sx * 0.034, -0.050, -0.029],
            [sx * 0.022, -0.050, -0.028],
            [sx * 0.010, -0.049, -0.028],
            [sx * 0.001, -0.049, -0.028],
        ], dtype=np.float64)
        P_dtp, rm_d, rn_d, rl_d = _resample_spline_pts(P_dtp, np.full(4, 4.6), np.full(4, 2.8), np.zeros(4), 28)
        V_dtp, F_dtp, A_dtp = make_elliptical_tube_mesh(P_dtp, rm_d, rn_d, roll_rad=rl_d, ref_n=(0.0, 1.0, 0.0), n_ring=20, min_tris=1280)
        _add_hip_c(
            f'deep_transverse_perineal{r_sfx}', f'Deep transverse perineal muscle{slbl}', 'muscle', 'volumetric_solid',
            V_dtp, F_dtp, 'Paired deep perineal pouch muscle superior to the perineal membrane.',
            attrs=A_dtp, min_tris=1240,
        )

    # 6. external_urethral_sphincter & internal_anal_sphincter
    ur_V = entries['urethra']['V']
    ur_mem = ur_V[(ur_V[:, 1] >= -0.056) & (ur_V[:, 1] <= -0.044)]
    ur_ctr = ur_mem.mean(axis=0) if len(ur_mem) else np.array([0.0, -0.050, -0.009])
    V_eus, F_eus = _make_torus_ring_solid(ur_ctr, np.array([0.0, 1.0, 0.0]), r_major_m=0.0062, r_radial_m=0.0028, r_axial_m=0.0052, n_u=36, n_v=18)
    _add_hip_c(
        'external_urethral_sphincter', 'External urethral sphincter', 'muscle', 'volumetric_solid',
        V_eus, F_eus, 'Striated annular sphincter encircling the membranous urethra in the deep perineal pouch.',
        min_tris=1240,
    )

    ias_ctr = np.array([float(eas_ctr[0]), -0.046, float(eas_ctr[2])])
    V_ias, F_ias = _make_torus_ring_solid(ias_ctr, np.array([0.0, 1.0, 0.0]), r_major_m=0.0086, r_radial_m=0.0026, r_axial_m=0.0085, n_u=36, n_v=18)
    _add_hip_c(
        'internal_anal_sphincter', 'Internal anal sphincter', 'muscle', 'volumetric_solid',
        V_ias, F_ias, 'Involuntary smooth muscle sphincter ring deep to the external anal sphincter.',
        min_tris=1240,
    )

    # 7. alcocks_pudendal_canal_r / _l (acoustic_sheet 0.35 mm along obturator internus enveloping pudendal NVB)
    for side in ('right', 'left'):
        r_sfx = '_r' if side == 'right' else '_l'
        slbl = ' (R)' if side == 'right' else ' (L)'
        sx = -1.0 if side == 'right' else 1.0
        pud_V = entries['pudendal' if side == 'right' else 'pudendal_l']['V']
        ys_ac = np.linspace(-0.049, -0.024, 18)
        pts_ac = []
        for yv in ys_ac:
            sub = pud_V[np.abs(pud_V[:, 1] - yv) < 0.005]
            if len(sub) >= 3:
                pts_ac.append(sub.mean(axis=0))
            else:
                t = (yv + 0.049) / 0.025
                pts_ac.append(np.array([sx * (0.015 + 0.012 * t), yv, -0.004 - 0.052 * t]))
        P_ac = np.asarray(pts_ac, dtype=np.float64)
        _, N1_ac, N2_ac = _bishop_transport_frame(P_ac, np.array([sx, 0.0, 0.0]))
        n_arc = 16
        angs = np.linspace(-0.68 * math.pi, 0.68 * math.pi, n_arc)
        grid_ac = np.zeros((len(P_ac), n_arc, 3), dtype=np.float64)
        r_ac = 0.0052
        for i in range(len(P_ac)):
            for j, a in enumerate(angs):
                grid_ac[i, j] = P_ac[i] + r_ac * (math.cos(a) * N1_ac[i] + math.sin(a) * N2_ac[i])
        Vg_ac, Fg_ac = build_open_grid_sheet(grid_ac, smooth_iters=1)
        Vs_ac, Fs_ac, As_ac, ex_ac = make_draped_sheet_mesh(Vg_ac, Fg_ac, thickness_mm=0.35, anisotropy=0.86)
        _add_hip_c(
            f'alcocks_pudendal_canal{r_sfx}', f"Alcock's pudendal canal{slbl}", 'fascia', 'acoustic_sheet',
            Vs_ac, Fs_ac, 'Obturator internus fascial tunnel enveloping the pudendal neurovascular bundle.',
            attrs=As_ac, sheet_extras=ex_ac,
        )

    # 8. cremaster_m_r/_l, internal_spermatic_fascia_r/_l, tunica_vaginalis_r/_l
    # Strictly distal/scrotal (y <= -0.055 m -> >30 mm away from PENG slice plane!)
    for side in ('right', 'left'):
        r_sfx = '_r' if side == 'right' else '_l'
        slbl = ' (R)' if side == 'right' else ' (L)'
        t_sid = f'testis{r_sfx}'
        t_V = entries[t_sid]['V']
        t_ctr = t_V.mean(axis=0)
        dd_V = entries[f'ductus_deferens{r_sfx}']['V']
        dd_dist = dd_V[dd_V[:, 1] <= -0.058]
        # Build smooth distal cord centerline from y=-0.058 down to upper testis pole y=-0.112
        ys_c = np.linspace(-0.058, -0.112, 16)
        pts_c = []
        for yv in ys_c:
            sub = dd_dist[np.abs(dd_dist[:, 1] - yv) < 0.008]
            if len(sub) >= 2:
                pts_c.append([float(sub[:, 0].mean()), float(yv), float(sub[:, 2].mean()) - 0.003])
            else:
                pts_c.append([float(t_ctr[0]), float(yv), float(t_ctr[2]) - 0.006])
        P_cord = np.asarray(pts_c, dtype=np.float64)

        # Ensure ZERO PENG slice intersection for safety
        o_pg, l_pg, b_pg, e_pg = peng_frames[side]
        e_dist_mm = np.abs((P_cord - o_pg[None, :]) @ e_pg) * 1000.0
        assert float(e_dist_mm.min()) > 20.0, f'Cord too close to PENG plane ({side}): {e_dist_mm.min():.1f}mm'

        # cremaster_m (closed thin muscular sleeve around distal spermatic cord)
        V_cm, F_cm = _make_hollow_tube_solid(P_cord, r_outer=0.0084, r_inner=0.0068, n_seg=22, ref_n=(0.0, 0.0, 1.0))
        _add_hip_c(
            f'cremaster_m{r_sfx}', f'Cremaster muscle{slbl}', 'muscle', 'volumetric_solid',
            V_cm, F_cm, 'Distal scrotal cremasteric muscular sleeve investing the spermatic cord (distal to PENG plane).',
            min_tris=1240,
        )

        # internal_spermatic_fascia (acoustic_sheet 0.28 mm concentric inside cremaster)
        _, N1_c, N2_c = _bishop_transport_frame(P_cord, np.array([0.0, 0.0, 1.0]))
        angs_isf = np.linspace(-0.92 * math.pi, 0.92 * math.pi, 22)
        grid_isf = np.zeros((len(P_cord), len(angs_isf), 3), dtype=np.float64)
        for i in range(len(P_cord)):
            for j, a in enumerate(angs_isf):
                grid_isf[i, j] = P_cord[i] + 0.0060 * (math.cos(a) * N1_c[i] + math.sin(a) * N2_c[i])
        Vg_isf, Fg_isf = build_open_grid_sheet(grid_isf, smooth_iters=1)
        Vs_isf, Fs_isf, As_isf, ex_isf = make_draped_sheet_mesh(Vg_isf, Fg_isf, thickness_mm=0.28, anisotropy=0.86)
        _add_hip_c(
            f'internal_spermatic_fascia{r_sfx}', f'Internal spermatic fascia{slbl}', 'fascia', 'acoustic_sheet',
            Vs_isf, Fs_isf, 'Innermost spermatic cord fascial investment derived from transversalis fascia (distal to PENG plane).',
            attrs=As_isf, sheet_extras=ex_isf,
        )

        # tunica_vaginalis (acoustic_sheet 0.25 mm parietal serous sac hugging anterior/lateral/medial testis)
        t_rad = 0.5 * (t_V.max(axis=0) - t_V.min(axis=0)) + 0.0022
        nu_tv, nv_tv = 18, 22
        phis = np.linspace(0.18 * math.pi, 0.88 * math.pi, nu_tv)
        thetas = np.linspace(-0.78 * math.pi, 0.78 * math.pi, nv_tv)  # centered on +Z (anterior)
        grid_tv = np.zeros((nu_tv, nv_tv, 3), dtype=np.float64)
        for i, ph in enumerate(phis):
            sp_, cp_ = math.sin(ph), math.cos(ph)
            for j, th in enumerate(thetas):
                grid_tv[i, j] = [
                    t_ctr[0] + t_rad[0] * sp_ * math.sin(th),
                    t_ctr[1] + t_rad[1] * cp_,
                    t_ctr[2] + t_rad[2] * sp_ * math.cos(th),
                ]
        Vg_tv, Fg_tv = build_open_grid_sheet(grid_tv, smooth_iters=1)
        Vs_tv, Fs_tv, As_tv, ex_tv = make_draped_sheet_mesh(Vg_tv, Fg_tv, thickness_mm=0.25, anisotropy=0.84)
        _add_hip_c(
            f'tunica_vaginalis{r_sfx}', f'Tunica vaginalis (parietal){slbl}', 'fascia', 'acoustic_sheet',
            Vs_tv, Fs_tv, 'Parietal serous sac enveloping the anterolateral testis (distal to PENG plane).',
            attrs=As_tv, sheet_extras=ex_tv,
        )

    # 9. sup_hypogastric_plexus & inf_hypogastric_plexus_r / _l
    l5s1_V = entries['disc_l5s1']['V']
    z_ant_prom = float(l5s1_V[:, 2].max()) + 0.0035
    y_prom = float(l5s1_V[:, 1].mean())
    sh_sp = [
        (np.array([[-0.003, y_prom + 0.032, z_ant_prom], [-0.002, y_prom + 0.010, z_ant_prom + 0.001], [0.000, y_prom - 0.016, z_ant_prom - 0.001]]), np.full(3, 1.5), np.full(3, 0.9), np.zeros(3)),
        (np.array([[0.000, y_prom - 0.004, z_ant_prom], [-0.010, y_prom - 0.020, z_ant_prom - 0.004], [-0.019, y_prom - 0.036, z_ant_prom - 0.012]]), np.full(3, 1.2), np.full(3, 0.8), np.zeros(3)),
        (np.array([[0.000, y_prom - 0.004, z_ant_prom], [0.010, y_prom - 0.020, z_ant_prom - 0.004], [0.019, y_prom - 0.036, z_ant_prom - 0.012]]), np.full(3, 1.2), np.full(3, 0.8), np.zeros(3)),
    ]
    V_sh, F_sh, A_sh, sh_s = _build_capped_multi_spline_tube(sh_sp, 'sup_hypogastric_plexus', 'nerve', target_total_tris=960, max_total_tris=1200, min_total_tris=720, n_ring_pref=10)
    _add_hip_c(
        'sup_hypogastric_plexus', 'Superior hypogastric plexus', 'nerve', 'volumetric_solid',
        V_sh, F_sh, 'Retroperitoneal autonomic plexus anterior to the L5-S1 sacral promontory.',
        attrs=A_sh, min_tris=640,
    )

    for side in ('right', 'left'):
        r_sfx = '_r' if side == 'right' else '_l'
        slbl = ' (R)' if side == 'right' else ' (L)'
        sx = -1.0 if side == 'right' else 1.0
        ih_grid = np.zeros((10, 10, 3), dtype=np.float64)
        ys_ih = np.linspace(-0.038, -0.004, 10)
        zs_ih = np.linspace(-0.058, -0.026, 10)
        for i, yv in enumerate(ys_ih):
            for j, zv in enumerate(zs_ih):
                curve_x = sx * (0.029 - 0.004 * math.sin((j / 9.0) * math.pi))
                ih_grid[i, j] = [curve_x, yv, zv]
        V_ih, F_ih = _make_pillow_slab(ih_grid, thickness_m=0.0022)
        _add_hip_c(
            f'inf_hypogastric_plexus{r_sfx}', f'Inferior hypogastric plexus{slbl}', 'nerve', 'volumetric_solid',
            V_ih, F_ih, 'Pelvic autonomic plexus lateral to the rectum and seminal vesicle.',
            min_tris=640,
        )

    # 10. Layered organ lumens: bladder_lumen, sigmoid_lumen, rectum_lumen
    for l_sid, l_name, parent_id, cat, inset_m in (
        ('bladder_lumen', 'Urinary bladder lumen', 'urinary_bladder', 'fluid_viscus', 0.0032),
        ('sigmoid_lumen', 'Sigmoid colon lumen', 'sigmoid_colon', 'bowel', 0.0028),
        ('rectum_lumen', 'Rectum lumen', 'rectum', 'bowel', 0.0030),
    ):
        Vp, Fp = entries[parent_id]['V'], entries[parent_id]['F']
        Vl, Fl = build_inset_lumen_from_wall(Vp, Fp, inset_m=inset_m)
        Vl, Fl = _ensure_solid_clean(Vl, Fl, l_sid, cat, min_tris=640)
        entries[l_sid] = _new_entry(
            l_sid, l_name, cat, 'layered_organ', 'none', Vl, Fl,
            note=f'Inner luminal cavity nested {inset_m*1000:.1f} mm inside {parent_id}.',
            parent_organ_id=parent_id, layer_role='lumen',
        )
        meta['added'].append({
            'id': l_sid, 'category': cat, 'primitiveType': 'layered_organ',
            'parentOrganId': parent_id, 'layerRole': 'lumen',
            'provenanceClass': 'original_authored', 'license': 'original_authored',
            'wave': 'C', 'tris': int(len(Fl)),
        })

    # Verify NONE of cremaster_m, internal_spermatic_fascia, tunica_vaginalis intersect PENG plane!
    for check_base in ('cremaster_m', 'internal_spermatic_fascia', 'tunica_vaginalis'):
        for side in ('right', 'left'):
            r_sfx = '_r' if side == 'right' else '_l'
            sid = f'{check_base}{r_sfx}'
            o_pg, l_pg, b_pg, e_pg = peng_frames[side]
            V = entries[sid]['V']
            e_mm = (V - o_pg[None, :]) @ e_pg * 1000.0
            cross = (e_mm.min() <= 1.4) and (e_mm.max() >= -1.4)
            if cross:
                raise RuntimeError(f'SAFETY VIOLATION: {sid} crosses PENG plane ({e_mm.min():.1f}..{e_mm.max():.1f}mm)')

    # Wave D: Two-tier PN-Hermite + size cap (hip <= 8.4 MB!)
    apply_wave_d_pod(
        'hip',
        entries,
        bone_qem_targets={
            'hip_bone': 32000,
            'hip_bone_l': 32000,
            'sacrum': 18000,
            'femur': 24000,
            'femur_l': 24000,
        },
        sheet_collapse_targets={
            'fascia_lata': (22000, 2.35, True),
            'fascia_lata_l': (22000, 2.35, True),
            'scarpas_fascia': (16000, 2.35, True),
            'scarpas_fascia_l': (16000, 2.35, True),
            'peritoneum_pelvic': (16000, 2.35, True),
            'transversalis': (16000, 2.40, True),
            'investing_abd': (15000, 2.40, True),
            'investing_abd_l': (16000, 2.40, True),
            'it_tract': (11500, 5.80, False),
            'it_tract_l': (11500, 5.80, False),
            'fascia_iliaca': (11000, 2.30, True),
            'fascia_iliaca_l': (11000, 2.30, True),
        },
        roi_margin_mm=25.0,
    )
    return meta


# ---------------------------------------------------------------------------
# LOWER_LIMB: Wave A + Wave B + Wave C + Wave D
# ---------------------------------------------------------------------------
def build_lower_limb(
    entries: dict[str, dict[str, Any]],
    cv5_ll: dict[str, dict[str, Any]],
    delta_doc: dict[str, Any],
    delta_npz: Any,
    out_curves: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    meta: dict[str, Any] = {'added': [], 'splitParents': [], 'tubesCapped': [], 'aliasesKept': [], 'warnings': []}
    d_objs = delta_doc['objects']

    def _load_delta_mesh(nm: str) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        o = d_objs[nm]
        k = o['key']
        V = to_three(delta_npz[f'{k}__V'].astype(np.float64), 'lower_limb')
        F = delta_npz[f'{k}__F'].astype(np.int64)
        FL = delta_npz[f'{k}__FL'].astype(np.uint8)
        return V, F, FL

    def _add_ll(
        sid: str, name: str, cat: str, prim: str, V: np.ndarray, F: np.ndarray,
        note: str, wave: str, parent_id: str | None = None,
        attrs: dict[str, np.ndarray] | None = None,
        layer_role: str | None = None,
        tendon_flag: float | None = None,
        min_tris: int = 0,
        prov: str = 'z_anatomy_direct',
        lic: str = 'CC-BY-SA-4.0',
        src_objs: list[str] | None = None,
    ) -> None:
        if prim != 'acoustic_sheet':
            V, F = _ensure_solid_clean(V, F, sid, cat, min_tris=min_tris)
        entries[sid] = _new_entry(
            sid, name, cat, prim, 'none', V, F, attrs=attrs,
            note=note, parent_organ_id=parent_id, layer_role=layer_role, tendon_flag=tendon_flag,
        )
        meta['added'].append({
            'id': sid, 'category': cat, 'primitiveType': prim,
            'parentOrganId': parent_id, 'provenanceClass': prov,
            'license': lic, 'wave': wave, 'srcObjects': src_objs or [], 'tris': int(len(F)),
        })

    # Cap existing analytic_tubes > 2000 tris (tibial_n/_l, saphenous_n/_l)
    meta['tubesCapped'] = cap_existing_analytic_tubes('lower_limb', entries, cv5_ll, out_curves, max_tris=1900, target_tris=1680)

    # ---- Wave A: Split tendon_sheaths_foot/_l (EDL tendons -> muscle w/ FL=1) + nail_plate_foot/_l ----
    for side in ('right', 'left'):
        r_dot = '.r' if side == 'right' else '.l'
        sfx = '' if side == 'right' else '_l'
        slbl = '' if side == 'right' else ' (L)'
        p_id = f'tendon_sheaths_foot{sfx}'

        # EDL tendon slips (muscle with FL=1 tendon flag!)
        edl_nm = f'Tendon of extensor digitorum longus{r_dot}'
        Ve, Fe, FLe = _load_delta_mesh(edl_nm)
        Ve, Fe = _ensure_solid_clean(Ve, Fe, f'edl_tendon{sfx}', 'muscle', min_tris=1240)
        _add_ll(
            f'edl_tendon{sfx}', f'Extensor digitorum longus tendons{slbl}', 'muscle', 'volumetric_solid',
            Ve, Fe, 'Tendon slips of extensor digitorum longus split from tendon_sheaths_foot (FL=1 tendon flag).',
            wave='A', parent_id=p_id, tendon_flag=1.0, min_tris=1240, src_objs=[edl_nm],
        )

        # Residual tendon_sheaths_foot/_l: keep ONLY the 7 synovial sheaths (bursa)
        sheath_names = [
            f'Common tendon sheath of fibularis muscles{r_dot}',
            f'Plantar tendon sheath of fibularis longus muscle{r_dot}',
            f'Tendon sheath of extensor digitorum longus{r_dot}',
            f'Tendon sheath of flexor digitorum longus{r_dot}',
            f'Tendon sheath of flexor hallucis longus{r_dot}',
            f'Tendon sheath of tibialis anterior{r_dot}',
            f'Tendon sheath of tibialis posterior muscle{r_dot}',
        ]
        parts_sh = [_load_delta_mesh(n)[:2] for n in sheath_names if n in d_objs]
        Vsh, Fsh = _combine_solids(parts_sh, p_id, 'bursa', min_tris=0)
        _set_entry_geom(entries[p_id], Vsh, Fsh, attrs=None)
        entries[p_id]['category'] = 'bursa'
        entries[p_id]['extras']['category'] = 'bursa'
        meta['splitParents'].append({'id': p_id, 'residualCount': len(parts_sh), 'wave': 'A'})

        # Nail plate (foot) -> cartilage
        np_nm = f'Nail plate (foot){r_dot}'
        Vn, Fn, _ = _load_delta_mesh(np_nm)
        _add_ll(
            f'nail_plate_foot{sfx}', f'Nail plate (foot){slbl}', 'cartilage', 'volumetric_solid',
            Vn, Fn, 'Hardened keratin nail plates of digits 1-5 of the foot.',
            wave='A', src_objs=[np_nm],
        )

    # ---- Wave B: Split 7 grouped parents bilaterally from delta ----
    for side in ('right', 'left'):
        r_dot = '.r' if side == 'right' else '.l'
        sfx = '' if side == 'right' else '_l'
        slbl = '' if side == 'right' else ' (L)'

        # 1. tarsal_cuneiforms/_l
        p_cun = f'tarsal_cuneiforms{sfx}'
        cun_specs = [
            (f'medial_cuneiform{sfx}', f'Medial cuneiform{slbl}', f'Medial cuneiform bone{r_dot}'),
            (f'intermediate_cuneiform{sfx}', f'Intermediate cuneiform{slbl}', f'Intermediate cuneiform bone{r_dot}'),
            (f'lateral_cuneiform{sfx}', f'Lateral cuneiform{slbl}', f'Lateral cuneiform bone{r_dot}'),
        ]
        for cid, cname, onm in cun_specs:
            Vc, Fc, _ = _load_delta_mesh(onm)
            _add_ll(cid, cname, 'bone', 'volumetric_solid', Vc, Fc, f'Split from {p_cun}.', 'B', parent_id=p_cun, src_objs=[onm])
        ic_ctr = entries[f'intermediate_cuneiform{sfx}']['V'].mean(axis=0)
        Va, Fa = _make_buried_anchor(ic_ctr, 0.0016)
        _set_entry_geom(entries[p_cun], Va, Fa, attrs=None, extras_update={'layerRole': 'parent_group_anchor'})
        meta['splitParents'].append({'id': p_cun, 'residualCount': 0, 'anchorInside': f'intermediate_cuneiform{sfx}', 'wave': 'B'})

        # 2. foot_phalanges/_l
        p_ph = f'foot_phalanges{sfx}'
        word_map = {1: 'first', 2: 'second', 3: 'third', 4: 'fourth', 5: 'fifth'}
        for d_i in range(1, 6):
            dw = word_map[d_i]
            onm = f'Proximal phalanx of {dw} finger of foot{r_dot}'
            Vp, Fp, _ = _load_delta_mesh(onm)
            _add_ll(f'prox_phalanx_foot_{d_i}{sfx}', f'Proximal phalanx {d_i} (foot){slbl}', 'bone', 'volumetric_solid', Vp, Fp, f'Split from {p_ph}.', 'B', parent_id=p_ph, src_objs=[onm])
            if d_i >= 2:
                onm_m = f'Middle phalanx of {dw} finger of foot{r_dot}'
                Vm, Fm, _ = _load_delta_mesh(onm_m)
                _add_ll(f'mid_phalanx_foot_{d_i}{sfx}', f'Middle phalanx {d_i} (foot){slbl}', 'bone', 'volumetric_solid', Vm, Fm, f'Split from {p_ph}.', 'B', parent_id=p_ph, src_objs=[onm_m])
            onm_d = f'Distal phalanx of {dw} finger of foot{r_dot}'
            Vd, Fd, _ = _load_delta_mesh(onm_d)
            _add_ll(f'dist_phalanx_foot_{d_i}{sfx}', f'Distal phalanx {d_i} (foot){slbl}', 'bone', 'volumetric_solid', Vd, Fd, f'Split from {p_ph}.', 'B', parent_id=p_ph, src_objs=[onm_d])
        p2_ctr = entries[f'prox_phalanx_foot_2{sfx}']['V'].mean(axis=0)
        Vap, Fap = _make_buried_anchor(p2_ctr, 0.0014)
        _set_entry_geom(entries[p_ph], Vap, Fap, attrs=None, extras_update={'layerRole': 'parent_group_anchor'})
        meta['splitParents'].append({'id': p_ph, 'residualCount': 0, 'anchorInside': f'prox_phalanx_foot_2{sfx}', 'wave': 'B'})

        # 3. ankle_tarsal_ligs/_l
        p_al = f'ankle_tarsal_ligs{sfx}'
        ankle_specs = [
            (f'atfl{sfx}', f'Anterior talofibular ligament{slbl}', [f'Anterior talofibular ligament{r_dot}']),
            (f'cfl{sfx}', f'Calcaneofibular ligament{slbl}', [f'Calcaneofibular ligament{r_dot}']),
            (f'ptfl{sfx}', f'Posterior talofibular ligament{slbl}', [f'Posterior talofibular ligament{r_dot}']),
            (f'ant_tibiofibular_lig{sfx}', f'Anterior tibiofibular ligament{slbl}', [f'Anterior tibiofibular ligament{r_dot}']),
            (f'post_tibiofibular_lig{sfx}', f'Posterior tibiofibular ligament{slbl}', [f'Posterior tibiofibular ligament{r_dot}']),
            (f'deltoid_lig{sfx}', f'Deltoid (medial collateral) ligament{slbl}', [f'Tibionavicular ligament{r_dot}', f'Tibiocalcaneal ligament{r_dot}', f'Posterior tibiotalar ligament{r_dot}']),
            (f'spring_calcaneonavicular_lig{sfx}', f'Spring (plantar calcaneonavicular) ligament{slbl}', [f'Plantar calcaneonavicular ligament{r_dot}']),
            (f'interosseous_talocalcaneal_lig{sfx}', f'Interosseous talocalcaneal ligament{slbl}', [f'Talocalcaneal interosseous ligament{r_dot}']),
        ]
        used_al: set[str] = set()
        for aid, aname, onms in ankle_specs:
            used_al.update(onms)
            parts = [_load_delta_mesh(o)[:2] for o in onms if o in d_objs]
            Va_l, Fa_l = _combine_solids(parts, aid, 'ligament', min_tris=640)
            _add_ll(aid, aname, 'ligament', 'volumetric_solid', Va_l, Fa_l, f'Split from {p_al}.', 'B', parent_id=p_al, min_tris=640, src_objs=onms)
        rem_al = [o for o in delta_doc['waveBGroups']['lower_limb'][p_al]['spec'] if o not in used_al and o in d_objs]
        parts_ral = []
        for o in rem_al:
            Vo, Fo, _ = _load_delta_mesh(o)
            if 'Long plantar' in o and len(Fo) > 1200:
                Vo, Fo = _gentle_qem_solid(Vo, Fo, 1000, o)
            parts_ral.append((Vo, Fo))
        Vral, Fral = _combine_solids(parts_ral, p_al, 'ligament', min_tris=640)
        _set_entry_geom(entries[p_al], Vral, Fral, attrs=None)
        meta['splitParents'].append({'id': p_al, 'residualCount': len(rem_al), 'wave': 'B'})

        # 4. knee_ligs_extra/_l (keep existing standalone oblique_popliteal_lig/_l untouched!)
        p_kl = f'knee_ligs_extra{sfx}'
        knee_specs = [
            (f'arcuate_popliteal_lig{sfx}', f'Arcuate popliteal ligament{slbl}', [f'Arcuate popliteal ligament{r_dot}']),
            (f'sup_tibiofibular_capsule{sfx}', f'Superior tibiofibular joint capsule{slbl}', [f'Articular capsule of superior tibiofibular joint{r_dot}']),
            (f'coronary_meniscotibial_ligs{sfx}', f'Coronary (meniscotibial) ligaments{slbl}', [
                f'Anterior meniscotibial ligament (Medial meniscus){r_dot}',
                f'Posterior meniscotibial ligament (Medial meniscus){r_dot}',
                f'Anterior meniscotibial ligament (Lateral meniscus){r_dot}',
                f'Posterior meniscotibial ligament (Lateral meniscus){r_dot}',
            ]),
        ]
        used_kl: set[str] = set()
        for kid, kname, onms in knee_specs:
            used_kl.update(onms)
            parts = [_load_delta_mesh(o)[:2] for o in onms if o in d_objs]
            Vk, Fk = _combine_solids(parts, kid, 'ligament', min_tris=640)
            _add_ll(kid, kname, 'ligament', 'volumetric_solid', Vk, Fk, f'Split from {p_kl}.', 'B', parent_id=p_kl, min_tris=640, src_objs=onms)
        rem_kl = [o for o in delta_doc['waveBGroups']['lower_limb'][p_kl]['spec'] if o not in used_kl and o in d_objs]
        Vrkl, Frkl = _combine_solids([_load_delta_mesh(o)[:2] for o in rem_kl], p_kl, 'ligament', min_tris=640)
        _set_entry_geom(entries[p_kl], Vrkl, Frkl, attrs=None)
        meta['splitParents'].append({'id': p_kl, 'residualCount': len(rem_kl), 'wave': 'B'})
        if f'oblique_popliteal_lig{sfx}' in entries:
            meta['aliasesKept'].append({'requested': f'oblique_popliteal_lig{sfx}', 'existing': f'oblique_popliteal_lig{sfx}', 'note': 'Pre-existing standalone structure kept intact.'})

        # 5. knee_bursae_other/_l
        p_kb = f'knee_bursae_other{sfx}'
        sg_objs = [f'Semimembranosus bursa{r_dot}', f'Medial subtendinous bursa of gastrocnemius muscle{r_dot}']
        parts_sg = [_load_delta_mesh(o)[:2] for o in sg_objs if o in d_objs]
        Vsg, Fsg = _combine_solids(parts_sg, f'semimembranosus_gastroc_bursa{sfx}', 'bursa', min_tris=0)
        _add_ll(
            f'semimembranosus_gastroc_bursa{sfx}', f'Semimembranosus-gastrocnemius bursa{slbl}', 'bursa', 'volumetric_solid',
            Vsg, Fsg, f'Split from {p_kb} (Baker cyst anatomical site).', 'B', parent_id=p_kb, src_objs=sg_objs,
        )
        rem_kb = [o for o in delta_doc['waveBGroups']['lower_limb'][p_kb]['spec'] if o not in sg_objs and o in d_objs]
        Vrkb, Frkb = _combine_solids([_load_delta_mesh(o)[:2] for o in rem_kb], p_kb, 'bursa', min_tris=0)
        _set_entry_geom(entries[p_kb], Vrkb, Frkb, attrs=None)
        meta['splitParents'].append({'id': p_kb, 'residualCount': len(rem_kb), 'wave': 'B'})

        # 6. foot_intrinsic_deep/_l
        p_fi = f'foot_intrinsic_deep{sfx}'
        fi_specs = [
            (f'flexor_hallucis_brevis{sfx}', f'Flexor hallucis brevis{slbl}', [f'Medial head of flexor hallucis brevis{r_dot}', f'Lateral head of flexor hallucis brevis{r_dot}']),
            (f'adductor_hallucis{sfx}', f'Adductor hallucis{slbl}', [f'Oblique head of adductor hallucis{r_dot}', f'Transverse head of adductor hallucis{r_dot}']),
            (f'fdm_foot{sfx}', f'Flexor digiti minimi (foot){slbl}', [f'Flexor digiti minimi of foot{r_dot}']),
            (f'lumbricals_foot{sfx}', f'Lumbrical muscles of foot{slbl}', [f'Lumbrical muscles of foot{r_dot}']),
            (f'dorsal_interossei_foot{sfx}', f'Dorsal interossei of foot{slbl}', [f'Dorsal interossei muscles of foot{r_dot}']),
            (f'plantar_interossei_foot{sfx}', f'Plantar interossei of foot{slbl}', [f'Plantar interossei muscles{r_dot}']),
        ]
        used_fi: set[str] = set()
        for fid, fname, onms in fi_specs:
            used_fi.update(onms)
            parts = [_load_delta_mesh(o)[:2] for o in onms if o in d_objs]
            Vf, Ff = _combine_solids(parts, fid, 'muscle', min_tris=1240)
            _add_ll(fid, fname, 'muscle', 'volumetric_solid', Vf, Ff, f'Split from {p_fi}.', 'B', parent_id=p_fi, min_tris=1240, src_objs=onms)
        # Residual: (Opponens digiti minimi muscle of foot).{r,l}
        rem_fi = [o for o in delta_doc['waveBGroups']['lower_limb'][p_fi]['spec'] if o not in used_fi and o in d_objs]
        Vrfi, Frfi = _combine_solids([_load_delta_mesh(o)[:2] for o in rem_fi], p_fi, 'muscle', min_tris=1240)
        _set_entry_geom(entries[p_fi], Vrfi, Frfi, attrs=None)
        meta['splitParents'].append({'id': p_fi, 'residualCount': len(rem_fi), 'wave': 'B'})

        # 7. foot_nerves_distal/_l (analytic_tube from delta curve['splines']!)
        p_fn = f'foot_nerves_distal{sfx}'
        med_nm = 'Common plantar digital branches of medial plantar nerve' if side == 'right' else 'Common plantar digital branches of medial plantar nerve.l'
        lat_nm = f'Common plantar digital branches of lateral plantar nerve{r_dot}'
        dor_nms = [f'Dorsal digital branches of deep fibular nerve{r_dot}', f'Dorsal digital branches of superficial fibular nerve{r_dot}']

        for nid, nname, onms in (
            (f'common_plantar_digital_med_n{sfx}', f'Common plantar digital nerves (medial){slbl}', [med_nm]),
            (f'common_plantar_digital_lat_n{sfx}', f'Common plantar digital nerves (lateral){slbl}', [lat_nm]),
            (f'dorsal_digital_foot_n{sfx}', f'Dorsal digital nerves of foot{slbl}', dor_nms),
        ):
            splines_all = []
            for onm in onms:
                splines_all.extend(_delta_curve_splines_three(d_objs[onm], 'lower_limb'))
            Vn_t, Fn_t, An_t, sp_fin = _build_capped_multi_spline_tube(
                splines_all, nid, 'nerve',
                target_total_tris=1280 if len(splines_all) <= 4 else 1600,
                max_total_tris=1900, min_total_tris=800, n_ring_pref=10,
            )
            _add_ll(nid, nname, 'nerve', 'analytic_tube', Vn_t, Fn_t, f'Analytic tube split from {p_fn}.', 'B', parent_id=p_fn, attrs=An_t, src_objs=onms)
            out_curves[nid] = _make_curve_record(nid, 'nerve', 'none', 'lower_limb', sp_fin, 'z_anatomy_delta_curve')

        used_fn = {med_nm, lat_nm, *dor_nms}
        rem_fn = [o for o in delta_doc['waveBGroups']['lower_limb'][p_fn]['spec'] if o not in used_fn and o in d_objs]
        rem_splines = []
        for onm in rem_fn:
            if 'curve' in d_objs[onm]:
                rem_splines.extend(_delta_curve_splines_three(d_objs[onm], 'lower_limb'))
        if rem_splines:
            # Cap safely even with many proper plantar digital branches: sample longest <= 8 or thin ring=6->8
            rem_splines_use = sorted(rem_splines, key=lambda s: -float(np.linalg.norm(np.diff(s[0], axis=0), axis=1).sum()))[:10]
            Vrfn, Frfn, Arfn, _ = _build_capped_multi_spline_tube(
                rem_splines_use, p_fn, 'nerve',
                target_total_tris=1600, max_total_tris=1960, min_total_tris=800, n_ring_pref=8,
            )
            _set_entry_geom(entries[p_fn], Vrfn, Frfn, Arfn, extras_update={'primitiveType': 'analytic_tube'})
            out_curves[p_fn] = _make_curve_record(p_fn, 'nerve', 'none', 'lower_limb', rem_splines_use, 'z_anatomy_delta_residual')
        meta['splitParents'].append({'id': p_fn, 'residualCount': len(rem_fn), 'wave': 'B'})

    # ---- Wave C: Clean-room SPL Knee / Ankle / Foot MSK parity ----
    for side in ('right', 'left'):
        sfx = '' if side == 'right' else '_l'
        slbl = '' if side == 'right' else ' (L)'
        pat_V = entries[f'patella{sfx}']['V']
        tib_V = entries[f'tibia{sfx}']['V']
        tal_V = entries[f'talus{sfx}']['V']
        hof_V = entries[f'hoffa_fat_pad{sfx}']['V']
        rf_V = entries[f'rectus_fem{sfx}']['V']

        x_pat_mid = float(0.5 * (pat_V[:, 0].min() + pat_V[:, 0].max()))
        z_pat_ant = float(pat_V[:, 2].max())
        y_pat_top = float(pat_V[:, 1].max())
        y_pat_bot = float(pat_V[:, 1].min())

        # Tibial tuberosity (anterior prominence)
        tub = tib_V[(tib_V[:, 1] > -0.015) & (tib_V[:, 1] < 0.025) & (tib_V[:, 2] > 0.020)]
        tub_pt = tub[np.argmax(tub[:, 2])] if len(tub) else np.array([x_pat_mid, 0.016, 0.030])

        # 1. quadriceps_tendon/_l (ligament with FL=1 tendon flag, superior patellar pole -> distal quad)
        qt_M, qt_N = 16, 12
        grid_qt = np.zeros((qt_M, qt_N, 3), dtype=np.float64)
        ys_qt = np.linspace(y_pat_top - 0.004, y_pat_top + 0.056, qt_M)
        for i, yv in enumerate(ys_qt):
            t = i / (qt_M - 1)
            sub = rf_V[np.abs(rf_V[:, 1] - yv) < 0.010]
            z_ant = float(sub[:, 2].max()) + 0.0018 if len(sub) >= 4 else (z_pat_ant + 0.001 + 0.012 * t)
            half_w = 0.014 + 0.005 * t
            xs = np.linspace(x_pat_mid - half_w, x_pat_mid + half_w, qt_N)
            for j, xv in enumerate(xs):
                camber = -0.0022 * ((xv - x_pat_mid) / half_w) ** 2
                grid_qt[i, j] = [xv, yv, z_ant + camber]
        Vqt, Fqt = _make_pillow_slab(grid_qt, thickness_m=0.0062)
        _add_ll(
            f'quadriceps_tendon{sfx}', f'Quadriceps tendon{slbl}', 'ligament', 'volumetric_solid',
            Vqt, Fqt, 'Layered distal quadriceps tendon attaching onto the superior patellar pole.',
            wave='C', tendon_flag=1.0, min_tris=640, prov='original_authored', lic='original_authored',
        )

        # 2. patellar_tendon/_l (ligament with FL=1 tendon flag, inferior patellar pole -> tibial tuberosity, superficial to Hoffa)
        pt_M, pt_N = 18, 12
        grid_pt = np.zeros((pt_M, pt_N, 3), dtype=np.float64)
        y_top_pt = y_pat_bot + 0.006
        y_bot_pt = float(tub_pt[1]) - 0.004
        z_hof_ant = float(hof_V[:, 2].max()) + 0.0035
        for i in range(pt_M):
            t = i / (pt_M - 1)
            yv = y_top_pt + t * (y_bot_pt - y_top_pt)
            xc = x_pat_mid + t * (float(tub_pt[0]) - x_pat_mid)
            zc = max(z_hof_ant + 0.002, (z_pat_ant - 0.001) + t * ((float(tub_pt[2]) + 0.003) - (z_pat_ant - 0.001)))
            half_w = 0.0135 - 0.0020 * t
            xs = np.linspace(xc - half_w, xc + half_w, pt_N)
            for j, xv in enumerate(xs):
                camber = -0.0018 * ((xv - xc) / half_w) ** 2
                grid_pt[i, j] = [xv, yv, zc + camber]
        Vpt, Fpt = _make_pillow_slab(grid_pt, thickness_m=0.0048)
        _add_ll(
            f'patellar_tendon{sfx}', f'Patellar tendon{slbl}', 'ligament', 'volumetric_solid',
            Vpt, Fpt, 'Patellar tendon connecting inferior patellar pole to tibial tuberosity superficial to Hoffa fat pad.',
            wave='C', tendon_flag=1.0, min_tris=640, prov='original_authored', lic='original_authored',
        )

        # 3. patellar_cartilage/_l (posterior patellar hyaline cartilage layer)
        pc_M, pc_N = 14, 14
        grid_pc = np.zeros((pc_M, pc_N, 3), dtype=np.float64)
        p_post = pat_V[pat_V[:, 2] < z_pat_ant - 0.011]
        x0, x1 = float(np.quantile(p_post[:, 0], 0.12)), float(np.quantile(p_post[:, 0], 0.88))
        y0, y1 = float(np.quantile(p_post[:, 1], 0.15)), float(np.quantile(p_post[:, 1], 0.88))
        p_tree = cKDTree(p_post)
        for i, yv in enumerate(np.linspace(y0, y1, pc_M)):
            for j, xv in enumerate(np.linspace(x0, x1, pc_N)):
                _, nn = p_tree.query([xv, yv, float(p_post[:, 2].min())])
                zp = float(p_post[nn, 2]) - 0.0016
                grid_pc[i, j] = [xv, yv, zp]
        Vpc, Fpc = _make_pillow_slab(grid_pc, thickness_m=0.0032)
        _add_ll(
            f'patellar_cartilage{sfx}', f'Patellar articular cartilage{slbl}', 'cartilage', 'volumetric_solid',
            Vpc, Fpc, 'Hyaline articular cartilage coating posterior patellar facets.',
            wave='C', min_tris=640, prov='original_authored', lic='original_authored',
        )

        # 4. tibial_plateau_cartilage/_l (medial + lateral plateau hyaline pads)
        plat = tib_V[tib_V[:, 1] > 0.038]
        x_lo_t, x_hi_t = float(plat[:, 0].min()), float(plat[:, 0].max())
        x_mid_t = 0.5 * (x_lo_t + x_hi_t)
        z_mid_t = 0.5 * (float(plat[:, 2].min()) + float(plat[:, 2].max()))
        pads = []
        for frac_lo, frac_hi in ((0.10, 0.43), (0.57, 0.90)):
            px0 = x_lo_t + frac_lo * (x_hi_t - x_lo_t)
            px1 = x_lo_t + frac_hi * (x_hi_t - x_lo_t)
            g_tp = np.zeros((10, 10, 3), dtype=np.float64)
            z_span = 0.015
            for i, zv in enumerate(np.linspace(z_mid_t - z_span, z_mid_t + z_span, 10)):
                for j, xv in enumerate(np.linspace(px0, px1, 10)):
                    near = plat[(np.abs(plat[:, 0] - xv) < 0.008) & (np.abs(plat[:, 2] - zv) < 0.008)]
                    yv = float(near[:, 1].max()) + 0.0014 if len(near) else 0.051
                    g_tp[i, j] = [xv, yv, zv]
            pads.append(_make_pillow_slab(g_tp, thickness_m=0.0026))
        Vtp, Ftp = _combine_solids(pads, f'tibial_plateau_cartilage{sfx}', 'cartilage', min_tris=640)
        _add_ll(
            f'tibial_plateau_cartilage{sfx}', f'Tibial plateau cartilage{slbl}', 'cartilage', 'volumetric_solid',
            Vtp, Ftp, 'Medial and lateral hyaline cartilage layers of the tibial plateau.',
            wave='C', min_tris=640, prov='original_authored', lic='original_authored',
        )

        # 5. tibial_plafond_cartilage/_l (distal tibial articular dome above talus)
        tal_dome = tal_V[tal_V[:, 1] > -0.304]
        plaf_x0, plaf_x1 = float(np.quantile(tal_dome[:, 0], 0.14)), float(np.quantile(tal_dome[:, 0], 0.86))
        plaf_z0, plaf_z1 = float(np.quantile(tal_dome[:, 2], 0.16)), float(np.quantile(tal_dome[:, 2], 0.78))
        g_pf = np.zeros((12, 12, 3), dtype=np.float64)
        for i, zv in enumerate(np.linspace(plaf_z0, plaf_z1, 12)):
            for j, xv in enumerate(np.linspace(plaf_x0, plaf_x1, 12)):
                near = tal_dome[(np.abs(tal_dome[:, 0] - xv) < 0.006) & (np.abs(tal_dome[:, 2] - zv) < 0.006)]
                yv = float(near[:, 1].max()) + 0.0018 if len(near) else -0.296
                g_pf[i, j] = [xv, yv, zv]
        Vpf, Fpf = _make_pillow_slab(g_pf, thickness_m=0.0020)
        _add_ll(
            f'tibial_plafond_cartilage{sfx}', f'Tibial plafond cartilage{slbl}', 'cartilage', 'volumetric_solid',
            Vpf, Fpf, 'Hyaline articular cartilage lining the distal tibial plafond over the talar dome.',
            wave='C', min_tris=640, prov='original_authored', lic='original_authored',
        )

        # 6. Pre-existing bursae verification (do NOT duplicate IDs or cast double echoes!)
        for req_b, note_b in (
            (f'prepatellar_bursa{sfx}', 'Pre-existing watertight bursa kept intact (no duplicate).'),
            (f'deep_infrapatellar_bursa{sfx}', 'Pre-existing watertight bursa kept intact (no duplicate).'),
        ):
            if req_b in entries:
                meta['aliasesKept'].append({'requested': req_b, 'existing': req_b, 'note': note_b})
        if f'anserine_bursa{sfx}' in entries:
            meta['aliasesKept'].append({
                'requested': f'pes_anserine_bursa{sfx}',
                'existing': f'anserine_bursa{sfx}',
                'note': 'Baseline anserine_bursa already represents Pes anserine bursa; kept without overlapping duplicate.',
            })

        # 7. plantar_plates_pulleys/_l (5 MTP plantar plates + A1 pulley arcs beneath metatarsal heads 1-5)
        pp_parts = []
        for d_i in range(1, 6):
            mt_V = entries[f'metatarsal_{d_i}{sfx}']['V']
            hd = mt_V[mt_V[:, 2] > mt_V[:, 2].max() - 0.015]
            hx = float(hd[:, 0].mean())
            hy_bot = float(hd[:, 1].min()) - 0.0018
            hz = float(hd[:, 2].mean())
            hw = 0.0055 if d_i == 1 else 0.0038
            g_pp = np.zeros((7, 7, 3), dtype=np.float64)
            for i, dz in enumerate(np.linspace(-0.0055, 0.0065, 7)):
                for j, dx in enumerate(np.linspace(-hw, hw, 7)):
                    g_pp[i, j] = [hx + dx, hy_bot, hz + dz]
            pp_parts.append(_make_pillow_slab(g_pp, thickness_m=0.0020))
        Vpp, Fpp = _combine_solids(pp_parts, f'plantar_plates_pulleys{sfx}', 'ligament', min_tris=640)
        _add_ll(
            f'plantar_plates_pulleys{sfx}', f'Plantar plates and A1 pulleys (MTP 1-5){slbl}', 'ligament', 'volumetric_solid',
            Vpp, Fpp, 'Fibrocartilaginous plantar plates underlying metatarsophalangeal joints 1-5.',
            wave='C', min_tris=640, prov='original_authored', lic='original_authored',
        )

    # Wave D: Two-tier PN-Hermite + size cap (lower_limb <= 9.2 MB!)
    apply_wave_d_pod(
        'lower_limb',
        entries,
        bone_qem_targets={
            'femur': 32000,
            'femur_l': 32000,
            'tibia': 36000,
            'tibia_l': 36000,
            'fibula': 25000,
            'fibula_l': 25000,
            'calcaneus': 9000,
            'talus': 7600,
            'talus_l': 7600,
            'cuboid': 3800,
            'navicular': 3800,
        },
        sheet_collapse_targets={
            'fascia_lata': (24000, 2.35, True),
            'fascia_lata_l': (22000, 2.35, True),
            'crural_fascia': (16500, 2.35, True),
            'crural_fascia_l': (15500, 2.35, True),
            'it_tract': (13500, 5.80, False),
            'it_tract_l': (13500, 5.80, False),
            'med_fem_im_septum': (11500, 2.35, True),
            'med_fem_im_septum_l': (11500, 2.35, True),
            'vl_paraneural': (8000, 2.15, True),
            'vl_paraneural_l': (8000, 2.15, True),
        },
        roi_margin_mm=25.0,
    )
    # Re-stamp FL=1 tendon flag (COLOR_0.r = 1.0) in case Wave D resized vertices
    for tsid in ('edl_tendon', 'edl_tendon_l', 'quadriceps_tendon', 'quadriceps_tendon_l', 'patellar_tendon', 'patellar_tendon_l'):
        if tsid in entries:
            e = entries[tsid]
            nv = len(e['V'])
            a = dict(e.get('attrs') or {})
            t_arr = np.ones(nv, dtype=np.float64)
            ao_arr = a.get('ao', np.ones(nv, dtype=np.float64))
            aux_arr = a.get('aux', np.zeros(nv, dtype=np.float64))
            if len(ao_arr) != nv:
                ao_arr = np.ones(nv, dtype=np.float64)
            if len(aux_arr) != nv:
                aux_arr = np.zeros(nv, dtype=np.float64)
            a['tendon'] = t_arr
            a['ao'] = ao_arr
            a['aux'] = aux_arr
            col0 = np.column_stack([t_arr.astype(np.float32), ao_arr.astype(np.float32), aux_arr.astype(np.float32), np.ones(nv, dtype=np.float32)])
            a['COLOR_0'] = col0
            e['attrs'] = a
            e['COLOR_0'] = col0
    return meta


# ---------------------------------------------------------------------------
# Verification helper (topology, edge p95, analytic_tube tris)
# ---------------------------------------------------------------------------
def audit_pod(pod: str, entries: dict[str, dict[str, Any]]) -> dict[str, Any]:
    defects: list[str] = []
    bone_p95: list[tuple[float, str]] = []
    sheet_p95: list[tuple[float, str]] = []
    tubes_over: list[str] = []
    tubes_under: list[str] = []
    roi14 = get_pod_roi_filter_fn(pod, margin_mm=14.0)
    roi_bone_fail, roi_sheet_fail, roi_mus_fail = [], [], []
    max_verts = 0
    total_tris = 0

    for sid, e in entries.items():
        cat = e['category']
        prim = e.get('primitiveType', 'volumetric_solid')
        V, F = e['V'], e['F']
        max_verts = max(max_verts, len(V))
        total_tris += len(F)
        if sid == 'skin' or cat == 'skin':
            continue
        if len(V) >= 65535:
            defects.append(f'{sid}:verts={len(V)}')
        if prim == 'acoustic_sheet':
            st = open_sheet_topology_stats(V, F, count_comps=False)
            if st[0] != 0 or st[1] != 0 or st[3] != 0 or st[4] != 0 or st[2] == 0:
                defects.append(f'{sid}:sheet_topo={st}')
        else:
            st = welded_topology_stats(V, F, count_comps=False)
            if st[0] != 0 or st[1] != 0 or st[2] != 0 or st[3] != 0 or st[5] <= 0.0:
                defects.append(f'{sid}:solid_topo={st}')
        if prim == 'analytic_tube':
            if len(F) > 2000:
                tubes_over.append(f'{sid}:{len(F)}')
            elif len(F) < 800:
                tubes_under.append(f'{sid}:{len(F)}')
        if cat == 'bone' or prim == 'acoustic_sheet' or cat == 'muscle':
            p95, mx = _edge_p95_max_mm(V, F)
            if cat == 'bone':
                bone_p95.append((p95, sid))
            if prim == 'acoustic_sheet':
                sheet_p95.append((p95, sid))
            in_v = roi14(V)
            if np.any(in_v):
                eu, _, _, _, _ = _unique_undirected_edges(F)
                em = in_v[eu[:, 0]] | in_v[eu[:, 1]]
                if np.any(em):
                    rlens = np.linalg.norm(V[eu[em, 0]] - V[eu[em, 1]], axis=1) * 1000.0
                    rp95, rmax = float(np.percentile(rlens, 95.0)), float(rlens.max())
                    if cat == 'bone' and (rp95 > 1.8 or rmax > 3.0):
                        roi_bone_fail.append(f'{sid}:p95={rp95:.2f},max={rmax:.2f}')
                    if prim == 'acoustic_sheet' and rp95 > 2.0:
                        roi_sheet_fail.append(f'{sid}:p95={rp95:.2f}')
                    if cat == 'muscle' and rp95 > 4.0:
                        roi_mus_fail.append(f'{sid}:p95={rp95:.2f}')

    bone_p95.sort(reverse=True)
    sheet_p95.sort(reverse=True)
    return {
        'defects': defects,
        'totalTris': total_tris,
        'maxVerts': max_verts,
        'maxBoneP95': {'id': bone_p95[0][1], 'mm': round(bone_p95[0][0], 3)} if bone_p95 else None,
        'maxSheetP95': {'id': sheet_p95[0][1], 'mm': round(sheet_p95[0][0], 3)} if sheet_p95 else None,
        'top5Bones': [(s, round(p, 2)) for p, s in bone_p95[:5]],
        'top5Sheets': [(s, round(p, 2)) for p, s in sheet_p95[:5]],
        'roi14BoneFail': roi_bone_fail,
        'roi14SheetFail': roi_sheet_fail,
        'roi14MuscleFail': roi_mus_fail,
        'tubesOver2000': tubes_over,
        'tubesUnder800': tubes_under,
    }


def main() -> None:
    t0 = time.time()
    delta_doc = json.loads(DELTA_JSON.read_text())
    assert int(delta_doc.get('ncLeakCount', 1)) == 0, 'NC leak in delta!'
    delta_npz = np.load(DELTA_NPZ)
    cv5_all = json.loads((BACKUP_DIR / 'neurovascular_curves_v5.json').read_text())['pods']
    cv5_hip = {s['id']: s for s in cv5_all['hip']['structures']}
    cv5_ll = {s['id']: s for s in cv5_all['lower_limb']['structures']}

    meta_out: dict[str, Any] = {'schemaVersion': '6.0.0', 'shard': 'hip_lower_limb', 'pods': {}}
    curves_out: dict[str, Any] = {'schemaVersion': '6.0.0', 'shard': 'hip_lower_limb', 'pods': {}}

    for pod, builder in (('hip', 'hip'), ('lower_limb', 'lower_limb')):
        print(f'\n=== [v6_build_hl] Building {pod} ===', flush=True)
        manifest, entries = load_backup_pod(pod)
        pod_curves: dict[str, Any] = {}
        if builder == 'hip':
            pod_meta = build_hip(entries, cv5_hip, pod_curves)
        else:
            pod_meta = build_lower_limb(entries, cv5_ll, delta_doc, delta_npz, pod_curves)

        aud = audit_pod(pod, entries)
        print(f'  [Audit] defects={len(aud["defects"])} maxBone={aud["maxBoneP95"]} maxSheet={aud["maxSheetP95"]}')
        if aud['defects']:
            print(f'  [DEFECTS] {aud["defects"][:10]}')
        if aud['roi14BoneFail'] or aud['roi14SheetFail'] or aud['roi14MuscleFail']:
            print(f'  [ROI14] bone={aud["roi14BoneFail"]} sheet={aud["roi14SheetFail"]} mus={aud["roi14MuscleFail"]}')
        if aud['tubesOver2000'] or aud['tubesUnder800']:
            print(f'  [TUBES] over={aud["tubesOver2000"]} under={aud["tubesUnder800"]}')

        stats = save_and_pack_pod(pod, manifest, entries, curves_override=None, vp=16)
        packed_p = pod_packed_glb_path(pod)
        gz_b = len(gzip.compress(packed_p.read_bytes(), compresslevel=6))
        stats['gzBytes'] = gz_b
        stats['packedMB'] = round(stats['packedBytes'] / 1e6, 3)
        stats['packedMiB'] = round(stats['packedBytes'] / (1024 * 1024), 3)
        stats['gzMB'] = round(gz_b / 1e6, 3)
        stats['gzMiB'] = round(gz_b / (1024 * 1024), 3)
        stats['audit'] = aud
        stats['changes'] = pod_meta

        meta_out['pods'][pod] = stats
        curves_out['pods'][pod] = {
            'podOriginMasterMm': cv5_all[pod]['podOriginMasterMm'],
            'structures': [pod_curves[k] for k in sorted(pod_curves.keys())],
        }
        print(
            f'  DONE {pod}: structs={stats["structures"]} tris={stats["totalTris"]} maxVerts={stats["maxVerts"]} '
            f'packed={stats["packedMB"]:.3f}MB ({stats["packedMiB"]:.3f}MiB) gz={stats["gzMB"]:.3f}MB ({stats["gzMiB"]:.3f}MiB)',
            flush=True,
        )

    META_OUT.write_text(json.dumps(meta_out, indent=2) + '\n')
    CURVES_OUT.write_text(json.dumps(curves_out, indent=1) + '\n')
    print(f'\n[v6_build_hl] Finished in {time.time() - t0:.1f}s -> {META_OUT}, {CURVES_OUT}')


if __name__ == '__main__':
    main()
