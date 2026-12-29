# SonoBody — Orchestrator Session Archive

> `PROJECT_LOG.md` keeps the **10 most recent** session entries (`< 250` lines / `~12 KB` startup budget).
> When rolling over older sessions from `PROJECT_LOG.md` §7, append them verbatim below in reverse chronological order (newest archived session at top).

### 2026-12-24 — Session 010: Fidelity & Anatomical-Precision Review → `v5.7–v5.9` Plan
- **Review & Decision:** Diagnosed 5 root causes of sim-vs-real gap; adopted [`docs/briefs/BRIEF_FIDELITY_V57_V59.md`](docs/briefs/BRIEF_FIDELITY_V57_V59.md).

### 2026-12-24 — Session 009: `v5.6.0` Whole-Body High-Fidelity 7-Pod + `body_shell` Upgrade, 182 Draped Fascial Sheets & `7/7` Seams
- **Scope & Release:** Unified lossless extraction + PN-Hermite bones + `182` draped `ACOUSTIC_SHEET`s + `+33` Phase 3 IDs + 7th seam `thorax_abd ↔ hip`. Tagged **`v5.6.0` @ `cc0b6a1`**; deployed **`gh-pages` @ `7269596`**.

### 2026-12-23 — Session 008: `v5.5.3` Deeper Cervical Strap Muscles, Conformal Pretracheal Fascia & Whole-Body Restoration
- **Scope & Release:** Carved `thyroid_gland` posterior to straps, conformal `pretracheal_fascia`, 3-belly `longus_colli`, `stellate_ganglion`/`symp_trunk`, `+61` structs (`2,588` meshes). Tagged **`v5.5.3` @ `9d5cfd0`**; deployed **`gh-pages` @ `8736235`**.

### 2026-12-23 — Session 007: `v5.5.2` Cervical Curved-Line Sheet Artefact Fix (Geometry + Shader Physics)
- **Root Cause & Release:** Conformal draped `ACOUSTIC_SHEET`s + 4 sheet shader fixes (`pow(cosS,3.8)`). Tagged **`v5.5.2` @ `498b715`**; deployed **`gh-pages` @ `5b25683`**.

### 2026-12-23 — Session 006: `v5.5.1` Mobile Portrait & Android Chrome "Desktop Site" (`980×2040`) 50/50 Split Fix
- **Scope & Release:** Universal mobile/portrait split MQ, pinned 2-row header, `#ppHideBtn`, tall-portrait `1.85–1.95×` UI/HUD scaling. Tagged **`v5.5.1` @ `76c2570`**; deployed **`gh-pages` @ `9b1672e`**.

### 2026-12-22 — Session 005: Mobile 50/50 Split UI + `v5.5.0` Release & `gh-pages` Deploy
- **Scope & Release:** Mobile 50/50 top/bottom layout, transform-hidden collapsible drawers, `#toggleOverlaysBtn` / `#restoreOverlaysFab`, `verify_mobile_layout.py`. Tagged **`v5.5.0` @ `85428dd`**; deployed **`gh-pages` @ `4291fa8`**.

### 2026-12-22 — Session 004: VM QA Bootstrap, `ARCH-3D` Phase 1–2 Pilot, `DOC-SYNC` & 10/10 Playwright QA
- **Scope & Verification:** Bootstrapped `.venv-sp`, Blender `4.0.2`, Drive `Startup.blend` + `TA2.csv`; shipped `ARCH-3D` Phase 1 (`4,096`-ID `R01`, `hostBridge.ts`, `sheetLabel`, GPU tubes) + Phase 2 pilot (`neck_bp + upper_limb`, `0.0` FL drop, `0.1573 mm` max HD); `10/10` Playwright stages PASS (`0` NC leaks).

### 2026-12-22 — Session 003: `Startup.blend` Staged to Drive, `ARCH-3D` Approved, `ARCH-IPAD` & Phase 1–2 Briefs
- **Decisions Locked:** (1) User approved **`ARCH-3D`** 4-primitive + Multi-Pod `4,096`-ID `LabelMap` architecture; (2) Staged pre-2027 `CC BY-SA 4.0` Z-Anatomy `Startup.blend` (`306,838,281 B`, SHA-256 `9f08a17...`) + template ZIP + `TA2.csv` + `PROVENANCE_MANIFEST.json` to Google Drive; (3) Prioritized **full-fidelity streamed binary 3D pods** and a **Native iPad App (`ARCH-IPAD`)** north-star over single-file base64 `sonobody.html` caps.
- **Google Drive Staging:** Created folder `SonoBody_3D_Sources` (`1Bvx0AEU4Kz2RBHAfy7ebUmsaHgRIYPN2`), uploaded `Startup.blend` (`1VeZLtpcwWt_4TULe1Fl8He70G3QENyTP`), `Z-Anatomy_bb293be_pre2027_CC-BY-SA-4.0.zip` (`1fEByfelIrEJIswwe8s-IHBQ0o2BN5WLK`), `TA2.csv` (`1BwKGNgEg_mLwQKvsq9VIo3q8gMnt44L5`), and `PROVENANCE_MANIFEST.json` (`1apy2vOu573rkk29_zs8Q0AsrOXaZiacA`); attached folder & `Startup.blend` to project resources.
- **Repo Changes Pushed to `main`:** Added `scripts/fetch_startup_blend.py` (Drive-first + pinned GitHub `bb293be`/`ba601dc` fallback, verified via `check_env.py` `READY`), `docs/briefs/BRIEF_ARCH3D_PHASE1_RUNTIME_SLICER.md`, `docs/briefs/BRIEF_ARCH3D_PHASE2_LOSSLESS_PIPELINE.md`; updated `docs/SONO_3D_MODEL_ARCHITECTURE.md` (`APPROVED`), `AGENTS.md`, `PROJECT_LOG.md`, and `.agents/skills/sonobody-qa-verify/SKILL.md`.
- **Next Actions:** Execute **Phase 1** (`docs/briefs/BRIEF_ARCH3D_PHASE1_RUNTIME_SLICER.md`) — `4,096`-ID `R01` table, `activePods[]` `LabelMap`, `sheetLabel` pass, GPU `ANALYTIC_TUBE_FIELD`, explicit `vesselKind`, and `src/core/hostBridge.ts` — then Phase 2 pilot (`neck_bp + upper_limb`).

### 2026-12-22 — Session 002: 3D Model Structure Review & Sono-First Architecture Proposal (`ARCH-3D`)
- **Scope:** Completed two read-only audits (runtime 3D-to-B-mode slicer + 7-pod clinical sonoanatomy structure) and manifest/provenance queries across `2,405` shipped structures (`3,928,500` tris) and `7,333` audit rows. **Zero code, pipeline, or GLB changes executed** (awaiting user sign-off).
- **Six Root-Cause Flaws Documented (`docs/SONO_3D_MODEL_ARCHITECTURE.md`):**
  1. Single-pod `LabelMap` (`TISSUE_TABLE_W = 1024`) + flat 6-plane ROI box cuts amputating cross-seam sweeps (incl. missing `thorax_abd ↔ hip` seam & `2.24 mm` `fn` jump).
  2. Fascial planes/sheaths forced into `0.55–2.2 mm` extruded slabs (missing carotid/axillary/interscalene sheaths, SCTL, linea semilunaris, `spine_pain` `tlf_ant`, Vloka internal septum, Guyon's roof, Arcade of Frohse, etc.).
  3. Three bugs erasing tendons/aponeuroses/cleavage planes (`process=True` flag wipe, `15 mm` `TENDON_CAP` + outer-shell-only `COLOR_0.r`, `fill*.py` `3–20 mm` voxel muscle dilation).
  4. CPU-only `neurovascular_curves_v5.json` (`0` GPU bindings), `MIN_MESH_R_MM = 0.28 mm` tube inflation, `1,640→176` `GROUPS` lumping, and floating/missing rami & articular stubs.
  5. Low-poly bony landmarks outside `head_face` (`450–5,500` tris) + SDF blunting + missing facet capsules & 3D hyaline cartilage thickness.
  6. Solidified hollow viscera (no wall/lumen layers, smooth kidneys lacking pyramids) & fragile `bgain`-based 2D vein/artery mechanics.
- **Proposal Saved:** `docs/SONO_3D_MODEL_ARCHITECTURE.md` (`PROPOSED`) defining 4 ultrasound-native primitives (`VOLUMETRIC_SOLID`, `ACOUSTIC_SHEET` + `sheetLabel` pass, GPU `ANALYTIC_TUBE_FIELD`, `LAYERED_ORGAN_OR_CARTILAGE`), Multi-Pod `4,096`-ID `LabelMap`, and unified lossless Z-Anatomy extractor across Phases 1–3.
- **Changes Pushed to `main`:** `docs/SONO_3D_MODEL_ARCHITECTURE.md`, updated `AGENTS.md` (§4 #6 & §5 prompt rule), and updated `PROJECT_LOG.md` (§4 `ARCH-3D`, §6 Prompts A/B, §7 Session 002).
- **Next Actions:** Await user decisions on (1) `ARCH-3D` approval + pilot pod pair, (2) `Startup.blend` staging (`306.84 MB`), and (3) streamed Web/PWA vs `sonobody.html` base64 size budget trade-off.

### 2026-12-22 — Session 001: Central Orchestrator Bootstrap, Repo Cleanup & 3D Extraction Audit
- **Scope:** Audited `sonobody` (`main` @ `b774e2e`, `gh-pages` @ `4004d7b`, tags `v1.0.0`–`v5.4.0`), `pipeline/` extraction scripts, docs, GitHub metadata, and Google Drive (literature PDFs only).
- **Decisions & Findings:**
  1. Detached legacy `sgeoffreycctang/sonopelvis-v2` from project resources (`ORCH-2`) so `sonobody` is the single default workspace.
  2. Added `/home/antigravity/env-setup.sh` (`ORCH-1`) so every new chat VM auto-switches `sonobody` to `main`, symlinks rules/skills, and installs `node_modules` when absent.
  3. Completed `pipeline/` audit (`docs/EXTRACTION_PIPELINE_AUDIT.md`, `ARCH-3D`): identified 9 root-cause bottlenecks explaining missing structures and lost 3D detail (opt-in catalogs + 3 forks, `1,640→176` `bmesh` merges, tight tri caps up to `96%` drop, SDF/voxel remeshing + `fill*.py` blobs, sheet slab extrusion, `author*.py` overwrites, `cap=False` ROI box cuts, `vp=16` polish, missing `Startup.blend` + Blender in cloud VMs).
  4. User decision: hold `v5.5.0` feature releases and focus on **architecture (`ARCH-3D`)** first.
- **Changes Pushed to `main`:** `AGENTS.md`, `PROJECT_LOG.md`, `docs/EXTRACTION_PIPELINE_AUDIT.md`, `docs/SESSION_ARCHIVE.md`, `.agents/skills/{sonobody-orchestrator,sonobody-qa-verify,sonobody-release-deploy}/SKILL.md` (with `scikit-image`, `fast-simplification`, `embreex`, and headless Blender notes added to `sonobody-qa-verify`).
- **Next Actions:** Await user architectural instructions for `ARCH-3D` (full-fidelity Z-Anatomy extraction & 3D model architecture redesign) and optional `Startup.blend` staging (e.g., via Google Drive).
