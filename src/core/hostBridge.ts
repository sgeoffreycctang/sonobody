import type { CapabilityEntry, CapabilityReport } from './contracts';
import type { QuatTuple, Vec3Tuple } from './coordinateFrames';
import type { Milliseconds } from './units';
import { probeCapabilities } from './capabilities';

export type HostPlatformKind = 'web_browser' | 'ipad_wkwebview' | 'ipad_metal_hybrid';
export type HostPoseSource = 'none' | 'webxr_vio' | 'arkit_vio_6dof';
export type HostDepthSource = 'unavailable' | 'webxr_depth' | 'arkit_lidar' | 'arkit_truedepth';
export type HostCompanionTransport = 'none' | 'broadcast_channel' | 'peerjs_webrtc' | 'multipeer_ble';

export interface HostDepthCapability extends CapabilityEntry {
  source: HostDepthSource;
  width?: number;
  height?: number;
  lastTimestampMs?: Milliseconds;
}

export interface HostCapabilities extends Omit<CapabilityReport, 'depthSensing'> {
  platform: HostPlatformKind;
  poseSource: HostPoseSource;
  poseLabel: string;
  companionTransport: HostCompanionTransport;
  depthSensing: HostDepthCapability;
  haptics: CapabilityEntry;
  pencilInput: CapabilityEntry;
  nativeSchemeSupported: boolean;
}

export interface HostAssetProvider {
  resolveUrl(path: string): string;
  fetchArrayBuffer(path: string): Promise<ArrayBuffer>;
  fetchJson<T = unknown>(path: string): Promise<T>;
}

export interface HostPoseFrame {
  source: HostPoseSource;
  timestampMs: Milliseconds;
  positionM: Vec3Tuple;
  orientation: QuatTuple;
  trackingConfidence: number;
  provenance: 'measured' | 'inferred' | 'emulated';
}

export interface HostDepthFrame {
  source: HostDepthSource;
  width: number;
  height: number;
  timestampMs: Milliseconds;
  minDepthM?: number;
  maxDepthM?: number;
  data?: Float32Array | Uint16Array;
}

export interface HostPoseProvider {
  readonly source: HostPoseSource;
  readonly label: string;
  isActive(): boolean;
  startFromUserGesture(): Promise<boolean>;
  stop(): void;
  onFrame(listener: (frame: HostPoseFrame) => void): () => void;
}

export interface HostDepthProvider {
  getState(): HostDepthCapability;
  notifyVerifiedDepthFrame(frame: HostDepthFrame): boolean;
  clearDepthState(): void;
}

export interface HostHapticsSink {
  readonly available: boolean;
  playPulse(kind: 'contact' | 'tissue_pop' | 'bone_hit' | 'snap', intensity?: number): void;
}

export interface HostPlatformBridge {
  readonly platform: HostPlatformKind;
  readonly assets: HostAssetProvider;
  readonly pose: HostPoseProvider;
  readonly depth: HostDepthProvider;
  readonly haptics: HostHapticsSink;
  getCapabilities(): Promise<HostCapabilities>;
  getCachedCapabilities(): HostCapabilities | null;
  dispose(): void;
}

export interface NativeHostHook {
  platform?: HostPlatformKind;
  poseSource?: HostPoseSource;
  companionTransport?: HostCompanionTransport;
  assetBaseUrl?: string;
  nativeSchemeSupported?: boolean;
  hapticsAvailable?: boolean;
  pencilAvailable?: boolean;
  startPose?: () => Promise<boolean> | boolean;
  stopPose?: () => void;
  playHaptic?: (kind: string, intensity: number) => void;
}

export interface CreateHostPlatformBridgeOptions {
  fetcher?: typeof fetch;
  assetBaseUrl?: string;
  probeCapabilitiesFn?: (canvas?: HTMLCanvasElement | null) => Promise<CapabilityReport>;
  nativeHook?: NativeHostHook | null;
}

const DEFAULT_UNAVAILABLE_DEPTH: HostDepthCapability = Object.freeze({
  available: false,
  source: 'unavailable',
  provenance: 'unavailable',
  detail: 'No verified depth frame received (VIO 6-DoF pose is not hardware depth).',
});

function detectNativeHost(override?: NativeHostHook | null): {
  hook: NativeHostHook | null;
  hasWkHandler: boolean;
} {
  if (override !== undefined) {
    return { hook: override, hasWkHandler: false };
  }
  if (typeof window === 'undefined') {
    return { hook: null, hasWkHandler: false };
  }
  const win = window as any;
  const hook = (win.__SONOBODY_NATIVE_HOST__ && typeof win.__SONOBODY_NATIVE_HOST__ === 'object')
    ? (win.__SONOBODY_NATIVE_HOST__ as NativeHostHook)
    : null;
  const hasWkHandler = !!(win.webkit?.messageHandlers?.sonobodyHost);
  return { hook, hasWkHandler };
}

function resolvePoseLabel(source: HostPoseSource): string {
  switch (source) {
    case 'arkit_vio_6dof':
      return 'ARKit VIO 6-DoF';
    case 'webxr_vio':
      return 'WebXR VIO 6-DoF';
    default:
      return 'Manual / Pointer';
  }
}

function isValidDepthFrame(frame: HostDepthFrame | null | undefined): frame is HostDepthFrame {
  if (!frame) return false;
  if (frame.source === 'unavailable') return false;
  if (!(typeof frame.width === 'number' && Number.isFinite(frame.width) && frame.width > 0)) return false;
  if (!(typeof frame.height === 'number' && Number.isFinite(frame.height) && frame.height > 0)) return false;
  if (!(typeof frame.timestampMs === 'number' && Number.isFinite(frame.timestampMs) && frame.timestampMs > 0)) return false;
  return true;
}

function resolveHostAssetUrl(path: string, assetBaseUrl?: string): string {
  const trimmed = path.trim();
  if (/^sonobody:\/\//i.test(trimmed) || /^https?:\/\//i.test(trimmed) || /^data:/i.test(trimmed) || /^blob:/i.test(trimmed)) {
    return trimmed;
  }
  if (!assetBaseUrl) return trimmed;
  const base = assetBaseUrl.replace(/\/+$/, '');
  const rel = trimmed.replace(/^\/+/, '');
  return `${base}/${rel}`;
}

export function createHostPlatformBridge(
  glCanvas?: HTMLCanvasElement | null,
  options: CreateHostPlatformBridgeOptions = {},
): HostPlatformBridge {
  const { hook, hasWkHandler } = detectNativeHost(options.nativeHook);
  const fetcher = options.fetcher ?? (typeof fetch === 'function' ? fetch.bind(globalThis) : undefined);
  const probeFn = options.probeCapabilitiesFn ?? probeCapabilities;

  const platform: HostPlatformKind = hook?.platform ?? (hasWkHandler ? 'ipad_wkwebview' : 'web_browser');
  const nativeSchemeSupported = Boolean(
    hook?.nativeSchemeSupported ||
    platform !== 'web_browser' ||
    (options.assetBaseUrl && /^sonobody:\/\//i.test(options.assetBaseUrl)),
  );
  const assetBaseUrl = options.assetBaseUrl ?? hook?.assetBaseUrl;

  const assets: HostAssetProvider = {
    resolveUrl(path: string): string {
      return resolveHostAssetUrl(path, assetBaseUrl);
    },
    async fetchArrayBuffer(path: string): Promise<ArrayBuffer> {
      if (!fetcher) throw new Error('HostAssetProvider: fetch unavailable in this runtime');
      const url = assets.resolveUrl(path);
      const resp = await fetcher(url);
      if (!resp.ok) throw new Error(`HostAssetProvider failed to fetch ${url}: HTTP ${resp.status}`);
      return resp.arrayBuffer();
    },
    async fetchJson<T = unknown>(path: string): Promise<T> {
      if (!fetcher) throw new Error('HostAssetProvider: fetch unavailable in this runtime');
      const url = assets.resolveUrl(path);
      const resp = await fetcher(url);
      if (!resp.ok) throw new Error(`HostAssetProvider failed to fetch ${url}: HTTP ${resp.status}`);
      return (await resp.json()) as T;
    },
  };

  let poseActive = false;
  let inferredPoseSource: HostPoseSource = hook?.poseSource ?? (platform !== 'web_browser' ? 'arkit_vio_6dof' : 'none');
  const poseListeners = new Set<(frame: HostPoseFrame) => void>();

  const pose: HostPoseProvider = {
    get source(): HostPoseSource {
      return inferredPoseSource;
    },
    get label(): string {
      return resolvePoseLabel(inferredPoseSource);
    },
    isActive(): boolean {
      return poseActive;
    },
    async startFromUserGesture(): Promise<boolean> {
      if (hook?.startPose) {
        const ok = await hook.startPose();
        poseActive = Boolean(ok);
        return poseActive;
      }
      if (typeof navigator !== 'undefined' && (navigator as any).xr?.isSessionSupported) {
        try {
          const ok = await (navigator as any).xr.isSessionSupported('immersive-ar');
          if (ok) {
            inferredPoseSource = 'webxr_vio';
            poseActive = true;
            return true;
          }
        } catch {
          return false;
        }
      }
      return false;
    },
    stop(): void {
      poseActive = false;
      hook?.stopPose?.();
    },
    onFrame(listener: (frame: HostPoseFrame) => void): () => void {
      poseListeners.add(listener);
      return () => {
        poseListeners.delete(listener);
      };
    },
  };

  let depthState: HostDepthCapability = { ...DEFAULT_UNAVAILABLE_DEPTH };
  const depth: HostDepthProvider = {
    getState(): HostDepthCapability {
      return { ...depthState };
    },
    notifyVerifiedDepthFrame(frame: HostDepthFrame): boolean {
      if (!isValidDepthFrame(frame)) {
        return false;
      }
      depthState = {
        available: true,
        source: frame.source,
        provenance: 'measured',
        width: Math.floor(frame.width),
        height: Math.floor(frame.height),
        lastTimestampMs: frame.timestampMs,
        detail: `Verified ${frame.source} frame (${Math.floor(frame.width)}x${Math.floor(frame.height)})`,
      };
      return true;
    },
    clearDepthState(): void {
      depthState = { ...DEFAULT_UNAVAILABLE_DEPTH };
    },
  };

  const canWebVibrate = typeof navigator !== 'undefined' && typeof navigator.vibrate === 'function';
  const haptics: HostHapticsSink = {
    available: Boolean(hook?.hapticsAvailable || hook?.playHaptic || canWebVibrate),
    playPulse(kind, intensity = 0.5): void {
      const clamped = Math.max(0, Math.min(1, intensity));
      if (hook?.playHaptic) {
        hook.playHaptic(kind, clamped);
        return;
      }
      if (canWebVibrate && clamped > 0.05) {
        const ms = kind === 'bone_hit' ? 28 : kind === 'tissue_pop' ? 18 : 10;
        navigator.vibrate(ms);
      }
    },
  };

  let cachedCaps: HostCapabilities | null = null;

  async function getCapabilities(): Promise<HostCapabilities> {
    const base = await probeFn(glCanvas);
    if (!hook?.poseSource && inferredPoseSource === 'none' && base.webxrPose.available) {
      inferredPoseSource = 'webxr_vio';
    }
    const companionTransport: HostCompanionTransport = hook?.companionTransport ?? (
      platform !== 'web_browser'
        ? 'multipeer_ble'
        : (base.broadcastChannel.available ? 'broadcast_channel' : 'peerjs_webrtc')
    );
    const hasPencil = Boolean(
      hook?.pencilAvailable ||
      (typeof window !== 'undefined' && 'PointerEvent' in window && navigator.maxTouchPoints > 1 && /iPad|Macintosh/.test(navigator.userAgent)),
    );
    const caps: HostCapabilities = {
      ...base,
      platform,
      poseSource: inferredPoseSource,
      poseLabel: resolvePoseLabel(inferredPoseSource),
      companionTransport,
      // Strict honesty: never flip depthSensing available until a real verified depth frame arrives.
      depthSensing: depth.getState(),
      haptics: {
        available: haptics.available,
        provenance: haptics.available ? 'measured' : 'unavailable',
        detail: hook?.hapticsAvailable || hook?.playHaptic
          ? 'Native CoreHaptics sink available'
          : (canWebVibrate ? 'navigator.vibrate fallback' : 'Haptics unavailable'),
      },
      pencilInput: {
        available: hasPencil,
        provenance: hasPencil ? 'inferred' : 'unavailable',
        detail: hasPencil ? 'PointerEvent stylus/pressure capable (subject to hardware pairing)' : 'Apple Pencil / stylus not detected',
      },
      nativeSchemeSupported,
    };
    cachedCaps = caps;
    return caps;
  }

  return {
    platform,
    assets,
    pose,
    depth,
    haptics,
    getCapabilities,
    getCachedCapabilities(): HostCapabilities | null {
      return cachedCaps ? { ...cachedCaps, depthSensing: depth.getState() } : null;
    },
    dispose(): void {
      pose.stop();
      poseListeners.clear();
      depth.clearDepthState();
    },
  };
}
