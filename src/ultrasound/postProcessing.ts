/**
 * Ultrasound receiver thermal noise, log compression, clinical S-curve display LUT,
 * inverse LUT solver, and directional structure-tensor SRI (v4.0).
 * Matches `FS` in `src/display.ts` and `SRI_FS` in `src/usSim.ts`.
 */

function smoothstep(edge0: number, edge1: number, x: number): number {
  const t = Math.min(1, Math.max(0, (x - edge0) / Math.max(edge1 - edge0, 1e-9)));
  return t * t * (3 - 2 * t);
}

/** Depth-dependent receiver thermal noise floor (dB relative to full-scale 0 dB). */
export function receiverThermalNoiseDb(freqMHz: number, depthCm: number, acousticsV5 = false): number {
  const f = Math.max(0.5, freqMHz);
  const d = Math.max(0, depthCm);
  return acousticsV5
    ? -55.5 + Math.min(2.0 * f * 0.13 * d, 9.5)
    : -74.0 + Math.min(2.0 * f * 0.16 * d, 18.0);
}

/**
 * Strictly monotonic (df/dg > 0 on [0, 1]) clinical B-mode grayscale LUT
 * matching `sonoAt()` in `src/display.ts` and `__spStats()` in `src/main.ts`.
 * Eliminates the old v5.7 `loToe` inversion plateau at g≈0.14–0.22 while
 * matching clinical 46 dB dynamic-range contrast (0.016 → 0.992).
 */
export function clinicalGrayscaleLut(gNorm: number): number {
  const g = Math.min(1, Math.max(0, gNorm));
  const lutBase = 0.016;
  const lutMax = 0.992;
  const uPow = Math.pow(g, 1.85);
  const uS = g * g * (3.0 - 2.0 * g);
  const shaped = uPow * 0.54 + uS * 0.46;
  return Math.min(lutMax, Math.max(0, lutBase + shaped * (lutMax - lutBase)));
}

/** Convert linear envelope amplitude to normalized display gray [0, 0.992]. */
export function envelopeToDisplayGray(params: {
  envelope: number;
  freqMHz: number;
  depthCm: number;
  gainDb: number;
  dynamicRangeDb: number;
  elecNoiseOn?: boolean;
  uniformNoise01?: number;
  acousticsV5?: boolean;
}): number {
  const {
    envelope,
    freqMHz,
    depthCm,
    gainDb,
    dynamicRangeDb,
    elecNoiseOn = false,
    uniformNoise01 = 0.5,
    acousticsV5 = false,
  } = params;

  let env = Math.max(0, envelope);
  if (elecNoiseOn) {
    const nDb = receiverThermalNoiseDb(freqMHz, depthCm, acousticsV5);
    const u = Math.max(uniformNoise01, 1e-6);
    const n = Math.pow(10, nDb / 20) * Math.sqrt(-2 * Math.log(u));
    env = Math.hypot(env, n);
  }
  const v5Gain = acousticsV5 ? 10.5 : 0.0;
  const db = 20 * Math.log10(Math.max(env, 1e-7)) + gainDb + v5Gain;
  const g = Math.min(1, Math.max(0, (db + dynamicRangeDb) / Math.max(dynamicRangeDb, 1)));
  return clinicalGrayscaleLut(g);
}

/** Invert normalized display gray [0, 0.992] back to pre-gain dB matching `verify_us_quality.py`. */
export function inverseGrayToDb(gray: number, gainDb: number, dynamicRangeDb: number): number {
  const y = Math.min(0.992, Math.max(0, gray));
  let lo = 0;
  let hi = 1;
  for (let i = 0; i < 32; i++) {
    const mid = 0.5 * (lo + hi);
    if (clinicalGrayscaleLut(mid) < y) lo = mid;
    else hi = mid;
  }
  const g0 = 0.5 * (lo + hi);
  return (g0 - 1.0) * dynamicRangeDb - gainDb;
}

/**
 * Pure TypeScript reference implementation of `SRI_FS`:
 * gradient structure-tensor edge-preserving directional speckle reduction.
 */
export function sriStructureTensorStep(
  envRaw: Float64Array,
  nx: number,
  nz: number,
  dxM: number,
  dzM: number,
  sriStrength = 1.0,
  isConvex = false,
): Float64Array {
  const out = new Float64Array(nx * nz);
  if (sriStrength <= 1e-4) {
    out.set(envRaw);
    return out;
  }
  const aspect = Math.min(4.0, Math.max(0.8, dxM / Math.max(dzM, 1e-6)));
  const jSt = Math.min(3, Math.max(1, Math.round(aspect)));

  const logAt = (ix: number, jy: number): number => {
    const lx = Math.min(nx - 1, Math.max(0, ix));
    const ly = Math.min(nz - 1, Math.max(0, jy));
    return Math.log(Math.max(envRaw[ly * nx + lx], 1e-4));
  };
  const bilerp = (fx: number, fy: number): number => {
    const x = Math.min(nx - 1, Math.max(0, fx));
    const y = Math.min(nz - 1, Math.max(0, fy));
    const x0 = Math.floor(x), y0 = Math.floor(y);
    const x1 = Math.min(nx - 1, x0 + 1), y1 = Math.min(nz - 1, y0 + 1);
    const tx = x - x0, ty = y - y0;
    const v00 = envRaw[y0 * nx + x0], v10 = envRaw[y0 * nx + x1];
    const v01 = envRaw[y1 * nx + x0], v11 = envRaw[y1 * nx + x1];
    return (v00 * (1 - tx) + v10 * tx) * (1 - ty) + (v01 * (1 - tx) + v11 * tx) * ty;
  };

  for (let j = 0; j < nz; j++) {
    for (let i = 0; i < nx; i++) {
      const e0 = envRaw[j * nx + i];
      const l0 = Math.log(Math.max(e0, 1e-4));

      let Jxx = 0, Jxy = 0, Jyy = 0;
      for (const oy of [-1, 1]) {
        for (const ox of [-1, 1]) {
          const px = i + ox;
          const py = j + oy * jSt;
          const gx = 0.5 * (logAt(px + 1, py) - logAt(px - 1, py));
          const gy = 0.5 * (logAt(px, py + jSt) - logAt(px, py - jSt));
          Jxx += gx * gx;
          Jxy += gx * gy;
          Jyy += gy * gy;
        }
      }
      const tr = Jxx + Jyy;
      const df = Jxx - Jyy;
      const disc = Math.sqrt(Math.max(df * df + 4 * Jxy * Jxy, 0));
      const l1 = 0.5 * (tr + disc);
      const l2 = 0.5 * (tr - disc);
      const coh = Math.min(1, Math.max(0, (l1 - l2) / Math.max(l1 + l2, 0.02)));

      let ex = df >= 0 ? disc + df : 2 * Jxy;
      let ey = df >= 0 ? 2 * Jxy : disc - df;
      const elen = Math.hypot(ex, ey);
      if (elen > 1e-5) { ex /= elen; ey /= elen; }
      else { ex = 0; ey = 1; }
      const tx = -ey;
      const ty = ex;

      let acc = e0;
      let wSum = 1;
      for (const k of [-2, -1, 1, 2]) {
        const px = i + k * tx * 0.85;
        const py = j + k * ty * aspect * 0.85;
        const ek = bilerp(px, py);
        const lk = Math.log(Math.max(ek, 1e-4));
        const wRange = Math.exp(-0.5 * Math.pow((lk - l0) / 0.48, 2));
        const wSpat = Math.exp(-0.18 * k * k);
        const w = wRange * wSpat;
        acc += ek * w;
        wSum += w;
      }
      const eFilt = acc / Math.max(wSum, 1e-5);
      const baseW = isConvex ? (0.04 + 0.20 * coh) : (0.08 + 0.32 * coh);
      const sriW = Math.min(0.85, Math.max(0, baseW * sriStrength));
      out[j * nx + i] = e0 * (1 - sriW) + eFilt * sriW;
    }
  }
  return out;
}
