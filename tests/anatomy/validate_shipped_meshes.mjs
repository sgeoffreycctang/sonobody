#!/usr/bin/env node
/**
 * Decode all 6 shipped Meshopt GLBs via Three.js MeshoptDecoder, weld identical
 * positions, and verify 0 open edges, 0 non-manifold edges, 0 degenerate triangles,
 * positive signed volume, and skin outer_envelope classification across all 717+ structures.
 */
import fs from 'node:fs';
import path from 'node:path';
import zlib from 'node:zlib';
import { fileURLToPath } from 'node:url';
import { MeshoptDecoder } from 'three/examples/jsm/libs/meshopt_decoder.module.js';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(__dirname, '../..');
const MODELS_DIR = path.join(ROOT, 'public', 'models');

const POD_STEMS = [
  ['hip', 'hip_v2'],
  ['head_face', 'head_face_v1'],
  ['neck_bp', 'neck_bp_v1'],
  ['thorax_abd', 'thorax_abd_v1'],
  ['spine_pain', 'spine_pain_v1'],
  ['lower_limb', 'lower_limb_v1'],
  ['upper_limb', 'upper_limb_v1'],
];

const MAX_TOTAL_RAW_MB = 80.0;
const MAX_TOTAL_GZ_MB = 58.0;
const MAX_POD_RAW_MB = 22.0;

await MeshoptDecoder.ready;

function decodeGLB(filePath) {
  const buf = fs.readFileSync(filePath);
  const magic = buf.readUInt32LE(0);
  if (magic !== 0x46546c67) throw new Error(`Invalid GLB magic in ${filePath}`);
  const jsonLen = buf.readUInt32LE(12);
  const gltf = JSON.parse(buf.subarray(20, 20 + jsonLen).toString('utf8'));
  const binOff = 20 + jsonLen + 8;
  const bin = buf.subarray(binOff);
  return { gltf, bin, rawBytes: buf };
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
    MeshoptDecoder.decodeGltfBuffer(dst, ext.count, ext.byteStride, src, ext.mode, ext.filter || 'NONE');
  } else {
    const off = bv.byteOffset || 0;
    dst = new Uint8Array(bin.buffer, bin.byteOffset + off, bv.byteLength);
  }
  cache.set(bvIdx, dst);
  return dst;
}

function readAccessor(gltf, bin, accIdx, bvCache) {
  const acc = gltf.accessors[accIdx];
  const data = getBufferViewData(gltf, bin, acc.bufferView, bvCache);
  const bv = gltf.bufferViews[acc.bufferView];
  const stride = bv.extensions?.EXT_meshopt_compression?.byteStride || bv.byteStride || 0;
  const off = acc.byteOffset || 0;
  const cc = acc.type === 'SCALAR' ? 1 : acc.type === 'VEC2' ? 2 : acc.type === 'VEC3' ? 3 : 4;
  const dv = new DataView(data.buffer, data.byteOffset, data.byteLength);
  const ct = acc.componentType;
  if (ct === 5126) {
    const out = new Float32Array(acc.count * cc);
    const step = stride || cc * 4;
    for (let i = 0; i < acc.count; i++) {
      for (let c = 0; c < cc; c++) out[i * cc + c] = dv.getFloat32(off + i * step + c * 4, true);
    }
    return out;
  }
  if (ct === 5123) {
    const out = new Uint16Array(acc.count * cc);
    const step = stride || cc * 2;
    for (let i = 0; i < acc.count; i++) {
      for (let c = 0; c < cc; c++) out[i * cc + c] = dv.getUint16(off + i * step + c * 2, true);
    }
    return out;
  }
  if (ct === 5125) {
    const out = new Uint32Array(acc.count * cc);
    const step = stride || cc * 4;
    for (let i = 0; i < acc.count; i++) {
      for (let c = 0; c < cc; c++) out[i * cc + c] = dv.getUint32(off + i * step + c * 4, true);
    }
    return out;
  }
  if (ct === 5122) {
    const out = new Int16Array(acc.count * cc);
    const step = stride || cc * 2;
    for (let i = 0; i < acc.count; i++) {
      for (let c = 0; c < cc; c++) out[i * cc + c] = dv.getInt16(off + i * step + c * 2, true);
    }
    return out;
  }
  throw new Error(`Unsupported accessor componentType ${ct}`);
}

function analyzePrimitive(posRaw, idx, node) {
  const nVerts = posRaw.length / 3;
  const tx = node.translation ? node.translation[0] : 0;
  const ty = node.translation ? node.translation[1] : 0;
  const tz = node.translation ? node.translation[2] : 0;
  const sx = node.scale ? node.scale[0] : 1;
  const sy = node.scale ? node.scale[1] : 1;
  const sz = node.scale ? node.scale[2] : 1;

  // Weld identical decoded positions
  const vmap = new Map();
  const remap = new Int32Array(nVerts);
  const uniq = [];
  for (let i = 0; i < nVerts; i++) {
    const rx = posRaw[i * 3];
    const ry = posRaw[i * 3 + 1];
    const rz = posRaw[i * 3 + 2];
    const key = `${rx},${ry},${rz}`;
    let id = vmap.get(key);
    if (id === undefined) {
      id = uniq.length / 3;
      vmap.set(key, id);
      uniq.push(rx * sx + tx, ry * sy + ty, rz * sz + tz);
    }
    remap[i] = id;
  }

  const edgeCounts = new Map();
  let degenerate = 0;
  let signedVol6 = 0;

  let minX = Infinity, minY = Infinity, minZ = Infinity;
  let maxX = -Infinity, maxY = -Infinity, maxZ = -Infinity;
  for (let i = 0; i < uniq.length; i += 3) {
    const x = uniq[i], y = uniq[i + 1], z = uniq[i + 2];
    if (x < minX) minX = x;
    if (y < minY) minY = y;
    if (z < minZ) minZ = z;
    if (x > maxX) maxX = x;
    if (y > maxY) maxY = y;
    if (z > maxZ) maxZ = z;
  }

  for (let f = 0; f < idx.length; f += 3) {
    const a = remap[idx[f]];
    const b = remap[idx[f + 1]];
    const c = remap[idx[f + 2]];
    if (a === b || b === c || c === a) {
      degenerate++;
      continue;
    }
    const ax = uniq[a * 3], ay = uniq[a * 3 + 1], az = uniq[a * 3 + 2];
    const bx = uniq[b * 3], by = uniq[b * 3 + 1], bz = uniq[b * 3 + 2];
    const cx = uniq[c * 3], cy = uniq[c * 3 + 1], cz = uniq[c * 3 + 2];

    // Cross product check for zero-area triangles
    const abx = bx - ax, aby = by - ay, abz = bz - az;
    const acx = cx - ax, acy = cy - ay, acz = cz - az;
    const nx = aby * acz - abz * acy;
    const ny = abz * acx - abx * acz;
    const nz = abx * acy - aby * acx;
    if (nx * nx + ny * ny + nz * nz < 1e-24) {
      degenerate++;
    }

    signedVol6 += ax * (by * cz - bz * cy) - ay * (bx * cz - bz * cx) + az * (bx * cy - by * cx);

    for (const [u, v] of [[a, b], [b, c], [c, a]]) {
      const lo = u < v ? u : v;
      const hi = u < v ? v : u;
      const k = lo * 1048576 + hi;
      edgeCounts.set(k, (edgeCounts.get(k) || 0) + 1);
    }
  }

  let open = 0;
  let nonManifold = 0;
  const openDeg = new Map();
  for (const [k, cnt] of edgeCounts.entries()) {
    if (cnt === 1) {
      open++;
      const lo = Math.floor(k / 1048576);
      const hi = k - lo * 1048576;
      openDeg.set(lo, (openDeg.get(lo) || 0) + 1);
      openDeg.set(hi, (openDeg.get(hi) || 0) + 1);
    } else if (cnt > 2) {
      nonManifold++;
    }
  }
  let badBndVerts = 0;
  for (const deg of openDeg.values()) {
    if (deg !== 2) badBndVerts++;
  }

  return {
    tris: idx.length / 3,
    uniqVerts: uniq.length / 3,
    open,
    nonManifold,
    badBndVerts,
    degenerate,
    volume: signedVol6 / 6.0,
    maxExtentMm: Math.max(maxX - minX, maxY - minY, maxZ - minZ) * 1000,
  };
}

let totalStructures = 0;
let totalNonSkin = 0;
let totalSheets = 0;
let totalSkin = 0;
let totalFailures = 0;
let totalRawBytes = 0;
let totalGzBytes = 0;

for (const [pod, stem] of POD_STEMS) {
  const glbPath = path.join(MODELS_DIR, `${stem}.glb`);
  const manPath = path.join(MODELS_DIR, `${stem}_manifest.json`);
  const manifest = JSON.parse(fs.readFileSync(manPath, 'utf8'));
  const metaById = new Map(manifest.structures.map((s) => [s.id, s]));
  const catById = new Map(manifest.structures.map((s) => [s.id, s.category]));

  const { gltf, bin, rawBytes } = decodeGLB(glbPath);
  const gzLen = zlib.gzipSync(rawBytes, { level: 9 }).length;
  totalRawBytes += rawBytes.length;
  totalGzBytes += gzLen;

  const bvCache = new Map();
  const parentName = new Map();
  gltf.nodes.forEach((n) => {
    if (n.children) {
      for (const ch of n.children) parentName.set(ch, n.name);
    }
  });

  let podStructs = 0;
  let podNonSkin = 0;
  let podSheets = 0;
  let podSkin = 0;
  const failures = [];
  let skinSummary = '';

  gltf.nodes.forEach((node, ni) => {
    if (node.mesh === undefined) return;
    const sid = node.name || node.extras?.id || parentName.get(ni) || `node_${ni}`;
    const meta = metaById.get(sid) || {};
    const cat = catById.get(sid) || '';
    const mesh = gltf.meshes[node.mesh];
    const primType = meta.primitiveType || node.extras?.primitiveType || mesh.extras?.primitiveType || 'volumetric_solid';
    for (const pr of mesh.primitives) {
      podStructs++;
      totalStructures++;
      const pos = readAccessor(gltf, bin, pr.attributes.POSITION, bvCache);
      const idx = readAccessor(gltf, bin, pr.indices, bvCache);
      const stats = analyzePrimitive(pos, idx, node);

      if (sid === 'skin' || cat === 'skin') {
        podSkin++;
        totalSkin++;
        skinSummary = `tris=${stats.tris} open=${stats.open} nm=${stats.nonManifold} degen=${stats.degenerate} ext=${stats.maxExtentMm.toFixed(0)}mm`;
        if (stats.tris < 500 || stats.degenerate > 0 || stats.maxExtentMm < 100) {
          failures.push({ sid, reason: `skin envelope invalid: ${skinSummary}` });
        }
        continue;
      }

      if (primType === 'acoustic_sheet') {
        podSheets++;
        totalSheets++;
        const bad = [];
        if (stats.nonManifold !== 0) bad.push(`nm=${stats.nonManifold}`);
        if (stats.degenerate !== 0) bad.push(`degen=${stats.degenerate}`);
        if (stats.badBndVerts !== 0) bad.push(`bad_bnd=${stats.badBndVerts}`);
        const thMm = meta.sheetThicknessMm ?? node.extras?.sheetThicknessMm ?? mesh.extras?.sheetThicknessMm;
        if (typeof thMm !== 'number' || thMm < 0.05 || thMm > 4.0) {
          bad.push(`sheetThicknessMm=${thMm}`);
        }
        if (bad.length) failures.push({ sid, cat: `${cat}:sheet`, tris: stats.tris, reason: bad.join(', ') });
        continue;
      }

      podNonSkin++;
      totalNonSkin++;
      const bad = [];
      if (stats.open !== 0) bad.push(`open=${stats.open}`);
      if (stats.nonManifold !== 0) bad.push(`nm=${stats.nonManifold}`);
      if (stats.degenerate !== 0) bad.push(`degen=${stats.degenerate}`);
      if (!(stats.volume > 0)) bad.push(`vol=${stats.volume.toExponential(2)}`);
      if (bad.length) failures.push({ sid, cat, tris: stats.tris, reason: bad.join(', ') });
    }
  });

  if (podStructs !== manifest.structures.length) {
    failures.push({
      sid: '__manifest__',
      reason: `decoded mesh count ${podStructs} !== manifest count ${manifest.structures.length}`,
    });
  }

  const podRawMB = rawBytes.length / 1e6;
  if (podRawMB >= MAX_POD_RAW_MB) {
    failures.push({
      sid: '__pod_size__',
      reason: `raw GLB size ${podRawMB.toFixed(2)} MB >= ${MAX_POD_RAW_MB.toFixed(1)} MB`,
    });
  }

  totalFailures += failures.length;
  console.log(
    `[validate_shipped_meshes] ${pod.padEnd(11)} structs=${String(podStructs).padStart(3)} ` +
      `non_skin=${String(podNonSkin).padStart(3)} sheets=${String(podSheets).padStart(2)} skin=(${skinSummary}) ` +
      `raw=${podRawMB.toFixed(2)}MB gz=${(gzLen / 1e6).toFixed(2)}MB ` +
      `fail=${failures.length}`,
  );
  for (const f of failures) {
    console.log(`  FAIL ${f.sid}: ${f.reason}`);
  }
}

const rawMB = totalRawBytes / 1e6;
const gzMB = totalGzBytes / 1e6;
console.log(
  `\n[validate_shipped_meshes] TOTAL: ${totalStructures} structures ` +
    `(${totalNonSkin} closed solid non-skin + ${totalSheets} open 2-manifold sheets + ${totalSkin} skin outer_envelope), ` +
    `size=${rawMB.toFixed(2)} MB raw / ${gzMB.toFixed(2)} MB gz, failures=${totalFailures}`,
);

if (rawMB >= MAX_TOTAL_RAW_MB) {
  console.error(`FAIL: Total raw GLB size ${rawMB.toFixed(2)} MB >= ${MAX_TOTAL_RAW_MB} MB`);
  process.exit(1);
}
if (gzMB >= MAX_TOTAL_GZ_MB) {
  console.error(`FAIL: Total gzip GLB size ${gzMB.toFixed(2)} MB >= ${MAX_TOTAL_GZ_MB} MB`);
  process.exit(1);
}
if (totalFailures > 0) {
  process.exit(1);
}
