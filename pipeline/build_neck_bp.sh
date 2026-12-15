#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
PY_BIN="${SONOBODY_PYTHON:-python3}"
BLENDER_BIN="${SONOBODY_BLENDER:-blender}"

if [ "${SKIP_EXTRACT:-0}" != "1" ]; then
  "$BLENDER_BIN" --background --python-exit-code 1 --python pipeline/extract_neck_bp.py 2>&1 | sed -n '/MISSING\|DONE\|EMPTY\|Error\|Traceback/p'
fi
"$PY_BIN" pipeline/author_neck_bp.py | tail -n 16
if [ "${SKIP_FILL:-0}" != "1" ]; then
  "$PY_BIN" pipeline/fill_neck_bp.py | tail -n 16
fi
"$PY_BIN" pipeline/process_neck_bp.py 2>&1 | sed -n '/AO\|TOTAL\|cropped\|WARN\|Error\|Traceback\|Watertightness/p'
"$PY_BIN" pipeline/check_topology.py neck_bp
"$PY_BIN" pipeline/pack_glb_with_fibres.py .cache/neck_bp_v1_raw.glb public/models/neck_bp_v1.glb
ls -lh public/models/neck_bp_v1.*
