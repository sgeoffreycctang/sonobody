import * as THREE from 'three';
import { encodeHalfFloatId, getRespiratoryExcursionWeight } from './anatomy/tissueProperties';

/**
 * GPU label-map slicer (per-structure nonzero-winding stencil containment).
 *
 * An orthographic camera sits on the ultrasound plane and looks along +E and -E.
 * For each closed mesh S:
 *   1. Clear depth=1.0 and stencil=128 (masked only to stencil write mask 0xff).
 *   2. Render back faces -> IncrementWrapStencilOp (back counts).
 *   3. Render front faces -> DecrementWrapStencilOp (front subtracts).
 *   4. Render color pass (DoubleSide, LessDepth, gl_FrontFacing discard, LessStencilFunc ref=128)
 *      -> fragments with (back - front > 0) write the closest back face's zDist, tendon, and fibre!
 * Works identically on Right side and X-mirrored Left side (Three.js flips gl.frontFace to CW
 * automatically when determinantAffine() < 0) and tolerates multi-component / overlapping meshes.
 *
 * LabelMap visibility (`setVisibility`) is strictly independent of 3D mesh display visibility (`src.visible`).
 */
export interface PlaneFrame {
  origin: THREE.Vector3;   // probe face centre (m)
  lat: THREE.Vector3;      // lateral axis along transducer footprint
  depth: THREE.Vector3;    // beam axis into tissue
  elev: THREE.Vector3;     // plane normal = lat x depth
  uMin: number; uMax: number; vMin: number; vMax: number; // plane extents (m)
}

export interface LabelMapDeformationUniforms {
  uDeformOn?: number;
  uDeformOrigin?: readonly [number, number, number];
  uDeformDir?: readonly [number, number, number];
  uDeformIndent?: number;
  uDeformRadius?: number;
  uVeinCompress?: number;
  uArteryPulse?: number;
  uRespPhase?: number;
  uRespExcursionM?: number;
  uRespY?: number;
}

const DEFORM_GLSL = /* glsl */ `
uniform float uDeformOn, uDeformIndent, uDeformRadius, uRigidMask;
uniform float uRespExcursionM, uRespY, uRespMask;
uniform vec3 uDeformOrigin, uDeformDir;
vec3 applyDeformW(vec3 wp){
  float respShiftY = (abs(uRespY) > 1e-7) ? uRespY : (-abs(uRespExcursionM) * uRespMask);
  wp.y += respShiftY;
  if (uDeformOn < 0.5 || uRigidMask > 0.5 || uDeformIndent <= 1e-6) return wp;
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
`;

const VS = /* glsl */ `
precision highp float;
invariant gl_Position;
uniform mat4 modelMatrix; uniform mat4 viewMatrix; uniform mat4 projectionMatrix;
in vec3 position; in vec2 uv; in vec2 uv1; in vec4 color;
out vec3 vFib; out float vTen;
${DEFORM_GLSL}
void main(){
  vec4 wp = modelMatrix * vec4(position, 1.0);
  wp.xyz = applyDeformW(wp.xyz);
  vec3 c0 = modelMatrix[0].xyz, c1 = modelMatrix[1].xyz, c2 = modelMatrix[2].xyz;
  vec3 u0 = c0 / max(length(c0), 1e-12), u1 = c1 / max(length(c1), 1e-12), u2 = c2 / max(length(c2), 1e-12);
  vFib = u0 * uv.x + u1 * uv.y + u2 * uv1.x;
  vTen = color.r;
  gl_Position = projectionMatrix * (viewMatrix * wp);
}`;

const VS_STENCIL = /* glsl */ `
precision highp float;
invariant gl_Position;
uniform mat4 modelMatrix; uniform mat4 viewMatrix; uniform mat4 projectionMatrix;
in vec3 position;
${DEFORM_GLSL}
void main(){
  vec4 wp = modelMatrix * vec4(position, 1.0);
  wp.xyz = applyDeformW(wp.xyz);
  gl_Position = projectionMatrix * (viewMatrix * wp);
}`;

const FS_STENCIL = /* glsl */ `
precision highp float;
void main(){}`;

const FS = /* glsl */ `
precision highp float;
uniform float uId, uRank;
in vec3 vFib; in float vTen;
layout(location = 0) out vec4 o0;
layout(location = 1) out vec4 o1;
void main(){
  float zDist = gl_FragCoord.z * 1.20;  // distance (m) from ultrasound slice plane along +-E
  o0 = vec4(uId, 1.0 + zDist * 16.0, vTen, uRank);
  float l = length(vFib);
  o1 = vec4(l > 1e-5 ? vFib / l : vec3(0.0, 1.0, 0.0), 1.0);
}`;

const FS_SINGLE = /* glsl */ `
precision highp float;
uniform float uId, uRank;
in vec3 vFib; in float vTen;
layout(location = 0) out vec4 o0;
void main(){
  float zDist = gl_FragCoord.z * 1.20;
  o0 = vec4(uId, 1.0 + zDist * 16.0, vTen, uRank);
}`;

const VS_SHEET = /* glsl */ `
precision highp float;
invariant gl_Position;
uniform mat4 modelMatrix; uniform mat4 viewMatrix; uniform mat4 projectionMatrix;
in vec3 position; in vec3 normal;
out vec3 vNormalW;
${DEFORM_GLSL}
void main(){
  vec4 wp = modelMatrix * vec4(position, 1.0);
  wp.xyz = applyDeformW(wp.xyz);
  vec3 c0 = modelMatrix[0].xyz, c1 = modelMatrix[1].xyz, c2 = modelMatrix[2].xyz;
  vec3 u0 = c0 / max(length(c0), 1e-12), u1 = c1 / max(length(c1), 1e-12), u2 = c2 / max(length(c2), 1e-12);
  vec3 nw = u0 * normal.x + u1 * normal.y + u2 * normal.z;
  vNormalW = dot(nw, nw) > 1e-12 ? normalize(nw) : vec3(0.0, 0.0, 1.0);
  gl_Position = projectionMatrix * (viewMatrix * wp);
}`;

const FS_SHEET = /* glsl */ `
precision highp float;
uniform float uId, uThicknessMm, uAnisotropy;
in vec3 vNormalW;
layout(location = 0) out vec4 o0; // encodedId, zDistM, thicknessMm, anisotropy
layout(location = 1) out vec4 o1; // worldNormalXYZ, hitFlag(1.0)
void main(){
  float zDistM = gl_FragCoord.z * 0.010;
  o0 = vec4(uId, zDistM, uThicknessMm, uAnisotropy);
  vec3 n = dot(vNormalW, vNormalW) > 1e-12 ? normalize(vNormalW) : vec3(0.0, 0.0, 1.0);
  o1 = vec4(gl_FrontFacing ? n : -n, 1.0);
}`;

export interface SheetEntry {
  mesh: THREE.Mesh;
  id: number;
  thicknessMm?: number;
  anisotropy?: number;
}

export interface SheetCrossingResult {
  crossed: boolean;
  sheetId: number;
  dPerpMm: number;
  thicknessMm: number;
  anisotropy: number;
  sheetNormalW: [number, number, number];
  sheetNormal2D: [number, number];
  grazing: boolean;
  elevEnv?: number;
  isInternalAponeurosis?: boolean;
}

/**
 * Pure reference evaluator matching `SCATTER_FS` sheet-crossing math for unit testing.
 */
export function evalSheetCrossing(
  a0: readonly [number, number, number, number],
  a1: readonly [number, number, number, number],
  b0: readonly [number, number, number, number],
  b1: readonly [number, number, number, number],
  lat: readonly [number, number, number],
  depth: readonly [number, number, number],
  elev: readonly [number, number, number],
  grazingMaxM = 0.00045,
): SheetCrossingResult {
  const hitA = a1[3] > 0.5 && Math.abs(a0[0]) > 0.5;
  const hitB = b1[3] > 0.5 && Math.abs(b0[0]) > 0.5;
  const sameHit = hitA && hitB && Math.abs(a0[0] - b0[0]) < 0.5;
  const zA = hitA ? Math.max(0, a0[1]) : Infinity;
  const zB = hitB ? Math.max(0, b0[1]) : Infinity;
  const minZ = Math.min(zA, zB);
  const nearPlane = minZ <= grazingMaxM;
  const straddlePlane = sameHit && (zA + zB) <= 0.00095 && minZ <= 0.00055;
  if (!(nearPlane || straddlePlane)) {
    return {
      crossed: false,
      sheetId: 0,
      dPerpMm: Infinity,
      thicknessMm: 0.22,
      anisotropy: 0.80,
      sheetNormalW: [0, 0, 1],
      sheetNormal2D: [0, 1],
      grazing: false,
      elevEnv: 0,
      isInternalAponeurosis: false,
    };
  }
  const pickA = hitA && (!hitB || zA <= zB);
  const s0 = pickA ? a0 : b0;
  const s1 = pickA ? a1 : b1;
  const zHit = pickA ? zA : zB;
  const nLen = Math.hypot(s1[0], s1[1], s1[2]) || 1;
  const nx = s1[0] / nLen, ny = s1[1] / nLen, nz = s1[2] / nLen;
  const nE = Math.abs(nx * elev[0] + ny * elev[1] + nz * elev[2]);
  const rawU = nx * lat[0] + ny * lat[1] + nz * lat[2];
  const rawV = nx * depth[0] + ny * depth[1] + nz * depth[2];
  const n2Len = Math.hypot(rawU, rawV);
  const dPerpM = n2Len >= 0.35 ? zHit * (nE / n2Len) : zHit * nE;
  const elevSigmaMm = n2Len >= 0.35 ? 0.28 : 0.22;
  const elevEnv = Math.exp(-0.5 * ((zHit * 1000) / elevSigmaMm) ** 2);
  const sheetNormal2D: [number, number] = n2Len > 1e-5 ? [rawU / n2Len, rawV / n2Len] : [0, 1];
  const rawId = s0[0];
  const decodedId = rawId < -0.25 ? Math.round(2048 - rawId) : Math.max(0, Math.round(rawId));
  const thickMm = Math.abs(s0[2]) > 0 ? Math.abs(s0[2]) : 0.22;
  return {
    crossed: true,
    sheetId: decodedId,
    dPerpMm: dPerpM * 1000,
    thicknessMm: thickMm,
    anisotropy: s0[3] >= 0 ? s0[3] : 0.80,
    sheetNormalW: [nx, ny, nz],
    sheetNormal2D,
    grazing: !sameHit && nearPlane,
    elevEnv,
    isInternalAponeurosis: s0[2] < 0,
  };
}

type Entry = { mesh: THREE.Mesh; index: number; rank?: number };
type LabelItem = {
  stencilBack: THREE.Mesh;
  stencilFront: THREE.Mesh;
  color: THREE.Mesh;
  src: THREE.Mesh;
  sid: string;
  category: string;
  index: number;
  rank: number;
  rigidMask: number;
  respWeight: number;
  wCenter: THREE.Vector3;
  wHalf: THREE.Vector3;
};
type SheetItem = {
  mesh: THREE.Mesh;
  src: THREE.Mesh;
  sid: string;
  category: string;
  id: number;
  thicknessMm: number;
  anisotropy: number;
  rigidMask: number;
  respWeight: number;
  wCenter: THREE.Vector3;
  wHalf: THREE.Vector3;
};

export class LabelMap {
  readonly size: number;
  readonly singleAttachment: boolean;
  readonly rtA: THREE.WebGLRenderTarget;
  readonly rtB: THREE.WebGLRenderTarget;
  rtSheetA: THREE.WebGLRenderTarget | null = null;
  rtSheetB: THREE.WebGLRenderTarget | null = null;
  private singleScene = new THREE.Scene();
  private cam = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1.20);
  private sheetCam = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 0.010);
  private items: LabelItem[] = [];
  private sheetItems: SheetItem[] = [];
  private registeredMeshes = new Set<THREE.Mesh>();
  private excludedSids = new Set<string>();
  private respExcursionM = 0;
  private respY = 0;
  frame: PlaneFrame | null = null;

  private deformUniforms = {
    uDeformOn: { value: 0 },
    uDeformOrigin: { value: new THREE.Vector3() },
    uDeformDir: { value: new THREE.Vector3(0, 0, -1) },
    uDeformIndent: { value: 0 },
    uDeformRadius: { value: 0.04 },
    uArteryPulse: { value: 0 },
    uRigidMask: { value: 0 },
    uRespExcursionM: { value: 0 },
    uRespY: { value: 0 },
    uRespMask: { value: 0 },
  };

  constructor(entries: Entry[], size = 512, singleAttachment = false) {
    this.size = size;
    this.singleAttachment = singleAttachment;
    const opts = {
      count: singleAttachment ? 1 : 2,
      type: THREE.HalfFloatType,
      format: THREE.RGBAFormat,
      minFilter: THREE.NearestFilter,
      magFilter: THREE.NearestFilter,
      depthBuffer: true,
      stencilBuffer: true,
    } as const;
    this.rtA = new THREE.WebGLRenderTarget(size, size, opts);
    this.rtB = new THREE.WebGLRenderTarget(size, size, opts);
    this.singleScene.matrixWorldAutoUpdate = false;
    this.cam.matrixAutoUpdate = false;
    this.cam.matrixWorldAutoUpdate = false;
    this.sheetCam.matrixAutoUpdate = false;
    this.sheetCam.matrixWorldAutoUpdate = false;
    this.setEntries(entries);
  }

  private stencilBackMat: THREE.RawShaderMaterial | null = null;
  private stencilFrontMat: THREE.RawShaderMaterial | null = null;
  private colorMat: THREE.RawShaderMaterial | null = null;
  private sheetMat: THREE.RawShaderMaterial | null = null;

  setDeformationUniforms(u: LabelMapDeformationUniforms | null) {
    if (!u) {
      this.deformUniforms.uDeformOn.value = 0;
      this.deformUniforms.uDeformIndent.value = 0;
      this.deformUniforms.uArteryPulse.value = 0;
      return;
    }
    if (u.uDeformOn !== undefined) this.deformUniforms.uDeformOn.value = u.uDeformOn;
    if (u.uDeformIndent !== undefined) this.deformUniforms.uDeformIndent.value = u.uDeformIndent;
    if (u.uDeformRadius !== undefined) this.deformUniforms.uDeformRadius.value = u.uDeformRadius;
    if (u.uArteryPulse !== undefined) this.deformUniforms.uArteryPulse.value = u.uArteryPulse;
    if (u.uDeformOrigin) this.deformUniforms.uDeformOrigin.value.set(...u.uDeformOrigin);
    if (u.uDeformDir) this.deformUniforms.uDeformDir.value.set(...u.uDeformDir);
    if (u.uRespExcursionM !== undefined) this.setRespiratoryExcursionM(u.uRespExcursionM);
    if (u.uRespY !== undefined) {
      this.respY = Number.isFinite(u.uRespY) ? u.uRespY : 0;
      this.deformUniforms.uRespY.value = this.respY;
    }
  }

  /**
   * Set respiratory excursion in metres (0 = end-expiration; positive magnitude translates
   * respiratory-mobile organs downward along -Y, negative signed value applies directly).
   */
  setRespiratoryExcursionM(excursionM: number) {
    const val = Number.isFinite(excursionM) ? excursionM : 0;
    this.respExcursionM = val;
    this.deformUniforms.uRespExcursionM.value = val;
  }

  getRespiratoryExcursionM(): number {
    return this.respExcursionM;
  }

  /**
   * Exclude specific structure IDs (e.g., calvarium bones for reverse-ultrasound / bone-window mode)
   * without mutating normal atlas visibility toggles or `setVisibility()` state.
   */
  setExcludedSids(sids: Iterable<string>) {
    this.excludedSids.clear();
    for (const sid of sids) {
      if (sid) this.excludedSids.add(sid);
    }
  }

  getExcludedSids(): string[] {
    return Array.from(this.excludedSids);
  }

  private resolveItemMeta(it: LabelItem) {
    if (!it.sid) {
      const sid = (it.src.userData?.sid as string) || it.src.name || '';
      const cat = (it.src.userData?.category as string) || '';
      if (sid || cat) {
        it.sid = sid;
        it.category = cat;
        it.rigidMask = cat === 'bone' ? 1 : 0;
        it.respWeight = getRespiratoryExcursionWeight(sid, cat);
      }
    }
  }

  private computeItemRespY(it: LabelItem): number {
    this.resolveItemMeta(it);
    if (it.respWeight <= 0) return 0;
    if (this.respY !== 0) return this.respY * it.respWeight;
    if (this.respExcursionM === 0) return 0;
    const signed = this.respExcursionM < 0 ? this.respExcursionM : -this.respExcursionM;
    return signed * it.respWeight;
  }

  private rebuildRegisteredMeshes() {
    this.registeredMeshes.clear();
    for (const it of this.items) this.registeredMeshes.add(it.src);
    for (const st of this.sheetItems) this.registeredMeshes.add(st.src);
  }

  getEntryCount(): number {
    return this.items.length;
  }

  isMeshEnabled(mesh: THREE.Mesh): boolean {
    const sid = (mesh.userData?.sid as string) || mesh.name || '';
    if (sid && this.excludedSids.has(sid)) return false;
    if (!this.filterActive) {
      return this.registeredMeshes.has(mesh);
    }
    return this.enabled.has(mesh);
  }

  setEntries(entries: Entry[]) {
    this.singleScene.children.length = 0;
    this.items = [];
    this.enabled.clear();
    this.filterActive = false;
    if (!this.stencilBackMat) {
      this.stencilBackMat = new THREE.RawShaderMaterial({
        glslVersion: THREE.GLSL3, vertexShader: VS_STENCIL, fragmentShader: FS_STENCIL,
        uniforms: { ...this.deformUniforms },
        side: THREE.BackSide, colorWrite: false, depthTest: false, depthWrite: false,
        stencilWrite: true, stencilWriteMask: 0xff,
        stencilFunc: THREE.AlwaysStencilFunc, stencilRef: 0, stencilFuncMask: 0xff,
        stencilFail: THREE.KeepStencilOp, stencilZFail: THREE.KeepStencilOp, stencilZPass: THREE.IncrementWrapStencilOp,
      });
    }
    if (!this.stencilFrontMat) {
      this.stencilFrontMat = new THREE.RawShaderMaterial({
        glslVersion: THREE.GLSL3, vertexShader: VS_STENCIL, fragmentShader: FS_STENCIL,
        uniforms: { ...this.deformUniforms },
        side: THREE.FrontSide, colorWrite: false, depthTest: false, depthWrite: false,
        stencilWrite: true, stencilWriteMask: 0xff,
        stencilFunc: THREE.AlwaysStencilFunc, stencilRef: 0, stencilFuncMask: 0xff,
        stencilFail: THREE.KeepStencilOp, stencilZFail: THREE.KeepStencilOp, stencilZPass: THREE.DecrementWrapStencilOp,
      });
    }
    if (!this.colorMat) {
      const fsColor = this.singleAttachment ? FS_SINGLE : FS;
      this.colorMat = new THREE.RawShaderMaterial({
        glslVersion: THREE.GLSL3, vertexShader: VS, fragmentShader: fsColor,
        uniforms: { uId: { value: 0 }, uRank: { value: 0 }, ...this.deformUniforms },
        side: THREE.BackSide, depthTest: true, depthWrite: true, depthFunc: THREE.LessDepth,
        stencilWrite: true, stencilWriteMask: 0x00,
        stencilFunc: THREE.LessStencilFunc, stencilRef: 128, stencilFuncMask: 0xff,
        stencilFail: THREE.KeepStencilOp, stencilZFail: THREE.KeepStencilOp, stencilZPass: THREE.KeepStencilOp,
      });
    }
    const sorted = [...entries].sort((a, b) => (a.rank ?? 0) - (b.rank ?? 0));
    for (const { mesh, index, rank } of sorted) {
      const mk = (mat: THREE.Material) => {
        const m = new THREE.Mesh(mesh.geometry, mat);
        m.matrixAutoUpdate = false; m.matrixWorldAutoUpdate = false;
        m.frustumCulled = false; m.visible = true;
        return m;
      };
      if (!mesh.geometry.boundingSphere) mesh.geometry.computeBoundingSphere();
      if (!mesh.geometry.boundingBox) mesh.geometry.computeBoundingBox();
      const sid = (mesh.userData?.sid as string) || mesh.name || '';
      const category = (mesh.userData?.category as string) || '';
      this.items.push({
        stencilBack: mk(this.stencilBackMat),
        stencilFront: mk(this.stencilFrontMat),
        color: mk(this.colorMat),
        src: mesh,
        sid,
        category,
        index,
        rank: rank ?? 0,
        rigidMask: category === 'bone' ? 1 : 0,
        respWeight: getRespiratoryExcursionWeight(sid, category),
        wCenter: new THREE.Vector3(),
        wHalf: new THREE.Vector3(),
      });
    }
    this.rebuildRegisteredMeshes();
  }

  setSheetEntries(entries: SheetEntry[]) {
    this.sheetItems = [];
    if (entries.length === 0) {
      this.rebuildRegisteredMeshes();
      return;
    }
    if (!this.singleAttachment && (!this.rtSheetA || !this.rtSheetB)) {
      const sheetOpts = {
        count: 2,
        type: THREE.HalfFloatType,
        format: THREE.RGBAFormat,
        minFilter: THREE.NearestFilter,
        magFilter: THREE.NearestFilter,
        depthBuffer: true,
        stencilBuffer: false,
      } as const;
      this.rtSheetA = new THREE.WebGLRenderTarget(this.size, this.size, sheetOpts);
      this.rtSheetB = new THREE.WebGLRenderTarget(this.size, this.size, sheetOpts);
    }
    if (!this.sheetMat) {
      this.sheetMat = new THREE.RawShaderMaterial({
        glslVersion: THREE.GLSL3,
        vertexShader: VS_SHEET,
        fragmentShader: FS_SHEET,
        uniforms: {
          uId: { value: 0 },
          uThicknessMm: { value: 0.25 },
          uAnisotropy: { value: 0.80 },
          ...this.deformUniforms,
        },
        side: THREE.DoubleSide,
        depthTest: true,
        depthWrite: true,
        depthFunc: THREE.LessDepth,
        stencilWrite: false,
      });
    }
    for (const { mesh, id, thicknessMm, anisotropy } of entries) {
      if (!mesh.geometry.getAttribute('normal')) mesh.geometry.computeVertexNormals();
      if (!mesh.geometry.boundingSphere) mesh.geometry.computeBoundingSphere();
      if (!mesh.geometry.boundingBox) mesh.geometry.computeBoundingBox();
      const m = new THREE.Mesh(mesh.geometry, this.sheetMat);
      m.matrixAutoUpdate = false;
      m.matrixWorldAutoUpdate = false;
      m.frustumCulled = false;
      m.visible = true;
      const sid = (mesh.userData?.sid as string) || mesh.name || '';
      const category = (mesh.userData?.category as string) || '';
      const isInternalAponeurosis =
        sid.includes('_central_aponeurosis') ||
        sid.includes('_intramuscular_aponeurosis') ||
        sid.startsWith('supraspinatus_aponeurosis') ||
        sid.startsWith('infraspinatus_aponeurosis') ||
        sid.startsWith('subscapularis_aponeurosis');
      const absThick = (typeof thicknessMm === 'number' && Number.isFinite(thicknessMm)) ? Math.abs(thicknessMm) : 0.25;
      const signedThicknessMm = isInternalAponeurosis ? -absThick : absThick;
      this.sheetItems.push({
        mesh: m,
        src: mesh,
        sid,
        category,
        id,
        thicknessMm: signedThicknessMm,
        anisotropy: (typeof anisotropy === 'number' && Number.isFinite(anisotropy)) ? anisotropy : 0.80,
        rigidMask: category === 'bone' ? 1 : 0,
        respWeight: getRespiratoryExcursionWeight(sid, category),
        wCenter: new THREE.Vector3(),
        wHalf: new THREE.Vector3(),
      });
    }
    this.rebuildRegisteredMeshes();
  }

  hasActiveSheets(): boolean {
    return this.sheetItems.length > 0;
  }

  getSheetEntryCount(): number {
    return this.sheetItems.length;
  }

  /** Keep label meshes & cached world AABBs in sync with display mesh transforms (call after scene update). */
  syncTransforms() {
    for (const it of this.items) {
      this.resolveItemMeta(it);
      it.stencilBack.matrixWorld.copy(it.src.matrixWorld);
      it.stencilFront.matrixWorld.copy(it.src.matrixWorld);
      it.color.matrixWorld.copy(it.src.matrixWorld);
      this._boxW.copy(it.src.geometry.boundingBox!).applyMatrix4(it.src.matrixWorld);
      this._boxW.getCenter(it.wCenter);
      this._boxW.getSize(it.wHalf).multiplyScalar(0.5);
    }
    for (const st of this.sheetItems) {
      if (!st.sid) {
        st.sid = (st.src.userData?.sid as string) || st.src.name || '';
        st.category = (st.src.userData?.category as string) || '';
        st.rigidMask = st.category === 'bone' ? 1 : 0;
        st.respWeight = getRespiratoryExcursionWeight(st.sid, st.category);
      }
      st.mesh.matrixWorld.copy(st.src.matrixWorld);
      this._boxW.copy(st.src.geometry.boundingBox!).applyMatrix4(st.src.matrixWorld);
      this._boxW.getCenter(st.wCenter);
      this._boxW.getSize(st.wHalf).multiplyScalar(0.5);
    }
  }

  private enabled = new Set<THREE.Mesh>();
  private filterActive = false;
  setVisibility(fn: (src: THREE.Mesh) => boolean) {
    this.filterActive = true;
    this.enabled.clear();
    for (const it of this.items) if (fn(it.src)) this.enabled.add(it.src);
    for (const st of this.sheetItems) if (fn(st.src)) this.enabled.add(st.src);
  }

  private _boxW = new THREE.Box3();
  private _c = new THREE.Vector3();
  private _prevClear = new THREE.Color();
  private _prevViewport = new THREE.Vector4();
  private _prevScissor = new THREE.Vector4();
  private _cx = new THREE.Vector3();
  private _cy = new THREE.Vector3();
  private _cz = new THREE.Vector3();
  private _pass0Items: LabelItem[] = [];
  private _pass1Items: LabelItem[] = [];
  private _p0Bounds: number[] = [];
  private _p1Bounds: number[] = [];
  private _sheetPass0: SheetItem[] = [];
  private _sheetPass1: SheetItem[] = [];

  render(renderer: THREE.WebGLRenderer, f: PlaneFrame, renderSheets = true) {
    this.frame = f;
    const prevRT = renderer.getRenderTarget();
    const prevClear = renderer.getClearColor(this._prevClear);
    const prevAlpha = renderer.getClearAlpha();
    const prevAuto = renderer.autoClear;
    const prevScissorTest = renderer.getScissorTest();
    const prevViewport = renderer.getViewport(this._prevViewport);
    const prevScissor = renderer.getScissor(this._prevScissor);
    const colorState = renderer.state.buffers.color;
    const depthState = renderer.state.buffers.depth;
    const stencilState = renderer.state.buffers.stencil;
    try {
      renderer.autoClear = false;
      renderer.setScissorTest(false);
      renderer.setClearColor(0x000000, 0);
      const useAll = !this.filterActive;
      const deformPad =
        (this.deformUniforms.uDeformOn.value > 0.5 ? Math.abs(this.deformUniforms.uDeformIndent.value) * 1.35 + 0.004 : 0.002)
        + (Math.abs(this.deformUniforms.uArteryPulse.value) > 1e-4 ? 0.002 : 0);

      // Lossless +-8 mm plane-slab + oriented slice-box culling eliminates off-plane draw calls
      const p0 = this._pass0Items;
      const p1 = this._pass1Items;
      const b0 = this._p0Bounds;
      const b1 = this._p1Bounds;
      p0.length = 0;
      p1.length = 0;
      b0.length = 0;
      b1.length = 0;
      const fx = Math.abs(f.lat.x), fy = Math.abs(f.lat.y), fz = Math.abs(f.lat.z);
      const dx = Math.abs(f.depth.x), dy = Math.abs(f.depth.y), dz = Math.abs(f.depth.z);
      const ex = Math.abs(f.elev.x), ey = Math.abs(f.elev.y), ez = Math.abs(f.elev.z);
      const c = this._c;

      for (const it of this.items) {
        if (!useAll && !this.enabled.has(it.src)) continue;
        this.resolveItemMeta(it);
        if (this.excludedSids.size > 0 && it.sid && this.excludedSids.has(it.sid)) continue;
        const itemRespY = this.computeItemRespY(it);
        c.copy(it.wCenter);
        c.y += itemRespY;
        c.sub(f.origin);
        const he = it.wHalf;
        const uC = c.dot(f.lat), uR = fx * he.x + fy * he.y + fz * he.z + deformPad;
        const uLo = uC - uR, uHi = uC + uR;
        if (uHi < f.uMin - 0.002 || uLo > f.uMax + 0.002) continue;
        const vC = c.dot(f.depth), vR = dx * he.x + dy * he.y + dz * he.z + deformPad;
        const vLo = vC - vR, vHi = vC + vR;
        if (vHi < f.vMin - 0.002 || vLo > f.vMax + 0.002) continue;
        const eC = c.dot(f.elev), eR = ex * he.x + ey * he.y + ez * he.z + deformPad;
        if (eC - eR > 0.008 || eC + eR < -0.008) continue;
        if (eC + eR >= -0.001) {
          p0.push(it);
          b0.push(uLo, uHi, vLo, vHi);
        }
        if (eC - eR <= 0.001) {
          p1.push(it);
          b1.push(uLo, uHi, vLo, vHi);
        }
      }

      const colorUniforms = this.colorMat!.uniforms;
      const uSpan = Math.max(f.uMax - f.uMin, 1e-6);
      const vSpan = Math.max(f.vMax - f.vMin, 1e-6);
      for (const pass of [0, 1]) {
        // pass 0 looks along +E (camera axes x=-L, y=D, z=-E); pass 1 looks along -E (x=L, y=D, z=E)
        const sx = pass === 0 ? -1 : 1;
        const cx = this._cx.copy(f.lat).multiplyScalar(sx);
        const cy = this._cy.copy(f.depth);
        const cz = this._cz.crossVectors(cx, cy);
        this.cam.matrixWorld.makeBasis(cx, cy, cz).setPosition(f.origin);
        this.cam.matrixWorldInverse.copy(this.cam.matrixWorld).invert();
        if (pass === 0) { this.cam.left = -f.uMax; this.cam.right = -f.uMin; }
        else { this.cam.left = f.uMin; this.cam.right = f.uMax; }
        this.cam.bottom = f.vMin; this.cam.top = f.vMax;
        this.cam.near = 0.0; this.cam.far = 1.20;
        this.cam.updateProjectionMatrix();
        renderer.setRenderTarget(pass === 0 ? this.rtA : this.rtB);
        renderer.setScissorTest(false);
        colorState.setMask(true);
        depthState.setMask(true);
        stencilState.setMask(0xff);
        stencilState.setClear(128);
        renderer.clear(true, true, true);
        const activeList = pass === 0 ? p0 : p1;
        const activeBounds = pass === 0 ? b0 : b1;
        if (activeList.length > 0) {
          renderer.setScissorTest(true);
          for (let i = 0; i < activeList.length; i++) {
            const bi = i * 4;
            const uLo = activeBounds[bi];
            const uHi = activeBounds[bi + 1];
            const vLo = activeBounds[bi + 2];
            const vHi = activeBounds[bi + 3];
            const nx0 = pass === 0 ? (f.uMax - uHi) / uSpan : (uLo - f.uMin) / uSpan;
            const nx1 = pass === 0 ? (f.uMax - uLo) / uSpan : (uHi - f.uMin) / uSpan;
            const ny0 = (vLo - f.vMin) / vSpan;
            const ny1 = (vHi - f.vMin) / vSpan;
            const sx0 = Math.max(0, Math.floor(nx0 * this.size) - 4);
            const sx1 = Math.min(this.size, Math.ceil(nx1 * this.size) + 4);
            const sy0 = Math.max(0, Math.floor(ny0 * this.size) - 4);
            const sy1 = Math.min(this.size, Math.ceil(ny1 * this.size) + 4);
            const sw = sx1 - sx0;
            const sh = sy1 - sy0;
            if (sw <= 0 || sh <= 0) continue;
            const it = activeList[i];
            renderer.setScissor(sx0, sy0, sw, sh);
            depthState.setMask(true);
            stencilState.setMask(0xff);
            stencilState.setClear(128);
            renderer.clear(false, true, true); // clears depth=1 and stencil=128 (color kept!)
            this.deformUniforms.uRigidMask.value = it.rigidMask;
            this.deformUniforms.uRespMask.value = it.respWeight;
            this.deformUniforms.uRespY.value = this.computeItemRespY(it);
            this.singleScene.children.length = 1;
            this.singleScene.children[0] = it.stencilBack;
            renderer.render(this.singleScene, this.cam);
            this.singleScene.children[0] = it.stencilFront;
            renderer.render(this.singleScene, this.cam);
            colorUniforms.uId.value = encodeHalfFloatId(it.index);
            colorUniforms.uRank.value = it.rank;
            this.singleScene.children[0] = it.color;
            renderer.render(this.singleScene, this.cam);
          }
          renderer.setScissorTest(false);
        }
      }

      // Dedicated ACOUSTIC_SHEET surface-crossing pass (skipped on elevation slices & when empty)
      if (renderSheets && this.sheetItems.length > 0 && this.sheetMat && this.rtSheetA && this.rtSheetB) {
        const sp0 = this._sheetPass0;
        const sp1 = this._sheetPass1;
        sp0.length = 0;
        sp1.length = 0;
        const sheetSlab = 0.002 + deformPad;
        for (const st of this.sheetItems) {
          if (!useAll && !this.enabled.has(st.src)) continue;
          if (this.excludedSids.size > 0 && st.sid && this.excludedSids.has(st.sid)) continue;
          const respY = st.respWeight <= 0
            ? 0
            : (this.respY !== 0 ? this.respY * st.respWeight : (this.respExcursionM < 0 ? this.respExcursionM : -this.respExcursionM) * st.respWeight);
          c.copy(st.wCenter);
          c.y += respY;
          c.sub(f.origin);
          const he = st.wHalf;
          const uC = c.dot(f.lat), uR = fx * he.x + fy * he.y + fz * he.z + deformPad;
          if (uC + uR < f.uMin - 0.002 || uC - uR > f.uMax + 0.002) continue;
          const vC = c.dot(f.depth), vR = dx * he.x + dy * he.y + dz * he.z + deformPad;
          if (vC + vR < f.vMin - 0.002 || vC - vR > f.vMax + 0.002) continue;
          const eC = c.dot(f.elev), eR = ex * he.x + ey * he.y + ez * he.z + deformPad;
          if (eC - eR > sheetSlab || eC + eR < -sheetSlab) continue;
          if (eC + eR >= -0.001) sp0.push(st);
          if (eC - eR <= 0.001) sp1.push(st);
        }
        const sheetUniforms = this.sheetMat.uniforms;
        for (const pass of [0, 1]) {
          const sx = pass === 0 ? -1 : 1;
          const cx = this._cx.copy(f.lat).multiplyScalar(sx);
          const cy = this._cy.copy(f.depth);
          const cz = this._cz.crossVectors(cx, cy);
          this.sheetCam.matrixWorld.makeBasis(cx, cy, cz).setPosition(f.origin);
          this.sheetCam.matrixWorldInverse.copy(this.sheetCam.matrixWorld).invert();
          if (pass === 0) { this.sheetCam.left = -f.uMax; this.sheetCam.right = -f.uMin; }
          else { this.sheetCam.left = f.uMin; this.sheetCam.right = f.uMax; }
          this.sheetCam.bottom = f.vMin; this.sheetCam.top = f.vMax;
          this.sheetCam.near = 0.0; this.sheetCam.far = 0.010;
          this.sheetCam.updateProjectionMatrix();
          renderer.setRenderTarget(pass === 0 ? this.rtSheetA : this.rtSheetB);
          colorState.setMask(true);
          depthState.setMask(true);
          stencilState.setMask(0x00);
          renderer.clear(true, true, false);
          const list = pass === 0 ? sp0 : sp1;
          for (const st of list) {
            this.deformUniforms.uRigidMask.value = st.rigidMask;
            this.deformUniforms.uRespMask.value = st.respWeight;
            this.deformUniforms.uRespY.value = st.respWeight <= 0
              ? 0
              : (this.respY !== 0 ? this.respY * st.respWeight : (this.respExcursionM < 0 ? this.respExcursionM : -this.respExcursionM) * st.respWeight);
            sheetUniforms.uId.value = encodeHalfFloatId(st.id);
            sheetUniforms.uThicknessMm.value = st.thicknessMm;
            sheetUniforms.uAnisotropy.value = st.anisotropy;
            this.singleScene.children.length = 1;
            this.singleScene.children[0] = st.mesh;
            renderer.render(this.singleScene, this.sheetCam);
          }
        }
      }
    } finally {
      this.deformUniforms.uRespY.value = this.respY;
      this.deformUniforms.uRespMask.value = 0;
      colorState.setMask(true);
      depthState.setMask(true);
      stencilState.setMask(0xff);
      stencilState.setClear(0);
      this.singleScene.children.length = 0;
      renderer.autoClear = prevAuto;
      renderer.setRenderTarget(prevRT);
      renderer.setViewport(prevViewport);
      renderer.setScissor(prevScissor);
      renderer.setScissorTest(prevScissorTest);
      renderer.setClearColor(prevClear, prevAlpha);
    }
  }

  dispose() {
    this.rtA.dispose();
    this.rtB.dispose();
    this.rtSheetA?.dispose();
    this.rtSheetB?.dispose();
    this.stencilBackMat?.dispose();
    this.stencilFrontMat?.dispose();
    this.colorMat?.dispose();
    this.sheetMat?.dispose();
  }
}
