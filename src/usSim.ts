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
  vec3 c1 = vec3(0.0), c2 = vec3(0.0);
  for (int z = -1; z <= 1; z++) for (int y = -1; y <= 1; y++) for (int x = -1; x <= 1; x++){
    vec3 o = vec3(float(x), float(y), float(z));
    vec3 d = o + hash3(c + o) - fr;
    float dd = dot(d, d);
    if (dd < f1){ f2 = f1; c2 = c1; f1 = dd; c1 = c + o; } else if (dd < f2){ f2 = dd; c2 = c + o; }
  }
  vec3 hw = hash3(c1 + c2 * 1.618 + 0.5 * (c1 * c2));
  return vec3(sqrt(f1), sqrt(f2), hw.x);
}
mat3 fibreFrame(vec3 f){
  vec3 r = abs(f.y) < 0.85 ? vec3(0.0, 1.0, 0.0) : vec3(1.0, 0.0, 0.0);
  vec3 a = normalize(cross(f, r)); vec3 b = cross(f, a);
  return mat3(a, b, f);
}
// septum strength: 1 at cell walls, 0 inside cells
float septum(vec3 pmm, vec3 f, float cell, float elong, float w){
  mat3 F = fibreFrame(f);
  vec3 q = vec3(dot(pmm, F[0]), dot(pmm, F[1]), dot(pmm, F[2]) / elong) / cell;
  vec3 w2 = worley(q);
  return 1.0 - smoothstep(0.0, w, w2.y - w2.x);
}
// irregular septum: only a fraction keep of walls is present, each with random strength
float septumR(vec3 pmm, vec3 f, float cell, float elong, float w, float keep){
  mat3 F = fibreFrame(f);
  vec3 q = vec3(dot(pmm, F[0]), dot(pmm, F[1]), dot(pmm, F[2]) / elong) / cell;
  vec3 w2 = worley(q);
  float s = 1.0 - smoothstep(0.0, w, w2.y - w2.x);
  float k = smoothstep(1.0 - keep, 1.0 - keep + 0.15, w2.z);
  return s * k * (0.45 + 0.55 * fract(w2.z * 7.31));
}
`;

export const RESOLVE_GLSL = /* glsl */ `
uniform sampler2D tA0, tA1, tB0, tB1, tC0, tD0, tTissue;
uniform vec4 uLM; // uMin, uMax, vMin, vMax
uniform float uInjOn, uNeedleOn;
uniform vec2 uInjC, uInjR, uNeedleA, uNeedleB;
vec4 trow(float id, int row){ return texelFetch(tTissue, ivec2(int(id + 0.5), row), 0); }
struct Hit { float id; float tendon; vec3 fib; };
// bone-only label map: rigid tissue overrides interpenetrating soft-tissue meshes
float boneAt(vec2 ta, vec2 tb){
  vec4 c = texture(tC0, ta), d = texture(tD0, tb);
  if (c.y > 0.5) return c.x;
  if (d.y > 0.5) return d.x;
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
  if (ba && bb){
    if (abs(a.x - b.x) < 0.5){
      h.id = a.x; h.tendon = 0.5 * (a.z + b.z);
      vec3 fa = texture(tA1, ta).xyz, fb = texture(tB1, tb).xyz;
      h.fib = normalize(fa + (dot(fa, fb) < 0.0 ? -fb : fb) + 1e-5);
    } else if (a.w >= b.w){ h.id = a.x; h.tendon = a.z; h.fib = texture(tA1, ta).xyz; }   // w = anatomical rank
    else { h.id = b.x; h.tendon = b.z; h.fib = texture(tB1, tb).xyz; }
  } else if (ba){ h.id = a.x; h.tendon = a.z; h.fib = texture(tA1, ta).xyz; }
  else if (bb){ h.id = b.x; h.tendon = b.z; h.fib = texture(tB1, tb).xyz; }
  return h;
}
float idOnly(vec2 uv){
  float tx = (uv.x - uLM.x) / (uLM.y - uLM.x);
  float ty = (uv.y - uLM.z) / (uLM.w - uLM.z);
  if (tx < 0.0 || tx > 1.0 || ty < 0.0 || ty > 1.0) return 0.0;
  vec2 ta = vec2(1.0 - tx, ty), tb = vec2(tx, ty);
  float bone = boneAt(ta, tb);
  if (bone > 0.5) return bone;
  vec4 a = texture(tA0, ta), b = texture(tB0, tb);
  bool ba = a.y > 0.5, bb = b.y > 0.5;
  if (ba && bb) return (abs(a.x - b.x) < 0.5 || a.w >= b.w) ? a.x : b.x;
  if (ba) return a.x; if (bb) return b.x; return 0.0;
}
// muscle -> tendon blend uses the tendon mask; fluid bolus overrides inside ellipsoid
float impedanceAt(vec2 uv){
  if (uInjOn > 0.5){
    vec2 q = (uv - uInjC) / max(uInjR, vec2(1e-4));
    if (dot(q, q) < 1.0) return 1.48;
  }
  Hit h = resolve(uv);
  float z = trow(h.id, 1).y;
  if (trow(h.id, 0).y == 1.0) z = mix(z, 1.95, smoothstep(0.35, 0.7, h.tendon));
  return z;
}
`;

const SCATTER_FS = COMMON + NOISE_GLSL + RESOLVE_GLSL + /* glsl */ `
uniform float uIfGain, uSkinMm, uTime;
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
void main(){
  float s = vUv.x, r = vUv.y * uDepth;
  vec2 uv = planeFromBeam(s, r);
  vec2 b2 = beamDir2(s);
  vec3 beam = normalize(b2.x * uL + b2.y * uD);
  vec3 pw = uO + uv.x * uL + uv.y * uD;      // world position (m)
  vec3 pmm = pw * 1000.0;

  Hit h = resolve(uv);
  vec4 t0 = trow(h.id, 0), t1 = trow(h.id, 1), t3 = trow(h.id, 3);
  float echo = t0.x, model = t0.y, cell = t0.z, elong = t0.w;
  float atten = t1.x;
  bool isArtNerve = (h.id > 0.5 && model == 0.0 && t1.z == 0.0);
  vec3 local = isArtNerve ? pmm : (pmm - t3.xyz * 1000.0);
  vec3 f = normalize(h.fib + 1e-6);
  float perp = 1.0 - abs(dot(beam, f));   // 1 when beam is perpendicular to fibres

  // ---------- microstructure (fixed in body space) ----------
  float m = 1.0;
  float tw = (model == 1.0) ? smoothstep(0.35, 0.7, h.tendon) : 0.0;
  if (model == 0.0){                          // softer subcutaneous lobules + horizontal septa
    float sp = septumR(local, uL, cell * 1.6, 4.2, 0.030, 0.38);
    m = 0.30 + 1.05 * sp;
  } else if (model == 1.0){                   // skeletal muscle: dark fascicles + bright perimysium
    float s1 = septumR(local, f, cell, elong, 0.05, 0.6);
    float s2 = septumR(local + 17.0, f, cell * 3.6, elong * 1.4, 0.04, 0.5);
    float an = mix(0.30, 1.4, perp * perp);
    m = 0.16 + (1.1 * s1 + 1.7 * s2) * an;
    if (tw > 0.0){
      float sf = septum(local, f, 0.38, 14.0, 0.2);
      float mt = (0.6 + 1.1 * sf) * mix(0.12, 1.45, pow(perp, 4.0));
      echo = mix(echo, 1.0, tw); m = mix(m, mt, tw); atten = mix(atten, 1.6, tw);
    }
  } else if (model == 2.0){                   // fibrous (tendon / ligament / capsule / fascia / pleura)
    float sf = septum(local, f, cell, elong, 0.2);
    m = (0.6 + 1.1 * sf) * mix(0.15, 1.45, pow(perp, 4.0));
  } else if (model == 3.0){                   // nerve: dark round fascicles inside honeycomb epineurium
    mat3 Fn = fibreFrame(f);
    vec3 qn = vec3(dot(local, Fn[0]), dot(local, Fn[1]), dot(local, Fn[2]) / max(elong, 1.0)) / (cell * 0.85);
    vec3 w2n = worley(qn);
    float edge = 1.0 - smoothstep(0.0, 0.16, w2n.y - w2n.x);
    float rim = smoothstep(0.18, 0.46, w2n.x);
    m = 0.14 + 0.55 * rim + 1.65 * edge;
  } else if (model == 7.0){                   // fibrocartilage (labrum)
    m = 0.75 + 0.5 * septum(local, f, 0.6, 2.0, 0.2);
  } else if (model == 9.0){                   // lymph node: hypoechoic cortex, echogenic hilum
    m = 0.8 + 0.6 * septum(local, vec3(0, 1, 0), 0.9, 1.0, 0.15);
  } else if (model == 10.0){                  // aerated lung: A-line reverberation bands & sliding comet-tail scatter
    float slide = sin(uTime * 1.5) * 2.2;
    vec3 lp = local + uL * slide;
    float aline = exp(-6.0 * abs(fract(r / 0.0115) - 0.5));
    float gran = septum(lp, uL, 1.3, 3.0, 0.12);
    m = 0.28 + 0.85 * gran + 1.35 * aline;
  } else if (model == 11.0){                  // trachea / airway: reverberant air-mucosal ring
    float rev = exp(-7.0 * abs(fract(r / 0.0055) - 0.5));
    m = 0.22 + 1.15 * rev;
  } else if (model == 12.0){                  // homogeneous fine parenchyma (thyroid gland)
    m = 0.86 + 0.44 * septum(local, vec3(0, 1, 0), 0.42, 1.2, 0.12);
  }
  // dermis under the transducer (skin surface = probe face)
  float dist = (uConvex > 0.5) ? r : uv.y;
  if (dist < uSkinMm * 0.001){ echo = 1.05; m = 0.75 + 0.5 * hash3(pmm * 12.0).x; atten = 1.2; }
  bool inInj = insideInj(uv);
  if (inInj){ echo = 0.016; m = 1.0; atten = 0.05; model = 8.0; }

  // ---------- complex scatterer (Rayleigh speckle seed fixed to tissue) ----------
  vec3 hq = hash3(pmm * 25.0);                 // 0.04 mm lattice in body coordinates
  float g = sqrt(-2.0 * log(max(hq.x, 1e-6)));
  vec2 sc = g * vec2(cos(2.0 * PI * hq.y), sin(2.0 * PI * hq.y)) * echo * m;

  // ---------- specular interfaces ----------
  float dr = uDepth / float(${NS});
  vec2 uvPrev = planeFromBeam(s, max(r - dr, 0.0));
  float z1 = impedanceAt(uv);
  float z0 = impedanceAt(uvPrev);
  float R = (z1 - z0) / (z1 + z0);
  float ifa = 0.0;
  if (abs(R) > 1e-4){
    float hstep = 0.00025;
    vec2 L2 = vec2(1.0, 0.0), D2 = vec2(0.0, 1.0);
    float gx = impedanceAt(uv + L2 * hstep) - impedanceAt(uv - L2 * hstep);
    float gy = impedanceAt(uv + D2 * hstep) - impedanceAt(uv - D2 * hstep);
    vec2 n = vec2(gx, gy);
    float cosI = length(n) > 1e-6 ? abs(dot(normalize(n), b2)) : 1.0;
    float idPrev = idOnly(uvPrev);
    vec4 ta = trow(h.id, 1), tb = trow(idPrev, 1);
    float bg = max(ta.z, tb.z), dif = max(ta.w, tb.w);
    float sp = max(trow(h.id, 2).w, trow(idPrev, 2).w);
    if (inInj || insideInj(uvPrev)){ bg = max(bg, 1.25); dif = max(dif, 0.25); sp = max(sp, 2.0); }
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

const TRANSMIT_FS = /* glsl */ `
precision highp float; precision highp sampler2D;
uniform sampler2D tScat, tBlock; uniform float uDepth, uFreq;
in vec2 vUv; out vec4 oc;
void main(){
  int line = int(gl_FragCoord.x), j = int(gl_FragCoord.y);
  int blk = j / 8;
  float dzcm = uDepth * 100.0 / float(${NS});
  float sum = 0.0;
  for (int b = 0; b < ${NB}; b++){ if (b >= blk) break; sum += texelFetch(tBlock, ivec2(line, b), 0).x; }
  for (int k = blk * 8; k < j; k++) sum += texelFetch(tScat, ivec2(line, k), 0).z * dzcm;
  // two-way amplitude attenuation
  float amp = pow(10.0, -2.0 * uFreq * sum / 20.0);
  oc = vec4(amp, sum, 0.0, 1.0);
}`;

const LATERAL_FS = COMMON + /* glsl */ `
uniform sampler2D tScat, tTrans; uniform float uSigF, uFocus, uZR;
in vec2 vUv; out vec4 oc;
void main(){
  int line = int(gl_FragCoord.x), j = int(gl_FragCoord.y);
  float r = (float(j) + 0.5) / float(${NS}) * uDepth;
  float sig = uSigF * sqrt(1.0 + pow((r - uFocus) / uZR, 2.0));               // m
  float spacing = (uConvex > 0.5) ? (uR0 + r) * 2.0 * uTheta / float(${NL}) : uWidth / float(${NL});
  float sl = max(sig / spacing, 0.35);
  int taps = int(min(ceil(3.0 * sl), 24.0));
  vec2 acc = vec2(0.0); float wsum = 0.0;
  for (int k = -24; k <= 24; k++){
    if (k < -taps || k > taps) continue;
    int li = line + k; if (li < 0 || li >= ${NL}) continue;
    float w = exp(-0.5 * float(k * k) / (sl * sl));
    vec2 c = texelFetch(tScat, ivec2(li, j), 0).xy * texelFetch(tTrans, ivec2(li, j), 0).x;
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
  vec2 a1 = vec2(0.0), a2 = vec2(0.0); float wsum = 0.0;
  for (int k = -48; k <= 48; k++){
    if (k < -taps || k > taps) continue;
    int jj = j + k; if (jj < 0 || jj >= ${NS}) continue;
    float e = exp(-0.5 * float(k * k) / (sz * sz));
    float ph = 6.2831853 * float(k) * dz * 2.0 / lam;   // round-trip phase at f0
    vec2 c = texelFetch(tLat, ivec2(line, jj), 0).xy;
    vec2 h1 = e * vec2(cos(ph * 0.82), sin(ph * 0.82));
    vec2 h2 = e * vec2(cos(ph * 1.18), sin(ph * 1.18));
    a1 += vec2(c.x * h1.x - c.y * h1.y, c.x * h1.y + c.y * h1.x);
    a2 += vec2(c.x * h2.x - c.y * h2.y, c.x * h2.y + c.y * h2.x);
    wsum += e * e;
  }
  float env = 0.5 * (length(a1) + length(a2)) / sqrt(max(wsum, 1e-6));
  oc = vec4(env, 0.0, 0.0, 1.0);
}`;

const LABEL_FS = /* glsl */ `
precision highp float; precision highp sampler2D;
uniform sampler2D tInfo;
in vec2 vUv; out vec4 oc;
void main(){ oc = texture(tInfo, vUv); }`;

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
  ifGain = 14.0;
  readonly rtScat: THREE.WebGLRenderTarget;
  readonly rtLabel: THREE.WebGLRenderTarget;
  readonly rtBlock: THREE.WebGLRenderTarget;
  readonly rtTrans: THREE.WebGLRenderTarget;
  readonly rtLat: THREE.WebGLRenderTarget;
  readonly rtEnv: THREE.WebGLRenderTarget;
  private cam = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);
  private pScat; private pLabel; private pBlock; private pTrans; private pLat; private pAx;
  readonly common: Record<string, THREE.IUniform>;
  readonly tissueTex: THREE.DataTexture;

  constructor(tissueTable: Float32Array, private label: LabelMap, boneLabel: LabelMap) {
    const f = { type: THREE.FloatType, minFilter: THREE.NearestFilter, magFilter: THREE.NearestFilter, depthBuffer: false } as const;
    this.rtScat = new THREE.WebGLRenderTarget(NL, NS, { ...f, count: 3 });
    this.rtLabel = new THREE.WebGLRenderTarget(LABEL_W, LABEL_H, f);
    this.rtBlock = new THREE.WebGLRenderTarget(NL, NB, f);
    this.rtTrans = new THREE.WebGLRenderTarget(NL, NS, f);
    this.rtLat = new THREE.WebGLRenderTarget(NL, NS, f);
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
    this.pScat = quadPass(SCATTER_FS, {
      ...this.common,
      uIfGain: { value: this.ifGain },
      uSkinMm: { value: 1.6 },
      uTime: { value: 0 },
    });
    this.pLabel = quadPass(LABEL_FS, { tInfo: { value: this.rtScat.textures[1] } });
    this.pBlock = quadPass(BLOCK_FS, { tScat: { value: this.rtScat.textures[0] }, uDepth: this.common.uDepth });
    this.pTrans = quadPass(TRANSMIT_FS, {
      tScat: { value: this.rtScat.textures[0] }, tBlock: { value: this.rtBlock.texture },
      uDepth: this.common.uDepth, uFreq: this.common.uFreq,
    });
    this.pLat = quadPass(LATERAL_FS, {
      ...this.common, tScat: { value: this.rtScat.textures[0] }, tTrans: { value: this.rtTrans.texture },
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

  run(renderer: THREE.WebGLRenderer, f: PlaneFrame, timeSec = 0) {
    const p = this.probe, c = this.common;
    c.uO.value.copy(f.origin); c.uL.value.copy(f.lat); c.uD.value.copy(f.depth); c.uE.value.copy(f.elev);
    c.uConvex.value = p.kind === 'convex' ? 1 : 0;
    c.uR0.value = p.radius; c.uTheta.value = p.thetaMax; c.uWidth.value = p.width;
    c.uDepth.value = p.depth; c.uFreq.value = p.freq;
    c.uLM.value.set(f.uMin, f.uMax, f.vMin, f.vMax);
    this.pScat.mat.uniforms.uIfGain.value = this.ifGain;
    this.pScat.mat.uniforms.uTime.value = timeSec;
    // PSF from transducer physics: lambda, F-number and focal depth
    const lam = 1540 / (p.freq * 1e6);
    const fnum = p.kind === 'convex' ? 2.2 : 2.0;
    const fwhmFocus = 1.02 * lam * fnum;                  // lateral FWHM at focus
    this.pLat.mat.uniforms.uSigF.value = fwhmFocus / 2.355;
    this.pLat.mat.uniforms.uFocus.value = p.focus;
    this.pLat.mat.uniforms.uZR.value = (p.kind === 'convex' ? 1.2 : 0.9) * p.focus;  // dynamic receive focus keeps the beam narrow
    this.pAx.mat.uniforms.uSigZ.value = 0.55 * lam;       // ~2-cycle pulse

    const prev = renderer.getRenderTarget();
    const steps: [ReturnType<typeof quadPass>, THREE.WebGLRenderTarget][] = [
      [this.pScat, this.rtScat], [this.pLabel, this.rtLabel], [this.pBlock, this.rtBlock],
      [this.pTrans, this.rtTrans], [this.pLat, this.rtLat], [this.pAx, this.rtEnv],
    ];
    for (const [pass, rt] of steps) {
      renderer.setRenderTarget(rt);
      renderer.render(pass.scene, this.cam);
    }
    renderer.setRenderTarget(prev);
  }
}
