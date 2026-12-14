#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
[ "${SKIP_EXTRACT:-0}" = "1" ] || blender --background --python pipeline/extract_neck_bp.py 2>&1 | grep -E "MISSING|DONE|EMPTY|Error" || true
~/.venv-sp/bin/python pipeline/author_neck_bp.py | tail -12
[ "${SKIP_FILL:-0}" = "1" ] || ~/.venv-sp/bin/python pipeline/fill_neck_bp.py | tail -12
~/.venv-sp/bin/python pipeline/process_neck_bp.py | grep -E "AO|TOTAL|cropped|WARN|Error" || true
~/.venv-sp/bin/python pipeline/check_topology.py neck_bp
~/.venv-sp/bin/python pipeline/pack_glb_with_fibres.py .cache/neck_bp_v1_raw.glb public/models/neck_bp_v1.glb
ls -lh public/models/neck_bp_v1.*
