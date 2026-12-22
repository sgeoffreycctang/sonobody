"""Orchestrate ARCH-3D Phase 2 unified lossless pilot for neck_bp + upper_limb.

Runs:
  1. blender --background --python pipeline/extract_unified.py  (unless --skip-extract)
  2. .venv-sp python pipeline/emit_primitives.py
  3. .venv-sp python pipeline/pack_glb_with_fibres.py (with -ke) for neck_bp & upper_limb
  4. .venv-sp python pipeline/provenance_and_graph.py
  5. .venv-sp python pipeline/calibrate_presets.py --all
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

PIPE_DIR = Path(__file__).resolve().parent
ROOT = PIPE_DIR.parent
sys.path.insert(0, str(PIPE_DIR))

from config import CACHE_DIR, MODELS_DIR, POD_SPECS, resolve_blender  # noqa: E402


def _run(cmd: list[str], label: str) -> None:
    print(f'\n=== [build_unified_pilot] {label} ===')
    print('  $', ' '.join(cmd))
    env = os.environ.copy()
    subprocess.run(cmd, cwd=str(ROOT), env=env, check=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--skip-extract', action='store_true', help='Reuse existing .cache/*_lossless.{npz,json}')
    ap.add_argument('--skip-calibrate', action='store_true')
    args = ap.parse_args()

    py = '/home/antigravity/.venv-sp/bin/python'
    if not Path(py).exists():
        py = sys.executable

    if not args.skip_extract:
        _run([resolve_blender(), '--background', '--python', 'pipeline/extract_unified.py', '--', '--mode', 'audit'], '1a. Audit all 7,184 Startup.blend objects & export un-clamped curves')
        _run([resolve_blender(), '--background', '--python', 'pipeline/extract_unified.py', '--', '--mode', 'extract'], '1b. Extract lossless neck_bp + upper_limb meshes/FL/attachments')

    _run([py, 'pipeline/emit_primitives.py'], '2. Emit 4 ARCH-3D primitives (neck_bp + upper_limb)')

    for pod in ('neck_bp', 'upper_limb'):
        stem = POD_SPECS[pod]['stem']
        raw_glb = CACHE_DIR / f'{stem}_raw.glb'
        out_glb = MODELS_DIR / f'{stem}.glb'
        _run([py, 'pipeline/pack_glb_with_fibres.py', str(raw_glb), str(out_glb)], f'3. Pack {pod} GLB (-ke)')

    _run([py, 'pipeline/provenance_and_graph.py'], '4. Rebuild provenance, master_id_map, graph_v4 & curves_v5')

    if not args.skip_calibrate:
        _run([py, 'pipeline/calibrate_presets.py', '--all'], '5. Calibrate all bilateral presets')

    print('\n=== [build_unified_pilot] COMPLETE ===')


if __name__ == '__main__':
    main()
