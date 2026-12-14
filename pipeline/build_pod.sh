#!/usr/bin/env bash
set -euo pipefail
POD="${1:?usage: build_pod.sh <thorax_abd|spine_pain|lower_limb>}"
cd "$(dirname "$0")/.."
[ "${SKIP_EXTRACT:-0}" = "1" ] || blender --background --python pipeline/extract_pod.py -- --pod "$POD" 2>&1 | grep -E "MISSING|SKIP|DONE|EMPTY|Error" || true
if [ -f "pipeline/author_${POD}.py" ]; then
  ~/.venv-sp/bin/python "pipeline/author_${POD}.py"
fi
~/.venv-sp/bin/python pipeline/process_pod.py --pod "$POD"
~/.venv-sp/bin/python pipeline/check_topology.py "$POD"
./node_modules/.bin/gltfpack -i ".cache/${POD}_v1_raw.glb" -o "public/models/${POD}_v1.glb" -km -kn -cc -vp 14 -vn 10 -vtf -vc 8
ls -lh "public/models/${POD}_v1."*
