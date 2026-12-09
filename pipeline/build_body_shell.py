"""Build the lightweight full-body 3D mannequin shell (body_shell.glb + body_shell_manifest.json).

Usage:
  blender --background --python pipeline/build_body_shell.py -- --extract
  ~/.venv-sp/bin/python pipeline/build_body_shell.py --process
  npx gltfpack -i .cache/body_shell_raw.glb -o public/models/body_shell.glb -km -kn -cc -vp 14 -vn 10
"""
import json
import os
import struct
import sys

BLEND_PATH = '/home/antigravity/hip-3d-sonoanatomy/.cache/z_anatomy/Z-Anatomy/Startup.blend'
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE = os.path.join(ROOT, '.cache')
OUT_DIR = os.path.join(ROOT, 'public', 'models')
BODY_ORIGIN = [0.0, 0.0, 1.000]  # Three.js world = (bx, bz - 1.0, -by)

EXTERIOR_FOSSAE = {
    'Carotid triangle.r', 'Carotid triangle.l',
    'Muscular triangle.r', 'Muscular triangle.l',
    'Submandibular triangle.r', 'Submandibular triangle.l',
    'Submental triangle.r', 'Submental triangle.l',
    'Deltopectoral triangle.r', 'Deltopectoral triangle.l',
    'Greater supraclavicular fossa.r', 'Greater supraclavicular fossa.l',
    'Lesser supraclavicular fossa.r', 'Lesser supraclavicular fossa.l',
    'Infraclavicular fossa.r', 'Infraclavicular fossa.l',
    'Cubital fossa.r', 'Cubital fossa.l',
    'Femoral triangle.r', 'Femoral triangle.l',
    'Popliteal fossa.r', 'Popliteal fossa.l',
}

SKELETON_OBJS = [
    'Frontal bone', 'Occipital bone', 'Mandible', 'Hyoid bone',
    'Parietal bone.r', 'Parietal bone.l', 'Temporal bone.r', 'Temporal bone.l',
    'Maxilla.r', 'Maxilla.l', 'Zygomatic bone.r', 'Zygomatic bone.l',
    'Atlas (C1)', 'Axis (C2)',
    'Vertebra C3', 'Vertebra C4', 'Vertebra C5', 'Vertebra C6', 'Vertebra C7',
    'Vertebra T1', 'Vertebra T2', 'Vertebra T3', 'Vertebra T4',
    'Vertebra T5', 'Vertebra T6', 'Vertebra T7', 'Vertebra T8',
    'Vertebra T9', 'Vertebra T10', 'Vertebra T11', 'Vertebra T12',
    'Vertebra L1', 'Vertebra L2', 'Vertebra L3', 'Vertebra L4', 'Vertebra L5',
    'Sacrum', 'Coccyx',
    'Manubrium of sternum', 'Body of sternum', 'Xiphoid process',
]
RIB_NAMES = [
    'First', 'Second', 'Third', 'Fourth', 'Fifth', 'Sixth',
    'Seventh', 'Eighth', 'Ninth', 'Tenth', 'Eleventh', 'Twelfth',
]
for rn in RIB_NAMES:
    SKELETON_OBJS.extend([f'{rn} rib.r', f'{rn} rib.l'])
for paired in [
    'Clavicle', 'Scapula', 'Humerus', 'Radius', 'Ulna',
    'Hip bone', 'Femur', 'Patella', 'Tibia', 'Fibula', 'Talus', 'Calcaneus',
]:
    SKELETON_OBJS.extend([f'{paired}.r', f'{paired}.l'])

LUNG_OBJS = [
    'Superior lobe of right lung', 'Middle lobe of right lung', 'Inferior lobe of right lung',
    'Superior lobe of left lung', 'Inferior lobe of left lung',
]

LANDMARK_OBJS = [
    'Manubrium of sternum', 'Cricoid cartilage', 'Thyroid cartilage',
    'Xiphoid process', 'Umbilicus', 'Interpubic disc',
    'Acromion.i', 'Coracoid process.i',
    'Anterior superior iliac spine.i', 'Head of femur.i',
    'Patella.r', 'Patella.l',
    'Medial malleolus.i', 'Pubic tubercle.i',
]


def run_extract():
    import bpy
    import bmesh
    import numpy as np

    os.makedirs(CACHE, exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    with bpy.data.libraries.load(BLEND_PATH, link=False) as (df, dt):
        avail = set(df.objects)
        skin_names = [
            n for n in avail
            if ((n.endswith('region.r') or n.endswith('region.l') or n in EXTERIOR_FOSSAE)
                and not any(n.endswith(s) for s in ('.g', '.j', '.t', '.s', '.i')))
        ]
        want = set(SKELETON_OBJS) | set(LUNG_OBJS) | set(skin_names) | set(LANDMARK_OBJS)
        dt.objects = sorted(want & avail)

    objs = {}
    for o in dt.objects:
        if o is None:
            continue
        bpy.context.collection.objects.link(o)
        objs[o.name] = o

    dg = bpy.context.evaluated_depsgraph_get()

    def collect_group(names):
        vs, fs = [], []
        off = 0
        for name in names:
            o = objs.get(name)
            if o is None or o.type != 'MESH':
                continue
            eo = o.evaluated_get(dg)
            me = bpy.data.meshes.new_from_object(eo)
            me.transform(o.matrix_world)
            bm = bmesh.new()
            bm.from_mesh(me)
            bmesh.ops.triangulate(bm, faces=bm.faces[:])
            bm.verts.ensure_lookup_table()
            if not len(bm.verts) or not len(bm.faces):
                bm.free()
                continue
            v = np.array([vt.co[:] for vt in bm.verts], dtype=np.float32)
            f = np.array([[vt.index for vt in fc.verts] for fc in bm.faces], dtype=np.int32) + off
            vs.append(v)
            fs.append(f)
            off += len(v)
            bm.free()
            bpy.data.meshes.remove(me)
        if not vs:
            return np.zeros((0, 3), np.float32), np.zeros((0, 3), np.int32)
        return np.vstack(vs), np.vstack(fs)

    skel_v, skel_f = collect_group(SKELETON_OBJS)
    lung_v, lung_f = collect_group(LUNG_OBJS)
    skin_v, skin_f = collect_group(sorted(skin_names))

    pins = {}
    for pname in LANDMARK_OBJS:
        o = objs.get(pname)
        if o is None:
            continue
        if o.type == 'MESH' and len(o.data.vertices):
            if pname.endswith('.i') and len(o.data.vertices) >= 2:
                v1 = (o.matrix_world @ o.data.vertices[1].co)[:]
                pins[pname] = {'mean': list(v1), 'max_z': list(v1)}
            else:
                eo = o.evaluated_get(dg)
                me = bpy.data.meshes.new_from_object(eo)
                me.transform(o.matrix_world)
                arr = np.array([v.co[:] for v in me.vertices], dtype=np.float64)
                bpy.data.meshes.remove(me)
                pins[pname] = {'mean': arr.mean(0).tolist(), 'max_z': arr[np.argmax(arr[:, 2])].tolist()}
        else:
            pins[pname] = {'mean': list(o.matrix_world.translation[:]), 'max_z': list(o.matrix_world.translation[:])}

    np.savez(
        os.path.join(CACHE, 'shell_raw.npz'),
        skel_v=skel_v, skel_f=skel_f,
        lung_v=lung_v, lung_f=lung_f,
        skin_v=skin_v, skin_f=skin_f,
    )
    with open(os.path.join(CACHE, 'shell_pins.json'), 'w') as fp:
        json.dump(pins, fp, indent=1)
    print(f'SHELL EXTRACT DONE: skel={len(skel_f)} tris, skin={len(skin_f)} tris, lung={len(lung_f)} tris, skin_objs={len(skin_names)}')


def run_process():
    import numpy as np
    import trimesh
    import fast_simplification

    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from process import GLB, vertex_normals

    os.makedirs(OUT_DIR, exist_ok=True)
    raw = np.load(os.path.join(CACHE, 'shell_raw.npz'))
    pins_raw = json.load(open(os.path.join(CACHE, 'shell_pins.json')))
    origin = np.array(BODY_ORIGIN, dtype=np.float64)

    def to_three(V):
        p = V.astype(np.float64) - origin
        return np.stack([p[:, 0], p[:, 2], -p[:, 1]], axis=1)

    def simplify_group(V, F, target_tris, is_skin=False):
        m = trimesh.Trimesh(V.astype(np.float32), F.astype(np.int32), process=True, validate=False)
        V2, F2 = np.asarray(m.vertices, np.float32), np.asarray(m.faces, np.int32)
        if len(F2) > target_tris:
            red = float(np.clip(1.0 - float(target_tris) / len(F2), 0.0, 0.96))
            V2, F2 = fast_simplification.simplify(V2, F2, red)
        ms = trimesh.Trimesh(V2, F2, process=True, validate=False)
        if is_skin:
            trimesh.repair.fix_normals(ms)
        Vt = to_three(np.asarray(ms.vertices))
        Ft = np.asarray(ms.faces, dtype=np.int32)
        return Vt, Ft

    skel_v, skel_f = simplify_group(raw['skel_v'], raw['skel_f'], 35000, is_skin=False)
    skin_v, skin_f = simplify_group(raw['skin_v'], raw['skin_f'], 28000, is_skin=True)
    lung_v, lung_f = simplify_group(raw['lung_v'], raw['lung_f'], 6000, is_skin=False)

    glb = GLB()
    manifest = []
    for sid, name, cat, Vt, Ft in [
        ('shell_skeleton', 'Full-body skeleton', 'bone', skel_v, skel_f),
        ('shell_lungs', 'Lungs (bilateral thoracic context)', 'lung', lung_v, lung_f),
        ('shell_skin', 'Full-body skin envelope', 'skin', skin_v, skin_f),
    ]:
        attrs = {'normal': vertex_normals(Vt, Ft)}
        if cat == 'bone':
            attrs['ao'] = np.ones(len(Vt), dtype=np.float32) * 0.92
        lo, hi = Vt.min(0), Vt.max(0)
        glb.add_mesh(sid, Vt, Ft, attrs, {'id': sid, 'name': name, 'category': cat})
        manifest.append({
            'id': sid,
            'name': name,
            'category': cat,
            'tris': int(len(Ft)),
            'center': ((lo + hi) / 2).round(5).tolist(),
            'min': lo.round(5).tolist(),
            'max': hi.round(5).tolist(),
        })
        print(f'  {sid:16s} tris={len(Ft):6d}')

    raw_glb = os.path.join(CACHE, 'body_shell_raw.glb')
    glb.write(raw_glb)

    def pin3(key, which='mean', side='mid'):
        v = pins_raw.get(key)
        if not v:
            return None
        p = to_three(np.array([v[which]]))[0].copy()
        if side == 'r':
            p[0] = -abs(p[0])
        elif side == 'l':
            p[0] = abs(p[0])
        elif side == 'mid':
            p[0] = 0.0
        return p.round(5).tolist()

    manub = pin3('Manubrium of sternum', 'max_z', 'mid') or [0.0, 0.39, 0.05]
    c6 = pin3('Cricoid cartilage', 'mean', 'mid') or [0.0, 0.48, 0.04]
    xiph = pin3('Xiphoid process', 'mean', 'mid') or [0.0, 0.24, 0.09]
    pub = pin3('Interpubic disc', 'mean', 'mid') or [0.0, -0.14, 0.03]
    umb = pin3('Umbilicus', 'mean', 'mid') or [0.0, (xiph[1] + pub[1]) * 0.5, 0.10]

    r_acr = pin3('Acromion.i', 'mean', 'r') or [-0.16, 0.43, -0.04]
    l_acr = [-r_acr[0], r_acr[1], r_acr[2]]
    r_cor = pin3('Coracoid process.i', 'mean', 'r') or [-0.15, 0.39, 0.02]
    l_cor = [-r_cor[0], r_cor[1], r_cor[2]]
    r_asis = pin3('Anterior superior iliac spine.i', 'mean', 'r') or [-0.12, -0.05, 0.07]
    l_asis = [-r_asis[0], r_asis[1], r_asis[2]]
    r_hip = pin3('Head of femur.i', 'mean', 'r') or [-0.075, -0.12, 0.0]
    l_hip = [-r_hip[0], r_hip[1], r_hip[2]]
    r_knee = pin3('Patella.r', 'mean', 'r') or [-0.086, -0.56, 0.01]
    l_knee = pin3('Patella.l', 'mean', 'l') or [0.086, -0.56, 0.01]
    r_ank = pin3('Medial malleolus.i', 'mean', 'r') or [-0.04, -0.92, -0.02]
    l_ank = [-r_ank[0], r_ank[1], r_ank[2]]

    landmarks = {
        'sternal_notch': manub,
        'c6_cricoid': c6,
        'r_acromion': r_acr,
        'l_acromion': l_acr,
        'r_coracoid': r_cor,
        'l_coracoid': l_cor,
        'xiphoid': xiph,
        'umbilicus': umb,
        'r_asis': r_asis,
        'l_asis': l_asis,
        'pubis': pub,
        'r_hip': r_hip,
        'l_hip': l_hip,
        'r_knee': r_knee,
        'l_knee': l_knee,
        'r_ankle': r_ank,
        'l_ankle': l_ank,
    }
    regions = {
        'neck_bp': {
            'ready': True,
            'podOriginBlender': [-0.085, 0.005, 1.410],
            'podWorldOffset': [-0.085, 0.410, -0.005],
            'boundsWorld': [[-0.32, 0.18, -0.14], [0.05, 0.60, 0.14]],
        },
        'thorax_abd': {
            'ready': False,
            'boundsWorld': [[-0.20, -0.04, -0.16], [0.20, 0.36, 0.16]],
        },
        'hip': {
            'ready': True,
            'podOriginBlender': [-0.082, 0.002, 0.865],
            'podWorldOffset': [-0.082, -0.135, -0.002],
            'boundsWorld': [[-0.22, -0.34, -0.16], [0.06, 0.13, 0.16]],
        },
        'lower_limb': {
            'ready': False,
            'boundsWorld': [[-0.20, -1.00, -0.16], [0.20, -0.25, 0.16]],
        },
    }
    out_man = {
        'origin_blender': BODY_ORIGIN,
        'structures': manifest,
        'landmarks': landmarks,
        'regions': regions,
    }
    with open(os.path.join(OUT_DIR, 'body_shell_manifest.json'), 'w') as fp:
        json.dump(out_man, fp, indent=1)
    print(f'SHELL PROCESS DONE -> {raw_glb} ({os.path.getsize(raw_glb) / 1e6:.2f} MB)')


if __name__ == '__main__':
    if '--extract' in sys.argv:
        run_extract()
    elif '--process' in sys.argv:
        run_process()
    else:
        print('Specify --extract (inside blender) or --process (inside venv python)')
