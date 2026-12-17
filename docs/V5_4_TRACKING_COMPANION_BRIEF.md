# SonoBody v5.4.0 — Tracking & Phone Companion Review + Implementation Brief for Gemini Neon

**Repo:** `/home/antigravity/sgeoffreycctang/sonobody` (origin `https://github.com/sgeoffreycctang/sonobody.git`)
**Baseline:** `main` = `38444ae` (tag `v5.3.0`), `gh-pages` = `1a4bbe4`
**Target:** v5.4.0 — "Tracking fidelity + forced phone onboarding"

---

## 0. Copy-paste prompt for Gemini Neon

> You are implementing SonoBody v5.4.0 in `/home/antigravity/sgeoffreycctang/sonobody`. Read this whole document first. Do the work in the phase order below (A → F). After each phase: run the phase's tests, commit with a clear message, and push to `origin main` (no force-push, ever). Do not move to the next phase until the current phase's acceptance criteria pass. Never call WebXR VIO tracking "ToF" or "depth". Never invent validation numbers — report only what you actually measured. Real-device testing (Android Chrome + ARCore, iOS Safari) must be reported as **pending** unless a human has actually done it. Keep every existing education-only disclaimer and the clean-room kidney licensing policy.

---

## 1. Review — what is wrong today (v5.3.0)

### 1.1 Probe position is wrong when the phone is on the side of the face

Seen in the user's screenshots: the probe is held over the side of the face (TMJ/parotid) but the simulator puts it on the front of the maxilla (ION preset), or too far back (occipital/parotid on the GON preset).

| # | Root cause | Location | Effect |
|---|---|---|---|
| R1 | **Projection ignores head shape.** The head_face branch fires a ray in `outDir = (s·sinP·0.92, 0.04, cosP)`, which depends only on **torso yaw** `P`. Position is computed as if the face were flat. | [bodyScan.ts L2043-2062](file:///home/antigravity/sgeoffreycctang/sonobody/src/bodyScan.ts#L2043-L2062) | At the side of the face the ray only grazes the curved head, or misses it. The radial fallback then snaps to the front of the cheek. |
| R2 | **Permanent 15 mm lateral offset.** head_face `podWorldOffset.x = 0`, so the code falls back to `REGION_LATERAL_CENTER_X.head_face = -0.015`. | [bodyScan.ts L478](file:///home/antigravity/sgeoffreycctang/sonobody/src/bodyScan.ts#L478), [L2054](file:///home/antigravity/sgeoffreycctang/sonobody/src/bodyScan.ts#L2054) | Every head position is shifted 15 mm sideways. The `rawLocalX` clamp (±0.10 m) can also push the point past the edge of the head (tragus half-width ≈ 78 mm). |
| R3 | **"Hand+Cam Only" fallback guesses the tip.** When the ArUco marker turns edge-on (normal at the side of the face), the tip is extrapolated from the wrist and index finger (`gx+(gx-wx)*0.72 + (ix-px)*0.45 + medTilt`). A stale `learnedHandOffset` is reused. With only one marker visible, the tip is extrapolated by `downX*2.02`. | [bodyScan.ts ~L1855-1964](file:///home/antigravity/sgeoffreycctang/sonobody/src/bodyScan.ts#L1855-L1964) | The tip jumps by several centimetres. The offset learned with the probe on the front of the face is applied to a side-of-face grip. |
| R4 | **Phone sensors not linked.** The desktop showed `STATE: UNINITIALISED`. With no IMU or 6-DoF, scale comes from a synthesised torso (`SYNTH✓`). | [bodyScan.ts ~L1640-1651](file:///home/antigravity/sgeoffreycctang/sonobody/src/bodyScan.ts#L1640-L1651) | Only one 2-D webcam view, so there is no depth information along the side of the face. |
| R5 | **Mirrored overlay bug.** `templePt.x = headPt.x ± 16` is applied **after** `mapPt()` has already mirrored the point. | [bodyScan.ts L2383-2399](file:///home/antigravity/sgeoffreycctang/sonobody/src/bodyScan.ts#L2383-L2399) | The R.TMJ/Zyg dot is drawn on the wrong side in "Facing Me (Mirror)" mode. |
| R6 | **Two different anchors for the head.** One XR calibration path anchors head_face to `sternalNotchPx`; the live path uses `skeleton.head`. | [phoneProbe.ts L2905-2910](file:///home/antigravity/sgeoffreycctang/sonobody/src/phoneProbe.ts#L2905-L2910) vs [L3301-3305](file:///home/antigravity/sgeoffreycctang/sonobody/src/phoneProbe.ts#L3301-L3305) | Hybrid webcam + XR drift correction moves the head by the neck offset. |

### 1.2 Webcam landmark recognition is basic
- The head skeleton is **just the nose** ([bodyScan.ts ~L1690-1696](file:///home/antigravity/sgeoffreycctang/sonobody/src/bodyScan.ts#L1690-L1696)). Ear and eye landmarks are parsed but used only for scale. There is no head yaw, pitch or roll.
- There is no face mesh and no head pose, so head turning is read as the probe moving.
- The probe tip is found from the ArUco marker, or from hand heuristics based on Pose wrist and index points. There is no 21-point hand model and no fingertip contact estimate.
- Confidence gating is coarse. The UI does not show *why* it fell back.

### 1.3 Phone companion barely uses the phone
- **No hardware ToF is used.** WebXR `immersive-ar` is requested with `requiredFeatures:["local"]` (ARCore visual-inertial odometry, i.e. VIO, 6-DoF only). `depthSensing` is hard-coded to `"unavailable"` ([build_phone_companion.py L933](file:///home/antigravity/sgeoffreycctang/sonobody/scripts/build_phone_companion.py#L933), [L1238](file:///home/antigravity/sgeoffreycctang/sonobody/scripts/build_phone_companion.py#L1238)).
- **Every step is optional and manual.** QR scan, Tare, gyro and 6-DoF AR are separate buttons on one deck. Nothing forces the order and nothing blocks scanning when steps are missing.
- **The camera permission prompt only appears on a tap** (`📷 Scan Laptop QR` or `🚀 6-DoF AR`). Browsers require a user gesture, so it can never appear "on open". The flow has to *guide* the user to each tap.
- **6-DoF does not start after linking.** This is partly the gesture rule and partly that nothing is wired to do it.
- **Two-point calibration fails silently.** The desktop `handleXr6Dof` returns early until both Tap1 and Tap2 are set ([phoneProbe.ts L2828+](file:///home/antigravity/sgeoffreycctang/sonobody/src/phoneProbe.ts#L2828)). The phone then sits on "Local 6-DoF ARCore (depthSensing: unavailable)" with no clear next action.
- **The desktop does not know the phone's onboarding state.** It shows `STATE: UNINITIALISED` with no instructions.

### 1.4 Platform limits (document these; do not try to work around them)
| Platform | What is possible |
|---|---|
| Android Chrome + ARCore | WebXR `immersive-ar` 6-DoF (VIO). Optional `depth-sensing` (ARCore Depth API: depth-from-motion, plus hardware ToF on the few devices that have it). Can be unavailable on any given device. |
| iOS Safari / any iOS browser | **No WebXR.** IMU only (`DeviceOrientationEvent.requestPermission()` needs a tap). No 6-DoF, no depth. Must be clearly labelled "IMU-only (degraded)". |
| Any browser | Camera, motion and XR all need **HTTPS + a user gesture**. A phone's rear camera held against the cheek can lose VIO tracking (camera blocked or textureless). |

---

## 2. Target behaviour (definition of done)

1. With the probe on the side of the face (TMJ, parotid, masseter, zygoma) and the phone linked and calibrated, the simulated contact point is on the **lateral** surface of the head. The surface normal there must be within 25° of the opposite of the beam direction.
2. No hidden 15 mm offset. The head midline lines up with the nose and face-mesh midline.
3. Turning the head does **not** move the probe on the model when the probe has not moved relative to the head.
4. The overlay labels (TMJ/Zyg, Head) are drawn on the correct side in both mount modes.
5. When the phone opens, a **forced wizard** runs: Secure context/capability check → Scan laptop QR → Link confirmed → Motion permission + Tare → Enable 6-DoF AR (+ depth if available) → Two-point calibration → Ready. The phone shows any missing or lost step immediately, and the desktop panel mirrors it.
6. Labels are honest everywhere: "6-DoF (WebXR VIO)", "Depth: ARCore depth (cpu-optimized)" only when a depth frame has actually been received, and "IMU-only" on iOS.

---

## 3. Phases

> Do the phases in order. Each phase ends with: tests green → commit → `git push origin main`.

### Phase A — Head projection fixes (`src/bodyScan.ts`, `src/phoneProbe.ts`)

**A1. Remove the 15 mm bias**
- Set `REGION_LATERAL_CENTER_X.head_face = 0` ([L478-486](file:///home/antigravity/sgeoffreycctang/sonobody/src/bodyScan.ts#L478-L486)). Keep the other regions as they are.
- Check every reader of this value (L500, L678, L2054). The head midline must come from the nose / face-mesh midline, not from a constant.
- Check that `REGION_POD_OFFSETS_RIGHT.head_face` in [bodyRegistration.ts](file:///home/antigravity/sgeoffreycctang/sonobody/src/tracking/bodyRegistration.ts) (`[-0.015,0.565,0]`) does not add the bias back in. Make it consistent, or write down why it is different.

**A2. Head-surface wrap projection** (replaces L2043-2062)
1. Build a head frame from the landmarks: centre `C` = midpoint of the two ears (Pose 7/8), or the face-mesh centre once Phase C is done. Head yaw ψ comes from the ear–nose geometry or the face-mesh transform (Phase C), **not** torso yaw.
2. Head model: an ellipsoid fitted to the anatomy skin mesh bounds of the head pod (half-widths ≈ 0.078 m lateral, 0.095 m AP, 0.115 m vertical). Compute these from `skin` geometry at load time; do not hard-code them.
3. Convert the probe tip's 2-D offset from `C` (in head-frame metres, after removing head yaw) to an **azimuth θ** around the ellipsoid. Do not use a flat x offset. Lateral offsets near the ellipse edge should map to θ → ±90° (lateral surface). Use `θ = asin(clamp(sMed / a_lat, -1, 1))`, then blend toward the phone's beam azimuth when IMU or 6-DoF is live (Phase B).
4. Surface point `P = C + R(θ, φ)` on the ellipsoid. Cast the ray **from outside along the radial direction (C → P), inward**, against the real skin mesh. The final contact is the mesh hit; its normal becomes `outDir`.
5. Fallback when there is no hit: radial ray from the head core outwards at angle θ. Never snap to the anterior cheek.
6. Clamp θ to ±110° and φ to the face/scalp limits. Do not use a fixed ±0.10 m on x.

**A3. Overlay mirror fix** ([L2383-2399](file:///home/antigravity/sgeoffreycctang/sonobody/src/bodyScan.ts#L2383-L2399))
- Compute the temple/TMJ point in **raw camera pixel coordinates** from the real ear landmark on the active side (or face-mesh tragion once Phase C is done), *then* pass it through `mapPt()`. Remove the `±16 px` constant.

**A4. One head anchor**
- [phoneProbe.ts L2905-2910](file:///home/antigravity/sgeoffreycctang/sonobody/src/phoneProbe.ts#L2905-L2910): for head_face use `skeleton.head` (or the face-mesh centre), the same as L3301-3305. Put the choice in one helper, e.g. `regionAnchorPx(est)`, and call it from both places.

**A-tests** (new file `tests/unit/head_projection.test.mjs`; add it to `npm run test:unit`)
- Synthetic landmarks with the probe at the lateral face edge give a contact normal with |x| > 0.8 (lateral), for left and right.
- Probe at the nose gives contact x ≈ 0 ± 3 mm (checks the bias is gone).
- Head yaw of ±30° with the probe fixed relative to the head gives contact drift < 5 mm.
- In mirror mode, the TMJ overlay point is on the same side as the active-side ear landmark after `mapPt`.
- Existing: `npm run test:unit`, `node tests/unit/asymmetry_and_cranial.test.mjs` stay green.

### Phase B — Side-of-face tracking fusion (IMU / 6-DoF / head turn)

**B1. Use the beam direction to pick the surface point.** When phone IMU or 6-DoF data is live (< 300 ms old), take the beam direction `b` (probe −normal in world space, after tare and mount transform). Choose θ on the head ellipsoid so that the surface normal `n(θ) ≈ −b`, then refine θ with the webcam's 2-D tip position (weighted fusion: IMU angle weight 0.6, webcam 0.4 when ArUco confidence is low; the reverse when ArUco is frontal and high-confidence).

**B2. Head-turn compensation.** Express the probe pose **relative to the head frame** (Phase C head pose, or ear–nose yaw as a fallback). Hold the anatomy fixed in the head frame so a head turn rotates the model, not the probe-on-skin position.

**B3. ArUco edge-on handling.** When the marker's projected area drops below 35 % of its frontal area, or only one marker is visible:
- Stop single-marker `downX*2.02` extrapolation for head_face. Use the last good marker-to-tip transform, rotated by the IMU's change in orientation since that frame.
- Head_face hand-tip extrapolation: drop the 0.72 / 0.45 heuristics. Use HandLandmarker fingertip contact (Phase C), and fall back to the IMU-carried pose.
- Reset `learnedHandOffset` ([~L1951](file:///home/antigravity/sgeoffreycctang/sonobody/src/bodyScan.ts#L1951)) when the IMU orientation changes by > 35°, or when the region or side changes.

**B4. 6-DoF with the head as the reference.** Add region-specific two-point calibration targets for head_face (calGuide labels): Tap 1 = **nasion**, Tap 2 = **ipsilateral tragus**. These two points set head scale, yaw and the side. Map 6-DoF positions into the head frame using this two-point registration ([phoneProbe.ts `handleXr6Dof`](file:///home/antigravity/sgeoffreycctang/sonobody/src/phoneProbe.ts#L2828)). Reject calibration if the distance between the two points is < 6 cm or > 14 cm (adult nasion–tragion range), and tell the user.

**B-tests** (`tests/unit/lateral_fusion.test.mjs`)
- Mock beam pointing medially (+x for the right side) gives a lateral contact.
- Simulated ArUco edge-on sequence: tip jitter < 8 mm RMS over 60 frames (mock IMU carry-over).
- `learnedHandOffset` resets on a 40° orientation change.
- Calibration rejection message for distances of 4 cm and 18 cm.

### Phase C — Better webcam landmarks

1. Add **MediaPipe FaceLandmarker** (478 points, `outputFacialTransformationMatrixes:true`) and **HandLandmarker** (21 points, up to 2 hands), running alongside Pose in the existing pose worker (or a second worker if the frame budget requires it).
2. Bundle the models and WASM **locally** under `public/mediapipe/` (offline parity). Update the asset manifest (`npm run build:manifest`), SW precache, and the standalone build. Record the size change; the standalone build must stay under its current budget check, or raise the budget with a written reason in CHANGELOG.
3. Outputs added to the body estimate:
   - `headPose {R, t, yaw, pitch, roll, confidence}`
   - `faceMidlinePx`, `tragionPx {L, R}`, `nasionPx`, `mentonPx`
   - `fingertipPx` (index tip, thumb tip), `handConfidence`
4. Register head anatomy using face-mesh landmarks (nasion, tragion, menton). This feeds `bodyRegistration.ts` (nasion_glabella, tragus and menton are already defined there).
5. Throttle: run FaceLandmarker at ≥ 15 Hz and Hand at ≥ 15 Hz on a mid-range laptop. Drop to Pose-only if the frame time is > 45 ms, and show a badge saying so.
6. UI badges in the webcam panel: `Face ✓/✗`, `Hand ✓/✗`, `ArUco frontal/edge-on/lost`, `Phone IMU live/stale`, `6-DoF live/stale/calibrating`. Show the **active fallback reason** in plain words (e.g. "Marker edge-on → using phone IMU + last marker pose").

**C-tests**
- A unit test with recorded landmark JSON fixtures (add them under `tests/fixtures/landmarks/`) for frontal, 45° and 90° head turns: head yaw estimate within ±10° of the fixture's ground-truth label.
- Playwright: the app loads offline with the MediaPipe assets served from the SW cache (no network requests to CDN hosts).

### Phase D — Forced phone onboarding (`scripts/build_phone_companion.py` → `public/sonobody_phone_probe.html`)

**D1. State machine.** Add a single `onboarding` object with steps:

```
S0_CHECK      secure context, browser, iOS detection, navigator.xr support, sensor APIs
S1_LINK       scan laptop QR (camera) | manual room code fallback
S2_LINKED     PeerJS open + host hello-ack received (round trip < 2 s)
S3_MOTION     motion permission (iOS tap) + IMU streaming ≥ 30 Hz for 1 s
S4_TARE       hold probe neutral on the target region → tare captured, variance < threshold
S5_XR         requestSession("immersive-ar") from the button tap; optional depth-sensing
S6_CAL        two-point calibration (labels from host calGuide), validated
S7_READY      scanning controls unlocked
```

- On load, show a **full-screen wizard overlay** above the existing deck. Only the current step's main button is enabled. Each step has one large button (this provides the required user gesture), a short instruction, and a status line.
- **Blocking:** the deck controls (Clutch, Lock, Freeze, Grip, Pad) stay disabled until S7. Offer a single "Continue in degraded mode" action **only** where the platform cannot do the step (e.g. iOS at S5). It needs an explicit confirm, and the reason is shown on the phone and sent to the desktop.
- **Persistent checklist chip** at the top (e.g. `Link ✓ · IMU ✓ · Tare ✓ · 6-DoF ✗ · Cal ✗`). Tapping it reopens the wizard at the first failed step.

**D2. Step details**
- **S0:** if `!window.isSecureContext`, stop with "Open the HTTPS link shown on the laptop". On iOS: explain that WebXR is unavailable and that the path is IMU-only. If `navigator.xr.isSessionSupported('immersive-ar')` is false: explain this and offer the IMU-only path.
- **S1:** reuse `startQrScanner()` ([L1685](file:///home/antigravity/sgeoffreycctang/sonobody/scripts/build_phone_companion.py#L1685)) and `connectToHostPeer` ([~L1426](file:///home/antigravity/sgeoffreycctang/sonobody/scripts/build_phone_companion.py#L1426)). Handle camera-permission denial with instructions to re-enable it in site settings. Keep the manual room code fallback. Note: `getUserMedia` for the QR scan must be fully released (`track.stop()`) before S5, or the XR session may fail to get the camera.
- **S2:** extend `sendHelloPacket()` ([L1247](file:///home/antigravity/sgeoffreycctang/sonobody/scripts/build_phone_companion.py#L1247)). Wait for a host `hello_ack` (new message). If there is no ack within 3 s: "Laptop not responding — is the SonoBody tab open?"
- **S3:** wire `gyroBtn` permission logic ([~L1843-1878](file:///home/antigravity/sgeoffreycctang/sonobody/scripts/build_phone_companion.py#L1843-L1878)) into this step. Verify the sample rate. If there are no samples within 1.5 s: "Motion sensors blocked".
- **S4:** reuse the Tare logic. Show the target ("Place probe on the {region} landmark, hold still 2 s"). Accept only if the gyro magnitude stays below about 0.05 rad/s for 2 s.
- **S5:** in `toggleWebXr6Dof` ([~L2071-2143](file:///home/antigravity/sgeoffreycctang/sonobody/scripts/build_phone_companion.py#L2071-L2143)) add `optionalFeatures: ["dom-overlay","image-tracking","depth-sensing"]` and `depthSensing:{usagePreference:["cpu-optimized","gpu-optimized"], dataFormatPreference:["luminance-alpha","float32"]}`. After the session starts, set `deviceCapabilities.depthSensing` from `session.enabledFeatures` **and** from the first non-null depth frame. Otherwise keep `"unavailable"`. Change the button and banner text from "(depthSensing: unavailable)" to the measured state. Never write "ToF" unless the device actually reports a hardware ToF depth source; the Web API does not expose this, so in practice never.
- **S6:** two-point calibration using the host `calGuide` labels (region-specific; head_face = nasion / ipsilateral tragus, per B4). Show a live distance readout after Tap 2. Validate against region limits sent by the host. On failure: "Points too close/far — repeat", and go back to Tap 1.
- **S7:** show "Ready". Scanning is unlocked.

**D3. Watchdogs (any step can regress)**
| Event | Phone action | Sent to host |
|---|---|---|
| PeerJS closed / no heartbeat 2 s | Red banner + vibrate, return to S1/S2 | (host detects too) |
| IMU stall > 1 s | Banner "Motion sensor stalled" → S3 | `onboarding_state` |
| XR session `end` / tracking lost (`viewerPose == null` > 1 s, or `emulatedPosition`) | Banner "AR tracking lost — move phone away from face / improve light" → S5 | yes |
| Host changes region or side | "Re-calibrate for {region}" → S4/S6 | host sends `recalibrate_required` |
| Page hidden (`visibilitychange`) | XR ends, so back to S5 when visible again | yes |

### Phase E — Protocol + desktop integration

**E1. Protocol** ([src/companion/protocol.ts](file:///home/antigravity/sgeoffreycctang/sonobody/src/companion/protocol.ts)). Add typed messages and version-bump the protocol:
```ts
// phone → host (on every change + heartbeat 1 Hz)
{ type: 'onboarding_state', v: 2, step: 'S0_CHECK'|...|'S7_READY',
  linked: boolean, imuLive: boolean, imuHz: number, tared: boolean,
  xrSupported: boolean, xrActive: boolean, trackingState: 'tracking'|'limited'|'lost'|'none',
  depth: { available: boolean, source: 'webxr-depth-cpu'|'webxr-depth-gpu'|'unavailable' },
  calStep: 0|1|2, calValid: boolean, calDistanceM?: number,
  degraded: string[], errors: { code: string, msg: string }[], platform: 'android'|'ios'|'other' }
// host → phone
{ type: 'hello_ack', hostVersion: string, region: string, side: 'left'|'right' }
{ type: 'cal_guide', region, side, tap1Label, tap2Label, minDistM, maxDistM }
{ type: 'recalibrate_required', reason: 'region_change'|'side_change'|'host_reset' }
```
- Keep backward compatibility: the host must still accept v1 phones (no `onboarding_state`) and show "Phone app outdated — reload".

**E2. Desktop panel** ([src/phoneProbe.ts](file:///home/antigravity/sgeoffreycctang/sonobody/src/phoneProbe.ts), `index.html`)
- Replace `STATE: UNINITIALISED` with an **onboarding checklist** that mirrors the phone (same step names) and gives one actionable instruction for the current step (e.g. "On your phone: tap 'Enable 6-DoF AR'").
- If the phone is not connected: show the QR prominently with the HTTPS URL and "Open on phone → scan this".
- Send `recalibrate_required` on region or side change. Do not use the old calibration for scanning until the phone reports `calValid`.
- `handleXr6Dof`: instead of the silent early return, show "Waiting for Tap 1/2 ({label})" in the desktop status.
- Depth badge ([L1000](file:///home/antigravity/sgeoffreycctang/sonobody/src/phoneProbe.ts#L1000)) shows the measured depth source from `onboarding_state`.
- Keep the existing education-only and "phone is a 6-DoF controller, not a transducer" disclosures.

**E-tests**
- Unit: protocol encode/decode round trip; v1 compatibility.
- Unit: state-machine transitions with mocked sensors (`tests/unit/phone_onboarding.test.mjs`). Extract the state machine into a small pure-JS module emitted by `build_phone_companion.py` so it can be imported in Node.
- Playwright (phone emulation, Pixel 7 + iPhone 14 profiles; **one Chromium at a time**): mock `navigator.xr`, `DeviceOrientationEvent`, `getUserMedia`, and a PeerJS loopback. Assert:
  1. Wizard blocks the deck until S7.
  2. Link loss returns to S2 and the desktop checklist updates within 3 s.
  3. iOS profile shows the IMU-only degraded path with an explicit confirm.
  4. Depth label stays "unavailable" when the mocked session lacks `depth-sensing`.
  5. Region change on the desktop forces re-calibration on the phone.

### Phase F — Regression, release, push

1. Full existing suites (never more than 600 s per command; run long stages as background tasks):
   - `npm run test:unit`
   - `node tests/unit/asymmetry_and_cranial.test.mjs`
   - `npm run test:meshes`
   - `/home/antigravity/.venv-sp/bin/python tests/.../validate_seams_and_calibres.py`
   - `python3 tests/integration/verify_v4_e2e.py --stage part1a` … `part1b`, `part1c`, `part2a`, `part2b`, `part3` (one at a time; kill stray `headless_shell` first with `pkill -f "[h]eadless_shell"`)
   - `verify_us_quality.py`
2. Build chain: `npm run build:companion && npm run build && npm run build:manifest && npm run build:standalone`.
3. Version bump to **5.4.0**: `package.json`, `index.html`, `src/main.ts`, SW cache name via the manifest, phone companion version string.
4. Docs: README (new onboarding flow + platform table), CHANGELOG, `docs/ANATOMICAL_VALIDATION.md` (tracking tests and what is **pending real-device**), and a new `docs/PHONE_ONBOARDING.md` with the state diagram.
5. Release (reversible):
   - `git commit` per phase, then `git tag -a v5.4.0 -m "..."` on the final commit.
   - `git push origin main && git push origin v5.4.0` (**never `--force`**).
   - gh-pages: update through a `git worktree` + rsync of `dist/`, commit, `git push origin gh-pages`.
   - Rollback path to record in CHANGELOG: `git revert <range>` on main; gh-pages can be reset by committing the `1a4bbe4` tree back.

---

## 4. Hard constraints for Neon

- **Honest labelling:** WebXR `local` = VIO 6-DoF. Depth only if a depth frame was actually received. Never "ToF".
- **No fabricated metrics.** Real-device accuracy (mm error on a real face) is **pending** until a human measures it. Report it that way.
- **User gestures:** never try to auto-start camera, motion or XR without a tap. The wizard *guides* the taps.
- **Licensing:** no CC-BY-NC Z-Anatomy assets (Kidney\*, Renal pelvis\*, inner ear). Keep the clean-room VH kidneys. MediaPipe models are Apache-2.0; add them to `docs/RIGHTS_REGISTER.md`.
- **Environment:** never run two Playwright Chromium instances at once. No single command over 600 s. Geometry Python = `/home/antigravity/.venv-sp/bin/python`; Playwright Python = `python3`. Do not stage `.cache/` or `tmp_*`.
- **Do not regress:** R01 7-region mean_abs_diff 0.0, 76/76 preset runs, 6/6 seams, offline SW parity, standalone build.

---

## 5. Suggested commit sequence

| Commit | Content |
|---|---|
| 1 | `fix(tracking): remove head_face -15mm bias, unify head anchor, fix mirrored TMJ overlay` (A1, A3, A4 + tests) |
| 2 | `feat(tracking): head-ellipsoid wrap projection with radial ray casting` (A2 + tests) |
| 3 | `feat(tracking): IMU/6-DoF beam-direction fusion, edge-on ArUco carry-over, head-frame calibration` (B) |
| 4 | `feat(cv): MediaPipe Face+Hand landmarkers bundled offline, head pose, fallback badges` (C) |
| 5 | `feat(companion): forced onboarding wizard QR→Tare→6-DoF→2-pt cal, watchdogs, honest depth` (D) |
| 6 | `feat(protocol): onboarding_state/hello_ack/cal_guide/recalibrate_required + desktop checklist` (E) |
| 7 | `chore(release): v5.4.0 docs, version bump, builds` (F) + tag |

---

## 6. Real-device test script (for the human tester; Neon must list it as pending)

1. Android (Pixel/Samsung with ARCore), Chrome, HTTPS link → wizard runs through every step → probe on right TMJ → the desktop contact is lateral and the B-mode shows the masseter/parotid/condyle.
2. The same with the head turned 30° left and right → the contact stays on the TMJ.
3. Cover the phone camera during S7 → "AR tracking lost" on the phone and the desktop within 1 s.
4. Turn off Wi-Fi briefly → link-lost banner, then it recovers to S2 and resumes.
5. iPhone Safari → IMU-only degraded path with explicit confirm; the desktop shows "Degraded: no 6-DoF (iOS)".
6. Change the region on the desktop to neck_bp → the phone demands re-calibration with the new labels.
