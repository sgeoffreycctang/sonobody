import type { BodyLaterality, BodyRegionId, SonoPrimitiveType, VesselKind } from '../core/contracts';
import { blenderToThree, type Vec3Tuple } from '../core/coordinateFrames';
import { REGION_POD_SPECS } from './anatomyRegistry';
import { getModelsBaseOverride, resolveModelsUrl } from './anatomyLoader';
import { encodeHalfFloatId } from './tissueProperties';

export type Vec3Like =
  | readonly [number, number, number]
  | { readonly x: number; readonly y: number; readonly z: number };

export interface NeurovascularCurveRecord {
  id: string;
  masterId?: string;
  region: BodyRegionId;
  name: string;
  category: string;
  splineIndex?: number;
  pointsM: Vec3Tuple[];
  radiiMm: number[];
  sNorm: number[];
  totalLengthM: number;
  minM: Vec3Tuple;
  maxM: Vec3Tuple;
  coordinateSpace: 'pod_local_m' | 'whole_body_m';
  reviewedCalibreSource?: string;
  subResolutionCandidate?: boolean;
  rMajorMm?: number[];
  rMinorMm?: number[];
  rollRad?: number[];
  primitiveType?: SonoPrimitiveType;
  vesselKind?: VesselKind;
}

export interface NeurovascularCurvesDataset {
  schemaVersion: string;
  units: 'm' | 'mm';
  bilateralNative?: boolean;
  curvesByRegion: Partial<Record<BodyRegionId, NeurovascularCurveRecord[]>>;
  allCurves: NeurovascularCurveRecord[];
  sourceUrl?: string;
}

export interface LocalCurveCalibreSample {
  sNorm: number;
  positionM: Vec3Tuple;
  tangent: Vec3Tuple;
  radiusMm: number;
  diameterMm: number;
}

export interface AcousticResolutionThresholds {
  freqMHz: number;
  wavelengthMm: number;
  lateralResMm: number;
  axialResMm: number;
  thresholdMm: number;
}

export interface AcousticResolutionResult extends AcousticResolutionThresholds {
  diameterMm: number;
  resolvedOnBMode: boolean;
  subResolutionAnatomical: boolean;
}

export interface SubResolutionQueryFrame {
  origin: Vec3Like;
  lat: Vec3Like;
  depth: Vec3Like;
  elev?: Vec3Like;
}

export interface SubResolutionBranchHit {
  id: string;
  name: string;
  category: string;
  region: BodyRegionId;
  sNorm: number;
  radiusMm: number;
  radiiMm: readonly number[];
  diameterMm: number;
  worldPosM: Vec3Tuple;
  planeUvM: [number, number];
  elevOffsetM: number;
  distanceToPlaneMm: number;
  resolvedOnBMode: boolean;
  subResolutionAnatomical: boolean;
  thresholdMm: number;
  lateralResMm: number;
  axialResMm: number;
}

export const EMPTY_NEUROVASCULAR_CURVES: NeurovascularCurvesDataset = Object.freeze({
  schemaVersion: 'empty',
  units: 'm',
  curvesByRegion: Object.freeze({}),
  allCurves: Object.freeze([]) as unknown as NeurovascularCurveRecord[],
});

let cachedDataset: NeurovascularCurvesDataset = EMPTY_NEUROVASCULAR_CURVES;

function toVec3Tuple(v: Vec3Like): Vec3Tuple {
  if (Array.isArray(v)) {
    return [Number(v[0]) || 0, Number(v[1]) || 0, Number(v[2]) || 0];
  }
  const obj = v as { readonly x: number; readonly y: number; readonly z: number };
  return [Number(obj.x) || 0, Number(obj.y) || 0, Number(obj.z) || 0];
}

function sub3(a: readonly [number, number, number], b: readonly [number, number, number]): Vec3Tuple {
  return [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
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

function normalize3(v: readonly [number, number, number], fallback: Vec3Tuple = [0, 1, 0]): Vec3Tuple {
  const len = Math.hypot(v[0], v[1], v[2]);
  if (!Number.isFinite(len) || len < 1e-12) return [...fallback];
  return [v[0] / len, v[1] / len, v[2] / len];
}

function clamp(v: number, lo: number, hi: number): number {
  if (!Number.isFinite(v)) return lo;
  return Math.min(hi, Math.max(lo, v));
}

export function computeArcLengthParams(pointsM: readonly Vec3Tuple[]): { sNorm: number[]; totalLengthM: number } {
  const n = pointsM.length;
  if (n === 0) return { sNorm: [], totalLengthM: 0 };
  if (n === 1) return { sNorm: [0], totalLengthM: 0 };

  const cum = new Array<number>(n);
  cum[0] = 0;
  for (let i = 1; i < n; i++) {
    const d = Math.hypot(
      pointsM[i][0] - pointsM[i - 1][0],
      pointsM[i][1] - pointsM[i - 1][1],
      pointsM[i][2] - pointsM[i - 1][2],
    );
    cum[i] = cum[i - 1] + Math.max(d, 1e-7);
  }
  const totalLengthM = cum[n - 1];
  const sNorm = cum.map((s) => (totalLengthM > 1e-9 ? s / totalLengthM : 0));
  sNorm[n - 1] = 1;
  return { sNorm, totalLengthM };
}

function computeBounds(pointsM: readonly Vec3Tuple[]): { minM: Vec3Tuple; maxM: Vec3Tuple } {
  if (pointsM.length === 0) {
    return { minM: [0, 0, 0], maxM: [0, 0, 0] };
  }
  const minM: Vec3Tuple = [Infinity, Infinity, Infinity];
  const maxM: Vec3Tuple = [-Infinity, -Infinity, -Infinity];
  for (const p of pointsM) {
    if (p[0] < minM[0]) minM[0] = p[0];
    if (p[1] < minM[1]) minM[1] = p[1];
    if (p[2] < minM[2]) minM[2] = p[2];
    if (p[0] > maxM[0]) maxM[0] = p[0];
    if (p[1] > maxM[1]) maxM[1] = p[1];
    if (p[2] > maxM[2]) maxM[2] = p[2];
  }
  return { minM, maxM };
}

function makeCurveRecordFromPoints(
  id: string,
  region: BodyRegionId,
  name: string,
  category: string,
  coordSpace: 'pod_local_m' | 'whole_body_m',
  pointsM: Vec3Tuple[],
  radiiMm: number[],
  raw: any,
  splineIndex?: number,
): NeurovascularCurveRecord | null {
  if (pointsM.length < 2 || radiiMm.length !== pointsM.length) return null;

  const arc = computeArcLengthParams(pointsM);
  const sNorm =
    Array.isArray(raw?.sNorm) && raw.sNorm.length === pointsM.length
      ? raw.sNorm.map((v: any) => clamp(Number(v), 0, 1))
      : arc.sNorm;
  const bounds = computeBounds(pointsM);

  const rMajorMm = Array.isArray(raw?.rMajorMm) && raw.rMajorMm.length === pointsM.length
    ? raw.rMajorMm.map((v: any) => Math.max(0.02, Number(v) || 0.25))
    : undefined;
  const rMinorMm = Array.isArray(raw?.rMinorMm) && raw.rMinorMm.length === pointsM.length
    ? raw.rMinorMm.map((v: any) => Math.max(0.02, Number(v) || 0.25))
    : undefined;
  const rollRad = Array.isArray(raw?.rollRad) && raw.rollRad.length === pointsM.length
    ? raw.rollRad.map((v: any) => Number(v) || 0)
    : undefined;
  const primRaw = raw?.primitiveType;
  const primitiveType: SonoPrimitiveType | undefined =
    primRaw === 'volumetric_solid' || primRaw === 'acoustic_sheet' || primRaw === 'analytic_tube' || primRaw === 'layered_organ'
      ? primRaw
      : undefined;
  const vkRaw = raw?.vesselKind;
  const vesselKind: VesselKind | undefined =
    vkRaw === 'none' || vkRaw === 'artery' || vkRaw === 'vein'
      ? vkRaw
      : undefined;

  return {
    id,
    masterId: raw?.masterId ? String(raw.masterId) : undefined,
    region,
    name,
    category,
    splineIndex,
    pointsM,
    radiiMm,
    sNorm,
    totalLengthM: Number.isFinite(raw?.totalLengthM) ? Number(raw.totalLengthM) : arc.totalLengthM,
    minM: Array.isArray(raw?.minM) && raw.minM.length >= 3 ? [raw.minM[0], raw.minM[1], raw.minM[2]] : bounds.minM,
    maxM: Array.isArray(raw?.maxM) && raw.maxM.length >= 3 ? [raw.maxM[0], raw.maxM[1], raw.maxM[2]] : bounds.maxM,
    coordinateSpace: coordSpace,
    reviewedCalibreSource: raw?.reviewedCalibreSource ? String(raw.reviewedCalibreSource) : undefined,
    subResolutionCandidate: raw?.subResolutionCandidate !== undefined ? Boolean(raw.subResolutionCandidate) : undefined,
    rMajorMm,
    rMinorMm,
    rollRad,
    primitiveType,
    vesselKind,
  };
}

function normalizeCurveRecords(raw: any, fallbackRegion?: BodyRegionId): NeurovascularCurveRecord[] {
  if (!raw || typeof raw !== 'object') return [];
  const region = (raw.region ?? raw.pod ?? fallbackRegion) as BodyRegionId | undefined;
  if (!region || !(region in REGION_POD_SPECS)) return [];

  const id = String(raw.id ?? raw.structureId ?? raw.name ?? '');
  if (!id) return [];
  const name = String(raw.name ?? id);
  const category = String(raw.category ?? raw.keyword_group ?? 'nerve');
  const coordSpace: 'pod_local_m' | 'whole_body_m' =
    raw.coordinateSpace === 'whole_body_m' ? 'whole_body_m' : 'pod_local_m';

  const out: NeurovascularCurveRecord[] = [];

  if (Array.isArray(raw.pointsM) && raw.pointsM.length >= 2) {
    const pointsM: Vec3Tuple[] = raw.pointsM.map((p: any) => [Number(p[0]) || 0, Number(p[1]) || 0, Number(p[2]) || 0]);
    let radiiMm: number[];
    if (Array.isArray(raw.radiiMm) && raw.radiiMm.length === pointsM.length) {
      radiiMm = raw.radiiMm.map((r: any) => Math.max(0.02, Number(r) || 0.25));
    } else if (Array.isArray(raw.radiiM) && raw.radiiM.length === pointsM.length) {
      radiiMm = raw.radiiM.map((r: any) => Math.max(0.02, (Number(r) || 0.00025) * 1000));
    } else {
      const defR = Math.max(0.02, Number(raw.radiusMm ?? raw.raw_r_min_mm ?? 0.25));
      radiiMm = new Array(pointsM.length).fill(defR);
    }
    const rec = makeCurveRecordFromPoints(id, region, name, category, coordSpace, pointsM, radiiMm, raw);
    if (rec) out.push(rec);
    return out;
  }

  if (Array.isArray(raw.points) && raw.points.length >= 2) {
    const pointsM: Vec3Tuple[] = [];
    const radiiMm: number[] = [];
    for (const pt of raw.points) {
      if (Array.isArray(pt.posM)) {
        pointsM.push([Number(pt.posM[0]) || 0, Number(pt.posM[1]) || 0, Number(pt.posM[2]) || 0]);
      } else if (Array.isArray(pt.co_mm)) {
        const bM: Vec3Tuple = [Number(pt.co_mm[0]) * 0.001, Number(pt.co_mm[1]) * 0.001, Number(pt.co_mm[2]) * 0.001];
        pointsM.push(blenderToThree(bM, REGION_POD_SPECS[region].originBlender));
      } else if (Array.isArray(pt.pos)) {
        pointsM.push([Number(pt.pos[0]) || 0, Number(pt.pos[1]) || 0, Number(pt.pos[2]) || 0]);
      }
      const rVal = pt.radiusMm ?? pt.rMm ?? pt.raw_r_mm ?? (pt.radiusM !== undefined ? Number(pt.radiusM) * 1000 : 0.25);
      radiiMm.push(Math.max(0.02, Number(rVal) || 0.25));
    }
    const rec = makeCurveRecordFromPoints(id, region, name, category, coordSpace, pointsM, radiiMm, raw);
    if (rec) out.push(rec);
    return out;
  }

  if (Array.isArray(raw.splines) && raw.splines.length > 0) {
    for (let sIdx = 0; sIdx < raw.splines.length; sIdx++) {
      const sp = raw.splines[sIdx];
      if (!sp || typeof sp !== 'object') continue;
      const spIdx = Number.isFinite(sp.splineIndex) ? Number(sp.splineIndex) : sIdx;
      const pointsM: Vec3Tuple[] = [];
      let radiiMm: number[] = [];

      if (Array.isArray(sp.pointsLocalM) && sp.pointsLocalM.length >= 2) {
        for (const pt of sp.pointsLocalM) {
          pointsM.push([Number(pt[0]) || 0, Number(pt[1]) || 0, Number(pt[2]) || 0]);
        }
        if (Array.isArray(sp.radiiMm) && sp.radiiMm.length === pointsM.length) {
          radiiMm = sp.radiiMm.map((r: any) => Math.max(0.02, Number(r) || 0.25));
        } else {
          const defR = Math.max(0.02, Number(raw.minRadiusMm ?? raw.raw_r_min_mm ?? 0.25));
          radiiMm = new Array(pointsM.length).fill(defR);
        }
      } else if (Array.isArray(sp.points) && sp.points.length >= 2) {
        for (const pt of sp.points) {
          if (Array.isArray(pt.co_mm)) {
            const bM: Vec3Tuple = [Number(pt.co_mm[0]) * 0.001, Number(pt.co_mm[1]) * 0.001, Number(pt.co_mm[2]) * 0.001];
            pointsM.push(blenderToThree(bM, REGION_POD_SPECS[region].originBlender));
            radiiMm.push(Math.max(0.02, Number(pt.raw_r_mm ?? raw.raw_r_min_mm ?? 0.25)));
          }
        }
      }
      const splineRaw = {
        ...raw,
        rMajorMm: Array.isArray(sp.rMajorMm) ? sp.rMajorMm : raw.rMajorMm,
        rMinorMm: Array.isArray(sp.rMinorMm) ? sp.rMinorMm : raw.rMinorMm,
        rollRad: Array.isArray(sp.rollRad) ? sp.rollRad : raw.rollRad,
        sNorm: Array.isArray(sp.sNorm) ? sp.sNorm : undefined,
      };
      const rec = makeCurveRecordFromPoints(id, region, name, category, 'pod_local_m', pointsM, radiiMm, splineRaw, spIdx);
      if (rec) out.push(rec);
    }
  }

  return out;
}

export function parseNeurovascularCurvesPayload(
  raw: unknown,
  sourceUrl?: string,
): NeurovascularCurvesDataset {
  if (!raw || typeof raw !== 'object') {
    return EMPTY_NEUROVASCULAR_CURVES;
  }
  const obj = raw as Record<string, any>;
  const curvesByRegion: Partial<Record<BodyRegionId, NeurovascularCurveRecord[]>> = {};
  const allCurves: NeurovascularCurveRecord[] = [];

  const addRecord = (rec: NeurovascularCurveRecord | null) => {
    if (!rec) return;
    allCurves.push(rec);
    const arr = curvesByRegion[rec.region] ?? [];
    arr.push(rec);
    curvesByRegion[rec.region] = arr;
  };
  const addRecords = (recs: NeurovascularCurveRecord[]) => {
    for (const rec of recs) addRecord(rec);
  };

  if (obj.pods && typeof obj.pods === 'object') {
    for (const [podId, podData] of Object.entries(obj.pods)) {
      const structs = (podData as any)?.structures;
      if (!Array.isArray(structs)) continue;
      for (const item of structs) {
        addRecords(normalizeCurveRecords(item, podId as BodyRegionId));
      }
    }
  } else if (Array.isArray(obj.curves)) {
    for (const item of obj.curves) {
      addRecords(normalizeCurveRecords(item));
    }
  } else if (obj.curvesByRegion && typeof obj.curvesByRegion === 'object') {
    for (const [reg, list] of Object.entries(obj.curvesByRegion)) {
      if (!Array.isArray(list)) continue;
      for (const item of list) {
        addRecords(normalizeCurveRecords(item, reg as BodyRegionId));
      }
    }
  } else if (obj.regions && typeof obj.regions === 'object') {
    for (const [reg, list] of Object.entries(obj.regions)) {
      if (!Array.isArray(list)) continue;
      for (const item of list) {
        addRecords(normalizeCurveRecords(item, reg as BodyRegionId));
      }
    }
  } else if (obj.curves && typeof obj.curves === 'object') {
    for (const item of Object.values(obj.curves)) {
      const matches = Array.isArray((item as any)?.catalog_matches) ? (item as any).catalog_matches : [];
      if (matches.length > 0) {
        for (const m of matches) {
          addRecords(normalizeCurveRecords({ ...(item as any), id: m.id, category: m.category, region: m.pod }, m.pod));
        }
      } else {
        addRecords(normalizeCurveRecords(item));
      }
    }
  }

  return {
    schemaVersion: String(obj.schemaVersion ?? obj.version ?? '5.0.0'),
    units: obj.units === 'mm' ? 'mm' : 'm',
    bilateralNative: Boolean(obj.bilateralNative ?? false),
    curvesByRegion,
    allCurves,
    sourceUrl,
  };
}

export function getCachedNeurovascularCurves(): NeurovascularCurvesDataset {
  return cachedDataset;
}

export function setCachedNeurovascularCurves(dataset: NeurovascularCurvesDataset): void {
  cachedDataset = dataset;
}

export function clearNeurovascularCurvesCache(): void {
  cachedDataset = EMPTY_NEUROVASCULAR_CURVES;
}

/**
 * Load `public/models/neurovascular_curves_v5.json` asynchronously, honoring `?modelsBase=`
 * or an explicit `modelsBase` override. Gracefully degrades to EMPTY_NEUROVASCULAR_CURVES on HTTP 404
 * (for example when `?modelsBase=/baseline_v4_models` is active).
 */
export async function loadNeurovascularCurves(
  modelsBase?: string | null,
  fetcher: typeof fetch = fetch,
): Promise<NeurovascularCurvesDataset> {
  if (!modelsBase && !getModelsBaseOverride()) {
    const gzB64 = (globalThis as { __SB_BUNDLE?: { neurovascularCurvesGzB64?: string } }).__SB_BUNDLE?.neurovascularCurvesGzB64;
    if (typeof gzB64 === 'string' && gzB64.length > 0 && typeof DecompressionStream !== 'undefined') {
      try {
        const bin = atob(gzB64);
        const buf = new Uint8Array(bin.length);
        for (let i = 0; i < bin.length; i++) buf[i] = bin.charCodeAt(i);
        const stream = new Blob([buf]).stream().pipeThrough(new DecompressionStream('gzip'));
        const text = await new Response(stream).text();
        const json = JSON.parse(text);
        cachedDataset = parseNeurovascularCurvesPayload(json, 'bundle://neurovascular_curves_v5.json');
        return cachedDataset;
      } catch {
        // Fall through to network fetch if bundle decode fails
      }
    }
  }
  const url = resolveModelsUrl('models/neurovascular_curves_v5.json', modelsBase);
  try {
    const resp = await fetcher(url);
    if (!resp.ok) {
      cachedDataset = EMPTY_NEUROVASCULAR_CURVES;
      return cachedDataset;
    }
    const json = await resp.json();
    cachedDataset = parseNeurovascularCurvesPayload(json, url);
    return cachedDataset;
  } catch {
    cachedDataset = EMPTY_NEUROVASCULAR_CURVES;
    return cachedDataset;
  }
}

/**
 * Smooth Catmull-Rom spline & linear calibre interpolation along normalized arc-length `sNorm` in [0, 1].
 */
export function evalLocalCurveCalibre(
  curve: Pick<NeurovascularCurveRecord, 'pointsM' | 'radiiMm'> & { sNorm?: readonly number[] },
  sNormInput: number,
): LocalCurveCalibreSample {
  const pts = curve.pointsM;
  const radii = curve.radiiMm;
  const n = pts.length;
  if (n === 0) {
    return { sNorm: 0, positionM: [0, 0, 0], tangent: [0, 1, 0], radiusMm: 0, diameterMm: 0 };
  }
  if (n === 1) {
    const r = Math.max(0.02, radii[0] ?? 0.25);
    return { sNorm: 0, positionM: [...pts[0]], tangent: [0, 1, 0], radiusMm: r, diameterMm: 2 * r };
  }

  const sNormArr =
    curve.sNorm && curve.sNorm.length === n ? curve.sNorm : computeArcLengthParams(pts).sNorm;
  const s = clamp(sNormInput, 0, 1);

  let seg = 0;
  for (let i = 0; i < n - 1; i++) {
    if (s <= sNormArr[i + 1] || i === n - 2) {
      seg = i;
      break;
    }
  }

  const s0 = sNormArr[seg];
  const s1 = sNormArr[seg + 1];
  const u = s1 - s0 > 1e-9 ? clamp((s - s0) / (s1 - s0), 0, 1) : 0;

  const p0 = pts[Math.max(0, seg - 1)];
  const p1 = pts[seg];
  const p2 = pts[seg + 1];
  const p3 = pts[Math.min(n - 1, seg + 2)];

  let pos: Vec3Tuple;
  let tan: Vec3Tuple;
  if (n === 2) {
    pos = [
      p1[0] + (p2[0] - p1[0]) * u,
      p1[1] + (p2[1] - p1[1]) * u,
      p1[2] + (p2[2] - p1[2]) * u,
    ];
    tan = normalize3(sub3(p2, p1));
  } else {
    const u2 = u * u;
    const u3 = u2 * u;
    const catmull = (a: number, b: number, c: number, d: number) =>
      0.5 * (
        2 * b
        + (-a + c) * u
        + (2 * a - 5 * b + 4 * c - d) * u2
        + (-a + 3 * b - 3 * c + d) * u3
      );
    const dCatmull = (a: number, b: number, c: number, d: number) =>
      0.5 * (
        (-a + c)
        + 2 * (2 * a - 5 * b + 4 * c - d) * u
        + 3 * (-a + 3 * b - 3 * c + d) * u2
      );
    pos = [
      catmull(p0[0], p1[0], p2[0], p3[0]),
      catmull(p0[1], p1[1], p2[1], p3[1]),
      catmull(p0[2], p1[2], p2[2], p3[2]),
    ];
    tan = normalize3(
      [
        dCatmull(p0[0], p1[0], p2[0], p3[0]),
        dCatmull(p0[1], p1[1], p2[1], p3[1]),
        dCatmull(p0[2], p1[2], p2[2], p3[2]),
      ],
      sub3(p2, p1),
    );
  }

  const rA = Math.max(0.02, radii[seg] ?? 0.25);
  const rB = Math.max(0.02, radii[seg + 1] ?? rA);
  const radiusMm = rA + (rB - rA) * u;
  return {
    sNorm: s,
    positionM: pos,
    tangent: tan,
    radiusMm,
    diameterMm: 2 * radiusMm,
  };
}

/**
 * Compute diffraction-limited transverse and axial ultrasound resolution thresholds in mm:
 *   - lambdaMm = c / f
 *   - lateralResMm ~ fNumber * lambdaMm
 *   - axialResMm ~ 0.5 * c / bandwidth (~0.30-0.45 mm at typical clinical frequencies)
 */
export function computeAcousticResolutionThresholds(
  freqMHz: number,
  opts: {
    fNumber?: number;
    bandwidthFrac?: number;
    pulseCycles?: number;
    speedOfSoundM_s?: number;
  } = {},
): AcousticResolutionThresholds {
  const f = Math.max(0.5, freqMHz);
  const c = opts.speedOfSoundM_s ?? 1540;
  const fNumber = opts.fNumber ?? (f <= 6 ? 1.95 : f >= 12 ? 2.90 : 3.25);
  const bandwidthFrac = opts.bandwidthFrac ?? (f <= 6 ? 0.62 : f >= 12 ? 0.70 : 0.66);
  const pulseCycles = opts.pulseCycles ?? 2.0;

  const wavelengthMm = (c / (f * 1e6)) * 1000;
  const lateralResMm = fNumber * wavelengthMm;
  const bandwidthHz = Math.max(0.2, bandwidthFrac) * f * 1e6;
  const axialResMm = Math.max(
    (0.5 * c * 1000) / bandwidthHz,
    0.5 * pulseCycles * wavelengthMm * 0.5,
  );
  const thresholdMm = Math.max(lateralResMm, axialResMm);

  return {
    freqMHz: f,
    wavelengthMm,
    lateralResMm,
    axialResMm,
    thresholdMm,
  };
}

export function isAcousticallyResolved(
  diameterMm: number,
  freqMHz: number,
  opts: {
    fNumber?: number;
    bandwidthFrac?: number;
    pulseCycles?: number;
    speedOfSoundM_s?: number;
  } = {},
): AcousticResolutionResult {
  const thresholds = computeAcousticResolutionThresholds(freqMHz, opts);
  const d = Math.max(0, Number.isFinite(diameterMm) ? diameterMm : 0);
  const resolvedOnBMode = d >= thresholds.thresholdMm;
  return {
    ...thresholds,
    diameterMm: d,
    resolvedOnBMode,
    subResolutionAnatomical: !resolvedOnBMode,
  };
}

function toQueryPointM(
  pt: Vec3Tuple,
  regionId: BodyRegionId,
  coordinateSpace: 'pod_local_m' | 'whole_body_m',
  side: BodyLaterality,
  frameInPodLocal: boolean,
  bilateralNative = false,
): Vec3Tuple {
  const sign = bilateralNative ? 1 : (side === 'left' ? -1 : 1);
  if (frameInPodLocal) {
    if (coordinateSpace === 'pod_local_m') {
      return [sign * pt[0], pt[1], pt[2]];
    }
    const [, oy, oz] = REGION_POD_SPECS[regionId].podWorldOffset;
    const ox = REGION_POD_SPECS[regionId].podWorldOffset[0];
    return [sign * (pt[0] - ox), pt[1] - oy, pt[2] - oz];
  }
  if (coordinateSpace === 'pod_local_m') {
    const [ox, oy, oz] = REGION_POD_SPECS[regionId].podWorldOffset;
    return [sign * (pt[0] + ox), pt[1] + oy, pt[2] + oz];
  }
  return [sign * pt[0], pt[1], pt[2]];
}

/**
 * Fast probe-vicinity query intersecting local high-resolution neurovascular splines
 * against the active ultrasound scan plane. Returns each intersecting branch classified
 * as `resolvedOnBMode` vs `subResolutionAnatomical` alongside its true anatomical `radiiMm`.
 */
export function querySubResolutionBranches(
  regionId: BodyRegionId,
  probeFrame: SubResolutionQueryFrame,
  maxLateralM: number,
  maxDepthM: number,
  freqMHz: number,
  opts: {
    side?: BodyLaterality;
    frameInPodLocal?: boolean;
    elevToleranceM?: number;
    fNumber?: number;
    bandwidthFrac?: number;
    dataset?: NeurovascularCurvesDataset;
  } = {},
): SubResolutionBranchHit[] {
  const dataset = opts.dataset ?? cachedDataset;
  const curves = dataset.curvesByRegion[regionId] ?? [];
  if (curves.length === 0) return [];

  const origin = toVec3Tuple(probeFrame.origin);
  const latRaw = toVec3Tuple(probeFrame.lat);
  const depth = normalize3(toVec3Tuple(probeFrame.depth), [0, 0, -1]);
  const latProj: Vec3Tuple = [
    latRaw[0] - dot3(latRaw, depth) * depth[0],
    latRaw[1] - dot3(latRaw, depth) * depth[1],
    latRaw[2] - dot3(latRaw, depth) * depth[2],
  ];
  const lat = normalize3(latProj, [1, 0, 0]);
  const elev = probeFrame.elev
    ? normalize3(toVec3Tuple(probeFrame.elev), cross3(lat, depth))
    : normalize3(cross3(lat, depth), [0, 1, 0]);

  const side: BodyLaterality = opts.side ?? 'right';
  const frameInPodLocal = opts.frameInPodLocal ?? false;
  const bilateralNative = Boolean(dataset.bilateralNative);
  const thresholds = computeAcousticResolutionThresholds(freqMHz, {
    fNumber: opts.fNumber,
    bandwidthFrac: opts.bandwidthFrac,
  });
  const elevSlabM = opts.elevToleranceM ?? Math.max(0.0014, thresholds.lateralResMm * 0.001 + 0.00075);
  const hits: SubResolutionBranchHit[] = [];

  for (const curve of curves) {
    if (curve.pointsM.length < 2) continue;
    let maxCurveRadiusMm = 0;
    for (let ri = 0; ri < curve.radiiMm.length; ri++) {
      if (curve.radiiMm[ri] > maxCurveRadiusMm) maxCurveRadiusMm = curve.radiiMm[ri];
    }
    const maxCurveRadiusM = maxCurveRadiusMm * 0.001;

    // Fast world-space AABB slab reject before mapping pointsM
    if (
      curve.minM && curve.maxM &&
      Number.isFinite(curve.minM[0]) && Number.isFinite(curve.minM[1]) && Number.isFinite(curve.minM[2]) &&
      Number.isFinite(curve.maxM[0]) && Number.isFinite(curve.maxM[1]) && Number.isFinite(curve.maxM[2])
    ) {
      const wMin = toQueryPointM(curve.minM, regionId, curve.coordinateSpace, side, frameInPodLocal, bilateralNative);
      const wMax = toQueryPointM(curve.maxM, regionId, curve.coordinateSpace, side, frameInPodLocal, bilateralNative);
      const x0 = Math.min(wMin[0], wMax[0]), x1 = Math.max(wMin[0], wMax[0]);
      const y0 = Math.min(wMin[1], wMax[1]), y1 = Math.max(wMin[1], wMax[1]);
      const z0 = Math.min(wMin[2], wMax[2]), z1 = Math.max(wMin[2], wMax[2]);
      const cx = 0.5 * (x0 + x1) - origin[0];
      const cy = 0.5 * (y0 + y1) - origin[1];
      const cz = 0.5 * (z0 + z1) - origin[2];
      const hx = 0.5 * (x1 - x0);
      const hy = 0.5 * (y1 - y0);
      const hz = 0.5 * (z1 - z0);
      const eC = cx * elev[0] + cy * elev[1] + cz * elev[2];
      const eR = Math.abs(elev[0]) * hx + Math.abs(elev[1]) * hy + Math.abs(elev[2]) * hz + maxCurveRadiusM;
      if (eC - eR > elevSlabM || eC + eR < -elevSlabM) continue;
      const uC = cx * lat[0] + cy * lat[1] + cz * lat[2];
      const uR = Math.abs(lat[0]) * hx + Math.abs(lat[1]) * hy + Math.abs(lat[2]) * hz + maxCurveRadiusM;
      if (uC + uR < -maxLateralM || uC - uR > maxLateralM) continue;
      const vC = cx * depth[0] + cy * depth[1] + cz * depth[2];
      const vR = Math.abs(depth[0]) * hx + Math.abs(depth[1]) * hy + Math.abs(depth[2]) * hz + maxCurveRadiusM;
      if (vC + vR < 0 || vC - vR > maxDepthM) continue;
    }

    const worldPts = curve.pointsM.map((pt) =>
      toQueryPointM(pt, regionId, curve.coordinateSpace, side, frameInPodLocal, bilateralNative),
    );
    const n = worldPts.length;

    // Tight per-vertex elevation reject
    let minE = Infinity;
    let maxE = -Infinity;
    const eVals = new Array<number>(n);
    for (let i = 0; i < n; i++) {
      const e = dot3(sub3(worldPts[i], origin), elev);
      eVals[i] = e;
      if (e < minE) minE = e;
      if (e > maxE) maxE = e;
    }
    if (minE > elevSlabM + maxCurveRadiusM || maxE < -(elevSlabM + maxCurveRadiusM)) {
      continue;
    }

    let bestHit: {
      sNorm: number;
      u: number;
      v: number;
      e: number;
      worldPosM: Vec3Tuple;
      absE: number;
      centerDist: number;
    } | null = null;

    const midDepthM = maxDepthM * 0.5;
    for (let i = 0; i < n - 1; i++) {
      const e0 = eVals[i];
      const e1 = eVals[i + 1];
      const crossesZero = (e0 <= 0 && e1 >= 0) || (e0 >= 0 && e1 <= 0);
      const de = e0 - e1;
      const tList: number[] = [];
      if (crossesZero && Math.abs(de) > 1e-6) {
        tList.push(clamp(e0 / de, 0, 1));
      } else if (Math.abs(e0) <= elevSlabM + maxCurveRadiusM && Math.abs(e1) <= elevSlabM + maxCurveRadiusM && Math.abs(de) <= 1e-5) {
        tList.push(0, 0.25, 0.5, 0.75, 1.0);
      } else {
        tList.push(Math.abs(e0) <= Math.abs(e1) ? 0 : 1);
      }

      for (const tCand of tList) {
        const sLocal = curve.sNorm[i] + (curve.sNorm[i + 1] - curve.sNorm[i]) * tCand;
        const sampleLocal = evalLocalCurveCalibre(curve, sLocal);
        const pCand = toQueryPointM(sampleLocal.positionM, regionId, curve.coordinateSpace, side, frameInPodLocal, bilateralNative);
        const rel = sub3(pCand, origin);
        const u = dot3(rel, lat);
        const v = dot3(rel, depth);
        const e = dot3(rel, elev);
        const rM = sampleLocal.radiusMm * 0.001;
        const absE = Math.max(0, Math.abs(e) - rM);

        if (absE > elevSlabM) continue;
        if (Math.abs(u) > maxLateralM + rM) continue;
        if (v < -rM || v > maxDepthM + rM) continue;

        const centerDist = Math.hypot(u, v - midDepthM);
        if (
          !bestHit ||
          absE < bestHit.absE - 1e-6 ||
          (Math.abs(absE - bestHit.absE) <= 1e-6 && centerDist < bestHit.centerDist)
        ) {
          bestHit = { sNorm: sLocal, u, v, e, worldPosM: pCand, absE, centerDist };
        }
      }
    }

    if (!bestHit) continue;
    const calibre = evalLocalCurveCalibre(curve, bestHit.sNorm);
    const resolution = isAcousticallyResolved(calibre.diameterMm, freqMHz, {
      fNumber: opts.fNumber,
      bandwidthFrac: opts.bandwidthFrac,
    });

    hits.push({
      id: curve.id,
      name: curve.name,
      category: curve.category,
      region: curve.region,
      sNorm: bestHit.sNorm,
      radiusMm: calibre.radiusMm,
      radiiMm: [calibre.radiusMm],
      diameterMm: calibre.diameterMm,
      worldPosM: bestHit.worldPosM,
      planeUvM: [bestHit.u, bestHit.v],
      elevOffsetM: bestHit.e,
      distanceToPlaneMm: Math.abs(bestHit.e) * 1000,
      resolvedOnBMode: resolution.resolvedOnBMode,
      subResolutionAnatomical: resolution.subResolutionAnatomical,
      thresholdMm: resolution.thresholdMm,
      lateralResMm: resolution.lateralResMm,
      axialResMm: resolution.axialResMm,
    });
  }

  hits.sort((a, b) => a.distanceToPlaneMm - b.distanceToPlaneMm || b.diameterMm - a.diameterMm);
  return hits;
}

/* ------------------------------------------- ARCH-3D GPU ANALYTIC_TUBE_FIELD */

export const TUBE_MAX_SEGMENTS = 512;
export const TUBE_TILE_GRID = 16;
export const TUBE_TILE_TEXELS_X = 2; // 2 RGBA32F texels per tile -> 32x16 total
export const TUBE_TILE_CAPACITY = 16; // 16 packed seg indices per tile (2 texels x 4 channels x 2 slots/float)

export interface TubeDeformState {
  enabled: boolean;
  origin: Vec3Like;
  dir: Vec3Like;
  indentM: number;
  radiusM: number;
}

export interface TubePackPlaneFrame {
  origin: Vec3Like;
  lat: Vec3Like;
  depth: Vec3Like;
  elev?: Vec3Like;
  uMin: number;
  uMax: number;
  vMin: number;
  vMax: number;
}

export interface PackedTubeFieldResult {
  segCount: number;
  /** `512 x 4` RGBA32F layout (8192 floats): row0=(p0.xyz, rMaj0M), row1=(p1.xyz, rMaj1M), row2=(refN.xyz, rMinRatio0), row3=(encId, rMinRatio1, vesselKindCode, priorityRank). */
  segData: Float32Array;
  /** `32 x 16` RGBA32F spatial tile index over `uLM` (2048 floats), 2 texels per tile x 4 channels x 2 packed `segIdx+1` slots per float (16 per tile). */
  tileData: Float32Array;
  activeStructureIds: Set<string>;
  /** Number of active rows in `tubeSegTex` (`4` when `segCount > 0` in the `512x4` layout, else `0`). */
  activeSegRows?: number;
  /** Number of active rows (`0..16`) from row 0 covering non-empty tiles in `tubeTileTex`. */
  activeTileRows?: number;
}

export interface PackTubeFieldOptions {
  elevSlabM?: number;
  side?: BodyLaterality;
  bilateralNative?: boolean;
  includeAllCurves?: boolean;
  priorityById?: ReadonlyMap<string, number>;
  excludedSids?: ReadonlySet<string>;
  deform?: TubeDeformState;
  respExcursionM?: number;
  respWeightById?: ReadonlyMap<string, number>;
  variantOffsetFn?: (structureId: string, region: BodyRegionId, ptLocalM: Vec3Tuple) => Vec3Tuple;
}

/** Losslessly pack two segment indices (`segIdx+1` in `0..512`, `0`=empty) into one exact IEEE-754 float32 (10-bit each, max 1,048,575 < 2^24). */
export function encodeTubeTilePair(slotA: number, slotB: number): number {
  const a = Math.max(0, Math.min(1023, Math.floor(slotA)));
  const b = Math.max(0, Math.min(1023, Math.floor(slotB)));
  return a + b * 1024;
}

export function decodeTubeTilePair(packed: number): [number, number] {
  const n = Math.max(0, Math.round(packed));
  const a = n & 1023;
  const b = n >> 10;
  return [a, b];
}

function applyTubeDeformCpu(
  wp: Vec3Tuple,
  respMask: number,
  respExcursionM: number,
  deform?: TubeDeformState,
): Vec3Tuple {
  let x = wp[0];
  let y = wp[1];
  let z = wp[2];
  if (Math.abs(respExcursionM) > 1e-6 && respMask > 0) {
    const respShiftY = (respExcursionM < 0 ? respExcursionM : -respExcursionM) * respMask;
    y += respShiftY;
  }
  if (!deform || !deform.enabled || deform.indentM <= 1e-6) {
    return [x, y, z];
  }
  const orig = toVec3Tuple(deform.origin);
  const dAxis = normalize3(toVec3Tuple(deform.dir), [0, 0, -1]);
  const rx = x - orig[0];
  const ry = y - orig[1];
  const rz = z - orig[2];
  const sAlong = rx * dAxis[0] + ry * dAxis[1] + rz * dAxis[2];
  const px = rx - sAlong * dAxis[0];
  const py = ry - sAlong * dAxis[1];
  const pz = rz - sAlong * dAxis[2];
  const rP = Math.max(deform.radiusM, 0.015);
  const lD = Math.max(rP * 1.4, 7.2 * deform.indentM);
  const q2 = (px * px + py * py + pz * pz) / (rP * rP) + (sAlong * sAlong) / (lD * lD);
  if (q2 >= 1) return [x, y, z];
  const q = Math.sqrt(q2);
  const omq = 1 - q;
  const w = omq * omq * omq * omq * (4 * q + 1) * Math.exp(-0.5 * q2);
  const perpScale = (0.16 * deform.indentM) / rP;
  x += w * (deform.indentM * dAxis[0] + perpScale * px);
  y += w * (deform.indentM * dAxis[1] + perpScale * py);
  z += w * (deform.indentM * dAxis[2] + perpScale * pz);
  return [x, y, z];
}

function buildOrthogonalRefNormal(tangent: Vec3Tuple, rollRad = 0): Vec3Tuple {
  const refSeed: Vec3Tuple = Math.abs(tangent[1]) < 0.85 ? [0, 1, 0] : [1, 0, 0];
  let n1 = normalize3(cross3(tangent, refSeed), [1, 0, 0]);
  if (Math.abs(rollRad) > 1e-6) {
    const n2 = normalize3(cross3(tangent, n1), [0, 0, 1]);
    const c = Math.cos(rollRad);
    const s = Math.sin(rollRad);
    n1 = normalize3([
      n1[0] * c + n2[0] * s,
      n1[1] * c + n2[1] * s,
      n1[2] * c + n2[2] * s,
    ], n1);
  }
  return n1;
}

function resolveTubeVesselKindCode(curve: NeurovascularCurveRecord): number {
  if (curve.vesselKind === 'artery') return 1;
  if (curve.vesselKind === 'vein') return 2;
  if (curve.vesselKind === 'none') return 0;
  if (curve.category === 'artery') return 1;
  if (curve.category === 'vein') return 2;
  return 0;
}

/**
 * Evaluate exact elliptical capsule SDF for a packed segment at world point `p`.
 * Returns normalized elliptical radius `q` (`<= 1.0` inside), signed distance `distM` (negative inside),
 * local parameter `t` in `[0,1]`, and unit segment `tangent`.
 */
export function evalEllipticalTubeSdf(
  p: readonly [number, number, number],
  p0: readonly [number, number, number],
  rMaj0M: number,
  p1: readonly [number, number, number],
  rMaj1M: number,
  refNormal: readonly [number, number, number],
  rMinRatio0: number,
  rMinRatio1: number,
  opts: { vesselKindCode?: number; arteryPulse?: number; veinCompress?: number; deformOn?: boolean } = {},
): { q: number; distM: number; t: number; tangent: Vec3Tuple; inside: boolean } {
  const ab: Vec3Tuple = [p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2]];
  const ab2 = Math.max(dot3(ab, ab), 1e-10);
  const t = clamp(dot3(sub3(p, p0), ab) / ab2, 0, 1);
  const closest: Vec3Tuple = [p0[0] + ab[0] * t, p0[1] + ab[1] * t, p0[2] + ab[2] * t];
  const dVec = sub3(p, closest);
  const tan = normalize3(ab, [0, 1, 0]);
  const rDot = dot3(refNormal, tan);
  const n1Raw: Vec3Tuple = [
    refNormal[0] - rDot * tan[0],
    refNormal[1] - rDot * tan[1],
    refNormal[2] - rDot * tan[2],
  ];
  const n1 = normalize3(n1Raw, buildOrthogonalRefNormal(tan));
  const n2 = normalize3(cross3(tan, n1), [0, 0, 1]);

  let rMaj = Math.max(2e-5, rMaj0M + (rMaj1M - rMaj0M) * t);
  let rMin = Math.max(2e-5, rMaj * clamp(rMinRatio0 + (rMinRatio1 - rMinRatio0) * t, 0.1, 1.0));
  const vk = opts.vesselKindCode ?? 0;
  if (vk === 1 && opts.arteryPulse) {
    const s = Math.max(0.7, 1 + opts.arteryPulse);
    rMaj *= s;
    rMin *= s;
  } else if (opts.deformOn && vk === 2 && opts.veinCompress) {
    rMin *= Math.max(0.10, 1 - clamp(opts.veinCompress, 0, 0.90));
  }

  const lx = dot3(dVec, n1);
  const ly = dot3(dVec, n2);
  const lz = dot3(dVec, tan);
  const q = Math.hypot(lx / rMaj, ly / rMin, lz / rMin);
  return {
    q,
    distM: (q - 1) * Math.min(rMaj, rMin),
    t,
    tangent: tan,
    inside: q <= 1,
  };
}

/**
 * Reusable CPU-to-GPU packer for `ANALYTIC_TUBE_FIELD` spline segments:
 * - Culls segments intersecting the probe's `±8 mm` elevation slab and `uLM` bounds
 * - Transforms `pod_local_m` points to world metres (respecting `excludedSids`)
 * - Packs up to 512 segments into a `512 x 4` RGBA32F buffer (rest-pose endpoints; GPU applies deformation)
 * - Bins deformed segment indices into a `32 x 16` `(u, v)` spatial tile index buffer (16 slots/tile) over `uLM`
 */
export class AnalyticTubeFieldPacker {
  readonly segData = new Float32Array(TUBE_MAX_SEGMENTS * 4 * 4);
  readonly tileData = new Float32Array(TUBE_TILE_GRID * TUBE_TILE_TEXELS_X * TUBE_TILE_GRID * 4);
  private readonly tileLists: number[][] = Array.from(
    { length: TUBE_TILE_GRID * TUBE_TILE_GRID },
    () => [],
  );
  private initialized = false;
  private prevSegCount = 0;
  private prevMaxTileRow = 0;

  pack(
    curves: readonly NeurovascularCurveRecord[],
    frame: TubePackPlaneFrame,
    idByStructureId: ReadonlyMap<string, number>,
    opts: PackTubeFieldOptions = {},
  ): PackedTubeFieldResult {
    const W = TUBE_MAX_SEGMENTS;
    if (!this.initialized) {
      this.segData.fill(0);
      this.tileData.fill(0);
      this.initialized = true;
    } else {
      if (this.prevSegCount > 0) {
        const n = this.prevSegCount * 4;
        this.segData.fill(0, 0, n);
        this.segData.fill(0, W * 4, W * 4 + n);
        this.segData.fill(0, 2 * W * 4, 2 * W * 4 + n);
        this.segData.fill(0, 3 * W * 4, 3 * W * 4 + n);
      }
      if (this.prevMaxTileRow > 0) {
        this.tileData.fill(0, 0, this.prevMaxTileRow * TUBE_TILE_GRID * TUBE_TILE_TEXELS_X * 4);
      }
    }
    const clearTiles = this.prevMaxTileRow * TUBE_TILE_GRID;
    for (let i = 0; i < clearTiles; i++) this.tileLists[i].length = 0;

    const activeStructureIds = new Set<string>();
    const origin = toVec3Tuple(frame.origin);
    const depth = normalize3(toVec3Tuple(frame.depth), [0, 0, -1]);
    const latRaw = toVec3Tuple(frame.lat);
    const lat = normalize3([
      latRaw[0] - dot3(latRaw, depth) * depth[0],
      latRaw[1] - dot3(latRaw, depth) * depth[1],
      latRaw[2] - dot3(latRaw, depth) * depth[2],
    ], [1, 0, 0]);
    const elev = frame.elev
      ? normalize3(toVec3Tuple(frame.elev), cross3(lat, depth))
      : normalize3(cross3(lat, depth), [0, 1, 0]);

    const elevSlabM = opts.elevSlabM ?? 0.008;
    const side = opts.side ?? 'right';
    const bilateralNative = opts.bilateralNative ?? true;
    const respExcursionM = opts.respExcursionM ?? 0;
    const deform = opts.deform;
    const vFn = opts.variantOffsetFn;
    const variantPad = vFn ? 0.008 : 0;
    const uSpan = Math.max(1e-5, frame.uMax - frame.uMin);
    const vSpan = Math.max(1e-5, frame.vMax - frame.vMin);
    let segCount = 0;

    for (const curve of curves) {
      if (!opts.includeAllCurves && curve.primitiveType !== 'analytic_tube') continue;
      if (curve.category === 'pleura') continue;
      if (opts.excludedSids && (opts.excludedSids.has(curve.id) || (curve.masterId && opts.excludedSids.has(curve.masterId)))) {
        continue;
      }
      const runtimeId = idByStructureId.get(curve.id) ?? (curve.masterId ? idByStructureId.get(curve.masterId) : undefined);
      if (!runtimeId || runtimeId <= 0 || runtimeId > 4095) continue;
      if (curve.pointsM.length < 2) continue;

      const respW = opts.respWeightById?.get(curve.id)
        ?? (curve.masterId ? opts.respWeightById?.get(curve.masterId) : undefined)
        ?? 0;
      const respShiftY = (Math.abs(respExcursionM) > 1e-6 && respW > 0)
        ? (respExcursionM < 0 ? respExcursionM : -respExcursionM) * respW
        : 0;

      // Fast world-space AABB cull before allocating worldPts array
      if (
        curve.minM && curve.maxM &&
        Number.isFinite(curve.minM[0]) && Number.isFinite(curve.minM[1]) && Number.isFinite(curve.minM[2]) &&
        Number.isFinite(curve.maxM[0]) && Number.isFinite(curve.maxM[1]) && Number.isFinite(curve.maxM[2])
      ) {
        const radiiSrc = curve.rMajorMm ?? curve.radiiMm;
        let maxRM = 0.00025;
        for (let ri = 0; ri < radiiSrc.length; ri++) {
          const rM = Math.max(2e-5, (radiiSrc[ri] ?? 0.25) * 0.001);
          if (rM > maxRM) maxRM = rM;
        }
        const deformPad = (deform?.enabled && deform.indentM > 1e-6) ? (deform.indentM * 1.16 + 0.002) : 0;
        const pad = maxRM + deformPad + variantPad;
        const wMin = toQueryPointM(curve.minM, curve.region, curve.coordinateSpace, side, false, bilateralNative);
        const wMax = toQueryPointM(curve.maxM, curve.region, curve.coordinateSpace, side, false, bilateralNative);
        const x0 = Math.min(wMin[0], wMax[0]);
        const x1 = Math.max(wMin[0], wMax[0]);
        const y0 = Math.min(wMin[1], wMax[1]) + respShiftY;
        const y1 = Math.max(wMin[1], wMax[1]) + respShiftY;
        const z0 = Math.min(wMin[2], wMax[2]);
        const z1 = Math.max(wMin[2], wMax[2]);
        const cx = 0.5 * (x0 + x1) - origin[0];
        const cy = 0.5 * (y0 + y1) - origin[1];
        const cz = 0.5 * (z0 + z1) - origin[2];
        const hx = 0.5 * (x1 - x0);
        const hy = 0.5 * (y1 - y0);
        const hz = 0.5 * (z1 - z0);
        const eC = cx * elev[0] + cy * elev[1] + cz * elev[2];
        const eR = Math.abs(elev[0]) * hx + Math.abs(elev[1]) * hy + Math.abs(elev[2]) * hz + pad;
        if (eC - eR > elevSlabM || eC + eR < -elevSlabM) continue;
        const uC = cx * lat[0] + cy * lat[1] + cz * lat[2];
        const uR = Math.abs(lat[0]) * hx + Math.abs(lat[1]) * hy + Math.abs(lat[2]) * hz + pad;
        if (uC + uR < frame.uMin || uC - uR > frame.uMax) continue;
        const vC = cx * depth[0] + cy * depth[1] + cz * depth[2];
        const vR = Math.abs(depth[0]) * hx + Math.abs(depth[1]) * hy + Math.abs(depth[2]) * hz + pad;
        if (vC + vR < frame.vMin || vC - vR > frame.vMax) continue;
      }

      const podOff = vFn && curve.coordinateSpace === 'whole_body_m'
        ? REGION_POD_SPECS[curve.region].podWorldOffset
        : null;
      const worldPts = curve.pointsM.map((pt) => {
        let pLocal: Vec3Tuple = pt;
        if (vFn) {
          const qLocal: Vec3Tuple = podOff
            ? [pt[0] - podOff[0], pt[1] - podOff[1], pt[2] - podOff[2]]
            : pt;
          const d = vFn(curve.id, curve.region, qLocal);
          if (d[0] !== 0 || d[1] !== 0 || d[2] !== 0) {
            pLocal = [pt[0] + d[0], pt[1] + d[1], pt[2] + d[2]];
          }
        }
        return toQueryPointM(pLocal, curve.region, curve.coordinateSpace, side, false, bilateralNative);
      });
      const vkCode = resolveTubeVesselKindCode(curve);
      const encId = encodeHalfFloatId(runtimeId);
      const prio = opts.priorityById?.get(curve.id)
        ?? (curve.masterId ? opts.priorityById?.get(curve.masterId) : undefined)
        ?? (curve.category === 'artery' || curve.category === 'vein' ? 7 : 6);

      for (let i = 0; i < worldPts.length - 1; i++) {
        if (segCount >= TUBE_MAX_SEGMENTS) break;
        const p0 = worldPts[i];
        const p1 = worldPts[i + 1];
        const rMaj0Mm = curve.rMajorMm?.[i] ?? curve.radiiMm[i] ?? 0.25;
        const rMaj1Mm = curve.rMajorMm?.[i + 1] ?? curve.radiiMm[i + 1] ?? rMaj0Mm;
        const rMin0Mm = curve.rMinorMm?.[i] ?? rMaj0Mm;
        const rMin1Mm = curve.rMinorMm?.[i + 1] ?? rMaj1Mm;
        const rMaj0M = Math.max(2e-5, rMaj0Mm * 0.001);
        const rMaj1M = Math.max(2e-5, rMaj1Mm * 0.001);
        const rMaxM = Math.max(rMaj0M, rMaj1M);

        // Bin & cull using deformed world endpoints (matching GPU applyTubeDeformW) while storing rest-pose p0/p1.
        const b0 = (deform?.enabled || respW > 0) ? applyTubeDeformCpu(p0, respW, respExcursionM, deform) : p0;
        const b1 = (deform?.enabled || respW > 0) ? applyTubeDeformCpu(p1, respW, respExcursionM, deform) : p1;
        const rel0 = sub3(b0, origin);
        const rel1 = sub3(b1, origin);
        const e0 = dot3(rel0, elev);
        const e1 = dot3(rel1, elev);
        if (Math.min(e0, e1) - rMaxM > elevSlabM || Math.max(e0, e1) + rMaxM < -elevSlabM) continue;

        const u0 = dot3(rel0, lat);
        const u1 = dot3(rel1, lat);
        const v0 = dot3(rel0, depth);
        const v1 = dot3(rel1, depth);
        const uLo = Math.min(u0, u1) - rMaxM;
        const uHi = Math.max(u0, u1) + rMaxM;
        const vLo = Math.min(v0, v1) - rMaxM;
        const vHi = Math.max(v0, v1) + rMaxM;
        if (uHi < frame.uMin || uLo > frame.uMax || vHi < frame.vMin || vLo > frame.vMax) continue;

        const tan = normalize3(sub3(p1, p0), [0, 1, 0]);
        const roll = curve.rollRad ? 0.5 * ((curve.rollRad[i] ?? 0) + (curve.rollRad[i + 1] ?? 0)) : 0;
        const refN = buildOrthogonalRefNormal(tan, roll);
        const ratio0 = clamp(rMin0Mm / Math.max(rMaj0Mm, 1e-4), 0.1, 1.0);
        const ratio1 = clamp(rMin1Mm / Math.max(rMaj1Mm, 1e-4), 0.1, 1.0);

        const s = segCount++;
        const o0 = (0 * W + s) * 4;
        const o1 = (1 * W + s) * 4;
        const o2 = (2 * W + s) * 4;
        const o3 = (3 * W + s) * 4;
        this.segData[o0] = p0[0]; this.segData[o0 + 1] = p0[1]; this.segData[o0 + 2] = p0[2]; this.segData[o0 + 3] = rMaj0M;
        this.segData[o1] = p1[0]; this.segData[o1 + 1] = p1[1]; this.segData[o1 + 2] = p1[2]; this.segData[o1 + 3] = rMaj1M;
        this.segData[o2] = refN[0]; this.segData[o2 + 1] = refN[1]; this.segData[o2 + 2] = refN[2]; this.segData[o2 + 3] = ratio0;
        this.segData[o3] = encId; this.segData[o3 + 1] = ratio1; this.segData[o3 + 2] = vkCode; this.segData[o3 + 3] = prio;
        activeStructureIds.add(curve.id);

        const tx0 = clamp(Math.floor(((uLo - frame.uMin) / uSpan) * TUBE_TILE_GRID), 0, TUBE_TILE_GRID - 1);
        const tx1 = clamp(Math.floor(((uHi - frame.uMin) / uSpan) * TUBE_TILE_GRID), 0, TUBE_TILE_GRID - 1);
        const ty0 = clamp(Math.floor(((vLo - frame.vMin) / vSpan) * TUBE_TILE_GRID), 0, TUBE_TILE_GRID - 1);
        const ty1 = clamp(Math.floor(((vHi - frame.vMin) / vSpan) * TUBE_TILE_GRID), 0, TUBE_TILE_GRID - 1);
        const slotVal = s + 1;
        for (let ty = ty0; ty <= ty1; ty++) {
          for (let tx = tx0; tx <= tx1; tx++) {
            const list = this.tileLists[ty * TUBE_TILE_GRID + tx];
            if (list.length < TUBE_TILE_CAPACITY) list.push(slotVal);
          }
        }
      }
      if (segCount >= TUBE_MAX_SEGMENTS) break;
    }

    let maxTileRow = -1;
    for (let tIdx = 0; tIdx < this.tileLists.length; tIdx++) {
      const list = this.tileLists[tIdx];
      if (list.length === 0) continue;
      const row = Math.floor(tIdx / TUBE_TILE_GRID);
      if (row > maxTileRow) maxTileRow = row;
      const o = tIdx * TUBE_TILE_TEXELS_X * 4;
      this.tileData[o] = encodeTubeTilePair(list[0] ?? 0, list[1] ?? 0);
      this.tileData[o + 1] = encodeTubeTilePair(list[2] ?? 0, list[3] ?? 0);
      this.tileData[o + 2] = encodeTubeTilePair(list[4] ?? 0, list[5] ?? 0);
      this.tileData[o + 3] = encodeTubeTilePair(list[6] ?? 0, list[7] ?? 0);
      if (list.length > 8) {
        this.tileData[o + 4] = encodeTubeTilePair(list[8] ?? 0, list[9] ?? 0);
        this.tileData[o + 5] = encodeTubeTilePair(list[10] ?? 0, list[11] ?? 0);
        this.tileData[o + 6] = encodeTubeTilePair(list[12] ?? 0, list[13] ?? 0);
        this.tileData[o + 7] = encodeTubeTilePair(list[14] ?? 0, list[15] ?? 0);
      }
    }

    this.prevSegCount = segCount;
    this.prevMaxTileRow = maxTileRow >= 0 ? maxTileRow + 1 : 0;

    return {
      segCount,
      segData: this.segData,
      tileData: this.tileData,
      activeStructureIds,
      activeSegRows: segCount > 0 ? 4 : 0,
      activeTileRows: this.prevMaxTileRow,
    };
  }
}
