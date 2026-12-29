/**
 * R02 Physical Acoustic Medium Table & Pure-TS Coherent Wave-Physics Evaluators.
 *
 * Strictly separate from R01 (`src/anatomy/tissueProperties.ts`), which MUST remain
 * 100% bit-identical (`changed_floats = 0/81920`).
 *
 * Values are literature-referenced (ICRU Report 61, Duck 1990 "Physical Properties
 * of Tissue", IT'IS Foundation Tissue Database v4.1) and paired with energy-calibrated
 * relative backscatter amplitude priors aligned to SonoBody's v5 display scale.
 *
 * Tiled GPU texture layout (`RGBA32F`, 1024 × 8) matches R01 bank indexing so
 * 4,096 structure IDs stay within `MAX_TEXTURE_SIZE`:
 *   logical (id in 0..4095, row in 0..1) -> texel (id & 1023, row * 4 + (id >> 10))
 *   Row 0: (rhoKgM3, cMS, zMRayl, alpha0DbCmMhz)
 *   Row 1: (attenPowerN, backscatterEta, effScattererNeff, anisotropyGamma)
 */

import { MODEL, tissueFor, type StructureMeta } from '../anatomy/tissueProperties';

export const PHYS_TABLE_LOGICAL_W = 4096;
export const PHYS_TABLE_W = 1024;
export const PHYS_TABLE_LOGICAL_ROWS = 2;
export const PHYS_TABLE_BANK_ROWS = 4; // 4096 / 1024
export const PHYS_TABLE_ROWS = PHYS_TABLE_LOGICAL_ROWS * PHYS_TABLE_BANK_ROWS; // 8
export const PHYS_TABLE_FLOATS = PHYS_TABLE_W * PHYS_TABLE_ROWS * 4; // 32768

const FWHM_PER_SIGMA = 2.3548200450309493; // 2 * sqrt(2 * ln(2))
const NP_PER_DB = Math.LN10 / 20; // 0.1151292546497023
const REF_SPEED_M_S = 1540.0;

export interface PhysicalMediumPrior {
  /** Mass density (kg/m³), ICRU-61 / Duck / IT'IS. */
  rhoKgM3: number;
  /** Longitudinal acoustic wave speed (m/s). */
  cMS: number;
  /** Specific acoustic impedance (MRayl = rhoKgM3 * cMS / 1e6). */
  zMRayl: number;
  /** Power-law attenuation prefactor (dB / cm / MHz^n). */
  alpha0DbCmMhz: number;
  /** Frequency attenuation exponent `n` (`alpha(f) = alpha0 * f^n`). */
  attenPowerN: number;
  /** Relative backscatter amplitude prior calibrated to SonoBody v5 B-mode scale. */
  backscatterEta: number;
  /** Effective number of scatterers per resolution cell (controls K-distribution vs Rayleigh). */
  effScattererNeff: number;
  /** Angular specular/backscatter falloff exponent `gamma`. */
  anisotropyGamma: number;
}

function makePrior(
  rhoKgM3: number,
  cMS: number,
  alpha0DbCmMhz: number,
  attenPowerN: number,
  backscatterEta: number,
  effScattererNeff: number,
  anisotropyGamma: number,
): PhysicalMediumPrior {
  return Object.freeze({
    rhoKgM3,
    cMS,
    zMRayl: (rhoKgM3 * cMS) / 1e6,
    alpha0DbCmMhz,
    attenPowerN,
    backscatterEta,
    effScattererNeff,
    anisotropyGamma,
  });
}

/**
 * Literature-referenced physical acoustic priors for all 23 `MODEL.*` tissue classes.
 * Every `zMRayl` strictly equals `rhoKgM3 * cMS / 1e6`.
 */
export const PHYSICAL_MEDIUM_PRIORS: Readonly<Record<number, PhysicalMediumPrior>> = Object.freeze({
  [MODEL.FAT]:          makePrior(911,   1450, 0.63,  1.00, 0.056,   5.5, 2.6),
  [MODEL.MUSCLE]:       makePrior(1090,  1580, 0.76,  1.10, 0.0175, 20.0, 2.4),
  [MODEL.FIBROUS]:      makePrior(1120,  1630, 1.25,  1.10, 0.210,   9.0, 3.4),
  [MODEL.NERVE]:        makePrior(1075,  1560, 0.80,  1.10, 0.145,   6.0, 2.2),
  [MODEL.BLOOD]:        makePrior(1050,  1575, 0.14,  1.20, 0.00035, 28.0, 1.0),
  [MODEL.BONE]:         makePrior(1908,  3200, 10.0,  1.00, 0.150,  16.0, 1.8),
  [MODEL.HYALINE]:      makePrior(1100,  1660, 0.85,  1.10, 0.026,  18.0, 1.6),
  [MODEL.FIBROCART]:    makePrior(1110,  1640, 1.10,  1.10, 0.200,  10.0, 2.4),
  [MODEL.FLUID]:        makePrior(1000,  1480, 0.0022, 2.00, 0.0008, 24.0, 1.0),
  [MODEL.NODE]:         makePrior(1035,  1550, 0.62,  1.10, 0.024,  16.0, 1.8),
  [MODEL.LUNG]:         makePrior(394,   650,  2.50,  1.00, 0.004,   4.0, 1.6),
  [MODEL.AIRWAY]:       makePrior(1.225, 343,  1.64,  2.00, 0.004,   4.0, 1.6),
  [MODEL.GLAND]:        makePrior(1050,  1560, 0.60,  1.10, 0.072,  20.0, 1.4),
  [MODEL.ROOT]:         makePrior(1075,  1555, 0.78,  1.10, 0.022,   7.0, 2.2),
  [MODEL.FASCIA]:       makePrior(1110,  1620, 0.95,  1.10, 0.195,   5.0, 3.6),
  [MODEL.LIVER]:        makePrior(1079,  1570, 0.50,  1.10, 0.088,  24.0, 1.2),
  [MODEL.SPLEEN]:       makePrior(1089,  1566, 0.45,  1.12, 0.082,  24.0, 1.2),
  [MODEL.KIDNEY]:       makePrior(1066,  1560, 0.55,  1.10, 0.068,  20.0, 1.3),
  [MODEL.PANCREAS]:     makePrior(1087,  1562, 0.58,  1.10, 0.105,  14.0, 1.4),
  [MODEL.FLUID_VISCUS]: makePrior(1010,  1540, 0.003, 2.00, 0.0006, 24.0, 1.0),
  [MODEL.BOWEL_GAS]:    makePrior(1.225, 420,  1.20,  1.10, 0.120,   3.5, 1.8),
  [MODEL.MYOCARDIUM]:   makePrior(1081,  1576, 0.66,  1.12, 0.048,  18.0, 2.6),
  [MODEL.BRAIN]:        makePrior(1046,  1550, 0.58,  1.10, 0.056,  18.0, 1.5),
});

export const PHYSICAL_BACKGROUND_PRIOR: PhysicalMediumPrior = PHYSICAL_MEDIUM_PRIORS[MODEL.FAT];

export const PHYSICAL_ID_OVERRIDES: Readonly<Record<string, PhysicalMediumPrior>> = Object.freeze({
  skin:              makePrior(1109,  1624, 0.90,   1.10, 0.150,   8.0, 2.0),
  subcutis:          makePrior(911,   1450, 0.63,   1.00, 0.056,   4.5, 2.8),
  cort_bone:         makePrior(1908,  3900, 12.0,   1.00, 0.160,  16.0, 1.8),
  psoas_tendon:      makePrior(1142,  1670, 1.35,   1.10, 0.235,   7.0, 3.8),
  psoas_tendon_l:    makePrior(1142,  1670, 1.35,   1.10, 0.235,   7.0, 3.8),
  parietal_pleura:   makePrior(1115,  1625, 1.00,   1.10, 0.260,   5.0, 3.2),
  parietal_pleura_l: makePrior(1115,  1625, 1.00,   1.10, 0.260,   5.0, 3.2),
  pleura_l:          makePrior(1115,  1625, 1.00,   1.10, 0.260,   5.0, 3.2),
  trachea:           makePrior(1.225, 343,  1.64,   2.00, 0.004,   4.0, 1.6),
  csf:               makePrior(1007,  1506, 0.0022, 2.00, 0.0005, 26.0, 1.0),
  artery:            makePrior(1050,  1575, 0.14,   1.20, 0.0003, 28.0, 1.0),
  vein:              makePrior(1050,  1575, 0.14,   1.20, 0.0003, 28.0, 1.0),
});

const MODEL_CANONICAL_R01_ECHO: Readonly<Partial<Record<number, number>>> = Object.freeze({
  [MODEL.FAT]: 0.041,
  [MODEL.MUSCLE]: 0.026,
});

export function physicalMediumFor(meta: StructureMeta): PhysicalMediumPrior {
  const idKey = meta.id;
  const ov = PHYSICAL_ID_OVERRIDES[idKey];
  if (ov) return ov;
  const catOv = PHYSICAL_ID_OVERRIDES[meta.category];
  if (catOv) return catOv;
  if (meta.category === 'artery' || meta.category === 'vein') {
    return PHYSICAL_ID_OVERRIDES[meta.category];
  }
  const t = tissueFor(meta);
  const base = PHYSICAL_MEDIUM_PRIORS[t.model] ?? PHYSICAL_BACKGROUND_PRIOR;
  const canon = MODEL_CANONICAL_R01_ECHO[t.model];
  if (canon && t.echo > 0 && Math.abs(t.echo - canon) > 1e-4) {
    return Object.freeze({
      ...base,
      backscatterEta: Math.min(0.45, base.backscatterEta * (t.echo / canon)),
    });
  }
  return base;
}

/** Write a single logical slot `(id, row)` into the tiled `1024 × 8` `RGBA32F` buffer. */
export function writePhysTableTexel(
  data: Float32Array,
  id: number,
  row: 0 | 1,
  a: number,
  b: number,
  c: number,
  d: number,
): void {
  if (id < 0 || id >= PHYS_TABLE_LOGICAL_W) return;
  const tx = id & (PHYS_TABLE_W - 1);
  const ty = row * PHYS_TABLE_BANK_ROWS + (id >> 10);
  const o = (ty * PHYS_TABLE_W + tx) * 4;
  data[o] = a;
  data[o + 1] = b;
  data[o + 2] = c;
  data[o + 3] = d;
}

/** Build a fresh, deterministic `1024 × 8` `RGBA32F` physical medium table for `structs`. */
export function buildPhysicalMediumTable(structs: readonly StructureMeta[]): Float32Array {
  const data = new Float32Array(PHYS_TABLE_FLOATS);
  const put = (id: number, p: PhysicalMediumPrior) => {
    writePhysTableTexel(data, id, 0, p.rhoKgM3, p.cMS, p.zMRayl, p.alpha0DbCmMhz);
    writePhysTableTexel(data, id, 1, p.attenPowerN, p.backscatterEta, p.effScattererNeff, p.anisotropyGamma);
  };
  put(0, PHYSICAL_BACKGROUND_PRIOR);
  const limit = Math.min(structs.length, PHYS_TABLE_LOGICAL_W - 1);
  for (let i = 0; i < limit; i++) {
    put(i + 1, physicalMediumFor(structs[i]));
  }
  return data;
}

/** Build a default 1-slot fallback physical medium table (when callers omit `physTex`). */
export function buildDefaultPhysicalMediumTable(): Float32Array {
  return buildPhysicalMediumTable([]);
}

/** 64-bit FNV-1a integrity hash (hex) matching R01 byte-hashing convention. */
export function hashPhysicalMediumTable(data: Float32Array): string {
  const bytes = new Uint8Array(data.buffer, data.byteOffset, data.byteLength);
  let h = 0xcbf29ce484222325n;
  const prime = 0x100000001b3n;
  const mask = 0xffffffffffffffffn;
  for (let i = 0; i < bytes.length; i++) {
    h ^= BigInt(bytes[i]);
    h = (h * prime) & mask;
  }
  return h.toString(16).padStart(16, '0');
}

/** Minimal `DataTexture` wrapper usable in browser (Three.js) without forcing Three import in Node unit tests. */
export function createPhysicalMediumTexture<T>(
  THREE_MOD: {
    DataTexture: new (
      data: Float32Array,
      width: number,
      height: number,
      format: any,
      type: any,
    ) => T & {
      minFilter: any;
      magFilter: any;
      generateMipmaps: boolean;
      needsUpdate: boolean;
    };
    RGBAFormat: any;
    FloatType: any;
    NearestFilter: any;
  },
  data: Float32Array,
): T {
  const copy = new Float32Array(PHYS_TABLE_FLOATS);
  copy.set(data.subarray(0, Math.min(data.length, copy.length)));
  const tex = new THREE_MOD.DataTexture(
    copy,
    PHYS_TABLE_W,
    PHYS_TABLE_ROWS,
    THREE_MOD.RGBAFormat,
    THREE_MOD.FloatType,
  );
  tex.minFilter = THREE_MOD.NearestFilter;
  tex.magFilter = THREE_MOD.NearestFilter;
  tex.generateMipmaps = false;
  tex.needsUpdate = true;
  return tex;
}

/* -------------------------------------------------------------------------- */
/* Pure-TS physical evaluators matching GLSL `hybrid` / `iq` math identically */
/* -------------------------------------------------------------------------- */

function clamp(x: number, lo: number, hi: number): number {
  return x < lo ? lo : (x > hi ? hi : x);
}

/**
 * Exact acoustic Fresnel pressure reflection/transmission & Snell refraction evaluator.
 * Matches GLSL `evalFresnelSnell` in `src/usSim.ts`.
 */
export function evalFresnelSnellInterface(params: {
  z1: number;
  z2: number;
  c1: number;
  c2: number;
  cosThetaI: number;
}): {
  rp: number;
  tp: number;
  sinThetaT: number;
  totalInternalReflection: boolean;
  criticalShadowDb: number;
  insertionLossDb: number;
} {
  const z1 = Math.max(1e-5, params.z1);
  const z2 = Math.max(1e-5, params.z2);
  const c1 = Math.max(1.0, params.c1);
  const c2 = Math.max(1.0, params.c2);
  const cosI = clamp(Math.abs(params.cosThetaI), 0, 1);
  const sinI = Math.sqrt(Math.max(0, 1 - cosI * cosI));
  const sinThetaT = (c2 / c1) * sinI;
  const totalInternalReflection = sinThetaT >= 1.0;

  let rp: number;
  let tp: number;
  if (totalInternalReflection) {
    rp = 1.0;
    tp = 0.0;
  } else {
    const cosT = Math.sqrt(Math.max(0, 1 - sinThetaT * sinThetaT));
    const num = z2 * cosI - z1 * cosT;
    const den = Math.max(1e-5, z2 * cosI + z1 * cosT);
    rp = num / den;
    tp = (2.0 * z2 * cosI) / den;
  }

  let criticalShadowDb = 0;
  if (sinThetaT >= 0.92) {
    const ramp = clamp((sinThetaT - 0.92) / 0.08, 0, 1);
    criticalShadowDb = totalInternalReflection ? 10.5 : (6.5 * Math.pow(ramp, 1.5));
  }
  const rp2 = clamp(rp * rp, 0, 1);
  const insertionLossDb = -20.0 * Math.log10(Math.max(1.0 - rp2, 0.01));

  return {
    rp,
    tp,
    sinThetaT,
    totalInternalReflection,
    criticalShadowDb,
    insertionLossDb,
  };
}

/**
 * Gaussian pulse center-frequency downshift from cumulative frequency-linear attenuation:
 *   `S(f) ~ exp(-(f - f0)^2 / (2 * sigmaB^2)) * exp(-2 * alpha_Np * z * f)`
 *   `f_c = max(0.55 * f0, f0 - 2 * sigmaB^2 * cumAlpha0Cm * (ln(10)/20))`
 */
export function evalCenterFreqDownshiftMHz(params: {
  f0MHz: number;
  bandwidthFrac: number;
  cumAlpha0Cm: number;
}): number {
  const f0 = Math.max(0.5, params.f0MHz);
  const bw = clamp(params.bandwidthFrac, 0.15, 1.2);
  const sigmaB = (bw * f0) / FWHM_PER_SIGMA;
  const shift = 2.0 * sigmaB * sigmaB * Math.max(0, params.cumAlpha0Cm) * NP_PER_DB;
  return Math.max(0.55 * f0, f0 - shift);
}

/**
 * Additional lateral beam-width sigma (m) from subcutaneous fat phase-screen aberration.
 * Scales monotonically with `sqrt(fatPathCm)`, local `fcMHz`, and slowness mismatch `|1/cFat - 1/cRef|`.
 */
export function evalFatAberrationSigmaM(params: {
  fatPathCm: number;
  fcMHz: number;
  cFatMS?: number;
  cRefMS?: number;
}): number {
  const fatCm = Math.max(0, params.fatPathCm);
  if (fatCm <= 0) return 0;
  const fc = Math.max(0.5, params.fcMHz);
  const cFat = Math.max(500, params.cFatMS ?? 1450);
  const cRef = Math.max(500, params.cRefMS ?? REF_SPEED_M_S);
  const refSlowDiff = Math.abs(1 / 1450 - 1 / REF_SPEED_M_S);
  const slowRatio = Math.abs(1 / cFat - 1 / cRef) / Math.max(refSlowDiff, 1e-9);
  return 0.00018 * Math.sqrt(fatCm) * (fc / 10.0) * slowRatio;
}

/**
 * Physical two-bounce parallel-interface reverberation echo amplitude (e.g. A-lines, fascia).
 */
export function evalReverberationEcho(params: {
  r1: number;
  r2: number;
  alphaDbCmMhz: number;
  fcMHz: number;
  roundTripCm: number;
}): number {
  const r1 = clamp(Math.abs(params.r1), 0, 1);
  const r2 = clamp(Math.abs(params.r2), 0, 1);
  const attenDb = Math.max(0, params.alphaDbCmMhz) * Math.max(0.5, params.fcMHz) * Math.max(0, params.roundTripCm);
  return r1 * r2 * Math.pow(10, -attenDb / 20.0);
}

/* -------------------------------------------------------------------------- */
/* Deterministic PRNG for synthetic coherent IQ phantom benchmarks            */
/* -------------------------------------------------------------------------- */

function mulberry32(seed: number): () => number {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function gaussianPair(rng: () => number): [number, number] {
  const u1 = Math.max(1e-7, rng());
  const u2 = rng();
  const r = Math.sqrt(-2 * Math.log(u1));
  return [r * Math.cos(2 * Math.PI * u2), r * Math.sin(2 * Math.PI * u2)];
}

/**
 * Sample Gamma(shape=alpha, scale=1/alpha) with unit mean via Marsaglia-Tsang for K-distribution variance.
 */
function sampleUnitGamma(alpha: number, rng: () => number): number {
  if (alpha >= 40) return 1.0;
  const a = Math.max(0.5, alpha);
  const d = a - 1 / 3;
  const c = 1 / Math.sqrt(9 * d);
  for (let guard = 0; guard < 64; guard++) {
    let x = 0;
    let v = 0;
    do {
      x = gaussianPair(rng)[0];
      v = 1 + c * x;
    } while (v <= 0);
    v = v * v * v;
    const u = Math.max(1e-7, rng());
    if (u < 1 - 0.0331 * x * x * x * x) return (d * v) / a;
    if (Math.log(u) < 0.5 * x * x + d * (1 - v + Math.log(v))) return (d * v) / a;
  }
  return 1.0;
}

export type CoherentPhantomKind =
  | 'homogeneous_speckle'
  | 'psf_vs_depth'
  | 'compounding_snr'
  | 'cyst_contrast'
  | 'attenuation_downshift'
  | 'fresnel_interface'
  | 'critical_edge_shadow'
  | 'pleural_alines'
  | 'anisotropy';

export interface CoherentPhantomParams {
  kind: CoherentPhantomKind;
  f0MHz?: number;
  bandwidthFrac?: number;
  cMS?: number;
  focusM?: number;
  fNumber?: number;
  alpha0DbCmMhz?: number;
  attenPowerN?: number;
  effScattererNeff?: number;
  anisotropyGamma?: number;
  compoundAngles?: number;
  nSamples?: number;
  seed?: number;
  z1?: number;
  z2?: number;
  c1?: number;
  c2?: number;
  cosThetaI?: number;
  pleuraDepthCm?: number;
  cystRadiusMm?: number;
}

/**
 * Multi-scatterer coherent baseband IQ phasor summation + separable PSF convolution +
 * quadrature envelope detection `sqrt(I^2 + Q^2)` over 9 canonical acoustic phantoms.
 */
export function evalCoherentIqPhantom(params: CoherentPhantomParams): Record<string, unknown> {
  const f0 = params.f0MHz ?? 10.0;
  const bw = params.bandwidthFrac ?? 0.66;
  const cMS = params.cMS ?? REF_SPEED_M_S;
  const focusM = params.focusM ?? 0.022;
  const fNum = params.fNumber ?? 2.8;
  const alpha0 = params.alpha0DbCmMhz ?? 0.55;
  const powerN = params.attenPowerN ?? 1.14;
  const neff = params.effScattererNeff ?? 24.0;
  const gamma = params.anisotropyGamma ?? 2.4;
  const lamM = cMS / (f0 * 1e6);
  const sigAx0 = (0.2145 * lamM) / bw;
  const sigLat0 = (1.02 * lamM * fNum) / FWHM_PER_SIGMA;
  const zR = 10.8 * lamM * fNum * fNum;
  const rng = mulberry32(params.seed ?? 1337);

  if (params.kind === 'homogeneous_speckle') {
    const nOut = Math.max(128, params.nSamples ?? 1024);
    const env = new Float64Array(nOut);
    const scPerCell = Math.max(3, Math.round(neff));
    const isSubRayleigh = neff < 12;
    let sum = 0;
    let sum2 = 0;
    let sum4 = 0;
    for (let i = 0; i < nOut; i++) {
      let re = 0;
      let im = 0;
      const cellGain = isSubRayleigh ? Math.sqrt(sampleUnitGamma(neff * 0.45, rng)) : 1.0;
      for (let m = 0; m < scPerCell; m++) {
        const dx = (rng() - 0.5) * 3.0 * sigLat0;
        const dz = (rng() - 0.5) * 3.0 * sigAx0;
        const w = Math.exp(-0.5 * ((dx / sigLat0) ** 2 + (dz / sigAx0) ** 2));
        const amp = (w / Math.sqrt(scPerCell)) * (0.6 + 0.8 * rng()) * cellGain;
        const ph = ((4 * Math.PI * f0 * 1e6) / cMS) * dz + rng() * 2 * Math.PI;
        re += amp * Math.cos(ph);
        im += amp * Math.sin(ph);
      }
      const e = Math.hypot(re, im);
      env[i] = e;
      sum += e;
      sum2 += e * e;
      sum4 += e * e * e * e;
    }
    const mean = sum / nOut;
    const variance = Math.max(0, sum2 / nOut - mean * mean);
    const std = Math.sqrt(variance);
    const snr = mean / Math.max(std, 1e-12);
    const kurtosis = sum4 / nOut / Math.max((sum2 / nOut) ** 2, 1e-18);
    return { kind: params.kind, neff, mean, std, snr, kurtosis, samples: Array.from(env.subarray(0, 64)) };
  }

  if (params.kind === 'psf_vs_depth') {
    const depthsM = [0.008, 0.015, focusM, 0.036, 0.052];
    const points = depthsM.map((z) => {
      const fc = evalCenterFreqDownshiftMHz({ f0MHz: f0, bandwidthFrac: bw, cumAlpha0Cm: alpha0 * z * 100 });
      const scale = f0 / fc;
      const latSig = sigLat0 * Math.sqrt(1 + ((z - focusM) / zR) ** 2) * scale;
      const axSig = sigAx0 * scale;
      // Verify peak via coherent IQ pulse evaluation at target offset 0 vs FWHM/2
      const envAt = (dx: number, dz: number) => {
        const w = Math.exp(-0.5 * ((dx / latSig) ** 2 + (dz / axSig) ** 2));
        const ph = ((4 * Math.PI * fc * 1e6) / cMS) * dz;
        return Math.hypot(w * Math.cos(ph), w * Math.sin(ph));
      };
      const peak = envAt(0, 0);
      return {
        depthMm: z * 1000,
        fcMHz: fc,
        latFwhmMm: latSig * FWHM_PER_SIGMA * 1000,
        axialFwhmMm: axSig * FWHM_PER_SIGMA * 1000,
        peak,
        halfLatRatio: envAt(latSig * FWHM_PER_SIGMA * 0.5, 0) / peak,
      };
    });
    return { kind: params.kind, focusMm: focusM * 1000, points };
  }

  if (params.kind === 'compounding_snr') {
    const nAngles = Math.max(1, Math.min(9, params.compoundAngles ?? 5));
    const nOut = Math.max(128, params.nSamples ?? 512);
    const runSnr = (angles: number) => {
      let sum = 0;
      let sum2 = 0;
      for (let i = 0; i < nOut; i++) {
        let acc = 0;
        for (let a = 0; a < angles; a++) {
          let re = 0;
          let im = 0;
          for (let m = 0; m < 18; m++) {
            const ph = rng() * 2 * Math.PI;
            const amp = 1 / Math.sqrt(18);
            re += amp * Math.cos(ph);
            im += amp * Math.sin(ph);
          }
          acc += Math.pow(Math.hypot(re, im), 1.35);
        }
        const e = Math.pow(acc / angles, 1 / 1.35);
        sum += e;
        sum2 += e * e;
      }
      const mean = sum / nOut;
      const std = Math.sqrt(Math.max(0, sum2 / nOut - mean * mean));
      return mean / Math.max(std, 1e-12);
    };
    const snrSingle = runSnr(1);
    const snrCompounded = runSnr(nAngles);
    return { kind: params.kind, nAngles, snrSingle, snrCompounded, snrGain: snrCompounded / snrSingle };
  }

  if (params.kind === 'cyst_contrast') {
    const cystDiameterCm = (params.cystRadiusMm ?? 5) * 0.2;
    const bgEta = 0.085;
    const cystEta = 0.0006;
    const nOut = Math.max(128, params.nSamples ?? 512);
    const sampleRegion = (eta: number) => {
      const vals: number[] = [];
      for (let i = 0; i < nOut; i++) {
        let re = 0;
        let im = 0;
        for (let m = 0; m < 20; m++) {
          const ph = rng() * 2 * Math.PI;
          const amp = eta / Math.sqrt(20);
          re += amp * Math.cos(ph);
          im += amp * Math.sin(ph);
        }
        vals.push(Math.hypot(re, im));
      }
      const mean = vals.reduce((a, b) => a + b, 0) / nOut;
      const std = Math.sqrt(vals.reduce((a, b) => a + (b - mean) ** 2, 0) / nOut);
      return { mean, std };
    };
    const bg = sampleRegion(bgEta);
    const cyst = sampleRegion(cystEta);
    const contrastDb = 20 * Math.log10(bg.mean / Math.max(cyst.mean, 1e-9));
    const cnr = Math.abs(bg.mean - cyst.mean) / Math.hypot(bg.std, cyst.std);
    const posteriorEnhancementDb = 2 * (alpha0 * Math.pow(f0, powerN) - 0.003 * Math.pow(f0, 2.0)) * cystDiameterCm;
    return { kind: params.kind, contrastDb, cnr, posteriorEnhancementDb, bgMean: bg.mean, cystMean: cyst.mean };
  }

  if (params.kind === 'attenuation_downshift') {
    const depthsCm = [0.5, 1.5, 2.5, 4.0, 6.0];
    const profile = depthsCm.map((zCm) => {
      const cumAlpha0Cm = alpha0 * zCm;
      const fcMHz = evalCenterFreqDownshiftMHz({ f0MHz: f0, bandwidthFrac: bw, cumAlpha0Cm });
      const attenDb = 2 * alpha0 * Math.pow(fcMHz, powerN) * zCm;
      return { depthCm: zCm, fcMHz, attenDb, amp: Math.pow(10, -attenDb / 20) };
    });
    return { kind: params.kind, f0MHz: f0, profile };
  }

  if (params.kind === 'fresnel_interface') {
    const res = evalFresnelSnellInterface({
      z1: params.z1 ?? 1.7222,
      z2: params.z2 ?? 6.1056,
      c1: params.c1 ?? 1580,
      c2: params.c2 ?? 3200,
      cosThetaI: params.cosThetaI ?? 1.0,
    });
    const echoRe = res.rp;
    const echoIm = 0;
    return {
      kind: params.kind,
      ...res,
      iqEnv: Math.hypot(echoRe, echoIm),
      phaseInverted: res.rp < 0,
    };
  }

  if (params.kind === 'critical_edge_shadow') {
    const cosAngles = [1.0, 0.7, 0.45, 0.30, 0.15, 0.05];
    const sweep = cosAngles.map((cosThetaI) => ({
      cosThetaI,
      ...evalFresnelSnellInterface({
        z1: params.z1 ?? 1.7222,
        z2: params.z2 ?? 1.6538,
        c1: params.c1 ?? 1540,
        c2: params.c2 ?? 1575,
        cosThetaI,
      }),
    }));
    // Also check soft-to-stiff bone/tendon critical grazing angle
    const criticalTest = evalFresnelSnellInterface({
      z1: 1.7222,
      z2: 1.8256,
      c1: 1450,
      c2: 1630,
      cosThetaI: 0.25,
    });
    return { kind: params.kind, sweep, criticalTest };
  }

  if (params.kind === 'pleural_alines') {
    const dpCm = params.pleuraDepthCm ?? 2.2;
    const rPleura = evalFresnelSnellInterface({ z1: 1.7222, z2: 0.00042, c1: 1580, c2: 343, cosThetaI: 1.0 }).rp;
    const rProbe = 0.42;
    const lines = [1, 2, 3, 4].map((k) => ({
      order: k,
      depthCm: k * dpCm,
      amp: k === 1
        ? Math.abs(rPleura) * Math.pow(10, -(2 * alpha0 * f0 * dpCm) / 20)
        : Math.pow(Math.abs(rPleura), k) * Math.pow(rProbe, k - 1) * Math.pow(10, -(2 * alpha0 * f0 * k * dpCm) / 20),
    }));
    const bounce2 = evalReverberationEcho({
      r1: rPleura,
      r2: rProbe,
      alphaDbCmMhz: alpha0,
      fcMHz: f0,
      roundTripCm: 2 * dpCm,
    });
    return { kind: params.kind, pleuraDepthCm: dpCm, lines, bounce2 };
  }

  // 'anisotropy'
  const anglesDeg = [0, 15, 30, 45, 60, 75, 90];
  const curve = anglesDeg.map((deg) => {
    const cosA = Math.cos((deg * Math.PI) / 180);
    const weight = 0.06 + 0.94 * Math.pow(Math.abs(cosA), gamma);
    return { angleDeg: deg, cosA, amp: weight, db: 20 * Math.log10(weight) };
  });
  return { kind: params.kind, gamma, curve };
}
