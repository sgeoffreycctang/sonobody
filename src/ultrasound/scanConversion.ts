import type { TransducerProfile } from '../core/contracts';
import type { Metres } from '../core/units';

/**
 * Polar & linear scan conversion geometry and viewport layout transforms (v4.0).
 * Matches `planeToBeam`, `pxToPlane`, `planeToCss`, and `beamFromPlaneSteered`.
 */

export interface ScanLayout {
  w: number;
  h: number;
  pxPerM: number;
  vTop: Metres;
  padTop: number;
}

export interface PlaneRect {
  uMin: Metres;
  uMax: Metres;
  vTop: Metres;
  vBot: Metres;
}

export function planeExtents(profile: TransducerProfile, depthM = profile.defaultDepthM): {
  uMin: Metres; uMax: Metres; vMin: Metres; vMax: Metres;
} {
  if (profile.radiusOfCurvatureM > 0) {
    const r0 = profile.radiusOfCurvatureM;
    const th = profile.sectorHalfAngleRad;
    const uMax = (r0 + depthM) * Math.sin(th);
    return {
      uMin: -uMax,
      uMax,
      vMin: r0 * Math.cos(th) - r0 - 0.001,
      vMax: depthM + 0.001,
    };
  }
  return {
    uMin: -profile.apertureWidthM / 2 - 0.001,
    uMax: profile.apertureWidthM / 2 + 0.001,
    vMin: -0.001,
    vMax: depthM + 0.001,
  };
}

export function planeRect(profile: TransducerProfile, depthM = profile.defaultDepthM): PlaneRect {
  const ext = planeExtents(profile, depthM);
  const vTop = profile.radiusOfCurvatureM > 0
    ? profile.radiusOfCurvatureM * Math.cos(profile.sectorHalfAngleRad) - profile.radiusOfCurvatureM
    : 0;
  return { uMin: ext.uMin, uMax: ext.uMax, vTop, vBot: depthM };
}

/** Map scan-plane `(u, v)` metres to unsteered beam coordinates `(s, t)` in `[0, 1]` and `inside` boolean. */
export function planeToBeam(
  uM: Metres,
  vM: Metres,
  profile: TransducerProfile,
  depthM = profile.defaultDepthM,
): { s: number; t: number; inside: boolean } {
  let s: number;
  let t: number;
  if (profile.radiusOfCurvatureM > 0) {
    const r0 = profile.radiusOfCurvatureM;
    const th = Math.atan2(uM, vM + r0);
    const rr = Math.hypot(uM, vM + r0) - r0;
    s = th / (2 * profile.sectorHalfAngleRad) + 0.5;
    t = rr / depthM;
  } else {
    s = uM / profile.apertureWidthM + 0.5;
    t = vM / depthM;
  }
  const inside = s >= 0 && s <= 1 && t >= 0 && t <= 1;
  return { s, t, inside };
}

/** Map beam coordinates `(s, rangeM)` at steering angle `steerRad` back to scan-plane `(u, v)` metres. */
export function beamToPlane(
  s: number,
  rangeM: Metres,
  profile: TransducerProfile,
  steerRad = 0,
): { uM: Metres; vM: Metres } {
  if (profile.radiusOfCurvatureM > 0) {
    const r0 = profile.radiusOfCurvatureM;
    const th0 = (s - 0.5) * 2 * profile.sectorHalfAngleRad;
    const psi = th0 + steerRad;
    return {
      uM: r0 * Math.sin(th0) + rangeM * Math.sin(psi),
      vM: r0 * Math.cos(th0) - r0 + rangeM * Math.cos(psi),
    };
  }
  return {
    uM: (s - 0.5) * profile.apertureWidthM + rangeM * Math.sin(steerRad),
    vM: rangeM * Math.cos(steerRad),
  };
}

export function computeViewportLayout(
  viewW: number,
  viewH: number,
  profile: TransducerProfile,
  depthM = profile.defaultDepthM,
  padX = 34,
  minTop = 34,
  padBot = 52,
): ScanLayout {
  const rect = planeRect(profile, depthM);
  const uRange = rect.uMax - rect.uMin;
  const vRange = rect.vBot - rect.vTop;
  const pxPerM = Math.min((viewW - 2 * padX) / uRange, (viewH - minTop - padBot) / vRange);
  const imgH = vRange * pxPerM;
  const padTop = minTop + Math.max(0, (viewH - minTop - padBot - imgH) * 0.28);
  return { w: viewW, h: viewH, pxPerM, vTop: rect.vTop, padTop };
}

/** CSS top-left pixel coordinates `(x, y)` -> scan-plane `(uM, vM)` metres. */
export function pxToPlaneCss(pxX: number, pxY: number, layout: ScanLayout): { uM: Metres; vM: Metres } {
  return {
    uM: (pxX - 0.5 * layout.w) / layout.pxPerM,
    vM: layout.vTop + (pxY - layout.padTop) / layout.pxPerM,
  };
}

/** Scan-plane `(uM, vM)` metres -> CSS top-left pixel coordinates `(x, y)`. */
export function planeToCss(uM: Metres, vM: Metres, layout: ScanLayout): { x: number; y: number } {
  return {
    x: 0.5 * layout.w + uM * layout.pxPerM,
    y: layout.padTop + (vM - layout.vTop) * layout.pxPerM,
  };
}

/** Bilinear sampling of a beam-space `[width x height]` grid at normalized `(s, t) in [0, 1]`. */
export function bilinearSampleBeam(
  grid: ArrayLike<number>,
  width: number,
  height: number,
  s: number,
  t: number,
): number {
  const fx = Math.min(width - 1, Math.max(0, s * (width - 1)));
  const fy = Math.min(height - 1, Math.max(0, t * (height - 1)));
  const x0 = Math.floor(fx), y0 = Math.floor(fy);
  const x1 = Math.min(width - 1, x0 + 1), y1 = Math.min(height - 1, y0 + 1);
  const tx = fx - x0, ty = fy - y0;
  const v00 = grid[y0 * width + x0];
  const v10 = grid[y0 * width + x1];
  const v01 = grid[y1 * width + x0];
  const v11 = grid[y1 * width + x1];
  return (v00 * (1 - tx) + v10 * tx) * (1 - ty) + (v01 * (1 - tx) + v11 * tx) * ty;
}
