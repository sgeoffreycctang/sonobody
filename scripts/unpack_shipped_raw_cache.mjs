#!/usr/bin/env node
/**
 * Decode shipped Meshopt/quantized GLB pods under public/models/<stem>.glb into
 * standard uncompressed glTF 2.0 binary files at .cache/<stem>_raw.glb for
 * fresh-VM Python geometry/topology/seam/preset QA without requiring a full
 * Blender re-extraction.
 *
 * Reuses Three.js MeshoptDecoder and the buffer-view decoding logic from
 * tests/anatomy/validate_shipped_meshes.mjs. Skips pods whose .cache/*_raw.glb
 * already exists unless --force is passed. Skips body_shell.glb by default.
 *
 * Usage:
 *   node scripts/unpack_shipped_raw_cache.mjs [--force] [--include-body-shell] [stem ...]
 */
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { MeshoptDecoder } from 'three/examples/jsm/libs/meshopt_decoder.module.js';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(__dirname, '..');
const MODELS_DIR = path.join(ROOT, 'public', 'models');
const CACHE_DIR = path.resolve(process.env.SONOBODY_CACHE_DIR || path.join(ROOT, '.cache'));

const DEFAULT_POD_STEMS = [
  'head_face_v1',
  'neck_bp_v1',
  'thorax_abd_v1',
  'spine_pain_v1',
  'hip_v2',
  'lower_limb_v1',
  'upper_limb_v1',
];

const COMPONENT_COUNTS = { SCALAR: 1, VEC2: 2, VEC3: 3, VEC4: 4 };

await MeshoptDecoder.ready;

function decodeGLB(filePath) {
  const buf = fs.readFileSync(filePath);
  const magic = buf.readUInt32LE(0);
  if (magic !== 0x46546c67) throw new Error(`Invalid GLB magic in ${filePath}`);
  const version = buf.readUInt32LE(4);
  if (version !== 2) throw new Error(`Unsupported GLB version ${version} in ${filePath}`);
  const jsonLen = buf.readUInt32LE(12);
  const jsonType = buf.readUInt32LE(16);
  if (jsonType !== 0x4e4f534a) throw new Error(`Missing JSON chunk in ${filePath}`);
  const gltf = JSON.parse(buf.subarray(20, 20 + jsonLen).toString('utf8'));
  const binOff = 20 + jsonLen;
  const binLen = buf.readUInt32LE(binOff);
  const binType = buf.readUInt32LE(binOff + 4);
  if (binType !== 0x004e4942) throw new Error(`Missing BIN chunk in ${filePath}`);
  const bin = buf.subarray(binOff + 8, binOff + 8 + binLen);
  return { gltf, bin };
}

function getBufferViewData(gltf, bin, bvIdx, cache) {
  if (cache.has(bvIdx)) return cache.get(bvIdx);
  const bv = gltf.bufferViews[bvIdx];
  const ext = bv.extensions?.EXT_meshopt_compression;
  let dst;
  if (ext) {
    const srcOff = ext.byteOffset || 0;
    const src = new Uint8Array(bin.buffer, bin.byteOffset + srcOff, ext.byteLength);
    dst = new Uint8Array(ext.count * ext.byteStride);
    MeshoptDecoder.decodeGltfBuffer(
      dst,
      ext.count,
      ext.byteStride,
      src,
      ext.mode,
      ext.filter || 'NONE',
    );
  } else {
    const off = bv.byteOffset || 0;
    dst = new Uint8Array(bin.buffer, bin.byteOffset + off, bv.byteLength);
  }
  cache.set(bvIdx, dst);
  return dst;
}

function readAccessor(gltf, bin, accIdx, bvCache) {
  const acc = gltf.accessors[accIdx];
  if (acc.sparse) throw new Error(`Sparse accessor ${accIdx} is not supported`);
  const data = getBufferViewData(gltf, bin, acc.bufferView, bvCache);
  const bv = gltf.bufferViews[acc.bufferView];
  const stride = bv.extensions?.EXT_meshopt_compression?.byteStride || bv.byteStride || 0;
  const off = acc.byteOffset || 0;
  const cc = COMPONENT_COUNTS[acc.type];
  if (!cc) throw new Error(`Unsupported accessor type ${acc.type}`);
  const dv = new DataView(data.buffer, data.byteOffset, data.byteLength);
  const ct = acc.componentType;
  const total = acc.count * cc;

  let out;
  if (ct === 5126) {
    out = new Float32Array(total);
    const step = stride || cc * 4;
    for (let i = 0; i < acc.count; i++) {
      for (let c = 0; c < cc; c++) out[i * cc + c] = dv.getFloat32(off + i * step + c * 4, true);
    }
  } else if (ct === 5125) {
    out = new Uint32Array(total);
    const step = stride || cc * 4;
    for (let i = 0; i < acc.count; i++) {
      for (let c = 0; c < cc; c++) out[i * cc + c] = dv.getUint32(off + i * step + c * 4, true);
    }
  } else if (ct === 5123) {
    out = new Uint16Array(total);
    const step = stride || cc * 2;
    for (let i = 0; i < acc.count; i++) {
      for (let c = 0; c < cc; c++) out[i * cc + c] = dv.getUint16(off + i * step + c * 2, true);
    }
  } else if (ct === 5122) {
    out = new Int16Array(total);
    const step = stride || cc * 2;
    for (let i = 0; i < acc.count; i++) {
      for (let c = 0; c < cc; c++) out[i * cc + c] = dv.getInt16(off + i * step + c * 2, true);
    }
  } else if (ct === 5121) {
    out = new Uint8Array(total);
    const step = stride || cc;
    for (let i = 0; i < acc.count; i++) {
      for (let c = 0; c < cc; c++) out[i * cc + c] = dv.getUint8(off + i * step + c);
    }
  } else if (ct === 5120) {
    out = new Int8Array(total);
    const step = stride || cc;
    for (let i = 0; i < acc.count; i++) {
      for (let c = 0; c < cc; c++) out[i * cc + c] = dv.getInt8(off + i * step + c);
    }
  } else {
    throw new Error(`Unsupported accessor componentType ${ct}`);
  }
  return { data: out, acc, cc };
}

function toNormalizedFloat32(raw, acc) {
  if (raw instanceof Float32Array) return raw;
  const out = new Float32Array(raw.length);
  if (acc.normalized) {
    const ct = acc.componentType;
    if (ct === 5121) {
      for (let i = 0; i < raw.length; i++) out[i] = raw[i] / 255.0;
    } else if (ct === 5123) {
      for (let i = 0; i < raw.length; i++) out[i] = raw[i] / 65535.0;
    } else if (ct === 5120) {
      for (let i = 0; i < raw.length; i++) out[i] = Math.max(raw[i] / 127.0, -1.0);
    } else if (ct === 5122) {
      for (let i = 0; i < raw.length; i++) out[i] = Math.max(raw[i] / 32767.0, -1.0);
    } else {
      for (let i = 0; i < raw.length; i++) out[i] = raw[i];
    }
  } else {
    for (let i = 0; i < raw.length; i++) out[i] = raw[i];
  }
  return out;
}

function transformVec3(raw, acc, node, isNormal) {
  const src = toNormalizedFloat32(raw, acc);
  const out = new Float32Array(src.length);
  if (node.matrix) {
    const m = node.matrix;
    for (let i = 0; i < src.length; i += 3) {
      const x = src[i], y = src[i + 1], z = src[i + 2];
      let ox = m[0] * x + m[4] * y + m[8] * z + (isNormal ? 0 : m[12]);
      let oy = m[1] * x + m[5] * y + m[9] * z + (isNormal ? 0 : m[13]);
      let oz = m[2] * x + m[6] * y + m[10] * z + (isNormal ? 0 : m[14]);
      if (isNormal) {
        const len = Math.hypot(ox, oy, oz);
        if (len > 1e-8) { ox /= len; oy /= len; oz /= len; }
      }
      out[i] = ox; out[i + 1] = oy; out[i + 2] = oz;
    }
    return out;
  }

  const tx = !isNormal && node.translation ? node.translation[0] : 0;
  const ty = !isNormal && node.translation ? node.translation[1] : 0;
  const tz = !isNormal && node.translation ? node.translation[2] : 0;
  const sx = node.scale ? node.scale[0] : 1;
  const sy = node.scale ? node.scale[1] : 1;
  const sz = node.scale ? node.scale[2] : 1;
  const rot = node.rotation;

  for (let i = 0; i < src.length; i += 3) {
    let x = src[i] * (isNormal ? (sx !== 0 ? 1 / sx : 1) : sx);
    let y = src[i + 1] * (isNormal ? (sy !== 0 ? 1 / sy : 1) : sy);
    let z = src[i + 2] * (isNormal ? (sz !== 0 ? 1 / sz : 1) : sz);
    if (rot) {
      const [qx, qy, qz, qw] = rot;
      const ix = qw * x + qy * z - qz * y;
      const iy = qw * y + qz * x - qx * z;
      const iz = qw * z + qx * y - qy * x;
      const iw = -qx * x - qy * y - qz * z;
      x = ix * qw + iw * -qx + iy * -qz - iz * -qy;
      y = iy * qw + iw * -qy + iz * -qx - ix * -qz;
      z = iz * qw + iw * -qz + ix * -qy - iy * -qx;
    }
    if (isNormal) {
      const len = Math.hypot(x, y, z);
      if (len > 1e-8) { x /= len; y /= len; z /= len; }
      out[i] = x; out[i + 1] = y; out[i + 2] = z;
    } else {
      out[i] = x + tx; out[i + 1] = y + ty; out[i + 2] = z + tz;
    }
  }
  return out;
}

class RawGLBWriter {
  constructor() {
    this.chunks = [];
    this.binLen = 0;
    this.bufferViews = [];
    this.accessors = [];
    this.meshes = [];
    this.nodes = [];
  }

  _appendBufferView(typedArray, target) {
    const pad = (4 - (this.binLen % 4)) % 4;
    if (pad) {
      this.chunks.push(Buffer.alloc(pad));
      this.binLen += pad;
    }
    const bytes = Buffer.from(typedArray.buffer, typedArray.byteOffset, typedArray.byteLength);
    const byteOffset = this.binLen;
    this.chunks.push(bytes);
    this.binLen += bytes.length;
    const bv = { buffer: 0, byteOffset, byteLength: bytes.length };
    if (target) bv.target = target;
    this.bufferViews.push(bv);
    return this.bufferViews.length - 1;
  }

  addAccessor(typedArray, componentType, type, count, { target = 34962, minMax = false } = {}) {
    const bufferView = this._appendBufferView(typedArray, target);
    const acc = { bufferView, componentType, count, type };
    if (minMax && type === 'VEC3' && count > 0) {
      const min = [Infinity, Infinity, Infinity];
      const max = [-Infinity, -Infinity, -Infinity];
      for (let i = 0; i < count; i++) {
        for (let c = 0; c < 3; c++) {
          const v = typedArray[i * 3 + c];
          if (v < min[c]) min[c] = v;
          if (v > max[c]) max[c] = v;
        }
      }
      acc.min = min;
      acc.max = max;
    }
    this.accessors.push(acc);
    return this.accessors.length - 1;
  }

  addMeshNode(name, prim, extras) {
    const meshIdx = this.meshes.length;
    this.meshes.push({ name, primitives: [prim] });
    const node = { name, mesh: meshIdx };
    if (extras && Object.keys(extras).length > 0) node.extras = extras;
    this.nodes.push(node);
  }

  write(outPath) {
    const binPad = (4 - (this.binLen % 4)) % 4;
    if (binPad) {
      this.chunks.push(Buffer.alloc(binPad));
      this.binLen += binPad;
    }
    const gltf = {
      asset: { version: '2.0', generator: 'sonobody-unpack-shipped-raw-cache' },
      scene: 0,
      scenes: [{ nodes: this.nodes.map((_, i) => i) }],
      nodes: this.nodes,
      meshes: this.meshes,
      accessors: this.accessors,
      bufferViews: this.bufferViews,
      buffers: [{ byteLength: this.binLen }],
    };
    let jsonBuf = Buffer.from(JSON.stringify(gltf), 'utf8');
    const jsonPad = (4 - (jsonBuf.length % 4)) % 4;
    if (jsonPad) jsonBuf = Buffer.concat([jsonBuf, Buffer.alloc(jsonPad, 0x20)]);

    const totalLen = 12 + 8 + jsonBuf.length + 8 + this.binLen;
    const header = Buffer.alloc(20);
    header.writeUInt32LE(0x46546c67, 0);
    header.writeUInt32LE(2, 4);
    header.writeUInt32LE(totalLen, 8);
    header.writeUInt32LE(jsonBuf.length, 12);
    header.writeUInt32LE(0x4e4f534a, 16);

    const binHeader = Buffer.alloc(8);
    binHeader.writeUInt32LE(this.binLen, 0);
    binHeader.writeUInt32LE(0x004e4942, 4);

    fs.mkdirSync(path.dirname(outPath), { recursive: true });
    const tmpPath = `${outPath}.tmp.${process.pid}`;
    fs.writeFileSync(tmpPath, Buffer.concat([header, jsonBuf, binHeader, ...this.chunks]));
    fs.renameSync(tmpPath, outPath);
    return totalLen;
  }
}

function unpackPod(stem, { force }) {
  const inPath = path.join(MODELS_DIR, `${stem}.glb`);
  const outPath = path.join(CACHE_DIR, `${stem}_raw.glb`);
  if (!fs.existsSync(inPath)) {
    throw new Error(`Missing shipped GLB: ${inPath}`);
  }
  if (!force && fs.existsSync(outPath)) {
    console.log(`[unpack_raw] SKIP ${stem} (exists: ${outPath})`);
    return { stem, skipped: true };
  }

  const manifestPath = path.join(MODELS_DIR, `${stem}_manifest.json`);
  const metaById = new Map();
  if (fs.existsSync(manifestPath)) {
    const manifest = JSON.parse(fs.readFileSync(manifestPath, 'utf8'));
    for (const s of manifest.structures || []) {
      metaById.set(s.id, { id: s.id, name: s.name, category: s.category });
    }
  }

  const { gltf, bin } = decodeGLB(inPath);
  const bvCache = new Map();
  const parentOf = new Map();
  gltf.nodes.forEach((n, ni) => {
    if (n.children) {
      for (const ch of n.children) parentOf.set(ch, ni);
    }
  });

  const writer = new RawGLBWriter();
  let meshCount = 0;

  gltf.nodes.forEach((node, ni) => {
    if (node.mesh === undefined) return;
    const pIdx = parentOf.get(ni);
    const parent = pIdx !== undefined ? gltf.nodes[pIdx] : null;
    const sid = node.name || node.extras?.id || parent?.name || gltf.meshes[node.mesh]?.name || `node_${ni}`;
    const baseExtras = node.extras || parent?.extras || metaById.get(sid) || { id: sid };
    const mesh = gltf.meshes[node.mesh];
    if (mesh.primitives.length !== 1) {
      throw new Error(`${stem}:${sid} has ${mesh.primitives.length} primitives (expected 1)`);
    }
    const pr = mesh.primitives[0];
    const attrs = {};

    const posRead = readAccessor(gltf, bin, pr.attributes.POSITION, bvCache);
    const posF32 = transformVec3(posRead.data, posRead.acc, node, false);
    const nVerts = posRead.acc.count;
    attrs.POSITION = writer.addAccessor(posF32, 5126, 'VEC3', nVerts, { minMax: true });

    if (pr.attributes.NORMAL !== undefined) {
      const nrmRead = readAccessor(gltf, bin, pr.attributes.NORMAL, bvCache);
      const nrmF32 = transformVec3(nrmRead.data, nrmRead.acc, node, true);
      attrs.NORMAL = writer.addAccessor(nrmF32, 5126, 'VEC3', nVerts);
    }

    if (pr.attributes.COLOR_0 !== undefined) {
      const colRead = readAccessor(gltf, bin, pr.attributes.COLOR_0, bvCache);
      const colNorm = toNormalizedFloat32(colRead.data, colRead.acc);
      let colF32;
      if (colRead.cc === 4) {
        colF32 = colNorm;
      } else {
        colF32 = new Float32Array(nVerts * 4);
        for (let i = 0; i < nVerts; i++) {
          colF32[i * 4] = colNorm[i * 3];
          colF32[i * 4 + 1] = colNorm[i * 3 + 1];
          colF32[i * 4 + 2] = colNorm[i * 3 + 2];
          colF32[i * 4 + 3] = 1.0;
        }
      }
      attrs.COLOR_0 = writer.addAccessor(colF32, 5126, 'VEC4', nVerts);
    }

    for (const uvKey of ['TEXCOORD_0', 'TEXCOORD_1']) {
      if (pr.attributes[uvKey] !== undefined) {
        const uvRead = readAccessor(gltf, bin, pr.attributes[uvKey], bvCache);
        const uvF32 = toNormalizedFloat32(uvRead.data, uvRead.acc);
        attrs[uvKey] = writer.addAccessor(uvF32, 5126, 'VEC2', nVerts);
      }
    }

    const outPrim = { attributes: attrs, mode: pr.mode ?? 4 };
    if (pr.indices !== undefined) {
      const idxRead = readAccessor(gltf, bin, pr.indices, bvCache);
      const useU32 = nVerts > 65535 || idxRead.acc.componentType === 5125;
      const idxArr = useU32 ? new Uint32Array(idxRead.data) : new Uint16Array(idxRead.data);
      outPrim.indices = writer.addAccessor(
        idxArr,
        useU32 ? 5125 : 5123,
        'SCALAR',
        idxArr.length,
        { target: 34963 },
      );
    }

    writer.addMeshNode(sid, outPrim, baseExtras);
    meshCount++;
  });

  const outBytes = writer.write(outPath);
  const inBytes = fs.statSync(inPath).size;
  console.log(
    `[unpack_raw] OK   ${stem.padEnd(14)} meshes=${String(meshCount).padStart(3)} ` +
      `in=${(inBytes / 1e6).toFixed(2)}MB -> out=${(outBytes / 1e6).toFixed(2)}MB (${path.relative(ROOT, outPath)})`,
  );
  return { stem, skipped: false, meshCount, outBytes };
}

const args = process.argv.slice(2);
const force = args.includes('--force');
const includeBodyShell = args.includes('--include-body-shell');
const positional = args.filter((a) => !a.startsWith('--'));
const stems = positional.length
  ? positional
  : [...DEFAULT_POD_STEMS, ...(includeBodyShell ? ['body_shell'] : [])];

fs.mkdirSync(CACHE_DIR, { recursive: true });
for (const stem of stems) {
  unpackPod(stem, { force });
}
