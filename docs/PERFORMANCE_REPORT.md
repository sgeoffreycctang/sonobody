# SonoBody v5.4.0 Performance, Packaging & Offline Integrity Report (`ARCH-3D` Phase 1–2)

**Overall Status:** `IMPLEMENTED — HARDWARE VALIDATION PENDING` (build, offline Service Worker, standalone bundle, and headless SwiftShader WebGL2 verification suites; physical M2 iPad / mobile GPU / thermal benchmarks pending)  
**Architecture Blueprint:** [`docs/SONO_3D_MODEL_ARCHITECTURE.md`](file:///home/antigravity/sgeoffreycctang/sonobody/docs/SONO_3D_MODEL_ARCHITECTURE.md) (`ARCH-3D` + `ARCH-IPAD`)

---

## 1. Build Artifacts & Size Budgets (Post-`ARCH-3D` Phase 2, Base `cef4ca2`)

| Deliverable | Path | Measured Size / Details | Notes / Gate | Status |
| :--- | :--- | :--- | :--- | :---: |
| Production Web App | `dist/` (`index.html`, CSS, JS chunks) | `index.html 10,995 B`, `index-CbwHK0GQ.css 23,236 B`, `vision_bundle-CnWbrpHF.js 153,922 B`, `index-CKorGcjl.js 2,090,336 B` | Clean `tsc --noEmit && vite build` | `PASS` |
| Streamed Binary GLB Pods (`7` + shell) | `public/models/*.glb` (`2,467` regional + `11` shell = `2,478` meshes) | **`28,752,968 B`** raw (`27.42 MiB`) / **`20,245,757 B`** gz-6 (`19.31 MiB`) | `head_face 4.39 MB`, `neck_bp 5.24 MB`, `thorax_abd 5.39 MB`, `spine_pain 1.98 MB`, `hip 5.08 MB`, `lower_limb 3.53 MB`, `upper_limb 2.76 MB`, `body_shell 0.38 MB` | `PASS` |
| Whole-Body Standalone HTML | `dist/sonobody.html` | **`29,614,894 B`** (`29.61 MB` / `28.24 MiB`) | Offline `file://` snapshot (unbounded relative to streamed `ARCH-IPAD` binary GLB target) | `PASS` |
| Pre-Bake Neurovascular Curve Field | `public/models/neurovascular_curves_v5.json` | **`7,498,441 B`** (`7.50 MB` raw, `780` structs / `1,890` splines across `7` pods, schema `5.1.0`) | GPU `ANALYTIC_TUBE_FIELD` source | `PASS` |
| Anatomical Graph | `public/models/anatomical_graph_v4.json` | **`1,885,602 B`** (`1.89 MB`, `2,467` nodes, `2,065` `masterId`s / `373` shared, `168` edges, `30` groups, schema `4.1.0`) | Cross-pod dedupe & hierarchy | `PASS` |
| Phone Probe Companion | `public/sonobody_phone_probe.html` | **`368,372 B`** (`368.4 KB` / `359.7 KiB`) | Built from shared `src/companion/protocol.ts` + `onboarding.ts` (`S0→S7`) | `PASS` |
| Phone HTTPS Drop Zip | `public/sonobody_phone_https_drop.zip` | **`106,439 B`** (`106.4 KB`) | Clean offline zip package | `PASS` |
| Versioned PWA Asset Manifest | `public/asset_manifest.json` / `dist/asset_manifest.json` | **`33` files**, `precache=41,778,363 B` (`41.78 MB`), `total=99,219,608 B` (`99.22 MB`), `rev=1865a10cd3e4` | Core SHA-256 + offline MediaPipe `.task` + dynamic `dist/assets/*` | `PASS` |

---

## 2. Service Worker & Security Fixes (`H2–H3`)

- **Scoped & Verified Service Worker (`public/sw.js`):**
  - Verifies HTTP `ok` entries across every required precache URL (including `neurovascular_curves_v5.json` and offline MediaPipe Face/Hand `.task` models) + dynamically parsed `dist/assets/*` before broadcasting `SONOBODY_OFFLINE_STATUS { verified: true }`.
  - Restricts cache cleanup strictly to `sonobody-cache-v5-*` prefixes while preserving unrelated origin caches and promoting a Last Known Good (**`sonobody-cache-v5-lkg`**) backup (`sonobody-cache-v5-optional` for deferred assets); includes `{ ignoreSearch: true }` offline fallback for parameterized launches (`/?preset=isb&static=1`).
  - Verified in `verify_v4_e2e.py`: `sw_status.verified === true`, `missing === []`, true `context.set_offline(True)` reload recovers `presetId === "isb"` with `0` page errors.
- **Phone Relay TLS Hardening (`serve_https.py`, verified by `tests/performance/companion_security.test.mjs`):**
  - Per-installation `0600` self-signed certs via `openssl`, short-lived room/session pairing tokens, clean track teardown on disconnect, and strict `URL` LAN host validation (`isPrivateHostUrl`).

---

## 3. Historical v5.0 Headless SwiftShader Benchmarks — 6-Pod 777-Structure Baseline

**Hardware Caveat:** Historical benchmarks below are preserved verbatim from the **`v5.0` 6-pod `777`-structure baseline** captured under **software-emulated CPU Vulkan SwiftShader** inside headless Chromium `159.0.8154.6` (`GL_RENDERER: ANGLE (Google, Vulkan 1.3.0 (SwiftShader Device (Subzero) (0x0000C0DE)))`). Under SwiftShader, full multi-pass WebGL2 `runSim()` executes fragment shaders on CPU cores (`~9.6–13.1 s`), whereas interactive display blits (`tFrameMs`) measure display + readback/overlay cadence. No post-Phase-2 SwiftShader frame timings are fabricated here.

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

## 4. `ARCH-IPAD` Binary GLB Streaming, Quality Tiers & Pending Device Matrix

- **Native iPad App Streaming (`ARCH-IPAD`):** Rather than capping asset detail to fit a single base64 `sonobody.html` file, the target iPadOS Swift/`WKWebView` shell (`sonobody://` `WKURLSchemeHandler`, Phase 3) streams meshopt-compressed binary GLB pods on demand into unified Apple Silicon memory (`1–3` active pods in `activePods[]` overlapping the probe slab), targeting **60–120 Hz ProMotion** once profiled on device.
- **Quality Tiers:** [`QUALITY_TIER_PRESETS`](file:///home/antigravity/sgeoffreycctang/sonobody/src/core/profiler.ts) exposes **`compat`**, **`standard`**, **`high`**, and **`research`** tiers. Switching tiers scales `elevSlices`, compounding angles, and readback cadence without ever modifying physical depth, transducer geometry, anatomical proportions, or spatial registration.
- **Pending Physical Hardware Matrix (`VAL-HW`):** M2 iPad Pro (Native App / Safari WebKit), iOS iPhone Safari WebXR/gyro companion, Android Chrome ARCore WebXR, and desktop WebGPU hardware benchmarks are **`NOT TESTED — HARDWARE VALIDATION PENDING`**.


