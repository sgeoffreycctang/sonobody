# SonoBody v5.4.0 — Phone Companion Forced Onboarding & Protocol v2 Architecture

> [!NOTE]
> SonoBody v5.4.0 prioritises **Showcase IMU + Webcam Fusion Mode** as the cross-platform baseline (iOS Safari + Android) while retaining optional **Android Chrome Local 6-DoF ARCore (WebXR VIO)** with 2-point anatomical calibration. True WebXR hardware depth-sensing on full native iOS LiDAR/TrueDepth apps is deferred; browser WebXR sessions without the WebXR Depth Sensing API report `depthSensing: "unavailable"` honestly and never label visual-inertial odometry as `"6-DoF ToF"`.

---

## 1. Forced Onboarding Finite-State Machine (`S0_CHECK` → `S7_READY`)

Implemented deterministically in [`PhoneOnboardingMachine`](file:///home/antigravity/sgeoffreycctang/sonobody/src/companion/onboarding.ts), bundled directly into [`sonobody_phone_probe.html`](file:///home/antigravity/sgeoffreycctang/sonobody/public/sonobody_phone_probe.html), and mirrored live onto the desktop Smart Probe `#ppOnboardCard` panel inside [`HostPhoneTracker`](file:///home/antigravity/sgeoffreycctang/sonobody/src/phoneProbe.ts). The probe control deck (`#ctrlDeck`) stays inert behind `#onboardWizard` (`is-onboarding`) until `step === 'S7_READY'`, and the desktop host gates live uncalibrated XR/orientation pose application until the companion reaches `S7_READY`.

```mermaid
stateDiagram-v2
    [*] --> S0_CHECK: Open Companion
    S0_CHECK --> S1_LINK: HTTPS & APIs ok, no room
    S0_CHECK --> S2_LINKED: HTTPS ok, URL room present
    S1_LINK --> S2_LINKED: QR scan / manual 4-char room
    S2_LINKED --> S3_MOTION: hello_ack / host_heartbeat
    S3_MOTION --> S4_TARE: 60 Hz IMU sample stream live
    S4_TARE --> S5_XR: Hold still 1.5s & capture Tare
    S4_TARE --> S7_READY: Showcase recalibration Tare complete

    S5_XR --> S7_READY: Explicit Showcase IMU+Webcam confirm
    S5_XR --> S6_CAL: Android Chrome WebXR started

    S6_CAL --> S7_READY: 2-pt span within region bounds
    S6_CAL --> S5_XR: XR tracking lost or visibilitychange hidden

    S7_READY --> S2_LINKED: LINK_LOST > 2.5s
    S7_READY --> S3_MOTION: IMU_STALL > 1.2s
    S7_READY --> S4_TARE: Showcase region change recalibrate_required
    S7_READY --> S6_CAL: WebXR region change recalibrate_required
    S7_READY --> S5_XR: XR_TRACKING_LOST or visibilitychange hidden
```

---

## 2. Tracking Modes: Showcase Baseline vs Optional Android WebXR

| Aspect | **Showcase IMU + Webcam Fusion Mode (Default / Cross-Platform)** | **Optional Android Chrome Local 6-DoF ARCore (WebXR VIO)** |
| :--- | :--- | :--- |
| **Target Platforms** | **iOS Safari (`no_webxr_ios`)** & Android / desktop browsers without WebXR (`no_webxr_unsupported` / `manual_showcase`) | ARCore-capable **Android Chrome** (`immersive-ar` WebXR) |
| **Orientation / Motion** | `RelativeOrientationSensor` (60 Hz preferred) with `DeviceOrientationEvent` fallback + `DeviceMotionEvent` stillness magnitude `ω` (`< 0.08 rad/s` for `1.5 s` required before Tare) | WebXR `local` reference space 6-DoF camera rig transformed to probe bottom contact tip (`[0.012, -0.118, 0.004] m`), also feeding `recordImuTelemetry` to satisfy the `IMU_STALL` guard |
| **Spatial Registration** | Desktop MediaPipe **Face Landmarker** (curvilinear facial ellipsoid + zeroed `-15 mm` bias + IPD scale) + **Hand Landmarker** (`handIndexTip` + `palmNormal`) + **Dual 35 mm ArUco** fusion with lateral-face IMU carry-over | Same desktop MediaPipe/ArUco context **plus** 2-point anatomical contact calibration (`Tap 1` → `Tap 2`) validated against [`REGION_CAL_DISTANCE_BOUNDS`](file:///home/antigravity/sgeoffreycctang/sonobody/src/tracking/lateralFusion.ts) |
| **Probe Pressure** | Touch compression slider (`#pressureSlider`, `pressMm` `2–25 mm`, default `6 mm`) synced directly to desktop `Pose.press` | Touch compression slider (`pressMm` `2–25 mm`) or auto-press contact depth |
| **Desktop / Phone Telemetry** | Shows mini attitude horizon pill (`#scHorizonBall`), IMU `Hz` badge (`#scHzBadge`), stillness bar, and Showcase badge (`degraded: ["no_webxr_ios"]` / `"showcase_imu_webcam"`) | Shows honest depth capability (`#ppDepthCapBadge`: `"Phone Depth: unavailable (WebXR VIO pose only)"` unless `XRDepthInformation` is genuinely present) |

---

## 3. Protocol v2 Schema & v1 Compatibility

Protocol v2 (`ONBOARDING_PROTOCOL_VERSION = 2` alongside v4 pose packets in [`protocol.ts`](file:///home/antigravity/sgeoffreycctang/sonobody/src/companion/protocol.ts)) runs identically over **BroadcastChannel** (same-origin tabs), **WebRTC / PeerJS**, and **LAN HTTPS relay**:

| Direction | `type` | Version | Key Fields & Behaviour |
| :--- | :--- | :---: | :--- |
| Phone → Desktop | `hello` | `v: 2` | `room`, `sessionId`, `seq`, `capabilities: { hasImu, hasWebXr, hasDepthApi, depthSensing, poseMethod, leverArmM }` |
| Desktop → Phone | `hello_ack` | `v: 2` | `room`, `hostVersion: '5.4.0'`, `region`, `side`, `t`; advances `S2_LINKED → S3_MOTION` and clears `HOST_NO_ACK`/`LINK_LOST` |
| Desktop → Phone | `host_heartbeat` | `v: 2` | Emitted every `400 ms` watchdog tick (rate-limited `>= 900 ms`) and piggybacked on `onboarding_state` / IMU packets; restores `hostAcked` if recovering from transient `LINK_LOST` |
| Phone → Desktop | `onboarding_state` | `v: 2` | Emitted every `1 Hz` + on transitions: `step`, `linked`, `imuLive`, `imuHz`, `tared`, `xrSupported`, `xrActive`, `trackingState`, `depth: { available, source }`, `calStep`, `calValid`, `calDistanceM`, `showcaseMode`, `degraded[]`, `errors[]`, `region`, `side` |
| Phone → Desktop | `pose` | `v: 4` | Includes quaternion `q`, `xr`, `tareSeq`, `freeze`, and `pressMm` (`2–25 mm` clamped to `Pose.press`) |
| Desktop → Phone | `recalibrate_required` | `v: 2` | Sent on anatomical `region` or `side` switch via [`setRegionContext()`](file:///home/antigravity/sgeoffreycctang/sonobody/src/phoneProbe.ts); sets `xrRecalPending = true` on desktop and reverts phone (`S6_CAL` in XR or `S4_TARE` in Showcase) |
| Bidirectional | `ping` / `pong` | `v: 2/4` | RTT & clock-offset synchronization via `estimateClockOffsetFromRtt()` |

- **Legacy v1 compatibility:** Packets missing `type: 'onboarding_state'` (legacy `v: 1` `hello` / `pose`) are parsed with `legacyOutdated: true` so desktop surfaces a warning badge (`OUTDATED COMPANION`) without crashing older clients.

---

## 4. Watchdogs & Per-Region 2-Point Calibration Bounds

### Watchdog Thresholds
- `HOST_NO_ACK`: `> 3.0 s` in `S2_LINKED` without `hello_ack`
- `MOTION_BLOCKED`: `> 1.5 s` in `S3_MOTION` with zero IMU samples
- `LINK_LOST`: `> 2.5 s` without host heartbeat on companion (`250 ms` tick) / `> 2.3 s` stale telemetry on desktop (`400 ms` `linkWatchdogTimer`)
- `IMU_STALL`: `> 1.2 s` without IMU/XR pose updates while past `S3_MOTION`
- `XR_TRACKING_LOST`: `> 1.0 s` missing viewer pose or `emulatedPosition === true`, or immediate pause on `visibilitychange` (`document.hidden`)

### Per-Region 2-Point Calibration Bounds ([`REGION_CAL_DISTANCE_BOUNDS`](file:///home/antigravity/sgeoffreycctang/sonobody/src/tracking/lateralFusion.ts))

| Region | Landmarks (`Tap 1` → `Tap 2`) | Min Span (`cm`) | Max Span (`cm`) | Model Span (`cm`) |
| :--- | :--- | :---: | :---: | :---: |
| `head_face` | Nasion → Menton | `6` | `17` | `14.15` |
| `neck_bp` | Sternal Notch → Acromion | `9` | `30` | `18.47` |
| `hip` | ASIS → Pubic Symphysis | `7` | `28` | `16.08` |
| `thorax_abd` | Xiphoid → Iliac Crest | `14` | `48` | `31.30` |
| `spine_pain` | C7 Spinous → PSIS / Iliac Crest | `5` | `22` | `10.89` |
| `lower_limb` | Patella Apex → Medial Malleolus | `18` | `55` | `36.56` |
| `upper_limb` | Lateral Epicondyle → Radial Styloid | `12` | `42` | `26.03` |
