import type { ProbeKind, TransducerProfile } from '../core/contracts';
import type { Metres } from '../core/units';

export const TRANSDUCER_PROFILES_VERSION = '4.0.0' as const;
export const DEFAULT_SOUND_SPEED_M_S = 1540;
export const FWHM_PER_SIGMA = 2.3548200450309493; // 2 * sqrt(2 * ln(2))

export interface LegacyProbeSpec {
  kind: 'convex' | 'linear';
  freq: number;      // MHz
  radius: number;    // m (convex)
  thetaMax: number;  // half-FOV rad (convex)
  width: number;     // m (linear footprint)
  depth: number;     // m
  focus: number;     // m
}

export const TRANSDUCER_PROFILES: Readonly<Record<ProbeKind, TransducerProfile>> = Object.freeze({
  convex: Object.freeze({
    id: 'convex',
    label: 'C5-2 Curvilinear (2–5 MHz)',
    centreFrequencyMHz: 4.0,
    fractionalBandwidth: 0.62,
    elementPitchM: 0.00039,
    elementCount: 128,
    apertureWidthM: 0.050,
    radiusOfCurvatureM: 0.050,
    sectorHalfAngleRad: 0.50,
    transmitFocusM: 0.042,
    receiveFNumber: 1.95,
    elevationFocusM: 0.045,
    elevationApertureM: 0.010,
    pulseCycles: 1.8,
    steeringAnglesDeg: [-11, -5.5, 0, 5.5, 11],
    apodisation: 'hann',
    dynamicRangeDb: 60,
    defaultDepthM: 0.065,
  }),
  linear: Object.freeze({
    id: 'linear',
    label: 'L12-5 Linear Array (6–13 MHz)',
    centreFrequencyMHz: 10.0,
    fractionalBandwidth: 0.66,
    elementPitchM: 0.00030,
    elementCount: 160,
    apertureWidthM: 0.048,
    radiusOfCurvatureM: 0,
    sectorHalfAngleRad: 0,
    transmitFocusM: 0.022,
    receiveFNumber: 3.25,
    elevationFocusM: 0.024,
    elevationApertureM: 0.006,
    pulseCycles: 2.0,
    steeringAnglesDeg: [-14, -7, 0, 7, 14],
    apodisation: 'hann',
    dynamicRangeDb: 60,
    defaultDepthM: 0.045,
  }),
  hockey: Object.freeze({
    id: 'hockey',
    label: 'L15-7 Hockey-Stick (13 MHz)',
    centreFrequencyMHz: 13.0,
    fractionalBandwidth: 0.70,
    elementPitchM: 0.00020,
    elementCount: 160,
    apertureWidthM: 0.032,
    radiusOfCurvatureM: 0,
    sectorHalfAngleRad: 0,
    transmitFocusM: 0.016,
    receiveFNumber: 2.90,
    elevationFocusM: 0.018,
    elevationApertureM: 0.0045,
    pulseCycles: 2.0,
    steeringAnglesDeg: [-14, -7, 0, 7, 14],
    apodisation: 'hann',
    dynamicRangeDb: 60,
    defaultDepthM: 0.032,
  }),
});

export function getTransducerProfile(kind: ProbeKind): TransducerProfile {
  return TRANSDUCER_PROFILES[kind];
}

export function inferProbeKindFromSpec(spec: LegacyProbeSpec): ProbeKind {
  if (spec.kind === 'convex') return 'convex';
  return (spec.freq > 11.5 || spec.width < 0.04) ? 'hockey' : 'linear';
}

export function profileFromProbeSpec(spec: LegacyProbeSpec): TransducerProfile {
  const kind = inferProbeKindFromSpec(spec);
  const base = TRANSDUCER_PROFILES[kind];
  return {
    ...base,
    centreFrequencyMHz: spec.freq,
    radiusOfCurvatureM: spec.kind === 'convex' ? spec.radius : 0,
    sectorHalfAngleRad: spec.kind === 'convex' ? spec.thetaMax : 0,
    apertureWidthM: spec.width,
    defaultDepthM: spec.depth,
    transmitFocusM: spec.focus,
  };
}

export function profileToProbeSpec(profile: TransducerProfile): LegacyProbeSpec {
  return {
    kind: profile.radiusOfCurvatureM > 0 ? 'convex' : 'linear',
    freq: profile.centreFrequencyMHz,
    radius: profile.radiusOfCurvatureM,
    thetaMax: profile.sectorHalfAngleRad,
    width: profile.apertureWidthM,
    depth: profile.defaultDepthM,
    focus: profile.transmitFocusM,
  };
}

export function wavelengthM(freqMHz: number, speedOfSoundM_s = DEFAULT_SOUND_SPEED_M_S): Metres {
  return speedOfSoundM_s / (Math.max(0.5, freqMHz) * 1e6);
}

/** Axial pulse envelope Gaussian sigma (m) consistent with fractional bandwidth & wavelength. */
export function axialSigmaM(profile: TransducerProfile, speedOfSoundM_s = DEFAULT_SOUND_SPEED_M_S): Metres {
  const lam = wavelengthM(profile.centreFrequencyMHz, speedOfSoundM_s);
  const bw = Math.max(0.25, Math.min(1.2, profile.fractionalBandwidth));
  return (0.2145 * lam) / bw;
}

export function axialFwhmM(profile: TransducerProfile, speedOfSoundM_s = DEFAULT_SOUND_SPEED_M_S): Metres {
  return FWHM_PER_SIGMA * axialSigmaM(profile, speedOfSoundM_s);
}

/**
 * Diffraction-limited focal lateral Gaussian sigma (m) combining Rayleigh/Airy
 * diffraction (`1.02 * lambda * F#`) with finite array element pitch sampling (`elementPitchM`).
 */
export function focalLateralSigmaM(profile: TransducerProfile, speedOfSoundM_s = DEFAULT_SOUND_SPEED_M_S): Metres {
  const lam = wavelengthM(profile.centreFrequencyMHz, speedOfSoundM_s);
  const fwhmDiff = 1.02 * lam * profile.receiveFNumber;
  const sigDiff = fwhmDiff / FWHM_PER_SIGMA;
  const pitchFactor = profile.radiusOfCurvatureM > 0 ? 0.90 : 1.10;
  const sigPitch = pitchFactor * profile.elementPitchM;
  return Math.hypot(sigDiff, sigPitch);
}

/**
 * Effective depth-of-field / Rayleigh range (m) derived from wavelength, F#,
 * array curvature, and active focal distance.
 */
export function rayleighRangeM(
  profile: TransducerProfile,
  focusOverrideM?: Metres,
  speedOfSoundM_s = DEFAULT_SOUND_SPEED_M_S,
): Metres {
  const focus = Math.max(0.004, focusOverrideM ?? profile.transmitFocusM);
  const lam = wavelengthM(profile.centreFrequencyMHz, speedOfSoundM_s);
  const scaleFactor = profile.radiusOfCurvatureM > 0 ? 22.0 : 10.8;
  const baseRayleigh = scaleFactor * lam * profile.receiveFNumber * profile.receiveFNumber;
  const focusRatio = focus / Math.max(profile.transmitFocusM, 0.004);
  return Math.max(0.004, baseRayleigh * focusRatio);
}

/** Depth-dependent lateral PSF sigma (m) at range `depthM` (m). */
export function latSigmaM(
  profile: TransducerProfile,
  depthM: Metres,
  focusOverrideM?: Metres,
  speedOfSoundM_s = DEFAULT_SOUND_SPEED_M_S,
): Metres {
  const focus = Math.max(0.004, focusOverrideM ?? profile.transmitFocusM);
  const sig0 = focalLateralSigmaM(profile, speedOfSoundM_s);
  const zR = rayleighRangeM(profile, focus, speedOfSoundM_s);
  const dz = depthM - focus;
  return sig0 * Math.sqrt(1 + (dz / zR) * (dz / zR));
}

export function latFwhmM(
  profile: TransducerProfile,
  depthM: Metres,
  focusOverrideM?: Metres,
  speedOfSoundM_s = DEFAULT_SOUND_SPEED_M_S,
): Metres {
  return FWHM_PER_SIGMA * latSigmaM(profile, depthM, focusOverrideM, speedOfSoundM_s);
}

/** Out-of-plane elevational slice thickness sigma (m) from lens aperture & elevation focus. */
export function elevationSigmaM(
  profile: TransducerProfile,
  depthM: Metres,
  speedOfSoundM_s = DEFAULT_SOUND_SPEED_M_S,
): Metres {
  const lam = wavelengthM(profile.centreFrequencyMHz, speedOfSoundM_s);
  const elevFNum = profile.elevationFocusM / Math.max(profile.elevationApertureM, 0.001);
  const sig0 = (1.02 * lam * elevFNum) / FWHM_PER_SIGMA;
  const zRElev = Math.max(0.008, 0.75 * profile.elevationFocusM);
  const dz = depthM - profile.elevationFocusM;
  return sig0 * Math.sqrt(1 + (dz / zRElev) * (dz / zRElev));
}

/** Half-offset `dE` (m) for the 3-slice elevational partial-volume blend. */
export function elevationSliceOffsetM(profile: TransducerProfile): Metres {
  const sigFocus = elevationSigmaM(profile, profile.transmitFocusM);
  if (profile.radiusOfCurvatureM > 0) return Math.min(0.0012, Math.max(0.00075, sigFocus * 1.15));
  if (profile.centreFrequencyMHz > 11.5) return Math.min(0.00050, Math.max(0.00034, sigFocus * 1.10));
  return Math.min(0.00062, Math.max(0.00042, sigFocus * 1.10));
}

/** Sub-resolution scatterer lattice cell size (mm) locked to acoustic wavelength. */
export function scatterCellMm(profile: TransducerProfile, speedOfSoundM_s = DEFAULT_SOUND_SPEED_M_S): number {
  const lamMm = wavelengthM(profile.centreFrequencyMHz, speedOfSoundM_s) * 1000;
  if (profile.radiusOfCurvatureM > 0) return Math.min(0.26, Math.max(0.18, lamMm * 0.57));
  return Math.min(0.15, Math.max(0.085, lamMm * 0.78));
}
