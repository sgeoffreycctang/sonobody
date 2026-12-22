# SonoBody v5.4.0 Source-to-Runtime Geometry Pipeline & Audit Specification (`ARCH-3D` Phase 1–2)

> **Governing Architecture:** [`docs/SONO_3D_MODEL_ARCHITECTURE.md`](file:///home/antigravity/sgeoffreycctang/sonobody/docs/SONO_3D_MODEL_ARCHITECTURE.md) (`ARCH-3D` + `ARCH-IPAD`) · [`docs/EXTRACTION_PIPELINE_AUDIT.md`](file:///home/antigravity/sgeoffreycctang/sonobody/docs/EXTRACTION_PIPELINE_AUDIT.md) · [`docs/briefs/BRIEF_ARCH3D_PHASE2_LOSSLESS_PIPELINE.md`](file:///home/antigravity/sgeoffreycctang/sonobody/docs/briefs/BRIEF_ARCH3D_PHASE2_LOSSLESS_PIPELINE.md)

**Pipeline Audit Tools:**
- [`pipeline/extract_unified.py`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/extract_unified.py) & [`pipeline/unified_schema.py`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/unified_schema.py) (`ARCH-3D` Phase 2 lossless 4-primitive extractor piloted on `neck_bp + upper_limb`)
- [`pipeline/trace_geometry_audit.py`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/trace_geometry_audit.py)
- [`pipeline/validate_seams_and_calibres.py`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/validate_seams_and_calibres.py)
- [`pipeline/check_topology.py`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/check_topology.py)
- [`pipeline/provenance_and_graph.py`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/provenance_and_graph.py)
- [`pipeline/calibrate_presets.py`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/calibrate_presets.py)

---

## 1. End-to-End Stage Flow

*Note: The flowchart below documents the **legacy `v5.0–v5.4` 3-fork pipeline** (`extract_z.py` / `extract_neck_bp.py` / `extract_pod.py`), which is **superseded on `neck_bp + upper_limb` in `ARCH-3D` Phase 2** by the unified lossless 4-primitive extractor (`extract_unified.py` + `unified_schema.py`, `process=False`, `0.0` dropped FL ratio, `maxLandmarkHausdorffMm = 0.1573 mm`). The remaining 5 pods migrate in [Phase 3](file:///home/antigravity/sgeoffreycctang/sonobody/docs/briefs/BRIEF_ARCH3D_PHASE3_WHOLE_BODY_AND_IPAD.md).*

```mermaid
flowchart LR
  A["Z-Anatomy Startup.blend (306.8 MB)"] --> B["audit_and_export_source.py -> source_curves_mm.json"]
  A --> C["extract_z.py / extract_neck_bp.py / extract_pod.py + reviewed_calibre_profiles.json"]
  C --> D["author*.py (VH-ref Kidney, GON Suboccipital Window, BP Variable Tubes, Seam Alignment)"]
  D --> E["fill*.py (Protected Compartment Growth)"]
  E --> F["process*.py (ROI Crop, Watertight Repair, Sheet Extrusion, Fibre/Tendon UV, AO)"]
  F --> G["pack_glb_with_fibres.py (gltfpack -vp 16 Meshopt + keep-extras)"]
  G --> H["provenance_and_graph.py -> master_id_map.json, provenance.json, anatomical_graph_v4.json, neurovascular_curves_v5.json"]
  H --> I["calibrate_presets.py -> public/models/presets_manifest.json"]
```

---

## 2. Coordinate Frame & Master ID Unification (`master_id_map.json`)

Since `v5.1`, **all 7 regional pods share midline `X = 0.000`** (`origin_blender[0] = 0.000` in [`pipeline/config.py`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/config.py)) so asymmetric viscera and cranial hemispheres remain in true bilateral anatomical coordinates (`BLENDER_WORLD` mm: `-X` subject right, `+X` subject left, `-Y` anterior, `+Y` posterior, `+Z` cranial) mapped into pod-local Three.js coordinates (`(dx, dz, -dy)` in metres via `blender_to_three()`):

| Pod ID | Stem | `originMasterMm` `[x, y, z]` | `podWorldOffsetThreeM` `[x, y, z]` | Blender `Z` ROI (m) | Phase 2 Status |
| :--- | :--- | :---: | :---: | :---: | :--- |
| `head_face` | `head_face_v1` | `[0.0, 0.0, 1565.0]` | `[0.000, 0.565, 0.000]` | `[1.420, 1.730]` | `v5.4.0` (`482` meshes; Phase 3) |
| `neck_bp` | `neck_bp_v1` | `[0.0, 5.0, 1410.0]` | `[0.000, 0.410, -0.005]` | `[1.180, 1.600]` | **`ARCH-3D` Phase 2** (`568` meshes) |
| `thorax_abd` | `thorax_abd_v1` | `[0.0, -20.0, 1150.0]` | `[0.000, 0.150, 0.020]` | `[0.890, 1.430]` | `v5.4.0` (`366` meshes; Phase 3) |
| `spine_pain` | `spine_pain_v1` | `[0.0, 40.0, 960.0]` | `[0.000, -0.040, -0.040]` | `[0.800, 1.150]` | `v5.4.0` (`174` meshes; Phase 3) |
| `hip` | `hip_v2` | `[0.0, 2.0, 865.0]` | `[0.000, -0.135, -0.002]` | `[0.660, 1.130]` | `v5.4.0` (`351` meshes; Phase 3) |
| `lower_limb` | `lower_limb_v1` | `[0.0, 25.0, 380.0]` | `[0.000, -0.620, -0.025]` | `[0.005, 0.840]` | `v5.4.0` (`281` meshes; Phase 3) |
| `upper_limb` | `upper_limb_v1` | `[0.0, 25.0, 960.0]` | `[0.000, -0.040, -0.025]` | `[0.699, 1.435]` *(shipped bounds)* | **`ARCH-3D` Phase 2** (`245` meshes) |

[`pipeline/master_id_map.json`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/master_id_map.json) links every pod-local structure ID to a persistent `masterId` across all 7 pods (`2,065` unique `masterId`s, `373` shared cross-pod).

---

## 3. Pre-Bake Curve Preservation & Reviewed Calibre Profiles

1. **Blanket `MIN_R` / `DEFAULT_MIN_R` Removal:** Previous extractors clamped curve control points up to blanket per-structure floors (flattening e.g. `facial_a` `1.00–1.40 mm` to `1.50 mm`, `brachial_a` `2.00–2.50 mm` to `2.80 mm`, raising `8/15` points of `post_tibial_a` `1.00–3.00 mm` to `1.70 mm`, and creating a `0.60 mm` vs `1.90 mm` seam discontinuity on `saphenous` vs `saphenous_n`). All `MIN_R` / `DEFAULT_MIN_R` overrides were removed from legacy extractors, and Phase 2 exports true-calibre elliptical splines directly for GPU `ANALYTIC_TUBE_FIELD` evaluation.
2. **True Source Preservation:** Curves with varying Z-Anatomy control-point radii retain their unmodified radii in [`public/models/neurovascular_curves_v5.json`](file:///home/antigravity/sgeoffreycctang/sonobody/public/models/neurovascular_curves_v5.json) (`reviewedCalibreSource: "source_curve_preserved"`), while GLB display mesh baking enforces only the minimal `MIN_MESH_R_MM = 0.28 mm` triangle-survival guard against `-vp 16` quantization collapse.
3. **Reviewed Proximal-to-Distal Profiles ([`pipeline/reviewed_calibre_profiles.json`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/reviewed_calibre_profiles.json)):** Z-Anatomy curves whose source control points had a constant uniform radius (e.g., `Saphenous nerve.r` `0.50 mm`, `Superior/Middle/Inferior trunk of brachial plexus.r` `1.50 mm`, `Common/Deep/Superficial fibular nerve.r`, `Suprascapular nerve.r`, `Sympathetic trunk.r`, `Femoral artery/vein.r`, `Parotid duct.r`) receive explicit, reviewed proximal-to-distal tapering profiles applied identically across both Blender baking and `neurovascular_curves_v5.json`.

---

## 4. License Compliance & Clean-Room Bilateral Kidney Replacement

- Removed CC-BY-NC `Kidney.r/l` and `Renal pelvis*` from all catalogs and enforced `_NC_BLOCKED_RE` (`132/132` NC-blocked `Startup.blend` objects, `0` leaks in `pipeline/provenance.json` and `tests/anatomy/arch3d_phase2_audit.json`).
- Authored **12 bilateral clean-room NLM Visible Human Female-referenced procedural renal meshes** (`provenanceClass: "original_authored_vh_reference"`, `thorax_abd`: `kidney`/`kidney_l`, `renal_sinus_r/l`, `renal_pelvis_r/l`; `spine_pain`: `kidney_r/l`, `renal_sinus_r/l`, `renal_pelvis_r/l`, plus bilateral `perirenal_fascia_r/l`) anchored to retroperitoneal cryosection dimensions. Internal medullary pyramids are queued for `ARCH-3D` Phase 3.

---

## 5. Recovered Omitted Z-Anatomy Structures & ROI Exclusions

- **`head_face`:** Recovered `Epicranial aponeurosis.r`, `Semispinalis colli muscle.r`, `Transverse facial artery.r`, `Angular artery.r`, `Angular vein.r`, `Common facial vein.r`, `Parotid duct.r`, `Occipital vein.r`, `Nerve to mylohyoid muscle.r`, `Submental artery.r`, `Submental vein.r`, and anterior/posterior divisions of `Retromandibular vein.r`. Upgraded GON suboccipital window (`trapezius_desc`, `semispinalis_cap`, `suboccipital_fascia`, `greater_occipital_n`, `occipital_a` descending branch, `third_occipital_n`).
- **`neck_bp` (Phase 2 pilot `568` meshes: `volumetric_solid=430`, `acoustic_sheet=28`, `analytic_tube=104`, `layered_organ=6`):** Includes recovered vessels/septa plus lossless un-merged Z-Anatomy objects, Loop + ROI landmark bone budgets, and `ACOUSTIC_SHEET` / `ANALYTIC_TUBE_FIELD` emission.
- **`upper_limb` (Phase 2 pilot `245` meshes: `volumetric_solid=169`, `acoustic_sheet=28`, `analytic_tube=44`, `layered_organ=4`):** Arm, elbow, forearm, carpal tunnel, and hand compartments with `lacertus fibrosus`, `Guyon's roof`, `Arcade of Frohse`, flexor/extensor retinacula, and true-calibre `median_n` + recurrent thenar branch.
- **`thorax_abd`:** Recovered `Right superior intercostal vein`, `External/Internal intercostal membrane.r`, `Diaphragmatic fascia`, `Musculophrenic artery/veins.r`, `Lumbar arteries/veins.r`, `Right ascending lumbar vein`, and `Semispinalis thoracis muscle.r`.
- **`spine_pain`:** Recovered `Lumbar arteries/veins.r`, `Right ascending lumbar vein`, `Lateral sacral veins.r`, `Lumbar/Spinal branch of iliolumbar artery.r`, and `Anterior/Posterior root of posterior femoral cutaneous nerve.r`; authored `l1_medial_branch` and `intermuscular_septum_lumbar_r`; disambiguated bilateral display names with `(R)`/`(L)`.
- **`hip` & `lower_limb`:** Recovered `Anterior/Posterior root of posterior femoral cutaneous nerve.r`, `Anterior/Posterior division of internal iliac artery.r` (`hip`), and `Genicular veins.r`, `Lateral/Medial patellar retinaculum.r`, `Superior/Inferior fibular retinaculum.r`, `Anterior/Posterior intermuscular septum of leg.r`, `Oblique popliteal ligament.r` (`lower_limb`); aligned `hip:saphenous <-> lower_limb:saphenous_n` and `hip:fn <-> lower_limb:femoral_n`.

---

## 6. Post-Phase-2 Verified Totals & Seam Architecture

- **Shipped Totals (base `cef4ca2`):** **`2,467` regional structures** (`+ 11` `body_shell` = **`2,478` shipped meshes**, `3,750,748` regional tris / `3,830,627` total tris), **`2,065` persistent `masterId`s** (`373` shared cross-pod), **`2,467` graph nodes / `168` edges / `30` `groupHierarchy` groups** (`schemaVersion: 4.1.0`), **`780` neurovascular curve entries / `1,890` splines** (`neurovascular_curves_v5.json`, `7,498,441 B`, `schemaVersion: 5.1.0`).
- **Phase 2 Pilot Audit ([`tests/anatomy/arch3d_phase2_audit.json`](file:///home/antigravity/sgeoffreycctang/sonobody/tests/anatomy/arch3d_phase2_audit.json)):** `ncLeaks = 0`, `flTotals = 220,026 / 220,026` (`droppedFlRatio = 0.0`), `maxLandmarkHausdorffMm = 0.1573 mm` (limit `<= 0.35 mm`, `35` landmark bones), `growthOverlapVoxels = 0`.
- **Streamed Binary GLB Footprint:** **`28,752,968 B` raw / `20,245,757 B` gz-6** across all 8 GLBs (`body_shell` + 7 regional pods).
- **Bidirectional Seam Continuity (`6/6` Validator Seams + Runtime `activePods[]` 7-Seam Window):**
  - [`pipeline/validate_seams_and_calibres.py`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/validate_seams_and_calibres.py) validates `6/6` pairs: `head_face <-> neck_bp`, `neck_bp <-> thorax_abd`, `neck_bp <-> upper_limb`, `thorax_abd <-> spine_pain`, `hip <-> spine_pain`, and `hip <-> lower_limb` (with the 7th seam `thorax_abd <-> hip` queued for Phase 3; at runtime `activePods[]` continuously binds `1–3` neighboring pods intersecting the probe slab).
  - Historical `v5.0` seam reference gaps: `head_face <-> neck_bp` `0.553 mm`, `neck_bp <-> thorax_abd` `0.530 mm`, `thorax_abd <-> spine_pain` `0.364 mm`, `hip <-> spine_pain` `0.285 mm`, `hip <-> lower_limb` `1.115 mm` (`hip:fn` authored flat-oval vs `lower_limb:femoral_n` Z-Anatomy curve).


