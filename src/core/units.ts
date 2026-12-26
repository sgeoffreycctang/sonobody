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
