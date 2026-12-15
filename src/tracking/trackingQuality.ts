import type { TrackingSourceId, TrackingState } from '../core/contracts';

/**
 * D5 Tracking Quality & Diagnostics Monitor.
 *
 * Aggregates per-source residuals, effective fusion weights, uncertainty sigma,
 * transport latency percentiles (p50 / p95), duplicate/outlier/obsolete-session
 * rejections, dropout counters, and explicit stale/held visibility flags.
 */

export interface SourceQualitySnapshot {
  source: TrackingSourceId;
  sampleCount: number;
  acceptedCount: number;
  rejectedDuplicateCount: number;
  rejectedObsoleteSessionCount: number;
  rejectedOutlierCount: number;
  rejectedOutOfWindowCount: number;
  dropoutCount: number;
  lastAlignedCaptureMs: number | null;
  lastReceiveMs: number | null;
  lastResidualPosM: number;
  lastResidualDeg: number;
  rmsResidualPosM: number;
  rmsResidualDeg: number;
  effectiveWeight: number;
  latencyP50Ms: number;
  latencyP95Ms: number;
  status: 'active' | 'suppressed' | 'degraded' | 'stale' | 'idle';
}

export interface TrackingQualitySummary {
  timestampMs: number;
  state: TrackingState;
  isStale: boolean;
  isHeld: boolean;
  isPredicted: boolean;
  isLost: boolean;
  isReacquiring: boolean;
  overallConfidence: number;
  positionSigmaM: number;
  orientationSigmaRad: number;
  latencyP50Ms: number;
  latencyP95Ms: number;
  totalDropouts: number;
  totalOutliers: number;
  totalDuplicates: number;
  totalObsoleteSessionRejects: number;
  perSource: Partial<Record<TrackingSourceId, SourceQualitySnapshot>>;
}

interface MutableSourceStats {
  source: TrackingSourceId;
  sampleCount: number;
  acceptedCount: number;
  rejectedDuplicateCount: number;
  rejectedObsoleteSessionCount: number;
  rejectedOutlierCount: number;
  rejectedOutOfWindowCount: number;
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

export function computePercentile(values: readonly number[], quantile: number): number {
  if (!values.length) return 0;
  const sorted = [...values].sort((a, b) => a - b);
  const q = Math.max(0, Math.min(1, quantile));
  const idx = Math.min(sorted.length - 1, Math.max(0, Math.ceil(q * sorted.length) - 1));
  return sorted[idx];
}

export class TrackingQualityMonitor {
  private windowSize: number;
  private sources = new Map<TrackingSourceId, MutableSourceStats>();
  private allLatenciesMs: number[] = [];
  private totalDropouts = 0;

  constructor(windowSize = 200) {
    this.windowSize = Math.max(16, windowSize);
  }

  reset(): void {
    this.sources.clear();
    this.allLatenciesMs = [];
    this.totalDropouts = 0;
  }

  private getOrCreate(source: TrackingSourceId): MutableSourceStats {
    let s = this.sources.get(source);
    if (!s) {
      s = {
        source,
        sampleCount: 0,
        acceptedCount: 0,
        rejectedDuplicateCount: 0,
        rejectedObsoleteSessionCount: 0,
        rejectedOutlierCount: 0,
        rejectedOutOfWindowCount: 0,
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
      this.sources.set(source, s);
    }
    return s;
  }

  private pushBounded(arr: number[], value: number): void {
    arr.push(value);
    if (arr.length > this.windowSize) arr.shift();
  }

  recordDuplicate(source: TrackingSourceId): void {
    const s = this.getOrCreate(source);
    s.sampleCount++;
    s.rejectedDuplicateCount++;
  }

  recordObsoleteSession(source: TrackingSourceId): void {
    const s = this.getOrCreate(source);
    s.sampleCount++;
    s.rejectedObsoleteSessionCount++;
  }

  recordOutOfWindow(source: TrackingSourceId): void {
    const s = this.getOrCreate(source);
    s.sampleCount++;
    s.rejectedOutOfWindowCount++;
  }

  recordOutlier(source: TrackingSourceId, residualPosM: number, residualDeg: number): void {
    const s = this.getOrCreate(source);
    s.sampleCount++;
    s.rejectedOutlierCount++;
    s.lastResidualPosM = residualPosM;
    s.lastResidualDeg = residualDeg;
    s.effectiveWeight = 0;
  }

  recordAccepted(params: {
    source: TrackingSourceId;
    alignedCaptureMs: number;
    receiveMs: number;
    latencyMs: number;
    residualPosM: number;
    residualDeg: number;
    effectiveWeight: number;
    status: 'active' | 'suppressed' | 'degraded';
  }): void {
    const s = this.getOrCreate(params.source);
    s.sampleCount++;
    s.acceptedCount++;
    s.lastAlignedCaptureMs = params.alignedCaptureMs;
    s.lastReceiveMs = params.receiveMs;
    s.lastResidualPosM = params.residualPosM;
    s.lastResidualDeg = params.residualDeg;
    s.effectiveWeight = params.effectiveWeight;
    s.status = params.status;

    const lat = Math.max(0, params.latencyMs);
    this.pushBounded(s.latenciesMs, lat);
    this.pushBounded(this.allLatenciesMs, lat);
    this.pushBounded(s.posResidualsSq, params.residualPosM * params.residualPosM);
    this.pushBounded(s.degResidualsSq, params.residualDeg * params.residualDeg);
  }

  recordDropout(source?: TrackingSourceId): void {
    this.totalDropouts++;
    if (source) {
      const s = this.getOrCreate(source);
      s.dropoutCount++;
      s.status = 'stale';
      s.effectiveWeight = 0;
    }
  }

  snapshot(params: {
    timestampMs: number;
    state: TrackingState;
    overallConfidence: number;
    positionSigmaM: number;
    orientationSigmaRad: number;
    staleAgeThresholdMs?: number;
  }): TrackingQualitySummary {
    const staleThresh = params.staleAgeThresholdMs ?? 350;
    const perSource: Partial<Record<TrackingSourceId, SourceQualitySnapshot>> = {};
    let totalOutliers = 0;
    let totalDuplicates = 0;
    let totalObsoleteSessionRejects = 0;

    for (const [src, s] of this.sources.entries()) {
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
        params.timestampMs - s.lastAlignedCaptureMs > staleThresh;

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
        latencyP50Ms: computePercentile(s.latenciesMs, 0.5),
        latencyP95Ms: computePercentile(s.latenciesMs, 0.95),
        status: stale ? 'stale' : s.status,
      };
    }

    const isHeld = params.state === 'HELD';
    const isPredicted = params.state === 'PREDICTED';
    const isLost = params.state === 'LOST';
    const isReacquiring = params.state === 'REACQUIRING';
    const isStale = isHeld || isLost;

    return {
      timestampMs: params.timestampMs,
      state: params.state,
      isStale,
      isHeld,
      isPredicted,
      isLost,
      isReacquiring,
      overallConfidence: params.overallConfidence,
      positionSigmaM: params.positionSigmaM,
      orientationSigmaRad: params.orientationSigmaRad,
      latencyP50Ms: computePercentile(this.allLatenciesMs, 0.5),
      latencyP95Ms: computePercentile(this.allLatenciesMs, 0.95),
      totalDropouts: this.totalDropouts,
      totalOutliers,
      totalDuplicates,
      totalObsoleteSessionRejects,
      perSource,
    };
  }
}
