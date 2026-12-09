import * as THREE from 'three';
import { NOISE_GLSL, RESOLVE_GLSL, type USSim } from './usSim';

/**
 * Display stage: scan conversion of the simulated envelope (SONO), co-registered
 * ANATOMY illustration generated from the same tissue map + fibre field, OVERLAY and SPLIT.
 */
export const MODES = { SONO: 0, ANATOMY: 1, OVERLAY: 2, SPLIT: 3 } as const;

const VS = /* glsl */ `
precision highp float;
in vec3 position; out vec2 vUv;
void main(){ vUv = position.xy * 0.5 + 0.5; gl_Position = vec4(position.xy, 0.0, 1.0); }`;

const FS = /* glsl */ `
precision highp float; precision highp int; precision highp sampler2D;
uniform vec3 uO, uL, uD, uE;
uniform float uConvex, uR0, uTheta, uWidth, uDepth, uFreq;
uniform sampler2D tEnv, tInfo, tFib;
uniform vec4 uView;     // viewport w, h (px), pxPerM, top padding px
uniform float uVTop;    // plane v at top of image (m)
uniform int uMode;
uniform float uSplit, uGain, uDR, uTGC, uSeed, uAlphaOut;
` + NOISE_GLSL + RESOLVE_GLSL + /* glsl */ `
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
  env *= pow(10.0, (2.0 * uFreq * uTGC * rcm) / 20.0);      // time-gain compensation
  vec3 h = hash3(vec3(px * 1.0, uSeed));
  float n = 0.00035 * sqrt(-2.0 * log(max(h.x, 1e-6)));       // electronic noise floor (-69 dB, velvety black lumens)
  env = sqrt(env * env + n * n);
  float db = 20.0 * log(max(env, 1e-7)) / log(10.0) + uGain;
  float g = clamp((db + uDR) / uDR, 0.0, 1.0);
  return pow(g, 1.42);
}

vec3 anatomyAt(vec3 b, vec2 px){
  vec4 info = texture(tInfo, b.xy);
  float id = info.x; float tendon = info.y; float model = info.w;
  vec3 f = normalize(texture(tFib, b.xy).xyz + 1e-6);
  vec2 uv = pxToPlane(px);
  vec3 pmm = (uO + uv.x * uL + uv.y * uD) * 1000.0;
  vec4 t0 = trow(id, 0), t2 = trow(id, 2), t3 = trow(id, 3);
  vec3 base = t2.rgb;
  vec3 local = pmm - t3.xyz * 1000.0;
  vec3 col = base;
  if (model == 0.0){
    float sp = septum(local, vec3(0, 1, 0), 2.4, 1.0, 0.06);
    col = mix(base, vec3(0.86, 0.74, 0.47), sp * 0.45);
  } else if (model == 1.0){
    float s1 = septum(local, f, t0.z, t0.w, 0.08);
    float s2 = septum(local + 17.0, f, t0.z * 2.2, t0.w * 1.2, 0.05);
    col = base * (0.92 + 0.10 * hash3(local * 3.0).x);
    col = mix(col, vec3(0.86, 0.55, 0.50), s1 * 0.42);
    col = mix(col, vec3(0.96, 0.88, 0.84), s2 * 0.62);
    float tw = smoothstep(0.35, 0.7, tendon);
    vec3 tc = mix(vec3(0.93, 0.89, 0.80), vec3(0.99, 0.97, 0.92), septum(local, f, 0.38, 10.0, 0.2));
    col = mix(col, tc, tw);
  } else if (model == 2.0 || model == 14.0){
    col = mix(base * 0.94, base * 1.06, septum(local, f, t0.z, t0.w, 0.2));
  } else if (model == 3.0 || model == 13.0){
    float sn = septum(local, f, t0.z, t0.w, 0.12);
    col = mix(vec3(0.93, 0.70, 0.16), vec3(0.99, 0.93, 0.62), model == 13.0 ? 0.35 * sn : sn);
  } else if (model == 4.0){
    col = base * 1.05;
  } else if (model == 5.0){
    // cortex vs cancellous bone from distance to non-bone
    float edge = 0.0;
    for (int k = 0; k < 8; k++){
      float a = float(k) * 0.785398;
      float rpx = 1.1 * uView.z * 0.001;                     // ~1.1 mm
      if (abs(idAtPx(px + rpx * vec2(cos(a), sin(a))) - id) > 0.5) edge = 1.0;
    }
    float tr = septum(local, vec3(0, 1, 0), 1.3, 1.0, 0.16);
    vec3 canc = mix(vec3(0.93, 0.84, 0.70), vec3(0.80, 0.62, 0.48), tr * 0.8);
    col = mix(canc, vec3(0.97, 0.95, 0.89), edge);
  } else if (model == 10.0){
    float alv = septum(local, vec3(0, 1, 0), 1.4, 1.0, 0.12);
    col = mix(base * 0.88, vec3(0.94, 0.74, 0.82), alv * 0.55);
  } else if (model == 11.0){
    col = mix(base * 0.85, vec3(0.75, 0.90, 0.98), 0.35);
  } else if (model == 12.0){
    float par = vnoise3s(local * 1.8);
    col = mix(base * 0.92, vec3(0.92, 0.58, 0.54), par * 0.42);
  }
  // outlines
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
  vec2 px = gl_FragCoord.xy - vec2(0.0); // viewport-relative (viewport origin handled by caller)
  px = vUv * uView.xy;
  vec2 uv = pxToPlane(px);
  vec3 b = planeToBeam(uv);
  vec3 bg = vec3(0.035, 0.037, 0.04);
  if (b.z < 0.5){ fragColor = vec4(bg, uAlphaOut > 0.5 ? 0.0 : 1.0); return; }
  float g = sonoAt(b, px);
  vec3 sono = vec3(g);
  vec3 col;
  if (uMode == 0) col = sono;
  else if (uMode == 1) col = anatomyAt(b, px);
  else if (uMode == 2){
    vec3 an = anatomyAt(b, px);
    col = mix(sono, an * (0.55 + 0.6 * g), 0.42);
  } else {
    float xs = uSplit * uView.x;
    col = px.x < xs ? anatomyAt(b, px) : sono;
    if (abs(px.x - xs) < 1.2) col = vec3(0.95, 0.55, 0.2);
  }
  fragColor = vec4(col, 1.0);
}`;

export class USDisplay {
  readonly mat: THREE.RawShaderMaterial;
  private scene = new THREE.Scene();
  private cam = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);
  private rtCache: THREE.WebGLRenderTarget;
  private blitScene = new THREE.Scene();
  private blitMat: THREE.RawShaderMaterial;
  mode = MODES.SONO as number;
  split = 0.5;
  gain = -6;
  dr = 60;
  pxPerM = 1;
  vTop = 0;
  padTop = 0;

  constructor(private sim: USSim) {
    this.mat = new THREE.RawShaderMaterial({
      glslVersion: THREE.GLSL3, vertexShader: VS, fragmentShader: FS, depthTest: false, depthWrite: false,
      uniforms: {
        ...sim.common,
        tEnv: { value: sim.rtEnv.texture }, tInfo: { value: sim.rtScat.textures[1] }, tFib: { value: sim.rtScat.textures[2] },
        uView: { value: new THREE.Vector4() }, uVTop: { value: 0 }, uMode: { value: 0 },
        uSplit: { value: 0.5 }, uGain: { value: -6 }, uDR: { value: 60 }, uTGC: { value: 0.70 }, uSeed: { value: 1 }, uAlphaOut: { value: 0 },
      },
    });
    const m = new THREE.Mesh(new THREE.PlaneGeometry(2, 2), this.mat);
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
    const bm = new THREE.Mesh(new THREE.PlaneGeometry(2, 2), this.blitMat);
    bm.frustumCulled = false;
    this.blitScene.add(bm);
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
    const u = this.mat.uniforms;
    u.uView.value.set(w * dpr, h * dpr, this.pxPerM * dpr, this.padTop * dpr);
    u.uVTop.value = this.vTop; u.uMode.value = this.mode; u.uSplit.value = this.split;
    u.uGain.value = this.gain; u.uDR.value = this.dr; u.uAlphaOut.value = 0;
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
    const r = this.planeRect();
    const w = target.width, h = target.height;
    const u = this.mat.uniforms;
    const save = { pxPerM: this.pxPerM, vTop: this.vTop, padTop: this.padTop };
    const ppm = Math.min(w / (r.uMax - r.uMin), h / (r.vBot - r.vTop));
    u.uView.value.set(w, h, ppm, h - (r.vBot - r.vTop) * ppm);
    u.uVTop.value = r.vTop; u.uMode.value = this.mode === MODES.SPLIT ? MODES.OVERLAY : this.mode;
    u.uGain.value = this.gain; u.uDR.value = this.dr; u.uAlphaOut.value = 1;
    renderer.setRenderTarget(target);
    renderer.setClearColor(0x000000, 0); renderer.clear();
    renderer.render(this.scene, this.cam);
    Object.assign(this, save);
    return { ppm, r };
  }
}
