import type { StructureVisibilityClass } from '../core/contracts';
import type { Vec3Tuple } from '../core/coordinateFrames';
import type { StructureMeta } from '../tissues';

export type ContourRenderMode = 'outline' | 'fill' | 'both';

export interface OverlayClassificationInput {
  width: number;
  height: number;
  structures: ReadonlyArray<Pick<StructureMeta, 'id' | 'name' | 'category' | 'center' | 'min' | 'max'>>;
  /** Central slice 1-based structure IDs (length = width * height, 0 = background). */
  centralIds: ArrayLike<number>;
  /** Optional -dE / +dE elevation slice 1-based IDs (length = width * height). */
  elevMinusIds?: ArrayLike<number>;
  elevPlusIds?: ArrayLike<number>;
  /** Optional combined off-plane elevation 1-based IDs or tSmooth1.w elev_diff channel [0..0.5]. */
  smoothElevDiff?: ArrayLike<number>;
  /** Optional two-way acoustic transmission envelope amplitude [0..1] from tShadow. */
  shadowAmp?: ArrayLike<number>;
  /** Shadow threshold below which tissue is considered acoustically obscured (default 0.085). */
  shadowThreshold?: number;
  /** Minimum central pixels to qualify as central_plane_visible (default 2). */
  minCentralPixels?: number;
  /** Minimum elevation-only pixels to qualify as elevational_partial (default 2). */
  minElevPixels?: number;
  /** Optional plane geometry for anchor & nearby_context computation. */
  planeFrame?: {
    origin: Vec3Tuple;
    lat: Vec3Tuple;
    depth: Vec3Tuple;
    elev: Vec3Tuple;
    uMin: number;
    uMax: number;
    vMin: number;
    vMax: number;
  };
  /** Max elevation offset (metres) for nearby_context structures (default 0.018 m). */
  nearbyElevWindowM?: number;
  /** Optional custom mapping from grid cell (i, j) to plane (u, v) metres. */
  cellToPlaneUv?: (i: number, j: number) => [number, number];
}

export interface ClassifiedSliceStructure {
  index: number; // 1-based
  id: string;
  name: string;
  category: string;
  visibilityClass: StructureVisibilityClass;
  centralPixelCount: number;
  elevOnlyPixelCount: number;
  meanShadowAmp: number;
  shadowedFraction: number;
  anchorUv: [number, number];
  elevDistanceM: number;
}

export interface StructureContour {
  index: number;
  id: string;
  /** Grid pixel pairs [i0, j0, i1, j1, ...] on the 4-connected boundary. */
  boundaryPixels: Uint16Array;
  /** Grid pixel pairs [i0, j0, ...] of all interior pixels (for fill mode). */
  interiorPixels: Uint16Array;
}

export interface OverlayRenderOptions {
  contourOpacity: number;
  contourMode: ContourRenderMode;
  cleanImage: boolean;
  examMode: boolean;
  examRevealed?: boolean;
  revealOnDemand: boolean;
  revealedIds?: Iterable<string>;
  hoveredStructureId?: string | null;
  showElevational?: boolean;
  showObscured?: boolean;
  categoryColors?: Record<string, string>;
}

const DEFAULT_CATEGORY_COLORS: Record<string, string> = {
  nerve: '#ffd84a',
  articular_nerve: '#4ce69e',
  artery: '#ff6a5c',
  vein: '#7aa2ff',
  muscle: '#ffb1a1',
  fascia: '#bfe7ff',
  bone: '#fff2d6',
  ligament: '#f1e6cc',
  capsule: '#f1e6cc',
  labrum: '#d3eef7',
  pleura: '#7ee8ff',
  lung: '#5bc8f5',
  airway: '#b8e2f2',
  gland: '#ffa89e',
  cartilage: '#d9eef7',
  bursa: '#9fd7ee',
  node: '#d7b4d1',
};

function clamp01(v: number): number {
  return Math.min(1, Math.max(0, Number.isFinite(v) ? v : 0));
}

function dot3(a: readonly [number, number, number], b: readonly [number, number, number]): number {
  return a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
}

/**
 * Classify anatomical structures around the ultrasound scan plane into:
 *   - 'central_plane_visible': solidly present in central plane without acoustic obscuration
 *   - 'elevational_partial': primarily grazes the finite elevation slab (-dE/+dE)
 *   - 'acoustically_obscured': shadowed beneath proximal bone/lung or deep tShadow dropout
 *   - 'nearby_context': outside slice slab yet within nearby anatomical 3D context radius
 */
export function classifySliceStructures(input: OverlayClassificationInput): ClassifiedSliceStructure[] {
  const { width, height, structures, centralIds } = input;
  const totalPx = width * height;
  const minCentral = input.minCentralPixels ?? 2;
  const minElev = input.minElevPixels ?? 2;
  const shadowThresh = input.shadowThreshold ?? 0.085;
  const nearbyElevWindow = input.nearbyElevWindowM ?? 0.018;

  const pf = input.planeFrame;
  const uMin = pf?.uMin ?? -0.025;
  const uMax = pf?.uMax ?? 0.025;
  const vMin = pf?.vMin ?? 0;
  const vMax = pf?.vMax ?? 0.05;

  const toUv = input.cellToPlaneUv ?? ((i: number, j: number): [number, number] => [
    uMin + ((i + 0.5) / width) * (uMax - uMin),
    vMin + ((j + 0.5) / height) * (vMax - vMin),
  ]);

  // First pass down each beamline column to identify proximal bone/lung acoustic occluders
  const firstOccluderRow = new Int32Array(width).fill(height + 1);
  const firstOccluderId = new Int32Array(width).fill(0);
  for (let i = 0; i < width; i++) {
    for (let j = 0; j < height; j++) {
      const idx = j * width + i;
      const id = Math.round(centralIds[idx] ?? 0);
      if (id <= 0 || id > structures.length) continue;
      const cat = structures[id - 1].category;
      if (cat === 'bone' || cat === 'lung' || cat === 'airway') {
        firstOccluderRow[i] = j;
        firstOccluderId[i] = id;
        break;
      }
    }
  }

  interface Acc {
    centralCount: number;
    elevOnlyCount: number;
    shadowSum: number;
    shadowCount: number;
    obscuredPxCount: number;
    elevDiffSum: number;
    su: number;
    sv: number;
    elevSu: number;
    elevSv: number;
  }

  const accMap = new Map<number, Acc>();
  const getAcc = (id: number): Acc => {
    let a = accMap.get(id);
    if (!a) {
      a = {
        centralCount: 0,
        elevOnlyCount: 0,
        shadowSum: 0,
        shadowCount: 0,
        obscuredPxCount: 0,
        elevDiffSum: 0,
        su: 0,
        sv: 0,
        elevSu: 0,
        elevSv: 0,
      };
      accMap.set(id, a);
    }
    return a;
  };

  const hasElevSlices = !!(input.elevMinusIds || input.elevPlusIds);

  for (let j = 0; j < height; j++) {
    for (let i = 0; i < width; i++) {
      const k = j * width + i;
      if (k >= totalPx) break;
      const cid = Math.round(centralIds[k] ?? 0);
      const emid = input.elevMinusIds ? Math.round(input.elevMinusIds[k] ?? 0) : 0;
      const epid = input.elevPlusIds ? Math.round(input.elevPlusIds[k] ?? 0) : 0;
      const sampAmp = input.shadowAmp ? input.shadowAmp[k] : undefined;
      const [u, v] = toUv(i, j);

      if (cid > 0 && cid <= structures.length) {
        const a = getAcc(cid);
        a.centralCount++;
        a.su += u;
        a.sv += v;
        if (input.smoothElevDiff) {
          a.elevDiffSum += input.smoothElevDiff[k] ?? 0;
        }
        if (sampAmp !== undefined) {
          a.shadowSum += sampAmp;
          a.shadowCount++;
        }
        const cat = structures[cid - 1].category;
        const isSelfOccluder = firstOccluderId[i] === cid || cat === 'pleura';
        const behindOccluder = !isSelfOccluder && j > firstOccluderRow[i] + 1;
        const lowAmp = sampAmp !== undefined && sampAmp < shadowThresh;
        if (behindOccluder || lowAmp) {
          a.obscuredPxCount++;
        }
      }

      if (hasElevSlices) {
        if (emid > 0 && emid <= structures.length && emid !== cid) {
          const ae = getAcc(emid);
          ae.elevOnlyCount++;
          ae.elevSu += u;
          ae.elevSv += v;
          if (sampAmp !== undefined) {
            ae.shadowSum += sampAmp;
            ae.shadowCount++;
          }
          const cat = structures[emid - 1].category;
          const isSelfOccluder = firstOccluderId[i] === emid || cat === 'pleura';
          if ((!isSelfOccluder && j > firstOccluderRow[i] + 1) || (sampAmp !== undefined && sampAmp < shadowThresh)) {
            ae.obscuredPxCount++;
          }
        }
        if (epid > 0 && epid <= structures.length && epid !== cid && epid !== emid) {
          const ae = getAcc(epid);
          ae.elevOnlyCount++;
          ae.elevSu += u;
          ae.elevSv += v;
          if (sampAmp !== undefined) {
            ae.shadowSum += sampAmp;
            ae.shadowCount++;
          }
          const cat = structures[epid - 1].category;
          const isSelfOccluder = firstOccluderId[i] === epid || cat === 'pleura';
          if ((!isSelfOccluder && j > firstOccluderRow[i] + 1) || (sampAmp !== undefined && sampAmp < shadowThresh)) {
            ae.obscuredPxCount++;
          }
        }
      }
    }
  }

  const out: ClassifiedSliceStructure[] = [];
  const seenIndices = new Set<number>();

  for (const [id, a] of accMap) {
    const meta = structures[id - 1];
    if (!meta || meta.category === 'skin') continue;
    seenIndices.add(id);

    const totalHits = a.centralCount + a.elevOnlyCount;
    const meanShadow = a.shadowCount > 0 ? a.shadowSum / a.shadowCount : 1.0;
    const shadowedFrac = totalHits > 0 ? a.obscuredPxCount / totalHits : 0;
    const meanElevDiff = a.centralCount > 0 && input.smoothElevDiff ? a.elevDiffSum / a.centralCount : 0;

    let elevDistM = 0;
    if (pf && meta.center?.length >= 3) {
      const rel: Vec3Tuple = [
        meta.center[0] - pf.origin[0],
        meta.center[1] - pf.origin[1],
        meta.center[2] - pf.origin[2],
      ];
      elevDistM = Math.abs(dot3(rel, pf.elev));
    }

    const isSurfaceOccluder = meta.category === 'bone' || meta.category === 'lung' || meta.category === 'airway' || meta.category === 'pleura';
    const isShadowed = (
      (!isSurfaceOccluder && (shadowedFrac >= 0.65 || (a.shadowCount > 0 && meanShadow < shadowThresh)))
      || (isSurfaceOccluder && shadowedFrac >= 0.85) // e.g. 1st rib completely behind clavicle shadow
    );

    let visibilityClass: StructureVisibilityClass;
    if (isShadowed && totalHits > 0) {
      visibilityClass = 'acoustically_obscured';
    } else if (
      (a.centralCount === 0 && a.elevOnlyCount >= minElev)
      || (a.centralCount > 0 && a.centralCount < minCentral && a.elevOnlyCount >= minElev)
      || (a.centralCount > 0 && a.elevOnlyCount > a.centralCount * 2.0 && a.centralCount <= Math.max(6, minCentral * 3))
      || (a.centralCount > 0 && meanElevDiff >= 0.34)
    ) {
      visibilityClass = 'elevational_partial';
    } else if (a.centralCount >= minCentral) {
      visibilityClass = 'central_plane_visible';
    } else {
      continue;
    }

    const anchorUv: [number, number] = a.centralCount > 0
      ? [a.su / a.centralCount, a.sv / a.centralCount]
      : [a.elevSu / Math.max(1, a.elevOnlyCount), a.elevSv / Math.max(1, a.elevOnlyCount)];

    out.push({
      index: id,
      id: meta.id,
      name: meta.name,
      category: meta.category,
      visibilityClass,
      centralPixelCount: a.centralCount,
      elevOnlyPixelCount: a.elevOnlyCount,
      meanShadowAmp: meanShadow,
      shadowedFraction: shadowedFrac,
      anchorUv,
      elevDistanceM: elevDistM,
    });
  }

  // Nearby 3D context: structures outside slice & elevation slab but within nearbyElevWindowM and plane span
  if (pf) {
    const padLat = 0.012;
    const padDepth = 0.010;
    for (let idx0 = 0; idx0 < structures.length; idx0++) {
      const id = idx0 + 1;
      if (seenIndices.has(id)) continue;
      const meta = structures[idx0];
      if (!meta || meta.category === 'skin' || !meta.center || meta.center.length < 3) continue;

      const rel: Vec3Tuple = [
        meta.center[0] - pf.origin[0],
        meta.center[1] - pf.origin[1],
        meta.center[2] - pf.origin[2],
      ];
      const u = dot3(rel, pf.lat);
      const v = dot3(rel, pf.depth);
      const eDist = Math.abs(dot3(rel, pf.elev));

      // Account for structure half-size along elevation if bounding box is present
      let halfElev = 0;
      if (meta.min?.length >= 3 && meta.max?.length >= 3) {
        const hx = (meta.max[0] - meta.min[0]) * 0.5;
        const hy = (meta.max[1] - meta.min[1]) * 0.5;
        const hz = (meta.max[2] - meta.min[2]) * 0.5;
        halfElev = Math.abs(pf.elev[0]) * hx + Math.abs(pf.elev[1]) * hy + Math.abs(pf.elev[2]) * hz;
      }

      const clearanceM = Math.max(0, eDist - halfElev);
      if (clearanceM > nearbyElevWindow) continue;
      if (u < uMin - padLat || u > uMax + padLat) continue;
      if (v < vMin - padDepth || v > vMax + padDepth) continue;

      out.push({
        index: id,
        id: meta.id,
        name: meta.name,
        category: meta.category,
        visibilityClass: 'nearby_context',
        centralPixelCount: 0,
        elevOnlyPixelCount: 0,
        meanShadowAmp: 1.0,
        shadowedFraction: 0,
        anchorUv: [
          Math.min(uMax, Math.max(uMin, u)),
          Math.min(vMax, Math.max(vMin, v)),
        ],
        elevDistanceM: clearanceM,
      });
    }
  }

  return out;
}

function isIntegerTypedArray(arr: ArrayLike<number>): boolean {
  return (
    arr instanceof Int8Array ||
    arr instanceof Uint8Array ||
    arr instanceof Uint8ClampedArray ||
    arr instanceof Int16Array ||
    arr instanceof Uint16Array ||
    arr instanceof Int32Array ||
    arr instanceof Uint32Array
  );
}

/** Extract 4-connected boundary pixels and interior pixels for each target structure ID. */
export function extractStructureContours(
  idGrid: ArrayLike<number>,
  width: number,
  height: number,
  structures: ReadonlyArray<Pick<StructureMeta, 'id'>>,
  targetIndices?: Iterable<number>,
): Map<string, StructureContour> {
  const allowed = targetIndices ? new Set(targetIndices) : null;
  const bMap = new Map<number, number[]>();
  const iMap = new Map<number, number[]>();
  const isIntArr = isIntegerTypedArray(idGrid);
  const maxId = structures.length;

  for (let j = 0; j < height; j++) {
    const rowOff = j * width;
    for (let i = 0; i < width; i++) {
      const k = rowOff + i;
      const id = isIntArr ? (idGrid[k] | 0) : Math.round(idGrid[k] ?? 0);
      if (id <= 0 || id > maxId) continue;
      if (allowed && !allowed.has(id)) continue;

      let iArr = iMap.get(id);
      if (!iArr) { iArr = []; iMap.set(id, iArr); }
      iArr.push(i, j);

      const left = i > 0 ? (isIntArr ? (idGrid[k - 1] | 0) : Math.round(idGrid[k - 1] ?? 0)) : 0;
      const right = i + 1 < width ? (isIntArr ? (idGrid[k + 1] | 0) : Math.round(idGrid[k + 1] ?? 0)) : 0;
      const down = j > 0 ? (isIntArr ? (idGrid[k - width] | 0) : Math.round(idGrid[k - width] ?? 0)) : 0;
      const up = j + 1 < height ? (isIntArr ? (idGrid[k + width] | 0) : Math.round(idGrid[k + width] ?? 0)) : 0;

      if (left !== id || right !== id || down !== id || up !== id) {
        let bArr = bMap.get(id);
        if (!bArr) { bArr = []; bMap.set(id, bArr); }
        bArr.push(i, j);
      }
    }
  }

  const res = new Map<string, StructureContour>();
  for (const [id, iArr] of iMap) {
    const sid = structures[id - 1].id;
    const bArr = bMap.get(id) ?? [];
    res.set(sid, {
      index: id,
      id: sid,
      boundaryPixels: new Uint16Array(bArr),
      interiorPixels: new Uint16Array(iArr),
    });
  }
  return res;
}

export function shouldRenderStructureOverlay(
  item: Pick<ClassifiedSliceStructure, 'id' | 'visibilityClass'>,
  options: OverlayRenderOptions,
  revealedSet?: ReadonlySet<string> | null,
): boolean {
  if (options.cleanImage) return false;
  if (options.examMode && !options.examRevealed) return false;

  if (item.visibilityClass === 'nearby_context') return false;
  if (item.visibilityClass === 'elevational_partial' && options.showElevational === false) return false;
  if (item.visibilityClass === 'acoustically_obscured' && options.showObscured === false) return false;

  if (options.revealOnDemand) {
    const revealed = revealedSet !== undefined
      ? revealedSet
      : (options.revealedIds ? new Set(options.revealedIds) : null);
    const isRev = revealed?.has(item.id) ?? false;
    const isHover = options.hoveredStructureId === item.id;
    if (!isRev && !isHover) return false;
  }
  return true;
}

/**
 * Render anatomical contours and/or semi-transparent fills onto a 2D overlay canvas.
 * Honors clean image mode, Exam Mode suppression, reveal-on-demand, contour opacity, and outline/fill mode.
 */
export function renderOverlayContours(
  ctx: CanvasRenderingContext2D,
  classified: ReadonlyArray<ClassifiedSliceStructure>,
  contours: ReadonlyMap<string, StructureContour>,
  cellToCss: (i: number, j: number) => { x: number; y: number },
  cellSizeCss: { w: number; h: number },
  options: OverlayRenderOptions,
): { renderedIds: string[]; suppressedBy: 'none' | 'clean_image' | 'exam_mode' } {
  if (options.cleanImage) {
    return { renderedIds: [], suppressedBy: 'clean_image' };
  }
  if (options.examMode && !options.examRevealed) {
    return { renderedIds: [], suppressedBy: 'exam_mode' };
  }

  const opacity = clamp01(options.contourOpacity);
  if (opacity <= 0.005) {
    return { renderedIds: [], suppressedBy: 'none' };
  }

  const colors = options.categoryColors ?? DEFAULT_CATEGORY_COLORS;
  const renderedIds: string[] = [];
  const cw = Math.max(1.25, cellSizeCss.w);
  const ch = Math.max(1.25, cellSizeCss.h);
  const revealedSet = options.revealOnDemand && options.revealedIds ? new Set(options.revealedIds) : null;

  ctx.save();
  for (const item of classified) {
    if (!shouldRenderStructureOverlay(item, options, revealedSet)) continue;
    const contour = contours.get(item.id);
    if (!contour) continue;

    const hex = colors[item.category] ?? '#ffffff';
    const classOpacityScale = item.visibilityClass === 'central_plane_visible'
      ? 1.0
      : (item.visibilityClass === 'elevational_partial' ? 0.72 : 0.45);
    const effOpacity = opacity * classOpacityScale;

    if (options.contourMode === 'fill' || options.contourMode === 'both') {
      ctx.fillStyle = hex;
      ctx.globalAlpha = effOpacity * 0.34;
      const pts = contour.interiorPixels;
      for (let p = 0; p < pts.length; p += 2) {
        const pos = cellToCss(pts[p], pts[p + 1]);
        ctx.fillRect(pos.x - cw * 0.5, pos.y - ch * 0.5, cw, ch);
      }
    }

    if (options.contourMode === 'outline' || options.contourMode === 'both') {
      ctx.fillStyle = hex;
      ctx.globalAlpha = effOpacity;
      const pts = contour.boundaryPixels;
      const dotW = Math.max(1.5, cw * 0.85);
      const dotH = Math.max(1.5, ch * 0.85);
      const step = item.visibilityClass === 'acoustically_obscured' ? 4 : (item.visibilityClass === 'elevational_partial' ? 2 : 2);
      for (let p = 0; p < pts.length; p += step) {
        if (item.visibilityClass === 'elevational_partial' && ((p / 2) % 2 === 1)) continue;
        const pos = cellToCss(pts[p], pts[p + 1]);
        ctx.fillRect(pos.x - dotW * 0.5, pos.y - dotH * 0.5, dotW, dotH);
      }
    }

    renderedIds.push(item.id);
  }
  ctx.restore();

  return { renderedIds, suppressedBy: 'none' };
}

/** Hit-test plane coordinates (u, v) against the 2D slice grid for Exam Mode & Reveal-on-Demand. */
export function hitTestSliceStructure(
  u: number,
  v: number,
  idGrid: ArrayLike<number>,
  width: number,
  height: number,
  bounds: { uMin: number; uMax: number; vMin: number; vMax: number },
  structures: ReadonlyArray<Pick<StructureMeta, 'id' | 'name' | 'category'>>,
): { id: string; name: string; category: string; index: number } | null {
  const tx = (u - bounds.uMin) / Math.max(1e-6, bounds.uMax - bounds.uMin);
  const ty = (v - bounds.vMin) / Math.max(1e-6, bounds.vMax - bounds.vMin);
  if (tx < 0 || tx > 1 || ty < 0 || ty > 1) return null;
  const i = Math.min(width - 1, Math.max(0, Math.floor(tx * width)));
  const j = Math.min(height - 1, Math.max(0, Math.floor(ty * height)));
  const id = Math.round(idGrid[j * width + i] ?? 0);
  if (id <= 0 || id > structures.length) return null;
  const s = structures[id - 1];
  return { id: s.id, name: s.name, category: s.category, index: id };
}
