#!/usr/bin/env python3
"""SonoBody v6.0.0 Waves A-D rebuild for Shard 1: head_face, neck_bp, upper_limb.

Idempotently reads:
  - .cache/v570_backup/{head_face_v1,neck_bp_v1,upper_limb_v1}_{raw.glb,manifest.json}
  - .cache/v570_backup/neurovascular_curves_v5.json
  - .cache/v6_zanatomy_delta.{json,npz}

Writes ONLY Shard 1 outputs:
  - .cache/{head_face_v1,neck_bp_v1,upper_limb_v1}_raw.glb
  - public/models/{head_face_v1,neck_bp_v1,upper_limb_v1}.{glb,_manifest.json}
  - .cache/{head_face,neck_bp,upper_limb}_elliptical_curves.json
  - .cache/v6_meta_nhu.json
  - .cache/v6_curves_nhu.json

Does NOT touch thorax_abd, spine_pain, hip, lower_limb, body_shell, src/, or tests/.
"""
from __future__ import annotations

import argparse
import gzip
import json
import math
import sys
import time
from collections import deque
from pathlib import Path
from typing import Any

import fast_simplification
import numpy as np
import trimesh
from scipy import ndimage
from scipy.interpolate import PchipInterpolator
from scipy.spatial import cKDTree
from skimage import measure

PIPE_DIR = Path(__file__).resolve().parent
ROOT = PIPE_DIR.parent
if str(PIPE_DIR) not in sys.path:
    sys.path.insert(0, str(PIPE_DIR))

from config import CACHE_DIR, MIN_MESH_R_M, POD_SPECS, pod_packed_glb_path, pod_raw_glb_path, pod_manifest_path  # noqa: E402
from emit_primitives import to_three  # noqa: E402
from lossless_geometry import _conforming_pn_split, _unique_undirected_edges, repair_to_watertight_solid  # noqa: E402
from mesh_repair import is_strictly_welded_manifold_watertight, open_sheet_topology_stats, strip_nonmanifold_and_repair, welded_topology_stats  # noqa: E402
from precision_fixes_neck_head_upper import _roi_adaptive_subdivide_obb, _simplify_for_obb, _three_to_master_mm, _master_mm_to_three  # noqa: E402
from precision_roi import (  # noqa: E402
    _OPTIONAL_EXTRAS_KEYS,
    _read_accessor,
    _read_glb_chunks,
    get_pod_roi_filter_fn,
    make_draped_sheet_mesh,
    make_elliptical_tube_mesh,
    save_and_pack_pod,
)
from process import vertex_normals  # noqa: E402
from unified_schema import NC_BLOCKED_RE  # noqa: E402

BACKUP_DIR = CACHE_DIR / 'v570_backup'
DELTA_JSON_PATH = CACHE_DIR / 'v6_zanatomy_delta.json'
DELTA_NPZ_PATH = CACHE_DIR / 'v6_zanatomy_delta.npz'
OUT_META_PATH = CACHE_DIR / 'v6_meta_nhu.json'
OUT_CURVES_PATH = CACHE_DIR / 'v6_curves_nhu.json'

SHARD_PODS = ('head_face', 'neck_bp', 'upper_limb')


# ---------------------------------------------------------------------------
# Compliance & IO helpers
# ---------------------------------------------------------------------------
def _assert_not_nc(name: str | None) -> None:
    if name and NC_BLOCKED_RE.search(str(name)):
        raise RuntimeError(f'CC-BY-NC blocked name forbidden: {name!r}')


def _load_backup_pod(pod: str) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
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
        pa = prim['attributes']
        merged: dict[str, Any] = {}
        if isinstance(mesh.get('extras'), dict):
            merged.update(mesh['extras'])
        if isinstance(node.get('extras'), dict):
            merged.update(node['extras'])
        sid = str(merged.get('id') or node.get('name') or mesh.get('name'))
        me = man_by_id.get(sid, {})
        for k in ('masterId', 'name', 'category', 'primitiveType', 'vesselKind', *_OPTIONAL_EXTRAS_KEYS):
            if k not in merged and k in me and me[k] is not None:
                merged[k] = me[k]
        merged.setdefault('id', sid)
        merged.setdefault('masterId', sid)
        merged.setdefault('name', sid)
        merged.setdefault('category', 'unknown')
        merged.setdefault('primitiveType', 'volumetric_solid')
        merged.setdefault('vesselKind', 'none')

        V = _read_accessor(gltf, blob, pa['POSITION']).astype(np.float64)
        F = _read_accessor(gltf, blob, prim['indices']).reshape(-1, 3).astype(np.int64)
        norm = _read_accessor(gltf, blob, pa['NORMAL']).astype(np.float32) if 'NORMAL' in pa else None
        uv0 = _read_accessor(gltf, blob, pa['TEXCOORD_0']).astype(np.float32) if 'TEXCOORD_0' in pa else None
        uv1 = _read_accessor(gltf, blob, pa['TEXCOORD_1']).astype(np.float32) if 'TEXCOORD_1' in pa else None
        col0 = _read_accessor(gltf, blob, pa['COLOR_0']).astype(np.float32) if 'COLOR_0' in pa else None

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

        ent: dict[str, Any] = {
            'id': sid,
            'masterId': merged['masterId'],
            'name': merged['name'],
            'category': merged['category'],
            'primitiveType': merged['primitiveType'],
            'vesselKind': merged['vesselKind'],
            'V': V,
            'F': F,
            'NORMAL': norm,
            'TEXCOORD_0': uv0,
            'TEXCOORD_1': uv1,
            'COLOR_0': col0,
            'attrs': attrs,
            'extras': merged,
            'manifest': me,
        }
        for ok in _OPTIONAL_EXTRAS_KEYS:
            if ok in merged and merged[ok] is not None:
                ent[ok] = merged[ok]
        entries[sid] = ent

    return manifest_dict, entries


def _load_backup_curves(pod: str) -> dict[str, dict[str, Any]]:
    doc = json.loads((BACKUP_DIR / 'neurovascular_curves_v5.json').read_text())
    lst = doc['pods'][pod]['structures']
    if isinstance(lst, dict):
        return {k: dict(v) for k, v in lst.items()}
    return {s['id']: dict(s) for s in lst}


class DeltaStore:
    def __init__(self) -> None:
        self.doc = json.loads(DELTA_JSON_PATH.read_text())
        if int(self.doc.get('ncLeakCount', -1)) != 0:
            raise RuntimeError(f'Delta ncLeakCount != 0: {self.doc.get("ncLeakCount")}')
        self.objs: dict[str, dict[str, Any]] = self.doc['objects']
        self.npz = np.load(str(DELTA_NPZ_PATH))

    def has(self, name: str) -> bool:
        return name in self.objs

    def mesh_three(self, name: str, pod: str) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        _assert_not_nc(name)
        meta = self.objs[name]
        k = meta['key']
        V_b = np.asarray(self.npz[f'{k}__V'], dtype=np.float64)
        F = np.asarray(self.npz[f'{k}__F'], dtype=np.int64)
        FL = np.asarray(self.npz[f'{k}__FL'], dtype=np.uint8)
        return to_three(V_b, pod), F, FL

    def ta2_of(self, names: list[str]) -> str | None:
        for nm in names:
            if nm in self.objs and self.objs[nm].get('ta2Id'):
                return str(self.objs[nm]['ta2Id'])
        return None

    def license_of(self, names: list[str]) -> str:
        for nm in names:
            if nm in self.objs and self.objs[nm].get('license'):
                return str(self.objs[nm]['license'])
        return 'CC BY-SA 4.0'

    def eval_curve_splines_mm(self, name: str) -> list[tuple[np.ndarray, np.ndarray]]:
        """Evaluate Blender BEZIER/POLY splines in master mm -> [(pts_mm, rads_mm), ...]."""
        _assert_not_nc(name)
        cinfo = self.objs[name]['curve']
        out: list[tuple[np.ndarray, np.ndarray]] = []
        for sp in cinfo.get('splines', []):
            pts = sp.get('points', [])
            if len(pts) < 2:
                continue
            r_ctrl = [max(float(pt.get('raw_r_mm', 0.25)), 0.02) for pt in pts]
            out_p: list[np.ndarray] = []
            out_r: list[float] = []
            if sp.get('type') == 'BEZIER':
                n_seg = max(5, min(10, int(sp.get('resolution_u', 8))))
                for i in range(len(pts) - 1):
                    a, b = pts[i], pts[i + 1]
                    p0 = np.asarray(a['co_mm'], dtype=np.float64)
                    p1 = np.asarray(a['handle_right_mm'], dtype=np.float64)
                    p2 = np.asarray(b['handle_left_mm'], dtype=np.float64)
                    p3 = np.asarray(b['co_mm'], dtype=np.float64)
                    r0, r1 = r_ctrl[i], r_ctrl[i + 1]
                    ts = np.linspace(0.0, 1.0, n_seg, endpoint=(i == len(pts) - 2))
                    for t in ts:
                        u = 1.0 - t
                        p = (u ** 3) * p0 + 3.0 * (u ** 2) * t * p1 + 3.0 * u * (t ** 2) * p2 + (t ** 3) * p3
                        out_p.append(p)
                        out_r.append(u * r0 + t * r1)
            else:
                for pt, rv in zip(pts, r_ctrl):
                    out_p.append(np.asarray(pt['co_mm'], dtype=np.float64))
                    out_r.append(rv)
            P = np.asarray(out_p, dtype=np.float64)
            R = np.asarray(out_r, dtype=np.float64)
            # Deduplicate consecutive identical points
            keep = [0]
            for i in range(1, len(P)):
                if float(np.linalg.norm(P[i] - P[keep[-1]])) > 1e-4:
                    keep.append(i)
            if len(keep) >= 2:
                out.append((P[keep], R[keep]))
        return out


# ---------------------------------------------------------------------------
# Metadata & curve builders
# ---------------------------------------------------------------------------
def _make_meta(
    provenance_class: str,
    z_obj: str | None,
    src_objs: list[str],
    ta2_id: str | None,
    parent_id: str | None,
    layer_role: str,
    prim_type: str,
    vessel_kind: str,
    lic: str,
) -> dict[str, Any]:
    _assert_not_nc(z_obj)
    for s in src_objs:
        _assert_not_nc(s)
    if provenance_class == 'original_authored_vh_reference':
        assert z_obj is None and src_objs == [], f'Clean-room must have null zObj & empty srcObjects: {z_obj}, {src_objs}'
    return {
        'provenanceClass': provenance_class,
        'zAnatomyObject': z_obj,
        'srcObjects': list(src_objs),
        'ta2Id': ta2_id,
        'parentOrganId': parent_id,
        'layerRole': layer_role,
        'primitiveType': prim_type,
        'vesselKind': vessel_kind,
        'license': lic,
    }


def _curve_struct_from_splines_three(
    sid: str,
    name: str,
    cat: str,
    vk: str,
    src_label: str,
    splines_three: list[tuple[np.ndarray, np.ndarray, np.ndarray | None]],
    origin_b: np.ndarray,
    prim_type: str = 'analytic_tube',
) -> dict[str, Any]:
    out_sps = []
    all_r: list[float] = []
    for idx, (pts_t, rm_mm, rn_mm) in enumerate(splines_three):
        P = np.asarray(pts_t, dtype=np.float64)
        rm = np.asarray(rm_mm, dtype=np.float64).ravel()
        rn = rm.copy() if rn_mm is None else np.asarray(rn_mm, dtype=np.float64).ravel()
        if len(rm) == 1:
            rm = np.full(len(P), float(rm[0]))
        if len(rn) == 1:
            rn = np.full(len(P), float(rn[0]))
        req = 0.5 * (rm + rn)
        all_r.extend(req.tolist())
        pm = _three_to_master_mm(P, origin_b)
        sp_d: dict[str, Any] = {
            'splineIndex': idx,
            'pointsLocalM': np.round(P, 6).tolist(),
            'radiiMm': np.round(req, 4).tolist(),
            'pointsMasterMm': np.round(pm, 4).tolist(),
        }
        if rn_mm is not None and not np.allclose(rm, rn):
            sp_d['rMajorMm'] = np.round(rm, 4).tolist()
            sp_d['rMinorMm'] = np.round(rn, 4).tolist()
            sp_d['rollRad'] = [0.0] * len(P)
        out_sps.append(sp_d)
    return {
        'id': sid,
        'masterId': sid,
        'name': name,
        'category': cat,
        'splines': out_sps,
        'minRadiusMm': round(float(min(all_r)) if all_r else 0.0, 4),
        'maxRadiusMm': round(float(max(all_r)) if all_r else 0.0, 4),
        'reviewedCalibreSource': src_label,
        'primitiveType': prim_type,
        'vesselKind': vk,
    }


def _build_entry(
    sid: str,
    name: str,
    cat: str,
    prim_type: str,
    vk: str,
    V: np.ndarray,
    F: np.ndarray,
    attrs_in: dict[str, Any] | None = None,
    extras_extra: dict[str, Any] | None = None,
    note: str = '',
    tendon_val: float | None = None,
) -> dict[str, Any]:
    V_a = np.asarray(V, dtype=np.float64)
    F_a = np.asarray(F, dtype=np.int64)
    extras: dict[str, Any] = {
        'id': sid,
        'masterId': sid,
        'name': name,
        'category': cat,
        'primitiveType': prim_type,
        'vesselKind': vk,
    }
    if extras_extra:
        for k, v in extras_extra.items():
            if v is not None:
                extras[k] = v
    ent: dict[str, Any] = {
        'id': sid,
        'masterId': sid,
        'name': name,
        'category': cat,
        'primitiveType': prim_type,
        'vesselKind': vk,
        'V': V_a,
        'F': F_a,
        'NORMAL': None,
        'TEXCOORD_0': None,
        'TEXCOORD_1': None,
        'COLOR_0': None,
        'attrs': {},
        'extras': extras,
        'manifest': {'id': sid, 'note': note},
    }
    if extras_extra:
        for k in _OPTIONAL_EXTRAS_KEYS:
            if k in extras_extra and extras_extra[k] is not None:
                ent[k] = extras_extra[k]
    if attrs_in:
        for k in ('NORMAL', 'TEXCOORD_0', 'TEXCOORD_1', 'COLOR_0'):
            if k in attrs_in and attrs_in[k] is not None and len(attrs_in[k]) == len(V_a):
                ent[k] = attrs_in[k]
        ent['attrs'] = {k: attrs_in[k] for k in ('normal', 'fiber', 'fiberu', 'tendon', 'ao', 'aux') if k in attrs_in and len(attrs_in[k]) == len(V_a)}
    if tendon_val is not None:
        n = len(V_a)
        col0 = np.column_stack([
            np.full(n, float(tendon_val), dtype=np.float32),
            np.ones(n, dtype=np.float32),
            np.zeros(n, dtype=np.float32),
            np.ones(n, dtype=np.float32),
        ])
        ent['COLOR_0'] = col0
        ent['attrs']['tendon'] = np.full(n, float(tendon_val), dtype=np.float64)
        ent['attrs']['ao'] = np.ones(n, dtype=np.float64)
        ent['attrs']['aux'] = np.zeros(n, dtype=np.float64)
    return ent


def _clear_attrs_for_rebake(ent: dict[str, Any]) -> None:
    for k in ('NORMAL', 'TEXCOORD_0', 'TEXCOORD_1', 'COLOR_0'):
        ent[k] = None
    ent['attrs'] = {}


# ---------------------------------------------------------------------------
# Geometry builders & topology repairs
# ---------------------------------------------------------------------------
def _combine_meshes(parts: list[tuple[np.ndarray, np.ndarray]]) -> tuple[np.ndarray, np.ndarray]:
    if len(parts) == 1:
        return np.asarray(parts[0][0], dtype=np.float64), np.asarray(parts[0][1], dtype=np.int64)
    Vs, Fs = [], []
    off = 0
    for V, F in parts:
        if len(F) == 0:
            continue
        Vs.append(np.asarray(V, dtype=np.float64))
        Fs.append(np.asarray(F, dtype=np.int64) + off)
        off += len(V)
    return np.vstack(Vs), np.vstack(Fs)


def _uniform_subdivide_solid(V: np.ndarray, F: np.ndarray, min_tris: int, max_verts: int = 20000) -> tuple[np.ndarray, np.ndarray]:
    """Midpoint 1->4 Loop-like subdivision with slight smooth vertex averaging (preserves watertightness)."""
    V_cur = np.asarray(V, dtype=np.float64)
    F_cur = np.asarray(F, dtype=np.int64)
    while len(F_cur) < min_tris and len(V_cur) * 4 < max_verts:
        m = trimesh.Trimesh(V_cur, F_cur, process=False, validate=False)
        try:
            V_n, F_n = trimesh.remesh.subdivide_loop(m.vertices, m.faces, iterations=1)
        except Exception:
            V_n, F_n = trimesh.remesh.subdivide(m.vertices, m.faces)
        m2 = trimesh.Trimesh(V_n, F_n, process=True, validate=False)
        if not is_strictly_welded_manifold_watertight(m2):
            V_n, F_n = trimesh.remesh.subdivide(m.vertices, m.faces)
            m2 = trimesh.Trimesh(V_n, F_n, process=True, validate=False)
        if m2.volume < 0:
            m2.faces = m2.faces[:, ::-1].copy()
        V_cur = np.asarray(m2.vertices, dtype=np.float64)
        F_cur = np.asarray(m2.faces, dtype=np.int64)
    return V_cur, F_cur


def _ensure_solid_positive(V: np.ndarray, F: np.ndarray, sid: str, cat: str, min_tris: int = 0, max_tris: int | None = None) -> tuple[np.ndarray, np.ndarray]:
    V_a, F_a = np.asarray(V, dtype=np.float64), np.asarray(F, dtype=np.int64)
    m = trimesh.Trimesh(V_a, F_a, process=False, validate=False)
    if not is_strictly_welded_manifold_watertight(m):
        V_a, F_a = repair_to_watertight_solid(V_a, F_a, sid, cat, max(min_tris, min(max_tris or 4000, len(F_a))), allow_remesh=True)
    m = trimesh.Trimesh(V_a, F_a, process=False, validate=False)
    if m.is_watertight and m.volume < 0:
        F_a = F_a[:, ::-1].copy()
    if min_tris > 0 and len(F_a) < min_tris:
        V_a, F_a = _uniform_subdivide_solid(V_a, F_a, min_tris)
    if max_tris is not None and len(F_a) > max_tris:
        # Progressive tolerance simplification via manifold3d, then QEM
        for tol in (0.00015, 0.00030, 0.00050, 0.00080, 0.00120, 0.00180):
            if len(F_a) <= max_tris:
                break
            V_s, F_s = _simplify_for_obb(V_a, F_a, sid, cat, False, tol, max(min_tris, 320))
            if len(F_s) < len(F_a):
                V_a, F_a = V_s, F_s
    m_fin = trimesh.Trimesh(V_a, F_a, process=False, validate=False)
    if m_fin.volume < 0:
        F_a = F_a[:, ::-1].copy()
    return V_a, F_a


def _repair_parts_to_solid(
    parts: list[tuple[np.ndarray, np.ndarray, np.ndarray]],
    sid: str,
    cat: str,
    min_tris: int = 0,
    max_tris: int | None = None,
    use_sdf_union: bool = False,
    sdf_h: float = 0.0022,
    tendon_per_part: bool = False,
) -> tuple[np.ndarray, np.ndarray, np.ndarray | None]:
    """Repair parts individually (preserving disconnected anatomical units like lumbricals), or SDF-union overlapping cortices."""
    if not parts:
        raise ValueError(f'No parts provided for {sid}')

    if use_sdf_union:
        # Clean rasterization-based outer surface union for overlapping cortical gyri/sulci
        all_V = np.vstack([p[0] for p in parts])
        lo = all_V.min(axis=0) - sdf_h * 4
        hi = all_V.max(axis=0) + sdf_h * 4
        shape = tuple(np.maximum(8, np.ceil((hi - lo) / sdf_h).astype(int)))
        occ = np.zeros(shape, dtype=bool)
        for Vp, Fp, _ in parts:
            if len(Fp) < 4:
                continue
            mp = trimesh.Trimesh(Vp, Fp, process=False, validate=False)
            n_samp = max(2000, min(35000, int(mp.area / (sdf_h * sdf_h) * 3.0)))
            pts, _ = trimesh.sample.sample_surface(mp, n_samp, seed=7)
            pts = np.vstack([pts, Vp])
            ijk = np.floor((pts - lo) / sdf_h).astype(int)
            ok = np.all((ijk >= 0) & (ijk < np.asarray(shape)), axis=1)
            occ[tuple(ijk[ok].T)] = True
        # Lightly close narrow sulcal pinholes without inflating exterior
        occ = ndimage.binary_dilation(occ, iterations=1)
        occ = ndimage.binary_fill_holes(occ)
        occ = ndimage.binary_erosion(occ, iterations=1)
        pad = 2
        fld = ndimage.gaussian_filter(np.pad(occ.astype(np.float32), pad, mode='constant', constant_values=0.0), sigma=0.75)
        verts, faces, _, _ = measure.marching_cubes(fld, level=0.5, spacing=(sdf_h, sdf_h, sdf_h))
        verts = verts - pad * sdf_h + lo + 0.5 * sdf_h
        V_out, F_out = _ensure_solid_positive(verts, faces, sid, cat, min_tris=min_tris, max_tris=max_tris)
        return V_out, F_out, None

    repaired: list[tuple[np.ndarray, np.ndarray]] = []
    tendon_pts: list[np.ndarray] = []
    tendon_vals: list[np.ndarray] = []
    for i, (Vp, Fp, FLp) in enumerate(parts):
        if len(Fp) < 4:
            continue
        Vr, Fr = repair_to_watertight_solid(Vp, Fp, f'{sid}_p{i}', cat, max(len(Fp), 300), allow_remesh=True)
        m = trimesh.Trimesh(Vr, Fr, process=False, validate=False)
        if not is_strictly_welded_manifold_watertight(m):
            continue
        if m.volume < 0:
            Fr = Fr[:, ::-1].copy()
        repaired.append((Vr, Fr))
        if tendon_per_part and len(FLp) == len(Fp) and np.any(FLp == 1):
            # Transfer binary face flag onto original vertices then KD-lookup onto repaired verts
            num = np.zeros(len(Vp), dtype=np.float64)
            den = np.zeros(len(Vp), dtype=np.float64)
            np.add.at(num, Fp[FLp == 1].ravel(), 1.0)
            np.add.at(den, Fp.ravel(), 1.0)
            w_orig = num / np.maximum(den, 1.0)
            _, nn = cKDTree(Vp).query(Vr)
            tendon_pts.append(Vr)
            tendon_vals.append(w_orig[nn])

    if not repaired:
        raise RuntimeError(f'All parts failed watertight repair for {sid}')
    V_all, F_all = _combine_meshes(repaired)
    # Remove any accidental duplicate vertices between parts via welded check; if parts kiss exactly, jittering isn't needed if SDF fallback runs
    m_chk = trimesh.Trimesh(V_all, F_all, process=False, validate=False)
    if not is_strictly_welded_manifold_watertight(m_chk):
        # Fallback to tight SDF union if parts share vertices/edges
        return _repair_parts_to_solid(parts, sid, cat, min_tris=min_tris, max_tris=max_tris, use_sdf_union=True, sdf_h=0.0014)
    if m_chk.volume < 0:
        F_all = F_all[:, ::-1].copy()
    if min_tris > 0 and len(F_all) < min_tris:
        # Subdivide each component safely
        sub_parts = []
        # Compute target per part proportional to current count
        tot = len(F_all)
        for Vr, Fr in repaired:
            tgt = max(48, int(math.ceil(min_tris * len(Fr) / tot)) + 4)
            Vs, Fs = _uniform_subdivide_solid(Vr, Fr, tgt)
            sub_parts.append((Vs, Fs))
        V_all, F_all = _combine_meshes(sub_parts)
    if max_tris is not None and len(F_all) > max_tris:
        for tol in (0.00012, 0.00025, 0.00045, 0.00080, 0.00130):
            if len(F_all) <= max_tris:
                break
            V_s, F_s = _simplify_for_obb(V_all, F_all, sid, cat, False, tol, max(min_tris, 320))
            if len(F_s) < len(F_all):
                V_all, F_all = V_s, F_s
    t_out = None
    if tendon_per_part and tendon_pts:
        src_V = np.vstack(tendon_pts)
        src_w = np.concatenate(tendon_vals)
        _, nn = cKDTree(src_V).query(V_all)
        t_out = np.clip(src_w[nn], 0.0, 1.0)
    return V_all, F_all, t_out


def _build_multi_spline_tube(
    splines_three: list[tuple[np.ndarray, np.ndarray]],
    min_tris: int = 800,
    max_tris: int = 1800,
    n_ring_single: int = 12,
    disp_floor_mm: float = 0.28,
) -> tuple[np.ndarray, np.ndarray, dict[str, np.ndarray]]:
    """Build compact watertight positive-volume tube(s) from 1..N splines, strictly within [min_tris, max_tris]."""
    valid: list[tuple[np.ndarray, np.ndarray]] = []
    for P, R in splines_three:
        P_a = np.asarray(P, dtype=np.float64)
        R_a = np.asarray(R, dtype=np.float64).ravel()
        keep = [0]
        for i in range(1, len(P_a)):
            if float(np.linalg.norm(P_a[i] - P_a[keep[-1]])) > 1e-4:
                keep.append(i)
        if len(keep) >= 2:
            valid.append((P_a[keep], R_a[keep]))
    if not valid:
        raise ValueError('No valid non-degenerate splines')

    # Keep top splines by length if too many tiny twigs would exceed max_tris (minimum 2*2*8=32 tris per twig)
    max_splines = max(1, max_tris // 80)
    if len(valid) > max_splines:
        lengths = [float(np.linalg.norm(np.diff(p, axis=0), axis=1).sum()) for p, _ in valid]
        idx_keep = sorted(np.argsort(-np.asarray(lengths))[:max_splines].tolist())
        valid = [valid[i] for i in idx_keep]

    n_sp = len(valid)
    n_ring = n_ring_single if n_sp == 1 else (10 if n_sp <= 4 else 8)
    per_sp_min = max(48, int(math.ceil(min_tris / n_sp)))
    per_sp_max = max(per_sp_min, int(max_tris // n_sp))

    V_parts, F_parts = [], []
    fib_parts, fu_parts, norm_parts = [], [], []
    off = 0
    for P, R in valid:
        # Target tris cleanly between per_sp_min and per_sp_max by resampling P to exact ring count M
        seg_lens = np.linalg.norm(np.diff(P, axis=0), axis=1)
        arc = np.concatenate([[0.0], np.cumsum(seg_lens)])
        L = float(arc[-1])
        m_max = max(2, per_sp_max // (2 * n_ring))
        m_min = max(2, int(math.ceil(per_sp_min / float(2 * n_ring))))
        m_want = max(m_min, min(m_max, len(P)))
        s_new = np.linspace(0.0, L, m_want)
        if len(P) >= 3 and m_want != len(P):
            Pr = np.column_stack([PchipInterpolator(arc, P[:, c])(s_new) for c in range(3)])
        else:
            Pr = np.column_stack([np.interp(s_new, arc, P[:, c]) for c in range(3)])
        Rr = np.maximum(np.interp(s_new, arc, R), disp_floor_mm)
        # Pick non-collinear ref_n
        t0 = Pr[1] - Pr[0]
        t0 /= max(float(np.linalg.norm(t0)), 1e-12)
        ref_n = (0.0, 0.0, 1.0) if abs(t0[2]) < 0.85 else (1.0, 0.0, 0.0)
        Vp, Fp, ap = make_elliptical_tube_mesh(Pr, Rr, Rr, ref_n=ref_n, n_ring=n_ring, min_tris=2 * m_min * n_ring)
        V_parts.append(Vp)
        F_parts.append(Fp + off)
        fib_parts.append(ap['fiber'])
        fu_parts.append(ap['fiberu'])
        norm_parts.append(ap['normal'])
        off += len(Vp)

    V_all = np.vstack(V_parts)
    F_all = np.vstack(F_parts)
    fib_all = np.vstack(fib_parts)
    fu_all = np.concatenate(fu_parts)
    norm_all = np.vstack(norm_parts)
    col0 = np.column_stack([
        np.zeros(len(V_all), dtype=np.float32),
        np.ones(len(V_all), dtype=np.float32),
        np.zeros(len(V_all), dtype=np.float32),
        np.ones(len(V_all), dtype=np.float32),
    ])
    attrs = {
        'normal': norm_all,
        'fiber': fib_all,
        'fiberu': fu_all,
        'tendon': np.zeros(len(V_all), dtype=np.float64),
        'ao': np.ones(len(V_all), dtype=np.float64),
        'aux': np.zeros(len(V_all), dtype=np.float64),
        'NORMAL': norm_all.astype(np.float32),
        'TEXCOORD_0': fib_all[:, :2].astype(np.float32),
        'TEXCOORD_1': np.column_stack([fib_all[:, 2], fu_all]).astype(np.float32),
        'COLOR_0': col0,
    }
    return V_all, F_all, attrs


def _clean_open_sheet_from_solid_outer(
    V: np.ndarray,
    F: np.ndarray,
    center_ref: np.ndarray,
    thickness_mm: float,
    anisotropy: float,
    max_tris: int = 12000,
) -> tuple[np.ndarray, np.ndarray, dict[str, np.ndarray], dict[str, Any]]:
    """Extract outer shell surface from a closed thin solid (e.g. Epicranial aponeurosis.l) as a 0-defect open sheet."""
    m = trimesh.Trimesh(np.asarray(V, dtype=np.float64), np.asarray(F, dtype=np.int64), process=True, validate=False)
    if m.is_watertight and m.volume < 0:
        m.faces = m.faces[:, ::-1].copy()
    m.fix_normals()
    fc = m.triangles_center
    fn = m.face_normals
    rad = fc - np.asarray(center_ref, dtype=np.float64)[None, :]
    rad /= np.maximum(np.linalg.norm(rad, axis=1, keepdims=True), 1e-12)
    outer_mask = (np.einsum('ij,ij->i', fn, rad) > 0.05)
    Fs = m.faces[outer_mask]
    ms = trimesh.Trimesh(m.vertices, Fs, process=True, validate=False)
    comps = ms.split(only_watertight=False)
    mc = max(comps, key=lambda c: c.area)
    Vm, Fm = np.asarray(mc.vertices, dtype=np.float64), np.asarray(mc.faces, dtype=np.int64)
    # Iteratively prune bowtie/spike boundary faces until open_sheet_topology_stats is spotless
    for _ in range(12):
        e = np.sort(np.vstack([Fm[:, [0, 1]], Fm[:, [1, 2]], Fm[:, [2, 0]]]), axis=1)
        ue, c = np.unique(e, axis=0, return_counts=True)
        oe = ue[c == 1]
        if len(oe) == 0:
            break
        deg = np.bincount(oe.ravel(), minlength=len(Vm))
        bad_v = np.where((deg > 0) & (deg != 2))[0]
        if len(bad_v) == 0:
            break
        # Drop faces touching bowtie vertices (deg > 2) or dangling spikes (deg == 1)
        keep_f = ~np.isin(Fm, bad_v).any(axis=1)
        if not np.any(keep_f):
            break
        mc2 = trimesh.Trimesh(Vm, Fm[keep_f], process=True, validate=False)
        comps2 = mc2.split(only_watertight=False)
        mc2 = max(comps2, key=lambda cc: cc.area)
        Vm, Fm = np.asarray(mc2.vertices, dtype=np.float64), np.asarray(mc2.faces, dtype=np.int64)
    if len(Fm) > max_tris:
        Vm, Fm = _simplify_for_obb(Vm, Fm, 'outer_sheet', 'fascia', True, 0.00025, min(6000, max_tris))
    # Final cleanup pass in case simplify introduced a bowtie
    for _ in range(8):
        dv, df, oe_n, nm_n, bad_b, _ = open_sheet_topology_stats(Vm, Fm, count_comps=False)
        if dv == 0 and df == 0 and nm_n == 0 and bad_b == 0 and oe_n > 0:
            break
        e = np.sort(np.vstack([Fm[:, [0, 1]], Fm[:, [1, 2]], Fm[:, [2, 0]]]), axis=1)
        ue, c = np.unique(e, axis=0, return_counts=True)
        oe = ue[c == 1]
        deg = np.bincount(oe.ravel(), minlength=len(Vm))
        bad_v = np.where((deg > 0) & (deg != 2))[0]
        if len(bad_v) == 0:
            break
        keep_f = ~np.isin(Fm, bad_v).any(axis=1)
        mc2 = trimesh.Trimesh(Vm, Fm[keep_f], process=True, validate=False)
        mc2 = max(mc2.split(only_watertight=False), key=lambda cc: cc.area)
        Vm, Fm = np.asarray(mc2.vertices, dtype=np.float64), np.asarray(mc2.faces, dtype=np.int64)
    return make_draped_sheet_mesh(Vm, Fm, thickness_mm=thickness_mm, anisotropy=anisotropy)


def _grid_to_sheet(grid_xyz: np.ndarray, thickness_mm: float, anisotropy: float) -> tuple[np.ndarray, np.ndarray, dict[str, np.ndarray], dict[str, Any]]:
    ny, nx, _ = grid_xyz.shape
    V = grid_xyz.reshape(-1, 3)
    F = []
    for i in range(ny - 1):
        for j in range(nx - 1):
            a = i * nx + j
            b = a + 1
            c = a + nx
            d = c + 1
            F.append([a, b, c])
            F.append([b, d, c])
    return make_draped_sheet_mesh(V, np.asarray(F, dtype=np.int64), thickness_mm=thickness_mm, anisotropy=anisotropy)


def _make_clean_ellipsoid(center: np.ndarray, radii: tuple[float, float, float], subdiv: int = 3) -> tuple[np.ndarray, np.ndarray]:
    sp = trimesh.creation.icosphere(subdivisions=subdiv, radius=1.0)
    V = sp.vertices * np.asarray(radii, dtype=np.float64)[None, :] + np.asarray(center, dtype=np.float64)[None, :]
    F = np.asarray(sp.faces, dtype=np.int64)
    if trimesh.Trimesh(V, F, process=False, validate=False).volume < 0:
        F = F[:, ::-1].copy()
    return V, F


def _make_clean_torus_ring(center: np.ndarray, axis_dir: np.ndarray, major_r: float, minor_r: float, n_maj: int = 36, n_min: int = 10) -> tuple[np.ndarray, np.ndarray]:
    """Closed watertight torus centered at `center` perpendicular to `axis_dir`."""
    z = np.asarray(axis_dir, dtype=np.float64)
    z /= max(float(np.linalg.norm(z)), 1e-12)
    ref = np.array([1.0, 0.0, 0.0]) if abs(z[0]) < 0.85 else np.array([0.0, 1.0, 0.0])
    x = np.cross(ref, z); x /= np.linalg.norm(x)
    y = np.cross(z, x)
    u = np.linspace(0, 2 * math.pi, n_maj, endpoint=False)
    v = np.linspace(0, 2 * math.pi, n_min, endpoint=False)
    V = []
    for ui in u:
        c_u, s_u = math.cos(ui), math.sin(ui)
        rad_dir = c_u * x + s_u * y
        ring_c = np.asarray(center, dtype=np.float64) + major_r * rad_dir
        for vi in v:
            V.append(ring_c + minor_r * (math.cos(vi) * rad_dir + math.sin(vi) * z))
    F = []
    for i in range(n_maj):
        i2 = (i + 1) % n_maj
        for j in range(n_min):
            j2 = (j + 1) % n_min
            a = i * n_min + j
            b = i2 * n_min + j
            c = i * n_min + j2
            d = i2 * n_min + j2
            F.append([a, b, c])
            F.append([b, d, c])
    V_a, F_a = np.asarray(V, dtype=np.float64), np.asarray(F, dtype=np.int64)
    if trimesh.Trimesh(V_a, F_a, process=False, validate=False).volume < 0:
        F_a = F_a[:, ::-1].copy()
    return V_a, F_a


def _prune_open_sheet_clean(V: np.ndarray, F: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Strip degenerate/duplicate/non-manifold faces and prune bowtie/spike boundary verts to clean open 2-manifold."""
    from precision_roi import _make_winding_consistent_open
    mw = trimesh.Trimesh(np.asarray(V, dtype=np.float64), np.asarray(F, dtype=np.int64), process=True, validate=False)
    mw.update_faces(mw.nondegenerate_faces(height=1e-10))
    mw.merge_vertices()
    mw.update_faces(mw.unique_faces())
    mw.remove_unreferenced_vertices()
    Vm, Fm = np.asarray(mw.vertices, dtype=np.float64), np.asarray(mw.faces, dtype=np.int64)
    for _ in range(14):
        if len(Fm) < 4:
            break
        # Drop non-manifold edges (count > 2)
        e0 = np.sort(Fm[:, [0, 1]], axis=1)
        e1 = np.sort(Fm[:, [1, 2]], axis=1)
        e2 = np.sort(Fm[:, [2, 0]], axis=1)
        k0 = (e0[:, 0].astype(np.uint64) << np.uint64(32)) | e0[:, 1].astype(np.uint64)
        k1 = (e1[:, 0].astype(np.uint64) << np.uint64(32)) | e1[:, 1].astype(np.uint64)
        k2 = (e2[:, 0].astype(np.uint64) << np.uint64(32)) | e2[:, 1].astype(np.uint64)
        uk, cnt = np.unique(np.concatenate([k0, k1, k2]), return_counts=True)
        if np.any(cnt > 2):
            bad_k = uk[cnt > 2]
            keep = ~(np.isin(k0, bad_k) | np.isin(k1, bad_k) | np.isin(k2, bad_k))
            if keep.sum() >= 4:
                mc = trimesh.Trimesh(Vm, Fm[keep], process=True, validate=False)
                mc.update_faces(mc.nondegenerate_faces(height=1e-10))
                mc.remove_unreferenced_vertices()
                Vm, Fm = np.asarray(mc.vertices, dtype=np.float64), np.asarray(mc.faces, dtype=np.int64)
                continue
        # Drop bowtie / dangling boundary verts (open degree != 2)
        e = np.sort(np.vstack([Fm[:, [0, 1]], Fm[:, [1, 2]], Fm[:, [2, 0]]]), axis=1)
        ue, c = np.unique(e, axis=0, return_counts=True)
        oe = ue[c == 1]
        if len(oe) == 0:
            break
        deg = np.bincount(oe.ravel(), minlength=len(Vm))
        bad_v = np.where((deg > 0) & (deg != 2))[0]
        if len(bad_v) == 0:
            break
        keep_f = ~np.isin(Fm, bad_v).any(axis=1)
        if keep_f.sum() < 4:
            break
        mc2 = trimesh.Trimesh(Vm, Fm[keep_f], process=True, validate=False)
        comps = [cc for cc in mc2.split(only_watertight=False) if len(cc.faces) >= 4]
        if not comps:
            break
        mc2 = max(comps, key=lambda cc: cc.area)
        mc2.update_faces(mc2.nondegenerate_faces(height=1e-10))
        mc2.remove_unreferenced_vertices()
        Vm, Fm = np.asarray(mc2.vertices, dtype=np.float64), np.asarray(mc2.faces, dtype=np.int64)
    Fm = _make_winding_consistent_open(Fm)
    return Vm, Fm


def _trim_sheet_qem_clean(V: np.ndarray, F: np.ndarray, target_tris: int, min_tris: int = 400) -> tuple[np.ndarray, np.ndarray]:
    """Fast open-sheet QEM decimation with strict 0-defect topology validation."""
    V0 = np.asarray(V, dtype=np.float64)
    F0 = np.asarray(F, dtype=np.int64)
    tgt = max(int(min_tris), int(target_tris))
    if len(F0) <= tgt or tgt >= int(len(F0) * 0.94):
        return V0, F0
    for agg in (5, 6, 7):
        try:
            Vs, Fs = fast_simplification.simplify(V0.astype(np.float32), F0.astype(np.int32), target_count=tgt, agg=agg)
            Vc, Fc = _prune_open_sheet_clean(Vs, Fs)
            if len(Fc) < min_tris or len(Fc) >= int(len(F0) * 0.96):
                continue
            dv, df, oe_n, nm_n, bb_n, _ = open_sheet_topology_stats(Vc, Fc, count_comps=False)
            if dv == 0 and df == 0 and nm_n == 0 and bb_n == 0 and oe_n > 0:
                return Vc, Fc
        except Exception:
            continue
    return V0, F0


def _trim_solid_per_comp_mm(
    V: np.ndarray,
    F: np.ndarray,
    sid: str,
    cat: str,
    tol_mm: float,
    min_tris: int,
    max_tris: int | None = None,
    vol_keep_frac: float = 0.85,
) -> tuple[np.ndarray, np.ndarray]:
    """Simplify watertight single- or multi-component solids at mm scale via manifold3d (fallback: QEM per comp)."""
    import manifold3d
    V0 = np.asarray(V, dtype=np.float64)
    F0 = np.asarray(F, dtype=np.int64)
    if len(F0) <= min_tris:
        return V0, F0
    m0 = trimesh.Trimesh(V0, F0, process=False, validate=False)
    comps = m0.split(only_watertight=False)
    if not comps:
        return V0, F0
    tols = [tol_mm]
    if max_tris is not None:
        tols.extend([tol_mm * 1.6, tol_mm * 2.4, tol_mm * 3.6, tol_mm * 5.2])
    best = (V0, F0)
    for t_cur in tols:
        out_parts: list[tuple[np.ndarray, np.ndarray]] = []
        ok_all = True
        for i, c in enumerate(comps):
            Vc = np.asarray(c.vertices, dtype=np.float64)
            Fc = np.asarray(c.faces, dtype=np.int64)
            orig_vol = max(abs(float(c.volume)), 1e-12)
            # Only attempt simplify if component has meaningful tris
            if len(Fc) <= 80:
                out_parts.append((Vc, Fc))
                continue
            cand_ok = None
            try:
                mm = manifold3d.Manifold(manifold3d.Mesh(np.asarray(Vc * 1000.0, np.float32), np.asarray(Fc, np.uint32)))
                if mm.status() == manifold3d.Error.NoError:
                    om = mm.simplify(float(t_cur)).to_mesh()
                    if len(om.tri_verts) >= 16:
                        cm = trimesh.Trimesh(np.asarray(om.vert_properties[:, :3], np.float64) * 0.001, np.asarray(om.tri_verts, np.int64), process=True, validate=False)
                        if cm.is_watertight and abs(float(cm.volume)) >= vol_keep_frac * orig_vol:
                            if cm.volume < 0:
                                cm.faces = cm.faces[:, ::-1].copy()
                            if is_strictly_welded_manifold_watertight(cm):
                                cand_ok = (np.asarray(cm.vertices, np.float64), np.asarray(cm.faces, np.int64))
            except Exception:
                cand_ok = None
            if cand_ok is None and max_tris is not None and len(Fc) > 200:
                # Per-component QEM + strict repair fallback (keeps multi-component muscles lean!)
                tgt_c = max(64, int(len(Fc) * max(0.16, float(max_tris) / max(len(F0), 1))))
                try:
                    Vs, Fs = fast_simplification.simplify(np.asarray(Vc, np.float32), np.asarray(Fc, np.int32), target_count=tgt_c, agg=5)
                    Vr, Fr = repair_to_watertight_solid(Vs, Fs, f'{sid}_c{i}', cat, tgt_c, allow_remesh=False)
                    cm = trimesh.Trimesh(Vr, Fr, process=False, validate=False)
                    if is_strictly_welded_manifold_watertight(cm) and abs(float(cm.volume)) >= max(0.55, vol_keep_frac - 0.08) * orig_vol:
                        if cm.volume < 0:
                            Fr = Fr[:, ::-1].copy()
                        cand_ok = (Vr, Fr)
                except Exception:
                    cand_ok = None
            if cand_ok is None:
                # Keep original clean component
                cand_ok = (Vc, Fc if c.volume >= 0 else Fc[:, ::-1].copy())
            out_parts.append(cand_ok)
        Va, Fa = _combine_meshes(out_parts)
        ma = trimesh.Trimesh(Va, Fa, process=False, validate=False)
        if ok_all and is_strictly_welded_manifold_watertight(ma) and len(Fa) >= min_tris:
            best = (Va, Fa)
            if max_tris is None or len(Fa) <= max_tris:
                break
        elif max_tris is not None and len(Fa) < len(best[1]):
            if is_strictly_welded_manifold_watertight(ma) and len(Fa) >= min_tris:
                best = (Va, Fa)
    return best


def _make_offroi_subdivide_refine(
    entries: dict[str, dict[str, Any]],
    pod: str,
    bone_target_p95: float = 4.6,
    sheet_target_p95: float = 6.2,
    bone_trim_candidates: dict[str, tuple[float, int, int | None]] | None = None,
    sheet_trim_candidates: dict[str, tuple[int, int]] | None = None,
    extra_trim_candidates: dict[str, tuple[float, int, bool, int | None]] | None = None,
) -> list[str]:
    """Two-tier Wave D optimization: trim ultra-dense bloaters safely, then PN-Hermite refine ROI-25/14 & off-ROI."""
    notes: list[str] = []
    roi25 = get_pod_roi_filter_fn(pod, 25.0)
    roi14 = get_pod_roi_filter_fn(pod, 14.0)

    def _edge_stats(V: np.ndarray, F: np.ndarray, roi_fn=None) -> tuple[float, float, int]:
        edges_u, _, _, _, _ = _unique_undirected_edges(F)
        if roi_fn is not None:
            in_v = roi_fn(V)
            if not np.any(in_v):
                return 0.0, 0.0, 0
            em = in_v[edges_u[:, 0]] | in_v[edges_u[:, 1]]
            edges_u = edges_u[em]
            if len(edges_u) == 0:
                return 0.0, 0.0, 0
        lens = np.linalg.norm(V[edges_u[:, 0]] - V[edges_u[:, 1]], axis=1) * 1000.0
        return float(np.percentile(lens, 95.0)), float(lens.max()), int(len(lens))

    # 1. Safe simplification of bloated meshes
    if extra_trim_candidates:
        for sid, (tol_mm, min_tris, is_sh, max_tris) in extra_trim_candidates.items():
            if sid not in entries:
                continue
            ent = entries[sid]
            V0, F0 = ent['V'], ent['F']
            if len(F0) <= min_tris:
                continue
            if is_sh:
                V1, F1 = _trim_sheet_qem_clean(V0, F0, max_tris or min_tris, min_tris)
            else:
                V1, F1 = _trim_solid_per_comp_mm(V0, F0, sid, ent['category'], tol_mm, min_tris, max_tris)
            if len(F1) < int(len(F0) * 0.96):
                ent['V'], ent['F'] = V1, F1
                _clear_attrs_for_rebake(ent)
                notes.append(f'trim {sid}: {len(F0)}->{len(F1)}')

    if bone_trim_candidates:
        for sid, (tol_mm, min_tris, max_tris) in bone_trim_candidates.items():
            if sid not in entries:
                continue
            ent = entries[sid]
            V0, F0 = ent['V'], ent['F']
            if len(F0) <= min_tris:
                continue
            V1, F1 = _trim_solid_per_comp_mm(V0, F0, sid, ent['category'], tol_mm, min_tris, max_tris)
            if len(F1) < int(len(F0) * 0.96):
                ent['V'], ent['F'] = V1, F1
                _clear_attrs_for_rebake(ent)
                notes.append(f'trim_bone {sid}: {len(F0)}->{len(F1)}')

    if sheet_trim_candidates:
        for sid, (tgt_tris, min_tris) in sheet_trim_candidates.items():
            if sid not in entries:
                continue
            ent = entries[sid]
            V0, F0 = ent['V'], ent['F']
            if len(F0) <= min_tris:
                continue
            V1, F1 = _trim_sheet_qem_clean(V0, F0, tgt_tris, min_tris)
            if len(F1) < int(len(F0) * 0.96):
                ent['V'], ent['F'] = V1, F1
                _clear_attrs_for_rebake(ent)
                notes.append(f'trim_sheet {sid}: {len(F0)}->{len(F1)}')

    # 1b. Smart ROI-safe trim of non-bone/non-sheet bloaters (keeps tri floors & avoids ROI re-expansion!)
    fine_cats_t = {'ligament', 'artery', 'vein', 'nerve'}
    other_solid_t = {'brain', 'gland', 'airway', 'cartilage', 'eye', 'capsule', 'meninges', 'bursa', 'fat', 'fluid_viscus', 'node'}
    for sid, ent in list(entries.items()):
        if sid == 'skin' or ent['primitiveType'] == 'acoustic_sheet':
            continue
        cat = ent['category']
        if cat in ('bone', 'skin', 'lung', 'pleura') or sid in ('ext_intercostal', 'ext_intercostal_l', 'sternothyroid', 'sternothyroid_l'):
            continue
        V0, F0 = ent['V'], ent['F']
        if cat == 'muscle' and len(F0) > 2200:
            accepted = False
            for tol_m in (0.28, 0.16, 0.08):
                V1, F1 = _trim_solid_per_comp_mm(V0, F0, sid, cat, tol_m, 1300, 2200 if tol_m >= 0.25 else None)
                if len(F1) < int(len(F0) * 0.90):
                    p25, _, c25 = _edge_stats(V1, F1, roi25)
                    p14, _, c14 = _edge_stats(V1, F1, roi14)
                    if (c25 == 0 or p25 <= 3.92) and (c14 == 0 or p14 <= 3.92):
                        ent['V'], ent['F'] = V1, F1
                        _clear_attrs_for_rebake(ent)
                        notes.append(f'smart_mus {sid}: {len(F0)}->{len(F1)}')
                        accepted = True
                        break
            if not accepted and len(F0) > 4200:
                # Simplify + targeted ROI-25/14 polish if net face count drops >= 20%
                V1, F1 = _trim_solid_per_comp_mm(V0, F0, sid, cat, 0.30, 1400, min(6500, int(len(F0) * 0.48)))
                if len(F1) < int(len(F0) * 0.78):
                    for rf in (roi25, roi14):
                        p, _, c = _edge_stats(V1, F1, rf)
                        if c > 0 and p > 3.94:
                            V1, F1 = _roi_adaptive_subdivide_obb(V1, F1, rf, target_p95_mm=3.84, max_edge_mm=None, max_verts=20000, is_sheet=False)
                    if len(F1) < int(len(F0) * 0.85):
                        ent['V'], ent['F'] = V1, F1
                        _clear_attrs_for_rebake(ent)
                        notes.append(f'smart_mus_r {sid}: {len(F0)}->{len(F1)}')
        elif cat in fine_cats_t and len(F0) > 1500 and ent['primitiveType'] != 'analytic_sheet' and ent['primitiveType'] != 'analytic_tube':
            is_big_multi = sid in ('hand_nerves_distal', 'hand_nerves_distal_l', 'hand_veins', 'hand_veins_l', 'intercostal_n', 'intercostal_n_l')
            if sid.startswith(('median_n', 'ulnar_n', 'radial_n', 'vagus_n', 'mcn', 'ijv', 'cca', 'bp_', 'phrenic_n', 'dorsal_scap', 'long_thor', 'subclavian', 'sbrn', 'pin_n', 'ain_n', 'recurrent_thenar')):
                continue
            cap_f = 1350 if not is_big_multi else 4200
            tol_f = 0.32 if not is_big_multi else 1.25
            vkf = 0.82 if not is_big_multi else 0.58
            V1, F1 = _trim_solid_per_comp_mm(V0, F0, sid, cat, tol_f, 700, cap_f, vol_keep_frac=vkf)
            if len(F1) < int(len(F0) * 0.92):
                ent['V'], ent['F'] = V1, F1
                _clear_attrs_for_rebake(ent)
                notes.append(f'smart_fine {sid}: {len(F0)}->{len(F1)}')
        elif cat in other_solid_t and len(F0) > 2000:
            V1, F1 = _trim_solid_per_comp_mm(V0, F0, sid, cat, 0.38, 720, 1850)
            if len(F1) < int(len(F0) * 0.92):
                ent['V'], ent['F'] = V1, F1
                _clear_attrs_for_rebake(ent)
                notes.append(f'smart_oth {sid}: {len(F0)}->{len(F1)}')

    # 2. Enforce ROI-25 & ROI-14 budgets via _roi_adaptive_subdivide_obb
    for sid, ent in list(entries.items()):
        cat = ent['category']
        if sid == 'skin' or cat == 'skin':
            continue
        prim = ent['primitiveType']
        is_sh = (prim == 'acoustic_sheet')
        is_pl = sid.startswith('parietal_pleura') or sid.startswith('lung_') or cat == 'lung'
        is_mus = (cat == 'muscle')
        if not (cat == 'bone' or is_sh or is_pl or is_mus):
            continue
        V, F = ent['V'], ent['F']
        changed = False
        for rf in (roi25, roi14):
            p95, emax, cnt = _edge_stats(V, F, rf)
            if cnt == 0:
                continue
            if cat == 'bone' and (p95 > 1.79 or emax > 2.98):
                V, F = _roi_adaptive_subdivide_obb(V, F, rf, target_p95_mm=1.76, max_edge_mm=2.94, max_verts=62000, is_sheet=False)
                changed = True
            elif is_sh and p95 > 1.98:
                V, F = _roi_adaptive_subdivide_obb(V, F, rf, target_p95_mm=1.95, max_edge_mm=None, max_verts=60000, is_sheet=True)
                changed = True
            elif is_pl and p95 > 2.48:
                V, F = _roi_adaptive_subdivide_obb(V, F, rf, target_p95_mm=2.42, max_edge_mm=None, max_verts=50000, is_sheet=False)
                changed = True
            elif is_mus and p95 > 3.96:
                V, F = _roi_adaptive_subdivide_obb(V, F, rf, target_p95_mm=3.86, max_edge_mm=None, max_verts=48000, is_sheet=False)
                changed = True
        if changed:
            ent['V'], ent['F'] = V, F
            _clear_attrs_for_rebake(ent)
            notes.append(f'roi_refine {sid}: F={len(F)}')

    # 3. Enforce off-ROI global p95 budgets: ALL bones <= 4.8 mm, ALL sheets <= 6.5 mm
    for sid, ent in list(entries.items()):
        cat = ent['category']
        if sid == 'skin' or cat == 'skin':
            continue
        is_sh = (ent['primitiveType'] == 'acoustic_sheet')
        if cat != 'bone' and not is_sh:
            continue
        V, F = ent['V'], ent['F']
        p95, _, _ = _edge_stats(V, F, None)
        tgt = bone_target_p95 if cat == 'bone' else sheet_target_p95
        limit = 4.78 if cat == 'bone' else 6.46
        if p95 > limit:
            all_fn = lambda pts: np.ones(len(pts), dtype=bool)
            V2, F2 = _roi_adaptive_subdivide_obb(V, F, all_fn, target_p95_mm=tgt, max_edge_mm=None, max_verts=56000, is_sheet=is_sh, max_iters=8)
            p95_after, _, _ = _edge_stats(V2, F2, None)
            if p95_after < p95:
                ent['V'], ent['F'] = V2, F2
                _clear_attrs_for_rebake(ent)
                notes.append(f'offroi {sid}: {p95:.2f}->{p95_after:.2f}mm (F={len(F2)})')

    return notes


# ---------------------------------------------------------------------------
# Pod 1: head_face
# ---------------------------------------------------------------------------
def _classify_lobe(nm: str) -> str | None:
    low = nm.lower()
    if any(k in low for k in ('white matter', 'lateral ventricle', 'thalamus', 'caudate', 'lentiform', 'putamen', 'globus pallidus')):
        return None
    if any(k in low for k in ('cingulate', 'hippocampus', 'amygdaloid', 'fornix', 'stria terminalis', 'parahippocampal')):
        return 'cingulate_limbic_cortex'
    if any(k in low for k in ('insula', 'circular sulcus')):
        return 'insula_cortex'
    if any(k in low for k in ('calcarine', 'cuneus', 'lingual', 'lunate', 'occipital pole', 'superior occipital', 'lateral occipital', 'inferior occipital', 'anterior occipital', 'parieto-occipital', 'transverse occipital')):
        return 'occipital_cortex'
    if any(k in low for k in ('precentral', 'frontal', 'orbital', 'straight gyrus', 'olfactory', 'paracentral')):
        return 'frontal_cortex'
    if any(k in low for k in ('postcentral', 'parietal', 'precuneus', 'supramarginal', 'angular', 'subparietal', 'intraparietal', 'central sulcus', 'jensen')):
        return 'parietal_cortex'
    if any(k in low for k in ('temporal', 'occipitotemporal', 'collateral', 'lat_fis')):
        return 'temporal_cortex'
    return 'temporal_cortex'


def build_head_face(delta: DeltaStore) -> tuple[dict[str, Any], dict[str, dict[str, Any]], dict[str, Any]]:
    pod = 'head_face'
    origin_b = np.asarray(POD_SPECS[pod]['origin_blender'], dtype=np.float64)
    manifest, entries = _load_backup_pod(pod)
    curves_map = _load_backup_curves(pod)
    meta_out: dict[str, dict[str, Any]] = {}
    notes: list[str] = []

    # ---- Wave A.1: epicranial_aponeurosis_l (acoustic_sheet) ----
    if delta.has('Epicranial aponeurosis.l'):
        Ve, Fe, _ = delta.mesh_three('Epicranial aponeurosis.l', pod)
        # Head center slightly below vault centroid so radial dot picks the outer galeal surface
        c_ref = np.array([0.00, 0.03, -0.01], dtype=np.float64)
        V_s, F_s, attrs_s, ex_s = _clean_open_sheet_from_solid_outer(Ve, Fe, c_ref, thickness_mm=0.68, anisotropy=0.88, max_tris=9000)
        ex_s['continuityId'] = 'galea_cont_l'
        ex_s['layerRole'] = 'standalone'
        entries['epicranial_aponeurosis_l'] = _build_entry(
            'epicranial_aponeurosis_l', 'Epicranial aponeurosis (galea) (L)', 'fascia', 'acoustic_sheet', 'none',
            V_s, F_s, attrs_in=attrs_s, extras_extra=ex_s, note='Wave A Z-Anatomy outer galeal sheet (L)',
        )
        meta_out[f'{pod}:epicranial_aponeurosis_l'] = _make_meta(
            'z_anatomy_direct', 'Epicranial aponeurosis.l', ['Epicranial aponeurosis.l'],
            delta.ta2_of(['Epicranial aponeurosis.l']), None, 'standalone', 'acoustic_sheet', 'none', delta.license_of(['Epicranial aponeurosis.l']),
        )
        notes.append(f'added epicranial_aponeurosis_l F={len(F_s)}')

    # ---- Wave A.2: brain_cerebrum_r/l + 6 bilateral cortical lobes ----
    for side, col_key, hem_label, parent_id in (
        ('r', 'rightHemisphereObjects', 'Right cerebral hemisphere', 'brain_cerebrum_r'),
        ('l', 'leftHemisphereObjects', 'Left cerebral hemisphere', 'brain_cerebrum_l'),
    ):
        hem_objs: list[str] = list(delta.doc[col_key])
        cortex_objs = [n for n in hem_objs if 'white matter' not in n.lower() and 'lateral ventricle' not in n.lower()]
        all_parts = [delta.mesh_three(nm, pod) for nm in cortex_objs]
        # Clean watertight hemispheric composite from the 73-object recursive hemisphere collection
        Vh, Fh, _ = _repair_parts_to_solid(all_parts, parent_id, 'brain', min_tris=2400, max_tris=7200, use_sdf_union=True, sdf_h=0.0028)
        cx = float((Vh.min(axis=0)[0] + Vh.max(axis=0)[0]) * 0.5)
        if side == 'r' and cx >= 0.0:
            raise RuntimeError(f'brain_cerebrum_r center[0] must be < 0, got {cx}')
        if side == 'l' and cx <= 0.0:
            raise RuntimeError(f'brain_cerebrum_l center[0] must be > 0, got {cx}')
        entries[parent_id] = _build_entry(
            parent_id, f'Cerebral hemisphere ({side.upper()})', 'brain', 'volumetric_solid', 'none',
            Vh, Fh, extras_extra={'layerRole': 'parent_composite'},
            note=f'Wave A rebuilt from {len(hem_objs)} recursive delta hemisphere objects',
        )
        meta_out[f'{pod}:{parent_id}'] = _make_meta(
            'z_anatomy_grouped', hem_label, hem_objs, delta.ta2_of(hem_objs), None,
            'parent_composite', 'volumetric_solid', 'none', 'CC BY-SA 4.0',
        )
        notes.append(f'rebuilt {parent_id} F={len(Fh)} cx={cx:.4f} src={len(hem_objs)}')

        buckets: dict[str, list[str]] = {
            'frontal_cortex': [], 'parietal_cortex': [], 'temporal_cortex': [],
            'occipital_cortex': [], 'insula_cortex': [], 'cingulate_limbic_cortex': [],
        }
        for nm in hem_objs:
            lk = _classify_lobe(nm)
            if lk is not None:
                buckets[lk].append(nm)
        for lkey, lnames in buckets.items():
            if not lnames:
                continue
            lsid = f'{lkey}_{side}'
            lparts = [delta.mesh_three(nm, pod) for nm in lnames]
            sdf_step = 0.0020 if lkey in ('insula_cortex', 'cingulate_limbic_cortex') else 0.0026
            Vl, Fl, _ = _repair_parts_to_solid(lparts, lsid, 'brain', min_tris=800, max_tris=2200, use_sdf_union=True, sdf_h=sdf_step)
            pretty = lkey.replace('_', ' ').title()
            entries[lsid] = _build_entry(
                lsid, f'{pretty} ({side.upper()})', 'brain', 'volumetric_solid', 'none',
                Vl, Fl, extras_extra={'parentOrganId': parent_id, 'layerRole': 'child_subdivision'},
                note=f'Wave A lobar division from {len(lnames)} delta objects',
            )
            meta_out[f'{pod}:{lsid}'] = _make_meta(
                'z_anatomy_grouped', lnames[0], lnames, delta.ta2_of(lnames), parent_id,
                'child_subdivision', 'volumetric_solid', 'none', 'CC BY-SA 4.0',
            )
            notes.append(f'added {lsid} F={len(Fl)} src={len(lnames)}')

    # ---- Wave A.3: Real Z-Anatomy cerebral arterial curves ----
    cerebral_specs: list[tuple[str, str, list[str], int, int]] = [
        ('mca_r', 'Middle cerebral artery M1 (R)', ['Middle cerebral artery (M1-segment).r'], 760, 1400),
        ('mca_l', 'Middle cerebral artery M1 (L)', ['Middle cerebral artery (M1-segment).l'], 760, 1400),
        ('mca_m2_r', 'Middle cerebral artery M2 insular (R)', ['Insular branches of middle cerebral artery (M2).r'], 760, 1500),
        ('mca_m2_l', 'Middle cerebral artery M2 insular (L)', ['Insular branches of middle cerebral artery (M2-segment).l'], 760, 1500),
        ('mca_m3_r', 'Middle cerebral artery M3 opercular (R)', ['Middle cerebral artery (M3-segment).r'], 760, 1500),
        ('mca_m3_l', 'Middle cerebral artery M3 opercular (L)', ['Middle cerebral artery (M3 segment).l'], 760, 1500),
        ('aca_r', 'Anterior cerebral artery (R)', ['Anterior cerebral artery.r'], 760, 1400),
        ('aca_l', 'Anterior cerebral artery (L)', ['Anterior cerebral artery.l'], 760, 1400),
        ('pericallosal_a_r', 'Pericallosal artery (R)', ['Pericallosal artery.r'], 800, 1800),
        ('pericallosal_a_l', 'Pericallosal artery (L)', ['Pericallosal artery.l'], 800, 1800),
        ('callosomarginal_a_r', 'Callosomarginal artery (R)', ['Callosomarginal artery.r', 'Frontal branches of callosomarginal artery.r'], 800, 1800),
        ('callosomarginal_a_l', 'Callosomarginal artery (L)', ['Callosomarginal artery.l', 'Frontal branches of callosomarginal artery.l'], 800, 1800),
        ('pca_r', 'Posterior cerebral artery (R)', ['Posterior cerebral artery.r'], 800, 1800),
        ('pca_l', 'Posterior cerebral artery (L)', ['Posterior cerebral artery.l'], 800, 1800),
        ('pcoma_r', 'Posterior communicating artery (R)', ['Posterior communicating artery.r'], 720, 1200),
        ('pcoma_l', 'Posterior communicating artery (L)', ['Posterior communicating artery.l'], 720, 1200),
        ('basilar_a', 'Basilar artery', ['Basilar artery'], 720, 1400),
        ('sca_cerebellar_a_r', 'Superior cerebellar artery (R)', ['Superior cerebellar artery.r'], 800, 1600),
        ('sca_cerebellar_a_l', 'Superior cerebellar artery (L)', ['Superior cerebellar artery.l'], 800, 1600),
        ('aica_a_r', 'Anterior inferior cerebellar artery (R)', ['Anterior inferior cerebellar artery.r'], 760, 1400),
        ('aica_a_l', 'Anterior inferior cerebellar artery (L)', ['Anterior inferior cerebellar artery.l'], 760, 1400),
        ('pica_a_r', 'Posterior inferior cerebellar artery (R)', ['Posterior inferior cerebellar artery.r'], 800, 1800),
        ('pica_a_l', 'Posterior inferior cerebellar artery (L)', ['Posterior inferior cerebellar artery.l'], 800, 1800),
        ('lenticulostriate_a_r', 'Lenticulostriate arteries (R)', ['Proximal lateral striate branches.r', 'Distal lateral striate branches.r'], 800, 1800),
        ('lenticulostriate_a_l', 'Lenticulostriate arteries (L)', ['Proximal lateral striate branches.l', 'Distal lateral striate branches.l'], 800, 1800),
        ('pontine_aa_r', 'Pontine branches of basilar artery (R)', ['Medial pontine branches of basilar artery.r', 'Lateral pontine branches of basilar artery.r'], 800, 1600),
        ('pontine_aa_l', 'Pontine branches of basilar artery (L)', ['Medial pontine branches of basilar artery.l', 'Lateral pontine branches of basilar artery.l'], 800, 1600),
    ]
    for sid, label, src_nms, min_t, max_t in cerebral_specs:
        sps_three: list[tuple[np.ndarray, np.ndarray]] = []
        for nm in src_nms:
            for P_mm, R_mm in delta.eval_curve_splines_mm(nm):
                sps_three.append((_master_mm_to_three(P_mm, origin_b), R_mm))
        Vt, Ft, at = _build_multi_spline_tube(sps_three, min_tris=min_t, max_tris=max_t, disp_floor_mm=0.28)
        entries[sid] = _build_entry(
            sid, label, 'artery', 'analytic_tube', 'artery', Vt, Ft, attrs_in=at,
            extras_extra={'layerRole': 'standalone'}, note=f'Wave A real Z-Anatomy curve: {src_nms[0]}',
        )
        curves_map[sid] = _curve_struct_from_splines_three(
            sid, label, 'artery', 'artery', f'z_anatomy_curve:{src_nms[0]}',
            [(p, r, None) for p, r in sps_three], origin_b,
        )
        meta_out[f'{pod}:{sid}'] = _make_meta(
            'z_anatomy_direct' if len(src_nms) == 1 else 'z_anatomy_grouped',
            src_nms[0], src_nms, delta.ta2_of(src_nms), None, 'standalone', 'analytic_tube', 'artery', delta.license_of(src_nms),
        )

    # acoma is a MESH in Startup.blend -> derive clean analytic_tube centerline along its X span
    if delta.has('Anterior communicating artery'):
        Va, Fa, _ = delta.mesh_three('Anterior communicating artery', pod)
        xs = np.linspace(float(Va[:, 0].min()) + 0.0002, float(Va[:, 0].max()) - 0.0002, 7)
        c_pts = []
        for xv in xs:
            sl = Va[np.abs(Va[:, 0] - xv) < 0.0009]
            if len(sl) == 0:
                sl = Va
            c_pts.append([xv, float(sl[:, 1].mean()), float(sl[:, 2].mean())])
        P_ac = np.asarray(c_pts, dtype=np.float64)
        R_ac = np.full(len(P_ac), 0.65, dtype=np.float64)
        Vt, Ft, at = _build_multi_spline_tube([(P_ac, R_ac)], min_tris=720, max_tris=1200)
        entries['acoma'] = _build_entry(
            'acoma', 'Anterior communicating artery', 'artery', 'analytic_tube', 'artery', Vt, Ft, attrs_in=at,
            extras_extra={'layerRole': 'standalone'}, note='Wave A Z-Anatomy AComA mesh centerline tube',
        )
        curves_map['acoma'] = _curve_struct_from_splines_three(
            'acoma', 'Anterior communicating artery', 'artery', 'artery', 'z_anatomy_curve:Anterior communicating artery',
            [(P_ac, R_ac, None)], origin_b,
        )
        meta_out[f'{pod}:acoma'] = _make_meta(
            'z_anatomy_direct', 'Anterior communicating artery', ['Anterior communicating artery'],
            delta.ta2_of(['Anterior communicating artery']), None, 'standalone', 'analytic_tube', 'artery',
            delta.license_of(['Anterior communicating artery']),
        )

    # ---- Wave B: brainstem, thalamus_basal, transverse_sigmoid_sinus splits ----
    # Keep parent IDs intact!
    if 'brainstem' in entries:
        entries['brainstem']['extras']['layerRole'] = 'parent_composite'
        entries['brainstem']['layerRole'] = 'parent_composite'
    bs_splits = [
        ('midbrain', 'Midbrain', ['Midbrain.r', 'Midbrain.l', 'Base of peduncle.r', 'Base of peduncle.l'], 1200, 3200),
        ('pons', 'Pons', ['Pons.r', 'Pons.l'], 1200, 3000),
        ('medulla_oblongata', 'Medulla oblongata', ['Medulla oblongata.r', 'Medulla oblongata.l', 'Olive.r', 'Olive.l', 'Pyramid of medulla oblongata.r', 'Pyramid of medulla oblongata.l'], 1200, 3000),
    ]
    for sid, label, nms, mn, mx in bs_splits:
        parts = [delta.mesh_three(n, pod) for n in nms if delta.has(n)]
        Vs, Fs, _ = _repair_parts_to_solid(parts, sid, 'brain', min_tris=mn, max_tris=mx, use_sdf_union=True, sdf_h=0.0014)
        entries[sid] = _build_entry(
            sid, label, 'brain', 'volumetric_solid', 'none', Vs, Fs,
            extras_extra={'parentOrganId': 'brainstem', 'layerRole': 'child_subdivision'},
        )
        meta_out[f'{pod}:{sid}'] = _make_meta(
            'z_anatomy_grouped', nms[0], nms, delta.ta2_of(nms), 'brainstem',
            'child_subdivision', 'volumetric_solid', 'none', delta.license_of(nms),
        )

    for side in ('r', 'l'):
        parent_tb = f'thalamus_basal_{side}'
        if parent_tb in entries:
            entries[parent_tb]['extras']['layerRole'] = 'parent_composite'
            entries[parent_tb]['layerRole'] = 'parent_composite'
        tb_splits = [
            (f'thalamus_{side}', f'Thalamus ({side.upper()})', [f'Thalamus.{side}'], 720, 1800, False),
            (f'caudate_nucleus_{side}', f'Caudate nucleus ({side.upper()})', [f'Caudate nucleus.{side}'], 720, 2200, False),
            (f'lentiform_putamen_pallidum_{side}', f'Lentiform nucleus / putamen / globus pallidus ({side.upper()})', [f'Lentiform nucleus.{side}', f'Putamen.{side}', f'Globus pallidus.{side}'], 1000, 2600, True),
        ]
        for sid, label, nms, mn, mx, sdf_u in tb_splits:
            parts = [delta.mesh_three(n, pod) for n in nms if delta.has(n)]
            Vs, Fs, _ = _repair_parts_to_solid(parts, sid, 'brain', min_tris=mn, max_tris=mx, use_sdf_union=sdf_u, sdf_h=0.0013)
            entries[sid] = _build_entry(
                sid, label, 'brain', 'volumetric_solid', 'none', Vs, Fs,
                extras_extra={'parentOrganId': parent_tb, 'layerRole': 'child_subdivision'},
            )
            meta_out[f'{pod}:{sid}'] = _make_meta(
                'z_anatomy_direct' if len(nms) == 1 else 'z_anatomy_grouped',
                nms[0], nms, delta.ta2_of(nms), parent_tb, 'child_subdivision', 'volumetric_solid', 'none', delta.license_of(nms),
            )

        # Dural venous sinuses split + residual petrosal sinuses in parent transverse_sigmoid_sinus_{side}
        parent_ts = f'transverse_sigmoid_sinus_{side}'
        res_sps = []
        for nm in (f'Superior petrosal sinus.{side}', f'Inferior petrosal sinus.{side}'):
            if delta.has(nm):
                for P_mm, R_mm in delta.eval_curve_splines_mm(nm):
                    res_sps.append((_master_mm_to_three(P_mm, origin_b), R_mm))
        if res_sps:
            Vr, Fr, ar = _build_multi_spline_tube(res_sps, min_tris=680, max_tris=1200)
            entries[parent_ts] = _build_entry(
                parent_ts, f'Petrosal dural sinuses ({side.upper()})', 'vein', 'analytic_tube', 'vein', Vr, Fr, attrs_in=ar,
                extras_extra={'layerRole': 'parent_residual'}, note='Residual petrosal sinuses after transverse/sigmoid split',
            )
            meta_out[f'{pod}:{parent_ts}'] = _make_meta(
                'z_anatomy_grouped', f'Superior petrosal sinus.{side}',
                [f'Superior petrosal sinus.{side}', f'Inferior petrosal sinus.{side}'],
                delta.ta2_of([f'Superior petrosal sinus.{side}']), None, 'parent_residual', 'analytic_tube', 'vein',
                delta.license_of([f'Superior petrosal sinus.{side}']),
            )
        for sid, label, nm in (
            (f'transverse_sinus_{side}', f'Transverse sinus ({side.upper()})', f'Transverse sinus.{side}'),
            (f'sigmoid_sinus_{side}', f'Sigmoid sinus ({side.upper()})', f'Sigmoid sinus.{side}'),
        ):
            sps = [(_master_mm_to_three(P_mm, origin_b), R_mm) for P_mm, R_mm in delta.eval_curve_splines_mm(nm)]
            Vt, Ft, at = _build_multi_spline_tube(sps, min_tris=720, max_tris=1400)
            entries[sid] = _build_entry(
                sid, label, 'vein', 'analytic_tube', 'vein', Vt, Ft, attrs_in=at,
                extras_extra={'parentOrganId': parent_ts, 'layerRole': 'child_subdivision'},
            )
            curves_map[sid] = _curve_struct_from_splines_three(
                sid, label, 'vein', 'vein', f'z_anatomy_curve:{nm}',
                [(p, r, None) for p, r in sps], origin_b,
            )
            meta_out[f'{pod}:{sid}'] = _make_meta(
                'z_anatomy_direct', nm, [nm], delta.ta2_of([nm]), parent_ts,
                'child_subdivision', 'analytic_tube', 'vein', delta.license_of([nm]),
            )

    # ---- Wave C: 100% CLEAN-ROOM ear/CN VIII, zonular fibres, falx cerebelli ----
    # Anchored strictly to non-NC temporal bone / chorda tympani / pontomedullary landmarks!
    for side in ('r', 'l'):
        sx = -1.0 if side == 'r' else 1.0
        # Anchor mid-ear cavity right next to non-NC chorda_tympani & temporal_bone petrous ridge
        tb_key = 'temporal_bone' if side == 'r' else 'temporal_bone_l'
        ct_key = 'chorda_tympani' if side == 'r' else 'chorda_tympani_l'
        ct_c = entries[ct_key]['V'].mean(axis=0) if ct_key in entries else np.array([sx * 0.032, 0.005, 0.002])
        tb_v = entries[tb_key]['V']
        # Petrous ridge sits medially near temporal bone medial-posterior-inferior quadrant
        # CPA = dorsolateral pontomedullary angle
        cpa = np.array([sx * 0.015, 0.011, -0.015], dtype=np.float64)
        iam = np.array([sx * 0.025, 0.012, -0.012], dtype=np.float64)
        # Inner ear inside petrous temporal bone between IAM and middle ear
        vest_c = np.array([sx * 0.030, 0.012, -0.009], dtype=np.float64)
        coch_c = np.array([sx * 0.0285, 0.0115, -0.004], dtype=np.float64)
        # Middle ear cavity near chorda tympani (medial to EAM)
        tm_c = np.array([sx * 0.0385, 0.010, -0.006], dtype=np.float64)
        # Clamp strictly within temporal bone X/Y/Z bounds
        lo_tb, hi_tb = tb_v.min(axis=0) + 0.004, tb_v.max(axis=0) - 0.004
        vest_c = np.clip(vest_c, lo_tb, hi_tb)
        coch_c = np.clip(coch_c, lo_tb, hi_tb)
        tm_c = np.clip(tm_c, lo_tb, hi_tb)
        del ct_c

        # Clean-room CN VIII trunk + cochlear & vestibular divisions
        cn8_pts = np.array([cpa, 0.5 * (cpa + iam) + np.array([0, 0.0004, 0]), iam, 0.5 * (iam + vest_c) + np.array([0, 0.0002, 0.001])], dtype=np.float64)
        coch_n_pts = np.array([iam, 0.5 * (iam + coch_c) + np.array([0, -0.0003, 0.0008]), coch_c], dtype=np.float64)
        vest_n_pts = np.array([iam, 0.5 * (iam + vest_c) + np.array([0, 0.0006, -0.0005]), vest_c], dtype=np.float64)
        for sid, lbl, pts_n, r_n in (
            (f'vestibulocochlear_n_{side}', f'Vestibulocochlear nerve CN VIII ({side.upper()})', cn8_pts, [0.85, 0.80, 0.72, 0.65]),
            (f'cochlear_n_{side}', f'Cochlear nerve ({side.upper()})', coch_n_pts, [0.42, 0.36, 0.28]),
            (f'vestibular_n_{side}', f'Vestibular nerve ({side.upper()})', vest_n_pts, [0.44, 0.38, 0.30]),
        ):
            Vt, Ft, at = _build_multi_spline_tube([(pts_n, np.asarray(r_n))], min_tris=720, max_tris=1100)
            entries[sid] = _build_entry(
                sid, lbl, 'nerve', 'analytic_tube', 'none', Vt, Ft, attrs_in=at,
                extras_extra={'layerRole': 'standalone'}, note='Clean-room authored from non-NC temporal bone/CPA landmarks',
            )
            curves_map[sid] = _curve_struct_from_splines_three(
                sid, lbl, 'nerve', 'none', 'clean_room_vh_reference', [(pts_n, np.asarray(r_n), None)], origin_b,
            )
            meta_out[f'{pod}:{sid}'] = _make_meta(
                'original_authored_vh_reference', None, [], None, None, 'standalone', 'analytic_tube', 'none', 'original_authored',
            )

        # Clean-room cochlear & vestibular nuclei (dorsolateral pontomedullary junction)
        cn_nuc_c = np.array([sx * 0.0115, 0.0108, -0.0175], dtype=np.float64)
        vn_nuc_c = np.array([sx * 0.0095, 0.0122, -0.0185], dtype=np.float64)
        for sid, lbl, nc, nr in (
            (f'cochlear_nuclei_{side}', f'Cochlear nuclei ({side.upper()})', cn_nuc_c, (0.0022, 0.0020, 0.0020)),
            (f'vestibular_nuclei_{side}', f'Vestibular nuclei ({side.upper()})', vn_nuc_c, (0.0028, 0.0032, 0.0022)),
        ):
            Vn, Fn = _make_clean_ellipsoid(nc, nr, subdiv=3)
            entries[sid] = _build_entry(
                sid, lbl, 'brain', 'volumetric_solid', 'none', Vn, Fn,
                extras_extra={'layerRole': 'standalone'}, note='Clean-room authored dorsolateral pontomedullary nuclei',
            )
            meta_out[f'{pod}:{sid}'] = _make_meta(
                'original_authored_vh_reference', None, [], None, None, 'standalone', 'volumetric_solid', 'none', 'original_authored',
            )

        # Clean-room tympanic membrane (acoustic_sheet, 0.10 mm, concave elliptical cone)
        nu, nv = 12, 24
        grid = np.zeros((nu, nv + 1, 3), dtype=np.float64)
        # Normal facing laterally (sx) + slightly anterior & inferior
        n_tm = np.array([sx * 0.82, -0.35, 0.45], dtype=np.float64); n_tm /= np.linalg.norm(n_tm)
        u_tm = np.cross(n_tm, np.array([0.0, 1.0, 0.0])); u_tm /= np.linalg.norm(u_tm)
        v_tm = np.cross(n_tm, u_tm)
        # Use radial polar grid mapped to non-degenerate open annulus -> actually rectangular elliptical patch avoiding pole singularity!
        gx, gy = 13, 13
        tm_grid = np.zeros((gx, gy, 3), dtype=np.float64)
        for i in range(gx):
            for j in range(gy):
                a = -1.0 + 2.0 * i / (gx - 1)
                b = -1.0 + 2.0 * j / (gy - 1)
                # Shirley-Chiu square-to-disc mapping -> smooth disc with zero degenerate pole!
                r_disc = math.hypot(a, b)
                if r_disc > 1e-8:
                    if abs(a) > abs(b):
                        rr = a
                        th = (math.pi / 4.0) * (b / a)
                    else:
                        rr = b
                        th = (math.pi / 2.0) - (math.pi / 4.0) * (a / b)
                    du, dv = rr * math.cos(th), rr * math.sin(th)
                else:
                    du, dv = 0.0, 0.0
                cone = -0.0014 * (1.0 - math.hypot(du, dv))
                tm_grid[i, j] = tm_c + (du * 0.0042) * u_tm + (dv * 0.0048) * v_tm + cone * n_tm
        del grid
        Vt_s, Ft_s, at_s, ex_s = _grid_to_sheet(tm_grid, thickness_mm=0.10, anisotropy=0.72)
        ex_s['continuityId'] = f'tymp_memb_{side}'
        ex_s['layerRole'] = 'standalone'
        entries[f'tympanic_membrane_{side}'] = _build_entry(
            f'tympanic_membrane_{side}', f'Tympanic membrane ({side.upper()})', 'fascia', 'acoustic_sheet', 'none',
            Vt_s, Ft_s, attrs_in=at_s, extras_extra=ex_s, note='Clean-room 0.10 mm tympanic membrane anchored to temporal bone',
        )
        meta_out[f'{pod}:tympanic_membrane_{side}'] = _make_meta(
            'original_authored_vh_reference', None, [], None, None, 'standalone', 'acoustic_sheet', 'none', 'original_authored',
        )

        # Clean-room ossicles: malleus, incus, stapes (bone, >=300 tris watertight)
        umbo = tm_c - 0.0014 * n_tm
        mal_head = umbo + np.array([-sx * 0.0018, 0.0036, 0.0005])
        inc_body = mal_head + np.array([-sx * 0.0018, 0.0002, -0.0016])
        inc_lp = inc_body + np.array([-sx * 0.0016, -0.0030, -0.0006])
        oval_w = np.array([sx * 0.0322, 0.0114, -0.0080], dtype=np.float64)

        Vm_h, Fm_h = _make_clean_ellipsoid(mal_head, (0.0013, 0.0015, 0.0012), subdiv=2)
        Vm_m, Fm_m, _ = make_elliptical_tube_mesh(np.array([umbo, 0.5 * (umbo + mal_head), mal_head]), [0.45, 0.55, 0.70], [0.38, 0.48, 0.65], n_ring=10, min_tris=220)
        V_mal, F_mal, _ = _repair_parts_to_solid([(Vm_h, Fm_h, np.zeros(len(Fm_h), np.uint8)), (Vm_m, Fm_m, np.zeros(len(Fm_m), np.uint8))], f'malleus_{side}', 'bone', min_tris=420, use_sdf_union=True, sdf_h=0.00038)
        entries[f'malleus_{side}'] = _build_entry(f'malleus_{side}', f'Malleus ({side.upper()})', 'bone', 'volumetric_solid', 'none', V_mal, F_mal, extras_extra={'layerRole': 'standalone'}, note='Clean-room ossicle anchored to tympanic umbo')
        meta_out[f'{pod}:malleus_{side}'] = _make_meta('original_authored_vh_reference', None, [], None, None, 'standalone', 'volumetric_solid', 'none', 'original_authored')

        Vi_b, Fi_b = _make_clean_ellipsoid(inc_body, (0.0014, 0.0016, 0.0012), subdiv=2)
        Vi_l, Fi_l, _ = make_elliptical_tube_mesh(np.array([inc_body, 0.5 * (inc_body + inc_lp), inc_lp]), [0.65, 0.48, 0.35], [0.55, 0.42, 0.32], n_ring=10, min_tris=220)
        V_inc, F_inc, _ = _repair_parts_to_solid([(Vi_b, Fi_b, np.zeros(len(Fi_b), np.uint8)), (Vi_l, Fi_l, np.zeros(len(Fi_l), np.uint8))], f'incus_{side}', 'bone', min_tris=420, use_sdf_union=True, sdf_h=0.00038)
        entries[f'incus_{side}'] = _build_entry(f'incus_{side}', f'Incus ({side.upper()})', 'bone', 'volumetric_solid', 'none', V_inc, F_inc, extras_extra={'layerRole': 'standalone'}, note='Clean-room ossicle articulating malleus to stapes')
        meta_out[f'{pod}:incus_{side}'] = _make_meta('original_authored_vh_reference', None, [], None, None, 'standalone', 'volumetric_solid', 'none', 'original_authored')

        # Stapes: footplate + anterior/posterior crura + head
        st_fp = _make_clean_ellipsoid(oval_w, (0.00045, 0.00075, 0.00135), subdiv=2)
        cr_a = make_elliptical_tube_mesh(np.array([inc_lp, 0.5 * (inc_lp + oval_w) + np.array([0, 0, 0.0008]), oval_w + np.array([0, 0, 0.0009])]), 0.30, 0.30, n_ring=8, min_tris=120)[:2]
        cr_p = make_elliptical_tube_mesh(np.array([inc_lp, 0.5 * (inc_lp + oval_w) + np.array([0, 0, -0.0008]), oval_w + np.array([0, 0, -0.0009])]), 0.30, 0.30, n_ring=8, min_tris=120)[:2]
        V_stp, F_stp, _ = _repair_parts_to_solid([(st_fp[0], st_fp[1], np.zeros(len(st_fp[1]), np.uint8)), (cr_a[0], cr_a[1], np.zeros(len(cr_a[1]), np.uint8)), (cr_p[0], cr_p[1], np.zeros(len(cr_p[1]), np.uint8))], f'stapes_{side}', 'bone', min_tris=420, use_sdf_union=True, sdf_h=0.00032)
        entries[f'stapes_{side}'] = _build_entry(f'stapes_{side}', f'Stapes ({side.upper()})', 'bone', 'volumetric_solid', 'none', V_stp, F_stp, extras_extra={'layerRole': 'standalone'}, note='Clean-room stirrup ossicle anchored at oval window')
        meta_out[f'{pod}:stapes_{side}'] = _make_meta('original_authored_vh_reference', None, [], None, None, 'standalone', 'volumetric_solid', 'none', 'original_authored')

        # Clean-room cochlea (2.5-turn tapering spiral fluid_viscus)
        th_c = np.linspace(0.0, 2.5 * 2.0 * math.pi, 48)
        r_sp = np.linspace(0.0038, 0.0007, 48)
        ax_c = np.array([sx * 0.65, -0.25, 0.72], dtype=np.float64); ax_c /= np.linalg.norm(ax_c)
        u_c = np.cross(ax_c, np.array([0.0, 1.0, 0.0])); u_c /= np.linalg.norm(u_c)
        v_c = np.cross(ax_c, u_c)
        h_c = np.linspace(-0.0018, 0.0022, 48)
        pts_coch = coch_c[None, :] + (r_sp * np.cos(th_c))[:, None] * u_c[None, :] + (r_sp * np.sin(th_c))[:, None] * v_c[None, :] + h_c[:, None] * ax_c[None, :]
        r_tube = np.linspace(0.95, 0.42, 48)
        V_co, F_co, _ = make_elliptical_tube_mesh(pts_coch, r_tube, r_tube, n_ring=10, min_tris=820)
        entries[f'cochlea_{side}'] = _build_entry(
            f'cochlea_{side}', f'Cochlea (2.5-turn clean-room) ({side.upper()})', 'fluid_viscus', 'volumetric_solid', 'none',
            V_co, F_co, extras_extra={'layerRole': 'standalone'}, note='Clean-room 2.5-turn spiral labyrinth anchored to non-NC petrous temporal bone',
        )
        meta_out[f'{pod}:cochlea_{side}'] = _make_meta('original_authored_vh_reference', None, [], None, None, 'standalone', 'volumetric_solid', 'none', 'original_authored')

        # Clean-room vestibule + 3 orthogonal semicircular canals (fluid_viscus)
        vest_ell = _make_clean_ellipsoid(vest_c, (0.0020, 0.0022, 0.0022), subdiv=2)
        c_parts = [(vest_ell[0], vest_ell[1], np.zeros(len(vest_ell[1]), np.uint8))]
        for n_dir, rad_l, shift in (
            (np.array([0.0, 1.0, 0.0]), 0.0032, np.array([0.0, 0.0, -0.0028])),        # lateral (horizontal)
            (np.array([sx * 0.70, 0.0, 0.71]), 0.0034, np.array([sx * 0.0018, 0.0026, -0.0010])),  # superior
            (np.array([-sx * 0.71, 0.0, 0.70]), 0.0033, np.array([sx * 0.0015, 0.0012, -0.0030])), # posterior
        ):
            Vr_c, Fr_c = _make_clean_torus_ring(vest_c + shift, n_dir, major_r=rad_l, minor_r=0.00055, n_maj=22, n_min=8)
            c_parts.append((Vr_c, Fr_c, np.zeros(len(Fr_c), np.uint8)))
        V_vs, F_vs, _ = _repair_parts_to_solid(c_parts, f'vestibule_semicircular_canals_{side}', 'fluid_viscus', min_tris=800, max_tris=2200, use_sdf_union=True, sdf_h=0.00045)
        entries[f'vestibule_semicircular_canals_{side}'] = _build_entry(
            f'vestibule_semicircular_canals_{side}', f'Vestibule & semicircular canals ({side.upper()})', 'fluid_viscus', 'volumetric_solid', 'none',
            V_vs, F_vs, extras_extra={'layerRole': 'standalone'}, note='Clean-room 3-canal vestibular labyrinth anchored to non-NC petrous temporal bone',
        )
        meta_out[f'{pod}:vestibule_semicircular_canals_{side}'] = _make_meta('original_authored_vh_reference', None, [], None, None, 'standalone', 'volumetric_solid', 'none', 'original_authored')

        # Clean-room zonular fibres ring around lens_r/l to ciliary_body_r/l
        lens_c = entries[f'lens_{side}']['V'].mean(axis=0)
        cb_c = entries[f'ciliary_body_{side}']['V'].mean(axis=0)
        z_mid = 0.5 * (lens_c + cb_c)
        z_r_in = float(max(np.linalg.norm(entries[f'lens_{side}']['V'][:, :2] - lens_c[:2], axis=1).max(), 0.0044))
        z_r_out = float(max(np.linalg.norm(entries[f'ciliary_body_{side}']['V'][:, :2] - cb_c[:2], axis=1).min(), z_r_in + 0.0012))
        z_maj = 0.5 * (z_r_in + z_r_out)
        z_min = max(0.00042, 0.5 * (z_r_out - z_r_in))
        Vz, Fz = _make_clean_torus_ring(z_mid, np.array([0.0, 0.0, 1.0]), major_r=z_maj, minor_r=z_min, n_maj=36, n_min=10)
        entries[f'zonular_fibres_{side}'] = _build_entry(
            f'zonular_fibres_{side}', f'Zonular fibres of lens ({side.upper()})', 'ligament', 'volumetric_solid', 'none',
            Vz, Fz, extras_extra={'layerRole': 'standalone'}, note='Clean-room suspensory ligament ring linking lens to ciliary body',
        )
        meta_out[f'{pod}:zonular_fibres_{side}'] = _make_meta('original_authored_vh_reference', None, [], None, None, 'standalone', 'volumetric_solid', 'none', 'original_authored')

    # Clean-room falx cerebelli (midline acoustic_sheet below tentorium between cerebellar hemispheres)
    cer_r = entries['cerebellum_r']['V']
    cer_l = entries['cerebellum_l']['V']
    y_lo = max(float(cer_r[:, 1].min()), float(cer_l[:, 1].min())) + 0.003
    y_hi = float(entries['tentorium_cerebelli']['V'][:, 1].mean()) if 'tentorium_cerebelli' in entries else float(cer_r[:, 1].max()) - 0.002
    z_post = min(float(cer_r[:, 2].min()), float(cer_l[:, 2].min())) + 0.002
    z_ant = z_post + 0.022
    ny_f, nz_f = 10, 10
    fc_grid = np.zeros((ny_f, nz_f, 3), dtype=np.float64)
    for i in range(ny_f):
        ty = i / (ny_f - 1)
        yy = y_lo + ty * (y_hi - y_lo)
        # Sickle widens superiorly toward tentorium
        depth = 0.011 + 0.014 * ty
        for j in range(nz_f):
            tz = j / (nz_f - 1)
            zz = z_post + tz * depth
            fc_grid[i, j] = [0.0, yy, zz]
    Vf_s, Ff_s, af_s, ef_s = _grid_to_sheet(fc_grid, thickness_mm=0.45, anisotropy=0.85)
    ef_s['continuityId'] = 'falx_cerebelli_mid'
    ef_s['layerRole'] = 'standalone'
    entries['falx_cerebelli'] = _build_entry(
        'falx_cerebelli', 'Falx cerebelli', 'meninges', 'acoustic_sheet', 'none',
        Vf_s, Ff_s, attrs_in=af_s, extras_extra=ef_s, note='Clean-room midline cerebellar dural fold',
    )
    meta_out[f'{pod}:falx_cerebelli'] = _make_meta('original_authored_vh_reference', None, [], None, None, 'standalone', 'acoustic_sheet', 'none', 'original_authored')

    # ---- Wave D.1: Trim central_retinal_a_r/l (128.9k -> <= 3,200 tris total, analytic_tube!) ----
    for side in ('r', 'l'):
        sid = f'central_retinal_a_{side}'
        if sid in entries:
            on_k = f'optic_nerve_{side}'
            oa_k = f'ophthalmic_a_{side}'
            eye_k = f'eyeball_{side}'
            p_start = entries[oa_k]['V'].mean(axis=0) if oa_k in entries else entries[sid]['V'].min(axis=0)
            p_end = entries[eye_k]['V'].mean(axis=0) + np.array([0.0, 0.0, -0.008]) if eye_k in entries else entries[sid]['V'].max(axis=0)
            if on_k in entries:
                on_v = entries[on_k]['V']
                # Order along anterior Z
                z0, z1 = float(on_v[:, 2].min()), float(on_v[:, 2].max())
                p_start = on_v[on_v[:, 2] < z0 + 0.008].mean(axis=0)
                p_end = on_v[on_v[:, 2] > z1 - 0.005].mean(axis=0)
            pts_ra = np.array([
                p_start,
                0.65 * p_start + 0.35 * p_end,
                0.30 * p_start + 0.70 * p_end,
                p_end,
            ], dtype=np.float64)
            r_ra = np.array([0.32, 0.28, 0.22, 0.16], dtype=np.float64)
            # Build clean retinal arterial trunk + 2 short terminal retinal arcade twigs (~1,150 tris total)
            sx = -1.0 if side == 'r' else 1.0
            twig_sup = np.array([p_end, p_end + np.array([sx * 0.002, 0.006, 0.003]), p_end + np.array([sx * 0.005, 0.009, 0.006])])
            twig_inf = np.array([p_end, p_end + np.array([sx * 0.002, -0.006, 0.003]), p_end + np.array([sx * 0.005, -0.009, 0.006])])
            Vt, Ft, at = _build_multi_spline_tube([(pts_ra, r_ra), (twig_sup, np.array([0.16, 0.12, 0.09])), (twig_inf, np.array([0.16, 0.12, 0.09]))], min_tris=800, max_tris=1500)
            entries[sid] = _build_entry(
                sid, f'Central retinal artery ({side.upper()})', 'artery', 'analytic_tube', 'artery',
                Vt, Ft, attrs_in=at, extras_extra={'layerRole': 'standalone'},
                note='Wave D trimmed analytic_tube (64k->~1.2k tris)',
            )
            curves_map[sid] = _curve_struct_from_splines_three(
                sid, f'Central retinal artery ({side.upper()})', 'artery', 'artery',
                'z_anatomy_trimmed_centerline', [(pts_ra, r_ra, None), (twig_sup, np.array([0.16, 0.12, 0.09]), None), (twig_inf, np.array([0.16, 0.12, 0.09]), None)], origin_b,
            )
            meta_out[f'{pod}:{sid}'] = _make_meta(
                'z_anatomy_direct', f'Central retinal artery.{side}', [f'Central retinal artery.{side}'],
                None, None, 'standalone', 'analytic_tube', 'artery', 'CC BY-SA 4.0',
            )
            notes.append(f'trimmed {sid} -> F={len(Ft)}')

    # ---- Wave D.2: Two-tier PN-Hermite & smart category trimming to hit <= 11.5 MB packed ----
    bone_trims = {}
    sheet_trims = {}
    extra_trims = {
        'brain_cerebrum_r': (0.65, 2800, False, 5200),
        'brain_cerebrum_l': (0.65, 2800, False, 5200),
    }
    notes.extend(_make_offroi_subdivide_refine(entries, pod, bone_target_p95=4.6, sheet_target_p95=6.2, bone_trim_candidates=bone_trims, sheet_trim_candidates=sheet_trims, extra_trim_candidates=extra_trims))

    curves_override = {'curves': {k: v for k, v in curves_map.items() if k in entries}}
    stats = save_and_pack_pod(pod, manifest, entries, curves_override=curves_override, vp=16)
    print(f'[v6_nhu] head_face notes ({len(notes)}): {notes[:16]} ...', flush=True)
    return stats, meta_out, curves_map


# ---------------------------------------------------------------------------
# Pod 2: neck_bp
# ---------------------------------------------------------------------------
def build_neck_bp(delta: DeltaStore) -> tuple[dict[str, Any], dict[str, dict[str, Any]], dict[str, Any]]:
    pod = 'neck_bp'
    origin_b = np.asarray(POD_SPECS[pod]['origin_blender'], dtype=np.float64)
    manifest, entries = _load_backup_pod(pod)
    curves_map = _load_backup_curves(pod)
    meta_out: dict[str, dict[str, Any]] = {}
    notes: list[str] = []

    # ---- Wave B: split arytenoid_cart/_l into arytenoid_cart_only/_l & corniculate_cuneiform_cart/_l ----
    for side in ('r', 'l'):
        sfx = '' if side == 'r' else '_l'
        parent_id = f'arytenoid_cart{sfx}'
        if parent_id in entries:
            entries[parent_id]['extras']['layerRole'] = 'parent_composite'
            entries[parent_id]['layerRole'] = 'parent_composite'
        nm_a = f'Arytenoid cartilage.{side}'
        nm_c = f'Corniculate cartilage.{side}'
        if delta.has(nm_a):
            Va, Fa, _ = delta.mesh_three(nm_a, pod)
            Va, Fa = _ensure_solid_positive(Va, Fa, f'arytenoid_cart_only{sfx}', 'cartilage', min_tris=600, max_tris=2200)
            entries[f'arytenoid_cart_only{sfx}'] = _build_entry(
                f'arytenoid_cart_only{sfx}', f'Arytenoid cartilage ({side.upper()})', 'cartilage', 'volumetric_solid', 'none',
                Va, Fa, extras_extra={'parentOrganId': parent_id, 'layerRole': 'child_subdivision'},
            )
            meta_out[f'{pod}:arytenoid_cart_only{sfx}'] = _make_meta(
                'z_anatomy_direct', nm_a, [nm_a], delta.ta2_of([nm_a]), parent_id, 'child_subdivision', 'volumetric_solid', 'none', delta.license_of([nm_a]),
            )
        if delta.has(nm_c):
            Vc, Fc, _ = delta.mesh_three(nm_c, pod)
            # Add tiny clean-room cuneiform nodule supero-laterally/anteriorly to corniculate apex
            sx = -1.0 if side == 'r' else 1.0
            c_apex = Vc.mean(axis=0) + np.array([sx * 0.0020, 0.0022, 0.0018])
            Vcun, Fcun = _make_clean_ellipsoid(c_apex, (0.0010, 0.0014, 0.0009), subdiv=2)
            V_cc, F_cc, _ = _repair_parts_to_solid(
                [(Vc, Fc, np.zeros(len(Fc), np.uint8)), (Vcun, Fcun, np.zeros(len(Fcun), np.uint8))],
                f'corniculate_cuneiform_cart{sfx}', 'cartilage', min_tris=420, max_tris=1200,
            )
            entries[f'corniculate_cuneiform_cart{sfx}'] = _build_entry(
                f'corniculate_cuneiform_cart{sfx}', f'Corniculate & cuneiform cartilages ({side.upper()})', 'cartilage', 'volumetric_solid', 'none',
                V_cc, F_cc, extras_extra={'parentOrganId': parent_id, 'layerRole': 'child_subdivision'},
                note='Corniculate from Z-Anatomy + clean-room cuneiform cartilage nodule',
            )
            meta_out[f'{pod}:corniculate_cuneiform_cart{sfx}'] = _make_meta(
                'z_anatomy_direct', nm_c, [nm_c], delta.ta2_of([nm_c]), parent_id, 'child_subdivision', 'volumetric_solid', 'none', delta.license_of([nm_c]),
            )

    # ---- Wave C: clean-room alar_fascia, buccopharyngeal_fascia, right_lymphatic_duct ----
    # Anchored strictly between prevertebral plane and pharynx/esophagus posterior surface
    es_v = entries['esophagus']['V']
    ph_v = entries['laryngopharynx']['V'] if 'laryngopharynx' in entries else es_v
    z_post_ph = float(min(ph_v[:, 2].min(), es_v[:, 2].min()))
    for sid, lbl, z_off, y_lo, y_hi, half_w in (
        ('buccopharyngeal_fascia', 'Buccopharyngeal fascia', -0.0010, -0.025, 0.135, 0.024),
        ('alar_fascia', 'Alar fascia', -0.0032, -0.035, 0.125, 0.022),
    ):
        nx, ny = 22, 62
        grid = np.zeros((ny, nx, 3), dtype=np.float64)
        for i in range(ny):
            ty = i / (ny - 1)
            yy = y_lo + ty * (y_hi - y_lo)
            # Gentle physiological cervical lordosis curvature along Y
            z_curve = z_post_ph + z_off + 0.0035 * math.sin(ty * math.pi)
            for j in range(nx):
                tx = -1.0 + 2.0 * j / (nx - 1)
                xx = tx * half_w
                # Slight anterior wrap at lateral edges around visceral compartment
                zz = z_curve + 0.0040 * (tx * tx)
                grid[i, j] = [xx, yy, zz]
        Vs, Fs, as_, ex_s = _grid_to_sheet(grid, thickness_mm=0.30, anisotropy=0.85)
        ex_s['continuityId'] = f'{sid}_mid'
        ex_s['layerRole'] = 'standalone'
        entries[sid] = _build_entry(
            sid, lbl, 'fascia', 'acoustic_sheet', 'none', Vs, Fs, attrs_in=as_, extras_extra=ex_s,
            note='Clean-room 0.30 mm deep cervical fascial plane between prevertebral fascia and pharynx/esophagus',
        )
        meta_out[f'{pod}:{sid}'] = _make_meta('original_authored_vh_reference', None, [], None, None, 'standalone', 'acoustic_sheet', 'none', 'original_authored')

    # Clean-room right_lymphatic_duct at right jugulosubclavian venous angle (x < 0!)
    ijv_r = entries['ijv']['V']
    scv_r = entries['subclavian_v']['V']
    junc = 0.5 * (ijv_r[ijv_r[:, 1] < ijv_r[:, 1].min() + 0.015].mean(axis=0) + scv_r[scv_r[:, 0] > scv_r[:, 0].max() - 0.018].mean(axis=0))
    pts_rld = np.array([
        junc + np.array([-0.010, 0.014, -0.004]),
        junc + np.array([-0.006, 0.010, -0.003]),
        junc + np.array([-0.002, 0.005, -0.001]),
        junc + np.array([0.000, 0.000, 0.000]),
    ], dtype=np.float64)
    r_rld = np.array([0.55, 0.68, 0.80, 0.92], dtype=np.float64)
    Vr, Fr, ar = _build_multi_spline_tube([(pts_rld, r_rld)], min_tris=720, max_tris=1000)
    entries['right_lymphatic_duct'] = _build_entry(
        'right_lymphatic_duct', 'Right lymphatic duct', 'fluid_viscus', 'analytic_tube', 'none', Vr, Fr, attrs_in=ar,
        extras_extra={'layerRole': 'standalone'}, note='Clean-room duct terminating at right jugulosubclavian angle',
    )
    curves_map['right_lymphatic_duct'] = _curve_struct_from_splines_three(
        'right_lymphatic_duct', 'Right lymphatic duct', 'fluid_viscus', 'none', 'clean_room_vh_reference', [(pts_rld, r_rld, None)], origin_b,
    )
    meta_out[f'{pod}:right_lymphatic_duct'] = _make_meta('original_authored_vh_reference', None, [], None, None, 'standalone', 'analytic_tube', 'none', 'original_authored')

    # ---- Wave D.1: Smooth off-plane vagus_n kink (freeze y >= 0.052 C6 slice!) ----
    for sid in ('vagus_n', 'vagus_n_l'):
        if sid in curves_map and curves_map[sid].get('splines'):
            sp = curves_map[sid]['splines'][0]
            P = np.asarray(sp['pointsLocalM'], dtype=np.float64)
            if len(P) >= 8:
                # Preserve pts 0..4 (y >= 0.052 C6 plane!); smooth index 6 kink strictly below y=0.050
                P_new = P.copy()
                P_new[6] = 0.50 * P[5] + 0.50 * P[7]
                P_new[6, 1] = P[6, 1]  # keep y monotone
                sp['pointsLocalM'] = np.round(P_new, 6).tolist()
                sp['pointsMasterMm'] = np.round(_three_to_master_mm(P_new, origin_b), 4).tolist()
                notes.append(f'smoothed off-plane kink in {sid} curve[6] (C6 frozen)')

    # ---- Wave D.2: Trim ext_intercostal/_l (168k -> <= 36k total AND ROI-14/25 muscle p95 <= 4.0mm!) ----
    roi25_nb = get_pod_roi_filter_fn(pod, 25.0)
    roi14_nb = get_pod_roi_filter_fn(pod, 14.0)
    for sid in ('ext_intercostal', 'ext_intercostal_l'):
        if sid not in entries:
            continue
        m_e = trimesh.Trimesh(entries[sid]['V'], entries[sid]['F'], process=False, validate=False)
        comps = m_e.split(only_watertight=False)
        parts_s: list[tuple[np.ndarray, np.ndarray]] = []
        for i, c in enumerate(comps):
            Vc = np.asarray(c.vertices, dtype=np.float64)
            Fc = np.asarray(c.faces, dtype=np.int64)
            # Aggressive mm-scale per-component simplify (target ~10k total before tiny ROI-edge split)
            Vs, Fs = _trim_solid_per_comp_mm(Vc, Fc, f'{sid}_s{i}', 'muscle', 1.8, 120, 1100, vol_keep_frac=0.65)
            if len(Fs) > 2800:
                # Fallback for thin comp 6 where float32 manifold3d refused: QEM + strict repair/remesh
                Vq, Fq = fast_simplification.simplify(np.asarray(Vc, np.float32), np.asarray(Fc, np.int32), target_count=1500, agg=6)
                Vr, Fr = repair_to_watertight_solid(Vq, Fq, f'{sid}_rem{i}', 'muscle', 1800, allow_remesh=True)
                if len(Fr) < len(Fs) and is_strictly_welded_manifold_watertight(trimesh.Trimesh(Vr, Fr, process=False, validate=False)):
                    Vs, Fs = Vr, Fr
            # Check ROI edges on this component only -> add gentle PN-Hermite only on ROI edges!
            for rf in (roi25_nb, roi14_nb):
                iv = rf(Vs)
                if np.any(iv):
                    e_u, _, _, _, _ = _unique_undirected_edges(Fs)
                    em = iv[e_u[:, 0]] | iv[e_u[:, 1]]
                    if np.any(em):
                        p_r = float(np.percentile(np.linalg.norm(Vs[e_u[em, 0]] - Vs[e_u[em, 1]], axis=1) * 1000.0, 95))
                        if p_r > 3.90:
                            Vs, Fs = _roi_adaptive_subdivide_obb(Vs, Fs, rf, target_p95_mm=3.75, max_verts=8000, is_sheet=False)
            parts_s.append((Vs, Fs))
        V_fin, F_fin = _combine_meshes(parts_s)
        entries[sid]['V'], entries[sid]['F'] = V_fin, F_fin
        _clear_attrs_for_rebake(entries[sid])
        notes.append(f'roi_aware_eic {sid}: F={len(F_fin)}')

    extra_trims = {}
    bone_trims = {}
    sheet_trims = {}
    notes.extend(_make_offroi_subdivide_refine(entries, pod, bone_target_p95=4.6, sheet_target_p95=6.2, bone_trim_candidates=bone_trims, sheet_trim_candidates=sheet_trims, extra_trim_candidates=extra_trims))

    # Assert bp_c5 1-based manifest index >= 170!
    ids_order = list(entries.keys())
    if 'bp_c5' not in ids_order or (ids_order.index('bp_c5') + 1) < 170:
        raise RuntimeError(f'bp_c5 1-based index violation: {ids_order.index("bp_c5") + 1 if "bp_c5" in ids_order else -1}')

    curves_override = {'curves': {k: v for k, v in curves_map.items() if k in entries}}
    stats = save_and_pack_pod(pod, manifest, entries, curves_override=curves_override, vp=16)
    print(f'[v6_nhu] neck_bp notes ({len(notes)}): {notes[:16]} ...', flush=True)
    return stats, meta_out, curves_map


# ---------------------------------------------------------------------------
# Pod 3: upper_limb
# ---------------------------------------------------------------------------
def build_upper_limb(delta: DeltaStore) -> tuple[dict[str, Any], dict[str, dict[str, Any]], dict[str, Any]]:
    pod = 'upper_limb'
    origin_b = np.asarray(POD_SPECS[pod]['origin_blender'], dtype=np.float64)
    manifest, entries = _load_backup_pod(pod)
    curves_map = _load_backup_curves(pod)
    meta_out: dict[str, dict[str, Any]] = {}
    notes: list[str] = []

    # ---- Wave A: remove duplicate sup_radial_n/_l, keep canonical sbrn/_l, add nail_plate_hand/_l ----
    for rm_id in ('sup_radial_n', 'sup_radial_n_l'):
        if rm_id in entries:
            del entries[rm_id]
            notes.append(f'removed duplicate {rm_id}')
        curves_map.pop(rm_id, None)
    for side in ('r', 'l'):
        sfx = '' if side == 'r' else '_l'
        if f'sbrn{sfx}' in entries:
            meta_out[f'{pod}:sbrn{sfx}'] = _make_meta(
                'z_anatomy_direct', f'Superficial branch of radial nerve.{side}', [f'Superficial branch of radial nerve.{side}'],
                None, 'radial_n' + sfx, 'standalone', 'analytic_tube', 'none', 'CC BY-SA 4.0',
            )
        nm_np = f'Nail plate.{side}'
        if delta.has(nm_np):
            Vn, Fn, _ = delta.mesh_three(nm_np, pod)
            Vn, Fn, _ = _repair_parts_to_solid([(Vn, Fn, np.zeros(len(Fn), np.uint8))], f'nail_plate_hand{sfx}', 'cartilage', min_tris=600, max_tris=2800)
            entries[f'nail_plate_hand{sfx}'] = _build_entry(
                f'nail_plate_hand{sfx}', f'Nail plates of hand ({side.upper()})', 'cartilage', 'volumetric_solid', 'none',
                Vn, Fn, extras_extra={'layerRole': 'standalone'},
            )
            meta_out[f'{pod}:nail_plate_hand{sfx}'] = _make_meta(
                'z_anatomy_direct', nm_np, [nm_np], delta.ta2_of([nm_np]), None, 'standalone', 'volumetric_solid', 'none', delta.license_of([nm_np]),
            )

    # ---- Wave B.1: Wrist ligaments (keep residual wrist_radiocarpal_ligs/_l!) ----
    for side in ('r', 'l'):
        sfx = '' if side == 'r' else '_l'
        parent_w = f'wrist_radiocarpal_ligs{sfx}'
        extracted: set[str] = set()
        w_specs = [
            (f'tfcc_disc{sfx}', f'TFCC articular disc ({side.upper()})', [f'Articular disc of distal radio-ulnar joint.{side}']),
            (f'dorsal_radiocarpal_lig{sfx}', f'Dorsal radiocarpal ligament ({side.upper()})', [f'Dorsal radiocarpal ligament.{side}']),
            (f'palmar_radiocarpal_lig{sfx}', f'Palmar radiocarpal ligament ({side.upper()})', [f'Radioscaphocapitate ligament.{side}', f'Radiocapitate ligament.{side}']),
            (f'dorsal_radioulnar_lig{sfx}', f'Dorsal radioulnar ligament ({side.upper()})', [f'Dorsal radio-ulnar ligament.{side}']),
            (f'palmar_radioulnar_lig{sfx}', f'Palmar radioulnar ligament ({side.upper()})', [f'Palmar radio-ulnar ligament.{side}']),
            (f'scapholunate_lig{sfx}', f'Scapholunate interosseous ligament ({side.upper()})', [f'Scapholunate interosseous ligament.{side}']),
            (f'lunotriquetral_lig{sfx}', f'Lunotriquetral interosseous ligament ({side.upper()})', [f'Lunotriquetral interosseous ligament.{side}']),
        ]
        for sid, lbl, nms in w_specs:
            avail = [n for n in nms if delta.has(n)]
            if not avail:
                continue
            extracted.update(avail)
            parts = [delta.mesh_three(n, pod) for n in avail]
            Vw, Fw, _ = _repair_parts_to_solid(parts, sid, 'ligament', min_tris=620, max_tris=1400)
            entries[sid] = _build_entry(
                sid, lbl, 'ligament', 'volumetric_solid', 'none', Vw, Fw,
                extras_extra={'parentOrganId': parent_w, 'layerRole': 'child_subdivision'},
            )
            meta_out[f'{pod}:{sid}'] = _make_meta(
                'z_anatomy_direct' if len(avail) == 1 else 'z_anatomy_grouped',
                avail[0], avail, delta.ta2_of(avail), parent_w, 'child_subdivision', 'volumetric_solid', 'none', delta.license_of(avail),
            )
        # Residual wrist_radiocarpal_ligs/_l
        wg = delta.doc['waveBGroups']['upper_limb'].get(parent_w, {}).get('spec', [])
        rem = [n for n in wg if n not in extracted and delta.has(n)]
        if rem:
            parts = [delta.mesh_three(n, pod) for n in rem]
            Vr, Fr, _ = _repair_parts_to_solid(parts, parent_w, 'ligament', min_tris=720, max_tris=2200)
            entries[parent_w] = _build_entry(
                parent_w, f'Residual radiocarpal/ulnocarpal ligaments ({side.upper()})', 'ligament', 'volumetric_solid', 'none',
                Vr, Fr, extras_extra={'layerRole': 'parent_residual'},
            )
            meta_out[f'{pod}:{parent_w}'] = _make_meta(
                'z_anatomy_grouped', rem[0], rem, delta.ta2_of(rem), None, 'parent_residual', 'volumetric_solid', 'none', delta.license_of(rem),
            )

    # ---- Wave B.2: Individual hand phalanges (14 bilateral = 28 children) ----
    word_map = {1: 'first', 2: 'second', 3: 'third', 4: 'fourth', 5: 'fifth'}
    for side in ('r', 'l'):
        sfx = '' if side == 'r' else '_l'
        parent_p = f'hand_phalanges{sfx}'
        if parent_p in entries:
            entries[parent_p]['extras']['layerRole'] = 'parent_composite'
            entries[parent_p]['layerRole'] = 'parent_composite'
        for kind, digits, prefix in (('Proximal', (1, 2, 3, 4, 5), 'prox_phalanx'), ('Middle', (2, 3, 4, 5), 'mid_phalanx'), ('Distal', (1, 2, 3, 4, 5), 'dist_phalanx')):
            for d in digits:
                nm = f'{kind} phalanx of {word_map[d]} finger of hand.{side}'
                if not delta.has(nm):
                    continue
                sid = f'{prefix}_{d}{sfx}'
                Vp, Fp, _ = delta.mesh_three(nm, pod)
                Vp, Fp = _ensure_solid_positive(Vp, Fp, sid, 'bone', min_tris=220, max_tris=900)
                entries[sid] = _build_entry(
                    sid, f'{kind} phalanx {d} ({side.upper()})', 'bone', 'volumetric_solid', 'none', Vp, Fp,
                    extras_extra={'parentOrganId': parent_p, 'layerRole': 'child_subdivision'},
                )
                meta_out[f'{pod}:{sid}'] = _make_meta(
                    'z_anatomy_direct', nm, [nm], delta.ta2_of([nm]), parent_p, 'child_subdivision', 'volumetric_solid', 'none', delta.license_of([nm]),
                )

    # ---- Wave B.3: Hand arteries & distal nerves (analytic_tube) ----
    for side in ('r', 'l'):
        sfx = '' if side == 'r' else '_l'
        parent_a = f'hand_arteries{sfx}'
        parent_n = f'hand_nerves_distal{sfx}'
        if parent_a in entries:
            entries[parent_a]['extras']['layerRole'] = 'parent_composite'
            entries[parent_a]['layerRole'] = 'parent_composite'
        if parent_n in entries:
            entries[parent_n]['extras']['layerRole'] = 'parent_composite'
            entries[parent_n]['layerRole'] = 'parent_composite'
        for sid, lbl, nm, cat, vk, parent_id, mx in (
            (f'superficial_palmar_arch{sfx}', f'Superficial palmar arch ({side.upper()})', f'Superficial palmar arch.{side}', 'artery', 'artery', parent_a, 1400),
            (f'deep_palmar_arch{sfx}', f'Deep palmar arch ({side.upper()})', f'Deep palmar arch.{side}', 'artery', 'artery', parent_a, 1400),
            (f'common_palmar_digital_aa{sfx}', f'Common palmar digital arteries ({side.upper()})', f'Common palmar digital arteries.{side}', 'artery', 'artery', parent_a, 1600),
            (f'proper_palmar_digital_aa{sfx}', f'Proper palmar digital arteries ({side.upper()})', f'Proper palmar digital arteries.{side}', 'artery', 'artery', parent_a, 1800),
            (f'common_palmar_digital_median_n{sfx}', f'Common palmar digital branches of median n. ({side.upper()})', f'Common palmar digital branches of median nerve.{side}', 'nerve', 'none', parent_n, 1500),
            (f'common_palmar_digital_ulnar_n{sfx}', f'Common palmar digital branches of ulnar n. ({side.upper()})', f'Common palmar digital branches of ulnar nerve.{side}', 'nerve', 'none', parent_n, 1500),
            (f'dorsal_branch_ulnar_n{sfx}', f'Dorsal digital branches of ulnar n. ({side.upper()})', f'Dorsal digital branches of ulnar nerve.{side}', 'nerve', 'none', parent_n, 1500),
            (f'dorsal_digital_radial_n{sfx}', f'Dorsal digital branches of radial n. ({side.upper()})', f'Dorsal digital branches of radial nerve.{side}', 'nerve', 'none', parent_n, 1600),
        ):
            if not delta.has(nm):
                continue
            sps = [(_master_mm_to_three(P_mm, origin_b), R_mm) for P_mm, R_mm in delta.eval_curve_splines_mm(nm)]
            Vt, Ft, at = _build_multi_spline_tube(sps, min_tris=720, max_tris=mx)
            entries[sid] = _build_entry(
                sid, lbl, cat, 'analytic_tube', vk, Vt, Ft, attrs_in=at,
                extras_extra={'parentOrganId': parent_id, 'layerRole': 'child_subdivision'},
            )
            curves_map[sid] = _curve_struct_from_splines_three(
                sid, lbl, cat, vk, f'z_anatomy_curve:{nm}', [(p, r, None) for p, r in sps], origin_b,
            )
            meta_out[f'{pod}:{sid}'] = _make_meta(
                'z_anatomy_direct', nm, [nm], delta.ta2_of([nm]), parent_id, 'child_subdivision', 'analytic_tube', vk, delta.license_of([nm]),
            )

        # Clean-room princeps_pollicis_a & rad_indicis_a anchored off deep_palmar_arch + metacarpal 1/2
        if f'deep_palmar_arch{sfx}' in entries and f'metacarpal_1{sfx}' in entries and f'metacarpal_2{sfx}' in entries:
            dpa_v = entries[f'deep_palmar_arch{sfx}']['V']
            mc1 = entries[f'metacarpal_1{sfx}']['V']
            mc2 = entries[f'metacarpal_2{sfx}']['V']
            # Radial side of deep palmar arch (largest |x| end)
            rad_idx = int(np.argmax(np.abs(dpa_v[:, 0])))
            p_rad = dpa_v[rad_idx]
            p_mc1_d = mc1[mc1[:, 1] < mc1[:, 1].min() + 0.015].mean(axis=0) + np.array([0, 0, 0.006])
            p_mc2_d = mc2[mc2[:, 1] < mc2[:, 1].min() + 0.015].mean(axis=0) + np.array([0, 0, 0.006])
            for sid, lbl, p_dst in (
                (f'princeps_pollicis_a{sfx}', f'Princeps pollicis artery ({side.upper()})', p_mc1_d),
                (f'rad_indicis_a{sfx}', f'Radialis indicis artery ({side.upper()})', p_mc2_d),
            ):
                pts_a = np.array([p_rad, 0.5 * (p_rad + p_dst) + np.array([0, 0, 0.004]), p_dst], dtype=np.float64)
                r_a = np.array([0.85, 0.72, 0.58], dtype=np.float64)
                Vt, Ft, at = _build_multi_spline_tube([(pts_a, r_a)], min_tris=720, max_tris=1000)
                entries[sid] = _build_entry(
                    sid, lbl, 'artery', 'analytic_tube', 'artery', Vt, Ft, attrs_in=at,
                    extras_extra={'parentOrganId': parent_a, 'layerRole': 'child_subdivision'}, note='Clean-room branch off deep palmar arch',
                )
                curves_map[sid] = _curve_struct_from_splines_three(
                    sid, lbl, 'artery', 'artery', 'clean_room_vh_reference', [(pts_a, r_a, None)], origin_b,
                )
                meta_out[f'{pod}:{sid}'] = _make_meta('original_authored_vh_reference', None, [], None, parent_a, 'child_subdivision', 'analytic_tube', 'artery', 'original_authored')

    # ---- Wave B.4: Hand intrinsic deep muscles (ALL >= 1200 tris!) ----
    for side in ('r', 'l'):
        sfx = '' if side == 'r' else '_l'
        parent_m = f'hand_intrinsic_deep{sfx}'
        if parent_m in entries:
            entries[parent_m]['extras']['layerRole'] = 'parent_composite'
            entries[parent_m]['layerRole'] = 'parent_composite'
        m_specs = [
            (f'adductor_pollicis{sfx}', f'Adductor pollicis ({side.upper()})', [f'Oblique head of adductor pollicis.{side}', f'Transverse head of adductor pollicis.{side}']),
            (f'fpb_deep{sfx}', f'Flexor pollicis brevis, deep head ({side.upper()})', [f'Deep head of flexor pollicis brevis.{side}']),
            (f'opponens_pollicis{sfx}', f'Opponens pollicis ({side.upper()})', [f'Opponens pollicis muscle.{side}']),
            (f'fdm_hand{sfx}', f'Flexor digiti minimi of hand ({side.upper()})', [f'Flexor digiti minimi of hand.{side}']),
            (f'opponens_digiti_minimi{sfx}', f'Opponens digiti minimi of hand ({side.upper()})', [f'Opponens digiti minimi muscle of hand.{side}']),
            (f'lumbricals_hand{sfx}', f'Lumbrical muscles of hand ({side.upper()})', [f'Lumbrical muscles of hand.{side}']),
            (f'dorsal_interossei_hand{sfx}', f'Dorsal interossei of hand ({side.upper()})', [f'Dorsal interossei muscles of hand.{side}']),
            (f'palmar_interossei_hand{sfx}', f'Palmar interossei of hand ({side.upper()})', [f'Palmar interossei muscles.{side}']),
        ]
        for sid, lbl, nms in m_specs:
            avail = [n for n in nms if delta.has(n)]
            if not avail:
                continue
            parts = [delta.mesh_three(n, pod) for n in avail]
            Vm, Fm, tm = _repair_parts_to_solid(parts, sid, 'muscle', min_tris=1220, max_tris=2600, tendon_per_part=True)
            t_kw = {}
            ent = _build_entry(
                sid, lbl, 'muscle', 'volumetric_solid', 'none', Vm, Fm,
                extras_extra={'parentOrganId': parent_m, 'layerRole': 'child_subdivision'}, **t_kw,
            )
            if tm is not None and len(tm) == len(Vm):
                ent['attrs']['tendon'] = tm
                ent['COLOR_0'] = np.column_stack([tm.astype(np.float32), np.ones(len(Vm), np.float32), np.zeros(len(Vm), np.float32), np.ones(len(Vm), np.float32)])
            entries[sid] = ent
            meta_out[f'{pod}:{sid}'] = _make_meta(
                'z_anatomy_direct' if len(avail) == 1 else 'z_anatomy_grouped',
                avail[0], avail, delta.ta2_of(avail), parent_m, 'child_subdivision', 'volumetric_solid', 'none', delta.license_of(avail),
            )

    # ---- Wave C: Clean-room MSK (coracohumeral/glenohumeral, bursae, FDS/FDP tendons FL=1, A1-A5 pulleys, extensor septa) ----
    for side in ('r', 'l'):
        sfx = '' if side == 'r' else '_l'
        sx = -1.0 if side == 'r' else 1.0
        hum_v = entries[f'humerus{sfx}']['V']
        hum_top = hum_v[hum_v[:, 1] > hum_v[:, 1].max() - 0.030]
        hh_c = hum_top.mean(axis=0)
        corac_p = hh_c + np.array([-sx * 0.028, 0.020, 0.022])  # medial-anterior-superior coracoid anchor
        glenoid_p = hh_c + np.array([-sx * 0.022, -0.002, -0.004])

        # coracohumeral_lig
        pts_ch = np.array([corac_p, 0.5 * (corac_p + hh_c) + np.array([0, 0.008, 0.010]), hh_c + np.array([sx * 0.008, 0.004, 0.016])], dtype=np.float64)
        Vch, Fch, ach = make_elliptical_tube_mesh(pts_ch, [3.2, 3.8, 4.2], [1.1, 1.2, 1.3], n_ring=12, min_tris=680)
        entries[f'coracohumeral_lig{sfx}'] = _build_entry(f'coracohumeral_lig{sfx}', f'Coracohumeral ligament ({side.upper()})', 'ligament', 'volumetric_solid', 'none', Vch, Fch, attrs_in=ach, extras_extra={'layerRole': 'standalone'})
        meta_out[f'{pod}:coracohumeral_lig{sfx}'] = _make_meta('original_authored_vh_reference', None, [], None, None, 'standalone', 'volumetric_solid', 'none', 'original_authored')

        # glenohumeral_ligs (SGHL + MGHL + IGHL anterior bands)
        g_parts = []
        for dy, dz, r_m in ((0.010, 0.012, 2.0), (0.000, 0.016, 2.4), (-0.014, 0.011, 2.8)):
            p0 = glenoid_p + np.array([0, dy, 0.006])
            p2 = hh_c + np.array([sx * 0.005, dy - 0.004, dz])
            Vg, Fg, _ = make_elliptical_tube_mesh(np.array([p0, 0.5 * (p0 + p2) + np.array([0, 0, 0.004]), p2]), r_m, 1.0, n_ring=10, min_tris=240)
            g_parts.append((Vg, Fg, np.zeros(len(Fg), np.uint8)))
        Vgh, Fgh, _ = _repair_parts_to_solid(g_parts, f'glenohumeral_ligs{sfx}', 'ligament', min_tris=660, max_tris=1400)
        entries[f'glenohumeral_ligs{sfx}'] = _build_entry(f'glenohumeral_ligs{sfx}', f'Glenohumeral ligaments SGHL/MGHL/IGHL ({side.upper()})', 'ligament', 'volumetric_solid', 'none', Vgh, Fgh, extras_extra={'layerRole': 'standalone'})
        meta_out[f'{pod}:glenohumeral_ligs{sfx}'] = _make_meta('original_authored_vh_reference', None, [], None, None, 'standalone', 'volumetric_solid', 'none', 'original_authored')

        # biceps_long_head_sheath (bursa wrapping proximal bicipital groove)
        blh = entries[f'biceps_lh{sfx}']['V']
        b_top = blh[blh[:, 1] > blh[:, 1].max() - 0.055]
        ys_b = np.linspace(float(b_top[:, 1].min()), float(b_top[:, 1].max()), 6)
        b_pts = np.array([b_top[np.abs(b_top[:, 1] - yv) < 0.010].mean(axis=0) for yv in ys_b])
        Vb, Fb, ab = make_elliptical_tube_mesh(b_pts, 4.4, 3.6, n_ring=12, min_tris=420)
        entries[f'biceps_long_head_sheath{sfx}'] = _build_entry(f'biceps_long_head_sheath{sfx}', f'Biceps long head tendon sheath ({side.upper()})', 'bursa', 'volumetric_solid', 'none', Vb, Fb, attrs_in=ab, extras_extra={'layerRole': 'standalone'})
        meta_out[f'{pod}:biceps_long_head_sheath{sfx}'] = _make_meta('original_authored_vh_reference', None, [], None, None, 'standalone', 'volumetric_solid', 'none', 'original_authored')

        # olecranon_bursa (posterior to olecranon process of ulna)
        ul_v = entries[f'ulna{sfx}']['V']
        olec = ul_v[ul_v[:, 1] > ul_v[:, 1].max() - 0.022].mean(axis=0) + np.array([0.0, 0.002, -0.011])
        Vo, Fo = _make_clean_ellipsoid(olec, (0.011, 0.013, 0.0038), subdiv=2)
        Vo, Fo = _ensure_solid_positive(Vo, Fo, f'olecranon_bursa{sfx}', 'bursa', min_tris=320)
        entries[f'olecranon_bursa{sfx}'] = _build_entry(f'olecranon_bursa{sfx}', f'Olecranon bursa ({side.upper()})', 'bursa', 'volumetric_solid', 'none', Vo, Fo, extras_extra={'layerRole': 'standalone'})
        meta_out[f'{pod}:olecranon_bursa{sfx}'] = _make_meta('original_authored_vh_reference', None, [], None, None, 'standalone', 'volumetric_solid', 'none', 'original_authored')

        # fds_tendons_2_5 & fdp_tendons_2_5 (COLOR_0.r = 1.0, >= 1200 tris, through carpal tunnel!)
        fr_c = entries[f'flexor_retinaculum_hand{sfx}']['V'].mean(axis=0)
        ct_c = fr_c + np.array([0.0, 0.0, -0.006])  # just deep to flexor retinaculum
        fds_parts, fdp_parts, pul_parts = [], [], []
        for idx_d, d in enumerate((2, 3, 4, 5)):
            mc = entries[f'metacarpal_{d}{sfx}']['V']
            # Palmar face of metacarpal head & phalanges
            prox_d = entries.get(f'prox_phalanx_{d}{sfx}', {}).get('V', mc)
            mid_d = entries.get(f'mid_phalanx_{d}{sfx}', {}).get('V', prox_d)
            dist_d = entries.get(f'dist_phalanx_{d}{sfx}', {}).get('V', mid_d)
            lat_off = (-0.006 + idx_d * 0.004) * sx
            p0 = ct_c + np.array([lat_off, 0.055, -0.002])
            p1 = ct_c + np.array([lat_off * 0.9, 0.0, -0.001])
            p_mc = mc.mean(axis=0) + np.array([0, 0, 0.008])
            p_px = prox_d.mean(axis=0) + np.array([0, 0, 0.007])
            p_md = mid_d.mean(axis=0) + np.array([0, 0, 0.006])
            p_ds = dist_d.mean(axis=0) + np.array([0, 0, 0.005])
            Vt_s, Ft_s, _ = make_elliptical_tube_mesh(np.array([p0, p1, p_mc, p_px, p_md]), 1.9, 1.0, n_ring=8, min_tris=680)
            Vt_p, Ft_p, _ = make_elliptical_tube_mesh(np.array([p0 + [0, 0, -0.003], p1 + [0, 0, -0.003], p_mc + [0, 0, -0.0025], p_px + [0, 0, -0.002], p_md + [0, 0, -0.0015], p_ds]), 1.9, 1.1, n_ring=8, min_tris=760)
            fds_parts.append((Vt_s, Ft_s, np.zeros(len(Ft_s), np.uint8)))
            fdp_parts.append((Vt_p, Ft_p, np.zeros(len(Ft_p), np.uint8)))
            # Annular pulleys A1 (MCP), A3 (PIP), A5 (DIP)
            for p_ax, maj_r in ((0.5 * (p_mc + p_px), 0.0036), (p_px, 0.0033), (p_md, 0.0030)):
                ax_dir = p_ds - p_mc
                Vp_r, Fp_r = _make_clean_torus_ring(p_ax, ax_dir, major_r=maj_r, minor_r=0.00070, n_maj=14, n_min=6)
                pul_parts.append((Vp_r, Fp_r, np.zeros(len(Fp_r), np.uint8)))

        Vfds, Ffds, _ = _repair_parts_to_solid(fds_parts, f'fds_tendons_2_5{sfx}', 'muscle', min_tris=1280, max_tris=2200)
        Vfdp, Ffdp, _ = _repair_parts_to_solid(fdp_parts, f'fdp_tendons_2_5{sfx}', 'muscle', min_tris=1280, max_tris=2200)
        entries[f'fds_tendons_2_5{sfx}'] = _build_entry(f'fds_tendons_2_5{sfx}', f'FDS tendons digits 2-5 ({side.upper()})', 'muscle', 'volumetric_solid', 'none', Vfds, Ffds, extras_extra={'layerRole': 'standalone'}, note='Clean-room carpal tunnel tendon slips (FL=1)', tendon_val=1.0)
        entries[f'fdp_tendons_2_5{sfx}'] = _build_entry(f'fdp_tendons_2_5{sfx}', f'FDP tendons digits 2-5 ({side.upper()})', 'muscle', 'volumetric_solid', 'none', Vfdp, Ffdp, extras_extra={'layerRole': 'standalone'}, note='Clean-room carpal tunnel tendon slips (FL=1)', tendon_val=1.0)
        meta_out[f'{pod}:fds_tendons_2_5{sfx}'] = _make_meta('original_authored_vh_reference', None, [], None, None, 'standalone', 'volumetric_solid', 'none', 'original_authored')
        meta_out[f'{pod}:fdp_tendons_2_5{sfx}'] = _make_meta('original_authored_vh_reference', None, [], None, None, 'standalone', 'volumetric_solid', 'none', 'original_authored')

        Vpul, Fpul, _ = _repair_parts_to_solid(pul_parts, f'annular_pulleys_a1_a5{sfx}', 'ligament', min_tris=680, max_tris=2200)
        entries[f'annular_pulleys_a1_a5{sfx}'] = _build_entry(f'annular_pulleys_a1_a5{sfx}', f'Flexor annular pulleys A1-A5 ({side.upper()})', 'ligament', 'volumetric_solid', 'none', Vpul, Fpul, extras_extra={'layerRole': 'standalone'}, note='Clean-room digital annular flexor pulleys')
        meta_out[f'{pod}:annular_pulleys_a1_a5{sfx}'] = _make_meta('original_authored_vh_reference', None, [], None, None, 'standalone', 'volumetric_solid', 'none', 'original_authored')

        # extensor_compartments_septa (acoustic_sheet, corrugated septum diving from extensor retinaculum to dorsal radius/ulna)
        er_v = entries[f'extensor_retinaculum_hand{sfx}']['V']
        er_lo, er_hi = er_v.min(axis=0), er_v.max(axis=0)
        nx_e, ny_e = 30, 14
        eg = np.zeros((ny_e, nx_e, 3), dtype=np.float64)
        for i in range(ny_e):
            ty = i / (ny_e - 1)
            yy = er_lo[1] + 0.004 + ty * (er_hi[1] - er_lo[1] - 0.008)
            for j in range(nx_e):
                tx = j / (nx_e - 1)
                xx = er_lo[0] + 0.004 + tx * (er_hi[0] - er_lo[0] - 0.008)
                # 5 vertical ridges diving anteriorly into dorsal radius/ulna to delineate compartments 1-6
                ridge = 0.0045 * (0.5 - 0.5 * math.cos(tx * 5.0 * 2.0 * math.pi))
                zz = er_lo[2] + 0.003 + ridge
                eg[i, j] = [xx, yy, zz]
        Ves, Fes, aes, ex_es = _grid_to_sheet(eg, thickness_mm=0.40, anisotropy=0.85)
        ex_es['continuityId'] = f'ext_comp_septa_{side}'
        ex_es['layerRole'] = 'standalone'
        entries[f'extensor_compartments_septa{sfx}'] = _build_entry(
            f'extensor_compartments_septa{sfx}', f'Extensor compartment septa ({side.upper()})', 'fascia', 'acoustic_sheet', 'none',
            Ves, Fes, attrs_in=aes, extras_extra=ex_es, note='Clean-room corrugated dorsal extensor retinaculum septa',
        )
        meta_out[f'{pod}:extensor_compartments_septa{sfx}'] = _make_meta('original_authored_vh_reference', None, [], None, None, 'standalone', 'acoustic_sheet', 'none', 'original_authored')

    # ---- Wave D: Trim bloaters & refine ALL bones <= 4.8 mm, ALL sheets <= 6.5 mm ----
    extra_trims = {}
    sheet_trims = {}
    notes.extend(_make_offroi_subdivide_refine(entries, pod, bone_target_p95=4.6, sheet_target_p95=6.2, sheet_trim_candidates=sheet_trims, extra_trim_candidates=extra_trims))

    # Re-apply tendon COLOR_0.r = 1.0 flag after ROI refine cleared attrs on tendon slips
    for t_sid in ('fds_tendons_2_5', 'fds_tendons_2_5_l', 'fdp_tendons_2_5', 'fdp_tendons_2_5_l'):
        if t_sid in entries:
            nv = len(entries[t_sid]['V'])
            entries[t_sid]['COLOR_0'] = np.column_stack([
                np.ones(nv, dtype=np.float32),
                np.ones(nv, dtype=np.float32),
                np.zeros(nv, dtype=np.float32),
                np.ones(nv, dtype=np.float32),
            ])
            entries[t_sid]['attrs']['tendon'] = np.ones(nv, dtype=np.float64)
            entries[t_sid]['attrs']['ao'] = np.ones(nv, dtype=np.float64)
            entries[t_sid]['attrs']['aux'] = np.zeros(nv, dtype=np.float64)

    curves_override = {'curves': {k: v for k, v in curves_map.items() if k in entries}}
    stats = save_and_pack_pod(pod, manifest, entries, curves_override=curves_override, vp=16)
    print(f'[v6_nhu] upper_limb notes ({len(notes)}): {notes[:16]} ...', flush=True)
    return stats, meta_out, curves_map


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--pods', default='head_face,neck_bp,upper_limb')
    args = ap.parse_args()
    pods = [p.strip() for p in args.pods.split(',') if p.strip()]
    for p in pods:
        if p not in SHARD_PODS:
            raise ValueError(f'Shard 1 forbidden pod: {p}')

    t0 = time.time()
    delta = DeltaStore()
    all_meta: dict[str, dict[str, Any]] = {}
    all_curves: dict[str, list[dict[str, Any]]] = {}
    if OUT_META_PATH.exists():
        try:
            all_meta = json.loads(OUT_META_PATH.read_text())
        except Exception:
            all_meta = {}
    if OUT_CURVES_PATH.exists():
        try:
            all_curves = json.loads(OUT_CURVES_PATH.read_text())
        except Exception:
            all_curves = {}

    results = {}
    for pod in pods:
        tp = time.time()
        print(f'[v6_nhu] === Building {pod} ===', flush=True)
        if pod == 'head_face':
            st, m, cv = build_head_face(delta)
        elif pod == 'neck_bp':
            st, m, cv = build_neck_bp(delta)
        else:
            st, m, cv = build_upper_limb(delta)
        # Drop stale meta for this pod before updating
        all_meta = {k: v for k, v in all_meta.items() if not k.startswith(f'{pod}:')}
        all_meta.update(m)
        all_curves[pod] = list(cv.values())
        pb = pod_packed_glb_path(pod).read_bytes()
        st['gzBytes'] = int(len(gzip.compress(pb, compresslevel=9)))
        st['elapsedS'] = round(time.time() - tp, 1)
        results[pod] = st
        print(
            f'[v6_nhu] DONE {pod}: structs={st["structures"]} tris={st["totalTris"]} '
            f'packed={st["packedBytes"]/1e6:.2f} MB gz={st["gzBytes"]/1e6:.2f} MB '
            f'maxVerts={st["maxVerts"]} ({st["elapsedS"]}s)',
            flush=True,
        )

    # Final hard NC audit on meta
    for k, v in all_meta.items():
        _assert_not_nc(v.get('zAnatomyObject'))
        for s in v.get('srcObjects', []):
            _assert_not_nc(s)

    OUT_META_PATH.write_text(json.dumps(all_meta, indent=1))
    OUT_CURVES_PATH.write_text(json.dumps(all_curves, indent=1))
    print(f'[v6_nhu] Wrote {OUT_META_PATH} ({len(all_meta)} entries) & {OUT_CURVES_PATH} in {time.time()-t0:.1f}s', flush=True)


if __name__ == '__main__':
    main()
