import * as THREE from 'three';
import type { TransducerProfile } from './core/contracts';
import type { LabelMap, PlaneFrame } from './labelmap';
import { TISSUE_TABLE_W } from './tissues';
import { TISSUE_TABLE_FLOATS, TISSUE_TABLE_ROWS, hashTissueTable } from './anatomy/tissueProperties';
import { TUBE_MAX_SEGMENTS, TUBE_TILE_CAPACITY, TUBE_TILE_GRID, TUBE_TILE_TEXELS_X } from './anatomy/localAcousticField';
import {
  TRANSDUCER_PROFILES,
  axialSigmaM,
  elevationSliceOffsetM,
  focalLateralSigmaM,
  profileFromProbeSpec,
  profileToProbeSpec,
  rayleighRangeM,
  scatterCellMm,
} from './ultrasound/transducers';
import { getCompoundingSchedule, type CompoundMode } from './ultrasound/beamforming';
import { arterialPulseStrain } from './ultrasound/artefacts';
import {
  PHYS_TABLE_FLOATS,
  PHYS_TABLE_ROWS,
  PHYS_TABLE_W,
  buildDefaultPhysicalMediumTable,
  hashPhysicalMediumTable,
} from './ultrasound/physicalMedium';

/**
 * Physically based B-mode ultrasound simulator v4.0.0 (context-aware microstructure + directional lamellae + SRI).
 *
 *  Stage 1 (on sliceChanged, 512x512 plane space):
 *    1a. SLICE          3 elevation slices (-dE, +dE, 0) with organic soft-tissue warp & inverse deformation -> id, lnZ, nerveCode, tendon, fib, model
 *    1b. SMOOTH_H / V   adaptive separable Gaussian (sigma=1.0 crisp / 1.30 rigid-laminar lnZ) -> smooth lnZ, nerve masks, air, bone
 *    1c. CONTEXT        16-dir x 6-ring ray-march + binary/normal refinement -> continuous dEdge_mm, smooth nEdge.xy, subcutis mask
 *    1d. TISSUE_FIELD   3-MRT: o0 (baseAmp, atten, gx_mm, gy_mm), o1 (interface params, lungAir), o2 (lamAmp, lamN.xy, cohWeight)
 *
 *  Stage 2 (per steered compounding angle, ending at 0 deg):
 *    2a. PLEURA         analytic pleural/tracheal first-crossing search gated by bone shadow
 *    2b. SCATTER        continuous 3D complex speckle + directional coherent lamella projection + vessel clutter/edge shadow + pleura/A-lines + coupling
 *    2c. BLOCK / PREFIX prefix sums of attenuation & delayed interface transmission loss
 *    2d. TRANSMIT       FP16-safe cumulative two-way attenuation with in-loop TGC, 3-band TGC & delayed ifLoss
 *    2e. SHADOW_BLUR    lateral transmit-beam feathering of attenuation envelope onto speckle & specular
 *    2f. LATERAL        anisotropic L2 speckle + L1 specular diffraction-limited lateral PSF
 *    2g. AXIAL          baseband frequency compounding (-0.18/+0.18 dph) + zero-phase Gaussian specular pulse
 *    2h. COMPOUND_ACCUM generalized power-mean (p=1.35) ping-pong compounding -> rtEnvRaw
 *    2i. SRI            structure-tensor edge-preserving directional speckle reduction -> rtEnv
 *    2j. LABEL          16-bit ID + tendon downsampled to LABEL_W x LABEL_H (after 0-deg angle)
 */
export interface ProbeSpec {
  kind: 'convex' | 'linear';
  freq: number;      // MHz
  radius: number;    // m (convex)
  thetaMax: number;  // half-FOV rad (convex)
  width: number;     // m (linear footprint)
  depth: number;     // m
  focus: number;     // m
}

export type { CompoundMode };
export type AcousticsMode = 'v4' | 'v5' | 'hybrid' | 'iq';

export function acousticsModeIndex(mode: AcousticsMode): number {
  if (mode === 'v4') return 0;
  if (mode === 'v5') return 1;
  if (mode === 'hybrid') return 2;
  return 3;
}

export function resolveAcousticsMode(search?: string): AcousticsMode {
  const rawSearch =
    search !== undefined
      ? search
      : (typeof window !== 'undefined' && typeof window.location?.search === 'string'
          ? window.location.search
          : '');
  if (!rawSearch) return 'iq';
  const val = new URLSearchParams(rawSearch).get('acoustics')?.trim().toLowerCase();
  if (val === 'v4' || val === 'v5' || val === 'hybrid' || val === 'iq') return val;
  return 'iq';
}

export function evalVesselAcousticModel(params: {
  isArtery: boolean;
  wallDistMm: number;
  cosWall: number;
  gradMagPerMm?: number;
  fluidPathCm?: number;
  freqMHz?: number;
  timeSec?: number;
}): {
  wallBand: number;
  wallSpec: number;
  echo: number;
  m: number;
  baseAmp: number;
  lamAmp: number;
  edgeShadowDb: number;
  posteriorEnhancementDb: number;
} {
  const {
    isArtery,
    wallDistMm,
    cosWall,
    gradMagPerMm = 1.0,
    fluidPathCm = 0.6,
    freqMHz = 10.0,
    timeSec = 0.0,
  } = params;
  const absCos = Math.min(1, Math.max(0, Math.abs(cosWall)));
  const wallSpec = Math.pow(absCos, 3.2);
  const rInnerMm = isArtery ? 0.16 : 0.10;
  const rOuterMm = isArtery ? 0.34 : 0.21;
  const hitIn = wallDistMm <= rInnerMm ? 1.0 : 0.0;
  const hitOut = wallDistMm <= rOuterMm ? 1.0 : 0.0;
  const ctxBand = Math.exp(-Math.pow(Math.max(wallDistMm - 0.14, 0.0) / (isArtery ? 0.22 : 0.14), 2.0));
  const wallBand = Math.min(1.0, Math.max(hitIn, 0.50 * hitOut, ctxBand * 0.62));

  const rouleaux = 0.45 + 0.55 * (0.5 + 0.5 * Math.sin(timeSec * (isArtery ? 6.0 : 2.5)));
  const lumenEcho = 0.0003 * (0.45 + 0.55 * rouleaux);
  const lumenM = 0.45 + 0.55 * rouleaux;
  const wallFiber = 0.86;
  const wallEcho = (isArtery ? 0.195 : 0.115) * (0.04 + 0.96 * wallSpec) * wallFiber;
  const echo = lumenEcho + (wallEcho - lumenEcho) * wallBand;
  const m = lumenM + (1.02 + 0.28 * wallFiber - lumenM) * wallBand;
  const lamAmp = (isArtery ? 0.26 : 0.17) * wallBand * (0.03 + 0.97 * wallSpec) * wallFiber;

  let edgeShadowDb = 0;
  if (absCos < 0.35) {
    const edgeShadow = Math.pow(Math.min(1, Math.max(0, 1.0 - absCos / 0.35)), 1.65) * Math.min(gradMagPerMm * 2.8, 1.0);
    edgeShadowDb = Math.min(28.0, 6.5 * edgeShadow);
  }
  const idealEnh = 2 * Math.max(0.5, freqMHz) * (0.62 - 0.05) * Math.max(0, fluidPathCm);
  const v5CapDb = 3.0 + Math.min(idealEnh, 9.5);
  const posteriorEnhancementDb = Math.min(idealEnh, v5CapDb);

  return {
    wallBand,
    wallSpec,
    echo,
    m,
    baseAmp: echo * m,
    lamAmp,
    edgeShadowDb,
    posteriorEnhancementDb,
  };
}

export function evalFasciaAcousticModel(params: {
  wallDistMm: number;
  cosIncidence: number;
  strataPhase?: number;
  f1?: number;
  f2?: number;
}): {
  cosF: number;
  specFace: number;
  faceRim: number;
  m: number;
  lamAmp: number;
  cohW: number;
} {
  const cosF = Math.min(1, Math.max(0, Math.abs(params.cosIncidence)));
  const specFace = Math.pow(cosF, 2.2);
  const f1 = params.f1 ?? 0.5;
  const f2 = params.f2 ?? 0.5;
  const lamStrata = 0.5 + 0.5 * Math.cos(params.strataPhase ?? 0.0);
  const faceRim = Math.exp(-Math.pow(Math.max(params.wallDistMm - 0.16, 0.0) / 0.28, 2.0));
  const bulk = (0.38 + 0.28 * f1 + 0.16 * f2) * (0.40 + 0.60 * lamStrata);
  const interfaceBoost = faceRim * (0.40 + 1.05 * specFace) * (0.72 + 0.28 * f1);
  const m = bulk * (0.38 + 0.62 * cosF) + interfaceBoost;
  const lamAmp = (0.13 + 0.20 * faceRim) * (0.10 + 0.90 * specFace) * (0.68 + 0.32 * f1);
  const cohW = 0.76 + (0.94 - 0.76) * faceRim;
  return { cosF, specFace, faceRim, m, lamAmp, cohW };
}

export function evalMuscleAcousticModel(params: {
  beamDir: readonly [number, number, number];
  fibreDir: readonly [number, number, number];
  transWeight?: number;
  septaWeight?: number;
}): {
  cosFibBeam: number;
  sinFibBeam: number;
  fibPerpPow: number;
  m: number;
  lamAmp: number;
} {
  const bLen = Math.hypot(...params.beamDir) || 1;
  const fLen = Math.hypot(...params.fibreDir) || 1;
  const dot =
    (params.beamDir[0] * params.fibreDir[0] +
      params.beamDir[1] * params.fibreDir[1] +
      params.beamDir[2] * params.fibreDir[2]) /
    (bLen * fLen);
  const cosFibBeam = Math.min(1, Math.max(0, Math.abs(dot)));
  const sinFibBeam = Math.sqrt(Math.max(1.0 - cosFibBeam * cosFibBeam, 0.0));
  const fibPerpPow = Math.pow(sinFibBeam, 2.1);
  const sept = params.septaWeight ?? 0.6;
  const transW = Math.min(1, Math.max(0, params.transWeight ?? 0.0));
  const an = 0.34 + (1.42 - 0.34) * fibPerpPow;
  const m = 0.30 + (0.95 * sept + 0.65 * sept) * an;
  const lamBase = transW > 0.5 ? 0.20 * sept : 0.19 * sept;
  const lamAmp = lamBase * (0.24 + 0.76 * fibPerpPow);
  return { cosFibBeam, sinFibBeam, fibPerpPow, m, lamAmp };
}

export const PROBES: Record<string, ProbeSpec> = {
  convex: profileToProbeSpec(TRANSDUCER_PROFILES.convex),
  linear: profileToProbeSpec(TRANSDUCER_PROFILES.linear),
  hockey: profileToProbeSpec(TRANSDUCER_PROFILES.hockey),
};

export const NL = 448;   // beam lines
export const NS = 1024;  // axial samples
export const LABEL_W = 160;
export const LABEL_H = 192;
const NB = 128;          // attenuation blocks (NS / 8)
const SLICE_SIZE = 512;

export const ID_TISSUE_GLSL = /* glsl */ `
int decodeIdInt(float enc){
  return clamp(enc < -0.25 ? int(floor(2048.0 - enc + 0.5)) : int(max(0.0, floor(enc + 0.5))), 0, 4095);
}
float decodeIdFloat(float enc){
  return float(decodeIdInt(enc));
}
bool hasId(float enc){
  return abs(enc) > 0.5;
}
bool sameId(float a, float b){
  return abs(a - b) < 0.5;
}
`;

const COMMON = /* glsl */ `
precision highp float; precision highp int; precision highp sampler2D;
${ID_TISSUE_GLSL}
uniform vec3 uO, uL, uD;
uniform float uConvex, uR0, uTheta, uWidth, uDepth, uFreq, uSteer;
uniform float uDeformOn, uDeformIndent, uDeformRadius, uVeinCompress, uArteryPulse, uRespPhase, uRespExcursionM;
uniform vec3 uDeformOrigin, uDeformDir;
uniform float uCouplingLeft, uCouplingRight, uCouplingQuality;
uniform float uAcousticsV5;
uniform float uAcousticsMode;
uniform float uBandwidthFrac;
uniform sampler2D tPhys;
vec4 tphys(float rawId, int row){
  int id = clamp(decodeIdInt(rawId), 0, 4095);
  return texelFetch(tPhys, ivec2(id & 1023, row * 4 + (id >> 10)), 0);
}
vec3 beamElev(){ return normalize(cross(uL, uD) + vec3(1e-6)); }
float sq(float x){ return x * x; }
float evalDownshiftFc(float f0, float bwFrac, float cumAlpha0Cm){
  float bw = clamp(bwFrac, 0.15, 1.2);
  float sigmaB = (bw * f0) / 2.354820045;
  float shift = 2.0 * sq(sigmaB) * max(cumAlpha0Cm, 0.0) * 0.115129255;
  return max(0.55 * f0, f0 - shift);
}
float evalFatAberrSigmaM(float fatPathCm, float fcMHz){
  if (fatPathCm <= 1e-4) return 0.0;
  return 0.00018 * sqrt(max(fatPathCm, 0.0)) * (fcMHz / 10.0);
}
float evalReverbEcho(float r1, float r2, float alphaDbCmMhz, float fcMHz, float roundTripCm){
  float att = max(alphaDbCmMhz, 0.0) * max(fcMHz, 0.5) * max(roundTripCm, 0.0);
  return clamp(abs(r1), 0.0, 1.0) * clamp(abs(r2), 0.0, 1.0) * pow(10.0, -min(att, 80.0) / 20.0);
}
// Returns vec4(rpSigned, tp, sinThetaT, criticalShadowDb)
vec4 evalFresnelSnell(float z1, float z2, float c1, float c2, float cosThetaI){
  float cosI = clamp(abs(cosThetaI), 0.0, 1.0);
  float sinI = sqrt(max(1.0 - sq(cosI), 0.0));
  float sinT = (max(c2, 1.0) / max(c1, 1.0)) * sinI;
  bool tir = sinT >= 1.0;
  float rp = 1.0;
  float tp = 0.0;
  if (!tir){
    float cosT = sqrt(max(1.0 - sq(sinT), 0.0));
    float num = max(z2, 1e-5) * cosI - max(z1, 1e-5) * cosT;
    float den = max(max(z2, 1e-5) * cosI + max(z1, 1e-5) * cosT, 1e-5);
    rp = num / den;
    tp = (2.0 * max(z2, 1e-5) * cosI) / den;
  }
  float critDb = 0.0;
  if (sinT >= 0.92){
    float ramp = clamp((sinT - 0.92) / 0.08, 0.0, 1.0);
    critDb = tir ? 10.5 : (6.5 * pow(max(ramp, 0.0), 1.5));
  }
  return vec4(rp, tp, sinT, critDb);
}
float modelRespWeight(float md){
  if (abs(md - 10.0) < 0.5) return 1.0;
  if (abs(md - 15.0) < 0.5) return 0.95;
  if (abs(md - 16.0) < 0.5) return 0.92;
  if (abs(md - 17.0) < 0.5) return 0.76;
  if (abs(md - 18.0) < 0.5) return 0.55;
  if (abs(md - 21.0) < 0.5) return 0.35;
  return 0.0;
}
float deformShiftAt(vec3 pw){
  if (uDeformOn < 0.5 || uDeformIndent <= 1e-6) return 0.0;
  vec3 dAxis = normalize(uDeformDir + vec3(1e-7));
  vec3 rel = pw - uDeformOrigin;
  float sAlong = dot(rel, dAxis);
  vec3 rPerp = rel - sAlong * dAxis;
  float rP = max(uDeformRadius, 0.015);
  float lD = max(rP * 1.4, 7.2 * uDeformIndent);
  float q2 = dot(rPerp, rPerp) / (rP * rP) + (sAlong * sAlong) / (lD * lD);
  if (q2 >= 1.0) return 0.0;
  float q = sqrt(q2);
  float omq = 1.0 - q;
  float w = omq * omq * omq * omq * (4.0 * q + 1.0) * exp(-0.5 * q2);
  return uDeformIndent * w;
}
vec3 inverseDeformWorld(vec3 pw){
  if (uDeformOn < 0.5 || uDeformIndent <= 1e-6) return pw;
  vec3 dAxis = normalize(uDeformDir + vec3(1e-7));
  vec3 rel = pw - uDeformOrigin;
  float sAlong = dot(rel, dAxis);
  vec3 rPerp = rel - sAlong * dAxis;
  float rP = max(uDeformRadius, 0.015);
  float lD = max(rP * 1.4, 7.2 * uDeformIndent);
  float q2 = dot(rPerp, rPerp) / (rP * rP) + (sAlong * sAlong) / (lD * lD);
  if (q2 >= 1.0) return pw;
  float q = sqrt(q2);
  float omq = 1.0 - q;
  float w = omq * omq * omq * omq * (4.0 * q + 1.0) * exp(-0.5 * q2);
  return pw - w * (uDeformIndent * dAxis + (0.16 * uDeformIndent / rP) * rPerp);
}
float couplingWeightAt(float s){
  float cL = clamp(uCouplingLeft, 0.0, 1.0);
  float cR = clamp(uCouplingRight, 0.0, 1.0);
  float q = clamp(uCouplingQuality, 0.0, 1.0);
  float sL = 0.5 * (1.0 - cL);
  float sR = 1.0 - 0.5 * (1.0 - cR);
  float wL = (cL >= 0.999) ? 1.0 : smoothstep(sL - 0.03, sL + 0.03, s);
  float wR = (cR >= 0.999) ? 1.0 : (1.0 - smoothstep(sR - 0.03, sR + 0.03, s));
  return clamp(wL * wR * q, 0.0, 1.0);
}
float rayMaxDepth(){
  if (uConvex > 0.5){
    return sqrt(max(sq(uR0 + uDepth) - sq(uR0 * sin(uSteer)), 1e-8)) - uR0 * cos(uSteer);
  }
  return uDepth / max(cos(uSteer), 0.5);
}
vec2 planeFromBeam(float s, float r){
  if (uConvex > 0.5){
    float th0 = (s - 0.5) * 2.0 * uTheta;
    float psi = th0 + uSteer;
    return vec2(uR0 * sin(th0) + r * sin(psi), uR0 * cos(th0) - uR0 + r * cos(psi));
  }
  return vec2((s - 0.5) * uWidth + r * sin(uSteer), r * cos(uSteer));
}
vec2 planeFromBeam0(float s, float r){
  if (uConvex > 0.5){
    float th = (s - 0.5) * 2.0 * uTheta;
    return vec2((uR0 + r) * sin(th), (uR0 + r) * cos(th) - uR0);
  }
  return vec2((s - 0.5) * uWidth, r);
}
vec2 beamDir2(float s){
  if (uConvex > 0.5){
    float psi = (s - 0.5) * 2.0 * uTheta + uSteer;
    return vec2(sin(psi), cos(psi));
  }
  return vec2(sin(uSteer), cos(uSteer));
}
vec3 beamFromPlaneSteered(vec2 uv, float steer){
  float sA, tA, rA, rMaxA;
  if (uConvex > 0.5){
    float rho = length(vec2(uv.x, uv.y + uR0));
    float th = atan(uv.x, uv.y + uR0);
    float psi = th + asin(clamp((uR0 / max(rho, 1e-5)) * sin(steer), -0.999, 0.999));
    float th0 = psi - steer;
    rA = sqrt(max(rho * rho - sq(uR0 * sin(steer)), 0.0)) - uR0 * cos(steer);
    rMaxA = sqrt(max(sq(uR0 + uDepth) - sq(uR0 * sin(steer)), 1e-8)) - uR0 * cos(steer);
    sA = th0 / (2.0 * uTheta) + 0.5;
    tA = rA / max(rMaxA, 1e-5);
  } else {
    float u0 = uv.x - uv.y * tan(steer);
    rA = uv.y / max(cos(steer), 0.5);
    rMaxA = uDepth / max(cos(steer), 0.5);
    sA = u0 / uWidth + 0.5;
    tA = rA / max(rMaxA, 1e-5);
  }
  float inside = (sA >= 0.0 && sA <= 1.0 && tA >= 0.0 && tA <= 1.0) ? 1.0 : 0.0;
  float feather = (abs(steer) < 1e-4) ? inside : (smoothstep(0.0, 0.035, sA) * smoothstep(0.0, 0.035, 1.0 - sA) * inside);
  return vec3(sA, tA, feather);
}
`;

const QUAD_VS = /* glsl */ `
precision highp float;
in vec3 position; out vec2 vUv;
void main(){ vUv = position.xy * 0.5 + 0.5; gl_Position = vec4(position.xy, 0.0, 1.0); }`;

export const HASH_GLSL = /* glsl */ `
uvec3 pcg3d(uvec3 v){
  v = v * 1664525u + 1013904223u;
  v.x += v.y * v.z; v.y += v.z * v.x; v.z += v.x * v.y;
  v ^= v >> 16u;
  v.x += v.y * v.z; v.y += v.z * v.x; v.z += v.x * v.y;
  return v;
}
vec3 hash3(vec3 p){ ivec3 i = ivec3(floor(p)) + ivec3(1 << 20); return vec3(pcg3d(uvec3(i))) * (1.0 / 4294967295.0); }
`;

export const NOISE_GLSL = HASH_GLSL + /* glsl */ `
// Continuous 3D complex white noise: trilinear corner blend with RMS variance normalization and steer phase decorrelation
vec2 cnoise3(vec3 p, float steer){
  vec3 i = floor(p); vec3 f = fract(p);
  vec3 w1 = f; vec3 w0 = 1.0 - f;
  vec2 acc = vec2(0.0);
  ivec3 ic = ivec3(i) + ivec3(1 << 20);
  for (int z = 0; z <= 1; z++) for (int y = 0; y <= 1; y++) for (int x = 0; x <= 1; x++){
    vec3 rnd = vec3(pcg3d(uvec3(ic + ivec3(x, y, z)))) * (1.0 / 4294967295.0);
    vec2 c = rnd.xy * 2.0 - 1.0;
    float ang = (rnd.z - 0.5) * 54.0 * steer;
    float ca = cos(ang), sa = sin(ang);
    vec2 cs = vec2(c.x * ca - c.y * sa, c.x * sa + c.y * ca);
    float wt = (x == 0 ? w0.x : w1.x) * (y == 0 ? w0.y : w1.y) * (z == 0 ? w0.z : w1.z);
    acc += cs * wt;
  }
  float norm = sqrt(max((w0.x * w0.x + w1.x * w1.x) * (w0.y * w0.y + w1.y * w1.y) * (w0.z * w0.z + w1.z * w1.z), 1e-4));
  return acc * (1.7320508 / norm);
}
vec3 worleyGrad(vec3 q, out vec3 grad){
  vec3 c = floor(q); vec3 fr = q - c;
  float f1 = 9.0, f2 = 9.0;
  vec3 c1 = vec3(0.0), c2 = vec3(0.0), d1v = vec3(0.0), d2v = vec3(1.0, 0.0, 0.0);
  ivec3 ic = ivec3(c) + ivec3(1 << 20);
  for (int z = -1; z <= 1; z++) for (int y = -1; y <= 1; y++) for (int x = -1; x <= 1; x++){
    vec3 o = vec3(float(x), float(y), float(z));
    vec3 rnd = vec3(pcg3d(uvec3(ic + ivec3(x, y, z)))) * (1.0 / 4294967295.0);
    vec3 d = o + rnd - fr;
    float dd = dot(d, d);
    if (dd < f1){ f2 = f1; c2 = c1; d2v = d1v; f1 = dd; c1 = c + o; d1v = d; }
    else if (dd < f2){ f2 = dd; c2 = c + o; d2v = d; }
  }
  grad = normalize(d2v - d1v + vec3(1e-5));
  vec3 hw = hash3(c1 + c2 * 1.618 + 0.5 * (c1 * c2));
  return vec3(sqrt(f1), sqrt(f2), hw.x);
}
vec3 worley(vec3 q){
  vec3 unusedG;
  return worleyGrad(q, unusedG);
}
float worleyGap(vec3 q){
  vec3 w = worley(q);
  return w.y - w.x;
}
mat3 fibreFrame(vec3 f){
  // Continuous Duff (2017) / Frisvad orthonormal basis (eliminates abs(f.y) < 0.85 jump)
  vec3 n = normalize(f + vec3(0.0, 0.0, 1e-6));
  float s = n.z >= 0.0 ? 1.0 : -1.0;
  float a = -1.0 / (s + n.z);
  float b = n.x * n.y * a;
  vec3 t1 = vec3(1.0 + s * n.x * n.x * a, s * b, -s * n.x);
  vec3 t2 = vec3(b, s + n.y * n.y * a, -n.y);
  return mat3(t1, t2, n);
}
float vnoise3s(vec3 p){
  vec3 i = floor(p), u = fract(p); u = u * u * (3.0 - 2.0 * u);
  float a = hash3(i).x, b = hash3(i + vec3(1,0,0)).x, c = hash3(i + vec3(0,1,0)).x, d = hash3(i + vec3(1,1,0)).x;
  float e = hash3(i + vec3(0,0,1)).x, g = hash3(i + vec3(1,0,1)).x, h = hash3(i + vec3(0,1,1)).x, k = hash3(i + vec3(1,1,1)).x;
  return mix(mix(mix(a, b, u.x), mix(c, d, u.x), u.y), mix(mix(e, g, u.x), mix(h, k, u.x), u.y), u.z);
}
vec3 vnoise3v(vec3 p){
  vec3 i = floor(p), u = fract(p); u = u * u * (3.0 - 2.0 * u);
  vec3 a = hash3(i), b = hash3(i + vec3(1,0,0)), c = hash3(i + vec3(0,1,0)), d = hash3(i + vec3(1,1,0));
  vec3 e = hash3(i + vec3(0,0,1)), g = hash3(i + vec3(1,0,1)), h = hash3(i + vec3(0,1,1)), k = hash3(i + vec3(1,1,1));
  return mix(mix(mix(a, b, u.x), mix(c, d, u.x), u.y), mix(mix(e, g, u.x), mix(h, k, u.x), u.y), u.z);
}
vec3 warp3(vec3 pmm){
  vec3 w1 = vnoise3v(pmm * 0.24) - 0.5;
  vec3 w2 = vnoise3v(pmm * 0.58 + 13.7) - 0.5;
  return pmm + w1 * 2.35 + w2 * 0.82;
}
float septumW(vec3 pw, mat3 F, float cell, float elong, float w){
  vec3 q = vec3(dot(pw, F[0]), dot(pw, F[1]), dot(pw, F[2]) / max(elong, 1.0)) / cell;
  return 1.0 - smoothstep(0.0, w, worleyGap(q));
}
float septumRW(vec3 pw, mat3 F, float cell, float elong, float w, float keep, out vec3 gradW){
  vec3 q = vec3(dot(pw, F[0]), dot(pw, F[1]), dot(pw, F[2]) / max(elong, 1.0)) / cell;
  vec3 gwLocal;
  vec3 w2 = worleyGrad(q, gwLocal);
  gradW = normalize(gwLocal.x * F[0] + gwLocal.y * F[1] + (gwLocal.z / max(elong, 1.0)) * F[2] + vec3(1e-6));
  float s = 1.0 - smoothstep(0.0, w, w2.y - w2.x);
  float k = smoothstep(1.0 - keep, 1.0 - keep + 0.18, w2.z);
  float brk = smoothstep(0.24, 0.78, vnoise3s(pw * 0.48 + 5.7));
  return s * k * brk * (0.45 + 0.55 * fract(w2.z * 7.31));
}
float septum(vec3 pmm, vec3 f, float cell, float elong, float w){
  return septumW(warp3(pmm), fibreFrame(f), cell, elong, w);
}
`;

const RESOLVE_GLSL = /* glsl */ `
uniform sampler2D tA0, tA1, tB0, tB1, tC0, tD0, tTissue;
uniform sampler2D tTubeSegs, tTubeTiles;
uniform float uTubeSegCount;
uniform vec4 uLM; // uMin, uMax, vMin, vMax
uniform float uInjOn, uNeedleOn;
uniform vec2 uInjC, uInjR, uNeedleA, uNeedleB;
vec4 trow(float rawId, int row){
  int id = decodeIdInt(rawId);
  return texelFetch(tTissue, ivec2(id & 1023, row * 4 + (id >> 10)), 0);
}
struct Hit { float id; float tendon; vec3 fib; float rank; };
float boneAt(vec2 ta, vec2 tb){
  vec4 c = texture(tC0, ta), d = texture(tD0, tb);
  bool bc = c.y > 0.5, bd = d.y > 0.5;
  if (bc && bd && sameId(c.x, d.x)) return c.x;
  if (bc && (c.y - 1.0) < 0.096) return c.x;
  if (bd && (d.y - 1.0) < 0.096) return d.x;
  return 0.0;
}
int tubeDecodeLow(float p){ return int(floor(p + 0.5)) & 1023; }
int tubeDecodeHigh(float p){ return int(floor(p + 0.5)) >> 10; }
vec3 applyTubeDeformW(vec3 wp, float respMask){
  if (abs(uRespExcursionM) > 1e-6 && respMask > 0.0){
    float respShiftY = (uRespExcursionM < 0.0 ? uRespExcursionM : -uRespExcursionM) * respMask;
    wp.y += respShiftY;
  }
  if (uDeformOn < 0.5 || uDeformIndent <= 1e-6) return wp;
  vec3 dAxis = normalize(uDeformDir + vec3(1e-7));
  vec3 rel = wp - uDeformOrigin;
  float sAlong = dot(rel, dAxis);
  vec3 rPerp = rel - sAlong * dAxis;
  float rP = max(uDeformRadius, 0.015);
  float lD = max(rP * 1.4, 7.2 * uDeformIndent);
  float q2 = dot(rPerp, rPerp) / (rP * rP) + (sAlong * sAlong) / (lD * lD);
  if (q2 >= 1.0) return wp;
  float q = sqrt(q2);
  float omq = 1.0 - q;
  float w = omq * omq * omq * omq * (4.0 * q + 1.0) * exp(-0.5 * q2);
  return wp + w * (uDeformIndent * dAxis + (0.16 * uDeformIndent / rP) * rPerp);
}
Hit evalAnalyticTubeAt(vec2 uv, Hit baseHit){
  if (uTubeSegCount < 0.5) return baseHit;
  vec2 span = max(uLM.yw - uLM.xz, vec2(1e-5));
  vec2 nUv = (uv - uLM.xz) / span;
  if (nUv.x < 0.0 || nUv.x > 1.0 || nUv.y < 0.0 || nUv.y > 1.0) return baseHit;
  ivec2 tileCoord = clamp(ivec2(floor(nUv * float(${TUBE_TILE_GRID}))), ivec2(0), ivec2(${TUBE_TILE_GRID - 1}));
  int baseTexX = tileCoord.x * ${TUBE_TILE_TEXELS_X};
  vec4 packed0 = texelFetch(tTubeTiles, ivec2(baseTexX, tileCoord.y), 0);
  int slots[${TUBE_TILE_CAPACITY}];
  slots[0] = tubeDecodeLow(packed0.x);  slots[1] = tubeDecodeHigh(packed0.x);
  slots[2] = tubeDecodeLow(packed0.y);  slots[3] = tubeDecodeHigh(packed0.y);
  slots[4] = tubeDecodeLow(packed0.z);  slots[5] = tubeDecodeHigh(packed0.z);
  slots[6] = tubeDecodeLow(packed0.w);  slots[7] = tubeDecodeHigh(packed0.w);
  int slotCount = 8;
  if (slots[7] > 0){
    vec4 packed1 = texelFetch(tTubeTiles, ivec2(baseTexX + 1, tileCoord.y), 0);
    slots[8]  = tubeDecodeLow(packed1.x); slots[9]  = tubeDecodeHigh(packed1.x);
    slots[10] = tubeDecodeLow(packed1.y); slots[11] = tubeDecodeHigh(packed1.y);
    slots[12] = tubeDecodeLow(packed1.z); slots[13] = tubeDecodeHigh(packed1.z);
    slots[14] = tubeDecodeLow(packed1.w); slots[15] = tubeDecodeHigh(packed1.w);
    slotCount = ${TUBE_TILE_CAPACITY};
  }
  vec3 p = uO + uv.x * uL + uv.y * uD;
  bool hasBase = hasId(baseHit.id);
  float bestPrio = hasBase ? baseHit.rank : -1.0;
  float bestQ = 2.0;
  bool bestFromTube = false;
  Hit outHit = baseHit;
  for (int k = 0; k < ${TUBE_TILE_CAPACITY}; k++){
    if (k >= slotCount) break;
    int sPlus = slots[k];
    if (sPlus <= 0) break;
    int segIdx = sPlus - 1;
    vec4 r0 = texelFetch(tTubeSegs, ivec2(segIdx, 0), 0);
    vec4 r1 = texelFetch(tTubeSegs, ivec2(segIdx, 1), 0);
    vec4 r2 = texelFetch(tTubeSegs, ivec2(segIdx, 2), 0);
    vec4 r3 = texelFetch(tTubeSegs, ivec2(segIdx, 3), 0);
    float respW = modelRespWeight(trow(r3.x, 0).y);
    vec3 p0 = applyTubeDeformW(r0.xyz, respW);
    vec3 p1 = applyTubeDeformW(r1.xyz, respW);
    vec3 ab = p1 - p0;
    float ab2 = max(dot(ab, ab), 1e-10);
    float t = clamp(dot(p - p0, ab) / ab2, 0.0, 1.0);
    vec3 dVec = p - (p0 + ab * t);
    vec3 tan = normalize(ab + vec3(1e-7));
    vec3 n1 = normalize(r2.xyz - dot(r2.xyz, tan) * tan + vec3(1e-7));
    vec3 n2 = normalize(cross(tan, n1) + vec3(1e-7));
    float rMaj = max(2e-5, mix(r0.w, r1.w, t));
    float rMin = max(2e-5, rMaj * clamp(mix(r2.w, r3.y, t), 0.1, 1.0));
    float vk = r3.z;
    if (abs(vk - 1.0) < 0.5 && abs(uArteryPulse) > 1e-4){
      float sc = max(0.7, 1.0 + uArteryPulse);
      rMaj *= sc; rMin *= sc;
    } else if (uDeformOn > 0.5 && abs(vk - 2.0) < 0.5){
      rMin *= max(0.10, 1.0 - clamp(uVeinCompress, 0.0, 0.90));
    }
    float lx = dot(dVec, n1);
    float ly = dot(dVec, n2);
    float lz = dot(dVec, tan);
    float q = sqrt((lx * lx) / (rMaj * rMaj) + (ly * ly) / (rMin * rMin) + (lz * lz) / (rMin * rMin));
    if (q <= 1.0){
      float prio = r3.w;
      bool wins = prio > bestPrio + 0.01
        || (bestFromTube && abs(prio - bestPrio) <= 0.01 && q < bestQ)
        || (!bestFromTube && hasBase && abs(prio - bestPrio) <= 0.01 && sameId(r3.x, baseHit.id));
      if (wins){
        bestPrio = prio;
        bestQ = q;
        bestFromTube = true;
        outHit.id = r3.x;
        outHit.tendon = 0.0;
        outHit.fib = tan;
        outHit.rank = prio;
      }
    }
  }
  return outHit;
}
Hit resolve(vec2 uv){
  Hit h; h.id = 0.0; h.tendon = 0.0; h.fib = vec3(0.0, 1.0, 0.0); h.rank = -1.0;
  float tx = (uv.x - uLM.x) / (uLM.y - uLM.x);
  float ty = (uv.y - uLM.z) / (uLM.w - uLM.z);
  if (tx < 0.0 || tx > 1.0 || ty < 0.0 || ty > 1.0) return h;
  vec2 ta = vec2(1.0 - tx, ty), tb = vec2(tx, ty);
  float bone = boneAt(ta, tb);
  if (hasId(bone)){ h.id = bone; h.rank = 8.0; return h; }
  vec4 a = texture(tA0, ta), b = texture(tB0, tb);
  bool ba = a.y > 0.5, bb = b.y > 0.5;
  bool same = ba && bb && sameId(a.x, b.x);
  bool va = ba && (same || (a.y - 1.0) < 0.096);
  bool vb = bb && (same || (b.y - 1.0) < 0.096);
  if (va && vb){
    if (same){
      h.id = a.x; h.tendon = 0.5 * (a.z + b.z); h.rank = max(a.w, b.w);
      vec3 fa = texture(tA1, ta).xyz, fb = texture(tB1, tb).xyz;
      h.fib = normalize(fa + (dot(fa, fb) < 0.0 ? -fb : fb) + 1e-5);
    } else if (a.w >= b.w){ h.id = a.x; h.tendon = a.z; h.fib = texture(tA1, ta).xyz; h.rank = a.w; }
    else { h.id = b.x; h.tendon = b.z; h.fib = texture(tB1, tb).xyz; h.rank = b.w; }
  } else if (va){ h.id = a.x; h.tendon = a.z; h.fib = texture(tA1, ta).xyz; h.rank = a.w; }
  else if (vb){ h.id = b.x; h.tendon = b.z; h.fib = texture(tB1, tb).xyz; h.rank = b.w; }
  return evalAnalyticTubeAt(uv, h);
}
float nerveCode(float md){
  if (abs(md - 3.0) < 0.5) return 2.0;   // peripheral nerve / trunk / cord
  if (abs(md - 13.0) < 0.5) return 1.0;  // C5-C7 root / phrenic
  return 0.0;
}
`;

const SLICE_FS = COMMON + NOISE_GLSL + RESOLVE_GLSL + /* glsl */ `
in vec2 vUv;
layout(location = 0) out vec4 o0; // id, lnZ, nerveCode, tendon
layout(location = 1) out vec4 o1; // fib.xyz, model
bool isOrganicSoft(float md){
  return md == 0.0 || md == 1.0 || md == 9.0 || md == 12.0;
}
void main(){
  vec2 uv = vec2(mix(uLM.x, uLM.y, vUv.x), mix(uLM.z, uLM.w, vUv.y));
  Hit h = resolve(uv);
  float md = trow(h.id, 0).y;
  if (uDeformOn > 0.5 && uVeinCompress > 0.01 && md == 4.0 && abs(trow(h.id, 4).y - 2.0) < 0.5){
    vec2 dOff = vec2(0.0, 0.0038 * clamp(uVeinCompress, 0.0, 0.95));
    Hit hUp = resolve(uv - dOff);
    Hit hDn = resolve(uv + dOff);
    if (!sameId(hUp.id, h.id)){
      h = hUp;
      md = trow(h.id, 0).y;
    } else if (!sameId(hDn.id, h.id)){
      h = hDn;
      md = trow(h.id, 0).y;
    }
  }
  if (abs(uArteryPulse) > 0.004){
    float drPulse = 0.00055 * clamp(abs(uArteryPulse) / 0.06, 0.0, 1.5);
    if (uArteryPulse > 0.004 && md != 4.0 && md != 5.0){
      vec2 offs[4] = vec2[4](vec2(drPulse, 0.0), vec2(-drPulse, 0.0), vec2(0.0, drPulse), vec2(0.0, -drPulse));
      for (int k = 0; k < 4; k++){
        Hit hn = resolve(uv + offs[k]);
        if (abs(trow(hn.id, 0).y - 4.0) < 0.5 && abs(trow(hn.id, 4).y - 1.0) < 0.5){
          h = hn; md = 4.0; break;
        }
      }
    } else if (uArteryPulse < -0.004 && md == 4.0 && abs(trow(h.id, 4).y - 1.0) < 0.5){
      vec2 offs[4] = vec2[4](vec2(drPulse, 0.0), vec2(-drPulse, 0.0), vec2(0.0, drPulse), vec2(0.0, -drPulse));
      for (int k = 0; k < 4; k++){
        Hit hn = resolve(uv + offs[k]);
        float mdn = trow(hn.id, 0).y;
        if (abs(mdn - 4.0) > 0.5){
          h = hn; md = mdn; break;
        }
      }
    }
  }
  if (isOrganicSoft(md)){
    vec3 pmm = (uO + uv.x * uL + uv.y * uD) * 1000.0;
    vec2 off = vec2(vnoise3s(pmm * 0.14 + 3.1) - 0.5, vnoise3s(pmm * 0.14 + 19.7) - 0.5) * 0.00068;
    Hit hw = resolve(uv + off);
    float mdw = trow(hw.id, 0).y;
    if (isOrganicSoft(mdw)){
      h = hw;
      md = mdw;
    }
  }
  float z = trow(h.id, 1).y;
  if (md == 1.0) z = mix(z, 1.94, smoothstep(0.35, 0.7, h.tendon));
  float nCode = nerveCode(md);
  if (uInjOn > 0.5){
    vec2 q = (uv - uInjC) / max(uInjR, vec2(1e-4));
    if (dot(q, q) < 1.0){ z = 1.48; nCode = 0.0; md = 8.0; }
  }
  o0 = vec4(h.id, log(max(z, 0.01)), nCode, h.tendon);
  o1 = vec4(h.fib, md);
}`;

const SMOOTH_H_FS = /* glsl */ `
precision highp float; precision highp int; precision highp sampler2D;
${ID_TISSUE_GLSL}
uniform sampler2D tElevA0, tElevA1, tElevB0, tElevB1, tCenter0, tCenter1, tTissue;
uniform float uElevMix;
in vec2 vUv;
layout(location = 0) out vec4 o0; // lnZ_h, anyNerve_h, peripNerve_h, air_h
layout(location = 1) out vec4 o1; // elev_echo, elev_atten, bone_h, elev_diff
vec4 trow(float rawId, int row){
  int id = decodeIdInt(rawId);
  return texelFetch(tTissue, ivec2(id & 1023, row * 4 + (id >> 10)), 0);
}
bool isRigidLaminar(float md){
  return abs(md - 2.0) < 0.5 || abs(md - 4.0) < 0.5 || abs(md - 5.0) < 0.5
      || abs(md - 14.0) < 0.5
      || (md >= 14.5 && md <= 22.5 && abs(md - 20.0) > 0.5);
}
bool isThinNerve(float md){
  return abs(md - 3.0) < 0.5 || abs(md - 13.0) < 0.5;
}
void sampleAcoustic(vec4 s0, vec4 s1, out float echo, out float atten){
  vec4 t0 = trow(s0.x, 0), t1 = trow(s0.x, 1);
  echo = t0.x; atten = t1.x;
  float md = s1.w;
  if (abs(md - 8.0) < 0.5){ echo = 0.001; atten = 0.05; return; }
  if (abs(t0.y - 1.0) < 0.5){
    float tw = smoothstep(0.35, 0.7, s0.w);
    echo = mix(echo, 0.28, tw);
    atten = mix(atten, 1.45, tw);
  }
}
void main(){
  int px = int(gl_FragCoord.x), py = int(gl_FragCoord.y);
  // Crisp sigma=1.0 (5-tap embedded in 7-tap) vs smooth sigma=1.30 (7-tap) for rigid/laminar lnZ
  float wCrisp[7] = float[7](0.0, 0.06136, 0.24477, 0.38774, 0.24477, 0.06136, 0.0);
  float wWide[7]  = float[7](0.02153, 0.09452, 0.22961, 0.30866, 0.22961, 0.09452, 0.02153);
  bool nearRigid = false;
  bool nearNerve = false;
  for (int j = -1; j <= 1; j++){
    int jx = clamp(px + j, 0, ${SLICE_SIZE - 1});
    float mdj = texelFetch(tCenter1, ivec2(jx, py), 0).w;
    if (isThinNerve(mdj)) nearNerve = true;
    if (isRigidLaminar(mdj)) nearRigid = true;
  }
  float lnZ_crisp = 0.0, lnZ_wide = 0.0;
  float anyN_h = 0.0, perN_h = 0.0, air_h = 0.0, bone_h = 0.0;
  float elevEcho = 0.0, elevAtten = 0.0, elevDiff = 0.0;
  for (int k = -3; k <= 3; k++){
    int ix = clamp(px + k, 0, ${SLICE_SIZE - 1});
    vec4 c0 = texelFetch(tCenter0, ivec2(ix, py), 0);
    vec4 c1 = texelFetch(tCenter1, ivec2(ix, py), 0);
    float lnZ = c0.y;
    if (uElevMix > 0.5){
      vec4 a0 = texelFetch(tElevA0, ivec2(ix, py), 0);
      vec4 b0 = texelFetch(tElevB0, ivec2(ix, py), 0);
      lnZ = 0.50 * c0.y + 0.25 * a0.y + 0.25 * b0.y;
      if (k == 0){
        vec4 a1 = texelFetch(tElevA1, ivec2(ix, py), 0);
        vec4 b1 = texelFetch(tElevB1, ivec2(ix, py), 0);
        float ec, ac, ea, aa, eb, ab;
        sampleAcoustic(c0, c1, ec, ac);
        sampleAcoustic(a0, a1, ea, aa);
        sampleAcoustic(b0, b1, eb, ab);
        elevEcho = 0.50 * ec + 0.25 * ea + 0.25 * eb;
        elevAtten = 0.50 * ac + 0.25 * aa + 0.25 * ab;
        elevDiff = (!sameId(a0.x, c0.x) ? 0.25 : 0.0) + (!sameId(b0.x, c0.x) ? 0.25 : 0.0);
      }
    } else if (k == 0){
      sampleAcoustic(c0, c1, elevEcho, elevAtten);
    }
    float wc = wCrisp[k + 3];
    float ww = wWide[k + 3];
    lnZ_crisp += lnZ * wc;
    lnZ_wide += lnZ * ww;
    if (wc > 0.0){
      float md = c1.w;
      anyN_h += (c0.z > 0.5 ? 1.0 : 0.0) * wc;
      perN_h += (c0.z > 1.5 ? 1.0 : 0.0) * wc;
      air_h += (abs(md - 10.0) < 0.5 || abs(md - 11.0) < 0.5 ? 1.0 : 0.0) * wc;
      bone_h += (abs(md - 5.0) < 0.5 ? 1.0 : 0.0) * wc;
    }
  }
  float smoothW = (!nearNerve && nearRigid) ? (elevDiff > 0.01 ? 0.85 : 0.65) : 0.0;
  float lnZ_h = mix(lnZ_crisp, lnZ_wide, smoothW);
  o0 = vec4(lnZ_h, anyN_h, perN_h, air_h);
  o1 = vec4(elevEcho, elevAtten, bone_h, elevDiff);
}`;

const SMOOTH_V_FS = /* glsl */ `
precision highp float; precision highp int; precision highp sampler2D;
uniform sampler2D tTmp0, tTmp1, tSlice1;
in vec2 vUv;
layout(location = 0) out vec4 o0; // lnZ_smooth, anyNerve_smooth, peripNerve_smooth, air_smooth
layout(location = 1) out vec4 o1; // elev_echo, elev_atten, bone_smooth, elev_diff
bool isRigidLaminar(float md){
  return abs(md - 2.0) < 0.5 || abs(md - 4.0) < 0.5 || abs(md - 5.0) < 0.5
      || abs(md - 14.0) < 0.5
      || (md >= 14.5 && md <= 22.5 && abs(md - 20.0) > 0.5);
}
bool isThinNerve(float md){
  return abs(md - 3.0) < 0.5 || abs(md - 13.0) < 0.5;
}
void main(){
  int px = int(gl_FragCoord.x), py = int(gl_FragCoord.y);
  float wCrisp[7] = float[7](0.0, 0.06136, 0.24477, 0.38774, 0.24477, 0.06136, 0.0);
  float wWide[7]  = float[7](0.02153, 0.09452, 0.22961, 0.30866, 0.22961, 0.09452, 0.02153);
  bool nearRigid = false;
  bool nearNerve = false;
  for (int j = -1; j <= 1; j++){
    int jy = clamp(py + j, 0, ${SLICE_SIZE - 1});
    float mdj = texelFetch(tSlice1, ivec2(px, jy), 0).w;
    if (isThinNerve(mdj)) nearNerve = true;
    if (isRigidLaminar(mdj)) nearRigid = true;
  }
  vec4 acc0 = vec4(0.0);
  float lnZ_wide = 0.0;
  float bone_s = 0.0;
  for (int k = -3; k <= 3; k++){
    int iy = clamp(py + k, 0, ${SLICE_SIZE - 1});
    vec4 t0 = texelFetch(tTmp0, ivec2(px, iy), 0);
    float wc = wCrisp[k + 3];
    lnZ_wide += t0.x * wWide[k + 3];
    if (wc > 0.0){
      acc0 += t0 * wc;
      bone_s += texelFetch(tTmp1, ivec2(px, iy), 0).z * wc;
    }
  }
  vec4 c1 = texelFetch(tTmp1, ivec2(px, py), 0);
  float smoothW = (!nearNerve && nearRigid) ? (c1.w > 0.01 ? 0.85 : 0.65) : 0.0;
  acc0.x = mix(acc0.x, lnZ_wide, smoothW);
  o0 = acc0;
  o1 = vec4(c1.x, c1.y, bone_s, c1.w);
}`;

const CONTEXT_FS = COMMON + /* glsl */ `
uniform sampler2D tSlice0, tSlice1, tTissue;
uniform vec4 uLM;
in vec2 vUv;
out vec4 oc; // dEdge_mm, nEdge.x, nEdge.y, subcutisWeight
vec4 trow(float rawId, int row){
  int id = decodeIdInt(rawId);
  return texelFetch(tTissue, ivec2(id & 1023, row * 4 + (id >> 10)), 0);
}
bool sameVesselClass(float idA, float idB){
  if (!hasId(idA) || !hasId(idB)) return false;
  float mdA = trow(idA, 0).y;
  float mdB = trow(idB, 0).y;
  if (abs(mdA - 4.0) > 0.5 || abs(mdB - 4.0) > 0.5) return false;
  float vkA = trow(idA, 4).y;
  float vkB = trow(idB, 4).y;
  bool thickA = (abs(vkA - 1.0) < 0.5) || (trow(idA, 1).z >= 1.20);
  bool thickB = (abs(vkB - 1.0) < 0.5) || (trow(idB, 1).z >= 1.20);
  return abs(vkA - vkB) < 0.5 && thickA == thickB;
}
bool sameFluidWallClass(float idA, float idB){
  if (!hasId(idA) || !hasId(idB)) return false;
  float mdA = trow(idA, 0).y;
  float mdB = trow(idB, 0).y;
  if (abs(mdA - 19.0) > 0.5 || abs(mdB - 19.0) > 0.5) return false;
  vec4 r1A = trow(idA, 1);
  vec4 r1B = trow(idB, 1);
  return r1A.z >= 1.20 && r1B.z >= 1.20 && abs(r1A.y - r1B.y) < 0.05;
}
bool isBoundaryAt(vec2 uvS, float idC){
  float idN = texture(tSlice0, clamp(uvS, 0.0, 1.0)).x;
  return !sameId(idN, idC) && !sameVesselClass(idC, idN) && !sameFluidWallClass(idC, idN);
}
void main(){
  vec2 span = max(uLM.yw - uLM.xz, vec2(1e-5));
  vec2 uv = mix(uLM.xz, uLM.yw, vUv);
  float idC = texture(tSlice0, vUv).x;
  float mdC = texture(tSlice1, vUv).w;

  // Continuous 8-direction x 5-ring ray-march with 4-step binary refinement
  float dMin = 4.0;
  vec2 nAcc = vec2(0.0);
  float radii[5] = float[5](0.22, 0.55, 1.05, 1.80, 2.85);
  for (int k = 0; k < 8; k++){
    float ang = float(k) * 0.78539816; // 2*pi / 8
    vec2 dir = vec2(cos(ang), sin(ang));
    vec2 dirUv = dir / span;
    float lo = 0.0;
    float hi = -1.0;
    for (int ri = 0; ri < 5; ri++){
      float rMm = radii[ri];
      if (isBoundaryAt(vUv + dirUv * (rMm * 0.001), idC)){
        hi = rMm;
        break;
      }
      lo = rMm;
    }
    if (hi > 0.0){
      for (int bi = 0; bi < 4; bi++){
        float mid = 0.5 * (lo + hi);
        if (isBoundaryAt(vUv + dirUv * (mid * 0.001), idC)){
          hi = mid;
        } else {
          lo = mid;
        }
      }
      float dHit = 0.5 * (lo + hi);
      dMin = min(dMin, dHit);
      float wFade = 1.0 - smoothstep(2.20, 2.85, dHit);
      nAcc += dir * (wFade / (0.18 + dHit * dHit));
    }
  }
  float nLen = length(nAcc);
  vec2 nEdge = nLen > 1e-4 ? (nAcc / nLen) : vec2(0.0, 1.0);
  // Single normal-aligned binary refinement reduces 22.5-deg angular overestimation bias
  if (dMin < 2.85 && nLen > 1e-4){
    vec2 nDirUv = nEdge / span;
    float hiN = min(2.85, dMin * 1.05 + 0.06);
    if (isBoundaryAt(vUv + nDirUv * (hiN * 0.001), idC)){
      float loN = 0.0;
      for (int bi = 0; bi < 3; bi++){
        float mid = 0.5 * (loN + hiN);
        if (isBoundaryAt(vUv + nDirUv * (mid * 0.001), idC)){
          hiN = mid;
        } else {
          loN = mid;
        }
      }
      dMin = min(dMin, 0.5 * (loN + hiN));
    }
  }

  // Identify superficial subcutaneous compartment (BACKGROUND fat above first muscle/bone/gland layer)
  float distM = (uConvex > 0.5) ? (length(vec2(uv.x, uv.y + uR0)) - uR0) : uv.y;
  float distMm = distM * 1000.0;
  float subW = 0.0;
  if (!hasId(idC) && distMm >= 0.4 && distMm <= 16.0){
    bool blockedAbove = false;
    vec2 topUv = (uConvex > 0.5) ? (normalize(vec2(uv.x, uv.y + uR0)) * uR0 - vec2(0.0, uR0)) : vec2(uv.x, 0.0);
    for (int s = 1; s <= 6; s++){
      float t = float(s) / 7.0;
      vec2 qPos = mix(topUv, uv, t);
      vec2 qTex = clamp((qPos - uLM.xz) / span, 0.0, 1.0);
      float qId = texture(tSlice0, qTex).x;
      float qMd = texture(tSlice1, qTex).w;
      if (hasId(qId) && qMd != 0.0 && qMd != 8.0){
        blockedAbove = true;
        break;
      }
    }
    if (!blockedAbove) subW = 1.0 - smoothstep(10.0, 16.0, distMm);
  }
  if (abs(mdC - 8.0) < 0.5) subW = 0.0;
  oc = vec4(dMin, nEdge.x, nEdge.y, subW);
}`;

const TISSUE_FIELD_FS = COMMON + NOISE_GLSL + /* glsl */ `
uniform sampler2D tSlice0, tSlice1, tSmooth0, tSmooth1, tContext, tTissue;
uniform vec4 uLM;
uniform float uInjOn, uTime;
uniform vec2 uInjC, uInjR;
in vec2 vUv;
layout(location = 0) out vec4 o0; // baseAmp, atten, gx_mm, gy_mm
layout(location = 1) out vec4 o1; // bg_if, dif_if, sp_if, lungAirMask
layout(location = 2) out vec4 o2; // lamAmp, lamNx, lamNy, cohWeight

vec4 trow(float rawId, int row){
  int id = decodeIdInt(rawId);
  return texelFetch(tTissue, ivec2(id & 1023, row * 4 + (id >> 10)), 0);
}

vec2 proj2(vec3 v3){
  vec2 v2 = vec2(dot(v3, uL), dot(v3, uD));
  return length(v2) > 1e-4 ? normalize(v2) : vec2(0.0, 1.0);
}

void evalFat(vec3 local, vec3 pw3, vec3 beam, vec4 ctx, out float m, out float lamAmp, out vec2 lamN, out float cohW){
  float dEdge = ctx.x;
  vec2 nEdge = normalize(ctx.yz + vec2(1e-5));
  vec3 nEdge3 = normalize(nEdge.x * uL + nEdge.y * uD + vec3(1e-5));
  float subW = ctx.w;

  vec3 fFatN = normalize(mix(uD, nEdge3, smoothstep(3.5, 0.5, dEdge)) + vec3(1e-5));
  mat3 Ffat = fibreFrame(fFatN);

  if (uAcousticsV5 > 0.5){
    // Stage 3 Pass 2: 3D anisotropic Voronoi oval fat lobules (less extreme horizontal flattening so hv ~ 1.9-2.9)
    vec3 pwLob = pw3 + 0.95 * (vnoise3v(pw3 * 0.30 + 2.7) - 0.5);
    vec3 qLob1 = vec3(dot(pwLob, Ffat[0]) / 4.2, dot(pwLob, Ffat[1]) / 3.8, dot(pwLob, Ffat[2]) / 2.25);
    vec3 qLob2 = vec3(dot(pwLob, Ffat[0]) / 2.7, dot(pwLob, Ffat[1]) / 2.5, dot(pwLob, Ffat[2]) / 1.50) + vec3(7.3, 13.1, 4.7);
    vec3 gL1, gL2;
    vec3 wL1 = worleyGrad(qLob1, gL1);
    vec3 wL2 = worleyGrad(qLob2, gL2);
    vec3 gLWorld = normalize(gL1.x * Ffat[0] / 4.2 + gL1.y * Ffat[1] / 3.8 + gL1.z * Ffat[2] / 2.25 + vec3(1e-6));

    float sept1 = (1.0 - smoothstep(0.0, 0.14, wL1.y - wL1.x)) * smoothstep(0.24, 0.74, vnoise3s(pw3 * 0.36 + 4.1));
    float sept2 = (1.0 - smoothstep(0.0, 0.12, wL2.y - wL2.x)) * smoothstep(0.34, 0.80, vnoise3s(pw3 * 0.44 + 11.7)) * 0.58;
    float retWall = clamp(sept1 + sept2, 0.0, 1.0);
    float lobDot = smoothstep(0.76, 0.94, vnoise3s(pw3 * 1.15 + 6.3)) * 0.30;
    float subM = (0.38 + 0.18 * vnoise3s(pw3 * 0.55) + 1.28 * retWall + lobDot) * (0.80 + 0.40 * vnoise3s(pw3 * 0.16 + 2.1));

    // Organic deep interstitial fibrofatty matrix (lifted in Pass 3 to restore >=4.5 dB fat-vs-muscle contrast)
    vec3 gW;
    float spDeep = septumRW(pw3, Ffat, 2.6, 1.45, 0.10, 0.28, gW);
    float deepWisp = smoothstep(0.68, 0.92, vnoise3s(pw3 * 0.72 + 13.4)) * 0.22;
    float deepM = (0.58 + 0.24 * vnoise3s(pw3 * 0.48 + 1.9) + 0.52 * spDeep + deepWisp) * (0.80 + 0.40 * vnoise3s(pw3 * 0.18 + 5.3));

    float cosEdge = abs(dot(nEdge3, beam));
    float rimMod = smoothstep(0.22, 0.85, vnoise3s(pw3 * 0.46 + 8.3)) * (0.45 + 0.55 * vnoise3s(pw3 * 1.25 + 1.7));
    float edgeRim = exp(-sq(dEdge / mix(0.22, 0.52, vnoise3s(pw3 * 0.5 + 3.0)))) * rimMod * sq(cosEdge);

    m = mix(deepM, subM, subW);
    float lamSub = 0.13 * retWall * (0.65 + 0.35 * vnoise3s(pw3 * 0.9));
    float lamDeep = 0.07 * spDeep + 0.045 * edgeRim;
    lamAmp = mix(lamDeep, max(lamSub, 0.055 * edgeRim), subW);
    vec2 nSub = proj2(gLWorld);
    vec2 nDeep = mix(proj2(gW), nEdge, smoothstep(0.20, 0.85, edgeRim));
    lamN = normalize(mix(nDeep, nSub, subW * (1.0 - 0.55 * edgeRim)) + vec2(1e-5));
    cohW = mix(0.45, 0.74, max(subW * retWall, edgeRim));
    return;
  }

  // v4 Subcutis: dark fat lobules separated by thin 10-14% duty wavy 3D tissue-locked retinacula cutis (no uv.x/uv.y)
  float tFat = dot(pw3, Ffat[0]) * 0.82 + dot(pw3, Ffat[1]) * 0.57;
  float zFat = dot(pw3, Ffat[2]) + 1.4 * vnoise3s(pw3 * 0.25);

  float ret1 = smoothstep(0.84, 0.985, 0.5 + 0.5 * cos(zFat * 2.4 + 1.4 * sin(tFat * 0.24 + 2.4 * vnoise3s(pw3 * 0.22))))
             * smoothstep(0.32, 0.78, vnoise3s(pw3 * 0.36 + 4.1));
  float ret2 = smoothstep(0.86, 0.985, 0.5 + 0.5 * cos(zFat * 4.1 + 1.2 * vnoise3s(pw3 * 0.32 + 11.3)))
             * smoothstep(0.38, 0.80, vnoise3s(pw3 * 0.42 + 19.2));
  float retWall = clamp(ret1 + 0.55 * ret2, 0.0, 1.0);
  float slopeX = 0.22 * (vnoise3s(pw3 * 0.30 + 9.2) - 0.5);
  vec2 retN = normalize(vec2(slopeX, 1.0));
  float subM = (0.40 + 0.30 * vnoise3s(pw3 * 0.55)) * (0.78 + 0.44 * vnoise3s(pw3 * 0.14 + 2.1));

  // Deep inter-muscular space: dark areolar core with delicate 3D inter-fascial septa
  vec3 gW;
  float spDeep = septumRW(pw3, Ffat, 2.4, 1.8, 0.11, 0.42, gW);
  float deepM = (0.68 + 0.36 * spDeep) * (0.80 + 0.40 * vnoise3s(pw3 * 0.14 + 5.3));
  float edgeRim = exp(-sq(dEdge / 0.45));

  m = mix(deepM, subM, subW);
  float lamSub = 0.15 * retWall;
  float lamDeep = 0.10 * spDeep + 0.07 * edgeRim;
  lamAmp = mix(lamDeep, max(lamSub, 0.09 * edgeRim), subW);
  vec2 nDeep = mix(proj2(gW), nEdge, smoothstep(0.15, 0.85, edgeRim));
  lamN = normalize(mix(nDeep, retN, subW * (1.0 - 0.65 * edgeRim)) + vec2(1e-5));
  cohW = mix(0.60, 0.78, max(subW, edgeRim));
}

void evalMuscle(vec3 local, vec3 pw3, vec3 f, vec4 ctx, float cell, float elong, float perp, float tw,
                inout float echo, inout float atten, out float m, out float lamAmp, out vec2 lamN, out float cohW){
  mat3 Fm = fibreFrame(f);
  float dEdge = ctx.x;
  vec2 nEdge = normalize(ctx.yz + vec2(1e-5));

  // Through-plane vs in-plane fibre cut angle
  float cosF = abs(dot(f, beamElev()));
  float transW = smoothstep(0.32, 0.76, cosF);
  vec2 fPlaneRaw = vec2(dot(f, uL), dot(f, uD));
  vec2 f2 = length(fPlaneRaw) > 1e-3 ? normalize(fPlaneRaw) : vec2(1.0, 0.0);
  vec2 nF2 = vec2(-f2.y, f2.x);

  // 1. Longitudinal / oblique thin pennate fibroadipose perimysial sheets aligned with f
  float crossCoord = dot(pw3, Fm[0]) * 0.85 + dot(pw3, Fm[1]) * 0.52;
  float wPhase1 = crossCoord * (3.2 / max(cell, 0.6)) + 1.45 * vnoise3s(pw3 * 0.30);
  float wPhase2 = (dot(pw3, Fm[1]) * 0.90 - dot(pw3, Fm[0]) * 0.44) * (1.75 / max(cell, 0.6)) + 1.15 * vnoise3s(pw3 * 0.22 + 8.4);
  float streak1 = smoothstep(0.83, 0.985, 0.5 + 0.5 * cos(wPhase1)) * smoothstep(0.30, 0.78, vnoise3s(pw3 * 0.30 + 3.2));
  float streak2 = smoothstep(0.85, 0.988, 0.5 + 0.5 * cos(wPhase2)) * smoothstep(0.34, 0.80, vnoise3s(pw3 * 0.26 + 17.5));
  float lamLong = (0.17 * streak1 + 0.11 * streak2) * (0.42 + 0.58 * perp);

  // 2. Transverse / short-axis "starry night" perimysial septa & crescentic points
  vec3 gW1, gW2;
  float s1 = septumRW(pw3, Fm, cell, elong, 0.095, 0.52, gW1);
  float s2 = septumRW(pw3 + 17.0, Fm, cell * 2.1, min(elong * 1.1, 4.5), 0.075, 0.42, gW2);
  float star = smoothstep(0.76, 0.93, vnoise3s(pw3 * 0.95));
  float lamTrans = (0.15 * s1 + 0.11 * s2 + 0.08 * star) * (0.40 + 0.60 * perp);

  float an = mix(0.45, 1.25, perp * perp);
  float macroM = 0.72 + 0.56 * vnoise3s(pw3 * 0.13 + 7.1);
  float mDark = (0.50 + (0.62 * s1 + 0.50 * s2 + 0.38 * star) * an) * macroM;

  // 3. Subtle specular epimysium rim along muscle boundaries
  float epiRim = exp(-sq(dEdge / 0.24));
  lamAmp = mix(lamLong, lamTrans, transW);
  vec2 nTrans = proj2(mix(gW1, gW2, 0.35));
  lamN = normalize(mix(nF2, nTrans, transW) + vec2(1e-5));

  if (epiRim > 0.04){
    lamAmp = max(lamAmp, 0.14 * epiRim * (0.55 + 0.45 * vnoise3s(pw3 * 0.75)));
    lamN = normalize(mix(lamN, nEdge, smoothstep(0.15, 0.75, epiRim)) + vec2(1e-5));
  }
  cohW = mix(0.65, 0.82, epiRim);
  m = mDark;

  if (tw > 0.0){
    vec3 gT;
    float sf = septumRW(pw3, Fm, 0.42, 9.0, 0.18, 0.65, gT);
    float mt = (0.65 + 0.95 * sf) * mix(0.22, 1.35, pow(perp, 3.0));
    echo = mix(echo, 0.28, tw);
    m = mix(m, mt, tw);
    atten = mix(atten, 1.45, tw);
    lamAmp = mix(lamAmp, max(0.24 * sf, 0.18 * epiRim), tw);
    lamN = normalize(mix(lamN, proj2(gT), tw * 0.7) + vec2(1e-5));
    cohW = mix(cohW, 0.75, tw);
  }
}

void evalMuscleV5(vec3 local, vec3 pw3, vec3 f, vec3 beam, vec4 ctx, float cell, float elong, float perp, float tw,
                  inout float echo, inout float atten, out float m, out float lamAmp, out vec2 lamN, out float cohW){
  mat3 Fm = fibreFrame(f);
  float dEdge = ctx.x;
  vec2 nEdge = normalize(ctx.yz + vec2(1e-5));
  vec3 nEdge3 = normalize(nEdge.x * uL + nEdge.y * uD + vec3(1e-5));

  // Through-plane vs in-plane fibre cut angle + genuine 3D pennation incidence anisotropy
  float cosF = abs(dot(f, beamElev()));
  float transW = smoothstep(0.32, 0.76, cosF);
  float cosFibBeam = abs(dot(f, beam));
  float sinFibBeam = sqrt(max(1.0 - cosFibBeam * cosFibBeam, 0.0));
  float fibPerpPow = pow(sinFibBeam, 2.1);

  vec2 fPlaneRaw = vec2(dot(f, uL), dot(f, uD));
  vec2 f2 = length(fPlaneRaw) > 1e-3 ? normalize(fPlaneRaw) : vec2(1.0, 0.0);
  vec2 nF2 = vec2(-f2.y, f2.x);

  // 1. Long-axis crisp undulating oblique fibroadipose "pennate feather" perimysial streaks (stronger warp to soften hv)
  vec3 pwRidge = pw3 + 0.62 * (vnoise3v(pw3 * 0.44 + 4.7) - 0.5);
  vec3 qPenn1 = vec3(
    dot(pwRidge, Fm[0]) / max(cell * 0.85, 0.54),
    dot(pwRidge, Fm[1]) / max(cell * 1.25, 0.72),
    dot(pwRidge, Fm[2]) / max(elong * cell * 0.65, 2.4)
  );
  vec3 qPenn2 = vec3(
    dot(pwRidge, Fm[1]) / max(cell * 1.15, 0.66),
    dot(pwRidge, Fm[0]) / max(cell * 0.80, 0.50),
    dot(pwRidge, Fm[2]) / max(elong * cell * 0.52, 1.9)
  ) + vec3(11.3, 5.7, 2.9);
  float ridge1 = pow(clamp(1.0 - abs(2.0 * vnoise3s(qPenn1) - 1.0), 0.0, 1.0), 10.0)
               * smoothstep(0.30, 0.80, vnoise3s(pw3 * 0.36 + 3.2));
  float ridge2 = pow(clamp(1.0 - abs(2.0 * vnoise3s(qPenn2) - 1.0), 0.0, 1.0), 12.0)
               * smoothstep(0.36, 0.84, vnoise3s(pw3 * 0.32 + 17.5));
  float lamLong = (0.135 * ridge1 + 0.090 * ridge2) * (0.24 + 0.76 * fibPerpPow);

  // 2. Short-axis bold "starry night": 3D Voronoi dark myofibril bundles (2.2-3.8 mm) + sparkly perimysial corners/dots
  float cellB = clamp(cell * 2.1, 2.2, 3.8);
  vec3 qB1 = vec3(dot(pw3, Fm[0]), dot(pw3, Fm[1]), dot(pw3, Fm[2]) / max(elong, 3.0)) / cellB;
  vec3 gB1, gB2;
  vec3 wB1 = worleyGrad(qB1, gB1);
  vec3 gW1 = normalize(gB1.x * Fm[0] + gB1.y * Fm[1] + (gB1.z / max(elong, 3.0)) * Fm[2] + vec3(1e-6));
  float s1 = (1.0 - smoothstep(0.0, 0.11, wB1.y - wB1.x)) * smoothstep(0.28, 0.80, vnoise3s(pw3 * 0.52 + 5.7));
  float s2 = septumRW(pw3 + 17.0, Fm, cellB * 0.52, min(elong * 0.9, 3.8), 0.085, 0.36, gB2);
  float starJ = pow(1.0 - smoothstep(0.0, 0.24, wB1.y - wB1.x), 1.6) * smoothstep(0.56, 0.86, vnoise3s(pw3 * 1.25 + 13.7));
  float dotS = smoothstep(0.76, 0.94, vnoise3s(pw3 * 1.55 + 2.9));
  float lamTrans = (0.117 * s1 + 0.081 * s2 + 0.090 * starJ + 0.063 * dotS) * (0.24 + 0.76 * fibPerpPow);

  float an = mix(0.32, 1.26, fibPerpPow);
  float macroM = 0.64 + 0.42 * vnoise3s(pw3 * 0.15 + 7.1);
  float mLong = (0.15 + 0.08 * vnoise3s(pw3 * 1.35 + 1.1) + (0.76 * ridge1 + 0.44 * ridge2 + 0.32 * dotS) * an) * macroM;
  float mTrans = (0.14 + 0.08 * vnoise3s(pw3 * 1.15) + (0.62 * s1 + 0.38 * s2 + 0.94 * starJ + 0.62 * dotS) * an) * macroM;

  // 3. Organic, patchy, incidence-weighted fibroadipose epimysium (no crisp CAD outline around muscles)
  float cosEpi = abs(dot(nEdge3, beam));
  float epiWidth = mix(0.18, 0.54, vnoise3s(pw3 * 0.55 + 2.3));
  float epiNoise = smoothstep(0.18, 0.86, vnoise3s(pw3 * 0.48 + 7.1)) * (0.45 + 0.55 * vnoise3s(pw3 * 1.35 + 1.4));
  float epiRim = exp(-sq(dEdge / epiWidth)) * epiNoise * pow(cosEpi, 2.2);
  lamAmp = mix(lamLong, lamTrans, transW);
  vec2 nTrans = proj2(mix(gW1, gB2, 0.35));
  lamN = normalize(mix(nF2, nTrans, transW) + vec2(1e-5));

  if (epiRim > 0.04){
    lamAmp = max(lamAmp, 0.085 * epiRim);
    lamN = normalize(mix(lamN, nEdge, smoothstep(0.20, 0.80, epiRim)) + vec2(1e-5));
  }
  cohW = mix(0.50, 0.70, epiRim);
  // Softly compress peak diffuse muscle so superficial muscles never glow brighter than adjacent fat lobules
  float mRaw = mix(mLong, mTrans, transW);
  m = min(mRaw, 1.35) + 0.22 * max(mRaw - 1.35, 0.0);

  if (tw > 0.0){
    vec3 gT;
    float sf = septumRW(pw3, Fm, 0.62, 7.5, 0.14, 0.48, gT);
    float fibFine = vnoise3s(pw3 * 3.8 + 4.2);
    float mt = (0.30 + 0.52 * sf + 0.26 * fibFine) * mix(0.22, 0.86, pow(sinFibBeam, 2.6));
    echo = mix(echo, 0.145, tw);
    m = mix(m, mt, tw);
    atten = mix(atten, 1.40, tw);
    lamAmp = mix(lamAmp, max(0.16 * sf, 0.10 * epiRim), tw);
    lamN = normalize(mix(lamN, proj2(gT), tw * 0.7) + vec2(1e-5));
    cohW = mix(cohW, 0.66, tw);
  }
}

void evalFibrous(vec3 local, vec3 pw3, vec3 f, vec3 beam, vec4 ctx, float cell, float elong, float perp,
                 inout float echo, out float m, out float lamAmp, out vec2 lamN, out float cohW){
  vec2 nEdge = normalize(ctx.yz + vec2(1e-5));
  vec3 nEdge3 = normalize(nEdge.x * uL + nEdge.y * uD + vec3(1e-5));
  float cosEdge = abs(dot(nEdge3, beam));
  if (uAcousticsV5 > 0.5){
    // Multi-scale irregular wavy fibrillar tendon/ligament (no zebra stripes, no solid bright egg)
    mat3 Ff = fibreFrame(f);
    vec3 pwFib = pw3 + 0.50 * (vnoise3v(pw3 * 0.65 + 3.7) - 0.5);
    vec3 gF1, gF2;
    float sf1 = septumRW(pwFib, Ff, max(cell * 1.25, 0.58), min(elong, 6.0), 0.11, 0.40, gF1);
    float sf2 = septumRW(pwFib + 9.3, Ff, max(cell * 2.5, 1.20), min(elong * 0.7, 4.5), 0.13, 0.36, gF2);
    float fibrilFine = 0.45 * vnoise3s(pwFib * 3.8) + 0.35 * vnoise3s(pwFib * 7.2 + 5.1) + 0.20 * vnoise3s(local * 1.9 + 2.3);
    float softEdge = smoothstep(0.0, 0.65, ctx.x);
    float eToneScale = (echo > 0.17) ? (0.118 / max(echo, 0.118)) : 1.0;
    float fibM = (0.19 + 0.34 * sf1 + 0.22 * sf2 + 0.30 * fibrilFine) * mix(0.24, 0.88, pow(perp, 2.2));
    m = fibM * mix(0.74, 1.0, softEdge) * eToneScale;
    float nBreak = 0.45 + 0.55 * vnoise3s(pwFib * 1.45 + 3.1);
    lamAmp = (0.07 + 0.09 * sf1) * (0.10 + 0.90 * pow(cosEdge, 2.4)) * nBreak;
    lamN = normalize(mix(proj2(gF1), nEdge, 0.48) + vec2(1e-5));
    cohW = 0.62;
    return;
  }
  vec3 gF;
  float sf = septumRW(warp3(local), fibreFrame(f), cell, min(elong, 8.0), 0.20, 0.75, gF);
  float fWave = 0.5 + 0.5 * vnoise3s(pw3 * 2.4);
  m = (0.70 + 0.65 * sf + 0.25 * fWave) * mix(0.26, 1.25, pow(perp, 2.4));
  lamAmp = (0.22 + 0.12 * sf) * (0.20 + 0.80 * sq(abs(nEdge.y)));
  lamN = nEdge;
  cohW = 0.86;
}

void evalNerve(vec3 local, vec3 pw3, vec3 f, vec3 beam, vec4 ctx, float cell, float elong, float epiW, float bgain, float perp,
               inout float echo, out float m, out float lamAmp, out vec2 lamN, out float cohW){
  float dEdge = ctx.x;
  vec2 nEdge = normalize(ctx.yz + vec2(1e-5));
  vec3 nEdge3 = normalize(nEdge.x * uL + nEdge.y * uD + vec3(1e-5));
  float cosEpi = abs(dot(nEdge3, beam));
  vec3 lw = local + 0.20 * (pw3 - local);
  mat3 Fn = fibreFrame(f);
  float cosF = abs(dot(f, beamElev()));
  float transN = smoothstep(0.28, 0.72, cosF);

  bool isTrunkTransitional = (cell >= 0.57 || echo < 0.135);
  bool isSmallSensory = (!isTrunkTransitional && bgain <= 0.94 && echo <= 0.152 && cell <= 0.45);

  float cellEff = (uAcousticsV5 > 0.5)
    ? (isTrunkTransitional ? 0.78 : clamp(cell * 1.18, 0.56, 0.78))
    : clamp(cell, 0.36, 0.72);
  vec3 qn = vec3(dot(lw, Fn[0]), dot(lw, Fn[1]), dot(lw, Fn[2]) / max(elong, 12.0)) / cellEff;
  vec3 gw;
  vec3 w2n = worleyGrad(qn, gw);

  float epiRim = exp(-sq(dEdge / (isSmallSensory ? 0.22 : 0.26)));
  float epiSpecW = (uAcousticsV5 > 0.5) ? (0.48 + 0.52 * pow(cosEpi, 1.6)) : 1.0;
  vec2 nW = proj2(gw.x * Fn[0] + gw.y * Fn[1] + (gw.z / max(elong, 12.0)) * Fn[2]);
  float anis = 0.74 + 0.26 * perp;

  if (isTrunkTransitional){
    if (uAcousticsV5 > 0.5){
      // Textbook SCB "bunch of grapes": deep dark hypoechoic circular core + crisp bright speckled perineurial rim
      // (optional thin sub-fascicle septa only deep inside wider trunks so small ~2.5-3.2 mm trunks stay crisp dark grapes)
      float trunkRim = exp(-sq(max(dEdge - 0.08, 0.0) / 0.22));
      float innerSept = (1.0 - smoothstep(0.0, 0.10, w2n.y - w2n.x)) * smoothstep(0.62, 0.98, dEdge);
      float spk = 0.62 + 0.38 * vnoise3s(pw3 * 2.4 + 3.1);
      float core = 0.13 + 0.07 * vnoise3s(local * 2.5);
      m = (core + 0.52 * innerSept * spk + 0.92 * trunkRim * spk * epiSpecW) * anis;
      lamAmp = max(0.11 * innerSept * spk, 0.24 * trunkRim * spk * epiSpecW);
      lamN = normalize(mix(nW, nEdge, smoothstep(0.08, 0.55, trunkRim)) + vec2(1e-5));
      cohW = 0.80;
    } else {
      // Oligofascicular transitional trunks/divisions: larger dark fascicle cores + moderate interfascicular stroma
      float sept = 1.0 - smoothstep(0.0, 0.15, w2n.y - w2n.x);
      float core = 0.08 + 0.07 * vnoise3s(local * 2.2);
      m = (core + 1.25 * sept + 0.75 * epiRim * (0.72 + 0.28 * vnoise3s(pw3 * 1.9))) * anis;
      lamAmp = max(0.15 * sept, 0.24 * epiRim * (0.68 + 0.32 * vnoise3s(pw3 * 1.1)));
      lamN = normalize(mix(nW, nEdge, smoothstep(0.10, 0.65, epiRim)) + vec2(1e-5));
      cohW = 0.85;
    }
  } else if (isSmallSensory){
    // Subtle small articular / cutaneous sensory branches: delicate 1-2 fascicle silhouette & fine sheen
    float sept = 1.0 - smoothstep(0.0, 0.14, w2n.y - w2n.x);
    float core = 0.26 + 0.15 * vnoise3s(local * 3.4);
    m = (core + 0.95 * sept + 0.55 * epiRim * (0.70 + 0.30 * vnoise3s(pw3 * 2.4)) * epiSpecW) * anis;
    lamAmp = max(0.11 * sept, 0.18 * epiRim * (0.65 + 0.35 * vnoise3s(pw3 * 1.3)) * epiSpecW);
    lamN = normalize(mix(nW, nEdge, smoothstep(0.12, 0.60, epiRim)) + vec2(1e-5));
    cohW = 0.74;
  } else {
    // Peripheral multi-fascicular nerve: honeycomb short-axis & irregular wavy collagen fibrils long-axis
    if (uAcousticsV5 > 0.5){
      // Voronoi cell interiors stay dark (~65% area) inside thin bright speckled honeycomb septa
      float septShort = 1.0 - smoothstep(0.03, 0.14, w2n.y - w2n.x);
      // Irregular multi-scale wavy longitudinal fibrils (eliminates periodic cos zebra stripes on lfcn/long-axis nerves)
      vec3 lwFib = lw + 0.55 * (vnoise3v(pw3 * 0.62 + 3.4) - 0.5);
      vec3 qLong1 = vec3(dot(lwFib, Fn[0]) / max(cell * 1.35, 0.58), dot(lwFib, Fn[1]) / max(cell * 1.55, 0.68), dot(lwFib, Fn[2]) / max(elong * 0.75, 4.5));
      vec3 qLong2 = vec3(dot(lwFib, Fn[1]) / max(cell * 2.2, 0.92), dot(lwFib, Fn[0]) / max(cell * 1.9, 0.82), dot(lwFib, Fn[2]) / max(elong * 0.55, 3.2)) + vec3(9.1, 4.3, 6.7);
      float fib1 = pow(clamp(1.0 - abs(2.0 * vnoise3s(qLong1) - 1.0), 0.0, 1.0), 9.0) * smoothstep(0.28, 0.80, vnoise3s(pw3 * 0.75 + 2.1));
      float fib2 = pow(clamp(1.0 - abs(2.0 * vnoise3s(qLong2) - 1.0), 0.0, 1.0), 11.0) * smoothstep(0.36, 0.85, vnoise3s(pw3 * 1.15 + 8.3));
      float trackLong = clamp(0.75 * fib1 + 0.45 * fib2, 0.0, 1.0);
      float sept = mix(trackLong, septShort, transN);
      float periphRim = exp(-sq(max(dEdge - 0.06, 0.0) / 0.22));
      float spk = 0.60 + 0.40 * vnoise3s(pw3 * 2.4 + 7.4);
      float core = 0.11 + 0.07 * vnoise3s(local * 2.8);
      m = (core + 0.96 * sept * spk + 0.72 * periphRim * spk * epiSpecW) * anis;
      lamAmp = max(0.13 * sept * spk, 0.21 * periphRim * spk * epiSpecW);
    } else {
      float septShort = 1.0 - smoothstep(0.0, 0.21, w2n.y - w2n.x);
      float longCoord = dot(lw, Fn[0]) * 0.80 + dot(lw, Fn[1]) * 0.60;
      float trackLong = smoothstep(0.68, 0.96, 0.5 + 0.5 * cos(longCoord * (4.2 / clamp(cell, 0.38, 0.62)) + 0.9 * vnoise3s(pw3 * 0.45)));
      float sept = mix(trackLong, septShort, transN);
      float core = 0.13 + 0.09 * vnoise3s(local * 2.8);
      m = (core + 1.65 * sept + 0.85 * epiRim * (0.75 + 0.25 * vnoise3s(pw3 * 2.2))) * anis;
      lamAmp = max(0.20 * sept, 0.28 * epiRim * (0.70 + 0.30 * vnoise3s(pw3 * 1.1)));
    }
    vec2 fPlaneRaw = vec2(dot(f, uL), dot(f, uD));
    vec2 f2 = length(fPlaneRaw) > 1e-3 ? normalize(fPlaneRaw) : vec2(1.0, 0.0);
    vec2 nLong = vec2(-f2.y, f2.x);
    lamN = normalize(mix(mix(nLong, nW, transN), nEdge, smoothstep(0.10, 0.65, epiRim)) + vec2(1e-5));
    cohW = 0.80;
  }
  if (epiW > 0.02){
    m = mix(m, max(m, 0.92), epiW * 0.25);
  }
}

void evalRoot(vec3 local, vec3 pw3, vec3 f, vec3 beam, vec4 ctx, float cell, float elong, float epiW,
              inout float echo, out float m, out float lamAmp, out vec2 lamN, out float cohW){
  float dEdge = ctx.x;
  vec2 nEdge = normalize(ctx.yz + vec2(1e-5));
  vec3 nEdge3 = normalize(nEdge.x * uL + nEdge.y * uD + vec3(1e-5));
  float cosEpi = abs(dot(nEdge3, beam));
  vec3 lw = local + 0.16 * (pw3 - local);
  mat3 Fn = fibreFrame(f);
  vec3 qr = vec3(dot(lw, Fn[0]), dot(lw, Fn[1]), dot(lw, Fn[2]) / max(elong, 12.0)) / max(cell, 0.75);
  vec3 w2r = worley(qr);
  float sept = 1.0 - smoothstep(0.0, 0.09, w2r.y - w2r.x);
  if (uAcousticsV5 > 0.5){
    // Deep dark monofascicular C5-C7 root core (>=10 dB below fat, low variance) + crisp thin speckled epineurial rim (0.28-0.42 mm)
    float epiRim = exp(-sq(max(dEdge - 0.10, 0.0) / 0.24));
    float spk = 0.62 + 0.38 * vnoise3s(pw3 * 2.1 + 1.9);
    float inc = 0.42 + 0.58 * pow(cosEpi, 1.6);
    m = 0.22 + 0.10 * vnoise3s(pw3 * 2.2) + 0.26 * sept * spk + 0.65 * epiRim * spk * inc;
    lamAmp = 0.20 * epiRim * spk * inc;
    lamN = nEdge;
    cohW = 0.80;
    if (epiW > 0.02){
      echo = mix(echo, 0.18, epiW * 0.40);
      m = mix(m, 0.85 * spk, epiW * 0.40);
    }
    return;
  }
  // Dark hypoechoic core ("stoplight" C5-C7 root) + thin 0.35 mm crisp specular epineurial rim
  float epiRim = exp(-sq(dEdge / 0.24));
  m = 0.55 + 0.20 * vnoise3s(pw3 * 2.0) + 0.45 * sept;
  lamAmp = 0.18 * epiRim * (0.65 + 0.35 * vnoise3s(pw3 * 1.1));
  lamN = nEdge;
  cohW = 0.86;
  if (epiW > 0.02){
    echo = mix(echo, 0.20, epiW * 0.45);
    m = mix(m, 0.90, epiW * 0.45);
  }
}

void evalFascia(vec3 local, vec3 pw3, vec3 beam, vec4 ctx, out float m, out float lamAmp, out vec2 lamN, out float cohW){
  vec2 nEdge = normalize(ctx.yz + vec2(1e-5));
  float f1 = vnoise3s(pw3 * 2.4);
  float f2 = vnoise3s(local * 5.0 + 5.3);
  float lamWave = 0.72 + 0.28 * cos(ctx.x * 16.0 + 2.0 * f1);
  m = (0.78 + 0.36 * f1 + 0.22 * f2) * lamWave;
  lamAmp = 0.24 * (0.72 + 0.28 * f1);
  lamN = nEdge;
  cohW = 0.88;
}

void evalFasciaV5(vec3 local, vec3 pw3, vec3 beam, vec4 ctx, out float m, out float lamAmp, out vec2 lamN, out float cohW){
  float dEdge = ctx.x;
  vec2 nEdge = normalize(ctx.yz + vec2(1e-5));
  vec3 nEdge3 = normalize(nEdge.x * uL + nEdge.y * uD + vec3(1e-5));
  float cosF = abs(dot(nEdge3, beam));
  float specFace = pow(cosF, 2.2);

  float f1 = vnoise3s(pw3 * 0.85);
  float f2 = vnoise3s(local * 2.2 + 5.3);
  float strataPhase = dot(pw3, nEdge3) * 14.0 + 1.8 * f1;
  float lamStrata = 0.5 + 0.5 * cos(strataPhase);
  float faceRim = exp(-sq(max(dEdge - 0.16, 0.0) / 0.30));

  // Separate crisp specular laminar interface from lower-level stratified fibrous bulk
  float bulk = (0.40 + 0.24 * f1 + 0.14 * f2) * (0.48 + 0.52 * lamStrata);
  float interfaceBoost = faceRim * (0.24 + 0.55 * specFace) * (0.78 + 0.22 * f1);
  m = bulk * (0.38 + 0.62 * cosF) + interfaceBoost;
  lamAmp = (0.08 + 0.12 * faceRim) * (0.10 + 0.90 * specFace) * (0.78 + 0.22 * f1);
  lamN = nEdge;
  cohW = mix(0.76, 0.94, faceRim);
}

bool isExternalVesselWall(float idN, float idC, bool isArtery){
  if (sameId(idN, idC)) return false;
  if (!hasId(idN)) return true;
  float vKindN = trow(idN, 4).y;
  bool isThickN = (abs(vKindN - 1.0) < 0.5) || (trow(idN, 1).z >= 1.20);
  if (abs(trow(idN, 0).y - 4.0) < 0.5 && isThickN == isArtery) return false;
  return true;
}

void evalVessel(vec3 local, vec3 pw3, vec3 f, vec3 beam, vec4 ctx, vec2 vUv, vec2 span,
                bool isArtery, float timeSec,
                inout float echo, inout float atten, out float m, out float lamAmp, out vec2 lamN, out float cohW){
  float dEdge = ctx.x;
  vec2 nEdge = normalize(ctx.yz + vec2(1e-5));
  vec3 nEdge3 = normalize(nEdge.x * uL + nEdge.y * uD + vec3(1e-5));
  float cosWall = abs(dot(nEdge3, beam));
  // Stage 3: razor-sharp anterior/posterior intima-media specular walls (pow 3.2, zero bloated circular halos!)
  float wallSpec = pow(cosWall, 3.2);

  float idC = texture(tSlice0, vUv).x;
  float rInnerMm = isArtery ? 0.16 : 0.10;
  float rOuterMm = isArtery ? 0.34 : 0.21;
  vec2 stepIn = (nEdge * rInnerMm * 0.001) / span;
  vec2 stepOut = (nEdge * rOuterMm * 0.001) / span;
  vec2 stepPerp = (vec2(-nEdge.y, nEdge.x) * rInnerMm * 0.001) / span;
  float hitIn = (isExternalVesselWall(texture(tSlice0, clamp(vUv + stepIn, 0.0, 1.0)).x, idC, isArtery) ||
                 isExternalVesselWall(texture(tSlice0, clamp(vUv - stepIn, 0.0, 1.0)).x, idC, isArtery) ||
                 isExternalVesselWall(texture(tSlice0, clamp(vUv + stepPerp, 0.0, 1.0)).x, idC, isArtery) ||
                 isExternalVesselWall(texture(tSlice0, clamp(vUv - stepPerp, 0.0, 1.0)).x, idC, isArtery)) ? 1.0 : 0.0;
  float hitOut = (isExternalVesselWall(texture(tSlice0, clamp(vUv + stepOut, 0.0, 1.0)).x, idC, isArtery) ||
                  isExternalVesselWall(texture(tSlice0, clamp(vUv - stepOut, 0.0, 1.0)).x, idC, isArtery)) ? 1.0 : 0.0;
  float ctxBand = exp(-sq(max(dEdge - 0.14, 0.0) / (isArtery ? 0.22 : 0.14)));
  float wallBand = clamp(max(max(hitIn, 0.48 * hitOut), ctxBand * 0.58), 0.0, 1.0);

  // Dark anechoic lumen on receiver noise floor + faint dynamic erythrocyte Rouleaux backscatter along flow tangent f
  float flowRate = isArtery ? 18.0 : 7.0;
  vec3 flowCoord = local - f * (timeSec * flowRate);
  float rouleaux = 0.45 + 0.55 * vnoise3s(flowCoord * 1.45 + vec3(0.0, 0.0, timeSec * 1.6));
  float lumenEcho = echo * (0.45 + 0.55 * rouleaux);
  float lumenM = 0.45 + 0.55 * rouleaux;

  float wallFiber = 0.72 + 0.28 * vnoise3s(pw3 * 2.2);
  float wallEcho = (isArtery ? 0.195 : 0.115) * (0.04 + 0.96 * wallSpec) * wallFiber;
  echo = mix(lumenEcho, wallEcho, wallBand);
  atten = mix(atten, isArtery ? 0.92 : 0.62, wallBand);
  m = mix(lumenM, 1.02 + 0.28 * wallFiber, wallBand);

  lamAmp = (isArtery ? 0.26 : 0.17) * wallBand * (0.03 + 0.97 * wallSpec) * wallFiber;
  lamN = nEdge;
  cohW = mix(0.20, 0.92, wallBand * wallSpec);
}

void evalNode(vec3 local, vec3 beam, vec4 ctx, out float m, out float lamAmp, out vec2 lamN, out float cohW){
  float dEdge = ctx.x;
  vec2 nEdge = normalize(ctx.yz + vec2(1e-5));
  vec3 nEdge3 = normalize(nEdge.x * uL + nEdge.y * uD + vec3(1e-5));
  float cosC = abs(dot(nEdge3, beam));
  float dHil = length(local) / 2.8;
  float hil = exp(-2.0 * dHil * dHil);
  float capRim = exp(-sq(dEdge / 0.24)) * ((uAcousticsV5 > 0.5) ? (sq(cosC) * (0.45 + 0.55 * vnoise3s(local * 1.7))) : 1.0);
  m = 0.55 + 2.4 * hil * (0.65 + 0.50 * vnoise3s(local * 1.9));
  lamAmp = ((uAcousticsV5 > 0.5) ? 0.10 : 0.16) * capRim + 0.10 * hil;
  lamN = nEdge;
  cohW = 0.68;
}

void evalGland(vec3 local, vec3 beam, vec4 ctx, out float m, out float lamAmp, out vec2 lamN, out float cohW){
  float dEdge = ctx.x;
  vec2 nEdge = normalize(ctx.yz + vec2(1e-5));
  vec3 nEdge3 = normalize(nEdge.x * uL + nEdge.y * uD + vec3(1e-5));
  float cosC = abs(dot(nEdge3, beam));
  float capMod = (uAcousticsV5 > 0.5) ? (pow(cosC, 2.2) * (0.38 + 0.62 * vnoise3s(local * 1.2 + 3.7))) : 1.0;
  float capRim = exp(-sq(dEdge / mix(0.24, 0.42, step(0.5, uAcousticsV5)))) * capMod;
  m = (uAcousticsV5 > 0.5)
    ? (0.76 + 0.34 * vnoise3s(local * 2.4) + 0.22 * vnoise3s(local * 5.8 + 7.4))
    : (0.82 + 0.32 * vnoise3s(local * 2.2) + 0.18 * vnoise3s(local * 5.2 + 7.4));
  lamAmp = ((uAcousticsV5 > 0.5) ? 0.09 : 0.18) * capRim;
  lamN = nEdge;
  cohW = (uAcousticsV5 > 0.5) ? 0.52 : 0.72;
}

void evalBone(vec3 pmm, vec4 ctx, out float m){
  if (uAcousticsV5 > 0.5){
    // Smooth crisp 1.3-2.0 mm specular cortical band (~1.28x peak), cleanly extinguishing internal marrow backscatter
    float cortBand = 1.0 - smoothstep(1.3, 2.0, ctx.x);
    m = mix(0.08, 0.92 + 0.18 * vnoise3s(pmm * 1.4), cortBand);
    return;
  }
  m = 0.85 + 0.30 * vnoise3s(pmm * 2.5);
}

void evalLiver(vec3 local, vec3 pw3, vec3 beam, vec4 ctx,
               out float m, out float lamAmp, out vec2 lamN, out float cohW){
  float dEdge = ctx.x;
  vec2 nEdge = normalize(ctx.yz + vec2(1e-5));
  vec3 nEdge3 = normalize(nEdge.x * uL + nEdge.y * uD + vec3(1e-5));
  float cosCap = abs(dot(nEdge3, beam));
  float capRim = exp(-sq(dEdge / 0.24));

  // Uniform fine granular hepatic echotexture + subtle micro-lobular portal triad stippling & wall glint
  float fine = 0.88 + 0.20 * (vnoise3s(local * 3.6) - 0.5) + 0.14 * (vnoise3s(local * 7.2 + 4.3) - 0.5);
  float macro = 0.94 + 0.14 * vnoise3s(pw3 * 0.26 + 2.1);
  vec3 gPort;
  float portalWall = septumRW(pw3, mat3(1.0), 3.8, 1.6, 0.085, 0.22, gPort);
  float triadStipple = smoothstep(0.76, 0.94, vnoise3s(pw3 * 1.15 + 11.2));
  float glint = clamp(portalWall * 0.75 + triadStipple * 0.45, 0.0, 1.0);

  m = fine * macro + 0.34 * glint;
  float capLam = 0.22 * capRim * (0.20 + 0.80 * pow(cosCap, 1.8));
  float portLam = 0.11 * glint * (0.35 + 0.65 * abs(dot(gPort, beam)));
  lamAmp = max(capLam, portLam);
  lamN = normalize(mix(proj2(gPort), nEdge, smoothstep(0.05, 0.55, capRim)) + vec2(1e-5));
  cohW = mix(0.60, 0.86, max(capRim, glint * 0.5));
}

void evalSpleen(vec3 local, vec3 pw3, vec3 beam, vec4 ctx,
                out float m, out float lamAmp, out vec2 lamN, out float cohW){
  float dEdge = ctx.x;
  vec2 nEdge = normalize(ctx.yz + vec2(1e-5));
  vec3 nEdge3 = normalize(nEdge.x * uL + nEdge.y * uD + vec3(1e-5));
  float cosCap = abs(dot(nEdge3, beam));
  float capRim = exp(-sq(dEdge / 0.22));

  // Tighter homogeneous red-pulp granular backscatter, smoother than liver and brighter than renal cortex
  float pulp = 0.90 + 0.16 * (vnoise3s(local * 4.6) - 0.5) + 0.10 * (vnoise3s(local * 8.8 + 3.7) - 0.5);
  float macro = 0.96 + 0.08 * vnoise3s(pw3 * 0.24 + 5.1);
  m = pulp * macro;
  lamAmp = 0.20 * capRim * (0.18 + 0.82 * pow(cosCap, 1.8));
  lamN = nEdge;
  cohW = mix(0.45, 0.84, capRim);
}

void evalKidney(vec3 local, vec3 pw3, vec3 beam, vec4 ctx,
                inout float echo, inout float atten, out float m, out float lamAmp, out vec2 lamN, out float cohW){
  float dEdge = ctx.x;
  vec2 nEdge = normalize(ctx.yz + vec2(1e-5));
  vec3 nEdge3 = normalize(nEdge.x * uL + nEdge.y * uD + vec3(1e-5));
  float cosCap = abs(dot(nEdge3, beam));
  float capRim = exp(-sq(dEdge / 0.28));

  // Capsular rim -> darker fine-grained cortex -> regularly spaced hypoechoic ovoid medullary pyramids -> bright coarse renal sinus
  vec3 kCoord = vec3(local.x * 1.0, local.y * 0.52, local.z * 1.25);
  float rRad = length(kCoord);
  vec3 uDir = normalize(kCoord + vec3(1e-5));
  vec3 wPyr = worley(uDir * 2.35 + vec3(0.4, 0.7, 0.2));
  float pyramidShell = exp(-sq((rRad - 17.5) / 5.4)) * smoothstep(2.0, 3.6, dEdge);
  float pyramidCore = (1.0 - smoothstep(0.14, 0.44, wPyr.x)) * pyramidShell;
  float sinusW = (1.0 - smoothstep(8.0, 14.2, rRad)) * smoothstep(2.1, 3.6, dEdge);

  float cortexGrain = 0.72 + 0.26 * vnoise3s(local * 3.8) + 0.12 * vnoise3s(local * 7.4 + 2.9);
  float medGrain = 0.34 + 0.16 * vnoise3s(local * 3.0 + 5.1);
  vec3 gSin;
  float sinusSep = septumRW(pw3, mat3(1.0), 1.45, 1.3, 0.16, 0.65, gSin);
  float sinusTex = 1.05 + 0.48 * vnoise3s(pw3 * 1.15) + 0.45 * sinusSep;

  float cortexEcho = echo * 0.88;
  float pyrEcho = 0.022;
  float sinusEcho = 0.195;

  float baseE = mix(cortexEcho, pyrEcho, pyramidCore);
  baseE = mix(baseE, sinusEcho, sinusW);
  echo = mix(baseE, 0.18, capRim * 0.65);

  m = mix(cortexGrain, medGrain, pyramidCore);
  m = mix(m, sinusTex, sinusW);
  m = mix(m, 1.18, capRim * 0.60);
  atten = mix(atten, 0.72, sinusW);

  float sinSpec = 0.22 * sinusW * sinusSep * (0.25 + 0.75 * abs(dot(gSin, beam)));
  lamAmp = max(0.24 * capRim * pow(cosCap, 1.6), sinSpec);
  lamN = normalize(mix(proj2(gSin), nEdge, smoothstep(0.05, 0.55, capRim)) + vec2(1e-5));
  cohW = mix(0.62, 0.88, max(capRim, sinusW * 0.6));
}

void evalPancreas(vec3 local, vec3 pw3, vec3 beam, vec4 ctx,
                  inout float echo, inout float atten, out float m, out float lamAmp, out vec2 lamN, out float cohW){
  float dEdge = ctx.x;
  vec2 nEdge = normalize(ctx.yz + vec2(1e-5));
  vec3 nEdge3 = normalize(nEdge.x * uL + nEdge.y * uD + vec3(1e-5));
  float cosCap = abs(dot(nEdge3, beam));
  float capRim = exp(-sq(dEdge / 0.28));

  // Coarse granular hyperechoic lobular texture (brighter than liver) + central pancreatic duct suggestion
  vec3 gPan;
  float lob = septumRW(pw3, mat3(1.0), 1.85, 1.4, 0.14, 0.58, gPan);
  float coarse = 0.92 + 0.34 * vnoise3s(local * 1.9) + 0.22 * vnoise3s(local * 4.2 + 9.1);
  m = coarse + 0.42 * lob;

  float rDuct = length(vec2(local.y, local.z)) + 0.35 * (vnoise3s(pw3 * 0.22) - 0.5);
  float ductIn = smoothstep(2.0, 3.4, dEdge);
  float ductLumen = (1.0 - smoothstep(0.65, 1.05, rDuct)) * ductIn;
  float ductWall = exp(-sq((rDuct - 1.25) / 0.32)) * ductIn;

  echo = mix(echo, 0.002, ductLumen);
  m = mix(m, 0.30, ductLumen);
  atten = mix(atten, 0.06, ductLumen);

  float dWallLam = 0.22 * ductWall * (0.30 + 0.70 * abs(dot(normalize(vec3(0.0, local.y, local.z) + vec3(1e-5)), beam)));
  lamAmp = max(max(0.16 * capRim * pow(cosCap, 1.6), 0.12 * lob), dWallLam);
  lamN = normalize(mix(proj2(gPan), nEdge, smoothstep(0.05, 0.55, capRim)) + vec2(1e-5));
  cohW = mix(0.64, 0.86, max(capRim, ductWall));
}

void evalFluidViscus(vec3 local, vec3 beam, vec4 ctx, bool isPureNestedLumen,
                     inout float echo, inout float atten, out float m, out float lamAmp, out vec2 lamN, out float cohW){
  float dEdge = ctx.x;
  vec2 nEdge = normalize(ctx.yz + vec2(1e-5));
  vec3 nEdge3 = normalize(nEdge.x * uL + nEdge.y * uD + vec3(1e-5));
  float cosWall = abs(dot(nEdge3, beam));
  float wallSpec = pow(cosWall, 2.2);
  float wallBand = isPureNestedLumen ? 0.0 : exp(-sq(max(dEdge - 0.14, 0.0) / 0.24));

  // Clean anechoic fluid lumen with negligible internal noise + crisp specular thin-wall echo
  float fluidM = 0.45 + 0.25 * vnoise3s(local * 1.6);
  echo = mix(0.0005, 0.195 * (0.24 + 0.76 * wallSpec), wallBand);
  atten = mix(0.03, 0.82, wallBand);
  m = mix(fluidM, 1.18, wallBand);
  lamAmp = 0.26 * wallBand * (0.14 + 0.86 * wallSpec);
  lamN = nEdge;
  cohW = mix(0.20, 0.92, wallBand);
}

void evalBowelGas(vec3 local, vec3 pw3, vec3 beam, vec4 ctx,
                  inout float echo, inout float atten, out float m, out float lamAmp, out vec2 lamN, out float cohW){
  float dEdge = ctx.x;
  vec2 nEdge = normalize(ctx.yz + vec2(1e-5));
  vec3 nEdge3 = normalize(nEdge.x * uL + nEdge.y * uD + vec3(1e-5));
  float cosWall = abs(dot(nEdge3, beam));
  float wallSpec = sq(cosWall);

  // Undulating layered gut wall (serosa -> hypoechoic muscularis -> echogenic submucosa -> luminal air interface)
  float fold = 0.5 + 0.5 * cos(dot(pw3, vec3(0.45, 0.55, 0.35)) * 1.15 + 2.4 * vnoise3s(pw3 * 0.24));
  float dMod = max(0.0, dEdge + 0.22 * (fold - 0.5));
  float serosa = exp(-sq(dMod / 0.24));
  float muscularis = exp(-sq((dMod - 0.72) / 0.32));
  float submucosa = exp(-sq((dMod - 1.48) / 0.34));
  float gasIf = exp(-sq((dMod - 2.12) / 0.34));
  float gasCore = smoothstep(2.05, 2.65, dMod);

  float wallEcho = 0.16 * serosa + 0.022 * muscularis + 0.18 * submucosa + 0.29 * gasIf;
  float coreEcho = 0.055 * (0.45 + 0.55 * vnoise3s(pw3 * 1.8));
  echo = mix(max(wallEcho, 0.022), coreEcho, gasCore);
  m = (0.75 + 0.45 * vnoise3s(pw3 * 2.4)) * (0.40 + 0.60 * cosWall);
  m = mix(m, 1.38 * (0.55 + 0.45 * fold), clamp(submucosa + gasIf, 0.0, 1.0));
  atten = mix(0.85, 1.25, gasCore);

  float wallLam = (0.18 * serosa + 0.24 * submucosa + 0.40 * gasIf) * (0.28 + 0.72 * wallSpec);
  lamAmp = mix(wallLam, 0.08 * fold, gasCore * 0.6);
  lamN = nEdge;
  cohW = mix(0.68, 0.92, clamp(serosa + gasIf, 0.0, 1.0));
}

void evalMyocardium(vec3 local, vec3 pw3, vec3 f, vec3 beam, vec4 ctx,
                    out float m, out float lamAmp, out vec2 lamN, out float cohW){
  float dEdge = ctx.x;
  vec2 nEdge = normalize(ctx.yz + vec2(1e-5));
  vec3 nEdge3 = normalize(nEdge.x * uL + nEdge.y * uD + vec3(1e-5));
  float cosWall = abs(dot(nEdge3, beam));
  float wallSpec = pow(cosWall, 2.2);
  float wallRim = exp(-sq(dEdge / 0.28));

  // Helical striated cardiac myofibre anisotropy + specular endocardial/pericardial boundaries
  float helixAng = 1.05 * clamp(dEdge / 4.0, 0.0, 1.0) - 0.52;
  vec3 tHelix = normalize(cross(nEdge3, f) + vec3(1e-5));
  vec3 fHelix = normalize(cos(helixAng) * f + sin(helixAng) * tHelix + vec3(1e-5));
  float cosFibBeam = abs(dot(fHelix, beam));
  float sinFibBeam = sqrt(max(1.0 - cosFibBeam * cosFibBeam, 0.0));
  float fibAnis = mix(0.42, 1.28, sq(sinFibBeam));

  vec3 gM;
  float myofib = septumRW(pw3, fibreFrame(fHelix), 0.78, 4.2, 0.11, 0.55, gM);
  m = (0.68 + 0.52 * myofib + 0.20 * vnoise3s(local * 2.8)) * fibAnis;
  m = mix(m, 1.25 * (0.45 + 0.55 * wallSpec), wallRim * 0.65);

  lamAmp = max(0.15 * myofib * pow(sinFibBeam, 1.8), 0.26 * wallRim * (0.15 + 0.85 * wallSpec));
  lamN = normalize(mix(proj2(gM), nEdge, smoothstep(0.08, 0.68, wallRim)) + vec2(1e-5));
  cohW = mix(0.68, 0.90, wallRim);
}

void evalBrain(vec3 pmm, vec3 local, vec3 pw3, vec3 beam, vec4 ctx,
               inout float echo, out float m, out float lamAmp, out vec2 lamN, out float cohW){
  float dEdge = ctx.x;
  vec2 nEdge = normalize(ctx.yz + vec2(1e-5));
  vec3 nEdge3 = normalize(nEdge.x * uL + nEdge.y * uD + vec3(1e-5));
  float cosPia = abs(dot(nEdge3, beam));
  float piaRim = exp(-sq(dEdge / 0.28));

  // Folded gyral cortical-grey / subcortical-white differentiation + bright midline falx/tentorium reflections
  vec3 qGyr = pmm * 0.085 + 1.35 * (vnoise3v(pmm * 0.045) - 0.5);
  float gFold = abs(2.0 * vnoise3s(qGyr) - 1.0);
  float sulcusEcho = pow(clamp(1.0 - gFold, 0.0, 1.0), 6.5);
  float cortexBand = clamp(1.0 - smoothstep(0.25, 0.72, gFold) + exp(-sq(dEdge / 2.8)) * 0.65, 0.0, 1.0);
  float whiteMatter = 1.0 - cortexBand;

  float midlineW = exp(-sq(pmm.x / 1.15));
  float parench = mix(0.68 + 0.16 * vnoise3s(local * 3.0), 0.98 + 0.20 * vnoise3s(local * 2.4 + 4.1), whiteMatter);
  m = parench + 0.65 * sulcusEcho + 0.85 * midlineW;
  echo = mix(echo, 0.20, clamp(max(sulcusEcho * 0.55, midlineW * 0.75), 0.0, 1.0));

  float falxLam = 0.28 * midlineW * (0.30 + 0.70 * abs(dot(uL, beam)));
  float sulcLam = 0.16 * sulcusEcho;
  lamAmp = max(max(0.18 * piaRim * pow(cosPia, 1.6), sulcLam), falxLam);
  vec2 midN = proj2(vec3(1.0, 0.0, 0.0));
  lamN = normalize(mix(nEdge, midN, smoothstep(0.15, 0.80, midlineW)) + vec2(1e-5));
  cohW = mix(0.58, 0.90, max(piaRim, midlineW));
}

void evalSkin(float dMm, vec3 pmm, inout float echo, inout float m, inout float atten,
              inout float lamAmp, inout vec2 lamN, inout float cohW){
  if (uAcousticsV5 > 0.5){
    if (dMm >= 2.6) return;
    // Crisp 1.0-1.6 mm undulating dermis band (mottled fibrous echo, not a laser-straight horizontal bar)
    float und = 0.42 * (vnoise3s(pmm * 0.42 + 2.7) - 0.5);
    float dEff = max(0.0, dMm + und);
    float wDerm = 1.0 - smoothstep(1.0, 1.6, dEff);
    float wSub = (1.0 - wDerm) * (1.0 - smoothstep(1.6, 2.5, dEff));
    float dermTex = 0.64 + 0.48 * vnoise3s(pmm * 2.4) + 0.24 * vnoise3s(pmm * 5.2 + 4.1);
    float epiLine = exp(-sq(dEff / 0.38)) * (0.55 + 0.45 * vnoise3s(pmm * 1.4 + 1.9));
    echo = mix(echo, 0.110 + 0.055 * epiLine, wDerm);
    echo = mix(echo, 0.050 + 0.025 * vnoise3s(pmm * 1.4), wSub * 0.65);
    m = mix(m, dermTex, wDerm);
    atten = mix(atten, 0.92, wDerm);
    float slopeX = 0.62 * (vnoise3s(pmm * 0.48 + 3.1) - 0.5);
    vec2 skinN = normalize(vec2(slopeX, 1.0));
    float rim = (0.09 * wDerm + 0.14 * epiLine) * (0.56 + 0.44 * vnoise3s(pmm * 1.4));
    lamAmp = max(lamAmp, rim);
    lamN = normalize(mix(lamN, skinN, wDerm + 0.45 * wSub) + vec2(1e-5));
    cohW = max(cohW, 0.62 * wDerm);
    return;
  }
  if (dMm >= 2.2) return;
  float wDerm = 1.0 - smoothstep(0.45, 0.90, dMm);
  float wSub = (1.0 - wDerm) * (1.0 - smoothstep(1.25, 2.2, dMm));
  float lam = 0.5 + 0.5 * cos(dMm * 5.6 + 1.8 * vnoise3s(pmm * 0.45));
  echo = mix(echo, 0.13, wDerm);
  echo = mix(echo, 0.055 + 0.045 * lam, wSub * 0.75);
  m = mix(m, 0.86 + 0.32 * vnoise3s(pmm * 2.8), wDerm);
  atten = mix(atten, 0.88, wDerm);
  float skinRim = exp(-sq((dMm - 0.55) / 0.35));
  lamAmp = max(lamAmp, 0.22 * (0.4 * wDerm + 0.6 * skinRim));
  lamN = normalize(mix(lamN, vec2(0.0, 1.0), wDerm + 0.6 * wSub) + vec2(1e-5));
  cohW = max(cohW, 0.78 * (wDerm + wSub));
}

void main(){
  vec2 span = max(uLM.yw - uLM.xz, vec2(1e-5));
  vec2 uv = mix(uLM.xz, uLM.yw, vUv);
  vec2 b2 = uConvex > 0.5 ? normalize(uv - vec2(0.0, -uR0) + vec2(1e-6)) : vec2(0.0, 1.0);
  vec3 beam = normalize(b2.x * uL + b2.y * uD);

  vec4 sl0 = texture(tSlice0, vUv);
  vec4 sl1 = texture(tSlice1, vUv);
  vec4 sm0 = texture(tSmooth0, vUv);
  vec4 sm1 = texture(tSmooth1, vUv);
  vec4 ctx = texture(tContext, vUv);

  float id = sl0.x;
  float nCode = sl0.z;
  float tendon = sl0.w;
  vec3 f = normalize(sl1.xyz + vec3(1e-6));

  vec4 t0 = trow(id, 0), t1 = trow(id, 1), t3 = trow(id, 3);
  float echo = t0.x, model = t0.y, cell = t0.z, elong = t0.w;
  float atten = t1.x;

  vec3 pw = (abs(model - 5.0) > 0.5) ? inverseDeformWorld(uO + uv.x * uL + uv.y * uD) : (uO + uv.x * uL + uv.y * uD);
  if (abs(uRespExcursionM) > 1e-6){
    float respShiftY = (uRespExcursionM < 0.0 ? uRespExcursionM : -uRespExcursionM) * modelRespWeight(model);
    pw.y -= respShiftY;
  }
  vec3 pmm = pw * 1000.0;

  bool isArtNerve = (hasId(id) && model == 0.0 && t1.z == 0.0);
  vec3 local = isArtNerve ? pmm : (pmm - t3.xyz * 1000.0);
  float perp = max(1.0 - abs(dot(beam, f)), 0.0);

  float tw = (model == 1.0) ? smoothstep(0.35, 0.7, tendon) : 0.0;
  float epiW = (nCode > 0.5) ? clamp(1.0 - smoothstep(0.42, 0.92, sm0.y), 0.0, 1.0) : 0.0;
  float m = 1.0;
  float lamAmp = 0.0;
  vec2 lamN = vec2(0.0, 1.0);
  float cohW = 0.0;
  bool isV5 = uAcousticsV5 > 0.5;

  if (model == 0.0){
    vec3 pw3 = warp3(local);
    if (isArtNerve){
      evalNerve(local, pw3, f, beam, ctx, 0.42, 14.0, 0.0, 0.85, perp, echo, m, lamAmp, lamN, cohW);
      echo = 0.132;
    } else {
      evalFat(local, pw3, beam, ctx, m, lamAmp, lamN, cohW);
    }
  } else if (model == 1.0){
    vec3 pw3 = warp3(local);
    if (isV5){
      evalMuscleV5(local, pw3, f, beam, ctx, cell, elong, perp, tw, echo, atten, m, lamAmp, lamN, cohW);
    } else {
      evalMuscle(local, pw3, f, ctx, cell, elong, perp, tw, echo, atten, m, lamAmp, lamN, cohW);
    }
  } else if (model == 2.0){
    evalFibrous(local, warp3(local), f, beam, ctx, cell, elong, perp, echo, m, lamAmp, lamN, cohW);
  } else if (model == 3.0){
    vec3 pw3 = warp3(local);
    evalNerve(local, pw3, f, beam, ctx, cell, elong, epiW, t1.z, perp, echo, m, lamAmp, lamN, cohW);
  } else if (model == 4.0){
    if (isV5){
      vec4 t4 = trow(id, 4);
      bool isThickWall = (abs(t4.y - 1.0) < 0.5) || (t1.z >= 1.20);
      evalVessel(local, warp3(local), f, beam, ctx, vUv, span, isThickWall, uTime, echo, atten, m, lamAmp, lamN, cohW);
    }
  } else if (model == 5.0){
    evalBone(pmm, ctx, m);
  } else if (model == 7.0){
    if (isV5){
      // Smooth uniform hypoechoic hyaline cartilage cap (0.8-2.2 mm) + subtle specular perichondrium
      vec2 nEdge = normalize(ctx.yz + vec2(1e-5));
      vec3 nEdge3 = normalize(nEdge.x * uL + nEdge.y * uD + vec3(1e-5));
      float cosC = abs(dot(nEdge3, beam));
      float capBand = 1.0 - smoothstep(0.8, 2.2, ctx.x);
      float perichond = exp(-sq(ctx.x / 0.28)) * pow(cosC, 2.8);
      m = mix(0.22 + 0.08 * vnoise3s(local * 2.4), 0.34 + 0.10 * vnoise3s(local * 2.0), capBand);
      lamAmp = 0.14 * perichond;
      lamN = nEdge;
      cohW = 0.72 * perichond;
    } else {
      m = 0.75 + 0.45 * septum(local, f, 0.6, 2.0, 0.2);
    }
  } else if (model == 9.0){
    evalNode(local, beam, ctx, m, lamAmp, lamN, cohW);
  } else if (model == 10.0 || model == 11.0){
    m = 1.0;
  } else if (model == 12.0){
    evalGland(local, beam, ctx, m, lamAmp, lamN, cohW);
  } else if (model == 13.0){
    vec3 pw3 = warp3(local);
    evalRoot(local, pw3, f, beam, ctx, cell, elong, epiW, echo, m, lamAmp, lamN, cohW);
  } else if (model == 14.0){
    if (isV5){
      evalFasciaV5(local, warp3(local), beam, ctx, m, lamAmp, lamN, cohW);
    } else {
      evalFascia(local, warp3(local), beam, ctx, m, lamAmp, lamN, cohW);
    }
  } else if (model == 15.0){
    evalLiver(local, warp3(local), beam, ctx, m, lamAmp, lamN, cohW);
  } else if (model == 16.0){
    evalSpleen(local, warp3(local), beam, ctx, m, lamAmp, lamN, cohW);
  } else if (model == 17.0){
    evalKidney(local, warp3(local), beam, ctx, echo, atten, m, lamAmp, lamN, cohW);
  } else if (model == 18.0){
    evalPancreas(local, warp3(local), beam, ctx, echo, atten, m, lamAmp, lamN, cohW);
  } else if (model == 19.0){
    // Matches bladder_lumen & gallbladder_lumen (bgain=1.18, z=1.49) without affecting other fluid viscera
    bool isPureNestedLumen = (t1.z < 1.20 && t1.y < 1.495);
    evalFluidViscus(local, beam, ctx, isPureNestedLumen, echo, atten, m, lamAmp, lamN, cohW);
  } else if (model == 20.0){
    evalBowelGas(local, warp3(local), beam, ctx, echo, atten, m, lamAmp, lamN, cohW);
  } else if (model == 21.0){
    evalMyocardium(local, warp3(local), f, beam, ctx, m, lamAmp, lamN, cohW);
  } else if (model == 22.0){
    evalBrain(pmm, local, warp3(local), beam, ctx, echo, m, lamAmp, lamN, cohW);
  }

  // Subtle paraneural connective halo around peripheral nerves/trunks/cords (never around C5-C7 roots)
  if (model == 0.0 || (model == 1.0 && tw < 0.2)){
    float off = 2.0 / float(${SLICE_SIZE});
    float pN = 0.50 * sm0.z + 0.125 * (
      texture(tSmooth0, vUv + vec2(off, 0.0)).z + texture(tSmooth0, vUv - vec2(off, 0.0)).z +
      texture(tSmooth0, vUv + vec2(0.0, off)).z + texture(tSmooth0, vUv - vec2(0.0, off)).z
    );
    if (pN > 0.02){
      float shW = smoothstep(0.05, 0.48, pN) * (model == 0.0 ? (isV5 ? 0.52 : 0.68) : (isV5 ? 0.34 : 0.45));
      float shTex = isV5 ? (0.62 + 0.44 * vnoise3s(warp3(local) * 2.5)) : (0.76 + 0.40 * vnoise3s(warp3(local) * 2.5));
      echo = mix(echo, isV5 ? 0.145 : 0.16, shW);
      m = mix(m, shTex, shW);
      lamAmp = max(lamAmp, (isV5 ? 0.12 : 0.16) * shW);
      lamN = normalize(mix(lamN, normalize(ctx.yz + vec2(1e-5)), shW) + vec2(1e-5));
      cohW = max(cohW, (isV5 ? 0.60 : 0.72) * shW);
    }
  }

  // Superficial epidermis/dermis (0..2.6 mm below transducer footprint)
  float dist = (uConvex > 0.5) ? (length(vec2(uv.x, uv.y + uR0)) - uR0) : uv.y;
  evalSkin(dist * 1000.0, pmm, echo, m, atten, lamAmp, lamN, cohW);

  float baseAmp = echo * m;
  bool inInj = false;
  if (uInjOn > 0.5){
    vec2 q = (uv - uInjC) / max(uInjR, vec2(1e-4));
    inInj = dot(q, q) < 1.0;
  }
  if (inInj){
    baseAmp = 0.001;
    atten = 0.05;
    lamAmp = 0.0;
    cohW = 0.0;
  } else if (sm1.w > 0.01 && abs(model - 10.0) > 0.5 && abs(model - 11.0) > 0.5){
    float elevMix = (abs(model - 3.0) < 0.5 || abs(model - 13.0) < 0.5) ? (sm1.w * 0.15) : (sm1.w * 0.55);
    baseAmp = mix(baseAmp, sm1.x * 0.85, elevMix);
    atten = mix(atten, sm1.y, elevMix);
  }

  // Isotropic 3x3 Scharr grad(lnZ) in 1/mm at 1.15-texel step (smooth rotationally invariant normals, FP16-safe)
  float txStep = 1.15 / float(${SLICE_SIZE});
  float du_mm = 1.15 * (uLM.y - uLM.x) / float(${SLICE_SIZE}) * 1000.0;
  float dv_mm = 1.15 * (uLM.w - uLM.z) / float(${SLICE_SIZE}) * 1000.0;
  float zTL = texture(tSmooth0, vUv + vec2(-txStep,  txStep)).x;
  float zU  = texture(tSmooth0, vUv + vec2(   0.0,  txStep)).x;
  float zTR = texture(tSmooth0, vUv + vec2( txStep,  txStep)).x;
  float zL  = texture(tSmooth0, vUv + vec2(-txStep,    0.0)).x;
  float zR  = texture(tSmooth0, vUv + vec2( txStep,    0.0)).x;
  float zBL = texture(tSmooth0, vUv + vec2(-txStep, -txStep)).x;
  float zD  = texture(tSmooth0, vUv + vec2(   0.0, -txStep)).x;
  float zBR = texture(tSmooth0, vUv + vec2( txStep, -txStep)).x;
  float gx_mm = ((3.0 * zTR + 10.0 * zR + 3.0 * zBR) - (3.0 * zTL + 10.0 * zL + 3.0 * zBL)) / max(32.0 * du_mm, 1e-4);
  float gy_mm = ((3.0 * zTL + 10.0 * zU + 3.0 * zTR) - (3.0 * zBL + 10.0 * zD + 3.0 * zBR)) / max(32.0 * dv_mm, 1e-4);

  // 3x3 neighborhood interface specular params
  float bg_if = 0.0, dif_if = 1.0, sp_if = 1.0;
  bool hasInjEdge = false;
  bool hasHardIf = false;
  ivec2 ip = ivec2(clamp(floor(vUv * float(${SLICE_SIZE})), 0.0, float(${SLICE_SIZE - 1})));
  for (int dy = -1; dy <= 1; dy++) for (int dx = -1; dx <= 1; dx++){
    ivec2 np = clamp(ip + ivec2(dx, dy), ivec2(0), ivec2(${SLICE_SIZE - 1}));
    vec4 s0n = texelFetch(tSlice0, np, 0);
    vec4 s1n = texelFetch(tSlice1, np, 0);
    vec4 t1n = trow(s0n.x, 1);
    float mdn = s1n.w;
    if (abs(mdn - 8.0) < 0.5) hasInjEdge = true;
    if (abs(mdn - 4.0) < 0.5 || abs(mdn - 5.0) < 0.5 || abs(mdn - 10.0) < 0.5 ||
        abs(mdn - 11.0) < 0.5 || abs(mdn - 14.0) < 0.5 || abs(mdn - 20.0) < 0.5) hasHardIf = true;
    if (t1n.z > 0.01){
      bg_if = max(bg_if, t1n.z);
      dif_if = min(dif_if, t1n.w);
      sp_if = max(sp_if, trow(s0n.x, 2).w);
    }
  }
  if (bg_if < 0.01){ bg_if = isV5 ? 0.52 : 0.90; dif_if = isV5 ? 0.06 : 0.14; sp_if = isV5 ? 2.4 : 2.0; }
  if (isV5 && !hasHardIf && !hasInjEdge){
    // Stage 3: break up uniform CAD outlines on muscles/organs into organic speckle-modulated fibroadipose interfaces
    float patchMod = 0.24 + 0.78 * smoothstep(0.22, 0.88, vnoise3s(pmm * 0.42 + 9.3))
                                 * (0.48 + 0.52 * vnoise3s(pmm * 1.15 + 3.1));
    bg_if *= patchMod * 0.72;
    dif_if *= 0.45;
    sp_if = max(sp_if, 2.4);
  }
  if (hasInjEdge){ bg_if = max(bg_if, 1.30); dif_if = max(dif_if, 0.22); sp_if = max(sp_if, 2.0); }

  float lungAir = (abs(model - 10.0) < 0.5) ? 1.0 : ((abs(model - 11.0) < 0.5) ? 0.5 : 0.0);
  o0 = vec4(baseAmp, atten, gx_mm, gy_mm);
  o1 = vec4(bg_if, dif_if, sp_if, lungAir);
  o2 = vec4(lamAmp, lamN.x, lamN.y, cohW);
}`;

const PLEURA_FS = COMMON + /* glsl */ `
uniform sampler2D tSmooth0, tSmooth1, tSlice1, tPlaneField0;
uniform vec4 uLM;
uniform float uAngleSteers[7];
uniform int uAngleCount;
in vec2 vUv; out vec4 oc;
float steerForRow(int row){
  if (row == 0) return uAngleSteers[0];
  if (row == 1) return uAngleSteers[1];
  if (row == 2) return uAngleSteers[2];
  if (row == 3) return uAngleSteers[3];
  if (row == 4) return uAngleSteers[4];
  if (row == 5) return uAngleSteers[5];
  return uAngleSteers[6];
}
void main(){
  int line = int(gl_FragCoord.x);
  int row = int(gl_FragCoord.y);
  if (row < 0 || row >= uAngleCount || row >= 7){
    oc = vec4(0.0, 0.0, 0.0, 0.0);
    return;
  }
  float steer = steerForRow(row);
  float s = (float(line) + 0.5) / float(${NL});
  float rMax = (uConvex > 0.5)
    ? (sqrt(max(sq(uR0 + uDepth) - sq(uR0 * sin(steer)), 1e-8)) - uR0 * cos(steer))
    : (uDepth / max(cos(steer), 0.5));
  vec2 b2;
  if (uConvex > 0.5){
    float psi = (s - 0.5) * 2.0 * uTheta + steer;
    b2 = vec2(sin(psi), cos(psi));
  } else {
    b2 = vec2(sin(steer), cos(steer));
  }
  int boneSteps = 0;
  float prevAir = 0.0, prevR = 0.0;
  for (int j = 0; j < ${NS}; j++){
    float r = (float(j) + 0.5) / float(${NS}) * rMax;
    vec2 uv;
    if (uConvex > 0.5){
      float th0 = (s - 0.5) * 2.0 * uTheta;
      float psi = th0 + steer;
      uv = vec2(uR0 * sin(th0) + r * sin(psi), uR0 * cos(th0) - uR0 + r * cos(psi));
    } else {
      uv = vec2((s - 0.5) * uWidth + r * sin(steer), r * cos(steer));
    }
    vec2 uvLM = (uv - uLM.xz) / (uLM.yw - uLM.xz);
    bool inLM = uvLM.x >= 0.0 && uvLM.x <= 1.0 && uvLM.y >= 0.0 && uvLM.y <= 1.0;
    float bone = inLM ? texture(tSmooth1, uvLM).z : 0.0;
    if (bone > 0.55){
      boneSteps++;
      if (boneSteps >= 3) break;
    }
    float air = inLM ? texture(tSmooth0, uvLM).w : 0.0;
    if (prevAir < 0.50 && air >= 0.50 && inLM){
      float frac = clamp((0.50 - prevAir) / max(air - prevAir, 1e-4), 0.0, 1.0);
      float d_p = mix(prevR, r, frac);
      vec2 uvDp;
      if (uConvex > 0.5){
        float th0 = (s - 0.5) * 2.0 * uTheta;
        float psi = th0 + steer;
        uvDp = vec2(uR0 * sin(th0) + d_p * sin(psi), uR0 * cos(th0) - uR0 + d_p * cos(psi));
      } else {
        uvDp = vec2((s - 0.5) * uWidth + d_p * sin(steer), d_p * cos(steer));
      }
      vec2 uvCross = (uvDp - uLM.xz) / (uLM.yw - uLM.xz);
      vec2 g = texture(tPlaneField0, uvCross).zw;
      float gMag = length(g);
      float cosP = gMag > 1e-4 ? abs(dot(g / gMag, b2)) : 0.70;
      float rIn = d_p + 0.0008;
      vec2 uvInP;
      if (uConvex > 0.5){
        float th0 = (s - 0.5) * 2.0 * uTheta;
        float psi = th0 + steer;
        uvInP = vec2(uR0 * sin(th0) + rIn * sin(psi), uR0 * cos(th0) - uR0 + rIn * cos(psi));
      } else {
        uvInP = vec2((s - 0.5) * uWidth + rIn * sin(steer), rIn * cos(steer));
      }
      vec2 uvIn = (uvInP - uLM.xz) / (uLM.yw - uLM.xz);
      float mdIn = (uvIn.x >= 0.0 && uvIn.x <= 1.0 && uvIn.y >= 0.0 && uvIn.y <= 1.0)
        ? texture(tSlice1, uvIn).w : texture(tSlice1, uvCross).w;
      float isTrach = abs(mdIn - 11.0) < 0.5 ? 1.0 : 0.0;
      oc = vec4(d_p, cosP, isTrach, 1.0);
      return;
    }
    prevAir = air;
    prevR = r;
  }
  oc = vec4(0.0, 0.0, 0.0, 0.0);
}`;

const SCATTER_FS = COMMON + NOISE_GLSL + /* glsl */ `
uniform sampler2D tSlice0, tSlice1, tSmooth0, tContext, tPlaneField0, tPlaneField1, tPlaneField2, tPleura, tTissue;
uniform sampler2D tSheetA0, tSheetA1, tSheetB0, tSheetB1;
uniform float uHasSheets;
uniform int uAngleIdx;
uniform vec4 uLM;
uniform float uNeedleOn, uIfGain, uTime, uScatCell, uRandomSeed;
uniform vec2 uNeedleA, uNeedleB;
in vec2 vUv;
layout(location = 0) out vec4 o0; // sc.x, sc.y, atten, sc_spec
layout(location = 1) out vec4 o1; // id, tendon, ifLoss_dB, model

vec4 trow(float rawId, int row){
  int id = decodeIdInt(rawId);
  return texelFetch(tTissue, ivec2(id & 1023, row * 4 + (id >> 10)), 0);
}

void main(){
  int line = int(gl_FragCoord.x);
  float s = (float(line) + 0.5) / float(${NL});
  float rMax = rayMaxDepth();
  float r = vUv.y * rMax;
  float dr = rMax / float(${NS});
  float dr_mm = dr * 1000.0;
  vec2 uv = planeFromBeam(s, r);
  vec2 b2 = beamDir2(s);

  vec2 uvLM = (uv - uLM.xz) / (uLM.yw - uLM.xz);
  bool inLM = uvLM.x >= 0.0 && uvLM.x <= 1.0 && uvLM.y >= 0.0 && uvLM.y <= 1.0;
  vec4 sl0 = inLM ? texture(tSlice0, uvLM) : vec4(0.0);
  vec4 sl1 = inLM ? texture(tSlice1, uvLM) : vec4(0.0);
  vec4 sm0 = inLM ? texture(tSmooth0, uvLM) : vec4(0.0);
  vec4 ctx = inLM ? texture(tContext, uvLM) : vec4(4.0, 0.0, 1.0, 0.0);
  vec4 pf0 = inLM ? texture(tPlaneField0, uvLM) : vec4(0.032, 0.62, 0.0, 0.0);
  vec4 pf1 = inLM ? texture(tPlaneField1, uvLM) : vec4(0.90, 0.14, 2.0, 0.0);
  vec4 pf2 = inLM ? texture(tPlaneField2, uvLM) : vec4(0.0, 0.0, 1.0, 0.0);

  float baseAmp = pf0.x;
  float atten = pf0.y;
  float md = sl1.w;

  vec3 pw = (abs(md - 5.0) > 0.5) ? inverseDeformWorld(uO + uv.x * uL + uv.y * uD) : (uO + uv.x * uL + uv.y * uD);
  if (abs(uRespExcursionM) > 1e-6){
    float respShiftY = (uRespExcursionM < 0.0 ? uRespExcursionM : -uRespExcursionM) * modelRespWeight(md);
    pw.y -= respShiftY;
  }
  vec3 pmm = pw * 1000.0;

  bool isHybrid = (uAcousticsMode > 1.5 && uAcousticsMode < 2.5);
  bool isIQ = (uAcousticsMode > 2.5);
  bool isPhys = (uAcousticsMode > 1.5);

  vec4 phys0 = tphys(sl0.x, 0); // rho, c, z, alpha0
  vec4 phys1 = tphys(sl0.x, 1); // attenN, eta, neff, gamma
  float cLocal = isPhys ? clamp(phys0.y, 1300.0, 3500.0) : 1540.0;
  float fatEstCm = 0.0;
  float fatPhase = 0.0;
  float fcLocal = uFreq;

  // Coherent-IQ Snell lateral beam deflection & fat phase-aberration screen
  if (isIQ && inLM){
    vec2 lat2 = vec2(b2.y, -b2.x);
    vec2 uvL = clamp((uv + lat2 * 0.0012 - uLM.xz) / max(uLM.yw - uLM.xz, vec2(1e-5)), 0.0, 1.0);
    vec2 uvR = clamp((uv - lat2 * 0.0012 - uLM.xz) / max(uLM.yw - uLM.xz, vec2(1e-5)), 0.0, 1.0);
    float cL = clamp(tphys(texture(tSlice0, uvL).x, 0).y, 1350.0, 1900.0);
    float cR = clamp(tphys(texture(tSlice0, uvR).x, 0).y, 1350.0, 1900.0);
    float cGrad = clamp((cL - cR) / max(0.5 * (cL + cR), 100.0), -0.35, 0.35);
    float duSnell = cGrad * r * 0.085;
    if (abs(duSnell) > 1e-6){
      vec2 uvSnell = clamp((uv + lat2 * duSnell - uLM.xz) / max(uLM.yw - uLM.xz, vec2(1e-5)), 0.0, 1.0);
      vec4 slSn = texture(tSlice0, uvSnell);
      vec4 sl1Sn = texture(tSlice1, uvSnell);
      if (abs(sl1Sn.w - 5.0) > 0.5 && abs(sl1Sn.w - 10.0) > 0.5 && abs(sl1Sn.w - 11.0) > 0.5){
        sl0 = slSn;
        sl1 = sl1Sn;
        md = sl1.w;
        pf0 = texture(tPlaneField0, uvSnell);
        pf1 = texture(tPlaneField1, uvSnell);
        pf2 = texture(tPlaneField2, uvSnell);
        baseAmp = pf0.x;
        atten = pf0.y;
        phys0 = tphys(sl0.x, 0);
        phys1 = tphys(sl0.x, 1);
        cLocal = clamp(phys0.y, 1300.0, 3500.0);
      }
    }
    // Cheap 3-tap subcutaneous fat path estimate for coherent phase screen
    float fHits = 0.0;
    for (int fi = 0; fi < 3; fi++){
      float frac = (fi == 0) ? 0.15 : ((fi == 1) ? 0.40 : 0.70);
      vec2 uvF = (planeFromBeam(s, r * frac) - uLM.xz) / max(uLM.yw - uLM.xz, vec2(1e-5));
      if (uvF.x >= 0.0 && uvF.x <= 1.0 && uvF.y >= 0.0 && uvF.y <= 1.0){
        if (abs(texture(tSlice1, uvF).w - 0.0) < 0.5) fHits += 1.0;
      }
    }
    fatEstCm = (fHits / 3.0) * r * 100.0;
    fatPhase = fatEstCm * (uFreq / 10.0) * (vnoise3s(vec3(s * 28.0, 0.3, floor(uRandomSeed + 0.5) * 0.17 + 1.1)) - 0.5) * 1.45;
    fcLocal = evalDownshiftFc(uFreq, uBandwidthFrac, 0.55 * r * 100.0);
  } else if (isHybrid){
    fcLocal = evalDownshiftFc(uFreq, uBandwidthFrac, 0.55 * r * 100.0);
  }
  // Chirp-free nominal f0 @ 1540 m/s baseband carrier reference (matches AXIAL_FS demodulator
  // identically at all depths; fcLocal still drives physical reverb attenuation and downshift broadening).
  float kc = 12.5663706 * (uFreq * 1.0e6) / 1540.0;
  float carrierPh = kc * r + fatPhase;
  vec2 iqCarrier = vec2(cos(carrierPh), sin(carrierPh));

  // Continuous 3D complex scatterer field correlated across sub-resolution lattice
  float dx_mm = ((uConvex > 0.5) ? (uR0 + r) * 2.0 * uTheta / float(${NL}) : uWidth * max(cos(uSteer), 0.5) / float(${NL})) * 1000.0;
  float corrNorm = sqrt(max(1.0, 0.67 * uScatCell / max(dx_mm, 1e-3)) * max(1.0, 0.67 * uScatCell / max(dr_mm, 1e-3)));
  vec3 seedShift = floor(uRandomSeed + 0.5) * vec3(13.0, 7.0, 3.0);
  vec2 cn = cnoise3(pmm / uScatCell + seedShift, uSteer) / corrNorm;
  vec2 sc;
  if (isIQ){
    // Deterministic M=4 jittered 3D sub-cell phasor summation (calibrated RMS == cnoise3)
    vec3 cellCoord = pmm / uScatCell + seedShift;
    ivec3 ic = ivec3(floor(cellCoord)) + ivec3(1 << 20);
    vec2 sumIQ = vec2(0.0);
    float neff = max(phys1.z, 2.5);
    float kVar = clamp(1.0 / sqrt(neff), 0.12, 0.62);
    float kcDelta = 12.5663706 * (fcLocal * 1.0e6) * (1.0 / max(cLocal, 100.0) - 1.0 / 1540.0);
    for (int m = 0; m < 4; m++){
      vec3 rnd = vec3(pcg3d(uvec3(ic + ivec3(m * 17, m * 31, m * 13)))) * (1.0 / 4294967295.0);
      float dzMm = (rnd.z - 0.5) * uScatCell;
      float dzM = dzMm * 0.001;
      float phM = carrierPh + kc * dzM + kcDelta * dzM + (rnd.x - 0.5) * 6.2831853 + (rnd.y - 0.5) * 32.0 * uSteer;
      float expU = clamp(-log(clamp(rnd.y, 1e-4, 0.999999)), 0.0, 4.0);
      float ampM = clamp(1.0 + kVar * (expU - 0.92), 0.42, 2.15) * (0.75 + 0.50 * rnd.x);
      sumIQ += ampM * vec2(cos(phM), sin(phM));
    }
    vec2 iqNoise = (sumIQ * (0.70710678 / corrNorm));
    // Anchor amplitude in TISSUE_FIELD microanatomy coupled to tPhys backscatterEta vs nominal R01 echo
    float etaRef = max(phys1.y, 0.00025);
    float echoR01 = trow(sl0.x, 0).x;
    float etaFactor = (echoR01 > 0.001 && etaRef > 0.001) ? clamp(mix(1.0, etaRef / echoR01, 0.78), 0.70, 1.40) : 1.0;
    float anisoW = 1.0;
    bool isAnisoMd = (abs(md - 1.0) < 0.5 || abs(md - 2.0) < 0.5 || abs(md - 3.0) < 0.5 || abs(md - 13.0) < 0.5 || abs(md - 14.0) < 0.5 || abs(md - 21.0) < 0.5);
    if (isAnisoMd){
      vec3 fVec = normalize(sl1.xyz + vec3(1e-6));
      vec3 b3 = normalize(b2.x * uL + b2.y * uD);
      float sinFB = sqrt(max(1.0 - sq(abs(dot(fVec, b3))), 0.0));
      float gam = clamp(phys1.w * 0.58, 0.6, 2.8);
      anisoW = mix(abs(uSteer) > 1e-4 ? 0.68 : 0.88, 1.03, pow(max(sinFB, 0.0), gam));
    }
    // Modulate cnoise3 onto the matched carrier and normalize variance (1 / sqrt(0.75^2 + 0.25^2))
    vec2 cnMod = vec2(cn.x * iqCarrier.x - cn.y * iqCarrier.y, cn.x * iqCarrier.y + cn.y * iqCarrier.x);
    vec2 iqBase = (0.75 * iqNoise + 0.25 * cnMod) * 1.2649111;
    sc = iqBase * (baseAmp * etaFactor * anisoW);
  } else if (uAcousticsV5 > 0.5){
    // Stage 3: K-distributed heavy-tail micro-scatterer modulation (sparkly crisp grain, not Gaussian fog)
    float kAlpha = (abs(md - 1.0) < 0.5 || abs(md - 0.0) < 0.5 || abs(md - 2.0) < 0.5) ? 0.42
                 : ((abs(md - 3.0) < 0.5 || abs(md - 13.0) < 0.5 || abs(md - 14.0) < 0.5) ? 0.34 : 0.18);
    float kTex = vnoise3s(pmm / max(uScatCell * 2.2, 0.28) + seedShift * 0.37 + vec3(19.3, 7.1, 11.7));
    float uSpk = hash3(floor(pmm / max(uScatCell * 1.85, 0.22)) + seedShift + vec3(31.0, 17.0, 5.0)).x;
    float spkImp = clamp(0.62 + 0.55 * pow(-log(clamp(uSpk, 1e-4, 0.999999)), 0.70), 0.52, 2.25);
    float kGain = mix(1.0, mix(0.66, 1.88, pow(kTex, 2.05)) * (0.86 + 0.14 * spkImp), kAlpha);
    // Steered-angle true fibre anisotropy during compounding angles
    if (abs(uSteer) > 1e-4 && (abs(md - 1.0) < 0.5 || abs(md - 2.0) < 0.5)){
      vec3 fSteer = normalize(sl1.xyz + vec3(1e-6));
      vec3 beam3S = normalize(b2.x * uL + b2.y * uD);
      float sinS = sqrt(max(1.0 - sq(abs(dot(fSteer, beam3S))), 0.0));
      kGain *= mix(0.68, 1.08, pow(sinS, 1.8));
    }
    sc = cn * (baseAmp * kGain);
  } else {
    sc = cn * baseAmp;
  }

  // Vessel & fluid viscus lumen realism: subtle anterior slice-thickness/reverb clutter in top ~15% of large lumens
  if (inLM && (abs(md - 4.0) < 0.5 || abs(md - 19.0) < 0.5) && ctx.x < (uAcousticsV5 > 0.5 ? 2.2 : 1.8)){
    float cScale = (abs(md - 19.0) < 0.5) ? 0.0065 : (uAcousticsV5 > 0.5 ? 0.0095 : 0.011);
    float clutter = cScale * exp(-ctx.x / 0.85) * max(0.0, dot(-ctx.yz, b2));
    sc += cn * clutter;
  }

  // Analytic pleura / aerated lung / trachea handling
  vec4 pl = texelFetch(tPleura, ivec2(line, uAngleIdx), 0);
  bool hasPleura = pl.w > 0.5;
  float d_p = pl.x;

  float texelM = 0.5 * ((uLM.y - uLM.x) + (uLM.w - uLM.z)) / float(${SLICE_SIZE});
  float sigM = 1.10 * texelM;
  float wIf_mm = 2.5066283 * sigM * 1000.0;

  float sc_spec = 0.0;
  float ifLoss_dB = 0.0;
  const float IQ_SPEC_SCALE = 1.62;

  // Stage 3: subtle 0-2.5 mm near-field transducer ring-down reverberation haze
  if (uAcousticsV5 > 0.5 && r < 0.0026){
    float rMm = r * 1000.0;
    float rd = exp(-rMm / 1.05) * (0.50 + 0.50 * cos(6.2831853 * rMm / 0.72));
    float rdAmp = 0.032 * rd * uIfGain;
    if (isIQ) sc += iqCarrier * (rdAmp * IQ_SPEC_SCALE * 0.75);
    else sc_spec += rdAmp;
  }

  // Physical 2-bounce parallel-fascia / dermis reverberation tail (hybrid & iq)
  if (isPhys && inLM && r >= 0.0020 && r <= 0.028 && !(hasPleura && r >= d_p - 3.5 * sigM)){
    vec2 uvHalf = (planeFromBeam(s, 0.5 * r) - uLM.xz) / max(uLM.yw - uLM.xz, vec2(1e-5));
    if (uvHalf.x >= 0.0 && uvHalf.x <= 1.0 && uvHalf.y >= 0.0 && uvHalf.y <= 1.0){
      float mdHalf = texture(tSlice1, uvHalf).w;
      vec2 gHalf = texture(tPlaneField0, uvHalf).zw;
      float gMagH = length(gHalf);
      if ((abs(mdHalf - 14.0) < 0.5 || abs(mdHalf - 2.0) < 0.5) && gMagH > 0.22){
        float cosH = abs(dot(gHalf / gMagH, b2));
        if (cosH > 0.72){
          float r1 = clamp(tanh(0.45 * gMagH * wIf_mm), 0.05, 0.45);
          float revAmp = evalReverbEcho(r1, 0.35, 0.62, fcLocal, r * 100.0) * 0.45 * sq(cosH) * uIfGain;
          if (isIQ) sc += vec2(cos(carrierPh * 1.0), sin(carrierPh * 1.0)) * (revAmp * IQ_SPEC_SCALE * 0.65);
          else sc_spec += revAmp;
        }
      }
    }
  }

  if (inLM && !(hasPleura && r >= d_p - 3.5 * sigM)){
    // 1. Macroscopic tissue boundary Fresnel + specular
    vec2 g = pf0.zw;
    float gMag = length(g);
    if (gMag > 1e-4){
      vec2 gHat = g / gMag;
      float cosI = abs(dot(gHat, b2));
      float R_loc = tanh(0.5 * gMag * wIf_mm);
      float rpSigned = R_loc;
      float critShadowDb = 0.0;
      if (isPhys){
        vec2 stepLM = (gHat * 1.6) / float(${SLICE_SIZE});
        float id1 = texture(tSlice0, clamp(uvLM - stepLM, 0.0, 1.0)).x;
        float id2 = texture(tSlice0, clamp(uvLM + stepLM, 0.0, 1.0)).x;
        if (!sameId(id1, id2)){
          vec4 pa = tphys(id1, 0);
          vec4 pb = tphys(id2, 0);
          vec4 fs = evalFresnelSnell(pa.z, pb.z, pa.y, pb.y, cosI);
          rpSigned = fs.x;
          float R_phys = abs(fs.x);
          bool isHardBoneAir = (abs(md - 5.0) < 0.5 || abs(md - 10.0) < 0.5 || abs(md - 11.0) < 0.5);
          if (!isHardBoneAir){
            // Finite-beamwidth diffraction softens infinite-plane grazing TIR spikes on curved soft tissue
            float rNorm = abs((pb.z - pa.z) / max(pb.z + pa.z, 1e-5));
            R_phys = mix(rNorm, R_phys, smoothstep(0.18, 0.55, cosI));
          }
          R_loc = max(R_phys, 0.35 * R_loc);
          critShadowDb = fs.w;
        }
      }
      if (abs(md - 20.0) < 0.5 && gMag > 0.45){
        R_loc = max(R_loc, 0.86);
        rpSigned = -max(abs(rpSigned), 0.86);
      }
      float dProf = dr_mm * max(cosI, 0.025) / max(wIf_mm, 1e-4);
      bool isHardIfMd = (abs(md - 4.0) < 0.5 || abs(md - 5.0) < 0.5 || abs(md - 10.0) < 0.5 ||
                         abs(md - 11.0) < 0.5 || abs(md - 14.0) < 0.5 || abs(md - 20.0) < 0.5);
      float angExp = isPhys ? clamp(mix(pf1.z, phys1.w, 0.35), 1.0, 4.5) : pf1.z;
      float ang = mix(pf1.y, 1.0, pow(max(cosI, 0.0), angExp));
      float ifEcho = R_loc * dProf * ang * pf1.x * uIfGain * (isPhys ? 1.32 : 1.0);
      if (isIQ){
        float phaseSign = rpSigned < 0.0 ? -1.0 : 1.0;
        float ifRough = isHardIfMd ? 1.0 : (0.45 + 0.55 * vnoise3s(pmm * 1.45 + 6.7));
        sc += iqCarrier * (phaseSign * ifEcho * ifRough * IQ_SPEC_SCALE * (isHardIfMd ? 1.0 : 0.72));
        if (!isHardIfMd) sc += cn * (ifEcho * ifRough * 0.42);
      } else if (uAcousticsV5 > 0.5 && !isHardIfMd){
        // Break up soft-tissue borders via speckle interference instead of crisp white vector lines
        float ifRough = 0.35 + 0.65 * vnoise3s(pmm * 1.45 + 6.7);
        sc_spec = ifEcho * ifRough * 0.42;
        sc += cn * (ifEcho * ifRough * 0.58);
      } else {
        sc_spec += ifEcho;
      }
      if (sm0.w < 0.15){
        if (isPhys){
          float rpCl = clamp(R_loc, 0.0, 0.995);
          ifLoss_dB = clamp(-20.0 * log(max(1.0 - sq(rpCl), 0.01)) / log(10.0) * dProf * 1.4, 0.0, 28.0);
        } else {
          ifLoss_dB = clamp(-20.0 * log(max(1.0 - R_loc * R_loc, 1e-4)) / log(10.0) * dProf * 1.6, 0.0, 28.0);
        }
        if (abs(md - 20.0) < 0.5){
          // Bowel gas-fluid interface scatters/reverberates into dirty shadow rather than clean bone blackout
          ifLoss_dB = min(ifLoss_dB, 8.5);
        }
        if (isPhys){
          // Physical Snell critical-angle / TIR grazing shadow (replaces heuristic edgeShadow;
          // step-normalized so curved walls match FDTD -12.9 dB edge dip rather than blackout curtains).
          float stepW = clamp(dr_mm / 0.35, 0.05, 0.40);
          if (critShadowDb > 0.01 && (abs(md - 4.0) < 0.5 || abs(md - 8.0) < 0.5 || abs(md - 19.0) < 0.5)){
            ifLoss_dB = min(28.0, ifLoss_dB + critShadowDb * stepW * min(gMag * 2.4, 1.0));
          } else if (critShadowDb > 0.01 && abs(md - 2.0) < 0.5 && cosI < 0.25){
            ifLoss_dB = min(28.0, ifLoss_dB + 0.18 * critShadowDb * stepW * min(gMag * 2.4, 1.0));
          } else if ((abs(md - 3.0) < 0.5 || abs(md - 13.0) < 0.5) && cosI < 0.32){
            ifLoss_dB = min(28.0, ifLoss_dB + 0.38 * (1.0 - cosI / 0.32) * min(gMag * 2.5, 1.0));
          }
        } else if (uAcousticsV5 > 0.5){
          // Stage 3: sharper narrow grazing 3 & 9 o'clock refraction edge shadows
          if ((abs(md - 4.0) < 0.5 || abs(md - 8.0) < 0.5 || abs(md - 19.0) < 0.5) && cosI < 0.35){
            float edgeShadow = pow(clamp(1.0 - cosI / 0.35, 0.0, 1.0), 1.65) * min(gMag * 2.8, 1.0);
            float eScale = (abs(md - 4.0) < 0.5) ? 6.5 : 4.5;
            ifLoss_dB = min(28.0, ifLoss_dB + eScale * edgeShadow);
          } else if ((abs(md - 3.0) < 0.5 || abs(md - 13.0) < 0.5) && cosI < 0.32){
            ifLoss_dB = min(28.0, ifLoss_dB + 0.75 * (1.0 - cosI / 0.32) * min(gMag * 2.5, 1.0));
          }
        } else {
          if ((abs(md - 4.0) < 0.5 || abs(md - 3.0) < 0.5 || abs(md - 13.0) < 0.5) && cosI < 0.36){
            float eScale = (abs(md - 4.0) < 0.5) ? 2.2 : 0.75;
            ifLoss_dB = min(28.0, ifLoss_dB + eScale * (1.0 - cosI / 0.36) * min(gMag * 2.5, 1.0));
          }
        }
      }
    }
    // 2. Microstructural directional lamellae (retinacula, perimysium, epimysium, septa, epineurium, viscus walls)
    float lamAmp = pf2.x;
    if (lamAmp > 0.002 && pf1.w < 0.25 && abs(md - 5.0) > 0.5){
      vec2 lamN = normalize(pf2.yz + vec2(1e-5));
      float cohW = pf2.w;
      float cosL = abs(dot(lamN, b2));
      float angL = (abs(md - 3.0) < 0.5 || abs(md - 13.0) < 0.5) ? mix(0.22, 1.0, pow(max(cosL, 0.0), 2.2)) : mix(0.03, 1.0, pow(max(cosL, 0.0), 3.6));
      float modN = 0.62 + 0.38 * vnoise3s(pmm * 1.55 + 4.3);
      float lamProj = lamAmp * angL * modN * uIfGain * (isPhys ? 1.38 : 1.0);
      if (isIQ){
        sc += iqCarrier * (lamProj * (0.22 + 0.62 * cohW) * cosL * IQ_SPEC_SCALE * 0.72);
        sc += cn * (lamProj * 0.55);
      } else {
        sc_spec += lamProj * (0.22 + 0.62 * cohW) * pow(max(cosL, 0.0), 1.0);
        sc += cn * lamProj * 0.62;
      }
    }
    // Subtle luminal gas ring-down / microbubble reverberation inside bowel lumen
    if (abs(md - 20.0) < 0.5 && ctx.x > 1.7){
      float dGas = max(ctx.x - 1.7, 0.0);
      float ring = exp(-dGas / 5.5) * cos(6.2831853 * r / 0.0011 + 2.0 * vnoise3s(pmm * 0.4));
      sc += cn * (0.042 * exp(-dGas / 6.0));
      float gasSp = max(0.0, ring) * 0.035 * uIfGain;
      if (isIQ) sc += iqCarrier * (gasSp * IQ_SPEC_SCALE);
      else sc_spec += gasSp;
    }
  }

  if (hasPleura){
    float respAng = 6.2831853 * uRespPhase + uTime * 2.2;
    float slideMm = 6.5 * sin(6.2831853 * uRespPhase);
    vec3 pPleura = pmm + uL * slideMm;
    float shimmer = 0.5 + 0.5 * sin(respAng + uv.x * 280.0 + hash3(floor(pPleura * 0.8)).x * 6.2831853);
    if (abs(r - d_p) < 0.0014){
      float sigPl = 0.00024;
      float R_pl = 0.96 * mix(0.18, 1.0, pow(max(pl.y, 0.0), 1.4)) * (0.90 + 0.14 * shimmer);
      float plAmp = R_pl * (dr / (2.5066283 * sigPl)) * exp(-0.5 * sq((r - d_p) / sigPl)) * uIfGain * 1.35;
      if (isIQ) sc += iqCarrier * (-plAmp * IQ_SPEC_SCALE); // phase inversion entering air (Z2 < Z1)
      else sc_spec += plAmp;
    }
    if (r > d_p + 0.0007){
      atten = pl.z > 0.5 ? 2.2 : 0.60;
      float haze = pl.z > 0.5
        ? (0.015 * exp(-(r - d_p) / 0.016))
        : (0.020 * exp(-(r - d_p) / 0.032) * (0.72 + 0.28 * shimmer));
      // Stage 3: subtle mirror echo across curved pleura/diaphragm
      if (uAcousticsV5 > 0.5 && pl.z < 0.5 && d_p >= 0.004){
        float rMir = max(0.0, 2.0 * d_p - r);
        vec2 uvMir = planeFromBeam(s, rMir);
        vec2 uvLmMir = (uvMir - uLM.xz) / max(uLM.yw - uLM.xz, vec2(1e-5));
        if (uvLmMir.x >= 0.0 && uvLmMir.x <= 1.0 && uvLmMir.y >= 0.0 && uvLmMir.y <= 1.0){
          float mirAmp = texture(tPlaneField0, uvLmMir).x;
          haze += mirAmp * 0.14 * exp(-(r - d_p) / 0.022);
        }
      }
      vec2 cnPl = cnoise3(pPleura / uScatCell + seedShift, uSteer) / corrNorm;
      sc = cnPl * haze;
      if (d_p >= 0.004){
        for (int k = 2; k <= 4; k++){
          float rk = pl.z > 0.5 ? (d_p + float(k - 1) * 0.0042) : (float(k) * d_p);
          float sigA = 0.00032 + 0.00008 * float(k - 2);
          float ampA = (pl.z > 0.5 ? 0.24 : 0.36) * pow(0.46, float(k - 2)) * pow(max(pl.y, 0.0), 1.2);
          float aVal = ampA * (dr / (2.5066283 * sigA)) * exp(-0.5 * sq((r - rk) / sigA)) * uIfGain;
          if (isIQ) sc += iqCarrier * (aVal * IQ_SPEC_SCALE);
          else sc_spec += aVal;
        }
      }
    }
  }

  // Block needle shaft + reverberation
  if (uNeedleOn > 0.5){
    vec2 ab = uNeedleB - uNeedleA;
    float ab2 = max(dot(ab, ab), 1e-8);
    float tSeg = clamp(dot(uv - uNeedleA, ab) / ab2, 0.0, 1.0);
    vec2 proj = uNeedleA + ab * tSeg;
    float dN = length(uv - proj);
    if (dN < 0.00045){
      float abLen2 = dot(ab, ab);
      vec2 nPerp = abLen2 > 1e-10 ? vec2(-ab.y, ab.x) * inversesqrt(abLen2) : b2;
      float cosN = abs(dot(nPerp, b2));
      float nEcho = (0.18 + 0.82 * pow(max(cosN, 0.0), 2.5)) * uIfGain * 0.95 * (1.0 - smoothstep(0.00018, 0.00045, dN));
      if (isIQ) sc += iqCarrier * (nEcho * IQ_SPEC_SCALE);
      else sc_spec += nEcho;
      if (dN < 0.00032) atten = max(atten, 6.0);
    } else {
      float along = dot(uv - proj, b2);
      float latOff = abs(dot(uv - proj, vec2(-b2.y, b2.x)));
      if (along > 0.0 && along < 0.0022 && latOff < 0.00038){
        float ring = exp(-along / 0.00075) * cos(6.2831853 * along / 0.00055);
        sc += vec2(ring * uIfGain * 0.12, 0.0);
      }
    }
  }

  // Acoustic gel coupling / partial probe lift-off dropout
  float contactW = couplingWeightAt(s);
  if (contactW < 0.999){
    float airDrop = pow(max(contactW, 0.0), 1.6);
    sc *= airDrop;
    sc_spec *= airDrop;
    float airReverb = (1.0 - contactW) * exp(-r / 0.0018) * (0.04 + 0.06 * cos(r * 4500.0));
    if (isIQ) sc += iqCarrier * max(airReverb, 0.0);
    else sc_spec += max(airReverb, 0.0);
  }

  float outId = sl0.x;
  float outMd = sl1.w;
  if (uHasSheets > 0.5 && inLM && !(hasPleura && r >= d_p - 3.5 * sigM)){
    vec2 lmSpan = max(uLM.yw - uLM.xz, vec2(1e-5));
    vec2 txF = uvLM * float(${SLICE_SIZE}) - 0.5;
    ivec2 base = ivec2(floor(txF));
    vec2 tf = txF - vec2(base);
    vec3 elevV = beamElev();

    bool found = false;
    float bestZ = 10.0;
    vec4 bestS0 = vec4(0.0);
    vec3 bestNRef = vec3(0.0, 0.0, 1.0);

    // Pass 1: find closest valid sheet crossing across 2x2 texel neighborhood (exact flipped Pass A lookup)
    for (int oy = 0; oy <= 1; oy++){
      for (int ox = 0; ox <= 1; ox++){
        int ixB = clamp(base.x + ox, 0, ${SLICE_SIZE - 1});
        int iy  = clamp(base.y + oy, 0, ${SLICE_SIZE - 1});
        int ixA = ${SLICE_SIZE - 1} - ixB;
        vec4 sa0 = texelFetch(tSheetA0, ivec2(ixA, iy), 0);
        vec4 sa1 = texelFetch(tSheetA1, ivec2(ixA, iy), 0);
        vec4 sb0 = texelFetch(tSheetB0, ivec2(ixB, iy), 0);
        vec4 sb1 = texelFetch(tSheetB1, ivec2(ixB, iy), 0);
        bool hitA = sa1.w > 0.5 && hasId(sa0.x);
        bool hitB = sb1.w > 0.5 && hasId(sb0.x);
        bool sameSheet = hitA && hitB && sameId(sa0.x, sb0.x);
        float zA = hitA ? max(0.0, sa0.y) : 10.0;
        float zB = hitB ? max(0.0, sb0.y) : 10.0;
        float minZ = min(zA, zB);
        bool nearPlane = minZ <= 0.00045;
        bool straddlePlane = sameSheet && (zA + zB) <= 0.00095 && minZ <= 0.00055;
        if ((nearPlane || straddlePlane) && minZ < bestZ){
          bool pickA = hitA && (!hitB || zA <= zB);
          bestZ = minZ;
          bestS0 = pickA ? sa0 : sb0;
          bestNRef = normalize((pickA ? sa1.xyz : sb1.xyz) + vec3(1e-6));
          found = true;
        }
      }
    }

    if (found){
      // Pass 2: sub-texel tangent-plane distance projection & consistently oriented bilinear normal smoothing
      float dSum = 0.0, zSum = 0.0, wSum = 0.0;
      vec3 nSum = vec3(0.0);
      for (int oy = 0; oy <= 1; oy++){
        for (int ox = 0; ox <= 1; ox++){
          int ixB = clamp(base.x + ox, 0, ${SLICE_SIZE - 1});
          int iy  = clamp(base.y + oy, 0, ${SLICE_SIZE - 1});
          int ixA = ${SLICE_SIZE - 1} - ixB;
          float wBil = (ox == 0 ? (1.0 - tf.x) : tf.x) * (oy == 0 ? (1.0 - tf.y) : tf.y);
          vec2 cUv = (vec2(float(ixB), float(iy)) + 0.5) / float(${SLICE_SIZE});
          vec2 dPlane = (uvLM - cUv) * lmSpan;
          vec3 dPlaneW = dPlane.x * uL + dPlane.y * uD;

          vec4 sa0 = texelFetch(tSheetA0, ivec2(ixA, iy), 0);
          vec4 sa1 = texelFetch(tSheetA1, ivec2(ixA, iy), 0);
          vec4 sb0 = texelFetch(tSheetB0, ivec2(ixB, iy), 0);
          vec4 sb1 = texelFetch(tSheetB1, ivec2(ixB, iy), 0);
          bool useA = sa1.w > 0.5 && hasId(sa0.x) && sameId(sa0.x, bestS0.x) && sa0.y <= 0.00060;
          bool useB = sb1.w > 0.5 && hasId(sb0.x) && sameId(sb0.x, bestS0.x) && sb0.y <= 0.00060;
          float zA = useA ? max(0.0, sa0.y) : 10.0;
          float zB = useB ? max(0.0, sb0.y) : 10.0;
          float wAraw = useA ? (1.0 / (0.08 + zA * 1000.0)) : 0.0;
          float wBraw = useB ? (1.0 / (0.08 + zB * 1000.0)) : 0.0;
          float wTot = wAraw + wBraw;
          if (wTot > 0.0){
            if (useA){
              float sw = wBil * (wAraw / wTot);
              vec3 nA = normalize(sa1.xyz + vec3(1e-6));
              if (dot(nA, bestNRef) < 0.0) nA = -nA;
              dSum += sw * dot(dPlaneW - zA * elevV, nA);
              nSum += sw * nA;
              zSum += sw * zA;
              wSum += sw;
            }
            if (useB){
              float sw = wBil * (wBraw / wTot);
              vec3 nB = normalize(sb1.xyz + vec3(1e-6));
              if (dot(nB, bestNRef) < 0.0) nB = -nB;
              dSum += sw * dot(dPlaneW + zB * elevV, nB);
              nSum += sw * nB;
              zSum += sw * zB;
              wSum += sw;
            }
          }
        }
      }

      if (wSum > 1e-4){
        bool isInternalAponeurosis = bestS0.z < 0.0;
        float thickMm = abs(bestS0.z) > 0.0 ? abs(bestS0.z) : 0.22;
        float aniso = clamp(bestS0.w, 0.0, 1.0);
        vec3 nSmooth = normalize(nSum / wSum + vec3(1e-6));
        float zEff = zSum / wSum;
        float dPerp3DMm = abs(dSum / wSum) * 1000.0;
        vec2 n2Raw = vec2(dot(nSmooth, uL), dot(nSmooth, uD));
        float n2Len = length(n2Raw);
        float inPlaneScale = mix(1.0, 1.0 / max(n2Len, 0.35), smoothstep(0.28, 0.45, n2Len));
        float dPerpMm = dPerp3DMm * inPlaneScale;
        float elevSigmaMm = (uAcousticsV5 > 0.5)
          ? (n2Len >= 0.35 ? 0.38 : 0.28)
          : (n2Len >= 0.35 ? 0.28 : 0.22);
        float zNorm = (zEff * 1000.0) / elevSigmaMm;
        float elevEnv = exp(-0.5 * zNorm * zNorm);
        float sigMm = (uAcousticsV5 > 0.5)
          ? clamp(0.52 * thickMm, 0.095, 0.185)
          : clamp(0.46 * thickMm, 0.08, 0.155);
        float dNorm = dPerpMm / sigMm;
        float prof = exp(-0.5 * dNorm * dNorm) * elevEnv;
        if (prof > 0.04){
          float dEdgeMm = ctx.x;
          bool blockedSolid = (
            abs(md - 4.0) < 0.5 || abs(md - 5.0) < 0.5 || abs(md - 8.0) < 0.5 ||
            abs(md - 10.0) < 0.5 || abs(md - 11.0) < 0.5 || abs(md - 19.0) < 0.5 ||
            abs(md - 20.0) < 0.5
          );
          float sheetMask = 0.0;
          if (!blockedSolid){
            if (isInternalAponeurosis){
              sheetMask = abs(md - 1.0) < 0.5 ? smoothstep(0.35, 0.85, dEdgeMm) : 0.0;
            } else {
              sheetMask = (!hasId(sl0.x) || abs(md - 3.0) < 0.5) ? 1.0 : (1.0 - smoothstep(0.16, 0.45, dEdgeMm));
            }
          }
          if (sheetMask > 0.001){
            float sEcho = max(trow(bestS0.x, 0).x, 0.14);
            float sTone = clamp(sEcho / 0.22, 0.68, 1.18);
            vec2 nSheet2D = n2Len > 1e-4 ? (n2Raw / n2Len) : vec2(0.0, 1.0);
            float cosS = max(abs(dot(nSheet2D, b2)), 0.0);
            float specAng = pow(max(cosS, 0.0), 3.8);
            float fibTex = (uAcousticsV5 > 0.5)
              ? (0.68 + 0.32 * vnoise3s(pmm * 0.70 + vec3(3.7, 1.3, 5.1)))
              : (0.42 + 0.58 * vnoise3s(pmm * 1.9 + vec3(3.7, 1.3, 5.1)));
            float wS = prof * sheetMask;
            float sheetEcho = (0.125 * sTone * specAng * fibTex) * wS * uIfGain;
            float sLoss = 0.22 * wS;
            if (isPhys){
              vec4 pSh = tphys(bestS0.x, 0);
              vec4 fsSh = evalFresnelSnell(phys0.z, pSh.z, phys0.y, pSh.y, cosS);
              float shRp = clamp(abs(fsSh.x), 0.04, 0.45);
              sheetEcho *= mix(1.0, shRp / 0.08, 0.35) * 1.45;
              sLoss = clamp(-20.0 * log(max(1.0 - sq(shRp), 0.01)) / log(10.0) * wS * 0.65, 0.08 * wS, 2.5 * wS);
            }
            float sCeil = isPhys ? clamp(0.40 * sTone, 0.26, 0.46) : clamp(0.285 * sTone, 0.19, 0.33);
            if (isIQ){
              float shCap = sCeil * tanh(sheetEcho / 0.38);
              sc += iqCarrier * (shCap * IQ_SPEC_SCALE);
              sc += cn * (0.011 * mix(0.18 * (1.0 - aniso), 1.0, pow(max(cosS, 0.0), 1.6)) * fibTex * wS);
            } else {
              sc_spec = sc_spec + (sCeil - min(sc_spec, sCeil)) * tanh(sheetEcho / 0.38);
              sc += cn * (0.011 * mix(0.18 * (1.0 - aniso), 1.0, pow(max(cosS, 0.0), 1.6)) * fibTex * wS);
            }
            ifLoss_dB = clamp(ifLoss_dB + sLoss, 0.0, 28.0);
            if (wS >= 0.32 && dPerpMm <= max(0.18, 0.48 * thickMm) && (!hasId(sl0.x) || abs(md - 3.0) < 0.5 || dEdgeMm <= 0.30 || isInternalAponeurosis)){
              outId = bestS0.x;
              outMd = 14.0;
            }
          }
        }
      }
    }
  }

  o0 = vec4(sc.x, sc.y, atten, isIQ ? 0.0 : sc_spec);
  o1 = vec4(outId, sl0.w, ifLoss_dB, outMd);
} `;

const BLOCK_FS = COMMON + /* glsl */ `
uniform sampler2D tScat0, tScat1;
in vec2 vUv; out vec4 oc;
void main(){
  int line = int(gl_FragCoord.x), blk = int(gl_FragCoord.y);
  float dzcm = rayMaxDepth() * 100.0 / float(${NS});
  float sumAtt = 0.0, sumIf = 0.0, sumFluidCm = 0.0, sumGasCm = 0.0;
  for (int k = 0; k < 8; k++){
    int j = blk * 8 + k;
    sumAtt += texelFetch(tScat0, ivec2(line, j), 0).z * dzcm;
    vec4 s1 = texelFetch(tScat1, ivec2(line, j), 0);
    sumIf += s1.z;
    if (uAcousticsV5 > 0.5 && (abs(s1.w - 4.0) < 0.5 || abs(s1.w - 8.0) < 0.5 || abs(s1.w - 19.0) < 0.5)){
      sumFluidCm += dzcm;
    }
    if (abs(s1.w - 20.0) < 0.5 || abs(s1.w - 10.0) < 0.5 || abs(s1.w - 11.0) < 0.5){
      sumGasCm += dzcm;
    }
  }
  oc = vec4(sumAtt, sumIf, sumFluidCm, sumGasCm);
}`;

const BLOCK_GROUP_FS = /* glsl */ `
precision highp float; precision highp sampler2D;
uniform sampler2D tBlock;
in vec2 vUv; out vec4 oc;
void main(){
  int line = int(gl_FragCoord.x), grp = int(gl_FragCoord.y);
  int base = grp * 16;
  vec4 sum = vec4(0.0);
  for (int k = 0; k < 16; k++){
    sum += texelFetch(tBlock, ivec2(line, base + k), 0);
  }
  oc = min(sum, vec4(200.0, 120.0, 20.0, 20.0));
}`;

const BLOCK_PREFIX_FS = /* glsl */ `
precision highp float; precision highp sampler2D;
uniform sampler2D tBlock, tBlockGroup;
in vec2 vUv; out vec4 oc;
void main(){
  int line = int(gl_FragCoord.x), blk = int(gl_FragCoord.y);
  int grp = blk / 16;
  int base = grp * 16;
  vec4 acc = vec4(0.0);
  for (int g = 0; g < 8; g++){
    if (g >= grp) break;
    acc += texelFetch(tBlockGroup, ivec2(line, g), 0);
  }
  for (int k = 0; k < 16; k++){
    int b = base + k;
    if (b >= blk) break;
    acc += texelFetch(tBlock, ivec2(line, b), 0);
  }
  oc = min(acc, vec4(200.0, 120.0, 20.0, 20.0));
}`;

const BLOCK2_FS = COMMON + /* glsl */ `
uniform sampler2D tScat0, tScat1;
in vec2 vUv; out vec4 oc;
void main(){
  int line = int(gl_FragCoord.x), blk = int(gl_FragCoord.y);
  float dzcm = rayMaxDepth() * 100.0 / float(${NS});
  float sumAlpha0Cm = 0.0, sumFatCm = 0.0, sumPowAtt0Cm = 0.0, sumWeightedN = 0.0;
  for (int k = 0; k < 8; k++){
    int j = blk * 8 + k;
    vec4 s1 = texelFetch(tScat1, ivec2(line, j), 0);
    vec4 p0 = tphys(s1.x, 0);
    vec4 p1 = tphys(s1.x, 1);
    float a0 = min(max(p0.w, 0.0), 14.0);
    float nExp = clamp(p1.x, 1.0, 2.0);
    sumAlpha0Cm += a0 * dzcm;
    if (abs(s1.w - 0.0) < 0.5) sumFatCm += dzcm;
    sumPowAtt0Cm += a0 * pow(max(uFreq, 0.5), nExp) * dzcm;
    sumWeightedN += a0 * nExp * dzcm;
  }
  oc = vec4(sumAlpha0Cm, sumFatCm, min(sumPowAtt0Cm, 800.0), sumWeightedN);
}`;

const BLOCK_GROUP2_FS = /* glsl */ `
precision highp float; precision highp sampler2D;
uniform sampler2D tBlock2;
in vec2 vUv; out vec4 oc;
void main(){
  int line = int(gl_FragCoord.x), grp = int(gl_FragCoord.y);
  int base = grp * 16;
  vec4 sum = vec4(0.0);
  for (int k = 0; k < 16; k++){
    sum += texelFetch(tBlock2, ivec2(line, base + k), 0);
  }
  oc = min(sum, vec4(200.0, 30.0, 800.0, 400.0));
}`;

const BLOCK_PREFIX2_FS = /* glsl */ `
precision highp float; precision highp sampler2D;
uniform sampler2D tBlock2, tBlockGroup2;
in vec2 vUv; out vec4 oc;
void main(){
  int line = int(gl_FragCoord.x), blk = int(gl_FragCoord.y);
  int grp = blk / 16;
  int base = grp * 16;
  vec4 acc = vec4(0.0);
  for (int g = 0; g < 8; g++){
    if (g >= grp) break;
    acc += texelFetch(tBlockGroup2, ivec2(line, g), 0);
  }
  for (int k = 0; k < 16; k++){
    int b = base + k;
    if (b >= blk) break;
    acc += texelFetch(tBlock2, ivec2(line, b), 0);
  }
  oc = min(acc, vec4(200.0, 30.0, 800.0, 400.0));
}`;

const TRANSMIT_FS = COMMON + HASH_GLSL + /* glsl */ `
uniform sampler2D tScat0, tScat1, tBlockPrefix, tBlockPrefix2;
uniform vec4 uLM;
uniform float uTGC, uTgcNear, uTgcMid, uTgcFar, uTime;
in vec2 vUv; out vec4 oc;
void main(){
  int line = int(gl_FragCoord.x), j = int(gl_FragCoord.y);
  float s = (float(line) + 0.5) / float(${NL});
  float rMax = rayMaxDepth();
  float dr = rMax / float(${NS});
  float dzcm = rMax * 100.0 / float(${NS});
  int blk = j / 8;
  bool isPhys = (uAcousticsMode > 1.5);
  vec4 pfx = texelFetch(tBlockPrefix, ivec2(line, blk), 0);
  float sumAtt = pfx.x;
  float sumFluidCm = pfx.z;
  float sumGasCm = pfx.w;
  float sumAtt2 = 0.0, sumPowAtt0Cm = 0.0, sumWeightedN = 0.0;
  if (isPhys){
    vec4 pfx2 = texelFetch(tBlockPrefix2, ivec2(line, blk), 0);
    sumAtt2 = pfx2.x;
    sumPowAtt0Cm = pfx2.z;
    sumWeightedN = pfx2.w;
  }
  for (int k = blk * 8; k < j; k++){
    sumAtt += texelFetch(tScat0, ivec2(line, k), 0).z * dzcm;
    vec4 s1k = texelFetch(tScat1, ivec2(line, k), 0);
    float mdk = s1k.w;
    if (uAcousticsV5 > 0.5 && (abs(mdk - 4.0) < 0.5 || abs(mdk - 8.0) < 0.5 || abs(mdk - 19.0) < 0.5)){
      sumFluidCm += dzcm;
    }
    if (abs(mdk - 20.0) < 0.5 || abs(mdk - 10.0) < 0.5 || abs(mdk - 11.0) < 0.5){
      sumGasCm += dzcm;
    }
    if (isPhys){
      vec4 pa0 = tphys(s1k.x, 0);
      vec4 pa1 = tphys(s1k.x, 1);
      float a0 = min(max(pa0.w, 0.0), 14.0);
      float nExp = clamp(pa1.x, 1.0, 2.0);
      sumAtt2 += a0 * dzcm;
      sumPowAtt0Cm += a0 * pow(max(uFreq, 0.5), nExp) * dzcm;
      sumWeightedN += a0 * nExp * dzcm;
    }
  }

  float texelM = 0.5 * ((uLM.y - uLM.x) + (uLM.w - uLM.z)) / float(${SLICE_SIZE});
  int kDelay = clamp(int(ceil(2.2 * 1.15 * texelM / max(dr, 1e-6))), 2, 12);
  int jDel = max(0, j - kDelay);
  int blkDel = jDel / 8;
  float sumIf = texelFetch(tBlockPrefix, ivec2(line, blkDel), 0).y;
  for (int k = blkDel * 8; k < jDel; k++) sumIf += texelFetch(tScat1, ivec2(line, k), 0).z;

  float rM = (float(j) + 0.5) / float(${NS}) * rMax;
  float rcm = rM * 100.0;
  float tD = clamp(rM / max(uDepth, 1e-4), 0.0, 1.0);
  float wNear = 1.0 - smoothstep(0.15, 0.50, tD);
  float wFar = smoothstep(0.50, 0.85, tD);
  float wMid = 1.0 - wNear - wFar;
  float bandTgcDb = uTgcNear * wNear + uTgcMid * wMid + uTgcFar * wFar;

  vec4 sc0 = texelFetch(tScat0, ivec2(line, j), 0);
  float curMd = texelFetch(tScat1, ivec2(line, j), 0).w;
  vec2 scOut = sc0.xy;
  float specOut = sc0.w;
  float gasShadowDb = 0.0;

  // Authentic dirty acoustic shadowing + weak ring-down/reverberation tails behind bowel gas (distinct from clean bone shadow)
  bool inDirtyGasShadow = sumGasCm > 0.015 && abs(curMd - 5.0) > 0.5 && abs(curMd - 10.0) > 0.5 && abs(curMd - 11.0) > 0.5;
  if (inDirtyGasShadow){
    float lineSeed = hash3(vec3(float(line), 7.0, floor(uTime * 0.4 + 0.5))).x;
    float segSeed = hash3(vec3(float(line), floor(float(j) * 0.25), 3.0)).y;
    gasShadowDb = 9.5 * (1.0 - exp(-sumGasCm / 0.35)) + 5.0 * (1.0 - lineSeed);
    float boneGate = exp(-max(sumIf - 14.0, 0.0) * 0.35) * exp(-max(sumAtt - 6.5, 0.0) * 0.35);
    float ringDecay = exp(-sumGasCm / 1.6) * smoothstep(0.015, 0.12, sumGasCm) * boneGate;
    float ringWave = 0.5 + 0.5 * cos(6.2831853 * rM / 0.0012 + lineSeed * 6.2831853);
    scOut += (hash3(vec3(float(line), float(j), 11.0)).xy - 0.5) * (0.065 * ringDecay * (0.45 + 0.55 * segSeed));
    if (uAcousticsMode > 2.5){
      float kcG = 12.5663706 * (uFreq * 1.0e6) / 1540.0;
      scOut += vec2(cos(kcG * rM), sin(kcG * rM)) * (0.055 * ringDecay * ringWave * (0.40 + 0.60 * lineSeed));
    } else {
      specOut += 0.032 * ringDecay * ringWave * (0.40 + 0.60 * lineSeed);
    }
  }

  float enhFloor;
  float attTermDb;
  if (isPhys){
    float fc = evalDownshiftFc(uFreq, uBandwidthFrac, sumAtt2);
    float nAvg = clamp(sumWeightedN / max(sumAtt2, 1e-4), 1.0, 2.0);
    float powAttDb = 2.0 * sumPowAtt0Cm * pow(clamp(fc / max(uFreq, 0.5), 0.55, 1.0), nAvg);
    float tgcExp = clamp(nAvg - 0.025, 1.0, 1.055);
    float tgcDb = 2.0 * uTGC * pow(max(fc, 0.5), tgcExp) * rcm;
    attTermDb = powAttDb - tgcDb;
    float enhDb = clamp(2.0 * fc * max(0.62 - 0.05, 0.0) * sumFluidCm, 0.0, 9.5);
    enhFloor = -3.0 - enhDb;
  } else if (uAcousticsV5 > 0.5){
    // Stage 3: true differential-attenuation posterior enhancement (soft-ref 0.62 - fluid 0.05 dB/cm/MHz)
    float enhDb = clamp(2.0 * uFreq * max(0.62 - 0.05, 0.0) * sumFluidCm, 0.0, 9.5);
    enhFloor = -3.0 - enhDb;
    attTermDb = 2.0 * uFreq * (sumAtt - uTGC * rcm);
  } else {
    enhFloor = -3.0;
    attTermDb = 2.0 * uFreq * (sumAtt - uTGC * rcm);
  }
  float netLoss = max(attTermDb + sumIf + gasShadowDb - bandTgcDb, enhFloor - max(bandTgcDb, 0.0));
  if (inDirtyGasShadow && sumIf < 14.0 && sumAtt < 7.0){
    float lineSeed2 = hash3(vec3(float(line), 13.0, 5.0)).x;
    netLoss = min(netLoss, 22.0 + 7.0 * lineSeed2);
  }
  float amp = pow(10.0, -min(netLoss, 120.0) / 20.0) * couplingWeightAt(s);
  oc = vec4(scOut, specOut, amp);
}`;

const SHADOW_BLUR_FS = COMMON + HASH_GLSL + /* glsl */ `
uniform sampler2D tTrans;
uniform float uSigF, uFocus, uZR;
in vec2 vUv; out vec4 oc;
void main(){
  int line = int(gl_FragCoord.x), j = int(gl_FragCoord.y);
  float r = (float(j) + 0.5) / float(${NS}) * rayMaxDepth();
  float sigTx = 0.65 * uSigF * sqrt(1.0 + sq((r - uFocus) / uZR));
  float spacing = (uConvex > 0.5) ? (uR0 + r) * 2.0 * uTheta / float(${NL}) : uWidth * max(cos(uSteer), 0.5) / float(${NL});
  float sl = max(sigTx / spacing, 0.35);
  int taps = int(min(ceil(2.5 * sl), 10.0));
  int k0 = max(-taps, -line), k1 = min(taps, ${NL - 1} - line);
  float inv2s2 = -0.5 / (sl * sl);
  float accA = 0.0, wsum = 0.0;
  for (int k = k0; k <= k1; k++){
    float fk = float(k);
    float w = exp(fk * fk * inv2s2);
    accA += texelFetch(tTrans, ivec2(line + k, j), 0).w * w;
    wsum += w;
  }
  vec4 c = texelFetch(tTrans, ivec2(line, j), 0);
  float ampBlur = wsum > 0.0 ? accA / wsum : c.w;
  vec2 outSc = c.xy * ampBlur;
  if (uAcousticsV5 > 0.5){
    // Stage 3: textured dark-charcoal multiple-scattering/reverb haze inside true acoustic shadows (zero border halo, zero lumen leak)
    float shW = 1.0 - smoothstep(0.015, 0.075, ampBlur);
    if (shW > 0.001){
      vec2 rv = (hash3(vec3(float(line), float(j), 17.0)).xy - 0.5) * 2.0;
      float streakSeed = hash3(vec3(float(line), 3.0, 5.0)).x;
      float streak = 0.78 + 0.22 * sin(float(j) * 0.28 + streakSeed * 6.2831853);
      float depthFade = 0.72 + 0.28 * exp(-r / 0.065);
      float shHaze = (uAcousticsMode > 1.5) ? 0.0145 : 0.015;
      outSc += rv * (shHaze * shW * depthFade * streak);
    }
  }
  oc = vec4(outSc, c.z * ampBlur, ampBlur);
}`;

const LATERAL_FS = COMMON + /* glsl */ `
uniform sampler2D tShadow, tBlockPrefix2;
uniform float uSigF, uFocus, uZR;
in vec2 vUv; out vec4 oc;
void main(){
  int line = int(gl_FragCoord.x), j = int(gl_FragCoord.y);
  float r = (float(j) + 0.5) / float(${NS}) * rayMaxDepth();
  bool isPhys = (uAcousticsMode > 1.5);
  bool isIQ = (uAcousticsMode > 2.5);
  float sig;
  float fc = uFreq;
  if (uAcousticsV5 > 0.5 && r < uFocus){
    // Stage 3: aperture-growing near-field lateral PSF clamp (constant f-number near probe face)
    sig = max(uSigF * 0.88, uSigF * sqrt(1.0 + sq((r - uFocus) / max(uZR * 1.45, 0.006))));
  } else {
    sig = uSigF * sqrt(1.0 + sq((r - uFocus) / uZR));
  }
  if (isPhys){
    int blk = clamp(j / 8, 0, ${NB - 1});
    vec4 pfx2 = texelFetch(tBlockPrefix2, ivec2(line, blk), 0);
    fc = evalDownshiftFc(uFreq, uBandwidthFrac, pfx2.x);
    float sigAberr = evalFatAberrSigmaM(pfx2.y, fc);
    sig = sqrt(sq(sig * (uFreq / max(fc, 0.5))) + sq(sigAberr));
  }
  float spacing = (uConvex > 0.5) ? (uR0 + r) * 2.0 * uTheta / float(${NL}) : uWidth * max(cos(uSteer), 0.5) / float(${NL});
  float sl = max(sig / spacing, 0.35);
  int taps = int(min(ceil((uAcousticsV5 > 0.5 ? 3.5 : 3.0) * sl), 24.0));
  int k0 = max(-taps, -line);
  int k1 = min(taps, ${NL - 1} - line);
  float inv2s2 = -0.5 / (sl * sl);
  float slWing = max(0.55 * sl, 0.6);
  vec2 accSpk = vec2(0.0); float w2sum = 0.0;
  float accSpec = 0.0; float w1sum = 0.0;
  float lamEff = 1540.0 / (max(fc, 0.5) * 1.0e6);
  float defocCoeff = 3.14159265 * (1.0 / max(r, 0.004) - 1.0 / max(uFocus, 0.004)) / max(lamEff, 1e-5);
  for (int k = k0; k <= k1; k++){
    float fk = float(k);
    float w = exp(fk * fk * inv2s2);
    vec3 c = texelFetch(tShadow, ivec2(line + k, j), 0).xyz;
    if (isIQ){
      float uAp = clamp(abs(fk) / max(2.8 * sl, 1.0), 0.0, 1.0);
      float wHann = 0.5 + 0.5 * cos(3.14159265 * uAp);
      float dWing = (abs(fk) - 2.6 * sl) / slWing;
      float wIq = w * mix(1.0, wHann, 0.35) + 0.040 * exp(-0.5 * dWing * dWing);
      float dxM = fk * spacing;
      // Residual dynamic-receive-focused phase error across lateral aperture
      float defocPh = clamp(dxM * dxM * defocCoeff * 0.12, -0.6, 0.6);
      float cp = cos(defocPh), sp = sin(defocPh);
      vec2 cRot = vec2(c.x * cp - c.y * sp, c.x * sp + c.y * cp);
      accSpk += cRot * wIq;
      w2sum += wIq * wIq;
    } else {
      accSpk += c.xy * w;
      w2sum += w * w;
      float wSpec = w;
      if (uAcousticsV5 > 0.5){
        // Subtle -26 dB (0.050) / -28 dB (0.040) lateral sidelobe wing for authentic bright-reflector bleed
        float dWing = (abs(fk) - 2.6 * sl) / slWing;
        float wingAmp = isPhys ? 0.040 : 0.050;
        wSpec += wingAmp * exp(-0.5 * dWing * dWing);
      }
      accSpec += c.z * wSpec;
      w1sum += wSpec;
    }
  }
  oc = vec4(accSpk / sqrt(max(w2sum, 1e-6)), isIQ ? 0.0 : (accSpec / max(w1sum, 1e-6)), 1.0);
}`;

const AXIAL_FS = COMMON + /* glsl */ `
uniform sampler2D tLat, tBlockPrefix, tBlockPrefix2;
uniform float uSigZ;
in vec2 vUv; out vec4 oc;
void main(){
  int line = int(gl_FragCoord.x), j = int(gl_FragCoord.y);
  float dz = rayMaxDepth() / float(${NS});
  bool isPhys = (uAcousticsMode > 1.5);
  bool isIQ = (uAcousticsMode > 2.5);
  float fc = uFreq;
  float sigZEff = uSigZ;
  if (isPhys){
    int blk = clamp(j / 8, 0, ${NB - 1});
    float cumAlpha0 = texelFetch(tBlockPrefix2, ivec2(line, blk), 0).x;
    fc = evalDownshiftFc(uFreq, uBandwidthFrac, cumAlpha0);
    sigZEff = uSigZ * (uFreq / max(fc, 0.5));
  } else if (uAcousticsV5 > 0.5){
    // Stage 3: depth-dependent frequency downshift broadening axial pulse with cumulative attenuation
    int blk = clamp(j / 8, 0, ${NB - 1});
    float cumAttenDb = min(2.0 * uFreq * texelFetch(tBlockPrefix, ivec2(line, blk), 0).x, 60.0);
    float downshift = clamp(0.70 * cumAttenDb / max(uFreq * 10.0, 1.0), 0.0, 0.65);
    sigZEff = uSigZ * (1.0 + downshift);
  }
  float lam = 1540.0 / (max(fc, 0.5) * 1.0e6);
  float sz = max(1.05 * sigZEff / dz, 0.45);
  float szSpec = max(((uAcousticsV5 > 0.5) ? 0.94 : 0.78) * sigZEff / dz, 0.40);
  int taps = int(min(ceil(3.0 * max(sz, szSpec)), 40.0));
  int k0 = max(-taps, -j);
  int k1 = min(taps, ${NS - 1} - j);
  float inv2sz2 = -0.5 / (sz * sz);
  float inv2ss2 = -0.5 / (szSpec * szSpec);
  float dph = 6.2831853 * dz * 2.0 / lam;
  if (isIQ){
    // Matched baseband complex (I, Q) pulse demodulation at chirp-free nominal f0/1540 carrier
    // (axial pulse width sigZEff still broadens with cumulative downshifted fc from tBlockPrefix2).
    float lam0 = 1540.0 / (max(uFreq, 0.5) * 1.0e6);
    float dphIq = 6.2831853 * dz * 2.0 / lam0;
    float ph0 = -float(k0) * dphIq;
    vec2 stepD = vec2(cos(-dphIq), sin(-dphIq));
    vec2 pD = vec2(cos(ph0), sin(ph0));
    vec2 aIq = vec2(0.0);
    float w2sum = 0.0;
    for (int k = k0; k <= k1; k++){
      float fk = float(k);
      float e = exp(fk * fk * inv2sz2);
      vec2 c = texelFetch(tLat, ivec2(line, j + k), 0).xy;
      vec2 sp = c * e;
      aIq += vec2(sp.x * pD.x - sp.y * pD.y, sp.x * pD.y + sp.y * pD.x);
      w2sum += e * e;
      pD = vec2(pD.x * stepD.x - pD.y * stepD.y, pD.x * stepD.y + pD.y * stepD.x);
    }
    float env = length(aIq * (0.42 / sqrt(max(w2sum, 1e-6))));
    oc = vec4(env, 0.0, 0.0, 1.0);
    return;
  }
  float ph0 = float(k0) * dph;
  vec2 step1 = vec2(cos(-0.18 * dph), sin(-0.18 * dph));
  vec2 step2 = vec2(cos( 0.18 * dph), sin( 0.18 * dph));
  vec2 p1 = vec2(cos(-0.18 * ph0), sin(-0.18 * ph0));
  vec2 p2 = vec2(cos( 0.18 * ph0), sin( 0.18 * ph0));
  vec2 a1 = vec2(0.0), a2 = vec2(0.0);
  float w2sum = 0.0, sAx = 0.0;
  for (int k = k0; k <= k1; k++){
    float fk = float(k);
    float e = exp(fk * fk * inv2sz2);
    float eSpec = exp(fk * fk * inv2ss2);
    vec3 c = texelFetch(tLat, ivec2(line, j + k), 0).xyz;
    vec2 sp = c.xy * e;
    a1 += vec2(sp.x * p1.x - sp.y * p1.y, sp.x * p1.y + sp.y * p1.x);
    a2 += vec2(sp.x * p2.x - sp.y * p2.y, sp.x * p2.y + sp.y * p2.x);
    w2sum += e * e;
    sAx += c.z * eSpec;
    p1 = vec2(p1.x * step1.x - p1.y * step1.y, p1.x * step1.y + p1.y * step1.x);
    p2 = vec2(p2.x * step2.x - p2.y * step2.y, p2.x * step2.y + p2.y * step2.x);
  }
  float spkScale = 0.42 / sqrt(max(w2sum, 1e-6));
  vec2 a1n = a1 * spkScale;
  vec2 a2n = a2 * spkScale;
  vec2 specV;
  if (uAcousticsV5 > 0.5){
    // Stage 3: phase-coherent specular interference with local RF carrier phase (replaces flat zero-phase 1.48x outline)
    float rfPh = float(j) * 0.5 * dph;
    specV = (sAx * 1.24) * vec2(cos(rfPh), sin(rfPh));
  } else {
    specV = vec2(sAx * 1.48, 0.0);
  }
  float env = 0.5 * (length(a1n + specV) + length(a2n + specV));
  oc = vec4(env, 0.0, 0.0, 1.0);
}`;

const COMPOUND_ACCUM_FS = COMMON + /* glsl */ `
uniform sampler2D tEnvAngle, tAccum;
uniform float uCompWeight, uCompFirst, uCompFinal;
in vec2 vUv; out vec4 oc;
void main(){
  float s0 = vUv.x;
  float r0 = vUv.y * uDepth;
  vec2 uv = planeFromBeam0(s0, r0);
  vec3 bs = beamFromPlaneSteered(uv, uSteer);
  vec2 prev = uCompFirst > 0.5 ? vec2(0.0) : texelFetch(tAccum, ivec2(gl_FragCoord.xy), 0).xy;
  if (bs.z > 0.001){
    float envA = max(texture(tEnvAngle, clamp(bs.xy, 0.0, 1.0)).x, 1e-6);
    float w = uCompWeight * bs.z;
    // Generalized power mean (p = 1.35) with Rayleigh normalization preserves sharp lamellae and matches off/high exposure
    prev += vec2(pow(envA, 1.35) * w, w);
  }
  if (uCompFinal > 0.5){
    float avgP = max(prev.x / max(prev.y, 1e-5), 0.0);
    oc = vec4(pow(max(avgP, 1e-9), 1.0 / 1.35) * 0.94, 0.0, 0.0, 1.0);
  } else {
    oc = vec4(prev, 0.0, 1.0);
  }
}`;

const SRI_FS = COMMON + /* glsl */ `
uniform sampler2D tEnvRaw;
uniform float uSriStrength;
in vec2 vUv; out vec4 oc;
float logEnvAt(int line, int j){
  int lx = clamp(line, 0, ${NL - 1});
  int jy = clamp(j, 0, ${NS - 1});
  return log(max(texelFetch(tEnvRaw, ivec2(lx, jy), 0).x, 1e-4));
}
void main(){
  int line = int(gl_FragCoord.x), j = int(gl_FragCoord.y);
  float e0 = texelFetch(tEnvRaw, ivec2(line, j), 0).x;
  if (uSriStrength <= 1e-4){
    oc = vec4(e0, 0.0, 0.0, 1.0);
    return;
  }
  float l0 = log(max(e0, 1e-4));
  float r = (float(j) + 0.5) / float(${NS}) * uDepth;
  float ds = (uConvex > 0.5) ? (uR0 + r) * 2.0 * uTheta / float(${NL}) : uWidth / float(${NL});
  float dr = uDepth / float(${NS});
  float aspect = clamp(ds / max(dr, 1e-6), 0.8, 4.0);
  int jSt = clamp(int(round(aspect)), 1, 3);

  // 3-sample stencil for gradient structure tensor in isotropic physical coordinates
  float Jxx = 0.0, Jxy = 0.0, Jyy = 0.0;
  for (int oy = -1; oy <= 1; oy += 2){
    for (int ox = -1; ox <= 1; ox += 2){
      int px = line + ox, py = j + oy * jSt;
      float gx = 0.5 * (logEnvAt(px + 1, py) - logEnvAt(px - 1, py));
      float gy = 0.5 * (logEnvAt(px, py + jSt) - logEnvAt(px, py - jSt));
      Jxx += gx * gx; Jxy += gx * gy; Jyy += gy * gy;
    }
  }
  float tr = Jxx + Jyy;
  float df = Jxx - Jyy;
  float disc = sqrt(max(df * df + 4.0 * Jxy * Jxy, 0.0));
  float l1 = 0.5 * (tr + disc);
  float l2 = 0.5 * (tr - disc);
  float coh = clamp((l1 - l2) / max(l1 + l2, 0.02), 0.0, 1.0);

  vec2 eig1 = (df >= 0.0) ? vec2(disc + df, 2.0 * Jxy) : vec2(2.0 * Jxy, disc - df);
  eig1 = length(eig1) > 1e-5 ? normalize(eig1) : vec2(0.0, 1.0);
  vec2 tDir = vec2(-eig1.y, eig1.x); // tangent along ridge/lamella

  float sigRange = (uAcousticsV5 > 0.5) ? 0.32 : 0.48;
  float acc = e0, wSum = 1.0;
  for (int k = -2; k <= 2; k++){
    if (k == 0) continue;
    float fk = float(k);
    vec2 p = vec2(float(line) + fk * tDir.x * 1.15, float(j) + fk * tDir.y * aspect * 1.15);
    vec2 uvS = clamp((p + 0.5) / vec2(float(${NL}), float(${NS})), 0.0, 1.0);
    float ek = texture(tEnvRaw, uvS).x;
    float lk = log(max(ek, 1e-4));
    float wRange = exp(-0.5 * sq((lk - l0) / sigRange));
    float wSpat = exp(-0.18 * fk * fk);
    float w = wRange * wSpat;
    acc += ek * w;
    wSum += w;
  }
  float eFilt = acc / max(wSum, 1e-5);
  float sriBase = (uAcousticsV5 > 0.5)
    ? (uConvex > 0.5 ? (0.02 + 0.10 * coh) : (0.03 + 0.16 * coh))
    : (uConvex > 0.5 ? (0.04 + 0.20 * coh) : (0.08 + 0.32 * coh));
  float sriW = clamp(sriBase * uSriStrength, 0.0, 0.85);
  oc = vec4(mix(e0, eFilt, sriW), 0.0, 0.0, 1.0);
}`;

const LABEL_FS = /* glsl */ `
precision highp float; precision highp int; precision highp sampler2D;
${ID_TISSUE_GLSL}
uniform sampler2D tInfo;
in vec2 vUv; out vec4 oc;
void main(){
  vec4 v = texture(tInfo, vUv);
  int id = decodeIdInt(v.x);
  oc = vec4(float(id & 255) / 255.0, float((id >> 8) & 255) / 255.0, clamp(v.y, 0.0, 1.0), 1.0);
}`;

function quadPass(fs: string, uniforms: Record<string, THREE.IUniform>) {
  const mat = new THREE.RawShaderMaterial({
    glslVersion: THREE.GLSL3, vertexShader: QUAD_VS, fragmentShader: fs, uniforms,
    depthTest: false, depthWrite: false,
  });
  const scene = new THREE.Scene();
  const geo = new THREE.PlaneGeometry(2, 2);
  const mesh = new THREE.Mesh(geo, mat);
  mesh.frustumCulled = false;
  scene.add(mesh);
  return { scene, mat, geo };
}

export class USSim {
  probe: ProbeSpec = PROBES.convex;
  compoundMode: CompoundMode = 'medium';
  elevSlices: 1 | 3 = 3;
  tgc = 0.69;
  tgcNear = 0.0;
  tgcMid = 0.0;
  tgcFar = 0.0;
  ifGain = 1.0;
  sriStrength = 1.0;
  randomSeed = 0;

  readonly rtElevA: THREE.WebGLRenderTarget;
  readonly rtElevB: THREE.WebGLRenderTarget;
  readonly rtSlice: THREE.WebGLRenderTarget;
  readonly rtSmoothTmp: THREE.WebGLRenderTarget;
  readonly rtSmooth: THREE.WebGLRenderTarget;
  readonly rtContext: THREE.WebGLRenderTarget;
  readonly rtPlaneField: THREE.WebGLRenderTarget;
  readonly rtPleura: THREE.WebGLRenderTarget;
  readonly rtScat: THREE.WebGLRenderTarget;
  readonly rtLabel: THREE.WebGLRenderTarget;
  readonly rtBlock: THREE.WebGLRenderTarget;
  readonly rtBlockGroup: THREE.WebGLRenderTarget;
  readonly rtBlockPrefix: THREE.WebGLRenderTarget;
  readonly rtBlock2: THREE.WebGLRenderTarget;
  readonly rtBlockGroup2: THREE.WebGLRenderTarget;
  readonly rtBlockPrefix2: THREE.WebGLRenderTarget;
  readonly rtTrans: THREE.WebGLRenderTarget;
  readonly rtShadow: THREE.WebGLRenderTarget;
  readonly rtLat: THREE.WebGLRenderTarget;
  readonly rtEnvTmp: THREE.WebGLRenderTarget;
  readonly rtCompA: THREE.WebGLRenderTarget;
  readonly rtCompB: THREE.WebGLRenderTarget;
  readonly rtEnvRaw: THREE.WebGLRenderTarget;
  readonly rtEnv: THREE.WebGLRenderTarget;
  readonly rtEnvCompare: THREE.WebGLRenderTarget;

  private label: LabelMap;
  private boneLabel: LabelMap;
  private tissueWorkingBuf = new Float32Array(TISSUE_TABLE_FLOATS);
  private tissueTableHash = '';
  private physWorkingBuf = new Float32Array(PHYS_TABLE_FLOATS);
  private physTableHash = '';
  private tubeSegBuf = new Float32Array(TUBE_MAX_SEGMENTS * 4 * 4);
  private tubeTileBuf = new Float32Array(TUBE_TILE_GRID * TUBE_TILE_TEXELS_X * TUBE_TILE_GRID * 4);
  readonly tubeSegTex: THREE.DataTexture;
  readonly tubeTileTex: THREE.DataTexture;
  private tubeSegSubDirty = false;
  private tubeTileSubDirty = false;
  private pendingTubeSegCols = 0;
  private pendingTubeTileRows = 0;
  private prevUploadedTileRows = 0;
  private readonly emptySheetTex: THREE.DataTexture;
  private cam = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);
  private pSlice; private pSmoothH; private pSmoothV; private pContext; private pTissueField;
  private pPleura; private pScat; private pLabel; private pBlock; private pBlockGroup; private pBlockPrefix;
  private pBlock2; private pBlockGroup2; private pBlockPrefix2;
  private pTrans; private pShadow; private pLat; private pAx; private pCompAccum; private pSri;
  readonly common: Record<string, THREE.IUniform>;
  readonly tissueTex: THREE.DataTexture;
  readonly physTex: THREE.DataTexture;

  acousticsMode: AcousticsMode;
  compareAcousticsMode: AcousticsMode | null = null;
  private visualSyncVersion = 0;
  private lastSlicePhysSig = '';
  private lastDeformSig = '';
  private lastFrameGeomSig = '';
  private lastPleuraSig = '';
  private pleuraDirty = true;
  private lastLabelRespExcM = 0;
  private excludedDirty = false;
  private excludedVersion = 0;
  private hasThoracicAir = true;
  private pleuraCleared = false;
  private _prevClear = new THREE.Color();
  private _prevViewport = new THREE.Vector4();
  private _prevScissor = new THREE.Vector4();
  private _fMinus: PlaneFrame = { origin: new THREE.Vector3(), lat: new THREE.Vector3(), depth: new THREE.Vector3(), elev: new THREE.Vector3(), uMin: 0, uMax: 0, vMin: 0, vMax: 0 };
  private _fPlus: PlaneFrame = { origin: new THREE.Vector3(), lat: new THREE.Vector3(), depth: new THREE.Vector3(), elev: new THREE.Vector3(), uMin: 0, uMax: 0, vMin: 0, vMax: 0 };

  constructor(
    tissueTable: Float32Array,
    label: LabelMap,
    boneLabel: LabelMap,
    physTableOrTex?: Float32Array | THREE.DataTexture,
  ) {
    this.label = label;
    this.boneLabel = boneLabel;
    this.acousticsMode = resolveAcousticsMode();

    const hf = { type: THREE.HalfFloatType, minFilter: THREE.NearestFilter, magFilter: THREE.NearestFilter, depthBuffer: false } as const;
    const hfLin = { type: THREE.HalfFloatType, minFilter: THREE.LinearFilter, magFilter: THREE.LinearFilter, depthBuffer: false } as const;
    const u8 = { type: THREE.UnsignedByteType, minFilter: THREE.NearestFilter, magFilter: THREE.NearestFilter, depthBuffer: false } as const;

    this.rtElevA = new THREE.WebGLRenderTarget(SLICE_SIZE, SLICE_SIZE, { ...hf, count: 2 });
    this.rtElevB = new THREE.WebGLRenderTarget(SLICE_SIZE, SLICE_SIZE, { ...hf, count: 2 });
    this.rtSlice = new THREE.WebGLRenderTarget(SLICE_SIZE, SLICE_SIZE, { ...hf, count: 2 });
    this.rtSmoothTmp = new THREE.WebGLRenderTarget(SLICE_SIZE, SLICE_SIZE, { ...hf, count: 2 });
    this.rtSmooth = new THREE.WebGLRenderTarget(SLICE_SIZE, SLICE_SIZE, { ...hfLin, count: 2 });
    this.rtContext = new THREE.WebGLRenderTarget(SLICE_SIZE, SLICE_SIZE, hfLin);
    this.rtPlaneField = new THREE.WebGLRenderTarget(SLICE_SIZE, SLICE_SIZE, { ...hfLin, count: 3 });

    this.rtPleura = new THREE.WebGLRenderTarget(NL, 7, hf);
    this.rtScat = new THREE.WebGLRenderTarget(NL, NS, { ...hf, count: 2 });
    this.rtLabel = new THREE.WebGLRenderTarget(LABEL_W, LABEL_H, u8);
    this.rtBlock = new THREE.WebGLRenderTarget(NL, NB, hf);
    this.rtBlockGroup = new THREE.WebGLRenderTarget(NL, NB / 16, hf);
    this.rtBlockPrefix = new THREE.WebGLRenderTarget(NL, NB, hf);
    this.rtBlock2 = new THREE.WebGLRenderTarget(NL, NB, hf);
    this.rtBlockGroup2 = new THREE.WebGLRenderTarget(NL, NB / 16, hf);
    this.rtBlockPrefix2 = new THREE.WebGLRenderTarget(NL, NB, hf);
    this.rtTrans = new THREE.WebGLRenderTarget(NL, NS, hf);
    this.rtShadow = new THREE.WebGLRenderTarget(NL, NS, hf);
    this.rtLat = new THREE.WebGLRenderTarget(NL, NS, hf);
    this.rtEnvTmp = new THREE.WebGLRenderTarget(NL, NS, hfLin);
    this.rtCompA = new THREE.WebGLRenderTarget(NL, NS, hfLin);
    this.rtCompB = new THREE.WebGLRenderTarget(NL, NS, hfLin);
    this.rtEnvRaw = new THREE.WebGLRenderTarget(NL, NS, hfLin);
    this.rtEnv = new THREE.WebGLRenderTarget(NL, NS, hfLin);
    this.rtEnvCompare = new THREE.WebGLRenderTarget(NL, NS, hfLin);

    // R01 fix: never pass caller's cached Float32Array directly to DataTexture; copy into private working buffer.
    // Tiled 1024 x (TISSUE_TABLE_ROWS * 4) layout guarantees MAX_TEXTURE_SIZE safety with zero buffer repacking:
    // row * 4096 + id === (row * 4 + (id >> 10)) * 1024 + (id & 1023)
    this.copyTissueTableIntoWorkingBuf(tissueTable);
    this.tissueTex = new THREE.DataTexture(this.tissueWorkingBuf, 1024, TISSUE_TABLE_ROWS * 4, THREE.RGBAFormat, THREE.FloatType);
    this.tissueTex.minFilter = THREE.NearestFilter;
    this.tissueTex.magFilter = THREE.NearestFilter;
    this.tissueTex.generateMipmaps = false;
    this.tissueTex.needsUpdate = true;

    // R02 physical medium table (strictly separate from R01; 1024 x 8 RGBA32F)
    this.copyPhysTableIntoWorkingBuf(physTableOrTex ?? buildDefaultPhysicalMediumTable());
    this.physTex = new THREE.DataTexture(this.physWorkingBuf, PHYS_TABLE_W, PHYS_TABLE_ROWS, THREE.RGBAFormat, THREE.FloatType);
    this.physTex.minFilter = THREE.NearestFilter;
    this.physTex.magFilter = THREE.NearestFilter;
    this.physTex.generateMipmaps = false;
    this.physTex.needsUpdate = true;

    this.tubeSegTex = new THREE.DataTexture(this.tubeSegBuf, TUBE_MAX_SEGMENTS, 4, THREE.RGBAFormat, THREE.FloatType);
    this.tubeSegTex.minFilter = THREE.NearestFilter;
    this.tubeSegTex.magFilter = THREE.NearestFilter;
    this.tubeSegTex.generateMipmaps = false;
    this.tubeSegTex.needsUpdate = true;

    this.tubeTileTex = new THREE.DataTexture(this.tubeTileBuf, TUBE_TILE_GRID * TUBE_TILE_TEXELS_X, TUBE_TILE_GRID, THREE.RGBAFormat, THREE.FloatType);
    this.tubeTileTex.minFilter = THREE.NearestFilter;
    this.tubeTileTex.magFilter = THREE.NearestFilter;
    this.tubeTileTex.generateMipmaps = false;
    this.tubeTileTex.needsUpdate = true;

    this.emptySheetTex = new THREE.DataTexture(new Float32Array(4), 1, 1, THREE.RGBAFormat, THREE.FloatType);
    this.emptySheetTex.minFilter = THREE.NearestFilter;
    this.emptySheetTex.magFilter = THREE.NearestFilter;
    this.emptySheetTex.generateMipmaps = false;
    this.emptySheetTex.needsUpdate = true;

    const lblAny = label as any;
    const sheetA0 = lblAny.rtSheetA?.textures?.[0] ?? this.emptySheetTex;
    const sheetA1 = lblAny.rtSheetA?.textures?.[1] ?? this.emptySheetTex;
    const sheetB0 = lblAny.rtSheetB?.textures?.[0] ?? this.emptySheetTex;
    const sheetB1 = lblAny.rtSheetB?.textures?.[1] ?? this.emptySheetTex;

    this.common = {
      uO: { value: new THREE.Vector3() }, uL: { value: new THREE.Vector3() }, uD: { value: new THREE.Vector3() },
      uConvex: { value: 1 }, uR0: { value: 0.05 }, uTheta: { value: 0.5 }, uWidth: { value: 0.04 },
      uDepth: { value: 0.06 }, uFreq: { value: 3.5 }, uSteer: { value: 0 },
      uLM: { value: new THREE.Vector4() },
      uInjOn: { value: 0 }, uInjC: { value: new THREE.Vector2() }, uInjR: { value: new THREE.Vector2(0.01, 0.003) },
      uNeedleOn: { value: 0 }, uNeedleA: { value: new THREE.Vector2() }, uNeedleB: { value: new THREE.Vector2() },
      uDeformOn: { value: 0 },
      uDeformOrigin: { value: new THREE.Vector3() },
      uDeformDir: { value: new THREE.Vector3(0, 0, -1) },
      uDeformIndent: { value: 0 },
      uDeformRadius: { value: 0.024 },
      uVeinCompress: { value: 0 },
      uArteryPulse: { value: 0 },
      uRespPhase: { value: 0 },
      uRespExcursionM: { value: 0 },
      uCouplingLeft: { value: 1 },
      uCouplingRight: { value: 1 },
      uCouplingQuality: { value: 1 },
      uAcousticsV5: { value: this.acousticsMode === 'v4' ? 0 : 1 },
      uAcousticsMode: { value: acousticsModeIndex(this.acousticsMode) },
      uBandwidthFrac: { value: 0.62 },
      uHasSheets: { value: lblAny.hasActiveSheets?.() ? 1 : 0 },
      uTubeSegCount: { value: 0 },
      tA0: { value: label.rtA.textures[0] }, tA1: { value: label.rtA.textures[1] },
      tB0: { value: label.rtB.textures[0] }, tB1: { value: label.rtB.textures[1] },
      tC0: { value: boneLabel.rtA.textures[0] }, tD0: { value: boneLabel.rtB.textures[0] },
      tSheetA0: { value: sheetA0 }, tSheetA1: { value: sheetA1 },
      tSheetB0: { value: sheetB0 }, tSheetB1: { value: sheetB1 },
      tTubeSegs: { value: this.tubeSegTex }, tTubeTiles: { value: this.tubeTileTex },
      tTissue: { value: this.tissueTex },
      tPhys: { value: this.physTex },
    };

    if (typeof window !== 'undefined') {
      const w = window as any;
      w.__sonobodyV5 = {
        ...(w.__sonobodyV5 ?? {}),
        setAcousticsMode: (mode: AcousticsMode) => this.setAcousticsMode(mode),
        getAcousticsMode: () => this.getAcousticsMode(),
        setCompareAcousticsMode: (mode: AcousticsMode | null) => this.setCompareAcousticsMode(mode),
        getCompareAcousticsMode: () => this.getCompareAcousticsMode(),
        sim: this,
      };
    }

    this.pSlice = quadPass(SLICE_FS, { ...this.common });
    this.pSmoothH = quadPass(SMOOTH_H_FS, {
      tElevA0: { value: this.rtElevA.textures[0] }, tElevA1: { value: this.rtElevA.textures[1] },
      tElevB0: { value: this.rtElevB.textures[0] }, tElevB1: { value: this.rtElevB.textures[1] },
      tCenter0: { value: this.rtSlice.textures[0] }, tCenter1: { value: this.rtSlice.textures[1] },
      tTissue: this.common.tTissue,
      uElevMix: { value: 1 },
    });
    this.pSmoothV = quadPass(SMOOTH_V_FS, {
      tTmp0: { value: this.rtSmoothTmp.textures[0] },
      tTmp1: { value: this.rtSmoothTmp.textures[1] },
      tSlice1: { value: this.rtSlice.textures[1] },
    });
    this.pContext = quadPass(CONTEXT_FS, {
      ...this.common,
      tSlice0: { value: this.rtSlice.textures[0] },
      tSlice1: { value: this.rtSlice.textures[1] },
    });
    this.pTissueField = quadPass(TISSUE_FIELD_FS, {
      ...this.common,
      tSlice0: { value: this.rtSlice.textures[0] }, tSlice1: { value: this.rtSlice.textures[1] },
      tSmooth0: { value: this.rtSmooth.textures[0] }, tSmooth1: { value: this.rtSmooth.textures[1] },
      tContext: { value: this.rtContext.texture },
      uTime: { value: 0 },
    });
    this.pPleura = quadPass(PLEURA_FS, {
      ...this.common,
      tSmooth0: { value: this.rtSmooth.textures[0] },
      tSmooth1: { value: this.rtSmooth.textures[1] },
      tSlice1: { value: this.rtSlice.textures[1] },
      tPlaneField0: { value: this.rtPlaneField.textures[0] },
      uAngleSteers: { value: [0, 0, 0, 0, 0, 0, 0] },
      uAngleCount: { value: 1 },
    });
    this.pScat = quadPass(SCATTER_FS, {
      ...this.common,
      tSlice0: { value: this.rtSlice.textures[0] },
      tSlice1: { value: this.rtSlice.textures[1] },
      tSmooth0: { value: this.rtSmooth.textures[0] },
      tContext: { value: this.rtContext.texture },
      tPlaneField0: { value: this.rtPlaneField.textures[0] },
      tPlaneField1: { value: this.rtPlaneField.textures[1] },
      tPlaneField2: { value: this.rtPlaneField.textures[2] },
      tPleura: { value: this.rtPleura.texture },
      uAngleIdx: { value: 0 },
      uIfGain: { value: this.ifGain },
      uTime: { value: 0 },
      uScatCell: { value: 0.14 },
      uRandomSeed: { value: this.randomSeed },
    });
    this.pLabel = quadPass(LABEL_FS, { tInfo: { value: this.rtScat.textures[1] } });
    this.pBlock = quadPass(BLOCK_FS, {
      ...this.common,
      tScat0: { value: this.rtScat.textures[0] },
      tScat1: { value: this.rtScat.textures[1] },
    });
    this.pBlockGroup = quadPass(BLOCK_GROUP_FS, { tBlock: { value: this.rtBlock.texture } });
    this.pBlockPrefix = quadPass(BLOCK_PREFIX_FS, {
      tBlock: { value: this.rtBlock.texture },
      tBlockGroup: { value: this.rtBlockGroup.texture },
    });
    this.pBlock2 = quadPass(BLOCK2_FS, {
      ...this.common,
      tScat0: { value: this.rtScat.textures[0] },
      tScat1: { value: this.rtScat.textures[1] },
    });
    this.pBlockGroup2 = quadPass(BLOCK_GROUP2_FS, { tBlock2: { value: this.rtBlock2.texture } });
    this.pBlockPrefix2 = quadPass(BLOCK_PREFIX2_FS, {
      tBlock2: { value: this.rtBlock2.texture },
      tBlockGroup2: { value: this.rtBlockGroup2.texture },
    });
    this.pTrans = quadPass(TRANSMIT_FS, {
      ...this.common,
      tScat0: { value: this.rtScat.textures[0] },
      tScat1: { value: this.rtScat.textures[1] },
      tBlockPrefix: { value: this.rtBlockPrefix.texture },
      tBlockPrefix2: { value: this.rtBlockPrefix2.texture },
      uTime: { value: 0 },
      uTGC: { value: this.tgc },
      uTgcNear: { value: this.tgcNear },
      uTgcMid: { value: this.tgcMid },
      uTgcFar: { value: this.tgcFar },
    });
    this.pShadow = quadPass(SHADOW_BLUR_FS, {
      ...this.common,
      tTrans: { value: this.rtTrans.texture },
      uSigF: { value: 0.0005 }, uFocus: { value: 0.04 }, uZR: { value: 0.02 },
    });
    this.pLat = quadPass(LATERAL_FS, {
      ...this.common,
      tShadow: { value: this.rtShadow.texture },
      tBlockPrefix2: { value: this.rtBlockPrefix2.texture },
      uSigF: { value: 0.0005 }, uFocus: { value: 0.04 }, uZR: { value: 0.02 },
    });
    this.pAx = quadPass(AXIAL_FS, {
      ...this.common,
      tLat: { value: this.rtLat.texture },
      tBlockPrefix: { value: this.rtBlockPrefix.texture },
      tBlockPrefix2: { value: this.rtBlockPrefix2.texture },
      uSigZ: { value: 0.0002 },
    });
    this.pCompAccum = quadPass(COMPOUND_ACCUM_FS, {
      ...this.common,
      tEnvAngle: { value: this.rtEnvTmp.texture },
      tAccum: { value: this.rtCompA.texture },
      uCompWeight: { value: 1 }, uCompFirst: { value: 1 }, uCompFinal: { value: 1 },
    });
    this.pSri = quadPass(SRI_FS, {
      ...this.common,
      tEnvRaw: { value: this.rtEnvRaw.texture },
      uSriStrength: { value: this.sriStrength },
    });
  }

  private copyTissueTableIntoWorkingBuf(tissueTable: Float32Array) {
    this.tissueWorkingBuf.fill(0);
    const n = Math.min(tissueTable.length, this.tissueWorkingBuf.length);
    for (let i = 0; i < n; i++) {
      this.tissueWorkingBuf[i] = tissueTable[i];
    }
    this.tissueTableHash = hashTissueTable(this.tissueWorkingBuf);
  }

  private copyPhysTableIntoWorkingBuf(physTableOrTex: Float32Array | THREE.DataTexture) {
    this.physWorkingBuf.fill(0);
    const src = physTableOrTex instanceof Float32Array
      ? physTableOrTex
      : (physTableOrTex?.image?.data instanceof Float32Array ? physTableOrTex.image.data : buildDefaultPhysicalMediumTable());
    const n = Math.min(src.length, this.physWorkingBuf.length);
    for (let i = 0; i < n; i++) {
      this.physWorkingBuf[i] = src[i];
    }
    this.physTableHash = hashPhysicalMediumTable(this.physWorkingBuf);
  }

  private applyModeUniforms(mode: AcousticsMode) {
    this.common.uAcousticsV5.value = mode === 'v4' ? 0 : 1;
    this.common.uAcousticsMode.value = acousticsModeIndex(mode);
  }

  getTissueTableHash(): string {
    return this.tissueTableHash;
  }

  getTissueWorkingBufferCopy(): Float32Array {
    return new Float32Array(this.tissueWorkingBuf);
  }

  getPhysTableHash(): string {
    return this.physTableHash;
  }

  getPhysWorkingBufferCopy(): Float32Array {
    return new Float32Array(this.physWorkingBuf);
  }

  getTransducerProfile(): TransducerProfile {
    return profileFromProbeSpec(this.probe);
  }

  setThreeBandTgc(nearDb: number, midDb: number, farDb: number) {
    this.tgcNear = nearDb;
    this.tgcMid = midDb;
    this.tgcFar = farDb;
  }

  setSriStrength(strength: number) {
    this.sriStrength = Math.max(0, Math.min(2.5, strength));
  }

  setRandomSeed(seed: number) {
    this.randomSeed = Math.floor(seed);
    this.pScat.mat.uniforms.uRandomSeed.value = this.randomSeed;
  }

  setCoupling(leftFrac: number, rightFrac: number, quality = 1.0) {
    this.common.uCouplingLeft.value = Math.max(0, Math.min(1, leftFrac));
    this.common.uCouplingRight.value = Math.max(0, Math.min(1, rightFrac));
    this.common.uCouplingQuality.value = Math.max(0, Math.min(1, quality));
  }

  setAcousticsMode(mode: AcousticsMode) {
    const next: AcousticsMode = (mode === 'v4' || mode === 'v5' || mode === 'hybrid' || mode === 'iq') ? mode : 'iq';
    this.acousticsMode = next;
    this.applyModeUniforms(next);
    this.visualSyncVersion++;
  }

  getAcousticsMode(): AcousticsMode {
    return this.acousticsMode;
  }

  setCompareAcousticsMode(mode: AcousticsMode | null) {
    if (mode === null) {
      this.compareAcousticsMode = null;
    } else if (mode === 'v4' || mode === 'v5' || mode === 'hybrid' || mode === 'iq') {
      this.compareAcousticsMode = mode;
    }
    this.visualSyncVersion++;
  }

  getCompareAcousticsMode(): AcousticsMode | null {
    return this.compareAcousticsMode;
  }

  getVisualSyncVersion(): number {
    return this.visualSyncVersion;
  }

  getShaderSources() {
    return {
      slice: SLICE_FS,
      tissueField: TISSUE_FIELD_FS,
      scatter: SCATTER_FS,
      block: BLOCK_FS,
      blockGroup: BLOCK_GROUP_FS,
      blockPrefix: BLOCK_PREFIX_FS,
      block2: BLOCK2_FS,
      blockGroup2: BLOCK_GROUP2_FS,
      blockPrefix2: BLOCK_PREFIX2_FS,
      transmit: TRANSMIT_FS,
      lateral: LATERAL_FS,
      axial: AXIAL_FS,
    };
  }

  public setHasThoracicAir(hasAir: boolean): void {
    const next = Boolean(hasAir);
    if (this.hasThoracicAir && !next) {
      this.pleuraCleared = false;
    } else if (!this.hasThoracicAir && next) {
      this.pleuraDirty = true;
    }
    this.hasThoracicAir = next;
  }

  public invalidateGpuState(): void {
    this.lastSlicePhysSig = '';
    this.lastDeformSig = '';
    this.lastFrameGeomSig = '';
    this.lastPleuraSig = '';
    this.pleuraDirty = true;
    this.pleuraCleared = false;
    this.excludedDirty = true;
    this.tubeSegSubDirty = false;
    this.tubeTileSubDirty = false;
    this.tissueTex.needsUpdate = true;
    this.physTex.needsUpdate = true;
    this.tubeSegTex.needsUpdate = true;
    this.tubeTileTex.needsUpdate = true;
    this.emptySheetTex.needsUpdate = true;
    this.visualSyncVersion++;
  }

  setDeformation(opts: {
    enabled: boolean;
    origin?: readonly [number, number, number] | THREE.Vector3;
    dir?: readonly [number, number, number] | THREE.Vector3;
    indentM?: number;
    radiusM?: number;
    veinCompress?: number;
    arteryPulse?: number;
  }) {
    this.common.uDeformOn.value = opts.enabled ? 1 : 0;
    if (opts.origin) {
      const o = this.common.uDeformOrigin.value as THREE.Vector3;
      if (opts.origin instanceof THREE.Vector3) o.copy(opts.origin);
      else o.set(opts.origin[0], opts.origin[1], opts.origin[2]);
    }
    if (opts.dir) {
      const d = this.common.uDeformDir.value as THREE.Vector3;
      if (opts.dir instanceof THREE.Vector3) d.copy(opts.dir);
      else d.set(opts.dir[0], opts.dir[1], opts.dir[2]);
    }
    if (opts.indentM !== undefined) this.common.uDeformIndent.value = Math.max(0, opts.indentM);
    if (opts.radiusM !== undefined) this.common.uDeformRadius.value = Math.max(0.005, opts.radiusM);
    if (opts.veinCompress !== undefined) this.common.uVeinCompress.value = Math.max(0, Math.min(0.95, opts.veinCompress));
    if (opts.arteryPulse !== undefined) this.common.uArteryPulse.value = opts.arteryPulse;
    this.visualSyncVersion++;
  }

  setPhysiologicalPhase(phase: {
    respirationCycle?: number;
    cardiacCycle?: number;
    veinCompress?: number;
    arteryPulse?: number;
    respExcursionM?: number;
  }) {
    if (phase.respirationCycle !== undefined) {
      this.common.uRespPhase.value = phase.respirationCycle;
    }
    if (phase.respExcursionM !== undefined) {
      this.common.uRespExcursionM.value = Number.isFinite(phase.respExcursionM) ? phase.respExcursionM : 0;
    }
    if (phase.arteryPulse !== undefined) {
      this.common.uArteryPulse.value = phase.arteryPulse;
    } else if (phase.cardiacCycle !== undefined) {
      this.common.uArteryPulse.value = arterialPulseStrain(phase.cardiacCycle);
    }
    if (phase.veinCompress !== undefined) {
      this.common.uVeinCompress.value = Math.max(0, Math.min(0.95, phase.veinCompress));
    }
    this.visualSyncVersion++;
  }

  setRespiratoryExcursionM(excursionM: number) {
    this.common.uRespExcursionM.value = Number.isFinite(excursionM) ? excursionM : 0;
    this.visualSyncVersion++;
  }

  getRespiratoryExcursionM(): number {
    return Number(this.common.uRespExcursionM.value) || 0;
  }

  setExcludedSids(sids: Iterable<string>) {
    (this.label as any).setExcludedSids?.(sids);
    (this.boneLabel as any).setExcludedSids?.(sids);
    this.excludedDirty = true;
    this.excludedVersion++;
    this.lastSlicePhysSig = '';
    this.visualSyncVersion++;
  }

  getExcludedSids(): string[] {
    const lblAny = this.label as any;
    return typeof lblAny.getExcludedSids === 'function' ? lblAny.getExcludedSids() : [];
  }

  setAnalyticTubes(segCount: number, segData?: Float32Array, tileData?: Float32Array) {
    const count = Math.max(0, Math.min(TUBE_MAX_SEGMENTS, Math.floor(segCount)));
    if (count > 0 && segData && tileData) {
      // tubeSegTex is 512x4 RGBA32F (4 rows x segIdx columns); copy only active segment columns per row
      const W = TUBE_MAX_SEGMENTS;
      const segFloats = count * 4;
      for (let row = 0; row < 4; row++) {
        const start = row * W * 4;
        if (start + segFloats <= segData.length) {
          this.tubeSegBuf.set(segData.subarray(start, start + segFloats), start);
        }
      }
      const rowFloats = TUBE_TILE_GRID * TUBE_TILE_TEXELS_X * 4;
      let maxRow = -1;
      for (let ty = 0; ty < TUBE_TILE_GRID; ty++) {
        const base = ty * rowFloats;
        for (let i = 0; i < rowFloats; i++) {
          if (tileData[base + i] !== 0) {
            maxRow = ty;
            break;
          }
        }
      }
      const activeTileRows = maxRow >= 0 ? maxRow + 1 : 0;
      const copyTileRows = Math.min(
        TUBE_TILE_GRID,
        Math.max(activeTileRows, this.pendingTubeTileRows, this.prevUploadedTileRows),
      );
      if (copyTileRows > 0) {
        const len = Math.min(copyTileRows * rowFloats, tileData.length, this.tubeTileBuf.length);
        this.tubeTileBuf.set(tileData.subarray(0, len), 0);
      }
      this.pendingTubeSegCols = count;
      this.pendingTubeTileRows = Math.max(activeTileRows, 0);
      this.tubeSegSubDirty = true;
      this.tubeTileSubDirty = true;
    } else if (Number(this.common.uTubeSegCount.value) > 0 && count === 0) {
      this.tubeSegBuf.fill(0);
      this.tubeTileBuf.fill(0);
      this.pendingTubeSegCols = 0;
      this.pendingTubeTileRows = 0;
      this.prevUploadedTileRows = 0;
      this.tubeSegSubDirty = false;
      this.tubeTileSubDirty = false;
      this.tubeSegTex.needsUpdate = true;
      this.tubeTileTex.needsUpdate = true;
    }
    this.common.uTubeSegCount.value = count;
    this.lastSlicePhysSig = '';
    this.visualSyncVersion++;
  }

  private uploadPendingTubeTextures(renderer: THREE.WebGLRenderer) {
    if (!this.tubeSegSubDirty && !this.tubeTileSubDirty) return;
    const gl = renderer.getContext() as WebGL2RenderingContext;
    const canSub = typeof gl?.texSubImage2D === 'function' && typeof gl?.UNPACK_ROW_LENGTH === 'number';
    const props = (renderer as any).properties;
    const bindTex2D = (tex: WebGLTexture) => {
      if (typeof (renderer.state as any)?.bindTexture === 'function') {
        renderer.state.bindTexture(gl.TEXTURE_2D, tex);
      } else {
        gl.bindTexture(gl.TEXTURE_2D, tex);
      }
    };
    const resetUnpack = () => {
      gl.pixelStorei(gl.UNPACK_ROW_LENGTH, 0);
      gl.pixelStorei(gl.UNPACK_SKIP_PIXELS, 0);
      gl.pixelStorei(gl.UNPACK_SKIP_ROWS, 0);
      gl.pixelStorei(gl.UNPACK_ALIGNMENT, 4);
      gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, false);
      gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, false);
    };
    if (this.tubeSegSubDirty) {
      const segTex = props?.get?.(this.tubeSegTex)?.__webglTexture as WebGLTexture | undefined;
      const uploadCols = Math.min(TUBE_MAX_SEGMENTS, Math.max(0, this.pendingTubeSegCols));
      if (canSub && segTex && uploadCols > 0) {
        bindTex2D(segTex);
        gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, false);
        gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, false);
        gl.pixelStorei(gl.UNPACK_ALIGNMENT, 4);
        gl.pixelStorei(gl.UNPACK_ROW_LENGTH, TUBE_MAX_SEGMENTS);
        gl.pixelStorei(gl.UNPACK_SKIP_PIXELS, 0);
        gl.pixelStorei(gl.UNPACK_SKIP_ROWS, 0);
        gl.texSubImage2D(gl.TEXTURE_2D, 0, 0, 0, uploadCols, 4, gl.RGBA, gl.FLOAT, this.tubeSegBuf);
        resetUnpack();
      } else {
        this.tubeSegTex.needsUpdate = true;
      }
      this.tubeSegSubDirty = false;
    }
    if (this.tubeTileSubDirty) {
      const tileTex = props?.get?.(this.tubeTileTex)?.__webglTexture as WebGLTexture | undefined;
      const uploadRows = Math.min(
        TUBE_TILE_GRID,
        Math.max(0, Math.max(this.pendingTubeTileRows, this.prevUploadedTileRows)),
      );
      if (canSub && tileTex && uploadRows > 0) {
        bindTex2D(tileTex);
        gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, false);
        gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, false);
        gl.pixelStorei(gl.UNPACK_ALIGNMENT, 4);
        gl.pixelStorei(gl.UNPACK_ROW_LENGTH, 0);
        gl.pixelStorei(gl.UNPACK_SKIP_PIXELS, 0);
        gl.pixelStorei(gl.UNPACK_SKIP_ROWS, 0);
        gl.texSubImage2D(
          gl.TEXTURE_2D,
          0,
          0,
          0,
          TUBE_TILE_GRID * TUBE_TILE_TEXELS_X,
          uploadRows,
          gl.RGBA,
          gl.FLOAT,
          this.tubeTileBuf,
        );
        resetUnpack();
      } else {
        this.tubeTileTex.needsUpdate = true;
      }
      this.prevUploadedTileRows = this.pendingTubeTileRows;
      this.tubeTileSubDirty = false;
    }
  }

  updatePod(
    tissueTable: Float32Array,
    label: LabelMap,
    boneLabel: LabelMap,
    physTableOrTex?: Float32Array | THREE.DataTexture,
  ) {
    this.copyTissueTableIntoWorkingBuf(tissueTable);
    this.tissueTex.needsUpdate = true;
    this.copyPhysTableIntoWorkingBuf(physTableOrTex ?? buildDefaultPhysicalMediumTable());
    this.physTex.needsUpdate = true;
    this.label = label;
    this.boneLabel = boneLabel;
    this.common.tA0.value = label.rtA.textures[0];
    this.common.tA1.value = label.rtA.textures[1];
    this.common.tB0.value = label.rtB.textures[0];
    this.common.tB1.value = label.rtB.textures[1];
    this.common.tC0.value = boneLabel.rtA.textures[0];
    this.common.tD0.value = boneLabel.rtB.textures[0];
    const lblAny = label as any;
    this.common.tSheetA0.value = lblAny.rtSheetA?.textures?.[0] ?? this.emptySheetTex;
    this.common.tSheetA1.value = lblAny.rtSheetA?.textures?.[1] ?? this.emptySheetTex;
    this.common.tSheetB0.value = lblAny.rtSheetB?.textures?.[0] ?? this.emptySheetTex;
    this.common.tSheetB1.value = lblAny.rtSheetB?.textures?.[1] ?? this.emptySheetTex;
    this.common.uHasSheets.value = lblAny.hasActiveSheets?.() ? 1 : 0;
    const curRespExc = Number(this.common.uRespExcursionM.value) || 0;
    lblAny.setRespiratoryExcursionM?.(curRespExc);
    (this.boneLabel as any).setRespiratoryExcursionM?.(curRespExc);
    this.lastLabelRespExcM = curRespExc;
    this.lastSlicePhysSig = '';
    this.lastDeformSig = '';
    this.lastFrameGeomSig = '';
    this.lastPleuraSig = '';
    this.pleuraDirty = true;
    this.pleuraCleared = false;
    this.visualSyncVersion++;
  }

  /** Plane extents needed by the label map for the current probe. */
  planeExtents(): { uMin: number; uMax: number; vMin: number; vMax: number } {
    const p = this.probe;
    if (p.kind === 'convex') {
      const uMax = (p.radius + p.depth) * Math.sin(p.thetaMax);
      return { uMin: -uMax, uMax, vMin: p.radius * Math.cos(p.thetaMax) - p.radius - 0.001, vMax: p.depth + 0.001 };
    }
    return { uMin: -p.width / 2 - 0.001, uMax: p.width / 2 + 0.001, vMin: -0.001, vMax: p.depth + 0.001 };
  }

  private fillOffsetFrame(dst: PlaneFrame, src: PlaneFrame, dE: number) {
    dst.origin.copy(src.origin).addScaledVector(src.elev, dE);
    dst.lat.copy(src.lat);
    dst.depth.copy(src.depth);
    dst.elev.copy(src.elev);
    dst.uMin = src.uMin; dst.uMax = src.uMax;
    dst.vMin = src.vMin; dst.vMax = src.vMax;
  }

  run(renderer: THREE.WebGLRenderer, f: PlaneFrame, timeSec = 0, sliceChanged = true) {
    const p = this.probe, c = this.common;
    const profile = profileFromProbeSpec(p);
    c.uO.value.copy(f.origin); c.uL.value.copy(f.lat); c.uD.value.copy(f.depth);
    c.uConvex.value = p.kind === 'convex' ? 1 : 0;
    c.uR0.value = p.radius; c.uTheta.value = p.thetaMax; c.uWidth.value = p.width;
    c.uDepth.value = p.depth; c.uFreq.value = p.freq;
    c.uBandwidthFrac.value = profile.fractionalBandwidth;
    c.uLM.value.set(f.uMin, f.uMax, f.vMin, f.vMax);

    this.pTissueField.mat.uniforms.uTime.value = timeSec;
    this.pScat.mat.uniforms.uIfGain.value = this.ifGain;
    this.pScat.mat.uniforms.uTime.value = timeSec;
    this.pScat.mat.uniforms.uScatCell.value = scatterCellMm(profile);
    this.pScat.mat.uniforms.uRandomSeed.value = this.randomSeed;
    this.pTrans.mat.uniforms.uTime.value = timeSec;
    this.pTrans.mat.uniforms.uTGC.value = this.tgc;
    this.pTrans.mat.uniforms.uTgcNear.value = this.tgcNear;
    this.pTrans.mat.uniforms.uTgcMid.value = this.tgcMid;
    this.pTrans.mat.uniforms.uTgcFar.value = this.tgcFar;
    this.pSri.mat.uniforms.uSriStrength.value = this.sriStrength;

    // Diffraction-limited focal + element pitch PSF computed cleanly from TransducerProfile
    const sigF = focalLateralSigmaM(profile);
    const zR = rayleighRangeM(profile, p.focus);
    this.pShadow.mat.uniforms.uSigF.value = sigF;
    this.pShadow.mat.uniforms.uFocus.value = p.focus;
    this.pShadow.mat.uniforms.uZR.value = zR;
    this.pLat.mat.uniforms.uSigF.value = sigF;
    this.pLat.mat.uniforms.uFocus.value = p.focus;
    this.pLat.mat.uniforms.uZR.value = zR;
    this.pAx.mat.uniforms.uSigZ.value = axialSigmaM(profile);

    const prevRT = renderer.getRenderTarget();
    const prevClear = renderer.getClearColor(this._prevClear);
    const prevAlpha = renderer.getClearAlpha();
    const prevScissorTest = renderer.getScissorTest();
    const prevViewport = renderer.getViewport(this._prevViewport);
    const prevScissor = renderer.getScissor(this._prevScissor);
    const runPass = (pass: ReturnType<typeof quadPass>, rt: THREE.WebGLRenderTarget) => {
      renderer.setScissorTest(false);
      renderer.setRenderTarget(rt);
      renderer.render(pass.scene, this.cam);
    };

    try {
      this.uploadPendingTubeTextures(renderer);

      const curRespExc = Number(c.uRespExcursionM.value) || 0;
      const lblAny = this.label as unknown as {
        setRespiratoryExcursionM?: (m: number) => void;
        hasActiveSheets?: () => boolean;
        rtSheetA?: THREE.WebGLRenderTarget | null;
        rtSheetB?: THREE.WebGLRenderTarget | null;
      };
      const hasSheets = lblAny.hasActiveSheets?.() ? 1 : 0;
      c.uHasSheets.value = hasSheets;
      if (hasSheets) {
        c.tSheetA0.value = lblAny.rtSheetA?.textures?.[0] ?? this.emptySheetTex;
        c.tSheetA1.value = lblAny.rtSheetA?.textures?.[1] ?? this.emptySheetTex;
        c.tSheetB0.value = lblAny.rtSheetB?.textures?.[0] ?? this.emptySheetTex;
        c.tSheetB1.value = lblAny.rtSheetB?.textures?.[1] ?? this.emptySheetTex;
      } else {
        c.tSheetA0.value = this.emptySheetTex;
        c.tSheetA1.value = this.emptySheetTex;
        c.tSheetB0.value = this.emptySheetTex;
        c.tSheetB1.value = this.emptySheetTex;
      }
      const boneLabelApi = this.boneLabel as unknown as {
        setRespiratoryExcursionM?: (m: number) => void;
      };
      const dOrig = c.uDeformOrigin.value as THREE.Vector3;
      const dDir = c.uDeformDir.value as THREE.Vector3;
      const injC = c.uInjC.value as THREE.Vector2;
      const injR = c.uInjR.value as THREE.Vector2;
      const frameGeomSig = `${p.kind}|${p.depth.toFixed(5)}|${p.width.toFixed(5)}|${p.radius.toFixed(5)}|${p.thetaMax.toFixed(5)}|${f.uMin.toFixed(5)},${f.uMax.toFixed(5)},${f.vMin.toFixed(5)},${f.vMax.toFixed(5)}`;
      const deformSig = `${Number(c.uDeformOn.value)}|${Number(c.uDeformIndent.value).toFixed(4)}|${Number(c.uDeformRadius.value).toFixed(4)}|${dOrig.x.toFixed(4)},${dOrig.y.toFixed(4)},${dOrig.z.toFixed(4)}|${dDir.x.toFixed(3)},${dDir.y.toFixed(3)},${dDir.z.toFixed(3)}`;
      const injSig = `${Number(c.uInjOn.value)}|${injC.x.toFixed(4)},${injC.y.toFixed(4)}|${injR.x.toFixed(4)},${injR.y.toFixed(4)}`;
      const physSig = `${deformSig}|${Number(c.uVeinCompress.value).toFixed(3)}|${Number(c.uArteryPulse.value).toFixed(3)}|${curRespExc.toFixed(5)}|e${this.excludedVersion}|${injSig}|el${this.elevSlices}|v5:${this.acousticsMode === 'v4' ? 0 : 1}|s${hasSheets}|t${Number(c.uTubeSegCount.value)}`;
      const physSliceDirty = physSig !== this.lastSlicePhysSig;
      const geomChanged = frameGeomSig !== this.lastFrameGeomSig;
      const respExcChanged = Math.abs(curRespExc - this.lastLabelRespExcM) > 1e-5;
      const deformChanged = deformSig !== this.lastDeformSig;
      const needLabelRender = sliceChanged || geomChanged || respExcChanged || deformChanged || this.excludedDirty;

      if (sliceChanged || physSliceDirty || needLabelRender) {
        if (needLabelRender) {
          lblAny.setRespiratoryExcursionM?.(curRespExc);
          boneLabelApi.setRespiratoryExcursionM?.(curRespExc);
          if (this.elevSlices === 3) {
            const dE = elevationSliceOffsetM(profile);
            this.fillOffsetFrame(this._fMinus, f, -dE);
            this.label.render(renderer, this._fMinus, false);
            this.boneLabel.render(renderer, this._fMinus, false);
            c.uO.value.copy(this._fMinus.origin);
            runPass(this.pSlice, this.rtElevA);

            this.fillOffsetFrame(this._fPlus, f, dE);
            this.label.render(renderer, this._fPlus, false);
            this.boneLabel.render(renderer, this._fPlus, false);
            c.uO.value.copy(this._fPlus.origin);
            runPass(this.pSlice, this.rtElevB);
            c.uO.value.copy(f.origin);
          }
          this.label.render(renderer, f, true);
          this.boneLabel.render(renderer, f, true);
          this.lastLabelRespExcM = curRespExc;
          this.lastDeformSig = deformSig;
          this.lastFrameGeomSig = frameGeomSig;
          this.excludedDirty = false;
        }
        runPass(this.pSlice, this.rtSlice);

        this.pSmoothH.mat.uniforms.uElevMix.value = this.elevSlices === 3 ? 1 : 0;
        runPass(this.pSmoothH, this.rtSmoothTmp);
        runPass(this.pSmoothV, this.rtSmooth);
        runPass(this.pContext, this.rtContext);
        runPass(this.pTissueField, this.rtPlaneField);
        this.lastSlicePhysSig = physSig;
        this.visualSyncVersion++;
      }

      const sched = getCompoundingSchedule(p.kind, this.compoundMode);
      const N = Math.min(7, sched.length);
      const pleuraSig = `${frameGeomSig}|${this.compoundMode}|N${N}`;
      const needPleuraUpdate = this.pleuraDirty || needLabelRender || sliceChanged || physSliceDirty || pleuraSig !== this.lastPleuraSig;
      if (this.hasThoracicAir) {
        if (needPleuraUpdate) {
          const pu = this.pPleura.mat.uniforms;
          const steerArr = pu.uAngleSteers.value as number[];
          for (let k = 0; k < 7; k++) {
            steerArr[k] = k < N ? sched[k].steerRad : 0;
          }
          pu.uAngleCount.value = N;
          runPass(this.pPleura, this.rtPleura);
          this.lastPleuraSig = pleuraSig;
          this.pleuraDirty = false;
          this.pleuraCleared = false;
        }
      } else if (!this.pleuraCleared) {
        renderer.setScissorTest(false);
        renderer.setRenderTarget(this.rtPleura);
        renderer.setClearColor(0x000000, 0);
        renderer.clear(true, false, false);
        renderer.setClearColor(prevClear, prevAlpha);
        this.pleuraCleared = true;
        this.pleuraDirty = false;
      }

      const runStage2 = (mode: AcousticsMode, targetEnv: THREE.WebGLRenderTarget, runLabel: boolean) => {
        const modeIdx = acousticsModeIndex(mode);
        const runBlock2 = modeIdx >= 2;
        this.applyModeUniforms(mode);
        for (let i = 0; i < N; i++) {
          const { steerRad, weight } = sched[i];
          c.uSteer.value = steerRad;
          this.pScat.mat.uniforms.uAngleIdx.value = i;
          runPass(this.pScat, this.rtScat);
          runPass(this.pBlock, this.rtBlock);
          runPass(this.pBlockGroup, this.rtBlockGroup);
          runPass(this.pBlockPrefix, this.rtBlockPrefix);
          if (runBlock2) {
            runPass(this.pBlock2, this.rtBlock2);
            runPass(this.pBlockGroup2, this.rtBlockGroup2);
            runPass(this.pBlockPrefix2, this.rtBlockPrefix2);
          }
          runPass(this.pTrans, this.rtTrans);
          runPass(this.pShadow, this.rtShadow);
          runPass(this.pLat, this.rtLat);

          if (N === 1) {
            runPass(this.pAx, this.rtEnvRaw);
          } else {
            runPass(this.pAx, this.rtEnvTmp);
            const cu = this.pCompAccum.mat.uniforms;
            cu.tAccum.value = (i % 2 === 0) ? this.rtCompA.texture : this.rtCompB.texture;
            cu.uCompFirst.value = i === 0 ? 1 : 0;
            cu.uCompFinal.value = i === N - 1 ? 1 : 0;
            cu.uCompWeight.value = weight;
            const dst = (i === N - 1) ? this.rtEnvRaw : ((i % 2 === 0) ? this.rtCompB : this.rtCompA);
            runPass(this.pCompAccum, dst);
          }
        }
        runPass(this.pSri, targetEnv);
        if (runLabel && (sliceChanged || physSliceDirty || needLabelRender)) runPass(this.pLabel, this.rtLabel);
      };

      const primaryMode = this.acousticsMode;
      const compareMode = this.compareAcousticsMode;
      // Dual-engine shared-slicer compare: Stage 1 stays shared; pLabel runs only for the primary engine.
      runStage2(primaryMode, this.rtEnv, true);
      if (compareMode && compareMode !== primaryMode) {
        try {
          runStage2(compareMode, this.rtEnvCompare, false);
        } finally {
          this.applyModeUniforms(primaryMode);
        }
      }
    } finally {
      renderer.setRenderTarget(prevRT);
      renderer.setViewport(prevViewport);
      renderer.setScissor(prevScissor);
      renderer.setScissorTest(prevScissorTest);
      renderer.setClearColor(prevClear, prevAlpha);
    }
  }

  dispose() {
    const rts = [
      this.rtElevA, this.rtElevB, this.rtSlice, this.rtSmoothTmp, this.rtSmooth,
      this.rtContext, this.rtPlaneField, this.rtPleura, this.rtScat, this.rtLabel,
      this.rtBlock, this.rtBlockGroup, this.rtBlockPrefix,
      this.rtBlock2, this.rtBlockGroup2, this.rtBlockPrefix2,
      this.rtTrans, this.rtShadow, this.rtLat,
      this.rtEnvTmp, this.rtCompA, this.rtCompB, this.rtEnvRaw, this.rtEnv, this.rtEnvCompare,
    ];
    for (const rt of rts) rt.dispose();
    const passes = [
      this.pSlice, this.pSmoothH, this.pSmoothV, this.pContext, this.pTissueField,
      this.pPleura, this.pScat, this.pLabel, this.pBlock, this.pBlockGroup, this.pBlockPrefix,
      this.pBlock2, this.pBlockGroup2, this.pBlockPrefix2,
      this.pTrans, this.pShadow, this.pLat, this.pAx, this.pCompAccum, this.pSri,
    ];
    for (const pass of passes) {
      pass.mat.dispose();
      pass.geo.dispose();
    }
    this.tissueTex.dispose();
    this.tissueWorkingBuf.fill(0);
    this.physTex.dispose();
    this.physWorkingBuf.fill(0);
    this.tubeSegTex.dispose();
    this.tubeTileTex.dispose();
    this.emptySheetTex.dispose();
    this.tubeSegBuf.fill(0);
    this.tubeTileBuf.fill(0);
  }
}
