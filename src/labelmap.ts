import * as THREE from 'three';

/**
 * GPU label-map slicer (per-structure containment).
 *
 * An orthographic camera sits exactly on the ultrasound plane and looks once along +E and once
 * along -E (E = plane normal). For a closed mesh S, a slice point P is inside S iff the FIRST
 * surface of S met along the ray is a back face. Testing this per structure (instead of using the
 * first surface of *any* mesh) is essential: Z-Anatomy sheets and nerves run inside/along muscles,
 * and a global nearest-surface rule misclassifies the muscle interior as fat.
 *
 * Per structure: (1) depth-only pass -> nearest hit of S; (2) EQUAL-depth pass that writes only if
 * that hit is back-facing. Structures are drawn in ascending anatomical rank so that, where meshes
 * overlap, the more specific tissue wins (muscle < capsule < fascia < nerve < vessel < bone).
 * Output MRT0 = (id, inside, tendon, rank), MRT1 = fibre direction. Each direction is stored
 * separately (rtA: +E, rtB: -E); resolve() combines them (open tubes may only close on one side).
 */
export interface PlaneFrame {
  origin: THREE.Vector3;   // probe face centre (m)
  lat: THREE.Vector3;      // lateral axis along transducer footprint
  depth: THREE.Vector3;    // beam axis into tissue
  elev: THREE.Vector3;     // plane normal = lat x depth
  uMin: number; uMax: number; vMin: number; vMax: number; // plane extents (m)
}

const VS = /* glsl */ `
precision highp float;
invariant gl_Position;
uniform mat4 modelMatrix; uniform mat4 viewMatrix; uniform mat4 projectionMatrix;
in vec3 position; in vec2 uv; in vec2 uv1; in vec4 color;
out vec3 vFib; out float vTen;
void main(){
  vec4 wp = modelMatrix * vec4(position, 1.0);
  vFib = mat3(modelMatrix) * vec3(uv.x, uv.y, uv1.x);
  vTen = color.r;
  gl_Position = projectionMatrix * (viewMatrix * wp);
}`;

const FS_DEPTH = /* glsl */ `
precision highp float;
layout(location = 0) out vec4 o0;
layout(location = 1) out vec4 o1;
void main(){ o0 = vec4(0.0); o1 = vec4(0.0); }`;

const FS_DEPTH_SINGLE = /* glsl */ `
precision highp float;
layout(location = 0) out vec4 o0;
void main(){ o0 = vec4(0.0); }`;

const FS = /* glsl */ `
precision highp float;
uniform float uId, uRank;
in vec3 vFib; in float vTen;
layout(location = 0) out vec4 o0;
layout(location = 1) out vec4 o1;
void main(){
  if (gl_FrontFacing) discard;          // first hit of this structure is a front face -> outside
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
  if (gl_FrontFacing) discard;
  float zDist = gl_FragCoord.z * 0.45;
  o0 = vec4(uId, 1.0 + zDist * 16.0, vTen, uRank);
}`;

type Entry = { mesh: THREE.Mesh; index: number; rank?: number };

export class LabelMap {
  readonly size: number;
  readonly singleAttachment: boolean;
  readonly rtA: THREE.WebGLRenderTarget;
  readonly rtB: THREE.WebGLRenderTarget;
  private scene = new THREE.Scene();
  private cam = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 0.5);
  private items: { depth: THREE.Mesh; color: THREE.Mesh; src: THREE.Mesh }[] = [];
  frame: PlaneFrame | null = null;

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
    } as const;
    this.rtA = new THREE.WebGLRenderTarget(size, size, opts);
    this.rtB = new THREE.WebGLRenderTarget(size, size, opts);
    this.scene.matrixWorldAutoUpdate = false;
    this.cam.matrixAutoUpdate = false;
    this.cam.matrixWorldAutoUpdate = false;
    this.setEntries(entries);
  }

  private depthMat: THREE.RawShaderMaterial | null = null;
  setEntries(entries: Entry[]) {
    for (const it of this.items) {
      this.scene.remove(it.depth, it.color);
      (it.color.material as THREE.Material).dispose();
    }
    this.items = [];
    this.enabled.clear();
    if (!this.depthMat) {
      this.depthMat = new THREE.RawShaderMaterial({
        glslVersion: THREE.GLSL3, vertexShader: VS,
        fragmentShader: this.singleAttachment ? FS_DEPTH_SINGLE : FS_DEPTH,
        side: THREE.DoubleSide, colorWrite: false, depthWrite: true, depthFunc: THREE.LessDepth,
      });
    }
    const sorted = [...entries].sort((a, b) => (a.rank ?? 0) - (b.rank ?? 0));
    const fsColor = this.singleAttachment ? FS_SINGLE : FS;
    for (const { mesh, index, rank } of sorted) {
      const colorMat = new THREE.RawShaderMaterial({
        glslVersion: THREE.GLSL3, vertexShader: VS, fragmentShader: fsColor,
        uniforms: { uId: { value: index }, uRank: { value: rank ?? 0 } },
        side: THREE.DoubleSide, depthWrite: false, depthFunc: THREE.EqualDepth,
      });
      const mk = (mat: THREE.Material) => {
        const m = new THREE.Mesh(mesh.geometry, mat);
        m.matrixAutoUpdate = false; m.matrixWorldAutoUpdate = false;
        m.frustumCulled = false; m.visible = false;
        this.scene.add(m);
        return m;
      };
      if (!mesh.geometry.boundingSphere) mesh.geometry.computeBoundingSphere();
      if (!mesh.geometry.boundingBox) mesh.geometry.computeBoundingBox();
      this.items.push({ depth: mk(this.depthMat), color: mk(colorMat), src: mesh });
    }
  }

  /** Keep label meshes in sync with display mesh transforms (call after scene update). */
  syncTransforms() {
    for (const it of this.items) {
      it.depth.matrixWorld.copy(it.src.matrixWorld);
      it.color.matrixWorld.copy(it.src.matrixWorld);
    }
  }

  private enabled = new Set<THREE.Mesh>();
  setVisibility(fn: (src: THREE.Mesh) => boolean) {
    this.enabled.clear();
    for (const it of this.items) if (fn(it.src)) this.enabled.add(it.src);
  }

  private _boxW = new THREE.Box3();
  private _c = new THREE.Vector3();
  private _he = new THREE.Vector3();
  private _pass0Items: { depth: THREE.Mesh; color: THREE.Mesh; src: THREE.Mesh }[] = [];
  private _pass1Items: { depth: THREE.Mesh; color: THREE.Mesh; src: THREE.Mesh }[] = [];

  render(renderer: THREE.WebGLRenderer, f: PlaneFrame) {
    this.frame = f;
    const prevRT = renderer.getRenderTarget();
    const prevClear = renderer.getClearColor(new THREE.Color());
    const prevAlpha = renderer.getClearAlpha();
    const prevAuto = renderer.autoClear;
    renderer.autoClear = false;
    renderer.setClearColor(0x000000, 0);
    const useAll = this.enabled.size === 0;

    // Tight oriented slice-box culling eliminates ~75-85% of off-slice anatomy draw calls
    const p0 = this._pass0Items;
    const p1 = this._pass1Items;
    p0.length = 0;
    p1.length = 0;
    const fx = Math.abs(f.lat.x), fy = Math.abs(f.lat.y), fz = Math.abs(f.lat.z);
    const dx = Math.abs(f.depth.x), dy = Math.abs(f.depth.y), dz = Math.abs(f.depth.z);
    const ex = Math.abs(f.elev.x), ey = Math.abs(f.elev.y), ez = Math.abs(f.elev.z);
    const boxW = this._boxW, c = this._c, he = this._he;

    for (const it of this.items) {
      if (!useAll && !this.enabled.has(it.src)) continue;
      boxW.copy(it.src.geometry.boundingBox!).applyMatrix4(it.src.matrixWorld);
      boxW.getCenter(c).sub(f.origin);
      boxW.getSize(he).multiplyScalar(0.5);
      const uC = c.dot(f.lat), uR = fx * he.x + fy * he.y + fz * he.z;
      if (uC + uR < f.uMin - 0.002 || uC - uR > f.uMax + 0.002) continue;
      const vC = c.dot(f.depth), vR = dx * he.x + dy * he.y + dz * he.z;
      if (vC + vR < f.vMin - 0.002 || vC - vR > f.vMax + 0.002) continue;
      const eC = c.dot(f.elev), eR = ex * he.x + ey * he.y + ez * he.z;
      if (!(eC + eR < -0.001 || eC - eR > 0.45)) p0.push(it);
      if (!(eC - eR > 0.001 || eC + eR < -0.45)) p1.push(it);
    }

    for (const pass of [0, 1]) {
      // pass 0 looks along +E (camera axes x=-L, y=D, z=-E); pass 1 looks along -E (x=L, y=D, z=E)
      const sx = pass === 0 ? -1 : 1;
      const cx = f.lat.clone().multiplyScalar(sx);
      const cy = f.depth.clone();
      const cz = new THREE.Vector3().crossVectors(cx, cy);
      this.cam.matrixWorld.makeBasis(cx, cy, cz).setPosition(f.origin);
      this.cam.matrixWorldInverse.copy(this.cam.matrixWorld).invert();
      if (pass === 0) { this.cam.left = -f.uMax; this.cam.right = -f.uMin; }
      else { this.cam.left = f.uMin; this.cam.right = f.uMax; }
      this.cam.bottom = f.vMin; this.cam.top = f.vMax;
      this.cam.near = 0.0; this.cam.far = 0.45;
      this.cam.updateProjectionMatrix();
      renderer.setRenderTarget(pass === 0 ? this.rtA : this.rtB);
      renderer.clear(true, true, false);
      const activeList = pass === 0 ? p0 : p1;
      for (const it of activeList) {
        renderer.clear(false, true, false);            // per-structure depth: nearest hit of THIS mesh
        it.depth.visible = true; renderer.render(this.scene, this.cam); it.depth.visible = false;
        it.color.visible = true; renderer.render(this.scene, this.cam); it.color.visible = false;
      }
    }
    renderer.autoClear = prevAuto;
    renderer.setRenderTarget(prevRT);
    renderer.setClearColor(prevClear, prevAlpha);
  }
}
