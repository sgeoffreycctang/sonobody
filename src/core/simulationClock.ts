/**
 * Monotonic simulation clock and deterministic physiological phase accumulator.
 * Supports pause, slow-motion time scale, fixed-time stepping (tests/replay),
 * and clean phase reset so identical replays produce bitwise-identical phase.
 */

export interface PhysiologicalPhase {
  respirationCycle: number;  // [0, 1) where 0 = end-expiration, 0.45 = peak inspiration
  respirationHz: number;
  cardiacCycle: number;      // [0, 1) systole peak around 0.16
  cardiacHz: number;
  elapsedSimSec: number;
  paused: boolean;
  timeScale: number;
}

export class SimulationClock {
  private lastWallMs: number | null = null;
  private fixedNowMs: number | null = null;
  private simSec = 0;
  private paused = false;
  private timeScale = 1.0;
  private respHz = 0.22; // ~13.2 breaths/min
  private cardHz = 1.15; // ~69 bpm

  nowMs(): number {
    if (this.fixedNowMs !== null) return this.fixedNowMs;
    return typeof performance !== 'undefined' ? performance.now() : Date.now();
  }

  /** Enable deterministic fixed clock for offline unit tests and replay verification. */
  setFixedTimeMs(ms: number | null) {
    this.fixedNowMs = ms;
    if (ms !== null && this.lastWallMs === null) {
      this.lastWallMs = ms;
    }
  }

  setPaused(paused: boolean) {
    this.paused = paused;
  }

  isPaused(): boolean {
    return this.paused;
  }

  setTimeScale(scale: number) {
    this.timeScale = Math.max(0, Math.min(4, Number.isFinite(scale) ? scale : 1));
  }

  getTimeScale(): number {
    return this.timeScale;
  }

  setRates(respirationHz: number, cardiacHz: number) {
    this.respHz = Math.max(0.05, Math.min(1.0, respirationHz));
    this.cardHz = Math.max(0.4, Math.min(3.5, cardiacHz));
  }

  resetPhase(simSec = 0) {
    this.simSec = Math.max(0, simSec);
    this.lastWallMs = this.nowMs();
  }

  advance(explicitDtSec?: number): PhysiologicalPhase {
    const tMs = this.nowMs();
    let dt = explicitDtSec !== undefined
      ? Math.max(0, explicitDtSec)
      : (this.lastWallMs === null ? 0 : Math.min(0.1, Math.max(0, (tMs - this.lastWallMs) / 1000)));
    this.lastWallMs = tMs;
    if (!this.paused) {
      this.simSec += dt * this.timeScale;
    }
    const resp = ((this.simSec * this.respHz) % 1 + 1) % 1;
    const card = ((this.simSec * this.cardHz) % 1 + 1) % 1;
    return {
      respirationCycle: resp,
      respirationHz: this.respHz,
      cardiacCycle: card,
      cardiacHz: this.cardHz,
      elapsedSimSec: this.simSec,
      paused: this.paused,
      timeScale: this.timeScale,
    };
  }

  snapshotPhase(): PhysiologicalPhase {
    return this.advance(0);
  }
}
