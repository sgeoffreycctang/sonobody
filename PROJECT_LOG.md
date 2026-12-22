# SonoBody — Central Orchestrator Project Log

> **Read First:** Every new Antigravity chat should read `AGENTS.md` + this file (`PROJECT_LOG.md`) ONLY on Turn 1. Keep total startup context `< 15 KB`. Do NOT read `CHANGELOG.md` (`59 KB`), `pipeline/*.json` (`0.6–7.7 MB`), or full `>100 KB` monoliths into the main orchestrator context.

## 1. Control-Plane Snapshot & Rules

- **Current Release:** `v5.4.0` (`2026-12-21`) — `main` @ `b774e2e` (tag `v5.4.0`), `gh-pages` @ `4004d7b`
- **Live Endpoints:**
  - Web PWA: https://sgeoffreycctang.github.io/sonobody/
  - Standalone Offline HTML: https://sgeoffreycctang.github.io/sonobody/sonobody.html (`31.18 MB` SI / `29.731 MiB`, `< 42 MB` budget)
  - Phone Companion: https://sgeoffreycctang.github.io/sonobody/sonobody_phone_probe.html (`368.4 KB` / `359.7 KiB`)
- **Scale & Verification Baseline (`v5.4.0`):** `7` regional pods (`2,405` structures) + `11` `body_shell` meshes = **`2,416` shipped meshes** (`0` non-skin topology defects, `0` `CC-BY-NC` leaks), `2,004` unique `masterId`s, `2,405`-node / `160`-edge graph, `830` curve structures (`1,912` splines), `38` bilateral presets (`76/76` R+L), `14` Organ/MSK Diagnostic Views, `6/6` seams valid, `33`-file verified SW (`rev 9954f4c97f66`).
- **Log Rollover Cap:** Keep `PROJECT_LOG.md` under **`250` lines (`~12 KB`)**. Retain only the **10 most recent** session entries below; move older entries to `docs/SESSION_ARCHIVE.md`.

## 2. Non-Negotiable Project Invariants (Must Never Regress)

1. **Education-Only & Honest Capability Disclosure:** SonoBody is a synthetic educational atlas, not patient imaging. Label WebXR `local` sessions strictly as `WebXR VIO 6-DoF` and report `depthSensing: "unavailable"` unless a genuine `XRDepthInformation` frame is received. Never label VIO as `"ToF"`. Never fabricate clinical or real-device mm accuracy.
2. **Browser User-Gesture Rule:** Camera, motion (`DeviceOrientationEvent.requestPermission()`), and WebXR sessions require an explicit user tap. Onboarding guides taps; never attempt silent auto-start.
3. **Licensing & Clean-Room Gate:** Keep **`0` `CC-BY-NC` Z-Anatomy assets** (`Kidney*`, `Renal pelvis*`, `Inner Ear` excluded; preserve the 12 clean-room NLM Visible Human Female renal meshes across `thorax_abd` and `spine_pain`). Preserve `CC BY-SA 4.0` (Z-Anatomy), `CC BY-SA 3.0` (UW Brainder), `CC BY 4.0` (BodyParts3D / CAHID / HRA), Public Domain (NLM VH), and Apache-2.0 (MediaPipe `face_landmarker.task` / `hand_landmarker.task` offline bundles) attributions in `docs/RIGHTS_REGISTER.md`.
4. **Core Physics, Geometry & Runtime Gates:** `R01` frozen FNV-1a tissue tables (`mean_abs_diff = 0.0`, async load fencing), `0` non-skin open/non-manifold/degenerate edges (`check_topology.py --all`, `npm run test:meshes`), `6/6` inter-pod seams valid (`validate_seams_and_calibres.py`), `38` presets calibrated bilaterally (`76/76`), `0` B-mode leak from 3D branch emphasis, and `33`-file offline SW + MediaPipe parity (`0` CDN requests).
5. **VM Test Safety:** Never run two Playwright Chromium instances concurrently. Keep every command `< 600 s`; kill stray `headless_shell` processes between stages. Use `/home/antigravity/.venv-sp/bin/python` for geometry scripts and `python3` for Playwright. Never stage `.cache/` or `tmp_*`.

## 3. Architecture & Subsystem Ownership Map

| Subsystem | Key Files | Notes / Context Hazard |
| :--- | :--- | :--- |
| Core Contracts & State | `src/core/` (`coordinateFrames.ts`, `simulationState.ts`, `contracts.ts`, `capabilities.ts`, `profiler.ts`) | 13 named frames; `det = -1` reflection separate from `SO(3)` quaternions |
| 7-Pod Anatomy & Curves | `src/anatomy/`, `src/anatomy.ts`, `src/regions.ts`, `public/models/`, `pipeline/` | Do NOT dump `pipeline/*.json` (`0.6–7.7 MB`) into context; use targeted Python/jq queries |
| WebGL2 Ultrasound Physics | `src/usSim.ts` (**`110 KB`**), `src/labelmap.ts`, `src/display.ts`, `src/tissues.ts`, `src/ultrasound/` | Monolith: `usSim.ts`; delegate deep edits via `research`/`self` subagent |
| Multimodal CV & Tracking | `src/bodyScan.ts` (**`132 KB`**), `src/aruco.ts`, `src/poseWorker.ts`, `src/tracking/`, `public/mediapipe/` | Monolith: `bodyScan.ts`; Apache-2.0 Face (3.76 MB) + Hand (7.82 MB) bundled offline |
| Phone Companion & Protocol v2 | `src/phoneProbe.ts` (**`174 KB`**), `src/companion/` (`onboarding.ts`, `protocol.ts`), `scripts/build_phone_companion.py` (**`141 KB`**), `serve_https.py` | Largest monoliths (`phoneProbe.ts`, `build_phone_companion.py`); Protocol v2 `S0→S7` FSM |
| Biomechanics & Contact | `src/biomechanics/` (`contactSolver.ts`, `deformationField.ts`, `materialProperties.ts`, `physiologicalMotion.ts`) | `C²` elastic deformation, rigid-bone mask, `detJ > 0.25`, geometric `indentMm` |
| Education, Presets & UI | `src/education/` (`presets_manifest.json`, `diagnosticViews.ts`, `guidedSweeps.ts`), `src/probe.ts`, `src/rendering/`, `src/main.ts` (**`161 KB`**), `index.html`, `src/style.css` | Monolith: `main.ts`; single canonical 38-preset manifest |
| Packaging, PWA & QA Gates | `public/sw.js`, `scripts/generate_asset_manifest.py`, `scripts/build_standalone.py`, `scripts/verify_us_quality.py`, `tests/` | Build order: `companion → build → manifest → standalone` |

## 4. Strategic Goals, Active Backlog & Audit Findings

| Priority | ID | Item & Details | Status |
| :---: | :---: | :--- | :--- |
| `P0` | `ARCH-3D` | **Sono-First Multi-Primitive 3D Model & Extraction Architecture** ([`docs/SONO_3D_MODEL_ARCHITECTURE.md`](docs/SONO_3D_MODEL_ARCHITECTURE.md)): 4 primitives (`VOLUMETRIC_SOLID`, `ACOUSTIC_SHEET`, `ANALYTIC_TUBE_FIELD`, `LAYERED_ORGAN_OR_CARTILAGE`) + Multi-Pod `4,096`-ID `LabelMap` + unified lossless Z-Anatomy pipeline. Briefs: [`BRIEF_ARCH3D_PHASE1_RUNTIME_SLICER.md`](docs/briefs/BRIEF_ARCH3D_PHASE1_RUNTIME_SLICER.md), [`BRIEF_ARCH3D_PHASE2_LOSSLESS_PIPELINE.md`](docs/briefs/BRIEF_ARCH3D_PHASE2_LOSSLESS_PIPELINE.md). *Hold `v5.5.0` until Phase 1–2 land.* | **`APPROVED` (`2026-12-22`) — Phase 1 ready** |
| `P0` | `ARCH-IPAD` | **Full-Fidelity Binary 3D Streaming & Native iPad App North-Star**: drop base64 `sonobody.html` cap constraints on 3D fidelity; stream meshopt GLBs (`WholeBodyStreamManager`, `1–3` active pods, 60–120 Hz ProMotion); add `HostPlatformBridge` (`src/core/hostBridge.ts`) for WKWebView/Metal shell (ARKit 6-DoF + LiDAR/TrueDepth, MultipeerConnectivity/BLE, CoreMotion, CoreHaptics, Apple Pencil). | Active design target |
| `P0` | `SRC-DRIVE` | Pre-2027 Z-Anatomy `Startup.blend` (`306.84 MB`, SHA-256 `9f08a17...`) + `Z-Anatomy.zip` + `TA2.csv` + `PROVENANCE_MANIFEST.json` verified & uploaded to Google Drive `SonoBody_3D_Sources` (`1Bvx0AEU4Kz2RBHAfy7ebUmsaHgRIYPN2`, attached to project) + `scripts/fetch_startup_blend.py`. | Done (`2026-12-22`) |
| `P0` | `ORCH-1` | Push `PROJECT_LOG.md`, `AGENTS.md`, `docs/EXTRACTION_PIPELINE_AUDIT.md`, `docs/SESSION_ARCHIVE.md`, and `.agents/skills/*` to `origin/main`; add `/home/antigravity/env-setup.sh` so new chat VMs auto-checkout `main` and symlink rules/skills. | Done (`2026-12-22`) |
| `P0` | `ORCH-2` | Detach legacy `sgeoffreycctang/sonopelvis-v2` from project resources so `sonobody` is the single default repository workspace. | Done (`2026-12-22`) |
| `P1` | `VAL-HW` | Real-device bench validation (`docs/V5_4_TRACKING_COMPANION_BRIEF.md` §6): Android Chrome ARCore 6-DoF TMJ + 30° head-turn invariance + camera-cover `< 1 s` alert + Wi-Fi drop recovery + iOS Safari Showcase IMU-only + M2 iPad 60 fps thermal test. | Pending hardware |
| `P1` | `VAL-CL` | Blinded clinician validation (`docs/CLINICAL_VALIDATION.md`): regional anaesthetist review of 38 bilateral presets (`76` views) + 14 Organ/MSK Diagnostic Views. | Pending clinician |
| `P2` | `DOC-SYNC` | Refresh stale doc headers/counts: `ARCHITECTURE_V4.md` (`v4.0`), `KNOWN_LIMITATIONS.md` (`v5.0`), `PERFORMANCE_REPORT.md` (`v5.0`), `SOURCE_TO_RUNTIME_GEOMETRY.md` (`v5.0`), `RIGHTS_REGISTER.md` & `SOURCE_TO_PRODUCTION_AUDIT.md` (`v5.3`→`v5.4.0`); clear `"gitDirty": true` in next `asset_manifest.json` build; optionally create GitHub Releases for tags. | Backlog |
| `P2` | `MOD-REF` | Incrementally decompose `>100 KB` monoliths (`phoneProbe.ts`, `main.ts`, `build_phone_companion.py`, `bodyScan.ts`, `usSim.ts`) only when touched by active feature work. | Backlog |

## 5. Condensed Release History (`v1.0.0` → `v5.4.0`)

*(Full notes live in `CHANGELOG.md` — read selectively only when auditing a past release.)*

| Version | Tag Date | Commit | Milestone Summary |
| :--- | :---: | :---: | :--- |
| `v5.4.0` | 2026-12-21 | `b774e2e` | Forced phone onboarding (`S0→S7`), Protocol v2, Showcase IMU+Webcam, offline MediaPipe Face+Hand, curved head tracking, Loop-smoothed skull |
| `v5.3.0` | 2026-12-17 | `38444ae` | 7th pod (`upper_limb`), head-to-toe completion (`2,405` structs / `38` presets / `14` views), cheek US labels, `#usHoverTip` pixel inspector |
| `v5.2.0` | 2026-12-17 | `d1337fb` | Complete head & neck reconstruction: multi-part eyes, tongue/oral/pharynx/larynx, fine vessels, Organ Views UI |
| `v5.1.0` | 2026-12-17 | `f10a405` | Bilateral asymmetric viscera, complete cranial anatomy, v5.1 acoustics, full 7,184-obj source audit |
| `v5.0.0` | 2026-12-16 | `512531b` | Whole-body atlas sources, rights compliance (VH clean-room kidneys), pre-bake curves, v5 acoustics, 4-way matrix |
| `v4.0.0` | 2026-12-15 | `9fd57d8` | Workstreams A–H (`R01–R05`): frozen tissue tables, graph/seams, physics phantoms, tracking calibration, biomechanics, E2E |
| `v3.1.0` | 2026-12-15 | `62cf4ad` | New `head_face` pod (8 craniofacial presets) + small-nerve recovery across 5 existing pods (`34` presets) |
| `v3.0.0` | 2026-12-14 | `1c88b04` | Ground-up coherent+diffuse WebGL2 engine, `p=1.35` spatial compounding, thin-fascia & 3D-fibre rebuild |
| `v2.1.0` | 2026-12-14 | `f07293f` | Nonzero-winding stencil slicer, analytic pleural reflector, manifold topology gate, `verify_us_quality.py` |
| `v2.0.0` | 2026-12-14 | `13da13c` | 5-pod whole-body atlas (`26` core blocks): added Thorax/Abd, Spine/Pain, Lower Limb |
| `v1.1.2` | 2026-12-09 | `993ea6e` | M2 iPad Safari 60 fps perf (`SLICE_FS`, cached blit), frontal upper-body CV, Left SCB fix |
| `v1.1.1` | 2026-12-09 | `39614da` | Solid collagen fasciae (`MODEL.FASCIA`), 360° epineurium collar, honeycomb peripheral nerves, R/L mirroring fix |
| `v1.1.0` | 2026-12-09 | `0908661` | Acoustic overhaul, elliptical IJV + lymph nodes, short-axis ISB traffic-light, clinical echogenicity calibration |
| `v1.0.0` | 2026-12-09 | `4dcb680` | Initial whole-body framework migrated from `sonopelvis-v2` (`v2.6.0`): `body_shell`, `neck_bp`, `hip`, R/L switch, SW |

## 6. Ready-to-Copy New-Chat Continuation Prompts

### Prompt A — Central Orchestrator Continuation
```text
Act as the Central Orchestrator for sgeoffreycctang/sonobody.
1. This project auto-mounts sonobody on `main` via env-setup.sh; quickly verify `git status -sb`.
2. Read ONLY `AGENTS.md`, `PROJECT_LOG.md`, and (for 3D/pipeline work) `docs/SONO_3D_MODEL_ARCHITECTURE.md` first (do NOT load CHANGELOG.md, pipeline/*.json, or >100 KB monoliths into context). Use the `sonobody-orchestrator` skill and delegate deep reads/edits/tests to subagents.
3. Follow APPROVED `ARCH-3D` (4 primitives: `VOLUMETRIC_SOLID`, `ACOUSTIC_SHEET`, `ANALYTIC_TUBE_FIELD`, `LAYERED_ORGAN_OR_CARTILAGE` + Multi-Pod `4,096`-ID `LabelMap` + unified lossless Z-Anatomy pipeline) & `ARCH-IPAD` (full-fidelity binary 3D streaming + `HostPlatformBridge` for Native iPad App; no base64 `sonobody.html` cap trade-offs). Run `python3 scripts/fetch_startup_blend.py` when `Startup.blend` (`SonoBody_3D_Sources` on Drive) is needed.
4. Summarize the active state in 5 lines, then execute: <INSERT GOAL / e.g. Phase 1 brief docs/briefs/BRIEF_ARCH3D_PHASE1_RUNTIME_SLICER.md>.
5. Update `PROJECT_LOG.md` and end your response with the updated Copy-Paste Continuation Prompt.
```

### Prompt B — Scoped Worker Chat (Isolated Feature / Brief)
```text
Work as a scoped implementation worker on sgeoffreycctang/sonobody.
1. Confirm `git branch --show-current` is `main` (never edit `gh-pages`).
2. Read `AGENTS.md`, `PROJECT_LOG.md` (Sections 1–2 only), `docs/SONO_3D_MODEL_ARCHITECTURE.md` (if touching 3D geometry/LabelMap/pipeline), and `<PATH_TO_BRIEF_OR_FILES>`.
3. Align with APPROVED `ARCH-3D` + `ARCH-IPAD` (4 ultrasound-native primitives + Multi-Pod `4,096`-ID `LabelMap` + unified lossless Z-Anatomy extractor + full-fidelity streamed GLBs + `HostPlatformBridge` readiness; stage `Startup.blend` via `python3 scripts/fetch_startup_blend.py`; do NOT add destructive `bmesh` merges, `fill*.py` blobs, `cap=False` box clips, or `MIN_MESH_R_MM` inflation).
4. Implement ONLY the requested scope: <TASK>. Run targeted tests via `sonobody-qa-verify` skill.
5. Report exact commands, pass/fail results, and files touched (do NOT re-dump large diffs) so the Central Orchestrator can log and integrate them.
```

## 7. Chronological Session & Decision Log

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
