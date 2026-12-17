import type { BodyRegionId } from '../core/contracts';
import type { PhysiologicalPhase } from '../core/simulationClock';

export interface PhysiologicalMotionToggles {
  respirationEnabled: boolean;
  cardiacPulseEnabled: boolean;
  veinCompressionEnabled: boolean;
}

export const DEFAULT_PHYSIOLOGICAL_TOGGLES: Readonly<PhysiologicalMotionToggles> = Object.freeze({
  respirationEnabled: true,
  cardiacPulseEnabled: true,
  veinCompressionEnabled: true,
});

export interface PhysiologicalMotionUniforms {
  uRespPhase: number;     // [0..1] smooth respiratory excursion when enabled, else 0
  uArteryPulse: number;   // [0..1] arterial systolic pulse wave when enabled, else 0
  uVeinCompress: number;  // [0..1] normalized vein compression ratio under probe indentation
}

export interface PhysiologicalMotionState {
  respirationCycle: number;        // [0, 1)
  respirationExcursion01: number;  // [0, 1], 0 = end-expiration, 1 = peak inspiration
  pleuralSlideMm: number;          // cyclic pleural sliding excursion (mm)
  chestWallLiftMm: number;         // subtle anterior chest/neck soft-tissue heave (mm)
  cardiacCycle: number;            // [0, 1)
  arterialPulse01: number;         // [0, 1] systolic arterial waveform (peak ~0.16)
  arterialRadialStrain: number;    // fractional radial expansion (~0..0.08)
  venousCollapse01: number;        // [0, 1) lumen AP collapse fraction under indentation
  venousRespirationMod: number;    // [-0.15..+0.15] intrathoracic pressure modulation on central veins
  toggles: PhysiologicalMotionToggles;
  uniforms: PhysiologicalMotionUniforms;
}

function wrapUnitCycle(c: number): number {
  if (!Number.isFinite(c)) return 0;
  return ((c % 1) + 1) % 1;
}

function clamp01(v: number): number {
  return Math.min(1, Math.max(0, Number.isFinite(v) ? v : 0));
}

/**
 * Smooth C^1 periodic respiratory waveform:
 *   0.00 -> 0 (end-expiration)
 *   0.45 -> 1 (peak inspiration)
 *   1.00 -> 0 (end-expiration)
 */
export function evaluateRespirationWaveform(cycle01: number): number {
  const u = wrapUnitCycle(cycle01);
  if (u <= 0.45) {
    const s = u / 0.45;
    return 0.5 - 0.5 * Math.cos(Math.PI * s);
  }
  const s = (u - 0.45) / 0.55;
  return 0.5 + 0.5 * Math.cos(Math.PI * s);
}

/**
 * Smooth periodic arterial pressure / radial distension waveform:
 *   - Rapid systolic upstroke peaking at cycle = 0.16
 *   - Dicrotic notch & secondary wave around cycle = 0.36..0.44
 *   - Smooth diastolic runoff returning to 0 baseline before next beat
 */
export function evaluateArterialPulseWaveform(cycle01: number): number {
  const u = wrapUnitCycle(cycle01);
  // Periodic Gaussian sum with smooth end-diastolic windowing so pulse(0) === pulse(1) === 0
  const gauss = (center: number, sigma: number) => {
    let d = u - center;
    if (d > 0.5) d -= 1;
    if (d < -0.5) d += 1;
    return Math.exp(-0.5 * (d / sigma) * (d / sigma));
  };
  const systole = 1.00 * gauss(0.16, 0.052);
  const dicrotic = 0.34 * gauss(0.37, 0.070);
  const runoff = 0.10 * gauss(0.55, 0.11);
  // Smooth plateau window = 1 across [0.06..0.90], smoothly dropping to 0 at 0 and 1
  const smooth = (a: number, b: number, x: number) => {
    const t = clamp01((x - a) / (b - a));
    return t * t * (3 - 2 * t);
  };
  const edgeWindow = smooth(0.0, 0.06, u) * (1 - smooth(0.88, 1.0, u));
  const raw = Math.max(0, (systole + dicrotic + runoff - 0.012) * edgeWindow);
  return clamp01(raw / 0.99);
}

/**
 * Geometric vein lumen collapse fraction [0..0.90] from indentation depth (metres).
 * Strictly 0 when indentationM <= 0 or vein compression is disabled.
 */
export function evaluateVenousCollapseFromIndentation(indentationM: number): number {
  if (!Number.isFinite(indentationM) || indentationM <= 0) return 0;
  const indentMm = indentationM * 1000;
  // Soft veins (IJV, femoral v., axillary v.) compress steeply over 2..10 mm
  const raw = 1 - Math.exp(-Math.pow(indentMm / 4.5, 1.55));
  return Math.min(0.90, Math.max(0, raw));
}

/**
 * Smooth periodic myocardial radial systolic thickening / inward wall strain curve [0..~0.18]:
 *   - 0 at end-diastole (phase = 0)
 *   - Rapid systolic contraction peaking near phase ~ 0.24 (~0.18 radial thickening)
 *   - Smooth relaxation through early diastolic filling back to 0 baseline before next beat
 */
export function cardiacWallStrain(phase: number): number {
  const u = wrapUnitCycle(phase);
  const gauss = (center: number, sigma: number) => {
    let d = u - center;
    if (d > 0.5) d -= 1;
    if (d < -0.5) d += 1;
    return Math.exp(-0.5 * (d / sigma) * (d / sigma));
  };
  const smooth = (a: number, b: number, x: number) => {
    const t = clamp01((x - a) / (b - a));
    return t * t * (3 - 2 * t);
  };
  const sysPeak = 1.00 * gauss(0.24, 0.085);
  const sysShoulder = 0.26 * gauss(0.36, 0.065);
  const edgeWindow = smooth(0.02, 0.10, u) * (1 - smooth(0.56, 0.78, u));
  const raw = Math.max(0, (sysPeak + sysShoulder - 0.01) * edgeWindow);
  return 0.18 * clamp01(raw / 0.995);
}

function visceralRegionScale(region: string): number {
  const r = region.trim().toLowerCase();
  if (r === 'head_face' || r === 'lower_limb' || r === 'upper_limb') return 0;
  if (r === 'neck_bp' || r === 'neck') return 0.25;
  if (r === 'spine_pain' || r === 'spine') return 0.18;
  if (r === 'hip' || r === 'pelvis') return 0.07;
  return 1.0; // thorax_abd / abdomen / thorax / default
}

/**
 * Craniocaudal (-Y) and anteroposterior (+Z) visceral excursion (m) across the respiratory cycle:
 * ~14 mm caudal descent (-0.014 m) and subtle ~2.8 mm anterior bulge (+0.0028 m) at peak inspiration (phase = 0.45).
 */
export function visceralExcursionM(phase: number, region: string): { dyM: number; dzM: number } {
  const scale = visceralRegionScale(region);
  const resp = evaluateRespirationWaveform(phase);
  const w = resp * scale;
  if (w <= 0) return { dyM: 0, dzM: 0 };
  return {
    dyM: -0.014 * w,
    dzM: 0.0028 * w,
  };
}

function regionRespirationScale(regionId?: BodyRegionId): { slideMm: number; liftMm: number; venousMod: number } {
  switch (regionId) {
    case 'thorax_abd':
      return { slideMm: 3.4, liftMm: 1.4, venousMod: 0.10 };
    case 'neck_bp':
      return { slideMm: 2.2, liftMm: 0.85, venousMod: 0.14 }; // IJV / subclavian respiratory variation
    case 'spine_pain':
      return { slideMm: 0.6, liftMm: 0.25, venousMod: 0.02 };
    case 'hip':
      return { slideMm: 0.35, liftMm: 0.15, venousMod: 0.05 };
    case 'head_face':
    case 'lower_limb':
    case 'upper_limb':
      return { slideMm: 0.1, liftMm: 0.05, venousMod: 0.03 };
    default:
      return { slideMm: 2.2, liftMm: 0.9, venousMod: 0.10 };
  }
}

export function computePhysiologicalMotion(
  phase: PhysiologicalPhase,
  toggles: Partial<PhysiologicalMotionToggles> = {},
  indentationM = 0,
  regionId?: BodyRegionId,
): PhysiologicalMotionState {
  const mergedToggles: PhysiologicalMotionToggles = {
    respirationEnabled: toggles.respirationEnabled ?? DEFAULT_PHYSIOLOGICAL_TOGGLES.respirationEnabled,
    cardiacPulseEnabled: toggles.cardiacPulseEnabled ?? DEFAULT_PHYSIOLOGICAL_TOGGLES.cardiacPulseEnabled,
    veinCompressionEnabled: toggles.veinCompressionEnabled ?? DEFAULT_PHYSIOLOGICAL_TOGGLES.veinCompressionEnabled,
  };

  const respCycle = wrapUnitCycle(phase.respirationCycle);
  const cardCycle = wrapUnitCycle(phase.cardiacCycle);
  const regScale = regionRespirationScale(regionId);

  const respExc = mergedToggles.respirationEnabled ? evaluateRespirationWaveform(respCycle) : 0;
  const pleuralSlideMm = mergedToggles.respirationEnabled ? respExc * regScale.slideMm : 0;
  const chestWallLiftMm = mergedToggles.respirationEnabled ? respExc * regScale.liftMm : 0;
  const venousRespMod = mergedToggles.respirationEnabled ? (0.5 - respExc) * 2 * regScale.venousMod : 0;

  const artPulse = mergedToggles.cardiacPulseEnabled ? evaluateArterialPulseWaveform(cardCycle) : 0;
  const arterialRadialStrain = artPulse * 0.08;

  const venousCollapse = mergedToggles.veinCompressionEnabled
    ? evaluateVenousCollapseFromIndentation(indentationM)
    : 0;

  return {
    respirationCycle: respCycle,
    respirationExcursion01: respExc,
    pleuralSlideMm,
    chestWallLiftMm,
    cardiacCycle: cardCycle,
    arterialPulse01: artPulse,
    arterialRadialStrain,
    venousCollapse01: venousCollapse,
    venousRespirationMod: venousRespMod,
    toggles: mergedToggles,
    uniforms: {
      uRespPhase: respExc,
      uArteryPulse: artPulse,
      uVeinCompress: venousCollapse,
    },
  };
}
