/**
 * Shared v4.0 protocol between SonoBody desktop host and smartphone probe companion.
 * Bundled directly into the companion HTML by scripts/build_phone_companion.py so
 * packet schema, sequence deduplication, RTT clock sync, calibration guide fields,
 * and private-host validation never drift.
 */
import type { BodyLaterality, BodyRegionId } from '../core/contracts';
import type {
  OnboardingDepthSource,
  OnboardingError,
  OnboardingPlatform,
  OnboardingStep,
  OnboardingTrackingState,
} from './onboarding';

export const COMPANION_PROTOCOL_VERSION = 4 as const;
export const ONBOARDING_PROTOCOL_VERSION = 2 as const;
export type CompanionSourceKind = 'webxr' | 'aruco' | 'imu' | 'touch' | 'cal_tap';

export interface CompanionXrPayload {
  mode: 'asis_pubis' | 'waist_tag';
  tip: [number, number, number];
  q: [number, number, number, number];
  asis?: [number, number, number] | null;
  pubis?: [number, number, number] | null;
  antHint?: [number, number, number] | null;
  tagTracked?: boolean;
  /** Explicit depth provenance: WebXR local pose is NOT raw hardware ToF depth. */
  depthProvenance: 'webxr_vio_pose' | 'webxr_image_tracking';
}

export interface CompanionCalTapPayload {
  step: 1 | 2 | 3; // 1 = tap1, 2 = tap2, 3 = antHint
  tip: [number, number, number];
  q: [number, number, number, number];
  negBeam?: [number, number, number];
  calRev: number;
  depthProvenance: 'webxr_vio_pose' | 'imu_only';
}

export interface CompanionPacketV4 {
  v: typeof COMPANION_PROTOCOL_VERSION;
  type: 'pose' | 'cal_tap' | 'tare' | 'freeze' | 'ping' | 'pong' | 'hello' | 'cal_guide';
  room: string;
  sessionId: string;
  token?: string;
  seq: number;
  captureTimestampMs: number;
  clockEpochMs?: number;
  source?: CompanionSourceKind;
  q?: [number, number, number, number];
  xr?: CompanionXrPayload;
  tap?: CompanionCalTapPayload;
  frozen?: boolean;
  pressMm?: number;
  capabilities?: {
    hasImu: boolean;
    hasWebXr: boolean;
    hasDepthApi: boolean;
    leverArmM: [number, number, number];
  };
  pingId?: number;
  pingSentMs?: number;
  pingEchoMs?: number;
}

export interface CalGuidePacket {
  v: typeof COMPANION_PROTOCOL_VERSION;
  type: 'cal_guide' | 'host_cal_guide';
  region?: BodyRegionId;
  regionId: BodyRegionId;
  side: BodyLaterality;
  presetId: string;
  presetShort: string;
  calRev: number;
  tap1Label: string;
  tap2Label: string;
  minDistM?: number;
  maxDistM?: number;
  postureTitle: string;
  postureSteps: string;
  nonNeutral: boolean;
  tagHint: string;
  calMethodLabel: string; // Never says raw hardware ToF unless native depth sensor is verified
}

export interface OnboardingStatePacket {
  v: typeof ONBOARDING_PROTOCOL_VERSION;
  type: 'onboarding_state';
  room: string;
  sessionId: string;
  step: OnboardingStep;
  linked: boolean;
  imuLive: boolean;
  imuHz: number;
  tared: boolean;
  xrSupported: boolean;
  xrActive: boolean;
  trackingState: OnboardingTrackingState;
  depth: { available: boolean; source: OnboardingDepthSource };
  calStep: 0 | 1 | 2;
  calValid: boolean;
  calDistanceM?: number;
  showcaseMode?: boolean;
  degraded: string[];
  errors: OnboardingError[];
  platform: OnboardingPlatform;
  region?: string;
  side?: BodyLaterality;
}

export interface HelloAckPacket {
  v: typeof COMPANION_PROTOCOL_VERSION;
  type: 'hello_ack';
  room: string;
  hostVersion: string;
  region: BodyRegionId;
  side: BodyLaterality;
}

export interface RecalibrateRequiredPacket {
  v: typeof COMPANION_PROTOCOL_VERSION;
  type: 'recalibrate_required';
  room: string;
  region: BodyRegionId;
  side: BodyLaterality;
  reason: 'region_change' | 'side_change' | 'host_reset' | 'invalid_distance';
  detail?: string;
}

const VALID_STEPS: ReadonlySet<string> = new Set([
  'S0_CHECK', 'S1_LINK', 'S2_LINKED', 'S3_MOTION', 'S4_TARE', 'S5_XR', 'S6_CAL', 'S7_READY',
]);

export function parseOnboardingPacket(raw: unknown): {
  ok: boolean;
  version: 1 | 2;
  legacyOutdated: boolean;
  state?: OnboardingStatePacket;
} {
  if (!raw || typeof raw !== 'object') {
    return { ok: false, version: 1, legacyOutdated: false };
  }
  const obj = raw as Record<string, unknown>;
  if (obj.type !== 'onboarding_state') {
    // Legacy v1 companion emits hello / pose / cal_tap without onboarding_state
    const looksLegacy = typeof obj.type === 'string' && ('q' in obj || obj.type === 'hello' || obj.type === 'pose');
    return { ok: looksLegacy, version: 1, legacyOutdated: looksLegacy };
  }
  const step = typeof obj.step === 'string' && VALID_STEPS.has(obj.step) ? (obj.step as OnboardingStep) : 'S0_CHECK';
  const depthRaw = (obj.depth && typeof obj.depth === 'object' ? obj.depth : {}) as Record<string, unknown>;
  const depthSource: OnboardingDepthSource =
    depthRaw.source === 'webxr-depth-cpu' || depthRaw.source === 'webxr-depth-gpu'
      ? depthRaw.source
      : 'unavailable';
  const trackingRaw = obj.trackingState;
  const trackingState: OnboardingTrackingState =
    trackingRaw === 'tracking' || trackingRaw === 'limited' || trackingRaw === 'lost' ? trackingRaw : 'none';
  const platRaw = obj.platform;
  const platform: OnboardingPlatform = platRaw === 'android' || platRaw === 'ios' ? platRaw : 'other';

  const state: OnboardingStatePacket = {
    v: ONBOARDING_PROTOCOL_VERSION,
    type: 'onboarding_state',
    room: String(obj.room ?? 'LINK'),
    sessionId: String(obj.sessionId ?? ''),
    step,
    linked: Boolean(obj.linked),
    imuLive: Boolean(obj.imuLive),
    imuHz: Number.isFinite(Number(obj.imuHz)) ? Number(obj.imuHz) : 0,
    tared: Boolean(obj.tared),
    xrSupported: Boolean(obj.xrSupported),
    xrActive: Boolean(obj.xrActive),
    trackingState,
    depth: { available: Boolean(depthRaw.available) && depthSource !== 'unavailable', source: depthSource },
    calStep: obj.calStep === 1 ? 1 : obj.calStep === 2 ? 2 : 0,
    calValid: Boolean(obj.calValid),
    calDistanceM: typeof obj.calDistanceM === 'number' && Number.isFinite(obj.calDistanceM) ? obj.calDistanceM : undefined,
    showcaseMode: Boolean(obj.showcaseMode),
    degraded: Array.isArray(obj.degraded) ? obj.degraded.map(String) : [],
    errors: Array.isArray(obj.errors)
      ? obj.errors
          .filter((e): e is Record<string, unknown> => !!e && typeof e === 'object')
          .map((e) => ({ code: String(e.code ?? 'ERR'), msg: String(e.msg ?? '') }))
      : [],
    platform,
    region: typeof obj.region === 'string' ? obj.region : undefined,
    side: obj.side === 'left' || obj.side === 'right' ? obj.side : undefined,
  };
  return { ok: true, version: 2, legacyOutdated: false, state };
}

/**
 * Strictly validate whether a URL or hostname points to a local/private LAN host
 * using URL parsing rather than permissive substring/regex matching.
 */
export function isPrivateHostUrl(input: string): { isPrivate: boolean; hostname: string; validUrl: boolean } {
  let hostname = '';
  let valid = false;
  try {
    const u = input.includes('://') ? new URL(input) : new URL(`https://${input}`);
    hostname = u.hostname.toLowerCase().replace(/^\[|\]$/g, '');
    valid = hostname.length > 0;
  } catch {
    return { isPrivate: false, hostname: '', validUrl: false };
  }
  if (!hostname) return { isPrivate: false, hostname: '', validUrl: false };
  if (hostname === 'localhost' || hostname === '::1' || hostname.endsWith('.local')) {
    return { isPrivate: true, hostname, validUrl: true };
  }
  const m4 = /^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})$/.exec(hostname);
  if (m4) {
    const octets = [Number(m4[1]), Number(m4[2]), Number(m4[3]), Number(m4[4])];
    if (octets.some((o) => !Number.isInteger(o) || o < 0 || o > 255)) {
      return { isPrivate: false, hostname, validUrl: false };
    }
    const [a, b] = octets;
    const priv =
      a === 127 ||
      a === 10 ||
      (a === 172 && b >= 16 && b <= 31) ||
      (a === 192 && b === 168) ||
      (a === 169 && b === 254);
    return { isPrivate: priv, hostname, validUrl: true };
  }
  // IPv6 unique local fc00::/7 or link-local fe80::/10
  if (hostname.includes(':')) {
    const priv6 = /^(fe[89ab][0-9a-f]|f[cd][0-9a-f]{2}|::1)/.test(hostname);
    return { isPrivate: priv6, hostname, validUrl: valid };
  }
  return { isPrivate: false, hostname, validUrl: true };
}

export class SequenceDeduplicator {
  private readonly windowSize: number;
  private windows = new Map<string, { highest: number; seen: Set<number> }>();

  constructor(windowSize = 1) {
    this.windowSize = Number.isFinite(windowSize) && windowSize >= 1 ? Math.floor(windowSize) : 1;
  }

  accept(sessionId: string, source: string, seq: number, activeSessionId?: string): boolean {
    if (!sessionId || !Number.isFinite(seq) || seq <= 0) return false;
    if (activeSessionId && sessionId !== activeSessionId) return false;
    const key = `${sessionId}::${source}`;
    const state = this.windows.get(key);
    if (!state) {
      this.windows.set(key, { highest: seq, seen: new Set([seq]) });
      return true;
    }
    if (this.windowSize <= 1) {
      if (seq <= state.highest) return false;
      state.highest = seq;
      state.seen.clear();
      state.seen.add(seq);
      return true;
    }
    if (seq <= state.highest - this.windowSize) return false;
    if (state.seen.has(seq)) return false;
    state.seen.add(seq);
    if (seq > state.highest) {
      state.highest = seq;
      const minKeep = state.highest - this.windowSize + 1;
      for (const s of state.seen) {
        if (s < minKeep) state.seen.delete(s);
      }
    }
    return true;
  }

  reset(sessionId?: string) {
    if (!sessionId) {
      this.windows.clear();
      return;
    }
    for (const k of [...this.windows.keys()]) {
      if (k.startsWith(`${sessionId}::`)) this.windows.delete(k);
    }
  }
}

export function estimateClockOffsetFromRtt(
  tClientSendMs: number,
  tServerMs: number,
  tClientRecvMs: number,
): { offsetMs: number; rttMs: number } {
  const rttMs = Math.max(0, tClientRecvMs - tClientSendMs);
  const offsetMs = tServerMs - (tClientSendMs + rttMs * 0.5);
  return { offsetMs, rttMs };
}
