"""SonoPelvis v5.1 bilateral structure catalog (pelvis + proximal thighs, Z-Anatomy source names).

Each entry: (source_object_name, id, display_name, category, subsurf_levels)
Preserves all existing right-side hip IDs required by presets (peng, ificb, sficb, fem),
adds contralateral _l structures, and restores asymmetric pelvic viscera & pelvic floor.
"""

from config import BLEND_PATH, POD_SPECS  # noqa: E402

ORIGIN = list(POD_SPECS['hip']['origin_blender'])
Z_MIN, Z_MAX = 0.66, 1.13
X_MIN, X_MAX = -0.250, 0.250
Y_MIN, Y_MAX = -0.160, 0.180
KEEP_ALL_X_PINS = True

S = []
GROUPS = []


def add(src, sid, name, cat, sub=1):
    S.append((src, sid, name, cat, sub))


def add_pair(src_base, sid_base, name, cat, sub=1, src_left=None):
    add(f'{src_base}.r', sid_base, name, cat, sub)
    l_src = src_left if src_left is not None else f'{src_base}.l'
    add(l_src, f'{sid_base}_l', f'{name} (L)', cat, sub)


# ---------------- Bones & cartilage ----------------
add_pair('Hip bone', 'hip_bone', 'Hip bone (ilium, ischium, pubis)', 'bone', 2)
add_pair('Femur', 'femur', 'Femur', 'bone', 2)
add('Sacrum', 'sacrum', 'Sacrum', 'bone', 1)
add('Coccyx', 'coccyx', 'Coccyx', 'bone', 1)
add('Vertebra L4', 'l4', 'L4 vertebra', 'bone', 1)
add('Vertebra L5', 'l5', 'L5 vertebra', 'bone', 1)
add('Intervertebral disc L4-L5', 'disc_l45', 'L4–L5 disc', 'cartilage', 1)
add('Intervertebral disc L5-S1', 'disc_l5s1', 'L5–S1 disc', 'cartilage', 1)
add('Interpubic disc', 'interpubic_disc', 'Interpubic disc', 'cartilage', 1)
add_pair('Acetabular labrum', 'labrum', 'Acetabular labrum', 'labrum', 2)
add_pair('Triradiate cartilage', 'triradiate', 'Triradiate cartilage', 'cartilage', 1)

# ---------------- Joint capsule & ligaments ----------------
add_pair('Articular capsule of hip joint', 'capsule', 'Hip joint capsule', 'capsule', 2)
add_pair('Transverse part of iliofemoral ligament', 'iflig_t', 'Iliofemoral ligament (transverse part)', 'ligament', 2)
add_pair('Descending part of iliofemoral ligament', 'iflig_d', 'Iliofemoral ligament (descending part)', 'ligament', 2)
add_pair('Pubofemoral ligament', 'pflig', 'Pubofemoral ligament', 'ligament', 2)
add_pair('Ischiofemoral ligament', 'isflig', 'Ischiofemoral ligament', 'ligament', 2)
add('Zona orbicularis.r', 'zona', 'Zona orbicularis', 'ligament', 1)
add_pair('Transverse acetabular ligament', 'tal', 'Transverse acetabular ligament', 'ligament', 2)
add_pair('Ligament of head of femur', 'lig_teres', 'Ligament of head of femur', 'ligament', 1)
add_pair('Frenula capsulae', 'frenula', 'Frenula capsulae (retinacula)', 'ligament', 1)
add_pair('Inguinal ligament', 'inguinal_lig', 'Inguinal ligament', 'ligament', 1)
add_pair('Obturator membrane', 'obt_membrane', 'Obturator membrane', 'ligament', 1)
add_pair('Sacrotuberous ligament', 'sacrotuberous', 'Sacrotuberous ligament', 'ligament', 1)
add_pair('Sacrospinous ligament', 'sacrospinous', 'Sacrospinous ligament', 'ligament', 1)
add_pair('Anterior sacro-iliac ligament', 'asil', 'Anterior sacro-iliac ligament', 'ligament', 1)
add_pair('Posterior sacro-iliac ligament', 'psil', 'Posterior sacro-iliac ligament', 'ligament', 1)
add_pair('Iliolumbar ligament', 'iliolumbar_lig', 'Iliolumbar ligament', 'ligament', 1)
add('Tendinous arch of levator ani.r', 'tendinous_arch_r', 'Tendinous arch of levator ani (R)', 'ligament', 0)
add('Tendinous arch of levator ani.l', 'tendinous_arch_l', 'Tendinous arch of levator ani (L)', 'ligament', 0)

# ---------------- Bursae ----------------
add_pair('(Iliopectineal bursa)', 'iliopect_bursa', 'Iliopectineal (iliopsoas) bursa', 'bursa', 1)
add_pair('Subtendinous bursa of iliacus muscle', 'iliacus_bursa', 'Subtendinous bursa of iliacus', 'bursa', 1)
add_pair('Trochanteric bursa of gluteus maximus muscle', 'troch_bursa_gmax', 'Trochanteric bursa (gluteus maximus)', 'bursa', 1)
add_pair('Trochanteric bursa of gluteus medius muscle', 'troch_bursa_gmed', 'Trochanteric bursa (gluteus medius)', 'bursa', 1)
add_pair('Trochanteric bursa of gluteus minimus muscle', 'troch_bursa_gmin', 'Trochanteric bursa (gluteus minimus)', 'bursa', 1)
add_pair('Subcutaneous trochanteric bursa', 'subcut_troch_bursa', 'Subcutaneous trochanteric bursa', 'bursa', 1)
add_pair('Sciatic bursa of obturator internus', 'oi_sciatic_bursa', 'Sciatic bursa of obturator internus', 'bursa', 1)
add_pair('Subtendinous bursa of obturator internus', 'oi_subtend_bursa', 'Subtendinous bursa of obturator internus', 'bursa', 1)
add_pair('Bursa of piriformis muscle', 'piriformis_bursa', 'Bursa of piriformis', 'bursa', 1)
add_pair('Intermuscular gluteal bursae', 'glut_im_bursae', 'Intermuscular gluteal bursae', 'bursa', 1)
add_pair('Sciatic bursa of gluteus maximus muscle', 'gmax_sciatic_bursa', 'Sciatic bursa of gluteus maximus', 'bursa', 1)

# ---------------- Fasciae ----------------
add_pair('Iliopsoas fascia', 'fascia_iliaca', 'Fascia iliaca (iliopsoas fascia)', 'fascia', 1)
add_pair('Iliopectineal arch', 'iliopect_arch', 'Iliopectineal arch', 'fascia', 1)
add_pair('Fascia lata', 'fascia_lata', 'Fascia lata', 'fascia', 1)
add_pair('Iliotibial tract', 'it_tract', 'Iliotibial tract', 'fascia', 0)
add_pair('Piriformis fascia', 'piriformis_fascia', 'Piriformis fascia', 'fascia', 1)
add('Transversalis fascia', 'transversalis', 'Transversalis fascia', 'fascia', 0)
add_pair('Investing abdominal fascia', 'investing_abd', 'Investing abdominal fascia', 'fascia', 0)
add_pair('Lateral femoral intermuscular septum', 'lat_im_septum', 'Lateral intermuscular septum', 'fascia', 1)
add_pair('Medial femoral intermuscular septum', 'med_im_septum', 'Medial intermuscular septum', 'fascia', 0)

# ---------------- Muscles ----------------
for src_base, sid, name in [
    ('Psoas major', 'psoas', 'Psoas major'),
    ('Iliacus muscle', 'iliacus', 'Iliacus'),
    ('Quadratus lumborum muscle', 'ql', 'Quadratus lumborum'),
    ('Rectus abdominis muscle', 'rectus_abd', 'Rectus abdominis'),
    ('Pyramidalis muscle', 'pyramidalis', 'Pyramidalis'),
    ('Sartorius muscle', 'sartorius', 'Sartorius'),
    ('Tensor fasciae latae', 'tfl', 'Tensor fasciae latae'),
    ('Rectus femoris muscle', 'rectus_fem', 'Rectus femoris'),
    ('Vastus lateralis muscle', 'vastus_lat', 'Vastus lateralis'),
    ('Vastus intermedius muscle', 'vastus_int', 'Vastus intermedius'),
    ('Vastus medialis muscle', 'vastus_med', 'Vastus medialis'),
    ('Pectineus muscle', 'pectineus', 'Pectineus'),
    ('Adductor longus', 'add_longus', 'Adductor longus'),
    ('Adductor brevis', 'add_brevis', 'Adductor brevis'),
    ('Adductor magnus', 'add_magnus', 'Adductor magnus'),
    ('(Adductor minimus)', 'add_minimus', 'Adductor minimus'),
    ('Gracilis muscle', 'gracilis', 'Gracilis'),
    ('Obturator externus', 'obt_ext', 'Obturator externus'),
    ('Obturator internus', 'obt_int', 'Obturator internus'),
    ('Gluteus maximus muscle', 'glut_max', 'Gluteus maximus'),
    ('Gluteus medius muscle', 'glut_med', 'Gluteus medius'),
    ('Gluteus minimus muscle', 'glut_min', 'Gluteus minimus'),
    ('Piriformis muscle', 'piriformis', 'Piriformis'),
    ('Superior gemellus muscle', 'gem_sup', 'Superior gemellus'),
    ('Inferior gemellus muscle', 'gem_inf', 'Inferior gemellus'),
    ('Quadratus femoris muscle', 'qf', 'Quadratus femoris'),
    ('Long head of biceps femoris', 'biceps_lh', 'Biceps femoris (long head)'),
    ('Semitendinosus muscle', 'semitend', 'Semitendinosus'),
    ('Semimembranosus muscle', 'semimem', 'Semimembranosus'),
    ('Coccygeus muscle', 'coccygeus', 'Coccygeus'),
    ('Iliococcygeus muscle', 'iliococcygeus', 'Iliococcygeus'),
    ('Pubococcygeus muscle', 'pubococcygeus', 'Pubococcygeus'),
]:
    add_pair(src_base, sid, name, 'muscle', 1)

add('Pubo-analis muscle.r', 'puboanalis_r', 'Puboanalis (R)', 'muscle', 1)
add('Pubo-analis muscle.l', 'puboanalis_l', 'Puboanalis (L)', 'muscle', 1)
GROUPS.append((('External anal sphincter.r', 'External anal sphincter.l'), 'external_anal_sphincter', 'External anal sphincter', 'muscle', 1))

# Very dense abdominal wall sheets: no subdivision
for src_base, sid, name in [
    ('External abdominal oblique muscle', 'ext_oblique', 'External oblique'),
    ('Internal abdominal oblique muscle', 'int_oblique', 'Internal oblique'),
    ('Transversus abdominis muscle', 'transversus', 'Transversus abdominis'),
]:
    add_pair(src_base, sid, name, 'muscle', 0)

# ---------------- Pelvic Viscera & Asymmetric Pelvic Anatomy ----------------
add('Urinary bladder', 'urinary_bladder', 'Urinary bladder', 'fluid_viscus', 1)
add('Prostate', 'prostate', 'Prostate', 'gland', 1)
add('Seminal gland.r', 'seminal_vesicle_r', 'Seminal vesicle (R)', 'gland', 1)
add('Seminal gland.l', 'seminal_vesicle_l', 'Seminal vesicle (L)', 'gland', 1)
add('Ductus deferens.r', 'ductus_deferens_r', 'Ductus deferens (R)', 'ligament', 0)
add('Ductus deferens.l', 'ductus_deferens_l', 'Ductus deferens (L)', 'ligament', 0)
add('Urethra', 'urethra', 'Urethra', 'fluid_viscus', 0)
add('Ureter.r', 'ureter_r', 'Ureter (R)', 'fluid_viscus', 0)
add('Ureter.l', 'ureter_l', 'Ureter (L)', 'fluid_viscus', 0)
add('Sigmoid colon', 'sigmoid_colon', 'Sigmoid colon', 'bowel', 0)
GROUPS.append((('Ascending colon', 'Vermiform appendix'), 'cecum_appendix', 'Cecum & appendix', 'bowel', 0))

# ---------------- Arteries ----------------
add('Abdominal aorta', 'abd_aorta', 'Abdominal aorta (distal)', 'artery', 0)
for src_base, sid, name in [
    ('Common iliac artery', 'cia', 'Common iliac artery'),
    ('External iliac artery', 'eia', 'External iliac artery'),
    ('Internal iliac artery', 'iia', 'Internal iliac artery'),
    ('Femoral artery', 'fa', 'Femoral artery'),
    ('Deep femoral artery', 'dfa', 'Deep femoral artery'),
    ('Lateral circumflex femoral artery', 'lcfa', 'Lateral circumflex femoral artery'),
    ('Medial circumflex femoral artery', 'mcfa', 'Medial circumflex femoral artery'),
    ('Obturator artery', 'obt_a', 'Obturator artery'),
    ('Superior gluteal artery', 'sga', 'Superior gluteal artery'),
    ('Inferior gluteal artery', 'iga', 'Inferior gluteal artery'),
    ('Internal pudendal artery', 'ipa', 'Internal pudendal artery'),
    ('Inferior epigastric artery', 'iea', 'Inferior epigastric artery'),
    ('Superficial epigastric artery', 'sea', 'Superficial epigastric artery'),
    ('Superficial external pudendal artery', 'sepa', 'Superficial external pudendal artery'),
    ('Deep external pudendal artery', 'depa', 'Deep external pudendal artery'),
    ('Iliolumbar artery', 'ila', 'Iliolumbar artery'),
    ('Iliacus branch of iliolumbar artery', 'ila_iliac', 'Iliac branch of iliolumbar artery'),
    ('Perforating femoral arteries', 'perf_a', 'Perforating arteries'),
    ('Anterior division of internal iliac artery', 'iia_ant', 'Internal iliac a. (ant. div.)'),
    ('Posterior division of internal iliac artery', 'iia_post', 'Internal iliac a. (post. div.)'),
]:
    add_pair(src_base, sid, name, 'artery', 0)
add('Descending branch of lateral circumflex femoral artery', 'lcfa_desc', 'LCFA descending branch', 'artery', 0)
add('Descending branch of lateral circumflex femoral artery.l', 'lcfa_desc_l', 'LCFA descending branch (L)', 'artery', 0)

# ---------------- Veins ----------------
add('Inferior vena cava (abdominal part)', 'ivc', 'Inferior vena cava (distal)', 'vein', 0)
for src_base, sid, name in [
    ('Common iliac vein', 'civ', 'Common iliac vein'),
    ('External iliac vein', 'eiv', 'External iliac vein'),
    ('Internal iliac vein', 'iiv', 'Internal iliac vein'),
    ('Femoral vein', 'fv', 'Femoral vein'),
    ('Deep femoral vein', 'dfv', 'Deep femoral vein'),
    ('Great saphenous vein', 'gsv', 'Great saphenous vein'),
    ('Lateral circumflex femoral veins', 'lcfv', 'Lateral circumflex femoral veins'),
    ('Medial circumflex femoral veins', 'mcfv', 'Medial circumflex femoral veins'),
    ('Superior gluteal veins', 'sgv', 'Superior gluteal veins'),
    ('Inferior gluteal veins', 'igv', 'Inferior gluteal veins'),
    ('Internal pudendal vein', 'ipv', 'Internal pudendal vein'),
    ('Inferior epigastric vein', 'iev', 'Inferior epigastric vein'),
    ('Superficial epigastric vein', 'sev', 'Superficial epigastric vein'),
    ('External pudendal veins', 'epv', 'External pudendal veins'),
    ('Iliolumbar vein', 'ilv', 'Iliolumbar vein'),
    ('Perforating veins', 'perf_v', 'Perforating veins'),
]:
    add_pair(src_base, sid, name, 'vein', 0)

# ---------------- Nerves ----------------
for src_base, sid, name in [
    ('Femoral nerve', 'fn', 'Femoral nerve'),
    ('Anterior cutaneous branches of femoral nerve', 'fn_ant_cut', 'Anterior cutaneous branches of FN'),
    ('Saphenous nerve', 'saphenous', 'Saphenous nerve'),
    ('Lateral femoral cutaneous nerve', 'lfcn', 'Lateral femoral cutaneous nerve'),
    ('Obturator nerve', 'obn', 'Obturator nerve'),
    ('Anterior branch of obturator nerve', 'obn_ant', 'Obturator nerve (anterior branch)'),
    ('Posterior branch of obturator nerve', 'obn_post', 'Obturator nerve (posterior branch)'),
    ('Genitofemoral nerve', 'gfn', 'Genitofemoral nerve'),
    ('Femoral branch of genitofemoral nerve', 'gfn_fem', 'Femoral branch of GFN'),
    ('Genital branch of genitofemoral nerve', 'gfn_gen', 'Genital branch of GFN'),
    ('Ilio-inguinal nerve', 'ilioinguinal', 'Ilio-inguinal nerve'),
    ('Iliohypogastric nerve', 'iliohypogastric', 'Iliohypogastric nerve'),
    ('Sciatic nerve', 'sciatic', 'Sciatic nerve'),
    ('Superior gluteal nerve', 'sgn', 'Superior gluteal nerve'),
    ('Nerve to quadratus femoris muscle', 'nqf', 'Nerve to quadratus femoris'),
    ('Nerve to piriformis muscle', 'n_piriformis', 'Nerve to piriformis'),
    ('Posterior femoral cutaneous nerve', 'pfcn', 'Posterior femoral cutaneous nerve'),
    ('Anterior root of posterior femoral cutaneous nerve', 'pfcn_ant_root', 'PFCN anterior root'),
    ('Posterior root of posterior femoral cutaneous nerve', 'pfcn_post_root', 'PFCN posterior root'),
    ('Pudendal nerve', 'pudendal', 'Pudendal nerve'),
]:
    add_pair(src_base, sid, name, 'nerve', 0)

# ---------------- Lymph nodes ----------------
for src_base, sid, name in [
    ('Superolateral superficial inguinal nodes', 'ln_sl', 'Superficial inguinal nodes (superolateral)'),
    ('Superomedial superficial inguinal nodes', 'ln_sm', 'Superficial inguinal nodes (superomedial)'),
    ('Inferior superficial inguinal nodes', 'ln_inf', 'Superficial inguinal nodes (inferior)'),
    ('(Intermediate deep inguinal node)', 'ln_deep_i', 'Deep inguinal node (intermediate)'),
    ('(Proximal deep inguinal node)', 'ln_deep_p', 'Deep inguinal node (proximal)'),
    ('(Lateral lacunar node)', 'ln_lac', 'Lateral lacunar node'),
    ('Medial external iliac nodes', 'ln_eim', 'External iliac nodes (medial)'),
    ('Intermediate external iliac nodes', 'ln_eii', 'External iliac nodes (intermediate)'),
    ('Obturator nodes', 'ln_obt', 'Obturator nodes'),
]:
    add_pair(src_base, sid, name, 'node', 0)

_SKIN_BASES = [
    'Inguinal region', 'Femoral triangle', 'Hip region', 'Gluteal region',
    'Gluteal fold', 'Anterior region of thigh', 'Posterior region of thigh',
    'Lateral region of abdomen', 'Hypogastric region', 'Umbilical region',
    'Lumbar region', 'Sacral region', 'Urogenital region', 'Anal region',
]
SKIN_REGIONS = [f'{b}.{side}' for b in _SKIN_BASES for side in ('r', 'l')]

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

_BASE_ATTACH_PREFIX = {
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
ATTACH_PREFIX = dict(_BASE_ATTACH_PREFIX)
for _k, _v in _BASE_ATTACH_PREFIX.items():
    ATTACH_PREFIX[f'{_k}_l'] = list(_v)

# ---------------- v5.3 Pelvic Symphysis, Bursa, Perineal & Lymph Node Additions ----------------
add('Pubic symphysis', 'pubic_symphysis', 'Pubic symphysis', 'cartilage', 0)
GROUPS.append((
    ('Superior pubic ligament', 'Inferior pubic ligament', 'Intercornual ligament.r', 'Intercornual ligament.l'),
    'pubic_sacral_ligs', 'Pubic & sacrococcygeal ligaments', 'ligament', 0,
))
add_pair('Superior bursa of biceps femoris muscle', 'biceps_fem_sup_bursa', 'Superior bursa of biceps femoris', 'bursa', 0)

add('Testis.r', 'testis_r', 'Testis (R)', 'gland', 0)
add('Testis.l', 'testis_l', 'Testis (L)', 'gland', 0)
add('Epididymis.r', 'epididymis_r', 'Epididymis (R)', 'gland', 0)
add('Epididymis.l', 'epididymis_l', 'Epididymis (L)', 'gland', 0)
add('Ejaculatory duct.r', 'ejaculatory_duct_r', 'Ejaculatory duct (R)', 'fluid_viscus', 0)
add('Ejaculatory duct.l', 'ejaculatory_duct_l', 'Ejaculatory duct (L)', 'fluid_viscus', 0)
add('Corpus cavernosum of penis', 'corpus_cavernosum', 'Corpus cavernosum', 'viscus', 0)
add('Corpus spongiosum of penis', 'corpus_spongiosum', 'Corpus spongiosum', 'viscus', 0)
add('Glans penis', 'glans_penis', 'Glans penis', 'viscus', 0)

add('Right testicular artery.r', 'testicular_a_r', 'Testicular artery (R)', 'artery', 0)
add('Left testicular artery', 'testicular_a_l', 'Testicular artery (L)', 'artery', 0)
add('Right testicular vein', 'testicular_v_r', 'Testicular vein (R)', 'vein', 0)
add('Left testicular vein', 'testicular_v_l', 'Testicular vein (L)', 'vein', 0)
add('Superior anorectal artery', 'sup_rectal_a', 'Superior rectal (anorectal) a.', 'artery', 0)
GROUPS.append((
    ('Deep artery of penis.r', 'Dorsal artery of penis.r', 'Deep artery of penis.l', 'Dorsal artery of penis.l'),
    'penile_arteries', 'Cavernosal & dorsal penile aa.', 'artery', 0,
))
GROUPS.append((
    ('Deep dorsal vein of penis', 'Superficial dorsal veins of penis'),
    'penile_veins', 'Dorsal penile veins', 'vein', 0,
))
GROUPS.append((('Inferior epigastric nodes.r', 'Inferior epigastric nodes.l'), 'ln_inf_epigastric', 'Inferior epigastric lymph nodes', 'node', 0))
GROUPS.append((('Lateral sacral nodes.r', 'Lateral sacral nodes.l'), 'ln_lat_sacral', 'Lateral sacral lymph nodes', 'node', 0))
GROUPS.append((('Lateral vesical nodes.r', 'Lateral vesical nodes.l', 'Prevesical nodes', 'Postvesical nodes'), 'ln_vesical', 'Vesical lymph nodes', 'node', 0))
GROUPS.append((('Pararectal nodes',), 'ln_pararectal', 'Pararectal lymph nodes', 'node', 0))

MAX_TRIS_OVERRIDE = {
    'pubic_symphysis': 550,
    'pubic_sacral_ligs': 500,
    'biceps_fem_sup_bursa': 320, 'biceps_fem_sup_bursa_l': 320,
    'testis_r': 450, 'testis_l': 450,
    'epididymis_r': 320, 'epididymis_l': 320,
    'ejaculatory_duct_r': 320, 'ejaculatory_duct_l': 320,
    'corpus_cavernosum': 650, 'corpus_spongiosum': 550, 'glans_penis': 550,
    'testicular_a_r': 450, 'testicular_a_l': 450,
    'testicular_v_r': 450, 'testicular_v_l': 450,
    'sup_rectal_a': 450, 'penile_arteries': 550, 'penile_veins': 500,
    'ln_inf_epigastric': 320, 'ln_lat_sacral': 360, 'ln_vesical': 420, 'ln_pararectal': 320,
}
