# Changelog

All notable changes to **SonoBody** are documented in this file.  
Live web endpoints ([Web Simulator](https://sgeoffreycctang.github.io/sonobody/), [Standalone Whole-Body `sonobody.html`](https://sgeoffreycctang.github.io/sonobody/sonobody.html), and [Phone Probe Companion `sonobody_phone_probe.html`](https://sgeoffreycctang.github.io/sonobody/sonobody_phone_probe.html)) always track the **latest tagged release** ([`v5.2.0`](https://github.com/sgeoffreycctang/sonobody/releases/tag/v5.2.0)), while full version history remains preserved under [GitHub Tags](https://github.com/sgeoffreycctang/sonobody/tags).

---

## [v5.2.0] — 2026-12-17 *(Complete Head & Neck Whole-Anatomy Reconstruction, Multi-Part Eyes/Tongue/Larynx & Organ Views UI)*

### Head & Neck Whole-Anatomy Completeness (`head_face_v1` `257 -> 482`, `neck_bp_v1` `365 -> 518`, `body_shell` `9 -> 11`)
- **Multi-Part Ocular & Orbital Architecture (`head_face`, `+40` individual orbital structures):** Replaced lumped `orbital_muscles_r/l` with bilateral multi-part globe layers (`sclera_r/l`, `cornea_r/l`, `iris_r/l`, `lens_r/l`, `anterior_chamber_r/l`, `retina_r/l`, `suspensory_lig_eye_r/l`, `eyeball_r/l`, `orbital_fat_r/l`), all 6 individual extraocular muscles (`sup/inf/med/lat_rectus_r/l`, `sup/inf_oblique_r/l`), `levator_palpebrae_r/l`, `common_tendinous_ring_r/l`, `trochlea_so_r/l`, `orbicularis_oculi_palp_r/l`, `sup/inf_tarsus_r/l`, `lacrimal_sac_r/l`, `nasolacrimal_duct_r/l`, `optic_tract_r/l`, and orbital neurovascular branches (`ophthalmic_a_r/l`, `central_retinal_a_r/l`, `lacrimal_a_r/l`, `ciliary_a_r/l`, `sup/inf_ophthalmic_v_r/l`).
- **Tongue, Oral Cavity, Salivary, Pharynx, Laryngeal Airway & Cervical Spinal Cord:** Added pink muscular `tongue`, extrinsic tongue & suprahyoid musculature (`genioglossus`, `hyoglossus`, `geniohyoid`, `stylohyoid`, `digastric_ant/post/tendon`, `mylohyoid`), salivary structures (`submand_gland`, `sublingual_gland`, `submand_duct`, `accessory_parotid`), teeth & `gingiva`, `soft_palate`/`uvula`/`palatine_tonsil`, `nasopharynx`/`oropharynx`/`laryngopharynx`, pharyngeal constrictors (`sup/mid/inf_pharyngeal_constrictor`, `palatopharyngeus`, `stylopharyngeus`), `auditory_tube`, `epiglottis`, `arytenoid_cart`, intrinsic laryngeal muscles & ligaments (`cricothyroid_m`, `thyroarytenoid_m`, `lat/post_cricoarytenoid_m`, `arytenoid_m`, `thyrohyoid_lig`, `cricothyroid_lig`, `cricopharyn_lig`, `quadrangular_mem`), and cervical spinal structures (`cervical_spinal_cord`, `cervical_spinal_roots`, `cervical_drg`, `cervical_spinal_dura`, `cervical_nuclei_pulposi`, `disc_c23/t23/t34`).
- **Fine Craniofacial/Cervical Vessels, Deep Paraspinal Muscles, Lymph Nodes, Ligaments & Whole-Body Shell:** Added `lingual_a/v`, `sup_thyroid_a/v`, `asc_pharyngeal_a`, `ant_spinal_a`, `costocervical_t`, `supreme_intercostal_a`, `post_intercostal_1/2_a`, `mid_meningeal_a`, `inf_alveolar_a`, `mental_a`, `mylohyoid_a`, `sup/inf_labial_a/v`, `buccal_a`, `deep_temp_ant/post_a`, `desc/greater_palatine_a`, `pterygoid_canal_a`, `sphenopalatine_a`, `ant/post_ethmoidal_a`, `sup_temp_frontal_a`, `chorda_tympani`, `trigeminal_roots`, `occipital_sinus`, `basilar_venous_plexus`, `intercavernous_sinus`, deep suboccipital/cervical muscles, TMJ/acromioclavicular/sternoclavicular/coracohumeral/nuchal ligaments, shoulder bursae, and cervical/facial/parotid/submandibular/submental/jugulodigastric/infraclavicular lymph nodes. Upgraded [`body_shell.glb`](public/models/body_shell.glb) (`9 -> 11` meshes, `0.38 MB`) with `shell_eyes` (`1,199` tris) and `shell_tongue` (`600` tris).

### Pipeline, Acoustics, Organ Views UI & End-to-End Verification
- **Pipeline Geometry & Seam Hardening:** Updated [`check_topology.py`](pipeline/check_topology.py), [`process_pod.py`](pipeline/process_pod.py) (top-level `keep_multi_for` + pruning `<2%`-volume decimation pinch-off fragments; `cervical_spinal_dura` cleanly `1` component `1,002` tris / `2.157 mm`), and [`author_head_face.py`](pipeline/author_head_face.py) (seam depth ramp + 1-voxel dilation on `g_ntd`; `head_face <-> neck_bp` `maxMinSurfGap = 0.542 mm`, `maxCurveGap = 0.000 mm`, `0` seam/calibre errors).
- **Acoustics, Organ Views & Layer UX:** Fixed all `MODEL` keys in [`tissueProperties.ts`](src/anatomy/tissueProperties.ts) (`0` missing models across all `1,990` regional structures), recalibrated `head_orbit` brow-lid anchor (`[-0.0304, 0.0365, 0.0811]`) and added `head_tongue` and `neck_airway` (`12` total clickable Organ Views in [`diagnosticViews.ts`](src/education/diagnosticViews.ts)), moved `gingiva`/`upper_teeth`/`lower_teeth` cleanly into `Skull & Spine` in [`regions.ts`](src/regions.ts), and exposed `window.__SP_APP` visibility/dissection/layer helpers in [`main.ts`](src/main.ts).
- **Verified Build & Test Results:** `2,001` shipped meshes (`1,990` watertight/valid pod + `11` shell, `0` topology defects, `0` CC-BY-NC conflicts across `132` NC-guarded source objects); `1,657` master IDs (`304` shared), `1,990`-node / `146`-edge graph (`BP max gap = 0.098 mm`), `735` curve structures (`1,794` splines); `npm run test:unit` (`43/43`), `asymmetry_and_cranial.test.mjs` (`6/6`), `verify_v5_viscera_cranial.py` (`12/12` diagnostic views, calvarial drop `3.25` luma, 4 organ ablations `6.96%–11.69%`, `ruq` vs `luq` `24.80%`), `verify_us_quality.py` (`contrast = 5.55 dB`, `0.2 mm NCC = 0.927`, `l_mbb deepBrightFrac = 0.0068`), and `verify_v4_e2e.py` (`68/68` bilateral presets, `R01 mean_abs_diff = 0.0`, Section 13 `42.76%` indent diff / `LIFT_OFF` `35.71 -> 4.78` luma, SW `v5.2.0` offline verified, standalone [`sonobody.html`](dist/sonobody.html) `24.26 MB` SI / `23.13 MiB`, `0` console/page errors).

## [v5.1.0] — 2026-12-16 *(Unmirrored Bilateral Viscera, Complete Skull-Base-to-Vertex Cranial/Orbital Anatomy & Organ Acoustics)*

> **Education-Only & Controller Disclosure:** SonoBody is a synthetic regional anaesthesia and pain-medicine educational simulator. Phones, WebXR 6-DoF devices, ArUco targets, and webcams operate strictly as virtual plane controllers — never diagnostic patient imaging. Physical hardware trials (`IMPLEMENTED — HARDWARE VALIDATION PENDING`) and blinded clinician evaluation (`IMPLEMENTED — CLINICAL VALIDATION PENDING`) remain pending.

### Highlights
- **Unmirrored Midline Whole-Body Coordinate Architecture (`scaleX = 1`, `mirroredX = false`):**
  - Rebuilt all `6` regional pods (`1,612` pod structures = `1,606` closed solid non-skin + `6` skin envelopes, `17.95 MB` raw / `14.01 MB` gz) plus `body_shell.glb` (`9` meshes, total `1,621` shipped meshes = `18.31 MB` raw / `14.34 MB` gz) as native bilateral meshes in a shared midline `X = 0` coordinate frame (`src/main.ts`, `src/education/presets.ts`, `pipeline/process_pod.py`), eliminating left-side organ reversal (`liver` on right, `spleen`/`stomach` on left, R 3-lobe / L 2-lobe lungs, leftward heart, aorta/IVC lateralization).
- **Complete Skull-Base-to-Vertex Cranial, Scalp, Orbital & Meningeal Anatomy (`head_face_v1.glb`, `257` structures):**
  - Reconstructed continuous vertex scalp layers (`scalp_subcutis`, `epicranial_aponeurosis`, `loose_areolar_scalp`, `pericranium`), bilateral orbits (`eyeball_r/l`, `orbital_fat_r/l`, `orbital_muscles_r/l`, `optic_nerve_r/l`), calvarial/skull-base foramina, meninges (`cranial_dura`, `falx_cerebri`, `tentorium_cerebelli`), CSF spaces/ventricles, dural venous sinuses, and bilateral brain/cerebellar/brainstem parenchyma (UW Brainder `CC BY-SA 3.0` attributed; `0` NC leaks). Added `DIAGNOSTIC_VIEWS` (`src/education/diagnosticViews.ts`) including `head_vertex_scalp`, `head_orbit`, and `head_transcranial` plus `<= 0.035 m` skin-snap guard (`src/probe.ts`).
- **Restored Thoracic, Abdominal & Pelvic Viscera (`thorax_abd`, `spine_pain`, `hip`) & Acoustic Integration (`MODEL 15..22`):**
  - Integrated myocardium + 4 chambers + pericardium, R/L lungs + bilateral parietal pleurae, diaphragm, liver + portal/hepatic vessels, gallbladder, spleen, stomach, pancreas, bowel (`MODEL 20` gas ring-down/shadow), clean-room NLM VH Female bilateral kidneys/sinuses/pelves (`12` `original_authored_vh_reference` meshes across `thorax_abd` & `spine_pain`) + Gerota perirenal fasciae (`0` Z-Anatomy `Kidney*` / `Inner Ear*` leaks), bladder, prostate, seminal vesicles, urethra, and pelvic floor.
  - Added `v5` visceral/cranial acoustic models (`src/usSim.ts`, `src/anatomy/tissueProperties.ts`) and calibrated `evalMuscleV5` (removing double-warp coordinate folding so paraspinal/truncal muscle retains crisp thin perimysial septa and `skew = 0.91` on `l_neur`).
- **Whole-Body Continuity, Calibration & Verification:**
  - Verified `6/6` pods in `check_topology.py --all`, `1,612/1,612` decoded meshes (`failures = 0`), `34/34` bilateral R+L presets (`calibrate_presets.py --all`), `5/5` bidirectional seams (`<= 1.683 mm` surf gap, `0.000 mm` `head_face<->neck_bp` curve gap, `0` errors), `BP` max junction gap `0.098 mm`, `fill_neck_bp` `218` protected structures (`growthOverlapVoxels = 0`), `43/43` unit/phantom tests, `5/5` asymmetry/cranial tests, `verify_us_quality.py` (`part1/2` `0` console/page errors, `isb` contrast `5.55 dB`, `0.2 mm NCC = 0.926`), `verify_v4_e2e.py` (`part1/2/3`, `68/68` R+L presets, SW `29` files rev `887a2c6a213a`, standalone `dist/sonobody.html = 21.40 MB`), and `verify_v5_viscera_cranial.py` (`part1/2`: `10/10` diagnostic views, calvarial shadow drop, `4/4` controlled A/B organ ablations `6.96%–11.69%`, `ruq` vs `luq` `24.80%` asymmetry, `0` page errors).

---

## [v5.0.0](https://github.com/sgeoffreycctang/sonobody/releases/tag/v5.0.0) — 2026-12-15 *(Whole-Body Atlas Sources, License Compliance, Pre-Bake Curves, `v5` Acoustics & 4-Way Matrix Verification)*

> **Education-Only & Controller Disclosure:** SonoBody is a synthetic regional anaesthesia and pain-medicine educational simulator. Smartphones, WebXR 6-DoF devices, ArUco targets, and webcams serve solely as virtual slicing-plane controllers — **not** patient imaging or diagnostic guidance. Physical hardware device trials (`IMPLEMENTED — HARDWARE VALIDATION PENDING`) and blinded clinician validation (`IMPLEMENTED — CLINICAL VALIDATION PENDING`) remain outstanding.

### Highlights
- **Z-Anatomy Source Audit, Licensing Register & External Reference Cross-Checks (`docs/RIGHTS_REGISTER.md`, `docs/BILATERAL_COVERAGE_MATRIX.md`, `docs/VISIBLE_HUMAN_CROSSCHECK.md`):**
  - Executed exact source audit on Z-Anatomy `Startup.blend` (`306,838,281 B`, SHA-256 `9f08a17ea0115fed80b2a73ecdf0a1bc2ab2f6956f37c593ce23d513ea35afcd`: `7,184` objects / `1,944` collections), reproducing `.r` keyword counts (`artery 161/107`, `vein 72/34`, `nerve 118/55`, `fascia 38/15`, total `389/211`) and `.r` curve floor statistics (`202/156/85`).
  - Removed CC-BY-NC `Kidney.r` from `pipeline/catalog_thorax_abd.py` and authored a clean-room procedural right kidney (`kidney`, `masterId: kidney_vh_r`, `provenanceClass: original_authored_vh_reference`) dimensioned to **NLM Visible Human Project** Female cryosections (`0.33 mm`, *Courtesy of the U.S. National Library of Medicine*), yielding **0 CC-BY-NC conflicts** across all `780` shipped meshes (`777` regional pod + `3` body_shell). Cross-checked upstream **HuBMAP HRA** (`CC BY 4.0`) and **Open Anatomy Project SPL Knee** (`3D Slicer License Part B`); NYSORA treated strictly as editorial-only.
- **Pre-Bake Curve Calibres, Persistent Master IDs, Omitted Structure Recovery & Seam Alignment (`docs/SOURCE_TO_RUNTIME_GEOMETRY.md`):**
  - Removed blanket `MIN_R` / `DEFAULT_MIN_R` curve radius floors across `extract_z.py`, `extract_neck_bp.py`, `extract_pod.py`, and catalogs (retaining only the `MIN_MESH_R_MM = 0.28 mm` display-triangle floor against `-vp 16` quantization collapse) and exported `306` pre-bake splines (`207` varying raw + `55` reviewed proximal-to-distal tapers + authored tubes, `696` splines total) into [`public/models/neurovascular_curves_v5.json`](public/models/neurovascular_curves_v5.json) (`2.58 MB` raw / `434 KB` gz), loaded by [`src/anatomy/localAcousticField.ts`](src/anatomy/localAcousticField.ts).
  - Recovered `+40` omitted `.r` keyword structures + `Parotid duct.r` (`218/389` `.r` matched; all `171` unmatched explicitly classified), upgraded the `GON` suboccipital plane, unified **`777` regional pod structures** (`13.84 MB` raw / `10.14 MB` gz, **`0` non-skin topology defects**) into **`634` persistent `masterId`s** (`127` cross-pod shared) via `pipeline/master_id_map.json`, and verified all `5` bidirectional inter-regional seams (`<= 0.553 mm` surface gap across top 4 seams; `hip:fn <-> lower_limb:femoral_n` `1.115 mm` documented).
- **Decoupled 3D Emphasis, `v5` Vessel/Fascia/Muscle Acoustics & Synchronised Deformed Histology (`src/usSim.ts`, `src/display.ts`, `src/anatomy.ts`):**
  - Added `?acoustics=v4|v5` switch, `evalVessel` (intima/media wall vs dynamic lumen backscatter, lateral edge shadowing & posterior enhancement), `sameVesselClass` / `isExternalVesselWall` exclusion (eliminating internal septum streaks across `subclavian_v <-> axillary_v` in `CCB`), `evalFasciaV5`, and `evalMuscleV5`.
  - Synchronised `ANAT_FS` colour histology (`src/display.ts`) with `inverseDeformWorld` + `tContext` + VH Female cryosection tones (`41.78%` shifted pixels under `8 mm` probe indent), decoupled `KHR_mesh_quantization` world-space `#ui-branch-emphasis` (`0` B-mode pixel leak across `0 → 1.5 mm` vs `5.80%` 3D canvas change), and disambiguated all `head_face` `Mandibular n. (V3)` labels (`0` generic duplicates).
- **4-Way Matrix, Continuous Sweeps & Packaging Verification (`docs/FOUR_WAY_COMPARISON.md`, `docs/CONTINUOUS_SWEEPS_REVIEW.md`, `docs/PERFORMANCE_REPORT.md`):**
  - `npm run test:unit` (`43/43`), `npm run test:meshes` (`777/777`, `0` failures), `check_topology.py --all`, `validate_graph_and_presets.py`, `validate_seams_and_calibres.py`, `trace_geometry_audit.py`, `calibrate_presets.py --all` (`34/34`), `verify_us_quality.py` (`0` errors, `NCC=0.943`, `var_ratio=0.431`), `verify_v4_e2e.py` (`part1/2/3`: `R01 0.0%` diff, `68/68` presets, SW `verified: true` across `29` files rev `7ac4bb7f048b`, `dist/sonobody.html = 15.90 MB <= 26 MB`), and `verify_4way_matrix.py` (`A/B/C/D` diffs + `9` non-preset sweeps + `5` bidirectional seams + `p50=16.6 ms / p95=16.9 ms` sweep cadence under SwiftShader).

---

## [v4.0.0](https://github.com/sgeoffreycctang/sonobody/releases/tag/v4.0.0) — 2026-12-15 *(Architecture, Physics, Topology/Graph, Calibration, Biomechanics & Verification Upgrade)*

> **Education-Only & Controller Disclosure:** SonoBody is a synthetic regional anaesthesia and pain-medicine educational simulator. Tracked phones, WebXR 6-DoF rigs, and webcams drive virtual slicing planes rather than patient imaging or raw hardware ToF depth scanning. Clinical validation (`IMPLEMENTED — CLINICAL VALIDATION PENDING`) and physical device bench trials (`IMPLEMENTED — HARDWARE VALIDATION PENDING`) remain outstanding.

### Highlights across Workstreams A–H & Review Findings `R01–R05`
- **`R01` Tissue Table Integrity & Core Contracts (`IMPLEMENTED AND VERIFIED`, Workstream A):** Replaced mutable cached regional textures with frozen FNV-1a hashed tables (`buildImmutableTissueTable`) and an independent `USSim` working GPU buffer (`0/16,384` mutated floats), fenced async loads against stale region commits (`staleGen 17` dropped), separated improper sagittal reflection (`det = -1`) from proper `SO(3)` quaternions (`src/core/coordinateFrames.ts`), and fixed `applyCleanImage`, `setContours`, and `setExamModeActive` snapshot publishing (`src/main.ts`).
- **`R02`–`R05` Whole-Body Anatomy, Topology & Graph Integrity (`IMPLEMENTED — CLINICAL VALIDATION PENDING`, Workstream B):** Audited all `717` runtime-decoded GLB structures across 6 pods (`711` watertight closed non-skin solids with `open=0, nonman=0, degen=0` + `6` explicitly classified `outer_envelope` skins; `13.39 MB` raw / `9.86 MB` gz), verified `37/37` brachial plexus junctions (`<= 0.150 mm` gap) in [`public/models/anatomical_graph_v4.json`](public/models/anatomical_graph_v4.json) (`717` nodes / `117` edges), resolved `ccb` (`R03`: `48×50 mm`, `press=12 mm`, `15.1 mm` cord span with `9/9` landmarks in slice), unified Python & TypeScript presets via [`src/education/presets_manifest.json`](src/education/presets_manifest.json) (`34/34` `miss=[]`, `68` bilateral browser runs), added selectable anatomical variants (`src/anatomy/anatomicalVariants.ts`), and audited protected `fill_neck_bp.py` compartment growth (`0` overlap voxels across `83` protected neurovascular structures). Scratch Z-Anatomy Blender re-extraction requires an external `Startup.blend` (`BLOCKED BY MISSING SOURCE DATA`).
- **Ultrasound Signal Formation & Phantoms (`IMPLEMENTED — CLINICAL VALIDATION PENDING`, Workstream C):** Extracted testable physics modules (`src/ultrasound/*`), fixed inverted `smoothstep` edge transitions near `src/usSim.ts:673`, added 3-band TGC, configurable SRI strength, tissue-locked 3D scatterers with deterministic RNG/noise toggle, `10` shader debug modes, and disabled-by-default constrained ML residual interface (`src/ultrasound/mlAdapter.ts`). Verified homogeneous Rayleigh speckle (`SNR=1.9229`), depth-dependent PSF (`0.930 mm` at `22 mm` focus), anisotropy (`-12.09 dB @ 60°`), cyst enhancement, attenuation/TGC (`-15.200 dB/cm`), bone/pleura A-lines, and `scripts/verify_us_quality.py` (`contrast=5.55 dB`, `0.2 mm NCC=0.9433`, `jitter=0`, `0` console/page errors).
- **Multimodal Tracking, Calibration & Fusion (`IMPLEMENTED — HARDWARE VALIDATION PENDING`, Workstream D):** Built multi-view camera intrinsics fitting (`heldOutRMS=0.1356 px` synthetic), independent marker scale/layout invalidation (`35/42 mm` error reduced `197.4→0.000 mm`), SVD pivot tip solver (`heldOutRMS=0.176 mm`), 6-region Kabsch/Umeyama subject registration (`0.18–0.45 mm` synthetic), explicit capability disclosure separating WebXR local 6-DoF VIO from unobserved hardware ToF (`src/core/capabilities.ts`), and 8-state time-aligned sensor fusion with bitwise-identical replay (`src/tracking/*`).
- **Biomechanics, Education & Rendering (`IMPLEMENTED — CLINICAL VALIDATION PENDING`, Workstreams E–F):** Implemented finite-footprint `ContactSolver` (`5` states, geometric indentation without false Newton force claims, `LIFT_OFF` blackout `34.41 → 4.78` luma), synchronized `C²` forward/inverse `DeformationField` (`+8 mm` indent `42.10%` shifted B-mode pixels, `0 mm` unload `0.0%` error, `detJ > 0.25`, round-trip `< 0.02 mm`), independent respiratory/cardiac/venous motion controls, 3 visual styles (`atlas`, `dissection`, `clinical`), 4-class contours, Exam Mode, continuous fractional arc-length BP sweep, and strict 3D/LabelMap layer independence.
- **Verification, Packaging & Security (`IMPLEMENTED — HARDWARE VALIDATION PENDING`, Workstreams G–H):** Delivered `docs/*.md` engineering reports, portable `verify_us_quality.py`, staged browser E2E suite (`tests/integration/verify_v4_e2e.py`), scoped `public/sw.js` with `asset_manifest.json` verification (`27` files, `rev=a01b66d5ef01`, verified offline reload), per-install `0600` TLS certificates & short-lived tokens (`serve_https.py`), shared protocol phone companion (`309.0 KB`), `RuntimeProfiler` (`4` tiers), and compact 6-pod standalone `dist/sonobody.html` (`15.49 MB`, `< 26 MB` budget).

---

## [v3.1.0](https://github.com/sgeoffreycctang/sonobody/releases/tag/v3.1.0) — 2026-12-15 *(Missing Anatomy & Small-Nerve Rebuild + Head & Craniofacial Pod)*

### Highlights
- **New `head_face` Regional Pod (`head_face_v1.glb`, `827.8 KB`, `78` watertight structures) + 8 Craniofacial Presets (34 Total Presets across 6 Pods):**
  - Added full Z-Anatomy craniofacial nerves, glands, vessels, muscles, TMJ articular disc & capsule (`tmj_capsule` authored as a thickened `0.70 mm` watertight outer dome), and cranial/maxillofacial bone surfaces.
  - Added 8 clinically calibrated craniofacial ultrasound protocols: **Greater Occipital Nerve (`gon`)**, **Supraorbital Nerve (`son`)**, **Infraorbital Nerve (`ion`)**, **Mental Nerve (`mn`)**, **Maxillary Nerve / Pterygopalatine Fossa (`max_ppf`)**, **TMJ & Auriculotemporal Nerve (`tmj_atn`)**, **Parotid Gland & Facial Nerve (`parotid`)**, and **Submandibular Gland & Lingual/Hypoglossal Nerves (`submand`)**, with superficial facial probe `press` calibrated (`2–4 mm`).
- **Missing Anatomical Structures & Small-Nerve Recovery across All 5 Existing Pods:**
  - Rebuilt **`hip_v2.glb`** (`3.35 MB`, `154` structures) with anatomically separated **Femoral nerve (`fn`)** `13.5 mm` lateral to **Femoral artery (`fa`)**, thickened **`fascia_iliaca`** (`0.64 mm`), and **`fascia_lata`** (`0.98 mm`).
  - Expanded small-nerve extraction, authoring, and preset framing across `neck_bp_v1.glb` (`180` structures), `thorax_abd_v1.glb` (`120` structures), `spine_pain_v1.glb` (`91` structures), and `lower_limb_v1.glb` (`94` structures) — recovering `suprascap_n` (`ssb`), `radial_n` (`axb`), `saphenous_n` in adductor canal (`acb`), thoracic pectoral/long-thoracic/intercostal/dorsal-rami nerves, lumbar/sacral articular branches, and genicular nerves.
- **Small-Nerve B-Mode Visibility, Ranking & Whole-Body Integration:**
  - Upgraded small-nerve B-mode contrast, `RANK.articular_nerve` priority, short-label map (`SHORT`), bilateral **Right / Left Side** mirroring, **Body Scan** Webcam/CV & synthetic craniofacial calibration (Nasion/Glabella + Mastoid/Tragus ToF anchors), **Phone Probe Companion (`294.9 KB`)**, `ServiceWorker` PWA cache (`sonobody-v3.1.0`), and compact **6-Pod Whole-Body Standalone `sonobody.html` (`14.53 MB`)**.

---

## [v3.0.0](https://github.com/sgeoffreycctang/sonobody/releases/tag/v3.0.0) — 2026-12-14 *(Ground-Up Ultrasound Simulation Engine & Thin-Fascia / 3D-Fibre Geometry Rebuild)*

### Clinical Sonographic Fidelity, Quantitative Open-Source Corpus Calibration & Thin-Sheet Anatomy

#### Rebuilt & Added
- **Multi-stage coherent + diffuse WebGL2 ultrasound engine (`src/usSim.ts`, `src/tissues.ts`, `src/display.ts`)**:
  - Added 3D noise domain-warped tissue resolution (`SLICE_FS`), boundary distance & normal field (`CONTEXT_FS` / `rtContext`), and 3-MRT microstructure field (`TISSUE_FIELD_FS` / `rtPlaneField`) with `worleyGrad` directional lamellae (`o2`: `lamAmp`, `lamN`, `cohW`) for wavy subcutis retinacula cutis, pennate/transverse muscle perimysium, automatic ~0.35 mm epimysium rims, honeycomb peripheral nerves, and laminar aponeuroses.
  - Added directional lamellar projection + vessel/nerve lateral refractive dropout shadows + near-wall vessel lumen reverberation in `SCATTER_FS`, probe-aware gradient-tensor `SRI_FS` (`rtEnvRaw -> rtEnv`), clinical S-curve LUT in `sonoAt` / `__spStats`, and `'fibre'` / `'lamella'` shader debug modes.
  - Empirically benchmarked spatial compounding modes (`off`, `medium`, `high`), shipping **3-angle `'medium'` power-mean (`p = 1.35`) compounding** as the clinical default matching both linear (`hv_ratio = 2.15`, `spk_ar = 2.98`, `line_frac = 0.052`, `psd_slope = -2.97`) and convex (`median = 57.9`, `p95 = 145.3`, `skew = 1.27`, `tone_vs_texture = 2.17`) distributions of the 36-image open-source clinical corpus.
- **Ground-up thin-fascia & 3D-fibre geometry pipeline (`pipeline/sheet_utils.py`, `pipeline/fill_pod.py`, `pipeline/pack_glb_with_fibres.py`)**:
  - Replaced bloated voxel-SDF fasciae (`2.2–4.5 mm`) and collapsed sheet shards (`5–31 mm`) with manifold mid-surface simplification + normal extrusion across all 4 regional pods (`0.37–0.95 mm`, `0` open / `0` non-manifold edges across all 429 non-skin meshes).
  - Preserved non-zero `TEXCOORD_0`/`TEXCOORD_1` 3D muscle and nerve fibre fields across all 5 pods via exact 1/32 binary-fraction quantization + `gltfpack -kv` (`414` fibrous primitives).
  - Added geodesic compartment muscle growth across `thorax_abd`, `spine_pain`, and `lower_limb` (`fill_pod.py`), restored upper-thoracic `trapezius_desc` for the `esp` 3-muscle stack (`src/probe.ts`, `src/regions.ts`), and hollowed the popliteal sciatic paraneural sheath (`vl_paraneural`, `0.52 mm`).

---

## [v2.1.0](https://github.com/sgeoffreycctang/sonobody/releases/tag/v2.1.0) — 2026-12-14 *(Ultrasound Physics Overhaul, Spatial Compounding, Manifold Topology Gate & Code Review Fixes)*

### Realistic Ultrasound Acoustics, Zero Foramen/Pleura Aliasing & Manifold CI Gate

#### Fixed & Improved
- **Ultrasound Simulation Physics (`src/usSim.ts`, `src/tissues.ts`, `src/display.ts`, `src/labelmap.ts`, `src/main.ts`, `src/probe.ts`):**
  - **Nonzero-Winding Stencil Slicer & Two-Stage Plane-Space Pipeline:** Replaced first-hit containment with nonzero-winding stencil (`BackSide` color pass) in `LabelMap` and introduced 3-slice elevation partial-volume averaging (`-dE, +dE, 0`) smoothed via separable 7×7 Gaussian passes (`SMOOTH_H`/`V`) into `TISSUE_FIELD_FS`, eliminating spinal foramen blowout streaks and multi-component holes.
  - **High-Fidelity Multi-Angle Spatial Compounding (`compoundMode = 'high'` default):** Added beam-steered spatial compounding (`[-10°, +10°, -5°, +5°, 0°]` on linear/hockey probes, `[-6°, +6°, 0°]` on convex probes with aperture feathering, cleanly parameterized for future Settings toggles), cutting homogeneous thyroid speckle variance by ~35% (`var_ratio = 0.655`) and softening bone/needle off-axis speculars.
  - **Analytic Pleural Reflector & Interface Loss:** Added dedicated 1D `PLEURA_FS` first-crossing search gated by bone shadows to eliminate pleural staircase aliasing and render sharp sliding pleural lines, depth-relative `k·d_p` A-lines, delayed interface transmission loss (`-20·log10(1-R²)`), curved convex pitch/focus diffraction scaling, and laterally blurred `SHADOW_BLUR_FS` beam shadows.
  - **Calibrated Tissue Contrast & Continuous Probe-Coherent Speckle:** Calibrated acoustic gains (`ifGain = 1.0`) yielding `8.4 dB` fat–muscle contrast (`fat_mean = 0.310`, `mus_mean = 0.180`), `-11` to `-16 dB` hypoechoic `C5–C7` roots, non-clipping fascia (`p95 = 0.520`), separated baseband speckle vs. zero-phase Gaussian specular PSFs, continuous `cnoise3` probe-coherent speckle (`NCC = 0.916` over `0.2 mm` probe translation), and depth-dependent receiver thermal noise floor.
  - **Clinical ISB Orientation & GPU Debug Views:** Calibrated default **ISB** to clinical **MEDIAL Left / LATERAL Right** with crisp `C5–C7` roots, `Ant. scalene` / `Mid. scalene` (`orderBoost` label tie-breaking), and lateral-to-medial needle path; exposed GPU diagnostic views (`impedance`, `atten`, `reflectivity`, `label`) via `window.__SP_APP.debug`.
- **Manifold 3D Mesh Topology Gate (`pipeline/check_topology.py`, `pipeline/process_neck_bp.py`, `pipeline/process_pod.py`, `pipeline/author_*.py`):**
  - Enforced zero open boundaries (`open = 0`), zero non-manifold edges (`nonman = 0`), positive signed volume, and clean component bounds across all 428 rebuilt non-skin structures across `neck_bp_v1.glb` (`3.73 MB`), `thorax_abd_v1.glb` (`1.44 MB`), `spine_pain_v1.glb` (`0.61 MB`), and `lower_limb_v1.glb` (`0.82 MB`), shrinking the offline whole-body standalone [`sonobody.html`](https://sgeoffreycctang.github.io/sonobody/sonobody.html) from `18.09 MB` to `16.24 MB`.
- **Code Review Fixes & Quality Regression Gate (`scripts/verify_us_quality.py`):**
  - Unified `HASH_GLSL` (`pcg3d`/`hash3`) across `usSim.ts` and `display.ts`, removed redundant per-frame `LabelMap` slice renders and double TGC, encoded 16-bit structure IDs (`id & 255`, `id >> 8`) + synthesized `parietal_pleura` HUD anchor, reset GL color/depth/stencil masks around clears, and added automated P2-14 image-quality verification (`scripts/verify_us_quality.py`).

---

## [v2.0.0](https://github.com/sgeoffreycctang/sonobody/releases/tag/v2.0.0) — 2026-12-14 *(Complete 5-Pod Whole-Body Atlas — 26 Live Regional & Pain Blocks)*

### Thorax & Abdomen, Lumbar Spine & Chronic Pain, and Lower Limb Pods

#### Added
- **3 New Zero-Open-Boundary Z-Anatomy Pods (`non_watertight_non_skin = 0` across all structures):**
  - **`thorax_abd_v1.glb`** (`110` structures, `293,079` tris, `1.53 MB` gltfpack): sternum/ribs 1–12/T3–L5 vertebrae, chest & abdominal wall muscles, liver, right kidney, watertight `lung_sup`/`lung_mid`/`lung_inf`, conformal `parietal_pleura`, synthesized `ant_rectus_sheath`, `post_rectus_sheath`, `peritoneum`, thoracolumbar fasciae, intercostal & abdominal wall nerves/vessels.
  - **`spine_pain_v1.glb`** (`73` structures, `138,289` tris, `0.75 MB` gltfpack): bilateral lumbar–sacral anatomy (`T12–L5`, sacrum, coccyx, bilateral ilia, SI & spinal ligaments, paraspinal & gluteal musculature) plus authored CSF `thecal_sac`, outer hyperechoic `spinal_dura`, dorsal hiatus `sacrococcygeal_lig`, bilateral `cauda_equina`, `l4_medial_branch`, and `l5_dorsal_ramus`.
  - **`lower_limb_v1.glb`** (`76` structures, `193,455` tris, `0.99 MB` gltfpack): femur, patella, tibia, fibula, talus, calcaneus, thigh/calf/ankle muscles, knee capsule & menisci, ankle retinacula, authored `vasoadductor_mem` (adductor canal roof), `nvm` (nerve to vastus medialis), and `vl_paraneural` (Vloka figure-8 paraneural sheath).
- **15 Newly Calibrated Core Regional & Pain Presets (`src/probe.ts`, `src/tissues.ts`, `26` total presets):**
  - *Thorax & Abdomen (`6`):* **`PECS`** (PECS I & II over 4th rib & pleura), **`SAP`** (Mid-axillary latissimus/serratus over ribs 5–6 & pleura), **`ESP`** (T5 TP thoracic erector spinae), **`TAP`** (3-muscle abdominal wall triad), **`RSB`** (Rectus abdominis + anterior/posterior sheaths + linea alba), **`QLB`** (L3 Shamrock sign with thoracolumbar fasciae & psoas).
  - *Spine & Chronic Pain (`4`):* **`NEUR`** (Paramedian sagittal oblique L3–L4 interlaminar window showing `Lig. flavum` + `Spinal dura` Posterior Complex over anechoic `Thecal sac (CSF)` & `Cauda equina`), **`L-MBB`** (L5 SAP–TP groove), **`SIJ`** (Posterior PSIS–sacrum cleft & ligament), **`CAUDAL`** (Sacral cornua "frog sign" & `Sacrococcygeal lig.`).
  - *Lower Limb (`5`):* **`ACB`** (Adductor canal with `Vastoadductor m.`, `Saphenous n.`, `NVM` & `Femoral a./v.`), **`POP`** (Popliteal sciatic bifurcation inside `Vloka's paraneural sheath`), **`iPACK`** (Distal femur / posterior capsule–popliteal interspace), **`PTN`** (Medial malleolus tibial nerve + posterior tibial a./v.), **`DPN`** (Anterior ankle crease deep fibular nerve + anterior tibial a.).
- **5-Pod UI, CV, WebXR & Offline Standalone Bundle:**
  - Expanded `#regionTabs` (`src/main.ts`, `src/regions.ts`, `src/style.css`) with all 5 region pods + Whole Body Overview (`26 Core Blocks Live`), added `classifyRegionZone` across all 5 pods in `src/bodyScan.ts` + `src/phoneProbe.ts`, updated `scripts/build_phone_companion.py`, updated `public/sw.js` (`sonobody-v2.0.0`), and packed all 6 models into offline [`sonobody.html`](https://sgeoffreycctang.github.io/sonobody/sonobody.html) (`18.09 MB`).

---

## [v1.1.2](https://github.com/sgeoffreycctang/sonobody/releases/tag/v1.1.2) — 2026-12-09 *(M2 iPad 60 fps Performance, Frontal Upper-Body CV & Left SCB Fix)*

### Smooth 60 fps Tablet Performance, Reliable Frontal Upper-Body CV & Exact Left SCB Alignment

#### Fixed & Improved
- **60 fps Tablet & Mobile GPU Performance Overhaul (`src/usSim.ts`, `src/labelmap.ts`, `src/display.ts`, `src/anatomy.ts`, `src/main.ts`):**
  - Eliminated 60 Hz shadow-map re-renders (`shadowMap.autoUpdate = false` on demand, `1024×1024`), switched opaque pod meshes to `THREE.FrontSide` when cross-section cut is inactive, and converted `body_shell` skin to lightweight `MeshStandardMaterial` (hiding thoracic `shell_lungs` outside Whole Body overview).
  - Reduced per-slice `LabelMap` overhead (`512×512` `HalfFloatType`, single-attachment shader for bones, tight oriented slice-box culling) and introduced a `SLICE_FS` 2D acoustic cache pass inside [`USSim`](src/usSim.ts) (turning ~132 `RGBA32F` texture fetches/sample in `SCATTER_FS` into a single `sliceAt()` fetch).
  - Cached the rendered ultrasound panel in [`USDisplay.renderCached`](src/display.ts) so 3D camera orbits blit cached pixels without re-running `anatomyAt()`, separated pleural sliding animation cadence (`>= 220 ms`, paused during active orbit/drag), throttled label readbacks (`90 ms`), and capped touch-tablet `DPR` to `1.5`.
- **Reliable Frontal Upper-Body Webcam Recognition (`src/poseWorker.ts`, `src/bodyScan.ts`, `src/phoneProbe.ts`):**
  - Defaulted Safari/iPadOS WebKit to CPU MediaPipe WASM in [`PoseWorkerClient`](src/bodyScan.ts) with runtime `GPU -> CPU` fallback in [`poseWorker.ts`](src/poseWorker.ts) and main-thread CPU fallback if Worker creation fails.
  - Updated `isBiomUpright` and [`BodyHipMapper.estimate`](src/bodyScan.ts) for close-up frontal head-and-shoulders framing (`maxShY = 0.96`, real-face skip on `detectHeadlessTorso`, head + single-shoulder mirroring across nose/eyes/ears, inter-ear / eye-to-shoulder scale floor, off-screen hip synthesis, `0.034 m` cranial clavicle lift for sternal notch & acromion, and raised-wrist caudal probe-tip estimation).
  - Replaced the single `#ppModeBtn` toggle with a clear two-button segmented control (`🧍 Body Scan` / `🖥 Desk`) plus telemetry & canvas reminders in [`HostPhoneTracker`](src/phoneProbe.ts) so users never inadvertently flip into Desk mode.
- **Exact Left `SCB` Supraclavicular Pose & Network-First PWA Updates (`src/probe.ts`, `src/phoneProbe.ts`, `public/sw.js`):**
  - Added [`ProbePose.resolveAnchorSurface`](src/probe.ts#L533) and guarded IMU-only / `tare()` updates with `hasGoalSurface` in [`HostPhoneTracker`](src/phoneProbe.ts) so `SCB` preserves its oblique supraclavicular beam (`Subclavian a.`, `1st rib`, `Sup. trunk`, `Parietal pleura`) without jumping onto the protruding `5th rib` / chest wall.
  - Unified Left/Right lateral `horiz.x * sideSign` orientation across `setBodySurfacePose` and `handleXr6Dof`.
  - Updated [`public/sw.js`](public/sw.js) (`sonobody-v1.1.2`) to serve HTML/JS/CSS/JSON app-shell files network-first so devices receive releases immediately without manual cache clearing.

---

## [v1.1.1](https://github.com/sgeoffreycctang/sonobody/releases/tag/v1.1.1) — 2026-12-09 *(Nerve Sheath, Epineurium & Honeycomb Fascicle Upgrade)*

### Eliminated Vessel-Like Nerves & Hollow Double-Walled Nerve Sheaths

#### Fixed & Improved
- **Solid Cross-Woven Collagen Fasciae (`MODEL.FASCIA = 14`, `src/tissues.ts`, `src/usSim.ts`, `src/display.ts`, `pipeline/process_neck_bp.py`):**
  - Replaced `MODEL.FIBROUS` on sheet fasciae (`inv_cerv_fascia`, `prevert_fascia`, `clavipect_fascia`, `fascia_lata`, `fascia_iliaca`, `brachial_fascia`, `pec_fascia`, `deltoid_fascia`) — whose missing `fiber` attribute had crushed interior backscatter via `pow(perp, 3.0)` into hollow double-walled "tram-track" vessels — with solid `~1.0 mm` watertight SDF shells (`thin_shell=True`), populated vertex tangent vectors (`tube_fibre`), and dedicated isotropic cross-woven collagen scatter (`MODEL.FASCIA`, `mean = 0.50–0.66`).
- **360° Collagenous Epineurial Collar & Paraneural Sheath Halo (`src/usSim.ts`):**
  - Added multi-radius `idOnly` boundary sensing (`epiW`) across all nerves, roots, trunks, and cords (`isNerveModel`) to render a continuous **360° bright collagenous epineurial rim** (retaining inter-neural septa between adjacent roots/trunks, without lateral wall dropout).
  - Added surrounding paraneural / interscalene connective-tissue sheath stroma (`isNerveAt` neighborhood blend outside blood vessels) while keeping `artery`/`vein` lumens velvety black (`p50 = 0.00`).
- **Solid Hypoechoic `C5–C7` Roots & Oligofascicular "Bunch of Grapes" Trunks (`src/tissues.ts`, `src/usSim.ts`, `src/probe.ts`):**
  - Raised proximal root core echogenicity (`bp_c5..c7`, `phrenic_n` `MODEL.ROOT` `p50 = 0.38`) with faint endoneurial septation so interscalene roots read immediately as solid neural tissue distinct from adjacent jet-black `IJV`/`EJV` (`p50 = 0.00`).
  - Converted `bp_sup_trunk`, `bp_mid_trunk`, `bp_inf_trunk`, and divisions to elongated oligofascicular `MODEL.NERVE` honeycomb ("bunch of grapes") and refined `SCB` (`Subclavian a.` + `Sup./Mid./Inf. trunk` on bright `1st rib` over unshadowed `Parietal pleura` & `Lung A-lines`) and `ISB` (`+3 mm` cranial groove slice avoiding tangential `trans_cerv_a` cut; `ejv` labeled).
- **Crisp Cylindrical Peripheral Nerve Honeycomb (`CCB`, `AXB`, `FEM`):**
  - Reduced Worley domain warp to `22%` and tightened perineurial septum width (`0.115`) across `Axial`/`Radial`/`Median`/`Ulnar`/`Musculocutaneous`/`Femoral` nerves so dark-gray fascicular dots remain crisp beneath the lateral PSF inside bright epineurial rings (`173` watertight structures, `4.9 MB` `neck_bp_v1.glb`, `14.55 MB` standalone `sonobody.html`).
- **Exact Bilateral `Right ↔ Left` `LabelMap` & Sweep Mirroring (`src/main.ts`) & WebXR Keepalive Deadband (`src/phoneProbe.ts`):**
  - Removed the redundant manual triangle index winding swap inside [`syncPodLaterality`](src/main.ts#L318) (since `THREE.WebGLRenderer` already toggles `gl.frontFace(gl.CW)` when `matrixWorld.determinantAffine() < 0`), fixing `Left` `SCB` and 3D lighting normal inversion, and mirrored `slide`/`rotate`/`tilt` sweep signs for `activeSide === 'left'` inside [`applySweep`](src/main.ts#L1083).
  - Added a motion deadband inside `HostPhoneTracker.handleXr6Dof` (`src/phoneProbe.ts`) matching the IMU & CV deadbands so identical 500 ms companion WebXR keepalive packets refresh connection timestamps without re-triggering redundant GPU `runSim()` frames.

---

## [v1.1.0](https://github.com/sgeoffreycctang/sonobody/releases/tag/v1.1.0) — 2026-12-09 *(Ultrasound Physics & Cervical Sonoanatomy Overhaul)*

### Elimination of Linear/Phantom Artefacts, Clinical Echogenicity Recalibration & 100% Watertight Cervical/Neck 3D Anatomy

Comprehensive acoustic simulation and cervical 3D mesh overhaul validated quantitatively (`__spStats()`) and visually against clinical transverse cervical ultrasound references (`NYSORA` / clinical IJV–CCA–Thyroid–SCM–LN views).

#### Fixed & Improved
- **Zero Off-Plane Phantom Projections (`src/labelmap.ts`, `src/usSim.ts`, `pipeline/process_neck_bp.py`):**
  - Encoded out-of-plane ray distance `zDist = gl_FragCoord.z * 0.45` inside `LabelMap` (`o0.y = 1.0 + zDist`) and gated unmatched one-sided back-face hits in `boneAt`, `resolve`, and `idOnly` to `< 6 mm` from the active scan plane — completely eliminating off-plane thoracic `Parietal pleura` bands and open-end `Trachea` polygon silhouettes from projecting onto cervical neck slices.
  - Enforced **100% closed hole-free watertightness across all 172 non-skin structures** (`non_watertight_non_skin = 0`) in [`public/models/neck_bp_v1.glb`](public/models/neck_bp_v1.glb) (`173` structures, `1.03M` triangles, `4.8 MB`, keeping complete whole-body offline `sonobody.html` compact at `14.44 MB`), replacing Blender `SOLIDIFY` self-intersecting creases on cervical fasciae with clean non-self-intersecting SDF shells (`~1.0 mm` thin for `inv_cerv_fascia` and `clavipect_fascia`) and subdividing `C1–T4` vertebrae so transverse processes render as smooth curved cortical arcs instead of flat polygon facets.
- **Elimination of Linear Voronoi Grid Lines & 360° Specular Vessel Rings (`src/usSim.ts`):**
  - Replaced unwarped 3D Euclidean Voronoi plane bisectors (`F2 - F1 = 0`, which slice into 2–4 cm ruler-straight white lines) with 3D multi-frequency organic domain warping (`vnoise3s`, `warp3`) and broken wavy perimysial `septumR` modulation across skeletal muscle and areolar connective tissue.
  - Replaced `dif = max(ta.w, tb.w)` with `dif = min(ta.w, tb.w)` alongside an 8-tap multi-scale Sobel impedance normal estimator so smooth arterial/venous endothelium exhibits realistic lateral wall dropout instead of 360° white cartoon rings.
  - Added element-pitch-aware lateral PSF floors (`0.22 mm` linear/hockey, `0.36 mm` convex) for horizontally coherent B-mode speckle and replaced the `0–1.6 mm` solid white top bar with a 2-layer non-clipped epidermis/dermis + laminar subcutis profile.
- **Complete Cervical & Interscalene 3D Sonoanatomy (`pipeline/catalog_neck_bp.py`, `author_neck_bp.py`, `fill_neck_bp.py`, `src/probe.ts`, `src/regions.ts`):**
  - **Paratracheal Thyroid Lobes & Tracheal Isthmus (`thyroid_gland`):** Sculpted full C5–C7 paratracheal lobes + anterior tracheal-ring-2–4 isthmus abutting the medial carotid sheath with `0.8 mm` SDF clearance around a closed D-shaped `trachea`.
  - **Elliptical Anterolateral `IJV` & Jugular Chain Lymph Nodes (`ln_ijv`, `Lymph nodes` layer):** Sculpted compressible oval/teardrop `IJV` anterolateral to round `CCA` beneath `SCM`, plus 8 cervical/supraclavicular/axillary lymph node structures (`Cervical LN`, `Jugular LN`, `Supraclav. LN`, `Axillary LN`) with hypoechoic cortex and subtle central echogenic hilum.
  - **True Short-Axis "Traffic-Light" `ISB` & Panoramic `L12-5` Sweep (`src/probe.ts`):** Oriented the `ISB` target plane orthogonal to the descending C5–C7 root axis (producing three round hypoechoic C5/C6/C7 root circles stacked between Anterior and Middle scalene beneath thin Prevertebral fascia strictly posterior to the carotid sheath), while Step 1 (`t = 0.0`) frames a pure horizontal transverse C6 cervical view (`SCM`, oval `IJV`, `Cervical LN`, `CCA`, `Thyroid gland`, `Sternohyoid`, `Trachea`). Refined `SCB` to expose both the 1st-rib corner pocket and unshadowed shimmering `Parietal pleura` + `Lung (A-lines)`.
  - **Z-Anatomy Tendon Over-Tag Capping (`NECK_TENDON_CAP`):** Eliminated false mid-belly white tendon patches inside `SCM` and cervical strap/scalene muscles.
- **Clinical Echogenicity & RF Envelope Calibration (`src/tissues.ts`, `src/usSim.ts`, `src/display.ts`):**
  - Normalized RF pulse-energy envelope (`0.30×`), lowered display electronic noise floor from `-49 dB` to `-69 dB` (`0.00035`), raised `uTGC` to `0.70`, added `MODEL.ROOT = 13` for oligofascicular proximal spinal roots/trunks, and calibrated tissue backscatter to clinical grayscale targets:
    - **Vessels (`IJV`, `CCA`):** `mean = 0.02–0.03, p50 = 0.00` (velvety black anechoic lumen + posterior acoustic enhancement)
    - **Proximal `C5–C7` Roots:** `p50 = 0.07` hypoechoic core + `p95 = 0.45` thin epineurial rim
    - **Cervical Lymph Nodes (`LN`):** `mean = 0.14` hypoechoic cortex + subtle hilar echo
    - **Skeletal Muscle (`SCM`, Scalenes):** `mean = 0.16, p50 = 0.16` dark fascicles + `p95 = 0.36` wavy perimysium
    - **Thyroid Parenchyma (`GLAND`):** `mean = 0.30, p50 = 0.31` homogeneous fine ground-glass (distinctly brighter than `SCM`, darker than specular fascia)
    - **Fascia / Carotid Sheath / Tracheal Ring / Bone Cortex:** `mean = 0.33, p95 = 0.56–0.87` angle-dependent specular reflections.

---

## [v1.0.0](https://github.com/sgeoffreycctang/sonobody/releases/tag/v1.0.0) — 2026-12-08 *(Initial Whole-Body Release)*

### Whole-Body Regional Sonoanatomy Framework: Neck, Brachial Plexus & Shoulder Pod + Core Supine Hip & Pelvis Pod + Dynamic Right ↔ Left Mirroring

Migrated and evolved from `sonopelvis-v2` (`v2.6.0`) into a modular whole-body ultrasound simulator built directly from Z-Anatomy (`Startup.blend`), prioritizing upper-body webcam visibility and core anterior/supine regional anesthesia blocks first (deferring posterior/interventional spine & chronic pain procedures to Phase 3).

#### Added
- **Unified Whole-Body Shell & Modular Pod Loader (`pipeline/build_body_shell.py`, `src/regions.ts`, `src/main.ts`):**
  - Built [`public/models/body_shell.glb`](public/models/body_shell.glb) (`305 KB`, `34,999` skeleton tris, `5,999` lung context tris, `28,000` skin envelope tris) providing a full-body 3D mannequin frame (`🧍 Whole Body` overview camera at `2.25 m`) with background anatomical context behind focused region pods.
  - Added on-demand streaming (`fetch`) with idle prefetching for regional pods + a roadmap for upcoming pods (*Thorax & Abdomen* in Phase 2, *Spine & Chronic Pain* and *Lower Limb* in Phase 3).
- **Pod 1 — Neck, Brachial Plexus & Shoulder (`pipeline/catalog_neck_bp.py`, `extract_neck_bp.py`, `author_neck_bp.py`, `fill_neck_bp.py`, `process_neck_bp.py`):**
  - Built [`public/models/neck_bp_v1.glb`](public/models/neck_bp_v1.glb) (`3.3 MB`, `680,718` triangles, `165` structured clinical meshes, `21` anatomical landmarks) covering C1–T4, trachea/thyroid, clavicle/1st–5th ribs, scapula, humerus, cervical apex lung/pleura, and complete brachial plexus from C5–T1 roots to terminal forearm nerves.
  - Authored discrete "traffic-light" stacked C5/C6/C7 interscalene roots, lateral & medial cords, phrenic nerve, superficial cervical plexus, prevertebral fascia, and an SDF cervical/apical parietal pleura dome over the superior right lung lobe.
  - Added **7 Core Upper-Body Regional Block Presets (`src/probe.ts`):**
    1. **`ISB`** — Interscalene Brachial Plexus (`L15-7` Hockey 13 MHz)
    2. **`STB`** — Superior Trunk Block (`L12-5` Linear)
    3. **`SCB`** — Supraclavicular Brachial Plexus / Corner Pocket (`L12-5` Linear)
    4. **`CCB`** — Costoclavicular / Infraclavicular Brachial Plexus (`L12-5` Linear)
    5. **`AXB`** — Axillary Brachial Plexus (`L12-5` Linear, 4 terminal nerves)
    6. **`SCP`** — Superficial Cervical Plexus (`L15-7` Hockey 13 MHz)
    7. **`SSB`** — Suprascapular Nerve Block (`L12-5` Linear, superior fossa)
- **Pod 2 — Hip & Pelvis Core Supine Blocks (`src/probe.ts`):**
  - Focused Pod 2 on the 4 core supine anterior regional blocks ideal for front-facing webcam & 6-DoF tracking: **`PENG`**, **`I-FICB`**, **`S-FICB`**, and **`FEM`**, while keeping **`hip_v2.glb`** (`7.6 MB`) cached offline.
- **Extended Acoustic Physics & Third `L15-7` Hockey-Stick Array (`src/tissues.ts`, `src/anatomy.ts`, `src/usSim.ts`, `src/labelmap.ts`, `src/main.ts`):**
  - Added `MODEL.LUNG` (`10`), `MODEL.AIRWAY` (`11`), and `MODEL.GLAND` (`12`) micro-scatter models producing horizontal A-line pleural reverberations, respiratory sliding shimmer on `SCB`/`CCB` (gated by GPU frame budget), tracheal air reverberation artifact, homogeneous thyroid parenchyma, and hypoechoic proximal oligofascicular C5–C7 nerve roots.
  - Added `PROBES.hockey` (`13.0 MHz`, `2.5 cm` footprint width) with bespoke 3D hockey-stick transducer geometry (`src/probe.ts`) and dynamic `LabelMap.setEntries` / `USSim.updatePod` switching without GPU target leaks.
- **Dynamic Right ↔ Left Laterality Switch (`#sideBtn` in `src/main.ts`):**
  - Dynamically mirrors the active pod's X geometry, surface normals, fiber tangent UVs (`uv.x`), triangle winding order (preserving `LabelMap` `gl_FrontFacing` containment with determinant `+1`), world offset, and ultrasound screen orientation (`MEDIAL`/`LATERAL`) in real time with zero duplicate GLBs stored.
- **Pre-Scan Patient Positioning & 6-DoF ToF Calibration Sync (`src/regions.ts`, `src/main.ts`, `src/phoneProbe.ts`, `scripts/build_phone_companion.py`, `src/bodyScan.ts`):**
  - Added a persistent `#posBanner` warning card on desktop, `.pp-pos-box` inside `Phone & Vision`, and `#arPosGuide` on the mobile WebXR ARCore companion synced over `BroadcastChannel` and PeerJS (`host_cal_guide`) **before** starting 6-DoF ToF calibration (e.g., *Abduct Arm 90° + Flex Elbow 90° BEFORE Calibration* for `AXB`, *Turn Head 35° Contralaterally* for `ISB`).
  - Generalized `HostPhoneTracker.handleXr6Dof` and `BodyHipMapper.projectToActiveSkin` across both upper-body (`Sternal Notch → Right/Left Acromion or Coracoid Process`) and pelvic (`Right/Left ASIS → Pubic Symphysis`) workflows, including upper-body neck/clavicle/axilla AR skeleton overlays (`drawBodyAROverlay`).
- **Offline `ServiceWorker` PWA Cache + Complete Whole-Body Standalone HTML (`public/sw.js`, `scripts/build_standalone.py`):**
  - Added `public/sw.js` (`sonobody-v1.0.0`) caching all 3 GLBs (`body_shell.glb`, `neck_bp_v1.glb`, `hip_v2.glb`), manifests, MediaPipe runtime, and companion HTML (`✓ Offline Ready`).
  - Updated `scripts/build_standalone.py` and `⬇ Save HTML` to bundle all pods (`body_shell`, `neck_bp_v1`, `hip_v2`) into a single self-contained `dist/sonobody.html` (`12.78 MB`) that runs 100% offline.

---

### Prior Foundation (`sonopelvis-v2` Lineage)
Built atop the validated GPU acoustic engine, flipped anti-bloom `#d4dae0` S25 companion UI, unit-quaternion SLERP IMU smoothing, `1280×720` / `360×360` ROI ArUco detection, Chrome WebXR ARCore 6-DoF Modes A & B, and hang-free MediaPipe Full Web Worker developed in [`sonopelvis-v2` (`v1.0.0`–`v2.6.0`)](https://github.com/sgeoffreycctang/sonopelvis-v2/tags).
