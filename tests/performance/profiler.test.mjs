import test from 'node:test';
import assert from 'node:assert/strict';

import {
  QUALITY_TIER_PRESETS,
  RuntimeProfiler,
  getQualityTierPreset,
} from '../../src/core/profiler.ts';

test('QUALITY_TIER_PRESETS map compat/standard/high/research and preserve anatomy & registration', () => {
  assert.deepEqual(Object.keys(QUALITY_TIER_PRESETS), ['compat', 'standard', 'high', 'research']);

  assert.equal(QUALITY_TIER_PRESETS.compat.elevSlices, 1);
  assert.equal(QUALITY_TIER_PRESETS.compat.compoundMode, 'off');
  assert.equal(QUALITY_TIER_PRESETS.compat.gpuTimerEnabled, false);

  assert.equal(QUALITY_TIER_PRESETS.standard.elevSlices, 3);
  assert.equal(QUALITY_TIER_PRESETS.standard.compoundMode, 'medium');
  assert.equal(QUALITY_TIER_PRESETS.standard.gpuTimerEnabled, false);

  assert.equal(QUALITY_TIER_PRESETS.high.elevSlices, 3);
  assert.equal(QUALITY_TIER_PRESETS.high.compoundMode, 'high');
  assert.equal(QUALITY_TIER_PRESETS.high.gpuTimerEnabled, false);

  assert.equal(QUALITY_TIER_PRESETS.research.elevSlices, 3);
  assert.equal(QUALITY_TIER_PRESETS.research.compoundMode, 'high');
  assert.equal(QUALITY_TIER_PRESETS.research.gpuTimerEnabled, true);

  for (const tier of ['compat', 'standard', 'high', 'research']) {
    assert.equal(getQualityTierPreset(tier).preservesAnatomyAndRegistration, true);
  }

  const profiler = new RuntimeProfiler({ initialTier: 'compat' });
  const simMock = { elevSlices: 3, compoundMode: 'medium', depthM: 0.045, probeWidthM: 0.048 };
  profiler.applyToSimulation(simMock);
  assert.equal(simMock.elevSlices, 1);
  assert.equal(simMock.compoundMode, 'off');
  assert.equal(simMock.depthM, 0.045);
  assert.equal(simMock.probeWidthM, 0.048);
});

test('RuntimeProfiler computes rolling p50/p95 CPU timings and dropped frames', () => {
  const profiler = new RuntimeProfiler({ initialTier: 'standard', windowSize: 20, droppedFrameThresholdMs: 30 });
  for (let i = 1; i <= 20; i++) {
    profiler.recordPassTimings({
      simCpuMs: i,
      frameCpuMs: i * 0.5,
      readbackMs: 0.4,
      trackingMs: 1.2,
      frameDeltaMs: i === 20 ? 45 : 16,
    });
  }
  const snap = profiler.snapshot();
  assert.equal(snap.frameCount, 20);
  assert.equal(snap.droppedFrames, 1);
  assert.equal(snap.simCpuMs.p50Ms, 10);
  assert.equal(snap.simCpuMs.p95Ms, 19);
  assert.equal(snap.frameCpuMs.p50Ms, 5);
  assert.equal(snap.readbackMs.lastMs, 0.4);
  assert.equal(snap.trackingMs.lastMs, 1.2);
});

test('RuntimeProfiler handles WebGL2 EXT_disjoint_timer_query_webgl2 non-blocking and discards disjoint queries', () => {
  let disjointFlag = false;
  let resultAvailable = false;
  let queryNs = 4_500_000; // 4.5 ms
  const deletedQueries = [];

  const ext = {
    QUERY_COUNTER_BITS_EXT: 0x8864,
    TIME_ELAPSED_EXT: 0x88bf,
    TIMESTAMP_EXT: 0x8e28,
    GPU_DISJOINT_EXT: 0x8fbb,
  };

  const mockGl = {
    QUERY_RESULT_AVAILABLE: 0x8867,
    QUERY_RESULT: 0x8866,
    getExtension(name) {
      return name === 'EXT_disjoint_timer_query_webgl2' ? ext : null;
    },
    getParameter(pname) {
      if (pname === ext.GPU_DISJOINT_EXT) {
        const cur = disjointFlag;
        disjointFlag = false;
        return cur;
      }
      return 0;
    },
    createQuery() {
      return { id: Math.random() };
    },
    beginQuery() {},
    endQuery() {},
    getQueryParameter(_q, pname) {
      if (pname === this.QUERY_RESULT_AVAILABLE) return resultAvailable;
      if (pname === this.QUERY_RESULT) return queryNs;
      return 0;
    },
    deleteQuery(q) {
      deletedQueries.push(q);
    },
  };

  const profiler = new RuntimeProfiler({ initialTier: 'standard' });
  assert.equal(profiler.attachWebGL2(mockGl), true);
  // Not active in 'standard' tier
  assert.equal(profiler.beginGpuPass('sim'), false);

  // Active in 'research' tier
  profiler.setQualityTier('research');
  assert.equal(profiler.beginGpuPass('sim'), true);
  assert.equal(profiler.endGpuPass(), true);
  // Non-blocking poll while not available yet
  assert.equal(profiler.pollGpuQueries(), 0);
  assert.equal(profiler.snapshot().pendingGpuQueries, 1);

  // Now available and non-disjoint
  resultAvailable = true;
  assert.equal(profiler.pollGpuQueries(), 1);
  assert.equal(profiler.snapshot().gpuSimMs.lastMs, 4.5);
  assert.equal(deletedQueries.length, 1);

  // Next query suffers GPU_DISJOINT_EXT -> MUST be discarded!
  resultAvailable = false;
  assert.equal(profiler.beginGpuPass('sim'), true);
  assert.equal(profiler.endGpuPass(), true);
  disjointFlag = true;
  resultAvailable = true;
  queryNs = 999_000_000;
  assert.equal(profiler.pollGpuQueries(), 0);
  const snap = profiler.snapshot();
  assert.equal(snap.gpuDisjointCount, 1);
  assert.equal(snap.gpuSimMs.count, 1);
  assert.equal(snap.gpuSimMs.lastMs, 4.5);
  assert.equal(snap.pendingGpuQueries, 0);
});

test('RuntimeProfiler tracks WebGL context loss and restoration cleanly', () => {
  const listeners = new Map();
  let prevented = false;
  const mockCanvas = {
    addEventListener(ev, fn) { listeners.set(ev, fn); },
    removeEventListener(ev) { listeners.delete(ev); },
    getContext() { return null; },
  };

  let lostCount = 0;
  let restoredCount = 0;
  const profiler = new RuntimeProfiler({
    initialTier: 'research',
    onContextLost: () => { lostCount++; },
    onContextRestored: () => { restoredCount++; },
  });
  profiler.attachCanvasContextListeners(mockCanvas);
  assert.equal(profiler.getWebGLContextState().status, 'healthy');

  listeners.get('webglcontextlost')({ preventDefault: () => { prevented = true; } });
  assert.equal(prevented, true);
  assert.equal(lostCount, 1);
  assert.equal(profiler.getWebGLContextState().status, 'lost');
  assert.equal(profiler.getWebGLContextState().lossCount, 1);

  listeners.get('webglcontextrestored')();
  assert.equal(restoredCount, 1);
  assert.equal(profiler.getWebGLContextState().status, 'healthy');
  assert.equal(profiler.getWebGLContextState().restoreCount, 1);

  profiler.dispose();
  assert.equal(listeners.size, 0);
});
