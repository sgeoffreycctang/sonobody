/**
 * Two-way frequency-dependent acoustic attenuation, 3-band TGC, shadowing,
 * and posterior acoustic enhancement along ultrasound A-lines (v4.0).
 */

export interface ThreeBandTgcConfig {
  slopeCoeff?: number; // legacy linear TGC slope (matches uTGC, default ~0.69)
  nearDb?: number;     // near-field TGC offset (dB, centered <= 0.15 * depth)
  midDb?: number;      // mid-field TGC offset (dB, centered ~ 0.50 * depth)
  farDb?: number;      // far-field TGC offset (dB, centered >= 0.85 * depth)
}

function smoothstep(edge0: number, edge1: number, x: number): number {
  const t = Math.min(1, Math.max(0, (x - edge0) / Math.max(edge1 - edge0, 1e-9)));
  return t * t * (3 - 2 * t);
}

/** Two-way attenuation loss in dB for one path step `stepCm` at `freqMHz`. */
export function twoWayAttenuationDb(
  attenDbPerCmMHz: number,
  freqMHz: number,
  stepCm: number,
): number {
  return 2 * Math.max(0, freqMHz) * Math.max(0, attenDbPerCmMHz) * Math.max(0, stepCm);
}

/** Smooth partition-of-unity 3-band TGC gain (dB) at depth `depthM` over `maxDepthM`. */
export function evaluateThreeBandTgcDb(
  depthM: number,
  maxDepthM: number,
  tgc: ThreeBandTgcConfig,
): number {
  const tD = Math.min(1, Math.max(0, depthM / Math.max(maxDepthM, 1e-5)));
  const wNear = 1 - smoothstep(0.15, 0.50, tD);
  const wFar = smoothstep(0.50, 0.85, tD);
  const wMid = 1 - wNear - wFar;
  const nearDb = tgc.nearDb ?? 0;
  const midDb = tgc.midDb ?? 0;
  const farDb = tgc.farDb ?? 0;
  return nearDb * wNear + midDb * wMid + farDb * wFar;
}

/** Posterior acoustic enhancement (dB) behind a low-attenuation fluid lumen. */
export function posteriorEnhancementDb(
  fluidAttenDbCmMHz: number,
  backgroundAttenDbCmMHz: number,
  diameterCm: number,
  freqMHz: number,
): number {
  return 2 * Math.max(0, freqMHz) * (backgroundAttenDbCmMHz - fluidAttenDbCmMHz) * Math.max(0, diameterCm);
}

export interface AxialSampleInput {
  attenDbCmMHz: number;
  ifLossDb?: number;
  echoAmp?: number;
}

export interface AxialSampleOutput {
  depthM: number;
  cumAttenIntegral: number;
  netLossDb: number;
  transmitAmp: number;
  receivedAmp: number;
}

/**
 * Integrate cumulative two-way attenuation and delayed interface loss along a 1D beam,
 * applying baseline slope TGC + 3-band TGC matching `TRANSMIT_FS`.
 */
export function simulateAxialBeamPropagation(
  samples: readonly AxialSampleInput[],
  maxDepthM: number,
  freqMHz: number,
  tgc: ThreeBandTgcConfig = {},
  delaySteps = 4,
): AxialSampleOutput[] {
  const n = samples.length;
  const out: AxialSampleOutput[] = new Array(n);
  if (n === 0) return out;

  const dzM = maxDepthM / n;
  const dzCm = dzM * 100;
  const slope = tgc.slopeCoeff ?? 0.69;

  let sumAtt = 0;
  const cumIf = new Float64Array(n + 1);
  for (let j = 0; j < n; j++) {
    cumIf[j + 1] = cumIf[j] + (samples[j].ifLossDb ?? 0);
  }

  for (let j = 0; j < n; j++) {
    const depthM = ((j + 0.5) / n) * maxDepthM;
    const rCm = depthM * 100;
    const jDel = Math.max(0, j - Math.max(0, delaySteps));
    const sumIf = cumIf[jDel];
    const bandDb = evaluateThreeBandTgcDb(depthM, maxDepthM, tgc);
    const minFloor = -3.0 - Math.max(bandDb, 0);
    const netLossDb = Math.max(
      2 * freqMHz * (sumAtt - slope * rCm) + sumIf - bandDb,
      minFloor,
    );
    const transmitAmp = Math.pow(10, -Math.min(netLossDb, 120) / 20);
    const echoAmp = samples[j].echoAmp ?? 1.0;

    out[j] = {
      depthM,
      cumAttenIntegral: sumAtt,
      netLossDb,
      transmitAmp,
      receivedAmp: echoAmp * transmitAmp,
    };
    sumAtt += samples[j].attenDbCmMHz * dzCm;
  }

  return out;
}
