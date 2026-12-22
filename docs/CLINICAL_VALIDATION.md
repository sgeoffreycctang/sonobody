# SonoBody v5.4.0 Clinical Validation Status, Review Protocol & DICOM Ingestion Workflow (`ARCH-3D` Phase 1–2)

**Overall Clinical Status:** **`IMPLEMENTED — CLINICAL VALIDATION PENDING`**  

Per Section 15 and Guideline honesty rules: no de-identified patient DICOM cine corpus was bundled in the repository or cloud VM, and independent multi-clinician blinded scoring has **not** yet been conducted. SonoBody `v5.4.0` + `ARCH-3D` Phase 1–2 is verified here at the **anatomical provenance/topology (`2,467` regional structures + `11` `body_shell` = `2,478` shipped meshes, `38` bilateral presets / `14` Diagnostic Views), `neck_bp + upper_limb` lossless 4-primitive pilot (`droppedFlRatio=0.0`, `maxLandmarkHausdorffMm=0.1573 mm`), Visible Human Female cryosection spatial cross-check, synthetic physics/unit suite, corpus texture (`verify_us_quality.py`), and historical `v5.0` 4-way matrix comparison level only**.

---

## 1. De-Identified Cine / DICOM Review Workflow & Editorial References

When external institutional ethics / data-use authorisation permits loading clinical cine loops for offline comparison:
1. **Strict Metadata Scrubbing & Safe Storage:** Strip DICOM tags (`PatientName`, `PatientID`, `PatientBirthDate`, `InstitutionName`, `ReferringPhysicianName`, timestamps, sequence UIDs) and crop burned-in header overlays; store authorised clips **outside git history** with an explicit dataset licence manifest.
2. **Acquisition Record Metadata Required per Clip:**
   - System & transducer model (e.g., `L12-5`, `L15-7`, `C5-2`)
   - Nominal transmit frequency (`MHz`), depth (`cm`), focal zone (`cm`), gain (`dB`), dynamic range (`dB`), compounding setting (`off`/`med`/`high`)
   - Calibrated pixel spacing (`mm/px`), anatomical region, laterality (`left`/`right`), posture (`supine`, `oblique`, `lateral`, `sitting`), and operator maneuver description (`static`, `slide`, `tilt`, `compress`).
   - Record all unknown acquisition fields explicitly as `unknown` rather than imputing values.
3. **Subject Split:** Hold out independent subjects across distinct ultrasound machines prior to any appearance or shader calibration adjustments.
4. **Editorial Reference Policy:** NYSORA educational pages are used strictly as an **editorial reference** for sonoanatomical conventions; no NYSORA imagery, meshes, or proprietary media are bundled or redistributed in SonoBody.

---

## 2. Blinded 4-Way & Continuous Sweep Review Protocol

Evaluators (regional anaesthesia & pain medicine specialists) inspect **randomized, unlabelled raw B-mode renders and continuous sweeps first** (Clean Image mode, version & condition `A/B/C/D` hidden) before revealing the registered overlay contours (`overlayRenderer.ts`), deformed histology slice (`ANAT_FS`), and 3D slice plane:

| Criterion | Score Scale (`1–5`) | Core Question |
| :--- | :---: | :--- |
| Landmark Relationships | `1–5` | Are nerves, vessels, muscles, pleura, and bone in credible anatomical relationships across both presets and non-preset oblique sweeps? |
| Tissue Echogenicity & Architecture | `1–5` | Are vessel walls vs low-level lumen scatter, directional fascia, perimysial muscle septation, fat lobules, and nerve fascicles distinguishable? |
| Depth & Geometric Scale | `1–5` | Do structure depths and variable pre-bake calibers match adult sonoanatomy under standard window bounds without exaggerated small-branch inflation? |
| Continuity & Seam Transitions | `1–5` | Do neurovascular paths and fascial layers remain coherent across transverse, longitudinal (`90°`), oblique, and inter-regional seam sweeps? |
| Biomechanical & Histology Sync | `1–5` | Do venous collapse, arterial pulsation, pleural sliding, B-mode, contours, and `ANAT_FS` histology shift identically under probe compression? |
| Artefacts & Pitfalls | `1–5` | Are rib shadows, A-lines, lateral vessel edge dropout, and posterior enhancement realistic without distracting spikes? |
| Educational Utility | `1–5` | Suitable for teaching block target identification (including honest sub-resolution `< 0.50 mm` anatomical markers vs resolved B-mode targets)? |

---

## 3. Whole-Body 38-Preset, `v5.4.0` / `ARCH-3D` Phase 1–2 & Non-Preset Sweep Checklist

All `38` presets (`76` Right+Left runs across `7` pods, including `upper_limb`'s `ELBOW MED`, `ELBOW RAD`, `FOREARM ULN`, `WRIST CTS`) and `14` Diagnostic Views are verified geometrically and in live WebGL2 (`verify_v4_e2e.py`), alongside historical `v5.0` matched 4-way checks (`A/B/C/D`), `9` non-preset oblique/longitudinal sweeps, and `6/6` bidirectional validator seams (`7`th seam `thorax_abd <-> hip` queued for Phase 3), awaiting blinded clinician sign-off on:
- **`isb`:** C5–C7 root fascicular pattern vs anterior/middle scalene, IJV/carotid sheath (`evalVessel` wall vs lumen), phrenic nerve, and continuous longitudinal sweep.
- **`stb`:** Root coalescence into superior trunk under omohyoid and suprascapular takeoff.
- **`scb`:** Corner-pocket relationship (`subclavian_a`, `rib1` shadow, smooth `parietal_pleura`, A-lines).
- **`ccb` (Post-`R03` Fix):** Cord clustering lateral to `axillary_a`/`v` (`15.1 mm` span in `48×50 mm` window) deep to `subclavius` / `clavipect_fascia` vs `rib2` and `parietal_pleura`.
- **`axb`:** Median, ulnar, radial, musculocutaneous, and medial cutaneous separation + oblique distal sweep (`+15 mm`, `28°` rot, `8°` tilt).
- **`scp` / `ssb`:** Posterior SCM border depth (`scp`) and suprascapular notch/ligament window (`ssb`).
- **`head_face` (`gon`, `tmj_atn`, `parotid`, `submand`, `son`, `ion`, `mn`, `max_ppf`):** Upgraded `GON` suboccipital plane (`semispinalis_cap` / `obliquus_cap_inf` / `suboccipital_fascia` / `occipital_a`), recovered `parotid_duct` (`fluid`), and disambiguated `V3` branch labels.
- **`thorax_abd` (`qlb` VH-female-referenced procedural `kidney`, `tap` longitudinal sweep, `pecs`, `sap`, `esp`, `rsb`):** Clean-room kidney parenchyma/hilum acoustics and chest/abdominal wall continuity.
- **`spine_pain`, `hip` (`fem` distal oblique sweep), `lower_limb` (`pop` longitudinal sweep, `acb`, `ipack`, `ankle_ptn`, `ankle_dpn`):** Inter-regional continuity across `hip<->lower_limb` (`femoral_n`, `saphenous_n`) and distal branches.

**Outstanding Dependency:** Authorised de-identified cine dataset + ≥ 2 independent board-certified regional anaesthesia reviewers.

