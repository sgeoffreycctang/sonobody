# BRIEF — `v6.1.0` Webcam & 6-DoF Lateral Tracking Overhaul (`L1–L6`, `A1–A3`, `A5`)

Status: **IMPLEMENTED & SYNTHETIC-VERIFIED ON `main` (2026-12-26; physical hardware bench validation pending)**  
Governing rules: `AGENTS.md` §4, `PROJECT_LOG.md` §§1–2, `docs/TRACKING_CALIBRATION.md`.  
Target baseline: Adult male `v6.0.0` (`main` @ `01452f1`, `3,061` meshes, `7` regional pods + `body_shell`, `R01` frozen).  
Honest-disclosure status: All targets and unit tests in this brief validate **synthetic/software logic only**. Physical smartphone WebXR VIO, ArUco rig, and optical-bench mm accuracy remain **`NOT TESTED — HARDWARE VALIDATION PENDING`**.

---

## 1. Root-Cause Inventory (`10` Items: `L1–L6`, `A1–A3`, `A5`)

| ID | Subsystem | Symptom | Root Cause & Exact Fix / Threshold |
| :--- | :--- | :--- | :--- |
| **L1** | WebXR VIO lifecycle & coasting | Lateral close-skin scans abort `S7_READY`, drop XR on brief `emulatedPosition`, or lose XR on a non-XR keepalive. | Track `xrSessionLive` + `xrEmulatedSinceMs`. On `hasPose && emulated`, set `trackingState = 'limited'` and keep `xrActive = true` + `S7_READY`/`S6_CAL` for a **`4,500 ms`** close-skin coasting grace (holding `lastTrackedCamPos` while updating 60 Hz `qCam` + lever arm `latestQCam`). Keep `hasPose === false` loss timeout at **`1,000 ms`** (`XR_TRACKING_LOST`), and allow automatic recovery to `S7_READY`/`S6_CAL` when `xrSessionLive && hasPose && !emulated` resumes. Hold `xrActive = true` across non-XR keepalives for **`1,500 ms`** (`lastXrPacketMs`) unless onboarding explicitly reports `xrActive === false`. Extend Showcase Touch Gimbal `padAzimuthDeg` up to `±95°`. |
| **L2** | Whole-body lateral unwrapping | Non-head regions clamp near the anterior midline instead of wrapping smoothly across `0° → 45° → 75° → 95°` flanks. | Introduce `unwrapRegionalLateralProjection` across all 7 regions with `WHOLE_BODY` sign convention (`right`: `X < 0`, `left`: `X > 0`, `sign = side === 'left' ? -1 : 1`, `coreX = sign * coreXRightM`). Camera azimuth `thetaCam = asin(clamp(xFromCoreM / rLatM, -0.98, 0.98)) + phiRad` (`Math.PI - asin(u) + phiRad` for posterior-primary `spine_pain`). Fuse with `imuAzimuthRad` using smoothstep weight `wImu: 0.25 → 0.85` over `drive = max(|xFromCoreM / rLatM|, |relImu|) ∈ [0.20, 0.60]`. Clamp `relThetaRad ∈ [-2.35, +2.35] rad` (`±135°`), compute `surfaceTarget = [coreX + rLat·sin(θ), yModelM, coreZ + rAp·cos(θ)]` and `outDir = normalize([sin(θ)/rLat, 0, cos(θ)/rAp])`. Shoot a 5-ray inward fan (`θ`, `θ ± 0.26 rad`, `y ± 0.02 m`) from `core + outDir · (max(rLat, rAp) + 0.24)` with analytical fallback. |
| **L3** | Hand workspace gate & edge carry-over | Valid scanning hands rejected on upper `thorax_abd`, `upper_limb`, distal `lower_limb`, and wide `hip` flanks; ArUco carry-over drops out at `2.5 s`. | Replace 2-branch `activeHipAnchorPx` gate with 7-region `isHandCandidateInRegionWorkspace` (head/neck, thorax/abd, spine, hip, `lower_limb` hip–knee–ankle polyline `≤ 0.38 m` + hip fallback `[-0.95, +0.15] m`, `upper_limb` shoulder–elbow–wrist polyline `≤ 0.38 m` + shoulder fallback) for both BlazePose hand and 21-pt `HandLandmarker`. Enable `suppressEdgeExtrapolation` across all 7 regions. Extend `lastValidProbePx` hold from **`750 ms` → `2,200 ms`** when live IMU is present. Extend `ImuArucoCarryOver(2500, 30000)` to **`30,000 ms`** when `handAnchorPx` is non-null, pass `selfieMirror: this.flipLR` in `carryTip({ qNow, handAnchorPx, nowMs, maxHoldMs?, selfieMirror? })` for ENU screen-plane mapping `(selfieMirror ? -v.x : v.x, -v.z)`, and expose `getLastCarryConfidence()`. |
| **L4** | IMU beam azimuth & spin coupling | Sweep snaps back to anterior `0°` past `55°` yaw; rolling phone around probe beam leaks into azimuth. | Remove `if (Math.abs(dYaw) > 55) this.bodyBeamRefYaw = raw.yaw`. Export `computeDecoupledImuBeamAzimuthRad(qTare, qCurrent)` from `src/tracking/xrTracker.ts` (re-exported by `src/phoneProbe.ts`) using relative rotation `qRel = qTare⁻¹ · qCurrent` (normalized): phone beam axis `[0, -1, 0]` / screen normal `[0, 0, 1]` maps to anterior-to-posterior `[0, 0, -1]` (`azimuthRad = 0`) at tare, swinging monotonically across `0° → 65° → 95° → 120°` while pure `90°` in-plane spin around the beam changes azimuth `< 2°`. |
| **L5** | Oblique & mirrored ArUco tracking | Steep `55°–80°` lateral markers fail detection, mirror cameras invert bit grids, and `edge_on` floor suppresses grazing quads. | Relax `src/aruco.ts` thresholds: contour bbox min `7 → 5 px`, bbox aspect `6.5 → 10.5`, `area2` `96 → 60`, quad `minSide` `6.5 → 4.8`, quad aspect `5.8 → 9.5`, quad `area` `48 → 30`, Otsu contrast `13 → 9`, dark border `aspect > 2.4 ? 15 : 17`. Add `±2 px` finite-guarded subpixel gradient-orthogonality corner refinement. Add `DetectMarkersOptions { maxPasses?: number; allowMirrored?: boolean }` (strictly `false`/no-op by default) to test horizontally mirrored `4×4` grids with corner winding reversal, unmirroring `vw - corner.x` before PnP. Export `estimateObliqueMarkerTip3D` (planar PnP + dual-branch disambiguated via `imuQuat`, bottom-edge tip offset `0.18 × markerSizeM`, grazing covariance inflation). Update `assessMarkerEdgeQuality`: smooth linear confidence ramp `0.14 → 0.48` and lower `'edge_on'` cut `0.35 → 0.21` (keeping `55°–77.5°` usable as `'single'` while `lateral_fusion.test.mjs` `ratio = 0.20` stays `'edge_on' < 0.35`). Tighten hand-ROI reacquisition (`maxPasses: 2 / 65 ms`) and full-frame (`maxPasses: 2 / 240 ms`). |
| **L6** | Midline pod origins & Cam-XR fight | Post-`v5.1` midline pods (`X = 0`) place radial rays between legs or contralaterally; lateral ArUco fights WebXR VIO. | Export `REGION_MIDLINE_POD_WORLD_OFFSETS` (matching `src/regions.ts` with `x = 0`) and `REGION_ANATOMICAL_CORE_X_RIGHT` (`bodyRegistration.ts`). Export `computeRegionalXrCore` (`src/tracking/xrTracker.ts`, re-exported by `src/phoneProbe.ts`): `lower_limb.x = -sign·0.088`, `thorax_abd.x = -sign·0.055`, `hip.x = -sign·0.085`, `neck_bp.x = -sign·clamp(|tipModel.x|·0.55, 0.015, 0.155)`, `upper_limb.x = -sign·0.235`, `head_face.x = 0`, `spine_pain.x = 0`. Start radial ray at `max(0.38, |tipModel - core| + 0.12)` with 5-ray fan (`radial`, `beamRayModel`, `±18°`, `±0.03 m` Y) and regional cylinder + tangential hold fallback. Gate `xrWebcamFiducialOffsetModel` updates to frontal dual-marker high-confidence ArUco (`markers.length ≥ 2`, `|outNormal.x| < 0.55`, confidence `≥ 0.72`) with `0.92×` lateral decay. Wrap desk/optical horizontal motion cylindrically via `computeWrappedOpticalRay`. |
| **A1** | `NaN` clock offset & epoch mismatch | Passing `sessionId` string into `driftMsPerSec` produces `NaN`; mixing `Date.now()` with `performance.now()` produces `~ -1.79×10¹² ms` offsets. | Fix `setClockOffset(source, rtt.offsetMs, 0, refMs, raw.sessionId)` call order and guard `sensorFusion.ts` with finite checks on `offsetMs`, `driftMsPerSec`, and `refRemoteMs`. Pair `pingSentMs`/`pongHostEpochMs` (`Date.now()`) and `pingPerfMs`/`pongEchoPerfMs` (`performance.now()`) with safe legacy `ping` fallback and `|tEcho - tSend| < 1e9` guard. |
| **A2** | Strict monotonic sequence drop | Multi-transport jitter (BroadcastChannel/WebRTC/SSE) drops valid out-of-order packets (`seq 3 → seq 2`). | Keep `SequenceDeduplicator(windowSize = 1)` default for strict backward compatibility (`companion_security.test.mjs`). Instantiate `new SequenceDeduplicator(32)` in `src/phoneProbe.ts` using a bounded sliding window `[highest - windowSize + 1, highest]` backed by `Set<number>` (still rejecting `seq ≤ 0`, non-finite, duplicates, wrong `activeSessionId`, and `seq ≤ highest - windowSize`). |
| **A3** | Posture-dependent 2-tap triad | Supine vs upright scans swap cranial/anterior axes (`90°`) or blow up upright vertical-chord azimuth (`1/sin θ`). | Export `computePostureInvariantXrToModel(p1Model, p2Model, pTap1Xr, pTap2Xr, antHintXr, region, side)` (`src/tracking/xrTracker.ts`, re-exported by `src/phoneProbe.ts`) using canonical normalized `nTapModel(region, side)` (`spine_pain: [0,0,-1]`, `head_face: [-sign·0.42, 0.05, 0.90]`, `neck_bp: [-sign·0.22, 0.16, 0.96]`, `thorax_abd: [-sign·0.12, 0, 0.99]`, `hip: [-sign·0.15, 0, 0.99]`, `lower_limb: [+sign·0.30, 0, 0.95]`, `upper_limb: [-sign·0.35, 0, 0.94]`). Gate `antHintXr` by `|antHintXr × e1x| ≥ 0.28` (`e2m = orth(nTapModel, e1m)`, `e2x = orth(antHintXr, e1x)`; fallback threshold `1e-4 → 0.25`). Apply anisotropic scaling `axialScale = clamp(distModel / distXr, 0.72, 1.38)` along `e1m` and `transverseScale = clamp(√axialScale, 0.88, 1.14)` perpendicular to `e1m`. |
| **A5** | Non-isotropic intrinsics & budget latch | `1280×720` streams use stale `640×480` intrinsics; worker squashes `16:9` frames to square canvas; vision governor latches `degraded: true`. | Add `syncCameraIntrinsicsToFrame(vw, vh)` (`cx = 640, cy = 360, fx = 1177.6` uncalibrated `1280×720`, or `transformIntrinsicsForCropResize` when calibrated). Export `computeWorkerCanvasDims(srcW, srcH, targetW = 384)` → `384×216` (`16:9`), `384×288` (`4:3`) to keep `1:1` isotropic pixels. Add `warmupRemaining = 8` in worker runtime loop (preserving backward compatibility when `frameCount === undefined` in `updateVisionBudget`). Add hysteresis recovery: `totalMs ≤ 0.72 × budgetMs` (`32.4 ms` at `45 ms` budget) for `8` consecutive frames resets `degraded: false`. |

---

## 2. Regional Cross-Section & Core Reference Table

| Region ID | `podWorldOffset` (`src/regions.ts`, `X = 0`) | `REGION_ANATOMICAL_CORE_X_RIGHT` (`bodyRegistration.ts`) | `computeRegionalXrCore` Right (`phoneProbe.ts`) | Default `(rLatM, rApM)` | Primary Axis |
| :--- | :---: | :---: | :---: | :---: | :--- |
| `head_face` | `[0, 0.565, 0.000]` | `0` | `0` | `(0.078, 0.095)` | Anterior |
| `neck_bp` | `[0, 0.410, -0.005]` | `-0.055` | `-clamp(\|x\|·0.55, 0.015, 0.155)` | `(0.068, 0.065)` | Anterior |
| `thorax_abd` | `[0, 0.150, 0.020]` | `-0.065` | `-0.055` | `(0.165, 0.118)` | Anterior |
| `spine_pain` | `[0, -0.040, -0.040]` | `0` | `0` | `(0.155, 0.110)` | **Posterior (`π`)** |
| `hip` | `[0, -0.135, -0.002]` | `-0.088` | `-0.085` | `(0.178, 0.115)` | Anterior |
| `lower_limb` | `[0, -0.620, -0.025]` | `-0.088` | `-0.088` | `(0.082, 0.082)` | Anterior |
| `upper_limb` | `[0, -0.040, -0.025]` | `-0.235` | `-0.235` | `(0.052, 0.052)` | Anterior |

---

## 3. Disjoint Swarm Module Ownership

| Worker | Owned Files (Exclusive) | Root Causes |
| :--- | :--- | :--- |
| `vision-aruco` | `src/poseWorker.ts`, `src/aruco.ts`, `src/tracking/markerTracker.ts`, `src/tracking/lateralFusion.ts` | `A5`, `L5`, `L3` (carry-over) |
| `body-surface` | `src/tracking/headProjection.ts`, `src/tracking/bodyRegistration.ts`, `src/bodyScan.ts` | `L2`, `L3` (hand gate & edge extrap) |
| `xr-companion` | `src/companion/onboarding.ts`, `src/companion/protocol.ts`, `src/tracking/xrTracker.ts`, `src/tracking/sensorFusion.ts`, `src/phoneProbe.ts`, `scripts/build_phone_companion.py`, `public/sonobody_phone_probe.html` | `L1`, `L4`, `L6`, `A1`, `A2`, `A3` |
| `tracking-tests` | `tests/tracking/lateral_and_6dof_v61.test.mjs`, `docs/TRACKING_CALIBRATION.md`, `docs/briefs/BRIEF_TRACKING_V61_LATERAL_6DOF.md` | Unit verification & honest docs |

---

## 4. Non-Regression Invariants (`AGENTS.md` §4)

1. **Honest capability labels:** WebXR `local` sessions remain labeled **`WebXR VIO 6-DoF`**. `depthSensing` stays **`"unavailable"`** unless a genuine `XRDepthInformation` frame is received. Never label VIO as `"ToF"`. Never fabricate clinical or real-device mm accuracy.
2. **User gestures:** Camera, `DeviceOrientationEvent.requestPermission()`, and WebXR never auto-start without an explicit user tap.
3. **Licensing (`0` `CC-BY-NC`):** No Z-Anatomy `Kidney*`, `Renal pelvis*`, or `Inner Ear` assets; preserve clean-room VH renal + Apache-2.0 MediaPipe attributions.
4. **Core baselines:** Preserve `R01` frozen FNV-1a tissue tables (`mean_abs_diff = 0.0`), `0` non-skin mesh topology defects, `7/7` seams, `38` bilateral presets (`76/76`), `0.0` B-mode emphasis leak, and `33`-file offline SW + MediaPipe parity.
5. **Backward test compatibility:** Keep `REGION_POD_OFFSETS_RIGHT`, `SequenceDeduplicator()` default `windowSize = 1`, `ImuArucoCarryOver.carryTip` omitted-`opts` path, `updateVisionBudget` omitted-`frameCount` path, and `hasPose === false` `1,000 ms` timeout compatible with existing suites.

---

## 5. Verification Gates

- `npm run build:companion` — regenerates `public/sonobody_phone_probe.html` cleanly with zero `"ToF"` mislabels.
- `node --experimental-strip-types --test tests/tracking/lateral_and_6dof_v61.test.mjs` — verifies `L1–L6`, `A1–A3`, `A5`.
- Existing tracking/security regression suites:
  - `tests/tracking/lateral_fusion.test.mjs`
  - `tests/tracking/face_hand_landmarks.test.mjs`
  - `tests/tracking/head_projection.test.mjs`
  - `tests/tracking/phone_onboarding.test.mjs`
  - `tests/tracking/tracking_suite.test.mjs`
  - `tests/performance/companion_security.test.mjs`
- Hardware bench sign-off remains **PENDING** (`docs/TRACKING_CALIBRATION.md` §4–§5): Android Chrome ARCore WebXR VIO lateral sweeps, iOS Safari Showcase IMU azimuth sweeps, `1280×720` mirrored webcam oblique ArUco bench rig, and optical pivot-fixture RMS trials.
