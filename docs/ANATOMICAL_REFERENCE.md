# SonoBody v5.3.0 Anatomical Reference & Provenance

**Baseline Provenance Anchor:** Z-Anatomy `Startup.blend` (`306,838,281` bytes, SHA-256 `9f08a17ea0115fed80b2a73ecdf0a1bc2ab2f6956f37c593ce23d513ea35afcd`, GPLv3 / CC-BY-SA-4.0; UW Brainder CC-BY-SA-3.0; CC-BY-NC assets excluded)  
**Machine-Readable Provenance & Coordinate Maps:**
- [`pipeline/provenance.json`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/provenance.json) (`2,405` regional pod structures across 7 pods)
- [`pipeline/rights_register.json`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/rights_register.json) (`2,416` total shipped meshes including `body_shell`, `0` NC conflicts)
- [`pipeline/master_id_map.json`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/master_id_map.json) (`2,004` unique `masterId`s, `372` cross-pod shared)
- [`pipeline/reviewed_calibre_profiles.json`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/reviewed_calibre_profiles.json)
- [`public/models/neurovascular_curves_v5.json`](file:///home/antigravity/sgeoffreycctang/sonobody/public/models/neurovascular_curves_v5.json) (`830` curve structures, `1,912` splines)
- [`public/models/anatomical_graph_v4.json`](file:///home/antigravity/sgeoffreycctang/sonobody/public/models/anatomical_graph_v4.json) (`2,405` nodes, `160` edges)
- [`docs/SOURCE_TO_RUNTIME_GEOMETRY.md`](file:///home/antigravity/sgeoffreycctang/sonobody/docs/SOURCE_TO_RUNTIME_GEOMETRY.md) & [`docs/SOURCE_TO_PRODUCTION_AUDIT.md`](file:///home/antigravity/sgeoffreycctang/sonobody/docs/SOURCE_TO_PRODUCTION_AUDIT.md)

---

## 1. Source Data Provenance, Asymmetry Architecture & Licensing Boundary

1. **Unmirrored Bilateral Whole-Body Coordinate Frame (`scaleX = 1`, `mirroredX = false`):**
   - All 7 regional GLBs under `public/models/` (`head_face_v1.glb`, `neck_bp_v1.glb`, `thorax_abd_v1.glb`, `spine_pain_v1.glb`, `hip_v2.glb`, `lower_limb_v1.glb`, and `upper_limb_v1.glb`) and `body_shell.glb` (`11` meshes including `shell_eyes` & `shell_tongue`) natively encode **both right and left anatomical sides** about a shared midline `X = 0` datum without mirroring viscera (`liver`/`gallbladder` on right, `spleen`/`stomach` on left, asymmetric right 3-lobe vs left 2-lobe lungs, leftward cardiac apex, aorta left of IVC). Switching sides transforms the probe pose and camera only (`src/main.ts`, `tests/anatomy/asymmetry_and_cranial.test.mjs`).
   - Every structure carries an explicit `masterId`, `provenanceClass` (`z_anatomy_direct`, `z_anatomy_compartment_filled`, `z_anatomy_extruded_sheet`, `procedural_sheet`, `reconstructed_from_references`, `original_authored_vh_reference`), and `validationStatus` in [`pipeline/provenance.json`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/provenance.json).
2. **Whole-Body Head-to-Toe Coverage (`2,405` Pod Structures + `11` Shell = `2,416` Shipped Meshes):**
   - **`head_face_v1.glb` (`482`):** Extends extracranial layers continuously to the vertex (`scalp_subcutis`, `epicranial_aponeurosis`, `loose_areolar_scalp`, `pericranium`, `temporal/occipital` fasciae); multi-part ocular globes, all 6 individual extraocular muscles, eyelids/tarsi/lacrimal apparatus, optic pathway & orbital vessels; muscular `tongue`, floor-of-mouth/suprahyoid muscles, salivary glands/ducts, teeth & `gingiva`, pharynx, masticator fascia/muscles (`masseter`, `temporalis`, `lat_pterygoid`, `med_pterygoid`), fine craniofacial/meningeal vessels, lymph nodes, TMJ ligaments, calvarial/skull-base foramina, meninges, CSF spaces, dural venous sinuses, and bilateral brain/cerebellum/brainstem/cervical cord structures (including UW Brainder / White Matter `CC BY-SA 3.0` references). Over intact calvarium, high-frequency B-mode retains bright cortical reflection and posterior acoustic shadowing (`MODEL 5` / `MODEL 22`) while `ANATOMY`/Dissection and ocular/tongue/temporal windows reveal soft-tissue and intracranial relationships.
   - **`neck_bp_v1.glb` (`532`):** Integrates pharynx, `epiglottis`, `arytenoid_cart`, intrinsic laryngeal vocal muscles & membranes, `submand_gland`/`sublingual_gland`/`submand_duct`, cervical spinal cord/roots/DRG/dura/discs, deep cervical/back muscles, small cervical vessels (`sup_thyroid_a/v`, `lingual_a/v`, `costocervical_t`, `supreme_intercostal_a`), lymph nodes, shoulder ligaments/bursae, and proximal upper-limb continuity seamlessly across `head_face <-> neck_bp` (`0.542 mm`) and `neck_bp <-> upper_limb` (`0.817 mm`).
   - **`thorax_abd_v1.glb` (`366`), `spine_pain_v1.glb` (`174`), `hip_v2.glb` (`351`), `lower_limb_v1.glb` (`281`):** Expanded across chest, abdomen, lumbar spine, pelvis/hip, thigh, knee, leg, ankle, and foot with deep paraspinal/truncal/pelvic/lower-extremity musculature, ligaments, joint capsules, bursae, tendons, retinacula, plantar/dorsal foot compartments, fine collateral vessels, and cutaneous/articular nerves.
   - **`upper_limb_v1.glb` (`219` — New 7th Pod):** Complete bilateral humerus, radius, ulna, carpal/metacarpal/phalangeal skeleton, arm/forearm/hand flexor & extensor compartments, cubital/carpal/Guyon tunnels (`flexor_retinaculum`, `extensor_retinaculum`, `bicipital_aponeurosis`, `interosseous_mem_forearm`), brachial/radial/ulnar/interosseous arteries & superficial/deep veins, and full median (`AIN`, palmar cutaneous), radial (`PIN`, superficial branch), ulnar (dorsal/superficial/deep branches), and musculocutaneous/LABCN courses (`neck_bp <-> upper_limb` `50` shared `masterId`s, `maxMinSurfGap = 0.817 mm`, `maxCurveGap = 0.000 mm`).
3. **CC-BY-NC Clean-Room Compliance (`0` NC Conflicts):**
   - Z-Anatomy `Kidney*` and `Renal pelvis*` (`Lissie Cowley CC BY-NC 4.0`) and `Inner Ear` (`CC BY-NC-SA 4.0`) remain strictly excluded from all catalogs, caches, and GLBs (`132` NC-blocked source objects enforced).
   - Both right and left renal systems (`kidney`/`kidney_r`, `kidney_l`, `renal_sinus_r/l`, `renal_pelvis_r/l`, `perirenal_fascia_r/l`) across `thorax_abd` and `spine_pain` (`12` `original_authored_vh_reference` meshes + bilateral Gerota perirenal fasciae) are original clean-room meshes referenced to NLM Visible Human Female cryosections (*Courtesy of the U.S. National Library of Medicine*), licensed `CC0 / MIT-repo`.
4. **Educational Disclosure:**
   - All anatomical geometries and acoustic simulations (`MODEL 0..22`) represent a synthetic educational atlas plus selectable variants — never live patient anatomy, clinical calibration, or diagnostic guidance. Hardware device trials and blinded clinician evaluation remain pending.

---

## 2. Pre-Bake Curve Preservation & Variable-Calibre Modelling

1. **True Z-Anatomy Curve Radii (`source_curve_preserved`):**
   - Blanket `MIN_R` / `DEFAULT_MIN_R` overrides were removed from `extract_z.py`, `extract_neck_bp.py`, `extract_pod.py`, and all `catalog_*.py` modules.
   - Curves with naturally varying source control-point radii (e.g., `Facial artery.r` `1.00–1.40 mm`, `Brachial artery.r` `2.00–2.50 mm`, `Posterior tibial artery.r` `1.00–3.00 mm`, `Occipital artery.r` `0.10–0.70 mm`, `Tibial nerve.r` `0.50–2.00 mm`, `Sciatic nerve.r` `0.50–6.00 mm`) preserve exact Z-Anatomy variation in `neurovascular_curves_v5.json`, while GLB display mesh baking applies only a minimal `MIN_MESH_R_MM = 0.28 mm` triangle-survival floor against `-vp 16` quantization collapse.
2. **Reviewed Clinical Profiles (`reviewed_clinical_profile`):**
   - Z-Anatomy curves whose source radii were flat/uniform (`55` reviewed profiles including `Saphenous nerve.r`, `Superior/Middle/Inferior trunk of brachial plexus.r`, `Common/Deep/Superficial fibular nerve.r`, `Suprascapular nerve.r`, `Sympathetic trunk.r`, `Femoral artery/vein.r`, `Parotid duct.r`) receive explicit proximal-to-distal tapering profiles in [`pipeline/reviewed_calibre_profiles.json`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/reviewed_calibre_profiles.json), applied identically during Blender baking and `neurovascular_curves_v5.json` export.
3. **Authored Variable-Calibre Tubes (`pipeline/nerve_profiles.py`):**
   - Brachial plexus roots (`C5–T1`), divisions, cords, and proximal terminal/collateral continuations (`author_neck_bp.py`), lumbar dorsal rami (`author_spine_pain.py`), and cranial/articular nerves (`author_head_face.py`, `author.py`, `author_lower_limb.py`) use PCHIP arc-length `(semiMajorM, semiMinorM, rollRad)` profiles swept over minimal-rotation Bishop frames.

---

## 3. Master ID Unification, 6-Seam Continuity & GON Suboccipital Upgrade

- **Cross-Pod Master ID Map (`pipeline/master_id_map.json`):** Maps every `(pod, sid)` to a persistent `masterId` across all 7 pods (`head_face <-> neck_bp <-> upper_limb`, `neck_bp <-> thorax_abd <-> spine_pain <-> hip <-> lower_limb`), resolving historical collisions (`neck_bp:biceps_lh` → `biceps_brachii_lh` vs `hip:biceps_lh` → `biceps_femoris_lh`; `thorax_abd:iliocostalis_l` → `iliocostalis_lumborum_r` vs `spine_pain:iliocostalis_l` → `iliocostalis_lumborum_l`).
- **GON Suboccipital Ultrasound Window (`head_face`):** Layered superficial-to-deep over C2: `trapezius_desc` (continuing seamlessly from `neck_bp` at `Z = 1.412–1.562 m`) → `semispinalis_cap` → `suboccipital_fascia` (`0.55 mm` watertight plane) housing `greater_occipital_n` + `occipital_a` descending suboccipital branch → `obliquus_inf_cap` → `c2_axis`, flanked by `semispinalis_colli` and `third_occipital_n` at C2–C3.
- **Whole-Body Audit & Watertight Sheet Fixes:** Reconciled `7,184` source `Startup.blend` objects (`3,079` included, `2,405` pod structures including `149` clean-room/authored, `283/389` `.r` keywords matched). Fixed [`pipeline/sheet_utils.py`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/sheet_utils.py) (`trimesh(..., process=False)` + `manifold_simplify` retries) and [`pipeline/process.py`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/process.py) / [`pipeline/author.py`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/author.py) so thin bilateral fascia/retinacula meshes (e.g. `piriformis_fascia`, `fascia_lata`, `flexor_retinaculum`) remain watertight without SDF bloat.


---

## 4. Selectable Anatomical Variants (`src/anatomy/anatomicalVariants.ts`)

| Variant ID | Region | Reference Prevalence | Structural Modelling Effect | Validation Status |
| :--- | :--- | :--- | :--- | :--- |
| `canonical` | `all` | `72%` | Baseline textbook neurovascular & fascial relationships | `z_anatomy_measured` |
| `c5_anterior_scalene_piercing` | `neck_bp` | `14%` | Smooth C5 ventral ramus shift `[+3.8 mm, 0, +6.2 mm]` relative to `scalenus_ant` at ISB level | `reconstructed_from_references` |
| `high_median_ulnar_bifurcation` | `neck_bp` | `8%` | Proximal medial/lateral cord takeoff displacement around axillary sheath | `reconstructed_from_references` |
| `high_sciatic_bifurcation` | `lower_limb` | `12%` | Proximal tibial/common fibular split prior to popliteal apex (`vl_paraneural`) | `reconstructed_from_references` |
