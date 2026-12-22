# Brief: `ARCH-3D` Phase 2 — Unified Lossless Z-Anatomy Extractor & Pilot Seam (`neck_bp + upper_limb`)

> **Status:** `READY FOR EXECUTION AFTER PHASE 1`
> **Governing Spec:** [`docs/SONO_3D_MODEL_ARCHITECTURE.md`](../SONO_3D_MODEL_ARCHITECTURE.md) (`APPROVED 2026-12-22`) & [`docs/EXTRACTION_PIPELINE_AUDIT.md`](../EXTRACTION_PIPELINE_AUDIT.md)
> **Packaging Priority:** Full-fidelity streamed binary GLBs for Web/PWA & Native iPad App (`ARCH-IPAD`) — freed from single-file base64 `sonobody.html` cap.

---

## 1. Objective & Definition of Done

Replace the 3 divergent `extract*.py` / `process*.py` script forks (`hip`, `neck_bp`, generic `pod`) with a **single unified schema-driven Z-Anatomy extractor** operating directly on the SHA-256-verified pre-2027 `Startup.blend` (`306,838,281 B`, `CC BY-SA 4.0`) + `TA2.csv`. Pilot full-fidelity 4-primitive output on **`neck_bp + upper_limb`** (highest-value continuous seam: `ISB → SCB → CCB → AXB → arm → elbow → forearm → carpal tunnel`) before rolling out the remaining 5 pods in Phase 3.

## 2. Environment Bootstrap (Fresh Cloud VM)

```bash
python3 scripts/fetch_startup_blend.py     # downloads & SHA-256-verifies from Google Drive (fallback: GitHub bb293be)
sudo apt-get update && sudo apt-get install -y blender
# Ensure /home/antigravity/.venv-sp has: trimesh numpy scipy pillow manifold3d scikit-image fast-simplification embreex
python3 scripts/check_env.py
```

## 3. Core Pipeline Changes (`pipeline/`)

1. **Unified Default-Include / Explicit-Exclude Ingestion:**
   - Replace hardcoded opt-in `catalog*.py` allowlists with one schema-driven manifest mapping all `3,915` non-empty `MESH`/`CURVE` objects in `Startup.blend` (enriched with `TA2.csv` taxonomy).
   - **Mandatory Compliance Exclusion:** Strictly block the `132` `CC-BY-NC` / `CC-BY-NC-SA` objects (`Kidney*`, `Renal pelvis*`, `Inner Ear*`/Ossicles) via `_NC_BLOCKED_RE` + non-geometric text/camera/light/UI helpers (`0` NC leaks). Preserve clean-room NLM VH Female renal structures (with added internal medullary pyramids in Phase 3).
   - Tag every exported asset in `provenance.json` with exact license class (`CC BY-SA 4.0`, `CC BY-SA 3.0`, `CC BY 4.0`, `NLM VH PD`, or `original_authored`) to keep future iPad App Store governance auditable.

2. **Preserve 1:1 Anatomical Identity & Material Flags:**
   - Replace `trimesh.Trimesh(V, F, process=True)` with **`process=False`** wherever face-aligned attributes (`FL` tendon/cartilage flags, vertex groups) exist — enforcing **`0%` dropped material flags**.
   - Remove destructive `15 mm` PCA `TENDON_CAP` wipe; preserve true mid-belly/central aponeurotic flags from Z-Anatomy and author explicit internal `ACOUSTIC_SHEET` central aponeuroses where needed.
   - Stop merging distinct sono-relevant objects via `GROUPS` (`bmesh` fusion); retain individual meshes/curves and express logical groupings in `anatomical_graph`.

3. **Eliminate Destructive Blobs, Caps & Box Clips:**
   - Remove `fill*.py` Marching-Cubes dilation (`3–20 mm` growth) on native Z-Anatomy muscles so natural echogenic intermuscular fat cleavage planes remain intact.
   - Remove flat `cap=False` ROI box clips: assign whole structures to owning pods or cut only along shared anatomical seam planes with deterministic watertight capping.
   - Replace fixed `5,500`-tri bone / `2,000`-tri nerve caps with **Loop subdivision + curvature/ROI-weighted budgets** (`8k–18k` tris on landmark zones like C6 vs C7 tubercles, 1st rib, clavicle, coracoid, humeral epicondyles, scaphoid/pisiform/hamate pillars). Do not trigger SDF voxel remeshing on repairable meshes.

4. **Pilot 4-Primitive Emission (`neck_bp + upper_limb`):**
   - `VOLUMETRIC_SOLID`: Full-fidelity bones, native muscles, glands, lymph nodes, bursae, and explicit interscalene/axillary/subcutis fat pads.
   - `ACOUSTIC_SHEET`: Open 2-manifold sheets (`thicknessMm`, `anisotropy`, `continuityId`) for **carotid sheath**, **axillary neurovascular sheath**, **interscalene perineural sheath**, **continuous C5–T2 prevertebral fascia**, **clavipectoral fascia**, **lacertus fibrosus**, **Guyon's roof**, **Arcade of Frohse**, flexor/extensor retinacula, and key internal aponeuroses.
   - `ANALYTIC_TUBE_FIELD`: True-calibre elliptical splines (`rMajor`, `rMinor`, `roll`, zero `MIN_MESH_R_MM = 0.28 mm` inflation) exported for GPU evaluation — incl. flattened carpal-tunnel `median_n` + recurrent thenar branch, continuous `bp_c5..t1` roots anchored to neural foramina/DRGs, complete `SCP` supraclavicular branches, and seamless `neck_bp ↔ upper_limb` trunks/cords/terminal nerves.
   - `LAYERED_ORGAN_OR_CARTILAGE`: `0.8–2.2 mm` hyaline articular cartilage caps (shoulder/elbow/wrist `FL == 2` surfaces), layered trachea/esophagus wall + air lumen, and explicit `vesselKind` (`artery` vs `vein`).

5. **Binary Streaming Pack (iPad-Friendly):**
   - Emit meshopt-compressed binary GLBs (`pack_glb_with_fibres.py` — test higher `-vp` precision / larger per-pod budgets without violating `< 65k` verts per primitive or `1/32` UV artifacts) + updated manifests and `anatomical_graph`.

## 4. Mandatory Quality & Non-Regression Gates

- `0` `CC-BY-NC` leaks (`fetch_external_references.py` / `rights_register.json` check).
- `0%` dropped material flags across tendon/cartilage tags.
- **Landmark Hausdorff drift `<= 0.35 mm`** vs un-decimated `Startup.blend` source on C6/C7 tubercles, 1st rib, coracoid, epicondyles, scaphoid/pisiform/hamate.
- **`0` disconnected nerve/ramus stubs** in `anatomical_graph`.
- **Cross-seam B-mode continuity test:** Continuous live sweep from `ISB → SCB → CCB → AXB → elbow_median → wrist_carpal` with `0` amputated caps, `0` `id = 0` dropouts, and `0` calibre jumps across `neck_bp ↔ upper_limb`.
- Preserve `R01` `mean_abs_diff = 0.0`, `verify_us_quality.py`, and existing bilateral presets.

## 5. Rollout Gate to Phase 3

Once `neck_bp + upper_limb` pass all gates and user inspects visual B-mode + 3D renders, roll the unified extractor across the remaining 5 pods (`head_face`, `thorax_abd`, `spine_pain`, `hip`, `lower_limb`) — adding `thorax_abd ↔ hip` seam continuity, `spine_pain` `tlf_ant`, `SCTL`, `linea semilunaris`, `Vloka` internal TN/CPN septum, `T1–T12` dorsal rami, `C3–L5` MBBs, facet capsules, `Kager's`/epidural fat pads, layered GI/bladder/gallbladder, and clean-room VH renal pyramids.
