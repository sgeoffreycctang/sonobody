# SonoBody v5.0 Source-to-Runtime Geometry Pipeline & Audit Specification

**Pipeline Audit Tools:**
- [`pipeline/trace_geometry_audit.py`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/trace_geometry_audit.py)
- [`pipeline/validate_seams_and_calibres.py`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/validate_seams_and_calibres.py)
- [`pipeline/check_topology.py`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/check_topology.py)
- [`pipeline/provenance_and_graph.py`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/provenance_and_graph.py)
- [`pipeline/calibrate_presets.py`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/calibrate_presets.py)

---

## 1. End-to-End Stage Flow

```mermaid
flowchart LR
  A["Z-Anatomy Startup.blend (306.8 MB)"] --> B["audit_and_export_source.py -> source_curves_mm.json"]
  A --> C["extract_z.py / extract_neck_bp.py / extract_pod.py + reviewed_calibre_profiles.json"]
  C --> D["author*.py (VH-ref Kidney, GON Suboccipital Window, BP Variable Tubes, Seam Alignment)"]
  D --> E["fill*.py (Protected Compartment Growth)"]
  E --> F["process*.py (ROI Crop, Watertight Repair, Sheet Extrusion, Fibre/Tendon UV, AO)"]
  F --> G["pack_glb_with_fibres.py (gltfpack -vp 16 Meshopt)"]
  G --> H["provenance_and_graph.py -> master_id_map.json, provenance.json, anatomical_graph_v4.json, neurovascular_curves_v5.json"]
  H --> I["calibrate_presets.py -> public/models/presets_manifest.json"]
```

---

## 2. Coordinate Frame & Master ID Unification (`master_id_map.json`)

Every regional pod shares a deterministic mapping from Z-Anatomy master world coordinates (`BLENDER_WORLD` mm: `-X` subject right, `+X` subject left, `-Y` anterior, `+Y` posterior, `+Z` cranial) into pod-local Three.js coordinates (`(dx, dz, -dy)` in metres via `blender_to_three()` in [`pipeline/config.py`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/config.py)):

| Pod ID | Stem | `originMasterMm` `[x, y, z]` | `podWorldOffsetThreeM` `[x, y, z]` | Blender `Z` ROI (m) |
| :--- | :--- | :---: | :---: | :---: |
| `head_face` | `head_face_v1` | `[-15.0, 0.0, 1565.0]` | `[-0.015, 0.565, 0.000]` | `[1.420, 1.730]` |
| `neck_bp` | `neck_bp_v1` | `[-85.0, 5.0, 1410.0]` | `[-0.085, 0.410, -0.005]` | `[1.180, 1.600]` |
| `thorax_abd` | `thorax_abd_v1` | `[-65.0, -20.0, 1150.0]` | `[-0.065, 0.150, 0.020]` | `[0.890, 1.430]` |
| `spine_pain` | `spine_pain_v1` | `[0.0, 40.0, 960.0]` | `[0.000, -0.040, -0.040]` | `[0.800, 1.150]` |
| `hip` | `hip_v2` | `[-82.0, 2.0, 865.0]` | `[-0.082, -0.135, -0.002]` | `[0.660, 1.130]` |
| `lower_limb` | `lower_limb_v1` | `[-78.0, 25.0, 380.0]` | `[-0.078, -0.620, -0.025]` | `[0.005, 0.840]` |

[`pipeline/master_id_map.json`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/master_id_map.json) links every pod-local structure ID to a persistent `masterId` across all 6 pods (eliminating historical collisions such as `neck_bp:biceps_lh` = *Long head of biceps brachii* vs `hip:biceps_lh` = *Long head of biceps femoris*, and `thorax_abd:iliocostalis_l` = *Iliocostalis lumborum.r* vs `spine_pain:iliocostalis_l` = *Iliocostalis lumborum.l*).

---

## 3. Pre-Bake Curve Preservation & Reviewed Calibre Profiles

1. **Blanket `MIN_R` / `DEFAULT_MIN_R` Removal:** Previous extractors clamped curve control points up to blanket per-structure floors (flattening e.g. `facial_a` `1.00–1.40 mm` to `1.50 mm`, `brachial_a` `2.00–2.50 mm` to `2.80 mm`, raising `8/15` points of `post_tibial_a` `1.00–3.00 mm` to `1.70 mm`, and creating a `0.60 mm` vs `1.90 mm` seam discontinuity on `saphenous` vs `saphenous_n`). All `MIN_R` / `DEFAULT_MIN_R` overrides were removed from `extract_z.py`, `extract_neck_bp.py`, `extract_pod.py`, and all `catalog_*.py` modules.
2. **True Source Preservation:** Curves with varying Z-Anatomy control-point radii retain their unmodified radii in [`public/models/neurovascular_curves_v5.json`](file:///home/antigravity/sgeoffreycctang/sonobody/public/models/neurovascular_curves_v5.json) (`reviewedCalibreSource: "source_curve_preserved"`), while GLB display mesh baking enforces only the minimal `MIN_MESH_R_MM = 0.28 mm` triangle-survival guard against `-vp 16` quantization collapse.
3. **Reviewed Proximal-to-Distal Profiles ([`pipeline/reviewed_calibre_profiles.json`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/reviewed_calibre_profiles.json)):** Z-Anatomy curves whose source control points had a constant uniform radius (e.g., `Saphenous nerve.r` `0.50 mm`, `Superior/Middle/Inferior trunk of brachial plexus.r` `1.50 mm`, `Common/Deep/Superficial fibular nerve.r`, `Suprascapular nerve.r`, `Sympathetic trunk.r`, `Femoral artery/vein.r`, `Parotid duct.r`) receive explicit, reviewed proximal-to-distal tapering profiles applied identically across both Blender baking and `neurovascular_curves_v5.json`.

---

## 4. License Compliance & Clean-Room Kidney Replacement

- Removed CC-BY-NC `Kidney.r` from `pipeline/catalog_thorax_abd.py` and verified zero Z-Anatomy `Kidney` or `Inner Ear` objects appear anywhere in `catalog*.py`, `provenance.json`, `master_id_map.json`, or shipped manifests.
- Authored an original procedural right kidney (`kidney`, `provenanceClass: "original_authored_vh_reference"`, `license: "CC0 / MIT-repo"`) in [`pipeline/author_thorax_abd.py`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/author_thorax_abd.py) anchored to Visible Human Female retroperitoneal dimensions (`~104 × 55 × 43 mm`, medial renal hilum, carved strictly clear of `quad_lumb`, `psoas_major`, `liver`, `diaphragm`, `rib11`, `rib12`, `l1–l3`).

---

## 5. Recovered Omitted Z-Anatomy Structures & ROI Exclusions

- **`head_face`:** Recovered `Epicranial aponeurosis.r`, `Semispinalis colli muscle.r`, `Transverse facial artery.r`, `Angular artery.r`, `Angular vein.r`, `Common facial vein.r`, `Parotid duct.r`, `Occipital vein.r`, `Nerve to mylohyoid muscle.r`, `Submental artery.r`, `Submental vein.r`, and anterior/posterior divisions of `Retromandibular vein.r`. Upgraded GON suboccipital window (`trapezius_desc`, `semispinalis_cap`, `suboccipital_fascia`, `greater_occipital_n`, `occipital_a` descending branch, `third_occipital_n`).
- **`neck_bp`:** Recovered `(Deep branch of transverse cervical artery).r`, `(Superficial branch of transverse cervical artery).r`, `Deep cervical artery.r`, `Lateral/Medial intermuscular septum of arm.r`, `Subscapular artery/vein.r`, `Anterior circumflex humeral vein.r`, `Sympathetic nerves.r`, `Muscular branches of axillary nerve.r`, `Inferior lateral brachial cutaneous nerve.r`, and `Semispinalis colli muscle.r`. *(Excluded `(Communicating branch of median nerve with ulnar nerve).r` because its Z-Anatomy coordinates `Z = 854–868 mm` lie in the distal forearm/palm, outside `neck_bp` ROI `1180–1600 mm`.)*
- **`thorax_abd`:** Recovered `Right superior intercostal vein`, `External/Internal intercostal membrane.r`, `Diaphragmatic fascia`, `Musculophrenic artery/veins.r`, `Lumbar arteries/veins.r`, `Right ascending lumbar vein`, and `Semispinalis thoracis muscle.r`.
- **`spine_pain`:** Recovered `Lumbar arteries/veins.r`, `Right ascending lumbar vein`, `Lateral sacral veins.r`, `Lumbar/Spinal branch of iliolumbar artery.r`, and `Anterior/Posterior root of posterior femoral cutaneous nerve.r`; authored `l1_medial_branch` and `intermuscular_septum_lumbar_r`; disambiguated bilateral display names with `(R)`/`(L)`.
- **`hip` & `lower_limb`:** Recovered `Anterior/Posterior root of posterior femoral cutaneous nerve.r`, `Anterior/Posterior division of internal iliac artery.r` (`hip`), and `Genicular veins.r`, `Lateral/Medial patellar retinaculum.r`, `Superior/Inferior fibular retinaculum.r`, `Anterior/Posterior intermuscular septum of leg.r`, `Oblique popliteal ligament.r` (`lower_limb`); aligned `hip:saphenous <-> lower_limb:saphenous_n` and `hip:fn <-> lower_limb:femoral_n` seamlessly across the `hip <-> lower_limb` seam.

---

## 6. Verified Pipeline Trace & Seam Audit Summary

- **Shipped Totals:** **`777` structures** (`771` closed solid non-skin + `6` skin `outer_envelope` meshes), **`634` persistent `masterId`s** (`127` shared cross-pod), **`777` graph nodes / `146` edges** (`BP max junction gap = 0.114 mm`), **`306` neurovascular curve entries** (`207` varying source curves + `55` reviewed clinical profiles + authored curves).
- **Bundle Budget:** **`13.84 MB` raw / `10.14 MB` gzipped** across the 6 compressed regional GLBs (plus `0.31 MB` `body_shell.glb`), well within the `18.5 MB` raw / `26.0 MB` standalone HTML limit.
- **Bidirectional Seam Continuity (`validate_seams_and_calibres.py`):**
  - `head_face <-> neck_bp` (`12` shared): `maxMinSurfGap = 0.553 mm`, `maxCurveGap = 0.000 mm`, `maxCalStep = 0.0000 mm`
  - `neck_bp <-> thorax_abd` (`39` shared): `maxMinSurfGap = 0.530 mm`, `maxCurveGap = 1.082 mm`, `maxCalStep = 0.0000 mm`
  - `thorax_abd <-> spine_pain` (`25` shared): `maxMinSurfGap = 0.364 mm`, `maxCurveGap = 0.000 mm`, `maxCalStep = 0.0000 mm`
  - `hip <-> spine_pain` (`34` shared): `maxMinSurfGap = 0.285 mm`, `maxCurveGap = 0.000 mm`, `maxCalStep = 0.0001 mm`
  - `hip <-> lower_limb` (`26` shared): `maxMinSurfGap = 1.115 mm`, `maxCurveGap = 1.473 mm` (authored `hip:fn` flat-oval widening vs `lower_limb:femoral_n` raw Z-Anatomy curve)

