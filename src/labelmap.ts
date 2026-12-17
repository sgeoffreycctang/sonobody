import * as THREE from 'three';
import { getRespiratoryExcursionWeight } from './anatomy/tissueProperties';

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
  vFib = mat3(modelMatrix) * vec3(uv.x, uv.y, uv1.x);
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
  float zDist = gl_FragCoord.z * 0.45;  // distance (m) from ultrasound slice plane along +-E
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
  float zDist = gl_FragCoord.z * 0.45;
  o0 = vec4(uId, 1.0 + zDist * 16.0, vTen, uRank);
}`;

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

export class LabelMap {
  readonly size: number;
  readonly singleAttachment: boolean;
  readonly rtA: THREE.WebGLRenderTarget;
  readonly rtB: THREE.WebGLRenderTarget;
  private singleScene = new THREE.Scene();
  private cam = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 0.5);
  private items: LabelItem[] = [];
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
    this.setEntries(entries);
  }

  private stencilBackMat: THREE.RawShaderMaterial | null = null;
  private stencilFrontMat: THREE.RawShaderMaterial | null = null;
  private colorMat: THREE.RawShaderMaterial | null = null;

  setDeformationUniforms(u: LabelMapDeformationUniforms | null) {
    if (!u) {
      this.deformUniforms.uDeformOn.value = 0;
      this.deformUniforms.uDeformIndent.value = 0;
      return;
    }
    if (u.uDeformOn !== undefined) this.deformUniforms.uDeformOn.value = u.uDeformOn;
    if (u.uDeformIndent !== undefined) this.deformUniforms.uDeformIndent.value = u.uDeformIndent;
    if (u.uDeformRadius !== undefined) this.deformUniforms.uDeformRadius.value = u.uDeformRadius;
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

  getEntryCount(): number {
    return this.items.length;
  }

  isMeshEnabled(mesh: THREE.Mesh): boolean {
    const sid = (mesh.userData?.sid as string) || mesh.name || '';
    if (sid && this.excludedSids.has(sid)) return false;
    if (this.enabled.size === 0) return this.items.some((it) => it.src === mesh);
    return this.enabled.has(mesh);
  }

  setEntries(entries: Entry[]) {
    this.singleScene.children.length = 0;
    this.items = [];
    this.enabled.clear();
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
  }

  private enabled = new Set<THREE.Mesh>();
  setVisibility(fn: (src: THREE.Mesh) => boolean) {
    this.enabled.clear();
    for (const it of this.items) if (fn(it.src)) this.enabled.add(it.src);
  }

  private _boxW = new THREE.Box3();
  private _c = new THREE.Vector3();
  private _prevClear = new THREE.Color();
  private _cx = new THREE.Vector3();
  private _cy = new THREE.Vector3();
  private _cz = new THREE.Vector3();
  private _pass0Items: LabelItem[] = [];
  private _pass1Items: LabelItem[] = [];

  render(renderer: THREE.WebGLRenderer, f: PlaneFrame) {
    this.frame = f;
    const prevRT = renderer.getRenderTarget();
    const prevClear = renderer.getClearColor(this._prevClear);
    const prevAlpha = renderer.getClearAlpha();
    const prevAuto = renderer.autoClear;
    renderer.autoClear = false;
    renderer.setScissorTest(false);
    renderer.setClearColor(0x000000, 0);
    const useAll = this.enabled.size === 0;
    const deformPad = this.deformUniforms.uDeformOn.value > 0.5 ? this.deformUniforms.uDeformIndent.value + 0.002 : 0;

    // Lossless +-8 mm plane-slab + oriented slice-box culling eliminates off-plane draw calls
    const p0 = this._pass0Items;
    const p1 = this._pass1Items;
    p0.length = 0;
    p1.length = 0;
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
      if (uC + uR < f.uMin - 0.002 || uC - uR > f.uMax + 0.002) continue;
      const vC = c.dot(f.depth), vR = dx * he.x + dy * he.y + dz * he.z + deformPad;
      if (vC + vR < f.vMin - 0.002 || vC - vR > f.vMax + 0.002) continue;
      const eC = c.dot(f.elev), eR = ex * he.x + ey * he.y + ez * he.z + deformPad;
      if (eC - eR > 0.008 || eC + eR < -0.008) continue;
      if (eC + eR >= -0.001) p0.push(it);
      if (eC - eR <= 0.001) p1.push(it);
    }

    const colorUniforms = this.colorMat!.uniforms;
    const colorState = renderer.state.buffers.color;
    const depthState = renderer.state.buffers.depth;
    const stencilState = renderer.state.buffers.stencil;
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
      this.cam.near = 0.0; this.cam.far = 0.45;
      this.cam.updateProjectionMatrix();
      renderer.setRenderTarget(pass === 0 ? this.rtA : this.rtB);
      colorState.setMask(true);
      depthState.setMask(true);
      stencilState.setMask(0xff);
      stencilState.setClear(128);
      renderer.clear(true, true, true);
      const activeList = pass === 0 ? p0 : p1;
      for (const it of activeList) {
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
        colorUniforms.uId.value = it.index;
        colorUniforms.uRank.value = it.rank;
        this.singleScene.children[0] = it.color;
        renderer.render(this.singleScene, this.cam);
      }
    }
    this.deformUniforms.uRespY.value = this.respY;
    this.deformUniforms.uRespMask.value = 0;
    colorState.setMask(true);
    depthState.setMask(true);
    stencilState.setMask(0xff);
    stencilState.setClear(0);
    this.singleScene.children.length = 0;
    renderer.autoClear = prevAuto;
    renderer.setRenderTarget(prevRT);
    renderer.setClearColor(prevClear, prevAlpha);
  }
}
