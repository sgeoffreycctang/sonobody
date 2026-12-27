import type { BodyRegionId, SonoPrimitiveType } from '../core/contracts';
import {
  buildImmutableTissueTable,
  resolvePrimitiveType,
  TISSUE_TABLE_W,
  type ImmutableTissueTable,
  type StructureMeta,
} from './tissueProperties';

/**
 * Continuous whole-body anatomical pod streaming, X=0 symmetric regional classification,
 * adjacent-region prefetch hinting, hysteresis boundary handoff, and LRU residency tracking.
 */

export interface RegionBoundingVolume {
  region: BodyRegionId;
  label: string;
  /** Symmetric lateral extent from midline X = 0 (m). */
  xAbsMax: number;
  yMin: number;
  yMax: number;
  zMin: number;
  zMax: number;
  priority: number;
  adjacentRegions: readonly BodyRegionId[];
}

export interface PrefetchHint {
  region: BodyRegionId;
  reason:
    | 'c2_c3_cervicocranial_junction'
    | 'clavicle_t1_thoracic_inlet'
    | 'axilla_arm_junction'
    | 'l1_umbilicus_pelvic_junction'
    | 'inguinal_midthigh_junction'
    | 'adjacent_corridor';
  distanceM: number;
  /** Urgency in [0, 1], higher when closer to or already overlapping the adjacent region. */
  urgency: number;
}

export interface PodResidencyEntry<TPod = unknown> {
  region: BodyRegionId;
  state: 'unloaded' | 'loading' | 'loaded' | 'error';
  loadedAtMs: number;
  lastUsedMs: number;
  byteEstimate?: number;
  pod?: TPod;
  error?: string;
}

export interface StreamUpdateResult {
  rawRegion: BodyRegionId;
  activeRegion: BodyRegionId;
  switched: boolean;
  previousRegion: BodyRegionId;
  boundaryMarginM: number;
  prefetchHints: PrefetchHint[];
  prefetchQueue: BodyRegionId[];
  evictionCandidates: BodyRegionId[];
}

export interface WholeBodyStreamOptions {
  initialRegion?: BodyRegionId;
  /** Hysteresis deadband across regional boundaries (m) preventing scan-line oscillation. */
  hysteresisM?: number;
  /** Distance from an adjacent boundary within which background prefetch starts (m). */
  prefetchMarginM?: number;
  /** Maximum resident anatomical pods kept warm in memory at once. */
  maxResidentPods?: number;
}

export const DEFAULT_STREAM_HYSTERESIS_M = 0.020;
export const DEFAULT_PREFETCH_MARGIN_M = 0.065;
export const DEFAULT_MAX_RESIDENT_PODS = 4;

/**
 * X=0-symmetric whole-body regional bounding volumes calibrated across all 6 anatomical pods:
 *   head_face (+Y cranial >= 0.488)
 *   neck_bp (0.355..0.488 + bilateral lateral axillary arm pocket)
 *   thorax_abd (0.005..0.375)
 *   spine_pain (-0.220..0.040, posterior Z < -0.035, |X| <= 0.16)
 *   hip (-0.270..0.005 anterior/pelvic/inguinal)
 *   lower_limb (<= -0.270)
 */
export const WHOLE_BODY_REGION_BOUNDS: Record<BodyRegionId, RegionBoundingVolume> = {
  head_face: {
    region: 'head_face',
    label: 'Head, Face & Cranial Vault',
    xAbsMax: 0.24,
    yMin: 0.488,
    yMax: 0.760,
    zMin: -0.180,
    zMax: 0.180,
    priority: 2,
    adjacentRegions: ['neck_bp'],
  },
  neck_bp: {
    region: 'neck_bp',
    label: 'Neck, Brachial Plexus & Axilla',
    xAbsMax: 0.42,
    yMin: 0.355,
    yMax: 0.488,
    zMin: -0.160,
    zMax: 0.160,
    priority: 2,
    adjacentRegions: ['head_face', 'thorax_abd', 'upper_limb'],
  },
  thorax_abd: {
    region: 'thorax_abd',
    label: 'Thorax, Abdomen & Diaphragm',
    xAbsMax: 0.34,
    yMin: 0.005,
    yMax: 0.375,
    zMin: -0.220,
    zMax: 0.220,
    priority: 1,
    adjacentRegions: ['neck_bp', 'spine_pain', 'hip'],
  },
  spine_pain: {
    region: 'spine_pain',
    label: 'Lumbar & Sacral Neuraxial Spine',
    xAbsMax: 0.16,
    yMin: -0.220,
    yMax: 0.040,
    zMin: -0.240,
    zMax: -0.035,
    priority: 3,
    adjacentRegions: ['thorax_abd', 'hip', 'lower_limb'],
  },
  hip: {
    region: 'hip',
    label: 'Pelvis, Inguinal & Hip',
    xAbsMax: 0.36,
    yMin: -0.270,
    yMax: 0.005,
    zMin: -0.220,
    zMax: 0.220,
    priority: 1,
    adjacentRegions: ['thorax_abd', 'spine_pain', 'lower_limb'],
  },
  lower_limb: {
    region: 'lower_limb',
    label: 'Lower Extremity',
    xAbsMax: 0.32,
    yMin: -1.060,
    yMax: -0.270,
    zMin: -0.200,
    zMax: 0.200,
    priority: 1,
    adjacentRegions: ['hip', 'spine_pain'],
  },
  upper_limb: {
    region: 'upper_limb',
    label: 'Upper Extremity, Elbow, Forearm & Hand',
    xAbsMax: 0.39,
    yMin: -0.340,
    yMax: 0.360,
    zMin: -0.180,
    zMax: 0.180,
    priority: 2,
    adjacentRegions: ['neck_bp'],
  },
};

export const WHOLE_BODY_REGION_IDS: readonly BodyRegionId[] = [
  'head_face',
  'neck_bp',
  'thorax_abd',
  'spine_pain',
  'hip',
  'lower_limb',
  'upper_limb',
];

function clamp01(v: number): number {
  return Math.min(1, Math.max(0, v));
}

function isBilateralAxillaryPocket(x: number, y: number, z: number): boolean {
  const ax = Math.abs(x);
  return ax >= 0.145 && ax <= 0.42 && y >= 0.270 && y < 0.365 && z >= -0.095 && z <= 0.125;
}

function isUpperLimbCorridor(x: number, y: number): boolean {
  const ax = Math.abs(x);
  return ax >= 0.175 && y >= -0.340 && y < 0.320;
}

function isPosteriorSpineCorridor(x: number, y: number, z: number): boolean {
  const ax = Math.abs(x);
  return ax <= 0.160 && y >= -0.220 && y <= 0.035 && z < -0.045 && z >= -0.240;
}

/**
 * Symmetric (|x|) regional classifier across the entire body coordinate frame.
 */
export function classifyWholeBodyRegion(x: number, y: number, z: number): BodyRegionId {
  if (y >= 0.488) return 'head_face';
  if (y >= 0.355 || isBilateralAxillaryPocket(x, y, z)) return 'neck_bp';
  if (isUpperLimbCorridor(x, y)) return 'upper_limb';
  if (isPosteriorSpineCorridor(x, y, z)) return 'spine_pain';
  if (y >= 0.005) return 'thorax_abd';
  if (y >= -0.270) {
    if (Math.abs(x) <= 0.160 && y >= -0.220 && z < -0.035) return 'spine_pain';
    return 'hip';
  }
  return 'lower_limb';
}

/**
 * Signed distance inside a region's primary active partition (m).
 * Positive when inside the region; negative when outside across the nearest transition boundary.
 */
export function regionBoundarySignedMarginM(region: BodyRegionId, x: number, y: number, z: number): number {
  const ax = Math.abs(x);
  switch (region) {
    case 'head_face':
      return y - 0.488;
    case 'neck_bp': {
      const top = 0.488 - y;
      const botTrunk = y - 0.355;
      if (ax >= 0.145) {
        const axillaY = Math.min(y - 0.270, 0.365 - y);
        const axillaX = ax - 0.145;
        const axillaMargin = Math.min(axillaY, axillaX);
        return Math.min(top, Math.max(botTrunk, axillaMargin));
      }
      return Math.min(top, botTrunk);
    }
    case 'thorax_abd': {
      const top = 0.355 - y;
      const bot = y - 0.005;
      const spineCut = (ax <= 0.160 && z < -0.045)
        ? Math.max(y - 0.035, z + 0.045, ax - 0.160)
        : 1.0;
      const axillaCut = (ax >= 0.145 && y >= 0.270 && y < 0.365 && z >= -0.095 && z <= 0.125)
        ? -Math.min(ax - 0.145, 0.365 - y, y - 0.270)
        : 1.0;
      const armCut = (ax >= 0.175 && y >= 0.005 && y < 0.320) ? -(ax - 0.175) : 1.0;
      return Math.min(top, bot, spineCut, axillaCut, armCut);
    }
    case 'spine_pain': {
      const topY = (z < -0.045 ? 0.035 : 0.005) - y;
      const botY = y - (-0.220);
      const sideX = 0.160 - ax;
      const antZ = (y >= 0.005 ? -0.045 : -0.035) - z;
      return Math.min(topY, botY, sideX, antZ);
    }
    case 'hip': {
      const topY = 0.005 - y;
      const botY = y - (-0.270);
      if (ax <= 0.160 && y >= -0.220 && z < -0.035) {
        return -Math.min(0.160 - ax, -0.035 - z, y - (-0.220));
      }
      if (ax >= 0.175 && y >= -0.270 && y < 0.005) {
        return -(ax - 0.175);
      }
      return Math.min(topY, botY);
    }
    case 'lower_limb':
      return -0.270 - y;
    case 'upper_limb':
      return Math.min(ax - 0.175, 0.320 - y, y - (-0.340));
  }
}

export class WholeBodyStreamManager<TPod = unknown> {
  private activeRegion: BodyRegionId;
  private readonly hysteresisM: number;
  private readonly prefetchMarginM: number;
  private maxResidentPods: number;
  private readonly residency = new Map<BodyRegionId, PodResidencyEntry<TPod>>();
  private readonly inFlightPrefetches = new Map<BodyRegionId, Promise<TPod | undefined>>();
  private readonly pinnedRegions = new Set<BodyRegionId>();
  private lastProbeWorld: [number, number, number] | null = null;
  private clockSeq = 1;

  constructor(options: WholeBodyStreamOptions = {}) {
    this.activeRegion = options.initialRegion ?? 'neck_bp';
    this.hysteresisM = Math.max(0.002, options.hysteresisM ?? DEFAULT_STREAM_HYSTERESIS_M);
    this.prefetchMarginM = Math.max(this.hysteresisM, options.prefetchMarginM ?? DEFAULT_PREFETCH_MARGIN_M);
    this.maxResidentPods = Math.max(2, Math.round(options.maxResidentPods ?? DEFAULT_MAX_RESIDENT_PODS));
    for (const region of WHOLE_BODY_REGION_IDS) {
      this.residency.set(region, {
        region,
        state: 'unloaded',
        loadedAtMs: 0,
        lastUsedMs: 0,
      });
    }
  }

  private nextTimestampMs(): number {
    return Date.now() * 1000 + (this.clockSeq++);
  }

  getActiveRegion(): BodyRegionId {
    return this.activeRegion;
  }

  getHysteresisM(): number {
    return this.hysteresisM;
  }

  getPrefetchMarginM(): number {
    return this.prefetchMarginM;
  }

  setMaxResidentPods(limit: number) {
    this.maxResidentPods = Math.max(2, Math.round(limit));
  }

  pinRegion(region: BodyRegionId, pinned = true) {
    if (pinned) this.pinnedRegions.add(region);
    else this.pinnedRegions.delete(region);
  }

  /**
   * Explicit region switch (e.g., preset load or region selector) bypassing boundary hysteresis.
   */
  setActiveRegion(region: BodyRegionId): BodyRegionId {
    this.activeRegion = region;
    const entry = this.residency.get(region);
    if (entry) {
      entry.lastUsedMs = this.nextTimestampMs();
    }
    return this.activeRegion;
  }

  markPodLoading(region: BodyRegionId) {
    const entry = this.residency.get(region);
    if (!entry) return;
    entry.state = 'loading';
    entry.lastUsedMs = this.nextTimestampMs();
    entry.error = undefined;
  }

  markPodLoaded(region: BodyRegionId, pod?: TPod, byteEstimate?: number) {
    const entry = this.residency.get(region);
    if (!entry) return;
    const now = this.nextTimestampMs();
    entry.state = 'loaded';
    entry.loadedAtMs = now;
    entry.lastUsedMs = now;
    entry.pod = pod;
    entry.byteEstimate = byteEstimate;
    entry.error = undefined;
  }

  markPodUnloaded(region: BodyRegionId) {
    const entry = this.residency.get(region);
    if (!entry) return;
    entry.state = 'unloaded';
    entry.pod = undefined;
    entry.loadedAtMs = 0;
    entry.byteEstimate = undefined;
    entry.error = undefined;
  }

  /** Mark a previously resident pod as evicted from GPU/JS memory. */
  markEvicted(region: BodyRegionId): void {
    if (this.activeRegion === region || this.pinnedRegions.has(region)) return;
    this.inFlightPrefetches.delete(region);
    this.markPodUnloaded(region);
  }

  markPodError(region: BodyRegionId, error: string) {
    const entry = this.residency.get(region);
    if (!entry) return;
    entry.state = 'error';
    entry.error = error;
  }

  getResidency(region: BodyRegionId): PodResidencyEntry<TPod> | undefined {
    const e = this.residency.get(region);
    return e ? { ...e } : undefined;
  }

  getAllResidencies(): PodResidencyEntry<TPod>[] {
    return WHOLE_BODY_REGION_IDS.map((r) => ({ ...this.residency.get(r)! }));
  }

  getLoadedRegions(): BodyRegionId[] {
    return WHOLE_BODY_REGION_IDS.filter((r) => this.residency.get(r)?.state === 'loaded');
  }

  /**
   * Deduplicated background prefetch scheduler for an adjacent pod.
   */
  requestPrefetch(
    region: BodyRegionId,
    loader: (region: BodyRegionId) => Promise<TPod>,
    byteEstimate?: number,
  ): Promise<TPod | undefined> {
    const cur = this.residency.get(region);
    if (cur?.state === 'loaded') {
      cur.lastUsedMs = this.nextTimestampMs();
      return Promise.resolve(cur.pod);
    }
    const existing = this.inFlightPrefetches.get(region);
    if (existing) return existing;

    this.markPodLoading(region);
    const p = loader(region)
      .then((pod) => {
        this.markPodLoaded(region, pod, byteEstimate);
        this.inFlightPrefetches.delete(region);
        return pod;
      })
      .catch((err) => {
        this.markPodError(region, err instanceof Error ? err.message : String(err));
        this.inFlightPrefetches.delete(region);
        return undefined;
      });
    this.inFlightPrefetches.set(region, p);
    return p;
  }

  /**
   * Compute prioritized adjacent-region prefetch hints based on bilateral anatomical landmarks.
   */
  getPrefetchHints(x: number, y: number, z: number, currentRegion: BodyRegionId = this.activeRegion): PrefetchHint[] {
    const ax = Math.abs(x);
    const hints = new Map<BodyRegionId, PrefetchHint>();
    const addHint = (
      region: BodyRegionId,
      reason: PrefetchHint['reason'],
      distanceM: number,
    ) => {
      if (region === currentRegion) return;
      if (distanceM > this.prefetchMarginM) return;
      const urgency = clamp01(1 - Math.max(0, distanceM) / this.prefetchMarginM);
      const prev = hints.get(region);
      if (!prev || urgency > prev.urgency) {
        hints.set(region, { region, reason, distanceM: Math.max(0, distanceM), urgency });
      }
    };

    // 1. C2/C3 cervicocranial junction (y ~ 0.488)
    const dC2 = Math.abs(y - 0.488);
    if (currentRegion === 'neck_bp' || y < 0.488) {
      addHint('head_face', 'c2_c3_cervicocranial_junction', Math.max(0, 0.488 - y));
    }
    if (currentRegion === 'head_face' || y >= 0.488) {
      addHint('neck_bp', 'c2_c3_cervicocranial_junction', Math.max(0, y - 0.488));
    }
    if (dC2 <= this.prefetchMarginM) {
      addHint(currentRegion === 'head_face' ? 'neck_bp' : 'head_face', 'c2_c3_cervicocranial_junction', dC2);
    }

    // 2. Clavicle / T1 thoracic inlet & lateral axilla (y ~ 0.355 or lateral upper trunk)
    const dClav = Math.abs(y - 0.355);
    if (currentRegion === 'neck_bp') {
      const distToTrunk = y >= 0.355 ? (y - 0.355) : Math.max(0, 0.145 - ax);
      addHint('thorax_abd', 'clavicle_t1_thoracic_inlet', distToTrunk);
    } else if (currentRegion === 'thorax_abd') {
      const distY = Math.max(0, 0.355 - y);
      const distAx = (y >= 0.25 && y <= 0.38 && z >= -0.10 && z <= 0.13)
        ? Math.max(0, 0.145 - ax)
        : Number.POSITIVE_INFINITY;
      addHint('neck_bp', 'clavicle_t1_thoracic_inlet', Math.min(distY, distAx, dClav));
    }

    // 2b. Axillary / humeral neck_bp <-> upper_limb junction (|x| ~ 0.145..0.220, y in [-0.34, 0.36])
    if (currentRegion === 'neck_bp') {
      const distLat = Math.max(0, 0.175 - ax);
      const distVert = Math.max(0, y - 0.34);
      addHint('upper_limb', 'axilla_arm_junction', Math.hypot(distLat, distVert));
    } else if (currentRegion === 'upper_limb') {
      const distVert = Math.max(0, 0.25 - y);
      const distMed = Math.max(0, ax - 0.22);
      addHint('neck_bp', 'axilla_arm_junction', Math.hypot(distVert, distMed));
    }

    // 3. L1 / umbilicus thoracolumbar-pelvic junction (y ~ 0.005..0.040) & spine/hip AP border
    if (currentRegion === 'thorax_abd') {
      const dSpineY = Math.max(0, y - 0.035);
      const dSpineZ = Math.max(0, z + 0.045);
      const dSpineX = Math.max(0, ax - 0.160);
      addHint('spine_pain', 'l1_umbilicus_pelvic_junction', Math.hypot(dSpineX, dSpineY, dSpineZ));
      addHint('hip', 'l1_umbilicus_pelvic_junction', Math.max(0, y - 0.005));
    } else if (currentRegion === 'spine_pain') {
      addHint('thorax_abd', 'l1_umbilicus_pelvic_junction', Math.max(0, 0.035 - y));
      const dHipZ = Math.max(0, -0.035 - z);
      const dHipX = Math.max(0, 0.160 - ax);
      const dHipY = Math.max(0, y - (-0.220));
      addHint('hip', 'l1_umbilicus_pelvic_junction', Math.min(dHipZ, dHipX, dHipY));
      addHint('lower_limb', 'inguinal_midthigh_junction', Math.max(0, y - (-0.220)));
    } else if (currentRegion === 'hip') {
      addHint('thorax_abd', 'l1_umbilicus_pelvic_junction', Math.max(0, 0.005 - y));
      const dSpineX = Math.max(0, ax - 0.160);
      const dSpineZ = Math.max(0, z + 0.035);
      const dSpineY = Math.max(0, -0.220 - y);
      addHint('spine_pain', 'l1_umbilicus_pelvic_junction', Math.hypot(dSpineX, dSpineY, dSpineZ));
      addHint('lower_limb', 'inguinal_midthigh_junction', Math.max(0, y - (-0.270)));
    } else if (currentRegion === 'lower_limb') {
      addHint('hip', 'inguinal_midthigh_junction', Math.max(0, -0.270 - y));
      if (ax <= 0.22 && z < 0.0) {
        addHint('spine_pain', 'inguinal_midthigh_junction', Math.max(0, -0.220 - y));
      }
    }

    return Array.from(hints.values()).sort((a, b) => b.urgency - a.urgency || a.distanceM - b.distanceM);
  }

  /**
   * Compute LRU eviction candidates among currently loaded pods when exceeding maxResidentPods,
   * never evicting activeRegion, pinnedRegions, or protectedQueue regions.
   */
  getEvictionCandidates(protectedQueue: readonly BodyRegionId[] = []): BodyRegionId[] {
    const loaded = WHOLE_BODY_REGION_IDS.filter((r) => this.residency.get(r)?.state === 'loaded');
    if (loaded.length <= this.maxResidentPods) return [];
    const protectedSet = new Set<BodyRegionId>([
      this.activeRegion,
      ...this.pinnedRegions,
      ...protectedQueue,
    ]);
    const evictable = loaded
      .filter((r) => !protectedSet.has(r))
      .sort((a, b) => (this.residency.get(a)?.lastUsedMs ?? 0) - (this.residency.get(b)?.lastUsedMs ?? 0));
    const excess = loaded.length - this.maxResidentPods;
    return evictable.slice(0, Math.max(0, excess));
  }

  /**
   * Update continuous probe world coordinate with hysteresis boundary detection,
   * returning active region, transition flag, prefetch queue, and LRU eviction candidates.
   */
  updateProbePosition(x: number, y: number, z: number): StreamUpdateResult {
    this.lastProbeWorld = [x, y, z];
    const rawRegion = classifyWholeBodyRegion(x, y, z);
    const previousRegion = this.activeRegion;
    const currentMargin = regionBoundarySignedMarginM(this.activeRegion, x, y, z);

    let switched = false;
    if (rawRegion !== this.activeRegion) {
      const candidateMargin = regionBoundarySignedMarginM(rawRegion, x, y, z);
      // Handoff occurs smoothly only once the probe has penetrated >= hysteresisM past the active region edge
      if (currentMargin <= -this.hysteresisM && candidateMargin >= this.hysteresisM * 0.75) {
        this.activeRegion = rawRegion;
        switched = true;
      }
    }

    const activeEntry = this.residency.get(this.activeRegion);
    if (activeEntry && activeEntry.state === 'loaded') {
      activeEntry.lastUsedMs = this.nextTimestampMs();
    }

    const prefetchHints = this.getPrefetchHints(x, y, z, this.activeRegion);
    const prefetchQueue = prefetchHints
      .map((h) => h.region)
      .filter((r) => {
        const s = this.residency.get(r)?.state;
        return s !== 'loaded' && s !== 'loading';
      });
    const evictionCandidates = this.getEvictionCandidates(prefetchHints.map((h) => h.region));

    return {
      rawRegion,
      activeRegion: this.activeRegion,
      switched,
      previousRegion,
      boundaryMarginM: regionBoundarySignedMarginM(this.activeRegion, x, y, z),
      prefetchHints,
      prefetchQueue,
      evictionCandidates,
    };
  }

  getLastProbeWorld(): [number, number, number] | null {
    return this.lastProbeWorld ? [...this.lastProbeWorld] : null;
  }
}

/* ------------------------------------------- ARCH-3D Multi-Pod Active Window */

export const DEFAULT_ACTIVE_POD_SEAM_MARGIN_M = 0.015;
export const MAX_ACTIVE_PODS = 3;

export const POD_SEAM_ADJACENCY: ReadonlyArray<readonly [BodyRegionId, BodyRegionId]> = Object.freeze([
  ['head_face', 'neck_bp'],
  ['neck_bp', 'upper_limb'],
  ['neck_bp', 'thorax_abd'],
  ['thorax_abd', 'spine_pain'],
  ['thorax_abd', 'hip'],
  ['spine_pain', 'hip'],
  ['hip', 'lower_limb'],
]);

export interface ScanPlaneAABBWorldM {
  min: [number, number, number];
  max: [number, number, number];
}

interface SeamCorridorBox {
  a: BodyRegionId;
  b: BodyRegionId;
  xAbsMin: number;
  xAbsMax: number;
  yMin: number;
  yMax: number;
  zMin: number;
  zMax: number;
}

const POD_SEAM_CORRIDORS: readonly SeamCorridorBox[] = Object.freeze([
  { a: 'head_face', b: 'neck_bp', xAbsMin: 0, xAbsMax: 0.24, yMin: 0.488, yMax: 0.488, zMin: -0.160, zMax: 0.160 },
  { a: 'neck_bp', b: 'upper_limb', xAbsMin: 0.175, xAbsMax: 0.42, yMin: 0.270, yMax: 0.365, zMin: -0.160, zMax: 0.160 },
  { a: 'neck_bp', b: 'thorax_abd', xAbsMin: 0, xAbsMax: 0.34, yMin: 0.355, yMax: 0.375, zMin: -0.160, zMax: 0.160 },
  { a: 'thorax_abd', b: 'spine_pain', xAbsMin: 0, xAbsMax: 0.160, yMin: 0.005, yMax: 0.040, zMin: -0.220, zMax: -0.035 },
  { a: 'thorax_abd', b: 'hip', xAbsMin: 0, xAbsMax: 0.34, yMin: 0.005, yMax: 0.005, zMin: -0.220, zMax: 0.220 },
  { a: 'spine_pain', b: 'hip', xAbsMin: 0, xAbsMax: 0.160, yMin: -0.220, yMax: 0.005, zMin: -0.220, zMax: -0.035 },
  { a: 'hip', b: 'lower_limb', xAbsMin: 0, xAbsMax: 0.32, yMin: -0.270, yMax: -0.270, zMin: -0.200, zMax: 0.200 },
]);

function intervalDist(aMin: number, aMax: number, bMin: number, bMax: number): number {
  if (aMax < bMin) return bMin - aMax;
  if (bMax < aMin) return aMin - bMax;
  return 0;
}

function aabbDistToSeamCorridorM(aabb: ScanPlaneAABBWorldM, box: SeamCorridorBox): number {
  const minAbsX = (aabb.min[0] <= 0 && aabb.max[0] >= 0)
    ? 0
    : Math.min(Math.abs(aabb.min[0]), Math.abs(aabb.max[0]));
  const maxAbsX = Math.max(Math.abs(aabb.min[0]), Math.abs(aabb.max[0]));
  const dx = intervalDist(minAbsX, maxAbsX, box.xAbsMin, box.xAbsMax);
  const dy = intervalDist(aabb.min[1], aabb.max[1], box.yMin, box.yMax);
  const dz = intervalDist(aabb.min[2], aabb.max[2], box.zMin, box.zMax);
  return Math.hypot(dx, dy, dz);
}

/**
 * Compute world-space AABB of the 2D scan plane rectangle (without ±8 mm elevation inflation,
 * because `DEFAULT_ACTIVE_POD_SEAM_MARGIN_M = 0.015` already covers the elevation slab).
 */
export function computeScanPlaneAABBWorldM(frame: {
  origin: { x: number; y: number; z: number };
  lat: { x: number; y: number; z: number };
  depth: { x: number; y: number; z: number };
  uMin: number;
  uMax: number;
  vMin: number;
  vMax: number;
}): ScanPlaneAABBWorldM {
  let minX = Infinity, minY = Infinity, minZ = Infinity;
  let maxX = -Infinity, maxY = -Infinity, maxZ = -Infinity;
  const us = [frame.uMin, frame.uMax];
  const vs = [frame.vMin, frame.vMax];
  for (const u of us) {
    for (const v of vs) {
      const px = frame.origin.x + frame.lat.x * u + frame.depth.x * v;
      const py = frame.origin.y + frame.lat.y * u + frame.depth.y * v;
      const pz = frame.origin.z + frame.lat.z * u + frame.depth.z * v;
      if (px < minX) minX = px;
      if (py < minY) minY = py;
      if (pz < minZ) minZ = pz;
      if (px > maxX) maxX = px;
      if (py > maxY) maxY = py;
      if (pz > maxZ) maxZ = pz;
    }
  }
  return { min: [minX, minY, minZ], max: [maxX, maxY, maxZ] };
}

/**
 * Resolve the active multi-pod window (1..3 pods).
 * `primaryRegion` is always index 0; adjacent neighbor(s) are included iff `scanPlaneAABBWorldM`
 * comes within `seamMarginM` (default 15 mm) of the shared partition boundary corridor.
 */
export function resolveActivePodWindow(
  primaryRegion: BodyRegionId,
  scanPlaneAABBWorldM: ScanPlaneAABBWorldM,
  seamMarginM = DEFAULT_ACTIVE_POD_SEAM_MARGIN_M,
): BodyRegionId[] {
  const margin = Math.max(0, seamMarginM);
  const candidates: Array<{ region: BodyRegionId; dist: number; order: number }> = [];

  for (const box of POD_SEAM_CORRIDORS) {
    let neighbor: BodyRegionId | null = null;
    if (box.a === primaryRegion) neighbor = box.b;
    else if (box.b === primaryRegion) neighbor = box.a;
    if (!neighbor) continue;

    // Cross-check neighbor's outer WHOLE_BODY_REGION_BOUNDS so degenerate boxes stay safe
    const nb = WHOLE_BODY_REGION_BOUNDS[neighbor];
    const minAbsX = (scanPlaneAABBWorldM.min[0] <= 0 && scanPlaneAABBWorldM.max[0] >= 0)
      ? 0
      : Math.min(Math.abs(scanPlaneAABBWorldM.min[0]), Math.abs(scanPlaneAABBWorldM.max[0]));
    const maxAbsX = Math.max(Math.abs(scanPlaneAABBWorldM.min[0]), Math.abs(scanPlaneAABBWorldM.max[0]));
    const boundsDist = Math.hypot(
      intervalDist(minAbsX, maxAbsX, 0, nb.xAbsMax),
      intervalDist(scanPlaneAABBWorldM.min[1], scanPlaneAABBWorldM.max[1], nb.yMin, nb.yMax),
      intervalDist(scanPlaneAABBWorldM.min[2], scanPlaneAABBWorldM.max[2], nb.zMin, nb.zMax),
    );
    const dist = Math.max(aabbDistToSeamCorridorM(scanPlaneAABBWorldM, box), boundsDist);
    if (dist <= margin) {
      candidates.push({
        region: neighbor,
        dist,
        order: WHOLE_BODY_REGION_IDS.indexOf(neighbor),
      });
    }
  }

  candidates.sort((x, y) => x.dist - y.dist || x.order - y.order);
  const out: BodyRegionId[] = [primaryRegion];
  for (const c of candidates) {
    if (out.length >= MAX_ACTIVE_PODS) break;
    if (!out.includes(c.region)) out.push(c.region);
  }
  return out;
}

const LEGACY_MASTER_ALIASES: Record<string, string> = {
  fn: 'femoral_n',
  fa: 'femoral_a',
  fv: 'femoral_v',
  saphenous: 'saphenous_n',
  fn_l: 'femoral_n_l',
  fa_l: 'femoral_a_l',
  fv_l: 'femoral_v_l',
  saphenous_l: 'saphenous_n_l',
};

/**
 * Canonical cross-pod deduplication key that strictly preserves `_l` / `_r` laterality
 * and normalizes legacy cross-pod aliases (`fn`->`femoral_n`, `fa`->`femoral_a`, `fv`->`femoral_v`, `saphenous`->`saphenous_n`).
 */
export function canonicalMasterKey(s: Pick<StructureMeta, 'id' | 'masterId'>): string {
  const idLower = s.id.trim().toLowerCase();
  const isLeft = idLower.endsWith('_l');
  if (s.masterId && s.masterId.trim().length > 0) {
    let base = s.masterId.trim().toLowerCase();
    base = LEGACY_MASTER_ALIASES[base] ?? base;
    if (isLeft && !base.endsWith('_l')) return `${base}_l`;
    return base;
  }
  return LEGACY_MASTER_ALIASES[idLower] ?? idLower;
}

function primitiveFidelityScore(prim: SonoPrimitiveType): number {
  return prim === 'volumetric_solid' ? 0 : 1;
}

export interface PodStructureLike<TMesh = any> {
  meta: StructureMeta;
  mesh: TMesh;
  index: number;
}

export interface ActivePodInput<TMesh = any> {
  region: BodyRegionId;
  structs: StructureMeta[];
  structures: PodStructureLike<TMesh>[];
  tissueTable: ImmutableTissueTable;
  tissueTex: Float32Array;
}

export interface MergedPodLabelEntry<TMesh = any> {
  mesh: TMesh;
  index: number;
  rank: number;
}

export interface MergedPodSheetEntry<TMesh = any> {
  mesh: TMesh;
  id: number;
  thicknessMm: number;
  anisotropy: number;
}

export interface MergedActivePodResult<TMesh = any> {
  tupleKey: string;
  podRegions: BodyRegionId[];
  structs: StructureMeta[];
  structPodRegions: BodyRegionId[];
  structIdxMap: Map<string, number>;
  solidEntries: MergedPodLabelEntry<TMesh>[];
  sheetEntries: MergedPodSheetEntry<TMesh>[];
  boneEntries: Array<{ mesh: TMesh; index: number }>;
  tissueTable: ImmutableTissueTable;
  tissueTex: Float32Array;
}

export interface MergeActivePodOptions {
  rankFor?: (meta: StructureMeta) => number;
  hasAnalyticCurveForId?: (id: string, meta: StructureMeta) => boolean;
}

const DEFAULT_MERGED_RANK: Record<string, number> = {
  skin: -1, fat: 0, muscle: 1, lung: 2, node: 2, bursa: 3, cartilage: 4,
  capsule: 4, ligament: 4, labrum: 5, fascia: 5, gland: 5, viscus: 5, bowel: 5, brain: 5,
  articular_nerve: 6, pleura: 6, nerve: 6, heart: 6, eye: 6, meninges: 6, fluid_viscus: 6,
  airway: 7, blood: 7, vein: 7, artery: 7, bone: 8,
};

const mergedTableCache = new Map<string, ImmutableTissueTable>();

export function clearMergedPodTableCache(): void {
  mergedTableCache.clear();
}

/**
 * Merge 1..3 active pods into a contiguous 1-based runtime ID table (`1..M`, `M <= 4095`).
 * - Single-pod fast-path returns the primary pod's frozen `tissueTable`/`tissueTex`/`structs` directly.
 * - Multi-pod merges deduplicate by `canonicalMasterKey`; higher primitive fidelity wins over `volumetric_solid`,
 *   otherwise primary pod (`index 0`) wins.
 */
export function mergeActivePodTables<TMesh = any>(
  podsInWindow: readonly ActivePodInput<TMesh>[],
  options: MergeActivePodOptions = {},
): MergedActivePodResult<TMesh> {
  if (podsInWindow.length === 0) {
    throw new Error('mergeActivePodTables requires at least 1 active pod');
  }
  const rankFn = options.rankFor ?? ((m: StructureMeta) =>
    (m.id === 'psoas_tendon' || m.id === 'psoas_tendon_l') ? 5 : (DEFAULT_MERGED_RANK[m.category] ?? 1));
  const hasCurveFn = options.hasAnalyticCurveForId ?? (() => false);

  const podRegions = podsInWindow.map((p) => p.region);
  const tupleKey = podRegions.join('+');

  if (podsInWindow.length === 1) {
    const primary = podsInWindow[0];
    const structIdxMap = new Map<string, number>();
    for (let i = 0; i < primary.structs.length; i++) {
      structIdxMap.set(primary.structs[i].id, i + 1);
    }
    const solidEntries: MergedPodLabelEntry<TMesh>[] = [];
    const sheetEntries: MergedPodSheetEntry<TMesh>[] = [];
    const boneEntries: Array<{ mesh: TMesh; index: number }> = [];

    for (const s of primary.structures) {
      const prim = resolvePrimitiveType(s.meta);
      if (prim === 'acoustic_sheet') {
        sheetEntries.push({
          mesh: s.mesh,
          id: s.index,
          thicknessMm: s.meta.sheetThicknessMm ?? 0.25,
          anisotropy: s.meta.sheetAnisotropy ?? 0.80,
        });
      } else if (prim === 'analytic_tube' && hasCurveFn(s.meta.id, s.meta)) {
        // Keep mesh visible in 3D scene; omit from closed-solid LabelMap (handled by GPU tube field).
      } else {
        solidEntries.push({ mesh: s.mesh, index: s.index, rank: rankFn(s.meta) });
      }
      if (s.meta.category === 'bone') {
        boneEntries.push({ mesh: s.mesh, index: s.index });
      }
    }

    return {
      tupleKey,
      podRegions,
      structs: primary.structs,
      structPodRegions: primary.structs.map(() => primary.region),
      structIdxMap,
      solidEntries,
      sheetEntries,
      boneEntries,
      tissueTable: primary.tissueTable,
      tissueTex: primary.tissueTex,
    };
  }

  // Multi-pod merge with laterality-preserving masterId deduplication
  interface ChosenItem {
    meta: StructureMeta;
    meshes: TMesh[];
    podOrder: number;
    primScore: number;
    orderAdded: number;
  }
  const chosenByKey = new Map<string, ChosenItem>();
  let orderCounter = 0;
  const maxIds = TISSUE_TABLE_W - 1;

  for (let pIdx = 0; pIdx < podsInWindow.length; pIdx++) {
    const pod = podsInWindow[pIdx];
    const meshesByStructId = new Map<string, TMesh[]>();
    for (const s of pod.structures) {
      const list = meshesByStructId.get(s.meta.id);
      if (list) list.push(s.mesh);
      else meshesByStructId.set(s.meta.id, [s.mesh]);
    }
    for (const meta of pod.structs) {
      const key = canonicalMasterKey(meta);
      const primScore = primitiveFidelityScore(resolvePrimitiveType(meta));
      const meshes = meshesByStructId.get(meta.id) ?? [];
      const existing = chosenByKey.get(key);
      if (!existing) {
        if (chosenByKey.size >= maxIds) continue;
        chosenByKey.set(key, { meta, meshes, podOrder: pIdx, primScore, orderAdded: orderCounter++ });
      } else if (primScore > existing.primScore) {
        // Higher primitive fidelity replaces volumetric_solid while keeping deterministic ordering slot
        existing.meta = meta;
        existing.meshes = meshes;
        existing.podOrder = pIdx;
        existing.primScore = primScore;
      }
    }
  }

  const ordered = Array.from(chosenByKey.values()).sort((a, b) => a.orderAdded - b.orderAdded);
  const structs: StructureMeta[] = [];
  const structPodRegions: BodyRegionId[] = [];
  const structIdxMap = new Map<string, number>();
  const solidEntries: MergedPodLabelEntry<TMesh>[] = [];
  const sheetEntries: MergedPodSheetEntry<TMesh>[] = [];
  const boneEntries: Array<{ mesh: TMesh; index: number }> = [];

  for (let i = 0; i < ordered.length; i++) {
    const item = ordered[i];
    const runtimeId = i + 1;
    structs.push(item.meta);
    structPodRegions.push(podsInWindow[item.podOrder].region);
    structIdxMap.set(item.meta.id, runtimeId);
    const prim = resolvePrimitiveType(item.meta);
    const rank = rankFn(item.meta);
    const isTubeActive = prim === 'analytic_tube' && hasCurveFn(item.meta.id, item.meta);

    for (const mesh of item.meshes) {
      if (prim === 'acoustic_sheet') {
        sheetEntries.push({
          mesh,
          id: runtimeId,
          thicknessMm: item.meta.sheetThicknessMm ?? 0.25,
          anisotropy: item.meta.sheetAnisotropy ?? 0.80,
        });
      } else if (!isTubeActive) {
        solidEntries.push({ mesh, index: runtimeId, rank });
      }
      if (item.meta.category === 'bone') {
        boneEntries.push({ mesh, index: runtimeId });
      }
    }
  }

  const cacheSig = `${tupleKey}|${structs.map((s) => `${s.id}:${resolvePrimitiveType(s)}`).join(',')}`;
  let tissueTable = mergedTableCache.get(cacheSig);
  if (!tissueTable || !tissueTable.verifyIntegrity()) {
    tissueTable = buildImmutableTissueTable(structs);
    if (mergedTableCache.size >= 16) {
      const oldest = mergedTableCache.keys().next().value;
      if (oldest !== undefined) mergedTableCache.delete(oldest);
    }
    mergedTableCache.set(cacheSig, tissueTable);
  }

  return {
    tupleKey,
    podRegions,
    structs,
    structPodRegions,
    structIdxMap,
    solidEntries,
    sheetEntries,
    boneEntries,
    tissueTable,
    tissueTex: tissueTable.data as Float32Array,
  };
}
