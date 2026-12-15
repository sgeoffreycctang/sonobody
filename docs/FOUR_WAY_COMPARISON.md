# SonoBody v5.0 Four-Way Comparison Matrix (`Anatomy × Acoustics`)

**Verification Script:** [`tests/integration/verify_4way_matrix.py`](file:///home/antigravity/sgeoffreycctang/sonobody/tests/integration/verify_4way_matrix.py)  
**Hardware / Environment:** Headless Chromium `159.0.8154.6` (`ANGLE Vulkan 1.3.0 SwiftShader`), `seed = 1337`, zero probe indentation (`0.0 mm`), paused physiology, Unlabelled Clean B-Mode (`Clean Image = ON`), followed by `50%` Overlay Contours and `ANAT_FS` Colour Histology (`598 × 808 px`).  
**Clinical Status:** `IMPLEMENTED — CLINICAL VALIDATION PENDING` (synthetic pixel/structural verification complete; external multi-clinician blinded scoring pending).

---

## 1. Experimental Conditions (`A / B / C / D`)

| Condition | URL Flags | Anatomy Asset Set | Acoustic Physics (`usSim.ts`) | Loaded Source/Reviewed Curves |
| :---: | :--- | :--- | :--- | :---: |
| **A (`v4 Anat + v4 Acoust`)** | `?modelsBase=/baseline_v4_models&acoustics=v4` | `v4.0.0` GLBs (`9fd57d8`, `717` structs) | `v4` (`uAcousticsV5 = 0`) | `0` (404 curve fallback) |
| **B (`v5 Anat + v4 Acoust`)** | `?acoustics=v4` | `v5.0` GLBs (`777` pod / `780` total structs, VH kidney, upgraded GON, zero-`MIN_R` curves) | `v4` (`uAcousticsV5 = 0`) | `696` splines (`306` structs) |
| **C (`v4 Anat + v5 Acoust`)** | `?modelsBase=/baseline_v4_models&acoustics=v5` | `v4.0.0` GLBs (`9fd57d8`) | `v5` (`uAcousticsV5 = 1`: `evalVessel`, `evalFasciaV5`, `evalMuscleV5`, `sameVesselClass`) | `0` (404 curve fallback) |
| **D (`v5 Anat + v5 Acoust`)** | `?acoustics=v5` (default) | `v5.0` GLBs (`777` pod structs) | `v5` (`uAcousticsV5 = 1`) | `696` splines (`306` structs) |

---

## 2. Quantitative Four-Way Pixel & Label Matrix (`matrix_report.json`)

Measured across identical fixed pose, frequency, gain, depth, and random seed (`1337`) on Unlabelled Clean B-Mode (`598 × 808` px):

| Preset | Clean Luma `A / B / C / D` | Labels `A / B` | `A → B` Anatomy (`mean / % > 2`) | `A → C` Acoustics (`mean / % > 2`) | `B → D` Acoustics on `v5` (`mean / % > 2`) | `A → D` Combined (`mean / % > 2 / % > 20`) | Primary Attributed Changes |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **`isb`** | `34.47 / 33.65 / 37.50 / 36.58` | `11 / 11` | `2.45 / 14.30%` | `4.33 / 25.00%` | `4.15 / 24.30%` | `5.41 / 27.14% / 7.76%` | Prevertebral/cervical fascia recovery + `evalVessel` carotid/IJV wall rims & posterior enhancement |
| **`ccb`** | `29.16 / 27.53 / 30.73 / 28.45` | `11 / 11` | `4.70 / 23.40%` | `2.31 / 14.86%` | `1.95 / 13.55%` | `6.34 / 31.76% / 10.86%` | Axillary/subclavian confluence rendered without bisecting wall septum (`sameVesselClass`) + sharp cord fascicles |
| **`gon`** | `35.34 / 38.85 / 36.17 / 39.55` | `8 / 11` | **`5.89 / 34.06%`** | `2.62 / 19.90%` | `2.44 / 17.77%` | **`6.48 / 35.67% / 9.45%`** | Recovered `Suboccipital fascia`, `Occipital a.`, & `Trapezius` sling framing GON above C2/OCI |
| **`qlb`** | `21.83 / 21.41 / 22.11 / 21.72` | `11 / 11` | `1.28 / 8.38%` | `1.22 / 9.45%` | `1.31 / 10.09%` | `1.95 / 11.97% / 2.71%` | Clean-room VH-Female-referenced procedural right `kidney` (`kidney_vh_r`) replacing Z-Anatomy `Kidney.r` |
| **`fem`** | `41.13 / 41.00 / 44.11 / 44.28` | `11 / 11` | `5.29 / 24.67%` | `4.50 / 21.11%` | `5.07 / 22.31%` | `7.71 / 28.66% / 12.86%` | Tightened un-floored vessel profiles + continuous femoral confluence & fascia iliaca/lata walls |
| **`pop`** | `31.46 / 31.45 / 33.40 / 33.57` | `11 / 11` | `4.57 / 30.85%` | `3.57 / 28.68%` | `3.72 / 29.27%` | `6.27 / 36.65% / 8.60%` | Recovered `Genicular vv.` + variable tibial/CFN profiles inside Vloka paraneural sheath + popliteal `evalVessel` |
| **`l_neur`** | `14.60 / 14.69 / 16.01 / 15.88` | `11 / 11` | `1.61 / 4.89%` | `2.50 / 6.05%` | `2.46 / 5.89%` | `2.58 / 6.37% / 4.14%` | Recovered dorsal/lumbar vascular & muscular context + `evalFasciaV5` posterior TLF & ligamentum flavum |

Visual comparison plates generated from this run:
- `plate_4way_bmode.png` (20-tile Clean B-Mode grid: `ISB`, `CCB`, `GON`, `QLB`, `POP` × `A / B / C / D`)
- `plate_4way_overlay_histology.png` (16-tile `v4` vs `v5` Overlay and `ANAT_FS` Colour Histology parity)

---

## 3. Targeted `v5.0` Runtime Invariance & Parity Verifications (`Condition D`)

| Verification Check | Test Protocol (`Condition D`) | Measured Outcome | Status |
| :--- | :--- | :--- | :---: |
| **Histology–Acoustics Deformation Sync (`ANAT_FS`)** | Switch `isb` to Mode `1` (`ANAT_FS`), compare `indent = 0.0 mm` vs `indent = 8.0 mm` (`inverseDeformWorld` + `tContext` sync) | `mean_abs_diff = 21.8709`, `max_abs_diff = 201`, **`pct_pixels_gt_2 = 41.7764%`**, `pct_pixels_gt_20 = 26.5547%` | `PASS` |
| **Decoupled 3D-Only Branch Emphasis (`#ui-branch-emphasis`)** | Sweep `0.0 mm → 1.5 mm` (`ISB`, `Clean Image = ON`), capture simultaneous `#viewUS` and 3D canvas (`#gl` left pane `510 × 860`) | B-Mode `#viewUS`: **`max_abs_diff = 0`, `pct_pixels_gt_2 = 0.0%`**; 3D Canvas: **`pct_pixels_gt_2 = 5.80%`, `pct_pixels_gt_20 = 4.2953%`, `max_abs_diff = 230`** | `PASS` |
| **`V3` Label Disambiguation (`head_face`)** | Visit all 8 `head_face` presets (`gon`, `tmj_atn`, `max_ppf`, `mn`, `parotid`, `submand`, `son`, `ion`) and inspect `__SP_STATE.labels` & DOM chips | `0` generic `"Mandibular n. (V3)"` strings; specific branches (`Mental n.`, `Lingual n.`, `Inf. alveolar n.`, `Auriculotemporal n.`, `Mylohyoid n.`) + `3–12` curve hits each | `PASS` |
| **Continuous Vessel Confluence Fix (`CCB`)** | Inspect `subclavian_v <-> axillary_v` boundary in `CONTEXT_FS`, `evalVessel`, and `ANAT_FS` after `sameVesselClass` / `isExternalVesselWall` guard | Synthetic internal venous septum removed across B-mode and `ANAT_FS` while preserving adjacent arterial/venous wall echoes | `PASS` |

---

## 4. Blinded Unlabelled-First Clinician Review Protocol

When external regional anaesthesia reviewers score these 4-way conditions:
1. Present **unlabelled Clean B-Mode** stills/sweeps (`A`, `B`, `C`, `D` randomized and version-masked) first to assess structure identification, vessel wall vs lumen differentiation, fascial layering, and image realism without label bias.
2. Reveal registered `50%` Overlay Contours, `ANAT_FS` cryosection slice, and 3D probe plane second to score spatial truth vs acoustic resolution limits (especially sub-resolution `< 0.50 mm` branches).
