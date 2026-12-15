# SonoBody v5.0 Bilateral Coverage Matrix & `.r` Source Audit Reconciliation

**Machine-Readable Matrix:** [`pipeline/bilateral_coverage_matrix.json`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/bilateral_coverage_matrix.json)  
**Inputs Audited:** [`pipeline/source_audit_full.csv`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/source_audit_full.csv), `.cache/source_audit_all_objects.json` (`7,184` objects / `1,944` collections), `.cache/source_curves_mm.json` (`Startup.blend` SHA-256 `9f08a17ea0115fed80b2a73ecdf0a1bc2ab2f6956f37c593ce23d513ea35afcd`)

---

## 1. Full `Startup.blend` Inventory & Bilateral Pairing (`7,184` Objects)

| Metric | Count | Breakdown |
| :--- | :---: | :--- |
| **Total Blender Objects** | `7,184` | `MESH: 4,569`, `FONT: 1,660`, `CURVE: 951`, `LIGHT: 3`, `CAMERA: 1` (`1,944` collections) |
| **All Objects by Side Suffix** | `7,184` | `mid: 4,111`, `.r: 1,367`, `.l: 1,362`, `.i (landmark pins): 344` |
| **Non-Empty MESH/CURVE by Side** | `3,915` | `.r: 1,352`, `.l: 1,350`, `mid: 1,213` |
| **Paired `.r` ↔ `.l` Objects** | `1,344` | `1,302 / 1,344` (`96.9%`) are exact sagittal X-mirror pairs (`< 0.1 mm` bounding-box diff); `30` pairs differ by `> 1.0 mm` |
| **Unpaired `.r` Only (`8`)** | `8` | `Iliocostalis colli muscle`, `Intra-articular ligament of head of rib`, `Intermediate bronchus`, `Middle lobar bronchus`, `Right testicular artery` (`Left` lacks `.l`), `Zonular fibers-curve`, plus 2 naming typos (`Insular branches of MCA (M2)`, `MCA (M3-segment)` hyphenated differently on `.l`) |
| **Unpaired `.l` Only (`6`)** | `6` | `Cochlear nerve`, `Common plantar digital branches of medial plantar nerve`, `Ulnopisiform ligament`, `Descending branch of lateral circumflex femoral artery` (`.r` side lacks `.r` suffix!), plus 2 MCA hyphen variants |

---

## 2. Exact Reconciliation of All `389` `.r` Keyword Objects (`178 → 218` Matched; `211 → 171` Unmatched)

Across all non-empty `.r` objects matching the audit keyword regex (`artery`, `vein`, `nerve`, `fascia|aponeurosis|septum|retinaculum`), `178` matched in the v4.0 baseline (`202` per-region curve floor rows: `156` varying radii, `85` flattened to uniform under v4 floors). In SonoBody v5.0, **`+40` additional `.r` keyword objects were recovered** (including **`20 / 20` `high_priority_recover`**, **`10` `deferred_sub_resolution`**, and **`10` `grouped_into_parent_structure`** items), raising direct coverage to **`218 / 389`**, leaving `171` explicitly accounted unmatched objects:

| Keyword Group | Total `.r` | v4 Matched | v5 Matched (`+Delta`) | v5 Unmatched | Remaining `outside_pod_roi` | Remaining `non_target_cns_nucleus` | Remaining `grouped_into_parent_structure` | Remaining `deferred_sub_resolution` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Artery** | `161` | `54` | `67` (`+13`) | `94` | `34` | `37` | `7` | `16` |
| **Vein** | `72` | `38` | `50` (`+12`) | `22` | `13` | `2` | `0` | `7` |
| **Nerve** | `118` | `63` | `69` (`+6`) | `49` | `28` | `16` | `1` | `4` |
| **Fascia / Aponeurosis / Septum / Retinaculum** | `38` | `23` | `32` (`+9`) | `6` | `6` | `0` | `0` | `0` |
| **Total** | **`389`** | **`178`** | **`218` (`+40`)** | **`171`** | **`81`** | **`55`** | **`8`** | **`27`** |

> **Note on Non-Keyword Clinical Candidates:** `Parotid duct.r` (`CURVE`, `head_face` `PAROTID` preset -> `head_face:parotid_duct`) was **recovered in v5.0**. `Submandibular duct.r` remains unextracted in `nonKeywordHighPriorityCandidates` (`v5Matched = false`, `BILATERAL_COVERAGE_MATRIX` tracks it transparently for the `SUBMAND` ductal view).

### 2.1 Recovered `.r` Priority & Sub-Structure Additions (`+40` Keyword `.r` Objects + `Parotid duct.r`)

| Z-Anatomy Source Name (`.r`) | Type | Target Pod & Shipped ID | Raw Radius / Source Size | `.l` Pair Symmetric? | Clinical Rationale |
| :--- | :---: | :--- | :---: | :---: | :--- |
| `(Deep branch of transverse cervical artery).r` | `CURVE` | `neck_bp:trans_cerv_deep_a` | `r=0.4..1.4 mm` | Yes (`<0.1 mm`) | Dorsal scapular / deep TCA crossing brachial plexus trunks |
| `(Superficial branch of transverse cervical artery).r` | `CURVE` | `neck_bp:trans_cerv_sup_a` | `r=0.6..1.1 mm` | Yes (`<0.1 mm`) | Superficial cervical artery traversing posterior triangle over scalenes |
| `Transverse facial artery.r` | `CURVE` | `head_face:trans_facial_a` | `r=0.5..0.8 mm` | Yes (`<0.1 mm`) | Superficial masseteric course parallel to zygomatic arch & parotid duct |
| `Angular artery.r` / `Angular vein.r` | `CURVE` | `head_face:angular_a` / `angular_v` | `r=0.25..1.2 mm` | Yes (`<0.1 mm`) | Medial canthal vascular danger structures |
| `Common facial vein.r` | `CURVE` | `head_face:common_facial_v` | `r=1.3..1.4 mm` | Yes (`<0.1 mm`) | Large venous trunk draining facial/retromandibular veins into IJV |
| `Deep cervical artery.r` | `CURVE` | `neck_bp:deep_cervical_a` | `r=0.2..1.0 mm` | Yes (`<0.1 mm`) | Deep posterior neck landmark beside semispinalis capitis/cervicis |
| `Epicranial aponeurosis.r` | `MESH` | `head_face:epicranial_aponeurosis` | Sheet mesh | Yes (`<0.1 mm`) | Galea aponeurotica hyperechoic plane over frontal/parietal bone |
| `Parotid duct.r` *(non-keyword)* | `CURVE` | `head_face:parotid_duct` | `CURVE` | Yes (`<0.1 mm`) | Stensen duct over masseter (salivary ultrasound hallmark) |
| `Subscapular artery.r` / `Subscapular vein.r` | `CURVE` | `neck_bp:subscapular_a` / `subscapular_v` | `r=0.2..1.5 mm` | Yes (`<0.1 mm`) | Major third-part axillary branch in axillary/costoclavicular window |
| `Anterior circumflex humeral vein.r` | `CURVE` | `neck_bp:achv` | `r=0.5..1.1 mm` | Yes (`<0.1 mm`) | Companion vein to already-shipped `acha` |
| `Lateral` & `Medial intermuscular septum of arm.r` | `MESH` | `neck_bp:lat_im_septum_arm`, `med_im_septum_arm` | Sheet mesh | Yes (`<0.1 mm`) | Humeral compartment septa separating radial, median, and ulnar nerves |
| `Genicular veins.r` | `CURVE` | `lower_limb:genicular_v` | `r=0.5..2.2 mm` | Yes (`<0.1 mm`) | Companion veins to the genicular arteries in posterior knee space |
| `Lateral` & `Medial patellar retinaculum.r` | `MESH` | `lower_limb:lat_patellar_ret`, `med_patellar_ret` | Sheet mesh | Yes (`<0.1 mm`) | Peripatellar fascial bands adjacent to infrapatellar saphenous branches |
| `Anterior` & `Posterior intermuscular septum of leg.r` | `MESH` | `lower_limb:ant_im_septum_leg`, `post_im_septum_leg` | Sheet mesh | Yes (`<0.1 mm`) | Crural septa bounding fibular compartment & superficial fibular / sural nerves |
| `Superior` & `Inferior fibular retinaculum.r` | `MESH` | `lower_limb:sup_fibular_ret`, `inf_fibular_ret` | Sheet mesh | Yes (`<0.1 mm`) | Lateral ankle retinacular tunnels opposite flexor retinaculum |
| *Plus `20` subdivision/in-ROI vessels & nerves* | `CURVE` | `head_face` (`mylohyoid_n`, `occipital_v`, `submental_a/v`, `retromandibular_ant/post_v`), `neck_bp` (`axillary_musc_n`, `symp_nerves`, `inf_lat_brach_cut_n`), `thorax_abd` (`musculophrenic_a/v`, `lumbar_a/v`), `spine_pain` (`iliolumbar_lumbar/spinal_a`, `lat_sacral_v`, `pfcn_ant/post_root`), `hip` (`iia_ant/post`, `pfcn_ant/post_root`) | Varied source splines | Yes (`<0.1 mm`) | Replaces coarse grouped trunks with exact sonographic branches |

### 2.2 Summary of Remaining `171` Unmatched `.r` Classifications

- **`outside_pod_roi` (`81`):** Distal arm/forearm/wrist/hand vessels, nerves & fasciae (`Z < 1180 mm` below `neck_bp`, e.g., `Radial/Ulnar a./v.`, `(Communicating branch of median nerve with ulnar nerve).r` at `Z = 854–868 mm`, `Antebrachial fascia`, `Palmar aponeurosis`, `PIN/AIN/digital branches`) plus forefoot/toe/perineal structures outside the 6 shipped pod ROIs.
- **`non_target_cns_nucleus` (`55`):** Brainstem/CN motor nuclei, intracranial special-sensory/oculomotor CNs (`I`, `II`, `III`, `IV`, `VI`, `VIII`), meningeal/intraorbital vessels, and cerebral Circle of Willis arteries occluded behind intact adult skull cortex.
- **`deferred_sub_resolution` (`27`):** Remaining minor in-ROI mucosal, dental, labial, or cutaneous twigs (e.g., `Superior/Inferior labial`, `Lingual vein`, `Greater/Descending palatine`, `Ethmoidal/Sphenopalatine`, `Superior thyroid vein`, `Circumflex scapular`, `Medial/Intermediate dorsal cutaneous n. of foot`).
- **`grouped_into_parent_structure` (`8`):** Proximal/sub-part segments represented intact by their parent structure (`Frontal branch of STA.r`, `Sensory/Motor root of trigeminal nerve.r`, `First/Second/Supreme posterior intercostal a.r`, `Anterior/Posterior branch of renal a.r`).

---

## 3. Left vs. Right Symmetry, True Anatomical Asymmetry & Runtime Mirror Caveats

### 3.1 What Our Runtime Sagittal Mirror Covers Accurately

Implemented in [`src/core/coordinateFrames.ts`](file:///home/antigravity/sgeoffreycctang/sonobody/src/core/coordinateFrames.ts) (`mirrorLateralityX`, `mirrorProbeBasisX`), [`src/main.ts`](file:///home/antigravity/sgeoffreycctang/sonobody/src/main.ts) (`syncPodLaterality`, `pod.root.scale.set(-1, 1, 1)`), and [`src/labelmap.ts`](file:///home/antigravity/sgeoffreycctang/sonobody/src/labelmap.ts) (auto `gl.frontFace(CW)` on `det = -1`):
- Preserves separation between `det = -1` sagittal reflection and `SO(3)` probe quaternions while negating vertex X, normal X, fibre UVs, and contact features.
- **Empirical Source Validation:** `1,302 / 1,344` (`96.9%`) paired `.r`/`.l` objects in `Startup.blend` match exact sagittal reflection within `< 0.1 mm`, making mirroring anatomically exact for `head_face` (extracranial), upper `neck_bp`, `spine_pain` (which also ships explicit L/R paraspinal pairs `multifidus_r/l`, `psoas_r/l`, `ant_root_r/l`, `spinal_drg_r/l`), `hip` musculoskeletal/neurovascular targets, and all of `lower_limb`.

### 3.2 True Anatomical Asymmetries & Explicit Left-Side Mirror Caveats

| Structure / Region | Measured `Startup.blend` Coordinates (World mm) | True Anatomical Asymmetry | Runtime Mirror Caveat |
| :--- | :--- | :--- | :--- |
| **Aortic Arch & Thoracic / Abdominal Aorta** | `Aortic arch` `X=-8.0..+31.7`, `Z=1355..1397`; `Thoracic aorta` `X=-0.5..+31.0`; `Abdominal aorta` `X=-3.8..+19.1` (`thorax_abd:abd_aorta`) | Aortic arch & descending aorta sit **left of midline** (`+X`), shifting intercostal/lumbar artery origins asymmetrically (`Posterior intercostal arteries` `31.36 mm` bilateral X diff). | Left-side `thorax_abd` mirror flips `abd_aorta` onto the right side of the spine. |
| **SVC, IVC & Brachiocephalic Veins** | `SVC` `X=-28.8..-3.9`; `IVC (abd)` `X=-18.7..-0.2` (`thorax_abd:ivc`); `R. brachioceph. v.` `X=-29.4..-4.2` vs `L. brachioceph. v.` `X=-24.9..+30.4` | SVC & IVC sit **right of midline** (`-X`); left brachiocephalic vein crosses obliquely behind manubrium; left common iliac vein crosses midline (`17.29 mm` bilateral diff). | Left-side `thorax_abd` mirrors IVC to the left; Left `neck_bp` mirrors the short vertical right brachiocephalic vein instead of the oblique left vein. |
| **Azygos vs. Hemiazygos System** | `Azygos vein` `X=-17.9..-5.7`; `Hemi-azygos` `X=-15.9..+23.9`; `Accessory hemi-azygos` `X=-13.7..+32.1` | Right paravertebral azygos arch drains into SVC; left side drains via hemi-azygos & accessory hemi-azygos. | Not shipped in v4 pods; do not mirror if added to thoracic paravertebral pods. |
| **Liver vs. Spleen** | `Liver` `X=-114.7..+92.0, Z=1091..1258` (`thorax_abd:liver`); `Spleen` `X=+55.6..+113.9, Z=1126..1197` | Liver dominates RUQ; spleen sits in LUQ (`Spleen` not in `thorax_abd`). | Left-side `thorax_abd` mirror places mirrored liver in LUQ instead of spleen + stomach. |
| **Left vs. Right Kidney Levels** | `Kidney.r` `Z=1041.6..1146.0` vs `Kidney.l` `Z=1059.3..1165.2` (**`19.19 mm` bilateral Z diff**) | **Right kidney sits `~18–19 mm` lower** than Left kidney due to right hepatic lobe. | Left-side `thorax_abd` mirror places left kidney `~18 mm` too caudal (`QLB` caveat); v5 clean-room kidney rebuild should document or apply a Left cranial offset. |
| **Thoracic Duct & Cervical Great Arteries** | `Thoracic duct` = `0` objects in `Startup.blend`; `Brachiocephalic trunk` `X=-19.0..+17.0` vs `L. subclavian` & `LCCA` directly off aortic arch | **Thoracic duct** enters left Pirogoff venous angle (critical hazard in Left `SCB`/`ISB`); RLN loops around right subclavian a. vs left aortic arch; `Vagus nerve (X)` differs by `241.3 mm` in Z-Anatomy. | Left-side `neck_bp` shows right-type brachiocephalic origin geometry and omits the left thoracic duct hazard. |
| **Right (3-lobe) vs. Left (2-lobe) Lung** | `Right lung` (`sup/mid/inf`) in `neck_bp` & `thorax_abd` vs `Left lung` (`sup/inf` + cardiac notch, present in `body_shell:shell_lungs`) | Right lung has 3 lobes + intermediate bronchus; left lung has 2 lobes + cardiac notch. | Left-side `neck_bp`/`thorax_abd` mirror displays a mirrored 3-lobe lung instead of 2-lobe + cardiac notch. |
| **Iliopsoas Fascia Source Offset** | `Iliopsoas fascia.r` `Z=782.0` vs `.l` `Z=792.7` (`16.02 mm` diff in `Startup.blend`) | Minor source mesh trimming discrepancy on `.l` vs `.r` in `Startup.blend`. | Runtime mirror uses the more complete `.r` sheet cleanly on both sides. |
