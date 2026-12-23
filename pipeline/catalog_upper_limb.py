"""Upper Limb pod (Arm, Elbow, Forearm, Wrist & Hand to fingertips) catalog — Bilateral X=0 registration."""
from config import BLEND_PATH, POD_SPECS  # noqa: E402

ORIGIN = list(POD_SPECS['upper_limb']['origin_blender'])
Z_MIN, Z_MAX = 0.680, 1.360
X_MIN, X_MAX = -0.380, 0.380
Y_MIN, Y_MAX = -0.180, 0.180
KEEP_ALL_X_PINS = True
SKIN_SUB = 0

_R_ITEMS = [
    # Bones (arm, forearm, wrist carpals, metacarpals)
    ('Humerus.r', 'humerus', 'Humerus', 'bone', 0),
    ('Radius.r', 'radius', 'Radius', 'bone', 0),
    ('Ulna.r', 'ulna', 'Ulna', 'bone', 0),
    ('Scaphoid bone.r', 'scaphoid', 'Scaphoid bone', 'bone', 0),
    ('Lunate bone.r', 'lunate', 'Lunate bone', 'bone', 0),
    ('Triquetrum bone.r', 'triquetrum', 'Triquetrum bone', 'bone', 0),
    ('Pisiform bone.r', 'pisiform', 'Pisiform bone', 'bone', 0),
    ('Trapezium bone.r', 'trapezium', 'Trapezium bone', 'bone', 0),
    ('Trapezoid bone.r', 'trapezoid', 'Trapezoid bone', 'bone', 0),
    ('Capitate bone.r', 'capitate', 'Capitate bone', 'bone', 0),
    ('Hamate bone.r', 'hamate', 'Hamate bone', 'bone', 0),
    ('First metacarpal bone.r', 'metacarpal_1', '1st metacarpal bone', 'bone', 0),
    ('Second metacarpal bone.r', 'metacarpal_2', '2nd metacarpal bone', 'bone', 0),
    ('Third metacarpal bone.r', 'metacarpal_3', '3rd metacarpal bone', 'bone', 0),
    ('Fourth metacarpal bone.r', 'metacarpal_4', '4th metacarpal bone', 'bone', 0),
    ('Fifth metacarpal bone.r', 'metacarpal_5', '5th metacarpal bone', 'bone', 0),

    # Joint capsules, interosseous membrane, fasciae & retinacula
    ('Articular capsule of elbow joint.r', 'elbow_capsule', 'Elbow joint capsule', 'capsule', 0),
    ('Articular capsule of radiocarpal joint.r', 'wrist_capsule', 'Radiocarpal (wrist) capsule', 'capsule', 0),
    ('Interosseous membrane of forearm.r', 'inteross_mem_forearm', 'Interosseous membrane of forearm', 'ligament', 0),
    ('Deltoid fascia.r', 'deltoid_fascia', 'Deltoid fascia', 'fascia', 0),
    ('Brachial fascia.r', 'brachial_fascia', 'Brachial fascia', 'fascia', 0),
    ('Lateral intermuscular septum of arm.r', 'lat_im_septum_arm', 'Lateral intermuscular septum of arm', 'fascia', 0),
    ('Medial intermuscular septum of arm.r', 'med_im_septum_arm', 'Medial intermuscular septum of arm', 'fascia', 0),
    ('Antebrachial fascia.r', 'antebrachial_fascia', 'Antebrachial fascia', 'fascia', 0),
    ('Flexor retinaculum of wrist.r', 'flexor_retinaculum_hand', 'Flexor retinaculum (transverse carpal lig.)', 'fascia', 0),
    ('Extensor retinaculum of wrist.r', 'extensor_retinaculum_hand', 'Extensor retinaculum (wrist)', 'fascia', 0),
    ('Palmar aponeurosis.r', 'palmar_aponeurosis', 'Palmar aponeurosis', 'fascia', 0),
    ('Dorsal fascia of hand.r', 'dorsal_fascia_hand', 'Dorsal fascia of hand', 'fascia', 0),

    # Shoulder/Arm/Forearm/Hand Muscles
    ('Clavicular part of deltoid muscle.r', 'deltoid_clav', 'Deltoid (clavicular)', 'muscle', 0),
    ('Acromial part of deltoid muscle.r', 'deltoid_acrom', 'Deltoid (acromial)', 'muscle', 0),
    ('Scapular spinal part of deltoid muscle.r', 'deltoid_spin', 'Deltoid (spinal)', 'muscle', 0),
    ('Coracobrachialis muscle.r', 'coracobrach', 'Coracobrachialis', 'muscle', 0),
    ('Short head of biceps brachii.r', 'biceps_sh', 'Biceps brachii (short head)', 'muscle', 0),
    ('Long head of biceps brachii.r', 'biceps_lh', 'Biceps brachii (long head)', 'muscle', 0),
    ('Long head of triceps brachii.r', 'triceps_lh', 'Triceps (long head)', 'muscle', 0),
    ('Lateral head of triceps brachii.r', 'triceps_lat', 'Triceps (lateral head)', 'muscle', 0),
    ('Medial head of triceps brachii.r', 'triceps_med', 'Triceps (medial head)', 'muscle', 0),
    ('Teres major muscle.r', 'teres_major', 'Teres major', 'muscle', 0),
    ('Teres minor muscle.r', 'teres_minor', 'Teres minor', 'muscle', 0),
    ('Subscapularis muscle.r', 'subscapularis', 'Subscapularis', 'muscle', 0),
    ('Infraspinatus muscle.r', 'infraspinatus', 'Infraspinatus', 'muscle', 0),
    ('Clavicular head of pectoralis major muscle.r', 'pec_maj_clav', 'Pectoralis major (clavicular)', 'muscle', 0),
    ('Sternocostal head of pectoralis major muscle.r', 'pec_maj_stern', 'Pectoralis major (sternocostal)', 'muscle', 0),
    ('Pectoralis minor muscle.r', 'pec_minor', 'Pectoralis minor', 'muscle', 0),
    ('Latissimus dorsi muscle.r', 'lat_dorsi', 'Latissimus dorsi', 'muscle', 0),
    ('Brachialis muscle.r', 'brachialis', 'Brachialis', 'muscle', 0),
    ('Brachioradialis muscle.r', 'brachioradialis', 'Brachioradialis', 'muscle', 0),
    ('Anconeus muscle.r', 'anconeus', 'Anconeus', 'muscle', 0),
    ('Superficial head of pronator teres.r', 'pronator_teres_hum', 'Pronator teres (humeral head)', 'muscle', 0),
    ('Deep head of pronator teres.r', 'pronator_teres_uln', 'Pronator teres (ulnar head)', 'muscle', 0),
    ('Supinator.r', 'supinator', 'Supinator', 'muscle', 0),
    ('Pronator quadratus.r', 'pronator_quadratus', 'Pronator quadratus', 'muscle', 0),
    ('Flexor carpi radialis.r', 'fcr', 'Flexor carpi radialis (FCR)', 'muscle', 0),
    ('Palmaris longus muscle.r', 'palmaris_longus', 'Palmaris longus', 'muscle', 0),
    ('Humeral head of flexor carpi ulnaris.r', 'fcu_hum', 'Flexor carpi ulnaris (humeral)', 'muscle', 0),
    ('Ulnar head of flexor carpi ulnaris.r', 'fcu_uln', 'Flexor carpi ulnaris (ulnar)', 'muscle', 0),
    ('Humero-ulnar head of flexor digitorum superficialis.r', 'fds_hu', 'Flexor digitorum superficialis (humeroulnar)', 'muscle', 0),
    ('Radial head of flexor digitorum superficialis.r', 'fds_rad', 'Flexor digitorum superficialis (radial)', 'muscle', 0),
    ('Flexor digitorum profundus.r', 'fdp', 'Flexor digitorum profundus (FDP)', 'muscle', 0),
    ('Flexor pollicis longus.r', 'fpl', 'Flexor pollicis longus (FPL)', 'muscle', 0),
    ('Extensor carpi radialis longus.r', 'ecrl', 'Extensor carpi radialis longus (ECRL)', 'muscle', 0),
    ('Extensor carpi radialis brevis.r', 'ecrb', 'Extensor carpi radialis brevis (ECRB)', 'muscle', 0),
    ('Extensor digitorum.r', 'extensor_digitorum', 'Extensor digitorum (EDC)', 'muscle', 0),
    ('Extensor digiti minimi.r', 'extensor_digiti_min', 'Extensor digiti minimi', 'muscle', 0),
    ('Humeral head of extensor carpi ulnaris.r', 'ecu_hum', 'Extensor carpi ulnaris (humeral)', 'muscle', 0),
    ('Ulnar head of extensor carpi ulnaris.r', 'ecu_uln', 'Extensor carpi ulnaris (ulnar)', 'muscle', 0),
    ('Abductor pollicis longus.r', 'apl', 'Abductor pollicis longus (APL)', 'muscle', 0),
    ('Extensor pollicis brevis.r', 'epb', 'Extensor pollicis brevis (EPB)', 'muscle', 0),
    ('Extensor pollicis longus.r', 'epl', 'Extensor pollicis longus (EPL)', 'muscle', 0),
    ('Extensor indicis.r', 'extensor_indicis', 'Extensor indicis', 'muscle', 0),
    ('Abductor pollicis brevis.r', 'apb', 'Abductor pollicis brevis (thenar)', 'muscle', 0),
    ('Abductor digiti minimi of hand.r', 'adm_hand', 'Abductor digiti minimi (hypothenar)', 'muscle', 0),

    # Bursae & carpal flexor sheath
    ('Bicipitoradial bursa.r', 'bicipitoradial_bursa', 'Bicipitoradial bursa', 'bursa', 0),
    ('Subtendinous bursa of triceps brachii muscle.r', 'triceps_bursa', 'Olecranon / triceps subtendinous bursa', 'bursa', 0),
    ('Common flexor tendon sheath.r', 'carpal_flexor_sheath', 'Common flexor tendon sheath (ulnar bursa)', 'bursa', 0),

    # Arteries & Veins
    ('Brachial artery.r', 'brachial_a', 'Brachial artery', 'artery', 0),
    ('Deep brachial artery.r', 'prof_brach_a', 'Profunda brachii artery', 'artery', 0),
    ('Radial artery.r', 'radial_a', 'Radial artery', 'artery', 0),
    ('Ulnar artery.r', 'ulnar_a', 'Ulnar artery', 'artery', 0),
    ('Common interosseous artery.r', 'comm_inteross_a', 'Common interosseous artery', 'artery', 0),
    ('Posterior interosseous artery.r', 'post_inteross_a', 'Posterior interosseous artery', 'artery', 0),
    ('Brachial veins.r', 'brachial_v', 'Brachial veins', 'vein', 0),
    ('Cephalic vein.r', 'cephalic_v', 'Cephalic vein', 'vein', 0),
    ('Basilic vein.r', 'basilic_v', 'Basilic vein', 'vein', 0),
    ('Radial veins.r', 'radial_v', 'Radial veins', 'vein', 0),
    ('Ulnar veins.r', 'ulnar_v', 'Ulnar veins', 'vein', 0),
    ('Median cubital vein.r', 'med_cubital_v', 'Median cubital vein', 'vein', 0),
    ('Median antebrachial vein.r', 'med_antebrach_v', 'Median antebrachial vein', 'vein', 0),

    # Nerves
    ('Median nerve.r', 'median_n', 'Median nerve', 'nerve', 0),
    ('Anterior interosseous nerve of forearm.r', 'ain_n', 'Anterior interosseous nerve (AIN)', 'nerve', 0),
    ('Palmar branch of median nerve.r', 'palmar_median_n', 'Palmar cutaneous branch (median n.)', 'nerve', 0),
    ('Ulnar nerve.r', 'ulnar_n', 'Ulnar nerve', 'nerve', 0),
    ('Palmar branch of ulnar nerve.r', 'palmar_ulnar_n', 'Palmar cutaneous branch (ulnar n.)', 'nerve', 0),
    ('Dorsal branch of ulnar nerve.r', 'dorsal_ulnar_n', 'Dorsal cutaneous branch (ulnar n.)', 'nerve', 0),
    ('Superficial branch of ulnar nerve.r', 'sup_ulnar_n', 'Superficial terminal branch (ulnar n.)', 'nerve', 0),
    ('Deep branch of ulnar nerve.r', 'deep_ulnar_n', 'Deep motor branch (ulnar n.)', 'nerve', 0),
    ('Radial nerve.r', 'radial_n', 'Radial nerve', 'nerve', 0),
    ('Deep branch of radial nerve.r', 'deep_radial_n', 'Deep branch of radial nerve', 'nerve', 0),
    ('Posterior interosseous nerve of forearm.r', 'pin_n', 'Posterior interosseous nerve (PIN)', 'nerve', 0),
    ('Superficial branch of radial nerve.r', 'sup_radial_n', 'Superficial radial nerve (SRN)', 'nerve', 0),
    ('Musculocutaneous nerve.r', 'mcn', 'Musculocutaneous nerve', 'nerve', 0),
    ('Lateral antebrachial cutaneous nerve.r', 'labcn', 'Lateral antebrachial cutaneous n. (LABCN)', 'nerve', 0),
    ('Posterior antebrachial cutaneous nerve.r', 'pabcn', 'Posterior antebrachial cutaneous n.', 'nerve', 0),
    ('Medial brachial cutaneous nerve.r', 'mbcn', 'Medial brachial cutaneous nerve', 'nerve', 0),
    ('Medial antebrachial cutaneous nerve.r', 'mabcn', 'Medial antebrachial cutaneous n. (MABCN)', 'nerve', 0),
]

S = []
for _bl_r, _sid, _lbl, _cat, _sub in _R_ITEMS:
    S.append((_bl_r, _sid, f'{_lbl} (R)', _cat, _sub))
    S.append((_bl_r[:-2] + '.l', f'{_sid}_l', f'{_lbl} (L)', _cat, _sub))

_R_GROUPS = [
    (
        (
            'Proximal phalanx of first finger of hand', 'Distal phalanx of first finger of hand',
            'Proximal phalanx of second finger of hand', 'Middle phalanx of second finger of hand', 'Distal phalanx of second finger of hand',
            'Proximal phalanx of third finger of hand', 'Middle phalanx of third finger of hand', 'Distal phalanx of third finger of hand',
            'Proximal phalanx of fourth finger of hand', 'Middle phalanx of fourth finger of hand', 'Distal phalanx of fourth finger of hand',
            'Proximal phalanx of fifth finger of hand', 'Middle phalanx of fifth finger of hand', 'Distal phalanx of fifth finger of hand',
        ),
        'hand_phalanges', 'Phalanges of fingers (I–V)', 'bone',
    ),
    (
        (
            'Annular ligament of radius', 'Quadrate ligament', 'Oblique cord',
            'Radial collateral ligament', 'Ulnar collateral ligament',
        ),
        'elbow_ligs', 'Elbow collateral & annular ligaments', 'ligament',
    ),
    (
        (
            'Scapholunate interosseous ligament', 'Lunotriquetral interosseous ligament',
            'Capitohamate interosseous ligament', 'Trapeziotrapezoidal interosseous ligament',
            'Trapezoideocapitate interosseous ligament',
            'Palmar capitohamate ligament', 'Palmar lunotriquetral ligament',
            'Palmar scaphotriquetral ligament', 'Palmar trapezoideocapitate ligament',
            'Dorsal scaphotriquetral ligament', 'Scaphocapitate ligament',
            'Scaphotrapeziotrapezoidal ligament', 'Triquetrocapitate ligament',
            'Triquetrohamate ligament', 'Pisohamate ligament', 'Pisometacarpal ligament',
            'Pisotriquetral ligament', 'Dorsal intercarpal ligaments',
            'Dorsal carpometacarpal ligaments', 'Palmar carpometacarpal ligaments',
            'Dorsal metacarpal ligaments', 'Palmar metacarpal ligaments',
            'Interosseous metacarpal ligaments',
        ),
        'hand_intercarpal_cmc_ligs', 'Intercarpal & carpometacarpal ligs.', 'ligament',
    ),
    (
        (
            'Articular capsules of metacarpophalangeal joints',
            'Articular capsules of proximal interphalangeal joints',
            'Articular capsules of distal interphalangeal joints',
            'Collateral metacarpophalangeal ligaments',
            'Deep transverse metacarpal ligament',
            'Superficial transverse metacarpal ligament',
            'Collateral interphalangeal ligaments of hand',
            'Palmar interphalangeal ligaments',
        ),
        'hand_mcp_ip_ligs', 'MCP & interphalangeal capsules/ligs.', 'ligament',
    ),
    (
        (
            'Opponens pollicis muscle', 'Superficial head of flexor pollicis brevis',
            'Deep head of flexor pollicis brevis', 'Oblique head of adductor pollicis',
            'Transverse head of adductor pollicis',
            'Flexor digiti minimi of hand', 'Opponens digiti minimi muscle of hand',
            'Lumbrical muscles of hand', 'Dorsal interossei muscles of hand', 'Palmar interossei muscles',
        ),
        'hand_intrinsic_deep', 'Deep thenar, hypothenar & interosseous mm.', 'muscle',
    ),
    (
        (
            'Synovial sheaths of digits of hand',
            'Cruciform part of fibrous sheath of digit of hand',
            'Tendon sheath - abd. pollicis longus - ext. pollicis brevis',
            'Tendon sheath of extensor digitorum and extensor indicis',
            'Tendon sheath of extensors carpi radialis',
        ),
        'tendon_sheaths_hand', 'Digital & wrist tendon sheaths', 'bursa',
    ),
    (
        (
            '(Ulnar recurrent artery)', 'Superior ulnar collateral artery', 'Inferior ulnar collateral artery',
            'Middle collateral artery', 'Radial collateral artery', 'Recurrent interosseous artery',
        ),
        'arm_elbow_collateral_a', 'Elbow collateral & recurrent arteries', 'artery',
    ),
    (
        (
            'Superficial palmar arch', 'Deep palmar arch',
            'Palmar carpal branch of radial artery', 'Dorsal carpal branch of ulnar artery',
            'Dorsal carpal anastomosis', 'Palmar metacarpal arteries', 'Dorsal metacarpal arteries',
            'Common palmar digital arteries', 'Proper palmar digital arteries',
            'Dorsal digital arteries of hand',
        ),
        'hand_arteries', 'Palmar arches & digital arteries', 'artery',
    ),
    (
        (
            'Superficial venous palmar arch', 'Deep venous palmar arch',
            'Dorsal venous network of hand', 'Palmar digital veins', 'Dorsal digital veins of hand',
        ),
        'hand_veins', 'Palmar/dorsal venous arches & digital veins', 'vein',
    ),
    (
        (
            'Anterior branch of medial antebrachial cutaneous nerve',
            'Posterior branch of medial antebrachial cutaneous nerve',
            'Muscular branches of median nerve', 'Muscular branches of radial nerve',
            'Muscular branches of ulnar nerve',
            '(Communicating branch of median nerve with ulnar nerve)',
            'Common palmar digital branches of median nerve',
            'Proper palmar digital branches of median nerve',
            'Common palmar digital branches of ulnar nerve',
            'Proper palmar digital branches of ulnar nerve',
            'Dorsal digital branches of radial nerve', 'Dorsal digital branches of ulnar nerve',
        ),
        'hand_nerves_distal', 'Forearm/hand muscular & digital branches', 'nerve',
    ),
    (
        ('Cubital nodes', 'Supratrochlear nodes'),
        'ln_upper_limb', 'Cubital & supratrochlear lymph nodes', 'node',
    ),
]

GROUPS = []
for _bases, _sid, _lbl, _cat in _R_GROUPS:
    GROUPS.append((tuple(f'{b}.r' for b in _bases), _sid, f'{_lbl} (R)', _cat, 0))
    GROUPS.append((tuple(f'{b}.l' for b in _bases), f'{_sid}_l', f'{_lbl} (L)', _cat, 0))

# Radiocarpal/DRUJ ligaments (note 'Ulnopisiform ligament' lacks '.r' on right side in Z-Anatomy)
_WRIST_RC_COMMON = (
    'Articular disc of distal radio-ulnar joint', 'Palmar radio-ulnar ligament', 'Dorsal radio-ulnar ligament',
    'Radial collateral ligament of wrist joint', 'Ulnar collateral ligament of wrist joint',
    'Dorsal radiocarpal ligament', 'Radioscaphocapitate ligament', 'Radiocapitate ligament',
    'Radiate carpal ligament', 'Dorsal ulnocarpal ligament', 'Ulnolunate ligament',
    'Ulnotriquetral ligament', 'Ulnocapitate ligament',
)
GROUPS.append((
    tuple(f'{b}.r' for b in _WRIST_RC_COMMON) + ('Ulnopisiform ligament',),
    'wrist_radiocarpal_ligs', 'Radiocarpal & TFCC ligaments (R)', 'ligament', 0,
))
GROUPS.append((
    tuple(f'{b}.l' for b in _WRIST_RC_COMMON) + ('Ulnopisiform ligament.l',),
    'wrist_radiocarpal_ligs_l', 'Radiocarpal & TFCC ligaments (L)', 'ligament', 0,
))

SKIN_REGIONS = [
    f'{_base}.{_sfx}'
    for _base in (
        'Deltoid region',
        'Anterior region of arm', 'Posterior region of arm',
        'Lateral bicipital groove', 'Medial bicipital groove',
        'Cubital fossa', 'Anterior region of elbow', 'Posterior region of elbow',
        'Anterior region of forearm', 'Posterior region of forearm',
        'Lateral border of forearm', 'Medial border of forearm',
        'Anterior region of wrist', 'Posterior region of wrist', 'Radial foveola',
        'Dorsum of hand', 'Palm',
        'Dorsal surfaces of digits of hand', 'Palmar surfaces of digits of hand',
    )
    for _sfx in ('r', 'l')
]

PIN_NAMES = [
    'Medial epicondyle of humerus.i',
    'Lateral epicondyle of humerus.i',
    'Olecranon.i',
    'Ulnar styloid process.i',
    'Groove for ulnar nerve.i',
]
KEEP_X_PINS = ()
KEEP_ALL_X_PINS = True

_BASE_ATTACH_PREFIX = {
    'biceps_sh': ('Short head of biceps brachii', 'Biceps brachii muscle'),
    'biceps_lh': ('Long head of biceps brachii', 'Biceps brachii muscle'),
    'brachialis': ('Brachialis muscle',),
    'triceps_lh': ('Long head of triceps brachii', 'Triceps brachii muscle'),
    'triceps_lat': ('Lateral head of triceps brachii', 'Triceps brachii muscle'),
    'brachioradialis': ('Brachioradialis muscle',),
    'pronator_teres_hum': ('Pronator teres',),
    'fcr': ('Flexor carpi radialis',),
    'fcu_hum': ('Flexor carpi ulnaris',),
    'fds_hu': ('Flexor digitorum superficialis',),
    'fdp': ('Flexor digitorum profundus',),
    'fpl': ('Flexor pollicis longus',),
    'ecrl': ('Extensor carpi radialis longus',),
    'extensor_digitorum': ('Extensor digitorum',),
}
ATTACH_PREFIX = {}
for _k, _v in _BASE_ATTACH_PREFIX.items():
    ATTACH_PREFIX[_k] = _v
    ATTACH_PREFIX[f'{_k}_l'] = _v

_BASE_TENDON_CAP = {
    'biceps_sh': (0.015, 0.025),
    'biceps_lh': (0.015, 0.025),
    'triceps_lh': (0.014, 0.028),
    'brachioradialis': (0.012, 0.024),
    'fcr': (0.012, 0.028),
    'palmaris_longus': (0.012, 0.028),
    'fcu_hum': (0.012, 0.024),
    'fds_hu': (0.012, 0.028),
    'fdp': (0.012, 0.028),
    'fpl': (0.012, 0.026),
    'ecrl': (0.012, 0.024),
    'ecrb': (0.012, 0.024),
    'extensor_digitorum': (0.012, 0.026),
}
TENDON_CAP = {}
for _k, _v in _BASE_TENDON_CAP.items():
    TENDON_CAP[_k] = _v
    TENDON_CAP[f'{_k}_l'] = _v

_BASE_MAX_TRIS = {
    'humerus': 3200, 'radius': 2800, 'ulna': 2800,
    'scaphoid': 600, 'lunate': 500, 'triquetrum': 450, 'pisiform': 450,
    'trapezium': 500, 'trapezoid': 450, 'capitate': 550, 'hamate': 550,
    'metacarpal_1': 500, 'metacarpal_2': 450, 'metacarpal_3': 450,
    'metacarpal_4': 450, 'metacarpal_5': 450, 'hand_phalanges': 900,
    'elbow_capsule': 1400, 'wrist_capsule': 1000, 'inteross_mem_forearm': 1000,
    'deltoid_fascia': 1200, 'brachial_fascia': 1800,
    'lat_im_septum_arm': 1000, 'med_im_septum_arm': 1000,
    'antebrachial_fascia': 2000,
    'flexor_retinaculum_hand': 1100, 'extensor_retinaculum_hand': 900,
    'palmar_aponeurosis': 800, 'dorsal_fascia_hand': 800,
    'elbow_ligs': 650, 'wrist_radiocarpal_ligs': 750,
    'hand_intercarpal_cmc_ligs': 800, 'hand_mcp_ip_ligs': 800,
    'deltoid_clav': 1200, 'deltoid_acrom': 1400, 'deltoid_spin': 1200,
    'coracobrach': 1200, 'biceps_sh': 1800, 'biceps_lh': 1800,
    'triceps_lh': 1800, 'triceps_lat': 1600, 'triceps_med': 1600,
    'brachialis': 2200, 'brachioradialis': 1800, 'anconeus': 900,
    'pronator_teres_hum': 1400, 'pronator_teres_uln': 900,
    'supinator': 1200, 'pronator_quadratus': 1000,
    'fcr': 1400, 'palmaris_longus': 1000,
    'fcu_hum': 1400, 'fcu_uln': 1100,
    'fds_hu': 1800, 'fds_rad': 1100, 'fdp': 1800, 'fpl': 1400,
    'ecrl': 1400, 'ecrb': 1200, 'extensor_digitorum': 1500, 'extensor_digiti_min': 900,
    'ecu_hum': 1100, 'ecu_uln': 900,
    'apl': 1000, 'epb': 800, 'epl': 900, 'extensor_indicis': 800,
    'apb': 700, 'adm_hand': 700, 'hand_intrinsic_deep': 950,
    'bicipitoradial_bursa': 360, 'triceps_bursa': 360, 'carpal_flexor_sheath': 700,
    'tendon_sheaths_hand': 850,
    'brachial_a': 1400, 'prof_brach_a': 1100,
    'radial_a': 1400, 'ulnar_a': 1400, 'comm_inteross_a': 650, 'post_inteross_a': 700,
    'arm_elbow_collateral_a': 750, 'hand_arteries': 850,
    'brachial_v': 1200, 'cephalic_v': 1400, 'basilic_v': 1400,
    'radial_v': 1100, 'ulnar_v': 1100, 'med_cubital_v': 900, 'med_antebrach_v': 800,
    'hand_veins': 800,
    'median_n': 2200, 'ain_n': 1100, 'palmar_median_n': 800,
    'ulnar_n': 2200, 'palmar_ulnar_n': 800, 'dorsal_ulnar_n': 800,
    'sup_ulnar_n': 800, 'deep_ulnar_n': 900,
    'radial_n': 2000, 'deep_radial_n': 1100, 'pin_n': 1300, 'sup_radial_n': 1300,
    'mcn': 1200, 'labcn': 1100, 'pabcn': 1000, 'mbcn': 900, 'mabcn': 1100,
    'hand_nerves_distal': 900, 'ln_upper_limb': 380,
}
MAX_TRIS_OVERRIDE = {'skin': 9000}
for _k, _v in _BASE_MAX_TRIS.items():
    MAX_TRIS_OVERRIDE[_k] = _v
    MAX_TRIS_OVERRIDE[f'{_k}_l'] = _v


def LANDMARK_RULES(by_id, pins, cent):
    import numpy as np
    out = dict(pins)
    out['med_epicondyle'] = cent('humerus', lambda v: (v[:, 1] < v[:, 1].min() + 0.032) & (v[:, 0] > v[:, 0].mean() + 0.012))
    out['lat_epicondyle'] = cent('humerus', lambda v: (v[:, 1] < v[:, 1].min() + 0.032) & (v[:, 0] < v[:, 0].mean() - 0.012))
    out['olecranon'] = cent('ulna', lambda v: (v[:, 1] > v[:, 1].max() - 0.030) & (v[:, 2] < v[:, 2].min() + 0.018))
    out['radial_styloid'] = cent('radius', lambda v: (v[:, 1] < v[:, 1].min() + 0.020) & (v[:, 0] < v[:, 0].mean() - 0.005))
    out['ulnar_styloid'] = cent('ulna', lambda v: (v[:, 1] < v[:, 1].min() + 0.020) & (v[:, 0] > v[:, 0].mean() + 0.004))
    out['pisiform'] = cent('pisiform')
    out['mid_forearm'] = cent('radius', lambda v: np.abs(v[:, 1] - v[:, 1].mean()) < 0.015)

    out['med_epicondyle_l'] = cent('humerus_l', lambda v: (v[:, 1] < v[:, 1].min() + 0.032) & (v[:, 0] < v[:, 0].mean() - 0.012))
    out['lat_epicondyle_l'] = cent('humerus_l', lambda v: (v[:, 1] < v[:, 1].min() + 0.032) & (v[:, 0] > v[:, 0].mean() + 0.012))
    out['olecranon_l'] = cent('ulna_l', lambda v: (v[:, 1] > v[:, 1].max() - 0.030) & (v[:, 2] < v[:, 2].min() + 0.018))
    out['radial_styloid_l'] = cent('radius_l', lambda v: (v[:, 1] < v[:, 1].min() + 0.020) & (v[:, 0] > v[:, 0].mean() + 0.005))
    out['ulnar_styloid_l'] = cent('ulna_l', lambda v: (v[:, 1] < v[:, 1].min() + 0.020) & (v[:, 0] < v[:, 0].mean() - 0.004))
    out['pisiform_l'] = cent('pisiform_l')
    out['mid_forearm_l'] = cent('radius_l', lambda v: np.abs(v[:, 1] - v[:, 1].mean()) < 0.015)
    return out
