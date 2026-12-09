#!/usr/bin/env bash
# Full SonoPelvis v2 asset build: Z-Anatomy extract -> authored structures -> processing (+AO bake) -> meshopt GLB
set -euo pipefail
cd "$(dirname "$0")/.."
[ "${SKIP_EXTRACT:-0}" = "1" ] || blender --background --python pipeline/extract_z.py 2>&1 | grep -E "MISSING|DONE|EMPTY|Error" || true
[ -f pipeline/author.py ] && ~/.venv-sp/bin/python pipeline/author.py | tail -12
[ "${SKIP_FILL:-0}" = "1" ] || ~/.venv-sp/bin/python pipeline/fill.py | tail -6
~/.venv-sp/bin/python pipeline/process.py | grep -E "AO|TOTAL|failed|Traceback|Error" || true
npx gltfpack -i .cache/hip_v2_raw.glb -o public/models/hip_v2.glb -km -kn -cc -vp 14 -vn 10 -vtf -vc 8 2>&1 | grep -v notice || true
ls -la public/models/
