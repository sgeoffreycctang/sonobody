# SonoBody v4.0.0 Anatomical Reference & Provenance

**Baseline Provenance Anchor:** Z-Anatomy `Startup.blend` (`306,838,281` bytes, SHA-256 `9f08a17ea0115fed80b2a73ecdf0a1bc2ab2f6956f37c593ce23d513ea35afcd`, GPLv3 / CC-BY-SA-4.0)  
**Machine-Readable Manifest:** [pipeline/provenance.json](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/provenance.json) (`717` total structures across 6 regional pods)  

---

## 1. Source Data Provenance & Licensing Boundary

1. **Present in Repository (Compressed Runtime Derivatives):**
   - `public/models/body_shell.glb` + 6 regional Meshopt-compressed GLBs (`head_face_v1.glb`, `neck_bp_v1.glb`, `thorax_abd_v1.glb`, `spine_pain_v1.glb`, `hip_v2.glb`, `lower_limb_v1.glb`) totaling `13.39 MB` (`9.86 MB` gzipped) for non-skin+skin pods, plus `body_shell.glb`.
   - Every structure carries an explicit `provenanceClass` (`z_anatomy_direct`, `reconstructed_from_references`, `procedural_sheet`, `compartment_fill`) and `validationStatus` in [pipeline/provenance.json](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/provenance.json).
2. **Absent from Checkout (`BLOCKED BY MISSING SOURCE DATA` for Scratch Blender Extraction):**
   - The `306.8 MB` external Blender scene `Startup.blend` is **not** checked into the repository or present in the cloud VM (`scripts/check_env.py` reports `[WARN] (OPT) startup_blend: not present`).
   - Full raw re-extraction requires setting `Z_ANATOMY_BLEND=/path/to/Startup.blend` (or passing `--blend-path`) under Z-Anatomy's GPLv3 / CC-BY-SA-4.0 terms. Without `Startup.blend`, downstream mesh repair, variable-calibre sweep generation, graph generation, `gltfpack` packing, and topology/preset verification run directly against the decoded released GLBs and intermediate pipeline assets.
3. **Educational Disclosure:**
   - All anatomical geometries represent a single synthetic educational atlas + documented variants — never live patient anatomy.

---

## 2. Variable-Calibre Nerve Modelling (`B2`)

Previous versions relied on fixed ellipse radii (e.g., `~2.1 mm` C8, `~2.0 mm` T1, `~2.1 mm` cords, `~1.0 mm` phrenic) and per-structure extraction floors (`2.3 mm` superior trunk, `2.1 mm` median, `1.9 mm` ulnar, `2.2 mm` radial, `1.7 mm` musculocutaneous, `1.2 mm` generic fallback).

In v4.0.0 ([pipeline/nerve_profiles.py](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/nerve_profiles.py), [pipeline/mesh_repair.py](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/mesh_repair.py), and [src/anatomy/anatomicalFields.ts](file:///home/antigravity/sgeoffreycctang/sonobody/src/anatomy/anatomicalFields.ts)):
- Centerline knots store arc-length-parameterized `(majorDiameterMm, minorDiameterMm, twistRad, fascicleCount, epineurialRatio)` descriptors rather than global radius floors (`area = π · semiMajor · semiMinor`).
- Swept cross-sections use rotation-minimizing parallel transport frames (`swept_tube`), preventing torsion flips along curved cervical, lumbar, and limb trajectories.
- Segment identities persist across trunk bifurcations/divisions via explicit `proximalConnections`, `distalConnections`, and `surroundingCompartments` edges inside [`anatomical_graph_v4.json`](file:///home/antigravity/sgeoffreycctang/sonobody/public/models/anatomical_graph_v4.json).
- Fine structures smaller than macro-voxel grid spacing retain analytic field priors (`FasciaFieldPrior` & neural internal architecture overrides) so acoustic visibility is governed by physics (`centreFrequencyMHz`, beam width, acoustic obstruction) rather than mesh disappearance.

---

## 3. Layered Fascia, Sliding Interfaces & Compartment Protection (`B4`)

- **Explicit Interface Priors ([src/anatomy/anatomicalFields.ts](file:///home/antigravity/sgeoffreycctang/sonobody/src/anatomy/anatomicalFields.ts)):** Records local thickness (`0.37–0.98 mm` with variance), bi-lamellar collagen orientations, `collagenDispersion`, bony/muscular `attachmentZones`, physiologic `slidingAllowanceMm`, and `acousticBoundaryGain` across all 6 regions (e.g., `smas_fascia`, `masseteric_fascia`, `temp_fascia_sup/deep`, `tmj_capsule`, `inv_cerv_fascia`, `prevert_fascia`, `clavipect_fascia`, `fascia_lata`, `fascia_iliaca`, `vl_paraneural`).
- **Protected Muscle Compartment Growth ([pipeline/fill_neck_bp.py](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/fill_neck_bp.py), [tests/anatomy/fill_neck_bp_audit.json](file:///home/antigravity/sgeoffreycctang/sonobody/tests/anatomy/fill_neck_bp_audit.json)):** Audited `1.2 mm` grid compartment growth (`scm`, `scalenus_ant/med/post`, `sternohyoid`, `sternothyroid`, `omohyoid`, `levator_scap`, `longus_colli`, `pec_maj_clav`, `pec_minor`, `subclavius`, `coracobrach`, `biceps`, `supraspinatus`, `trapezius_desc`) while enforcing a rigid exclusion mask across `83` protected neurovascular and fascial structures (`growthOverlapVoxels = {}`, minimum C5–C7-to-scalene clearances preserved `0.084–0.236 mm`).

---

## 4. Selectable Anatomical Variants (`src/anatomy/anatomicalVariants.ts`)

| Variant ID | Region | Reference Prevalence | Structural Modelling Effect | Validation Status |
| :--- | :--- | :--- | :--- | :--- |
| `canonical` | `all` | `72%` | Baseline textbook neurovascular & fascial relationships | `z_anatomy_measured` (`IMPLEMENTED — CLINICAL VALIDATION PENDING`) |
| `c5_anterior_scalene_piercing` | `neck_bp` | `14%` | Smooth C5 ventral ramus shift `[+3.8 mm, 0, +6.2 mm]` relative to `scalenus_ant` at ISB level | `reconstructed_from_references` |
| `high_median_ulnar_bifurcation` | `neck_bp` | `8%` | Proximal medial/lateral cord takeoff displacement around axillary sheath | `reconstructed_from_references` |
| `high_sciatic_bifurcation` | `lower_limb` | `12%` | Proximal tibial/common fibular split prior to popliteal apex (`vl_paraneural`) | `reconstructed_from_references` |
