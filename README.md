# SonoBody

**Physics-Based Whole-Body 3D Regional Sonoanatomy Simulator with Dynamic Left/Right Mirroring, Pre-Scan 6-DoF Calibration & Smartphone USG Probe Fusion**

[![Latest Release](https://img.shields.io/badge/release-v3.1.0-49b6ff?style=flat-square)](https://github.com/sgeoffreycctang/sonobody/releases/latest)
[![Live Simulator](https://img.shields.io/badge/live_simulator-GitHub_Pages-ff8a3d?style=flat-square)](https://sgeoffreycctang.github.io/sonobody/)
[![Standalone Whole-Body HTML](https://img.shields.io/badge/offline_HTML-14.5_MB_whole--body-3ef095?style=flat-square)](https://sgeoffreycctang.github.io/sonobody/sonobody.html)
[![Changelog](https://img.shields.io/badge/docs-CHANGELOG-8d99a6?style=flat-square)](./CHANGELOG.md)

---

## Launch Latest Release (`v3.1.0`)

All hosted HTML links always point to the **latest tagged release** ([`v3.1.0`](https://github.com/sgeoffreycctang/sonobody/releases/tag/v3.1.0)), while milestone snapshots remain preserved under [**GitHub Tags & Releases**](https://github.com/sgeoffreycctang/sonobody/tags):

- **Live Streaming Web Simulator (PWA + Offline Cache):** <https://sgeoffreycctang.github.io/sonobody/>
- **Complete Whole-Body Offline Single-File HTML (`sonobody.html`, `14.53 MB`):** <https://sgeoffreycctang.github.io/sonobody/sonobody.html>
- **Smartphone USG Probe Companion (`sonobody_phone_probe.html` — WebXR 6-DoF + Gyro + AR):** <https://sgeoffreycctang.github.io/sonobody/sonobody_phone_probe.html>
- **Release History & Changelog:** [`CHANGELOG.md`](./CHANGELOG.md) · [Tagged Releases](https://github.com/sgeoffreycctang/sonobody/tags)

> **GitHub Repository Settings Note (First-Time Pages Setup):** If the GitHub Pages URL returns 404 right after initial push, open **Settings → Pages → Build and deployment** in [`sgeoffreycctang/sonobody`](https://github.com/sgeoffreycctang/sonobody/settings/pages) and set **Source: Deploy from a branch** → Branch **`gh-pages` / `(root)`**.

---

## Overview

**SonoBody** is a complete **GPU-accelerated Whole-Body 3D Regional & Chronic Pain Sonoanatomy Simulator** spanning **6 watertight regional anatomical pods** and **34 clinically calibrated ultrasound block protocols** built from full-body Z-Anatomy (`Startup.blend`).

Every anatomical structure across all six pods — bones, ribs, vertebrae, discs, muscles, fasciae, rectus sheaths, parietal pleura, lung lobes, peritoneum, thecal sac (CSF), spinal dura, paraneural sheaths, salivary glands, TMJ disc/capsule, vessels, and peripheral/cranial nerves — is processed into **zero-open-boundary watertight manifold meshes** (`open = 0`, `non-manifold = 0` verified by `pipeline/check_topology.py`, with extruded `0.3–1.0 mm` fasciae/pleura/capsules and full 3D vertex fibre UVs) for artefact-free WebGL2 RF ultrasound slicing.

Clicking **`⇄ Right Side / Left Side`** mirrors the active regional 3D pod geometrically (vertices, normals, fiber orientation UVs, and triangle winding) so you can practice bilateral scanning from a single compact asset bundle — and clicking **`⬇ Save HTML`** downloads the **complete 6-pod whole-body standalone file (`sonobody.html`, `14.53 MB`)** with all seven embedded models (`body_shell.glb` + all 6 regional GLBs) for zero-internet workshops.

---

## Core Capabilities

### 1. Whole-Body 6-Pod Architecture & Offline Streaming (`src/regions.ts`, `public/sw.js`)
- **`🧍 Body` Overview (`body_shell.glb`, `305 KB`):** Displays the full Z-Anatomy skeleton (`34,999` tris), translucent lungs (`5,999` tris), and skin silhouette (`28,000` tris) with live mounted regional pods across Head/Craniofacial, Neck/BP, Thorax/Abdomen, Lumbar Spine/Sacrum, Hip/Pelvis, and Lower Limb.
- **On-Demand Pod Streaming + `ServiceWorker` PWA Cache (`sw.js`, `sonobody-v3.1.0`):** Boots rapidly onto **Neck · BP** while caching `body_shell.glb`, all 6 regional GLBs, MediaPipe models, and smartphone companion files for offline use (`✓ Offline Ready`).
- **Dynamic `⇄ Right Side` / `⇄ Left Side` Mirroring:** Mirrors mesh vertices, surface normals, muscle/nerve fiber directions, GPU `LabelMap` winding, camera vectors, and ultrasound lateral markers dynamically with zero duplicate geometry.

### 2. Complete Whole-Body Regional & Pain Curriculum (`34` Live Presets — Views First; Needle Optional & Off by Default)

#### Pod 0: Head & Craniofacial (`78` watertight structures, `0.85 MB`)
| Preset | Clinical Procedure | Array | Key Sonographic Landmarks & Procedural Focus |
| :--- | :--- | :---: | :--- |
| **GON** | Greater Occipital Nerve (C2) | `L12-5` Linear | **C2 bifid spinous process** & arch oblique scan showing **greater occipital nerve** in the fascial plane between **semispinalis capitis** and **obliquus capitis inferior** above **vertebral artery**. |
| **SON** | Supraorbital & Supratrochlear n. | `L15-7` Hockey | Superior orbital rim scan (`2 mm` light touch) highlighting focal break at the **supraorbital notch** with **supraorbital & supratrochlear nerves/arteries** deep to **frontalis**. |
| **ION** | Infraorbital Nerve Block | `L15-7` Hockey | Anterior maxillary transverse scan below infraorbital rim locating the **infraorbital foramen** where **infraorbital n. & a.** emerge beneath **levator labii superioris** & **orbicularis oculi**. |
| **MN** | Mental Nerve Block | `L15-7` Hockey | Premolar mandibular cortex scan locating the **mental foramen** cleft where **mental nerve & artery** exit deep to **depressor anguli oris**. |
| **V2/PPF** | Maxillary Nerve (V2) / PPF Block | `C5-2` Convex | Infrazygomatic coronoid-notch deep window past **lateral pterygoid plate**, **masseter**, and **maxillary artery** into the **pterygopalatine fossa** containing **maxillary nerve (V2)**. |
| **TMJ/ATN** | TMJ & Auriculotemporal Nerve | `L12-5` Linear | Preauricular scan directly anterior to tragus framing **mandibular condyle** & **temporal glenoid fossa** cradling the **TMJ disc** inside thickened hyperechoic **TMJ capsule** (`0.70 mm`), beside **superficial temporal a.** & **auriculotemporal nerve**. |
| **PAROTID** | Parotid Gland, SMAS & Facial n. | `L12-5` Linear | Fine homogeneous echogenic **parotid gland** beneath **SMAS fascia** overlapping **masseter** & **mandibular ramus**, with intraparotid **facial nerve** superficial to **retromandibular vein** & **ECA**. |
| **SUBMAND** | Submandibular Gland & Facial a. | `L12-5` Linear | Submandibular triangle oblique scan showing encapsulated **submandibular gland** nested beside **facial artery/vein**, **mylohyoid sling**, **digastric**, **lingual n.**, and **hypoglossal n.** |

#### Pod 1: Neck, Brachial Plexus & Shoulder (`180` watertight structures, `4.73 MB`)
| Preset | Clinical Procedure | Array | Key Sonographic Landmarks & Procedural Focus |
| :--- | :--- | :---: | :--- |
| **ISB** | Interscalene Brachial Plexus | `L12-5` Linear | **MEDIAL Left / LATERAL Right** view: sternocleidomastoid, compressible oval **IJV**, pulsatile **common carotid a.** & **thyroid gland** medially → stacked hypoechoic **C5–C7 roots** ("traffic-light" sign, `-11` to `-16 dB` below fat) nestled between contrasting **anterior & middle scalene** deep to **prevertebral fascia**. |
| **STB** | Superior Trunk Block | `L12-5` Linear | **Superior trunk** coalescence beneath **omohyoid** and prevertebral fascia proximal to **suprascapular nerve** takeoff. |
| **SCB** | Supraclavicular Brachial Plexus | `L12-5` Linear | Pulsatile **subclavian artery** resting beside bright **1st rib** above razor-smooth **parietal pleura** & dark **aerated lung (A-lines)**; target "corner pocket" superolateral to artery. |
| **CCB** | Costoclavicular / Infraclavicular BP | `L12-5` Linear | **Lateral, posterior & medial cords** grouped lateral to **axillary artery & vein** deep to **subclavius** & **clavipectoral fascia** above **2nd rib & pleura**. |
| **AXB** | Axillary Brachial Plexus | `L12-5` Linear | **Axillary artery** & veins surrounded by **median, ulnar & radial nerves** (`60 mm` window) plus **musculocutaneous nerve** between **biceps** and **coracobrachialis**. |
| **SCP** | Superficial Cervical Plexus | `L15-7` Hockey | Posterior border of **SCM** at C4 level where superficial cervical plexus emerges beneath **investing cervical fascia** over **levator scapulae**. |
| **SSB** | Suprascapular Nerve (Superior Fossa) | `L12-5` Linear | **Suprascapular nerve & artery** on the concave **scapular** floor (`68 mm` window) deep to **trapezius** and **supraspinatus** beneath **superior transverse scapular ligament**. |

#### Pod 2: Thorax & Abdomen (`120` watertight structures, `1.88 MB`)
| Preset | Clinical Procedure | Array | Key Sonographic Landmarks & Procedural Focus |
| :--- | :--- | :---: | :--- |
| **PECS** | PECS I & II Pectoral Plane Block | `L12-5` Linear | **Pectoralis major**, **clavipectoral fascia**, **pectoral branch a.** & **medial/lateral pectoral nerves** (PECS I), **pectoralis minor**, **long thoracic n.**, and **serratus anterior** over **4th rib & parietal pleura** (PECS II deep plane). |
| **SAP** | Serratus Anterior Plane Block | `L12-5` Linear | Mid-axillary oblique scan showing **latissimus dorsi** tapering over **serratus anterior**, **thoracodorsal n.**, **long thoracic n.**, **5th–6th ribs**, intercostals, and sliding **parietal pleura**. |
| **ESP** | Thoracic Erector Spinae Plane (T5) | `L12-5` Linear | **Trapezius**, **rhomboid major**, and **erector spinae** overlying the flat squared **T5 transverse process**, **thoracic dorsal rami**, and **5th rib** above **parietal pleura**. |
| **TAP** | Transversus Abdominis Plane | `L12-5` Linear | Mid-axillary 3-muscle abdominal triad: **external oblique**, **internal oblique**, and **transversus abdominis** (with intercostal/iliohypogastric nerves) above **transversalis fascia & peritoneum**. |
| **RSB** | Rectus Sheath Block | `L12-5` Linear | Biconvex **rectus abdominis** bounded by **anterior rectus sheath**, **linea alba**, **superior epigastric a./v.**, **anterior cutaneous nerves**, and bright **posterior rectus sheath & peritoneum**. |
| **QLB** | Quadratus Lumborum ("Shamrock") | `C5-2` Convex | L3 flank **"Shamrock sign"**: hyperechoic **L3 transverse process** surrounded by **quadratus lumborum** (lat), **erector spinae** (post), and **psoas major** (ant) wrapped in **thoracolumbar fascia**. |

#### Pod 3: Lumbar Spine & Chronic Pain (`91` watertight structures, `0.98 MB`)
| Preset | Clinical Procedure | Array | Key Sonographic Landmarks & Procedural Focus |
| :--- | :--- | :---: | :--- |
| **NEUR** | Lumbar Neuraxial (PSO) Scan | `C5-2` Convex | Paramedian sagittal oblique **"sawtooth" L3–L4 laminae** opening to hyperechoic **ligamentum flavum + spinal dura (Posterior Complex)**, anechoic **thecal sac (CSF)** containing **cauda equina**, and **anterior complex (PLL)**. |
| **L-MBB** | Lumbar Medial Branch Block | `C5-2` Convex | Transverse **"step-down" groove** between **L5 superior articular process** & **L5 TP** housing the **L4 medial branch** (and dorsal ramus articular branches) deep to **multifidus**. |
| **SIJ** | Sacroiliac Joint Injection | `C5-2` Convex | **Posterior sacroiliac & interosseous ligaments** bridging the cleft between **PSIS (ilium)** and **dorsal sacrum** with **S1–S3 lateral branches** beneath **gluteus maximus**. |
| **CAUDAL** | Caudal Epidural Sacral Hiatus | `L12-5` Linear | Classic **"frog sign"**: twin sacral cornua bridged superficially by taut **sacrococcygeal ligament** above **cauda equina** and hyperechoic dorsal **sacral floor**. |

#### Pod 4: Hip & Pelvis (`154` watertight structures, `3.44 MB`)
| Preset | Clinical Procedure | Array | Key Sonographic Landmarks & Procedural Focus |
| :--- | :--- | :---: | :--- |
| **PENG** | Pericapsular Nerve Group Block | `C5-2` Convex | Superior pubic ramus from **AIIS** to **iliopubic eminence (IPE)** with **psoas tendon** deep to iliopsoas and **hip articular branches**, lateral to **femoral nerve & vessels**. |
| **I-FICB** | Infra-Inguinal Fascia Iliaca | `L12-5` Linear | Inguinal crease (**femoral a./v.** & **femoral nerve** separated `13.5 mm` laterally) sliding beneath `0.64 mm` **fascia iliaca** over **iliacus** and **sartorius**. |
| **S-FICB** | Supra-Inguinal Fascia Iliaca | `L12-5` Linear | Classic **"bowtie" sign**: **internal oblique** (cranially), **sartorius** (caudally), and **DCIA** superficial to **fascia iliaca** over **iliacus** with **lateral femoral cutaneous n.** medial to **ASIS**. |
| **FEM** | Femoral Nerve Block | `L12-5` Linear | Crisp wedge-shaped hyperechoic **femoral nerve** (`13.5 mm` lateral to pulsatile **femoral artery**) beneath thickened **fascia lata** (`0.98 mm`) & **fascia iliaca** (`0.64 mm`) in the inguinal crease. |

#### Pod 5: Lower Limb — Thigh, Knee & Ankle (`94` watertight structures, `1.28 MB`)
| Preset | Clinical Procedure | Array | Key Sonographic Landmarks & Procedural Focus |
| :--- | :--- | :---: | :--- |
| **ACB** | Adductor Canal Block | `L12-5` Linear | Boat-shaped **sartorius** above **vastoadductor membrane** between **vastus medialis** & **adductors**, enclosing resolved **saphenous nerve**, **nerve to vastus medialis**, and **femoral a./v.** |
| **POP** | Popliteal Sciatic Nerve | `L12-5` Linear | **Tibial** & **common fibular nerves** bifurcating inside shared **Vloka paraneural sheath** between **biceps femoris** and **semimembranosus** superficial to **popliteal a./v.** |
| **iPACK** | Posterior Knee Capsule (iPACK) | `C5-2` Convex | Interspace between **distal femur cortex / posterior knee capsule** (with **genicular nerves**) deeply and **popliteal artery, vein & tibial nerve** superficially. |
| **PTN** | Ankle Posterior Tibial Nerve | `L15-7` Hockey | Posteromedial retromalleolar groove beneath **flexor retinaculum**: **tibial nerve** right behind **posterior tibial artery/veins** ("Tom, Dick And Very Nervous Harry"). |
| **DPN** | Ankle Deep Peroneal Nerve | `L15-7` Hockey | Anterior ankle crease beneath **extensor retinaculum** between **tibialis anterior** & **EHL**, showing **deep fibular nerve** beside **anterior tibial artery** atop **distal tibia & talus**. |

### 3. Physics-Based WebGL2 B-Mode Ultrasound Engine (`src/usSim.ts`, `src/tissues.ts`, `src/labelmap.ts`, `src/display.ts`)
- **Two-Stage Plane-Space RF Pipeline & Nonzero-Winding Slicer (`LabelMap`, `512×512`):** Renders 3 elevation slices (`-dE, +dE, 0`) via nonzero-winding stencil containment (`BackSide` color pass, eliminating multi-component foramen/lung blowout artifacts) with full 3D vertex fibre UVs (`gltfpack -kv -vtf`, `414` fibrous primitives) feeding directional perimysial septa, anisotropic Worley fascicles, trabecular bone texture, and sub-texel `ln Z` gradients.
- **Calibrated Power-Mean Spatial Compounding (`compoundMode = 'medium'` default):** Combines 3 steered transmit/receive angles on linear/hockey & convex probes using $p = 1.35$ power-mean compounding with `0.94` Rayleigh normalization (empirically selected over `off` and `high` against a 36-image open-source clinical corpus to suppress flat 3-tone averaging while smoothing speckle variance).
- **Analytic Pleural Reflector, Interface Loss & Clinical S-Curve LUT (`PLEURA_FS`, `TRANSMIT_FS`, `display.ts`):** Dedicated 1D ray-marching locates sub-sample pleural/tracheal interfaces gated by bone shadows, rendering crisp sliding pleural specular lines and `k·d_p` A-line reverberations, alongside S-curve display tone-mapping (`-3.0 dB` net log-compression floor, `0.09` noise shoulder, `1.62` steep midtone gamma, `0.38` highlight compression).
- **Calibrated Tissue Acoustics & GPU Debug Views:** Calibrated against user clinical scans and `corpus_stats.json` (median `52.2` vs corpus `55.8`, `tone:texture = 1.61` vs `2.38`, `H/V = 2.15` vs `2.19`); `window.__SP_APP.debug` exposes `impedance`, `atten`, `reflectivity`, `fibre`, `lamella`, and 16-bit `label` views alongside `scripts/verify_us_quality.py`.
- **Triple Transducer Support & 4 Synchronized Display Modes:** **`C5-2` (`4.0 MHz` Curvilinear)**, **`L12-5` (`10.0 MHz` Linear)**, and **`L15-7` (`13.0 MHz` Hockey-Stick)** across `SONO`, `ANATOMY`, `OVERLAY`, and `SPLIT`, with real-time anatomical labels, optional **`✂ Cross-Section Cut`**, and optional **`Block Needle` + `Injectate`** (off by default).

### 4. Pre-Scan Patient Positioning & Smartphone 6-DoF Probe Fusion
- **Position-First Workflow (`#posBanner`, `.pp-pos-box`, `#arPosGuide`):** Non-neutral procedures automatically display positioning warnings **before** 6-DoF ToF calibration on both desktop and paired smartphone across all 6 pods.
- **Dynamic 2-Point 6-DoF ToF Calibration (`host_cal_guide`):**
  - *Head & Craniofacial:* **`Tap 1: Nasion / Glabella → Tap 2: Right/Left Mastoid / Tragus`**.
  - *Neck / BP / Shoulder:* **`Tap 1: Sternal Notch → Tap 2: Right/Left Acromion`** (or **`Coracoid Process`** for `AXB`).
  - *Thorax & Abdomen:* **`Tap 1: Xiphoid → Tap 2: Right/Left ASIS`**.
  - *Spine & Chronic Pain:* **`Tap 1: Right/Left PSIS → Tap 2: L3 Spinous`**.
  - *Hip & Pelvis:* **`Tap 1: Right/Left ASIS → Tap 2: Pubic Symphysis`**.
  - *Lower Limb:* **`Tap 1: Right/Left Med. Fem. Condyle → Tap 2: Right/Left Med. Malleolus`**.
- **Flipped Anti-Bloom Smartphone Companion (`sonobody_phone_probe.html`):** Thumb controls on top, soft-white `#d4dae0` ArUco markers flush at the bottom charging-port contact edge, `60 Hz` `RelativeOrientationSensor` + quaternion SLERP, WebXR ARCore 6-DoF Modes A & B, wake lock, and 1.2s hold-to-unlock shield.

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
│   ├── main.ts                    # 6-pod streaming loader, R↔L geometry mirroring, UI & render loop
│   ├── regions.ts                 # 6-pod BodyRegionId registry, pod offsets, layer configs & positioning
│   ├── probe.ts                   # 34 core regional block presets, L15-7/L12-5/C5-2 geometry & Pose solver
│   ├── usSim.ts                   # Two-stage plane-space RF engine + spatial compounding + analytic pleura
│   ├── tissues.ts                 # Physically calibrated tissue table across head/face, neck, thorax, spine, hip & lower limb
│   ├── labelmap.ts / anatomy.ts   # Nonzero-winding stencil LabelMap slicer & Meshopt GLB loader
│   ├── bodyScan.ts                # 6-region body skeleton CV mapper & clinical zone classifier
│   └── phoneProbe.ts              # Host tracker, region context broadcast & multi-region WebXR 6-DoF
├── pipeline/                      # Parameterized Z-Anatomy extraction, authoring & calibration suite
│   ├── build_body_shell.py        # Builds full-body mannequin context shell (body_shell.glb)
│   ├── catalog/extract/author/process_pod.py  # Parameterized Stage 1 & 2 pod builder + gltfpack driver
│   ├── check_topology.py          # Strict manifold CI gate (0 open, 0 non-manifold edges, positive vol)
│   └── calibrate_presets.py       # Geometric skin-anchor & slice-hit verifier for all 34 presets
├── public/
│   ├── models/                    # body_shell.glb + all 6 compressed regional GLBs & JSON manifests
│   ├── mediapipe/                 # Local WASM runtime + pose_landmarker_full.task & lite.task
│   ├── sw.js                      # Offline Service Worker cache (sonobody-v3.1.0, network-first HTML)
│   └── sonobody_phone_probe.html  # Standalone smartphone companion probe
├── scripts/
│   ├── build_phone_companion.py   # Builds sonobody_phone_probe.html & HTTPS drop zips
│   ├── build_standalone.py        # Packs entire 6-pod whole-body app into 14.53 MB HTML
│   └── verify_us_quality.py       # Automated quantitative & corpus US quality gate
└── serve_https.py                 # Optional local offline LAN Wi-Fi HTTPS relay server
```

### Build From Source
```bash
npm install
npx tsc --noEmit && npm run build

# Rebuild smartphone USG probe companion HTML + HTTPS drop zip
python3 scripts/build_phone_companion.py

# Rebuild complete 6-pod whole-body single-file offline bundle (dist/sonobody.html)
python3 scripts/build_standalone.py
```

---

## Releases & Changelog

- **Latest Release:** [`v3.1.0`](https://github.com/sgeoffreycctang/sonobody/releases/tag/v3.1.0) *(linked directly from the live app badge and `⬇ Save HTML` whole-body export)*
- **All Tags:** <https://github.com/sgeoffreycctang/sonobody/tags>
- **Detailed Release Notes:** See [**`CHANGELOG.md`**](./CHANGELOG.md)
