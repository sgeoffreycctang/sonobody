# SonoBody v5.4.0 Known Limitations & Reproduction Guide (`ARCH-3D` Phase 1–2)

> **Governing Blueprint:** [`docs/SONO_3D_MODEL_ARCHITECTURE.md`](file:///home/antigravity/sgeoffreycctang/sonobody/docs/SONO_3D_MODEL_ARCHITECTURE.md) (`ARCH-3D` + `ARCH-IPAD`) · **Next Phase:** [`docs/briefs/BRIEF_ARCH3D_PHASE3_WHOLE_BODY_AND_IPAD.md`](file:///home/antigravity/sgeoffreycctang/sonobody/docs/briefs/BRIEF_ARCH3D_PHASE3_WHOLE_BODY_AND_IPAD.md)

---

## 1. Source Data Licensing & Unmatched Atlas Inventory

- **Z-Anatomy `Startup.blend` (`306,838,281 B`, SHA-256 `9f08a17ea0115fed80b2a73ecdf0a1bc2ab2f6956f37c593ce23d513ea35afcd`):**
  - Not redistributed inside git history; staged on Google Drive (`SonoBody_3D_Sources`) and downloaded/SHA-256-verified on demand via [`scripts/fetch_startup_blend.py`](file:///home/antigravity/sgeoffreycctang/sonobody/scripts/fetch_startup_blend.py) (pinned GitHub fallback: `bb293be` / `TA2.csv` `ba601dc`). `.cache/` stays gitignored.
  - All downstream checks (`test:unit`, `test:meshes`, `validate_graph_and_presets.py`, `validate_seams_and_calibres.py`, `trace_geometry_audit.py`, `check_topology.py`, `calibrate_presets.py`) operate reproducibly from the shipped GLBs and manifests without requiring `Startup.blend`.
- **Z-Anatomy Share-Alike & Non-Commercial Governance:**
  - Pre-2027 Z-Anatomy releases carry **`CC BY-SA 4.0`** (with `GPLv3` `Startup.blend` scripting components), UW Brainder cranial brain structures carry **`CC BY-SA 3.0`**, Dundee CAHID cranial nerves carry **`CC BY 4.0`**, and MediaPipe `.task` bundles carry **`Apache-2.0`**, while Z-Anatomy material shared from 2027 carries **`CC BY-NC-SA 4.0`**. Upstream `Kidney*`, `Renal pelvis*`, and `Inner Ear*` (`132` `CC-BY-NC` / `CC-BY-NC-SA` objects) are strictly blocked by `_NC_BLOCKED_RE`.
  - Bilateral **`12` clean-room NLM Visible Human Female-referenced procedural renal meshes** (`kidney`/`kidney_l`, `renal_sinus_r/l`, `renal_pelvis_r/l` across `thorax_abd` and `spine_pain`, `provenanceClass: original_authored_vh_reference`, plus bilateral `perirenal_fascia_r/l`) replace Z-Anatomy kidneys, yielding **`0` `CC-BY-NC` leaks** across all **`2,467` regional structures** in [`pipeline/provenance.json`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/provenance.json) (total `2,478` shipped meshes with `11` `body_shell`). Note: [`pipeline/rights_register.json`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/rights_register.json) still reflects the `2026-12-17` `2,416`-mesh pre-Phase-2 audit snapshot (`0` NC conflicts) and should be regenerated once Phase 3 completes all 7 pods.
- **Unmatched Z-Anatomy `.r` Keyword Objects ([`pipeline/bilateral_coverage_matrix.json`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/bilateral_coverage_matrix.json)):**
  - Under the legacy `v5.4.0` catalog audit (`283/389` `.r` keywords matched), remaining entries are explicitly classified (`outside_pod_roi`, `non_target_cns_nucleus`, `deferred_sub_resolution`, `grouped_into_parent_structure`). `ARCH-3D` Phase 2 replaces hardcoded `catalog*.py` allowlists with default-include/explicit-exclude ingestion on `neck_bp + upper_limb`; the remaining 5 pods transition in Phase 3.

---

## 2. Pending Clinical, Hardware & Phase 3 Scope

1. **Clinical Validation (`IMPLEMENTED — CLINICAL VALIDATION PENDING`):**
   - No hospital/academic de-identified ultrasound DICOM cine dataset was accessible in the cloud environment.
   - Regional anaesthesia expert review of all `38` bilateral presets (`76` Right+Left runs), `14` Diagnostic Views, non-preset oblique/longitudinal sweeps, and selectable variants has not been performed yet (see [`docs/CLINICAL_VALIDATION.md`](file:///home/antigravity/sgeoffreycctang/sonobody/docs/CLINICAL_VALIDATION.md)).
2. **Physical Device Tracking Benchmarks (`IMPLEMENTED — HARDWARE VALIDATION PENDING`):**
   - Camera intrinsics, ArUco `35/42 mm` scale fix, pivot calibration, **7-region** Kabsch/Umeyama fit, 8-state sensor fusion, and forced phone companion onboarding (**`S0_CHECK → S7_READY`**, Protocol v2) pass synthetic and mocked-browser checks, but physical optical/WebXR/IMU jitter, pivot RMS, and real-world motion-to-display latency have not been measured on physical smartphones/webcams in this VM (see [`docs/TRACKING_CALIBRATION.md`](file:///home/antigravity/sgeoffreycctang/sonobody/docs/TRACKING_CALIBRATION.md), [`docs/PHONE_ONBOARDING.md`](file:///home/antigravity/sgeoffreycctang/sonobody/docs/PHONE_ONBOARDING.md)).
3. **Physical Tablet / GPU Performance & Native iPad Shell (`ARCH-IPAD` Pending):**
   - E2E timings reflect headless Linux Chromium software Vulkan (`SwiftShader`), not hardware Apple Silicon M2 iPad or desktop GPU drivers (`PERFORMANCE_REPORT.md`). The transport-agnostic `src/core/hostBridge.ts` contract is shipped; the Swift/iPadOS `WKWebView` app shell (`sonobody://`, ARKit 6-DoF VIO, optional LiDAR/TrueDepth, MultipeerConnectivity/BLE, CoreMotion, CoreHaptics) is scoped in Phase 3.
4. **External Wave Solvers (`NOT IMPLEMENTED` in VM) & Constrained ML (`no_licensed_corpus_loaded`):**
   - k-Wave, Field II, and MUST simulations were not executed inside the VM (`ULTRASOUND_PHYSICS.md`).
   - [`src/ultrasound/mlAdapter.ts`](file:///home/antigravity/sgeoffreycctang/sonobody/src/ultrasound/mlAdapter.ts) ships disabled (`NO_OP_APPEARANCE_ADAPTER`) until an authorised cine corpus is supplied.

---

## 3. Modelling, Phase 2 Pilot Scope & Seam Approximations

- **Phase 1–2 Completed vs Phase 3 Remaining 5 Pods:** `ARCH-3D` Phase 1 (`4,096`-ID `R01` table, `activePods[]`, `sheetLabel`, GPU `ANALYTIC_TUBE_FIELD`, explicit `vesselKind`, `hostBridge.ts`) and Phase 2 lossless 4-primitive extraction are complete on **`neck_bp` (`568` meshes) + `upper_limb` (`245` meshes)** (`0.0` dropped FL ratio, `maxLandmarkHausdorffMm = 0.1573 mm ≤ 0.35 mm`, `0` NC leaks). The remaining 5 pods (`head_face`, `thorax_abd`, `spine_pain`, `hip`, `lower_limb`) remain on `v5.4.0` meshes until Phase 3 (`BRIEF_ARCH3D_PHASE3_WHOLE_BODY_AND_IPAD.md`), including the 7th inter-pod seam (`thorax_abd <-> hip`), `tlf_ant`/`SCTL`/`Vloka` internal TN/CPN septum, and internal renal medullary pyramids on the 12 clean-room VH renal meshes.
- **Quasi-Static Deformation:** [`DeformationField`](file:///home/antigravity/sgeoffreycctang/sonobody/src/biomechanics/deformationField.ts) uses an analytical `C²` elastic kernel with rigid-bone masking (`detJ > 0.25`) and geometric displacement (`indentMm`) rather than full continuum finite elements or force sensors.
- **Outer Skin Envelopes (`2,478` Total Shipped Meshes):** Regional pods contain `2,467` structures (`2,460` non-skin watertight/open-sheet primitives + `7` regional `skin` `outer_envelope` crops) plus `11` `body_shell` overview meshes.
- **Pre-Existing Lower-Limb Seam & Trace Notes:** On `hip <-> lower_limb`, `hip:fn` uses a clinically authored broad flat-oval femoral triangle profile whereas `lower_limb:femoral_n` preserves the narrower Z-Anatomy proximal thigh curve (`maxMinSurfGap = 1.115 mm`, `maxCurveGap = 1.473 mm` in legacy `v5.0` audit). A pre-existing `lower_limb` `obturator_n` catalog/trace entry mismatch (mapped in `catalog_lower_limb.py` / `provenance_and_graph.py` while `spine_pain:obturator_n` and `hip:obn` carry the shipped trunk geometry) is queued for resolution in Phase 3.

---

## 4. Exact Reproduction Commands (`v5.4.0` + `ARCH-3D` Phase 1–2)

```bash
# 1. Environment & toolchain check (plus optional Startup.blend staging for Phase 2/3 rebuilds)
python3 scripts/check_env.py
python3 scripts/fetch_startup_blend.py

# 2. Pure TS unit, physics, tracking, biomechanics, companion, hostBridge & asymmetry tests
npm run test:unit
node --experimental-strip-types --test tests/anatomy/asymmetry_and_cranial.test.mjs

# 3. Decoded GLB mesh topology, Phase 2 pilot static checks, graph/presets, 6 seams & topology gates (2,467 regional + 11 shell = 2,478)
npm run test:meshes
/home/antigravity/.venv-sp/bin/python tests/anatomy/validate_graph_and_presets.py
/home/antigravity/.venv-sp/bin/python pipeline/validate_seams_and_calibres.py
/home/antigravity/.venv-sp/bin/python pipeline/trace_geometry_audit.py
/home/antigravity/.venv-sp/bin/python pipeline/check_topology.py --all
/home/antigravity/.venv-sp/bin/python pipeline/calibrate_presets.py --all

# 4. Build (Companion -> Vite/TS dist/; add build:manifest && build:standalone for release/PWA refresh)
npm run build:companion && npm run build

# 5. Staged Browser Verification (run ONE Playwright Chromium instance at a time; pkill headless_shell between stages)
python3 tests/anatomy/verify_arch3d_phase2_pilot.py --browser-stage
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


