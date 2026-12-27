/**
 * Dedicated Off-Main-Thread Web Worker for MediaPipe BlazePose (pose_landmarker_full.task).
 *
 * Keeps heavy WASM / WebGL neural inference 100% off the main UI thread (zero frame hangs),
 * enforces strict biomechanical upright skeleton validation, and automatically applies
 * top-letterbox head-prior seeding whenever close-up torso/pelvis framing crops the user's head.
 */

if (typeof self !== 'undefined' && typeof (self as any).document === 'undefined') {
  (self as any).window = self;
  (self as any).document = {
    createElement: (tag: string) =>
      tag === 'canvas' && typeof OffscreenCanvas !== 'undefined'
        ? new OffscreenCanvas(16, 16)
        : { setAttribute() {}, style: {}, appendChild() {} },
    addEventListener: () => {},
    removeEventListener: () => {},
  };
}

import { FaceLandmarker, FilesetResolver, HandLandmarker, PoseLandmarker } from '@mediapipe/tasks-vision';

export interface Lm2D {
  x: number;
  y: number;
  z: number;
  visibility?: number;
}

export interface WorkerFaceAux {
  matrix: number[] | null;
  nasion: Lm2D | null;
  menton: Lm2D | null;
  tragionL: Lm2D | null;
  tragionR: Lm2D | null;
  noseTip: Lm2D | null;
  confidence: number;
}

export interface WorkerHandAux {
  indexTip: Lm2D;
  thumbTip: Lm2D;
  wrist: Lm2D;
  handedness: 'Left' | 'Right' | 'Unknown';
  confidence: number;
}

export interface VisionBudgetState {
  samples: number[];
  consecOverBudget: number;
  avgInferMs: number;
  degraded: boolean;
  frameCount?: number;
  consecUnderRecovery?: number;
}

export function createVisionBudgetState(): VisionBudgetState {
  return {
    samples: [],
    consecOverBudget: 0,
    avgInferMs: 0,
    degraded: false,
    consecUnderRecovery: 0,
  };
}

export function computeWorkerCanvasDims(
  srcW: number,
  srcH: number,
  targetW = 384,
): { width: number; height: number } {
  const width = Number.isFinite(targetW) && targetW > 0 ? Math.round(targetW) : 384;
  const safeSrcW = Number.isFinite(srcW) && srcW > 0 ? srcW : width;
  const safeSrcH = Number.isFinite(srcH) && srcH > 0 ? srcH : Math.round(width * 0.75);
  const height = Math.max(180, Math.min(width, Math.round((width * safeSrcH) / Math.max(1, safeSrcW))));
  return { width, height };
}

export function updateVisionBudget(
  state: VisionBudgetState,
  inferMs: number,
  budgetMs = 45,
  consecutiveThreshold = 6,
): VisionBudgetState {
  const sample = Number.isFinite(inferMs) && inferMs >= 0 ? inferMs : 0;
  const samples = state.samples.slice(-(consecutiveThreshold - 1));
  samples.push(sample);
  const avgInferMs = samples.reduce((s, v) => s + v, 0) / samples.length;
  const nextFrameCount = state.frameCount !== undefined ? state.frameCount + 1 : undefined;

  if (state.degraded) {
    const recoveryThresholdMs = budgetMs * 0.72;
    const prevUnder = state.consecUnderRecovery ?? 0;
    const consecUnderRecovery = sample <= recoveryThresholdMs ? prevUnder + 1 : 0;
    if (consecUnderRecovery >= 8) {
      return {
        samples,
        consecOverBudget: 0,
        avgInferMs,
        degraded: false,
        consecUnderRecovery: 0,
        ...(nextFrameCount !== undefined ? { frameCount: nextFrameCount } : {}),
      };
    }
    return {
      samples,
      consecOverBudget: 0,
      avgInferMs,
      degraded: true,
      consecUnderRecovery,
      ...(nextFrameCount !== undefined ? { frameCount: nextFrameCount } : {}),
    };
  }

  const consecOverBudget = avgInferMs > budgetMs ? state.consecOverBudget + 1 : 0;
  const degraded = consecOverBudget >= consecutiveThreshold;
  return {
    samples,
    consecOverBudget,
    avgInferMs,
    degraded,
    consecUnderRecovery: 0,
    ...(nextFrameCount !== undefined ? { frameCount: nextFrameCount } : {}),
  };
}

export interface PoseWorkerResponse {
  type: 'pose';
  seq: number;
  captureTimestampMs: number;
  tsMs: number;
  lm: Lm2D[] | null;
  worldLm: Lm2D[] | null;
  seeded: boolean;
  inferred: boolean;
  provenance: 'measured' | 'inferred';
  face?: WorkerFaceAux | null;
  hands?: WorkerHandAux[] | null;
  avgInferMs?: number;
  visionBudgetDegraded?: boolean;
  faceReady?: boolean;
  handReady?: boolean;
}

const WORK_W = 384;
const WORK_H = 288;
const WORKER_WARMUP_FRAMES = 8;

let workW = WORK_W;
let workH = WORK_H;
let warmupRemaining = WORKER_WARMUP_FRAMES;

let lmkrVideo: PoseLandmarker | null = null;
let lmkrSeeded: PoseLandmarker | null = null;
let faceLmkr: FaceLandmarker | null = null;
let handLmkr: HandLandmarker | null = null;
let visionFileset: any = null;
let activeModelUrl = '';
let activeDelegate: 'CPU' | 'GPU' = 'CPU';
let savedModelBuf: ArrayBuffer | null = null;
let lastVideoTs = -1;
let lastSeededAttemptMs = -9999;
let lastSeededCache: { lm: Lm2D[]; worldLm: Lm2D[]; tsMs: number } | null = null;
let visionBudget: VisionBudgetState = createVisionBudgetState();

let activeRegion = 'hip';
let faceFrameCounter = 0;
let workerGen = 0;
let messageQueue: Promise<void> = Promise.resolve();

const rawCanvas = typeof OffscreenCanvas !== 'undefined' ? new OffscreenCanvas(workW, workH) : null;
const rawCtx = rawCanvas ? rawCanvas.getContext('2d')! : null;

const seedCanvas = typeof OffscreenCanvas !== 'undefined' ? new OffscreenCanvas(workW, workH) : null;
const seedCtx = seedCanvas ? seedCanvas.getContext('2d', { willReadFrequently: true })! : null;

/** Strict biomechanical check: supports close-up frontal desk head-and-shoulders framing as well as 90 deg lateral and 180 deg posterior turns. */
function isBiomUpright(lm: Lm2D[] | undefined | null): boolean {
  if (!lm || lm.length < 25) return false;
  const ls = lm[11], rs = lm[12], lh = lm[23], rh = lm[24];
  if (!ls || !rs) return false;

  const lsV = ls.visibility ?? 0;
  const rsV = rs.visibility ?? 0;
  const lhV = lh ? (lh.visibility ?? 0) : 0;
  const rhV = rh ? (rh.visibility ?? 0) : 0;
  if (Math.max(lsV, rsV) < 0.18) return false;

  const shMidY = (lsV >= 0.10 && rsV >= 0.10) ? (ls.y + rs.y) * 0.5 : (lsV >= rsV ? ls.y : rs.y);
  const facePts = [lm[0], lm[2], lm[5], lm[7], lm[8]].filter((p) => p && (p.visibility ?? 0) >= 0.28);
  const headVis = facePts.reduce((m, p) => Math.max(m, p.visibility ?? 0), 0);
  const headY = facePts.length ? facePts.reduce((s, p) => s + p.y, 0) / facePts.length : 1;
  const hasUprightHead = facePts.length >= 1 && headVis >= 0.30 && headY < shMidY - 0.04 && headY > -0.12 && headY < 0.80;

  if (!hasUprightHead && Math.min(lsV, rsV) < 0.08 && Math.max(lhV, rhV) < 0.18) return false;

  const maxShY = hasUprightHead ? 0.96 : 0.82;
  if (shMidY > maxShY || shMidY < -0.22) return false;

  const shSpan = Math.hypot(ls.x - rs.x, ls.y - rs.y);
  const shDx = Math.abs(ls.x - rs.x);
  const shDy = Math.abs(ls.y - rs.y);

  // Shoulder line cannot be near-vertical when separated horizontally (lateral profile shDx ~ 0 is valid)
  if (!hasUprightHead || Math.min(lsV, rsV) >= 0.15) {
    if (shDx > 0.065 ? (shDy > shDx * 1.85 + 0.06) : (shDy > 0.20)) return false;
  }

  const hasHips = !!lh && !!rh && Math.max(lhV, rhV) >= 0.15;
  if (!hasHips) {
    return hasUprightHead;
  }

  const hipMidY = (lhV >= 0.10 && rhV >= 0.10) ? (lh.y + rh.y) * 0.5 : (lhV >= rhV ? lh.y : rh.y);
  const torsoDy = hipMidY - shMidY;
  const hipsClearlyVisible = Math.min(lhV, rhV) >= 0.35 && hipMidY <= 0.88;

  if (hipsClearlyVisible) {
    if (torsoDy < Math.max(0.12, shSpan * 0.52)) return false;
  } else if (hasUprightHead) {
    if (hipMidY <= shMidY + 0.03 && hipMidY < 0.96) return false;
  } else {
    if (torsoDy < Math.max(0.14, shSpan * 0.58)) return false;
  }

  // If knees have high confidence, they cannot sit above the hips
  const lk = lm[25], rk = lm[26];
  if (lk && (lk.visibility ?? 0) > 0.48 && lk.y < hipMidY - 0.05) return false;
  if (rk && (rk.visibility ?? 0) > 0.48 && rk.y < hipMidY - 0.05) return false;

  return true;
}

/** Estimate horizontal upper-torso centerline [0.24..0.76] from upper-chest image band to anchor headless seeding. */
function estimateUpperTorsoX(img: ImageData, hintX: number | null): number {
  const { width: w, height: h, data } = img;
  const cornerIdxL = (4 * w + 4) * 4;
  const cornerIdxR = (4 * w + (w - 5)) * 4;
  const bgL = 0.299 * data[cornerIdxL] + 0.587 * data[cornerIdxL + 1] + 0.114 * data[cornerIdxL + 2];
  const bgR = 0.299 * data[cornerIdxR] + 0.587 * data[cornerIdxR + 1] + 0.114 * data[cornerIdxR + 2];

  const x0 = Math.floor(w * 0.14);
  const x1 = Math.ceil(w * 0.86);
  const y0 = Math.floor(h * 0.06);
  const y1 = Math.floor(h * 0.44);

  let wSum = 0;
  let xSum = 0;
  for (let y = y0; y < y1; y += 3) {
    const row = y * w;
    for (let x = x0; x < x1; x += 3) {
      const i = (row + x) * 4;
      const lum = 0.299 * data[i] + 0.587 * data[i + 1] + 0.114 * data[i + 2];
      const bgRef = x < w * 0.5 ? bgL : bgR;
      const diff = Math.abs(lum - bgRef);
      const nx = x / w;
      const centerPrior = 1.0 - 0.55 * Math.abs(nx - 0.5);
      const wt = (diff > 16 ? diff : 4) * centerPrior;
      wSum += wt;
      xSum += wt * nx;
    }
  }
  const imgX = wSum > 1e-3 ? xSum / wSum : 0.5;
  const blended = hintX !== null && hintX > 0.15 && hintX < 0.85
    ? hintX * 0.62 + imgX * 0.38
    : imgX;
  return Math.max(0.24, Math.min(0.76, blended));
}

let seededPromise: Promise<PoseLandmarker | null> | null = null;

async function ensureSeededLandmarker(modelBuf?: ArrayBuffer | null): Promise<PoseLandmarker | null> {
  if (lmkrSeeded) return lmkrSeeded;
  if (seededPromise) return seededPromise;
  if (!visionFileset || !activeModelUrl) return null;
  seededPromise = (async () => {
    const makeBase = (delegate: 'CPU' | 'GPU', sliceBuf: boolean) =>
      modelBuf
        ? { modelAssetBuffer: new Uint8Array(sliceBuf ? modelBuf.slice(0) : modelBuf), delegate }
        : { modelAssetPath: activeModelUrl, delegate };
    try {
      lmkrSeeded = await PoseLandmarker.createFromOptions(visionFileset, {
        baseOptions: makeBase(activeDelegate, activeDelegate === 'GPU' && !!modelBuf),
        runningMode: 'IMAGE',
        numPoses: 1,
        minPoseDetectionConfidence: 0.18,
        minPosePresenceConfidence: 0.18,
      });
    } catch {
      lmkrSeeded = await PoseLandmarker.createFromOptions(visionFileset, {
        baseOptions: makeBase('CPU', false),
        runningMode: 'IMAGE',
        numPoses: 1,
        minPoseDetectionConfidence: 0.18,
        minPosePresenceConfidence: 0.18,
      });
    }
    if (lmkrSeeded) {
      savedModelBuf = null;
    }
    return lmkrSeeded;
  })();
  try {
    return await seededPromise;
  } finally {
    seededPromise = null;
  }
}

function pelvicWristConfidence(lm: Lm2D[]): number {
  let best = 0;
  for (const idx of [15, 16]) {
    const w = lm[idx];
    if (!w) continue;
    if (w.y >= 0.38 && w.y <= 0.98 && w.x >= 0.06 && w.x <= 0.94) {
      best = Math.max(best, w.visibility ?? 0);
    }
  }
  return best;
}

/** Run headless-torso recovery by placing a synthetic upright head/neck cue in the top letterbox margin above the torso. */
async function detectHeadlessTorso(
  rawImg: ImageData,
  hintTorsoX: number | null
): Promise<{ lm: Lm2D[]; worldLm: Lm2D[] } | null> {
  const seeded = await ensureSeededLandmarker(savedModelBuf);
  if (!seeded || !seedCtx || !rawCanvas) return null;

  const sc = 0.66;
  const oxNorm = (1 - sc) * 0.5;
  const oyNorm = 0.27;
  const ox = oxNorm * workW;
  const oy = oyNorm * workH;
  const hxPrimary = estimateUpperTorsoX(rawImg, hintTorsoX);

  const runWithHeadX = (hxNorm: number): { lm: Lm2D[]; worldLm: Lm2D[]; wristVis: number; score: number } | null => {
    seedCtx.fillStyle = '#d6d2cc';
    seedCtx.fillRect(0, 0, workW, workH);
    seedCtx.drawImage(rawCanvas, ox, oy, workW * sc, workH * sc);

    // Draw clean upright head + neck anchor in top letterbox above neckline so BlazePose Stage-1 orients ROI upright (0 deg)
    const hx = ox + workW * sc * hxNorm;
    const hy = oy - 22;
    seedCtx.fillStyle = '#cfa082';
    seedCtx.fillRect(hx - 10, hy + 12, 20, 18);
    seedCtx.beginPath();
    seedCtx.ellipse(hx, hy, 17, 22, 0, 0, Math.PI * 2);
    seedCtx.fill();
    seedCtx.fillStyle = '#231c18';
    seedCtx.beginPath();
    seedCtx.ellipse(hx, hy - 12, 16, 10, 0, Math.PI, Math.PI * 2);
    seedCtx.fill();
    seedCtx.fillStyle = '#2b201a';
    seedCtx.fillRect(hx - 9, hy - 5.5, 5.5, 1.8);
    seedCtx.fillRect(hx + 3.5, hy - 5.5, 5.5, 1.8);
    seedCtx.beginPath();
    seedCtx.arc(hx - 6, hy - 2, 1.9, 0, Math.PI * 2);
    seedCtx.fill();
    seedCtx.beginPath();
    seedCtx.arc(hx + 6, hy - 2, 1.9, 0, Math.PI * 2);
    seedCtx.fill();
    seedCtx.fillStyle = '#8f5348';
    seedCtx.fillRect(hx - 5, hy + 8.5, 10, 2);

    const seedImg = seedCtx.getImageData(0, 0, workW, workH);
    const res = seeded.detect(seedImg);
    const rawLm = res.landmarks?.[0] as Lm2D[] | undefined;
    if (!rawLm || rawLm.length < 25) return null;

    const unmapped: Lm2D[] = rawLm.map((p, idx) => {
      const ux = (p.x - oxNorm) / sc;
      const uy = (p.y - oyNorm) / sc;
      const vis = idx <= 10 && uy < 0.01 ? 0.02 : (p.visibility ?? 0.5);
      return { x: ux, y: uy, z: p.z, visibility: vis };
    });

    if (!isBiomUpright(unmapped)) return null;
    const worldLm = ((res.worldLandmarks?.[0] as Lm2D[] | undefined) ?? unmapped);
    const wristVis = pelvicWristConfidence(unmapped);
    const shHipVis =
      (unmapped[11]?.visibility ?? 0) +
      (unmapped[12]?.visibility ?? 0) +
      (unmapped[23]?.visibility ?? 0) +
      (unmapped[24]?.visibility ?? 0);
    return { lm: unmapped, worldLm, wristVis, score: shHipVis + 2.4 * wristVis };
  };

  const first = runWithHeadX(hxPrimary);
  if (first && first.wristVis >= 0.35) {
    return { lm: first.lm, worldLm: first.worldLm };
  }

  // Evaluate left/center/right collar anchors when a peripheral foreground arm or background split biased hxPrimary
  let best = first;
  for (const candHx of [0.55, 0.43, 0.38]) {
    if (first && Math.abs(candHx - hxPrimary) < 0.018) continue;
    const alt = runWithHeadX(candHx);
    if (alt && (!best || alt.score > best.score)) {
      best = alt;
      if (best.wristVis >= 0.45) break;
    }
  }
  return best ? { lm: best.lm, worldLm: best.worldLm } : null;
}

export function buildPoseWorkerResponse(
  seq: number,
  captureTimestampMs: number,
  lm: Lm2D[] | null,
  worldLm: Lm2D[] | null,
  seeded: boolean,
  aux?: {
    face?: WorkerFaceAux | null;
    hands?: WorkerHandAux[] | null;
    avgInferMs?: number;
    visionBudgetDegraded?: boolean;
    faceReady?: boolean;
    handReady?: boolean;
  },
): PoseWorkerResponse {
  const resp: PoseWorkerResponse = {
    type: 'pose',
    seq,
    captureTimestampMs,
    tsMs: captureTimestampMs,
    lm,
    worldLm,
    seeded,
    inferred: seeded,
    provenance: seeded ? 'inferred' : 'measured',
  };
  if (aux) {
    resp.face = aux.face ?? null;
    resp.hands = aux.hands ?? null;
    if (typeof aux.avgInferMs === 'number') resp.avgInferMs = aux.avgInferMs;
    if (typeof aux.visionBudgetDegraded === 'boolean') resp.visionBudgetDegraded = aux.visionBudgetDegraded;
    if (typeof aux.faceReady === 'boolean') resp.faceReady = aux.faceReady;
    if (typeof aux.handReady === 'boolean') resp.handReady = aux.handReady;
  }
  return resp;
}

/**
 * Pure testable frame classification & timestamp-preserving envelope builder.
 * Runs video detection and falls back to headless torso seeding (marked `inferred: true`,
 * `provenance: 'inferred'`), always preserving the original `captureTimestampMs`.
 */
export async function evaluatePoseWorkerFrame(params: {
  seq: number;
  captureTimestampMs: number;
  hintTorsoX: number | null;
  detectVideo: (intTs: number) => { landmarks?: Lm2D[][]; worldLandmarks?: Lm2D[][] };
  detectSeeded?: (hintTorsoX: number | null) => Promise<{ lm: Lm2D[]; worldLm: Lm2D[] } | null>;
  state: { lastVideoTs: number; lastSeededAttemptMs: number; lastSeededCache: { lm: Lm2D[]; worldLm: Lm2D[]; tsMs: number } | null };
}): Promise<PoseWorkerResponse> {
  const { seq, captureTimestampMs, hintTorsoX, detectVideo, detectSeeded, state } = params;
  const intTs = Math.max(state.lastVideoTs + 1, Math.round(captureTimestampMs));
  state.lastVideoTs = intTs;

  const res = detectVideo(intTs);
  const candLm = res.landmarks?.[0];
  if (candLm && isBiomUpright(candLm)) {
    state.lastSeededCache = null;
    const worldLm = res.worldLandmarks?.[0] ?? candLm;
    return buildPoseWorkerResponse(seq, captureTimestampMs, candLm, worldLm, false);
  }

  if (candLm && (candLm[0]?.visibility ?? 0) >= 0.45) {
    return buildPoseWorkerResponse(seq, captureTimestampMs, null, null, false);
  }

  if (intTs - state.lastSeededAttemptMs < 420) {
    if (state.lastSeededCache && intTs - state.lastSeededCache.tsMs < 900) {
      return buildPoseWorkerResponse(seq, captureTimestampMs, state.lastSeededCache.lm, state.lastSeededCache.worldLm, true);
    }
    return buildPoseWorkerResponse(seq, captureTimestampMs, null, null, false);
  }

  state.lastSeededAttemptMs = intTs;
  const rec = detectSeeded ? await detectSeeded(hintTorsoX) : null;
  if (rec) {
    state.lastSeededCache = { lm: rec.lm, worldLm: rec.worldLm, tsMs: intTs };
    return buildPoseWorkerResponse(seq, captureTimestampMs, rec.lm, rec.worldLm, true);
  }
  return buildPoseWorkerResponse(seq, captureTimestampMs, null, null, false);
}

async function initFaceAndHandLandmarkers(
  faceModelUrls: string[] | undefined,
  handModelUrls: string[] | undefined,
  preferCpu: boolean,
): Promise<void> {
  if (!visionFileset) return;
  if (Array.isArray(faceModelUrls)) {
    for (const url of faceModelUrls) {
      try {
        const resp = await fetch(url);
        if (!resp.ok) continue;
        const buf = await resp.arrayBuffer();
        const tryMakeFace = async (delegate: 'CPU' | 'GPU', sliceBuf: boolean) =>
          FaceLandmarker.createFromOptions(visionFileset, {
            baseOptions: { modelAssetBuffer: new Uint8Array(sliceBuf ? buf.slice(0) : buf), delegate },
            runningMode: 'VIDEO',
            numFaces: 1,
            outputFacialTransformationMatrixes: true,
            minFaceDetectionConfidence: 0.35,
            minFacePresenceConfidence: 0.35,
            minTrackingConfidence: 0.35,
          });
        if (preferCpu) {
          faceLmkr = await tryMakeFace('CPU', false);
        } else {
          try { faceLmkr = await tryMakeFace('GPU', true); }
          catch { faceLmkr = await tryMakeFace('CPU', false); }
        }
        break;
      } catch {}
    }
  }
  if (Array.isArray(handModelUrls)) {
    for (const url of handModelUrls) {
      try {
        const resp = await fetch(url);
        if (!resp.ok) continue;
        const buf = await resp.arrayBuffer();
        const tryMakeHand = async (delegate: 'CPU' | 'GPU', sliceBuf: boolean) =>
          HandLandmarker.createFromOptions(visionFileset, {
            baseOptions: { modelAssetBuffer: new Uint8Array(sliceBuf ? buf.slice(0) : buf), delegate },
            runningMode: 'VIDEO',
            numHands: 2,
            minHandDetectionConfidence: 0.35,
            minHandPresenceConfidence: 0.35,
            minTrackingConfidence: 0.35,
          });
        if (preferCpu) {
          handLmkr = await tryMakeHand('CPU', false);
        } else {
          try { handLmkr = await tryMakeHand('GPU', true); }
          catch { handLmkr = await tryMakeHand('CPU', false); }
        }
        break;
      } catch {}
    }
  }
}

let lastFaceAuxCache: WorkerFaceAux | null = null;

function runAuxFaceAndHand(
  inputCanvas: OffscreenCanvas,
  intTs: number,
  poseInferMs: number,
): { face: WorkerFaceAux | null; hands: WorkerHandAux[] | null; avgInferMs: number; visionBudgetDegraded: boolean; faceReady: boolean; handReady: boolean } {
  let face: WorkerFaceAux | null = null;
  let hands: WorkerHandAux[] | null = null;
  if ((faceLmkr || handLmkr) && !visionBudget.degraded) {
    const tAux0 = performance.now();
    if (faceLmkr) {
      const fullRateFace = activeRegion === 'head_face' || activeRegion === 'neck_bp';
      const shouldRunFace = fullRateFace || ((faceFrameCounter++ & 3) === 0);
      if (shouldRunFace) {
        try {
          const fres = faceLmkr.detectForVideo(inputCanvas, intTs);
          const flm = fres.faceLandmarks?.[0] as Lm2D[] | undefined;
          if (flm && flm.length > 454) {
            const matRaw = fres.facialTransformationMatrixes?.[0]?.data;
            const matrix = matRaw && matRaw.length >= 16 ? Array.from(matRaw, Number) : null;
            face = {
              matrix,
              nasion: flm[168] ?? null,
              menton: flm[152] ?? null,
              tragionR: flm[234] ?? null,
              tragionL: flm[454] ?? null,
              noseTip: flm[1] ?? null,
              confidence: matrix ? 0.92 : 0.80,
            };
          }
          lastFaceAuxCache = face;
        } catch {
          try { faceLmkr.close(); } catch {}
          faceLmkr = null;
          lastFaceAuxCache = null;
        }
      } else {
        face = lastFaceAuxCache;
      }
    }
    if (handLmkr) {
      try {
        const hres = handLmkr.detectForVideo(inputCanvas, intTs);
        const lms = hres.landmarks;
        if (lms && lms.length > 0) {
          hands = [];
          for (let i = 0; i < lms.length; i++) {
            const h = lms[i] as Lm2D[];
            if (!h || h.length < 9) continue;
            const cat = (hres.handedness?.[i]?.[0] ?? (hres as any).handednesses?.[i]?.[0]) as any;
            const label = String(cat?.categoryName ?? cat?.displayName ?? 'Unknown');
            const handedness: 'Left' | 'Right' | 'Unknown' =
              label === 'Left' ? 'Left' : label === 'Right' ? 'Right' : 'Unknown';
            const score = typeof cat?.score === 'number' ? cat.score : 0.85;
            hands.push({
              wrist: h[0],
              thumbTip: h[4],
              indexTip: h[8],
              handedness,
              confidence: score,
            });
          }
          if (hands.length === 0) hands = null;
        }
      } catch {
        try { handLmkr.close(); } catch {}
        handLmkr = null;
      }
    }
    const totalInferMs = poseInferMs + (performance.now() - tAux0);
    if (warmupRemaining > 0) {
      warmupRemaining--;
    } else {
      visionBudget = updateVisionBudget(visionBudget, totalInferMs);
    }
  } else if (warmupRemaining > 0) {
    warmupRemaining--;
  } else {
    visionBudget = updateVisionBudget(visionBudget, poseInferMs);
  }
  return {
    face,
    hands,
    avgInferMs: visionBudget.avgInferMs,
    visionBudgetDegraded: visionBudget.degraded,
    faceReady: !!faceLmkr,
    handReady: !!handLmkr,
  };
}

function disposeAllLandmarkers(): void {
  if (lmkrVideo) { try { lmkrVideo.close(); } catch {} lmkrVideo = null; }
  if (lmkrSeeded) { try { lmkrSeeded.close(); } catch {} lmkrSeeded = null; }
  if (faceLmkr) { try { faceLmkr.close(); } catch {} faceLmkr = null; }
  if (handLmkr) { try { handLmkr.close(); } catch {} handLmkr = null; }
  seededPromise = null;
  savedModelBuf = null;
  visionFileset = null;
  lastSeededCache = null;
  lastFaceAuxCache = null;
  faceFrameCounter = 0;
}

if (typeof self !== 'undefined') {
  self.onmessage = (ev: MessageEvent) => {
    const msg = ev.data;
    if (!msg || typeof msg !== 'object') return;

    if (msg.type === 'setRegion') {
      if (typeof msg.region === 'string' && msg.region) {
        activeRegion = msg.region;
        faceFrameCounter = 0;
      }
      return;
    }

    if (msg.type === 'dispose') {
      const gen = ++workerGen;
      messageQueue = messageQueue.then(() => {
        if (gen !== workerGen) return;
        disposeAllLandmarkers();
      });
      return;
    }

    if (msg.type === 'reset') {
      const gen = ++workerGen;
      messageQueue = messageQueue.then(() => {
        if (gen !== workerGen) return;
        lastSeededAttemptMs = -9999;
        lastSeededCache = null;
        lastFaceAuxCache = null;
        faceFrameCounter = 0;
        warmupRemaining = WORKER_WARMUP_FRAMES;
        visionBudget = createVisionBudgetState();
      });
      return;
    }

    const msgGen = workerGen;

    if (msg.type === 'init') {
      if (typeof msg.region === 'string' && msg.region) {
        activeRegion = msg.region;
        faceFrameCounter = 0;
      }
      messageQueue = messageQueue.then(async () => {
        if (msgGen !== workerGen) return;
        try {
          const { wasmBase, modelUrls, preferCpu, faceModelUrls, handModelUrls } = msg as {
            wasmBase: string;
            modelUrls: string[];
            preferCpu: boolean;
            faceModelUrls?: string[];
            handModelUrls?: string[];
          };
          visionFileset = await FilesetResolver.forVisionTasks(wasmBase);
          if (msgGen !== workerGen) { disposeAllLandmarkers(); return; }
          let loaded = false;
          let lastErr: any = null;

          for (const mUrl of modelUrls) {
            try {
              const resp = await fetch(mUrl);
              if (!resp.ok) continue;
              const buf = await resp.arrayBuffer();
              if (msgGen !== workerGen) { disposeAllLandmarkers(); return; }
              const tryMake = async (delegate: 'CPU' | 'GPU', sliceBuf: boolean) => {
                const inst = await PoseLandmarker.createFromOptions(visionFileset, {
                  baseOptions: { modelAssetBuffer: new Uint8Array(sliceBuf ? buf.slice(0) : buf), delegate },
                  runningMode: 'VIDEO',
                  numPoses: 1,
                  minPoseDetectionConfidence: 0.25,
                  minPosePresenceConfidence: 0.25,
                  minTrackingConfidence: 0.25,
                });
                activeModelUrl = mUrl;
                activeDelegate = delegate;
                savedModelBuf = delegate === 'CPU' ? null : buf;
                return inst;
              };
              if (preferCpu) {
                lmkrVideo = await tryMake('CPU', false);
              } else {
                try {
                  lmkrVideo = await tryMake('GPU', true);
                } catch {
                  lmkrVideo = await tryMake('CPU', false);
                }
              }
              loaded = true;
              break;
            } catch (err) {
              lastErr = err;
            }
          }
          if (!loaded) throw lastErr || new Error('Failed to load PoseLandmarker model');
          await initFaceAndHandLandmarkers(faceModelUrls, handModelUrls, preferCpu);
          if (msgGen !== workerGen) { disposeAllLandmarkers(); return; }
          (self as any).postMessage({
            type: 'ready',
            modelUrl: activeModelUrl,
            delegate: activeDelegate,
            faceReady: !!faceLmkr,
            handReady: !!handLmkr,
          });
        } catch (err: any) {
          if (msgGen !== workerGen) return;
          (self as any).postMessage({ type: 'error', message: err?.message || String(err) });
        }
      });
      return;
    }

    if (msg.type === 'frame') {
      const { bitmap, tsMs, captureTimestampMs: rawCaptureMs, hintTorsoX, seq } = msg as {
        bitmap: ImageBitmap;
        tsMs: number;
        captureTimestampMs?: number;
        hintTorsoX: number | null;
        seq: number;
      };
      messageQueue = messageQueue.then(async () => {
        if (msgGen !== workerGen) {
          try { bitmap.close(); } catch {}
          return;
        }
        const captureTimestampMs =
          typeof rawCaptureMs === 'number' && Number.isFinite(rawCaptureMs) ? rawCaptureMs : tsMs;
        const srcW = (bitmap as any).width || workW;
        const srcH = (bitmap as any).height || workH;
        const targetDims = computeWorkerCanvasDims(srcW, srcH, WORK_W);
        if (rawCanvas && (targetDims.width !== workW || targetDims.height !== workH)) {
          workW = targetDims.width;
          workH = targetDims.height;
          rawCanvas.width = workW;
          rawCanvas.height = workH;
          if (seedCanvas) {
            seedCanvas.width = workW;
            seedCanvas.height = workH;
          }
        }
        try {
          rawCtx?.drawImage(bitmap, 0, 0, workW, workH);
        } finally {
          try { bitmap.close(); } catch {}
        }

        if (!lmkrVideo || !rawCtx || !rawCanvas) {
          (self as any).postMessage(buildPoseWorkerResponse(seq, captureTimestampMs, null, null, false));
          return;
        }

        try {
          const intTs = Math.max(lastVideoTs + 1, Math.round(captureTimestampMs));
          lastVideoTs = intTs;

          const tPose0 = performance.now();
          let res: any;
          try {
            res = lmkrVideo.detectForVideo(rawCanvas, intTs);
          } catch (detErr) {
            if (activeDelegate === 'GPU' && visionFileset && savedModelBuf) {
              try { lmkrVideo.close(); } catch {}
              const cpuBuf = savedModelBuf;
              savedModelBuf = null;
              lmkrVideo = await PoseLandmarker.createFromOptions(visionFileset, {
                baseOptions: { modelAssetBuffer: new Uint8Array(cpuBuf), delegate: 'CPU' },
                runningMode: 'VIDEO',
                numPoses: 1,
                minPoseDetectionConfidence: 0.25,
                minPosePresenceConfidence: 0.25,
                minTrackingConfidence: 0.25,
              });
              activeDelegate = 'CPU';
              if (msgGen !== workerGen) return;
              (self as any).postMessage({
                type: 'ready',
                modelUrl: activeModelUrl,
                delegate: 'CPU',
                faceReady: !!faceLmkr,
                handReady: !!handLmkr,
              });
              res = lmkrVideo.detectForVideo(rawCanvas, intTs);
            } else {
              throw detErr;
            }
          }
          const poseInferMs = performance.now() - tPose0;
          const candLm = res.landmarks?.[0] as Lm2D[] | undefined;
          const aux = runAuxFaceAndHand(rawCanvas, intTs, poseInferMs);

          if (candLm && isBiomUpright(candLm)) {
            lastSeededCache = null;
            const worldLm = (res.worldLandmarks?.[0] as Lm2D[] | undefined) ?? candLm;
            (self as any).postMessage(
              buildPoseWorkerResponse(seq, captureTimestampMs, candLm, worldLm, false, aux),
            );
            return;
          }

          // Skip headless torso seeding when a real face/nose is already visible
          if (candLm && (candLm[0]?.visibility ?? 0) >= 0.45) {
            (self as any).postMessage(
              buildPoseWorkerResponse(seq, captureTimestampMs, null, null, false, aux),
            );
            return;
          }

          // Throttled close-up torso/pelvis fallback (head above top of frame or Stage-1 inverted ROI)
          if (intTs - lastSeededAttemptMs < 420) {
            if (lastSeededCache && intTs - lastSeededCache.tsMs < 900) {
              (self as any).postMessage(
                buildPoseWorkerResponse(seq, captureTimestampMs, lastSeededCache.lm, lastSeededCache.worldLm, true, aux),
              );
            } else {
              (self as any).postMessage(
                buildPoseWorkerResponse(seq, captureTimestampMs, null, null, false, aux),
              );
            }
            return;
          }
          lastSeededAttemptMs = intTs;
          const rawImg = rawCtx.getImageData(0, 0, workW, workH);
          const rec = await detectHeadlessTorso(rawImg, hintTorsoX);
          if (msgGen !== workerGen) return;
          if (rec) {
            lastSeededCache = { lm: rec.lm, worldLm: rec.worldLm, tsMs: intTs };
            (self as any).postMessage(
              buildPoseWorkerResponse(seq, captureTimestampMs, rec.lm, rec.worldLm, true, aux),
            );
          } else {
            (self as any).postMessage(
              buildPoseWorkerResponse(seq, captureTimestampMs, null, null, false, aux),
            );
          }
        } catch {
          if (msgGen !== workerGen) return;
          (self as any).postMessage(
            buildPoseWorkerResponse(seq, captureTimestampMs, null, null, false),
          );
        }
      });
    }
  };
}
