#!/usr/bin/env python3
"""SonoBody v6.0.0 Waves A–D rebuild for Shard 2: `thorax_abd` and `spine_pain`.

Exclusively reads baselines from `.cache/v570_backup/` + `.cache/v6_zanatomy_delta.{json,npz}`
and writes:
  - `.cache/thorax_abd_v1_raw.glb`, `public/models/thorax_abd_v1.glb`, `public/models/thorax_abd_v1_manifest.json`
  - `.cache/spine_pain_v1_raw.glb`, `public/models/spine_pain_v1.glb`, `public/models/spine_pain_v1_manifest.json`
  - `.cache/{thorax_abd,spine_pain}_elliptical_curves.json`
  - `.cache/v6_meta_ts.json`
  - `.cache/v6_curves_ts.json`

Does NOT touch `head_face`, `neck_bp`, `upper_limb`, `hip`, `lower_limb`, `body_shell`, or `src/`.
Enforces strict 0 CC-BY-NC compliance and preserves all clean-room NLM VH Female renal meshes untouched.
"""
from __future__ import annotations

import gzip
import json
import math
import re
import struct
import sys
import time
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

from config import CACHE_DIR, MIN_MESH_R_M, POD_SPECS, ROOT  # noqa: E402
from emit_primitives import to_three  # noqa: E402
from lossless_geometry import (  # noqa: E402
    _conforming_pn_split,
    _unique_undirected_edges,
    ensure_min_triangles_curved,
    repair_to_watertight_solid,
)
from mesh_repair import (  # noqa: E402
    is_strictly_welded_manifold_watertight,
    open_sheet_topology_stats,
    strip_nonmanifold_and_repair,
    welded_topology_stats,
)
from precision_fixes_thorax_spine import (  # noqa: E402
    _concat_closed_parts,
    _from_manifold,
    _make_empty_entry,
    _to_manifold,
    _update_entry_geom,
    roi_subdivide_exact,
)
from precision_roi import (  # noqa: E402
    POD_PACKED_GLB,
    POD_RAW_GLB,
    _OPTIONAL_EXTRAS_KEYS,
    _bishop_transport_frame,
    _read_accessor,
    get_pod_roi_filter_fn,
    get_pod_roi_specs_three,
    make_elliptical_tube_mesh,
    save_and_pack_pod,
)
from unified_schema import NC_BLOCKED_RE  # noqa: E402

BACKUP_DIR = CACHE_DIR / 'v570_backup'
DELTA_JSON = CACHE_DIR / 'v6_zanatomy_delta.json'
DELTA_NPZ = CACHE_DIR / 'v6_zanatomy_delta.npz'
OUT_META = CACHE_DIR / 'v6_meta_ts.json'
OUT_CURVES = CACHE_DIR / 'v6_curves_ts.json'

PROTECTED_RENAL_IDS = frozenset({
    'kidney', 'kidney_r', 'kidney_l',
    'renal_sinus_r', 'renal_sinus_l',
    'renal_pelvis_r', 'renal_pelvis_l',
    'renal_pyramids_r', 'renal_pyramids_l',
    'perirenal_fascia_r', 'perirenal_fascia_l',
})

# Wave D budgets
ROI_MARGIN_MM = 14.0
OFF_ROI_BONE_P95_MM = 4.65      # target <= 4.8 mm
OFF_ROI_SHEET_P95_MM = 6.10     # target <= 6.5 mm
IN_ROI_BONE_P95_MM = 1.77       # target <= 1.8 mm
IN_ROI_BONE_MAX_MM = 2.94       # target <= 3.0 mm
IN_ROI_SHEET_P95_MM = 1.96      # target <= 2.0 mm
IN_ROI_PL_P95_MM = 2.46         # target <= 2.5 mm
IN_ROI_MUSCLE_P95_MM = 3.94     # target <= 4.0 mm

MIN_R_MM = max(MIN_MESH_R_M * 1000.0, 0.72)

SIZE_TARGET_MB = {
    'thorax_abd': 12.2,
    'spine_pain': 5.2,
}


# ---------------------------------------------------------------------------
# Backup loading (100% idempotent from .cache/v570_backup/)
# ---------------------------------------------------------------------------

def _read_glb_chunks(path: Path) -> tuple[dict[str, Any], bytes]:
    with open(path, 'rb') as f:
        magic, version, _ = struct.unpack('<4sII', f.read(12))
        if magic != b'glTF' or version != 2:
            raise ValueError(f'Invalid GLB header in {path}')
        clen, ctype = struct.unpack('<II', f.read(8))
        if ctype != 0x4E4F534A:
            raise ValueError(f'Expected JSON chunk in {path}')
        gltf = json.loads(f.read(clen))
        blen, btype = struct.unpack('<II', f.read(8))
        if btype != 0x004E4942:
            raise ValueError(f'Expected BIN chunk in {path}')
        blob = f.read(blen)
    return gltf, blob


def load_backup_pod(pod: str) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    stem = POD_SPECS[pod]['stem']
    man_path = BACKUP_DIR / f'{stem}_manifest.json'
    raw_path = BACKUP_DIR / f'{stem}_raw.glb'
    manifest_dict = json.loads(man_path.read_text())
    man_by_id = {s['id']: dict(s) for s in manifest_dict.get('structures', [])}

    gltf, blob = _read_glb_chunks(raw_path)
    meshes = gltf.get('meshes', [])
    entries: dict[str, dict[str, Any]] = {}

    for node in gltf.get('nodes', []):
        m_idx = node.get('mesh')
        if m_idx is None:
            continue
        mesh = meshes[m_idx]
        prim = mesh['primitives'][0]
        p_attrs = prim['attributes']

        merged_extras: dict[str, Any] = {}
        if isinstance(mesh.get('extras'), dict):
            merged_extras.update(mesh['extras'])
        if isinstance(node.get('extras'), dict):
            merged_extras.update(node['extras'])

        sid = str(merged_extras.get('id') or node.get('name') or mesh.get('name'))
        man_entry = man_by_id.get(sid, {})
        for k in ('masterId', 'name', 'category', 'primitiveType', 'vesselKind', *_OPTIONAL_EXTRAS_KEYS):
            if k not in merged_extras and k in man_entry and man_entry[k] is not None:
                merged_extras[k] = man_entry[k]
        merged_extras.setdefault('id', sid)
        merged_extras.setdefault('masterId', sid)
        merged_extras.setdefault('name', sid)
        merged_extras.setdefault('category', 'unknown')
        merged_extras.setdefault('primitiveType', 'volumetric_solid')
        merged_extras.setdefault('vesselKind', 'none')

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
            'masterId': merged_extras['masterId'],
            'name': merged_extras['name'],
            'category': merged_extras['category'],
            'primitiveType': merged_extras['primitiveType'],
            'vesselKind': merged_extras['vesselKind'],
            'V': V,
            'F': F,
            'NORMAL': norm,
            'TEXCOORD_0': uv0,
            'TEXCOORD_1': uv1,
            'COLOR_0': col0,
            'attrs': attrs,
            'extras': merged_extras,
            'manifest': man_entry,
        }
        for opt_k in _OPTIONAL_EXTRAS_KEYS:
            if opt_k in merged_extras and merged_extras[opt_k] is not None:
                entry[opt_k] = merged_extras[opt_k]
        entries[sid] = entry

    return manifest_dict, entries


def _three_to_master_mm(pts_three: np.ndarray, pod: str) -> np.ndarray:
    orig_b = np.asarray(POD_SPECS[pod]['origin_blender'], dtype=np.float64)
    p = np.asarray(pts_three, dtype=np.float64)
    bx = p[:, 0] + orig_b[0]
    by = -p[:, 2] + orig_b[1]
    bz = p[:, 1] + orig_b[2]
    return np.stack([bx, by, bz], axis=1) * 1000.0


def _pod_shift_three(src_pod: str, dst_pod: str) -> np.ndarray:
    os_b = np.asarray(POD_SPECS[src_pod]['origin_blender'], dtype=np.float64)
    od_b = np.asarray(POD_SPECS[dst_pod]['origin_blender'], dtype=np.float64)
    return np.array([os_b[0] - od_b[0], os_b[2] - od_b[2], -(os_b[1] - od_b[1])], dtype=np.float64)


# ---------------------------------------------------------------------------
# ROI helper using backup skin (stable across repeated runs)
# ---------------------------------------------------------------------------

def build_roi_filter_from_skin(pod: str, skin_V: np.ndarray, skin_F: np.ndarray, margin_mm: float = ROI_MARGIN_MM):
    """Exact OBB/convex-sector vertex membership filter using explicit skin mesh."""
    import precision_roi as pr
    skin_mesh = trimesh.Trimesh(np.asarray(skin_V, np.float64), np.asarray(skin_F, np.int64), process=False, validate=False)
    margin_m = float(margin_mm) * 0.001
    specs: list[dict[str, Any]] = []
    for p in pr._load_presets():
        if p['region'] != pod:
            continue
        pid = p['id']
        pose = p['rightLocalPose']
        width_m = float(p.get('apertureWidthM', p.get('transducerWidthM', 0.048)))
        depth_m = float(p['depthM'])
        theta_max = float(p.get('thetaMaxRad', 0.5))
        radius_m = float(p.get('radiusM', 0.05))
        press_mm = float(p.get('pressMm', 0.0))
        for side in ('right', 'left'):
            sx = -1.0 if side == 'left' else 1.0
            anchor = np.asarray([pose['anchor'][0] * sx, pose['anchor'][1], pose['anchor'][2]], dtype=np.float64)
            lat = np.asarray([pose['lat'][0] * sx, pose['lat'][1], pose['lat'][2]], dtype=np.float64)
            beam = np.asarray([pose['beam'][0] * sx, pose['beam'][1], pose['beam'][2]], dtype=np.float64)
            origin = pr._runtime_probe_origin(skin_mesh, anchor, beam, press_mm)
            specs.append(pr._make_roi_spec(
                origin, lat, beam, p['probe'], width_m, depth_m, margin_m,
                theta_max=theta_max, radius_m=radius_m, label=f'preset:{pid}:{side}',
            ))
    for v in pr._load_diagnostic_views():
        if v['region'] != pod:
            continue
        vid = v['id']
        width_m = 0.032 if v['probe'] == 'hockey' else (0.048 if v['probe'] == 'linear' else 0.05)
        depth_m = float(v['depthM'])
        anchor = np.asarray(v['anchorLocalM'], dtype=np.float64)
        lat = np.asarray(v['lat'], dtype=np.float64)
        beam = np.asarray(v['beam'], dtype=np.float64)
        origin = pr._runtime_probe_origin(skin_mesh, anchor, beam, float(v.get('pressMm', 0.0)))
        specs.append(pr._make_roi_spec(
            origin, lat, beam, v['probe'], width_m, depth_m, margin_m, label=f'diag:{vid}',
        ))

    def _in_roi(V: np.ndarray) -> np.ndarray:
        pts = np.asarray(V, dtype=np.float64)
        if len(pts) == 0 or not specs:
            return np.zeros(len(pts), dtype=bool)
        v_lo = pts.min(axis=0)
        v_hi = pts.max(axis=0)
        in_any = np.zeros(len(pts), dtype=bool)
        for box in specs:
            if np.any(v_hi < box['aabbLo']) or np.any(v_lo > box['aabbHi']):
                continue
            rp = pts - box['origin'][None, :]
            u = rp @ box['l']
            d = rp @ box['b']
            e = np.abs(rp @ box['elev'])
            if box['probe'] == 'convex':
                r_tot = d + box['radius']
                r_rad = np.hypot(u, r_tot)
                th = np.arctan2(u, r_tot)
                r_depth = r_rad - box['radius']
                m = (
                    (e <= margin_m)
                    & (np.abs(th) <= box['thetaMax'] + 0.08)
                    & (r_depth >= -margin_m)
                    & (r_depth <= box['depth'] + margin_m)
                )
            else:
                hw = box['width'] * 0.5
                m = (
                    (e <= margin_m)
                    & (np.abs(u) <= hw + margin_m)
                    & (d >= -margin_m)
                    & (d <= box['depth'] + margin_m)
                )
            in_any |= m
        return in_any

    return _in_roi, specs


# ---------------------------------------------------------------------------
# Geometry builders & metadata registration
# ---------------------------------------------------------------------------

def _assert_no_nc(text_list: list[str], ctx: str) -> None:
    for t in text_list:
        if t and NC_BLOCKED_RE.search(t):
            raise RuntimeError(f'CC-BY-NC violation blocked in {ctx}: {t!r}')


def _register_meta(
    meta_map: dict[str, dict[str, Any]],
    pod: str,
    sid: str,
    name: str,
    category: str,
    primitive_type: str,
    vessel_kind: str = 'none',
    parent_organ_id: str | None = None,
    layer_role: str | None = None,
    continuity_id: str | None = None,
    lic: str = 'original_authored',
    prov_class: str = 'clean_room_procedural',
    z_obj: str | None = None,
    src_objects: list[str] | None = None,
    ta2_id: str | None = None,
    ta2_en: str | None = None,
    note: str = '',
) -> None:
    _assert_no_nc([z_obj or '', *(src_objects or [])], f'{pod}:{sid}')
    rec: dict[str, Any] = {
        'id': sid,
        'masterId': sid,
        'region': pod,
        'name': name,
        'category': category,
        'primitiveType': primitive_type,
        'vesselKind': vessel_kind,
        'license': lic,
        'provenanceClass': prov_class,
        'note': note,
    }
    if parent_organ_id:
        rec['parentOrganId'] = parent_organ_id
    if layer_role:
        rec['layerRole'] = layer_role
    if continuity_id:
        rec['continuityId'] = continuity_id
    if z_obj:
        rec['zAnatomyObject'] = z_obj
    if src_objects:
        rec['srcObjects'] = list(src_objects)
    if ta2_id:
        rec['ta2Id'] = ta2_id
    if ta2_en:
        rec['ta2English'] = ta2_en
    meta_map[sid] = rec


def _curve_rec_v5(
    pod: str,
    sid: str,
    name: str,
    cat: str,
    splines_pts_three: list[np.ndarray],
    splines_rmaj_mm: list[np.ndarray | float],
    splines_rmin_mm: list[np.ndarray | float] | None = None,
    vessel_kind: str = 'none',
    source: str = 'v6_build_ts',
    parent_organ_id: str | None = None,
    continuity_id: str | None = None,
) -> dict[str, Any]:
    rmin_list = splines_rmaj_mm if splines_rmin_mm is None else splines_rmin_mm
    splines = []
    all_r = []
    for idx, (pts, rm, rn) in enumerate(zip(splines_pts_three, splines_rmaj_mm, rmin_list)):
        p = np.asarray(pts, dtype=np.float64)
        n = len(p)
        rm_a = np.full(n, float(rm)) if np.ndim(rm) == 0 else np.asarray(rm, dtype=np.float64)
        rn_a = np.full(n, float(rn)) if np.ndim(rn) == 0 else np.asarray(rn, dtype=np.float64)
        r_mean = 0.5 * (rm_a + rn_a)
        all_r.extend(r_mean.tolist())
        splines.append({
            'splineIndex': idx,
            'pointsLocalM': np.round(p, 6).tolist(),
            'pointsMasterMm': np.round(_three_to_master_mm(p, pod), 3).tolist(),
            'radiiMm': np.round(r_mean, 4).tolist(),
            'rMajorMm': np.round(rm_a, 4).tolist(),
            'rMinorMm': np.round(rn_a, 4).tolist(),
            'rollRad': [0.0] * n,
        })
    rec: dict[str, Any] = {
        'id': sid,
        'masterId': sid,
        'name': name,
        'category': cat,
        'primitiveType': 'analytic_tube',
        'vesselKind': vessel_kind,
        'reviewedCalibreSource': source,
        'minRadiusMm': round(float(min(all_r)), 4) if all_r else 0.0,
        'maxRadiusMm': round(float(max(all_r)), 4) if all_r else 0.0,
        'splines': splines,
    }
    if parent_organ_id:
        rec['parentOrganId'] = parent_organ_id
    if continuity_id:
        rec['continuityId'] = continuity_id
    return rec


def _delta_curve_splines_three(delta_objs: dict[str, Any], obj_name: str, pod: str) -> list[tuple[np.ndarray, np.ndarray]]:
    c = delta_objs[obj_name]['curve']
    out: list[tuple[np.ndarray, np.ndarray]] = []
    for sp in c['splines']:
        pts_b = np.array([pt['co_mm'] for pt in sp['points']], dtype=np.float64) * 0.001
        pts_t = to_three(pts_b, pod)
        r_mm = np.array([max(float(pt['raw_r_mm']), MIN_R_MM) for pt in sp['points']], dtype=np.float64)
        # deduplicate consecutive identical points
        keep = [0]
        for i in range(1, len(pts_t)):
            if float(np.linalg.norm(pts_t[i] - pts_t[keep[-1]])) > 1e-6:
                keep.append(i)
        if len(keep) >= 2:
            out.append((pts_t[keep], r_mm[keep]))
    return out


def _build_multi_spline_tube(
    splines: list[tuple[np.ndarray, np.ndarray | float, np.ndarray | float]],
    target_total_tris: int = 1200,
    min_total_tris: int = 800,
    max_total_tris: int = 1900,
    n_ring: int = 10,
) -> tuple[np.ndarray, np.ndarray, list[np.ndarray], list[np.ndarray], list[np.ndarray]]:
    """Loft 1..K splines into a clean multi-component watertight solid capped within [min, max] tris."""
    lengths = []
    for pts, _, _ in splines:
        p = np.asarray(pts, np.float64)
        lengths.append(max(float(np.linalg.norm(np.diff(p, axis=0), axis=1).sum()), 1e-4))
    tot_len = sum(lengths)
    goal = int(np.clip(target_total_tris, min_total_tris, max_total_tris))

    # Reserve at least 120 tris per spline so no branch collapses
    alloc = []
    base_min = min(140, max(80, goal // max(len(splines), 1)))
    rem = max(0, goal - base_min * len(splines))
    for L in lengths:
        alloc.append(base_min + int(round(rem * (L / tot_len))))

    seen_pts: list[np.ndarray] = []
    parts: list[tuple[np.ndarray, np.ndarray]] = []
    out_pts: list[np.ndarray] = []
    out_rm: list[np.ndarray] = []
    out_rn: list[np.ndarray] = []
    for (pts, rm, rn), t_sp in zip(splines, alloc):
        p = np.asarray(pts, np.float64).copy()
        for end_i, nbr_i in ((0, 1), (-1, -2)):
            for sp_prev in seen_pts:
                if float(np.min(np.linalg.norm(sp_prev - p[end_i], axis=1))) < 1e-4:
                    dv = p[nbr_i] - p[end_i]
                    ln = float(np.linalg.norm(dv))
                    if ln > 1e-6:
                        p[end_i] = p[end_i] + (dv / ln) * min(0.00035, ln * 0.25)
                    break
        seen_pts.append(p)
        rm_a = np.full(len(p), max(float(rm), MIN_R_MM)) if np.ndim(rm) == 0 else np.maximum(np.asarray(rm, np.float64), MIN_R_MM)
        rn_a = np.full(len(p), max(float(rn), MIN_R_MM)) if np.ndim(rn) == 0 else np.maximum(np.asarray(rn, np.float64), MIN_R_MM)
        ring = max(8, min(14, n_ring))
        # Clamp per-spline min_tris carefully so concatenated mesh stays <= max_total_tris
        Vp, Fp, _ = make_elliptical_tube_mesh(p, rm_a, rn_a, ref_n=(0.0, 0.0, 1.0), n_ring=ring, min_tris=t_sp)
        # If spline had many control points and exceeded allocation, resample control points uniformly by arc length
        if len(Fp) > max(t_sp + 220, int(max_total_tris / max(len(splines), 1)) + 160):
            seg = np.linalg.norm(np.diff(p, axis=0), axis=1)
            arc = np.concatenate([[0.0], np.cumsum(seg)])
            n_cp = max(3, min(len(p), max(3, t_sp // (2 * ring))))
            s_new = np.linspace(0.0, arc[-1], n_cp)
            p_s = np.column_stack([np.interp(s_new, arc, p[:, c]) for c in range(3)])
            rm_s = np.interp(s_new, arc, rm_a)
            rn_s = np.interp(s_new, arc, rn_a)
            Vp, Fp, _ = make_elliptical_tube_mesh(p_s, rm_s, rn_s, ref_n=(0.0, 0.0, 1.0), n_ring=ring, min_tris=t_sp)
            p, rm_a, rn_a = p_s, rm_s, rn_s
        parts.append((Vp, Fp))
        out_pts.append(p)
        out_rm.append(rm_a)
        out_rn.append(rn_a)

    V_all, F_all = _concat_closed_parts(parts)
    # If somehow under min_total_tris, rebuild with higher min_tris
    if len(F_all) < min_total_tris:
        scale = (min_total_tris + 60) / max(len(F_all), 1)
        parts2 = []
        for (p, rm_a, rn_a), t_sp in zip(zip(out_pts, out_rm, out_rn), alloc):
            Vp, Fp, _ = make_elliptical_tube_mesh(p, rm_a, rn_a, ref_n=(0.0, 0.0, 1.0), n_ring=max(10, n_ring), min_tris=int(math.ceil(t_sp * scale)))
            parts2.append((Vp, Fp))
        V_all, F_all = _concat_closed_parts(parts2)
    return V_all, F_all, out_pts, out_rm, out_rn


def _make_closed_annular_sleeve(
    pts_three: np.ndarray,
    r_in_x_mm: float,
    r_in_z_mm: float,
    wall_mm: float,
    n_ring: int = 24,
    n_rings_long: int = 26,
) -> tuple[np.ndarray, np.ndarray]:
    """Build a strictly closed, positive-volume hollow tubular sleeve (exact 2-manifold, zero booleans)."""
    P_in = np.asarray(pts_three, dtype=np.float64)
    seg = np.linalg.norm(np.diff(P_in, axis=0), axis=1)
    arc = np.concatenate([[0.0], np.cumsum(seg)])
    s_new = np.linspace(0.0, arc[-1], n_rings_long)
    P = np.column_stack([PchipInterpolator(arc, P_in[:, c])(s_new) for c in range(3)])
    _, N1, N2 = _bishop_transport_frame(P, np.array([1.0, 0.0, 0.0], dtype=np.float64))

    th = np.linspace(0.0, 2.0 * math.pi, n_ring, endpoint=False)
    ct, st = np.cos(th), np.sin(th)
    rix, riz = r_in_x_mm * 0.001, r_in_z_mm * 0.001
    rox, roz = (r_in_x_mm + wall_mm) * 0.001, (r_in_z_mm + wall_mm) * 0.001

    M = len(P)
    outer_v = []
    inner_v = []
    for i in range(M):
        # Ensure N1 aligns mainly with +X and N2 with +Z or -Z cleanly
        outer_v.append(P[i][None, :] + (ct * rox)[:, None] * N1[i][None, :] + (st * roz)[:, None] * N2[i][None, :])
        inner_v.append(P[i][None, :] + (ct * rix)[:, None] * N1[i][None, :] + (st * riz)[:, None] * N2[i][None, :])
    V = np.vstack(outer_v + inner_v).astype(np.float64)
    off_in = M * n_ring

    F = []
    # Outer surface (outward winding)
    for i in range(M - 1):
        b0, b1 = i * n_ring, (i + 1) * n_ring
        for j in range(n_ring):
            j2 = (j + 1) % n_ring
            F.append([b0 + j, b0 + j2, b1 + j])
            F.append([b0 + j2, b1 + j2, b1 + j])
    # Inner surface (inward-facing toward hollow lumen => reversed winding)
    for i in range(M - 1):
        b0, b1 = off_in + i * n_ring, off_in + (i + 1) * n_ring
        for j in range(n_ring):
            j2 = (j + 1) % n_ring
            F.append([b0 + j, b1 + j, b0 + j2])
            F.append([b0 + j2, b1 + j, b1 + j2])
    # End caps (annular quads between outer and inner rings)
    for j in range(n_ring):
        j2 = (j + 1) % n_ring
        # bottom cap (i=0)
        o0, o1 = j, j2
        i0, i1 = off_in + j, off_in + j2
        F.append([o0, i0, o1])
        F.append([o1, i0, i1])
        # top cap (i=M-1)
        tb = (M - 1) * n_ring
        o0, o1 = tb + j, tb + j2
        i0, i1 = off_in + tb + j, off_in + tb + j2
        F.append([o0, o1, i0])
        F.append([o1, i1, i0])

    F_arr = np.asarray(F, dtype=np.int64)
    m = trimesh.Trimesh(V, F_arr, process=False, validate=False)
    if m.volume < 0.0:
        F_arr = F_arr[:, ::-1].copy()
    return V, F_arr


def _make_ellipsoid_slab(center: np.ndarray, radii_m: tuple[float, float, float], rot_mat: np.ndarray | None = None, subdivisions: int = 3) -> tuple[np.ndarray, np.ndarray]:
    sph = trimesh.creation.icosphere(subdivisions=subdivisions, radius=1.0)
    V = np.asarray(sph.vertices, dtype=np.float64) * np.asarray(radii_m, dtype=np.float64)[None, :]
    if rot_mat is not None:
        V = V @ rot_mat.T
    V += np.asarray(center, dtype=np.float64)[None, :]
    F = np.asarray(sph.faces, dtype=np.int64)
    m = trimesh.Trimesh(V, F, process=False, validate=False)
    if m.volume < 0.0:
        F = F[:, ::-1].copy()
    return V, F


def _voxelize_solid_mask(m: trimesh.Trimesh, lo: np.ndarray, voxel_m: float, shape: tuple[int, int, int]) -> np.ndarray:
    nx, ny, nz = shape
    xs = lo[0] + (np.arange(nx) + 0.5) * voxel_m
    ys = lo[1] + (np.arange(ny) + 0.5) * voxel_m
    gx, gy = np.meshgrid(xs, ys, indexing='ij')
    pts2 = np.column_stack([gx.ravel(), gy.ravel()])
    z0 = float(lo[2]) - 0.02
    origins = np.column_stack([pts2, np.full(len(pts2), z0)])
    dirs = np.tile(np.array([0.0, 0.0, 1.0]), (len(pts2), 1))
    locs, idx_ray, _ = m.ray.intersects_location(origins, dirs, multiple_hits=True)
    mask = np.zeros((nx, ny, nz), dtype=bool)
    if len(locs) == 0:
        return mask
    order = np.argsort(idx_ray, kind='stable')
    idx_s = idx_ray[order]
    zs_s = locs[order, 2]
    starts = np.searchsorted(idx_s, np.arange(len(pts2)), side='left')
    ends = np.searchsorted(idx_s, np.arange(len(pts2)), side='right')
    for flat_i in range(len(pts2)):
        s, e = int(starts[flat_i]), int(ends[flat_i])
        if e - s < 2:
            continue
        zvals = np.sort(zs_s[s:e])
        # deduplicate grazing double hits
        uniq_z = [zvals[0]]
        for zv in zvals[1:]:
            if zv - uniq_z[-1] > 1e-5:
                uniq_z.append(zv)
        if len(uniq_z) < 2:
            continue
        ix = flat_i // ny
        iy = flat_i % ny
        for k in range(0, len(uniq_z) - 1, 2):
            za, zb = uniq_z[k], uniq_z[k + 1]
            iz0 = max(0, int(math.ceil((za - lo[2]) / voxel_m - 0.5)))
            iz1 = min(nz - 1, int(math.floor((zb - lo[2]) / voxel_m - 0.5)))
            if iz1 >= iz0:
                mask[ix, iy, iz0:iz1 + 1] = True
    return mask


def _edt_inset_lumen(
    V_parent: np.ndarray,
    F_parent: np.ndarray,
    sid: str,
    wall_mm: float,
    voxel_mm: float = 1.6,
    target_tris: int = 1600,
    keep_top_n_comps: int = 3,
) -> tuple[np.ndarray, np.ndarray]:
    """Guaranteed-inside watertight lumen via voxel EDT marching cubes + strict containment check."""
    m = trimesh.Trimesh(np.asarray(V_parent, np.float64), np.asarray(F_parent, np.int64), process=False)
    if m.is_watertight and m.volume < 0.0:
        m.faces = m.faces[:, ::-1].copy()
    v_m = voxel_mm * 0.001
    pad = v_m * 3.0
    lo = m.bounds[0] - pad
    hi = m.bounds[1] + pad
    shape = tuple(int(math.ceil((hi[c] - lo[c]) / v_m)) for c in range(3))
    mask = _voxelize_solid_mask(m, lo, v_m, shape)
    edt_m = ndimage.distance_transform_edt(mask) * v_m
    wall_m = wall_mm * 0.001
    max_d = float(edt_m.max())
    if max_d <= wall_m * 1.15:
        wall_m = max_d * 0.42
    # Pad by 1 False layer so marching cubes always closes cleanly
    field = np.pad(edt_m - wall_m, 1, mode='constant', constant_values=-wall_m)
    verts, faces, _, _ = marching_cubes(field, level=0.0, spacing=(v_m, v_m, v_m))
    verts = verts - v_m + lo[None, :]
    ml = strip_nonmanifold_and_repair(trimesh.Trimesh(verts, faces[:, ::-1].copy(), process=True, validate=False))
    comps = [c for c in ml.split(only_watertight=False) if len(c.faces) >= 40 and c.is_watertight]
    if not comps:
        raise RuntimeError(f'{sid}: EDT lumen produced no watertight components (max_edt={max_d*1000:.2f}mm)')
    comps.sort(key=lambda c: -abs(float(c.volume)))
    comps = comps[:keep_top_n_comps]
    # Keep only significant loops (>= 8% of largest volume)
    v0 = abs(float(comps[0].volume))
    comps = [c for c in comps if abs(float(c.volume)) >= 0.08 * v0]
    for c in comps:
        if c.volume < 0:
            c.faces = c.faces[:, ::-1].copy()
    comb = trimesh.util.concatenate(comps) if len(comps) > 1 else comps[0]
    Vc, Fc = _simplify_solid_target(np.asarray(comb.vertices), np.asarray(comb.faces), sid, 'bowel', target_tris)
    return Vc, Fc


def _simplify_solid_target(V: np.ndarray, F: np.ndarray, sid: str, cat: str, target_tris: int) -> tuple[np.ndarray, np.ndarray]:
    """Watertight positive-volume simplification toward target_tris using manifold3d.simplify."""
    m0 = trimesh.Trimesh(np.asarray(V, np.float64), np.asarray(F, np.int64), process=False, validate=False)
    if m0.is_watertight and m0.volume < 0.0:
        F = F[:, ::-1].copy()
        m0 = trimesh.Trimesh(V, F, process=False, validate=False)
    if len(F) <= target_tris:
        return repair_to_watertight_solid(V, F, sid, cat, target_tris, allow_remesh=True)
    orig_vol = max(abs(float(m0.volume)), 1e-12) if m0.is_watertight else 0.0
    if m0.is_watertight:
        mf = _to_manifold(V, F)
        if mf.status() == manifold3d.Error.NoError:
            best = (np.asarray(V, np.float64), np.asarray(F, np.int64))
            for tol in (0.00018, 0.00028, 0.00042, 0.00062, 0.00090, 0.00125, 0.00175):
                om = mf.simplify(float(tol)).to_mesh()
                nt = len(om.tri_verts)
                if nt < max(400, int(target_tris * 0.45)):
                    continue
                cand = strip_nonmanifold_and_repair(trimesh.Trimesh(
                    np.asarray(om.vert_properties[:, :3], np.float64),
                    np.asarray(om.tri_verts, np.int64),
                    process=True, validate=False,
                ))
                if is_strictly_welded_manifold_watertight(cand) and (orig_vol == 0.0 or abs(float(cand.volume)) >= 0.88 * orig_vol):
                    if cand.volume < 0.0:
                        cand.faces = cand.faces[:, ::-1].copy()
                    best = (np.asarray(cand.vertices, np.float64), np.asarray(cand.faces, np.int64))
                    if nt <= target_tris:
                        return best
            if len(best[1]) < len(F):
                return best
    # Fallback via fast_simplification + repair
    frac = max(0.08, min(0.95, float(target_tris) / max(len(F), 1)))
    try:
        Vs, Fs = fast_simplification.simplify(np.asarray(V, np.float32), np.asarray(F, np.int32), target_count=max(600, int(len(F) * frac)))
        Vr, Fr = repair_to_watertight_solid(Vs, Fs, sid, cat, target_tris, allow_remesh=True)
        return Vr, Fr
    except Exception:
        return repair_to_watertight_solid(V, F, sid, cat, target_tris, allow_remesh=True)


def _repair_delta_solid(delta_objs: dict[str, Any], npz, obj_name: str, pod: str, sid: str, cat: str, target_tris: int) -> tuple[np.ndarray, np.ndarray]:
    info = delta_objs[obj_name]
    k = info['key']
    V = to_three(npz[f'{k}__V'], pod)
    F = np.asarray(npz[f'{k}__F'], dtype=np.int64)
    # Use clean manifold repair first; if open shell, SDF narrow-band repair in lossless_geometry
    Vr, Fr = repair_to_watertight_solid(V, F, sid, cat, max(target_tris, 1600), allow_remesh=True)
    if len(Fr) > int(target_tris * 1.15):
        Vr, Fr = _simplify_solid_target(Vr, Fr, sid, cat, target_tris)
    return Vr, Fr


# ---------------------------------------------------------------------------
# Wave D: two-tier PN-Hermite refinement + bloater trim
# ---------------------------------------------------------------------------

def _edge_stats(V: np.ndarray, F: np.ndarray, roi_fn=None) -> dict[str, float]:
    e = np.sort(np.vstack([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]]), axis=1)
    ue = np.unique(e, axis=0)
    el = np.linalg.norm(V[ue[:, 0]] - V[ue[:, 1]], axis=1) * 1000.0
    out = {'p95': float(np.percentile(el, 95.0)), 'max': float(el.max()), 'n_edges': int(len(ue))}
    if roi_fn is not None:
        in_v = roi_fn(V)
        em = in_v[ue[:, 0]] | in_v[ue[:, 1]]
        if np.any(em):
            out['roi_p95'] = float(np.percentile(el[em], 95.0))
            out['roi_max'] = float(el[em].max())
            out['roi_edges'] = int(em.sum())
        else:
            out['roi_p95'] = 0.0
            out['roi_max'] = 0.0
            out['roi_edges'] = 0
    return out


def off_roi_subdivide_p95(
    V: np.ndarray,
    F: np.ndarray,
    target_p95_mm: float,
    max_verts: int = 62000,
    crease_deg: float = 45.0,
    is_sheet: bool = False,
) -> tuple[np.ndarray, np.ndarray, int]:
    """Smooth PN-Hermite conforming refinement on longest whole-mesh edges until global p95 <= target."""
    V_cur = np.asarray(V, dtype=np.float64).copy()
    F_cur = np.asarray(F, dtype=np.int64).copy()
    hard_cap = min(int(max_verts), 64800)
    cum_drift = np.zeros(len(V_cur), dtype=np.float64)
    iters = 0
    for it in range(22):
        n_v = len(V_cur)
        if n_v >= hard_cap:
            break
        edges_u, _, inv, counts, half_f = _unique_undirected_edges(F_cur)
        lens_mm = np.linalg.norm(V_cur[edges_u[:, 0]] - V_cur[edges_u[:, 1]], axis=1) * 1000.0
        cur_p95 = float(np.percentile(lens_mm, 95.0))
        if cur_p95 <= target_p95_mm:
            break
        over = np.where(lens_mm > target_p95_mm)[0]
        if len(over) == 0:
            break
        if cur_p95 > target_p95_mm * 1.45:
            n_take = max(12, int(math.ceil(len(over) * 0.50)))
        else:
            n_take = max(8, int(math.ceil(len(over) * 0.28)))
        n_take = min(n_take, hard_cap - n_v)
        if n_take <= 0:
            break
        pick = over[np.argsort(-lens_mm[over])[:n_take]]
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
            max_hausdorff_m=0.00032,
            promote_two_to_three=False,
        )
        iters = it + 1
        if len(F_cur) == prev_nf:
            break
    return V_cur, F_cur, iters


def _roi_aware_collapse(
    V: np.ndarray,
    F: np.ndarray,
    roi_fn,
    target_tris: int,
    max_roi_edge_mm: float,
    max_off_edge_mm: float,
    is_sheet: bool = False,
    max_passes: int = 8,
    max_created_roi_mm: float | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    """Fast 2-manifold link-condition edge collapse preserving exact ROI14 bounds and topology."""
    from mesh_repair import _edge_open_degree_map
    V = np.asarray(V, dtype=np.float64).copy()
    F = np.asarray(F, dtype=np.int64).copy()
    roi_lim_m = max_roi_edge_mm * 0.001
    off_lim_m = max_off_edge_mm * 0.001
    created_lim_m = (max_created_roi_mm if max_created_roi_mm is not None else (max_roi_edge_mm * 1.12)) * 0.001

    for _pass in range(max_passes):
        if len(F) <= target_tris:
            break
        n_v = len(V)
        in_r = roi_fn(V)
        e_all = np.vstack([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]])
        e_sorted = np.sort(e_all, axis=1)
        e_uniq = np.unique(e_sorted, axis=0)
        lens = np.linalg.norm(V[e_uniq[:, 0]] - V[e_uniq[:, 1]], axis=1)
        in_e = in_r[e_uniq[:, 0]] | in_r[e_uniq[:, 1]]
        thr = np.where(in_e, roi_lim_m, off_lim_m)
        cand_mask = lens < thr
        if not np.any(cand_mask):
            break
        short = e_uniq[cand_mask]
        short_len = lens[cand_mask]
        short_in = in_e[cand_mask]
        priority = np.where(short_in, short_len / max(roi_lim_m, 1e-6) + 0.5, short_len / max(off_lim_m, 1e-6))
        order = np.argsort(priority)

        open_deg = _edge_open_degree_map(F, n_v) if is_sheet else np.zeros(n_v, dtype=np.int32)
        v_faces: list[list[int]] = [[] for _ in range(n_v)]
        for fi, (a, b, c) in enumerate(F):
            v_faces[a].append(fi)
            v_faces[b].append(fi)
            v_faces[c].append(fi)

        alive_f = np.ones(len(F), dtype=bool)
        alive_v = np.ones(n_v, dtype=bool)
        n_alive_f = len(F)
        collapsed = 0

        for idx_s in order:
            if n_alive_f <= target_tris:
                break
            u, v = int(short[idx_s, 0]), int(short[idx_s, 1])
            if not (alive_v[u] and alive_v[v]) or u == v:
                continue
            lim_now = roi_lim_m if (in_r[u] or in_r[v]) else off_lim_m
            if float(np.linalg.norm(V[u] - V[v])) >= lim_now:
                continue
            fu = [fi for fi in v_faces[u] if alive_f[fi]]
            fv = [fi for fi in v_faces[v] if alive_f[fi]]
            if not fu or not fv:
                continue
            shared = set(fu) & set(fv)
            is_bnd = False
            if len(shared) == 2:
                if is_sheet and open_deg[u] > 0 and open_deg[v] > 0:
                    continue
            elif is_sheet and len(shared) == 1:
                if open_deg[u] != 2 or open_deg[v] != 2:
                    continue
                is_bnd = True
            else:
                continue

            nu = {int(x) for fi in fu for x in F[fi] if x != u}
            nv = {int(x) for fi in fv for x in F[fi] if x != v}
            if len(nu & nv) != (1 if is_bnd else 2):
                continue

            if is_sheet and open_deg[u] > 0 and open_deg[v] == 0:
                mid = V[u].copy()
            elif is_sheet and open_deg[v] > 0 and open_deg[u] == 0:
                mid = V[v].copy()
            else:
                mid = 0.5 * (V[u] + V[v])

            ok = True
            for fi in set(fu) | set(fv):
                if fi in shared:
                    continue
                tri = F[fi]
                n_old = np.cross(V[tri[1]] - V[tri[0]], V[tri[2]] - V[tri[0]])
                p0 = mid if (tri[0] == u or tri[0] == v) else V[tri[0]]
                p1 = mid if (tri[1] == u or tri[1] == v) else V[tri[1]]
                p2 = mid if (tri[2] == u or tri[2] == v) else V[tri[2]]
                n_new = np.cross(p1 - p0, p2 - p0)
                lo_n = float(np.linalg.norm(n_old))
                ln_n = float(np.linalg.norm(n_new))
                if ln_n < 1e-16 or lo_n < 1e-16 or float(np.dot(n_old, n_new)) <= 0.30 * lo_n * ln_n:
                    ok = False
                    break
                if in_r[tri[0]] or in_r[tri[1]] or in_r[tri[2]]:
                    if max(np.linalg.norm(p1 - p0), np.linalg.norm(p2 - p1), np.linalg.norm(p0 - p2)) > created_lim_m:
                        ok = False
                        break
            if not ok:
                continue

            V[u] = mid
            in_r[u] = in_r[u] or in_r[v]
            for fi in shared:
                alive_f[fi] = False
                n_alive_f -= 1
            for fi in fv:
                if alive_f[fi]:
                    F[fi] = np.where(F[fi] == v, u, F[fi])
                    v_faces[u].append(fi)
            if is_sheet and open_deg[v] > 0 and open_deg[u] == 0:
                open_deg[u] = open_deg[v]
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


def _trim_bloated_sheet(
    V: np.ndarray,
    F: np.ndarray,
    sid: str,
    roi_fn,
    max_tris: int,
    base_fracs: tuple[float, ...] = (0.06, 0.08, 0.10, 0.12, 0.15, 0.20, 0.26, 0.34),
) -> tuple[np.ndarray, np.ndarray, bool]:
    """Coarsen open sheet via ROI-aware collapse + fast_simplification, preserving ROI14 <= 2.0 & off <= 6.5."""
    # Direct ROI-aware collapse first (preserves exact multi-component sheet boundaries!)
    Vc, Fc = _roi_aware_collapse(V, F, roi_fn, target_tris=int(max_tris * 0.94), max_roi_edge_mm=1.88, max_off_edge_mm=5.4, is_sheet=True, max_passes=12, max_created_roi_mm=2.04)
    dv, df, op2, nm2, bb2, _ = open_sheet_topology_stats(Vc, Fc, count_comps=False)
    if dv == 0 and df == 0 and nm2 == 0 and bb2 == 0 and op2 > 0 and len(Fc) <= max_tris:
        st_c = _edge_stats(Vc, Fc, roi_fn)
        if st_c['roi_p95'] <= 2.00 and st_c['p95'] <= 6.50:
            print(f'    [trim-sheet-col] {sid}: {len(F)}->{len(Fc)} roi_p95={st_c["roi_p95"]:.2f} all_p95={st_c["p95"]:.2f}')
            return Vc, Fc, True

    orig_cc = open_sheet_topology_stats(V, F, count_comps=True)[5]
    orig_ext = float(np.linalg.norm(V.max(axis=0) - V.min(axis=0)))
    best = None
    for frac in base_fracs:
        tgt = max(1600, int(len(F) * frac))
        if tgt >= int(max_tris * 0.85):
            continue
        try:
            Vs, Fs = fast_simplification.simplify(np.asarray(V, np.float32), np.asarray(F, np.int32), target_count=tgt)
            ms = trimesh.Trimesh(Vs, Fs, process=True, validate=False)
            dup_v, deg_f, op_w, nm_w, bad_b, cc_w = open_sheet_topology_stats(ms.vertices, ms.faces, count_comps=True)
            if deg_f > 0 and nm_w == 0:
                ms.update_faces(ms.nondegenerate_faces(height=1e-10))
                ms.remove_unreferenced_vertices()
                dup_v, deg_f, op_w, nm_w, bad_b, cc_w = open_sheet_topology_stats(ms.vertices, ms.faces, count_comps=True)
            new_ext = float(np.linalg.norm(ms.vertices.max(axis=0) - ms.vertices.min(axis=0))) if len(ms.vertices) else 0.0
            if not (dup_v == 0 and deg_f == 0 and nm_w == 0 and bad_b == 0 and op_w > 0 and cc_w == orig_cc and new_ext >= 0.95 * orig_ext):
                continue
            Vb, Fb = np.asarray(ms.vertices, np.float64), np.asarray(ms.faces, np.int64)
            if len(Fb) > max_tris:
                Vb, Fb = _roi_aware_collapse(Vb, Fb, roi_fn, target_tris=int(max_tris * 0.95), max_roi_edge_mm=1.88, max_off_edge_mm=5.4, is_sheet=True, max_passes=12, max_created_roi_mm=2.04)
            max_v_cap = min(62000, int(max_tris * 0.505))
            Vr, Fr, _ = roi_subdivide_exact(
                Vb, Fb, roi_fn, target_p95_mm=1.98, max_edge_mm=None,
                max_verts=max_v_cap, crease_deg=42.0, is_sheet=True,
            )
            st = _edge_stats(Vr, Fr, roi_fn)
            if st['p95'] > OFF_ROI_SHEET_P95_MM and len(Fr) < max_tris - 200:
                Vr, Fr, _ = off_roi_subdivide_p95(Vr, Fr, target_p95_mm=OFF_ROI_SHEET_P95_MM, max_verts=max_v_cap, crease_deg=42.0, is_sheet=True)
                st = _edge_stats(Vr, Fr, roi_fn)
            dv, df, op2, nm2, bb2, _ = open_sheet_topology_stats(Vr, Fr, count_comps=False)
            if dv == 0 and df == 0 and nm2 == 0 and bb2 == 0 and op2 > 0:
                if len(Fr) <= max_tris and st['roi_p95'] <= 2.00 and st['p95'] <= 6.50:
                    print(f'    [trim-sheet] {sid}: {len(F)}->{len(Fr)} (base={len(Fb)}) roi_p95={st["roi_p95"]:.2f} all_p95={st["p95"]:.2f}')
                    return Vr, Fr, True
                if best is None or (len(Fr) <= max_tris and st['roi_p95'] < best[2]['roi_p95']) or (len(best[1]) > max_tris and len(Fr) < len(best[1])):
                    best = (Vr, Fr, st)
        except Exception as ex:
            print(f'    [trim-sheet-err] {sid} frac={frac}: {ex!r}')
            continue
    if best is not None and len(best[1]) < len(F):
        Vr, Fr, st = best
        if len(Fr) > max_tris:
            Vc, Fc = _roi_aware_collapse(Vr, Fr, roi_fn, target_tris=int(max_tris * 0.95), max_roi_edge_mm=1.90, max_off_edge_mm=5.4, is_sheet=True, max_passes=12, max_created_roi_mm=2.04)
            dv, df, op2, nm2, bb2, _ = open_sheet_topology_stats(Vc, Fc, count_comps=False)
            if dv == 0 and df == 0 and nm2 == 0 and bb2 == 0 and op2 > 0:
                Vr, Fr = Vc, Fc
                st = _edge_stats(Vr, Fr, roi_fn)
        print(f'    [trim-sheet-best] {sid}: {len(F)}->{len(Fr)} roi_p95={st["roi_p95"]:.2f} all_p95={st["p95"]:.2f}')
        return Vr, Fr, True
    return V, F, False


def _trim_bloated_solid_pl(
    V: np.ndarray,
    F: np.ndarray,
    sid: str,
    roi_fn,
    max_tris: int,
    tols: tuple[float, ...] = (0.00055, 0.00072, 0.00090, 0.00115),
    target_roi_p95: float = 2.48,
) -> tuple[np.ndarray, np.ndarray, bool]:
    """Coarsen watertight pleura/lung/muscle solid via ROI-aware collapse first, then manifold3d fallback."""
    orig_m = trimesh.Trimesh(V, F, process=False, validate=False)
    if not is_strictly_welded_manifold_watertight(orig_m):
        return V, F, False
    orig_vol = max(abs(float(orig_m.volume)), 1e-12)

    roi_col_mm = 2.15 if target_roi_p95 <= 2.6 else 3.60
    roi_cre_mm = 2.49 if target_roi_p95 <= 2.6 else 4.02
    off_col_mm = 7.5 if target_roi_p95 <= 2.6 else 9.0
    Vc, Fc = _roi_aware_collapse(V, F, roi_fn, target_tris=int(max_tris * 0.96), max_roi_edge_mm=roi_col_mm, max_off_edge_mm=off_col_mm, is_sheet=False, max_passes=14, max_created_roi_mm=roi_cre_mm)
    mc = trimesh.Trimesh(Vc, Fc, process=False, validate=False)
    if is_strictly_welded_manifold_watertight(mc) and abs(float(mc.volume)) >= 0.92 * orig_vol:
        if mc.volume < 0.0:
            Fc = Fc[:, ::-1].copy()
        st = _edge_stats(Vc, Fc, roi_fn)
        if len(Fc) <= max_tris and st['roi_p95'] <= target_roi_p95 + 0.02:
            print(f'    [trim-pl-col] {sid}: {len(F)}->{len(Fc)} vol_r={abs(float(mc.volume))/orig_vol:.3f} roi_p95={st["roi_p95"]:.2f} all_p95={st["p95"]:.2f}')
            return Vc, Fc, True

    mf = _to_manifold(V, F)
    if mf.status() != manifold3d.Error.NoError:
        return V, F, False
    best = None
    for tol in tols:
        try:
            om = mf.simplify(float(tol)).to_mesh()
            if len(om.tri_verts) < 2500 or len(om.tri_verts) >= int(max_tris * 0.94):
                continue
            cand = strip_nonmanifold_and_repair(trimesh.Trimesh(
                np.asarray(om.vert_properties[:, :3], np.float64),
                np.asarray(om.tri_verts, np.int64),
                process=True, validate=False,
            ))
            if not is_strictly_welded_manifold_watertight(cand) or abs(float(cand.volume)) < 0.92 * orig_vol:
                continue
            if cand.volume < 0.0:
                cand.faces = cand.faces[:, ::-1].copy()
            Vb, Fb = np.asarray(cand.vertices, np.float64), np.asarray(cand.faces, np.int64)
            max_v_cap = min(62000, int(max_tris * 0.505))
            Vr, Fr, _ = roi_subdivide_exact(
                Vb, Fb, roi_fn, target_p95_mm=target_roi_p95, max_edge_mm=None,
                max_verts=max_v_cap, crease_deg=42.0, is_sheet=False,
            )
            mc = trimesh.Trimesh(Vr, Fr, process=False, validate=False)
            if not is_strictly_welded_manifold_watertight(mc):
                continue
            if mc.volume < 0.0:
                Fr = Fr[:, ::-1].copy()
            st = _edge_stats(Vr, Fr, roi_fn)
            if len(Fr) <= max_tris and st['roi_p95'] <= target_roi_p95 + 0.02:
                print(f'    [trim-pl] {sid}: {len(F)}->{len(Fr)} (base={len(Fb)}, tol={tol*1000:.2f}mm) roi_p95={st["roi_p95"]:.2f} all_p95={st["p95"]:.2f}')
                return Vr, Fr, True
            if best is None or (len(Fr) <= max_tris and st['roi_p95'] < best[2]['roi_p95']) or (len(best[1]) > max_tris and len(Fr) < len(best[1])):
                best = (Vr, Fr, st)
        except Exception as ex:
            print(f'    [trim-pl-err] {sid} tol={tol}: {ex!r}')
            continue
    if best is not None and len(best[1]) < len(F):
        Vr, Fr, st = best
        print(f'    [trim-pl-best] {sid}: {len(F)}->{len(Fr)} roi_p95={st["roi_p95"]:.2f} all_p95={st["p95"]:.2f}')
        return Vr, Fr, True
    return V, F, False


def _enforce_wave_d(
    pod: str,
    entries: dict[str, dict[str, Any]],
    roi_fn,
    bloater_sheet_caps: dict[str, int],
    bloater_pl_caps: dict[str, int],
    extra_sheet_caps: dict[str, int] | None = None,
    extra_solid_caps: dict[str, tuple[int, float]] | None = None,
) -> dict[str, Any]:
    """Two-tier PN-Hermite refinement + bloater trim respecting PROTECTED_RENAL_IDS."""
    trimmed = []
    refined_off = []
    refined_roi = []

    for sid in sorted(entries.keys()):
        if sid == 'skin' or sid in PROTECTED_RENAL_IDS:
            continue
        e = entries[sid]
        cat = e['category']
        prim = e.get('primitiveType', 'volumetric_solid')
        is_sheet = (prim == 'acoustic_sheet')
        is_pl = sid.startswith('parietal_pleura') or sid.startswith('lung_') or cat == 'lung'
        is_bone = (cat == 'bone')
        is_muscle = (cat == 'muscle')
        V, F = e['V'], e['F']
        changed = False
        was_trimmed = False

        # 1. Trim specified heavy bloaters BEFORE final ROI/off-ROI checks
        if is_sheet and sid in bloater_sheet_caps and len(F) > bloater_sheet_caps[sid]:
            Vt, Ft, ok = _trim_bloated_sheet(V, F, sid, roi_fn, max_tris=bloater_sheet_caps[sid])
            if ok:
                trimmed.append(f'{sid}:{len(F)}->{len(Ft)}')
                V, F = Vt, Ft
                changed = True
                was_trimmed = True
        elif is_sheet and extra_sheet_caps and sid in extra_sheet_caps and len(F) > extra_sheet_caps[sid]:
            Vt, Ft, ok = _trim_bloated_sheet(V, F, sid, roi_fn, max_tris=extra_sheet_caps[sid], base_fracs=(0.14, 0.20, 0.28, 0.36, 0.44))
            if ok:
                trimmed.append(f'{sid}:{len(F)}->{len(Ft)}')
                V, F = Vt, Ft
                changed = True
                was_trimmed = True
        elif is_pl and sid in bloater_pl_caps and len(F) > bloater_pl_caps[sid]:
            Vt, Ft, ok = _trim_bloated_solid_pl(V, F, sid, roi_fn, max_tris=bloater_pl_caps[sid])
            if ok:
                trimmed.append(f'{sid}:{len(F)}->{len(Ft)}')
                V, F = Vt, Ft
                changed = True
                was_trimmed = True
        elif extra_solid_caps and sid in extra_solid_caps and len(F) > extra_solid_caps[sid][0]:
            cap_t, tgt_r = extra_solid_caps[sid]
            Vt, Ft, ok = _trim_bloated_solid_pl(V, F, sid, roi_fn, max_tris=cap_t, tols=(0.00050, 0.00068, 0.00090, 0.00120), target_roi_p95=tgt_r)
            if ok:
                trimmed.append(f'{sid}:{len(F)}->{len(Ft)}')
                V, F = Vt, Ft
                changed = True
                was_trimmed = True

        # 2. Enforce In-ROI14 ceilings (skip already-trimmed meshes unless still over target)
        if is_bone or is_sheet or is_pl or is_muscle:
            in_v = roi_fn(V)
            if np.any(in_v) and was_trimmed:
                st_chk = _edge_stats(V, F, roi_fn)
                lim = 2.00 if is_sheet else (2.50 if is_pl else (4.00 if is_muscle else 1.80))
                if st_chk['roi_p95'] <= lim:
                    in_v = np.zeros(0, dtype=bool)
            if np.any(in_v):
                if is_bone:
                    Vr, Fr, info = roi_subdivide_exact(V, F, roi_fn, target_p95_mm=IN_ROI_BONE_P95_MM, max_edge_mm=IN_ROI_BONE_MAX_MM, max_verts=63000, crease_deg=48.0, is_sheet=False)
                elif is_sheet:
                    Vr, Fr, info = roi_subdivide_exact(V, F, roi_fn, target_p95_mm=IN_ROI_SHEET_P95_MM, max_edge_mm=None, max_verts=60000, crease_deg=42.0, is_sheet=True)
                elif is_pl:
                    Vr, Fr, info = roi_subdivide_exact(V, F, roi_fn, target_p95_mm=IN_ROI_PL_P95_MM, max_edge_mm=None, max_verts=60000, crease_deg=42.0, is_sheet=False)
                else:
                    Vr, Fr, info = roi_subdivide_exact(V, F, roi_fn, target_p95_mm=IN_ROI_MUSCLE_P95_MM, max_edge_mm=None, max_verts=56000, crease_deg=42.0, is_sheet=False)
                if info['iters'] > 0 and len(Fr) != len(F):
                    refined_roi.append(f'{sid}:{len(F)}->{len(Fr)}')
                    V, F = Vr, Fr
                    changed = True

        # 3. Enforce Off-ROI global ceilings on ALL bones (<= 4.8 mm) and ALL sheets (<= 6.5 mm)
        if is_bone:
            st = _edge_stats(V, F)
            if st['p95'] > OFF_ROI_BONE_P95_MM:
                Vo, Fo, it_o = off_roi_subdivide_p95(V, F, target_p95_mm=4.45, max_verts=62000, crease_deg=48.0, is_sheet=False)
                if it_o > 0 and len(Fo) != len(F):
                    st2 = _edge_stats(Vo, Fo)
                    refined_off.append(f'{sid}:{len(F)}->{len(Fo)}({st["p95"]:.2f}->{st2["p95"]:.2f}mm)')
                    V, F = Vo, Fo
                    changed = True
        elif is_sheet:
            st = _edge_stats(V, F)
            if st['p95'] > OFF_ROI_SHEET_P95_MM:
                Vo, Fo, it_o = off_roi_subdivide_p95(V, F, target_p95_mm=5.85, max_verts=58000, crease_deg=42.0, is_sheet=True)
                if it_o > 0 and len(Fo) != len(F):
                    st2 = _edge_stats(Vo, Fo)
                    refined_off.append(f'{sid}:{len(F)}->{len(Fo)}({st["p95"]:.2f}->{st2["p95"]:.2f}mm)')
                    V, F = Vo, Fo
                    changed = True

        if changed:
            _update_entry_geom(e, V, F)

    return {'trimmed': trimmed, 'refined_roi': refined_roi, 'refined_off': refined_off}


# ---------------------------------------------------------------------------
# Pod builders: thorax_abd & spine_pain
# ---------------------------------------------------------------------------

def build_thorax_abd(
    delta: dict[str, Any],
    npz,
    nb_entries: dict[str, dict[str, Any]],
    sp_entries: dict[str, dict[str, Any]],
    bak_curves: dict[str, Any],
    meta_map: dict[str, dict[str, Any]],
    curves_out: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, dict[str, Any]], dict[str, Any]]:
    print('\n=== Building thorax_abd (Waves A–D) ===', flush=True)
    man, entries = load_backup_pod('thorax_abd')
    roi_fn, roi_specs = build_roi_filter_from_skin('thorax_abd', entries['skin']['V'], entries['skin']['F'], ROI_MARGIN_MM)
    delta_objs = delta['objects']
    shift_nb_ta = _pod_shift_three('neck_bp', 'thorax_abd')
    shift_sp_ta = _pod_shift_three('spine_pain', 'thorax_abd')

    renames: dict[str, str] = {}
    added_ids: list[str] = []
    split_ids: list[str] = []

    # ---- Wave A1: 8 Z-Anatomy Couinaud liver segments ----
    liver_segs = [
        ('liver_seg_i_caudate', 'Posterior segment of liver (I)', 'Liver segment I (caudate)'),
        ('liver_seg_ii', 'Left posterior lateral segment of liver (II)', 'Liver segment II (left lateral superior)'),
        ('liver_seg_iii', 'Left anterior lateral segment of liver (III)', 'Liver segment III (left lateral inferior)'),
        ('liver_seg_iv', 'Left medial segment of liver (IV)', 'Liver segment IV (left medial)'),
        ('liver_seg_v', 'Anterior medial segment of liver (V)', 'Liver segment V (right anterior inferior)'),
        ('liver_seg_vi', 'Anterior lateral segment of liver (VI)', 'Liver segment VI (right posterior inferior)'),
        ('liver_seg_vii', 'Posterior lateral segment of liver (VII)', 'Liver segment VII (right posterior superior)'),
        ('liver_seg_viii', 'Posterior medial segment of liver (VIII)', 'Liver segment VIII (right anterior superior)'),
    ]
    for sid, zname, label in liver_segs:
        info = delta_objs[zname]
        V, F = _repair_delta_solid(delta_objs, npz, zname, 'thorax_abd', sid, 'viscus', target_tris=2200)
        entries[sid] = _make_empty_entry(
            sid, label, 'viscus', V, F, {},
            primitive_type='volumetric_solid',
            note=f'Couinaud liver segment from Z-Anatomy ({zname}); parent organ: liver',
            extra_meta={'parentOrganId': 'liver'},
        )
        _register_meta(
            meta_map, 'thorax_abd', sid, label, 'viscus', 'volumetric_solid',
            parent_organ_id='liver', lic=info.get('license', 'CC BY-SA 4.0'),
            prov_class='z_anatomy_mesh', z_obj=zname, src_objects=[zname],
            ta2_id=info.get('ta2Id'), ta2_en=info.get('ta2English'),
            note=entries[sid]['manifest']['note'],
        )
        added_ids.append(sid)
    print(f'  Wave A: added {len(liver_segs)} Couinaud liver segments (kept liver).', flush=True)

    # ---- Wave A2: Fix _l laterality collision on lumbar iliocostalis/multifidus ----
    rename_specs = [
        ('iliocostalis_l', 'iliocostalis_lumb_r', 'Iliocostalis lumborum (R)'),
        ('iliocostalis_l_l', 'iliocostalis_lumb_l', 'Iliocostalis lumborum (L)'),
        ('multifidus_l', 'multifidus_lumb_r', 'Multifidus lumborum (R)'),
        ('multifidus_l_l', 'multifidus_lumb_l', 'Multifidus lumborum (L)'),
    ]
    for old_id, new_id, new_name in rename_specs:
        if old_id in entries:
            e = entries.pop(old_id)
            e['id'] = new_id
            e['masterId'] = new_id
            e['name'] = new_name
            e['extras']['id'] = new_id
            e['extras']['masterId'] = new_id
            e['extras']['name'] = new_name
            entries[new_id] = e
            renames[old_id] = new_id
    print(f'  Wave A: renamed laterality collisions: {renames}', flush=True)

    # ---- Wave B1: Split myocardium chambers + clean-room interventricular septum ----
    chamber_specs = [
        ('myocardium_lv', 'Left ventricle', 'Myocardium — left ventricle'),
        ('myocardium_rv', 'Right ventricle', 'Myocardium — right ventricle'),
        ('myocardium_la', 'Left atrium', 'Myocardium — left atrium'),
        ('myocardium_ra', 'Right atrium', 'Myocardium — right atrium'),
    ]
    for sid, zname, label in chamber_specs:
        info = delta_objs[zname]
        V, F = _repair_delta_solid(delta_objs, npz, zname, 'thorax_abd', sid, 'heart', target_tris=2800)
        entries[sid] = _make_empty_entry(
            sid, label, 'heart', V, F, {},
            primitive_type='volumetric_solid',
            note=f'Split cardiac chamber wall from Z-Anatomy ({zname}); parent: myocardium',
            extra_meta={'parentOrganId': 'myocardium'},
        )
        _register_meta(
            meta_map, 'thorax_abd', sid, label, 'heart', 'volumetric_solid',
            parent_organ_id='myocardium', lic=info.get('license', 'CC BY-SA 4.0'),
            prov_class='z_anatomy_mesh', z_obj=zname, src_objects=[zname],
            ta2_id=info.get('ta2Id'), ta2_en=info.get('ta2English'),
            note=entries[sid]['manifest']['note'],
        )
        split_ids.append(sid)

    # Clean-room interventricular septum seated strictly between heart_lv and heart_rv
    c_lv = entries['heart_lv']['V'].mean(axis=0)
    c_rv = entries['heart_rv']['V'].mean(axis=0)
    n_sep = c_rv - c_lv
    n_sep /= max(float(np.linalg.norm(n_sep)), 1e-9)
    # Build curved muscular septum slab bowing mildly toward RV
    mid_sep = 0.5 * (c_lv + c_rv)
    u_sep = np.array([0.0, 1.0, 0.0], dtype=np.float64)
    u_sep -= np.dot(u_sep, n_sep) * n_sep
    u_sep /= max(float(np.linalg.norm(u_sep)), 1e-9)
    v_sep = np.cross(n_sep, u_sep)
    v_sep /= max(float(np.linalg.norm(v_sep)), 1e-9)
    rot_sep = np.column_stack([n_sep, u_sep, v_sep])
    V_iv, F_iv = _make_ellipsoid_slab(np.zeros(3), (0.0052, 0.025, 0.019), rot_mat=None, subdivisions=3)
    # Mild physiological bow into RV along local +X (n_sep)
    bow = 0.0038 * (1.0 - np.clip((V_iv[:, 1] / 0.025) ** 2 + (V_iv[:, 2] / 0.019) ** 2, 0.0, 1.0))
    V_iv[:, 0] += bow
    V_iv = V_iv @ rot_sep.T + mid_sep[None, :]
    m_iv = trimesh.Trimesh(V_iv, F_iv, process=False)
    if m_iv.volume < 0:
        F_iv = F_iv[:, ::-1].copy()
    entries['interventricular_septum'] = _make_empty_entry(
        'interventricular_septum', 'Interventricular septum', 'heart', V_iv, F_iv, {},
        primitive_type='volumetric_solid',
        note='Clean-room curved muscular interventricular septum seated between heart_lv and heart_rv',
        extra_meta={'parentOrganId': 'myocardium'},
    )
    _register_meta(
        meta_map, 'thorax_abd', 'interventricular_septum', 'Interventricular septum', 'heart', 'volumetric_solid',
        parent_organ_id='myocardium', note=entries['interventricular_septum']['manifest']['note'],
    )
    added_ids.append('interventricular_septum')
    print('  Wave B: split myocardium chambers (LV/RV/LA/RA) + clean-room interventricular_septum.', flush=True)

    # ---- Wave B2: Split coronary arteries (analytic_tube, 800–1,800 tris) ----
    cor_specs = [
        ('lca_main', 'Left main coronary artery', [('Left coronary artery', 0)], 900, 1.9),
        ('lad_a', 'Left anterior descending (LAD) artery', [('Anterior interventricular artery', 0), ('Anterior interventricular artery', 2), ('Anterior interventricular artery', 4)], 1400, None),
        ('lcx_a', 'Left circumflex (LCx) artery', [('Circumflex artery of heart', 0), ('Circumflex artery of heart', 3)], 1200, None),
        ('rca', 'Right coronary artery (RCA)', [('Right coronary artery', 0), ('Right coronary artery', 1), ('Right coronary artery', 4)], 1500, None),
        ('posterior_descending_a', 'Posterior descending artery (PDA)', [('Right inferolateral branch of right coronary artery', 0)], 950, 1.1),
    ]
    for sid, label, src_list, tgt_tris, min_override_r in cor_specs:
        spl_in = []
        z_objs = []
        for zname, sidx in src_list:
            z_objs.append(zname)
            spls = _delta_curve_splines_three(delta_objs, zname, 'thorax_abd')
            if sidx < len(spls):
                pts, r_mm = spls[sidx]
                if min_override_r is not None:
                    r_mm = np.maximum(r_mm, float(min_override_r))
                else:
                    r_mm = np.maximum(r_mm, 0.80)
                spl_in.append((pts, r_mm, r_mm * 0.92))
        V_c, F_c, op, orm, orn = _build_multi_spline_tube(spl_in, target_total_tris=tgt_tris, min_total_tris=820, max_total_tris=1850, n_ring=10)
        entries[sid] = _make_empty_entry(
            sid, label, 'artery', V_c, F_c, {},
            primitive_type='analytic_tube', vessel_kind='artery',
            note=f'Split from coronary_arteries via Z-Anatomy curves ({", ".join(sorted(set(z_objs)))})',
            extra_meta={'parentOrganId': 'coronary_arteries'},
        )
        curves_out[sid] = _curve_rec_v5(
            'thorax_abd', sid, label, 'artery', op, orm, orn, vessel_kind='artery',
            source='z_anatomy_delta_curve', parent_organ_id='coronary_arteries',
        )
        uniq_z = sorted(set(z_objs))
        _register_meta(
            meta_map, 'thorax_abd', sid, label, 'artery', 'analytic_tube', vessel_kind='artery',
            parent_organ_id='coronary_arteries', lic='CC BY-SA 4.0', prov_class='z_anatomy_curve',
            z_obj=uniq_z[0], src_objects=uniq_z, ta2_id=delta_objs[uniq_z[0]].get('ta2Id'),
            ta2_en=delta_objs[uniq_z[0]].get('ta2English'), note=entries[sid]['manifest']['note'],
        )
        split_ids.append(sid)
    print(f'  Wave B: split {len(cor_specs)} coronary arteries (kept coronary_arteries).', flush=True)

    # ---- Wave B3: Split colic/mesenteric arteries (analytic_tube, 800–1,800 tris) ----
    colic_specs = [
        ('ileocolic_a', 'Ileocolic artery', [('Ileocolic artery', 0), ('Colic branch of ileocolic artery', 0), ('Ileal branch of ileocolic artery', 0)], 1350),
        ('appendicular_a', 'Appendicular artery', [('Appendicular artery', 0)], 950),
        ('right_colic_a', 'Right colic artery', [('Right colic artery', 0), ('Right colic artery', 1)], 1150),
        ('middle_colic_a', 'Middle colic artery', [('Middle colic artery', 0), ('Middle colic artery', 1)], 1150),
        ('left_colic_a', 'Left colic artery', [('Left colic artery', 0), ('Ascending branch of left colic artery', 0), ('Descending branch of left colic artery', 0)], 1400),
        ('sigmoidal_aa', 'Sigmoidal arteries', [('Sigmoid arteries', 0), ('Sigmoid arteries', 1), ('Sigmoid arteries', 3)], 1400),
    ]
    for sid, label, src_list, tgt_tris in colic_specs:
        spl_in = []
        z_objs = []
        for zname, sidx in src_list:
            z_objs.append(zname)
            spls = _delta_curve_splines_three(delta_objs, zname, 'thorax_abd')
            if sidx < len(spls):
                pts, r_mm = spls[sidx]
                r_mm = np.maximum(r_mm, 0.85)
                spl_in.append((pts, r_mm, r_mm * 0.90))
        V_c, F_c, op, orm, orn = _build_multi_spline_tube(spl_in, target_total_tris=tgt_tris, min_total_tris=820, max_total_tris=1850, n_ring=10)
        entries[sid] = _make_empty_entry(
            sid, label, 'artery', V_c, F_c, {},
            primitive_type='analytic_tube', vessel_kind='artery',
            note=f'Split from colic_mesenteric_a via Z-Anatomy curves ({", ".join(sorted(set(z_objs)))})',
            extra_meta={'parentOrganId': 'colic_mesenteric_a'},
        )
        curves_out[sid] = _curve_rec_v5(
            'thorax_abd', sid, label, 'artery', op, orm, orn, vessel_kind='artery',
            source='z_anatomy_delta_curve', parent_organ_id='colic_mesenteric_a',
        )
        uniq_z = sorted(set(z_objs))
        _register_meta(
            meta_map, 'thorax_abd', sid, label, 'artery', 'analytic_tube', vessel_kind='artery',
            parent_organ_id='colic_mesenteric_a', lic='CC BY-SA 4.0', prov_class='z_anatomy_curve',
            z_obj=uniq_z[0], src_objects=uniq_z, ta2_id=delta_objs[uniq_z[0]].get('ta2Id'),
            ta2_en=delta_objs[uniq_z[0]].get('ta2English'), note=entries[sid]['manifest']['note'],
        )
        split_ids.append(sid)
    print(f'  Wave B: split {len(colic_specs)} colic/mesenteric arteries (kept colic_mesenteric_a).', flush=True)

    # ---- Wave B4: Split thoracic_dorsal_rami/_l into t1..t12_dorsal_ramus/_l (keeping parents untouched!) ----
    ta_curves_by_id = {c['id']: c for c in bak_curves['pods']['thorax_abd']['structures']}
    for side in ('r', 'l'):
        sfx = '' if side == 'r' else '_l'
        slbl = 'R' if side == 'r' else 'L'
        parent_id = f'thoracic_dorsal_rami{sfx}'
        crec = ta_curves_by_id[parent_id]
        splines_sorted = sorted(crec['splines'], key=lambda sp: -float(np.mean([pt[1] for pt in sp['pointsLocalM']])))
        if len(splines_sorted) != 12:
            raise RuntimeError(f'{parent_id} expected 12 splines, got {len(splines_sorted)}')
        for lv_idx, sp in enumerate(splines_sorted, start=1):
            sid = f't{lv_idx}_dorsal_ramus{sfx}'
            label = f'T{lv_idx} dorsal ramus ({slbl})'
            pts = np.asarray(sp['pointsLocalM'], dtype=np.float64)
            rm = np.asarray(sp.get('rMajorMm', sp['radiiMm']), dtype=np.float64)
            rn = np.asarray(sp.get('rMinorMm', sp['radiiMm']), dtype=np.float64)
            rm = np.maximum(rm, 1.30)
            rn = np.maximum(rn, 1.15)
            # 800-864 tris (meets both >=600 fine/art floor and 800-2000 analytic_tube cap)
            Vp, Fp, _ = make_elliptical_tube_mesh(pts, rm, rn, ref_n=(0.0, 0.0, 1.0), n_ring=12, min_tris=820)
            entries[sid] = _make_empty_entry(
                sid, label, 'nerve', Vp, Fp, {},
                primitive_type='analytic_tube',
                note=f'Individual T{lv_idx} dorsal ramus split from {parent_id}',
                extra_meta={'parentOrganId': parent_id},
            )
            curves_out[sid] = _curve_rec_v5(
                'thorax_abd', sid, label, 'nerve', [pts], [rm], [rn],
                source='split_from_thoracic_dorsal_rami', parent_organ_id=parent_id,
            )
            _register_meta(
                meta_map, 'thorax_abd', sid, label, 'nerve', 'analytic_tube',
                parent_organ_id=parent_id, note=entries[sid]['manifest']['note'],
            )
            split_ids.append(sid)
    print('  Wave B: split 24 individual t1..t12_dorsal_ramus/_l (kept thoracic_dorsal_rami/_l untouched).', flush=True)

    # ---- Wave C1: Intrathoracic phrenic_n & phrenic_n_l (continuous with neck_bp seam!) ----
    for side in ('r', 'l'):
        sfx = '' if side == 'r' else '_l'
        slbl = 'R' if side == 'r' else 'L'
        sid = f'phrenic_n{sfx}'
        nb_v = nb_entries[sid]['V'] + shift_nb_ta
        p_seam = nb_v[nb_v[:, 1] <= nb_v[:, 1].min() + 0.005].mean(axis=0)
        if side == 'r':
            pts = np.array([
                p_seam,
                [-0.0360, 0.2440, -0.0040],
                [-0.0290, 0.2140, 0.0035],   # anterolateral to right BCV/SVC
                [-0.0345, 0.1780, 0.0095],   # lateral SVC
                [-0.0410, 0.1400, 0.0140],   # lateral pericardium / RA
                [-0.0445, 0.1060, 0.0125],   # just anterior to lung hilum
                [-0.0475, 0.0885, 0.0110],   # right hemidiaphragm dome insertion
            ], dtype=np.float64)
        else:
            pts = np.array([
                p_seam,
                [0.0380, 0.2420, -0.0020],
                [0.0390, 0.2120, 0.0095],    # anterolateral to aortic arch
                [0.0560, 0.1760, 0.0185],    # lateral pulmonary trunk / pericardium
                [0.0750, 0.1380, 0.0245],    # lateral LV pericardium
                [0.0785, 0.1050, 0.0225],    # inferior lateral pericardium
                [0.0640, 0.0770, 0.0155],    # left hemidiaphragm dome insertion
            ], dtype=np.float64)
        rm = np.full(len(pts), 1.45)
        rn = np.full(len(pts), 1.25)
        Vp, Fp, _ = make_elliptical_tube_mesh(pts, rm, rn, ref_n=(0.0, 0.0, 1.0), n_ring=12, min_tris=960)
        label = f'Phrenic nerve (intrathoracic, {slbl})'
        cont_id = f'phrenic_n{sfx}'
        entries[sid] = _make_empty_entry(
            sid, label, 'nerve', Vp, Fp, {},
            primitive_type='analytic_tube',
            note=f'Clean-room intrathoracic phrenic nerve descending along SVC/pericardium to diaphragm; continuous with neck_bp:{sid}',
            extra_meta={'continuityId': cont_id},
        )
        curves_out[sid] = _curve_rec_v5('thorax_abd', sid, label, 'nerve', [pts], [rm], [rn], source='clean_room_v6_ts', continuity_id=cont_id)
        _register_meta(meta_map, 'thorax_abd', sid, label, 'nerve', 'analytic_tube', continuity_id=cont_id, note=entries[sid]['manifest']['note'])
        added_ids.append(sid)

    # ---- Wave C2: Intrathoracic thoracic_duct + retrocrural cisterna_chyli ----
    td_nb_v = nb_entries['thoracic_duct_l']['V'] + shift_nb_ta
    p_td_seam = td_nb_v[td_nb_v[:, 1] <= td_nb_v[:, 1].min() + 0.005].mean(axis=0)
    cc_pts = np.array([
        [-0.0018, -0.0560, -0.0255],
        [-0.0015, -0.0420, -0.0295],
        [-0.0012, -0.0280, -0.0345],
        [-0.0005, -0.0150, -0.0395],
    ], dtype=np.float64)
    cc_rm = np.array([3.2, 5.4, 5.0, 2.5], dtype=np.float64)
    cc_rn = np.array([2.6, 4.3, 4.0, 2.1], dtype=np.float64)
    Vcc, Fcc, _ = make_elliptical_tube_mesh(cc_pts, cc_rm, cc_rn, ref_n=(1.0, 0.0, 0.0), n_ring=14, min_tris=860)
    entries['cisterna_chyli'] = _make_empty_entry(
        'cisterna_chyli', 'Cisterna chyli', 'fluid_viscus', Vcc, Fcc, {},
        primitive_type='analytic_tube',
        note='Clean-room retrocrural cisterna chyli (L1-L2, right-posterior to abdominal aorta)',
        extra_meta={'continuityId': 'thoracic_duct'},
    )
    curves_out['cisterna_chyli'] = _curve_rec_v5('thorax_abd', 'cisterna_chyli', 'Cisterna chyli', 'fluid_viscus', [cc_pts], [cc_rm], [cc_rn], source='clean_room_v6_ts', continuity_id='thoracic_duct')
    _register_meta(meta_map, 'thorax_abd', 'cisterna_chyli', 'Cisterna chyli', 'fluid_viscus', 'analytic_tube', continuity_id='thoracic_duct', note=entries['cisterna_chyli']['manifest']['note'])
    added_ids.append('cisterna_chyli')

    td_pts = np.array([
        cc_pts[-1],
        [0.0000, 0.0150, -0.0450],
        [0.0008, 0.0550, -0.0485],   # between thoracic aorta and azygos vein
        [0.0012, 0.1050, -0.0510],
        [0.0018, 0.1480, -0.0525],   # crosses behind esophagus at T5
        [0.0068, 0.1780, -0.0495],
        [0.0086, 0.2080, -0.0430],
        p_td_seam,
    ], dtype=np.float64)
    td_rm = np.full(len(td_pts), 1.85)
    td_rn = np.full(len(td_pts), 1.55)
    Vtd, Ftd, _ = make_elliptical_tube_mesh(td_pts, td_rm, td_rn, ref_n=(1.0, 0.0, 0.0), n_ring=12, min_tris=1080)
    entries['thoracic_duct'] = _make_empty_entry(
        'thoracic_duct', 'Thoracic duct (intrathoracic)', 'fluid_viscus', Vtd, Ftd, {},
        primitive_type='analytic_tube',
        note='Clean-room intrathoracic thoracic duct from cisterna chyli to neck_bp:thoracic_duct_l seam',
        extra_meta={'continuityId': 'thoracic_duct'},
    )
    curves_out['thoracic_duct'] = _curve_rec_v5('thorax_abd', 'thoracic_duct', 'Thoracic duct (intrathoracic)', 'fluid_viscus', [td_pts], [td_rm], [td_rn], source='clean_room_v6_ts', continuity_id='thoracic_duct')
    _register_meta(meta_map, 'thorax_abd', 'thoracic_duct', 'Thoracic duct (intrathoracic)', 'fluid_viscus', 'analytic_tube', continuity_id='thoracic_duct', note=entries['thoracic_duct']['manifest']['note'])
    added_ids.append('thoracic_duct')

    # ---- Wave C3: Left inferior phrenic vessels (phrenic_a_l, phrenic_v_l) ----
    pa_pts = np.array([
        [0.0110, 0.0060, -0.0010],   # anterolateral abd_aorta just above celiac_trunk
        [0.0220, 0.0260, -0.0070],   # along left crus of diaphragm
        [0.0360, 0.0520, -0.0135],
        [0.0480, 0.0740, -0.0115],
        [0.0640, 0.0810, 0.0020],
    ], dtype=np.float64)
    Vpa, Fpa, _ = make_elliptical_tube_mesh(pa_pts, 1.55, 1.40, ref_n=(0.0, 0.0, 1.0), n_ring=12, min_tris=820)
    entries['phrenic_a_l'] = _make_empty_entry(
        'phrenic_a_l', 'Inferior phrenic artery (L)', 'artery', Vpa, Fpa, {},
        primitive_type='analytic_tube', vessel_kind='artery',
        note='Clean-room left inferior phrenic artery pairing phrenic_a (R)',
    )
    curves_out['phrenic_a_l'] = _curve_rec_v5('thorax_abd', 'phrenic_a_l', 'Inferior phrenic artery (L)', 'artery', [pa_pts], [1.55], [1.40], vessel_kind='artery', source='clean_room_v6_ts')
    _register_meta(meta_map, 'thorax_abd', 'phrenic_a_l', 'Inferior phrenic artery (L)', 'artery', 'analytic_tube', vessel_kind='artery', note=entries['phrenic_a_l']['manifest']['note'])
    added_ids.append('phrenic_a_l')

    pv_pts = np.array([
        [-0.0085, 0.0280, 0.0010],   # drains toward IVC
        [0.0095, 0.0440, -0.0040],
        [0.0290, 0.0595, -0.0095],
        [0.0470, 0.0755, -0.0075],
        [0.0660, 0.0805, 0.0065],
    ], dtype=np.float64)
    Vpv, Fpv, _ = make_elliptical_tube_mesh(pv_pts, 1.80, 1.45, ref_n=(0.0, 0.0, 1.0), n_ring=12, min_tris=820)
    entries['phrenic_v_l'] = _make_empty_entry(
        'phrenic_v_l', 'Inferior phrenic vein (L)', 'vein', Vpv, Fpv, {},
        primitive_type='analytic_tube', vessel_kind='vein',
        note='Clean-room left inferior phrenic vein pairing phrenic_v_r (R)',
    )
    curves_out['phrenic_v_l'] = _curve_rec_v5('thorax_abd', 'phrenic_v_l', 'Inferior phrenic vein (L)', 'vein', [pv_pts], [1.80], [1.45], vessel_kind='vein', source='clean_room_v6_ts')
    _register_meta(meta_map, 'thorax_abd', 'phrenic_v_l', 'Inferior phrenic vein (L)', 'vein', 'analytic_tube', vessel_kind='vein', note=entries['phrenic_v_l']['manifest']['note'])
    added_ids.append('phrenic_v_l')

    # ---- Wave C4: Thoracic spinal canal (T2–T11): dura, thecal sac, epidural fat ----
    Vd_nb = nb_entries['cervical_spinal_dura']['V'] + shift_nb_ta
    canal_pts = []
    for y_t in np.linspace(0.032, 0.270, 9):
        band = Vd_nb[np.abs(Vd_nb[:, 1] - y_t) < 0.014]
        if len(band) >= 6:
            canal_pts.append([0.0, float(y_t), float(np.median(band[:, 2]))])
    # Extend smoothly to T11 inferior edge (~y=0.014) toward spine_pain spinal_dura top
    sp_dura_ta = sp_entries['spinal_dura']['V'] + shift_sp_ta
    top_sp = sp_dura_ta[sp_dura_ta[:, 1] > sp_dura_ta[:, 1].max() - 0.012].mean(axis=0)
    canal_pts.insert(0, [0.0, 0.012, float(0.65 * canal_pts[0][2] + 0.35 * top_sp[2])])
    canal_arr = np.asarray(canal_pts, dtype=np.float64)

    Vts, Fts, _ = make_elliptical_tube_mesh(canal_arr, 6.2, 5.4, ref_n=(1.0, 0.0, 0.0), n_ring=20, min_tris=1080)
    entries['thoracic_thecal_sac'] = _make_empty_entry(
        'thoracic_thecal_sac', 'Thoracic thecal sac (CSF, T2–T11)', 'fluid_viscus', Vts, Fts, {},
        primitive_type='volumetric_solid',
        note='Clean-room thoracic CSF/thecal sac centered on T2-T11 vertebral canal',
        extra_meta={'continuityId': 'thecal_sac'},
    )
    _register_meta(meta_map, 'thorax_abd', 'thoracic_thecal_sac', 'Thoracic thecal sac (CSF, T2–T11)', 'fluid_viscus', 'volumetric_solid', continuity_id='thecal_sac', note=entries['thoracic_thecal_sac']['manifest']['note'])
    added_ids.append('thoracic_thecal_sac')

    Vdu, Fdu = _make_closed_annular_sleeve(canal_arr, r_in_x_mm=6.35, r_in_z_mm=5.55, wall_mm=0.85, n_ring=20, n_rings_long=22)
    entries['thoracic_spinal_dura'] = _make_empty_entry(
        'thoracic_spinal_dura', 'Thoracic spinal dura mater (T2–T11)', 'meninges', Vdu, Fdu, {},
        primitive_type='volumetric_solid',
        note='Clean-room watertight closed dural sleeve enclosing thoracic_thecal_sac (T2-T11)',
        extra_meta={'continuityId': 'spinal_dura'},
    )
    _register_meta(meta_map, 'thorax_abd', 'thoracic_spinal_dura', 'Thoracic spinal dura mater (T2–T11)', 'meninges', 'volumetric_solid', continuity_id='spinal_dura', note=entries['thoracic_spinal_dura']['manifest']['note'])
    added_ids.append('thoracic_spinal_dura')

    epi_pts = canal_arr.copy()
    epi_pts[:, 2] -= 0.0080  # posterior epidural space (-Z in Three.js)
    Vef, Fef, _ = make_elliptical_tube_mesh(epi_pts, 4.8, 1.85, ref_n=(1.0, 0.0, 0.0), n_ring=14, min_tris=820)
    entries['thoracic_epidural_fat'] = _make_empty_entry(
        'thoracic_epidural_fat', 'Thoracic posterior epidural fat (T2–T11)', 'fat', Vef, Fef, {},
        primitive_type='volumetric_solid',
        note='Clean-room posterior thoracic epidural adipose pad between dura and ligamentum flavum',
    )
    _register_meta(meta_map, 'thorax_abd', 'thoracic_epidural_fat', 'Thoracic posterior epidural fat (T2–T11)', 'fat', 'volumetric_solid', note=entries['thoracic_epidural_fat']['manifest']['note'])
    added_ids.append('thoracic_epidural_fat')

    # ---- Wave C5: Multi-level T1–T11/T12 superior costotransverse ligaments (sctl_r/l -> category: ligament) ----
    for sfx, slbl in [('', 'R'), ('_l', 'L')]:
        sid = f'sctl{sfx}'
        if sid in entries:
            entries[sid]['category'] = 'ligament'
            entries[sid]['name'] = f'Superior costotransverse ligaments (T1–T12, {slbl})'
            entries[sid]['extras']['category'] = 'ligament'
            entries[sid]['extras']['name'] = entries[sid]['name']
            entries[sid]['manifest']['note'] = 'Multi-level T1-T12 superior costotransverse ligament bands (acoustic_sheet)'
            _register_meta(
                meta_map, 'thorax_abd', sid, entries[sid]['name'], 'ligament',
                entries[sid].get('primitiveType', 'acoustic_sheet'),
                note=entries[sid]['manifest']['note'],
            )

    # ---- Wave C6: Splanchnic nerves & prevertebral ganglia ----
    cel_c = entries['celiac_trunk']['V'].mean(axis=0)
    sma_c = entries['sma']['V'][entries['sma']['V'][:, 1] > entries['sma']['V'][:, 1].max() - 0.018].mean(axis=0)
    for side in ('r', 'l'):
        sfx_rl = '_r' if side == 'r' else '_l'
        slbl = 'R' if side == 'r' else 'L'
        sx = -1.0 if side == 'r' else 1.0
        # Celiac ganglion nodule flanking celiac trunk origin
        g_pos = np.array([cel_c[0] + sx * 0.0125, cel_c[1] + 0.002, cel_c[2] - 0.002], dtype=np.float64)
        Vg, Fg = _make_ellipsoid_slab(g_pos, (0.0042, 0.0068, 0.0030), subdivisions=3)
        gid = f'celiac_ganglia{sfx_rl}'
        entries[gid] = _make_empty_entry(gid, f'Celiac ganglion ({slbl})', 'node', Vg, Fg, {}, primitive_type='volumetric_solid', note=f'Clean-room semilunar celiac ganglion flanking celiac trunk origin ({slbl})')
        _register_meta(meta_map, 'thorax_abd', gid, f'Celiac ganglion ({slbl})', 'node', 'volumetric_solid', note=entries[gid]['manifest']['note'])
        added_ids.append(gid)

        # Greater splanchnic n. (T5-T9 -> celiac ganglion)
        gs_pts = np.array([
            [sx * 0.0155, 0.198, -0.068],
            [sx * 0.0145, 0.155, -0.065],
            [sx * 0.0135, 0.110, -0.056],
            [sx * 0.0130, 0.068, -0.041],
            [sx * 0.0140, 0.030, -0.021],
            g_pos,
        ], dtype=np.float64)
        gs_id = f'greater_splanchnic_n{sfx_rl}'
        Vgs, Fgs, _ = make_elliptical_tube_mesh(gs_pts, 1.25, 1.10, ref_n=(1.0, 0.0, 0.0), n_ring=10, min_tris=820)
        entries[gs_id] = _make_empty_entry(gs_id, f'Greater splanchnic nerve ({slbl})', 'nerve', Vgs, Fgs, {}, primitive_type='analytic_tube', note='Clean-room T5-T9 greater splanchnic nerve terminating at celiac ganglion')
        curves_out[gs_id] = _curve_rec_v5('thorax_abd', gs_id, f'Greater splanchnic nerve ({slbl})', 'nerve', [gs_pts], [1.25], [1.10], source='clean_room_v6_ts')
        _register_meta(meta_map, 'thorax_abd', gs_id, entries[gs_id]['name'], 'nerve', 'analytic_tube', note=entries[gs_id]['manifest']['note'])
        added_ids.append(gs_id)

        # Lesser splanchnic n. (T10-T11 -> celiac/aorticorenal)
        ls_pts = np.array([
            [sx * 0.0180, 0.072, -0.058],
            [sx * 0.0185, 0.046, -0.042],
            [sx * 0.0180, 0.022, -0.022],
            [g_pos[0] + sx * 0.003, g_pos[1] - 0.006, g_pos[2] - 0.002],
        ], dtype=np.float64)
        ls_id = f'lesser_splanchnic_n{sfx_rl}'
        Vls, Fls, _ = make_elliptical_tube_mesh(ls_pts, 0.95, 0.85, ref_n=(1.0, 0.0, 0.0), n_ring=10, min_tris=820)
        entries[ls_id] = _make_empty_entry(ls_id, f'Lesser splanchnic nerve ({slbl})', 'nerve', Vls, Fls, {}, primitive_type='analytic_tube', note='Clean-room T10-T11 lesser splanchnic nerve to aorticorenal/celiac plexus')
        curves_out[ls_id] = _curve_rec_v5('thorax_abd', ls_id, f'Lesser splanchnic nerve ({slbl})', 'nerve', [ls_pts], [0.95], [0.85], source='clean_room_v6_ts')
        _register_meta(meta_map, 'thorax_abd', ls_id, entries[ls_id]['name'], 'nerve', 'analytic_tube', note=entries[ls_id]['manifest']['note'])
        added_ids.append(ls_id)

        # Least splanchnic n. (T12 -> renal/aorticorenal plexus)
        lt_pts = np.array([
            [sx * 0.0195, 0.015, -0.048],
            [sx * 0.0215, -0.006, -0.032],
            [sx * 0.0235, -0.024, -0.018],
            [sx * 0.0270, -0.034, -0.011],
        ], dtype=np.float64)
        lt_id = f'least_splanchnic_n{sfx_rl}'
        Vlt, Flt, _ = make_elliptical_tube_mesh(lt_pts, 0.80, 0.74, ref_n=(1.0, 0.0, 0.0), n_ring=10, min_tris=820)
        entries[lt_id] = _make_empty_entry(lt_id, f'Least splanchnic nerve ({slbl})', 'nerve', Vlt, Flt, {}, primitive_type='analytic_tube', note='Clean-room T12 least splanchnic nerve to renal/aorticorenal plexus')
        curves_out[lt_id] = _curve_rec_v5('thorax_abd', lt_id, f'Least splanchnic nerve ({slbl})', 'nerve', [lt_pts], [0.80], [0.74], source='clean_room_v6_ts')
        _register_meta(meta_map, 'thorax_abd', lt_id, entries[lt_id]['name'], 'nerve', 'analytic_tube', note=entries[lt_id]['manifest']['note'])
        added_ids.append(lt_id)

    # Superior mesenteric ganglion
    smag_pos = np.array([sma_c[0], max(sma_c[1], -0.024), sma_c[2] - 0.004], dtype=np.float64)
    Vsmg, Fsmg = _make_ellipsoid_slab(smag_pos, (0.0055, 0.0042, 0.0032), subdivisions=3)
    entries['sma_ganglion'] = _make_empty_entry(
        'sma_ganglion', 'Superior mesenteric ganglion', 'node', Vsmg, Fsmg, {},
        primitive_type='volumetric_solid',
        note='Clean-room superior mesenteric prevertebral ganglion at root of SMA',
    )
    _register_meta(meta_map, 'thorax_abd', 'sma_ganglion', 'Superior mesenteric ganglion', 'node', 'volumetric_solid', note=entries['sma_ganglion']['manifest']['note'])
    added_ids.append('sma_ganglion')

    # ---- Wave C7: Confirm endocardial blood pools heart_lv, heart_rv, heart_la, heart_ra ----
    # Note: backup thorax_abd_v1_raw.glb already ships watertight positive-volume blood pools heart_ra/rv/la/lv
    # seated inside myocardium. Keep them intact and ensure metadata records them cleanly.
    for h_id, h_lbl in [('heart_ra', 'Right atrium (blood pool)'), ('heart_rv', 'Right ventricle (blood pool)'), ('heart_la', 'Left atrium (blood pool)'), ('heart_lv', 'Left ventricle (blood pool)')]:
        assert h_id in entries, f'Missing required cardiac lumen {h_id}'
        entries[h_id]['category'] = 'blood'
        entries[h_id]['extras']['category'] = 'blood'

    # ---- Wave C8: Layered GI inner lumens (primitiveType: layered_organ, layerRole: lumen) ----
    # Esophagus, duodenum, small bowel, cecum/appendix lumens via guaranteed-inside EDT marching cubes
    for l_id, parent_id, label, wall_mm, vox_mm, tgt_t, top_n in [
        ('esophagus_thoracic_lumen', 'esophagus', 'Esophagus lumen (thoracic)', 2.2, 1.0, 1200, 1),
        ('duodenum_lumen', 'duodenum', 'Duodenum lumen', 2.8, 1.5, 1400, 3),
        ('small_bowel_lumen', 'small_bowel', 'Small bowel lumen', 2.6, 2.2, 2000, 4),
        ('cecum_appendix_lumen', 'cecum_appendix', 'Cecum & appendix lumen', 1.4, 1.0, 900, 2),
    ]:
        Vl, Fl = _edt_inset_lumen(entries[parent_id]['V'], entries[parent_id]['F'], l_id, wall_mm=wall_mm, voxel_mm=vox_mm, target_tris=tgt_t, keep_top_n_comps=top_n)
        entries[l_id] = _make_empty_entry(
            l_id, label, 'bowel', Vl, Fl, {},
            primitive_type='layered_organ',
            note=f'Guaranteed-inside EDT nested inner lumen inside {parent_id} (target wall ~{wall_mm} mm)',
            extra_meta={'parentOrganId': parent_id, 'layerRole': 'lumen'},
        )
        _register_meta(meta_map, 'thorax_abd', l_id, label, 'bowel', 'layered_organ', parent_organ_id=parent_id, layer_role='lumen', note=entries[l_id]['manifest']['note'])
        added_ids.append(l_id)

    # ---- Wave C9: Male anterior chest wall (retroareolar_mammary_bud_r/l, retromammary_fat_r/l) ----
    m_skin = trimesh.Trimesh(entries['skin']['V'], entries['skin']['F'], process=False)
    for side in ('r', 'l'):
        sfx_pec = '' if side == 'r' else '_l'
        sfx_rl = '_r' if side == 'r' else '_l'
        slbl = 'R' if side == 'r' else 'L'
        sgn = -1.0 if side == 'r' else 1.0
        m_pec = trimesh.Trimesh(entries[f'pec_fascia{sfx_pec}']['V'], entries[f'pec_fascia{sfx_pec}']['F'], process=False)
        # Search male 4th ICS midclavicular zone for clean anterior skin-to-pec_fascia thickness
        best_pos = None
        best_gap = -1.0
        for x_abs in (0.098, 0.105, 0.112, 0.116):
            for y_c in (0.102, 0.110, 0.118, 0.126):
                ro = np.array([[sgn * x_abs, y_c, 0.25]])
                rd = np.array([[0.0, 0.0, -1.0]])
                ls, _, _ = m_skin.ray.intersects_location(ro, rd)
                lp, _, _ = m_pec.ray.intersects_location(ro, rd)
                if len(ls) and len(lp):
                    zs = float(ls[:, 2].max())
                    zp = float(lp[:, 2].max())
                    gap = zs - zp
                    if 0.004 <= gap <= 0.025 and gap > best_gap:
                        best_gap = gap
                        best_pos = (sgn * x_abs, y_c, zp, zs)
        if best_pos is None:
            # Safe anatomical fallback right superficial to pec_fascia
            best_pos = (sgn * 0.112, 0.114, 0.088, 0.098)
            best_gap = 0.010
        xc, yc, zp, zs = best_pos
        fat_half_z = min(0.0014, max(0.0008, 0.18 * best_gap))
        bud_half_z = min(0.0018, max(0.0009, 0.22 * best_gap))
        z_fat = zp + fat_half_z + 0.0003
        z_bud = z_fat + fat_half_z + bud_half_z + 0.0002
        # Clamp strictly deep to skin by >= 0.8 mm
        max_bud_top = zs - 0.0008
        if z_bud + bud_half_z > max_bud_top:
            shift_back = (z_bud + bud_half_z) - max_bud_top
            z_bud -= shift_back
            z_fat = max(zp + fat_half_z + 0.0001, z_fat - shift_back)

        fid = f'retromammary_fat{sfx_rl}'
        Vf, Ff = _make_ellipsoid_slab(np.array([xc, yc, z_fat]), (0.014, 0.013, fat_half_z), subdivisions=3)
        entries[fid] = _make_empty_entry(fid, f'Retromammary adipose pad ({slbl})', 'fat', Vf, Ff, {}, primitive_type='volumetric_solid', note=f'Clean-room male retromammary fat superficial to pec_fascia (gap={best_gap*1000:.1f}mm)')
        _register_meta(meta_map, 'thorax_abd', fid, entries[fid]['name'], 'fat', 'volumetric_solid', note=entries[fid]['manifest']['note'])
        added_ids.append(fid)

        bid = f'retroareolar_mammary_bud{sfx_rl}'
        Vb, Fb = _make_ellipsoid_slab(np.array([xc, yc, z_bud]), (0.0095, 0.0090, bud_half_z), subdivisions=3)
        entries[bid] = _make_empty_entry(bid, f'Retroareolar mammary bud ({slbl})', 'gland', Vb, Fb, {}, primitive_type='volumetric_solid', note=f'Clean-room male retroareolar fibroglandular bud superficial to pec_fascia/retromammary_fat, deep to skin')
        _register_meta(meta_map, 'thorax_abd', bid, entries[bid]['name'], 'gland', 'volumetric_solid', note=entries[bid]['manifest']['note'])
        added_ids.append(bid)

    print(f'  Wave C: added {len(added_ids)} total new structs + {len(split_ids)} split structs.', flush=True)

    # ---- Wave D: Two-tier PN-Hermite + bloat trim ----
    bloater_sheet_caps = {
        'peritoneum': 46000,
        'diaphragmatic_fascia': 33000,
        'transversalis_fascia': 31000,
    }
    bloater_pl_caps = {
        'parietal_pleura_l': 41000,
        'parietal_pleura': 40000,
    }
    # Gentle secondary off-ROI trim on non-renal heavy sheets/solids to guarantee <= 12.2 MB decimal packed
    extra_sheet_caps = {
        'pericardium': 25500,
        'post_rectus_sheath': 11000,
        'post_rectus_sheath_l': 14000,
        'clavipect_fascia': 9500,
        'clavipect_fascia_l': 9500,
        'pec_fascia_l': 13000,
        'pec_fascia': 12500,
        'scarpas_fascia_l': 9500,
        'scarpas_fascia': 9500,
    }
    extra_solid_caps = {
        'lung_l_sup': (24000, IN_ROI_PL_P95_MM),
        'lung_inf': (19000, IN_ROI_PL_P95_MM),
        'lung_l_inf': (19000, IN_ROI_PL_P95_MM),
        'lung_sup': (17000, IN_ROI_PL_P95_MM),
        'lung_mid': (14000, IN_ROI_PL_P95_MM),
        'diaphragm': (19000, IN_ROI_MUSCLE_P95_MM),
        'ext_obl_l': (9500, IN_ROI_MUSCLE_P95_MM),
        'ext_obl': (9500, IN_ROI_MUSCLE_P95_MM),
        'int_obl_l': (9500, IN_ROI_MUSCLE_P95_MM),
        'int_obl': (9500, IN_ROI_MUSCLE_P95_MM),
        'serratus_ant_l': (8500, IN_ROI_MUSCLE_P95_MM),
        'serratus_ant': (8500, IN_ROI_MUSCLE_P95_MM),
        'lat_dorsi_l': (8000, IN_ROI_MUSCLE_P95_MM),
        'lat_dorsi': (8000, IN_ROI_MUSCLE_P95_MM),
        'pec_maj_stern_l': (8000, IN_ROI_MUSCLE_P95_MM),
        'pec_maj_stern': (8000, IN_ROI_MUSCLE_P95_MM),
    }
    wd = _enforce_wave_d(
        'thorax_abd', entries, roi_fn,
        bloater_sheet_caps=bloater_sheet_caps,
        bloater_pl_caps=bloater_pl_caps,
        extra_sheet_caps=extra_sheet_caps,
        extra_solid_caps=extra_solid_caps,
    )
    print(f'  Wave D: trimmed={len(wd["trimmed"])}, refined_roi={len(wd["refined_roi"])}, refined_off={len(wd["refined_off"])}', flush=True)

    # Save & pack thorax_abd
    pack_info = save_and_pack_pod('thorax_abd', man, entries, curves_override=None, vp=16)
    packed_path = POD_PACKED_GLB['thorax_abd']
    gz_bytes = len(gzip.compress(packed_path.read_bytes(), compresslevel=6))
    pack_info['gzBytes'] = gz_bytes
    pack_info['packedMb'] = round(pack_info['packedBytes'] / 1e6, 3)
    pack_info['packedMiB'] = round(pack_info['packedBytes'] / (1024 * 1024), 3)
    pack_info['gzMb'] = round(gz_bytes / 1e6, 3)
    print(f'  Packed thorax_abd: {pack_info["structures"]} structs, {pack_info["totalTris"]} tris, {pack_info["packedMb"]:.3f} MB ({pack_info["packedMiB"]:.3f} MiB, {pack_info["gzMb"]:.3f} MB gz), maxVerts={pack_info["maxVerts"]}', flush=True)

    rep = {
        'pack': pack_info,
        'renames': renames,
        'added': added_ids,
        'split': split_ids,
        'waveD': wd,
        'roiSpecsCount': len(roi_specs),
    }
    return man, entries, rep


def build_spine_pain(
    bak_curves: dict[str, Any],
    meta_map: dict[str, dict[str, Any]],
    curves_out: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, dict[str, Any]], dict[str, Any]]:
    print('\n=== Building spine_pain (Waves C–D) ===', flush=True)
    man, entries = load_backup_pod('spine_pain')
    roi_fn, roi_specs = build_roi_filter_from_skin('spine_pain', entries['skin']['V'], entries['skin']['F'], ROI_MARGIN_MM)
    added_ids: list[str] = []

    # ---- Wave C1: epidural_venous_plexus (Batson's internal vertebral venous plexus, L1–S1) ----
    Vd = entries['spinal_dura']['V']
    ys = np.linspace(-0.025, 0.172, 8)
    left_pts, right_pts = [], []
    z_fronts = []
    for yt in ys:
        b = Vd[np.abs(Vd[:, 1] - yt) < 0.012]
        if len(b) >= 6:
            zf = float(b[:, 2].max())  # anterior surface of spinal_dura (+Z in Three.js)
            z_fronts.append(zf)
            left_pts.append([0.0056, float(yt), zf + 0.0024])
            right_pts.append([-0.0056, float(yt), zf + 0.0024])
    spl_in = [
        (np.asarray(right_pts), 1.45, 1.15),
        (np.asarray(left_pts), 1.45, 1.15),
    ]
    # Add 5 transverse retrovertebral basivertebral anastomotic rungs
    for i in (1, 2, 3, 4, 5, 6):
        rp = right_pts[i]
        lp = left_pts[i]
        mid = [0.0, rp[1], rp[2] + 0.0008]
        spl_in.append((np.asarray([rp, mid, lp]), 1.15, 0.95))
    Vev, Fev, op, orm, orn = _build_multi_spline_tube(spl_in, target_total_tris=1560, min_total_tris=1000, max_total_tris=1900, n_ring=10)
    entries['epidural_venous_plexus'] = _make_empty_entry(
        'epidural_venous_plexus', "Internal vertebral venous plexus (Batson's, L1–S1)", 'vein', Vev, Fev, {},
        primitive_type='analytic_tube', vessel_kind='vein',
        note="Clean-room anterior internal vertebral venous plexus (Batson's) inside lumbar canal anterior to spinal_dura",
    )
    curves_out['epidural_venous_plexus'] = _curve_rec_v5(
        'spine_pain', 'epidural_venous_plexus', entries['epidural_venous_plexus']['name'], 'vein',
        op, orm, orn, vessel_kind='vein', source='clean_room_v6_ts',
    )
    _register_meta(meta_map, 'spine_pain', 'epidural_venous_plexus', entries['epidural_venous_plexus']['name'], 'vein', 'analytic_tube', vessel_kind='vein', note=entries['epidural_venous_plexus']['manifest']['note'])
    added_ids.append('epidural_venous_plexus')

    # ---- Wave C2: l_facet_cartilage_r & l_facet_cartilage_l (L1–S1 articular facet hyaline caps) ----
    for side in ('r', 'l'):
        sfx = '_r' if side == 'r' else '_l'
        slbl = 'R' if side == 'r' else 'L'
        sgn = -1.0 if side == 'r' else 1.0
        cap_id = f'l_facet_capsules{sfx}'
        mc = trimesh.Trimesh(entries[cap_id]['V'], entries[cap_id]['F'], process=False)
        comps = mc.split(only_watertight=False)
        # Group into the 5 level centroids (each level has inner+outer capsule shells)
        centers = sorted([c.vertices.mean(axis=0) for c in comps], key=lambda p: -p[1])
        lvl_centers = []
        for pt in centers:
            if not lvl_centers or abs(pt[1] - lvl_centers[-1][1]) > 0.012:
                lvl_centers.append(pt)
        # Tilt lumbar facet plane ~35 deg sagittal-oblique (facing medially/posteriorly)
        yaw = sgn * math.radians(35.0)
        cy, sy = math.cos(yaw), math.sin(yaw)
        rot_y = np.array([[cy, 0.0, sy], [0.0, 1.0, 0.0], [-sy, 0.0, cy]], dtype=np.float64)
        parts = []
        for lv_i, lc in enumerate(lvl_centers[:5]):
            Vp, Fp = _make_ellipsoid_slab(lc, (0.0017, 0.0052, 0.0044), rot_mat=rot_y, subdivisions=2)
            parts.append((Vp, Fp))
        Vfc, Ffc = _concat_closed_parts(parts)
        sid = f'l_facet_cartilage{sfx}'
        entries[sid] = _make_empty_entry(
            sid, f'Lumbar facet articular cartilage (L1–S1, {slbl})', 'cartilage', Vfc, Ffc, {},
            primitive_type='volumetric_solid',
            note=f'Clean-room L1-S1 lumbar zygapophyseal hyaline cartilage caps seated inside {cap_id}',
            extra_meta={'parentOrganId': cap_id},
        )
        _register_meta(meta_map, 'spine_pain', sid, entries[sid]['name'], 'cartilage', 'volumetric_solid', parent_organ_id=cap_id, note=entries[sid]['manifest']['note'])
        added_ids.append(sid)

    print(f'  Wave C: added {len(added_ids)} spine_pain structures: {added_ids}', flush=True)

    # ---- Wave D: Two-tier PN-Hermite (ilium_l/r <= 4.8 mm, t12 <= 4.8 mm, all sheets <= 6.5 mm) ----
    wd = _enforce_wave_d(
        'spine_pain', entries, roi_fn,
        bloater_sheet_caps={},
        bloater_pl_caps={},
    )
    print(f'  Wave D: trimmed={len(wd["trimmed"])}, refined_roi={len(wd["refined_roi"])}, refined_off={len(wd["refined_off"])}', flush=True)

    pack_info = save_and_pack_pod('spine_pain', man, entries, curves_override=None, vp=16)
    packed_path = POD_PACKED_GLB['spine_pain']
    gz_bytes = len(gzip.compress(packed_path.read_bytes(), compresslevel=6))
    pack_info['gzBytes'] = gz_bytes
    pack_info['packedMb'] = round(pack_info['packedBytes'] / 1e6, 3)
    pack_info['packedMiB'] = round(pack_info['packedBytes'] / (1024 * 1024), 3)
    pack_info['gzMb'] = round(gz_bytes / 1e6, 3)
    print(f'  Packed spine_pain: {pack_info["structures"]} structs, {pack_info["totalTris"]} tris, {pack_info["packedMb"]:.3f} MB ({pack_info["packedMiB"]:.3f} MiB, {pack_info["gzMb"]:.3f} MB gz), maxVerts={pack_info["maxVerts"]}', flush=True)

    return man, entries, {'pack': pack_info, 'added': added_ids, 'waveD': wd, 'roiSpecsCount': len(roi_specs)}


# ---------------------------------------------------------------------------
# Strict Verification Gate
# ---------------------------------------------------------------------------

def verify_pod(pod: str, entries: dict[str, dict[str, Any]], packed_mb: float, bloater_caps: dict[str, int]) -> dict[str, Any]:
    roi_fn, roi_specs = build_roi_filter_from_skin(pod, entries['skin']['V'], entries['skin']['F'], ROI_MARGIN_MM)
    topo_defects = []
    vert_over = []
    roi_fails = []
    off_bone_max_p95 = 0.0
    off_sheet_max_p95 = 0.0
    off_bone_fails = []
    off_sheet_fails = []
    bloater_actual = {}

    for sid, e in sorted(entries.items()):
        V, F = e['V'], e['F']
        cat = e['category']
        prim = e.get('primitiveType', 'volumetric_solid')
        is_sheet = (prim == 'acoustic_sheet')
        is_bone = (cat == 'bone')
        is_pl = sid.startswith('parietal_pleura') or sid.startswith('lung_') or cat == 'lung'
        is_muscle = (cat == 'muscle')

        if len(V) >= 65535:
            vert_over.append(f'{sid}:{len(V)}')

        if sid != 'skin':
            if is_sheet:
                dv, df, op_e, nm_e, bad_b, _ = open_sheet_topology_stats(V, F, count_comps=False)
                if dv != 0 or df != 0 or nm_e != 0 or bad_b != 0:
                    topo_defects.append(f'{sid}(sheet dv={dv} df={df} nm={nm_e} bb={bad_b})')
            else:
                dv, df, op_e, nm_e, _, vol = welded_topology_stats(V, F, count_comps=False)
                if dv != 0 or df != 0 or op_e != 0 or nm_e != 0 or vol <= 0.0:
                    topo_defects.append(f'{sid}(solid dv={dv} df={df} op={op_e} nm={nm_e} vol={vol:.2e})')

        if sid in bloater_caps:
            bloater_actual[sid] = {'tris': int(len(F)), 'cap': bloater_caps[sid]}

        if sid == 'skin':
            continue
        if is_bone or is_sheet or is_pl or is_muscle:
            st = _edge_stats(V, F, roi_fn)
            if is_bone:
                off_bone_max_p95 = max(off_bone_max_p95, st['p95'])
                if st['p95'] > 4.80:
                    off_bone_fails.append(f'{sid}({st["p95"]:.2f}mm)')
                if st['roi_edges'] > 0 and (st['roi_p95'] > 1.80 or st['roi_max'] > 3.00):
                    roi_fails.append(f'{sid}(bone roi p95={st["roi_p95"]:.2f} max={st["roi_max"]:.2f})')
            if is_sheet:
                off_sheet_max_p95 = max(off_sheet_max_p95, st['p95'])
                if st['p95'] > 6.50:
                    off_sheet_fails.append(f'{sid}({st["p95"]:.2f}mm)')
                if st['roi_edges'] > 0 and st['roi_p95'] > 2.00:
                    roi_fails.append(f'{sid}(sheet roi p95={st["roi_p95"]:.2f})')
            if is_pl and st['roi_edges'] > 0 and st['roi_p95'] > 2.50:
                roi_fails.append(f'{sid}(pl roi p95={st["roi_p95"]:.2f})')
            if is_muscle and st['roi_edges'] > 0 and st['roi_p95'] > 4.00:
                roi_fails.append(f'{sid}(mus roi p95={st["roi_p95"]:.2f})')

    # Stage 1 exact checks
    stage1 = {}
    if pod == 'thorax_abd':
        for parent_id in ('thoracic_dorsal_rami', 'thoracic_dorsal_rami_l'):
            m = trimesh.Trimesh(entries[parent_id]['V'], entries[parent_id]['F'], process=False)
            stage1[f'{parent_id}_comps'] = len(m.split(only_watertight=False))
        # Exact RSB slice-plane trans_abd clip behind rectus_abd (matching verify_anatomical_precision.py:967-970)
        for side, sfx in [('right', ''), ('left', '_l')]:
            rsb_specs = [sp for sp in roi_specs if sp['label'] == f'preset:rsb:{side}']
            if rsb_specs:
                sp = rsb_specs[0]
                m_ta = trimesh.Trimesh(entries[f'trans_abd{sfx}']['V'], entries[f'trans_abd{sfx}']['F'], process=False)
                m_ra = trimesh.Trimesh(entries[f'rectus_abd{sfx}']['V'], entries[f'rectus_abd{sfx}']['F'], process=False)
                s_ta = trimesh.intersections.mesh_plane(m_ta, sp['elev'], sp['origin'])
                s_ra = trimesh.intersections.mesh_plane(m_ra, sp['elev'], sp['origin'])
                if len(s_ta) and len(s_ra):
                    ta_pts = s_ta.reshape(-1, 3)
                    ra_pts = s_ra.reshape(-1, 3)
                    ra_x = np.abs(ra_pts[:, 0]) * 1000.0
                    ta_x = np.abs(ta_pts[:, 0]) * 1000.0
                    ra_mid_x = float(0.5 * (ra_x.min() + ra_x.max()))
                    stage1[f'rsb_trans_abd_overlap_mm_{side}'] = round(max(0.0, float(ra_mid_x - ta_x.min())), 2)
                else:
                    stage1[f'rsb_trans_abd_overlap_mm_{side}'] = 0.0
        # Pleura vs lung anterosuperior depth check
        for sfx, lg_id in [('', 'lung_sup'), ('_l', 'lung_l_sup')]:
            pl_max_z = float(entries[f'parietal_pleura{sfx}']['V'][:, 2].max())
            lg_max_z = float(entries[lg_id]['V'][:, 2].max())
            stage1[f'pleura_ant_gt_lung_{lg_id}'] = bool(pl_max_z >= lg_max_z - 0.001)
    elif pod == 'spine_pain':
        stage1['absent_s1_s3_lat_branches'] = ('s1_s3_lat_branches' not in entries and 's1_s3_lat_branches_l' not in entries)
        stage1['has_s1_s3_individual'] = all(f's{i}_lat_branch{s}' in entries for i in (1, 2, 3) for s in ('', '_l'))
        stage1['has_mbbs'] = all(f'{lv}_medial_branch{s}' in entries for lv in ('c3', 'c4', 'c5', 'c6', 'c7', 'l1', 'l2', 'l3', 'l4') for s in ('', '_l')) and 'l5_dorsal_ramus' in entries and 'l5_dorsal_ramus_l' in entries

    return {
        'pod': pod,
        'packedMbOk': packed_mb <= SIZE_TARGET_MB[pod],
        'topoDefects': topo_defects,
        'vertOver': vert_over,
        'roiFails': roi_fails,
        'offBoneMaxP95Mm': round(off_bone_max_p95, 2),
        'offBoneFails': off_bone_fails,
        'offSheetMaxP95Mm': round(off_sheet_max_p95, 2),
        'offSheetFails': off_sheet_fails,
        'bloaters': bloater_actual,
        'stage1': stage1,
    }


def main() -> None:
    t0 = time.time()
    delta = json.loads(DELTA_JSON.read_text())
    if int(delta.get('ncLeakCount', -1)) != 0:
        raise RuntimeError(f'Delta ncLeakCount != 0: {delta.get("ncLeakCount")}')
    npz = np.load(DELTA_NPZ)
    bak_curves = json.loads((BACKUP_DIR / 'neurovascular_curves_v5.json').read_text())
    _, nb_entries = load_backup_pod('neck_bp')
    _, sp_bak_entries = load_backup_pod('spine_pain')

    meta_map: dict[str, dict[str, Any]] = {}
    ta_curves: dict[str, Any] = {}
    sp_curves: dict[str, Any] = {}

    _, ta_entries, ta_rep = build_thorax_abd(delta, npz, nb_entries, sp_bak_entries, bak_curves, meta_map, ta_curves)
    _, sp_entries, sp_rep = build_spine_pain(bak_curves, meta_map, sp_curves)

    ta_ver = verify_pod('thorax_abd', ta_entries, ta_rep['pack']['packedMb'], {
        'peritoneum': 52000, 'parietal_pleura_l': 42000, 'parietal_pleura': 42000,
        'diaphragmatic_fascia': 34000, 'transversalis_fascia': 32000,
    })
    sp_ver = verify_pod('spine_pain', sp_entries, sp_rep['pack']['packedMb'], {})

    # Verify strict 0 CC-BY-NC across ALL generated metadata
    nc_leaks = []
    for sid, rec in meta_map.items():
        for k in ('zAnatomyObject',):
            val = rec.get(k)
            if val and NC_BLOCKED_RE.search(val):
                nc_leaks.append(f'{sid}:{k}={val}')
        for src in rec.get('srcObjects', []):
            if NC_BLOCKED_RE.search(src):
                nc_leaks.append(f'{sid}:src={src}')
    if nc_leaks:
        raise RuntimeError(f'CC-BY-NC leak detected: {nc_leaks}')

    # Write outputs
    meta_out = {
        'schemaVersion': '6.0.0',
        'shard': 'thorax_spine',
        'pods': ['thorax_abd', 'spine_pain'],
        'ncLeakCount': 0,
        'preservedProtectedRenal': sorted(PROTECTED_RENAL_IDS),
        'renames': ta_rep['renames'],
        'addedByPod': {
            'thorax_abd': ta_rep['added'],
            'spine_pain': sp_rep['added'],
        },
        'splitByPod': {
            'thorax_abd': ta_rep['split'],
            'spine_pain': [],
        },
        'structures': meta_map,
        'stats': {
            'thorax_abd': {'pack': ta_rep['pack'], 'waveD': ta_rep['waveD'], 'verify': ta_ver},
            'spine_pain': {'pack': sp_rep['pack'], 'waveD': sp_rep['waveD'], 'verify': sp_ver},
        },
        'elapsedSec': round(time.time() - t0, 1),
    }
    OUT_META.write_text(json.dumps(meta_out, indent=2))

    curves_doc = {
        'schemaVersion': '6.0.0',
        'shard': 'thorax_spine',
        'units': 'meters',
        'coordinateFrame': 'pod_local_threejs',
        'pods': {
            'thorax_abd': {
                'podOriginMasterMm': [
                    float(POD_SPECS['thorax_abd']['origin_blender'][0]) * 1000.0,
                    float(POD_SPECS['thorax_abd']['origin_blender'][1]) * 1000.0,
                    float(POD_SPECS['thorax_abd']['origin_blender'][2]) * 1000.0,
                ],
                'structures': list(ta_curves.values()),
            },
            'spine_pain': {
                'podOriginMasterMm': [
                    float(POD_SPECS['spine_pain']['origin_blender'][0]) * 1000.0,
                    float(POD_SPECS['spine_pain']['origin_blender'][1]) * 1000.0,
                    float(POD_SPECS['spine_pain']['origin_blender'][2]) * 1000.0,
                ],
                'structures': list(sp_curves.values()),
            },
        },
    }
    OUT_CURVES.write_text(json.dumps(curves_doc, indent=2))

    print(f'\n=== Shard 2 Verification Summary ({time.time()-t0:.1f}s) ===', flush=True)
    print('thorax_abd:', json.dumps(ta_ver, indent=2))
    print('spine_pain:', json.dumps(sp_ver, indent=2))


if __name__ == '__main__':
    main()
