/**
 * Zero-dependency ISO-18004 QR Code SVG generator (Byte mode, ECC Level L, Versions 1..8).
 * Supports URLs up to 192 UTF-8 bytes completely offline (0 network requests).
 */

interface VersionSpec {
  ver: number;
  size: number;
  totalCw: number;
  dataCw: number;
  blocks: number;
  eccPerBlock: number;
  align: number[];
}

// Exact ISO-18004 Table for ECC Level L, Versions 1..8
const SPECS: VersionSpec[] = [
  { ver: 1, size: 21, totalCw: 26,  dataCw: 19,  blocks: 1, eccPerBlock: 7,  align: [] },
  { ver: 2, size: 25, totalCw: 44,  dataCw: 34,  blocks: 1, eccPerBlock: 10, align: [6, 18] },
  { ver: 3, size: 29, totalCw: 70,  dataCw: 55,  blocks: 1, eccPerBlock: 15, align: [6, 22] },
  { ver: 4, size: 33, totalCw: 100, dataCw: 80,  blocks: 1, eccPerBlock: 20, align: [6, 26] },
  { ver: 5, size: 37, totalCw: 134, dataCw: 108, blocks: 1, eccPerBlock: 26, align: [6, 30] },
  { ver: 6, size: 41, totalCw: 172, dataCw: 136, blocks: 2, eccPerBlock: 18, align: [6, 34] },
  { ver: 7, size: 45, totalCw: 196, dataCw: 156, blocks: 2, eccPerBlock: 20, align: [6, 22, 38] },
  { ver: 8, size: 49, totalCw: 242, dataCw: 194, blocks: 2, eccPerBlock: 24, align: [6, 24, 42] },
];

// GF(256) arithmetic with primitive polynomial 0x11D
const GF_EXP = new Uint8Array(512);
const GF_LOG = new Uint8Array(256);
{
  let x = 1;
  for (let i = 0; i < 255; i++) {
    GF_EXP[i] = x;
    GF_LOG[x] = i;
    x <<= 1;
    if (x & 0x100) x ^= 0x11d;
  }
  for (let i = 255; i < 512; i++) GF_EXP[i] = GF_EXP[i - 255];
}

function gfMul(a: number, b: number): number {
  if (a === 0 || b === 0) return 0;
  return GF_EXP[GF_LOG[a] + GF_LOG[b]];
}

function rsGeneratorPoly(degree: number): Uint8Array {
  let gen: number[] = [1];
  for (let i = 0; i < degree; i++) {
    const next = new Array<number>(gen.length + 1).fill(0);
    const factor = GF_EXP[i];
    for (let j = 0; j < gen.length; j++) {
      next[j] ^= gen[j];
      next[j + 1] ^= gfMul(gen[j], factor);
    }
    gen = next;
  }
  return Uint8Array.from(gen);
}

function rsComputeEcc(data: Uint8Array, eccLen: number): Uint8Array {
  const gen = rsGeneratorPoly(eccLen);
  const res = new Uint8Array(eccLen);
  for (let i = 0; i < data.length; i++) {
    const factor = data[i] ^ res[0];
    res.copyWithin(0, 1);
    res[eccLen - 1] = 0;
    for (let j = 0; j < eccLen; j++) {
      res[j] ^= gfMul(gen[j + 1], factor);
    }
  }
  return res;
}

class BitStream {
  bits: number[] = [];
  push(val: number, len: number): void {
    for (let i = len - 1; i >= 0; i--) this.bits.push((val >>> i) & 1);
  }
}

function encodeCodewords(bytes: Uint8Array, spec: VersionSpec): Uint8Array {
  const bs = new BitStream();
  bs.push(0b0100, 4); // Byte mode
  bs.push(bytes.length, 8); // Char count (Versions 1..9 use 8 bits)
  for (const b of bytes) bs.push(b, 8);

  const capBits = spec.dataCw * 8;
  const term = Math.min(4, capBits - bs.bits.length);
  bs.push(0, term);
  while (bs.bits.length % 8 !== 0) bs.bits.push(0);

  const data = new Uint8Array(spec.dataCw);
  const nBytes = bs.bits.length / 8;
  for (let i = 0; i < nBytes; i++) {
    let v = 0;
    for (let k = 0; k < 8; k++) v = (v << 1) | bs.bits[i * 8 + k];
    data[i] = v;
  }
  const pad = [0xec, 0x11];
  for (let i = nBytes; i < spec.dataCw; i++) data[i] = pad[(i - nBytes) & 1];

  const blockDataLen = spec.dataCw / spec.blocks;
  const dataBlocks: Uint8Array[] = [];
  const eccBlocks: Uint8Array[] = [];
  for (let b = 0; b < spec.blocks; b++) {
    const sub = data.subarray(b * blockDataLen, (b + 1) * blockDataLen);
    dataBlocks.push(sub);
    eccBlocks.push(rsComputeEcc(sub, spec.eccPerBlock));
  }

  const out = new Uint8Array(spec.totalCw);
  let p = 0;
  for (let i = 0; i < blockDataLen; i++) {
    for (let b = 0; b < spec.blocks; b++) out[p++] = dataBlocks[b][i];
  }
  for (let i = 0; i < spec.eccPerBlock; i++) {
    for (let b = 0; b < spec.blocks; b++) out[p++] = eccBlocks[b][i];
  }
  return out;
}

function buildMatrix(codewords: Uint8Array, spec: VersionSpec): { size: number; modules: Uint8Array } {
  const N = spec.size;
  const mod = new Uint8Array(N * N); // 1 = dark, 0 = light
  const fn = new Uint8Array(N * N);  // 1 = function/reserved module

  const setFn = (r: number, c: number, dark: boolean) => {
    if (r < 0 || r >= N || c < 0 || c >= N) return;
    mod[r * N + c] = dark ? 1 : 0;
    fn[r * N + c] = 1;
  };

  const placeFinder = (r0: number, c0: number) => {
    for (let dr = -1; dr <= 7; dr++) {
      for (let dc = -1; dc <= 7; dc++) {
        const r = r0 + dr, c = c0 + dc;
        if (r < 0 || r >= N || c < 0 || c >= N) continue;
        const inOuter = dr >= 0 && dr <= 6 && dc >= 0 && dc <= 6;
        const dark =
          inOuter &&
          (dr === 0 || dr === 6 || dc === 0 || dc === 6 || (dr >= 2 && dr <= 4 && dc >= 2 && dc <= 4));
        setFn(r, c, dark);
      }
    }
  };

  placeFinder(0, 0);
  placeFinder(0, N - 7);
  placeFinder(N - 7, 0);

  // Timing patterns
  for (let i = 8; i < N - 8; i++) {
    const dark = (i & 1) === 0;
    setFn(6, i, dark);
    setFn(i, 6, dark);
  }

  // Dark module
  setFn(4 * spec.ver + 9, 8, true);

  // Alignment patterns
  const pos = spec.align;
  for (let ir = 0; ir < pos.length; ir++) {
    for (let ic = 0; ic < pos.length; ic++) {
      if (
        (ir === 0 && ic === 0) ||
        (ir === 0 && ic === pos.length - 1) ||
        (ir === pos.length - 1 && ic === 0)
      ) continue;
      const cr = pos[ir], cc = pos[ic];
      for (let dr = -2; dr <= 2; dr++) {
        for (let dc = -2; dc <= 2; dc++) {
          const dark = Math.max(Math.abs(dr), Math.abs(dc)) !== 1;
          setFn(cr + dr, cc + dc, dark);
        }
      }
    }
  }

  // Reserve format info strips
  for (let i = 0; i < 9; i++) {
    if (i !== 6) {
      fn[8 * N + i] = 1;
      fn[i * N + 8] = 1;
    }
  }
  for (let i = 0; i < 8; i++) {
    fn[8 * N + (N - 1 - i)] = 1;
    if (i < 7) fn[(N - 1 - i) * N + 8] = 1;
  }

  // Version info for V7..V8
  if (spec.ver >= 7) {
    let v = spec.ver;
    let rem = v << 12;
    for (let b = 17; b >= 12; b--) {
      if ((rem >>> b) & 1) rem ^= 0x1f25 << (b - 12);
    }
    const verBits = (v << 12) | rem;
    for (let i = 0; i < 18; i++) {
      const bit = ((verBits >>> i) & 1) === 1;
      const r = Math.floor(i / 3);
      const c = N - 11 + (i % 3);
      setFn(r, c, bit);
      setFn(c, r, bit);
    }
  }

  // Zig-zag data bit placement
  const totalBits = codewords.length * 8;
  let bitIdx = 0;
  let up = true;
  for (let col = N - 1; col >= 1; col -= 2) {
    if (col === 6) col = 5;
    for (let k = 0; k < N; k++) {
      const r = up ? N - 1 - k : k;
      for (let dx = 0; dx < 2; dx++) {
        const c = col - dx;
        if (fn[r * N + c]) continue;
        let bit = 0;
        if (bitIdx < totalBits) {
          const cw = codewords[bitIdx >>> 3];
          bit = (cw >>> (7 - (bitIdx & 7))) & 1;
          bitIdx++;
        }
        mod[r * N + c] = bit;
      }
    }
    up = !up;
  }

  // Evaluate 8 mask patterns and choose lowest penalty
  const maskPred = (m: number, r: number, c: number): boolean => {
    switch (m) {
      case 0: return ((r + c) & 1) === 0;
      case 1: return (r & 1) === 0;
      case 2: return c % 3 === 0;
      case 3: return (r + c) % 3 === 0;
      case 4: return (((r >>> 1) + Math.floor(c / 3)) & 1) === 0;
      case 5: return ((r * c) & 1) + ((r * c) % 3) === 0;
      case 6: return ((((r * c) & 1) + ((r * c) % 3)) & 1) === 0;
      default: return ((((r + c) & 1) + ((r * c) % 3)) & 1) === 0;
    }
  };

  let bestMask = 0;
  let bestPenalty = Infinity;
  let bestGrid = mod;

  for (let m = 0; m < 8; m++) {
    const g = new Uint8Array(mod);
    for (let r = 0; r < N; r++) {
      for (let c = 0; c < N; c++) {
        if (!fn[r * N + c] && maskPred(m, r, c)) g[r * N + c] ^= 1;
      }
    }
    writeFormatInfo(g, N, m);
    const pen = scorePenalty(g, N);
    if (pen < bestPenalty) {
      bestPenalty = pen;
      bestMask = m;
      bestGrid = g;
    }
  }

  writeFormatInfo(bestGrid, N, bestMask);
  return { size: N, modules: bestGrid };
}

function writeFormatInfo(g: Uint8Array, N: number, mask: number): void {
  // ECC Level L = 01
  const data = (0b01 << 3) | (mask & 7);
  let rem = data << 10;
  for (let b = 14; b >= 10; b--) {
    if ((rem >>> b) & 1) rem ^= 0x537 << (b - 10);
  }
  const bits = ((data << 10) | rem) ^ 0x5412;

  for (let i = 0; i <= 5; i++) g[8 * N + i] = (bits >>> (14 - i)) & 1;
  g[8 * N + 7] = (bits >>> 8) & 1;
  g[8 * N + 8] = (bits >>> 7) & 1;
  g[7 * N + 8] = (bits >>> 6) & 1;
  for (let i = 9; i <= 14; i++) g[(14 - i) * N + 8] = (bits >>> (14 - i)) & 1;

  for (let i = 0; i <= 6; i++) g[(N - 1 - i) * N + 8] = (bits >>> (14 - i)) & 1;
  for (let i = 7; i <= 14; i++) g[8 * N + (N - 15 + i)] = (bits >>> (14 - i)) & 1;
}

function scorePenalty(g: Uint8Array, N: number): number {
  let pen = 0;
  let darkCount = 0;
  // N1: horizontal and vertical runs >= 5
  for (let r = 0; r < N; r++) {
    let runColor = g[r * N], runLen = 1;
    let cRunColor = g[r], cRunLen = 1;
    for (let k = 1; k < N; k++) {
      const hr = g[r * N + k];
      if (hr === runColor) runLen++;
      else { if (runLen >= 5) pen += 3 + (runLen - 5); runColor = hr; runLen = 1; }
      const vr = g[k * N + r];
      if (vr === cRunColor) cRunLen++;
      else { if (cRunLen >= 5) pen += 3 + (cRunLen - 5); cRunColor = vr; cRunLen = 1; }
    }
    if (runLen >= 5) pen += 3 + (runLen - 5);
    if (cRunLen >= 5) pen += 3 + (cRunLen - 5);
    for (let c = 0; c < N; c++) darkCount += g[r * N + c];
  }
  // N2: 2x2 same-color blocks
  for (let r = 0; r < N - 1; r++) {
    for (let c = 0; c < N - 1; c++) {
      const v = g[r * N + c];
      if (v === g[r * N + c + 1] && v === g[(r + 1) * N + c] && v === g[(r + 1) * N + c + 1]) pen += 3;
    }
  }
  // N4: dark ratio balance
  const pct = (darkCount * 100) / (N * N);
  pen += Math.floor(Math.abs(pct - 50) / 5) * 10;
  return pen;
}

/** Generate an offline QR code SVG (ECC Level L) for URLs/strings up to 192 UTF-8 bytes. */
export function renderQRCodeSVG(text: string, sizePx = 168): string {
  const bytes = new TextEncoder().encode(text);
  const spec = SPECS.find((s) => bytes.length <= s.dataCw - 2);
  if (!spec) {
    return `<svg xmlns="http://www.w3.org/2000/svg" width="${sizePx}" height="${sizePx}" viewBox="0 0 100 100"><rect width="100" height="100" fill="#ffffff"/><text x="50" y="50" font-size="9" text-anchor="middle" fill="#111">URL too long</text></svg>`;
  }

  const cw = encodeCodewords(bytes, spec);
  const { size: N, modules } = buildMatrix(cw, spec);
  const qz = 3;
  const total = N + qz * 2;
  const rects: string[] = [];

  // Run-length horizontal compression keeps SVG compact
  for (let r = 0; r < N; r++) {
    let c = 0;
    while (c < N) {
      if (modules[r * N + c] === 0) { c++; continue; }
      let c1 = c + 1;
      while (c1 < N && modules[r * N + c1] === 1) c1++;
      rects.push(`<rect x="${c + qz}" y="${r + qz}" width="${c1 - c}" height="1"/>`);
      c = c1;
    }
  }

  return `<svg xmlns="http://www.w3.org/2000/svg" width="${sizePx}" height="${sizePx}" viewBox="0 0 ${total} ${total}" shape-rendering="crispEdges"><rect width="${total}" height="${total}" fill="#ffffff"/><g fill="#000000">${rects.join('')}</g></svg>`;
}
