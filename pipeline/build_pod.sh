#!/usr/bin/env bash
set -euo pipefail
POD="${1:?usage: build_pod.sh <head_face|thorax_abd|spine_pain|lower_limb>}"
cd "$(dirname "$0")/.."
[ "${SKIP_EXTRACT:-0}" = "1" ] || blender --background --python pipeline/extract_pod.py -- --pod "$POD" 2>&1 | grep -E "MISSING|SKIP|DONE|EMPTY|Error" || true
if [ -f "pipeline/author_${POD}.py" ]; then
  ~/.venv-sp/bin/python "pipeline/author_${POD}.py"
fi
[ "${SKIP_FILL:-0}" = "1" ] || ~/.venv-sp/bin/python pipeline/fill_pod.py --pod "$POD"
~/.venv-sp/bin/python pipeline/process_pod.py --pod "$POD"
~/.venv-sp/bin/python pipeline/check_topology.py "$POD"
~/.venv-sp/bin/python pipeline/pack_glb_with_fibres.py ".cache/${POD}_v1_raw.glb" "public/models/${POD}_v1.glb"
ls -lh "public/models/${POD}_v1."*
