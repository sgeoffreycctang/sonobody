# SonoBody v4.0.0 Ultrasound Physics & Signal Formation

**Verification Suites:** `npm run test:unit` (`tests/ultrasound/physics_phantoms.test.mjs`) & `python3 scripts/verify_us_quality.py`  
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
   - Undeformed tissue coordinates (`invDeform`) index continuous 3D noise with per-structure seeds (`scatterers.ts`) so probe translation preserves speckle correlation (`0.2 mm` NCC = `0.9433` in live WebGL2, `0.8463` in pure TS phantom), out-of-plane motion decorrelates smoothly, returning restores identical B-mode frames under `--seed=1337` (`0.0` diff), and electronic thermal receiver noise (`receiverThermalNoiseDb`) is independently switchable.
4. **Controls, TGC, SRI & Diagnostic Modes (`C3–C4`):**
   - Added 3-band TGC (`nearDb`, `midDb`, `farDb`), configurable structure-tensor SRI strength (`SRI_FS`), spatial compounding (`off`, `medium`, `high`), deterministic seed toggle, and 10 diagnostic modes (`off`, `impedance`, `atten`, `reflectivity`, `label`, `fibre`, `lamella`, `normals`, `scatter`, `envelope`).

---

## 3. Quantitative Verification Results

### A. Pure TypeScript Physical Phantoms (`npm run test:unit`, `39/39` total passing)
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

### B. Full WebGL2 Browser Quality Gate (`python3 scripts/verify_us_quality.py`, `PASSED`, `0` errors)
From [`v4_quality/run_metadata.json`](file:///home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/0dbbe43d-40d5-4259-a6f3-5c59e151cbf5/v4_quality/run_metadata.json) (`seed=1337`, Chromium `159.0.8154.6` SwiftShader):
- **ISB Contrast & Root Dark Cores:** `fat_mean = 0.300` (`-29.6 dB`), `mus_mean = 0.200` (`-35.2 dB`), contrast `5.55 dB`, `fascia_p95 = 0.740`; `C5/C6/C7` dark cores `p25 = 0.118 / 0.071 / 0.067` (`-10.9`, `-15.5`, `-16.2 dB` below fat).
- **Compounding Variance Reduction (`high` vs `off`):** `var_ratio = 0.3671`, `cv_ratio = 0.6356`.
- **Tissue-Locked Continuous Speckle:** `0.2 mm` translation `NCC = 0.9433`.
- **Pleural & Spinal Foramen Gates:** `isb_slid30` `jitter = 0` (`142` cols), `scb` `jitter = 0` (`deepMean = 0.022`, `lung_mean = 0.04`), `esp` `jitter = 0` (`207` cols), `l_mbb` `deepBrightFrac = 0.0069`, `l_neur` `capsule = 0.01`, `fem` `FN–FA` sep `15.01 mm`.
- **Anti-3-Tone Corpus Texture Check:** `isb` (`med=55.3, skew=1.12, hv=2.11`), `esp` (`47.2, 1.07, 2.62`), `pecs` (`46.1, 1.41, 1.94`), `l_neur` (`58.2, 1.06, 2.21`), `peng` (`62.7, 1.22, 2.58`), `pop` (`41.6, 1.55, 1.75`); `linearMedianHvAnisotropy = 2.11`.

---

## 4. Constrained ML Adapter & External Wave Solvers (`C5`, Section 12)

- **Constrained Residual Adapter ([`src/ultrasound/mlAdapter.ts`](file:///home/antigravity/sgeoffreycctang/sonobody/src/ultrasound/mlAdapter.ts)):** Ships `DEFAULT_APPEARANCE_ADAPTER_METADATA` (`enabled: false`, `status: 'no_licensed_corpus_loaded'`, `allowStructuralHallucination: false`, `preserveLabels: true`, `maxResidualDb: 3.0`) with pass-through `NO_OP_APPEARANCE_ADAPTER`. No learned weights are active without an authorised licensed corpus.
- **k-Wave / Field II / MUST Reference Solvers:** `NOT IMPLEMENTED` / external MATLAB/Julia solvers were not executed inside this VM; all quantitative phantoms above validate the procedural WebGL2 + TS reference equations directly.
