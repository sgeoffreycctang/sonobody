# SonoBody v6.3.0 Performance, Packaging & Offline Integrity Report

**Overall Status:** `IMPLEMENTED — HARDWARE VALIDATION PENDING` (build, offline Service Worker, standalone bundle, deterministic unit/mesh/seam gates, and headless SwiftShader WebGL2 verification suites; physical M2 iPad / mobile GPU / thermal benchmarks pending)  
**Architecture Blueprint:** [`docs/SONO_3D_MODEL_ARCHITECTURE.md`](./SONO_3D_MODEL_ARCHITECTURE.md) (`ARCH-3D` + `ARCH-IPAD`)

---

## 1. Build Artifacts & Size Budgets (`v6.3.0`, Feature Base `12e1129`)

| Deliverable | Path | Measured Size / Details | Notes / Gate | Status |
| :--- | :--- | :--- | :--- | :---: |
| Production Web App | `dist/` (`index.html`, CSS, JS chunks) | `index.html 12.41 kB`, `index-aIYzKlUY.css 28.65 kB`, `vision_bundle-CnWbrpHF.js 153.92 kB`, `index-BMLf7ofB.js 1,838.90 kB` | Clean `tsc --noEmit && vite build` (`V62-HL` + `V62-DBG` + `V62-FID`) | `PASS` |
| Streamed Binary GLB Pods (`7` + shell) | `public/models/*.glb` (`3,049` regional + `12` shell = `3,061` meshes) | **`65,056,480 B`** raw (`65.06 MB` SI / `62.043 MiB`) / **`45,694,802 B`** gz-6 (`45.69 MB`) | `head_face 11.23 MB`, `neck_bp 11.91 MB`, `thorax_abd 11.94 MB`, `spine_pain 5.04 MB`, `hip 8.19 MB`, `lower_limb 9.14 MB`, `upper_limb 6.65 MB`, `body_shell 0.97 MB` | `PASS` |
| Whole-Body Standalone HTML | `dist/sonobody.html` | **`65,262,373 B`** (`65.26 MB` SI / `62.239 MiB`, refreshed on release stamp) | Offline `file://` snapshot (`< 85.0 MB` SI budget; `glb_gz=45.54 MB`, `curves_gz=1.17 MB`, `companion_gz=0.11 MB`, `serve_py_gz=9.5 KB`) | `PASS` |
| Pre-Bake Neurovascular Curve Field | `public/models/neurovascular_curves_v5.json` | **`4,807,368 B`** (`4.81 MB` SI, `964` structs / `2,158` splines across `7` pods, schema `5.1.0`) | Compact single-line JSON; GPU `ANALYTIC_TUBE_FIELD` source (now embedded in standalone HTML) | `PASS` |
| Anatomical Graph | `public/models/anatomical_graph_v4.json` | **`1,926,378 B`** (`1.93 MB` SI, `3,049` nodes, `2,549` `masterId`s / `440` shared, `167` edges, `305` groups, schema `4.2.0`) | Compact single-line JSON; cross-pod dedupe & hierarchy | `PASS` |
| Shipped Model JSON Compaction | `public/models/*.json` | **`16,401,155 B` → `7,676,369 B`** (**`-8.72 MB`** compacted + `-0.14 MB` duplicate `presets_manifest.json` removed = **`-8.87 MB`**) | Single-line compact JSON enforced by `efficiency_and_cleanup_v62.test.mjs` | `PASS` |
| Offline MediaPipe `.task` Models | `public/mediapipe/` | **`-5.78 MB`** (`pose_landmarker_lite.task`, `5,777,746 B`, removed as unused) | Retains Apache-2.0 Face (`3.76 MB`) + Hand (`7.82 MB`) bundles offline (cache-first in SW) | `PASS` |
| Phone Probe Companion | `public/sonobody_phone_probe.html` | **`377,949 B`** (`377.9 KB` / `369.1 KiB`, refreshed on release build) | Built from shared `src/companion/protocol.ts` + `onboarding.ts` (`S0→S7` + Touch-Gimbal unlock) | `PASS` |
| Versioned PWA Asset Manifest | `public/asset_manifest.json` / `dist/asset_manifest.json` | **`31` files** (**`22` precached** = `73.22 MB`, total = `126.81 MB`) | Clean manifest stamped at release commit (`gitDirty: false`, `distBuilt: true`) | `PASS` |
| Repo Hygiene & Cleanup | Git tracked tree (`1811a9c` → `a07fe4a`) | **`-27.63 MB`** tracked (`-27,629,531 B`: `163.54 MB` → `135.91 MB`; `-664 MB` on-disk scratch/deps) | Verified zero regression across **`97/97`** unit tests & `R01` hashes | `PASS` |

---

## 2. `v6.2.0`–`v6.3.0` Runtime, Shader, Quantization & Fidelity Gains

- **`V62-DBG` Lossless Quantization, Shader & Architecture Overhaul (`4858328`):**
  - **7-pod `KHR_mesh_quantization` fix:** Scale-stripped `u0/u1/u2` restoring true baked 3D muscle fibres & sheet normals across all `3,049/3,049` quantized meshes.
  - **GLSL & WebGL2 pass hygiene:** Replaced all `pow(..., 2.0)` calls with `sq(x)`, set `rtPleura` `NL×7`, removed all `gl.getParameter` stalls, added scissor-bound per-item `LabelMap` clears + lazy `rtSheetA/B` + `O(1)` `registeredMeshes`, and pooled `structureHighlight` clones.
  - **Biomechanics, curves & tracking:** Left-side Exam `_l` remap, per-point variant `AnalyticTubeFieldPacker` + unconditional pulse + standalone `neurovascular_curves_v5.json` decode, `SkinTriangleGrid` `raycastSkinMesh`, `WeakMap` PCHIP memoization, async race guards, `cameraCalibration` `90°`/`270°` tangential signs, `SensorFusion` guards, and `S3_MOTION` Touch-Gimbal unlock.
- **`V62-FID` Clinical Sonographic Image Fidelity Overhaul (`12e1129`):**
  - Strictly monotonic `C^1` clinical grayscale LUT (`DR = 46 dB`, `0.016..0.992`, `pow(g, 1.85) * 0.54 + uS * 0.46`, `v5Gain = +10.5 dB`, `nDb = -55.5 dB`), calibrated dynamic-receive PSF (linear `hv = 3.81–4.24 → 2.67–2.92`), smooth 16-tap dithered exponential sub-cortical reverberation shadow decay (`0` step bands), 2-scale K-distribution micro-speckle (`kAlpha = 0.78/0.60/0.46`), `AXIAL_FS` reduced downshift + lateral RF phase jitter, tightened `SRI_FS` (`0.85`), and refined tissue models (`+3.5 dB` ISB contrast).
  - **`Mean EMD(hist32): 19.81 → 11.05 → 5.67 (+71.38%)`**, `max_chord_sagitta_mm = 0.1191 mm`, `eq0 = 0.0%` (`6/6`).
- **`V62-HL` Interactive Structure Highlight (`0cd90c3`):** Cloned `MeshPhysicalMaterial` + parent-attached X-ray glow silhouette + targeted `#hud` contour/pill highlight with **`0.0` B-mode pixel leak**.
- **`v6.2.0` Core Gains Retained:** `SkinTriangleGrid` stride-4 unpacked spatial raycast (**`145.2×`** vs `THREE.Raycaster`), radix-16 `BLOCK_PREFIX_FS` (**`15×`**, `max_diff = 1.78e-14`), single-pass deformation, LRU pod eviction (`3` resident / `4` ceiling), lazy `basePositions`, and `R01` immutability (`changed_floats = 0/81920`).

---

## 3. Service Worker & Security Hardening (`H2–H3` + `v6.2.0`–`v6.3.0` LAN)

- **Scoped & Verified Service Worker (`public/sw.js`):**
  - Keeps **`CACHE_PREFIX = 'sonobody-cache-v5-'`** unchanged (asserted by `tests/performance/companion_security.test.mjs`, `efficiency_and_cleanup_v62.test.mjs`, and `debugging_and_efficiency_v63.test.mjs`) with `FALLBACK_VERSION = '6.3.0'`.
  - Guards `cache.put` with `status === 200`, uses cache-first `/mediapipe/*`, and verifies HTTP `ok` entries across every required precache URL (`22` precached entries within the `31`-file manifest, incl. `neurovascular_curves_v5.json` and offline MediaPipe Face/Hand `.task` models) + dynamically parsed `dist/assets/*` before broadcasting `SONOBODY_OFFLINE_STATUS { verified: true }`.
  - Promotes a Last Known Good (**`sonobody-cache-v5-lkg`**) backup (`sonobody-cache-v5-optional` for deferred assets) with `{ ignoreSearch: true }` offline fallback for parameterized launches (`/?preset=isb&static=1`).
- **Phone Relay TLS & Bidirectional LAN Commands (`serve_https.py`, `src/companion/onboarding.ts`):**
  - Per-installation `0600` self-signed certs via `openssl`, short-lived room/session pairing tokens, `deque(64)` bounded queues, `ETag`/`206` byte-range streaming, `ping`/`pong` RTT clock sync (`estimateClockOffsetFromRtt` sign fix), strict `URL` LAN host validation (`isPrivateHostUrl`), uppercase room normalization (`sanitize_room`), and bidirectional **`/api/host_cmd` → `/api/imu` command drain**.
  - Embedded gzip+base64 `serveHttpsPyGzB64` (`9.5 KB`) inside standalone `sonobody.html`; companion user-gesture guards and `PhoneOnboardingMachine.onVisibilityHidden()` calibration reset retained.

---

## 4. Historical v5.0 Headless SwiftShader Benchmarks — 6-Pod 777-Structure Baseline

**Hardware Caveat:** Historical benchmarks below are preserved verbatim from the **`v5.0` 6-pod `777`-structure baseline** captured under **software-emulated CPU Vulkan SwiftShader** inside headless Chromium `159.0.8154.6` (`GL_RENDERER: ANGLE (Google, Vulkan 1.3.0 (SwiftShader Device (Subzero) (0x0000C0DE)))`). Under SwiftShader, full multi-pass WebGL2 `runSim()` executes fragment shaders on CPU cores (`~9.6–13.1 s`), whereas interactive display blits (`tFrameMs`) measure display + readback/overlay cadence. No post-`v5.0` SwiftShader frame timings are fabricated here.

| Preset | `v3.1.0` `tSimMs` | `v3.1.0` `tFrameMs` | `v4.0.0` `tFrameMs` | `v5.0` `tSimMs` | `v5.0` `tFrameMs` | Notes (`v5` `high` Tier, `evalVessel` + `evalFasciaV5` + `ANAT_FS` Sync) |
| :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| `isb` | `7,542.7 ms` | `11.5 ms` | `3.6 ms` | `13,092.3 ms` | **`3.7 ms`** | Interactive display blit remains `~3.7 ms` with v5 acoustics |
| `stb` | `7,790.4 ms` | `8.8 ms` | `4.2 ms` | `11,637.7 ms` | **`4.2 ms`** | Unchanged `tFrameMs` with 192-struct `neck_bp_v1` |
| `scb` | `7,547.4 ms` | `4.3 ms` | `6.4 ms` | `11,004.5 ms` | **`4.5 ms`** | Analytic `PLEURA_FS` + bone shadow blur |
| `ccb` | `7,120.0 ms` | `4.3 ms` | `4.9 ms` | `10,741.1 ms` | **`4.3 ms`** | Continuous vein confluence exclusion (`sameVesselClass`) |
| `axb` | `6,797.8 ms` | `5.4 ms` | `4.2 ms` | `9,593.1 ms` | **`7.0 ms`** | Full 11-label axillary neurovascular bundle |
| `fem` | `9,553.8 ms` | `209.4 ms` | `5.7 ms` | `11,924.8 ms` | **`7.0 ms`** | Zero post-load stall on 158-struct `hip_v2` |
| `acb` | `7,431.1 ms` | `9.3 ms` | `3.8 ms` | `10,520.7 ms` | **`4.1 ms`** | Recovered genicular veins & continuous saphenous path |
| `gon` | `7,530.7 ms` | `4.6 ms` | `218.0 ms` | `9,796.3 ms` | `199.8 ms` | First-frame `head_face_v1` (`94` structs) shadow/3D upload |
| `tmj_atn` | `7,108.5 ms` | `4.6 ms` | `223.3 ms` | `10,519.9 ms` | `191.4 ms` | First-frame `head_face_v1` (`94` structs) shadow/3D upload |

### `RuntimeProfiler` & Continuous Sweep Latency (`v5_e2e` & `v5_4way`, Historical `v5.0`)
- **`v5_e2e` (`31` frames, `high` tier):** `frameCpuMs p50 = 7.8 ms`, `mean = 165.7 ms` (`max = 3,839.7 ms` during 10-mode debug GPU readbacks under SwiftShader); `jsHeap = 39.6 MB / 42.1 MB`; `webglContext: { status: "healthy", lossCount: 0 }`.
- **`v5_4way` `Condition D` Sustained `0.4 mm` Sweep (`20` iterations, `46` profiled frames):**
  - `sweep_frame_time_ms`: **`p50 = 16.6 ms`**, **`p95 = 16.9 ms`** (rAF scheduling cadence on interactive probe oscillation)
  - Profiler (`46` frames): `simCpuMs p50 = 10,639.5 ms` (`p95 = 13,573.0 ms`), `frameCpuMs p50 = 7.0 ms` (`p95 = 314.6 ms`), `jsHeap = 44.7 MB / 47.4 MB`, `webglContext: healthy`.

---

## 5. `ARCH-IPAD` Binary GLB Streaming, Quality Tiers & Pending Device Matrix

- **Native iPad App Streaming (`ARCH-IPAD`):** Rather than capping asset detail to fit a single base64 `sonobody.html` file, the target iPadOS Swift/`WKWebView` shell (`sonobody://` `WKURLSchemeHandler`, Phase 3) streams meshopt-compressed binary GLB pods on demand into unified Apple Silicon memory (`3` LRU-managed resident pods / `4` ceiling overlapping the probe slab), targeting **60–120 Hz ProMotion** once profiled on device.
- **Quality Tiers:** [`QUALITY_TIER_PRESETS`](../src/core/profiler.ts) exposes **`compat`**, **`standard`**, **`high`**, and **`research`** tiers. Switching tiers scales `elevSlices`, compounding angles, and readback cadence without ever modifying physical depth, transducer geometry, anatomical proportions, or spatial registration.
- **Pending Physical Hardware Matrix (`VAL-HW`):** M2 iPad Pro (Native App / Safari WebKit), iOS iPhone Safari WebXR/gyro companion, Android Chrome ARCore `WebXR VIO 6-DoF`, and desktop WebGPU hardware benchmarks are **`NOT TESTED — HARDWARE VALIDATION PENDING`**.
