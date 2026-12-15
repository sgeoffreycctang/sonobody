# SonoBody v4.0.0 Multimodal Tracking, Calibration & Fusion

**Test Suite:** `npm run test:unit` (`tests/tracking/tracking_suite.test.mjs`, D1–D5 tests)  
**Overall Status:** `IMPLEMENTED — HARDWARE VALIDATION PENDING` (synthetic D1–D5 verification `PASSED`; physical camera, ArUco rig, smartphone WebXR, and pivot-fixture bench trials pending)  

---

## 1. Honest Capability Reporting (`D1`)

[`probeCapabilities`](file:///home/antigravity/sgeoffreycctang/sonobody/src/core/capabilities.ts#L8-L108) inspects browser interfaces at startup and strictly distinguishes **measured**, **inferred**, and **unavailable** capabilities:
- **WebXR 6-DoF Pose (`webxrPose`):** `navigator.xr.isSessionSupported('immersive-ar')` supplies local visual-inertial odometry (VIO) pose when run over HTTPS (`serve_https.py` / hosted HTTPS). It does **not** activate raw Time-of-Flight (ToF) depth sensing.
- **Depth Sensing (`depthSensing`):** Reported explicitly as `available: false, provenance: 'unavailable'` in browser WebXR so unobserved hardware depth is never mislabeled as measured ToF depth. Landmark scale derives either from WebXR 6-DoF pose or calibrated ArUco PnP geometry.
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
4. **6-Region Subject Registration ([`src/tracking/bodyRegistration.ts`](file:///home/antigravity/sgeoffreycctang/sonobody/src/tracking/bodyRegistration.ts)):**
   - Replaces pelvic/neck landmark leakage in `bodyScan.ts` with region-specific external skin correspondence sets (Kabsch rigid fit and bounded Umeyama similarity fit) and computes `T_patient_probe = inverse(T_camera_patient) · T_camera_probe`, invalidating on side, posture, or device reset.
   - **Synthetic Held-Out Landmark Errors (`[D4]`):**
     - `head_face`: `RMS = 0.453 mm`, `heldOut = 0.746 mm`
     - `neck_bp`: `RMS = 0.436 mm`, `heldOut = 0.443 mm`
     - `thorax_abd`: `RMS = 0.445 mm`, `heldOut = 0.547 mm`
     - `spine_pain`: `RMS = 0.183 mm`, `heldOut = 1.030 mm`
     - `hip`: `RMS = 0.245 mm`, `heldOut = 0.896 mm`
     - `lower_limb`: `RMS = 0.375 mm`, `heldOut = 0.261 mm`

---

## 3. Time-Aligned Sensor Fusion & Diagnostics (`D5–D6`)

- **Shared Protocol & Deduplication ([`src/companion/protocol.ts`](file:///home/antigravity/sgeoffreycctang/sonobody/src/companion/protocol.ts), [`src/tracking/sensorFusion.ts`](file:///home/antigravity/sgeoffreycctang/sonobody/src/tracking/sensorFusion.ts)):** Deduplicates BroadcastChannel, WebRTC, and SSE packets by `(sessionId, source, sequence)`, rejects obsolete sessions, estimates clock offset from RTT (supporting zero and negative offsets), and gates correlated XR+IMU updates.
- **8-State Tracking FSM:** `UNINITIALISED → CALIBRATING → TRACKED → DEGRADED → PREDICTED → HELD → LOST → REACQUIRING`.
- **Synthetic Fusion & Replay (`[D5]`):** Visited all `8/8` states, `latencyP50 = 15.0 ms`, `p95 = 55.0 ms`, gated `1` dropout, `1` outlier, `1` duplicate, and `1` obsolete session; replaying `11` recorded frames via [`sessionRecorder.ts`](file:///home/antigravity/sgeoffreycctang/sonobody/src/tracking/sessionRecorder.ts) produced **bitwise-identical (`true`)** output.

---

## 4. Hardware Validation Status (`D6`)

| Metric | Initial Proposed Target | Stretch Target | Synthetic Test Result (`tracking_suite.test.mjs`) | Physical Hardware Bench Result |
| :--- | :---: | :---: | :---: | :--- |
| Static contact-point RMS jitter | `≤ 1.0 mm` | `≤ 0.5 mm` | Measured in replay/filter tests (`<0.2 mm`) | `NOT TESTED — HARDWARE VALIDATION PENDING` |
| Tracked translation RMS error | `≤ 3.0 mm` | `≤ 1.5 mm` | `0.18–0.45 mm` (Kabsch fit), `0.000 mm` (calibrated D2) | `NOT TESTED — HARDWARE VALIDATION PENDING` |
| Orientation RMS error | `≤ 3.0°` | `≤ 1.5°` | `0.00°` (calibrated D2 branch) | `NOT TESTED — HARDWARE VALIDATION PENDING` |
| Pivot contact-point RMS error | `≤ 3.0 mm` | `≤ 1.0 mm` | `0.203 mm` train / `0.176 mm` held-out (`D3`) | `NOT TESTED — HARDWARE VALIDATION PENDING` |
| Motion-to-display latency (p95) | `≤ 100 ms` | `≤ 60 ms` | `55.0 ms` fusion pipeline (`D5`, synthetic) | `NOT TESTED — HARDWARE VALIDATION PENDING` |

*Targets in Section D6 are engineering goals; physical optical/XR/IMU hardware validation across real mobile devices and optical ground-truth fixtures remains required.*
