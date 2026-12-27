import * as THREE from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { MeshoptDecoder } from 'three/examples/jsm/libs/meshopt_decoder.module.js';
import type { VisualStyle } from './core/contracts';
import type { Vec3Tuple } from './core/coordinateFrames';
import type { StructureMeta } from './tissues';
import { resolveModelsUrl } from './anatomy/anatomyLoader';
import { getRespiratoryExcursionWeight } from './anatomy/tissueProperties';

/**
 * 3D anatomical surface materials supporting 3 distinct visual styles
 * ('atlas', 'dissection', 'clinical') with continuous Frisvad/Duff fibre basis,
 * baked contact occlusion, and optional biomechanical contact deformation uniforms.
 *
 * 3D layer/style visibility NEVER alters ultrasound LabelMap visibility.
 */
export interface Structure {
  meta: StructureMeta;
  mesh: THREE.Mesh;
  index: number;  // 1-based tissue id
}

export interface StyleLook {
  color: string;
  rough: number;
  clearcoat: number;
  sheen: number;
  sheenColor: string;
  opacity: number;
  saturation: number;
  fibreContrast: number;
}

export interface VisualStyleProfile {
  id: VisualStyle;
  label: string;
  description: string;
  roughnessScale: number;
  roughnessBias: number;
  clearcoatScale: number;
  sheenScale: number;
  saturation: number;
  fibreContrast: number;
  translucentOpacityScale: number;
  categoryOverrides: Partial<Record<string, Partial<StyleLook>>>;
}

type BaseLook = {
  color: string;
  rough: number;
  clearcoat?: number;
  sheen?: number;
  opacity?: number;
  pattern: number; // 0 none, 1 muscle, 2 fibrous, 3 nerve, 4 bone, 5 vessel, 6 fascia, 7 brain sulci, 8 visceral serosa
};

const LOOKS: Record<string, BaseLook> = {
  muscle:          { color: '#a3322b', rough: 0.44, pattern: 1 },
  bone:            { color: '#ead9b4', rough: 0.62, pattern: 4 },
  cartilage:       { color: '#c3dfec', rough: 0.20, clearcoat: 0.25, pattern: 0 },
  labrum:          { color: '#d9e9ef', rough: 0.28, pattern: 2 },
  capsule:         { color: '#d6dee4', rough: 0.28, pattern: 2 },
  ligament:        { color: '#d9dfe2', rough: 0.28, pattern: 2 },
  fascia:          { color: '#e4ecf5', rough: 0.24, sheen: 0.35, opacity: 0.22, pattern: 6 },
  pleura:          { color: '#b8e6ff', rough: 0.18, sheen: 0.40, opacity: 0.34, pattern: 6 },
  lung:            { color: '#cf8ca2', rough: 0.52, pattern: 0 },
  airway:          { color: '#c4dce8', rough: 0.26, pattern: 0 },
  gland:           { color: '#b85a52', rough: 0.40, pattern: 0 },
  fat:             { color: '#e6c86e', rough: 0.52, sheen: 0.15, pattern: 0 },
  viscus:          { color: '#8f3932', rough: 0.24, clearcoat: 0.34, sheen: 0.22, pattern: 8 },
  bowel:           { color: '#d48e82', rough: 0.26, clearcoat: 0.30, sheen: 0.24, pattern: 8 },
  heart:           { color: '#a82e2e', rough: 0.32, clearcoat: 0.22, sheen: 0.20, pattern: 1 },
  brain:           { color: '#d9b5ad', rough: 0.44, clearcoat: 0.14, sheen: 0.18, pattern: 7 },
  eye:             { color: '#d2e6f2', rough: 0.12, clearcoat: 0.55, opacity: 0.72, pattern: 0 },
  sclera:          { color: '#f3f5f7', rough: 0.16, clearcoat: 0.65, pattern: 0 },
  cornea:          { color: '#d8f1ff', rough: 0.06, clearcoat: 0.95, opacity: 0.30, pattern: 0 },
  iris:            { color: '#3b6a94', rough: 0.34, clearcoat: 0.25, pattern: 0 },
  lens:            { color: '#d7eef8', rough: 0.08, clearcoat: 0.85, opacity: 0.52, pattern: 0 },
  retina:          { color: '#c45e3d', rough: 0.38, pattern: 0 },
  anterior_chamber:{ color: '#bfe6f8', rough: 0.08, clearcoat: 0.65, opacity: 0.22, pattern: 0 },
  vitreous:        { color: '#161f2b', rough: 0.10, clearcoat: 0.45, opacity: 0.88, pattern: 0 },
  tongue:          { color: '#c95c63', rough: 0.36, clearcoat: 0.28, sheen: 0.22, pattern: 8 },
  oral_mucosa:     { color: '#d97c82', rough: 0.30, clearcoat: 0.30, pattern: 8 },
  teeth:           { color: '#f5f1e6', rough: 0.14, clearcoat: 0.72, pattern: 0 },
  spinal_cord:     { color: '#efe5d6', rough: 0.38, pattern: 7 },
  meninges:        { color: '#d8e3eb', rough: 0.22, sheen: 0.42, opacity: 0.28, pattern: 6 },
  fluid_viscus:    { color: '#6ba888', rough: 0.16, clearcoat: 0.45, opacity: 0.76, pattern: 0 },
  liver:           { color: '#7b2c25', rough: 0.22, clearcoat: 0.36, sheen: 0.18, pattern: 8 },
  spleen:          { color: '#64243b', rough: 0.24, clearcoat: 0.34, sheen: 0.20, pattern: 8 },
  kidney:          { color: '#8c352f', rough: 0.25, clearcoat: 0.32, sheen: 0.18, pattern: 8 },
  pancreas:        { color: '#deb46d', rough: 0.42, clearcoat: 0.12, sheen: 0.18, pattern: 8 },
  gallbladder:     { color: '#4d7c47', rough: 0.18, clearcoat: 0.42, opacity: 0.86, pattern: 8 },
  urinary_bladder: { color: '#cfa37a', rough: 0.28, clearcoat: 0.26, opacity: 0.88, pattern: 8 },
  stomach:         { color: '#cf7c70', rough: 0.24, clearcoat: 0.34, sheen: 0.22, pattern: 8 },
  brain_white_matter: { color: '#efe5d6', rough: 0.38, clearcoat: 0.12, pattern: 7 },
  brain_csf:       { color: '#9fd7ee', rough: 0.14, clearcoat: 0.48, opacity: 0.42, pattern: 0 },
  pericardium:     { color: '#e2ebf2', rough: 0.20, sheen: 0.45, opacity: 0.30, pattern: 6 },
  diaphragm:       { color: '#a8443d', rough: 0.38, pattern: 1 },
  bursa:           { color: '#9fd7ee', rough: 0.18, opacity: 0.55, pattern: 0 },
  artery:          { color: '#c42f29', rough: 0.22, clearcoat: 0.28, pattern: 5 },
  vein:            { color: '#3553a3', rough: 0.24, clearcoat: 0.22, pattern: 5 },
  nerve:           { color: '#efc531', rough: 0.38, pattern: 3 },
  articular_nerve: { color: '#34d08c', rough: 0.34, pattern: 3 },
  node:            { color: '#c8a3c2', rough: 0.42, pattern: 0 },
  skin:            { color: '#e9c4aa', rough: 0.60, opacity: 0.22, pattern: 0 },
};

export const ID_LOOK_HINTS: Record<string, string> = {
  liver: 'liver',
  spleen: 'spleen',
  kidney: 'kidney',
  pancreas: 'pancreas',
  gallbladder: 'gallbladder',
  bile_duct: 'gallbladder',
  urinary_bladder: 'urinary_bladder',
  stomach: 'stomach',
  brain_white_matter: 'brain_white_matter',
  corpus_callosum: 'brain_white_matter',
  cervical_spinal_cord: 'spinal_cord',
  lateral_ventricles: 'brain_csf',
  third_fourth_ventricle: 'brain_csf',
  csf_subarachnoid: 'brain_csf',
  sclera: 'sclera',
  cornea: 'cornea',
  iris: 'iris',
  lens: 'lens',
  retina: 'retina',
  anterior_chamber: 'anterior_chamber',
  eyeball: 'vitreous',
  tongue: 'tongue',
  gingiva: 'oral_mucosa',
  soft_palate: 'oral_mucosa',
  uvula: 'oral_mucosa',
  upper_teeth: 'teeth',
  lower_teeth: 'teeth',
  pericardium: 'pericardium',
  peritoneum: 'pericardium',
  diaphragm: 'diaphragm',
};

export function resolveLookKey(cat: string, structureId?: string): string {
  if (structureId) {
    const baseId = structureId.replace(/_(l|r)$/, '');
    const hint = ID_LOOK_HINTS[structureId] ?? ID_LOOK_HINTS[baseId];
    if (hint && LOOKS[hint]) return hint;
  }
  return LOOKS[cat] ? cat : 'muscle';
}

export const VISUAL_STYLE_CONFIGS: Record<VisualStyle, VisualStyleProfile> = {
  atlas: {
    id: 'atlas',
    label: 'Atlas',
    description: 'Textbook anatomical illustration (Netter/Sobotta color differentiation and crisp fascicles)',
    roughnessScale: 1.0,
    roughnessBias: 0.0,
    clearcoatScale: 1.0,
    sheenScale: 1.0,
    saturation: 1.05,
    fibreContrast: 1.0,
    translucentOpacityScale: 1.0,
    categoryOverrides: {},
  },
  dissection: {
    id: 'dissection',
    label: 'Dissection',
    description: 'Tissue-realistic non-plastic cadaveric/surgical appearance with moist serosal sheen and collagen striations',
    roughnessScale: 1.18,
    roughnessBias: 0.12,
    clearcoatScale: 0.12, // avoid plastic clearcoat look
    sheenScale: 1.35,
    saturation: 0.66,
    fibreContrast: 1.32,
    translucentOpacityScale: 0.85,
    categoryOverrides: {
      muscle:          { color: '#7a332f', rough: 0.64, clearcoat: 0.0, sheen: 0.28, sheenColor: '#caa39c' },
      bone:            { color: '#d8ccb0', rough: 0.78, clearcoat: 0.0, sheen: 0.05 },
      artery:          { color: '#8f302c', rough: 0.44, clearcoat: 0.08, sheen: 0.32, sheenColor: '#d49a94' },
      vein:            { color: '#3c4569', rough: 0.46, clearcoat: 0.06, sheen: 0.28, sheenColor: '#9ca8c9' },
      nerve:           { color: '#d6c694', rough: 0.54, clearcoat: 0.0, sheen: 0.25, sheenColor: '#f2ead0' },
      fascia:          { color: '#dce1e3', rough: 0.48, clearcoat: 0.0, sheen: 0.55, sheenColor: '#eef4f7', opacity: 0.26 },
      meninges:        { color: '#d8dee2', rough: 0.44, clearcoat: 0.0, sheen: 0.52, sheenColor: '#eef4f7', opacity: 0.28 },
      pericardium:     { color: '#dbe2e6', rough: 0.42, clearcoat: 0.0, sheen: 0.52, sheenColor: '#eef4f7', opacity: 0.28 },
      cartilage:       { color: '#bfd0d6', rough: 0.36, clearcoat: 0.12, sheen: 0.20 },
      gland:           { color: '#9c5a51', rough: 0.58, clearcoat: 0.0, sheen: 0.22 },
      fat:             { color: '#cfb26b', rough: 0.64, clearcoat: 0.02, sheen: 0.18 },
      viscus:          { color: '#6f322c', rough: 0.42, clearcoat: 0.10, sheen: 0.36, sheenColor: '#dfb4ad' },
      liver:           { color: '#612824', rough: 0.40, clearcoat: 0.12, sheen: 0.34, sheenColor: '#d8a69e' },
      spleen:          { color: '#4f2030', rough: 0.42, clearcoat: 0.10, sheen: 0.34, sheenColor: '#cfa0b0' },
      kidney:          { color: '#72332d', rough: 0.44, clearcoat: 0.08, sheen: 0.30 },
      pancreas:        { color: '#c49d64', rough: 0.56, clearcoat: 0.04, sheen: 0.24 },
      gallbladder:     { color: '#3e5e3a', rough: 0.36, clearcoat: 0.14, opacity: 0.84 },
      urinary_bladder: { color: '#ad896c', rough: 0.48, clearcoat: 0.08, opacity: 0.86 },
      stomach:         { color: '#a86960', rough: 0.44, clearcoat: 0.10, sheen: 0.34 },
      bowel:           { color: '#ad786f', rough: 0.46, clearcoat: 0.08, sheen: 0.34, sheenColor: '#e2bdb6' },
      heart:           { color: '#7c2b2c', rough: 0.48, clearcoat: 0.08, sheen: 0.30 },
      diaphragm:       { color: '#823b36', rough: 0.56, clearcoat: 0.0, sheen: 0.28 },
      brain:           { color: '#bfa199', rough: 0.56, clearcoat: 0.06, sheen: 0.22 },
      brain_white_matter: { color: '#ded5c8', rough: 0.52, clearcoat: 0.04, sheen: 0.18 },
      brain_csf:       { color: '#9bc4d4', rough: 0.28, clearcoat: 0.18, opacity: 0.38 },
      eye:             { color: '#bfd0d9', rough: 0.26, clearcoat: 0.20, opacity: 0.68 },
      fluid_viscus:    { color: '#58826b', rough: 0.32, clearcoat: 0.14, opacity: 0.72 },
      skin:            { color: '#d4b39c', rough: 0.74, clearcoat: 0.0, opacity: 0.20 },
    },
  },
  clinical: {
    id: 'clinical',
    label: 'Clinical',
    description: 'Muted low-distraction anatomical context emphasizing ultrasound scan plane and neural/vascular targets',
    roughnessScale: 1.12,
    roughnessBias: 0.14,
    clearcoatScale: 0.05,
    sheenScale: 0.45,
    saturation: 0.38,
    fibreContrast: 0.55,
    translucentOpacityScale: 0.72,
    categoryOverrides: {
      muscle:          { color: '#7d6867', rough: 0.72, clearcoat: 0.0, sheen: 0.08 },
      bone:            { color: '#cfc9bc', rough: 0.80, clearcoat: 0.0, sheen: 0.0 },
      artery:          { color: '#b55651', rough: 0.42, clearcoat: 0.10, sheen: 0.15 },
      vein:            { color: '#53689c', rough: 0.44, clearcoat: 0.08, sheen: 0.12 },
      nerve:           { color: '#dec25b', rough: 0.48, clearcoat: 0.0, sheen: 0.18 },
      fascia:          { color: '#cfd9e3', rough: 0.52, opacity: 0.15 },
      pleura:          { color: '#9ec8de', rough: 0.42, opacity: 0.24 },
      meninges:        { color: '#ccd6df', rough: 0.48, opacity: 0.18 },
      pericardium:     { color: '#d2dce4', rough: 0.46, opacity: 0.20 },
      fat:             { color: '#c4b896', rough: 0.70, clearcoat: 0.0 },
      gland:           { color: '#967774', rough: 0.64, clearcoat: 0.0 },
      viscus:          { color: '#876966', rough: 0.58, clearcoat: 0.06, sheen: 0.12 },
      liver:           { color: '#7d5f5c', rough: 0.56, clearcoat: 0.06 },
      spleen:          { color: '#755c66', rough: 0.56, clearcoat: 0.06 },
      kidney:          { color: '#886764', rough: 0.58, clearcoat: 0.05 },
      pancreas:        { color: '#b8a686', rough: 0.64, clearcoat: 0.02 },
      gallbladder:     { color: '#688a68', rough: 0.46, clearcoat: 0.12, opacity: 0.78 },
      urinary_bladder: { color: '#a69682', rough: 0.56, opacity: 0.78 },
      stomach:         { color: '#a3847f', rough: 0.58 },
      bowel:           { color: '#a88c86', rough: 0.60, clearcoat: 0.04 },
      heart:           { color: '#965c5c', rough: 0.54, clearcoat: 0.06 },
      diaphragm:       { color: '#8a6b68', rough: 0.64 },
      brain:           { color: '#b5a7a4', rough: 0.62 },
      brain_white_matter: { color: '#cfc9c0', rough: 0.58 },
      brain_csf:       { color: '#8fb4c7', rough: 0.34, opacity: 0.34 },
      eye:             { color: '#adc0cc', rough: 0.32, opacity: 0.60 },
      fluid_viscus:    { color: '#789c8a', rough: 0.40, opacity: 0.66 },
      skin:            { color: '#cbb9ac', rough: 0.78, opacity: 0.14 },
    },
  },
};

/**
 * Continuous Duff et al. (2017) / Frisvad orthonormal basis for unit fibre vector f.
 * Eliminates the discontinuous abs(f.y) < 0.85 axis-flip seam inside vertical muscles.
 */
export function frisvadDuffBasis(f: readonly [number, number, number]): [Vec3Tuple, Vec3Tuple, Vec3Tuple] {
  const len = Math.hypot(f[0], f[1], f[2]);
  const nx = len > 1e-8 ? f[0] / len : 0;
  const ny = len > 1e-8 ? f[1] / len : 1;
  const nz = len > 1e-8 ? f[2] / len : 0;
  const sign = nz >= 0 ? 1 : -1;
  const a = -1 / (sign + nz);
  const b = nx * ny * a;
  const b1: Vec3Tuple = [1 + sign * nx * nx * a, sign * b, -sign * nx];
  const b2: Vec3Tuple = [b, sign + ny * ny * a, -ny];
  return [b1, b2, [nx, ny, nz]];
}

export function resolveStyleLook(cat: string, style: VisualStyle = 'atlas', structureId?: string): StyleLook {
  const key = resolveLookKey(cat, structureId);
  const base = LOOKS[key] ?? LOOKS[cat] ?? LOOKS.muscle;
  const cfg = VISUAL_STYLE_CONFIGS[style] ?? VISUAL_STYLE_CONFIGS.atlas;
  const ov = cfg.categoryOverrides[key] ?? cfg.categoryOverrides[cat] ?? {};
  const roughBase = ov.rough ?? base.rough;
  const rough = Math.min(0.96, Math.max(0.12, ov.rough ?? (roughBase * cfg.roughnessScale + cfg.roughnessBias)));
  const baseOpacity = ov.opacity ?? base.opacity ?? 1;
  const opacity = baseOpacity >= 1 ? 1 : Math.min(0.95, Math.max(0.05, baseOpacity * cfg.translucentOpacityScale));
  return {
    color: ov.color ?? base.color,
    rough,
    clearcoat: ov.clearcoat ?? ((base.clearcoat ?? 0) * cfg.clearcoatScale),
    sheen: ov.sheen ?? ((base.sheen ?? 0) * cfg.sheenScale),
    sheenColor: ov.sheenColor ?? '#ffd9d0',
    opacity,
    saturation: cfg.saturation,
    fibreContrast: cfg.fibreContrast,
  };
}

let noise3DTex: THREE.Data3DTexture | null = null;
function getNoise3DTexture(): THREE.Data3DTexture {
  if (noise3DTex) return noise3DTex;
  const sz = 32;
  const data = new Uint8Array(sz * sz * sz);
  let s = 0x9e3779b9;
  for (let i = 0; i < data.length; i++) {
    s ^= s << 13;
    s ^= s >>> 17;
    s ^= s << 5;
    s >>>= 0;
    data[i] = (s >>> 24) & 0xff;
  }
  const tex = new THREE.Data3DTexture(data, sz, sz, sz);
  tex.format = THREE.RedFormat;
  tex.type = THREE.UnsignedByteType;
  tex.minFilter = THREE.LinearFilter;
  tex.magFilter = THREE.LinearFilter;
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.RepeatWrapping;
  tex.wrapR = THREE.RepeatWrapping;
  tex.unpackAlignment = 1;
  tex.needsUpdate = true;
  noise3DTex = tex;
  return tex;
}

const ANATOMY_NOISE_GLSL = /* glsl */ `
uniform mediump sampler3D uNoise3D;
// Continuous Duff et al. (2017) orthonormal basis (replaces discontinuous abs(f.y) < 0.85 switch)
mat3 fibreFrame(vec3 f){
  vec3 n = normalize(f + vec3(1e-7));
  float s = n.z >= 0.0 ? 1.0 : -1.0;
  float a = -1.0 / (s + n.z);
  float b = n.x * n.y * a;
  vec3 b1 = vec3(1.0 + s * n.x * n.x * a, s * b, -s * n.x);
  vec3 b2 = vec3(b, s + n.y * n.y * a, -n.y);
  return mat3(b1, b2, n);
}
float vnoise3s(vec3 p){
  vec3 i = floor(p);
  vec3 u = p - i;
  u = u * u * (3.0 - 2.0 * u);
  return texture(uNoise3D, (i + u + 0.5) * (1.0 / 32.0)).r;
}
vec3 applySaturation(vec3 rgb, float sat){
  float luma = dot(rgb, vec3(0.2126, 0.7152, 0.0722));
  return clamp(mix(vec3(luma), rgb, sat), 0.0, 1.0);
}
`;

export interface DeformUniformInput {
  uDeformOn?: number;
  uDeformOrigin?: readonly [number, number, number];
  uDeformDir?: readonly [number, number, number];
  uDeformIndent?: number;
  uDeformRadius?: number;
  uVeinCompress?: number;
  uArteryPulse?: number;
  uRespPhase?: number;
  uRespExcursionM?: number;
}

export const DEFAULT_BRANCH_EMPHASIS_MM = 0.35;
export const MIN_BRANCH_EMPHASIS_MM = 0.0;
export const MAX_BRANCH_EMPHASIS_MM = 1.5;

export function isBranchEmphasisCategory(category: string): boolean {
  return category === 'nerve' || category === 'articular_nerve' || category === 'artery' || category === 'vein';
}

let currentBranchEmphasisMm = DEFAULT_BRANCH_EMPHASIS_MM;
const trackedMaterials = new Set<THREE.MeshPhysicalMaterial>();
const branchEmphasisListeners = new Set<(mm: number) => void>();
let autoDomBound = false;
let boundBranchInput: HTMLInputElement | null = null;
let boundBranchHandler: (() => void) | null = null;
let branchDomRefCount = 0;

function clampBranchEmphasisMm(mm: number): number {
  if (!Number.isFinite(mm)) return DEFAULT_BRANCH_EMPHASIS_MM;
  return Math.min(MAX_BRANCH_EMPHASIS_MM, Math.max(MIN_BRANCH_EMPHASIS_MM, mm));
}

function syncBranchEmphasisDom(mm: number) {
  if (typeof document === 'undefined') return;
  const input = document.getElementById('ui-branch-emphasis') as HTMLInputElement | null;
  if (input && Math.abs(Number(input.value) - mm) > 1e-4) {
    input.value = mm.toFixed(2);
  }
  const out = document.getElementById('branchEmphasisOut');
  if (out) {
    out.textContent = `+${mm.toFixed(2)}mm`;
  }
}

export function getBranchEmphasisMm(): number {
  return currentBranchEmphasisMm;
}

/**
 * Set 3D-only normal extrusion emphasis (mm) selectively on nerve/artery/vein
 * 3D display materials. Strictly never modifies LabelMap or USSim ultrasound geometry.
 */
export function setBranchEmphasisMm(mm: number, structures?: readonly Structure[]): number {
  currentBranchEmphasisMm = clampBranchEmphasisMm(mm);
  for (const m of trackedMaterials) {
    const u = (m as any).userData?.uniforms;
    if (u?.uBranchEmphasisMm) {
      u.uBranchEmphasisMm.value = currentBranchEmphasisMm;
    }
  }
  if (structures) {
    for (const s of structures) {
      const u = (s.mesh.material as any)?.userData?.uniforms;
      if (u?.uBranchEmphasisMm) {
        u.uBranchEmphasisMm.value = currentBranchEmphasisMm;
      }
    }
  }
  syncBranchEmphasisDom(currentBranchEmphasisMm);
  for (const cb of branchEmphasisListeners) {
    cb(currentBranchEmphasisMm);
  }
  if (typeof window !== 'undefined' && typeof window.dispatchEvent === 'function' && typeof CustomEvent === 'function') {
    window.dispatchEvent(new CustomEvent('sonobody:branch-emphasis', { detail: { mm: currentBranchEmphasisMm } }));
  }
  return currentBranchEmphasisMm;
}

export function bindBranchEmphasisControl(onChange?: (mm: number) => void): () => void {
  if (onChange) branchEmphasisListeners.add(onChange);
  if (typeof document === 'undefined') {
    return () => {
      if (onChange) branchEmphasisListeners.delete(onChange);
    };
  }
  const input = document.getElementById('ui-branch-emphasis') as HTMLInputElement | null;
  syncBranchEmphasisDom(currentBranchEmphasisMm);
  if (input) {
    if (boundBranchInput !== input) {
      if (boundBranchInput && boundBranchHandler) {
        boundBranchInput.removeEventListener('input', boundBranchHandler);
        boundBranchInput.removeEventListener('change', boundBranchHandler);
      }
      boundBranchInput = input;
      boundBranchHandler = () => {
        if (!boundBranchInput) return;
        setBranchEmphasisMm(Number(boundBranchInput.value));
      };
      boundBranchInput.addEventListener('input', boundBranchHandler);
      boundBranchInput.addEventListener('change', boundBranchHandler);
      branchDomRefCount = 0;
    }
    branchDomRefCount++;
  }
  let released = false;
  return () => {
    if (released) return;
    released = true;
    if (onChange) branchEmphasisListeners.delete(onChange);
    if (input && input === boundBranchInput && branchDomRefCount > 0) {
      branchDomRefCount--;
      if (branchDomRefCount === 0 && boundBranchHandler) {
        boundBranchInput.removeEventListener('input', boundBranchHandler);
        boundBranchInput.removeEventListener('change', boundBranchHandler);
        boundBranchInput = null;
        boundBranchHandler = null;
      }
    }
  };
}

export class AnatomyManager {
  setBranchEmphasisMm(mm: number, structures?: readonly Structure[]): number {
    return setBranchEmphasisMm(mm, structures);
  }

  getBranchEmphasisMm(): number {
    return getBranchEmphasisMm();
  }

  bindBranchEmphasisControl(onChange?: (mm: number) => void): () => void {
    return bindBranchEmphasisControl(onChange);
  }
}

export const anatomyManager = new AnatomyManager();

if (typeof window !== 'undefined') {
  const w = window as any;
  w.__sonobodyV5 = {
    ...(w.__sonobodyV5 ?? {}),
    setBranchEmphasisMm,
    getBranchEmphasisMm,
    anatomyManager,
  };
}

export function createAnatomyMaterial(cat: string, clip: THREE.Plane[] = [], structureId?: string): THREE.MeshPhysicalMaterial {
  const lookKey = resolveLookKey(cat, structureId);
  return makeMaterial(lookKey, clip, cat);
}

function makeMaterial(
  lookKey: string,
  clip: THREE.Plane[],
  originalCategory: string = lookKey,
  respWeight = 0,
): THREE.MeshPhysicalMaterial {
  const cat = originalCategory;
  const baseLook = LOOKS[lookKey] ?? LOOKS[cat] ?? LOOKS.muscle;
  const styleLook = resolveStyleLook(lookKey, 'atlas');
  const isOpaque = styleLook.opacity >= 1;

  const mat = new THREE.MeshPhysicalMaterial({
    color: new THREE.Color(styleLook.color),
    roughness: styleLook.rough,
    metalness: 0,
    clearcoat: styleLook.clearcoat,
    clearcoatRoughness: 0.35,
    sheen: styleLook.sheen,
    sheenRoughness: 0.6,
    sheenColor: new THREE.Color(styleLook.sheenColor),
    transparent: !isOpaque,
    opacity: styleLook.opacity,
    depthWrite: isOpaque,
    side: isOpaque ? THREE.FrontSide : THREE.DoubleSide,
    clippingPlanes: clip,
    clipShadows: true,
    polygonOffset: !isOpaque,
    polygonOffsetFactor: (cat === 'fascia' || cat === 'meninges') ? -1 : -2,
    polygonOffsetUnits: (cat === 'fascia' || cat === 'meninges') ? -4 : -8,
  });

  const isBranch = isBranchEmphasisCategory(cat);
  const sharedUniforms = {
    uCap: { value: new THREE.Color(styleLook.color) },
    uNoise3D: { value: getNoise3DTexture() },
    uStyle: { value: 0 },
    uSat: { value: styleLook.saturation },
    uFibContrast: { value: styleLook.fibreContrast },
    uDeformOn: { value: 0 },
    uDeformOrigin: { value: new THREE.Vector3() },
    uDeformDir: { value: new THREE.Vector3(0, 0, -1) },
    uDeformIndent: { value: 0 },
    uDeformRadius: { value: 0.04 },
    uVeinCompress: { value: 0 },
    uArteryPulse: { value: 0 },
    uRespPhase: { value: 0 },
    uRespExcursionM: { value: 0 },
    uRespMask: { value: respWeight },
    uRigidMask: { value: cat === 'bone' ? 1 : 0 },
    uBranchEmphasisMm: { value: currentBranchEmphasisMm },
    uBranchMask: { value: isBranch ? 1 : 0 },
  };

  (mat as any).userData = {
    ...(mat as any).userData,
    isOpaque,
    category: cat,
    lookKey,
    isBranchEmphasis: isBranch,
    visualStyle: 'atlas' as VisualStyle,
    uniforms: sharedUniforms,
  };
  (mat as any).vertexColors = false;
  trackedMaterials.add(mat);
  mat.addEventListener('dispose', () => {
    trackedMaterials.delete(mat);
  });

  const pattern = baseLook.pattern;
  mat.onBeforeCompile = (sh) => {
    Object.assign(sh.uniforms, sharedUniforms);
    sh.vertexShader = sh.vertexShader
      .replace('#include <common>', `#include <common>
        attribute vec2 uv1; attribute vec4 color;
        uniform float uDeformOn, uDeformIndent, uDeformRadius, uRigidMask;
        uniform float uRespPhase, uRespExcursionM, uRespMask;
        uniform float uBranchEmphasisMm, uBranchMask;
        uniform vec3 uDeformOrigin, uDeformDir;
        varying vec3 vFibW; varying vec4 vMask; varying vec3 vPosW;`)
      .replace('#include <beginnormal_vertex>', `#include <beginnormal_vertex>
        if (uDeformOn > 0.5 && uRigidMask < 0.5 && uDeformIndent > 1e-6) {
          vec3 dAxisN = normalize(uDeformDir + vec3(1e-7));
          vec3 wpN = (modelMatrix * vec4(position, 1.0)).xyz;
          if (uRespMask > 0.0) {
            float respShiftYN = (abs(uRespExcursionM) > 1e-7)
              ? ((uRespExcursionM < 0.0 ? uRespExcursionM : -uRespExcursionM) * uRespMask)
              : (-0.014 * clamp(uRespPhase, 0.0, 1.0) * uRespMask);
            wpN.y += respShiftYN;
          }
          vec3 relN = wpN - uDeformOrigin;
          float sAlongN = dot(relN, dAxisN);
          vec3 rPerpN = relN - sAlongN * dAxisN;
          float rPN = max(uDeformRadius, 0.015);
          float lDN = max(rPN * 1.4, 7.2 * uDeformIndent);
          float q2N = dot(rPerpN, rPerpN) / (rPN * rPN) + (sAlongN * sAlongN) / (lDN * lDN);
          if (q2N < 1.0) {
            float qN = sqrt(q2N);
            float omqN = 1.0 - qN;
            float omq3N = omqN * omqN * omqN;
            // Exact analytic gradient of Wendland C2 * Gaussian kernel (no singularity at q=0)
            float dwScale = -omq3N * (20.0 + omqN * (4.0 * qN + 1.0)) * exp(-0.5 * q2N);
            vec3 gradW = dwScale * (rPerpN / (rPN * rPN) + (sAlongN / (lDN * lDN)) * dAxisN);
            vec3 c0N = modelMatrix[0].xyz;
            vec3 c1N = modelMatrix[1].xyz;
            vec3 c2N = modelMatrix[2].xyz;
            float l0N = max(length(c0N), 1e-12);
            float l1N = max(length(c1N), 1e-12);
            float l2N = max(length(c2N), 1e-12);
            vec3 u0N = c0N / l0N;
            vec3 u1N = c1N / l1N;
            vec3 u2N = c2N / l2N;
            float lMinN = min(min(l0N, l1N), l2N);
            vec3 nWorldRaw = u0N * (objectNormal.x * (lMinN / l0N))
                           + u1N * (objectNormal.y * (lMinN / l1N))
                           + u2N * (objectNormal.z * (lMinN / l2N));
            float nWorldLen = length(nWorldRaw);
            vec3 nWorld = nWorldLen > 1e-12 ? (nWorldRaw / nWorldLen) : vec3(0.0, 0.0, 1.0);
            float denomN = max(1.0 + uDeformIndent * dot(dAxisN, gradW), 0.25);
            vec3 nPertRaw = nWorld - gradW * (uDeformIndent * dot(dAxisN, nWorld) / denomN);
            float nPertLen = length(nPertRaw);
            vec3 nPert = nPertLen > 1e-12 ? (nPertRaw / nPertLen) : nWorld;
            float lMaxN = max(max(l0N, l1N), l2N);
            vec3 nObjRaw = vec3(
              dot(nPert, u0N) * (l0N / lMaxN),
              dot(nPert, u1N) * (l1N / lMaxN),
              dot(nPert, u2N) * (l2N / lMaxN)
            );
            float nObjLen = length(nObjRaw);
            if (nObjLen > 1e-12) {
              objectNormal = nObjRaw / nObjLen;
            }
          }
        }`)
      .replace('#include <begin_vertex>', `#include <begin_vertex>
        vec3 c0 = modelMatrix[0].xyz;
        vec3 c1 = modelMatrix[1].xyz;
        vec3 c2 = modelMatrix[2].xyz;
        float l0 = max(length(c0), 1e-12);
        float l1 = max(length(c1), 1e-12);
        float l2 = max(length(c2), 1e-12);
        vec3 u0 = c0 / l0;
        vec3 u1 = c1 / l1;
        vec3 u2 = c2 / l2;
        vec3 fW = u0 * uv.x + u1 * uv.y + u2 * uv1.x;
        vFibW = dot(fW, fW) > 1e-8 ? normalize(fW) : vec3(0.0, 1.0, 0.0);
        vMask = color;
        vec3 wp0 = (modelMatrix * vec4(transformed, 1.0)).xyz;
        vec3 dispW = vec3(0.0);
        if (uBranchMask > 0.5 && uBranchEmphasisMm > 1e-5) {
          if (length(objectNormal) > 1e-6) {
            float lMinB = min(min(l0, l1), l2);
            vec3 nWorldB = u0 * (objectNormal.x * (lMinB / l0))
                         + u1 * (objectNormal.y * (lMinB / l1))
                         + u2 * (objectNormal.z * (lMinB / l2));
            float nWLenB = length(nWorldB);
            if (nWLenB > 1e-8) {
              vec3 dEmp = (nWorldB / nWLenB) * (uBranchEmphasisMm * 0.001);
              dispW += dEmp;
              wp0 += dEmp;
            }
          }
        }
        if (uRespMask > 0.0) {
          float respShiftY = (abs(uRespExcursionM) > 1e-7)
            ? ((uRespExcursionM < 0.0 ? uRespExcursionM : -uRespExcursionM) * uRespMask)
            : (-0.014 * clamp(uRespPhase, 0.0, 1.0) * uRespMask);
          dispW.y += respShiftY;
          wp0.y += respShiftY;
        }
        if (uDeformOn > 0.5 && uRigidMask < 0.5 && uDeformIndent > 1e-6) {
          vec3 dAxis = normalize(uDeformDir + vec3(1e-7));
          vec3 rel = wp0 - uDeformOrigin;
          float sAlong = dot(rel, dAxis);
          vec3 rPerp = rel - sAlong * dAxis;
          float rP = max(uDeformRadius, 0.015);
          float lD = max(rP * 1.4, 7.2 * uDeformIndent);
          float q2 = dot(rPerp, rPerp) / (rP * rP) + (sAlong * sAlong) / (lD * lD);
          if (q2 < 1.0) {
            float q = sqrt(q2);
            float omq = 1.0 - q;
            float w = omq * omq * omq * omq * (4.0 * q + 1.0) * exp(-0.5 * q2);
            vec3 dInd = w * (uDeformIndent * dAxis + (0.16 * uDeformIndent / rP) * rPerp);
            dispW += dInd;
            wp0 += dInd;
          }
        }
        if (dot(dispW, dispW) > 1e-20) {
          transformed += vec3(dot(dispW, u0) / l0, dot(dispW, u1) / l1, dot(dispW, u2) / l2);
        }
        vPosW = wp0;`);
    sh.fragmentShader = sh.fragmentShader
      .replace('#include <common>', `#include <common>
        varying vec3 vFibW; varying vec4 vMask; varying vec3 vPosW;
        uniform vec3 uCap;
        uniform float uStyle, uSat, uFibContrast;
        ${ANATOMY_NOISE_GLSL}
        // streaks along precomputed fibre frame F: spacing sp (mm) across, stretched by elong along
        float fibreNoiseF(vec3 pmm, mat3 F, float sp, float elong){
          vec3 q = vec3(dot(pmm, F[0]), dot(pmm, F[1]), dot(pmm, F[2]) / elong) / sp;
          return vnoise3s(q) * 0.65 + vnoise3s(q * 2.03 + 7.1) * 0.35;
        }
        float hgt = 0.0; float aoV = 1.0;`)
      .replace('#include <color_fragment>', `#include <color_fragment>
        {
          if (!gl_FrontFacing && ${isOpaque ? 1 : 0} == 1) {
            // cut-plane cap: back faces seen through a clipped mesh render as solid section
            diffuseColor.rgb = applySaturation(uCap * 0.82, uSat);
            aoV = 1.0;
          } else {
            vec3 pmm = vPosW * 1000.0;
            float fLen = length(vFibW);
            vec3 f = fLen > 1e-5 ? (vFibW / fLen) : vec3(0.0, 1.0, 0.0);
            float pxmm = length(fwidth(pmm));
            aoV = clamp(vMask.g, 0.0, 1.0);
            float fc = max(0.15, uFibContrast);
            #if ${pattern} == 1
              float aF = 1.0 - smoothstep(0.35, 0.9, pxmm / 0.45);
              float aB = 1.0 - smoothstep(0.35, 0.9, pxmm / 2.0);
              float tw = smoothstep(0.35, 0.8, vMask.r);
              float fn = 0.5, bn = 0.5, groove = 0.0, sf = 0.5;
              if (aF > 0.01 || aB > 0.01) {
                mat3 F = fibreFrame(f);
                if (aF > 0.01) {
                  fn = fibreNoiseF(pmm, F, 0.45, 30.0);
                  if (tw > 0.01) sf = fibreNoiseF(pmm, F, 0.30, 40.0);
                }
                if (aB > 0.01) {
                  bn = fibreNoiseF(pmm + 17.0, F, 2.0, 22.0);
                  groove = (1.0 - smoothstep(0.16, 0.32, bn)) * aB;
                }
              }
              vec3 c = diffuseColor.rgb;
              c *= mix(1.0, 1.0 + fc * (0.40 * fn - 0.20), aF);
              c *= mix(1.0, 1.0 + fc * (0.20 * bn - 0.10), aB);
              c = mix(c, c * vec3(0.66, 0.6, 0.6), clamp(groove * 0.45 * fc, 0.0, 0.72));
              vec3 tc = mix(vec3(0.86, 0.84, 0.78), vec3(0.98, 0.97, 0.93), mix(0.5, sf, aF));
              diffuseColor.rgb = mix(c, tc, tw);
              hgt = mix((fn - 0.5) * 0.35 * aF + (bn - 0.5) * 0.6 * aB - groove * 0.5, (sf - 0.5) * 0.25 * aF, tw) * fc;
            #elif ${pattern} == 2
              float aF = 1.0 - smoothstep(0.35, 0.9, pxmm / 0.35);
              if (aF > 0.01) {
                float sf = fibreNoiseF(pmm, fibreFrame(f), 0.35, 25.0);
                diffuseColor.rgb *= mix(1.0, 1.0 + fc * (0.20 * sf - 0.12), aF);
                hgt = (sf - 0.5) * 0.4 * aF * fc;
              }
            #elif ${pattern} == 3
              float aF = 1.0 - smoothstep(0.35, 0.9, pxmm / 0.5);
              if (aF > 0.01) {
                float sn = fibreNoiseF(pmm, fibreFrame(f), 0.5, 15.0);
                diffuseColor.rgb *= mix(1.0, 1.0 + fc * (0.26 * sn - 0.16), aF);
                hgt = (sn - 0.5) * 0.5 * aF * fc;
              }
            #elif ${pattern} == 4
              float cart = smoothstep(0.3, 0.7, vMask.b);
              float aP = 1.0 - smoothstep(0.35, 0.9, pxmm / 1.2);
              float por = 0.5;
              if (aP > 0.01) {
                por = vnoise3s(pmm / 1.2) * 0.6 + vnoise3s(pmm / 4.0 + 3.0) * 0.4;
                hgt = (por - 0.5) * 0.2 * aP * fc;
              }
              vec3 c = diffuseColor.rgb * mix(1.0, 0.95 + 0.08 * por, aP);
              diffuseColor.rgb = mix(c, vec3(0.74, 0.86, 0.93), cart * 0.85);
            #elif ${pattern} == 5
              float aF = 1.0 - smoothstep(0.35, 0.9, pxmm / 1.2);
              if (aF > 0.01) {
                float lg = fibreNoiseF(pmm, fibreFrame(f), 1.2, 8.0);
                diffuseColor.rgb *= mix(1.0, 0.95 + 0.08 * lg, aF);
              }
            #elif ${pattern} == 6
              float aF = 1.0 - smoothstep(0.35, 0.9, pxmm / 0.8);
              if (aF > 0.01) {
                float sf = vnoise3s(pmm / 0.8);
                diffuseColor.rgb *= mix(1.0, 1.0 + fc * (0.08 * sf - 0.05), aF);
              }
            #elif ${pattern} == 7
              // Cerebral cortical gyri and sulcal micro-folding relief
              float aF = 1.0 - smoothstep(0.35, 0.9, pxmm / 2.5);
              if (aF > 0.01) {
                float warpN = vnoise3s(pmm / 18.0 + 3.7);
                float sulc = abs(vnoise3s(pmm / 9.5 + warpN * 0.65) - 0.5) * 2.0;
                float gyrus = smoothstep(0.08, 0.56, sulc);
                diffuseColor.rgb *= mix(1.0, mix(0.76, 1.04, gyrus), aF * clamp(fc, 0.4, 1.1));
                hgt = (gyrus - 0.5) * 0.85 * aF * fc;
              }
            #elif ${pattern} == 8
              // Moist glossy visceral serosa with delicate subserosal lobular relief
              float aF = 1.0 - smoothstep(0.35, 0.9, pxmm / 1.4);
              if (aF > 0.01) {
                float lob = vnoise3s(pmm / 3.2) * 0.65 + vnoise3s(pmm / 1.1 + 5.3) * 0.35;
                diffuseColor.rgb *= mix(1.0, 0.90 + 0.20 * lob, aF);
                hgt = (lob - 0.5) * 0.24 * aF * fc;
              }
            #endif
            diffuseColor.rgb = applySaturation(diffuseColor.rgb, uSat);
            diffuseColor.rgb *= mix(0.42, 1.0, aoV);
          }
        }`)
      .replace('#include <aomap_fragment>', `#include <aomap_fragment>
        reflectedLight.indirectDiffuse *= aoV;
        reflectedLight.indirectSpecular *= mix(0.3, 1.0, aoV);`)
      .replace('#include <normal_fragment_maps>', `#include <normal_fragment_maps>
        #if (${pattern} >= 1 && ${pattern} <= 4) || ${pattern} == 7 || ${pattern} == 8
        {
          vec3 dpdx = dFdx(-vViewPosition);
          vec3 dpdy = dFdy(-vViewPosition);
          float lx2 = dot(dpdx, dpdx);
          float ly2 = dot(dpdy, dpdy);
          if (lx2 > 1e-12 && ly2 > 1e-12) {
            vec3 sx = dpdx * inversesqrt(lx2);
            vec3 sy = dpdy * inversesqrt(ly2);
            vec2 dh = vec2(dFdx(hgt), dFdy(hgt)) * 0.55;
            vec3 r1 = cross(sy, normal), r2 = cross(normal, sx);
            float det = dot(sx, r1) * faceDirection;
            if (abs(det) > 1e-5) {
              vec3 grad = sign(det) * (dh.x * r1 + dh.y * r2);
              vec3 nPert = abs(det) * normal - grad;
              float nLen2 = dot(nPert, nPert);
              if (nLen2 > 1e-12) normal = nPert * inversesqrt(nLen2);
            }
          }
        }
        #endif`);
  };
  mat.customProgramCacheKey = () => `sp5-${lookKey}-${pattern}-${isBranch ? 1 : 0}`;
  return mat;
}

function resolveRenderOrder(
  id: string,
  cat: string,
  lookKey: string,
  primitiveType: string | undefined,
  baseOpacity: number,
): number {
  if (baseOpacity >= 1) return 0;
  if (cat === 'skin') return 5;
  if (
    cat === 'fascia' ||
    cat === 'meninges' ||
    cat === 'pleura' ||
    lookKey === 'pericardium' ||
    primitiveType === 'acoustic_sheet'
  ) return 4;
  if (
    id.endsWith('_lumen') ||
    cat === 'bursa' ||
    lookKey === 'brain_csf' ||
    lookKey === 'anterior_chamber' ||
    id.startsWith('renal_pelvis') ||
    (cat === 'fluid_viscus' && !id.startsWith('urinary_bladder') && !id.startsWith('gallbladder'))
  ) return 2;
  return 3;
}

export async function loadAnatomy(source: string | ArrayBuffer, structs: StructureMeta[], clip: THREE.Plane[]) {
  if (!autoDomBound && typeof document !== 'undefined') {
    autoDomBound = true;
    bindBranchEmphasisControl();
  }
  const loader = new GLTFLoader();
  loader.setMeshoptDecoder(MeshoptDecoder);
  const resolvedSource = typeof source === 'string' ? resolveModelsUrl(source) : source;
  const gltf: any = await new Promise((res, rej) => {
    if (typeof resolvedSource === 'string') loader.load(resolvedSource, res, undefined, rej);
    else loader.parse(resolvedSource, '', res, rej);
  });
  const byId = new Map(structs.map((s, i) => [s.id, { s, i }]));
  const list: Structure[] = [];
  const mats = new Map<string, THREE.MeshStandardMaterial>();
  const replacedMats = new Set<THREE.Material>();
  const keptMats = new Set<THREE.Material>();
  gltf.scene.traverse((o: THREE.Object3D) => {
    const m = o as THREE.Mesh;
    if (!m.isMesh) return;
    const id = (m.userData?.id as string) || m.name || (m.parent?.userData?.id as string);
    const hit = byId.get(id) ?? byId.get(m.parent?.name ?? '');
    if (!hit) {
      if (Array.isArray(m.material)) {
        for (const km of m.material) if (km) keptMats.add(km);
      } else if (m.material) {
        keptMats.add(m.material);
      }
      return;
    }
    if (Array.isArray(m.material)) {
      for (const rm of m.material) if (rm) replacedMats.add(rm);
    } else if (m.material) {
      replacedMats.add(m.material);
    }
    const cat = hit.s.category;
    const lookKey = resolveLookKey(cat, hit.s.id);
    const respWeight = getRespiratoryExcursionWeight(hit.s.id, cat);
    const baseMatKey = lookKey === cat ? cat : `${cat}:${lookKey}`;
    const matKey = respWeight > 0 ? `${baseMatKey}:r${Math.round(respWeight * 100)}` : baseMatKey;
    if (!mats.has(matKey)) mats.set(matKey, makeMaterial(lookKey, clip, cat, respWeight));
    const assigned = mats.get(matKey)!;
    m.material = assigned;
    keptMats.add(assigned);
    const baseOpacity = LOOKS[lookKey]?.opacity ?? LOOKS[cat]?.opacity ?? 1;
    m.castShadow = !['fascia', 'pleura', 'meninges', 'skin', 'bursa', 'nerve', 'articular_nerve', 'fluid_viscus', 'eye'].includes(cat) && baseOpacity >= 0.95;
    m.receiveShadow = baseOpacity >= 1;
    m.userData.sid = hit.s.id;
    m.userData.category = cat;
    m.userData.lookKey = lookKey;
    const mergedMeta: StructureMeta = { ...hit.s };
    const srcMeta = (m.userData && typeof m.userData === 'object') ? m.userData : {};
    const parentMeta = (m.parent?.userData && typeof m.parent.userData === 'object') ? m.parent.userData : {};
    const pick = <K extends keyof StructureMeta>(key: K) => {
      const val = mergedMeta[key] ?? (srcMeta as any)[key] ?? (parentMeta as any)[key];
      if (val !== undefined && val !== null) {
        (mergedMeta as any)[key] = val;
        m.userData[key] = val;
      }
    };
    pick('masterId');
    pick('primitiveType');
    pick('vesselKind');
    pick('sheetThicknessMm');
    pick('sheetAnisotropy');
    pick('continuityId');
    pick('layerRole');
    pick('parentOrganId');
    m.renderOrder = resolveRenderOrder(hit.s.id, cat, lookKey, mergedMeta.primitiveType, baseOpacity);
    list.push({ meta: mergedMeta, mesh: m, index: hit.i + 1 });
  });
  for (const rm of replacedMats) {
    if (!keptMats.has(rm) && typeof rm.dispose === 'function') {
      rm.dispose();
    }
  }
  return { root: gltf.scene as THREE.Group, structures: list, materials: mats };
}

export function setPodCutSide(structures: Structure[], cutOn: boolean) {
  const seen = new Set<THREE.Material>();
  for (const s of structures) {
    const m = s.mesh.material as THREE.MeshStandardMaterial;
    if (!m || seen.has(m)) continue;
    seen.add(m);
    const ud = (m as any).userData;
    if (ud?.isHighlightClone && ud?.baseMaterial) {
      const bm = ud.baseMaterial as THREE.MeshStandardMaterial;
      const bmOpaque = Boolean((bm as any).userData?.isOpaque ?? bm.opacity >= 1);
      const bmSide = (cutOn || !bmOpaque) ? THREE.DoubleSide : THREE.FrontSide;
      if (!seen.has(bm)) {
        seen.add(bm);
        if (bm.side !== bmSide) {
          bm.side = bmSide;
          bm.needsUpdate = true;
        }
      }
      if (m.side !== bmSide) {
        m.side = bmSide;
        m.needsUpdate = true;
      }
      continue;
    }
    const nextSide = (cutOn || !ud?.isOpaque) ? THREE.DoubleSide : THREE.FrontSide;
    if (m.side !== nextSide) {
      m.side = nextSide;
      m.needsUpdate = true;
    }
  }
}

export type LayerVisibilitySpec = ReadonlyArray<{
  cats: string[];
  ids?: string[];
  on: boolean;
}>;

const _highlightTintScratch = new THREE.Color();

function updateBaseMaterialStyle(
  m: THREE.MeshPhysicalMaterial,
  structure: Structure,
  style: VisualStyle,
  styleIdx: number,
  deformUniforms?: DeformUniformInput | null,
) {
  const cat = (m as any).userData?.category ?? structure.meta.category;
  const lookKey = (m as any).userData?.lookKey ?? resolveLookKey(cat, structure.meta.id);
  const look = resolveStyleLook(lookKey, style, structure.meta.id);
  m.color.set(look.color);
  m.roughness = look.rough;
  if ('clearcoat' in m) m.clearcoat = look.clearcoat;
  if ('sheen' in m) {
    m.sheen = look.sheen;
    m.sheenColor?.set(look.sheenColor);
  }
  if (!(m as any).userData?.isOpaque) {
    m.opacity = look.opacity;
  }

  const u = (m as any).userData?.uniforms;
  if (u) {
    if (u.uCap) u.uCap.value.set(look.color);
    if (u.uStyle) u.uStyle.value = styleIdx;
    if (u.uSat) u.uSat.value = look.saturation;
    if (u.uFibContrast) u.uFibContrast.value = look.fibreContrast;
    if (deformUniforms) {
      if (u.uDeformOn && deformUniforms.uDeformOn !== undefined) u.uDeformOn.value = deformUniforms.uDeformOn;
      if (u.uDeformIndent && deformUniforms.uDeformIndent !== undefined) u.uDeformIndent.value = deformUniforms.uDeformIndent;
      if (u.uDeformRadius && deformUniforms.uDeformRadius !== undefined) u.uDeformRadius.value = deformUniforms.uDeformRadius;
      if (u.uVeinCompress && deformUniforms.uVeinCompress !== undefined) u.uVeinCompress.value = deformUniforms.uVeinCompress;
      if (u.uArteryPulse && deformUniforms.uArteryPulse !== undefined) u.uArteryPulse.value = deformUniforms.uArteryPulse;
      if (u.uRespPhase && deformUniforms.uRespPhase !== undefined) u.uRespPhase.value = deformUniforms.uRespPhase;
      if (u.uRespExcursionM && deformUniforms.uRespExcursionM !== undefined) u.uRespExcursionM.value = deformUniforms.uRespExcursionM;
      if (u.uDeformOrigin && deformUniforms.uDeformOrigin) u.uDeformOrigin.value.set(...deformUniforms.uDeformOrigin);
      if (u.uDeformDir && deformUniforms.uDeformDir) u.uDeformDir.value.set(...deformUniforms.uDeformDir);
    }
  }
  (m as any).userData.visualStyle = style;
}

/**
 * Apply one of the 3 visual styles ('atlas', 'dissection', 'clinical'), optional
 * 3D-only layer visibility, cut-plane side mode, and optional deformation uniforms.
 *
 * Strictly affects 3D display materials/meshes ONLY — never modifies US LabelMap visibility.
 */
export function applyVisualStyle(
  structures: Structure[],
  style: VisualStyle,
  layers?: LayerVisibilitySpec,
  cutOn?: boolean,
  deformUniforms?: DeformUniformInput | null,
) {
  const styleIdx = style === 'atlas' ? 0 : (style === 'dissection' ? 1 : 2);
  const visCat = new Map<string, boolean>();
  const visId = new Map<string, boolean>();
  if (layers) {
    for (const l of layers) {
      for (const c of l.cats) visCat.set(c, l.on);
      for (const id of l.ids ?? []) visId.set(id, l.on);
    }
  }

  const seenMats = new Set<THREE.Material>();
  for (const s of structures) {
    if (layers) {
      s.mesh.visible = visId.get(s.meta.id) ?? visCat.get(s.meta.category) ?? true;
    }
    const m = s.mesh.material as THREE.MeshPhysicalMaterial;
    if (!m || seenMats.has(m)) continue;
    seenMats.add(m);

    const ud = (m as any).userData;
    if (ud?.isHighlightClone && ud?.baseMaterial) {
      const bm = ud.baseMaterial as THREE.MeshPhysicalMaterial;
      if (!seenMats.has(bm)) {
        seenMats.add(bm);
        updateBaseMaterialStyle(bm, s, style, styleIdx, deformUniforms);
      }
      const tintHex = typeof ud.highlightTintHex === 'string' ? ud.highlightTintHex : '#8cf4ff';
      if (m.color && bm.color) {
        m.color.copy(bm.color).lerp(_highlightTintScratch.set(tintHex), 0.38);
      }
      m.roughness = bm.roughness;
      if ('clearcoat' in m && 'clearcoat' in bm) m.clearcoat = bm.clearcoat;
      if ('sheen' in m && 'sheen' in bm) {
        m.sheen = bm.sheen;
        if (m.sheenColor && bm.sheenColor) m.sheenColor.copy(bm.sheenColor);
      }
      const baseOpacity = typeof bm.opacity === 'number' ? bm.opacity : 1;
      const nextOpacity = baseOpacity < 0.9 ? Math.max(baseOpacity, 0.88) : baseOpacity;
      const nextTransparent = baseOpacity < 0.9 ? nextOpacity < 1 : bm.transparent;
      const bmOpaque = Boolean((bm as any).userData?.isOpaque ?? baseOpacity >= 1);
      const nextSide = cutOn !== undefined
        ? ((cutOn || !bmOpaque) ? THREE.DoubleSide : THREE.FrontSide)
        : m.side;
      const changed = m.transparent !== nextTransparent || m.side !== nextSide;
      m.opacity = nextOpacity;
      m.transparent = nextTransparent;
      m.side = nextSide;
      if (changed) m.needsUpdate = true;
      ud.visualStyle = style;
      continue;
    }

    updateBaseMaterialStyle(m, s, style, styleIdx, deformUniforms);
  }

  if (cutOn !== undefined) {
    setPodCutSide(structures, cutOn);
  }
}
