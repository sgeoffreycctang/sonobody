"""Lower Limb pod (Adductor Canal, Popliteal Sciatic, iPACK, Ankle PTN/DPN) catalog — Right side."""
BLEND_PATH = '/home/antigravity/hip-3d-sonoanatomy/.cache/z_anatomy/Z-Anatomy/Startup.blend'
ORIGIN = [-0.078, 0.025, 0.380]
Z_MIN, Z_MAX = 0.005, 0.78
X_MIN, X_MAX = -0.22, 0.02
Y_MIN, Y_MAX = -0.18, 0.18
SKIN_SUB = 0

S = [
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
    ('Posterior cruciate ligament.r', 'pcl', 'Posterior cruciate ligament', 'ligament', 0),
    ('Anterior cruciate ligament.r', 'acl', 'Anterior cruciate ligament', 'ligament', 0),
    ('Superficial part of tibial collateral ligament.r', 'mcl', 'Medial collateral ligament', 'ligament', 0),
    ('Fibular collateral ligament.r', 'lcl', 'Lateral collateral ligament', 'ligament', 0),
    ('Fascia lata.r', 'fascia_lata', 'Fascia lata', 'fascia', 0),
    ('Iliotibial tract.r', 'it_tract', 'Iliotibial tract', 'fascia', 0),
    ('Popliteal fascia.r', 'popliteal_fascia', 'Popliteal fascia', 'fascia', 0),
    ('Crural fascia.r', 'crural_fascia', 'Crural fascia', 'fascia', 0),
    ('Transverse intermuscular septum of leg.r', 'trans_im_septum', 'Deep transverse fascia of leg', 'fascia', 0),
    ('Interosseous membrane of leg.r', 'inteross_mem_leg', 'Interosseous membrane of leg', 'ligament', 0),
    ('Flexor retinaculum of ankle.r', 'flexor_ret', 'Flexor retinaculum (ankle)', 'fascia', 0),
    ('Superior extensor retinaculum of ankle.r', 'sup_ext_ret', 'Superior extensor retinaculum', 'fascia', 0),
    ('Inferior extensor retinaculum of ankle.r', 'inf_ext_ret', 'Inferior extensor retinaculum', 'fascia', 0),

    # Vessels
    ('Femoral artery.r', 'femoral_a', 'Femoral artery', 'artery', 0),
    ('Femoral vein.r', 'femoral_v', 'Femoral vein', 'vein', 0),
    ('Deep femoral artery.r', 'deep_femoral_a', 'Deep femoral artery', 'artery', 0),
    ('Great saphenous vein.r', 'gsv', 'Great saphenous vein', 'vein', 0),
    ('Small saphenous vein.r', 'ssv', 'Small saphenous vein', 'vein', 0),
    ('Popliteal artery.r', 'popliteal_a', 'Popliteal artery', 'artery', 0),
    ('Popliteal vein.r', 'popliteal_v', 'Popliteal vein', 'vein', 0),
    ('Superior medial genicular artery.r', 'sup_med_gen_a', 'Superior medial genicular artery', 'artery', 0),
    ('Superior lateral genicular artery.r', 'sup_lat_gen_a', 'Superior lateral genicular artery', 'artery', 0),
    ('Anterior tibial artery.r', 'ant_tibial_a', 'Anterior tibial artery', 'artery', 0),
    ('Posterior tibial artery.r', 'post_tibial_a', 'Posterior tibial artery', 'artery', 0),
    ('Anterior tibial veins.r', 'ant_tibial_v', 'Anterior tibial vein', 'vein', 0),
    ('Posterior tibial veins.r', 'post_tibial_v', 'Posterior tibial vein', 'vein', 0),
    ('Fibular artery.r', 'fibular_a', 'Fibular artery', 'artery', 0),
    ('Fibular veins.r', 'fibular_v', 'Fibular vein', 'vein', 0),
    ('Dorsalis pedis artery.r', 'dorsalis_pedis_a', 'Dorsalis pedis artery', 'artery', 0),

    # Nerves
    ('Sciatic nerve.r', 'sciatic_n', 'Sciatic nerve', 'nerve', 0),
    ('Tibial nerve.r', 'tibial_n', 'Tibial nerve', 'nerve', 0),
    ('Common fibular nerve.r', 'common_fibular_n', 'Common fibular (peroneal) nerve', 'nerve', 0),
    ('Saphenous nerve.r', 'saphenous_n', 'Saphenous nerve', 'nerve', 0),
    ('Deep fibular nerve.r', 'deep_fibular_n', 'Deep fibular (peroneal) nerve', 'nerve', 0),
    ('Superficial fibular nerve.r', 'sup_fibular_n', 'Superficial fibular nerve', 'nerve', 0),
    ('Sural nerve.r', 'sural_n', 'Sural nerve', 'nerve', 0),
]

SKIN_REGIONS = [
    'Anterior region of thigh.r', 'Posterior region of thigh.r',
    'Anterior region of knee.r', 'Posterior region of knee.r',
    'Anterior region of leg.r', 'Posterior region of leg.r',
    'Anterior region of ankle.r',
    'Medial retromalleolar region.r', 'Lateral retromalleolar region.r',
    'Heel region.r', 'Metatarsal region.r', 'Dorsum of foot.r',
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

ATTACH_PREFIX = {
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

TENDON_CAP = {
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

DEFAULT_MIN_R = {'nerve': 0.0013, 'artery': 0.0014, 'vein': 0.0015}
MIN_R = {
    'sciatic_n': 0.0038,
    'tibial_n': 0.0024,
    'common_fibular_n': 0.0020,
    'saphenous_n': 0.0015,
    'deep_fibular_n': 0.0014,
    'sup_fibular_n': 0.0014,
    'sural_n': 0.0013,
    'femoral_a': 0.0035,
    'femoral_v': 0.0040,
    'popliteal_a': 0.0032,
    'popliteal_v': 0.0038,
    'ant_tibial_a': 0.0016,
    'post_tibial_a': 0.0017,
    'dorsalis_pedis_a': 0.0015,
}

MAX_TRIS_OVERRIDE = {
    'skin': 6800,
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
    'vasoadductor_mem': 1800,
    'vl_paraneural': 2200,
    'nvm': 1400,
    'popliteal_fascia': 1800,
    'fascia_lata': 2800,
    'it_tract': 2200,
    'crural_fascia': 2800,
    'trans_im_septum': 1800,
    'flexor_ret': 1600,
    'sup_ext_ret': 1500,
    'inf_ext_ret': 1500,
    'femoral_a': 1800,
    'femoral_v': 1800,
    'popliteal_a': 1800,
    'popliteal_v': 1800,
    'saphenous_n': 1800,
    'sciatic_n': 1800,
    'tibial_n': 2200,
    'common_fibular_n': 1800,
    'deep_fibular_n': 1600,
    'sup_fibular_n': 1400,
    'sural_n': 1500,
    'ant_tibial_a': 1600,
    'post_tibial_a': 1600,
    'dorsalis_pedis_a': 1400,
}


def LANDMARK_RULES(by_id, pins, cent):
    import numpy as np
    out = dict(pins)
    out['med_fem_condyle'] = cent('femur', lambda v: (v[:, 1] < -0.29) & (v[:, 0] > 0.02))
    out['lat_fem_condyle'] = cent('femur', lambda v: (v[:, 1] < -0.29) & (v[:, 0] < -0.02))
    out['patella'] = cent('patella')
    out['fibular_head'] = cent('fibula', lambda v: v[:, 1] > v[:, 1].max() - 0.022)
    out['tibial_tub'] = cent('tibia', lambda v: (v[:, 1] > -0.03) & (v[:, 1] < 0.04) & (v[:, 2] > v[:, 2].max() - 0.015))
    out['med_malleolus'] = cent('tibia', lambda v: (v[:, 1] < v[:, 1].min() + 0.025) & (v[:, 0] > -0.005))
    out['lat_malleolus'] = cent('fibula', lambda v: v[:, 1] < v[:, 1].min() + 0.025)
    out['popliteal_crease'] = cent('knee_capsule', lambda v: v[:, 2] < v[:, 2].min() + 0.015)
    return out
