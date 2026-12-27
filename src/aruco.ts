/**
 * Self-contained 4x4 ArUco fiducial marker generator, detector, and
 * planar-homography 6-DoF phone pose estimator for SonoPelvis v2.
 *
 * Zero external runtime dependencies so standalone file:// HTML works offline.
 */

export type MarkerId = 0 | 1;

export interface Point2D {
  x: number;
  y: number;
}

export interface DetectedMarker {
  id: MarkerId;
  /** Canonical corners in image pixels: [TL, TR, BR, BL] of the upright marker. */
  corners: [Point2D, Point2D, Point2D, Point2D];
  center: Point2D;
  area: number;
  hamming: number;
}

export interface OpticalPose {
  /** Phone screen center position in webcam camera space (meters; +X right, +Y down, +Z forward). */
  pos: [number, number, number];
  /** Relative 3x3 rotation matrix from upright facing-camera pose (row-major). */
  rotRel: number[];
  /** Approximate optical probe angles (deg) for IMU-free fallback and yaw drift stabilization. */
  euler: { rotate: number; tilt: number; rock: number };
  markersUsed: number;
  /** Optional v4.0 calibrated diagnostics (non-breaking additions). */
  reprojectionRmsPx?: number;
  branchSelected?: 'A' | 'B';
  ambiguityRatio?: number;
  obliqueIncidenceDeg?: number;
  calibratedIntrinsics?: boolean;
  calibratedGeometry?: boolean;
  markerSizeM?: number;
  markerSpacingM?: number;
}

export interface ArucoCameraIntrinsicsLike {
  fx: number;
  fy: number;
  cx: number;
  cy: number;
  k1?: number;
  k2?: number;
  p1?: number;
  p2?: number;
  k3?: number;
  calibrated?: boolean;
  source?: string;
}

export interface EstimatePhonePoseOptions {
  intrinsics?: ArucoCameraIntrinsicsLike | null;
  markerSizeM?: number;
  markerSpacingM?: number;
  calibratedGeometry?: boolean;
  prevRotRel?: number[];
  prevPos?: [number, number, number];
  imuGravityCam?: [number, number, number];
}

export interface MultiMarkerAccessorySvgOptions {
  markerSizeMm?: number;
  markerSpacingMm?: number;
  tipOffsetMm?: number;
  quietZoneMm?: number;
  markerIds?: ReadonlyArray<MarkerId>;
  title?: string;
  lightHex?: string;
}

/**
 * Two 4x4 inner bit patterns (1 = dark/black cell, 0 = white cell).
 * Surrounded by a 1-cell black border (making a 6x6 marker) + white quiet zone.
 * Minimum Hamming distance across all 8 (id, rotation) states is 4 (d_min = 4; equidistant ties are rejected during decoding).
 */
export const MARKER_PATTERNS: Record<MarkerId, readonly number[]> = {
  0: [
    1, 0, 1, 1,
    0, 1, 1, 0,
    0, 0, 0, 1,
    1, 0, 1, 0,
  ],
  1: [
    0, 0, 1, 0,
    1, 1, 0, 0,
    0, 1, 1, 1,
    1, 0, 0, 1,
  ],
};

function rotatePattern4x4(pat: readonly number[], rotCW: number): number[] {
  const out = new Array<number>(16);
  const k = ((rotCW % 4) + 4) % 4;
  for (let r = 0; r < 4; r++) {
    for (let c = 0; c < 4; c++) {
      let sr = r, sc = c;
      if (k === 1) { sr = 3 - c; sc = r; }
      else if (k === 2) { sr = 3 - r; sc = 3 - c; }
      else if (k === 3) { sr = c; sc = 3 - r; }
      out[r * 4 + c] = pat[sr * 4 + sc];
    }
  }
  return out;
}

const ROTATED_DICTIONARY: { id: MarkerId; rot: number; bits: number[] }[] = [];
for (const id of [0, 1] as const) {
  for (let rot = 0; rot < 4; rot++) {
    ROTATED_DICTIONARY.push({ id, rot, bits: rotatePattern4x4(MARKER_PATTERNS[id], rot) });
  }
}

export const DUAL_MARKER_SIZE_M = 0.042;
export const DUAL_MARKER_BASELINE_M = DUAL_MARKER_SIZE_M * (11 / 6); // 0.077 m -> rigid 11:6 aspect ratio

export const MARKER_LIGHT_HEX = '#d4dae0';
export const MARKER_BEZEL_HEX = '#0b1016';

/** Render a crisp 6x6 marker SVG with built-in anti-bloom soft-white quiet zone around the black square. */
export function renderMarkerSVG(id: MarkerId, sizePx = 156): string {
  const pat = MARKER_PATTERNS[id];
  const rects: string[] = [];
  // Outer black 6x6 frame + soft-white inner cells so edges cannot hairline-gap or blow out webcam AE
  rects.push(`<rect x="1" y="1" width="6" height="6" fill="#000000"/>`);
  for (let r = 0; r < 4; r++) {
    for (let c = 0; c < 4; c++) {
      if (pat[r * 4 + c] === 0) {
        rects.push(`<rect x="${c + 2}" y="${r + 2}" width="1" height="1" fill="${MARKER_LIGHT_HEX}"/>`);
      }
    }
  }
  return `<svg xmlns="http://www.w3.org/2000/svg" width="${sizePx}" height="${sizePx}" viewBox="0 0 8 8" shape-rendering="crispEdges"><rect width="8" height="8" fill="${MARKER_LIGHT_HEX}"/>${rects.join('')}</svg>`;
}

/** Draw marker at top-left (x, y) with total size `size` (including 1-cell border, i.e., 6x6 grid). */
export function drawMarkerCanvas(ctx: CanvasRenderingContext2D, id: MarkerId, x: number, y: number, size: number): void {
  const pat = MARKER_PATTERNS[id];
  const cell = size / 6;
  ctx.fillStyle = '#000000';
  ctx.fillRect(x, y, size, size);
  ctx.fillStyle = MARKER_LIGHT_HEX;
  for (let r = 0; r < 4; r++) {
    for (let c = 0; c < 4; c++) {
      if (pat[r * 4 + c] === 0) {
        ctx.fillRect(x + (c + 1) * cell, y + (r + 1) * cell, cell, cell);
      }
    }
  }
}

/**
 * Render a single rigid 8.4x19.2 Dual-Marker SVG locking ID 0 at y=1.2..7.2 (center 4.2)
 * and ID 1 at y=12.2..18.2 (center 15.2), guaranteeing exact baseline/size = 11/6 across any screen size
 * with soft-white #d4dae0 anti-bloom fill and ID 1 flush near the bottom charging-port edge.
 */
export function renderDualMarkerCardSVG(): string {
  const parts: string[] = [
    `<rect width="8.4" height="19.2" rx="0.35" fill="${MARKER_LIGHT_HEX}"/>`,
    `<rect x="1.2" y="1.2" width="6" height="6" fill="#000000"/>`,
    `<rect x="1.2" y="12.2" width="6" height="6" fill="#000000"/>`,
  ];
  for (let r = 0; r < 4; r++) {
    for (let c = 0; c < 4; c++) {
      if (MARKER_PATTERNS[0][r * 4 + c] === 0) {
        parts.push(`<rect x="${2.2 + c}" y="${2.2 + r}" width="1" height="1" fill="${MARKER_LIGHT_HEX}"/>`);
      }
      if (MARKER_PATTERNS[1][r * 4 + c] === 0) {
        parts.push(`<rect x="${2.2 + c}" y="${13.2 + r}" width="1" height="1" fill="${MARKER_LIGHT_HEX}"/>`);
      }
    }
  }
  return `<svg id="ctrlMarkerCard" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 8.4 19.2" shape-rendering="crispEdges">${parts.join('')}</svg>`;
}

/**
 * Generate a printable, dimension-locked rigid multi-marker probe accessory SVG in millimetres
 * with an explicit 100.0 mm verification scale bar and contact-edge datum reference.
 */
export function generateMultiMarkerAccessorySVG(options: MultiMarkerAccessorySvgOptions = {}): string {
  const markerSizeMm = options.markerSizeMm ?? 35;
  const markerSpacingMm = options.markerSpacingMm ?? 60;
  const tipOffsetMm = options.tipOffsetMm ?? 22;
  const quietZoneMm = options.quietZoneMm ?? 8;
  const markerIds: readonly MarkerId[] = options.markerIds?.length ? options.markerIds : [0, 1];
  const lightHex = options.lightHex ?? MARKER_LIGHT_HEX;
  const title = options.title ?? 'SonoBody v4.0 Rigid Multi-Marker Probe Accessory';

  const count = markerIds.length;
  const stackSpanMm = (count - 1) * markerSpacingMm + markerSizeMm;
  const cardWidthMm = Math.max(120, markerSizeMm + quietZoneMm * 2 + 24);
  const topMarginMm = 18;
  const datumHeightMm = 14;
  const totalHeightMm = topMarginMm + quietZoneMm + stackSpanMm + tipOffsetMm + datumHeightMm + 28;
  const cardCenterX = cardWidthMm * 0.5;
  const topMarkerCenterY = topMarginMm + quietZoneMm + markerSizeMm * 0.5;
  const bottomMarkerCenterY = topMarkerCenterY + (count - 1) * markerSpacingMm;
  const contactDatumY = bottomMarkerCenterY + markerSizeMm * 0.5 + tipOffsetMm;

  const parts: string[] = [
    `<rect x="0" y="0" width="${cardWidthMm}" height="${totalHeightMm}" fill="#ffffff" stroke="#1e293b" stroke-width="0.4"/>`,
    `<text x="${cardCenterX}" y="9" text-anchor="middle" font-family="Inter, Arial, sans-serif" font-size="3.6" font-weight="700" fill="#0f172a">${title}</text>`,
    `<text x="${cardCenterX}" y="13.5" text-anchor="middle" font-family="monospace" font-size="2.7" fill="#334155">size=${markerSizeMm.toFixed(1)}mm | spacing=${markerSpacingMm.toFixed(1)}mm | datum_offset=${tipOffsetMm.toFixed(1)}mm</text>`,
  ];

  const plateW = markerSizeMm + quietZoneMm * 2;
  const plateX = cardCenterX - plateW * 0.5;
  const plateY = topMarginMm;
  const plateH = quietZoneMm * 2 + stackSpanMm;
  parts.push(`<rect x="${plateX}" y="${plateY}" width="${plateW}" height="${plateH}" rx="2" fill="${lightHex}" stroke="#0f172a" stroke-width="0.5"/>`);

  const cellMm = markerSizeMm / 6;
  markerIds.forEach((id, idx) => {
    const cy = topMarkerCenterY + idx * markerSpacingMm;
    const x0 = cardCenterX - markerSizeMm * 0.5;
    const y0 = cy - markerSizeMm * 0.5;
    parts.push(`<rect x="${x0.toFixed(3)}" y="${y0.toFixed(3)}" width="${markerSizeMm.toFixed(3)}" height="${markerSizeMm.toFixed(3)}" fill="#000000"/>`);
    const pat = MARKER_PATTERNS[id];
    for (let r = 0; r < 4; r++) {
      for (let c = 0; c < 4; c++) {
        if (pat[r * 4 + c] === 0) {
          parts.push(`<rect x="${(x0 + (c + 1) * cellMm).toFixed(3)}" y="${(y0 + (r + 1) * cellMm).toFixed(3)}" width="${cellMm.toFixed(3)}" height="${cellMm.toFixed(3)}" fill="${lightHex}"/>`);
        }
      }
    }
    parts.push(`<text x="${(x0 - 2.5).toFixed(2)}" y="${(cy + 1).toFixed(2)}" text-anchor="end" font-family="monospace" font-size="2.6" fill="#0f172a">ID${id}</text>`);
  });

  if (count >= 2) {
    const dimX = plateX + plateW + 5;
    parts.push(`<line x1="${dimX}" y1="${topMarkerCenterY}" x2="${dimX}" y2="${bottomMarkerCenterY}" stroke="#0284c7" stroke-width="0.4"/>`);
    parts.push(`<line x1="${dimX - 2}" y1="${topMarkerCenterY}" x2="${dimX + 2}" y2="${topMarkerCenterY}" stroke="#0284c7" stroke-width="0.4"/>`);
    parts.push(`<line x1="${dimX - 2}" y1="${bottomMarkerCenterY}" x2="${dimX + 2}" y2="${bottomMarkerCenterY}" stroke="#0284c7" stroke-width="0.4"/>`);
    parts.push(`<text x="${dimX + 1.5}" y="${((topMarkerCenterY + bottomMarkerCenterY) * 0.5).toFixed(2)}" font-family="monospace" font-size="2.5" fill="#0284c7">${markerSpacingMm.toFixed(1)}mm</text>`);
  }

  parts.push(`<line x1="8" y1="${contactDatumY.toFixed(2)}" x2="${(cardWidthMm - 8).toFixed(2)}" y2="${contactDatumY.toFixed(2)}" stroke="#dc2626" stroke-width="0.6" stroke-dasharray="2.5,1.5"/>`);
  parts.push(`<circle cx="${cardCenterX.toFixed(2)}" cy="${contactDatumY.toFixed(2)}" r="1.8" fill="none" stroke="#dc2626" stroke-width="0.5"/>`);
  parts.push(`<text x="${cardCenterX.toFixed(2)}" y="${(contactDatumY + 4.2).toFixed(2)}" text-anchor="middle" font-family="monospace" font-size="2.7" font-weight="700" fill="#dc2626">CONTACT-EDGE DATUM (PROBE FACE Z=0, +${tipOffsetMm.toFixed(1)} mm)</text>`);

  const barY = totalHeightMm - 14;
  const barX0 = cardCenterX - 50;
  parts.push(`<line x1="${barX0.toFixed(2)}" y1="${barY.toFixed(2)}" x2="${(barX0 + 100).toFixed(2)}" y2="${barY.toFixed(2)}" stroke="#0f172a" stroke-width="0.7"/>`);
  for (let mm = 0; mm <= 100; mm += 10) {
    const tickH = mm % 50 === 0 ? 3.5 : 2.0;
    parts.push(`<line x1="${(barX0 + mm).toFixed(2)}" y1="${(barY - tickH).toFixed(2)}" x2="${(barX0 + mm).toFixed(2)}" y2="${(barY + 0.5).toFixed(2)}" stroke="#0f172a" stroke-width="0.45"/>`);
  }
  parts.push(`<text x="${cardCenterX.toFixed(2)}" y="${(barY + 4.8).toFixed(2)}" text-anchor="middle" font-family="monospace" font-size="2.8" font-weight="700" fill="#0f172a">100.0 mm VERIFICATION SCALE BAR (PRINT AT 100% SCALE)</text>`);

  return `<svg xmlns="http://www.w3.org/2000/svg" width="${cardWidthMm}mm" height="${totalHeightMm}mm" viewBox="0 0 ${cardWidthMm} ${totalHeightMm}" shape-rendering="crispEdges">${parts.join('')}</svg>`;
}

/** Draw the exact rigid 8.4x19.2 Dual-Marker card centered at (centerX, centerY) with width `cardWidthPx` inside a dark bezel. */
export function drawDualMarkerCardCanvas(
  ctx: CanvasRenderingContext2D,
  centerX: number,
  centerY: number,
  cardWidthPx: number
): void {
  const u = cardWidthPx / 8.4;
  const cardHeightPx = u * 19.2;
  const x0 = centerX - cardWidthPx * 0.5;
  const y0 = centerY - cardHeightPx * 0.5;
  ctx.fillStyle = MARKER_BEZEL_HEX;
  ctx.fillRect(x0 - 2, y0 - 2, cardWidthPx + 4, cardHeightPx + 4);
  ctx.fillStyle = MARKER_LIGHT_HEX;
  ctx.fillRect(x0, y0, cardWidthPx, cardHeightPx);
  drawMarkerCanvas(ctx, 0, x0 + 1.2 * u, y0 + 1.2 * u, 6 * u);
  drawMarkerCanvas(ctx, 1, x0 + 1.2 * u, y0 + 12.2 * u, 6 * u);
}

/* ---------------------------------------------------------- Adaptive Threshold */

function computeIntegralImage(
  luma: Uint8Array,
  w: number,
  h: number,
  sat: Uint32Array
): void {
  const w1 = w + 1;
  sat.fill(0, 0, w1);
  for (let y = 0; y < h; y++) {
    let rowSum = 0;
    const rowOff = y * w;
    const satRow = (y + 1) * w1;
    const satPrev = y * w1;
    sat[satRow] = 0;
    for (let x = 0; x < w; x++) {
      rowSum += luma[rowOff + x];
      sat[satRow + x + 1] = satPrev + x + 1 < sat.length ? sat[satPrev + x + 1] + rowSum : rowSum;
    }
  }
}

function thresholdFromIntegral(
  luma: Uint8Array,
  w: number,
  h: number,
  sat: Uint32Array,
  bin: Uint8Array,
  rad: number,
  cBias: number
): void {
  const w1 = w + 1;
  for (let y = 0; y < h; y++) {
    const y0 = y - rad < 0 ? 0 : y - rad;
    const y1 = y + rad + 1 > h ? h : y + rad + 1;
    const sy0 = y0 * w1;
    const sy1 = y1 * w1;
    const rowOff = y * w;
    for (let x = 0; x < w; x++) {
      const x0 = x - rad < 0 ? 0 : x - rad;
      const x1 = x + rad + 1 > w ? w : x + rad + 1;
      const area = (x1 - x0) * (y1 - y0);
      const sum = sat[sy1 + x1] - sat[sy0 + x1] - sat[sy1 + x0] + sat[sy0 + x0];
      bin[rowOff + x] = luma[rowOff + x] * area < sum - cBias * area ? 1 : 0;
    }
  }
}

/* ---------------------------------------------------------- Contour & Quad */

// Clockwise 8-connected offsets: 0=W, 1=NW, 2=N, 3=NE, 4=E, 5=SE, 6=S, 7=SW
const DX = [-1, -1, 0, 1, 1, 1, 0, -1];
const DY = [0, -1, -1, -1, 0, 1, 1, 1];

let scratchSeenCap = 0;
let scratchSeen = new Uint8Array(0);
let scratchPtsCap = 4096;
let scratchPtsX = new Int32Array(scratchPtsCap);
let scratchPtsY = new Int32Array(scratchPtsCap);
let scratchMarkQCap = 4096;
let scratchMarkQ = new Int32Array(scratchMarkQCap);

function markUnclosedBorderSeen(
  bin: Uint8Array,
  seen: Uint8Array,
  w: number,
  h: number,
  startX: number,
  startY: number,
  maxVisit: number,
): void {
  const cap = Math.min(maxVisit, w * h);
  if (cap > scratchMarkQCap) {
    scratchMarkQCap = cap;
    scratchMarkQ = new Int32Array(scratchMarkQCap);
  }
  let head = 0;
  let tail = 0;
  scratchMarkQ[tail++] = startY * w + startX;
  while (head < tail && tail < cap) {
    const p = scratchMarkQ[head++];
    const px = p % w;
    const py = (p - px) / w;
    for (let k = 0; k < 8; k++) {
      const nx = px + DX[k];
      const ny = py + DY[k];
      if (nx <= 0 || nx >= w - 1 || ny <= 0 || ny >= h - 1) continue;
      const np = ny * w + nx;
      if (seen[np] || bin[np] !== 1) continue;
      // Only mark border pixels adjacent to white background to avoid swallowing inner features
      if (bin[np - 1] === 0 || bin[np + 1] === 0 || bin[np - w] === 0 || bin[np + w] === 0) {
        seen[np] = 1;
        if (tail < cap) scratchMarkQ[tail++] = np;
      }
    }
  }
}

function forEachOuterContourFlat(
  bin: Uint8Array,
  w: number,
  h: number,
  onContour: (xs: Int32Array, ys: Int32Array, count: number) => void,
): void {
  const total = w * h;
  if (total > scratchSeenCap) {
    scratchSeenCap = total;
    scratchSeen = new Uint8Array(total);
  }
  const seen = scratchSeen;
  seen.fill(0, 0, total);
  const maxSteps = Math.max(400, (w + h) * 3);
  if (maxSteps + 2 > scratchPtsCap) {
    scratchPtsCap = maxSteps + 2;
    scratchPtsX = new Int32Array(scratchPtsCap);
    scratchPtsY = new Int32Array(scratchPtsCap);
  }

  for (let y = 1; y < h - 1; y++) {
    const rowOff = y * w;
    for (let x = 1; x < w - 1; x++) {
      const p = rowOff + x;
      if (bin[p] !== 1 || bin[p - 1] !== 0 || seen[p]) continue;

      let cx = x, cy = y, b = 0; // W is known white
      let firstMove = -1;
      let ptCount = 1;
      let closed = false;
      scratchPtsX[0] = cx;
      scratchPtsY[0] = cy;
      let minX = cx, maxX = cx, minY = cy, maxY = cy;
      seen[p] = 1;

      for (let step = 0; step < maxSteps; step++) {
        let foundDir = -1;
        let nx = 0, ny = 0;
        for (let k = 1; k <= 8; k++) {
          const d = (b + k) & 7;
          const tx = cx + DX[d];
          const ty = cy + DY[d];
          if (tx >= 0 && tx < w && ty >= 0 && ty < h && bin[ty * w + tx] === 1) {
            foundDir = d;
            nx = tx;
            ny = ty;
            break;
          }
        }
        if (foundDir < 0) {
          closed = true; // Isolated single pixel
          break;
        }
        if (step === 0) firstMove = foundDir;
        else if (cx === x && cy === y && foundDir === firstMove) {
          ptCount--; // Remove duplicate start vertex from second pass
          closed = true;
          break;
        }

        const nIdx = ny * w + nx;
        seen[nIdx] = 1;
        scratchPtsX[ptCount] = nx;
        scratchPtsY[ptCount] = ny;
        ptCount++;
        if (nx < minX) minX = nx;
        if (nx > maxX) maxX = nx;
        if (ny < minY) minY = ny;
        if (ny > maxY) maxY = ny;

        cx = nx;
        cy = ny;
        b = (foundDir & 1) ? ((foundDir + 5) & 7) : ((foundDir + 6) & 7);
      }

      if (!closed) {
        // Giant unclosed silhouette hit maxSteps — mark remaining connected border pixels in seen so we don't re-walk it
        markUnclosedBorderSeen(bin, seen, w, h, cx, cy, maxSteps * 4);
        continue;
      }

      const bw = maxX - minX, bh = maxY - minY;
      if (ptCount < 24 || bw < 5 || bh < 5) continue;
      if (bw * bh < 36) continue;
      if (bw > w * 0.96 && bh > h * 0.96) continue;
      if (Math.max(bw, bh) > Math.min(bw, bh) * 10.5) continue;

      // Signed area > 0 means clockwise outer boundary of a dark component (reject CCW white holes)
      let area2 = 0;
      for (let i = 0; i < ptCount; i++) {
        const ni = i + 1 < ptCount ? i + 1 : 0;
        area2 += scratchPtsX[i] * scratchPtsY[ni] - scratchPtsX[ni] * scratchPtsY[i];
      }
      if (area2 > 60) {
        onContour(scratchPtsX, scratchPtsY, ptCount);
      }
    }
  }
}

function pointLineDistFlat(
  px: number,
  py: number,
  ax: number,
  ay: number,
  bx: number,
  by: number,
): number {
  const dx = bx - ax;
  const dy = by - ay;
  const len = Math.hypot(dx, dy);
  if (len < 1e-6) return Math.hypot(px - ax, py - ay);
  return Math.abs(dy * (px - ax) - dx * (py - ay)) / len;
}

function rdpOpenFlat(
  xs: Int32Array,
  ys: Int32Array,
  n: number,
  offset: number,
  start: number,
  end: number,
  eps: number,
  out: number[],
): void {
  if (end - start <= 1) return;
  let maxD = -1;
  let idx = -1;
  const iA = (offset + start) % n;
  const iB = (offset + end) % n;
  const ax = xs[iA], ay = ys[iA];
  const bx = xs[iB], by = ys[iB];
  for (let i = start + 1; i < end; i++) {
    const ri = (offset + i) % n;
    const d = pointLineDistFlat(xs[ri], ys[ri], ax, ay, bx, by);
    if (d > maxD) {
      maxD = d;
      idx = i;
    }
  }
  if (maxD > eps && idx >= 0) {
    rdpOpenFlat(xs, ys, n, offset, start, idx, eps, out);
    out.push(idx);
    rdpOpenFlat(xs, ys, n, offset, idx, end, eps, out);
  }
}

/** Orthogonal least-squares 2D line fit + pairwise intersection for subpixel quad corners (zero per-point allocation). */
function fitLineAndIntersectFlat(
  xs: Int32Array,
  ys: Int32Array,
  n: number,
  indices: [number, number, number, number],
): [Point2D, Point2D, Point2D, Point2D] | null {
  const lnx = [0, 0, 0, 0];
  const lny = [0, 0, 0, 0];
  const ld = [0, 0, 0, 0];

  for (let e = 0; e < 4; e++) {
    const i0 = indices[e];
    const i1 = indices[(e + 1) % 4];
    const segLen = (i1 - i0 + n) % n;
    if (segLen < 3) return null;
    const trim = Math.max(1, Math.floor(segLen * 0.14));
    let sx = 0, sy = 0, count = 0;
    for (let k = trim; k <= segLen - trim; k++) {
      const idx = (i0 + k) % n;
      sx += xs[idx];
      sy += ys[idx];
      count++;
    }
    if (count < 3) {
      const ax = xs[i0], ay = ys[i0];
      const dx = xs[i1] - ax, dy = ys[i1] - ay;
      const len = Math.hypot(dx, dy);
      if (len < 1e-3) return null;
      const nx = -dy / len, ny = dx / len;
      lnx[e] = nx;
      lny[e] = ny;
      ld[e] = nx * ax + ny * ay;
      continue;
    }
    const mx = sx / count, my = sy / count;
    let sxx = 0, sxy = 0, syy = 0;
    for (let k = trim; k <= segLen - trim; k++) {
      const idx = (i0 + k) % n;
      const ux = xs[idx] - mx, uy = ys[idx] - my;
      sxx += ux * ux;
      sxy += ux * uy;
      syy += uy * uy;
    }
    const diff = sxx - syy;
    const theta = 0.5 * Math.atan2(2 * sxy, diff);
    const tx = Math.cos(theta), ty = Math.sin(theta);
    const v1 = sxx * tx * tx + 2 * sxy * tx * ty + syy * ty * ty;
    const v2 = sxx * ty * ty - 2 * sxy * tx * ty + syy * tx * tx;
    const nx = v1 >= v2 ? -ty : tx;
    const ny = v1 >= v2 ? tx : ty;
    lnx[e] = nx;
    lny[e] = ny;
    ld[e] = nx * mx + ny * my;
  }

  const corners = new Array<Point2D>(4);
  for (let i = 0; i < 4; i++) {
    const pIdx = (i + 3) % 4;
    const det = lnx[pIdx] * lny[i] - lnx[i] * lny[pIdx];
    if (Math.abs(det) < 1e-4) return null;
    const ix = (ld[pIdx] * lny[i] - ld[i] * lny[pIdx]) / det;
    const iy = (lnx[pIdx] * ld[i] - lnx[i] * ld[pIdx]) / det;
    const rawX = xs[indices[i]];
    const rawY = ys[indices[i]];
    if (Math.hypot(ix - rawX, iy - rawY) > 12) {
      corners[i] = { x: rawX, y: rawY };
    } else {
      corners[i] = { x: ix, y: iy };
    }
  }
  return corners as [Point2D, Point2D, Point2D, Point2D];
}

function contourToQuadFlat(
  xs: Int32Array,
  ys: Int32Array,
  n: number,
): [Point2D, Point2D, Point2D, Point2D] | null {
  let cx = 0, cy = 0, perim = 0;
  for (let i = 0; i < n; i++) {
    const x0 = xs[i], y0 = ys[i];
    cx += x0;
    cy += y0;
    const ni = i + 1 < n ? i + 1 : 0;
    perim += Math.hypot(xs[ni] - x0, ys[ni] - y0);
  }
  if (perim < 20) return null;
  cx /= n; cy /= n;

  let iA = 0, maxD = -1;
  for (let i = 0; i < n; i++) {
    const d = (xs[i] - cx) ** 2 + (ys[i] - cy) ** 2;
    if (d > maxD) { maxD = d; iA = i; }
  }
  const ax = xs[iA], ay = ys[iA];
  let iB = iA;
  maxD = -1;
  for (let i = 0; i < n; i++) {
    const d = (xs[i] - ax) ** 2 + (ys[i] - ay) ** 2;
    if (d > maxD) { maxD = d; iB = i; }
  }
  if (iA === iB) return null;

  const splitIdx = (iB - iA + n) % n;
  const idxs: number[] = [];
  let chosen = false;
  for (const mul of [0.032, 0.045, 0.024, 0.060, 0.078, 0.095]) {
    const eps = perim * mul;
    idxs.length = 0;
    idxs.push(0);
    rdpOpenFlat(xs, ys, n, iA, 0, splitIdx, eps, idxs);
    idxs.push(splitIdx);
    rdpOpenFlat(xs, ys, n, iA, splitIdx, n, eps, idxs);
    if (idxs.length === 4) {
      chosen = true;
      break;
    }
  }
  if (!chosen) return null;

  const origIdxs: [number, number, number, number] = [
    (iA + idxs[0]) % n,
    (iA + idxs[1]) % n,
    (iA + idxs[2]) % n,
    (iA + idxs[3]) % n,
  ];
  const quad = fitLineAndIntersectFlat(xs, ys, n, origIdxs);
  if (!quad) return null;

  // Validate convexity, clockwise winding, and side lengths (including steep 55-80 deg oblique lateral quads)
  let area2 = 0;
  let minSide = Infinity, maxSide = 0;
  for (let i = 0; i < 4; i++) {
    const a = quad[i], b = quad[(i + 1) % 4], c = quad[(i + 2) % 4];
    const cross = (b.x - a.x) * (c.y - b.y) - (b.y - a.y) * (c.x - b.x);
    if (cross <= 0) return null; // must be strictly convex clockwise in image coords
    const s = Math.hypot(b.x - a.x, b.y - a.y);
    if (s < minSide) minSide = s;
    if (s > maxSide) maxSide = s;
    area2 += a.x * b.y - b.x * a.y;
  }
  if (minSide < 4.8 || maxSide > minSide * 9.5 || area2 * 0.5 < 30) return null;
  return quad;
}

/* ---------------------------------------------------------- Linear Algebra */

function solveLinearSystem(A: Float64Array, b: Float64Array, n: number): Float64Array | null {
  const M = new Float64Array(n * (n + 1));
  for (let r = 0; r < n; r++) {
    for (let c = 0; c < n; c++) M[r * (n + 1) + c] = A[r * n + c];
    M[r * (n + 1) + n] = b[r];
  }
  for (let col = 0; col < n; col++) {
    let piv = col;
    let best = Math.abs(M[col * (n + 1) + col]);
    for (let r = col + 1; r < n; r++) {
      const v = Math.abs(M[r * (n + 1) + col]);
      if (v > best) { best = v; piv = r; }
    }
    if (best < 1e-12) return null;
    if (piv !== col) {
      for (let c = col; c <= n; c++) {
        const tmp = M[col * (n + 1) + c];
        M[col * (n + 1) + c] = M[piv * (n + 1) + c];
        M[piv * (n + 1) + c] = tmp;
      }
    }
    const diag = M[col * (n + 1) + col];
    for (let r = col + 1; r < n; r++) {
      const f = M[r * (n + 1) + col] / diag;
      if (f === 0) continue;
      for (let c = col; c <= n; c++) M[r * (n + 1) + c] -= f * M[col * (n + 1) + c];
    }
  }
  const x = new Float64Array(n);
  for (let r = n - 1; r >= 0; r--) {
    let sum = M[r * (n + 1) + n];
    for (let c = r + 1; c < n; c++) sum -= M[r * (n + 1) + c] * x[c];
    x[r] = sum / M[r * (n + 1) + r];
  }
  return x;
}

/**
 * Compute 3x3 homography mapping src[i] -> dst[i] using normalized DLT.
 * Uses symmetric 9x9 Jacobi eigensolver so both N=4 and N>=4 (N=8) work identically.
 */
function computeHomography(src: Point2D[], dst: Point2D[]): number[] | null {
  const k = src.length;
  if (k < 4 || k !== dst.length) return null;

  // Normalize src and dst sets (Hartley)
  let msx = 0, msy = 0, mdx = 0, mdy = 0;
  for (let i = 0; i < k; i++) {
    msx += src[i].x; msy += src[i].y;
    mdx += dst[i].x; mdy += dst[i].y;
  }
  msx /= k; msy /= k; mdx /= k; mdy /= k;

  let ds = 0, dd = 0;
  for (let i = 0; i < k; i++) {
    ds += Math.hypot(src[i].x - msx, src[i].y - msy);
    dd += Math.hypot(dst[i].x - mdx, dst[i].y - mdy);
  }
  if (ds < 1e-9 || dd < 1e-9) return null;
  const ss = (Math.SQRT2 * k) / ds;
  const sd = (Math.SQRT2 * k) / dd;

  // Accumulate 9x9 symmetric M = A^T A directly without allocating large A
  const M = new Float64Array(81);
  const row1 = new Float64Array(9);
  const row2 = new Float64Array(9);

  for (let i = 0; i < k; i++) {
    const x = (src[i].x - msx) * ss;
    const y = (src[i].y - msy) * ss;
    const u = (dst[i].x - mdx) * sd;
    const v = (dst[i].y - mdy) * sd;

    row1[0] = -x; row1[1] = -y; row1[2] = -1;
    row1[3] = 0;  row1[4] = 0;  row1[5] = 0;
    row1[6] = u * x; row1[7] = u * y; row1[8] = u;

    row2[0] = 0;  row2[1] = 0;  row2[2] = 0;
    row2[3] = -x; row2[4] = -y; row2[5] = -1;
    row2[6] = v * x; row2[7] = v * y; row2[8] = v;

    for (let r = 0; r < 9; r++) {
      for (let c = r; c < 9; c++) {
        M[r * 9 + c] += row1[r] * row1[c] + row2[r] * row2[c];
      }
    }
  }
  for (let r = 0; r < 9; r++) {
    for (let c = 0; c < r; c++) M[r * 9 + c] = M[c * 9 + r];
  }

  // Jacobi eigenvalue decomposition on 9x9 symmetric M -> eigenvector of smallest eigenvalue
  const V = new Float64Array(81);
  for (let i = 0; i < 9; i++) V[i * 9 + i] = 1;

  for (let sweep = 0; sweep < 24; sweep++) {
    let off = 0;
    for (let p = 0; p < 8; p++) {
      for (let q = p + 1; q < 9; q++) {
        const a_pq = M[p * 9 + q];
        off += a_pq * a_pq;
        if (Math.abs(a_pq) < 1e-13) continue;
        const a_pp = M[p * 9 + p];
        const a_qq = M[q * 9 + q];
        const tau = (a_qq - a_pp) / (2 * a_pq);
        const t = tau >= 0
          ? 1 / (tau + Math.sqrt(1 + tau * tau))
          : -1 / (-tau + Math.sqrt(1 + tau * tau));
        const c = 1 / Math.sqrt(1 + t * t);
        const s = t * c;

        M[p * 9 + p] = a_pp - t * a_pq;
        M[q * 9 + q] = a_qq + t * a_pq;
        M[p * 9 + q] = 0;
        M[q * 9 + p] = 0;

        for (let r = 0; r < 9; r++) {
          if (r !== p && r !== q) {
            const mp = M[r * 9 + p];
            const mq = M[r * 9 + q];
            M[r * 9 + p] = c * mp - s * mq;
            M[p * 9 + r] = M[r * 9 + p];
            M[r * 9 + q] = s * mp + c * mq;
            M[q * 9 + r] = M[r * 9 + q];
          }
          const vp = V[r * 9 + p];
          const vq = V[r * 9 + q];
          V[r * 9 + p] = c * vp - s * vq;
          V[r * 9 + q] = s * vp + c * vq;
        }
      }
    }
    if (off < 1e-18) break;
  }

  let bestCol = 0;
  let minEig = M[0];
  for (let c = 1; c < 9; c++) {
    if (M[c * 9 + c] < minEig) {
      minEig = M[c * 9 + c];
      bestCol = c;
    }
  }

  const h = new Float64Array(9);
  for (let r = 0; r < 9; r++) h[r] = V[r * 9 + bestCol];

  // Un-normalize: H = Td^-1 * H_norm * Ts
  const iSd = 1 / sd;
  const T = [
    iSd * h[0] + mdx * h[6], iSd * h[1] + mdx * h[7], iSd * h[2] + mdx * h[8],
    iSd * h[3] + mdy * h[6], iSd * h[4] + mdy * h[7], iSd * h[5] + mdy * h[8],
    h[6],                    h[7],                    h[8],
  ];
  const tx = -ss * msx, ty = -ss * msy;
  return [
    T[0] * ss, T[1] * ss, T[0] * tx + T[1] * ty + T[2],
    T[3] * ss, T[4] * ss, T[3] * tx + T[4] * ty + T[5],
    T[6] * ss, T[7] * ss, T[6] * tx + T[7] * ty + T[8],
  ];
}

function fastQuadHomography(dst: [Point2D, Point2D, Point2D, Point2D]): number[] | null {
  // Maps unit square (0,0), (1,0), (1,1), (0,1) -> dst corners via 8x8 solve (h8 = 1)
  const src: Point2D[] = [{ x: 0, y: 0 }, { x: 1, y: 0 }, { x: 1, y: 1 }, { x: 0, y: 1 }];
  const A = new Float64Array(64);
  const b = new Float64Array(8);
  for (let i = 0; i < 4; i++) {
    const { x, y } = src[i];
    const { x: u, y: v } = dst[i];
    const r0 = i * 2;
    A[r0 * 8 + 0] = x; A[r0 * 8 + 1] = y; A[r0 * 8 + 2] = 1;
    A[r0 * 8 + 6] = -u * x; A[r0 * 8 + 7] = -u * y;
    b[r0] = u;

    const r1 = r0 + 1;
    A[r1 * 8 + 3] = x; A[r1 * 8 + 4] = y; A[r1 * 8 + 5] = 1;
    A[r1 * 8 + 6] = -v * x; A[r1 * 8 + 7] = -v * y;
    b[r1] = v;
  }
  const s = solveLinearSystem(A, b, 8);
  if (!s) return null;
  return [s[0], s[1], s[2], s[3], s[4], s[5], s[6], s[7], 1];
}

/* ---------------------------------------------------------- Marker Decoder */

function sampleBilinear(luma: Uint8Array, w: number, h: number, x: number, y: number): number {
  const x0 = Math.max(0, Math.min(w - 2, Math.floor(x)));
  const y0 = Math.max(0, Math.min(h - 2, Math.floor(y)));
  const fx = Math.max(0, Math.min(1, x - x0));
  const fy = Math.max(0, Math.min(1, y - y0));
  const i00 = y0 * w + x0;
  const v00 = luma[i00], v10 = luma[i00 + 1];
  const v01 = luma[i00 + w], v11 = luma[i00 + w + 1];
  return (v00 * (1 - fx) + v10 * fx) * (1 - fy) + (v01 * (1 - fx) + v11 * fx) * fy;
}

export interface DetectMarkersOptions {
  maxPasses?: number;
  allowMirrored?: boolean;
}

function refineCornerSubpixel(
  luma: Uint8Array,
  w: number,
  h: number,
  corner: Point2D,
  maxShiftPx: number,
): Point2D {
  const cx = corner.x;
  const cy = corner.y;
  if (!Number.isFinite(cx) || !Number.isFinite(cy)) return corner;
  if (cx < 2 || cy < 2 || cx > w - 3 || cy > h - 3) return corner;

  let a00 = 0;
  let a01 = 0;
  let a11 = 0;
  let b0 = 0;
  let b1 = 0;
  const invTwoSigma2 = 1 / 2.65;

  for (let dy = -2; dy <= 2; dy++) {
    const py = cy + dy;
    if (py < 1 || py >= h - 2) continue;
    for (let dx = -2; dx <= 2; dx++) {
      const px = cx + dx;
      if (px < 1 || px >= w - 2) continue;
      const gx =
        (sampleBilinear(luma, w, h, px + 1, py) - sampleBilinear(luma, w, h, px - 1, py)) * 0.5;
      const gy =
        (sampleBilinear(luma, w, h, px, py + 1) - sampleBilinear(luma, w, h, px, py - 1)) * 0.5;
      if (gx * gx + gy * gy < 4) continue;
      const wt = Math.exp(-(dx * dx + dy * dy) * invTwoSigma2);
      const dot = gx * dx + gy * dy;
      a00 += wt * gx * gx;
      a01 += wt * gx * gy;
      a11 += wt * gy * gy;
      b0 += wt * gx * dot;
      b1 += wt * gy * dot;
    }
  }

  const det = a00 * a11 - a01 * a01;
  const trace = a00 + a11;
  if (!Number.isFinite(det) || !Number.isFinite(trace) || trace < 1e-3 || det < 1e-3) {
    return corner;
  }
  if (det < 0.008 * trace * trace) return corner;

  const shiftX = (a11 * b0 - a01 * b1) / det;
  const shiftY = (-a01 * b0 + a00 * b1) / det;
  if (!Number.isFinite(shiftX) || !Number.isFinite(shiftY)) return corner;
  const mag = Math.hypot(shiftX, shiftY);
  if (!Number.isFinite(mag) || mag > maxShiftPx) return corner;

  const rx = Math.max(0, Math.min(w - 1, cx + shiftX));
  const ry = Math.max(0, Math.min(h - 1, cy + shiftY));
  return Number.isFinite(rx) && Number.isFinite(ry) ? { x: rx, y: ry } : corner;
}

function decodeMarkerQuad(
  luma: Uint8Array,
  w: number,
  h: number,
  quad: [Point2D, Point2D, Point2D, Point2D],
  allowMirrored = false,
): DetectedMarker | null {
  const H = fastQuadHomography(quad);
  if (!H) return null;

  const cells = new Float32Array(36);
  // Tighter cell-core subsampling resists white OLED/LCD screen blooming across cell borders
  const sub = [0.38, 0.50, 0.62];

  for (let r = 0; r < 6; r++) {
    for (let c = 0; c < 6; c++) {
      let sum = 0;
      for (const dy of sub) {
        const v = (r + dy) / 6;
        for (const dx of sub) {
          const u = (c + dx) / 6;
          const denom = H[6] * u + H[7] * v + H[8];
          if (Math.abs(denom) < 1e-6) return null;
          const px = (H[0] * u + H[1] * v + H[2]) / denom;
          const py = (H[3] * u + H[4] * v + H[5]) / denom;
          if (px < 0 || px >= w - 1 || py < 0 || py >= h - 1) return null;
          sum += sampleBilinear(luma, w, h, px, py);
        }
      }
      cells[r * 6 + c] = sum / 9;
    }
  }

  // Otsu threshold across all 36 cells
  const sorted = Float32Array.from(cells).sort();
  const minV = sorted[0], maxV = sorted[35];
  if (maxV - minV < 9) return null;

  let bestThresh = 0.5 * (minV + maxV);
  let bestVar = -1;
  for (let i = 1; i < 35; i++) {
    const t = 0.5 * (sorted[i] + sorted[i + 1]);
    let n0 = 0, s0 = 0, n1 = 0, s1 = 0;
    for (let k = 0; k < 36; k++) {
      if (cells[k] < t) { n0++; s0 += cells[k]; }
      else { n1++; s1 += cells[k]; }
    }
    if (n0 === 0 || n1 === 0) continue;
    const m0 = s0 / n0, m1 = s1 / n1;
    const between = n0 * n1 * (m0 - m1) * (m0 - m1);
    if (between > bestVar) {
      bestVar = between;
      bestThresh = t;
    }
  }

  // Compute quad aspect ratio to relax border sampling strictly on steep oblique quads
  let minSide = Infinity;
  let maxSide = 0;
  for (let i = 0; i < 4; i++) {
    const a = quad[i], b = quad[(i + 1) % 4];
    const s = Math.hypot(b.x - a.x, b.y - a.y);
    if (s < minSide) minSide = s;
    if (s > maxSide) maxSide = s;
  }
  const quadAspect = minSide > 1e-6 ? maxSide / minSide : Infinity;

  // Verify black border (20 outer cells)
  let darkBorder = 0;
  for (let r = 0; r < 6; r++) {
    for (let c = 0; c < 6; c++) {
      if (r === 0 || r === 5 || c === 0 || c === 5) {
        if (cells[r * 6 + c] < bestThresh) darkBorder++;
      }
    }
  }
  const minDarkBorder = quadAspect > 2.4 ? 15 : 17;
  if (darkBorder < minDarkBorder) return null;

  // Read inner 4x4 bit matrix (1 = dark/black, 0 = bright/white; true markers have weight 8)
  const bits = new Array<number>(16);
  let innerDark = 0;
  for (let r = 0; r < 4; r++) {
    for (let c = 0; c < 4; c++) {
      const bit = cells[(r + 1) * 6 + (c + 1)] < bestThresh ? 1 : 0;
      bits[r * 4 + c] = bit;
      innerDark += bit;
    }
  }
  if (innerDark < 5 || innerDark > 11) return null;

  const maxHamming = darkBorder >= 18 ? 2 : 1;
  let bestEntry: { id: MarkerId; rot: number; hamming: number } | null = null;
  let secondBestDist = Infinity;
  for (const cand of ROTATED_DICTIONARY) {
    let dist = 0;
    for (let i = 0; i < 16; i++) {
      if (bits[i] !== cand.bits[i]) dist++;
    }
    if (!bestEntry || dist < bestEntry.hamming) {
      if (bestEntry) secondBestDist = Math.min(secondBestDist, bestEntry.hamming);
      bestEntry = { id: cand.id, rot: cand.rot, hamming: dist };
    } else if (dist < secondBestDist) {
      secondBestDist = dist;
    }
  }
  const unmirroredTie = bestEntry !== null && bestEntry.hamming <= maxHamming && bestEntry.hamming >= secondBestDist;
  if (bestEntry && (bestEntry.hamming > maxHamming || bestEntry.hamming >= secondBestDist)) {
    bestEntry = null;
  }

  let mirrored = false;
  if (!bestEntry && !unmirroredTie && allowMirrored) {
    const mirroredBits = new Array<number>(16);
    for (let r = 0; r < 4; r++) {
      for (let c = 0; c < 4; c++) {
        mirroredBits[r * 4 + c] = bits[r * 4 + (3 - c)];
      }
    }
    let mirroredBest: { id: MarkerId; rot: number; hamming: number } | null = null;
    let mirroredSecondBest = Infinity;
    for (const cand of ROTATED_DICTIONARY) {
      let dist = 0;
      for (let i = 0; i < 16; i++) {
        if (mirroredBits[i] !== cand.bits[i]) dist++;
      }
      if (!mirroredBest || dist < mirroredBest.hamming) {
        if (mirroredBest) mirroredSecondBest = Math.min(mirroredSecondBest, mirroredBest.hamming);
        mirroredBest = { id: cand.id, rot: cand.rot, hamming: dist };
      } else if (dist < mirroredSecondBest) {
        mirroredSecondBest = dist;
      }
    }
    if (mirroredBest && mirroredBest.hamming <= maxHamming && mirroredBest.hamming < mirroredSecondBest) {
      bestEntry = mirroredBest;
      mirrored = true;
    }
  }
  if (!bestEntry) return null;

  const orientedQuad: [Point2D, Point2D, Point2D, Point2D] = mirrored
    ? [quad[1], quad[0], quad[3], quad[2]]
    : quad;
  const sh = bestEntry.rot;
  const maxShiftPx = Math.min(1.6, Math.max(0.65, minSide * 0.22));
  const canonical: [Point2D, Point2D, Point2D, Point2D] = [
    refineCornerSubpixel(luma, w, h, orientedQuad[(0 + sh) % 4], maxShiftPx),
    refineCornerSubpixel(luma, w, h, orientedQuad[(1 + sh) % 4], maxShiftPx),
    refineCornerSubpixel(luma, w, h, orientedQuad[(2 + sh) % 4], maxShiftPx),
    refineCornerSubpixel(luma, w, h, orientedQuad[(3 + sh) % 4], maxShiftPx),
  ];

  let area = 0;
  let cx = 0, cy = 0;
  for (let i = 0; i < 4; i++) {
    const a = canonical[i], b = canonical[(i + 1) % 4];
    area += a.x * b.y - b.x * a.y;
    cx += a.x; cy += a.y;
  }

  return {
    id: bestEntry.id,
    corners: canonical,
    center: { x: cx / 4, y: cy / 4 },
    area: Math.abs(area) * 0.5,
    hamming: bestEntry.hamming,
  };
}

// Reusable scratch buffers to keep GC zero during 30-60 fps detection
let scratchCap = 0;
let scratchLuma = new Uint8Array(0);
let scratchSat = new Uint32Array(0);
let scratchBin = new Uint8Array(0);

/** Detect upright/rotated ID 0 and ID 1 fiducial markers inside an RGBA ImageData frame. */
export function detectMarkers(
  img: ImageData,
  maxPassesOrOptions: number | DetectMarkersOptions = 3,
  opts?: DetectMarkersOptions,
): DetectedMarker[] {
  const options: DetectMarkersOptions =
    typeof maxPassesOrOptions === 'object' && maxPassesOrOptions !== null
      ? maxPassesOrOptions
      : (opts ?? {});
  const maxPasses =
    typeof maxPassesOrOptions === 'number'
      ? maxPassesOrOptions
      : (options.maxPasses ?? 3);
  const allowMirrored = Boolean(options.allowMirrored);

  const { width: w, height: h, data } = img;
  const n = w * h;
  if (n > scratchCap) {
    scratchCap = n;
    scratchLuma = new Uint8Array(n);
    scratchBin = new Uint8Array(n);
    scratchSat = new Uint32Array((w + 1) * (h + 1));
  } else if (scratchSat.length < (w + 1) * (h + 1)) {
    scratchSat = new Uint32Array((w + 1) * (h + 1));
  }

  for (let i = 0, j = 0; i < n; i++, j += 4) {
    scratchLuma[i] = (77 * data[j] + 150 * data[j + 1] + 29 * data[j + 2]) >> 8;
  }

  computeIntegralImage(scratchLuma, w, h, scratchSat);

  const byId = new Map<MarkerId, DetectedMarker>();
  const minDim = Math.min(w, h);
  const passes: [number, number][] = [
    // Pass 1: Balanced adaptive threshold
    [Math.max(8, Math.min(26, Math.round(minDim / 22))), minDim > 200 ? 5 : 3],
    // Pass 2: Wide-window anti-bloom pass (recovers thin bloomed borders on bright phone displays)
    [Math.max(14, Math.min(34, Math.round(minDim / 14))), 2],
    // Pass 3: Tight-window anti-glare pass (recovers markers across diagonal specular screen glare)
    [6, 11],
  ];

  const passLimit = Math.min(passes.length, Math.max(1, maxPasses));
  for (let pi = 0; pi < passLimit; pi++) {
    const [rad, cBias] = passes[pi];
    thresholdFromIntegral(scratchLuma, w, h, scratchSat, scratchBin, rad, cBias);
    forEachOuterContourFlat(scratchBin, w, h, (xs, ys, ptCount) => {
      const quad = contourToQuadFlat(xs, ys, ptCount);
      if (!quad) return;
      const det = decodeMarkerQuad(scratchLuma, w, h, quad, allowMirrored);
      if (!det) return;
      const prev = byId.get(det.id);
      if (!prev || det.hamming < prev.hamming || (det.hamming === prev.hamming && det.area > prev.area)) {
        byId.set(det.id, det);
      }
    });
    if (byId.size >= 2) break;
  }

  return Array.from(byId.values()).sort((a, b) => a.id - b.id);
}

/* --------------------------------------------------- Coplanar 6-DoF Pose PnP */

function norm3(v: [number, number, number]): [number, number, number] {
  const l = Math.hypot(v[0], v[1], v[2]) || 1;
  return [v[0] / l, v[1] / l, v[2] / l];
}

function cross3(a: [number, number, number], b: [number, number, number]): [number, number, number] {
  return [
    a[1] * b[2] - a[2] * b[1],
    a[2] * b[0] - a[0] * b[2],
    a[0] * b[1] - a[1] * b[0],
  ];
}

function undistortCornerToNorm(
  px: Point2D,
  fx: number,
  fy: number,
  cx: number,
  cy: number,
  k1: number,
  k2: number,
  p1: number,
  p2: number,
  k3: number,
): Point2D {
  const xd = (px.x - cx) / fx;
  const yd = (px.y - cy) / fy;
  if (k1 === 0 && k2 === 0 && p1 === 0 && p2 === 0 && k3 === 0) {
    return { x: xd, y: yd };
  }
  let x = xd;
  let y = yd;
  for (let i = 0; i < 10; i++) {
    const r2 = x * x + y * y;
    const r4 = r2 * r2;
    const r6 = r4 * r2;
    const rad = 1 + k1 * r2 + k2 * r4 + k3 * r6;
    const xy2 = 2 * x * y;
    const rx = x * rad + p1 * xy2 + p2 * (r2 + 2 * x * x) - xd;
    const ry = y * rad + p1 * (r2 + 2 * y * y) + p2 * xy2 - yd;
    if (rx * rx + ry * ry < 1e-18) break;
    const dRad = k1 + 2 * k2 * r2 + 3 * k3 * r4;
    const j00 = rad + 2 * x * x * dRad + 2 * p1 * y + 6 * p2 * x;
    const j01 = 2 * x * y * dRad + 2 * p1 * x + 2 * p2 * y;
    const j11 = rad + 2 * y * y * dRad + 6 * p1 * y + 2 * p2 * x;
    const det = j00 * j11 - j01 * j01;
    if (Math.abs(det) < 1e-12) break;
    x -= (j11 * rx - j01 * ry) / det;
    y -= (-j01 * rx + j00 * ry) / det;
  }
  return { x, y };
}

function projectArucoPoint(
  xc: number,
  yc: number,
  zc: number,
  fx: number,
  fy: number,
  cx: number,
  cy: number,
  k1: number,
  k2: number,
  p1: number,
  p2: number,
  k3: number,
): Point2D | null {
  if (!(zc > 1e-5)) return null;
  const xn = xc / zc;
  const yn = yc / zc;
  const r2 = xn * xn + yn * yn;
  const r4 = r2 * r2;
  const r6 = r4 * r2;
  const rad = 1 + k1 * r2 + k2 * r4 + k3 * r6;
  const xy2 = 2 * xn * yn;
  const xd = xn * rad + p1 * xy2 + p2 * (r2 + 2 * xn * xn);
  const yd = yn * rad + p1 * (r2 + 2 * yn * yn) + p2 * xy2;
  return { x: fx * xd + cx, y: fy * yd + cy };
}

function rodriguesAruco(rx: number, ry: number, rz: number): number[] {
  const th = Math.hypot(rx, ry, rz);
  if (th < 1e-10) return [1, -rz, ry, rz, 1, -rx, -ry, rx, 1];
  const kx = rx / th, ky = ry / th, kz = rz / th;
  const c = Math.cos(th), s = Math.sin(th), v = 1 - c;
  return [
    c + kx * kx * v, kx * ky * v - kz * s, kx * kz * v + ky * s,
    ky * kx * v + kz * s, c + ky * ky * v, ky * kz * v - kx * s,
    kz * kx * v - ky * s, kz * ky * v + kx * s, c + kz * kz * v,
  ];
}

function mat3ToRodriguesAruco(R: readonly number[]): [number, number, number] {
  const trace = R[0] + R[4] + R[8];
  const cosTh = Math.max(-1, Math.min(1, (trace - 1) * 0.5));
  const th = Math.acos(cosTh);
  if (th < 1e-8) return [0.5 * (R[7] - R[5]), 0.5 * (R[2] - R[6]), 0.5 * (R[3] - R[1])];
  if (Math.PI - th < 1e-5) {
    let ax = Math.sqrt(Math.max(0, (R[0] + 1) * 0.5));
    let ay = Math.sqrt(Math.max(0, (R[4] + 1) * 0.5));
    let az = Math.sqrt(Math.max(0, (R[8] + 1) * 0.5));
    if (ax >= ay && ax >= az) { ay = (R[1] + R[3]) / (4 * ax); az = (R[2] + R[6]) / (4 * ax); }
    else if (ay >= ax && ay >= az) { ax = (R[1] + R[3]) / (4 * ay); az = (R[5] + R[7]) / (4 * ay); }
    else { ax = (R[2] + R[6]) / (4 * az); ay = (R[5] + R[7]) / (4 * az); }
    const l = Math.hypot(ax, ay, az) || 1;
    return [(ax / l) * th, (ay / l) * th, (az / l) * th];
  }
  const s = th / (2 * Math.sin(th));
  return [(R[7] - R[5]) * s, (R[2] - R[6]) * s, (R[3] - R[1]) * s];
}

function refinePlanarBranchLM(
  srcModel: Point2D[],
  obsPx: Point2D[],
  fx: number,
  fy: number,
  cx: number,
  cy: number,
  k1: number,
  k2: number,
  p1: number,
  p2: number,
  k3: number,
  initR: readonly number[],
  initT: [number, number, number],
): { R: number[]; t: [number, number, number]; rmsPx: number } {
  const rod = mat3ToRodriguesAruco(initR);
  const x = Float64Array.from([rod[0], rod[1], rod[2], initT[0], initT[1], initT[2]]);
  const n = srcModel.length;
  const r0 = new Float64Array(2 * n);
  const rTmp = new Float64Array(2 * n);

  const evalRes = (st: Float64Array, out: Float64Array): number => {
    const R = rodriguesAruco(st[0], st[1], st[2]);
    let sq = 0;
    for (let i = 0; i < n; i++) {
      const X = srcModel[i].x, Y = srcModel[i].y;
      const xc = R[0] * X + R[1] * Y + st[3];
      const yc = R[3] * X + R[4] * Y + st[4];
      const zc = R[6] * X + R[7] * Y + st[5];
      const p = projectArucoPoint(xc, yc, zc, fx, fy, cx, cy, k1, k2, p1, p2, k3);
      const rx = p ? p.x - obsPx[i].x : 1e3;
      const ry = p ? p.y - obsPx[i].y : 1e3;
      out[2 * i] = rx;
      out[2 * i + 1] = ry;
      sq += rx * rx + ry * ry;
    }
    return sq;
  };

  let errSq = evalRes(x, r0);
  let lambda = 1e-3;
  const eps = 1e-5;

  for (let it = 0; it < 16; it++) {
    const J = new Float64Array(2 * n * 6);
    const xPert = Float64Array.from(x);
    for (let p = 0; p < 6; p++) {
      xPert[p] = x[p] + eps;
      evalRes(xPert, rTmp);
      xPert[p] = x[p];
      for (let i = 0; i < 2 * n; i++) J[i * 6 + p] = (rTmp[i] - r0[i]) / eps;
    }
    const H = new Float64Array(36);
    const g = new Float64Array(6);
    for (let i = 0; i < 2 * n; i++) {
      for (let a = 0; a < 6; a++) {
        const ja = J[i * 6 + a];
        g[a] += ja * r0[i];
        for (let b = a; b < 6; b++) H[a * 6 + b] += ja * J[i * 6 + b];
      }
    }
    for (let a = 0; a < 6; a++) {
      for (let b = 0; b < a; b++) H[a * 6 + b] = H[b * 6 + a];
      H[a * 6 + a] += lambda * Math.max(H[a * 6 + a], 1e-5);
    }
    const negG = new Float64Array(6);
    for (let a = 0; a < 6; a++) negG[a] = -g[a];
    const delta = solveLinearSystem(H, negG, 6);
    if (!delta) { lambda *= 10; continue; }
    const next = Float64Array.from(x);
    let stepSq = 0;
    for (let p = 0; p < 6; p++) { next[p] += delta[p]; stepSq += delta[p] * delta[p]; }
    if (next[5] < 0.02) next[5] = 0.02;
    const nextSq = evalRes(next, rTmp);
    if (nextSq < errSq) {
      x.set(next);
      r0.set(rTmp);
      const rel = Math.abs(errSq - nextSq) / Math.max(1e-12, errSq);
      errSq = nextSq;
      lambda = Math.max(1e-7, lambda * 0.3);
      if (rel < 1e-9 || stepSq < 1e-13) break;
    } else {
      lambda = Math.min(1e6, lambda * 5);
    }
  }

  return {
    R: rodriguesAruco(x[0], x[1], x[2]),
    t: [x[3], x[4], x[5]],
    rmsPx: Math.sqrt(errSq / n),
  };
}

/**
 * Estimate 3D pose of the phone screen center from 1 or 2 detected markers.
 * Uses calibrated CameraIntrinsics (and distortion) + independently calibrated
 * markerSizeM / markerSpacingM whenever provided, and scores both planar PnP ambiguity branches.
 */
export function estimatePhonePose(
  markers: DetectedMarker[],
  width: number,
  height: number,
  baselineM = DUAL_MARKER_BASELINE_M,
  sizeM = DUAL_MARKER_SIZE_M,
  intrinsicsOrOptions?: ArucoCameraIntrinsicsLike | EstimatePhonePoseOptions | null
): OpticalPose | null {
  if (!markers.length) return null;

  const isOpts =
    intrinsicsOrOptions != null &&
    ('intrinsics' in intrinsicsOrOptions ||
      'markerSizeM' in intrinsicsOrOptions ||
      'markerSpacingM' in intrinsicsOrOptions ||
      'prevRotRel' in intrinsicsOrOptions ||
      'imuGravityCam' in intrinsicsOrOptions);
  const opts: EstimatePhonePoseOptions = isOpts
    ? (intrinsicsOrOptions as EstimatePhonePoseOptions)
    : { intrinsics: (intrinsicsOrOptions as ArucoCameraIntrinsicsLike | null | undefined) ?? null };

  const intr = opts.intrinsics ?? null;
  const fx = intr?.fx ?? 0.92 * width;
  const fy = intr?.fy ?? fx;
  const cx = intr?.cx ?? width * 0.5;
  const cy = intr?.cy ?? height * 0.5;
  const k1 = intr?.k1 ?? 0;
  const k2 = intr?.k2 ?? 0;
  const p1 = intr?.p1 ?? 0;
  const p2 = intr?.p2 ?? 0;
  const k3 = intr?.k3 ?? 0;

  const effSizeM = opts.markerSizeM ?? sizeM;
  const effBaselineM = opts.markerSpacingM ?? baselineM;
  const halfS = effSizeM * 0.5;
  const halfB = effBaselineM * 0.5;

  const srcModel: Point2D[] = [];
  const obsPx: Point2D[] = [];
  const dstNorm: Point2D[] = [];

  for (const m of markers) {
    const cyModel = m.id === 0 ? halfB : -halfB;
    // Canonical corner coordinates in Phone-Center coordinates (+X right, +Y up, +Z out of screen)
    const modelCorners: [Point2D, Point2D, Point2D, Point2D] = [
      { x: -halfS, y: cyModel + halfS }, // TL
      { x:  halfS, y: cyModel + halfS }, // TR
      { x:  halfS, y: cyModel - halfS }, // BR
      { x: -halfS, y: cyModel - halfS }, // BL
    ];
    for (let i = 0; i < 4; i++) {
      srcModel.push(modelCorners[i]);
      obsPx.push(m.corners[i]);
      dstNorm.push(undistortCornerToNorm(m.corners[i], fx, fy, cx, cy, k1, k2, p1, p2, k3));
    }
  }

  const H = computeHomography(srcModel, dstNorm);
  if (!H) return null;

  const sign = H[8] < 0 ? -1 : 1;
  const h1: [number, number, number] = [sign * H[0], sign * H[3], sign * H[6]];
  const h2: [number, number, number] = [sign * H[1], sign * H[4], sign * H[7]];
  const h3: [number, number, number] = [sign * H[2], sign * H[5], sign * H[8]];

  const n1 = Math.hypot(h1[0], h1[1], h1[2]);
  const n2 = Math.hypot(h2[0], h2[1], h2[2]);
  if (n1 < 1e-8 || n2 < 1e-8) return null;
  const lambda = 2 / (n1 + n2);

  const tzInit = h3[2] * lambda;
  if (!(tzInit > 0.04 && tzInit < 6.0)) return null;
  const tInit: [number, number, number] = [h3[0] * lambda, h3[1] * lambda, tzInit];

  const a: [number, number, number] = [h1[0] / n1, h1[1] / n1, h1[2] / n1];
  const b: [number, number, number] = [h2[0] / n2, h2[1] / n2, h2[2] / n2];
  const u = norm3([a[0] + b[0], a[1] + b[1], a[2] + b[2]]);
  const v = norm3([a[0] - b[0], a[1] - b[1], a[2] - b[2]]);
  const r1A: [number, number, number] = [
    (u[0] + v[0]) * Math.SQRT1_2,
    (u[1] + v[1]) * Math.SQRT1_2,
    (u[2] + v[2]) * Math.SQRT1_2,
  ];
  const r2A: [number, number, number] = [
    (u[0] - v[0]) * Math.SQRT1_2,
    (u[1] - v[1]) * Math.SQRT1_2,
    (u[2] - v[2]) * Math.SQRT1_2,
  ];
  const r3A = norm3(cross3(r1A, r2A));
  const R_A_init = [
    r1A[0], r2A[0], r3A[0],
    r1A[1], r2A[1], r3A[1],
    r1A[2], r2A[2], r3A[2],
  ];

  // Alternate weak-perspective branch across viewing ray vHat
  const vHat = norm3(tInit);
  const reflectRay = (vec: [number, number, number]): [number, number, number] => {
    const d = vec[0] * vHat[0] + vec[1] * vHat[1] + vec[2] * vHat[2];
    return [vec[0] - 2 * d * vHat[0], vec[1] - 2 * d * vHat[1], vec[2] - 2 * d * vHat[2]];
  };
  const r1B = reflectRay(r1A);
  const r2B = reflectRay(r2A);
  const negR3B = reflectRay(r3A);
  const r3B: [number, number, number] = [-negR3B[0], -negR3B[1], -negR3B[2]];
  const R_B_init = [
    r1B[0], r2B[0], r3B[0],
    r1B[1], r2B[1], r3B[1],
    r1B[2], r2B[2], r3B[2],
  ];

  const refA = refinePlanarBranchLM(srcModel, obsPx, fx, fy, cx, cy, k1, k2, p1, p2, k3, R_A_init, tInit);
  const refB = refinePlanarBranchLM(srcModel, obsPx, fx, fy, cx, cy, k1, k2, p1, p2, k3, R_B_init, tInit);

  const scoreBranch = (branch: { R: number[]; t: [number, number, number]; rmsPx: number }) => {
    const R = branch.R;
    const t = branch.t;
    const rotRel = [
       R[0],  R[1],  R[2],
      -R[3], -R[4], -R[5],
      -R[6], -R[7], -R[8],
    ];
    const vh = norm3(t);
    const r3: [number, number, number] = [R[2], R[5], R[8]];
    const facing = -(r3[0] * vh[0] + r3[1] * vh[1] + r3[2] * vh[2]);
    let cost = (t[2] > 0.04 && t[2] < 6.0 && facing > 0.05) ? Math.pow(branch.rmsPx / 0.75, 2) : 1e6;

    if (opts.prevRotRel && opts.prevRotRel.length === 9) {
      let tr = 0;
      for (let k = 0; k < 3; k++) {
        for (let j = 0; j < 3; j++) tr += rotRel[k * 3 + j] * opts.prevRotRel[k * 3 + j];
      }
      const angDeg = (Math.acos(Math.max(-1, Math.min(1, (tr - 1) * 0.5))) * 180) / Math.PI;
      cost += 0.65 * Math.pow(angDeg / 18, 2);
    }
    if (opts.prevPos) {
      const pd = Math.hypot(t[0] - opts.prevPos[0], t[1] - opts.prevPos[1], t[2] - opts.prevPos[2]);
      cost += 0.65 * Math.pow(pd / 0.08, 2);
    }
    if (opts.imuGravityCam) {
      // Marker +Y axis is [R[1], R[4], R[7]], upright gravity in marker frame is [0, -1, 0] -> camera [-R[1], -R[4], -R[7]]
      const gCam = norm3(opts.imuGravityCam);
      const predG = norm3([-R[1], -R[4], -R[7]]);
      const angDeg = (Math.acos(Math.max(-1, Math.min(1, predG[0] * gCam[0] + predG[1] * gCam[1] + predG[2] * gCam[2]))) * 180) / Math.PI;
      cost += 0.85 * Math.pow(angDeg / 12, 2);
    }
    return { branch, rotRel, cost, facing };
  };

  const sA = scoreBranch(refA);
  const sB = scoreBranch(refB);
  const chooseA = sA.cost <= sB.cost;
  const chosen = chooseA ? sA : sB;
  const other = chooseA ? sB : sA;

  const rotRel = chosen.rotRel;
  const pos = chosen.branch.t;
  if (!(pos[2] > 0.04 && pos[2] < 6.0 && chosen.facing > 0.05)) return null;

  const RAD2DEG = 180 / Math.PI;
  const sinX = Math.max(-0.999, Math.min(0.999, -rotRel[5]));
  const tilt = Math.asin(sinX) * RAD2DEG;
  const rotate = Math.atan2(rotRel[2], rotRel[8]) * RAD2DEG;
  const rock = Math.atan2(rotRel[3], rotRel[4]) * RAD2DEG;

  const obliqueIncidenceDeg = Math.acos(Math.max(-1, Math.min(1, chosen.facing))) * RAD2DEG;

  return {
    pos,
    rotRel,
    euler: { rotate, tilt, rock },
    markersUsed: markers.length,
    reprojectionRmsPx: chosen.branch.rmsPx,
    branchSelected: chooseA ? 'A' : 'B',
    ambiguityRatio: other.branch.rmsPx / Math.max(1e-6, chosen.branch.rmsPx),
    obliqueIncidenceDeg,
    calibratedIntrinsics: Boolean(intr?.calibrated),
    calibratedGeometry: Boolean(opts.calibratedGeometry),
    markerSizeM: effSizeM,
    markerSpacingM: effBaselineM,
  };
}

/* ---------------------------------------------------------- 1-Euro Filter */

export class OneEuroFilter {
  private minCutoff: number;
  private beta: number;
  private dCutoff: number;
  private xPrev: number | null = null;
  private dxPrev = 0;
  private tPrev = 0;

  constructor(minCutoff = 1.6, beta = 0.04, dCutoff = 1.0) {
    this.minCutoff = minCutoff;
    this.beta = beta;
    this.dCutoff = dCutoff;
  }

  private alpha(cutoff: number, dt: number): number {
    const tau = 1 / (2 * Math.PI * cutoff);
    return 1 / (1 + tau / dt);
  }

  reset(value?: number, tSec?: number): void {
    this.xPrev = value !== undefined ? value : null;
    this.dxPrev = 0;
    this.tPrev = tSec ?? 0;
  }

  filter(x: number, tSec: number): number {
    if (this.xPrev === null) {
      this.xPrev = x;
      this.dxPrev = 0;
      this.tPrev = tSec;
      return x;
    }
    const dt = Math.max(1e-3, Math.min(0.25, tSec - this.tPrev));
    this.tPrev = tSec;

    const dx = (x - this.xPrev) / dt;
    const ad = this.alpha(this.dCutoff, dt);
    const dxHat = ad * dx + (1 - ad) * this.dxPrev;
    this.dxPrev = dxHat;

    const cutoff = this.minCutoff + this.beta * Math.abs(dxHat);
    const a = this.alpha(cutoff, dt);
    const xHat = a * x + (1 - a) * this.xPrev;
    this.xPrev = xHat;
    return xHat;
  }
}
