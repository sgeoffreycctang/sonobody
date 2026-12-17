"""Stage 1 (run inside Blender): extract bilateral world-space meshes from Z-Anatomy for hip pod.

blender --background --python pipeline/extract_z.py

Writes .cache/zanat_raw.npz + .cache/zanat_raw.json
No cropping or smoothing here beyond Catmull-Clark subdivision; all
anatomy processing happens in stage 2 (process.py) with numpy/scipy.
"""
import json
import os
import re
import sys

import bmesh
import bpy
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import catalog  # noqa: E402
from config import MIN_MESH_R_M, REVIEWED_CALIBRE_PATH  # noqa: E402

S = catalog.S
GROUPS = list(getattr(catalog, 'GROUPS', []))
SKIN_REGIONS = catalog.SKIN_REGIONS
PIN_NAMES = catalog.PIN_NAMES
ATTACH_PREFIX = catalog.ATTACH_PREFIX
BLEND_PATH = catalog.BLEND_PATH
KEEP_X_PINS = set(getattr(catalog, 'KEEP_X_PINS', ()))
KEEP_ALL_X_PINS = bool(getattr(catalog, 'KEEP_ALL_X_PINS', False))

_NC_BLOCKED_RE = re.compile(
    r'(kidney|renal\s+pelvis|cochlea|vestibul|semicircular|malleus|incus|stapes|tympanic)',
    re.I,
)

for _entry in S:
    if _NC_BLOCKED_RE.search(_entry[0]):
        raise RuntimeError(f'Blocked non-commercial Z-Anatomy object in S: {_entry[0]}')
for _spec, *_ in GROUPS:
    for _oname in _spec:
        if _NC_BLOCKED_RE.search(_oname):
            raise RuntimeError(f'Blocked non-commercial Z-Anatomy object in GROUPS: {_oname}')
for _sk in SKIN_REGIONS:
    if _NC_BLOCKED_RE.search(_sk):
        raise RuntimeError(f'Blocked non-commercial Z-Anatomy object in SKIN_REGIONS: {_sk}')

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, '.cache')
os.makedirs(OUT, exist_ok=True)

bpy.ops.wm.read_factory_settings(use_empty=True)

want_group_objs = []
for _spec, *_ in GROUPS:
    want_group_objs.extend(_spec)

# ---- load objects ----
want = [s[0] for s in S] + SKIN_REGIONS + PIN_NAMES + want_group_objs
with bpy.data.libraries.load(BLEND_PATH, link=False) as (df, dt):
    avail = set(df.objects)
    prefixes = sorted({p for v in ATTACH_PREFIX.values() for p in v})
    attach_names = [
        n for n in sorted(avail)
        if any(n.startswith(p) for p in prefixes)
        and (n.endswith('r') or n.endswith('l'))
        and not _NC_BLOCKED_RE.search(n)
    ]
    missing = [n for n in dict.fromkeys(want) if n not in avail]
    dt.objects = sorted((set(want) & avail) | set(attach_names))
print('MISSING:', missing)

objs = {}
for o in dt.objects:
    if o is None or _NC_BLOCKED_RE.search(o.name):
        continue
    bpy.context.collection.objects.link(o)
    objs[o.name] = o

REVIEWED_PROFILES = (
    json.load(open(str(REVIEWED_CALIBRE_PATH))).get('profiles', {})
    if os.path.exists(str(REVIEWED_CALIBRE_PATH)) else {}
)


def _lookup_reviewed_profile(src_name: str, curve_data):
    prof = REVIEWED_PROFILES.get(src_name)
    if prof is None and src_name.endswith('.l'):
        prof = REVIEWED_PROFILES.get(src_name[:-2] + '.r')
    elif prof is None and src_name.startswith('Left '):
        prof = REVIEWED_PROFILES.get('Right ' + src_name[5:])
    if prof and len(prof.get('splines', [])) == len(curve_data.splines):
        return prof
    return None


def bake(obj, src_name=''):
    if obj.type == 'CURVE':
        c = obj.data
        c.use_fill_caps = True
        c.resolution_u = max(c.resolution_u, 18)
        c.bevel_resolution = max(c.bevel_resolution, 5)
        if c.bevel_depth <= 0:
            c.bevel_depth = MIN_MESH_R_M
        prof = _lookup_reviewed_profile(src_name or obj.name, c)
        r_surv = MIN_MESH_R_M / c.bevel_depth
        if prof is not None:
            for sp, sp_prof in zip(c.splines, prof['splines']):
                pts = sp.bezier_points if sp.type == 'BEZIER' else sp.points
                rads = sp_prof.get('radiiMm', [])
                if len(rads) == len(pts):
                    for p, r_mm in zip(pts, rads):
                        p.radius = max(float(r_mm) * 0.001, MIN_MESH_R_M) / c.bevel_depth
                else:
                    for p in pts:
                        if p.radius < r_surv:
                            p.radius = r_surv
        else:
            for sp in c.splines:
                pts = sp.bezier_points if sp.type == 'BEZIER' else sp.points
                for p in pts:
                    if p.radius < r_surv:
                        p.radius = r_surv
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


FASCIA_T = {  # true sheet thickness (m)
    'fascia_lata': 0.0010, 'fascia_lata_l': 0.0010,
    'it_tract': 0.0022, 'it_tract_l': 0.0022,
    'fascia_iliaca': 0.0008, 'fascia_iliaca_l': 0.0008,
    'iliopect_arch': 0.0012, 'iliopect_arch_l': 0.0012,
    'piriformis_fascia': 0.0006, 'piriformis_fascia_l': 0.0006,
    'transversalis': 0.0005,
    'investing_abd': 0.0005, 'investing_abd_l': 0.0005,
    'lat_im_septum': 0.0008, 'lat_im_septum_l': 0.0008,
    'med_im_septum': 0.0007, 'med_im_septum_l': 0.0007,
}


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
    me = bake(o, src)
    if len(me.polygons) == 0 and o.type == 'CURVE' and getattr(o.data, 'bevel_object', None) is not None:
        o.data.bevel_object = None
        o.data.bevel_mode = 'ROUND'
        o.data.bevel_depth = max(o.data.bevel_depth, MIN_MESH_R_M)
        me = bake(o, src)
    # avoid exploding very dense meshes
    if len(me.polygons) > 9000 and sub > 1:
        sub = 1
    if len(me.polygons) > 20000:
        sub = 0
    if cat == 'fascia':
        me = solidify(me, FASCIA_T.get(sid, 0.0007))
    me2 = subdivide(me, sub)
    V, F, FL = to_arrays(me2, mat_names)
    if len(F) == 0:
        print('EMPTY', sid)
        continue
    arrays[f'{sid}__V'] = V
    arrays[f'{sid}__F'] = F
    arrays[f'{sid}__FL'] = FL
    meta['structures'].append({
        'id': sid, 'src': src, 'src_objects': [src], 'name': name, 'category': cat,
        'is_curve': o.type == 'CURVE', 'verts': int(len(V)), 'tris': int(len(F)),
    })
    print(f'{sid:24s} {cat:12s} v={len(V):7d} t={len(F):7d}')

for spec, sid, name, cat, sub in GROUPS:
    group_objs = [objs[n] for n in dict.fromkeys(spec) if n in objs and not _NC_BLOCKED_RE.search(n)]
    if not group_objs:
        print('SKIP empty group:', sid)
        continue
    bm = bmesh.new()
    used_names = []
    for go in group_objs:
        gme = bake(go, go.name)
        if len(gme.polygons) == 0 and go.type == 'CURVE' and getattr(go.data, 'bevel_object', None) is not None:
            go.data.bevel_object = None
            go.data.bevel_mode = 'ROUND'
            go.data.bevel_depth = max(go.data.bevel_depth, MIN_MESH_R_M)
            gme = bake(go, go.name)
        if len(gme.polygons) == 0:
            continue
        bm.from_mesh(gme)
        used_names.append(go.name)
    if len(bm.faces) == 0:
        bm.free()
        print('EMPTY group:', sid)
        continue
    bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=0.00025)
    me_g = bpy.data.meshes.new(sid)
    bm.to_mesh(me_g)
    bm.free()
    if len(me_g.polygons) > 16000 and sub > 0:
        sub = 0
    me_g2 = subdivide(me_g, sub)
    V, F, FL = to_arrays(me_g2, [])
    if len(F) == 0:
        continue
    arrays[f'{sid}__V'] = V
    arrays[f'{sid}__F'] = F
    arrays[f'{sid}__FL'] = FL
    meta['structures'].append({
        'id': sid, 'src': f'GROUP:{len(used_names)}', 'src_objects': used_names,
        'name': name, 'category': cat, 'is_curve': False,
        'verts': int(len(V)), 'tris': int(len(F)),
    })
    print(f'{sid:24s} {cat:12s} v={len(V):7d} t={len(F):7d}')

# ---- skin envelope (joined bilateral region patches) ----
skin_parts = [objs[n] for n in dict.fromkeys(SKIN_REGIONS) if n in objs]
if skin_parts:
    bm = bmesh.new()
    for o in skin_parts:
        me = bake(o)
        bm.from_mesh(me)
    bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=0.0015)
    me = bpy.data.meshes.new('skin')
    bm.to_mesh(me)
    bm.free()
    me2 = subdivide(me, 1)
    V, F, FL = to_arrays(me2, [])
    arrays['skin__V'] = V
    arrays['skin__F'] = F
    arrays['skin__FL'] = FL
    meta['structures'].append({
        'id': 'skin', 'src': 'regions', 'src_objects': [o.name for o in skin_parts],
        'name': 'Skin', 'category': 'skin', 'is_curve': False,
        'verts': int(len(V)), 'tris': int(len(F)),
    })

# ---- attachments ----
for n in attach_names:
    o = objs.get(n)
    if o is None or o.type != 'MESH':
        continue
    pts = np.array([(o.matrix_world @ v.co)[:] for v in o.data.vertices], dtype=np.float32)
    arrays[f'att::{n}'] = pts
    meta['attachments'][n] = int(len(pts))

# ---- landmark pins ----
for n in PIN_NAMES:
    o = objs.get(n)
    if o is None or o.type != 'MESH' or len(o.data.vertices) < 2:
        continue
    v = o.matrix_world @ o.data.vertices[1].co
    vx = float(v.x) if (KEEP_ALL_X_PINS or n in KEEP_X_PINS or not n.endswith('.i')) else -abs(float(v.x))
    meta['pins'][n.replace('.i', '')] = [vx, float(v.y), float(v.z)]

np.savez_compressed(os.path.join(OUT, 'zanat_raw.npz'), **arrays)
with open(os.path.join(OUT, 'zanat_raw.json'), 'w') as fp:
    json.dump(meta, fp, indent=1)
print('DONE structures', len(meta['structures']), 'attachments', len(meta['attachments']), 'pins', len(meta['pins']))
