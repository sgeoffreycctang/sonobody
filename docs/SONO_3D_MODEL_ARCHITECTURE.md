# SonoBody — Sono-First Multi-Primitive 3D Model Architecture (`ARCH-3D`)

> **Status:** `PROPOSED — Awaiting User Approval Before Code/Pipeline Execution`
> **Companion Audit:** [`docs/EXTRACTION_PIPELINE_AUDIT.md`](./EXTRACTION_PIPELINE_AUDIT.md) (`9` pipeline extraction bottlenecks)
> **Scope Boundary:** Architectural specification only. No runtime (`src/*`), pipeline (`pipeline/*`), or GLB (`public/models/*`) changes are executed until user sign-off.

---

## 1. Six Structural Flaws in Current `v5.4.0` 3D Model Representation

The current baseline (`7` pods, `2,405` regional structures, `3,928,500` triangles, `28.3 MB` GLBs + `11`-mesh `body_shell.glb`) forces every anatomical tissue—bones, sub-millimetre nerves, `0.2 mm` fasciae, intramuscular aponeuroses, and hollow viscera—through a single closed-solid nonzero-winding voxel/mesh contract inside a single-pod `LabelMap`. This creates six structural flaws:

### Flaw 1 — Single-Pod `LabelMap` Cutoff & Flat 6-Plane ROI Amputations
- `src/main.ts` (`label.setEntries`) binds **only 1 `activeRegion`** at a time (`TISSUE_TABLE_W = 1024`, slot `0` reserved = max `1,023` structures/pod), ignoring `WholeBodyStreamManager` switch hints during live slicing.
- `crop_roi` slices anatomy along flat axis-aligned `[Z_MIN..Z_MAX, |X|]` box planes with flat end-caps (and `spine_pain` splits posterior vs anterior at `Z_three = -0.035`).
- Cross-seam ultrasound sweeps amputate into flat caps or empty `id = 0` background fat:
  - `neck_bp ↔ upper_limb`: breaks continuous axillary-to-midhumeral sweeps (`|X| = 0.255` vs `Z = 1.36`).
  - `neck_bp ↔ thorax_abd`: breaks `CCB`/`ICB → PECS` and `C7–T5 ESP` sweeps.
  - `thorax_abd ↔ spine_pain ↔ hip`: medial tilt in thoracic `ESP` hits an empty spinal canal (`thecal_sac`, `spinal_dura`, `lig_flavum`, `cauda_equina` live only in `spine_pain`); `spine_pain` lacks ribs/pleura/lateral abdominal wall; **`thorax_abd ↔ hip` is not among the 6 validated seams**, breaking lower `TAP`/`ilioinguinal → FICB`.
  - `hip ↔ lower_limb`: `hip` lacks `vasoadductor_mem`/`nvm`; `lower_limb` lacks `pectineus`/`iliopsoas`/`fascia_iliaca`, with a **`2.24 mm` calibre step / `1.47 mm` curve gap** (`hip:fn` flat-oval vs round `lower_limb:femoral_n`).
  - `spine_pain ↔ hip` & `head_face ↔ neck_bp`: mid-buttock anterior/posterior flip; `GON` and carotid bifurcation sweeps lack contiguous `occipital_bone`/`obliquus_inf_cap` vs `cca`/`thyroid_gland`/`scalenus_*`.

### Flaw 2 — Fascial Planes & Sheaths Forced into `0.55–2.2 mm` Extruded Solid Slabs
- Because `LabelMap` uses nonzero-winding containment (`back - front > 0`) for every tissue except `pleura` (which `PLEURA_FS` ray-marches analytically), thin `0.1–0.3 mm` sheets must be extruded into thick `0.55–2.2 mm` slabs (`rank 5 > muscle rank 1`) that bloat fascial lines, overwrite muscle borders, and break at T-junctions.
- Synthetic `author*.py` offset patches (`prevert_fascia` limited to `Z = 1.42–1.51`, `post_rectus_sheath` hard-cut at `Z = 1.000`, `fascia_iliaca` tent, `vasoadductor_mem` offset off deep `sartorius`, `vl_paraneural` single hollow tube lacking the internal TN/CPN septum) and `spine_pain` missing `tlf_ant` leave major block planes incomplete.
- **Missing clinical planes/sheaths:** carotid sheath, axillary neurovascular sheath, interscalene perineural sheath, interpectoral & pectoserratus/subserratus membranes (`PECS`/`SAP`), EO/IO/TA lateral aponeurotic split at linea semilunaris, superior costotransverse lig. (`SCTL`) / retrolaminar fascia (`ESP`/`PVB`), Scarpa's/Camper's fascia, Tenon's capsule, lacertus fibrosus, volar carpal lig. (Guyon's roof), Arcade of Frohse, and adductor hiatus.

### Flaw 3 — Three Bugs Erasing Intramuscular Tendons, Aponeuroses & Cleavage Planes
1. **`trimesh.Trimesh(V, F, process=True)` flag wipe:** Dropping degenerate triangles triggers `len(FL) != len(F_orig)`, silently zeroing **`100%`** of Z-Anatomy tendon/cartilage material flags (`FL`) on affected meshes.
2. **`TENDON_CAP` (`15 mm` PCA end clamp) + outer-shell-only `COLOR_0.r` (`vTen`):** Zeroes mid-belly tendon weights and cannot represent internal 3D planes—erasing rectus tendinous intersections, central bipennate aponeuroses (rectus femoris, gastrocnemius/soleus, semimembranosus, biceps, rotator cuff, masseter/temporalis), and intramuscular psoas tendon. Carpal-tunnel flexor tendons (`FDS`/`FDP`/`FPL`) remain coarse `1,400–1,800`-tri forearm muscle tips.
3. **`fill*.py` Marching-Cubes dilation (`3–20 mm` growth at `0.85–1.8 mm` pitch):** Replaces `148` native muscles with voxel solids that fuse across natural echogenic intermuscular fat cleavage planes (leaving only hardcoded `neck_bp` cleft masks, while skipping non-growers like `piriformis`, `popliteus`, `supinator`, `pronator_quadratus`).

### Flaw 4 — CPU-Only `neurovascular_curves_v5.json`, `0.28 mm` Floors, `1,640→176` Lumping & Floating Rami
- `public/models/neurovascular_curves_v5.json` (`830` structures / `1,912` splines with true `radiiMm`), `anatomicalFields.ts` (`FASCIA_FIELD_PRIORS`), and `anatomicalGraph.ts` have **zero GPU shader bindings**—they serve only CPU validation/telemetry.
- Sub-millimetre branches below ~`1` `LabelMap` texel (`0.08–0.16 mm` linear / `0.25–0.40 mm` convex) vanish unless inflated by `MIN_MESH_R_MM = 0.28 mm` (`0.56 mm` dia, `ROUND` bevel).
- `GROUPS` fuses `1,640` Z-Anatomy objects into `176` single-ID meshes (e.g., `brain_cerebrum_r/l`: `73`, `intracranial_arteries`: `68`, `foot_joint_ligs`: `31`, `hand_intercarpal_cmc_ligs`: `23`, `hand/foot_phalanges`: `14`, paired venae comitantes, distal nerves).
- `author*.py` creates symmetric tubes or **floating `2–4 cm` stubs** (`l1..l4_medial_branch`, `l5_dorsal_ramus`, `s1_s3_lat_branches`, `T4–T8` dorsal rami with `T1–T3`/`T9–T12` missing, `2–3×` oversized geniculars, `saphenous_n` detached from `femoral_n`, round wrist `median_n` lacking flattening/recurrent branch, missing `pterygopalatine ganglion`/greater palatine/`PSA`/`IPGN`/`RFN`/supraclavicular branches).

### Flaw 5 — Low-Poly Bony Acoustic Landmarks (`450–5,500` Tris) & Missing Capsules / Cartilage Thickness
- Outside `head_face` (Loop-subdivided in `v5.4.0`), body bones suffer un-subdivided cages and tight caps (`ulna`: `904` tris, `tibia`: `1,670`, `thorax_abd l4`: `2,200`, `spine_pain l4/l5`: `2,800`, `sacrum`: `4,800`, `hip_bone`: `5,500` across the whole hemipelvis, `pisiform`/`trapezium`: `450–500`, `hamate`: `550`).
- `sdf_watertight_shell_or_solid` (`1.4–2.6 mm` bone pitch) blunts SAP–TP mammillary-accessory MBB grooves, squared T5 TP tips (`ESP`), C6 Chassaignac vs C7 tubercle, sacral cornua/foramina (`caudal`/`sij`), AIIS–IPE psoas valley (`peng`), scaphoid/hamate pillars (`wrist_carpal`), and `cc_rib4..5`.
- Cervical/thoracic/lumbar facet joint capsules and periosteum (outside pericranium) are absent; hyaline articular cartilage (`COLOR_0.b` from `FL == 2`) has **zero 3D physical thickness** on B-mode.

### Flaw 6 — Solidified Hollow Viscera & Fragile `bgain` Vessel Heuristics
- Hollow organs (`trachea`, `esophagus`, `stomach`, `bowel`, `rectum`, `bladder`, `gallbladder`) are hole-filled into homogeneous solids without distinct wall-vs-lumen acoustic layers; clean-room kidneys lack medullary pyramids.
- 2D vein collapse (`uVeinCompress`) vs arterial pulsation (`uArteryPulse`) relies fragilely on `MODEL.BLOOD` `bgain < 1.15` vs `>= 1.20` strictly in 2D `SLICE_FS` (3D vessels stay static; walls are faked by a fixed `0.26–0.42 mm` 6-neighbor probe).
- Outside `scalp_subcutis`, `orbital_fat`, `hoffa_fat_pad`, `renal_sinus`, and `omentum`, no explicit subcutis, epidural, Kager's, interscalene, axillary, or popliteal fat pads exist—voids fall back to `id = 0` procedural fat.

---

## 2. Refined Target Architecture — "Sono-First Multi-Primitive 3D Model (`ARCH-3D`)"

### Pillar 1 — Four Ultrasound-Native 3D Geometric Primitives

| Primitive Class | Target Anatomy | Runtime Slicing & Representation | Key Gains Over `v5.4.0` |
| :--- | :--- | :--- | :--- |
| **1. `VOLUMETRIC_SOLID`** | Bones, native undilated muscles, glands, lymph nodes, bursae, explicit fat pads (subcutis, epidural, Kager's, axillary, interscalene, popliteal) | Closed 2-manifold GLB meshes with `LabelMap` nonzero-winding containment (`process=False` preserving 100% of material flags); Loop-subdivided + curvature/ROI-weighted bone caps (`8k–18k` tris on landmark zones) | Preserves sharp tubercles, SAP–TP grooves, sacral cornua, AIIS–IPE, carpal pillars, and natural intermuscular fat cleavage planes; zero `fill*.py` blob fusion; un-merges sono-relevant `GROUPS` with hierarchy in `anatomical_graph` |
| **2. `ACOUSTIC_SHEET`** | Fasciae, perineural/vascular sheaths, retinacula, joint capsules, **internal intramuscular central aponeuroses**, inter-organ septa, parietal pleura | Single-surface open 2-manifold triangle sheets carrying `{ thicknessMm, anisotropy, continuityId }`, sliced by a dedicated **`sheetLabel` surface-crossing pass** in `LabelMap` (generalizing `PLEURA_FS` ray/plane intersection) | Crisp `0.1–0.4 mm` specular fasciae & true T-junctions (carotid, axillary, interscalene, Vloka's internal TN/CPN septum, linea semilunaris, PECS/SAP, SCTL, complete TLF incl. `spine_pain`, Scarpa's, lacertus fibrosus, Guyon's roof, Arcade of Frohse, facet capsules, internal bipennate aponeuroses) with **zero `0.6–2.2 mm` slab bloat** |
| **3. `ANALYTIC_TUBE_FIELD`** | Peripheral nerves, plexuses, roots/rami, articular/cutaneous twigs, sub-mm arterioles & venae comitantes | GPU-uploaded spline texture + spatial tile index built from `neurovascular_curves`, evaluated analytically in `LabelMap`/`SLICE_FS` with **elliptical cross-section** `(rMajor, rMinor, roll)` + smooth taper | True sub-millimetre calibres without `MIN_MESH_R_MM = 0.28 mm` inflation or texel dropout; accurate flattening (carpal-tunnel `median_n`, `hip:fn` → `lower_limb:femoral_n` taper); 100% graph-connected `T1–T12` dorsal rami, `C3–L5` MBBs, `S1–S3` lateral branches, `SCP`, and genicular/hip/shoulder articular branches |
| **4. `LAYERED_ORGAN_OR_CARTILAGE`** | Hollow viscera (airway, GI, bladder, gallbladder), kidneys, articular cartilage caps, muscular arteries vs compressible veins | Nested outer-wall + inner air/fluid lumen primitives; clean-room NLM VH Female kidneys with internal medullary pyramids (`0` `CC-BY-NC`); `0.8–2.2 mm` extruded hyaline cartilage caps from `FL == 2` joint surfaces; explicit `VESSEL_ARTERY` / `VESSEL_VEIN` tissue flags | Authentic double-wall/mucosal vs air/fluid acoustic signatures, cortical-vs-pyramidal renal architecture, visible hypoechoic hyaline cartilage over bright subchondral bone, and deterministic compliance/pulsation replacing `bgain` thresholds |

### Pillar 2 — Multi-Pod Active Window (`4,096`-ID Tissue Table) & Seamless Overlap
- Expand `TISSUE_TABLE_W` from `1,024` to **`4,096`** (multi-row `RGBA32F` texture, preserving `R01` FNV-1a immutability + exact 16-bit `RG8`/`RGBA16F` IDs).
- Upgrade `LabelMap` and `main.ts` to bind **`activePods[]`** (the primary pod **plus** any neighboring pod intersecting the probe's `±8 mm` elevation AABB, typically `1–3` pods, deduplicated by `masterId`), eliminating abrupt amputations and `id = 0` dropouts across **all** inter-regional seams (including adding `thorax_abd ↔ hip`).
- Assign whole structures to owning pods or cut strictly along shared anatomical seam planes with deterministic watertight capping (no `cap=False` box clips).

### Pillar 3 — Unified Schema-Driven Z-Anatomy Pipeline & Quality Gates
- Consolidate the 3 divergent `extract*.py` / `process*.py` forks into one schema-driven pipeline ingesting from 2023 pre-2027 Z-Anatomy `Startup.blend` (`CC BY-SA 4.0`, `306,838,281 B`, `SHA-256: 9f08a17ea0115fed80b2a73ecdf0a1bc2ab2f6956f37c593ce23d513ea35afcd`), explicitly excluding only `132` `CC-BY-NC` Kidney/Inner-Ear objects + non-geometric text/helpers (`0` `CC-BY-NC` leaks; preserve the 12+ clean-room NLM VH Female renal structures).
- Mandatory automated pipeline gates:
  - **`0%` dropped material flags** (strict `process=False` invariance across tendon/cartilage tags).
  - **Landmark Hausdorff drift `<= 0.35 mm`** against un-decimated Z-Anatomy source on preset-defining bony landmarks.
  - **`0` disconnected nerve/ramus stubs** in `anatomical_graph` (every articular/cutaneous/medial-branch curve anchored to parent trunk or foramen).
  - **Cross-seam sweep continuity tests** (`neck_bp ↔ upper_limb`, `neck_bp ↔ thorax_abd`, `thorax_abd ↔ spine_pain`, `thorax_abd ↔ hip`, `hip ↔ lower_limb`, `spine_pain ↔ hip`, `head_face ↔ neck_bp`).
  - **Unchanged core runtime guards:** `R01` `mean_abs_diff = 0.0`, honest WebXR VIO / `depthSensing: "unavailable"` labels, user-gesture rule, offline SW parity.

---

## 3. Proposed Phased Implementation Roadmap *(Pending User Approval)*

1. **Phase 1 — Runtime Multi-Primitive & Multi-Pod Slicer Foundation (`src/`):**
   - `4,096`-ID `R01` immutable tissue table, `activePods[]` multi-pod `LabelMap` binding (deduped by `masterId`), `sheetLabel` surface-crossing pass for `ACOUSTIC_SHEET`, GPU `ANALYTIC_TUBE_FIELD` spline texture evaluator (elliptical cross-section), and explicit `VESSEL_ARTERY` / `VESSEL_VEIN` flags.
2. **Phase 2 — Unified Lossless Z-Anatomy Extractor (`pipeline/`):**
   - Stage `Startup.blend` in `.cache/` + headless Blender + full `.venv-sp` (`trimesh numpy scipy pillow manifold3d scikit-image fast-simplification embreex`).
   - Replace 3 divergent forks with default-include unified extractor, fix `process=False` material-flag preservation, un-merge sono-relevant `GROUPS` (keeping graph hierarchy), apply Loop + ROI-weighted bone budgets, remove destructive `fill*.py` muscle dilation / SDF blunting on repairable solids, generate `0.8–2.2 mm` hyaline cartilage caps, layered hollow viscera, and pyramidal clean-room VH kidneys.
3. **Phase 3 — Clinical Fascial Sheets, Intramuscular Aponeuroses & Connected Nerve/Rami Rollout:**
   - Pilot Phases 1–2 on one high-value seam pair (recommended: `neck_bp + upper_limb` or `thorax_abd + spine_pain`), validate B-mode & cross-seam sweeps, then roll out all 7 pods with missing sheaths, intramuscular central aponeuroses, explicit fat pads, and graph-connected rami/articular nerves.

---

## 4. Open Decisions Before Implementation

1. **Pilot Scope:** Approve the 4-primitive + multi-pod design, and confirm whether to pilot on `neck_bp + upper_limb`, `thorax_abd + spine_pain`, or another pod pair before scaling to all 7 pods.
2. **`Startup.blend` Access:** Stage the 2023 Z-Anatomy `Startup.blend` (`306.84 MB`) via connected Google Drive (filename/URL) or direct upload so cloud workers can run lossless Blender re-extraction.
3. **Packaging Budget Priority:** Web/PWA streams binary GLBs per region (`WholeBodyStreamManager`), while single-file `sonobody.html` base64-embeds all 7 pods at `+33%` overhead (`31.18 MB` today). Decide whether to prioritize full-fidelity streamed Web/PWA pods (raising or splitting the single-file offline HTML cap) so bony landmarks, tendons, and nerves are not starved for triangles.
