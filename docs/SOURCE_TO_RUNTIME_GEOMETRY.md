# SonoBody v6.0.0 Source-to-Runtime Geometry Pipeline & Audit Specification (`ARCH-3D` Complete Whole-Body)

> **Governing Architecture:** [`docs/SONO_3D_MODEL_ARCHITECTURE.md`](file:///home/antigravity/sgeoffreycctang/sonobody/docs/SONO_3D_MODEL_ARCHITECTURE.md) (`ARCH-3D` + `ARCH-IPAD`) · [`docs/SOURCE_TO_PRODUCTION_AUDIT.md`](file:///home/antigravity/sgeoffreycctang/sonobody/docs/SOURCE_TO_PRODUCTION_AUDIT.md) (`v6.0.0`, `7,184` objects audited → `3,061` shipped meshes)  
> **Baseline Anatomical Sex:** **Adult male** (`0` female reproductive organs; female pelvic/breast pod variant planned for `v6.1+`)

**Pipeline & Verification Tools:**
- [`pipeline/extract_unified.py`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/extract_unified.py), [`pipeline/unified_schema.py`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/unified_schema.py), [`pipeline/lossless_geometry.py`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/lossless_geometry.py), & [`pipeline/emit_primitives.py`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/emit_primitives.py) (unified lossless 4-primitive extractor rolled across **all 7 pods**)
- [`pipeline/mesh_repair.py`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/mesh_repair.py) (IEEE-754 `float32` half-up quantization parity under `gltfpack -vp 16`, eliminating `peritoneum` quantized slivers)
- [`pipeline/trace_geometry_audit.py`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/trace_geometry_audit.py)
- [`pipeline/validate_seams_and_calibres.py`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/validate_seams_and_calibres.py) (`7/7` seams)
- [`pipeline/check_topology.py`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/check_topology.py) (`7/7` pods, `0` non-skin defects)
- [`pipeline/provenance_and_graph.py`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/provenance_and_graph.py)
- [`tests/anatomy/verify_anatomical_precision.py`](file:///home/antigravity/sgeoffreycctang/sonobody/tests/anatomy/verify_anatomical_precision.py) (`v2.0.0`, **`286 / 286` PASS**)

---

## 1. End-to-End Unified Lossless Stage Flow (`v6.0.0`)

All 7 regional pods run the unified `ARCH-3D` lossless 4-primitive pipeline (`process=False`, `0.0` dropped `FL` ratio, `0` `fill*.py` Marching-Cubes muscle blobs, `132/132` `CC-BY-NC` blocked, `0` leaks):

```mermaid
flowchart LR
  A["Z-Anatomy Startup.blend (306.84 MB, Drive SonoBody_3D_Sources)"] --> B["extract_unified.py + unified_schema.py (7,184 audited, 600 Wave A/B delta)"]
  B --> C["lossless_geometry.py (ROI-adaptive PN-Hermite bones + conformally draped sheets)"]
  C --> D["emit_primitives.py (4 primitives: solid / acoustic_sheet / analytic_tube / layered_organ)"]
  D --> E["mesh_repair.py (IEEE-754 f32 half-up -vp 16 sliver guard)"]
  E --> F["pack_glb_with_fibres.py (gltfpack -vp 16 -kv -vtf -ke Meshopt)"]
  F --> G["provenance_and_graph.py -> provenance.json (6.0.0), master_id_map.json, anatomical_graph_v4.json (4.2.0), neurovascular_curves_v5.json (5.1.0)"]
  G --> H["validate_seams_and_calibres (7/7), check_topology (7/7), test:meshes (3,049), verify_anatomical_precision (286/286)"]
```

---

## 2. Coordinate Frame & Complete 7-Pod Table (`v6.0.0`, `3,049` Pod + `12` Shell = `3,061` Meshes)

All 7 regional pods share midline **`X = 0.000`** (`origin_blender[0] = 0.000`, `BLENDER_WORLD` mm: `-X` right, `+X` left, `-Y` anterior, `+Y` posterior, `+Z` cranial → pod-local Three.js metres `(dx, dz, -dy)`):

| Pod ID | GLB File | `originMasterMm` | `podWorldOffsetThreeM` | Shipped | Solids | Sheets | Skin | Raw Size | Gzip Size |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `head_face` | `head_face_v1.glb` | `[0, 0, 1565]` | `[0.000, 0.565, 0.000]` | **595** | 568 | 26 | 1 | 11.23 MB | 7.91 MB |
| `neck_bp` | `neck_bp_v1.glb` | `[0, 5, 1410]` | `[0.000, 0.410, -0.005]` | **621** | 587 | 33 | 1 | 11.91 MB | 8.19 MB |
| `thorax_abd` | `thorax_abd_v1.glb` | `[0, -20, 1150]` | `[0.000, 0.150, 0.020]` | **469** | 431 | 37 | 1 | 11.94 MB | 8.62 MB |
| `spine_pain` | `spine_pain_v1.glb` | `[0, 40, 960]` | `[0.000, -0.040, -0.040]` | **214** | 198 | 15 | 1 | 5.04 MB | 3.47 MB |
| `hip` | `hip_v2.glb` | `[0, 2, 865]` | `[0.000, -0.135, -0.002]` | **388** | 359 | 28 | 1 | 8.19 MB | 5.66 MB |
| `lower_limb` | `lower_limb_v1.glb` | `[0, 25, 380]` | `[0.000, -0.620, -0.025]` | **403** | 358 | 44 | 1 | 9.14 MB | 6.36 MB |
| `upper_limb` | `upper_limb_v1.glb` | `[0, 25, 960]` | `[0.000, -0.040, -0.025]` | **359** | 326 | 32 | 1 | 6.65 MB | 4.48 MB |
| **Total (7 Pods)** | **7 GLBs** | — | — | **3,049** | **2,827** | **215** | **7** | **64.09 MB** | **44.70 MB** |
| `body_shell` | `body_shell.glb` | — | whole-body overview | **12** | 11 | 0 | 1 | 0.97 MB | 0.76 MB |

- **`primitiveClass` totals (`provenance.json` `6.0.0`):** `volumetric_solid: 2,412`, `analytic_tube: 382`, `acoustic_sheet: 215`, `layered_organ: 40`.
- **Master IDs & TA2:** [`pipeline/master_id_map.json`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/master_id_map.json) links **`2,549` unique `masterId`s** (**`440` cross-pod shared**), with **`2,644 / 3,049` (`86.7%`) `ta2Id` coverage**.
- **Runtime Physics Typo Fix:** Fixed nonexistent `MODEL.SOLID_VISCUS` / `MODEL.CARTILAGE` references in [`src/anatomy/tissueProperties.ts`](file:///home/antigravity/sgeoffreycctang/sonobody/src/anatomy/tissueProperties.ts).

---

## 3. Pre-Bake Curve Field & IEEE-754 Quantization Parity

1. **Zero Blanket `MIN_R` Overrides:** [`public/models/neurovascular_curves_v5.json`](file:///home/antigravity/sgeoffreycctang/sonobody/public/models/neurovascular_curves_v5.json) (`schemaVersion: 5.1.0`, `12.54 MB`) stores **`964` structures / `2,158` splines** (`589` `source_curve_preserved`, `73` `reviewed_clinical_profile`), rendered via GPU `ANALYTIC_TUBE_FIELD` (`512`-seg packer, preserved ellipticity, deformation/respiration/rank).
2. **Quantized Sliver Elimination (`pipeline/mesh_repair.py`):** Matches `gltfpack -vp 16` IEEE-754 `float32` half-up rounding identically in Python repair passes, eliminating `peritoneum` quantized slivers so **all `3,049` pod structures pass with `0` open/non-manifold/degenerate non-skin edges**.
3. **ROI-Adaptive PN-Hermite Bones & Draped Sheets:** High-priority ultrasound landmark bones retain crisp curved profiles (`sagitta = 0.1033 mm` verified in `v5.7.0`), while **`215` conformally draped open 2-manifold `ACOUSTIC_SHEET`s** render via the `sheetLabel` MRT pass without slab artifacts.

---

## 4. License Compliance & Clean-Room Replacements

- **Strict NC Guard (`_NC_BLOCKED_RE`):** **`132 / 132`** `CC-BY-NC` / `CC-BY-NC-SA` objects blocked; **`0` leaks** in `provenance.json`, `rights_register.json`, and `source_to_production_audit.{json,csv}`.
- **Clean-Room Renal System (`20` pod meshes + `body_shell:shell_kidneys`):** Bilateral NLM Visible Human Female-referenced `kidney`/`kidney_r`, `kidney_l`, `renal_sinus_r/l`, `renal_pelvis_r/l`, `renal_pyramids_r/l`, and `perirenal_fascia_r/l` across `thorax_abd` and `spine_pain`, plus `shell_kidneys` (`3,056` tris) in `body_shell.glb` (`211,579` total shell tris).
- **Clean-Room Middle/Inner Ear & `CN VIII` (`22` `head_face` meshes):** Bilateral `vestibulocochlear_n`, `cochlear_n`, `vestibular_n`, `cochlear_nuclei`, `vestibular_nuclei`, `tympanic_membrane`, `malleus`, `incus`, `stapes`, `cochlea`, `vestibule_semicircular_canals` (`zAnatomyObject: null`, `srcObjects: []`).

---

## 5. `v6.0.0` Wave A–D Additions Summary (`600` Delta Objects Extracted)

- **`head_face` (`595`):** Bilateral `epicranial_aponeurosis_l`, 12 cortical lobes, `midbrain`/`pons`/`medulla_oblongata`, `thalamus`/`caudate_nucleus`/`lentiform_putamen_pallidum_r/l`, `transverse/sigmoid_sinus_r/l`, Circle of Willis/cerebellar/cortical `analytic_tube`s, `zonular_fibres_r/l`, `falx_cerebelli`, clean-room ear/`CN VIII`, `mental_n` gap closed (`0.277 mm`).
- **`neck_bp` (`621`):** `arytenoid_cart_only/_l`, `corniculate_cuneiform_cart/_l`, clean-room `alar_fascia`, `buccopharyngeal_fascia`, `right_lymphatic_duct`, continuous `phrenic_n/_l` into `thorax_abd`, `bp_c5` index `534 >= 170`.
- **`thorax_abd` (`469`) & `spine_pain` (`214`):** 8 Couinaud liver segments (`liver_seg_i_caudate..viii`, `parentOrganId: "liver"`), `iliocostalis_lumb_r/l`, `multifidus_lumb_r/l`, 5 watertight single-component cardiac walls (`myocardium_lv/rv/la/ra`, `interventricular_septum`) + `rca`/`lca_main`/`lad_a`/`lcx_a`, 24 bilateral `t1..t12_dorsal_ramus/_l`, `thoracic_duct` + `cisterna_chyli`, continuous `phrenic_n/_l`, sliver-free `peritoneum`, `epidural_venous_plexus`, `l_facet_cartilage_r/l`.
- **`upper_limb` (`359`):** Removed duplicate `sup_radial_n/_l` (kept `sbrn/_l`), `nail_plate_hand/_l`, `tfcc_disc/_l`, `scapholunate_lig/_l`, `lunotriquetral_lig/_l`, `coracohumeral_lig/_l`, `fds/fdp_tendons_2_5/_l`, `annular_pulleys_a1_a5/_l`.
- **`hip` (`388`, adult male baseline):** `ductus_deferens_r/l` → `viscus`, clean-room `puborectalis/_l`, `perineal_membrane`, `bulbospongiosus`, `ischiocavernosus_r/l`, `external_urethral_sphincter`, `internal_anal_sphincter`, `alcocks_pudendal_canal_r/l`, `cremaster_m_r/l`, `internal_spermatic_fascia_r/l`, `tunica_vaginalis_r/l`, `bladder_lumen`.
- **`lower_limb` (`403`):** `edl_tendon/_l`, `nail_plate_foot/_l`, `atfl/_l`, `cfl/_l`, `ptfl/_l`, `deltoid_lig/_l`, `spring_calcaneonavicular_lig/_l`, `quadriceps_tendon/_l`, `patellar_tendon/_l`, `patellar`/`tibial_plateau`/`tibial_plafond` cartilages, `plantar_plates_pulleys/_l`.
- **`body_shell` (`12`):** Added clean-room NLM VH `shell_kidneys` (`3,056` tris).

---

## 6. Verified Graph & 7-Seam Totals

- **Anatomical Graph ([`public/models/anatomical_graph_v4.json`](file:///home/antigravity/sgeoffreycctang/sonobody/public/models/anatomical_graph_v4.json), `4.2.0`):** **`3,049` nodes**, **`167` edges**, **`305` `groupHierarchy` edges** (`BP max gap = 0.097 mm` / validator `0.122 mm`).
- **7/7 Bidirectional Seams (`validate_seams_and_calibres.py`, `errors = 0`):** `head_face <-> neck_bp`, `neck_bp <-> thorax_abd`, `neck_bp <-> upper_limb`, `thorax_abd <-> spine_pain`, `thorax_abd <-> hip`, `hip <-> spine_pain`, and `hip <-> lower_limb`. At runtime, `activePods[]` seamlessly binds `1–3` neighboring pods intersecting the probe slab.
