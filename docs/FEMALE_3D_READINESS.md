# SonoBody — Female 3D Sources & Pre-2027 Archive Readiness (`v6.3+`)

> **Status:** Phase 1 Complete (`2026-12-29`) — Sources archived on Google Drive, SHA-256 locked, decoded, and rigidly registered in dry-run without touching the shipped adult male `v6.2.0` baseline (`src/`, `public/models/`).

## 1. Google Drive Archive Inventory

Parent Drive Folder: **`SonoBody_3D_Sources`** (`1Bvx0AEU4Kz2RBHAfy7ebUmsaHgRIYPN2`)

### A. `SonoBody_US_Reference` (`1XhRPi8mfLFab1dZjbFzMm9vaYx4UULVf`) — `10` files (`2.99 MB` SI / `2.85 MiB`)
Backed up out-of-repo clinical reference scans (`.cache/us_reference/`; never commit or bundle):
`isb_1.png`, `isb_2.png`, `isb_3.png`, `scb_1.png`, `ijv_cca_1.png`, `peng_conv_1.png`, `peng_conv_2.png`, `peng_lin_1.png`, `ficb_lin_1.png`, and `manifest.json`.
Restore/verify command:
```bash
python3 scripts/fetch_us_references.py
```

### B. `Pre2027_ZAnatomy_Dec2026` (`1ep_ihBJP7xarwjkE2e42LSxogvB_IZs3`) — `7` files (`114.94 MB` SI / `109.61 MiB`)
Pre-2027 `CC-BY-SA 4.0 (Before 2027)` archival lock (prior to Z-Anatomy's 2027 `CC-BY-NC-SA 4.0` transition):

| File | Drive ID | Size (Bytes) | SHA-256 |
| :--- | :--- | ---: | :--- |
| `Z-Anatomy.zip` (`9a4ec0a`) | `1gBhcVFBbUUqc6F3lv9o5ybfJGtoLoI-6` | `86,734,957` | `e029688545627bd0214b269e1063143abb580aad72b2c2445d6d8a9a0d9da736` |
| `Z-Biomechanics.7z` (`9a4ec0a`) | `1bXLiWkH9JLlQjrXMpfncu7BbY3JlOXMc` | `21,644,942` | `0a74b2fa3c47db925b06241fa38c89b0811e58a78ee28ec440cd460e279cf22b` |
| `TA2.csv` (`eac6a02`) | `1onZMINqmP1VHfIs165h5ooYzSs11zjFD` | `1,510,396` | `0f9092a328b27dcd15d696d9f9a4087deb229a1aad21b75876657622de835974` |
| `Z-Anatomy_Blender-addons_main_pre2027.tar.gz` (`bfb2c38`) | `1mh16M02qm_huDmLXp1Jp4TQEUGV3cBP-` | `5,039,973` | `0462384f9e455d9fd4c8045ac8a4c44a2270d91a839f7e75bcaa7dc58c440fe3` |
| `Z_LICENSE_pre2027_snapshot.txt` | `1sOxRyYPAnqWyUcthYnoJ7jNpSbfDsXH1` | `2,767` | `f461410aaaa55bff70435154eb474eec0d39484aa84d9f8a533e7820296138e8` |
| `License_eac6a02.txt` | `1ofG8iU_WrmSt84gJMm2BMUtrwlDdqpUn` | `463` | `5f69a4cd7087f9f254eea2ba65240f21b2d99d1abf46939608f916980ef1a1fe` |
| `PRE2027_PROVENANCE_LOCK.json` | `1-ucTMmfPSC9mCwBfQnlfrBOk4wPf79xj` | metadata | Drive-authoritative lock JSON |

- Internal `Z-Anatomy/Startup.blend` inside `9a4ec0a/Z-Anatomy.zip` is **`306,838,281 B`**, SHA-256 **`9f08a17ea0115fed80b2a73ecdf0a1bc2ab2f6956f37c593ce23d513ea35afcd`** (byte-identical to shipped baseline `Startup.blend` `1VeZLtpcwWt_4TULe1Fl8He70G3QENyTP`).
- `Z_LICENSE_pre2027_snapshot.txt` locks the verbatim statement: *"All the code and content shared by ‘Z-Anatomy’ is under CC-BY-SA 4.0 (Before 2027) or CC-BY-NC-SA 4.0 license (From 2027)."*

### C. `Female_3D_Sources` (`1J3MD0QYBdRRLJ6yEI0LYZS2aAfuTCjzE`) — `8` files (`530.07 MB` SI / `505.52 MiB`)

| File | Drive ID | Size (Bytes) | SHA-256 | License |
| :--- | :--- | ---: | :--- | :--- |
| `3d-vh-f-united.glb` (HRA v1.7) | `1YF72bFQd7EnNAFNDk1YYWFrVD4_fDilN` | `212,018,848` | `2414d039747bc5895344b39bba9a8c0316a1d35a737dfebe1b3dadf8c3839a60` | `CC BY 4.0` |
| `hra_v2_2_female_41_organs_and_crosswalks.tar.gz` | `1VPCPwZGoYp6FnRzuKSL43Ggnz1vVOtGH` | `100,408,115` | `52a26e65dec581f50171ab685c5b5fc21e5b6de28b441945e1b6d419a9068c3a` | `CC BY 4.0` |
| `hra_v2_2_graph.json` | `1dDYuOf6_xCiMuPmoXMjYR8W-UJcIWKag` | `18,043` | `770c8205aa5e58a3202369a1350cc9fa292fc8d2aad8122ac1579da787712087` | `CC BY 4.0` |
| `isa_BP3D_4.0_obj_99.zip` | `15UZnR5tvJglTah3BsUkiHclaEpzmkRVZ` | `142,717,267` | `ac7d9ab0b3d75b4c75445f0f39e3782f309bbb321d2191f449773107ae504793` | `CC BY 4.0` (DBCLS, `2025-02-27`) |
| `partof_BP3D_4.0_obj_99.zip` | `1iMFtoUx8R9aQGEEQIFDUKbCwCKmwABCA` | `64,785,437` | `1fba9424c85fafa28ccebf939fd4a6b36cce216f51ae5936f790b0419cccee11` | `CC BY 4.0` (DBCLS, `2025-02-27`) |
| `bodyparts3d_lic.html` | `1E2JLijskSaznqIiA9hZm0rzk3fLdZiSt` | `14,694` | `923c86aebc1fa1d32b1b88eaca14c2c570f6b4cf7583b09c446ce27bf9edab05` | Reference License HTML |
| `female_skin_envelopes.tar.gz` | `1zhIzo741eGD__hVr-gAEai3lt8s9-aD8` | `10,106,308` | `5c452c37b4182b6782c1d913e60d6ef6f7def1a4fadc4e37207e0d01a65e6ec8` | `CC BY 4.0` |
| `FEMALE_3D_PROVENANCE_MANIFEST.json` | `18wEPD0e7hgvebSaxrWIP1n-65tA0ajib` | metadata | Drive-authoritative manifest | `0` `CC-BY-NC` |

Restore/verify command:
```bash
python3 scripts/stage_female_and_pre2027_sources.py --group all --extract
```

## 2. Fallbacks & Licensing Posture (`0` `CC-BY-NC`)

- **`0` `CC-BY-NC` hits** across all `41` HRA v2.2 female `graph.json` manifests (`CC BY 4.0`), `bodyparts3d_lic.html` (verified `CC Attribution 4.0 International`, DBCLS update `2025/02/27`), and `pipeline/female_v63_catalog.py` (`36` scaffold entries).
- Pre-2027 Z-Anatomy baseline continues strictly excluding all `132` `NC_BLOCKED_RE` objects (`Kidney*`, `Renal pelvis*`, `Inner Ear*` / ossicles / labyrinth).
- **Skin envelopes fallback:** `naver/anny` (`0.6.2`, `Apache-2.0`) was skipped to avoid installing `torch>=2.0` + `warp-lang` (`150.2 MB` wheel) + `anny` (`47.7 MB` wheel). Instead, `3` watertight envelopes (`V=191,322`, `F=382,640`, all `watertight=True`) were generated directly from HRA `3d-vh-f-skin.glb` (`CC BY 4.0`): canonical (`81.13 L`), high-BMI `+12 mm` Laplacian-smoothed normal offset (`100.94 L`), and gravid/postpartum anterior abdominal-pelvic expansion (`86.14 L`, `+75 mm` AP peak / `+18 mm` flank).
- **Missing optional cache:** `.cache/vh_female_ref` was not present in this VM, so `vh_female_reference_bundle.tar.gz` was omitted.

## 3. Decode & Rigid Kabsch Registration Dry-Run

Command: `/home/antigravity/.venv-sp/bin/python pipeline/verify_female_sources_ready.py` (**exit `0`**, `status: "ok"`, `errors: []`).

- **`3d-vh-f-united.glb`:** `890` geometries / `890` nodes (`0` non-identity node transforms), `5,481,599` vertices, `5,571,161` triangles.
- **Individual HRA v2.2 female GLBs:** `40/40` decoded OK (`0` failed), `41` `graph.json` + `41/41` `crosswalk.csv` + `14` ASCT+B female tables, `4,911,528` vertices / `4,868,021` triangles.
- **BodyParts3D OBJ archives:** `isa_BP3D_4.0_obj_99.zip` (`2,234` OBJs, `5/5` sampled OK), `partof_BP3D_4.0_obj_99.zip` (`1,258` OBJs, `5/5` sampled OK).
- **Skin envelopes:** `3/3` watertight (`vh_f_skin_canonical.glb`, `vh_f_skin_high_bmi_12mm.glb`, `vh_f_skin_gravid_scaled.glb`).
- **Coordinate frame parity:** HRA VH Female uses right-handed Y-up meters (`+X`=left, `+Y`=superior, `+Z`=anterior), identical axis polarity to SonoBody master Three.js coordinates.
- **Kabsch rigid `SO(3)` (`det(R) = 1.0`, scale `1.0`):**
  - **9-landmark thoraco-pelvic fit:** `t = [0.01181, -0.15792, 0.08116] m`, **`RMS = 21.09 mm`** (`hip_bone_r 8.08 mm`, `hip_bone_l 9.59 mm`, `sternum_manubrium 9.13 mm`, `sternum_body 7.75 mm`, `kidney_r 13.88 mm`, `sacrum 21.20 mm`, `pubic_symphysis_ant 21.83 mm`, `coccyx 29.36 mm`, `kidney_l 41.51 mm`). Diagnostic `Sim(3)` yields `scale = 1.0138`, `RMS = 20.92 mm`, confirming scale is ~1:1 and residuals are true cross-subject variance (Visible Human Female cadaver vs Z-Anatomy adult male), not unit/axis error.
  - **5-landmark pelvic-only fit:** `t = [0.00907, -0.15254, 0.08518] m`, **`RMS = 14.65 mm`** (`sacrum 3.76 mm`, `coccyx 10.28 mm`, `hip_bone_r 12.16 mm`, `hip_bone_l 12.24 mm`, `pubic_symphysis_ant 25.60 mm`, ~`8.5°` anterior gynecoid pelvic tilt).
- **Spatial plausibility (`9/9` PASS):**
  - `uterus` (`Z=0.0292 m`) posterior to `urinary_bladder` (`Z=0.0484 m`) and anterior to `sacrum_hra` (`Z=-0.0533 m`).
  - `ovary_l` (`X=0.0537 m`) lateral-left of `ovary_r` (`X=-0.0615 m`).
  - `mammary_gland_l/r` (`Z=0.1414 / 0.1433 m`) anterior to HRA `sternum_body` (`0.0859 m`), SonoBody `sternum_body` (`0.0936 m`), and combined SonoBody `pec_maj_{clav,stern,abd}` (`0.0584 / 0.0569 m`).

## 4. TCIA Workstation Step (`Healthy-Total-Body-CTs` Subject `003`)

This cloud VM receives `Errno 111 Connection refused` from the TCIA NBIA API (`services.cancerimagingarchive.net`). On a workstation outside cloud IP restrictions, run:
```bash
python3 scripts/fetch_tcia_female_ct_003.py --out-dir ./tcia_female_003
```
Verify SHA-256 checksums (`CC BY 4.0`) and optionally upload the DICOM/segmentation archive to `SonoBody_3D_Sources/Female_3D_Sources`.

## 5. Building the Future Female Pod Variant (`v6.3+`) Without Touching Male `v6.2.0`

1. Keep shipped `public/models/*` (`v6.2.0` adult male baseline) and `pipeline/catalog*.py` untouched.
2. Add a sex-keyed pod namespace (e.g. `public/models/female/` or `hip_f_v1.glb`, `thorax_abd_f_v1.glb`, `body_shell_f.glb`) driven by `pipeline/female_v63_catalog.py` (`36` entries across the 4 `ARCH-3D` primitives: `12` `VOLUMETRIC_SOLID`, `9` `ACOUSTIC_SHEET`, `8` `ANALYTIC_TUBE_FIELD`, `7` `LAYERED_ORGAN_OR_CARTILAGE`).
3. Use `T_hra_vhf_to_sonobody` (pelvic-local SO(3) fit for `hip` organs + thoracic/sternal SO(3) fit for `mammary_gland_l/r`) followed by conformal non-rigid surface wrapping onto shared pre-2027 Z-Anatomy musculoskeletal/neurovascular seams so all `7/7` inter-pod seams remain continuous.
4. Preserve `0` `CC-BY-NC`, `R01` frozen tissue table immutability (`changed_floats = 0/81920`), and `HostPlatformBridge` binary pod streaming for Native iPad App targets (`ARCH-IPAD`).
