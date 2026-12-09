import * as THREE from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { MeshoptDecoder } from 'three/examples/jsm/libs/meshopt_decoder.module.js';
import { NOISE_GLSL } from './usSim';
import type { StructureMeta } from './tissues';

/**
 * Textbook-illustration materials (Netter / Sobotta / SonoAnatomica look):
 * fibre-field striated muscle with pearly tendon blend, ivory bone with cavity AO and
 * glossy articular cartilage, fascicular yellow nerves, wet glossy vessels,
 * translucent fascia. All patterns are computed in body space from the harmonic
 * fibre field, so they match the ANATOMY cross-section exactly.
 */
export interface Structure {
  meta: StructureMeta;
  mesh: THREE.Mesh;
  index: number;  // 1-based tissue id
}

type Look = {
  color: string; rough: number; clearcoat?: number; sheen?: number; opacity?: number;
  pattern: number; // 0 none, 1 muscle, 2 fibrous, 3 nerve, 4 bone, 5 vessel, 6 fascia
};

const LOOKS: Record<string, Look> = {
  muscle:    { color: '#a3322b', rough: 0.5, clearcoat: 0.3, sheen: 0.12, pattern: 1 },
  bone:      { color: '#ead9b4', rough: 0.62, clearcoat: 0.08, pattern: 4 },
  cartilage: { color: '#c3dfec', rough: 0.25, clearcoat: 0.8, pattern: 0 },
  labrum:    { color: '#d9e9ef', rough: 0.35, clearcoat: 0.6, pattern: 2 },
  capsule:   { color: '#d6dee4', rough: 0.35, clearcoat: 0.7, pattern: 2 },  // silvery-white, distinct from ivory bone
  ligament:  { color: '#d9dfe2', rough: 0.35, clearcoat: 0.7, pattern: 2 },
  fascia:    { color: '#e4ecf5', rough: 0.3, clearcoat: 0.8, opacity: 0.22, pattern: 6 },
  pleura:    { color: '#b8e6ff', rough: 0.22, clearcoat: 0.85, opacity: 0.34, pattern: 6 },
  lung:      { color: '#cf8ca2', rough: 0.55, clearcoat: 0.25, pattern: 0 },
  airway:    { color: '#c4dce8', rough: 0.32, clearcoat: 0.65, pattern: 0 },
  gland:     { color: '#b85a52', rough: 0.45, clearcoat: 0.45, pattern: 0 },
  bursa:     { color: '#9fd7ee', rough: 0.2, clearcoat: 0.9, opacity: 0.55, pattern: 0 },
  artery:    { color: '#c42f29', rough: 0.3, clearcoat: 0.9, pattern: 5 },
  vein:      { color: '#3553a3', rough: 0.32, clearcoat: 0.9, pattern: 5 },
  nerve:     { color: '#efc531', rough: 0.45, clearcoat: 0.45, pattern: 3 },
  articular_nerve: { color: '#34d08c', rough: 0.4, clearcoat: 0.5, pattern: 3 },
  node:      { color: '#c8a3c2', rough: 0.45, clearcoat: 0.4, pattern: 0 },
  skin:      { color: '#e9c4aa', rough: 0.6, clearcoat: 0.2, opacity: 0.22, pattern: 0 },
};

function makeMaterial(cat: string, clip: THREE.Plane[]): THREE.MeshPhysicalMaterial {
  const look = LOOKS[cat] ?? LOOKS.muscle;
  const isOpaque = (look.opacity ?? 1) >= 1;
  const mat = new THREE.MeshPhysicalMaterial({
    color: new THREE.Color(look.color), roughness: look.rough, metalness: 0,
    clearcoat: look.clearcoat ?? 0, clearcoatRoughness: 0.35,
    sheen: look.sheen ?? 0, sheenRoughness: 0.6, sheenColor: new THREE.Color('#ffd9d0'),
    transparent: !isOpaque, opacity: look.opacity ?? 1,
    depthWrite: isOpaque, side: isOpaque ? THREE.FrontSide : THREE.DoubleSide,
    clippingPlanes: clip, clipShadows: true,
    // translucent sheets lie on muscle surfaces: offset toward the camera to avoid depth-fighting blotches
    polygonOffset: !isOpaque, polygonOffsetFactor: cat === 'fascia' ? -4 : -2, polygonOffsetUnits: cat === 'fascia' ? -1600 : -8,  // fascia sheets interpenetrate muscle by ~1-2 mm
  });
  (mat as any).userData = { ...(mat as any).userData, isOpaque };
  (mat as any).vertexColors = false;
  const pattern = look.pattern;
  mat.onBeforeCompile = (sh) => {
    sh.uniforms.uCap = { value: new THREE.Color(look.color) };
    sh.vertexShader = sh.vertexShader
      .replace('#include <common>', `#include <common>
        attribute vec2 uv1; attribute vec4 color;
        varying vec3 vFibW; varying vec4 vMask; varying vec3 vPosW;`)
      .replace('#include <begin_vertex>', `#include <begin_vertex>
        vFibW = normalize(mat3(modelMatrix) * vec3(uv.x, uv.y, uv1.x) + 1e-6);
        vMask = color;
        vPosW = (modelMatrix * vec4(position, 1.0)).xyz;`);
    sh.fragmentShader = sh.fragmentShader
      .replace('#include <common>', `#include <common>
        varying vec3 vFibW; varying vec4 vMask; varying vec3 vPosW;
        uniform vec3 uCap;
        ${NOISE_GLSL}
        float vnoise(vec3 p){
          vec3 i = floor(p), u = fract(p); u = u * u * (3.0 - 2.0 * u);
          float a = hash3(i).x, b = hash3(i + vec3(1,0,0)).x, c = hash3(i + vec3(0,1,0)).x, d = hash3(i + vec3(1,1,0)).x;
          float e = hash3(i + vec3(0,0,1)).x, g = hash3(i + vec3(1,0,1)).x, h = hash3(i + vec3(0,1,1)).x, k = hash3(i + vec3(1,1,1)).x;
          return mix(mix(mix(a, b, u.x), mix(c, d, u.x), u.y), mix(mix(e, g, u.x), mix(h, k, u.x), u.y), u.z);
        }
        // streaks along fibre direction fd: spacing sp (mm) across, stretched by elong along
        float fibreNoise(vec3 pmm, vec3 fd, float sp, float elong){
          mat3 F = fibreFrame(fd);
          vec3 q = vec3(dot(pmm, F[0]), dot(pmm, F[1]), dot(pmm, F[2]) / elong) / sp;
          return vnoise(q) * 0.65 + vnoise(q * 2.03 + 7.1) * 0.35;
        }
        float hgt = 0.0; float aoV = 1.0;`)
      .replace('#include <color_fragment>', `#include <color_fragment>
        {
          vec3 pmm = vPosW * 1000.0;
          vec3 f = normalize(vFibW);
          float pxmm = length(fwidth(pmm));                 // mm per pixel (pattern anti-aliasing)
          aoV = clamp(vMask.g, 0.0, 1.0);
          #if ${pattern} == 1
            float aF = 1.0 - smoothstep(0.35, 0.9, pxmm / 0.45);   // fine fibre striation visibility
            float aB = 1.0 - smoothstep(0.35, 0.9, pxmm / 2.0);    // fascicle bundle visibility
            float fn = fibreNoise(pmm, f, 0.45, 30.0);
            float bn = fibreNoise(pmm + 17.0, f, 2.0, 22.0);
            float groove = (1.0 - smoothstep(0.16, 0.32, bn)) * aB;
            vec3 c = diffuseColor.rgb;
            c *= mix(1.0, 0.80 + 0.40 * fn, aF);
            c *= mix(1.0, 0.90 + 0.20 * bn, aB);
            c = mix(c, c * vec3(0.66, 0.6, 0.6), groove * 0.45);
            float tw = smoothstep(0.35, 0.8, vMask.r);
            float sf = fibreNoise(pmm, f, 0.30, 40.0);
            vec3 tc = mix(vec3(0.86, 0.84, 0.78), vec3(0.98, 0.97, 0.93), mix(0.5, sf, aF));
            diffuseColor.rgb = mix(c, tc, tw);
            hgt = mix((fn - 0.5) * 0.35 * aF + (bn - 0.5) * 0.6 * aB - groove * 0.5, (sf - 0.5) * 0.25 * aF, tw);
          #elif ${pattern} == 2
            float aF = 1.0 - smoothstep(0.35, 0.9, pxmm / 0.35);
            float sf = fibreNoise(pmm, f, 0.35, 25.0);
            diffuseColor.rgb *= mix(1.0, 0.88 + 0.2 * sf, aF);
            hgt = (sf - 0.5) * 0.4 * aF;
          #elif ${pattern} == 3
            float aF = 1.0 - smoothstep(0.35, 0.9, pxmm / 0.5);
            float sn = fibreNoise(pmm, f, 0.5, 15.0);
            diffuseColor.rgb *= mix(1.0, 0.84 + 0.26 * sn, aF);
            hgt = (sn - 0.5) * 0.5 * aF;
          #elif ${pattern} == 4
            float cart = smoothstep(0.3, 0.7, vMask.b);
            float aP = 1.0 - smoothstep(0.35, 0.9, pxmm / 1.2);
            float por = vnoise(pmm / 1.2) * 0.6 + vnoise(pmm / 4.0 + 3.0) * 0.4;
            vec3 c = diffuseColor.rgb * mix(1.0, 0.95 + 0.08 * por, aP);
            diffuseColor.rgb = mix(c, vec3(0.74, 0.86, 0.93), cart * 0.85);
            hgt = (por - 0.5) * 0.2 * aP;
          #elif ${pattern} == 5
            float aF = 1.0 - smoothstep(0.35, 0.9, pxmm / 1.2);
            float lg = fibreNoise(pmm, f, 1.2, 8.0);
            diffuseColor.rgb *= mix(1.0, 0.95 + 0.08 * lg, aF);
          #elif ${pattern} == 6
            float aF = 1.0 - smoothstep(0.35, 0.9, pxmm / 0.8);
            float sf = vnoise(pmm / 0.8);
            diffuseColor.rgb *= mix(1.0, 0.95 + 0.08 * sf, aF);
          #endif
          diffuseColor.rgb *= mix(0.42, 1.0, aoV);           // baked contact occlusion
          if (!gl_FrontFacing && ${(look.opacity ?? 1) >= 1 ? 1 : 0} == 1) {
            // cut-plane cap: back faces seen through a clipped mesh render as solid section
            diffuseColor.rgb = uCap * 0.82;
            aoV = 1.0;
          }
        }`)
      .replace('#include <aomap_fragment>', `#include <aomap_fragment>
        reflectedLight.indirectDiffuse *= aoV;
        reflectedLight.indirectSpecular *= mix(0.3, 1.0, aoV);`)
      .replace('#include <normal_fragment_maps>', `#include <normal_fragment_maps>
        {
          // screen-space bump from the procedural relief (fibre striations, porosity)
          vec3 sx = normalize(dFdx(-vViewPosition)), sy = normalize(dFdy(-vViewPosition));
          vec2 dh = vec2(dFdx(hgt), dFdy(hgt)) * 0.55;
          vec3 r1 = cross(sy, normal), r2 = cross(normal, sx);
          float det = dot(sx, r1) * faceDirection;
          vec3 grad = sign(det) * (dh.x * r1 + dh.y * r2);
          normal = normalize(abs(det) * normal - grad);
        }`);
  };
  mat.customProgramCacheKey = () => `sp2-${cat}-${pattern}`;
  return mat;
}

export async function loadAnatomy(source: string | ArrayBuffer, structs: StructureMeta[], clip: THREE.Plane[]) {
  const loader = new GLTFLoader();
  loader.setMeshoptDecoder(MeshoptDecoder);
  const gltf: any = await new Promise((res, rej) => {
    if (typeof source === 'string') loader.load(source, res, undefined, rej);
    else loader.parse(source, '', res, rej);
  });
  const byId = new Map(structs.map((s, i) => [s.id, { s, i }]));
  const list: Structure[] = [];
  const mats = new Map<string, THREE.MeshPhysicalMaterial>();
  gltf.scene.traverse((o: THREE.Object3D) => {
    const m = o as THREE.Mesh;
    if (!m.isMesh) return;
    const id = (m.userData?.id as string) || m.name || (m.parent?.userData?.id as string);
    const hit = byId.get(id) ?? byId.get(m.parent?.name ?? '');
    if (!hit) return;
    const cat = hit.s.category;
    if (!mats.has(cat)) mats.set(cat, makeMaterial(cat, clip));
    m.material = mats.get(cat)!;
    m.castShadow = !['fascia', 'pleura', 'skin', 'bursa', 'nerve', 'articular_nerve'].includes(cat);
    m.receiveShadow = true;
    m.userData.sid = hit.s.id;
    m.userData.category = cat;
    m.renderOrder = (LOOKS[cat]?.opacity ?? 1) < 1 ? 2 : 0;
    list.push({ meta: hit.s, mesh: m, index: hit.i + 1 });
  });
  return { root: gltf.scene as THREE.Group, structures: list, materials: mats };
}

export function setPodCutSide(structures: Structure[], cutOn: boolean) {
  const seen = new Set<THREE.Material>();
  for (const s of structures) {
    const m = s.mesh.material as THREE.MeshPhysicalMaterial;
    if (!m || seen.has(m)) continue;
    seen.add(m);
    const nextSide = (cutOn || !(m as any).userData?.isOpaque) ? THREE.DoubleSide : THREE.FrontSide;
    if (m.side !== nextSide) {
      m.side = nextSide;
      m.needsUpdate = true;
    }
  }
}
