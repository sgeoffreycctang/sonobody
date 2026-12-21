# SonoBody v5.3.0 Anatomical & Multimodal Validation Report

**Verification Commands (All Passed Locally — Headless SwiftShader / Node / Python):**
- `npm run test:meshes` (`node tests/anatomy/validate_shipped_meshes.mjs`): `2,405` pod structures (`2,398` closed solid non-skin + `7` skin envelopes), `29.16 MB` raw / `20.84 MB` gz (`21.21 MB` standalone gzip sum), `0` failures
- `npm run test:unit`: `43 / 43` unit & acoustic phantom tests PASS (`0` failed, `0` skipped)
- `node --experimental-strip-types --test tests/anatomy/asymmetry_and_cranial.test.mjs`: `6 / 6` asymmetry, cranial, eye/tongue & 7-pod registration tests PASS
- `/home/antigravity/.venv-sp/bin/python -u pipeline/check_topology.py --all`: `7 / 7` regional pods PASS (`0` open/non-manifold/degen non-skin)
- `/home/antigravity/.venv-sp/bin/python -u pipeline/calibrate_presets.py --all`: `38 / 38` presets PASS bilaterally (`Right` + `Left`, `miss=[]`)
- `/home/antigravity/.venv-sp/bin/python -u tests/anatomy/validate_graph_and_presets.py`: `ALL GATES PASSED (R02, R03, R04, R05 provenance & graph integrity)`
- `/home/antigravity/.venv-sp/bin/python -u pipeline/validate_seams_and_calibres.py`: `ALL 6 SEAMS & CALIBRE CHECKS PASSED` (`errors = 0`)
- `/home/antigravity/.venv-sp/bin/python -u pipeline/fetch_external_references.py --reconcile-v5`: `2,416` shipped meshes (`2,405` pod + `11` `body_shell`), `0` NC conflicts
- `python3 -u scripts/verify_us_quality.py --analysis-python /home/antigravity/.venv-sp/bin/python --stage part1` & `--stage part2`: `PASS` (`0` console/page errors)
- `python3 -u tests/integration/verify_v4_e2e.py --stage part1a` / `part1b` / `part1c` / `part2a` / `part2b` / `part3`: `PASS` (`R01 mean_abs_diff = 0.0` across 7 pods, `76/76` R+L preset runs, Section 13 biomechanics, modes/styles/SW `v5.3.0` offline/standalone `dist/sonobody.html` = `30.76 MB` SI / `29.338 MiB`)
- `python3 -u tests/integration/verify_v5_viscera_cranial.py --stage part1a` / `--stage part1b` / `--stage part2`: `PASS` (`12/12` core visceral/cranial views, calvarial shadow, `4/4` A/B organ ablations, asymmetry, cross-seam sweep, `0` page errors)

**Disclosure:** Automated geometric, acoustic phantom, and Chromium SwiftShader checks establish software build/physics/continuity consistency only. Real-device hardware bench accuracy trials (`HARDWARE VALIDATION PENDING`) and blinded clinician image/anatomical evaluation (`CLINICAL VALIDATION PENDING`) have not been executed.

---

## 1. Runtime-Decoded Shipped Mesh Validation (`R05`, `npm run test:meshes`)

Every shipped Meshopt-compressed GLB under `public/models/` was decoded via Three.js `MeshoptDecoder`, position-welded, and audited after `-vp 16` quantization (`body_shell.glb` adds `11` coarse whole-body navigator meshes including `shell_eyes` & `shell_tongue` for `2,416` total shipped meshes):

| Regional Pod | File | Structures | Closed Solid Non-Skin | Skin Mesh (`outer_envelope`) | Open Non-Skin Edges | Non-Manifold Non-Skin Edges | Degenerate Faces | Raw GLB Size | Gzip Size | Result |
| :--- | :--- | :---: | :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `head_face` | `head_face_v1.glb` | 482 | 481 | `tris=15253, open=411, nm=1912, degen=0, ext=290mm` | **0** | **0** | **0** | 4.12 MB | 2.95 MB | `PASS` |
| `neck_bp` | `neck_bp_v1.glb` | 532 | 531 | `tris=7500, open=445, nm=1238, degen=0, ext=499mm` | **0** | **0** | **0** | 6.97 MB | 4.94 MB | `PASS` |
| `thorax_abd` | `thorax_abd_v1.glb` | 366 | 365 | `tris=6999, open=355, nm=953, degen=0, ext=555mm` | **0** | **0** | **0** | 5.39 MB | 3.91 MB | `PASS` |
| `spine_pain` | `spine_pain_v1.glb` | 174 | 173 | `tris=6606, open=446, nm=579, degen=0, ext=360mm` | **0** | **0** | **0** | 1.98 MB | 1.41 MB | `PASS` |
| `hip` | `hip_v2.glb` | 351 | 350 | `tris=6998, open=474, nm=815, degen=0, ext=467mm` | **0** | **0** | **0** | 5.08 MB | 3.66 MB | `PASS` |
| `lower_limb` | `lower_limb_v1.glb` | 281 | 280 | `tris=8999, open=110, nm=1346, degen=0, ext=841mm` | **0** | **0** | **0** | 3.53 MB | 2.50 MB | `PASS` |
| `upper_limb` | `upper_limb_v1.glb` | 219 | 218 | `tris=8999, open=59, nm=1491, degen=0, ext=680mm` | **0** | **0** | **0** | 2.09 MB | 1.47 MB | `PASS` |
| **Total (7 Pods)** | **7 Pods** | **2,405** | **2,398** | **7 Skin outer envelopes** | **0** | **0** | **0** | **29.16 MB** | **20.84 MB** | `PASS` (`fail=0`) |

---

## 2. Whole-Body Anatomical Graph, Master ID Map & Clean-Room Compliance

- [`pipeline/master_id_map.json`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/master_id_map.json): **`2,004` unique `masterId`s** (`372` cross-pod shared across 7 pods).
- [`public/models/anatomical_graph_v4.json`](file:///home/antigravity/sgeoffreycctang/sonobody/public/models/anatomical_graph_v4.json): **`2,405` nodes** and **`160` directed edges**; `validate_graph_and_presets.py` and `anatomy_unit.test.mjs` verify **`0` disconnected expected edges** and **Brachial Plexus max junction gap = `0.098 mm`** (`0.160 mm` at validation sampling).
- **CC-BY-NC Clean-Room Check (`provenance.json` + `rights_register.json`):** **0** Z-Anatomy `Kidney` or `Inner Ear` objects anywhere across `2,416` shipped meshes (`132` NC-guarded source objects enforced); bilateral `thorax_abd` (`kidney`, `kidney_l`, `renal_sinus_r/l`, `renal_pelvis_r/l`) and `spine_pain` (`kidney_r/l`, `renal_sinus_r/l`, `renal_pelvis_r/l`) are original Visible-Human-Female-referenced procedural meshes (`12` `original_authored_vh_reference` meshes + bilateral `perirenal_fascia_r/l`).

---

## 3. Bidirectional 6-Seam & Variable-Calibre Validation (`validate_seams_and_calibres.py`)

| Regional Seam | Shared `masterId`s | Max Min Surface Gap (`mm`) | Max Curve Endpoint Gap (`mm`) | Max Calibre Step (`mm`) | Status |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `head_face <-> neck_bp` | 96 | `0.542` | `0.000` | `0.0000` | `PASS` |
| `neck_bp <-> thorax_abd` | 79 | `1.683` | `1.082` | `0.0000` | `PASS` |
| `neck_bp <-> upper_limb` | 50 | `0.817` | `0.000` | `0.0000` | `PASS` |
| `thorax_abd <-> spine_pain` | 67 | `0.402` | `0.000` | `0.0001` | `PASS` |
| `hip <-> spine_pain` | 60 | `0.646` | `0.000` | `0.0001` | `PASS` |
| `hip <-> lower_limb` | 37 | `1.115` | `1.473` | `2.2416` (`hip:fn` intentional flat-oval widening) | `PASS` |

- **Pre-Bake Curves ([`public/models/neurovascular_curves_v5.json`](file:///home/antigravity/sgeoffreycctang/sonobody/public/models/neurovascular_curves_v5.json)):** Audited **`830` curve structures** (`1,912` splines; `595` varying source curves + `55` reviewed profiles) with **`0` errors**.

---

## 4. Key Clinical Preset Calibration, Bilateral Organ Asymmetry & Cranial Verification

### 4.1 `ccb` Costoclavicular Block Bilateral (`48 × 50 mm`, `press = 12 mm`, `R03 PASS`)
- Verified `R03 CCB RIGHT & LEFT PASS` in [`tests/anatomy/validate_graph_and_presets.py`](file:///home/antigravity/sgeoffreycctang/sonobody/tests/anatomy/validate_graph_and_presets.py) and `calibrate_presets.py --all` (`38/38` bilateral presets `miss=[]`, including `elbow_median`, `elbow_radial`, `forearm_ulnar`, and `wrist_carpal`).

### 4.2 `qlb` & `fill_neck_bp.py` Muscle Protection (`B4`)
- [`tests/anatomy/fill_neck_bp_audit.json`](file:///home/antigravity/sgeoffreycctang/sonobody/tests/anatomy/fill_neck_bp_audit.json): `271` protected structures checked against `40` bilateral neck/shoulder growers on a `1.3 mm` grid (`growthOverlapVoxels = 0`).

### 4.3 v5.3 Diagnostic Views, Calvarial Shadowing, Organ Ablation, Ultrasound Quality & E2E (`verify_v5_viscera_cranial.py`, `verify_us_quality.py`, `verify_v4_e2e.py`)
- **`12/12` Core Visceral/Cranial Diagnostic Views (`scaleX = 1`, `mirroredX = false`) + `2` New MSK Views (`14` total):** `head_vertex_scalp` (`13` slice structs), `head_orbit` (`42`), `head_tongue` (`59`), `head_transcranial` (`47`), `neck_airway` (`38`), `thorax_cardiac` (`60`), `thorax_lung_r` (`14`), `thorax_lung_l` (`16`), `ruq_morison` (`81`), `luq_splenorenal` (`98`), `epigastric_pancreas` (`125`), `pelvis_bladder` (`38`), plus `knee_suprapatellar` and `foot_plantar` visually verified clean (`plate_v53_whole_body_msk_viscera.png`).
- **Cheek/Infratemporal US Labels & Live Hover/Tap Inspector (`plate_v53_cheek_labels_inspector.png`):** Verified live `#hud` labels (`Masseter`, `Masseter (deep)`, `Temporalis`, `Lat. pterygoid (sup.)/(inf.)`, `Med. pterygoid`, `Parotid gland`, `SMAS fascia`, `Masseteric fascia`, `Facial n. (VII)`, `TMJ disc`) plus `#usHoverTip` pixel-level readout (`Mandible · bone · 18.3 mm`).
- **Calvarial Shadow vs Intracranial ANATOMY (`head_transcranial`):** B-mode `top_luma = 11.7` > `bot_luma = 8.45` (`shadow_drop_luma = 3.25`, strong calvarial reflection & distal shadow), whereas `ANATOMY` mode changes `31.80%` of pixels (`mean_abs_diff = 53.70`) to reveal `brain_cerebrum_r/l`, `brain_white_matter_r/l`, `brainstem`, `thalamus_basal_r/l`, `lateral_ventricles`, `third_fourth_ventricle`, `falx_cerebri`, and `tentorium_cerebelli`.
- **Controlled Same-Pose / Same-Seed Organ Ablations (`setExcludedSids`):** `ruq_morison` (`-liver, -kidney`: `10.27%` pixels > 2 gray levels), `luq_splenorenal` (`-spleen, -kidney_l`: `11.69%`), `thorax_cardiac` (`-myocardium, -heart_*`: `6.96%`), `pelvis_bladder` (`-urinary_bladder, -prostate, -rectum`: `9.47%`).
- **Bilateral Visceral Asymmetry:** `ruq_morison` vs `luq_splenorenal` B-mode difference `24.78%` pixels > 2 gray levels (`mean_abs_diff = 21.99`).
- **B-Mode Physics (`verify_us_quality.py`):** `isbContrastDb = 5.548 dB`, `speckleVarRatio = 0.6047`, `ncc02mm = 0.9265`, `pleura` jitter `0–1`, `lMbbDeepBrightFrac = 0.0066`, `lNeurCapsuleMean = 0.01`, `l_neur` (`med=65.6, skew=0.94, tvt=2.26, hv=2.06, lf=0.0914`), `linearMedianHvAnisotropy = 2.07`, `0` console/page errors.
- **Browser E2E & Offline Standalone (`verify_v4_e2e.py`):** `R01` (`7` regions, `mean_abs_diff = 0.0`, delayed stale load dropped), `76/76` bilateral preset runs (`38` Right + `38` Left), Section 13 biomechanics (`bp_sweep_samples = 7`, `indent_diff_pct_gt2 = 42.7628`, `release_diff_pct_gt20 = 0.0`, `LIFT_OFF` `35.85 -> 4.78` luma), `10` debug modes + Exam + `layer_independence_verified = true`, SW `5.3.0` offline verified (`missing=[]`, `31` files, rev `2e0c554bf232`), standalone `dist/sonobody.html` = `30.76 MB` SI (`29.338 MiB`, `8` embedded GLBs = 7 pods + shell).

### 4.4 v5.4.0 Smoothed Craniofacial Skull, Showcase Phone Companion & Full Regression Verification
- **Real-Device Status:** Physical Android/iOS face tracking, WebXR Local 6-DoF ARCore drift, and webcam landmark alignment are **PENDING REAL-DEVICE HARDWARE VALIDATION**. WebXR provides visual-inertial pose only (`depthSensing: "unavailable"`), not hardware Time-of-Flight depth.
- **Craniofacial Skull Smoothing & Topology (`head_face_v1.glb` = `4.39 MB`, `482` structures):** Loop subdivision + raised bone caps (`zygomatic_bone` `1,328 -> 5,998` / `6,000` tris, `temporal_bone` `4,792 -> 6,894` / `6,888` tris, `maxilla` `3,598 -> 7,990` tris, `mandible` `6,990 -> 10,976` tris, `upper/lower_teeth` `~1,600 -> ~3,990–4,000` tris) with a strict `2 mm` bounding-box drift guard (`sphenoid_bone`, `occipital_bone`, `ethmoid_bone`, `mandible` fallback-protected). `check_topology.py head_face` PASS (`481` closed solids + skin), `npm run test:meshes` (`2,405` structures, `29.44 MB` raw / `21.07 MB` gz, `0` failures), `asymmetry_and_cranial.test.mjs` (`6/6`), `validate_seams_and_calibres.py` (`ALL 6 SEAMS & CALIBRE CHECKS PASSED`).
- **Phone Companion E2E (`verify_phone_companion.py`, `3/3` PASS):**
  - Pixel 7 Android Chrome WebXR onboarding: `initial_badge = "PHONE: NOT LINKED"`, `initial_tracking_state = "UNINITIALISED"`, `depth_source = "unavailable"`, `accepted_cal_dist_m = 0.22 m`, `region_recal_triggered = true` (after `xrRecalPending` race fixes), `link_loss_alert_s = 2.721 s` (`< 3.5 s`).
  - iPhone 14 Safari Showcase Mode: `degraded = ["no_webxr_ios"]`, touch compression slider `desktop_press_mm = 18 mm`.
  - Offline MediaPipe Face+Hand parity: `./mediapipe/face_landmarker.task` (`3,758,596 B`) and `./mediapipe/hand_landmarker.task` (`7,819,105 B`) served HTTP `200` both online and offline with `0` CDN requests and `0` errors.
- **Unit & Ultrasound Quality (`npm run test:unit`, `verify_us_quality.py`):** `59/59` unit tests passed (`0` fail). `verify_us_quality.py` (`part1 + part2`, `0` console/page errors): `isbContrastDb = 5.548 dB`, `speckleVarRatio = 0.6047`, `ncc02mm = 0.9265`, `pleura` jitter `0–1`, `lMbbDeepBrightFrac = 0.0066`, `lNeurCapsuleMean = 0.01`, `l_neur` (`med=65.6, skew=0.94, tvt=2.26, hv=2.06, lf=0.0914`), `linearMedianHvAnisotropy = 2.07`.
- **Full Browser E2E & Offline Standalone (`verify_v4_e2e.py`, stages `part1a/1b/1c/2a/2b/3` PASS):** `R01` (`7` regions, `mean_abs_diff = 0.0`, delayed stale `hip` load dropped), `76/76` bilateral preset runs (`38` Right + `38` Left), Section 13 biomechanics (`bp_sweep_samples = 7`, `indent_diff_pct_gt2 = 42.7628`, `release_diff_pct_gt20 = 0.0`, `LIFT_OFF` `35.85 -> 4.78` luma), `10` debug modes + Exam + `layer_independence_verified = true`, SW `5.4.0` offline verified (`missing=[]`, `33` files, rev `9954f4c97f66`), standalone `dist/sonobody.html` = `31.18 MB` SI (`29.731 MiB`, `8` embedded GLBs), `0` page errors.


