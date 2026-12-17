# SonoBody v5.2.0 Anatomical & Multimodal Validation Report

**Verification Commands (All Passed Locally — Headless SwiftShader / Node / Python):**
- `npm run test:meshes` (`node tests/anatomy/validate_shipped_meshes.mjs`): `1,990` pod structures (`1,984` closed solid non-skin + `6` skin envelopes), `21.52 MB` raw / `16.06 MB` gz (`16.14 MB` standalone gzip sum), `0` failures
- `npm run test:unit`: `43 / 43` unit & acoustic phantom tests PASS (`0` failed, `0` skipped)
- `node --experimental-strip-types --test tests/anatomy/asymmetry_and_cranial.test.mjs`: `6 / 6` asymmetry, cranial, eye/tongue & model-lookup tests PASS
- `/home/antigravity/.venv-sp/bin/python -u pipeline/check_topology.py --all`: `6 / 6` regional pods PASS (`0` open/non-manifold/degen non-skin)
- `/home/antigravity/.venv-sp/bin/python -u pipeline/calibrate_presets.py --all`: `34 / 34` presets PASS bilaterally (`Right` + `Left`, `miss=[]`)
- `/home/antigravity/.venv-sp/bin/python -u tests/anatomy/validate_graph_and_presets.py`: `ALL GATES PASSED (R02, R03, R04, R05 provenance & graph integrity)`
- `/home/antigravity/.venv-sp/bin/python -u pipeline/validate_seams_and_calibres.py`: `ALL 5 SEAMS & CALIBRE CHECKS PASSED` (`errors = 0`)
- `/home/antigravity/.venv-sp/bin/python -u pipeline/fetch_external_references.py --reconcile-v5`: `2,001` shipped meshes (`1,990` pod + `11` `body_shell`), `0` NC conflicts
- `python3 -u scripts/verify_us_quality.py --analysis-python /home/antigravity/.venv-sp/bin/python --stage part1` & `--stage part2`: `PASS` (`0` console/page errors)
- `python3 -u tests/integration/verify_v4_e2e.py --stage part1` / `--stage part2a` / `--stage part2b` / `--stage part3`: `PASS` (`R01 mean_abs_diff = 0.0`, `68/68` R+L preset runs, Section 13 biomechanics, modes/styles/SW `v5.2.0` offline/standalone `dist/sonobody.html` = `24.26 MB` SI / `23.13 MiB`)
- `python3 -u tests/integration/verify_v5_viscera_cranial.py --stage part1a` / `--stage part1b` / `--stage part2`: `PASS` (`12/12` diagnostic views, calvarial shadow, `4/4` A/B organ ablations, asymmetry, cross-seam sweep, `0` page errors)

**Disclosure:** Automated geometric, acoustic phantom, and Chromium SwiftShader checks establish software build/physics/continuity consistency only. Real-device hardware bench accuracy trials (`HARDWARE VALIDATION PENDING`) and blinded clinician image/anatomical evaluation (`CLINICAL VALIDATION PENDING`) have not been executed.

---

## 1. Runtime-Decoded Shipped Mesh Validation (`R05`, `npm run test:meshes`)

Every shipped Meshopt-compressed GLB under `public/models/` was decoded via Three.js `MeshoptDecoder`, position-welded, and audited after `-vp 16` quantization (`body_shell.glb` adds `11` coarse whole-body navigator meshes including `shell_eyes` & `shell_tongue` for `2,001` total shipped meshes):

| Regional Pod | File | Structures | Closed Solid Non-Skin | Skin Mesh (`outer_envelope`) | Open Non-Skin Edges | Non-Manifold Non-Skin Edges | Degenerate Faces | Raw GLB Size | Gzip Size | Result |
| :--- | :--- | :---: | :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `head_face` | `head_face_v1.glb` | 482 | 481 | `tris=15253, open=411, nm=1912, degen=0, ext=290mm` | **0** | **0** | **0** | 4.12 MB | 2.95 MB | `PASS` |
| `neck_bp` | `neck_bp_v1.glb` | 518 | 517 | `tris=7500, open=445, nm=1238, degen=0, ext=499mm` | **0** | **0** | **0** | 6.92 MB | 4.91 MB | `PASS` |
| `thorax_abd` | `thorax_abd_v1.glb` | 307 | 306 | `tris=6999, open=355, nm=953, degen=0, ext=555mm` | **0** | **0** | **0** | 3.49 MB | 2.75 MB | `PASS` |
| `spine_pain` | `spine_pain_v1.glb` | 153 | 152 | `tris=6606, open=446, nm=579, degen=0, ext=360mm` | **0** | **0** | **0** | 1.39 MB | 1.08 MB | `PASS` |
| `hip` | `hip_v2.glb` | 327 | 326 | `tris=6998, open=474, nm=815, degen=0, ext=467mm` | **0** | **0** | **0** | 3.74 MB | 2.93 MB | `PASS` |
| `lower_limb` | `lower_limb_v1.glb` | 203 | 202 | `tris=8999, open=110, nm=1346, degen=0, ext=841mm` | **0** | **0** | **0** | 1.87 MB | 1.45 MB | `PASS` |
| **Total (6 Pods)** | **6 Pods** | **1,990** | **1,984** | **6 Skin outer envelopes** | **0** | **0** | **0** | **21.52 MB** | **16.06 MB** | `PASS` (`fail=0`) |

---

## 2. Whole-Body Anatomical Graph, Master ID Map & Clean-Room Compliance

- [`pipeline/master_id_map.json`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/master_id_map.json): **`1,657` unique `masterId`s** (`304` cross-pod shared).
- [`public/models/anatomical_graph_v4.json`](file:///home/antigravity/sgeoffreycctang/sonobody/public/models/anatomical_graph_v4.json): **`1,990` nodes** and **`146` directed edges**; `validate_graph_and_presets.py` and `anatomy_unit.test.mjs` verify **`0` disconnected expected edges** and **Brachial Plexus max junction gap = `0.098 mm`** (`0.160 mm` at validation sampling).
- **CC-BY-NC Clean-Room Check (`provenance.json` + `rights_register.json`):** **0** Z-Anatomy `Kidney` or `Inner Ear` objects anywhere across `2,001` shipped meshes (`132` NC-guarded source objects enforced); bilateral `thorax_abd` (`kidney`, `kidney_l`, `renal_sinus_r/l`, `renal_pelvis_r/l`) and `spine_pain` (`kidney_r/l`, `renal_sinus_r/l`, `renal_pelvis_r/l`) are original Visible-Human-Female-referenced procedural meshes (`12` `original_authored_vh_reference` meshes + bilateral `perirenal_fascia_r/l`).

---

## 3. Bidirectional 5-Seam & Variable-Calibre Validation (`validate_seams_and_calibres.py`)

| Regional Seam | Shared `masterId`s | Max Min Surface Gap (`mm`) | Max Curve Endpoint Gap (`mm`) | Max Calibre Step (`mm`) | Status |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `head_face <-> neck_bp` | 96 | `0.542` | `0.000` | `0.0000` | `PASS` |
| `neck_bp <-> thorax_abd` | 75 | `1.683` | `1.082` | `0.0000` | `PASS` |
| `thorax_abd <-> spine_pain` | 61 | `0.345` | `0.000` | `0.0001` | `PASS` |
| `hip <-> spine_pain` | 52 | `0.589` | `0.000` | `0.0001` | `PASS` |
| `hip <-> lower_limb` | 37 | `1.115` | `1.473` | `2.2416` (`hip:fn` intentional flat-oval widening) | `PASS` |

- **Pre-Bake Curves ([`public/models/neurovascular_curves_v5.json`](file:///home/antigravity/sgeoffreycctang/sonobody/public/models/neurovascular_curves_v5.json)):** Audited **`735` curve structures** (`1,794` splines; `511` varying source curves + `55` reviewed profiles) with **`0` errors**.

---

## 4. Key Clinical Preset Calibration, Bilateral Organ Asymmetry & Cranial Verification

### 4.1 `ccb` Costoclavicular Block Bilateral (`48 × 50 mm`, `press = 12 mm`, `R03 PASS`)
- **Right:** `cord_depth_span = 13.9 mm`, `bp_lat_cord` `d=[18.1, 23.0] mm`, `bp_post_cord` `d=[25.0, 30.4] mm`, `bp_med_cord` `d=[27.6, 32.0] mm`, `axillary_a` `d=[21.4, 27.4] mm`, `axillary_v` `d=[14.1, 21.7] mm`, `subclavius` `d=[0.0, 15.7] mm`, `rib2` `d=[18.8, 34.1] mm`, `parietal_pleura` `d=[12.4, 46.8] mm` (`miss=[]`).
- **Left:** `cord_depth_span = 14.0 mm`, `bp_lat_cord_l` `d=[18.4, 23.5] mm`, `bp_post_cord_l` `d=[25.4, 30.8] mm`, `bp_med_cord_l` `d=[28.1, 32.4] mm`, `axillary_a_l` `d=[21.8, 27.8] mm`, `parietal_pleura_l` `d=[21.8, 43.5] mm` (`miss=[]`).

### 4.2 `qlb` & `fill_neck_bp.py` Muscle Protection (`B4`)
- [`tests/anatomy/fill_neck_bp_audit.json`](file:///home/antigravity/sgeoffreycctang/sonobody/tests/anatomy/fill_neck_bp_audit.json): `263` protected structures checked against `40` bilateral neck/shoulder growers on a `1.3 mm` grid (`growthOverlapVoxels = 0`).

### 4.3 v5.2 Diagnostic Views, Calvarial Shadowing, Organ Ablation, Ultrasound Quality & E2E (`verify_v5_viscera_cranial.py`, `verify_us_quality.py`, `verify_v4_e2e.py`)
- **`12/12` Diagnostic Views (`scaleX = 1`, `mirroredX = false`):** `head_vertex_scalp` (`13` slice structs), `head_orbit` (`42` slice structs — multi-part cornea/anterior chamber/lens/iris/sclera/retina/optic nerve/extraocular muscles/ophthalmic vessels), `head_tongue` (`59` slice structs — mandible/tongue/lingual arteries/mylohyoid/digastric), `head_transcranial` (`47` slice structs), `neck_airway` (`37` slice structs — laryngopharynx/thyroid/vocal folds/arytenoids), `thorax_cardiac` (`50`), `thorax_lung_r` (`11`), `thorax_lung_l` (`15`), `ruq_morison` (`68`), `luq_splenorenal` (`82`), `epigastric_pancreas` (`105`), `pelvis_bladder` (`28`).
- **Calvarial Shadow vs Intracranial ANATOMY (`head_transcranial`):** B-mode `top_luma = 11.7` > `bot_luma = 8.45` (`shadow_drop_luma = 3.25`, strong calvarial reflection & distal shadow), whereas `ANATOMY` mode changes `31.80%` of pixels (`mean_abs_diff = 53.70`) to reveal `brain_cerebrum_r/l`, `brain_white_matter_r/l`, `brainstem`, `thalamus_basal_r/l`, `lateral_ventricles`, `third_fourth_ventricle`, `falx_cerebri`, and `tentorium_cerebelli`.
- **Controlled Same-Pose / Same-Seed Organ Ablations (`setExcludedSids`):** `ruq_morison` (`-liver, -kidney`: `10.24%` pixels > 2 gray levels), `luq_splenorenal` (`-spleen, -kidney_l`: `11.69%`), `thorax_cardiac` (`-myocardium, -heart_*`: `6.96%`), `pelvis_bladder` (`-urinary_bladder, -prostate, -rectum`: `9.47%`).
- **Bilateral Visceral Asymmetry:** `ruq_morison` vs `luq_splenorenal` B-mode difference `24.80%` pixels > 2 gray levels (`mean_abs_diff = 21.96`).
- **B-Mode Physics (`verify_us_quality.py`):** `isbContrastDb = 5.548 dB`, `speckleVarRatio = 0.5673`, `ncc02mm = 0.9265`, `pleura` jitter `0–1`, `lMbbDeepBrightFrac = 0.0068`, `lNeurCapsuleMean = 0.01`, `l_neur` (`med=67.3, skew=0.91, tvt=2.37, hv=2.08, lf=0.0901`), `linearMedianHvAnisotropy = 2.07`, `0` console/page errors.
- **Browser E2E & Offline Standalone (`verify_v4_e2e.py`):** `R01` (`6` regions, `mean_abs_diff = 0.0`, delayed stale load dropped), `68/68` bilateral preset runs (`34` Right + `34` Left), Section 13 biomechanics (`bp_sweep_samples = 7`, `indent_diff_pct_gt2 = 42.7645`, `release_diff_pct_gt20 = 0.0`, `LIFT_OFF` `35.71 -> 4.78` luma), `10` debug modes + Exam + `layer_independence_verified = true`, SW `5.2.0` offline verified (`missing=[]`), standalone `dist/sonobody.html` = `24.26 MB` SI (`23.133 MiB`).
