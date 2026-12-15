# NLM Visible Human Female (`0.33 mm`) & External Atlas Cross-Check

**Attribution (Mandatory NLM Credit):** *"Courtesy of the U.S. National Library of Medicine"*  
**Terms URL:** https://www.nlm.nih.gov/databases/download/terms_and_conditions.html  
**Download & Verification Script:** [`pipeline/fetch_external_references.py`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/fetch_external_references.py)  
**Cached Reference Directories (gitignored):** `.cache/vh_female_ref/*`, `.cache/hra_ref/*`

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
| **Hip / Femoral Crease (`hip`: `PENG`, `I-FICB`, `FEM`)** | https://data.lhncbc.nlm.nih.gov/public/Visible-Human/Female-Images/PNG_format/pelvis/avf1855a.png<br>`.cache/vh_female_ref/hip_femoral_crease__avf1855a.png` | `4073`<br>`2048×1216 RGB` | `3,247,887` | `02c56cd9e484a63c4c6ed36d444ea11555dec118cb9b736615dbd938a90ab28e` |
| **Distal Thigh / Popliteal Apex (`lower_limb`: `POP`, `ACB`)** | https://data.lhncbc.nlm.nih.gov/public/Visible-Human/Female-Images/PNG_format/thighs/avf2190a.png<br>`.cache/vh_female_ref/distal_thigh_popliteal_apex__avf2190a.png` | `5635`<br>`2048×1216 RGB` | `3,123,549` | `5d9c363e39ef90d7fd66c0b4bd1218675334e24a6fb59e1ee9dd70c0da00a631` |
| **Knee / Femoral Condyles (`lower_limb`: `iPACK`, `POP`)** | https://data.lhncbc.nlm.nih.gov/public/Visible-Human/Female-Images/PNG_format/thighs/avf2220a.png<br>`.cache/vh_female_ref/knee_ipack_condyles__avf2220a.png` | `5725`<br>`2048×1216 RGB` | `3,085,860` | `fc715aaef72540750779aa90ba5408de3cf31d35d5ffc5cbd39beec7fa4766d3` |

---

## 2. Visual & Dimensional Cross-Check vs. SonoBody Models

Cross-sections of SonoBody `.cache/*_raw.glb` models (`trimesh.section`) were compared directly against the `8` NLM `0.33 mm/px` PNG slices:

| Level | VH Female Cryosection Observations (`0.33 mm/px`) | SonoBody Raw GLB Cross-Section Comparison | Compartments, Fascia, Wall vs. Lumen & Actionable Findings |
| :--- | :--- | :--- | :--- |
| **`avf1180a.png`** (`GON` / `PAROTID`) | Head cross-section `165.7 × 195.4 mm`; clear C2 lamina, obliquus capitis inferior / semispinalis capitis plane, parotid parenchyma, mandible & masseter. | `head_face` `@ y=-0.035m`: `c2_axis` `43.7×22.7 mm`, `obliquus_inf_cap` `23.0×24.7 mm`, `eca`/`ica` `5.5/4.9 mm`. | Fascial intermuscular septum between semispinalis capitis & obliquus capitis inferior confirmed; recover `Parotid duct.r` & `Transverse facial artery.r` (Team A matrix) for `PAROTID` realism. |
| **`avf1250a.png`** (`ISB` / `SCP`) | Neck+shoulder slice `390.7 × 194.7 mm`; distinct SCM, scalenus anterior/medius triangle, thyroid lobes, C6 vertebra & carotid sheath. | `neck_bp` `@ y=+0.045m`: `scalenus_ant` `15.7×17.8 mm`, `scalenus_med` `16.3×23.5 mm`, `cca` `8.3×8.2 mm`, `ijv` `12.1×9.6 mm`. | **Cadaveric vein caveat:** VH `IJV` is dark, thrombus-filled, and partially collapsed post-mortem, whereas SonoBody renders an in-vivo patent oval `12.1×9.6 mm` IJV compressible via `ContactSolver`. |
| **`avf1295a.png`** (`SCB` / `CCB`) | Upper thorax+shoulders `456.1 × 192.7 mm`; bilateral dark lung apices flanked by 1st rib, clavicle, subclavius, pec major/minor & neurovascular sheath. | `neck_bp` `@ y=+0.005m`: `rib1` `20.0×10.9 mm`, `lung_sup` `20.7×43.6 mm`, `subclavian_a` & `subclavian_v`. | Thoracic inlet corner-pocket geometry aligns well; confirms thin apical parietal pleura hugging 1st rib and subclavian sheath beneath clavipectoral fascia. |
| **`avf1588a.png`** (`RSB` / `TAP` / Liver) | Torso `331.3 × 250.1 mm` (plus arms); large RUQ liver, bilateral upper renal poles, IVC/aorta anterior to vertebral body, rectus abdominis & obliques. | `thorax_abd` `@ y=-0.040m`: `liver` `31.5×89.5 mm` (slice edge), `kidney` `47.1×36.3 mm`, `abd_aorta` `17.9×18.4 mm`, `ivc` `17.1×16.9 mm`, `rectus_abd` `69.2×21.3 mm`. | **v5.0 Kidney Replacement:** Directly anchors height/width (`~47–57 × 36–40 mm`) and retroperitoneal plane for replacing NC-blocked `Kidney.r` (`Lissie Cowley CC BY-NC 4.0`). |
| **`avf1645a.png`** (`QLB` / L3 Shamrock) | Torso `357.4 × 261.0 mm`; textbook L3 Shamrock (`psoas`, `QL`, `erector spinae`), both renal hila, multi-layer thoracolumbar fascia, `12–28 mm` subcutaneous/perirenal fat. | `spine_pain` `@ y=+0.115m`: `quad_lumb_r` `43.7×28.0 mm`, `psoas_r` `33.9×50.3 mm`, `thecal_sac` `16.4×12.5 mm`. | **Body habitus & fascial finding:** VH Female exhibits thicker subcutaneous/perirenal adipose planes (`12–28 mm`) than Z-Anatomy's leaner athletic male model (`<10 mm` anterior/lateral flank fat); acoustic depth presets benefit from habitus scaling. |
| **`avf1855a.png`** (`PENG` / `FEM` / `I-FICB`) | Pelvis `417.8 × 229.0 mm`; symmetrical hip joints, iliopsoas, sartorius, fascia iliaca/lata & femoral neurovascular triangle. | `hip` `@ y=-0.025m`: `femur` `72.5×44.5 mm`, `fa` `11.0×9.5 mm`, `fv` `11.1×10.0 mm`, `fn` `9.2×5.0 mm`, `iliacus` `33.7×36.3 mm`. | **Wall vs. lumen caveat:** VH Female femoral artery displays `~1.2 mm` circular muscular wall while femoral vein is partially flattened; SonoBody uses single-lumen meshes with analytic `ln Z` wall gain (`artery bgain=1.35`, `vein bgain=1.05` in [`src/anatomy/tissueProperties.ts`](file:///home/antigravity/sgeoffreycctang/sonobody/src/anatomy/tissueProperties.ts)). |
| **`avf2190a.png`** (`POP` / `ACB`) | Distal thighs: Right `132.7 × 137.0 mm`, Left `129.0 × 137.6 mm`; supracondylar femur, vasti, biceps femoris, semimembranosus, popliteal vessels & tibial/fibular nerves. | `lower_limb` `@ y=+0.085m`: `skin` `115.6×133.4 mm`, `femur` `83.3×58.0 mm`, `popliteal_a` `6.4×6.7 mm`, `popliteal_v` `7.5×8.3 mm`, `tibial_n` `4.7×4.9 mm`. | Excellent dimensional agreement; confirms `Vloka` paraneural fat envelope separating biceps femoris & semimembranosus around tibial/common fibular nerves. |
| **`avf2220a.png`** (`iPACK` / Condyles) | Knees: Right `125.4 × 137.6 mm`, Left `125.1 × 133.3 mm`; femoral condyles, white patellar cartilage crescent, patellar retinacula, posterior capsule & popliteal space. | `lower_limb` `@ y=+0.050m`: `skin` `109.7×136.8 mm`, `knee_capsule` `60.8×59.2 mm`, `popliteal_a` `6.6×6.3 mm`, `popliteal_v` `7.9×7.7 mm`. | Confirms narrow iPACK interspace between posterior femoral cortex/capsule & popliteal vessels; supports recovering `Genicular veins.r` and `Lateral/Medial patellar retinaculum.r`. |

### Critical Cadaveric & Post-Mortem Caveats (Requiring In-Vivo Ultrasound Corroboration)
1. **Collapsed / Thrombus-Packed Veins:** Cryosections (`avf1250a`, `avf1855a`, `avf2190a`) exhibit collapsed, non-pressurized internal jugular, femoral, and popliteal veins (`~30–60%` smaller cross-section than live supine/Valsalva US). Lumen patency and compressibility **must** remain calibrated against in-vivo clinical ultrasound (`ContactSolver`), never cadaveric vein area.
2. **Tissue Dehydration & Frozen-Block Shrinkage:** Cryosection freezing expands fluid-filled spaces slightly while post-mortem muscle/nerve loss of resting tone narrows fascial gliding planes compared to live sonography.
3. **Adipose Distribution & Male/Female Habitus:** Z-Anatomy originates from an adult male reference habitus (`BodyParts3D`), whereas Visible Human Female exhibits female pelvic width and thicker subcutaneous/perirenal fat (`12–28 mm`).
4. **No Separate Arterial Wall Geometry:** SonoBody models vessels as single solid lumen volumes and synthesizes double-line intima-media/adventitia echoes analytically via `bgain` + `ln Z` boundary gradients; `0.33 mm` VH cryosections show real `~1.0–1.5 mm` muscular walls on aorta/CCA/femoral arteries.

---

## 3. HuBMAP HRA & Open Anatomy SPL Knee Structure Reconciliation

### 3.1 HuBMAP HRA (`ASCT+B PNS v1.4`, `Blood Vasculature v1.11`, `Muscular v1.4`, `Ref-Organ BV Female/Male v1.3`)

Automated normalization against cached HRA CSV tables (`.cache/hra_ref/`) across SonoBody's neural, vascular, and muscular catalogs (`717` total structures):

| SonoBody Category Group | Total Shipped | Exact HRA Term Match | Token / Synonym Match | Remaining Unmatched in Direct String Lookup | Primary Nomenclature Differences |
| :--- | :---: | :---: | :---: | :---: | :--- |
| **Nerves (`nerve`, `articular_nerve`)** | `150` | `85` | `7` | `58` | HRA PNS (`1,535` terms) aggregates `brachial plexus` (`UBERON:0001814`) rather than individual trunk/division/cord surgical segments (`bp_sup_trunk`, `bp_ant_div_sup`), and names articular twigs by target joint (`branch of femoral nerve to hip joint`). |
| **Vessels (`artery`, `vein`)** | `121` | `102` | `7` | `12` | SonoBody uses plural venae comitantes (`Brachial veins`, `Perforating arteries`) or concise abbreviations (`pcha`/`acha`) whereas HRA BV (`1,330` terms) enumerates singular/laterality-specific `FMA` terms (`Right deep brachial artery`). |
| **Muscles (`muscle`)** | `162` | `147` | `10` | `5` | `esophagus` (categorized `muscle` for smooth-muscle wall physics in `neck_bp`), `longus_colli`, `ext_intercostal`, `int_intercostal`, `add_minimus` (recognized as variant/part of `adductor magnus` in HRA Muscular `459` terms). |

### 3.2 Open Anatomy SPL Knee Atlas (`48` Structures vs. `lower_limb` Pod)

Reconciled against `.cache/license_ref/openanatomy_spl_knee_atlasStructure.json` (`48` MRI-segmented structures):
- **Direct + Synonym Matches (`35 / 48`):** Bones (`femur`, `patella`, `tibia`, `fibula`), menisci (`med_meniscus`, `lat_meniscus`), ligaments (`acl`, `pcl`, `mcl` = `tibial collateral ligament`, `lcl` = `fibular collateral ligament`, `it_tract`), muscles (`sartorius`, `vastus_med`, `vastus_lat`, `biceps_fem_*`, `semimembranosus`, `semitendinosus`, `gracilis`, `popliteus`, `gastroc_med`/`lat`, `soleus`, `tibialis_ant`, `edl`, `fibularis_long` = `peroneus longus muscle`), vessels (`popliteal_a/v`, `gsv`, `ssv`, `sup_med_gen_a`, `sup_lat_gen_a`, `mid_gen_a`), and nerves (`tibial_n` = `tibialis nerve`, `common_fibular_n` = `peroneus nerve`, `med_sural_cut_n`).
- **SPL Knee Structures Absent or Merged in SonoBody (`13 / 48`):**
  1. **`infrapatellar fat body` (Hoffa's fat pad):** Not separately modeled in `lower_limb`; clinically important anterior knee echogenic cushion.
  2. **`patellar ligament` (patellar tendon):** Not separately segmented in `lower_limb` (patella/tibia present).
  3. **Articular Hyaline Cartilage (`4` structures):** `femoral cartilage`, `patellar cartilage`, `medial tibial cartilage`, `lateral tibial cartilage` — key hypoechoic articular cartilage layer in anterior/suprapatellar knee ultrasound.
  4. **Discrete Tendon Splits (`6` structures):** `adductor magnus tendon`, `biceps femoris tendon`, `gracilis tendon`, `popliteus tendon`, `semitendinosus tendon`, `soleus tendon` — represented inside unified parent muscle meshes + `TENDON_CAP` UV tendon zones in `lower_limb`.
  5. **`muscular branches tibialis nerve`:** Grouped under parent `tibial_n` in `lower_limb`.
