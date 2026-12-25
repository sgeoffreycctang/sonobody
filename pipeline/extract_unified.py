"""Unified headless Blender extractor for ARCH-3D (all 7 SonoBody pods).

Run via Blender:
  blender --background --python pipeline/extract_unified.py -- --mode extract --pods head_face,thorax_abd,spine_pain,hip,lower_limb
  blender --background --python pipeline/extract_unified.py -- --mode all --pods all

Verifies Startup.blend SHA-256 & byte size, optionally audits ALL 7,184 objects (strictly blocking
all 132/132 CC-BY-NC / CC-BY-NC-SA objects + verifying zero unexpected NC tags),
and exports lossless .cache/<pod>_lossless.{npz,json} with aligned per-face FL flags
(1 = tendon/aponeurosis, 2 = cartilage) and process=False zero-drop arrays.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

import bmesh
import bpy
try:
    import numpy as np
except ModuleNotFoundError:
    _sp = Path('/home/antigravity/.venv-sp/lib/python3.12/site-packages')
    if _sp.is_dir():
        sys.path.append(str(_sp))
    import numpy as np
from mathutils import Vector

PIPE_DIR = Path(__file__).resolve().parent
ROOT = PIPE_DIR.parent
sys.path.insert(0, str(PIPE_DIR))

import config  # noqa: E402
import unified_schema as schema  # noqa: E402

CACHE_DIR = config.CACHE_DIR
CACHE_DIR.mkdir(parents=True, exist_ok=True)


def verify_startup_blend(blend_path: Path) -> tuple[int, str]:
    size = blend_path.stat().st_size
    h = hashlib.sha256()
    with blend_path.open('rb') as fp:
        for chunk in iter(lambda: fp.read(1024 * 1024), b''):
            h.update(chunk)
    sha = h.hexdigest()
    if size != config.STARTUP_BLEND_SIZE:
        raise RuntimeError(f'Startup.blend size mismatch: got {size}, expected {config.STARTUP_BLEND_SIZE}')
    if sha != config.STARTUP_BLEND_SHA256:
        raise RuntimeError(f'Startup.blend SHA-256 mismatch: got {sha}, expected {config.STARTUP_BLEND_SHA256}')
    return size, sha


def is_nonempty_mesh_or_curve(obj) -> bool:
    if obj.type == 'MESH':
        return obj.data is not None and len(obj.data.vertices) > 0 and len(obj.data.polygons) > 0
    if obj.type == 'CURVE':
        if obj.data is None or len(obj.data.splines) == 0:
            return False
        return any(len(sp.bezier_points) > 0 or len(sp.points) > 0 for sp in obj.data.splines)
    return False


def world_bbox_mm(obj) -> tuple[list[float], list[float]] | None:
    if not hasattr(obj, 'bound_box') or obj.bound_box is None:
        return None
    pts = [obj.matrix_world @ Vector(c) * 1000.0 for c in obj.bound_box]
    if not pts:
        return None
    lo = [round(min(float(p[i]) for p in pts), 3) for i in range(3)]
    hi = [round(max(float(p[i]) for p in pts), 3) for i in range(3)]
    return lo, hi


def extract_raw_curve_mm(obj) -> tuple[list[dict[str, Any]], list[float]]:
    """Export un-inflated Bezier/NURBS curves in master world mm with raw radii (NO 0.28 mm floor)."""
    bevel_depth_m = float(obj.data.bevel_depth)
    splines_out = []
    all_raw_r = []
    mw = obj.matrix_world
    for sp_idx, sp in enumerate(obj.data.splines):
        pts_out = []
        if sp.type == 'BEZIER':
            for bp in sp.bezier_points:
                wco = mw @ bp.co
                hl = mw @ bp.handle_left
                hr = mw @ bp.handle_right
                r_raw_mm = float(bp.radius) * bevel_depth_m * 1000.0
                all_raw_r.append(r_raw_mm)
                pts_out.append({
                    'co_mm': [round(float(wco.x) * 1000.0, 4), round(float(wco.y) * 1000.0, 4), round(float(wco.z) * 1000.0, 4)],
                    'handle_left_mm': [round(float(hl.x) * 1000.0, 4), round(float(hl.y) * 1000.0, 4), round(float(hl.z) * 1000.0, 4)],
                    'handle_right_mm': [round(float(hr.x) * 1000.0, 4), round(float(hr.y) * 1000.0, 4), round(float(hr.z) * 1000.0, 4)],
                    'radius_factor': round(float(bp.radius), 6),
                    'raw_r_mm': round(r_raw_mm, 6),
                    'tilt_rad': round(float(bp.tilt), 6),
                })
        else:
            for pt in sp.points:
                wco = mw @ Vector((pt.co.x, pt.co.y, pt.co.z))
                r_raw_mm = float(pt.radius) * bevel_depth_m * 1000.0
                all_raw_r.append(r_raw_mm)
                pts_out.append({
                    'co_mm': [round(float(wco.x) * 1000.0, 4), round(float(wco.y) * 1000.0, 4), round(float(wco.z) * 1000.0, 4)],
                    'weight': round(float(pt.co.w), 6),
                    'radius_factor': round(float(pt.radius), 6),
                    'raw_r_mm': round(r_raw_mm, 6),
                    'tilt_rad': round(float(pt.tilt), 6),
                })
        splines_out.append({
            'spline_index': sp_idx,
            'type': sp.type,
            'use_cyclic_u': bool(sp.use_cyclic_u),
            'resolution_u': int(sp.resolution_u),
            'points': pts_out,
        })
    return splines_out, all_raw_r


def bake_object_to_mesh(obj, use_mesh_surv_floor: bool = False):
    """Evaluate object to world-space mesh without modifying raw curve radii unless display floor needed."""
    old_bevel = None
    old_mode = None
    old_bevel_obj = None
    if obj.type == 'CURVE':
        c = obj.data
        c.use_fill_caps = True
        c.resolution_u = max(c.resolution_u, 18)
        c.bevel_resolution = max(c.bevel_resolution, 6)
        if use_mesh_surv_floor and c.bevel_depth <= 0.0:
            old_bevel = c.bevel_depth
            c.bevel_depth = 0.00020
        elif use_mesh_surv_floor and c.bevel_depth < 0.00018:
            old_bevel = c.bevel_depth
            c.bevel_depth = 0.00018
        if c.bevel_depth <= 0.0 and getattr(c, 'bevel_object', None) is None:
            old_bevel = c.bevel_depth
            c.bevel_depth = 0.00025
    dg = bpy.context.evaluated_depsgraph_get()
    eo = obj.evaluated_get(dg)
    me = bpy.data.meshes.new_from_object(eo)
    if len(me.polygons) == 0 and obj.type == 'CURVE' and getattr(obj.data, 'bevel_object', None) is not None:
        old_bevel_obj = obj.data.bevel_object
        old_mode = obj.data.bevel_mode
        if old_bevel is None:
            old_bevel = obj.data.bevel_depth
        obj.data.bevel_object = None
        obj.data.bevel_mode = 'ROUND'
        obj.data.bevel_depth = max(obj.data.bevel_depth, 0.00028)
        bpy.data.meshes.remove(me)
        dg = bpy.context.evaluated_depsgraph_get()
        eo = obj.evaluated_get(dg)
        me = bpy.data.meshes.new_from_object(eo)
    me.transform(obj.matrix_world)
    if obj.type == 'CURVE':
        if old_bevel_obj is not None:
            obj.data.bevel_object = old_bevel_obj
        if old_mode is not None:
            obj.data.bevel_mode = old_mode
        if old_bevel is not None:
            obj.data.bevel_depth = old_bevel
    return me


def mesh_to_arrays_preserve_fl(me, mat_names: list[str]) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Triangulate bmesh while retaining exact per-face material FL flags (1=tendon/aponeurosis, 2=cartilage)."""
    bm = bmesh.new()
    bm.from_mesh(me)
    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    bm.verts.ensure_lookup_table()
    V = np.array([v.co[:] for v in bm.verts], dtype=np.float32)
    F = np.array([[v.index for v in f.verts] for f in bm.faces], dtype=np.int32)
    FL = np.zeros(len(bm.faces), dtype=np.uint8)
    for fi, f in enumerate(bm.faces):
        mn = mat_names[f.material_index].lower() if f.material_index < len(mat_names) else ''
        if 'tendon' in mn or 'aponeur' in mn:
            FL[fi] = 1
        elif 'cartilage' in mn:
            FL[fi] = 2
    bm.free()
    return V, F, FL


def _parse_pods(pods_arg: str) -> list[str]:
    raw = pods_arg.strip().lower()
    if raw == 'all':
        return list(schema.ALL_PODS)
    pods = [p.strip() for p in raw.split(',') if p.strip()]
    for p in pods:
        if p not in schema.ALL_PODS:
            raise ValueError(f'Unknown pod "{p}". Valid: {schema.ALL_PODS}')
    return pods


def main() -> None:
    argv = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument('--mode', choices=('audit', 'extract', 'all'), default='all')
    ap.add_argument('--pods', default='all', help='Comma-separated pod names or "all"')
    args = ap.parse_args(argv)

    pods = _parse_pods(args.pods)
    blend_path = Path(config.resolve_blend_path(must_exist=True))
    size, sha = verify_startup_blend(blend_path)
    print(f'[extract_unified] Verified Startup.blend: {blend_path} ({size} bytes, sha256={sha}) mode={args.mode} pods={pods}', flush=True)

    ta2_idx = schema.load_ta2_taxonomy()
    print(f'[extract_unified] Loaded TA2.csv entries: {len(ta2_idx)}', flush=True)

    audit_path = CACHE_DIR / 'source_audit_all_objects.json'
    curves_path = CACHE_DIR / 'source_curves_mm.json'

    if args.mode in ('audit', 'all'):
        bpy.ops.wm.open_mainfile(filepath=str(blend_path))
        col_map: dict[str, list[str]] = {}
        for col in bpy.data.collections:
            for o in col.all_objects:
                lst = col_map.setdefault(o.name, [])
                if col.name not in lst:
                    lst.append(col.name)

        audit_rows: list[dict[str, Any]] = []
        curves_out: dict[str, Any] = {}
        nc_blocked_names: list[str] = []
        unexpected_lic_hits: list[dict[str, str]] = []
        nonempty_mc = 0

        for mat in bpy.data.materials:
            if schema.UNEXPECTED_LIC_RE.search(mat.name):
                unexpected_lic_hits.append({'kind': 'material', 'name': mat.name, 'detail': ''})

        for obj in sorted(bpy.data.objects, key=lambda x: x.name):
            name = obj.name
            is_nc = bool(schema.NC_BLOCKED_RE.search(name))
            if is_nc:
                nc_blocked_names.append(name)
            else:
                for k in obj.keys():
                    v = str(obj[k])
                    if schema.UNEXPECTED_LIC_RE.search(f'{k} {v}'):
                        unexpected_lic_hits.append({'kind': 'obj_prop', 'name': name, 'detail': f'{k}={v[:80]}'})

            is_ne = is_nonempty_mesh_or_curve(obj)
            if is_ne:
                nonempty_mc += 1
            bb = world_bbox_mm(obj) if is_ne else None
            pod_route, route_reason = schema.default_include_pod_for_object(name, obj.type, bb)
            ta2 = schema.lookup_ta2(name, ta2_idx) if not is_nc else None
            lic = 'EXCLUDED_NC' if is_nc else (schema.classify_license(name, 'z_anatomy_direct', pod_route) if is_ne else 'N/A')

            audit_rows.append({
                'name': name,
                'type': obj.type,
                'nonempty': is_ne,
                'ncBlocked': is_nc,
                'podRoute': pod_route,
                'routeReason': route_reason,
                'license': lic,
                'ta2Id': ta2['ta2Id'] if ta2 else None,
                'ta2English': ta2['english'] if ta2 else None,
                'collections': col_map.get(name, []),
                'bboxMm': {'min': bb[0], 'max': bb[1]} if bb else None,
            })

            if obj.type == 'CURVE' and is_ne and not is_nc:
                splines_mm, raw_r = extract_raw_curve_mm(obj)
                curves_out[name] = {
                    'name': name,
                    'bevel_depth_m': round(float(obj.data.bevel_depth), 8),
                    'raw_r_min_mm': round(float(min(raw_r)), 6) if raw_r else 0.0,
                    'raw_r_max_mm': round(float(max(raw_r)), 6) if raw_r else 0.0,
                    'splines': splines_mm,
                }

        if unexpected_lic_hits:
            raise RuntimeError(f'Unexpected CC-BY-NC license marker found outside 132 blocked objects: {unexpected_lic_hits[:5]}')

        audit_path.write_text(json.dumps({
            'sourceBlend': str(blend_path),
            'sha256': sha,
            'sizeBytes': size,
            'totalObjects': len(audit_rows),
            'nonEmptyMeshOrCurve': nonempty_mc,
            'ncBlockedCount': len(nc_blocked_names),
            'ncBlockedNames': sorted(nc_blocked_names),
            'unexpectedLicenseHits': unexpected_lic_hits,
            'ta2MatchedCount': sum(1 for r in audit_rows if r['ta2Id'] is not None),
            'objects': audit_rows,
        }, indent=1))

        curves_path.write_text(json.dumps({
            'sourceBlend': str(blend_path),
            'sha256': sha,
            'clampedFloorMm': 0.0,
            'curveCount': len(curves_out),
            'curves': curves_out,
        }, indent=1))
        print(
            f'[extract_unified] Audited {len(audit_rows)} objs ({nonempty_mc} nonempty), '
            f'ta2Matched={sum(1 for r in audit_rows if r["ta2Id"] is not None)}, '
            f'blocked NC={len(nc_blocked_names)}, curves={len(curves_out)}',
            flush=True,
        )
    else:
        if not audit_path.is_file() or not curves_path.is_file():
            raise RuntimeError('Cached source_audit_all_objects.json / source_curves_mm.json missing; run --mode all first.')
        aud_meta = json.loads(audit_path.read_text())
        if int(aud_meta.get('ncBlockedCount', 0)) < 132:
            raise RuntimeError(f'Unexpected cached ncBlockedCount={aud_meta.get("ncBlockedCount")}')
        print(f'[extract_unified] Reusing cached audit ({aud_meta["totalObjects"]} objs, blocked NC={aud_meta["ncBlockedCount"]})', flush=True)

    if args.mode not in ('extract', 'all'):
        return

    pod_specs_loaded = {}
    want_names: set[str] = set()
    attach_prefixes_all: set[str] = set()
    for pod in pods:
        singles, groups_keep, unmerged_edges, skin_regions, pin_names, attach_prefix = schema.build_pod_entries(pod)
        pod_specs_loaded[pod] = (singles, groups_keep, unmerged_edges, skin_regions, pin_names, attach_prefix)
        want_names.update(e['src'] for e in singles)
        for g in groups_keep:
            spec = g['spec']
            if not (len(spec) == 2 and spec[0] == 'COLLECTION'):
                want_names.update(spec)
        want_names.update(skin_regions)
        want_names.update(pin_names)
        for prefs in attach_prefix.values():
            attach_prefixes_all.update(prefs)

    # Also support COLLECTION-based GROUPS (if any catalog uses ('COLLECTION', name))
    has_col_groups = any(
        len(g['spec']) == 2 and g['spec'][0] == 'COLLECTION'
        for pod in pods
        for g in pod_specs_loaded[pod][1]
    )

    bpy.ops.wm.read_factory_settings(use_empty=True)
    col_obj_names: dict[str, list[str]] = {}
    if has_col_groups:
        # Read cached collection map from source_audit_all_objects.json to avoid loading full 307MB blend
        aud = json.loads(audit_path.read_text())
        for row in aud.get('objects', []):
            if row.get('ncBlocked') or not row.get('nonempty'):
                continue
            for cn in row.get('collections', []):
                col_obj_names.setdefault(cn, []).append(row['name'])
        for pod in pods:
            for g in pod_specs_loaded[pod][1]:
                spec = g['spec']
                if len(spec) == 2 and spec[0] == 'COLLECTION':
                    want_names.update(col_obj_names.get(spec[1], []))

    with bpy.data.libraries.load(str(blend_path), link=False) as (df, dt):
        avail = set(df.objects)
        att_want = {
            n for n in avail
            if any(n.startswith(p) for p in attach_prefixes_all)
            and (n.endswith('.o') or n.endswith('.e') or '.o.' in n or '.e.' in n)
            and not schema.NC_BLOCKED_RE.search(n)
        }
        want_safe = {n for n in want_names if not schema.NC_BLOCKED_RE.search(n)}
        dt.objects = sorted((want_safe & avail) | att_want)

    objs_by_name = {}
    for o in dt.objects:
        if o is None or schema.NC_BLOCKED_RE.search(o.name):
            continue
        bpy.context.collection.objects.link(o)
        objs_by_name[o.name] = o
    print(f'[extract_unified] Linked {len(objs_by_name)} minimal objects for {pods}', flush=True)

    nc_leaks = 0
    for pod in pods:
        singles, groups_keep, unmerged_edges, skin_regions, pin_names, attach_prefix = pod_specs_loaded[pod]
        arrays: dict[str, np.ndarray] = {}
        meta_structs: list[dict[str, Any]] = []
        attachments: dict[str, int] = {}
        pins: dict[str, list[float]] = {}
        fl_summary = {'tendon_faces': 0, 'cartilage_faces': 0, 'total_faces': 0}

        for entry in singles:
            src = entry['src']
            sid = entry['sid']
            if schema.NC_BLOCKED_RE.search(src):
                nc_leaks += 1
                raise RuntimeError(f'NC leak blocked in {pod}: {src}')
            o = objs_by_name.get(src)
            if o is None or o.type not in ('MESH', 'CURVE'):
                continue
            mat_names = [m.name if m else '' for m in o.data.materials] if hasattr(o.data, 'materials') else []
            me = bake_object_to_mesh(o, use_mesh_surv_floor=False)
            V, F, FL = mesh_to_arrays_preserve_fl(me, mat_names)
            bpy.data.meshes.remove(me)
            if len(F) == 0:
                continue

            arrays[f'{sid}__V'] = V
            arrays[f'{sid}__F'] = F
            arrays[f'{sid}__FL'] = FL
            # Keep raw un-decimated source for explicit pilot landmark Hausdorff verification
            if pod in ('neck_bp', 'upper_limb') and entry.get('landmark_budget') is not None:
                arrays[f'{sid}__SRC_V'] = V.copy()
                arrays[f'{sid}__SRC_F'] = F.copy()

            t_cnt = int((FL == 1).sum())
            c_cnt = int((FL == 2).sum())
            fl_summary['tendon_faces'] += t_cnt
            fl_summary['cartilage_faces'] += c_cnt
            fl_summary['total_faces'] += int(len(F))

            ta2 = schema.lookup_ta2(src, ta2_idx)
            lic = schema.classify_license(src, 'z_anatomy_direct', pod)
            prim_meta = schema.get_primitive_metadata(sid, entry['category'], pod=pod)
            meta_structs.append({
                'id': sid,
                'src': src,
                'src_objects': [src],
                'name': entry['name'],
                'category': entry['category'],
                'is_curve': o.type == 'CURVE',
                'verts': int(len(V)),
                'tris': int(len(F)),
                'fl_tendon_faces': t_cnt,
                'fl_cartilage_faces': c_cnt,
                'keep_whole': bool(entry.get('keep_whole', False)),
                'is_unmerged_child': bool(entry.get('is_unmerged_child', False)),
                'parent_group_id': entry.get('parent_group_id'),
                'landmark_budget': entry.get('landmark_budget'),
                'license': lic,
                'ta2Id': ta2['ta2Id'] if ta2 else None,
                **prim_meta,
            })

        for g in groups_keep:
            spec = g['spec']
            sid = g['sid']
            if len(spec) == 2 and spec[0] == 'COLLECTION':
                spec_names = col_obj_names.get(spec[1], [])
            else:
                spec_names = spec
            group_objs = [
                objs_by_name[n] for n in dict.fromkeys(spec_names)
                if n in objs_by_name and objs_by_name[n].type in ('MESH', 'CURVE') and not schema.NC_BLOCKED_RE.search(n)
            ]
            if not group_objs:
                continue
            all_V = []
            all_F = []
            all_FL = []
            v_off = 0
            used_names = []
            for go in group_objs:
                mat_names = [m.name if m else '' for m in go.data.materials] if hasattr(go.data, 'materials') else []
                gme = bake_object_to_mesh(go, use_mesh_surv_floor=False)
                gV, gF, gFL = mesh_to_arrays_preserve_fl(gme, mat_names)
                bpy.data.meshes.remove(gme)
                if len(gF) == 0:
                    continue
                all_V.append(gV)
                all_F.append(gF + v_off)
                all_FL.append(gFL)
                v_off += len(gV)
                used_names.append(go.name)
            if not all_F:
                continue
            V = np.vstack(all_V).astype(np.float32)
            F = np.vstack(all_F).astype(np.int32)
            FL = np.concatenate(all_FL).astype(np.uint8)
            arrays[f'{sid}__V'] = V
            arrays[f'{sid}__F'] = F
            arrays[f'{sid}__FL'] = FL
            t_cnt = int((FL == 1).sum())
            c_cnt = int((FL == 2).sum())
            fl_summary['tendon_faces'] += t_cnt
            fl_summary['cartilage_faces'] += c_cnt
            fl_summary['total_faces'] += int(len(F))
            prim_meta = schema.get_primitive_metadata(sid, g['category'], pod=pod)
            meta_structs.append({
                'id': sid,
                'src': f'GROUP:{len(used_names)}',
                'src_objects': used_names,
                'name': g['name'],
                'category': g['category'],
                'is_curve': False,
                'verts': int(len(V)),
                'tris': int(len(F)),
                'fl_tendon_faces': t_cnt,
                'fl_cartilage_faces': c_cnt,
                'keep_whole': True,
                'is_unmerged_child': False,
                'parent_group_id': None,
                'landmark_budget': None,
                'license': 'CC BY-SA 4.0',
                **prim_meta,
            })

        # Skin outer envelope
        skin_parts = [objs_by_name[n] for n in dict.fromkeys(skin_regions) if n in objs_by_name and not schema.NC_BLOCKED_RE.search(n)]
        if skin_parts:
            bm = bmesh.new()
            for o in skin_parts:
                me = bake_object_to_mesh(o)
                bm.from_mesh(me)
                bpy.data.meshes.remove(me)
            bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=0.0020)
            me_sk = bpy.data.meshes.new('skin')
            bm.to_mesh(me_sk)
            bm.free()
            V, F, FL = mesh_to_arrays_preserve_fl(me_sk, [])
            bpy.data.meshes.remove(me_sk)
            arrays['skin__V'] = V
            arrays['skin__F'] = F
            arrays['skin__FL'] = FL
            meta_structs.append({
                'id': 'skin', 'src': 'regions', 'src_objects': [o.name for o in skin_parts],
                'name': 'Skin', 'category': 'skin', 'is_curve': False,
                'verts': int(len(V)), 'tris': int(len(F)),
                'fl_tendon_faces': 0, 'fl_cartilage_faces': 0,
                'keep_whole': False, 'is_unmerged_child': False, 'parent_group_id': None,
                'landmark_budget': None, 'license': 'CC BY-SA 4.0',
                'primitiveType': 'volumetric_solid', 'vesselKind': 'none',
            })

        # Muscle attachments (.o / .e)
        prefixes = sorted({p for v in attach_prefix.values() for p in v})
        if prefixes:
            for n in sorted(objs_by_name.keys()):
                if schema.NC_BLOCKED_RE.search(n):
                    continue
                if not any(n.startswith(p) for p in prefixes):
                    continue
                o = objs_by_name[n]
                if o.type != 'MESH' or len(o.data.vertices) == 0:
                    continue
                pts = np.array([(o.matrix_world @ v.co)[:] for v in o.data.vertices], dtype=np.float32)
                arrays[f'att::{n}'] = pts
                attachments[n] = int(len(pts))

        # Anatomical pins (.i)
        for n in pin_names:
            o = objs_by_name.get(n)
            if o is None or o.type != 'MESH' or len(o.data.vertices) < 2 or schema.NC_BLOCKED_RE.search(n):
                continue
            v = o.matrix_world @ o.data.vertices[1].co
            pins[n.replace('.i', '')] = [float(v.x), float(v.y), float(v.z)]

        npz_path = CACHE_DIR / f'{pod}_lossless.npz'
        json_path = CACHE_DIR / f'{pod}_lossless.json'
        np.savez_compressed(str(npz_path), **arrays)
        json_path.write_text(json.dumps({
            'pod': pod,
            'schemaVersion': 'arch3d-v5.6',
            'sourceBlendSha256': sha,
            'ncLeaks': nc_leaks,
            'flSummary': fl_summary,
            'structures': meta_structs,
            'unmergedHierarchyEdges': unmerged_edges,
            'attachments': attachments,
            'pins': pins,
        }, indent=1))
        print(
            f'[extract_unified] {pod}: {len(meta_structs)} structs, '
            f'FL(tendon={fl_summary["tendon_faces"]}, cart={fl_summary["cartilage_faces"]}, total={fl_summary["total_faces"]}), '
            f'unmergedEdges={len(unmerged_edges)}, att={len(attachments)}, pins={len(pins)}, '
            f'npz={npz_path.stat().st_size/1e6:.2f}MB, ncLeaks={nc_leaks}',
            flush=True,
        )

    assert nc_leaks == 0, f'CC-BY-NC leaks detected: {nc_leaks}'


if __name__ == '__main__':
    main()
