# SonoBody — 3D Extraction Pipeline Architectural Audit (`v5.4.0` Baseline)

> **Status:** Diagnostic Baseline for Architecture Redesign (`ARCH-3D`) — *No `v5.5.0` feature changes yet.*
> **Note:** `docs/SOURCE_TO_RUNTIME_GEOMETRY.md` is stale at `v5.0` (`6` pods, `777` unilateral structures). Current code builds `7` bilateral `X=0` pods (`2,405` structures, `3,872,962` tris, `28.3 MB`) + `11`-mesh `body_shell.glb`.

---

## 1. Current Pipeline Flow (`Startup.blend` `7,184` Objects → `7` Pod GLBs `2,405` Structures)

| Stage | Scripts | Input → Output |
| :--- | :--- | :--- |
| **0. Source Audit** | `pipeline/audit_and_export_source.py` (Blender) | Audits `7,184` objects (`4,569` `MESH`, `951` `CURVE`, `1,660` `FONT`, `4` `LIGHT`/`CAM`; `3,915` non-empty `MESH`/`CURVE`), exports pre-bake `.cache/source_curves_mm.json`. Extracts `3,079` objects; excludes `4,105` (`3,590` `.j/.t/.g/.s/.i/.ol/.or/.el/.er` annotations/pins/attachments, `297` insertion/arrow helpers, `132` `CC-BY-NC` Kidney/Inner-Ear blocked, `43` empty/FONT/LIGHT/CAM, `41` unselected meshes/curves, `2` out-of-bounds). |
| **1. Extraction** | `extract_z.py`, `extract_neck_bp.py`, `extract_pod.py` + `7` `catalog*.py` | Loads opt-in allowlisted `S`, `GROUPS`, `SKIN_REGIONS`, `PIN_NAMES`, `ATTACH_PREFIX`; enforces `_NC_BLOCKED_RE`; bakes `CURVE`s (`resolution_u>=18`, `bevel_resolution>=5`, `MIN_MESH_R_MM=0.28 mm` + `reviewed_calibre_profiles.json`); optional `SUBSURF` → `.cache/<pod>_raw.{npz,json}`. |
| **1b. Procedural Authoring** | `author*.py` (`6` pods; none for `upper_limb`) | Adds `149` clean-room/procedural meshes (`12` VH-Female renal, `47` `procedural_sheet`, ~`90` authored) and overwrites raw Z-Anatomy meshes sharing the same `sid` (`209` `reconstructed_from_references` total) → `.cache/<pod>_authored.{npz,json}`. |
| **1c. Compartment Fill** | `fill.py`, `fill_neck_bp.py`, `fill_pod.py` | Dilates `148` `POD_GROWERS` skeletal muscles on a `0.85–1.8 mm` (`<=16 Mvox`) voxel grid + Gaussian blur + Marching Cubes + Taubin smooth → `.cache/<pod>_filled.npz`. |
| **2. Crop, Repair, Decimate, Fibres** | `process.py`, `process_neck_bp.py`, `process_pod.py`, `sheet_utils.py` | Optional bone `SUBDIV_LOOP`; 6-plane ROI crop; sheet extrusion (`105` open fasciae/membranes); QEM/`manifold3d`/`fast_simplification` decimation + SDF voxel fallback; cotan-Laplacian 3D fibre solve (`TEXCOORD_0/1`), tendon/cartilage/ray-AO (`COLOR_0`), `(dx, dz, -dy)` transform, `quantization_safe_polish_scene(vp=16)` → `.cache/<pod>_raw.glb` + manifest. |
| **3. Meshopt Pack** | `pipeline/pack_glb_with_fibres.py` | Quantizes non-zero `TEXCOORD_0/1` to `1/32` binary fractions (`<1.5°`), strips zero UVs, runs `gltfpack -km -kn -kv -cc -vp 16 -vn 10 -vtf -vc 8` → `public/models/<pod>.glb`. |
| **4. Graph & Presets** | `provenance_and_graph.py`, `calibrate_presets.py` | Emits `master_id_map.json` (`2,004` unique `masterId`s), `provenance.json`, `anatomical_graph_v4.json`, `neurovascular_curves_v5.json` (`830` curves), and `presets_manifest.json` (`38` bilateral presets). |

---

## 2. Nine Root-Cause Bottlenecks (Incomplete Extraction & Lost 3D Detail)

1. **Manual Opt-In Catalog Allowlists (`catalog*.py`, 3 Divergent Script Forks):**
   Hardcoded `S`/`GROUPS` dictionaries across separate `hip`, `neck_bp`, and generic `pod` pipelines silently omit **`41` non-empty anatomical `MESH`/`CURVE` objects** (e.g., `Submandibular duct.r`, liver segments `V/VI`, `Ciliary body-curve.r/l`, `Anterior segment of eyeball.r/l`), plus `455` `.ol/.or/.el/.er` muscle-attachment meshes and the `132` NC-blocked Kidney/Inner-Ear objects.
2. **Destructive Multi-Object `bmesh` Merging (`GROUPS` / `COLLECTION` / `SKIN_REGIONS`):**
   Fuses **`1,640` distinct Z-Anatomy objects into `176` single-ID meshes** via `bmesh` + `remove_doubles(0.25–2.0 mm)`, erasing sub-part identity and discarding material tendon/cartilage flags (`to_arrays(me, [])`). Worst merges: `73` gyri/nuclei → `brain_cerebrum_r/l`, `68` vessels → `intracranial_arteries`, `32` nuclei → `midbrain_nuclei`, `23` ligs → `hand_intercarpal_cmc_ligs`, `14` bones → `hand/foot_phalanges`, `4` chambers → `myocardium`, `28–100` regions → `skin`.
3. **Aggressive Per-Category Triangle Caps (`simplify_cap_watertight`):**
   Fixed caps (`bone: 5,500`, `muscle: 3,000–3,200`, `viscus/fascia/ligament/bowel: 2,800`, `default: 2,400`, `vessel/nerve: 2,000`, `node: 1,400`; `process_neck_bp.py:505` clamps overrides to `<=6,500` bone / `<=4,200` soft) drive 4-pass QEM, `manifold3d.simplify(tol<=18 mm)`, and `fast_simplification` (up to **`96%` drop**, accepting `>=45%` volume). Grouped collections share one cap; Blender `SUBSURF` auto-disables above `16k–20k` polys.
4. **Destructive SDF / Voxel Remeshing (`sdf_watertight_shell_or_solid` & `fill*.py`):**
   Any non-skin mesh that fails strict welded 2-manifold watertightness (or stays `>2.5× max_tris`) is rasterized at `0.75–3.2 mm` pitch (`<=12 Mvox`), Gaussian-blurred (`sigma=0.95`), Marching-Cubes extracted, and Taubin-smoothed — blunting sharp bony ridges, notches, and foramina. `fill*.py` further replaces `148` native muscles with `0.85–1.8 mm` dilated (`3–20 mm`) voxel blobs.
5. **Uniform Sheet Slab Extrusion & Component Pruning (`sheet_utils.py`, `clean_manifold_components`):**
   Open fasciae/ligaments/meninges (`105` structures) have non-manifold/bowtie boundary faces stripped, mid-surfaces decimated to `max_t/2`, and uniform `0.60–2.2 mm` slabs extruded (or narrow-band SDF fallback). Non-`keep_multi_for` categories discard secondary components (`good[0]` or `>=98%` volume).
6. **Procedural `author*.py` Overwrites (`209` `reconstructed_from_references`):**
   `by_sid[sid] = (s, auth_raw, True)` replaces raw Z-Anatomy meshes sharing an `sid` (`bp_*` roots/trunks/cords, `fn`, `ijv`, lungs, trachea, thyroid, brain/dura clipping) with swept tubes or SDF solids. In `bake()`, sub-`0.28 mm` curves are clamped up, `reviewed_calibre_profiles.json` overrides uniform source radii, and failed `bevel_object` curves fall back to circular `ROUND` tubes.
7. **Hard 6-Plane ROI Box Cuts (`crop_roi` / `crop`):**
   Slices meshes at flat pod `X/Y/Z_MIN..MAX` box planes with flat end-caps. When `cap=True` fails, retrying `cap=False` creates open holes that trigger destructive SDF voxel remeshing; remnants `<4` tris are silently dropped (`cropped away`).
8. **Pre-Pack Edge Collapse & 16-bit Quantization (`mesh_repair.py`, `pack_glb_with_fibres.py`):**
   `quantization_safe_polish_scene` collapses edges `< 2.6 × step` and nudges vertices `< 2.25 × step` prior to `gltfpack` quantization (`-vp 16` pod-bbox positions, `-vn 10` normals, `-vc 8` colors/masks, `1/32` fibre UVs).
9. **Missing `Startup.blend` & Headless Blender in Cloud VMs:**
   Gitignored `.cache/` artifacts and `Startup.blend` (`306,838,281 B`, `SHA-256: 9f08a17ea0115fed80b2a73ecdf0a1bc2ab2f6956f37c593ce23d513ea35afcd`) plus `blender` are absent in cloud VMs, blocking downstream sessions from re-extracting source geometry and encouraging procedural patches.

---

## 3. Required Inputs & Toolchain for Full-Fidelity Re-Extraction

- **Source file:** 2023 pre-2027 Z-Anatomy `Startup.blend` (`CC BY-SA 4.0`, `306,838,281` bytes, `SHA-256: 9f08a17ea0115fed80b2a73ecdf0a1bc2ab2f6956f37c593ce23d513ea35afcd`) staged at `.cache/z_anatomy/Z-Anatomy/Startup.blend` or via `SONOBODY_BLEND_PATH` / `Z_ANATOMY_BLEND`.
- **Blender:** Headless Blender `3.6 LTS` or `4.x` (`SONOBODY_BLENDER`, `bpy`, `bmesh`, `mathutils`, bundled `numpy`).
- **Python `>=3.10` (`SONOBODY_PYTHON`, `/home/antigravity/.venv-sp/bin/python`):** `numpy`, `scipy`, `trimesh`, `scikit-image`, `fast-simplification`, `manifold3d`, `Pillow`, plus `embreex` (for `trimesh.ray.ray_pyembree` AO baking; otherwise `bake_ao()` silently skips).
- **Node.js `>=18` + `npm ci`:** Provides `node_modules/.bin/gltfpack` (`^1.3.0`) and `node --experimental-strip-types`.

---

## 4. Target Next-Gen Extraction Architecture Principles *(For Redesign)*

1. **Default-Include / Explicit-Exclude Unified Ingestion:** Replace the 3 divergent `catalog*.py` forks with one schema-driven extractor that ingests **all** valid anatomical `MESH`/`CURVE` objects from `Startup.blend`, explicitly excluding only the `132` `CC-BY-NC` Kidney/Inner-Ear assets plus non-geometric text/camera/light/UI helpers, emitting a 100% reconciled manifest.
2. **1:1 Anatomical Object Identity (Graph Grouping, Not Mesh Merging):** Preserve individual Z-Anatomy objects and their material slots (tendon/cartilage/fascia tags); represent logical regions, organs, and multi-part groups in `anatomical_graph` rather than collapsing `1,640` objects via `bmesh` fusion.
3. **Decouple High-Detail 3D Display LODs from Acoustic Slicing:** Stop running destructive `0.75–3.2 mm` SDF voxelization or `fill*.py` blob replacement over clean Z-Anatomy meshes. Preserve full-fidelity surface detail (multi-LOD / progressive streaming) and restrict procedural clean-room replacements strictly to NC-excluded organs (`Kidney*`, `Inner Ear`) or genuinely missing structures flagged explicitly.
4. **Seamless Anatomical Partitioning (No `cap=False` Box Clips):** Assign whole structures to pods or cut strictly along shared anatomical seam planes with deterministic watertight capping so pod boundaries never lose detail or trigger voxel fallbacks.
5. **Reproducible Cloud Source Staging:** Standardize fetching `Startup.blend` into gitignored `.cache/` (e.g., from Google Drive with SHA-256 verification) alongside scripted Blender + `.venv-sp` bootstrap so any future VM can rebuild deterministically from source.
