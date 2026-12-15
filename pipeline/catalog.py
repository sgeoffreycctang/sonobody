"""SonoPelvis v2 structure catalog (right hemipelvis, Z-Anatomy source names).

Each entry: (source_object_name, id, display_name, category, subsurf_levels)
Categories drive both the 3D illustration material and the acoustic tissue model.
"""

from config import BLEND_PATH  # noqa: E402

# Region of interest (Blender world Z, metres). Generous so PENG, FICB, IA hip, PHPN, IMA all fit.
Z_MIN = 0.66
Z_MAX = 1.13

S = []
def add(src, sid, name, cat, sub=1):
    S.append((src, sid, name, cat, sub))

# ---------------- Bones & cartilage ----------------
add('Hip bone.r', 'hip_bone', 'Hip bone (ilium, ischium, pubis)', 'bone', 2)
add('Femur.r', 'femur', 'Femur', 'bone', 2)
add('Sacrum', 'sacrum', 'Sacrum', 'bone', 1)
add('Coccyx', 'coccyx', 'Coccyx', 'bone', 1)
add('Vertebra L4', 'l4', 'L4 vertebra', 'bone', 1)
add('Vertebra L5', 'l5', 'L5 vertebra', 'bone', 1)
add('Intervertebral disc L4-L5', 'disc_l45', 'L4–L5 disc', 'cartilage', 1)
add('Intervertebral disc L5-S1', 'disc_l5s1', 'L5–S1 disc', 'cartilage', 1)
add('Interpubic disc', 'interpubic_disc', 'Interpubic disc', 'cartilage', 1)
add('Acetabular labrum.r', 'labrum', 'Acetabular labrum', 'labrum', 2)
add('Triradiate cartilage.r', 'triradiate', 'Triradiate cartilage', 'cartilage', 1)

# ---------------- Joint capsule & ligaments ----------------
add('Articular capsule of hip joint.r', 'capsule', 'Hip joint capsule', 'capsule', 2)
add('Transverse part of iliofemoral ligament.r', 'iflig_t', 'Iliofemoral ligament (transverse part)', 'ligament', 2)
add('Descending part of iliofemoral ligament.r', 'iflig_d', 'Iliofemoral ligament (descending part)', 'ligament', 2)
add('Pubofemoral ligament.r', 'pflig', 'Pubofemoral ligament', 'ligament', 2)
add('Ischiofemoral ligament.r', 'isflig', 'Ischiofemoral ligament', 'ligament', 2)
add('Zona orbicularis.r', 'zona', 'Zona orbicularis', 'ligament', 1)
add('Transverse acetabular ligament.r', 'tal', 'Transverse acetabular ligament', 'ligament', 2)
add('Ligament of head of femur.r', 'lig_teres', 'Ligament of head of femur', 'ligament', 1)
add('Frenula capsulae.r', 'frenula', 'Frenula capsulae (retinacula)', 'ligament', 1)
add('Inguinal ligament.r', 'inguinal_lig', 'Inguinal ligament', 'ligament', 1)
add('Obturator membrane.r', 'obt_membrane', 'Obturator membrane', 'ligament', 1)
add('Sacrotuberous ligament.r', 'sacrotuberous', 'Sacrotuberous ligament', 'ligament', 1)
add('Sacrospinous ligament.r', 'sacrospinous', 'Sacrospinous ligament', 'ligament', 1)
add('Anterior sacro-iliac ligament.r', 'asil', 'Anterior sacro-iliac ligament', 'ligament', 1)
add('Posterior sacro-iliac ligament.r', 'psil', 'Posterior sacro-iliac ligament', 'ligament', 1)
add('Iliolumbar ligament.r', 'iliolumbar_lig', 'Iliolumbar ligament', 'ligament', 1)

# ---------------- Bursae ----------------
add('(Iliopectineal bursa).r', 'iliopect_bursa', 'Iliopectineal (iliopsoas) bursa', 'bursa', 1)
add('Subtendinous bursa of iliacus muscle.r', 'iliacus_bursa', 'Subtendinous bursa of iliacus', 'bursa', 1)
add('Trochanteric bursa of gluteus maximus muscle.r', 'troch_bursa_gmax', 'Trochanteric bursa (gluteus maximus)', 'bursa', 1)
add('Trochanteric bursa of gluteus medius muscle.r', 'troch_bursa_gmed', 'Trochanteric bursa (gluteus medius)', 'bursa', 1)
add('Trochanteric bursa of gluteus minimus muscle.r', 'troch_bursa_gmin', 'Trochanteric bursa (gluteus minimus)', 'bursa', 1)
add('Subcutaneous trochanteric bursa.r', 'subcut_troch_bursa', 'Subcutaneous trochanteric bursa', 'bursa', 1)
add('Sciatic bursa of obturator internus.r', 'oi_sciatic_bursa', 'Sciatic bursa of obturator internus', 'bursa', 1)
add('Subtendinous bursa of obturator internus.r', 'oi_subtend_bursa', 'Subtendinous bursa of obturator internus', 'bursa', 1)
add('Bursa of piriformis muscle.r', 'piriformis_bursa', 'Bursa of piriformis', 'bursa', 1)
add('Intermuscular gluteal bursae.r', 'glut_im_bursae', 'Intermuscular gluteal bursae', 'bursa', 1)
add('Sciatic bursa of gluteus maximus muscle.r', 'gmax_sciatic_bursa', 'Sciatic bursa of gluteus maximus', 'bursa', 1)

# ---------------- Fasciae ----------------
add('Iliopsoas fascia.r', 'fascia_iliaca', 'Fascia iliaca (iliopsoas fascia)', 'fascia', 1)
add('Iliopectineal arch.r', 'iliopect_arch', 'Iliopectineal arch', 'fascia', 1)
add('Fascia lata.r', 'fascia_lata', 'Fascia lata', 'fascia', 1)
add('Iliotibial tract.r', 'it_tract', 'Iliotibial tract', 'fascia', 0)
add('Piriformis fascia.r', 'piriformis_fascia', 'Piriformis fascia', 'fascia', 1)
add('Transversalis fascia', 'transversalis', 'Transversalis fascia', 'fascia', 0)
add('Investing abdominal fascia.r', 'investing_abd', 'Investing abdominal fascia', 'fascia', 0)
add('Lateral femoral intermuscular septum.r', 'lat_im_septum', 'Lateral intermuscular septum', 'fascia', 1)
add('Medial femoral intermuscular septum.r', 'med_im_septum', 'Medial intermuscular septum', 'fascia', 0)

# ---------------- Muscles ----------------
for src, sid, name in [
    ('Psoas major.r', 'psoas', 'Psoas major'),
    ('Iliacus muscle.r', 'iliacus', 'Iliacus'),
    ('Quadratus lumborum muscle.r', 'ql', 'Quadratus lumborum'),
    ('Rectus abdominis muscle.r', 'rectus_abd', 'Rectus abdominis'),
    ('Pyramidalis muscle.r', 'pyramidalis', 'Pyramidalis'),
    ('Sartorius muscle.r', 'sartorius', 'Sartorius'),
    ('Tensor fasciae latae.r', 'tfl', 'Tensor fasciae latae'),
    ('Rectus femoris muscle.r', 'rectus_fem', 'Rectus femoris'),
    ('Vastus lateralis muscle.r', 'vastus_lat', 'Vastus lateralis'),
    ('Vastus intermedius muscle.r', 'vastus_int', 'Vastus intermedius'),
    ('Vastus medialis muscle.r', 'vastus_med', 'Vastus medialis'),
    ('Pectineus muscle.r', 'pectineus', 'Pectineus'),
    ('Adductor longus.r', 'add_longus', 'Adductor longus'),
    ('Adductor brevis.r', 'add_brevis', 'Adductor brevis'),
    ('Adductor magnus.r', 'add_magnus', 'Adductor magnus'),
    ('(Adductor minimus).r', 'add_minimus', 'Adductor minimus'),
    ('Gracilis muscle.r', 'gracilis', 'Gracilis'),
    ('Obturator externus.r', 'obt_ext', 'Obturator externus'),
    ('Obturator internus.r', 'obt_int', 'Obturator internus'),
    ('Gluteus maximus muscle.r', 'glut_max', 'Gluteus maximus'),
    ('Gluteus medius muscle.r', 'glut_med', 'Gluteus medius'),
    ('Gluteus minimus muscle.r', 'glut_min', 'Gluteus minimus'),
    ('Piriformis muscle.r', 'piriformis', 'Piriformis'),
    ('Superior gemellus muscle.r', 'gem_sup', 'Superior gemellus'),
    ('Inferior gemellus muscle.r', 'gem_inf', 'Inferior gemellus'),
    ('Quadratus femoris muscle.r', 'qf', 'Quadratus femoris'),
    ('Long head of biceps femoris.r', 'biceps_lh', 'Biceps femoris (long head)'),
    ('Semitendinosus muscle.r', 'semitend', 'Semitendinosus'),
    ('Semimembranosus muscle.r', 'semimem', 'Semimembranosus'),
    ('Coccygeus muscle.r', 'coccygeus', 'Coccygeus'),
    ('Iliococcygeus muscle.r', 'iliococcygeus', 'Iliococcygeus'),
    ('Pubococcygeus muscle.r', 'pubococcygeus', 'Pubococcygeus'),
]:
    add(src, sid, name, 'muscle', 1)
# Very dense abdominal wall sheets: no subdivision
for src, sid, name in [
    ('External abdominal oblique muscle.r', 'ext_oblique', 'External oblique'),
    ('Internal abdominal oblique muscle.r', 'int_oblique', 'Internal oblique'),
    ('Transversus abdominis muscle.r', 'transversus', 'Transversus abdominis'),
]:
    add(src, sid, name, 'muscle', 0)

# ---------------- Arteries ----------------
for src, sid, name in [
    ('Common iliac artery.r', 'cia', 'Common iliac artery'),
    ('External iliac artery.r', 'eia', 'External iliac artery'),
    ('Internal iliac artery.r', 'iia', 'Internal iliac artery'),
    ('Femoral artery.r', 'fa', 'Femoral artery'),
    ('Deep femoral artery.r', 'dfa', 'Deep femoral artery'),
    ('Lateral circumflex femoral artery.r', 'lcfa', 'Lateral circumflex femoral artery'),
    ('Descending branch of lateral circumflex femoral artery', 'lcfa_desc', 'LCFA descending branch'),
    ('Medial circumflex femoral artery.r', 'mcfa', 'Medial circumflex femoral artery'),
    ('Obturator artery.r', 'obt_a', 'Obturator artery'),
    ('Superior gluteal artery.r', 'sga', 'Superior gluteal artery'),
    ('Inferior gluteal artery.r', 'iga', 'Inferior gluteal artery'),
    ('Internal pudendal artery.r', 'ipa', 'Internal pudendal artery'),
    ('Inferior epigastric artery.r', 'iea', 'Inferior epigastric artery'),
    ('Superficial epigastric artery.r', 'sea', 'Superficial epigastric artery'),
    ('Superficial external pudendal artery.r', 'sepa', 'Superficial external pudendal artery'),
    ('Deep external pudendal artery.r', 'depa', 'Deep external pudendal artery'),
    ('Iliolumbar artery.r', 'ila', 'Iliolumbar artery'),
    ('Iliacus branch of iliolumbar artery.r', 'ila_iliac', 'Iliac branch of iliolumbar artery'),
    ('Perforating femoral arteries.r', 'perf_a', 'Perforating arteries'),
    ('Anterior division of internal iliac artery.r', 'iia_ant', 'Internal iliac a. (ant. div.)'),
    ('Posterior division of internal iliac artery.r', 'iia_post', 'Internal iliac a. (post. div.)'),
]:
    add(src, sid, name, 'artery', 0)

# ---------------- Veins ----------------
for src, sid, name in [
    ('Common iliac vein.r', 'civ', 'Common iliac vein'),
    ('External iliac vein.r', 'eiv', 'External iliac vein'),
    ('Internal iliac vein.r', 'iiv', 'Internal iliac vein'),
    ('Femoral vein.r', 'fv', 'Femoral vein'),
    ('Deep femoral vein.r', 'dfv', 'Deep femoral vein'),
    ('Great saphenous vein.r', 'gsv', 'Great saphenous vein'),
    ('Lateral circumflex femoral veins.r', 'lcfv', 'Lateral circumflex femoral veins'),
    ('Medial circumflex femoral veins.r', 'mcfv', 'Medial circumflex femoral veins'),
    ('Superior gluteal veins.r', 'sgv', 'Superior gluteal veins'),
    ('Inferior gluteal veins.r', 'igv', 'Inferior gluteal veins'),
    ('Internal pudendal vein.r', 'ipv', 'Internal pudendal vein'),
    ('Inferior epigastric vein.r', 'iev', 'Inferior epigastric vein'),
    ('Superficial epigastric vein.r', 'sev', 'Superficial epigastric vein'),
    ('External pudendal veins.r', 'epv', 'External pudendal veins'),
    ('Iliolumbar vein.r', 'ilv', 'Iliolumbar vein'),
    ('Perforating veins.r', 'perf_v', 'Perforating veins'),
]:
    add(src, sid, name, 'vein', 0)

# ---------------- Nerves ----------------
for src, sid, name in [
    ('Femoral nerve.r', 'fn', 'Femoral nerve'),
    ('Anterior cutaneous branches of femoral nerve.r', 'fn_ant_cut', 'Anterior cutaneous branches of FN'),
    ('Saphenous nerve.r', 'saphenous', 'Saphenous nerve'),
    ('Lateral femoral cutaneous nerve.r', 'lfcn', 'Lateral femoral cutaneous nerve'),
    ('Obturator nerve.r', 'obn', 'Obturator nerve'),
    ('Anterior branch of obturator nerve.r', 'obn_ant', 'Obturator nerve (anterior branch)'),
    ('Posterior branch of obturator nerve.r', 'obn_post', 'Obturator nerve (posterior branch)'),
    ('Genitofemoral nerve.r', 'gfn', 'Genitofemoral nerve'),
    ('Femoral branch of genitofemoral nerve.r', 'gfn_fem', 'Femoral branch of GFN'),
    ('Genital branch of genitofemoral nerve.r', 'gfn_gen', 'Genital branch of GFN'),
    ('Ilio-inguinal nerve.r', 'ilioinguinal', 'Ilio-inguinal nerve'),
    ('Iliohypogastric nerve.r', 'iliohypogastric', 'Iliohypogastric nerve'),
    ('Sciatic nerve.r', 'sciatic', 'Sciatic nerve'),
    ('Superior gluteal nerve.r', 'sgn', 'Superior gluteal nerve'),
    ('Nerve to quadratus femoris muscle.r', 'nqf', 'Nerve to quadratus femoris'),
    ('Nerve to piriformis muscle.r', 'n_piriformis', 'Nerve to piriformis'),
    ('Posterior femoral cutaneous nerve.r', 'pfcn', 'Posterior femoral cutaneous nerve'),
    ('Anterior root of posterior femoral cutaneous nerve.r', 'pfcn_ant_root', 'PFCN anterior root'),
    ('Posterior root of posterior femoral cutaneous nerve.r', 'pfcn_post_root', 'PFCN posterior root'),
    ('Pudendal nerve.r', 'pudendal', 'Pudendal nerve'),
]:
    add(src, sid, name, 'nerve', 0)

# ---------------- Lymph nodes ----------------
for src, sid, name in [
    ('Superolateral superficial inguinal nodes.r', 'ln_sl', 'Superficial inguinal nodes (superolateral)'),
    ('Superomedial superficial inguinal nodes.r', 'ln_sm', 'Superficial inguinal nodes (superomedial)'),
    ('Inferior superficial inguinal nodes.r', 'ln_inf', 'Superficial inguinal nodes (inferior)'),
    ('(Intermediate deep inguinal node).r', 'ln_deep_i', 'Deep inguinal node (intermediate)'),
    ('(Proximal deep inguinal node).r', 'ln_deep_p', 'Deep inguinal node (proximal)'),
    ('(Lateral lacunar node).r', 'ln_lac', 'Lateral lacunar node'),
    ('Medial external iliac nodes.r', 'ln_eim', 'External iliac nodes (medial)'),
    ('Intermediate external iliac nodes.r', 'ln_eii', 'External iliac nodes (intermediate)'),
    ('Obturator nodes.r', 'ln_obt', 'Obturator nodes'),
]:
    add(src, sid, name, 'node', 0)

SKIN_REGIONS = [
    'Inguinal region.r', 'Femoral triangle.r', 'Hip region.r', 'Gluteal region.r',
    'Gluteal fold.r', 'Anterior region of thigh.r', 'Posterior region of thigh.r',
    'Lateral region of abdomen.r', 'Hypogastric region.r', 'Umbilical region.r',
    'Lumbar region.r', 'Sacral region.r', 'Urogenital region.r',
]

PIN_NAMES = [
    'Anterior superior iliac spine.i', 'Anterior inferior iliac spine.i',
    'Iliopubic eminence.i', 'Acetabular notch.i', 'Pubic tubercle.i',
    'Greater sciatic notch.i', 'Ischial spine.i', 'Ischial tuberosity.i',
    'Head of femur.i', 'Neck of femur.i', 'Greater trochanter.i',
    'Lesser trochanter.i', 'Intertrochanteric line.i', 'Pecten pubis.i',
    'Posterior inferior iliac spine.i', 'Posterior superior iliac spine.i',
    'Supra-acetabular groove.i', 'Obturator groove.i', 'Pubic crest.i',
    'Fovea for ligament of head of femur.i', 'Intertrochanteric crest.i',
    'Trochanteric fossa.i', 'Acetabular margin.i',
]

# Muscle -> attachment objects (origin '.o*r', insertion '.e*r'), matched by prefix in stage 1.
ATTACH_PREFIX = {
    'psoas': ['Iliopsoas muscle.e'],
    'iliacus': ['Iliacus muscle.o', 'Iliopsoas muscle.e'],
    'sartorius': ['Sartorius muscle.o'],
    'tfl': ['Tensor fasciae latae.o'],
    'rectus_fem': ['Rectus femoris muscle.o'],
    'vastus_lat': ['Vastus lateralis muscle.o'],
    'vastus_int': ['Vastus intermedius muscle.o'],
    'vastus_med': ['Vastus medialis muscle.o'],
    'pectineus': ['Pectineus muscle.o'],
    'add_longus': ['Adductor longus.o', 'Adductor longus.e'],
    'add_magnus': ['Adductor magnus.o', 'Adductor magnus.e'],
    'gracilis': ['Gracilis muscle.o'],
    'obt_ext': ['Obturator externus.o'],
    'obt_int': ['Obturator internus.o'],
    'glut_max': ['Gluteus maximus muscle.o', 'Gluteus maximus muscle.e'],
    'glut_med': ['Gluteus medius muscle.o', 'Gluteus medius muscle.e'],
    'glut_min': ['Gluteus minimus muscle.o'],
    'piriformis': ['Piriformis muscle.o'],
    'gem_sup': ['Superior gemellus muscle.o'],
    'gem_inf': ['Inferior gemellus muscle.o'],
    'qf': ['Quadratus femoris muscle.o', 'Quadratus femoris muscle.e'],
    'biceps_lh': ['Long head of biceps femoris.o'],
    'semitend': ['Semitendinosus muscle.o'],
    'semimem': ['Semimembranosus muscle.o'],
    'rectus_abd': ['Rectus abdominis muscle.e'],
    'transversus': ['Transversus abdominis muscle.o'],
    'int_oblique': ['Internal abdominal oblique muscle.o'],
}
