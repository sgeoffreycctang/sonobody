import * as THREE from 'three';
import { HASH_GLSL, NOISE_GLSL, type USSim } from './usSim';

/**
 * Display stage: scan conversion of the simulated envelope (SONO), cached co-registered
 * ANATOMY illustration generated from the same tissue map + fibre field, OVERLAY, SPLIT,
 * and diagnostic debug visualizations (impedance, attenuation, reflectivity, labels).
 */
export const MODES = { SONO: 0, ANATOMY: 1, OVERLAY: 2, SPLIT: 3 } as const;
export const DEBUG_MODES = {
  off: 0,
  impedance: 1,
  atten: 2,
  reflectivity: 3,
  label: 4,
  fibre: 5,
  lamella: 6,
  normals: 7,
  scatter: 8,
  envelope: 9,
} as const;
export type DebugModeName = keyof typeof DEBUG_MODES;

const VS = /* glsl */ `
precision highp float;
in vec3 position; out vec2 vUv;
void main(){ vUv = position.xy * 0.5 + 0.5; gl_Position = vec4(position.xy, 0.0, 1.0); }`;

const ANAT_FS = /* glsl */ `
precision highp float; precision highp int; precision highp sampler2D;
uniform vec3 uO, uL, uD;
uniform float uConvex, uR0, uTheta, uWidth, uDepth;
uniform sampler2D tInfo, tFib, tTissue;
uniform vec4 uLM;
uniform vec4 uAnatRect; // uMin, uMax, vTop, vBot
` + NOISE_GLSL + /* glsl */ `
in vec2 vUv;
out vec4 fragColor;

vec4 trow(float id, int row){ return texelFetch(tTissue, ivec2(int(id + 0.5), row), 0); }
vec3 planeToBeam(vec2 uv){
  float s, t;
  if (uConvex > 0.5){
    float th = atan(uv.x, uv.y + uR0);
    float rr = length(vec2(uv.x, uv.y + uR0)) - uR0;
    s = th / (2.0 * uTheta) + 0.5; t = rr / uDepth;
  } else { s = uv.x / uWidth + 0.5; t = uv.y / uDepth; }
  float inside = (s >= 0.0 && s <= 1.0 && t >= 0.0 && t <= 1.0) ? 1.0 : 0.0;
  return vec3(s, t, inside);
}

void main(){
  vec2 uv = vec2(mix(uAnatRect.x, uAnatRect.y, vUv.x), mix(uAnatRect.z, uAnatRect.w, vUv.y));
  vec3 b = planeToBeam(uv);
  if (b.z < 0.5){ fragColor = vec4(0.035, 0.037, 0.04, 1.0); return; }

  vec4 info = texture(tInfo, b.xy);
  float id = info.x; float tendon = info.y; float model = info.w;
  vec2 uvLM = clamp((uv - uLM.xz) / max(uLM.yw - uLM.xz, vec2(1e-5)), 0.0, 1.0);
  vec3 f = normalize(texture(tFib, uvLM).xyz + 1e-6);
  vec3 pmm = (uO + uv.x * uL + uv.y * uD) * 1000.0;
  vec4 t0 = trow(id, 0), t2 = trow(id, 2), t3 = trow(id, 3);
  vec3 base = t2.rgb;
  vec3 local = pmm - t3.xyz * 1000.0;
  vec3 col = base;

  if (model == 0.0){
    float sp = septumW(warp3(local), mat3(1.0), 2.4, 1.0, 0.06);
    col = mix(base, vec3(0.86, 0.74, 0.47), sp * 0.45);
  } else if (model == 1.0){
    vec3 pw = warp3(local);
    mat3 F = fibreFrame(f);
    float s1 = septumW(pw, F, t0.z, t0.w, 0.08);
    float s2 = septumW(pw + 17.0, F, t0.z * 2.2, t0.w * 1.2, 0.05);
    col = base * (0.92 + 0.10 * hash3(local * 3.0).x);
    col = mix(col, vec3(0.86, 0.55, 0.50), s1 * 0.42);
    col = mix(col, vec3(0.96, 0.88, 0.84), s2 * 0.62);
    float tw = smoothstep(0.35, 0.7, tendon);
    if (tw > 0.001){
      vec3 tc = mix(vec3(0.93, 0.89, 0.80), vec3(0.99, 0.97, 0.92), septumW(pw, F, 0.38, 10.0, 0.2));
      col = mix(col, tc, tw);
    }
  } else if (model == 2.0 || model == 14.0){
    col = mix(base * 0.94, base * 1.06, septumW(warp3(local), fibreFrame(f), t0.z, t0.w, 0.2));
  } else if (model == 3.0 || model == 13.0){
    float sn = septumW(warp3(local), fibreFrame(f), t0.z, t0.w, 0.12);
    col = mix(vec3(0.93, 0.70, 0.16), vec3(0.99, 0.93, 0.62), model == 13.0 ? 0.35 * sn : sn);
  } else if (model == 4.0){
    col = base * 1.05;
  } else if (model == 5.0){
    // cortex vs cancellous bone from physical 1.1 mm distance to non-bone
    float edge = 0.0;
    for (int k = 0; k < 8; k++){
      float a = float(k) * 0.785398;
      vec3 bn = planeToBeam(uv + 0.0011 * vec2(cos(a), sin(a)));
      float nid = bn.z < 0.5 ? -1.0 : texture(tInfo, bn.xy).x;
      if (abs(nid - id) > 0.5) edge = 1.0;
    }
    float tr = septumW(warp3(local), mat3(1.0), 1.3, 1.0, 0.16);
    vec3 canc = mix(vec3(0.93, 0.84, 0.70), vec3(0.80, 0.62, 0.48), tr * 0.8);
    col = mix(canc, vec3(0.97, 0.95, 0.89), edge);
  } else if (model == 10.0){
    float alv = septumW(warp3(local), mat3(1.0), 1.4, 1.0, 0.12);
    col = mix(base * 0.88, vec3(0.94, 0.74, 0.82), alv * 0.55);
  } else if (model == 11.0){
    col = mix(base * 0.85, vec3(0.75, 0.90, 0.98), 0.35);
  } else if (model == 12.0){
    float par = vnoise3s(local * 1.8);
    col = mix(base * 0.92, vec3(0.92, 0.58, 0.54), par * 0.42);
  }
  fragColor = vec4(col, 1.0);
}`;

const FS = /* glsl */ `
precision highp float; precision highp int; precision highp sampler2D;
uniform float uConvex, uR0, uTheta, uWidth, uDepth, uFreq;
uniform float uInjOn, uNeedleOn;
uniform vec2 uInjC, uInjR, uNeedleA, uNeedleB;
uniform sampler2D tEnv, tInfo, tAnat, tSmooth0, tShadow, tScat0, tSlice1, tPlaneField0, tPlaneField2, tContext;
uniform vec4 uLM;
uniform vec4 uAnatRect; // uMin, uMax, vTop, vBot
uniform vec4 uView;     // viewport w, h (px), pxPerM, top padding px
uniform float uVTop;    // plane v at top of image (m)
uniform int uMode, uDebugMode;
uniform float uSplit, uGain, uDR, uSeed, uAlphaOut, uElecNoiseOn, uContourAlpha;
` + HASH_GLSL + /* glsl */ `
in vec2 vUv;
out vec4 fragColor;

vec2 pxToPlane(vec2 px){
  float u = (px.x - 0.5 * uView.x) / uView.z;
  float v = uVTop + ((uView.y - uView.w) - px.y) / uView.z;
  return vec2(u, v);
}
// plane (u,v) -> beam (s,t) ; returns s,t in [0,1] and inside flag
vec3 planeToBeam(vec2 uv){
  float s, t;
  if (uConvex > 0.5){
    float th = atan(uv.x, uv.y + uR0);
    float rr = length(vec2(uv.x, uv.y + uR0)) - uR0;
    s = th / (2.0 * uTheta) + 0.5; t = rr / uDepth;
  } else { s = uv.x / uWidth + 0.5; t = uv.y / uDepth; }
  float inside = (s >= 0.0 && s <= 1.0 && t >= 0.0 && t <= 1.0) ? 1.0 : 0.0;
  return vec3(s, t, inside);
}
float idAtPx(vec2 px){
  vec3 b = planeToBeam(pxToPlane(px));
  if (b.z < 0.5) return -1.0;
  return texture(tInfo, b.xy).x;
}
float sonoAt(vec3 b, vec2 px){
  float env = texture(tEnv, b.xy).x;
  float rcm = b.y * uDepth * 100.0;
  // TGC is already applied inside TRANSMIT_FS; add depth-dependent receiver thermal floor
  float nDb = -74.0 + min(2.0 * uFreq * 0.16 * rcm, 18.0);
  vec3 h = hash3(vec3(px, uSeed));
  float n = (uElecNoiseOn > 0.5)
    ? (pow(10.0, nDb / 20.0) * sqrt(-2.0 * log(max(h.x, 1e-6))))
    : 0.0;
  env = sqrt(env * env + n * n);
  float db = 20.0 * log(max(env, 1e-7)) / log(10.0) + uGain;
  float g = clamp((db + uDR) / uDR, 0.0, 1.0);
  float loToe = smoothstep(0.0, 0.19, g) * 0.09;
  float sCurve = g * g * (3.0 - 2.0 * g);
  float lut = mix(pow(g, 1.62), sCurve, 0.38);
  return clamp(mix(loToe, lut, smoothstep(0.05, 0.25, g)), 0.0, 0.965);
}

vec3 debugColor(vec3 b, vec2 uv){
  vec2 uvLM = clamp((uv - uLM.xz) / max(uLM.yw - uLM.xz, vec2(1e-5)), 0.0, 1.0);
  if (uDebugMode == 1){
    float lnZ = texture(tSmooth0, uvLM).x;
    float t = clamp((lnZ + 3.8) / 5.9, 0.0, 1.0);
    return mix(vec3(0.05, 0.12, 0.45), mix(vec3(0.10, 0.78, 0.72), vec3(1.0, 0.96, 0.85), clamp((t - 0.5) * 2.0, 0.0, 1.0)), clamp(t * 2.0, 0.0, 1.0));
  } else if (uDebugMode == 2){
    float amp = max(texture(tShadow, b.xy).w, 1e-4);
    float db = 20.0 * log(amp) / log(10.0);
    float t = clamp((db + 40.0) / 52.0, 0.0, 1.0);
    return mix(vec3(0.06, 0.02, 0.08), mix(vec3(0.85, 0.25, 0.08), vec3(1.0, 0.97, 0.72), clamp((t - 0.5) * 2.0, 0.0, 1.0)), clamp(t * 2.0, 0.0, 1.0));
  } else if (uDebugMode == 3){
    float sp = abs(texture(tScat0, b.xy).w);
    float db = 20.0 * log(max(sp, 1e-4)) / log(10.0);
    float t = clamp((db + 45.0) / 45.0, 0.0, 1.0);
    return mix(vec3(0.03, 0.03, 0.06), mix(vec3(0.75, 0.15, 0.75), vec3(1.0, 0.92, 0.40), clamp((t - 0.5) * 2.0, 0.0, 1.0)), clamp(t * 2.0, 0.0, 1.0));
  } else if (uDebugMode == 5){
    vec4 s1 = texture(tSlice1, uvLM);
    float md = s1.w;
    if (abs(md - 5.0) < 0.5) return vec3(0.14, 0.14, 0.16);
    vec3 f = normalize(s1.xyz + vec3(1e-5));
    return (md > 0.5) ? (0.15 + 0.82 * abs(f)) : vec3(0.08, 0.09, 0.12);
  } else if (uDebugMode == 6){
    vec4 p2 = texture(tPlaneField2, uvLM);
    float a = clamp(p2.x * 3.2, 0.0, 1.0);
    return vec3(a * (0.5 + 0.5 * abs(p2.y)), a * (0.5 + 0.5 * abs(p2.z)), a * p2.w);
  } else if (uDebugMode == 7){
    // Mode 7: Boundary normals & acoustic impedance gradient field
    vec4 ctx = texture(tContext, uvLM);
    vec2 g = texture(tPlaneField0, uvLM).zw;
    vec2 n = length(g) > 0.01 ? normalize(g) : normalize(ctx.yz + vec2(1e-5));
    float prox = 1.0 - smoothstep(0.0, 2.5, ctx.x);
    return mix(vec3(0.08, 0.10, 0.14), vec3(0.5 + 0.5 * n.x, 0.5 + 0.5 * n.y, 0.25 + 0.75 * prox), 0.35 + 0.65 * prox);
  } else if (uDebugMode == 8){
    // Mode 8: Raw diffuse complex scatterer field magnitude |sc| in dB
    vec2 sc = texture(tScat0, b.xy).xy;
    float db = 20.0 * log(max(length(sc), 1e-5)) / log(10.0);
    float t = clamp((db + 55.0) / 55.0, 0.0, 1.0);
    return mix(vec3(0.03, 0.07, 0.15), mix(vec3(0.12, 0.68, 0.55), vec3(0.98, 0.92, 0.38), clamp((t - 0.5) * 2.0, 0.0, 1.0)), clamp(t * 2.0, 0.0, 1.0));
  } else if (uDebugMode == 9){
    // Mode 9: Pre-LUT log-compressed linear envelope (no S-curve or thermal noise)
    float env = texture(tEnv, b.xy).x;
    float db = 20.0 * log(max(env, 1e-7)) / log(10.0) + uGain;
    float g = clamp((db + uDR) / uDR, 0.0, 1.0);
    return vec3(g, g, g > 0.96 ? 1.0 : g);
  }
  float id = floor(texture(tInfo, b.xy).x + 0.5);
  if (id < 0.5) return vec3(0.06, 0.07, 0.09);
  return 0.22 + 0.74 * hash3(vec3(id * 1.37, id * 2.71, id * 0.53));
}

vec3 anatomyAt(vec3 b, vec2 px, vec2 uv){
  vec2 anatUv = (uv - uAnatRect.xz) / max(uAnatRect.yw - uAnatRect.xz, vec2(1e-5));
  vec3 col = texture(tAnat, anatUv).rgb;
  float id = texture(tInfo, b.xy).x;
  // crisp native-DPR structure outlines
  float e = 0.0;
  for (int k = 0; k < 4; k++){
    vec2 o = vec2(k == 0 ? 1.0 : (k == 1 ? -1.0 : 0.0), k == 2 ? 1.0 : (k == 3 ? -1.0 : 0.0)) * 1.25;
    float n = idAtPx(px + o);
    if (n >= 0.0 && abs(n - id) > 0.5) e = 1.0;
  }
  col = mix(col, col * 0.45, e * 0.85);
  // local anaesthetic injectate bolus + needle
  if (uInjOn > 0.5){
    vec2 q = (uv - uInjC) / max(uInjR, vec2(1e-4));
    float d2 = dot(q, q);
    if (d2 < 1.0) col = mix(col, vec3(0.28, 0.82, 0.96), 0.78 * (1.0 - smoothstep(0.75, 1.0, sqrt(d2))));
  }
  if (uNeedleOn > 0.5){
    vec2 ab = uNeedleB - uNeedleA;
    float ab2 = max(dot(ab, ab), 1e-8);
    float tSeg = clamp(dot(uv - uNeedleA, ab) / ab2, 0.0, 1.0);
    float dPx = length(uv - (uNeedleA + ab * tSeg)) * uView.z;
    col = mix(col, vec3(0.96, 0.98, 1.0), 1.0 - smoothstep(0.9, 1.9, dPx));
  }
  return col;
}

void main(){
  vec2 px = vUv * uView.xy;
  vec2 uv = pxToPlane(px);
  vec3 b = planeToBeam(uv);
  vec3 bg = vec3(0.035, 0.037, 0.04);
  if (b.z < 0.5){ fragColor = vec4(bg, uAlphaOut > 0.5 ? 0.0 : 1.0); return; }
  if (uDebugMode > 0){
    fragColor = vec4(debugColor(b, uv), 1.0);
    return;
  }
  float g = sonoAt(b, px);
  vec3 sono = vec3(g);
  vec3 col;
  if (uMode == 0) col = sono;
  else if (uMode == 1) col = anatomyAt(b, px, uv);
  else if (uMode == 2){
    vec3 an = anatomyAt(b, px, uv);
    col = mix(sono, an * (0.55 + 0.6 * g), 0.42);
  } else {
    float xs = uSplit * uView.x;
    col = px.x < xs ? anatomyAt(b, px, uv) : sono;
    if (abs(px.x - xs) < 1.2) col = vec3(0.95, 0.55, 0.2);
  }
  if (uContourAlpha > 0.001 && uMode != 1){
    float id = texture(tInfo, b.xy).x;
    float edge = 0.0;
    for (int k = 0; k < 4; k++){
      vec2 o = vec2(k == 0 ? 1.0 : (k == 1 ? -1.0 : 0.0), k == 2 ? 1.0 : (k == 3 ? -1.0 : 0.0)) * 1.25;
      float n = idAtPx(px + o);
      if (n >= 0.0 && abs(n - id) > 0.5) edge = 1.0;
    }
    col = mix(col, vec3(0.32, 0.82, 0.98), edge * clamp(uContourAlpha, 0.0, 1.0));
  }
  fragColor = vec4(col, 1.0);
}`;

export class USDisplay {
  readonly mat: THREE.RawShaderMaterial;
  private sim: USSim;
  private scene = new THREE.Scene();
  private cam = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);
  private rtAnat: THREE.WebGLRenderTarget;
  private anatScene = new THREE.Scene();
  private anatMat: THREE.RawShaderMaterial;
  private anatGeo: THREE.PlaneGeometry;
  private mainGeo: THREE.PlaneGeometry;
  private blitGeo: THREE.PlaneGeometry;
  private anatDirty = true;
  private rtCache: THREE.WebGLRenderTarget;
  private blitScene = new THREE.Scene();
  private blitMat: THREE.RawShaderMaterial;
  private seed = 1;
  mode = MODES.SONO as number;
  debugMode = 0;
  split = 0.5;
  gain = -6;
  dr = 60;
  elecNoiseOn = true;
  alphaOut = 0;
  contourOverlayAlpha = 0;
  pxPerM = 1;
  vTop = 0;
  padTop = 0;

  constructor(sim: USSim) {
    this.sim = sim;
    this.rtAnat = new THREE.WebGLRenderTarget(512, 512, {
      type: THREE.UnsignedByteType, minFilter: THREE.LinearFilter, magFilter: THREE.LinearFilter, depthBuffer: false,
    });
    const anatRect = new THREE.Vector4(-0.025, 0.025, 0, 0.045);
    this.anatMat = new THREE.RawShaderMaterial({
      glslVersion: THREE.GLSL3, vertexShader: VS, fragmentShader: ANAT_FS, depthTest: false, depthWrite: false,
      uniforms: {
        uO: sim.common.uO, uL: sim.common.uL, uD: sim.common.uD,
        uConvex: sim.common.uConvex, uR0: sim.common.uR0, uTheta: sim.common.uTheta,
        uWidth: sim.common.uWidth, uDepth: sim.common.uDepth,
        uLM: sim.common.uLM,
        tTissue: sim.common.tTissue,
        tInfo: { value: sim.rtScat.textures[1] }, tFib: { value: sim.rtSlice.textures[1] },
        uAnatRect: { value: anatRect },
      },
    });
    this.anatGeo = new THREE.PlaneGeometry(2, 2);
    const am = new THREE.Mesh(this.anatGeo, this.anatMat);
    am.frustumCulled = false;
    this.anatScene.add(am);

    this.mat = new THREE.RawShaderMaterial({
      glslVersion: THREE.GLSL3, vertexShader: VS, fragmentShader: FS, depthTest: false, depthWrite: false,
      uniforms: {
        uConvex: sim.common.uConvex, uR0: sim.common.uR0, uTheta: sim.common.uTheta,
        uWidth: sim.common.uWidth, uDepth: sim.common.uDepth, uFreq: sim.common.uFreq,
        uInjOn: sim.common.uInjOn, uInjC: sim.common.uInjC, uInjR: sim.common.uInjR,
        uNeedleOn: sim.common.uNeedleOn, uNeedleA: sim.common.uNeedleA, uNeedleB: sim.common.uNeedleB,
        uLM: sim.common.uLM,
        tEnv: { value: sim.rtEnv.texture }, tInfo: { value: sim.rtScat.textures[1] }, tAnat: { value: this.rtAnat.texture },
        tSmooth0: { value: sim.rtSmooth.textures[0] }, tShadow: { value: sim.rtShadow.texture }, tScat0: { value: sim.rtScat.textures[0] },
        tSlice1: { value: sim.rtSlice.textures[1] }, tPlaneField0: { value: sim.rtPlaneField.textures[0] },
        tPlaneField2: { value: sim.rtPlaneField.textures[2] }, tContext: { value: sim.rtContext.texture },
        uAnatRect: { value: anatRect },
        uView: { value: new THREE.Vector4() }, uVTop: { value: 0 }, uMode: { value: 0 }, uDebugMode: { value: 0 },
        uSplit: { value: 0.5 }, uGain: { value: -6 }, uDR: { value: 60 }, uSeed: { value: 1 },
        uAlphaOut: { value: 0 }, uElecNoiseOn: { value: 1 }, uContourAlpha: { value: 0 },
      },
    });
    this.mainGeo = new THREE.PlaneGeometry(2, 2);
    const m = new THREE.Mesh(this.mainGeo, this.mat);
    m.frustumCulled = false;
    this.scene.add(m);

    this.rtCache = new THREE.WebGLRenderTarget(16, 16, {
      type: THREE.UnsignedByteType, minFilter: THREE.LinearFilter, magFilter: THREE.LinearFilter, depthBuffer: false,
    });
    this.blitMat = new THREE.RawShaderMaterial({
      glslVersion: THREE.GLSL3,
      vertexShader: VS,
      fragmentShader: /* glsl */ `
        precision highp float; precision highp sampler2D;
        uniform sampler2D tCache; in vec2 vUv; out vec4 fragColor;
        void main(){ fragColor = texture(tCache, vUv); }`,
      uniforms: { tCache: { value: this.rtCache.texture } },
      depthTest: false, depthWrite: false,
    });
    this.blitGeo = new THREE.PlaneGeometry(2, 2);
    const bm = new THREE.Mesh(this.blitGeo, this.blitMat);
    bm.frustumCulled = false;
    this.blitScene.add(bm);
  }

  bumpSeed() {
    this.seed = (this.seed % 10000) + 1;
    this.mat.uniforms.uSeed.value = this.seed;
  }

  setSeed(seed: number) {
    this.seed = Math.max(1, Math.floor(seed));
    this.mat.uniforms.uSeed.value = this.seed;
  }

  setElecNoise(on: boolean) {
    this.elecNoiseOn = on;
    this.mat.uniforms.uElecNoiseOn.value = on ? 1 : 0;
  }

  setDebugMode(mode: number | DebugModeName) {
    this.debugMode = typeof mode === 'number' ? mode : (DEBUG_MODES[mode] ?? 0);
    this.mat.uniforms.uDebugMode.value = this.debugMode;
  }

  setContourOverlayAlpha(alpha: number) {
    this.contourOverlayAlpha = Math.max(0, Math.min(1, alpha));
    this.mat.uniforms.uContourAlpha.value = this.contourOverlayAlpha;
  }

  invalidateAnatomy() {
    this.anatDirty = true;
  }

  private ensureAnatomy(renderer: THREE.WebGLRenderer) {
    if (this.mode === MODES.SONO || !this.anatDirty) return;
    const r = this.planeRect();
    (this.anatMat.uniforms.uAnatRect.value as THREE.Vector4).set(r.uMin, r.uMax, r.vTop, r.vBot);
    const prev = renderer.getRenderTarget();
    renderer.setScissorTest(false);
    renderer.setRenderTarget(this.rtAnat);
    renderer.render(this.anatScene, this.cam);
    renderer.setRenderTarget(prev);
    this.anatDirty = false;
  }

  /** Layout: fit the scan geometry inside w x h px. Returns geometry for HUD overlays. */
  layout(w: number, h: number) {
    const p = this.sim.probe;
    const ext = this.sim.planeExtents();
    const vTop = p.kind === 'convex' ? p.radius * Math.cos(p.thetaMax) - p.radius : 0;
    const uRange = ext.uMax - ext.uMin, vRange = p.depth - vTop;
    const padX = 34, minTop = 34, padBot = 52;
    this.pxPerM = Math.min((w - 2 * padX) / uRange, (h - minTop - padBot) / vRange);
    const imgH = vRange * this.pxPerM;
    this.vTop = vTop;
    this.padTop = minTop + Math.max(0, (h - minTop - padBot - imgH) * 0.28);
    return { pxPerM: this.pxPerM, vTop, padTop: this.padTop, w, h };
  }

  /** plane (u,v) metres -> viewport px (top-left origin, CSS-like) */
  planeToCss(u: number, v: number, w: number) {
    return { x: 0.5 * w + u * this.pxPerM, y: this.padTop + (v - this.vTop) * this.pxPerM };
  }

  render(renderer: THREE.WebGLRenderer, target: THREE.WebGLRenderTarget | null, w: number, h: number, dpr = 1) {
    this.ensureAnatomy(renderer);
    const u = this.mat.uniforms;
    u.uView.value.set(w * dpr, h * dpr, this.pxPerM * dpr, this.padTop * dpr);
    u.uVTop.value = this.vTop; u.uMode.value = this.mode; u.uDebugMode.value = this.debugMode;
    u.uSplit.value = this.split; u.uGain.value = this.gain; u.uDR.value = this.dr;
    u.uAlphaOut.value = this.alphaOut;
    u.uElecNoiseOn.value = this.elecNoiseOn ? 1 : 0;
    u.uContourAlpha.value = this.contourOverlayAlpha;
    renderer.setRenderTarget(target);
    renderer.render(this.scene, this.cam);
  }

  /** Blit cached ultrasound panel on 3D camera orbits; re-shade into rtCache only when US display changed. */
  renderCached(
    renderer: THREE.WebGLRenderer,
    rect: { x: number; y: number; w: number; h: number },
    dpr: number,
    redraw: boolean
  ) {
    const pw = Math.max(16, Math.round(rect.w * dpr));
    const ph = Math.max(16, Math.round(rect.h * dpr));
    if (this.rtCache.width !== pw || this.rtCache.height !== ph) {
      this.rtCache.setSize(pw, ph);
      redraw = true;
    }
    if (redraw) {
      renderer.setScissorTest(false);
      this.render(renderer, this.rtCache, rect.w, rect.h, dpr);
    }
    renderer.setRenderTarget(null);
    renderer.setViewport(rect.x, rect.y, rect.w, rect.h);
    renderer.setScissor(rect.x, rect.y, rect.w, rect.h);
    renderer.setScissorTest(true);
    renderer.render(this.blitScene, this.cam);
    renderer.setScissorTest(false);
  }

  /** Physical plane extents of the image (u across, v down) in metres. */
  planeRect() {
    const p = this.sim.probe;
    const ext = this.sim.planeExtents();
    const vTop = p.kind === 'convex' ? p.radius * Math.cos(p.thetaMax) - p.radius : 0;
    return { uMin: ext.uMin, uMax: ext.uMax, vTop, vBot: p.depth };
  }

  /** Render into a texture whose pixels map exactly onto planeRect() (transparent outside the sector). */
  renderPlane(renderer: THREE.WebGLRenderer, target: THREE.WebGLRenderTarget) {
    this.ensureAnatomy(renderer);
    const r = this.planeRect();
    const w = target.width, h = target.height;
    const u = this.mat.uniforms;
    const save = { pxPerM: this.pxPerM, vTop: this.vTop, padTop: this.padTop };
    const ppm = Math.min(w / (r.uMax - r.uMin), h / (r.vBot - r.vTop));
    u.uView.value.set(w, h, ppm, h - (r.vBot - r.vTop) * ppm);
    u.uVTop.value = r.vTop; u.uMode.value = this.mode === MODES.SPLIT ? MODES.OVERLAY : this.mode;
    u.uDebugMode.value = this.debugMode;
    u.uGain.value = this.gain; u.uDR.value = this.dr; u.uAlphaOut.value = 1;
    u.uElecNoiseOn.value = this.elecNoiseOn ? 1 : 0;
    u.uContourAlpha.value = this.contourOverlayAlpha;
    const prev = renderer.getRenderTarget();
    renderer.setScissorTest(false);
    renderer.setRenderTarget(target);
    renderer.setClearColor(0x000000, 0); renderer.clear();
    renderer.render(this.scene, this.cam);
    renderer.setRenderTarget(prev);
    Object.assign(this, save);
    return { ppm, r };
  }

  dispose() {
    this.rtAnat.dispose();
    this.rtCache.dispose();
    this.anatMat.dispose();
    this.mat.dispose();
    this.blitMat.dispose();
    this.anatGeo.dispose();
    this.mainGeo.dispose();
    this.blitGeo.dispose();
  }
}
