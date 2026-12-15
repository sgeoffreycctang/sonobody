/**
 * SI & clinical unit helpers for SonoBody v4.0.
 *
 * Internal spatial geometry, transforms, and distances ALWAYS use metres (m),
 * durations ALWAYS use monotonic milliseconds (ms) or seconds (s), angles use
 * radians internally (degrees at UI/CLI display boundaries), and ultrasound
 * acoustic attenuation coefficients follow the linear power-law convention:
 *   alpha(f) = alpha0_dB_cm_MHz * frequencyMHz   [dB / cm]
 * at a documented reference frequency of 1.0 MHz.
 */

export type Metres = number;
export type Millimetres = number;
export type Radians = number;
export type Degrees = number;
export type Milliseconds = number;
export type Seconds = number;
export type Megahertz = number;
export type Decibels = number;
export type DbPerCmMHz = number;
export type RaylsMKS_MRayl = number;

export const MM_PER_M = 1000;
export const M_PER_MM = 0.001;
export const CM_PER_M = 100;
export const DEG_TO_RAD = Math.PI / 180;
export const RAD_TO_DEG = 180 / Math.PI;
export const DEFAULT_SPEED_OF_SOUND_M_S = 1540;

export function mToMm(m: Metres): Millimetres {
  return m * MM_PER_M;
}

export function mmToM(mm: Millimetres): Metres {
  return mm * M_PER_MM;
}

export function degToRad(deg: Degrees): Radians {
  return deg * DEG_TO_RAD;
}

export function radToDeg(rad: Radians): Degrees {
  return rad * RAD_TO_DEG;
}

export function wrapAngleDeg(deg: Degrees): Degrees {
  let d = ((deg + 180) % 360 + 360) % 360 - 180;
  return d === -180 ? 180 : d;
}

/** Frequency-dependent attenuation in dB/cm from a dB/(cm·MHz) coefficient. */
export function attenuationDbPerCm(alphaCoeff: DbPerCmMHz, freqMHz: Megahertz): Decibels {
  return Math.max(0, alphaCoeff) * Math.max(0.1, freqMHz);
}

/** Amplitude transmission factor over one-way path `distCm` cm. */
export function oneWayAttenuationLinear(alphaCoeff: DbPerCmMHz, freqMHz: Megahertz, distCm: number): number {
  const db = attenuationDbPerCm(alphaCoeff, freqMHz) * Math.max(0, distCm);
  return Math.pow(10, -db / 20);
}

export function clampFinite(v: number, lo: number, hi: number, fallback = lo): number {
  if (!Number.isFinite(v)) return fallback;
  return Math.min(hi, Math.max(lo, v));
}

export function isFiniteTuple3(v: readonly number[]): v is [number, number, number] {
  return v.length >= 3 && Number.isFinite(v[0]) && Number.isFinite(v[1]) && Number.isFinite(v[2]);
}
