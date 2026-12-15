import * as THREE from 'three';
import type { ContactMetrics, VisualStyle } from '../core/contracts';
import {
  VISUAL_STYLE_CONFIGS,
  applyVisualStyle,
  frisvadDuffBasis,
  loadAnatomy,
  resolveStyleLook,
  setPodCutSide,
  type DeformUniformInput,
  type LayerVisibilitySpec,
  type Structure,
  type StyleLook,
  type VisualStyleProfile,
} from '../anatomy';

export {
  VISUAL_STYLE_CONFIGS,
  applyVisualStyle,
  frisvadDuffBasis,
  loadAnatomy,
  resolveStyleLook,
  setPodCutSide,
  type DeformUniformInput,
  type LayerVisibilitySpec,
  type Structure,
  type StyleLook,
  type VisualStyleProfile,
};

export interface ContactRingAppearance {
  colorHex: string;
  emissiveHex: string;
  emissiveIntensity: number;
  opacity: number;
  visible: boolean;
  asymmetryBalance: number; // [-1..+1]: -1 left-heavy, +1 right-heavy, 0 balanced
}

export function computeContactRingAppearance(contact: ContactMetrics): ContactRingAppearance {
  const asym = contact.rightContactFrac - contact.leftContactFrac;
  switch (contact.state) {
    case 'FREE_SPACE':
      return {
        colorHex: '#6c7a89',
        emissiveHex: '#1f262e',
        emissiveIntensity: 0.1,
        opacity: 0.22,
        visible: true,
        asymmetryBalance: 0,
      };
    case 'LIFT_OFF':
      return {
        colorHex: '#9aa7b5',
        emissiveHex: '#3c4550',
        emissiveIntensity: 0.15,
        opacity: 0.30,
        visible: true,
        asymmetryBalance: asym,
      };
    case 'INITIAL_CONTACT':
      return {
        colorHex: '#ffb347',
        emissiveHex: '#c96f10',
        emissiveIntensity: 0.45,
        opacity: 0.58,
        visible: true,
        asymmetryBalance: asym,
      };
    case 'PARTIAL_CONTACT':
      return {
        colorHex: '#ff8a3d',
        emissiveHex: '#d95700',
        emissiveIntensity: 0.65,
        opacity: 0.50 + 0.35 * contact.couplingQuality,
        visible: true,
        asymmetryBalance: asym,
      };
    case 'FULL_CONTACT':
    default:
      return {
        colorHex: contact.couplingQuality >= 0.8 ? '#3ee0a8' : '#7ad68e',
        emissiveHex: '#157d59',
        emissiveIntensity: 0.55 + 0.35 * contact.couplingQuality,
        opacity: 0.68 + 0.25 * contact.couplingQuality,
        visible: true,
        asymmetryBalance: asym,
      };
  }
}

export function applyContactRingAppearance(probeGroup: THREE.Object3D, contact: ContactMetrics): ContactRingAppearance {
  const appearance = computeContactRingAppearance(contact);
  const cRing = probeGroup.getObjectByName('contactRing') as THREE.Mesh | undefined;
  if (cRing && cRing.material) {
    const mat = cRing.material as THREE.MeshBasicMaterial;
    mat.color?.set(appearance.colorHex);
    mat.opacity = appearance.opacity;
    cRing.visible = appearance.visible;
  }
  const pRing = probeGroup.getObjectByName('probeRing') as THREE.Mesh | undefined;
  if (pRing && pRing.material) {
    const mat = pRing.material as THREE.MeshStandardMaterial;
    mat.color?.set(appearance.colorHex);
    mat.emissive?.set(appearance.emissiveHex);
    mat.emissiveIntensity = appearance.emissiveIntensity;
    mat.opacity = Math.min(0.95, appearance.opacity + 0.1);
  }
  return appearance;
}

export function createAcousticPlaneMaterial(planeTexture: THREE.Texture): THREE.RawShaderMaterial {
  return new THREE.RawShaderMaterial({
    glslVersion: THREE.GLSL3,
    uniforms: {
      tMap: { value: planeTexture },
      uOpacity: { value: 1.0 },
    },
    vertexShader: /* glsl */ `
      precision highp float;
      uniform mat4 modelMatrix, viewMatrix, projectionMatrix;
      in vec3 position; in vec2 uv; out vec2 vUv;
      void main(){ vUv = uv; gl_Position = projectionMatrix * (viewMatrix * (modelMatrix * vec4(position, 1.0))); }`,
    fragmentShader: /* glsl */ `
      precision highp float; precision highp sampler2D;
      uniform sampler2D tMap; uniform float uOpacity;
      in vec2 vUv; out vec4 fragColor;
      void main(){
        vec4 c = texture(tMap, vUv);
        fragColor = vec4(c.rgb, c.a * uOpacity);
      }`,
    transparent: true,
    side: THREE.DoubleSide,
    depthWrite: false,
    polygonOffset: true,
    polygonOffsetFactor: -2,
    polygonOffsetUnits: -2,
  });
}

export function getAcousticPlaneAccentColor(style: VisualStyle): string {
  switch (style) {
    case 'clinical':
      return '#49b6ff';
    case 'dissection':
      return '#ff9e4a';
    case 'atlas':
    default:
      return '#ff8a3d';
  }
}
