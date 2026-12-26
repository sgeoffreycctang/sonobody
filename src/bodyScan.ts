import * as THREE from 'three';
import PoseWorker from './poseWorker.ts?worker&inline';
import type { WorkerFaceAux, WorkerHandAux } from './poseWorker';
import { OneEuroFilter, type DetectedMarker } from './aruco';
import type { BodyLaterality, BodyRegionId } from './regions';
import {
  computeRawHeadOverlayPoints,
  estimateHeadYawFromLandmarks,
  extractHeadPoseFromFaceMatrix,
  fitHeadEllipsoidFromObject,
  projectHeadFaceToEllipsoid,
  unwrapRegionalLateralProjection,
  wrapAnglePi,
  type FaceHeadPose,
  type HeadEllipsoid,
} from './tracking/headProjection';
import {
  BodyRegistrationManager,
  REGION_ANATOMICAL_CORE_X_RIGHT,
} from './tracking/bodyRegistration';
import {
  assessMarkerEdgeQuality,
  ImuArucoCarryOver,
  shouldResetLearnedHandOffset,
} from './tracking/lateralFusion';

/* ------------------------------------------------------------------ Pose Constants */

export const POSE_IDX = {
  NOSE: 0,
  L_EYE: 2,
  R_EYE: 5,
  L_EAR: 7,
  R_EAR: 8,
  L_SHOULDER: 11,
  R_SHOULDER: 12,
  L_ELBOW: 13,
  R_ELBOW: 14,
  L_WRIST: 15,
  R_WRIST: 16,
  L_PINKY: 17,
  R_PINKY: 18,
  L_INDEX: 19,
  R_INDEX: 20,
  L_THUMB: 21,
  R_THUMB: 22,
  L_HIP: 23,
  R_HIP: 24,
  L_KNEE: 25,
  R_KNEE: 26,
  L_ANKLE: 27,
  R_ANKLE: 28,
} as const;

export interface PoseLandmark2D {
  x: number; // normalized [0..1]
  y: number; // normalized [0..1]
  z: number;
  visibility?: number;
}

export interface PointXY {
  x: number;
  y: number;
}

export type BodyAspect = 'ANTERIOR' | 'LATERAL' | 'POSTERIOR';
export type AspectOverride = 'auto' | BodyAspect;
export type BodyTrackingQuality = 'LOCKED' | 'SYNTHESIZED' | 'FROZEN' | 'HELD';

/** Complete synthesized biomechanical skeleton in image pixels. */
export interface SynthesizedSkeleton {
  head: PointXY;
  headCenter?: PointXY | null;
  lEar?: PointXY | null;
  rEar?: PointXY | null;
  neck: PointXY;
  sternum: PointXY;
  umbilicus: PointXY;
  pelvisMid: PointXY;
  rShoulder: PointXY;
  lShoulder: PointXY;
  rElbow: PointXY | null;
  lElbow: PointXY | null;
  rWrist: PointXY | null;
  lWrist: PointXY | null;
  rHand: PointXY | null;
  lHand: PointXY | null;
  rHip: PointXY;
  lHip: PointXY;
  rAsis: PointXY;
  lAsis: PointXY;
  pubis: PointXY;
  rTrochanter: PointXY;
  rKnee: PointXY;
  lKnee: PointXY;
  sternalNotch: PointXY;
  rAcromion: PointXY;
  lAcromion: PointXY;
  c6Neck: PointXY;
  rAxilla: PointXY;
  lAxilla: PointXY;
  headSynthesized: boolean;
  pelvisSynthesized: boolean;
  lockStrength: number; // [0..1]
}

export interface BodyScanEstimate {
  valid: boolean;
  calibratedLap: boolean;
  skeletonFrozen?: boolean;
  trackingQuality?: BodyTrackingQuality;
  region: BodyRegionId;
  side: BodyLaterality;
  aspect: BodyAspect;
  phiViewDeg: number; // 0 = Anterior, -90 = Right Lateral, +/-180 = Posterior
  headYawRad?: number;
  headPose?: FaceHeadPose | null;
  faceMidlinePx?: PointXY | null;
  tragionPx?: { L: PointXY | null; R: PointXY | null };
  nasionPx?: PointXY | null;
  mentonPx?: PointXY | null;
  fingertipPx?: { index: PointXY | null; thumb: PointXY | null };
  handConfidence?: number;
  arucoState?: 'frontal' | 'edge_on' | 'single' | 'lost';
  arucoConfidence?: number;
  fallbackReason?: string | null;
  visionBudgetDegraded?: boolean;
  faceReady?: boolean;
  handReady?: boolean;
  pxPerMeter: number;
  hipCenterPx: PointXY;
  leftHipPx: PointXY;
  sternalNotchPx: PointXY;
  acromionPx: PointXY;
  c6NeckPx: PointXY;
  axillaPx: PointXY;
  uCranPx: PointXY;
  uMedPx: PointXY;
  asisPx: PointXY;
  pubisPx: PointXY;
  skeleton?: SynthesizedSkeleton;
  calibratedHeadPx?: PointXY;
  calibratedKneePx?: PointXY;
  lapLandmarkPair?: string;
  probeTipPx: PointXY | null;
  probeSource: 'aruco' | 'hand' | 'hold' | 'none';
  handLandmarksPx: PointXY[];
  recommendedCamPos: [number, number, number];
  recommendedCamTarget: [number, number, number];
}

export interface RightHipTarget {
  point: THREE.Vector3;
  outwardNormal: THREE.Vector3;
  zone: string;
  autoPressMm: number;
  modelX: number;
  modelY: number;
}

// Anatomical reference dimensions from public/models/hip_v2_manifest.json (meters)
export const MODEL_RH_CENTER = new THREE.Vector3(0.0072, 0.0169, 0.0021); // Head of femur
// BlazePose 2D hip landmarks (23/24) sit on the external trochanteric / low-inguinal line (~2.3 cm below femoral head center)
export const BLAZEPOSE_HIP_MODEL_Y = -0.0060;
const MODEL_INTER_HIP_M = 0.1456; // 2 * (midline 0.0800 - 0.0072)
const MODEL_TORSO_M = 0.415;
const MODEL_FEMUR_M = 0.41;
const MODEL_SHOULDER_SPAN_M = 0.310;
const MODEL_ASIS_2D = { x: -0.0386, y: 0.0800 };
const MODEL_PUBIS_2D = { x: 0.0780, y: -0.0080 }; // Superior pubic symphysis / pubic crest
const MODEL_GT_2D = { x: -0.0680, y: -0.0080 };
const MODEL_AP_DIST_M = Math.hypot(MODEL_PUBIS_2D.x - MODEL_ASIS_2D.x, MODEL_PUBIS_2D.y - MODEL_ASIS_2D.y);
const MODEL_AP_ANGLE_RAD = Math.atan2(-(MODEL_PUBIS_2D.y - MODEL_ASIS_2D.y), MODEL_PUBIS_2D.x - MODEL_ASIS_2D.x);

/* ------------------------------------------------------------------ Off-Main-Thread Pose Worker Client */

function detectSoftwareWebGL(): boolean {
  try {
    const c = document.createElement('canvas');
    c.width = 8; c.height = 8;
    const gl = c.getContext('webgl2') || c.getContext('webgl');
    if (!gl) return true;
    const dbg = gl.getExtension('WEBGL_debug_renderer_info');
    if (dbg) {
      const ren = String(gl.getParameter(dbg.UNMASKED_RENDERER_WEBGL) || '');
      if (/swiftshader|llvmpipe|softpipe|mesa offscreen|microsoft basic/i.test(ren)) return true;
    }
    return false;
  } catch {
    return true;
  }
}

export interface PoseWorkerResult {
  lm: PoseLandmark2D[] | null;
  worldLm: PoseLandmark2D[] | null;
  seeded: boolean;
  inferred?: boolean;
  provenance?: 'measured' | 'inferred';
  captureTimestampMs?: number;
  receiveTimestampMs?: number;
  tsSec: number;
  face?: WorkerFaceAux | null;
  hands?: WorkerHandAux[] | null;
  avgInferMs?: number;
  visionBudgetDegraded?: boolean;
  faceReady?: boolean;
  handReady?: boolean;
}

export class PoseWorkerClient {
  private worker: Worker | null = null;
  private directLandmarker: any = null;
  private directLastTs = 0;
  private ready = false;
  private busy = false;
  private seq = 0;
  private lastSubmitMs = 0;
  private latest: PoseWorkerResult | null = null;
  private initPromise: Promise<void> | null = null;
  private submittedCaptureBySeq = new Map<number, number>();
  private auxReady = { face: false, hand: false };

  async init(): Promise<void> {
    if (this.ready) return;
    if (this.initPromise) return this.initPromise;

    this.initPromise = (async () => {
      let useLocalFull = false;
      let useLocalLite = false;
      let useLocalFace = false;
      let useLocalHand = false;
      if (location.protocol.startsWith('http')) {
        try {
          const rFull = await fetch('./mediapipe/pose_landmarker_full.task', { method: 'HEAD', cache: 'no-store' });
          useLocalFull = rFull.ok;
        } catch {}
        if (!useLocalFull) {
          try {
            const rLite = await fetch('./mediapipe/pose_landmarker_lite.task', { method: 'HEAD', cache: 'no-store' });
            useLocalLite = rLite.ok;
          } catch {}
        }
        try {
          const rFace = await fetch('./mediapipe/face_landmarker.task', { method: 'HEAD', cache: 'no-store' });
          useLocalFace = rFace.ok;
        } catch {}
        try {
          const rHand = await fetch('./mediapipe/hand_landmarker.task', { method: 'HEAD', cache: 'no-store' });
          useLocalHand = rHand.ok;
        } catch {}
      }

      const wasmBase = (useLocalFull || useLocalLite || useLocalFace || useLocalHand)
        ? new URL('./mediapipe', location.href).href.replace(/\/$/, '')
        : 'https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@1.3.0/wasm';

      const modelUrls: string[] = [];
      if (useLocalFull) modelUrls.push(new URL('./mediapipe/pose_landmarker_full.task', location.href).href);
      if (useLocalLite) modelUrls.push(new URL('./mediapipe/pose_landmarker_lite.task', location.href).href);
      modelUrls.push(
        'https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_full/float16/1/pose_landmarker_full.task',
        'https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_lite/float16/1/pose_landmarker_lite.task'
      );

      const faceModelUrls: string[] = [];
      if (useLocalFace) faceModelUrls.push(new URL('./mediapipe/face_landmarker.task', location.href).href);
      faceModelUrls.push(
        'https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task'
      );

      const handModelUrls: string[] = [];
      if (useLocalHand) handModelUrls.push(new URL('./mediapipe/hand_landmarker.task', location.href).href);
      handModelUrls.push(
        'https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task'
      );

      const ua = navigator.userAgent || '';
      const isSafariWebKit =
        (/AppleWebKit/i.test(ua) && !/Chrome|Chromium|Edg|OPR|Firefox|FxiOS|CriOS/i.test(ua)) ||
        /\b(iPad|iPhone|iPod)\b/i.test(ua) ||
        (navigator.platform === 'MacIntel' && (navigator.maxTouchPoints ?? 0) > 1);
      const preferCpu = detectSoftwareWebGL() || isSafariWebKit;

      try {
        const w = new PoseWorker();
        this.worker = w;

        await new Promise<void>((resolve, reject) => {
          w.onmessage = (ev: MessageEvent) => {
            const d = ev.data;
            if (!d) return;
            if (d.type === 'ready') {
              this.ready = true;
              this.auxReady = { face: !!d.faceReady, hand: !!d.handReady };
              resolve();
            } else if (d.type === 'error' && !this.ready) {
              reject(new Error(d.message || 'Pose worker init failed'));
            } else if (d.type === 'pose') {
              this.busy = false;
              const recvMs = performance.now();
              const seqNum = typeof d.seq === 'number' ? d.seq : -1;
              const recordedCapture = seqNum >= 0 ? this.submittedCaptureBySeq.get(seqNum) : undefined;
              if (seqNum >= 0) this.submittedCaptureBySeq.delete(seqNum);
              const captureTimestampMs =
                typeof d.captureTimestampMs === 'number' && Number.isFinite(d.captureTimestampMs)
                  ? d.captureTimestampMs
                  : (recordedCapture ?? recvMs);
              const inferred = Boolean(d.inferred || d.seeded);
              if (typeof d.seq === 'number' && d.seq >= this.minAcceptedSeq) {
                this.latest = {
                  lm: d.lm ?? null,
                  worldLm: d.worldLm ?? d.lm ?? null,
                  seeded: !!d.seeded,
                  inferred,
                  provenance: d.provenance === 'inferred' || inferred ? 'inferred' : 'measured',
                  captureTimestampMs,
                  receiveTimestampMs: recvMs,
                  tsSec: captureTimestampMs / 1000,
                  face: d.face ?? null,
                  hands: d.hands ?? null,
                  avgInferMs: d.avgInferMs,
                  visionBudgetDegraded: !!d.visionBudgetDegraded,
                  faceReady: d.faceReady ?? this.auxReady.face,
                  handReady: d.handReady ?? this.auxReady.hand,
                };
              }
              if (this.pendingAfterClear && this.worker) {
                const p = this.pendingAfterClear;
                this.pendingAfterClear = null;
                this.awaitingFreshAfterClear = false;
                this.busy = true;
                this.lastSubmitMs = performance.now();
                this.submittedCaptureBySeq.set(p.seq, p.tsMs);
                this.worker.postMessage(
                  { type: 'frame', bitmap: p.bitmap, tsMs: p.tsMs, captureTimestampMs: p.tsMs, hintTorsoX: p.hintTorsoX, seq: p.seq },
                  [p.bitmap]
                );
              }
            }
          };
          w.onerror = (err) => {
            this.busy = false;
            if (!this.ready) reject(new Error(err.message || 'Pose worker runtime error'));
          };
          w.postMessage({ type: 'init', wasmBase, modelUrls, preferCpu, faceModelUrls, handModelUrls });
        });
      } catch (workerErr) {
        if (this.worker) {
          try { this.worker.terminate(); } catch {}
          this.worker = null;
        }
        const mp = await import('@mediapipe/tasks-vision');
        const fileset = await mp.FilesetResolver.forVisionTasks(wasmBase);
        let created: any = null;
        for (const mUrl of modelUrls) {
          try {
            const resp = await fetch(mUrl);
            if (!resp.ok) continue;
            const buf = await resp.arrayBuffer();
            created = await mp.PoseLandmarker.createFromOptions(fileset, {
              baseOptions: { modelAssetBuffer: new Uint8Array(buf), delegate: 'CPU' },
              runningMode: 'VIDEO',
              numPoses: 1,
              minPoseDetectionConfidence: 0.25,
              minPosePresenceConfidence: 0.25,
              minTrackingConfidence: 0.25,
            });
            break;
          } catch {}
        }
        if (!created) throw workerErr;
        this.directLandmarker = created;
        this.directLastTs = 0;
        this.ready = true;
      }
    })().catch((err) => {
      this.initPromise = null;
      this.dispose();
      throw err;
    });

    return this.initPromise;
  }

  private minAcceptedSeq = 0;
  private awaitingFreshAfterClear = false;
  private pendingAfterClear: { bitmap: ImageBitmap; tsMs: number; hintTorsoX: number | null; seq: number } | null = null;

  isReady(): boolean {
    return this.ready;
  }

  canAcceptFrame(wallMs = performance.now()): boolean {
    if (!this.ready || (!this.worker && !this.directLandmarker)) return false;
    if (this.awaitingFreshAfterClear) return true;
    if (this.busy) return false;
    return this.lastSubmitMs === 0 || wallMs - this.lastSubmitMs >= 42;
  }

  /** Non-blocking frame submission (capped at ~22 Hz with zero backpressure queue buildup). */
  submitFrame(canvas: HTMLCanvasElement, nowMs: number, hintTorsoX: number | null, captureTimestampMs = nowMs): void {
    if (!this.ready || (!this.worker && !this.directLandmarker)) return;

    if (this.directLandmarker && !this.worker) {
      const wallMs = performance.now();
      if (this.lastSubmitMs > 0 && wallMs - this.lastSubmitMs < 42) return;
      this.lastSubmitMs = wallMs;
      const seq = ++this.seq;
      const intTs = Math.max(this.directLastTs + 1, Math.round(captureTimestampMs));
      this.directLastTs = intTs;
      try {
        const res = this.directLandmarker.detectForVideo(canvas, intTs);
        if (seq >= this.minAcceptedSeq) {
          const lm = res.landmarks?.[0] ?? null;
          this.latest = {
            lm,
            worldLm: res.worldLandmarks?.[0] ?? lm ?? null,
            seeded: false,
            inferred: false,
            provenance: 'measured',
            captureTimestampMs,
            receiveTimestampMs: performance.now(),
            tsSec: captureTimestampMs / 1000,
          };
        }
      } catch {}
      return;
    }

    if (typeof createImageBitmap !== 'function' || !this.worker) return;

    if (this.busy) {
      if (this.awaitingFreshAfterClear) {
        const seq = ++this.seq;
        createImageBitmap(canvas)
          .then((bitmap) => {
            if (!this.worker) {
              try { bitmap.close(); } catch {}
              return;
            }
            if (!this.busy) {
              this.awaitingFreshAfterClear = false;
              this.busy = true;
              this.lastSubmitMs = performance.now();
              this.submittedCaptureBySeq.set(seq, captureTimestampMs);
              this.worker.postMessage(
                { type: 'frame', bitmap, tsMs: captureTimestampMs, captureTimestampMs, hintTorsoX, seq },
                [bitmap]
              );
            } else {
              if (this.pendingAfterClear) {
                try { this.pendingAfterClear.bitmap.close(); } catch {}
              }
              this.pendingAfterClear = { bitmap, tsMs: captureTimestampMs, hintTorsoX, seq };
            }
          })
          .catch(() => {});
      }
      return;
    }

    const wallMs = performance.now();
    if (this.lastSubmitMs > 0 && wallMs - this.lastSubmitMs < 42) return;

    this.awaitingFreshAfterClear = false;
    this.busy = true;
    this.lastSubmitMs = wallMs;
    const seq = ++this.seq;
    this.submittedCaptureBySeq.set(seq, captureTimestampMs);
    createImageBitmap(canvas)
      .then((bitmap) => {
        if (!this.worker) {
          try { bitmap.close(); } catch {}
          this.busy = false;
          this.submittedCaptureBySeq.delete(seq);
          return;
        }
        this.worker.postMessage(
          { type: 'frame', bitmap, tsMs: captureTimestampMs, captureTimestampMs, hintTorsoX, seq },
          [bitmap]
        );
      })
      .catch(() => {
        this.busy = false;
        this.submittedCaptureBySeq.delete(seq);
      });
  }

  getLatest(): PoseWorkerResult | null {
    return this.latest;
  }

  clearLatest(): void {
    this.latest = null;
    this.lastSubmitMs = 0;
    this.minAcceptedSeq = this.seq + 1;
    this.awaitingFreshAfterClear = this.busy;
    this.submittedCaptureBySeq.clear();
    if (this.pendingAfterClear) {
      try { this.pendingAfterClear.bitmap.close(); } catch {}
      this.pendingAfterClear = null;
    }
    this.worker?.postMessage({ type: 'reset' });
  }

  dispose(): void {
    if (this.pendingAfterClear) {
      try { this.pendingAfterClear.bitmap.close(); } catch {}
      this.pendingAfterClear = null;
    }
    if (this.worker) {
      try { this.worker.terminate(); } catch {}
      this.worker = null;
    }
    if (this.directLandmarker) {
      try { this.directLandmarker.close(); } catch {}
      this.directLandmarker = null;
    }
    this.directLastTs = 0;
    this.ready = false;
    this.busy = false;
    this.awaitingFreshAfterClear = false;
    this.latest = null;
    this.lastSubmitMs = 0;
  }
}

let sharedWorkerClient: PoseWorkerClient | null = null;
export async function ensurePoseWorkerClient(): Promise<PoseWorkerClient> {
  if (!sharedWorkerClient) sharedWorkerClient = new PoseWorkerClient();
  await sharedWorkerClient.init();
  return sharedWorkerClient;
}

/* ------------------------------------------------------------------ Helpers */

function norm2(x: number, y: number): PointXY {
  const l = Math.hypot(x, y) || 1;
  return { x: x / l, y: y / l };
}

function clamp(v: number, lo: number, hi: number): number {
  return v < lo ? lo : v > hi ? hi : v;
}

function lerpPt(a: PointXY, b: PointXY, t: number): PointXY {
  return { x: a.x + (b.x - a.x) * t, y: a.y + (b.y - a.y) * t };
}

export interface HandWorkspaceGateParams {
  region: BodyRegionId;
  side: BodyLaterality;
  ptPx: PointXY;
  pxPerMeter: number;
  uCranPx: PointXY;
  uMedPx: PointXY;
  headAnchorPx?: PointXY | null;
  sternalNotchPx?: PointXY | null;
  shoulderCenterPx?: PointXY | null;
  activeShoulderPx?: PointXY | null;
  activeElbowPx?: PointXY | null;
  activeWristPx?: PointXY | null;
  hipCenterPx: PointXY;
  leftHipPx: PointXY;
  activeKneePx?: PointXY | null;
  activeAnklePx?: PointXY | null;
}

export interface HandWorkspaceGateResult {
  accepted: boolean;
  distM: number;
}

function pointToSegmentDistPx(p: PointXY, a: PointXY, b: PointXY): number {
  const vx = b.x - a.x;
  const vy = b.y - a.y;
  const lenSq = vx * vx + vy * vy;
  if (lenSq < 1e-6) return Math.hypot(p.x - a.x, p.y - a.y);
  const t = clamp(((p.x - a.x) * vx + (p.y - a.y) * vy) / lenSq, 0, 1);
  return Math.hypot(p.x - (a.x + t * vx), p.y - (a.y + t * vy));
}

function minPolylineDistM(ptPx: PointXY, pts: readonly PointXY[], scale: number): number {
  if (pts.length === 0) return Infinity;
  if (pts.length === 1) return Math.hypot(ptPx.x - pts[0].x, ptPx.y - pts[0].y) / scale;
  let bestPx = Infinity;
  for (let i = 0; i < pts.length - 1; i++) {
    const d = pointToSegmentDistPx(ptPx, pts[i], pts[i + 1]);
    if (d < bestPx) bestPx = d;
  }
  return bestPx / scale;
}

/**
 * Pure 7-region anatomical workspace gate for scanning-hand candidates (BlazePose & 21-point HandLandmarker).
 * Replaces the legacy 2-branch hip-anchored gate so thorax/spine/limb/lateral-hip scans accept valid hands
 * while still rejecting background/face false positives on lower-body scans.
 */
export function isHandCandidateInRegionWorkspace(
  params: HandWorkspaceGateParams,
): HandWorkspaceGateResult {
  const {
    region,
    side,
    ptPx,
    pxPerMeter,
    uCranPx,
    uMedPx,
    headAnchorPx,
    sternalNotchPx,
    shoulderCenterPx,
    activeShoulderPx,
    activeElbowPx,
    activeWristPx,
    hipCenterPx,
    leftHipPx,
    activeKneePx,
    activeAnklePx,
  } = params;

  if (!Number.isFinite(ptPx.x) || !Number.isFinite(ptPx.y) || !Number.isFinite(pxPerMeter)) {
    return { accepted: false, distM: Infinity };
  }

  const scale = Math.max(40, pxPerMeter);
  const uMedTowardMid = side === 'left' ? { x: -uMedPx.x, y: -uMedPx.y } : uMedPx;
  const pelvisMid = lerpPt(hipCenterPx, leftHipPx, 0.5);
  const shCenter =
    shoulderCenterPx ??
    sternalNotchPx ?? {
      x: pelvisMid.x + uCranPx.x * 0.46 * scale,
      y: pelvisMid.y + uCranPx.y * 0.46 * scale,
    };
  const activeHip = side === 'left' ? leftHipPx : hipCenterPx;
  const activeShoulder = activeShoulderPx ?? sternalNotchPx ?? shCenter;

  if (region === 'head_face' || region === 'neck_bp') {
    const shRef = sternalNotchPx ?? shCenter;
    const latAnchor =
      region === 'head_face'
        ? (headAnchorPx ?? shCenter)
        : (activeShoulderPx && sternalNotchPx ? lerpPt(sternalNotchPx, activeShoulderPx, 0.52) : shCenter);
    const yFromShoulderM = ((ptPx.x - shRef.x) * uCranPx.x + (ptPx.y - shRef.y) * uCranPx.y) / scale;
    const dx = ptPx.x - latAnchor.x;
    const dy = ptPx.y - latAnchor.y;
    const latRelM = Math.abs((dx * uMedPx.x + dy * uMedPx.y) / scale);
    const yAnchorM = (dx * uCranPx.x + dy * uCranPx.y) / scale;
    if (latRelM > 0.46 || yFromShoulderM < -0.24 || yFromShoulderM > 0.44) {
      return { accepted: false, distM: Infinity };
    }
    return { accepted: true, distM: Math.hypot(latRelM, yAnchorM) };
  }

  if (region === 'thorax_abd') {
    const midTorso = lerpPt(shCenter, pelvisMid, 0.5);
    const dx = ptPx.x - midTorso.x;
    const dy = ptPx.y - midTorso.y;
    const yRelM = (dx * uCranPx.x + dy * uCranPx.y) / scale;
    const xRelM = (dx * uMedPx.x + dy * uMedPx.y) / scale;
    if (yRelM < -0.34 || yRelM > 0.38 || Math.abs(xRelM) > 0.48) {
      return { accepted: false, distM: Infinity };
    }
    return { accepted: true, distM: Math.hypot(xRelM, yRelM) };
  }

  if (region === 'spine_pain') {
    const midLumbar = lerpPt(pelvisMid, shCenter, 0.25);
    const dx = ptPx.x - midLumbar.x;
    const dy = ptPx.y - midLumbar.y;
    const yRelM = (dx * uCranPx.x + dy * uCranPx.y) / scale;
    const xRelM = (dx * uMedPx.x + dy * uMedPx.y) / scale;
    if (yRelM < -0.30 || yRelM > 0.42 || Math.abs(xRelM) > 0.46) {
      return { accepted: false, distM: Infinity };
    }
    return { accepted: true, distM: Math.hypot(xRelM, yRelM) };
  }

  if (region === 'lower_limb') {
    const chain: PointXY[] = [activeHip];
    if (activeKneePx) chain.push(activeKneePx);
    if (activeAnklePx) chain.push(activeAnklePx);
    if (chain.length >= 2) {
      const distM = minPolylineDistM(ptPx, chain, scale);
      return distM <= 0.38 ? { accepted: true, distM } : { accepted: false, distM: Infinity };
    }
    // Fallback vertical span along cranial axis (+Y up => [-0.95m distal ankle, +0.15m above hip];
    // in standard image coords with +Y down this corresponds to [activeHip.y - 0.15*scale, activeHip.y + 0.95*scale]).
    const dx = ptPx.x - activeHip.x;
    const dy = ptPx.y - activeHip.y;
    const yRelM = (dx * uCranPx.x + dy * uCranPx.y) / scale;
    const latRelM = Math.abs((dx * uMedPx.x + dy * uMedPx.y) / scale);
    if (yRelM < -0.95 || yRelM > 0.15 || latRelM > 0.38) {
      return { accepted: false, distM: Infinity };
    }
    return { accepted: true, distM: latRelM };
  }

  if (region === 'upper_limb') {
    const chain: PointXY[] = [activeShoulder];
    if (activeElbowPx) chain.push(activeElbowPx);
    if (activeWristPx) chain.push(activeWristPx);
    if (chain.length >= 2) {
      const distM = minPolylineDistM(ptPx, chain, scale);
      return distM <= 0.38 ? { accepted: true, distM } : { accepted: false, distM: Infinity };
    }
    const dx = ptPx.x - activeShoulder.x;
    const dy = ptPx.y - activeShoulder.y;
    const yRelM = (dx * uCranPx.x + dy * uCranPx.y) / scale;
    const latRelM = Math.abs((dx * uMedPx.x + dy * uMedPx.y) / scale);
    if (yRelM < -0.65 || yRelM > 0.22 || latRelM > 0.45) {
      return { accepted: false, distM: Infinity };
    }
    return { accepted: true, distM: Math.hypot(latRelM, yRelM) };
  }

  // hip
  const dx = ptPx.x - activeHip.x;
  const dy = ptPx.y - activeHip.y;
  const yRelM = (dx * uCranPx.x + dy * uCranPx.y) / scale;
  const sHorizM = (dx * uMedTowardMid.x + dy * uMedTowardMid.y) / scale;
  if (yRelM < -0.40 || yRelM > 0.28 || sHorizM < -0.48 || sHorizM > 0.38) {
    return { accepted: false, distM: Infinity };
  }
  return { accepted: true, distM: Math.hypot(sHorizM, yRelM) };
}

export const REGION_LATERAL_CENTER_X: Record<BodyRegionId, number> = {
  head_face: 0.0,
  neck_bp: -0.085,
  thorax_abd: -0.065,
  spine_pain: 0.0,
  hip: -0.082,
  lower_limb: -0.078,
  upper_limb: -0.235,
};

export const MODEL_STERNAL_WORLD = new THREE.Vector3(0.0, 0.4039, 0.0408);
export const MODEL_ACROMION_WORLD_R = new THREE.Vector3(-0.1617, 0.4150, -0.0473);
export const MODEL_CORACOID_WORLD_R = new THREE.Vector3(-0.1749, 0.3907, 0.0004);
export const MODEL_UPPER_AP_DIST_M = MODEL_STERNAL_WORLD.distanceTo(MODEL_ACROMION_WORLD_R);

export function aspectCameraPose(
  aspect: BodyAspect,
  region: BodyRegionId = 'hip',
  side: BodyLaterality = 'right',
  podOffset: THREE.Vector3 = new THREE.Vector3()
): { pos: [number, number, number]; target: [number, number, number] } {
  const s = side === 'left' ? -1 : 1;
  const latRefX = Math.abs(podOffset.x) > 1e-6 ? podOffset.x : REGION_LATERAL_CENTER_X[region];
  const ox = s * latRefX;
  const oy = podOffset.y;
  const oz = podOffset.z;
  if (region === 'neck_bp') {
    const tx = s * -0.095;
    const ty = 0.405;
    if (aspect === 'POSTERIOR') {
      return { pos: [s * -0.22, ty + 0.06, -0.44], target: [tx, ty, -0.03] };
    }
    if (aspect === 'LATERAL') {
      return { pos: [s * -0.44, ty + 0.05, 0.14], target: [tx, ty, 0.0] };
    }
    return { pos: [s * -0.18, ty + 0.07, 0.44], target: [tx, ty, 0.02] };
  }
  const d = region === 'head_face' ? 0.42 : (region === 'thorax_abd' || region === 'lower_limb' ? 0.58 : (region === 'upper_limb' ? 0.54 : 0.46));
  if (aspect === 'POSTERIOR') {
    return { pos: [ox + s * -0.18, oy + 0.08, oz - d], target: [ox, oy - 0.02, oz - 0.02] };
  }
  if (aspect === 'LATERAL') {
    return { pos: [ox + s * -d, oy + 0.08, oz + 0.04], target: [ox + s * -0.01, oy, oz] };
  }
  return { pos: [ox + s * -0.15, oy + 0.10, oz + (d - 0.03)], target: [ox, oy + 0.005, oz + 0.02] };
}

export function classifyRightHipZone(
  hitPt: THREE.Vector3,
  outNormal: THREE.Vector3,
  side: BodyLaterality = 'right',
  podWorldOffset?: THREE.Vector3
): { zone: string; autoPressMm: number } {
  const s = side === 'left' ? -1 : 1;
  const latOff = podWorldOffset && Math.abs(podWorldOffset.x) > 1e-6 ? podWorldOffset.x : REGION_LATERAL_CENTER_X.hip;
  const lx = hitPt.x * s - latOff;
  const y = podWorldOffset ? (hitPt.y - podWorldOffset.y) : hitPt.y;
  const nx = outNormal.x * s;
  if (outNormal.z < -0.35) {
    return { zone: 'Posterior Subgluteal · PHPN / Sciatic', autoPressMm: 17 };
  }
  if (nx < -0.68) {
    return { zone: 'Lateral Hip · Greater Trochanter', autoPressMm: 10 };
  }
  if (y > 0.045 && lx < 0.012) {
    return { zone: 'Supra-Inguinal · S-FICB / ASIS', autoPressMm: 7 };
  }
  if (y >= 0.008 && y <= 0.048) {
    return { zone: 'Inguinal Brim · PENG (AIIS–IPE)', autoPressMm: 12 };
  }
  if (y >= -0.022 && y < 0.008 && lx >= -0.025) {
    return { zone: 'Inguinal Crease · I-FICB / FEM', autoPressMm: 8 };
  }
  if (y < -0.015 && lx > 0.008) {
    return { zone: 'Inferomedial · IMA / Pectineus', autoPressMm: 9 };
  }
  return { zone: 'Anterior Hip · Femoral Head–Neck (IA)', autoPressMm: 12 };
}

export function classifyNeckBpZone(
  worldPt: THREE.Vector3,
  outNormal: THREE.Vector3,
  side: BodyLaterality = 'right'
): { zone: string; autoPressMm: number } {
  const s = side === 'left' ? -1 : 1;
  const rx = worldPt.x * s;
  const y = worldPt.y;
  const onx = outNormal.x * s;
  const nz = outNormal.z;

  if (nz < -0.35 && rx < -0.065) {
    return { zone: 'Posterior Shoulder · SSB (Suprascapular)', autoPressMm: 9 };
  }
  if (y > 0.456) {
    if (onx < -0.62) {
      return { zone: 'Lateral Neck (Mid-SCM) · SCP (Superficial Cervical)', autoPressMm: 5 };
    }
    return { zone: 'Interscalene Groove (C5–C7) · ISB', autoPressMm: 6 };
  }
  if (y >= 0.415 && y <= 0.456) {
    if (rx < -0.088) {
      return { zone: 'Supraclavicular Fossa · SCB (Corner Pocket)', autoPressMm: 6 };
    }
    return { zone: 'Supraclavicular / Superior Trunk · STB', autoPressMm: 6 };
  }
  if (rx < -0.128 && y < 0.368) {
    return { zone: 'Axilla (Abducted Arm) · AXB (4-Nerve)', autoPressMm: 6 };
  }
  if (y >= 0.362 && y < 0.415) {
    return { zone: 'Infraclavicular (Coracoid) · CCB', autoPressMm: 9 };
  }
  return { zone: 'Cervicobrachial · Brachial Plexus', autoPressMm: 6 };
}

export function classifyThoraxAbdZone(
  hitPt: THREE.Vector3,
  outNormal: THREE.Vector3,
  side: BodyLaterality = 'right',
  podWorldOffset?: THREE.Vector3
): { zone: string; autoPressMm: number } {
  const s = side === 'left' ? -1 : 1;
  const latOff = podWorldOffset && Math.abs(podWorldOffset.x) > 1e-6 ? podWorldOffset.x : REGION_LATERAL_CENTER_X.thorax_abd;
  const lx = hitPt.x * s - latOff;
  const ly = podWorldOffset ? (hitPt.y - podWorldOffset.y) : hitPt.y;
  const nx = outNormal.x * s;
  const nz = outNormal.z;

  if (nz < -0.35 && ly > 0.05) {
    return { zone: 'Posterior Thoracic · ESP (T5 TP)', autoPressMm: 8 };
  }
  if (nx < -0.62 && ly > 0.02) {
    return { zone: 'Mid-Axillary Chest · SAP (5th–6th Rib)', autoPressMm: 5 };
  }
  if (ly > 0.04 && nz >= -0.35) {
    return { zone: 'Infraclavicular Fold · PECS I / II', autoPressMm: 6 };
  }
  if (nx < -0.56 || nz < -0.35) {
    return { zone: 'Posterolateral Flank · QLB / Shamrock', autoPressMm: 8 };
  }
  if (ly <= 0.04 && lx > -0.02) {
    return { zone: 'Paramedian Abdomen · RSB (Rectus Sheath)', autoPressMm: 5 };
  }
  return { zone: 'Lateral Flank · TAP (Abdominal Wall)', autoPressMm: 6 };
}

export function classifySpinePainZone(
  hitPt: THREE.Vector3,
  _outNormal: THREE.Vector3,
  side: BodyLaterality = 'right',
  podWorldOffset?: THREE.Vector3
): { zone: string; autoPressMm: number } {
  const s = side === 'left' ? -1 : 1;
  const lx = podWorldOffset ? (hitPt.x * s - podWorldOffset.x) : hitPt.x * s;
  const ly = podWorldOffset ? (hitPt.y - podWorldOffset.y) : hitPt.y;

  if (ly < -0.055) {
    return { zone: 'Sacral Hiatus · Caudal Epidural', autoPressMm: 5 };
  }
  if (lx < -0.024 && ly < 0.015) {
    return { zone: 'Posterior PSIS–Sacrum · SIJ Injection', autoPressMm: 9 };
  }
  if (Math.abs(lx) < 0.022 && ly >= 0.02) {
    return { zone: 'Paramedian L3–L4 · Lumbar Neuraxial (PSO)', autoPressMm: 10 };
  }
  return { zone: 'L5 SAP–TP Groove · Lumbar MBB / Facet', autoPressMm: 9 };
}

export function classifyLowerLimbZone(
  hitPt: THREE.Vector3,
  outNormal: THREE.Vector3,
  side: BodyLaterality = 'right',
  podWorldOffset?: THREE.Vector3
): { zone: string; autoPressMm: number } {
  const s = side === 'left' ? -1 : 1;
  const ly = podWorldOffset ? (hitPt.y - podWorldOffset.y) : hitPt.y;
  const nx = outNormal.x * s;
  const nz = outNormal.z;

  if (ly > 0.16) {
    return { zone: 'Anteromedial Thigh · Adductor Canal (ACB)', autoPressMm: 6 };
  }
  if (ly >= 0.03) {
    if (nz < -0.25) {
      return { zone: 'Distal Posterior Thigh · Popliteal Sciatic (POP)', autoPressMm: 7 };
    }
    return { zone: 'Posteromedial Condyle · iPACK Knee', autoPressMm: 8 };
  }
  if (ly < -0.12 && nx > 0.35) {
    return { zone: 'Medial Retromalleolar · Ankle PTN', autoPressMm: 4 };
  }
  return { zone: 'Anterior Ankle Crease · Ankle DPN', autoPressMm: 4 };
}

export function classifyHeadFaceZone(
  hitPt: THREE.Vector3,
  outNormal: THREE.Vector3,
  side: BodyLaterality = 'right',
  podWorldOffset?: THREE.Vector3
): { zone: string; autoPressMm: number } {
  const s = side === 'left' ? -1 : 1;
  const latOff = podWorldOffset && Math.abs(podWorldOffset.x) > 1e-6 ? podWorldOffset.x : REGION_LATERAL_CENTER_X.head_face;
  const lx = hitPt.x * s - latOff;
  const ly = podWorldOffset ? (hitPt.y - podWorldOffset.y) : hitPt.y;
  const nx = outNormal.x * s;
  const nz = outNormal.z;

  if (nz < -0.35) {
    return { zone: 'Suboccipital (C1–C2) · GON / Obliquus Inf.', autoPressMm: 6 };
  }
  if (ly > 0.030) {
    return { zone: 'Supraorbital Rim · SON', autoPressMm: 3 };
  }
  if (ly >= -0.025 && nx < -0.58) {
    if (ly > -0.004) return { zone: 'Preauricular · TMJ / Auriculotemporal', autoPressMm: 4 };
    return { zone: 'Parotideomasseteric · Parotid & CN VII', autoPressMm: 4 };
  }
  if (ly >= -0.015 && nz > 0.45) {
    if (Math.abs(lx) < 0.045) return { zone: 'Infraorbital Foramen · ION', autoPressMm: 3 };
    return { zone: 'Infrazygomatic / PPF · Maxillary V2', autoPressMm: 6 };
  }
  if (ly < -0.055 || (ly < -0.035 && nx > -0.35)) {
    return { zone: 'Submandibular Triangle · Submandibular Gland', autoPressMm: 5 };
  }
  return { zone: 'Anterior Mandible · Mental Nerve', autoPressMm: 3 };
}

export function classifyUpperLimbZone(
  hitPt: THREE.Vector3,
  outNormal: THREE.Vector3,
  side: BodyLaterality = 'right',
  podWorldOffset?: THREE.Vector3
): { zone: string; autoPressMm: number } {
  const ly = podWorldOffset ? (hitPt.y - podWorldOffset.y) : hitPt.y;
  const nz = outNormal.z;

  if (ly > 0.22) {
    return { zone: 'Mid-Arm · Brachial / Radial Spiral Groove', autoPressMm: 5 };
  }
  if (ly >= 0.09) {
    if (nz < -0.25) {
      return { zone: 'Posterolateral Elbow · Cubital Tunnel / Radial n.', autoPressMm: 4 };
    }
    return { zone: 'Cubital Fossa · Median n. & Brachial a.', autoPressMm: 4 };
  }
  if (ly >= -0.06) {
    return { zone: 'Mid-Forearm · Ulnar & Anterior Interosseous', autoPressMm: 4 };
  }
  if (ly >= -0.16) {
    return { zone: 'Volar Wrist · Carpal Tunnel (Median n.) / Guyon Canal', autoPressMm: 3 };
  }
  return { zone: 'Palmar / Dorsal Hand · Metacarpal & Digital Bundles', autoPressMm: 3 };
}

export function classifyRegionZone(
  region: BodyRegionId,
  hitPt: THREE.Vector3,
  outNormal: THREE.Vector3,
  side: BodyLaterality = 'right',
  podWorldOffset?: THREE.Vector3
): { zone: string; autoPressMm: number } {
  if (region === 'head_face') return classifyHeadFaceZone(hitPt, outNormal, side, podWorldOffset);
  if (region === 'neck_bp') return classifyNeckBpZone(hitPt, outNormal, side);
  if (region === 'thorax_abd') return classifyThoraxAbdZone(hitPt, outNormal, side, podWorldOffset);
  if (region === 'spine_pain') return classifySpinePainZone(hitPt, outNormal, side, podWorldOffset);
  if (region === 'lower_limb') return classifyLowerLimbZone(hitPt, outNormal, side, podWorldOffset);
  if (region === 'upper_limb') return classifyUpperLimbZone(hitPt, outNormal, side, podWorldOffset);
  return classifyRightHipZone(hitPt, outNormal, side, podWorldOffset);
}

/* ------------------------------------------------------------------ Whole-Skeleton Biomechanical Mapper */

interface LockedSkeletonState {
  skeleton: SynthesizedSkeleton;
  hipCenterPx: PointXY;
  leftHipPx: PointXY;
  uCranPx: PointXY;
  uMedPx: PointXY;
  pxPerMeter: number;
  torsoLenPx: number;
  phiRad: number;
  headYawRad?: number;
  ts: number;
  lockCount: number;
}

class PointFilter2D {
  private fx: OneEuroFilter;
  private fy: OneEuroFilter;
  private deadbandPx: number;
  private last: PointXY | null = null;

  constructor(minCutoff: number, beta: number, deadbandPx = 0) {
    this.fx = new OneEuroFilter(minCutoff, beta);
    this.fy = new OneEuroFilter(minCutoff, beta);
    this.deadbandPx = deadbandPx;
  }

  reset(): void {
    this.fx.reset();
    this.fy.reset();
    this.last = null;
  }

  filter(pt: PointXY, tSec: number): PointXY {
    const x = this.fx.filter(pt.x, tSec);
    const y = this.fy.filter(pt.y, tSec);
    if (this.last && this.deadbandPx > 0) {
      const d = Math.hypot(x - this.last.x, y - this.last.y);
      if (d < this.deadbandPx) return this.last;
    }
    this.last = { x, y };
    return this.last;
  }
}

export interface LapCalibrationOptions {
  presetId?: string;
  tap1Label?: string;
  tap2Label?: string;
  calWorld1?: readonly [number, number, number];
  calWorld2?: readonly [number, number, number];
  landmark2Kind?: 'acromion' | 'coracoid' | 'tragus' | 'mastoid' | 'asis' | 'pubis' | 'l3_spinous' | 'med_malleolus';
}

interface RegionCalibrationAnchorPair {
  pairId: string;
  p1WorldRightM: readonly [number, number, number];
  p2WorldRightM: readonly [number, number, number];
  posterior: boolean;
}

const REGION_SKIN_CALIBRATION_PAIRS: Record<BodyRegionId, RegionCalibrationAnchorPair> = {
  head_face: {
    pairId: 'nasion_to_tragus_skin',
    p1WorldRightM: [0.0, 0.625, 0.095],
    p2WorldRightM: [-0.078, 0.562, 0.002],
    posterior: false,
  },
  neck_bp: {
    pairId: 'sternal_notch_to_acromion_skin',
    p1WorldRightM: [0.0, 0.404, 0.049],
    p2WorldRightM: [-0.172, 0.422, -0.047],
    posterior: false,
  },
  thorax_abd: {
    pairId: 'xiphoid_to_asis_skin',
    p1WorldRightM: [0.0, 0.235, 0.118],
    p2WorldRightM: [-0.127, -0.055, 0.074],
    posterior: false,
  },
  spine_pain: {
    pairId: 'psis_to_l3_spinous_skin',
    p1WorldRightM: [-0.049, -0.042, -0.098],
    p2WorldRightM: [0.0, 0.030, -0.086],
    posterior: true,
  },
  hip: {
    pairId: 'asis_to_pubis_skin',
    p1WorldRightM: [-0.127, -0.055, 0.074],
    p2WorldRightM: [0.0, -0.156, 0.062],
    posterior: false,
  },
  lower_limb: {
    pairId: 'med_fem_condyle_to_med_malleolus_skin',
    p1WorldRightM: [-0.038, -0.548, 0.008],
    p2WorldRightM: [-0.032, -0.915, -0.010],
    posterior: false,
  },
  upper_limb: {
    pairId: 'lat_epicondyle_to_ulnar_styloid_skin',
    p1WorldRightM: [-0.255, 0.115, -0.032],
    p2WorldRightM: [-0.265, -0.145, -0.025],
    posterior: false,
  },
};

export class BodyHipMapper {
  private lapCal: {
    asis: PointXY;
    pubis: PointXY;
    w: number;
    h: number;
    region: BodyRegionId;
    side: BodyLaterality;
    options?: LapCalibrationOptions;
  } | null = null;
  private tareOffsetM = new THREE.Vector3();
  private overridePose: { lm: PoseLandmark2D[]; worldLm?: PoseLandmark2D[] } | null = null;
  private flipLR = false;
  private skeletonFrozen = false;
  private activeRegion: BodyRegionId = 'hip';
  private activeSide: BodyLaterality = 'right';
  private podWorldOffset = new THREE.Vector3();

  setActiveRegion(region: BodyRegionId, podWorldOffset: THREE.Vector3, side: BodyLaterality = this.activeSide): void {
    const regionOrSideChanged = this.activeRegion !== region || this.activeSide !== side;
    const changed = regionOrSideChanged || this.podWorldOffset.distanceTo(podWorldOffset) > 1e-4;
    this.activeRegion = region;
    this.activeSide = side;
    this.podWorldOffset.copy(podWorldOffset);
    if (changed) {
      if (regionOrSideChanged && this.lapCal && (this.lapCal.region !== region || this.lapCal.side !== side)) {
        this.lapCal = null;
      }
      this.lastValidProbePx = null;
      this.lastTarget3D = null;
      this.tareOffsetM.set(0, 0, 0);
      if (regionOrSideChanged) {
        this.learnedHandOffset = null;
        this.learnedHandOffsetQuat = null;
        this.imuCarry.reset();
      }
      this.fProbe2D.reset();
      this.fModX.reset();
      this.fModY.reset();
      this.fModZ.reset();
    }
  }

  setActiveLaterality(side: BodyLaterality): void {
    if (this.activeSide === side) return;
    this.activeSide = side;
    if (this.lapCal && this.lapCal.side !== side) {
      this.lapCal = null;
    }
    this.lastValidProbePx = null;
    this.lastTarget3D = null;
    this.learnedHandOffset = null;
    this.learnedHandOffsetQuat = null;
    this.imuCarry.reset();
    this.tareOffsetM.set(0, 0, 0);
    this.fProbe2D.reset();
    this.fModX.reset();
    this.fModY.reset();
    this.fModZ.reset();
  }

  getActiveRegion(): BodyRegionId {
    return this.activeRegion;
  }

  getActiveLaterality(): BodyLaterality {
    return this.activeSide;
  }

  getPodWorldOffset(): THREE.Vector3 {
    return this.podWorldOffset;
  }

  private locked: LockedSkeletonState | null = null;
  private reacquireCand: { sternum: PointXY; pelvis: PointXY; streak: number } | null = null;
  private confirmedAspect: BodyAspect = 'ANTERIOR';
  private pendingAspect: { aspect: BodyAspect; sinceSec: number } | null = null;
  private aspectOverride: AspectOverride = 'auto';

  // Low-jitter whole-skeleton landmark filters
  private fHead = new PointFilter2D(0.65, 0.012, 0.8);
  private fLEar = new PointFilter2D(0.65, 0.015, 0.8);
  private fREar = new PointFilter2D(0.65, 0.015, 0.8);
  private fSternum = new PointFilter2D(0.65, 0.012, 0.8);
  private fRSh = new PointFilter2D(0.65, 0.012, 0.8);
  private fLSh = new PointFilter2D(0.65, 0.012, 0.8);
  private fRHip = new PointFilter2D(0.60, 0.012, 1.0);
  private fLHip = new PointFilter2D(0.60, 0.012, 1.0);
  private fRKnee = new PointFilter2D(0.65, 0.012, 1.0);
  private fLKnee = new PointFilter2D(0.65, 0.012, 1.0);
  private fRElbow = new PointFilter2D(0.95, 0.02, 0.6);
  private fLElbow = new PointFilter2D(0.95, 0.02, 0.6);
  private fRWrist = new PointFilter2D(0.95, 0.02, 0.6);
  private fLWrist = new PointFilter2D(0.95, 0.02, 0.6);

  private cachedHeadSkin: THREE.Object3D | null = null;
  private cachedHeadEllipsoid: HeadEllipsoid | null = null;
  private cachedSkinObj: THREE.Object3D | null = null;
  private cachedSkinBox: THREE.Box3 | null = null;

  private fScale = new OneEuroFilter(0.75, 0.012);
  private fCosPhi = new OneEuroFilter(0.90, 0.018);
  private fSinPhi = new OneEuroFilter(0.90, 0.018);

  // Scanning-hand & probe contact filters (smooth, tremor-free)
  private learnedHandOffset: PointXY | null = null;
  private learnedHandOffsetQuat: THREE.Quaternion | null = null;
  private imuCarry = new ImuArucoCarryOver();
  private phoneImuHint: {
    live: boolean;
    quat: THREE.Quaternion;
    beamAzimuthRad: number;
    beamWorld?: THREE.Vector3 | null;
    tsMs: number;
  } | null = null;
  private activeHandSide: 'R' | 'L' | null = null;
  private lastValidProbePx: { pt: PointXY; ts: number; handPts: PointXY[] } | null = null;
  private fProbe2D = new PointFilter2D(0.72, 0.020, 1.6);

  private latestVisionAux: {
    face?: WorkerFaceAux | null;
    hands?: WorkerHandAux[] | null;
    faceReady?: boolean;
    handReady?: boolean;
    visionBudgetDegraded?: boolean;
    tsSec?: number;
  } | null = null;
  private headRegMgr = new BodyRegistrationManager();

  setPhoneImuHint(
    hint: {
      live: boolean;
      quat: THREE.Quaternion;
      beamAzimuthRad: number;
      beamWorld?: THREE.Vector3 | null;
      tsMs: number;
    } | null,
  ): void {
    if (!hint) {
      this.phoneImuHint = null;
      return;
    }
    this.phoneImuHint = {
      live: hint.live,
      quat: hint.quat.clone().normalize(),
      beamAzimuthRad: hint.beamAzimuthRad,
      beamWorld: hint.beamWorld ? hint.beamWorld.clone().normalize() : null,
      tsMs: hint.tsMs,
    };
  }

  setVisionAux(
    aux: {
      face?: WorkerFaceAux | null;
      hands?: WorkerHandAux[] | null;
      faceReady?: boolean;
      handReady?: boolean;
      visionBudgetDegraded?: boolean;
      tsSec?: number;
    } | null,
  ): void {
    this.latestVisionAux = aux;
  }

  // 3D skin-projection & surface-normal filters + physiological slew-rate clamp
  private fModX = new OneEuroFilter(0.75, 0.022);
  private fModY = new OneEuroFilter(0.75, 0.022);
  private fModZ = new OneEuroFilter(0.75, 0.022);
  private fNormX = new OneEuroFilter(0.55, 0.014);
  private fNormY = new OneEuroFilter(0.55, 0.014);
  private fNormZ = new OneEuroFilter(0.55, 0.014);
  private lastTarget3D: { pt: THREE.Vector3; ts: number } | null = null;

  private ray = new THREE.Raycaster();

  setFlipLR(v: boolean): void {
    this.flipLR = v;
    this.resetFilters();
  }

  getFlipLR(): boolean {
    return this.flipLR;
  }

  setSkeletonFrozen(v: boolean): void {
    this.skeletonFrozen = v;
  }

  isSkeletonFrozen(): boolean {
    return this.skeletonFrozen;
  }

  setAspectOverride(v: AspectOverride): void {
    this.aspectOverride = v;
    if (v !== 'auto') {
      this.confirmedAspect = v;
      this.pendingAspect = null;
    }
  }

  getAspectOverride(): AspectOverride {
    return this.aspectOverride;
  }

  /** Normalized [0..1] horizontal torso hint for headless worker seeding. */
  getTorsoCenterHintNorm(width: number): number | null {
    if (!this.locked || width <= 0) return null;
    return clamp(this.locked.skeleton.sternum.x / width, 0.18, 0.82);
  }

  /** Last known scanning region center in raw pixels (for high-res ArUco ROI crop). */
  getProbeSearchCenterPx(): PointXY | null {
    if (this.lastValidProbePx) return this.lastValidProbePx.pt;
    if (this.locked) {
      const sk = this.locked.skeleton;
      if (this.activeRegion === 'head_face') {
        return lerpPt(sk.head, sk.sternalNotch, 0.12);
      }
      if (this.activeRegion === 'neck_bp') {
        const ac = this.activeSide === 'left' ? sk.lAcromion : sk.rAcromion;
        return lerpPt(sk.sternalNotch, ac, 0.55);
      }
      const pelvisMid = lerpPt(this.locked.hipCenterPx, this.locked.leftHipPx, 0.5);
      if (this.activeRegion === 'thorax_abd') {
        return lerpPt(sk.sternalNotch, pelvisMid, 0.55);
      }
      if (this.activeRegion === 'spine_pain') {
        return pelvisMid;
      }
      if (this.activeRegion === 'lower_limb') {
        const knee = this.activeSide === 'left' ? sk.lKnee : sk.rKnee;
        return knee ?? (this.activeSide === 'left' ? this.locked.leftHipPx : this.locked.hipCenterPx);
      }
      if (this.activeRegion === 'upper_limb') {
        const elbow = this.activeSide === 'left' ? sk.lElbow : sk.rElbow;
        return elbow ?? (this.activeSide === 'left' ? sk.lAcromion : sk.rAcromion);
      }
      return this.activeSide === 'left' ? this.locked.leftHipPx : this.locked.hipCenterPx;
    }
    return null;
  }

  setLapCalibration(
    asisPx: PointXY,
    pubisPx: PointXY,
    width: number,
    height: number,
    options?: LapCalibrationOptions,
  ): void {
    this.lapCal = {
      asis: { ...asisPx },
      pubis: { ...pubisPx },
      w: width,
      h: height,
      region: this.activeRegion,
      side: this.activeSide,
      options,
    };
    this.tareOffsetM.set(0, 0, 0);
  }

  clearLapCalibration(): void {
    this.lapCal = null;
  }

  hasLapCalibration(): boolean {
    return this.lapCal !== null;
  }

  setOverrideLandmarks(lm: PoseLandmark2D[] | null, worldLm?: PoseLandmark2D[]): void {
    this.overridePose = lm ? { lm, worldLm } : null;
  }

  getOverrideLandmarks(): { lm: PoseLandmark2D[]; worldLm?: PoseLandmark2D[] } | null {
    return this.overridePose;
  }

  private resetEpoch = 0;

  getResetEpoch(): number {
    return this.resetEpoch;
  }

  resetFilters(): void {
    this.resetEpoch++;
    this.locked = null;
    this.reacquireCand = null;
    this.confirmedAspect = this.aspectOverride !== 'auto' ? this.aspectOverride : 'ANTERIOR';
    this.pendingAspect = null;
    this.activeHandSide = null;
    this.learnedHandOffset = null;
    this.learnedHandOffsetQuat = null;
    this.imuCarry.reset();
    this.lastValidProbePx = null;
    this.lastTarget3D = null;

    this.fHead.reset();
    this.fLEar.reset();
    this.fREar.reset();
    this.cachedHeadSkin = null;
    this.cachedHeadEllipsoid = null;
    this.cachedSkinObj = null;
    this.cachedSkinBox = null;
    this.fSternum.reset();
    this.fRSh.reset();
    this.fLSh.reset();
    this.fRHip.reset();
    this.fLHip.reset();
    this.fRKnee.reset();
    this.fLKnee.reset();
    this.fRElbow.reset();
    this.fLElbow.reset();
    this.fRWrist.reset();
    this.fLWrist.reset();

    this.fScale.reset();
    this.fCosPhi.reset();
    this.fSinPhi.reset();
    this.fProbe2D.reset();

    this.fModX.reset();
    this.fModY.reset();
    this.fModZ.reset();
    this.fNormX.reset();
    this.fNormY.reset();
    this.fNormZ.reset();
    this.tareOffsetM.set(0, 0, 0);
  }

  setTareOffset(offset: THREE.Vector3): void {
    this.tareOffsetM.copy(offset);
  }

  private buildAnatomicalBonyLandmarks(
    rHip: PointXY,
    lHip: PointXY,
    uMed: PointXY,
    uCran: PointXY,
    pxPerM: number,
    refHipModelY = BLAZEPOSE_HIP_MODEL_Y
  ) {
    const asisMedM = MODEL_ASIS_2D.x - MODEL_RH_CENTER.x;
    const asisCranM = MODEL_ASIS_2D.y - refHipModelY;
    const rAsis = {
      x: rHip.x + uMed.x * asisMedM * pxPerM + uCran.x * asisCranM * pxPerM,
      y: rHip.y + uMed.y * asisMedM * pxPerM + uCran.y * asisCranM * pxPerM,
    };
    const lAsis = {
      x: lHip.x - uMed.x * asisMedM * pxPerM + uCran.x * asisCranM * pxPerM,
      y: lHip.y - uMed.y * asisMedM * pxPerM + uCran.y * asisCranM * pxPerM,
    };
    const pubMedM = MODEL_PUBIS_2D.x - MODEL_RH_CENTER.x;
    const pubCranM = MODEL_PUBIS_2D.y - refHipModelY;
    const pubis = {
      x: rHip.x + uMed.x * pubMedM * pxPerM + uCran.x * pubCranM * pxPerM,
      y: rHip.y + uMed.y * pubMedM * pxPerM + uCran.y * pubCranM * pxPerM,
    };
    const gtMedM = MODEL_GT_2D.x - MODEL_RH_CENTER.x;
    const gtCranM = MODEL_GT_2D.y - refHipModelY;
    const rTrochanter = {
      x: rHip.x + uMed.x * gtMedM * pxPerM + uCran.x * gtCranM * pxPerM,
      y: rHip.y + uMed.y * gtMedM * pxPerM + uCran.y * gtCranM * pxPerM,
    };
    return { rAsis, lAsis, pubis, rTrochanter };
  }

  estimate(
    lmRaw: PoseLandmark2D[] | null,
    worldLmRaw: PoseLandmark2D[] | null,
    markers: DetectedMarker[],
    width: number,
    height: number,
    nowSec = performance.now() / 1000
  ): BodyScanEstimate | null {
    const lm = this.overridePose?.lm ?? lmRaw;
    const worldLm = this.overridePose?.worldLm ?? worldLmRaw ?? lm;

    const auxRaw = this.latestVisionAux;
    const auxFresh = auxRaw && (!auxRaw.tsSec || Math.abs(nowSec - auxRaw.tsSec) < 2.0) ? auxRaw : null;
    const auxFace = auxFresh?.face ?? null;
    const auxHands = auxFresh?.hands ?? null;
    const faceReady = !!auxFresh?.faceReady || !!auxFace;
    const handReady = !!auxFresh?.handReady || !!(auxHands && auxHands.length > 0);
    const visionBudgetDegraded = !!auxFresh?.visionBudgetDegraded;
    const faceHeadPose: FaceHeadPose | null = auxFace?.matrix
      ? extractHeadPoseFromFaceMatrix(auxFace.matrix, this.flipLR, auxFace.confidence)
      : null;
    const faceNasionPx = auxFace?.nasion ? { x: auxFace.nasion.x * width, y: auxFace.nasion.y * height } : null;
    const faceMentonPx = auxFace?.menton ? { x: auxFace.menton.x * width, y: auxFace.menton.y * height } : null;
    const rawTragL = auxFace?.tragionL ? { x: auxFace.tragionL.x * width, y: auxFace.tragionL.y * height } : null;
    const rawTragR = auxFace?.tragionR ? { x: auxFace.tragionR.x * width, y: auxFace.tragionR.y * height } : null;
    const faceTragionLPx = this.flipLR ? rawTragR : rawTragL;
    const faceTragionRPx = this.flipLR ? rawTragL : rawTragR;

    let hipCenterPx!: PointXY;
    let leftHipPx!: PointXY;
    let uCranPx!: PointXY;
    let uMedPx!: PointXY;
    let pxPerMeter!: number;
    let phiRad = 0;
    let trackingQuality: BodyTrackingQuality = 'LOCKED';
    let skeleton: SynthesizedSkeleton | undefined;
    let sternalNotchPx!: PointXY;
    let acromionPx!: PointXY;
    let c6NeckPx!: PointXY;
    let axillaPx!: PointXY;

    let calibratedHeadPx: PointXY | undefined;
    let calibratedHeadCenterPx: PointXY | undefined;
    let calibratedKneePx: PointXY | undefined;
    let lapLandmarkPair: string | undefined;
    let headYawRad = 0;
    let headCenterPxEst: PointXY | null = null;
    let lEarPxEst: PointXY | null = null;
    let rEarPxEst: PointXY | null = null;

    /* ---------------- Mode A: Region-Specific 2-Click External Skin Calibration ---------------- */
    if (this.lapCal) {
      if (this.lapCal.region !== this.activeRegion || this.lapCal.side !== this.activeSide) {
        this.lapCal = null;
      }
    }
    if (this.lapCal) {
      const sx = width / this.lapCal.w;
      const sy = height / this.lapCal.h;
      const p1 = { x: this.lapCal.asis.x * sx, y: this.lapCal.asis.y * sy };
      const p2 = { x: this.lapCal.pubis.x * sx, y: this.lapCal.pubis.y * sy };
      const dx = p2.x - p1.x;
      const dy = p2.y - p1.y;
      const distPx = Math.hypot(dx, dy);
      if (distPx < 16) return null;

      const opts = this.lapCal.options;
      const sideSign = this.activeSide === 'left' ? -1 : 1;
      const basePair = REGION_SKIN_CALIBRATION_PAIRS[this.activeRegion];
      let pairId = basePair.pairId;
      let m1Right: readonly [number, number, number] = basePair.p1WorldRightM;
      let m2Right: readonly [number, number, number] = basePair.p2WorldRightM;
      const isPosterior = basePair.posterior;

      if (opts?.calWorld1 && opts?.calWorld2) {
        // Explicit WHOLE_BODY coordinates (mirror X if passed for active side vs canonical right)
        m1Right = [Math.abs(opts.calWorld1[0]) * Math.sign(opts.calWorld1[0] || 0), opts.calWorld1[1], opts.calWorld1[2]];
        m2Right = [Math.abs(opts.calWorld2[0]) * Math.sign(opts.calWorld2[0] || 0), opts.calWorld2[1], opts.calWorld2[2]];
        // If caller passed left-mirrored coords for side==='left', un-mirror back to canonical right
        if (this.activeSide === 'left') {
          m1Right = [-opts.calWorld1[0], opts.calWorld1[1], opts.calWorld1[2]];
          m2Right = [-opts.calWorld2[0], opts.calWorld2[1], opts.calWorld2[2]];
        }
        pairId = opts.presetId ? `${this.activeRegion}:${opts.presetId}` : `${this.activeRegion}:custom`;
      } else if (this.activeRegion === 'neck_bp') {
        const useCoracoid =
          opts?.landmark2Kind === 'coracoid' ||
          opts?.presetId === 'axb' ||
          (opts?.tap2Label ? /coracoid/i.test(opts.tap2Label) : false);
        if (useCoracoid) {
          pairId = 'sternal_notch_to_coracoid_skin';
          m1Right = [0.0, 0.404, 0.049];
          m2Right = [-0.175, 0.391, 0.020];
        }
      } else if (this.activeRegion === 'head_face') {
        const useMastoid =
          opts?.landmark2Kind === 'mastoid' ||
          (opts?.tap2Label ? /mastoid/i.test(opts.tap2Label) && !/tragus/i.test(opts.tap2Label) : false);
        if (useMastoid) {
          pairId = 'nasion_to_mastoid_skin';
          m1Right = [0.0, 0.625, 0.095];
          m2Right = [-0.076, 0.528, -0.028];
        }
      }

      lapLandmarkPair = pairId;
      const mx1 = sideSign * m1Right[0];
      const my1 = m1Right[1];
      const mx2 = sideSign * m2Right[0];
      const my2 = m2Right[1];
      const dMx = mx2 - mx1;
      const dMy = my2 - my1;
      const modelDist2D = Math.hypot(dMx, dMy);
      if (modelDist2D < 1e-4) return null;

      pxPerMeter = distPx / modelDist2D;
      const ex = dx / distPx;
      const ey = dy / distPx;
      const cosA = dMx / modelDist2D;
      const sinA = dMy / modelDist2D;

      // Candidate A: standard anterior image handedness (+X_world -> +x_img, +Y_world -> -y_img)
      const uMedA = norm2(cosA * ex - sinA * ey, cosA * ey + sinA * ex);
      const uCranA = { x: uMedA.y, y: -uMedA.x };
      // Candidate B: flipped/posterior image handedness
      const uMedB = norm2(cosA * ex + sinA * ey, cosA * ey - sinA * ex);
      const uCranB = { x: -uMedB.y, y: uMedB.x };

      const effectiveFlip = isPosterior !== this.flipLR;
      const chooseA =
        Math.abs(cosA) < 0.15
          ? !effectiveFlip
          : (uCranA.y <= uCranB.y);
      uMedPx = chooseA ? uMedA : uMedB;
      uCranPx = chooseA ? uCranA : uCranB;

      const worldToPx = (wxRight: number, wy: number): PointXY => {
        const dRightToLeft = sideSign * wxRight - mx1;
        const dCranial = wy - my1;
        return {
          x: p1.x + uMedPx.x * dRightToLeft * pxPerMeter + uCranPx.x * dCranial * pxPerMeter,
          y: p1.y + uMedPx.y * dRightToLeft * pxPerMeter + uCranPx.y * dCranial * pxPerMeter,
        };
      };

      // Map all canonical external anchors strictly from the active region's calibrated correspondence!
      hipCenterPx = worldToPx(-0.0748, -0.1181);
      leftHipPx = worldToPx(0.0748, -0.1181);
      sternalNotchPx = worldToPx(0.0, 0.404);
      acromionPx = worldToPx(sideSign * -0.172, 0.422);
      c6NeckPx = worldToPx(sideSign * -0.040, 0.464);
      axillaPx = worldToPx(sideSign * -0.175, 0.340);
      calibratedHeadPx = worldToPx(0.0, 0.625);
      calibratedHeadCenterPx = worldToPx(0.0, 0.580);
      headCenterPxEst = calibratedHeadCenterPx;
      lEarPxEst = worldToPx(0.078, 0.562);
      rEarPxEst = worldToPx(-0.078, 0.562);
      calibratedKneePx = worldToPx(sideSign * -0.086, -0.556);

      phiRad = isPosterior ? Math.PI : 0;
      headYawRad = 0;
      this.confirmedAspect = isPosterior ? 'POSTERIOR' : 'ANTERIOR';
      trackingQuality = 'LOCKED';
    } else if (this.skeletonFrozen && this.locked) {
      /* ---------------- Mode B: User-Frozen Locked Skeleton ---------------- */
      hipCenterPx = this.locked.hipCenterPx;
      leftHipPx = this.locked.leftHipPx;
      uCranPx = this.locked.uCranPx;
      uMedPx = this.locked.uMedPx;
      pxPerMeter = this.locked.pxPerMeter;
      phiRad = this.locked.phiRad;
      skeleton = this.locked.skeleton;
      sternalNotchPx = skeleton.sternalNotch;
      acromionPx = this.activeSide === 'left' ? skeleton.lAcromion : skeleton.rAcromion;
      c6NeckPx = skeleton.c6Neck;
      axillaPx = this.activeSide === 'left' ? skeleton.lAxilla : skeleton.rAxilla;
      headCenterPxEst = skeleton.headCenter ?? skeleton.head;
      lEarPxEst = skeleton.lEar ?? null;
      rEarPxEst = skeleton.rEar ?? null;
      headYawRad = this.locked.headYawRad ?? 0;
      trackingQuality = 'FROZEN';
    } else {
      /* ---------------- Mode C: Whole-Skeleton Biomechanical Synthesis & Kinematic Lock ---------------- */
      let solvedFromLm = false;

      if (lm && lm.length >= 25) {
        let rs: PoseLandmark2D | undefined = lm[POSE_IDX.R_SHOULDER];
        let ls: PoseLandmark2D | undefined = lm[POSE_IDX.L_SHOULDER];
        let rh: PoseLandmark2D | undefined = lm[POSE_IDX.R_HIP];
        let lh: PoseLandmark2D | undefined = lm[POSE_IDX.L_HIP];
        let rk: PoseLandmark2D | undefined = lm[POSE_IDX.R_KNEE];
        let lk: PoseLandmark2D | undefined = lm[POSE_IDX.L_KNEE];
        let re: PoseLandmark2D | undefined = lm[POSE_IDX.R_ELBOW];
        let le: PoseLandmark2D | undefined = lm[POSE_IDX.L_ELBOW];
        let rw: PoseLandmark2D | undefined = lm[POSE_IDX.R_WRIST];
        let lw: PoseLandmark2D | undefined = lm[POSE_IDX.L_WRIST];
        const nose = lm[POSE_IDX.NOSE];
        const lEye = lm[POSE_IDX.L_EYE];
        const rEye = lm[POSE_IDX.R_EYE];
        let lEar: PoseLandmark2D | undefined = lm[POSE_IDX.L_EAR];
        let rEar: PoseLandmark2D | undefined = lm[POSE_IDX.R_EAR];

        const noseV = nose ? (nose.visibility ?? 0) : 0;
        const lEyeV = lEye ? (lEye.visibility ?? 0) : 0;
        const rEyeV = rEye ? (rEye.visibility ?? 0) : 0;
        const lEarV = lEar ? (lEar.visibility ?? 0) : 0;
        const rEarV = rEar ? (rEar.visibility ?? 0) : 0;
        const headCx =
          (nose && noseV >= 0.35) ? nose.x :
          (lEye && rEye && lEyeV >= 0.30 && rEyeV >= 0.30) ? (lEye.x + rEye.x) * 0.5 :
          (lEar && rEar && lEarV >= 0.30 && rEarV >= 0.30) ? (lEar.x + rEar.x) * 0.5 :
          null;

        let rsV = rs ? (rs.visibility ?? 1) : 0;
        let lsV = ls ? (ls.visibility ?? 1) : 0;
        const rhV = rh ? (rh.visibility ?? 1) : 0;
        const lhV = lh ? (lh.visibility ?? 1) : 0;
        const rkV = rk ? (rk.visibility ?? 0) : 0;
        const lkV = lk ? (lk.visibility ?? 0) : 0;

        // Synthesize occluded shoulder across head centerline on close-up frontal/oblique views
        if (headCx !== null) {
          if (ls && lsV >= 0.22 && (!rs || rsV < 0.10) && Math.abs(ls.x - headCx) >= 0.055) {
            rs = { x: clamp(2 * headCx - ls.x, -0.35, 1.35), y: ls.y, z: ls.z, visibility: lsV * 0.85 };
            rsV = rs.visibility ?? 0.5;
          } else if (rs && rsV >= 0.22 && (!ls || lsV < 0.10) && Math.abs(rs.x - headCx) >= 0.055) {
            ls = { x: clamp(2 * headCx - rs.x, -0.35, 1.35), y: rs.y, z: rs.z, visibility: rsV * 0.85 };
            lsV = ls.visibility ?? 0.5;
          }
        }

        const interEarPx = (lEar && rEar && lEarV >= 0.28 && rEarV >= 0.28)
          ? Math.hypot((lEar.x - rEar.x) * width, (lEar.y - rEar.y) * height)
          : 0;
        const eyeMidY =
          (lEye && rEye && lEyeV >= 0.28 && rEyeV >= 0.28) ? (lEye.y + rEye.y) * 0.5 * height :
          (nose && noseV >= 0.35) ? (nose.y * height - 10) : null;
        let faceScaleFloor = 0;

        const shouldersOk =
          !!rs && !!ls && Math.max(rsV, lsV) >= 0.20 &&
          (Math.min(rsV, lsV) >= 0.08 || (!!rh && !!lh && Math.max(rhV, lhV) >= 0.18));

        const parity = this.flipLR ? -1 : 1;
        const rawShDx = (rs && ls) ? parity * (ls.x - rs.x) : 0;
        const rawHipDx = (rh && lh && rhV >= 0.18 && lhV >= 0.18) ? parity * (lh.x - rh.x) : 0;
        const wNoseZ = worldLm?.[POSE_IDX.NOSE]?.z ?? nose?.z ?? 0;
        const wShMidZ = ((worldLm?.[POSE_IDX.L_SHOULDER]?.z ?? ls?.z ?? 0) + (worldLm?.[POSE_IDX.R_SHOULDER]?.z ?? rs?.z ?? 0)) * 0.5;

        const frontFaceClearlyVisible =
          !!nose && (nose.visibility ?? 0) > 0.60 && nose.y > 0.03 && wNoseZ < wShMidZ - 0.05;
        const crossedShoulders = shouldersOk && rsV >= 0.25 && lsV >= 0.25 && rawShDx < -0.045;
        const crossedHips = rawHipDx < -0.028;
        const noseBehindOrHidden = !nose || (nose.visibility ?? 0) < 0.50 || nose.y <= 0.03 || wNoseZ > wShMidZ + 0.02;
        const rotatedPastOblique =
          !!this.locked &&
          (Math.abs(this.locked.phiRad) > 1.00 || this.confirmedAspect === 'POSTERIOR' || this.confirmedAspect === 'LATERAL');

        const isGenuinePosterior =
          this.aspectOverride === 'POSTERIOR' ||
          (this.aspectOverride === 'auto' &&
            !frontFaceClearlyVisible &&
            crossedShoulders &&
            (wNoseZ > wShMidZ + 0.03 || crossedHips || (noseBehindOrHidden && rotatedPastOblique)));

        const shHorizPx = (shouldersOk && rs && ls) ? Math.abs((ls.x - rs.x) * width) : 0;
        const isLateralProfile = shouldersOk && shHorizPx < width * 0.085;

        const wantRightSmallerX = isGenuinePosterior ? this.flipLR : !this.flipLR;
        const enforceLR = <T extends PoseLandmark2D | undefined>(rPt: T, lPt: T): [T, T] => {
          if (rPt && lPt) {
            if ((wantRightSmallerX && rPt.x > lPt.x) || (!wantRightSmallerX && rPt.x < lPt.x)) {
              return [lPt, rPt];
            }
          }
          return [rPt, lPt];
        };
        if (!isLateralProfile) {
          const rsBeforeSwap = rs;
          [rs, ls] = enforceLR(rs, ls);
          if (rs !== rsBeforeSwap) {
            [re, le] = [le, re];
            [rw, lw] = [lw, rw];
          }
          [rh, lh] = enforceLR(rh, lh);
          [rk, lk] = enforceLR(rk, lk);
          [rEar, lEar] = enforceLR(rEar, lEar);
        }

        const shSpanPx = (shouldersOk && rs && ls)
          ? Math.hypot((ls.x - rs.x) * width, (ls.y - rs.y) * height)
          : 0;
        const shTiltOk = (shouldersOk && rs && ls)
          ? Math.abs((ls.y - rs.y) * height) <= Math.abs((ls.x - rs.x) * width) * 1.65 + 18
          : false;

        // Biomechanical upright trunk verification: supports frontal, 90 deg lateral profile, and 180 deg posterior!
        let candRShPx: PointXY | null = null;
        let candLShPx: PointXY | null = null;
        let candRHipPx: PointXY | null = null;
        let candLHipPx: PointXY | null = null;
        let pelvisSynthesized = false;

        const lateralProfileValid =
          isLateralProfile &&
          !!rs && !!ls &&
          Math.abs((ls.y - rs.y) * height) <= height * 0.18 &&
          ((!!rh && !!lh && Math.max(rhV, lhV) >= 0.16) || !!this.locked);

        if (shouldersOk && rs && ls && (lateralProfileValid || (shTiltOk && shSpanPx >= width * 0.075))) {
          candRShPx = { x: rs.x * width, y: rs.y * height };
          candLShPx = { x: ls.x * width, y: ls.y * height };
          const shMid = lerpPt(candRShPx, candLShPx, 0.5);

          const rawRhVis = rh ? (rh.visibility ?? 1) : 0;
          const rawLhVis = lh ? (lh.visibility ?? 1) : 0;
          const hasAnyObsHip = !!rh && !!lh && Math.max(rawRhVis, rawLhVis) >= 0.16;
          const obsHipMid = hasAnyObsHip
            ? {
                x: (rawRhVis >= 0.16 && rawLhVis >= 0.16)
                  ? ((rh!.x + lh!.x) * 0.5 * width)
                  : ((rawLhVis > rawRhVis ? lh!.x : rh!.x) * width),
                y: (rawRhVis >= 0.16 && rawLhVis >= 0.16)
                  ? ((rh!.y + lh!.y) * 0.5 * height)
                  : ((rawLhVis > rawRhVis ? lh!.y : rh!.y) * height),
              }
            : null;
          const obsTorsoDy = obsHipMid ? (obsHipMid.y - shMid.y) : 0;

          // Upright trunk axis: in 90° lateral profile, use torso axis shoulder->hip rather than collapsed shoulder chord!
          const medSign = (isGenuinePosterior ? -1 : 1) * parity;
          let shUp: PointXY;
          let shMed: PointXY;
          if (isLateralProfile) {
            if (obsHipMid && obsTorsoDy >= height * 0.14) {
              const candUp = norm2(shMid.x - obsHipMid.x, shMid.y - obsHipMid.y);
              shUp = candUp.y <= -0.65 ? candUp : (this.locked ? this.locked.uCranPx : { x: 0, y: -1 });
            } else {
              shUp = this.locked ? this.locked.uCranPx : { x: 0, y: -1 };
            }
            shMed = norm2(-shUp.y * medSign, shUp.x * medSign);
          } else {
            shMed = norm2(candLShPx.x - candRShPx.x, candLShPx.y - candRShPx.y);
            const c1 = { x: shMed.y, y: -shMed.x };
            const c2 = { x: -shMed.y, y: shMed.x };
            shUp = c1.y <= c2.y ? c1 : c2;
          }

          const axialScaleHint = (obsHipMid && obsTorsoDy >= height * 0.14 && obsTorsoDy <= height * 0.88)
            ? (Math.hypot(obsHipMid.x - shMid.x, obsHipMid.y - shMid.y) / MODEL_TORSO_M)
            : 0;
          const lockedScaleFloor = this.locked ? this.locked.pxPerMeter * 0.86 : 0;
          const faceEarScale = (!isLateralProfile && interEarPx > 14) ? interEarPx / 0.155 : 0;
          const eyeToShScale = (eyeMidY !== null && shMid.y - eyeMidY > 14) ? (shMid.y - eyeMidY) / 0.235 : 0;
          const faceHeightScale = (faceNasionPx && faceMentonPx)
            ? (() => {
                const fh = Math.hypot(faceMentonPx.x - faceNasionPx.x, faceMentonPx.y - faceNasionPx.y);
                return fh > 16 ? fh / 0.123 : 0;
              })()
            : 0;
          faceScaleFloor = Math.max(faceEarScale, eyeToShScale, faceHeightScale);
          const shBasedScale = Math.max(
            shSpanPx / MODEL_SHOULDER_SPAN_M,
            axialScaleHint,
            faceScaleFloor,
            lockedScaleFloor,
            width * 0.22
          );
          const kinTorsoLen = MODEL_TORSO_M * shBasedScale * 0.95;
          const projRatio = isLateralProfile
            ? clamp(shHorizPx / Math.max(1, MODEL_SHOULDER_SPAN_M * shBasedScale), 0.06, 1.0)
            : 1.0;
          const kinHalfHip = MODEL_INTER_HIP_M * 0.5 * shBasedScale * projRatio;
          const kinPelvisMid = {
            x: shMid.x - shUp.x * kinTorsoLen,
            y: shMid.y - shUp.y * kinTorsoLen,
          };
          const kinRHip = { x: kinPelvisMid.x - shMed.x * kinHalfHip, y: kinPelvisMid.y - shMed.y * kinHalfHip };
          const kinLHip = { x: kinPelvisMid.x + shMed.x * kinHalfHip, y: kinPelvisMid.y + shMed.y * kinHalfHip };

          // Check whether raw hip landmarks are biomechanically upright & visible inside the upper 90% of the frame
          if (rh && lh) {
            const rawRh = { x: rh.x * width, y: rh.y * height };
            const rawLh = { x: lh.x * width, y: lh.y * height };
            const rawHipMid = lerpPt(rawRh, rawLh, 0.5);
            const torsoDy = rawHipMid.y - shMid.y;
            const rawTorsoLen = Math.hypot(rawHipMid.x - shMid.x, rawHipMid.y - shMid.y);

            const uprightHipsOk =
              torsoDy >= Math.max(height * 0.14, shSpanPx * 0.65) &&
              rawTorsoLen <= Math.max(shSpanPx * 2.85, shBasedScale * MODEL_TORSO_M * 1.65) &&
              shMid.y < height * 0.94;

            if (uprightHipsOk && rawRhVis >= 0.28 && rawLhVis >= 0.28 && rawHipMid.y <= height * 0.90) {
              // Coupled Skeleton Fusion: weight observed dual hips (76%) with shoulder-spine kinematic prior (24%)
              candRHipPx = lerpPt(kinRHip, rawRh, 0.76);
              candLHipPx = lerpPt(kinLHip, rawLh, 0.76);
              pelvisSynthesized = isLateralProfile;
            } else if (
              uprightHipsOk &&
              ((rawRhVis >= 0.28 && rawRh.y <= height * 0.90) || (rawLhVis >= 0.28 && rawLh.y <= height * 0.90))
            ) {
              // Single-hip occlusion (profile turn or scanning hand over Right Hip)
              const interVec = { x: shMed.x * (kinHalfHip * 2), y: shMed.y * (kinHalfHip * 2) };
              if (rawLhVis >= rawRhVis && rawLh.y <= height * 0.90) {
                const fLh = lerpPt(kinLHip, rawLh, 0.72);
                candLHipPx = fLh;
                candRHipPx = { x: fLh.x - interVec.x, y: fLh.y - interVec.y };
              } else {
                const fRh = lerpPt(kinRHip, rawRh, 0.72);
                candRHipPx = fRh;
                candLHipPx = { x: fRh.x + interVec.x, y: fRh.y + interVec.y };
              }
              pelvisSynthesized = true;
            } else {
              // Seated desk / clipped lower frame OR off-edge hip outlier -> synthesize full pelvis cleanly from shoulder girdle!
              candRHipPx = kinRHip;
              candLHipPx = kinLHip;
              pelvisSynthesized = true;
            }
          } else {
            candRHipPx = kinRHip;
            candLHipPx = kinLHip;
            pelvisSynthesized = true;
          }
        } else if (
          rh && lh && rhV >= 0.28 && lhV >= 0.28 &&
          ((rk && rkV >= 0.28 && (rk.y - rh.y) * height > 38) || (lk && lkV >= 0.28 && (lk.y - lh.y) * height > 38))
        ) {
          // Lower-body-only close-up framing (hips + upright thighs visible, shoulders above top edge): synthesize upper trunk upward!
          candRHipPx = { x: rh.x * width, y: rh.y * height };
          candLHipPx = { x: lh.x * width, y: lh.y * height };
          const hipSpan = Math.hypot(candLHipPx.x - candRHipPx.x, candLHipPx.y - candRHipPx.y);
          if (hipSpan >= width * 0.06) {
            const hipMed = norm2(candLHipPx.x - candRHipPx.x, candLHipPx.y - candRHipPx.y);
            const c1 = { x: hipMed.y, y: -hipMed.x };
            const c2 = { x: -hipMed.y, y: hipMed.x };
            const upVec = c1.y <= c2.y ? c1 : c2;
            const estScale = Math.max(hipSpan / MODEL_INTER_HIP_M, width * 0.22);
            const hipMid = lerpPt(candRHipPx, candLHipPx, 0.5);
            const shMid = {
              x: hipMid.x + upVec.x * MODEL_TORSO_M * estScale,
              y: hipMid.y + upVec.y * MODEL_TORSO_M * estScale,
            };
            const halfSh = MODEL_SHOULDER_SPAN_M * 0.5 * estScale;
            candRShPx = { x: shMid.x - hipMed.x * halfSh, y: shMid.y - hipMed.y * halfSh };
            candLShPx = { x: shMid.x + hipMed.x * halfSh, y: shMid.y + hipMed.y * halfSh };
            pelvisSynthesized = true;
          }
        }

        // Kinematic Outlier / Jump Gate against locked skeleton (prevents wild anatomy jumps if BlazePose glitches!)
        if (candRShPx && candLShPx && candRHipPx && candLHipPx) {
          const candSternum = lerpPt(candRShPx, candLShPx, 0.5);
          const candPelvis = lerpPt(candRHipPx, candLHipPx, 0.5);
          const candTorsoLen = Math.hypot(candSternum.x - candPelvis.x, candSternum.y - candPelvis.y);

          let acceptCandidate = candTorsoLen >= height * 0.16 && candTorsoLen <= height * 2.40;

          if (acceptCandidate && this.locked && this.locked.lockCount >= 2 && nowSec - this.locked.ts < 12.0) {
            const refTorso = Math.max(40, this.locked.torsoLenPx);
            const dSternum = Math.hypot(candSternum.x - this.locked.skeleton.sternum.x, candSternum.y - this.locked.skeleton.sternum.y) / refTorso;
            const dPelvis = Math.hypot(candPelvis.x - this.locked.skeleton.pelvisMid.x, candPelvis.y - this.locked.skeleton.pelvisMid.y) / refTorso;
            const scaleRatio = candTorsoLen / refTorso;
            const inPlaceTurn =
              Math.abs(candSternum.y - this.locked.skeleton.sternum.y) < refTorso * 0.22 &&
              Math.abs(candSternum.x - this.locked.skeleton.sternum.x) < refTorso * 0.35 &&
              Math.abs(candPelvis.y - this.locked.skeleton.pelvisMid.y) < refTorso * 0.25 &&
              dPelvis < 0.45 &&
              scaleRatio >= 0.68 &&
              scaleRatio <= 1.42;

            if (!inPlaceTurn && (dPelvis > 0.28 || dSternum > 0.30 || scaleRatio < 0.66 || scaleRatio > 1.48)) {
              // Potential outlier jump! Check whether a genuinely new valid user position is persisting across >= 8 frames
              if (
                this.reacquireCand &&
                Math.hypot(candPelvis.x - this.reacquireCand.pelvis.x, candPelvis.y - this.reacquireCand.pelvis.y) < candTorsoLen * 0.16
              ) {
                this.reacquireCand.streak++;
                this.reacquireCand.sternum = lerpPt(this.reacquireCand.sternum, candSternum, 0.35);
                this.reacquireCand.pelvis = lerpPt(this.reacquireCand.pelvis, candPelvis, 0.35);
              } else {
                this.reacquireCand = { sternum: candSternum, pelvis: candPelvis, streak: 1 };
              }

              if (this.reacquireCand.streak >= 8) {
                // User genuinely moved to a new spot in front of camera -> smoothly re-anchor!
                this.reacquireCand = null;
                acceptCandidate = true;
              } else {
                acceptCandidate = false;
              }
            } else {
              this.reacquireCand = null;
            }
          }

          if (acceptCandidate) {
            const fRSh = this.fRSh.filter(candRShPx, nowSec);
            const fLSh = this.fLSh.filter(candLShPx, nowSec);
            hipCenterPx = this.fRHip.filter(candRHipPx, nowSec);
            leftHipPx = this.fLHip.filter(candLHipPx, nowSec);
            const sternum = this.fSternum.filter(lerpPt(fRSh, fLSh, 0.5), nowSec);
            const pelvisMid = lerpPt(hipCenterPx, leftHipPx, 0.5);
            const umbilicus = lerpPt(pelvisMid, sternum, 0.36);

            const torsoLenPx = Math.max(24, Math.hypot(sternum.x - pelvisMid.x, sternum.y - pelvisMid.y));
            uCranPx = norm2(sternum.x - pelvisMid.x, sternum.y - pelvisMid.y);

            const shDistFilt = Math.hypot(fLSh.x - fRSh.x, fLSh.y - fRSh.y);
            const hipDistFilt = Math.hypot(leftHipPx.x - hipCenterPx.x, leftHipPx.y - hipCenterPx.y);

            // Synthesize / filter bilateral knees (femur shafts)
            let rawRKnee: PointXY;
            let rawLKnee: PointXY;
            let femurObsPx = 0;
            if (rk && rkV >= 0.24 && (rk.y * height - hipCenterPx.y) > torsoLenPx * 0.35) {
              rawRKnee = { x: rk.x * width, y: rk.y * height };
              femurObsPx = Math.hypot(rawRKnee.x - hipCenterPx.x, rawRKnee.y - hipCenterPx.y);
            } else {
              rawRKnee = {
                x: hipCenterPx.x - uCranPx.x * torsoLenPx * 0.93,
                y: hipCenterPx.y - uCranPx.y * torsoLenPx * 0.93,
              };
            }
            if (lk && lkV >= 0.24 && (lk.y * height - leftHipPx.y) > torsoLenPx * 0.35) {
              rawLKnee = { x: lk.x * width, y: lk.y * height };
              if (!femurObsPx) femurObsPx = Math.hypot(rawLKnee.x - leftHipPx.x, rawLKnee.y - leftHipPx.y);
            } else {
              rawLKnee = {
                x: leftHipPx.x - uCranPx.x * torsoLenPx * 0.93,
                y: leftHipPx.y - uCranPx.y * torsoLenPx * 0.93,
              };
            }
            const fRKnee = this.fRKnee.filter(rawRKnee, nowSec);
            const fLKnee = this.fLKnee.filter(rawLKnee, nowSec);

            // Coupled Multi-Ruler Scale Fusion (Shoulders + Torso + Hips + Femur; lateral foreshortening guarded by sTorso)
            const sTorso = torsoLenPx / MODEL_TORSO_M;
            const sSh = shDistFilt > 18 ? shDistFilt / MODEL_SHOULDER_SPAN_M : sTorso;
            const sShEff = Math.max(sSh, sTorso * 0.92);
            const sHip = hipDistFilt > 14 ? hipDistFilt / MODEL_INTER_HIP_M : sTorso;
            const sFem = femurObsPx > 30 ? femurObsPx / MODEL_FEMUR_M : sTorso;
            const fusedScale = Math.max(
              width * 0.18,
              faceScaleFloor,
              sShEff * 0.38 + sTorso * 0.38 + Math.max(sHip, sTorso * 0.85) * 0.14 + sFem * 0.10
            );
            pxPerMeter = this.fScale.filter(fusedScale, nowSec);

            // Orthogonal medial axis across pelvic/shoulder girdle
            const hipVecX = leftHipPx.x - hipCenterPx.x;
            const hipVecY = leftHipPx.y - hipCenterPx.y;
            const shVecX = fLSh.x - fRSh.x;
            const shVecY = fLSh.y - fRSh.y;
            const combX = hipVecX * 0.55 + shVecX * 0.45;
            const combY = hipVecY * 0.55 + shVecY * 0.45;
            const orthoX = combX - (combX * uCranPx.x + combY * uCranPx.y) * uCranPx.x;
            const orthoY = combY - (combX * uCranPx.x + combY * uCranPx.y) * uCranPx.y;
            const orthoLen = Math.hypot(orthoX, orthoY);
            const medFallbackSign = (isGenuinePosterior ? -1 : 1) * parity;
            uMedPx = orthoLen > 10
              ? { x: orthoX / orthoLen, y: orthoY / orthoLen }
              : { x: -uCranPx.y * medFallbackSign, y: uCranPx.x * medFallbackSign };

            // Body yaw from maximum frontal ratio of shoulders & hips (supports continuous 0 -> 90 -> 180 turns)
            const hipCos = (parity * (leftHipPx.x - hipCenterPx.x)) / (MODEL_INTER_HIP_M * pxPerMeter);
            const shCos = (parity * (fLSh.x - fRSh.x)) / (MODEL_SHOULDER_SPAN_M * pxPerMeter);
            const absFrontRatio = clamp(Math.max(Math.abs(hipCos), Math.abs(shCos)), 0, 1);
            let signedCos = isLateralProfile
              ? (isGenuinePosterior ? -absFrontRatio : absFrontRatio)
              : isGenuinePosterior
                ? -clamp(absFrontRatio, 0.35, 1)
                : clamp(absFrontRatio, 0, 1);
            if (this.aspectOverride === 'LATERAL') signedCos = 0;
            else if (this.aspectOverride === 'POSTERIOR') signedCos = -Math.max(0.85, absFrontRatio);
            else if (this.aspectOverride === 'ANTERIOR') signedCos = Math.max(0.85, absFrontRatio);

            const wRhZ = worldLm?.[POSE_IDX.R_HIP]?.z ?? rh?.z ?? 0;
            const wLhZ = worldLm?.[POSE_IDX.L_HIP]?.z ?? lh?.z ?? 0;
            const rightCloser = isGenuinePosterior ? (wRhZ <= wLhZ + 0.04) : (signedCos < 0.82 ? (wRhZ <= wLhZ + 0.04) : true);
            const rawSin = (rightCloser ? -1 : 1) * Math.sqrt(Math.max(0, 1 - signedCos * signedCos));
            const fCos = this.fCosPhi.filter(signedCos, nowSec);
            const fSin = this.fSinPhi.filter(rawSin, nowSec);
            phiRad = Math.atan2(fSin, fCos);

            // Synthesize / filter Head, Ears, Neck, and Bilateral Upper-Limb Chains
            const noseVis = nose ? (nose.visibility ?? 0) : 0;
            const headSynthesized = !(nose && noseVis >= 0.35 && nose.y > 0.01 && nose.y * height < sternum.y - 12);
            const rawHead = !headSynthesized && nose
              ? { x: nose.x * width, y: nose.y * height }
              : { x: sternum.x + uCranPx.x * torsoLenPx * 0.46, y: sternum.y + uCranPx.y * torsoLenPx * 0.46 };
            const head = this.fHead.filter(rawHead, nowSec);
            const fLEarPt = lEar && (lEar.visibility ?? 0) >= 0.25
              ? this.fLEar.filter({ x: lEar.x * width, y: lEar.y * height }, nowSec)
              : null;
            const fREarPt = rEar && (rEar.visibility ?? 0) >= 0.25
              ? this.fREar.filter({ x: rEar.x * width, y: rEar.y * height }, nowSec)
              : null;
            lEarPxEst = fLEarPt;
            rEarPxEst = fREarPt;
            const yawEst = estimateHeadYawFromLandmarks({
              nose: !headSynthesized && nose ? { x: nose.x * width, y: nose.y * height, visibility: noseVis } : head,
              lEar: fLEarPt ? { ...fLEarPt, visibility: lEar?.visibility ?? 0.8 } : null,
              rEar: fREarPt ? { ...fREarPt, visibility: rEar?.visibility ?? 0.8 } : null,
              lEye: lEye ? { x: lEye.x * width, y: lEye.y * height, visibility: lEye.visibility } : null,
              rEye: rEye ? { x: rEye.x * width, y: rEye.y * height, visibility: rEye.visibility } : null,
              nasionPx: faceNasionPx,
              tragionL: faceTragionLPx,
              tragionR: faceTragionRPx,
              faceHeadPose,
              uMedPx,
              pxPerMeter,
              flipLR: this.flipLR,
            });
            headYawRad = yawEst.source !== 'none' ? yawEst.yawRad : 0;
            headCenterPxEst = yawEst.headCenterPx ?? head;
            const activeTragPx = this.activeSide === 'left'
              ? (faceTragionLPx ?? fLEarPt)
              : (faceTragionRPx ?? fREarPt);
            if (this.activeRegion === 'head_face' && faceNasionPx && faceMentonPx && activeTragPx && headCenterPxEst) {
              const toLocalM = (pt: PointXY, zFallback: number): [number, number, number] => {
                const dx = pt.x - headCenterPxEst!.x;
                const dy = pt.y - headCenterPxEst!.y;
                const xCam = (dx * uMedPx.x + dy * uMedPx.y) / pxPerMeter;
                const yRel = (dx * uCranPx.x + dy * uCranPx.y) / pxPerMeter;
                return [xCam, 0.565 + yRel, zFallback];
              };
              const sideX = this.activeSide === 'left' ? 0.078 : -0.078;
              const tragZ = (auxFace?.tragionR && auxFace?.tragionL) ? 0.002 * Math.cos(headYawRad) : 0.002;
              this.headRegMgr.registerRegion(
                {
                  regionId: 'head_face',
                  side: this.activeSide,
                  postureKey: this.aspectOverride === 'POSTERIOR' ? 'POSTERIOR' : 'ANTERIOR',
                  landmarkIds: ['nasion_glabella_skin', 'tragus_skin', 'menton_chin_skin'],
                },
                [
                  toLocalM(faceNasionPx, 0.095 * Math.cos(headYawRad)),
                  [toLocalM(activeTragPx, tragZ)[0] || sideX, toLocalM(activeTragPx, tragZ)[1], tragZ],
                  toLocalM(faceMentonPx, 0.082 * Math.cos(headYawRad)),
                ],
                { useUmeyama: false, fromFrame: 'PHYSICAL_SUBJECT', timestampMs: nowSec * 1000 },
              );
            }
            const neck = lerpPt(sternum, head, 0.34);

            // Match elbow/wrist chains to sorted right/left shoulders by proximity so arms never cross-swap
            if (re && le) {
              const dSame = Math.hypot(re.x * width - fRSh.x, re.y * height - fRSh.y) + Math.hypot(le.x * width - fLSh.x, le.y * height - fLSh.y);
              const dSwap = Math.hypot(le.x * width - fRSh.x, le.y * height - fRSh.y) + Math.hypot(re.x * width - fLSh.x, re.y * height - fLSh.y);
              if (dSwap + 15 < dSame) {
                const te = re; re = le; le = te;
                const tw = rw; rw = lw; lw = tw;
              }
            }
            const rElbow = re && (re.visibility ?? 0) >= 0.18 ? this.fRElbow.filter({ x: re.x * width, y: re.y * height }, nowSec) : null;
            const lElbow = le && (le.visibility ?? 0) >= 0.18 ? this.fLElbow.filter({ x: le.x * width, y: le.y * height }, nowSec) : null;
            const rWrist = rw && (rw.visibility ?? 0) >= 0.16 ? this.fRWrist.filter({ x: rw.x * width, y: rw.y * height }, nowSec) : null;
            const lWrist = lw && (lw.visibility ?? 0) >= 0.16 ? this.fLWrist.filter({ x: lw.x * width, y: lw.y * height }, nowSec) : null;

            const bony = this.buildAnatomicalBonyLandmarks(hipCenterPx, leftHipPx, uMedPx, uCranPx, pxPerMeter, BLAZEPOSE_HIP_MODEL_Y);
            const prevLockCount = this.locked ? Math.min(30, this.locked.lockCount + 1) : 1;

            const headDistPx = Math.max(0, (head.x - sternum.x) * uCranPx.x + (head.y - sternum.y) * uCranPx.y);
            const clavLiftPx = Math.min(0.034 * pxPerMeter, Math.max(0, headDistPx * 0.30));
            const sternalNotchLift = {
              x: sternum.x + uCranPx.x * clavLiftPx,
              y: sternum.y + uCranPx.y * clavLiftPx,
            };
            const rAcromionLift = {
              x: fRSh.x + uCranPx.x * clavLiftPx,
              y: fRSh.y + uCranPx.y * clavLiftPx,
            };
            const lAcromionLift = {
              x: fLSh.x + uCranPx.x * clavLiftPx,
              y: fLSh.y + uCranPx.y * clavLiftPx,
            };

            const c6Neck = {
              x: sternum.x + uCranPx.x * 0.065 * pxPerMeter + (this.activeSide === 'left' ? uMedPx.x : -uMedPx.x) * 0.040 * pxPerMeter,
              y: sternum.y + uCranPx.y * 0.065 * pxPerMeter + (this.activeSide === 'left' ? uMedPx.y : -uMedPx.y) * 0.040 * pxPerMeter,
            };
            const rAxilla = rElbow
              ? lerpPt(fRSh, rElbow, 0.28)
              : { x: fRSh.x - uCranPx.x * 0.065 * pxPerMeter, y: fRSh.y - uCranPx.y * 0.065 * pxPerMeter };
            const lAxilla = lElbow
              ? lerpPt(fLSh, lElbow, 0.28)
              : { x: fLSh.x - uCranPx.x * 0.065 * pxPerMeter, y: fLSh.y - uCranPx.y * 0.065 * pxPerMeter };

            sternalNotchPx = sternalNotchLift;
            acromionPx = this.activeSide === 'left' ? lAcromionLift : rAcromionLift;
            c6NeckPx = c6Neck;
            axillaPx = this.activeSide === 'left' ? lAxilla : rAxilla;

            skeleton = {
              head,
              headCenter: headCenterPxEst,
              lEar: fLEarPt,
              rEar: fREarPt,
              neck,
              sternum,
              umbilicus,
              pelvisMid,
              rShoulder: fRSh,
              lShoulder: fLSh,
              rElbow,
              lElbow,
              rWrist,
              lWrist,
              rHand: rWrist,
              lHand: lWrist,
              rHip: hipCenterPx,
              lHip: leftHipPx,
              rAsis: bony.rAsis,
              lAsis: bony.lAsis,
              pubis: bony.pubis,
              rTrochanter: bony.rTrochanter,
              rKnee: fRKnee,
              lKnee: fLKnee,
              sternalNotch: sternalNotchLift,
              rAcromion: rAcromionLift,
              lAcromion: lAcromionLift,
              c6Neck,
              rAxilla,
              lAxilla,
              headSynthesized,
              pelvisSynthesized,
              lockStrength: clamp(prevLockCount / 5, 0.25, 1.0),
            };

            this.locked = {
              skeleton,
              hipCenterPx: { ...hipCenterPx },
              leftHipPx: { ...leftHipPx },
              uCranPx: { ...uCranPx },
              uMedPx: { ...uMedPx },
              pxPerMeter,
              torsoLenPx,
              phiRad,
              headYawRad,
              ts: nowSec,
              lockCount: prevLockCount,
            };
            trackingQuality = pelvisSynthesized ? 'SYNTHESIZED' : 'LOCKED';
            solvedFromLm = true;
          }
        }
      }

      if (!solvedFromLm) {
        // Hold locked synthesized whole skeleton steadily for up to 12 seconds across momentary pose loss / arm occlusions!
        if (this.locked && nowSec - this.locked.ts <= 12.0) {
          hipCenterPx = this.locked.hipCenterPx;
          leftHipPx = this.locked.leftHipPx;
          uCranPx = this.locked.uCranPx;
          uMedPx = this.locked.uMedPx;
          pxPerMeter = this.locked.pxPerMeter;
          phiRad = this.locked.phiRad;
          headYawRad = this.locked.headYawRad ?? 0;
          skeleton = this.locked.skeleton;
          sternalNotchPx = skeleton.sternalNotch;
          acromionPx = this.activeSide === 'left' ? skeleton.lAcromion : skeleton.rAcromion;
          c6NeckPx = skeleton.c6Neck;
          axillaPx = this.activeSide === 'left' ? skeleton.lAxilla : skeleton.rAxilla;
          headCenterPxEst = skeleton.headCenter ?? skeleton.head;
          lEarPxEst = skeleton.lEar ?? null;
          rEarPxEst = skeleton.rEar ?? null;
          trackingQuality = 'HELD';
        } else {
          return null;
        }
      }
    }

    // Aspect Confirmation Hysteresis (supports manual Aspect Override & 0.28s auto hysteresis)
    const phiViewDeg = THREE.MathUtils.radToDeg(phiRad);
    const rawAspect: BodyAspect =
      this.aspectOverride !== 'auto'
        ? this.aspectOverride
        : Math.cos(phiRad) < -0.38
          ? 'POSTERIOR'
          : Math.abs(Math.sin(phiRad)) > 0.78
            ? 'LATERAL'
            : 'ANTERIOR';

    if (!this.lapCal) {
      if (this.aspectOverride !== 'auto' || !this.locked || this.locked.lockCount <= 2) {
        this.confirmedAspect = rawAspect;
        this.pendingAspect = null;
      } else if (rawAspect === this.confirmedAspect) {
        this.pendingAspect = null;
      } else if (!this.pendingAspect || this.pendingAspect.aspect !== rawAspect) {
        this.pendingAspect = { aspect: rawAspect, sinceSec: nowSec };
      } else if (nowSec - this.pendingAspect.sinceSec >= 0.28) {
        this.confirmedAspect = rawAspect;
        this.pendingAspect = null;
      }
    }
    const aspect = this.confirmedAspect;

    /* ---------------- 2. Hybrid ArUco + IMU Carry-Over + Active-Workspace Scanning Hand Probe Tip ---------------- */
    const nowMs = nowSec * 1000;
    const imuLive = !!(this.phoneImuHint && this.phoneImuHint.live && Math.abs(nowMs - this.phoneImuHint.tsMs) < 350);
    if (imuLive && this.learnedHandOffset && this.learnedHandOffsetQuat) {
      if (shouldResetLearnedHandOffset(this.learnedHandOffsetQuat, this.phoneImuHint!.quat, 35)) {
        this.learnedHandOffset = null;
        this.learnedHandOffsetQuat = null;
      }
    }

    const expectedMarkerAreaPx2 = pxPerMeter > 40 ? Math.pow(0.032 * pxPerMeter, 2) : undefined;
    const mkQual = assessMarkerEdgeQuality(markers, expectedMarkerAreaPx2);

    let arucoTip: PointXY | null = null;
    if (markers.length) {
      const m0 = markers.find((m) => m.id === 0);
      const m1 = markers.find((m) => m.id === 1);
      const suppressEdgeExtrapolation =
        mkQual.state === 'edge_on' || (mkQual.state === 'single' && !m1);
      if (m1 && mkQual.state !== 'edge_on') {
        const downX = ((m1.corners[3].x - m1.corners[0].x) + (m1.corners[2].x - m1.corners[1].x)) * 0.5;
        const downY = ((m1.corners[3].y - m1.corners[0].y) + (m1.corners[2].y - m1.corners[1].y)) * 0.5;
        const botMidX = (m1.corners[3].x + m1.corners[2].x) * 0.5;
        const botMidY = (m1.corners[3].y + m1.corners[2].y) * 0.5;
        arucoTip = { x: botMidX + downX * 0.18, y: botMidY + downY * 0.18 };
      } else if (m0 && !suppressEdgeExtrapolation) {
        const downX = ((m0.corners[3].x - m0.corners[0].x) + (m0.corners[2].x - m0.corners[1].x)) * 0.5;
        const downY = ((m0.corners[3].y - m0.corners[0].y) + (m0.corners[2].y - m0.corners[1].y)) * 0.5;
        const botMidX = (m0.corners[3].x + m0.corners[2].x) * 0.5;
        const botMidY = (m0.corners[3].y + m0.corners[2].y) * 0.5;
        arucoTip = { x: botMidX + downX * 2.02, y: botMidY + downY * 2.02 };
      }
    }

    let bestHandGrasp: PointXY | null = null;
    let bestHandTip: PointXY | null = null;
    let handLandmarksPx: PointXY[] = [];
    let fingertipPx: { index: PointXY | null; thumb: PointXY | null } = { index: null, thumb: null };
    let handConfidence = 0;
    let usedHandLandmarker = false;

    const uMedTowardMid = this.activeSide === 'left' ? { x: -uMedPx.x, y: -uMedPx.y } : uMedPx;
    const rawAnkleLm = lm && lm.length >= 29
      ? lm[this.activeSide === 'left' ? POSE_IDX.L_ANKLE : POSE_IDX.R_ANKLE]
      : undefined;
    const activeAnklePx = rawAnkleLm && (rawAnkleLm.visibility ?? 0) >= 0.16
      ? { x: rawAnkleLm.x * width, y: rawAnkleLm.y * height }
      : null;
    const handGateBase = {
      region: this.activeRegion,
      side: this.activeSide,
      pxPerMeter,
      uCranPx,
      uMedPx,
      headAnchorPx: headCenterPxEst ?? skeleton?.headCenter ?? skeleton?.head ?? calibratedHeadCenterPx ?? calibratedHeadPx ?? null,
      sternalNotchPx,
      shoulderCenterPx: skeleton ? lerpPt(skeleton.rShoulder, skeleton.lShoulder, 0.5) : sternalNotchPx,
      activeShoulderPx: this.activeSide === 'left'
        ? (skeleton?.lAcromion ?? skeleton?.lShoulder ?? acromionPx)
        : (skeleton?.rAcromion ?? skeleton?.rShoulder ?? acromionPx),
      activeElbowPx: this.activeSide === 'left' ? (skeleton?.lElbow ?? null) : (skeleton?.rElbow ?? null),
      activeWristPx: this.activeSide === 'left' ? (skeleton?.lWrist ?? null) : (skeleton?.rWrist ?? null),
      hipCenterPx,
      leftHipPx,
      activeKneePx: (this.activeSide === 'left' ? skeleton?.lKnee : skeleton?.rKnee) ?? calibratedKneePx ?? null,
      activeAnklePx,
    };

    if (lm && lm.length >= 23) {
      const candidates: { side: 'R' | 'L'; iw: number; ip: number; ii: number; it: number }[] = [
        { side: 'R', iw: POSE_IDX.R_WRIST, ip: POSE_IDX.R_PINKY, ii: POSE_IDX.R_INDEX, it: POSE_IDX.R_THUMB },
        { side: 'L', iw: POSE_IDX.L_WRIST, ip: POSE_IDX.L_PINKY, ii: POSE_IDX.L_INDEX, it: POSE_IDX.L_THUMB },
      ];
      let bestScore = Infinity;
      for (const c of candidates) {
        const w = lm[c.iw];
        if (!w || (w.visibility ?? 1) < 0.08) continue;
        const hasIdx = !!lm[c.ii] && (lm[c.ii].visibility ?? 1) >= 0.08;
        const hasPnk = !!lm[c.ip] && (lm[c.ip].visibility ?? 1) >= 0.08;
        const hasThm = !!lm[c.it] && (lm[c.it].visibility ?? 1) >= 0.08;
        const idx = hasIdx ? lm[c.ii] : w;
        const pnk = hasPnk ? lm[c.ip] : w;
        const thm = hasThm ? lm[c.it] : idx;

        const wx = w.x * width, wy = w.y * height;
        const ix = idx.x * width, iy = idx.y * height;
        const px = pnk.x * width, py = pnk.y * height;
        const gx = (idx.x * 0.40 + pnk.x * 0.35 + thm.x * 0.25) * width;
        const gy = (idx.y * 0.40 + pnk.y * 0.35 + thm.y * 0.25) * height;
        const medTilt = (gy < acromionPx.y + 0.05 * pxPerMeter) ? 0.024 * pxPerMeter : 0;
        const tipCand = (!hasIdx && !hasPnk && !hasThm && wy < sternalNotchPx.y - 0.03 * pxPerMeter)
          ? { x: wx - uCranPx.x * 0.085 * pxPerMeter, y: wy - uCranPx.y * 0.085 * pxPerMeter }
          : this.activeRegion === 'head_face'
            ? { x: gx + (gx - wx) * 0.16, y: gy + (gy - wy) * 0.16 }
            : this.activeRegion === 'neck_bp'
              ? {
                  x: gx + (gx - wx) * 0.72 + (hasIdx && hasPnk ? (ix - px) * 0.45 : 0) + uMedTowardMid.x * medTilt,
                  y: gy + (gy - wy) * 0.72 + (hasIdx && hasPnk ? (iy - py) * 0.45 : 0) + uMedTowardMid.y * medTilt,
                }
              : { x: gx + (gx - wx) * 0.22, y: gy + (gy - wy) * 0.22 };

        const gate = isHandCandidateInRegionWorkspace({ ...handGateBase, ptPx: tipCand });
        if (!gate.accepted) continue;
        const dM = gate.distM;

        const stickiness = this.activeHandSide === c.side ? -0.035 : 0;
        const score = dM + stickiness;
        if (score < bestScore) {
          bestScore = score;
          this.activeHandSide = c.side;
          bestHandGrasp = { x: gx, y: gy };
          bestHandTip = tipCand;
          handConfidence = Math.min(idx.visibility ?? 0.55, thm.visibility ?? 0.55);
          handLandmarksPx = [
            { x: wx, y: wy },
            { x: pnk.x * width, y: pnk.y * height },
            { x: ix, y: iy },
            { x: thm.x * width, y: thm.y * height },
          ];
          if (skeleton) {
            if (c.side === 'R') skeleton.rHand = bestHandGrasp;
            else skeleton.lHand = bestHandGrasp;
          }
        }
      }
    }

    // Prefer dedicated 21-point HandLandmarker fingertip contact whenever active hand is near target region
    if (auxHands && auxHands.length > 0) {
      let bestAuxScore = Infinity;
      let chosenAux: {
        tip: PointXY;
        idxPx: PointXY;
        thmPx: PointXY;
        wristPx: PointXY;
        side: 'R' | 'L';
        conf: number;
      } | null = null;
      for (const h of auxHands) {
        const idxPx = { x: h.indexTip.x * width, y: h.indexTip.y * height };
        const thmPx = { x: h.thumbTip.x * width, y: h.thumbTip.y * height };
        const wristPx = { x: h.wrist.x * width, y: h.wrist.y * height };
        const pinchPt = lerpPt(idxPx, thmPx, 0.35);
        const gate = isHandCandidateInRegionWorkspace({ ...handGateBase, ptPx: pinchPt });
        if (!gate.accepted) continue;
        const dM = gate.distM;
        const side: 'R' | 'L' = h.handedness === 'Left' ? 'L' : 'R';
        if (dM < bestAuxScore) {
          bestAuxScore = dM;
          chosenAux = { tip: pinchPt, idxPx, thmPx, wristPx, side, conf: h.confidence };
        }
      }
      if (chosenAux) {
        usedHandLandmarker = true;
        this.activeHandSide = chosenAux.side;
        bestHandGrasp = chosenAux.tip;
        bestHandTip = chosenAux.tip;
        fingertipPx = { index: chosenAux.idxPx, thumb: chosenAux.thmPx };
        handConfidence = chosenAux.conf;
        handLandmarksPx = [chosenAux.wristPx, chosenAux.thmPx, chosenAux.idxPx, chosenAux.tip];
        if (skeleton) {
          if (chosenAux.side === 'R') skeleton.rHand = chosenAux.tip;
          else skeleton.lHand = chosenAux.tip;
        }
      }
    }

    let rawProbeTip: PointXY | null = null;
    let probeSource: 'aruco' | 'hand' | 'hold' | 'none' = 'none';
    let fallbackReason: string | null = null;

    if (arucoTip && mkQual.state !== 'edge_on') {
      rawProbeTip = arucoTip;
      probeSource = 'aruco';
      if (imuLive && this.phoneImuHint) {
        this.imuCarry.updateFromFrontalMarker({
          tipPx: arucoTip,
          qImu: this.phoneImuHint.quat,
          handAnchorPx: bestHandGrasp,
          nowMs,
          pxPerMeter,
        });
      }
      if (bestHandGrasp) {
        const off = { x: arucoTip.x - bestHandGrasp.x, y: arucoTip.y - bestHandGrasp.y };
        if (Math.hypot(off.x, off.y) < 140) {
          this.learnedHandOffset = this.learnedHandOffset
            ? {
                x: this.learnedHandOffset.x * 0.85 + off.x * 0.15,
                y: this.learnedHandOffset.y * 0.85 + off.y * 0.15,
              }
            : off;
          this.learnedHandOffsetQuat = imuLive && this.phoneImuHint ? this.phoneImuHint.quat.clone() : null;
        }
      }
    } else if (imuLive && this.phoneImuHint && this.imuCarry.hasSnapshot()) {
      const carried = this.imuCarry.carryTip({
        qNow: this.phoneImuHint.quat,
        handAnchorPx: bestHandGrasp,
        nowMs,
        selfieMirror: this.flipLR,
      });
      if (carried) {
        rawProbeTip = carried;
        probeSource = 'hold';
        fallbackReason = mkQual.state === 'edge_on'
          ? 'Marker edge-on → using phone IMU + last marker pose'
          : 'Marker occluded → using phone IMU + last marker pose';
      }
    }

    if (!rawProbeTip && bestHandGrasp && bestHandTip) {
      probeSource = 'hand';
      rawProbeTip = this.learnedHandOffset
        ? { x: bestHandGrasp.x + this.learnedHandOffset.x, y: bestHandGrasp.y + this.learnedHandOffset.y }
        : bestHandTip;
      const handLabel = usedHandLandmarker ? 'HandLandmarker fingertip' : 'Pose hand';
      fallbackReason = mkQual.state === 'edge_on'
        ? (imuLive ? `Marker edge-on → ${handLabel} + phone IMU` : `Marker edge-on → ${handLabel} only (phone unlinked)`)
        : (imuLive ? `No marker → ${handLabel} + phone IMU` : `No marker → ${handLabel} only (phone unlinked)`);
    }

    let probeTipPx: PointXY | null = null;
    const holdGraceSec = (imuLive || (this.phoneImuHint?.live && Math.abs(nowMs - this.phoneImuHint.tsMs) < 2500)) ? 2.2 : 0.75;
    if (rawProbeTip) {
      probeTipPx = this.fProbe2D.filter(rawProbeTip, nowSec);
      this.lastValidProbePx = { pt: probeTipPx, ts: nowSec, handPts: handLandmarksPx };
    } else if (this.lastValidProbePx && nowSec - this.lastValidProbePx.ts <= holdGraceSec) {
      // Smooth hold across brief finger/phone self-occlusion so probe never blinks off
      probeTipPx = this.lastValidProbePx.pt;
      handLandmarksPx = this.lastValidProbePx.handPts;
      probeSource = 'hold';
      if (!fallbackReason) fallbackReason = 'Brief occlusion → holding last probe position';
    }

    if (!fallbackReason && visionBudgetDegraded) {
      fallbackReason = 'Frame budget > 45ms → degraded to Pose-only';
    }

    const refHipModelY = this.lapCal ? MODEL_RH_CENTER.y : BLAZEPOSE_HIP_MODEL_Y;
    const bony = this.buildAnatomicalBonyLandmarks(hipCenterPx, leftHipPx, uMedPx, uCranPx, pxPerMeter, refHipModelY);
    const camPose = aspectCameraPose(aspect, this.activeRegion, this.activeSide, this.podWorldOffset);

    return {
      valid: true,
      calibratedLap: this.lapCal !== null,
      skeletonFrozen: this.skeletonFrozen,
      trackingQuality,
      region: this.activeRegion,
      side: this.activeSide,
      aspect,
      phiViewDeg,
      headYawRad,
      headPose: faceHeadPose,
      faceMidlinePx: headCenterPxEst ?? skeleton?.head ?? calibratedHeadCenterPx ?? calibratedHeadPx ?? null,
      tragionPx: { L: faceTragionLPx ?? lEarPxEst, R: faceTragionRPx ?? rEarPxEst },
      nasionPx: faceNasionPx,
      mentonPx: faceMentonPx,
      fingertipPx,
      handConfidence,
      arucoState: mkQual.state,
      arucoConfidence: mkQual.confidence,
      fallbackReason,
      visionBudgetDegraded,
      faceReady,
      handReady,
      pxPerMeter,
      hipCenterPx,
      leftHipPx,
      sternalNotchPx,
      acromionPx,
      c6NeckPx,
      axillaPx,
      uCranPx,
      uMedPx,
      asisPx: this.activeSide === 'left' ? bony.lAsis : bony.rAsis,
      pubisPx: bony.pubis,
      skeleton,
      calibratedHeadPx: calibratedHeadCenterPx ?? calibratedHeadPx,
      calibratedKneePx,
      lapLandmarkPair,
      probeTipPx,
      probeSource,
      handLandmarksPx,
      recommendedCamPos: camPose.pos,
      recommendedCamTarget: camPose.target,
    };
  }

  /** Project the user's real-body probe position onto the active 3D skin mesh with 3D smoothing & slew limiting. */
  projectToRightHipSkin(
    est: BodyScanEstimate,
    skin: THREE.Object3D,
    smoothNormalFn: (hit: THREE.Intersection, rayDir: THREE.Vector3) => THREE.Vector3,
    nowSec = performance.now() / 1000
  ): RightHipTarget | null {
    return this.projectToActiveSkin(est, skin, smoothNormalFn, nowSec);
  }

  projectToActiveSkin(
    est: BodyScanEstimate,
    skin: THREE.Object3D,
    smoothNormalFn: (hit: THREE.Intersection, rayDir: THREE.Vector3) => THREE.Vector3,
    nowSec = performance.now() / 1000
  ): RightHipTarget | null {
    if (!est.valid || !est.probeTipPx) return null;

    const s = est.side === 'left' ? -1 : 1;
    const phiRad = THREE.MathUtils.degToRad(est.phiViewDeg);
    const imuLive = !!(this.phoneImuHint && this.phoneImuHint.live && Math.abs(nowSec * 1000 - this.phoneImuHint.tsMs) < 350);

    let rawModelX: number;
    let rawModelY: number;
    let rawModelZ: number;
    let outDir: THREE.Vector3;
    let coreBaseX: number;
    let coreBaseZ: number;
    let regionalUnwrap: ReturnType<typeof unwrapRegionalLateralProjection> | null = null;

    if (est.region === 'head_face') {
      if (this.cachedHeadSkin !== skin || !this.cachedHeadEllipsoid) {
        this.cachedHeadSkin = skin;
        this.cachedHeadEllipsoid = fitHeadEllipsoidFromObject(skin, this.podWorldOffset);
      }
      const headCenterPx = est.faceMidlinePx ?? est.skeleton?.headCenter ?? est.skeleton?.head ?? est.calibratedHeadPx ?? {
        x: est.sternalNotchPx.x + est.uCranPx.x * 0.18 * est.pxPerMeter,
        y: est.sternalNotchPx.y + est.uCranPx.y * 0.18 * est.pxPerMeter,
      };
      const proj = projectHeadFaceToEllipsoid({
        probeTipPx: est.probeTipPx,
        headCenterPx,
        uMedPx: est.uMedPx,
        uCranPx: est.uCranPx,
        pxPerMeter: est.pxPerMeter,
        side: est.side,
        aspect: est.aspect,
        ellipsoid: this.cachedHeadEllipsoid,
        headYawRad: est.headYawRad ?? 0,
        tareOffsetM: this.tareOffsetM,
        imuLive,
        imuBeamWorld: imuLive ? this.phoneImuHint!.beamWorld : null,
        imuAzimuthRad: imuLive ? this.phoneImuHint!.beamAzimuthRad : null,
        arucoConfidence: est.arucoConfidence ?? (est.probeSource === 'aruco' ? 0.85 : 0.2),
        preferFingertip: est.probeSource === 'hand',
      });
      rawModelX = proj.surfacePoint.x;
      rawModelY = proj.surfacePoint.y;
      rawModelZ = proj.surfacePoint.z;
      outDir = proj.outDir;
      coreBaseX = proj.corePoint.x;
      coreBaseZ = proj.corePoint.z;
    } else {
      if (this.cachedSkinObj !== skin || !this.cachedSkinBox) {
        this.cachedSkinObj = skin;
        const prevVisBox = skin.visible;
        skin.visible = true;
        this.cachedSkinBox = new THREE.Box3().setFromObject(skin);
        skin.visible = prevVisBox;
      }

      const scale = Math.max(40, est.pxPerMeter);
      const coreX =
        Math.abs(this.podWorldOffset.x) > 1e-6 && Math.abs(REGION_ANATOMICAL_CORE_X_RIGHT[est.region]) > 1e-6
          ? s * this.podWorldOffset.x
          : s * REGION_ANATOMICAL_CORE_X_RIGHT[est.region];

      let xFromCoreM = 0;
      let yModelM = this.podWorldOffset.y;
      let phiArg = phiRad;

      if (est.region === 'neck_bp') {
        const dxPx = est.probeTipPx.x - est.sternalNotchPx.x;
        const dyPx = est.probeTipPx.y - est.sternalNotchPx.y;
        const xFromMidM = (dxPx * est.uMedPx.x + dyPx * est.uMedPx.y) / scale + this.tareOffsetM.x;
        const yRelM = (dxPx * est.uCranPx.x + dyPx * est.uCranPx.y) / scale;
        xFromCoreM = xFromMidM - coreX;
        yModelM = clamp(MODEL_STERNAL_WORLD.y + yRelM + this.tareOffsetM.y, 0.22, 0.56);
      } else if (est.region === 'thorax_abd') {
        const pelvisMid = lerpPt(est.hipCenterPx, est.leftHipPx, 0.5);
        const refChestPx = lerpPt(pelvisMid, est.sternalNotchPx, 0.56);
        const dxPx = est.probeTipPx.x - refChestPx.x;
        const dyPx = est.probeTipPx.y - refChestPx.y;
        const xFromMidM = (dxPx * est.uMedPx.x + dyPx * est.uMedPx.y) / scale + this.tareOffsetM.x;
        const yRelM = (dxPx * est.uCranPx.x + dyPx * est.uCranPx.y) / scale;
        xFromCoreM = xFromMidM - coreX;
        yModelM = this.podWorldOffset.y + clamp(yRelM + this.tareOffsetM.y, -0.26, 0.30);
      } else if (est.region === 'spine_pain') {
        const pelvisMid = lerpPt(est.hipCenterPx, est.leftHipPx, 0.5);
        const refSpinePx = lerpPt(pelvisMid, est.sternalNotchPx, 0.16);
        const dxPx = est.probeTipPx.x - refSpinePx.x;
        const dyPx = est.probeTipPx.y - refSpinePx.y;
        xFromCoreM = (dxPx * est.uMedPx.x + dyPx * est.uMedPx.y) / scale + this.tareOffsetM.x;
        const yRelM = (dxPx * est.uCranPx.x + dyPx * est.uCranPx.y) / scale;
        yModelM = this.podWorldOffset.y + clamp(yRelM + this.tareOffsetM.y, -0.18, 0.22);
        phiArg = wrapAnglePi(phiRad - Math.PI);
      } else if (est.region === 'lower_limb') {
        const activeHipPx = est.side === 'left' ? est.leftHipPx : est.hipCenterPx;
        const rawKnee = (est.side === 'left' ? est.skeleton?.lKnee : est.skeleton?.rKnee) ?? est.calibratedKneePx;
        const kneePx = rawKnee
          ? rawKnee
          : { x: activeHipPx.x - est.uCranPx.x * 0.438 * scale, y: activeHipPx.y - est.uCranPx.y * 0.438 * scale };
        const dxPx = est.probeTipPx.x - kneePx.x;
        const dyPx = est.probeTipPx.y - kneePx.y;
        xFromCoreM = (dxPx * est.uMedPx.x + dyPx * est.uMedPx.y) / scale + this.tareOffsetM.x;
        const yRelM = (dxPx * est.uCranPx.x + dyPx * est.uCranPx.y) / scale;
        yModelM = this.podWorldOffset.y + clamp(0.06 + yRelM + this.tareOffsetM.y, -0.44, 0.44);
      } else if (est.region === 'upper_limb') {
        const shPx = est.acromionPx;
        const rawElbow = est.side === 'left' ? est.skeleton?.lElbow : est.skeleton?.rElbow;
        const elbowPx = rawElbow
          ? rawElbow
          : { x: shPx.x - est.uCranPx.x * 0.295 * scale, y: shPx.y - est.uCranPx.y * 0.295 * scale };
        const dxPx = est.probeTipPx.x - elbowPx.x;
        const dyPx = est.probeTipPx.y - elbowPx.y;
        xFromCoreM = (dxPx * est.uMedPx.x + dyPx * est.uMedPx.y) / scale + this.tareOffsetM.x;
        const yRelM = (dxPx * est.uCranPx.x + dyPx * est.uCranPx.y) / scale;
        yModelM = this.podWorldOffset.y + clamp(0.14 + yRelM + this.tareOffsetM.y, -0.36, 0.46);
      } else {
        // hip
        const activeHipPx = est.side === 'left' ? est.leftHipPx : est.hipCenterPx;
        const dxPx = est.probeTipPx.x - activeHipPx.x;
        const dyPx = est.probeTipPx.y - activeHipPx.y;
        xFromCoreM = (dxPx * est.uMedPx.x + dyPx * est.uMedPx.y) / scale + this.tareOffsetM.x;
        const yRelM = (dxPx * est.uCranPx.x + dyPx * est.uCranPx.y) / scale;
        const refHipY = est.calibratedLap ? MODEL_RH_CENTER.y : BLAZEPOSE_HIP_MODEL_Y;
        yModelM = this.podWorldOffset.y + clamp(refHipY + yRelM + this.tareOffsetM.y, -0.22, 0.20);
      }

      const rawBeam = imuLive ? (this.phoneImuHint!.beamWorld ?? null) : null;
      const rawAz = imuLive ? this.phoneImuHint!.beamAzimuthRad : null;
      // Avoid rotating posterior spine scans anteriorly when phone body-grip IMU emits relative-to-tare [-sin(az), 0, -cos(az)].
      const imuBeamWorldForRegion =
        est.region === 'spine_pain' &&
        est.aspect === 'POSTERIOR' &&
        rawBeam &&
        rawBeam.z <= 0 &&
        Math.abs(rawAz ?? 0) < 1.35
          ? null
          : rawBeam;

      regionalUnwrap = unwrapRegionalLateralProjection({
        region: est.region,
        side: est.side,
        xFromCoreM,
        yModelM,
        phiRad: phiArg,
        podWorldOffset: this.podWorldOffset,
        skinBox: this.cachedSkinBox,
        imuLive,
        imuAzimuthRad: rawAz,
        imuBeamWorld: imuBeamWorldForRegion,
        tareOffsetZ: this.tareOffsetM.z,
      });

      rawModelX = regionalUnwrap.surfaceTarget.x;
      rawModelY = regionalUnwrap.surfaceTarget.y;
      rawModelZ = regionalUnwrap.surfaceTarget.z;
      outDir = regionalUnwrap.outDir;
      coreBaseX = regionalUnwrap.corePoint.x;
      coreBaseZ = regionalUnwrap.corePoint.z;
    }

    // 3D Low-Jitter 1-Euro smoothing BEFORE raycasting
    const modelX = this.fModX.filter(rawModelX, nowSec);
    const modelY = this.fModY.filter(rawModelY, nowSec);
    const modelZ = this.fModZ.filter(rawModelZ, nowSec);

    const prevVis = skin.visible;
    skin.visible = true;
    let hits: THREE.Intersection[] = [];
    let usedDir = outDir.clone().negate();

    if (est.region === 'head_face') {
      const inDir = outDir.clone().negate();
      const rayStart = new THREE.Vector3(modelX, modelY, modelZ).addScaledVector(outDir, 0.28);
      this.ray.set(rayStart, inDir);
      hits = this.ray.intersectObject(skin, true);
      if (!hits.length) {
        const core = new THREE.Vector3(coreBaseX, modelY, coreBaseZ);
        const radialStart = core.clone().addScaledVector(outDir, 0.34);
        this.ray.set(radialStart, outDir.clone().negate());
        hits = this.ray.intersectObject(skin, true);
        if (!hits.length) {
          for (const dYaw of [-0.22, 0.22]) {
            const altOut = outDir.clone().applyAxisAngle(new THREE.Vector3(0, 1, 0), dYaw).normalize();
            this.ray.set(core.clone().addScaledVector(altOut, 0.34), altOut.clone().negate());
            hits = this.ray.intersectObject(skin, true);
            if (hits.length) break;
          }
        }
      }
      usedDir = this.ray.ray.direction.clone();
    } else if (regionalUnwrap) {
      // 5-ray inward fan around the unwrapped elliptic-cylinder core:
      // primary theta, theta ± 0.26 rad, and y ± 0.02 m.
      const { thetaRad, rLatM, rApM } = regionalUnwrap;
      const rayDist = Math.max(rLatM, rApM) + 0.24;
      const core = new THREE.Vector3(coreBaseX, modelY, coreBaseZ);
      const fanDir = (dTheta: number): THREE.Vector3 => {
        const t = thetaRad + dTheta;
        return new THREE.Vector3(Math.sin(t) / rLatM, 0, Math.cos(t) / rApM).normalize();
      };
      const fanCandidates: { origin: THREE.Vector3; dir: THREE.Vector3 }[] = [
        { origin: core.clone().addScaledVector(outDir, rayDist), dir: outDir.clone().negate() },
        (() => {
          const d = fanDir(0.26);
          return { origin: core.clone().addScaledVector(d, rayDist), dir: d.negate() };
        })(),
        (() => {
          const d = fanDir(-0.26);
          return { origin: core.clone().addScaledVector(d, rayDist), dir: d.negate() };
        })(),
        (() => {
          const c = new THREE.Vector3(coreBaseX, modelY + 0.02, coreBaseZ);
          return { origin: c.addScaledVector(outDir, rayDist), dir: outDir.clone().negate() };
        })(),
        (() => {
          const c = new THREE.Vector3(coreBaseX, modelY - 0.02, coreBaseZ);
          return { origin: c.addScaledVector(outDir, rayDist), dir: outDir.clone().negate() };
        })(),
      ];
      for (const rayCand of fanCandidates) {
        this.ray.set(rayCand.origin, rayCand.dir);
        hits = this.ray.intersectObject(skin, true);
        if (hits.length) {
          usedDir = rayCand.dir.clone();
          break;
        }
      }
    }
    skin.visible = prevVis;

    let hitPt: THREE.Vector3;
    let rawNormal: THREE.Vector3;
    if (hits.length) {
      hitPt = hits[0].point.clone();
      rawNormal = smoothNormalFn(hits[0], usedDir);
    } else if (regionalUnwrap) {
      // Analytical elliptic-cylinder fallback when a pod boundary gap misses all 5 inward rays
      hitPt = new THREE.Vector3(modelX, modelY, modelZ);
      rawNormal = outDir.clone().normalize();
    } else {
      return null;
    }

    // Physiological hand-scan slew-rate clamp (max 0.36 m/s) prevents sudden 1-frame spikes
    if (this.lastTarget3D) {
      const dt = clamp(nowSec - this.lastTarget3D.ts, 0.008, 0.25);
      const maxStepM = Math.max(0.012, 0.36 * dt);
      const delta = hitPt.clone().sub(this.lastTarget3D.pt);
      const dist = delta.length();
      if (dist > maxStepM && dist < 0.16) {
        hitPt.copy(this.lastTarget3D.pt).addScaledVector(delta.normalize(), maxStepM);
      } else if (dist < 0.00022) {
        // Sub-0.22mm deadband eliminates stationary B-mode pixel shimmer
        hitPt.copy(this.lastTarget3D.pt);
      }
    }
    this.lastTarget3D = { pt: hitPt.clone(), ts: nowSec };

    const outNormal = new THREE.Vector3(
      this.fNormX.filter(rawNormal.x, nowSec),
      this.fNormY.filter(rawNormal.y, nowSec),
      this.fNormZ.filter(rawNormal.z, nowSec)
    ).normalize();

    const cls = classifyRegionZone(est.region, hitPt, outNormal, est.side, this.podWorldOffset);

    return {
      point: hitPt,
      outwardNormal: outNormal,
      zone: cls.zone,
      autoPressMm: cls.autoPressMm,
      modelX: hitPt.x,
      modelY: hitPt.y,
    };
  }
}

/* ------------------------------------------------------------------ Full-Skeleton AR Preview Overlay */

export function drawBodyAROverlay(
  ctx: CanvasRenderingContext2D,
  videoSrc: CanvasImageSource,
  rawW: number,
  rawH: number,
  outW: number,
  outH: number,
  mirror: boolean,
  est: BodyScanEstimate | null,
  target: RightHipTarget | null,
  markers: DetectedMarker[],
  lapClick1: PointXY | null,
  lapPrompt: string | null,
  hybridBadge: string | null = null
): void {
  ctx.save();
  ctx.clearRect(0, 0, outW, outH);
  if (mirror) {
    ctx.translate(outW, 0);
    ctx.scale(-1, 1);
  }
  ctx.drawImage(videoSrc, 0, 0, outW, outH);
  ctx.restore();

  const sx = outW / rawW;
  const sy = outH / rawH;
  const mapPt = (p: PointXY): PointXY => ({
    x: mirror ? outW - p.x * sx : p.x * sx,
    y: p.y * sy,
  });

  // Draw ArUco marker boxes + crisp ID tags if visible
  for (const m of markers) {
    ctx.strokeStyle = '#3ef095';
    ctx.lineWidth = 2.2;
    ctx.beginPath();
    const c0 = mapPt(m.corners[0]);
    ctx.moveTo(c0.x, c0.y);
    for (let i = 1; i < 4; i++) {
      const ci = mapPt(m.corners[i]);
      ctx.lineTo(ci.x, ci.y);
    }
    ctx.closePath();
    ctx.stroke();
    const mc = mapPt(m.center);
    ctx.fillStyle = 'rgba(8, 22, 14, 0.85)';
    ctx.fillRect(mc.x - 14, mc.y - 7, 28, 13);
    ctx.font = '700 9px monospace';
    ctx.fillStyle = '#3ef095';
    ctx.fillText(`ID${m.id}✓`, mc.x - 11, mc.y + 3);
  }

  if (est?.valid) {
    const drawSeg = (a: PointXY | null | undefined, b: PointXY | null | undefined, col: string, lw = 1.8, dash?: number[]) => {
      if (!a || !b) return;
      const pa = mapPt(a), pb = mapPt(b);
      ctx.save();
      if (dash) ctx.setLineDash(dash);
      ctx.strokeStyle = col;
      ctx.lineWidth = lw;
      ctx.beginPath();
      ctx.moveTo(pa.x, pa.y);
      ctx.lineTo(pb.x, pb.y);
      ctx.stroke();
      ctx.restore();
    };

    const sk = est.skeleton;
    if (sk) {
      const skCol = est.skeletonFrozen
        ? 'rgba(255, 198, 92, 0.78)'
        : 'rgba(94, 212, 168, 0.68)';
      const limbCol = 'rgba(120, 195, 255, 0.58)';

      // Axial Spine + Trunk Trapezoid + Shoulder Girdle + Femoral Shafts
      drawSeg(sk.head, sk.sternum, skCol, 1.6, sk.headSynthesized ? [3, 3] : undefined);
      drawSeg(sk.sternum, sk.umbilicus, skCol, 1.8);
      drawSeg(sk.umbilicus, sk.pelvisMid, skCol, 1.8);
      drawSeg(sk.rShoulder, sk.lShoulder, skCol, 2.0);
      drawSeg(sk.rShoulder, sk.rHip, 'rgba(94, 212, 168, 0.42)', 1.4);
      drawSeg(sk.lShoulder, sk.lHip, 'rgba(94, 212, 168, 0.42)', 1.4);
      drawSeg(sk.rHip, sk.rKnee, limbCol, 2.0);
      drawSeg(sk.lHip, sk.lKnee, 'rgba(150, 175, 200, 0.45)', 1.6);

      // Upper-limb kinematic chains
      if (sk.rElbow) {
        drawSeg(sk.rShoulder, sk.rElbow, limbCol, 1.5);
        if (sk.rWrist) drawSeg(sk.rElbow, sk.rWrist, limbCol, 1.5);
      }
      if (sk.lElbow) {
        drawSeg(sk.lShoulder, sk.lElbow, 'rgba(150, 175, 200, 0.42)', 1.3);
        if (sk.lWrist) drawSeg(sk.lElbow, sk.lWrist, 'rgba(150, 175, 200, 0.42)', 1.3);
      }

      // Joint nodes for shoulders, umbilicus, knees
      for (const jPt of [sk.rShoulder, sk.lShoulder, sk.umbilicus, sk.rKnee, sk.lKnee]) {
        const pj = mapPt(jPt);
        if (pj.y >= 24 && pj.y <= outH - 4) {
          ctx.fillStyle = '#5ed4a8';
          ctx.beginPath();
          ctx.arc(pj.x, pj.y, 2.8, 0, Math.PI * 2);
          ctx.fill();
        }
      }
    }

    const rh = mapPt(est.hipCenterPx);
    const lh = mapPt(est.leftHipPx);
    const asis = mapPt(est.asisPx);
    const pubis = mapPt(est.pubisPx);
    const stern = mapPt(est.sternalNotchPx);
    const acro = mapPt(est.acromionPx);
    const c6 = mapPt(est.c6NeckPx);
    const axil = mapPt(est.axillaPx);

    // Anatomical Landmark Dots + Micro Labels
    const drawDot = (pt: PointXY, col: string, lbl?: string) => {
      const cx = clamp(pt.x, 6, outW - 44);
      const cy = clamp(pt.y, 28, outH - 8);
      ctx.fillStyle = col;
      ctx.beginPath();
      ctx.arc(cx, cy, 4, 0, Math.PI * 2);
      ctx.fill();
      if (lbl) {
        ctx.font = '700 9px Inter, sans-serif';
        ctx.fillStyle = 'rgba(8, 12, 18, 0.80)';
        const tw = ctx.measureText(lbl).width + 6;
        ctx.fillRect(cx + 5, cy - 7, tw, 13);
        ctx.fillStyle = col;
        ctx.fillText(lbl, cx + 8, cy + 3);
      }
    };

    if (est.region === 'head_face') {
      const rawHeadPts = computeRawHeadOverlayPoints({
        headPtRaw: est.nasionPx ?? est.skeleton?.head ?? est.faceMidlinePx ?? est.sternalNotchPx,
        side: est.side,
        uMedPx: est.uMedPx,
        uCranPx: est.uCranPx,
        pxPerMeter: est.pxPerMeter,
        tragionL: est.tragionPx?.L,
        tragionR: est.tragionPx?.R,
        lEar: est.skeleton?.lEar,
        rEar: est.skeleton?.rEar,
      });
      const headPt = mapPt(rawHeadPts.headPtRaw);
      const templePt = mapPt(rawHeadPts.templePtRaw);
      ctx.strokeStyle = 'rgba(73, 182, 255, 0.88)';
      ctx.lineWidth = 2.2;
      ctx.beginPath();
      ctx.moveTo(stern.x, stern.y);
      ctx.lineTo(headPt.x, headPt.y);
      ctx.lineTo(templePt.x, templePt.y);
      ctx.stroke();

      const sideTag = est.side === 'left' ? 'L.' : 'R.';
      drawDot(headPt, '#ffd84a', 'Head/Nose');
      drawDot(templePt, '#ff8a3d', sideTag + 'TMJ/Zyg');
      drawDot(stern, '#49b6ff', 'Sternal');
    } else if (est.region === 'neck_bp') {
      // Clavicle bar (Sternal Notch -> Active Acromion)
      ctx.strokeStyle = 'rgba(73, 182, 255, 0.88)';
      ctx.lineWidth = 2.4;
      ctx.beginPath();
      ctx.moveTo(stern.x, stern.y);
      ctx.lineTo(acro.x, acro.y);
      ctx.stroke();

      // Interscalene groove + Axillary corridor dashed guides
      ctx.save();
      ctx.setLineDash([4, 3]);
      ctx.strokeStyle = 'rgba(255, 216, 74, 0.88)';
      ctx.lineWidth = 1.9;
      ctx.beginPath();
      ctx.moveTo(stern.x, stern.y);
      ctx.lineTo(c6.x, c6.y);
      ctx.moveTo(acro.x, acro.y);
      ctx.lineTo(axil.x, axil.y);
      ctx.stroke();
      ctx.restore();

      const sideTag = est.side === 'left' ? 'L.' : 'R.';
      drawDot(stern, '#49b6ff', 'Sternal');
      drawDot(acro, '#ff8a3d', sideTag + 'Acromion');
      drawDot(c6, '#ffd84a', 'C6/ISB');
      drawDot(axil, '#4ce69e', 'Axilla');
    } else if (est.region === 'thorax_abd') {
      const pelvisMid = lerpPt(rh, lh, 0.5);
      const xiphPt = lerpPt(stern, pelvisMid, 0.36);
      ctx.strokeStyle = 'rgba(73, 182, 255, 0.85)';
      ctx.lineWidth = 2.2;
      ctx.beginPath();
      ctx.moveTo(stern.x, stern.y);
      ctx.lineTo(xiphPt.x, xiphPt.y);
      ctx.lineTo(pelvisMid.x, pelvisMid.y);
      ctx.stroke();
      drawDot(stern, '#49b6ff', 'Sternum');
      drawDot(xiphPt, '#ffd84a', 'Xiphoid');
      drawDot(asis, '#ff8a3d', est.side === 'left' ? 'L.ASIS' : 'ASIS');
    } else if (est.region === 'spine_pain') {
      const psis = mapPt(est.side === 'left' ? est.leftHipPx : est.hipCenterPx);
      const pelvisMid = lerpPt(rh, lh, 0.5);
      const l3Pt = lerpPt(pelvisMid, stern, 0.18);
      ctx.strokeStyle = 'rgba(255, 198, 92, 0.90)';
      ctx.lineWidth = 2.4;
      ctx.beginPath();
      ctx.moveTo(l3Pt.x, l3Pt.y);
      ctx.lineTo(pelvisMid.x, pelvisMid.y);
      ctx.stroke();
      drawDot(l3Pt, '#ffd84a', 'L3/L4');
      drawDot(psis, '#ff8a3d', est.side === 'left' ? 'L.PSIS' : 'PSIS');
    } else if (est.region === 'lower_limb') {
      const activeHip = est.side === 'left' ? lh : rh;
      const rawKnee = est.side === 'left' ? est.skeleton?.lKnee : est.skeleton?.rKnee;
      const kneePt = rawKnee ? mapPt(rawKnee) : { x: activeHip.x, y: activeHip.y + 72 };
      const anklePt = { x: kneePt.x, y: Math.min(outH - 12, kneePt.y + 68) };
      ctx.strokeStyle = 'rgba(73, 182, 255, 0.85)';
      ctx.lineWidth = 2.2;
      ctx.beginPath();
      ctx.moveTo(activeHip.x, activeHip.y);
      ctx.lineTo(kneePt.x, kneePt.y);
      ctx.lineTo(anklePt.x, anklePt.y);
      ctx.stroke();
      drawDot(activeHip, '#49b6ff', est.side === 'left' ? 'L.Thigh' : 'R.Thigh');
      drawDot(kneePt, '#ff8a3d', 'Knee');
      drawDot(anklePt, '#ffd84a', 'Ankle');
    } else if (est.region === 'upper_limb') {
      const sideTag = est.side === 'left' ? 'L.' : 'R.';
      const shPt = mapPt(est.acromionPx);
      const rawElbow = est.side === 'left' ? est.skeleton?.lElbow : est.skeleton?.rElbow;
      const elbowPt = rawElbow ? mapPt(rawElbow) : { x: shPt.x, y: shPt.y + 62 };
      const rawWrist = est.side === 'left' ? est.skeleton?.lWrist : est.skeleton?.rWrist;
      const wristPt = rawWrist ? mapPt(rawWrist) : { x: elbowPt.x, y: Math.min(outH - 12, elbowPt.y + 56) };
      ctx.strokeStyle = 'rgba(73, 182, 255, 0.85)';
      ctx.lineWidth = 2.2;
      ctx.beginPath();
      ctx.moveTo(shPt.x, shPt.y);
      ctx.lineTo(elbowPt.x, elbowPt.y);
      ctx.lineTo(wristPt.x, wristPt.y);
      ctx.stroke();
      drawDot(shPt, '#49b6ff', sideTag + 'Acromion');
      drawDot(elbowPt, '#ff8a3d', 'Elbow');
      drawDot(wristPt, '#ffd84a', 'Wrist');
    } else {
      // Pelvic baseline bar
      ctx.strokeStyle = 'rgba(73, 182, 255, 0.85)';
      ctx.lineWidth = 2.2;
      ctx.beginPath();
      ctx.moveTo(rh.x, rh.y);
      ctx.lineTo(lh.x, lh.y);
      ctx.stroke();

      // Dashed Inguinal Ligament (Anterior) or Subgluteal line (Posterior)
      ctx.save();
      ctx.setLineDash([4, 3]);
      ctx.strokeStyle = est.aspect === 'POSTERIOR' ? 'rgba(255, 198, 92, 0.90)' : 'rgba(255, 138, 61, 0.92)';
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.moveTo(asis.x, asis.y);
      ctx.lineTo(pubis.x, pubis.y);
      ctx.stroke();
      ctx.restore();

      drawDot(rh, est.side === 'right' ? '#49b6ff' : 'rgba(165, 180, 195, 0.82)', 'R.Hip');
      drawDot(lh, est.side === 'left' ? '#49b6ff' : 'rgba(165, 180, 195, 0.82)', 'L.Hip');
      drawDot(asis, '#ff8a3d', est.aspect === 'POSTERIOR' ? 'GT' : (est.side === 'left' ? 'L.ASIS' : 'ASIS'));
      drawDot(pubis, '#ffd84a', est.aspect === 'POSTERIOR' ? 'IT' : 'Pubis');
    }

    // Hand wrist-grasp rays
    if (est.handLandmarksPx.length >= 2) {
      ctx.strokeStyle = 'rgba(130, 230, 255, 0.60)';
      ctx.lineWidth = 1.5;
      const w = mapPt(est.handLandmarksPx[0]);
      for (let i = 1; i < est.handLandmarksPx.length; i++) {
        const f = mapPt(est.handLandmarksPx[i]);
        ctx.beginPath();
        ctx.moveTo(w.x, w.y);
        ctx.lineTo(f.x, f.y);
        ctx.stroke();
      }
    }

    // Glowing Transducer Contact Reticle
    if (est.probeTipPx) {
      const tip = mapPt(est.probeTipPx);
      ctx.strokeStyle = '#ff8a3d';
      ctx.lineWidth = 2.6;
      ctx.beginPath();
      ctx.arc(tip.x, tip.y, 9, 0, Math.PI * 2);
      ctx.stroke();
      ctx.fillStyle = '#ffffff';
      ctx.beginPath();
      ctx.arc(tip.x, tip.y, 3, 0, Math.PI * 2);
      ctx.fill();
    }
  } else if (!markers.length && !lapPrompt) {
    ctx.save();
    ctx.setLineDash([5, 4]);
    ctx.strokeStyle = 'rgba(130, 175, 220, 0.35)';
    ctx.lineWidth = 1.5;
    ctx.strokeRect(outW * 0.22, outH * 0.14, outW * 0.56, outH * 0.76);
    ctx.restore();
    ctx.fillStyle = 'rgba(10, 15, 22, 0.78)';
    ctx.fillRect(14, outH - 27, outW - 28, 19);
    ctx.fillStyle = '#b9d4ee';
    ctx.font = '600 9.5px Inter, system-ui, sans-serif';
    ctx.fillText('Show torso & pelvis (~65 cm) · or click 📍 Calibrate Lap', 20, outH - 14);
  }

  if (lapClick1) {
    const p1 = mapPt(lapClick1);
    ctx.strokeStyle = '#ffd84a';
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.arc(p1.x, p1.y, 6, 0, Math.PI * 2);
    ctx.stroke();
  }

  // Top badge: Aspect + Whole-Skeleton Lock Status + Detected Zone
  ctx.fillStyle = 'rgba(10, 14, 20, 0.84)';
  ctx.fillRect(6, 6, outW - 12, 20);
  ctx.font = '700 10px Inter, system-ui, sans-serif';
  const mkSuffix = markers.length ? ` · QR ${markers.length}/2✓` : '';
  const hybSuffix = hybridBadge ? ` · ${hybridBadge}` : '';
  if (est?.valid) {
    const qualSuffix = est.calibratedLap
      ? ' · LAP'
      : est.skeletonFrozen
        ? ' · 🔒SKEL'
        : est.trackingQuality === 'LOCKED'
          ? ' · SKEL✓'
          : est.trackingQuality === 'SYNTHESIZED'
            ? ' · SYNTH✓'
            : ' · HOLD✓';
    ctx.fillStyle = est.skeletonFrozen ? '#ffbe4d' : (est.aspect === 'POSTERIOR' ? '#ffd84a' : '#5ed4a8');
    ctx.fillText(`${est.aspect}${qualSuffix}${mkSuffix}${hybSuffix}`, 12, 19);
  } else if (markers.length) {
    ctx.fillStyle = '#3ef095';
    ctx.fillText(`OPTICAL PROBE ${markers.length}/2✓${hybSuffix}`, 12, 19);
  } else if (hybridBadge) {
    ctx.fillStyle = '#5ec2ff';
    ctx.fillText(`HYBRID ${hybridBadge} · Acquiring skeleton…`, 12, 19);
  } else {
    ctx.fillStyle = '#9db2c6';
    ctx.fillText('ACQUIRING SKELETON…', 12, 19);
  }
  if (target?.zone) {
    ctx.fillStyle = '#e7eef6';
    ctx.textAlign = 'right';
    ctx.fillText(target.zone.split(' · ')[1] ?? target.zone, outW - 12, 19);
    ctx.textAlign = 'left';
  }

  if (lapPrompt) {
    ctx.fillStyle = 'rgba(255, 138, 61, 0.92)';
    ctx.fillRect(6, outH - 26, outW - 12, 20);
    ctx.fillStyle = '#180c02';
    ctx.font = '700 10px Inter, system-ui, sans-serif';
    ctx.fillText(lapPrompt, 12, outH - 13);
  }
}

/* ------------------------------------------------------------------ Built-In Demo Body Generator */

/** Generate synthetic 33-point landmarks + matching mannequin canvas image cycling through core regional views. */
export function renderSyntheticBodyScanFrame(
  ctx: CanvasRenderingContext2D,
  w: number,
  h: number,
  tSec: number,
  region: BodyRegionId = 'hip',
  side: BodyLaterality = 'right'
): { lm: PoseLandmark2D[]; worldLm: PoseLandmark2D[]; phaseRotateDeg: number; phaseTiltDeg: number; phaseName: string } {
  const cycle = tSec % 16;
  const sideMult = side === 'left' ? -1 : 1;
  let posterior = false;
  let relDx = 0.015;
  let relDy = 0.015;
  let rotDeg = 0;
  let tiltDeg = 0;
  const synthNames: Record<BodyRegionId, string> = {
    head_face: 'GON / SON / TMJ',
    neck_bp: 'Interscalene ISB',
    thorax_abd: 'PECS II / TAP',
    spine_pain: 'Lumbar PSO / Caudal',
    hip: 'PENG',
    lower_limb: 'Adductor Canal / POP',
    upper_limb: 'Cubital Median / Carpal',
  };
  let phaseName = synthNames[region] ?? 'Scan';
  let elbowAbducted = false;

  if (region === 'head_face') {
    if (cycle < 4.0) {
      phaseName = 'Supraorbital SON';
      const f = cycle / 4.0;
      relDx = 0.024 + Math.sin(f * Math.PI) * 0.008;
      relDy = 0.165;
      rotDeg = 0;
      tiltDeg = -5;
    } else if (cycle < 8.0) {
      phaseName = 'TMJ / Auriculotemporal';
      const f = (cycle - 4.0) / 4.0;
      relDx = 0.064;
      relDy = 0.135 + Math.sin(f * Math.PI) * 0.008;
      rotDeg = -10;
      tiltDeg = 0;
    } else if (cycle < 12.0) {
      phaseName = 'GON Greater Occipital';
      posterior = true;
      const f = (cycle - 8.0) / 4.0;
      relDx = 0.026 + Math.sin(f * Math.PI) * 0.008;
      relDy = 0.095;
      rotDeg = 0;
      tiltDeg = 4;
    } else {
      phaseName = 'Submandibular / Facial';
      const f = (cycle - 12.0) / 4.0;
      relDx = 0.044;
      relDy = 0.072 + Math.sin(f * Math.PI) * 0.008;
      rotDeg = 22;
      tiltDeg = 4;
    }
  } else if (region === 'neck_bp') {
    if (cycle < 4.0) {
      phaseName = 'Interscalene ISB';
      const f = cycle / 4.0;
      relDx = 0.042;
      relDy = 0.068 + Math.sin(f * Math.PI) * 0.010;
      rotDeg = 0;
      tiltDeg = -4 * Math.sin(f * Math.PI);
    } else if (cycle < 8.0) {
      phaseName = 'Supraclavicular SCB';
      const f = (cycle - 4.0) / 4.0;
      relDx = 0.095 + Math.sin(f * Math.PI) * 0.010;
      relDy = 0.024;
      rotDeg = -18;
      tiltDeg = -10;
    } else if (cycle < 12.0) {
      phaseName = 'Costoclavicular CCB';
      const f = (cycle - 8.0) / 4.0;
      relDx = 0.115;
      relDy = -0.022 + Math.sin(f * Math.PI) * 0.010;
      rotDeg = 12;
      tiltDeg = 0;
    } else {
      phaseName = 'Axillary AXB (90° Abd.)';
      elbowAbducted = true;
      const f = (cycle - 12.0) / 4.0;
      relDx = 0.195;
      relDy = -0.095 + Math.sin(f * Math.PI) * 0.012;
      rotDeg = 0;
      tiltDeg = 0;
    }
  } else {
    if (cycle < 4.0) {
      phaseName = 'Anterior PENG';
      const f = cycle / 4.0;
      relDx = 0.005 + Math.sin(f * Math.PI) * 0.018;
      relDy = 0.014;
      rotDeg = -6;
      tiltDeg = -4 * Math.sin(f * Math.PI);
    } else if (cycle < 8.0) {
      phaseName = 'Supra-Inguinal S-FICB';
      const f = (cycle - 4.0) / 4.0;
      relDx = -0.028 - Math.sin(f * Math.PI) * 0.010;
      relDy = 0.058 + Math.sin(f * Math.PI) * 0.012;
      rotDeg = -88;
      tiltDeg = 4;
    } else if (cycle < 12.0) {
      phaseName = 'Oblique Femoral FEM';
      const f = (cycle - 8.0) / 4.0;
      relDx = 0.032;
      relDy = -0.004 + Math.sin(f * Math.PI) * 0.012;
      rotDeg = 0;
      tiltDeg = 0;
    } else {
      phaseName = 'I-FICB Inguinal';
      const f = (cycle - 12.0) / 4.0;
      relDx = 0.002 + Math.sin(f * Math.PI) * 0.012;
      relDy = -0.002;
      rotDeg = 0;
      tiltDeg = 4 * Math.sin(f * Math.PI);
    }
  }

  const pxPerM = 360;
  const midX = w * 0.50;
  const hipY = region === 'head_face' ? h * 0.80 : region === 'neck_bp' ? h * 0.72 : h * 0.54;
  const halfHipPx = (MODEL_INTER_HIP_M * 0.5) * pxPerM;
  const rhX = posterior ? midX + halfHipPx : midX - halfHipPx;
  const lhX = posterior ? midX - halfHipPx : midX + halfHipPx;
  const shY = hipY - MODEL_TORSO_M * pxPerM * 0.65;
  const halfShPx = (MODEL_SHOULDER_SPAN_M * 0.5) * pxPerM;
  const rShX = midX - halfShPx;
  const lShX = midX + halfShPx;
  const knY = hipY + MODEL_FEMUR_M * pxPerM * 0.55;

  const medSign = posterior ? -1 : 1;
  let tipX: number;
  let tipY: number;
  let rElbowPx = { x: rShX - 48, y: shY + 52 };
  let lElbowPx = { x: lShX + 48, y: shY + 52 };

  if (region === 'head_face') {
    tipX = midX - medSign * sideMult * relDx * pxPerM;
    tipY = (shY - 46) - (relDy - 0.125) * pxPerM;
  } else if (region === 'neck_bp') {
    tipX = midX - sideMult * relDx * pxPerM;
    tipY = shY - relDy * pxPerM;
    if (elbowAbducted) {
      if (side === 'right') rElbowPx = { x: rShX - 92, y: shY - 8 };
      else lElbowPx = { x: lShX + 92, y: shY - 8 };
    }
  } else if (region === 'upper_limb') {
    tipX = (side === 'left' ? lShX + 42 : rShX - 42);
    tipY = shY + 52 + Math.sin(cycle * Math.PI / 8) * 32;
  } else {
    const anchorHipX = side === 'left' ? lhX : rhX;
    tipX = anchorHipX + medSign * sideMult * relDx * pxPerM;
    tipY = hipY - relDy * pxPerM;
  }

  const wristX = tipX - medSign * sideMult * 26;
  const wristY = tipY + (region === 'neck_bp' || region === 'head_face' || region === 'upper_limb' ? 22 : -22);

  ctx.fillStyle = '#1b222c';
  ctx.fillRect(0, 0, w, h);

  ctx.fillStyle = posterior ? '#2d3746' : '#323f50';
  ctx.strokeStyle = '#536880';
  ctx.lineWidth = 2;
  ctx.beginPath();
  ctx.roundRect(midX - 62, shY - 12, 124, hipY - shY + 26, 26);
  ctx.fill(); ctx.stroke();

  if (region === 'neck_bp' || region === 'head_face') {
    ctx.beginPath();
    ctx.roundRect(midX - 20, shY - 52, 40, 48, 12);
    ctx.fill(); ctx.stroke();
  }
  if (region === 'head_face') {
    ctx.beginPath();
    ctx.arc(midX, shY - 62, 26, 0, Math.PI * 2);
    ctx.fill(); ctx.stroke();
  }

  ctx.beginPath();
  ctx.roundRect(Math.min(rhX, lhX) - 24, hipY - 10, 48, knY - hipY + 34, 18);
  ctx.roundRect(Math.max(rhX, lhX) - 24, hipY - 10, 48, knY - hipY + 34, 18);
  ctx.fill(); ctx.stroke();

  const scanShX = side === 'left' ? lShX : rShX;
  const scanElbow = side === 'left' ? lElbowPx : rElbowPx;
  ctx.strokeStyle = '#c89578';
  ctx.lineWidth = 10;
  ctx.lineCap = 'round';
  ctx.beginPath();
  ctx.moveTo(scanShX, shY + 6);
  ctx.lineTo(scanElbow.x, scanElbow.y);
  ctx.lineTo(wristX, wristY);
  ctx.stroke();

  ctx.save();
  ctx.translate(tipX, tipY - 12);
  ctx.rotate((rotDeg * Math.PI) / 180 * 0.25);
  ctx.fillStyle = '#0f141a';
  ctx.strokeStyle = '#49b6ff';
  ctx.lineWidth = 2;
  ctx.fillRect(-10, -18, 20, 30);
  ctx.strokeRect(-10, -18, 20, 30);
  ctx.fillStyle = '#ff8a3d';
  ctx.fillRect(6, -18, 4, 30);
  ctx.restore();

  const mk = (px: number, py: number, pz = 0): PoseLandmark2D => ({ x: px / w, y: py / h, z: pz, visibility: 0.99 });
  const lm: PoseLandmark2D[] = Array.from({ length: 33 }, () => mk(midX, hipY));
  lm[POSE_IDX.NOSE] = mk(midX, shY - 46, posterior ? 0.25 : -0.25);
  lm[POSE_IDX.R_SHOULDER] = mk(rShX, shY, 0);
  lm[POSE_IDX.L_SHOULDER] = mk(lShX, shY, 0);
  lm[POSE_IDX.R_ELBOW] = mk(rElbowPx.x, rElbowPx.y, -0.05);
  lm[POSE_IDX.L_ELBOW] = mk(lElbowPx.x, lElbowPx.y, 0);
  lm[POSE_IDX.R_HIP] = mk(rhX, hipY, -0.02);
  lm[POSE_IDX.L_HIP] = mk(lhX, hipY, 0.02);
  lm[POSE_IDX.R_KNEE] = mk(rhX, knY, 0);
  lm[POSE_IDX.L_KNEE] = mk(lhX, knY, 0);
  const wIdx = side === 'left' ? POSE_IDX.L_WRIST : POSE_IDX.R_WRIST;
  const iIdx = side === 'left' ? POSE_IDX.L_INDEX : POSE_IDX.R_INDEX;
  const pIdx = side === 'left' ? POSE_IDX.L_PINKY : POSE_IDX.R_PINKY;
  const tIdx = side === 'left' ? POSE_IDX.L_THUMB : POSE_IDX.R_THUMB;
  lm[wIdx] = mk(wristX, wristY, -0.1);
  lm[iIdx] = mk(tipX - medSign * 3, tipY - 4, -0.1);
  lm[pIdx] = mk(tipX + medSign * 3, tipY - 3, -0.1);
  lm[tIdx] = mk(tipX, tipY - 7, -0.1);
  const oppX = side === 'left' ? rElbowPx.x : lElbowPx.x;
  lm[side === 'left' ? POSE_IDX.R_WRIST : POSE_IDX.L_WRIST] = mk(oppX, hipY + 35, 0);

  return { lm, worldLm: lm, phaseRotateDeg: rotDeg, phaseTiltDeg: tiltDeg, phaseName };
}
