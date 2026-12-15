# SonoBody v5.0 Known Limitations & Reproduction Guide

---

## 1. Source Data Licensing & Unmatched Atlas Inventory

- **Z-Anatomy `Startup.blend` (`306,838,281 B`, SHA-256 `9f08a17ea0115fed80b2a73ecdf0a1bc2ab2f6956f37c593ce23d513ea35afcd`):**
  - Not redistributed inside git history; `.cache/` holds local scratch audit caches and downloaded external references for pipeline rebuilds. Running scratch Blender extraction (`audit_and_export_source.py`, `extract_pod.py`, `extract_neck_bp.py`) requires setting `Z_ANATOMY_BLEND` / `--blend-path` to a local copy.
  - All downstream stages (mesh repair, variable-calibre sweep authoring, `anatomical_graph_v4.json`, `neurovascular_curves_v5.json`, `gltfpack` compression, topology validation, seam auditing, preset calibration) operate reproducibly from the shipped GLBs and manifests without requiring `Startup.blend`.
- **Z-Anatomy Share-Alike & Non-Commercial Governance:**
  - Pre-2027 Z-Anatomy releases carry **`CC BY-SA 4.0`** (with `GPLv3` `Startup.blend` scripting components), while material shared from 2027 carries **`CC BY-NC-SA 4.0`**, and `Kidney` / `Inner Ear` upstream objects had explicit `CC-BY-NC` terms. `Kidney.r` was removed and replaced by a clean-room procedural right kidney (`kidney`, `masterId: kidney_vh_r`, `provenanceClass: original_authored_vh_reference`), yielding **zero `CC-BY-NC` assets** in shipped pods (`rights_register.json`: `780` meshes). Any future proprietary/commercial release would require confirming upstream terms in writing or rebuilding cleanly from direct `BodyParts3D` (`CC BY 4.0`), `NLM Visible Human Project`, `HuBMAP HRA` (`CC BY 4.0`), and original authoring.
- **Unmatched Z-Anatomy `.r` Keyword Objects (`171/389` remaining in [`pipeline/bilateral_coverage_matrix.json`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/bilateral_coverage_matrix.json)):**
  - `218/389` `.r` artery/vein/nerve/fascia keyword objects are mapped and verified (`+40` recovered + `Parotid duct.r`), while `171` remain explicitly classified rather than silently omitted: `81` `outside_pod_roi` (e.g., distal forearm/hand/foot beyond ROI bounds), `55` `non_target_cns_nucleus` (central brainstem/spinal nuclei), `27` `deferred_sub_resolution` (tiny cutaneous/visceral twigs below current mesh budget), and `8` `grouped_into_parent_structure`.

---

## 2. Pending Clinical & Hardware Evidence

1. **Clinical Validation (`IMPLEMENTED — CLINICAL VALIDATION PENDING`):**
   - No hospital/academic de-identified ultrasound DICOM cine dataset was accessible in the cloud environment.
   - Regional anaesthesia expert review of all 34 bilateral presets (`68` bilateral runs), non-preset oblique/longitudinal sweeps, and selectable variants (`c5_anterior_scalene_piercing`, etc.) has not been performed yet (see [`docs/CLINICAL_VALIDATION.md`](file:///home/antigravity/sgeoffreycctang/sonobody/docs/CLINICAL_VALIDATION.md)).
2. **Physical Device Tracking Benchmarks (`IMPLEMENTED — HARDWARE VALIDATION PENDING`):**
   - Camera intrinsics, ArUco `35/42 mm` scale fix, pivot calibration, 6-region Kabsch/Umeyama fit, and 8-state sensor fusion pass synthetic ground-truth simulations (`tracking_suite.test.mjs`), but physical optical/WebXR/IMU jitter, pivot RMS, and real-world motion-to-display latency have not been measured on physical smartphones/webcams in this VM (see [`docs/TRACKING_CALIBRATION.md`](file:///home/antigravity/sgeoffreycctang/sonobody/docs/TRACKING_CALIBRATION.md)).
3. **Physical Tablet / GPU Performance (`IMPLEMENTED — HARDWARE VALIDATION PENDING`):**
   - E2E timings reflect headless Linux Chromium software Vulkan (`SwiftShader`), not hardware Apple Silicon M2 iPad or desktop GPU drivers (`PERFORMANCE_REPORT.md`). Note also that on `head_face` (`gon`, `tmj_atn`), initial settle-frame `tFrameMs` measures ~`189–197 ms` under SwiftShader due to `head_face_v1` 3D mesh shadow/draw upload prior to cached blitting.
4. **External Wave Solvers (`NOT IMPLEMENTED` in VM) & Constrained ML (`no_licensed_corpus_loaded`):**
   - k-Wave, Field II, and MUST simulations were not executed inside the VM (`ULTRASOUND_PHYSICS.md`).
   - [`src/ultrasound/mlAdapter.ts`](file:///home/antigravity/sgeoffreycctang/sonobody/src/ultrasound/mlAdapter.ts) ships disabled (`NO_OP_APPEARANCE_ADAPTER`) until an authorised cine corpus is supplied.

---

## 3. Modelling & Seam Approximations

- **Quasi-Static Deformation:** [`DeformationField`](file:///home/antigravity/sgeoffreycctang/sonobody/src/biomechanics/deformationField.ts) uses an analytical `C²` elastic kernel with rigid-bone masking (`detJ > 0.25`) and geometric displacement (`indentMm`) rather than full continuum finite elements or force sensors.
- **Educational Controller Metaphor:** Phone/WebXR/webcam poses slice a synthetic reference atlas; individual anatomical variations beyond the 4 selectable configs require patient-specific imaging outside SonoBody's scope.
- **Outer Skin Envelopes (`780` Total Meshes):** Non-skin regional meshes (`771/771`) plus `3` body shell overview meshes (`total 777 regional + 3 body shell = 780`, with `0` non-skin open/non-manifold/degenerate edges) are strict watertight manifold solids, whereas regional `skin` crops (`6/6`) are validated under explicit `outer_envelope` boundary rules (`open rim edges across crop planes`).
- **Remaining Seam Discontinuity Notes:** On `hip <-> lower_limb`, `hip:fn` uses a clinically authored broad flat-oval femoral triangle profile whereas `lower_limb:femoral_n` preserves the raw narrower Z-Anatomy proximal thigh curve (`maxMinSurfGap = 1.115 mm`, `maxCurveGap = 1.473 mm`, `validate_seams_and_calibres.py`). Notice also that TotalSegmentator `117`-label CT models omit peripheral nerves and thin fascial leaves (`SOURCE_TO_RUNTIME_GEOMETRY.md`).

---

## 4. Exact Reproduction Commands (`v5.0`)

```bash
# 1. Environment & toolchain check
python3 scripts/check_env.py

# 2. Pure TS unit, physics (12/12 incl. live curve loader), tracking, biomechanics, companion & profiler tests
npm run test:unit

# 3. Decoded GLB mesh topology, provenance/graph, seam/calibre, trace audit & preset gates (777 pod structures, 34 presets)
npm run test:meshes
/home/antigravity/.venv-sp/bin/python tests/anatomy/validate_graph_and_presets.py
/home/antigravity/.venv-sp/bin/python pipeline/validate_seams_and_calibres.py
/home/antigravity/.venv-sp/bin/python pipeline/trace_geometry_audit.py
/home/antigravity/.venv-sp/bin/python pipeline/check_topology.py --all
/home/antigravity/.venv-sp/bin/python pipeline/calibrate_presets.py --all

# 4. Full rebuild (Companion 309.0 KB -> Vite/TS dist/ -> Asset Manifest 29 files -> Standalone HTML 15.90 MB <= 26 MB)
npm run build:companion && npm run build && npm run build:manifest && npm run build:standalone

# 5. Browser ultrasound quality & corpus gate (headlessly served dist/)
python3 scripts/verify_us_quality.py --analysis-python /home/antigravity/.venv-sp/bin/python --out-dir ./tmp_v5_quality

# 6. Full Staged Browser E2E Verification (R01, 68 bilateral presets, Section 13 sweep/deform, SW offline, standalone)
python3 tests/integration/verify_v4_e2e.py --stage part1 --out-dir ./tmp_v5_e2e
python3 tests/integration/verify_v4_e2e.py --stage part2 --out-dir ./tmp_v5_e2e
python3 tests/integration/verify_v4_e2e.py --stage part3 --out-dir ./tmp_v5_e2e

# 7. Staged 4-Way Matrix (v4/v5 Anatomy x v4/v5 Acoustics), Non-Preset Oblique Sweeps & Bidirectional Seams
python3 tests/integration/verify_4way_matrix.py --part 1a --out-dir ./tmp_v5_4way
python3 tests/integration/verify_4way_matrix.py --part 1b --out-dir ./tmp_v5_4way
python3 tests/integration/verify_4way_matrix.py --part 2 --out-dir ./tmp_v5_4way
```

