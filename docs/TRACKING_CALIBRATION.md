# SonoBody v6.1.0 Multimodal Tracking, Calibration & Fusion

**Test Suites:** `npm run test:unit` (`tests/tracking/tracking_suite.test.mjs`, D1–D5 tests) + `tests/tracking/lateral_and_6dof_v61.test.mjs` (`v6.1.0` `L1–L6`, `A1–A3`, `A5` synthetic tests; see [`docs/briefs/BRIEF_TRACKING_V61_LATERAL_6DOF.md`](file:///home/antigravity/sgeoffreycctang/sonobody/docs/briefs/BRIEF_TRACKING_V61_LATERAL_6DOF.md))  
**Overall Status:** `IMPLEMENTED — HARDWARE VALIDATION PENDING` (synthetic D1–D5 & `v6.1.0` unit verification; physical camera, ArUco rig, smartphone WebXR VIO, and pivot-fixture bench trials pending)  

---

## 1. Honest Capability Reporting (`D1`)

[`probeCapabilities`](file:///home/antigravity/sgeoffreycctang/sonobody/src/core/capabilities.ts#L8-L108) inspects browser interfaces at startup and strictly distinguishes **measured**, **inferred**, and **unavailable** capabilities:
- **WebXR 6-DoF Pose (`webxrPose`):** `navigator.xr.isSessionSupported('immersive-ar')` supplies local visual-inertial odometry (`WebXR VIO 6-DoF`) pose when run over HTTPS (`serve_https.py` / hosted HTTPS). It does **not** activate raw Time-of-Flight (ToF) depth sensing.
- **Depth Sensing (`depthSensing`):** Reported explicitly as `available: false, provenance: 'unavailable'` in browser WebXR unless a genuine `XRDepthInformation` frame is received, so unobserved hardware depth is never mislabeled as measured ToF depth. Landmark scale derives either from `WebXR VIO 6-DoF` pose or calibrated ArUco PnP geometry.
- **Body Landmarks (`bodyLandmarker`):** Tagged `provenance: 'inferred'` (`MediaPipe PoseLandmarker` + anatomical priors), preventing predicted skeleton points from re-entering sensor fusion as independent camera measurements.

---

## 2. Calibration Pipeline & Coordinate Registration (`D2–D4`)

1. **Multi-View Camera Intrinsics ([`src/tracking/cameraCalibration.ts`](file:///home/antigravity/sgeoffreycctang/sonobody/src/tracking/cameraCalibration.ts)):**
   - Replaces legacy hardcoded `fx = fy = 0.92 × W` pinhole guesses with multi-orientation planar calibration fitting focal lengths `(fx, fy)`, principal point `(cx, cy)`, and radial/tangential distortion `(k1, k2, p1, p2)`.
   - Calibrations key on camera ID, lens, pixel resolution, mirror state, crop, and preview zoom — automatically invalidating when any imaging property changes.
   - **Synthetic Fixture Result (`[D1]`):** `trainRMS = 0.1180 px`, `heldOutRMS = 0.1356 px`, recovered `fx = 1139.93` (gt `1140`), `k1 = -0.1942` (gt `-0.18`).
2. **Physical Marker Size & Scale Calibration ([`src/tracking/deviceCalibration.ts`](file:///home/antigravity/sgeoffreycctang/sonobody/src/tracking/deviceCalibration.ts)):**
   - Separates physical `markerSizeM` and `markerSpacingM` from legacy `42 mm` / `77 mm` defaults, invalidates phone-screen SVGs after CSS/DPR/zoom changes, includes a `100 mm` calibration print template check, and resolves planar PnP ambiguity via reprojection RMS + positive-depth + IMU alignment checks.
   - **Synthetic Fixture Result (`[D2]`):** Correcting a `35 mm` marker mis-assumed as `42 mm` eliminated **`197.4 mm → 0.000 mm`** depth error (`reprojRMS = 0.0000 px`, `imuBranchErr = 0.00°`).
3. **Phone-to-Probe Pivot & Axis Calibration ([`src/tracking/pivotCalibration.ts`](file:///home/antigravity/sgeoffreycctang/sonobody/src/tracking/pivotCalibration.ts)):**
   - Solves `p_device(i) + R_device(i) · r = c` via SVD with condition-number (`κ`) gating to find device-local probe contact tip offset `r` and pivot point `c` (avoiding hardcoded offsets without verification).
   - **Synthetic Fixture Result (`[D3]`):** `tipErr = 0.094 mm`, `trainRMS = 0.203 mm`, `p95 = 0.296 mm`, `heldOutRMS = 0.176 mm`, `κ = 5.66`, phantom tip translation under pure pivot rotation = `7.08 × 10⁻¹⁷ m`.
4. **7-Region Subject Registration ([`src/tracking/bodyRegistration.ts`](file:///home/antigravity/sgeoffreycctang/sonobody/src/tracking/bodyRegistration.ts)):**
   - Replaces pelvic/neck landmark leakage in `bodyScan.ts` with region-specific external skin correspondence sets (Kabsch rigid fit and bounded Umeyama similarity fit) and computes `T_patient_probe = inverse(T_camera_patient) · T_camera_probe`, invalidating on side, posture, or device reset. (`upper_limb` added as 7th pod in `v5.3.0`; midline pod offsets `REGION_MIDLINE_POD_WORLD_OFFSETS` and anatomical lateral core offsets `REGION_ANATOMICAL_CORE_X_RIGHT` added in `v6.1.0`.)
   - **Synthetic Held-Out Landmark Errors (`[D4]`):**
     - `head_face`: `RMS = 0.453 mm`, `heldOut = 0.746 mm`
     - `neck_bp`: `RMS = 0.436 mm`, `heldOut = 0.443 mm`
     - `thorax_abd`: `RMS = 0.445 mm`, `heldOut = 0.547 mm`
     - `spine_pain`: `RMS = 0.183 mm`, `heldOut = 1.030 mm`
     - `hip`: `RMS = 0.245 mm`, `heldOut = 0.896 mm`
     - `lower_limb`: `RMS = 0.375 mm`, `heldOut = 0.261 mm`

---

## 3. Time-Aligned Sensor Fusion & Diagnostics (`D5–D6`)

- **Shared Protocol & Deduplication ([`src/companion/protocol.ts`](file:///home/antigravity/sgeoffreycctang/sonobody/src/companion/protocol.ts), [`src/tracking/sensorFusion.ts`](file:///home/antigravity/sgeoffreycctang/sonobody/src/tracking/sensorFusion.ts)):** Deduplicates BroadcastChannel, WebRTC, and SSE packets by `(sessionId, source, sequence)` (strict monotonic default `SequenceDeduplicator(1)`; bounded sliding out-of-order window `SequenceDeduplicator(32)` enabled in `phoneProbe.ts` in `v6.1.0`), rejects obsolete sessions, estimates clock offset from paired epoch/monotonic RTT timestamps (finite-guarded `driftMsPerSec`), and gates correlated XR+IMU updates.
- **8-State Tracking FSM:** `UNINITIALISED → CALIBRATING → TRACKED → DEGRADED → PREDICTED → HELD → LOST → REACQUIRING`.
- **Synthetic Fusion & Replay (`[D5]`):** Visited all `8/8` states, `latencyP50 = 15.0 ms`, `p95 = 55.0 ms`, gated `1` dropout, `1` outlier, `1` duplicate, and `1` obsolete session; replaying `11` recorded frames via [`sessionRecorder.ts`](file:///home/antigravity/sgeoffreycctang/sonobody/src/tracking/sessionRecorder.ts) produced **bitwise-identical (`true`)** output.

---

## 4. `v6.1.0` Lateral & 6-DoF Tracking Hardening (`L1–L6`, `A1–A3`, `A5`)

Software-level improvements addressing lateral flank drop-outs, oblique ArUco visibility, posture-dependent 2-tap calibration, and multi-transport clock/sequence stability (synthetic test suite: `tests/tracking/lateral_and_6dof_v61.test.mjs`):

1. **Posture-Invariant 2-Tap `antHint` Triad (`A3` — `computePostureInvariantXrToModel`):**
   - Anchors the second triad basis vector to a canonical normalized outward contact normal `nTapModel(region, side)` paired with `antHintXr` whenever `|antHintXr × e1x| ≥ 0.28` (degenerate fallback raised `1e-4 → 0.25`).
   - Eliminates the `90°` supine cranial-vs-anterior swap and the upright vertical-chord `1/sin θ` azimuth explosion across horizontal (`hip`, `neck_bp`) and vertical (`lower_limb`, `upper_limb`, `spine_pain`) baselines.
   - Applies anisotropic scaling along the chord (`axialScale ∈ [0.72, 1.38]`) and transversely (`transverseScale = √axialScale ∈ [0.88, 1.14]`).
2. **7-Region Elliptic-Cylinder Lateral Unwrapping & Anatomical Cores (`L2`, `L6` — `unwrapRegionalLateralProjection`, `computeRegionalXrCore`):**
   - Unwraps all 7 regions (anterior-primary for `head_face`, `neck_bp`, `thorax_abd`, `hip`, `lower_limb`, `upper_limb`; posterior-primary `π` for `spine_pain`) around side-signed anatomical core axes (`right`: `X < 0`, `left`: `X > 0`) rather than post-`v5.1` midline `X = 0` pod origins.
   - Blends camera azimuth smoothly with `imuAzimuthRad` (`wImu: 0.25 → 0.85` smoothstepped over `[0.20, 0.60]` of `max(|xFromCoreM / rLatM|, |relImu|)`), clamps `relThetaRad ∈ [-2.35, +2.35] rad` (`±135°`), and casts a 5-ray inward fan with analytical cylinder/ellipsoid fallback to avoid lateral pod-seam dropouts.
   - Gates hybrid `xrWebcamFiducialOffsetModel` updates to frontal dual-marker high-confidence ArUco (`markers.length ≥ 2`, `|outNormal.x| < 0.55`, confidence `≥ 0.72`), decaying `0.92×` laterally, and wraps desk/optical motion cylindrically around the regional core.
3. **WebXR VIO `emulatedPosition` Coasting & Auto-Recovery (`L1` — `PhoneOnboardingMachine`, `build_phone_companion.py`):**
   - Tracks `xrSessionLive` + `xrEmulatedSinceMs`. During lateral close-skin occlusion when `WebXR VIO 6-DoF` emits `emulatedPosition: true`, `trackingState` transitions to `'limited'` while preserving `xrActive = true`, `S7_READY`/`S6_CAL`, and `lastTrackedCamPos` for up to **`4,500 ms`** (continuing 60 Hz `qCam` + lever-arm rotation).
   - Preserves the `1,000 ms` `hasPose: false` `XR_TRACKING_LOST` timeout and automatically recovers to `S7_READY`/`S6_CAL` once `hasPose: true, emulated: false` resumes. Non-XR keepalives hold `xrActive = true` for `1,500 ms`.
4. **Dynamic `1280×720` Intrinsics, Isotropic Worker Canvas & Budget Hysteresis (`A5` — `syncCameraIntrinsicsToFrame`, `computeWorkerCanvasDims`, `updateVisionBudget`):**
   - Dynamically rescales `cameraIntrinsics` whenever video resolution changes (`1280×720` → `cx = 640, cy = 360, fx = 1177.6` uncalibrated, or crop/resize-transformed calibrated intrinsics).
   - Sizes the Pose/Face/Hand worker canvas isotropically (`computeWorkerCanvasDims(1280, 720, 384) → { width: 384, height: 216 }`), eliminating aspect distortion on `FaceLandmarker` `4×4` head-pose matrices and body rulers.
   - Applies an 8-frame worker startup warmup and hysteresis recovery (`≤ 0.72 × budgetMs = 32.4 ms` for 8 consecutive frames resets `degraded: false`).
5. **Decoupled IMU Beam Azimuth, Oblique/Mirrored ArUco & Hand-Coupled Carry-Over (`L3`, `L4`, `L5`):**
   - `computeDecoupledImuBeamAzimuthRad` (`src/tracking/xrTracker.ts`, re-exported by `src/phoneProbe.ts`) computes `qRel = qTare⁻¹ · qCurrent` (removing the legacy `55°` yaw auto-reset) so sweeps stay continuous across `0° → 65° → 95° → 120°` while pure in-plane spin around the probe beam changes azimuth `< 2°`.
   - `src/aruco.ts` relaxes grazing quad thresholds (`55°–80°`), adds `±2 px` subpixel gradient-orthogonality corner refinement, and supports `allowMirrored: true` (default `false`) for horizontally mirrored webcams; `estimateObliqueMarkerTip3D` performs dual-branch planar PnP disambiguation with IMU guidance; `assessMarkerEdgeQuality` uses a smooth linear confidence ramp (`0.14 → 0.48`) and lowers the `'edge_on'` cut from `0.35 → 0.21` (keeping `~70°` oblique quads usable as `'single'`).
   - 7-region `isHandCandidateInRegionWorkspace` fixes limb/upper-torso/flank hand-landmark gating, `suppressEdgeExtrapolation` applies across all 7 regions, and `ImuArucoCarryOver(2500, 30000)` coasts up to `30 s` when hand-coupled (`carryTip({ qNow, handAnchorPx, nowMs, maxHoldMs?, selfieMirror? })` with `selfieMirror: this.flipLR` ENU-to-screen mapping).
6. **Multi-Transport Clock & Sequence Hardening (`A1`, `A2`):**
   - Fixes `setClockOffset` parameter order (`driftMsPerSec = 0`, finite-guarded) and pairs epoch (`Date.now()`) and monotonic (`performance.now()`) ping/pong timestamps.
   - Adds bounded sliding-window deduplication (`SequenceDeduplicator(32)`) in `phoneProbe.ts` while retaining default `SequenceDeduplicator(1)` strictness.

---

## 5. Hardware Validation Status (`D6` & `v6.1.0`)

| Metric | Initial Proposed Target | Stretch Target | Synthetic Test Result (`tracking_suite.test.mjs` / `v6.1.0`) | Physical Hardware Bench Result |
| :--- | :---: | :---: | :---: | :--- |
| Static contact-point RMS jitter | `≤ 1.0 mm` | `≤ 0.5 mm` | Measured in replay/filter tests (`<0.2 mm`) | `NOT TESTED — HARDWARE VALIDATION PENDING` |
| Tracked translation RMS error | `≤ 3.0 mm` | `≤ 1.5 mm` | `0.18–0.45 mm` (Kabsch fit), `0.000 mm` (calibrated D2) | `NOT TESTED — HARDWARE VALIDATION PENDING` |
| Orientation RMS error | `≤ 3.0°` | `≤ 1.5°` | `0.00°` (calibrated D2 branch) | `NOT TESTED — HARDWARE VALIDATION PENDING` |
| Pivot contact-point RMS error | `≤ 3.0 mm` | `≤ 1.0 mm` | `0.203 mm` train / `0.176 mm` held-out (`D3`) | `NOT TESTED — HARDWARE VALIDATION PENDING` |
| Motion-to-display latency (p95) | `≤ 100 ms` | `≤ 60 ms` | `55.0 ms` fusion pipeline (`D5`, synthetic) | `NOT TESTED — HARDWARE VALIDATION PENDING` |
| Lateral unwrap `0°→95°` surface error (7 regions) | `≤ 4.0 mm` | `≤ 2.0 mm` | `PASS` (`lateral_and_6dof_v61.test.mjs`, `11/11` suite) | `NOT TESTED — HARDWARE VALIDATION PENDING` |
| Upright + supine 2-tap `antHint` mapping error | `≤ 2.0 mm` | `≤ 1.0 mm` | `PASS` (`lateral_and_6dof_v61.test.mjs`, `11/11` suite) | `NOT TESTED — HARDWARE VALIDATION PENDING` |
| Pure `90°` in-plane beam-spin azimuth leakage | `≤ 2.0°` | `≤ 0.5°` | `PASS` (`lateral_and_6dof_v61.test.mjs`, `11/11` suite) | `NOT TESTED — HARDWARE VALIDATION PENDING` |
| Grazing `~70°` oblique ArUco detection & hold | `No dropout` | `Continuous 30 s hand-coupled` | `PASS` (`lateral_and_6dof_v61.test.mjs`, `11/11` suite) | `NOT TESTED — HARDWARE VALIDATION PENDING` |

*Targets in Section D6 and `v6.1.0` are engineering goals tested synthetically in Node; physical optical/WebXR VIO/IMU hardware validation across real mobile devices and optical ground-truth fixtures remains required before claiming any real-device accuracy.*

