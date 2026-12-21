# SonoBody v5.3 Source Licensing & Per-Asset Rights Register

**Machine-Readable Register:** [`pipeline/rights_register.json`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/rights_register.json) (`2,416` audited shipped v5.3 meshes: `2,405` regional pod structures across 7 pods + `11` `body_shell` meshes; reconciled against `720` v4.0 baseline)  
**Verification Script:** [`pipeline/fetch_external_references.py`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/fetch_external_references.py)  
**Source Provenance Anchor:** Z-Anatomy `Startup.blend` (`306,838,281` bytes, SHA-256 `9f08a17ea0115fed80b2a73ecdf0a1bc2ab2f6956f37c593ce23d513ea35afcd`, 2023 pre-2027 snapshot)

---

## 1. Executive Summary & v5.3 Compliance Gate

| Posture | Status | Governing Constraint | Required Action |
| :--- | :--- | :--- | :--- |
| **v4.0 Historical Baseline** | **BLOCKED BY NC CONFLICT (RESOLVED IN v5)** | `thorax_abd:kidney` (`Kidney.r` from Z-Anatomy) derived from **Lissie Cowley "Kidney" (`CC BY-NC 4.0`)**, incompatible with both open ShareAlike (`CC BY-SA 4.0`) and commercial distribution. | **Replaced in v5.0–v5.3** with original NLM Visible Human Female (`avf1588a` / `avf1645a`)-referenced bilateral watertight procedural kidneys (`12` renal parenchyma/sinus/pelvis meshes across `thorax_abd` & `spine_pain`, `0` Z-Anatomy derivatives). |
| **v5.3 Open Distribution (Web + Offline HTML)** | **PERMITTED UNDER CC BY-SA 4.0 / CC BY-SA 3.0 (`0` NC BLOCKERS)** | Pre-2027 Z-Anatomy models (`CC BY-SA 4.0`), UW Brainder/White Matter cranial anatomy (`CC BY-SA 3.0`), plus Z-LICENSE FAQ broad app-source sharing clause (*"integration of (a part of) the model inside an app made to read it requires sharing the modified model and the code of this app"*). | Keep full SonoBody source + modified GLBs open under compatible `CC BY-SA 4.0` / `CC BY-SA 3.0` / GPLv3 notices, preserve `Kidney.r/l` & `Inner Ear` exclusion, and display complete upstream credits. |
| **Proprietary / Closed-Source Commercial Distribution** | **BLOCKED ON Z-ANATOMY** | Blocked by Z-Anatomy `CC BY-SA 4.0` / Brainder `CC BY-SA 3.0` copyleft + FAQ app-sharing clause (and 2027+ Z-Anatomy `CC BY-NC-SA 4.0` split). | Execute the **Clean-Room Proprietary Rebuild Blueprint** (Section 6) excluding all `CC BY-SA` Z-Anatomy/Brainder geometry and rebuilding directly from **BodyParts3D (`CC BY 4.0`)** + **NLM VH Female (Public Domain)** + **HuBMAP HRA (`CC BY 4.0`)** + **Original Authored** geometry. |

---

## 2. Live-Verified External Source Licenses & Checksums

All URLs below were fetched and checksummed by [`pipeline/fetch_external_references.py`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/fetch_external_references.py) into gitignored `.cache/` (`fetch_manifest.json`).

| Source | Exact License Terms | Verified URLs & SHA-256 Checksums | Required Attribution / Modification Log | SonoBody Usage |
| :--- | :--- | :--- | :--- | :--- |
| **Z-Anatomy Models** (`Models-of-human-anatomy`, `Z-LICENSE`) | **Pre-2027:** `CC BY-SA 4.0`<br>**2027+:** `CC BY-NC-SA 4.0`<br>**FAQ App Clause:** App integration requires sharing modified models **and app code**; exported pictures/videos are derivative works. | • `License.txt` (`283 B`, `3998b96450a96fd7557240acf5946486623a48c08b4fb116db9c148518208085`) — https://raw.githubusercontent.com/Z-Anatomy/Models-of-human-anatomy/master/License.txt<br>• `Readme.md` (`4,243 B`, `2439e8ccea759c644bbaf2f6fd48551fe054bfda30fd3d97d8384f75273466b3`) — https://raw.githubusercontent.com/Z-Anatomy/Models-of-human-anatomy/master/Readme.md<br>• `Z-LICENSE` (`2,767 B`, `f461410aaaa55bff70435154eb474eec0d39484aa84d9f8a533e7820296138e8`) — https://docs.google.com/document/d/1peWW_7IiVgTTAwcI_auv38YSJ6qGWRuTMxzzhkRpXIk/export?format=txt | Credit **Gauthier Kervyn / Z-Anatomy (`CC BY-SA 4.0`)**, **Kousaku Okubo / BodyParts3D (`CC BY 4.0`)**, **University of Dundee CAHID (`CC BY 4.0`)**, and **University of Washington (`Brainder` / `White matter`)**; provide ShareAlike link & app/model source. | Primary source for `Startup.blend` (2023 snapshot, pre-2027). |
| **Z-Anatomy Add-ons & Unity App** | Blender add-ons: `GPL-3.0-or-later`; LluisV Unity repo: `CC BY-SA 4.0` | • `Blender-addons/LICENSE` (`35,149 B`, `3972dc9744f6499f0f9b2dbf76696f2ae7ad8af9b23dde66d6af86c9dfb36986`) — https://raw.githubusercontent.com/Z-Anatomy/Blender-addons/main/LICENSE<br>• `LluisV/Z-Anatomy LICENSE` (`20,559 B`, `5e7dd512c01cfb822e3253f8f8df923103a64e269deb9bb5303f23b2376cad46`) — https://raw.githubusercontent.com/LluisV/Z-Anatomy/PC-Version/LICENSE | Credit Marcin Zielinski, Gauthier Kervyn, Lluis Vinent. | Build-time scene context only; **not** shipped in TypeScript web runtime. |
| **BodyParts3D (DBCLS)** | `CC BY 4.0` (note Z-Anatomy `Readme.md` mentions legacy `CC BY-SA 2.1 Japan`; current DBCLS `lic.html` updated `2025/02/27` and `Z-LICENSE` specify `CC BY 4.0`). | • `lic.html` (`14,694 B`, `34299e45ea0bc9a248af861e13c2a3b2a88ea8d37d776625d8cde894fc0a1441`) — https://dbarchive.biosciencedbc.jp/en/bodyparts3d/lic.html<br>• Portal (`84,660 B`, `75f39165a34985ac28d7c17dd3ad5aa7d49af8d5aa55c9e8e53a09e354f01734`) — https://lifesciencedb.jp/bp3d/ | **Verbatim string required:** `"BodyParts3D, © The Database Center for Life Science licensed under CC Attribution 4.0 International"` | Indirect via Z-Anatomy now; **direct clean-room base** for commercial rebuild. |
| **NLM Visible Human Female (`0.33 mm`)** | **Public Domain** subject to NLM Terms & Conditions (no fees/royalties; no implied NLM endorsement; currency notice if raw data republished). | • `terms_and_conditions.html` (`18,099 B`, `f1fb494447a54d2190e496410163c8e1fc138a601d83d8c124f267f7103026b3`) — https://www.nlm.nih.gov/databases/download/terms_and_conditions.html<br>• `full_color_png.html` (`18,533 B`, `71b4d7afac8fd07bd2d791f929960a6eff5ecc997fd81b3e97e5ac7bd7eaef82`) — https://www.nlm.nih.gov/research/visible/full_color_png.html<br>• 8 verified `2048×1216` PNGs under `.cache/vh_female_ref/` (see `VISIBLE_HUMAN_CROSSCHECK.md`) | **Verbatim credit required:** `"Courtesy of the U.S. National Library of Medicine"` | Cross-sectional verification & **v5.0 clean-room kidney** reference. |
| **HuBMAP HRA ASCT+B & Ref-Organ** | `CC BY 4.0` across all 5 objects. | • `PNS v1.4` CSV (`620,081 B`, `ff837685a67d6558ee774f0a041c63f1a7a769ae9fb872492e92d2fcdc6bf91a`) — https://purl.humanatlas.io/asct-b/peripheral-nervous-system/v1.4<br>• `Blood Vasculature v1.11` CSV (`3,005,464 B`, `28fcc6ed78520fa66d702538411a4b5cce67c85537d607e5e0db939beb894f7b`) — https://purl.humanatlas.io/asct-b/blood-vasculature/v1.11<br>• `Muscular System v1.4` CSV (`200,998 B`, `52e9aeddd9f65f101550f544c572b34d338224a0e83f548736246bde0a223cd5`) — https://purl.humanatlas.io/asct-b/muscular-system/v1.4<br>• `Ref-Organ BV Female v1.3` GLB (`17,875,996 B`, `157` nodes; JSON chunk `549171a8d84ac6f28cdccff204042a46e45a2f0978d39154f22fa10a87a8af2c`) — https://purl.humanatlas.io/ref-organ/blood-vasculature-female/v1.3<br>• `Ref-Organ BV Male v1.3` GLB (`18,050,040 B`, `155` nodes; JSON chunk `171b7d946e7eca51dbb1a866f1fb4d58dbaa7eabf9f40a99f68ba4309c3704bc`) — https://purl.humanatlas.io/ref-organ/blood-vasculature-male/v1.3 | Cite object DOIs (`HBM522.KSSW.474`, `HBM837.SFMZ.439`, `HBM556.MVMS.622`, `HBM322.KKFC.394`, `HBM473.XTPP.725`) + **modification log** (Section 5). | Ontology/terminology reconciliation & clean-room vascular reference. |
| **Open Anatomy SPL Knee Atlas** | **3D Slicer License Part B** (`3D Slicer Contribution & Software License Agreement v1.0`) | • `atlas-spl-knee.html` (`8,788 B`, `e932b94020af97fe93c4c45f9fcb74e4a13428c98eeddca1a58fe927a2434708`) — https://www.openanatomy.org/atlas-pages/atlas-spl-knee.html<br>• `slicer-license.html` (`17,276 B`, `fb74b4753e822915adbe03ffae18e03529a669994ac2f58c45ceb981cc75c1da`) — https://www.openanatomy.org/atlas-pages/slicer-license.html<br>• `atlasStructure.json` (`53,958 B`, `f878fbe6f7f6c135b4c2a364e37a53f576f5c59e81528008bf5ce35f500d71e7`) — https://www.openanatomy.org/atlases/nac/knee-2016-09/atlasStructure.json | Must preface Part B text with: *"All or portions of this licensed product (such portions are the 'Software') have been obtained under license from The Brigham and Women's Hospital, Inc. and are subject to the following terms and conditions:"* + non-clinical disclaimer + no Brigham endorsement. | MRI knee structure reconciliation (`48` structures vs `lower_limb`). |
| **TotalSegmentator** | **Split License:**<br>• **Datasets:** `CC BY 4.0` (CT Zenodo `6802613`, MR Zenodo `11367004`)<br>• **Code & Open Weights:** `Apache-2.0` (`total`, `total_mr`, `teeth`, `vertebrae_body`, etc.)<br>• **Gated Subtasks:** Non-commercial academic OR commercial license (`jakob.wasserthal@usb.ch`)<br>• `brain_aneurysm`: `CC BY-NC 4.0` (no commercial) | • `LICENSE` (`11,357 B`, `c71d239df91726fc519c6eb72d318ec65820627232b2f796219e87dcf35d0ab4`) — https://raw.githubusercontent.com/wasserth/TotalSegmentator/master/LICENSE<br>• `README.md` (`45,689 B`, `015eab2d28568360b43c2c7a8e91da0cf5fd445934ad0a9b58b38f3d862eca88`) — https://raw.githubusercontent.com/wasserth/TotalSegmentator/master/README.md<br>• Zenodo CT `6802613` (`9743a533376ea4d6b4f37d7edf5fa300c0eb82964a9a77b4a147a7d500bda2df`), MR `11367004` (`f2f812489bc7cf3c156c506254a850ae5018446ecaf72f22d9fe4fe849720c17`) | Cite Wasserthal et al., *Radiology: AI* 2023; verify task license before using any pretrained weights commercially. | Reference/QA distinction only; **not** shipped in SonoBody. |
| **NYSORA** | All Rights Reserved (`COPYRIGHT 2026 © NYSORA`) | • Probe (`1a0c39acc31301e0f28d409d73fc658aec5902db57049925cd7418b34e958a73`) — https://www.nysora.com/ | **Editorial Reference Only** — strictly zero NYSORA text, diagrams, ultrasound images, videos, or meshes copied or redistributed. | Editorial comparison of block nomenclature only. |

---

## 3. Explicit Third-Party Non-Commercial (`CC-BY-NC`) Screen

Screening all `2,416` rebuilt v5.3 shipped mesh entries (`2,405` regional pod structures across 7 pods in [`pipeline/provenance.json`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/provenance.json) + `11` `body_shell` meshes in `public/models/body_shell_manifest.json`) against the non-commercial third-party embeddings disclosed in Z-Anatomy's `Readme.md` / `Z-LICENSE`:

| Third-Party Embed in Z-Anatomy | Upstream License | Found in SonoBody v5.3? | Shipped Mesh Impact | v5.3 Disposition |
| :--- | :--- | :--- | :--- | :--- |
| **Lissie Cowley — `Kidney`** | `CC BY-NC 4.0` | **NO** (`0` matches; v4 `Kidney.r` `2,322` tris removed) | **Eliminated** — bilateral `thorax_abd` (`kidney`, `kidney_l`, `renal_sinus_r/l`, `renal_pelvis_r/l`) and `spine_pain` (`kidney_r/l`, `renal_sinus_r/l`, `renal_pelvis_r/l`) are `original_authored_vh_reference` (`12` meshes total) plus `perirenal_fascia_r/l`. | **RESOLVED & VERIFIED CLEAN** (`0` Z-Anatomy Kidney / Renal pelvis derivatives). |
| **Univ. of Dundee School of Medicine — `Anatomy of the Inner Ear`** | `CC BY-NC-SA 4.0` | **NO** (`0` matches across all `2,416` shipped meshes) | None (no cochlea, vestibule, semicircular canals, or ossicles shipped). | **NOT USED** — Excluded from `head_face` catalog. |
| **Univ. of Dundee CAHID — `Cranial Nerves and Foramina`** | `CC BY 4.0` | **YES** (cranial nerves & skull base foramina in `head_face` & `neck_bp`) | Compatible with both `CC BY-SA 4.0` and commercial `CC BY 4.0` clean-room use. | Retain credit in attribution notice. |
| **Univ. of Washington — `Brainder` & `White matter`** | `CC BY-SA 3.0` (Attribution & ShareAlike required) | **YES** (`head_face` bilateral brain cortex/white matter/cerebellum/corpus callosum meshes shipped) | `corpus_callosum` and cranial brain parenchyma/white-matter/cerebellar meshes (`brain_cerebrum_r/l`, `brain_white_matter_r/l`, `cerebellum_r/l`, `thalamus_basal_r/l`, `brainstem`) are compatible with v5.3 `CC BY-SA 4.0` / `CC BY-SA 3.0` distribution. | Credited in `provenance.json`, `rights_register.json`, and notice; commercial proprietary rebuild (Section 6) excludes all `CC BY-SA` Z-Anatomy/Brainder geometry. |

---

## 4. Per-Region & Per-Asset-Category Rights Matrix (`2,416` v5.3 Shipped Meshes)

### 4.1 By Asset Category (`provenanceClass`)

| Asset Category (`provenanceClass`) | Shipped Count | Reference Rights | Adaptation Rights | Web / Offline Distribution Rights | Commercial Distribution Status |
| :--- | :---: | :--- | :--- | :--- | :--- |
| `z_anatomy_direct` | `1,895` (`1,884` pod + `11` `body_shell`) | `CC BY-SA 4.0` / `CC BY-SA 3.0` (pre-2027 Z-Anatomy & UW Brainder; `Kidney.r/l` removed) | Permitted under `CC BY-SA 4.0` / `CC BY-SA 3.0` | Permitted under `CC BY-SA 4.0` / `CC BY-SA 3.0` (with app/model source sharing per FAQ) | ShareAlike open-only unless rebuilt directly from BodyParts3D (`CC BY 4.0`) |
| `z_anatomy_compartment_filled` | `148` | Derived from `Startup.blend` (`CC BY-SA 4.0`) | Derivative under `CC BY-SA 4.0` | Permitted under `CC BY-SA 4.0` (with source sharing) | ShareAlike open-only until SDF fill is re-run on BodyParts3D (`CC BY 4.0`) base |
| `z_anatomy_extruded_sheet` | `105` | Derived from `Startup.blend` (`CC BY-SA 4.0`) | Derivative under `CC BY-SA 4.0` | Permitted under `CC BY-SA 4.0` (with source sharing) | ShareAlike open-only until re-extruded from BodyParts3D (`CC BY 4.0`) base |
| `reconstructed_from_references` | `209` | Original SonoBody swept tubes informed by NLM VH Female (PD) & HuBMAP HRA (`CC BY 4.0`) | Full SonoBody author rights | Permitted; co-packaged inside pod GLBs carrying Z-Anatomy `CC BY-SA 4.0` meshes | **Clean-room portable** (proprietary-ready once packaged into BodyParts3D + VH + HRA GLB) |
| `procedural_sheet` | `47` | Procedural shells; sheets offset from Z-Anatomy surfaces inherit SA coupling | Original algorithm; SA coupling follows parent mesh | Permitted under `CC BY-SA 4.0` (with source sharing) | Clean-room portable once offset from BodyParts3D / VH parent meshes |
| `original_authored_vh_reference` | `12` (`kidney`/`kidney_l`/`renal_sinus_r,l`/`renal_pelvis_r,l` across `thorax_abd` + `spine_pain`) | Clean-room NLM VH Female (`avf1588a`, `avf1645a`) anatomical reference | Full SonoBody author rights (`0` Z-Anatomy vertices) | Permitted; zero NC restrictions | **Clean-room portable** |

### 4.2 By Shipped Region (`2,416` Total = `2,405` Pod + `11` Shell)

| Region | Meshes | `z_anatomy_*` (`direct` / `filled` / `sheet`) | Original / Procedural (`reconstructed` / `sheet` / `vh_ref`) | NC Conflicts | v5.3 Posture & Open Release Status |
| :--- | :---: | :---: | :---: | :---: | :--- |
| `body_shell` | `11` | `11 / 0 / 0` | `0 / 0 / 0` | `0` | `CC BY-SA 4.0` clean open release (skeleton, bilateral lungs, trachea, heart, liver, spleen, stomach, bladder, eyes, tongue, skin) |
| `head_face` | `482` | `394 / 8 / 6` | `57 / 17 / 0` | `0` | `CC BY-SA 4.0 / CC BY-SA 3.0` (includes multi-part eyes/orbit, tongue/oral/pharynx, Dundee CAHID `CC BY 4.0` CNs & UW Brainder `CC BY-SA 3.0` cranial brain/white matter) |
| `neck_bp` | `532` | `397 / 40 / 14` | `77 / 4 / 0` | `0` | `CC BY-SA 4.0` clean open release (includes pharynx, laryngeal airway, vocal/arytenoid muscles, cervical cord/roots/dura, shoulder ligaments/bursae & distal arm transition) |
| `thorax_abd` | `366` | `271 / 38 / 16` | `24 / 11 / 6` | **`0`** | **`CC BY-SA 4.0` clean open release** (`Kidney.r/l` replaced by bilateral `original_authored_vh_reference` kidneys, sinuses & pelves) |
| `spine_pain` | `174` | `132 / 10 / 6` | `13 / 7 / 6` | **`0`** | **`CC BY-SA 4.0` clean open release** (includes bilateral `original_authored_vh_reference` kidneys, sinuses & pelves) |
| `hip` | `351` | `300 / 6 / 15` | `26 / 4 / 0` | `0` | `CC BY-SA 4.0` clean open release |
| `lower_limb` | `281` | `217 / 18 / 30` | `12 / 4 / 0` | `0` | `CC BY-SA 4.0` clean open release |
| `upper_limb` | `219` | `173 / 28 / 18` | `0 / 0 / 0` | `0` | `CC BY-SA 4.0` clean open release (new 7th pod: bilateral arm, elbow, forearm, wrist & hand skeleton/compartments/tunnels/neurovasculature) |

### 4.3 Bundled Offline Computer-Vision Models (`v5.4.0`, `Apache-2.0`)

| Asset Path | Size | Upstream Project & License | SHA-256 Digest | Redistribution & Offline Caching |
| :--- | :---: | :--- | :--- | :--- |
| `public/mediapipe/face_landmarker.task` | `3.6 MB` (`3,758,596` B) | Google MediaPipe Vision Tasks (`Apache-2.0`) | `64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff` | Permitted under `Apache-2.0`; precached locally by [`public/sw.js`](file:///home/antigravity/sgeoffreycctang/sonobody/public/sw.js) with zero external CDN runtime fetches |
| `public/mediapipe/hand_landmarker.task` | `7.5 MB` (`7,819,105` B) | Google MediaPipe Vision Tasks (`Apache-2.0`) | `fbc2a30080c3c557093b5ddfc334698132eb341044ccee322ccf8bcf3607cde1` | Permitted under `Apache-2.0`; precached locally by [`public/sw.js`](file:///home/antigravity/sgeoffreycctang/sonobody/public/sw.js) with zero external CDN runtime fetches |

---

## 5. HuBMAP HRA Modification Log Template (Required under CC BY 4.0)

When SonoBody v5.0 integrates HuBMAP HRA vascular geometries or ASCT+B terminology mappings:
- **Ref-Organ BV Female/Male v1.3 (`HBM322.KKFC.394`, `HBM473.XTPP.725`):** Retained node/crosswalk FMA & UBERON identifiers (`125` female / `123` male crosswalk rows); regional pod extraction converts Maya/Babylon GLB meters to SonoBody pod-local Three.js frames, runs watertight manifold repair (`check_topology.py`), and adds ultrasound acoustic tissue metadata.
- **ASCT+B Tables (`PNS v1.4`, `BV v1.11`, `Muscular v1.4`):** Used unmodified for structure/ontology reconciliation (`UBERON`/`FMA` mapping) and parental hierarchy verification (`VISIBLE_HUMAN_CROSSCHECK.md`).

---

## 6. Clean-Room Proprietary Rebuild Blueprint

If closed-source commercial licensing without `CC BY-SA 4.0` / `Z-LICENSE` FAQ app-source sharing becomes essential, replace `Startup.blend` completely with the following stack:

1. **Base Bones, Muscles, Cartilages, Viscera & Major Trunks → BodyParts3D Direct (`CC BY 4.0`):** Download raw meshes directly from DBCLS (`https://dbarchive.biosciencedbc.jp/en/bodyparts3d/`). Retains commercial compatibility with attribution (`"BodyParts3D, © The Database Center for Life Science licensed under CC Attribution 4.0 International"`), zero ShareAlike copyleft, and zero Blender GPLv3 add-on dependency.
2. **Kidney, Habitus & Cross-Sectional Organ/Fascial Planes → NLM Visible Human Female (`0.33 mm`, Public Domain):** Author original watertight kidney mesh (`thorax_abd`), Gerota/thoracolumbar fascial planes, and female subcutaneous/adipose compartments directly from NLM cryosections (`"Courtesy of the U.S. National Library of Medicine"`).
3. **Vascular Trees & Ontology Crosswalks → HuBMAP HRA (`CC BY 4.0`):** Use `blood-vasculature-female/v1.3` & `male/v1.3` GLBs + `ASCT+B` tables (`PNS v1.4`, `BV v1.11`, `Muscular v1.4`) with DOI citations and modification log.
4. **Knee Validation / Reference → Open Anatomy SPL Knee (`3D Slicer License Part B`):** Optional geometry/labelmap reference with Part B preface notice and research-only disclaimer.
5. **Original SonoBody Authored Layer (Proprietary):** Re-run [`pipeline/nerve_profiles.py`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/nerve_profiles.py), [`pipeline/sheet_utils.py`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/sheet_utils.py), [`pipeline/fill_pod.py`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/fill_pod.py), and [`pipeline/fill_neck_bp.py`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/fill_neck_bp.py) in standalone Python (`trimesh` + `manifold3d`, **not** Blender GPLv3 add-ons) against BodyParts3D + NLM VH Female + HuBMAP HRA parent surfaces, preserving 100% of `src/` ultrasound physics, biomechanics, tracking, and 38 presets as proprietary-capable code.
