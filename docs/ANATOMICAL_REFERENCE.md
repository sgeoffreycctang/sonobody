# SonoBody v6.0.0 Anatomical Reference & Provenance

**Baseline Anatomical Sex:** **Adult male** (`0` female reproductive organs; female pelvic and breast parenchyma planned as a `v6.1+` female pod variant — see [`docs/KNOWN_LIMITATIONS.md`](file:///home/antigravity/sgeoffreycctang/sonobody/docs/KNOWN_LIMITATIONS.md))  
**Baseline Provenance Anchor:** Z-Anatomy `Startup.blend` (`306,838,281` bytes, SHA-256 `9f08a17ea0115fed80b2a73ecdf0a1bc2ab2f6956f37c593ce23d513ea35afcd`, GPLv3 / `CC BY-SA 4.0`; UW Brainder `CC BY-SA 3.0`; Dundee CAHID `CC BY 4.0`; NLM Visible Human Female PD; `132/132` `CC-BY-NC` / `CC-BY-NC-SA` assets excluded, `0` leaks)  
**Machine-Readable Provenance & Coordinate Maps:**
- [`pipeline/provenance.json`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/provenance.json) (`3,049` regional pod structures across 7 pods, `schemaVersion: 6.0.0`)
- [`pipeline/rights_register.json`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/rights_register.json) (`3,061` total shipped meshes including `12` `body_shell`, `0` NC conflicts)
- [`pipeline/master_id_map.json`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/master_id_map.json) (`2,549` unique `masterId`s, `440` cross-pod shared)
- **TA2 Coverage:** **`2,644 / 3,049` (`86.7%`)** regional structures carry `ta2Id` mappings
- [`pipeline/reviewed_calibre_profiles.json`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/reviewed_calibre_profiles.json)
- [`public/models/neurovascular_curves_v5.json`](file:///home/antigravity/sgeoffreycctang/sonobody/public/models/neurovascular_curves_v5.json) (`964` curve structures, `2,158` splines, `12.54 MB`)
- [`public/models/anatomical_graph_v4.json`](file:///home/antigravity/sgeoffreycctang/sonobody/public/models/anatomical_graph_v4.json) (`schemaVersion: 4.2.0`, `3,049` nodes, `167` edges, `305` `groupHierarchy` edges)
- [`docs/SOURCE_TO_RUNTIME_GEOMETRY.md`](file:///home/antigravity/sgeoffreycctang/sonobody/docs/SOURCE_TO_RUNTIME_GEOMETRY.md) & [`docs/SOURCE_TO_PRODUCTION_AUDIT.md`](file:///home/antigravity/sgeoffreycctang/sonobody/docs/SOURCE_TO_PRODUCTION_AUDIT.md) (`7,184` `Startup.blend` objects audited: `3,061` `INCLUDED` incl. `600` Wave A/B delta objects, `4,123` `EXCLUDED`)

---

## 1. Source Data Provenance, Asymmetry Architecture & Licensing Boundary

1. **Unmirrored Bilateral Whole-Body Coordinate Frame (`scaleX = 1`, `mirroredX = false`):**
   - All 7 regional GLBs under `public/models/` (`head_face_v1.glb`, `neck_bp_v1.glb`, `thorax_abd_v1.glb`, `spine_pain_v1.glb`, `hip_v2.glb`, `lower_limb_v1.glb`, and `upper_limb_v1.glb`) and `body_shell.glb` (`12` meshes including `shell_eyes`, `shell_tongue`, and clean-room NLM VH `shell_kidneys`, `211,579` tris) natively encode **both right and left anatomical sides** about a shared midline `X = 0` datum without mirroring viscera (`liver`/`gallbladder` on right, `spleen`/`stomach` on left, asymmetric right 3-lobe vs left 2-lobe lungs, leftward cardiac apex, aorta left of IVC, right kidney lower than left). Switching sides transforms the probe pose and camera only (`src/main.ts`, `tests/anatomy/asymmetry_and_cranial.test.mjs`).
   - Every structure carries an explicit `masterId`, `provenanceClass` (`z_anatomy_direct`, `z_anatomy_grouped`, `z_anatomy_mesh`, `z_anatomy_curve`, `original_authored`, `original_authored_vh_reference`, `clean_room_procedural`), `primitiveClass` (`volumetric_solid: 2,412`, `analytic_tube: 382`, `acoustic_sheet: 215`, `layered_organ: 40`), and `ta2Id` in [`pipeline/provenance.json`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/provenance.json).
2. **Whole-Body Head-to-Toe Adult Male Coverage (`3,049` Pod Structures + `12` Shell = `3,061` Shipped Meshes, `64.09 MB` raw / `44.70 MB` gz):**
   - **`head_face_v1.glb` (`595` — `11.23 MB` raw / `7.91 MB` gz):** Bilateral `epicranial_aponeurosis` (`_l`), scalp layers to vertex, multi-part ocular globes + `zonular_fibres_r/l`, extraocular muscles, `tongue`/floor-of-mouth/salivary glands/ducts, masticator compartments, **12 cortical lobes** (`frontal/parietal/temporal/occipital/insula/cingulate_limbic_cortex_r/l`), `midbrain`/`pons`/`medulla_oblongata`, `thalamus`/`caudate_nucleus`/`lentiform_putamen_pallidum_r/l`, `transverse/sigmoid_sinus_r/l`, `falx_cerebelli`, real Circle of Willis/cerebellar/cortical `analytic_tube`s, clean-room middle/inner ear + `tympanic_membrane` + `CN VIII` + cochlear/vestibular nuclei (`zAnatomyObject: null`, `srcObjects: []`), and closed `mental_n` gap (`0.277 mm`).
   - **`neck_bp_v1.glb` (`621` — `11.91 MB` raw / `8.19 MB` gz):** Pharynx, `epiglottis`, `arytenoid_cart_only/_l`, `corniculate_cuneiform_cart/_l`, intrinsic laryngeal vocal muscles & membranes, clean-room `alar_fascia` & `buccopharyngeal_fascia`, `submand_gland`/`sublingual_gland`/`submand_duct`, cervical spinal cord/roots/DRG/dura/discs, deep cervical strap/scalene/prevertebral muscles, `stellate_ganglion` + `symp_trunk`, `right_lymphatic_duct`, continuous `phrenic_n/_l` seam curves into `thorax_abd`, `bp_c5` index `534 >= 170`, and shoulder ligaments/bursae.
   - **`thorax_abd_v1.glb` (`469` — `11.94 MB` raw / `8.62 MB` gz):** Asymmetric lungs/pleura, **5 watertight single-component cardiac walls** (`myocardium_lv/rv/la/ra`, `interventricular_septum`) + coronary arteries (`rca`, `lca_main`, `lad_a`, `lcx_a`), **8 Couinaud liver segments** (`liver_seg_i_caudate..viii`, `parentOrganId: "liver"`), gallbladder/biliary tree, spleen, stomach, pancreas, bowel lumens, `iliocostalis_lumb_r/l`, `multifidus_lumb_r/l`, `24` bilateral `t1..t12_dorsal_ramus/_l`, `thoracic_duct` + `cisterna_chyli`, continuous `phrenic_n/_l`, sliver-free `peritoneum` (`0` degen under `gltfpack -vp 16` IEEE-754 f32 rounding), and clean-room VH Female renal system + `renal_pyramids_r/l`.
   - **`spine_pain_v1.glb` (`214` — `5.04 MB` raw / `3.47 MB` gz):** Lumbar vertebrae/discs/ligamentum flavum/thecal sac/dura/cauda equina, `epidural_venous_plexus`, `l_facet_cartilage_r/l`, `lumbar_epidural_fat`, `tlf_ant`, `L1–L5` MBBs, `S1–S3` lateral branches, `bladder_lumen`, and bilateral clean-room VH Female renal system (`kidney_r/l`, `renal_sinus_r/l`, `renal_pelvis_r/l`, `renal_pyramids_r/l`, `perirenal_fascia_r/l`).
   - **`hip_v2.glb` (`388` — `8.19 MB` raw / `5.66 MB` gz — Adult Male Baseline):** Hip joint capsule/hyaline cartilage/labrum, inguinal/femoral/PENG/SFICB neurovasculature & draped fasciae, `ductus_deferens_r/l` reclassified to `viscus`, `bladder_lumen`, `rectum`/`sigmoid_lumen`, and clean-room `puborectalis/_l`, `perineal_membrane`, `bulbospongiosus`, `ischiocavernosus_r/l`, `external_urethral_sphincter`, `internal_anal_sphincter`, `alcocks_pudendal_canal_r/l`, `cremaster_m_r/l`, `internal_spermatic_fascia_r/l`, and `tunica_vaginalis_r/l`.
   - **`lower_limb_v1.glb` (`403` — `9.14 MB` raw / `6.36 MB` gz):** Femur/patella/tibia/fibula/foot skeleton, `quadriceps_tendon/_l`, `patellar_tendon/_l`, `edl_tendon/_l`, `nail_plate_foot/_l`, `atfl/_l`, `cfl/_l`, `ptfl/_l`, `deltoid_lig/_l`, `spring_calcaneonavicular_lig/_l`, `patellar`/`tibial_plateau`/`tibial_plafond` cartilages, `plantar_plates_pulleys/_l`, `hoffa_fat_pad`, `kagers`/`popliteal` fat pads, `vl_tn_cpn_septum`, and ankle/plantar/dorsal neurovasculature.
   - **`upper_limb_v1.glb` (`359` — `6.65 MB` raw / `4.48 MB` gz):** Complete bilateral humerus to distal phalanges, duplicate `sup_radial_n/_l` removed (retaining `sbrn/_l`), `nail_plate_hand/_l`, `tfcc_disc/_l`, `scapholunate_lig/_l`, `lunotriquetral_lig/_l`, `coracohumeral_lig/_l`, `fds/fdp_tendons_2_5/_l`, `annular_pulleys_a1_a5/_l`, flat `median_n`, cubital/carpal/Guyon tunnels, and forearm/hand neurovasculature.
3. **CC-BY-NC Clean-Room Compliance (`0` NC Leaks):**
   - Z-Anatomy `Kidney*` / `Renal pelvis*` (`Lissie Cowley CC BY-NC 4.0`) and `Inner Ear` (`CC BY-NC-SA 4.0`) remain strictly excluded (`132/132` NC-blocked source objects enforced across `provenance.json`, `rights_register.json`, and `source_to_production_audit.*`).
   - Bilateral renal systems (`20` `original_authored_vh_reference` / `NLM VH PD` meshes across `thorax_abd` and `spine_pain`, plus `body_shell:shell_kidneys`) and bilateral ear/`CN VIII` structures (`22` original clean-room meshes in `head_face` with `zAnatomyObject: null`, `srcObjects: []`) contain zero NC-licensed vertices.
4. **Educational Disclosure:**
   - All anatomical geometries and acoustic simulations (`MODEL 0..22`) represent a synthetic educational atlas plus selectable variants — never live patient anatomy, clinical calibration, or diagnostic guidance. Hardware device trials and blinded clinician evaluation remain pending.

---

## 2. Pre-Bake Curve Preservation & Variable-Calibre Modelling

1. **True Z-Anatomy Curve Radii (`source_curve_preserved`):**
   - Blanket `MIN_R` / `DEFAULT_MIN_R` overrides remain removed; **`589`** varying source curves retain exact Z-Anatomy control-point radii in [`public/models/neurovascular_curves_v5.json`](file:///home/antigravity/sgeoffreycctang/sonobody/public/models/neurovascular_curves_v5.json) (`964` structures, `2,158` splines, evaluated on-GPU as `ANALYTIC_TUBE_FIELD` with `512`-seg packing and ellipticity preservation).
2. **Reviewed Clinical Profiles (`reviewed_clinical_profile`):**
   - **`73`** reviewed proximal-to-distal tapering profiles in [`pipeline/reviewed_calibre_profiles.json`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/reviewed_calibre_profiles.json) apply identically across Blender baking and `neurovascular_curves_v5.json` export.
3. **Authored Variable-Calibre Tubes (`pipeline/nerve_profiles.py` & Wave A–D curves):**
   - Brachial plexus roots (`C5–T1`), divisions, cords, continuous `phrenic_n/_l`, `t1..t12_dorsal_ramus/_l`, Circle of Willis/cerebellar/cortical arteries, `CN VIII`, `sbrn`, lumbar dorsal rami, and articular/cutaneous nerves use PCHIP arc-length `(semiMajorM, semiMinorM, rollRad)` profiles swept over minimal-rotation Bishop frames.

---

## 3. Master ID Unification, 7-Seam Continuity & Unified Lossless Pipeline

- **Cross-Pod Master ID Map (`pipeline/master_id_map.json`):** Maps every `(pod, sid)` to a persistent `masterId` across all 7 pods (`2,549` master IDs, `440` cross-pod shared) and **`7/7` bidirectional seams** (`head_face <-> neck_bp`, `neck_bp <-> thorax_abd`, `neck_bp <-> upper_limb`, `thorax_abd <-> spine_pain`, `thorax_abd <-> hip`, `hip <-> spine_pain`, `hip <-> lower_limb`).
- **Whole-Body Audit & Exact Quantization Parity:** Reconciled `7,184` `Startup.blend` objects (`3,061` `INCLUDED`, `4,123` `EXCLUDED`), `2,827` closed solid non-skin + `215` open 2-manifold `acoustic_sheet` + `7` skin outer envelopes (`0` non-skin open/non-manifold/degenerate edges including IEEE-754 `float32` half-up quantization parity under `gltfpack -vp 16`).

---

## 4. Selectable Anatomical Variants (`src/anatomy/anatomicalVariants.ts`)

| Variant ID | Region | Reference Prevalence | Structural Modelling Effect | Validation Status |
| :--- | :--- | :--- | :--- | :--- |
| `canonical` | `all` | `72%` | Baseline textbook neurovascular & fascial relationships (adult male) | `z_anatomy_measured` |
| `c5_anterior_scalene_piercing` | `neck_bp` | `14%` | Smooth C5 ventral ramus shift `[+3.8 mm, 0, +6.2 mm]` relative to `scalenus_ant` at ISB level | `reconstructed_from_references` |
| `high_median_ulnar_bifurcation` | `neck_bp` | `8%` | Proximal medial/lateral cord takeoff displacement around axillary sheath | `reconstructed_from_references` |
| `high_sciatic_bifurcation` | `lower_limb` | `12%` | Proximal tibial/common fibular split prior to popliteal apex (`vl_paraneural`) | `reconstructed_from_references` |
