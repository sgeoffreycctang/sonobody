# SonoBody v4.0.0 Known Limitations & Reproduction Guide

---

## 1. Missing External Source Data (`BLOCKED BY MISSING SOURCE DATA`)

- **Z-Anatomy `Startup.blend` (`306.8 MB`, SHA-256 `9f08a17ea0115fed80b2a73ecdf0a1bc2ab2f6956f37c593ce23d513ea35afcd`):**
  - Not redistributed in the git repository. Running scratch Blender re-extraction (`pipeline/extract_pod.py` / `extract_neck_bp.py`) requires setting `Z_ANATOMY_BLEND` / `--blend-path` locally to an authorised copy.
  - All downstream stages (mesh repair, variable-calibre sweep authoring, `anatomical_graph_v4.json`, `gltfpack` compression, topology validation, preset calibration) operate reproducibly from the shipped GLBs (`public/models/*.glb`) without `Startup.blend`.

---

## 2. Pending Clinical & Hardware Evidence

1. **Clinical Validation (`IMPLEMENTED — CLINICAL VALIDATION PENDING`):**
   - No hospital/academic de-identified ultrasound DICOM cine dataset was accessible in the cloud environment.
   - Regional anaesthesia expert review of all 34 bilateral presets (`isb`, `stb`, `scb`, `ccb`, `axb`, `scp`, `ssb` + thorax/spine/hip/lower-limb/head-face) and selectable variants (`c5_anterior_scalene_piercing`, etc.) has not been performed yet (see [`docs/CLINICAL_VALIDATION.md`](file:///home/antigravity/sgeoffreycctang/sonobody/docs/CLINICAL_VALIDATION.md)).
2. **Physical Device Tracking Benchmarks (`IMPLEMENTED — HARDWARE VALIDATION PENDING`):**
   - Camera intrinsics, ArUco `35/42 mm` scale fix, pivot calibration, 6-region Kabsch/Umeyama fit, and 8-state sensor fusion pass synthetic ground-truth simulations (`tracking_suite.test.mjs`), but physical optical/WebXR/IMU jitter, pivot RMS, and real-world motion-to-display latency have not been measured on physical smartphones/webcams in this VM (see [`docs/TRACKING_CALIBRATION.md`](file:///home/antigravity/sgeoffreycctang/sonobody/docs/TRACKING_CALIBRATION.md)).
3. **Physical Tablet / GPU Performance (`IMPLEMENTED — HARDWARE VALIDATION PENDING`):**
   - E2E timings reflect headless Linux Chromium software Vulkan (`SwiftShader`), not hardware Apple Silicon M2 iPad or desktop GPU drivers (`PERFORMANCE_REPORT.md`). Note also that on `head_face` (`gon`, `tmj_atn`), initial settle-frame `tFrameMs` measures ~`218–223 ms` under SwiftShader due to `head_face_v1` 3D mesh shadow/draw upload prior to cached blitting.
4. **External Wave Solvers (`NOT IMPLEMENTED` in VM) & Constrained ML (`no_licensed_corpus_loaded`):**
   - k-Wave, Field II, and MUST simulations were not executed inside the VM (`ULTRASOUND_PHYSICS.md`).
   - [`src/ultrasound/mlAdapter.ts`](file:///home/antigravity/sgeoffreycctang/sonobody/src/ultrasound/mlAdapter.ts) ships disabled (`NO_OP_APPEARANCE_ADAPTER`) until an authorised cine corpus is supplied.

---

## 3. Modelling Approximations

- **Quasi-Static Deformation:** [`DeformationField`](file:///home/antigravity/sgeoffreycctang/sonobody/src/biomechanics/deformationField.ts) uses an analytical `C²` elastic kernel with rigid-bone masking (`detJ > 0.25`) and geometric displacement (`indentMm`) rather than full continuum finite elements or force sensors.
- **Educational Controller Metaphor:** Phone/WebXR/webcam poses slice a synthetic reference atlas; individual anatomical variations beyond the 4 selectable configs require patient-specific imaging outside SonoBody's scope.
- **Outer Skin Envelopes (`R05`):** Non-skin anatomical meshes (`711/711`) are strict watertight manifold solids (`open=0, nonman=0, degen=0`), whereas regional `skin` crops (`6/6`) are validated under explicit `outer_envelope` boundary rules (`comps` / open rim edges across crop planes).

---

## 4. Exact Reproduction Commands

```bash
# 1. Environment & toolchain check
python3 scripts/check_env.py

# 2. Pure TS unit, physics, tracking, biomechanics, companion & profiler tests (39 tests)
npm run test:unit

# 3. Decoded GLB mesh topology & provenance/graph/preset gates (717 structures, 34 presets)
npm run test:meshes
/home/antigravity/.venv-sp/bin/python tests/anatomy/validate_graph_and_presets.py
/home/antigravity/.venv-sp/bin/python pipeline/check_topology.py --all
/home/antigravity/.venv-sp/bin/python pipeline/calibrate_presets.py --all

# 4. Full rebuild (Companion -> Vite/TS -> Manifest -> Standalone HTML <= 26 MB)
npm run build:companion && npm run build && npm run build:manifest && npm run build:standalone

# 5. Browser ultrasound quality & corpus gate (headlessly served dist/)
python3 scripts/verify_us_quality.py --out-dir ./tmp_v4_quality

# 6. Full Staged Browser E2E Verification (R01, 68 bilateral presets, Section 13 sweep/deform, SW offline, standalone)
python3 tests/integration/verify_v4_e2e.py --stage part1 --out-dir ./tmp_v4_e2e
python3 tests/integration/verify_v4_e2e.py --stage part2 --out-dir ./tmp_v4_e2e
python3 tests/integration/verify_v4_e2e.py --stage part3 --out-dir ./tmp_v4_e2e
```
