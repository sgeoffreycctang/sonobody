import * as THREE from 'three';
import { HASH_GLSL, ID_TISSUE_GLSL, NOISE_GLSL, type AcousticsMode, type USSim } from './usSim';
import { HEAD_FACE_V3_LABEL_OVERRIDES, resolveStructureDisplayLabel } from './education/presets';

export { HEAD_FACE_V3_LABEL_OVERRIDES, resolveStructureDisplayLabel };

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
${ID_TISSUE_GLSL}
uniform vec3 uO, uL, uD;
uniform float uConvex, uR0, uTheta, uWidth, uDepth;
uniform float uDeformOn, uDeformIndent, uDeformRadius, uVeinCompress, uArteryPulse, uRespPhase, uRespExcursionM;
uniform vec3 uDeformOrigin, uDeformDir;
uniform sampler2D tInfo, tFib, tTissue, tContext, tSlice0;
uniform vec4 uLM;
uniform vec4 uAnatRect; // uMin, uMax, vTop, vBot
` + NOISE_GLSL + /* glsl */ `
in vec2 vUv;
out vec4 fragColor;

float sq(float x){ return x * x; }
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
float modelRespWeight(float md){
  if (abs(md - 10.0) < 0.5) return 1.0;
  if (abs(md - 15.0) < 0.5) return 0.95;
  if (abs(md - 16.0) < 0.5) return 0.92;
  if (abs(md - 17.0) < 0.5) return 0.76;
  if (abs(md - 18.0) < 0.5) return 0.55;
  if (abs(md - 21.0) < 0.5) return 0.35;
  return 0.0;
}

vec4 trow(float rawId, int row){
  int id = decodeIdInt(rawId);
  return texelFetch(tTissue, ivec2(id & 1023, row * 4 + (id >> 10)), 0);
}
bool isExternalVesselWall(float idN, float idC, bool isArtery){
  if (sameId(idN, idC)) return false;
  if (!hasId(idN)) return true;
  float vKindN = trow(idN, 4).y;
  bool isThickN = (abs(vKindN - 1.0) < 0.5) || (trow(idN, 1).z >= 1.20);
  if (abs(trow(idN, 0).y - 4.0) < 0.5 && isThickN == isArtery) return false;
  return true;
}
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
  vec2 span = max(uLM.yw - uLM.xz, vec2(1e-5));
  vec2 uvLM = clamp((uv - uLM.xz) / span, 0.0, 1.0);
  vec3 f = normalize(texture(tFib, uvLM).xyz + 1e-6);
  vec4 ctx = texture(tContext, uvLM);
  float dEdge = ctx.x;
  float subW = ctx.w;
  vec2 nEdge = normalize(ctx.yz + vec2(1e-5));

  // Exact biomechanical coordinate sync matching USSim FS / TISSUE_FIELD_FS / SCATTER_FS
  vec3 pw = (abs(model - 5.0) > 0.5) ? inverseDeformWorld(uO + uv.x * uL + uv.y * uD) : (uO + uv.x * uL + uv.y * uD);
  if (abs(uRespExcursionM) > 1e-6){
    float respShiftY = (uRespExcursionM < 0.0 ? uRespExcursionM : -uRespExcursionM) * modelRespWeight(model);
    pw.y -= respShiftY;
  }
  vec3 pmm = pw * 1000.0;
  vec4 t0 = trow(id, 0), t1 = trow(id, 1), t2 = trow(id, 2), t3 = trow(id, 3);
  vec3 base = t2.rgb;
  bool isArtNerve = (hasId(id) && model == 0.0 && t1.z == 0.0);
  vec3 local = isArtNerve ? pmm : (pmm - t3.xyz * 1000.0);
  vec3 col = base;

  if (model == 0.0){
    if (isArtNerve){
      vec3 lw = warp3(local);
      mat3 Fn = fibreFrame(f);
      vec3 qn = vec3(dot(lw, Fn[0]), dot(lw, Fn[1]), dot(lw, Fn[2]) / 14.0) / 0.42;
      vec3 wn = worley(qn);
      float sept = 1.0 - smoothstep(0.0, 0.18, wn.y - wn.x);
      float epiRim = exp(-sq(dEdge / 0.22));
      col = mix(vec3(0.92, 0.74, 0.26), vec3(0.98, 0.94, 0.80), clamp(max(sept * 0.75, epiRim * 0.85), 0.0, 1.0));
    } else {
      // Visible Human subcutis golden-amber adipose lobules + retinacula cutis septa vs deep areolar fat
      vec3 pw3 = warp3(local);
      float lob1 = septumW(pw3, mat3(1.0), 2.3, 1.3, 0.075);
      float lob2 = septumW(pw3 + 9.4, mat3(1.0), 1.35, 1.1, 0.055);
      vec3 subCol = mix(vec3(0.94, 0.84, 0.54), vec3(0.84, 0.68, 0.36), 0.35 * vnoise3s(pw3 * 0.65));
      subCol = mix(subCol, vec3(0.96, 0.93, 0.84), clamp(lob1 * 0.62 + lob2 * 0.35, 0.0, 0.88));
      vec3 deepCol = mix(vec3(0.86, 0.74, 0.48), vec3(0.78, 0.63, 0.38), 0.4 * vnoise3s(pw3 * 0.5));
      deepCol = mix(deepCol, vec3(0.93, 0.89, 0.78), lob1 * 0.48);
      col = mix(deepCol, subCol, subW);
    }
  } else if (model == 1.0){
    // Cryosection skeletal muscle: rich myoglobin crimson marbled with perimysial fibroadipose septa + epimysium rim
    vec3 pw3 = warp3(local);
    mat3 F = fibreFrame(f);
    float s1 = septumW(pw3, F, t0.z, t0.w, 0.085);
    float s2 = septumW(pw3 + 17.0, F, t0.z * 2.1, t0.w * 1.2, 0.055);
    float marb = smoothstep(0.62, 0.90, vnoise3s(pw3 * 0.85));
    float epiRim = exp(-sq(dEdge / 0.24));
    vec3 musCore = mix(vec3(0.56, 0.16, 0.14), vec3(0.72, 0.24, 0.21), 0.45 + 0.55 * hash3(local * 2.6).x);
    col = mix(musCore, vec3(0.86, 0.52, 0.46), s1 * 0.48);
    col = mix(col, vec3(0.94, 0.84, 0.76), clamp(s2 * 0.65 + marb * 0.32, 0.0, 0.88));
    col = mix(col, vec3(0.95, 0.92, 0.88), epiRim * 0.60);
    float tw = smoothstep(0.35, 0.7, tendon);
    if (tw > 0.001){
      vec3 tc = mix(vec3(0.91, 0.87, 0.78), vec3(0.98, 0.96, 0.91), septumW(pw3, F, 0.38, 10.0, 0.2));
      col = mix(col, tc, tw);
    }
  } else if (model == 2.0 || model == 14.0){
    // Stratified pearlescent white-cream collagen fascia / aponeurosis / ligament
    vec3 pw3 = warp3(local);
    float sf = septumW(pw3, fibreFrame(f), max(t0.z, 0.35), max(t0.w, 4.0), 0.2);
    float strata = 0.5 + 0.5 * cos(dEdge * 12.0 + 1.5 * vnoise3s(pw3 * 1.6));
    float border = exp(-sq(dEdge / 0.24));
    col = mix(base * 0.88, vec3(0.97, 0.97, 0.94), clamp(0.45 * sf + 0.35 * strata + 0.40 * border, 0.0, 1.0));
  } else if (model == 3.0 || model == 13.0){
    // Per-fascicle yellow-cream nerve internal bundles vs pale buff interfascicular stroma & epineurium
    vec3 lw = local + 0.18 * (warp3(local) - local);
    mat3 Fn = fibreFrame(f);
    float cSz = model == 13.0 ? max(t0.z, 0.75) : clamp(t0.z, 0.38, 0.70);
    vec3 qn = vec3(dot(lw, Fn[0]), dot(lw, Fn[1]), dot(lw, Fn[2]) / max(t0.w, 12.0)) / cSz;
    vec3 wn = worley(qn);
    float sept = 1.0 - smoothstep(0.0, model == 13.0 ? 0.11 : 0.19, wn.y - wn.x);
    float epiRim = exp(-sq(dEdge / 0.26));
    vec3 fascicleCore = model == 13.0
      ? mix(vec3(0.84, 0.73, 0.40), vec3(0.93, 0.84, 0.54), 0.4 + 0.6 * vnoise3s(local * 2.0))
      : mix(vec3(0.90, 0.69, 0.20), vec3(0.96, 0.81, 0.36), 0.4 + 0.6 * vnoise3s(local * 2.4));
    vec3 epineurium = mix(vec3(0.97, 0.93, 0.78), vec3(0.97, 0.95, 0.90), epiRim);
    col = mix(fascicleCore, epineurium, clamp(max(sept * 0.78, epiRim * 0.88), 0.0, 1.0));
  } else if (model == 4.0){
    // Cryosection vessel wall rings (tunica media + adventitia) vs deep arterial/venous luminal blood
    float idC = texture(tSlice0, uvLM).x;
    vec4 t4 = trow(id, 4);
    bool isArtery = (abs(t4.y - 1.0) < 0.5) || (t1.z >= 1.20);
    float rInnerMm = isArtery ? 0.24 : 0.16;
    float rOuterMm = isArtery ? 0.44 : 0.27;
    vec2 stepIn = (nEdge * rInnerMm * 0.001) / span;
    vec2 stepOut = (nEdge * rOuterMm * 0.001) / span;
    vec2 stepPerp = (vec2(-nEdge.y, nEdge.x) * rInnerMm * 0.001) / span;
    float hitIn = (isExternalVesselWall(texture(tSlice0, clamp(uvLM + stepIn, 0.0, 1.0)).x, idC, isArtery) ||
                   isExternalVesselWall(texture(tSlice0, clamp(uvLM - stepIn, 0.0, 1.0)).x, idC, isArtery) ||
                   isExternalVesselWall(texture(tSlice0, clamp(uvLM + stepPerp, 0.0, 1.0)).x, idC, isArtery) ||
                   isExternalVesselWall(texture(tSlice0, clamp(uvLM - stepPerp, 0.0, 1.0)).x, idC, isArtery)) ? 1.0 : 0.0;
    float hitOut = (isExternalVesselWall(texture(tSlice0, clamp(uvLM + stepOut, 0.0, 1.0)).x, idC, isArtery) ||
                    isExternalVesselWall(texture(tSlice0, clamp(uvLM - stepOut, 0.0, 1.0)).x, idC, isArtery)) ? 1.0 : 0.0;
    float ctxBand = exp(-sq(max(dEdge - 0.18, 0.0) / (isArtery ? 0.32 : 0.19)));
    float wallW = clamp(max(max(hitIn, 0.58 * hitOut), ctxBand * 0.65), 0.0, 1.0);
    vec3 lumenCol = isArtery
      ? mix(vec3(0.46, 0.07, 0.09), vec3(0.64, 0.11, 0.13), 0.4 + 0.6 * vnoise3s(local * 1.8))
      : mix(vec3(0.14, 0.18, 0.36), vec3(0.22, 0.28, 0.48), 0.4 + 0.6 * vnoise3s(local * 1.6));
    vec3 wallCol = isArtery
      ? mix(vec3(0.84, 0.58, 0.54), vec3(0.95, 0.85, 0.78), 0.4 + 0.6 * vnoise3s(local * 3.5))
      : mix(vec3(0.56, 0.62, 0.76), vec3(0.76, 0.80, 0.88), 0.4 + 0.6 * vnoise3s(local * 3.2));
    col = mix(lumenCol, wallCol, wallW);
  } else if (model == 5.0){
    // Dense ivory cortical bone collar (~1.15 mm) vs vascularized cancellous trabecular marrow
    float edge = 0.0;
    for (int k = 0; k < 8; k++){
      float a = float(k) * 0.785398;
      vec3 bn = planeToBeam(uv + 0.00115 * vec2(cos(a), sin(a)));
      if (bn.z < 0.5 || !sameId(texture(tInfo, bn.xy).x, id)) edge = 1.0;
    }
    float tr = septumW(warp3(local), mat3(1.0), 1.25, 1.0, 0.17);
    float marNoise = vnoise3s(local * 1.6);
    vec3 marrow = mix(vec3(0.72, 0.38, 0.32), vec3(0.88, 0.64, 0.52), 0.5 * marNoise);
    vec3 canc = mix(marrow, vec3(0.93, 0.84, 0.70), clamp(tr * 0.85 + 0.25, 0.0, 1.0));
    col = mix(canc, vec3(0.97, 0.94, 0.86), edge);
  } else if (model == 6.0){
    float ch = vnoise3s(local * 2.2);
    float rim = exp(-sq(dEdge / 0.25));
    col = mix(mix(vec3(0.72, 0.86, 0.93), vec3(0.82, 0.92, 0.96), ch * 0.45), vec3(0.92, 0.96, 0.98), rim * 0.55);
  } else if (model == 7.0){
    float fc = septumW(warp3(local), fibreFrame(f), 0.6, 2.0, 0.18);
    col = mix(vec3(0.78, 0.87, 0.91), vec3(0.94, 0.96, 0.97), fc * 0.55);
  } else if (model == 8.0){
    float rim = exp(-sq(dEdge / 0.24));
    col = mix(vec3(0.42, 0.76, 0.90), vec3(0.86, 0.94, 0.97), rim * 0.65);
  } else if (model == 9.0){
    float dHil = length(local) / 2.8;
    float hil = exp(-2.0 * dHil * dHil);
    float capRim = exp(-sq(dEdge / 0.24));
    col = mix(vec3(0.68, 0.48, 0.66), vec3(0.92, 0.82, 0.54), hil * 0.75);
    col = mix(col, vec3(0.92, 0.88, 0.90), capRim * 0.55);
  } else if (model == 10.0){
    float alv = septumW(warp3(local), mat3(1.0), 1.4, 1.0, 0.12);
    col = mix(base * 0.86, vec3(0.94, 0.74, 0.82), alv * 0.58);
  } else if (model == 11.0){
    col = mix(vec3(0.14, 0.20, 0.28), vec3(0.75, 0.90, 0.98), 0.25 * exp(-sq(dEdge / 0.30)));
  } else if (model == 12.0){
    float par = vnoise3s(local * 1.8);
    float lob = septumW(warp3(local), mat3(1.0), 1.6, 1.1, 0.10);
    col = mix(base * 0.90, vec3(0.92, 0.60, 0.56), par * 0.40);
    col = mix(col, vec3(0.94, 0.84, 0.80), lob * 0.35);
  } else if (model == 15.0){
    // Liver: mahogany hepatic lobules (~1.45 mm), portal triads, Glisson capsule rim
    vec3 pw3 = warp3(local * 0.85);
    float lob = septumW(pw3, mat3(1.0), 1.45, 1.0, 0.085);
    float cent = exp(-sq(worley(pw3 / 1.45).x / 0.22));
    float triad = smoothstep(0.72, 0.92, vnoise3s(local * 0.9 + 4.2)) * lob;
    float cap = exp(-sq(dEdge / 0.24));
    col = mix(vec3(0.49, 0.18, 0.16), vec3(0.60, 0.26, 0.22), 0.4 + 0.6 * vnoise3s(local * 1.4));
    col = mix(col, vec3(0.36, 0.11, 0.12), cent * 0.42);
    col = mix(col, vec3(0.74, 0.46, 0.40), clamp(lob * 0.38 + triad * 0.45, 0.0, 0.8));
    col = mix(col, vec3(0.86, 0.78, 0.74), cap * 0.65);
  } else if (model == 16.0){
    // Spleen: plum-crimson red pulp speckled with white-pulp follicles & fibroelastic trabeculae
    vec3 pw3 = warp3(local * 0.95);
    float wp = smoothstep(0.66, 0.88, vnoise3s(local * 1.9 + 2.3));
    float trab = septumW(pw3, mat3(1.0), 2.6, 1.4, 0.075);
    float cap = exp(-sq(dEdge / 0.24));
    col = mix(vec3(0.38, 0.11, 0.19), vec3(0.51, 0.16, 0.26), 0.4 + 0.6 * vnoise3s(local * 1.3));
    col = mix(col, vec3(0.68, 0.38, 0.46), wp * 0.48);
    col = mix(col, vec3(0.84, 0.72, 0.76), trab * 0.40);
    col = mix(col, vec3(0.82, 0.74, 0.78), cap * 0.58);
  } else if (model == 17.0){
    // Kidney: fibrous capsule -> reddish-brown cortex -> medullary pyramids -> golden fat renal sinus
    vec3 pw3 = warp3(local);
    float isSinusHint = smoothstep(0.55, 0.85, base.r - base.b * 0.35 + (base.g > 0.6 ? 0.35 : 0.0));
    float cap = exp(-sq(dEdge / 0.26));
    float medZone = smoothstep(4.2, 6.2, dEdge) * (1.0 - smoothstep(10.5, 13.5, dEdge));
    float ang = atan(local.y + 0.01, local.x + 0.01);
    float pyramid = smoothstep(0.20, 0.78, 0.5 + 0.5 * cos(ang * 7.0 + vnoise3s(pw3 * 0.15) * 2.2));
    float sinusZone = max(smoothstep(11.5, 16.0, dEdge), isSinusHint * 0.90);
    vec3 cortex = mix(vec3(0.54, 0.21, 0.19), vec3(0.64, 0.27, 0.23), vnoise3s(local * 2.1));
    vec3 medulla = mix(vec3(0.36, 0.12, 0.17), vec3(0.46, 0.16, 0.21), 0.5 + 0.5 * vnoise3s(local * 2.6));
    vec3 sinusFat = mix(vec3(0.90, 0.78, 0.44), vec3(0.95, 0.88, 0.66), septumW(pw3, mat3(1.0), 1.8, 1.1, 0.09));
    col = mix(cortex, medulla, medZone * pyramid * 0.85);
    col = mix(col, sinusFat, sinusZone);
    col = mix(col, vec3(0.88, 0.84, 0.78), cap * 0.62);
  } else if (model == 18.0){
    // Pancreas: golden-tan lobulated acinar clusters + interlobular adipose septa + duct hint
    vec3 pw3 = warp3(local);
    float lob = septumW(pw3, mat3(1.0), 2.3, 1.2, 0.11);
    float acini = vnoise3s(local * 2.4);
    float duct = exp(-sq(dEdge - 7.5) / 1.4) * smoothstep(6.0, 9.0, dEdge);
    col = mix(vec3(0.80, 0.63, 0.39), vec3(0.91, 0.78, 0.54), acini);
    col = mix(col, vec3(0.95, 0.90, 0.76), lob * 0.55);
    col = mix(col, vec3(0.68, 0.78, 0.82), duct * 0.45);
  } else if (model == 19.0){
    // Fluid viscus (gallbladder bile, urinary bladder urine, globe vitreous, CSF ventricles)
    float wall = exp(-sq(dEdge / 0.65));
    float swirl = 0.5 + 0.5 * vnoise3s(local * 0.35 + vec3(0.0, uRespPhase * 0.2, 0.0));
    vec3 lumenCol = mix(base * 0.42 + vec3(0.06, 0.12, 0.14), base * 0.58 + vec3(0.10, 0.16, 0.18), swirl);
    vec3 wallCol = mix(base * 0.92, vec3(0.88, 0.82, 0.74), 0.38);
    col = mix(lumenCol, wallCol, wall * 0.92);
  } else if (model == 20.0){
    // GI bowel/stomach: concentric muscularis + folded mucosa + dark aerated gas/chyme lumen
    vec3 pw3 = warp3(local);
    float fold = 0.5 + 0.5 * sin(dEdge * 2.2 + 2.4 * vnoise3s(pw3 * 0.45));
    float wallW = exp(-sq(dEdge / 1.65));
    float submuc = exp(-sq((dEdge - 0.95) / 0.55));
    vec3 lumenCol = mix(vec3(0.15, 0.13, 0.12), vec3(0.32, 0.25, 0.20), smoothstep(0.55, 0.88, vnoise3s(local * 1.1)));
    vec3 mucosa = mix(vec3(0.74, 0.41, 0.40), vec3(0.89, 0.62, 0.57), fold);
    col = mix(lumenCol, mucosa, clamp(wallW + 0.35 * submuc, 0.0, 1.0));
    col = mix(col, vec3(0.92, 0.84, 0.80), exp(-sq(dEdge / 0.24)) * 0.55);
  } else if (model == 21.0){
    // Myocardium: helical interlaced striated crimson bundles + glistening endocardial/pericardial rim
    vec3 pw3 = warp3(local);
    mat3 F = fibreFrame(f);
    float s1 = septumW(pw3, F, 0.75, 4.5, 0.10);
    float fib = vnoise3s(vec3(dot(local, F[0]), dot(local, F[1]), dot(local, F[2]) * 0.18) * 2.2);
    float rim = exp(-sq(dEdge / 0.28));
    col = mix(vec3(0.52, 0.12, 0.13), vec3(0.68, 0.19, 0.19), fib);
    col = mix(col, vec3(0.84, 0.52, 0.48), s1 * 0.38);
    col = mix(col, vec3(0.92, 0.86, 0.82), rim * 0.58);
  } else if (model == 22.0){
    // Brain/meninges: pink-beige gyral cortical ribbon -> ivory white matter -> pearlescent meninges
    vec3 pw3 = warp3(local * 0.45);
    float isWhite = smoothstep(0.75, 0.88, dot(base, vec3(0.333))) * smoothstep(2.4, 4.5, dEdge);
    float gyri = 0.5 + 0.5 * vnoise3s(pw3 * 0.32);
    float cortexBand = 1.0 - smoothstep(2.0, 3.6, dEdge);
    float meninges = exp(-sq(dEdge / 0.30));
    vec3 greyM = mix(vec3(0.66, 0.50, 0.48), vec3(0.77, 0.61, 0.58), gyri);
    vec3 whiteM = mix(vec3(0.91, 0.86, 0.78), vec3(0.96, 0.93, 0.87), 0.5 + 0.5 * vnoise3s(local * 0.8));
    col = mix(whiteM, greyM, max(cortexBand * (1.0 - isWhite * 0.8), 1.0 - isWhite));
    col = mix(col, vec3(0.93, 0.92, 0.90), meninges * 0.52);
  }
  fragColor = vec4(col, 1.0);
}`;

const FS = /* glsl */ `
precision highp float; precision highp int; precision highp sampler2D;
${ID_TISSUE_GLSL}
uniform float uConvex, uR0, uTheta, uWidth, uDepth, uFreq;
uniform float uInjOn, uNeedleOn;
uniform vec2 uInjC, uInjR, uNeedleA, uNeedleB;
uniform sampler2D tEnv, tEnvCompare, tInfo, tAnat, tSmooth0, tShadow, tScat0, tSlice1, tPlaneField0, tPlaneField2, tContext;
uniform vec4 uLM;
uniform vec4 uAnatRect; // uMin, uMax, vTop, vBot
uniform vec4 uView;     // viewport w, h (px), pxPerM, top padding px
uniform float uVTop;    // plane v at top of image (m)
uniform int uMode, uDebugMode;
uniform float uSplit, uGain, uDR, uSeed, uAlphaOut, uElecNoiseOn, uContourAlpha, uAcousticsV5;
uniform float uCompareSplitOn, uCompareSplitX, uCompareV5;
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
  return decodeIdFloat(texture(tInfo, b.xy).x);
}
float sonoFromEnv(float env, vec3 b, vec2 px, float isV5){
  float rcm = b.y * uDepth * 100.0;
  float nDb = (isV5 > 0.5)
    ? (-67.5 + min(2.0 * uFreq * 0.14 * rcm, 11.0))
    : (-74.0 + min(2.0 * uFreq * 0.16 * rcm, 18.0));
  vec3 h = hash3(vec3(px, uSeed));
  float n = (uElecNoiseOn > 0.5)
    ? (pow(10.0, nDb / 20.0) * sqrt(max(-2.0 * log(clamp(h.x, 1e-6, 1.0)), 0.0)))
    : 0.0;
  float envN = sqrt(env * env + n * n);
  float v5Gain = (isV5 > 0.5) ? 5.0 : 0.0;
  float db = 20.0 * log(max(envN, 1e-7)) / log(10.0) + uGain + v5Gain;
  float g = clamp((db + uDR) / uDR, 0.0, 1.0);
  float lutBase = 0.028;
  float loToe = lutBase + smoothstep(0.0, 0.20, g) * 0.068;
  float sCurve = g * g * (3.0 - 2.0 * g);
  float lut = lutBase + (pow(g, 1.88) * 0.92 + sCurve * 0.08) * (0.965 - lutBase);
  return clamp(mix(loToe, lut, smoothstep(0.06, 0.28, g)), 0.0, 0.965);
}
float sonoAt(vec3 b, vec2 px){
  return sonoFromEnv(texture(tEnv, b.xy).x, b, px, uAcousticsV5);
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
  float id = decodeIdFloat(texture(tInfo, b.xy).x);
  if (id < 0.5) return vec3(0.06, 0.07, 0.09);
  return 0.22 + 0.74 * hash3(vec3(id * 1.37, id * 2.71, id * 0.53));
}

vec3 anatomyAt(vec3 b, vec2 px, vec2 uv){
  vec2 anatUv = (uv - uAnatRect.xz) / max(uAnatRect.yw - uAnatRect.xz, vec2(1e-5));
  vec3 col = texture(tAnat, anatUv).rgb;
  float id = decodeIdFloat(texture(tInfo, b.xy).x);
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
  bool useCompare = (uCompareSplitOn > 0.5 && uMode != 1);
  float cxs = uCompareSplitX * uView.x;
  float g;
  if (useCompare && px.x >= cxs){
    g = sonoFromEnv(texture(tEnvCompare, b.xy).x, b, px, uCompareV5);
  } else {
    g = sonoAt(b, px);
  }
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
  if (useCompare && abs(px.x - cxs) < 1.5){
    col = mix(vec3(0.28, 0.86, 0.98), vec3(0.98, 0.72, 0.22), smoothstep(0.45, 0.55, abs(vUv.y - 0.5)));
  }
  if (uContourAlpha > 0.001 && uMode != 1){
    float id = decodeIdFloat(texture(tInfo, b.xy).x);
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
  private lastSyncedSimVersion = -1;
  private cacheDirty = true;
  private rtCache: THREE.WebGLRenderTarget;
  private blitScene = new THREE.Scene();
  private blitMat: THREE.RawShaderMaterial;
  private _prevClear = new THREE.Color();
  private _prevViewport = new THREE.Vector4();
  private _prevScissor = new THREE.Vector4();
  private _prevView = new THREE.Vector4();
  private _prevClearEnsure = new THREE.Color();
  private _prevViewportEnsure = new THREE.Vector4();
  private _prevScissorEnsure = new THREE.Vector4();
  private seed = 1;
  mode = MODES.SONO as number;
  debugMode = 0;
  split = 0.5;
  gain = -6;
  dr = 60;
  elecNoiseOn = true;
  alphaOut = 0;
  contourOverlayAlpha = 0;
  compareSplitOn = false;
  compareSplitX = 0.5;
  compareRightMode: AcousticsMode = 'v5';
  compareV5 = 1;
  private roiBuf = new Uint8Array(32 * 32 * 4);
  private cachedRoiSnr: number | null = null;
  private snrReadInFlight = false;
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
        uDeformOn: sim.common.uDeformOn,
        uDeformOrigin: sim.common.uDeformOrigin,
        uDeformDir: sim.common.uDeformDir,
        uDeformIndent: sim.common.uDeformIndent,
        uDeformRadius: sim.common.uDeformRadius,
        uVeinCompress: sim.common.uVeinCompress,
        uArteryPulse: sim.common.uArteryPulse,
        uRespPhase: sim.common.uRespPhase,
        uRespExcursionM: sim.common.uRespExcursionM,
        uLM: sim.common.uLM,
        tTissue: sim.common.tTissue,
        tInfo: { value: sim.rtScat.textures[1] }, tFib: { value: sim.rtSlice.textures[1] },
        tContext: { value: sim.rtContext.texture }, tSlice0: { value: sim.rtSlice.textures[0] },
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
        tEnv: { value: sim.rtEnv.texture }, tEnvCompare: { value: sim.rtEnvCompare.texture },
        tInfo: { value: sim.rtScat.textures[1] }, tAnat: { value: this.rtAnat.texture },
        tSmooth0: { value: sim.rtSmooth.textures[0] }, tShadow: { value: sim.rtShadow.texture }, tScat0: { value: sim.rtScat.textures[0] },
        tSlice1: { value: sim.rtSlice.textures[1] }, tPlaneField0: { value: sim.rtPlaneField.textures[0] },
        tPlaneField2: { value: sim.rtPlaneField.textures[2] }, tContext: { value: sim.rtContext.texture },
        uAnatRect: { value: anatRect },
        uView: { value: new THREE.Vector4() }, uVTop: { value: 0 }, uMode: { value: 0 }, uDebugMode: { value: 0 },
        uSplit: { value: 0.5 }, uGain: { value: -6 }, uDR: { value: 60 }, uSeed: { value: 1 },
        uAlphaOut: { value: 0 }, uElecNoiseOn: { value: 1 }, uContourAlpha: { value: 0 },
        uAcousticsV5: sim.common.uAcousticsV5,
        uCompareSplitOn: { value: 0 },
        uCompareSplitX: { value: 0.5 },
        uCompareV5: { value: 1 },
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

  setCompareSplit(on: boolean, splitX?: number, rightMode?: AcousticsMode) {
    this.compareSplitOn = Boolean(on);
    if (splitX !== undefined && Number.isFinite(splitX)) {
      this.compareSplitX = Math.max(0.08, Math.min(0.92, splitX));
    }
    if (rightMode !== undefined) {
      this.compareRightMode = rightMode;
      this.compareV5 = rightMode === 'v4' ? 0 : 1;
    }
    this.mat.uniforms.uCompareSplitOn.value = this.compareSplitOn ? 1 : 0;
    this.mat.uniforms.uCompareSplitX.value = this.compareSplitX;
    this.mat.uniforms.uCompareV5.value = this.compareV5;
    this.cacheDirty = true;
  }

  getCompareSplit() {
    return {
      on: this.compareSplitOn,
      splitX: this.compareSplitX,
      rightMode: this.compareRightMode,
    };
  }

  private computeRoiSnrFromBuf(): number | null {
    let sum = 0;
    let sum2 = 0;
    let cnt = 0;
    for (let i = 0; i < 32 * 32; i++) {
      const o = i * 4;
      const v = this.roiBuf[o];
      if (v <= 8) continue;
      sum += v;
      sum2 += v * v;
      cnt++;
    }
    if (cnt < 64) return null;
    const mean = sum / cnt;
    const varV = Math.max(0, sum2 / cnt - mean * mean);
    const std = Math.sqrt(varV);
    if (std < 1e-3) return null;
    return mean / std;
  }

  /** Lightweight ROI speckle SNR from cached RGBA8 US output (intended to be throttled >=500 ms). */
  readCachedRoiSnr(renderer: THREE.WebGLRenderer): number | null {
    const rw = this.rtCache.width;
    const rh = this.rtCache.height;
    if (rw < 48 || rh < 48) return null;
    const x0 = Math.max(0, Math.floor(rw * 0.42) - 16);
    const y0 = Math.max(0, Math.floor(rh * 0.48) - 16);
    if (x0 + 32 > rw || y0 + 32 > rh) return null;
    const prev = renderer.getRenderTarget();
    try {
      renderer.readRenderTargetPixels(this.rtCache, x0, y0, 32, 32, this.roiBuf);
    } catch {
      return null;
    } finally {
      renderer.setRenderTarget(prev);
    }
    const snr = this.computeRoiSnrFromBuf();
    this.cachedRoiSnr = snr;
    return snr;
  }

  /** Non-blocking WebGL2 PBO + fenceSync ROI speckle SNR readback (zero main-thread glFinish stall). */
  requestCachedRoiSnrAsync(renderer: THREE.WebGLRenderer, onReady?: (snr: number | null) => void): number | null {
    const rw = this.rtCache.width;
    const rh = this.rtCache.height;
    if (this.snrReadInFlight || rw < 48 || rh < 48) return this.cachedRoiSnr;
    const x0 = Math.max(0, Math.floor(rw * 0.42) - 16);
    const y0 = Math.max(0, Math.floor(rh * 0.48) - 16);
    if (x0 + 32 > rw || y0 + 32 > rh) return this.cachedRoiSnr;
    const asyncFn = (renderer as unknown as {
      readRenderTargetPixelsAsync?: (
        rt: THREE.WebGLRenderTarget,
        x: number,
        y: number,
        w: number,
        h: number,
        buf: Uint8Array
      ) => Promise<Uint8Array>;
    }).readRenderTargetPixelsAsync;
    if (typeof asyncFn !== 'function') {
      const snr = this.readCachedRoiSnr(renderer);
      onReady?.(snr);
      return snr;
    }
    this.snrReadInFlight = true;
    asyncFn.call(renderer, this.rtCache, x0, y0, 32, 32, this.roiBuf)
      .then(() => {
        const s = this.computeRoiSnrFromBuf();
        this.cachedRoiSnr = s;
        onReady?.(s);
      })
      .catch(() => {})
      .finally(() => {
        this.snrReadInFlight = false;
      });
    return this.cachedRoiSnr;
  }

  invalidateAnatomy() {
    this.anatDirty = true;
  }

  invalidateGpuState(): void {
    this.anatDirty = true;
    this.lastSyncedSimVersion = -1;
    this.cacheDirty = true;
  }

  getAnatMaterial(): THREE.RawShaderMaterial {
    return this.anatMat;
  }

  getAnatShaderSource(): string {
    return ANAT_FS;
  }

  private ensureAnatomy(renderer: THREE.WebGLRenderer) {
    if (this.mode === MODES.SONO) return;
    const simVer = typeof (this.sim as any).getVisualSyncVersion === 'function'
      ? (this.sim as any).getVisualSyncVersion()
      : 0;
    if (!this.anatDirty && this.lastSyncedSimVersion === simVer) return;
    const r = this.planeRect();
    (this.anatMat.uniforms.uAnatRect.value as THREE.Vector4).set(r.uMin, r.uMax, r.vTop, r.vBot);
    const prev = renderer.getRenderTarget();
    const prevClear = renderer.getClearColor(this._prevClearEnsure);
    const prevAlpha = renderer.getClearAlpha();
    const prevScissorTest = renderer.getScissorTest();
    const prevViewport = renderer.getViewport(this._prevViewportEnsure);
    const prevScissor = renderer.getScissor(this._prevScissorEnsure);
    try {
      renderer.setScissorTest(false);
      renderer.setRenderTarget(this.rtAnat);
      renderer.render(this.anatScene, this.cam);
      this.anatDirty = false;
      this.lastSyncedSimVersion = simVer;
    } finally {
      renderer.setRenderTarget(prev);
      renderer.setViewport(prevViewport);
      renderer.setScissor(prevScissor);
      renderer.setScissorTest(prevScissorTest);
      renderer.setClearColor(prevClear, prevAlpha);
    }
  }

  /** Layout: fit the scan geometry inside w x h px. Returns geometry for HUD overlays. */
  layout(w: number, h: number, opts?: { padX?: number; minTop?: number; padBot?: number }) {
    const p = this.sim.probe;
    const ext = this.sim.planeExtents();
    const vTop = p.kind === 'convex' ? p.radius * Math.cos(p.thetaMax) - p.radius : 0;
    const uRange = ext.uMax - ext.uMin, vRange = p.depth - vTop;
    const padX = opts?.padX ?? 34, minTop = opts?.minTop ?? 34, padBot = opts?.padBot ?? 52;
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

  /** viewport px (top-left origin, CSS-like) -> plane (u,v) metres */
  cssToPlane(cssX: number, cssY: number, w: number) {
    return { uM: (cssX - 0.5 * w) / this.pxPerM, vM: this.vTop + (cssY - this.padTop) / this.pxPerM };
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
    u.uCompareSplitOn.value = this.compareSplitOn ? 1 : 0;
    u.uCompareSplitX.value = this.compareSplitX;
    u.uCompareV5.value = this.compareV5;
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
    if (this.cacheDirty) {
      redraw = true;
    }
    const prevRT = renderer.getRenderTarget();
    const prevClear = renderer.getClearColor(this._prevClear);
    const prevAlpha = renderer.getClearAlpha();
    const prevScissorTest = renderer.getScissorTest();
    const prevViewport = renderer.getViewport(this._prevViewport);
    const prevScissor = renderer.getScissor(this._prevScissor);
    const u = this.mat.uniforms;
    const prevView = this._prevView.copy(u.uView.value);
    const prevVTop = u.uVTop.value;
    const prevMode = u.uMode.value;
    const prevAlphaOut = u.uAlphaOut.value;
    try {
      if (redraw) {
        renderer.setScissorTest(false);
        this.render(renderer, this.rtCache, rect.w, rect.h, dpr);
        this.cacheDirty = false;
      }
      renderer.setRenderTarget(null);
      renderer.setViewport(rect.x, rect.y, rect.w, rect.h);
      renderer.setScissor(rect.x, rect.y, rect.w, rect.h);
      renderer.setScissorTest(true);
      renderer.render(this.blitScene, this.cam);
    } finally {
      u.uView.value.copy(prevView);
      u.uVTop.value = prevVTop;
      u.uMode.value = prevMode;
      u.uAlphaOut.value = prevAlphaOut;
      renderer.setRenderTarget(prevRT);
      renderer.setViewport(prevViewport);
      renderer.setScissor(prevScissor);
      renderer.setScissorTest(prevScissorTest);
      renderer.setClearColor(prevClear, prevAlpha);
    }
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
    const prevRT = renderer.getRenderTarget();
    const prevClear = renderer.getClearColor(this._prevClear);
    const prevAlpha = renderer.getClearAlpha();
    const prevScissorTest = renderer.getScissorTest();
    const prevViewport = renderer.getViewport(this._prevViewport);
    const prevScissor = renderer.getScissor(this._prevScissor);
    const prevView = this._prevView.copy(u.uView.value);
    const prevVTop = u.uVTop.value;
    const prevMode = u.uMode.value;
    const prevAlphaOut = u.uAlphaOut.value;
    const prevCompareOn = u.uCompareSplitOn.value;
    const save = { pxPerM: this.pxPerM, vTop: this.vTop, padTop: this.padTop };
    const ppm = Math.min(w / (r.uMax - r.uMin), h / (r.vBot - r.vTop));
    try {
      u.uView.value.set(w, h, ppm, h - (r.vBot - r.vTop) * ppm);
      u.uVTop.value = r.vTop; u.uMode.value = this.mode === MODES.SPLIT ? MODES.OVERLAY : this.mode;
      u.uDebugMode.value = this.debugMode;
      u.uGain.value = this.gain; u.uDR.value = this.dr; u.uAlphaOut.value = 1;
      u.uElecNoiseOn.value = this.elecNoiseOn ? 1 : 0;
      u.uContourAlpha.value = this.contourOverlayAlpha;
      u.uCompareSplitOn.value = 0;
      renderer.setScissorTest(false);
      renderer.setRenderTarget(target);
      renderer.setClearColor(0x000000, 0);
      renderer.clear();
      renderer.render(this.scene, this.cam);
    } finally {
      u.uView.value.copy(prevView);
      u.uVTop.value = prevVTop;
      u.uMode.value = prevMode;
      u.uAlphaOut.value = prevAlphaOut;
      u.uCompareSplitOn.value = prevCompareOn;
      renderer.setRenderTarget(prevRT);
      renderer.setViewport(prevViewport);
      renderer.setScissor(prevScissor);
      renderer.setScissorTest(prevScissorTest);
      renderer.setClearColor(prevClear, prevAlpha);
      Object.assign(this, save);
    }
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
