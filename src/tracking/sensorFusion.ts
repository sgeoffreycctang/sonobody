import * as THREE from 'three';
import type {
  BodyLaterality,
  BodyRegionId,
  ProbePoseSnapshot,
  TrackingMeasurement,
  TrackingSourceId,
  TrackingState,
} from '../core/contracts';
import type { CoordinateFrameId, QuatTuple, RigidTransform3D, Vec3Tuple } from '../core/coordinateFrames';
import type { SourceQualitySnapshot, TrackingQualitySummary } from './trackingQuality';

/**
 * D5 Unified Time-Aligned Multimodal Pose Estimator (`MultimodalPoseEstimator`).
 *
 * Implements:
 * - Strict `(sessionId, source, sequence)` deduplication, obsolete session rejection,
 *   and bounded out-of-order sequence & timestamp window handling.
 * - RTT clock offset & linear drift synchronization (`captureTimestampMs` for estimation,
 *   `receiveTimestampMs` for transport latency, valid positive / 0 / negative offsets).
 * - Correlation-aware fusion: never double-counts WebXR VIO + phone IMU; uses phone IMU
 *   for high-rate orientation delta prediction, calibrated vision/WebXR for absolute pose,
 *   and `webcam_body_pose` exclusively for `T_camera_patient` (never `T_camera_probe`).
 * - Mahalanobis outlier residual gating, velocity plausibility clamp, SLERP blending, and
 *   explicit resets on mode/region/side/recenter/disconnect.
 * - Full 8-state tracking lifecycle:
 *   `UNINITIALISED -> CALIBRATING -> TRACKED -> DEGRADED -> PREDICTED -> HELD -> LOST -> REACQUIRING`
 *   with bounded prediction horizon, visible stale/held flags, and bumpless recovery.
 */

export interface MultimodalPoseEstimatorOptions {
  activeSessionId?: string | null;
  outputFrame?: CoordinateFrameId;
  outOfOrderWindowSeq?: number;
  outOfOrderWindowMs?: number;
  trackedTimeoutMs?: number;
  maxPredictionHorizonMs?: number;
  heldTimeoutMs?: number;
  reacquireDurationMs?: number;
  mahalanobisGateSq?: number;
  consecutiveOutliersToReacquire?: number;
  maxLinearSpeedMps?: number;
  maxAngularSpeedRadPs?: number;
  webxrCorrelatedImuTimeoutMs?: number;
  degradedQualityThreshold?: number;
  qualityWindowSize?: number;
}

export interface FusionIngestResult {
  accepted: boolean;
  applied: boolean;
  rejectReason?: string;
  state: TrackingState;
  alignedCaptureMs: number;
  latencyMs: number;
  mahalanobisSq: number | null;
  pose: ProbePoseSnapshot;
}

export interface StateTransitionEvent {
  from: TrackingState;
  to: TrackingState;
  timestampMs: number;
  reason: string;
}

interface SeqWindowState {
  highestSeq: number;
  seen: Set<number>;
  lastActiveMs: number;
}

interface ClockEntry {
  offsetMs: number;
  driftMsPerSec: number;
  refRemoteMs: number;
  lastUsedMs: number;
}

interface MutableSourceMetric {
  source: TrackingSourceId;
  sampleCount: number;
  acceptedCount: number;
  rejectedDuplicateCount: number;
  rejectedObsoleteSessionCount: number;
  rejectedOutlierCount: number;
  rejectedOutOfWindowCount: number;
  suppressedCorrelatedCount: number;
  dropoutCount: number;
  lastAlignedCaptureMs: number | null;
  lastReceiveMs: number | null;
  lastResidualPosM: number;
  lastResidualDeg: number;
  posResidualsSq: number[];
  degResidualsSq: number[];
  latenciesMs: number[];
  effectiveWeight: number;
  status: 'active' | 'suppressed' | 'degraded' | 'stale' | 'idle';
}

function percentile(values: readonly number[], q: number): number {
  if (!values.length) return 0;
  const sorted = [...values].sort((a, b) => a - b);
  const idx = Math.min(sorted.length - 1, Math.max(0, Math.ceil(q * sorted.length) - 1));
  return sorted[idx];
}

function quatAngleRad(a: THREE.Quaternion, b: THREE.Quaternion): number {
  const d = Math.min(1, Math.abs(a.dot(b)));
  return 2 * Math.acos(d);
}

function slerpShortest(from: THREE.Quaternion, to: THREE.Quaternion, alpha: number): THREE.Quaternion {
  const target = to.clone();
  if (from.dot(target) < 0) {
    target.set(-target.x, -target.y, -target.z, -target.w);
  }
  return from.clone().slerp(target, Math.max(0, Math.min(1, alpha))).normalize();
}

export class MultimodalPoseEstimator {
  private activeSessionId: string | null;
  private outputFrame: CoordinateFrameId;
  private outOfOrderWindowSeq: number;
  private outOfOrderWindowMs: number;
  private trackedTimeoutMs: number;
  private maxPredictionHorizonMs: number;
  private heldTimeoutMs: number;
  private reacquireDurationMs: number;
  private mahalanobisGateSq: number;
  private consecutiveOutliersToReacquire: number;
  private maxLinearSpeedMps: number;
  private maxAngularSpeedRadPs: number;
  private webxrCorrelatedImuTimeoutMs: number;
  private degradedQualityThreshold: number;
  private qualityWindowSize: number;

  private state: TrackingState = 'UNINITIALISED';
  private calibrating = false;
  private hasPose = false;
  private pos = new THREE.Vector3(0, 0, 0);
  private vel = new THREE.Vector3(0, 0, 0);
  private quat = new THREE.Quaternion(0, 0, 0, 1);
  private posVar = 0.02 * 0.02;
  private rotVar = 0.05 * 0.05;
  private confidence = 0;

  private lastTimestampMs = 0;
  private lastAbsoluteAlignedMs: number | null = null;
  private lastWebXrAlignedMs: number | null = null;
  private lastImuQuat: THREE.Quaternion | null = null;
  private lastImuAlignedMs: number | null = null;
  private consecutiveOutliers = 0;
  private inDropoutEpisode = false;

  private reacquireStartMs = 0;
  private reacquireLastStepMs = 0;
  private reacquireLastErrorPosM = 0;
  private reacquireLastErrorDeg = 0;
  private _snapLat = new THREE.Vector3();
  private _snapBeam = new THREE.Vector3();
  private _snapElev = new THREE.Vector3();

  // Separate patient & camera-probe transforms for T_patient_probe = inv(T_camera_patient) * T_camera_probe
  private T_camera_patient: RigidTransform3D | null = null;
  private patientInferred = false;
  private T_camera_probe: RigidTransform3D | null = null;
  private T_probe_by_frame = new Map<CoordinateFrameId, RigidTransform3D>();
  private T_webcam_xr: RigidTransform3D | null = null;
  private T_patient_probe: RigidTransform3D | null = null;

  private activeRegion: BodyRegionId = 'hip';
  private activeSide: BodyLaterality = 'right';
  private resetCount = 0;

  private seqWindows = new Map<string, SeqWindowState>();
  private clockEntries = new Map<string, ClockEntry>();
  private sourceMetrics = new Map<TrackingSourceId, MutableSourceMetric>();
  private globalLatenciesMs: number[] = [];
  private totalDropouts = 0;
  private stateHistory: StateTransitionEvent[] = [];

  constructor(options: MultimodalPoseEstimatorOptions = {}) {
    this.activeSessionId = options.activeSessionId ?? null;
    this.outputFrame = options.outputFrame ?? 'WHOLE_BODY';
    this.outOfOrderWindowSeq = options.outOfOrderWindowSeq ?? 64;
    this.outOfOrderWindowMs = options.outOfOrderWindowMs ?? 150;
    this.trackedTimeoutMs = options.trackedTimeoutMs ?? 120;
    this.maxPredictionHorizonMs = options.maxPredictionHorizonMs ?? 350;
    this.heldTimeoutMs = options.heldTimeoutMs ?? 1500;
    this.reacquireDurationMs = options.reacquireDurationMs ?? 200;
    this.mahalanobisGateSq = options.mahalanobisGateSq ?? 16.0;
    this.consecutiveOutliersToReacquire = options.consecutiveOutliersToReacquire ?? 4;
    this.maxLinearSpeedMps = options.maxLinearSpeedMps ?? 2.2;
    this.maxAngularSpeedRadPs = options.maxAngularSpeedRadPs ?? 14.0;
    this.webxrCorrelatedImuTimeoutMs = options.webxrCorrelatedImuTimeoutMs ?? 250;
    this.degradedQualityThreshold = options.degradedQualityThreshold ?? 0.55;
    this.qualityWindowSize = options.qualityWindowSize ?? 200;
  }

  /* ------------------------------------------------------------------ Session / Clock / Reset Controls */

  setActiveSessionId(sessionId: string | null): void {
    this.activeSessionId = sessionId;
  }

  getActiveSessionId(): string | null {
    return this.activeSessionId;
  }

  private pruneStaleSessions(nowMs: number, maxAgeMs = 10 * 60 * 1000): void {
    const pruneMap = <T extends { lastActiveMs?: number; lastUsedMs?: number }>(
      map: Map<string, T>,
      activePrefix: string | null,
    ) => {
      if (map.size <= 16) return;
      for (const [key, entry] of map) {
        if (activePrefix && key.startsWith(activePrefix)) continue;
        const ts = entry.lastActiveMs ?? entry.lastUsedMs ?? 0;
        if (nowMs - ts > maxAgeMs) {
          map.delete(key);
        }
      }
      if (map.size > 64) {
        const sorted = Array.from(map.entries())
          .filter(([k]) => !activePrefix || !k.startsWith(activePrefix))
          .sort((a, b) => (a[1].lastActiveMs ?? a[1].lastUsedMs ?? 0) - (b[1].lastActiveMs ?? b[1].lastUsedMs ?? 0));
        const dropCount = map.size - 64;
        for (let i = 0; i < dropCount && i < sorted.length; i++) {
          map.delete(sorted[i][0]);
        }
      }
    };
    const activePrefix = this.activeSessionId ? `${this.activeSessionId}::` : null;
    pruneMap(this.seqWindows, activePrefix);
    pruneMap(this.clockEntries, activePrefix);
  }

  setRegionAndSide(region: BodyRegionId, side: BodyLaterality): void {
    const regionChanged = this.activeRegion !== region;
    const sideChanged = this.activeSide !== side;
    if (regionChanged || sideChanged) {
      this.activeRegion = region;
      this.activeSide = side;
      this.reset(regionChanged ? 'region' : 'side');
    }
  }

  setClockOffset(
    source: TrackingSourceId,
    offsetMs: number,
    driftMsPerSec = 0,
    refRemoteMs = 0,
    sessionId?: string,
  ): void {
    const key = sessionId ? `${sessionId}::${source}` : source;
    const safeOffset = Number.isFinite(offsetMs) ? offsetMs : 0;
    const safeDrift = Number.isFinite(driftMsPerSec) ? driftMsPerSec : 0;
    const safeRef = Number.isFinite(refRemoteMs) ? refRemoteMs : 0;
    const nowMs = Math.max(this.lastTimestampMs, safeRef);
    this.clockEntries.set(key, { offsetMs: safeOffset, driftMsPerSec: safeDrift, refRemoteMs: safeRef, lastUsedMs: nowMs });
    this.pruneStaleSessions(nowMs);
  }

  getClockOffset(source: TrackingSourceId, sessionId?: string): ClockEntry | null {
    if (sessionId) {
      const exact = this.clockEntries.get(`${sessionId}::${source}`);
      if (exact) {
        exact.lastUsedMs = Math.max(exact.lastUsedMs, this.lastTimestampMs);
        return exact;
      }
    }
    const fallback = this.clockEntries.get(source) ?? null;
    if (fallback) fallback.lastUsedMs = Math.max(fallback.lastUsedMs, this.lastTimestampMs);
    return fallback;
  }

  beginCalibration(timestampMs = this.lastTimestampMs): void {
    this.calibrating = true;
    this.transitionTo('CALIBRATING', timestampMs, 'begin_calibration');
  }

  finishCalibration(timestampMs = this.lastTimestampMs): void {
    this.calibrating = false;
    if (this.hasPose && this.lastAbsoluteAlignedMs !== null && timestampMs - this.lastAbsoluteAlignedMs <= this.trackedTimeoutMs) {
      this.transitionTo('TRACKED', timestampMs, 'calibration_completed');
    }
  }

  reset(
    reason: 'mode' | 'region' | 'side' | 'recenter' | 'disconnect' | 'manual' = 'manual',
    options: { clearDedup?: boolean; newSessionId?: string | null; timestampMs?: number } = {},
  ): void {
    const ts = options.timestampMs ?? this.lastTimestampMs;
    this.resetCount++;
    this.calibrating = false;
    this.hasPose = false;
    this.pos.set(0, 0, 0);
    this.vel.set(0, 0, 0);
    this.quat.set(0, 0, 0, 1);
    this.posVar = 0.02 * 0.02;
    this.rotVar = 0.05 * 0.05;
    this.confidence = 0;
    this.lastAbsoluteAlignedMs = null;
    this.lastWebXrAlignedMs = null;
    this.lastImuQuat = null;
    this.lastImuAlignedMs = null;
    this.consecutiveOutliers = 0;
    this.inDropoutEpisode = false;
    this.T_camera_patient = null;
    this.patientInferred = false;
    this.T_camera_probe = null;
    this.T_probe_by_frame.clear();
    this.T_patient_probe = null;
    if (options.clearDedup) {
      this.seqWindows.clear();
    }
    if (options.newSessionId !== undefined) {
      this.activeSessionId = options.newSessionId;
    }
    this.transitionTo('UNINITIALISED', ts, `reset:${reason}`);
  }

  getResetCount(): number {
    return this.resetCount;
  }

  getState(): TrackingState {
    return this.state;
  }

  getStateHistory(): ReadonlyArray<StateTransitionEvent> {
    return this.stateHistory;
  }

  getPatientPoseTransform(): RigidTransform3D | null {
    return this.T_camera_patient;
  }

  getPatientProbeTransform(): RigidTransform3D | null {
    return this.T_patient_probe;
  }

  setXrToWebcamAlignment(transform: RigidTransform3D | null): void {
    this.T_webcam_xr = transform;
    this.updatePatientProbeDerived();
  }

  isPatientEstimateInferred(): boolean {
    return this.patientInferred;
  }

  /* ------------------------------------------------------------------ Internal State & Metric Helpers */

  private transitionTo(next: TrackingState, timestampMs: number, reason: string): void {
    if (this.state === next) return;
    const prev = this.state;
    this.state = next;
    this.stateHistory.push({ from: prev, to: next, timestampMs, reason });
    if (this.stateHistory.length > 256) this.stateHistory.shift();
  }

  private getOrCreateMetric(source: TrackingSourceId): MutableSourceMetric {
    let m = this.sourceMetrics.get(source);
    if (!m) {
      m = {
        source,
        sampleCount: 0,
        acceptedCount: 0,
        rejectedDuplicateCount: 0,
        rejectedObsoleteSessionCount: 0,
        rejectedOutlierCount: 0,
        rejectedOutOfWindowCount: 0,
        suppressedCorrelatedCount: 0,
        dropoutCount: 0,
        lastAlignedCaptureMs: null,
        lastReceiveMs: null,
        lastResidualPosM: 0,
        lastResidualDeg: 0,
        posResidualsSq: [],
        degResidualsSq: [],
        latenciesMs: [],
        effectiveWeight: 0,
        status: 'idle',
      };
      this.sourceMetrics.set(source, m);
    }
    return m;
  }

  private pushBounded(arr: number[], value: number): void {
    arr.push(value);
    if (arr.length > this.qualityWindowSize) arr.shift();
  }

  private computeAlignedCaptureMs(m: TrackingMeasurement): number {
    const entry = this.getClockOffset(m.source, m.sessionId);
    // Explicitly honor explicit 0 or negative clockOffsetMs via finite check!
    const offsetMs =
      m.clockOffsetMs !== undefined && Number.isFinite(m.clockOffsetMs)
        ? m.clockOffsetMs
        : (entry && Number.isFinite(entry.offsetMs) ? entry.offsetMs : 0);
    const driftCorr = entry && Number.isFinite(entry.driftMsPerSec) && Number.isFinite(entry.refRemoteMs)
      ? entry.driftMsPerSec * ((m.captureTimestampMs - entry.refRemoteMs) / 1000)
      : 0;
    const aligned = m.captureTimestampMs + offsetMs + (Number.isFinite(driftCorr) ? driftCorr : 0);
    return Number.isFinite(aligned) ? aligned : m.captureTimestampMs;
  }

  private checkSequenceWindow(sessionId: string, source: TrackingSourceId, seq: number): 'ok' | 'duplicate' | 'out_of_window' {
    if (!sessionId || !Number.isFinite(seq)) return 'out_of_window';
    const key = `${sessionId}::${source}`;
    const nowMs = this.lastTimestampMs;
    let w = this.seqWindows.get(key);
    if (!w) {
      w = { highestSeq: seq, seen: new Set([seq]), lastActiveMs: nowMs };
      this.seqWindows.set(key, w);
      this.pruneStaleSessions(nowMs);
      return 'ok';
    }
    w.lastActiveMs = nowMs;
    if (w.seen.has(seq)) return 'duplicate';
    if (seq < w.highestSeq - this.outOfOrderWindowSeq) return 'out_of_window';
    w.seen.add(seq);
    if (seq > w.highestSeq) {
      w.highestSeq = seq;
      const minKeep = w.highestSeq - this.outOfOrderWindowSeq;
      for (const s of w.seen) {
        if (s < minKeep) w.seen.delete(s);
      }
    }
    return 'ok';
  }

  private updatePatientProbeDerived(): void {
    if (!this.T_camera_patient) return;
    const camFrame = this.T_camera_patient.toFrame;
    let probeInCam: RigidTransform3D | null = null;

    if (this.T_camera_probe && this.T_camera_probe.toFrame === camFrame) {
      probeInCam = this.T_camera_probe;
    } else if (
      this.T_camera_probe &&
      this.T_webcam_xr &&
      this.T_webcam_xr.toFrame === camFrame &&
      this.T_camera_probe.toFrame === this.T_webcam_xr.fromFrame
    ) {
      const qa = new THREE.Quaternion(...this.T_webcam_xr.rotationQuat).normalize();
      const qb = new THREE.Quaternion(...this.T_camera_probe.rotationQuat).normalize();
      const tb = new THREE.Vector3(...this.T_camera_probe.translationM)
        .applyQuaternion(qa)
        .add(new THREE.Vector3(...this.T_webcam_xr.translationM));
      const q = qa.multiply(qb).normalize();
      probeInCam = {
        fromFrame: this.T_camera_probe.fromFrame,
        toFrame: camFrame,
        translationM: [tb.x, tb.y, tb.z],
        rotationQuat: [q.x, q.y, q.z, q.w],
        determinantSign: 1,
      };
    } else {
      probeInCam = this.T_probe_by_frame.get(camFrame) ?? null;
    }
    if (!probeInCam) return;

    const qPInv = new THREE.Quaternion(...this.T_camera_patient.rotationQuat).invert().normalize();
    const tPInv = new THREE.Vector3(...this.T_camera_patient.translationM).negate().applyQuaternion(qPInv);
    const qPr = new THREE.Quaternion(...probeInCam.rotationQuat).normalize();
    const tOut = new THREE.Vector3(...probeInCam.translationM).applyQuaternion(qPInv).add(tPInv);
    const qOut = qPInv.multiply(qPr).normalize();
    this.T_patient_probe = {
      fromFrame: probeInCam.fromFrame,
      toFrame: this.T_camera_patient.fromFrame,
      translationM: [tOut.x, tOut.y, tOut.z],
      rotationQuat: [qOut.x, qOut.y, qOut.z, qOut.w],
      determinantSign: 1,
    };
  }

  /* ------------------------------------------------------------------ Time Advancement & State Machine */

  /** Advance state machine at wall/sim clock `nowMs` (drives PREDICTED -> HELD -> LOST dropout transitions). */
  step(nowMs: number): ProbePoseSnapshot {
    const dtMs = Math.max(0, nowMs - this.lastTimestampMs);
    const dtSec = dtMs / 1000;

    if (this.hasPose && !this.calibrating && this.lastAbsoluteAlignedMs !== null) {
      const ageMs = Math.max(0, nowMs - this.lastAbsoluteAlignedMs);

      if (ageMs > this.heldTimeoutMs) {
        if (this.state !== 'LOST') {
          if (!this.inDropoutEpisode) {
            this.totalDropouts++;
            this.inDropoutEpisode = true;
          }
          this.vel.set(0, 0, 0);
          this.confidence = 0;
          this.posVar = Math.min(0.25, this.posVar + 0.02 * dtSec);
          this.rotVar = Math.min(1.0, this.rotVar + 0.08 * dtSec);
          this.transitionTo('LOST', nowMs, 'held_timeout_exceeded');
        }
      } else if (ageMs > this.maxPredictionHorizonMs) {
        if (this.state !== 'HELD') {
          if (!this.inDropoutEpisode) {
            this.totalDropouts++;
            this.inDropoutEpisode = true;
          }
          // Bounded prediction horizon expired: stop velocity extrapolation & freeze pose visibly!
          this.vel.set(0, 0, 0);
          this.transitionTo('HELD', nowMs, 'prediction_horizon_expired');
        }
        const heldFrac = (ageMs - this.maxPredictionHorizonMs) / Math.max(1, this.heldTimeoutMs - this.maxPredictionHorizonMs);
        this.confidence = Math.max(0.10, 0.35 * (1 - heldFrac));
      } else if (ageMs > this.trackedTimeoutMs) {
        if (this.state !== 'PREDICTED') {
          if (!this.inDropoutEpisode) {
            this.totalDropouts++;
            this.inDropoutEpisode = true;
          }
          this.transitionTo('PREDICTED', nowMs, 'absolute_measurement_gap');
        }
        // Bounded velocity prediction with exponential damping inside horizon
        if (dtSec > 0 && dtSec < 0.25) {
          const damp = Math.exp(-dtSec / 0.22);
          const stepVec = this.vel.clone().multiplyScalar(dtSec * damp);
          const maxStep = this.maxLinearSpeedMps * dtSec;
          if (stepVec.length() > maxStep) stepVec.setLength(maxStep);
          this.pos.add(stepVec);
          this.vel.multiplyScalar(damp);
          this.posVar = Math.min(0.09, this.posVar + 0.006 * dtSec);
          this.rotVar = Math.min(0.25, this.rotVar + 0.02 * dtSec);
        }
        const predFrac = (ageMs - this.trackedTimeoutMs) / Math.max(1, this.maxPredictionHorizonMs - this.trackedTimeoutMs);
        this.confidence = Math.max(0.35, 0.78 * (1 - 0.55 * predFrac));
      }
    }

    if (nowMs > this.lastTimestampMs) {
      this.lastTimestampMs = nowMs;
    }
    return this.getPoseSnapshot(nowMs);
  }

  /* ------------------------------------------------------------------ Measurement Ingestion */

  ingest(m: TrackingMeasurement): FusionIngestResult {
    const metric = this.getOrCreateMetric(m.source);
    metric.sampleCount++;

    // 0. Reject non-finite timestamp/position/orientation inputs before mutating state
    const badTs = !Number.isFinite(m.captureTimestampMs) || !Number.isFinite(m.receiveTimestampMs);
    const badPos = m.positionM !== undefined && (
      m.positionM.length < 3 ||
      !Number.isFinite(m.positionM[0]) ||
      !Number.isFinite(m.positionM[1]) ||
      !Number.isFinite(m.positionM[2])
    );
    const badQuat = m.orientation !== undefined && (
      m.orientation.length < 4 ||
      !Number.isFinite(m.orientation[0]) ||
      !Number.isFinite(m.orientation[1]) ||
      !Number.isFinite(m.orientation[2]) ||
      !Number.isFinite(m.orientation[3]) ||
      (m.orientation[0] * m.orientation[0] +
        m.orientation[1] * m.orientation[1] +
        m.orientation[2] * m.orientation[2] +
        m.orientation[3] * m.orientation[3]) < 1e-12
    );
    if (badTs || badPos || badQuat) {
      metric.rejectedOutOfWindowCount++;
      return {
        accepted: false,
        applied: false,
        rejectReason: 'non_finite_input',
        state: this.state,
        alignedCaptureMs: Number.isFinite(m.captureTimestampMs) ? m.captureTimestampMs : this.lastTimestampMs,
        latencyMs: 0,
        mahalanobisSq: null,
        pose: this.getPoseSnapshot(this.lastTimestampMs),
      };
    }

    // 1. Session isolation: reject obsolete sessions
    if (this.activeSessionId === null) {
      this.activeSessionId = m.sessionId;
    } else if (m.sessionId !== this.activeSessionId) {
      metric.rejectedObsoleteSessionCount++;
      return {
        accepted: false,
        applied: false,
        rejectReason: 'obsolete_session',
        state: this.state,
        alignedCaptureMs: m.captureTimestampMs,
        latencyMs: 0,
        mahalanobisSq: null,
        pose: this.getPoseSnapshot(this.lastTimestampMs),
      };
    }

    // 2. Sequence deduplication & bounded out-of-order window
    const seqCheck = this.checkSequenceWindow(m.sessionId, m.source, m.sequence);
    if (seqCheck === 'duplicate') {
      metric.rejectedDuplicateCount++;
      return {
        accepted: false,
        applied: false,
        rejectReason: 'duplicate_sequence',
        state: this.state,
        alignedCaptureMs: m.captureTimestampMs,
        latencyMs: 0,
        mahalanobisSq: null,
        pose: this.getPoseSnapshot(this.lastTimestampMs),
      };
    }
    if (seqCheck === 'out_of_window') {
      metric.rejectedOutOfWindowCount++;
      return {
        accepted: false,
        applied: false,
        rejectReason: 'sequence_out_of_window',
        state: this.state,
        alignedCaptureMs: m.captureTimestampMs,
        latencyMs: 0,
        mahalanobisSq: null,
        pose: this.getPoseSnapshot(this.lastTimestampMs),
      };
    }

    // 3. RTT clock alignment (captureTimestampMs -> estimation; receiveTimestampMs -> latency)
    const alignedCaptureMs = this.computeAlignedCaptureMs(m);
    const latencyMs = Math.max(0, m.receiveTimestampMs - alignedCaptureMs);

    // Reject packets whose aligned capture time falls behind our out-of-order timestamp horizon
    if (
      this.lastAbsoluteAlignedMs !== null &&
      alignedCaptureMs < this.lastAbsoluteAlignedMs - this.outOfOrderWindowMs &&
      m.source !== 'phone_imu'
    ) {
      metric.rejectedOutOfWindowCount++;
      return {
        accepted: false,
        applied: false,
        rejectReason: 'timestamp_out_of_window',
        state: this.state,
        alignedCaptureMs,
        latencyMs,
        mahalanobisSq: null,
        pose: this.getPoseSnapshot(this.lastTimestampMs),
      };
    }

    // 4. Role separation: `webcam_body_pose` updates T_camera_patient ONLY
    if (m.source === 'webcam_body_pose') {
      const isInferred = m.provenance === 'inferred' || m.status === 'inferred';
      this.patientInferred = isInferred;
      this.T_camera_patient = {
        fromFrame: 'WHOLE_BODY',
        toFrame: m.frameId,
        translationM: m.positionM ? [...m.positionM] : [0, 0, 0],
        rotationQuat: m.orientation ? [...m.orientation] : [0, 0, 0, 1],
        determinantSign: 1,
      };
      this.updatePatientProbeDerived();
      const effWeight = isInferred ? Math.min(0.25, m.quality * 0.35) : Math.max(0.3, m.quality);
      metric.acceptedCount++;
      metric.lastAlignedCaptureMs = alignedCaptureMs;
      metric.lastReceiveMs = m.receiveTimestampMs;
      metric.effectiveWeight = effWeight;
      metric.status = isInferred ? 'degraded' : 'active';
      this.pushBounded(metric.latenciesMs, latencyMs);
      this.pushBounded(this.globalLatenciesMs, latencyMs);
      return {
        accepted: true,
        applied: true,
        state: this.state,
        alignedCaptureMs,
        latencyMs,
        mahalanobisSq: 0,
        pose: this.getPoseSnapshot(Math.max(this.lastTimestampMs, alignedCaptureMs)),
      };
    }

    // 5. High-rate phone IMU orientation delta prediction (NEVER double-counted when WebXR VIO is live)
    if (m.source === 'phone_imu') {
      if (this.lastImuAlignedMs !== null && alignedCaptureMs <= this.lastImuAlignedMs) {
        metric.rejectedOutOfWindowCount++;
        return {
          accepted: false,
          applied: false,
          rejectReason: 'out_of_order_imu',
          state: this.state,
          alignedCaptureMs,
          latencyMs,
          mahalanobisSq: null,
          pose: this.getPoseSnapshot(this.lastTimestampMs),
        };
      }

      const webxrLive =
        this.lastWebXrAlignedMs !== null &&
        alignedCaptureMs - this.lastWebXrAlignedMs <= this.webxrCorrelatedImuTimeoutMs;
      const qCurr = m.orientation ? new THREE.Quaternion(...m.orientation).normalize() : null;

      if (webxrLive) {
        if (qCurr) {
          this.lastImuQuat = qCurr;
          this.lastImuAlignedMs = alignedCaptureMs;
        }
        metric.acceptedCount++;
        metric.suppressedCorrelatedCount++;
        metric.lastAlignedCaptureMs = alignedCaptureMs;
        metric.lastReceiveMs = m.receiveTimestampMs;
        metric.effectiveWeight = 0;
        metric.status = 'suppressed';
        this.pushBounded(metric.latenciesMs, latencyMs);
        this.pushBounded(this.globalLatenciesMs, latencyMs);
        return {
          accepted: true,
          applied: false,
          rejectReason: 'suppressed_correlated_with_webxr_vio',
          state: this.state,
          alignedCaptureMs,
          latencyMs,
          mahalanobisSq: 0,
          pose: this.getPoseSnapshot(Math.max(this.lastTimestampMs, alignedCaptureMs)),
        };
      }

      let applied = false;
      if (qCurr) {
        if (
          this.lastImuQuat &&
          this.lastImuAlignedMs !== null &&
          this.hasPose &&
          (this.state === 'TRACKED' || this.state === 'DEGRADED' || this.state === 'PREDICTED' || this.state === 'REACQUIRING')
        ) {
          const dtSec = Math.max(1e-3, Math.min(0.25, (alignedCaptureMs - this.lastImuAlignedMs) / 1000));
          const dq = qCurr.clone().multiply(this.lastImuQuat.clone().invert()).normalize();
          if (dq.w < 0) dq.set(-dq.x, -dq.y, -dq.z, -dq.w);
          const ang = quatAngleRad(new THREE.Quaternion(), dq);
          const maxAng = this.maxAngularSpeedRadPs * dtSec;
          if (ang > maxAng && ang > 1e-6) {
            const clampedDq = slerpShortest(new THREE.Quaternion(), dq, maxAng / ang);
            this.quat.premultiply(clampedDq).normalize();
          } else {
            this.quat.premultiply(dq).normalize();
          }
          if (alignedCaptureMs > this.lastTimestampMs) this.lastTimestampMs = alignedCaptureMs;
          applied = true;
        }
        this.lastImuQuat = qCurr;
        this.lastImuAlignedMs = alignedCaptureMs;
      }

      metric.acceptedCount++;
      metric.lastAlignedCaptureMs = alignedCaptureMs;
      metric.lastReceiveMs = m.receiveTimestampMs;
      metric.effectiveWeight = applied ? 0.6 : 0;
      metric.status = applied ? 'active' : 'idle';
      this.pushBounded(metric.latenciesMs, latencyMs);
      this.pushBounded(this.globalLatenciesMs, latencyMs);
      return {
        accepted: true,
        applied,
        state: this.state,
        alignedCaptureMs,
        latencyMs,
        mahalanobisSq: 0,
        pose: this.getPoseSnapshot(this.lastTimestampMs),
      };
    }

    // 6. Absolute measurements (webcam_aruco, phone_aruco_tag, phone_webxr, manual_ui, replay)
    if (m.source === 'phone_webxr') {
      this.lastWebXrAlignedMs = alignedCaptureMs;
    }

    const dtSec = this.hasPose
      ? Math.max(0, Math.min(0.5, (alignedCaptureMs - this.lastTimestampMs) / 1000))
      : 0;

    // Predict current pose and prior variance forward to measurement timestamp before gating
    const qPos = 0.002;
    const qRot = 0.008;
    const predPosVar = this.hasPose ? this.posVar + qPos * dtSec : this.posVar;
    const predRotVar = this.hasPose ? this.rotVar + qRot * dtSec : this.rotVar;
    const predPos = this.hasPose && dtSec > 0 && this.state !== 'HELD' && this.state !== 'LOST'
      ? this.pos.clone().addScaledVector(this.vel, dtSec * Math.exp(-dtSec / 0.3))
      : this.pos.clone();
    const predQuat = this.quat.clone();

    const measPos = m.axesObserved.position && m.positionM
      ? new THREE.Vector3(...m.positionM)
      : predPos.clone();
    const measQuat = m.axesObserved.orientation && m.orientation
      ? new THREE.Quaternion(...m.orientation).normalize()
      : predQuat.clone();

    const cov = m.covariance ?? [0.008 * 0.008, 0.008 * 0.008, 0.012 * 0.012, 0.02 * 0.02, 0.02 * 0.02, 0.02 * 0.02];
    const rPosVec = measPos.clone().sub(predPos);
    const rPosNorm = m.axesObserved.position && m.positionM ? rPosVec.length() : 0;
    const rAngRad = m.axesObserved.orientation && m.orientation ? quatAngleRad(predQuat, measQuat) : 0;
    const rAngDeg = (rAngRad * 180) / Math.PI;

    let mahalSq = 0;
    if (this.hasPose) {
      if (m.axesObserved.position && m.positionM) {
        mahalSq +=
          (rPosVec.x * rPosVec.x) / Math.max(1e-8, predPosVar + cov[0]) +
          (rPosVec.y * rPosVec.y) / Math.max(1e-8, predPosVar + cov[1]) +
          (rPosVec.z * rPosVec.z) / Math.max(1e-8, predPosVar + cov[2]);
      }
      if (m.axesObserved.orientation && m.orientation) {
        const rVar = Math.max(1e-6, predRotVar + ((cov[3] + cov[4] + cov[5]) / 3));
        mahalSq += (rAngRad * rAngRad) / rVar;
      }

      // Check Mahalanobis outlier gate (bypassed when recovering from HELD/LOST or consecutive relocation)
      const recoveringFromDropout =
        this.state === 'PREDICTED' || this.state === 'HELD' || this.state === 'LOST';
      if (!recoveringFromDropout && mahalSq > this.mahalanobisGateSq) {
        this.consecutiveOutliers++;
        if (this.consecutiveOutliers < this.consecutiveOutliersToReacquire) {
          metric.rejectedOutlierCount++;
          metric.lastResidualPosM = rPosNorm;
          metric.lastResidualDeg = rAngDeg;
          return {
            accepted: false,
            applied: false,
            rejectReason: 'mahalanobis_outlier_gated',
            state: this.state,
            alignedCaptureMs,
            latencyMs,
            mahalanobisSq: mahalSq,
            pose: this.getPoseSnapshot(this.lastTimestampMs),
          };
        }
        // Persistent valid target at new pose -> initiate bumpless reacquisition
        this.consecutiveOutliers = 0;
        this.reacquireStartMs = alignedCaptureMs;
        this.reacquireLastStepMs = alignedCaptureMs;
        this.transitionTo('REACQUIRING', alignedCaptureMs, 'persistent_relocation_reacquire');
      } else {
        this.consecutiveOutliers = 0;
      }
    }

    const isInferred = m.provenance === 'inferred' || m.status === 'inferred';
    const isDegraded =
      isInferred ||
      m.status === 'degraded' ||
      m.status === 'stale' ||
      m.quality < this.degradedQualityThreshold ||
      !m.axesObserved.position ||
      !m.axesObserved.orientation;

    const recoveringFromDropout =
      this.state === 'PREDICTED' || this.state === 'HELD' || this.state === 'LOST';

    if (!this.hasPose) {
      this.pos.copy(measPos);
      this.quat.copy(measQuat);
      this.vel.set(0, 0, 0);
      this.posVar = Math.max(1e-5, (cov[0] + cov[1] + cov[2]) / 3);
      this.rotVar = Math.max(1e-5, (cov[3] + cov[4] + cov[5]) / 3);
      this.hasPose = true;
      this.inDropoutEpisode = false;
      this.confidence = Math.max(0.2, Math.min(1, m.quality));
      if (this.calibrating) {
        this.transitionTo('CALIBRATING', alignedCaptureMs, 'initial_pose_while_calibrating');
      } else {
        this.transitionTo(isDegraded ? 'DEGRADED' : 'TRACKED', alignedCaptureMs, 'initial_acquisition');
      }
    } else if (
      (recoveringFromDropout && (rPosNorm > 0.002 || rAngDeg > 2.0)) ||
      this.state === 'REACQUIRING'
    ) {
      // Bumpless recovery: smooth bounded interpolation from held/predicted pose toward newly acquired pose
      if (this.state !== 'REACQUIRING') {
        this.transitionTo('REACQUIRING', alignedCaptureMs, 'bumpless_recovery_start');
        this.reacquireStartMs = alignedCaptureMs;
        this.reacquireLastStepMs = alignedCaptureMs;
      }
      const stepDtMs = Math.max(8, alignedCaptureMs - this.reacquireLastStepMs);
      this.reacquireLastStepMs = alignedCaptureMs;
      const elapsedMs = alignedCaptureMs - this.reacquireStartMs;
      const tauMs = Math.max(25, this.reacquireDurationMs * 0.38);
      const alpha = elapsedMs === 0 ? 0.22 : Math.min(1, 1 - Math.exp(-stepDtMs / tauMs));

      if (m.axesObserved.position && m.positionM) {
        this.pos.lerp(measPos, alpha);
      }
      if (m.axesObserved.orientation && m.orientation) {
        this.quat.copy(slerpShortest(this.quat, measQuat, alpha));
      }
      this.vel.set(0, 0, 0);
      this.reacquireLastErrorPosM = this.pos.distanceTo(measPos);
      this.reacquireLastErrorDeg = (quatAngleRad(this.quat, measQuat) * 180) / Math.PI;
      this.inDropoutEpisode = false;
      this.confidence = Math.max(0.35, Math.min(1, m.quality * (0.5 + 0.5 * Math.min(1, elapsedMs / Math.max(1, this.reacquireDurationMs)))));

      if (
        elapsedMs >= this.reacquireDurationMs ||
        (this.reacquireLastErrorPosM < 0.0015 && this.reacquireLastErrorDeg < 0.8)
      ) {
        this.transitionTo(isDegraded ? 'DEGRADED' : 'TRACKED', alignedCaptureMs, 'reacquisition_converged');
      }
    } else {
      // Nominal Kalman-gain weighted update with velocity plausibility clamp
      const rPosAvg = (cov[0] + cov[1] + cov[2]) / 3;
      const rRotAvg = (cov[3] + cov[4] + cov[5]) / 3;
      const kPos = Math.max(0.25, Math.min(0.95, predPosVar / Math.max(1e-9, predPosVar + rPosAvg)));
      const kRot = Math.max(0.25, Math.min(0.95, predRotVar / Math.max(1e-9, predRotVar + rRotAvg)));

      const prevPos = this.pos.clone();
      const qDt = Math.max(0.001, Math.min(0.25, dtSec));
      if (m.axesObserved.position && m.positionM) {
        const candPos = predPos.clone().lerp(measPos, kPos);
        const delta = candPos.clone().sub(prevPos);
        const maxStep = this.maxLinearSpeedMps * Math.max(0.016, dtSec);
        if (delta.length() > maxStep) {
          delta.setLength(maxStep);
        }
        this.pos.copy(prevPos).add(delta);
        if (dtSec > 0.004) {
          const instVel = delta.clone().divideScalar(dtSec);
          this.vel.lerp(instVel, 0.45);
        }
        this.posVar = Math.max(1e-6, (1 - kPos) * predPosVar + (dtSec === 0 ? qPos * qDt : 0));
      }

      if (m.axesObserved.orientation && m.orientation) {
        this.quat.copy(slerpShortest(predQuat, measQuat, kRot));
        this.rotVar = Math.max(1e-6, (1 - kRot) * predRotVar + (dtSec === 0 ? qRot * qDt : 0));
      }

      this.inDropoutEpisode = false;
      this.confidence = Math.max(0.15, Math.min(1, isInferred ? m.quality * 0.5 : m.quality));
      if (this.calibrating) {
        this.transitionTo('CALIBRATING', alignedCaptureMs, 'calibrating_update');
      } else {
        this.transitionTo(isDegraded ? 'DEGRADED' : 'TRACKED', alignedCaptureMs, isDegraded ? 'degraded_measurement' : 'nominal_tracked');
      }
    }

    this.lastAbsoluteAlignedMs = Math.max(this.lastAbsoluteAlignedMs ?? alignedCaptureMs, alignedCaptureMs);
    this.lastTimestampMs = Math.max(this.lastTimestampMs, alignedCaptureMs);

    this.T_camera_probe = {
      fromFrame: 'PROBE_FACE',
      toFrame: m.frameId,
      translationM: [this.pos.x, this.pos.y, this.pos.z],
      rotationQuat: [this.quat.x, this.quat.y, this.quat.z, this.quat.w],
      determinantSign: 1,
    };
    this.T_probe_by_frame.set(m.frameId, this.T_camera_probe);
    this.updatePatientProbeDerived();

    metric.acceptedCount++;
    metric.lastAlignedCaptureMs = alignedCaptureMs;
    metric.lastReceiveMs = m.receiveTimestampMs;
    metric.lastResidualPosM = rPosNorm;
    metric.lastResidualDeg = rAngDeg;
    metric.effectiveWeight = isDegraded ? 0.4 : 0.85;
    metric.status = isDegraded ? 'degraded' : 'active';
    this.pushBounded(metric.posResidualsSq, rPosNorm * rPosNorm);
    this.pushBounded(metric.degResidualsSq, rAngDeg * rAngDeg);
    this.pushBounded(metric.latenciesMs, latencyMs);
    this.pushBounded(this.globalLatenciesMs, latencyMs);

    return {
      accepted: true,
      applied: true,
      state: this.state,
      alignedCaptureMs,
      latencyMs,
      mahalanobisSq: mahalSq,
      pose: this.getPoseSnapshot(this.lastTimestampMs),
    };
  }

  /* ------------------------------------------------------------------ Snapshot & Quality Readouts */

  getPoseSnapshot(timestampMs = this.lastTimestampMs): ProbePoseSnapshot {
    const lat = this._snapLat.set(1, 0, 0).applyQuaternion(this.quat).normalize();
    const beam = this._snapBeam.set(0, 1, 0).applyQuaternion(this.quat).normalize();
    const elev = this._snapElev.set(0, 0, 1).applyQuaternion(this.quat).normalize();
    return {
      timestampMs,
      frame: this.outputFrame,
      positionM: [this.pos.x, this.pos.y, this.pos.z],
      orientation: [this.quat.x, this.quat.y, this.quat.z, this.quat.w],
      contactPointM: [this.pos.x, this.pos.y, this.pos.z],
      beamDirection: [beam.x, beam.y, beam.z],
      lateralDirection: [lat.x, lat.y, lat.z],
      elevationDirection: [elev.x, elev.y, elev.z],
      contactDisplacementM: 0,
      trackingConfidence: this.confidence,
    };
  }

  getQualitySummary(nowMs = this.lastTimestampMs): TrackingQualitySummary {
    const perSource: Partial<Record<TrackingSourceId, SourceQualitySnapshot>> = {};
    let totalOutliers = 0;
    let totalDuplicates = 0;
    let totalObsoleteSessionRejects = 0;

    for (const [src, s] of this.sourceMetrics.entries()) {
      totalOutliers += s.rejectedOutlierCount;
      totalDuplicates += s.rejectedDuplicateCount;
      totalObsoleteSessionRejects += s.rejectedObsoleteSessionCount;
      const rmsPos = s.posResidualsSq.length
        ? Math.sqrt(s.posResidualsSq.reduce((a, b) => a + b, 0) / s.posResidualsSq.length)
        : 0;
      const rmsDeg = s.degResidualsSq.length
        ? Math.sqrt(s.degResidualsSq.reduce((a, b) => a + b, 0) / s.degResidualsSq.length)
        : 0;
      const stale =
        s.lastAlignedCaptureMs !== null &&
        nowMs - s.lastAlignedCaptureMs > this.maxPredictionHorizonMs;
      perSource[src] = {
        source: src,
        sampleCount: s.sampleCount,
        acceptedCount: s.acceptedCount,
        rejectedDuplicateCount: s.rejectedDuplicateCount,
        rejectedObsoleteSessionCount: s.rejectedObsoleteSessionCount,
        rejectedOutlierCount: s.rejectedOutlierCount,
        rejectedOutOfWindowCount: s.rejectedOutOfWindowCount,
        dropoutCount: s.dropoutCount,
        lastAlignedCaptureMs: s.lastAlignedCaptureMs,
        lastReceiveMs: s.lastReceiveMs,
        lastResidualPosM: s.lastResidualPosM,
        lastResidualDeg: s.lastResidualDeg,
        rmsResidualPosM: rmsPos,
        rmsResidualDeg: rmsDeg,
        effectiveWeight: stale ? 0 : s.effectiveWeight,
        latencyP50Ms: percentile(s.latenciesMs, 0.5),
        latencyP95Ms: percentile(s.latenciesMs, 0.95),
        status: stale ? 'stale' : s.status,
      };
    }

    return {
      timestampMs: nowMs,
      state: this.state,
      isStale: this.state === 'HELD' || this.state === 'LOST',
      isHeld: this.state === 'HELD',
      isPredicted: this.state === 'PREDICTED',
      isLost: this.state === 'LOST',
      isReacquiring: this.state === 'REACQUIRING',
      overallConfidence: this.confidence,
      positionSigmaM: Math.sqrt(this.posVar),
      orientationSigmaRad: Math.sqrt(this.rotVar),
      latencyP50Ms: percentile(this.globalLatenciesMs, 0.5),
      latencyP95Ms: percentile(this.globalLatenciesMs, 0.95),
      totalDropouts: this.totalDropouts,
      totalOutliers,
      totalDuplicates,
      totalObsoleteSessionRejects,
      perSource,
    };
  }
}
