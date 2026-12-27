/**
 * Pure deterministic finite-state machine for SonoBody mobile companion forced onboarding.
 * Zero DOM dependencies: runs identically inside Node unit tests and bundled via rolldown into
 * `public/sonobody_phone_probe.html` (`window.SBProtocol.PhoneOnboardingMachine`).
 */
import type { BodyLaterality, BodyRegionId } from '../core/contracts';

export type OnboardingStep =
  | 'S0_CHECK'
  | 'S1_LINK'
  | 'S2_LINKED'
  | 'S3_MOTION'
  | 'S4_TARE'
  | 'S5_XR'
  | 'S6_CAL'
  | 'S7_READY';

export type OnboardingPlatform = 'android' | 'ios' | 'other';
export type OnboardingDepthSource = 'webxr-depth-cpu' | 'webxr-depth-gpu' | 'unavailable';
export type OnboardingTrackingState = 'tracking' | 'limited' | 'lost' | 'none';

export interface OnboardingError {
  code: string;
  msg: string;
}

export interface PhoneOnboardingState {
  step: OnboardingStep;
  secureContext: boolean;
  platform: OnboardingPlatform;
  hasMotionApi: boolean;
  hasRoom: boolean;
  linked: boolean;
  hostAcked: boolean;
  imuLive: boolean;
  imuHz: number;
  tared: boolean;
  tareStillMs: number;
  xrSupported: boolean;
  xrActive: boolean;
  trackingState: OnboardingTrackingState;
  depth: { available: boolean; source: OnboardingDepthSource };
  calStep: 0 | 1 | 2;
  calValid: boolean;
  calDistanceM?: number;
  showcaseMode: boolean;
  degraded: string[];
  errors: OnboardingError[];
  region: BodyRegionId | string;
  side: BodyLaterality;
  recalRequired: boolean;
  hostVersion?: string;
}

const STEP_RANK: Record<OnboardingStep, number> = {
  S0_CHECK: 0,
  S1_LINK: 1,
  S2_LINKED: 2,
  S3_MOTION: 3,
  S4_TARE: 4,
  S5_XR: 5,
  S6_CAL: 6,
  S7_READY: 7,
};

export function detectPlatformFromUA(ua: string, maxTouchPoints = 0): OnboardingPlatform {
  const s = ua || '';
  if (/\b(iPad|iPhone|iPod)\b/i.test(s) || (/Macintosh/i.test(s) && maxTouchPoints > 1)) {
    return 'ios';
  }
  if (/Android/i.test(s)) return 'android';
  return 'other';
}

export class PhoneOnboardingMachine {
  public state: PhoneOnboardingState;
  private lastAckWaitStartMs = 0;
  private lastHostHeartbeatMs = 0;
  private lastImuSampleMs = 0;
  private motionWaitStartMs = 0;
  private motionSampleCount = 0;
  private xrSessionLive = false;
  private xrLostSinceMs: number | null = null;
  private xrEmulatedSinceMs: number | null = null;

  constructor(initial?: Partial<PhoneOnboardingState>) {
    this.state = {
      step: 'S0_CHECK',
      secureContext: true,
      platform: 'other',
      hasMotionApi: true,
      hasRoom: false,
      linked: false,
      hostAcked: false,
      imuLive: false,
      imuHz: 0,
      tared: false,
      tareStillMs: 0,
      xrSupported: false,
      xrActive: false,
      trackingState: 'none',
      depth: { available: false, source: 'unavailable' },
      calStep: 0,
      calValid: false,
      calDistanceM: undefined,
      showcaseMode: false,
      degraded: [],
      errors: [],
      region: 'neck_bp',
      side: 'right',
      recalRequired: false,
      ...initial,
    };
  }

  private setError(code: string, msg: string): void {
    const filtered = this.state.errors.filter((e) => e.code !== code);
    filtered.push({ code, msg });
    this.state.errors = filtered;
  }

  private clearError(code: string): void {
    if (this.state.errors.some((e) => e.code === code)) {
      this.state.errors = this.state.errors.filter((e) => e.code !== code);
    }
  }

  private addDegraded(reason: string): void {
    if (!this.state.degraded.includes(reason)) {
      this.state.degraded = [...this.state.degraded, reason];
    }
  }

  public isDeckUnlocked(): boolean {
    return this.state.step === 'S7_READY';
  }

  public canFinishTare(): boolean {
    return this.state.tareStillMs >= 1500 || !this.state.hasMotionApi;
  }

  public firstFailedStep(): OnboardingStep {
    const s = this.state;
    if (!s.secureContext) return 'S0_CHECK';
    if (!s.hasRoom) return 'S1_LINK';
    if (!s.linked || !s.hostAcked) return 'S2_LINKED';
    if (!s.imuLive) return 'S3_MOTION';
    if (!s.tared || (s.recalRequired && s.showcaseMode)) return 'S4_TARE';
    if (!s.showcaseMode && !s.xrActive) return 'S5_XR';
    if (s.xrActive && (!s.calValid || s.recalRequired)) return 'S6_CAL';
    return 'S7_READY';
  }

  public reopenAtFailedStep(): OnboardingStep {
    const target = this.firstFailedStep();
    this.state.step = target;
    return target;
  }

  public evaluateChecks(params: {
    secureContext: boolean;
    platform: OnboardingPlatform;
    xrSupported: boolean;
    hasMotionApi: boolean;
    nowMs?: number;
  }): OnboardingStep {
    const nowMs = params.nowMs ?? 0;
    this.state.secureContext = params.secureContext;
    this.state.platform = params.platform;
    this.state.xrSupported = params.xrSupported;
    this.state.hasMotionApi = params.hasMotionApi;

    if (!params.secureContext) {
      this.state.step = 'S0_CHECK';
      this.setError('INSECURE_CONTEXT', 'Open the HTTPS link shown on the laptop to unlock camera & sensors.');
      return this.state.step;
    }

    this.clearError('INSECURE_CONTEXT');
    if (this.state.step === 'S0_CHECK') {
      if (this.state.hasRoom) {
        this.state.step = 'S2_LINKED';
        this.lastAckWaitStartMs = nowMs;
      } else {
        this.state.step = 'S1_LINK';
      }
    }
    return this.state.step;
  }

  public onRoomSelected(room: string, nowMs = 0): OnboardingStep {
    const valid = Boolean(room && room.trim().length > 0);
    this.state.hasRoom = valid;
    if (valid && this.state.secureContext && STEP_RANK[this.state.step] <= STEP_RANK.S1_LINK) {
      this.state.step = 'S2_LINKED';
      this.lastAckWaitStartMs = nowMs;
    }
    return this.state.step;
  }

  public onPeerOpen(nowMs = 0): void {
    this.state.linked = true;
    this.lastHostHeartbeatMs = nowMs;
    if (!this.state.hostAcked && this.lastAckWaitStartMs === 0) {
      this.lastAckWaitStartMs = nowMs;
    }
    this.clearError('LINK_LOST');
    if (this.state.secureContext && STEP_RANK[this.state.step] <= STEP_RANK.S1_LINK) {
      this.state.step = 'S2_LINKED';
    }
  }

  public onHostActivity(nowMs = 0): void {
    this.state.linked = true;
    this.lastHostHeartbeatMs = nowMs;
    this.clearError('LINK_LOST');
  }

  public onHostHelloAck(params: {
    hostVersion?: string;
    region?: BodyRegionId | string;
    side?: BodyLaterality;
    nowMs?: number;
  }): OnboardingStep {
    const nowMs = params.nowMs ?? 0;
    this.state.linked = true;
    this.state.hostAcked = true;
    this.state.hasRoom = true;
    this.lastHostHeartbeatMs = nowMs;
    if (params.hostVersion) this.state.hostVersion = params.hostVersion;
    if (params.region) this.state.region = params.region;
    if (params.side === 'left' || params.side === 'right') this.state.side = params.side;
    this.clearError('HOST_NO_ACK');
    this.clearError('LINK_LOST');

    if (this.state.secureContext && STEP_RANK[this.state.step] <= STEP_RANK.S2_LINKED) {
      if (this.state.imuLive && (this.state.imuHz >= 25 || this.motionSampleCount >= 15)) {
        this.state.step = this.nextStepAfterMotion();
      } else {
        this.state.step = 'S3_MOTION';
        this.motionWaitStartMs = nowMs;
      }
    }
    return this.state.step;
  }

  private nextStepAfterMotion(): OnboardingStep {
    if (!this.state.tared || (this.state.recalRequired && this.state.showcaseMode)) return 'S4_TARE';
    if (this.state.showcaseMode) return 'S7_READY';
    if (this.state.xrActive) return this.state.calValid && !this.state.recalRequired ? 'S7_READY' : 'S6_CAL';
    return 'S5_XR';
  }

  public startMotionCheck(nowMs = 0): void {
    this.motionWaitStartMs = nowMs;
    this.clearError('MOTION_BLOCKED');
  }

  public onImuSample(params: { hz: number; nowMs?: number }): OnboardingStep {
    const nowMs = params.nowMs ?? 0;
    this.state.imuLive = true;
    this.state.imuHz = Math.max(0, Math.round(params.hz));
    this.lastImuSampleMs = nowMs;
    this.motionSampleCount++;
    this.clearError('IMU_STALL');
    this.clearError('MOTION_BLOCKED');

    if (this.state.step === 'S3_MOTION' && (this.state.imuHz >= 25 || this.motionSampleCount >= 15)) {
      this.state.step = this.nextStepAfterMotion();
    }
    return this.state.step;
  }

  public onTareStillness(params: { omegaMagRadS: number; dtMs: number }): void {
    const dt = Math.max(0, params.dtMs);
    if (params.omegaMagRadS < 0.08) {
      this.state.tareStillMs = Math.min(3000, this.state.tareStillMs + dt);
    } else {
      this.state.tareStillMs = Math.max(0, this.state.tareStillMs - dt * 1.5);
    }
  }

  public onTareCaptured(): OnboardingStep {
    this.state.tared = true;
    if (this.state.showcaseMode) {
      this.state.recalRequired = false;
      this.clearError('RECALIBRATE_REQUIRED');
    }
    if (STEP_RANK[this.state.step] <= STEP_RANK.S4_TARE) {
      if (this.state.showcaseMode) {
        this.state.step = 'S7_READY';
      } else if (this.state.xrActive) {
        this.state.step = this.state.calValid && !this.state.recalRequired ? 'S7_READY' : 'S6_CAL';
      } else {
        this.state.step = 'S5_XR';
      }
    }
    return this.state.step;
  }

  public confirmShowcaseMode(reasonCode?: string): OnboardingStep {
    const code = reasonCode
      ?? (this.state.platform === 'ios'
        ? 'no_webxr_ios'
        : this.state.xrSupported
          ? 'showcase_imu_webcam'
          : 'no_webxr_unsupported');
    this.state.showcaseMode = true;
    this.state.xrActive = false;
    this.xrSessionLive = false;
    this.xrLostSinceMs = null;
    this.xrEmulatedSinceMs = null;
    this.state.trackingState = 'limited';
    this.state.calStep = 0;
    this.state.calValid = false;
    this.state.recalRequired = false;
    this.clearError('XR_TRACKING_LOST');
    this.clearError('RECALIBRATE_REQUIRED');
    this.addDegraded(code);
    if (this.state.linked && this.state.imuLive && this.state.tared) {
      this.state.step = 'S7_READY';
    }
    return this.state.step;
  }

  public onXrStarted(params?: { depthSource?: OnboardingDepthSource }): OnboardingStep {
    const depthSource = params?.depthSource ?? 'unavailable';
    this.state.xrActive = true;
    this.xrSessionLive = true;
    this.state.showcaseMode = false;
    this.state.degraded = this.state.degraded.filter(
      (d) =>
        d !== 'no_webxr_ios' &&
        d !== 'no_webxr_unsupported' &&
        d !== 'no_webxr_browser' &&
        d !== 'manual_showcase' &&
        d !== 'showcase_imu_webcam',
    );
    this.state.trackingState = 'tracking';
    this.state.depth = {
      available: depthSource !== 'unavailable',
      source: depthSource,
    };
    this.xrLostSinceMs = null;
    this.xrEmulatedSinceMs = null;
    this.clearError('XR_TRACKING_LOST');
    if (this.state.calValid && !this.state.recalRequired && STEP_RANK[this.state.step] >= STEP_RANK.S5_XR) {
      this.state.step = 'S7_READY';
    } else if (STEP_RANK[this.state.step] >= STEP_RANK.S5_XR) {
      this.state.step = 'S6_CAL';
    }
    return this.state.step;
  }

  public onXrDepthFrame(source: 'webxr-depth-cpu' | 'webxr-depth-gpu'): void {
    this.state.depth = { available: true, source };
  }

  public onXrPoseState(params: { hasPose: boolean; emulated?: boolean; nowMs?: number }): OnboardingStep {
    const nowMs = params.nowMs ?? 0;
    if (!this.state.xrActive) {
      if (this.xrSessionLive && params.hasPose && !params.emulated) {
        this.state.xrActive = true;
        this.xrLostSinceMs = null;
        this.xrEmulatedSinceMs = null;
        this.state.trackingState = 'tracking';
        this.clearError('XR_TRACKING_LOST');
        if (STEP_RANK[this.state.step] >= STEP_RANK.S5_XR) {
          this.state.step = (this.state.calValid && !this.state.recalRequired) ? 'S7_READY' : 'S6_CAL';
        }
      }
      return this.state.step;
    }

    if (params.hasPose && !params.emulated) {
      this.xrLostSinceMs = null;
      this.xrEmulatedSinceMs = null;
      this.state.trackingState = 'tracking';
      this.clearError('XR_TRACKING_LOST');
      return this.state.step;
    }

    if (params.hasPose && params.emulated) {
      this.xrLostSinceMs = null;
      this.state.trackingState = 'limited';
      if (this.xrEmulatedSinceMs === null) this.xrEmulatedSinceMs = nowMs;
      if (nowMs - this.xrEmulatedSinceMs > 4500) {
        this.state.xrActive = false;
        this.setError('XR_TRACKING_LOST', 'AR tracking lost — move phone away from face / improve light');
        if (STEP_RANK[this.state.step] > STEP_RANK.S5_XR) {
          this.state.step = 'S5_XR';
        }
      }
      return this.state.step;
    }

    this.state.trackingState = 'lost';
    if (this.xrLostSinceMs === null) this.xrLostSinceMs = nowMs;

    if (nowMs - this.xrLostSinceMs > 1000) {
      this.state.xrActive = false;
      this.setError('XR_TRACKING_LOST', 'AR tracking lost — move phone away from face / improve light');
      if (STEP_RANK[this.state.step] > STEP_RANK.S5_XR) {
        this.state.step = 'S5_XR';
      }
    }
    return this.state.step;
  }

  public onXrEnded(): OnboardingStep {
    this.xrSessionLive = false;
    this.xrLostSinceMs = null;
    this.xrEmulatedSinceMs = null;
    if (this.state.xrActive) {
      this.state.xrActive = false;
      this.state.trackingState = 'none';
      this.state.calValid = false;
      this.state.calStep = 0;
      this.state.depth = { available: false, source: 'unavailable' };
      if (STEP_RANK[this.state.step] > STEP_RANK.S5_XR) {
        this.state.step = 'S5_XR';
      }
    }
    return this.state.step;
  }

  public onCalTap(
    calStepNum: 1 | 2,
    distM?: number,
    valid = true,
    errMsg?: string,
  ): OnboardingStep {
    if (calStepNum === 1) {
      this.state.calStep = 1;
      this.state.calValid = false;
      this.state.calDistanceM = undefined;
      this.clearError('CAL_DISTANCE_INVALID');
      if (STEP_RANK[this.state.step] >= STEP_RANK.S5_XR) {
        this.state.step = 'S6_CAL';
      }
      return this.state.step;
    }

    if (!valid) {
      this.state.calStep = 0;
      this.state.calValid = false;
      this.state.calDistanceM = distM;
      this.setError('CAL_DISTANCE_INVALID', errMsg ?? 'Points too close/far — repeat Tap 1 → Tap 2');
      this.state.step = 'S6_CAL';
      return this.state.step;
    }

    this.state.calStep = 2;
    this.state.calValid = true;
    this.state.calDistanceM = distM;
    this.state.recalRequired = false;
    this.clearError('CAL_DISTANCE_INVALID');
    this.clearError('RECALIBRATE_REQUIRED');
    if (STEP_RANK[this.state.step] >= STEP_RANK.S5_XR) {
      this.state.step = 'S7_READY';
    }
    return this.state.step;
  }

  public onPeerClosed(): OnboardingStep {
    this.state.linked = false;
    this.state.hostAcked = false;
    this.setError('LINK_LOST', 'Laptop PeerJS link closed — re-scan QR or reopen SonoBody tab');
    const target: OnboardingStep = this.state.hasRoom ? 'S2_LINKED' : 'S1_LINK';
    if (STEP_RANK[this.state.step] > STEP_RANK[target]) {
      this.state.step = target;
    }
    return this.state.step;
  }

  public onVisibilityHidden(): OnboardingStep {
    this.xrSessionLive = false;
    this.xrLostSinceMs = null;
    this.xrEmulatedSinceMs = null;
    if (this.state.xrActive) {
      this.state.xrActive = false;
      this.state.calValid = false;
      this.state.calStep = 0;
      this.state.trackingState = 'lost';
      this.setError('XR_TRACKING_LOST', 'App backgrounded — resume 6-DoF AR or Showcase mode');
      if (STEP_RANK[this.state.step] > STEP_RANK.S5_XR) {
        this.state.step = 'S5_XR';
      }
    }
    return this.state.step;
  }

  public onRecalibrateRequired(params: {
    region?: BodyRegionId | string;
    side?: BodyLaterality;
    reason?: string;
    detail?: string;
  }): OnboardingStep {
    if (params.region) this.state.region = params.region;
    if (params.side === 'left' || params.side === 'right') this.state.side = params.side;
    this.state.calStep = 0;
    this.state.calValid = false;
    this.state.calDistanceM = undefined;
    this.state.recalRequired = true;
    this.setError(
      'RECALIBRATE_REQUIRED',
      params.detail || `Re-calibrate for ${this.state.region} (${this.state.side})`,
    );

    if (this.state.xrActive && STEP_RANK[this.state.step] >= STEP_RANK.S6_CAL) {
      this.state.step = 'S6_CAL';
    } else if (this.state.showcaseMode && STEP_RANK[this.state.step] >= STEP_RANK.S4_TARE) {
      this.state.tared = false;
      this.state.tareStillMs = 0;
      this.state.step = 'S4_TARE';
    }
    return this.state.step;
  }

  public tickWatchdogs(nowMs: number): boolean {
    const prevStep = this.state.step;
    const prevErrs = this.state.errors.map((e) => e.code).join(',');

    if (this.state.step === 'S2_LINKED' && !this.state.hostAcked && this.lastAckWaitStartMs > 0) {
      if (nowMs - this.lastAckWaitStartMs > 3000) {
        this.setError('HOST_NO_ACK', 'Laptop not responding — is the SonoBody tab open?');
      }
    }

    if (this.state.step === 'S3_MOTION' && this.motionSampleCount === 0 && this.motionWaitStartMs > 0) {
      if (nowMs - this.motionWaitStartMs > 1500) {
        this.setError('MOTION_BLOCKED', 'Motion sensors blocked — enable Motion & Orientation access.');
      }
    }

    if (this.state.linked && this.lastHostHeartbeatMs > 0 && nowMs - this.lastHostHeartbeatMs > 2500) {
      this.state.linked = false;
      this.state.hostAcked = false;
      this.setError('LINK_LOST', 'Laptop heartbeat lost > 2.5 s — check Wi-Fi or tab focus.');
      if (STEP_RANK[this.state.step] > STEP_RANK.S2_LINKED) {
        this.state.step = 'S2_LINKED';
      }
    }

    if (
      this.state.imuLive &&
      this.lastImuSampleMs > 0 &&
      nowMs - this.lastImuSampleMs > 1200 &&
      STEP_RANK[this.state.step] > STEP_RANK.S3_MOTION &&
      !this.state.degraded.includes('motion_blocked_touch_gimbal')
    ) {
      this.state.imuLive = false;
      this.state.imuHz = 0;
      this.setError('IMU_STALL', 'Motion sensor stalled > 1 s — re-enable IMU.');
      if (STEP_RANK[this.state.step] > STEP_RANK.S3_MOTION) {
        this.state.step = 'S3_MOTION';
      }
    }

    if (this.state.xrActive) {
      const poseLostExpired = this.xrLostSinceMs !== null && nowMs - this.xrLostSinceMs > 1000;
      const emulatedExpired = this.xrEmulatedSinceMs !== null && nowMs - this.xrEmulatedSinceMs > 4500;
      if (poseLostExpired || emulatedExpired) {
        this.state.xrActive = false;
        this.state.trackingState = 'lost';
        this.setError('XR_TRACKING_LOST', 'AR tracking lost — move phone away from face / improve light');
        if (STEP_RANK[this.state.step] > STEP_RANK.S5_XR) {
          this.state.step = 'S5_XR';
        }
      }
    }

    const nextErrs = this.state.errors.map((e) => e.code).join(',');
    return prevStep !== this.state.step || prevErrs !== nextErrs;
  }

  public toPacket(room: string, sessionId: string) {
    return {
      v: 2 as const,
      type: 'onboarding_state' as const,
      room: room || 'LINK',
      sessionId,
      step: this.state.step,
      linked: this.state.linked,
      imuLive: this.state.imuLive,
      imuHz: this.state.imuHz,
      tared: this.state.tared,
      xrSupported: this.state.xrSupported,
      xrActive: this.state.xrActive,
      trackingState: this.state.trackingState,
      depth: { ...this.state.depth },
      calStep: this.state.calStep,
      calValid: this.state.calValid,
      calDistanceM: this.state.calDistanceM,
      showcaseMode: this.state.showcaseMode,
      degraded: [...this.state.degraded],
      errors: this.state.errors.map((e) => ({ ...e })),
      platform: this.state.platform,
      region: this.state.region,
      side: this.state.side,
    };
  }
}
