import type * as THREE from 'three';
import type { ContactMetrics, SimulationFrame } from '../core/contracts';
import type { DeformationUniforms } from '../biomechanics/deformationField';
import type { PlaneFrame } from '../labelmap';
import type { CompoundMode, ProbeSpec, USSim } from '../usSim';
import type { USDisplay } from '../display';

export type UltrasoundDebugModeName =
  | 'off'
  | 'impedance'
  | 'atten'
  | 'reflectivity'
  | 'label'
  | 'fibre'
  | 'lamella'
  | 'normals'
  | 'scatter'
  | 'envelope';

export type UltrasoundDisplayModeName = 'sono' | 'anatomy' | 'overlay' | 'split';

export const DEBUG_MODE_MAP: Readonly<Record<UltrasoundDebugModeName, number>> = Object.freeze({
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
});

export const DEBUG_MODE_NAMES: readonly UltrasoundDebugModeName[] = Object.freeze([
  'off',
  'impedance',
  'atten',
  'reflectivity',
  'label',
  'fibre',
  'lamella',
  'normals',
  'scatter',
  'envelope',
]);

export const DISPLAY_MODE_MAP: Readonly<Record<UltrasoundDisplayModeName, number>> = Object.freeze({
  sono: 0,
  anatomy: 1,
  overlay: 2,
  split: 3,
});

export interface UltrasoundUniformOverrides {
  contact?: ContactMetrics | null;
  deformation?: DeformationUniforms | null;
  tgc?: number;
  tgcBandsDb?: [number, number, number]; // [nearDb, midDb, farDb]
  sri?: boolean | number;
  seed?: number;
  gainDb?: number;
  dynamicRangeDb?: number;
  compoundMode?: CompoundMode;
  contourOverlayAlpha?: number;
  elecNoiseOn?: boolean;
}

/**
 * Thin coordinator connecting USSim, USDisplay, SimulationFrame, contact coupling,
 * biomechanical deformation uniforms, TGC/SRI controls, and named debug modes.
 */
export class UltrasoundRenderer {
  private sim: USSim;
  private display: USDisplay;
  private sriEnabled = true;
  private sriStrength = 1.0;
  private lastDeformUniforms: DeformationUniforms | null = null;
  private lastContact: ContactMetrics | null = null;
  private lastFrame: SimulationFrame | null = null;

  constructor(sim: USSim, display: USDisplay) {
    this.sim = sim;
    this.display = display;
  }

  getSim(): USSim {
    return this.sim;
  }

  getDisplay(): USDisplay {
    return this.display;
  }

  setDisplayMode(mode: UltrasoundDisplayModeName | number) {
    this.display.mode = typeof mode === 'number' ? mode : (DISPLAY_MODE_MAP[mode] ?? 0);
  }

  getDisplayMode(): UltrasoundDisplayModeName {
    const names: UltrasoundDisplayModeName[] = ['sono', 'anatomy', 'overlay', 'split'];
    return names[this.display.mode] ?? 'sono';
  }

  setDebugMode(mode: UltrasoundDebugModeName | number) {
    this.display.debugMode = typeof mode === 'number'
      ? Math.max(0, Math.min(9, Math.round(mode)))
      : (DEBUG_MODE_MAP[mode] ?? 0);
  }

  getDebugMode(): UltrasoundDebugModeName {
    return DEBUG_MODE_NAMES[this.display.debugMode] ?? 'off';
  }

  setTgc(tgc: number, bandsDb?: [number, number, number]) {
    const clamped = Math.min(1.6, Math.max(0.0, Number.isFinite(tgc) ? tgc : 0.69));
    this.sim.tgc = clamped;
    const anySim = this.sim as any;
    if (anySim.pTrans?.mat?.uniforms?.uTGC) {
      anySim.pTrans.mat.uniforms.uTGC.value = clamped;
    }
    if (bandsDb && typeof anySim.setThreeBandTgc === 'function') {
      anySim.setThreeBandTgc(bandsDb[0], bandsDb[1], bandsDb[2]);
    }
  }

  getTgc(): number {
    return this.sim.tgc;
  }

  setSri(enabledOrStrength: boolean | number) {
    if (typeof enabledOrStrength === 'boolean') {
      this.sriEnabled = enabledOrStrength;
      this.sriStrength = enabledOrStrength ? 1.0 : 0.0;
    } else {
      const s = Math.min(2.5, Math.max(0, Number.isFinite(enabledOrStrength) ? enabledOrStrength : 1));
      this.sriStrength = s;
      this.sriEnabled = s > 0.01;
    }
    const anySim = this.sim as any;
    if (typeof anySim.setSriStrength === 'function') {
      anySim.setSriStrength(this.sriStrength);
    } else if ('sriStrength' in anySim) {
      anySim.sriStrength = this.sriStrength;
    }
    if (anySim.pSri?.mat?.uniforms?.uSriStrength) {
      anySim.pSri.mat.uniforms.uSriStrength.value = this.sriStrength;
    }
  }

  getSri(): { enabled: boolean; strength: number } {
    return { enabled: this.sriEnabled, strength: this.sriStrength };
  }

  setSeed(seed: number) {
    if (!Number.isFinite(seed)) return;
    const anySim = this.sim as any;
    if (typeof anySim.setRandomSeed === 'function') {
      anySim.setRandomSeed(seed);
    }
    if (typeof this.display.setSeed === 'function') {
      this.display.setSeed(seed);
    } else if (this.display.mat?.uniforms?.uSeed) {
      this.display.mat.uniforms.uSeed.value = seed;
    }
  }

  applyContactMetrics(contact: ContactMetrics | null) {
    this.lastContact = contact;
    if (!contact) return;

    const coupling = Math.min(1, Math.max(0, contact.couplingQuality));
    const left = Math.min(1, Math.max(0, contact.leftContactFrac));
    const right = Math.min(1, Math.max(0, contact.rightContactFrac));
    const anySim = this.sim as any;
    if (typeof anySim.setCoupling === 'function') {
      anySim.setCoupling(left, right, coupling);
    } else {
      const common = this.sim.common as Record<string, { value: any }>;
      if (common.uCouplingQuality) common.uCouplingQuality.value = coupling;
      if (common.uCouplingLeft) common.uCouplingLeft.value = left;
      if (common.uCouplingRight) common.uCouplingRight.value = right;
      if (common.uCoupling) common.uCoupling.value = coupling;
    }
  }

  applyDeformationUniforms(deform: DeformationUniforms | null) {
    this.lastDeformUniforms = deform;
    if (!deform) return;
    const anySim = this.sim as any;
    const common = this.sim.common as Record<string, { value: any }>;
    if (typeof anySim.setDeformation === 'function') {
      anySim.setDeformation({
        enabled: deform.uDeformOn > 0.5,
        origin: deform.uDeformOrigin,
        dir: deform.uDeformDir,
        indentM: deform.uDeformIndent,
        radiusM: deform.uDeformRadius,
        veinCompress: deform.uVeinCompress,
        arteryPulse: deform.uArteryPulse,
      });
      if (common.uRespPhase) common.uRespPhase.value = deform.uRespPhase;
      return;
    }
    if (common.uDeformOn) common.uDeformOn.value = deform.uDeformOn;
    if (common.uDeformIndent) common.uDeformIndent.value = deform.uDeformIndent;
    if (common.uDeformRadius) common.uDeformRadius.value = deform.uDeformRadius;
    if (common.uVeinCompress) common.uVeinCompress.value = deform.uVeinCompress;
    if (common.uArteryPulse) common.uArteryPulse.value = deform.uArteryPulse;
    if (common.uRespPhase) common.uRespPhase.value = deform.uRespPhase;
    if (common.uDeformOrigin) {
      if (typeof common.uDeformOrigin.value?.set === 'function') {
        common.uDeformOrigin.value.set(...deform.uDeformOrigin);
      } else {
        common.uDeformOrigin.value = deform.uDeformOrigin;
      }
    }
    if (common.uDeformDir) {
      if (typeof common.uDeformDir.value?.set === 'function') {
        common.uDeformDir.value.set(...deform.uDeformDir);
      } else {
        common.uDeformDir.value = deform.uDeformDir;
      }
    }
  }

  updateUniforms(overrides: UltrasoundUniformOverrides) {
    if (overrides.contact !== undefined) this.applyContactMetrics(overrides.contact ?? null);
    if (overrides.deformation !== undefined) this.applyDeformationUniforms(overrides.deformation ?? null);
    if (overrides.tgc !== undefined || overrides.tgcBandsDb !== undefined) {
      this.setTgc(overrides.tgc ?? this.sim.tgc, overrides.tgcBandsDb);
    }
    if (overrides.sri !== undefined) this.setSri(overrides.sri);
    if (overrides.seed !== undefined) this.setSeed(overrides.seed);
    if (overrides.gainDb !== undefined) this.display.gain = overrides.gainDb;
    if (overrides.dynamicRangeDb !== undefined) this.display.dr = overrides.dynamicRangeDb;
    if (overrides.compoundMode !== undefined) this.sim.compoundMode = overrides.compoundMode;
    if (overrides.contourOverlayAlpha !== undefined && 'contourOverlayAlpha' in this.display) {
      (this.display as any).contourOverlayAlpha = overrides.contourOverlayAlpha;
    }
    if (overrides.elecNoiseOn !== undefined && 'elecNoiseOn' in this.display) {
      (this.display as any).elecNoiseOn = overrides.elecNoiseOn;
    }
  }

  applySimulationFrame(frame: SimulationFrame, deformUniforms?: DeformationUniforms | null) {
    this.lastFrame = frame;
    const tp = frame.transducerProfile;
    const nextProbe: ProbeSpec = {
      kind: tp.id === 'convex' ? 'convex' : 'linear',
      freq: tp.centreFrequencyMHz,
      radius: tp.radiusOfCurvatureM,
      thetaMax: tp.sectorHalfAngleRad,
      width: tp.apertureWidthM,
      depth: this.sim.probe?.depth ?? tp.defaultDepthM,
      focus: Math.min((this.sim.probe?.depth ?? tp.defaultDepthM) * 0.68, tp.transmitFocusM * 1.4),
    };
    this.sim.probe = nextProbe;
    this.display.dr = tp.dynamicRangeDb;

    this.applyContactMetrics(frame.contact);
    if (deformUniforms !== undefined) {
      this.applyDeformationUniforms(deformUniforms);
    }
    this.setSeed(frame.randomSeed);
  }

  renderFrame(
    renderer: THREE.WebGLRenderer,
    planeFrame: PlaneFrame,
    rect: { x: number; y: number; w: number; h: number },
    dpr: number,
    options?: {
      sliceChanged?: boolean;
      redrawDisplay?: boolean;
      timeSec?: number;
      simulationFrame?: SimulationFrame;
      deformation?: DeformationUniforms | null;
    },
  ) {
    if (options?.simulationFrame) {
      this.applySimulationFrame(options.simulationFrame, options.deformation);
    } else if (options?.deformation) {
      this.applyDeformationUniforms(options.deformation);
    }

    const sliceChanged = options?.sliceChanged ?? true;
    const tSec = options?.timeSec ?? (this.lastFrame ? this.lastFrame.physiologicalPhase.elapsedSimSec : 0);
    this.sim.run(renderer, planeFrame, tSec, sliceChanged);
    this.display.layout(rect.w, rect.h);
    this.display.renderCached(renderer, rect, dpr, options?.redrawDisplay ?? true);
  }

  getLastState() {
    return {
      frame: this.lastFrame,
      contact: this.lastContact,
      deformation: this.lastDeformUniforms,
      tgc: this.sim.tgc,
      sri: this.getSri(),
      debugMode: this.getDebugMode(),
      displayMode: this.getDisplayMode(),
    };
  }
}
