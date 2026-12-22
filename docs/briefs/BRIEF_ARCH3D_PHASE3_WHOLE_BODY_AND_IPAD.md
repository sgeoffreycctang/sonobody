# Brief: `ARCH-3D` Phase 3 — Whole-Body 5-Pod Lossless Rollout & Native iPadOS App Shell (`ARCH-IPAD`)

> **Status:** `READY FOR EXECUTION` (follows Phase 1 `c8ecd50–d7916a6` & Phase 2 `12ff954–cef4ca2`)
> **Governing Spec:** [`docs/SONO_3D_MODEL_ARCHITECTURE.md`](../SONO_3D_MODEL_ARCHITECTURE.md) (`APPROVED 2026-12-22`) · **Prior Briefs:** [Phase 1](./BRIEF_ARCH3D_PHASE1_RUNTIME_SLICER.md) · [Phase 2](./BRIEF_ARCH3D_PHASE2_LOSSLESS_PIPELINE.md)
> **Packaging Priority:** Full-fidelity streamed binary GLB pods + Native iPadOS Swift/`WKWebView` shell (`sonobody://`) targeting 60–120 Hz ProMotion on unified Apple Silicon memory.

---

## 1. Objective & Definition of Done

Roll the unified lossless 4-primitive Z-Anatomy extractor (`pipeline/extract_unified.py` + `pipeline/unified_schema.py`) across the **remaining 5 pods** (`head_face`, `thorax_abd`, `spine_pain`, `hip`, `lower_limb`) to achieve **7-pod / 7-seam whole-body continuity** (`2,467+` un-merged meshes, `0` NC leaks, `0%` dropped FL tags), and build the **Native iPadOS Swift/`WKWebView` App Shell (`ARCH-IPAD`)** implementing [`src/core/hostBridge.ts`](../../src/core/hostBridge.ts).

## 2. Environment Bootstrap & Scope Boundaries

- **Geometry / Web VM:** `python3 scripts/fetch_startup_blend.py` (Drive `SonoBody_3D_Sources` / pinned `bb293be` + `TA2.csv` `ba601dc`), `blender`, `/home/antigravity/.venv-sp/bin/python` (`trimesh`, `numpy`, `scipy`, `pillow`, `manifold3d`, `scikit-image`, `fast-simplification`, `embreex`), `python3` (Playwright, 1 instance at a time).
- **Native iPadOS Shell (macOS / Xcode):** Create `ios/` (or `ipad/`) SwiftUI + `WKWebView` project registering custom `sonobody://` `WKURLSchemeHandler` serving `dist/` and streamed binary `public/models/*.glb`.
- **In scope:** Remaining 5 regional pods + 7th seam + renal medullary pyramids + `rights_register.json` / `source_to_production_audit` / PWA manifest refresh + Swift `HostPlatformBridge` shell + hardware validation protocol (`VAL-HW`).
- **Out of scope:** Zero `CC-BY-NC` / `CC-BY-NC-SA` assets (`132/132` Z-Anatomy Kidney/Inner-Ear blocked); never fabricate clinical DICOM scores or real-device mm accuracy; never label ARKit/WebXR VIO `"ToF"`.

## 3. Concrete Implementation Requirements

1. **5-Pod Lossless 4-Primitive Extraction (`pipeline/`):**
   - Extend `extract_unified.py` & `unified_schema.py` to `head_face`, `thorax_abd`, `spine_pain`, `hip`, and `lower_limb` with `process=False` (`0%` FL flag drop), Loop subdivision + curvature/ROI landmark bone budgets (`8k–18k` tris on skull base/foramina, ribs/TPs, lamina/SAP, ASIS/AIIS/IPE, femoral condyles/malleoli), zero `fill*.py` Marching-Cubes dilation blobs, and explicit **Kager's**, **lumbar epidural**, **popliteal**, and **subcutis** fat pads.
   - Resolve the pre-existing `lower_limb` `obturator_n` catalog/trace mismatch (`catalog_lower_limb.py` / `provenance_and_graph.py` vs `spine_pain:obturator_n` & `hip:obn`).

2. **Regional `ACOUSTIC_SHEET` & `ANALYTIC_TUBE_FIELD` Completion:**
   - **`ACOUSTIC_SHEET`:** `spine_pain` **`tlf_ant`** + 3-layer thoracolumbar fascia (`TLF`), **`SCTL`** / retrolaminar fascia, **`PECS`/`SAP`** planes, **`linea semilunaris`**, full **`post_rectus_sheath`**, **`Scarpa's`/`Camper's`** layers, **`Tenon's capsule`**, facet joint capsules, **`Vloka` paraneural sheath with internal TN/CPN septum**, **`fascia_iliaca → vasoadductor_mem`** + adductor hiatus, and central bipennate aponeuroses.
   - **`ANALYTIC_TUBE_FIELD`:** True-calibre elliptical GPU splines (zero `0.28 mm` inflation) for **`T1–T12` dorsal rami**, **`C3–L5` MBBs**, **`S1–S3` lateral branches**, **`PPG` / greater palatine / `PSA`**, smooth **`hip:fn → lower_limb:femoral_n → saphenous_n`** transition (eliminating the `1.115 mm` legacy profile step), and true-calibre geniculars / **`IPGN` / `RFN`**.

3. **`LAYERED_ORGAN_OR_CARTILAGE` Viscera, Clean-Room Renal Pyramids & Cartilage:**
   - Upgrade all **`12` clean-room NLM VH Female renal meshes** (`thorax_abd` + `spine_pain`, plus `perirenal_fascia_r/l`, `0` `CC-BY-NC`) with internal **medullary pyramids** & corticomedullary layering.
   - Add layered GI/bladder/gallbladder wall + lumen shells, **`0.8–2.2 mm` `FL == 2` hyaline cartilage caps** across hip/knee/ankle/spine articular surfaces, and explicit `vesselKind` (`'artery'`/`'vein'`) on every vessel.

4. **7th Seam (`thorax_abd <-> hip`) & Whole-Body Streaming Budgets:**
   - Add `('thorax_abd', 'hip')` to `pipeline/validate_seams_and_calibres.py` (`7/7` seams) covering continuous rectus/abdominal wall, psoas/iliopsoas, aorta/IVC→iliac, and L-plexus transitions.
   - Verify `activePods[]` bounds **`1–3` active pods** in unified iPad memory with deterministic LRU eviction and `4,096`-ID `1024×20` tiled upload budgets targeting **60–120 Hz ProMotion**.

5. **Native iPadOS Swift Shell (`ARCH-IPAD` ↔ `HostPlatformBridge`):**
   - Implement `HostAssetProvider` (`sonobody://` `WKURLSchemeHandler`), `HostPoseProvider` (**ARKit 6-DoF VIO** + **100 Hz CoreMotion** + **MultipeerConnectivity/BLE** phone companion), `HostDepthProvider` (real **LiDAR/TrueDepth** scene depth strictly reporting `depthSensing: 'unavailable'` when absent — never labeling VIO `"ToF"`), `HostHapticsSink` (**CoreHaptics** tissue/bone feedback), and **Apple Pencil hover/tilt** virtual probe control.
   - Enforce explicit user-gesture prompts before camera, motion, Bluetooth/local-network, or ARKit session start; regenerate `pipeline/rights_register.json`, `pipeline/source_to_production_audit.{json,csv}`, and `public/asset_manifest.json` for App Store license governance (`CC BY-SA 4.0` FAQ source-sharing disclosure or clean-room blueprint decision).

## 4. Mandatory Quality & Non-Regression Gates

- **`0` `CC-BY-NC` leaks** (`132/132` Z-Anatomy Kidney/Inner-Ear blocked across `provenance.json` + regenerated `rights_register.json`).
- **`0%` dropped FL material flags** across all 7 pods; **landmark Hausdorff drift `<= 0.35 mm`** vs un-decimated `Startup.blend`.
- **`0` disconnected nerve/ramus stubs** in `anatomical_graph_v4.json`; `obturator_n` trace clean.
- **`7/7` seams** passing `validate_seams_and_calibres.py`; **`76/76` bilateral presets** (`38 × 2`) + `14` Diagnostic Views; **`R01` `mean_abs_diff = 0.0`**; `0` B-mode leak from 3D emphasis.
- Offline SW `asset_manifest.json` parity (`npm run build:manifest && npm run build:standalone` verified), full staged `verify_us_quality.py` + `verify_v4_e2e.py` + `verify_v5_viscera_cranial.py` + `verify_4way_matrix.py`.
- **`VAL-HW` on physical M2 iPad + iPhone:** measure ProMotion fps, unified memory peak, thermal throttle, ARKit/LiDAR presence honesty, MultipeerConnectivity RTT, and CoreMotion jitter.

## 5. Suggested Commit Sequence & Rollback

1. `feat(pipeline): extend unified 4-primitive extractor to head_face & thorax_abd`
2. `feat(pipeline): extend unified extractor to spine_pain, hip & lower_limb (+ obturator_n fix)`
3. `feat(anatomy): clean-room VH renal pyramids, 7th seam thorax_abd<->hip & rights_register refresh`
4. `build(models): regenerate all 7 lossless GLBs, graph v4, curves v5 & SW asset manifest`
5. `feat(ipad): add SwiftUI/WKWebView HostPlatformBridge shell (sonobody://, ARKit, Multipeer, CoreHaptics)`
- **Rollback:** Tag pre-Phase-3 `main` before step 4; revert GLB/manifest commits independently from `ios/` shell.
