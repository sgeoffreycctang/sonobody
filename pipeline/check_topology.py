"""CI topology gate for built regional pods: verifies 0 open edges, 0 non-manifold edges, positive volume, and component bounds."""
import argparse
import json
import os
import sys
import numpy as np
import trimesh

PIPE_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(PIPE_DIR)
CACHE = os.path.join(ROOT, '.cache')
MODELS = os.path.join(ROOT, 'public', 'models')
sys.path.insert(0, PIPE_DIR)
from process_neck_bp import keep_multi_for, mesh_topology_stats  # noqa: E402
from sheet_utils import mean_sheet_thickness  # noqa: E402

ALL_PODS = ('head_face', 'neck_bp', 'thorax_abd', 'spine_pain', 'lower_limb')
THICK_RELAXED_SIDS = {'it_tract', 'linea_alba', 'post_si_lig', 'inteross_si_lig'}


def check_pod(pod: str) -> int:
    glb_path = os.path.join(CACHE, f'{pod}_v1_raw.glb')
    man_path = os.path.join(MODELS, f'{pod}_v1_manifest.json')
    manifest = json.load(open(man_path))
    cat_by_id = {s['id']: s['category'] for s in manifest['structures']}
    sc = trimesh.load(glb_path, force='scene')
    fails = []
    checked = 0
    for sid, m in sorted(sc.geometry.items()):
        if not isinstance(m, trimesh.Trimesh) or len(m.faces) == 0:
            continue
        cat = cat_by_id.get(sid, '')
        if sid == 'skin' or cat == 'skin':
            continue
        checked += 1
        op, nm, cc, vol = mesh_topology_stats(m)
        allow_multi = keep_multi_for(sid, cat)
        bad = []
        if op != 0:
            bad.append(f'open={op}')
        if nm != 0:
            bad.append(f'nonman={nm}')
        if vol <= 0:
            bad.append(f'vol={vol:.2e}')
        if not allow_multi and cc != 1:
            bad.append(f'comps={cc}')
        elif allow_multi and cc > 72:
            bad.append(f'comps={cc}>72')
        if cat in ('fascia', 'pleura') or (cat == 'capsule' and sid != 'thecal_sac'):
            th = mean_sheet_thickness(m)
            max_ext = float(m.extents.max())
            if sid == 'it_tract':
                max_th = 0.00480
            elif sid in ('linea_alba', 'post_si_lig', 'inteross_si_lig'):
                max_th = 0.00300
            elif cat == 'capsule':
                max_th = 0.00350
            else:
                max_th = 0.00150
            if th < 0.00025 or th > max_th:
                bad.append(f'thick={th*1000:.2f}mm')
            min_ext = 0.018 if sid == 'tmj_capsule' else 0.025
            if max_ext < min_ext:
                bad.append(f'ext={max_ext*1000:.1f}mm<{min_ext*1000:.0f}mm')
        if bad:
            fails.append((sid, cat, len(m.faces), ', '.join(bad)))
    if fails:
        print(f'[check_topology] FAIL {pod} ({len(fails)}/{checked} structures failed):')
        for sid, cat, ntri, reason in fails:
            print(f'  {sid:24s} ({cat:10s}) tris={ntri:6d} -> {reason}')
        return 1
    print(f'[check_topology] PASS {pod} ({checked} non-skin meshes: 0 open, 0 non-manifold, vol>0, thin sheets & extents verified)')
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('pods', nargs='*')
    ap.add_argument('--all', action='store_true')
    args = ap.parse_args()
    pods = list(ALL_PODS) if args.all else args.pods
    if not pods:
        ap.error('Provide pod names or --all')
    rc = 0
    for pod in pods:
        rc |= check_pod(pod)
    sys.exit(rc)


if __name__ == '__main__':
    main()
