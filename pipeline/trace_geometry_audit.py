"""End-to-end geometry & asset pipeline audit across all 7 regional pods.

Traces raw Startup.blend -> extracted (legacy or unified lossless) -> processed raw GLB
-> packed runtime GLB -> decoded manifest + neurovascular_curves_v5.json.

Usage:
  /home/antigravity/.venv-sp/bin/python pipeline/trace_geometry_audit.py
"""
from __future__ import annotations

import importlib
import json
import re
import sys
from pathlib import Path
from typing import Any

import numpy as np
import trimesh

PIPE_DIR = Path(__file__).resolve().parent
ROOT = PIPE_DIR.parent
sys.path.insert(0, str(PIPE_DIR))

from config import (  # noqa: E402
    CACHE_DIR,
    NEUROVASCULAR_CURVES_PATH,
    POD_SPECS,
    PROVENANCE_PATH,
    pod_manifest_path,
    pod_packed_glb_path,
    pod_raw_glb_path,
)
from mesh_repair import open_sheet_topology_stats, welded_topology_stats  # noqa: E402
from process_neck_bp import keep_multi_for  # noqa: E402
from sheet_utils import mean_sheet_thickness  # noqa: E402

ALL_PODS = ('head_face', 'neck_bp', 'thorax_abd', 'spine_pain', 'hip', 'lower_limb', 'upper_limb')
MAX_TOTAL_RAW_GLB_MB = 38.0
_NC_BLOCKED_RE = re.compile(
    r'(kidney|renal\s+pelvis|cochlea|vestibul|semicircular|malleus|incus|stapes|tympanic|bony\s+labyrinth|membranous\s+labyrinth|inner\s+ear)',
    re.I,
)


def audit_pod(pod: str) -> tuple[dict[str, Any], list[str]]:
    errors: list[str] = []
    cat_mod = importlib.import_module('catalog' if pod == 'hip' else f'catalog_{pod}')
    cat_ids = [row[1] for row in cat_mod.S]

    lossless_json_path = CACHE_DIR / f'{pod}_lossless.json'
    raw_json_path = lossless_json_path if lossless_json_path.exists() else (CACHE_DIR / ('zanat_raw.json' if pod == 'hip' else f'{pod}_raw.json'))
    auth_json_path = CACHE_DIR / ('authored.json' if pod == 'hip' else f'{pod}_authored.json')
    fill_npz_path = CACHE_DIR / ('filled.npz' if pod == 'hip' else f'{pod}_filled.npz')

    raw_ids = [s['id'] for s in json.loads(raw_json_path.read_text())['structures']] if raw_json_path.exists() else []
    auth_ids = [s['id'] for s in json.loads(auth_json_path.read_text())['structures']] if auth_json_path.exists() else []
    fill_ids = []
    if fill_npz_path.exists() and not lossless_json_path.exists():
        fz = np.load(fill_npz_path)
        fill_ids = sorted({k[:-3] for k in fz.files if k.endswith('__V')})

    man = json.loads(pod_manifest_path(pod).read_text())
    man_ids = [s['id'] for s in man['structures']]
    man_names = [s['name'] for s in man['structures']]
    meta_by_id = {s['id']: s for s in man['structures']}
    cat_by_id = {s['id']: s['category'] for s in man['structures']}

    raw_glb = pod_raw_glb_path(pod)
    packed_glb = pod_packed_glb_path(pod)
    sc_raw = trimesh.load(str(raw_glb), force='scene', process=False)
    packed_bytes = packed_glb.stat().st_size

    if len(man_names) != len(set(man_names)):
        dups = sorted({n for n in man_names if man_names.count(n) > 1})
        errors.append(f'{pod}: duplicate manifest names: {dups}')

    missing_geom = [sid for sid in man_ids if sid not in sc_raw.geometry]
    if missing_geom:
        errors.append(f'{pod}: missing geometry in raw GLB: {missing_geom}')

    non_skin_closed = 0
    open_sheets = 0
    bad_topo: list[str] = []
    for sid, m in sorted(sc_raw.geometry.items()):
        if not isinstance(m, trimesh.Trimesh) or sid == 'skin' or cat_by_id.get(sid) == 'skin':
            continue
        meta = meta_by_id.get(sid, {})
        cat = cat_by_id.get(sid, '')
        prim_type = meta.get('primitiveType', 'volumetric_solid')
        V = np.asarray(m.vertices, dtype=np.float64)
        F = np.asarray(m.faces, dtype=np.int64)

        if prim_type == 'acoustic_sheet':
            dup_v, degen_f, op_w, nm_w, bad_bnd, cc_w = open_sheet_topology_stats(V, F, count_comps=True)
            th_mm = meta.get('sheetThicknessMm')
            if nm_w != 0 or degen_f != 0 or bad_bnd != 0 or not isinstance(th_mm, (int, float)) or not (0.05 <= float(th_mm) <= 4.0):
                bad_topo.append(f'{sid}:sheet(op={op_w},nm={nm_w},deg={degen_f},bad_bnd={bad_bnd},th={th_mm})')
            else:
                open_sheets += 1
            continue

        dup_v, degen_f, op_w, nm_w, cc_w, vol_w = welded_topology_stats(V, F, count_comps=True)
        allow_multi = keep_multi_for(sid, cat)
        if op_w != 0 or nm_w != 0 or degen_f != 0 or vol_w <= 0:
            bad_topo.append(f'{sid}(op={op_w},nm={nm_w},deg={degen_f},vol={vol_w:.2e})')
        elif not allow_multi and cc_w != 1:
            bad_topo.append(f'{sid}(comps={cc_w})')
        else:
            non_skin_closed += 1
        if cat in ('fascia', 'pleura') or (cat == 'capsule' and sid != 'thecal_sac'):
            th = mean_sheet_thickness(m)
            if th < 0.00025:
                bad_topo.append(f'{sid}(thin={th*1000:.2f}mm)')

    if bad_topo:
        errors.append(f'{pod}: topology failures: {bad_topo[:8]}')

    dropped_from_catalog = sorted(set(cat_ids) - set(man_ids))
    summary = {
        'pod': pod,
        'schemaMode': 'unified_lossless' if lossless_json_path.exists() else 'legacy',
        'catalogCount': len(cat_ids),
        'extractedRawCount': len(raw_ids),
        'authoredCount': len(auth_ids),
        'filledCount': len(fill_ids),
        'manifestCount': len(man_ids),
        'nonSkinClosedCount': non_skin_closed,
        'openSheetCount': open_sheets,
        'droppedFromCatalog': dropped_from_catalog,
        'packedGlbBytes': packed_bytes,
        'packedGlbMB': round(packed_bytes / 1e6, 3),
    }
    return summary, errors


def main() -> None:
    results = []
    all_errors: list[str] = []
    total_bytes = 0

    for pod in ALL_PODS:
        res, errs = audit_pod(pod)
        results.append(res)
        all_errors.extend(errs)
        total_bytes += res['packedGlbBytes']
        print(
            f"[trace_audit] {pod:11s} [{res['schemaMode']:16s}] cat={res['catalogCount']:3d} raw={res['extractedRawCount']:3d} "
            f"auth={res['authoredCount']:2d} fill={res['filledCount']:2d} final={res['manifestCount']:3d} "
            f"closed={res['nonSkinClosedCount']:3d} sheets={res['openSheetCount']:2d} "
            f"glb={res['packedGlbMB']:.2f}MB drop={res['droppedFromCatalog']}"
        )

    total_mb = total_bytes / 1e6
    print(f'[trace_audit] TOTAL 7 regional GLBs = {total_mb:.2f} MB (budget <= {MAX_TOTAL_RAW_GLB_MB:.1f} MB)')
    if total_mb > MAX_TOTAL_RAW_GLB_MB:
        all_errors.append(f'Total 7 GLBs {total_mb:.2f} MB exceeds {MAX_TOTAL_RAW_GLB_MB:.1f} MB budget')

    # Check provenance compliance (zero CC-BY-NC Z-Anatomy Kidney or Inner Ear)
    if PROVENANCE_PATH.exists():
        prov = json.loads(PROVENANCE_PATH.read_text())
        for s in prov.get('structures', []):
            names = [s.get('zAnatomyObject') or ''] + list(s.get('srcObjects') or [])
            for nm in names:
                if _NC_BLOCKED_RE.search(str(nm)):
                    all_errors.append(f'CC-BY-NC Z-Anatomy leak ({nm}) in {s.get("region")}:{s.get("id")}')

    # Check neurovascular_curves_v5.json benchmark curve variation
    if NEUROVASCULAR_CURVES_PATH.exists():
        nc = json.loads(NEUROVASCULAR_CURVES_PATH.read_text())
        by_pod_sid = {}
        for p, pdata in nc.get('pods', {}).items():
            for st in pdata.get('structures', []):
                by_pod_sid[(p, st['id'])] = st
        for pod, sid, exp_min, exp_max in [
            ('head_face', 'facial_a', 1.0, 1.4),
            ('neck_bp', 'brachial_a', 2.09, 2.5),
            ('lower_limb', 'post_tibial_a', 1.0, 3.0),
        ]:
            st = by_pod_sid.get((pod, sid))
            if not st:
                all_errors.append(f'Missing {pod}:{sid} in neurovascular_curves_v5.json')
                continue
            if st['maxRadiusMm'] <= st['minRadiusMm']:
                all_errors.append(f'{pod}:{sid} flattened: min={st["minRadiusMm"]} max={st["maxRadiusMm"]}')
            if abs(st['maxRadiusMm'] - exp_max) > 0.05 or st['minRadiusMm'] > exp_min + 0.08:
                all_errors.append(f'{pod}:{sid} radius mismatch: got [{st["minRadiusMm"]}, {st["maxRadiusMm"]}], expected ~[{exp_min}, {exp_max}]')
    else:
        all_errors.append(f'Missing {NEUROVASCULAR_CURVES_PATH}')

    out_path = CACHE_DIR / 'trace_geometry_audit.json'
    out_path.write_text(json.dumps({'pods': results, 'totalGlbMB': round(total_mb, 3), 'errors': all_errors}, indent=2))
    print(f'[trace_audit] Wrote {out_path}')

    if all_errors:
        print('[trace_audit] FAILED:')
        for e in all_errors:
            print('  ERROR:', e)
        sys.exit(1)
    print('[trace_audit] ALL GEOMETRY TRACE CHECKS PASSED!')


if __name__ == '__main__':
    main()
