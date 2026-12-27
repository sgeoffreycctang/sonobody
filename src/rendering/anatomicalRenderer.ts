import * as THREE from 'three';
import type { ContactMetrics, VisualStyle } from '../core/contracts';
import type { PlaneFrame } from '../labelmap';
import type { ProbeSpec } from '../usSim';
import {
  VISUAL_STYLE_CONFIGS,
  applyContactRingAppearance,
  applyVisualStyle,
  getAcousticPlaneAccentColor,
  setPodCutSide,
  type DeformUniformInput,
  type LayerVisibilitySpec,
  type Structure,
} from './anatomicalMaterials';

export { VISUAL_STYLE_CONFIGS, applyVisualStyle, setPodCutSide };

export interface AnatomicalRenderState {
  style: VisualStyle;
  cutOn: boolean;
  showAcousticPlane: boolean;
  showContactRing: boolean;
}

/**
 * 3D anatomical scene rendering orchestrator.
 * Manages visual styles ('atlas' | 'dissection' | 'clinical'), 3D display layer
 * visibility, cut-plane clipping side, probe contact ring visualization, and
 * acoustic scan plane positioning — strictly independent of US LabelMap visibility.
 */
export class AnatomicalRenderer {
  private style: VisualStyle = 'atlas';
  private cutOn = false;
  private showAcousticPlane = true;
  private showContactRing = true;
  private structures: Structure[] = [];
  private layers: LayerVisibilitySpec | undefined = undefined;
  private deformUniforms: DeformUniformInput | null = null;
  private readonly _planeCenter = new THREE.Vector3();
  private readonly _planeNegD = new THREE.Vector3();
  private readonly _planeMat = new THREE.Matrix4();
  private readonly _scaleMat = new THREE.Matrix4();

  constructor(initialStyle: VisualStyle = 'atlas') {
    this.style = initialStyle;
  }

  bindStructures(structures: Structure[]) {
    this.structures = structures;
    this.apply();
  }

  setStyle(style: VisualStyle) {
    this.style = style;
    this.apply();
  }

  getStyle(): VisualStyle {
    return this.style;
  }

  /**
   * Update 3D display visibility ONLY. Never calls LabelMap.setVisibility(),
   * keeping hidden 3D layers acoustically active in ultrasound simulation.
   */
  setLayers(layers?: LayerVisibilitySpec) {
    this.layers = layers;
    this.apply();
  }

  setCutOn(cutOn: boolean) {
    this.cutOn = cutOn;
    if (this.structures.length) {
      setPodCutSide(this.structures, cutOn);
    }
  }

  setDeformationUniforms(deform: DeformUniformInput | null) {
    this.deformUniforms = deform;
    this.apply();
  }

  apply() {
    if (!this.structures.length) return;
    applyVisualStyle(this.structures, this.style, this.layers, this.cutOn, this.deformUniforms);
  }

  updateContactFootprint(probeGroup: THREE.Object3D | null, contact: ContactMetrics | null, visible = true) {
    this.showContactRing = visible;
    if (!probeGroup) return;
    const cRing = probeGroup.getObjectByName('contactRing');
    if (!visible) {
      if (cRing) cRing.visible = false;
      return;
    }
    if (contact) {
      applyContactRingAppearance(probeGroup, contact);
    }
  }

  updateAcousticPlane(
    planeMesh: THREE.Mesh | null,
    outlineLine: THREE.Line | null,
    frame: PlaneFrame | null,
    probe: ProbeSpec,
    planeRect: { uMin: number; uMax: number; vTop: number; vBot: number },
    visible: boolean,
  ) {
    this.showAcousticPlane = visible;
    if (planeMesh) {
      planeMesh.visible = visible && !!frame;
      if (planeMesh.visible && frame) {
        const w = planeRect.uMax - planeRect.uMin;
        const h = planeRect.vBot - planeRect.vTop;
        this._planeCenter.copy(frame.origin)
          .addScaledVector(frame.lat, (planeRect.uMin + planeRect.uMax) * 0.5)
          .addScaledVector(frame.depth, (planeRect.vTop + planeRect.vBot) * 0.5);
        this._planeNegD.copy(frame.depth).negate();
        this._planeMat.makeBasis(frame.lat, this._planeNegD, frame.elev).setPosition(this._planeCenter);
        this._scaleMat.makeScale(w, h, 1);
        this._planeMat.multiply(this._scaleMat);
        planeMesh.matrix.copy(this._planeMat);
        planeMesh.matrixAutoUpdate = false;
        planeMesh.matrixWorldNeedsUpdate = true;
      }
    }

    if (outlineLine) {
      outlineLine.visible = !!frame;
      const mat = outlineLine.material as THREE.LineBasicMaterial;
      if (mat?.color) {
        mat.color.set(getAcousticPlaneAccentColor(this.style));
      }
      if (frame && outlineLine.geometry) {
        const posAttr = outlineLine.geometry.getAttribute('position') as THREE.BufferAttribute | undefined;
        if (posAttr) {
          const N = Math.max(2, Math.floor(posAttr.count / 2) - 1);
          const ox = frame.origin.x, oy = frame.origin.y, oz = frame.origin.z;
          const lx = frame.lat.x, ly = frame.lat.y, lz = frame.lat.z;
          const dx = frame.depth.x, dy = frame.depth.y, dz = frame.depth.z;
          const pt = (s: number, r: number): [number, number] => {
            if (probe.kind === 'convex') {
              const th = (s - 0.5) * 2 * probe.thetaMax;
              return [(probe.radius + r) * Math.sin(th), (probe.radius + r) * Math.cos(th) - probe.radius];
            }
            return [(s - 0.5) * probe.width, r];
          };
          let ptr = 0;
          const arr = posAttr.array as Float32Array;
          for (let i = 0; i <= N && ptr + 2 < arr.length; i++) {
            const [u, v] = pt(i / N, 0);
            arr[ptr++] = ox + lx * u + dx * v;
            arr[ptr++] = oy + ly * u + dy * v;
            arr[ptr++] = oz + lz * u + dz * v;
          }
          for (let i = N; i >= 0 && ptr + 2 < arr.length; i--) {
            const [u, v] = pt(i / N, probe.depth);
            arr[ptr++] = ox + lx * u + dx * v;
            arr[ptr++] = oy + ly * u + dy * v;
            arr[ptr++] = oz + lz * u + dz * v;
          }
          posAttr.needsUpdate = true;
        }
      }
    }
  }

  getStateSnapshot(): AnatomicalRenderState {
    return {
      style: this.style,
      cutOn: this.cutOn,
      showAcousticPlane: this.showAcousticPlane,
      showContactRing: this.showContactRing,
    };
  }
}
