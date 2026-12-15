import os, sys, bpy, mathutils
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from config import resolve_blend_path
B = str(resolve_blend_path(must_exist=True))
names=['Hip bone.r','Femur.r','Iliacus muscle.r','Psoas major.r','Sartorius muscle.r','Femoral nerve.r','Femoral artery.r','Iliacus muscle.or','Iliopsoas muscle.er','Anterior inferior iliac spine.i','Iliopubic eminence.i','Iliopsoas fascia.r','Fascia lata.r','Articular capsule of hip joint.r','Rectus femoris muscle.or','Lateral femoral cutaneous nerve.r']
with bpy.data.libraries.load(B, link=False) as (df, dt):
    av=set(df.objects); dt.objects=[n for n in names if n in av]
    print('missing',[n for n in names if n not in av])
for o in dt.objects:
    if o is None: continue
    bpy.context.collection.objects.link(o)
    bb=[o.matrix_world @ mathutils.Vector(b) for b in o.bound_box]
    xs=[p.x for p in bb]
    info=f"{o.name}: type={o.type} x=[{min(xs):.3f},{max(xs):.3f}] mods={[ (m.type, getattr(m,'levels',None)) for m in o.modifiers]} mats={[m.name for m in o.data.materials if m][:6]} parent={o.parent.name if o.parent else None}"
    if o.type=='CURVE':
        c=o.data; sp=c.splines[0]
        pts=sp.bezier_points if sp.type=='BEZIER' else sp.points
        info+=f" bevel={c.bevel_depth} bevobj={c.bevel_object} res={c.resolution_u} nspl={len(c.splines)} radii={[round(p.radius,2) for p in pts][:6]} type={sp.type}"
    else:
        info+=f" v={len(o.data.vertices)} f={len(o.data.polygons)}"
    print(info)
