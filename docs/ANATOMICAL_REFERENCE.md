# SonoBody v5.2.0 Anatomical Reference & Provenance

**Baseline Provenance Anchor:** Z-Anatomy `Startup.blend` (`306,838,281` bytes, SHA-256 `9f08a17ea0115fed80b2a73ecdf0a1bc2ab2f6956f37c593ce23d513ea35afcd`, GPLv3 / CC-BY-SA-4.0; UW Brainder CC-BY-SA-3.0; CC-BY-NC assets excluded)  
**Machine-Readable Provenance & Coordinate Maps:**
- [`pipeline/provenance.json`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/provenance.json) (`1,990` regional pod structures)
- [`pipeline/rights_register.json`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/rights_register.json) (`2,001` total shipped meshes including `body_shell`, `0` NC conflicts)
- [`pipeline/master_id_map.json`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/master_id_map.json) (`1,657` unique `masterId`s, `304` cross-pod shared)
- [`pipeline/reviewed_calibre_profiles.json`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/reviewed_calibre_profiles.json)
- [`public/models/neurovascular_curves_v5.json`](file:///home/antigravity/sgeoffreycctang/sonobody/public/models/neurovascular_curves_v5.json) (`735` curve structures, `1,794` splines)
- [`public/models/anatomical_graph_v4.json`](file:///home/antigravity/sgeoffreycctang/sonobody/public/models/anatomical_graph_v4.json) (`1,990` nodes, `146` edges)
- [`docs/SOURCE_TO_RUNTIME_GEOMETRY.md`](file:///home/antigravity/sgeoffreycctang/sonobody/docs/SOURCE_TO_RUNTIME_GEOMETRY.md) & [`docs/SOURCE_TO_PRODUCTION_AUDIT.md`](file:///home/antigravity/sgeoffreycctang/sonobody/docs/SOURCE_TO_PRODUCTION_AUDIT.md)

---

## 1. Source Data Provenance, Asymmetry Architecture & Licensing Boundary

1. **Unmirrored Bilateral Whole-Body Coordinate Frame (`scaleX = 1`, `mirroredX = false`):**
   - All 6 regional GLBs under `public/models/` (`head_face_v1.glb`, `neck_bp_v1.glb`, `thorax_abd_v1.glb`, `spine_pain_v1.glb`, `hip_v2.glb`, `lower_limb_v1.glb`) and `body_shell.glb` (`11` meshes including `shell_eyes` & `shell_tongue`) natively encode **both right and left anatomical sides** about a shared midline `X = 0` datum without mirroring viscera (`liver`/`gallbladder` on right, `spleen`/`stomach` on left, asymmetric right 3-lobe vs left 2-lobe lungs, leftward cardiac apex, aorta left of IVC). Switching sides transforms the probe pose and camera only (`src/main.ts`, `tests/anatomy/asymmetry_and_cranial.test.mjs`).
   - Every structure carries an explicit `masterId`, `provenanceClass` (`z_anatomy_direct`, `z_anatomy_compartment_filled`, `z_anatomy_extruded_sheet`, `procedural_sheet`, `reconstructed_from_references`, `original_authored_vh_reference`), and `validationStatus` in [`pipeline/provenance.json`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/provenance.json).
2. **Complete Head, Cranial, Multi-Part Orbit, Tongue & Neck Airway Reconstruction (`head_face_v1.glb`: `482` structures; `neck_bp_v1.glb`: `518` structures):**
   - **`head_face_v1.glb` (`482`):** Extends extracranial layers continuously to the vertex (`scalp_subcutis`, `epicranial_aponeurosis`, `loose_areolar_scalp`, `pericranium`, `temporal/occipital` fasciae); adds multi-part ocular globes (`sclera_r/l`, `cornea_r/l`, `iris_r/l`, `lens_r/l`, `anterior_chamber_r/l`, `retina_r/l`, `suspensory_lig_eye_r/l`, `eyeball_r/l`, `orbital_fat_r/l`), all 6 individual extraocular muscles (`sup/inf/med/lat_rectus_r/l`, `sup/inf_oblique_r/l`), `levator_palpebrae_r/l`, `common_tendinous_ring_r/l`, `trochlea_so_r/l`, eyelids/tarsi/lacrimal sac & nasolacrimal duct, `optic_nerve_r/l`, `optic_tract_r/l`, and orbital vessels (`ophthalmic_a_r/l`, `central_retinal_a_r/l`, `lacrimal_a_r/l`, `ciliary_a_r/l`, `sup/inf_ophthalmic_v_r/l`); adds muscular `tongue`, floor-of-mouth/suprahyoid muscles (`genioglossus`, `hyoglossus`, `geniohyoid`, `stylohyoid`, `digastric_ant/post/tendon`, `mylohyoid`), salivary glands/ducts, teeth & `gingiva`, `soft_palate`/`uvula`/`palatine_tonsil`, pharynx (`nasopharynx`/`oropharynx`/`laryngopharynx` + constrictors), fine craniofacial/meningeal vessels (`lingual_a/v`, `mid_meningeal_a`, labial/alveolar/palatine/ethmoidal branches), lymph nodes, TMJ ligaments, calvarial/skull-base foramina, meninges (`cranial_dura`, `falx_cerebri`, `tentorium_cerebelli`, `cervical_spinal_dura`), CSF spaces, dural venous sinuses, and bilateral brain/cerebellum/brainstem/cervical cord structures (including UW Brainder / White Matter `CC BY-SA 3.0` references). Over intact calvarium, high-frequency B-mode retains bright cortical reflection and posterior acoustic shadowing (`MODEL 5` / `MODEL 22`) while `ANATOMY`/Dissection, ocular/tongue/temporal windows reveal soft-tissue and intracranial relationships.
   - **`neck_bp_v1.glb` (`518`):** Integrates pharynx, `epiglottis`, `arytenoid_cart`, intrinsic laryngeal vocal muscles (`cricothyroid_m`, `thyroarytenoid_m`, `lat/post_cricoarytenoid_m`, `arytenoid_m`), laryngeal/hyoid membranes (`thyrohyoid_lig`, `cricothyroid_lig`, `cricopharyn_lig`, `quadrangular_mem`), `submand_gland`/`sublingual_gland`/`submand_duct`, cervical spinal cord/roots/DRG/dura/discs, deep cervical/back muscles, small cervical vessels (`sup_thyroid_a/v`, `lingual_a/v`, `costocervical_t`, `supreme_intercostal_a`), lymph nodes & shoulder ligaments/bursae seamlessly across the `head_face <-> neck_bp` seam (`0.542 mm` max min-surface gap).
3. **CC-BY-NC Clean-Room Compliance (`0` NC Conflicts):**
   - Z-Anatomy `Kidney*` and `Renal pelvis*` (`Lissie Cowley CC BY-NC 4.0`) and `Inner Ear` (`CC BY-NC-SA 4.0`) remain strictly excluded from all catalogs, caches, and GLBs.
   - Both right and left renal systems (`kidney`/`kidney_r`, `kidney_l`, `renal_sinus_r/l`, `renal_pelvis_r/l`, `perirenal_fascia_r/l`) across `thorax_abd` and `spine_pain` (`12` `original_authored_vh_reference` meshes + bilateral Gerota perirenal fasciae) are original clean-room meshes referenced to NLM Visible Human Female cryosections (*Courtesy of the U.S. National Library of Medicine*), licensed `CC0 / MIT-repo`.
4. **Educational Disclosure:**
   - All anatomical geometries and acoustic simulations (`MODEL 0..22`) represent a synthetic educational atlas plus selectable variants — never live patient anatomy, clinical calibration, or diagnostic guidance. Hardware device trials and blinded clinician evaluation remain pending.

---

## 2. Pre-Bake Curve Preservation & Variable-Calibre Modelling

1. **True Z-Anatomy Curve Radii (`source_curve_preserved`):**
   - Blanket `MIN_R` / `DEFAULT_MIN_R` overrides were removed from `extract_z.py`, `extract_neck_bp.py`, `extract_pod.py`, and all `catalog_*.py` modules.
   - Curves with naturally varying source control-point radii (e.g., `Facial artery.r` `1.00–1.40 mm`, `Brachial artery.r` `2.00–2.50 mm`, `Posterior tibial artery.r` `1.00–3.00 mm`, `Occipital artery.r` `0.10–0.70 mm`, `Tibial nerve.r` `0.50–2.00 mm`, `Sciatic nerve.r` `0.50–6.00 mm`) preserve exact Z-Anatomy variation in `neurovascular_curves_v5.json`, while GLB display mesh baking applies only a minimal `MIN_MESH_R_MM = 0.28 mm` triangle-survival floor against `-vp 16` quantization collapse.
2. **Reviewed Clinical Profiles (`reviewed_clinical_profile`):**
   - Z-Anatomy curves whose source radii were flat/uniform (38 raw curves including `Saphenous nerve.r`, `Superior/Middle/Inferior trunk of brachial plexus.r`, `Common/Deep/Superficial fibular nerve.r`, `Suprascapular nerve.r`, `Sympathetic trunk.r`, `Femoral artery/vein.r`, `Parotid duct.r`) receive explicit proximal-to-distal tapering profiles in [`pipeline/reviewed_calibre_profiles.json`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/reviewed_calibre_profiles.json), applied identically during Blender baking and `neurovascular_curves_v5.json` export.
3. **Authored Variable-Calibre Tubes (`pipeline/nerve_profiles.py`):**
   - Brachial plexus roots (`C5–T1`), divisions, cords, and proximal terminal/collateral continuations (`author_neck_bp.py`), lumbar dorsal rami (`author_spine_pain.py`), and cranial/articular nerves (`author_head_face.py`, `author.py`, `author_lower_limb.py`) use PCHIP arc-length `(semiMajorM, semiMinorM, rollRad)` profiles swept over minimal-rotation Bishop frames.

---

## 3. Master ID Unification, 5-Seam Continuity & GON Suboccipital Upgrade

- **Cross-Pod Master ID Map (`pipeline/master_id_map.json`):** Maps every `(pod, sid)` to a persistent `masterId` across all 6 pods (`head_face <-> neck_bp <-> thorax_abd <-> spine_pain <-> hip <-> lower_limb`), resolving historical collisions (`neck_bp:biceps_lh` → `biceps_brachii_lh` vs `hip:biceps_lh` → `biceps_femoris_lh`; `thorax_abd:iliocostalis_l` → `iliocostalis_lumborum_r` vs `spine_pain:iliocostalis_l` → `iliocostalis_lumborum_l`).
- **GON Suboccipital Ultrasound Window (`head_face`):** Layered superficial-to-deep over C2: `trapezius_desc` (continuing seamlessly from `neck_bp` at `Z = 1.412–1.562 m`) → `semispinalis_cap` → `suboccipital_fascia` (`0.55 mm` watertight plane) housing `greater_occipital_n` + `occipital_a` descending suboccipital branch → `obliquus_inf_cap` → `c2_axis`, flanked by `semispinalis_colli` and `third_occipital_n` at C2–C3.
- **Recovered Omitted Z-Anatomy Structures:** Added `epicranial_aponeurosis`, `parotid_duct`, `trans_facial_a`, `angular_a/v`, `common_facial_v`, `occipital_v`, `mylohyoid_n`, `submental_a/v`, `retromandibular_ant_v/post_v`, `semispinalis_colli` (`head_face`); `trans_cerv_deep_a`, `trans_cerv_sup_a`, `deep_cervical_a`, `lat/med_im_septum_arm`, `subscapular_a/v`, `achv`, `symp_nerves`, `axillary_musc_n`, `inf_lat_brach_cut_n`, `semispinalis_colli` (`neck_bp`); `sup_intercostal_v`, `ext/int_intercostal_mem`, `diaphragmatic_fascia`, `musculophrenic_a/v`, `lumbar_a/v`, `asc_lumbar_v`, `semispinalis_thoracis` (`thorax_abd`); `lumbar_a/v`, `asc_lumbar_v`, `lat_sacral_v`, `iliolumbar_lumbar_a/spinal_a`, `pfcn_ant_root/post_root`, `l1_medial_branch`, `intermuscular_septum_lumbar_r` (`spine_pain`); `pfcn_ant_root/post_root`, `iia_ant/post` (`hip`); `genicular_v`, `lat/med_patellar_ret`, `sup/inf_fibular_ret`, `ant/post_im_septum_leg`, `oblique_popliteal_lig` (`lower_limb`).

---

## 4. Selectable Anatomical Variants (`src/anatomy/anatomicalVariants.ts`)

| Variant ID | Region | Reference Prevalence | Structural Modelling Effect | Validation Status |
| :--- | :--- | :--- | :--- | :--- |
| `canonical` | `all` | `72%` | Baseline textbook neurovascular & fascial relationships | `z_anatomy_measured` |
| `c5_anterior_scalene_piercing` | `neck_bp` | `14%` | Smooth C5 ventral ramus shift `[+3.8 mm, 0, +6.2 mm]` relative to `scalenus_ant` at ISB level | `reconstructed_from_references` |
| `high_median_ulnar_bifurcation` | `neck_bp` | `8%` | Proximal medial/lateral cord takeoff displacement around axillary sheath | `reconstructed_from_references` |
| `high_sciatic_bifurcation` | `lower_limb` | `12%` | Proximal tibial/common fibular split prior to popliteal apex (`vl_paraneural`) | `reconstructed_from_references` |
