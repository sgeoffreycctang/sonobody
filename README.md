# SonoBody

**Physics-Based Whole-Body 3D Regional Sonoanatomy Simulator with Dynamic Left/Right Mirroring, Pre-Scan 6-DoF Calibration & Smartphone USG Probe Fusion**

[![Latest Release](https://img.shields.io/badge/release-v1.1.2-49b6ff?style=flat-square)](https://github.com/sgeoffreycctang/sonobody/releases/latest)
[![Live Simulator](https://img.shields.io/badge/live_simulator-GitHub_Pages-ff8a3d?style=flat-square)](https://sgeoffreycctang.github.io/sonobody/)
[![Standalone Whole-Body HTML](https://img.shields.io/badge/offline_HTML-14.6_MB_whole--body-3ef095?style=flat-square)](https://sgeoffreycctang.github.io/sonobody/sonobody.html)
[![Changelog](https://img.shields.io/badge/docs-CHANGELOG-8d99a6?style=flat-square)](./CHANGELOG.md)

---

## Launch Latest Release (`v1.1.2`)

All hosted HTML links always point to the **latest tagged release** ([`v1.1.2`](https://github.com/sgeoffreycctang/sonobody/releases/tag/v1.1.2)), while milestone snapshots remain preserved under [**GitHub Tags & Releases**](https://github.com/sgeoffreycctang/sonobody/tags):

- **Live Streaming Web Simulator (PWA + Offline Cache):** <https://sgeoffreycctang.github.io/sonobody/>
- **Complete Whole-Body Offline Single-File HTML (`sonobody.html`, `14.56 MB`):** <https://sgeoffreycctang.github.io/sonobody/sonobody.html>
- **Smartphone USG Probe Companion (`sonobody_phone_probe.html` — WebXR 6-DoF + Gyro + AR):** <https://sgeoffreycctang.github.io/sonobody/sonobody_phone_probe.html>
- **Release History & Changelog:** [`CHANGELOG.md`](./CHANGELOG.md) · [Tagged Releases](https://github.com/sgeoffreycctang/sonobody/tags)

> **GitHub Repository Settings Note (First-Time Pages Setup):** If the GitHub Pages URL returns 404 right after initial push, open **Settings → Pages → Build and deployment** in [`sgeoffreycctang/sonobody`](https://github.com/sgeoffreycctang/sonobody/settings/pages) and set **Source: Deploy from a branch** → Branch **`gh-pages` / `(root)`**.

---

## Overview

**SonoBody** expands our GPU-accelerated 3D sonoanatomy & ultrasound physics engine from a single joint (`sonopelvis-v2`) into a **modular whole-body regional anesthesia training platform** built from full-body Z-Anatomy (`Startup.blend`).

Why start with **Neck, Brachial Plexus & Shoulder** alongside core anterior **Hip & Pelvis** views?  
Upper-body webcam CV naturally frames the head, neck, sternum, clavicles, and shoulders right above a laptop screen — giving crisp skeletal lock and easy self-scanning — while core anterior hip blocks work cleanly seated or semi-reclined. Posterior chronic pain and lower-limb procedures (which are harder to capture on a single front-facing webcam) are organized into Phase 3 on the roadmap.

Clicking **`⇄ Right Side / Left Side`** mirrors the active regional 3D pod geometrically (vertices, normals, fiber orientation UVs, and triangle winding) so you can practice bilateral scanning from a single compact asset bundle — and clicking **`⬇ Save HTML`** downloads the **complete whole-body standalone file (`sonobody.html`, `14.56 MB`)** with all models embedded for zero-internet workshops.

---

## Core Capabilities

### 1. Whole-Body Modular Pod Architecture & Offline Streaming (`src/regions.ts`, `public/sw.js`)
- **`🧍 Whole Body` Overview (`body_shell.glb`, `305 KB`):** Displays the full Z-Anatomy skeleton (`34,999` tris), translucent lungs (`5,999` tris), and skin silhouette (`28,000` tris) with live mounted regional pods.
- **On-Demand Pod Streaming + `ServiceWorker` PWA Cache (`sw.js`):** Boots rapidly onto **Neck · BP** while caching all 3 GLBs (`body_shell.glb`, `neck_bp_v1.glb`, `hip_v2.glb`), MediaPipe models, and phone companion files for full offline repeatability (`✓ Offline Ready`).
- **Dynamic `⇄ Right Side` / `⇄ Left Side` Mirroring:** Mirrors mesh vertices, surface normals, muscle/nerve fiber directions, triangle winding (preserving GPU `LabelMap` interior tests), camera vectors, and ultrasound lateral markers dynamically with zero extra disk footprint.

### 2. Core Regional Block Curriculum (`11` Live Presets — Views First; Needle Optional & Off by Default)

#### Pod 1: Neck, Brachial Plexus & Shoulder (`173` watertight structures, `4.9 MB`)
| Preset | Clinical Procedure | Array | Key Sonographic Landmarks & Procedural Focus |
| :--- | :--- | :---: | :--- |
| **ISB** | Interscalene Brachial Plexus | `L12-5` Linear | Step 1 medial scout (**trachea, thyroid gland & isthmus, round carotid a., oval IJV & cervical LN** beneath **SCM**) → Target stacked round hypoechoic **C5, C6, C7 roots** ("traffic-light" sign) between **anterior & middle scalene** deep to **prevertebral fascia**. |
| **STB** | Superior Trunk Block | `L12-5` Linear | **Superior trunk** coalescence beneath **omohyoid** and prevertebral fascia just proximal to **suprascapular nerve** takeoff. |
| **SCB** | Supraclavicular Brachial Plexus | `L12-5` Linear | Pulsatile **subclavian artery** resting beside bright **1st rib** above shimmering **parietal pleura** & **aerated lung (A-lines)**; target "corner pocket" superolateral to artery. |
| **CCB** | Costoclavicular / Infraclavicular BP | `L12-5` Linear | **Lateral, posterior & medial cords** tightly grouped lateral to **axillary artery & vein** deep to **subclavius** & **clavipectoral fascia** above **2nd rib & pleura**. |
| **AXB** | Axillary Brachial Plexus | `L12-5` Linear | **Brachial artery** & veins surrounded by **median, ulnar, radial nerves** plus **musculocutaneous nerve** between **biceps** and **coracobrachialis**. |
| **SCP** | Superficial Cervical Plexus | `L15-7` Hockey | Posterior border of **SCM** at C4 level where superficial cervical plexus emerges beneath **investing cervical fascia** over **levator scapulae**. |
| **SSB** | Suprascapular Nerve (Superior Fossa) | `L12-5` Linear | **Suprascapular nerve & artery** on the concave **scapular** floor deep to **trapezius** and **supraspinatus** beneath superior transverse scapular ligament. |

#### Pod 2: Hip & Pelvis — Core Supine / Anterior Blocks (`154` structures, `7.6 MB`)
| Preset | Clinical Procedure | Array | Key Sonographic Landmarks & Procedural Focus |
| :--- | :--- | :---: | :--- |
| **PENG** | Pericapsular Nerve Group Block | `C5-2` Convex | Superior pubic ramus from **AIIS** to **iliopubic eminence (IPE)** with **psoas tendon** deep to iliopsoas, lateral to **femoral nerve & vessels**. |
| **I-FICB** | Infra-Inguinal Fascia Iliaca | `L12-5` Linear | Inguinal crease (**femoral a./v./n.**) sliding laterally under **fascia iliaca** over **iliacus** and **sartorius**. |
| **S-FICB** | Supra-Inguinal Fascia Iliaca | `L12-5` Linear | Classic **"bowtie" sign**: **internal oblique** (cranially), **sartorius** (caudally), and **DCIA** superficial to **fascia iliaca** over **iliacus** medial to **ASIS**. |
| **FEM** | Femoral Nerve Block | `L12-5` Linear | Crisp wedge-shaped **femoral nerve** lateral to pulsatile **femoral artery** beneath fascia lata & fascia iliaca in the inguinal crease. |

#### Upcoming Modules Roadmap (`UPCOMING_REGIONS`)
- **Phase 2:** Thorax & Abdomen (*PECS I/II, SAP, ESP, TAP, Rectus Sheath, Quadratus Lumborum*)
- **Phase 3:** Spine, Chronic Pain & Lower Limb (*Lumbar Neuraxial, Facet/MBB, SIJ, Posterior Blocks, Adductor Canal, Popliteal Sciatic, iPACK, Ankle*)

### 3. Physics-Based WebGL2 B-Mode Ultrasound Engine (`src/usSim.ts`, `src/tissues.ts`, `src/labelmap.ts`, `src/display.ts`)
- **5-Stage RF Beam-Space Convolution (`448 × 1024`) with Off-Plane Phantom Rejection (`zDist < 6 mm`):** 3D organic domain-warped (`warp3`) wavy perimysial microstructure, 8-tap Sobel specular reflection with lateral vessel-wall dropout, cumulative two-way attenuation, pitch-aware dynamic focal PSF, and normalized Gabor pulse envelope (`-69 dB` display noise floor).
- **Nerve, Root & Sheath Fidelity:** Dedicated `MODEL.FASCIA = 14` isotropic cross-woven collagen sheets (zero hollow tram-track fasciae), 360° collagenous epineurial collars (`epiW`) + paraneural stroma halos (`isNerveAt`) around nerves, solid hypoechoic `C5–C7` proximal spinal roots (`MODEL.ROOT = 13`), oligofascicular "bunch of grapes" trunks, and crisp cylindrical honeycomb peripheral nerves.
- **Triple Transducer Support:** Switch seamlessly between **`C5-2` (`4.0 MHz` Curvilinear)**, **`L12-5` (`10.0 MHz` Linear)**, and **`L15-7` (`13.0 MHz` Hockey-Stick)**.
- **Clinical Cervical & Thoracic Tissue Physics:** Calibrated echogenicity hierarchy across anechoic `IJV`/`CCA` lumens (`p50 = 0.00`), hypoechoic `C5–C7` roots with bright 360° epineurium, cervical lymph nodes (`LN`), dark hypoechoic `SCM`/scalene muscle fascicles, homogeneous ground-glass `Thyroid gland` + isthmus (`MODEL.GLAND = 12`), semicircular `Trachea` air-mucosa reverberation (`MODEL.AIRWAY = 11`), and pleural **A-line reverberation & sliding shimmer** (`MODEL.LUNG = 10`).
- **4 Synchronized Display Modes:** `SONO`, `ANATOMY`, `OVERLAY`, and `SPLIT`, with real-time anatomical labels, optional **`✂ Cross-Section Cut`**, and optional **`Block Needle` + `Injectate`** (off by default).

### 4. Pre-Scan Patient Positioning & Smartphone 6-DoF Probe Fusion
- **Position-First Workflow (`#posBanner`, `.pp-pos-box`, `#arPosGuide`):** Non-neutral procedures automatically display positioning warnings **before** 6-DoF ToF calibration on both desktop and paired smartphone (`e.g., AXB: Abduct Arm 90° + Flex Elbow 90° BEFORE Tap 1 → Tap 2`, `ISB: Turn Head 35° Contralaterally`, `SSB: Place Scanned Hand on Opposite Shoulder`).
- **Dynamic 2-Point 6-DoF ToF Calibration (`host_cal_guide`):**
  - *Neck/BP/Shoulder:* **`Tap 1: Sternal Notch → Tap 2: Right/Left Acromion`** (or **`Coracoid Process`** for `AXB`).
  - *Hip/Pelvis:* **`Tap 1: Right/Left ASIS → Tap 2: Pubic Symphysis`**.
- **Flipped Anti-Bloom Smartphone Companion (`sonobody_phone_probe.html`):** Thumb controls on top, soft-white `#d4dae0` ArUco markers flush at the bottom charging-port contact edge, `60 Hz` `RelativeOrientationSensor` + quaternion SLERP, WebXR ARCore 6-DoF Modes A & B, wake lock, and 1.2s hold-to-unlock shield.
- **Upper-Body & Pelvic Webcam CV (`src/bodyScan.ts`):** Off-main-thread MediaPipe Full Worker (`src/poseWorker.ts`) with `1280×720` webcam capture (`360×360` native ArUco ROI cropping), synthesized neck/clavicle/axilla overlays for `neck_bp`, pelvic/inguinal bars for `hip`, and **`🔒 Lock Skeleton` (`[L]`)**.

---

## Quick Start & Controls

- **Orbit vs. Move Probe (`[P]`):** Toggle between 3D camera orbit and dragging the probe directly on the patient's skin.
- **Keyboard Shortcuts While Scanning:**
  - **`[W/A/S/D]` or Arrow keys** — Slide / Shift probe along scan axes
  - **`[Q/E]` / `[R/F]`** — Rotate / Tilt probe
  - **`[L]`** — Lock / Unlock synthesized body skeleton in Body Cam mode
  - **`[T]`** — Tare / zero gyroscope orientation
  - **`[Space]`** *(hold)* — Clutch (reposition probe hand cleanly)
  - **`[P]`** — Toggle 3D Orbit / Move Probe mode

---

## Project Structure & Local Build

```text
sonobody/
├── index.html                     # Whole-body desktop UI shell (#regionTabs, #sideBtn, #posBanner)
├── src/
│   ├── main.ts                    # Multi-pod streaming loader, R↔L geometry mirroring, UI & render loop
│   ├── regions.ts                 # BodyRegionId registry, pod offsets, layer configs & positioning resolver
│   ├── probe.ts                   # 11 core regional block presets, L15-7/L12-5/C5-2 geometry & Pose solver
│   ├── usSim.ts                   # 5-stage WebGL2 B-mode RF simulator + 360-deg epineurium + solid fascia
│   ├── tissues.ts                 # Calibrated tissue table (LUNG=10, AIRWAY=11, GLAND=12, ROOT=13, FASCIA=14)
│   ├── labelmap.ts / anatomy.ts   # GPU slicer LabelMap (with out-of-plane zDist) & Meshopt GLB loader
│   ├── bodyScan.ts                # Upper-body neck/clavicle/axilla + bilateral hip skeleton CV mapper
│   ├── phoneProbe.ts              # Host tracker, region context broadcast & multi-region WebXR 6-DoF
│   └── ...                        # poseWorker.ts, aruco.ts, display.ts, qr.ts
├── pipeline/                      # Z-Anatomy extraction, sculpting, fibre fields & AO bake scripts
│   ├── build_body_shell.py        # Builds full-body mannequin context shell (body_shell.glb)
│   └── catalog/extract/author/fill/process_neck_bp.py  # Builds 173-structure watertight neck_bp_v1.glb
├── public/
│   ├── models/                    # body_shell.glb (305K), neck_bp_v1.glb (4.9M), hip_v2.glb (7.6M) + JSON
│   ├── mediapipe/                 # Local WASM runtime + pose_landmarker_full.task & lite.task
│   ├── sw.js                      # Offline Service Worker cache (sonobody-v1.1.2, network-first HTML)
│   └── sonobody_phone_probe.html  # Standalone smartphone companion probe
├── scripts/
│   ├── build_phone_companion.py   # Builds sonobody_phone_probe.html & HTTPS drop zips
│   └── build_standalone.py        # Packs entire whole-body app + gzipped GLBs into 14.56 MB HTML
└── serve_https.py                 # Optional local offline LAN Wi-Fi HTTPS relay server
```

### Build From Source
```bash
npm install
npm run build

# Rebuild smartphone USG probe companion HTML + HTTPS drop zip
python3 scripts/build_phone_companion.py

# Rebuild complete whole-body single-file offline bundle (dist/sonobody.html)
python3 scripts/build_standalone.py
```

---

## Releases & Changelog

- **Latest Release:** [`v1.1.2`](https://github.com/sgeoffreycctang/sonobody/releases/tag/v1.1.2) *(linked directly from the live app badge and `⬇ Save HTML` whole-body export)*
- **All Tags:** <https://github.com/sgeoffreycctang/sonobody/tags>
- **Detailed Release Notes:** See [**`CHANGELOG.md`**](./CHANGELOG.md)
