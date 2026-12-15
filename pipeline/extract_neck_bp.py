"""Stage 1 (run inside Blender): extract Neck / Brachial Plexus / Shoulder meshes from Z-Anatomy.

blender --background --python pipeline/extract_neck_bp.py

Writes .cache/neck_bp_raw.npz + .cache/neck_bp_raw.json
"""
import bpy
import bmesh
import json
import os
import sys
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from catalog_neck_bp import S, SKIN_REGIONS, PIN_NAMES, ATTACH_PREFIX, BLEND_PATH

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, '.cache')
os.makedirs(OUT, exist_ok=True)

bpy.ops.wm.read_factory_settings(use_empty=True)

want = [s[0] for s in S] + SKIN_REGIONS + PIN_NAMES
with bpy.data.libraries.load(BLEND_PATH, link=False) as (df, dt):
    avail = set(df.objects)
    prefixes = sorted({p for v in ATTACH_PREFIX.values() for p in v})
    attach_names = [n for n in avail if any(n.startswith(p) for p in prefixes)]
    missing = [n for n in want if n not in avail]
    dt.objects = sorted((set(want) & avail) | set(attach_names))
print('MISSING:', missing)

objs = {}
for o in dt.objects:
    if o is None:
        continue
    bpy.context.collection.objects.link(o)
    objs[o.name] = o

# Minimum tube radii (metres) for curve-based nerves & vessels
MIN_R = {
    'bp_roots': 0.0020, 'bp_sup_trunk': 0.0023, 'bp_mid_trunk': 0.0021, 'bp_inf_trunk': 0.0021,
    'bp_ant_div_sup': 0.0016, 'bp_ant_div_mid': 0.0016, 'bp_ant_div_inf': 0.0016,
    'bp_post_div_sup': 0.0016, 'bp_post_div_mid': 0.0016, 'bp_post_div_inf': 0.0016,
    'bp_post_cord': 0.0022, 'suprascap_n': 0.0014, 'dorsal_scap_n': 0.0010, 'long_thor_n': 0.0011,
    'axillary_n': 0.0017, 'mcn': 0.0017, 'median_n': 0.0021, 'ulnar_n': 0.0019, 'radial_n': 0.0022,
    'vagus_n': 0.0014, 'symp_trunk': 0.0011, 'symp_ganglia': 0.0014,
    'glossophar_n': 0.0013, 'hypoglossal_n': 0.0014, 'sup_lat_brach_cut_n': 0.0013,
    'cca': 0.0036, 'ica': 0.0026, 'eca': 0.0022, 'vert_a': 0.0018, 'subclavian_a': 0.0038,
    'axillary_a': 0.0035, 'brachial_a': 0.0028, 'suprascap_a': 0.0013, 'thoracoacrom_a': 0.0015,
    'ijv': 0.0048, 'ejv': 0.0020, 'subclavian_v': 0.0044, 'axillary_v': 0.0042, 'brachial_v': 0.0024,
    'cephalic_v': 0.0020, 'basilic_v': 0.0024,
}
DEFAULT_MIN_R = {'nerve': 0.0012, 'artery': 0.0010, 'vein': 0.0011}

FASCIA_T = {
    'inv_cerv_fascia': 0.0007,
    'pec_fascia': 0.0007,
    'clavipect_fascia': 0.0008,
    'deltoid_fascia': 0.0007,
    'brachial_fascia': 0.0007,
}


def bake(obj, min_r=None):
    if obj.type == 'CURVE':
        c = obj.data
        c.use_fill_caps = True
        c.resolution_u = max(c.resolution_u, 18)
        c.bevel_resolution = max(c.bevel_resolution, 5)
        if min_r and c.bevel_depth <= 0:
            c.bevel_depth = min_r
        if min_r and c.bevel_depth > 0:
            rmin = min_r / c.bevel_depth
            for sp in c.splines:
                pts = sp.bezier_points if sp.type == 'BEZIER' else sp.points
                for p in pts:
                    if p.radius < rmin:
                        p.radius = rmin
    dg = bpy.context.evaluated_depsgraph_get()
    eo = obj.evaluated_get(dg)
    me = bpy.data.meshes.new_from_object(eo)
    me.transform(obj.matrix_world)
    return me


def subdivide(me, levels):
    if levels <= 0:
        return me
    tmp = bpy.data.objects.new('tmp_sub', me)
    bpy.context.collection.objects.link(tmp)
    m = tmp.modifiers.new('sub', 'SUBSURF')
    m.levels = levels
    m.render_levels = levels
    m.quality = 3
    dg = bpy.context.evaluated_depsgraph_get()
    eo = tmp.evaluated_get(dg)
    me2 = bpy.data.meshes.new_from_object(eo)
    bpy.data.objects.remove(tmp, do_unlink=True)
    return me2


def solidify(me, t):
    tmp = bpy.data.objects.new('tmp_sol', me)
    bpy.context.collection.objects.link(tmp)
    m = tmp.modifiers.new('sol', 'SOLIDIFY')
    m.thickness = t
    m.offset = 0.0
    m.use_rim = True
    m.use_even_offset = True
    dg = bpy.context.evaluated_depsgraph_get()
    eo = tmp.evaluated_get(dg)
    me2 = bpy.data.meshes.new_from_object(eo)
    bpy.data.objects.remove(tmp, do_unlink=True)
    return me2


def to_arrays(me, mat_names):
    bm = bmesh.new()
    bm.from_mesh(me)
    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    bm.verts.ensure_lookup_table()
    V = np.array([v.co[:] for v in bm.verts], dtype=np.float32)
    F = np.array([[v.index for v in f.verts] for f in bm.faces], dtype=np.int32)
    flags = []
    for f in bm.faces:
        mn = mat_names[f.material_index].lower() if f.material_index < len(mat_names) else ''
        if 'tendon' in mn or 'aponeur' in mn:
            flags.append(1)
        elif 'cartilage' in mn:
            flags.append(2)
        else:
            flags.append(0)
    bm.free()
    return V, F, np.array(flags, dtype=np.uint8)


arrays = {}
meta = {'structures': [], 'attachments': {}, 'pins': {}, 'missing': missing}

for src, sid, name, cat, sub in S:
    o = objs.get(src)
    if o is None:
        continue
    mat_names = [m.name if m else '' for m in o.data.materials] if hasattr(o.data, 'materials') else []
    min_r = MIN_R.get(sid, DEFAULT_MIN_R.get(cat)) if o.type == 'CURVE' else None
    me = bake(o, min_r)
    if len(me.polygons) > 16000 and sub > 0:
        sub = 0
    me2 = subdivide(me, sub)
    V, F, FL = to_arrays(me2, mat_names)
    if len(F) == 0:
        print('EMPTY', sid)
        continue
    arrays[f'{sid}__V'] = V
    arrays[f'{sid}__F'] = F
    arrays[f'{sid}__FL'] = FL
    meta['structures'].append({
        'id': sid, 'src': src, 'name': name, 'category': cat,
        'is_curve': o.type == 'CURVE', 'verts': int(len(V)), 'tris': int(len(F)),
    })

skin_parts = [objs[n] for n in dict.fromkeys(SKIN_REGIONS) if n in objs]
if skin_parts:
    bm = bmesh.new()
    for o in skin_parts:
        me = bake(o)
        bm.from_mesh(me)
    bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=0.0020)
    me = bpy.data.meshes.new('skin')
    bm.to_mesh(me)
    bm.free()
    me2 = subdivide(me, 2)
    V, F, FL = to_arrays(me2, [])
    arrays['skin__V'] = V
    arrays['skin__F'] = F
    arrays['skin__FL'] = FL
    meta['structures'].append({
        'id': 'skin', 'src': 'regions', 'name': 'Skin', 'category': 'skin',
        'is_curve': False, 'verts': int(len(V)), 'tris': int(len(F)),
    })

for n in attach_names:
    o = objs.get(n)
    if o is None or o.type != 'MESH':
        continue
    pts = np.array([(o.matrix_world @ v.co)[:] for v in o.data.vertices], dtype=np.float32)
    arrays[f'att::{n}'] = pts
    meta['attachments'][n] = int(len(pts))

for n in PIN_NAMES:
    o = objs.get(n)
    if o is None or o.type != 'MESH' or len(o.data.vertices) < 2:
        continue
    v = o.matrix_world @ o.data.vertices[1].co
    meta['pins'][n.replace('.i', '')] = [-abs(v.x), v.y, v.z]

np.savez_compressed(os.path.join(OUT, 'neck_bp_raw.npz'), **arrays)
with open(os.path.join(OUT, 'neck_bp_raw.json'), 'w') as fp:
    json.dump(meta, fp, indent=1)
print('DONE structures', len(meta['structures']), 'attachments', len(meta['attachments']), 'pins', len(meta['pins']))
