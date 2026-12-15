import type { RigidTransform3D, Vec3Tuple } from '../core/coordinateFrames';

/**
 * D1/D2 Device & Physical Marker Calibration Persistence + Invalidation.
 *
 * Keeps physical marker dimensions (`markerSizeM`, `markerSpacingM`) independently
 * calibrated from legacy 42 mm / 77 mm defaults, persists device extrinsics, and
 * invalidates phone-screen or printed-card calibrations whenever display zoom, DPR,
 * viewport size, or card CSS layout changes.
 */

export const LEGACY_UNSCALED_MARKER_SIZE_M = 0.042;
export const LEGACY_UNSCALED_MARKER_BASELINE_M = 0.077;

export type MarkerLayoutKind =
  | 'dual_card_phone_screen'
  | 'printed_accessory'
  | 'single_marker'
  | 'custom';

export type MarkerCalibrationSource =
  | 'measured_caliper'
  | 'printed_verified'
  | 'pivot_calibrated'
  | 'default_uncalibrated';

export interface DisplayLayoutContext {
  screenCssWidthPx?: number;
  screenCssHeightPx?: number;
  devicePixelRatio?: number;
  browserZoom?: number;
  cardCssWidthPx?: number;
  printedScalePercent?: number;
}

export interface MarkerPhysicalCalibration {
  calibrationRevision: number;
  deviceId: string;
  layoutKind: MarkerLayoutKind;
  /** Calibrated outer black square edge length in metres (independent of spacing). */
  markerSizeM: number;
  /** Calibrated center-to-center baseline spacing in metres (independent of markerSizeM). */
  markerSpacingM: number;
  /** Optional explicit per-marker center positions in MARKER_LOCAL frame (metres). */
  markerCentersM?: Record<number, Vec3Tuple>;
  /** Browser/display parameters captured during phone-screen calibration for zoom/layout invalidation. */
  displayContext?: DisplayLayoutContext;
  /** Rigid transform from MARKER_LOCAL into device body frame (PHONE_CAM or PHONE_IMU). */
  T_device_marker?: RigidTransform3D;
  /** Rigid transform from device frame into PROBE_FACE (from D3 pivot/axis calibration). */
  T_device_probe?: RigidTransform3D;
  /** Calibrated 3D contact tip offset in device frame (metres). */
  leverArmM: Vec3Tuple;
  calibrated: boolean;
  source: MarkerCalibrationSource;
  calibratedAtMs: number;
}

export interface MarkerCalibrationValidation {
  valid: boolean;
  reason?: string;
  requiresRecalibration: boolean;
}

export interface CalibrateMarkerDimensionsInput {
  deviceId: string;
  layoutKind: MarkerLayoutKind;
  /** Measured outer black edge length of each marker in millimetres. */
  measuredMarkerEdgeMm: number;
  /** Measured center-to-center spacing between dual/multi markers in millimetres (optional for single_marker). */
  measuredMarkerSpacingMm?: number;
  markerCentersM?: Record<number, Vec3Tuple>;
  displayContext?: DisplayLayoutContext;
  T_device_marker?: RigidTransform3D;
  T_device_probe?: RigidTransform3D;
  leverArmM?: Vec3Tuple;
  calibrationRevision?: number;
  calibratedAtMs?: number;
  source?: Exclude<MarkerCalibrationSource, 'default_uncalibrated'>;
}

export function createDefaultMarkerPhysicalCalibration(
  deviceId = 'default_device',
): MarkerPhysicalCalibration {
  return {
    calibrationRevision: 0,
    deviceId,
    layoutKind: 'dual_card_phone_screen',
    markerSizeM: LEGACY_UNSCALED_MARKER_SIZE_M,
    markerSpacingM: LEGACY_UNSCALED_MARKER_BASELINE_M,
    leverArmM: [0, -0.105, 0],
    calibrated: false,
    source: 'default_uncalibrated',
    calibratedAtMs: 0,
  };
}

export function calibrateMarkerPhysicalDimensions(
  input: CalibrateMarkerDimensionsInput,
): MarkerPhysicalCalibration {
  const edgeMm = input.measuredMarkerEdgeMm;
  if (!Number.isFinite(edgeMm) || edgeMm < 8 || edgeMm > 300) {
    throw new Error(`Invalid measuredMarkerEdgeMm=${edgeMm}: expected 8..300 mm`);
  }
  const markerSizeM = edgeMm * 0.001;

  let markerSpacingM = 0;
  if (input.layoutKind !== 'single_marker') {
    const spacingMm = input.measuredMarkerSpacingMm;
    if (spacingMm === undefined || !Number.isFinite(spacingMm) || spacingMm <= edgeMm * 1.02 || spacingMm > 600) {
      throw new Error(
        `Invalid measuredMarkerSpacingMm=${spacingMm}: must exceed edge (${edgeMm} mm) and be <= 600 mm`,
      );
    }
    markerSpacingM = spacingMm * 0.001;
  }

  return {
    calibrationRevision: input.calibrationRevision ?? 1,
    deviceId: input.deviceId || 'default_device',
    layoutKind: input.layoutKind,
    markerSizeM,
    markerSpacingM,
    markerCentersM: input.markerCentersM ? { ...input.markerCentersM } : undefined,
    displayContext: input.displayContext ? { ...input.displayContext } : undefined,
    T_device_marker: input.T_device_marker,
    T_device_probe: input.T_device_probe,
    leverArmM: input.leverArmM ? [...input.leverArmM] as Vec3Tuple : [0, -0.105, 0],
    calibrated: true,
    source:
      input.source ??
      (input.layoutKind === 'printed_accessory' ? 'printed_verified' : 'measured_caliper'),
    calibratedAtMs: input.calibratedAtMs ?? 0,
  };
}

/**
 * Validate calibrated marker physical geometry and invalidate whenever phone screen zoom,
 * DPR, card CSS size, or printed scale factor no longer matches the calibrated layout.
 */
export function validateMarkerPhysicalCalibration(
  cal: MarkerPhysicalCalibration | null | undefined,
  currentDisplayContext?: DisplayLayoutContext,
): MarkerCalibrationValidation {
  if (!cal) {
    return { valid: false, reason: 'missing_marker_calibration', requiresRecalibration: true };
  }
  if (!cal.calibrated || cal.source === 'default_uncalibrated') {
    return { valid: false, reason: 'uncalibrated_marker_dimensions', requiresRecalibration: true };
  }
  if (!Number.isFinite(cal.markerSizeM) || cal.markerSizeM < 0.008 || cal.markerSizeM > 0.30) {
    return { valid: false, reason: 'invalid_marker_size_m', requiresRecalibration: true };
  }
  if (
    cal.layoutKind !== 'single_marker' &&
    (!Number.isFinite(cal.markerSpacingM) || cal.markerSpacingM <= cal.markerSizeM * 1.02)
  ) {
    return { valid: false, reason: 'invalid_marker_spacing_m', requiresRecalibration: true };
  }

  if (currentDisplayContext && cal.displayContext) {
    const prev = cal.displayContext;
    if (
      prev.devicePixelRatio !== undefined &&
      currentDisplayContext.devicePixelRatio !== undefined &&
      Math.abs(prev.devicePixelRatio - currentDisplayContext.devicePixelRatio) > 0.02
    ) {
      return { valid: false, reason: 'device_pixel_ratio_changed', requiresRecalibration: true };
    }
    if (
      prev.browserZoom !== undefined &&
      currentDisplayContext.browserZoom !== undefined &&
      Math.abs(prev.browserZoom - currentDisplayContext.browserZoom) > 0.02
    ) {
      return { valid: false, reason: 'browser_zoom_changed', requiresRecalibration: true };
    }
    if (
      prev.cardCssWidthPx !== undefined &&
      currentDisplayContext.cardCssWidthPx !== undefined &&
      Math.abs(prev.cardCssWidthPx - currentDisplayContext.cardCssWidthPx) > 1.0
    ) {
      return { valid: false, reason: 'card_css_layout_changed', requiresRecalibration: true };
    }
    if (
      prev.screenCssWidthPx !== undefined &&
      currentDisplayContext.screenCssWidthPx !== undefined &&
      (Math.abs(prev.screenCssWidthPx - currentDisplayContext.screenCssWidthPx) > 2 ||
        Math.abs((prev.screenCssHeightPx ?? 0) - (currentDisplayContext.screenCssHeightPx ?? 0)) > 2)
    ) {
      return { valid: false, reason: 'screen_css_dimensions_changed', requiresRecalibration: true };
    }
    if (
      prev.printedScalePercent !== undefined &&
      currentDisplayContext.printedScalePercent !== undefined &&
      Math.abs(prev.printedScalePercent - currentDisplayContext.printedScalePercent) > 0.5
    ) {
      return { valid: false, reason: 'printed_scale_changed', requiresRecalibration: true };
    }
  }

  return { valid: true, requiresRecalibration: false };
}

/**
 * Invalidate an existing calibration record when layout/zoom changes so callers never silently
 * continue using stale physical scale.
 */
export function invalidateMarkerCalibrationOnLayoutChange(
  cal: MarkerPhysicalCalibration,
  reason = 'layout_or_zoom_changed',
): MarkerPhysicalCalibration {
  return {
    ...cal,
    calibrated: false,
    source: 'default_uncalibrated',
    calibrationRevision: cal.calibrationRevision + 1,
    displayContext: {
      ...cal.displayContext,
      cardCssWidthPx: cal.displayContext?.cardCssWidthPx,
    },
    deviceId: `${cal.deviceId}`,
  };
}

/**
 * Compute explicit physical scale error ratio when using wrong marker size (e.g. 42 mm assumed for 35 mm).
 * Z_estimated / Z_true = assumedSizeM / trueSizeM.
 */
export function computeMarkerDepthScaleError(assumedSizeM: number, trueSizeM: number): number {
  if (!(trueSizeM > 0) || !(assumedSizeM > 0)) return Number.NaN;
  return assumedSizeM / trueSizeM;
}

/* ------------------------------------------------------------------ Persistence */

const MARKER_CAL_STORAGE_PREFIX = 'sonobody.v4.markerCalibration.';

export function serializeMarkerCalibration(cal: MarkerPhysicalCalibration): string {
  return JSON.stringify(cal);
}

export function deserializeMarkerCalibration(raw: string): MarkerPhysicalCalibration | null {
  try {
    const parsed = JSON.parse(raw);
    if (
      !parsed ||
      typeof parsed.deviceId !== 'string' ||
      !Number.isFinite(parsed.markerSizeM) ||
      !Number.isFinite(parsed.markerSpacingM)
    ) {
      return null;
    }
    return parsed as MarkerPhysicalCalibration;
  } catch {
    return null;
  }
}

export function saveMarkerCalibrationToStorage(
  cal: MarkerPhysicalCalibration,
  storage: Pick<Storage, 'setItem'> | null | undefined =
    typeof localStorage !== 'undefined' ? localStorage : null,
): boolean {
  if (!storage) return false;
  try {
    storage.setItem(`${MARKER_CAL_STORAGE_PREFIX}${cal.deviceId}`, serializeMarkerCalibration(cal));
    return true;
  } catch {
    return false;
  }
}

export function loadMarkerCalibrationFromStorage(
  deviceId: string,
  storage: Pick<Storage, 'getItem'> | null | undefined =
    typeof localStorage !== 'undefined' ? localStorage : null,
): MarkerPhysicalCalibration | null {
  if (!storage) return null;
  try {
    const raw = storage.getItem(`${MARKER_CAL_STORAGE_PREFIX}${deviceId}`);
    return raw ? deserializeMarkerCalibration(raw) : null;
  } catch {
    return null;
  }
}
