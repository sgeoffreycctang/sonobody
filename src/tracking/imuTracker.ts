import * as THREE from 'three';
import type { TrackingMeasurement } from '../core/contracts';
import type { QuatTuple, Vec3Tuple } from '../core/coordinateFrames';

/**
 * D5 Phone IMU Tracker.
 *
 * Consumes high-rate RelativeOrientationSensor / DeviceOrientationEvent packets,
 * applies tare referencing, computes shortest-path orientation deltas and angular
 * velocities, and emits typed `TrackingMeasurement` records (`source: 'phone_imu'`).
 * Never claims absolute position or hardware depth (`axesObserved.position = false`).
 */

export interface ImuRawSample {
  sessionId: string;
  sequence: number;
  captureTimestampMs: number;
  receiveTimestampMs: number;
  clockOffsetMs?: number;
  quaternion?: QuatTuple;
  eulerDeg?: { alpha: number; beta: number; gamma: number };
  angularVelocityRadS?: Vec3Tuple;
  quality?: number;
  calibrationRevision?: number;
  status?: 'ok' | 'degraded' | 'emulated';
  provenance?: 'measured' | 'emulated';
}

export interface ImuProcessedOutput {
  measurement: TrackingMeasurement;
  relativeOrientation: QuatTuple;
  deltaOrientationWorld: QuatTuple;
  angularVelocityRadS: Vec3Tuple;
  dtSec: number;
}

function deviceEulerToQuat(alphaDeg: number, betaDeg: number, gammaDeg: number): QuatTuple {
  const degToRad = Math.PI / 180;
  const euler = new THREE.Euler(
    betaDeg * degToRad,
    alphaDeg * degToRad,
    -gammaDeg * degToRad,
    'YXZ',
  );
  const q = new THREE.Quaternion().setFromEuler(euler).normalize();
  return [q.x, q.y, q.z, q.w];
}

export class ImuTracker {
  private qTareInv: THREE.Quaternion | null = null;
  private lastRawQuat: THREE.Quaternion | null = null;
  private lastRelQuat: THREE.Quaternion | null = null;
  private lastCaptureMs: number | null = null;
  private activeSessionId: string;
  private seqFallback = 0;

  constructor(sessionId = 'imu_session_1') {
    this.activeSessionId = sessionId;
  }

  reset(sessionId?: string): void {
    this.qTareInv = null;
    this.lastRawQuat = null;
    this.lastRelQuat = null;
    this.lastCaptureMs = null;
    this.seqFallback = 0;
    if (sessionId) this.activeSessionId = sessionId;
  }

  tare(referenceQuat?: QuatTuple): void {
    const ref = referenceQuat
      ? new THREE.Quaternion(...referenceQuat).normalize()
      : (this.lastRawQuat ? this.lastRawQuat.clone() : new THREE.Quaternion());
    this.qTareInv = ref.invert();
    if (this.lastRawQuat) {
      const rel = this.qTareInv.clone().multiply(this.lastRawQuat).normalize();
      this.lastRelQuat = rel;
    }
  }

  processSample(sample: ImuRawSample): ImuProcessedOutput | null {
    let rawQTuple: QuatTuple | null = null;
    if (sample.quaternion) {
      const q = new THREE.Quaternion(...sample.quaternion);
      if (q.lengthSq() > 1e-8) {
        q.normalize();
        rawQTuple = [q.x, q.y, q.z, q.w];
      }
    } else if (sample.eulerDeg) {
      rawQTuple = deviceEulerToQuat(
        sample.eulerDeg.alpha,
        sample.eulerDeg.beta,
        sample.eulerDeg.gamma,
      );
    }
    if (!rawQTuple) return null;

    const rawQ = new THREE.Quaternion(...rawQTuple).normalize();
    const relQ = this.qTareInv ? this.qTareInv.clone().multiply(rawQ).normalize() : rawQ.clone();
    if (this.lastRelQuat && relQ.dot(this.lastRelQuat) < 0) {
      relQ.set(-relQ.x, -relQ.y, -relQ.z, -relQ.w);
    }

    let dtSec = 0;
    const deltaQ = new THREE.Quaternion();
    let omega: Vec3Tuple = sample.angularVelocityRadS
      ? [...sample.angularVelocityRadS]
      : [0, 0, 0];

    if (this.lastRelQuat !== null && this.lastCaptureMs !== null) {
      dtSec = Math.max(0, (sample.captureTimestampMs - this.lastCaptureMs) / 1000);
      // deltaQ * lastRelQuat = relQ => deltaQ = relQ * inv(lastRelQuat)
      deltaQ.copy(relQ).multiply(this.lastRelQuat.clone().invert()).normalize();
      if (deltaQ.w < 0) deltaQ.set(-deltaQ.x, -deltaQ.y, -deltaQ.z, -deltaQ.w);

      if (!sample.angularVelocityRadS && dtSec > 1e-4) {
        const sinHalf = Math.hypot(deltaQ.x, deltaQ.y, deltaQ.z);
        const angle = 2 * Math.atan2(sinHalf, Math.max(1e-12, deltaQ.w));
        if (sinHalf > 1e-8) {
          const scale = angle / (sinHalf * dtSec);
          omega = [deltaQ.x * scale, deltaQ.y * scale, deltaQ.z * scale];
        }
      }
    }

    this.lastRawQuat = rawQ;
    this.lastRelQuat = relQ;
    this.lastCaptureMs = sample.captureTimestampMs;

    const qOut: QuatTuple = [relQ.x, relQ.y, relQ.z, relQ.w];
    const quality = Math.max(0, Math.min(1, sample.quality ?? 0.85));
    const rotVar = Math.pow(0.015 / Math.max(0.2, quality), 2);

    const measurement: TrackingMeasurement = {
      schemaVersion: '4.0.0',
      source: 'phone_imu',
      sessionId: sample.sessionId || this.activeSessionId,
      sequence: Number.isFinite(sample.sequence) ? sample.sequence : ++this.seqFallback,
      captureTimestampMs: sample.captureTimestampMs,
      receiveTimestampMs: sample.receiveTimestampMs,
      clockOffsetMs: sample.clockOffsetMs,
      frameId: 'PHONE_IMU',
      orientation: qOut,
      axesObserved: { position: false, orientation: true, depth: false },
      covariance: [1e6, 1e6, 1e6, rotVar, rotVar, rotVar],
      quality,
      status: sample.status ?? 'ok',
      calibrationRevision: sample.calibrationRevision ?? 1,
      provenance: sample.provenance ?? 'measured',
    };

    return {
      measurement,
      relativeOrientation: qOut,
      deltaOrientationWorld: [deltaQ.x, deltaQ.y, deltaQ.z, deltaQ.w],
      angularVelocityRadS: omega,
      dtSec,
    };
  }
}
