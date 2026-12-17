#!/usr/bin/env bash
set -euo pipefail
POD="${1:?usage: build_pod.sh <head_face|thorax_abd|spine_pain|lower_limb|upper_limb>}"
cd "$(dirname "$0")/.."
PY_BIN="${SONOBODY_PYTHON:-python3}"
BLENDER_BIN="${SONOBODY_BLENDER:-blender}"

if [ "${SKIP_EXTRACT:-0}" != "1" ]; then
  "$BLENDER_BIN" --background --python-exit-code 1 --python pipeline/extract_pod.py -- --pod "$POD" 2>&1 | sed -n '/MISSING\|SKIP\|DONE\|EMPTY\|Error\|Traceback/p'
fi
if [ -f "pipeline/author_${POD}.py" ]; then
  "$PY_BIN" "pipeline/author_${POD}.py"
fi
if [ "${SKIP_FILL:-0}" != "1" ]; then
  "$PY_BIN" pipeline/fill_pod.py --pod "$POD"
fi
"$PY_BIN" pipeline/process_pod.py --pod "$POD"
"$PY_BIN" pipeline/check_topology.py "$POD"
"$PY_BIN" pipeline/pack_glb_with_fibres.py ".cache/${POD}_v1_raw.glb" "public/models/${POD}_v1.glb"
ls -lh "public/models/${POD}_v1."*
