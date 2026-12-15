/**
 * Shared v4.0 protocol between SonoBody desktop host and smartphone probe companion.
 * Bundled directly into the companion HTML by scripts/build_phone_companion.py so
 * packet schema, sequence deduplication, RTT clock sync, calibration guide fields,
 * and private-host validation never drift.
 */
import type { BodyLaterality, BodyRegionId } from '../core/contracts';

export const COMPANION_PROTOCOL_VERSION = 4 as const;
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
  type: 'cal_guide';
  regionId: BodyRegionId;
  side: BodyLaterality;
  presetId: string;
  presetShort: string;
  calRev: number;
  tap1Label: string;
  tap2Label: string;
  postureTitle: string;
  postureSteps: string;
  nonNeutral: boolean;
  tagHint: string;
  calMethodLabel: string; // Never says raw hardware ToF unless native depth sensor is verified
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
  private lastSeq = new Map<string, number>();

  accept(sessionId: string, source: string, seq: number, activeSessionId?: string): boolean {
    if (!sessionId || !Number.isFinite(seq)) return false;
    if (activeSessionId && sessionId !== activeSessionId) return false;
    const key = `${sessionId}::${source}`;
    const prev = this.lastSeq.get(key);
    if (prev !== undefined && seq <= prev) return false;
    this.lastSeq.set(key, seq);
    return true;
  }

  reset(sessionId?: string) {
    if (!sessionId) {
      this.lastSeq.clear();
      return;
    }
    for (const k of [...this.lastSeq.keys()]) {
      if (k.startsWith(`${sessionId}::`)) this.lastSeq.delete(k);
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
