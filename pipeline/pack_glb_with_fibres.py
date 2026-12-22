"""Pack a raw SonoBody/SonoPelvis GLB preserving non-zero 3D fibre attributes (TEXCOORD_0/1).

Quantizes non-zero float32 TEXCOORD_0/1 to exact IEEE-754 1/32 binary fractions
(<1.5 deg angular error, compressing cleanly under meshopt + gzip), strips all-zero
TEXCOORD_0/1 from rigid/isotropic meshes (bones, vessels, lungs, cartilage, skin),
and invokes gltfpack with -kv so WebGL2 receives real 3D fibre orientations.

Usage:
  python3 pipeline/pack_glb_with_fibres.py <raw_glb> <out_glb>
"""
import gzip
import json
import os
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

PIPE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(PIPE_DIR))
from config import resolve_gltfpack  # noqa: E402

GLTFPACK = resolve_gltfpack()


def process_and_pack(raw_glb: Path, out_glb: Path) -> None:
    with open(raw_glb, 'rb') as f:
        magic, version, _ = struct.unpack('<4sII', f.read(12))
        assert magic == b'glTF' and version == 2, f'Unexpected GLB header in {raw_glb}'
        clen, ctype = struct.unpack('<II', f.read(8))
        assert ctype == 0x4E4F534A
        j = json.loads(f.read(clen))
        blen, btype = struct.unpack('<II', f.read(8))
        assert btype == 0x004E4942
        buf = bytearray(f.read(blen))

    kept_prims = 0
    stripped_prims = 0

    def read_uv_f32(acc_idx: int) -> tuple[np.ndarray, int]:
        acc = j['accessors'][acc_idx]
        bv = j['bufferViews'][acc['bufferView']]
        off = bv.get('byteOffset', 0) + acc.get('byteOffset', 0)
        assert acc.get('componentType') == 5126, f'Expected float32 TEXCOORD, got {acc.get("componentType")}'
        arr = np.frombuffer(buf, dtype=np.float32, count=acc['count'] * 2, offset=off).copy()
        return arr, off

    for mesh in j.get('meshes', []):
        for pr in mesh.get('primitives', []):
            attrs = pr.get('attributes', {})
            has0 = 'TEXCOORD_0' in attrs
            has1 = 'TEXCOORD_1' in attrs
            if not (has0 or has1):
                continue

            max_abs = 0.0
            loaded = {}
            for k in ('TEXCOORD_0', 'TEXCOORD_1'):
                if k in attrs:
                    arr, off = read_uv_f32(attrs[k])
                    if arr.size:
                        max_abs = max(max_abs, float(np.max(np.abs(arr))))
                    loaded[k] = (arr, off)

            if max_abs < 1e-4:
                attrs.pop('TEXCOORD_0', None)
                attrs.pop('TEXCOORD_1', None)
                stripped_prims += 1
            else:
                for k, (arr, off) in loaded.items():
                    q = (np.round(arr * 32.0) / 32.0).astype(np.float32)
                    buf[off:off + q.nbytes] = q.tobytes()
                kept_prims += 1

    # Ensure both node.extras and mesh.extras carry identical metadata before gltfpack -ke.
    meshes_list = j.get('meshes', [])
    for node in j.get('nodes', []):
        m_idx = node.get('mesh')
        if m_idx is None or not (0 <= m_idx < len(meshes_list)):
            continue
        mesh = meshes_list[m_idx]
        n_ex = node.get('extras')
        m_ex = mesh.get('extras')
        if isinstance(n_ex, dict) and not isinstance(m_ex, dict):
            mesh['extras'] = dict(n_ex)
        elif isinstance(m_ex, dict) and not isinstance(n_ex, dict):
            node['extras'] = dict(m_ex)
        elif isinstance(n_ex, dict) and isinstance(m_ex, dict):
            merged = dict(m_ex)
            merged.update(n_ex)
            node['extras'] = merged
            mesh['extras'] = dict(merged)

    jb = json.dumps(j, separators=(',', ':')).encode('utf-8')
    jb += b' ' * ((4 - len(jb) % 4) % 4)
    buf_bytes = bytes(buf) + b'\x00' * ((4 - len(buf) % 4) % 4)
    total_len = 12 + 8 + len(jb) + 8 + len(buf_bytes)

    out_glb.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(prefix='pack_fibres_', suffix='.glb', dir='/tmp')
    os.close(fd)
    try:
        with open(tmp_path, 'wb') as f:
            f.write(struct.pack('<4sII', b'glTF', 2, total_len))
            f.write(struct.pack('<II', len(jb), 0x4E4F534A))
            f.write(jb)
            f.write(struct.pack('<II', len(buf_bytes), 0x004E4942))
            f.write(buf_bytes)

        subprocess.run([
            str(GLTFPACK),
            '-i', tmp_path,
            '-o', str(out_glb),
            '-km', '-kn', '-kv', '-ke', '-cc',
            '-vp', '16', '-vn', '10', '-vtf', '-vc', '8',
        ], check=True)
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)

    # Mirror parent node.extras onto child mesh node.extras AND mesh.extras (gltfpack -ke drops mesh.extras on repack).
    with open(out_glb, 'rb') as f:
        p_magic, p_ver, _ = struct.unpack('<4sII', f.read(12))
        assert p_magic == b'glTF' and p_ver == 2
        p_clen, p_ctype = struct.unpack('<II', f.read(8))
        assert p_ctype == 0x4E4F534A
        pj = json.loads(f.read(p_clen))
        p_blen, p_btype = struct.unpack('<II', f.read(8))
        assert p_btype == 0x004E4942
        p_bin = f.read(p_blen)

    p_nodes = pj.get('nodes', [])
    p_meshes = pj.get('meshes', [])
    mirrored = 0
    for node in p_nodes:
        ex = node.get('extras')
        if not isinstance(ex, dict):
            continue
        if node.get('mesh') is not None and 0 <= node['mesh'] < len(p_meshes):
            p_meshes[node['mesh']]['extras'] = dict(ex)
            mirrored += 1
        for ch_idx in node.get('children', []):
            if 0 <= ch_idx < len(p_nodes):
                ch = p_nodes[ch_idx]
                if ch.get('mesh') is not None and 0 <= ch['mesh'] < len(p_meshes):
                    ch['extras'] = dict(ex)
                    if 'name' not in ch and 'name' in node:
                        ch['name'] = node['name']
                    p_meshes[ch['mesh']]['extras'] = dict(ex)
                    mirrored += 1

    if mirrored:
        p_jb = json.dumps(pj, separators=(',', ':')).encode('utf-8')
        p_jb += b' ' * ((4 - len(p_jb) % 4) % 4)
        p_bn = p_bin + b'\x00' * ((4 - len(p_bin) % 4) % 4)
        p_tot = 12 + 8 + len(p_jb) + 8 + len(p_bn)
        with open(out_glb, 'wb') as f:
            f.write(struct.pack('<4sII', b'glTF', 2, p_tot))
            f.write(struct.pack('<II', len(p_jb), 0x4E4F534A))
            f.write(p_jb)
            f.write(struct.pack('<II', len(p_bn), 0x004E4942))
            f.write(p_bn)

    packed_bytes = out_glb.read_bytes()
    gz_len = len(gzip.compress(packed_bytes, compresslevel=9))
    print(
        f'[pack_glb_with_fibres] {out_glb.name}: '
        f'packed={len(packed_bytes)/1e6:.2f} MB gz={gz_len/1e6:.2f} MB '
        f'(kept_fibres={kept_prims} prims, stripped_zero={stripped_prims} prims, extras_mirrored={mirrored})'
    )


def main() -> None:
    if len(sys.argv) != 3:
        sys.exit('Usage: pack_glb_with_fibres.py <raw_glb> <out_glb>')
    process_and_pack(Path(sys.argv[1]), Path(sys.argv[2]))


if __name__ == '__main__':
    main()
