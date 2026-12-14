import * as THREE from 'three';
import type { LabelMap, PlaneFrame } from './labelmap';
import { TISSUE_TABLE_W } from './tissues';

/**
 * Physically based B-mode ultrasound simulator (plane-cached field + spatial compounding).
 *
 *  Stage 1 (on sliceChanged, 512x512 plane space):
 *    1a. SLICE          3 elevation slices (-dE, +dE, 0) via nonzero-winding stencil LabelMap -> lnZ, nerveCode, tendon, fib, model
 *    1b. SMOOTH_H / V   separable 7x7 Gaussian (sigma = 1.25 texels) -> smooth lnZ (with elevation partial-volume), nerve masks, air, bone
 *    1c. TISSUE_FIELD   3D organic microstructure (Worley/warp3), smooth 360-deg epineurium, smooth gradZ (1/mm), 3x3 interface params
 *
 *  Stage 2 (per steered compounding angle, ending at 0 deg):
 *    2a. PLEURA         analytic pleural/tracheal first-crossing search gated by bone shadow
 *    2b. SCATTER        continuous 3D complex speckle (cnoise3) + smooth Fresnel R_loc + analytic pleura/A-lines + ifLoss_dB
 *    2c. BLOCK / PREFIX prefix sums of attenuation & delayed interface transmission loss
 *    2d. TRANSMIT       FP16-safe cumulative two-way attenuation with in-loop TGC & delayed ifLoss
 *    2e. SHADOW_BLUR    lateral transmit-beam feathering of attenuation envelope onto speckle & specular
 *    2f. LATERAL        incoherent L2 speckle + coherent L1 specular lateral PSF
 *    2g. AXIAL          baseband frequency compounding (-0.18/+0.18 dph) + zero-phase Gaussian specular pulse
 *    2h. COMPOUND_ACCUM ping-pong aperture-feathered accumulation onto 0-deg grid -> rtEnv
 *    2i. LABEL          16-bit ID + tendon downsampled to LABEL_W x LABEL_H (after 0-deg angle)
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

export type CompoundMode = 'high' | 'medium' | 'off';

export const PROBES: Record<string, ProbeSpec> = {
  convex: { kind: 'convex', freq: 4.0, radius: 0.05, thetaMax: 0.5, width: 0.05, depth: 0.065, focus: 0.042 },
  linear: { kind: 'linear', freq: 10.0, radius: 0, thetaMax: 0, width: 0.048, depth: 0.045, focus: 0.022 },
  hockey: { kind: 'linear', freq: 13.0, radius: 0, thetaMax: 0, width: 0.032, depth: 0.032, focus: 0.016 },
};

export const NL = 448;   // beam lines
export const NS = 1024;  // axial samples
export const LABEL_W = 160;
export const LABEL_H = 192;
const NB = 128;          // attenuation blocks (NS / 8)
const SLICE_SIZE = 512;

const DEG = Math.PI / 180;
const COMPOUND_SCHEDULES: Record<CompoundMode, { linear: [number, number][]; convex: [number, number][] }> = {
  high: {
    linear: [[-10 * DEG, 0.75], [10 * DEG, 0.75], [-5 * DEG, 0.90], [5 * DEG, 0.90], [0, 1.00]],
    convex: [[-6 * DEG, 0.85], [6 * DEG, 0.85], [0, 1.00]],
  },
  medium: {
    linear: [[-7 * DEG, 0.85], [7 * DEG, 0.85], [0, 1.00]],
    convex: [[-5 * DEG, 0.85], [5 * DEG, 0.85], [0, 1.00]],
  },
  off: {
    linear: [[0, 1.00]],
    convex: [[0, 1.00]],
  },
};

const COMMON = /* glsl */ `
precision highp float; precision highp int; precision highp sampler2D;
uniform vec3 uO, uL, uD;
uniform float uConvex, uR0, uTheta, uWidth, uDepth, uFreq, uSteer;
float rayMaxDepth(){
  if (uConvex > 0.5){
    return sqrt(max(pow(uR0 + uDepth, 2.0) - pow(uR0 * sin(uSteer), 2.0), 1e-8)) - uR0 * cos(uSteer);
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
    rA = sqrt(max(rho * rho - pow(uR0 * sin(steer), 2.0), 0.0)) - uR0 * cos(steer);
    rMaxA = sqrt(max(pow(uR0 + uDepth, 2.0) - pow(uR0 * sin(steer), 2.0), 1e-8)) - uR0 * cos(steer);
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
// Anisotropic 3D Worley noise -> (F1, F2, wall-hash)
vec3 worley(vec3 q){
  vec3 c = floor(q); vec3 fr = q - c; float f1 = 9.0, f2 = 9.0;
  ivec3 ic = ivec3(c) + ivec3(1 << 20);
  vec3 c1 = vec3(0.0), c2 = vec3(0.0);
  for (int z = -1; z <= 1; z++) for (int y = -1; y <= 1; y++) for (int x = -1; x <= 1; x++){
    vec3 o = vec3(float(x), float(y), float(z));
    vec3 rnd = vec3(pcg3d(uvec3(ic + ivec3(x, y, z)))) * (1.0 / 4294967295.0);
    vec3 d = o + rnd - fr;
    float dd = dot(d, d);
    if (dd < f1){ f2 = f1; c2 = c1; f1 = dd; c1 = c + o; } else if (dd < f2){ f2 = dd; c2 = c + o; }
  }
  vec3 hw = hash3(c1 + c2 * 1.618 + 0.5 * (c1 * c2));
  return vec3(sqrt(f1), sqrt(f2), hw.x);
}
float worleyGap(vec3 q){
  vec3 c = floor(q); vec3 fr = q - c; float f1 = 9.0, f2 = 9.0;
  ivec3 ic = ivec3(c) + ivec3(1 << 20);
  for (int z = -1; z <= 1; z++) for (int y = -1; y <= 1; y++) for (int x = -1; x <= 1; x++){
    vec3 o = vec3(float(x), float(y), float(z));
    vec3 rnd = vec3(pcg3d(uvec3(ic + ivec3(x, y, z)))) * (1.0 / 4294967295.0);
    vec3 d = o + rnd - fr;
    float dd = dot(d, d);
    if (dd < f1){ f2 = f1; f1 = dd; } else if (dd < f2){ f2 = dd; }
  }
  return sqrt(f2) - sqrt(f1);
}
mat3 fibreFrame(vec3 f){
  vec3 r = abs(f.y) < 0.85 ? vec3(0.0, 1.0, 0.0) : vec3(1.0, 0.0, 0.0);
  vec3 a = normalize(cross(f, r)); vec3 b = cross(f, a);
  return mat3(a, b, f);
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
float septumRW(vec3 pw, mat3 F, float cell, float elong, float w, float keep){
  vec3 q = vec3(dot(pw, F[0]), dot(pw, F[1]), dot(pw, F[2]) / max(elong, 1.0)) / cell;
  vec3 w2 = worley(q);
  float s = 1.0 - smoothstep(0.0, w, w2.y - w2.x);
  float k = smoothstep(1.0 - keep, 1.0 - keep + 0.18, w2.z);
  float brk = smoothstep(0.28, 0.76, vnoise3s(pw * 0.46 + 5.7));
  return s * k * brk * (0.42 + 0.58 * fract(w2.z * 7.31));
}
float septum(vec3 pmm, vec3 f, float cell, float elong, float w){
  return septumW(warp3(pmm), fibreFrame(f), cell, elong, w);
}
float septumR(vec3 pmm, vec3 f, float cell, float elong, float w, float keep){
  return septumRW(warp3(pmm), fibreFrame(f), cell, elong, w, keep);
}
`;

const RESOLVE_GLSL = /* glsl */ `
uniform sampler2D tA0, tA1, tB0, tB1, tC0, tD0, tTissue;
uniform vec4 uLM; // uMin, uMax, vMin, vMax
uniform float uInjOn, uNeedleOn;
uniform vec2 uInjC, uInjR, uNeedleA, uNeedleB;
vec4 trow(float id, int row){ return texelFetch(tTissue, ivec2(int(id + 0.5), row), 0); }
struct Hit { float id; float tendon; vec3 fib; };
float boneAt(vec2 ta, vec2 tb){
  vec4 c = texture(tC0, ta), d = texture(tD0, tb);
  bool bc = c.y > 0.5, bd = d.y > 0.5;
  if (bc && bd && abs(c.x - d.x) < 0.5) return c.x;
  if (bc && (c.y - 1.0) < 0.096) return c.x;
  if (bd && (d.y - 1.0) < 0.096) return d.x;
  return 0.0;
}
Hit resolve(vec2 uv){
  Hit h; h.id = 0.0; h.tendon = 0.0; h.fib = vec3(0.0, 1.0, 0.0);
  float tx = (uv.x - uLM.x) / (uLM.y - uLM.x);
  float ty = (uv.y - uLM.z) / (uLM.w - uLM.z);
  if (tx < 0.0 || tx > 1.0 || ty < 0.0 || ty > 1.0) return h;
  vec2 ta = vec2(1.0 - tx, ty), tb = vec2(tx, ty);
  float bone = boneAt(ta, tb);
  if (bone > 0.5){ h.id = bone; return h; }
  vec4 a = texture(tA0, ta), b = texture(tB0, tb);
  bool ba = a.y > 0.5, bb = b.y > 0.5;
  bool same = ba && bb && abs(a.x - b.x) < 0.5;
  bool va = ba && (same || (a.y - 1.0) < 0.096);
  bool vb = bb && (same || (b.y - 1.0) < 0.096);
  if (va && vb){
    if (same){
      h.id = a.x; h.tendon = 0.5 * (a.z + b.z);
      vec3 fa = texture(tA1, ta).xyz, fb = texture(tB1, tb).xyz;
      h.fib = normalize(fa + (dot(fa, fb) < 0.0 ? -fb : fb) + 1e-5);
    } else if (a.w >= b.w){ h.id = a.x; h.tendon = a.z; h.fib = texture(tA1, ta).xyz; }
    else { h.id = b.x; h.tendon = b.z; h.fib = texture(tB1, tb).xyz; }
  } else if (va){ h.id = a.x; h.tendon = a.z; h.fib = texture(tA1, ta).xyz; }
  else if (vb){ h.id = b.x; h.tendon = b.z; h.fib = texture(tB1, tb).xyz; }
  return h;
}
float nerveCode(float md){
  if (abs(md - 3.0) < 0.5) return 2.0;   // peripheral nerve / trunk / cord
  if (abs(md - 13.0) < 0.5) return 1.0;  // C5-C7 root / phrenic
  return 0.0;
}
`;

const SLICE_FS = COMMON + RESOLVE_GLSL + /* glsl */ `
in vec2 vUv;
layout(location = 0) out vec4 o0; // id, lnZ, nerveCode, tendon
layout(location = 1) out vec4 o1; // fib.xyz, model
void main(){
  vec2 uv = vec2(mix(uLM.x, uLM.y, vUv.x), mix(uLM.z, uLM.w, vUv.y));
  Hit h = resolve(uv);
  float md = trow(h.id, 0).y;
  float z = trow(h.id, 1).y;
  if (md == 1.0) z = mix(z, 1.92, smoothstep(0.35, 0.7, h.tendon));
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
uniform sampler2D tElevA0, tElevA1, tElevB0, tElevB1, tCenter0, tCenter1, tTissue;
uniform float uElevMix;
in vec2 vUv;
layout(location = 0) out vec4 o0; // lnZ_h, anyNerve_h, peripNerve_h, air_h
layout(location = 1) out vec4 o1; // elev_echo, elev_atten, bone_h, elev_diff
vec4 trow(float id, int row){ return texelFetch(tTissue, ivec2(int(id + 0.5), row), 0); }
void sampleAcoustic(vec4 s0, vec4 s1, out float echo, out float atten){
  vec4 t0 = trow(s0.x, 0), t1 = trow(s0.x, 1);
  echo = t0.x; atten = t1.x;
  float md = s1.w;
  if (abs(md - 8.0) < 0.5){ echo = 0.001; atten = 0.05; return; }
  if (abs(t0.y - 1.0) < 0.5){
    float tw = smoothstep(0.35, 0.7, s0.w);
    echo = mix(echo, 0.36, tw);
    atten = mix(atten, 1.45, tw);
  }
}
void main(){
  int px = int(gl_FragCoord.x), py = int(gl_FragCoord.y);
  float w[7] = float[7](0.017982, 0.089093, 0.232693, 0.320464, 0.232693, 0.089093, 0.017982);
  float lnZ_h = 0.0, anyN_h = 0.0, perN_h = 0.0, air_h = 0.0, bone_h = 0.0;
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
        elevDiff = (abs(a0.x - c0.x) > 0.5 ? 0.25 : 0.0) + (abs(b0.x - c0.x) > 0.5 ? 0.25 : 0.0);
      }
    } else if (k == 0){
      sampleAcoustic(c0, c1, elevEcho, elevAtten);
    }
    float wk = w[k + 3];
    float md = c1.w;
    lnZ_h += lnZ * wk;
    anyN_h += (c0.z > 0.5 ? 1.0 : 0.0) * wk;
    perN_h += (c0.z > 1.5 ? 1.0 : 0.0) * wk;
    air_h += (abs(md - 10.0) < 0.5 || abs(md - 11.0) < 0.5 ? 1.0 : 0.0) * wk;
    bone_h += (abs(md - 5.0) < 0.5 ? 1.0 : 0.0) * wk;
  }
  o0 = vec4(lnZ_h, anyN_h, perN_h, air_h);
  o1 = vec4(elevEcho, elevAtten, bone_h, elevDiff);
}`;

const SMOOTH_V_FS = /* glsl */ `
precision highp float; precision highp int; precision highp sampler2D;
uniform sampler2D tTmp0, tTmp1;
in vec2 vUv;
layout(location = 0) out vec4 o0; // lnZ_smooth, anyNerve_smooth, peripNerve_smooth, air_smooth
layout(location = 1) out vec4 o1; // elev_echo, elev_atten, bone_smooth, elev_diff
void main(){
  int px = int(gl_FragCoord.x), py = int(gl_FragCoord.y);
  float w[7] = float[7](0.017982, 0.089093, 0.232693, 0.320464, 0.232693, 0.089093, 0.017982);
  vec4 acc0 = vec4(0.0);
  float bone_s = 0.0;
  for (int k = -3; k <= 3; k++){
    int iy = clamp(py + k, 0, ${SLICE_SIZE - 1});
    float wk = w[k + 3];
    acc0 += texelFetch(tTmp0, ivec2(px, iy), 0) * wk;
    bone_s += texelFetch(tTmp1, ivec2(px, iy), 0).z * wk;
  }
  vec4 c1 = texelFetch(tTmp1, ivec2(px, py), 0);
  o0 = acc0;
  o1 = vec4(c1.x, c1.y, bone_s, c1.w);
}`;

const TISSUE_FIELD_FS = COMMON + NOISE_GLSL + /* glsl */ `
uniform sampler2D tSlice0, tSlice1, tSmooth0, tSmooth1, tTissue;
uniform vec4 uLM;
uniform float uInjOn, uTime;
uniform vec2 uInjC, uInjR;
in vec2 vUv;
layout(location = 0) out vec4 o0; // baseAmp, atten, gx_mm, gy_mm
layout(location = 1) out vec4 o1; // bg_if, dif_if, sp_if, lungAirMask

vec4 trow(float id, int row){ return texelFetch(tTissue, ivec2(int(id + 0.5), row), 0); }

void evalFat(vec3 local, float cell, out float m){
  float sp = septumR(local, uL, cell * 1.2, 1.7, 0.085, 0.30);
  m = 0.52 + 0.58 * sp;
}
void evalMuscle(vec3 local, vec3 pw3, vec3 f, float cell, float elong, float perp, float tw, inout float echo, inout float atten, out float m){
  mat3 Fm = fibreFrame(f);
  float s1 = septumRW(pw3, Fm, cell, elong, 0.075, 0.44);
  float s2 = septumRW(pw3 + 17.0, Fm, cell * 2.2, min(elong * 1.1, 4.8), 0.060, 0.34);
  float punct = smoothstep(0.76, 0.94, vnoise3s(pw3 * 0.95));
  float an = mix(0.32, 1.32, perp * perp);
  m = 0.26 + (0.85 * s1 + 1.05 * s2 + 0.55 * punct) * an;
  if (tw > 0.0){
    float sf = septumW(pw3, Fm, 0.42, 9.0, 0.18);
    float mt = (0.58 + 0.88 * sf) * mix(0.22, 1.30, pow(perp, 3.0));
    echo = mix(echo, 0.36, tw);
    m = mix(m, mt, tw);
    atten = mix(atten, 1.45, tw);
  }
}
void evalFibrous(vec3 local, vec3 f, float cell, float elong, float perp, out float m){
  float sf = septum(local, f, cell, min(elong, 8.0), 0.18);
  m = (0.55 + 0.85 * sf) * mix(0.22, 1.30, pow(perp, 3.0));
}
void evalNerve(vec3 local, vec3 pw3, vec3 f, float cell, float elong, float epiW, inout float echo, out float m){
  vec3 lw = local + 0.22 * (pw3 - local);
  mat3 Fn = fibreFrame(f);
  vec3 qn = vec3(dot(lw, Fn[0]), dot(lw, Fn[1]), dot(lw, Fn[2]) / max(elong, 12.0)) / max(cell, 0.75);
  vec3 w2n = worley(qn);
  float sept = 1.0 - smoothstep(0.0, 0.115, w2n.y - w2n.x);
  float core = 0.26 + 0.14 * vnoise3s(local * 2.4);
  m = core + 1.25 * sept;
  if (epiW > 0.001){
    float epiTex = 0.78 + 0.34 * vnoise3s(pw3 * 3.0);
    echo = mix(echo, 0.34, epiW);
    m = mix(m, epiTex, epiW);
  }
}
void evalRoot(vec3 local, vec3 pw3, vec3 f, float cell, float elong, float epiW, inout float echo, out float m){
  vec3 lw = local + 0.18 * (pw3 - local);
  mat3 Fn = fibreFrame(f);
  vec3 qr = vec3(dot(lw, Fn[0]), dot(lw, Fn[1]), dot(lw, Fn[2]) / max(elong, 12.0)) / max(cell, 1.4);
  vec3 w2r = worley(qr);
  float sept = 1.0 - smoothstep(0.0, 0.085, w2r.y - w2r.x);
  m = 0.34 + 0.16 * vnoise3s(pw3 * 1.9) + 0.30 * sept;
  if (epiW > 0.001){
    float epiTex = 0.78 + 0.34 * vnoise3s(pw3 * 3.0);
    echo = mix(echo, 0.28, epiW);
    m = mix(m, epiTex, epiW);
  }
}
void evalFascia(vec3 local, vec3 pw3, vec3 beam, out float m){
  float f1 = vnoise3s(pw3 * 2.2);
  float f2 = vnoise3s(local * 4.6 + 5.3);
  float latAlign = 0.76 + 0.34 * abs(dot(beam, uD));
  m = (0.78 + 0.36 * f1 + 0.20 * f2) * latAlign;
}
void evalNode(vec3 local, out float m){
  float dHil = length(local) / 2.8;
  float hil = exp(-2.0 * dHil * dHil);
  m = 0.52 + 1.75 * hil * (0.65 + 0.50 * vnoise3s(local * 1.9));
}
void evalGland(vec3 local, out float m){
  m = 0.80 + 0.30 * vnoise3s(local * 2.3) + 0.16 * vnoise3s(local * 5.1 + 7.4);
}
void evalBone(vec3 pmm, out float m){
  m = 0.85 + 0.30 * vnoise3s(pmm * 2.5);
}
void evalSkin(float dMm, vec3 pmm, inout float echo, inout float m, inout float atten){
  if (dMm >= 2.0) return;
  float wDerm = 1.0 - smoothstep(0.42, 0.80, dMm);
  float wSub = (1.0 - wDerm) * (1.0 - smoothstep(1.2, 2.0, dMm));
  float lam = 0.5 + 0.5 * cos(dMm * 5.2 + 1.8 * vnoise3s(pmm * 0.45));
  echo = mix(echo, 0.17, wDerm);
  echo = mix(echo, 0.085 + 0.075 * lam, wSub * 0.75);
  m = mix(m, 0.82 + 0.34 * vnoise3s(pmm * 2.8), wDerm);
  atten = mix(atten, 0.88, wDerm);
}

void main(){
  vec2 uv = mix(uLM.xz, uLM.yw, vUv);
  vec2 b2 = uConvex > 0.5 ? normalize(uv - vec2(0.0, -uR0)) : vec2(0.0, 1.0);
  vec3 beam = normalize(b2.x * uL + b2.y * uD);
  vec3 pw = uO + uv.x * uL + uv.y * uD;
  vec3 pmm = pw * 1000.0;

  vec4 sl0 = texture(tSlice0, vUv);
  vec4 sl1 = texture(tSlice1, vUv);
  vec4 sm0 = texture(tSmooth0, vUv);
  vec4 sm1 = texture(tSmooth1, vUv);

  float id = sl0.x;
  float nCode = sl0.z;
  float tendon = sl0.w;
  vec3 f = normalize(sl1.xyz + 1e-6);

  vec4 t0 = trow(id, 0), t1 = trow(id, 1), t3 = trow(id, 3);
  float echo = t0.x, model = t0.y, cell = t0.z, elong = t0.w;
  float atten = t1.x;
  bool isArtNerve = (id > 0.5 && model == 0.0 && t1.z == 0.0);
  vec3 local = isArtNerve ? pmm : (pmm - t3.xyz * 1000.0);
  float perp = 1.0 - abs(dot(beam, f));

  float tw = (model == 1.0) ? smoothstep(0.35, 0.7, tendon) : 0.0;
  float epiW = (nCode > 0.5) ? clamp(smoothstep(0.92, 0.42, sm0.y), 0.0, 1.0) : 0.0;
  float m = 1.0;

  if (model == 0.0){
    evalFat(local, cell, m);
  } else if (model == 1.0){
    vec3 pw3 = warp3(local);
    evalMuscle(local, pw3, f, cell, elong, perp, tw, echo, atten, m);
  } else if (model == 2.0){
    evalFibrous(local, f, cell, elong, perp, m);
  } else if (model == 3.0){
    vec3 pw3 = warp3(local);
    evalNerve(local, pw3, f, cell, elong, epiW, echo, m);
  } else if (model == 5.0){
    evalBone(pmm, m);
  } else if (model == 7.0){
    m = 0.72 + 0.45 * septum(local, f, 0.6, 2.0, 0.2);
  } else if (model == 9.0){
    evalNode(local, m);
  } else if (model == 10.0 || model == 11.0){
    m = 1.0; // lung/trachea haze & A-lines synthesized analytically in SCATTER_FS
  } else if (model == 12.0){
    evalGland(local, m);
  } else if (model == 13.0){
    vec3 pw3 = warp3(local);
    evalRoot(local, pw3, f, cell, elong, epiW, echo, m);
  } else if (model == 14.0){
    vec3 pw3 = warp3(local);
    evalFascia(local, pw3, beam, m);
  }

  // Subtle paraneural connective halo ONLY around peripheral nerves/trunks/cords (never around C5-C7 roots)
  if (model == 0.0 || (model == 1.0 && tw < 0.2)){
    float off = 2.2 / float(${SLICE_SIZE});
    float pN = 0.50 * sm0.z + 0.125 * (
      texture(tSmooth0, vUv + vec2(off, 0.0)).z + texture(tSmooth0, vUv - vec2(off, 0.0)).z +
      texture(tSmooth0, vUv + vec2(0.0, off)).z + texture(tSmooth0, vUv - vec2(0.0, off)).z
    );
    if (pN > 0.02){
      float shW = smoothstep(0.05, 0.45, pN) * (model == 0.0 ? 0.68 : 0.48);
      vec3 pw3 = warp3(local);
      float shTex = 0.74 + 0.42 * vnoise3s(pw3 * 2.5);
      echo = mix(echo, 0.24, shW);
      m = mix(m, shTex, shW);
    }
  }

  // Superficial epidermis/dermis (0..2.0 mm below transducer footprint)
  float dist = (uConvex > 0.5) ? (length(vec2(uv.x, uv.y + uR0)) - uR0) : uv.y;
  evalSkin(dist * 1000.0, pmm, echo, m, atten);

  float baseAmp = echo * m;
  bool inInj = false;
  if (uInjOn > 0.5){
    vec2 q = (uv - uInjC) / max(uInjR, vec2(1e-4));
    inInj = dot(q, q) < 1.0;
  }
  if (inInj){
    baseAmp = 0.001;
    atten = 0.05;
  } else if (sm1.w > 0.01 && abs(model - 10.0) > 0.5 && abs(model - 11.0) > 0.5){
    // Elevation partial-volume slice blending
    baseAmp = mix(baseAmp, sm1.x * 0.80, sm1.w * 0.60);
    atten = mix(atten, sm1.y, sm1.w * 0.60);
  }

  // Smooth grad(lnZ) in 1/mm at 1.5-texel step (safe for FP16)
  float txStep = 1.5 / float(${SLICE_SIZE});
  float du_mm = 1.5 * (uLM.y - uLM.x) / float(${SLICE_SIZE}) * 1000.0;
  float dv_mm = 1.5 * (uLM.w - uLM.z) / float(${SLICE_SIZE}) * 1000.0;
  float zR = texture(tSmooth0, vUv + vec2(txStep, 0.0)).x;
  float zL = texture(tSmooth0, vUv - vec2(txStep, 0.0)).x;
  float zU = texture(tSmooth0, vUv + vec2(0.0, txStep)).x;
  float zD = texture(tSmooth0, vUv - vec2(0.0, txStep)).x;
  float gx_mm = (zR - zL) / max(2.0 * du_mm, 1e-4);
  float gy_mm = (zU - zD) / max(2.0 * dv_mm, 1e-4);

  // 3x3 neighborhood interface specular params
  float bg_if = 0.0, dif_if = 1.0, sp_if = 1.0;
  bool hasInjEdge = false;
  ivec2 ip = ivec2(clamp(floor(vUv * float(${SLICE_SIZE})), 0.0, float(${SLICE_SIZE - 1})));
  for (int dy = -1; dy <= 1; dy++) for (int dx = -1; dx <= 1; dx++){
    ivec2 np = clamp(ip + ivec2(dx, dy), ivec2(0), ivec2(${SLICE_SIZE - 1}));
    vec4 s0n = texelFetch(tSlice0, np, 0);
    vec4 s1n = texelFetch(tSlice1, np, 0);
    vec4 t1n = trow(s0n.x, 1);
    float mdn = s1n.w;
    if (abs(mdn - 8.0) < 0.5) hasInjEdge = true;
    if (t1n.z > 0.01){
      bg_if = max(bg_if, t1n.z);
      dif_if = min(dif_if, t1n.w);
      sp_if = max(sp_if, trow(s0n.x, 2).w);
    }
  }
  if (bg_if < 0.01){ bg_if = 0.75; dif_if = 0.12; sp_if = 2.0; }
  if (hasInjEdge){ bg_if = max(bg_if, 1.25); dif_if = max(dif_if, 0.22); sp_if = max(sp_if, 2.0); }

  float lungAir = (abs(model - 10.0) < 0.5) ? 1.0 : ((abs(model - 11.0) < 0.5) ? 0.5 : 0.0);
  o0 = vec4(baseAmp, atten, gx_mm, gy_mm);
  o1 = vec4(bg_if, dif_if, sp_if, lungAir);
}`;

const PLEURA_FS = COMMON + /* glsl */ `
uniform sampler2D tSmooth0, tSmooth1, tSlice1, tPlaneField0;
uniform vec4 uLM;
in vec2 vUv; out vec4 oc;
void main(){
  int line = int(gl_FragCoord.x);
  float s = (float(line) + 0.5) / float(${NL});
  float rMax = rayMaxDepth();
  vec2 b2 = beamDir2(s);
  int boneSteps = 0;
  float prevAir = 0.0, prevR = 0.0;
  for (int j = 0; j < ${NS}; j++){
    float r = (float(j) + 0.5) / float(${NS}) * rMax;
    vec2 uv = planeFromBeam(s, r);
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
      vec2 uvCross = (planeFromBeam(s, d_p) - uLM.xz) / (uLM.yw - uLM.xz);
      vec2 g = texture(tPlaneField0, uvCross).zw;
      float gMag = length(g);
      float cosP = gMag > 1e-4 ? abs(dot(g / gMag, b2)) : 0.70;
      vec2 uvIn = (planeFromBeam(s, d_p + 0.0008) - uLM.xz) / (uLM.yw - uLM.xz);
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
uniform sampler2D tSlice0, tSlice1, tSmooth0, tPlaneField0, tPlaneField1, tPleura;
uniform vec4 uLM;
uniform float uNeedleOn, uIfGain, uTime, uScatCell;
uniform vec2 uNeedleA, uNeedleB;
in vec2 vUv;
layout(location = 0) out vec4 o0; // sc.x, sc.y, atten, sc_spec
layout(location = 1) out vec4 o1; // id, tendon, ifLoss_dB, model

void main(){
  int line = int(gl_FragCoord.x);
  float s = (float(line) + 0.5) / float(${NL});
  float rMax = rayMaxDepth();
  float r = vUv.y * rMax;
  float dr = rMax / float(${NS});
  float dr_mm = dr * 1000.0;
  vec2 uv = planeFromBeam(s, r);
  vec2 b2 = beamDir2(s);
  vec3 pmm = (uO + uv.x * uL + uv.y * uD) * 1000.0;

  vec2 uvLM = (uv - uLM.xz) / (uLM.yw - uLM.xz);
  bool inLM = uvLM.x >= 0.0 && uvLM.x <= 1.0 && uvLM.y >= 0.0 && uvLM.y <= 1.0;
  vec4 sl0 = inLM ? texture(tSlice0, uvLM) : vec4(0.0);
  vec4 sl1 = inLM ? texture(tSlice1, uvLM) : vec4(0.0);
  vec4 sm0 = inLM ? texture(tSmooth0, uvLM) : vec4(0.0);
  vec4 pf0 = inLM ? texture(tPlaneField0, uvLM) : vec4(0.102 * 0.72, 0.70, 0.0, 0.0);
  vec4 pf1 = inLM ? texture(tPlaneField1, uvLM) : vec4(0.75, 0.12, 2.0, 0.0);

  float baseAmp = pf0.x;
  float atten = pf0.y;

  // Continuous 3D complex scatterer field correlated across sub-resolution lattice
  float dx_mm = ((uConvex > 0.5) ? (uR0 + r) * 2.0 * uTheta / float(${NL}) : uWidth * max(cos(uSteer), 0.5) / float(${NL})) * 1000.0;
  float corrNorm = sqrt(max(1.0, 0.67 * uScatCell / max(dx_mm, 1e-3)) * max(1.0, 0.67 * uScatCell / max(dr_mm, 1e-3)));
  vec2 sc = (cnoise3(pmm / uScatCell, uSteer) / corrNorm) * baseAmp;

  // Analytic pleura / aerated lung / trachea handling
  vec4 pl = texelFetch(tPleura, ivec2(line, 0), 0);
  bool hasPleura = pl.w > 0.5;
  float d_p = pl.x;

  float texelM = 0.5 * ((uLM.y - uLM.x) + (uLM.w - uLM.z)) / float(${SLICE_SIZE});
  float sigM = 1.25 * texelM;
  float wIf_mm = 2.5066283 * sigM * 1000.0;

  float sc_spec = 0.0;
  float ifLoss_dB = 0.0;

  if (inLM && !(hasPleura && r >= d_p - 3.5 * sigM)){
    vec2 g = pf0.zw;
    float gMag = length(g);
    if (gMag > 1e-4){
      float cosI = abs(dot(g / gMag, b2));
      float R_loc = tanh(0.5 * gMag * wIf_mm);
      float dProf = dr_mm * max(cosI, 0.02) / max(wIf_mm, 1e-4);
      float ang = mix(pf1.y, 1.0, pow(cosI, pf1.z));
      sc_spec = R_loc * dProf * ang * pf1.x * uIfGain;
      if (sm0.w < 0.15){
        ifLoss_dB = clamp(-20.0 * log(max(1.0 - R_loc * R_loc, 1e-4)) / log(10.0) * dProf * 1.6, 0.0, 28.0);
      }
    }
  }

  if (hasPleura){
    float shimmer = 0.5 + 0.5 * sin(uTime * 2.2 + uv.x * 280.0 + hash3(floor(pmm * 0.8)).x * 6.2831853);
    if (abs(r - d_p) < 0.0014){
      float sigPl = 0.00024;
      float R_pl = 0.96 * mix(0.18, 1.0, pow(pl.y, 1.4)) * (0.90 + 0.14 * shimmer);
      sc_spec += R_pl * (dr / (2.5066283 * sigPl)) * exp(-0.5 * pow((r - d_p) / sigPl, 2.0)) * uIfGain * 1.35;
    }
    if (r > d_p + 0.0007){
      atten = pl.z > 0.5 ? 2.2 : 0.60;
      float haze = pl.z > 0.5
        ? (0.016 * exp(-(r - d_p) / 0.016))
        : (0.022 * exp(-(r - d_p) / 0.032) * (0.72 + 0.28 * shimmer));
      sc = (cnoise3(pmm / uScatCell, uSteer) / corrNorm) * haze;
      if (d_p >= 0.004){
        for (int k = 2; k <= 4; k++){
          float rk = pl.z > 0.5 ? (d_p + float(k - 1) * 0.0042) : (float(k) * d_p);
          float sigA = 0.00032 + 0.00008 * float(k - 2);
          float ampA = (pl.z > 0.5 ? 0.24 : 0.36) * pow(0.46, float(k - 2)) * pow(pl.y, 1.2);
          sc_spec += ampA * (dr / (2.5066283 * sigA)) * exp(-0.5 * pow((r - rk) / sigA, 2.0)) * uIfGain;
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
      vec2 nPerp = normalize(vec2(-ab.y, ab.x));
      float cosN = abs(dot(nPerp, b2));
      float nEcho = (0.18 + 0.82 * pow(cosN, 2.5)) * uIfGain * 0.95 * (1.0 - smoothstep(0.00018, 0.00045, dN));
      sc_spec += nEcho;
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

  o0 = vec4(sc.x, sc.y, atten, sc_spec);
  o1 = vec4(sl0.x, sl0.w, ifLoss_dB, sl1.w);
}`;

const BLOCK_FS = COMMON + /* glsl */ `
uniform sampler2D tScat0, tScat1;
in vec2 vUv; out vec4 oc;
void main(){
  int line = int(gl_FragCoord.x), blk = int(gl_FragCoord.y);
  float dzcm = rayMaxDepth() * 100.0 / float(${NS});
  float sumAtt = 0.0, sumIf = 0.0;
  for (int k = 0; k < 8; k++){
    int j = blk * 8 + k;
    sumAtt += texelFetch(tScat0, ivec2(line, j), 0).z * dzcm;
    sumIf += texelFetch(tScat1, ivec2(line, j), 0).z;
  }
  oc = vec4(sumAtt, sumIf, 0.0, 1.0);
}`;

const BLOCK_PREFIX_FS = /* glsl */ `
precision highp float; precision highp sampler2D;
uniform sampler2D tBlock;
in vec2 vUv; out vec4 oc;
void main(){
  int line = int(gl_FragCoord.x), blk = int(gl_FragCoord.y);
  float sumAtt = 0.0, sumIf = 0.0;
  for (int b = 0; b < blk; b++){
    vec2 v = texelFetch(tBlock, ivec2(line, b), 0).xy;
    sumAtt += v.x;
    sumIf += v.y;
  }
  oc = vec4(min(sumAtt, 200.0), min(sumIf, 120.0), 0.0, 1.0);
}`;

const TRANSMIT_FS = COMMON + /* glsl */ `
uniform sampler2D tScat0, tScat1, tBlockPrefix;
uniform vec4 uLM;
uniform float uTGC;
in vec2 vUv; out vec4 oc;
void main(){
  int line = int(gl_FragCoord.x), j = int(gl_FragCoord.y);
  float rMax = rayMaxDepth();
  float dr = rMax / float(${NS});
  float dzcm = rMax * 100.0 / float(${NS});
  int blk = j / 8;
  float sumAtt = texelFetch(tBlockPrefix, ivec2(line, blk), 0).x;
  for (int k = blk * 8; k < j; k++) sumAtt += texelFetch(tScat0, ivec2(line, k), 0).z * dzcm;

  // Delay interface transmission loss by ~2.2*sigM so front cortex stays bright while backing shadows properly
  float texelM = 0.5 * ((uLM.y - uLM.x) + (uLM.w - uLM.z)) / float(${SLICE_SIZE});
  int kDelay = clamp(int(ceil(2.2 * 1.25 * texelM / max(dr, 1e-6))), 2, 12);
  int jDel = max(0, j - kDelay);
  int blkDel = jDel / 8;
  float sumIf = texelFetch(tBlockPrefix, ivec2(line, blkDel), 0).y;
  for (int k = blkDel * 8; k < jDel; k++) sumIf += texelFetch(tScat1, ivec2(line, k), 0).z;

  float rcm = (float(j) + 0.5) / float(${NS}) * rMax * 100.0;
  float netLoss = max(2.0 * uFreq * (sumAtt - uTGC * rcm) + sumIf, -12.0);
  float amp = pow(10.0, -min(netLoss, 120.0) / 20.0);
  vec4 sc0 = texelFetch(tScat0, ivec2(line, j), 0);
  oc = vec4(sc0.xy, sc0.w, amp);
}`;

const SHADOW_BLUR_FS = COMMON + /* glsl */ `
uniform sampler2D tTrans;
uniform float uSigF, uFocus, uZR;
in vec2 vUv; out vec4 oc;
void main(){
  int line = int(gl_FragCoord.x), j = int(gl_FragCoord.y);
  float r = (float(j) + 0.5) / float(${NS}) * rayMaxDepth();
  float sigTx = 0.65 * uSigF * sqrt(1.0 + pow((r - uFocus) / uZR, 2.0));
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
  oc = vec4(c.xy * ampBlur, c.z * ampBlur, ampBlur);
}`;

const LATERAL_FS = COMMON + /* glsl */ `
uniform sampler2D tShadow;
uniform float uSigF, uFocus, uZR;
in vec2 vUv; out vec4 oc;
void main(){
  int line = int(gl_FragCoord.x), j = int(gl_FragCoord.y);
  float r = (float(j) + 0.5) / float(${NS}) * rayMaxDepth();
  float sig = uSigF * sqrt(1.0 + pow((r - uFocus) / uZR, 2.0));
  float spacing = (uConvex > 0.5) ? (uR0 + r) * 2.0 * uTheta / float(${NL}) : uWidth * max(cos(uSteer), 0.5) / float(${NL});
  float sl = max(sig / spacing, 0.35);
  int taps = int(min(ceil(3.0 * sl), 24.0));
  int k0 = max(-taps, -line);
  int k1 = min(taps, ${NL - 1} - line);
  float inv2s2 = -0.5 / (sl * sl);
  vec2 accSpk = vec2(0.0); float w2sum = 0.0;
  float accSpec = 0.0; float w1sum = 0.0;
  for (int k = k0; k <= k1; k++){
    float fk = float(k);
    float w = exp(fk * fk * inv2s2);
    vec3 c = texelFetch(tShadow, ivec2(line + k, j), 0).xyz;
    accSpk += c.xy * w;
    w2sum += w * w;
    accSpec += c.z * w;
    w1sum += w;
  }
  oc = vec4(accSpk / sqrt(max(w2sum, 1e-6)), accSpec / max(w1sum, 1e-6), 1.0);
}`;

const AXIAL_FS = COMMON + /* glsl */ `
uniform sampler2D tLat;
uniform float uSigZ;
in vec2 vUv; out vec4 oc;
void main(){
  int line = int(gl_FragCoord.x), j = int(gl_FragCoord.y);
  float dz = rayMaxDepth() / float(${NS});
  float lam = 1540.0 / (uFreq * 1.0e6);
  float sz = 1.5 * uSigZ / dz;
  float szSpec = 0.85 * uSigZ / dz;
  int taps = int(min(ceil(3.0 * max(sz, szSpec)), 48.0));
  int k0 = max(-taps, -j);
  int k1 = min(taps, ${NS - 1} - j);
  float inv2sz2 = -0.5 / (sz * sz);
  float inv2ss2 = -0.5 / (szSpec * szSpec);
  // Baseband frequency compounding: +-0.18*dph never aliases past Nyquist even at 10-13 MHz
  float dph = 6.2831853 * dz * 2.0 / lam;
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
  float spkScale = 0.30 / sqrt(max(w2sum, 1e-6));
  vec2 a1n = a1 * spkScale;
  vec2 a2n = a2 * spkScale;
  vec2 specV = vec2(sAx * 1.45, 0.0);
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
    float envA = texture(tEnvAngle, clamp(bs.xy, 0.0, 1.0)).x;
    float w = uCompWeight * bs.z;
    prev += vec2(envA * w, w);
  }
  if (uCompFinal > 0.5){
    oc = vec4(prev.x / max(prev.y, 1e-5), 0.0, 0.0, 1.0);
  } else {
    oc = vec4(prev, 0.0, 1.0);
  }
}`;

const LABEL_FS = /* glsl */ `
precision highp float; precision highp int; precision highp sampler2D;
uniform sampler2D tInfo;
in vec2 vUv; out vec4 oc;
void main(){
  vec4 v = texture(tInfo, vUv);
  int id = int(v.x + 0.5);
  oc = vec4(float(id & 255) / 255.0, float((id >> 8) & 255) / 255.0, clamp(v.y, 0.0, 1.0), 1.0);
}`;

function quadPass(fs: string, uniforms: Record<string, THREE.IUniform>) {
  const mat = new THREE.RawShaderMaterial({
    glslVersion: THREE.GLSL3, vertexShader: QUAD_VS, fragmentShader: fs, uniforms,
    depthTest: false, depthWrite: false,
  });
  const scene = new THREE.Scene();
  const mesh = new THREE.Mesh(new THREE.PlaneGeometry(2, 2), mat);
  mesh.frustumCulled = false;
  scene.add(mesh);
  return { scene, mat };
}

export class USSim {
  probe: ProbeSpec = PROBES.convex;
  compoundMode: CompoundMode = 'high';
  elevSlices: 1 | 3 = 3;
  tgc = 0.70;
  ifGain = 1.0;

  readonly rtElevA: THREE.WebGLRenderTarget;
  readonly rtElevB: THREE.WebGLRenderTarget;
  readonly rtSlice: THREE.WebGLRenderTarget;
  readonly rtSmoothTmp: THREE.WebGLRenderTarget;
  readonly rtSmooth: THREE.WebGLRenderTarget;
  readonly rtPlaneField: THREE.WebGLRenderTarget;
  readonly rtPleura: THREE.WebGLRenderTarget;
  readonly rtScat: THREE.WebGLRenderTarget;
  readonly rtLabel: THREE.WebGLRenderTarget;
  readonly rtBlock: THREE.WebGLRenderTarget;
  readonly rtBlockPrefix: THREE.WebGLRenderTarget;
  readonly rtTrans: THREE.WebGLRenderTarget;
  readonly rtShadow: THREE.WebGLRenderTarget;
  readonly rtLat: THREE.WebGLRenderTarget;
  readonly rtEnvTmp: THREE.WebGLRenderTarget;
  readonly rtCompA: THREE.WebGLRenderTarget;
  readonly rtCompB: THREE.WebGLRenderTarget;
  readonly rtEnv: THREE.WebGLRenderTarget;

  private cam = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);
  private pSlice; private pSmoothH; private pSmoothV; private pTissueField;
  private pPleura; private pScat; private pLabel; private pBlock; private pBlockPrefix;
  private pTrans; private pShadow; private pLat; private pAx; private pCompAccum;
  readonly common: Record<string, THREE.IUniform>;
  readonly tissueTex: THREE.DataTexture;

  private _fMinus: PlaneFrame = { origin: new THREE.Vector3(), lat: new THREE.Vector3(), depth: new THREE.Vector3(), elev: new THREE.Vector3(), uMin: 0, uMax: 0, vMin: 0, vMax: 0 };
  private _fPlus: PlaneFrame = { origin: new THREE.Vector3(), lat: new THREE.Vector3(), depth: new THREE.Vector3(), elev: new THREE.Vector3(), uMin: 0, uMax: 0, vMin: 0, vMax: 0 };

  constructor(tissueTable: Float32Array, private label: LabelMap, private boneLabel: LabelMap) {
    const hf = { type: THREE.HalfFloatType, minFilter: THREE.NearestFilter, magFilter: THREE.NearestFilter, depthBuffer: false } as const;
    const hfLin = { type: THREE.HalfFloatType, minFilter: THREE.LinearFilter, magFilter: THREE.LinearFilter, depthBuffer: false } as const;
    const u8 = { type: THREE.UnsignedByteType, minFilter: THREE.NearestFilter, magFilter: THREE.NearestFilter, depthBuffer: false } as const;

    this.rtElevA = new THREE.WebGLRenderTarget(SLICE_SIZE, SLICE_SIZE, { ...hf, count: 2 });
    this.rtElevB = new THREE.WebGLRenderTarget(SLICE_SIZE, SLICE_SIZE, { ...hf, count: 2 });
    this.rtSlice = new THREE.WebGLRenderTarget(SLICE_SIZE, SLICE_SIZE, { ...hf, count: 2 });
    this.rtSmoothTmp = new THREE.WebGLRenderTarget(SLICE_SIZE, SLICE_SIZE, { ...hf, count: 2 });
    this.rtSmooth = new THREE.WebGLRenderTarget(SLICE_SIZE, SLICE_SIZE, { ...hfLin, count: 2 });
    this.rtPlaneField = new THREE.WebGLRenderTarget(SLICE_SIZE, SLICE_SIZE, { ...hfLin, count: 2 });

    this.rtPleura = new THREE.WebGLRenderTarget(NL, 1, hf);
    this.rtScat = new THREE.WebGLRenderTarget(NL, NS, { ...hf, count: 2 });
    this.rtLabel = new THREE.WebGLRenderTarget(LABEL_W, LABEL_H, u8);
    this.rtBlock = new THREE.WebGLRenderTarget(NL, NB, hf);
    this.rtBlockPrefix = new THREE.WebGLRenderTarget(NL, NB, hf);
    this.rtTrans = new THREE.WebGLRenderTarget(NL, NS, hf);
    this.rtShadow = new THREE.WebGLRenderTarget(NL, NS, hf);
    this.rtLat = new THREE.WebGLRenderTarget(NL, NS, hf);
    this.rtEnvTmp = new THREE.WebGLRenderTarget(NL, NS, hfLin);
    this.rtCompA = new THREE.WebGLRenderTarget(NL, NS, hfLin);
    this.rtCompB = new THREE.WebGLRenderTarget(NL, NS, hfLin);
    this.rtEnv = new THREE.WebGLRenderTarget(NL, NS, hfLin);

    this.tissueTex = new THREE.DataTexture(tissueTable, TISSUE_TABLE_W, 4, THREE.RGBAFormat, THREE.FloatType);
    this.tissueTex.needsUpdate = true;

    this.common = {
      uO: { value: new THREE.Vector3() }, uL: { value: new THREE.Vector3() }, uD: { value: new THREE.Vector3() },
      uConvex: { value: 1 }, uR0: { value: 0.05 }, uTheta: { value: 0.5 }, uWidth: { value: 0.04 },
      uDepth: { value: 0.06 }, uFreq: { value: 3.5 }, uSteer: { value: 0 },
      uLM: { value: new THREE.Vector4() },
      uInjOn: { value: 0 }, uInjC: { value: new THREE.Vector2() }, uInjR: { value: new THREE.Vector2(0.01, 0.003) },
      uNeedleOn: { value: 0 }, uNeedleA: { value: new THREE.Vector2() }, uNeedleB: { value: new THREE.Vector2() },
      tA0: { value: label.rtA.textures[0] }, tA1: { value: label.rtA.textures[1] },
      tB0: { value: label.rtB.textures[0] }, tB1: { value: label.rtB.textures[1] },
      tC0: { value: boneLabel.rtA.textures[0] }, tD0: { value: boneLabel.rtB.textures[0] },
      tTissue: { value: this.tissueTex },
    };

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
    });
    this.pTissueField = quadPass(TISSUE_FIELD_FS, {
      ...this.common,
      tSlice0: { value: this.rtSlice.textures[0] }, tSlice1: { value: this.rtSlice.textures[1] },
      tSmooth0: { value: this.rtSmooth.textures[0] }, tSmooth1: { value: this.rtSmooth.textures[1] },
      uTime: { value: 0 },
    });
    this.pPleura = quadPass(PLEURA_FS, {
      ...this.common,
      tSmooth0: { value: this.rtSmooth.textures[0] },
      tSmooth1: { value: this.rtSmooth.textures[1] },
      tSlice1: { value: this.rtSlice.textures[1] },
      tPlaneField0: { value: this.rtPlaneField.textures[0] },
    });
    this.pScat = quadPass(SCATTER_FS, {
      ...this.common,
      tSlice0: { value: this.rtSlice.textures[0] },
      tSlice1: { value: this.rtSlice.textures[1] },
      tSmooth0: { value: this.rtSmooth.textures[0] },
      tPlaneField0: { value: this.rtPlaneField.textures[0] },
      tPlaneField1: { value: this.rtPlaneField.textures[1] },
      tPleura: { value: this.rtPleura.texture },
      uIfGain: { value: this.ifGain },
      uTime: { value: 0 },
      uScatCell: { value: 0.14 },
    });
    this.pLabel = quadPass(LABEL_FS, { tInfo: { value: this.rtScat.textures[1] } });
    this.pBlock = quadPass(BLOCK_FS, {
      ...this.common,
      tScat0: { value: this.rtScat.textures[0] },
      tScat1: { value: this.rtScat.textures[1] },
    });
    this.pBlockPrefix = quadPass(BLOCK_PREFIX_FS, { tBlock: { value: this.rtBlock.texture } });
    this.pTrans = quadPass(TRANSMIT_FS, {
      ...this.common,
      tScat0: { value: this.rtScat.textures[0] },
      tScat1: { value: this.rtScat.textures[1] },
      tBlockPrefix: { value: this.rtBlockPrefix.texture },
      uTGC: { value: this.tgc },
    });
    this.pShadow = quadPass(SHADOW_BLUR_FS, {
      ...this.common,
      tTrans: { value: this.rtTrans.texture },
      uSigF: { value: 0.0005 }, uFocus: { value: 0.04 }, uZR: { value: 0.02 },
    });
    this.pLat = quadPass(LATERAL_FS, {
      ...this.common,
      tShadow: { value: this.rtShadow.texture },
      uSigF: { value: 0.0005 }, uFocus: { value: 0.04 }, uZR: { value: 0.02 },
    });
    this.pAx = quadPass(AXIAL_FS, {
      ...this.common,
      tLat: { value: this.rtLat.texture },
      uSigZ: { value: 0.0002 },
    });
    this.pCompAccum = quadPass(COMPOUND_ACCUM_FS, {
      ...this.common,
      tEnvAngle: { value: this.rtEnvTmp.texture },
      tAccum: { value: this.rtCompA.texture },
      uCompWeight: { value: 1 }, uCompFirst: { value: 1 }, uCompFinal: { value: 1 },
    });
  }

  updatePod(tissueTable: Float32Array, label: LabelMap, boneLabel: LabelMap) {
    (this.tissueTex.image.data as Float32Array).set(tissueTable);
    this.tissueTex.needsUpdate = true;
    this.label = label;
    this.boneLabel = boneLabel;
    this.common.tA0.value = label.rtA.textures[0];
    this.common.tA1.value = label.rtA.textures[1];
    this.common.tB0.value = label.rtB.textures[0];
    this.common.tB1.value = label.rtB.textures[1];
    this.common.tC0.value = boneLabel.rtA.textures[0];
    this.common.tD0.value = boneLabel.rtB.textures[0];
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
    c.uO.value.copy(f.origin); c.uL.value.copy(f.lat); c.uD.value.copy(f.depth);
    c.uConvex.value = p.kind === 'convex' ? 1 : 0;
    c.uR0.value = p.radius; c.uTheta.value = p.thetaMax; c.uWidth.value = p.width;
    c.uDepth.value = p.depth; c.uFreq.value = p.freq;
    c.uLM.value.set(f.uMin, f.uMax, f.vMin, f.vMax);

    this.pTissueField.mat.uniforms.uTime.value = timeSec;
    this.pScat.mat.uniforms.uIfGain.value = this.ifGain;
    this.pScat.mat.uniforms.uTime.value = timeSec;
    this.pScat.mat.uniforms.uScatCell.value = p.kind === 'convex' ? 0.34 : (p.freq > 11.5 ? 0.11 : 0.14);
    this.pTrans.mat.uniforms.uTGC.value = this.tgc;

    // PSF from transducer physics: lambda, F-number, finite element pitch, and focal depth
    const lam = 1540 / (p.freq * 1e6);
    const fnum = p.kind === 'convex' ? 2.2 : 2.1;
    const fwhmFocus = 1.02 * lam * fnum;
    const sigPitch = p.kind === 'convex' ? 0.00055 : 0.00022;
    const sigF = Math.max(fwhmFocus / 2.355, sigPitch);
    const zR = (p.kind === 'convex' ? 0.62 : 0.95) * p.focus;
    this.pShadow.mat.uniforms.uSigF.value = sigF;
    this.pShadow.mat.uniforms.uFocus.value = p.focus;
    this.pShadow.mat.uniforms.uZR.value = zR;
    this.pLat.mat.uniforms.uSigF.value = sigF;
    this.pLat.mat.uniforms.uFocus.value = p.focus;
    this.pLat.mat.uniforms.uZR.value = zR;
    this.pAx.mat.uniforms.uSigZ.value = 0.52 * lam;

    const prev = renderer.getRenderTarget();
    const runPass = (pass: ReturnType<typeof quadPass>, rt: THREE.WebGLRenderTarget) => {
      renderer.setScissorTest(false);
      renderer.setRenderTarget(rt);
      renderer.render(pass.scene, this.cam);
    };

    if (sliceChanged) {
      if (this.elevSlices === 3) {
        const dE = p.kind === 'convex' ? 0.0010 : 0.00055;
        this.fillOffsetFrame(this._fMinus, f, -dE);
        this.label.render(renderer, this._fMinus);
        this.boneLabel.render(renderer, this._fMinus);
        runPass(this.pSlice, this.rtElevA);

        this.fillOffsetFrame(this._fPlus, f, dE);
        this.label.render(renderer, this._fPlus);
        this.boneLabel.render(renderer, this._fPlus);
        runPass(this.pSlice, this.rtElevB);
      }
      this.label.render(renderer, f);
      this.boneLabel.render(renderer, f);
      runPass(this.pSlice, this.rtSlice);

      this.pSmoothH.mat.uniforms.uElevMix.value = this.elevSlices === 3 ? 1 : 0;
      runPass(this.pSmoothH, this.rtSmoothTmp);
      runPass(this.pSmoothV, this.rtSmooth);
      runPass(this.pTissueField, this.rtPlaneField);
    }

    const sched = p.kind === 'convex'
      ? COMPOUND_SCHEDULES[this.compoundMode].convex
      : COMPOUND_SCHEDULES[this.compoundMode].linear;
    const N = sched.length;

    for (let i = 0; i < N; i++) {
      const [steer, weight] = sched[i];
      c.uSteer.value = steer;
      runPass(this.pPleura, this.rtPleura);
      runPass(this.pScat, this.rtScat);
      runPass(this.pBlock, this.rtBlock);
      runPass(this.pBlockPrefix, this.rtBlockPrefix);
      runPass(this.pTrans, this.rtTrans);
      runPass(this.pShadow, this.rtShadow);
      runPass(this.pLat, this.rtLat);

      if (N === 1) {
        runPass(this.pAx, this.rtEnv);
      } else {
        runPass(this.pAx, this.rtEnvTmp);
        const cu = this.pCompAccum.mat.uniforms;
        cu.tAccum.value = (i % 2 === 0) ? this.rtCompA.texture : this.rtCompB.texture;
        cu.uCompFirst.value = i === 0 ? 1 : 0;
        cu.uCompFinal.value = i === N - 1 ? 1 : 0;
        cu.uCompWeight.value = weight;
        const dst = (i === N - 1) ? this.rtEnv : ((i % 2 === 0) ? this.rtCompB : this.rtCompA);
        runPass(this.pCompAccum, dst);
      }
    }

    if (sliceChanged) runPass(this.pLabel, this.rtLabel);
    renderer.setRenderTarget(prev);
  }
}
