# Changelog

All notable changes to **SonoBody** are documented in this file.  
Live web endpoints ([Web Simulator](https://sgeoffreycctang.github.io/sonobody/), [Standalone Whole-Body `sonobody.html`](https://sgeoffreycctang.github.io/sonobody/sonobody.html), and [Phone Probe Companion `sonobody_phone_probe.html`](https://sgeoffreycctang.github.io/sonobody/sonobody_phone_probe.html)) always track the **latest tagged release** ([`v1.0.0`](https://github.com/sgeoffreycctang/sonobody/releases/tag/v1.0.0)), while full version history remains preserved under [GitHub Tags](https://github.com/sgeoffreycctang/sonobody/tags).

---

## [v1.0.0](https://github.com/sgeoffreycctang/sonobody/releases/tag/v1.0.0) — 2026-12-08 *(Initial Whole-Body Release)*

### Whole-Body Regional Sonoanatomy Framework: Neck, Brachial Plexus & Shoulder Pod + Core Supine Hip & Pelvis Pod + Dynamic Right ↔ Left Mirroring

Migrated and evolved from `sonopelvis-v2` (`v2.6.0`) into a modular whole-body ultrasound simulator built directly from Z-Anatomy (`Startup.blend`), prioritizing upper-body webcam visibility and core anterior/supine regional anesthesia blocks first (deferring posterior/interventional spine & chronic pain procedures to Phase 3).

#### Added
- **Unified Whole-Body Shell & Modular Pod Loader (`pipeline/build_body_shell.py`, `src/regions.ts`, `src/main.ts`):**
  - Built [`public/models/body_shell.glb`](public/models/body_shell.glb) (`305 KB`, `34,999` skeleton tris, `5,999` lung context tris, `28,000` skin envelope tris) providing a full-body 3D mannequin frame (`🧍 Whole Body` overview camera at `2.25 m`) with background anatomical context behind focused region pods.
  - Added on-demand streaming (`fetch`) with idle prefetching for regional pods + a roadmap for upcoming pods (*Thorax & Abdomen* in Phase 2, *Spine & Chronic Pain* and *Lower Limb* in Phase 3).
- **Pod 1 — Neck, Brachial Plexus & Shoulder (`pipeline/catalog_neck_bp.py`, `extract_neck_bp.py`, `author_neck_bp.py`, `fill_neck_bp.py`, `process_neck_bp.py`):**
  - Built [`public/models/neck_bp_v1.glb`](public/models/neck_bp_v1.glb) (`3.3 MB`, `680,718` triangles, `165` structured clinical meshes, `21` anatomical landmarks) covering C1–T4, trachea/thyroid, clavicle/1st–5th ribs, scapula, humerus, cervical apex lung/pleura, and complete brachial plexus from C5–T1 roots to terminal forearm nerves.
  - Authored discrete "traffic-light" stacked C5/C6/C7 interscalene roots, lateral & medial cords, phrenic nerve, superficial cervical plexus, prevertebral fascia, and an SDF cervical/apical parietal pleura dome over the superior right lung lobe.
  - Added **7 Core Upper-Body Regional Block Presets (`src/probe.ts`):**
    1. **`ISB`** — Interscalene Brachial Plexus (`L15-7` Hockey 13 MHz)
    2. **`STB`** — Superior Trunk Block (`L12-5` Linear)
    3. **`SCB`** — Supraclavicular Brachial Plexus / Corner Pocket (`L12-5` Linear)
    4. **`CCB`** — Costoclavicular / Infraclavicular Brachial Plexus (`L12-5` Linear)
    5. **`AXB`** — Axillary Brachial Plexus (`L12-5` Linear, 4 terminal nerves)
    6. **`SCP`** — Superficial Cervical Plexus (`L15-7` Hockey 13 MHz)
    7. **`SSB`** — Suprascapular Nerve Block (`L12-5` Linear, superior fossa)
- **Pod 2 — Hip & Pelvis Core Supine Blocks (`src/probe.ts`):**
  - Focused Pod 2 on the 4 core supine anterior regional blocks ideal for front-facing webcam & 6-DoF tracking: **`PENG`**, **`I-FICB`**, **`S-FICB`**, and **`FEM`**, while keeping **`hip_v2.glb`** (`7.6 MB`) cached offline.
- **Extended Acoustic Physics & Third `L15-7` Hockey-Stick Array (`src/tissues.ts`, `src/anatomy.ts`, `src/usSim.ts`, `src/labelmap.ts`, `src/main.ts`):**
  - Added `MODEL.LUNG` (`10`), `MODEL.AIRWAY` (`11`), and `MODEL.GLAND` (`12`) micro-scatter models producing horizontal A-line pleural reverberations, respiratory sliding shimmer on `SCB`/`CCB` (gated by GPU frame budget), tracheal air reverberation artifact, homogeneous thyroid parenchyma, and hypoechoic proximal oligofascicular C5–C7 nerve roots.
  - Added `PROBES.hockey` (`13.0 MHz`, `2.5 cm` footprint width) with bespoke 3D hockey-stick transducer geometry (`src/probe.ts`) and dynamic `LabelMap.setEntries` / `USSim.updatePod` switching without GPU target leaks.
- **Dynamic Right ↔ Left Laterality Switch (`#sideBtn` in `src/main.ts`):**
  - Dynamically mirrors the active pod's X geometry, surface normals, fiber tangent UVs (`uv.x`), triangle winding order (preserving `LabelMap` `gl_FrontFacing` containment with determinant `+1`), world offset, and ultrasound screen orientation (`MEDIAL`/`LATERAL`) in real time with zero duplicate GLBs stored.
- **Pre-Scan Patient Positioning & 6-DoF ToF Calibration Sync (`src/regions.ts`, `src/main.ts`, `src/phoneProbe.ts`, `scripts/build_phone_companion.py`, `src/bodyScan.ts`):**
  - Added a persistent `#posBanner` warning card on desktop, `.pp-pos-box` inside `Phone & Vision`, and `#arPosGuide` on the mobile WebXR ARCore companion synced over `BroadcastChannel` and PeerJS (`host_cal_guide`) **before** starting 6-DoF ToF calibration (e.g., *Abduct Arm 90° + Flex Elbow 90° BEFORE Calibration* for `AXB`, *Turn Head 35° Contralaterally* for `ISB`).
  - Generalized `HostPhoneTracker.handleXr6Dof` and `BodyHipMapper.projectToActiveSkin` across both upper-body (`Sternal Notch → Right/Left Acromion or Coracoid Process`) and pelvic (`Right/Left ASIS → Pubic Symphysis`) workflows, including upper-body neck/clavicle/axilla AR skeleton overlays (`drawBodyAROverlay`).
- **Offline `ServiceWorker` PWA Cache + Complete Whole-Body Standalone HTML (`public/sw.js`, `scripts/build_standalone.py`):**
  - Added `public/sw.js` (`sonobody-v1.0.0`) caching all 3 GLBs (`body_shell.glb`, `neck_bp_v1.glb`, `hip_v2.glb`), manifests, MediaPipe runtime, and companion HTML (`✓ Offline Ready`).
  - Updated `scripts/build_standalone.py` and `⬇ Save HTML` to bundle all pods (`body_shell`, `neck_bp_v1`, `hip_v2`) into a single self-contained `dist/sonobody.html` (`12.78 MB`) that runs 100% offline.

---

### Prior Foundation (`sonopelvis-v2` Lineage)
Built atop the validated GPU acoustic engine, flipped anti-bloom `#d4dae0` S25 companion UI, unit-quaternion SLERP IMU smoothing, `1280×720` / `360×360` ROI ArUco detection, Chrome WebXR ARCore 6-DoF Modes A & B, and hang-free MediaPipe Full Web Worker developed in [`sonopelvis-v2` (`v1.0.0`–`v2.6.0`)](https://github.com/sgeoffreycctang/sonopelvis-v2/tags).
