/**
 * Spatial compounding schedules, generalized power-mean accumulator, and element apodisation (v4.0).
 * Matches `COMPOUND_SCHEDULES` and `COMPOUND_ACCUM_FS` in `src/usSim.ts`.
 */

export type CompoundMode = 'high' | 'medium' | 'off';
export type ApodisationWindow = 'hann' | 'hamming' | 'tukey';

export interface SteeredAngleStep {
  steerDeg: number;
  steerRad: number;
  weight: number;
}

const DEG_TO_RAD = Math.PI / 180;

const SCHEDULE_TABLE: Record<CompoundMode, { linear: [number, number][]; convex: [number, number][] }> = {
  high: {
    linear: [[-14, 0.14], [-7, 0.22], [7, 0.22], [14, 0.14], [0, 0.28]],
    convex: [[-11, 0.14], [-5.5, 0.22], [5.5, 0.22], [11, 0.14], [0, 0.28]],
  },
  medium: {
    linear: [[-10, 0.27], [10, 0.27], [0, 0.46]],
    convex: [[-8, 0.27], [8, 0.27], [0, 0.46]],
  },
  off: {
    linear: [[0, 1.0]],
    convex: [[0, 1.0]],
  },
};

function freezeSchedule(entries: readonly (readonly [number, number])[]): SteeredAngleStep[] {
  return Object.freeze(
    entries.map(([deg, weight]) =>
      Object.freeze({
        steerDeg: deg,
        steerRad: deg * DEG_TO_RAD,
        weight,
      }),
    ),
  ) as SteeredAngleStep[];
}

const FROZEN_SCHEDULES: Readonly<Record<CompoundMode, Readonly<{ linear: SteeredAngleStep[]; convex: SteeredAngleStep[] }>>> = Object.freeze({
  high: Object.freeze({
    linear: freezeSchedule(SCHEDULE_TABLE.high.linear),
    convex: freezeSchedule(SCHEDULE_TABLE.high.convex),
  }),
  medium: Object.freeze({
    linear: freezeSchedule(SCHEDULE_TABLE.medium.linear),
    convex: freezeSchedule(SCHEDULE_TABLE.medium.convex),
  }),
  off: Object.freeze({
    linear: freezeSchedule(SCHEDULE_TABLE.off.linear),
    convex: freezeSchedule(SCHEDULE_TABLE.off.convex),
  }),
});

export function getCompoundingSchedule(
  kind: 'convex' | 'linear' | 'hockey',
  mode: CompoundMode,
): SteeredAngleStep[] {
  const family = kind === 'convex' ? 'convex' : 'linear';
  return FROZEN_SCHEDULES[mode][family];
}

/**
 * Generalized power-mean compounding accumulator (`p = 1.35`, Rayleigh norm = `0.94`)
 * preserving sharp specular lamellae while reducing diffuse speckle variance.
 */
export function powerMeanCompound(
  values: readonly number[],
  weights: readonly number[],
  powerP = 1.35,
  normScale = 0.94,
): number {
  if (values.length === 0 || values.length !== weights.length) return 0;
  if (values.length === 1) return Math.max(0, values[0]);
  let num = 0;
  let den = 0;
  for (let i = 0; i < values.length; i++) {
    const w = Math.max(0, weights[i]);
    if (w <= 0) continue;
    const v = Math.max(values[i], 1e-6);
    num += Math.pow(v, powerP) * w;
    den += w;
  }
  if (den <= 1e-9) return 0;
  return Math.pow(Math.max(num / den, 1e-12), 1 / powerP) * normScale;
}

/** Effective number of independent angles N_eff = 1 / sum(w_i^2) for normalized weights. */
export function effectiveCompoundingCount(weights: readonly number[]): number {
  let wSum = 0;
  for (const w of weights) wSum += Math.max(0, w);
  if (wSum <= 0) return 1;
  let sq = 0;
  for (const w of weights) {
    const wn = Math.max(0, w) / wSum;
    sq += wn * wn;
  }
  return sq > 0 ? 1 / sq : 1;
}

export function apodisationWeight(
  normalizedPos01: number,
  windowType: ApodisationWindow = 'hann',
): number {
  const u = Math.min(1, Math.max(0, normalizedPos01));
  if (windowType === 'hann') {
    return 0.5 * (1 - Math.cos(2 * Math.PI * u));
  }
  if (windowType === 'hamming') {
    return 0.54 - 0.46 * Math.cos(2 * Math.PI * u);
  }
  // Tukey window alpha = 0.5
  const alpha = 0.5;
  if (u < alpha * 0.5) {
    return 0.5 * (1 + Math.cos(Math.PI * ((2 * u) / alpha - 1)));
  }
  if (u > 1 - alpha * 0.5) {
    return 0.5 * (1 + Math.cos(Math.PI * ((2 * u) / alpha - 2 / alpha + 1)));
  }
  return 1.0;
}
