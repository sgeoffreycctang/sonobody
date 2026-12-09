"""Stage 1b (venv python): author structures that Z-Anatomy lacks.

~/.venv-sp/bin/python pipeline/author.py

All paths are expressed relative to trusted bony landmarks (AIIS, IPE, ASIS) and to
existing Z-Anatomy meshes, then snapped onto the relevant surfaces (bone, capsule,
fascia) so they follow the real geometry. Coordinates are Blender world space
(right side x < 0, medial = +x, anterior = -y, superior = +z, metres).

Anatomical basis (Short et al. 2018 RAPM; Gerhardt et al. 2012 CORR; Tran et al. 2019 RAPM;
Nielsen et al. 2018; Laumonerie et al. 2021):
  * femoral nerve high articular branches: leave the FN at / just below the inguinal
    ligament, pass deep through iliopsoas and reach the anterior capsule between the
    AIIS and the iliopubic eminence (the PENG target zone), distributing infero-laterally
  * accessory obturator nerve (~10-30 %): descends along the medial border of psoas,
    crosses the superior pubic ramus just medial to the IPE deep to pectineus, and
    supplies the anteromedial capsule
  * obturator nerve articular branch: from the nerve at/near the obturator canal to the
    inferomedial capsule (acetabular notch region)
  * nerve to quadratus femoris and superior gluteal nerve articular branches: posterior
    and posterosuperior capsule
  * deep circumflex iliac artery: from the distal EIA, runs laterally behind the inguinal
    ligament towards the ASIS, superficial to the fascia iliaca, then along the inner lip of
    the iliac crest (landmark for the supra-inguinal fascia iliaca block)
  * superficial circumflex iliac artery: from the FA ~1-2 cm below the inguinal ligament,
    runs laterally in the subcutaneous fat towards the ASIS, superficial to fascia lata
"""
import json, os
import numpy as np
import trimesh

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE = os.path.join(ROOT, '.cache')

raw = np.load(os.path.join(CACHE, 'zanat_raw.npz'))
meta = json.load(open(os.path.join(CACHE, 'zanat_raw.json')))
PIN = {k: np.array(v) for k, v in meta['pins'].items()}
AIIS, IPE, ASIS = PIN['Anterior inferior iliac spine'], PIN['Iliopubic eminence'], PIN['Anterior superior iliac spine']
ANT = np.array([0, -1.0, 0]); POST = -ANT; MED = np.array([1.0, 0, 0]); SUP = np.array([0, 0, 1.0])


def mesh(*ids):
    ms = [trimesh.Trimesh(raw[f'{i}__V'].astype(np.float64), raw[f'{i}__F'], process=False) for i in ids]
    return trimesh.util.concatenate(ms) if len(ms) > 1 else ms[0]


def verts(i):
    return raw[f'{i}__V'].astype(np.float64)


BONE_CAP = mesh('hip_bone', 'capsule')
CAPSULE = mesh('capsule')
FI = mesh('fascia_iliaca')
FL_ = mesh('fascia_lata')


def snap(q, m, off):
    """closest point on m to query q, pushed `off` metres back towards the query side"""
    c, d, _ = trimesh.proximity.closest_point(m, np.asarray([q]))
    c = c[0]; v = np.asarray(q) - c; n = np.linalg.norm(v)
    return c + (v / n if n > 1e-9 else np.zeros(3)) * off


def slab_center(i, z0, z1):
    V = verts(i); s = V[(V[:, 2] >= z0) & (V[:, 2] <= z1)]
    return s.mean(0) if len(s) else None


def catmull(P, step=0.0005):
    P = np.asarray(P, float)
    P = np.vstack([2 * P[0] - P[1], P, 2 * P[-1] - P[-2]])
    out = []
    for i in range(1, len(P) - 2):
        p0, p1, p2, p3 = P[i - 1], P[i], P[i + 1], P[i + 2]
        n = max(2, int(np.linalg.norm(p2 - p1) / step))
        for t in np.linspace(0, 1, n, endpoint=False):
            t2, t3 = t * t, t * t * t
            out.append(0.5 * ((2 * p1) + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t2 + (-p0 + 3 * p1 - 3 * p2 + p3) * t3))
    out.append(P[-2])
    return np.array(out)


def tube(P, r0, r1=None, seg=12):
    """Swept tube with parallel-transport frames, tapered r0 -> r1, closed with caps."""
    C = catmull(P)
    r1 = r0 if r1 is None else r1
    n = len(C)
    T = np.gradient(C, axis=0); T /= np.linalg.norm(T, axis=1, keepdims=True) + 1e-12
    a = np.cross(T[0], [0, 0, 1.0])
    if np.linalg.norm(a) < 1e-3: a = np.cross(T[0], [1.0, 0, 0])
    N = [a / np.linalg.norm(a)]
    for i in range(1, n):
        v = N[-1] - T[i] * np.dot(N[-1], T[i]); N.append(v / (np.linalg.norm(v) + 1e-12))
    N = np.array(N); B = np.cross(T, N)
    ang = np.linspace(0, 2 * np.pi, seg, endpoint=False)
    rad = np.linspace(r0, r1, n)
    V = (C[:, None, :] + rad[:, None, None] * (np.cos(ang)[None, :, None] * N[:, None, :] + np.sin(ang)[None, :, None] * B[:, None, :])).reshape(-1, 3)
    F = []
    for i in range(n - 1):
        for k in range(seg):
            a0, a1 = i * seg + k, i * seg + (k + 1) % seg
            b0, b1 = a0 + seg, a1 + seg
            F += [[a0, b0, a1], [a1, b0, b1]]
    c0, c1 = len(V), len(V) + 1
    V = np.vstack([V, C[0], C[-1]])
    for k in range(seg):
        F.append([c0, (k + 1) % seg, k])
        F.append([c1, (n - 1) * seg + k, (n - 1) * seg + (k + 1) % seg])
    m = trimesh.Trimesh(V, np.array(F), process=True)
    trimesh.repair.fix_normals(m)
    return np.asarray(m.vertices), np.asarray(m.faces)


S = []          # structure metadata
OUT = {}


def add(sid, name, cat, P, r0, r1=None, note=''):
    V, F = tube(P, r0, r1)
    OUT[f'{sid}__V'] = V.astype(np.float32); OUT[f'{sid}__F'] = F.astype(np.int32)
    OUT[f'{sid}__FL'] = np.zeros(len(F), np.uint8)
    S.append({'id': sid, 'name': name, 'category': cat, 'note': note})
    L = np.linalg.norm(np.diff(catmull(P), axis=0), axis=1).sum()
    print(f'{sid:12s} {cat:16s} pts={len(P)} length={L*1000:.0f} mm  tris={len(F)}')


# ---------------------------------------------------------------- FN articular branches
fn_hi = slab_center('fn', 0.897, 0.905)
for k, (t, zdrop, name) in enumerate([(0.32, 0.020, 'lateral'), (0.62, 0.016, 'medial')]):
    on_bone = snap(AIIS + (IPE - AIIS) * t + ANT * 0.03, BONE_CAP, 0.0012)
    mid = fn_hi + (on_bone - fn_hi) * 0.5 + SUP * -0.002 + POST * 0.002
    cap1 = snap(on_bone - SUP * zdrop * 0.5 + ANT * 0.03, CAPSULE, 0.0009)
    cap2 = snap(on_bone - SUP * zdrop + ANT * 0.03 + MED * (-0.004 if k == 0 else 0.002), CAPSULE, 0.0008)
    add(f'fn_art_{k+1}', f'Femoral nerve articular branch ({name})', 'articular_nerve',
        [fn_hi, mid, on_bone, cap1, cap2], 0.00065, 0.00035,
        'High articular branch: deep through iliopsoas to the anterior capsule between AIIS and IPE (PENG target).')

# ---------------------------------------------------------------- accessory obturator nerve
ps = verts('psoas'); band = ps[(ps[:, 2] > 0.925) & (ps[:, 2] < 0.935)]
aon0 = band[np.argmax(band[:, 0])] + MED * 0.003
aon1 = snap(IPE + MED * 0.012 + SUP * 0.014 + ANT * 0.02, BONE_CAP, 0.0015)
aon2 = snap(IPE + MED * 0.010 + SUP * -0.003 + ANT * 0.03, BONE_CAP, 0.0012)
aon3 = snap(IPE + MED * 0.002 + SUP * -0.014 + ANT * 0.03, BONE_CAP, 0.0010)
aon4 = snap(IPE + MED * -0.006 + SUP * -0.024 + ANT * 0.03, CAPSULE, 0.0008)
add('aon', 'Accessory obturator nerve (variant, ~10-30%)', 'articular_nerve', [aon0, aon1, aon2, aon3, aon4], 0.0009, 0.0004,
    'Descends along the medial psoas border, crosses the superior pubic ramus medial to the IPE deep to pectineus.')

# ---------------------------------------------------------------- obturator nerve articular branch
obn = verts('obn'); sl = obn[(obn[:, 2] > 0.858) & (obn[:, 2] < 0.868)]
on0 = sl.mean(0)
on_t = snap(np.array([-0.078, 0.004, 0.842]) + ANT * 0.02, CAPSULE, 0.0008)
on_mid = snap((on0 + on_t) / 2 + ANT * 0.02, BONE_CAP, 0.0015)
add('obn_art', 'Obturator nerve articular branch', 'articular_nerve', [on0, on_mid, on_t], 0.0006, 0.00035,
    'From the obturator nerve at the obturator canal to the inferomedial capsule.')

# ---------------------------------------------------------------- NQF & SGN articular branches
cap_c = CAPSULE.vertices.mean(0)
for sid, src, name, side in [('nqf_art', 'nqf', 'Nerve to quadratus femoris articular branch', np.array([0, 1.0, -0.4])),
                             ('sgn_art', 'sgn', 'Superior gluteal nerve articular branch', np.array([0, 0.8, 0.8]))]:
    V = verts(src)
    d = trimesh.proximity.closest_point(CAPSULE, V[::4])[1]
    i = int(np.argmin(d)) * 4
    p0 = V[i]
    q = cap_c + side / np.linalg.norm(side) * 0.04
    t1 = snap(p0 + (q - p0) * 0.3, CAPSULE, 0.0008)
    t2 = snap(t1 + MED * -0.008 + SUP * -0.004 + POST * 0.02, CAPSULE, 0.0008)
    add(sid, name, 'articular_nerve', [p0, (p0 + t1) / 2 + POST * 0.001, t1, t2], 0.0006, 0.00035)

# ---------------------------------------------------------------- DCIA
eia = verts('eia'); e0 = eia[eia[:, 2] < eia[:, 2].min() + 0.004].mean(0)
pts = [e0]
for t, dz in [(0.3, 0.006), (0.6, 0.009), (0.85, 0.010)]:
    q = e0 + (ASIS - e0) * t + SUP * dz + POST * 0.012
    pts.append(snap(q + ANT * 0.03, FI, 0.0016))
pts.append(snap(ASIS + MED * 0.010 + POST * 0.014 + SUP * 0.006 + ANT * 0.03, FI, 0.0016))
pts.append(snap(ASIS + MED * 0.016 + POST * 0.034 + SUP * 0.014 + ANT * 0.03, FI, 0.0016))
add('dcia', 'Deep circumflex iliac artery', 'artery', pts, 0.0011, 0.0008,
    'Superficial to fascia iliaca, cranial to the inguinal ligament, towards the ASIS (S-FICB landmark).')

# ---------------------------------------------------------------- SCIA
fa = verts('fa'); f0 = fa[(fa[:, 2] > 0.868) & (fa[:, 2] < 0.874)]
f0 = f0[np.argmin(f0[:, 1])] if len(f0) else fa.mean(0)
tgt = ASIS + MED * 0.012 + SUP * -0.022
pts = [f0]
for t in (0.25, 0.5, 0.75, 1.0):
    q = f0 + (tgt - f0) * t
    pts.append(snap(q + ANT * 0.03, FL_, 0.0028))
add('scia', 'Superficial circumflex iliac artery', 'artery', pts, 0.0008, 0.0005,
    'Subcutaneous, superficial to fascia lata, running from the femoral artery towards the ASIS.')

# ---------------------------------------------------------------- psoas major tendon
# Intramuscular tendon (Tatu 2001; Guillin 2012): forms in the posterolateral psoas above the
# pelvic brim, lies directly on bone in the groove just lateral to the iliopubic eminence (the
# hyperechoic oval of the PENG view), crosses the anterior capsule, inserts on the lesser trochanter.
FEMUR = mesh('femur')
LT = PIN['Lesser trochanter']


def psoas_pt(z, fx, fy):
    b = ps[np.abs(ps[:, 2] - z) < 0.003]
    lo, hi = b.min(0), b.max(0)
    return np.array([lo[0] + (hi[0] - lo[0]) * fx, lo[1] + (hi[1] - lo[1]) * fy, z])


pt0 = psoas_pt(0.935, 0.35, 0.62)
pt1 = psoas_pt(0.912, 0.30, 0.66)
pt2 = snap(AIIS + (IPE - AIIS) * 0.68 + SUP * 0.004 + ANT * 0.03, BONE_CAP, 0.0036)
pt3 = snap(AIIS + (IPE - AIIS) * 0.66 - SUP * 0.022 + ANT * 0.03, BONE_CAP, 0.0038)
pt4 = snap(LT + ANT * 0.02 + SUP * 0.025, FEMUR, 0.004)
pt5 = snap(LT + ANT * 0.01, FEMUR, 0.002)
add('psoas_tendon', 'Psoas major tendon', 'ligament', [pt0, pt1, pt2, pt3, pt4, pt5], 0.0026, 0.0038,
    'Intramuscular tendon on the posterolateral psoas; lies on bone in the groove lateral to the IPE (PENG landmark).')

np.savez_compressed(os.path.join(CACHE, 'authored.npz'), **OUT)
json.dump({'structures': S}, open(os.path.join(CACHE, 'authored.json'), 'w'), indent=1)
print('authored', len(S), 'structures')
