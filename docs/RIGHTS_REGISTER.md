# SonoBody v6.0.0 Source Licensing & Per-Asset Rights Register

**Machine-Readable Register:** [`pipeline/rights_register.json`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/rights_register.json) (`generatedAt: 2026-12-25T11:02:57Z`, **`3,061` audited meshes = `3,049` regional + `12` `body_shell`**, **`0` NC conflicts**; top-level `schemaVersion` metadata reads `"5.6.0"`)  
**Paired Inventories:** [`pipeline/provenance.json`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/provenance.json) (`schemaVersion: 6.0.0`, `3,049` regional structures, **`0` NC leaks**) · [`pipeline/source_to_production_audit.json`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/source_to_production_audit.json) (`v6.0.0`, `7,184` objects audited → `3,061` `INCLUDED`, `4,123` `EXCLUDED`, **`132/132` NC blocked, `0` leaks**)  
**Verification Script:** [`pipeline/fetch_external_references.py`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/fetch_external_references.py)  
**Source Provenance Anchor:** Z-Anatomy `Startup.blend` (`306,838,281` bytes, SHA-256 `9f08a17ea0115fed80b2a73ecdf0a1bc2ab2f6956f37c593ce23d513ea35afcd`, 2023 pre-2027 snapshot, pinned `bb293be` / `TA2.csv` `ba601dc`), staged on Google Drive (`SonoBody_3D_Sources`) and fetched via [`scripts/fetch_startup_blend.py`](file:///home/antigravity/sgeoffreycctang/sonobody/scripts/fetch_startup_blend.py)

---

## 1. Executive Summary & `v6.0.0` Compliance Gate

| Posture | Status | Governing Constraint | Required Action |
| :--- | :--- | :--- | :--- |
| **Non-Commercial Z-Anatomy Assets (`Kidney*`, `Renal pelvis*`, `Inner Ear*`)** | **132/132 BLOCKED (`0` LEAKS)** | Lissie Cowley `Kidney` (`CC BY-NC 4.0`) and Univ. of Dundee `Anatomy of the Inner Ear` (`CC BY-NC-SA 4.0`) are incompatible with both open ShareAlike (`CC BY-SA 4.0`) and commercial distribution. | **Enforced & Replaced:** `20` clean-room NLM VH Female-referenced renal pod meshes + `body_shell:shell_kidneys` (`NLM VH PD`), and `22` clean-room bilateral middle/inner ear / ossicles / `tympanic_membrane` / `CN VIII` + nuclei meshes (`zAnatomyObject: null`, `srcObjects: []`). |
| **`v6.0.0` Open Distribution (Web PWA + Offline HTML)** | **PERMITTED UNDER `CC BY-SA 4.0` / `CC BY-SA 3.0` (`0` NC BLOCKERS)** | Pre-2027 Z-Anatomy (`CC BY-SA 4.0`), UW Brainder (`CC BY-SA 3.0`), Dundee CAHID (`CC BY 4.0`), MediaPipe `.task` bundles (`Apache-2.0`), NLM VH Female (`Public Domain`), plus Z-LICENSE FAQ app-source sharing clause (*"integration of (a part of) the model inside an app made to read it requires sharing the modified model and the code of this app"*). | Keep SonoBody source + modified GLBs open under compatible ShareAlike notices, preserve all upstream attributions, and keep `_NC_BLOCKED_RE` (`132/132` blocked) enforced in CI/pipeline audits. |
| **Native iPad App Store (`ARCH-IPAD`) & Proprietary Distribution** | **AUDIT-READY (`provenance.json` per-asset license tag); CLOSED-SOURCE BLOCKED ON Z-ANATOMY** | Closed-source commercial distribution remains gated by Z-Anatomy `CC BY-SA 4.0` / Brainder `CC BY-SA 3.0` copyleft + FAQ app-sharing clause (and 2027+ `CC BY-NC-SA 4.0` split). Per-asset license breakdown (`3,049` regional): `CC BY-SA 4.0` (`2,396`), `original_authored` (`570`), `CC BY 4.0` (`40`), `CC BY-SA 3.0` (`23`), `NLM VH PD` (`20`), **`CC-BY-NC` (`0`)**. | Ship Native iPad App either open-source ShareAlike-compliant with complete attribution/source link, or execute the **Clean-Room Proprietary Rebuild Blueprint** (Section 6) from **BodyParts3D (`CC BY 4.0`)** + **NLM VH Female (PD)** + **HuBMAP HRA (`CC BY 4.0`)** + **Original Authored** geometry. |

---

## 2. Live-Verified External Source Licenses & Checksums

All URLs below were fetched and checksummed by [`pipeline/fetch_external_references.py`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/fetch_external_references.py) into gitignored `.cache/` (`fetch_manifest.json`).

| Source | Exact License Terms | Verified URLs & SHA-256 Checksums | Required Attribution / Modification Log | SonoBody Usage |
| :--- | :--- | :--- | :--- | :--- |
| **Z-Anatomy Models** (`Models-of-human-anatomy`, `Z-LICENSE`) | **Pre-2027:** `CC BY-SA 4.0`<br>**2027+:** `CC BY-NC-SA 4.0`<br>**FAQ App Clause:** App integration requires sharing modified models **and app code**; exported pictures/videos are derivative works. | • `License.txt` (`283 B`, `3998b96450a96fd7557240acf5946486623a48c08b4fb116db9c148518208085`) — https://raw.githubusercontent.com/Z-Anatomy/Models-of-human-anatomy/master/License.txt<br>• `Readme.md` (`4,243 B`, `2439e8ccea759c644bbaf2f6fd48551fe054bfda30fd3d97d8384f75273466b3`) — https://raw.githubusercontent.com/Z-Anatomy/Models-of-human-anatomy/master/Readme.md<br>• `Z-LICENSE` (`2,767 B`, `f461410aaaa55bff70435154eb474eec0d39484aa84d9f8a533e7820296138e8`) — https://docs.google.com/document/d/1peWW_7IiVgTTAwcI_auv38YSJ6qGWRuTMxzzhkRpXIk/export?format=txt | Credit **Gauthier Kervyn / Z-Anatomy (`CC BY-SA 4.0`)**, **Kousaku Okubo / BodyParts3D (`CC BY 4.0`)**, **University of Dundee CAHID (`CC BY 4.0`)**, and **University of Washington (`Brainder` / `White matter`)**; provide ShareAlike link & app/model source. | Primary source for `Startup.blend` (2023 pre-2027 snapshot, adult male baseline). |
| **Z-Anatomy Add-ons & Unity App** | Blender add-ons: `GPL-3.0-or-later`; LluisV Unity repo: `CC BY-SA 4.0` | • `Blender-addons/LICENSE` (`35,149 B`, `3972dc9744f6499f0f9b2dbf76696f2ae7ad8af9b23dde66d6af86c9dfb36986`)<br>• `LluisV/Z-Anatomy LICENSE` (`20,559 B`, `5e7dd512c01cfb822e3253f8f8df923103a64e269deb9bb5303f23b2376cad46`) | Credit Marcin Zielinski, Gauthier Kervyn, Lluis Vinent. | Build-time scene context only; **not** shipped in TypeScript web runtime. |
| **BodyParts3D (DBCLS)** | `CC BY 4.0` | • `lic.html` (`14,694 B`, `34299e45ea0bc9a248af861e13c2a3b2a88ea8d37d776625d8cde894fc0a1441`) — https://dbarchive.biosciencedbc.jp/en/bodyparts3d/lic.html<br>• Portal (`84,660 B`, `75f39165a34985ac28d7c17dd3ad5aa7d49af8d5aa55c9e8e53a09e354f01734`) — https://lifesciencedb.jp/bp3d/ | **Verbatim string required:** `"BodyParts3D, © The Database Center for Life Science licensed under CC Attribution 4.0 International"` | Indirect via Z-Anatomy now; **direct clean-room base** for commercial rebuild. |
| **NLM Visible Human Female (`0.33 mm`)** | **Public Domain** subject to NLM Terms & Conditions (no fees/royalties; no implied endorsement). | • `terms_and_conditions.html` (`18,099 B`, `f1fb494447a54d2190e496410163c8e1fc138a601d83d8c124f267f7103026b3`)<br>• 8 verified `2048×1216` PNGs under `.cache/vh_female_ref/` (`VISIBLE_HUMAN_CROSSCHECK.md`) | **Verbatim credit required:** `"Courtesy of the U.S. National Library of Medicine"` | Cross-sectional check & **clean-room bilateral kidneys (`20` pod meshes + `shell_kidneys`)**. |
| **HuBMAP HRA ASCT+B & Ref-Organ** | `CC BY 4.0` across all 5 objects. | • `PNS v1.4`, `Blood Vasculature v1.11`, `Muscular v1.4` CSVs + `Ref-Organ BV Female/Male v1.3` GLBs (see DOIs below) | Cite object DOIs (`HBM522.KSSW.474`, `HBM837.SFMZ.439`, `HBM556.MVMS.622`, `HBM322.KKFC.394`, `HBM473.XTPP.725`) + modification log (Section 5). | Ontology/terminology reconciliation & clean-room vascular reference. |
| **Open Anatomy SPL Knee Atlas** | **3D Slicer License Part B** (`v1.0`) | • `atlasStructure.json` (`53,958 B`, `f878fbe6f7f6c135b4c2a364e37a53f576f5c59e81528008bf5ce35f500d71e7`) | Brigham and Women's Hospital Part B preface + non-clinical disclaimer + no endorsement. | MRI knee structure reconciliation (`48` structures vs `lower_limb`). |
| **TotalSegmentator** | Split License (`CC BY 4.0` datasets, `Apache-2.0` open weights, gated subtasks) | • `LICENSE` (`11,357 B`, `c71d239df91726fc519c6eb72d318ec65820627232b2f796219e87dcf35d0ab4`) | Cite Wasserthal et al., *Radiology: AI* 2023. | Reference/QA distinction only; **not** shipped in SonoBody. |
| **NYSORA** | All Rights Reserved | • Editorial probe only | Strictly zero NYSORA text, diagrams, images, videos, or meshes copied or redistributed. | Editorial comparison of block nomenclature only. |

---

## 3. Explicit Third-Party Non-Commercial (`CC-BY-NC`) Screen (`3,061` Shipped Meshes)

Screening all **`3,061` shipped meshes** (`3,049` regional pod structures + `12` `body_shell` meshes) against all third-party embeddings disclosed in Z-Anatomy's `Readme.md` / `Z-LICENSE` (`132/132` NC-guarded source objects blocked, **`0` leaks** across `provenance.json`, `rights_register.json`, and `source_to_production_audit.*`):

| Third-Party Embed in Z-Anatomy | Upstream License | Found in `v6.0.0`? | Clean-Room Replacement / Impact | `v6.0.0` Disposition |
| :--- | :--- | :---: | :--- | :--- |
| **Lissie Cowley — `Kidney`** | `CC BY-NC 4.0` | **NO (`0` leaks)** | **Eliminated** — replaced by **`20` clean-room NLM VH Female-referenced pod meshes** (`kidney`/`kidney_r`, `kidney_l`, `renal_sinus_r/l`, `renal_pelvis_r/l`, `renal_pyramids_r/l`, `perirenal_fascia_r/l` across `thorax_abd` and `spine_pain`) + **`body_shell:shell_kidneys`** (`3,056` tris). | **RESOLVED & VERIFIED CLEAN** (`0` Z-Anatomy Kidney / Renal pelvis derivatives). |
| **Univ. of Dundee School of Medicine — `Anatomy of the Inner Ear`** | `CC BY-NC-SA 4.0` | **NO (`0` leaks)** | **Eliminated** — all `22` bilateral middle/inner ear and `CN VIII` structures in `head_face` (`vestibulocochlear_n`, `cochlear_n`, `vestibular_n`, `cochlear_nuclei`, `vestibular_nuclei`, `tympanic_membrane`, `malleus`, `incus`, `stapes`, `cochlea`, `vestibule_semicircular_canals`) are **original clean-room authored** (`zAnatomyObject: null`, `srcObjects: []`). | **RESOLVED & VERIFIED CLEAN** (`0` Dundee Inner Ear derivatives). |
| **Univ. of Dundee CAHID — `Cranial Nerves and Foramina`** | `CC BY 4.0` | **YES** | `40` `CC BY 4.0` entries in `provenance.json`; compatible with both `CC BY-SA 4.0` and commercial `CC BY 4.0` use. | Retain credit in attribution notice. |
| **Univ. of Washington — `Brainder` & `White matter`** | `CC BY-SA 3.0` | **YES** | `23` `CC BY-SA 3.0` cortical/white-matter/cerebellar/callosal meshes in `head_face` (incl. `v6.0.0` 12 cortical lobes & deep nuclei); compatible with open `CC BY-SA 4.0` / `CC BY-SA 3.0` release. | Credited in `provenance.json`, `rights_register.json`, and notice. |

---

## 4. Per-Region & Per-Asset-Category Rights Matrix (`3,061` `v6.0.0` Shipped Meshes)

### 4.1 By Asset Category (`provenanceClass`, `3,049` Regional + `12` `body_shell`)

| Asset Category (`provenanceClass`) | Regional Count | Shell Count | Total | Reference Rights | Web / Offline Rights | Commercial Posture |
| :--- | :---: | :---: | :---: | :--- | :--- | :--- |
| `z_anatomy_direct` | `2,389` | `12`\* | `2,401` | Pre-2027 Z-Anatomy (`CC BY-SA 4.0`), UW Brainder (`CC BY-SA 3.0`), Dundee CAHID (`CC BY 4.0`) | Permitted (open source & modified models) | ShareAlike open-only until BodyParts3D swap |
| `z_anatomy_grouped` | `33` | `0` | `33` | Pre-2027 Z-Anatomy (`CC BY-SA 4.0`) / UW Brainder (`CC BY-SA 3.0`) | Permitted (open source & modified models) | ShareAlike open-only until BodyParts3D swap |
| `z_anatomy_mesh` / `z_anatomy_curve` | `23` (`12`/`11`) | `0` | `23` | Pre-2027 Z-Anatomy (`CC BY-SA 4.0`) | Permitted (open source & modified models) | ShareAlike open-only until BodyParts3D swap |
| `original_authored` | `481` | `0` | `481` | Original SonoBody procedural geometry (`0` Z-Anatomy vertices) | Permitted; zero NC restrictions | **Clean-room portable** |
| `original_authored_vh_reference` | `68` | `0`\* | `68` | Includes `20` `NLM VH PD` renal meshes + `22` clean-room ear/`CN VIII` + authored landmarks | Permitted; zero NC restrictions | **Clean-room portable** |
| `clean_room_procedural` | `55` | `0` | `55` | Original SonoBody procedural structures (e.g., `thorax_abd` / `spine_pain` clean-room lumens, ducts, layers) | Permitted; zero NC restrictions | **Clean-room portable** |
| **Total** | **`3,049`** | **`12`** | **`3,061`** | **`0` `CC-BY-NC` leaks (`132/132` blocked)** | **Permitted under open SA** | **See Section 6** |

*\*Note: `body_shell:shell_kidneys` (`3,056` tris) is a clean-room NLM VH Female-referenced mesh (`docs/SOURCE_TO_PRODUCTION_AUDIT.md`), although `rights_register.json` groups all `12` `body_shell` entries under `z_anatomy_direct` in its region summary.*

### 4.2 By Shipped Region (`3,061` Total = `3,049` Regional + `12` `body_shell`)

| Region | Total | `z_anatomy_*` (`direct`/`grouped`/`mesh`/`curve`) | Original / Clean-Room (`authored`/`vh_ref`/`procedural`) | NC Conflicts | `v6.0.0` Open Release Posture |
| :--- | :---: | :---: | :---: | :---: | :--- |
| `body_shell` | `12` | `12` (`11` Z-Anatomy + clean-room `shell_kidneys`\*) | see note\* | **`0`** | `CC BY-SA 4.0` + `NLM VH PD` (`shell_kidneys`) |
| `head_face` | `595` | `431 / 27 / 0 / 0` | `112 / 25 / 0` | **`0`** | `CC BY-SA 4.0 / CC BY-SA 3.0 / CC BY 4.0` + clean-room ear/`CN VIII` (`22` meshes, `zAnatomyObject: null`) |
| `neck_bp` | `621` | `539 / 0 / 0 / 0` | `79 / 3 / 0` | **`0`** | `CC BY-SA 4.0` clean open release (incl. clean-room `alar_fascia`, `buccopharyngeal_fascia`, `right_lymphatic_duct`) |
| `thorax_abd` | `469` | `303 / 0 / 12 / 11` | `81 / 10 / 52` | **`0`** | `CC BY-SA 4.0` + `10` clean-room VH renal meshes (`kidney`, `kidney_l`, sinuses, pelves, pyramids, perirenal fasciae) |
| `spine_pain` | `214` | `162 / 0 / 0 / 0` | `39 / 10 / 3` | **`0`** | `CC BY-SA 4.0` + `10` clean-room VH renal meshes (`kidney_r/l`, sinuses, pelves, pyramids, perirenal fasciae) |
| `hip` | `388` | `324 / 0 / 0 / 0` | `64 / 0 / 0` | **`0`** | `CC BY-SA 4.0` clean open release (adult male baseline; female pod variant planned `v6.1+`) |
| `lower_limb` | `403` | `334 / 0 / 0 / 0` | `69 / 0 / 0` | **`0`** | `CC BY-SA 4.0` clean open release |
| `upper_limb` | `359` | `296 / 6 / 0 / 0` | `37 / 20 / 0` | **`0`** | `CC BY-SA 4.0` clean open release |
| **Total** | **`3,061`** | **`2,457` (incl. `shell_kidneys`\*)** | **`604`** | **`0`** | **`132/132` NC blocked, `0` leaks** |

### 4.3 Bundled Offline Computer-Vision Models (`Apache-2.0`)

| Asset Path | Size | Upstream Project & License | SHA-256 Digest | Redistribution & Offline Caching |
| :--- | :---: | :--- | :--- | :--- |
| `public/mediapipe/face_landmarker.task` | `3.6 MB` (`3,758,596` B) | Google MediaPipe Vision Tasks (`Apache-2.0`) | `64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff` | Precached locally by [`public/sw.js`](file:///home/antigravity/sgeoffreycctang/sonobody/public/sw.js), `0` CDN fetches |
| `public/mediapipe/hand_landmarker.task` | `7.5 MB` (`7,819,105` B) | Google MediaPipe Vision Tasks (`Apache-2.0`) | `fbc2a30080c3c557093b5ddfc334698132eb341044ccee322ccf8bcf3607cde1` | Precached locally by [`public/sw.js`](file:///home/antigravity/sgeoffreycctang/sonobody/public/sw.js), `0` CDN fetches |

---

## 5. HuBMAP HRA Modification Log Summary (`CC BY 4.0`)

- **Ref-Organ BV Female/Male v1.3 (`HBM322.KKFC.394`, `HBM473.XTPP.725`):** Retained node/crosswalk FMA & UBERON identifiers (`125` female / `123` male crosswalk rows); regional extraction converts coordinates into SonoBody pod-local Three.js frames, runs watertight manifold repair (`check_topology.py`), and attaches acoustic tissue metadata.
- **ASCT+B Tables (`PNS v1.4`, `BV v1.11`, `Muscular v1.4`):** Used unmodified for ontology reconciliation (`VISIBLE_HUMAN_CROSSCHECK.md`).

---

## 6. Clean-Room Proprietary Rebuild Blueprint

If closed-source commercial licensing without `CC BY-SA 4.0` / `Z-LICENSE` FAQ app-source sharing becomes essential, replace `Startup.blend` completely with:
1. **Base Skeleton, Muscles, Cartilages, Viscera & Major Trunks → BodyParts3D Direct (`CC BY 4.0`)** with verbatim DBCLS attribution.
2. **Kidneys, Habitus & Cross-Sectional Planes → NLM Visible Human Female (`0.33 mm`, Public Domain)** with `"Courtesy of the U.S. National Library of Medicine"`.
3. **Vascular Trees & Ontology Crosswalks → HuBMAP HRA (`CC BY 4.0`)** with object DOIs and modification log.
4. **Knee Validation / Reference → Open Anatomy SPL Knee (`3D Slicer License Part B`)**.
5. **Original SonoBody Authored Layer (Proprietary)** re-run in standalone Python (`trimesh` + `manifold3d`, zero Blender GPLv3 add-on dependency) against the `CC BY 4.0` + PD surfaces above.
