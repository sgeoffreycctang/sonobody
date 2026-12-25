# SonoBody — Central Orchestrator Project Log

> **Read First:** Every new Antigravity chat should read `AGENTS.md` + this file (`PROJECT_LOG.md`) ONLY on Turn 1. Keep total startup context `< 15 KB`. Do NOT read `CHANGELOG.md` (`59+ KB`), `pipeline/*.json` (`0.6–12.5 MB`), or full `>100 KB` monoliths into the main orchestrator context.

## 1. Control-Plane Snapshot & Rules

- **Active Release Candidate:** **`v6.0.0`** (`2026-12-25`, working tree pending Playwright QA + release commit/tag/`gh-pages` deploy — built on anatomy commit **`853e06b`**; *prior live release: `v5.7.0` @ `ac04838` / `gh-pages` @ `b8a53fa`*)
- **Live Endpoints (`v5.7.0` currently deployed; `v6.0.0` built locally):**
  - Web PWA: https://sgeoffreycctang.github.io/sonobody/
  - Standalone Offline HTML: `dist/sonobody.html` **`63,862,862 B` (`63.86 MB` SI / `60.904 MiB`, `< 85 MB` budget)**
  - Phone Companion: `public/sonobody_phone_probe.html` **`368,372 B` (`368.4 KB` / `359.7 KiB`)**
- **Scale & Verification Baseline (`main` `v6.0.0` adult male baseline @ `853e06b` + Milestone 4 build):** `7` regional pods (`3,049` structures: `2,827` closed solid non-skin + `215` open 2-manifold `acoustic_sheet` + `7` skin) + `12` `body_shell` (incl. clean-room VH `shell_kidneys`) = **`3,061` shipped meshes** (`64.09 MB` raw / `44.70 MB` gz; `0` female reproductive organs — female pelvic/breast variant planned `v6.1+`), `7,184` audited `Startup.blend` objects (`600` Wave A/B delta, `132/132` NC blocked, **`0` leaks**), `2,549` unique `masterId`s (`440` shared), `ta2Id` **`2,644/3,049 (86.7%)`**, `anatomical_graph_v4.json` (`4.2.0`: `3,049` nodes / `167` edges / `305` `groupHierarchy`), `964` curves (`2,158` splines), `38` bilateral presets (`76/76` R+L), `15` Diagnostic Views, `7/7` seams (`BP max gap=0.097 mm` / validator `0.122 mm`), **`286/286`** `verify_anatomical_precision.py` (`v2.0.0`), **`10/10` deterministic gates PASS**, `R01 changed_floats=0/81920`, `33`-file manifest (rev `1d9075dd0736`, `gitDirty: true` pre-commit).
- **Log Rollover Cap:** Keep `PROJECT_LOG.md` under **`250` lines (`~12 KB`)**. Retain only the **10 most recent** session entries below; move older entries to `docs/SESSION_ARCHIVE.md`.

## 2. Non-Negotiable Project Invariants (Must Never Regress)

1. **Education-Only & Honest Capability Disclosure:** SonoBody is a synthetic educational atlas, not patient imaging. Label WebXR `local` sessions strictly as `WebXR VIO 6-DoF` and report `depthSensing: "unavailable"` unless a genuine `XRDepthInformation` frame is received. Never label VIO as `"ToF"`. Never fabricate clinical or real-device mm accuracy.
2. **Browser User-Gesture Rule:** Camera, motion (`DeviceOrientationEvent.requestPermission()`), and WebXR sessions require an explicit user tap. Onboarding guides taps; never attempt silent auto-start.
3. **Licensing & Clean-Room Gate:** Keep **`0` `CC-BY-NC` Z-Anatomy assets** (`132/132` blocked: `Kidney*`, `Renal pelvis*`, `Inner Ear*`; preserve the `20` clean-room NLM VH Female renal pod meshes + `body_shell:shell_kidneys` and `22` clean-room bilateral ear/`CN VIII` meshes). Preserve `CC BY-SA 4.0`, `CC BY-SA 3.0`, `CC BY 4.0`, Public Domain (NLM VH), and Apache-2.0 (MediaPipe `.task`) attributions in `docs/RIGHTS_REGISTER.md`.
4. **Core Physics, Geometry & Runtime Gates:** `R01` frozen FNV-1a tissue tables (`changed_floats = 0/81920`, async load fencing), `0` non-skin open/non-manifold/degenerate edges (`check_topology.py --all`, `npm run test:meshes`, IEEE-754 f32 `-vp 16` parity), `7/7` inter-pod seams valid (`validate_seams_and_calibres.py`), `38` presets calibrated bilaterally (`76/76`), `0` B-mode leak from 3D emphasis, and `33`-file offline SW + MediaPipe parity (`0` CDN requests).
5. **VM Test Safety:** Never run two Playwright Chromium instances concurrently. Keep every command `< 600 s`; kill stray `headless_shell` processes between stages. Use `/home/antigravity/.venv-sp/bin/python` for geometry scripts and `python3` for Playwright. Never stage `.cache/` or `tmp_*`.

## 3. Architecture & Subsystem Ownership Map

| Subsystem | Key Files | Notes / Context Hazard |
| :--- | :--- | :--- |
| Core Contracts & State | `src/core/` (`coordinateFrames.ts`, `simulationState.ts`, `contracts.ts`, `hostBridge.ts`, `capabilities.ts`, `profiler.ts`) | 13 named frames; `det = -1` reflection separate from `SO(3)`; `HostPlatformBridge` for Native iPad App |
| 7-Pod Anatomy & Curves | `src/anatomy/`, `src/anatomy.ts`, `src/regions.ts`, `public/models/`, `pipeline/` (`unified_schema.py`, `extract_unified.py`, `lossless_geometry.py`, `emit_primitives.py`, `mesh_repair.py`) | Do NOT dump `pipeline/*.json` (`0.6–12.5 MB`) into context; `-ke` preserves GLB `extras`; IEEE-754 f32 `-vp 16` parity |
| WebGL2 Ultrasound Physics | `src/usSim.ts` (**`110 KB`**), `src/labelmap.ts`, `src/display.ts`, `src/tissues.ts`, `src/ultrasound/` | Monolith: `usSim.ts`; `4,096`-ID `1024×20` `R01` table, `sheetLabel` MRT pass, GPU `ANALYTIC_TUBE_FIELD`, explicit `vesselKind` |
| Multimodal CV & Tracking | `src/bodyScan.ts` (**`132 KB`**), `src/aruco.ts`, `src/poseWorker.ts`, `src/tracking/`, `public/mediapipe/` | Monolith: `bodyScan.ts`; Apache-2.0 Face (3.76 MB) + Hand (7.82 MB) bundled offline |
| Phone Companion & Protocol v2 | `src/phoneProbe.ts` (**`174 KB`**), `src/companion/` (`onboarding.ts`, `protocol.ts`), `scripts/build_phone_companion.py` (**`141 KB`**), `serve_https.py` | Largest monoliths (`phoneProbe.ts`, `build_phone_companion.py`); Protocol v2 `S0→S7` FSM |
| Biomechanics & Contact | `src/biomechanics/` (`contactSolver.ts`, `deformationField.ts`, `materialProperties.ts`, `physiologicalMotion.ts`) | `C²` elastic deformation, rigid-bone mask, `detJ > 0.25`, geometric `indentMm` |
| Education, Presets & UI | `src/education/` (`presets_manifest.json`, `diagnosticViews.ts`, `guidedSweeps.ts`, `refOverlay.ts`), `src/probe.ts`, `src/rendering/`, `src/main.ts` (**`165+ KB`**), `index.html`, `src/style.css` | Monolith: `main.ts`; mobile 50/50 split + transform-hidden drawer + overlays toggle; 38-preset manifest |
| Packaging, PWA & QA Gates | `public/sw.js`, `scripts/generate_asset_manifest.py`, `scripts/build_standalone.py`, `scripts/unpack_shipped_raw_cache.mjs`, `scripts/verify_us_quality.py`, `tests/` | Build order: `companion → build → manifest → standalone` |

## 4. Strategic Goals, Active Backlog & Audit Findings

| Priority | ID | Item & Details | Status |
| :---: | :---: | :--- | :--- |
| `P0` | `V6-WAVES` | **Waves A–D Head-to-Toe Adult Male 3D Anatomical Precision (`v6.0.0`, commit `853e06b`):** `3,049` pod + `12` shell (`shell_kidneys`) = `3,061` meshes (`600` Wave A/B delta, `64.09 MB` raw / `44.70 MB` gz), `2,549` master IDs (`440` shared), `ta2Id 2,644/3,049 (86.7%)`, `964` curves, `286/286` precision `v2.0.0`, `10/10` deterministic gates PASS. Milestone 4 docs + version bump + ordered build + `61/61` unit tests complete locally. | Built — QA/Tag/Deploy Next |
| `P0` | `ARCH-3D` | **Sono-First Multi-Primitive 3D Model Architecture** ([`docs/SONO_3D_MODEL_ARCHITECTURE.md`](docs/SONO_3D_MODEL_ARCHITECTURE.md)): Phase 1–3 whole-body lossless 4-primitive pipeline + `215` draped `ACOUSTIC_SHEET`s + `7/7` seams SHIPPED. | **Complete (`v6.0.0`)** |
| `P0` | `ARCH-IPAD` | **Full-Fidelity Binary 3D Streaming & Native iPad App North-Star**: `HostPlatformBridge` shipped; streams `3,061`-mesh 7-pod GLBs (`64.09 MB` raw / `44.70 MB` gz, max pod `11.94 MB`). Swift/`WKWebView` shell next (macOS/Xcode required). | Ready for Swift/`WKWebView` shell |
| `P1` | `V61-FEM` | **Female Pod Variant (`v6.1+`):** Planned female pelvic reproductive organs & breast parenchyma (not in `v6.0.0` adult male baseline; documented in `docs/KNOWN_LIMITATIONS.md`). | Planned (`v6.1+`) |
| `P0` | `FID-REF` / `FID-US` / `ANAT-SMALL` | **Stage 1–3 Fidelity & Reference Harness** ([`docs/briefs/BRIEF_FIDELITY_V57_V59.md`](docs/briefs/BRIEF_FIDELITY_V57_V59.md)): `Mean EMD 19.81 → 11.09 (-44.02%)`, `eq0 = 0.0%` 6/6, `sagitta = 0.1033 mm`, microanatomy/PSF/artefacts, 4-way LUT (`pwr=1.88/scw=0.08/base=0.028`). | Shipped (`v5.7.0`) |
| `P0` | `SRC-DRIVE` / `ORCH-1` / `ORCH-2` | Pre-2027 Z-Anatomy `Startup.blend` (`306.84 MB`, SHA-256 `9f08a17...`) on Drive `SonoBody_3D_Sources` (`fetch_startup_blend.py`), single-repo `sonobody` workspace, `env-setup.sh`. | Done (`2026-12-22`) |
| `P1` | `VAL-HW` | Real-device bench validation (`docs/V5_4_TRACKING_COMPANION_BRIEF.md` §6): Android Chrome ARCore 6-DoF, iOS Safari Showcase IMU, M2 iPad 60 fps thermal, mobile 50/50 split touch check. | Pending hardware |
| `P1` | `VAL-CL` | Blinded clinician validation (`docs/CLINICAL_VALIDATION.md`): regional anaesthetist review of 38 bilateral presets (`76` views) + 15 Diagnostic Views. | Pending clinician |
| `P2` | `DOC-SYNC` | Refreshed 7 lagging docs (`ANATOMICAL_REFERENCE`, `ANATOMICAL_VALIDATION`, `BILATERAL_COVERAGE_MATRIX`, `VISIBLE_HUMAN_CROSSCHECK`, `SOURCE_TO_RUNTIME_GEOMETRY`, `KNOWN_LIMITATIONS`, `RIGHTS_REGISTER`) + `README`, `CHANGELOG`, `PROJECT_LOG` to `v6.0.0` (verified `SOURCE_TO_PRODUCTION_AUDIT.md` already at `v6.0.0` / `3,061`). | Done (`2026-12-25`) |
| `P2` | `MOD-REF` | Incrementally decompose `>100 KB` monoliths (`phoneProbe.ts`, `main.ts`, `build_phone_companion.py`, `bodyScan.ts`, `usSim.ts`) only when touched by active feature work. | Backlog |

## 5. Condensed Release History (`v1.0.0` → `v6.0.0`)

*(Full notes live in `CHANGELOG.md` — read selectively only when auditing a past release.)*

| Version | Tag Date | Commit | Milestone Summary |
| :--- | :---: | :---: | :--- |
| `v6.0.0` *(RC)* | 2026-12-25 | `853e06b` *(untagged)* | Waves A–D adult male precision: `3,049` pod (`215` sheets) + `12` shell (`shell_kidneys`) = `3,061` meshes (`64.09 MB` raw / `44.70 MB` gz), `600` delta objs, `2,549` masterIds (`440` shared), `ta2Id 86.7%`, `964` curves, `286/286` precision `v2.0.0`, clean-room ear/`CN VIII` + VH kidneys, IEEE-754 f32 `-vp 16` parity, `10/10` deterministic gates PASS |
| `v5.7.0` | 2026-12-25 | `ac04838` | Maximal-fidelity 3-stage rollout (`5.9→5.7→5.8`): `2,684` pod (`200` sheets) + `11` shell = `2,695` meshes (`68.21 MB` raw / `47.82 MB` gz), `258/258` precision, `860` curves, `15` Diag Views, `Mean EMD 19.81 → 11.09 (-44.02%)`, `eq0 = 0.0%` 6/6, `sagitta = 0.1033 mm` |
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
Act as the Central Orchestrator for sgeoffreycctang/sonobody (`v6.0.0`).
1. This project auto-mounts sonobody on `main` via env-setup.sh; quickly verify `git status -sb`.
2. Read ONLY `AGENTS.md`, `PROJECT_LOG.md`, and (for 3D/pipeline work) `docs/SONO_3D_MODEL_ARCHITECTURE.md` first (do NOT load CHANGELOG.md, pipeline/*.json, or >100 KB monoliths into context). Use the `sonobody-orchestrator` skill and delegate deep reads/edits/tests to subagents.
3. Follow APPROVED `ARCH-3D` (`v6.0.0` Waves A–D adult male baseline @ `853e06b` + Milestone 4 docs/version bump/build ready in tree; live `gh-pages` remains `v5.7.0` @ `b8a53fa` until release deploy: `3,049` pod [`215` open 2-manifold `ACOUSTIC_SHEET`s] + `12` shell [`shell_kidneys`] = **`3,061` meshes**, `64.09 MB` raw / `44.70 MB` gz, `dist/sonobody.html` = `63.86 MB` SI / `60.904 MiB`, `7,184` audited / `600` delta / `132/132` NC blocked / `0` leaks, `2,549` masterIds [`440` shared], `ta2Id 2,644/3,049 [86.7%]`, `964` curves, `7/7` seams [`BP max gap=0.097 mm`], `286/286` `verify_anatomical_precision.py v2.0.0`, `10/10` deterministic gates PASS, `R01 changed_floats=0/81920`, `76/76` bilateral, `15` Diag Views; female pelvic/breast organs planned `v6.1+`) & `ARCH-IPAD` (full-fidelity binary 3D streaming + `HostPlatformBridge` for Native iPad App). Run `python3 scripts/fetch_startup_blend.py` when `Startup.blend` (`SonoBody_3D_Sources` on Drive) is needed and `node scripts/unpack_shipped_raw_cache.mjs` to seed `.cache/*_raw.glb`.
4. Summarize the active state in 5 lines, then execute: <INSERT GOAL / e.g. `v6.0.0` Playwright QA + clean manifest + tag + `gh-pages` deploy via `sonobody-release-deploy`, `v6.1+` female pod variant (`V61-FEM`), Native iPadOS Swift/WKWebView `HostPlatformBridge` shell (`ARCH-IPAD`), `VAL-HW` bench test, or `VAL-CL` clinician review>.
5. Update `PROJECT_LOG.md`, commit and push verified `main` changes to GitHub (`git push origin main`; never force-push or touch `gh-pages` unless deploying), and end your response with the updated Copy-Paste Continuation Prompt.
```

### Prompt B — Scoped Worker Chat (Isolated Feature / Brief)
```text
Work as a scoped implementation worker on sgeoffreycctang/sonobody (`v6.0.0`).
1. Confirm `git branch --show-current` is `main` (never edit `gh-pages`).
2. Read `AGENTS.md`, `PROJECT_LOG.md` (Sections 1–2 only), `docs/SONO_3D_MODEL_ARCHITECTURE.md` (if touching 3D geometry/LabelMap/pipeline), and `<PATH_TO_BRIEF_OR_FILES>`.
3. Align with APPROVED `ARCH-3D` + `ARCH-IPAD` (4 ultrasound-native primitives + Multi-Pod `4,096`-ID `LabelMap` + unified lossless Z-Anatomy extractor with `-ke` + IEEE-754 f32 `-vp 16` parity + PN-Hermite curved bones + draped open 2-manifold `ACOUSTIC_SHEET`s + full-fidelity streamed GLBs + `HostPlatformBridge`; stage `Startup.blend` via `python3 scripts/fetch_startup_blend.py` and `.cache/*_raw.glb` via `node scripts/unpack_shipped_raw_cache.mjs`; preserve `0` NC leaks and `R01` immutability).
4. Implement ONLY the requested scope: <TASK>. Run targeted tests via `sonobody-qa-verify` skill.
5. Commit and push verified `main` commits to `origin/main` (unless instructed otherwise; never force-push or touch `gh-pages`), and report exact commit SHAs, commands, pass/fail results, and files touched so the Central Orchestrator can log and integrate them.
```

## 7. Chronological Session & Decision Log

### 2026-12-25 — Session 013: `v6.0.0` Waves A–D Docs Refresh, Version Bump & Ordered Build (Milestone 4)
- **Anatomy Baseline (`853e06b`, `10/10` deterministic gates PASS):** Completed Waves A–D head-to-toe **adult male** 3D anatomical precision (`3,049` pod + `12` `body_shell` incl. clean-room VH `shell_kidneys` = **`3,061` meshes**, `64.09 MB` raw / `44.70 MB` gz, `600` Wave A/B delta objects, `132/132` NC blocked, **`0` leaks**; clean-room ear/`CN VIII` + `20` VH renal pod meshes; `2,549` masterIds / `440` shared; `ta2Id 2,644/3,049 [86.7%]`; `anatomical_graph_v4.json 4.2.0` `3,049` nodes / `167` edges / `305` `groupHierarchy`; `neurovascular_curves_v5.json` `964` structures / `2,158` splines; `7/7` seams; `verify_anatomical_precision.py v2.0.0` `286/286`). Fixed `MODEL.SOLID_VISCUS`/`CARTILAGE` typos in `src/anatomy/tissueProperties.ts` and IEEE-754 f32 `-vp 16` half-up parity in `pipeline/mesh_repair.py` (`peritoneum` slivers eliminated).
- **Milestone 4 Scope (uncommitted in working tree):** Refreshed 7 lagging docs (`ANATOMICAL_REFERENCE`, `ANATOMICAL_VALIDATION`, `BILATERAL_COVERAGE_MATRIX` [`302/389` `.r` keywords], `VISIBLE_HUMAN_CROSSCHECK`, `SOURCE_TO_RUNTIME_GEOMETRY`, `KNOWN_LIMITATIONS` [adult male baseline + `v6.1+` female pod variant], `RIGHTS_REGISTER` [`132/132` NC blocked, clean-room ear/`CN VIII` & VH kidneys incl. `shell_kidneys`]); confirmed `SOURCE_TO_PRODUCTION_AUDIT.md` already at `v6.0.0` / `3,061`. Bumped `5.7.0 → 6.0.0` across `package.json`, `index.html`, `src/main.ts`, `src/phoneProbe.ts`, `public/sw.js` (`FALLBACK_VERSION`; kept `CACHE_PREFIX = 'sonobody-cache-v5-'` per `companion_security.test.mjs`), `scripts/generate_asset_manifest.py`, `scripts/build_phone_companion.py`, `tests/integration/verify_mobile_layout.py`, `README.md`, `CHANGELOG.md`, and `PROJECT_LOG.md`; archived Session 003 → `docs/SESSION_ARCHIVE.md` (10-session cap: 004–013).
- **Build & Unit Verification:** Ordered build chain clean (`dist/sonobody.html` = `63,862,862 B` / `63.86 MB` SI / `60.904 MiB`, `public/sonobody_phone_probe.html` = `368,372 B`, manifest `6.0.0` rev `1d9075dd0736`, `33` files, `gitDirty: true` pre-commit); `npm run test:unit` **`61/61` PASS** (`R01 changed_floats=0/81920`); `rg` stale `5.7.0` check `0` matches.
- **Next Actions:** Run staged `v6.0.0` Playwright QA (`verify_mobile_layout`, `verify_phone_companion`, `verify_us_quality`, `verify_v4_e2e`), regenerate clean `asset_manifest.json` (`gitDirty: false`), commit/tag `v6.0.0` on `main`, and deploy `gh-pages`.

### 2026-12-25 — Session 012: `v5.7.0` Release Packaging, Verification, Tagging & GitHub Pages Deploy
- **Scope:** Bumped `5.6.0 → 5.7.0` across runtime, companion, SW, manifest generator, `verify_mobile_layout.py`, `README.md`, `CHANGELOG.md`, `docs/briefs/BRIEF_FIDELITY_V57_V59.md`, and `PROJECT_LOG.md`; archived Session 002 → `docs/SESSION_ARCHIVE.md` (10-session cap).
- **Release & Verification:** Ordered build chain clean (`dist/sonobody.html` = `67,863,196 B` / `67.86 MB` SI / `64.719 MiB < 85.0 MB`, `sonobody_phone_probe.html` = `368,372 B` / `359.7 KiB`, manifest rev `538566004963`, `33` files, `gitDirty: false`). Pre-tag gates ALL PASS (`0` errors): `test:unit` `61/61`, `verify_mobile_layout.py` (`versionBadge: "v5.7.0"`, `390×844` / `980×2040` / `1440×860`), `verify_phone_companion.py` `3/3` (`0` CDN), `verify_v4_e2e.py --stage part3` (`sw_status={verified:true, missing:[], version:"5.7.0"}`, `8` embedded pods, `64.719 MiB`). Commits on `main`: `ec32ee6` → **`ac04838`** (tagged **`v5.7.0`**, annotated tag `cb2cd64`); deployed **`gh-pages` @ `b8a53fa`**.
- **Rollback:** `git checkout v5.6.0` (or revert release commit on `main` and redeploy `gh-pages`).

### 2026-12-24 — Session 011: Maximal-Fidelity 3-Stage Rollout (`5.9` → `5.7` → `5.8`) Verified on `main`
- **Scope:** Executed [`docs/briefs/BRIEF_FIDELITY_V57_V59.md`](docs/briefs/BRIEF_FIDELITY_V57_V59.md) (Stage 1 `e4263a9` → Stage 2 `4aa6257` → Stage 3 `uAcousticsV5`-gated) using 9 deduplicated user-supplied reference US scans in gitignored `.cache/us_reference/`.
- **Highlights:** `2,684` pod structs (`200` open 2-manifold sheets) + `11` shell = `2,695` meshes (`68.21 MB` raw / `47.82 MB` gz), Diagnostic View #15 (`neck_ijv_cca`), `verify_anatomical_precision.py 135/254 → 258/258`, `860` curves (`276` elliptical, `274` GPU `analytic_tube`), `fidelity_vs_reference.py --enforce-gates` (`Mean EMD 19.81 → 11.09 [+44.0%]`, `sagitta = 0.1033 mm`, `eq0 = 0.0%` 6/6), Voronoi fat / starry-night muscle / honeycomb nerves / textured charcoal bone shadow / K-distributed speckle / 4-way LUT (`pwr=1.88/scw=0.08/base=0.028`).
- **Verification:** `9/9` deterministic + all Playwright suites PASS (`verify_us_quality`, `pilot --browser-stage`, `verify_mobile_layout`, `verify_phone_companion`, `verify_v5_viscera_cranial`, `verify_4way_matrix`, `verify_v4_e2e`; `R01 mean_abs_diff=0.0`, `76/76` bilateral). Archived Session 001 → `docs/SESSION_ARCHIVE.md`.

### 2026-12-24 — Session 010: Fidelity & Anatomical-Precision Review → `v5.7–v5.9` Plan
- **Review & Decision:** Diagnosed 5 root causes of sim-vs-real gap (edge-length bone/sheet optimization, missing Z-Anatomy small structs, homogeneous speckle, hand-tuned echo constants, fixed PSF); adopted [`docs/briefs/BRIEF_FIDELITY_V57_V59.md`](docs/briefs/BRIEF_FIDELITY_V57_V59.md) (`FID-REF`, `FID-US`, `ANAT-SMALL`).

### 2026-12-24 — Session 009: `v5.6.0` Whole-Body High-Fidelity 7-Pod + `body_shell` Upgrade, 182 Draped Fascial Sheets & `7/7` Seams
- **Scope & Verification:** Rolled unified lossless extraction + symmetric PN-Hermite bones (`113` added `body_shell` bones, `208,523` tris) + `182` draped open 2-manifold `ACOUSTIC_SHEET`s + `+33` Phase 3 IDs (clean-room VH `renal_pyramids_r/l`, cartilage, fat pads, `tlf_ant`, `sctl`) + 7th seam `thorax_abd ↔ hip` + flipped `Iliopsoas fascia.l` fix. `13/13` deterministic + all Playwright suites PASS. Tagged **`v5.6.0` @ `cc0b6a1`**; deployed **`gh-pages` @ `7269596`**.

### 2026-12-23 — Session 008: `v5.5.3` Deeper Cervical Strap Muscles, Conformal Pretracheal Fascia & Whole-Body Restoration
- **Scope & Release:** Carved `thyroid_gland` posterior to straps (`0.0%` overlap), added conformal `pretracheal_fascia`, 3-belly `longus_colli`, `stellate_ganglion` + `symp_trunk`, restored 18 repaired + 61 added whole-body structs (`2,588` meshes). Tagged **`v5.5.3` @ `9d5cfd0`**; deployed **`gh-pages` @ `8736235`**.

### 2026-12-23 — Session 007: `v5.5.2` Cervical Curved-Line Sheet Artefact Fix (Geometry + Shader Physics)
- **Root Cause & Release:** Replaced rigid sleeve slabs with conformally draped `ACOUSTIC_SHEET`s (`carotid_sheath`, `interscalene_sheath`, `prevert_fascia`, `axillary_nv_sheath`, `120°` `arcade_of_frohse`) and fixed 4 sheet shader bugs (`pow(cosS,3.8)` directivity, fibrillar speckle, solid confinement). Tagged **`v5.5.2` @ `498b715`**; deployed **`gh-pages` @ `5b25683`**.

### 2026-12-23 — Session 006: `v5.5.1` Mobile Portrait & Android Chrome "Desktop Site" (`980×2040`) 50/50 Split Fix
- **Scope & Release:** Universal mobile/portrait split MQ, pinned 2-row header (`#topNavStrip`), `#ppHideBtn`, tall-portrait `1.85–1.95×` UI/HUD scaling. Tagged **`v5.5.1` @ `76c2570`**; deployed **`gh-pages` @ `9b1672e`**.

### 2026-12-22 — Session 005: Mobile 50/50 Split UI + `v5.5.0` Release & `gh-pages` Deploy
- **Scope & Release:** Mobile 50/50 top/bottom layout, transform-hidden collapsible drawers, `#toggleOverlaysBtn` / `#restoreOverlaysFab`, `verify_mobile_layout.py`. Tagged **`v5.5.0` @ `85428dd`**; deployed **`gh-pages` @ `4291fa8`**.

### 2026-12-22 — Session 004: VM QA Bootstrap, `ARCH-3D` Phase 1–2 Pilot, `DOC-SYNC` & 10/10 Playwright QA
- **Scope & Verification:** Bootstrapped `.venv-sp`, Blender `4.0.2`, Drive `Startup.blend` + `TA2.csv`; shipped `ARCH-3D` Phase 1 (`4,096`-ID `R01`, `hostBridge.ts`, `sheetLabel`, GPU tubes) + Phase 2 pilot (`neck_bp + upper_limb`, `0.0` FL drop, `0.1573 mm` max HD); `10/10` Playwright stages PASS (`0` NC leaks).
