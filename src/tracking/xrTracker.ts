import * as THREE from 'three';
import type { CompanionPacketV4, CompanionXrPayload } from '../companion/protocol';
import type { TrackingMeasurement } from '../core/contracts';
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
