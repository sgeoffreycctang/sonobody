---
name: sonobody-qa-verify
description: >-
  Bootstraps missing build and test dependencies in fresh cloud VMs and runs
  deterministic unit, mesh topology, seam/calibre, preset, and staged
  Playwright browser verification suites for sgeoffreycctang/sonobody.
---

# SonoBody QA & Fresh-VM Verification Workflow

Use this skill when validating code changes, anatomy/seam updates, ultrasound quality, phone companion onboarding, or E2E behavior in `sgeoffreycctang/sonobody`.

## 1. Fresh-VM Dependency Bootstrap (Run Only What Is Missing)

Run from `/home/antigravity/sgeoffreycctang/sonobody`:

```bash
python3 scripts/check_env.py
# JS/TS build + unit tests:
test -d node_modules || npm ci
# Geometry / seam / topology Python venv (optional if only running TS/unit tests):
if [ ! -x /home/antigravity/.venv-sp/bin/python ]; then
  python3 -m venv /home/antigravity/.venv-sp
  /home/antigravity/.venv-sp/bin/pip install --upgrade pip
  /home/antigravity/.venv-sp/bin/pip install trimesh numpy scipy pillow manifold3d scikit-image fast-simplification embreex
fi
# Playwright Chromium check (system python3):
python3 -c "import playwright" 2>/dev/null || (pip install playwright && python3 -m playwright install chromium)
```

> Note: Full Z-Anatomy re-extraction (`extract_*.py`, `audit_and_export_source.py`) also requires headless Blender (`sudo apt-get update && sudo apt-get install -y blender`) plus staging the SHA-256-verified pre-2027 `Startup.blend` + `TA2.csv` from Google Drive (`SonoBody_3D_Sources`) via `python3 scripts/fetch_startup_blend.py` (see `docs/EXTRACTION_PIPELINE_AUDIT.md` §3). Downstream validation, packaging, and browser suites run from shipped GLBs without Blender.

## 2. Fast Deterministic Gates

```bash
npm run test:unit
node --experimental-strip-types --test tests/anatomy/asymmetry_and_cranial.test.mjs
npm run test:meshes
/home/antigravity/.venv-sp/bin/python tests/anatomy/validate_graph_and_presets.py
/home/antigravity/.venv-sp/bin/python pipeline/validate_seams_and_calibres.py
/home/antigravity/.venv-sp/bin/python pipeline/trace_geometry_audit.py
/home/antigravity/.venv-sp/bin/python pipeline/check_topology.py --all
/home/antigravity/.venv-sp/bin/python pipeline/calibrate_presets.py --all
```

Expected v6.3.0 baseline: `97/97` unit (`R01 changed_floats=0/81920`), `6/6` asymmetry/cranial, `3,049` pod + `12` shell = `3,061` decoded meshes (`0` failures), `7/7` pod topology PASS, `7/7` seams PASS, `38/38` bilateral presets (`76/76`) PASS, `286/286` `verify_anatomical_precision.py` (`v2.0.0`), `Mean EMD = 5.67` (`+71.38%`), `0.0` B-mode highlight leak.

## 3. Staged Playwright Browser Suites

**Safety rules:** Run **one** Chromium instance at a time, keep each command `< 600 s`, and clean stray browsers between stages:

```bash
pkill -f "[h]eadless_shell" || true
python3 tests/integration/verify_phone_companion.py
python3 scripts/verify_us_quality.py --analysis-python /home/antigravity/.venv-sp/bin/python --stage part1 --out-dir ./tmp_v5_quality
python3 scripts/verify_us_quality.py --analysis-python /home/antigravity/.venv-sp/bin/python --stage part2 --out-dir ./tmp_v5_quality
python3 tests/integration/verify_v4_e2e.py --stage part1a --out-dir ./tmp_v5_e2e
python3 tests/integration/verify_v4_e2e.py --stage part1b --out-dir ./tmp_v5_e2e
python3 tests/integration/verify_v4_e2e.py --stage part1c --out-dir ./tmp_v5_e2e
python3 tests/integration/verify_v4_e2e.py --stage part2a --out-dir ./tmp_v5_e2e
python3 tests/integration/verify_v4_e2e.py --stage part2b --out-dir ./tmp_v5_e2e
python3 tests/integration/verify_v4_e2e.py --stage part3 --out-dir ./tmp_v5_e2e
```

Optional deep checks (when touching viscera/cranial anatomy or acoustics):
- `python3 tests/integration/verify_v5_viscera_cranial.py --stage part1a|part1b|part2 --out-dir ./tmp_v51_viscera_cranial`
- `python3 tests/integration/verify_4way_matrix.py --part 1a|1b|2 --out-dir ./tmp_v5_4way`

Remove or ignore `tmp_*` outputs — never `git add` `tmp_*` or `.cache/`.
