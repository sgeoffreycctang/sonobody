import * as THREE from 'three';
import {
  detectMarkers,
  drawDualMarkerCardCanvas,
  estimatePhonePose,
  MARKER_LIGHT_HEX,
  OneEuroFilter,
  renderDualMarkerCardSVG,
  type DetectedMarker,
  type OpticalPose,
} from './aruco';
import {
  aspectCameraPose,
  BodyHipMapper,
  classifyRegionZone,
  drawBodyAROverlay,
  ensurePoseWorkerClient,
  MODEL_ACROMION_WORLD_R,
  MODEL_STERNAL_WORLD,
  renderSyntheticBodyScanFrame,
  type AspectOverride,
  type BodyAspect,
  type BodyScanEstimate,
  type PointXY,
  type PoseLandmark2D,
  type PoseWorkerClient,
} from './bodyScan';
import type { BodyLaterality, BodyRegionId } from './regions';
import { Peer } from 'peerjs';
import { renderQRCodeSVG } from './qr';
import { ProbePose, smoothSkinNormal } from './probe';
import {
  COMPANION_PROTOCOL_VERSION,
  ONBOARDING_PROTOCOL_VERSION,
  isPrivateHostUrl,
  SequenceDeduplicator,
  estimateClockOffsetFromRtt,
  parseOnboardingPacket,
  type OnboardingStatePacket,
} from './companion/protocol';
import {
  SCHEMA_VERSION,
  type CapabilityReport,
  type TrackingMeasurement,
  type TrackingState,
} from './core/contracts';
import { probeCapabilities } from './core/capabilities';
import {
  createDefaultUncalibratedIntrinsics,
  loadCameraIntrinsicsFromStorage,
  transformIntrinsicsForCropResize,
  type CameraIntrinsics,
} from './tracking/cameraCalibration';
import {
  createDefaultMarkerPhysicalCalibration,
  loadMarkerCalibrationFromStorage,
  type MarkerPhysicalCalibration,
} from './tracking/deviceCalibration';
import { generateMultiMarkerAccessorySVG } from './tracking/markerTracker';
import { MultimodalPoseEstimator } from './tracking/sensorFusion';
import { SessionRecorder } from './tracking/sessionRecorder';
import { REGION_CAL_DISTANCE_BOUNDS, validateTwoPointCalibration } from './tracking/lateralFusion';
import {
  computeDecoupledImuBeamAzimuthRad,
  computePostureInvariantXrToModel,
  computeRegionalXrCore,
} from './tracking/xrTracker';
import serveHttpsPy from '../serve_https.py?raw';
import phoneCompanionHtml from '../public/sonobody_phone_probe.html?raw';

export {
  computeDecoupledImuBeamAzimuthRad,
  computePostureInvariantXrToModel,
  computeRegionalXrCore,
};

const DEFAULT_HOSTED_COMPANION_URL = 'https://sgeoffreycctang.github.io/sonobody/sonobody_phone_probe.html';

export type GripMode = 'body' | 'standing' | 'flat';
export type ScanMode = 'body' | 'desk';
export type CameraMount = 'facing' | 'overhead';

export interface RegionPhoneContext {
  region: BodyRegionId;
  side: BodyLaterality;
  skin: THREE.Object3D;
  podWorldOffset: THREE.Vector3;
  podCenter: THREE.Vector3;
  presetId: string;
  presetShort: string;
  postureTitle: string;
  postureSteps: string;
  nonNeutral: boolean;
  tap1Label: string;
  tap2Label: string;
  calWorld1: THREE.Vector3;
  calWorld2: THREE.Vector3;
  tagHint: string;
}

export interface Xr6DofPayload {
  mode: 'asis_pubis' | 'waist_tag';
  tip: [number, number, number];
  q: [number, number, number, number];
  asis?: [number, number, number] | null;
  pubis?: [number, number, number] | null;
  antHint?: [number, number, number] | null;
  tagTracked?: boolean;
}

export interface ImuPacket {
  /** Unit quaternion [qx, qy, qz, qw] composed directly from W3C DeviceOrientation Z-X-Y / RelativeOrientationSensor. */
  q: [number, number, number, number];
  grip: GripMode;
  clutch: boolean;
  tareSeq: number;
  freeze: boolean;
  pressMm?: number;
  sensor?: string;
  xr?: Xr6DofPayload | null;
  seq: number;
  t: number;
}

export interface TrackerCallbacks {
  pose: ProbePose;
  skin: THREE.Object3D;
  camera: THREE.Camera;
  onPoseChanged: () => void;
  onUserMovedProbe: () => void;
  onFreezeChanged?: (frozen: boolean) => void;
  onTrackingChanged?: (tracking: boolean) => void;
  onBodyAspectChanged?: (aspect: BodyAspect, pos: [number, number, number], target: [number, number, number]) => void;
}

const CAP_W = 640;
const CAP_H = 480;
const POSE_W = 384;
const POSE_H = 288;
const ROI_SZ = 360;

/** Shortest-arc adaptive unit-quaternion SLERP filter (eliminates +/-180 deg Euler wraparound whip). */
export class QuaternionSlerpFilter {
  private minCutoff: number;
  private beta: number;
  private dCutoff: number;
  private qPrev: THREE.Quaternion | null = null;
  private omegaHat = 0;
  private tPrev = 0;

  constructor(minCutoff = 2.8, beta = 0.48, dCutoff = 2.0) {
    this.minCutoff = minCutoff;
    this.beta = beta;
    this.dCutoff = dCutoff;
  }

  reset(q?: THREE.Quaternion, tSec?: number): void {
    this.qPrev = q ? q.clone().normalize() : null;
    this.omegaHat = 0;
    this.tPrev = tSec ?? 0;
  }

  filter(qIn: THREE.Quaternion, tSec: number): THREE.Quaternion {
    const qTarget = qIn.clone().normalize();
    if (!this.qPrev) {
      this.qPrev = qTarget;
      this.omegaHat = 0;
      this.tPrev = tSec;
      return qTarget;
    }

    // Enforce shortest-arc hemisphere so SLERP never spins the long way around
    if (this.qPrev.dot(qTarget) < 0) {
      qTarget.set(-qTarget.x, -qTarget.y, -qTarget.z, -qTarget.w);
    }

    const dt = THREE.MathUtils.clamp(tSec - this.tPrev, 1e-3, 0.25);
    this.tPrev = tSec;

    const dot = THREE.MathUtils.clamp(this.qPrev.dot(qTarget), 0, 1);
    const angle = 2 * Math.acos(dot);
    const omega = angle / dt;

    const tauD = 1 / (2 * Math.PI * this.dCutoff);
    const ad = dt / (dt + tauD);
    this.omegaHat = ad * omega + (1 - ad) * this.omegaHat;

    const cutoff = this.minCutoff + this.beta * this.omegaHat;
    const alpha = 1 - Math.exp(-2 * Math.PI * cutoff * dt);
    this.qPrev.slerp(qTarget, alpha).normalize();
    return this.qPrev.clone();
  }
}

declare global {
  interface Window {
    Peer?: any;
    __SP_CTRL?: {
      setOrientation: (alpha: number, beta: number, gamma: number) => void;
      setClutch: (held: boolean) => void;
      triggerTare: () => void;
      setGrip: (g: GripMode) => void;
      setFreeze: (f: boolean) => void;
      setLocked?: (locked: boolean) => void;
      getSensorSource?: () => string;
      getState: () => {
        room: string;
        grip: GripMode;
        clutch: boolean;
        tareSeq: number;
        freeze: boolean;
        locked?: boolean;
        wakeLocked?: boolean;
        sensorSource?: string;
        seq: number;
        q: [number, number, number, number];
      };
    };
  }
}

export function isControllerMode(): boolean {
  const qs = new URLSearchParams(location.search);
  return qs.get('controller') === '1' || location.hash.startsWith('#controller');
}

function getRoomCode(): string {
  const qs = new URLSearchParams(location.search);
  const qRoom = qs.get('room');
  if (qRoom && /^[A-Za-z0-9_-]{2,24}$/.test(qRoom)) return qRoom;
  const hMatch = location.hash.match(/room=([A-Za-z0-9_-]{2,24})/);
  if (hMatch) return hMatch[1];
  const chars = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789';
  let s = '';
  for (let i = 0; i < 4; i++) s += chars[Math.floor(Math.random() * chars.length)];
  return s;
}

function getQueryParam(name: string): string | null {
  const qs = new URLSearchParams(location.search);
  if (qs.has(name)) return qs.get(name);
  const m = location.hash.match(new RegExp(`${name}=([^&]+)`));
  return m ? decodeURIComponent(m[1]) : null;
}

/** Compose W3C DeviceOrientation (alpha, beta, gamma deg) directly into singularity-free unit quaternion q_z(alpha)*q_x(beta)*q_y(gamma). */
export function w3cEulerToQuaternion(alphaDeg: number, betaDeg: number, gammaDeg: number, out = new THREE.Quaternion()): THREE.Quaternion {
  const a = THREE.MathUtils.degToRad(alphaDeg || 0);
  const b = THREE.MathUtils.degToRad(betaDeg || 0);
  const g = THREE.MathUtils.degToRad(gammaDeg || 0);
  return out.setFromEuler(new THREE.Euler(b, g, a, 'ZXY')).normalize();
}

/** Return bundled PeerJS constructor (0 network requests until new Peer(...) is called). */
async function loadPeerJS(): Promise<any> {
  return window.Peer || Peer;
}

/* ================================================================== MOBILE CONTROLLER UI */

export function bootControllerUI(): void {
  const room = getRoomCode();
  const hostPeerId = getQueryParam('peer');
  document.body.className = 'controller-mode';
  document.title = `SonoBody USG Probe · ${room}`;

  document.body.innerHTML = `
    <div id="ctrlShell" class="ctrl-shell body-grip">
      <header class="ctrl-collar">
        <div class="ctrl-collar-row">
          <span class="ctrl-probe-title">🩺 SonoBody Probe</span>
          <div class="ctrl-collar-pills">
            <button id="ctrlAwakeBtn" type="button" class="ctrl-awake-pill">☀ Awake</button>
            <span id="ctrlLinkBadge" class="ctrl-pill">Link: Checking…</span>
            <button id="ctrlTopLockBtn" type="button" class="ctrl-top-lock" title="Lock touch">🔒</button>
          </div>
        </div>
      </header>

      <div class="ctrl-body-wrap">
        <aside class="ctrl-lateral" aria-label="Lateral probe orientation marker ridge">
          <span class="ctrl-marker-led"></span>
          <span class="ctrl-marker-txt">● MARKER · LATERAL</span>
          <span class="ctrl-marker-bump"></span>
        </aside>

        <div class="ctrl-main">
          <section class="ctrl-deck">
            <div class="ctrl-mid-strip">
              <span class="ctrl-room">ROOM <b>${room}</b></span>
              <span id="ctrlImuReadout" class="ctrl-angles">IMU Ready</span>
            </div>
            <div class="ctrl-thumb-row">
              <button id="ctrlTareBtn" type="button" class="ctrl-big tare">
                <b>🎯 TARE</b>
                <small>Zero neutral</small>
              </button>
              <button id="ctrlClutchBtn" type="button" class="ctrl-big clutch">
                <b>✋ CLUTCH</b>
                <small>Hold to move</small>
              </button>
              <button id="ctrlLockBtn" type="button" class="ctrl-big lock-key">
                <b>🔒 LOCK</b>
                <small>Touch shield</small>
              </button>
            </div>
            <div class="ctrl-btn-row">
              <button id="ctrlGyroBtn" type="button" class="ctrl-btn acc">🧭 Gyro</button>
              <button id="ctrlGripBtn" type="button" class="ctrl-btn">🩺 Body</button>
              <button id="ctrlFreezeBtn" type="button" class="ctrl-btn">❄ Freeze</button>
            </div>
          </section>
          <div class="ctrl-orient-strip">
            <span class="med-lbl">◀ MEDIAL</span>
            <span class="lat-lbl">NOTCH = LATERAL ● ▶</span>
          </div>
          <section class="ctrl-markers" aria-label="Optical tracking targets">
            <div class="ctrl-beacon-card">
              ${renderDualMarkerCardSVG()}
            </div>
          </section>
        </div>

        <aside class="ctrl-grip-ribs" aria-hidden="true">
          <i></i><i></i><i></i><i></i><i></i>
        </aside>
      </div>

      <footer id="ctrlBodyBanner" class="ctrl-footprint">
        <div class="ctrl-fp-title">▼ ACOUSTIC FOOTPRINT · PRESS EDGE ONTO ACTIVE ANATOMY ▼</div>
      </footer>
    </div>

    <div id="ctrlLockShield" class="ctrl-lock-shield" hidden>
      <button id="ctrlUnlockHoldBtn" type="button" class="ctrl-unlock-pill">
        <div id="ctrlUnlockFill" class="ctrl-unlock-fill"></div>
        <span id="ctrlUnlockLabel">🔒 TOUCH LOCKED · Hold 1.2s to Unlock</span>
      </button>
      <div class="ctrl-lock-note">Top Keypad Locked · Bottom Optical Markers Clear</div>
    </div>

    <video id="ctrlNoSleepVid" playsinline muted loop style="position:fixed;width:1px;height:1px;opacity:0.001;pointer-events:none;left:-10px;top:-10px"></video>
  `;

  const shellEl = document.getElementById('ctrlShell') as HTMLElement;
  const bodyBanner = document.getElementById('ctrlBodyBanner') as HTMLElement;
  const awakeBtn = document.getElementById('ctrlAwakeBtn') as HTMLButtonElement;
  const topLockBtn = document.getElementById('ctrlTopLockBtn') as HTMLButtonElement;
  const lockBtn = document.getElementById('ctrlLockBtn') as HTMLButtonElement;
  const lockShield = document.getElementById('ctrlLockShield') as HTMLElement;
  const unlockHoldBtn = document.getElementById('ctrlUnlockHoldBtn') as HTMLButtonElement;
  const unlockFill = document.getElementById('ctrlUnlockFill') as HTMLElement;
  const unlockLabel = document.getElementById('ctrlUnlockLabel') as HTMLElement;
  const noSleepVid = document.getElementById('ctrlNoSleepVid') as HTMLVideoElement;
  const gyroBtn = document.getElementById('ctrlGyroBtn') as HTMLButtonElement;
  const gripBtn = document.getElementById('ctrlGripBtn') as HTMLButtonElement;
  const freezeBtn = document.getElementById('ctrlFreezeBtn') as HTMLButtonElement;
  const tareBtn = document.getElementById('ctrlTareBtn') as HTMLButtonElement;
  const clutchBtn = document.getElementById('ctrlClutchBtn') as HTMLButtonElement;
  const linkBadge = document.getElementById('ctrlLinkBadge') as HTMLElement;
  const imuReadout = document.getElementById('ctrlImuReadout') as HTMLElement;

  let grip: GripMode = 'body';
  let clutch = false;
  let freeze = false;
  let touchLocked = false;
  let wakeLocked = false;
  let noSleepActive = false;
  let tareSeq = 0;
  let seq = 0;
  let lastPostMs = 0;
  let serverRelayAvailable = false;
  let gyroActive = false;
  let sensorSource = 'idle';
  let rtcConn: any = null;
  let peerInstance: any = null;
  let connectingRtc = false;
  const quat = new THREE.Quaternion(0, 0, 0, 1);

  /* Wake-Lock + NoSleep silent stream */
  let wakeSentinel: any = null;
  let noSleepStarted = false;
  const nsCanvas = document.createElement('canvas');
  nsCanvas.width = 2;
  nsCanvas.height = 2;
  const nsCtx = nsCanvas.getContext('2d');

  const updateAwakeUI = () => {
    const on = wakeLocked || noSleepActive;
    awakeBtn.classList.toggle('on', on);
    awakeBtn.textContent = on ? '☀ Awake ✓' : '☀ Awake';
  };

  const requestWake = async () => {
    if ('wakeLock' in navigator && (navigator as any).wakeLock?.request) {
      try {
        if (!wakeSentinel || wakeSentinel.released) {
          wakeSentinel = await (navigator as any).wakeLock.request('screen');
          wakeLocked = true;
          wakeSentinel.addEventListener?.('release', () => {
            wakeLocked = false;
            updateAwakeUI();
          });
        } else {
          wakeLocked = true;
        }
      } catch {}
    }
    updateAwakeUI();
  };

  const ensureNoSleep = () => {
    if (!noSleepStarted && (nsCanvas as any).captureStream) {
      try {
        if (nsCtx) { nsCtx.fillStyle = '#fff'; nsCtx.fillRect(0, 0, 2, 2); }
        noSleepVid.srcObject = (nsCanvas as any).captureStream(1);
        noSleepStarted = true;
      } catch {}
    }
    if (noSleepStarted && noSleepVid.paused) {
      noSleepVid.play().then(() => { noSleepActive = true; updateAwakeUI(); }).catch(() => {});
    }
  };

  const keepAwake = () => { void requestWake(); ensureNoSleep(); };
  void requestWake();
  document.addEventListener('pointerdown', keepAwake, { passive: true });
  document.addEventListener('touchstart', keepAwake, { passive: true });
  document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'visible') keepAwake(); });
  setInterval(() => {
    if (document.visibilityState === 'visible') {
      if (!wakeSentinel || wakeSentinel.released) void requestWake();
      if (noSleepStarted && noSleepVid.paused) ensureNoSleep();
    }
  }, 4000);
  awakeBtn.onclick = () => {
    keepAwake();
    document.documentElement.requestFullscreen?.().catch(() => {});
  };

  /* Accidental-Touch Lock Shield (1.2s hold to unlock) */
  const HOLD_MS = 1200;
  let holdStart = 0;
  let holdRaf = 0;

  const cancelHold = () => {
    if (holdRaf) { cancelAnimationFrame(holdRaf); holdRaf = 0; }
    holdStart = 0;
    unlockFill.style.width = '0%';
    if (touchLocked) unlockLabel.textContent = '🔒 TOUCH LOCKED · Hold 1.2s to Unlock';
  };

  const setLocked = (locked: boolean) => {
    touchLocked = locked;
    shellEl.classList.toggle('is-locked', touchLocked);
    lockShield.hidden = !touchLocked;
    if (touchLocked) {
      setClutchState(false);
      unlockFill.style.width = '0%';
      unlockLabel.textContent = '🔒 TOUCH LOCKED · Hold 1.2s to Unlock';
    } else {
      cancelHold();
    }
  };

  const stepHold = () => {
    if (!holdStart || !touchLocked) return;
    const elapsed = performance.now() - holdStart;
    unlockFill.style.width = `${Math.min(100, (elapsed / HOLD_MS) * 100).toFixed(1)}%`;
    if (elapsed >= HOLD_MS) {
      holdStart = 0;
      holdRaf = 0;
      setLocked(false);
      return;
    }
    holdRaf = requestAnimationFrame(stepHold);
  };

  for (const evName of ['pointerdown', 'pointermove', 'pointerup', 'touchstart', 'touchmove', 'touchend', 'click']) {
    lockShield.addEventListener(evName, (e) => {
      if (e.target === unlockHoldBtn || unlockHoldBtn.contains(e.target as Node)) return;
      e.preventDefault();
      e.stopPropagation();
    }, { passive: false });
  }

  unlockHoldBtn.addEventListener('pointerdown', (e) => {
    e.preventDefault();
    e.stopPropagation();
    try { unlockHoldBtn.setPointerCapture?.(e.pointerId); } catch {}
    holdStart = performance.now();
    unlockLabel.textContent = '🔓 Unlocking… Keep Holding';
    if (holdRaf) cancelAnimationFrame(holdRaf);
    holdRaf = requestAnimationFrame(stepHold);
  });
  unlockHoldBtn.addEventListener('pointerup', (e) => { e.preventDefault(); e.stopPropagation(); cancelHold(); });
  unlockHoldBtn.addEventListener('pointercancel', cancelHold);
  lockBtn.onclick = () => setLocked(true);
  topLockBtn.onclick = () => setLocked(true);

  const bc = typeof BroadcastChannel !== 'undefined' ? new BroadcastChannel('sonopelvis-probe-' + room) : null;

  const updateLinkBadge = () => {
    const parts: string[] = [];
    if (serverRelayAvailable) parts.push('LAN ✓');
    if (rtcConn?.open) parts.push('WebRTC ✓');
    if (!parts.length && bc) parts.push('Local ✓');
    linkBadge.textContent = parts.length ? `● ${parts.join('+')}` : 'Offline';
    linkBadge.classList.toggle('ok', serverRelayAvailable || !!rtcConn?.open);
  };

  const isPrivateHost = /^(localhost|127\.0\.0\.1|10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.|.*\.local)$/i.test(location.hostname);
  if (location.protocol === 'https:' && isPrivateHost) {
    fetch('/api/info', { cache: 'no-store' })
      .then((r) => (r.ok && r.headers.get('content-type')?.includes('json') ? r.json() : null))
      .then((info) => {
        if (info?.ok) {
          serverRelayAvailable = true;
          updateLinkBadge();
        }
      })
      .catch(() => {});
  }
  updateLinkBadge();

  const connectHostWebRtc = () => {
    if (!hostPeerId || connectingRtc) return;
    connectingRtc = true;
    linkBadge.textContent = 'Linking…';
    loadPeerJS()
      .then((PeerCtor) => {
        if (peerInstance) { try { peerInstance.destroy(); } catch {} }
        const peer = new PeerCtor();
        peerInstance = peer;
        peer.on('open', () => {
          const conn = peer.connect(hostPeerId, { serialization: 'json', reliable: false });
          conn.on('open', () => {
            connectingRtc = false;
            rtcConn = conn;
            updateLinkBadge();
            emitPacket(true);
          });
          conn.on('close', () => { connectingRtc = false; rtcConn = null; updateLinkBadge(); });
          conn.on('error', () => { connectingRtc = false; });
        });
        peer.on('error', () => { connectingRtc = false; updateLinkBadge(); });
      })
      .catch(() => { connectingRtc = false; updateLinkBadge(); });
  };
  if (hostPeerId) connectHostWebRtc();

  setInterval(() => {
    if (rtcConn?.open) {
      try { rtcConn.send({ type: 'ping', t: Date.now() }); } catch {}
    } else if (hostPeerId && !connectingRtc) {
      connectHostWebRtc();
    }
  }, 3000);

  let posting = false;
  const emitPacket = (force = false) => {
    const now = performance.now();
    if (!force && now - lastPostMs < 16) return;
    lastPostMs = now;
    seq++;
    const pkt: ImuPacket = {
      q: [quat.x, quat.y, quat.z, quat.w],
      grip,
      clutch,
      tareSeq,
      freeze,
      sensor: sensorSource,
      seq,
      t: Date.now(),
    };
    if (bc) {
      try { bc.postMessage(pkt); } catch {}
    }
    if (rtcConn?.open) {
      try { rtcConn.send(pkt); } catch {}
    }
    if (serverRelayAvailable && (!posting || force)) {
      posting = true;
      fetch(`/api/imu?room=${encodeURIComponent(room)}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(pkt),
        keepalive: true,
      })
        .catch(() => {})
        .finally(() => { posting = false; });
    }
  };

  let relSensor: any = null;
  let relSensorGotReading = false;
  let doeAttached = false;

  let imuRefAngles: { rot: number; tilt: number } | null = null;
  const computeAnglesFromQuat = (q: THREE.Quaternion) => {
    const vNegX = new THREE.Vector3(-1, 0, 0).applyQuaternion(q);
    const vScreen = new THREE.Vector3(0, 0, 1).applyQuaternion(q);
    const vBeam = new THREE.Vector3(0, -1, 0).applyQuaternion(q);
    const r2d = 180 / Math.PI;
    const sgn = (vScreen.z - vBeam.z) >= 0 ? 1 : -1;
    const signedDenom = sgn * Math.hypot(vScreen.z, vBeam.z);
    return {
      rot: -Math.atan2(vNegX.z, signedDenom) * r2d,
      tilt: Math.atan2(vBeam.z, vScreen.z) * r2d,
    };
  };

  const updateReadoutFromQuat = (q: THREE.Quaternion) => {
    const cur = computeAnglesFromQuat(q);
    if (!imuRefAngles) imuRefAngles = { ...cur };
    const relRot = wrapDeg180(cur.rot - imuRefAngles.rot);
    const relTilt = wrapDeg180(cur.tilt - imuRefAngles.tilt);
    imuReadout.textContent = `ROT ${relRot.toFixed(0)}° · TILT ${relTilt.toFixed(0)}°`;
  };

  const applyEulerOrientation = (alpha: number, beta: number, gamma: number) => {
    w3cEulerToQuaternion(alpha, beta, gamma, quat);
    gyroActive = true;
    updateReadoutFromQuat(quat);
    emitPacket(false);
  };

  const onDeviceOrientation = (ev: DeviceOrientationEvent) => {
    if (relSensorGotReading) return;
    if (ev.alpha === null && ev.beta === null && ev.gamma === null) return;
    sensorSource = 'deviceorientation';
    applyEulerOrientation(ev.alpha ?? 0, ev.beta ?? 90, ev.gamma ?? 0);
  };

  const attachDeviceOrientationFallback = () => {
    if (doeAttached || relSensorGotReading) return;
    doeAttached = true;
    window.addEventListener('deviceorientation', onDeviceOrientation);
  };

  const startPrimaryOrientationSensor = () => {
    if (relSensor) {
      if (!relSensorGotReading) attachDeviceOrientationFallback();
      return;
    }
    const ROS = (window as any).RelativeOrientationSensor;
    if (typeof ROS === 'function') {
      try {
        relSensor = new ROS({ frequency: 60, referenceFrame: 'screen' });
        relSensor.addEventListener('reading', () => {
          const q = relSensor?.quaternion;
          if (!q || q.length < 4) return;
          quat.set(q[0], q[1], q[2], q[3]).normalize();
          relSensorGotReading = true;
          gyroActive = true;
          sensorSource = 'rel-sensor';
          if (doeAttached) {
            window.removeEventListener('deviceorientation', onDeviceOrientation);
            doeAttached = false;
          }
          gyroBtn.textContent = '✅ 60Hz IMU';
          gyroBtn.classList.add('active');
          updateReadoutFromQuat(quat);
          emitPacket(false);
        });
        relSensor.addEventListener('error', () => {
          relSensor = null;
          attachDeviceOrientationFallback();
        });
        relSensor.start();
        setTimeout(() => {
          if (!relSensorGotReading) attachDeviceOrientationFallback();
        }, 450);
        return;
      } catch {
        relSensor = null;
      }
    }
    attachDeviceOrientationFallback();
  };

  const startGyro = async () => {
    if (touchLocked) return;
    keepAwake();
    try {
      const DOE = DeviceOrientationEvent as any;
      if (typeof DOE?.requestPermission === 'function') {
        const res = await DOE.requestPermission();
        if (res !== 'granted') {
          imuReadout.textContent = 'Gyro permission denied';
          return;
        }
      }
      gyroBtn.textContent = '✅ Gyro';
      gyroBtn.classList.add('active');
      startPrimaryOrientationSensor();
      emitPacket(true);
    } catch (err: any) {
      imuReadout.textContent = err?.message || 'Gyro unavailable (needs HTTPS)';
    }
  };

  gyroBtn.onclick = () => { void startGyro(); };
  if (typeof (DeviceOrientationEvent as any)?.requestPermission !== 'function') {
    startPrimaryOrientationSensor();
  }

  const applyGripUI = (g: GripMode) => {
    grip = g;
    gripBtn.textContent = g === 'body' ? '🩺 Body' : g === 'standing' ? '🧍 Stand' : '📱 Flat';
    shellEl.classList.toggle('body-grip', g === 'body');
    bodyBanner.hidden = false;
  };

  gripBtn.onclick = () => {
    if (touchLocked) return;
    const next: GripMode = grip === 'body' ? 'standing' : grip === 'standing' ? 'flat' : 'body';
    applyGripUI(next);
    emitPacket(true);
  };

  freezeBtn.onclick = () => {
    if (touchLocked) return;
    freeze = !freeze;
    freezeBtn.classList.toggle('active', freeze);
    freezeBtn.textContent = freeze ? '❄ Frozen' : '❄ Freeze';
    emitPacket(true);
  };

  tareBtn.onclick = () => {
    if (touchLocked) return;
    tareSeq++;
    tareBtn.classList.add('flash');
    setTimeout(() => tareBtn.classList.remove('flash'), 180);
    emitPacket(true);
  };

  const setClutchState = (held: boolean) => {
    if (clutch === held) return;
    clutch = held;
    clutchBtn.classList.toggle('held', clutch);
    emitPacket(true);
  };

  clutchBtn.addEventListener('pointerdown', (e) => {
    if (touchLocked) return;
    e.preventDefault();
    clutchBtn.setPointerCapture?.(e.pointerId);
    setClutchState(true);
  });
  clutchBtn.addEventListener('pointerup', (e) => { e.preventDefault(); setClutchState(false); });
  clutchBtn.addEventListener('pointercancel', () => setClutchState(false));
  clutchBtn.addEventListener('lostpointercapture', () => setClutchState(false));

  setInterval(() => { if (gyroActive || serverRelayAvailable || rtcConn?.open) emitPacket(true); }, 500);

  window.__SP_CTRL = {
    setOrientation: (a, b, g) => applyEulerOrientation(a, b, g),
    setClutch: (held) => { if (!touchLocked) setClutchState(held); },
    triggerTare: () => { tareBtn.click(); },
    setGrip: (g) => {
      if (touchLocked) return;
      applyGripUI(g);
      emitPacket(true);
    },
    setFreeze: (f) => {
      if (touchLocked) return;
      freeze = f;
      freezeBtn.classList.toggle('active', freeze);
      freezeBtn.textContent = freeze ? '❄ Frozen' : '❄ Freeze';
      emitPacket(true);
    },
    setLocked: (locked) => setLocked(locked),
    getSensorSource: () => sensorSource,
    getState: () => ({
      room,
      grip,
      clutch,
      tareSeq,
      freeze,
      locked: touchLocked,
      wakeLocked: wakeLocked || noSleepActive,
      sensorSource,
      seq,
      q: [quat.x, quat.y, quat.z, quat.w],
    }),
  };
}

/* ================================================================== HOST TRACKER + FUSION */

function wrapDeg180(deg: number): number {
  let d = ((deg + 180) % 360 + 360) % 360 - 180;
  return d === -180 ? 180 : d;
}

export class HostPhoneTracker {
  room: string;
  readonly bodyMapper = new BodyHipMapper();
  private cb: TrackerCallbacks;
  private drawer: HTMLElement;
  private video: HTMLVideoElement;
  private preview: HTMLCanvasElement;
  private pCtx: CanvasRenderingContext2D;
  private captureCanvas: HTMLCanvasElement;
  private capCtx: CanvasRenderingContext2D;
  private roiCanvas: HTMLCanvasElement;
  private roiCtx: CanvasRenderingContext2D;

  private btnModeBody!: HTMLButtonElement;
  private btnModeDesk!: HTMLButtonElement;
  private btnCam!: HTMLButtonElement;
  private btnDemo!: HTMLButtonElement;
  private btnLockSkel!: HTMLButtonElement;
  private btnLapCal!: HTMLButtonElement;
  private btnTare!: HTMLButtonElement;
  private btnMount!: HTMLButtonElement;
  private btnFlipLr!: HTMLButtonElement;
  private btnAspect!: HTMLButtonElement;
  private btnCloud!: HTMLButtonElement;
  private chkSyncCam!: HTMLInputElement;
  private sensSlider!: HTMLInputElement;
  private sensValEl!: HTMLElement;
  private telemetryEl!: HTMLElement;
  private qrContainer!: HTMLElement;
  private qrUrlEl!: HTMLElement;
  private openCtrlLink!: HTMLAnchorElement;
  private serverHintEl!: HTMLElement;
  private posBoxEl!: HTMLElement;
  private keysEl!: HTMLElement;
  private qrZoomModal: HTMLElement | null = null;
  private regionCtx!: RegionPhoneContext;

  private openState = false;
  private tracking = false;
  private demoMode = false;
  private demoCleanup: (() => void) | null = null;
  private stream: MediaStream | null = null;
  private rafId = 0;
  private lastVideoTime = -1;
  private lastCvStepMs = 0;

  private scanMode: ScanMode = 'body';
  private mount: CameraMount = 'facing';
  private syncCamera = true;
  private sensitivity = 1.15;
  private frozen = false;

  // Off-main-thread Body Pose Worker & Lap Calibration state
  private poseWorker: PoseWorkerClient | null = null;
  private poseLoading: Promise<void> | null = null;
  private poseError: string | null = null;
  private lastBodyEstimate: BodyScanEstimate | null = null;
  private lapCalStep: 0 | 1 | 2 = 0;
  private lapClick1: PointXY | null = null;
  private lastBodyAspect: BodyAspect | null = null;
  private lastBodyPhiDeg: number | null = null;
  private lastBodyZone = '';
  private autoPressMm = 10;
  private demoBodyPhaseRot = 0;
  private demoBodyPhaseTilt = 0;

  // Connectivity state
  private lanBaseUrl: string | null = null;
  private cloudPeerId: string | null = null;
  private hostPeer: any = null;
  private rtcConnected = false;
  private rtcConns = new Set<any>();
  private companionUrl = (() => {
    try {
      const saved = localStorage.getItem('sp2_companion_url')?.trim();
      if (saved) return saved;
    } catch {}
    if (
      typeof location !== 'undefined' &&
      location.protocol.startsWith('http') &&
      location.hostname !== 'localhost' &&
      location.hostname !== '127.0.0.1'
    ) {
      return new URL('./sonobody_phone_probe.html', location.href).href.split('?')[0].split('#')[0];
    }
    return DEFAULT_HOSTED_COMPANION_URL;
  })();
  private bc: BroadcastChannel | null = null;
  private sse: EventSource | null = null;

  // Sensor state
  private hasImu = false;
  private imuQuat = new THREE.Quaternion();
  private qTare = new THREE.Quaternion();
  private qImuFilter = new QuaternionSlerpFilter(2.8, 0.48, 2.0);
  private sensorSource = 'none';
  private grip: GripMode = 'body';
  private bodyRotOffset = 0;
  private bodyTiltOffset = 0;
  private bodyBeamRefYaw: number | null = null;
  private lastValidBodyYaw = 0;
  private imuCountWindow: number[] = [];
  private lastTareSeq = -1;
  private lastFreeze = false;
  private prevClutch = false;
  private spaceClutch = false;
  private keyDownFn: ((e: KeyboardEvent) => void) | null = null;
  private keyUpFn: ((e: KeyboardEvent) => void) | null = null;

  // WebXR ARCore 6-DoF + Webcam Hybrid Fusion state
  private xrActive = false;
  private xrMode: 'asis_pubis' | 'waist_tag' | null = null;
  private xrLastPktMs = 0;
  private xrClutchActive = false;
  private xrClutchStartTarget = new THREE.Vector3();
  private xrClutchOffsetModel = new THREE.Vector3();
  private xrLastTargetModel = new THREE.Vector3();
  private xrHasLastTarget = false;
  private xrSmoothedPressMm = 10;
  private xrPitchOffsetDeg: number | null = null;
  private xrRockOffsetDeg = 0;
  private xrLastCalKey = '';
  private xrCalWebcamRef: { hipPx: PointXY; pxPerM: number; tsSec: number } | null = null;
  private xrWebcamPelvisShiftModel = new THREE.Vector3();
  private xrWebcamFiducialOffsetModel = new THREE.Vector3();
  private xrHybridCamUsed = false;
  private xrHybridLastCamMs = 0;
  private xrLastRawTip: [number, number, number] | null = null;
  private xrLastRawQ: [number, number, number, number] | null = null;

  // 1280x720 ROI crop & optical yaw-drift fusion state
  private fullFrameCanvas: HTMLCanvasElement;
  private fullFrameCtx: CanvasRenderingContext2D;
  private lastMarkerCenterNative: PointXY | null = null;
  private roiUsedLastFrame = false;
  private lastFullArucoSearchMs = 0;
  private lastRoiArucoSearchMs = 0;
  private arucoMissStreak = 0;
  private lastTeleUpdateMs = 0;
  private lastTeleText = '';
  private _qRaw = new THREE.Quaternion();
  private _qRel = new THREE.Quaternion();
  private _eRel = new THREE.Euler();
  private _vNegX = new THREE.Vector3();
  private _vScreen = new THREE.Vector3();
  private _vBeam = new THREE.Vector3();
  private optYawRef: number | null = null;
  private arTagPrintModal: HTMLElement | null = null;

  // Fusion / reference & 60 Hz continuous damped surface state
  private markersDetected: DetectedMarker[] = [];
  private optOrigin: [number, number, number] | null = null;
  private lastOptPos: [number, number, number] | null = null;
  private optAngles = { rotate: 0, tilt: 0, rock: 0 };
  private optBaseAngles = { rotate: 0, tilt: 0, rock: 0 };
  private tareSurface = new THREE.Vector3();
  private tareNormal = new THREE.Vector3(0, 0, 1);
  private currentSurface = new THREE.Vector3();
  private currentNormal = new THREE.Vector3(0, 0, 1);
  private goalSurface = new THREE.Vector3();
  private goalNormal = new THREE.Vector3(0, 0, 1);
  private hasGoalSurface = false;
  private lastSmoothStepMs = 0;
  private frozenAngles = { rotate: 0, tilt: 0, rock: 0 };
  private hasTareSurface = false;
  private lastEmitPos = new THREE.Vector3();
  private lastEmitAng = { rotate: 0, tilt: 0, rock: 0 };
  private hasEmittedPose = false;

  private fx = new OneEuroFilter(0.85, 0.025);
  private fy = new OneEuroFilter(0.85, 0.025);
  private fz = new OneEuroFilter(0.85, 0.025);
  private fRot = new OneEuroFilter(1.25, 0.032);
  private fTilt = new OneEuroFilter(1.25, 0.032);
  private fRock = new OneEuroFilter(1.25, 0.032);
  private ray = new THREE.Raycaster();

  // v4.0 Unified Calibration, Transport Deduplication, Sensor Fusion & Capability Honesty
  private cameraIntrinsics: CameraIntrinsics = createDefaultUncalibratedIntrinsics('webcam:default', CAP_W, CAP_H);
  private baseCameraIntrinsics: CameraIntrinsics | null = null;
  private markerCalibration: MarkerPhysicalCalibration = createDefaultMarkerPhysicalCalibration();
  private packetDedup = new SequenceDeduplicator(32);
  private fusionEstimator = new MultimodalPoseEstimator({
    trackedTimeoutMs: 1200,
    maxPredictionHorizonMs: 750,
    heldTimeoutMs: 2500,
  });
  private sessionRecorder = new SessionRecorder();
  private recordingEnabled = false;
  private activeSessionId: string | null = null;
  private calibrationRevision = 1;
  private capabilities: CapabilityReport | null = null;
  private fusionBadgeEl: HTMLElement | null = null;
  private depthCapabilityBadgeEl: HTMLElement | null = null;
  private lastInvalidCalNoticeMs = 0;
  private lastImuMs = 0;
  private lastOnboardingState: OnboardingStatePacket | null = null;
  private lastOnboardingMs = 0;
  private phoneLinked = false;
  private phoneLegacyOutdated = false;
  private xrRecalPending = false;
  private xrClearedCalCoords = '';
  private xrLastRawCoords = '';
  private lastHeartbeatSentMs = 0;
  private linkWatchdogTimer: number | null = null;
  private visionBadgeEls: {
    face: HTMLElement | null;
    hand: HTMLElement | null;
    aruco: HTMLElement | null;
    imu: HTMLElement | null;
    mode: HTMLElement | null;
    fallback: HTMLElement | null;
  } = { face: null, hand: null, aruco: null, imu: null, mode: null, fallback: null };
  private onboardEls: {
    card: HTMLElement | null;
    stepLink: HTMLElement | null;
    stepImu: HTMLElement | null;
    stepTare: HTMLElement | null;
    stepMode: HTMLElement | null;
    stepCal: HTMLElement | null;
    next: HTMLElement | null;
    alert: HTMLElement | null;
    recalBtn: HTMLButtonElement | null;
  } = {
    card: null,
    stepLink: null,
    stepImu: null,
    stepTare: null,
    stepMode: null,
    stepCal: null,
    next: null,
    alert: null,
    recalBtn: null,
  };

  private setTelemetry(text: string, force = false): void {
    const now = performance.now();
    if (text === this.lastTeleText) return;
    if (!force && now - this.lastTeleUpdateMs < 80) return;
    this.lastTeleText = text;
    this.lastTeleUpdateMs = now;
    this.telemetryEl.textContent = text;
  }

  private refreshFusionStatusBadge(): void {
    const st = this.fusionEstimator.getState();
    if (!this.fusionBadgeEl) return;
    if (st !== 'UNINITIALISED') {
      this.fusionBadgeEl.textContent = `STATE: ${st}`;
      this.fusionBadgeEl.className = `pp-fusion-badge st-${st.toLowerCase()}`;
      return;
    }
    const ob = this.lastOnboardingState;
    const staleMs = this.phoneLinked ? performance.now() - Math.max(this.lastOnboardingMs, this.lastImuMs) : 0;
    if (this.phoneLinked && staleMs > 2300) {
      this.fusionBadgeEl.textContent = 'PHONE: LINK LOST';
      this.fusionBadgeEl.className = 'pp-fusion-badge st-lost';
    } else if (this.xrRecalPending) {
      this.fusionBadgeEl.textContent = 'PHONE: RECAL REQ';
      this.fusionBadgeEl.className = 'pp-fusion-badge st-degraded';
    } else if (this.phoneLinked && ob?.step === 'S7_READY') {
      const modeTag = ob.showcaseMode ? 'SHOWCASE' : '6-DoF';
      this.fusionBadgeEl.textContent = `PHONE: READY (${modeTag})`;
      this.fusionBadgeEl.className = 'pp-fusion-badge st-tracked';
    } else if (this.phoneLinked) {
      const stepLabel = ob?.step ?? (this.phoneLegacyOutdated ? 'LEGACY_V1' : 'LINKED');
      this.fusionBadgeEl.textContent = `PHONE: SETUP (${stepLabel})`;
      this.fusionBadgeEl.className = 'pp-fusion-badge st-degraded';
    } else {
      this.fusionBadgeEl.textContent = 'PHONE: NOT LINKED';
      this.fusionBadgeEl.className = 'pp-fusion-badge st-uninitialised';
    }
  }

  private renderOnboardingCard(): void {
    const els = this.onboardEls;
    if (!els.card) return;
    const ob = this.lastOnboardingState;
    const setChip = (el: HTMLElement | null, label: string, tone: 'ok' | 'warn' | 'err' | 'off') => {
      if (!el) return;
      el.textContent = label;
      el.className = `pp-ob-chip ${tone}`;
    };

    const staleMs = this.phoneLinked ? performance.now() - Math.max(this.lastOnboardingMs, this.lastImuMs) : 0;
    const linkLost = this.phoneLinked && staleMs > 2300;
    const linkOk = this.phoneLinked && !linkLost;

    if (linkLost) {
      setChip(els.stepLink, '1 Link ✗', 'err');
    } else if (linkOk) {
      setChip(els.stepLink, '1 Link ✓', 'ok');
    } else {
      setChip(els.stepLink, '1 Link ⏳', 'off');
    }

    if (ob?.imuLive) {
      setChip(els.stepImu, `2 IMU ${Math.round(ob.imuHz || 0)}Hz ✓`, 'ok');
    } else if (linkOk) {
      setChip(els.stepImu, '2 IMU ⏳', 'warn');
    } else {
      setChip(els.stepImu, '2 IMU ⏳', 'off');
    }

    if (ob?.tared) {
      setChip(els.stepTare, '3 Tare ✓', 'ok');
    } else if (ob?.imuLive) {
      setChip(els.stepTare, '3 Tare ⏳', 'warn');
    } else {
      setChip(els.stepTare, '3 Tare ⏳', 'off');
    }

    if (ob?.showcaseMode) {
      setChip(els.stepMode, '4 Showcase ✓', 'ok');
    } else if (ob?.xrActive) {
      setChip(els.stepMode, '4 6-DoF AR ✓', 'ok');
    } else if (ob?.tared) {
      setChip(els.stepMode, ob.platform === 'ios' ? '4 Showcase ⏳' : '4 AR / Showcase ⏳', 'warn');
    } else {
      setChip(els.stepMode, '4 Mode ⏳', 'off');
    }

    if (this.xrRecalPending || ob?.errors?.some((e) => e.code === 'RECALIBRATE_REQUIRED')) {
      setChip(els.stepCal, '5 Cal !', 'err');
    } else if (ob?.calValid || ob?.step === 'S7_READY') {
      const calTxt = ob.showcaseMode
        ? '5 Showcase ✓'
        : `5 Cal ${(ob.calDistanceM ? `${(ob.calDistanceM * 100).toFixed(0)}cm ` : '')}✓`;
      setChip(els.stepCal, calTxt, 'ok');
    } else if (ob?.xrActive) {
      setChip(els.stepCal, `5 Cal ${ob.calStep || 0}/2`, 'warn');
    } else {
      setChip(els.stepCal, '5 Cal ⏳', 'off');
    }

    if (els.next) {
      if (linkLost) {
        els.next.textContent = 'Next: Restore phone tab focus or re-scan QR code.';
      } else if (!this.phoneLinked) {
        els.next.textContent = 'Next: Open phone QR on mobile and allow Motion sensors.';
      } else if (this.phoneLegacyOutdated) {
        els.next.textContent = 'Next: Reload phone companion page to Protocol v2.';
      } else if (ob?.step === 'S7_READY') {
        els.next.textContent = ob.showcaseMode
          ? 'Ready: Showcase IMU + Compression Slider + Webcam Fusion active.'
          : 'Ready: WebXR 6-DoF AR + Webcam + IMU active.';
      } else if (ob?.step === 'S6_CAL') {
        els.next.textContent = `Next: Tap ${this.regionCtx.tap1Label} → ${this.regionCtx.tap2Label} on phone.`;
      } else if (ob?.step === 'S5_XR') {
        els.next.textContent = ob.platform === 'ios'
          ? 'Next: Confirm iOS Showcase mode on phone.'
          : 'Next: Enable Local 6-DoF AR or confirm Showcase mode on phone.';
      } else if (ob?.step === 'S4_TARE') {
        els.next.textContent = 'Next: Hold phone steady 1 s and tap Tare on phone.';
      } else if (ob?.step === 'S3_MOTION') {
        els.next.textContent = 'Next: Tap Enable Motion Sensors on phone.';
      } else {
        els.next.textContent = `Onboarding step: ${ob?.step ?? 'Handshake'}`;
      }
    }

    if (els.alert) {
      let alertMsg = '';
      if (this.phoneLegacyOutdated) {
        alertMsg = 'Phone app outdated — reload phone page';
      } else if (linkLost) {
        alertMsg = 'Phone link lost (> 2.5 s) — check phone screen or Wi-Fi';
      } else if (this.xrRecalPending) {
        alertMsg = `Re-calibration required for ${this.regionCtx.region} (${this.regionCtx.side}) — complete 2-pt calibration on phone.`;
      } else if (ob?.errors && ob.errors.length > 0) {
        alertMsg = ob.errors.map((e) => e.msg).join(' · ');
      }
      if (alertMsg) {
        els.alert.hidden = false;
        els.alert.textContent = `⚠️ ${alertMsg}`;
      } else {
        els.alert.hidden = true;
        els.alert.textContent = '';
      }
    }
  }

  private updateVisionBadges(est: BodyScanEstimate | null, xrLive: boolean): void {
    const els = this.visionBadgeEls;
    const setBadge = (el: HTMLElement | null, label: string, tone: 'ok' | 'warn' | 'off') => {
      if (!el) return;
      el.textContent = label;
      el.className = `pp-vbadge ${tone}`;
    };

    if (est?.headPose || est?.nasionPx) {
      setBadge(els.face, 'Face ✓', 'ok');
    } else if (est?.visionBudgetDegraded) {
      setBadge(els.face, 'Face ✗ (>45ms)', 'warn');
    } else {
      setBadge(els.face, 'Face ✗', 'off');
    }

    if ((est?.handConfidence ?? 0) > 0.35 && est?.fingertipPx?.index) {
      setBadge(els.hand, 'Hand ✓', 'ok');
    } else if (est?.visionBudgetDegraded) {
      setBadge(els.hand, 'Hand ✗ (>45ms)', 'warn');
    } else {
      setBadge(els.hand, 'Hand ✗', 'off');
    }

    const arucoSt = est?.arucoState ?? 'lost';
    setBadge(
      els.aruco,
      `ArUco ${arucoSt}`,
      arucoSt === 'frontal' ? 'ok' : (arucoSt === 'edge_on' || arucoSt === 'single') ? 'warn' : 'off',
    );

    const imuLive = this.hasImu && (performance.now() - this.lastImuMs < 1500);
    setBadge(els.imu, imuLive ? 'Phone IMU live' : 'Phone IMU stale', imuLive ? 'ok' : 'off');

    if (xrLive) {
      setBadge(els.mode, '6-DoF live', 'ok');
    } else if (this.xrActive) {
      setBadge(els.mode, '6-DoF stale', 'warn');
    } else if (est?.probeSource === 'aruco') {
      setBadge(els.mode, 'Mode: ArUco+Cam', 'ok');
    } else if (est?.probeSource === 'hold') {
      setBadge(els.mode, 'Mode: IMU Carry', 'warn');
    } else if (est?.probeSource === 'hand') {
      setBadge(els.mode, 'Mode: Hand+Cam', 'warn');
    } else {
      setBadge(els.mode, imuLive ? 'Mode: IMU Only' : 'Mode: Cam Idle', imuLive ? 'warn' : 'off');
    }

    if (els.fallback) {
      const reason = est?.fallbackReason ?? (est?.visionBudgetDegraded ? 'Frame budget > 45ms → degraded to Pose-only' : null);
      if (reason) {
        els.fallback.hidden = false;
        els.fallback.textContent = `ℹ ${reason}`;
      } else {
        els.fallback.hidden = true;
        els.fallback.textContent = '';
      }
    }
  }

  constructor(drawerEl: HTMLElement, cb: TrackerCallbacks) {
    this.drawer = drawerEl;
    this.cb = cb;
    this.room = getRoomCode();
    this.cameraIntrinsics = loadCameraIntrinsicsFromStorage('webcam:default') ?? this.cameraIntrinsics;
    this.baseCameraIntrinsics = this.cameraIntrinsics.calibrated ? this.cameraIntrinsics : null;
    this.markerCalibration = loadMarkerCalibrationFromStorage('default') ?? this.markerCalibration;
    void probeCapabilities().then((rep) => {
      this.capabilities = rep;
      if (this.depthCapabilityBadgeEl) {
        this.depthCapabilityBadgeEl.textContent = `Depth: ${rep.depthSensing.provenance} (6-DoF via WebXR VIO / PnP)`;
      }
    }).catch(() => {});

    this.regionCtx = {
      region: 'neck_bp',
      side: 'right',
      skin: cb.skin,
      podWorldOffset: new THREE.Vector3(0.0, 0.410, -0.005),
      podCenter: new THREE.Vector3(-0.085, 0.410, -0.005),
      presetId: 'isb',
      presetShort: 'ISB',
      postureTitle: 'Head Turned 30°–45° Contralaterally',
      postureSteps: 'Turn head 30°–45° away from scanned neck and depress shoulder gently before calibrating WebXR 6-DoF VIO.',
      nonNeutral: true,
      tap1Label: 'Sternal Notch',
      tap2Label: 'Right Acromion',
      calWorld1: MODEL_STERNAL_WORLD.clone(),
      calWorld2: MODEL_ACROMION_WORLD_R.clone(),
      tagHint: '3.5 cm sternum/clavicle tag',
    };
    this.fusionEstimator.setRegionAndSide(this.regionCtx.region, this.regionCtx.side);

    this.captureCanvas = document.createElement('canvas');
    this.captureCanvas.width = POSE_W;
    this.captureCanvas.height = POSE_H;
    this.capCtx = this.captureCanvas.getContext('2d', { willReadFrequently: true })!;

    this.fullFrameCanvas = document.createElement('canvas');
    this.fullFrameCanvas.width = CAP_W;
    this.fullFrameCanvas.height = CAP_H;
    this.fullFrameCtx = this.fullFrameCanvas.getContext('2d', { willReadFrequently: true })!;

    this.roiCanvas = document.createElement('canvas');
    this.roiCanvas.width = ROI_SZ;
    this.roiCanvas.height = ROI_SZ;
    this.roiCtx = this.roiCanvas.getContext('2d', { willReadFrequently: true })!;

    this.buildDrawer();
    this.fusionBadgeEl = this.drawer.querySelector('#ppFusionStateBadge');
    this.depthCapabilityBadgeEl = this.drawer.querySelector('#ppDepthCapBadge');
    this.refreshFusionStatusBadge();
    this.renderOnboardingCard();
    this.video = this.drawer.querySelector('#ppVideo') as HTMLVideoElement;
    this.preview = this.drawer.querySelector('#ppPreview') as HTMLCanvasElement;
    this.pCtx = this.preview.getContext('2d')!;
    try {
      if (localStorage.getItem('sp2_flip_lr') === '1') {
        this.bodyMapper.setFlipLR(true);
        this.btnFlipLr.classList.add('on');
      }
    } catch {}
    this.bindEvents();
    this.setupLocalChannels();
    this.refreshQR();
    this.linkWatchdogTimer = window.setInterval(() => {
      if (!this.phoneLinked) return;
      const nowMs = performance.now();
      const staleMs = nowMs - Math.max(this.lastOnboardingMs, this.lastImuMs);
      if (staleMs > 2300) {
        this.renderOnboardingCard();
        this.refreshFusionStatusBadge();
      } else {
        this.maybeSendHostHeartbeat(nowMs);
      }
    }, 400);
  }

  private buildDrawer(): void {
    this.drawer.innerHTML = `
      <div class="pp-head">
        <div>
          <b>📱 Smart Probe</b>
          <span class="pp-room">ROOM ${this.room}</span>
          <span id="ppFusionStateBadge" class="pp-fusion-badge st-uninitialised">PHONE: NOT LINKED</span>
        </div>
        <div class="pp-head-tools">
          <div id="ppModeSeg" class="pp-mode-seg" role="group" aria-label="Tracking Mode">
            <button id="ppModeBodyBtn" type="button" class="chip on" title="Track your own upper body or hip on webcam">🧍 Body Scan</button>
            <button id="ppModeDeskBtn" type="button" class="chip" title="Track dual ArUco markers flat above a desk">🖥 Desk</button>
          </div>
          <button id="ppHideBtn" type="button" class="chip" title="Hide webcam &amp; phone panel while keeping active tracking running">▾ Hide Panel</button>
          <button id="ppClose" class="pp-x" title="Switch to Controls tab">✕</button>
        </div>
      </div>
      <div class="pp-grid">
        <div class="pp-cam-col">
          <div class="pp-view">
            <video id="ppVideo" playsinline muted autoplay style="position:absolute;width:1px;height:1px;opacity:0;pointer-events:none"></video>
            <canvas id="ppPreview" width="320" height="240"></canvas>
            <div id="ppTelemetry" class="pp-tele">Camera stopped · Aim webcam at your Right Neck / Shoulder</div>
          </div>
          <div id="ppPosBox" class="pp-pos-box warn">
            <b>📋 Pre-Scan Position (ISB · Right): Head Turned 30°–45° Contralaterally</b>
            <div>Turn head 30°–45° away from scanned neck and depress shoulder gently before calibrating WebXR 6-DoF VIO.</div>
            <div class="pp-cal-guide">🚀 WebXR 6-DoF VIO Cal: Tap 1 Sternal Notch → Tap 2 Right Acromion</div>
          </div>
          <div id="ppDepthCapBadge" class="pp-keys" style="margin-top:4px;color:#8fd3ff">Depth: unavailable (6-DoF via WebXR VIO / PnP · model-driven anatomy)</div>
          <div id="ppVisionBadges" class="pp-vision-badges" aria-label="Vision & Tracking Sensors">
            <span id="ppBadgeFace" class="pp-vbadge off">Face ✗</span>
            <span id="ppBadgeHand" class="pp-vbadge off">Hand ✗</span>
            <span id="ppBadgeAruco" class="pp-vbadge off">ArUco lost</span>
            <span id="ppBadgeImu" class="pp-vbadge off">Phone IMU stale</span>
            <span id="ppBadgeMode" class="pp-vbadge off">Mode: Cam Idle</span>
          </div>
          <div id="ppFallbackReason" class="pp-fallback-reason" hidden></div>
          <div id="ppOnboardCard" class="pp-onboard-card">
            <div class="pp-ob-head">
              <b>📲 Phone Companion Setup Checklist</b>
              <button id="ppRecalBtn" type="button" class="chip" title="Force phone 2-point re-calibration">🔄 Request Re-Cal</button>
            </div>
            <div class="pp-ob-steps">
              <span id="ppStepLink" class="pp-ob-chip off">1 Link ⏳</span>
              <span id="ppStepImu" class="pp-ob-chip off">2 IMU ⏳</span>
              <span id="ppStepTare" class="pp-ob-chip off">3 Tare ⏳</span>
              <span id="ppStepMode" class="pp-ob-chip off">4 Mode ⏳</span>
              <span id="ppStepCal" class="pp-ob-chip off">5 Cal ⏳</span>
            </div>
            <div id="ppOnboardNext" class="pp-ob-next">Next: Open phone QR on mobile and allow Motion sensors.</div>
            <div id="ppOnboardAlert" class="pp-ob-alert" hidden></div>
          </div>
          <div class="pp-actions">
            <button id="ppCamBtn" class="chip on">📷 Start Body Cam</button>
            <button id="ppDemoBtn" class="chip">🧪 Demo Body</button>
            <button id="ppLockSkelBtn" class="chip" title="Freeze synthesized body skeleton in place once aligned so body anatomy never shifts while scanning [L]">🔒 Lock Skeleton</button>
            <button id="ppLapCalBtn" class="chip" title="Optional 2-click anatomical landmark calibration for close-up webcam view">📍 Calibrate 2-Pt</button>
            <button id="ppTareBtn" class="chip">🎯 Tare [T]</button>
          </div>
          <div class="pp-opts">
            <button id="ppMountBtn" class="chip">Facing Me (Mirror)</button>
            <button id="ppFlipLrBtn" class="chip" title="Swap Left/Right camera side if your webcam driver pre-mirrors video">⇄ Swap Cam L/R</button>
            <button id="ppAspectBtn" type="button" class="chip" title="Auto-detect Anterior/Lateral/Posterior body orientation or lock a specific aspect">🧭 Aspect: Auto</button>
            <label class="pp-sync"><input id="ppSyncCam" type="checkbox" checked /> Sync 3D View</label>
            <label class="pp-sens">
              <span>Sens</span>
              <input id="ppSens" type="range" min="0.5" max="2.5" step="0.05" value="1.15" />
              <em id="ppSensVal">1.15×</em>
            </label>
          </div>
          <p id="ppKeys" class="pp-keys">Hold phone charging-port against your <b>Right Neck / Shoulder</b> (screen up/out) · <b>L</b> Lock Skeleton · <b>Space</b> Clutch · <b>T</b> Tare</p>
        </div>
        <div class="pp-qr-col">
          <div id="ppQrBox" class="pp-qr-box"></div>
          <div id="ppQrUrl" class="pp-qr-url"></div>
          <div class="pp-qr-btns">
            <a id="ppOpenLink" class="chip" target="_blank" rel="noopener">Open Phone Screen ↗</a>
            <button id="ppCloudBtn" class="chip">🌐 Cloud WebRTC QR</button>
            <button id="ppPrintArTagBtn" type="button" class="chip">🏷 3.5 cm AR Tag</button>
            <button id="ppPrintRigSvgBtn" type="button" class="chip" title="Download dimensioned multi-marker print template (100 mm scale bar)">📐 Marker Rig SVG</button>
            <button id="ppRecBtn" type="button" class="chip" title="Opt-in local trajectory telemetry recording (no raw video)">⏺ Rec Log</button>
          </div>
          <p id="ppServerHint" class="pp-hint"></p>
        </div>
      </div>
    `;
    this.btnModeBody = this.drawer.querySelector('#ppModeBodyBtn') as HTMLButtonElement;
    this.btnModeDesk = this.drawer.querySelector('#ppModeDeskBtn') as HTMLButtonElement;
    this.btnCam = this.drawer.querySelector('#ppCamBtn') as HTMLButtonElement;
    this.btnDemo = this.drawer.querySelector('#ppDemoBtn') as HTMLButtonElement;
    this.btnLockSkel = this.drawer.querySelector('#ppLockSkelBtn') as HTMLButtonElement;
    this.btnLapCal = this.drawer.querySelector('#ppLapCalBtn') as HTMLButtonElement;
    this.btnTare = this.drawer.querySelector('#ppTareBtn') as HTMLButtonElement;
    this.btnMount = this.drawer.querySelector('#ppMountBtn') as HTMLButtonElement;
    this.btnFlipLr = this.drawer.querySelector('#ppFlipLrBtn') as HTMLButtonElement;
    this.btnAspect = this.drawer.querySelector('#ppAspectBtn') as HTMLButtonElement;
    this.btnCloud = this.drawer.querySelector('#ppCloudBtn') as HTMLButtonElement;
    this.chkSyncCam = this.drawer.querySelector('#ppSyncCam') as HTMLInputElement;
    this.sensSlider = this.drawer.querySelector('#ppSens') as HTMLInputElement;
    this.sensValEl = this.drawer.querySelector('#ppSensVal') as HTMLElement;
    this.telemetryEl = this.drawer.querySelector('#ppTelemetry') as HTMLElement;
    this.posBoxEl = this.drawer.querySelector('#ppPosBox') as HTMLElement;
    this.keysEl = this.drawer.querySelector('#ppKeys') as HTMLElement;
    this.qrContainer = this.drawer.querySelector('#ppQrBox') as HTMLElement;
    this.qrUrlEl = this.drawer.querySelector('#ppQrUrl') as HTMLElement;
    this.openCtrlLink = this.drawer.querySelector('#ppOpenLink') as HTMLAnchorElement;
    this.serverHintEl = this.drawer.querySelector('#ppServerHint') as HTMLElement;
    this.visionBadgeEls = {
      face: this.drawer.querySelector('#ppBadgeFace'),
      hand: this.drawer.querySelector('#ppBadgeHand'),
      aruco: this.drawer.querySelector('#ppBadgeAruco'),
      imu: this.drawer.querySelector('#ppBadgeImu'),
      mode: this.drawer.querySelector('#ppBadgeMode'),
      fallback: this.drawer.querySelector('#ppFallbackReason'),
    };
    this.onboardEls = {
      card: this.drawer.querySelector('#ppOnboardCard'),
      stepLink: this.drawer.querySelector('#ppStepLink'),
      stepImu: this.drawer.querySelector('#ppStepImu'),
      stepTare: this.drawer.querySelector('#ppStepTare'),
      stepMode: this.drawer.querySelector('#ppStepMode'),
      stepCal: this.drawer.querySelector('#ppStepCal'),
      next: this.drawer.querySelector('#ppOnboardNext'),
      alert: this.drawer.querySelector('#ppOnboardAlert'),
      recalBtn: this.drawer.querySelector('#ppRecalBtn') as HTMLButtonElement | null,
    };
    if (this.onboardEls.recalBtn) {
      this.onboardEls.recalBtn.onclick = () => {
        this.xrRecalPending = true;
        this.xrClearedCalCoords = this.xrLastRawCoords;
        this.sendRecalibrateRequired('manual_recal', 'Desktop requested 2-point re-calibration.');
        this.renderOnboardingCard();
        this.refreshFusionStatusBadge();
      };
    }
  }

  private setSkeletonLockUI(locked: boolean): void {
    this.bodyMapper.setSkeletonFrozen(locked);
    if (this.btnLockSkel) {
      this.btnLockSkel.classList.toggle('on', locked);
      this.btnLockSkel.textContent = locked ? '🔒 Skeleton Locked' : '🔒 Lock Skeleton';
    }
  }

  private previewClickToRaw(offsetX: number, offsetY: number): PointXY {
    const rect = this.preview.getBoundingClientRect();
    const w = rect.width || this.preview.width;
    const h = rect.height || this.preview.height;
    const nx = Math.max(0, Math.min(1, offsetX / w));
    const ny = Math.max(0, Math.min(1, offsetY / h));
    const { w: srcW, h: srcH } = this.getSourceDims();
    const rawX = (this.scanMode === 'body' && this.mount === 'facing') ? (1 - nx) * srcW : nx * srcW;
    return { x: rawX, y: ny * srcH };
  }

  private updateModeUI(): void {
    const isBody = this.scanMode === 'body';
    this.btnModeBody.classList.toggle('on', isBody);
    this.btnModeDesk.classList.toggle('on', !isBody);
    if (!this.tracking) {
      this.btnCam.textContent = isBody ? '📷 Start Body Cam' : '📷 Start Webcam';
      this.btnDemo.textContent = isBody ? '🧪 Demo Body' : '🧪 Demo Phone';
    }
    this.btnLockSkel.hidden = !isBody;
    this.btnLapCal.hidden = !isBody;
    this.btnAspect.hidden = !isBody;
  }

  private bindEvents(): void {
    this.drawer.addEventListener('pointerdown', (e) => e.stopPropagation());
    this.drawer.addEventListener('wheel', (e) => e.stopPropagation());

    (this.drawer.querySelector('#ppClose') as HTMLButtonElement).onclick = () => this.setOpen(false);
    this.btnModeBody.onclick = () => this.setScanMode('body');
    this.btnModeDesk.onclick = () => this.setScanMode('desk');
    this.btnCam.onclick = () => {
      if (this.tracking && !this.demoMode) this.stopTracking();
      else void this.startWebcam();
    };
    this.btnDemo.onclick = () => {
      if (this.tracking && this.demoMode) this.stopTracking();
      else if (this.scanMode === 'body') void this.startDemoBody();
      else void this.startDemoPhone();
    };
    this.btnLockSkel.onclick = () => {
      const next = !this.bodyMapper.isSkeletonFrozen();
      this.setSkeletonLockUI(next);
    };
    this.btnLapCal.onclick = () => {
      if (this.bodyMapper.hasLapCalibration() || this.lapCalStep > 0) {
        this.bodyMapper.clearLapCalibration();
        this.lapCalStep = 0;
        this.lapClick1 = null;
        this.btnLapCal.textContent = '📍 Calibrate 2-Pt';
        this.btnLapCal.classList.remove('on');
        this.preview.style.cursor = '';
      } else {
        this.lapCalStep = 1;
        this.lapClick1 = null;
        this.btnLapCal.textContent = `Click ${this.regionCtx.tap1Label}…`;
        this.btnLapCal.classList.add('on');
        this.preview.style.cursor = 'crosshair';
      }
    };
    this.preview.addEventListener('click', (e) => {
      if (this.lapCalStep === 0) return;
      const pt = this.previewClickToRaw(e.offsetX, e.offsetY);
      if (this.lapCalStep === 1) {
        this.lapClick1 = pt;
        this.lapCalStep = 2;
        this.btnLapCal.textContent = `Click ${this.regionCtx.tap2Label}…`;
      } else if (this.lapCalStep === 2 && this.lapClick1) {
        const { w: srcW, h: srcH } = this.getSourceDims();
        this.bodyMapper.setLapCalibration(this.lapClick1, pt, srcW, srcH);
        this.lapCalStep = 0;
        this.lapClick1 = null;
        this.btnLapCal.textContent = '✕ Clear 2-Pt Cal';
        this.btnLapCal.classList.add('on');
        this.preview.style.cursor = '';
      }
    });

    this.qrContainer.addEventListener('click', () => {
      if (this.qrContainer.classList.contains('is-setup')) return;
      this.openQrZoomModal();
    });

    this.btnTare.onclick = () => this.tare();
    this.btnMount.onclick = () => {
      this.mount = this.mount === 'facing' ? 'overhead' : 'facing';
      this.btnMount.textContent = this.mount === 'facing' ? 'Facing Me (Mirror)' : 'External Overhead';
      if (this.lastOptPos) this.optOrigin = [...this.lastOptPos];
      this.captureCurrentSurfaceAsTare();
    };
    this.btnFlipLr.onclick = () => {
      const next = !this.bodyMapper.getFlipLR();
      this.bodyMapper.setFlipLR(next);
      this.btnFlipLr.classList.toggle('on', next);
      try { localStorage.setItem('sp2_flip_lr', next ? '1' : '0'); } catch {}
      this.lastBodyAspect = null;
    };
    const ASPECT_ORDER: AspectOverride[] = ['auto', 'ANTERIOR', 'LATERAL', 'POSTERIOR'];
    this.btnAspect.onclick = () => {
      const cur = this.bodyMapper.getAspectOverride();
      const next = ASPECT_ORDER[(ASPECT_ORDER.indexOf(cur) + 1) % ASPECT_ORDER.length];
      this.bodyMapper.setAspectOverride(next);
      this.btnAspect.textContent =
        next === 'auto'
          ? '🧭 Aspect: Auto'
          : next === 'ANTERIOR'
            ? '🧭 Anterior'
            : next === 'LATERAL'
              ? '🧭 Lateral'
              : '🧭 Posterior';
      this.btnAspect.classList.toggle('on', next !== 'auto');
      if (next !== 'auto') {
        this.lastBodyAspect = next;
        if (this.syncCamera) {
          const cp = aspectCameraPose(next, this.regionCtx.region, this.regionCtx.side, this.regionCtx.podWorldOffset);
          this.cb.onBodyAspectChanged?.(next, cp.pos, cp.target);
        }
      } else {
        this.lastBodyAspect = null;
      }
    };
    this.chkSyncCam.onchange = () => {
      this.syncCamera = this.chkSyncCam.checked;
    };
    this.sensSlider.oninput = () => {
      this.sensitivity = Number(this.sensSlider.value);
      this.sensValEl.textContent = `${this.sensitivity.toFixed(2)}×`;
    };
    this.btnCloud.onclick = () => { void this.enableCloudWebRTC(); };
    const printTagBtn = this.drawer.querySelector('#ppPrintArTagBtn') as HTMLButtonElement | null;
    if (printTagBtn) printTagBtn.onclick = () => this.openArTagPrintModal();
    const printRigBtn = this.drawer.querySelector('#ppPrintRigSvgBtn') as HTMLButtonElement | null;
    if (printRigBtn) printRigBtn.onclick = () => this.downloadMultiMarkerAccessorySvg();
    const recBtn = this.drawer.querySelector('#ppRecBtn') as HTMLButtonElement | null;
    if (recBtn) {
      recBtn.onclick = () => {
        if (!this.recordingEnabled) {
          this.setSessionRecording(true);
          recBtn.textContent = '⬇ Export Log';
          recBtn.classList.add('on');
        } else {
          const jsonStr = this.exportSessionRecordingJson();
          const blob = new Blob([jsonStr], { type: 'application/json' });
          const u = URL.createObjectURL(blob);
          const a = document.createElement('a');
          a.href = u;
          a.download = `sonobody_tracking_${this.room}.json`;
          document.body.appendChild(a);
          a.click();
          a.remove();
          setTimeout(() => URL.revokeObjectURL(u), 2000);
          this.setSessionRecording(false);
          recBtn.textContent = '⏺ Rec Log';
          recBtn.classList.remove('on');
        }
      };
    }

    this.keyDownFn = (e: KeyboardEvent) => {
      if (e.target && ['INPUT', 'TEXTAREA'].includes((e.target as HTMLElement).tagName)) return;
      if (e.code === 'Space' && this.tracking) {
        e.preventDefault();
        this.setClutchState(true);
      } else if ((e.key === 't' || e.key === 'T') && (this.tracking || this.hasImu)) {
        this.tare();
      } else if ((e.key === 'l' || e.key === 'L') && this.scanMode === 'body' && (this.tracking || this.lastBodyEstimate)) {
        this.setSkeletonLockUI(!this.bodyMapper.isSkeletonFrozen());
      } else if (e.key === 'Escape') {
        if (this.qrZoomModal && !this.qrZoomModal.hidden) this.qrZoomModal.hidden = true;
        if (this.arTagPrintModal && !this.arTagPrintModal.hidden) this.arTagPrintModal.hidden = true;
      }
    };
    this.keyUpFn = (e: KeyboardEvent) => {
      if (e.code === 'Space' && this.spaceClutch) {
        this.setClutchState(false, true);
      }
    };
    window.addEventListener('keydown', this.keyDownFn);
    window.addEventListener('keyup', this.keyUpFn);
  }

  private openQrZoomModal(): void {
    const url = this.getPairingUrl();
    if (!this.qrZoomModal) {
      const m = document.createElement('div');
      m.id = 'ppQrZoomModal';
      m.className = 'pp-qr-zoom-modal';
      m.addEventListener('click', () => { m.hidden = true; });
      document.body.appendChild(m);
      this.qrZoomModal = m;
    }
    this.qrZoomModal.innerHTML = `
      <div class="pp-qr-zoom-card" onclick="event.stopPropagation()">
        <div class="pp-qr-zoom-head">
          <b>📱 Scan to Pair USG Phone Probe</b>
          <span class="pp-room">ROOM ${this.room}</span>
        </div>
        <div class="pp-qr-zoom-svg">${renderQRCodeSVG(url, 300)}</div>
        <p class="pp-qr-zoom-tip">Scan with your phone's Camera app or tap <b>📷 Scan Laptop QR</b> inside the Phone Probe · Or enter Room Code <b>${this.room}</b></p>
        <button id="ppQrZoomClose" type="button" class="chip on">✕ Close Enlarged QR</button>
      </div>
    `;
    const closeBtn = this.qrZoomModal.querySelector('#ppQrZoomClose') as HTMLButtonElement | null;
    if (closeBtn) closeBtn.onclick = () => { if (this.qrZoomModal) this.qrZoomModal.hidden = true; };
    this.qrZoomModal.hidden = false;
  }

  private openArTagPrintModal(): void {
    if (!this.arTagPrintModal) {
      const m = document.createElement('div');
      m.id = 'ppArTagModal';
      m.className = 'pp-qr-zoom-modal';
      m.addEventListener('click', () => { m.hidden = true; });
      document.body.appendChild(m);
      this.arTagPrintModal = m;
    }
    this.arTagPrintModal.innerHTML = `
      <div class="pp-qr-zoom-card" onclick="event.stopPropagation()">
        <div class="pp-qr-zoom-head">
          <b>🏷 Mode B Moving-Hips AR Tag</b>
          <span class="pp-room">3.5 × 3.5 cm</span>
        </div>
        <div id="ppArTagHost" style="display:flex;justify-content:center;padding:12px;background:#fff;border-radius:10px;border:1px dashed #64748b"></div>
        <p class="pp-qr-zoom-tip">Print at <b>100% actual size</b> (verify 3.5 cm square), then clip upright on waistband above <b>Right ASIS</b>. Top chevron points cranially.</p>
        <div style="display:flex;gap:8px;justify-content:center">
          <button id="ppArTagPrint" type="button" class="chip on">🖨 Print Tag</button>
          <button id="ppArTagClose" type="button" class="chip">✕ Close</button>
        </div>
      </div>
    `;
    const host = this.arTagPrintModal.querySelector('#ppArTagHost') as HTMLElement;
    const sz = 512;
    const c = document.createElement('canvas');
    c.width = sz;
    c.height = sz;
    c.style.width = '3.5cm';
    c.style.height = '3.5cm';
    c.style.border = '1px solid #475569';
    const ctx = c.getContext('2d')!;
    ctx.fillStyle = MARKER_LIGHT_HEX;
    ctx.fillRect(0, 0, sz, sz);
    const margin = Math.round(sz * 0.06);
    ctx.strokeStyle = '#000000';
    ctx.lineWidth = Math.max(3, Math.round(sz * 0.025));
    ctx.strokeRect(margin, margin, sz - 2 * margin, sz - 2 * margin);
    const cornerSz = Math.round(sz * 0.14);
    const drawCorner = (cx: number, cy: number, filled: boolean) => {
      ctx.fillStyle = '#000000';
      ctx.fillRect(cx, cy, cornerSz, cornerSz);
      ctx.fillStyle = MARKER_LIGHT_HEX;
      ctx.fillRect(cx + Math.round(cornerSz * 0.24), cy + Math.round(cornerSz * 0.24), Math.round(cornerSz * 0.52), Math.round(cornerSz * 0.52));
      if (filled) {
        ctx.fillStyle = '#000000';
        ctx.fillRect(cx + Math.round(cornerSz * 0.4), cy + Math.round(cornerSz * 0.4), Math.round(cornerSz * 0.2), Math.round(cornerSz * 0.2));
      }
    };
    drawCorner(margin * 1.6, margin * 1.6, true);
    drawCorner(sz - margin * 1.6 - cornerSz, margin * 1.6, true);
    drawCorner(margin * 1.6, sz - margin * 1.6 - cornerSz, false);
    drawCorner(sz - margin * 1.6 - cornerSz, sz - margin * 1.6 - cornerSz, true);
    ctx.fillStyle = '#000000';
    ctx.beginPath();
    ctx.moveTo(sz * 0.5, margin * 1.5);
    ctx.lineTo(sz * 0.56, margin * 3.1);
    ctx.lineTo(sz * 0.44, margin * 3.1);
    ctx.closePath();
    ctx.fill();
    let seed = 0x53503235;
    const rnd = () => {
      seed = (seed + 0x6d2b79f5) | 0;
      let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
      t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
    const g0 = Math.round(sz * 0.25);
    const cell = Math.floor(Math.round(sz * 0.5) / 8);
    for (let r = 0; r < 8; r++) {
      for (let col = 0; col < 8; col++) {
        if (rnd() > 0.46) {
          ctx.fillStyle = '#000000';
          const px = g0 + col * cell;
          const py = g0 + r * cell;
          if ((r + col) % 3 === 0) {
            ctx.beginPath();
            ctx.moveTo(px + cell * 0.5, py + 1);
            ctx.lineTo(px + cell - 1, py + cell * 0.5);
            ctx.lineTo(px + cell * 0.5, py + cell - 1);
            ctx.lineTo(px + 1, py + cell * 0.5);
            ctx.closePath();
            ctx.fill();
          } else {
            ctx.fillRect(px + 1, py + 1, cell - 2, cell - 2);
          }
        }
      }
    }
    host.appendChild(c);
    const printBtn = this.arTagPrintModal.querySelector('#ppArTagPrint') as HTMLButtonElement | null;
    if (printBtn) {
      printBtn.onclick = () => {
        const w = window.open('', '_blank', 'width=420,height=520');
        if (!w) { window.print(); return; }
        w.document.write(`<!doctype html><html><body style="font-family:sans-serif;text-align:center;padding:24px"><p><b>SonoPelvis 3.5 × 3.5 cm Waistband AR Tag</b><br><small>Verify 3.5 cm box width after printing</small></p><img src="${c.toDataURL('image/png')}" style="width:3.5cm;height:3.5cm;border:1px dashed #333;padding:4px"/><script>window.onload=()=>{window.print();}</script></body></html>`);
        w.document.close();
      };
    }
    const closeBtn = this.arTagPrintModal.querySelector('#ppArTagClose') as HTMLButtonElement | null;
    if (closeBtn) closeBtn.onclick = () => { if (this.arTagPrintModal) this.arTagPrintModal.hidden = true; };
    this.arTagPrintModal.hidden = false;
  }

  setScanMode(mode: ScanMode): void {
    const wasTracking = this.tracking;
    if (wasTracking) this.stopTracking(true);
    this.scanMode = mode;
    this.optOrigin = null;
    this.lastOptPos = null;
    this.lastBodyAspect = null;
    this.lastBodyEstimate = null;
    this.lastBodyZone = '';
    this.hasGoalSurface = false;
    this.lastVideoTime = -1;
    this.lastCvStepMs = 0;
    this.lastMarkerCenterNative = null;
    this.roiUsedLastFrame = false;
    this.lastFullArucoSearchMs = 0;
    this.lastRoiArucoSearchMs = 0;
    this.arucoMissStreak = 0;
    this.optYawRef = null;
    this.xrActive = false;
    this.xrMode = null;
    this.xrClutchActive = false;
    this.xrClutchOffsetModel.set(0, 0, 0);
    this.xrHasLastTarget = false;
    this.xrPitchOffsetDeg = null;
    this.xrRockOffsetDeg = 0;
    this.xrLastCalKey = '';
    this.xrCalWebcamRef = null;
    this.xrWebcamPelvisShiftModel.set(0, 0, 0);
    this.xrWebcamFiducialOffsetModel.set(0, 0, 0);
    this.xrHybridCamUsed = false;
    this.xrHybridLastCamMs = 0;
    this.xrLastRawTip = null;
    this.xrLastRawQ = null;
    this.qImuFilter.reset();
    this.fx.reset();
    this.fy.reset();
    this.fz.reset();
    this.poseWorker?.clearLatest();
    this.setSkeletonLockUI(false);
    this.bodyMapper.resetFilters();
    this.updateModeUI();
  }

  private dispatchIncomingPacket(raw: any): void {
    if (!raw || typeof raw !== 'object') return;
    if (raw.type === 'hello') {
      if (typeof raw.sessionId === 'string' && raw.sessionId) {
        this.activeSessionId = raw.sessionId;
        this.fusionEstimator.setActiveSessionId(raw.sessionId);
      }
      const parsed = parseOnboardingPacket(raw);
      this.phoneLinked = true;
      this.lastOnboardingMs = performance.now();
      this.phoneLegacyOutdated = parsed.legacyOutdated;
      if (raw.capabilities && typeof raw.capabilities === 'object') {
        if (this.depthCapabilityBadgeEl) {
          const depthTag = raw.capabilities.hasDepthApi ? 'measured (native Depth API)' : 'unavailable (WebXR VIO pose only)';
          this.depthCapabilityBadgeEl.textContent = `Phone Depth: ${depthTag}`;
        }
      }
      this.sendHelloAck();
      this.broadcastCalGuide();
      this.renderOnboardingCard();
      this.refreshFusionStatusBadge();
      return;
    }
    if (raw.type === 'onboarding_state') {
      const parsed = parseOnboardingPacket(raw);
      if (parsed.ok && parsed.state) {
        this.lastOnboardingState = parsed.state;
        this.lastOnboardingMs = performance.now();
        this.phoneLinked = true;
        this.phoneLegacyOutdated = false;
        this.maybeSendHostHeartbeat(this.lastOnboardingMs);
        // Only accept "calibration valid" for the *current* region/side. A packet emitted by the
        // phone before it processed host_cal_guide/recalibrate_required still carries the old
        // region and must not clear a pending region-change re-calibration (v5.4.0 race fix).
        const pktMatchesRegion =
          (parsed.state.region === undefined || parsed.state.region === this.regionCtx.region) &&
          (parsed.state.side === undefined || parsed.state.side === this.regionCtx.side);
        if (
          parsed.state.calValid &&
          pktMatchesRegion &&
          !parsed.state.errors.some((e) => e.code === 'RECALIBRATE_REQUIRED')
        ) {
          this.xrRecalPending = false;
          this.xrClearedCalCoords = '';
        }
        if (this.depthCapabilityBadgeEl && parsed.state.depth) {
          const src = parsed.state.depth.source || 'unavailable';
          this.depthCapabilityBadgeEl.textContent = parsed.state.depth.available
            ? `Phone Depth: measured (${src})`
            : `Phone Depth: unavailable (WebXR VIO pose only)`;
        }
        this.renderOnboardingCard();
        this.refreshFusionStatusBadge();
      }
      return;
    }
    if (raw.type === 'ping') {
      this.phoneLinked = true;
      const hostPerf = performance.now();
      const hostEpoch = Date.now();
      this.lastOnboardingMs = hostPerf;
      this.sendToPhone({
        v: ONBOARDING_PROTOCOL_VERSION,
        type: 'pong',
        t: raw.t,
        pingId: raw.pingId,
        pingSentMs: typeof raw.pingSentMs === 'number' ? raw.pingSentMs : raw.t,
        pingPerfMs: typeof raw.pingPerfMs === 'number' ? raw.pingPerfMs : undefined,
        pongHostEpochMs: hostEpoch,
        pongEchoPerfMs: hostPerf,
        clockEpochMs: hostEpoch,
        pingEchoMs: hostEpoch,
        room: this.room,
      });
      return;
    }
    if (raw.type === 'pong') {
      const hasPerfPair = typeof raw.pingPerfMs === 'number' && typeof raw.pongEchoPerfMs === 'number';
      const tSend = hasPerfPair ? raw.pingPerfMs : raw.pingSentMs;
      const tEcho = hasPerfPair
        ? raw.pongEchoPerfMs
        : (typeof raw.pongHostEpochMs === 'number' ? raw.pongHostEpochMs : (typeof raw.clockEpochMs === 'number' ? raw.clockEpochMs : raw.pingEchoMs));
      const tRecv = hasPerfPair ? performance.now() : Date.now();
      if (typeof tSend === 'number' && typeof tEcho === 'number' && Number.isFinite(tSend) && Number.isFinite(tEcho) && Math.abs(tEcho - tSend) < 1e9) {
        const rtt = estimateClockOffsetFromRtt(tSend, tEcho, tRecv);
        if (Number.isFinite(rtt.offsetMs)) {
          const refMs = performance.now();
          this.fusionEstimator.setClockOffset('phone_imu', rtt.offsetMs, 0, refMs, raw.sessionId);
          this.fusionEstimator.setClockOffset('phone_webxr', rtt.offsetMs, 0, refMs, raw.sessionId);
        }
      }
      return;
    }
    if (!Array.isArray(raw.q)) return;
    const sess = typeof raw.sessionId === 'string' && raw.sessionId ? raw.sessionId : (this.activeSessionId ?? `legacy_${this.room}`);
    const srcTag = typeof raw.source === 'string' && raw.source ? raw.source : (raw.xr ? 'phone_webxr' : 'phone_imu');
    const seq = typeof raw.seq === 'number' ? raw.seq : 0;
    if (!this.packetDedup.accept(sess, srcTag, seq, this.activeSessionId ?? undefined)) {
      return;
    }
    this.handleImuPacket(raw as ImuPacket & { v?: number; sessionId?: string; source?: string; captureTimestampMs?: number });
  }

  private setupLocalChannels(): void {
    if (typeof BroadcastChannel !== 'undefined') {
      this.bc = new BroadcastChannel('sonopelvis-probe-' + this.room);
      this.bc.onmessage = (ev) => {
        this.dispatchIncomingPacket(ev.data);
      };
    }
    const isPrivateHost = isPrivateHostUrl(location.origin).isPrivate;
    if (location.protocol === 'https:' && isPrivateHost) {
      fetch('/api/info', { cache: 'no-store' })
        .then((r) => (r.ok && r.headers.get('content-type')?.includes('json') ? r.json() : null))
        .then((info) => {
          if (info?.ok) {
            const url = Array.isArray(info.lanUrls) && info.lanUrls.length ? info.lanUrls[0] : location.origin;
            this.lanBaseUrl = String(url).replace(/\/$/, '');
            this.connectSSE();
            this.refreshQR();
          }
        })
        .catch(() => {});
    }
  }

  private connectSSE(): void {
    if (this.sse) { this.sse.close(); this.sse = null; }
    this.sse = new EventSource(`/api/stream?room=${encodeURIComponent(this.room)}`);
    this.sse.onmessage = (ev) => {
      try {
        const pkt = JSON.parse(ev.data);
        this.dispatchIncomingPacket(pkt);
      } catch {}
    };
  }

  public async enableCloudWebRTC(): Promise<void> {
    this.btnCloud.disabled = true;
    this.btnCloud.textContent = 'Starting Pairing QR…';
    const startBtn = this.qrContainer.querySelector('#ppStartPairBtn') as HTMLButtonElement | null;
    if (startBtn) { startBtn.disabled = true; startBtn.textContent = 'Connecting WebRTC…'; }

    const tryRegister = async (attempt: number): Promise<void> => {
      const PeerCtor = await loadPeerJS();
      if (this.hostPeer) { try { this.hostPeer.destroy(); } catch {} this.hostPeer = null; }
      this.rtcConns.clear();
      const id = 'sp2-host-' + this.room.toLowerCase();
      const peer = new PeerCtor(id);
      this.hostPeer = peer;
      await new Promise<void>((resolve, reject) => {
        let opened = false;
        peer.on('open', () => {
          opened = true;
          this.cloudPeerId = id;
          this.btnCloud.textContent = '✅ Pairing QR Active';
          this.refreshQR();
          resolve();
        });
        peer.on('connection', (conn: any) => {
          this.rtcConnected = true;
          this.rtcConns.add(conn);
          conn.on('open', () => {
            this.phoneLinked = true;
            this.lastOnboardingMs = performance.now();
            this.sendHelloAck(conn);
            this.broadcastCalGuide();
            this.renderOnboardingCard();
            this.refreshFusionStatusBadge();
            this.refreshQR();
          });
          conn.on('data', (pkt: any) => {
            this.rtcConnected = true;
            if (pkt && pkt.type === 'ping') {
              const hostPerf = performance.now();
              const hostEpoch = Date.now();
              try {
                conn.send({
                  v: COMPANION_PROTOCOL_VERSION,
                  type: 'pong',
                  t: pkt.t,
                  pingId: pkt.pingId,
                  pingSentMs: typeof pkt.pingSentMs === 'number' ? pkt.pingSentMs : pkt.t,
                  pingPerfMs: typeof pkt.pingPerfMs === 'number' ? pkt.pingPerfMs : undefined,
                  pongHostEpochMs: hostEpoch,
                  pongEchoPerfMs: hostPerf,
                  clockEpochMs: hostEpoch,
                  pingEchoMs: hostEpoch,
                  room: this.room,
                });
              } catch {}
              return;
            }
            this.dispatchIncomingPacket(pkt);
          });
          conn.on('close', () => {
            this.rtcConns.delete(conn);
            this.rtcConnected = this.rtcConns.size > 0;
            if (!this.rtcConnected && performance.now() - Math.max(this.lastOnboardingMs, this.lastImuMs) > 2500) {
              this.renderOnboardingCard();
              this.refreshFusionStatusBadge();
            }
            this.refreshQR();
          });
        });
        peer.on('error', (err: any) => {
          if (!opened) reject(err);
        });
      }).catch(async (err: any) => {
        if (err?.type === 'unavailable-id' && attempt < 2) {
          const chars = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789';
          let next = '';
          for (let i = 0; i < 4; i++) next += chars[Math.floor(Math.random() * chars.length)];
          this.room = next;
          const badge = this.drawer.querySelector('.pp-room');
          if (badge) badge.textContent = `ROOM ${this.room}`;
          return tryRegister(attempt + 1);
        }
        throw err;
      });
    };

    try {
      await tryRegister(0);
    } catch (e: any) {
      this.btnCloud.disabled = false;
      this.btnCloud.textContent = '🔗 Retry Pairing QR';
      if (startBtn) { startBtn.disabled = false; startBtn.textContent = '🔗 Retry Pairing QR'; }
      this.serverHintEl.textContent = e?.message || 'WebRTC signaling unavailable (check internet connection).';
    }
  }

  private getPairingUrl(): string {
    const rm = encodeURIComponent(this.room);
    const pr = this.cloudPeerId ? `&peer=${encodeURIComponent(this.cloudPeerId)}` : '';
    if (this.lanBaseUrl) {
      return `${this.lanBaseUrl}/?controller=1&room=${rm}${pr}`;
    }
    const hosted = this.companionUrl.trim();
    if (hosted && /^https?:\/\//i.test(hosted)) {
      const clean = hosted.split('#')[0];
      const sep = clean.includes('?') ? '&' : '?';
      return `${clean}${sep}room=${rm}${pr}`;
    }
    if (this.cloudPeerId) {
      return `SONOPELVIS://PAIR?room=${rm}&peer=${encodeURIComponent(this.cloudPeerId)}`;
    }
    const base = `${location.href.split('?')[0].split('#')[0]}`;
    return location.protocol === 'file:'
      ? `${base}#controller&room=${rm}`
      : `${base}?controller=1&room=${rm}`;
  }

  private buildSingleFileZip(filename: string, content: string): Uint8Array {
    const enc = new TextEncoder();
    const fn = enc.encode(filename);
    const data = enc.encode(content);
    let crc = 0xffffffff;
    for (let i = 0; i < data.length; i++) {
      crc ^= data[i];
      for (let b = 0; b < 8; b++) crc = (crc & 1) ? (0xedb88320 ^ (crc >>> 1)) : (crc >>> 1);
    }
    crc = (crc ^ 0xffffffff) >>> 0;

    const lhLen = 30 + fn.length;
    const cdLen = 46 + fn.length;
    const cdOff = lhLen + data.length;
    const out = new Uint8Array(cdOff + cdLen + 22);
    const dv = new DataView(out.buffer);

    // Local file header
    dv.setUint32(0, 0x04034b50, true);
    dv.setUint16(4, 20, true);
    dv.setUint16(6, 0x0800, true);
    dv.setUint32(14, crc, true);
    dv.setUint32(18, data.length, true);
    dv.setUint32(22, data.length, true);
    dv.setUint16(26, fn.length, true);
    out.set(fn, 30);
    out.set(data, lhLen);

    // Central directory header
    dv.setUint32(cdOff + 0, 0x02014b50, true);
    dv.setUint16(cdOff + 4, 20, true);
    dv.setUint16(cdOff + 6, 20, true);
    dv.setUint16(cdOff + 8, 0x0800, true);
    dv.setUint32(cdOff + 16, crc, true);
    dv.setUint32(cdOff + 20, data.length, true);
    dv.setUint32(cdOff + 24, data.length, true);
    dv.setUint16(cdOff + 28, fn.length, true);
    out.set(fn, cdOff + 46);

    // End of central directory
    const eocdOff = cdOff + cdLen;
    dv.setUint32(eocdOff + 0, 0x06054b50, true);
    dv.setUint16(eocdOff + 8, 1, true);
    dv.setUint16(eocdOff + 10, 1, true);
    dv.setUint32(eocdOff + 12, cdLen, true);
    dv.setUint32(eocdOff + 16, cdOff, true);
    return out;
  }

  private downloadPhoneCompanionHtml(): void {
    const blob = new Blob([phoneCompanionHtml], { type: 'text/html;charset=utf-8' });
    const blobUrl = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = blobUrl;
    a.download = 'sonobody_phone_probe.html';
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(blobUrl), 1500);
  }

  private downloadPhoneHttpsZip(): void {
    const zipBytes = this.buildSingleFileZip('index.html', phoneCompanionHtml);
    const copy = new Uint8Array(zipBytes.byteLength);
    copy.set(zipBytes);
    const blob = new Blob([copy.buffer], { type: 'application/zip' });
    const blobUrl = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = blobUrl;
    a.download = 'sonobody_phone_https_drop.zip';
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(blobUrl), 1500);
  }

  private downloadWifiServerScript(): void {
    const blob = new Blob([serveHttpsPy], { type: 'text/x-python;charset=utf-8' });
    const blobUrl = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = blobUrl;
    a.download = 'serve_https.py';
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(blobUrl), 1500);
  }

  private refreshQR(): void {
    const url = this.getPairingUrl();
    const isLocalhostOrFile = !this.lanBaseUrl && (
      !location.protocol.startsWith('http') ||
      location.hostname === 'localhost' ||
      location.hostname === '127.0.0.1'
    );

    const localPreviewUrl = (() => {
      const base = `${location.href.split('?')[0].split('#')[0]}`;
      const rm = encodeURIComponent(this.room);
      const pr = this.cloudPeerId ? `&peer=${encodeURIComponent(this.cloudPeerId)}` : '';
      return location.protocol === 'file:' ? `${base}#controller&room=${rm}${pr}` : `${base}?controller=1&room=${rm}${pr}`;
    })();
    this.openCtrlLink.href = this.lanBaseUrl ? url : localPreviewUrl;

    if (isLocalhostOrFile && !this.cloudPeerId) {
      this.qrContainer.classList.add('is-setup');
      this.qrContainer.title = '';
      this.qrContainer.innerHTML = `
        <div class="pp-setup-card">
          <b>📲 Link Companion Phone HTML</b>
          <p>No server needed: open <code>sonobody_phone_probe.html</code> on your phone, then activate the Pairing QR here:</p>
          <button id="ppStartPairBtn" type="button" class="chip on">🔗 Start Phone Pairing QR</button>
          <div class="pp-sub-btns">
            <button id="ppDlDropBtn" type="button" class="chip" title="Drop this zip onto app.netlify.com/drop for a free https:// link that unlocks Chrome Phone Gyro + Native Camera QR">⬇ HTTPS Drop .zip</button>
            <button id="ppDlPhoneBtn" type="button" class="chip">⬇ Phone HTML</button>
            <button id="ppDlServerBtn" type="button" class="chip" title="Optional local offline Wi-Fi HTTPS server">⬇ Offline .py</button>
          </div>
        </div>
      `;
      const startBtn = this.qrContainer.querySelector('#ppStartPairBtn') as HTMLButtonElement | null;
      if (startBtn) startBtn.onclick = () => { void this.enableCloudWebRTC(); };
      const dlDropBtn = this.qrContainer.querySelector('#ppDlDropBtn') as HTMLButtonElement | null;
      if (dlDropBtn) dlDropBtn.onclick = () => this.downloadPhoneHttpsZip();
      const dlPhoneBtn = this.qrContainer.querySelector('#ppDlPhoneBtn') as HTMLButtonElement | null;
      if (dlPhoneBtn) dlPhoneBtn.onclick = () => this.downloadPhoneCompanionHtml();
      const dlSrvBtn = this.qrContainer.querySelector('#ppDlServerBtn') as HTMLButtonElement | null;
      if (dlSrvBtn) dlSrvBtn.onclick = () => this.downloadWifiServerScript();

      this.qrUrlEl.textContent = `ROOM ${this.room} · Click above to generate QR`;
      this.qrUrlEl.title = 'Click Start Phone Pairing QR to link with sonobody_phone_probe.html';
      this.btnCloud.hidden = true;
    } else {
      this.qrContainer.classList.remove('is-setup');
      this.qrContainer.title = 'Click to enlarge QR code for instant phone scanning';
      this.qrContainer.innerHTML = renderQRCodeSVG(url, 184);
      const label = url.startsWith('SONOPELVIS://')
        ? `ROOM ${this.room} · 🔍 Click QR to enlarge`
        : `ROOM ${this.room} · 🔍 Click QR to enlarge`;
      this.qrUrlEl.textContent = label;
      this.qrUrlEl.title = url;
      this.btnCloud.hidden = !!this.cloudPeerId;
    }

    if (this.rtcConnected) {
      this.serverHintEl.innerHTML = `<b style="color:#67f0a6">✅ Phone Linked (ROOM ${this.room})</b> · Streaming 60 Hz Body-Probe orientation.`;
    } else if (this.lanBaseUrl) {
      this.serverHintEl.innerHTML = `<b>LAN HTTPS Ready:</b> Scan QR with phone Camera app (same Wi-Fi/hotspot) for 60 Hz Gyro.`;
    } else if (this.cloudPeerId) {
      if (url.startsWith('https://')) {
        this.serverHintEl.innerHTML = `
          <b>HTTPS Phone QR Ready:</b> Scan with your phone's Camera app to open the HTTPS Phone Probe (60 Hz Gyro + auto-link Room <b>${this.room}</b>):
          <input id="ppCompUrlInput" class="pp-comp-inp" type="url" placeholder="Hosted phone.html HTTPS URL (clear for offline QR)" value="${this.companionUrl.replace(/"/g, '&quot;')}" />
        `;
      } else {
        this.serverHintEl.innerHTML = `
          <b>Unlock Chrome Gyro &amp; Camera QR:</b> drop <button id="ppHintDropBtn" type="button" class="chip" title="Drop this zip onto app.netlify.com/drop for a free https:// link that unlocks Chrome Phone Gyro + Native Camera QR">⬇ HTTPS Drop .zip</button> onto <code>app.netlify.com/drop</code> &amp; paste URL below (or use Touch Pad / Photo on local HTML · Room <b>${this.room}</b>):
          <input id="ppCompUrlInput" class="pp-comp-inp" type="url" placeholder="Paste https://...netlify.app URL to unlock Phone Gyro & Camera QR" value="${this.companionUrl.replace(/"/g, '&quot;')}" />
        `;
        const hintDropBtn = this.serverHintEl.querySelector('#ppHintDropBtn') as HTMLButtonElement | null;
        if (hintDropBtn) hintDropBtn.onclick = () => this.downloadPhoneHttpsZip();
      }
      const inp = this.serverHintEl.querySelector('#ppCompUrlInput') as HTMLInputElement | null;
      if (inp) {
        inp.onchange = () => {
          this.companionUrl = inp.value.trim();
          try { localStorage.setItem('sp2_companion_url', this.companionUrl); } catch {}
          this.refreshQR();
        };
      }
    } else {
      this.serverHintEl.innerHTML = `Use <b>sonobody_phone_probe.html</b> + <b>Start Phone Pairing QR</b> (WebRTC), or <code>serve_https.py</code> offline.`;
    }
  }

  /** Lazily ensure off-main-thread MediaPipe PoseWorkerClient is loaded (zero main-thread stall). */
  async ensurePoseModel(): Promise<PoseWorkerClient | null> {
    if (this.poseWorker?.isReady()) return this.poseWorker;
    if (!this.poseLoading) {
      this.poseError = null;
      this.poseLoading = ensurePoseWorkerClient()
        .then((client) => { this.poseWorker = client; })
        .catch((err: any) => { this.poseError = err?.message || 'Pose worker load failed'; })
        .finally(() => { this.poseLoading = null; });
    }
    await this.poseLoading;
    return this.poseWorker;
  }

  setOpen(open: boolean): void {
    this.openState = open;
    this.drawer.hidden = !open;
    if (
      open &&
      location.protocol === 'https:' &&
      location.hostname !== 'localhost' &&
      location.hostname !== '127.0.0.1' &&
      !this.lanBaseUrl &&
      !this.cloudPeerId &&
      !this.hostPeer
    ) {
      void this.enableCloudWebRTC();
    }
  }

  isOpen(): boolean {
    return this.openState;
  }

  isFrozen(): boolean {
    return this.frozen;
  }

  isTracking(): boolean {
    return this.tracking;
  }

  private raycastSkin(origin: THREE.Vector3, dir: THREE.Vector3, preferDist?: number): THREE.Intersection | null {
    const prevVis = this.cb.skin.visible;
    this.cb.skin.visible = true;
    this.ray.set(origin, dir);
    const hits = this.ray.intersectObject(this.cb.skin, true);
    this.cb.skin.visible = prevVis;
    if (!hits.length) return null;
    if (preferDist !== undefined && hits.length > 1) {
      let best = hits[0];
      let bestDiff = Math.abs(best.distance - preferDist);
      for (let i = 1; i < hits.length; i++) {
        const diff = Math.abs(hits[i].distance - preferDist);
        if (diff < bestDiff) {
          best = hits[i];
          bestDiff = diff;
        }
      }
      return best;
    }
    return hits[0];
  }

  /** Re-anchor optical zero to the newly selected anatomical preset without losing IMU tare. */
  resetPresetAnchor(): void {
    this.captureCurrentSurfaceAsTare();
    if (this.lastOptPos) this.optOrigin = [...this.lastOptPos];
    this.fx.reset(); this.fy.reset(); this.fz.reset();
    if (this.markersDetected.length) {
      this.optBaseAngles = { ...this.optAngles };
    }
  }

  public setRegionContext(ctx: RegionPhoneContext): void {
    const regionOrSideChanged = this.regionCtx.region !== ctx.region || this.regionCtx.side !== ctx.side;
    this.cb.skin = ctx.skin;
    this.regionCtx = ctx;
    this.calibrationRevision += 1;
    this.fusionEstimator.setRegionAndSide(ctx.region, ctx.side);
    this.fusionEstimator.reset('region');
    this.bodyMapper.setActiveRegion(ctx.region, ctx.podWorldOffset, ctx.side);
    this.lastBodyAspect = null;
    this.hasGoalSurface = false;
    if (regionOrSideChanged && (this.xrActive || this.lastOnboardingState?.xrActive || this.phoneLinked)) {
      this.xrRecalPending = true;
      this.xrClearedCalCoords = this.xrLastRawCoords;
    }
    this.xrLastCalKey = '';
    this.xrCalWebcamRef = null;
    this.xrWebcamPelvisShiftModel.set(0, 0, 0);
    this.xrWebcamFiducialOffsetModel.set(0, 0, 0);
    this.xrHybridLastCamMs = 0;

    if (this.posBoxEl) {
      this.posBoxEl.className = ctx.nonNeutral ? 'pp-pos-box warn' : 'pp-pos-box';
      const sideWord = ctx.side === 'left' ? 'Left' : 'Right';
      this.posBoxEl.innerHTML =
        `<b>📋 Pre-Scan Position (${ctx.presetShort} · ${sideWord}): ${ctx.postureTitle}</b>` +
        `<div>${ctx.postureSteps}</div>` +
        `<div class="pp-cal-guide">🚀 WebXR 6-DoF VIO Cal: Tap 1 ${ctx.tap1Label} → Tap 2 ${ctx.tap2Label}</div>`;
    }
    const regionLabelMap: Record<BodyRegionId, string> = {
      head_face: 'Head / Face',
      neck_bp: 'Neck / Shoulder',
      thorax_abd: 'Thorax / Abdomen',
      spine_pain: 'Lumbar Spine / Sacrum',
      hip: 'Hip',
      lower_limb: 'Thigh / Knee / Ankle / Foot',
      upper_limb: 'Arm / Elbow / Forearm / Hand',
    };
    const targetName = `${ctx.side === 'left' ? 'Left' : 'Right'} ${regionLabelMap[ctx.region]}`;
    if (this.keysEl) {
      this.keysEl.innerHTML = `Hold phone charging-port against your <b>${targetName}</b> (screen up/out) · <b>L</b> Lock Skeleton · <b>Space</b> Clutch · <b>T</b> Tare`;
    }
    if (this.lapCalStep === 0 && !this.bodyMapper.hasLapCalibration() && this.btnLapCal) {
      this.btnLapCal.textContent = '📍 Calibrate 2-Pt';
    }
    if (!this.tracking && !this.hasImu && this.telemetryEl) {
      this.telemetryEl.textContent = `Camera stopped · Aim webcam at your ${targetName}`;
    }
    this.broadcastCalGuide();
    if (regionOrSideChanged && (this.xrActive || this.lastOnboardingState?.xrActive || this.phoneLinked)) {
      this.sendRecalibrateRequired(
        'region_changed',
        `Region or side changed to ${ctx.region} (${ctx.side}) — complete 2-point calibration on phone.`,
      );
    }
    this.renderOnboardingCard();
    this.refreshFusionStatusBadge();
    this.resetPresetAnchor();
  }

  private sendToPhone(msg: any): void {
    try { this.bc?.postMessage(msg); } catch {}
    for (const c of this.rtcConns) {
      if (c && c.open) {
        try { c.send(msg); } catch {}
      }
    }
  }

  private sendHelloAck(targetConn?: any): void {
    const msg = {
      v: ONBOARDING_PROTOCOL_VERSION,
      type: 'hello_ack' as const,
      room: this.room,
      hostVersion: '6.0.0',
      region: this.regionCtx.region,
      side: this.regionCtx.side,
      t: Date.now(),
    };
    if (targetConn && targetConn.open) {
      try { targetConn.send(msg); } catch {}
    }
    this.sendToPhone(msg);
  }

  private maybeSendHostHeartbeat(nowMs = performance.now()): void {
    if (nowMs - this.lastHeartbeatSentMs < 900) return;
    this.lastHeartbeatSentMs = nowMs;
    this.sendToPhone({
      v: ONBOARDING_PROTOCOL_VERSION,
      type: 'host_heartbeat',
      room: this.room,
      region: this.regionCtx.region,
      side: this.regionCtx.side,
      t: Date.now(),
    });
  }

  private sendRecalibrateRequired(reason: string, detail: string): void {
    this.sendToPhone({
      v: ONBOARDING_PROTOCOL_VERSION,
      type: 'recalibrate_required',
      room: this.room,
      region: this.regionCtx.region,
      side: this.regionCtx.side,
      reason,
      detail,
    });
  }

  public broadcastCalGuide(): void {
    const bounds = REGION_CAL_DISTANCE_BOUNDS[this.regionCtx.region];
    const msg = {
      v: COMPANION_PROTOCOL_VERSION,
      type: 'host_cal_guide',
      region: this.regionCtx.region,
      regionId: this.regionCtx.region,
      side: this.regionCtx.side,
      presetId: this.regionCtx.presetId,
      presetShort: this.regionCtx.presetShort,
      calRev: this.calibrationRevision,
      postureTitle: this.regionCtx.postureTitle,
      postureSteps: this.regionCtx.postureSteps,
      nonNeutral: this.regionCtx.nonNeutral,
      tap1Label: this.regionCtx.tap1Label,
      tap2Label: this.regionCtx.tap2Label,
      minDistM: bounds?.minDistM ?? 0.05,
      maxDistM: bounds?.maxDistM ?? 0.60,
      tagHint: this.regionCtx.tagHint,
      calMethodLabel: 'WebXR Local 6-DoF VIO (not raw hardware ToF depth)',
    };
    this.sendToPhone(msg);
  }

  private captureCurrentSurfaceAsTare(): void {
    const surf = this.cb.pose.resolveAnchorSurface(this.cb.skin);
    this.tareSurface.copy(surf.point);
    this.tareNormal.copy(surf.normal);
    this.currentSurface.copy(this.tareSurface);
    this.currentNormal.copy(this.tareNormal);
    this.hasTareSurface = true;
  }

  private computeRawBodyAngles(q: THREE.Quaternion): { rotate: number; tilt: number; yaw: number } {
    // Singularity-free full-circle decomposition in Earth ENU (+Z sky Up):
    //   bottom charging port (-Y_p) tilts through +-180 deg via atan2(vBeam.z, vScreen.z)
    //   so upright (~90 deg) phone grips never hit an asin dead-zone or fold backward.
    //   Use pure beam horizontal projection when available so in-plane probe spin never twists yaw.
    const vNegX = this._vNegX.set(-1, 0, 0).applyQuaternion(q);
    const vScreen = this._vScreen.set(0, 0, 1).applyQuaternion(q);
    const vBeam = this._vBeam.set(0, -1, 0).applyQuaternion(q);
    const RAD2DEG = 180 / Math.PI;
    if (Math.hypot(vBeam.x, vBeam.y) >= 0.25) {
      this.lastValidBodyYaw = Math.atan2(vBeam.y, vBeam.x) * RAD2DEG;
    } else if (Math.hypot(vScreen.x, vScreen.y) >= 0.25) {
      this.lastValidBodyYaw = Math.atan2(vScreen.y, vScreen.x) * RAD2DEG;
    }
    const sgn = (vScreen.z - vBeam.z) >= 0 ? 1 : -1;
    const signedDenom = sgn * Math.hypot(vScreen.z, vBeam.z);
    return {
      rotate: -Math.atan2(vNegX.z, signedDenom) * RAD2DEG,
      tilt: Math.atan2(vBeam.z, vScreen.z) * RAD2DEG,
      yaw: this.lastValidBodyYaw,
    };
  }

  tare(): void {
    if (!this.hasTareSurface) this.captureCurrentSurfaceAsTare();
    else {
      this.tareSurface.copy(this.currentSurface);
      this.tareNormal.copy(this.currentNormal);
    }
    const nowSec = performance.now() / 1000;
    if (this.hasImu) {
      this.qImuFilter.reset(this.imuQuat, nowSec);
      this.qTare.copy(this.imuQuat);
      const raw = this.computeRawBodyAngles(this.imuQuat);
      this.bodyRotOffset = raw.rotate;
      this.bodyTiltOffset = raw.tilt;
      this.bodyBeamRefYaw = raw.yaw;
    } else {
      this.qImuFilter.reset(undefined, nowSec);
    }
    if (this.lastOptPos) {
      this.optOrigin = [...this.lastOptPos];
    }
    this.optYawRef = null;
    this.xrClutchActive = false;
    this.xrClutchOffsetModel.set(0, 0, 0);
    this.xrHasLastTarget = false;
    this.xrPitchOffsetDeg = null;
    this.xrRockOffsetDeg = 0;
    this.xrLastCalKey = '';
    this.xrCalWebcamRef = null;
    this.xrWebcamPelvisShiftModel.set(0, 0, 0);
    this.xrWebcamFiducialOffsetModel.set(0, 0, 0);
    this.xrHybridLastCamMs = 0;
    this.optBaseAngles = { ...this.optAngles };
    this.frozenAngles = { rotate: 0, tilt: 0, rock: 0 };
    this.fx.reset(0, nowSec);
    this.fy.reset(0, nowSec);
    this.fz.reset(0, nowSec);
    this.fRot.reset(0, nowSec);
    this.fTilt.reset(0, nowSec);
    this.fRock.reset(0, nowSec);

    if (this.scanMode === 'body' && this.hasGoalSurface) {
      this.cb.pose.setBodySurfacePose(this.tareSurface, this.tareNormal, 0, 0, 0, undefined, false);
    } else if (this.scanMode === 'body') {
      this.cb.pose.rotate = 0;
      this.cb.pose.tilt = 0;
      this.cb.pose.rock = 0;
      this.cb.pose.apply();
    } else {
      this.cb.pose.rotate = 0;
      this.cb.pose.tilt = 0;
      this.cb.pose.rock = 0;
      this.cb.pose.placeOnSurface(this.tareSurface, this.tareNormal, false);
    }
    this.lastEmitPos.copy(this.tareSurface);
    this.lastEmitAng = { rotate: 0, tilt: 0, rock: 0 };
    this.hasEmittedPose = true;
    this.cb.onPoseChanged();
  }

  private releaseClutch(now: number): void {
    const tSec = now / 1000;
    if (this.hasImu) {
      this.qImuFilter.reset(this.imuQuat, tSec);
      if (this.grip === 'body') {
        const raw = this.computeRawBodyAngles(this.imuQuat);
        this.bodyRotOffset = wrapDeg180(raw.rotate - this.frozenAngles.rotate);
        this.bodyTiltOffset = wrapDeg180(raw.tilt - this.frozenAngles.tilt);
        this.bodyBeamRefYaw = wrapDeg180(raw.yaw - this.frozenAngles.rock);
      } else {
        const eTarget = this.grip === 'standing'
          ? new THREE.Euler(
              THREE.MathUtils.degToRad(this.frozenAngles.tilt),
              THREE.MathUtils.degToRad(-this.frozenAngles.rotate),
              THREE.MathUtils.degToRad(this.frozenAngles.rock),
              'YXZ'
            )
          : new THREE.Euler(
              THREE.MathUtils.degToRad(this.frozenAngles.tilt),
              THREE.MathUtils.degToRad(this.frozenAngles.rock),
              THREE.MathUtils.degToRad(-this.frozenAngles.rotate),
              'ZXY'
            );
        const qFrozen = new THREE.Quaternion().setFromEuler(eTarget);
        this.qTare.copy(this.imuQuat).multiply(qFrozen.invert()).normalize();
      }
      this.fRot.reset(this.frozenAngles.rotate, tSec);
      this.fTilt.reset(this.frozenAngles.tilt, tSec);
      this.fRock.reset(this.frozenAngles.rock, tSec);
    }
    if (this.lastOptPos) this.optOrigin = [...this.lastOptPos];
    this.optYawRef = null;
    this.tareSurface.copy(this.currentSurface);
    this.tareNormal.copy(this.currentNormal);
    this.fx.reset(0, tSec);
    this.fy.reset(0, tSec);
    this.fz.reset(0, tSec);
    if (!this.hasImu) {
      this.optBaseAngles = { ...this.optAngles };
    }
  }

  private setClutchState(active: boolean, fromKeyUp = false): void {
    const wasEffective = this.prevClutch;
    this.spaceClutch = fromKeyUp ? false : active;
    if (wasEffective && !this.spaceClutch) {
      this.releaseClutch(performance.now());
      this.prevClutch = false;
    } else if (this.spaceClutch) {
      this.prevClutch = true;
    }
  }

  private computeRelativeImuAngles(): { rotate: number; tilt: number; rock: number } {
    if (this.grip === 'body') {
      const raw = this.computeRawBodyAngles(this.imuQuat);
      if (this.bodyBeamRefYaw === null) this.bodyBeamRefYaw = raw.yaw;
      const rot = THREE.MathUtils.clamp(wrapDeg180(raw.rotate - this.bodyRotOffset), -180, 180);
      const tilt = THREE.MathUtils.clamp(wrapDeg180(raw.tilt - this.bodyTiltOffset), -55, 55);
      const rock = THREE.MathUtils.clamp(wrapDeg180(raw.yaw - this.bodyBeamRefYaw), -35, 35);
      return { rotate: rot, tilt, rock };
    }

    const qRel = this._qRel.copy(this.qTare).invert().multiply(this.imuQuat).normalize();
    const RAD2DEG = 180 / Math.PI;
    if (this.grip === 'standing') {
      const e = this._eRel.setFromQuaternion(qRel, 'YXZ');
      return {
        rotate: Math.max(-180, Math.min(180, -e.y * RAD2DEG)),
        tilt: Math.max(-45, Math.min(45, e.x * RAD2DEG)),
        rock: Math.max(-35, Math.min(35, e.z * RAD2DEG)),
      };
    } else {
      const e = this._eRel.setFromQuaternion(qRel, 'ZXY');
      return {
        rotate: Math.max(-180, Math.min(180, -e.z * RAD2DEG)),
        tilt: Math.max(-45, Math.min(45, e.x * RAD2DEG)),
        rock: Math.max(-35, Math.min(35, e.y * RAD2DEG)),
      };
    }
  }

  private handleImuPacket(pkt: ImuPacket & { v?: number; sessionId?: string; source?: string; captureTimestampMs?: number }): void {
    const now = performance.now();
    const tSec = now / 1000;
    const isClutchNow = !!pkt.clutch || this.spaceClutch;
    if (pkt.sensor) this.sensorSource = pkt.sensor;

    const meas: TrackingMeasurement = {
      schemaVersion: SCHEMA_VERSION,
      source: pkt.xr ? 'phone_webxr' : 'phone_imu',
      sessionId: typeof pkt.sessionId === 'string' && pkt.sessionId ? pkt.sessionId : (this.activeSessionId ?? `legacy_${this.room}`),
      sequence: typeof pkt.seq === 'number' ? pkt.seq : 0,
      captureTimestampMs: typeof pkt.captureTimestampMs === 'number' ? pkt.captureTimestampMs : (typeof pkt.t === 'number' ? pkt.t : now),
      receiveTimestampMs: now,
      frameId: 'PHYSICAL_SUBJECT',
      positionM: pkt.xr ? [pkt.xr.tip[0], pkt.xr.tip[1], pkt.xr.tip[2]] : undefined,
      orientation: [pkt.q[0], pkt.q[1], pkt.q[2], pkt.q[3]],
      axesObserved: { position: !!pkt.xr, orientation: true, depth: false },
      quality: pkt.xr ? 0.92 : 0.85,
      status: 'ok',
      calibrationRevision: this.calibrationRevision,
      provenance: 'measured',
    };
    this.fusionEstimator.ingest(meas);
    if (this.recordingEnabled) {
      this.sessionRecorder.recordMeasurement(meas);
    }
    this.refreshFusionStatusBadge();

    const incomingGrip: GripMode =
      pkt.grip === 'flat' ? 'flat' : pkt.grip === 'standing' ? 'standing' : 'body';
    const rawQuat = this._qRaw.set(pkt.q[0], pkt.q[1], pkt.q[2], pkt.q[3]).normalize();

    if (!this.hasImu) {
      this.hasImu = true;
      this.qImuFilter.reset(rawQuat, tSec);
      this.imuQuat.copy(rawQuat);
      this.qTare.copy(this.imuQuat);
      this.grip = incomingGrip;
      const raw0 = this.computeRawBodyAngles(this.imuQuat);
      this.bodyRotOffset = raw0.rotate;
      this.bodyTiltOffset = raw0.tilt;
      this.bodyBeamRefYaw = raw0.yaw;
      this.lastTareSeq = pkt.tareSeq;
      if (!this.hasTareSurface) this.captureCurrentSurfaceAsTare();
      this.lastEmitAng = { rotate: this.cb.pose.rotate, tilt: this.cb.pose.tilt, rock: this.cb.pose.rock };
      this.hasEmittedPose = true;
    } else {
      this.imuQuat.copy(this.qImuFilter.filter(rawQuat, tSec));
      if (incomingGrip !== this.grip) {
        this.grip = incomingGrip;
        this.qImuFilter.reset(rawQuat, tSec);
        this.imuQuat.copy(rawQuat);
        const raw0 = this.computeRawBodyAngles(this.imuQuat);
        this.bodyRotOffset = raw0.rotate;
        this.bodyTiltOffset = raw0.tilt;
        this.bodyBeamRefYaw = raw0.yaw;
        this.qTare.copy(this.imuQuat);
      }
    }

    this.lastImuMs = now;
    this.phoneLinked = true;
    this.lastOnboardingMs = Math.max(this.lastOnboardingMs, now);
    this.maybeSendHostHeartbeat(now);
    this.imuCountWindow.push(now);
    while (this.imuCountWindow.length && now - this.imuCountWindow[0] > 1000) {
      this.imuCountWindow.shift();
    }

    if (typeof pkt.pressMm === 'number' && Number.isFinite(pkt.pressMm)) {
      const nextPress = THREE.MathUtils.clamp(pkt.pressMm, 2, 25);
      if (Math.abs(this.cb.pose.press - nextPress) >= 0.2) {
        this.cb.pose.press = nextPress;
        if (this.scanMode === 'body' && this.hasGoalSurface && this.currentNormal.lengthSq() > 0.5) {
          this.cb.pose.setBodySurfacePose(
            this.currentSurface,
            this.currentNormal,
            this.cb.pose.rotate,
            this.cb.pose.tilt,
            this.cb.pose.rock,
            undefined,
            false
          );
        } else {
          this.cb.pose.apply();
        }
        this.cb.onPoseChanged();
      }
    }

    if (pkt.freeze !== this.lastFreeze) {
      this.lastFreeze = pkt.freeze;
      this.frozen = pkt.freeze;
      this.cb.onFreezeChanged?.(this.frozen);
    }

    if (pkt.tareSeq !== this.lastTareSeq && this.lastTareSeq !== -1) {
      this.lastTareSeq = pkt.tareSeq;
      this.tare();
      this.prevClutch = isClutchNow;
      return;
    }
    this.lastTareSeq = pkt.tareSeq;

    if (this.lastOnboardingState !== null && this.lastOnboardingState.step !== 'S7_READY') {
      this.prevClutch = isClutchNow;
      return;
    }

    if (pkt.xr) {
      this.xrLastPktMs = now;
      this.handleXr6Dof(pkt.xr, now, isClutchNow);
      this.prevClutch = isClutchNow;
      return;
    } else if (this.xrActive) {
      // Keep xrActive alive across single non-XR keepalive packets for up to 1500ms unless onboarding explicitly ended XR.
      const obExplicitlyOff = this.lastOnboardingState?.xrActive === false;
      if (obExplicitlyOff || (now - this.xrLastPktMs) > 1500) {
        this.xrActive = false;
        this.xrMode = null;
        this.xrCalWebcamRef = null;
        this.xrWebcamPelvisShiftModel.set(0, 0, 0);
        this.xrWebcamFiducialOffsetModel.set(0, 0, 0);
        this.xrHybridLastCamMs = 0;
        this.xrLastRawTip = null;
        this.xrLastRawQ = null;
      } else {
        this.prevClutch = isClutchNow;
        return;
      }
    }

    // Seamless Clutch Release: adjust qTare / body offsets so pose stays identical -> 0 jump
    if (this.prevClutch && !isClutchNow) {
      this.releaseClutch(now);
    }
    this.prevClutch = isClutchNow;

    if (isClutchNow || this.frozen) {
      return;
    }

    // Orientations already filtered on unit quaternions (SLERP) — no scalar Euler 1-Euro wraparound whip
    const ang = this.computeRelativeImuAngles();
    const r = ang.rotate;
    const tl = ang.tilt;
    const rk = ang.rock;
    this.frozenAngles = { rotate: r, tilt: tl, rock: rk };

    let azRad = 0;
    let beamHintVec: THREE.Vector3;
    if (this.grip === 'body') {
      const dec = computeDecoupledImuBeamAzimuthRad(this.qTare, this.imuQuat);
      azRad = dec.azimuthRad;
      beamHintVec = dec.beamWorld;
    } else {
      azRad = THREE.MathUtils.degToRad(rk);
      beamHintVec = new THREE.Vector3(-Math.sin(azRad), 0, -Math.cos(azRad)).normalize();
    }
    this.bodyMapper.setPhoneImuHint({
      live: true,
      quat: this.imuQuat,
      beamAzimuthRad: azRad,
      beamWorld: beamHintVec,
      tsMs: now,
    });

    if (!this.hasTareSurface) this.captureCurrentSurfaceAsTare();
    const angMoved = this.hasEmittedPose
      ? Math.max(
          Math.abs(wrapDeg180(r - this.lastEmitAng.rotate)),
          Math.abs(tl - this.lastEmitAng.tilt),
          Math.abs(rk - this.lastEmitAng.rock)
        )
      : Infinity;
    if (angMoved > 0.14) {
      if (this.scanMode === 'body' && this.hasGoalSurface && this.currentNormal.lengthSq() > 0.5) {
        this.cb.pose.setBodySurfacePose(this.currentSurface, this.currentNormal, r, tl, rk, undefined, false);
      } else {
        this.cb.pose.rotate = r;
        this.cb.pose.tilt = tl;
        this.cb.pose.rock = rk;
        this.cb.pose.apply();
      }
      this.lastEmitAng = { rotate: r, tilt: tl, rock: rk };
      this.hasEmittedPose = true;
      this.cb.onUserMovedProbe();
      this.cb.onPoseChanged();
    }
    this.updateTelemetry(null);
  }

  async startWebcam(): Promise<void> {
    if (!navigator.mediaDevices?.getUserMedia) {
      this.telemetryEl.textContent = 'Webcam API requires HTTPS or localhost';
      return;
    }
    try {
      if (this.scanMode === 'body') {
        this.telemetryEl.textContent = 'Loading Body Pose AI…';
        void this.ensurePoseModel();
      }
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { width: { ideal: 1280 }, height: { ideal: 720 }, frameRate: { ideal: 30 }, facingMode: 'user' },
        audio: false,
      });
      this.demoMode = false;
      this.btnDemo.classList.remove('on');
      await this.startWithStream(stream);
    } catch (err: any) {
      this.telemetryEl.textContent = err?.message || 'Camera permission denied';
    }
  }

  /** Attach an arbitrary MediaStream (real webcam or synthetic canvas stream). */
  async startWithStream(stream: MediaStream): Promise<void> {
    this.stopTracking(false);
    this.stream = stream;
    this.video.srcObject = stream;
    (stream.getVideoTracks()[0] as any)?.requestFrame?.();
    await Promise.race([
      this.video.play().catch(() => {}),
      new Promise<void>((r) => setTimeout(r, 250)),
    ]);

    this.tracking = true;
    this.optOrigin = null;
    this.lastOptPos = null;
    this.hasEmittedPose = false;
    this.hasGoalSurface = false;
    this.lastVideoTime = -1;
    this.lastCvStepMs = 0;
    this.lastMarkerCenterNative = null;
    this.roiUsedLastFrame = false;
    this.lastFullArucoSearchMs = 0;
    this.lastRoiArucoSearchMs = 0;
    this.arucoMissStreak = 0;
    this.optYawRef = null;
    this.lastBodyAspect = null;
    this.lastBodyEstimate = null;
    this.poseWorker?.clearLatest();
    this.bodyMapper.resetFilters();
    if (!this.hasTareSurface) this.captureCurrentSurfaceAsTare();

    this.btnCam.textContent = this.demoMode
      ? (this.scanMode === 'body' ? '📷 Start Body Cam' : '📷 Start Webcam')
      : '⏹ Stop Cam';
    this.btnCam.classList.toggle('on', !this.demoMode);
    this.btnDemo.textContent = this.demoMode
      ? '⏹ Stop Demo'
      : (this.scanMode === 'body' ? '🧪 Demo Body' : '🧪 Demo Phone');
    this.btnDemo.classList.toggle('on', this.demoMode);
    this.cb.onTrackingChanged?.(true);

    const tick = () => {
      if (!this.tracking) return;
      this.processFrame();
      this.rafId = requestAnimationFrame(tick);
    };
    this.rafId = requestAnimationFrame(tick);
  }

  /** Built-in Demo Body Self-Scan cycling PENG -> S-FICB -> IA Hip -> Posterior PHPN without needing a physical webcam. */
  async startDemoBody(): Promise<void> {
    this.stopTracking(false);
    this.scanMode = 'body';
    this.demoMode = true;
    this.tracking = true;
    this.lastBodyAspect = null;
    this.lastBodyEstimate = null;
    this.hasEmittedPose = false;
    this.hasGoalSurface = false;
    this.poseWorker?.clearLatest();
    this.bodyMapper.resetFilters();
    this.updateModeUI();
    if (!this.hasTareSurface) this.captureCurrentSurfaceAsTare();

    this.btnCam.textContent = '📷 Start Body Cam';
    this.btnCam.classList.remove('on');
    this.btnDemo.textContent = '⏹ Stop Demo';
    this.btnDemo.classList.add('on');
    this.cb.onTrackingChanged?.(true);

    const canvas = document.createElement('canvas');
    canvas.width = 480;
    canvas.height = 360;
    const ctx = canvas.getContext('2d', { willReadFrequently: true })!;
    let stopped = false;
    const t0 = performance.now();

    const step = () => {
      if (stopped || !this.tracking) return;
      const t = (performance.now() - t0) / 1000;
      const frame = renderSyntheticBodyScanFrame(ctx, 480, 360, t, this.regionCtx.region, this.regionCtx.side);
      this.demoBodyPhaseRot = frame.phaseRotateDeg;
      this.demoBodyPhaseTilt = frame.phaseTiltDeg;
      this.processBodyFrame(canvas, frame.lm, t + 100);
      this.rafId = requestAnimationFrame(step);
    };

    this.demoCleanup = () => { stopped = true; };
    step();
  }

  /** Legacy Desk Marker virtual phone canvas animation. */
  async startDemoPhone(): Promise<void> {
    this.stopTracking(false);
    this.scanMode = 'desk';
    this.demoMode = true;
    this.tracking = true;
    this.optOrigin = null;
    this.lastOptPos = null;
    this.hasEmittedPose = false;
    this.updateModeUI();
    if (!this.hasTareSurface) this.captureCurrentSurfaceAsTare();

    this.btnCam.textContent = '📷 Start Webcam';
    this.btnCam.classList.remove('on');
    this.btnDemo.textContent = '⏹ Stop Demo';
    this.btnDemo.classList.add('on');
    this.cb.onTrackingChanged?.(true);

    const canvas = document.createElement('canvas');
    canvas.width = 480;
    canvas.height = 360;
    const ctx = canvas.getContext('2d')!;
    let stopped = false;
    const t0 = performance.now();

    const step = () => {
      if (stopped || !this.tracking) return;
      const t = (performance.now() - t0) / 1000;
      ctx.fillStyle = '#252b34';
      ctx.fillRect(0, 0, canvas.width, canvas.height);

      const cx = 240 + Math.sin(t * 0.9) * 62;
      const cy = 180 + Math.sin(t * 1.4) * 16;
      const rot = Math.sin(t * 0.65) * 0.14;
      const sc = 1.0 + Math.sin(t * 0.8) * 0.09;

      ctx.save();
      ctx.translate(cx, cy);
      ctx.rotate(rot);
      ctx.scale(sc, sc);
      ctx.fillStyle = '#0e1116';
      ctx.fillRect(-54, -112, 108, 224);
      drawDualMarkerCardCanvas(ctx, 0, -10, 84);
      ctx.fillStyle = '#ff8a3d';
      ctx.fillRect(-42, -94, 5, 168);
      ctx.fillStyle = '#18202a';
      ctx.fillRect(-42, 74, 84, 30);
      ctx.restore();

      this.processImageSource(canvas);
      this.rafId = requestAnimationFrame(step);
    };

    this.demoCleanup = () => { stopped = true; };
    step();
  }

  stopTracking(resetButtons = true): void {
    const wasTracking = this.tracking;
    this.tracking = false;
    cancelAnimationFrame(this.rafId);
    if (this.demoCleanup) {
      this.demoCleanup();
      this.demoCleanup = null;
    }
    if (this.stream) {
      for (const tr of this.stream.getTracks()) tr.stop();
      this.stream = null;
    }
    this.video.srcObject = null;
    this.demoMode = false;
    this.hasGoalSurface = false;
    this.lastVideoTime = -1;
    this.lastCvStepMs = 0;
    this.lastMarkerCenterNative = null;
    this.roiUsedLastFrame = false;
    this.lastFullArucoSearchMs = 0;
    this.lastRoiArucoSearchMs = 0;
    this.arucoMissStreak = 0;
    this.optYawRef = null;
    this.poseWorker?.clearLatest();
    if (resetButtons) {
      this.setSkeletonLockUI(false);
      this.btnCam.textContent = this.scanMode === 'body' ? '📷 Start Body Cam' : '📷 Start Webcam';
      this.btnCam.classList.add('on');
      this.btnDemo.textContent = this.scanMode === 'body' ? '🧪 Demo Body' : '🧪 Demo Phone';
      this.btnDemo.classList.remove('on');
      this.setTelemetry(
        this.scanMode === 'body'
          ? 'Camera stopped · Aim webcam at your Right Hip'
          : 'Camera stopped',
        true
      );
    }
    if (wasTracking) this.cb.onTrackingChanged?.(false);
  }

  private lastMapperEpoch = 0;

  private getSourceDims(src?: CanvasImageSource | null): { w: number; h: number } {
    const s: any = src ?? (this.video.videoWidth ? this.video : null);
    if (typeof HTMLVideoElement !== 'undefined' && s instanceof HTMLVideoElement) {
      return { w: s.videoWidth || CAP_W, h: s.videoHeight || CAP_H };
    }
    if (s) {
      const w = Number(s.naturalWidth || s.videoWidth || s.width) || 0;
      const h = Number(s.naturalHeight || s.videoHeight || s.height) || 0;
      if (w > 0 && h > 0) return { w, h };
    }
    return { w: CAP_W, h: CAP_H };
  }

  /**
   * Priority 3: Detect ArUco markers inside a crisp 360x360 native-resolution ROI crop
   * centered on the last detected marker / hand, falling back to decimated full-frame only when lost.
   */
  private mapRoiMarker(
    rm: DetectedMarker,
    sx0: number,
    sy0: number
  ): DetectedMarker {
    return {
      id: rm.id,
      corners: rm.corners.map((p) => ({ x: sx0 + p.x, y: sy0 + p.y })) as DetectedMarker['corners'],
      center: { x: sx0 + rm.center.x, y: sy0 + rm.center.y },
      area: rm.area,
      hamming: rm.hamming,
    };
  }

  private syncCameraIntrinsicsToFrame(vw: number, vh: number): void {
    if (!Number.isFinite(vw) || !Number.isFinite(vh) || vw <= 0 || vh <= 0) return;
    if (this.cameraIntrinsics.widthPx === vw && this.cameraIntrinsics.heightPx === vh) return;
    if (this.baseCameraIntrinsics?.calibrated) {
      this.cameraIntrinsics = transformIntrinsicsForCropResize(this.baseCameraIntrinsics, {
        outputW: vw,
        outputH: vh,
      });
    } else if (this.cameraIntrinsics.calibrated) {
      this.baseCameraIntrinsics = this.cameraIntrinsics;
      this.cameraIntrinsics = transformIntrinsicsForCropResize(this.baseCameraIntrinsics, {
        outputW: vw,
        outputH: vh,
      });
    } else {
      this.cameraIntrinsics = createDefaultUncalibratedIntrinsics(
        this.cameraIntrinsics.cameraKey || 'webcam:default',
        vw,
        vh,
      );
    }
  }

  private unmirrorMarkersForPnp(markers: DetectedMarker[], srcW: number): DetectedMarker[] {
    if (!this.bodyMapper.getFlipLR()) return markers;
    return markers.map((m) => ({
      ...m,
      corners: m.corners.map((p) => ({ x: srcW - p.x, y: p.y })) as DetectedMarker['corners'],
      center: { x: srcW - m.center.x, y: m.center.y },
    }));
  }

  private detectMarkersRoiFirst(src: CanvasImageSource, srcW: number, srcH: number): DetectedMarker[] {
    const isLiveVideo = typeof HTMLVideoElement !== 'undefined' && src instanceof HTMLVideoElement;
    const isBodyMode = this.scanMode === 'body';
    const allowMirrored = this.bodyMapper.getFlipLR();
    const nowMs = performance.now();

    // 1. Live Body Scan fast paths (ROI lock at 30 Hz, tightened hand crop + full-frame when unlocked)
    if (isLiveVideo && isBodyMode) {
      if (this.lastMarkerCenterNative) {
        if ((nowMs - this.lastRoiArucoSearchMs) < 31) {
          return this.arucoMissStreak === 0 ? this.markersDetected : [];
        }
        this.lastRoiArucoSearchMs = nowMs;
        if (srcW > ROI_SZ || srcH > ROI_SZ) {
          const cropW = Math.min(ROI_SZ, srcW);
          const cropH = Math.min(ROI_SZ, srcH);
          if (this.roiCanvas.width !== cropW || this.roiCanvas.height !== cropH) {
            this.roiCanvas.width = cropW;
            this.roiCanvas.height = cropH;
          }
          const sx0 = Math.max(0, Math.min(srcW - cropW, Math.round(this.lastMarkerCenterNative.x - cropW * 0.5)));
          const sy0 = Math.max(0, Math.min(srcH - cropH, Math.round(this.lastMarkerCenterNative.y - cropH * 0.5)));
          this.roiCtx.drawImage(src, sx0, sy0, cropW, cropH, 0, 0, cropW, cropH);
          const roiHits = detectMarkers(this.roiCtx.getImageData(0, 0, cropW, cropH), { allowMirrored });
          if (roiHits.length > 0) {
            const mapped = roiHits.map((rm) => this.mapRoiMarker(rm, sx0, sy0)).sort((a, b) => a.id - b.id);
            this.roiUsedLastFrame = true;
            this.arucoMissStreak = 0;
            this.lastMarkerCenterNative = {
              x: mapped.reduce((s, m) => s + m.center.x, 0) / mapped.length,
              y: mapped.reduce((s, m) => s + m.center.y, 0) / mapped.length,
            };
            return mapped;
          }
          this.roiUsedLastFrame = false;
          this.arucoMissStreak++;
          if (this.arucoMissStreak < 2) {
            return [];
          }
          this.lastMarkerCenterNative = null;
        }
      }

      // Unlocked body scan: alternate 320x320 2-pass hand crop (every 65ms) and 640x360 2-pass full-frame (every 240ms)
      const hint = this.bodyMapper.getProbeSearchCenterPx();
      if (hint && (nowMs - this.lastRoiArucoSearchMs) >= 65 && (srcW > 320 || srcH > 320)) {
        this.lastRoiArucoSearchMs = nowMs;
        const handCrop = 320;
        const cropW = Math.min(handCrop, srcW);
        const cropH = Math.min(handCrop, srcH);
        if (this.roiCanvas.width !== cropW || this.roiCanvas.height !== cropH) {
          this.roiCanvas.width = cropW;
          this.roiCanvas.height = cropH;
        }
        const sx0 = Math.max(0, Math.min(srcW - cropW, Math.round(hint.x - cropW * 0.5)));
        const sy0 = Math.max(0, Math.min(srcH - cropH, Math.round(hint.y - cropH * 0.5)));
        this.roiCtx.drawImage(src, sx0, sy0, cropW, cropH, 0, 0, cropW, cropH);
        const handHits = detectMarkers(this.roiCtx.getImageData(0, 0, cropW, cropH), { maxPasses: 2, allowMirrored });
        if (handHits.length > 0) {
          const mapped = handHits.map((rm) => this.mapRoiMarker(rm, sx0, sy0)).sort((a, b) => a.id - b.id);
          this.roiUsedLastFrame = true;
          this.arucoMissStreak = 0;
          this.lastMarkerCenterNative = {
            x: mapped.reduce((s, m) => s + m.center.x, 0) / mapped.length,
            y: mapped.reduce((s, m) => s + m.center.y, 0) / mapped.length,
          };
          return mapped;
        }
      }

      if ((nowMs - this.lastFullArucoSearchMs) < 240) {
        this.roiUsedLastFrame = false;
        return [];
      }
      this.lastFullArucoSearchMs = nowMs;
      this.roiUsedLastFrame = false;
      const decW = Math.min(CAP_W, srcW);
      const decH = Math.max(1, Math.round(srcH * (decW / srcW)));
      if (this.fullFrameCanvas.width !== decW || this.fullFrameCanvas.height !== decH) {
        this.fullFrameCanvas.width = decW;
        this.fullFrameCanvas.height = decH;
      }
      this.fullFrameCtx.drawImage(src, 0, 0, decW, decH);
      const scaleX = srcW / decW;
      const scaleY = srcH / decH;
      let markers = detectMarkers(this.fullFrameCtx.getImageData(0, 0, decW, decH), { maxPasses: 2, allowMirrored }).map((m) => ({
        id: m.id,
        corners: m.corners.map((p) => ({ x: p.x * scaleX, y: p.y * scaleY })) as DetectedMarker['corners'],
        center: { x: m.center.x * scaleX, y: m.center.y * scaleY },
        area: m.area * scaleX * scaleY,
        hamming: m.hamming,
      }));
      if (markers.length > 0 && (srcW > decW || srcH > decH)) {
        const refCenter = {
          x: markers.reduce((s, m) => s + m.center.x, 0) / markers.length,
          y: markers.reduce((s, m) => s + m.center.y, 0) / markers.length,
        };
        const cropW = Math.min(ROI_SZ, srcW);
        const cropH = Math.min(ROI_SZ, srcH);
        if (this.roiCanvas.width !== cropW || this.roiCanvas.height !== cropH) {
          this.roiCanvas.width = cropW;
          this.roiCanvas.height = cropH;
        }
        const sx0 = Math.max(0, Math.min(srcW - cropW, Math.round(refCenter.x - cropW * 0.5)));
        const sy0 = Math.max(0, Math.min(srcH - cropH, Math.round(refCenter.y - cropH * 0.5)));
        this.roiCtx.drawImage(src, sx0, sy0, cropW, cropH, 0, 0, cropW, cropH);
        const roiHits = detectMarkers(this.roiCtx.getImageData(0, 0, cropW, cropH), { allowMirrored }).map((rm) => this.mapRoiMarker(rm, sx0, sy0));
        if (roiHits.length >= markers.length) {
          markers = roiHits;
        } else if (roiHits.length > 0) {
          const byId = new Map<number, DetectedMarker>();
          for (const m of markers) byId.set(m.id, m);
          for (const rm of roiHits) {
            const prev = byId.get(rm.id);
            if (!prev || rm.area > prev.area) byId.set(rm.id, rm);
          }
          markers = Array.from(byId.values());
        }
      }
      markers.sort((a, b) => a.id - b.id);
      if (markers.length > 0) {
        this.arucoMissStreak = 0;
        this.lastMarkerCenterNative = {
          x: markers.reduce((s, m) => s + m.center.x, 0) / markers.length,
          y: markers.reduce((s, m) => s + m.center.y, 0) / markers.length,
        };
      } else {
        this.arucoMissStreak++;
        this.lastMarkerCenterNative = null;
      }
      return markers;
    }

    // 2. Desk mode or non-video still canvas/image path (immediate unthrottled detection for non-video)
    let searchCenter: PointXY | null =
      (isLiveVideo && this.arucoMissStreak >= 2) ? null : this.lastMarkerCenterNative;
    if (!searchCenter && isBodyMode) {
      const hint = this.bodyMapper.getProbeSearchCenterPx();
      if (hint) searchCenter = { x: hint.x, y: hint.y };
    }

    // 2a. Native-resolution 360x360 ROI crop fast path (zero full-frame cost when locked!)
    if (searchCenter && (srcW > ROI_SZ || srcH > ROI_SZ)) {
      const cropW = Math.min(ROI_SZ, srcW);
      const cropH = Math.min(ROI_SZ, srcH);
      if (this.roiCanvas.width !== cropW || this.roiCanvas.height !== cropH) {
        this.roiCanvas.width = cropW;
        this.roiCanvas.height = cropH;
      }
      const sx0 = Math.max(0, Math.min(srcW - cropW, Math.round(searchCenter.x - cropW * 0.5)));
      const sy0 = Math.max(0, Math.min(srcH - cropH, Math.round(searchCenter.y - cropH * 0.5)));
      this.roiCtx.drawImage(src, sx0, sy0, cropW, cropH, 0, 0, cropW, cropH);
      const roiHits = detectMarkers(this.roiCtx.getImageData(0, 0, cropW, cropH), { allowMirrored });
      if (roiHits.length > 0) {
        const mapped = roiHits
          .map((rm) => this.mapRoiMarker(rm, sx0, sy0))
          .sort((a, b) => a.id - b.id);
        this.roiUsedLastFrame = true;
        this.arucoMissStreak = 0;
        this.lastMarkerCenterNative = {
          x: mapped.reduce((s, m) => s + m.center.x, 0) / mapped.length,
          y: mapped.reduce((s, m) => s + m.center.y, 0) / mapped.length,
        };
        return mapped;
      }
    }

    // 2b. Fallback: aspect-preserving decimated full-frame search (640x360 at 720p, 640x480 at 4:3)
    this.roiUsedLastFrame = false;
    const decW = Math.min(CAP_W, srcW);
    const decH = Math.max(1, Math.round(srcH * (decW / srcW)));
    if (this.fullFrameCanvas.width !== decW || this.fullFrameCanvas.height !== decH) {
      this.fullFrameCanvas.width = decW;
      this.fullFrameCanvas.height = decH;
    }
    this.fullFrameCtx.drawImage(src, 0, 0, decW, decH);
    const scaleX = srcW / decW;
    const scaleY = srcH / decH;
    let markers = detectMarkers(this.fullFrameCtx.getImageData(0, 0, decW, decH), { allowMirrored }).map((m) => ({
      id: m.id,
      corners: m.corners.map((p) => ({ x: p.x * scaleX, y: p.y * scaleY })) as DetectedMarker['corners'],
      center: { x: m.center.x * scaleX, y: m.center.y * scaleY },
      area: m.area * scaleX * scaleY,
      hamming: m.hamming,
    }));

    // 2c. One-shot 360x360 native refinement when source > decW (recovers steeply tilted / small markers at 720p)
    if (srcW > decW || srcH > decH) {
      let refCenter: PointXY | null = null;
      if (markers.length > 0) {
        refCenter = {
          x: markers.reduce((s, m) => s + m.center.x, 0) / markers.length,
          y: markers.reduce((s, m) => s + m.center.y, 0) / markers.length,
        };
      } else if (!searchCenter && srcW >= 960 && (!isLiveVideo || (this.arucoMissStreak % 3 === 0))) {
        refCenter = { x: srcW * 0.5, y: srcH * 0.5 };
      }
      if (refCenter) {
        const cropW = Math.min(ROI_SZ, srcW);
        const cropH = Math.min(ROI_SZ, srcH);
        if (this.roiCanvas.width !== cropW || this.roiCanvas.height !== cropH) {
          this.roiCanvas.width = cropW;
          this.roiCanvas.height = cropH;
        }
        const sx0 = Math.max(0, Math.min(srcW - cropW, Math.round(refCenter.x - cropW * 0.5)));
        const sy0 = Math.max(0, Math.min(srcH - cropH, Math.round(refCenter.y - cropH * 0.5)));
        this.roiCtx.drawImage(src, sx0, sy0, cropW, cropH, 0, 0, cropW, cropH);
        const roiHits = detectMarkers(this.roiCtx.getImageData(0, 0, cropW, cropH), { allowMirrored }).map((rm) => this.mapRoiMarker(rm, sx0, sy0));
        if (roiHits.length >= markers.length && roiHits.length > 0) {
          markers = roiHits;
        } else if (roiHits.length > 0) {
          const byId = new Map<number, DetectedMarker>();
          for (const m of markers) byId.set(m.id, m);
          for (const rm of roiHits) {
            const prev = byId.get(rm.id);
            if (!prev || rm.area > prev.area) byId.set(rm.id, rm);
          }
          markers = Array.from(byId.values());
        }
      }
    }

    markers.sort((a, b) => a.id - b.id);
    if (markers.length > 0) {
      this.arucoMissStreak = 0;
      this.lastMarkerCenterNative = {
        x: markers.reduce((s, m) => s + m.center.x, 0) / markers.length,
        y: markers.reduce((s, m) => s + m.center.y, 0) / markers.length,
      };
    } else {
      this.arucoMissStreak++;
      if (!isLiveVideo || this.arucoMissStreak >= 2) {
        this.lastMarkerCenterNative = null;
      }
    }
    return markers;
  }

  /** Priority 3: Slowly cancel RelativeOrientationSensor yaw drift whenever both markers are visible. */
  private applyOpticalYawDriftCorrection(optPose: OpticalPose): void {
    this.lastOptPos = optPose.pos;
    this.optAngles = optPose.euler;
    if (!this.hasImu) {
      this.optYawRef = optPose.euler.rotate;
      return;
    }
    if (this.prevClutch || this.spaceClutch || this.frozen) return;
    if (this.optYawRef === null) {
      this.optYawRef = optPose.euler.rotate;
      return;
    }

    const optDeltaYaw = wrapDeg180(optPose.euler.rotate - this.optYawRef);
    if (this.grip === 'body') {
      const raw = this.computeRawBodyAngles(this.imuQuat);
      if (this.bodyBeamRefYaw === null) {
        this.bodyBeamRefYaw = raw.yaw;
        return;
      }
      const imuDeltaYaw = wrapDeg180(raw.yaw - this.bodyBeamRefYaw);
      const yawErr = wrapDeg180(imuDeltaYaw - optDeltaYaw);
      if (Math.abs(yawErr) < 45) {
        this.bodyBeamRefYaw = wrapDeg180(this.bodyBeamRefYaw + 0.08 * yawErr);
        this.frozenAngles = this.computeRelativeImuAngles();
      }
    } else {
      const ang = this.computeRelativeImuAngles();
      const yawErr = wrapDeg180(ang.rotate - optDeltaYaw);
      if (Math.abs(yawErr) < 45) {
        const qStep = new THREE.Quaternion().setFromAxisAngle(
          new THREE.Vector3(0, 0, 1),
          THREE.MathUtils.degToRad(0.08 * yawErr)
        );
        this.qTare.premultiply(qStep).normalize();
        this.frozenAngles = this.computeRelativeImuAngles();
      }
    }
  }

  private regionAnchorPx(est: BodyScanEstimate): PointXY {
    if (this.regionCtx.region === 'head_face') {
      return est.skeleton?.headCenter ?? est.skeleton?.head ?? est.sternalNotchPx;
    }
    if (this.regionCtx.region === 'neck_bp' || this.regionCtx.region === 'thorax_abd') {
      return est.sternalNotchPx;
    }
    if (this.regionCtx.region === 'spine_pain') {
      return {
        x: (est.hipCenterPx.x + est.leftHipPx.x) * 0.5,
        y: (est.hipCenterPx.y + est.leftHipPx.y) * 0.5,
      };
    }
    return this.regionCtx.side === 'left' ? est.leftHipPx : est.hipCenterPx;
  }

  /** Priority 4: Process WebXR ARCore 6-DoF probe stream (Mode A 2-Tap Calibration & Mode B 3.5cm Tag) across any body region & side. */
  private handleXr6Dof(xr: Xr6DofPayload, nowMs: number, isClutchNow: boolean): void {
    this.xrActive = true;
    this.xrMode = xr.mode;
    this.xrLastPktMs = nowMs;

    const p1Model = this.regionCtx.calWorld1;
    const p2Model = this.regionCtx.calWorld2;
    const TAG_ORIGIN_MODEL = p1Model.clone().add(new THREE.Vector3(0, 0.045, 0.002));

    let R_to_model = new THREE.Matrix4();
    let rawTipModel = new THREE.Vector3();

    if (xr.mode === 'asis_pubis') {
      if (!xr.asis || !xr.pubis) {
        this.telemetryEl.textContent = xr.asis
          ? `🚀 WebXR Mode A: Press bottom edge to ${this.regionCtx.tap2Label} & tap Tap 2…`
          : `🚀 WebXR Mode A: Press bottom edge to ${this.regionCtx.tap1Label} & tap Tap 1…`;
        return;
      }
      const calCheck = validateTwoPointCalibration(this.regionCtx.region, xr.asis, xr.pubis);
      if (!calCheck.valid) {
        const msg = `⚠️ Calibration rejected (${this.regionCtx.region}): ${calCheck.reason ?? 'invalid baseline'}`;
        this.setTelemetry(msg, true);
        if (nowMs - this.lastInvalidCalNoticeMs > 1500) {
          this.lastInvalidCalNoticeMs = nowMs;
          this.sendToPhone({
            v: COMPANION_PROTOCOL_VERSION,
            type: 'recalibrate_required',
            room: this.room,
            region: this.regionCtx.region,
            side: this.regionCtx.side,
            reason: 'invalid_distance',
            detail: calCheck.reason ?? `Measured ${(calCheck.distM * 100).toFixed(1)} cm out of anatomical bounds.`,
          });
        }
        return;
      }
      const pTap1 = new THREE.Vector3(xr.asis[0], xr.asis[1], xr.asis[2]);
      const pTap2 = new THREE.Vector3(xr.pubis[0], xr.pubis[1], xr.pubis[2]);
      const vAp = pTap2.clone().sub(pTap1);
      const distXr = vAp.length();
      if (distXr < 0.025) return;

      const regMap = computePostureInvariantXrToModel(
        p1Model,
        p2Model,
        pTap1,
        pTap2,
        xr.antHint,
        this.regionCtx.region,
        this.regionCtx.side,
      );
      R_to_model = regMap.R_to_model;
      rawTipModel.copy(regMap.mapPoint(new THREE.Vector3(xr.tip[0], xr.tip[1], xr.tip[2])));
    } else {
      // Mode B: W3C WebXR imageSpace
      R_to_model = new THREE.Matrix4().makeBasis(
        new THREE.Vector3(1, 0, 0),
        new THREE.Vector3(0, 0, 1),
        new THREE.Vector3(0, -1, 0)
      );
      if (xr.asis) {
        rawTipModel
          .set(xr.tip[0], xr.tip[1], xr.tip[2])
          .sub(new THREE.Vector3(xr.asis[0], xr.asis[1], xr.asis[2]))
          .applyMatrix4(R_to_model)
          .add(p1Model);
      } else {
        rawTipModel.set(xr.tip[0], xr.tip[1], xr.tip[2]).applyMatrix4(R_to_model).add(TAG_ORIGIN_MODEL);
      }
    }

    const rawCalCoords = xr.mode === 'asis_pubis'
      ? `A:${xr.asis?.map((v) => v.toFixed(3)).join(',')}|${xr.pubis?.map((v) => v.toFixed(3)).join(',')}`
      : 'B:waist_tag';
    if (this.xrRecalPending) {
      if (xr.mode === 'asis_pubis' && this.xrClearedCalCoords !== '' && rawCalCoords !== this.xrClearedCalCoords) {
        this.xrRecalPending = false;
        this.xrClearedCalCoords = '';
        this.renderOnboardingCard();
        this.refreshFusionStatusBadge();
      } else {
        if (this.xrClearedCalCoords === '' && xr.mode === 'asis_pubis') {
          this.xrClearedCalCoords = rawCalCoords;
        }
        this.setTelemetry(`⚠️ Re-calibration required for ${this.regionCtx.region} (${this.regionCtx.side}) — complete 2-point tap on phone`, true);
        return;
      }
    }
    this.xrLastRawCoords = rawCalCoords;
    const calKey = `${this.regionCtx.region}:${this.regionCtx.side}:${rawCalCoords}`;
    const calChanged = calKey !== this.xrLastCalKey;
    if (calChanged) {
      this.xrWebcamPelvisShiftModel.set(0, 0, 0);
      this.xrWebcamFiducialOffsetModel.set(0, 0, 0);
      this.xrHybridLastCamMs = 0;
      if (this.lastBodyEstimate?.valid) {
        const anchorPx = this.regionAnchorPx(this.lastBodyEstimate);
        this.xrCalWebcamRef = { hipPx: { ...anchorPx }, pxPerM: this.lastBodyEstimate.pxPerMeter, tsSec: nowMs / 1000 };
      } else {
        this.xrCalWebcamRef = null;
      }
    }

    const releaseClutchNow = !isClutchNow && this.xrClutchActive;
    if (isClutchNow) {
      if (!this.xrClutchActive) {
        this.xrClutchActive = true;
        this.xrClutchStartTarget.copy(rawTipModel);
      }
      return;
    }
    if (releaseClutchNow) {
      this.xrClutchActive = false;
      if (this.xrHasLastTarget) {
        this.xrClutchOffsetModel.add(this.xrLastTargetModel.clone().sub(rawTipModel));
      }
    }
    this.xrLastTargetModel.copy(rawTipModel);
    this.xrHasLastTarget = true;
    if (this.frozen) return;

    const hasCamFusion = this.xrHybridLastCamMs > 0;
    if (
      !calChanged &&
      !releaseClutchNow &&
      this.hasEmittedPose &&
      !hasCamFusion &&
      this.xrLastRawTip &&
      this.xrLastRawQ
    ) {
      const dx = xr.tip[0] - this.xrLastRawTip[0];
      const dy = xr.tip[1] - this.xrLastRawTip[1];
      const dz = xr.tip[2] - this.xrLastRawTip[2];
      const qDot = Math.abs(
        xr.q[0] * this.xrLastRawQ[0] +
        xr.q[1] * this.xrLastRawQ[1] +
        xr.q[2] * this.xrLastRawQ[2] +
        xr.q[3] * this.xrLastRawQ[3]
      );
      if (dx * dx + dy * dy + dz * dz < 2.5e-8 && 1 - qDot < 1e-6) {
        return;
      }
    }
    const camFusionLive = hasCamFusion && (nowMs - this.xrHybridLastCamMs) < 2500;
    const tipModel = rawTipModel.clone().add(this.xrClutchOffsetModel);
    if (xr.mode === 'asis_pubis' && hasCamFusion) {
      tipModel.sub(this.xrWebcamPelvisShiftModel);
    }
    if (hasCamFusion) {
      tipModel.add(this.xrWebcamFiducialOffsetModel);
    }

    const qXr = new THREE.Quaternion(xr.q[0], xr.q[1], xr.q[2], xr.q[3]).normalize();
    // Physical probe orientation: -X_phone = Medial (+lat), +X_phone (orange notch) = Lateral (-lat), +Y_phone = handle up
    const latModel = new THREE.Vector3(-1, 0, 0).applyQuaternion(qXr).applyMatrix4(R_to_model).normalize();
    const yPhoneModel = new THREE.Vector3(0, 1, 0).applyQuaternion(qXr).applyMatrix4(R_to_model).normalize();
    const beamRayModel = yPhoneModel.clone().negate();
    this.bodyMapper.setPhoneImuHint({
      live: true,
      quat: qXr,
      beamAzimuthRad: Math.atan2(-beamRayModel.x, -beamRayModel.z),
      beamWorld: beamRayModel,
      tsMs: nowMs,
    });

    // Post-v5.1 radial-first 5-ray fan anchored on side-correct anatomical region core
    const sign = this.regionCtx.side === 'left' ? -1 : 1;
    const core = computeRegionalXrCore(this.regionCtx.region, this.regionCtx.side, this.regionCtx.podCenter, tipModel);
    const radialOut = tipModel.clone().sub(core);
    if (radialOut.lengthSq() < 1e-6) radialOut.set(0, 0, 1);
    radialOut.normalize();
    const rayLen = Math.max(0.38, tipModel.distanceTo(core) + 0.12);
    const yAxis = new THREE.Vector3(0, 1, 0);
    const radPlus18 = radialOut.clone().applyAxisAngle(yAxis, THREE.MathUtils.degToRad(18)).normalize();
    const radMinus18 = radialOut.clone().applyAxisAngle(yAxis, THREE.MathUtils.degToRad(-18)).normalize();
    const yShift = tipModel.y >= core.y ? 0.03 : -0.03;
    const shiftedCore = new THREE.Vector3(core.x, core.y + yShift, core.z);

    const rayCandidates: Array<{ origin: THREE.Vector3; dir: THREE.Vector3 }> = [
      { origin: core.clone().addScaledVector(radialOut, rayLen), dir: radialOut.clone().negate() },
      { origin: tipModel.clone().addScaledVector(beamRayModel, -0.12), dir: beamRayModel.clone() },
      { origin: core.clone().addScaledVector(radPlus18, rayLen), dir: radPlus18.clone().negate() },
      { origin: core.clone().addScaledVector(radMinus18, rayLen), dir: radMinus18.clone().negate() },
      { origin: shiftedCore.clone().addScaledVector(radialOut, rayLen), dir: radialOut.clone().negate() },
    ];
    let rayDir = rayCandidates[0].dir;
    let hit = null;
    for (const rc of rayCandidates) {
      const h = this.raycastSkin(rc.origin, rc.dir);
      if (h) {
        hit = h;
        rayDir = rc.dir;
        break;
      }
    }

    let hitPt: THREE.Vector3;
    let outNormal: THREE.Vector3;
    if (hit) {
      hitPt = hit.point;
      outNormal = smoothSkinNormal(hit, rayDir);
    } else {
      // Closest point on regional cylinder + tangential hold (never silently drop lateral XR frames)
      const cylRadii: Record<BodyRegionId, number> = {
        head_face: 0.095,
        neck_bp: 0.068,
        thorax_abd: 0.145,
        spine_pain: 0.14,
        hip: 0.135,
        lower_limb: 0.075,
        upper_limb: 0.052,
      };
      const rad = cylRadii[this.regionCtx.region] ?? 0.12;
      const hx = tipModel.x - core.x;
      const hz = tipModel.z - core.z;
      const hLen = Math.hypot(hx, hz);
      const cylNormal = hLen > 1e-4
        ? new THREE.Vector3(hx / hLen, 0, hz / hLen)
        : new THREE.Vector3(-sign * 0.15, 0, 0.99).normalize();
      const cylPt = new THREE.Vector3(core.x + cylNormal.x * rad, core.y, core.z + cylNormal.z * rad);
      if (this.hasTareSurface && this.currentNormal.lengthSq() > 0.5) {
        hitPt = this.currentSurface.clone().lerp(cylPt, 0.35);
        outNormal = this.currentNormal.clone().lerp(cylNormal, 0.35).normalize();
      } else {
        hitPt = cylPt;
        outNormal = cylNormal;
      }
    }
    const inwardMm = tipModel.clone().sub(hitPt).dot(outNormal.clone().negate()) * 1000;
    const targetPress = THREE.MathUtils.clamp(8 + inwardMm, 2, 28);
    this.xrSmoothedPressMm += 0.55 * (targetPress - this.xrSmoothedPressMm);

    this.currentSurface.copy(hitPt);
    this.currentNormal.copy(outNormal);
    this.hasTareSurface = true;

    const cls = classifyRegionZone(this.regionCtx.region, hitPt, outNormal, this.regionCtx.side, this.regionCtx.podWorldOffset);
    this.lastBodyZone = cls.zone;
    this.autoPressMm = this.xrSmoothedPressMm;

    const xrAspect: BodyAspect =
      outNormal.z < -0.35 ? 'POSTERIOR' : Math.abs(outNormal.x) > 0.72 ? 'LATERAL' : 'ANTERIOR';
    if (this.syncCamera && xrAspect !== this.lastBodyAspect) {
      this.lastBodyAspect = xrAspect;
      const cp = aspectCameraPose(xrAspect, this.regionCtx.region, this.regionCtx.side, this.regionCtx.podWorldOffset);
      this.cb.onBodyAspectChanged?.(xrAspect, cp.pos, cp.target);
    }

    const baseBeam = outNormal.clone().negate().normalize();
    const baseLat = new THREE.Vector3().crossVectors(baseBeam, new THREE.Vector3(0, 1, 0));
    if (baseLat.lengthSq() < 1e-4) baseLat.set(1, 0, 0);
    baseLat.normalize();
    if ((baseBeam.z < -0.15 || baseBeam.z > 0.25) && baseLat.x * sign < 0) baseLat.negate();
    const baseElev = new THREE.Vector3().crossVectors(baseLat, baseBeam).normalize();

    const latTang = latModel.clone().addScaledVector(baseBeam, -latModel.dot(baseBeam));
    if (latTang.lengthSq() < 1e-4) latTang.copy(baseLat);
    else latTang.normalize();

    const rotDeg = Math.atan2(-latTang.dot(baseElev), latTang.dot(baseLat)) * (180 / Math.PI);
    const fanElev = new THREE.Vector3().crossVectors(latTang, baseBeam).normalize();
    const pyE = yPhoneModel.dot(fanElev);
    const pyN = yPhoneModel.dot(outNormal);
    const rawPitchDeg = Math.hypot(pyE, pyN) >= 0.12
      ? -Math.atan2(pyE, pyN) * (180 / Math.PI)
      : (this.xrPitchOffsetDeg ?? 0);
    const rawRockDeg = Math.asin(THREE.MathUtils.clamp(latModel.dot(baseBeam), -0.99, 0.99)) * (180 / Math.PI);

    if (calChanged || this.xrPitchOffsetDeg === null) {
      this.xrLastCalKey = calKey;
      this.xrPitchOffsetDeg = rawPitchDeg;
      this.xrRockOffsetDeg = rawRockDeg;
    } else if (releaseClutchNow) {
      this.xrPitchOffsetDeg = wrapDeg180(rawPitchDeg - this.frozenAngles.tilt);
      this.xrRockOffsetDeg = rawRockDeg - this.frozenAngles.rock;
    }

    const tiltDeg = THREE.MathUtils.clamp(wrapDeg180(rawPitchDeg - this.xrPitchOffsetDeg), -55, 55);
    const rockDeg = THREE.MathUtils.clamp(rawRockDeg - this.xrRockOffsetDeg, -40, 40);
    const pressRounded = Math.round(this.xrSmoothedPressMm * 10) / 10;
    this.xrLastRawTip = [xr.tip[0], xr.tip[1], xr.tip[2]];
    this.xrLastRawQ = [xr.q[0], xr.q[1], xr.q[2], xr.q[3]];
    const prevPress = this.cb.pose.press;

    this.cb.pose.setBodySurfacePose(
      hitPt,
      outNormal,
      rotDeg,
      tiltDeg,
      rockDeg,
      pressRounded,
      false
    );
    this.frozenAngles = {
      rotate: this.cb.pose.rotate,
      tilt: this.cb.pose.tilt,
      rock: this.cb.pose.rock,
    };
    const distMoved = this.hasEmittedPose ? hitPt.distanceTo(this.lastEmitPos) : Infinity;
    const angMoved = this.hasEmittedPose
      ? Math.max(
          Math.abs(wrapDeg180(this.cb.pose.rotate - this.lastEmitAng.rotate)),
          Math.abs(this.cb.pose.tilt - this.lastEmitAng.tilt),
          Math.abs(this.cb.pose.rock - this.lastEmitAng.rock)
        )
      : Infinity;
    const pressMoved = this.hasEmittedPose ? Math.abs(pressRounded - prevPress) : Infinity;
    if (calChanged || releaseClutchNow || distMoved > 0.00016 || angMoved > 0.12 || pressMoved > 0.15) {
      this.lastEmitPos.copy(hitPt);
      this.lastEmitAng = { ...this.frozenAngles };
      this.hasEmittedPose = true;
      this.cb.onUserMovedProbe();
      this.cb.onPoseChanged();
    }
    const xrSrcTag = hasCamFusion
      ? (xr.mode === 'waist_tag'
          ? '🚀 WebXR+Cam Tag'
          : (camFusionLive ? '🚀 WebXR+Cam 6-DoF' : '🚀 WebXR+Cam (Hold)'))
      : (xr.mode === 'waist_tag' ? '🚀 WebXR Tag' : '🚀 WebXR 6-DoF');
    this.setTelemetry(
      `${this.lastBodyZone} · ${xrSrcTag} · Press:${pressRounded.toFixed(0)}mm · R:${this.cb.pose.rotate.toFixed(0)}° T:${this.cb.pose.tilt.toFixed(0)}°`
    );
  }

  /** Frame-rate-independent 60/120 Hz damped interpolation of probe surface contact & normal. */
  private stepSmoothBodyPose(nowMs: number): void {
    const isClutch = this.prevClutch || this.spaceClutch;
    if (!this.hasGoalSurface || isClutch || this.frozen) return;

    const dt = Math.max(0.004, Math.min(0.12, (nowMs - this.lastSmoothStepMs) / 1000));
    this.lastSmoothStepMs = nowMs;

    const alphaPos = 1 - Math.exp(-dt / 0.068);
    const alphaNorm = 1 - Math.exp(-dt / 0.085);

    if (this.currentSurface.distanceTo(this.goalSurface) > 0.00016) {
      this.currentSurface.lerp(this.goalSurface, alphaPos);
    }
    this.currentNormal.lerp(this.goalNormal, alphaNorm).normalize();

    let rot = this.cb.pose.rotate;
    let tilt = this.cb.pose.tilt;
    let rock = this.cb.pose.rock;

    if (this.hasImu) {
      rot = this.frozenAngles.rotate;
      tilt = this.frozenAngles.tilt;
      rock = this.frozenAngles.rock;
    } else if (this.demoMode) {
      rot = this.demoBodyPhaseRot;
      tilt = this.demoBodyPhaseTilt;
      rock = 0;
    }

    this.cb.pose.setBodySurfacePose(this.currentSurface, this.currentNormal, rot, tilt, rock, undefined, false);

    const distMoved = this.hasEmittedPose ? this.currentSurface.distanceTo(this.lastEmitPos) : Infinity;
    const angMoved = this.hasEmittedPose
      ? Math.max(
          Math.abs(wrapDeg180(rot - this.lastEmitAng.rotate)),
          Math.abs(tilt - this.lastEmitAng.tilt),
          Math.abs(rock - this.lastEmitAng.rock)
        )
      : Infinity;

    if (distMoved > 0.00016 || angMoved > 0.12) {
      this.lastEmitPos.copy(this.currentSurface);
      this.lastEmitAng = { rotate: rot, tilt, rock };
      this.hasEmittedPose = true;
      this.cb.onUserMovedProbe();
      this.cb.onPoseChanged();
    }
  }

  private processFrame(): void {
    if (this.video.readyState < 2 || !this.video.videoWidth) return;
    const nowMs = performance.now();
    const vTime = this.video.currentTime;
    const isNewFrame = (vTime !== this.lastVideoTime || vTime === 0) && (nowMs - this.lastCvStepMs >= 30);

    if (isNewFrame) {
      this.lastVideoTime = vTime;
      this.lastCvStepMs = nowMs;
      if (this.scanMode === 'body') {
        this.processBodyFrame(this.video, undefined, nowMs / 1000);
      } else {
        this.processImageSource(this.video, nowMs / 1000);
      }
    } else if (this.scanMode === 'body' && !(this.xrActive && nowMs - this.xrLastPktMs < 1500)) {
      // Smoothly advance probe motion at 60/120 Hz display refresh rate between 30 Hz webcam frames
      this.stepSmoothBodyPose(nowMs);
    }
  }

  private computeWrappedOpticalRay(dHoriz: number, dVert: number): { origin: THREE.Vector3; dir: THREE.Vector3; hit: THREE.Intersection | null } {
    const camRight = new THREE.Vector3(1, 0, 0).applyQuaternion(this.cb.camera.quaternion);
    camRight.y = 0;
    if (camRight.lengthSq() < 1e-4) camRight.set(1, 0, 0);
    camRight.normalize();

    const core = computeRegionalXrCore(
      this.regionCtx.region,
      this.regionCtx.side,
      this.regionCtx.podCenter,
      this.tareSurface,
    );
    const tareRad = new THREE.Vector3(this.tareSurface.x - core.x, 0, this.tareSurface.z - core.z);
    const rEff = Math.max(0.06, tareRad.length());
    const signWrap = Math.sign(tareRad.clone().cross(camRight).y) || 1;
    const theta = signWrap * (dHoriz / rEff);
    const wrappedRad = tareRad.lengthSq() > 1e-6
      ? tareRad.clone().applyAxisAngle(new THREE.Vector3(0, 1, 0), theta)
      : camRight.clone().multiplyScalar(rEff);
    const wrappedOut = wrappedRad.clone().normalize();
    const candY = this.tareSurface.y + dVert;
    const origin = new THREE.Vector3(core.x, candY, core.z).addScaledVector(wrappedOut, rEff + 0.18);
    const dir = wrappedOut.clone().negate();
    let hit = this.raycastSkin(origin, dir, rEff + 0.24);
    if (!hit && this.hasImu && this.grip === 'body') {
      const dec = computeDecoupledImuBeamAzimuthRad(this.qTare, this.imuQuat);
      const imuOut = dec.beamWorld.clone().negate();
      imuOut.y = 0;
      if (imuOut.lengthSq() > 1e-4) {
        imuOut.normalize();
        const imuOrig = new THREE.Vector3(core.x, candY, core.z).addScaledVector(imuOut, rEff + 0.18);
        const imuDir = imuOut.clone().negate();
        const h2 = this.raycastSkin(imuOrig, imuDir, rEff + 0.24);
        if (h2) {
          return { origin: imuOrig, dir: imuDir, hit: h2 };
        }
      }
    }
    if (!hit) {
      const coreDir = new THREE.Vector3(core.x, candY, core.z).sub(origin).normalize();
      hit = this.raycastSkin(origin, coreDir, rEff + 0.24);
      if (hit) return { origin, dir: coreDir, hit };
    }
    return { origin, dir, hit };
  }

  /** Detect Body Pose (off-thread worker) + 360x360 ROI ArUco markers, project probe onto Right Hip 3D skin, and draw AR skeleton. */
  public processBodyFrame(
    src: CanvasImageSource,
    lmOverride?: PoseLandmark2D[] | null,
    nowSec: number = performance.now() / 1000
  ): { aspect: BodyAspect | null; zone: string } {
    const { w: srcW, h: srcH } = this.getSourceDims(src);
    this.syncCameraIntrinsicsToFrame(srcW, srcH);
    const epoch = this.bodyMapper.getResetEpoch();
    if (epoch !== this.lastMapperEpoch) {
      this.lastMapperEpoch = epoch;
      this.hasGoalSurface = false;
    }

    const markers = this.detectMarkersRoiFirst(src, srcW, srcH);
    this.markersDetected = markers;
    const pnpMarkers = this.unmirrorMarkersForPnp(markers, srcW);

    // Dual-marker 6-DoF yaw drift cancellation whenever both S25 markers are visible
    const optDual = pnpMarkers.length >= 2
      ? estimatePhonePose(
          pnpMarkers,
          srcW,
          srcH,
          this.markerCalibration.markerSpacingM,
          this.markerCalibration.markerSizeM,
          this.cameraIntrinsics
        )
      : null;
    if (optDual) {
      this.applyOpticalYawDriftCorrection(optDual);
    }

    let lm: PoseLandmark2D[] | null = lmOverride ?? null;
    let worldLm: PoseLandmark2D[] | null = lmOverride ?? null;
    let bodyPoseInferred = false;
    if (
      lmOverride === undefined &&
      !this.bodyMapper.hasLapCalibration() &&
      !this.bodyMapper.getOverrideLandmarks() &&
      this.poseWorker?.isReady()
    ) {
      const nowMs = nowSec * 1000;
      if (this.poseWorker.canAcceptFrame(nowMs)) {
        const scale = Math.min(1, POSE_W / srcW, POSE_H / srcH);
        const decW = Math.max(1, Math.round(srcW * scale));
        const decH = Math.max(1, Math.round(srcH * scale));
        if (this.captureCanvas.width !== decW || this.captureCanvas.height !== decH) {
          this.captureCanvas.width = decW;
          this.captureCanvas.height = decH;
        }
        this.capCtx.drawImage(src, 0, 0, decW, decH);
        this.poseWorker.submitFrame(
          this.captureCanvas,
          nowMs,
          this.bodyMapper.getTorsoCenterHintNorm(srcW)
        );
      }
      const latest = this.poseWorker.getLatest();
      if (latest && (performance.now() / 1000 - latest.tsSec) < 2.5) {
        lm = latest.lm;
        worldLm = latest.worldLm;
        bodyPoseInferred = !!latest.inferred;
        this.bodyMapper.setVisionAux({
          face: latest.face ?? null,
          hands: latest.hands ?? null,
          faceReady: !!latest.faceReady,
          handReady: !!latest.handReady,
          visionBudgetDegraded: !!latest.visionBudgetDegraded,
          tsSec: latest.tsSec,
        });
      } else {
        this.bodyMapper.setVisionAux(null);
      }
    } else {
      const latestAux = this.poseWorker?.isReady() ? this.poseWorker.getLatest() : null;
      if (latestAux && (performance.now() / 1000 - latestAux.tsSec) < 2.5) {
        this.bodyMapper.setVisionAux({
          face: latestAux.face ?? null,
          hands: latestAux.hands ?? null,
          faceReady: !!latestAux.faceReady,
          handReady: !!latestAux.handReady,
          visionBudgetDegraded: !!latestAux.visionBudgetDegraded,
          tsSec: latestAux.tsSec,
        });
      } else {
        this.bodyMapper.setVisionAux(null);
      }
    }

    const est = this.bodyMapper.estimate(lm, worldLm, markers, srcW, srcH, nowSec);
    this.lastBodyEstimate = est;
    const xrLive = this.xrActive && (performance.now() - this.xrLastPktMs < 1500);
    this.updateVisionBadges(est, xrLive);
    if (est?.valid && !bodyPoseInferred) {
      this.fusionEstimator.ingest({
        schemaVersion: SCHEMA_VERSION,
        source: 'webcam_body_pose',
        sessionId: this.activeSessionId ?? `body_${this.room}`,
        sequence: Math.floor(nowSec * 1000),
        captureTimestampMs: nowSec * 1000,
        receiveTimestampMs: performance.now(),
        frameId: 'WEBCAM_CAM',
        axesObserved: { position: false, orientation: false, depth: false },
        quality: est.trackingQuality === 'LOCKED' ? 0.9 : 0.65,
        status: est.trackingQuality === 'HELD' ? 'stale' : 'ok',
        calibrationRevision: this.calibrationRevision,
        provenance: 'measured',
      });
    }
    let target = null;
    if (est?.valid) {
      if (!xrLive && this.syncCamera && est.aspect !== this.lastBodyAspect) {
        this.lastBodyAspect = est.aspect;
        const cp = aspectCameraPose(est.aspect, this.regionCtx.region, this.regionCtx.side, this.regionCtx.podWorldOffset);
        this.cb.onBodyAspectChanged?.(est.aspect, cp.pos, cp.target);
      }
      if (this.lastBodyPhiDeg !== null && Math.abs(wrapDeg180(est.phiViewDeg - this.lastBodyPhiDeg)) > 45) {
        this.bodyBeamRefYaw = null;
      }
      this.lastBodyPhiDeg = est.phiViewDeg;

      target = this.bodyMapper.projectToActiveSkin(est, this.cb.skin, smoothSkinNormal, nowSec);

      if (xrLive) {
        if (this.xrMode === 'asis_pubis') {
          const anchorPx = this.regionAnchorPx(est);
          if (!this.xrCalWebcamRef) {
            this.xrCalWebcamRef = {
              hipPx: { ...anchorPx },
              pxPerM: est.pxPerMeter,
              tsSec: nowSec,
            };
          } else if (est.trackingQuality !== 'HELD') {
            const dPxX = anchorPx.x - this.xrCalWebcamRef.hipPx.x;
            const dPxY = anchorPx.y - this.xrCalWebcamRef.hipPx.y;
            const dMedM = (dPxX * est.uMedPx.x + dPxY * est.uMedPx.y) / est.pxPerMeter;
            const dCranM = (dPxX * est.uCranPx.x + dPxY * est.uCranPx.y) / est.pxPerMeter;
            const phiR = THREE.MathUtils.degToRad(est.phiViewDeg);
            const shiftGoal = new THREE.Vector3(
              THREE.MathUtils.clamp(dMedM * Math.cos(phiR), -0.25, 0.25),
              THREE.MathUtils.clamp(dCranM, -0.25, 0.25),
              THREE.MathUtils.clamp(-dMedM * Math.sin(phiR), -0.25, 0.25)
            );
            this.xrWebcamPelvisShiftModel.lerp(shiftGoal, 0.40);
            this.xrHybridCamUsed = true;
            this.xrHybridLastCamMs = performance.now();
          }
        }
        const frontalDualOk =
          est.probeSource === 'aruco' &&
          markers.length >= 2 &&
          target &&
          Math.abs(target.outwardNormal.x) < 0.55 &&
          (est.arucoConfidence ?? 0) >= 0.72 &&
          this.xrHasLastTarget;
        if (frontalDualOk && target) {
          const baseTip = this.xrLastTargetModel.clone().add(this.xrClutchOffsetModel);
          if (this.xrMode === 'asis_pubis') baseTip.sub(this.xrWebcamPelvisShiftModel);
          const resid = new THREE.Vector3(
            target.point.x - baseTip.x,
            target.point.y - baseTip.y,
            0
          );
          if (resid.length() <= 0.085) {
            this.xrWebcamFiducialOffsetModel.lerp(resid, 0.22);
            this.xrHybridCamUsed = true;
            this.xrHybridLastCamMs = performance.now();
          }
        } else if (this.xrWebcamFiducialOffsetModel.lengthSq() > 1e-8) {
          // Decay frontal webcam fiducial offset during lateral views so it never fights WebXR 6-DoF.
          this.xrWebcamFiducialOffsetModel.multiplyScalar(0.92);
          if (this.xrWebcamFiducialOffsetModel.lengthSq() < 1e-8) {
            this.xrWebcamFiducialOffsetModel.set(0, 0, 0);
          }
        }
      }
    }

    const lapPrompt =
      this.lapCalStep === 1 ? `TAP 1/2: Click ${this.regionCtx.tap1Label}` :
      this.lapCalStep === 2 ? `TAP 2/2: Click ${this.regionCtx.tap2Label}` : null;

    drawBodyAROverlay(
      this.pCtx,
      src,
      srcW,
      srcH,
      this.preview.width,
      this.preview.height,
      this.mount === 'facing',
      est,
      target,
      markers,
      this.lapClick1,
      lapPrompt,
      xrLive ? '🚀6DoF+CAM' : null
    );

    const isClutch = this.prevClutch || this.spaceClutch;
    const nowMs = nowSec * 1000;
    if (!xrLive && target && !isClutch && !this.frozen) {
      this.goalSurface.copy(target.point);
      this.goalNormal.copy(target.outwardNormal);
      this.lastBodyZone = target.zone;
      this.autoPressMm = target.autoPressMm;

      if (
        !this.hasGoalSurface ||
        Math.abs(nowMs - this.lastSmoothStepMs) > 600 ||
        this.currentSurface.distanceTo(target.point) > 0.14
      ) {
        this.currentSurface.copy(target.point);
        this.currentNormal.copy(target.outwardNormal);
        this.hasGoalSurface = true;
        this.lastSmoothStepMs = nowMs;
      }
      this.stepSmoothBodyPose(nowMs);
    } else if (!xrLive && !target && markers.length > 0 && !isClutch && !this.frozen) {
      // Seamless Optical Fiducial 6-DoF fallback when phone markers are visible without body landmarks
      const optPose = optDual ?? estimatePhonePose(
        pnpMarkers,
        srcW,
        srcH,
        this.markerCalibration.markerSpacingM,
        this.markerCalibration.markerSizeM,
        this.cameraIntrinsics
      );
      if (optPose) {
        this.lastOptPos = optPose.pos;
        this.optAngles = optPose.euler;
        if (!this.hasTareSurface) this.captureCurrentSurfaceAsTare();
        if (!this.optOrigin) {
          this.optOrigin = [...optPose.pos];
          this.optBaseAngles = { ...optPose.euler };
          this.lastBodyZone = 'Optical Fiducial Probe';
          this.fx.reset(0, nowSec);
          this.fy.reset(0, nowSec);
          this.fz.reset(0, nowSec);
        } else {
          const dx = this.fx.filter(optPose.pos[0] - this.optOrigin[0], nowSec);
          const dy = this.fy.filter(optPose.pos[1] - this.optOrigin[1], nowSec);
          const dHoriz = THREE.MathUtils.clamp((this.mount === 'facing' ? -dx : dx) * this.sensitivity * 0.85, -0.22, 0.22);
          const dVert = THREE.MathUtils.clamp(-dy * this.sensitivity * 0.85, -0.14, 0.14);

          const { dir: rayDir, hit } = this.computeWrappedOpticalRay(dHoriz, dVert);
          if (hit) {
            const hitPt = hit.point;
            const hitN = smoothSkinNormal(hit, rayDir);
            this.currentSurface.copy(hitPt);
            this.currentNormal.copy(hitN);
            this.lastBodyZone = 'Optical Fiducial Probe';

            const rot = this.hasImu
              ? this.frozenAngles.rotate
              : Math.max(-180, Math.min(180, this.fRot.filter(optPose.euler.rotate - this.optBaseAngles.rotate, nowSec)));
            const tilt = this.hasImu
              ? this.frozenAngles.tilt
              : Math.max(-45, Math.min(45, this.fTilt.filter(optPose.euler.tilt - this.optBaseAngles.tilt, nowSec)));
            const rock = this.hasImu
              ? this.frozenAngles.rock
              : Math.max(-35, Math.min(35, this.fRock.filter(optPose.euler.rock - this.optBaseAngles.rock, nowSec)));

            this.cb.pose.setBodySurfacePose(hitPt, hitN, rot, tilt, rock, undefined, false);
            const distMoved = this.hasEmittedPose ? hitPt.distanceTo(this.lastEmitPos) : Infinity;
            const angMoved = this.hasEmittedPose
              ? Math.max(
                  Math.abs(wrapDeg180(rot - this.lastEmitAng.rotate)),
                  Math.abs(tilt - this.lastEmitAng.tilt),
                  Math.abs(rock - this.lastEmitAng.rock)
                )
              : Infinity;
            if (distMoved > 0.00016 || angMoved > 0.12 || !this.hasEmittedPose) {
              this.lastEmitPos.copy(hitPt);
              this.lastEmitAng = { rotate: rot, tilt, rock };
              this.hasEmittedPose = true;
              this.cb.onUserMovedProbe();
              this.cb.onPoseChanged();
            }
          }
        }
      }
    }

    const hz = this.imuCountWindow.length;
    const p = this.cb.pose;
    if (!xrLive) {
      const srcTag = (est?.probeSource === 'aruco' || markers.length > 0)
        ? `ArUco ${markers.length}/2${this.roiUsedLastFrame ? '(ROI)' : ''}`
        : (est?.probeSource === 'hand' ? 'Hand' : (est?.probeSource === 'hold' ? 'Hand(Hold)' : 'NoProbe'));
      const imuTag = this.hasImu ? `IMU ${hz}Hz` : (this.demoMode ? 'Demo' : (this.poseLoading ? 'AI Loading…' : (this.poseError ? 'Lap Cal Only' : 'Cam Only')));
      const zoneTag = target?.zone ?? (markers.length > 0 ? (this.lastBodyZone || 'Optical Fiducial Locked') : (this.lastBodyZone || 'Show torso/hip or phone beacon'));
      this.setTelemetry(`${zoneTag} · ${srcTag}+${imuTag} · R:${p.rotate.toFixed(0)}° T:${p.tilt.toFixed(0)}°`);
    }

    return { aspect: est?.aspect ?? this.lastBodyAspect, zone: target?.zone ?? this.lastBodyZone };
  }

  /** Detect Dual-Marker ArUco targets in Desk Marker mode, update preview overlay, and fuse 6-DoF probe pose. */
  public processImageSource(src: CanvasImageSource, nowSec: number = performance.now() / 1000): OpticalPose | null {
    const { w: srcW, h: srcH } = this.getSourceDims(src);
    this.syncCameraIntrinsicsToFrame(srcW, srcH);
    const markers = this.detectMarkersRoiFirst(src, srcW, srcH);
    this.markersDetected = markers;
    const pnpMarkers = this.unmirrorMarkersForPnp(markers, srcW);

    // Draw scaled preview + overlay quads
    this.pCtx.drawImage(src, 0, 0, this.preview.width, this.preview.height);
    const sx = this.preview.width / srcW, sy = this.preview.height / srcH;
    for (const m of markers) {
      this.pCtx.strokeStyle = '#3ef095';
      this.pCtx.lineWidth = 2;
      this.pCtx.beginPath();
      this.pCtx.moveTo(m.corners[0].x * sx, m.corners[0].y * sy);
      for (let i = 1; i < 4; i++) this.pCtx.lineTo(m.corners[i].x * sx, m.corners[i].y * sy);
      this.pCtx.closePath();
      this.pCtx.stroke();
      this.pCtx.fillStyle = '#ff8a3d';
      this.pCtx.fillRect(m.corners[0].x * sx - 3, m.corners[0].y * sy - 3, 6, 6);
      this.pCtx.font = '700 10px monospace';
      this.pCtx.fillStyle = '#3ef095';
      this.pCtx.fillText(`ID${m.id}`, m.center.x * sx - 10, m.center.y * sy + 3);
    }

    const optPose = estimatePhonePose(
      pnpMarkers,
      srcW,
      srcH,
      this.markerCalibration.markerSpacingM,
      this.markerCalibration.markerSizeM,
      this.cameraIntrinsics
    );
    if (optPose) {
      this.fusionEstimator.ingest({
        schemaVersion: SCHEMA_VERSION,
        source: 'webcam_aruco',
        sessionId: this.activeSessionId ?? `desk_${this.room}`,
        sequence: Math.floor(nowSec * 1000),
        captureTimestampMs: nowSec * 1000,
        receiveTimestampMs: performance.now(),
        frameId: 'WEBCAM_CAM',
        positionM: [optPose.pos[0], optPose.pos[1], optPose.pos[2]],
        axesObserved: { position: true, orientation: true, depth: false },
        quality: markers.length >= 2 ? 0.92 : 0.72,
        status: 'ok',
        calibrationRevision: this.calibrationRevision,
        provenance: 'measured',
      });
      this.refreshFusionStatusBadge();
    }
    if (!optPose) {
      if (markers.length === 0) {
        this.pCtx.fillStyle = 'rgba(9,13,18,0.80)';
        this.pCtx.fillRect(0, this.preview.height - 22, this.preview.width, 22);
        this.pCtx.fillStyle = '#ffd07a';
        this.pCtx.font = '700 10.5px Inter, system-ui, sans-serif';
        this.pCtx.textAlign = 'center';
        this.pCtx.fillText('Desk Marker Mode · Tap "🧍 Body Scan" above to track body', this.preview.width * 0.5, this.preview.height - 8);
        this.pCtx.textAlign = 'start';
      }
      this.updateTelemetry(null);
      return null;
    }

    if (markers.length >= 2) this.applyOpticalYawDriftCorrection(optPose);
    this.lastOptPos = optPose.pos;
    this.optAngles = optPose.euler;
    const isClutch = this.prevClutch || this.spaceClutch;
    if (isClutch || this.frozen) {
      this.updateTelemetry(optPose);
      return optPose;
    }

    if (!this.optOrigin) {
      this.optOrigin = [...optPose.pos];
      this.optBaseAngles = { ...optPose.euler };
      if (!this.hasTareSurface) this.captureCurrentSurfaceAsTare();
      this.fx.reset(0, nowSec);
      this.fy.reset(0, nowSec);
      this.fz.reset(0, nowSec);
      this.updateTelemetry(optPose);
      return optPose;
    }

    const tSec = nowSec;
    const dx = this.fx.filter(optPose.pos[0] - this.optOrigin[0], tSec);
    const dy = this.fy.filter(optPose.pos[1] - this.optOrigin[1], tSec);
    const dz = this.fz.filter(optPose.pos[2] - this.optOrigin[2], tSec);

    const sens = this.sensitivity;
    const dHoriz = (this.mount === 'facing' ? -dx : dx) * sens * 0.95;
    const dVert = (this.mount === 'facing' ? -dz : -dy) * sens * 0.95;

    const { dir: rayDir, hit } = this.computeWrappedOpticalRay(dHoriz, dVert);
    if (hit) {
      const hitPt = hit.point;
      const hitN = smoothSkinNormal(hit, rayDir);
      this.currentSurface.copy(hitPt);
      this.currentNormal.copy(hitN);

      if (!this.hasImu) {
        const dRot = optPose.euler.rotate - this.optBaseAngles.rotate;
        const dTilt = optPose.euler.tilt - this.optBaseAngles.tilt;
        const dRock = optPose.euler.rock - this.optBaseAngles.rock;
        this.cb.pose.rotate = Math.max(-180, Math.min(180, this.fRot.filter(dRot, tSec)));
        this.cb.pose.tilt = Math.max(-45, Math.min(45, this.fTilt.filter(dTilt, tSec)));
        this.cb.pose.rock = Math.max(-35, Math.min(35, this.fRock.filter(dRock, tSec)));
      }
      this.cb.pose.placeOnSurface(hitPt, hitN, true);

      const distMoved = this.hasEmittedPose ? hitPt.distanceTo(this.lastEmitPos) : Infinity;
      const angMoved = this.hasEmittedPose
        ? Math.max(
            Math.abs(wrapDeg180(this.cb.pose.rotate - this.lastEmitAng.rotate)),
            Math.abs(this.cb.pose.tilt - this.lastEmitAng.tilt),
            Math.abs(this.cb.pose.rock - this.lastEmitAng.rock)
          )
        : Infinity;

      if (distMoved > 0.00016 || angMoved > 0.12) {
        this.lastEmitPos.copy(hitPt);
        this.lastEmitAng = { rotate: this.cb.pose.rotate, tilt: this.cb.pose.tilt, rock: this.cb.pose.rock };
        this.hasEmittedPose = true;
        this.cb.onUserMovedProbe();
        this.cb.onPoseChanged();
      }
    }
    this.updateTelemetry(optPose);
    return optPose;
  }

  private updateTelemetry(optPose: OpticalPose | null): void {
    const hz = this.imuCountWindow.length;
    const mk = this.markersDetected.length;
    const isClutch = this.prevClutch || this.spaceClutch;
    const p = this.cb.pose;
    const st = this.fusionEstimator.getState();
    const modeTag = isClutch ? 'CLUTCH' : (this.frozen ? 'FROZEN' : (this.hasImu ? `IMU ${hz}Hz` : (st !== 'UNINITIALISED' ? st : 'OPTICAL')));
    if (this.scanMode === 'body') {
      const zTag = this.lastBodyZone || 'Body Idle';
      this.setTelemetry(`${zTag} · ${modeTag} · R:${p.rotate.toFixed(0)}° T:${p.tilt.toFixed(0)}° Rk:${p.rock.toFixed(0)}°`);
      return;
    }
    const posStr = optPose
      ? `(${(optPose.pos[0] * 100).toFixed(1)}, ${(optPose.pos[2] * 100).toFixed(0)}cm)`
      : (this.tracking ? 'searching…' : 'cam off');
    const deskHint = mk === 0 ? ' · Tap 🧍 Body Scan for body tracking' : '';
    this.setTelemetry(`Mk:${mk}/2 · ${modeTag} · R:${p.rotate.toFixed(0)}° T:${p.tilt.toFixed(0)}° Rk:${p.rock.toFixed(0)}° · ${posStr}${deskHint}`);
  }

  public getTrackingState(): TrackingState {
    return this.fusionEstimator.getState();
  }

  public getFusionEstimator(): MultimodalPoseEstimator {
    return this.fusionEstimator;
  }

  public getCapabilities(): CapabilityReport | null {
    return this.capabilities;
  }

  public getCalibrationStatus() {
    return {
      calibrationRevision: this.calibrationRevision,
      cameraCalibrated: this.cameraIntrinsics.calibrated,
      cameraReprojectionRmsPx: this.cameraIntrinsics.reprojectionRmsPx,
      markerCalibrated: this.markerCalibration.calibrated,
      markerSizeMm: Number((this.markerCalibration.markerSizeM * 1000).toFixed(2)),
      markerSpacingMm: Number((this.markerCalibration.markerSpacingM * 1000).toFixed(2)),
      depthProvenance: this.capabilities?.depthSensing.provenance ?? 'unavailable',
      protocolVersion: COMPANION_PROTOCOL_VERSION,
    };
  }

  public injectTrackingMeasurement(m: TrackingMeasurement) {
    const res = this.fusionEstimator.ingest(m);
    if (this.recordingEnabled) this.sessionRecorder.recordMeasurement(m);
    this.refreshFusionStatusBadge();
    return res;
  }

  public stepFusion(nowMs: number = performance.now()) {
    const snap = this.fusionEstimator.step(nowMs);
    this.refreshFusionStatusBadge();
    return snap;
  }

  public setSessionRecording(enabled: boolean): void {
    this.recordingEnabled = enabled;
    if (enabled && !this.sessionRecorder.isEnabled()) {
      this.sessionRecorder.start({
        regionId: this.regionCtx.region,
        side: this.regionCtx.side,
        calibrationRevision: this.calibrationRevision,
      });
    } else if (!enabled && this.sessionRecorder.isEnabled()) {
      this.sessionRecorder.stop();
    }
  }

  public exportSessionRecordingJson(): string {
    return this.sessionRecorder.toJSON(true);
  }

  public downloadMultiMarkerAccessorySvg(): void {
    const svg = generateMultiMarkerAccessorySVG({
      markerSizeMm: this.markerCalibration.markerSizeM * 1000,
      markerSpacingMm: this.markerCalibration.markerSpacingM * 1000,
    });
    const blob = new Blob([svg], { type: 'image/svg+xml;charset=utf-8' });
    const u = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = u;
    a.download = 'sonobody_multi_marker_rig_100mm_scale.svg';
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(u), 2000);
  }

  getDebugState() {
    const st = this.fusionEstimator.getState();
    const qual = this.fusionEstimator.getQualitySummary();
    return {
      protocolVersion: COMPANION_PROTOCOL_VERSION,
      room: this.room,
      region: this.regionCtx.region,
      side: this.regionCtx.side,
      presetId: this.regionCtx.presetId,
      tap1Label: this.regionCtx.tap1Label,
      tap2Label: this.regionCtx.tap2Label,
      scanMode: this.scanMode,
      tracking: this.tracking,
      trackingState: st,
      calibrationRevision: this.calibrationRevision,
      cameraCalibrated: this.cameraIntrinsics.calibrated,
      markerCalibrated: this.markerCalibration.calibrated,
      fusionQuality: qual,
      hasImu: this.hasImu,
      sensorSource: this.sensorSource,
      grip: this.grip,
      frozen: this.frozen,
      skeletonFrozen: this.bodyMapper.isSkeletonFrozen(),
      clutch: this.prevClutch || this.spaceClutch,
      markersDetected: this.markersDetected.map((m) => m.id),
      roiUsedLastFrame: this.roiUsedLastFrame,
      xrActive: this.xrActive,
      xrMode: this.xrMode,
      aspectOverride: this.bodyMapper.getAspectOverride(),
      xrHybridCamUsed: this.xrHybridCamUsed,
      xrWebcamPelvisShiftMm: this.xrWebcamPelvisShiftModel.toArray().map((v) => Number((v * 1000).toFixed(2))),
      xrWebcamFiducialOffsetMm: this.xrWebcamFiducialOffsetModel.toArray().map((v) => Number((v * 1000).toFixed(2))),
      currentPressMm: this.cb.pose.press,
      lastOptPos: this.lastOptPos,
      currentSurface: this.currentSurface.toArray(),
      lastBodyAspect: this.lastBodyAspect,
      lastBodyZone: this.lastBodyZone,
      lastTrackingQuality: this.lastBodyEstimate?.trackingQuality ?? null,
      hasSynthesizedSkeleton: !!this.lastBodyEstimate?.skeleton,
      lastHipCenterPx: this.lastBodyEstimate?.hipCenterPx ?? null,
      lastSternalNotchPx: this.lastBodyEstimate?.sternalNotchPx ?? null,
      autoPressMm: this.autoPressMm,
      hasLapCalibration: this.bodyMapper.hasLapCalibration(),
      poseLoaded: !!this.poseWorker?.isReady(),
      imuHz: this.imuCountWindow.length,
      cloudPeerId: this.cloudPeerId,
      rtcConnected: this.rtcConnected,
      phoneLinked: this.phoneLinked,
      phoneLegacyOutdated: this.phoneLegacyOutdated,
      xrRecalPending: this.xrRecalPending,
      lastOnboardingState: this.lastOnboardingState,
    };
  }

  dispose(): void {
    if (this.linkWatchdogTimer !== null) {
      window.clearInterval(this.linkWatchdogTimer);
      this.linkWatchdogTimer = null;
    }
    this.recordingEnabled = false;
    this.stopTracking();
    this.poseWorker?.dispose();
    this.bc?.close();
    this.sse?.close();
    try { this.hostPeer?.destroy(); } catch {}
    if (this.qrZoomModal) { this.qrZoomModal.remove(); this.qrZoomModal = null; }
    if (this.arTagPrintModal) { this.arTagPrintModal.remove(); this.arTagPrintModal = null; }
    if (this.keyDownFn) window.removeEventListener('keydown', this.keyDownFn);
    if (this.keyUpFn) window.removeEventListener('keyup', this.keyUpFn);
  }
}
