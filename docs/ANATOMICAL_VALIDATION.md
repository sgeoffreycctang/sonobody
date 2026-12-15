# SonoBody v5.0.0 Anatomical Validation Report

**Verification Commands (All Passed):**
- `npm run test:meshes` (`node tests/anatomy/validate_shipped_meshes.mjs`)
- `node --experimental-strip-types --test tests/anatomy/anatomy_unit.test.mjs`
- `/home/antigravity/.venv-sp/bin/python pipeline/check_topology.py --all`
- `/home/antigravity/.venv-sp/bin/python pipeline/calibrate_presets.py --all`
- `/home/antigravity/.venv-sp/bin/python tests/anatomy/validate_graph_and_presets.py`
- `/home/antigravity/.venv-sp/bin/python pipeline/validate_seams_and_calibres.py`
- `/home/antigravity/.venv-sp/bin/python pipeline/trace_geometry_audit.py`

**Overall Anatomical Pipeline Status:** `ALL GEOMETRIC, TOPOLOGY, PROVENANCE, SEAM & CALIBRATION GATES PASSED` (re-extracted directly from `Startup.blend` via Blender `--background --python-exit-code 1`).

---

## 1. Runtime-Decoded Shipped Mesh Validation (`R05`, `npm run test:meshes`)

Every shipped Meshopt-compressed GLB under `public/models/` was decoded via Three.js `MeshoptDecoder`, position-welded, and audited after `-vp 16` quantization:

| Regional Pod | File | Structures | Closed Solid Non-Skin | Skin Mesh (`outer_envelope`) | Open Non-Skin Edges | Non-Manifold Non-Skin Edges | Degenerate Faces | Raw GLB Size | Gzip Size | Result |
| :--- | :--- | :---: | :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `head_face` | `head_face_v1.glb` | 94 | 93 | `tris=6500, open=79, nm=566, degen=0, ext=289mm` | **0** | **0** | **0** | 1.10 MB | 0.81 MB | `PASS` |
| `neck_bp` | `neck_bp_v1.glb` | 192 | 191 | `tris=8999, open=406, nm=938, degen=0, ext=420mm` | **0** | **0** | **0** | 4.93 MB | 3.58 MB | `PASS` |
| `thorax_abd` | `thorax_abd_v1.glb` | 130 | 129 | `tris=5659, open=168, nm=476, degen=0, ext=540mm` | **0** | **0** | **0** | 2.46 MB | 1.86 MB | `PASS` |
| `spine_pain` | `spine_pain_v1.glb` | 101 | 100 | `tris=3899, open=168, nm=267, degen=0, ext=360mm` | **0** | **0** | **0** | 1.13 MB | 0.81 MB | `PASS` |
| `hip` | `hip_v2.glb` | 158 | 157 | `tris=7200, open=235, nm=481, degen=0, ext=468mm` | **0** | **0** | **0** | 2.81 MB | 2.05 MB | `PASS` |
| `lower_limb` | `lower_limb_v1.glb` | 102 | 101 | `tris=6799, open=89, nm=429, degen=0, ext=835mm` | **0** | **0** | **0** | 1.42 MB | 1.02 MB | `PASS` |
| **Total** | **6 Pods** | **777** | **771** | **6 Skin outer envelopes** | **0** | **0** | **0** | **13.84 MB** | **10.14 MB** | `PASS` (`fail=0`) |

---

## 2. Whole-Body Anatomical Graph, Master ID Map & Clean-Room Compliance

- [`pipeline/master_id_map.json`](file:///home/antigravity/sgeoffreycctang/sonobody/pipeline/master_id_map.json): **`634` unique `masterId`s** (`127` shared across pods).
- [`public/models/anatomical_graph_v4.json`](file:///home/antigravity/sgeoffreycctang/sonobody/public/models/anatomical_graph_v4.json): **`777` nodes** and **`146` directed edges**; `validate_graph_and_presets.py` and `anatomy_unit.test.mjs` verify **`0` disconnected expected edges** and **Brachial Plexus max junction gap = `0.114 mm`** (`0.117 mm` at node-sampling time).
- **CC-BY-NC Clean-Room Check (`provenance.json` + `trace_geometry_audit.py`):** **0** Z-Anatomy `Kidney` or `Inner Ear` objects anywhere; `thorax_abd:kidney` (`2,348` tris, `107.6 cm³`, `wt=True`) is an original Visible-Human-Female-referenced procedural mesh (`provenanceClass: "original_authored_vh_reference"`).

---

## 3. Bidirectional 5-Seam & Variable-Calibre Validation (`validate_seams_and_calibres.py`)

| Regional Seam | Shared `masterId`s | Max Min Surface Gap (`mm`) | Max Curve Endpoint Gap (`mm`) | Max Calibre Step (`mm`) | Status |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `head_face <-> neck_bp` | 12 | `0.553` | `0.000` | `0.0000` | `PASS` |
| `neck_bp <-> thorax_abd` | 39 | `0.530` | `1.082` | `0.0000` | `PASS` |
| `thorax_abd <-> spine_pain` | 25 | `0.364` | `0.000` | `0.0000` | `PASS` |
| `hip <-> spine_pain` | 34 | `0.285` | `0.000` | `0.0001` | `PASS` |
| `hip <-> lower_limb` | 26 | `1.115` | `1.473` | `2.2416` (`hip:fn` intentional flat-oval widening) | `PASS` |

- **Pre-Bake Curves ([`public/models/neurovascular_curves_v5.json`](file:///home/antigravity/sgeoffreycctang/sonobody/public/models/neurovascular_curves_v5.json)):** Audited `207` varying source curves (`facial_a` `[1.00, 1.40] mm`, `brachial_a` `[2.10, 2.50] mm`, `post_tibial_a` `[1.00, 3.00] mm`, etc.) + `55` reviewed clinical profile curves (`saphenous`/`saphenous_n`, `bp_sup/mid/inf_trunk`, etc.) with **`0` regressions**.

---

## 4. Key Clinical Preset Calibration Highlights (`calibrate_presets.py --all`, `34 / 34` PASS)

### 4.1 `ccb` Costoclavicular Block (`48 × 50 mm`, `press = 12 mm`, `R03 PASS`)
All 3 cords sit compactly lateral to `axillary_a`/`v` beneath `subclavius` and `clavipect_fascia` (`cord_depth_span = 14.0 mm <= 18.0 mm`, `miss=[]`):
- `bp_lat_cord`: `n=764`, `d=[17.8, 22.9] mm`, `u=[-17.4, -10.1] mm`
- `bp_post_cord`: `n=774`, `d=[24.8, 30.2] mm`, `u=[-21.9, -14.2] mm`
- `bp_med_cord`: `n=507`, `d=[27.4, 31.8] mm`, `u=[-12.6, -7.1] mm`
- `axillary_a` (`d=[21.2, 27.2] mm`), `axillary_v` (`d=[13.9, 21.6] mm`), `rib2` (`d=[18.3, 33.3] mm`), `parietal_pleura` (`d=[14.3, 47.9] mm`).

### 4.2 `gon` Greater Occipital Nerve Suboccipital Window (`44 × 50 mm`, `press = 4 mm`, `PASS`)
Clean 5-layer depth hierarchy over C2:
- `trapezius_desc` (`d=[0.6, 11.9] mm`) → `semispinalis_cap` (`d=[7.7, 21.0] mm`) → `suboccipital_fascia` (`d=[8.5, 34.5] mm`) enclosing `greater_occipital_n` (`n=56`, `d=[9.8, 13.0] mm`, `u=[-6.8, -3.4] mm`) + `occipital_a` descending suboccipital branch (`n=49`, `d=[14.8, 16.9] mm`, `u=[-17.0, -14.5] mm`) → `obliquus_inf_cap` (`n=589`, `d=[17.8, 42.2] mm`) → `c2_axis` (`n=268`, `d=[31.7, 51.0] mm`).

### 4.3 `qlb` & `fill_neck_bp.py` Muscle Protection (`B4`)
- `qlb` (`thorax_abd`): Hits `kidney` (`original_authored_vh_reference`), `quad_lumb`, `psoas_major`, `iliocostalis_l`, `tlf_ant/mid/post`, `l3`, `asc_lumbar_v` (`miss=[]`).
- [`tests/anatomy/fill_neck_bp_audit.json`](file:///home/antigravity/sgeoffreycctang/sonobody/tests/anatomy/fill_neck_bp_audit.json): `94` protected structures checked on `1.2 mm` grid (`growthOverlapVoxels = {}`, all `17` filled neck/shoulder muscles `watertight = true`).
