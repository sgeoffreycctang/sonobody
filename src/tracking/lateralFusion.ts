import * as THREE from 'three';
import type { BodyRegionId } from '../core/contracts';
import type { Point2D } from './headProjection';

export type ArucoEdgeState = 'frontal' | 'edge_on' | 'single' | 'lost';

export interface MarkerEdgeQuality {
  state: ArucoEdgeState;
  confidence: number;
  areaRatio: number;
  minAspect: number;
}

export interface CalDistanceBounds {
  minDistM: number;
  maxDistM: number;
  modelDistM: number;
}

export interface TwoPointCalValidation {
  valid: boolean;
  distM: number;
  code?: 'INVALID_COORDS' | 'TOO_CLOSE' | 'TOO_FAR';
  reason?: string;
}

export const REGION_CAL_DISTANCE_BOUNDS: Record<BodyRegionId, CalDistanceBounds> = {
  head_face: { minDistM: 0.06, maxDistM: 0.17, modelDistM: 0.1415 },
  neck_bp: { minDistM: 0.09, maxDistM: 0.30, modelDistM: 0.1847 },
  hip: { minDistM: 0.07, maxDistM: 0.28, modelDistM: 0.1608 },
  thorax_abd: { minDistM: 0.14, maxDistM: 0.48, modelDistM: 0.3130 },
  spine_pain: { minDistM: 0.05, maxDistM: 0.22, modelDistM: 0.1089 },
  lower_limb: { minDistM: 0.18, maxDistM: 0.55, modelDistM: 0.3656 },
  upper_limb: { minDistM: 0.12, maxDistM: 0.42, modelDistM: 0.2603 },
};

function clamp(v: number, lo: number, hi: number): number {
  return v < lo ? lo : v > hi ? hi : v;
}

export function polygonAreaPx2(corners: readonly Point2D[]): number {
  if (corners.length < 3) return 0;
  let sum = 0;
  for (let i = 0; i < corners.length; i++) {
    const a = corners[i];
    const b = corners[(i + 1) % corners.length];
    sum += a.x * b.y - b.x * a.y;
  }
  return Math.abs(sum) * 0.5;
}

/**
 * Assess ArUco fiducial geometric quality to detect edge-on grazing incidence before extrapolation breaks down.
 * Ramps confidence linearly across `[0.14, 0.48]` so oblique `55°–77.5°` lateral detections stay usable
 * instead of hitting a hard cut at `0.35`. Thresholds below `0.21` (`> ~78°`) remain classified as `'edge_on'`
 * (preserving the `0.20` grazing carry-over contract).
 */
export function assessMarkerEdgeQuality(
  markers: ReadonlyArray<{ id: number; corners: readonly Point2D[]; area?: number }>,
  expectedFrontalAreaPx2?: number,
): MarkerEdgeQuality {
  if (!markers.length) {
    return { state: 'lost', confidence: 0, areaRatio: 0, minAspect: 0 };
  }

  let bestArea = 0;
  let bestAspect = 0;
  for (const m of markers) {
    const area = typeof m.area === 'number' && m.area > 0 ? m.area : polygonAreaPx2(m.corners);
    if (area > bestArea) bestArea = area;
    if (m.corners.length >= 4) {
      let minE = Infinity;
      let maxE = 0;
      for (let i = 0; i < 4; i++) {
        const a = m.corners[i];
        const b = m.corners[(i + 1) % 4];
        const e = Math.hypot(b.x - a.x, b.y - a.y);
        if (e < minE) minE = e;
        if (e > maxE) maxE = e;
      }
      const asp = maxE > 1e-3 ? minE / maxE : 0;
      if (asp > bestAspect) bestAspect = asp;
    }
  }

  const areaRatio = expectedFrontalAreaPx2 && expectedFrontalAreaPx2 > 16
    ? clamp(bestArea / expectedFrontalAreaPx2, 0, 1.5)
    : clamp(bestAspect, 0, 1.0);
  const metric = Math.min(areaRatio, bestAspect);
  const rampConf = (m: number): number => clamp(0.14 + ((m - 0.14) / (0.48 - 0.14)) * (0.48 - 0.14), 0.14, 0.48);

  if (metric < 0.21) {
    return {
      state: 'edge_on',
      confidence: metric < 0.14 ? clamp(metric, 0.05, 0.14) : rampConf(metric),
      areaRatio,
      minAspect: bestAspect,
    };
  }

  if (metric < 0.35) {
    return {
      state: 'single',
      confidence: rampConf(metric),
      areaRatio,
      minAspect: bestAspect,
    };
  }

  if (markers.length === 1) {
    return {
      state: 'single',
      confidence: clamp(Math.max(areaRatio * 0.5, rampConf(Math.min(metric, 0.48))), 0.20, 0.48),
      areaRatio,
      minAspect: bestAspect,
    };
  }

  return {
    state: 'frontal',
    confidence: clamp(0.62 + 0.38 * Math.min(1, areaRatio), 0.62, 1.0),
    areaRatio,
    minAspect: bestAspect,
  };
}

/**
 * Determine if phone orientation shifted enough (> thresholdDeg) to invalidate any previously learned
 * anterior-grip hand-to-tip pixel offset before switching to side-of-face scanning.
 */
export function shouldResetLearnedHandOffset(
  qPrev: THREE.Quaternion | null | undefined,
  qNow: THREE.Quaternion | null | undefined,
  thresholdDeg = 35,
): boolean {
  if (!qPrev || !qNow) return false;
  const dot = Math.min(1, Math.abs(qPrev.dot(qNow)));
  const angleDeg = 2 * Math.acos(dot) * (180 / Math.PI);
  return angleDeg > thresholdDeg;
}

export interface ImuCarrySnapshot {
  tipPx: Point2D;
  qImu: THREE.Quaternion;
  handAnchorPx: Point2D | null;
  handOffsetVec: { x: number; y: number } | null;
  tsMs: number;
}

/**
 * Maintains the last good frontal marker-to-tip pose + IMU orientation so when ArUco turns edge-on
 * against the side of the face, the tip is carried smoothly via delta quaternion + hand anchor rather
 * than wildly extrapolated from a grazing quad.
 */
export class ImuArucoCarryOver {
  private snap: ImuCarrySnapshot | null = null;
  private leverPx = 28;
  private readonly maxHoldMs: number;
  private readonly handCoupledMaxHoldMs: number;
  private lastCarryConfidence = 0;

  constructor(maxHoldMs = 2500, handCoupledMaxHoldMs = 30000) {
    this.maxHoldMs = maxHoldMs;
    this.handCoupledMaxHoldMs = handCoupledMaxHoldMs;
  }

  reset(): void {
    this.snap = null;
    this.lastCarryConfidence = 0;
  }

  hasSnapshot(): boolean {
    return this.snap !== null;
  }

  getLastCarryConfidence(): number {
    return this.lastCarryConfidence;
  }

  updateFromFrontalMarker(params: {
    tipPx: Point2D;
    qImu: THREE.Quaternion;
    handAnchorPx?: Point2D | null;
    nowMs: number;
    pxPerMeter?: number;
  }): void {
    const handAnchor = params.handAnchorPx ? { ...params.handAnchorPx } : null;
    const off = handAnchor
      ? { x: params.tipPx.x - handAnchor.x, y: params.tipPx.y - handAnchor.y }
      : null;
    if (params.pxPerMeter && params.pxPerMeter > 40) {
      this.leverPx = clamp(params.pxPerMeter * 0.045, 12, 64);
    }
    this.snap = {
      tipPx: { ...params.tipPx },
      qImu: params.qImu.clone().normalize(),
      handAnchorPx: handAnchor,
      handOffsetVec: off,
      tsMs: params.nowMs,
    };
    this.lastCarryConfidence = 1.0;
  }

  carryTip(params: {
    qNow: THREE.Quaternion;
    handAnchorPx?: Point2D | null;
    nowMs: number;
    maxHoldMs?: number;
    selfieMirror?: boolean;
  }): Point2D | null {
    if (!this.snap) {
      this.lastCarryConfidence = 0;
      return null;
    }
    const dtMs = Math.max(0, params.nowMs - this.snap.tsMs);
    const hasLiveHand = !!params.handAnchorPx;
    const maxHold = params.maxHoldMs ?? (hasLiveHand ? this.handCoupledMaxHoldMs : this.maxHoldMs);
    if (dtMs > maxHold) {
      this.lastCarryConfidence = 0;
      return null;
    }

    const frac = clamp(dtMs / Math.max(1, maxHold), 0, 1);
    this.lastCarryConfidence = hasLiveHand
      ? clamp(0.92 * (1 - 0.72 * frac), 0.20, 0.92)
      : clamp(0.85 * (1 - 0.88 * frac), 0.10, 0.85);

    const qInv = this.snap.qImu.clone().invert();
    const qDelta = params.qNow.clone().normalize().multiply(qInv).normalize();

    if (params.selfieMirror !== undefined) {
      const s = params.selfieMirror ? -1 : 1;
      if (params.handAnchorPx && this.snap.handOffsetVec) {
        // Map screen offset (ox, oy) -> Earth ENU (s*ox, 0, -oy), rotate by qDelta, project back to (s*v.x, -v.z)
        const vOff = new THREE.Vector3(
          s * this.snap.handOffsetVec.x,
          0,
          -this.snap.handOffsetVec.y,
        ).applyQuaternion(qDelta);
        return {
          x: params.handAnchorPx.x + s * vOff.x,
          y: params.handAnchorPx.y - vOff.z,
        };
      }
      const lever0 = new THREE.Vector3(0, 0, -this.leverPx);
      const lever1 = lever0.clone().applyQuaternion(qDelta);
      return {
        x: this.snap.tipPx.x + (s * (lever1.x - lever0.x)) * 0.5,
        y: this.snap.tipPx.y + (-(lever1.z - lever0.z)) * 0.5,
      };
    }

    if (params.handAnchorPx && this.snap.handOffsetVec) {
      const vOff = new THREE.Vector3(this.snap.handOffsetVec.x, this.snap.handOffsetVec.y, 0).applyQuaternion(qDelta);
      return {
        x: params.handAnchorPx.x + vOff.x,
        y: params.handAnchorPx.y + vOff.y,
      };
    }

    // Without live hand anchor, apply subtle rotated probe-lever offset relative to reference orientation
    const lever0 = new THREE.Vector3(0, this.leverPx, 0);
    const lever1 = lever0.clone().applyQuaternion(qDelta);
    return {
      x: this.snap.tipPx.x + (lever1.x - lever0.x) * 0.5,
      y: this.snap.tipPx.y + (lever1.y - lever0.y) * 0.5,
    };
  }
}

/**
 * Validate 2-point anatomical calibration separation against clinical adult bounds per body region.
 */
export function validateTwoPointCalibration(
  region: BodyRegionId,
  p1: readonly [number, number, number] | null | undefined,
  p2: readonly [number, number, number] | null | undefined,
): TwoPointCalValidation {
  if (!p1 || !p2 || p1.length < 3 || p2.length < 3) {
    return { valid: false, distM: 0, code: 'INVALID_COORDS', reason: 'Missing calibration tap coordinates.' };
  }
  for (let i = 0; i < 3; i++) {
    if (!Number.isFinite(p1[i]) || !Number.isFinite(p2[i])) {
      return { valid: false, distM: 0, code: 'INVALID_COORDS', reason: 'Non-finite calibration coordinates.' };
    }
  }
  const distM = Math.hypot(p2[0] - p1[0], p2[1] - p1[1], p2[2] - p1[2]);
  const bounds = REGION_CAL_DISTANCE_BOUNDS[region] ?? { minDistM: 0.05, maxDistM: 0.60, modelDistM: 0.16 };
  if (distM < bounds.minDistM) {
    return {
      valid: false,
      distM,
      code: 'TOO_CLOSE',
      reason: `Calibration taps too close (${(distM * 100).toFixed(1)} cm < ${(bounds.minDistM * 100).toFixed(0)} cm min) — repeat Tap 1 → Tap 2.`,
    };
  }
  if (distM > bounds.maxDistM) {
    return {
      valid: false,
      distM,
      code: 'TOO_FAR',
      reason: `Calibration taps too far (${(distM * 100).toFixed(1)} cm > ${(bounds.maxDistM * 100).toFixed(0)} cm max) — repeat Tap 1 → Tap 2.`,
    };
  }
  return { valid: true, distM };
}
