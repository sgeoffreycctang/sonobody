# NLM Visible Human Female (`0.33 mm`) & External Atlas Cross-Check (`v6.0.0`)

**Attribution (Mandatory NLM Credit):** *"Courtesy of the U.S. National Library of Medicine"*  
**Terms URL:** https://www.nlm.nih.gov/databases/download/terms_and_conditions.html  
**Download & Verification Script:** [`pipeline/fetch_external_references.py`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/fetch_external_references.py)  
**Cached Reference Directories (gitignored):** `.cache/vh_female_ref/*`, `.cache/hra_ref/*`  
**`v6.0.0` Baseline Note:** SonoBody's shipped 3D mesh atlas uses an **adult male** baseline (`0` female reproductive organs; female pelvic/breast pod variant planned for `v6.1+`). NLM Visible Human Female cryosections remain Public Domain cross-sectional references and anchor SonoBody's **`20` clean-room bilateral renal pod meshes + `body_shell:shell_kidneys`** (`0` Z-Anatomy `CC-BY-NC` kidney derivatives).

---

## 1. Targeted NLM Visible Human Female `0.33 mm` Cryosections

Directory indices under `https://data.lhncbc.nlm.nih.gov/public/Visible-Human/Female-Images/PNG_format/` (`head`: `855` PNGs, `thorax`: `681`, `abdomen`: `1,434`, `pelvis`: `753`, `thighs`: `1,794`) were parsed programmatically to select `8` axial `24-bit RGB` PNG cryosections (`2048 × 1216 px`, isotropic voxel spacing **`0.33 × 0.33 × 0.33 mm`**, physical frame **`675.84 × 401.28 mm`**) matching SonoBody's regional scan levels:

| Level / SonoBody Pod & Presets | Exact URL & Cached Path | Card / Dimensions | Bytes | SHA-256 Checksum |
| :--- | :--- | :---: | :---: | :--- |
| **Skull Base / C2 (`head_face`: `GON`, `PAROTID`)** | https://data.lhncbc.nlm.nih.gov/public/Visible-Human/Female-Images/PNG_format/head/avf1180a.png<br>`.cache/vh_female_ref/skull_base_gon_c2__avf1180a.png` | `1544`<br>`2048×1216 RGB` | `3,200,269` | `06a39660084df8d18ea5ed0cb52d30772fc5e009968165b044e811d27c7d29ac` |
| **Neck / C6 (`neck_bp`: `ISB`, `SCP`)** | https://data.lhncbc.nlm.nih.gov/public/Visible-Human/Female-Images/PNG_format/head/avf1250a.png<br>`.cache/vh_female_ref/neck_isb_c6__avf1250a.png` | `1756`<br>`2048×1216 RGB` | `3,233,124` | `49654d81b0f200c8fe7b9b06569c7f4f61a700be20378ce30d0e4ac8ccb0cb8c` |
| **Supraclavicular / Thoracic Inlet (`neck_bp`: `STB`, `SCB`, `SSB`)** | https://data.lhncbc.nlm.nih.gov/public/Visible-Human/Female-Images/PNG_format/thorax/avf1295a.png<br>`.cache/vh_female_ref/supraclavicular_thoracic_inlet__avf1295a.png` | `1892`<br>`2048×1216 RGB` | `3,380,194` | `d885a6375386e6b83c535172f0643be62b6e214d2acc2e70393427937fcb64ce` |
| **Upper Abdomen / Liver & Kidney (`thorax_abd`: `RSB`, `TAP`, `QLB`)** | https://data.lhncbc.nlm.nih.gov/public/Visible-Human/Female-Images/PNG_format/abdomen/avf1588a.png<br>`.cache/vh_female_ref/abdomen_kidney_liver__avf1588a.png` | `3272`<br>`2048×1216 RGB` | `3,414,194` | `9dc126979b7760db825331164a02ebe0cf2b94ab3b62f4c4c71da8d42ffca6f3` |
| **Lumbar L3 / Renal Hilum (`thorax_abd` / `spine_pain`: `QLB`, `NEUR`, `L-MBB`)** | https://data.lhncbc.nlm.nih.gov/public/Visible-Human/Female-Images/PNG_format/abdomen/avf1645a.png<br>`.cache/vh_female_ref/abdomen_lumbar_qlb_l3__avf1645a.png` | `3443`<br>`2048×1216 RGB` | `3,393,024` | `68ba92fc33ea550abded6e2bbd1e8db12d4842099efc5e350c86173c42d55021` |
| **Hip / Femoral Crease (`hip`: `PENG`, `I-FICB`, `FEM`)** | https://data.lhncbc.nlm.nih.gov/public/Visible-Human/Female-Images/PNG_format/pelvis/avf1855a.png<br>`.cache/vh_female_ref/hip_femoral_crease__avf1855a.png` | `4073`<br>`2048×1216 RGB` | `3,247,887` | `02c56cd9e484a63c4c6ed36d444ea11555dec118cb9b736615dbd3938a90ab28e` |
| **Distal Thigh / Popliteal Apex (`lower_limb`: `POP`, `ACB`)** | https://data.lhncbc.nlm.nih.gov/public/Visible-Human/Female-Images/PNG_format/thighs/avf2190a.png<br>`.cache/vh_female_ref/distal_thigh_popliteal_apex__avf2190a.png` | `5635`<br>`2048×1216 RGB` | `3,123,549` | `5d9c363e39ef90d7fd66c0b4bd1218675334e24a6fb59e1ee9dd70c0da00a631` |
| **Knee / Femoral Condyles (`lower_limb`: `iPACK`, `POP`)** | https://data.lhncbc.nlm.nih.gov/public/Visible-Human/Female-Images/PNG_format/thighs/avf2220a.png<br>`.cache/vh_female_ref/knee_ipack_condyles__avf2220a.png` | `5725`<br>`2048×1216 RGB` | `3,085,860` | `fc715aaef72540750779aa90ba5408de3cf31d35d5ffc5cbd39beec7fa4766d3` |

---

## 2. Visual & Dimensional Cross-Check & `v6.0.0` Closure Status

Baseline cross-sections of SonoBody `.cache/*_raw.glb` models (`trimesh.section`) were compared directly against the `8` NLM `0.33 mm/px` PNG slices; every action item discovered in the `v5.0` audit has now been resolved as of `v6.0.0`:

| Level | VH Female Cryosection Observations (`0.33 mm/px`) | Baseline GLB Cross-Section Comparison | `v6.0.0` Resolution Status |
| :--- | :--- | :--- | :--- |
| **`avf1180a.png`** (`GON` / `PAROTID`) | Head `165.7 × 195.4 mm`; C2 lamina, obliquus capitis inferior / semispinalis capitis plane, parotid parenchyma, mandible & masseter. | `c2_axis` `43.7×22.7 mm`, `obliquus_inf_cap` `23.0×24.7 mm`, `eca`/`ica` `5.5/4.9 mm`. | **Done:** `suboccipital_fascia`, `parotid_duct`, `trans_facial_a`, plus `v6.0.0` cortical lobes, brainstem subdivisions, dural sinuses & clean-room ear/`CN VIII` shipped. |
| **`avf1250a.png`** (`ISB` / `SCP`) | Neck+shoulder `390.7 × 194.7 mm`; SCM, scalenus anterior/medius triangle, thyroid lobes, C6 vertebra & carotid sheath. | `scalenus_ant` `15.7×17.8 mm`, `scalenus_med` `16.3×23.5 mm`, `cca` `8.3×8.2 mm`, `ijv` `12.1×9.6 mm`. | **Done:** Draped open 2-manifold `carotid_sheath`, `prevert_fascia`, `alar_fascia`, `buccopharyngeal_fascia`; patent in-vivo IJV compressible via `ContactSolver`. |
| **`avf1295a.png`** (`SCB` / `CCB`) | Upper thorax+shoulders `456.1 × 192.7 mm`; lung apices, 1st rib, clavicle, subclavius, pec major/minor & neurovascular sheath. | `rib1` `20.0×10.9 mm`, `lung_sup` `20.7×43.6 mm`, `subclavian_a/v`. | **Done:** SCB corner pocket, continuous `phrenic_n/_l`, `right_lymphatic_duct`, and `thoracic_duct` shipped in `v6.0.0`. |
| **`avf1588a.png`** (`RSB` / `TAP` / Liver) | Torso `331.3 × 250.1 mm`; RUQ liver, bilateral upper renal poles, IVC/aorta, rectus abdominis & obliques. | `kidney` `47.1×36.3 mm`, `abd_aorta` `17.9×18.4 mm`, `ivc` `17.1×16.9 mm`. | **Done (`20` pod meshes + `shell_kidneys`):** Clean-room bilateral kidneys, sinuses, pelves, `perirenal_fascia_r/l`, **`renal_pyramids_r/l`**, and **`body_shell:shell_kidneys`** (`NLM VH PD`), plus 8 Couinaud liver segments. |
| **`avf1645a.png`** (`QLB` / L3 Shamrock) | Torso `357.4 × 261.0 mm`; L3 Shamrock (`psoas`, `QL`, `erector spinae`), renal hila, thoracolumbar fascia, `12–28 mm` fat. | `quad_lumb_r` `43.7×28.0 mm`, `psoas_r` `33.9×50.3 mm`, `thecal_sac` `16.4×12.5 mm`. | **Done:** Added `tlf_ant`, `lumbar_epidural_fat`, `epidural_venous_plexus`, `l_facet_cartilage_r/l`, and `iliocostalis_lumb`/`multifidus_lumb`. |
| **`avf1855a.png`** (`PENG` / `FEM` / `I-FICB`) | Pelvis `417.8 × 229.0 mm`; hip joints, iliopsoas, sartorius, fascia iliaca/lata & femoral triangle. | `femur` `72.5×44.5 mm`, `fa` `11.0×9.5 mm`, `fv` `11.1×10.0 mm`, `fn` `9.2×5.0 mm`. | **Done:** Draped `fascia_iliaca`/`fascia_lata`, `psoas_tendon`, `hip` hyaline cartilage, fixed `Iliopsoas fascia.l`, and adult male pelvic floor/perineum in `v6.0.0`. |
| **`avf2190a.png`** (`POP` / `ACB`) | Distal thighs `~130 × 137 mm`; supracondylar femur, vasti, hamstrings, popliteal vessels & tibial/fibular nerves. | `popliteal_a` `6.4×6.7 mm`, `popliteal_v` `7.5×8.3 mm`, `tibial_n` `4.7×4.9 mm`. | **Done:** `vl_tn_cpn_septum` + `popliteal` fat pad + `kagers` fat pad shipped. |
| **`avf2220a.png`** (`iPACK` / Condyles) | Knees `~125 × 135 mm`; femoral condyles, patellar cartilage, patellar retinacula, posterior capsule & popliteal space. | `knee_capsule` `60.8×59.2 mm`, `popliteal_a` `6.6×6.3 mm`, `popliteal_v` `7.9×7.7 mm`. | **Done:** `genicular_v`, `lat/med_patellar_ret`, **`hoffa_fat_pad`**, **`quadriceps_tendon/_l`**, **`patellar_tendon/_l`**, and **`patellar`/`tibial_plateau`/`tibial_plafond` cartilages** shipped in `v6.0.0`. |

### Critical Cadaveric & Post-Mortem Caveats (Requiring In-Vivo Ultrasound Corroboration)
1. **Collapsed / Thrombus-Packed Veins:** Cryosections (`avf1250a`, `avf1855a`, `avf2190a`) show collapsed veins (`~30–60%` smaller than live supine/Valsalva US). Lumen patency and compressibility stay calibrated against in-vivo clinical ultrasound (`ContactSolver`).
2. **Tissue Dehydration & Frozen-Block Shrinkage:** Cryosection freezing expands fluid spaces slightly while post-mortem tone loss narrows fascial gliding planes relative to live sonography.
3. **Adipose Distribution & Male/Female Habitus:** Z-Anatomy originates from an adult male reference habitus (`BodyParts3D`), whereas Visible Human Female exhibits female pelvic width and thicker subcutaneous/perirenal fat (`12–28 mm`). SonoBody's `v6.0.0` baseline remains adult male; female pelvic/breast pods are planned for `v6.1+`.
4. **Analytic Arterial Wall Echoes:** Vessels remain single solid lumen volumes with analytic `ln Z` wall gain and lateral refraction shadows (`src/usSim.ts`, `src/anatomy/tissueProperties.ts`) rather than separate concentric tunica media geometries.

---

## 3. HuBMAP HRA & Open Anatomy SPL Knee Structure Reconciliation

### 3.1 HuBMAP HRA (`ASCT+B PNS v1.4`, `Blood Vasculature v1.11`, `Muscular v1.4`, `Ref-Organ BV Female/Male v1.3`)

Historical `v5.0` string-lookup baseline against cached HRA CSV tables (`.cache/hra_ref/`, `717` `v4.0` structures; note `v6.0.0` ships **`3,049`** regional structures with **`2,644 / 3,049` (`86.7%`) `ta2Id` coverage**):

| Baseline Category Group (`v5.0` HRA Check) | Baseline Count | Exact HRA Match | Token / Synonym | Remaining String-Lookup Diff | Nomenclature Notes |
| :--- | :---: | :---: | :---: | :---: | :--- |
| **Nerves (`nerve`, `articular_nerve`)** | `150` | `85` | `7` | `58` | HRA PNS aggregates `brachial plexus` (`UBERON:0001814`) rather than individual trunk/division/cord surgical segments. |
| **Vessels (`artery`, `vein`)** | `121` | `102` | `7` | `12` | SonoBody uses concise abbreviations (`pcha`/`acha`) or plural venae comitantes vs singular `FMA` terms. |
| **Muscles (`muscle`)** | `162` | `147` | `10` | `5` | `esophagus`, `longus_colli`, `ext/int_intercostal`, `add_minimus` (variant of `adductor magnus` in HRA Muscular). |

### 3.2 Open Anatomy SPL Knee Atlas (`48` Structures vs. `v6.0.0` `lower_limb` Pod)

Reconciled against `.cache/license_ref/openanatomy_spl_knee_atlasStructure.json` (`48` MRI-segmented structures):
- **Direct + Synonym Matches (`35 / 48` baseline + `v6.0.0` closures):** Bones (`femur`, `patella`, `tibia`, `fibula`), menisci (`med/lat_meniscus`), ligaments (`acl`, `pcl`, `mcl`, `lcl`, `it_tract`), muscles, popliteal/genicular vessels, and tibial/fibular/sural nerves.
- **Resolved in `v5.6–v6.0.0`:**
  1. **`infrapatellar fat body` (`hoffa_fat_pad`)** — now shipped in `lower_limb_v1.glb`.
  2. **`patellar ligament` (`patellar_tendon/_l`) + `quadriceps_tendon/_l`** — now shipped in `lower_limb_v1.glb`.
  3. **Articular Hyaline Cartilage** — **`patellar_cartilage/_l`**, **`tibial_plateau_cartilage/_l`**, **`tibial_plafond_cartilage/_l`**, and `knee_cart` now shipped in `lower_limb_v1.glb`.
- **Remaining Grouped Splits (`7 / 48`):** Discrete `adductor magnus`/`biceps femoris`/`gracilis`/`popliteus`/`semitendinosus`/`soleus` tendon splits remain encoded inside parent muscles with `TENDON_CAP` UV zones, and `muscular branches tibialis nerve` remains grouped under `tibial_n`.
