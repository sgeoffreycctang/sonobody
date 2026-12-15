import type { TransducerProfile } from '../core/contracts';
import type { AxialSampleInput, AxialSampleOutput, ThreeBandTgcConfig } from './propagation';
import type { SpeckleStats } from './scatterers';

/**
 * Numerical ultrasound physics phantoms (v4.0) for G2 verification without WebGL:
 *  1. Homogeneous speckle (Rayleigh SNR & speckle cell autocorrelation)
 *  2. Point-target PSF across depths (near, focus, far FWHM)
 *  3. Angled specular interface & fibre anisotropy
 *  4. Anechoic fluid cyst/vessel (CNR & posterior acoustic enhancement)
 *  5. Attenuation & 3-band TGC slope calibration
 *  6. Cortical bone shadow & pleural A-line reverberation spacing
 */

export interface PhantomPhysicsOps {
  axialSigmaM(profile: TransducerProfile): number;
  latSigmaM(profile: TransducerProfile, depthM: number, focusOverrideM?: number): number;
  scatterCellMm(profile: TransducerProfile): number;
  evaluateHomogeneousSpeckleField(params: {
    nx: number; nz: number; dxMm: number; dzMm: number;
    scatCellMm: number; sigmaLatMm: number; sigmaAxMm: number;
    baseAmp: number; coherentSpec?: number; steerRad?: number;
    seedOffset?: number; offsetMm?: [number, number, number];
  }): { real: Float64Array; imag: Float64Array; env: Float64Array };
  computeSpeckleStats(values: ArrayLike<number>): SpeckleStats;
  estimateSpeckleAutocorrelationSize(
    env: ArrayLike<number>, nx: number, nz: number, dxMm: number, dzMm: number,
  ): { lateralFwhmMm: number; axialFwhmMm: number; aspectRatio: number };
  evaluateInterfaceBoundary(params: {
    z1MRayl: number; z2MRayl: number; cosIncidence: number;
    boundaryGain: number; diffuseFraction: number; specExponent: number;
    interfaceGain?: number;
  }): { pressureRefl: number; intensityRefl: number; echoAmplitude: number; transmissionLossDb: number };
  simulateAxialBeamPropagation(
    samples: readonly AxialSampleInput[],
    maxDepthM: number,
    freqMHz: number,
    tgc?: ThreeBandTgcConfig,
    delaySteps?: number,
  ): AxialSampleOutput[];
  posteriorEnhancementDb(
    fluidAttenDbCmMHz: number, backgroundAttenDbCmMHz: number, diameterCm: number, freqMHz: number,
  ): number;
  computePleuralALineDepths(pleuraDepthM: number, maxDepthM: number, maxHarmonics?: number): number[];
  pleuralALineAmplitude(harmonicK: number, cosIncidence: number, isTrachea?: boolean): number;
  envelopeToDisplayGray(params: {
    envelope: number; freqMHz: number; depthCm: number;
    gainDb: number; dynamicRangeDb: number; elecNoiseOn?: boolean;
  }): number;
}

export interface HomogeneousSpeckleResult {
  stats: SpeckleStats;
  autocorr: { lateralFwhmMm: number; axialFwhmMm: number; aspectRatio: number };
  sigmaLatMm: number;
  sigmaAxMm: number;
}

export function evaluateHomogeneousSpecklePhantom(
  profile: TransducerProfile,
  ops: PhantomPhysicsOps,
  opts: { nx?: number; nz?: number; dxMm?: number; dzMm?: number; baseAmp?: number; seedOffset?: number } = {},
): HomogeneousSpeckleResult {
  const nx = opts.nx ?? 160;
  const nz = opts.nz ?? 256;
  const dxMm = opts.dxMm ?? (profile.apertureWidthM * 1000) / 448;
  const dzMm = opts.dzMm ?? (profile.defaultDepthM * 1000) / 1024;
  const sigmaLatMm = ops.latSigmaM(profile, profile.transmitFocusM) * 1000;
  const sigmaAxMm = ops.axialSigmaM(profile) * 1000;
  const scatCellMm = ops.scatterCellMm(profile);

  const { env } = ops.evaluateHomogeneousSpeckleField({
    nx, nz, dxMm, dzMm, scatCellMm, sigmaLatMm, sigmaAxMm,
    baseAmp: opts.baseAmp ?? 0.05,
    seedOffset: opts.seedOffset ?? 0,
    offsetMm: [12, 18, 24],
  });

  // Exclude outer filter boundaries for clean statistics
  const mx = 16;
  const mz = 24;
  const interior: number[] = [];
  for (let j = mz; j < nz - mz; j++) {
    for (let i = mx; i < nx - mx; i++) {
      interior.push(env[j * nx + i]);
    }
  }
  const stats = ops.computeSpeckleStats(interior);
  const autocorr = ops.estimateSpeckleAutocorrelationSize(env, nx, nz, dxMm, dzMm);
  return { stats, autocorr, sigmaLatMm, sigmaAxMm };
}

export interface PointTargetPsfMeasurement {
  depthM: number;
  measuredLatFwhmMm: number;
  measuredAxFwhmMm: number;
  theoreticalLatFwhmMm: number;
  theoreticalAxFwhmMm: number;
  peakAmp: number;
}

export function evaluatePointTargetPsfPhantom(
  profile: TransducerProfile,
  depthsM: readonly number[],
  ops: PhantomPhysicsOps,
): PointTargetPsfMeasurement[] {
  const FWHM = 2.3548200450309493;
  const dxMm = 0.04;
  const dzMm = 0.02;
  const halfX = 100; // +-4.0 mm
  const halfZ = 100; // +-2.0 mm
  const sigZMm = ops.axialSigmaM(profile) * 1000;

  const measureFwhm = (profile1D: Float64Array, stepMm: number): number => {
    let peakIdx = 0;
    let peak = -1;
    for (let i = 0; i < profile1D.length; i++) {
      if (profile1D[i] > peak) { peak = profile1D[i]; peakIdx = i; }
    }
    const half = 0.5 * peak;
    let left = peakIdx;
    while (left > 0 && profile1D[left] > half) left--;
    let right = peakIdx;
    while (right < profile1D.length - 1 && profile1D[right] > half) right++;

    const leftFrac = left < peakIdx
      ? left + (half - profile1D[left]) / Math.max(profile1D[left + 1] - profile1D[left], 1e-12)
      : peakIdx;
    const rightFrac = right > peakIdx
      ? (right - 1) + (half - profile1D[right - 1]) / Math.min(profile1D[right] - profile1D[right - 1], -1e-12)
      : peakIdx;
    return (rightFrac - leftFrac) * stepMm;
  };

  return depthsM.map((depthM) => {
    const sigLatMm = ops.latSigmaM(profile, depthM) * 1000;
    const nx = halfX * 2 + 1;
    const nz = halfZ * 2 + 1;
    const grid = new Float64Array(nx * nz);

    for (let j = 0; j < nz; j++) {
      const zOffMm = (j - halfZ) * dzMm;
      const ez = Math.exp(-0.5 * (zOffMm / sigZMm) * (zOffMm / sigZMm));
      for (let i = 0; i < nx; i++) {
        const xOffMm = (i - halfX) * dxMm;
        const ex = Math.exp(-0.5 * (xOffMm / sigLatMm) * (xOffMm / sigLatMm));
        grid[j * nx + i] = ex * ez;
      }
    }

    const latSlice = new Float64Array(nx);
    for (let i = 0; i < nx; i++) latSlice[i] = grid[halfZ * nx + i];
    const axSlice = new Float64Array(nz);
    for (let j = 0; j < nz; j++) axSlice[j] = grid[j * nx + halfX];

    return {
      depthM,
      measuredLatFwhmMm: measureFwhm(latSlice, dxMm),
      measuredAxFwhmMm: measureFwhm(axSlice, dzMm),
      theoreticalLatFwhmMm: FWHM * sigLatMm,
      theoreticalAxFwhmMm: FWHM * sigZMm,
      peakAmp: grid[halfZ * nx + halfX],
    };
  });
}

export interface AngledInterfaceMeasurement {
  angleDeg: number;
  cosIncidence: number;
  echoAmp: number;
  echoDb: number;
  transmissionLossDb: number;
  anisotropyDropDb: number;
}

export function evaluateAngledInterfacePhantom(
  anglesDeg: readonly number[],
  ops: PhantomPhysicsOps,
): AngledInterfaceMeasurement[] {
  const raw = anglesDeg.map((angleDeg) => {
    const rad = (angleDeg * Math.PI) / 180;
    const cosIncidence = Math.abs(Math.cos(rad));
    // Fibrous tendon/fascia interface inside fat/muscle
    const res = ops.evaluateInterfaceBoundary({
      z1MRayl: 1.42,
      z2MRayl: 1.94,
      cosIncidence,
      boundaryGain: 1.65,
      diffuseFraction: 0.10,
      specExponent: 3.0,
      interfaceGain: 1.0,
    });
    // Fibre backscatter anisotropy ~ pow(perp, 2.4)
    const fibreScatter = 0.24 * (0.26 + 0.74 * Math.pow(cosIncidence, 2.4));
    const echoAmp = res.echoAmplitude + fibreScatter;
    const echoDb = 20 * Math.log10(Math.max(echoAmp, 1e-7));
    return {
      angleDeg,
      cosIncidence,
      echoAmp,
      echoDb,
      transmissionLossDb: res.transmissionLossDb,
    };
  });
  const refDb = raw[0]?.echoDb ?? 0;
  return raw.map((r) => ({ ...r, anisotropyDropDb: refDb - r.echoDb }));
}

export interface FluidCystPhantomResult {
  lumenMeanEnv: number;
  bgMeanEnv: number;
  lumenMeanGray: number;
  bgMeanGray: number;
  contrastDb: number;
  cnrEnv: number;
  cnrGray: number;
  posteriorEnhancementDb: number;
  theoreticalEnhancementDb: number;
}

export function evaluateFluidCystPhantom(
  profile: TransducerProfile,
  ops: PhantomPhysicsOps,
  opts: { cystDepthMm?: number; cystRadiusMm?: number } = {},
): FluidCystPhantomResult {
  const cystDepthMm = opts.cystDepthMm ?? 20;
  const cystRadiusMm = opts.cystRadiusMm ?? 5;
  const nx = 96;
  const nz = 220;
  const maxDepthM = 0.044;
  const widthM = 0.036;
  const dxMm = (widthM * 1000) / nx;
  const dzMm = (maxDepthM * 1000) / nz;

  const sigmaLatMm = ops.latSigmaM(profile, cystDepthMm / 1000) * 1000;
  const sigmaAxMm = ops.axialSigmaM(profile) * 1000;
  const scatCellMm = ops.scatterCellMm(profile);

  // Generate unit-amplitude complex speckle then modulate locally by tissue backscatter and propagation
  const { env: unitEnv } = ops.evaluateHomogeneousSpeckleField({
    nx, nz, dxMm, dzMm, scatCellMm, sigmaLatMm, sigmaAxMm,
    baseAmp: 1.0, offsetMm: [5, 5, 5],
  });

  const cx = (nx - 1) * 0.5;
  const bgEcho = 0.055;
  const fluidEcho = 0.0005;
  const bgAtten = 0.76;
  const fluidAtten = 0.05;

  const envGrid = new Float64Array(nx * nz);
  const grayGrid = new Float64Array(nx * nz);

  const lumenEnvs: number[] = [];
  const bgEnvs: number[] = [];
  const lumenGrays: number[] = [];
  const bgGrays: number[] = [];
  const postCystEnvs: number[] = [];
  const postLatEnvs: number[] = [];

  for (let i = 0; i < nx; i++) {
    const xMm = (i - cx) * dxMm;
    const col: AxialSampleInput[] = new Array(nz);
    const insideCyst = new Uint8Array(nz);

    for (let j = 0; j < nz; j++) {
      const zMm = (j + 0.5) * dzMm;
      const dist = Math.hypot(xMm, zMm - cystDepthMm);
      const inCyst = dist <= cystRadiusMm;
      insideCyst[j] = inCyst ? 1 : 0;
      col[j] = {
        attenDbCmMHz: inCyst ? fluidAtten : bgAtten,
        echoAmp: (inCyst ? fluidEcho : bgEcho) * unitEnv[j * nx + i],
      };
    }

    // Standard simulator TGC slope (0.69) with soft tissue background (0.76 dB/cm/MHz)
    const prop = ops.simulateAxialBeamPropagation(
      col, maxDepthM, profile.centreFrequencyMHz, { slopeCoeff: 0.69 }, 2,
    );

    for (let j = 0; j < nz; j++) {
      const zMm = (j + 0.5) * dzMm;
      const e = prop[j].receivedAmp;
      const g = ops.envelopeToDisplayGray({
        envelope: e,
        freqMHz: profile.centreFrequencyMHz,
        depthCm: zMm / 10,
        gainDb: 12,
        dynamicRangeDb: profile.dynamicRangeDb,
        elecNoiseOn: false,
      });
      envGrid[j * nx + i] = e;
      grayGrid[j * nx + i] = g;

      const dist = Math.hypot(xMm, zMm - cystDepthMm);
      if (dist <= cystRadiusMm - 1.2) {
        lumenEnvs.push(e);
        lumenGrays.push(g);
      } else if (Math.abs(xMm) >= cystRadiusMm + 3.0 && zMm >= 14 && zMm <= 26) {
        bgEnvs.push(e);
        bgGrays.push(g);
      }
      if (zMm >= cystDepthMm + cystRadiusMm + 2.0 && zMm <= cystDepthMm + cystRadiusMm + 9.0) {
        if (Math.abs(xMm) <= cystRadiusMm * 0.6) postCystEnvs.push(e);
        else if (Math.abs(xMm) >= cystRadiusMm + 3.0) postLatEnvs.push(e);
      }
    }
  }

  const stat = (arr: number[]) => {
    const m = arr.reduce((a, b) => a + b, 0) / Math.max(arr.length, 1);
    const v = arr.reduce((a, b) => a + (b - m) * (b - m), 0) / Math.max(arr.length, 1);
    return { mean: m, var: v };
  };

  const lE = stat(lumenEnvs);
  const bE = stat(bgEnvs);
  const lG = stat(lumenGrays);
  const bG = stat(bgGrays);
  const pC = stat(postCystEnvs);
  const pL = stat(postLatEnvs);

  return {
    lumenMeanEnv: lE.mean,
    bgMeanEnv: bE.mean,
    lumenMeanGray: lG.mean,
    bgMeanGray: bG.mean,
    contrastDb: 20 * Math.log10(Math.max(bE.mean, 1e-9) / Math.max(lE.mean, 1e-9)),
    cnrEnv: Math.abs(bE.mean - lE.mean) / Math.sqrt(Math.max(0.5 * (bE.var + lE.var), 1e-12)),
    cnrGray: Math.abs(bG.mean - lG.mean) / Math.sqrt(Math.max(0.5 * (bG.var + lG.var), 1e-12)),
    posteriorEnhancementDb: 20 * Math.log10(Math.max(pC.mean, 1e-9) / Math.max(pL.mean, 1e-9)),
    theoreticalEnhancementDb: ops.posteriorEnhancementDb(
      fluidAtten, bgAtten, (2 * cystRadiusMm) / 10, profile.centreFrequencyMHz,
    ),
  };
}

export interface AttenuationTgcResult {
  expectedSlopeDbPerCm: number;
  measuredUncompensatedSlopeDbPerCm: number;
  uncompensatedSpreadDb: number;
  compensatedSpreadDb: number;
  threeBandFarBoostDb: number;
}

export function evaluateAttenuationTgcPhantom(
  freqMHz: number,
  attenDbCmMHz: number,
  ops: PhantomPhysicsOps,
): AttenuationTgcResult {
  const n = 128;
  const maxDepthM = 0.06;
  const samples: AxialSampleInput[] = Array.from({ length: n }, () => ({
    attenDbCmMHz,
    echoAmp: 1.0,
  }));

  const uncomp = ops.simulateAxialBeamPropagation(samples, maxDepthM, freqMHz, { slopeCoeff: 0 }, 0);
  const comp = ops.simulateAxialBeamPropagation(samples, maxDepthM, freqMHz, { slopeCoeff: attenDbCmMHz }, 0);
  const bandBoost = ops.simulateAxialBeamPropagation(
    samples, maxDepthM, freqMHz, { slopeCoeff: attenDbCmMHz, nearDb: -3, midDb: 0, farDb: 6 }, 0,
  );

  // Linear regression on uncompensated dB vs depth cm
  const xs: number[] = [];
  const ys: number[] = [];
  let minUncomp = Infinity, maxUncomp = -Infinity;
  let minComp = Infinity, maxComp = -Infinity;
  for (let j = 4; j < n - 4; j++) {
    const xCm = uncomp[j].depthM * 100;
    const dbU = 20 * Math.log10(Math.max(uncomp[j].transmitAmp, 1e-12));
    const dbC = 20 * Math.log10(Math.max(comp[j].transmitAmp, 1e-12));
    xs.push(xCm);
    ys.push(dbU);
    minUncomp = Math.min(minUncomp, dbU);
    maxUncomp = Math.max(maxUncomp, dbU);
    minComp = Math.min(minComp, dbC);
    maxComp = Math.max(maxComp, dbC);
  }
  const mx = xs.reduce((a, b) => a + b, 0) / xs.length;
  const my = ys.reduce((a, b) => a + b, 0) / ys.length;
  let num = 0, den = 0;
  for (let i = 0; i < xs.length; i++) {
    num += (xs[i] - mx) * (ys[i] - my);
    den += (xs[i] - mx) * (xs[i] - mx);
  }
  const slope = num / Math.max(den, 1e-12);
  const farIdx = n - 6;
  const farBaseDb = 20 * Math.log10(Math.max(comp[farIdx].transmitAmp, 1e-12));
  const farBandDb = 20 * Math.log10(Math.max(bandBoost[farIdx].transmitAmp, 1e-12));

  return {
    expectedSlopeDbPerCm: -2 * freqMHz * attenDbCmMHz,
    measuredUncompensatedSlopeDbPerCm: slope,
    uncompensatedSpreadDb: maxUncomp - minUncomp,
    compensatedSpreadDb: maxComp - minComp,
    threeBandFarBoostDb: farBandDb - farBaseDb,
  };
}

export interface BonePleuraPhantomResult {
  boneShadowDropDb: number;
  pleuraDepthM: number;
  expectedALineDepthsM: number[];
  detectedALineDepthsM: number[];
  aLineAmplitudes: number[];
}

export function evaluateBoneAndPleuraPhantom(
  freqMHz: number,
  ops: PhantomPhysicsOps,
): BonePleuraPhantomResult {
  const n = 512;
  const maxDepthM = 0.064;
  const dzM = maxDepthM / n;

  // Bone column: soft tissue 0..14mm, bone cortex 14..18mm, deep shadow 18..64mm
  const boneCol: AxialSampleInput[] = new Array(n);
  for (let j = 0; j < n; j++) {
    const zMm = (j + 0.5) * dzM * 1000;
    const isBone = zMm >= 14 && zMm <= 18;
    const ifLoss = Math.abs(zMm - 14) < 0.2 ? 6.5 : 0;
    boneCol[j] = {
      attenDbCmMHz: isBone ? 22.0 : 0.72,
      ifLossDb: ifLoss,
      echoAmp: isBone ? 0.25 : 0.04,
    };
  }
  const boneProp = ops.simulateAxialBeamPropagation(boneCol, maxDepthM, freqMHz, { slopeCoeff: 0.69 }, 2);
  let preBoneDb = 0, preCnt = 0;
  let postBoneDb = 0, postCnt = 0;
  for (let j = 0; j < n; j++) {
    const zMm = (j + 0.5) * dzM * 1000;
    const db = 20 * Math.log10(Math.max(boneProp[j].receivedAmp, 1e-9));
    if (zMm >= 6 && zMm <= 12) { preBoneDb += db; preCnt++; }
    if (zMm >= 22 && zMm <= 42) { postBoneDb += db; postCnt++; }
  }
  const boneShadowDropDb = (preBoneDb / Math.max(preCnt, 1)) - (postBoneDb / Math.max(postCnt, 1));

  // Pleura A-line profile: pleura at d_p = 14 mm -> A-lines at 28 mm, 42 mm, 56 mm
  const pleuraDepthM = 0.014;
  const cosP = 0.94;
  const expectedALineDepthsM = ops.computePleuralALineDepths(pleuraDepthM, maxDepthM, 4);
  const sigZ = 0.00032;
  const aLineProfile = new Float64Array(n);
  const aLineAmplitudes = [2, 3, 4].map((k) => ops.pleuralALineAmplitude(k, cosP, false));

  for (let j = 0; j < n; j++) {
    const r = (j + 0.5) * dzM;
    let spec = 0.96 * Math.exp(-0.5 * Math.pow((r - pleuraDepthM) / 0.00024, 2));
    for (let idx = 0; idx < expectedALineDepthsM.length; idx++) {
      const rk = expectedALineDepthsM[idx];
      spec += aLineAmplitudes[idx] * Math.exp(-0.5 * Math.pow((r - rk) / sigZ, 2));
    }
    aLineProfile[j] = spec;
  }

  // Peak detection below pleura (> 18 mm) using strict local window (> 1.5 mm separation)
  const detectedALineDepthsM: number[] = [];
  const halfWin = Math.max(2, Math.round(0.0015 / dzM));
  for (let j = halfWin; j < n - halfWin; j++) {
    const r = (j + 0.5) * dzM;
    if (r < pleuraDepthM + 0.004 || aLineProfile[j] <= 0.02) continue;
    let isMax = true;
    for (let k = -halfWin; k <= halfWin; k++) {
      if (k === 0) continue;
      if (k < 0 && aLineProfile[j + k] > aLineProfile[j]) { isMax = false; break; }
      if (k > 0 && aLineProfile[j + k] >= aLineProfile[j]) { isMax = false; break; }
    }
    if (isMax) detectedALineDepthsM.push(r);
  }

  return {
    boneShadowDropDb,
    pleuraDepthM,
    expectedALineDepthsM,
    detectedALineDepthsM,
    aLineAmplitudes,
  };
}
