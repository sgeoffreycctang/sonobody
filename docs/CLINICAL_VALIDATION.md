# SonoBody v4.0.0 Clinical Validation Status, Review Protocol & DICOM Ingestion Workflow

**Overall Clinical Status:** **`IMPLEMENTED — CLINICAL VALIDATION PENDING`**  

Per Section 15 and Guideline honesty rules: no de-identified patient DICOM cine corpus was bundled in the repository or cloud VM, and independent multi-clinician blinded scoring has **not** yet been conducted. SonoBody is validated here at the **synthetic physics, anatomical graph/topology, and automated corpus-texture regression level only**.

---

## 1. De-Identified Cine / DICOM Review Workflow (`G4`)

When external institutional ethics / data-use authorisation permits loading clinical cine loops for offline comparison:
1. **Strict Metadata Scrubbing & Safe Storage:** Strip DICOM tags (`PatientName`, `PatientID`, `PatientBirthDate`, `InstitutionName`, `ReferringPhysicianName`, timestamps, sequence UIDs) and crop burned-in header overlays; store authorised clips **outside git history** with an explicit dataset licence manifest.
2. **Acquisition Record Metadata Required per Clip:**
   - System & transducer model (e.g., `L12-5`, `L15-7`, `C5-2`)
   - Nominal transmit frequency (`MHz`), depth (`cm`), focal zone (`cm`), gain (`dB`), dynamic range (`dB`), compounding setting (`off`/`med`/`high`)
   - Calibrated pixel spacing (`mm/px`), anatomical region, laterality (`left`/`right`), posture (`supine`, `oblique`, `lateral`, `sitting`), and operator maneuver description (`static`, `slide`, `tilt`, `compress`).
   - Record all unknown acquisition fields explicitly as `unknown` rather than imputing values.
3. **Subject Split:** Hold out independent subjects across distinct ultrasound machines prior to any appearance or shader calibration adjustments.

---

## 2. Blinded Clinician Review Protocol & Scoring Rubric

Evaluators (regional anaesthesia & pain medicine specialists) inspect **randomized, unlabelled raw B-mode clips first** (Clean Image mode, version hidden) before revealing the registered overlay contours (`overlayRenderer.ts`) and 3D slice plane:

| Criterion | Score Scale (`1–5`) | Core Question |
| :--- | :---: | :--- |
| Landmark Relationships | `1–5` | Are nerves, vessels, muscles, pleura, and bone in credible anatomical relationships? |
| Tissue Echogenicity & Architecture | `1–5` | Are hypoechoic roots vs fascicular peripheral trunks, muscle pennation, fat lobules, and fascia distinguishable? |
| Depth & Geometric Scale | `1–5` | Do structure depths and calibers match adult sonoanatomy under standard window bounds? |
| Anisotropy & Motion Coherence | `1–5` | Do tilt/rock/slide motions produce plausible tendon/nerve anisotropy and coherent sweep continuity? |
| Biomechanical Response | `1–5` | Do venous collapse, arterial pulsation, pleural sliding, and contact loss behave believably? |
| Artefacts & Pitfalls | `1–5` | Are rib shadows, A-lines, posterior enhancement, and clavicle acoustic windows realistic without distracting spikes? |
| Educational Utility | `1–5` | Suitable for teaching block target identification and needle/plane mental mapping? |

---

## 3. Initial Benchmark Questions (`neck_bp` + Whole-Body 34-Preset Checklist)

All 34 presets are verified geometrically and in live WebGL2 (`68` Right+Left runs passing), awaiting blinded clinician sign-off on:
- **`isb`:** C5–C7 root fascicular pattern vs anterior/middle scalene, IJV/carotid sheath, phrenic nerve, and continuous sweep into trunks.
- **`stb`:** Root coalescence into superior trunk under omohyoid and suprascapular takeoff.
- **`scb`:** Corner-pocket relationship (`subclavian_a`, `rib1` shadow, smooth `parietal_pleura`, A-lines).
- **`ccb` (Post-`R03` Fix):** Cord clustering lateral to `axillary_a`/`v` (`17.3–32.4 mm` depth, `15.1 mm` span) deep to `subclavius` / `clavipect_fascia` vs `rib2` and `parietal_pleura`.
- **`axb`:** Median, ulnar, radial, and musculocutaneous separation around axillary vessels & pressure compressibility.
- **`scp` / `ssb`:** Posterior SCM border depth (`scp`) and suprascapular notch/ligament window (`ssb`).
- **Remaining 27 Presets (`thorax_abd` 6, `spine_pain` 4, `hip` 4, `lower_limb` 5, `head_face` 8):** Canonical anatomy, variant representation, and visibility limits across both sides.

**Outstanding Dependency:** Authorised de-identified cine dataset + ≥ 2 independent board-certified regional anaesthesia reviewers.
