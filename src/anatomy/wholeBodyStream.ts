import type { BodyRegionId } from '../core/contracts';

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
