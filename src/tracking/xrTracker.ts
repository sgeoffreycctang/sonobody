import * as THREE from 'three';
import type { CompanionPacketV4, CompanionXrPayload } from '../companion/protocol';
import type { BodyLaterality, BodyRegionId, TrackingMeasurement } from '../core/contracts';
import type { QuatTuple, RigidTransform3D, Vec3Tuple } from '../core/coordinateFrames';

/**
 * D5 WebXR 6-DoF Tracker & RTT Clock Synchronization.
 *
 * - Estimates clock offset & linear clock drift from RTT ping/pong exchanges
 *   (`hostTime = remoteCaptureTime + offsetMs + driftCorr`), explicitly handling
 *   valid positive, zero (0), and negative clock offsets!
 * - Emits typed `TrackingMeasurement` records (`phone_webxr` / `phone_aruco_tag`)
 *   while separating WebXR local 6-DoF VIO pose from raw ToF depth (`depth: false`).
 * - Applies device-to-probe extrinsic (`T_device_probe` or lever arm) strictly once.
 */

export interface ClockSyncSample {
  tClientSendMs: number;
  tServerMs: number;
  tClientRecvMs: number;
  rttMs: number;
  offsetMs: number;
}

export interface ClockSyncState {
  synced: boolean;
  offsetMs: number;
  driftMsPerSec: number;
  refClientMs: number;
  minRttMs: number;
  lastRttMs: number;
  sampleCount: number;
}

export class ClockSyncTracker {
  private samples: ClockSyncSample[] = [];
  private maxSamples: number;
  private offsetMs = 0;
  private driftMsPerSec = 0;
  private refClientMs = 0;
  private minRttMs = Number.POSITIVE_INFINITY;
  private lastRttMs = 0;
  private synced = false;

  constructor(maxSamples = 24) {
    this.maxSamples = Math.max(4, maxSamples);
  }

  reset(): void {
    this.samples = [];
    this.offsetMs = 0;
    this.driftMsPerSec = 0;
    this.refClientMs = 0;
    this.minRttMs = Number.POSITIVE_INFINITY;
    this.lastRttMs = 0;
    this.synced = false;
  }

  /**
   * Record RTT sample from phone-initiated ping (`tClientSendMs`, `tServerMs`, `tClientRecvMs`)
   * such that `tHost = tPhone + offsetMs` (matches `protocol.ts:estimateClockOffsetFromRtt`).
   */
  recordPhonePingHost(tClientSendMs: number, tServerMs: number, tClientRecvMs: number): ClockSyncSample {
    const rttMs = Math.max(0, tClientRecvMs - tClientSendMs);
    const midpoint = tClientSendMs + rttMs * 0.5;
    const offsetMs = tServerMs - midpoint;
    return this.pushSample({
      tClientSendMs,
      tServerMs,
      tClientRecvMs,
      rttMs,
      offsetMs,
    });
  }

  /**
   * Record RTT sample from host-initiated ping (`tHostSendMs`, `tPhoneMs`, `tHostRecvMs`)
   * such that `tHost = tPhone + offsetMs`.
   */
  recordHostPingPhone(tHostSendMs: number, tPhoneMs: number, tHostRecvMs: number): ClockSyncSample {
    const rttMs = Math.max(0, tHostRecvMs - tHostSendMs);
    const hostMid = tHostSendMs + rttMs * 0.5;
    const offsetMs = hostMid - tPhoneMs;
    return this.pushSample({
      tClientSendMs: tPhoneMs,
      tServerMs: hostMid,
      tClientRecvMs: tPhoneMs + rttMs,
      rttMs,
      offsetMs,
    });
  }

  private pushSample(sample: ClockSyncSample): ClockSyncSample {
    this.samples.push(sample);
    if (this.samples.length > this.maxSamples) {
      this.samples.shift();
    }
    this.lastRttMs = sample.rttMs;
    if (sample.rttMs < this.minRttMs) {
      this.minRttMs = sample.rttMs;
    }

    // Use lowest-RTT samples (top 50% with smallest RTT) to minimize asymmetric queuing bias
    const sortedByRtt = [...this.samples].sort((a, b) => a.rttMs - b.rttMs);
    const keepCount = Math.max(1, Math.ceil(sortedByRtt.length * 0.5));
    const best = sortedByRtt.slice(0, keepCount);

    // Weighted least squares of offset vs midpoint time if span >= 500 ms
    const times = best.map((s) => s.tClientSendMs + s.rttMs * 0.5);
    const tMin = Math.min(...times);
    const tMax = Math.max(...times);
    if (best.length >= 3 && tMax - tMin >= 500) {
      let wSum = 0;
      let tMean = 0;
      let oMean = 0;
      const weights = best.map((s) => 1 / Math.max(1, s.rttMs * s.rttMs));
      for (let i = 0; i < best.length; i++) {
        wSum += weights[i];
        tMean += weights[i] * times[i];
        oMean += weights[i] * best[i].offsetMs;
      }
      tMean /= wSum;
      oMean /= wSum;
      let num = 0;
      let den = 0;
      for (let i = 0; i < best.length; i++) {
        const dtSec = (times[i] - tMean) / 1000;
        const doff = best[i].offsetMs - oMean;
        num += weights[i] * dtSec * doff;
        den += weights[i] * dtSec * dtSec;
      }
      this.refClientMs = tMean;
      this.offsetMs = oMean;
      // Clamp drift estimate to sane hardware quartz tolerances (+/- 5000 ppm = +/- 5 ms/s)
      const rawDrift = den > 1e-6 ? num / den : 0;
      this.driftMsPerSec = Math.max(-5, Math.min(5, rawDrift));
    } else if (best.length === 1) {
      this.refClientMs = times[0];
      this.offsetMs = best[0].offsetMs;
      this.driftMsPerSec = 0;
    } else {
      let wSum = 0;
      let oSum = 0;
      for (const s of best) {
        const w = 1 / Math.max(1, s.rttMs + 1);
        wSum += w;
        oSum += w * s.offsetMs;
      }
      this.refClientMs = times[0];
      this.offsetMs = oSum / wSum;
      this.driftMsPerSec = 0;
    }

    this.synced = true;
    return sample;
  }

  /**
   * Align a remote capture timestamp to the local host clock.
   * Explicitly supports positive, zero (0), and negative clock offsets!
   */
  toHostTimeMs(remoteCaptureMs: number): number {
    if (!this.synced) return remoteCaptureMs;
    const dtSec = (remoteCaptureMs - this.refClientMs) / 1000;
    return remoteCaptureMs + this.offsetMs + this.driftMsPerSec * dtSec;
  }

  getState(): ClockSyncState {
    return {
      synced: this.synced,
      offsetMs: this.offsetMs,
      driftMsPerSec: this.driftMsPerSec,
      refClientMs: this.refClientMs,
      minRttMs: this.minRttMs,
      lastRttMs: this.lastRttMs,
      sampleCount: this.samples.length,
    };
  }
}

export interface XrTrackerOptions {
  calibrationRevision?: number;
  T_device_probe?: RigidTransform3D;
}

export class XrTracker {
  private clockSync: ClockSyncTracker;
  private calibrationRevision: number;
  private T_device_probe: RigidTransform3D | null;
  private activeSessionId: string | null = null;

  constructor(options: XrTrackerOptions = {}) {
    this.clockSync = new ClockSyncTracker();
    this.calibrationRevision = options.calibrationRevision ?? 1;
    this.T_device_probe = options.T_device_probe ?? null;
  }

  setCalibrationRevision(rev: number): void {
    this.calibrationRevision = rev;
  }

  setDeviceToProbeTransform(transform: RigidTransform3D | null): void {
    this.T_device_probe = transform;
  }

  getClockSync(): ClockSyncTracker {
    return this.clockSync;
  }

  reset(sessionId?: string): void {
    this.clockSync.reset();
    this.activeSessionId = sessionId ?? null;
  }

  recordClockPingPong(tClientSendMs: number, tServerMs: number, tClientRecvMs: number): ClockSyncSample {
    return this.clockSync.recordPhonePingHost(tClientSendMs, tServerMs, tClientRecvMs);
  }

  /**
   * Convert a v4 companion WebXR packet (`pose` with `xr` payload) into a typed
   * `TrackingMeasurement` with aligned clock offset and explicit `depth: false` provenance.
   */
  processCompanionPacket(
    packet: CompanionPacketV4,
    receiveTimestampMs: number,
  ): TrackingMeasurement | null {
    if (packet.type !== 'pose' || !packet.xr) return null;
    if (!this.activeSessionId) this.activeSessionId = packet.sessionId;
    const xr: CompanionXrPayload = packet.xr;
    const qDev = new THREE.Quaternion(...xr.q).normalize();
    let posM: Vec3Tuple = [xr.tip[0], xr.tip[1], xr.tip[2]];
    let quat: QuatTuple = [qDev.x, qDev.y, qDev.z, qDev.w];

    if (this.T_device_probe) {
      const qProbe = new THREE.Quaternion(...this.T_device_probe.rotationQuat).normalize();
      const offset = new THREE.Vector3(...this.T_device_probe.translationM).applyQuaternion(qDev);
      posM = [xr.tip[0] + offset.x, xr.tip[1] + offset.y, xr.tip[2] + offset.z];
      const qOut = qDev.clone().multiply(qProbe).normalize();
      quat = [qOut.x, qOut.y, qOut.z, qOut.w];
    }

    const syncState = this.clockSync.getState();
    const isImageTrack = xr.mode === 'waist_tag' && xr.depthProvenance === 'webxr_image_tracking';
    const quality = isImageTrack ? (xr.tagTracked ? 0.92 : 0.45) : 0.88;
    const posStd = isImageTrack && xr.tagTracked ? 0.004 : 0.008;
    const rotStd = 0.015;

    return {
      schemaVersion: '4.0.0',
      source: isImageTrack ? 'phone_aruco_tag' : 'phone_webxr',
      sessionId: packet.sessionId,
      sequence: packet.seq,
      captureTimestampMs: packet.captureTimestampMs,
      receiveTimestampMs,
      clockOffsetMs: syncState.synced ? syncState.offsetMs : 0,
      frameId: 'XR_LOCAL',
      positionM: posM,
      orientation: quat,
      axesObserved: { position: true, orientation: true, depth: false },
      covariance: [
        posStd * posStd,
        posStd * posStd,
        posStd * posStd,
        rotStd * rotStd,
        rotStd * rotStd,
        rotStd * rotStd,
      ],
      quality,
      status: isImageTrack && !xr.tagTracked ? 'degraded' : 'ok',
      calibrationRevision: this.calibrationRevision,
      provenance: 'measured',
    };
  }
}

/**
 * Pure decoupled IMU beam azimuth in WHOLE_BODY coordinates (+X patient left, +Y cranial, +Z anterior).
 *
 * Phone body-grip convention: beam axis is `[0, -1, 0]` (charging port toward skin), screen normal is `[0, 0, 1]`.
 * At tare (`qRel = identity`), beam points anterior-to-posterior `[0, 0, -1]` (`azimuthRad = 0`).
 * Pure in-plane probe spin around `[0, -1, 0]` produces zero change in beam vector and zero azimuth drift,
 * and continuous sweeps past `±55°` (`0° -> 65° -> 95° -> 120°`) never wrap-reset back to anterior.
 */
export function computeDecoupledImuBeamAzimuthRad(
  qTare: THREE.Quaternion,
  qCurrent: THREE.Quaternion,
): { azimuthRad: number; beamWorld: THREE.Vector3 } {
  const qT = qTare.clone().normalize();
  const qC = qCurrent.clone().normalize();
  const qRel = qT.clone().invert().multiply(qC).normalize();
  const beamLocal = new THREE.Vector3(0, -1, 0);

  // Measure horizontal beam rotation around Earth ENU +Z (patient cranial +Y) whenever the beam
  // has sufficient horizontal projection so tilted tare grips don't mix roll/pitch into yaw.
  const b0 = beamLocal.clone().applyQuaternion(qT);
  const b1 = beamLocal.clone().applyQuaternion(qC);
  const h0 = Math.hypot(b0.x, b0.y);
  const h1 = Math.hypot(b1.x, b1.y);

  let azimuthRad = 0;
  let elevY = 0;
  if (h0 >= 0.25 && h1 >= 0.25) {
    // Signed CCW angle from h0 to h1 around Earth +Z -> matches WHOLE_BODY (-sin(az), 0, -cos(az)).
    const cross = b0.x * b1.y - b0.y * b1.x;
    const dot = b0.x * b1.x + b0.y * b1.y;
    azimuthRad = Math.atan2(cross, dot);
    elevY = THREE.MathUtils.clamp(b1.z - b0.z, -0.95, 0.95);
  } else {
    // Fallback for nearly vertical beams (e.g. supine anterior scan): use relative phone frame.
    const bRel = beamLocal.clone().applyQuaternion(qRel);
    const mapped = new THREE.Vector3(-bRel.x, bRel.z, bRel.y);
    azimuthRad = Math.atan2(-mapped.x, -mapped.z);
    elevY = THREE.MathUtils.clamp(mapped.y, -0.95, 0.95);
  }

  if (!Number.isFinite(azimuthRad)) azimuthRad = 0;
  const horiz = Math.sqrt(Math.max(1e-6, 1 - elevY * elevY));
  const beamWorld = new THREE.Vector3(
    -Math.sin(azimuthRad) * horiz,
    elevY,
    -Math.cos(azimuthRad) * horiz,
  ).normalize();
  return { azimuthRad, beamWorld };
}

function canonicalTapOutwardNormal(region: BodyRegionId, side: BodyLaterality): THREE.Vector3 {
  const sign = side === 'left' ? -1 : 1;
  switch (region) {
    case 'spine_pain':
      return new THREE.Vector3(0, 0, -1).normalize();
    case 'head_face':
      return new THREE.Vector3(-sign * 0.42, 0.05, 0.90).normalize();
    case 'neck_bp':
      return new THREE.Vector3(-sign * 0.22, 0.16, 0.96).normalize();
    case 'thorax_abd':
      return new THREE.Vector3(-sign * 0.12, 0, 0.99).normalize();
    case 'hip':
      return new THREE.Vector3(-sign * 0.15, 0, 0.99).normalize();
    case 'lower_limb':
      return new THREE.Vector3(sign * 0.30, 0, 0.95).normalize();
    case 'upper_limb':
      return new THREE.Vector3(-sign * 0.35, 0, 0.94).normalize();
    default:
      return new THREE.Vector3(-sign * 0.15, 0, 0.99).normalize();
  }
}

/**
 * Posture-invariant WebXR 2-tap registration triad (`R_to_model`) + anisotropic axial/transverse scaling.
 * Uses `antHintXr` (average `-beam` normal captured during Tap 1 & Tap 2) mapped to each region's
 * canonical outward skin normal so upright and supine postures yield consistent model frames across
 * both horizontal (`hip` PENG, `neck_bp` ISB) and vertical (`lower_limb` ACB, `upper_limb`, `spine_pain`) chords.
 */
export function computePostureInvariantXrToModel(
  p1Model: THREE.Vector3,
  p2Model: THREE.Vector3,
  pTap1Xr: THREE.Vector3,
  pTap2Xr: THREE.Vector3,
  antHintXr: THREE.Vector3 | readonly [number, number, number] | null | undefined,
  region: BodyRegionId,
  side: BodyLaterality,
): {
  R_to_model: THREE.Matrix4;
  axialScale: number;
  transverseScale: number;
  mapPoint: (ptXr: THREE.Vector3) => THREE.Vector3;
} {
  const vModel = p2Model.clone().sub(p1Model);
  const distModel = Math.max(1e-6, vModel.length());
  const e1m = vModel.clone().divideScalar(distModel);

  const vXr = pTap2Xr.clone().sub(pTap1Xr);
  const distXr = Math.max(1e-6, vXr.length());
  const e1x = vXr.clone().divideScalar(distXr);

  const nTap = canonicalTapOutwardNormal(region, side);
  const antVec = antHintXr
    ? (antHintXr instanceof THREE.Vector3
        ? antHintXr.clone()
        : new THREE.Vector3(antHintXr[0], antHintXr[1], antHintXr[2]))
    : null;
  const hasAnt = Boolean(antVec && Number.isFinite(antVec.lengthSq()) && antVec.lengthSq() > 1e-6);
  if (hasAnt && antVec) antVec.normalize();

  const useAntHint = Boolean(hasAnt && antVec && antVec.clone().cross(e1x).length() >= 0.28);

  const e2m = new THREE.Vector3();
  const e2x = new THREE.Vector3();

  if (useAntHint && antVec) {
    e2m.copy(nTap).addScaledVector(e1m, -nTap.dot(e1m));
    if (e2m.lengthSq() < 0.25 * 0.25) {
      e2m.set(0, 0, 1).addScaledVector(e1m, -e1m.z);
      if (e2m.lengthSq() < 0.25 * 0.25) {
        e2m.set(0, 1, 0).addScaledVector(e1m, -e1m.y);
      }
    }
    e2m.normalize();
    e2x.copy(antVec).addScaledVector(e1x, -antVec.dot(e1x)).normalize();
  } else {
    e2m.set(0, 1, 0).addScaledVector(e1m, -e1m.y);
    if (e2m.lengthSq() < 0.25) {
      e2m.copy(nTap).addScaledVector(e1m, -nTap.dot(e1m));
      if (e2m.lengthSq() < 0.04) {
        e2m.set(0, 0, 1).addScaledVector(e1m, -e1m.z);
      }
    }
    e2m.normalize();

    e2x.set(0, 1, 0).addScaledVector(e1x, -e1x.y);
    if (e2x.lengthSq() < 0.25) {
      if (hasAnt && antVec && antVec.clone().cross(e1x).lengthSq() > 1e-4) {
        e2x.copy(antVec).addScaledVector(e1x, -antVec.dot(e1x));
      } else {
        e2x.set(0, 0, 1).addScaledVector(e1x, -e1x.z);
      }
    }
    e2x.normalize();
  }

  const e3m = new THREE.Vector3().crossVectors(e1m, e2m).normalize();
  const e3x = new THREE.Vector3().crossVectors(e1x, e2x).normalize();

  const M_model = new THREE.Matrix4().makeBasis(e1m, e2m, e3m);
  const M_xr = new THREE.Matrix4().makeBasis(e1x, e2x, e3x);
  const R_to_model = M_model.clone().multiply(M_xr.clone().transpose());

  const axialScale = THREE.MathUtils.clamp(distModel / distXr, 0.72, 1.38);
  const transverseScale = THREE.MathUtils.clamp(Math.sqrt(axialScale), 0.88, 1.14);

  const mapPoint = (ptXr: THREE.Vector3): THREE.Vector3 => {
    const relModel = ptXr.clone().sub(pTap1Xr).applyMatrix4(R_to_model);
    const axialComp = relModel.dot(e1m);
    const axialVec = e1m.clone().multiplyScalar(axialComp);
    const transVec = relModel.clone().sub(axialVec);
    return p1Model
      .clone()
      .addScaledVector(axialVec, axialScale)
      .addScaledVector(transVec, transverseScale);
  };

  return { R_to_model, axialScale, transverseScale, mapPoint };
}

/**
 * Post-v5.1 anatomical cylinder core in WHOLE_BODY space (right side `X < 0`, left side `X > 0`).
 */
export function computeRegionalXrCore(
  region: BodyRegionId,
  side: BodyLaterality,
  podCenter: THREE.Vector3,
  tipModel: THREE.Vector3,
): THREE.Vector3 {
  const sign = side === 'left' ? -1 : 1;
  switch (region) {
    case 'head_face':
      return new THREE.Vector3(
        0,
        THREE.MathUtils.clamp(tipModel.y, podCenter.y - 0.14, podCenter.y + 0.14),
        podCenter.z - 0.01,
      );
    case 'neck_bp':
      return new THREE.Vector3(
        -sign * THREE.MathUtils.clamp(Math.abs(tipModel.x) * 0.55, 0.015, 0.155),
        THREE.MathUtils.clamp(tipModel.y, 0.22, 0.56),
        -0.015,
      );
    case 'thorax_abd':
      return new THREE.Vector3(
        -sign * 0.055,
        THREE.MathUtils.clamp(tipModel.y, podCenter.y - 0.24, podCenter.y + 0.26),
        podCenter.z - 0.02,
      );
    case 'spine_pain':
      return new THREE.Vector3(
        0,
        THREE.MathUtils.clamp(tipModel.y, podCenter.y - 0.16, podCenter.y + 0.18),
        podCenter.z + 0.02,
      );
    case 'lower_limb':
      return new THREE.Vector3(
        -sign * 0.088,
        THREE.MathUtils.clamp(tipModel.y, podCenter.y - 0.50, podCenter.y + 0.36),
        podCenter.z,
      );
    case 'upper_limb':
      return new THREE.Vector3(
        -sign * 0.235,
        THREE.MathUtils.clamp(tipModel.y, podCenter.y - 0.32, podCenter.y + 0.42),
        podCenter.z,
      );
    case 'hip':
    default:
      return new THREE.Vector3(
        -sign * 0.085,
        THREE.MathUtils.clamp(tipModel.y, podCenter.y - 0.16, podCenter.y + 0.18),
        podCenter.z - 0.010,
      );
  }
}
