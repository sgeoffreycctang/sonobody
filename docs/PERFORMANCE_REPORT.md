# SonoBody v4.0.0 Performance, Packaging & Offline Integrity Report

**Overall Status:** `IMPLEMENTED — HARDWARE VALIDATION PENDING` (build, offline Service Worker, standalone bundle, and headless SwiftShader WebGL2 benchmarks `PASSED`; physical M2 iPad / mobile GPU / thermal benchmarks pending)  

---

## 1. Build Artifacts & Size Budgets

| Deliverable | Path | Measured Size / Details | Budget / Gate | Status |
| :--- | :--- | :--- | :---: | :---: |
| Production Web App | `dist/` (`index.html`, CSS, JS chunks) | `index.html 10.42 kB`, `index.css 21.00 kB`, `vision_bundle.js 153.92 kB`, `index.js 1,819.41 kB` (`509.26 kB` gz) | Clean `tsc --noEmit && vite build` | `PASS` |
| Whole-Body Standalone HTML | `dist/sonobody.html` | **`15.49 MB`** decimal (`14.768 MiB`, `raw_glb=13.70 MB`, `glb_gz=10.12 MB`) | `≤ 26.0 MB` + `file://` boot with all 7 GLBs | `PASS` |
| Phone Probe Companion | `public/sonobody_phone_probe.html` | **`309.0 KB`** (`jsqr 130.19 kB` + `protocol.ts 1.45 kB`) | Built from shared `src/companion/protocol.ts` | `PASS` |
| Phone HTTPS Drop Zip | `public/sonobody_phone_https_drop.zip` | **`91.4 KB`** | Clean offline zip package | `PASS` |
| Versioned PWA Asset Manifest | `public/asset_manifest.json` / `dist/asset_manifest.json` | **`27` files**, `precache=16.79 MB`, `total=62.64 MB`, `rev=a01b66d5ef01` | Core SHA-256 + dynamic `dist/assets/*` | `PASS` |

---

## 2. Service Worker & Security Fixes (`H2–H3`)

- **Scoped & Verified Service Worker (`public/sw.js`):**
  - Verifies HTTP `ok` entries across every required precache URL + dynamically parsed `dist/assets/*` before broadcasting `SONOBODY_OFFLINE_STATUS { verified: true }` (`initOfflineSupport()` waits cleanly on `navigator.serviceWorker.ready` + `installing/waiting` workers).
  - Restricts cache cleanup strictly to `sonobody-cache-*` prefixes while preserving unrelated origin caches and promoting a Last Known Good (`sonobody-cache-v4-lkg`) backup; includes `{ ignoreSearch: true }` offline fallback for parameterized launches (`/?preset=isb&static=1`).
  - Verified in `verify_v4_e2e.py` (`E2E 5/5`): `sw_status.verified === true`, `missing === []`, true `context.set_offline(True)` reload recovers `presetId === "isb"` with `0` page errors.
- **Phone Relay TLS Hardening (`serve_https.py`, verified by `tests/performance/companion_security.test.mjs`):**
  - Removed shared hardcoded private keys; generates per-installation `0600` self-signed certs via `openssl`, enforces short-lived room/session pairing tokens, stops camera/sensor tracks cleanly on disconnect, and validates LAN hostnames strictly with `URL` parsing (`isPrivateHostUrl`).

---

## 3. Headless Chromium (`159.0.8154.6`) SwiftShader WebGL2 Benchmarks (`v3.1.0` vs. `v4.0.0`)

**Hardware Caveat:** Benchmarks below were captured under **software-emulated CPU Vulkan SwiftShader** inside a headless Linux VM (`GL_RENDERER: ANGLE (Google, Vulkan 1.3.0 (SwiftShader Device (Subzero) (0x0000C0DE)))`). Under SwiftShader, full multi-pass WebGL2 `runSim()` executes fragment shaders on CPU cores (`~9.4–13.1 s`), whereas interactive display blits (`tFrameMs`) measure display + readback/overlay cadence.

| Preset | `v3.1.0` `tSimMs` | `v3.1.0` `tFrameMs` | `v4.0.0` `tSimMs` | `v4.0.0` `tFrameMs` | Notes (`high` Tier, `elevSlices=3`, `compound=high`) |
| :--- | :---: | :---: | :---: | :---: | :--- |
| `isb` | `7,542.7 ms` | `11.5 ms` | `13,118.5 ms` | **`3.6 ms`** | Interactive display frame `3.2×` faster when slice cached |
| `stb` | `7,790.4 ms` | `8.8 ms` | `11,063.6 ms` | **`4.2 ms`** | Added `ContactSolver` + `DeformationField` + `3-band TGC` |
| `scb` | `7,547.4 ms` | `4.3 ms` | `10,785.3 ms` | `6.4 ms` | Analytic `PLEURA_FS` + bone shadow blur |
| `ccb` | `7,120.0 ms` | `4.3 ms` | `10,641.6 ms` | `4.9 ms` | Post-R03 tight cord frame (`48×50 mm`) |
| `axb` | `6,797.8 ms` | `5.4 ms` | `9,961.9 ms` | **`4.2 ms`** | Full 11-label axillary neurovascular bundle |
| `fem` | `9,553.8 ms` | **`209.4 ms`** | `11,160.4 ms` | **`5.7 ms`** | Eliminated `209.4 ms` post-load frame stall on `hip_v2` |
| `acb` | `7,431.1 ms` | `9.3 ms` | `10,240.3 ms` | **`3.8 ms`** | Vastoadductor membrane + saphenous + NVM |
| `gon` | `7,530.7 ms` | `4.6 ms` | `9,414.1 ms` | `218.0 ms` | First-frame `head_face` shadow/3D upload readback on settle |
| `tmj_atn` | `7,108.5 ms` | `4.6 ms` | `10,043.3 ms` | `223.3 ms` | First-frame `head_face` 3D upload on settle |

### `RuntimeProfiler` Snapshot (`v4_e2e/e2e_report.json` — E2E `4/5` Window)
- **Active Tier:** `high` (`elevSlices: 3`, `compoundMode: "high"`, `labelReadbackIntervalMs: 90 ms`, `targetFrameBudgetMs: 16.7 ms`, `preservesAnatomyAndRegistration: true`).
- **`frameCpuMs`:** `p50 = 8.4 ms`, `mean = 160.1 ms` (skewed by `max = 3,677.1 ms` during 10-mode debug GPU readbacks under SwiftShader).
- **JS Heap (`31` frames):** `usedBytes = 42.1 MB`, `totalBytes = 47.4 MB` (`limit = 3.76 GB`), `webglContext: { status: "healthy", lossCount: 0, restoreCount: 0 }`.

---

## 4. Quality Tiers & Pending Physical Device Matrix

[`QUALITY_TIER_PRESETS`](file:///home/antigravity/sgeoffreycctang/sonobody/src/core/profiler.ts) exposes **`compat`**, **`standard`**, **`high`**, and **`research`** tiers. Switching tiers scales `elevSlices`, compounding angles, and readback cadence without ever modifying physical depth, transducer geometry, anatomical proportions, or spatial registration.

**Pending Physical Hardware Matrix:** M2 iPad Pro (Safari/WebKit), iOS iPhone Safari WebXR/gyro companion, Android Chrome ARCore WebXR, and desktop WebGPU hardware benchmarks are **`NOT TESTED — HARDWARE VALIDATION PENDING`**.
