# SonoBody v5.1.0 Anatomical & Multimodal Validation Report

**Verification Commands (All Passed Locally — Headless SwiftShader / Node / Python):**
- `npm run test:meshes` (`node tests/anatomy/validate_shipped_meshes.mjs`): `1,612` pod structures (`1,606` closed solid non-skin + `6` skin envelopes), `17.95 MB` raw / `14.01 MB` gz, `0` failures
- `npm run test:unit`: `43 / 43` unit & acoustic phantom tests PASS (`0` failed, `0` skipped)
- `node --experimental-strip-types --test tests/anatomy/asymmetry_and_cranial.test.mjs`: `5 / 5` asymmetry & cranial coverage tests PASS
- `/home/antigravity/.venv-sp/bin/python -u pipeline/check_topology.py --all`: `6 / 6` regional pods PASS
- `/home/antigravity/.venv-sp/bin/python -u pipeline/calibrate_presets.py --all`: `34 / 34` presets PASS bilaterally (`Right` + `Left`)
- `/home/antigravity/.venv-sp/bin/python -u tests/anatomy/validate_graph_and_presets.py`: `ALL GATES PASSED (R02, R03, R04, R05 provenance & graph integrity)`
- `/home/antigravity/.venv-sp/bin/python -u pipeline/validate_seams_and_calibres.py`: `ALL 5 SEAMS & CALIBRE CHECKS PASSED` (`errors = 0`)
- `/home/antigravity/.venv-sp/bin/python -u pipeline/fetch_external_references.py --reconcile-v5`: `1,621` shipped meshes (`1,612` pod + `9` `body_shell`), `0` NC conflicts
- `python3 -u scripts/verify_us_quality.py --stage part1` & `--stage part2`: `PASS` (`0` console/page errors)
- `python3 -u tests/integration/verify_v4_e2e.py --stage part1` / `--stage part2` / `--stage part3`: `PASS` (`R01`, `68/68` R+L preset runs, Section 13 biomechanics, modes/styles/SW/standalone `dist/sonobody.html` = `21.40 MB`)
- `python3 -u tests/integration/verify_v5_viscera_cranial.py --stage part1` & `--stage part2`: `PASS` (`10/10` diagnostic views, calvarial shadow, `4/4` A/B organ ablations, asymmetry, cross-seam sweep, `0` page errors)

**Disclosure:** Automated geometric, acoustic phantom, and Chromium SwiftShader checks establish software build/physics/continuity consistency only. Real-device hardware bench accuracy trials (`HARDWARE VALIDATION PENDING`) and blinded clinician image/anatomical evaluation (`CLINICAL VALIDATION PENDING`) have not been executed.

---

## 1. Runtime-Decoded Shipped Mesh Validation (`R05`, `npm run test:meshes`)

Every shipped Meshopt-compressed GLB under `public/models/` was decoded via Three.js `MeshoptDecoder`, position-welded, and audited after `-vp 16` quantization (`body_shell.glb` adds `9` coarse whole-body navigator meshes for `1,621` total shipped meshes):

| Regional Pod | File | Structures | Closed Solid Non-Skin | Skin Mesh (`outer_envelope`) | Open Non-Skin Edges | Non-Manifold Non-Skin Edges | Degenerate Faces | Raw GLB Size | Gzip Size | Result |
| :--- | :--- | :---: | :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `head_face` | `head_face_v1.glb` | 257 | 256 | `tris=15253, open=411, nm=1912, degen=0, ext=290mm` | **0** | **0** | **0** | 2.81 MB | 2.22 MB | `PASS` |
| `neck_bp` | `neck_bp_v1.glb` | 365 | 364 | `tris=7500, open=445, nm=1238, degen=0, ext=499mm` | **0** | **0** | **0** | 4.65 MB | 3.58 MB | `PASS` |
| `thorax_abd` | `thorax_abd_v1.glb` | 307 | 306 | `tris=6999, open=355, nm=953, degen=0, ext=555mm` | **0** | **0** | **0** | 3.49 MB | 2.75 MB | `PASS` |
| `spine_pain` | `spine_pain_v1.glb` | 153 | 152 | `tris=6606, open=446, nm=579, degen=0, ext=360mm` | **0** | **0** | **0** | 1.39 MB | 1.08 MB | `PASS` |
| `hip` | `hip_v2.glb` | 327 | 326 | `tris=6998, open=474, nm=815, degen=0, ext=467mm` | **0** | **0** | **0** | 3.74 MB | 2.93 MB | `PASS` |
| `lower_limb` | `lower_limb_v1.glb` | 203 | 202 | `tris=8999, open=110, nm=1346, degen=0, ext=841mm` | **0** | **0** | **0** | 1.87 MB | 1.45 MB | `PASS` |
| **Total (6 Pods)** | **6 Pods** | **1,612** | **1,606** | **6 Skin outer envelopes** | **0** | **0** | **0** | **17.95 MB** | **14.01 MB** | `PASS` (`fail=0`) |

---

## 2. Whole-Body Anatomical Graph, Master ID Map & Clean-Room Compliance

- [`pipeline/master_id_map.json`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/master_id_map.json): **`1,344` unique `masterId`s** (`239` cross-pod shared).
- [`public/models/anatomical_graph_v4.json`](file:///home/antigravity/sgeoffreycctang/sonobody/public/models/anatomical_graph_v4.json): **`1,612` nodes** and **`146` directed edges**; `validate_graph_and_presets.py` and `anatomy_unit.test.mjs` verify **`0` disconnected expected edges** and **Brachial Plexus max junction gap = `0.098 mm`** (`0.160 mm` at validation sampling).
- **CC-BY-NC Clean-Room Check (`provenance.json` + `rights_register.json`):** **0** Z-Anatomy `Kidney` or `Inner Ear` objects anywhere across `1,621` shipped meshes; bilateral `thorax_abd` (`kidney`, `kidney_l`, `renal_sinus_r/l`, `renal_pelvis_r/l`) and `spine_pain` (`kidney_r/l`, `renal_sinus_r/l`, `renal_pelvis_r/l`) are original Visible-Human-Female-referenced procedural meshes (`12` `original_authored_vh_reference` meshes + bilateral `perirenal_fascia_r/l`).

---

## 3. Bidirectional 5-Seam & Variable-Calibre Validation (`validate_seams_and_calibres.py`)

| Regional Seam | Shared `masterId`s | Max Min Surface Gap (`mm`) | Max Curve Endpoint Gap (`mm`) | Max Calibre Step (`mm`) | Status |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `head_face <-> neck_bp` | 32 | `0.496` | `0.000` | `0.0000` | `PASS` |
| `neck_bp <-> thorax_abd` | 74 | `1.683` | `1.082` | `0.0000` | `PASS` |
| `thorax_abd <-> spine_pain` | 61 | `0.345` | `0.000` | `0.0001` | `PASS` |
| `hip <-> spine_pain` | 52 | `0.589` | `0.000` | `0.0001` | `PASS` |
| `hip <-> lower_limb` | 37 | `1.115` | `1.473` | `2.2416` (`hip:fn` intentional flat-oval widening) | `PASS` |

- **Pre-Bake Curves ([`public/models/neurovascular_curves_v5.json`](file:///home/antigravity/sgeoffreycctang/sonobody/public/models/neurovascular_curves_v5.json)):** Audited **`660` curve structures** (`456` varying source curves + `55` reviewed profiles) with **`0` errors**.

---

## 4. Key Clinical Preset Calibration, Bilateral Organ Asymmetry & Cranial Verification

### 4.1 `ccb` Costoclavicular Block Bilateral (`48 × 50 mm`, `press = 12 mm`, `R03 PASS`)
- **Right:** `cord_depth_span = 13.9 mm`, `bp_lat_cord` `d=[18.1, 23.0] mm`, `bp_post_cord` `d=[25.0, 30.4] mm`, `bp_med_cord` `d=[27.6, 32.0] mm`, `axillary_a` `d=[21.4, 27.4] mm`, `axillary_v` `d=[14.1, 21.7] mm`, `subclavius` `d=[0.0, 15.7] mm`, `rib2` `d=[18.8, 34.1] mm`, `parietal_pleura` `d=[12.4, 46.8] mm` (`miss=[]`).
- **Left:** `cord_depth_span = 14.0 mm`, `bp_lat_cord_l` `d=[18.4, 23.5] mm`, `bp_post_cord_l` `d=[25.4, 30.8] mm`, `bp_med_cord_l` `d=[28.1, 32.4] mm`, `axillary_a_l` `d=[21.8, 27.8] mm`, `parietal_pleura_l` `d=[21.8, 43.5] mm` (`miss=[]`).

### 4.2 `qlb` & `fill_neck_bp.py` Muscle Protection (`B4`)
- [`tests/anatomy/fill_neck_bp_audit.json`](file:///home/antigravity/sgeoffreycctang/sonobody/tests/anatomy/fill_neck_bp_audit.json): `218` protected structures checked against `40` bilateral neck/shoulder growers on a `1.3 mm` grid (`growthOverlapVoxels = 0`).

### 4.3 v5.1 Diagnostic Views, Calvarial Shadowing, Organ Ablation & Ultrasound Quality (`verify_v5_viscera_cranial.py` & `verify_us_quality.py`)
- **`10/10` Diagnostic Views (`scaleX = 1`, `mirroredX = false`):** `head_vertex_scalp` (`13` slice structs), `head_orbit` (`22` slice structs), `head_transcranial` (`44` slice structs), `thorax_cardiac` (`50`), `thorax_lung_r` (`11`), `thorax_lung_l` (`15`), `ruq_morison` (`68`), `luq_splenorenal` (`82`), `epigastric_pancreas` (`105`), `pelvis_bladder` (`28`).
- **Calvarial Shadow vs Intracranial ANATOMY (`head_transcranial`):** B-mode `top_luma = 11.62` > `bot_luma = 8.21` (strong calvarial reflection & distal shadow), whereas `ANATOMY` mode changes `31.8%` of pixels (`mean_abs_diff = 53.35`) to reveal `brain_cerebrum_r/l`, `brain_white_matter_r/l`, `brainstem`, `thalamus_basal_r/l`, `lateral_ventricles`, `third_fourth_ventricle`, `falx_cerebri`, and `tentorium_cerebelli`.
- **Controlled Same-Pose / Same-Seed Organ Ablations (`setExcludedSids`):** `ruq_morison` (`-liver, -kidney`: `10.24%` pixels > 2 gray levels), `luq_splenorenal` (`-spleen, -kidney_l`: `11.69%`), `thorax_cardiac` (`-myocardium, -heart_*`: `6.96%`), `pelvis_bladder` (`-urinary_bladder, -prostate, -rectum`: `9.47%`).
- **Bilateral Visceral Asymmetry:** `ruq_morison` vs `luq_splenorenal` B-mode difference `24.80%` pixels > 2 gray levels (`mean_abs_diff = 21.96`).
- **B-Mode Physics (`verify_us_quality.py`):** `isbContrastDb = 5.548 dB`, `speckleVarRatio = 0.5443`, `ncc02mm = 0.9262`, `pleura` jitter `0–1`, `lMbbDeepBrightFrac = 0.0068`, `lNeurCapsuleMean = 0.01`, `l_neur` (`med=67.3, skew=0.91, tvt=2.37, hv=2.08, lf=0.0901`), `linearMedianHvAnisotropy = 2.07`, `0` console/page errors.
