# SonoBody v6.0.0 Anatomical & Multimodal Validation Report

**Baseline Anatomical Sex:** **Adult male** (`0` female reproductive organs; female pelvic/breast organs planned as `v6.1+` female pod variant)  
**Authoritative `v6.0.0` Geometry & Deterministic Gate Baseline (commit `853e06b` — `10/10` Deterministic Gates PASS):**
- `npm run build` (`tsc --noEmit && vite build`): `PASS`
- `npm run test:unit`: **`61 / 61`** unit & acoustic phantom tests PASS (`R01 changed_floats = 0 / 81,920`, `mean_abs_diff = 0.0`)
- `node --experimental-strip-types --test tests/anatomy/asymmetry_and_cranial.test.mjs`: **`6 / 6`** asymmetry, cranial, eye/tongue & 7-pod registration tests PASS
- `npm run test:meshes` (`node tests/anatomy/validate_shipped_meshes.mjs`): **`3,049 / 3,049`** pod structures (`2,827` closed solid non-skin + `215` open 2-manifold sheets + `7` skin outer envelopes), `64.09 MB` raw / `44.70 MB` gz, **`failures = 0`**
- `/home/antigravity/.venv-sp/bin/python -u pipeline/check_topology.py --all`: **`7 / 7`** regional pods PASS (`0` open/non-manifold/degenerate non-skin edges, incl. `gltfpack -vp 16` IEEE-754 `float32` half-up parity)
- `/home/antigravity/.venv-sp/bin/python -u pipeline/validate_seams_and_calibres.py`: **`7 / 7`** seams PASS (`errors = 0`)
- `/home/antigravity/.venv-sp/bin/python -u pipeline/trace_geometry_audit.py`: `PASS`
- `/home/antigravity/.venv-sp/bin/python -u tests/anatomy/validate_graph_and_presets.py`: **`76 / 76`** bilateral preset runs PASS (`38` Right + `38` Left; `BP max gap = 0.097 mm` / validator `0.122 mm`)
- `/home/antigravity/.venv-sp/bin/python -u tests/anatomy/verify_arch3d_phase2_pilot.py`: static `PASS` (`0` NC leaks, `droppedFlRatio = 0.0`, `7/7` `-ke` parity)
- `/home/antigravity/.venv-sp/bin/python -u tests/anatomy/verify_anatomical_precision.py`: **`v2.0.0` `286 / 286` PASS**

*Note on Browser Suites:* Prior `v5.7.0` staged Playwright suites (`verify_us_quality.py`, `verify_v4_e2e.py`, `verify_v5_viscera_cranial.py`, `verify_4way_matrix.py`, `verify_mobile_layout.py`, `verify_phone_companion.py`, `fidelity_vs_reference.py --enforce-gates`) passed with `0` errors (`Mean EMD 19.81 → 11.09 [-44.02%]`, `eq0 = 0.0%` 6/6, `sagitta = 0.1033 mm`); `v6.0.0` Playwright re-verification runs immediately following the `v6.0.0` version bump and ordered build.

**Disclosure:** Automated geometric, acoustic phantom, and Chromium SwiftShader checks establish software build/physics/continuity consistency only. Real-device hardware bench accuracy trials (`HARDWARE VALIDATION PENDING`) and blinded clinician image/anatomical evaluation (`CLINICAL VALIDATION PENDING`) have not been executed.

---

## 1. Runtime-Decoded Shipped Mesh Validation (`R05`, `npm run test:meshes`)

Every shipped Meshopt-compressed GLB under `public/models/` was decoded via Three.js `MeshoptDecoder`, position-welded, and audited after `-vp 16` quantization (`body_shell.glb` adds **`12`** whole-body navigator meshes including `shell_eyes`, `shell_tongue`, and clean-room NLM VH **`shell_kidneys`**, `211,579` tris, `0.97 MB` packed / `0.76 MB` gz, for **`3,061`** total shipped meshes):

| Regional Pod | File | Total Structures | Closed Solid Non-Skin | Open 2-Manifold Sheets | Skin (`outer_envelope`) | Non-Skin Defects | Raw GLB Size | Gzip Size | Result |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `head_face` | `head_face_v1.glb` | 595 | 568 | 26 | 1 | **0** | 11.23 MB | 7.91 MB | `PASS` |
| `neck_bp` | `neck_bp_v1.glb` | 621 | 587 | 33 | 1 | **0** | 11.91 MB | 8.19 MB | `PASS` |
| `thorax_abd` | `thorax_abd_v1.glb` | 469 | 431 | 37 | 1 | **0** | 11.94 MB | 8.62 MB | `PASS` |
| `spine_pain` | `spine_pain_v1.glb` | 214 | 198 | 15 | 1 | **0** | 5.04 MB | 3.47 MB | `PASS` |
| `hip` | `hip_v2.glb` | 388 | 359 | 28 | 1 | **0** | 8.19 MB | 5.66 MB | `PASS` |
| `lower_limb` | `lower_limb_v1.glb` | 403 | 358 | 44 | 1 | **0** | 9.14 MB | 6.36 MB | `PASS` |
| `upper_limb` | `upper_limb_v1.glb` | 359 | 326 | 32 | 1 | **0** | 6.65 MB | 4.48 MB | `PASS` |
| **Total (7 Pods)** | **7 Pods** | **3,049** | **2,827** | **215** | **7** | **0** | **64.09 MB** | **44.70 MB** | `PASS` (`fail=0`) |
| `body_shell` | `body_shell.glb` | 12 | 11 | 0 | 1 | **0** | 0.97 MB | 0.76 MB | `PASS` |
| **Grand Total** | **8 GLBs** | **3,061** | **2,838** | **215** | **8** | **0** | **65.06 MB** | **45.46 MB** | `PASS` |

---

## 2. Whole-Body Anatomical Graph, Master ID Map, TA2 Coverage & Clean-Room Compliance

- [`pipeline/master_id_map.json`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/master_id_map.json): **`2,549` unique `masterId`s** (`440` cross-pod shared across 7 pods).
- **TA2 Coverage:** **`2,644 / 3,049` (`86.7%`)** regional structures carry `ta2Id` mappings.
- [`public/models/anatomical_graph_v4.json`](file:///home/antigravity/sgeoffreycctang/sonobody/public/models/anatomical_graph_v4.json) (`schemaVersion: 4.2.0`): **`3,049` nodes**, **`167` directed edges**, and **`305` `groupHierarchy` edges**; **Brachial Plexus max junction gap = `0.097 mm`** (`0.122 mm` at validator sampling), `bp_c5` index `534 >= 170`, `mental_n` gap closed (`0.277 mm`).
- **Pre-Bake Curves ([`public/models/neurovascular_curves_v5.json`](file:///home/antigravity/sgeoffreycctang/sonobody/public/models/neurovascular_curves_v5.json), `schemaVersion: 5.1.0`):** **`964` curve structures** (`2,158` splines, `589` varying source curves + `73` reviewed clinical profiles, `12.54 MB`).
- **Source-to-Production Audit (`docs/SOURCE_TO_PRODUCTION_AUDIT.md`):** `7,184` `Startup.blend` objects audited → `3,061` `INCLUDED` (`600` Wave A/B delta objects extracted), `4,123` `EXCLUDED` (`132/132` `CC-BY-NC` / `NC-SA` blocked, **`0` leaks** across `provenance.json`, `rights_register.json`, and `source_to_production_audit.*`).
- **Clean-Room Replacements:** `20` bilateral NLM VH Female renal pod meshes (`kidney`/`kidney_r`, `kidney_l`, `renal_sinus_r/l`, `renal_pelvis_r/l`, `renal_pyramids_r/l`, `perirenal_fascia_r/l`) + `body_shell:shell_kidneys`, plus `22` clean-room bilateral otic capsule / ossicles / `tympanic_membrane` / `CN VIII` + cochlear/vestibular nuclei (`zAnatomyObject: null`, `srcObjects: []`).

---

## 3. Bidirectional 7-Seam & Wave A–D Validation

- **7 Validated Bidirectional Seams (`validate_seams_and_calibres.py`, `errors = 0`):**
  1. `head_face <-> neck_bp`
  2. `neck_bp <-> thorax_abd` (now includes continuous `phrenic_n/_l` seam curves)
  3. `neck_bp <-> upper_limb`
  4. `thorax_abd <-> spine_pain`
  5. `thorax_abd <-> hip` (enabled in `ARCH-3D` Phase 3)
  6. `hip <-> spine_pain`
  7. `hip <-> lower_limb`
- **Precision Registry (`tests/anatomy/verify_anatomical_precision.py`):** Upgraded to **`v2.0.0`**, passing **`286 / 286`** structural, topological, hierarchy, and placement assertions across all 7 pods (up from `258/258` in `v5.7.0` and `135/254` baseline).
- **Notable Wave A–D Fixes:** Fixed nonexistent `MODEL.SOLID_VISCUS` / `MODEL.CARTILAGE` typos in `src/anatomy/tissueProperties.ts`; eliminated `peritoneum` quantized slivers (`0` degen under `gltfpack -vp 16` IEEE-754 `float32` half-up rounding in `pipeline/mesh_repair.py`); removed duplicate `sup_radial_n/_l` (retaining `sbrn/_l`); made all 5 cardiac wall meshes single-component watertight; reclassified `ductus_deferens_r/l` to `viscus`.

---

## 4. Historical Browser & Physics Benchmarks (`v5.3`–`v5.7`, Re-Run Pending for `v6.0.0`)

- **Diagnostic Views (`15` total) & Presets (`38` bilateral / `76` R+L):** Includes `head_vertex_scalp`, `head_orbit`, `head_tongue`, `head_transcranial`, `neck_airway`, `neck_ijv_cca`, `thorax_cardiac`, `thorax_lung_r/l`, `ruq_morison`, `luq_splenorenal`, `epigastric_pancreas`, `pelvis_bladder`, `knee_suprapatellar`, and `foot_plantar`.
- **`v5.7.0` Reference-Fidelity & Acoustics Baseline (`uAcousticsV5`, `R01` immutable):** `Mean EMD 19.81 → 11.09 (-44.02%)`, `eq0 = 0.0%` 6/6, `sagitta = 0.1033 mm`, `verify_us_quality.py` (`NCC = 0.9525`, `var_ratio = 0.554`, `jitter = 0`, `l_mbb = 0.0046`, `l_neur = 0.09`), `verify_4way_matrix.py` (`B vs D 27.4–60.1%`, `0` B-mode leak, `10/10` bidir seams, SwiftShader `p50 = 16.6 ms / p95 = 17.1 ms`).
- **Phone Companion & Offline MediaPipe Parity:** `verify_phone_companion.py` (`3/3` PASS, `depth_source = "unavailable"`, `0` CDN requests, Apache-2.0 `face_landmarker.task` `3,758,596 B` + `hand_landmarker.task` `7,819,105 B` offline HTTP `200`). Real-device WebXR/IMU/webcam validation remains **`PENDING REAL-DEVICE HARDWARE VALIDATION`**.
