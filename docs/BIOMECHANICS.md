# SonoBody v4.0.0 Probe Contact, Tissue Deformation & Physiological Motion

**Modules:** [contactSolver.ts](file:///home/antigravity/sgeoffreycctang/sonobody/src/biomechanics/contactSolver.ts), [deformationField.ts](file:///home/antigravity/sgeoffreycctang/sonobody/src/biomechanics/deformationField.ts), [materialProperties.ts](file:///home/antigravity/sgeoffreycctang/sonobody/src/biomechanics/materialProperties.ts), [physiologicalMotion.ts](file:///home/antigravity/sgeoffreycctang/sonobody/src/biomechanics/physiologicalMotion.ts)  
**Test Coverage:** `tests/biomechanics/biomechanics_suite.test.mjs` (`npm run test:unit`) + `tests/integration/verify_v4_e2e.py` (`E2E 3/5`)  
**Status:** `IMPLEMENTED — CLINICAL VALIDATION PENDING`  

---

## 1. Finite-Footprint Contact Solver & Acoustic Coupling (`ContactSolver`)

Replaces point-origin translation with a discrete footprint sampled across [`TRANSDUCER_PROFILES`](file:///home/antigravity/sgeoffreycctang/sonobody/src/ultrasound/transducers.ts) (`linear`, `hockey`, curved `convex` arc):
- **Five Contact States:** `FREE_SPACE`, `INITIAL_CONTACT`, `PARTIAL_CONTACT` (heel-toe tilt asymmetry), `FULL_CONTACT`, and `LIFT_OFF`.
- **No Uncalibrated Force Claims:** `indentationM` and `couplingQuality` are strictly geometric displacement quantities (`mm` UI control `#indentMm` / pressure slider) derived from skin surface intersection — never uncalibrated Newton force estimates.
- **Acoustic Coupling Blackout:** Lifting the probe off the skin (`LIFT_OFF` / `FREE_SPACE`) attenuates real-time coupling gain in `usSim.ts` / `display.ts` (`base_mean_luma = 34.41 → liftoff_mean_luma = 4.78` at `-6.0 mm` in `verify_v4_e2e.py`) rather than silently displaying frozen images as live scans.

---

## 2. Synchronised Forward & Inverse `C²` Deformation Field

- **Material Responses (`biomechanicalMaterials.json`):** Assigns relative compressibility (`stiffnessKPa` strain weighting), myofascial slip (`fasciaSlidingCoeff`), venous collapsibility (`venousCompliance`), arterial pulsatility (`arterialPulsatility`), respiratory coupling (`respiratoryCoupling`), and a strict **rigid bone zero-displacement mask (`rigidMask: 1`)**.
- **Synchronization (`deformationRevision`):**
  - Forward deformation displaces 3D soft tissues, skin contact rings, and anatomical contour/label extraction (`computeLabels` / `overlayRenderer`).
  - Inverse deformation warps undeformed tissue scatterer lookups in `usSim.ts` & `DeformationField` without foldover (`detJ > 0.25` enforced).
- **Verified Mechanics Invariants (`biomechanics_suite.test.mjs` & `e2e_report.json`):**
  - Zero indentation (`0.0 mm`) reproduces exact identity (`release_diff_pct_gt20 = 0.0%`).
  - Forward/inverse round-trip error verified **`< 0.02 mm`** across soft tissue, collapsible veins, and rigid bone (`detJ > 0.25`).
  - Under **`+8.0 mm` indentation** in live WebGL2 (`isb`), **`42.10%`** of B-mode pixels (`indent_diff_pct_gt2`) visibly compress and displace, then recover identically upon release (`0.0% >20` diff).

---

## 3. Independent Physiological Motion Controls (`physiologicalMotion.ts`)

User UI toggles (`#physPauseBtn`, `#physSlowBtn`, `#physResetBtn`, `#physBreath`, `#physCardiac`, `#physVein`) drive deterministic phase-locked waveforms via [`SimulationClock`](file:///home/antigravity/sgeoffreycctang/sonobody/src/core/simulationClock.ts):
- **Respiratory / Pleural Sliding:** Coupled axial cranio-caudal lung/pleural sliding + rib/intercostal chest excursion.
- **Arterial Systolic Pulsation:** Biphasic arterial expansion pulse vs vein quiescence.
- **Venous Compression:** Pressure-dependent collapsible lumen flattening under progressive transducer indentation (`jugular`, `femoral_v`, `axillary_v`, `subclavian_v`).
- **Deterministic Pause / Slow-Mo (`0.25×`) / Phase Reset / Seed Mode:** Ensures repeatable capture and educational walkthroughs.

---

## 4. Biomechanical Limitations

- Quasi-static `C²` displacement-weighted proxy (not full dynamic finite-element solver) chosen to maintain interactive WebGL2 frame rates.
- Skin surface stiffness uniform outside category/structure overrides (`biomechanicalMaterials.json`); pathologic fibrosis/edema stiffness variants are not modelled yet.
