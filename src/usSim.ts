import * as THREE from 'three';
import type { LabelMap, PlaneFrame } from './labelmap';
import { TISSUE_TABLE_W } from './tissues';

/**
 * Track A physically based B-mode simulator (convolution model).
 *
 *  1. SCATTER   beam-space tissue resolve -> complex scatterer field
 *               (fixed in 3D body space; fibre-aware microstructure) + specular interface
 *               echoes from acoustic impedance jumps x cos^n(incidence) + local attenuation
 *  2. TRANSMIT  cumulative two-way attenuation along every beam line (bone shadow,
 *               posterior enhancement behind fluid emerge naturally)
 *  3. LATERAL   depth-dependent lateral PSF (focus, beam widening; convex divergence)
 *  4. AXIAL     complex Gabor pulse convolution -> envelope (speckle emerges from physics)
 *  5. DISPLAY   (in display.ts) TGC, log compression, dynamic range, scan conversion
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

const COMMON = /* glsl */ `
precision highp float; precision highp int; precision highp sampler2D;
uniform vec3 uO, uL, uD, uE;
uniform float uConvex, uR0, uTheta, uWidth, uDepth, uFreq;
vec2 planeFromBeam(float s, float r){
  if (uConvex > 0.5){ float th = (s - 0.5) * 2.0 * uTheta; return vec2((uR0 + r) * sin(th), (uR0 + r) * cos(th) - uR0); }
  return vec2((s - 0.5) * uWidth, r);
}
vec2 beamDir2(float s){ if (uConvex > 0.5){ float th = (s - 0.5) * 2.0 * uTheta; return vec2(sin(th), cos(th)); } return vec2(0.0, 1.0); }
`;

const QUAD_VS = /* glsl */ `
precision highp float;
in vec3 position; out vec2 vUv;
void main(){ vUv = position.xy * 0.5 + 0.5; gl_Position = vec4(position.xy, 0.0, 1.0); }`;

export const NOISE_GLSL = /* glsl */ `
uvec3 pcg3d(uvec3 v){
  v = v * 1664525u + 1013904223u;
  v.x += v.y * v.z; v.y += v.z * v.x; v.z += v.x * v.y;
  v ^= v >> 16u;
  v.x += v.y * v.z; v.y += v.z * v.x; v.z += v.x * v.y;
  return v;
}
vec3 hash3(vec3 p){ ivec3 i = ivec3(floor(p)) + ivec3(1 << 20); return vec3(pcg3d(uvec3(i))) * (1.0 / 4294967295.0); }
// Anisotropic 3D Worley noise -> (F1, F2, wall-hash): wall-hash is a per-wall random value from the two nearest cells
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
// 3D organic domain warp bends mathematical Voronoi planes into curved biological fascicle sheaths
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
// curved septum strength: 1 at fascicular walls, 0 inside cells
float septum(vec3 pmm, vec3 f, float cell, float elong, float w){
  return septumW(warp3(pmm), fibreFrame(f), cell, elong, w);
}
// discontinuous wavy perimysial septum: curved short fibroadipose arcs & starry-night echoes (never ruler-straight lines)
float septumR(vec3 pmm, vec3 f, float cell, float elong, float w, float keep){
  return septumRW(warp3(pmm), fibreFrame(f), cell, elong, w, keep);
}
`;

export const RESOLVE_GLSL = /* glsl */ `
uniform sampler2D tA0, tA1, tB0, tB1, tC0, tD0, tTissue;
uniform vec4 uLM; // uMin, uMax, vMin, vMax
uniform float uInjOn, uNeedleOn;
uniform vec2 uInjC, uInjR, uNeedleA, uNeedleB;
vec4 trow(float id, int row){ return texelFetch(tTissue, ivec2(int(id + 0.5), row), 0); }
struct Hit { float id; float tendon; vec3 fib; };
// bone-only label map: accept two-sided closed bone unconditionally, or one-sided only within 6 mm of slice plane (zDist encoded *16)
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
  // Two-sided agreement holds at any organ thickness; unmatched one-sided hits must lie within 6 mm of slice plane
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
float isNerveModel(float md){ return (abs(md - 3.0) < 0.5 || abs(md - 13.0) < 0.5) ? 1.0 : 0.0; }
// muscle -> tendon blend uses the tendon mask; fluid bolus overrides inside ellipsoid
float impedanceAt(vec2 uv){
  if (uInjOn > 0.5){
    vec2 q = (uv - uInjC) / max(uInjR, vec2(1e-4));
    if (dot(q, q) < 1.0) return 1.48;
  }
  Hit h = resolve(uv);
  float z = trow(h.id, 1).y;
  if (trow(h.id, 0).y == 1.0) z = mix(z, 1.92, smoothstep(0.35, 0.7, h.tendon));
  return z;
}
`;

const SLICE_FS = COMMON + RESOLVE_GLSL + /* glsl */ `
in vec2 vUv;
layout(location = 0) out vec4 o0; // id, z, isNerve, tendon
layout(location = 1) out vec4 o1; // fib.xyz, model
void main(){
  vec2 uv = vec2(mix(uLM.x, uLM.y, vUv.x), mix(uLM.z, uLM.w, vUv.y));
  Hit h = resolve(uv);
  float md = h.id > 0.5 ? trow(h.id, 0).y : 0.0;
  float z = trow(h.id, 1).y;
  if (md == 1.0) z = mix(z, 1.92, smoothstep(0.35, 0.7, h.tendon));
  if (uInjOn > 0.5){
    vec2 q = (uv - uInjC) / max(uInjR, vec2(1e-4));
    if (dot(q, q) < 1.0) z = 1.48;
  }
  o0 = vec4(h.id, z, isNerveModel(md), h.tendon);
  o1 = vec4(h.fib, md);
}`;

const SCATTER_FS = COMMON + NOISE_GLSL + /* glsl */ `
uniform sampler2D tTissue, tSlice0, tSlice1;
uniform vec4 uLM;
uniform float uInjOn, uNeedleOn, uIfGain, uSkinMm, uTime;
uniform vec2 uInjC, uInjR, uNeedleA, uNeedleB;
vec4 trow(float id, int row){ return texelFetch(tTissue, ivec2(int(id + 0.5), row), 0); }
struct Hit { float id; float tendon; vec3 fib; };
in vec2 vUv;
layout(location = 0) out vec4 o0; // re, im, atten(dB/cm/MHz), 0
layout(location = 1) out vec4 o1; // id, tendon, interface amp, model
layout(location = 2) out vec4 o2; // fibre xyz
const float PI = 3.14159265;
bool insideInj(vec2 uv){
  if (uInjOn <= 0.5) return false;
  vec2 q = (uv - uInjC) / max(uInjR, vec2(1e-4));
  return dot(q, q) < 1.0;
}
vec4 sliceAt(vec2 uv){
  vec2 t = (uv - uLM.xz) / (uLM.yw - uLM.xz);
  if (t.x < 0.0 || t.x > 1.0 || t.y < 0.0 || t.y > 1.0) return vec4(0.0, 1.58, 0.0, 0.0);
  return texture(tSlice0, t);
}
void main(){
  float s = vUv.x, r = vUv.y * uDepth;
  vec2 uv = planeFromBeam(s, r);
  vec2 b2 = beamDir2(s);
  vec3 beam = normalize(b2.x * uL + b2.y * uD);
  vec3 pw = uO + uv.x * uL + uv.y * uD;      // world position (m)
  vec3 pmm = pw * 1000.0;

  vec2 uvLM = (uv - uLM.xz) / (uLM.yw - uLM.xz);
  bool inLM = uvLM.x >= 0.0 && uvLM.x <= 1.0 && uvLM.y >= 0.0 && uvLM.y <= 1.0;
  vec4 sl0 = inLM ? texture(tSlice0, uvLM) : vec4(0.0, 1.58, 0.0, 0.0);
  vec4 sl1 = inLM ? texture(tSlice1, uvLM) : vec4(0.0, 1.0, 0.0, 0.0);
  Hit h; h.id = sl0.x; h.tendon = sl0.w; h.fib = sl1.xyz;
  vec4 t0 = trow(h.id, 0), t1 = trow(h.id, 1), t3 = trow(h.id, 3);
  float echo = t0.x, model = t0.y, cell = t0.z, elong = t0.w;
  float atten = t1.x;
  bool isArtNerve = (h.id > 0.5 && model == 0.0 && t1.z == 0.0);
  vec3 local = isArtNerve ? pmm : (pmm - t3.xyz * 1000.0);
  vec3 f = normalize(h.fib + 1e-6);
  float perp = 1.0 - abs(dot(beam, f));   // 1 when beam is perpendicular to fibres

  // Compute 360-deg outer collagenous epineurial collar weight when inside any nerve/root/trunk
  float epiW = 0.0;
  if (sl0.z > 0.5){
    float c4 = 0.0;
    if (abs(sliceAt(uv + vec2( 0.00024, 0.0)).x - h.id) > 0.5) c4 += 1.0;
    if (abs(sliceAt(uv + vec2(-0.00024, 0.0)).x - h.id) > 0.5) c4 += 1.0;
    if (abs(sliceAt(uv + vec2(0.0,  0.00024)).x - h.id) > 0.5) c4 += 1.0;
    if (abs(sliceAt(uv + vec2(0.0, -0.00024)).x - h.id) > 0.5) c4 += 1.0;
    float c8 = c4;
    if (abs(sliceAt(uv + vec2( 0.00048, 0.0)).x - h.id) > 0.5) c8 += 1.0;
    if (abs(sliceAt(uv + vec2(-0.00048, 0.0)).x - h.id) > 0.5) c8 += 1.0;
    if (abs(sliceAt(uv + vec2(0.0,  0.00048)).x - h.id) > 0.5) c8 += 1.0;
    if (abs(sliceAt(uv + vec2(0.0, -0.00048)).x - h.id) > 0.5) c8 += 1.0;
    if (abs(sliceAt(uv + vec2( 0.00034,  0.00034)).x - h.id) > 0.5) c8 += 1.0;
    if (abs(sliceAt(uv + vec2(-0.00034,  0.00034)).x - h.id) > 0.5) c8 += 1.0;
    if (abs(sliceAt(uv + vec2( 0.00034, -0.00034)).x - h.id) > 0.5) c8 += 1.0;
    if (abs(sliceAt(uv + vec2(-0.00034, -0.00034)).x - h.id) > 0.5) c8 += 1.0;
    float out1 = c4 * 0.25;
    float out2 = c8 / 12.0;
    epiW = clamp(0.55 * smoothstep(0.05, 0.50, out1) + 0.75 * smoothstep(0.08, 0.45, out2), 0.0, 1.0);
  }

  // ---------- microstructure (curved organic 3D body space) ----------
  float m = 1.0;
  float tw = (model == 1.0) ? smoothstep(0.35, 0.7, h.tendon) : 0.0;
  vec3 pw3 = vec3(0.0);
  bool hasPw3 = false;
  if (model == 0.0){                          // loose areolar / adipose tissue (soft curved lobules)
    float sp = septumR(local, uL, cell * 1.2, 1.7, 0.085, 0.30);
    m = 0.46 + 0.62 * sp;
  } else if (model == 1.0){                   // skeletal muscle: dark hypoechoic fascicles + short wavy perimysium
    pw3 = warp3(local); hasPw3 = true;
    mat3 Fm = fibreFrame(f);
    float s1 = septumRW(pw3, Fm, cell, elong, 0.075, 0.44);
    float s2 = septumRW(pw3 + 17.0, Fm, cell * 2.2, min(elong * 1.1, 4.8), 0.060, 0.34);
    float punct = smoothstep(0.76, 0.94, vnoise3s(pw3 * 0.95));
    float an = mix(0.32, 1.32, perp * perp);
    m = 0.24 + (0.85 * s1 + 1.05 * s2 + 0.55 * punct) * an;
    if (tw > 0.0){
      float sf = septumW(pw3, Fm, 0.42, 9.0, 0.18);
      float mt = (0.58 + 0.92 * sf) * mix(0.18, 1.35, pow(perp, 3.5));
      echo = mix(echo, 0.82, tw); m = mix(m, mt, tw); atten = mix(atten, 1.45, tw);
    }
  } else if (model == 2.0){                   // fibrous (tendon / ligament / capsule / pleura)
    float sf = septum(local, f, cell, min(elong, 8.0), 0.18);
    m = (0.55 + 0.85 * sf) * mix(0.22, 1.30, pow(perp, 3.0));
  } else if (model == 3.0){                   // peripheral nerve / cord / trunk: cylindrical honeycomb fascicles + 360-deg epineurium
    pw3 = warp3(local); hasPw3 = true;
    vec3 lw = local + 0.22 * (pw3 - local);
    mat3 Fn = fibreFrame(f);
    vec3 qn = vec3(dot(lw, Fn[0]), dot(lw, Fn[1]), dot(lw, Fn[2]) / max(elong, 12.0)) / max(cell, 0.75);
    vec3 w2n = worley(qn);
    float sept = 1.0 - smoothstep(0.0, 0.115, w2n.y - w2n.x);
    float core = 0.30 + 0.14 * vnoise3s(local * 2.4);
    m = core + 1.30 * sept;
    if (epiW > 0.001){
      float epiTex = 0.82 + 0.42 * vnoise3s(pw3 * 3.0);
      echo = mix(echo, 0.48, epiW);
      m = mix(m, epiTex, epiW);
    }
  } else if (model == 7.0){                   // fibrocartilage (labrum)
    m = 0.72 + 0.45 * septum(local, f, 0.6, 2.0, 0.2);
  } else if (model == 9.0){                   // lymph node: hypoechoic outer cortex + subtle central echogenic hilum
    float dHil = length(local) / 2.8;
    float hil = exp(-2.0 * dHil * dHil);
    m = 0.52 + 1.75 * hil * (0.65 + 0.50 * vnoise3s(local * 1.9));
  } else if (model == 10.0){                  // aerated lung: A-line reverberation bands & sliding comet-tail scatter
    float slide = sin(uTime * 1.5) * 2.2;
    vec3 lp = local + uL * slide;
    float aline = pow(max(0.0, cos(PI * r / 0.0052)), 10.0);
    float gran = vnoise3s(lp * 1.4);
    m = 0.22 + 0.55 * gran + 2.65 * aline;
  } else if (model == 11.0){                  // trachea / airway: sub-mucosal air reverberation arcs
    float rev = pow(max(0.0, cos(PI * r / 0.0038)), 8.0);
    float gran = vnoise3s(local * 1.8);
    m = 0.20 + 0.45 * gran + 1.65 * rev;
  } else if (model == 12.0){                  // thyroid gland: homogeneous fine isotropic ground-glass parenchyma
    float g1 = vnoise3s(local * 2.3);
    float g2 = vnoise3s(local * 5.1 + 7.4);
    m = 0.80 + 0.30 * g1 + 0.16 * g2;
  } else if (model == 13.0){                  // proximal C5-C7 spinal roots & phrenic n.: solid hypoechoic core + 360-deg epineurial collar
    pw3 = warp3(local); hasPw3 = true;
    vec3 lw = local + 0.20 * (pw3 - local);
    mat3 Fn = fibreFrame(f);
    vec3 qr = vec3(dot(lw, Fn[0]), dot(lw, Fn[1]), dot(lw, Fn[2]) / max(elong, 12.0)) / max(cell, 1.4);
    vec3 w2r = worley(qr);
    float sept = 1.0 - smoothstep(0.0, 0.085, w2r.y - w2r.x);
    m = 0.78 + 0.32 * vnoise3s(pw3 * 1.9) + 0.95 * sept;
    if (epiW > 0.001){
      float epiTex = 0.82 + 0.42 * vnoise3s(pw3 * 3.0);
      echo = mix(echo, 0.46, epiW);
      m = mix(m, epiTex, epiW);
    }
  } else if (model == 14.0){                  // sheet fascia / aponeurotic sheath: solid cross-woven collagen lamina
    pw3 = warp3(local); hasPw3 = true;
    float f1 = vnoise3s(pw3 * 2.2);
    float f2 = vnoise3s(local * 4.6 + 5.3);
    float latAlign = 0.74 + 0.38 * abs(dot(beam, uD));
    m = (0.80 + 0.40 * f1 + 0.22 * f2) * latAlign;
  }

  // Paraneural / interscalene connective-tissue sheath halo in loose fat or thin perimuscular clefts
  if (model == 0.0 || (model == 1.0 && tw < 0.2)){
    float n1 = (sliceAt(uv + vec2(0.00065, 0.0)).z + sliceAt(uv - vec2(0.00065, 0.0)).z
              + sliceAt(uv + vec2(0.0, 0.00065)).z + sliceAt(uv - vec2(0.0, 0.00065)).z) * 0.25;
    if (n1 > 0.01){
      float n2 = (sliceAt(uv + vec2(0.00085, 0.00085)).z + sliceAt(uv + vec2(-0.00085, 0.00085)).z
                + sliceAt(uv + vec2(0.00085, -0.00085)).z + sliceAt(uv + vec2(-0.00085, -0.00085)).z) * 0.25;
      float pn = 0.62 * n1 + 0.38 * n2;
      float sheathW = smoothstep(0.05, 0.46, pn) * (model == 0.0 ? 0.90 : 0.68);
      if (!hasPw3) { pw3 = warp3(local); hasPw3 = true; }
      float shTex = 0.74 + 0.46 * vnoise3s(pw3 * 2.5);
      echo = mix(echo, 0.31, sheathW);
      m = mix(m, shTex, sheathW);
    }
  }
  // layered epidermis/dermis (0..0.65 mm) + laminar superficial subcutis (0.65..2.0 mm)
  float dist = (uConvex > 0.5) ? r : uv.y;
  float dMm = dist * 1000.0;
  if (dMm < 2.0){
    float wDerm = 1.0 - smoothstep(0.42, 0.80, dMm);
    float wSub = (1.0 - wDerm) * (1.0 - smoothstep(1.2, 2.0, dMm));
    float lam = 0.5 + 0.5 * cos(dMm * 5.2 + 1.8 * vnoise3s(pmm * 0.45));
    echo = mix(echo, 0.17, wDerm);
    echo = mix(echo, 0.085 + 0.075 * lam, wSub * 0.75);
    m = mix(m, 0.82 + 0.34 * vnoise3s(pmm * 2.8), wDerm);
    atten = mix(atten, 0.88, wDerm);
  }
  bool inInj = insideInj(uv);
  if (inInj){ echo = 0.001; m = 1.0; atten = 0.05; model = 8.0; }

  // ---------- complex scatterer (Rayleigh speckle seed fixed to tissue) ----------
  vec3 hq = hash3(pmm * 25.0);                 // 0.04 mm lattice in body coordinates
  float g = sqrt(-2.0 * log(max(hq.x, 1e-6)));
  vec2 sc = g * vec2(cos(2.0 * PI * hq.y), sin(2.0 * PI * hq.y)) * echo * m;

  // ---------- anti-aliased multi-scale specular interfaces ----------
  float dr = uDepth / float(${NS});
  vec2 uvPrev = planeFromBeam(s, max(r - dr, 0.0));
  vec4 s0Prev = sliceAt(uvPrev);
  float z1 = sl0.y;
  float z0 = s0Prev.y;
  float R = (z1 - z0) / (z1 + z0);
  float ifa = 0.0;
  if (abs(R) > 1e-4){
    float h1 = 0.00022, h2 = 0.00052;
    float zR1 = sliceAt(uv + vec2(h1, 0.0)).y, zL1 = sliceAt(uv - vec2(h1, 0.0)).y;
    float zU1 = sliceAt(uv + vec2(0.0, h1)).y, zD1 = sliceAt(uv - vec2(0.0, h1)).y;
    float zPP = sliceAt(uv + vec2(h2, h2)).y,  zNP = sliceAt(uv + vec2(-h2, h2)).y;
    float zPN = sliceAt(uv + vec2(h2, -h2)).y, zNN = sliceAt(uv + vec2(-h2, -h2)).y;
    float gx = (zR1 - zL1) * 1.4 + (zPP + zPN - zNP - zNN) * 0.35;
    float gy = (zU1 - zD1) * 1.4 + (zPP + zNP - zPN - zNN) * 0.35;
    vec2 n = vec2(gx, gy);
    float cosI = length(n) > 1e-6 ? abs(dot(normalize(n), b2)) : 0.35;
    float idPrev = s0Prev.x;
    vec4 ta = trow(h.id, 1), tb = trow(idPrev, 1);
    float bg = max(ta.z, tb.z);
    // Use min diffuse roughness so smooth vessel endothelium drops out on vertical walls instead of forming 360-deg rings
    float dif = min(ta.w, tb.w);
    float sp = max(trow(h.id, 2).w, trow(idPrev, 2).w);
    if (inInj || insideInj(uvPrev)){ bg = max(bg, 1.25); dif = max(dif, 0.22); sp = max(sp, 2.0); }
    float ang = mix(dif, 1.0, pow(cosI, sp));
    ifa = abs(R) * ang * bg * uIfGain;
    sc += vec2(ifa * (0.85 + 0.3 * hq.z), 0.0);
  }
  // ---------- block needle shaft + reverberation ----------
  if (uNeedleOn > 0.5){
    vec2 ab = uNeedleB - uNeedleA;
    float ab2 = max(dot(ab, ab), 1e-8);
    float tSeg = clamp(dot(uv - uNeedleA, ab) / ab2, 0.0, 1.0);
    vec2 proj = uNeedleA + ab * tSeg;
    float dN = length(uv - proj);
    if (dN < 0.00045){
      vec2 nPerp = normalize(vec2(-ab.y, ab.x));
      float cosN = abs(dot(nPerp, b2));
      float nEcho = (0.18 + 0.82 * pow(cosN, 2.5)) * uIfGain * 1.45 * (1.0 - smoothstep(0.00018, 0.00045, dN));
      sc += vec2(nEcho, 0.0);
      if (dN < 0.00032) atten = max(atten, 6.0);
    } else {
      float along = dot(uv - proj, b2);
      float latOff = abs(dot(uv - proj, vec2(-b2.y, b2.x)));
      if (along > 0.0 && along < 0.0022 && latOff < 0.00038){
        float ring = exp(-along / 0.00075) * cos(6.2831853 * along / 0.00055);
        sc += vec2(ring * uIfGain * 0.22, 0.0);
      }
    }
  }
  o0 = vec4(sc, atten, 0.0);
  o1 = vec4(h.id, tw > 0.0 ? tw : h.tendon, ifa, model);
  o2 = vec4(f, 0.0);
}`;

const BLOCK_FS = /* glsl */ `
precision highp float; precision highp sampler2D;
uniform sampler2D tScat; uniform float uDepth;
in vec2 vUv; out vec4 oc;
void main(){
  int line = int(gl_FragCoord.x), blk = int(gl_FragCoord.y);
  float dzcm = uDepth * 100.0 / float(${NS});
  float sum = 0.0;
  for (int k = 0; k < 8; k++) sum += texelFetch(tScat, ivec2(line, blk * 8 + k), 0).z * dzcm;
  oc = vec4(sum, 0.0, 0.0, 1.0);
}`;

const BLOCK_PREFIX_FS = /* glsl */ `
precision highp float; precision highp sampler2D;
uniform sampler2D tBlock;
in vec2 vUv; out vec4 oc;
void main(){
  int line = int(gl_FragCoord.x), blk = int(gl_FragCoord.y);
  float sum = 0.0;
  for (int b = 0; b < blk; b++) sum += texelFetch(tBlock, ivec2(line, b), 0).x;
  oc = vec4(min(sum, 200.0), 0.0, 0.0, 1.0);
}`;

const TRANSMIT_FS = /* glsl */ `
precision highp float; precision highp sampler2D;
uniform sampler2D tScat, tBlockPrefix; uniform float uDepth, uFreq;
in vec2 vUv; out vec4 oc;
void main(){
  int line = int(gl_FragCoord.x), j = int(gl_FragCoord.y);
  int blk = j / 8;
  float dzcm = uDepth * 100.0 / float(${NS});
  float sum = texelFetch(tBlockPrefix, ivec2(line, blk), 0).x;
  for (int k = blk * 8; k < j; k++) sum += texelFetch(tScat, ivec2(line, k), 0).z * dzcm;
  // two-way amplitude attenuation pre-multiplied onto complex scatterer
  float amp = pow(10.0, -2.0 * uFreq * min(sum, 200.0) / 20.0);
  vec2 sc = texelFetch(tScat, ivec2(line, j), 0).xy;
  oc = vec4(sc * amp, amp, 1.0);
}`;

const LATERAL_FS = COMMON + /* glsl */ `
uniform sampler2D tTrans; uniform float uSigF, uFocus, uZR;
in vec2 vUv; out vec4 oc;
void main(){
  int line = int(gl_FragCoord.x), j = int(gl_FragCoord.y);
  float r = (float(j) + 0.5) / float(${NS}) * uDepth;
  float sig = uSigF * sqrt(1.0 + pow((r - uFocus) / uZR, 2.0));               // m
  float spacing = (uConvex > 0.5) ? (uR0 + r) * 2.0 * uTheta / float(${NL}) : uWidth / float(${NL});
  float sl = max(sig / spacing, 0.35);
  int taps = int(min(ceil(3.0 * sl), 24.0));
  int k0 = max(-taps, -line);
  int k1 = min(taps, ${NL} - 1 - line);
  float inv2s2 = -0.5 / (sl * sl);
  vec2 acc = vec2(0.0); float wsum = 0.0;
  for (int k = k0; k <= k1; k++){
    float fk = float(k);
    float w = exp(fk * fk * inv2s2);
    vec2 c = texelFetch(tTrans, ivec2(line + k, j), 0).xy;
    acc += c * w; wsum += w * w;
  }
  oc = vec4(acc / sqrt(max(wsum, 1e-6)), 0.0, 1.0);
}`;

const AXIAL_FS = /* glsl */ `
precision highp float; precision highp sampler2D;
uniform sampler2D tLat; uniform float uDepth, uFreq, uSigZ;
in vec2 vUv; out vec4 oc;
// frequency compounding: two sub-band pulses (f0*0.82, f0*1.18), each ~1.5x longer, envelopes averaged
void main(){
  int line = int(gl_FragCoord.x), j = int(gl_FragCoord.y);
  float dz = uDepth / float(${NS});
  float lam = 1540.0 / (uFreq * 1.0e6);
  float sz = 1.5 * uSigZ / dz;
  int taps = int(min(ceil(3.0 * sz), 48.0));
  int k0 = max(-taps, -j);
  int k1 = min(taps, ${NS} - 1 - j);
  float inv2sz2 = -0.5 / (sz * sz);
  float dph = 6.2831853 * dz * 2.0 / lam;   // round-trip phase step per sample at f0
  float ph0 = float(k0) * dph;
  vec2 step1 = vec2(cos(dph * 0.82), sin(dph * 0.82));
  vec2 step2 = vec2(cos(dph * 1.18), sin(dph * 1.18));
  vec2 p1 = vec2(cos(ph0 * 0.82), sin(ph0 * 0.82));
  vec2 p2 = vec2(cos(ph0 * 1.18), sin(ph0 * 1.18));
  vec2 a1 = vec2(0.0), a2 = vec2(0.0); float wsum = 0.0;
  for (int k = k0; k <= k1; k++){
    float fk = float(k);
    float e = exp(fk * fk * inv2sz2);
    vec2 c = texelFetch(tLat, ivec2(line, j + k), 0).xy * e;
    a1 += vec2(c.x * p1.x - c.y * p1.y, c.x * p1.y + c.y * p1.x);
    a2 += vec2(c.x * p2.x - c.y * p2.y, c.x * p2.y + c.y * p2.x);
    wsum += e * e;
    p1 = vec2(p1.x * step1.x - p1.y * step1.y, p1.x * step1.y + p1.y * step1.x);
    p2 = vec2(p2.x * step2.x - p2.y * step2.y, p2.x * step2.y + p2.y * step2.x);
  }
  float env = 0.30 * 0.5 * (length(a1) + length(a2)) / sqrt(max(wsum, 1e-6));
  oc = vec4(env, 0.0, 0.0, 1.0);
}`;

const LABEL_FS = /* glsl */ `
precision highp float; precision highp sampler2D;
uniform sampler2D tInfo;
in vec2 vUv; out vec4 oc;
void main(){
  vec4 v = texture(tInfo, vUv);
  oc = vec4(v.x / 255.0, clamp(v.y, 0.0, 1.0), 0.0, 1.0);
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
  ifGain = 9.2;
  readonly rtSlice: THREE.WebGLRenderTarget;
  readonly rtScat: THREE.WebGLRenderTarget;
  readonly rtLabel: THREE.WebGLRenderTarget;
  readonly rtBlock: THREE.WebGLRenderTarget;
  readonly rtBlockPrefix: THREE.WebGLRenderTarget;
  readonly rtTrans: THREE.WebGLRenderTarget;
  readonly rtLat: THREE.WebGLRenderTarget;
  readonly rtEnv: THREE.WebGLRenderTarget;
  private cam = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);
  private pSlice; private pScat; private pLabel; private pBlock; private pBlockPrefix; private pTrans; private pLat; private pAx;
  readonly common: Record<string, THREE.IUniform>;
  readonly tissueTex: THREE.DataTexture;

  constructor(tissueTable: Float32Array, private label: LabelMap, boneLabel: LabelMap) {
    const hf = { type: THREE.HalfFloatType, minFilter: THREE.NearestFilter, magFilter: THREE.NearestFilter, depthBuffer: false } as const;
    const u8 = { type: THREE.UnsignedByteType, minFilter: THREE.NearestFilter, magFilter: THREE.NearestFilter, depthBuffer: false } as const;
    this.rtSlice = new THREE.WebGLRenderTarget(512, 512, { ...hf, count: 2 });
    this.rtScat = new THREE.WebGLRenderTarget(NL, NS, { ...hf, count: 3 });
    this.rtLabel = new THREE.WebGLRenderTarget(LABEL_W, LABEL_H, u8);
    this.rtBlock = new THREE.WebGLRenderTarget(NL, NB, hf);
    this.rtBlockPrefix = new THREE.WebGLRenderTarget(NL, NB, hf);
    this.rtTrans = new THREE.WebGLRenderTarget(NL, NS, hf);
    this.rtLat = new THREE.WebGLRenderTarget(NL, NS, hf);
    this.rtEnv = new THREE.WebGLRenderTarget(NL, NS, { type: THREE.HalfFloatType, minFilter: THREE.LinearFilter, magFilter: THREE.LinearFilter, depthBuffer: false });
    this.tissueTex = new THREE.DataTexture(tissueTable, TISSUE_TABLE_W, 4, THREE.RGBAFormat, THREE.FloatType);
    this.tissueTex.needsUpdate = true;

    this.common = {
      uO: { value: new THREE.Vector3() }, uL: { value: new THREE.Vector3() },
      uD: { value: new THREE.Vector3() }, uE: { value: new THREE.Vector3() },
      uConvex: { value: 1 }, uR0: { value: 0.05 }, uTheta: { value: 0.5 }, uWidth: { value: 0.04 },
      uDepth: { value: 0.06 }, uFreq: { value: 3.5 },
      uLM: { value: new THREE.Vector4() },
      uInjOn: { value: 0 }, uInjC: { value: new THREE.Vector2() }, uInjR: { value: new THREE.Vector2(0.01, 0.003) },
      uNeedleOn: { value: 0 }, uNeedleA: { value: new THREE.Vector2() }, uNeedleB: { value: new THREE.Vector2() },
      tA0: { value: label.rtA.textures[0] }, tA1: { value: label.rtA.textures[1] },
      tB0: { value: label.rtB.textures[0] }, tB1: { value: label.rtB.textures[1] },
      tC0: { value: boneLabel.rtA.textures[0] }, tD0: { value: boneLabel.rtB.textures[0] },
      tTissue: { value: this.tissueTex },
    };
    this.pSlice = quadPass(SLICE_FS, { ...this.common });
    this.pScat = quadPass(SCATTER_FS, {
      ...this.common,
      tSlice0: { value: this.rtSlice.textures[0] },
      tSlice1: { value: this.rtSlice.textures[1] },
      uIfGain: { value: this.ifGain },
      uSkinMm: { value: 1.6 },
      uTime: { value: 0 },
    });
    this.pLabel = quadPass(LABEL_FS, { tInfo: { value: this.rtScat.textures[1] } });
    this.pBlock = quadPass(BLOCK_FS, { tScat: { value: this.rtScat.textures[0] }, uDepth: this.common.uDepth });
    this.pBlockPrefix = quadPass(BLOCK_PREFIX_FS, { tBlock: { value: this.rtBlock.texture } });
    this.pTrans = quadPass(TRANSMIT_FS, {
      tScat: { value: this.rtScat.textures[0] }, tBlockPrefix: { value: this.rtBlockPrefix.texture },
      uDepth: this.common.uDepth, uFreq: this.common.uFreq,
    });
    this.pLat = quadPass(LATERAL_FS, {
      ...this.common, tTrans: { value: this.rtTrans.texture },
      uSigF: { value: 0.0005 }, uFocus: { value: 0.04 }, uZR: { value: 0.02 },
    });
    this.pAx = quadPass(AXIAL_FS, {
      tLat: { value: this.rtLat.texture }, uDepth: this.common.uDepth, uFreq: this.common.uFreq,
      uSigZ: { value: 0.0002 },
    });
  }

  updatePod(tissueTable: Float32Array, label: LabelMap, boneLabel: LabelMap) {
    (this.tissueTex.image.data as Float32Array).set(tissueTable);
    this.tissueTex.needsUpdate = true;
    this.label = label;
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

  run(renderer: THREE.WebGLRenderer, f: PlaneFrame, timeSec = 0, sliceChanged = true) {
    const p = this.probe, c = this.common;
    c.uO.value.copy(f.origin); c.uL.value.copy(f.lat); c.uD.value.copy(f.depth); c.uE.value.copy(f.elev);
    c.uConvex.value = p.kind === 'convex' ? 1 : 0;
    c.uR0.value = p.radius; c.uTheta.value = p.thetaMax; c.uWidth.value = p.width;
    c.uDepth.value = p.depth; c.uFreq.value = p.freq;
    c.uLM.value.set(f.uMin, f.uMax, f.vMin, f.vMax);
    this.pScat.mat.uniforms.uIfGain.value = this.ifGain;
    this.pScat.mat.uniforms.uTime.value = timeSec;
    // PSF from transducer physics: lambda, F-number, finite element pitch, and focal depth
    const lam = 1540 / (p.freq * 1e6);
    const fnum = p.kind === 'convex' ? 2.2 : 2.1;
    const fwhmFocus = 1.02 * lam * fnum;                  // diffraction FWHM at focus
    const sigPitch = p.kind === 'convex' ? 0.00036 : 0.00022; // element pitch & spatial compounding floor
    this.pLat.mat.uniforms.uSigF.value = Math.max(fwhmFocus / 2.355, sigPitch);
    this.pLat.mat.uniforms.uFocus.value = p.focus;
    this.pLat.mat.uniforms.uZR.value = (p.kind === 'convex' ? 1.2 : 0.95) * p.focus;  // dynamic receive focus keeps the beam narrow
    this.pAx.mat.uniforms.uSigZ.value = 0.52 * lam;       // ~2-cycle broadband pulse

    const prev = renderer.getRenderTarget();
    const runPass = (pass: ReturnType<typeof quadPass>, rt: THREE.WebGLRenderTarget) => {
      renderer.setRenderTarget(rt);
      renderer.render(pass.scene, this.cam);
    };
    if (sliceChanged) runPass(this.pSlice, this.rtSlice);
    runPass(this.pScat, this.rtScat);
    if (sliceChanged) runPass(this.pLabel, this.rtLabel);
    runPass(this.pBlock, this.rtBlock);
    runPass(this.pBlockPrefix, this.rtBlockPrefix);
    runPass(this.pTrans, this.rtTrans);
    runPass(this.pLat, this.rtLat);
    runPass(this.pAx, this.rtEnv);
    renderer.setRenderTarget(prev);
  }
}
