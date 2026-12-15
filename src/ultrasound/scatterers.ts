/**
 * Pure TypeScript 3D tissue-locked complex scatterer math & speckle statistics (v4.0).
 * Mirrors the GLSL `pcg3d`, `hash3`, and `cnoise3` field equations in `src/usSim.ts`
 * so Rayleigh/Rician SNR, cell autocorrelation size, and probe-shift continuity can
 * be verified deterministically in Node without WebGL.
 */

export const THEORETICAL_RAYLEIGH_SNR = Math.sqrt(Math.PI / (4 - Math.PI)); // ~1.91305838
export const THEORETICAL_RAYLEIGH_SKEWNESS =
  (2 * Math.sqrt(Math.PI) * (Math.PI - 3)) / Math.pow(4 - Math.PI, 1.5); // ~0.63111066

export function pcg3d(vx: number, vy: number, vz: number): [number, number, number] {
  let x = vx >>> 0;
  let y = vy >>> 0;
  let z = vz >>> 0;

  x = (Math.imul(x, 1664525) + 1013904223) >>> 0;
  y = (Math.imul(y, 1664525) + 1013904223) >>> 0;
  z = (Math.imul(z, 1664525) + 1013904223) >>> 0;

  x = (x + Math.imul(y, z)) >>> 0;
  y = (y + Math.imul(z, x)) >>> 0;
  z = (z + Math.imul(x, y)) >>> 0;

  x = (x ^ (x >>> 16)) >>> 0;
  y = (y ^ (y >>> 16)) >>> 0;
  z = (z ^ (z >>> 16)) >>> 0;

  x = (x + Math.imul(y, z)) >>> 0;
  y = (y + Math.imul(z, x)) >>> 0;
  z = (z + Math.imul(x, y)) >>> 0;

  return [x, y, z];
}

const INV_UINT32_MAX = 1 / 4294967295;
const HASH_SHIFT = 1 << 20;

export function hash3(x: number, y: number, z: number): [number, number, number] {
  const ix = (Math.floor(x) + HASH_SHIFT) >>> 0;
  const iy = (Math.floor(y) + HASH_SHIFT) >>> 0;
  const iz = (Math.floor(z) + HASH_SHIFT) >>> 0;
  const [hx, hy, hz] = pcg3d(ix, iy, iz);
  return [hx * INV_UINT32_MAX, hy * INV_UINT32_MAX, hz * INV_UINT32_MAX];
}

/** Continuous 3D complex white noise with trilinear corner blend and RMS variance normalization. */
export function cnoise3(
  px: number,
  py: number,
  pz: number,
  steerRad = 0,
  seedOffset = 0,
): [number, number] {
  const ix = Math.floor(px);
  const iy = Math.floor(py);
  const iz = Math.floor(pz);
  const fx = px - ix;
  const fy = py - iy;
  const fz = pz - iz;

  const w0x = 1 - fx, w1x = fx;
  const w0y = 1 - fy, w1y = fy;
  const w0z = 1 - fz, w1z = fz;

  let accX = 0;
  let accY = 0;
  const baseZ = iz + HASH_SHIFT + (seedOffset | 0) * 131;
  const baseY = iy + HASH_SHIFT + (seedOffset | 0) * 37;
  const baseX = ix + HASH_SHIFT + (seedOffset | 0) * 17;

  for (let dz = 0; dz <= 1; dz++) {
    const wz = dz === 0 ? w0z : w1z;
    for (let dy = 0; dy <= 1; dy++) {
      const wyz = wz * (dy === 0 ? w0y : w1y);
      for (let dx = 0; dx <= 1; dx++) {
        const wt = wyz * (dx === 0 ? w0x : w1x);
        const [rx, ry, rz] = pcg3d((baseX + dx) >>> 0, (baseY + dy) >>> 0, (baseZ + dz) >>> 0);
        const cx = (rx * INV_UINT32_MAX) * 2 - 1;
        const cy = (ry * INV_UINT32_MAX) * 2 - 1;
        const ang = (rz * INV_UINT32_MAX - 0.5) * 54.0 * steerRad;
        const ca = Math.cos(ang);
        const sa = Math.sin(ang);
        accX += (cx * ca - cy * sa) * wt;
        accY += (cx * sa + cy * ca) * wt;
      }
    }
  }

  const varNorm = (w0x * w0x + w1x * w1x) * (w0y * w0y + w1y * w1y) * (w0z * w0z + w1z * w1z);
  const norm = Math.sqrt(Math.max(varNorm, 1e-4));
  const scale = 1.7320508 / norm;
  return [accX * scale, accY * scale];
}

export function latticeCorrelationNorm(dxMm: number, drMm: number, scatCellMm: number): number {
  return Math.sqrt(
    Math.max(1.0, (0.67 * scatCellMm) / Math.max(dxMm, 1e-3)) *
    Math.max(1.0, (0.67 * scatCellMm) / Math.max(drMm, 1e-3)),
  );
}

export interface SpeckleStats {
  count: number;
  mean: number;
  std: number;
  snr: number;
  cv: number;
  skewness: number;
  p25: number;
  p50: number;
  p75: number;
  p95: number;
}

export function computeSpeckleStats(values: ArrayLike<number>): SpeckleStats {
  const n = values.length;
  if (n === 0) {
    return { count: 0, mean: 0, std: 0, snr: 0, cv: 0, skewness: 0, p25: 0, p50: 0, p75: 0, p95: 0 };
  }
  let sum = 0;
  for (let i = 0; i < n; i++) sum += values[i];
  const mean = sum / n;

  let m2 = 0;
  let m3 = 0;
  for (let i = 0; i < n; i++) {
    const d = values[i] - mean;
    const d2 = d * d;
    m2 += d2;
    m3 += d2 * d;
  }
  const variance = m2 / n;
  const std = Math.sqrt(Math.max(0, variance));
  const snr = std > 1e-12 ? mean / std : 0;
  const cv = mean > 1e-12 ? std / mean : 0;
  const skewness = std > 1e-12 ? (m3 / n) / (std * std * std) : 0;

  const sorted = Float64Array.from(values);
  sorted.sort();
  const q = (f: number) => sorted[Math.min(n - 1, Math.max(0, Math.floor(f * (n - 1))))];

  return {
    count: n,
    mean,
    std,
    snr,
    cv,
    skewness,
    p25: q(0.25),
    p50: q(0.50),
    p75: q(0.75),
    p95: q(0.95),
  };
}

/**
 * Convolve a 2D complex scatterer lattice with separable lateral + axial Gaussian PSF
 * matching `LATERAL_FS` + `AXIAL_FS` energy normalization and return envelope magnitudes.
 */
export function evaluateHomogeneousSpeckleField(params: {
  nx: number;
  nz: number;
  dxMm: number;
  dzMm: number;
  scatCellMm: number;
  sigmaLatMm: number;
  sigmaAxMm: number;
  baseAmp: number;
  coherentSpec?: number;
  steerRad?: number;
  seedOffset?: number;
  offsetMm?: [number, number, number];
}): { real: Float64Array; imag: Float64Array; env: Float64Array } {
  const {
    nx, nz, dxMm, dzMm, scatCellMm, sigmaLatMm, sigmaAxMm, baseAmp,
    coherentSpec = 0, steerRad = 0, seedOffset = 0, offsetMm = [10, 20, 30],
  } = params;

  const corrNorm = latticeCorrelationNorm(dxMm, dzMm, scatCellMm);
  const invCell = 1 / Math.max(scatCellMm, 1e-4);
  const rawRe = new Float64Array(nx * nz);
  const rawIm = new Float64Array(nx * nz);

  for (let j = 0; j < nz; j++) {
    const zMm = offsetMm[1] + j * dzMm;
    for (let i = 0; i < nx; i++) {
      const xMm = offsetMm[0] + i * dxMm;
      const [cx, cy] = cnoise3(xMm * invCell, zMm * invCell, offsetMm[2] * invCell, steerRad, seedOffset);
      const idx = j * nx + i;
      rawRe[idx] = (cx / corrNorm) * baseAmp;
      rawIm[idx] = (cy / corrNorm) * baseAmp;
    }
  }

  // Lateral pass (L2 variance preserving)
  const sl = Math.max(sigmaLatMm / dxMm, 0.35);
  const tapsL = Math.min(Math.ceil(3 * sl), 24);
  const inv2sL2 = -0.5 / (sl * sl);
  const latRe = new Float64Array(nx * nz);
  const latIm = new Float64Array(nx * nz);
  for (let j = 0; j < nz; j++) {
    for (let i = 0; i < nx; i++) {
      let ar = 0, ai = 0, w2 = 0;
      const k0 = Math.max(-tapsL, -i);
      const k1 = Math.min(tapsL, nx - 1 - i);
      for (let k = k0; k <= k1; k++) {
        const w = Math.exp(k * k * inv2sL2);
        const idx = j * nx + (i + k);
        ar += rawRe[idx] * w;
        ai += rawIm[idx] * w;
        w2 += w * w;
      }
      const norm = 1 / Math.sqrt(Math.max(w2, 1e-12));
      const outIdx = j * nx + i;
      latRe[outIdx] = ar * norm;
      latIm[outIdx] = ai * norm;
    }
  }

  // Axial pass (L2 variance preserving)
  const sz = Math.max(sigmaAxMm / dzMm, 0.45);
  const tapsZ = Math.min(Math.ceil(3 * sz), 40);
  const inv2sZ2 = -0.5 / (sz * sz);
  const real = new Float64Array(nx * nz);
  const imag = new Float64Array(nx * nz);
  const env = new Float64Array(nx * nz);

  for (let j = 0; j < nz; j++) {
    const k0 = Math.max(-tapsZ, -j);
    const k1 = Math.min(tapsZ, nz - 1 - j);
    for (let i = 0; i < nx; i++) {
      let ar = 0, ai = 0, w2 = 0;
      for (let k = k0; k <= k1; k++) {
        const w = Math.exp(k * k * inv2sZ2);
        const idx = (j + k) * nx + i;
        ar += latRe[idx] * w;
        ai += latIm[idx] * w;
        w2 += w * w;
      }
      const norm = 1 / Math.sqrt(Math.max(w2, 1e-12));
      const outIdx = j * nx + i;
      const re = ar * norm + coherentSpec;
      const im = ai * norm;
      real[outIdx] = re;
      imag[outIdx] = im;
      env[outIdx] = Math.hypot(re, im);
    }
  }

  return { real, imag, env };
}

/** Estimate lateral and axial speckle cell FWHM (mm) via normalized 2D autocovariance. */
export function estimateSpeckleAutocorrelationSize(
  env: ArrayLike<number>,
  nx: number,
  nz: number,
  dxMm: number,
  dzMm: number,
  marginX = 12,
  marginZ = 16,
): { lateralFwhmMm: number; axialFwhmMm: number; aspectRatio: number } {
  const x0 = Math.min(marginX, Math.floor(nx / 4));
  const x1 = nx - x0;
  const z0 = Math.min(marginZ, Math.floor(nz / 4));
  const z1 = nz - z0;

  let sum = 0;
  let cnt = 0;
  for (let j = z0; j < z1; j++) {
    for (let i = x0; i < x1; i++) {
      sum += env[j * nx + i];
      cnt++;
    }
  }
  const mean = sum / Math.max(1, cnt);

  const autocov = (lagX: number, lagZ: number): number => {
    let acc = 0;
    let n = 0;
    for (let j = z0; j < z1 - lagZ; j++) {
      for (let i = x0; i < x1 - lagX; i++) {
        acc += (env[j * nx + i] - mean) * (env[(j + lagZ) * nx + (i + lagX)] - mean);
        n++;
      }
    }
    return n > 0 ? acc / n : 0;
  };

  const c0 = Math.max(autocov(0, 0), 1e-12);

  const measureHalfWidth = (axis: 'x' | 'z', stepMm: number, maxLag: number): number => {
    let prevLag = 0;
    let prevVal = 1.0;
    for (let lag = 1; lag <= maxLag; lag++) {
      const val = autocov(axis === 'x' ? lag : 0, axis === 'z' ? lag : 0) / c0;
      if (val <= 0.5) {
        const frac = (0.5 - prevVal) / Math.min(val - prevVal, -1e-6);
        return 2 * (prevLag + frac) * stepMm;
      }
      prevLag = lag;
      prevVal = val;
    }
    return 2 * maxLag * stepMm;
  };

  const lateralFwhmMm = measureHalfWidth('x', dxMm, Math.min(28, Math.floor((x1 - x0) / 3)));
  const axialFwhmMm = measureHalfWidth('z', dzMm, Math.min(36, Math.floor((z1 - z0) / 3)));
  return {
    lateralFwhmMm,
    axialFwhmMm,
    aspectRatio: lateralFwhmMm / Math.max(axialFwhmMm, 1e-6),
  };
}
