# Brief: `ARCH-3D` Phase 1 — Runtime Multi-Primitive & Multi-Pod Slicer + iPad Host Bridge

> **Status:** `READY FOR EXECUTION` (upon user kick-off)
> **Governing Spec:** [`docs/SONO_3D_MODEL_ARCHITECTURE.md`](../SONO_3D_MODEL_ARCHITECTURE.md) (`APPROVED 2026-12-22`)
> **Target North-Star:** Full-fidelity streamed binary GLB pods + Native iPad App (`ARCH-IPAD`) readiness (no single-file base64 `sonobody.html` cap constraints).

---

## 1. Objective & Definition of Done

Upgrade SonoBody's WebGL2 runtime from a single-pod `1,024`-ID solid-only slicer to a **Multi-Pod `4,096`-ID Multi-Primitive Slicer** supporting all 4 ultrasound-native primitives (`VOLUMETRIC_SOLID`, `ACOUSTIC_SHEET`, `ANALYTIC_TUBE_FIELD`, `LAYERED_ORGAN_OR_CARTILAGE`) plus an explicit `HostPlatformBridge` interface for a future Native iPad Swift shell — while remaining **100% backwards-compatible** with existing `v5.4.0` 7-pod GLBs.

## 2. Files In Scope (and Out of Scope)

**In scope:**
- `src/core/contracts.ts`, `src/core/hostBridge.ts` *(new lightweight interface)*
- `src/anatomy/tissueProperties.ts`
- `src/anatomy/wholeBodyStream.ts`, `src/labelmap.ts`, `src/main.ts` *(targeted edits only)*
- `src/anatomy/localAcousticField.ts`, `src/usSim.ts` *(targeted edits only)*
- `tests/anatomy/anatomy_unit.test.mjs`, `tests/ultrasound/physics_phantoms.test.mjs` *(new unit/phantom tests)*

**Out of scope:**
- Do NOT edit `pipeline/*` or regenerate `public/models/*.glb` (that is Phase 2).
- Do NOT alter `src/phoneProbe.ts` / `scripts/build_phone_companion.py` UI onboarding flow or weaken `R01` FNV-1a immutability.

## 3. Concrete Implementation Requirements

1. **`4,096`-ID Immutable Tissue Table (`src/anatomy/tissueProperties.ts`, `src/core/contracts.ts`):**
   - Expand `TISSUE_TABLE_W` from `1024` to **`4096`** using a multi-row / tiled `RGBA32F` `DataTexture` (verify `MAX_TEXTURE_SIZE >= 4096` safety or use `1024 × 16` addressing so WebGL2 mobile/iPad GPUs always fit cleanly).
   - Keep slot `0` reserved for `BACKGROUND` fat; preserve frozen `Object.freeze` + `fnv1a64` hash (`R01`) and private `USSim` working buffer isolation.
   - Add per-structure metadata fields: `primitiveType` (`'volumetric_solid' | 'acoustic_sheet' | 'analytic_tube' | 'layered_organ'`), `vesselKind` (`'none' | 'artery' | 'vein'`), `sheetThicknessMm` (`number`), and `masterId`.

2. **Multi-Pod Active Window (`src/anatomy/wholeBodyStream.ts`, `src/labelmap.ts`, `src/main.ts`):**
   - Replace single `activeRegion` binding in `LabelMap`/`USSim` with **`activePods[]`**: bind the primary pod **plus** any neighboring pod whose world AABB intersects the probe's `±8 mm` elevation slab (typically `1–3` pods).
   - Deduplicate overlapping structures strictly by `masterId` (primary pod wins unless seam policy specifies higher fidelity primitive) and assign contiguous runtime IDs inside the `4,096`-slot table.
   - Keep `WholeBodyStreamManager` binary pod streaming fast and memory-bounded for unified iPad memory.

3. **Dedicated `sheetLabel` Surface-Crossing Pass (`src/labelmap.ts`, `src/usSim.ts`):**
   - Add an `ACOUSTIC_SHEET` slicer pass (generalizing `PLEURA_FS` ray/plane crossing without requiring closed-volume nonzero-winding containment) writing nearest crossing `(sheetId, signedDistMm, sheetNormalXYZ, thicknessMm, anisotropy)`.
   - Render crisp `0.1–0.4 mm` angle-dependent specular echoes & T-junction continuity in `SLICE_FS`/`SCATTER_FS` without overwriting adjacent muscle boundaries with `0.55–2.2 mm` slab bloat.

4. **GPU `ANALYTIC_TUBE_FIELD` & Explicit `vesselKind` (`src/anatomy/localAcousticField.ts`, `src/usSim.ts`):**
   - Pack `neurovascular_curves` splines (`centerXYZ`, `tangentXYZ`, `rMajor`, `rMinor`, `roll`, `structureId`, `kind`) into a GPU `RGBA32F` data texture + lightweight spatial tile index.
   - Evaluate elliptical cross-sectional SDFs in `SLICE_FS` so sub-mm branches render smoothly without `0.28 mm` mesh inflation or texel dropout.
   - Replace fragile `bgain < 1.15` vs `>= 1.20` vessel checks with explicit `vesselKind === 'vein'` (collapse) vs `'artery'` (pulsation) flags.

5. **Native iPad App Host-Bridge Contract (`src/core/hostBridge.ts`):**
   - Define clean transport-agnostic TypeScript interfaces (`HostAssetProvider`, `HostPoseProvider`, `HostDepthProvider`, `HostHapticsSink`, `HostCapabilities`) decoupled from browser-only `PeerJS`/`WebXR`/`getUserMedia`, ready for a Swift/iPadOS shell (`sonobody://` custom bundle scheme, ARKit 6-DoF + LiDAR/TrueDepth depth, MultipeerConnectivity/BLE, CoreMotion 100 Hz, CoreHaptics, Apple Pencil).
   - Default web adapter reports honest capabilities (`depthSensing: 'unavailable'` unless real `XRDepthInformation` / ARKit depth frame arrives; never label VIO as `"ToF"`).

## 4. Non-Regression & Verification Gates

- Run via `sonobody-qa-verify` skill (one Chromium instance at a time, `< 600 s` per command):
  1. `npm run build` (`tsc --noEmit && vite build`) clean.
  2. `npm run test:unit` (existing `59/59` + new unit tests for `4,096`-ID `R01`, multi-pod `masterId` dedupe, `sheetLabel` crossing math, elliptical `ANALYTIC_TUBE_FIELD` SDF, explicit `vesselKind`, and `HostPlatformBridge` capability honesty).
  3. `npm run test:meshes` (`2,405` legacy `v5.4.0` meshes load cleanly in backwards-compat mode).
  4. `scripts/verify_us_quality.py` (`part1` + `part2`, `0` errors) and `tests/integration/verify_v4_e2e.py` (`R01` `mean_abs_diff = 0.0`, `76/76` presets, `0` B-mode leak from 3D emphasis).

## 5. Suggested Commit Sequence & Rollback

1. `feat(core): expand R01 tissue table to 4096 IDs, add primitive/vesselKind contracts & hostBridge.ts`
2. `feat(labelmap): bind activePods[] with masterId dedupe & add sheetLabel surface-crossing pass`
3. `feat(ultrasound): GPU ANALYTIC_TUBE_FIELD spline texture & explicit vesselKind compliance`
4. `test(arch-3d): unit/phantom coverage & regression pass`
- **Rollback:** `git revert <phase1-commit-range>` (no GLB schema break with `v5.4.0` assets).
