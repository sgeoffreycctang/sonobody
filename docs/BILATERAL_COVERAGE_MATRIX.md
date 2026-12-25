# SonoBody v6.0.0 Bilateral Coverage Matrix & `.r` Source Audit Reconciliation

**Machine-Readable Matrix:** [`pipeline/bilateral_coverage_matrix.json`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/bilateral_coverage_matrix.json) (`generatedAt: 2026-12-25T11:02:57Z`)  
**Inputs Audited:** [`pipeline/source_audit_full.csv`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/source_audit_full.csv), [`pipeline/source_to_production_audit.json`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/source_to_production_audit.json) (`v6.0.0`), `Startup.blend` (`7,184` objects, SHA-256 `9f08a17ea0115fed80b2a73ecdf0a1bc2ab2f6956f37c593ce23d513ea35afcd`)  
**Baseline Sex:** **Adult male** (`0` female reproductive organs; female pelvic/breast variant planned for `v6.1+`)

---

## 1. Full `Startup.blend` Inventory & Bilateral Pairing (`7,184` Objects)

| Metric | Count | Breakdown |
| :--- | :---: | :--- |
| **Total Blender Objects** | `7,184` | `MESH: 4,569`, `FONT: 1,660`, `CURVE: 951`, `LIGHT: 3`, `CAMERA: 1` (`1,944` collections) |
| **All Objects by Side Suffix** | `7,184` | `mid: 4,111`, `.r: 1,367`, `.l: 1,362`, `.i (landmark pins): 344` |
| **Non-Empty MESH/CURVE by Side** | `3,915` | `.r: 1,352`, `.l: 1,350`, `mid: 1,213` |
| **Paired `.r` ↔ `.l` Objects** | `1,344` | `1,302 / 1,344` (`96.9%`) are exact sagittal X-mirror pairs (`< 0.1 mm` bounding-box diff); `30` pairs differ by `> 1.0 mm` |
| **Unpaired `.r` Only (`8`)** | `8` | `Iliocostalis colli muscle`, `Intra-articular ligament of head of rib`, `Intermediate bronchus`, `Middle lobar bronchus`, `Right testicular artery` (`Left` lacks `.l`), `Zonular fibers-curve`, plus 2 naming typos (`Insular branches of MCA (M2)`, `MCA (M3-segment)` hyphenated differently on `.l`) |
| **Unpaired `.l` Only (`6`)** | `6` | `Cochlear nerve` *(NC-guarded / clean-room replaced in `v6.0.0`)*, `Common plantar digital branches of medial plantar nerve`, `Ulnopisiform ligament`, `Descending branch of lateral circumflex femoral artery` (`.r` lacks suffix), plus 2 MCA hyphen variants |
| **`v6.0.0` Production Audit** | **`3,061` included** | `7,184` audited → **`3,061` `INCLUDED`** (`600` Wave A/B delta objects extracted), **`4,123` `EXCLUDED`** (`132/132` `CC-BY-NC` / `NC-SA` blocked, `0` leaks). Shipped: **`3,049` regional + `12` `body_shell` = `3,061` meshes** (`436` clean-room / procedural pod entries). |

---

## 2. Reconciliation of All `389` `.r` Keyword Objects (`178` in `v4.0` → `218` in `v5.0` → `283` in `v5.7` → `302 / 389` in `v6.0.0`)

Across all non-empty `.r` objects matching the audit keyword regex (`artery`, `vein`, `nerve`, `fascia|aponeurosis|septum|retinaculum`), `v6.0.0` raises direct keyword coverage in [`pipeline/bilateral_coverage_matrix.json`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/bilateral_coverage_matrix.json) to **`302 / 389` (`77.6%`)**, leaving `87` explicitly accounted unmatched objects:

| Keyword Group | Total `.r` | `v4.0` Matched | `v6.0.0` Matched | `v6.0.0` Unmatched | Note |
| :--- | :---: | :---: | :---: | :---: | :--- |
| **Artery** | `161` | `54` | **`112`** | `49` | Includes real Circle of Willis / cerebellar / cortical aa., coronary aa. (`rca`, `lca_main`, `lad_a`, `lcx_a`), forearm/hand & foot/leg branches |
| **Vein** | `72` | `38` | **`63`** | `9` | Includes `transverse/sigmoid_sinus_r/l`, `epidural_venous_plexus`, `genicular_v`, forearm/hand & superficial/deep limb vv. |
| **Nerve** | `118` | `63` | **`90`** | `28` | Includes `t1..t12_dorsal_ramus/_l`, `sbrn/_l` (duplicate `sup_radial_n/_l` removed), continuous `phrenic_n/_l`, `C3–C7`/`L1–L5` MBBs, `S1–S3` lat. |
| **Fascia / Aponeurosis / Septum / Retinaculum** | `38` | `23` | **`37`** | `1` | Includes bilateral `epicranial_aponeurosis/_l`, `alar_fascia`, `buccopharyngeal_fascia`, `tlf_ant`, `vl_tn_cpn_septum`, `perineal_membrane`, `internal_spermatic_fascia_r/l`, `215` open 2-manifold sheets |
| **Total** | **`389`** | **`178`** | **`302`** | **`87`** | **`+124` over `v4.0` (`+19` over `v5.7`)** |

### 2.1 Remaining `87` Unmatched `.r` Classifications (`bilateral_coverage_matrix.json`)

- **`outside_pod_roi` (`45`):** Remaining peripheral/distal twigs outside current block/diagnostic ROIs (down from `81` in `v5.0` following `upper_limb` + `lower_limb` + Waves A–D expansion).
- **`non_target_cns_nucleus` (`32`):** Specialized brainstem/intracranial nuclei not exposed individually (note: `v6.0.0` added `12` cortical lobes, `midbrain`/`pons`/`medulla_oblongata`, `thalamus`/`caudate_nucleus`/`lentiform_putamen_pallidum_r/l`, and clean-room `cochlear_nuclei`/`vestibular_nuclei`).
- **`deferred_sub_resolution` (`5`):** Sub-millimetre mucosal/labial/tiny cutaneous branches below B-mode resolution.
- **`grouped_into_parent_structure` (`4`):** Proximal/sub-part segments represented intact by their parent structure.
- **`recovered_in_v5` (`1`):** Historical tag pending classification cleanup (`Submandibular duct.r` is already shipped in `neck_bp`/`head_face` as `submand_duct`).

### 2.2 Wave A–D Key Bilateral & Single-Sided Additions (`v6.0.0`)

- **`head_face`:** Bilateral `epicranial_aponeurosis_l`, 12 cortical lobes, `midbrain`/`pons`/`medulla_oblongata`, `thalamus`/`caudate`/`lentiform_putamen_pallidum_r/l`, `transverse/sigmoid_sinus_r/l`, `falx_cerebelli`, `zonular_fibres_r/l`, clean-room bilateral ear + `tympanic_membrane` + `CN VIII` + cochlear/vestibular nuclei.
- **`neck_bp`:** `arytenoid_cart_only/_l`, `corniculate_cuneiform_cart/_l`, clean-room `alar_fascia`, `buccopharyngeal_fascia`, `right_lymphatic_duct`, continuous `phrenic_n/_l` into `thorax_abd`.
- **`thorax_abd` & `spine_pain`:** 8 Couinaud liver segments (`liver_seg_i_caudate..viii`), 5 cardiac walls (`myocardium_lv/rv/la/ra`, `interventricular_septum`) + `rca`/`lca_main`/`lad_a`/`lcx_a`, `iliocostalis_lumb_r/l`, `multifidus_lumb_r/l`, 24 bilateral `t1..t12_dorsal_ramus/_l`, `thoracic_duct` + `cisterna_chyli`, `epidural_venous_plexus`, `l_facet_cartilage_r/l`.
- **`upper_limb` & `lower_limb`:** Hand/foot nail plates, `tfcc_disc/_l`, carpal/ankle/knee ligaments (`scapholunate_lig`, `lunotriquetral_lig`, `coracohumeral_lig`, `atfl`, `cfl`, `ptfl`, `deltoid_lig`, `spring_calcaneonavicular_lig`), `fds/fdp_tendons_2_5/_l`, `annular_pulleys_a1_a5/_l`, `edl_tendon/_l`, `quadriceps_tendon/_l`, `patellar_tendon/_l`, hyaline cartilages (`patellar`, `tibial_plateau`, `tibial_plafond`), `plantar_plates_pulleys/_l`; removed duplicate `sup_radial_n/_l`.
- **`hip` (Adult Male Baseline):** `ductus_deferens_r/l` reclassified to `viscus`, clean-room `puborectalis/_l`, `perineal_membrane`, `bulbospongiosus`, `ischiocavernosus_r/l`, `external_urethral_sphincter`, `internal_anal_sphincter`, `alcocks_pudendal_canal_r/l`, `cremaster_m_r/l`, `internal_spermatic_fascia_r/l`, `tunica_vaginalis_r/l`, `bladder_lumen`.

---

## 3. Native Unmirrored Bilateral Frame (`v5.1–v6.0.0`, `scaleX = 1`, `mirroredX = false`)

Since `v5.1`, SonoBody **no longer mirrors `pod.root` along X**. All 7 pods natively encode both right and left sides around midline `X = 0`, preserving true anatomical asymmetries during side switches (`⇄ Right Side / Left Side` transforms probe pose and camera only; verified `6/6` in `tests/anatomy/asymmetry_and_cranial.test.mjs`):

| Structure / Region | Measured `Startup.blend` Coordinates (World mm) | True Anatomical Asymmetry | `v6.0.0` Native Status |
| :--- | :--- | :--- | :--- |
| **Aortic Arch & Thoracic / Abdominal Aorta** | `Aortic arch` `X=-8.0..+31.7`; `Abdominal aorta` `X=-3.8..+19.1` | Left of midline (`+X`) | **Native unmirrored** (`thorax_abd:abd_aorta`, `aortic_arch`) |
| **SVC, IVC & Brachiocephalic Veins** | `SVC` `X=-28.8..-3.9`; `IVC (abd)` `X=-18.7..-0.2` | Right of midline (`-X`); oblique left brachiocephalic v. | **Native unmirrored** |
| **Liver vs. Spleen & Couinaud Segments** | `Liver` RUQ `X=-114.7..+92.0`; `Spleen` LUQ `X=+55.6..+113.9` | Liver RUQ vs spleen/stomach LUQ | **Native unmirrored** (+ 8 Couinaud segments `I–VIII` in `v6.0.0`) |
| **Left vs. Right Kidney Levels** | `Kidney.r` `Z=1041.6..1146.0` vs `Kidney.l` `Z=1059.3..1165.2` (`19.19 mm` Z diff) | Right kidney sits `~18–19 mm` lower than Left | **Native clean-room VH Female bilateral** (`20` pod meshes + `shell_kidneys`) |
| **Thoracic Duct & Right Lymphatic Duct** | `0` objects in `Startup.blend` | Left thoracic duct + `cisterna_chyli` vs right lymphatic duct | **Both authored cleanly in `v6.0.0`** (`thorax_abd:thoracic_duct` + `cisterna_chyli`, `neck_bp:right_lymphatic_duct`) |
| **Right (3-lobe) vs. Left (2-lobe) Lung** | Right `sup/mid/inf` vs Left `sup/inf` + cardiac notch | Asymmetric lobar anatomy | **Native unmirrored** (`lung_l_sup`, `lung_l_inf`, cardiac notch) |
| **Iliopsoas Fascia `.r` vs `.l`** | Upstream `Startup.blend` `.l` flipped normals / `16.02 mm` Z offset | Source mesh discrepancy | **Resolved** (fixed flipped `Iliopsoas fascia.l` in `v5.6.0`; bilateral sheets draped cleanly) |
