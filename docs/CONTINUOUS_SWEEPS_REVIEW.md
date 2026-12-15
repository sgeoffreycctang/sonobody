# SonoBody v5.0 Continuous Non-Preset Sweeps & Bidirectional Seam Review

**Verification Suite:** [`tests/integration/verify_4way_matrix.py`](file:///home/antigravity/sgeoffreycctang/sonobody/tests/integration/verify_4way_matrix.py) (`--part 2`) & [`pipeline/validate_seams_and_calibres.py`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/validate_seams_and_calibres.py)  
**Composite Plate:** `plate_sweeps_oblique_seams.png` (`9`-tile grid across all 6 anatomical pods in `Condition D`: `v5` Anatomy + `v5` Acoustics)

---

## 1. Non-Preset Transverse, Longitudinal & Oblique Sweeps (`Condition D`)

All sweeps start from a named baseline pose and apply real millimetre slides/shifts (`ProbePose.slide`, `ProbePose.shift`) plus `22°–90°` probe rotations and `6°–12°` tilts away from calibrated presets. Live curve hits come from [`localAcousticField.ts`](file:///home/antigravity/sgeoffreycctang/sonobody/src/anatomy/localAcousticField.ts) over [`neurovascular_curves_v5.json`](file:///home/antigravity/sgeoffreycctang/sonobody/public/models/neurovascular_curves_v5.json) (`306` structures / `696` splines):

| Region | Base Preset | Sweep Maneuver | World Origin `o` (`m`) | Visible B-Mode / Slice Labels | Curve Hits (`Sub-Res`) | Observations |
| :--- | :--- | :--- | :---: | :--- | :---: | :--- |
| `head_face` | `gon` | Transverse `+8 mm` lateral | `[-0.0072, +0.5314, -0.0587]` | `10` (`Greater occipital n.`, `C2 (Axis)`, `Obliquus capitis inf.`, `Suboccipital fascia`, `Semispinalis capitis`, `Occipital a.`, `Trapezius`, `Investing fascia`, `Splenius capitis`, `Rectus cap. post. maj.`) | `3` (`0`) | Suboccipital fascia and descending occipital artery branch remain coherent laterally across `semispinalis_cap` |
| `head_face` | `tmj_atn` | Oblique `+4 mm, +35° rot, +10° tilt` | `[-0.0670, +0.5763, +0.0124]` | `11` (`Sup. temporal a./v.`, `TMJ disc`, `TMJ capsule`, `Parotid gland`, `Facial n. (VII)`, `Temporal bone`, `Temporalis`, `Deep temporal fascia`, `Sphenoid`, `Maxillary a.`) | `11` (`1`) | Clean cortical glenoid/condyle shadow alongside oblique temporoparietal fascia and preauricular vessels |
| `neck_bp` | `isb` | **Longitudinal `90°` rotation** | `[-0.0484, +0.4633, +0.0139]` | `11` (`C5 root`, `C6 root`, `C7 root`, `Common carotid a.`, `IJV`, `Sup. cervical plexus`, `Ant./Mid. scalene`, `SCM`, `EJV`, `Cervical LN`) | **`35` (`1`)** | Lengthwise longitudinal tract view of C5–C7 roots coursing smoothly between anterior and middle scalene fasciae |
| `neck_bp` | `axb` | Distal oblique `+15 mm, +28° rot, +8° tilt` | `[-0.1803, +0.3107, +0.0145]` | `11` (`MCN`, `Median n.`, `Ulnar n.`, `Radial n.`, `Brachial a./v.`, `Basilic v.`, `MABC`, `MBC`, `Latissimus dorsi`, `Coracobrachialis`) | `11` (`0`) | Preserved terminal branch trajectories around brachial vessels distal to humeral head window |
| `thorax_abd` | `qlb` | Kidney oblique `-12 mm, +10 mm lat, +30° rot, -8° tilt` | `[-0.0996, +0.0319, -0.0693]` | `11` (`Quad. lumborum`, `L3 TP`, `Psoas major`, `Ant./Mid./Post. TLF`, `Transv. abd.`, `Int. oblique`, `Erector spinae`, `Latissimus dorsi`) | `2` (`0`) | Clean-room VH-Female-referenced procedural right `kidney` contour tracked inside retroperitoneal fat envelope |
| `thorax_abd` | `tap` | **Longitudinal `90°` rotation** | `[-0.1062, +0.0350, +0.0763]` | `6` (`Intercostal n.`, `Peritoneum`, `Ext./Int. oblique`, `Transv. abd.`, `Transversalis f.`) | `3` (`0`) | Continuous longitudinal myofascial sheets & transversalis/peritoneal acoustic reflection |
| `spine_pain` | `l_neur` | Paramedian oblique `+6 mm, +25° rot, +12° tilt` | `[-0.0158, +0.0249, -0.0841]` | `11` (`Thecal sac (CSF)`, `Spinal dura`, `Lig. flavum`, `L4`, `L3 TP`, `L5`, `Cauda equina`, `Multifidus`, `Longissimus`, `Post. TLF`, `PLL`) | `13` (`0`) | Acoustic CSF window through oblique interlaminar space with zero foramen streak blowup |
| `hip` | `fem` | Distal oblique `+25 mm, +22° rot, +6° tilt` | `[-0.0648, -0.1284, +0.0672]` | `11` (`Femoral n.`, `Femoral a./v.`, `Psoas tendon`, `Iliacus`, `Psoas major`, `Fascia iliaca`, `Fascia lata`, `Ilio-inguinal n.`, `SCIA`, `Sup. epigastric a.`) | `12` (`0`) | Femoral bifurcation vessels + overlying `fascia_iliaca`/`fascia_lata` walls stay continuous down-thigh |
| `lower_limb` | `pop` | Longitudinal `+10 mm, 90°` rotation | `[-0.0807, -0.4900, +0.0577]` | `0` *(pure muscle belly slice — see note below)* | `0` (`0`) | Shifted longitudinal slice cuts through deep posterior thigh/popliteal muscle fibres clear of major curve axes |

> **Honest Sweep Finding (`lower_limb_pop_longitudinal`):** Sliding `+10 mm` along the thigh after rotating `90°` at `pop` places the thin ultrasound plane laterally through hamstring/popliteal muscle bellies (`mean luma > 0`, fibroadipose muscle pennation cleanly rendered in tile 9 of `plate_sweeps_oblique_seams.png`), outside the central midline vascular sheath where `popliteal_a`/`v`/`tibial_n` course. Future sweep trajectories should pair `pop` `90°` longitudinal views with `-4` to `-6 mm` medial shift to track the midline popliteal bifurcation continuously.

---

## 2. Bidirectional Inter-Regional Seam Switches (`matrix_report.json`)

Every inter-regional seam was traversed forward (`regA -> regB`) and reverse (`regB -> regA`) with `±15 mm` slide excursions, confirming finite origins (`math.isfinite`), clean asset switching, and decoded geometric continuity (`validate_seams_and_calibres.py`):

| Inter-Regional Seam | Shared Structures | Max Surface Gap / Curve Gap (`validate_seams_and_calibres.py`) | Runtime Forward (`A → B`) | Runtime Reverse (`B → A`) | Landmarks Verified at Target |
| :--- | :---: | :---: | :---: | :---: | :--- |
| **`head_face <-> neck_bp`** (`submand <-> isb`) | `12` | `0.553 mm` / `0.000 mm` | `20,249 ms` (`neck_bp`, `11` lbls) | `25,375 ms` (`head_face`, `8` lbls) | `C5/C6`, `Common carotid a.`, `IJV`, `Thyroid`, `EJV` ↔ `Mandible`, `Facial a./v.`, `Platysma`, `Hyoid` |
| **`neck_bp <-> thorax_abd`** (`ssb <-> pecs`) | `39` | `0.530 mm` / `1.082 mm` | `24,757 ms` (`thorax_abd`, `11` lbls) | `24,650 ms` (`neck_bp`, `11` lbls) | `Lat. pectoral n.`, `Pectoral br. a.`, `Pec maj/min`, `4th rib`, `Pleura` ↔ `Suprascapular a./v.`, `Omohyoid`, `Scapula` |
| **`thorax_abd <-> spine_pain`** (`qlb <-> l_neur`) | `25` | `0.364 mm` / `0.000 mm` | `24,356 ms` (`spine_pain`, `11` lbls) | `21,261 ms` (`thorax_abd`, `11` lbls) | `L4`, `L3 TP`, `L5`, `Cauda equina`, `Lumbar IM septum`, `Post. TLF` ↔ `QL`, `Psoas`, `Ant/Mid/Post TLF` |
| **`spine_pain <-> hip`** (`sij <-> peng`) | `34` | `0.285 mm` / `0.000 mm` | `21,671 ms` (`hip`, `12` lbls) | `22,190 ms` (`spine_pain`, `11` lbls) | `Psoas tendon`, `Femoral n.`, `Fascia iliaca`, `Capsule`, `Labrum` ↔ `Sacrum`, `SI ligs`, `Thecal sac`, `PFCN post. root` |
| **`hip <-> lower_limb`** (`fem <-> acb`) | `26` | `1.115 mm` / `1.473 mm` *(see note)* | `22,324 ms` (`lower_limb`, `11` lbls) | `21,139 ms` (`hip`, `11` lbls) | `Vastoadductor m.`, `Saphenous n.`, `Femoral a./v.`, `GSV`, `Nerve to VM` ↔ `Femoral n./a./v.`, `Fascia iliaca/lata`, `Deep femoral vein` |

> **Known Seam Calibre Note (`hip <-> lower_limb`):** `hip:fn` carries a clinically authored broad flat-oval inguinal triangle cross-section whereas `lower_limb:femoral_n` follows the narrower Z-Anatomy proximal anterior thigh curve (`maxMinSurfGap = 1.115 mm`, `maxCurveGap = 1.473 mm`). All other cross-seam nerve/vessel pairs (`saphenous <-> saphenous_n`, `carotid`, `brachial`, `iliohypogastric`, `obturator`, `femoral_a/v`) align seamlessly within `< 1.1 mm`. Notice also that `switch_ms` (~`20–25 s` in headless Chromium) reflects SwiftShader CPU shader execution on preset load + settle frames.
