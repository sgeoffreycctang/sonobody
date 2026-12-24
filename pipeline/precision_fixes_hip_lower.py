#!/usr/bin/env python3
"""Stage 1 Step 1.3 precision geometry, spatial-ordering & elliptical ANALYTIC_TUBE_FIELD fixes
for exclusive pods: `hip` and `lower_limb`.

Strict rules:
- Modifies ONLY `hip` and `lower_limb` raw/packed GLBs, manifests, and `.cache/*_elliptical_curves.json`.
- Records exact added/removed/modified IDs, sizes, and provenance in `.cache/precision_summary_hl.json`.
- Does NOT touch `src/`, any other pod, or `pipeline/provenance_and_graph.py`.
- Zero CC-BY-NC sources (all additions are textbook-authored `original_authored`).
"""
from __future__ import annotations

import gzip
import heapq
import json
import math
import shutil
import sys
from pathlib import Path
from typing import Any, Callable

import numpy as np
import trimesh
from scipy.interpolate import PchipInterpolator
from scipy.ndimage import gaussian_filter1d
from scipy.spatial import cKDTree

PIPE_DIR = Path(__file__).resolve().parent
if str(PIPE_DIR) not in sys.path:
    sys.path.insert(0, str(PIPE_DIR))

from config import (  # noqa: E402
    CACHE_DIR,
    MIN_MESH_R_M,
    NEUROVASCULAR_CURVES_PATH,
    POD_SPECS,
    PRESETS_MANIFEST_PATH,
    master_mm_to_pod_local_m,
    pod_local_m_to_master_mm,
    pod_manifest_path,
    pod_packed_glb_path,
    pod_raw_glb_path,
)
from lossless_geometry import (  # noqa: E402
    _conforming_pn_split,
    _init_fl_mode,
    _unique_undirected_edges,
    build_open_grid_sheet,
    ensure_min_triangles_curved,
)
from mesh_repair import open_sheet_topology_stats, welded_topology_stats  # noqa: E402
from precision_roi import (  # noqa: E402
    _probe_basis,
    _read_accessor,
    _read_glb_chunks,
    _runtime_probe_origin,
    get_pod_roi_filter_fn,
    make_draped_sheet_mesh,
    make_elliptical_tube_mesh,
    save_and_pack_pod,
)
from process import vertex_normals  # noqa: E402

BACKUP_DIR = CACHE_DIR / 'pre_1db_backup'
SUMMARY_PATH = CACHE_DIR / 'precision_summary_hl.json'


# ---------------------------------------------------------------------------
# Backup & loading (idempotent across repeated runs)
# ---------------------------------------------------------------------------
def _ensure_and_load_backup(pod: str) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    raw_src = pod_raw_glb_path(pod)
    man_src = pod_manifest_path(pod)
    raw_bak = BACKUP_DIR / raw_src.name
    man_bak = BACKUP_DIR / man_src.name
    if not raw_bak.exists():
        shutil.copy2(raw_src, raw_bak)
    if not man_bak.exists():
        shutil.copy2(man_src, man_bak)

    manifest_dict = json.loads(man_bak.read_text())
    man_by_id = {s['id']: dict(s) for s in manifest_dict.get('structures', [])}
    gltf, blob = _read_glb_chunks(raw_bak)
    meshes = gltf.get('meshes', [])
    entries: dict[str, dict[str, Any]] = {}
    opt_keys = ('sheetThicknessMm', 'sheetAnisotropy', 'continuityId', 'layerRole', 'parentOrganId')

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
        for k in ('masterId', 'name', 'category', 'primitiveType', 'vesselKind', *opt_keys):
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
        for k in opt_keys:
            if k in ex and ex[k] is not None:
                entry[k] = ex[k]
        entries[sid] = entry
    return manifest_dict, entries


# ---------------------------------------------------------------------------
# Coordinate, frame & curve helpers
# ---------------------------------------------------------------------------
def _three_to_master(pts_three: np.ndarray, pod: str) -> np.ndarray:
    return np.asarray([pod_local_m_to_master_mm(p, pod) for p in pts_three], dtype=np.float64)


def _master_to_three(pts_mm: np.ndarray, pod: str) -> np.ndarray:
    return np.asarray([master_mm_to_pod_local_m(p, pod) for p in pts_mm], dtype=np.float64)


def _smooth_cosine_window(z: np.ndarray, z_lo: float, z_hi: float) -> np.ndarray:
    """C1 window == 1.0 at center, == 0.0 strictly outside [z_lo, z_hi]."""
    mid = 0.5 * (z_lo + z_hi)
    hw = max(0.5 * (z_hi - z_lo), 1e-6)
    t = np.clip((z - mid) / hw, -1.0, 1.0)
    return 0.5 * (1.0 + np.cos(np.pi * t))


def _shared_femoral_shift_mm(z_master_mm: np.ndarray, kind: str, side: str) -> np.ndarray:
    """Exact identical lateral shift (dx_mm) applied to hip AND lower_limb femoral NVB.

    Guarantees 0.000 mm curve endpoint & surface gap across hip<->lower_limb (z=660..840 mm)
    and 0.000 mm change at spine_pain (z>=906 mm) and acb (z<=805 mm).
    """
    # Right side is negative X; Left side is positive X.
    lat_sign = -1.0 if side == 'right' else 1.0
    z = np.asarray(z_master_mm, dtype=np.float64)
    if kind == 'fa':
        return lat_sign * 9.8 * _smooth_cosine_window(z, 810.0, 906.0)
    if kind == 'fv':
        return lat_sign * 10.2 * _smooth_cosine_window(z, 810.0, 906.0)
    if kind == 'fn':
        # Slightly stronger shift so flattened 9.6 mm fn stays completely lateral to fa/iliopect_arch
        return lat_sign * 12.2 * _smooth_cosine_window(z, 805.0, 905.0)
    return np.zeros_like(z)


def _shader_roll_for_major_dir(T: np.ndarray, maj_dir: np.ndarray) -> np.ndarray:
    """Compute exact rollRad matching src/anatomy/localAcousticField.ts:buildOrthogonalRefNormal."""
    n = len(T)
    rolls = np.zeros(n, dtype=np.float64)
    md = np.asarray(maj_dir, dtype=np.float64)
    if md.ndim == 1:
        md = np.repeat(md[None, :], n, axis=0)
    for i in range(n):
        t = T[i] / max(float(np.linalg.norm(T[i])), 1e-12)
        seed = np.array([0.0, 1.0, 0.0]) if abs(float(t[1])) < 0.85 else np.array([1.0, 0.0, 0.0])
        n1 = np.cross(t, seed)
        nl = float(np.linalg.norm(n1))
        if nl < 1e-8:
            continue
        n1 /= nl
        n2 = np.cross(t, n1)
        n2 /= max(float(np.linalg.norm(n2)), 1e-12)
        d = md[i] - float(np.dot(md[i], t)) * t
        dl = float(np.linalg.norm(d))
        if dl < 1e-8:
            continue
        d /= dl
        rolls[i] = math.atan2(float(np.dot(d, n2)), float(np.dot(d, n1)))
    return rolls


def _tangents(P: np.ndarray) -> np.ndarray:
    T = np.zeros_like(P)
    if len(P) < 2:
        T[:, 1] = 1.0
        return T
    T[0] = P[1] - P[0]
    T[-1] = P[-1] - P[-2]
    if len(P) > 2:
        T[1:-1] = P[2:] - P[:-2]
    T /= np.maximum(np.linalg.norm(T, axis=1, keepdims=True), 1e-12)
    return T


def _build_aligned_elliptical_tube(
    pts_three: np.ndarray,
    r_maj_mm: np.ndarray | float,
    r_min_mm: np.ndarray | float,
    maj_dir_three: np.ndarray | tuple[float, float, float],
    n_ring: int = 16,
    min_tris: int = 720,
) -> tuple[np.ndarray, np.ndarray, dict[str, np.ndarray], np.ndarray]:
    """Build elliptical tube mesh whose major axis matches `maj_dir_three`, returning shader `rollRad`."""
    P = np.asarray(pts_three, dtype=np.float64)
    n = len(P)
    rm = np.full(n, float(r_maj_mm)) if np.ndim(r_maj_mm) == 0 else np.asarray(r_maj_mm, dtype=np.float64)
    rn = np.full(n, float(r_min_mm)) if np.ndim(r_min_mm) == 0 else np.asarray(r_min_mm, dtype=np.float64)
    md = np.asarray(maj_dir_three, dtype=np.float64)
    if md.ndim == 1:
        md_arr = np.repeat(md[None, :], n, axis=0)
    else:
        md_arr = md

    # Compute Bishop frame with ref_n = md[0], then roll per station so a1 aligns with md[i]
    T = _tangents(P)
    ref0 = md_arr[0] / max(float(np.linalg.norm(md_arr[0])), 1e-12)
    if abs(float(np.dot(ref0, T[0]))) > 0.90:
        ref0 = np.array([1.0, 0.0, 0.0]) if abs(float(T[0, 0])) < 0.85 else np.array([0.0, 0.0, 1.0])

    # Run Bishop transport matching make_elliptical_tube_mesh
    N1 = np.zeros_like(P)
    N2 = np.zeros_like(P)
    u0 = ref0 - float(np.dot(ref0, T[0])) * T[0]
    u0 /= max(float(np.linalg.norm(u0)), 1e-12)
    N1[0] = u0
    N2[0] = np.cross(T[0], u0)
    for i in range(1, n):
        v = np.cross(T[i - 1], T[i])
        s = float(np.linalg.norm(v))
        c = float(np.clip(np.dot(T[i - 1], T[i]), -1.0, 1.0))
        if s > 1e-10:
            axis = v / s
            ang = math.atan2(s, c)
            prev = N1[i - 1]
            rot = prev * math.cos(ang) + np.cross(axis, prev) * math.sin(ang) + axis * float(np.dot(axis, prev)) * (1.0 - math.cos(ang))
            rot -= float(np.dot(rot, T[i])) * T[i]
            N1[i] = rot / max(float(np.linalg.norm(rot)), 1e-12)
        else:
            prev = N1[i - 1] - float(np.dot(N1[i - 1], T[i])) * T[i]
            N1[i] = prev / max(float(np.linalg.norm(prev)), 1e-12)
        N2[i] = np.cross(T[i], N1[i])

    # Mesh roll aligns N1 -> md_arr
    mesh_roll = np.zeros(n, dtype=np.float64)
    for i in range(n):
        d = md_arr[i] - float(np.dot(md_arr[i], T[i])) * T[i]
        dl = float(np.linalg.norm(d))
        if dl > 1e-6:
            d /= dl
            mesh_roll[i] = math.atan2(float(np.dot(d, N2[i])), float(np.dot(d, N1[i])))
    # Unwrap to avoid 2pi twist between adjacent stations
    mesh_roll = np.unwrap(mesh_roll)

    V, F, attrs = make_elliptical_tube_mesh(
        P, rm, rn, roll_rad=mesh_roll, ref_n=tuple(ref0.tolist()), n_ring=n_ring, min_tris=min_tris,
    )
    shader_roll = _shader_roll_for_major_dir(T, md_arr)
    return V, F, attrs, shader_roll


def _concat_closed_tubes(tubes: list[tuple[np.ndarray, np.ndarray, dict[str, np.ndarray]]]) -> tuple[np.ndarray, np.ndarray, dict[str, np.ndarray]]:
    V_all, F_all = [], []
    norm_all, uv0_all, uv1_all, col0_all = [], [], [], []
    fib_all, fu_all = [], []
    off = 0
    for V, F, attrs in tubes:
        V_all.append(V)
        F_all.append(F + off)
        norm_all.append(attrs['NORMAL'])
        uv0_all.append(attrs['TEXCOORD_0'])
        uv1_all.append(attrs['TEXCOORD_1'])
        col0_all.append(attrs['COLOR_0'])
        fib_all.append(attrs['fiber'])
        fu_all.append(attrs['fiberu'])
        off += len(V)
    Vc = np.vstack(V_all)
    Fc = np.vstack(F_all)
    attrs_c = {
        'normal': np.vstack([a['normal'] for a in (t[2] for t in tubes)]),
        'fiber': np.vstack(fib_all),
        'fiberu': np.concatenate(fu_all),
        'tendon': np.zeros(len(Vc), dtype=np.float64),
        'ao': np.ones(len(Vc), dtype=np.float64),
        'aux': np.zeros(len(Vc), dtype=np.float64),
        'NORMAL': np.vstack(norm_all),
        'TEXCOORD_0': np.vstack(uv0_all),
        'TEXCOORD_1': np.vstack(uv1_all),
        'COLOR_0': np.vstack(col0_all),
    }
    return Vc, Fc, attrs_c


def _make_curve_record(
    sid: str,
    cat: str,
    vessel_kind: str,
    pod: str,
    splines_data: list[tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]],
    source: str = 'arch3d_step13_elliptical',
) -> dict[str, Any]:
    """Build exact neurovascular_curves_v5 / *_elliptical_curves.json structure entry."""
    splines = []
    for sp_i, (pts_three, r_maj_mm, r_min_mm, roll_rad) in enumerate(splines_data):
        P_mm = _three_to_master(pts_three, pod)
        rm = np.asarray(r_maj_mm, dtype=np.float64)
        rn = np.asarray(r_min_mm, dtype=np.float64)
        rl = np.asarray(roll_rad, dtype=np.float64)
        eq_r = np.sqrt(np.maximum(rm * rn, 1e-8))
        splines.append({
            'splineIndex': sp_i,
            'pointsMasterMm': [[round(float(v), 4) for v in p] for p in P_mm],
            'rMajorMm': [round(float(v), 4) for v in rm],
            'rMinorMm': [round(float(v), 4) for v in rn],
            'rollRad': [round(float(v), 4) for v in rl],
            'radiiMm': [round(float(v), 4) for v in eq_r],
            'semiMajorMm': [round(float(v), 4) for v in rm],
            'semiMinorMm': [round(float(v), 4) for v in rn],
        })
    return {
        'id': sid,
        'category': cat,
        'primitiveType': 'analytic_tube',
        'vesselKind': vessel_kind,
        'reviewedCalibreSource': source,
        'splines': splines,
    }


def _dijkstra_dists(n_v: int, edges: np.ndarray, lens: np.ndarray, src: int) -> np.ndarray:
    adj: list[list[tuple[int, float]]] = [[] for _ in range(n_v)]
    for (u, v), w in zip(edges, lens):
        uu, vv, ww = int(u), int(v), float(w)
        adj[uu].append((vv, ww))
        adj[vv].append((uu, ww))
    dist = np.full(n_v, np.inf, dtype=np.float64)
    dist[src] = 0.0
    pq: list[tuple[float, int]] = [(0.0, src)]
    while pq:
        d, u = heapq.heappop(pq)
        if d > dist[u]:
            continue
        for v, w in adj[u]:
            nd = d + w
            if nd < dist[v]:
                dist[v] = nd
                heapq.heappush(pq, (nd, v))
    return dist


def _extract_centerline_from_mesh(
    V: np.ndarray,
    F: np.ndarray,
    n_pts: int = 28,
    smooth_sigma: float = 0.9,
) -> tuple[np.ndarray, np.ndarray]:
    """Extract ordered 3D centerline (metres) and median radius (mm) from a tubular mesh."""
    V = np.asarray(V, dtype=np.float64)
    F = np.asarray(F, dtype=np.int64)
    m = trimesh.Trimesh(V, F, process=False, validate=False)
    e = m.edges_unique
    lens = np.linalg.norm(V[e[:, 0]] - V[e[:, 1]], axis=1)

    c0 = V.mean(axis=0)
    seed = int(np.argmax(np.linalg.norm(V - c0, axis=1)))
    d1 = _dijkstra_dists(len(V), e, lens, seed)
    fin1 = np.isfinite(d1)
    if int(fin1.sum()) < max(12, len(V) // 2):
        # Fallback to PCA projection
        rel = V - c0
        _, vecs = np.linalg.eigh(np.cov(rel.T))
        s = rel @ vecs[:, -1]
    else:
        end_a = int(np.argmax(np.where(fin1, d1, -1.0)))
        d2 = _dijkstra_dists(len(V), e, lens, end_a)
        fin2 = np.isfinite(d2)
        end_b = int(np.argmax(np.where(fin2, d2, -1.0)))
        d_b = _dijkstra_dists(len(V), e, lens, end_b)
        # Signed average geodesic coordinate yields super stable rings even on sharp curves
        s = np.where(fin2 & np.isfinite(d_b), d2 - d_b, 0.0)
        V_use = V[fin2 & np.isfinite(d_b)]
        s = s[fin2 & np.isfinite(d_b)]
        V = V_use

    qs = np.linspace(float(s.min()), float(s.max()), n_pts + 1)
    pts = []
    rads_mm = []
    for i in range(n_pts):
        lo, hi = qs[i], qs[i + 1]
        if i == n_pts - 1:
            mask = (s >= lo) & (s <= hi + 1e-12)
        else:
            mask = (s >= lo) & (s < hi)
        if int(mask.sum()) >= 1:
            sub = V[mask]
            ctr = sub.mean(axis=0)
            pts.append(ctr)
            rm = float(np.median(np.linalg.norm(sub - ctr, axis=1))) * 1000.0
            rads_mm.append(max(rm, 0.35))
    P = np.asarray(pts, dtype=np.float64)
    R = np.asarray(rads_mm, dtype=np.float64)
    if len(P) >= 5 and smooth_sigma > 0:
        for c in range(3):
            P[:, c] = gaussian_filter1d(P[:, c], sigma=smooth_sigma, mode='nearest')
        R = gaussian_filter1d(R, sigma=smooth_sigma, mode='nearest')
    # Re-ensure endpoints reach full original extent slightly
    return P, R


def _resample_polyline_with_radii(
    P: np.ndarray,
    rm: np.ndarray,
    rn: np.ndarray,
    n_out: int,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    seg = np.linalg.norm(np.diff(P, axis=0), axis=1)
    keep = np.concatenate([[True], seg > 1e-8])
    P = P[keep]
    rm = rm[keep]
    rn = rn[keep]
    arc = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
    if len(P) < 2 or arc[-1] < 1e-8:
        return P, rm, rn
    s = np.linspace(0.0, float(arc[-1]), n_out)
    if len(P) >= 3:
        P_new = np.column_stack([PchipInterpolator(arc, P[:, c])(s) for c in range(3)])
    else:
        P_new = np.column_stack([np.interp(s, arc, P[:, c]) for c in range(3)])
    return P_new, np.interp(s, arc, rm), np.interp(s, arc, rn)


def _set_entry_geom(
    entry: dict[str, Any],
    V: np.ndarray,
    F: np.ndarray,
    attrs: dict[str, np.ndarray] | None = None,
    extras_update: dict[str, Any] | None = None,
) -> None:
    entry['V'] = np.asarray(V, dtype=np.float64)
    entry['F'] = np.asarray(F, dtype=np.int64)
    if attrs is not None:
        entry['attrs'] = dict(attrs)
        for ak in ('NORMAL', 'TEXCOORD_0', 'TEXCOORD_1', 'COLOR_0'):
            if ak in attrs:
                entry[ak] = attrs[ak]
            else:
                entry[ak] = None
    else:
        # Clear stale vertex attributes so save_and_pack_pod rebakes cleanly
        entry['attrs'] = {}
        for ak in ('NORMAL', 'TEXCOORD_0', 'TEXCOORD_1', 'COLOR_0'):
            entry[ak] = None
    if extras_update:
        for k, v in extras_update.items():
            entry[k] = v
            entry['extras'][k] = v


def _make_new_entry(
    sid: str,
    name: str,
    cat: str,
    prim_type: str,
    vessel_kind: str,
    V: np.ndarray,
    F: np.ndarray,
    attrs: dict[str, np.ndarray],
    note: str = '',
    sheet_extras: dict[str, Any] | None = None,
) -> dict[str, Any]:
    ex: dict[str, Any] = {
        'id': sid,
        'masterId': sid,
        'name': name,
        'category': cat,
        'primitiveType': prim_type,
        'vesselKind': vessel_kind,
        'note': note,
    }
    if sheet_extras:
        ex.update(sheet_extras)
    entry: dict[str, Any] = {
        'id': sid,
        'masterId': sid,
        'name': name,
        'category': cat,
        'primitiveType': prim_type,
        'vesselKind': vessel_kind,
        'V': np.asarray(V, dtype=np.float64),
        'F': np.asarray(F, dtype=np.int64),
        'NORMAL': attrs.get('NORMAL'),
        'TEXCOORD_0': attrs.get('TEXCOORD_0'),
        'TEXCOORD_1': attrs.get('TEXCOORD_1'),
        'COLOR_0': attrs.get('COLOR_0'),
        'attrs': dict(attrs),
        'extras': ex,
        'manifest': {'note': note},
    }
    if sheet_extras:
        for k, v in sheet_extras.items():
            entry[k] = v
    return entry


def _preset_frame(pod: str, pid: str, side: str, skin_mesh: trimesh.Trimesh) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    presets = json.loads(PRESETS_MANIFEST_PATH.read_text())['presets']
    p = next(x for x in presets if x['region'] == pod and x['id'] == pid)
    pose = p['rightLocalPose']
    sx = -1.0 if side == 'left' else 1.0
    anchor = np.asarray([pose['anchor'][0] * sx, pose['anchor'][1], pose['anchor'][2]], dtype=np.float64)
    lat = np.asarray([pose['lat'][0] * sx, pose['lat'][1], pose['lat'][2]], dtype=np.float64)
    beam = np.asarray([pose['beam'][0] * sx, pose['beam'][1], pose['beam'][2]], dtype=np.float64)
    orig = _runtime_probe_origin(skin_mesh, anchor, beam, float(p.get('pressMm', 0.0)))
    l, b, elev = _probe_basis(lat, beam)
    return orig, l, b, elev


# ---------------------------------------------------------------------------
# Exact OBB/convex-sector ROI adaptive subdivision (saves massive GLB size)
# ---------------------------------------------------------------------------
def _roi_subdivide_exact(
    V: np.ndarray,
    F: np.ndarray,
    roi_filter: Callable[[np.ndarray], np.ndarray],
    target_p95_mm: float,
    max_edge_mm: float | None,
    max_verts: int,
    is_sheet: bool,
    crease_deg: float = 42.0,
) -> tuple[np.ndarray, np.ndarray]:
    """Conforming red-green PN-Hermite subdivision matching verify_anatomical_precision.py OBB filter verbatim."""
    V_cur = np.asarray(V, dtype=np.float64).copy()
    F_cur = np.asarray(F, dtype=np.int64).copy()
    if len(V_cur) == 0 or len(F_cur) == 0:
        return V_cur, F_cur
    hard_cap = min(int(max_verts), 64999)
    cum_drift = np.zeros(len(V_cur), dtype=np.float64)
    p95_thresh = float(target_p95_mm) * 0.94

    for _ in range(16):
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

        max_cands = np.where(in_e & (lens_mm > float(max_edge_mm) * 0.94))[0] if need_max else np.empty(0, dtype=np.int64)
        if need_max and 0 < len(max_cands) <= 24:
            e01, e12, e20 = inv[:len(F_cur)], inv[len(F_cur):2 * len(F_cur)], inv[2 * len(F_cur):]
            mc_flag = np.zeros(len(edges_u), dtype=bool)
            mc_flag[max_cands] = True
            f_adj = mc_flag[e01] | mc_flag[e12] | mc_flag[e20]
            if np.any(f_adj):
                adj_e = np.unique(np.concatenate([e01[f_adj], e12[f_adj], e20[f_adj]]))
                extra_mc = adj_e[lens_mm[adj_e] > float(max_edge_mm) * 0.94]
                if len(extra_mc) > 0:
                    max_cands = np.unique(np.concatenate([max_cands, extra_mc]))
        p95_cands = np.where(in_e & (lens_mm > p95_thresh))[0] if need_p95 else np.empty(0, dtype=np.int64)
        if len(max_cands) == 0 and len(p95_cands) == 0:
            break

        room = hard_cap - n_v
        max_mark = max(1, int(room * 0.78)) if room < (len(max_cands) + len(p95_cands)) * 2 else room
        split_mask = np.zeros(len(edges_u), dtype=bool)
        if len(max_cands) > 0:
            pick_max = max_cands[np.argsort(-lens_mm[max_cands])[:max_mark]]
            split_mask[pick_max] = True
            rem = max_mark - len(pick_max)
        else:
            rem = max_mark
        if rem > 0 and len(p95_cands) > 0:
            extra = p95_cands[~split_mask[p95_cands]]
            if len(extra) > 0:
                pick_p95 = extra[np.argsort(-lens_mm[extra])[:rem]]
                split_mask[pick_p95] = True
        if not np.any(split_mask):
            break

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
            promote_two_to_three=(need_max and len(max_cands) <= 24 and len(p95_cands) == 0),
        )
        if len(F_cur) == prev_nf:
            break
    return V_cur, F_cur


# ---------------------------------------------------------------------------
# HIP fixes
# ---------------------------------------------------------------------------
def _apply_hip_fixes(
    manifest: dict[str, Any],
    entries: dict[str, dict[str, Any]],
    cv5_hip: dict[str, dict[str, Any]],
) -> tuple[dict[str, Any], dict[str, Any]]:
    added: list[dict[str, Any]] = []
    removed: list[str] = []
    modified: list[str] = []
    ell_curves: dict[str, Any] = {}

    skin_mesh = trimesh.Trimesh(entries['skin']['V'], entries['skin']['F'], process=False, validate=False)

    # 1. Remove pediatric triradiate cartilage
    for rem in ('triradiate', 'triradiate_l'):
        if rem in entries:
            del entries[rem]
            removed.append(rem)

    # 2. Re-route spermatic cord / gonadal structures superiorly & medially strictly out of PENG
    for side in ('right', 'left'):
        r_sfx = '_r' if side == 'right' else '_l'
        med_sign = 1.0 if side == 'right' else -1.0
        o_pg, l_pg, b_pg, e_pg = _preset_frame('hip', 'peng', side, skin_mesh)
        for base, z_target_mm in (('testicular_a', 55.0), ('testicular_v', 56.5), ('ductus_deferens', 57.0)):
            sid = f'{base}{r_sfx}'
            if sid not in entries:
                continue
            V = entries[sid]['V'].copy()
            # Smoothly route inguinal segment (y in [-25, +72] mm) medially to |x|<=26 mm and anteriorly to z>=55 mm
            y_mm = V[:, 1] * 1000.0
            w = _smooth_cosine_window(y_mm, -28.0, 76.0)
            if np.any(w > 0):
                # Shift toward superficial inguinal ring course: |x| ~ 24 mm (med_sign*x >= -24 mm)
                cur_abs_x = np.abs(V[:, 0]) * 1000.0
                dx_mm = np.maximum(0.0, cur_abs_x - 24.0) * med_sign
                # Ensure anterior (superficial) position in inguinal canal
                dz_mm = np.maximum(0.0, z_target_mm - V[:, 2] * 1000.0)
                V[:, 0] += (w * dx_mm) * 0.001
                V[:, 2] += (w * dz_mm) * 0.001
                # Extra push for any vertex still near PENG plane inside convex FOV
                rp = V - o_pg[None, :]
                e_mm = rp @ e_pg * 1000.0
                d_mm = rp @ b_pg * 1000.0
                u_mm = rp @ l_pg * 1000.0
                near = (np.abs(e_mm) < 6.0) & (np.abs(u_mm) < 55.0) & (d_mm > -5.0) & (d_mm < 72.0)
                if np.any(near):
                    # Push medially & anteriorly strictly outside convex sector
                    V[near, 0] += med_sign * 0.022
                    V[near, 2] = np.maximum(V[near, 2], z_target_mm * 0.001)
            # Clear vertex normals/attrs so rebuilt smoothly
            _set_entry_geom(entries[sid], V, entries[sid]['F'], attrs=None)
            modified.append(sid)

    # 3. Rebuild key neurovascular structures as true-calibre elliptical ANALYTIC_TUBE_FIELD
    # Track exact fn, fa, fv main trunks in Three.js metres for draping fascia_iliaca & iliopect_arch!
    trunk_pts: dict[str, np.ndarray] = {}
    trunk_rm: dict[str, np.ndarray] = {}
    trunk_rn: dict[str, np.ndarray] = {}

    for side in ('right', 'left'):
        sfx = '' if side == 'right' else '_l'
        slbl = '' if side == 'right' else ' (L)'
        lat_sign = -1.0 if side == 'right' else 1.0
        med_sign = -lat_sign

        # 3a. fn (flat-oval ~9.6 x 3.0 mm in ificb/fem/peng, seamless to ll:femoral_n at z=660..840)
        fn_sid = f'fn{sfx}'
        fn_src = cv5_hip[fn_sid]
        fn_splines_out = []
        fn_tubes = []
        for sp_i, sp in enumerate(fn_src['splines']):
            P_mm = np.asarray(sp['pointsMasterMm'], dtype=np.float64).copy()
            R_src = np.asarray(sp['radiiMm'], dtype=np.float64)
            if sp_i == 0:
                # Apply shared femoral triangle lateral shift
                P_mm[:, 0] += _shared_femoral_shift_mm(P_mm[:, 2], 'fn', side)
                # Ensure densely sampled across z=820..920 for smooth flat-oval transition
                P_t = _master_to_three(P_mm, 'hip')
                P_t, r0, _ = _resample_polyline_with_radii(P_t, R_src, R_src, 96)
                zm = _three_to_master(P_t, 'hip')[:, 2]
                # Smooth bump to clinical flat-oval 9.6 x 3.0 mm (rMaj=4.8, rMin=1.5) over z=825..905
                w_oval = _smooth_cosine_window(zm, 780.0, 945.0)
                # Slightly wider flat platform across [835..900]
                w_plat = np.clip(w_oval * 1.45, 0.0, 1.0)
                rm = r0 * (1.0 - w_plat) + 4.8 * w_plat
                rn = r0 * (1.0 - w_plat) + 1.5 * w_plat
                # Keep anterior-posterior flat axis aligned with X (mediolateral)
                maj_dir = np.array([1.0, 0.0, 0.0])
                V_t, F_t, A_t, sroll = _build_aligned_elliptical_tube(P_t, rm, rn, maj_dir, n_ring=18, min_tris=1200)
                fn_tubes.append((V_t, F_t, A_t))
                fn_splines_out.append((P_t, rm, rn, sroll))
                trunk_pts[fn_sid] = P_t
                trunk_rm[fn_sid] = rm
                trunk_rn[fn_sid] = rn
            else:
                P_t = _master_to_three(P_mm, 'hip')
                rm = np.maximum(R_src, 0.48)
                rn = np.maximum(R_src * 0.85, 0.42)
                V_t, F_t, A_t, sroll = _build_aligned_elliptical_tube(P_t, rm, rn, (1.0, 0.0, 0.0), n_ring=10, min_tris=240)
                fn_tubes.append((V_t, F_t, A_t))
                fn_splines_out.append((P_t, rm, rn, sroll))
        Vc, Fc, Ac = _concat_closed_tubes(fn_tubes)
        _set_entry_geom(entries[fn_sid], Vc, Fc, Ac, {'primitiveType': 'analytic_tube', 'vesselKind': 'none'})
        ell_curves[fn_sid] = _make_curve_record(fn_sid, 'nerve', 'none', 'hip', fn_splines_out, 'arch3d_step13_flat_oval')
        modified.append(fn_sid)

        # 3b. fa (pulsatile femoral artery, shared shift + oval cross-section)
        fa_sid = f'fa{sfx}'
        fa_src = cv5_hip[fa_sid]
        P_mm = np.asarray(fa_src['splines'][0]['pointsMasterMm'], dtype=np.float64).copy()
        R_src = np.asarray(fa_src['splines'][0]['radiiMm'], dtype=np.float64)
        P_mm[:, 0] += _shared_femoral_shift_mm(P_mm[:, 2], 'fa', side)
        P_t = _master_to_three(P_mm, 'hip')
        P_t, r0, _ = _resample_polyline_with_radii(P_t, R_src, R_src, 56)
        # Keep eq_r == r0 so hip<->lower_limb calibreStepMm == 0.000!
        # Subtle oval (aspect 1.07:1) keeping sqrt(rm*rn) == r0
        rm = r0 * 1.035
        rn = r0 / 1.035
        # Slight compaction inside ificb/fem/peng for crisp separation
        zm_fa = _three_to_master(P_t, 'hip')[:, 2]
        w_fa = _smooth_cosine_window(zm_fa, 842.0, 905.0)
        scale_fa = 1.0 - 0.08 * w_fa
        rm *= scale_fa
        rn *= scale_fa
        V_t, F_t, A_t, sroll = _build_aligned_elliptical_tube(P_t, rm, rn, (1.0, 0.0, 0.0), n_ring=18, min_tris=1200)
        _set_entry_geom(entries[fa_sid], V_t, F_t, A_t, {'primitiveType': 'analytic_tube', 'vesselKind': 'artery'})
        ell_curves[fa_sid] = _make_curve_record(fa_sid, 'artery', 'artery', 'hip', [(P_t, rm, rn, sroll)], 'arch3d_step13_elliptical')
        trunk_pts[fa_sid] = P_t
        trunk_rm[fa_sid] = rm
        trunk_rn[fa_sid] = rn
        modified.append(fa_sid)

        # 3c. fv (compressible oval femoral vein, rMaj/rMin ~1.22 keeping eq_r == r0 at seams!)
        fv_sid = f'fv{sfx}'
        fv_src = cv5_hip[fv_sid]
        P_mm = np.asarray(fv_src['splines'][0]['pointsMasterMm'], dtype=np.float64).copy()
        R_src = np.asarray(fv_src['splines'][0]['radiiMm'], dtype=np.float64)
        P_mm[:, 0] += _shared_femoral_shift_mm(P_mm[:, 2], 'fv', side)
        P_t = _master_to_three(P_mm, 'hip')
        P_t, r0, _ = _resample_polyline_with_radii(P_t, R_src, R_src, 56)
        rm = r0 * 1.12
        rn = r0 / 1.12
        V_t, F_t, A_t, sroll = _build_aligned_elliptical_tube(P_t, rm, rn, (1.0, 0.0, 0.0), n_ring=18, min_tris=1200)
        _set_entry_geom(entries[fv_sid], V_t, F_t, A_t, {'primitiveType': 'analytic_tube', 'vesselKind': 'vein'})
        ell_curves[fv_sid] = _make_curve_record(fv_sid, 'vein', 'vein', 'hip', [(P_t, rm, rn, sroll)], 'arch3d_step13_elliptical')
        trunk_pts[fv_sid] = P_t
        trunk_rm[fv_sid] = rm
        trunk_rn[fv_sid] = rn
        modified.append(fv_sid)

        # 3d. saphenous (match seam at z=660..840 with lower_limb:saphenous_n)
        sap_sid = f'saphenous{sfx}'
        sap_src = cv5_hip[sap_sid]
        P_mm = np.asarray(sap_src['splines'][0]['pointsMasterMm'], dtype=np.float64).copy()
        R_src = np.asarray(sap_src['splines'][0]['radiiMm'], dtype=np.float64)
        P_t = _master_to_three(P_mm, 'hip')
        P_t, r0, _ = _resample_polyline_with_radii(P_t, R_src, R_src, 42)
        rm = r0 * 1.08
        rn = r0 / 1.08
        V_t, F_t, A_t, sroll = _build_aligned_elliptical_tube(P_t, rm, rn, (1.0, 0.0, 0.0), n_ring=12, min_tris=720)
        _set_entry_geom(entries[sap_sid], V_t, F_t, A_t, {'primitiveType': 'analytic_tube', 'vesselKind': 'none'})
        ell_curves[sap_sid] = _make_curve_record(sap_sid, 'nerve', 'none', 'hip', [(P_t, rm, rn, sroll)], 'arch3d_step13_elliptical')
        modified.append(sap_sid)

        # 3e. lfcn (localized Gaussian nudge at y=58mm so it passes cleanly inside SFICB 48mm FOV!)
        lf_sid = f'lfcn{sfx}'
        lf_src = cv5_hip[lf_sid]
        o_sf, l_sf, b_sf, e_sf = _preset_frame('hip', 'sficb', side, skin_mesh)
        lf_splines_out = []
        lf_tubes = []
        for sp_i, sp in enumerate(lf_src['splines']):
            P_mm = np.asarray(sp['pointsMasterMm'], dtype=np.float64).copy()
            R_src = np.asarray(sp['radiiMm'], dtype=np.float64)
            P_t = _master_to_three(P_mm, 'hip')
            if sp_i == 0:
                # Resample densely so the SFICB crossing is silky smooth
                P_t, r0, _ = _resample_polyline_with_radii(P_t, R_src, R_src, 96)
                # Compute exact elevation offset to sficb plane at each point
                rp = P_t - o_sf[None, :]
                e_mm = rp @ e_sf * 1000.0
                # Localized purely within z_master in [898, 948] (hip y in [33, 83]): 0.0 at spine_pain & ll seams!
                zm_lf = _three_to_master(P_t, 'hip')[:, 2]
                w_sf = _smooth_cosine_window(zm_lf, 902.0, 946.0)
                # Pull onto sficb plane (e=0) inside window, while tucking slightly deeper (toward fascia_iliaca, +6mm along beam)
                d_mm = rp @ b_sf * 1000.0
                pull_e = -e_mm * w_sf
                push_d = np.maximum(0.0, 20.5 - d_mm) * w_sf
                P_t = P_t + (pull_e[:, None] * e_sf[None, :] + push_d[:, None] * b_sf[None, :]) * 0.001
                # Maintain exact eq_r == r0 everywhere (preserves spine_pain & lower_limb seams to 0.000mm!)
                w_rad = _smooth_cosine_window(zm_lf, 902.0, 946.0)
                rm = np.maximum(r0 * 1.20, 0.90 * w_rad + r0 * (1.0 - w_rad))
                rn = np.where(w_rad > 0.01, (r0 * r0) / np.maximum(rm, 0.35), r0 / 1.20)
                # Preserve exact seam eq_r outside window
                rm = np.where(w_rad > 0.01, rm, r0 * 1.08)
                rn = np.where(w_rad > 0.01, rn, r0 / 1.08)
                V_t, F_t, A_t, sroll = _build_aligned_elliptical_tube(P_t, rm, rn, l_sf, n_ring=14, min_tris=1200)
                lf_tubes.append((V_t, F_t, A_t))
                lf_splines_out.append((P_t, rm, rn, sroll))
            else:
                rm = np.maximum(R_src * 1.06, 0.35)
                rn = np.maximum(R_src / 1.06, 0.32)
                V_t, F_t, A_t, sroll = _build_aligned_elliptical_tube(P_t, rm, rn, (1.0, 0.0, 0.0), n_ring=10, min_tris=240)
                lf_tubes.append((V_t, F_t, A_t))
                lf_splines_out.append((P_t, rm, rn, sroll))
        Vc, Fc, Ac = _concat_closed_tubes(lf_tubes)
        _set_entry_geom(entries[lf_sid], Vc, Fc, Ac, {'primitiveType': 'analytic_tube', 'vesselKind': 'none'})
        ell_curves[lf_sid] = _make_curve_record(lf_sid, 'nerve', 'none', 'hip', lf_splines_out, 'arch3d_step13_elliptical')
        modified.append(lf_sid)

        # 3f. lcfa (multi-spline in curves_v5)
        lcfa_sid = f'lcfa{sfx}'
        lcfa_src = cv5_hip[lcfa_sid]
        lc_tubes, lc_spl = [], []
        for sp_i, sp in enumerate(lcfa_src['splines']):
            P_t = _master_to_three(np.asarray(sp['pointsMasterMm'], dtype=np.float64), 'hip')
            R_src = np.asarray(sp['radiiMm'], dtype=np.float64)
            rm = np.maximum(R_src * 1.05, 0.45)
            rn = np.maximum(R_src / 1.05, 0.40)
            V_t, F_t, A_t, sroll = _build_aligned_elliptical_tube(P_t, rm, rn, (0.0, 1.0, 0.0), n_ring=12, min_tris=420)
            lc_tubes.append((V_t, F_t, A_t))
            lc_spl.append((P_t, rm, rn, sroll))
        Vc, Fc, Ac = _concat_closed_tubes(lc_tubes)
        _set_entry_geom(entries[lcfa_sid], Vc, Fc, Ac, {'primitiveType': 'analytic_tube', 'vesselKind': 'artery'})
        ell_curves[lcfa_sid] = _make_curve_record(lcfa_sid, 'artery', 'artery', 'hip', lc_spl, 'arch3d_step13_elliptical')
        modified.append(lcfa_sid)

        # 3g. dcia + ADD paired dciv!
        dcia_sid = f'dcia{sfx}'
        P_dc, R_dc = _extract_centerline_from_mesh(entries[dcia_sid]['V'], entries[dcia_sid]['F'], n_pts=28, smooth_sigma=0.9)
        P_dc, r_dc, _ = _resample_polyline_with_radii(P_dc, np.maximum(R_dc, 1.15), np.maximum(R_dc, 1.15), 32)
        rm_a = np.maximum(r_dc * 1.08, 1.25)
        rn_a = np.maximum(r_dc / 1.08, 1.05)
        V_t, F_t, A_t, sroll_a = _build_aligned_elliptical_tube(P_dc, rm_a, rn_a, (0.0, 0.0, 1.0), n_ring=14, min_tris=720)
        _set_entry_geom(entries[dcia_sid], V_t, F_t, A_t, {'primitiveType': 'analytic_tube', 'vesselKind': 'artery'})
        ell_curves[dcia_sid] = _make_curve_record(dcia_sid, 'artery', 'artery', 'hip', [(P_dc, rm_a, rn_a, sroll_a)], 'arch3d_step13_elliptical')
        modified.append(dcia_sid)

        # Paired dciv immediately superior/posterior alongside dcia (hits SFICB!)
        dciv_sid = f'dciv{sfx}'
        T_dc = _tangents(P_dc)
        # Offset parallel to dcia along +Y (superior) & slightly -Z (deep), ensuring clear separation
        off_dir = np.cross(T_dc, np.array([lat_sign, 0.0, 0.0]))
        off_n = np.maximum(np.linalg.norm(off_dir, axis=1, keepdims=True), 1e-8)
        off_u = off_dir / off_n
        # Bias toward +Y (superior) so it runs right beside dcia in SFICB sagittal-oblique plane
        flip_m = off_u[:, 1] < 0.0
        off_u[flip_m] = -off_u[flip_m]
        P_dv = P_dc + off_u * 0.0029
        rm_v = np.maximum(r_dc * 1.32, 1.55)
        rn_v = np.maximum(r_dc * 0.98, 1.15)
        V_dv, F_dv, A_dv, sroll_v = _build_aligned_elliptical_tube(P_dv, rm_v, rn_v, (0.0, 0.0, 1.0), n_ring=14, min_tris=720)
        entries[dciv_sid] = _make_new_entry(
            dciv_sid,
            f'Deep circumflex iliac vein{slbl}',
            'vein',
            'analytic_tube',
            'vein',
            V_dv, F_dv, A_dv,
            note='Paired deep circumflex iliac vein running immediately adjacent to DCIA (S-FICB landmark).',
        )
        ell_curves[dciv_sid] = _make_curve_record(dciv_sid, 'vein', 'vein', 'hip', [(P_dv, rm_v, rn_v, sroll_v)], 'original_authored_elliptical')
        added.append({
            'id': dciv_sid, 'category': 'vein', 'primitiveType': 'analytic_tube', 'vesselKind': 'vein',
            'provenanceClass': 'original_authored', 'license': 'original_authored',
            'note': 'Paired deep circumflex iliac vein adjacent to dcia for S-FICB vascular landmark parity.',
        })

        # 3h. fn_art_1, fn_art_2, aon, obn_art (extract centerline + rebuild elliptical; extend obn_art onto PENG plane)
        o_pg, l_pg, b_pg, e_pg = _preset_frame('hip', 'peng', side, skin_mesh)
        for art_base, rm_val, rn_val in (
            ('fn_art_1', 0.95, 0.72),
            ('fn_art_2', 0.95, 0.72),
            ('aon', 1.02, 0.76),
            ('obn_art', 0.92, 0.70),
        ):
            asid = f'{art_base}{sfx}'
            P_a, _ = _extract_centerline_from_mesh(entries[asid]['V'], entries[asid]['F'], n_pts=24, smooth_sigma=0.8)
            if art_base == 'obn_art':
                # Extend superior pubic ramus articular branch ~10 mm up through PENG plane (inside convex FOV medial side)
                top_i = int(np.argmax(P_a[:, 1]))
                if top_i == 0:
                    P_a = P_a[::-1].copy()
                p_top = P_a[-1]
                # Project target point onto PENG plane right near p_top (u~43mm, d~43mm, e=0)
                rp_t = p_top - o_pg
                u_t = min(max(float(rp_t @ l_pg), 0.036), 0.044)
                d_t = min(max(float(rp_t @ b_pg), 0.038), 0.046)
                p_ext1 = o_pg + u_t * l_pg + d_t * b_pg + 0.002 * e_pg
                p_ext2 = o_pg + (u_t - 0.004) * l_pg + (d_t - 0.002) * b_pg + 0.006 * e_pg
                P_a = np.vstack([P_a, p_ext1[None, :], p_ext2[None, :]])
            P_a, rm_arr, rn_arr = _resample_polyline_with_radii(
                P_a, np.full(len(P_a), rm_val), np.full(len(P_a), rn_val), 28,
            )
            V_t, F_t, A_t, sroll = _build_aligned_elliptical_tube(P_a, rm_arr, rn_arr, (1.0, 0.0, 0.0), n_ring=14, min_tris=720)
            _set_entry_geom(entries[asid], V_t, F_t, A_t, {'primitiveType': 'analytic_tube', 'vesselKind': 'none'})
            ell_curves[asid] = _make_curve_record(asid, 'nerve', 'none', 'hip', [(P_a, rm_arr, rn_arr, sroll)], 'arch3d_step13_elliptical')
            modified.append(asid)

    # 4. Shape psoas_tendon (+ _l) to prominent clinical oval ~12 x 6 mm seated in AIIS-IPE notch
    for side in ('right', 'left'):
        sfx = '' if side == 'right' else '_l'
        pt_sid = f'psoas_tendon{sfx}'
        o_pg, l_pg, b_pg, e_pg = _preset_frame('hip', 'peng', side, skin_mesh)
        hb_mesh = trimesh.Trimesh(entries[f'hip_bone{sfx}']['V'], entries[f'hip_bone{sfx}']['F'], process=False, validate=False)
        P_pt, R_pt = _extract_centerline_from_mesh(entries[pt_sid]['V'], entries[pt_sid]['F'], n_pts=28, smooth_sigma=0.9)
        P_pt, r0, _ = _resample_polyline_with_radii(P_pt, R_pt, R_pt, 36)
        rp = P_pt - o_pg[None, :]
        e_mm = rp @ e_pg * 1000.0
        w_pg = _smooth_cosine_window(e_mm, -28.0, 28.0)
        # Seat psoas_tendon tightly (~1.0 mm anterior clearance) over the AIIS-IPE notch of hip_bone
        cpts, _, _ = trimesh.proximity.closest_point(hb_mesh, P_pt)
        for i in range(len(P_pt)):
            if w_pg[i] > 0.25:
                # Target center 3.6 mm superficial to bone along -b_pg (since rMin=3.0 mm -> ~0.6 mm bone gap)
                bone_p = cpts[i]
                want_d = float((bone_p - o_pg) @ b_pg) - 0.0036
                cur_d = float((P_pt[i] - o_pg) @ b_pg)
                P_pt[i] = P_pt[i] + b_pg * ((want_d - cur_d) * w_pg[i])
        rm_pt = r0 * (1.0 - w_pg) + 6.0 * w_pg  # 12 mm width!
        rn_pt = r0 * (1.0 - w_pg) + 3.0 * w_pg  # 6 mm thickness!
        V_pt, F_pt, A_pt, _ = _build_aligned_elliptical_tube(P_pt, rm_pt, rn_pt, l_pg, n_ring=18, min_tris=1200)
        _set_entry_geom(entries[pt_sid], V_pt, F_pt, A_pt)
        modified.append(pt_sid)

    # 5. Extend pectineus (+ _l) proximal rim ~16 mm superiorly onto pecten pubis (hits PENG!)
    #    and iflig_t (+ _l) superiorly ~11 mm onto AIIS (hits PENG capsule|iflig_t|iflig_d!)
    for side in ('right', 'left'):
        sfx = '' if side == 'right' else '_l'
        # pectineus: lift only y > -28 mm so inferior femur insertion & hip<->ll seam are untouched
        pec_sid = f'pectineus{sfx}'
        Vp = entries[pec_sid]['V'].copy()
        y_mm = Vp[:, 1] * 1000.0
        w_top = np.clip((y_mm + 28.0) / 27.5, 0.0, 1.0)
        w_top = w_top * w_top * (3.0 - 2.0 * w_top)
        Vp[:, 1] += 0.016 * w_top
        # Slight posterior tuck onto superior pubic ramus
        Vp[:, 2] -= 0.004 * w_top
        _set_entry_geom(entries[pec_sid], Vp, entries[pec_sid]['F'], attrs=None)
        modified.append(pec_sid)

        # iflig_t: extend superior AIIS attachment band up into PENG plane (y ~ +32 mm)
        if_sid = f'iflig_t{sfx}'
        Vi = entries[if_sid]['V'].copy()
        yi_mm = Vi[:, 1] * 1000.0
        wi = np.clip((yi_mm - 2.0) / 20.0, 0.0, 1.0)
        wi = wi * wi * (3.0 - 2.0 * wi)
        Vi[:, 1] += 0.012 * wi
        Vi[:, 2] += 0.006 * wi
        _set_entry_geom(entries[if_sid], Vi, entries[if_sid]['F'], attrs=None)
        modified.append(if_sid)

    # 6. Re-drape fascia_iliaca (+ _l) strictly SUPERFICIAL (+1.8..2.2 mm) to fn (+ _l),
    #    deep to sartorius/int_oblique bowtie in sficb, covering iliacus/psoas smoothly!
    for side in ('right', 'left'):
        sfx = '' if side == 'right' else '_l'
        lat_sign = -1.0 if side == 'right' else 1.0
        med_sign = -lat_sign
        fi_sid = f'fascia_iliaca{sfx}'
        fn_p = trunk_pts[f'fn{sfx}']
        # Sort fn trunk by Y (superior-inferior)
        ord_fn = np.argsort(fn_p[:, 1])
        fn_y = fn_p[ord_fn, 1]
        fn_x = fn_p[ord_fn, 0]
        fn_z = fn_p[ord_fn, 2]
        fn_rn = trunk_rn[f'fn{sfx}'][ord_fn] * 0.001

        il_mesh = trimesh.Trimesh(entries[f'iliacus{sfx}']['V'], entries[f'iliacus{sfx}']['F'], process=False, validate=False)
        ps_mesh = trimesh.Trimesh(entries[f'psoas{sfx}']['V'], entries[f'psoas{sfx}']['F'], process=False, validate=False)
        sart_mesh = trimesh.Trimesh(entries[f'sartorius{sfx}']['V'], entries[f'sartorius{sfx}']['F'], process=False, validate=False)
        # Build anterior surface KD-query over iliacus + psoas
        comb_V = np.vstack([il_mesh.vertices, ps_mesh.vertices])
        # Build clean open grid from y = -0.065 to +0.200 (covering fem, ificb, peng, sficb, iliac fossa)
        nu, nv = 46, 30
        ys = np.linspace(-0.065, 0.200, nu)
        grid = np.zeros((nu, nv, 3), dtype=np.float64)
        for i, yv in enumerate(ys):
            band = comb_V[np.abs(comb_V[:, 1] - yv) < 0.012]
            if len(band) < 8:
                band = comb_V[np.abs(comb_V[:, 1] - yv) < 0.025]
            fx_y = float(np.interp(yv, fn_y, fn_x))
            fz_y = float(np.interp(yv, fn_y, fn_z))
            frn_y = float(np.interp(yv, fn_y, fn_rn))
            # Mediolateral span: from lateral iliacus/ASIS border to medial edge just past fn
            x_lat = float(np.min(band[:, 0])) if side == 'right' else float(np.max(band[:, 0]))
            # Stop right near medial edge of muscular lacuna (between fn and fa) for y <= +0.04
            x_med_lim = fx_y + med_sign * 0.0058 if yv <= 0.045 else (
                float(np.max(band[:, 0])) if side == 'right' else float(np.min(band[:, 0]))
            )
            # Smoothly ensure fascia_iliaca reaches u=-10..+25 in sficb (y in [0.03, 0.095])
            if 0.025 <= yv <= 0.115:
                x_med_sf = lat_sign * 0.088
                if (side == 'right' and x_med_sf > x_med_lim) or (side == 'left' and x_med_sf < x_med_lim):
                    x_med_lim = x_med_sf
            # Blend medial limit near y=0.045
            if 0.030 <= yv <= 0.055:
                t_m = (yv - 0.030) / 0.025
                bm = float(np.max(band[:, 0])) if side == 'right' else float(np.min(band[:, 0]))
                x_med_lim = (1.0 - t_m) * (fx_y + med_sign * 0.0058) + t_m * bm

            xs = np.linspace(x_lat, x_med_lim, nv)
            for j, xv in enumerate(xs):
                sub = band[np.abs(band[:, 0] - xv) < 0.009]
                if len(sub) >= 3:
                    z_surf = float(np.quantile(sub[:, 2], 0.94)) + 0.0012
                else:
                    # Interpolate smoothly from nearby iliacus front
                    near = band[np.argsort(np.abs(band[:, 0] - xv))[:12]]
                    z_surf = float(np.quantile(near[:, 2], 0.90)) + 0.0012
                # Tent strictly SUPERFICIAL (+1.95 mm clearance!) over flattened fn!
                dist_fn_x = abs(xv - fx_y)
                if yv <= 0.095:
                    g_fn = math.exp(-((dist_fn_x / 0.0095) ** 2))
                    z_fn_roof = fz_y + frn_y + 0.00195
                    if dist_fn_x <= 0.0075:
                        z_surf = z_fn_roof
                    else:
                        z_surf = max(z_surf, z_surf * (1.0 - g_fn) + z_fn_roof * g_fn)
                grid[i, j] = [xv, yv, z_surf]

        # Enforce deep-to-bowtie constraint inside SFICB (sartorius / int_oblique)
        o_sf, l_sf, b_sf, e_sf = _preset_frame('hip', 'sficb', side, skin_mesh)
        io_V = entries[f'int_oblique{sfx}']['V']
        for i in range(nu):
            for j in range(nv):
                p = grid[i, j]
                rp = p - o_sf
                if abs(float(rp @ e_sf)) < 0.015 and abs(float(rp @ l_sf)) < 0.032:
                    # Check local sartorius/io back z
                    sb = sart_mesh.vertices[np.hypot(sart_mesh.vertices[:, 0] - p[0], sart_mesh.vertices[:, 1] - p[1]) < 0.012]
                    ib = io_V[np.hypot(io_V[:, 0] - p[0], io_V[:, 1] - p[1]) < 0.012]
                    d_bow = []
                    if len(sb):
                        d_bow.append(float(np.median((sb - o_sf) @ b_sf)))
                    if len(ib):
                        d_bow.append(float(np.median((ib - o_sf) @ b_sf)))
                    if d_bow:
                        min_d = min(d_bow) + 0.004
                        cur_d = float(rp @ b_sf)
                        if cur_d < min_d:
                            grid[i, j] = p + b_sf * (min_d - cur_d)

        Vg, Fg = build_open_grid_sheet(grid, smooth_iters=2)
        # Re-enforce strict +1.9 mm clearance right over fn after Gaussian smoothing!
        for k in range(len(Vg)):
            yv = Vg[k, 1]
            if -0.065 <= yv <= 0.080:
                fx_y = float(np.interp(yv, fn_y, fn_x))
                fz_y = float(np.interp(yv, fn_y, fn_z))
                frn_y = float(np.interp(yv, fn_y, fn_rn))
                dx = abs(Vg[k, 0] - fx_y)
                if dx <= 0.0075:
                    Vg[k, 2] = max(Vg[k, 2], fz_y + frn_y + 0.0019)
        Vs, Fs, As, ex_s = make_draped_sheet_mesh(Vg, Fg, thickness_mm=0.44, anisotropy=0.88)
        _set_entry_geom(entries[fi_sid], Vs, Fs, As, ex_s)
        modified.append(fi_sid)

    # 7. Rebuild iliopect_arch (+ _l) as clean open 2-manifold ACOUSTIC_SHEET separating
    #    muscular lacuna (fn/iliopsoas) from vascular lacuna (fa/fv) across PENG, IFICB & FEM!
    for side in ('right', 'left'):
        sfx = '' if side == 'right' else '_l'
        ip_sid = f'iliopect_arch{sfx}'
        fn_p = trunk_pts[f'fn{sfx}']
        fa_p = trunk_pts[f'fa{sfx}']
        fn_rm_arr = trunk_rm[f'fn{sfx}'] * 0.001
        fa_rm_arr = trunk_rm[f'fa{sfx}'] * 0.001
        ofn = np.argsort(fn_p[:, 1])
        ofa = np.argsort(fa_p[:, 1])
        hb_mesh = trimesh.Trimesh(entries[f'hip_bone{sfx}']['V'], entries[f'hip_bone{sfx}']['F'], process=False, validate=False)

        ys = np.linspace(-0.036, 0.042, 26)
        nz_d = 12
        grid = np.zeros((len(ys), nz_d, 3), dtype=np.float64)
        for i, yv in enumerate(ys):
            fx = float(np.interp(yv, fn_p[ofn, 1], fn_p[ofn, 0]))
            fz = float(np.interp(yv, fn_p[ofn, 1], fn_p[ofn, 2]))
            frm = float(np.interp(yv, fn_p[ofn, 1], fn_rm_arr))
            ax = float(np.interp(yv, fa_p[ofa, 1], fa_p[ofa, 0]))
            az = float(np.interp(yv, fa_p[ofa, 1], fa_p[ofa, 2]))
            arm = float(np.interp(yv, fa_p[ofa, 1], fa_rm_arr))
            # Exact separator strictly between fn medial wall & fa lateral wall
            med_edge_fn = fx + (frm if side == 'right' else -frm)
            lat_edge_fa = ax + (-arm if side == 'right' else arm)
            x_sep = 0.5 * (med_edge_fn + lat_edge_fa)
            z_ant = max(fz, az) + 0.0055
            # Anchor posteriorly onto hip_bone iliopectineal eminence
            p_probe = np.array([x_sep, yv, 0.020])
            cp, _, _ = trimesh.proximity.closest_point(hb_mesh, p_probe[None, :])
            z_post = min(float(cp[0, 2]) + 0.001, z_ant - 0.016)
            zs = np.linspace(z_ant, z_post, nz_d)
            for j, zv in enumerate(zs):
                # Subtle anatomical oblique fan toward iliopectineal eminence
                grid[i, j] = [x_sep + (0.0012 if side == 'right' else -0.0012) * math.sin(j / (nz_d - 1) * math.pi), yv, zv]
        Vg, Fg = build_open_grid_sheet(grid, smooth_iters=1)
        Vs, Fs, As, ex_s = make_draped_sheet_mesh(Vg, Fg, thickness_mm=0.62, anisotropy=0.90)
        _set_entry_geom(entries[ip_sid], Vs, Fs, As, ex_s)
        modified.append(ip_sid)

    # 8. Extend scarpas_fascia (+ _l) smoothly across SFICB subcutaneous plane (d ~ 1.5-3.0 mm)
    #    while preserving thorax_abd<->hip seam at y >= +0.100!
    for side in ('right', 'left'):
        sfx = '' if side == 'right' else '_l'
        sc_sid = f'scarpas_fascia{sfx}'
        o_sf, l_sf, b_sf, e_sf = _preset_frame('hip', 'sficb', side, skin_mesh)
        V_sc = entries[sc_sid]['V'].copy()
        F_sc = entries[sc_sid]['F'].copy()
        # Measure skin surface distance along beam so Scarpa sits strictly inside skin (d >= 0.6 mm)
        # Keep existing scarpas_fascia vertices and push the SFICB band cleanly behind the pressed probe skin!
        rp_sc = V_sc - o_sf[None, :]
        u_sc = rp_sc @ l_sf
        d_sc = rp_sc @ b_sf
        e_sc = rp_sc @ e_sf
        # Build clean open patch covering the exact SFICB window if existing sheet stops short (d<0)
        # Check whether existing vertices cover |u|<=0.024, |e|<=0.005, d in [0.0005, 0.004]
        in_sf = (np.abs(u_sc) <= 0.028) & (np.abs(e_sc) <= 0.012)
        if int(in_sf.sum()) < 20 or float(d_sc[in_sf].max()) < 0.0012:
            # Build clean extended sheet anchored directly from existing sheet's surface + SFICB subcutaneous curve
            eo_mesh = trimesh.Trimesh(entries[f'ext_oblique{sfx}']['V'], entries[f'ext_oblique{sfx}']['F'], process=False, validate=False)
            # Sample grid in SFICB coordinates extended broadly, then merge smoothly or push existing sheet
            # Check skin surface around sficb: push existing scarpas_fascia down to d >= 1.5 mm only locally
            near_sf = (np.abs(u_sc) <= 0.055) & (np.abs(e_sc) <= 0.045)
            if np.any(near_sf):
                w_u = _smooth_cosine_window(u_sc, -0.055, 0.055)
                w_e = _smooth_cosine_window(e_sc, -0.045, 0.045)
                w = w_u * w_e
                want_d = 0.0018
                push = np.maximum(0.0, want_d - d_sc) * w
                V_sc = V_sc + push[:, None] * b_sf[None, :]
                _set_entry_geom(entries[sc_sid], V_sc, F_sc, attrs=None)
                modified.append(sc_sid)
        # Also verify seam zone still covers SFICB: if scarpas_fascia doesn't reach e=0, expand in u/e
        rp2 = entries[sc_sid]['V'] - o_sf[None, :]
        u2, d2, e2 = rp2 @ l_sf, rp2 @ b_sf, rp2 @ e_sf
        cross_sf = (np.abs(e2) < 0.005) & (np.abs(u2) < 0.025) & (d2 >= 0.0002) & (d2 <= 0.008)
        if int(cross_sf.sum()) < 4:
            # Rebuild scarpas_fascia from a clean continuous open patch extending from its existing body through SFICB
            # Keep original sheet vertices bounds in Y and X, adding a smooth lateral-anterior drape strictly superficial to ext_oblique
            nu_s, nv_s = 40, 28
            ys_s = np.linspace(-0.022, 0.245, nu_s)
            xs_s = np.linspace(-0.138, -0.014, nv_s) if side == 'right' else np.linspace(0.014, 0.138, nv_s)
            # Query closest Z from existing scarpas_fascia and skin (offset -2.2 mm inward along Z)
            sc_tree = cKDTree(entries[sc_sid]['V'][:, :2])
            sk_ant = skin_mesh.vertices[skin_mesh.vertices[:, 2] > 0.01]
            sk_tree = cKDTree(sk_ant[:, :2])
            grid_s = np.zeros((nu_s, nv_s, 3), dtype=np.float64)
            for i, yv in enumerate(ys_s):
                for j, xv in enumerate(xs_s):
                    ds, ii = sc_tree.query([xv, yv], k=min(6, len(entries[sc_sid]['V'])))
                    _, ik = sk_tree.query([xv, yv], k=min(6, len(sk_ant)))
                    z_sk = float(np.median(sk_ant[ik, 2])) - 0.0028
                    if float(np.min(ds)) < 0.018:
                        z_sc = float(np.median(entries[sc_sid]['V'][ii, 2]))
                        z_val = min(z_sc, z_sk)
                    else:
                        z_val = z_sk
                    p = np.array([xv, yv, z_val])
                    # Inside SFICB region, seat at d ~ 1.8 mm subcutaneous
                    rp_p = p - o_sf
                    if abs(float(rp_p @ e_sf)) < 0.028 and abs(float(rp_p @ l_sf)) < 0.042:
                        w_s = _smooth_cosine_window(float(rp_p @ e_sf), -0.028, 0.028) * _smooth_cosine_window(float(rp_p @ l_sf), -0.042, 0.042)
                        cur_dp = float(rp_p @ b_sf)
                        if cur_dp < 0.0022:
                            p = p + b_sf * ((0.0022 - cur_dp) * w_s)
                    grid_s[i, j] = p
            Vg, Fg = build_open_grid_sheet(grid_s, smooth_iters=2)
            Vs, Fs, As, ex_s = make_draped_sheet_mesh(Vg, Fg, thickness_mm=0.36, anisotropy=0.86)
            _set_entry_geom(entries[sc_sid], Vs, Fs, As, ex_s)
            modified.append(sc_sid)

    # 9. Extend peritoneum_pelvic superolaterally deep to transversalis fascia (hits SFICB R & L
    #    ONLY at the medial superior pelvic brim/iliac fossa, staying OUT of IFICB & PENG femoral triangle!)
    o_sf_r, l_sf_r, b_sf_r, e_sf_r = _preset_frame('hip', 'sficb', 'right', skin_mesh)
    o_sf_l, l_sf_l, b_sf_l, e_sf_l = _preset_frame('hip', 'sficb', 'left', skin_mesh)
    # Build bilateral open grid whose anterior-inferior edge rises smoothly superiorly above y=0.048 m laterally (|x|>0.060 m)
    nu_p, nv_p = 36, 48
    old_pp = entries['peritoneum_pelvic']['V']
    pp_tree = cKDTree(old_pp[:, :2])
    xs_p = np.linspace(-0.114, 0.114, nv_p)
    grid_p = np.zeros((nu_p, nv_p, 3), dtype=np.float64)
    for j, xv in enumerate(xs_p):
        t_lat = float(np.clip((abs(xv) - 0.056) / 0.036, 0.0, 1.0))
        t_lat_s = t_lat * t_lat * (3.0 - 2.0 * t_lat)
        # Midline covers true pelvic floor/bladder (-0.008..+0.072); lateral iliac fossa starts at y >= +0.052!
        y_lo = -0.008 + 0.060 * t_lat_s
        y_hi = 0.072 + 0.026 * t_lat_s
        ys_col = np.linspace(y_lo, y_hi, nu_p)
        for i, yv in enumerate(ys_col):
            # Smooth fold-free anatomical dome: bladder/rectovesical pouch medially + iliac fossa laterally
            v_norm = float(np.clip((yv - y_lo) / max(y_hi - y_lo, 1e-6), 0.0, 1.0))
            bladder_dome = 0.016 * math.exp(-((xv / 0.042) ** 2) - (((yv - 0.024) / 0.028) ** 2))
            pouch_dip = -0.018 * math.exp(-((xv / 0.040) ** 2) - (((yv - 0.004) / 0.018) ** 2))
            z_v = 0.038 + bladder_dome + pouch_dip + 0.010 * v_norm - 0.002 * t_lat_s
            p = np.array([xv, yv, z_v])
            # Place cleanly inside deep medial SFICB (d ~ 23.0 mm, deep to transversalis d~17.8-21.7!)
            for o_s, l_s, b_s, e_s in ((o_sf_r, l_sf_r, b_sf_r, e_sf_r), (o_sf_l, l_sf_l, b_sf_l, e_sf_l)):
                rp_p = p - o_s
                eu = float(rp_p @ e_s)
                lu = float(rp_p @ l_s)
                if abs(eu) < 0.016 and 0.004 <= lu <= 0.036:
                    w_b = _smooth_cosine_window(eu, -0.016, 0.016) * _smooth_cosine_window(lu, 0.004, 0.036)
                    want_d = 0.0230
                    cur_d = float(rp_p @ b_s)
                    p = p + b_s * ((want_d - cur_d) * w_b)
            grid_p[i, j] = p
    Vg_p, Fg_p = build_open_grid_sheet(grid_p, smooth_iters=2)
    Vs_p, Fs_p, As_p, ex_p = make_draped_sheet_mesh(Vg_p, Fg_p, thickness_mm=0.28, anisotropy=0.84)
    _set_entry_geom(entries['peritoneum_pelvic'], Vs_p, Fs_p, As_p, ex_p)
    modified.append('peritoneum_pelvic')

    # 10. Densify all <600 fine & <1200 muscles in hip
    reg_mq = json.loads((PIPE_DIR / 'anatomical_verification_registry.json').read_text())['meshQuality']
    import re
    art_re = re.compile(reg_mq['articularNervePattern'], re.I)
    fine_cats = set(reg_mq['fineCategories'])
    mus_cats = set(reg_mq['muscleCategories'])

    for sid, e in list(entries.items()):
        cat = e['category']
        if sid == 'skin' or cat == 'skin':
            continue
        is_sheet = e.get('primitiveType') == 'acoustic_sheet'
        is_fine = (cat in fine_cats) or bool(art_re.search(sid))
        is_mus = cat in mus_cats
        target = 640 if is_fine else (1240 if is_mus else 0)
        if target > 0 and len(e['F']) < target:
            V2, F2, _ = ensure_min_triangles_curved(e['V'], e['F'], None, min_tris=target, max_verts=56000, is_sheet=is_sheet)
            _set_entry_geom(e, V2, F2, attrs=None)
            if sid not in modified:
                modified.append(sid)

    # 11. ROI-adaptive subdivision on exact OBB/sector filter matching verify_anatomical_precision.py
    roi_fn = get_pod_roi_filter_fn('hip', margin_mm=25.0)
    for sid, e in list(entries.items()):
        cat = e['category']
        if sid == 'skin' or cat == 'skin':
            continue
        prim = e.get('primitiveType', 'volumetric_solid')
        if cat == 'bone':
            V2, F2 = _roi_subdivide_exact(e['V'], e['F'], roi_fn, target_p95_mm=1.72, max_edge_mm=2.92, max_verts=60000, is_sheet=False)
            if len(F2) != len(e['F']):
                _set_entry_geom(e, V2, F2, attrs=None)
        elif prim == 'acoustic_sheet':
            V2, F2 = _roi_subdivide_exact(e['V'], e['F'], roi_fn, target_p95_mm=1.82, max_edge_mm=None, max_verts=56000, is_sheet=True)
            if len(F2) != len(e['F']):
                _set_entry_geom(e, V2, F2, attrs=None)
        elif cat in mus_cats:
            V2, F2 = _roi_subdivide_exact(e['V'], e['F'], roi_fn, target_p95_mm=3.80, max_edge_mm=None, max_verts=48000, is_sheet=False)
            if len(F2) != len(e['F']):
                _set_entry_geom(e, V2, F2, attrs=None)

    meta_out = {
        'added': added,
        'removed': removed,
        'modified': sorted(set(modified)),
        'ellipticalCurvesCount': len(ell_curves),
    }
    return {'curves': ell_curves}, meta_out


# ---------------------------------------------------------------------------
# LOWER_LIMB fixes
# ---------------------------------------------------------------------------
def _apply_lower_limb_fixes(
    manifest: dict[str, Any],
    entries: dict[str, dict[str, Any]],
    cv5_ll: dict[str, dict[str, Any]],
) -> tuple[dict[str, Any], dict[str, Any]]:
    added: list[dict[str, Any]] = []
    removed: list[str] = []
    modified: list[str] = []
    ell_curves: dict[str, Any] = {}

    for side in ('right', 'left'):
        sfx = '' if side == 'right' else '_l'
        slbl = 'R' if side == 'right' else 'L'
        lat_sign = -1.0 if side == 'right' else 1.0
        med_sign = -lat_sign

        # 1. Proximal seam-matched femoral_a, femoral_v, femoral_n (elliptical analytic_tube)
        for sid_base, kind, cat, vk, maj_scale in (
            ('femoral_a', 'fa', 'artery', 'artery', 1.035),
            ('femoral_v', 'fv', 'vein', 'vein', 1.12),
            ('femoral_n', 'fn', 'nerve', 'none', 1.10),
        ):
            sid = f'{sid_base}{sfx}'
            src = cv5_ll[sid]
            P_mm = np.asarray(src['splines'][0]['pointsMasterMm'], dtype=np.float64).copy()
            R_src = np.asarray(src['splines'][0]['radiiMm'], dtype=np.float64)
            # Identical shift function as hip! (0.000mm for z <= 805 -> ACB untouched!)
            P_mm[:, 0] += _shared_femoral_shift_mm(P_mm[:, 2], kind, side)
            P_t = _master_to_three(P_mm, 'lower_limb')
            P_t, r0, _ = _resample_polyline_with_radii(P_t, R_src, R_src, 60)
            rm = r0 * maj_scale
            rn = r0 / maj_scale
            if kind == 'fn':
                # Smoothly flare top endpoint (z=820..840) slightly toward hip:fn flat-oval!
                zm = _three_to_master(P_t, 'lower_limb')[:, 2]
                w_fn = np.clip((zm - 795.0) / 45.0, 0.0, 1.0)
                rm = rm * (1.0 - 0.5 * w_fn) + 3.2 * (0.5 * w_fn)
                rn = rn * (1.0 - 0.3 * w_fn) + 1.4 * (0.3 * w_fn)
            V_t, F_t, A_t, sroll = _build_aligned_elliptical_tube(P_t, rm, rn, (1.0, 0.0, 0.0), n_ring=16, min_tris=1200)
            _set_entry_geom(entries[sid], V_t, F_t, A_t, {'primitiveType': 'analytic_tube', 'vesselKind': vk})
            ell_curves[sid] = _make_curve_record(sid, cat, vk, 'lower_limb', [(P_t, rm, rn, sroll)], 'arch3d_step13_elliptical')
            modified.append(sid)

        # 2. saphenous_n (multi-spline, preserve ACB target & hip<->ll seam at z=840!)
        sn_sid = f'saphenous_n{sfx}'
        sn_src = cv5_ll[sn_sid]
        sn_tubes, sn_spl = [], []
        for sp_i, sp in enumerate(sn_src['splines']):
            P_t = _master_to_three(np.asarray(sp['pointsMasterMm'], dtype=np.float64), 'lower_limb')
            R_src = np.asarray(sp['radiiMm'], dtype=np.float64)
            rm = np.maximum(R_src * 1.08, 0.45)
            rn = np.maximum(R_src / 1.08, 0.40)
            V_t, F_t, A_t, sroll = _build_aligned_elliptical_tube(P_t, rm, rn, (1.0, 0.0, 0.0), n_ring=12, min_tris=420 if sp_i == 0 else 220)
            sn_tubes.append((V_t, F_t, A_t))
            sn_spl.append((P_t, rm, rn, sroll))
        Vc, Fc, Ac = _concat_closed_tubes(sn_tubes)
        _set_entry_geom(entries[sn_sid], Vc, Fc, Ac, {'primitiveType': 'analytic_tube', 'vesselKind': 'none'})
        ell_curves[sn_sid] = _make_curve_record(sn_sid, 'nerve', 'none', 'lower_limb', sn_spl, 'arch3d_step13_elliptical')
        modified.append(sn_sid)

        # 3. popliteal_a, popliteal_v, tibial_n, common_fibular_n (elliptical analytic_tube)
        tn_pts_ref = None
        cpn_pts_ref = None
        for sid_base, cat, vk, maj_s, r_floor in (
            ('popliteal_a', 'artery', 'artery', 1.05, 2.8),
            ('popliteal_v', 'vein', 'vein', 1.12, 3.0),
            ('tibial_n', 'nerve', 'none', 1.16, 0.50),
            ('common_fibular_n', 'nerve', 'none', 1.14, 0.50),
        ):
            sid = f'{sid_base}{sfx}'
            src = cv5_ll[sid]
            P_t = _master_to_three(np.asarray(src['splines'][0]['pointsMasterMm'], dtype=np.float64), 'lower_limb')
            R_src = np.asarray(src['splines'][0]['radiiMm'], dtype=np.float64)
            n_out = 72 if sid_base == 'tibial_n' else 44
            P_t, r0, _ = _resample_polyline_with_radii(P_t, R_src, R_src, n_out)
            rm = np.maximum(r0 * maj_s, r_floor)
            rn = np.maximum(r0 / maj_s, r_floor * 0.85)
            V_t, F_t, A_t, sroll = _build_aligned_elliptical_tube(P_t, rm, rn, (1.0, 0.0, 0.0), n_ring=16, min_tris=1200)
            _set_entry_geom(entries[sid], V_t, F_t, A_t, {'primitiveType': 'analytic_tube', 'vesselKind': vk})
            ell_curves[sid] = _make_curve_record(sid, cat, vk, 'lower_limb', [(P_t, rm, rn, sroll)], 'arch3d_step13_elliptical')
            if sid_base == 'tibial_n':
                tn_pts_ref = P_t
            elif sid_base == 'common_fibular_n':
                cpn_pts_ref = P_t
            modified.append(sid)

        # 4. nvm (densify & convert to elliptical analytic_tube)
        nvm_sid = f'nvm{sfx}'
        P_n, R_n = _extract_centerline_from_mesh(entries[nvm_sid]['V'], entries[nvm_sid]['F'], n_pts=24, smooth_sigma=0.8)
        P_n, r_n, _ = _resample_polyline_with_radii(P_n, np.maximum(R_n, 1.05), np.maximum(R_n, 1.05), 32)
        rm_n = r_n * 1.12
        rn_n = r_n / 1.12
        V_t, F_t, A_t, sroll = _build_aligned_elliptical_tube(P_n, rm_n, rn_n, (1.0, 0.0, 0.0), n_ring=14, min_tris=720)
        _set_entry_geom(entries[nvm_sid], V_t, F_t, A_t, {'primitiveType': 'analytic_tube', 'vesselKind': 'none'})
        ell_curves[nvm_sid] = _make_curve_record(nvm_sid, 'nerve', 'none', 'lower_limb', [(P_n, rm_n, rn_n, sroll)], 'arch3d_step13_elliptical')
        modified.append(nvm_sid)

        # 5. slgn, smgn, imgn (densify 288 -> >=720 tris & elliptical analytic_tube)
        for g_base, rm_v, rn_v in (('slgn', 0.95, 0.72), ('smgn', 0.95, 0.72), ('imgn', 0.90, 0.70)):
            gsid = f'{g_base}{sfx}'
            P_g, _ = _extract_centerline_from_mesh(entries[gsid]['V'], entries[gsid]['F'], n_pts=20, smooth_sigma=0.7)
            P_g, rm_g, rn_g = _resample_polyline_with_radii(P_g, np.full(len(P_g), rm_v), np.full(len(P_g), rn_v), 28)
            V_t, F_t, A_t, sroll = _build_aligned_elliptical_tube(P_g, rm_g, rn_g, (0.0, 1.0, 0.0), n_ring=14, min_tris=720)
            _set_entry_geom(entries[gsid], V_t, F_t, A_t, {'primitiveType': 'analytic_tube', 'vesselKind': 'none'})
            ell_curves[gsid] = _make_curve_record(gsid, 'nerve', 'none', 'lower_limb', [(P_g, rm_g, rn_g, sroll)], 'arch3d_step13_elliptical')
            modified.append(gsid)

        # 6. ADD ipgn (infrapatellar genicular branch of saphenous nerve)
        ipgn_sid = f'ipgn{sfx}'
        sn_p = np.asarray(sn_spl[0][0], dtype=np.float64)
        # Branch from saphenous_n near y ~ 0.095 m, sweeping inferolaterally below patella
        i_br = int(np.argmin(np.abs(sn_p[:, 1] - 0.095)))
        p0 = sn_p[i_br]
        # Anteromedial knee just inferior to patella (patella y=[43.7..84.8], z=[20.9..43.9])
        P_ipgn = np.array([
            p0,
            [med_sign * (-0.036), 0.072, 0.012],
            [med_sign * (-0.044), 0.052, 0.034],
            [med_sign * (-0.062), 0.041, 0.045],
            [med_sign * (-0.084), 0.038, 0.044],
        ], dtype=np.float64)
        P_ipgn, rm_ip, rn_ip = _resample_polyline_with_radii(P_ipgn, np.full(5, 0.88), np.full(5, 0.68), 28)
        V_ip, F_ip, A_ip, sr_ip = _build_aligned_elliptical_tube(P_ipgn, rm_ip, rn_ip, (0.0, 1.0, 0.0), n_ring=14, min_tris=720)
        entries[ipgn_sid] = _make_new_entry(
            ipgn_sid, f'Infrapatellar genicular nerve ({slbl})', 'articular_nerve', 'analytic_tube', 'none',
            V_ip, F_ip, A_ip, note='Infrapatellar branch of saphenous nerve supplying anteromedial knee capsule.',
        )
        ell_curves[ipgn_sid] = _make_curve_record(ipgn_sid, 'nerve', 'none', 'lower_limb', [(P_ipgn, rm_ip, rn_ip, sr_ip)], 'original_authored_elliptical')
        added.append({
            'id': ipgn_sid, 'category': 'articular_nerve', 'primitiveType': 'analytic_tube', 'vesselKind': 'none',
            'provenanceClass': 'original_authored', 'license': 'original_authored',
            'note': 'Infrapatellar genicular branch of saphenous nerve.',
        })

        # 7. ADD rfn (recurrent fibular nerve)
        rfn_sid = f'rfn{sfx}'
        # Branch off common_fibular_n near fibular neck (y ~ 0.025 m) curving anteriorly/superiorly to anterolateral knee capsule
        i_cf = int(np.argmin(np.abs(cpn_pts_ref[:, 1] - 0.025)))
        c0 = cpn_pts_ref[i_cf]
        P_rfn = np.array([
            c0,
            [lat_sign * 0.120, 0.032, -0.008],
            [lat_sign * 0.119, 0.044, 0.008],
            [lat_sign * 0.106, 0.052, 0.022],
            [lat_sign * 0.092, 0.058, 0.027],
        ], dtype=np.float64)
        P_rfn, rm_rf, rn_rf = _resample_polyline_with_radii(P_rfn, np.full(5, 0.85), np.full(5, 0.66), 28)
        V_rf, F_rf, A_rf, sr_rf = _build_aligned_elliptical_tube(P_rfn, rm_rf, rn_rf, (0.0, 1.0, 0.0), n_ring=14, min_tris=720)
        entries[rfn_sid] = _make_new_entry(
            rfn_sid, f'Recurrent fibular nerve ({slbl})', 'articular_nerve', 'analytic_tube', 'none',
            V_rf, F_rf, A_rf, note='Recurrent articular genicular branch of common fibular nerve wrapping anterolateral fibular head.',
        )
        ell_curves[rfn_sid] = _make_curve_record(rfn_sid, 'nerve', 'none', 'lower_limb', [(P_rfn, rm_rf, rn_rf, sr_rf)], 'original_authored_elliptical')
        added.append({
            'id': rfn_sid, 'category': 'articular_nerve', 'primitiveType': 'analytic_tube', 'vesselKind': 'none',
            'provenanceClass': 'original_authored', 'license': 'original_authored',
            'note': 'Recurrent fibular articular genicular nerve.',
        })

        # 8. ADD vl_tn_cpn_septum (+ _l) dividing tibial_n & common_fibular_n inside vl_paraneural in pop!
        sep_sid = f'vl_tn_cpn_septum{sfx}'
        otn = np.argsort(tn_pts_ref[:, 1])
        ocp = np.argsort(cpn_pts_ref[:, 1])
        vl_V = entries[f'vl_paraneural{sfx}']['V']
        ys_sp = np.linspace(0.098, 0.150, 32)
        ns_w = 10
        grid_sep = np.zeros((len(ys_sp), ns_w, 3), dtype=np.float64)
        for i, yv in enumerate(ys_sp):
            tx = float(np.interp(yv, tn_pts_ref[otn, 1], tn_pts_ref[otn, 0]))
            tz = float(np.interp(yv, tn_pts_ref[otn, 1], tn_pts_ref[otn, 2]))
            cx = float(np.interp(yv, cpn_pts_ref[ocp, 1], cpn_pts_ref[ocp, 0]))
            cz = float(np.interp(yv, cpn_pts_ref[ocp, 1], cpn_pts_ref[ocp, 2]))
            mid_xz = np.array([0.5 * (tx + cx), 0.5 * (tz + cz)])
            diff = np.array([cx - tx, cz - tz])
            dn = float(np.linalg.norm(diff))
            perp = np.array([-diff[1], diff[0]]) / dn if dn > 1e-6 else np.array([1.0, 0.0])
            # Span inside vl_paraneural interior at this y
            vb = vl_V[np.abs(vl_V[:, 1] - yv) < 0.008]
            if len(vb) >= 6:
                proj = (vb[:, [0, 2]] - mid_xz[None, :]) @ perp
                lo_s = max(float(np.quantile(proj, 0.08)) + 0.0005, -0.0075)
                hi_s = min(float(np.quantile(proj, 0.92)) - 0.0005, 0.0075)
            else:
                lo_s, hi_s = -0.0055, 0.0055
            if hi_s - lo_s < 0.006:
                lo_s, hi_s = -0.0045, 0.0045
            ss = np.linspace(lo_s, hi_s, ns_w)
            for j, sv in enumerate(ss):
                p2 = mid_xz + perp * sv
                grid_sep[i, j] = [p2[0], yv, p2[1]]
        Vg_s, Fg_s = build_open_grid_sheet(grid_sep, smooth_iters=1)
        Vs_s, Fs_s, As_s, ex_s = make_draped_sheet_mesh(Vg_s, Fg_s, thickness_mm=0.22, anisotropy=0.88)
        entries[sep_sid] = _make_new_entry(
            sep_sid, f"Vloka's TN-CPN septum ({slbl})", 'fascia', 'acoustic_sheet', 'none',
            Vs_s, Fs_s, As_s, note='Intraparaneural septum dividing tibial and common fibular nerves inside Vloka sheath.',
            sheet_extras=ex_s,
        )
        added.append({
            'id': sep_sid, 'category': 'fascia', 'primitiveType': 'acoustic_sheet', 'vesselKind': 'none',
            'provenanceClass': 'original_authored', 'license': 'original_authored',
            'sheetThicknessMm': 0.22, 'sheetAnisotropy': 0.88,
            'note': 'Inter-nerve septum dividing TN and CPN inside Vloka paraneural sheath.',
        })

        # 9. ADD rectus_femoris_central_apo (+ _l) — central intramuscular comma-shaped tendon/aponeurosis
        rfa_sid = f'rectus_femoris_central_apo{sfx}'
        rf_V = entries[f'rectus_fem{sfx}']['V']
        ys_rf = np.linspace(0.145, 0.420, 40)
        nw_rf = 10
        grid_rf = np.zeros((len(ys_rf), nw_rf, 3), dtype=np.float64)
        for i, yv in enumerate(ys_rf):
            sb = rf_V[np.abs(rf_V[:, 1] - yv) < 0.012]
            cx = float(sb[:, 0].mean()) if len(sb) >= 4 else lat_sign * 0.105
            z_ant = float(np.quantile(sb[:, 2], 0.85)) if len(sb) >= 4 else 0.072
            z_post = float(np.quantile(sb[:, 2], 0.25)) if len(sb) >= 4 else 0.056
            # Classic comma-shaped central septum descending from deep anterior surface into central belly
            ts = np.linspace(0.0, 1.0, nw_rf)
            taper = math.sin(np.clip((yv - 0.13) / 0.30, 0.0, 1.0) * math.pi)
            width_z = max(0.008, (z_ant - z_post) * 0.62 * (0.45 + 0.55 * taper))
            z_ctr = 0.5 * (z_ant + z_post)
            for j, t in enumerate(ts):
                zv = (z_ctr - 0.5 * width_z) + t * width_z
                xv = cx + lat_sign * 0.0032 * math.sin(t * math.pi)
                grid_rf[i, j] = [xv, yv, zv]
        Vg_r, Fg_r = build_open_grid_sheet(grid_rf, smooth_iters=2)
        Vs_r, Fs_r, As_r, ex_r = make_draped_sheet_mesh(Vg_r, Fg_r, thickness_mm=0.35, anisotropy=0.90)
        entries[rfa_sid] = _make_new_entry(
            rfa_sid, f'Rectus femoris central aponeurosis ({slbl})', 'fascia', 'acoustic_sheet', 'none',
            Vs_r, Fs_r, As_r, note='Internal central intramuscular aponeurosis (bulls-eye / comma landmark) of rectus femoris.',
            sheet_extras=ex_r,
        )
        added.append({
            'id': rfa_sid, 'category': 'fascia', 'primitiveType': 'acoustic_sheet', 'vesselKind': 'none',
            'provenanceClass': 'original_authored', 'license': 'original_authored',
            'sheetThicknessMm': 0.35, 'sheetAnisotropy': 0.90,
            'note': 'Central intramuscular aponeurosis of rectus femoris.',
        })

        # 10. ADD gastroc_soleus_apo (+ _l) — aponeurotic plane between gastrocnemius and soleus
        gsa_sid = f'gastroc_soleus_apo{sfx}'
        sol_V = entries[f'soleus{sfx}']['V']
        gm_V = entries[f'gastroc_med{sfx}']['V']
        gl_V = entries[f'gastroc_lat{sfx}']['V']
        g_V = np.vstack([gm_V, gl_V])
        ys_gs = np.linspace(-0.155, 0.020, 32)
        nw_gs = 18
        grid_gs = np.zeros((len(ys_gs), nw_gs, 3), dtype=np.float64)
        for i, yv in enumerate(ys_gs):
            sb = sol_V[np.abs(sol_V[:, 1] - yv) < 0.012]
            gb = g_V[np.abs(g_V[:, 1] - yv) < 0.012]
            x0 = float(np.quantile(sb[:, 0], 0.12)) if len(sb) >= 6 else (lat_sign * 0.112 if side == 'right' else 0.056)
            x1 = float(np.quantile(sb[:, 0], 0.88)) if len(sb) >= 6 else (lat_sign * 0.056 if side == 'right' else 0.112)
            xs = np.linspace(min(x0, x1), max(x0, x1), nw_gs)
            for j, xv in enumerate(xs):
                sx_s = sb[np.abs(sb[:, 0] - xv) < 0.012] if len(sb) else np.empty((0, 3))
                gx_s = gb[np.abs(gb[:, 0] - xv) < 0.012] if len(gb) else np.empty((0, 3))
                if len(sx_s) >= 2 and len(gx_s) >= 2:
                    # Posterior face of soleus = min Z (Three.js +Z is anterior, -Z is posterior!)
                    z_sol_post = float(np.quantile(sx_s[:, 2], 0.08))
                    z_gas_ant = float(np.quantile(gx_s[:, 2], 0.82))
                    zv = 0.5 * (z_sol_post + z_gas_ant)
                elif len(sx_s) >= 2:
                    zv = float(np.quantile(sx_s[:, 2], 0.08)) - 0.001
                else:
                    zv = -0.044
                grid_gs[i, j] = [xv, yv, zv]
        Vg_gs, Fg_gs = build_open_grid_sheet(grid_gs, smooth_iters=2)
        Vs_gs, Fs_gs, As_gs, ex_gs = make_draped_sheet_mesh(Vg_gs, Fg_gs, thickness_mm=0.42, anisotropy=0.92)
        entries[gsa_sid] = _make_new_entry(
            gsa_sid, f'Gastrocnemius-soleus aponeurosis ({slbl})', 'fascia', 'acoustic_sheet', 'none',
            Vs_gs, Fs_gs, As_gs, note='Intramuscular aponeurotic sheet between gastrocnemius and soleus.',
            sheet_extras=ex_gs,
        )
        added.append({
            'id': gsa_sid, 'category': 'fascia', 'primitiveType': 'acoustic_sheet', 'vesselKind': 'none',
            'provenanceClass': 'original_authored', 'license': 'original_authored',
            'sheetThicknessMm': 0.42, 'sheetAnisotropy': 0.92,
            'note': 'Aponeurotic plane between gastrocnemius and soleus.',
        })

    # 11. Densify all <600 fine & <1200 muscles in lower_limb
    reg_mq = json.loads((PIPE_DIR / 'anatomical_verification_registry.json').read_text())['meshQuality']
    import re
    art_re = re.compile(reg_mq['articularNervePattern'], re.I)
    fine_cats = set(reg_mq['fineCategories'])
    mus_cats = set(reg_mq['muscleCategories'])

    for sid, e in list(entries.items()):
        cat = e['category']
        if sid == 'skin' or cat == 'skin':
            continue
        is_sheet = e.get('primitiveType') == 'acoustic_sheet'
        is_fine = (cat in fine_cats) or bool(art_re.search(sid))
        is_mus = cat in mus_cats
        target = 640 if is_fine else (1240 if is_mus else 0)
        if target > 0 and len(e['F']) < target:
            V2, F2, _ = ensure_min_triangles_curved(e['V'], e['F'], None, min_tris=target, max_verts=56000, is_sheet=is_sheet)
            _set_entry_geom(e, V2, F2, attrs=None)
            if sid not in modified:
                modified.append(sid)

    # 12. ROI-adaptive subdivision on exact OBB/sector filter matching verify_anatomical_precision.py
    roi_fn = get_pod_roi_filter_fn('lower_limb', margin_mm=25.0)
    for sid, e in list(entries.items()):
        cat = e['category']
        if sid == 'skin' or cat == 'skin':
            continue
        prim = e.get('primitiveType', 'volumetric_solid')
        if cat == 'bone':
            V2, F2 = _roi_subdivide_exact(e['V'], e['F'], roi_fn, target_p95_mm=1.76, max_edge_mm=2.92, max_verts=64600, is_sheet=False)
            if len(F2) != len(e['F']):
                _set_entry_geom(e, V2, F2, attrs=None)
        elif prim == 'acoustic_sheet':
            V2, F2 = _roi_subdivide_exact(e['V'], e['F'], roi_fn, target_p95_mm=1.82, max_edge_mm=None, max_verts=56000, is_sheet=True)
            if len(F2) != len(e['F']):
                _set_entry_geom(e, V2, F2, attrs=None)
        elif cat in mus_cats:
            V2, F2 = _roi_subdivide_exact(e['V'], e['F'], roi_fn, target_p95_mm=3.80, max_edge_mm=None, max_verts=48000, is_sheet=False)
            if len(F2) != len(e['F']):
                _set_entry_geom(e, V2, F2, attrs=None)

    meta_out = {
        'added': added,
        'removed': removed,
        'modified': sorted(set(modified)),
        'ellipticalCurvesCount': len(ell_curves),
    }
    return {'curves': ell_curves}, meta_out


def main() -> None:
    cv5_all = json.loads(NEUROVASCULAR_CURVES_PATH.read_text())['pods']
    cv5_hip = {s['id']: s for s in cv5_all['hip']['structures']}
    cv5_ll = {s['id']: s for s in cv5_all['lower_limb']['structures']}

    summary: dict[str, Any] = {'pods': {}}
    for pod, fn, cv5_pod in (
        ('hip', _apply_hip_fixes, cv5_hip),
        ('lower_limb', _apply_lower_limb_fixes, cv5_ll),
    ):
        print(f'\n=== [precision_fixes_hip_lower] Processing pod: {pod} ===')
        manifest, entries = _ensure_and_load_backup(pod)
        curves_override, meta = fn(manifest, entries, cv5_pod)
        stats = save_and_pack_pod(pod, manifest, entries, curves_override=curves_override, vp=16)
        packed_p = pod_packed_glb_path(pod)
        gz_bytes = len(gzip.compress(packed_p.read_bytes(), compresslevel=6))
        stats['gzBytes'] = gz_bytes
        stats['packedMB'] = round(stats['packedBytes'] / (1024 * 1024), 3)
        stats['gzMB'] = round(gz_bytes / (1024 * 1024), 3)
        stats['changes'] = meta
        summary['pods'][pod] = stats
        print(
            f'  DONE {pod}: structs={stats["structures"]} tris={stats["totalTris"]} maxVerts={stats["maxVerts"]} '
            f'packed={stats["packedMB"]:.2f}MB gz={stats["gzMB"]:.2f}MB '
            f'added={len(meta["added"])} removed={len(meta["removed"])} modified={len(meta["modified"])} curves={meta["ellipticalCurvesCount"]}'
        )

    SUMMARY_PATH.write_text(json.dumps(summary, indent=2) + '\n')
    print(f'\nWrote {SUMMARY_PATH}')


if __name__ == '__main__':
    main()
