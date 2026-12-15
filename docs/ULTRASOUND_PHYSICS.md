# SonoBody v5.0 Ultrasound Physics & Signal Formation

**Verification Suites:** `npm run test:unit` (`tests/ultrasound/physics_phantoms.test.mjs` `12/12` passing), `python3 scripts/verify_us_quality.py`, & `python3 tests/integration/verify_4way_matrix.py`  
**Status:** `IMPLEMENTED — CLINICAL VALIDATION PENDING` (synthetic & corpus quantitative checks `PASSED`; blinded clinical validation & external k-Wave/Field II/MUST comparison pending)  

---

## 1. Transducer Profiles & Acquisition Geometry

Versioned transducer definitions live in [`TRANSDUCER_PROFILES`](file:///home/antigravity/sgeoffreycctang/sonobody/src/ultrasound/transducers.ts#L18-L79) (`4.0.0`):

| Profile (`id`) | Label | Centre Freq | Aperture / Radius | Elements | Pitch | Receive F/# | Transmit / Elev Focus | Steering Angles (Deg) | Dynamic Range |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `convex` | `C5-2 Curvilinear` | `4.0 MHz` | `50 mm` width, `50 mm` ROC, `±0.50 rad` FOV | 128 | `0.39 mm` | `1.95` | `42 mm / 45 mm` | `[-11, -5.5, 0, +5.5, +11]` | `60 dB` |
| `linear` | `L12-5 Linear Array` | `10.0 MHz` | `48 mm` width | 160 | `0.30 mm` | `3.25` | `22 mm / 24 mm` | `[-14, -7, 0, +7, +14]` | `60 dB` |
| `hockey` | `L15-7 Hockey-Stick` | `13.0 MHz` | `32 mm` width | 160 | `0.20 mm` | `2.90` | `16 mm / 18 mm` | `[-14, -7, 0, +7, +14]` | `60 dB` |

---

## 2. Separable Signal Formation Chain & Fixed Defects (`C1–C4`)

1. **Plane-Space Nonzero-Winding Slicer & Elevation Sampling (`LabelMap`, `SLICE_FS`, `TISSUE_FIELD_FS`):**
   - Renders `LabelMap` (`512×512`) with nonzero-winding stencil (`BackSide`) across up to 3 elevation slices (`-dE, 0, +dE`), encoding 16-bit structure IDs + smooth sub-texel `ln Z` gradients.
2. **Shader Defect Resolutions (`C3`):**
   - Fixed the inverted edge transition near `src/usSim.ts` line 673 from `smoothstep(0.92, 0.42, sm0.y)` (GLSL undefined behaviour) to `1.0 - smoothstep(0.42, 0.92, sm0.y)`.
   - Guarded zero-length normals before normalization, decoupled baseband scatterer speckle (`SCATTER_FS`) from zero-phase specular interface responses (`interfaces.ts`, `PLEURA_FS`), and calibrated depth-dependent PSF diffraction instead of uniform `0.40 mm` horizontal blur.
3. **Tissue-Locked 3D Scatterers & Deterministic PRNG (`C2`):**
   - Undeformed tissue coordinates (`invDeform`) index continuous 3D noise with per-structure seeds (`scatterers.ts`) so probe translation preserves speckle correlation (`0.2 mm` NCC = `0.9428` in v5 WebGL2, `0.8463` in pure TS phantom), out-of-plane motion decorrelates smoothly, returning restores identical B-mode frames under `--seed=1337` (`0.0` diff), and electronic thermal receiver noise (`receiverThermalNoiseDb`) is independently switchable.
4. **Controls, TGC, SRI & Diagnostic Modes (`C3–C4`):**
   - Added 3-band TGC (`nearDb`, `midDb`, `farDb`), configurable structure-tensor SRI strength (`SRI_FS`), spatial compounding (`off`, `medium`, `high`), deterministic seed toggle, and 10 diagnostic modes (`off`, `impedance`, `atten`, `reflectivity`, `label`, `fibre`, `lamella`, `normals`, `scatter`, `envelope`).

---

## 3. Quantitative Verification Results (`v4.0` Phantoms & `v5.0` Browser Quality)

### A. Pure TypeScript Physical Phantoms (`npm run test:unit`, `physics_phantoms.test.mjs` `12/12` passing)
- **Homogeneous Speckle (Pre-Log Envelope):**
  - Linear `L12-5`: `SNR = 1.9229` (Rayleigh theory `1.9131`), `skew = 0.642` (theory `0.631`), speckle cell `0.919 × 0.169 mm` (`AR = 5.44`).
  - Convex `C5-2`: `SNR = 1.9561`, cell `1.065 × 0.369 mm` (`AR = 2.88`); `0.2 mm` shift `NCC = 0.8463`.
- **Point-Target PSF vs. Depth & Transducer:**
  - `L12-5` lateral FWHM: `1.189 mm @ 8.0 mm` (theory `1.189 mm`), **`0.930 mm @ 22.0 mm` focus** (theory `0.930 mm`), `1.331 mm @ 40.0 mm` (theory `1.331 mm`); axial FWHM `0.118 mm`.
  - Focal waist comparison: `hockey = 0.626 mm`, `linear = 0.930 mm`, `convex = 1.127 mm`.
- **Anisotropy & Specular Interfaces:**
  - Fibre-angle echo attenuation: `0° = 0.00 dB`, `15° = -0.82 dB`, `30° = -3.28 dB`, `45° = -7.24 dB`, `60° = -12.09 dB`.
- **Fluid Cyst / Vessel & Posterior Enhancement:** Contrast `35.71 dB`, `CNR_env = 2.71`, `CNR_gray = 7.28`, posterior enhancement `+6.88 dB` (`theory = 14.20 dB`).
- **Two-Way Attenuation & 3-Band TGC @ 10 MHz:** Expected/measured attenuation slope `-15.200 dB/cm`; uncompensated spread `84.79 dB` → TGC-compensated spread `0.00 dB` + `6.00 dB` far boost.
- **Bone Shadow & Pleural A-Lines:** Bone shadow drop `119.55 dB`; pleural A-line depths detected at `28.1 / 42.1 / 56.1 mm` vs expected `28.0 / 42.0 / 56.0 mm`.
- **Live Curve Integration (`Test 12`):** Verifies [`localAcousticField.ts`](file:///home/antigravity/sgeoffreycctang/sonobody/src/anatomy/localAcousticField.ts) loads all `306` structures (`>= 200` varying radii / reviewed profiles) from [`public/models/neurovascular_curves_v5.json`](file:///home/antigravity/sgeoffreycctang/sonobody/public/models/neurovascular_curves_v5.json) with sub-resolution physical tagging separate from 3D display emphasis.

### B. Full `v5.0` WebGL2 Browser Quality Gate (`python3 scripts/verify_us_quality.py`, `PASSED`, `0` errors)
From `v5_quality/run_metadata.json` (`seed=1337`, `compound=medium`, Chromium `159.0.8154.6` SwiftShader, git dirty working tree pre-commit):
- **ISB Contrast & Fascial Peak:** `isbContrastDb = 4.9 dB`, `isbFasciaP95 = 0.74`.
- **Compounding Variance Reduction (`high` vs `off`):** `speckleVarRatio = 0.4305`, `speckleCvRatio = 0.7131`.
- **Tissue-Locked Continuous Speckle:** `0.2 mm` translation `ncc02mm = 0.9428`.
- **Pleural & Spinal Foramen Gates:** `isb_slid30` `jitter = 0` (`152` cols, `deepMean = 0.248`), `scb` `jitter = 1` (`204` cols, `deepMean = 0.043`, `lungMean = 0.04`), `esp` `jitter = 0` (`100` cols, `deepMean = 0.140`, `lungMean = 0.09`), `lMbbDeepBrightFrac = 0.0068`, `lNeurCapsuleMean = 0.01`, `femFnFaSepM = 0.01501` (`15.01 mm`).
- **Corpus Texture Calibration (`median`, `skew`, `hv`, `lf`):** `isb` (`60.5, 1.09, 2.32, 0.0684`), `esp` (`55.4, 0.59, 1.95, 0.0602`), `pecs` (`49.4, 1.28, 2.04, 0.0548`), `l_neur` (`79.5, 0.50, 1.97, 0.0805`), `peng` (`64.0, 1.19, 2.56, 0.0825`), `pop` (`45.5, 1.45, 1.93, 0.0489`); `linearMedianHvAnisotropy = 2.04`.

---

## 4. `v5.0` Acoustic, Histology & Curve-Field Upgrades

- **Versioned Acoustics Switch (`?acoustics=v4|v5` in [`src/usSim.ts`](file:///home/antigravity/sgeoffreycctang/sonobody/src/usSim.ts)):** Preserves exact `v4` physics for paired 4-way matrix isolation while defaulting `v5` to:
  - **`evalVessel` & Confluence Exclusion (`sameVesselClass` / `isExternalVesselWall`):** Explicitly separates vessel intima/media/adventitia wall specular reflection (`rim`), tangential refractive edge shadowing, low-level intravascular luminal backscatter, and low-attenuation posterior acoustic enhancement, while excluding contiguous same-class vessel boundaries (e.g., `subclavian_v <-> axillary_v` in `CCB`) so joined arterial or venous segments render without synthetic internal septa while preserving artery-to-vein interfaces.
  - **`evalFasciaV5`:** Direction-dependent aponeurotic/fascial interface response weighted by transducer incidence angle and lamellar collagen coherence.
  - **`evalMuscleV5`:** Continuous perimysial/endomysial septation driven by undeformed 3D muscle fibre orientation and pennation angle rather than surface texture patterns.
- **Synchronised Deformed Colour Histology (`ANAT_FS` in [`src/display.ts`](file:///home/antigravity/sgeoffreycctang/sonobody/src/display.ts)):** Samples the exact `inverseDeformWorld` coordinate frame, `tContext` boundary distance/normal map, and `isExternalVesselWall` logic used by `SCATTER_FS`, shaded with Visible Human Female cryosection tissue palette priors so B-mode, contours, and virtual cryosection shift identically under probe compression and soft-tissue slip.
- **Decoupled 3D-Only Branch Emphasis (`#ui-branch-emphasis` in [`src/anatomy.ts`](file:///home/antigravity/sgeoffreycctang/sonobody/src/anatomy.ts)):** Applies world-space normal extrusion (stripping `KHR_mesh_quantization` `modelMatrix` scale while preserving rotation and `-X` mirroring) selectively on 3D nerve/artery/vein materials without changing acoustic radii or `LabelMap` B-mode slicing (`0` pixel difference in B-mode across `0.0 → 1.5 mm` 3D emphasis sweeps).
- **Local Continuous Neurovascular Field ([`src/anatomy/localAcousticField.ts`](file:///home/antigravity/sgeoffreycctang/sonobody/src/anatomy/localAcousticField.ts)):** Queries `306` un-baked source/reviewed splines (`neurovascular_curves_v5.json`) in the probe slice to surface both resolved branches and **sub-resolution anatomical branches** (`< 0.50 mm` physical radius) in the teaching UI without falsely fabricating large B-mode targets.

---

## 5. Constrained ML Adapter & External Wave Solvers (`C5`, Section 12)

- **Constrained Residual Adapter ([`src/ultrasound/mlAdapter.ts`](file:///home/antigravity/sgeoffreycctang/sonobody/src/ultrasound/mlAdapter.ts)):** Ships `DEFAULT_APPEARANCE_ADAPTER_METADATA` (`enabled: false`, `status: 'no_licensed_corpus_loaded'`, `allowStructuralHallucination: false`, `preserveLabels: true`, `maxResidualDb: 3.0`) with pass-through `NO_OP_APPEARANCE_ADAPTER`. No learned weights are active without an authorised licensed corpus.
- **k-Wave / Field II / MUST Reference Solvers:** `NOT IMPLEMENTED` / external MATLAB/Julia solvers were not executed inside this VM; all quantitative phantoms above validate the procedural WebGL2 + TS reference equations directly.

