import type { QualityTier } from './contracts';

export type ProfilerCompoundMode = 'high' | 'medium' | 'off';

export interface QualityTierPreset {
  readonly tier: QualityTier;
  readonly label: string;
  readonly elevSlices: 1 | 3;
  readonly compoundMode: ProfilerCompoundMode;
  readonly gpuTimerEnabled: boolean;
  readonly labelReadbackIntervalMs: number;
  readonly targetFrameBudgetMs: number;
  /** Invariant: quality presets NEVER modify anatomical dimensions, depth, or spatial registration. */
  readonly preservesAnatomyAndRegistration: true;
}

export const QUALITY_TIER_PRESETS: Readonly<Record<QualityTier, QualityTierPreset>> = Object.freeze({
  compat: Object.freeze({
    tier: 'compat',
    label: 'Compatibility',
    elevSlices: 1,
    compoundMode: 'off',
    gpuTimerEnabled: false,
    labelReadbackIntervalMs: 180,
    targetFrameBudgetMs: 33.3,
    preservesAnatomyAndRegistration: true,
  }),
  standard: Object.freeze({
    tier: 'standard',
    label: 'Standard',
    elevSlices: 3,
    compoundMode: 'medium',
    gpuTimerEnabled: false,
    labelReadbackIntervalMs: 90,
    targetFrameBudgetMs: 16.7,
    preservesAnatomyAndRegistration: true,
  }),
  high: Object.freeze({
    tier: 'high',
    label: 'High',
    elevSlices: 3,
    compoundMode: 'high',
    gpuTimerEnabled: false,
    labelReadbackIntervalMs: 90,
    targetFrameBudgetMs: 16.7,
    preservesAnatomyAndRegistration: true,
  }),
  research: Object.freeze({
    tier: 'research',
    label: 'Research',
    elevSlices: 3,
    compoundMode: 'high',
    gpuTimerEnabled: true,
    labelReadbackIntervalMs: 60,
    targetFrameBudgetMs: 16.7,
    preservesAnatomyAndRegistration: true,
  }),
});

export function getQualityTierPreset(tier: QualityTier): QualityTierPreset {
  return QUALITY_TIER_PRESETS[tier] ?? QUALITY_TIER_PRESETS.standard;
}

export interface LatencySummary {
  count: number;
  lastMs: number;
  meanMs: number;
  p50Ms: number;
  p95Ms: number;
  maxMs: number;
}

export interface CpuPassTimings {
  simCpuMs?: number;
  frameCpuMs?: number;
  readbackMs?: number;
  trackingMs?: number;
  frameDeltaMs?: number;
}

export type WebGLContextStatus = 'healthy' | 'lost' | 'restoring';

export interface WebGLContextState {
  status: WebGLContextStatus;
  lossCount: number;
  restoreCount: number;
  lastLossAtMs: number | null;
  lastRestoreAtMs: number | null;
}

export interface JsHeapStats {
  usedBytes: number;
  totalBytes: number;
  limitBytes: number;
}

export interface ProfilerSnapshot {
  qualityTier: QualityTier;
  preset: QualityTierPreset;
  frameCount: number;
  droppedFrames: number;
  simCpuMs: LatencySummary;
  frameCpuMs: LatencySummary;
  readbackMs: LatencySummary;
  trackingMs: LatencySummary;
  gpuSimMs: LatencySummary;
  gpuTimerSupported: boolean;
  gpuTimerActive: boolean;
  gpuDisjointCount: number;
  pendingGpuQueries: number;
  jsHeap: JsHeapStats | null;
  webglContext: WebGLContextState;
  recommendedTier: QualityTier;
}

export interface ProfilerOptions {
  initialTier?: QualityTier;
  windowSize?: number;
  autoAdapt?: boolean;
  droppedFrameThresholdMs?: number;
  onTierChanged?: (tier: QualityTier, preset: QualityTierPreset) => void;
  onContextLost?: () => void;
  onContextRestored?: () => void;
}

interface ExtDisjointTimerQueryWebGL2 {
  readonly QUERY_COUNTER_BITS_EXT: number;
  readonly TIME_ELAPSED_EXT: number;
  readonly TIMESTAMP_EXT: number;
  readonly GPU_DISJOINT_EXT: number;
}

interface PendingGpuQuery {
  query: WebGLQuery;
  label: string;
  startedAtMs: number;
}

const DEFAULT_TIME_ELAPSED_EXT = 0x88bf;
const DEFAULT_GPU_DISJOINT_EXT = 0x8fbb;

export class RollingLatencyBuffer {
  private readonly capacity: number;
  private readonly samples: number[] = [];
  private cursor = 0;
  private last = 0;
  private runningSum = 0;
  private dirty = false;
  private pushSinceSort = 0;
  private sortedCache: number[] = [];
  private cachedSummary: LatencySummary | null = null;

  constructor(capacity = 120) {
    this.capacity = Math.max(8, Math.floor(capacity));
  }

  push(valueMs: number): void {
    if (!Number.isFinite(valueMs) || valueMs < 0) return;
    this.last = valueMs;
    if (this.samples.length < this.capacity) {
      this.samples.push(valueMs);
      this.runningSum += valueMs;
    } else {
      this.runningSum += valueMs - this.samples[this.cursor];
      this.samples[this.cursor] = valueMs;
      this.cursor = (this.cursor + 1) % this.capacity;
    }
    this.dirty = true;
    this.pushSinceSort += 1;
  }

  clear(): void {
    this.samples.length = 0;
    this.sortedCache.length = 0;
    this.cursor = 0;
    this.last = 0;
    this.runningSum = 0;
    this.dirty = false;
    this.pushSinceSort = 0;
    this.cachedSummary = null;
  }

  private ensureSorted(): void {
    const n = this.samples.length;
    if (n === 0) {
      this.sortedCache.length = 0;
      this.cachedSummary = { count: 0, lastMs: 0, meanMs: 0, p50Ms: 0, p95Ms: 0, maxMs: 0 };
      this.dirty = false;
      this.pushSinceSort = 0;
      return;
    }
    if (!this.dirty && this.cachedSummary !== null) return;
    this.sortedCache.length = n;
    for (let i = 0; i < n; i++) this.sortedCache[i] = this.samples[i];
    this.sortedCache.sort((a, b) => a - b);
    const p50Idx = Math.min(n - 1, Math.max(0, Math.ceil(0.5 * n) - 1));
    const p95Idx = Math.min(n - 1, Math.max(0, Math.ceil(0.95 * n) - 1));
    this.cachedSummary = {
      count: n,
      lastMs: this.last,
      meanMs: Math.max(0, this.runningSum) / n,
      p50Ms: this.sortedCache[p50Idx],
      p95Ms: this.sortedCache[p95Idx],
      maxMs: this.sortedCache[n - 1],
    };
    this.dirty = false;
    this.pushSinceSort = 0;
  }

  percentile(q: number): number {
    if (this.samples.length === 0) return 0;
    this.ensureSorted();
    const clampedQ = Math.min(1, Math.max(0, q));
    const idx = Math.min(this.sortedCache.length - 1, Math.max(0, Math.ceil(clampedQ * this.sortedCache.length) - 1));
    return this.sortedCache[idx];
  }

  /** Lazy percentile read that recomputes at most once every `maxStalePushes` writes. */
  percentileCached(q: number, maxStalePushes = 15): number {
    if (this.samples.length === 0) return 0;
    if (this.dirty && (this.pushSinceSort >= maxStalePushes || this.sortedCache.length === 0)) {
      this.ensureSorted();
    }
    const m = this.sortedCache.length;
    if (m === 0) return this.last;
    const clampedQ = Math.min(1, Math.max(0, q));
    const idx = Math.min(m - 1, Math.max(0, Math.ceil(clampedQ * m) - 1));
    return this.sortedCache[idx];
  }

  summary(): LatencySummary {
    const n = this.samples.length;
    if (n === 0) {
      return { count: 0, lastMs: 0, meanMs: 0, p50Ms: 0, p95Ms: 0, maxMs: 0 };
    }
    this.ensureSorted();
    return {
      ...this.cachedSummary!,
      lastMs: this.last,
    };
  }
}

function nowWallMs(): number {
  return typeof performance !== 'undefined' ? performance.now() : Date.now();
}

export class RuntimeProfiler {
  private tier: QualityTier;
  private autoAdapt: boolean;
  private readonly droppedFrameThresholdMs: number;
  private readonly onTierChanged?: (tier: QualityTier, preset: QualityTierPreset) => void;
  private readonly onContextLostCb?: () => void;
  private readonly onContextRestoredCb?: () => void;

  private readonly simCpuStats: RollingLatencyBuffer;
  private readonly frameCpuStats: RollingLatencyBuffer;
  private readonly readbackStats: RollingLatencyBuffer;
  private readonly trackingStats: RollingLatencyBuffer;
  private readonly gpuSimStats: RollingLatencyBuffer;

  private frameCount = 0;
  private droppedFrames = 0;
  private slowStreak = 0;
  private fastStreak = 0;
  private lastTierChangeMs = 0;
  private recommendedTier: QualityTier;

  private gl: WebGL2RenderingContext | null = null;
  private timerExt: ExtDisjointTimerQueryWebGL2 | null = null;
  private activeGpuQuery: PendingGpuQuery | null = null;
  private pendingGpuQueries: PendingGpuQuery[] = [];
  private gpuDisjointCount = 0;
  private readonly maxPendingGpuQueries = 12;

  private canvasEl: HTMLCanvasElement | null = null;
  private onLostListener: ((e: Event) => void) | null = null;
  private onRestoredListener: (() => void) | null = null;
  private contextState: WebGLContextState = {
    status: 'healthy',
    lossCount: 0,
    restoreCount: 0,
    lastLossAtMs: null,
    lastRestoreAtMs: null,
  };

  constructor(options: ProfilerOptions = {}) {
    this.tier = options.initialTier ?? 'standard';
    this.recommendedTier = this.tier;
    this.autoAdapt = options.autoAdapt ?? false;
    this.droppedFrameThresholdMs = Math.max(16.7, options.droppedFrameThresholdMs ?? 36.0);
    this.onTierChanged = options.onTierChanged;
    this.onContextLostCb = options.onContextLost;
    this.onContextRestoredCb = options.onContextRestored;

    const win = options.windowSize ?? 120;
    this.simCpuStats = new RollingLatencyBuffer(win);
    this.frameCpuStats = new RollingLatencyBuffer(win);
    this.readbackStats = new RollingLatencyBuffer(win);
    this.trackingStats = new RollingLatencyBuffer(win);
    this.gpuSimStats = new RollingLatencyBuffer(win);
  }

  getQualityTier(): QualityTier {
    return this.tier;
  }

  getPreset(): QualityTierPreset {
    return getQualityTierPreset(this.tier);
  }

  getRecommendedTier(): QualityTier {
    return this.recommendedTier;
  }

  setAutoAdapt(enabled: boolean): void {
    this.autoAdapt = enabled;
  }

  setQualityTier(tier: QualityTier): QualityTierPreset {
    const changed = tier !== this.tier;
    this.tier = tier;
    this.recommendedTier = tier;
    this.slowStreak = 0;
    this.fastStreak = 0;
    this.lastTierChangeMs = nowWallMs();
    const preset = getQualityTierPreset(tier);
    if (changed) {
      this.onTierChanged?.(tier, preset);
    }
    return preset;
  }

  /**
   * Apply current QualityTier settings to USSim without modifying any anatomical
   * dimensions, depth, or coordinate registration.
   */
  applyToSimulation(sim: { elevSlices: 1 | 3; compoundMode: ProfilerCompoundMode }): QualityTierPreset {
    const preset = this.getPreset();
    sim.elevSlices = preset.elevSlices;
    sim.compoundMode = preset.compoundMode;
    return preset;
  }

  attachWebGL2(gl: WebGL2RenderingContext | null, canvas?: HTMLCanvasElement | null): boolean {
    this.clearPendingGpuQueries(false);
    this.gl = gl;
    this.timerExt = null;
    if (gl && typeof gl.getExtension === 'function') {
      try {
        this.timerExt = gl.getExtension('EXT_disjoint_timer_query_webgl2') as ExtDisjointTimerQueryWebGL2 | null;
      } catch {
        this.timerExt = null;
      }
    }
    if (canvas) {
      this.attachCanvasContextListeners(canvas);
    }
    return this.timerExt !== null;
  }

  attachCanvasContextListeners(canvas: HTMLCanvasElement): void {
    this.detachCanvasContextListeners();
    this.canvasEl = canvas;
    this.onLostListener = (e: Event) => {
      if (typeof (e as any).preventDefault === 'function') {
        (e as any).preventDefault();
      }
      this.handleContextLost();
    };
    this.onRestoredListener = () => {
      let restoredGl: WebGL2RenderingContext | null = this.gl;
      if (!restoredGl && this.canvasEl && typeof this.canvasEl.getContext === 'function') {
        try {
          restoredGl = this.canvasEl.getContext('webgl2') as WebGL2RenderingContext | null;
        } catch {
          restoredGl = null;
        }
      }
      this.handleContextRestored(restoredGl);
    };
    canvas.addEventListener('webglcontextlost', this.onLostListener);
    canvas.addEventListener('webglcontextrestored', this.onRestoredListener);
  }

  detachCanvasContextListeners(): void {
    if (this.canvasEl && this.onLostListener) {
      this.canvasEl.removeEventListener('webglcontextlost', this.onLostListener);
    }
    if (this.canvasEl && this.onRestoredListener) {
      this.canvasEl.removeEventListener('webglcontextrestored', this.onRestoredListener);
    }
    this.canvasEl = null;
    this.onLostListener = null;
    this.onRestoredListener = null;
  }

  handleContextLost(): void {
    this.contextState = {
      ...this.contextState,
      status: 'lost',
      lossCount: this.contextState.lossCount + 1,
      lastLossAtMs: nowWallMs(),
    };
    this.activeGpuQuery = null;
    this.pendingGpuQueries.length = 0;
    this.timerExt = null;
    this.onContextLostCb?.();
  }

  handleContextRestored(gl?: WebGL2RenderingContext | null): void {
    this.contextState = {
      ...this.contextState,
      status: 'healthy',
      restoreCount: this.contextState.restoreCount + 1,
      lastRestoreAtMs: nowWallMs(),
    };
    if (gl !== undefined) {
      this.gl = gl;
    }
    if (this.gl && typeof this.gl.getExtension === 'function') {
      try {
        this.timerExt = this.gl.getExtension('EXT_disjoint_timer_query_webgl2') as ExtDisjointTimerQueryWebGL2 | null;
      } catch {
        this.timerExt = null;
      }
    }
    this.onContextRestoredCb?.();
  }

  getWebGLContextState(): WebGLContextState {
    return { ...this.contextState };
  }

  isGpuTimerActive(): boolean {
    return (
      this.getPreset().gpuTimerEnabled &&
      this.contextState.status === 'healthy' &&
      this.gl !== null &&
      this.timerExt !== null
    );
  }

  beginGpuPass(label = 'us_sim'): boolean {
    if (!this.isGpuTimerActive() || !this.gl || !this.timerExt) return false;
    if (this.activeGpuQuery) return false;
    if (this.pendingGpuQueries.length >= this.maxPendingGpuQueries) {
      this.pollGpuQueries();
      if (this.pendingGpuQueries.length >= this.maxPendingGpuQueries) {
        return false;
      }
    }
    const gl = this.gl;
    const ext = this.timerExt;
    const timeElapsedEnum = ext.TIME_ELAPSED_EXT ?? DEFAULT_TIME_ELAPSED_EXT;
    const disjointEnum = ext.GPU_DISJOINT_EXT ?? DEFAULT_GPU_DISJOINT_EXT;
    try {
      // Clear any prior disjoint flag before initiating a new timer query.
      gl.getParameter(disjointEnum);
      const query = gl.createQuery();
      if (!query) return false;
      gl.beginQuery(timeElapsedEnum, query);
      this.activeGpuQuery = { query, label, startedAtMs: nowWallMs() };
      return true;
    } catch {
      this.activeGpuQuery = null;
      return false;
    }
  }

  endGpuPass(): boolean {
    if (!this.activeGpuQuery || !this.gl || !this.timerExt) {
      this.activeGpuQuery = null;
      return false;
    }
    if (this.contextState.status !== 'healthy') {
      this.activeGpuQuery = null;
      return false;
    }
    const gl = this.gl;
    const ext = this.timerExt;
    const timeElapsedEnum = ext.TIME_ELAPSED_EXT ?? DEFAULT_TIME_ELAPSED_EXT;
    const active = this.activeGpuQuery;
    this.activeGpuQuery = null;
    try {
      gl.endQuery(timeElapsedEnum);
      this.pendingGpuQueries.push(active);
      return true;
    } catch {
      try {
        gl.deleteQuery(active.query);
      } catch {}
      return false;
    }
  }

  /**
   * Non-blocking poll of completed WebGL2 timer queries.
   * Always checks GPU_DISJOINT_EXT before trusting any GPU timing sample.
   */
  pollGpuQueries(): number {
    if (!this.gl || !this.timerExt || this.pendingGpuQueries.length === 0) return 0;
    if (this.contextState.status !== 'healthy') {
      this.pendingGpuQueries.length = 0;
      return 0;
    }
    const gl = this.gl;
    const ext = this.timerExt;
    const disjointEnum = ext.GPU_DISJOINT_EXT ?? DEFAULT_GPU_DISJOINT_EXT;

    let disjoint = false;
    try {
      disjoint = Boolean(gl.getParameter(disjointEnum));
    } catch {
      disjoint = true;
    }
    if (disjoint) {
      this.gpuDisjointCount += 1;
      this.clearPendingGpuQueries(true);
      return 0;
    }

    let resolved = 0;
    while (this.pendingGpuQueries.length > 0) {
      const head = this.pendingGpuQueries[0];
      let available = false;
      try {
        available = Boolean(gl.getQueryParameter(head.query, gl.QUERY_RESULT_AVAILABLE));
      } catch {
        this.pendingGpuQueries.shift();
        continue;
      }
      if (!available) break;

      this.pendingGpuQueries.shift();
      let ns = 0;
      let postDisjoint = false;
      try {
        ns = Number(gl.getQueryParameter(head.query, gl.QUERY_RESULT));
        postDisjoint = Boolean(gl.getParameter(disjointEnum));
      } catch {
        postDisjoint = true;
      }
      try {
        gl.deleteQuery(head.query);
      } catch {}

      if (postDisjoint) {
        this.gpuDisjointCount += 1;
        this.clearPendingGpuQueries(true);
        break;
      }

      const ms = ns / 1e6;
      if (Number.isFinite(ms) && ms >= 0) {
        this.gpuSimStats.push(ms);
        resolved += 1;
      }
    }
    return resolved;
  }

  private clearPendingGpuQueries(deleteInGl: boolean): void {
    const gl = this.gl;
    if (deleteInGl && gl && this.contextState.status === 'healthy') {
      if (this.activeGpuQuery) {
        try {
          gl.deleteQuery(this.activeGpuQuery.query);
        } catch {}
      }
      for (const item of this.pendingGpuQueries) {
        try {
          gl.deleteQuery(item.query);
        } catch {}
      }
    }
    this.activeGpuQuery = null;
    this.pendingGpuQueries.length = 0;
  }

  recordPassTimings(timings: CpuPassTimings): void {
    let sawFrame = false;
    if (timings.simCpuMs !== undefined) {
      this.simCpuStats.push(timings.simCpuMs);
      sawFrame = true;
    }
    if (timings.frameCpuMs !== undefined) {
      this.frameCpuStats.push(timings.frameCpuMs);
      sawFrame = true;
    }
    if (timings.readbackMs !== undefined) {
      this.readbackStats.push(timings.readbackMs);
    }
    if (timings.trackingMs !== undefined) {
      this.trackingStats.push(timings.trackingMs);
    }
    if (sawFrame || timings.frameDeltaMs !== undefined) {
      this.frameCount += 1;
    }

    const workMs = (timings.simCpuMs ?? 0) + (timings.frameCpuMs ?? 0);
    const frameDurMs = timings.frameDeltaMs ?? workMs;
    const preset = this.getPreset();
    const dropLimit = Math.max(this.droppedFrameThresholdMs, preset.targetFrameBudgetMs * 1.5);
    if (frameDurMs > dropLimit) {
      this.droppedFrames += 1;
    }

    this.evaluateAdaptiveTier(workMs);
  }

  recordDroppedFrame(count = 1): void {
    if (Number.isFinite(count) && count > 0) {
      this.droppedFrames += Math.floor(count);
    }
  }

  private evaluateAdaptiveTier(latestWorkMs: number): void {
    const preset = this.getPreset();
    const now = nowWallMs();
    const cooldownMs = 2000;
    const combinedP95 = this.simCpuStats.percentileCached(0.95, 15) + this.frameCpuStats.percentileCached(0.95, 15);
    const metricMs = combinedP95 > 0 ? combinedP95 : latestWorkMs;

    if (metricMs > preset.targetFrameBudgetMs * 1.35 && latestWorkMs > preset.targetFrameBudgetMs) {
      this.slowStreak += 1;
      this.fastStreak = 0;
    } else if (metricMs < preset.targetFrameBudgetMs * 0.55) {
      this.fastStreak += 1;
      this.slowStreak = 0;
    } else {
      this.slowStreak = Math.max(0, this.slowStreak - 1);
      this.fastStreak = Math.max(0, this.fastStreak - 1);
    }

    let nextTier: QualityTier = this.tier;
    if (this.slowStreak >= 12 && now - this.lastTierChangeMs >= cooldownMs) {
      if (this.tier === 'high') nextTier = 'standard';
      else if (this.tier === 'standard') nextTier = 'compat';
    } else if (this.fastStreak >= 45 && now - this.lastTierChangeMs >= cooldownMs) {
      if (this.tier === 'compat') nextTier = 'standard';
      else if (this.tier === 'standard') nextTier = 'high';
    }

    this.recommendedTier = nextTier;
    if (this.autoAdapt && nextTier !== this.tier) {
      this.setQualityTier(nextTier);
    }
  }

  readJsHeap(): JsHeapStats | null {
    const perf = typeof performance !== 'undefined' ? (performance as any) : null;
    const mem = perf?.memory;
    if (!mem || typeof mem.usedJSHeapSize !== 'number') return null;
    return {
      usedBytes: mem.usedJSHeapSize,
      totalBytes: Number(mem.totalJSHeapSize ?? mem.usedJSHeapSize),
      limitBytes: Number(mem.jsHeapSizeLimit ?? mem.totalJSHeapSize ?? mem.usedJSHeapSize),
    };
  }

  snapshot(): ProfilerSnapshot {
    return {
      qualityTier: this.tier,
      preset: this.getPreset(),
      frameCount: this.frameCount,
      droppedFrames: this.droppedFrames,
      simCpuMs: this.simCpuStats.summary(),
      frameCpuMs: this.frameCpuStats.summary(),
      readbackMs: this.readbackStats.summary(),
      trackingMs: this.trackingStats.summary(),
      gpuSimMs: this.gpuSimStats.summary(),
      gpuTimerSupported: this.timerExt !== null,
      gpuTimerActive: this.isGpuTimerActive(),
      gpuDisjointCount: this.gpuDisjointCount,
      pendingGpuQueries: this.pendingGpuQueries.length + (this.activeGpuQuery ? 1 : 0),
      jsHeap: this.readJsHeap(),
      webglContext: this.getWebGLContextState(),
      recommendedTier: this.recommendedTier,
    };
  }

  dispose(): void {
    this.clearPendingGpuQueries(true);
    this.detachCanvasContextListeners();
    this.gl = null;
    this.timerExt = null;
  }
}
