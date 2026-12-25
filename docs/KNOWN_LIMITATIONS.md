# SonoBody v6.0.0 Known Limitations & Reproduction Guide

> **Governing Blueprint:** [`docs/SONO_3D_MODEL_ARCHITECTURE.md`](file:///home/antigravity/sgeoffreycctang/sonobody/docs/SONO_3D_MODEL_ARCHITECTURE.md) (`ARCH-3D` + `ARCH-IPAD`) · **Complete Audit:** [`docs/SOURCE_TO_PRODUCTION_AUDIT.md`](file:///home/antigravity/sgeoffreycctang/sonobody/docs/SOURCE_TO_PRODUCTION_AUDIT.md)

---

## 1. Anatomical Baseline Sex, Planned Variants & Licensing Scope

- **Adult Male Baseline (`v6.0.0`):**
  - The shipped `v6.0.0` 3D atlas represents an **adult male baseline** (`0` female reproductive organs in `hip_v2.glb` or `thorax_abd_v1.glb`; male baseline pelvic/perineal structures include `prostate`, `ductus_deferens_r/l`, `ejaculatory_duct_r/l`, `corpus_cavernosum`/`spongiosum`, `glans_penis`, `cremaster_m_r/l`, `internal_spermatic_fascia_r/l`, and `tunica_vaginalis_r/l`).
  - **Planned `v6.1+` Female Pod Variant:** Female pelvic reproductive organs (uterus, ovaries, uterine tubes, vagina, female urethra/perineum) and female breast parenchyma / fibroglandular layers are explicitly **out of scope for `v6.0.0`** and planned as a dedicated **`v6.1+` female pod variant**.
  - **Body Habitus:** Z-Anatomy originates from an adult male athletic habitus (`< 10 mm` flank subcutaneous fat in parts of `thorax_abd`/`spine_pain`); NLM Visible Human Female (`12–28 mm` fat) informs cross-sectional comparisons and renal geometry only (`docs/VISIBLE_HUMAN_CROSSCHECK.md`).
- **Z-Anatomy `Startup.blend` (`306,838,281 B`, SHA-256 `9f08a17ea0115fed80b2a73ecdf0a1bc2ab2f6956f37c593ce23d513ea35afcd`):**
  - Not redistributed inside git history; staged on Google Drive (`SonoBody_3D_Sources`) and downloaded/SHA-256-verified on demand via [`scripts/fetch_startup_blend.py`](file:///home/antigravity/sgeoffreycctang/sonobody/scripts/fetch_startup_blend.py) (pinned GitHub fallback: `bb293be` / `TA2.csv` `ba601dc`). `.cache/` stays gitignored.
  - All downstream checks (`test:unit`, `test:meshes`, `validate_graph_and_presets.py`, `validate_seams_and_calibres.py`, `trace_geometry_audit.py`, `check_topology.py`, `calibrate_presets.py`, `verify_anatomical_precision.py`) run reproducibly from the shipped GLBs and manifests without requiring `Startup.blend`.
- **Share-Alike & Non-Commercial Governance:**
  - Pre-2027 Z-Anatomy carries **`CC BY-SA 4.0`**, UW Brainder carries **`CC BY-SA 3.0`**, Dundee CAHID carries **`CC BY 4.0`**, MediaPipe `.task` bundles carry **`Apache-2.0`**, and NLM Visible Human Female carries **Public Domain** terms. **`132/132` `CC-BY-NC` / `CC-BY-NC-SA` objects** (Z-Anatomy `Kidney*`, `Renal pelvis*`, `Inner Ear*`) are blocked with **`0` leaks** across `provenance.json`, `rights_register.json`, and `source_to_production_audit.*`.
  - Clean-room replacements ship for both excluded groups: **`20` VH Female-referenced renal pod meshes + `body_shell:shell_kidneys`** and **`22` bilateral ear / ossicles / `tympanic_membrane` / `CN VIII` + cochlear/vestibular nuclei** (`zAnatomyObject: null`, `srcObjects: []`). Note: closed-source App Store distribution of Z-Anatomy ShareAlike meshes remains blocked without the clean-room BodyParts3D (`CC BY 4.0`) + NLM VH + HuBMAP HRA rebuild outlined in `docs/RIGHTS_REGISTER.md` §6.
  - Note: `pipeline/rights_register.json` carries all `3,061` `v6.0.0` audited assets (`generatedAt: 2026-12-25T11:02:57Z`, `ncConflictCount: 0`), though its top-level `schemaVersion` metadata string still reads `"5.6.0"`.
- **Unmatched Z-Anatomy `.r` Keyword Objects ([`pipeline/bilateral_coverage_matrix.json`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/bilateral_coverage_matrix.json)):**
  - **`302 / 389` (`77.6%`)** `.r` keyword objects are directly matched; the remaining `87` are explicitly classified (`outside_pod_roi: 45`, `non_target_cns_nucleus: 32`, `deferred_sub_resolution: 5`, `grouped_into_parent_structure: 4`, `recovered_in_v5: 1`).

---

## 2. Pending Clinical, Hardware & Native iPad Scope

1. **Clinical Validation (`IMPLEMENTED — CLINICAL VALIDATION PENDING`):**
   - No hospital/academic de-identified ultrasound DICOM cine dataset was accessible in the cloud environment.
   - Regional anaesthesia expert review of all `38` bilateral presets (`76` Right+Left runs), `15` Diagnostic Views, non-preset oblique/longitudinal sweeps, and selectable variants has not yet been performed (`docs/CLINICAL_VALIDATION.md`).
2. **Physical Device Tracking Benchmarks (`IMPLEMENTED — HARDWARE VALIDATION PENDING`):**
   - Camera intrinsics, ArUco `35/42 mm` scale fix, pivot calibration, **7-region** Kabsch/Umeyama fit, 8-state sensor fusion, and forced phone companion onboarding (**`S0_CHECK → S7_READY`**, Protocol v2) pass synthetic and mocked-browser checks, but physical optical/WebXR/IMU jitter, pivot RMS, and real-world motion-to-display latency have not been measured on real phones/webcams (`docs/TRACKING_CALIBRATION.md`, `docs/PHONE_ONBOARDING.md`).
   - WebXR `local` sessions provide **visual-inertial 6-DoF pose only** (`depthSensing: "unavailable"`), never hardware Time-of-Flight depth.
3. **Physical Tablet / GPU Performance & Native iPad Shell (`ARCH-IPAD` Pending):**
   - Browser timings reflect headless Linux Chromium software Vulkan (`SwiftShader`), not hardware Apple Silicon M2 iPad or desktop GPU drivers (`docs/PERFORMANCE_REPORT.md`). The transport-agnostic `src/core/hostBridge.ts` contract is shipped; building the Swift/iPadOS `WKWebView` shell (`sonobody://`, ARKit 6-DoF VIO, optional LiDAR/TrueDepth, MultipeerConnectivity/BLE, CoreMotion, CoreHaptics) requires macOS/Xcode.
4. **External Wave Solvers (`NOT IMPLEMENTED` in VM) & Constrained ML (`no_licensed_corpus_loaded`):**
   - k-Wave, Field II, and MUST simulations were not executed inside the VM (`docs/ULTRASOUND_PHYSICS.md`).
   - [`src/ultrasound/mlAdapter.ts`](file:///home/antigravity/sgeoffreycctang/sonobody/src/ultrasound/mlAdapter.ts) ships disabled (`NO_OP_APPEARANCE_ADAPTER`) until an authorised cine corpus is supplied.
5. **Standalone Single-File HTML Size:**
   - Embedding all 8 full-fidelity binary GLBs (`64.09 MB` raw pods + `0.97 MB` `body_shell`) pushes `dist/sonobody.html` above GitHub's `50 MB` soft file-size advisory (non-blocking warning on `gh-pages`), though still well inside offline browser download budgets (`< 85 MB`). Streaming PWA pods remain the primary fast-load and `ARCH-IPAD` path.

---

## 3. Modelling Approximations

- **Quasi-Static Deformation:** [`DeformationField`](file:///home/antigravity/sgeoffreycctang/sonobody/src/biomechanics/deformationField.ts) uses an analytical `C²` elastic kernel with rigid-bone masking (`detJ > 0.25`) and geometric displacement (`indentMm`) rather than full continuum finite elements or force sensors.
- **Outer Skin Envelopes (`3,061` Total Shipped Meshes):** Regional pods hold `3,049` structures (`2,827` closed solid non-skin + `215` open 2-manifold `acoustic_sheet` + `7` regional `skin` `outer_envelope` crops) plus `12` `body_shell` overview meshes (incl. `shell_kidneys`).
- **Single-Lumen Vessel Walls:** Arterial/venous walls and posterior enhancement/lateral refraction shadows are synthesized analytically in WebGL2 (`src/usSim.ts`) rather than modelled as separate concentric intima-media/adventitia meshes.
- **Acoustic `BP` / `hip <-> lower_limb` Seam Note:** `BP` max gap is `0.097 mm` (`0.122 mm` validator sampling), and all **`7 / 7`** seams pass (`errors = 0`).

---

## 4. Exact Reproduction Commands (`v6.0.0`)

```bash
# 1. Environment & toolchain check (plus optional Startup.blend staging for pipeline rebuilds)
python3 scripts/check_env.py
python3 scripts/fetch_startup_blend.py

# 2. Pure TS unit, physics, tracking, biomechanics, companion, hostBridge & asymmetry tests
npm run test:unit
node --experimental-strip-types --test tests/anatomy/asymmetry_and_cranial.test.mjs

# 3. Decoded GLB mesh topology (3,049), graph/presets (76/76), 7 seams, topology & precision v2.0.0 (286/286)
npm run test:meshes
/home/antigravity/.venv-sp/bin/python tests/anatomy/validate_graph_and_presets.py
/home/antigravity/.venv-sp/bin/python pipeline/validate_seams_and_calibres.py
/home/antigravity/.venv-sp/bin/python pipeline/trace_geometry_audit.py
/home/antigravity/.venv-sp/bin/python pipeline/check_topology.py --all
/home/antigravity/.venv-sp/bin/python tests/anatomy/verify_arch3d_phase2_pilot.py
/home/antigravity/.venv-sp/bin/python tests/anatomy/verify_anatomical_precision.py

# 4. Ordered Release Build (Companion -> Vite/TS dist/ -> Asset Manifest -> Standalone HTML)
npm run build:companion && npm run build && npm run build:manifest && npm run build:standalone

# 5. Staged Browser Verification (run ONE Playwright Chromium instance at a time; pkill headless_shell between stages)
python3 tests/integration/verify_mobile_layout.py
python3 tests/integration/verify_phone_companion.py
python3 scripts/verify_us_quality.py --analysis-python /home/antigravity/.venv-sp/bin/python --stage part1a --out-dir ./tmp_v6_quality
python3 scripts/verify_us_quality.py --analysis-python /home/antigravity/.venv-sp/bin/python --stage part1b --out-dir ./tmp_v6_quality
python3 scripts/verify_us_quality.py --analysis-python /home/antigravity/.venv-sp/bin/python --stage part2 --out-dir ./tmp_v6_quality
python3 tests/integration/verify_v4_e2e.py --stage part1a --out-dir ./tmp_v6_e2e
python3 tests/integration/verify_v4_e2e.py --stage part3 --out-dir ./tmp_v6_e2e
```
