import type {
  BodyLaterality,
  BodyRegionId,
  ProbePoseSnapshot,
  SCHEMA_VERSION,
  TrackingMeasurement,
  TrackingState,
} from '../core/contracts';
import type { CameraIntrinsics } from './cameraCalibration';
import type { MarkerPhysicalCalibration } from './deviceCalibration';
import type { PivotCalibrationResult } from './pivotCalibration';
import type { FusionIngestResult, MultimodalPoseEstimator } from './sensorFusion';
import type { TrackingQualitySummary } from './trackingQuality';

/**
 * D5 Opt-In Local Trajectory Recorder & Deterministic Session Replayer.
 *
 * - Recording is disabled by default (strictly opt-in) and stores local trajectory JSON.
 * - `SessionReplayer` drives `MultimodalPoseEstimator` in deterministic event order so
 *   replaying the same recording twice produces bitwise-identical poses, states, and metrics.
 */

export type RecordedEventKind =
  | 'measurement'
  | 'step'
  | 'reset'
  | 'begin_calibration'
  | 'finish_calibration';

export interface RecordedSessionEvent {
  seqIndex: number;
  kind: RecordedEventKind;
  timestampMs: number;
  measurement?: TrackingMeasurement;
  regionId?: BodyRegionId;
  side?: BodyLaterality;
  resetReason?: 'mode' | 'region' | 'side' | 'recenter' | 'disconnect' | 'manual';
  note?: string;
}

export interface SessionRecording {
  schemaVersion: typeof SCHEMA_VERSION;
  recordingId: string;
  createdAtIso: string;
  calibrationRevision: number;
  regionId: BodyRegionId;
  side: BodyLaterality;
  cameraIntrinsics?: CameraIntrinsics;
  markerCalibration?: MarkerPhysicalCalibration;
  pivotCalibration?: PivotCalibrationResult;
  events: RecordedSessionEvent[];
}

export interface ReplayedFrame {
  seqIndex: number;
  kind: RecordedEventKind;
  timestampMs: number;
  state: TrackingState;
  pose: ProbePoseSnapshot;
  quality: TrackingQualitySummary;
  ingestResult?: FusionIngestResult;
}

export interface RecorderStartMetadata {
  recordingId?: string;
  createdAtIso?: string;
  calibrationRevision?: number;
  regionId?: BodyRegionId;
  side?: BodyLaterality;
  cameraIntrinsics?: CameraIntrinsics;
  markerCalibration?: MarkerPhysicalCalibration;
  pivotCalibration?: PivotCalibrationResult;
}

const MAX_RECORDED_EVENTS = 100_000;

function deepClone<T>(val: T): T {
  return JSON.parse(JSON.stringify(val)) as T;
}

function cloneMeasurement(m: TrackingMeasurement): TrackingMeasurement {
  return {
    schemaVersion: m.schemaVersion,
    source: m.source,
    sessionId: m.sessionId,
    sequence: m.sequence,
    captureTimestampMs: m.captureTimestampMs,
    receiveTimestampMs: m.receiveTimestampMs,
    ...(m.clockOffsetMs !== undefined ? { clockOffsetMs: m.clockOffsetMs } : {}),
    frameId: m.frameId,
    ...(m.positionM ? { positionM: [m.positionM[0], m.positionM[1], m.positionM[2]] } : {}),
    ...(m.orientation ? { orientation: [m.orientation[0], m.orientation[1], m.orientation[2], m.orientation[3]] } : {}),
    axesObserved: {
      position: m.axesObserved.position,
      orientation: m.axesObserved.orientation,
      depth: m.axesObserved.depth,
    },
    ...(m.covariance ? { covariance: m.covariance.slice() } : {}),
    quality: m.quality,
    status: m.status,
    calibrationRevision: m.calibrationRevision,
    provenance: m.provenance,
  };
}

export class SessionRecorder {
  private enabled = false;
  private recording: SessionRecording;
  private ringHead = 0;
  private ringCount = 0;
  private nextSeqIndex = 0;

  constructor(initialMeta: RecorderStartMetadata = {}) {
    this.recording = {
      schemaVersion: '4.0.0',
      recordingId: initialMeta.recordingId ?? 'session_1',
      createdAtIso: initialMeta.createdAtIso ?? '2026-01-01T00:00:00.000Z',
      calibrationRevision: initialMeta.calibrationRevision ?? 1,
      regionId: initialMeta.regionId ?? 'hip',
      side: initialMeta.side ?? 'right',
      cameraIntrinsics: initialMeta.cameraIntrinsics ? deepClone(initialMeta.cameraIntrinsics) : undefined,
      markerCalibration: initialMeta.markerCalibration ? deepClone(initialMeta.markerCalibration) : undefined,
      pivotCalibration: initialMeta.pivotCalibration ? deepClone(initialMeta.pivotCalibration) : undefined,
      events: [],
    };
  }

  private pushEvent(ev: Omit<RecordedSessionEvent, 'seqIndex'>): void {
    const entry: RecordedSessionEvent = {
      seqIndex: this.nextSeqIndex++,
      ...ev,
    };
    const arr = this.recording.events;
    if (this.ringCount < MAX_RECORDED_EVENTS) {
      arr.push(entry);
      this.ringCount++;
    } else {
      arr[this.ringHead] = entry;
      this.ringHead = (this.ringHead + 1) % MAX_RECORDED_EVENTS;
    }
  }

  private materializeEvents(): RecordedSessionEvent[] {
    const arr = this.recording.events;
    if (this.ringHead === 0) return arr;
    const ordered = new Array<RecordedSessionEvent>(this.ringCount);
    for (let i = 0; i < this.ringCount; i++) {
      ordered[i] = arr[(this.ringHead + i) % arr.length];
    }
    return ordered;
  }

  isEnabled(): boolean {
    return this.enabled;
  }

  setEnabled(enabled: boolean): void {
    this.enabled = enabled;
  }

  start(meta: RecorderStartMetadata = {}): void {
    this.ringHead = 0;
    this.ringCount = 0;
    this.nextSeqIndex = 0;
    this.recording = {
      schemaVersion: '4.0.0',
      recordingId: meta.recordingId ?? this.recording.recordingId,
      createdAtIso: meta.createdAtIso ?? this.recording.createdAtIso,
      calibrationRevision: meta.calibrationRevision ?? this.recording.calibrationRevision,
      regionId: meta.regionId ?? this.recording.regionId,
      side: meta.side ?? this.recording.side,
      cameraIntrinsics: meta.cameraIntrinsics ? deepClone(meta.cameraIntrinsics) : this.recording.cameraIntrinsics,
      markerCalibration: meta.markerCalibration ? deepClone(meta.markerCalibration) : this.recording.markerCalibration,
      pivotCalibration: meta.pivotCalibration ? deepClone(meta.pivotCalibration) : this.recording.pivotCalibration,
      events: [],
    };
    this.enabled = true;
  }

  stop(): SessionRecording {
    this.enabled = false;
    return this.getRecording();
  }

  recordMeasurement(measurement: TrackingMeasurement): void {
    if (!this.enabled) return;
    this.pushEvent({
      kind: 'measurement',
      timestampMs: measurement.captureTimestampMs,
      measurement: cloneMeasurement(measurement),
    });
  }

  recordStep(timestampMs: number): void {
    if (!this.enabled) return;
    this.pushEvent({
      kind: 'step',
      timestampMs,
    });
  }

  recordBeginCalibration(timestampMs: number): void {
    if (!this.enabled) return;
    this.pushEvent({
      kind: 'begin_calibration',
      timestampMs,
    });
  }

  recordFinishCalibration(timestampMs: number): void {
    if (!this.enabled) return;
    this.pushEvent({
      kind: 'finish_calibration',
      timestampMs,
    });
  }

  recordReset(
    timestampMs: number,
    resetReason: 'mode' | 'region' | 'side' | 'recenter' | 'disconnect' | 'manual' = 'manual',
  ): void {
    if (!this.enabled) return;
    this.pushEvent({
      kind: 'reset',
      timestampMs,
      resetReason,
    });
  }

  getRecording(): SessionRecording {
    return deepClone({
      ...this.recording,
      events: this.materializeEvents(),
    });
  }

  toJSON(pretty = false): string {
    const out = this.ringHead === 0
      ? this.recording
      : { ...this.recording, events: this.materializeEvents() };
    return JSON.stringify(out, null, pretty ? 2 : undefined);
  }

  static parseJSON(json: string): SessionRecording {
    const parsed = JSON.parse(json) as SessionRecording;
    if (!parsed || parsed.schemaVersion !== '4.0.0' || !Array.isArray(parsed.events)) {
      throw new Error('Invalid SonoBody v4.0 SessionRecording JSON');
    }
    return parsed;
  }
}

export class SessionReplayer {
  private recording: SessionRecording;
  private cursor = 0;

  constructor(recording: SessionRecording) {
    this.recording = deepClone(recording);
  }

  static fromJSON(json: string): SessionReplayer {
    return new SessionReplayer(SessionRecorder.parseJSON(json));
  }

  resetCursor(): void {
    this.cursor = 0;
  }

  getRecording(): SessionRecording {
    return this.recording;
  }

  hasNext(): boolean {
    return this.cursor < this.recording.events.length;
  }

  stepNext(estimator: MultimodalPoseEstimator): ReplayedFrame | null {
    if (this.cursor >= this.recording.events.length) return null;
    const ev = this.recording.events[this.cursor++];
    let ingestResult: FusionIngestResult | undefined;
    let pose: ProbePoseSnapshot;

    if (ev.kind === 'measurement' && ev.measurement) {
      ingestResult = estimator.ingest(deepClone(ev.measurement));
      pose = ingestResult.pose;
    } else if (ev.kind === 'begin_calibration') {
      estimator.beginCalibration(ev.timestampMs);
      pose = estimator.getPoseSnapshot(ev.timestampMs);
    } else if (ev.kind === 'finish_calibration') {
      estimator.finishCalibration(ev.timestampMs);
      pose = estimator.getPoseSnapshot(ev.timestampMs);
    } else if (ev.kind === 'reset') {
      estimator.reset(ev.resetReason ?? 'manual', { timestampMs: ev.timestampMs, clearDedup: true });
      pose = estimator.getPoseSnapshot(ev.timestampMs);
    } else {
      pose = estimator.step(ev.timestampMs);
    }

    const state = estimator.getState();
    const quality = estimator.getQualitySummary(pose.timestampMs);
    return {
      seqIndex: ev.seqIndex,
      kind: ev.kind,
      timestampMs: pose.timestampMs,
      state,
      pose,
      quality,
      ingestResult,
    };
  }

  replayAll(estimator: MultimodalPoseEstimator): ReplayedFrame[] {
    this.resetCursor();
    estimator.reset('manual', { clearDedup: true, newSessionId: null, timestampMs: 0 });
    const frames: ReplayedFrame[] = [];
    while (this.hasNext()) {
      const f = this.stepNext(estimator);
      if (f) frames.push(f);
    }
    return frames;
  }
}
