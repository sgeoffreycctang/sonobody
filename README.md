# SonoBody

**Whole-Body Regional & Pain Ultrasound Simulator with Multi-Stage WebGL2 Physics, Pre-Bake Atlas Curves, Biomechanical Deformation & Smartphone Controller Fusion**

[![Version](https://img.shields.io/badge/version-v6.3.0-49b6ff?style=flat-square)](https://github.com/sgeoffreycctang/sonobody/releases/tag/v6.3.0)
[![Live Simulator](https://img.shields.io/badge/live_simulator-GitHub_Pages-ff8a3d?style=flat-square)](https://sgeoffreycctang.github.io/sonobody/)
[![Meshes](https://img.shields.io/badge/meshes-3,049_pod_+_12_shell_(0_defects)-3ef095?style=flat-square)](./docs/SOURCE_TO_RUNTIME_GEOMETRY.md)
[![Standalone Whole-Body HTML](https://img.shields.io/badge/offline_HTML-65.26_MB_whole--body-3ef095?style=flat-square)](https://sgeoffreycctang.github.io/sonobody/sonobody.html)
[![Clinical Status](https://img.shields.io/badge/clinical_review-pending-ffb347?style=flat-square)](./docs/CLINICAL_VALIDATION.md)
[![Changelog](https://img.shields.io/badge/docs-CHANGELOG-8d99a6?style=flat-square)](./CHANGELOG.md)

> **Education-Only, Adult Male Baseline & Controller Disclosure:** SonoBody (`v6.3.0`) is a synthetic **adult male baseline** simulation environment for regional anaesthesia and pain-medicine education (`0` female reproductive organs; female pelvic/breast organs planned as a future female pod variant). Smartphones, WebXR 6-DoF headsets/phones, ArUco targets, and webcams serve solely as **virtual probe pose controllers** slicing a synthetic 3D atlas — **not** volunteer imaging, **not** patient-specific anatomy, and **never** clinical guidance. WebXR supplies visual-inertial local 6-DoF pose (`WebXR VIO 6-DoF`, `depthSensing: "unavailable"` unless genuine `XRDepthInformation` frames arrive) rather than raw hardware Time-of-Flight depth. Physical device trials (`IMPLEMENTED — HARDWARE VALIDATION PENDING`) and blinded clinician validation (`IMPLEMENTED — CLINICAL VALIDATION PENDING`) remain outstanding.

---

## Launch Latest Release (`v6.3.0`)

All hosted HTML links track the **latest tagged release** ([`v6.3.0`](https://github.com/sgeoffreycctang/sonobody/releases/tag/v6.3.0)), while prior snapshots remain under [**GitHub Tags**](https://github.com/sgeoffreycctang/sonobody/tags):

- **Live Streaming Web Simulator (PWA + Offline Cache):** <https://sgeoffreycctang.github.io/sonobody/>
- **Complete Whole-Body Offline Single-File HTML (`sonobody.html`, `65.26 MB` SI / `62.239 MiB`):** <https://sgeoffreycctang.github.io/sonobody/sonobody.html>
- **Smartphone Probe Companion (`sonobody_phone_probe.html`, Showcase IMU+Webcam + Guided Onboarding + Optional WebXR VIO 6-DoF ARCore):** <https://sgeoffreycctang.github.io/sonobody/sonobody_phone_probe.html>
- **Release Tag & History:** [`v6.3.0`](https://github.com/sgeoffreycctang/sonobody/releases/tag/v6.3.0) · [`CHANGELOG.md`](./CHANGELOG.md) · **Pre-Bake Curve Field** (`neurovascular_curves_v5.json`, `964` structures / `2,158` splines) · **PWA Manifest** (`31` files / `22` precached, `v6.3.0`)

---

## Documentation Index (`v6.3.0`)

- [`docs/PHONE_ONBOARDING.md`](./docs/PHONE_ONBOARDING.md) · [`docs/RIGHTS_REGISTER.md`](./docs/RIGHTS_REGISTER.md) · [`docs/SOURCE_TO_PRODUCTION_AUDIT.md`](./docs/SOURCE_TO_PRODUCTION_AUDIT.md) · [`docs/BILATERAL_COVERAGE_MATRIX.md`](./docs/BILATERAL_COVERAGE_MATRIX.md) · [`docs/VISIBLE_HUMAN_CROSSCHECK.md`](./docs/VISIBLE_HUMAN_CROSSCHECK.md) — Guided companion onboarding state machine & Protocol v2, MediaPipe Apache-2.0 attribution (§4.3), source audit (`Startup.blend`, `7,184` Z-Anatomy objects audited → `3,049` pod structures + `12` shell = `3,061` shipped meshes, `600` Wave A/B delta objects, `132/132` NC blocked, `0` leaks), `389`-entry `.r` inventory (`302/389` matched), NLM Visible Human Female (`0.33 mm`), HuBMAP HRA & SPL Knee attribution
- [`docs/SOURCE_TO_RUNTIME_GEOMETRY.md`](./docs/SOURCE_TO_RUNTIME_GEOMETRY.md) · [`docs/ANATOMICAL_REFERENCE.md`](./docs/ANATOMICAL_REFERENCE.md) · [`docs/ANATOMICAL_VALIDATION.md`](./docs/ANATOMICAL_VALIDATION.md) — Unified lossless 4-primitive extractor, IEEE-754 f32 `-vp 16` parity, `2,549` persistent `masterId`s (`440` shared), `ta2Id` `2,644/3,049 (86.7%)`, `286/286` `verify_anatomical_precision.py` (`v2.0.0`) & `38`-preset bilateral calibration (`76/76`)
- [`docs/FOUR_WAY_COMPARISON.md`](./docs/FOUR_WAY_COMPARISON.md) · [`docs/CONTINUOUS_SWEEPS_REVIEW.md`](./docs/CONTINUOUS_SWEEPS_REVIEW.md) — `v4/v5` Anatomy × `v4/v5` Acoustics 4-way matrix, decoupled 3D branch emphasis (`0` B-mode leak), deformed `ANAT_FS` histology sync, `9` non-preset sweeps & `7` bidirectional seams
- [`docs/ULTRASOUND_PHYSICS.md`](./docs/ULTRASOUND_PHYSICS.md) — `evalVessel` (`sameVesselClass` confluence exclusion), `evalFasciaV5`, `evalMuscleV5`, transducer profiles, `12/12` phantoms & `verify_us_quality.py` results
- [`docs/ARCHITECTURE_V4.md`](./docs/ARCHITECTURE_V4.md) · [`docs/CODE_REVIEW_RESOLUTION.md`](./docs/CODE_REVIEW_RESOLUTION.md) — Modular runtime boundaries, 13 coordinate frames & traceability across `R01–R05` and Workstreams `A–H`
- [`docs/TRACKING_CALIBRATION.md`](./docs/TRACKING_CALIBRATION.md) · [`docs/briefs/BRIEF_TRACKING_V61_LATERAL_6DOF.md`](./docs/briefs/BRIEF_TRACKING_V61_LATERAL_6DOF.md) · [`docs/BIOMECHANICS.md`](./docs/BIOMECHANICS.md) — `v6.1.0` webcam/ArUco + WebXR VIO 6-DoF lateral tracking overhaul (`L1–L6`, `A1–A3`, `A5`), posture-invariant 2-tap calibration, `ContactSolver` & `C²` `DeformationField`
- [`docs/CLINICAL_VALIDATION.md`](./docs/CLINICAL_VALIDATION.md) · [`docs/PERFORMANCE_REPORT.md`](./docs/PERFORMANCE_REPORT.md) · [`docs/KNOWN_LIMITATIONS.md`](./docs/KNOWN_LIMITATIONS.md) — Blinded unlabelled-first review rubric, `v6.3.0` fidelity & efficiency gains (`Mean EMD 5.67 [+71.38%]`, click-on-label 3D X-ray + 2D `#hud` highlight with `0.0` B-mode leak, 7-pod `KHR_mesh_quantization` 3D fibre restoration, `SkinTriangleGrid` `145.2×`, radix-16 `BLOCK_PREFIX_FS` `15×`, LRU pod eviction), verified offline SW (`31` files / `22` precached), adult male baseline / planned female pod variant & exact reproduction commands
- [`docs/SONO_3D_MODEL_ARCHITECTURE.md`](./docs/SONO_3D_MODEL_ARCHITECTURE.md) · [`docs/EXTRACTION_PIPELINE_AUDIT.md`](./docs/EXTRACTION_PIPELINE_AUDIT.md) · [`docs/briefs/BRIEF_FIDELITY_V57_V59.md`](./docs/briefs/BRIEF_FIDELITY_V57_V59.md) · [`docs/briefs/BRIEF_ARCH3D_PHASE3_WHOLE_BODY_AND_IPAD.md`](./docs/briefs/BRIEF_ARCH3D_PHASE3_WHOLE_BODY_AND_IPAD.md) — Approved `ARCH-3D` 4-primitive multi-pod architecture (`v6.0.0` Waves A–D adult male baseline: `3,049` regional [`215` open 2-manifold `ACOUSTIC_SHEET`s] + `12` shell = `3,061` meshes, `64.09 MB` raw / `44.70 MB` gz, `7/7` seams, `286/286` precision gate, `964` curves, `10/10` deterministic gates PASS), extraction audit & Native iPadOS brief

---

## Overview & Upstream Credits

**SonoBody** is a complete **GPU-accelerated Whole-Body 3D Regional & Chronic Pain Sonoanatomy Simulator** spanning **`3,049` regional structures across 7 head-to-toe adult male anatomical pods** (`2,827` closed solid non-skin + `215` open 2-manifold `acoustic_sheet` + `7` skin, plus `12` full-body shell meshes = **`3,061` shipped meshes**, `65.06 MB` raw / `45.69 MB` gz) and **38 clinically calibrated ultrasound block protocols**.

**Upstream Data Attributions:**
- **Z-Anatomy (`CC BY-SA 4.0`):** *Gauthier Kervyn* and upstream contributors, deriving from *BodyParts3D* (© The Database Center for Life Science / Kousaku Okubo, `CC BY 4.0`), University of Dundee CAHID (`CC BY 4.0`), and **UW Brainder** (`CC BY-SA 3.0`, cranial brain structures including `head_face:corpus_callosum`). Upstream `Kidney` and `Inner Ear` (`CC BY-NC` / `CC BY-NC-SA`) assets are explicitly excluded (`132/132` blocked, `0` leaks) and replaced by bilateral clean-room NLM VH-referenced renal meshes (`20` pod meshes + `body_shell:shell_kidneys`) and clean-room bilateral ear / ossicles / `tympanic_membrane` / `CN VIII` + cochlear/vestibular nuclei (`22` `head_face` meshes, `zAnatomyObject: null`). *(Note: Z-Anatomy material shared from 2027 carries `CC BY-NC-SA 4.0`; verify commercial terms upstream or use direct BodyParts3D/NLM/HRA sources.)*
- **Visible Human Project (`Public Domain`):** Female `0.33 mm` colour cryosections — *Courtesy of the U.S. National Library of Medicine*.
- **HuBMAP Human Reference Atlas (`CC BY 4.0`):** ASCT+B (`v1.4` / `v1.11`) & Ref-Organ vascular tables/GLBs reconciled cleanly.
- **Open Anatomy Project / SPL Knee Atlas (`3D Slicer License Part B`)**, **MediaPipe Tasks (`Apache-2.0`, offline `.task` bundles)**, & **NYSORA *(editorial reference only)***.

Clicking **`⇄ Right Side / Left Side`** repositions the active probe onto the contralateral side within a shared, anatomically asymmetric **`X = 0` midline whole-body coordinate system** (`scaleX = 1`, `mirroredX = false`) so true right/left visceral and cranial asymmetries stay intact — and clicking **`⬇ Save HTML`** downloads the **complete 7-pod whole-body standalone file (`sonobody.html`, `65.26 MB` SI / `62.239 MiB`)** with all eight embedded GLB models (`body_shell` + 7 regional pods) for zero-internet workshops.

---

## Core Capabilities

### 1. Whole-Body 7-Pod Architecture, Mobile 50/50 Split UI & Offline Streaming (`src/regions.ts`, `public/sw.js`)
- **`🧍 Body` Overview (`body_shell.glb`, `0.97 MB` raw / `0.76 MB` gz, `12` meshes, `211,579` tris):** Displays the full Z-Anatomy skeleton (incl. hands, feet & cranial bones), asymmetrical left and right lungs, clean-room NLM VH **`shell_kidneys`**, eyes (`shell_eyes`), tongue (`shell_tongue`), and skin silhouette with live mounted regional pods across Head/Craniofacial, Neck/BP, Thorax/Abdomen, Lumbar Spine/Sacrum, Hip/Pelvis, Lower Limb, and Upper Limb.
- **On-Demand Pod Streaming + `ServiceWorker` PWA Cache (`sw.js`, `v6.3.0`):** Boots rapidly onto **Neck · BP** with LRU pod residency (`3` resident / `4` ceiling) while caching `body_shell.glb`, all 7 regional GLBs, offline MediaPipe Face & Hand `.task` models, and smartphone companion files for zero-CDN offline use (`31` verified manifest entries / `22` precached, `✓ Offline Verified`).
- **Universal Mobile / Portrait 50/50 Top-Anatomy / Bottom-Sonograph Split & Hideable Controls/Overlays (`<= 900px`, portrait, coarse `<= 1180px`, plus `980×1980+` Desktop-site scaling):** Stacks `#view3d` (top half) directly above `#viewUS` (bottom half) with a pinned 2-row header (Row 1: brand + side + **`👁 Toggles`** + **`🎛 Controls`** + **`📷 Webcam`**; Row 2: scrollable region/preset strip hidden under `overlays-hidden`), transform-hidden bottom-sheet drawer (**`▾ Hide Panel`** / **`✕`**, keeping `<video>` tracking mounted while hidden), and **`#restoreOverlaysFab`** while keeping fine-pointer desktop landscape 100% unchanged.
- **Native Asymmetric `⇄ Right Side` / `⇄ Left Side` Scanning (`scaleX = 1`, `mirroredX = false`), `15` Clickable Organ/MSK Views & Live US Pixel Inspector (`src/education/diagnosticViews.ts`, `#usHoverTip`):** Preserves true right/left anatomy across side changes, adds instant navigation across `15` cranial/visceral/airway/vascular/MSK Diagnostic Views (`head_vertex_scalp`, `head_orbit`, `head_tongue`, `head_transcranial`, `neck_airway`, `neck_ijv_cca`, cardiac, lung, RUQ/LUQ, epigastric, pelvic bladder, `knee_suprapatellar`, `foot_plantar`), restores cheek/infratemporal `#hud` labels (`Masseter`, `Temporalis`, `Lat./Med. pterygoid`), and displays live structure/tissue/depth readouts on ultrasound hover/tap.

### 2. Complete Whole-Body Regional & Pain Curriculum (`38` Live Presets — Views First; Needle Optional & Off by Default)

#### Pod 0: Head & Craniofacial (`595` structures: `568` watertight solids + `26` open 2-manifold sheets + skin, `11.23 MB` raw / `7.91 MB` gz — 12 cortical lobes, brainstem/deep nuclei, dural sinuses, Circle of Willis `analytic_tube`s, bilateral `epicranial_aponeurosis`, `zonular_fibres`, clean-room ear/`CN VIII`)
| Preset | Clinical Procedure | Array | Key Sonographic Landmarks & Procedural Focus |
| :--- | :--- | :---: | :--- |
| **GON** | Greater Occipital Nerve (C2) | `L12-5` Linear | **C2 bifid spinous process** & arch oblique scan showing **greater occipital nerve** in the **suboccipital fascial plane** between **semispinalis capitis** and **obliquus capitis inferior** beside **occipital a.** & **trapezius**. |
| **SON** | Supraorbital & Supratrochlear n. | `L15-7` Hockey | Superior orbital rim scan (`2 mm` light touch) highlighting focal break at the **supraorbital notch** with **supraorbital & supratrochlear nerves/arteries** deep to **frontalis**. |
| **ION** | Infraorbital Nerve Block | `L15-7` Hockey | Anterior maxillary transverse scan below infraorbital rim locating the **infraorbital foramen** where **infraorbital n. & a.** emerge beneath **levator labii superioris** & **orbicularis oculi**. |
| **MN** | Mental Nerve Block | `L15-7` Hockey | Premolar mandibular cortex scan locating the **mental foramen** cleft where **mental nerve & artery** exit deep to **depressor anguli oris**. |
| **V2/PPF** | Maxillary Nerve (V2) / PPF Block | `C5-2` Convex | Infrazygomatic coronoid-notch deep window past **lateral & medial pterygoid**, **temporalis**, **masseter**, and **maxillary artery** into the **pterygopalatine fossa** containing **maxillary nerve (V2)**. |
| **TMJ/ATN** | TMJ & Auriculotemporal Nerve | `L12-5` Linear | Preauricular scan directly anterior to tragus framing **mandibular condyle** & **temporal glenoid fossa** cradling the **TMJ disc** inside thickened hyperechoic **TMJ capsule** (`0.70 mm`), beside **superficial temporal a.**, **masseter**, **temporalis**, and **auriculotemporal nerve**. |
| **PAROTID** | Parotid Gland, SMAS, Duct & Facial n. | `L12-5` Linear | Fine homogeneous echogenic **parotid gland** beneath **SMAS fascia** overlapping **masseter** & **mandibular ramus**, with **Stensen's parotid duct**, intraparotid **facial nerve**, **retromandibular vein** & **ECA**. |
| **SUBMAND** | Submandibular Gland & Facial a. | `L12-5` Linear | Submandibular triangle oblique scan showing encapsulated **submandibular gland** nested beside **facial artery/vein**, **mylohyoid sling**, **digastric**, **lingual n.**, **mylohyoid n.**, and **hypoglossal n.** |

#### Pod 1: Neck, Brachial Plexus & Shoulder (`621` structures: `587` watertight solids + `33` open 2-manifold sheets + skin, `11.91 MB` raw / `8.19 MB` gz — arytenoid/corniculate/cuneiform cartilages, `alar`/`buccopharyngeal` fasciae, `right_lymphatic_duct`, continuous `phrenic_n/_l`, `stellate_ganglion`, cervical cord/roots/dura)
| Preset | Clinical Procedure | Array | Key Sonographic Landmarks & Procedural Focus |
| :--- | :--- | :---: | :--- |
| **ISB** | Interscalene Brachial Plexus | `L12-5` Linear | **MEDIAL Left / LATERAL Right** view: sternocleidomastoid, compressible oval **IJV**, pulsatile **common carotid a.** & **thyroid gland** medially → stacked hypoechoic **C5–C7 roots** ("traffic-light" sign, `-11` to `-16 dB` below fat) nestled between contrasting **anterior & middle scalene** deep to **prevertebral fascia**. |
| **STB** | Superior Trunk Block | `L12-5` Linear | **Superior trunk** coalescence beneath **omohyoid** and prevertebral fascia proximal to **suprascapular nerve** takeoff. |
| **SCB** | Supraclavicular Brachial Plexus | `L12-5` Linear | Pulsatile **subclavian artery** resting beside bright **1st rib** above razor-smooth **parietal pleura** & dark **aerated lung (A-lines)**; target "corner pocket" superolateral to artery. |
| **CCB** | Costoclavicular / Infraclavicular BP | `L12-5` Linear | **Lateral, posterior & medial cords** grouped lateral to **axillary artery** & continuous **axillary–subclavian vein** deep to **subclavius** & **clavipectoral fascia** above **2nd rib & pleura**. |
| **AXB** | Axillary Brachial Plexus | `L12-5` Linear | **Axillary artery** & veins surrounded by **median, ulnar & radial nerves** (`60 mm` window) plus **musculocutaneous nerve** between **biceps** and **coracobrachialis**. |
| **SCP** | Superficial Cervical Plexus | `L15-7` Hockey | Posterior border of **SCM** at C4 level where superficial cervical plexus emerges beneath **investing cervical fascia** over **levator scapulae**. |
| **SSB** | Suprascapular Nerve (Superior Fossa) | `L12-5` Linear | **Suprascapular nerve & artery** on the concave **scapular** floor (`68 mm` window) deep to **trapezius** and **supraspinatus** beneath **superior transverse scapular ligament**. |

#### Pod 2: Thorax & Abdomen (`469` structures: `431` watertight solids + `37` open 2-manifold sheets + skin, `11.94 MB` raw / `8.62 MB` gz — 8 Couinaud liver segments, 5 watertight cardiac walls + coronaries, `thoracic_duct` + `cisterna_chyli`, 24 `t1..t12` dorsal rami, sliver-free `peritoneum`, bilateral VH kidneys)
| Preset | Clinical Procedure | Array | Key Sonographic Landmarks & Procedural Focus |
| :--- | :--- | :---: | :--- |
| **PECS** | PECS I & II Pectoral Plane Block | `L12-5` Linear | **Pectoralis major**, **clavipectoral fascia**, **pectoral branch a.** & **medial/lateral pectoral nerves** (PECS I), **pectoralis minor**, **long thoracic n.**, and **serratus anterior** over **4th rib & parietal pleura** (PECS II deep plane). |
| **SAP** | Serratus Anterior Plane Block | `L12-5` Linear | Mid-axillary oblique scan showing **latissimus dorsi** tapering over **serratus anterior**, **thoracodorsal n.**, **long thoracic n.**, **5th–6th ribs**, intercostals, and sliding **parietal pleura**. |
| **ESP** | Thoracic Erector Spinae Plane (T5) | `L12-5` Linear | **Trapezius**, **rhomboid major**, and **erector spinae** overlying the flat squared **T5 transverse process**, **thoracic dorsal rami**, and **5th rib** above **parietal pleura**. |
| **TAP** | Transversus Abdominis Plane | `L12-5` Linear | Mid-axillary 3-muscle abdominal triad: **external oblique**, **internal oblique**, and **transversus abdominis** (with intercostal/iliohypogastric nerves) above **transversalis fascia & peritoneum**. |
| **RSB** | Rectus Sheath Block | `L12-5` Linear | Biconvex **rectus abdominis** bounded by **anterior rectus sheath**, **linea alba**, **superior epigastric a./v.**, **anterior cutaneous nerves**, and bright **posterior rectus sheath & peritoneum**. |
| **QLB** | Quadratus Lumborum ("Shamrock") | `C5-2` Convex | L3 flank **"Shamrock sign"**: hyperechoic **L3 TP** surrounded by **quadratus lumborum** (lat), **erector spinae** (post), and **psoas major** (ant) wrapped in **thoracolumbar fascia**, beside VH-Female-referenced original **kidney**. |

#### Pod 3: Lumbar Spine & Chronic Pain (`214` structures: `198` watertight solids + `15` open 2-manifold sheets + skin, `5.04 MB` raw / `3.47 MB` gz — `epidural_venous_plexus`, `l_facet_cartilage_r/l`, `lumbar_epidural_fat`, `tlf_ant`, bilateral VH kidneys + `renal_pyramids`)
| Preset | Clinical Procedure | Array | Key Sonographic Landmarks & Procedural Focus |
| :--- | :--- | :---: | :--- |
| **NEUR** | Lumbar Neuraxial (PSO) Scan | `C5-2` Convex | Paramedian sagittal oblique **"sawtooth" L3–L4 laminae** opening to hyperechoic **ligamentum flavum + spinal dura (Posterior Complex)**, anechoic **thecal sac (CSF)** containing **cauda equina**, and **anterior complex (PLL)**. |
| **L-MBB** | Lumbar Medial Branch Block | `C5-2` Convex | Transverse **"step-down" groove** between **L5 superior articular process** & **L5 TP** housing the **L4 medial branch** (and dorsal ramus articular branches) deep to **multifidus**. |
| **SIJ** | Sacroiliac Joint Injection | `C5-2` Convex | **Posterior sacroiliac & interosseous ligaments** bridging the cleft between **PSIS (ilium)** and **dorsal sacrum** with **S1–S3 lateral branches** beneath **gluteus maximus**. |
| **CAUDAL** | Caudal Epidural Sacral Hiatus | `L12-5` Linear | Classic **"frog sign"**: twin sacral cornua bridged superficially by taut **sacrococcygeal ligament** above **cauda equina** and hyperechoic dorsal **sacral floor**. |

#### Pod 4: Hip & Pelvis (`388` structures: `359` watertight solids + `28` open 2-manifold sheets + skin, `8.19 MB` raw / `5.66 MB` gz — adult male baseline: pelvic floor/sphincters, `perineal_membrane`, `alcocks_pudendal_canal`, `ductus_deferens` (`viscus`), `cremaster_m`, `tunica_vaginalis`, `bladder_lumen`)
| Preset | Clinical Procedure | Array | Key Sonographic Landmarks & Procedural Focus |
| :--- | :--- | :---: | :--- |
| **PENG** | Pericapsular Nerve Group Block | `C5-2` Convex | Superior pubic ramus from **AIIS** to **iliopubic eminence (IPE)** with **psoas tendon** deep to iliopsoas and **hip articular branches**, lateral to **femoral nerve & vessels**. |
| **I-FICB** | Infra-Inguinal Fascia Iliaca | `L12-5` Linear | Inguinal crease (**femoral a./v.** & **femoral nerve** separated laterally) sliding beneath **fascia iliaca** over **iliacus** and **sartorius**. |
| **S-FICB** | Supra-Inguinal Fascia Iliaca | `L12-5` Linear | Classic **"bowtie" sign**: **internal oblique** (cranially), **sartorius** (caudally), and **DCIA** superficial to **fascia iliaca** over **iliacus** with **lateral femoral cutaneous n.** medial to **ASIS**. |
| **FEM** | Femoral Nerve Block | `L12-5` Linear | Crisp wedge-shaped hyperechoic **femoral nerve** lateral to pulsatile **femoral artery** beneath **fascia lata** & **fascia iliaca** in the inguinal crease. |

#### Pod 5: Lower Limb — Thigh, Knee & Ankle (`403` structures: `358` watertight solids + `44` open 2-manifold sheets + skin, `9.14 MB` raw / `6.36 MB` gz — `quadriceps`/`patellar`/`edl` tendons, `atfl`/`cfl`/`ptfl`/`deltoid`/`spring` ligaments, hyaline cartilages, `nail_plate_foot`, `plantar_plates_pulleys`, `hoffa_fat_pad`)
| Preset | Clinical Procedure | Array | Key Sonographic Landmarks & Procedural Focus |
| :--- | :--- | :---: | :--- |
| **ACB** | Adductor Canal Block | `L12-5` Linear | Boat-shaped **sartorius** above **vastoadductor membrane** between **vastus medialis** & **adductors**, enclosing resolved **saphenous nerve**, **nerve to vastus medialis**, and **femoral a./v.** |
| **POP** | Popliteal Sciatic Nerve | `L12-5` Linear | **Tibial** & **common fibular nerves** bifurcating inside shared **Vloka paraneural sheath** between **biceps femoris** and **semimembranosus** superficial to **popliteal a./v.** & **genicular vv.** |
| **iPACK** | Posterior Knee Capsule (iPACK) | `C5-2` Convex | Interspace between **distal femur cortex / posterior knee capsule** (with **genicular nerves**) deeply and **popliteal artery, vein & tibial nerve** superficially. |
| **PTN** | Ankle Posterior Tibial Nerve | `L15-7` Hockey | Posteromedial retromalleolar groove beneath **flexor retinaculum**: **tibial nerve** right behind **posterior tibial artery/veins** ("Tom, Dick And Very Nervous Harry"). |
| **DPN** | Ankle Deep Peroneal Nerve | `L15-7` Hockey | Anterior ankle crease beneath **extensor retinaculum** between **tibialis anterior** & **EHL**, showing **deep fibular nerve** beside **anterior tibial artery** atop **distal tibia & talus**. |

#### Pod 6: Upper Limb — Arm, Elbow, Forearm & Wrist (`359` structures: `326` watertight solids + `32` open 2-manifold sheets + skin, `6.65 MB` raw / `4.48 MB` gz — `tfcc_disc`, carpal/coracohumeral ligaments, `fds/fdp_tendons_2_5`, `annular_pulleys_a1_a5`, `nail_plate_hand`, deduplicated `sbrn/_l`)
| Preset | Clinical Procedure | Array | Key Sonographic Landmarks & Procedural Focus |
| :--- | :--- | :---: | :--- |
| **ELBOW MED** | Elbow Median Nerve & Brachial a. | `L12-5` Linear | Ante-cubital transverse view beneath **bicipital aponeurosis** showing **median nerve** medial to pulsatile **brachial artery** over **brachialis** and **distal humerus**. |
| **ELBOW RAD** | Elbow Radial Nerve (Lateral) | `L12-5` Linear | Lateral elbow spiralling **radial nerve** bifurcating into **posterior interosseous** & **superficial radial** branches between **brachialis** and **brachioradialis** over the **lateral humeral cortex / radial head**. |
| **FOREARM ULN** | Forearm Ulnar Nerve & Artery | `L12-5` Linear | Medial forearm fascial plane between **FCU**, **FDS**, and **FDP** tracking the **ulnar nerve** beside **ulnar artery** and **ulna**. |
| **WRIST CTS** | Wrist Carpal Tunnel (Median n.) | `L15-7` Hockey | Proximal carpal crease (`34 × 34 mm` view) framed by **scaphoid** & **pisiform** under **flexor retinaculum**, resolving flattened oval **median nerve** superficial to **FDS/FDP tendons**. |

### 3. Physics-Based WebGL2 B-Mode Ultrasound Engine (`src/usSim.ts`, `src/tissues.ts`, `src/labelmap.ts`, `src/display.ts`)
- **Two-Stage Plane-Space RF Pipeline & Nonzero-Winding Slicer (`LabelMap`, `512×512`):** Renders 3 elevation slices (`-dE, +dE, 0`) via nonzero-winding stencil containment (`BackSide` color pass, eliminating multi-component foramen/lung blowout artifacts) with full 3D vertex fibre UVs (`gltfpack -kv -vtf`, `414` fibrous primitives) feeding directional perimysial septa, anisotropic Worley fascicles, trabecular bone texture, and sub-texel `ln Z` gradients.
- **Calibrated Power-Mean Spatial Compounding (`compoundMode = 'medium'` default):** Combines 3 steered transmit/receive angles on linear/hockey & convex probes using $p = 1.35$ power-mean compounding with `0.94` Rayleigh normalization (empirically selected over `off` and `high` against a 36-image open-source clinical corpus to suppress flat 3-tone averaging while smoothing speckle variance).
- **Analytic Pleural Reflector, Monotonic Clinical LUT & Highlight Isolation (`PLEURA_FS`, `SHADOW_BLUR_FS`, `display.ts`, `structureHighlight.ts`):** Dedicated 1D ray-marching locates sub-sample pleural/tracheal interfaces gated by bone shadows, rendering crisp sliding pleural specular lines and `k·d_p` A-line reverberations; smooth 16-tap dithered exponential sub-cortical reverberation shadow decay removes step bands; and a strictly monotonic `C^1` clinical grayscale LUT (`DR = 46 dB`, `0.016→0.992`, `pow(g, 1.85)*0.54 + uS*0.46`, `v5Gain = +10.5 dB`, `nDb = -55.5 dB`) pairs with interactive click-on-label 3D X-ray + 2D `#hud` structure highlighting (`0.0` B-mode pixel leak).
- **Calibrated Tissue Acoustics & GPU Debug Views:** Calibrated against clinical reference distributions (`pipeline/us_reference_targets.json`, **`Mean EMD = 5.67`**, `+71.38%` vs `19.81` baseline, `max_chord_sagitta_mm = 0.1191 mm`, `eq0 = 0.0%` `6/6`, linear `hv = 2.67–2.92`, `hf = 0.196–0.251`, `+3.5 dB` ISB fat-vs-muscle contrast); `window.__SP_APP.debug` exposes `impedance`, `atten`, `reflectivity`, `fibre`, `lamella`, and 16-bit `label` views alongside `scripts/verify_us_quality.py` and `scripts/fidelity_vs_reference.py`.
- **Triple Transducer Support & 4 Synchronized Display Modes:** **`C5-2` (`4.0 MHz` Curvilinear)**, **`L12-5` (`10.0 MHz` Linear)**, and **`L15-7` (`13.0 MHz` Hockey-Stick)** across `SONO`, `ANATOMY`, `OVERLAY`, and `SPLIT`, with real-time anatomical labels, optional **`✂ Cross-Section Cut`**, and optional **`Block Needle` + `Injectate`** (off by default).

### 4. Pre-Scan Patient Positioning & Smartphone 6-DoF Probe Fusion
- **Position-First Workflow (`#posBanner`, `.pp-pos-box`, `#arPosGuide`):** Non-neutral procedures automatically display positioning warnings **before** Local 6-DoF ARCore (WebXR VIO) calibration on both desktop and paired smartphone across all 7 pods.
- **Dynamic 2-Point Local 6-DoF ARCore Calibration (`host_cal_guide`):**
  - *Head & Craniofacial:* **`Tap 1: Nasion / Glabella → Tap 2: Right/Left Mastoid / Tragus`**.
  - *Neck / BP / Shoulder:* **`Tap 1: Sternal Notch → Tap 2: Right/Left Acromion`** (or **`Coracoid Process`** for `AXB`).
  - *Thorax & Abdomen:* **`Tap 1: Xiphoid → Tap 2: Right/Left ASIS`**.
  - *Spine & Chronic Pain:* **`Tap 1: Right/Left PSIS → Tap 2: L3 Spinous`**.
  - *Hip & Pelvis:* **`Tap 1: Right/Left ASIS → Tap 2: Pubic Symphysis`**.
  - *Lower Limb:* **`Tap 1: Right/Left Med. Fem. Condyle → Tap 2: Right/Left Med. Malleolus`**.
  - *Upper Limb:* External skin landmarks anchored across acromion, humeral epicondyles, and styloid references (`src/tracking/bodyRegistration.ts`).
- **Showcase Flipped Anti-Bloom Smartphone Companion (`sonobody_phone_probe.html`):** Thumb controls on top, soft-white `#d4dae0` ArUco markers flush at the bottom charging-port contact edge, forced onboarding wizard (QR/room link → live IMU → stillness-guarded Tare → Showcase IMU+Webcam Mode by default, or optional Android Chrome WebXR Local 6-DoF ARCore with `depthSensing: "unavailable"` + 2-point calibration), touch compression slider, wake lock, and 1.2s hold-to-unlock shield.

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
├── index.html                        # Whole-body UI shell (#regionTabs, #sideBtn, #posBanner, Exam & Quality controls)
├── src/
│   ├── core/                         # Named coordinateFrames, units, simulationClock, contracts, simulationState, capabilities, profiler
│   ├── anatomy/                      # 7-region loader, anatomical graph (4.2.0), localAcousticField (964 curves, 2,158 splines), wholeBodyStream, immutable tissue tables & variants
│   ├── ultrasound/                   # Transducers, 3D scatterers, attenuation, PSF, artefacts, SRI/LUT, scanConversion, phantoms, mlAdapter
│   ├── tracking/                     # Intrinsics, marker scale, SVD pivot, 7-region registration, 8-state sensor fusion & sessionRecorder
│   ├── biomechanics/                 # Finite-footprint contactSolver, C² forward/inverse deformationField & physiologicalMotion
│   ├── rendering/                    # 3 visual styles (atlas/dissection/clinical), 4-class contours & Exam Mode labelRenderer
│   ├── education/                    # Canonical 38-preset manifest (presets_manifest.json), 15 Organ/MSK/Vascular Views (diagnosticViews), refOverlay & arc-length BP sweep
│   ├── companion/                    # Shared typed phone companion protocol v2, onboarding state machine, deduplicator & RTT clock sync
│   └── main.ts / usSim.ts / probe.ts # Integrated simulator orchestration, #usHoverTip pixel inspector & WebGL2 engine
├── pipeline/                         # Unified lossless Z-Anatomy extractor (ARCH-3D), IEEE-754 f32 -vp 16 parity, PN-Hermite bones, precision verifier v2.0.0, reference targets, topology & seam gates
├── public/
│   ├── models/                       # body_shell.glb (12 shell meshes incl. shell_kidneys, 211.6k tris) + 7 regional GLBs (3,049 structures, 215 sheets), anatomical_graph_v4.json & neurovascular_curves_v5.json
│   ├── mediapipe/                    # Offline Apache-2.0 face_landmarker.task (3.76 MB) & hand_landmarker.task (7.82 MB)
│   ├── sw.js                         # Scoped PWA cache (sonobody-cache-v5-* + LKG backup, fallback v6.3.0, verified against asset_manifest.json)
│   ├── asset_manifest.json           # Versioned SHA-256 precache manifest (31 entries / 22 precached, v6.3.0)
│   └── sonobody_phone_probe.html     # Smartphone controller companion (Protocol v2 + Showcase IMU + WebXR VIO 6-DoF)
├── scripts/                          # build_phone_companion.py, generate_asset_manifest.py, build_standalone.py, verify_us_quality.py, fidelity_vs_reference.py, check_env.py
├── tests/                            # Unit (97 tests, incl. v6.3 debugging/efficiency, highlight, v6.2 efficiency/cleanup & v6.1 lateral/6-DoF), asymmetry/cranial (6 tests), precision v2.0.0 (286), decoded meshes (3,049), mobile layout E2E, phone companion E2E (3 suites), E2E & matrix suites
├── docs/                             # Engineering, phone onboarding, rights register, source-to-production audit, coverage matrix, VH crosscheck & validation docs
└── serve_https.py                    # Per-install 0600 self-signed TLS relay server with short-lived room tokens & bidirectional /api/host_cmd
```

### Build & Verification Commands
```bash
npm ci
python3 scripts/check_env.py
# Full build in order (Companion -> TS/Vite dist/ -> Asset Manifest -> Standalone HTML 65.26 MB)
npm run build:companion
npm run build
npm run build:manifest
npm run build:standalone

# Fast deterministic tests (97 unit + 6 asymmetry/cranial + 3,049 decoded meshes + graph + 7 seams + topology + 38 presets + 286 precision)
npm run test:unit
node --experimental-strip-types --test tests/anatomy/asymmetry_and_cranial.test.mjs
npm run test:meshes
/home/antigravity/.venv-sp/bin/python tests/anatomy/validate_graph_and_presets.py
/home/antigravity/.venv-sp/bin/python pipeline/validate_seams_and_calibres.py
/home/antigravity/.venv-sp/bin/python pipeline/trace_geometry_audit.py
/home/antigravity/.venv-sp/bin/python pipeline/check_topology.py --all
/home/antigravity/.venv-sp/bin/python pipeline/calibrate_presets.py --all

# Quantitative B-mode & corpus quality check + staged browser E2E, v5 viscera/cranial & 4-way matrix suites
python3 scripts/verify_us_quality.py --analysis-python /home/antigravity/.venv-sp/bin/python --stage part1 --out-dir ./tmp_v5_quality
python3 scripts/verify_us_quality.py --analysis-python /home/antigravity/.venv-sp/bin/python --stage part2 --out-dir ./tmp_v5_quality
python3 tests/integration/verify_v4_e2e.py --stage part1a --out-dir ./tmp_v5_e2e
python3 tests/integration/verify_v4_e2e.py --stage part1b --out-dir ./tmp_v5_e2e
python3 tests/integration/verify_v4_e2e.py --stage part1c --out-dir ./tmp_v5_e2e
python3 tests/integration/verify_v4_e2e.py --stage part2a --out-dir ./tmp_v5_e2e
python3 tests/integration/verify_v4_e2e.py --stage part2b --out-dir ./tmp_v5_e2e
python3 tests/integration/verify_v4_e2e.py --stage part3 --out-dir ./tmp_v5_e2e
python3 tests/integration/verify_v5_viscera_cranial.py --stage part1a --out-dir ./tmp_v51_viscera_cranial
python3 tests/integration/verify_v5_viscera_cranial.py --stage part1b --out-dir ./tmp_v51_viscera_cranial
python3 tests/integration/verify_v5_viscera_cranial.py --stage part2 --out-dir ./tmp_v51_viscera_cranial
python3 tests/integration/verify_4way_matrix.py --part 1a --out-dir ./tmp_v5_4way
python3 tests/integration/verify_4way_matrix.py --part 1b --out-dir ./tmp_v5_4way
python3 tests/integration/verify_4way_matrix.py --part 2 --out-dir ./tmp_v5_4way
```

---

## Documentation & Release History

- **Engineering, Source & Validation Reports:** See [`docs/FOUR_WAY_COMPARISON.md`](./docs/FOUR_WAY_COMPARISON.md), [`docs/CONTINUOUS_SWEEPS_REVIEW.md`](./docs/CONTINUOUS_SWEEPS_REVIEW.md), [`docs/RIGHTS_REGISTER.md`](./docs/RIGHTS_REGISTER.md), and [`docs/`](./docs/CODE_REVIEW_RESOLUTION.md).
- **Detailed Release Notes:** See [**`CHANGELOG.md`**](./CHANGELOG.md) · Prior tags under [GitHub Tags](https://github.com/sgeoffreycctang/sonobody/tags).

