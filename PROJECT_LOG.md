# SonoBody — Central Orchestrator Project Log

> **Read First:** Every new Antigravity chat should read `AGENTS.md` + this file (`PROJECT_LOG.md`) ONLY on Turn 1. Keep total startup context `< 15 KB`. Do NOT read `CHANGELOG.md` (`59+ KB`), `pipeline/*.json` (`0.6–12.5 MB`), or full `>100 KB` monoliths into the main orchestrator context.

## 1. Control-Plane Snapshot & Rules

- **Active Deployed Release:** **`v6.2.0`** (`2026-12-26`, **`main` @ `cd2c7ce`**, annotated tag **`v6.2.0` (`527d715` → `cd2c7ce`)**, **`gh-pages` @ `dd148bc`**; feature **`a07fe4a`**, release prep **`5c47544`**; *prior release: `v6.1.0` @ `034d1e2` / tag `42f3a92` / `gh-pages` @ `246c0dd`*)
- **Live Endpoints (`v6.2.0` deployed to GitHub Pages, built `2026-12-26T10:33:00Z`):**
  - Web PWA: https://sgeoffreycctang.github.io/sonobody/
  - Standalone Offline HTML: https://sgeoffreycctang.github.io/sonobody/sonobody.html (`dist/sonobody.html` **`63,608,758 B` / `63.61 MB` SI / `60.662 MiB`**, `< 85 MB` budget)
  - Phone Companion: https://sgeoffreycctang.github.io/sonobody/sonobody_phone_probe.html (**`374,624 B` / `365.8 KiB`**)
- **Scale & Verification Baseline (`v6.2.0` = `v6.1.0` tracking + `v6.2.0` efficiency/artefact/LAN overhaul @ `cd2c7ce`):** `7` regional pods (`3,049` structures: `2,827` closed solid non-skin + `215` open 2-manifold `acoustic_sheet` + `7` skin) + `12` `body_shell` (incl. clean-room VH `shell_kidneys`) = **`3,061` shipped meshes** (`65.06 MB` raw / `45.69 MB` gz-6; `0` female reproductive organs — female pelvic/breast variant planned `v6.3+`), `7,184` audited `Startup.blend` objects (`132/132` NC blocked, **`0` leaks**), `2,549` unique `masterId`s (`440` shared), `ta2Id` **`2,644/3,049 (86.7%)`**, `anatomical_graph_v4.json` (`4.2.0`, `1.93 MB` compact), `964` curves (`2,158` splines, `4.81 MB` compact), `38` bilateral presets (`76/76` R+L), `15` Diagnostic Views, `7/7` seams (`BP max gap=0.097 mm` / validator `0.122 mm`), **`286/286`** `verify_anatomical_precision.py` (`v2.0.0`), **`87/87` unit tests** (incl. **`9/9` `efficiency_and_cleanup_v62`** + `11/11` `lateral_and_6dof_v61`), **`6/6` `asymmetry_and_cranial`**, **`3,049/3,049` meshes**, **`3/3` companion**, **`verify_mobile_layout` (`v6.2.0`)**, **`verify_v4_e2e` post-stamp `part3` PASS (`0` errors)**, `R01 changed_floats=0/81920`, **`0.0` B-mode emphasis leak**, **`31`-file manifest (`22` precached, `manifestRevision=a88bfcf081d1`, `gitCommit=5c47544`, `gitDirty: false`, `distBuilt: true`)**.
- **Log Rollover Cap:** Keep `PROJECT_LOG.md` under **`250` lines (`~12 KB`)**. Retain only the **10 most recent** session entries below; move older entries to `docs/SESSION_ARCHIVE.md`.

## 2. Non-Negotiable Project Invariants (Must Never Regress)

1. **Education-Only & Honest Capability Disclosure:** SonoBody is a synthetic educational atlas, not patient imaging. Label WebXR `local` sessions strictly as `WebXR VIO 6-DoF` and report `depthSensing: "unavailable"` unless a genuine `XRDepthInformation` frame is received. Never label VIO as `"ToF"`. Never fabricate clinical or real-device mm accuracy.
2. **Browser User-Gesture Rule:** Camera, motion (`DeviceOrientationEvent.requestPermission()`), and WebXR sessions require an explicit user tap. Onboarding guides taps; never attempt silent auto-start.
3. **Licensing & Clean-Room Gate:** Keep **`0` `CC-BY-NC` Z-Anatomy assets** (`132/132` blocked: `Kidney*`, `Renal pelvis*`, `Inner Ear*`; preserve the `20` clean-room NLM VH Female renal pod meshes + `body_shell:shell_kidneys` and `22` clean-room bilateral ear/`CN VIII` meshes). Preserve `CC BY-SA 4.0`, `CC BY-SA 3.0`, `CC BY 4.0`, Public Domain (NLM VH), and Apache-2.0 (MediaPipe `.task`) attributions in `docs/RIGHTS_REGISTER.md`.
4. **Core Physics, Geometry & Runtime Gates:** `R01` frozen FNV-1a tissue tables (`changed_floats = 0/81920`, async load fencing), `0` non-skin open/non-manifold/degenerate edges (`check_topology.py --all`, `npm run test:meshes`, IEEE-754 f32 `-vp 16` parity), `7/7` inter-pod seams valid (`validate_seams_and_calibres.py`), `38` presets calibrated bilaterally (`76/76`), `0` B-mode leak from 3D emphasis, and `31`-file offline SW (`22` precached) + MediaPipe Face/Hand parity (`0` CDN requests).
5. **VM Test Safety:** Never run two Playwright Chromium instances concurrently. Keep every command `< 600 s`; kill stray `headless_shell` processes between stages (`pkill -x headless_shell`). Use `/home/antigravity/.venv-sp/bin/python` for geometry scripts and `python3` for Playwright. Never stage `.cache/` or `tmp_*`.

## 3. Architecture & Subsystem Ownership Map

| Subsystem | Key Files | Notes / Context Hazard |
| :--- | :--- | :--- |
| Core Contracts & State | `src/core/` (`coordinateFrames.ts`, `simulationState.ts`, `contracts.ts`, `hostBridge.ts`, `capabilities.ts`, `profiler.ts`) | 13 named frames; `det = -1` reflection separate from `SO(3)`; `HostPlatformBridge` for Native iPad App |
| 7-Pod Anatomy & Curves | `src/anatomy/`, `src/anatomy.ts`, `src/regions.ts`, `public/models/`, `pipeline/` (`unified_schema.py`, `extract_unified.py`, `lossless_geometry.py`, `emit_primitives.py`, `mesh_repair.py`) | Compact single-line `public/models/*.json` (`-8.72 MB`); `-ke` preserves GLB `extras`; LRU pod eviction (`3/4`) |
| WebGL2 Ultrasound Physics | `src/usSim.ts` (**`110 KB`**), `src/labelmap.ts`, `src/display.ts`, `src/tissues.ts`, `src/ultrasound/` | Monolith: `usSim.ts`; `4,096`-ID `1024×20` `R01`, radix-16 `BLOCK_PREFIX_FS` (`15×`), `cam.far=1.20` |
| Multimodal CV & Tracking | `src/bodyScan.ts` (**`132 KB`**), `src/aruco.ts`, `src/poseWorker.ts`, `src/tracking/`, `public/mediapipe/` | Monolith: `bodyScan.ts`; Apache-2.0 Face (`3.76 MB`) + Hand (`7.82 MB`) bundled (`pose_landmarker_lite.task` removed) |
| Phone Companion & Protocol v2 | `src/phoneProbe.ts` (**`163 KB`**), `src/companion/` (`onboarding.ts`, `protocol.ts`), `scripts/build_phone_companion.py` (**`145 KB`**), `serve_https.py` | Protocol v2 `S0→S7` FSM; bidirectional `/api/host_cmd` → `/api/imu` drain; uppercase room norm |
| Biomechanics & Contact | `src/biomechanics/` (`contactSolver.ts`, `deformationField.ts`, `materialProperties.ts`, `physiologicalMotion.ts`) | `C²` single-pass deform; `SkinTriangleGrid` stride-4 unpacked (`145.2×` faster); `detJ > 0.25` |
| Education, Presets & UI | `src/education/` (`presets_manifest.json`, `diagnosticViews.ts`, `guidedSweeps.ts`, `refOverlay.ts`), `src/probe.ts`, `src/rendering/`, `src/main.ts` (**`197 KB`**), `index.html`, `src/style.css` | Monolith: `main.ts`; lazy `basePositions`; mobile 50/50 split + transform-hidden drawer |
| Packaging, PWA & QA Gates | `public/sw.js`, `scripts/generate_asset_manifest.py`, `scripts/build_standalone.py`, `scripts/unpack_shipped_raw_cache.mjs`, `scripts/verify_us_quality.py`, `tests/` | Build order: `companion → build → manifest → standalone`; keep `CACHE_PREFIX = 'sonobody-cache-v5-'` |

## 4. Strategic Goals, Active Backlog & Audit Findings

| Priority | ID | Item & Details | Status |
| :---: | :---: | :--- | :--- |
| `P0` | `V62-HL` | **Interactive Click-on-Label 3D+2D Structure Highlight (`main`, post-`v6.2.0`):** `src/rendering/structureHighlight.ts` + `#structIdOverlay3d` (`#structIdBeacon3d`, top-left `#structIdCard3d`, `#structIdClearBtn`), cloned `MeshPhysicalMaterial` (`onBeforeCompile`/`customProgramCacheKey`/`userData` preserved) + parent-attached X-ray glow (`depthTest:false`, `opacity:0.34`, no-op `raycast`), targeted `#hud` contour/pill highlight (even with `Contours` off), symmetrical Orbit 3D tap, hidden-layer temporary reveal/restore, Exam/Clean guards, `OrbitControls` tap-capture fix. `90/90` unit, `verify_label_highlight` (`0.0` B-mode leak, `isb` `0.46%` 3D, `pelvis_bladder` `35.99%` 3D, mobile `390×844` 50/50), `verify_mobile_layout` PASS. | **Pushed to `main` (ready to deploy)** |
| `P0` | `V62-EFF` | **Efficiency, Physics/Rendering Artefact & Offline LAN Overhaul (`v6.2.0`, `a07fe4a` → `cd2c7ce`):** Single-pass deform, artery pulse fix, nested lumen/neck-step & `body_shell` AO fixes, `SkinTriangleGrid` (`145.2×`, stride-4 unpacked), `KHR_mesh_quantization` branch emphasis fix, radix-16 `BLOCK_PREFIX_FS` (`15×`, `max_diff=1.78e-14`), LRU pod eviction `3/4` + lazy `basePositions`, `serve_https.py` bidirectional `/api/host_cmd`, companion gesture/visibility resets, `-27.63 MB` tracked / `-664 MB` disk cleanup. `87/87` unit tests PASS. | **Deployed (`v6.2.0` @ `dd148bc`)** |
| `P0` | `V61-TRK` | **Webcam & WebXR VIO 6-DoF Lateral Tracking Overhaul (`v6.1.0`, `72e4ea2` → `034d1e2`):** `L1–L6`, `A1–A3`, `A5` ([`docs/briefs/BRIEF_TRACKING_V61_LATERAL_6DOF.md`](docs/briefs/BRIEF_TRACKING_V61_LATERAL_6DOF.md)). `72/72` unit (`11/11` v6.1), `6/6` asymmetry, `3,049` meshes. | **Deployed (`v6.1.0` @ `246c0dd`)** |
| `P0` | `V6-WAVES` | **Waves A–D Head-to-Toe Adult Male 3D Anatomical Precision (`v6.0.0`, `853e06b` → `01452f1`):** `3,049` pod + `12` shell (`shell_kidneys`) = `3,061` meshes, `2,549` masterIds (`440` shared), `ta2Id 86.7%`, `964` curves, `286/286` precision `v2.0.0`, `76/76` bilateral. | **Deployed (`v6.0.0` @ `e1f18e9`)** |
| `P0` | `ARCH-3D` | **Sono-First Multi-Primitive 3D Model Architecture** ([`docs/SONO_3D_MODEL_ARCHITECTURE.md`](docs/SONO_3D_MODEL_ARCHITECTURE.md)): Phase 1–3 whole-body lossless 4-primitive pipeline + `215` draped `ACOUSTIC_SHEET`s + `7/7` seams SHIPPED. | **Complete (`v6.0.0`)** |
| `P0` | `ARCH-IPAD` | **Full-Fidelity Binary 3D Streaming & Native iPad App North-Star**: `HostPlatformBridge` shipped; streams `3,061`-mesh 7-pod GLBs (`65.06 MB` raw / `45.69 MB` gz-6, max pod `11.94 MB`). Swift/`WKWebView` shell next (macOS/Xcode required). | Ready for Swift/`WKWebView` shell |
| `P1` | `V63-FEM` | **Female Pod Variant (`v6.3+`):** Planned female pelvic reproductive organs & breast parenchyma (not in adult male baseline; documented in `docs/KNOWN_LIMITATIONS.md`). | Planned (`v6.3+`) |
| `P0` | `FID-REF` / `FID-US` / `ANAT-SMALL` | **Stage 1–3 Fidelity & Reference Harness** ([`docs/briefs/BRIEF_FIDELITY_V57_V59.md`](docs/briefs/BRIEF_FIDELITY_V57_V59.md)): `Mean EMD 19.81 → 11.09 (-44.02%)`, `eq0 = 0.0%` 6/6, `sagitta = 0.1033 mm`, microanatomy/PSF/artefacts, 4-way LUT (`pwr=1.88/scw=0.08/base=0.028`). | Shipped (`v5.7.0`) |
| `P0` | `SRC-DRIVE` / `ORCH-1` / `ORCH-2` | Pre-2027 Z-Anatomy `Startup.blend` (`306.84 MB`, SHA-256 `9f08a17...`) on Drive `SonoBody_3D_Sources` (`fetch_startup_blend.py`), single-repo `sonobody` workspace, `env-setup.sh`. | Done (`2026-12-22`) |
| `P1` | `VAL-HW` | Real-device bench validation (`docs/TRACKING_CALIBRATION.md` §4–§5): Android Chrome ARCore `WebXR VIO 6-DoF` lateral sweeps, iOS Safari Showcase IMU azimuth sweeps, `1280×720` mirrored webcam oblique ArUco rig, M2 iPad 60 fps thermal. | Pending hardware |
| `P1` | `VAL-CL` | Blinded clinician validation (`docs/CLINICAL_VALIDATION.md`): regional anaesthetist review of 38 bilateral presets (`76` views) + 15 Diagnostic Views. | Pending clinician |
| `P2` | `MOD-REF` | Incrementally decompose `>100 KB` monoliths (`phoneProbe.ts`, `main.ts`, `build_phone_companion.py`, `bodyScan.ts`, `usSim.ts`) only when touched by active feature work. | Backlog |

## 5. Condensed Release History (`v1.0.0` → `v6.2.0`)

*(Full notes live in `CHANGELOG.md` — read selectively only when auditing a past release.)*

| Version | Tag Date | Commit | Milestone Summary |
| :--- | :---: | :---: | :--- |
| `v6.2.0` | 2026-12-26 | `cd2c7ce` | Efficiency, physics/rendering artefact & offline LAN overhaul (feat `a07fe4a`, prep `5c47544`, tag `527d715`, `gh-pages` `dd148bc`): single-pass deform, artery pulse/nested lumen/neck-step/`body_shell` AO fixes, `SkinTriangleGrid` `145.2×`, radix-16 `BLOCK_PREFIX_FS` `15×`, `KHR_mesh_quantization` emphasis fix, LRU pod eviction `3/4` + lazy `basePositions`, bidirectional `/api/host_cmd`, `-27.63 MB` tracked / `-664 MB` disk cleanup (`87/87` unit, `31`-file manifest / `22` precached) |
| `v6.1.0` | 2026-12-26 | `034d1e2` | Webcam & `WebXR VIO 6-DoF` lateral tracking overhaul (feat `72e4ea2`, prep `1400384`, tag `42f3a92`, `gh-pages` `246c0dd`; `L1–L6`, `A1–A3`, `A5`, `72/72` unit, `3,049` meshes, `0` `"ToF"` mislabels) |
| `v6.0.0` | 2026-12-25 | `01452f1` | Waves A–D adult male precision (tag `3c387a1`, `gh-pages` `e1f18e9`): `3,049` pod (`215` sheets) + `12` shell (`shell_kidneys`) = `3,061` meshes, `2,549` masterIds (`440` shared), `ta2Id 86.7%`, `964` curves, `286/286` precision `v2.0.0`, clean-room ear/`CN VIII` + VH kidneys, IEEE-754 f32 `-vp 16` parity |
| `v5.7.0` | 2026-12-25 | `ac04838` | Maximal-fidelity 3-stage rollout (`5.9→5.7→5.8`): `2,684` pod (`200` sheets) + `11` shell = `2,695` meshes, `258/258` precision, `860` curves, `15` Diag Views, `Mean EMD 19.81 → 11.09 (-44.02%)`, `eq0 = 0.0%` 6/6, `sagitta = 0.1033 mm` |
| `v5.6.0` | 2026-12-24 | `cc0b6a1` | `ARCH-3D` Phase 3 whole-body rollout (`6.49M` tris / `2,621` meshes), `182` draped `ACOUSTIC_SHEET`s, `+33` structs, `7/7` seams, flipped `Iliopsoas fascia.l` fix |
| `v5.5.3` | 2026-12-23 | `9d5cfd0` | Deeper cervical straps, conformal `pretracheal_fascia`, `stellate_ganglion`/`symp_trunk`, `+61` structs (`2,588` meshes) |
| `v5.5.2` | 2026-12-23 | `498b715` | Eliminated curved-line sheet artefacts: conformal draped `ACOUSTIC_SHEET`s, `pow(cosS,3.8)` anisotropy |
| `v5.5.1` | 2026-12-23 | `76c2570` | Universal mobile/portrait 50/50 split (`980×2040` Desktop-site fix), pinned 2-row header, `1.85–1.95×` scaling |
| `v5.5.0` | 2026-12-22 | `85428dd` | `ARCH-3D` Phase 1–2 (`4,096`-ID `R01`, `sheetLabel`, GPU tubes, pilot), `HostPlatformBridge`, mobile split UI |
| `v5.4.0` | 2026-12-21 | `b774e2e` | Forced phone onboarding (`S0→S7`), Protocol v2, Showcase IMU+Webcam, offline MediaPipe Face+Hand |
| `v5.3.0` | 2026-12-17 | `38444ae` | 7th pod (`upper_limb`), head-to-toe completion (`2,405` structs / `38` presets / `14` views), `#usHoverTip` |
| `v5.2.0` | 2026-12-17 | `d1337fb` | Complete head & neck reconstruction: multi-part eyes, tongue/oral/pharynx/larynx, fine vessels |
| `v5.1.0` | 2026-12-17 | `f10a405` | Bilateral asymmetric viscera, complete cranial anatomy, v5.1 acoustics, full 7,184-obj source audit |
| `v5.0.0` | 2026-12-16 | `512531b` | Whole-body atlas sources, rights compliance (VH clean-room kidneys), pre-bake curves, v5 acoustics |
| `v4.0.0` | 2026-12-15 | `9fd57d8` | Workstreams A–H (`R01–R05`): frozen tissue tables, graph/seams, physics phantoms, tracking, biomechanics |
| `v3.1.0` | 2026-12-15 | `62cf4ad` | New `head_face` pod (8 craniofacial presets) + small-nerve recovery across 5 pods (`34` presets) |
| `v3.0.0` | 2026-12-14 | `1c88b04` | Coherent+diffuse WebGL2 engine, `p=1.35` compounding, thin-fascia & 3D-fibre rebuild |
| `v2.1.0` | 2026-12-14 | `f07293f` | Nonzero-winding stencil slicer, analytic pleural reflector, manifold gate, `verify_us_quality.py` |
| `v2.0.0` | 2026-12-14 | `13da13c` | 5-pod whole-body atlas (`26` core blocks): Thorax/Abd, Spine/Pain, Lower Limb |
| `v1.1.0–1.1.2` | 2026-12-09 | `0908661`–`993ea6e` | Acoustic overhaul, solid collagen fasciae, R/L mirroring fix, M2 iPad 60 fps perf |
| `v1.0.0` | 2026-12-09 | `4dcb680` | Initial whole-body framework migrated from `sonopelvis-v2` (`v2.6.0`) |

## 6. Ready-to-Copy New-Chat Continuation Prompts

### Prompt A — Central Orchestrator Continuation
```text
Act as the Central Orchestrator for sgeoffreycctang/sonobody (`v6.2.0` live on `gh-pages` + `V62-HL` click-on-label highlight on `main`).
1. This project auto-mounts sonobody on `main` via env-setup.sh; quickly verify `git status -sb`.
2. Read ONLY `AGENTS.md`, `PROJECT_LOG.md`, and (for 3D/pipeline work) `docs/SONO_3D_MODEL_ARCHITECTURE.md` first (do NOT load CHANGELOG.md, pipeline/*.json, or >100 KB monoliths into context). Use the `sonobody-orchestrator` skill and delegate deep reads/edits/tests to subagents.
3. Follow APPROVED `ARCH-3D` (`v6.0.0` Waves A–D adult male baseline: `3,049` pod [`215` open 2-manifold `ACOUSTIC_SHEET`s] + `12` shell [`shell_kidneys`] = **`3,061` meshes**, `65.06 MB` raw / `45.69 MB` gz-6, `7,184` audited / `132/132` NC blocked / `0` leaks, `2,549` masterIds, `ta2Id 86.7%`, `964` curves, `7/7` seams, `286/286` precision, `Mean EMD = 11.11`, `0.0` B-mode leak, `R01 changed_floats=0/81920`, `76/76` bilateral, `15` Diag Views) + `v6.1.0` tracking overhaul (`L1–L6/A1–A3/A5`, `WebXR VIO 6-DoF`, `depthSensing: "unavailable"`) + `v6.2.0` efficiency/physics/LAN overhaul live on `gh-pages` @ `dd148bc` + `V62-HL` interactive click-on-label 3D X-ray + 2D `#hud` structure highlighting on `main` (`90/90` unit, `verify_label_highlight` 5/5 with `0.0` B-mode leak, `verify_mobile_layout` PASS, `dist/sonobody.html` = `63.62 MB` SI, `31`-file manifest / `22` precached) & `ARCH-IPAD` (full-fidelity binary 3D streaming + `HostPlatformBridge` for Native iPad App). Run `python3 scripts/fetch_startup_blend.py` when `Startup.blend` (`SonoBody_3D_Sources` on Drive) is needed and `node scripts/unpack_shipped_raw_cache.mjs` to seed `.cache/*_raw.glb`.
4. Summarize the active state in 5 lines, then execute: <INSERT GOAL / e.g. deploy `v6.2.1` / `v6.3.0` to `gh-pages`, `VAL-HW` physical device bench validation, `v6.3+` female pod variant (`V63-FEM`), Native iPadOS Swift/WKWebView `HostPlatformBridge` shell (`ARCH-IPAD`), or `VAL-CL` clinician review>.
5. Update `PROJECT_LOG.md`, commit and push verified `main` changes to GitHub (`git push origin main`; never force-push or touch `gh-pages` unless deploying), and end your response with the updated Copy-Paste Continuation Prompt.
```

### Prompt B — Scoped Worker Chat (Isolated Feature / Brief)
```text
Work as a scoped implementation worker on sgeoffreycctang/sonobody (`v6.2.0` + `V62-HL` on `main`).
1. Confirm `git branch --show-current` is `main` (never edit `gh-pages`).
2. Read `AGENTS.md`, `PROJECT_LOG.md` (Sections 1–2 only), `docs/SONO_3D_MODEL_ARCHITECTURE.md` (if touching 3D geometry/LabelMap/pipeline), and `<PATH_TO_BRIEF_OR_FILES>`.
3. Align with APPROVED `ARCH-3D` + `ARCH-IPAD` (4 ultrasound-native primitives + Multi-Pod `4,096`-ID `LabelMap` + unified lossless Z-Anatomy extractor with `-ke` + IEEE-754 f32 `-vp 16` parity + PN-Hermite curved bones + draped open 2-manifold `ACOUSTIC_SHEET`s + full-fidelity streamed GLBs + `HostPlatformBridge`; stage `Startup.blend` via `python3 scripts/fetch_startup_blend.py` and `.cache/*_raw.glb` via `node scripts/unpack_shipped_raw_cache.mjs`; preserve `0` NC leaks, `R01` immutability, `0.0` B-mode highlight leak, and honest `WebXR VIO 6-DoF` disclosure).
4. Implement ONLY the requested scope: <TASK>. Run targeted tests via `sonobody-qa-verify` skill.
5. Commit and push verified `main` commits to `origin/main` (unless instructed otherwise; never force-push or touch `gh-pages`), and report exact commit SHAs, commands, pass/fail results, and files touched so the Central Orchestrator can log and integrate them.
```

## 7. Chronological Session & Decision Log

### 2026-12-26 — Session 016: Interactive Click-on-Label 3D+2D Structure Highlighting (`V62-HL`, `main`)
- **Feature & Architecture:** Created `src/rendering/structureHighlight.ts` (`hitTestRenderedLabelBox`, `resolveHighlightedStructureIds` for nested lumen ↔ `parentOrganId`, `psoas_tendon` fallback, mirrored-pod `_l`/`_r` safety without asymmetric leakage, and `StructureHighlightController` with per-mesh cloned `MeshPhysicalMaterial` preserving `onBeforeCompile`/`customProgramCacheKey`/`clippingPlanes`/`userData.uniforms` + parent-attached X-ray glow silhouette `depthTest:false`, `opacity:0.34`, no-op `raycast`). Added `#structIdOverlay3d` (`#structIdBeacon3d`, top-left `#structIdCard3d`, `#structIdClearBtn`) in `index.html` & `src/style.css` (desktop `top:96px`, mobile `top:38px`, tall-portrait `top:66px`, zero overlap with `#layers`, `body.studio` hidden). Wired `#viewUS` click/tap hit-testing (mouse + touch), `#hud` targeted contour/fill + bold active pill/reticle/dimmed siblings (even with `Contours` off), symmetrical Orbit 3D tap (clip-plane aware), hidden-layer temporary reveal/restore, Exam/Clean guards, `Escape` clear, hover cursor/tooltip refresh, `OrbitControls` tap-capture `stopPropagation` on `#structIdCard3d`/`#structIdClearBtn`, and `window.__SP_APP.{selectStructure,getSelectedStructureId,getRenderedLabelBoxes}`.
- **Verification:** `90/90` unit tests PASS (incl. `tests/anatomy/structure_highlight.test.mjs`, `R01 changed_floats=0/81920`). Full build chain PASS (`dist/sonobody.html` = `63.62 MB` SI `< 85 MB`, `31` files). `verify_label_highlight.py` 5/5 PASS (`isb` `bp_c5` `view3d=0.4611%` / `1,900 px` X-ray, `pelvis_bladder` `urinary_bladder` `view3d=35.9886%` / `274,250 px`, **`viewUS_bmode maxAbsDiff=0`**, hidden-layer `Revealed in 3D` + `Escape`, Exam guard `0` boxes, mobile `390×844` 50/50 `384/384` + `#structIdClearBtn` clear, `0` errors). `verify_mobile_layout.py` PASS (`0` errors). Archived Session 006 → `docs/SESSION_ARCHIVE.md`.

### 2026-12-26 — Session 015: `v6.2.0` Efficiency, Physics/Rendering Artefact & Offline LAN Overhaul Release
- **Feature Commit (`a07fe4a`):** Single-pass deformation, arterial pulse fix, nested lumen/neck-step & `body_shell` AO fixes, `KHR_mesh_quantization` unpacked branch emphasis (`0.0` B-mode leak), `SkinTriangleGrid` stride-4 unpacked spatial grid (`145.2×` faster), radix-16 `BLOCK_PREFIX_FS` (`15×`, `max_diff=1.78e-14`), LRU pod eviction (`3/4`) + lazy `basePositions`, `LabelMap` `cam.far=1.20` + `filterActive`, left-side `_l` variant mirroring, `projectTwoPointLapLandmarks` fixed-laterality mirroring, `serve_https.py` bidirectional `/api/host_cmd` → `/api/imu` drain + uppercase room norm, companion user-gesture/visibility resets, `-27.63 MB` tracked / `-664 MB` disk cleanup (`public/models/*.json` `-8.72 MB` compact + `presets_manifest.json` `-0.14 MB`, `pose_landmarker_lite.task` `-5.78 MB`, legacy zips/forks/`n8ao`).
- **Release, Verification & Deploy:** `87/87` unit tests PASS (`R01 changed_floats=0/81920`), `CACHE_PREFIX='sonobody-cache-v5-'` preserved (`FALLBACK_VERSION='6.2.0'`), `verify_mobile_layout.py` (`v6.2.0`, `0` errors), `verify_phone_companion.py` (`3/3`), post-stamp `verify_v4_e2e.py --stage part3` PASS (`sw_status={verified:true, missing:[], version:'6.2.0'}`, `offline_reload_preset:'isb'`, `standalone_size_mb:60.662`, `8` pods, `errors:[]`), fresh `v62_pelvis_bladder_clean.png` (`792,985 B`, `v6.2.0` badge). Release prep **`5c47544`**, clean manifest **`cd2c7ce`** (`manifestRevision=a88bfcf081d1`, `gitCommit=5c47544`, `gitDirty: false`, `distBuilt: true`, `31` files / `22` precached; `dist/sonobody.html` = `63,608,758 B` / `63.61 MB` SI / `60.662 MiB`; `sonobody_phone_probe.html` = `374,624 B` / `365.8 KiB`), annotated tag **`v6.2.0` (`527d715` → `cd2c7ce`)**, deployed **`gh-pages` @ `dd148bc`** (Pages built `2026-12-26T10:33:00Z`, live manifest `6.2.0` + HTTP 200 verified). Archived Session 005 → `docs/SESSION_ARCHIVE.md`.
- **Rollback:** `git checkout v6.1.0` (`034d1e2` / tag `42f3a92` / `gh-pages` @ `246c0dd`).

### 2026-12-26 — Session 014: `v6.1.0` Webcam & `WebXR VIO 6-DoF` Lateral Tracking Overhaul Release
- **Tracking Feature Commit (`72e4ea2`, [`docs/briefs/BRIEF_TRACKING_V61_LATERAL_6DOF.md`](docs/briefs/BRIEF_TRACKING_V61_LATERAL_6DOF.md)):** Fixed 10 root causes (`L1–L6`, `A1–A3`, `A5`) — `4.5 s` close-skin `emulatedPosition` coasting, 7-region `unwrapRegionalLateralProjection` & `isHandCandidateInRegionWorkspace`, quaternion-decoupled `computeDecoupledImuBeamAzimuthRad`, relaxed/mirrored ArUco + `±2 px` subpixel refinement + `estimateObliqueMarkerTip3D`, midline-aware `computeRegionalXrCore`, posture-invariant `computePostureInvariantXrToModel`, paired epoch/perf `ping`/`pong` clocks, `SequenceDeduplicator(32)`, isotropic `1280×720` worker canvas, `0.72×` budget hysteresis. Zero `"ToF"` mislabels; `depthSensing: "unavailable"` unless genuine `XRDepthInformation` arrives.
- **Verification & Deploy:** `72/72` unit (`11/11` `lateral_and_6dof_v61`), `6/6` asymmetry, `3,049` meshes, `3/3` companion, `verify_mobile_layout` (`v6.1.0`), `verify_v4_e2e` (`part1a`/`part2b`/`part3` + post-stamp `part3`). Release prep **`1400384`**, clean manifest **`034d1e2`** (`manifestRevision=45c120df7e32`, `33` files; `dist/sonobody.html` = `63,879,623 B`), annotated tag **`v6.1.0` (`42f3a92` → `034d1e2`)**, deployed **`gh-pages` @ `246c0dd`**. Archived Session 004 → `docs/SESSION_ARCHIVE.md`.
- **Rollback:** `git checkout v6.0.0` (`01452f1` / tag `3c387a1` / `gh-pages` @ `e1f18e9`).

### 2026-12-25 — Session 013: `v6.0.0` Waves A–D Release, Full Playwright QA, Tag & GitHub Pages Deploy
- **Anatomy Baseline (`853e06b`, `10/10` deterministic gates PASS):** Completed Waves A–D head-to-toe **adult male** 3D anatomical precision (`3,049` pod + `12` `body_shell` incl. clean-room VH `shell_kidneys` = **`3,061` meshes**, `64.09 MB` raw / `44.70 MB` gz, `600` Wave A/B delta objects, `132/132` NC blocked, **`0` leaks**; clean-room ear/`CN VIII` + `20` VH renal pod meshes; `2,549` masterIds / `440` shared; `ta2Id 2,644/3,049 [86.7%]`; `anatomical_graph_v4.json 4.2.0`; `neurovascular_curves_v5.json` `964` structures / `2,158` splines; `7/7` seams; `verify_anatomical_precision.py v2.0.0` `286/286`).
- **Release & Deploy:** Clean manifest stamp **`01452f1`** (`rev=1d9075dd0736`, `gitDirty: false`, `distBuilt: true`, `33` files; `dist/sonobody.html` = `63.86 MB` SI / `60.904 MiB`), annotated tag **`v6.0.0` (`3c387a1`)**, deployed **`gh-pages` @ `e1f18e9`**.
- **Rollback:** `git checkout v5.7.0` (`ac04838` / `gh-pages` @ `b8a53fa`).

### 2026-12-25 — Session 012: `v5.7.0` Release Packaging, Verification, Tagging & GitHub Pages Deploy
- **Release & Verification:** Bumped `5.6.0 → 5.7.0`; `test:unit` `61/61`, `verify_mobile_layout`, `verify_phone_companion` `3/3`, `verify_v4_e2e --stage part3`. Commits `ec32ee6` → **`ac04838`** (tag **`v5.7.0`**, `cb2cd64`); deployed **`gh-pages` @ `b8a53fa`**.
- **Rollback:** `git checkout v5.6.0`.

### 2026-12-24 — Session 011: Maximal-Fidelity 3-Stage Rollout (`5.9` → `5.7` → `5.8`) Verified on `main`
- **Scope:** Executed [`docs/briefs/BRIEF_FIDELITY_V57_V59.md`](docs/briefs/BRIEF_FIDELITY_V57_V59.md): `2,684` pod + `11` shell = `2,695` meshes, `258/258` precision, `Mean EMD 19.81 → 11.09 (+44.0%)`, `sagitta = 0.1033 mm`, `eq0 = 0.0%` 6/6, 4-way LUT. Archived Session 001 → `docs/SESSION_ARCHIVE.md`.

### 2026-12-24 — Session 010: Fidelity & Anatomical-Precision Review → `v5.7–v5.9` Plan
- **Review & Decision:** Diagnosed 5 root causes of sim-vs-real gap; adopted [`docs/briefs/BRIEF_FIDELITY_V57_V59.md`](docs/briefs/BRIEF_FIDELITY_V57_V59.md).

### 2026-12-24 — Session 009: `v5.6.0` Whole-Body High-Fidelity 7-Pod + `body_shell` Upgrade, 182 Draped Fascial Sheets & `7/7` Seams
- **Scope & Release:** Unified lossless extraction + PN-Hermite bones + `182` draped `ACOUSTIC_SHEET`s + `+33` Phase 3 IDs + 7th seam `thorax_abd ↔ hip`. Tagged **`v5.6.0` @ `cc0b6a1`**; deployed **`gh-pages` @ `7269596`**.

### 2026-12-23 — Session 008: `v5.5.3` Deeper Cervical Strap Muscles, Conformal Pretracheal Fascia & Whole-Body Restoration
- **Scope & Release:** Carved `thyroid_gland` posterior to straps, conformal `pretracheal_fascia`, 3-belly `longus_colli`, `stellate_ganglion`/`symp_trunk`, `+61` structs (`2,588` meshes). Tagged **`v5.5.3` @ `9d5cfd0`**; deployed **`gh-pages` @ `8736235`**.

### 2026-12-23 — Session 007: `v5.5.2` Cervical Curved-Line Sheet Artefact Fix (Geometry + Shader Physics)
- **Root Cause & Release:** Conformal draped `ACOUSTIC_SHEET`s + 4 sheet shader fixes (`pow(cosS,3.8)`). Tagged **`v5.5.2` @ `498b715`**; deployed **`gh-pages` @ `5b25683`**.
