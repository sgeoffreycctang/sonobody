"""Build the lightweight full-body 3D mannequin shell (body_shell.glb + body_shell_manifest.json).

Usage:
  PYTHONPATH=/home/antigravity/.venv-sp/lib/python3.12/site-packages blender --background --python pipeline/build_body_shell.py -- --extract
  /home/antigravity/.venv-sp/bin/python pipeline/build_body_shell.py --process
  /home/antigravity/.venv-sp/bin/python pipeline/pack_glb_with_fibres.py .cache/body_shell_raw.glb public/models/body_shell.glb
  # (runs gltfpack -km -kn -kv -ke -cc -vp 16 -vn 10 -vtf -vc 8 and mirrors node/mesh extras)
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from config import BLEND_PATH, CACHE_DIR, MODELS_DIR, POD_SPECS  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE = str(CACHE_DIR)
OUT_DIR = str(MODELS_DIR)
BODY_ORIGIN = [0.0, 0.0, 1.000]  # Three.js world = (bx, bz - 1.0, -by)

# Mandatory strict license block: NEVER extract CC BY-NC / NC-SA objects from Z-Anatomy
_NC_BLOCKED_RE = re.compile(
    r'kidney|renal\s+pelvis|cochlea|vestibul|semicircular|malleus|incus|stapes|tympanic',
    re.IGNORECASE,
)
_SKIN_EXCLUDE_RE = re.compile(
    r'^(Hairs\b|Pubic hairs|Eyebrow\.|Eyelashes\.|Nail plate|Perionyx)',
    re.IGNORECASE,
)

SKELETON_OBJS = [
    'Frontal bone', 'Occipital bone', 'Mandible', 'Hyoid bone',
    'Parietal bone.r', 'Parietal bone.l', 'Temporal bone.r', 'Temporal bone.l',
    'Maxilla.r', 'Maxilla.l', 'Zygomatic bone.r', 'Zygomatic bone.l',
    'Sphenoid bone', 'Ethmoid bone', 'Vomer',
    'Nasal bone.r', 'Nasal bone.l',
    'Lacrimal bone.r', 'Lacrimal bone.l',
    'Palatine bone.r', 'Palatine bone.l',
    'Inferior nasal concha bone.r', 'Inferior nasal concha bone.l',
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
    'Scaphoid bone', 'Lunate bone', 'Triquetrum bone', 'Pisiform bone',
    'Trapezium bone', 'Trapezoid bone', 'Capitate bone', 'Hamate bone',
    'Hip bone', 'Femur', 'Patella', 'Tibia', 'Fibula',
    'Talus', 'Calcaneus', 'Navicular bone', 'Cuboid bone',
    'Medial cuneiform bone', 'Intermediate cuneiform bone', 'Lateral cuneiform bone',
]:
    SKELETON_OBJS.extend([f'{paired}.r', f'{paired}.l'])
for ord_name in ['First', 'Second', 'Third', 'Fourth', 'Fifth']:
    SKELETON_OBJS.extend([
        f'{ord_name} metacarpal bone.r', f'{ord_name} metacarpal bone.l',
        f'{ord_name} metatarsal bone.r', f'{ord_name} metatarsal bone.l',
    ])
for digit_name in ['first', 'second', 'third', 'fourth', 'fifth']:
    for limb_region in ('hand', 'foot'):
        SKELETON_OBJS.extend([
            f'Proximal phalanx of {digit_name} finger of {limb_region}.r',
            f'Proximal phalanx of {digit_name} finger of {limb_region}.l',
            f'Distal phalanx of {digit_name} finger of {limb_region}.r',
            f'Distal phalanx of {digit_name} finger of {limb_region}.l',
        ])
        if digit_name != 'first':
            SKELETON_OBJS.extend([
                f'Middle phalanx of {digit_name} finger of {limb_region}.r',
                f'Middle phalanx of {digit_name} finger of {limb_region}.l',
            ])

LUNG_OBJS = [
    'Superior lobe of right lung', 'Middle lobe of right lung', 'Inferior lobe of right lung',
    'Superior lobe of left lung', 'Inferior lobe of left lung',
]
TRACHEA_OBJS = ['Trachea']
HEART_OBJS = ['Right atrium', 'Left atrium', 'Right ventricle', 'Left ventricle']
LIVER_OBJS = ['Liver']
SPLEEN_OBJS = ['Spleen']
STOMACH_OBJS = ['Stomach']
BLADDER_OBJS = ['Urinary bladder']
EYES_OBJS = ['Sclera.r', 'Sclera.l', 'Cornea.r', 'Cornea.l', 'Iris.r', 'Iris.l']
TONGUE_OBJS = ['Tongue']

ORGAN_GROUPS = {
    'lung': LUNG_OBJS,
    'trachea': TRACHEA_OBJS,
    'heart': HEART_OBJS,
    'liver': LIVER_OBJS,
    'spleen': SPLEEN_OBJS,
    'stomach': STOMACH_OBJS,
    'bladder': BLADDER_OBJS,
    'eyes': EYES_OBJS,
    'tongue': TONGUE_OBJS,
}

LANDMARK_OBJS = [
    'Manubrium of sternum', 'Cricoid cartilage', 'Thyroid cartilage',
    'Xiphoid process', 'Umbilicus.r', 'Interpubic disc',
    'Acromion.i', 'Coracoid process.i',
    'Anterior superior iliac spine.i', 'Head of femur.i',
    'Patella.r', 'Patella.l',
    'Medial malleolus.i', 'Pubic tubercle.i',
]


def _assert_no_nc_objects(names, context=''):
    blocked = [n for n in names if _NC_BLOCKED_RE.search(n)]
    if blocked:
        raise RuntimeError(f'LICENSE VIOLATION: NC-blocked object(s) in {context}: {blocked}')


def run_extract():
    import bpy
    import bmesh
    import numpy as np

    all_static = list(SKELETON_OBJS) + list(LANDMARK_OBJS)
    for grp in ORGAN_GROUPS.values():
        all_static.extend(grp)
    _assert_no_nc_objects(all_static, 'body_shell static lists')

    os.makedirs(CACHE, exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    with bpy.data.libraries.load(BLEND_PATH, link=False) as (df, dt):
        avail = set(df.objects)
        want = set(all_static)
        missing_static = sorted(want - avail)
        dt.objects = sorted(want & avail)
        if '9: Regions of human body' in df.collections:
            dt.collections = ['9: Regions of human body']
        else:
            missing_static.append('COL:9: Regions of human body')

    objs = {}
    for o in dt.objects:
        if o is None:
            continue
        _assert_no_nc_objects([o.name], 'dt.objects')
        if o.name not in bpy.context.collection.objects:
            bpy.context.collection.objects.link(o)
        objs[o.name] = o

    skin_names = []
    skin_col = bpy.data.collections.get('9: Regions of human body')
    if skin_col is not None:
        seen_skin = set()
        for o in skin_col.all_objects:
            if o is None or o.name in seen_skin:
                continue
            seen_skin.add(o.name)
            if o.type != 'MESH':
                continue
            if any(o.name.endswith(s) for s in ('.g', '.j', '.t', '.s', '.i')):
                continue
            if _SKIN_EXCLUDE_RE.search(o.name):
                continue
            if _NC_BLOCKED_RE.search(o.name):
                continue
            skin_names.append(o.name)
            if o.name not in bpy.context.collection.objects:
                bpy.context.collection.objects.link(o)
            objs[o.name] = o
    skin_names = sorted(skin_names)
    _assert_no_nc_objects(skin_names, 'skin_names')

    dg = bpy.context.evaluated_depsgraph_get()

    def collect_group(names, weld_dist=0.0):
        bm_all = bmesh.new()
        n_used = 0
        for name in names:
            o = objs.get(name)
            if o is None or o.type != 'MESH':
                continue
            eo = o.evaluated_get(dg)
            me = bpy.data.meshes.new_from_object(eo)
            me.transform(o.matrix_world)
            if len(me.polygons):
                bm_all.from_mesh(me)
                n_used += 1
            bpy.data.meshes.remove(me)
        if not len(bm_all.verts) or not len(bm_all.faces):
            bm_all.free()
            return np.zeros((0, 3), np.float32), np.zeros((0, 3), np.int32), n_used
        bmesh.ops.triangulate(bm_all, faces=bm_all.faces[:])
        if weld_dist > 0.0:
            bmesh.ops.remove_doubles(bm_all, verts=bm_all.verts[:], dist=weld_dist)
        bm_all.verts.ensure_lookup_table()
        bm_all.faces.ensure_lookup_table()
        v = np.array([vt.co[:] for vt in bm_all.verts], dtype=np.float32)
        f = np.array([[vt.index for vt in fc.verts] for fc in bm_all.faces if len(fc.verts) == 3], dtype=np.int32)
        bm_all.free()
        return v, f, n_used

    skel_v, skel_f, skel_n = collect_group(SKELETON_OBJS)
    skin_v, skin_f, skin_n = collect_group(skin_names, weld_dist=0.0008)
    npz_payload = {
        'skel_v': skel_v, 'skel_f': skel_f,
        'skin_v': skin_v, 'skin_f': skin_f,
    }
    grp_counts = {'skeleton': {'objs': skel_n, 'tris': int(len(skel_f))}, 'skin': {'objs': skin_n, 'tris': int(len(skin_f))}}
    for key, obj_list in ORGAN_GROUPS.items():
        gv, gf, gn = collect_group(obj_list)
        npz_payload[f'{key}_v'] = gv
        npz_payload[f'{key}_f'] = gf
        grp_counts[key] = {'objs': gn, 'tris': int(len(gf))}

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

    np.savez(os.path.join(CACHE, 'shell_raw.npz'), **npz_payload)
    with open(os.path.join(CACHE, 'shell_pins.json'), 'w') as fp:
        json.dump(pins, fp, indent=1)
    audit = {
        'nc_blocked': 0,
        'missing_static': missing_static,
        'skin_objs_selected': len(skin_names),
        'skin_has_scalp_vertex': any('Frontal region' in n or 'Parietal region' in n or 'Occipital region' in n for n in skin_names),
        'groups': grp_counts,
        'pins_extracted': len(pins),
    }
    with open(os.path.join(CACHE, 'shell_extract_audit.json'), 'w') as fp:
        json.dump(audit, fp, indent=1)
    print(
        f'SHELL EXTRACT DONE: skel={len(skel_f)} tris ({skel_n} objs), '
        f'skin={len(skin_f)} tris ({skin_n} objs), '
        + ', '.join(f'{k}={grp_counts[k]["tris"]}' for k in ORGAN_GROUPS)
        + f', missing={len(missing_static)}, nc_blocked=0'
    )


def run_process():
    import numpy as np
    import trimesh
    import fast_simplification

    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from process import GLB, vertex_normals
    from lossless_geometry import edge_length_percentiles_mm, subdivide_curved_anatomical_surface
    from mesh_repair import welded_topology_stats

    os.makedirs(OUT_DIR, exist_ok=True)
    raw = np.load(os.path.join(CACHE, 'shell_raw.npz'))
    pins_raw = json.load(open(os.path.join(CACHE, 'shell_pins.json')))
    origin = np.array(BODY_ORIGIN, dtype=np.float64)

    def to_three(V):
        p = V.astype(np.float64) - origin
        return np.stack([p[:, 0], p[:, 2], -p[:, 1]], axis=1)

    def _drop_degenerate_faces(V, F):
        if len(F) == 0:
            return V, F
        v0, v1, v2 = V[F[:, 0]], V[F[:, 1]], V[F[:, 2]]
        area2 = np.linalg.norm(np.cross(v1 - v0, v2 - v0), axis=1)
        valid = (F[:, 0] != F[:, 1]) & (F[:, 1] != F[:, 2]) & (F[:, 2] != F[:, 0]) & (area2 > 1e-16)
        if np.all(valid):
            return V, F
        Fk = F[valid]
        used = np.unique(Fk.ravel())
        remap = np.full(len(V), -1, dtype=np.int64)
        remap[used] = np.arange(len(used), dtype=np.int64)
        return V[used], remap[Fk]

    def simplify_group(V, F, target_tris, is_skin=False, subdivide_coarse=False):
        if len(V) == 0 or len(F) == 0:
            return np.zeros((0, 3), np.float64), np.zeros((0, 3), np.int32)
        m = trimesh.Trimesh(V.astype(np.float64), F.astype(np.int64), process=True, validate=False)
        V2, F2 = _drop_degenerate_faces(np.asarray(m.vertices, np.float64), np.asarray(m.faces, np.int64))
        # Apply welded PN-Hermite 1-to-4 curved subdivision on coarse groups prior to decimation
        # (respects max_verts=58000 guard inside subdivide_curved_anatomical_surface).
        if subdivide_coarse and len(V2) < 12000:
            V2, F2, _ = subdivide_curved_anatomical_surface(V2, F2, passes=1, max_verts=58000)
        if len(F2) > target_tris:
            red = float(np.clip(1.0 - float(target_tris) / len(F2), 0.0, 0.96))
            Vs, Fs = fast_simplification.simplify(V2.astype(np.float32), F2.astype(np.int32), red)
            V2, F2 = Vs.astype(np.float64), Fs.astype(np.int64)
        ms = trimesh.Trimesh(V2, F2, process=True, validate=False)
        if is_skin:
            trimesh.repair.fix_normals(ms)
        Vf, Ff = _drop_degenerate_faces(np.asarray(ms.vertices, np.float64), np.asarray(ms.faces, np.int64))
        if len(Vf) >= 58000:
            raise RuntimeError(f'body_shell group exceeded uint16 vertex safety cap: {len(Vf)} >= 58000')
        Vt = to_three(Vf)
        Ft = Ff.astype(np.int32)
        return Vt, Ft

    # (raw_key, id, label, category, target_tris, is_skin, subdivide_coarse)
    specs = [
        ('skel', 'shell_skeleton', 'Full-body skeleton', 'bone', 92000, False, True),
        ('lung', 'shell_lungs', 'Lungs (3-lobe R / 2-lobe L)', 'lung', 14000, False, True),
        ('trachea', 'shell_trachea', 'Trachea', 'airway', 4200, False, True),
        ('heart', 'shell_heart', 'Heart (4-chamber silhouette)', 'heart', 8000, False, True),
        ('liver', 'shell_liver', 'Liver', 'gland', 6000, False, True),
        ('spleen', 'shell_spleen', 'Spleen', 'gland', 3500, False, True),
        ('stomach', 'shell_stomach', 'Stomach', 'bowel', 4500, False, True),
        ('bladder', 'shell_bladder', 'Urinary bladder', 'fluid_viscus', 3800, False, True),
        ('eyes', 'shell_eyes', 'Eyes (bilateral globes)', 'eye', 3800, False, False),
        ('tongue', 'shell_tongue', 'Tongue', 'muscle', 2800, False, True),
        ('skin', 'shell_skin', 'Full-body skin envelope', 'skin', 66000, True, True),
    ]

    glb = GLB()
    manifest = []
    for key, sid, name, cat, target_tris, is_skin, sub_c in specs:
        if f'{key}_v' not in raw.files or f'{key}_f' not in raw.files:
            continue
        Vt, Ft = simplify_group(
            raw[f'{key}_v'], raw[f'{key}_f'], target_tris,
            is_skin=is_skin, subdivide_coarse=sub_c,
        )
        if len(Ft) == 0:
            continue
        p50, p95, mx = edge_length_percentiles_mm(Vt, Ft)
        dup_v, degen_f, open_e, nonman_e, comps, _ = welded_topology_stats(Vt, Ft.astype(np.int64))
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
        print(
            f'  {sid:16s} verts={len(Vt):5d} tris={len(Ft):6d} '
            f'p50={p50:5.2f}mm p95={p95:5.2f}mm max={mx:6.2f}mm '
            f'deg={degen_f} nm={nonman_e} open={open_e} comps={comps}'
        )

    # Inject clean-room NLM VH Female bilateral kidneys (0 Z-Anatomy NC geometry!)
    thorax_raw_p = os.path.join(CACHE, 'v570_backup', 'thorax_abd_v1_raw.glb')
    if not os.path.isfile(thorax_raw_p):
        thorax_raw_p = os.path.join(CACHE, 'thorax_abd_v1_raw.glb')
    if os.path.isfile(thorax_raw_p):
        t_scene = trimesh.load(thorax_raw_p, force='scene', process=False)
        t_off = np.array(POD_SPECS['thorax_abd']['pod_world_offset'], dtype=np.float64)
        kv_list, kf_list = [], []
        v_off = 0
        for kid_id in ('kidney', 'kidney_r', 'kidney_l'):
            if kid_id in t_scene.graph.nodes_geometry:
                tf, gname = t_scene.graph[kid_id]
                gm = t_scene.geometry[gname]
                vv = trimesh.transformations.transform_points(np.asarray(gm.vertices, np.float64), tf) + t_off
                ff = np.asarray(gm.faces, np.int64)
                kv_list.append(vv)
                kf_list.append(ff + v_off)
                v_off += len(vv)
        if kv_list:
            kv = np.vstack(kv_list)
            kf = np.vstack(kf_list)
            # simplify each pair cleanly if > 3200 tris
            if len(kf) > 3200:
                red = float(np.clip(1.0 - 3200.0 / len(kf), 0.0, 0.90))
                vs, fs = fast_simplification.simplify(kv.astype(np.float32), kf.astype(np.int32), red)
                kv, kf = vs.astype(np.float64), fs.astype(np.int64)
            mk = trimesh.Trimesh(kv, kf, process=True, validate=False)
            Vt_k, Ft_k = _drop_degenerate_faces(np.asarray(mk.vertices, np.float64), np.asarray(mk.faces, np.int64))
            Ft_k = Ft_k.astype(np.int32)
            p50, p95, mx = edge_length_percentiles_mm(Vt_k, Ft_k)
            dup_v, degen_f, open_e, nonman_e, comps, _ = welded_topology_stats(Vt_k, Ft_k.astype(np.int64))
            attrs_k = {'normal': vertex_normals(Vt_k, Ft_k)}
            lo, hi = Vt_k.min(0), Vt_k.max(0)
            glb.add_mesh(
                'shell_kidneys', Vt_k, Ft_k, attrs_k,
                {'id': 'shell_kidneys', 'name': 'Kidneys (clean-room NLM VH reference)', 'category': 'viscus'},
            )
            manifest.append({
                'id': 'shell_kidneys',
                'name': 'Kidneys (clean-room NLM VH reference)',
                'category': 'viscus',
                'tris': int(len(Ft_k)),
                'center': ((lo + hi) / 2).round(5).tolist(),
                'min': lo.round(5).tolist(),
                'max': hi.round(5).tolist(),
            })
            print(
                f'  {"shell_kidneys":16s} verts={len(Vt_k):5d} tris={len(Ft_k):6d} '
                f'p50={p50:5.2f}mm p95={p95:5.2f}mm max={mx:6.2f}mm '
                f'deg={degen_f} nm={nonman_e} open={open_e} comps={comps}'
            )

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
    umb = pin3('Umbilicus.r', 'mean', 'mid') or pin3('Umbilicus', 'mean', 'mid') or [0.0, (xiph[1] + pub[1]) * 0.5, 0.10]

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
    bounds_map = {
        'head_face': [[-0.14, 0.42, -0.14], [0.14, 0.72, 0.14]],
        'neck_bp': [[-0.255, 0.18, -0.18], [0.255, 0.60, 0.18]],
        'thorax_abd': [[-0.24, -0.02, -0.16], [0.24, 0.36, 0.16]],
        'spine_pain': [[-0.245, -0.20, -0.17], [0.245, 0.16, 0.15]],
        'hip': [[-0.25, -0.28, -0.18], [0.25, 0.08, 0.16]],
        'lower_limb': [[-0.23, -1.002, -0.18], [0.23, -0.16, 0.18]],
        'upper_limb': [[-0.38, -0.32, -0.18], [0.38, 0.36, 0.18]],
    }
    regions = {}
    for pod_id, spec in POD_SPECS.items():
        regions[pod_id] = {
            'ready': True,
            'podOriginBlender': list(spec['origin_blender']),
            'podWorldOffset': list(spec['pod_world_offset']),
            'boundsWorld': bounds_map[pod_id],
        }
    out_man = {
        'origin_blender': BODY_ORIGIN,
        'structures': manifest,
        'landmarks': landmarks,
        'regions': regions,
    }
    with open(os.path.join(OUT_DIR, 'body_shell_manifest.json'), 'w', encoding='utf-8') as fp:
        json.dump(out_man, fp, separators=(',', ':'), ensure_ascii=False)
    print(f'SHELL PROCESS DONE -> {raw_glb} ({os.path.getsize(raw_glb) / 1e6:.2f} MB)')


if __name__ == '__main__':
    if '--extract' in sys.argv:
        run_extract()
    elif '--process' in sys.argv:
        run_process()
    else:
        print('Specify --extract (inside blender) or --process (inside venv python)')

