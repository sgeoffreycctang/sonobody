import * as THREE from 'three';
import presetsManifest from './presets_manifest.json' with { type: 'json' };
import type { BodyLaterality, BodyRegionId } from '../core/contracts';
import type { QuatTuple, Vec3Tuple } from '../core/coordinateFrames';
import type { SweepStep } from '../probe';

/**
 * Continuous guided sweep trajectories for SonoBody v4.0.
 *
 * - Smooth fractional interpolation across SweepStep keyframes (no Math.round quantization)
 * - Shortest-arc yaw unwrapping + smooth tilt/rock via monotonic Fritsch-Carlson PCHIP
 * - Continuous multi-preset Brachial Plexus trajectory (ISB -> STB -> SCB -> CCB -> AXB)
 *   using $C^1$ PCHIP anchor splines + Squad spherical cubic quaternion interpolation
 * - Explicit clavicle bone acoustic obstruction / window annotations when crossing SCB -> CCB
 * - Strictly deterministic stateless evaluation: bidirectional scrubbing returns bitwise-identical poses
 */

export interface InterpolatedSweepPose {
  t: number;
  slideMm: number;
  shiftMm: number;
  rotateDeg: number;
  tiltDeg: number;
  rockDeg: number;
  note: string;
  activeStepIndex: number;
}

export interface PresetManifestEntry {
  id: string;
  region: BodyRegionId;
  name: string;
  short: string;
  probe: 'convex' | 'linear' | 'hockey';
  apertureWidthM: number;
  depthM: number;
  gainDb: number;
  pressMm: number;
  rightLocalPose: {
    anchor: Vec3Tuple;
    lat: Vec3Tuple;
    beam: Vec3Tuple;
  };
  sweep: SweepStep[];
  caption: string;
}

export interface TrajectoryWaypoint {
  presetId: string;
  shortLabel: string;
  name: string;
  t: number;
  anchorLocalM: Vec3Tuple;
  lat: Vec3Tuple;
  beam: Vec3Tuple;
  elev: Vec3Tuple;
  orientation: QuatTuple;
  depthM: number;
  pressMm: number;
  gainDb: number;
  probeKind: 'convex' | 'linear' | 'hockey';
  clinicalNote: string;
}

export type AcousticWindowStatus = 'clear' | 'partial_clavicle_shadow' | 'clavicle_obstructed';

export interface ClavicleAcousticWindow {
  status: AcousticWindowStatus;
  obstructedBy: 'clavicle' | null;
  obstructionFraction: number; // [0..1] fraction of transducer beamlines hitting clavicle
  minClearanceMm: number;      // < 0 when intersecting clavicle shaft
  annotation: string;
}

export interface MultiPresetTrajectorySample {
  t: number;
  side: BodyLaterality;
  activePresetId: string;
  fromPresetId: string;
  toPresetId: string;
  segmentIndex: number;
  segmentProgress: number;
  anchorLocalM: Vec3Tuple;
  lat: Vec3Tuple;
  beam: Vec3Tuple;
  elev: Vec3Tuple;
  orientation: QuatTuple;
  depthM: number;
  pressMm: number;
  gainDb: number;
  acousticWindow: ClavicleAcousticWindow;
  instructionNote: string;
}

export interface MultiPresetTrajectory {
  id: string;
  title: string;
  regionId: BodyRegionId;
  presetSequence: string[];
  waypoints: TrajectoryWaypoint[];
}

function clamp(v: number, lo: number, hi: number): number {
  return Math.min(hi, Math.max(lo, Number.isFinite(v) ? v : lo));
}

function wrapAngleDeg(deg: number): number {
  const d = ((((deg + 180) % 360) + 360) % 360) - 180;
  return d === -180 ? 180 : d;
}

function dot3(a: readonly [number, number, number], b: readonly [number, number, number]): number {
  return a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
}

function cross3(a: readonly [number, number, number], b: readonly [number, number, number]): Vec3Tuple {
  return [
    a[1] * b[2] - a[2] * b[1],
    a[2] * b[0] - a[0] * b[2],
    a[0] * b[1] - a[1] * b[0],
  ];
}

function normalize3(v: readonly [number, number, number], fallback: Vec3Tuple): Vec3Tuple {
  const len = Math.hypot(v[0], v[1], v[2]);
  if (!Number.isFinite(len) || len < 1e-9) return [...fallback];
  return [v[0] / len, v[1] / len, v[2] / len];
}

function buildOrthonormalBasis(latIn: Vec3Tuple, beamIn: Vec3Tuple): {
  lat: Vec3Tuple;
  beam: Vec3Tuple;
  elev: Vec3Tuple;
  quat: THREE.Quaternion;
} {
  const beam = normalize3(beamIn, [0, 0, -1]);
  const latProj: Vec3Tuple = [
    latIn[0] - dot3(latIn, beam) * beam[0],
    latIn[1] - dot3(latIn, beam) * beam[1],
    latIn[2] - dot3(latIn, beam) * beam[2],
  ];
  const lat = normalize3(latProj, [1, 0, 0]);
  const elev = normalize3(cross3(lat, beam), [0, 1, 0]);
  const m = new THREE.Matrix4().makeBasis(
    new THREE.Vector3(...lat),
    new THREE.Vector3(...beam),
    new THREE.Vector3(...elev),
  );
  const quat = new THREE.Quaternion().setFromRotationMatrix(m).normalize();
  return { lat, beam, elev, quat };
}

/** Fritsch-Carlson monotonic cubic Hermite (PCHIP) tangents for C^1 non-overshooting interpolation. */
function computePchipTangents(ts: readonly number[], vs: readonly number[]): number[] {
  const n = ts.length;
  const d = new Array<number>(n).fill(0);
  if (n < 2) return d;
  if (n === 2) {
    const dt = Math.max(1e-9, ts[1] - ts[0]);
    const slope = (vs[1] - vs[0]) / dt;
    d[0] = slope;
    d[1] = slope;
    return d;
  }

  const h = new Array<number>(n - 1);
  const delta = new Array<number>(n - 1);
  for (let i = 0; i < n - 1; i++) {
    h[i] = Math.max(1e-9, ts[i + 1] - ts[i]);
    delta[i] = (vs[i + 1] - vs[i]) / h[i];
  }

  for (let i = 1; i < n - 1; i++) {
    if (delta[i - 1] * delta[i] <= 0) {
      d[i] = 0;
    } else {
      const w1 = 2 * h[i] + h[i - 1];
      const w2 = h[i] + 2 * h[i - 1];
      d[i] = (w1 + w2) / (w1 / delta[i - 1] + w2 / delta[i]);
    }
  }

  // Endpoint one-sided shape-preserving slopes
  const endSlope = (h0: number, h1: number, d0: number, d1: number): number => {
    let s = ((2 * h0 + h1) * d0 - h0 * d1) / Math.max(1e-9, h0 + h1);
    if (s * d0 <= 0) return 0;
    if (d0 * d1 <= 0 && Math.abs(s) > Math.abs(3 * d0)) s = 3 * d0;
    return s;
  };
  d[0] = endSlope(h[0], h[1], delta[0], delta[1]);
  d[n - 1] = endSlope(h[n - 2], h[n - 3 >= 0 ? n - 3 : n - 2], delta[n - 2], delta[n - 3 >= 0 ? n - 3 : n - 2]);
  return d;
}

function evalPchipSegment(
  t0: number,
  t1: number,
  v0: number,
  v1: number,
  m0: number,
  m1: number,
  t: number,
): number {
  const dt = t1 - t0;
  if (dt <= 1e-12) return v1;
  const u = clamp((t - t0) / dt, 0, 1);
  const u2 = u * u;
  const u3 = u2 * u;
  const h00 = 2 * u3 - 3 * u2 + 1;
  const h10 = u3 - 2 * u2 + u;
  const h01 = -2 * u3 + 3 * u2;
  const h11 = u3 - u2;
  return h00 * v0 + h10 * dt * m0 + h01 * v1 + h11 * dt * m1;
}

/**
 * Evaluate a single preset's SweepStep keyframes continuously at normalized t in [0, 1].
 * NEVER applies Math.round; uses shortest-arc yaw unwrapping and smooth fractional interpolation.
 */
export function evaluatePresetSweep(
  steps: ReadonlyArray<SweepStep>,
  tRaw: number,
  side: BodyLaterality = 'right',
  options?: { interpolation?: 'hermite' | 'linear' },
): InterpolatedSweepPose {
  if (!steps.length) {
    return {
      t: 0,
      slideMm: 0,
      shiftMm: 0,
      rotateDeg: 0,
      tiltDeg: 0,
      rockDeg: 0,
      note: '',
      activeStepIndex: 0,
    };
  }

  const sorted = [...steps].sort((a, b) => a.t - b.t);
  const t = clamp(tRaw, sorted[0].t, sorted[sorted.length - 1].t);
  const s = side === 'left' ? -1 : 1;

  if (sorted.length === 1) {
    const k = sorted[0];
    return {
      t,
      slideMm: s * k.slide,
      shiftMm: k.shift,
      rotateDeg: wrapAngleDeg(s * k.rotate),
      tiltDeg: s * k.tilt,
      rockDeg: k.rock,
      note: k.note,
      activeStepIndex: 0,
    };
  }

  // Shortest-arc yaw unwrapping across keyframes
  const ts = sorted.map((k) => k.t);
  const slides = sorted.map((k) => k.slide);
  const shifts = sorted.map((k) => k.shift);
  const tilts = sorted.map((k) => k.tilt);
  const rocks = sorted.map((k) => k.rock);
  const rotsUnwrapped = new Array<number>(sorted.length);
  rotsUnwrapped[0] = wrapAngleDeg(sorted[0].rotate);
  for (let i = 1; i < sorted.length; i++) {
    const delta = wrapAngleDeg(sorted[i].rotate - rotsUnwrapped[i - 1]);
    rotsUnwrapped[i] = rotsUnwrapped[i - 1] + delta;
  }

  let segIdx = sorted.length - 2;
  for (let i = 0; i < sorted.length - 1; i++) {
    if (t >= ts[i] && t <= ts[i + 1]) {
      segIdx = i;
      break;
    }
  }

  const useHermite = (options?.interpolation ?? 'hermite') === 'hermite';
  let slideVal: number;
  let shiftVal: number;
  let rotVal: number;
  let tiltVal: number;
  let rockVal: number;

  if (useHermite) {
    const mSlide = computePchipTangents(ts, slides);
    const mShift = computePchipTangents(ts, shifts);
    const mRot = computePchipTangents(ts, rotsUnwrapped);
    const mTilt = computePchipTangents(ts, tilts);
    const mRock = computePchipTangents(ts, rocks);
    const t0 = ts[segIdx], t1 = ts[segIdx + 1];
    slideVal = evalPchipSegment(t0, t1, slides[segIdx], slides[segIdx + 1], mSlide[segIdx], mSlide[segIdx + 1], t);
    shiftVal = evalPchipSegment(t0, t1, shifts[segIdx], shifts[segIdx + 1], mShift[segIdx], mShift[segIdx + 1], t);
    rotVal = evalPchipSegment(t0, t1, rotsUnwrapped[segIdx], rotsUnwrapped[segIdx + 1], mRot[segIdx], mRot[segIdx + 1], t);
    tiltVal = evalPchipSegment(t0, t1, tilts[segIdx], tilts[segIdx + 1], mTilt[segIdx], mTilt[segIdx + 1], t);
    rockVal = evalPchipSegment(t0, t1, rocks[segIdx], rocks[segIdx + 1], mRock[segIdx], mRock[segIdx + 1], t);
  } else {
    const dt = Math.max(1e-12, ts[segIdx + 1] - ts[segIdx]);
    const f = clamp((t - ts[segIdx]) / dt, 0, 1);
    slideVal = slides[segIdx] + (slides[segIdx + 1] - slides[segIdx]) * f;
    shiftVal = shifts[segIdx] + (shifts[segIdx + 1] - shifts[segIdx]) * f;
    rotVal = rotsUnwrapped[segIdx] + (rotsUnwrapped[segIdx + 1] - rotsUnwrapped[segIdx]) * f;
    tiltVal = tilts[segIdx] + (tilts[segIdx + 1] - tilts[segIdx]) * f;
    rockVal = rocks[segIdx] + (rocks[segIdx + 1] - rocks[segIdx]) * f;
  }

  let activeStepIndex = 0;
  for (let i = 0; i < sorted.length; i++) {
    if (t + 0.05 >= sorted[i].t) activeStepIndex = i;
  }

  return {
    t,
    slideMm: s * slideVal,
    shiftMm: shiftVal,
    rotateDeg: wrapAngleDeg(s * rotVal),
    tiltDeg: s * tiltVal,
    rockDeg: rockVal,
    note: sorted[activeStepIndex].note,
    activeStepIndex,
  };
}

/**
 * Evaluate geometric beam intersection with the canonical neck_bp clavicle shaft
 * (2-segment curved S-shaft matching neck_bp_v1_manifest.json bounds).
 */
export function evaluateClavicleAcousticWindow(
  anchorLocalM: Vec3Tuple,
  latDir: Vec3Tuple,
  beamDir: Vec3Tuple,
  apertureWidthM: number,
  depthM: number,
  side: BodyLaterality = 'right',
): ClavicleAcousticWindow {
  const sx = side === 'left' ? -1 : 1;
  // Two-segment curved clavicle shaft in bilateral midline neck_bp pod-local space (metres; shifted by -0.085 from v4 origin)
  const pMed: Vec3Tuple = [-0.017 * sx, -0.008, 0.045];
  const pMid: Vec3Tuple = [-0.083 * sx, -0.002, 0.004];
  const pLat: Vec3Tuple = [-0.147 * sx, 0.006, -0.038];
  const shaftRadius = 0.0095;

  const distPointToSeg = (p: Vec3Tuple, a: Vec3Tuple, b: Vec3Tuple): number => {
    const abx = b[0] - a[0], aby = b[1] - a[1], abz = b[2] - a[2];
    const ab2 = abx * abx + aby * aby + abz * abz;
    const apx = p[0] - a[0], apy = p[1] - a[1], apz = p[2] - a[2];
    const tSeg = ab2 > 1e-12 ? clamp((apx * abx + apy * aby + apz * abz) / ab2, 0, 1) : 0;
    const cx = a[0] + abx * tSeg - p[0];
    const cy = a[1] + aby * tSeg - p[1];
    const cz = a[2] + abz * tSeg - p[2];
    return Math.hypot(cx, cy, cz);
  };

  const nBeams = 15;
  const nSteps = 20;
  const maxCheckDepth = Math.min(depthM, 0.035);
  let hitBeams = 0;
  let minClearanceM = Infinity;

  for (let b = 0; b < nBeams; b++) {
    const u = ((b + 0.5) / nBeams - 0.5) * apertureWidthM;
    const bx = anchorLocalM[0] + latDir[0] * u;
    const by = anchorLocalM[1] + latDir[1] * u;
    const bz = anchorLocalM[2] + latDir[2] * u;
    let beamHit = false;
    for (let s = 0; s <= nSteps; s++) {
      const r = (s / nSteps) * maxCheckDepth;
      const pt: Vec3Tuple = [
        bx + beamDir[0] * r,
        by + beamDir[1] * r,
        bz + beamDir[2] * r,
      ];
      const d = Math.min(distPointToSeg(pt, pMed, pMid), distPointToSeg(pt, pMid, pLat)) - shaftRadius;
      if (d < minClearanceM) minClearanceM = d;
      if (d <= 0) {
        beamHit = true;
      }
    }
    if (beamHit) hitBeams++;
  }

  const frac = hitBeams / nBeams;
  if (frac >= 0.40) {
    return {
      status: 'clavicle_obstructed',
      obstructedBy: 'clavicle',
      obstructionFraction: frac,
      minClearanceMm: minClearanceM * 1000,
      annotation: 'Clavicle crossing: dense cortical reflection & posterior acoustic shadow obscure underlying brachial plexus divisions/cords until sliding inferiorly into the costoclavicular window (CCB) or tilting caudally behind clavicle (SCB).',
    };
  }
  if (frac > 0.08) {
    return {
      status: 'partial_clavicle_shadow',
      obstructedBy: 'clavicle',
      obstructionFraction: frac,
      minClearanceMm: minClearanceM * 1000,
      annotation: 'Clavicle border shadow: partial lateral acoustic edge shadow from clavicle cortex; keep beam angled clear of clavicular shaft.',
    };
  }
  return {
    status: 'clear',
    obstructedBy: null,
    obstructionFraction: frac,
    minClearanceMm: minClearanceM * 1000,
    annotation: 'Clear acoustic window onto brachial plexus structures.',
  };
}

const BRACHIAL_PLEXUS_SEQUENCE = ['isb', 'stb', 'scb', 'ccb', 'axb'] as const;

let cachedBpTrajectory: MultiPresetTrajectory | null = null;

/**
 * Build the continuous multi-preset Brachial Plexus trajectory (ISB -> STB -> SCB -> CCB -> AXB)
 * directly from presets_manifest.json with arc-length normalized parameter t in [0, 1].
 */
export function getBrachialPlexusTrajectory(): MultiPresetTrajectory {
  if (cachedBpTrajectory) return cachedBpTrajectory;
  const presets = (presetsManifest as unknown as { presets: PresetManifestEntry[] }).presets;
  const byId = new Map(presets.map((p) => [p.id, p]));

  const entries = BRACHIAL_PLEXUS_SEQUENCE.map((id) => {
    const p = byId.get(id);
    if (!p) {
      throw new Error(`Missing preset "${id}" in presets_manifest.json`);
    }
    return p;
  });

  const cumDist = [0];
  for (let i = 1; i < entries.length; i++) {
    const a = entries[i - 1].rightLocalPose.anchor;
    const b = entries[i].rightLocalPose.anchor;
    cumDist.push(cumDist[i - 1] + Math.hypot(b[0] - a[0], b[1] - a[1], b[2] - a[2]));
  }
  const totalDist = Math.max(1e-6, cumDist[cumDist.length - 1]);

  const notesByPreset: Record<string, string> = {
    isb: 'ISB (C5–C7 roots): Stacked hypoechoic roots ("traffic-light" sign) between anterior & middle scalene muscles.',
    stb: 'STB (Superior trunk): Trace C5 & C6 caudally until fusing into Superior trunk deep to omohyoid before suprascapular branch.',
    scb: 'SCB (Supraclavicular corner pocket): Angle caudally posterior to clavicle; trunks/divisions sit superolateral to subclavian a. on 1st rib above pleura.',
    ccb: 'CCB (Costoclavicular space): Cross inferior to clavicle; lateral, posterior & medial cords cluster lateral to axillary a. deep to subclavius.',
    axb: 'AXB (Axillary terminal nerves): Slide distally into axillary crease; median, ulnar, radial & musculocutaneous nerves surround axillary/brachial artery.',
  };

  const waypoints: TrajectoryWaypoint[] = entries.map((p, idx) => {
    const basis = buildOrthonormalBasis(p.rightLocalPose.lat, p.rightLocalPose.beam);
    return {
      presetId: p.id,
      shortLabel: p.short,
      name: p.name,
      t: cumDist[idx] / totalDist,
      anchorLocalM: [...p.rightLocalPose.anchor],
      lat: basis.lat,
      beam: basis.beam,
      elev: basis.elev,
      orientation: [basis.quat.x, basis.quat.y, basis.quat.z, basis.quat.w],
      depthM: p.depthM,
      pressMm: p.pressMm,
      gainDb: p.gainDb,
      probeKind: p.probe,
      clinicalNote: notesByPreset[p.id] ?? p.caption,
    };
  });

  cachedBpTrajectory = {
    id: 'brachial_plexus_continuous',
    title: 'Continuous Brachial Plexus Sweep (ISB → STB → SCB → CCB → AXB)',
    regionId: 'neck_bp',
    presetSequence: [...BRACHIAL_PLEXUS_SEQUENCE],
    waypoints,
  };
  return cachedBpTrajectory;
}

/**
 * Evaluate a continuous multi-preset trajectory at any t in [0, 1].
 * Guaranteed deterministic & reversible: returning to any timestamp t produces
 * the bitwise-identical continuous pose and acoustic window annotation.
 */
export function evaluateMultiPresetTrajectory(
  trajectory: MultiPresetTrajectory,
  tRaw: number,
  side: BodyLaterality = 'right',
): MultiPresetTrajectorySample {
  const wps = trajectory.waypoints;
  if (!wps.length) {
    throw new Error('Trajectory contains no waypoints.');
  }
  const t = clamp(tRaw, 0, 1);
  const sx = side === 'left' ? -1 : 1;

  if (wps.length === 1) {
    const w = wps[0];
    const anchor: Vec3Tuple = [w.anchorLocalM[0] * sx, w.anchorLocalM[1], w.anchorLocalM[2]];
    const b = buildOrthonormalBasis(
      [w.lat[0] * sx, w.lat[1], w.lat[2]],
      [w.beam[0] * sx, w.beam[1], w.beam[2]],
    );
    const aw = evaluateClavicleAcousticWindow(anchor, b.lat, b.beam, 0.048, w.depthM, side);
    return {
      t,
      side,
      activePresetId: w.presetId,
      fromPresetId: w.presetId,
      toPresetId: w.presetId,
      segmentIndex: 0,
      segmentProgress: 0,
      anchorLocalM: anchor,
      lat: b.lat,
      beam: b.beam,
      elev: b.elev,
      orientation: [b.quat.x, b.quat.y, b.quat.z, b.quat.w],
      depthM: w.depthM,
      pressMm: w.pressMm,
      gainDb: w.gainDb,
      acousticWindow: aw,
      instructionNote: w.clinicalNote,
    };
  }

  let segIdx = wps.length - 2;
  for (let i = 0; i < wps.length - 1; i++) {
    if (t >= wps[i].t && t <= wps[i + 1].t) {
      segIdx = i;
      break;
    }
  }

  const w0 = wps[segIdx];
  const w1 = wps[segIdx + 1];
  const segSpan = Math.max(1e-12, w1.t - w0.t);
  const segFrac = clamp((t - w0.t) / segSpan, 0, 1);

  const ts = wps.map((w) => w.t);
  const xs = wps.map((w) => w.anchorLocalM[0]);
  const ys = wps.map((w) => w.anchorLocalM[1]);
  const zs = wps.map((w) => w.anchorLocalM[2]);
  const depths = wps.map((w) => w.depthM);
  const presses = wps.map((w) => w.pressMm);
  const gains = wps.map((w) => w.gainDb);

  const mx = computePchipTangents(ts, xs);
  const my = computePchipTangents(ts, ys);
  const mz = computePchipTangents(ts, zs);
  const mDepth = computePchipTangents(ts, depths);
  const mPress = computePchipTangents(ts, presses);
  const mGain = computePchipTangents(ts, gains);

  const ax = evalPchipSegment(w0.t, w1.t, xs[segIdx], xs[segIdx + 1], mx[segIdx], mx[segIdx + 1], t);
  const ay = evalPchipSegment(w0.t, w1.t, ys[segIdx], ys[segIdx + 1], my[segIdx], my[segIdx + 1], t);
  const az = evalPchipSegment(w0.t, w1.t, zs[segIdx], zs[segIdx + 1], mz[segIdx], mz[segIdx + 1], t);
  const depthM = evalPchipSegment(w0.t, w1.t, depths[segIdx], depths[segIdx + 1], mDepth[segIdx], mDepth[segIdx + 1], t);
  const pressMm = evalPchipSegment(w0.t, w1.t, presses[segIdx], presses[segIdx + 1], mPress[segIdx], mPress[segIdx + 1], t);
  const gainDb = evalPchipSegment(w0.t, w1.t, gains[segIdx], gains[segIdx + 1], mGain[segIdx], mGain[segIdx + 1], t);

  // Regularized orientation interpolation: C^1 PCHIP-smoothed beam direction +
  // minimal-twist parallel-transported shortest-arc yaw around beam(t)
  const bxs = wps.map((w) => w.beam[0]);
  const bys = wps.map((w) => w.beam[1]);
  const bzs = wps.map((w) => w.beam[2]);
  const mbx = computePchipTangents(ts, bxs);
  const mby = computePchipTangents(ts, bys);
  const mbz = computePchipTangents(ts, bzs);
  const bx = evalPchipSegment(w0.t, w1.t, bxs[segIdx], bxs[segIdx + 1], mbx[segIdx], mbx[segIdx + 1], t);
  const by = evalPchipSegment(w0.t, w1.t, bys[segIdx], bys[segIdx + 1], mby[segIdx], mby[segIdx + 1], t);
  const bz = evalPchipSegment(w0.t, w1.t, bzs[segIdx], bzs[segIdx + 1], mbz[segIdx], mbz[segIdx + 1], t);
  const beamCanon = normalize3([bx, by, bz], w0.beam);

  const vBeam0 = new THREE.Vector3(...w0.beam);
  const vBeam1 = new THREE.Vector3(...w1.beam);
  const vBeamT = new THREE.Vector3(...beamCanon);

  const qEndAlign = new THREE.Quaternion().setFromUnitVectors(vBeam0, vBeam1);
  const lat0AtEnd = new THREE.Vector3(...w0.lat).applyQuaternion(qEndAlign);
  lat0AtEnd.addScaledVector(vBeam1, -lat0AtEnd.dot(vBeam1)).normalize();
  const lat1Vec = new THREE.Vector3(...w1.lat).normalize();
  const sinYaw = new THREE.Vector3().crossVectors(lat0AtEnd, lat1Vec).dot(vBeam1);
  const cosYaw = clamp(lat0AtEnd.dot(lat1Vec), -1, 1);
  const totalYawRad = Math.atan2(sinYaw, cosYaw);

  const qCurAlign = new THREE.Quaternion().setFromUnitVectors(vBeam0, vBeamT);
  const smoothYawFrac = segFrac * segFrac * (3 - 2 * segFrac);
  const latCurVec = new THREE.Vector3(...w0.lat)
    .applyQuaternion(qCurAlign)
    .applyAxisAngle(vBeamT, totalYawRad * smoothYawFrac);

  // Mirror cleanly across sagittal plane X=0 if Left side
  const anchorLocalM: Vec3Tuple = [ax * sx, ay, az];
  const mirrored = buildOrthonormalBasis(
    [latCurVec.x * sx, latCurVec.y, latCurVec.z],
    [beamCanon[0] * sx, beamCanon[1], beamCanon[2]],
  );

  const acousticWindow = evaluateClavicleAcousticWindow(
    anchorLocalM,
    mirrored.lat,
    mirrored.beam,
    0.048,
    depthM,
    side,
  );

  const activePresetId = segFrac < 0.5 ? w0.presetId : w1.presetId;
  let instructionNote = segFrac < 0.5 ? w0.clinicalNote : w1.clinicalNote;
  if (w0.presetId === 'scb' && w1.presetId === 'ccb' && acousticWindow.status !== 'clear') {
    instructionNote = `[SCB → CCB Clavicle Crossing] ${acousticWindow.annotation}`;
  }

  return {
    t,
    side,
    activePresetId,
    fromPresetId: w0.presetId,
    toPresetId: w1.presetId,
    segmentIndex: segIdx,
    segmentProgress: segFrac,
    anchorLocalM,
    lat: mirrored.lat,
    beam: mirrored.beam,
    elev: mirrored.elev,
    orientation: [mirrored.quat.x, mirrored.quat.y, mirrored.quat.z, mirrored.quat.w],
    depthM,
    pressMm,
    gainDb,
    acousticWindow,
    instructionNote,
  };
}

/**
 * Bidirectional interactive sweep playback & scrubber session.
 * No parameter properties in constructor so Node --experimental-strip-types runs cleanly.
 */
export class GuidedSweepSession {
  private trajectory: MultiPresetTrajectory;
  private side: BodyLaterality;
  private currentT = 0;
  private playing = false;
  private direction: 1 | -1 = 1;
  private speedPerSec = 0.14;

  constructor(trajectory?: MultiPresetTrajectory, side: BodyLaterality = 'right') {
    this.trajectory = trajectory ?? getBrachialPlexusTrajectory();
    this.side = side;
  }

  setSide(side: BodyLaterality) {
    this.side = side;
  }

  getSide(): BodyLaterality {
    return this.side;
  }

  getTrajectory(): MultiPresetTrajectory {
    return this.trajectory;
  }

  getT(): number {
    return this.currentT;
  }

  isPlaying(): boolean {
    return this.playing;
  }

  play(direction: 1 | -1 = 1) {
    this.direction = direction;
    this.playing = true;
  }

  pause() {
    this.playing = false;
  }

  reverse() {
    this.direction = this.direction === 1 ? -1 : 1;
  }

  setSpeed(tUnitsPerSec: number) {
    this.speedPerSec = Math.max(0.01, Math.min(2.0, Number.isFinite(tUnitsPerSec) ? tUnitsPerSec : 0.14));
  }

  scrubTo(t: number): MultiPresetTrajectorySample {
    this.currentT = clamp(t, 0, 1);
    return this.sample();
  }

  jumpToPreset(presetId: string): MultiPresetTrajectorySample | null {
    const wp = this.trajectory.waypoints.find((w) => w.presetId === presetId);
    if (!wp) return null;
    this.currentT = wp.t;
    return this.sample();
  }

  step(dtSec: number): MultiPresetTrajectorySample {
    if (this.playing && dtSec > 0) {
      const next = this.currentT + this.direction * this.speedPerSec * dtSec;
      if (next >= 1) {
        this.currentT = 1;
        this.playing = false;
      } else if (next <= 0) {
        this.currentT = 0;
        this.playing = false;
      } else {
        this.currentT = next;
      }
    }
    return this.sample();
  }

  sample(): MultiPresetTrajectorySample {
    return evaluateMultiPresetTrajectory(this.trajectory, this.currentT, this.side);
  }
}
