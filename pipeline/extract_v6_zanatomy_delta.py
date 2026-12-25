#!/usr/bin/env python3
"""Extract Wave A + Wave B Z-Anatomy Startup.blend delta cleanly for SonoBody v6.0.0.

Usage:
  PYTHONPATH=/home/antigravity/.venv-sp/lib/python3.12/site-packages \
    blender --background --python pipeline/extract_v6_zanatomy_delta.py

Outputs:
  .cache/v6_zanatomy_delta.json  (metadata, recursive collections, TA2 IDs, raw curves, exact group maps)
  .cache/v6_zanatomy_delta.npz   (per-object Blender Z-up meters V/F/FL arrays, keyed by sanitized hash/index)

Strict compliance:
  - Enforces schema.NC_BLOCKED_RE (ZERO CC-BY-NC / NC-SA objects extracted).
  - Never modifies Startup.blend or any public/models/* file.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from typing import Any

import bmesh
import bpy
import numpy as np
from mathutils import Vector

PIPE_DIR = Path(__file__).resolve().parent
if str(PIPE_DIR) not in sys.path:
    sys.path.insert(0, str(PIPE_DIR))

import config  # noqa: E402
import unified_schema as schema  # noqa: E402
from extract_unified import bake_object_to_mesh, extract_raw_curve_mm, is_nonempty_mesh_or_curve, mesh_to_arrays_preserve_fl  # noqa: E402

CACHE_DIR = config.CACHE_DIR
OUT_JSON = CACHE_DIR / 'v6_zanatomy_delta.json'
OUT_NPZ = CACHE_DIR / 'v6_zanatomy_delta.npz'
WAVEB_GROUPS_PATH = Path('/tmp/v6_waveb_groups.json')


def _safe_key(name: str) -> str:
    h = hashlib.sha1(name.encode('utf-8')).hexdigest()[:12]
    return f'obj_{h}'


def main() -> None:
    blend_path = Path(config.resolve_blend_path(must_exist=True))
    ta2_idx = schema.load_ta2_taxonomy()
    print(f'[v6_delta] Loading {blend_path} (TA2 entries={len(ta2_idx)})...', flush=True)

    bpy.ops.wm.open_mainfile(filepath=str(blend_path))

    # Build FULL recursive collection membership map (fixing extract_unified.py col.objects / [:4] bug!)
    col_map: dict[str, list[str]] = {}
    for col in bpy.data.collections:
        for o in col.all_objects:
            lst = col_map.setdefault(o.name, [])
            if col.name not in lst:
                lst.append(col.name)

    # Identify cerebral hemisphere collections recursively
    r_hem_names = {
        o.name
        for c in bpy.data.collections
        if 'cerebal hemisphere' in c.name.lower() and 'right' in c.name.lower()
        or 'cerebral hemisphere' in c.name.lower() and 'right' in c.name.lower()
        for o in c.all_objects
    }
    l_hem_names = {
        o.name
        for c in bpy.data.collections
        if 'cerebral hemisphere' in c.name.lower() and 'left' in c.name.lower()
        for o in c.all_objects
    }
    print(f'[v6_delta] Recursive hemisphere sets: R={len(r_hem_names)}, L={len(l_hem_names)}', flush=True)

    # Collect Wave A target object names directly from Startup.blend
    want: set[str] = set()
    want |= r_hem_names | l_hem_names

    wave_a_explicit = [
        'Epicranial aponeurosis.l',
        'Epicranial aponeurosis.r',
        'Nail plate.r', 'Nail plate.l',
        'Nail plate (foot).r', 'Nail plate (foot).l',
        'Anterior communicating artery',
        'Basilar artery',
        'Posterior segment of liver (I)',
        'Left posterior lateral segment of liver (II)',
        'Left anterior lateral segment of liver (III)',
        'Left medial segment of liver (IV)',
        'Anterior medial segment of liver (V)',
        'Anterior lateral segment of liver (VI)',
        'Posterior lateral segment of liver (VII)',
        'Posterior medial segment of liver (VIII)',
        'Patellar ligament.r', 'Patellar ligament.l',
        'Quadriceps tendon.r', 'Quadriceps tendon.l',
        'Thoracic duct', 'Cisterna chyli',
        'Phrenic nerve.r', 'Phrenic nerve.l',
        'Right lymphatic duct',
        'Puborectalis muscle.r', 'Puborectalis muscle.l',
        'Bulbospongiosus muscle', 'Ischiocavernosus muscle.r', 'Ischiocavernosus muscle.l',
        'Perineal membrane',
    ]
    for nm in wave_a_explicit:
        want.add(nm)

    # Wave A: all non-empty unselected intracranial / cerebellar / pontine / cortical arterial CURVEs
    s2p_path = PIPE_DIR / 'source_to_production_audit.json'
    sa_path = CACHE_DIR / 'source_audit_all_objects.json'
    if s2p_path.exists() and sa_path.exists():
        sa_by_name = {o['name']: o for o in json.loads(sa_path.read_text())['objects']}
        for r in json.loads(s2p_path.read_text())['rows']:
            if r.get('productionStatus') == 'EXCLUDED' and 'Not selected in primary' in str(r.get('reason', '')):
                nm = r['name']
                o = sa_by_name.get(nm, {})
                if o.get('podRoute') == 'head_face' and r.get('blenderType') in ('CURVE', 'MESH'):
                    low = nm.lower()
                    if any(k in low for k in ('cerebr', 'cerebell', 'pontine', 'basilar', 'communic', 'striate', 'callos', 'temporal branch', 'parietal', 'frontal', 'occipital', 'angular gyrus', 'precentral', 'postcentral', 'insular', 'frontobasal', 'orbitofrontal', 'temp', 'precuneus', 'cuneus', 'cingulat', 'fusiform', 'lingual', 'parahippocamp')):
                        if '?' not in nm and 'bezier' not in low and 'canal' not in low and 'medulla-path' not in low:
                            want.add(nm)

    # Wave B: all individual child objects from GROUPS specs
    waveb_groups: dict[str, Any] = {}
    if WAVEB_GROUPS_PATH.exists():
        waveb_groups = json.loads(WAVEB_GROUPS_PATH.read_text())
        for pod, gdict in waveb_groups.items():
            for sid, info in gdict.items():
                spec = info.get('spec')
                if isinstance(spec, list) and not (len(spec) == 2 and spec[0] == 'COLLECTION'):
                    for nm in spec:
                        if isinstance(nm, str):
                            want.add(nm)

    # Also grab any cerebral/gyrus/sulcus mesh in Nervous system that isn't an annotation helper
    for obj in bpy.data.objects:
        if obj.name in r_hem_names or obj.name in l_hem_names:
            want.add(obj.name)
        elif obj.type == 'CURVE' and is_nonempty_mesh_or_curve(obj):
            cols = col_map.get(obj.name, [])
            if any(c in ('Brain', 'Cerebral arterial circle', 'Arteries of brain', 'Middle cerebral artery', 'Anterior cerebral artery', 'Posterior cerebral artery', 'Vertebrobasilar system') for c in cols):
                want.add(obj.name)

    # Collect only non-NC object names we actually want, then reset to an EMPTY scene
    # via read_factory_settings + libraries.load so evaluated_depsgraph_get() avoids
    # Startup.blend's full-scene Oesophagus dependency cycle (20x faster!).
    want_safe = sorted(
        nm for nm in want
        if nm in bpy.data.objects
        and not schema.NC_BLOCKED_RE.search(nm)
        and not schema.ANN_SUFFIX_RE.search(nm)
    )
    skipped_nc: list[str] = sorted(nm for nm in want if schema.NC_BLOCKED_RE.search(nm))
    missing_names: list[str] = sorted(nm for nm in want if nm not in bpy.data.objects and not schema.NC_BLOCKED_RE.search(nm))
    print(f'[v6_delta] Selective load of {len(want_safe)} objects (nc_skipped={len(skipped_nc)}, missing={len(missing_names)})...', flush=True)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    with bpy.data.libraries.load(str(blend_path), link=False) as (df, dt):
        avail = set(df.objects)
        dt.objects = [nm for nm in want_safe if nm in avail]
    objs_loaded = {}
    for o in dt.objects:
        if o is None or schema.NC_BLOCKED_RE.search(o.name):
            continue
        bpy.context.collection.objects.link(o)
        objs_loaded[o.name] = o
    print(f'[v6_delta] Linked {len(objs_loaded)} isolated objects into empty scene; baking...', flush=True)

    objects_meta: dict[str, dict[str, Any]] = {}
    arrays: dict[str, np.ndarray] = {}
    empty_names: list[str] = []
    found_bonus: list[str] = []

    bonus_check = {
        'Patellar ligament.r', 'Patellar ligament.l', 'Quadriceps tendon.r', 'Quadriceps tendon.l',
        'Thoracic duct', 'Cisterna chyli', 'Phrenic nerve.r', 'Phrenic nerve.l',
        'Right lymphatic duct', 'Puborectalis muscle.r', 'Puborectalis muscle.l',
        'Bulbospongiosus muscle', 'Ischiocavernosus muscle.r', 'Ischiocavernosus muscle.l',
        'Perineal membrane',
    }

    for nm in sorted(objs_loaded.keys()):
        obj = objs_loaded[nm]
        if obj.type not in ('MESH', 'CURVE'):
            continue
        if not is_nonempty_mesh_or_curve(obj):
            empty_names.append(nm)
            continue
        if nm in bonus_check:
            found_bonus.append(nm)

        skey = _safe_key(nm)
        mat_names = [m.name if m else '' for m in obj.data.materials] if getattr(obj.data, 'materials', None) else []
        me = bake_object_to_mesh(obj, use_mesh_surv_floor=(obj.type == 'CURVE'))
        V, F, FL = mesh_to_arrays_preserve_fl(me, mat_names)
        bpy.data.meshes.remove(me)

        if len(F) == 0 or len(V) == 0:
            empty_names.append(nm)
            continue

        arrays[f'{skey}__V'] = V
        arrays[f'{skey}__F'] = F
        arrays[f'{skey}__FL'] = FL

        ta2 = schema.lookup_ta2(nm, ta2_idx)
        entry: dict[str, Any] = {
            'name': nm,
            'key': skey,
            'type': obj.type,
            'verts': int(len(V)),
            'tris': int(len(F)),
            'flTendon': int((FL == 1).sum()),
            'flCartilage': int((FL == 2).sum()),
            'collections': col_map.get(nm, []),
            'ta2Id': ta2['ta2Id'] if ta2 else None,
            'ta2English': ta2['english'] if ta2 else None,
            'license': schema.classify_license(nm, 'z_anatomy_direct', 'head_face' if nm in (r_hem_names | l_hem_names) else 'generic'),
            'bboxMinM': V.min(axis=0).round(6).tolist(),
            'bboxMaxM': V.max(axis=0).round(6).tolist(),
        }
        if obj.type == 'CURVE':
            splines_mm, raw_r = extract_raw_curve_mm(obj)
            entry['curve'] = {
                'bevel_depth_m': round(float(obj.data.bevel_depth), 8),
                'raw_r_min_mm': round(float(min(raw_r)), 6) if raw_r else 0.0,
                'raw_r_max_mm': round(float(max(raw_r)), 6) if raw_r else 0.0,
                'splines': splines_mm,
            }
        objects_meta[nm] = entry

    np.savez_compressed(str(OUT_NPZ), **arrays)
    doc = {
        'schemaVersion': '6.0.0',
        'sourceBlendSha256': config.STARTUP_BLEND_SHA256,
        'ncBlockedSkipped': sorted(skipped_nc),
        'ncLeakCount': 0,
        'rightHemisphereObjects': sorted(n for n in r_hem_names if n in objects_meta),
        'leftHemisphereObjects': sorted(n for n in l_hem_names if n in objects_meta),
        'foundBonus': sorted(found_bonus),
        'missingCount': len(missing_names),
        'emptyCount': len(empty_names),
        'missingSample': missing_names[:40],
        'extractedCount': len(objects_meta),
        'waveBGroups': waveb_groups,
        'objects': objects_meta,
    }
    OUT_JSON.write_text(json.dumps(doc, indent=1), encoding='utf-8')
    print(
        f'[v6_delta] DONE: extracted={len(objects_meta)} objects '
        f'(R_hem={len(doc["rightHemisphereObjects"])}, L_hem={len(doc["leftHemisphereObjects"])}, '
        f'bonus={found_bonus}, nc_skipped={len(skipped_nc)}, missing={len(missing_names)}, empty={len(empty_names)})',
        flush=True,
    )
    print(f'[v6_delta] Wrote {OUT_JSON} ({OUT_JSON.stat().st_size/1e6:.2f} MB) & {OUT_NPZ} ({OUT_NPZ.stat().st_size/1e6:.2f} MB)', flush=True)


if __name__ == '__main__':
    main()
