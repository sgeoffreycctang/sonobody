#!/usr/bin/env bash
# Full Hip & Pelvis v2 asset build: Z-Anatomy extract -> authored structures -> processing (+AO bake) -> topology gate -> meshopt GLB
set -euo pipefail
cd "$(dirname "$0")/.."
PY_BIN="${SONOBODY_PYTHON:-python3}"
BLENDER_BIN="${SONOBODY_BLENDER:-blender}"

if [ "${SKIP_EXTRACT:-0}" != "1" ]; then
  "$BLENDER_BIN" --background --python-exit-code 1 --python pipeline/extract_z.py 2>&1 | sed -n '/MISSING\|DONE\|EMPTY\|Error\|Traceback/p'
fi
if [ -f pipeline/author.py ]; then
  "$PY_BIN" pipeline/author.py | tail -n 12
fi
if [ "${SKIP_FILL:-0}" != "1" ]; then
  "$PY_BIN" pipeline/fill.py | tail -n 8
fi
"$PY_BIN" pipeline/process.py 2>&1 | sed -n '/AO\|TOTAL\|failed\|WARN\|Traceback\|Error/p'
"$PY_BIN" pipeline/check_topology.py hip
"$PY_BIN" pipeline/pack_glb_with_fibres.py .cache/hip_v2_raw.glb public/models/hip_v2.glb
ls -la public/models/hip_v2.*
