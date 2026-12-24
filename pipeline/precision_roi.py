"""Shared Stage 1 Step 1.3 ROI, raw-GLB round-trip, packing, and primitive-builder helpers.

Provides:
- POD_RAW_GLB, POD_PACKED_GLB, POD_MANIFEST mappings for all 7 SonoBody pods.
- get_pod_roi_specs_three / get_pod_roi_boxes_three / get_pod_roi_filter_fn matching
  tests/anatomy/verify_anatomical_precision.py identically (both Right & Left presets +
  src/education/diagnosticViews.ts).
- load_pod_scene_raw: lossless binary GLB loader preserving COLOR_0, TEXCOORD_0/1, NORMAL,
  and all node/mesh/manifest extras.
- save_and_pack_pod: runs quantization_safe_polish_scene (-vp 16), preserves/re-bakes
  attributes cleanly, mirrors node.extras & mesh.extras, writes raw GLB + manifest +
  optional elliptical curves, and packs via pipeline/pack_glb_with_fibres.py.
- make_elliptical_tube_mesh: watertight positive-volume elliptical tube in Three.js metres
  with Bishop parallel transport frame, smooth normals, and longitudinal fibre TEXCOORD_0/1.
- make_draped_sheet_mesh: clean open 2-manifold sheet with BFS-consistent normals and
  acoustic-sheet metadata.
"""
from __future__ import annotations

import json
import math
import struct
import subprocess
import sys
from collections import deque
from pathlib import Path
from typing import Any, Callable

import numpy as np
import trimesh
from scipy.interpolate import PchipInterpolator

PIPE_DIR = Path(__file__).resolve().parent
if str(PIPE_DIR) not in sys.path:
    sys.path.insert(0, str(PIPE_DIR))

from config import (  # noqa: E402
    CACHE_DIR,
    MIN_MESH_R_M,
    POD_SPECS,
    PRESETS_MANIFEST_PATH,
    ROOT,
    pod_manifest_path,
    pod_packed_glb_path,
    pod_raw_glb_path,
)
from mesh_repair import (  # noqa: E402
    open_sheet_topology_stats,
    quantization_safe_polish_scene,
)
from process import (  # noqa: E402
    GLB,
    cotan_laplacian,
    fibre_field,
    smooth_scalar,
    tube_fibre,
    vertex_normals,
)

POD_RAW_GLB: dict[str, Path] = {pod: pod_raw_glb_path(pod) for pod in POD_SPECS}
POD_PACKED_GLB: dict[str, Path] = {pod: pod_packed_glb_path(pod) for pod in POD_SPECS}
POD_MANIFEST: dict[str, Path] = {pod: pod_manifest_path(pod) for pod in POD_SPECS}

_OPTIONAL_EXTRAS_KEYS = (
    'sheetThicknessMm',
    'sheetAnisotropy',
    'continuityId',
    'layerRole',
    'parentOrganId',
)

_GLTF_CTYPE_TO_DTYPE: dict[int, Any] = {
    5120: np.int8,
    5121: np.uint8,
    5122: np.int16,
    5123: np.uint16,
    5125: np.uint32,
    5126: np.float32,
}

_GLTF_TYPE_COMPS: dict[str, int] = {
    'SCALAR': 1,
    'VEC2': 2,
    'VEC3': 3,
    'VEC4': 4,
    'MAT4': 16,
}

_DIAG_VIEWS_CACHE: list[dict[str, Any]] | None = None
_PRESETS_CACHE: list[dict[str, Any]] | None = None


def _load_diagnostic_views() -> list[dict[str, Any]]:
    global _DIAG_VIEWS_CACHE
    if _DIAG_VIEWS_CACHE is None:
        cmd = [
            'node',
            '--experimental-strip-types',
            '-e',
            'import { DIAGNOSTIC_VIEWS } from "./src/education/diagnosticViews.ts"; console.log(JSON.stringify(DIAGNOSTIC_VIEWS));',
        ]
        out = subprocess.check_output(cmd, cwd=str(ROOT), text=True)
        _DIAG_VIEWS_CACHE = json.loads(out)
    return _DIAG_VIEWS_CACHE


def _load_presets() -> list[dict[str, Any]]:
    global _PRESETS_CACHE
    if _PRESETS_CACHE is None:
        doc = json.loads(PRESETS_MANIFEST_PATH.read_text())
        _PRESETS_CACHE = list(doc['presets'])
    return _PRESETS_CACHE


def _probe_basis(lat: np.ndarray, beam: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    b = np.asarray(beam, dtype=np.float64)
    b = b / np.linalg.norm(b)
    l = np.asarray(lat, dtype=np.float64)
    l = l - b * np.dot(l, b)
    l = l / np.linalg.norm(l)
    elev = np.cross(l, b)
    elev = elev / np.linalg.norm(elev)
    return l, b, elev


def _runtime_probe_origin(
    skin_mesh: trimesh.Trimesh,
    anchor: np.ndarray,
    beam: np.ndarray,
    press_mm: float,
) -> np.ndarray:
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


def _make_roi_spec(
    origin: np.ndarray,
    lat: np.ndarray,
    beam: np.ndarray,
    probe: str,
    width_m: float,
    depth_m: float,
    margin_m: float,
    theta_max: float = 0.5,
    radius_m: float = 0.05,
    label: str = '',
) -> dict[str, Any]:
    l, b, elev = _probe_basis(lat, beam)
    half_w = (width_m * 0.5) if probe != 'convex' else (depth_m + radius_m) * np.sin(theta_max + 0.08)
    corners = []
    for su in (-half_w - margin_m, half_w + margin_m):
        for sd in (-margin_m, depth_m + margin_m):
            for se in (-margin_m, margin_m):
                corners.append(origin + su * l + sd * b + se * elev)
    carr = np.asarray(corners, dtype=np.float64)
    return {
        'label': label,
        'origin': origin,
        'l': l,
        'b': b,
        'elev': elev,
        'probe': probe,
        'width': width_m,
        'depth': depth_m,
        'marginM': margin_m,
        'thetaMax': theta_max,
        'radius': radius_m,
        'aabbLo': carr.min(axis=0),
        'aabbHi': carr.max(axis=0),
    }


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


def _read_accessor(gltf: dict[str, Any], blob: bytes, acc_idx: int) -> np.ndarray:
    acc = gltf['accessors'][acc_idx]
    bv = gltf['bufferViews'][acc['bufferView']]
    dtype = _GLTF_CTYPE_TO_DTYPE[int(acc['componentType'])]
    n_comp = _GLTF_TYPE_COMPS[str(acc['type'])]
    count = int(acc['count'])
    item_bytes = np.dtype(dtype).itemsize
    tight_stride = item_bytes * n_comp
    base_off = int(bv.get('byteOffset', 0)) + int(acc.get('byteOffset', 0))
    stride = int(bv.get('byteStride', tight_stride) or tight_stride)
    if stride == tight_stride:
        arr = np.frombuffer(blob, dtype=dtype, count=count * n_comp, offset=base_off).copy()
        return arr.reshape(count) if n_comp == 1 else arr.reshape(count, n_comp)
    out = np.empty((count, n_comp), dtype=dtype)
    for i in range(count):
        off = base_off + i * stride
        out[i] = np.frombuffer(blob, dtype=dtype, count=n_comp, offset=off)
    return out.reshape(count) if n_comp == 1 else out


def _load_skin_mesh_raw(pod: str) -> trimesh.Trimesh:
    raw_p = POD_RAW_GLB[pod]
    gltf, blob = _read_glb_chunks(raw_p)
    meshes = gltf.get('meshes', [])
    for node in gltf.get('nodes', []):
        m_idx = node.get('mesh')
        if m_idx is None:
            continue
        mesh = meshes[m_idx]
        ex = dict(mesh.get('extras') or {})
        ex.update(node.get('extras') or {})
        sid = ex.get('id') or node.get('name') or mesh.get('name')
        if sid == 'skin' or ex.get('category') == 'skin':
            prim = mesh['primitives'][0]
            V = _read_accessor(gltf, blob, prim['attributes']['POSITION']).astype(np.float64)
            F = _read_accessor(gltf, blob, prim['indices']).reshape(-1, 3).astype(np.int64)
            return trimesh.Trimesh(V, F, process=False, validate=False)
    raise KeyError(f'skin mesh not found in {raw_p}')


def get_pod_roi_specs_three(pod: str, margin_mm: float = 25.0) -> list[dict[str, Any]]:
    """Return exact Three.js-space ROI OBB/sector specs matching verify_anatomical_precision.py."""
    if pod not in POD_SPECS:
        raise ValueError(f'Unknown pod: {pod}')
    margin_m = float(margin_mm) * 0.001
    skin_mesh = _load_skin_mesh_raw(pod)
    specs: list[dict[str, Any]] = []

    for p in _load_presets():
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
            origin = _runtime_probe_origin(skin_mesh, anchor, beam, press_mm)
            specs.append(_make_roi_spec(
                origin, lat, beam, p['probe'], width_m, depth_m, margin_m,
                theta_max=theta_max, radius_m=radius_m, label=f'preset:{pid}:{side}',
            ))

    for v in _load_diagnostic_views():
        if v['region'] != pod:
            continue
        vid = v['id']
        width_m = 0.032 if v['probe'] == 'hockey' else (0.048 if v['probe'] == 'linear' else 0.05)
        depth_m = float(v['depthM'])
        anchor = np.asarray(v['anchorLocalM'], dtype=np.float64)
        lat = np.asarray(v['lat'], dtype=np.float64)
        beam = np.asarray(v['beam'], dtype=np.float64)
        origin = _runtime_probe_origin(skin_mesh, anchor, beam, float(v.get('pressMm', 0.0)))
        specs.append(_make_roi_spec(
            origin, lat, beam, v['probe'], width_m, depth_m, margin_m,
            label=f'diag:{vid}',
        ))

    return specs


def get_pod_roi_boxes_three(pod: str, margin_mm: float = 25.0) -> list[tuple[np.ndarray, np.ndarray]]:
    """Return Three.js-space AABB (min_xyz, max_xyz) tuples matching verify_anatomical_precision.py."""
    return [(spec['aabbLo'].copy(), spec['aabbHi'].copy()) for spec in get_pod_roi_specs_three(pod, margin_mm=margin_mm)]


def get_pod_roi_filter_fn(pod: str, margin_mm: float = 25.0) -> Callable[[np.ndarray], np.ndarray]:
    """Return an exact OBB / convex-sector vertex membership predicate matching verify_anatomical_precision.py."""
    specs = get_pod_roi_specs_three(pod, margin_mm=margin_mm)
    margin_m = float(margin_mm) * 0.001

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

    return _in_roi


def load_pod_scene_raw(pod: str) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    """Load (manifest_dict, entries_dict) from public/models/<pod>_manifest.json + .cache/<pod>_*_raw.glb.

    Preserves per-primitive POSITION, NORMAL, TEXCOORD_0, TEXCOORD_1, COLOR_0, node/mesh extras,
    and manifest metadata without trimesh stripping custom attributes.
    """
    if pod not in POD_SPECS:
        raise ValueError(f'Unknown pod: {pod}')
    man_path = POD_MANIFEST[pod]
    raw_path = POD_RAW_GLB[pod]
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


def _rebake_missing_attrs(
    V: np.ndarray,
    F: np.ndarray,
    cat: str,
    prim_type: str,
    attrs_out: dict[str, np.ndarray],
) -> None:
    """Populate fibre / AO attributes for newly created or resized meshes lacking matching arrays."""
    n = len(V)
    if 'fiber' not in attrs_out or len(attrs_out['fiber']) != n or 'fiberu' not in attrs_out or len(attrs_out['fiberu']) != n:
        try:
            if cat == 'muscle' and len(F) >= 4:
                fib, u = fibre_field('', V, F, np.zeros(len(F), np.uint8), {})
                attrs_out['fiber'] = fib
                attrs_out['fiberu'] = u
            elif cat in ('nerve', 'artery', 'vein', 'ligament', 'fascia', 'pleura', 'capsule', 'meninges') and prim_type != 'acoustic_sheet' and len(F) >= 4:
                fib, u = tube_fibre(V, F)
                attrs_out['fiber'] = fib
                attrs_out['fiberu'] = u
        except Exception:
            pass
    if 'ao' not in attrs_out or len(attrs_out['ao']) != n:
        if cat == 'bone' and len(F) >= 12:
            try:
                L = cotan_laplacian(V, F)
                vn = vertex_normals(V, F)
                hn = -(L @ V)
                H_curv = smooth_scalar(n, F, np.einsum('ij,ij->i', hn, vn), iters=4)
                sc = float(np.quantile(np.abs(H_curv), 0.95)) + 1e-12
                attrs_out['ao'] = np.clip(1.0 - 0.55 * np.clip(-H_curv / sc, 0.0, 1.0), 0.0, 1.0) ** 1.2
            except Exception:
                attrs_out['ao'] = np.ones(n, dtype=np.float64)
        else:
            attrs_out['ao'] = np.ones(n, dtype=np.float64)
    if 'tendon' not in attrs_out or len(attrs_out['tendon']) != n:
        attrs_out['tendon'] = np.zeros(n, dtype=np.float64)
    if 'aux' not in attrs_out or len(attrs_out['aux']) != n:
        attrs_out['aux'] = np.zeros(n, dtype=np.float64)


def _entry_to_collected(entry: dict[str, Any]) -> tuple[dict[str, Any], str, str, np.ndarray, np.ndarray, dict[str, np.ndarray]]:
    ex = dict(entry.get('extras') or {})
    sid = str(entry.get('id') or ex.get('id'))
    cat = str(entry.get('category') or ex.get('category') or 'unknown')
    prim_type = str(entry.get('primitiveType') or ex.get('primitiveType') or 'volumetric_solid')
    s_meta: dict[str, Any] = {
        'id': sid,
        'masterId': entry.get('masterId') or ex.get('masterId') or sid,
        'name': entry.get('name') or ex.get('name') or sid,
        'category': cat,
        'primitiveType': prim_type,
        'vesselKind': entry.get('vesselKind') or ex.get('vesselKind') or 'none',
    }
    for opt_k in _OPTIONAL_EXTRAS_KEYS:
        val = entry.get(opt_k, ex.get(opt_k))
        if val is not None:
            s_meta[opt_k] = val
    for k, v in ex.items():
        if k not in s_meta and v is not None:
            s_meta[k] = v
    man_e = entry.get('manifest') or {}
    if 'note' not in s_meta and 'note' in man_e:
        s_meta['note'] = man_e['note']

    V = np.asarray(entry['V'], dtype=np.float64)
    F = np.asarray(entry['F'], dtype=np.int64)
    n = len(V)
    src_attrs = entry.get('attrs') or {}
    attrs_out: dict[str, np.ndarray] = {}

    uv0 = entry.get('TEXCOORD_0')
    uv1 = entry.get('TEXCOORD_1')
    if uv0 is not None and uv1 is not None and len(uv0) == n and len(uv1) == n:
        uv0_a = np.asarray(uv0, dtype=np.float64)
        uv1_a = np.asarray(uv1, dtype=np.float64)
        attrs_out['fiber'] = np.column_stack([uv0_a[:, 0], uv0_a[:, 1], uv1_a[:, 0]])
        attrs_out['fiberu'] = uv1_a[:, 1].copy()
    elif 'fiber' in src_attrs and 'fiberu' in src_attrs and len(src_attrs['fiber']) == n and len(src_attrs['fiberu']) == n:
        attrs_out['fiber'] = np.asarray(src_attrs['fiber'], dtype=np.float64).copy()
        attrs_out['fiberu'] = np.asarray(src_attrs['fiberu'], dtype=np.float64).copy()

    col0 = entry.get('COLOR_0')
    if col0 is not None and len(col0) == n:
        c0 = np.asarray(col0, dtype=np.float64)
        attrs_out['tendon'] = c0[:, 0].copy()
        attrs_out['ao'] = c0[:, 1].copy()
        attrs_out['aux'] = c0[:, 2].copy()
    else:
        for k in ('tendon', 'ao', 'aux'):
            if k in src_attrs and len(src_attrs[k]) == n:
                attrs_out[k] = np.asarray(src_attrs[k], dtype=np.float64).copy()

    _rebake_missing_attrs(V, F, cat, prim_type, attrs_out)

    norm = entry.get('NORMAL')
    if norm is not None and len(norm) == n:
        attrs_out['normal'] = np.asarray(norm, dtype=np.float64).copy()
    elif 'normal' in src_attrs and len(src_attrs['normal']) == n:
        attrs_out['normal'] = np.asarray(src_attrs['normal'], dtype=np.float64).copy()
    elif len(F) > 0:
        attrs_out['normal'] = vertex_normals(V, F)
    else:
        attrs_out['normal'] = np.zeros_like(V)

    return (s_meta, sid, cat, V, F, attrs_out)


def save_and_pack_pod(
    pod: str,
    manifest_dict: dict[str, Any],
    entries: list[dict[str, Any]] | dict[str, dict[str, Any]],
    curves_override: dict[str, Any] | None = None,
    vp: int = 16,
) -> dict[str, Any]:
    """Polish, write raw GLB + manifest (+ optional elliptical curves), and pack via pack_glb_with_fibres.py."""
    if pod not in POD_SPECS:
        raise ValueError(f'Unknown pod: {pod}')
    if int(vp) != 16:
        raise ValueError(f'pack_glb_with_fibres.py requires vp=16, got vp={vp}')

    items = list(entries.values()) if isinstance(entries, dict) else list(entries)
    collected = [_entry_to_collected(e) for e in items]
    quantization_safe_polish_scene(collected, vp=int(vp))

    glb = GLB()
    manifest_structs: list[dict[str, Any]] = []
    total_tris = 0
    max_verts = 0

    for s_meta, sid, cat, Vt, F2, attrs2 in collected:
        if len(Vt) >= 65535:
            raise RuntimeError(f'{pod}:{sid} exceeded 65,535 vert limit: {len(Vt)}')
        max_verts = max(max_verts, len(Vt))
        attrs_fin = dict(attrs2)
        if len(F2) > 0:
            attrs_fin['normal'] = vertex_normals(Vt, F2)

        extras: dict[str, Any] = {
            'id': sid,
            'masterId': s_meta.get('masterId', sid),
            'name': s_meta.get('name', sid),
            'category': cat,
            'primitiveType': s_meta.get('primitiveType', 'volumetric_solid'),
            'vesselKind': s_meta.get('vesselKind', 'none'),
        }
        for opt_k in _OPTIONAL_EXTRAS_KEYS:
            if opt_k in s_meta and s_meta[opt_k] is not None:
                extras[opt_k] = s_meta[opt_k]

        glb.add_mesh(sid, Vt, F2, attrs_fin, extras)
        total_tris += len(F2)
        lo, hi = Vt.min(axis=0), Vt.max(axis=0)
        m_entry: dict[str, Any] = {
            'id': sid,
            'masterId': extras['masterId'],
            'name': extras['name'],
            'category': cat,
            'primitiveType': extras['primitiveType'],
            'vesselKind': extras['vesselKind'],
            'tris': int(len(F2)),
            'center': ((lo + hi) * 0.5).round(5).tolist(),
            'min': lo.round(5).tolist(),
            'max': hi.round(5).tolist(),
            'note': s_meta.get('note', ''),
        }
        for opt_k in _OPTIONAL_EXTRAS_KEYS:
            if opt_k in extras:
                m_entry[opt_k] = extras[opt_k]
        manifest_structs.append(m_entry)

    raw_path = POD_RAW_GLB[pod]
    packed_path = POD_PACKED_GLB[pod]
    man_path = POD_MANIFEST[pod]
    raw_path.parent.mkdir(parents=True, exist_ok=True)
    glb.write(str(raw_path))

    out_man = dict(manifest_dict)
    out_man['structures'] = manifest_structs
    man_path.write_text(json.dumps(out_man, indent=1))

    if curves_override is not None:
        curves_path = CACHE_DIR / f'{pod}_elliptical_curves.json'
        curves_path.write_text(json.dumps(curves_override, indent=1))

    subprocess.run(
        [sys.executable, str(PIPE_DIR / 'pack_glb_with_fibres.py'), str(raw_path), str(packed_path)],
        check=True,
    )
    return {
        'pod': pod,
        'structures': len(manifest_structs),
        'totalTris': total_tris,
        'maxVerts': max_verts,
        'rawBytes': int(raw_path.stat().st_size),
        'packedBytes': int(packed_path.stat().st_size),
    }


def _bishop_transport_frame(P: np.ndarray, ref_n: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Smooth twist-free Bishop parallel-transport frame (T, N1, N2) along polyline P."""
    n = len(P)
    T = np.zeros_like(P)
    T[0] = P[1] - P[0]
    T[-1] = P[-1] - P[-2]
    if n > 2:
        T[1:-1] = P[2:] - P[:-2]
    T /= np.maximum(np.linalg.norm(T, axis=1, keepdims=True), 1e-12)

    ref = np.asarray(ref_n, dtype=np.float64)
    rn = float(np.linalg.norm(ref))
    ref = (ref / rn) if rn > 1e-12 else np.array([0.0, 0.0, 1.0], dtype=np.float64)
    if abs(float(np.dot(ref, T[0]))) > 0.90:
        ref = np.array([1.0, 0.0, 0.0], dtype=np.float64)
        if abs(float(np.dot(ref, T[0]))) > 0.90:
            ref = np.array([0.0, 1.0, 0.0], dtype=np.float64)

    N1 = np.zeros_like(P)
    N2 = np.zeros_like(P)
    u0 = ref - float(np.dot(ref, T[0])) * T[0]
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
            # Rodrigues rotation
            rot = prev * math.cos(ang) + np.cross(axis, prev) * math.sin(ang) + axis * float(np.dot(axis, prev)) * (1.0 - math.cos(ang))
            rot -= float(np.dot(rot, T[i])) * T[i]
            N1[i] = rot / max(float(np.linalg.norm(rot)), 1e-12)
        else:
            prev = N1[i - 1] - float(np.dot(N1[i - 1], T[i])) * T[i]
            N1[i] = prev / max(float(np.linalg.norm(prev)), 1e-12)
        N2[i] = np.cross(T[i], N1[i])
    return T, N1, N2


def _as_profile_array(val: float | np.ndarray | list[float], n: int, name: str) -> np.ndarray:
    if np.ndim(val) == 0:
        return np.full(n, float(val), dtype=np.float64)
    arr = np.asarray(val, dtype=np.float64).ravel()
    if len(arr) != n:
        raise ValueError(f'{name} length {len(arr)} != len(pts_three) {n}')
    return arr


def make_elliptical_tube_mesh(
    pts_three: np.ndarray,
    r_maj_mm: float | np.ndarray | list[float],
    r_min_mm: float | np.ndarray | list[float],
    roll_rad: float | np.ndarray | list[float] | None = None,
    ref_n: tuple[float, float, float] = (0.0, 0.0, 1.0),
    n_ring: int = 16,
    min_tris: int = 720,
) -> tuple[np.ndarray, np.ndarray, dict[str, np.ndarray]]:
    """Build a strictly closed, positive-volume elliptical tube in Three.js metres.

    Returns (V, F, attrs) where attrs carries smooth normals and longitudinal fibre TEXCOORD_0/1.
    Guarantees len(F) >= min_tris and zero degenerate / open / non-manifold defects.
    """
    P_in = np.asarray(pts_three, dtype=np.float64)
    if P_in.ndim != 2 or P_in.shape[1] != 3 or len(P_in) < 2:
        raise ValueError(f'pts_three must have shape (N>=2, 3), got {P_in.shape}')
    n_seg = max(8, int(n_ring))
    rm_in = np.maximum(_as_profile_array(r_maj_mm, len(P_in), 'r_maj_mm') * 0.001, MIN_MESH_R_M)
    rn_in = np.maximum(_as_profile_array(r_min_mm, len(P_in), 'r_min_mm') * 0.001, MIN_MESH_R_M)
    rl_in = np.zeros(len(P_in), dtype=np.float64) if roll_rad is None else _as_profile_array(roll_rad, len(P_in), 'roll_rad')

    # Deduplicate consecutive identical control points before arc-length parameterization
    keep = [0]
    for i in range(1, len(P_in)):
        if float(np.linalg.norm(P_in[i] - P_in[keep[-1]])) > 1e-8:
            keep.append(i)
    if len(keep) < 2:
        raise ValueError('pts_three has zero arc length')
    P_in = P_in[keep]
    rm_in = rm_in[keep]
    rn_in = rn_in[keep]
    rl_in = rl_in[keep]

    seg_lens = np.linalg.norm(np.diff(P_in, axis=0), axis=1)
    arc = np.concatenate([[0.0], np.cumsum(seg_lens)])
    total_len = float(arc[-1])
    if total_len <= 1e-8:
        raise ValueError('pts_three has zero total arc length')

    # Total tris for M rings and n_seg circumferential verts = 2 * M * n_seg
    req_rings = max(len(P_in), int(math.ceil(max(int(min_tris), 32) / float(2 * n_seg))))
    s_new = np.linspace(0.0, total_len, req_rings)
    if len(P_in) >= 3 and req_rings > len(P_in):
        P = np.column_stack([PchipInterpolator(arc, P_in[:, c])(s_new) for c in range(3)])
    elif req_rings > len(P_in):
        P = np.column_stack([np.interp(s_new, arc, P_in[:, c]) for c in range(3)])
    else:
        P = P_in
    rm = np.interp(s_new, arc, rm_in) if len(P) != len(P_in) else rm_in
    rn = np.interp(s_new, arc, rn_in) if len(P) != len(P_in) else rn_in
    rl = np.interp(s_new, arc, rl_in) if len(P) != len(P_in) else rl_in
    u_arc = s_new / total_len

    T, N1, N2 = _bishop_transport_frame(P, np.asarray(ref_n, dtype=np.float64))
    th = np.linspace(0.0, 2.0 * math.pi, n_seg, endpoint=False)
    ct = np.cos(th)
    st = np.sin(th)

    M = len(P)
    V_list: list[np.ndarray] = []
    fib_list: list[np.ndarray] = []
    fu_list: list[float] = []
    for i in range(M):
        cr, sr = math.cos(float(rl[i])), math.sin(float(rl[i]))
        a1 = cr * N1[i] + sr * N2[i]
        a2 = -sr * N1[i] + cr * N2[i]
        ring = P[i][None, :] + (ct * rm[i])[:, None] * a1[None, :] + (st * rn[i])[:, None] * a2[None, :]
        V_list.append(ring)
        fib_list.append(np.repeat(T[i][None, :], n_seg, axis=0))
        fu_list.extend([float(u_arc[i])] * n_seg)

    c0_idx = M * n_seg
    c1_idx = c0_idx + 1
    V_list.append(P[0][None, :])
    V_list.append(P[-1][None, :])
    fib_list.append(T[0][None, :])
    fib_list.append(T[-1][None, :])
    fu_list.extend([0.0, 1.0])

    V = np.vstack(V_list).astype(np.float64)
    fib = np.vstack(fib_list).astype(np.float64)
    fu = np.asarray(fu_list, dtype=np.float64)

    F: list[list[int]] = []
    for i in range(M - 1):
        base0 = i * n_seg
        base1 = (i + 1) * n_seg
        for j in range(n_seg):
            j2 = (j + 1) % n_seg
            a = base0 + j
            b = base0 + j2
            c = base1 + j
            d = base1 + j2
            F.append([a, b, c])
            F.append([b, d, c])
    for j in range(n_seg):
        j2 = (j + 1) % n_seg
        F.append([c0_idx, j2, j])
        F.append([c1_idx, (M - 1) * n_seg + j, (M - 1) * n_seg + j2])

    F_arr = np.asarray(F, dtype=np.int64)
    m_chk = trimesh.Trimesh(V, F_arr, process=False, validate=False)
    if m_chk.volume < 0.0:
        F_arr = F_arr[:, ::-1].copy()

    vn = vertex_normals(V, F_arr)
    uv0 = fib[:, :2].astype(np.float32)
    uv1 = np.column_stack([fib[:, 2], fu]).astype(np.float32)
    col0 = np.column_stack([
        np.zeros(len(V), dtype=np.float32),
        np.ones(len(V), dtype=np.float32),
        np.zeros(len(V), dtype=np.float32),
        np.ones(len(V), dtype=np.float32),
    ])
    attrs = {
        'normal': vn,
        'fiber': fib,
        'fiberu': fu,
        'tendon': np.zeros(len(V), dtype=np.float64),
        'ao': np.ones(len(V), dtype=np.float64),
        'aux': np.zeros(len(V), dtype=np.float64),
        'NORMAL': vn.astype(np.float32),
        'TEXCOORD_0': uv0,
        'TEXCOORD_1': uv1,
        'COLOR_0': col0,
    }
    return V, F_arr, attrs


def _make_winding_consistent_open(F: np.ndarray) -> np.ndarray:
    """BFS across shared interior edges to orient all triangles consistently without filling holes."""
    F_out = np.asarray(F, dtype=np.int64).copy()
    n_f = len(F_out)
    if n_f <= 1:
        return F_out

    edge_map: dict[tuple[int, int], list[tuple[int, int, int]]] = {}
    for fi in range(n_f):
        tri = F_out[fi]
        for a, b in ((int(tri[0]), int(tri[1])), (int(tri[1]), int(tri[2])), (int(tri[2]), int(tri[0]))):
            key = (a, b) if a < b else (b, a)
            edge_map.setdefault(key, []).append((fi, a, b))

    adj: list[list[tuple[int, bool]]] = [[] for _ in range(n_f)]
    for inc in edge_map.values():
        if len(inc) == 2:
            (f1, a1, b1), (f2, a2, b2) = inc
            # Consistent manifold orientation requires opposite directed half-edges on shared edge
            same_dir = (a1 == a2 and b1 == b2)
            adj[f1].append((f2, same_dir))
            adj[f2].append((f1, same_dir))

    visited = np.zeros(n_f, dtype=bool)
    for start in range(n_f):
        if visited[start]:
            continue
        visited[start] = True
        q: deque[int] = deque([start])
        while q:
            u = q.popleft()
            for v, flip in adj[u]:
                if not visited[v]:
                    if flip:
                        F_out[v] = F_out[v, ::-1]
                        # Flipping F_out[v] toggles parity of its remaining adjacencies
                        for k_idx in range(len(adj[v])):
                            nbr, fl = adj[v][k_idx]
                            adj[v][k_idx] = (nbr, not fl)
                    visited[v] = True
                    q.append(v)
    return F_out


def make_draped_sheet_mesh(
    grid_V: np.ndarray,
    grid_F: np.ndarray,
    thickness_mm: float = 0.25,
    anisotropy: float = 0.85,
) -> tuple[np.ndarray, np.ndarray, dict[str, np.ndarray], dict[str, Any]]:
    """Clean an open 2-manifold sheet mesh with BFS-consistent normals and acoustic-sheet metadata.

    Returns (V, F, attrs, extras_meta).
    """
    V_in = np.asarray(grid_V, dtype=np.float64)
    F_in = np.asarray(grid_F, dtype=np.int64)
    m = trimesh.Trimesh(V_in, F_in, process=True, validate=False)
    m.update_faces(m.nondegenerate_faces(height=1e-10))
    m.merge_vertices()
    m.update_faces(m.unique_faces())
    m.remove_unreferenced_vertices()
    V = np.asarray(m.vertices, dtype=np.float64)
    F = _make_winding_consistent_open(np.asarray(m.faces, dtype=np.int64))

    dup_v, deg_f, op_e, nm_e, bad_b, _ = open_sheet_topology_stats(V, F, count_comps=False)
    if dup_v != 0 or deg_f != 0 or nm_e != 0 or bad_b != 0 or op_e == 0:
        raise ValueError(
            f'make_draped_sheet_mesh expects clean open 2-manifold sheet; '
            f'got dup_v={dup_v}, deg_f={deg_f}, open_e={op_e}, nonman_e={nm_e}, bad_bnd={bad_b}'
        )

    vn = vertex_normals(V, F)
    fib = np.zeros((len(V), 3), dtype=np.float64)
    fu = np.zeros(len(V), dtype=np.float64)
    col0 = np.column_stack([
        np.zeros(len(V), dtype=np.float32),
        np.ones(len(V), dtype=np.float32),
        np.zeros(len(V), dtype=np.float32),
        np.ones(len(V), dtype=np.float32),
    ])
    attrs = {
        'normal': vn,
        'fiber': fib,
        'fiberu': fu,
        'tendon': np.zeros(len(V), dtype=np.float64),
        'ao': np.ones(len(V), dtype=np.float64),
        'aux': np.zeros(len(V), dtype=np.float64),
        'NORMAL': vn.astype(np.float32),
        'TEXCOORD_0': np.zeros((len(V), 2), dtype=np.float32),
        'TEXCOORD_1': np.zeros((len(V), 2), dtype=np.float32),
        'COLOR_0': col0,
    }
    extras_meta: dict[str, Any] = {
        'primitiveType': 'acoustic_sheet',
        'sheetThicknessMm': float(thickness_mm),
        'sheetAnisotropy': float(anisotropy),
    }
    return V, F, attrs, extras_meta
