/**
 * Ultrasound physical & physiological artefact models (v4.0):
 * - Pleural A-line reverberations at multiples k * d_p
 * - Respiratory pleural sliding phase & shimmer
 * - Curved lateral-edge refractive shadows (vessels/nerves) & Snell refraction
 * - Venous compressibility & arterial cardiac pulsatility
 * - Partial acoustic contact / probe lift-off coupling dropout
 */

export function computePleuralALineDepths(
  pleuraDepthM: number,
  maxDepthM: number,
  maxHarmonics = 4,
): number[] {
  if (pleuraDepthM < 0.004 || maxDepthM <= pleuraDepthM) return [];
  const depths: number[] = [];
  for (let k = 2; k <= maxHarmonics; k++) {
    const rk = k * pleuraDepthM;
    if (rk <= maxDepthM) depths.push(rk);
  }
  return depths;
}

export function pleuralALineAmplitude(
  harmonicK: number,
  cosIncidence: number,
  isTrachea = false,
): number {
  if (harmonicK < 2) return 0;
  const base = isTrachea ? 0.24 : 0.36;
  const absCos = Math.min(1, Math.max(0, Math.abs(cosIncidence)));
  return base * Math.pow(0.46, harmonicK - 2) * Math.pow(absCos, 1.2);
}

/** Longitudinal pleural excursion (mm) driven by monotonic respiratory cycle [0, 1). */
export function pleuralSlidingOffsetMm(
  respirationCycle: number,
  maxExcursionMm = 6.5,
): number {
  return maxExcursionMm * Math.sin(2 * Math.PI * respirationCycle);
}

/** Grazing-incidence refractive edge shadow loss (dB) at vessel or nerve/root margins. */
export function lateralEdgeShadowLossDb(
  cosIncidence: number,
  gradMagPerMm: number,
  isVessel: boolean,
): number {
  const absCos = Math.min(1, Math.max(0, Math.abs(cosIncidence)));
  if (absCos >= 0.36) return 0;
  const scale = isVessel ? 2.2 : 0.75;
  return scale * (1 - absCos / 0.36) * Math.min(Math.max(0, gradMagPerMm) * 2.5, 1.0);
}

/**
 * Snell's law lateral beam shift (m) at distance `pathBelowM` past an angled
 * interface with acoustic speed jump c1 -> c2.
 */
export function acousticRefractionShiftM(
  c1M_s: number,
  c2M_s: number,
  sinIncidence: number,
  pathBelowM: number,
): number {
  const s1 = Math.min(0.98, Math.max(-0.98, sinIncidence));
  const s2 = Math.min(0.98, Math.max(-0.98, s1 * (c2M_s / Math.max(c1M_s, 100))));
  const th1 = Math.asin(s1);
  const th2 = Math.asin(s2);
  return Math.max(0, pathBelowM) * Math.tan(th2 - th1);
}

/** Superficial vein compressibility ratio [0, 0.92] as a function of probe indentation (mm) and depth (mm). */
export function veinCompressionRatio(indentationMm: number, vesselDepthMm: number): number {
  const indent = Math.max(0, indentationMm);
  const depthScale = Math.exp(-Math.max(0, vesselDepthMm) / 38);
  return Math.min(0.92, Math.max(0, (indent / 12) * depthScale));
}

/** Physiological arterial radial strain waveform across cardiac cycle [0, 1). */
export function arterialPulseStrain(cardiacCycle: number): number {
  const ph = ((cardiacCycle % 1) + 1) % 1;
  // Systolic upstroke peak near 0.16, dicrotic notch near 0.38, smooth diastolic decay
  const sys = Math.exp(-0.5 * Math.pow((ph - 0.16) / 0.065, 2));
  const dicrotic = 0.35 * Math.exp(-0.5 * Math.pow((ph - 0.38) / 0.08, 2));
  const baseline = -0.015;
  return baseline + 0.075 * (sys + dicrotic);
}

/**
 * Lateral acoustic gel/skin coupling weight [0, 1] along normalized beam coordinate `s` in [0, 1].
 * Matches the GPU coupling dropout model in `SCATTER_FS` / `TRANSMIT_FS`.
 */
export function acousticCouplingWeight(
  beamFracS: number,
  leftContactFrac: number,
  rightContactFrac: number,
  couplingQuality: number,
): number {
  const s = Math.min(1, Math.max(0, beamFracS));
  const lFrac = Math.min(1, Math.max(0, leftContactFrac));
  const rFrac = Math.min(1, Math.max(0, rightContactFrac));
  const qual = Math.min(1, Math.max(0, couplingQuality));

  const smooth = (a: number, b: number, x: number) => {
    const t = Math.min(1, Math.max(0, (x - a) / Math.max(b - a, 1e-6)));
    return t * t * (3 - 2 * t);
  };
  const sL = 0.5 * (1 - lFrac);
  const sR = 1 - 0.5 * (1 - rFrac);
  const wL = lFrac >= 0.999 ? 1 : smooth(sL - 0.03, sL + 0.03, s);
  const wR = rFrac >= 0.999 ? 1 : (1 - smooth(sR - 0.03, sR + 0.03, s));
  return Math.min(1, Math.max(0, wL * wR * qual));
}
