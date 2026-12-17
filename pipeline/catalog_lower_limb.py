"""Lower Limb pod (Adductor Canal, Popliteal Sciatic, iPACK, Ankle PTN/DPN) catalog — Bilateral X=0 registration."""
from config import BLEND_PATH, POD_SPECS  # noqa: E402
ORIGIN = list(POD_SPECS['lower_limb']['origin_blender'])
Z_MIN, Z_MAX = -0.002, 0.84
X_MIN, X_MAX = -0.230, 0.230
Y_MIN, Y_MAX = -0.18, 0.18
SKIN_SUB = 0

_R_ITEMS = [
    # Bones & knee cartilages/ligaments
    ('Femur.r', 'femur', 'Femur', 'bone', 0),
    ('Patella.r', 'patella', 'Patella', 'bone', 0),
    ('Tibia.r', 'tibia', 'Tibia', 'bone', 0),
    ('Fibula.r', 'fibula', 'Fibula', 'bone', 0),
    ('Talus.r', 'talus', 'Talus', 'bone', 0),
    ('Calcaneus.r', 'calcaneus', 'Calcaneus', 'bone', 0),
    ('Navicular bone.r', 'navicular', 'Navicular', 'bone', 0),
    ('Medial meniscus.r', 'med_meniscus', 'Medial meniscus', 'cartilage', 0),
    ('Lateral meniscus.r', 'lat_meniscus', 'Lateral meniscus', 'cartilage', 0),

    # Thigh muscles (Adductor Canal & distal thigh)
    ('Sartorius muscle.r', 'sartorius', 'Sartorius', 'muscle', 0),
    ('Vastus medialis muscle.r', 'vastus_med', 'Vastus medialis', 'muscle', 0),
    ('Vastus lateralis muscle.r', 'vastus_lat', 'Vastus lateralis', 'muscle', 0),
    ('Vastus intermedius muscle.r', 'vastus_int', 'Vastus intermedius', 'muscle', 0),
    ('Rectus femoris muscle.r', 'rectus_fem', 'Rectus femoris', 'muscle', 0),
    ('Adductor longus.r', 'adductor_long', 'Adductor longus', 'muscle', 0),
    ('Adductor magnus.r', 'adductor_mag', 'Adductor magnus', 'muscle', 0),
    ('Gracilis muscle.r', 'gracilis', 'Gracilis', 'muscle', 0),
    ('Long head of biceps femoris.r', 'biceps_fem_long', 'Biceps femoris (long head)', 'muscle', 0),
    ('Short head of biceps femoris.r', 'biceps_fem_short', 'Biceps femoris (short head)', 'muscle', 0),
    ('Semimembranosus muscle.r', 'semimembranosus', 'Semimembranosus', 'muscle', 0),
    ('Semitendinosus muscle.r', 'semitendinosus', 'Semitendinosus', 'muscle', 0),

    # Calf, popliteal & ankle muscles/tendons
    ('Medial head of gastrocnemius.r', 'gastroc_med', 'Gastrocnemius (medial head)', 'muscle', 0),
    ('Lateral head of gastrocnemius.r', 'gastroc_lat', 'Gastrocnemius (lateral head)', 'muscle', 0),
    ('Soleus muscle.r', 'soleus', 'Soleus', 'muscle', 0),
    ('Plantaris muscle.r', 'plantaris', 'Plantaris', 'muscle', 0),
    ('Popliteus muscle.r', 'popliteus', 'Popliteus', 'muscle', 0),
    ('Tibialis anterior muscle.r', 'tibialis_ant', 'Tibialis anterior', 'muscle', 0),
    ('Tibialis posterior muscle.r', 'tibialis_post', 'Tibialis posterior', 'muscle', 0),
    ('Fibularis longus muscle.r', 'fibularis_long', 'Fibularis longus', 'muscle', 0),
    ('Fibularis brevis muscle.r', 'fibularis_brev', 'Fibularis brevis', 'muscle', 0),
    ('Flexor hallucis longus.r', 'fhl', 'Flexor hallucis longus', 'muscle', 0),
    ('Flexor digitorum longus.r', 'fdl', 'Flexor digitorum longus', 'muscle', 0),
    ('Extensor hallucis longus.r', 'ehl', 'Extensor hallucis longus', 'muscle', 0),
    ('Extensor digitorum longus.r', 'edl', 'Extensor digitorum longus', 'muscle', 0),
    ('Calcaneal tendon.r', 'achilles_tendon', 'Calcaneal (Achilles) tendon', 'ligament', 0),

    # Knee & ankle capsules, ligaments, fasciae & retinacula
    ('Articular capsule of knee joint.r', 'knee_capsule', 'Posterior knee joint capsule', 'capsule', 0),
    ('Oblique popliteal ligament.r', 'oblique_popliteal_lig', 'Oblique popliteal ligament', 'ligament', 2),
    ('Posterior cruciate ligament.r', 'pcl', 'Posterior cruciate ligament', 'ligament', 0),
    ('Anterior cruciate ligament.r', 'acl', 'Anterior cruciate ligament', 'ligament', 0),
    ('Superficial part of tibial collateral ligament.r', 'mcl', 'Medial collateral ligament', 'ligament', 0),
    ('Fibular collateral ligament.r', 'lcl', 'Lateral collateral ligament', 'ligament', 0),
    ('Fascia lata.r', 'fascia_lata', 'Fascia lata', 'fascia', 0),
    ('Iliotibial tract.r', 'it_tract', 'Iliotibial tract', 'fascia', 0),
    ('Popliteal fascia.r', 'popliteal_fascia', 'Popliteal fascia', 'fascia', 0),
    ('Crural fascia.r', 'crural_fascia', 'Crural fascia', 'fascia', 0),
    ('Lateral patellar retinaculum.r', 'lat_patellar_ret', 'Lateral patellar retinaculum', 'fascia', 2),
    ('Medial patellar retinaculum.r', 'med_patellar_ret', 'Medial patellar retinaculum', 'fascia', 2),
    ('Anterior intermuscular septum of leg.r', 'ant_im_septum_leg', 'Anterior intermuscular septum of leg', 'fascia', 1),
    ('Posterior intermuscular septum of leg.r', 'post_im_septum_leg', 'Posterior intermuscular septum of leg', 'fascia', 1),
    ('Transverse intermuscular septum of leg.r', 'trans_im_septum', 'Deep transverse fascia of leg', 'fascia', 0),
    ('Interosseous membrane of leg.r', 'inteross_mem_leg', 'Interosseous membrane of leg', 'ligament', 0),
    ('Flexor retinaculum of ankle.r', 'flexor_ret', 'Flexor retinaculum (ankle)', 'fascia', 0),
    ('Superior extensor retinaculum of ankle.r', 'sup_ext_ret', 'Superior extensor retinaculum', 'fascia', 0),
    ('Inferior extensor retinaculum of ankle.r', 'inf_ext_ret', 'Inferior extensor retinaculum', 'fascia', 0),
    ('Superior fibular retinaculum.r', 'sup_fibular_ret', 'Superior fibular retinaculum', 'fascia', 1),
    ('Inferior fibular retinaculum.r', 'inf_fibular_ret', 'Inferior fibular retinaculum', 'fascia', 2),

    # Vessels
    ('Femoral artery.r', 'femoral_a', 'Femoral artery', 'artery', 0),
    ('Femoral vein.r', 'femoral_v', 'Femoral vein', 'vein', 0),
    ('Deep femoral artery.r', 'deep_femoral_a', 'Deep femoral artery', 'artery', 0),
    ('Great saphenous vein.r', 'gsv', 'Great saphenous vein', 'vein', 0),
    ('Small saphenous vein.r', 'ssv', 'Small saphenous vein', 'vein', 0),
    ('Popliteal artery.r', 'popliteal_a', 'Popliteal artery', 'artery', 0),
    ('Popliteal vein.r', 'popliteal_v', 'Popliteal vein', 'vein', 0),
    ('Genicular veins.r', 'genicular_v', 'Genicular veins', 'vein', 0),
    ('Superior medial genicular artery.r', 'sup_med_gen_a', 'Superior medial genicular artery', 'artery', 0),
    ('Superior lateral genicular artery.r', 'sup_lat_gen_a', 'Superior lateral genicular artery', 'artery', 0),
    ('Inferior medial genicular artery.r', 'inf_med_gen_a', 'Inferior medial genicular artery', 'artery', 0),
    ('Inferior lateral genicular artery.r', 'inf_lat_gen_a', 'Inferior lateral genicular artery', 'artery', 0),
    ('Middle genicular artery.r', 'mid_gen_a', 'Middle genicular artery', 'artery', 0),
    ('Anterior tibial artery.r', 'ant_tibial_a', 'Anterior tibial artery', 'artery', 0),
    ('Posterior tibial artery.r', 'post_tibial_a', 'Posterior tibial artery', 'artery', 0),
    ('Anterior tibial veins.r', 'ant_tibial_v', 'Anterior tibial vein', 'vein', 0),
    ('Posterior tibial veins.r', 'post_tibial_v', 'Posterior tibial vein', 'vein', 0),
    ('Fibular artery.r', 'fibular_a', 'Fibular artery', 'artery', 0),
    ('Fibular veins.r', 'fibular_v', 'Fibular vein', 'vein', 0),
    ('Dorsalis pedis artery.r', 'dorsalis_pedis_a', 'Dorsalis pedis artery', 'artery', 0),

    # Nerves
    ('Femoral nerve.r', 'femoral_n', 'Femoral nerve', 'nerve', 0),
    ('Anterior cutaneous branches of femoral nerve.r', 'ant_cut_fem_n', 'Anterior cutaneous femoral nerve', 'nerve', 0),
    ('Lateral femoral cutaneous nerve.r', 'lfcn', 'Lateral femoral cutaneous nerve', 'nerve', 0),
    ('Obturator nerve.r', 'obturator_n', 'Obturator nerve', 'nerve', 0),
    ('Anterior branch of obturator nerve.r', 'ant_obt_n', 'Anterior branch of obturator nerve', 'nerve', 0),
    ('Posterior branch of obturator nerve.r', 'post_obt_n', 'Posterior branch of obturator nerve', 'nerve', 0),
    ('Posterior femoral cutaneous nerve.r', 'post_fem_cut_n', 'Posterior femoral cutaneous nerve', 'nerve', 0),
    ('Sciatic nerve.r', 'sciatic_n', 'Sciatic nerve', 'nerve', 0),
    ('Tibial nerve.r', 'tibial_n', 'Tibial nerve', 'nerve', 0),
    ('Common fibular nerve.r', 'common_fibular_n', 'Common fibular (peroneal) nerve', 'nerve', 0),
    ('Saphenous nerve.r', 'saphenous_n', 'Saphenous nerve', 'nerve', 0),
    ('Infrapatellar branch of saphenous nerve.r', 'infrapatellar_n', 'Infrapatellar branch of saphenous nerve', 'nerve', 0),
    ('Medial crural cutaneous branches of saphenous nerve.r', 'med_crural_cut_n', 'Medial crural cutaneous branch of saphenous nerve', 'nerve', 0),
    ('Deep fibular nerve.r', 'deep_fibular_n', 'Deep fibular (peroneal) nerve', 'nerve', 0),
    ('Superficial fibular nerve.r', 'sup_fibular_n', 'Superficial fibular nerve', 'nerve', 0),
    ('Medial sural cutaneous nerve.r', 'med_sural_cut_n', 'Medial sural cutaneous nerve', 'nerve', 0),
    ('Sural communicating branch of common fibular nerve.r', 'sural_comm_n', 'Sural communicating nerve', 'nerve', 0),
    ('Sural nerve.r', 'sural_n', 'Sural nerve', 'nerve', 0),
    ('Medial plantar nerve.r', 'med_plantar_n', 'Medial plantar nerve', 'nerve', 0),
    ('Lateral plantar nerve.r', 'lat_plantar_n', 'Lateral plantar nerve', 'nerve', 0),
]

S = []
for _bl_r, _sid, _lbl, _cat, _sub in _R_ITEMS:
    S.append((_bl_r, _sid, f'{_lbl} (R)', _cat, _sub))
    S.append((_bl_r[:-2] + '.l', f'{_sid}_l', f'{_lbl} (L)', _cat, _sub))

SKIN_REGIONS = [
    f'{_base}.{_sfx}'
    for _base in (
        'Anterior region of thigh', 'Posterior region of thigh',
        'Femoral triangle', 'Gluteal fold',
        'Anterior region of knee', 'Posterior region of knee', 'Popliteal fossa',
        'Anterior region of leg', 'Posterior region of leg',
        'Anterior region of ankle',
        'Medial retromalleolar region', 'Lateral retromalleolar region',
        'Medial malleolus', 'Lateral malleolus',
        'Heel region', 'Metatarsal region', 'Dorsum of foot', 'Sole',
        'Lateral border of foot', 'Medial border of foot', 'Hallucial eminence',
        'Medial part of longitudinal arch of foot', 'Lateral part of longitudinal arch of foot',
        'Proximal transverse arch of foot', 'Distal transverse arch of foot',
        'Dorsal surfaces of digits of foot', 'Plantar surfaces of digits of foot',
    )
    for _sfx in ('r', 'l')
]

PIN_NAMES = [
    'Medial epicondyle of femur.i',
    'Lateral epicondyle of femur.i',
    'Head of fibula.i',
    'Tibial tuberosity.i',
    'Medial malleolus.i',
    'Lateral malleolus.i',
]
KEEP_X_PINS = ()
KEEP_ALL_X_PINS = True

_BASE_ATTACH_PREFIX = {
    'sartorius': ('Sartorius',),
    'vastus_med': ('Vastus medialis',),
    'adductor_long': ('Adductor longus',),
    'adductor_mag': ('Adductor magnus',),
    'gastroc_med': ('Medial head of gastrocnemius',),
    'gastroc_lat': ('Lateral head of gastrocnemius',),
    'soleus': ('Soleus',),
    'tibialis_ant': ('Tibialis anterior',),
    'tibialis_post': ('Tibialis posterior',),
}
ATTACH_PREFIX = {}
for _k, _v in _BASE_ATTACH_PREFIX.items():
    ATTACH_PREFIX[_k] = _v
    ATTACH_PREFIX[f'{_k}_l'] = _v

_BASE_TENDON_CAP = {
    'gastroc_med': (0.015, 0.025),
    'gastroc_lat': (0.015, 0.025),
    'soleus': (0.012, 0.025),
    'tibialis_ant': (0.014, 0.022),
    'tibialis_post': (0.014, 0.022),
    'fhl': (0.014, 0.022),
    'fdl': (0.014, 0.022),
    'ehl': (0.012, 0.020),
    'edl': (0.012, 0.020),
}
TENDON_CAP = {}
for _k, _v in _BASE_TENDON_CAP.items():
    TENDON_CAP[_k] = _v
    TENDON_CAP[f'{_k}_l'] = _v

# Source curve radii preserved without blanket floors (see pipeline/reviewed_calibre_profiles.json)

_BASE_MAX_TRIS = {
    'femur': 4600,
    'tibia': 4600,
    'fibula': 3200,
    'patella': 1600,
    'talus': 2000,
    'calcaneus': 2200,
    'navicular': 1200,
    'med_meniscus': 1200,
    'lat_meniscus': 1200,
    'sartorius': 3000,
    'vastus_med': 3200,
    'vastus_lat': 3000,
    'vastus_int': 2800,
    'rectus_fem': 2800,
    'adductor_long': 2600,
    'adductor_mag': 3200,
    'gracilis': 2400,
    'biceps_fem_long': 2400,
    'biceps_fem_short': 2200,
    'semimembranosus': 2600,
    'semitendinosus': 2400,
    'gastroc_med': 2600,
    'gastroc_lat': 2600,
    'soleus': 3000,
    'plantaris': 1400,
    'popliteus': 1800,
    'tibialis_ant': 2600,
    'tibialis_post': 2400,
    'fibularis_long': 2200,
    'fibularis_brev': 2000,
    'fhl': 2200,
    'fdl': 2200,
    'ehl': 1800,
    'edl': 2000,
    'achilles_tendon': 1800,
    'knee_capsule': 2800,
    'oblique_popliteal_lig': 1200,
    'vasoadductor_mem': 1800,
    'vl_paraneural': 2200,
    'nvm': 1400,
    'smgn': 1000,
    'slgn': 1000,
    'imgn': 1000,
    'popliteal_fascia': 1800,
    'fascia_lata': 2800,
    'it_tract': 2200,
    'crural_fascia': 2800,
    'lat_patellar_ret': 1200,
    'med_patellar_ret': 1200,
    'ant_im_septum_leg': 1600,
    'post_im_septum_leg': 1600,
    'trans_im_septum': 1800,
    'flexor_ret': 1600,
    'sup_ext_ret': 1500,
    'inf_ext_ret': 1500,
    'sup_fibular_ret': 1200,
    'inf_fibular_ret': 1200,
    'femoral_a': 1800,
    'femoral_v': 1800,
    'popliteal_a': 1800,
    'popliteal_v': 1800,
    'genicular_v': 1600,
    'inf_med_gen_a': 1000,
    'inf_lat_gen_a': 1000,
    'mid_gen_a': 1000,
    'femoral_n': 1600,
    'ant_cut_fem_n': 1200,
    'lfcn': 1400,
    'obturator_n': 1400,
    'ant_obt_n': 1200,
    'post_obt_n': 1200,
    'post_fem_cut_n': 1400,
    'saphenous_n': 2200,
    'infrapatellar_n': 1200,
    'med_crural_cut_n': 1200,
    'sciatic_n': 1800,
    'tibial_n': 2200,
    'common_fibular_n': 1800,
    'deep_fibular_n': 1600,
    'sup_fibular_n': 1400,
    'med_sural_cut_n': 1200,
    'sural_comm_n': 1200,
    'sural_n': 1500,
    'med_plantar_n': 1400,
    'lat_plantar_n': 1400,
    'ant_tibial_a': 1600,
    'post_tibial_a': 1600,
    'dorsalis_pedis_a': 1400,
}
MAX_TRIS_OVERRIDE = {'skin': 9000}
for _k, _v in _BASE_MAX_TRIS.items():
    MAX_TRIS_OVERRIDE[_k] = _v
    MAX_TRIS_OVERRIDE[f'{_k}_l'] = _v


def LANDMARK_RULES(by_id, pins, cent):
    import numpy as np
    out = dict(pins)
    out['med_fem_condyle'] = cent('femur', lambda v: (v[:, 1] < v[:, 1].min() + 0.040) & (v[:, 0] > v[:, 0].mean() + 0.015))
    out['lat_fem_condyle'] = cent('femur', lambda v: (v[:, 1] < v[:, 1].min() + 0.040) & (v[:, 0] < v[:, 0].mean() - 0.015))
    out['patella'] = cent('patella')
    out['fibular_head'] = cent('fibula', lambda v: v[:, 1] > v[:, 1].max() - 0.022)
    out['tibial_tub'] = cent('tibia', lambda v: (v[:, 1] > v[:, 1].max() - 0.065) & (np.abs(v[:, 0] - v[:, 0].mean()) < 0.025) & (v[:, 2] > v[:, 2].max() - 0.015))
    out['med_malleolus'] = cent('tibia', lambda v: (v[:, 1] < v[:, 1].min() + 0.025) & (v[:, 0] > v[:, 0].mean() + 0.008))
    out['lat_malleolus'] = cent('fibula', lambda v: v[:, 1] < v[:, 1].min() + 0.025)
    out['popliteal_crease'] = cent('knee_capsule', lambda v: v[:, 2] < v[:, 2].min() + 0.015)

    out['med_fem_condyle_l'] = cent('femur_l', lambda v: (v[:, 1] < v[:, 1].min() + 0.040) & (v[:, 0] < v[:, 0].mean() - 0.015))
    out['lat_fem_condyle_l'] = cent('femur_l', lambda v: (v[:, 1] < v[:, 1].min() + 0.040) & (v[:, 0] > v[:, 0].mean() + 0.015))
    out['patella_l'] = cent('patella_l')
    out['fibular_head_l'] = cent('fibula_l', lambda v: v[:, 1] > v[:, 1].max() - 0.022)
    out['tibial_tub_l'] = cent('tibia_l', lambda v: (v[:, 1] > v[:, 1].max() - 0.065) & (np.abs(v[:, 0] - v[:, 0].mean()) < 0.025) & (v[:, 2] > v[:, 2].max() - 0.015))
    out['med_malleolus_l'] = cent('tibia_l', lambda v: (v[:, 1] < v[:, 1].min() + 0.025) & (v[:, 0] < v[:, 0].mean() - 0.008))
    out['lat_malleolus_l'] = cent('fibula_l', lambda v: v[:, 1] < v[:, 1].min() + 0.025)
    out['popliteal_crease_l'] = cent('knee_capsule_l', lambda v: v[:, 2] < v[:, 2].min() + 0.015)
    return out

