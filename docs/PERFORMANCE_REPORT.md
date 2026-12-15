# SonoBody v5.0 Performance, Packaging & Offline Integrity Report

**Overall Status:** `IMPLEMENTED — HARDWARE VALIDATION PENDING` (build, offline Service Worker, standalone bundle, `verify_v4_e2e.py`, and `verify_4way_matrix.py` headless SwiftShader WebGL2 benchmarks `PASSED`; physical M2 iPad / mobile GPU / thermal benchmarks pending)  

---

## 1. Build Artifacts & Size Budgets

| Deliverable | Path | Measured Size / Details | Budget / Gate | Status |
| :--- | :--- | :--- | :---: | :---: |
| Production Web App | `dist/` (`index.html`, CSS, JS chunks) | `index.html 10,937 B`, `index-By1GNHL0.css 21,000 B`, `vision_bundle-CnWbrpHF.js 153,922 B`, `index-DjEfjb0_.js 1,857,304 B` | Clean `tsc --noEmit && vite build` | `PASS` |
| Whole-Body Standalone HTML | `dist/sonobody.html` | **`15,904,454 B`** (`15.90 MB` / `15.168 MiB`, `raw_glb=13.84 MB`, `glb_gz=10.14 MB`) | `≤ 26.0 MB` + `file://` boot with all 7 GLBs | `PASS` |
| Pre-Bake Neurovascular Curve Field | `public/models/neurovascular_curves_v5.json` | **`2,580,665 B`** (`2.58 MB` raw / `434 KB` gz, `306` structs / `696` splines) | Precache + runtime `?modelsBase=` fallback | `PASS` |
| Phone Probe Companion | `public/sonobody_phone_probe.html` | **`316,402 B`** (`316.4 KB` / `309.0 KiB`) | Built from shared `src/companion/protocol.ts` | `PASS` |
| Phone HTTPS Drop Zip | `public/sonobody_phone_https_drop.zip` | **`93,567 B`** (`93.6 KB`) | Clean offline zip package | `PASS` |
| Versioned PWA Asset Manifest | `public/asset_manifest.json` / `dist/asset_manifest.json` | **`29` files**, `precache=20.07 MB` (`20,072,503 B`), `total=65.92 MB` (`65,921,418 B`), `rev=7ac4bb7f048b` | Core SHA-256 + dynamic `dist/assets/*` | `PASS` |

---

## 2. Service Worker & Security Fixes (`H2–H3`)

- **Scoped & Verified Service Worker (`public/sw.js`):**
  - Verifies HTTP `ok` entries across every required precache URL (including `neurovascular_curves_v5.json`) + dynamically parsed `dist/assets/*` before broadcasting `SONOBODY_OFFLINE_STATUS { verified: true }`.
  - Restricts cache cleanup strictly to `sonobody-cache-*` prefixes while preserving unrelated origin caches and promoting a Last Known Good (`sonobody-cache-v4-lkg`) backup; includes `{ ignoreSearch: true }` offline fallback for parameterized launches (`/?preset=isb&static=1`).
  - Verified in `verify_v4_e2e.py` (`E2E 5/5`): `sw_status.verified === true`, `missing === []`, true `context.set_offline(True)` reload recovers `presetId === "isb"` with `0` page errors.
- **Phone Relay TLS Hardening (`serve_https.py`, verified by `tests/performance/companion_security.test.mjs`):**
  - Per-installation `0600` self-signed certs via `openssl`, short-lived room/session pairing tokens, clean track teardown on disconnect, and strict `URL` LAN host validation (`isPrivateHostUrl`).

---

## 3. Headless Chromium (`159.0.8154.6`) SwiftShader WebGL2 Benchmarks (`v5_e2e` & `v5_4way`)

**Hardware Caveat:** Benchmarks below were captured under **software-emulated CPU Vulkan SwiftShader** inside a headless Linux VM (`GL_RENDERER: ANGLE (Google, Vulkan 1.3.0 (SwiftShader Device (Subzero) (0x0000C0DE)))`). Under SwiftShader, full multi-pass WebGL2 `runSim()` executes fragment shaders on CPU cores (`~9.6–13.1 s`), whereas interactive display blits (`tFrameMs`) measure display + readback/overlay cadence.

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

### `RuntimeProfiler` & Continuous Sweep Latency (`v5_e2e` & `v5_4way`)
- **`v5_e2e` (`31` frames, `high` tier):** `frameCpuMs p50 = 7.8 ms`, `mean = 165.7 ms` (`max = 3,839.7 ms` during 10-mode debug GPU readbacks under SwiftShader); `jsHeap = 39.6 MB / 42.1 MB`; `webglContext: { status: "healthy", lossCount: 0 }`.
- **`v5_4way` `Condition D` Sustained `0.4 mm` Sweep (`20` iterations, `46` profiled frames):**
  - `sweep_frame_time_ms`: **`p50 = 16.6 ms`**, **`p95 = 16.9 ms`** (rAF scheduling cadence on interactive probe oscillation)
  - Profiler (`46` frames): `simCpuMs p50 = 10,639.5 ms` (`p95 = 13,573.0 ms`), `frameCpuMs p50 = 7.0 ms` (`p95 = 314.6 ms`), `jsHeap = 44.7 MB / 47.4 MB`, `webglContext: healthy`.

---

## 4. Quality Tiers & Pending Physical Device Matrix

[`QUALITY_TIER_PRESETS`](file:///home/antigravity/sgeoffreycctang/sonobody/src/core/profiler.ts) exposes **`compat`**, **`standard`**, **`high`**, and **`research`** tiers. Switching tiers scales `elevSlices`, compounding angles, and readback cadence without ever modifying physical depth, transducer geometry, anatomical proportions, or spatial registration.

**Pending Physical Hardware Matrix:** M2 iPad Pro (Safari/WebKit), iOS iPhone Safari WebXR/gyro companion, Android Chrome ARCore WebXR, and desktop WebGPU hardware benchmarks are **`NOT TESTED — HARDWARE VALIDATION PENDING`**.

