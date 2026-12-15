# SonoBody v4.0.0 Anatomical Validation Report

**Verification Commands:**
- `npm run test:meshes` (`node tests/anatomy/validate_shipped_meshes.mjs`)
- `/home/antigravity/.venv-sp/bin/python tests/anatomy/validate_graph_and_presets.py`
- `/home/antigravity/.venv-sp/bin/python pipeline/check_topology.py --all`
- `/home/antigravity/.venv-sp/bin/python pipeline/calibrate_presets.py --all`

**Overall Anatomical Pipeline Status:** `IMPLEMENTED — CLINICAL VALIDATION PENDING` (all geometric, topology, graph, and calibration gates verified; external `Startup.blend` scratch extraction `BLOCKED BY MISSING SOURCE DATA`).

---

## 1. Runtime-Decoded Shipped Mesh Validation (`R05`)

Previous validation (`check_topology.py --all` in `v3.1.0`) omitted `hip`, skipped `skin`, and inspected pre-compression geometry, missing `39` non-skin open/non-manifold edge anomalies after quantization and `gltfpack` compression. In `v4.0.0`, every shipped compressed GLB under `public/models/` was repaired (`pipeline/mesh_repair.py`) and verified after decode:

| Regional Pod | File | Structures | Closed Solid Non-Skin | Skin Mesh (`outer_envelope`) | Open Non-Skin Edges | Non-Manifold Non-Skin Edges | Degenerate Faces | Raw GLB Size | Gzip Size | Result |
| :--- | :--- | :---: | :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `head_face` | `head_face_v1.glb` | 78 | 77 | `tris=6500, open=79, nm=566, comps=89, ext=289mm` | **0** | **0** | **0** | 0.90 MB | 0.67 MB | `PASS` |
| `neck_bp` | `neck_bp_v1.glb` | 180 | 179 | `tris=8999, open=406, nm=938, comps=137, ext=420mm` | **0** | **0** | **0** | 4.74 MB | 3.44 MB | `PASS` |
| `thorax_abd` | `thorax_abd_v1.glb` | 120 | 119 | `tris=5659, open=168, nm=476, comps=50, ext=540mm` | **0** | **0** | **0** | 2.65 MB | 2.04 MB | `PASS` |
| `spine_pain` | `spine_pain_v1.glb` | 91 | 90 | `tris=3899, open=168, nm=267, comps=32, ext=360mm` | **0** | **0** | **0** | 1.04 MB | 0.75 MB | `PASS` |
| `hip` | `hip_v2.glb` | 154 | 153 | `tris=7200, open=235, nm=481, comps=119, ext=468mm` | **0** | **0** | **0** | 2.78 MB | 2.03 MB | `PASS` |
| `lower_limb` | `lower_limb_v1.glb` | 94 | 93 | `tris=6799, open=89, nm=429, comps=40, ext=835mm` | **0** | **0** | **0** | 1.29 MB | 0.93 MB | `PASS` |
| **Total** | **6 Pods** | **717** | **711** | **6 Skin outer envelopes** | **0** | **0** | **0** | **13.39 MB** | **9.86 MB** | `PASS` (`fail=0`) |

---

## 2. Brachial Plexus & Whole-Body Anatomical Graph (`R02`)

[`public/models/anatomical_graph_v4.json`](file:///home/antigravity/sgeoffreycctang/sonobody/public/models/anatomical_graph_v4.json) registers all **`717` nodes** and **`117` directed anatomical edges** (roots → trunks → divisions → cords → terminal & collateral branches, plus neighboring cranial/autonomic/pelvic/lower-limb trunks and compartmental relations):
- `tests/anatomy/validate_graph_and_presets.py` verifies `37/37` Brachial Plexus spatial & graph junctions with **maximum surface junction separation = `0.150 mm`** (resolving the `5.96 mm` `bp_ant_div_sup→bp_lat_cord`, `5.86 mm` `bp_ant_div_mid→bp_lat_cord`, and `58.56 mm` `bp_lat_cord→mcn` disconnects flagged in `R02`).
- Intentional crop boundary exits at regional pod borders are explicitly tagged rather than bridged with synthetic cylinders.

---

## 3. Costoclavicular (`ccb`, `R03`) & Unified Preset Calibration (`R04`)

### `ccb` Central Slice Measurements (`48 × 50 mm`, `press = 12 mm`, `L12-5` Linear)
Resolving `R03` reduced cord depth spread from `~27.0 mm` (`14.3–41.3 mm`) to **`15.1 mm`**, bringing all 3 cords lateral to `axillary_a`/`v` under `subclavius` and `clavipect_fascia`, with `rib2` & `parietal_pleura` cleanly visible inside the runtime frame:

| Structure ID | Slice Hit Samples (`n`) | Depth Range (`mm`) | Lateral Bounds `u` (`mm`) | Role |
| :--- | :---: | :---: | :---: | :--- |
| `bp_lat_cord` | 812 | `[17.3, 22.8]` | `[-18.0, -10.1]` | Required target |
| `bp_post_cord` | 818 | `[25.0, 30.8]` | `[-22.7, -14.5]` | Required target |
| `bp_med_cord` | 535 | `[27.5, 32.4]` | `[-13.0, -7.0]` | Required target |
| `axillary_a` | 526 | `[20.5, 28.0]` | `[-17.4, -5.2]` | Required target |
| `axillary_v` | 180 | `[13.2, 22.2]` | `[-11.2, -1.7]` | Required target |
| `subclavius` | 1,163 | `[0.0, 15.7]` | `[+2.3, +22.9]` | Context / Window |
| `clavipect_fascia` | 330 | `[0.2, 18.2]` | `[+0.2, +21.2]` | Context / Window |
| `rib2` | 740 | `[18.3, 33.3]` | `[-7.7, +7.4]` | Context / Shadow |
| `parietal_pleura` | 8 | `[19.0, 28.0]` | `[+16.9, +21.1]` | Context / Acoustic alert |

### All 34 Presets Calibration (`R04`)
`pipeline/calibrate_presets.py --all` reads [`src/education/presets_manifest.json`](file:///home/antigravity/sgeoffreycctang/sonobody/src/education/presets_manifest.json) identically to runtime TS (`src/education/presets.ts`), passing **`34 / 34`** presets with **`miss=[]`** (`7` `neck_bp`, `4` `hip`, `6` `thorax_abd`, `4` `spine_pain`, `5` `lower_limb`, `8` `head_face`). In `verify_v4_e2e.py`, all **`68` bilateral runs** (`34` Right + `34` Left) execute without target drops or NaNs.

---

## 4. `fill_neck_bp.py` Muscle Growth & Protection Audit (`B4`)

From [`tests/anatomy/fill_neck_bp_audit.json`](file:///home/antigravity/sgeoffreycctang/sonobody/tests/anatomy/fill_neck_bp_audit.json) (`1.2 mm` grid, `83` protected neurovascular/fascial structures checked):
- **`growthOverlapVoxels`: `{}` (`0` overlaps after growth)**.
- Protected nerve-to-scalene clearances preserved cleanly (`bp_c5` vs `scalenus_ant`: `0.094→0.146 mm`; `bp_c5` vs `scalenus_med`: `0.081→0.178 mm`; `bp_c6` vs `scalenus_ant`: `0.161→0.134 mm`; `bp_c7` vs `scalenus_med`: `0.083→0.223 mm`).
- All 16 expanded/refit neck/shoulder muscles remain watertight (`watertight: true`).
