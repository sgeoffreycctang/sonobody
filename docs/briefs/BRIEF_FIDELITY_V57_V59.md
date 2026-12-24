# BRIEF — Fidelity Programme `v5.7 → v5.9` (`FID-REF`, `FID-US`, `ANAT-SMALL`)

Status: **IMPLEMENTED & VERIFIED ON `main` (2026-12-24, Session 011)** — executed per user order `5.9` (`e4263a9`) → `5.7` (`4aa6257`) → `5.8` (this push). All deterministic & Playwright gates PASS (`verify_anatomical_precision` `258/258`, `Mean EMD 19.81 → 11.09 [+44.0%]`, `eq0 = 0.0%` 6/6, `sagitta = 0.103 mm`, `verify_us_quality` `part1a/1b/2` PASS, `R01 mean_abs_diff = 0.0`, `76/76` bilateral, `7/7` seams, `0` NC leaks). Live `gh-pages` remains `v5.6.0` until release deploy is requested.
Governing docs: `AGENTS.md`, `docs/SONO_3D_MODEL_ARCHITECTURE.md` (`ARCH-3D`), this brief.

## 1. Review — why the gap persists after `v5.6.0`

| # | Symptom (user screenshots v5.5.x–v5.6.0) | Root cause (verified in code/audits) |
|---|---|---|
| R1 | Triangular / faceted bones, polygonal fascia lines | Pipeline optimises **edge length**, not curvature fidelity: bone edge `p95 = 5.4–7.8 mm` (`lossless_geometry.py:edge_length_percentiles_mm`, cap `5.5 mm`), sheets up to `12.6 mm`. A 7 mm chord inside a 40 mm linear FOV is a visible straight segment. `SLICE_FS` intersects flat triangles, so facets go straight into B-mode. |
| R2 | Missing small structures (strap layers, twigs, septa, small ligaments) | Z-Anatomy is an artist atlas: small nerves = curves at assumed calibre, `176` GROUPS lumps, `131` legacy tubes (`0.28 mm` floor, circular), ligaments `< 300` tris (`cc_lig`/`stsl` `12` tris). Only `26` Startup.blend objects are unused → **remaining gaps are not in the source** and need authoring. No per-preset list says which structures *must* be visible. |
| R3 | Image "looks simulated" (blocky tones, neon or absent interfaces) | Each label is a homogeneous region + procedural texture (`NOISE_GLSL` speckle, `lamAmp` lamellae, `TISSUE_FIELD_FS`). Real heterogeneity comes from **sub-mesh microanatomy** (fat lobule septa, perimysium, nerve fascicles, intima-media, periosteum) that is not modelled. `tvt` near limits (`l_neur 3.27` vs `3.30`) confirms piecewise-flat tone. |
| R4 | Each fix creates another artefact (cervical curved lines → neon fascia → over-dim tendons) | Echo/attenuation/gain constants are **hand-tuned against internal metrics** (`verify_us_quality.py`: tvt, r2, skew, contrast, NCC between sim versions). Nothing is compared against a **real sonograph**. |
| R5 | PSF/speckle not probe-like | Speckle is a procedural 3D complex noise shaped by fixed lateral/axial blurs (`LATERAL_FS`, `AXIAL_FS`), 3 fixed elevation slices; no aperture/focus/f-number-driven, depth-varying PSF or frequency-dependent downshift. |
| R6 | Competitor benchmark | `radiovyra.com` blocked by bot check (403) — needs user-supplied screenshots. Radiopaedia-type sources are `CC BY-NC-SA` → **cannot** enter repo (0 NC rule). |

Strengths to keep: `4,096`-ID LabelMap + 4 primitives, 7/7 seams, R01 frozen tables, 13 deterministic gates + Playwright suites, honest capability labels.

## 2. Plan (each phase = one release, gated, `sonobody-release-deploy`)

### Phase A — `v5.7.0` Reference-driven fidelity harness + curvature-exact slicing (`FID-REF`)
1. **Reference corpus (out of repo)** — 10 priority presets first (ISB, SCB, IJV/carotid, PENG, FICB, ESP T5, TAP, RSB, popliteal sciatic, femoral). Source: clinician-acquired, de-identified scans (user/VAL-CL) with probe/freq/depth/gain metadata; stored on Drive `SonoBody_US_Reference/` (not shipped, not NC-contaminating `dist/`). Optional: radiovyra screenshots for qualitative benchmark only.
2. **Reference overlay tool** (`src/education/refOverlay.ts`): load image, 4–6 landmark pairs → affine/TPS warp onto sim frame → per-label ROIs from LabelMap.
3. **Metrics** (`scripts/fidelity_vs_reference.py`, `.venv-sp`): per tissue class echo ratio vs muscle, histogram EMD, speckle SNR & Rayleigh/K fit, axial/lateral autocorrelation length, boundary 10–90 % width, structure-tensor coherence. Writes `pipeline/fidelity_report.json`; CI gate = per-class tolerance table (replaces hand tuning).
4. **Curvature-exact slicing (fixes R1 with no size cost)**: Phong/PN tessellation of the slice plane crossing in `SLICE_FS` (use vertex normals to bend chord to curved arc); plus ROI-adaptive densification so bones/sheets inside preset scan windows reach edge `p95 ≤ 1.5 mm` (pod-wide cap unchanged).
- Gates: existing 13 + Playwright; new `fidelity_vs_reference` on 10 presets; facet metric (max chord sagitta in B-mode ≤ 0.2 mm).

### Phase B — `v5.8.0` Microanatomy field + physics PSF image formation (`FID-US`)
1. **Microanatomy layer** in `TISSUE_FIELD_FS` (parametrised, anatomy-driven, not random): fat lobules (Voronoi 3–10 mm, echogenic septa), Camper/Scarpa split; muscle perimysium along mesh fibre field with pennation & central aponeuroses (rectus femoris, gastroc, deltoid); nerve fascicle maps by level (C5/C6 monofascicular hypoechoic roots → sciatic honeycomb, fascicle count from literature table); vessel intima-media 0.5–1 mm; periosteum/cortex thickness; hyaline cartilage anechoic band.
2. **Scatterer-field convolution**: hashed 3D scatterer field (density/amplitude per class, calibrated in Phase A) convolved with probe-derived PSF (aperture, f-number, transmit focus, elevation lens focus, depth-dependent attenuation → centre-frequency downshift) → envelope → log compression (DR 50–70 dB) → vendor-like gray map. Keep compounding + SRI as post-process options.
3. **Artefact set** completed against references: multi-bounce reverberation between parallel strong reflectors, side-lobe/clutter fill of anechoic lumens, refraction edge shadow, mirror image (pleura/diaphragm), angle-dependent anisotropy for tendon/nerve/fascia, posterior enhancement ∝ Δattenuation.
- Gates: Phase A tolerances pass on 10 → 20 presets; R01 `mean_abs_diff 0.0` (tables frozen; new params live in a versioned `R02` table); M2 iPad ≥ 30 fps (perf budget check in `PERFORMANCE_REPORT.md`).

### Phase C — `v5.9.0` Preset-driven small-structure anatomy (`ANAT-SMALL`)
1. **Small-structure registry** `pipeline/small_structure_registry.json`: per preset, required structures with calibre, depth range, neighbours (e.g. ISB: C5/C6/C7 roots between ASM/MSM, dorsal scapular & long thoracic n. in MSM, phrenic on ASM, transverse cervical a.; PENG: articular branches FN/AON, IPE/AIIS; iPACK: genicular nn./a.; ESP: dorsal rami T1–T12; MBB C3–C7/L1–L5, S1–S3 lateral branches, PPG/PSA, IPGN/RFN). Clinician signs off.
2. **Authoring**: true-calibre elliptical/fascicular `ANALYTIC_TUBE_FIELD` twigs; retire `131` legacy tubes; ungroup `176` GROUPS; densify ligaments to ≥ 1,500 tris; Vloka TN/CPN septum, PECS/SAP sheets, full SCTL; layered hollow viscera (GI wall 5 layers, gallbladder, bladder); Couinaud segments & eye segments.
3. **Position cross-check**: ≤ 2 mm vs atlas/VH female reference (and permissive CT segmentation, e.g. TotalSegmentator dataset — verify licence before ingest) for large-structure size/position sanity.
- Gates: registry coverage 100 %, calibre ±20 %, position ≤ 2 mm; all existing invariants (0 NC, topology, seams, 76/76).

### Phase D — parallel tracks
`ARCH-IPAD` Swift shell, `VAL-HW`, `VAL-CL` (blinded side-by-side sim-vs-real rubric, 1–5 per structure/artefact, feeds Phase A tolerances).

## 3. Sequencing & effort
A (≈1 sprint, unblocks everything; needs ≥ 3 reference images per priority preset from user) → B (≈2 sprints) → C (≈2 sprints, can start registry in parallel with B). Worker briefs: `BRIEF_FID_A_REFERENCE_HARNESS.md`, `BRIEF_FID_B_MICROANATOMY_PSF.md`, `BRIEF_ANAT_C_SMALL_STRUCTURES.md` (to be written at phase start).

## 4. Inputs needed from user
1. De-identified reference sonographs (≥ 3 per priority preset, any vendor; note probe/depth/gain) — or permission for the clinician to upload to Drive.
2. Radiovyra screenshots (optional benchmark).
3. Confirm the 10 priority presets.
