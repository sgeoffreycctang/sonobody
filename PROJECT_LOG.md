# SonoBody — Central Orchestrator Project Log

> **Read First:** Every new Antigravity chat should read `AGENTS.md` + this file (`PROJECT_LOG.md`) ONLY on Turn 1. Keep total startup context `< 15 KB`. Do NOT read `CHANGELOG.md` (`59 KB`), `pipeline/*.json` (`0.6–7.7 MB`), or full `>100 KB` monoliths into the main orchestrator context.

## 1. Control-Plane Snapshot & Rules

- **Current Release:** `v5.5.1` (`2026-12-23`) — tagged `v5.5.1` @ `76c2570`, `gh-pages` @ `9b1672e` *(prior `v5.5.0` @ `85428dd` / `4291fa8`)*
- **Live Endpoints (`v5.5.1` deployed):**
  - Web PWA: https://sgeoffreycctang.github.io/sonobody/
  - Standalone Offline HTML: https://sgeoffreycctang.github.io/sonobody/sonobody.html (`29.63 MB` SI / `29,625,332 B`, `28.253 MiB`, `< 42 MB` budget)
  - Phone Companion: https://sgeoffreycctang.github.io/sonobody/sonobody_phone_probe.html (`368.4 KB` / `368,372 B`, `359.7 KiB`)
- **Scale & Verification Baseline (`main` `v5.5.1`):** `7` regional pods (`2,467` structures: `2,404` non-skin solid + `56` open 2-manifold `acoustic_sheet` + `7` skin) + `11` `body_shell` = **`2,478` shipped meshes** (`28.38 MB` raw / `19.82 MB` gz validated, `0` `CC-BY-NC` leaks), `2,065` unique `masterId`s (`373` shared), `2,467`-node / `168`-edge / `30`-`groupHierarchy` graph (`4.1.0`), `780` curve structures (`1,890` splines), `38` bilateral presets (`76/76` R+L), `14` Diagnostic Views, `6/6` seams valid (`activePods[]` 7-seam window ready), universal mobile/portrait 50/50 split + pinned 2-row header + `980×2040` Desktop-site scaling + `#ppHideBtn`, `33`-file verified SW (rev `6baffd7da584`, `gitDirty: false`).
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
| Core Contracts & State | `src/core/` (`coordinateFrames.ts`, `simulationState.ts`, `contracts.ts`, `hostBridge.ts`, `capabilities.ts`, `profiler.ts`) | 13 named frames; `det = -1` reflection separate from `SO(3)`; `HostPlatformBridge` for Native iPad App |
| 7-Pod Anatomy & Curves | `src/anatomy/`, `src/anatomy.ts`, `src/regions.ts`, `public/models/`, `pipeline/` (`unified_schema.py`, `extract_unified.py`, `lossless_geometry.py`, `emit_primitives.py`, `build_unified_pilot.py`) | Do NOT dump `pipeline/*.json` (`0.6–7.7 MB`) into context; use targeted Python/jq queries; `-ke` preserves GLB `extras` |
| WebGL2 Ultrasound Physics | `src/usSim.ts` (**`110 KB`**), `src/labelmap.ts`, `src/display.ts`, `src/tissues.ts`, `src/ultrasound/` | Monolith: `usSim.ts`; `4,096`-ID `1024×20` `R01` table, `sheetLabel` MRT pass, GPU `ANALYTIC_TUBE_FIELD`, explicit `vesselKind` |
| Multimodal CV & Tracking | `src/bodyScan.ts` (**`132 KB`**), `src/aruco.ts`, `src/poseWorker.ts`, `src/tracking/`, `public/mediapipe/` | Monolith: `bodyScan.ts`; Apache-2.0 Face (3.76 MB) + Hand (7.82 MB) bundled offline |
| Phone Companion & Protocol v2 | `src/phoneProbe.ts` (**`174 KB`**), `src/companion/` (`onboarding.ts`, `protocol.ts`), `scripts/build_phone_companion.py` (**`141 KB`**), `serve_https.py` | Largest monoliths (`phoneProbe.ts`, `build_phone_companion.py`); Protocol v2 `S0→S7` FSM |
| Biomechanics & Contact | `src/biomechanics/` (`contactSolver.ts`, `deformationField.ts`, `materialProperties.ts`, `physiologicalMotion.ts`) | `C²` elastic deformation, rigid-bone mask, `detJ > 0.25`, geometric `indentMm` |
| Education, Presets & UI | `src/education/` (`presets_manifest.json`, `diagnosticViews.ts`, `guidedSweeps.ts`), `src/probe.ts`, `src/rendering/`, `src/main.ts` (**`165 KB`**), `index.html`, `src/style.css` | Monolith: `main.ts`; mobile 50/50 split + transform-hidden drawer + overlays toggle; 38-preset manifest |
| Packaging, PWA & QA Gates | `public/sw.js`, `scripts/generate_asset_manifest.py`, `scripts/build_standalone.py`, `scripts/unpack_shipped_raw_cache.mjs`, `scripts/verify_us_quality.py`, `tests/` | Build order: `companion → build → manifest → standalone` |

## 4. Strategic Goals, Active Backlog & Audit Findings

| Priority | ID | Item & Details | Status |
| :---: | :---: | :--- | :--- |
| `P0` | `ARCH-3D` | **Sono-First Multi-Primitive 3D Model & Extraction Architecture** ([`docs/SONO_3D_MODEL_ARCHITECTURE.md`](docs/SONO_3D_MODEL_ARCHITECTURE.md)): Phase 1 runtime (`4,096`-ID `R01`, `activePods[]`, `sheetLabel`, GPU `ANALYTIC_TUBE_FIELD`, `vesselKind`) + Phase 2 lossless Z-Anatomy pilot (`neck_bp + upper_limb`) **SHIPPED in `v5.5.0`** (`0` NC leaks, `0.0%` FL drop, `0.1573 mm` max Hausdorff). **Phase 3 queued for `v5.6.0`:** [`BRIEF_ARCH3D_PHASE3_WHOLE_BODY_AND_IPAD.md`](docs/briefs/BRIEF_ARCH3D_PHASE3_WHOLE_BODY_AND_IPAD.md) (5 remaining pods + 7th `thorax_abd↔hip` seam + `rights_register.json` refresh). | **Phase 1–2 Shipped (`v5.5.0`) — Phase 3 queued (`v5.6.0`)** |
| `P0` | `ARCH-IPAD` | **Full-Fidelity Binary 3D Streaming & Native iPad App North-Star**: `src/core/hostBridge.ts` contract shipped in `v5.5.0` (transport-agnostic `sonobody://` bundle scheme, ARKit 6-DoF VIO + honest LiDAR/TrueDepth `unavailable` default, Multipeer/BLE, CoreMotion, CoreHaptics, Apple Pencil). Swift/`WKWebView` shell integration queued in Phase 3 (`v5.6.0`). | Contract shipped — Swift shell in Phase 3 |
| `P0` | `SRC-DRIVE` | Pre-2027 Z-Anatomy `Startup.blend` (`306.84 MB`, SHA-256 `9f08a17...`) + `Z-Anatomy.zip` + `TA2.csv` + `PROVENANCE_MANIFEST.json` verified & uploaded to Google Drive `SonoBody_3D_Sources` (`1Bvx0AEU4Kz2RBHAfy7ebUmsaHgRIYPN2`, attached to project) + `scripts/fetch_startup_blend.py`. | Done (`2026-12-22`) |
| `P0` | `ORCH-1` | Push `PROJECT_LOG.md`, `AGENTS.md`, `docs/EXTRACTION_PIPELINE_AUDIT.md`, `docs/SESSION_ARCHIVE.md`, and `.agents/skills/*` to `origin/main`; add `/home/antigravity/env-setup.sh` so new chat VMs auto-checkout `main` and symlink rules/skills. | Done (`2026-12-22`) |
| `P0` | `ORCH-2` | Detach legacy `sgeoffreycctang/sonopelvis-v2` from project resources so `sonobody` is the single default repository workspace. | Done (`2026-12-22`) |
| `P1` | `VAL-HW` | Real-device bench validation (`docs/V5_4_TRACKING_COMPANION_BRIEF.md` §6): Android Chrome ARCore 6-DoF TMJ + 30° head-turn invariance + camera-cover `< 1 s` alert + Wi-Fi drop recovery + iOS Safari Showcase IMU-only + M2 iPad 60 fps thermal test + mobile 50/50 split touch check. | Pending hardware |
| `P1` | `VAL-CL` | Blinded clinician validation (`docs/CLINICAL_VALIDATION.md`): regional anaesthetist review of 38 bilateral presets (`76` views) + 14 Organ/MSK Diagnostic Views. | Pending clinician |
| `P2` | `DOC-SYNC` | Refreshed `ARCHITECTURE_V4.md`, `KNOWN_LIMITATIONS.md`, `PERFORMANCE_REPORT.md` (preserving §3 SwiftShader verbatim as historical `v5.0`), `SOURCE_TO_RUNTIME_GEOMETRY.md`, `RIGHTS_REGISTER.md`, `SOURCE_TO_PRODUCTION_AUDIT.md`, `CLINICAL_VALIDATION.md`, `README.md`, and `CHANGELOG.md` to `v5.5.0`. *(Refresh `pipeline/rights_register.json` `2026-12-17` snapshot + resolve legacy `lower_limb` `obturator_n` trace note in Phase 3.)* | Done (`2026-12-22`) |
| `P2` | `MOD-REF` | Incrementally decompose `>100 KB` monoliths (`phoneProbe.ts`, `main.ts`, `build_phone_companion.py`, `bodyScan.ts`, `usSim.ts`) only when touched by active feature work. | Backlog |

## 5. Condensed Release History (`v1.0.0` → `v5.5.1`)

*(Full notes live in `CHANGELOG.md` — read selectively only when auditing a past release.)*

| Version | Tag Date | Commit | Milestone Summary |
| :--- | :---: | :---: | :--- |
| `v5.5.1` | 2026-12-23 | `76c2570` | Universal mobile/portrait 50/50 split (`980×2040` Android Chrome Desktop-site fix), pinned 2-row header (`#topNavStrip`), `#ppHideBtn`, `1.85–1.95×` tall-portrait UI/HUD scaling |
| `v5.5.0` | 2026-12-22 | `85428dd` | `ARCH-3D` Phase 1–2 (`4,096`-ID `R01`, `sheetLabel`, GPU tubes, `neck_bp + upper_limb` lossless pilot), `HostPlatformBridge`, mobile 50/50 split + hideable controls/overlays UI |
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
Act as the Central Orchestrator for sgeoffreycctang/sonobody (`v5.5.1`).
1. This project auto-mounts sonobody on `main` via env-setup.sh; quickly verify `git status -sb`.
2. Read ONLY `AGENTS.md`, `PROJECT_LOG.md`, and (for 3D/pipeline work) `docs/SONO_3D_MODEL_ARCHITECTURE.md` first (do NOT load CHANGELOG.md, pipeline/*.json, or >100 KB monoliths into context). Use the `sonobody-orchestrator` skill and delegate deep reads/edits/tests to subagents.
3. Follow APPROVED `ARCH-3D` (`v5.5.0` shipped Phase 1–2 `neck_bp + upper_limb` lossless pilot; `v5.5.1` fixed mobile portrait & `980×2040` Android Chrome Desktop-site 50/50 split + pinned 2-row header) & `ARCH-IPAD` (full-fidelity binary 3D streaming + `HostPlatformBridge` for Native iPad App; no base64 `sonobody.html` cap trade-offs). Run `python3 scripts/fetch_startup_blend.py` when `Startup.blend` (`SonoBody_3D_Sources` on Drive) is needed and `node scripts/unpack_shipped_raw_cache.mjs` to seed `.cache/*_raw.glb`.
4. Summarize the active state in 5 lines, then execute: <INSERT GOAL / e.g. v5.6.0 Phase 3 brief docs/briefs/BRIEF_ARCH3D_PHASE3_WHOLE_BODY_AND_IPAD.md>.
5. Update `PROJECT_LOG.md`, commit and push verified `main` changes to GitHub (`git push origin main`; never force-push or touch `gh-pages` unless deploying), and end your response with the updated Copy-Paste Continuation Prompt.
```

### Prompt B — Scoped Worker Chat (Isolated Feature / Brief)
```text
Work as a scoped implementation worker on sgeoffreycctang/sonobody (`v5.5.1`).
1. Confirm `git branch --show-current` is `main` (never edit `gh-pages`).
2. Read `AGENTS.md`, `PROJECT_LOG.md` (Sections 1–2 only), `docs/SONO_3D_MODEL_ARCHITECTURE.md` (if touching 3D geometry/LabelMap/pipeline), and `<PATH_TO_BRIEF_OR_FILES>`.
3. Align with APPROVED `ARCH-3D` + `ARCH-IPAD` (4 ultrasound-native primitives + Multi-Pod `4,096`-ID `LabelMap` + unified lossless Z-Anatomy extractor with `-ke` + full-fidelity streamed GLBs + `HostPlatformBridge`; stage `Startup.blend` via `python3 scripts/fetch_startup_blend.py` and `.cache/*_raw.glb` via `node scripts/unpack_shipped_raw_cache.mjs`; do NOT add destructive `bmesh` merges, `fill*.py` blobs, `cap=False` box clips, or `MIN_MESH_R_MM` inflation).
4. Implement ONLY the requested scope: <TASK>. Run targeted tests via `sonobody-qa-verify` skill.
5. Commit and push verified `main` commits to `origin/main` (unless instructed otherwise; never force-push or touch `gh-pages`), and report exact commit SHAs, commands, pass/fail results, and files touched (do NOT re-dump large diffs) so the Central Orchestrator can log and integrate them.
```

## 7. Chronological Session & Decision Log

### 2026-12-23 — Session 006: `v5.5.1` Mobile Portrait & Android Chrome "Desktop Site" (`980×2040`) 50/50 Split Fix
- **Scope:** Implemented universal mobile/portrait split MQ (`(max-width: 900px), (orientation: portrait), ((pointer: coarse) and (max-width: 1180px))`), pinned 2-row mobile header (`#topNavStrip` wrapped around `#regionTabs` + `#presets` with desktop `display: contents` + flex `order` parity; Row 1 pins `.brand` + `#sideBtn` + `#toggleOverlaysBtn` + `#controlsBtn` + relabeled `#phoneBtn` `📷 Webcam`), `#ppHideBtn` (`▾ Hide Panel`) keeping tracking running while hidden, `body.studio` portrait overrides, tall-portrait (`980×1980+`, aspect `<= 0.60`, excluding `4:3` iPads) `1.85–1.95×` UI/HUD scaling (`#controls` `zoom: 1.95; max-height: calc(74dvh / 1.95)`, `layoutUS()` clearance `padTop=114.2` vs `.us-tools` `59`, `drawHUD()`/`drawLabels()` `hudScale=1.85`, strictly `1.0` on desktop), version bump `5.5.0 -> 5.5.1`, tagged **`v5.5.1` @ `76c2570`** (`38a6f7c` + `76c2570`), pushed `main` + tag, and deployed `dist/` to **`gh-pages` @ `9b1672e`** via isolated `git worktree`.
- **Verification Summary:** `npm run test:unit` (`61/61`), `verify_mobile_layout.py` PASS across 3 viewports (`390×844` touch: `top 76→38`, `390×384` split, Row 1 `190.8..384`, WebGL `0.6124`/`0.9024`; `980×2040` touch: `top 144→72`, `980×948` split, Row 1 `503.7..915` @ `20px`, `#controls top=530.4..2040`, WebGL `0.5995`/`0.8941`; `1440×860` desktop: `top 52`, header order preserved, `1108→1440`; `0` console/page errors), `verify_phone_companion.py` (`3/3`, `link_loss_alert_s=2.425 s`, `0` CDN; transient first-run SwiftShader `setRegion` 5s timeout resolved on rerun), `verify_us_quality.py --stage part1` PASS (`contrast=4.1 dB`, `fascia_p95=0.770`, `var_ratio=0.580`, `NCC=0.934`, `l_mbb deepBrightFrac=0.00548`, `l_neur capsule mean=0.01`, `0` errors), `verify_v4_e2e.py --stage part3` PASS (`sw_status.verified=true`, `missing=[]`), standalone `dist/sonobody.html` = `29,625,332 B` (`29.63 MB` SI / `28.253 MiB`), companion = `368,372 B` (`359.7 KiB`), manifest rev `6baffd7da584` (`33` files, `gitDirty=false`).
- **Next Actions:** Proceed to **`v5.6.0` Phase 3** ([`docs/briefs/BRIEF_ARCH3D_PHASE3_WHOLE_BODY_AND_IPAD.md`](docs/briefs/BRIEF_ARCH3D_PHASE3_WHOLE_BODY_AND_IPAD.md)) covering the remaining 5 pods, 7th `thorax_abd↔hip` seam, `pipeline/rights_register.json` refresh, legacy `lower_limb` `obturator_n` trace note, and Native iPadOS Swift/`WKWebView` shell (`ARCH-IPAD`).

### 2026-12-22 — Session 005: Mobile 50/50 Split UI + `v5.5.0` Release & `gh-pages` Deploy
- **Scope:** Implemented mobile 50/50 top-anatomy / bottom-sonograph layout (`<= 900px`), transform-hidden collapsible `#controls` / `#phoneDrawer` (keeping `<video id="ppVideo">` mounted), hideable viewport overlays (`#toggleOverlaysBtn` / `#restoreOverlaysFab`), `USDisplay.layout(..., opts)`, version bump `5.4.0 -> 5.5.0` across all surfaces (`package.json`, `index.html`, `src/main.ts`, `src/phoneProbe.ts`, `public/sw.js`, `scripts/generate_asset_manifest.py`, `scripts/build_phone_companion.py`, `README.md`, `CHANGELOG.md`), added `tests/integration/verify_mobile_layout.py`, tagged **`v5.5.0` @ `85428dd`** (`539ad2c` + `85428dd`), pushed `main` + tag, and deployed `dist/` to **`gh-pages` @ `4291fa8`** via isolated `git worktree`.
- **Verification Summary:** `npm run test:unit` (`61/61`), `npm run test:meshes` (`2,467` structs: `2,404` solid + `56` sheets + `7` skin, `28.38 MB` raw / `19.82 MB` gz, `0` fail), `verify_mobile_layout.py` PASS (`390×844` top `#view3d` `390×399` & bottom `#viewUS` `390×399` non-black WebGL, drawer + overlays + desktop `1440×860` collapse `1108 -> 1440`, `0` console/page errors), `verify_phone_companion.py` (`3/3`, `0` CDN, `link_loss_alert_s=2.719 s`), `verify_us_quality.py --stage part1` PASS (`contrast=4.1 dB`, `fascia_p95=0.770`, `var_ratio=0.580`, `NCC=0.934`, `l_mbb deepBrightFrac=0.00548`, `l_neur capsule mean=0.01`, `0` errors), `verify_v4_e2e.py --stage part1a` PASS (`R01 mean_abs_diff=0.0`, stale load dropped), `--stage part3` PASS (`sw_status={verified:true, missing:[], version:"5.5.0"}`), standalone `dist/sonobody.html` = `29,621,466 B` (`29.62 MB` SI / `28.249 MiB`), companion = `368,372 B` (`359.7 KiB`), manifest rev `8620ad123591` (`33` files, `gitDirty=false`).
- **Next Actions:** Proceed to **`v5.6.0` Phase 3** ([`docs/briefs/BRIEF_ARCH3D_PHASE3_WHOLE_BODY_AND_IPAD.md`](docs/briefs/BRIEF_ARCH3D_PHASE3_WHOLE_BODY_AND_IPAD.md)) covering the remaining 5 pods, 7th `thorax_abd↔hip` seam, `pipeline/rights_register.json` refresh, legacy `lower_limb` `obturator_n` trace note, and Native iPadOS Swift/`WKWebView` shell (`ARCH-IPAD`).

### 2026-12-22 — Session 004: VM QA Bootstrap, `ARCH-3D` Phase 1–2 Pilot, `DOC-SYNC` & 10/10 Playwright QA
- **Scope:** Bootstrapped fresh-VM tooling (`.venv-sp`, Blender `4.0.2`, SHA-256-verified Drive `Startup.blend` + `TA2.csv`, `scripts/unpack_shipped_raw_cache.mjs`), executed **`ARCH-3D` Phase 1** (runtime slicer + `HostPlatformBridge`), **`ARCH-3D` Phase 2** (unified lossless Z-Anatomy pilot on `neck_bp + upper_limb`), **`DOC-SYNC`** + `BRIEF_ARCH3D_PHASE3_WHOLE_BODY_AND_IPAD.md`, full 10-stage Playwright verification, clean `asset_manifest.json` rebuild (`gitDirty: false`), and locked GitHub push rule in `AGENTS.md`, `sonobody-orchestrator` skill, and §6 prompts. **Pushed to `origin/main`; `gh-pages` untouched; `v5.5.0` held.**
- **Commits on `main` (base `9a34a39`):**
  - Wave 0: `6d4ea7b` (`scripts/unpack_shipped_raw_cache.mjs`).
  - Wave 1 (Phase 1): `c8ecd50` (`4,096`-ID `R01` + `hostBridge.ts`), `ffdfbea` (`activePods[]` + `sheetLabel` MRT pass), `de79cc6` (tiled `1024×20` `tTissue`, lossless signed-`float16` IDs, GPU `ANALYTIC_TUBE_FIELD`, explicit `vesselKind`), `d7916a6` (`61/61` unit/phantom tests).
  - Wave 2 (Phase 2): `12ff954` (`gltfpack -ke`, open 2-manifold `acoustic_sheet` validators, `sheetEcho` calibration), `6f716fe` (`unified_schema.py`, `extract_unified.py`, `lossless_geometry.py`, `emit_primitives.py`, `build_unified_pilot.py`, `groupHierarchy[]`, `verify_arch3d_phase2_pilot.py`), `cef4ca2` (`neck_bp` `568` structs / `5.24 MB` + `upper_limb` `245` structs / `2.76 MB`, `anatomical_graph_v4.json` `4.1.0`, `neurovascular_curves_v5.json`).
  - Wave 3–4 (`DOC-SYNC`, manifest, push rule): `d71d91b` (refreshed 8 docs, authored `BRIEF_ARCH3D_PHASE3_WHOLE_BODY_AND_IPAD.md`), `65e5186` (`PROJECT_LOG.md`), `0c22b9e` (`asset_manifest.json` `gitDirty=false`), plus `AGENTS.md` / `SKILL.md` / `PROJECT_LOG.md` push-rule sync.
- **Verification Summary:** `ncBlocked=132/132` (`0` NC leaks in `provenance.json` / `rights_register.json`), `droppedFlRatio=0.0` (`220,026/220,026` FL kept), `maxLandmarkHausdorffMm=0.1573 mm` (`<= 0.35 mm`, 35 bones), `growthOverlapVoxels=0`, `dist/sonobody.html=29,614,894 B` (`29.61 MB` SI `< 42 MB`), `7/7` topology, `6/6` seams (`neck_bp↔upper_limb=0.028 mm`), `38/38` presets, `61/61` unit, `6/6` asymmetry/cranial, `2,467` meshes, **10/10 Playwright stages PASS** (`verify_arch3d_phase2_pilot --browser-stage`, `verify_phone_companion` 3/3, `verify_us_quality` `part1` `contrast=4.1 dB`/`fascia_p95=0.770`/`NCC=0.934` + `part2`, `verify_v4_e2e` `part1a` `R01 mean_abs_diff=0.0` + `part1b/1c/2a/2b/3` `76/76` bilateral, `sw_verified=true`).
- **Next Actions:** Execute **Phase 3** ([`docs/briefs/BRIEF_ARCH3D_PHASE3_WHOLE_BODY_AND_IPAD.md`](docs/briefs/BRIEF_ARCH3D_PHASE3_WHOLE_BODY_AND_IPAD.md)) covering the remaining 5 pods, 7th `thorax_abd↔hip` seam, `pipeline/rights_register.json` refresh, legacy `lower_limb` `obturator_n` trace note, and Native iPadOS Swift/`WKWebView` shell integration (`ARCH-IPAD`), pushing verified `main` changes at session close.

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
