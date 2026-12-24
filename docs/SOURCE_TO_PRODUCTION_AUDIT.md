# SonoBody v5.3 Complete Source-to-Production Anatomical Audit

- Generated: `2026-12-24T16:11:57Z`
- Z-Anatomy `Startup.blend` total objects audited: **7,184**
- Z-Anatomy objects included in production pods: **2,891**
- Z-Anatomy objects excluded (annotations, empty helpers, NC guards): **4,293** (`132` CC-BY-NC / NC-SA guarded)
- Shipped production mesh entries across 7 regional GLBs: **2,684** (of which `319` are clean-room NLM VH reference or procedural sheets/structures)

## Production Coverage by Regional Pod

| Region Pod | Shipped Structures | Clean-Room Kidneys | Zero NC Z-Anatomy Leaks |
|---|---:|---:|:---:|
| `head_face` | 526 | n/a | PASS |
| `neck_bp` | 614 | n/a | PASS |
| `thorax_abd` | 395 | kidney, kidney_l (VH Female clean-room) | PASS |
| `spine_pain` | 211 | kidney_r, kidney_l (VH Female clean-room) | PASS |
| `hip` | 362 | n/a | PASS |
| `lower_limb` | 311 | n/a | PASS |
| `upper_limb` | 265 | n/a | PASS |

## Machine-Readable Complete Inventories

- Full 7,184-object + authored JSON audit: [`pipeline/source_to_production_audit.json`](../pipeline/source_to_production_audit.json)
- Spreadsheet CSV audit (`7,503` rows): [`pipeline/source_to_production_audit.csv`](../pipeline/source_to_production_audit.csv)

## Highlighted v5.1 Restored Cranial, Thoracic, Abdominal & Pelvic Structures

| Pod | Structure ID | Source Kind | Acoustic Model | Sonographic Visibility | Clinical Review |
|---|---|---|---|---|---|
| `head_face` | `sclera_r` | `z_anatomy` | `MODEL 14: FASCIA (Z=1.66 MRayl, att=0.88 dB/cm/MHz)` | Directly resolved soft-tissue B-mode parenchyma/interface | `unreviewed_synthetic_v5_1` |
| `head_face` | `sclera_l` | `z_anatomy` | `MODEL 14: FASCIA (Z=1.66 MRayl, att=0.88 dB/cm/MHz)` | Directly resolved soft-tissue B-mode parenchyma/interface | `unreviewed_synthetic_v5_1` |
| `head_face` | `cornea_r` | `z_anatomy` | `MODEL 14: FASCIA (Z=1.62 MRayl, att=0.22 dB/cm/MHz)` | Directly resolved soft-tissue B-mode parenchyma/interface | `unreviewed_synthetic_v5_1` |
| `head_face` | `cornea_l` | `z_anatomy` | `MODEL 14: FASCIA (Z=1.62 MRayl, att=0.22 dB/cm/MHz)` | Directly resolved soft-tissue B-mode parenchyma/interface | `unreviewed_synthetic_v5_1` |
| `head_face` | `iris_r` | `z_anatomy` | `MODEL 1: MUSCLE (Z=1.58 MRayl, att=0.42 dB/cm/MHz)` | Directly resolved soft-tissue B-mode parenchyma/interface | `unreviewed_synthetic_v5_1` |
| `head_face` | `iris_l` | `z_anatomy` | `MODEL 1: MUSCLE (Z=1.58 MRayl, att=0.42 dB/cm/MHz)` | Directly resolved soft-tissue B-mode parenchyma/interface | `unreviewed_synthetic_v5_1` |
| `head_face` | `lens_r` | `z_anatomy` | `MODEL 19: FLUID_VISCUS (Z=1.64 MRayl, att=0.35 dB/cm/MHz)` | Anechoic lumen + echogenic wall + posterior acoustic enhancement | `unreviewed_synthetic_v5_1` |
| `head_face` | `lens_l` | `z_anatomy` | `MODEL 19: FLUID_VISCUS (Z=1.64 MRayl, att=0.35 dB/cm/MHz)` | Anechoic lumen + echogenic wall + posterior acoustic enhancement | `unreviewed_synthetic_v5_1` |
| `head_face` | `eyeball_r` | `z_anatomy` | `MODEL 19: FLUID_VISCUS (Z=1.51 MRayl, att=0.04 dB/cm/MHz)` | Anechoic lumen + echogenic wall + posterior acoustic enhancement | `unreviewed_synthetic_v5_1` |
| `head_face` | `eyeball_l` | `z_anatomy` | `MODEL 19: FLUID_VISCUS (Z=1.51 MRayl, att=0.04 dB/cm/MHz)` | Anechoic lumen + echogenic wall + posterior acoustic enhancement | `unreviewed_synthetic_v5_1` |
| `head_face` | `anterior_chamber_r` | `z_anatomy` | `MODEL 19: FLUID_VISCUS (Z=1.50 MRayl, att=0.03 dB/cm/MHz)` | Anechoic lumen + echogenic wall + posterior acoustic enhancement | `unreviewed_synthetic_v5_1` |
| `head_face` | `anterior_chamber_l` | `z_anatomy` | `MODEL 19: FLUID_VISCUS (Z=1.50 MRayl, att=0.03 dB/cm/MHz)` | Anechoic lumen + echogenic wall + posterior acoustic enhancement | `unreviewed_synthetic_v5_1` |
| `head_face` | `retina_r` | `z_anatomy` | `MODEL 14: FASCIA (Z=1.64 MRayl, att=0.52 dB/cm/MHz)` | Directly resolved soft-tissue B-mode parenchyma/interface | `unreviewed_synthetic_v5_1` |
| `head_face` | `retina_l` | `z_anatomy` | `MODEL 14: FASCIA (Z=1.64 MRayl, att=0.52 dB/cm/MHz)` | Directly resolved soft-tissue B-mode parenchyma/interface | `unreviewed_synthetic_v5_1` |
| `head_face` | `gingiva` | `z_anatomy` | `MODEL 14: FASCIA (Z=1.68 MRayl, att=0.95 dB/cm/MHz)` | Directly resolved soft-tissue B-mode parenchyma/interface | `unreviewed_synthetic_v5_1` |
| `head_face` | `falx_cerebri` | `z_anatomy` | `MODEL 14: FASCIA (Z=1.92 MRayl, att=1.00 dB/cm/MHz)` | Posterior to calvarial shadow in intact B-mode; resolved via Reverse-US / Dissection / temporal window | `unreviewed_synthetic_v5_1` |
| `head_face` | `cervical_spinal_dura` | `z_anatomy` | `MODEL 14: FASCIA (Z=1.88 MRayl, att=0.96 dB/cm/MHz)` | Anisotropic specular fibrillar interface | `unreviewed_synthetic_v5_1` |
| `head_face` | `brain_white_matter_r` | `z_anatomy` | `MODEL 22: BRAIN (Z=1.60 MRayl, att=0.62 dB/cm/MHz)` | Posterior to calvarial shadow in intact B-mode; resolved via Reverse-US / Dissection / temporal window | `unreviewed_synthetic_v5_1` |
| `head_face` | `brain_white_matter_l` | `z_anatomy` | `MODEL 22: BRAIN (Z=1.60 MRayl, att=0.62 dB/cm/MHz)` | Posterior to calvarial shadow in intact B-mode; resolved via Reverse-US / Dissection / temporal window | `unreviewed_synthetic_v5_1` |
| `head_face` | `corpus_callosum` | `z_anatomy` | `MODEL 22: BRAIN (Z=1.60 MRayl, att=0.60 dB/cm/MHz)` | Posterior to calvarial shadow in intact B-mode; resolved via Reverse-US / Dissection / temporal window | `unreviewed_synthetic_v5_1` |
| `head_face` | `choroid_plexus_r` | `z_anatomy` | `MODEL 22: BRAIN (Z=1.58 MRayl, att=0.58 dB/cm/MHz)` | Posterior to calvarial shadow in intact B-mode; resolved via Reverse-US / Dissection / temporal window | `unreviewed_synthetic_v5_1` |
| `head_face` | `choroid_plexus_l` | `z_anatomy` | `MODEL 22: BRAIN (Z=1.58 MRayl, att=0.58 dB/cm/MHz)` | Posterior to calvarial shadow in intact B-mode; resolved via Reverse-US / Dissection / temporal window | `unreviewed_synthetic_v5_1` |
| `head_face` | `brain_cerebrum_r` | `z_anatomy` | `MODEL 22: BRAIN (Z=1.58 MRayl, att=0.56 dB/cm/MHz)` | Posterior to calvarial shadow in intact B-mode; resolved via Reverse-US / Dissection / temporal window | `unreviewed_synthetic_v5_1` |
| `head_face` | `brain_cerebrum_l` | `clean_room_authored` | `MODEL 22: BRAIN (Z=1.58 MRayl, att=0.56 dB/cm/MHz)` | Posterior to calvarial shadow in intact B-mode; resolved via Reverse-US / Dissection / temporal window | `unreviewed_synthetic_v5_1` |
| `head_face` | `cerebellum_r` | `z_anatomy` | `MODEL 22: BRAIN (Z=1.59 MRayl, att=0.60 dB/cm/MHz)` | Posterior to calvarial shadow in intact B-mode; resolved via Reverse-US / Dissection / temporal window | `unreviewed_synthetic_v5_1` |
| `head_face` | `cerebellum_l` | `z_anatomy` | `MODEL 22: BRAIN (Z=1.59 MRayl, att=0.60 dB/cm/MHz)` | Posterior to calvarial shadow in intact B-mode; resolved via Reverse-US / Dissection / temporal window | `unreviewed_synthetic_v5_1` |
| `head_face` | `brainstem` | `z_anatomy` | `MODEL 22: BRAIN (Z=1.58 MRayl, att=0.58 dB/cm/MHz)` | Posterior to calvarial shadow in intact B-mode; resolved via Reverse-US / Dissection / temporal window | `unreviewed_synthetic_v5_1` |
| `head_face` | `thalamus_basal_r` | `z_anatomy` | `MODEL 22: BRAIN (Z=1.59 MRayl, att=0.58 dB/cm/MHz)` | Posterior to calvarial shadow in intact B-mode; resolved via Reverse-US / Dissection / temporal window | `unreviewed_synthetic_v5_1` |
| `head_face` | `thalamus_basal_l` | `z_anatomy` | `MODEL 22: BRAIN (Z=1.59 MRayl, att=0.58 dB/cm/MHz)` | Posterior to calvarial shadow in intact B-mode; resolved via Reverse-US / Dissection / temporal window | `unreviewed_synthetic_v5_1` |
| `head_face` | `lateral_ventricles` | `z_anatomy` | `MODEL 19: FLUID_VISCUS (Z=1.49 MRayl, att=0.02 dB/cm/MHz)` | Posterior to calvarial shadow in intact B-mode; resolved via Reverse-US / Dissection / temporal window | `unreviewed_synthetic_v5_1` |
| `head_face` | `third_fourth_ventricle` | `z_anatomy` | `MODEL 19: FLUID_VISCUS (Z=1.49 MRayl, att=0.02 dB/cm/MHz)` | Posterior to calvarial shadow in intact B-mode; resolved via Reverse-US / Dissection / temporal window | `unreviewed_synthetic_v5_1` |
| `head_face` | `tentorium_cerebelli` | `z_anatomy` | `MODEL 14: FASCIA (Z=1.91 MRayl, att=0.98 dB/cm/MHz)` | Posterior to calvarial shadow in intact B-mode; resolved via Reverse-US / Dissection / temporal window | `unreviewed_synthetic_v5_1` |
| `head_face` | `hypothalamus` | `z_anatomy` | `MODEL 22: BRAIN (Z=1.58 MRayl, att=0.58 dB/cm/MHz)` | Posterior to calvarial shadow in intact B-mode; resolved via Reverse-US / Dissection / temporal window | `unreviewed_synthetic_v5_1` |
| `head_face` | `septum_pellucidum` | `z_anatomy` | `MODEL 22: BRAIN (Z=1.58 MRayl, att=0.58 dB/cm/MHz)` | Posterior to calvarial shadow in intact B-mode; resolved via Reverse-US / Dissection / temporal window | `unreviewed_synthetic_v5_1` |
| `head_face` | `midbrain_nuclei` | `z_anatomy` | `MODEL 22: BRAIN (Z=1.58 MRayl, att=0.58 dB/cm/MHz)` | Posterior to calvarial shadow in intact B-mode; resolved via Reverse-US / Dissection / temporal window | `unreviewed_synthetic_v5_1` |
| `head_face` | `cervical_spinal_cord` | `z_anatomy` | `MODEL 22: BRAIN (Z=1.60 MRayl, att=0.62 dB/cm/MHz)` | Posterior to calvarial shadow in intact B-mode; resolved via Reverse-US / Dissection / temporal window | `unreviewed_synthetic_v5_1` |
| `head_face` | `cranial_dura` | `clean_room_authored` | `MODEL 14: FASCIA (Z=1.90 MRayl, att=0.98 dB/cm/MHz)` | Posterior to calvarial shadow in intact B-mode; resolved via Reverse-US / Dissection / temporal window | `unreviewed_synthetic_v5_1` |
| `head_face` | `csf_subarachnoid` | `clean_room_authored` | `MODEL 19: FLUID_VISCUS (Z=1.49 MRayl, att=0.02 dB/cm/MHz)` | Posterior to calvarial shadow in intact B-mode; resolved via Reverse-US / Dissection / temporal window | `unreviewed_synthetic_v5_1` |
| `head_face` | `loose_areolar_scalp` | `clean_room_authored` | `MODEL 0: FAT (Z=1.43 MRayl, att=0.55 dB/cm/MHz)` | Directly resolved soft-tissue B-mode parenchyma/interface | `unreviewed_synthetic_v5_1` |
| `head_face` | `scalp_subcutis` | `clean_room_authored` | `MODEL 0: FAT (Z=1.44 MRayl, att=0.64 dB/cm/MHz)` | Directly resolved soft-tissue B-mode parenchyma/interface | `unreviewed_synthetic_v5_1` |
| `head_face` | `orbital_fat_r` | `clean_room_authored` | `MODEL 0: FAT (Z=1.44 MRayl, att=0.62 dB/cm/MHz)` | Directly resolved soft-tissue B-mode parenchyma/interface | `unreviewed_synthetic_v5_1` |
| `head_face` | `orbital_fat_l` | `clean_room_authored` | `MODEL 0: FAT (Z=1.44 MRayl, att=0.62 dB/cm/MHz)` | Directly resolved soft-tissue B-mode parenchyma/interface | `unreviewed_synthetic_v5_1` |
| `head_face` | `epicranial_aponeurosis` | `z_anatomy` | `MODEL 14: FASCIA (Z=1.88 MRayl, att=0.95 dB/cm/MHz)` | Anisotropic specular fibrillar interface | `unreviewed_synthetic_v5_1` |
| `head_face` | `pericranium` | `clean_room_authored` | `MODEL 14: FASCIA (Z=1.88 MRayl, att=0.95 dB/cm/MHz)` | Anisotropic specular fibrillar interface | `unreviewed_synthetic_v5_1` |
| `head_face` | `eye_anterior_segment_r` | `clean_room_authored` | `MODEL 19: FLUID_VISCUS (Z=1.50 MRayl, att=0.03 dB/cm/MHz)` | Anechoic lumen + echogenic wall + posterior acoustic enhancement | `unreviewed_synthetic_v5_1` |
| `head_face` | `eye_anterior_segment_l` | `clean_room_authored` | `MODEL 19: FLUID_VISCUS (Z=1.50 MRayl, att=0.03 dB/cm/MHz)` | Anechoic lumen + echogenic wall + posterior acoustic enhancement | `unreviewed_synthetic_v5_1` |
| `head_face` | `eye_posterior_segment_r` | `clean_room_authored` | `MODEL 19: FLUID_VISCUS (Z=1.51 MRayl, att=0.04 dB/cm/MHz)` | Anechoic lumen + echogenic wall + posterior acoustic enhancement | `unreviewed_synthetic_v5_1` |
| `head_face` | `eye_posterior_segment_l` | `clean_room_authored` | `MODEL 19: FLUID_VISCUS (Z=1.51 MRayl, att=0.04 dB/cm/MHz)` | Anechoic lumen + echogenic wall + posterior acoustic enhancement | `unreviewed_synthetic_v5_1` |
| `head_face` | `ciliary_body_r` | `clean_room_authored` | `MODEL 1: MUSCLE (Z=1.60 MRayl, att=0.50 dB/cm/MHz)` | Directly resolved soft-tissue B-mode parenchyma/interface | `unreviewed_synthetic_v5_1` |
| `head_face` | `ciliary_body_l` | `clean_room_authored` | `MODEL 1: MUSCLE (Z=1.60 MRayl, att=0.50 dB/cm/MHz)` | Directly resolved soft-tissue B-mode parenchyma/interface | `unreviewed_synthetic_v5_1` |
| `neck_bp` | `cervical_spinal_dura` | `z_anatomy` | `MODEL 14: FASCIA (Z=1.88 MRayl, att=0.96 dB/cm/MHz)` | Anisotropic specular fibrillar interface | `unreviewed_synthetic_v5_1` |
| `neck_bp` | `cervical_spinal_cord` | `z_anatomy` | `MODEL 22: BRAIN (Z=1.60 MRayl, att=0.62 dB/cm/MHz)` | Posterior to calvarial shadow in intact B-mode; resolved via Reverse-US / Dissection / temporal window | `unreviewed_synthetic_v5_1` |
| `neck_bp` | `parietal_pleura` | `clean_room_authored` | `MODEL 2: FIBROUS (Z=1.90 MRayl, att=1.00 dB/cm/MHz)` | Bright pleural line + lung A-line reverberation / airway ring-down | `unreviewed_synthetic_v5_1` |
| `neck_bp` | `parietal_pleura_l` | `clean_room_authored` | `MODEL 2: FIBROUS (Z=1.90 MRayl, att=1.00 dB/cm/MHz)` | Bright pleural line + lung A-line reverberation / airway ring-down | `unreviewed_synthetic_v5_1` |
| `neck_bp` | `interscalene_fat_pad` | `clean_room_authored` | `MODEL 0: FAT (Z=1.42 MRayl, att=0.62 dB/cm/MHz)` | Directly resolved soft-tissue B-mode parenchyma/interface | `unreviewed_synthetic_v5_1` |
| `neck_bp` | `axillary_fat_pad` | `clean_room_authored` | `MODEL 0: FAT (Z=1.42 MRayl, att=0.62 dB/cm/MHz)` | Directly resolved soft-tissue B-mode parenchyma/interface | `unreviewed_synthetic_v5_1` |
| `neck_bp` | `interscalene_fat_pad_l` | `clean_room_authored` | `MODEL 0: FAT (Z=1.42 MRayl, att=0.62 dB/cm/MHz)` | Directly resolved soft-tissue B-mode parenchyma/interface | `unreviewed_synthetic_v5_1` |
| `neck_bp` | `axillary_fat_pad_l` | `clean_room_authored` | `MODEL 0: FAT (Z=1.42 MRayl, att=0.62 dB/cm/MHz)` | Directly resolved soft-tissue B-mode parenchyma/interface | `unreviewed_synthetic_v5_1` |
| `thorax_abd` | `lung_l_sup` | `z_anatomy` | `MODEL 10: LUNG (Z=0.03 MRayl, att=0.70 dB/cm/MHz)` | Bright pleural line + lung A-line reverberation / airway ring-down | `unreviewed_synthetic_v5_1` |
| `thorax_abd` | `lung_l_inf` | `z_anatomy` | `MODEL 10: LUNG (Z=0.03 MRayl, att=0.70 dB/cm/MHz)` | Bright pleural line + lung A-line reverberation / airway ring-down | `unreviewed_synthetic_v5_1` |
| `thorax_abd` | `esophagus` | `z_anatomy` | `MODEL 20: BOWEL_GAS (Z=0.10 MRayl, att=1.20 dB/cm/MHz)` | Multilayer wall interface + luminal dirty gas shadow & ring-down | `unreviewed_synthetic_v5_1` |
| `thorax_abd` | `liver` | `z_anatomy` | `MODEL 15: LIVER (Z=1.66 MRayl, att=0.52 dB/cm/MHz)` | Organ-specific B-mode parenchyma (LIVER) | `unreviewed_synthetic_v5_1` |
| `thorax_abd` | `gallbladder` | `z_anatomy` | `MODEL 19: FLUID_VISCUS (Z=1.49 MRayl, att=0.03 dB/cm/MHz)` | Anechoic lumen + echogenic wall + posterior acoustic enhancement | `unreviewed_synthetic_v5_1` |
| `thorax_abd` | `bile_duct` | `z_anatomy` | `MODEL 19: FLUID_VISCUS (Z=1.50 MRayl, att=0.04 dB/cm/MHz)` | Anechoic lumen + echogenic wall + posterior acoustic enhancement | `unreviewed_synthetic_v5_1` |
| `thorax_abd` | `spleen` | `z_anatomy` | `MODEL 16: SPLEEN (Z=1.65 MRayl, att=0.48 dB/cm/MHz)` | Organ-specific B-mode parenchyma (SPLEEN) | `unreviewed_synthetic_v5_1` |
| `thorax_abd` | `stomach` | `z_anatomy` | `MODEL 20: BOWEL_GAS (Z=0.14 MRayl, att=1.15 dB/cm/MHz)` | Multilayer wall interface + luminal dirty gas shadow & ring-down | `unreviewed_synthetic_v5_1` |
| `thorax_abd` | `pancreas` | `z_anatomy` | `MODEL 18: PANCREAS (Z=1.67 MRayl, att=0.56 dB/cm/MHz)` | Organ-specific B-mode parenchyma (PANCREAS) | `unreviewed_synthetic_v5_1` |
| `thorax_abd` | `pancreatic_duct` | `z_anatomy` | `MODEL 19: FLUID_VISCUS (Z=1.50 MRayl, att=0.04 dB/cm/MHz)` | Anechoic lumen + echogenic wall + posterior acoustic enhancement | `unreviewed_synthetic_v5_1` |
| `thorax_abd` | `duodenum` | `z_anatomy` | `MODEL 20: BOWEL_GAS (Z=0.12 MRayl, att=1.18 dB/cm/MHz)` | Multilayer wall interface + luminal dirty gas shadow & ring-down | `unreviewed_synthetic_v5_1` |
| `thorax_abd` | `small_bowel` | `z_anatomy` | `MODEL 20: BOWEL_GAS (Z=0.11 MRayl, att=1.20 dB/cm/MHz)` | Multilayer wall interface + luminal dirty gas shadow & ring-down | `unreviewed_synthetic_v5_1` |
| `thorax_abd` | `cecum_appendix` | `z_anatomy` | `MODEL 20: BOWEL_GAS (Z=0.11 MRayl, att=1.22 dB/cm/MHz)` | Multilayer wall interface + luminal dirty gas shadow & ring-down | `unreviewed_synthetic_v5_1` |
| `thorax_abd` | `ascending_colon` | `z_anatomy` | `MODEL 20: BOWEL_GAS (Z=0.09 MRayl, att=1.25 dB/cm/MHz)` | Multilayer wall interface + luminal dirty gas shadow & ring-down | `unreviewed_synthetic_v5_1` |
| `thorax_abd` | `transverse_colon` | `z_anatomy` | `MODEL 20: BOWEL_GAS (Z=0.09 MRayl, att=1.25 dB/cm/MHz)` | Multilayer wall interface + luminal dirty gas shadow & ring-down | `unreviewed_synthetic_v5_1` |
| `thorax_abd` | `descending_colon` | `z_anatomy` | `MODEL 20: BOWEL_GAS (Z=0.09 MRayl, att=1.25 dB/cm/MHz)` | Multilayer wall interface + luminal dirty gas shadow & ring-down | `unreviewed_synthetic_v5_1` |
| `thorax_abd` | `sigmoid_colon` | `z_anatomy` | `MODEL 20: BOWEL_GAS (Z=0.09 MRayl, att=1.25 dB/cm/MHz)` | Multilayer wall interface + luminal dirty gas shadow & ring-down | `unreviewed_synthetic_v5_1` |
| `thorax_abd` | `greater_omentum` | `z_anatomy` | `MODEL 0: FAT (Z=1.42 MRayl, att=0.62 dB/cm/MHz)` | Directly resolved soft-tissue B-mode parenchyma/interface | `unreviewed_synthetic_v5_1` |
| `thorax_abd` | `lesser_omentum` | `z_anatomy` | `MODEL 0: FAT (Z=1.42 MRayl, att=0.62 dB/cm/MHz)` | Directly resolved soft-tissue B-mode parenchyma/interface | `unreviewed_synthetic_v5_1` |
| `thorax_abd` | `mesocolon` | `z_anatomy` | `MODEL 0: FAT (Z=1.42 MRayl, att=0.62 dB/cm/MHz)` | Directly resolved soft-tissue B-mode parenchyma/interface | `unreviewed_synthetic_v5_1` |
| `thorax_abd` | `renal_a_r` | `z_anatomy` | `MODEL 4: BLOOD (Z=1.58 MRayl, att=0.05 dB/cm/MHz)` | Anechoic lumen + echogenic wall + posterior acoustic enhancement | `unreviewed_synthetic_v5_1` |
| `thorax_abd` | `renal_a_l` | `z_anatomy` | `MODEL 4: BLOOD (Z=1.58 MRayl, att=0.05 dB/cm/MHz)` | Anechoic lumen + echogenic wall + posterior acoustic enhancement | `unreviewed_synthetic_v5_1` |
| `thorax_abd` | `renal_v_r` | `z_anatomy` | `MODEL 4: BLOOD (Z=1.55 MRayl, att=0.05 dB/cm/MHz)` | Anechoic lumen + echogenic wall + posterior acoustic enhancement | `unreviewed_synthetic_v5_1` |
| `thorax_abd` | `renal_v_l` | `z_anatomy` | `MODEL 4: BLOOD (Z=1.55 MRayl, att=0.05 dB/cm/MHz)` | Anechoic lumen + echogenic wall + posterior acoustic enhancement | `unreviewed_synthetic_v5_1` |
| `thorax_abd` | `ureter_r` | `z_anatomy` | `MODEL 19: FLUID_VISCUS (Z=1.51 MRayl, att=0.05 dB/cm/MHz)` | Anechoic lumen + echogenic wall + posterior acoustic enhancement | `unreviewed_synthetic_v5_1` |
| `thorax_abd` | `ureter_l` | `z_anatomy` | `MODEL 19: FLUID_VISCUS (Z=1.51 MRayl, att=0.05 dB/cm/MHz)` | Anechoic lumen + echogenic wall + posterior acoustic enhancement | `unreviewed_synthetic_v5_1` |
| `thorax_abd` | `accessory_pancreatic_duct` | `z_anatomy` | `MODEL 19: FLUID_VISCUS (Z=1.50 MRayl, att=0.03 dB/cm/MHz)` | Anechoic lumen + echogenic wall + posterior acoustic enhancement | `unreviewed_synthetic_v5_1` |
| `thorax_abd` | `meso_appendix` | `z_anatomy` | `MODEL 0: FAT (Z=1.42 MRayl, att=0.62 dB/cm/MHz)` | Directly resolved soft-tissue B-mode parenchyma/interface | `unreviewed_synthetic_v5_1` |
| `thorax_abd` | `myocardium` | `z_anatomy` | `MODEL 21: MYOCARDIUM (Z=1.68 MRayl, att=0.68 dB/cm/MHz)` | Organ-specific B-mode parenchyma (MYOCARDIUM) | `unreviewed_synthetic_v5_1` |
| `thorax_abd` | `papillary_muscles_rv` | `z_anatomy` | `MODEL 21: MYOCARDIUM (Z=1.68 MRayl, att=0.68 dB/cm/MHz)` | Organ-specific B-mode parenchyma (MYOCARDIUM) | `unreviewed_synthetic_v5_1` |
| `thorax_abd` | `papillary_muscles_lv` | `z_anatomy` | `MODEL 21: MYOCARDIUM (Z=1.68 MRayl, att=0.68 dB/cm/MHz)` | Organ-specific B-mode parenchyma (MYOCARDIUM) | `unreviewed_synthetic_v5_1` |
| `thorax_abd` | `renal_branch_a_r` | `z_anatomy` | `MODEL 4: BLOOD (Z=1.58 MRayl, att=0.05 dB/cm/MHz)` | Anechoic lumen + echogenic wall + posterior acoustic enhancement | `unreviewed_synthetic_v5_1` |
| `thorax_abd` | `renal_branch_a_l` | `z_anatomy` | `MODEL 4: BLOOD (Z=1.58 MRayl, att=0.05 dB/cm/MHz)` | Anechoic lumen + echogenic wall + posterior acoustic enhancement | `unreviewed_synthetic_v5_1` |
| `thorax_abd` | `taeniae_coli` | `z_anatomy` | `MODEL 20: BOWEL_GAS (Z=0.10 MRayl, att=1.20 dB/cm/MHz)` | Multilayer wall interface + luminal dirty gas shadow & ring-down | `unreviewed_synthetic_v5_1` |
| `thorax_abd` | `thoracic_spinal_cord_tracts` | `z_anatomy` | `MODEL 22: BRAIN (Z=1.58 MRayl, att=0.58 dB/cm/MHz)` | Posterior to calvarial shadow in intact B-mode; resolved via Reverse-US / Dissection / temporal window | `unreviewed_synthetic_v5_1` |
| `thorax_abd` | `parietal_pleura` | `clean_room_authored` | `MODEL 2: FIBROUS (Z=1.90 MRayl, att=1.00 dB/cm/MHz)` | Bright pleural line + lung A-line reverberation / airway ring-down | `unreviewed_synthetic_v5_1` |
| `thorax_abd` | `parietal_pleura_l` | `clean_room_authored` | `MODEL 2: FIBROUS (Z=1.90 MRayl, att=1.00 dB/cm/MHz)` | Bright pleural line + lung A-line reverberation / airway ring-down | `unreviewed_synthetic_v5_1` |
| `thorax_abd` | `kidney` | `clean_room_vh` | `MODEL 17: KIDNEY (Z=1.64 MRayl, att=0.58 dB/cm/MHz)` | Organ-specific B-mode parenchyma (KIDNEY) | `unreviewed_synthetic_v5_1` |
| `thorax_abd` | `renal_sinus_r` | `clean_room_vh` | `MODEL 12: GLAND (Z=1.50 MRayl, att=0.68 dB/cm/MHz)` | Directly resolved soft-tissue B-mode parenchyma/interface | `unreviewed_synthetic_v5_1` |
| `thorax_abd` | `renal_pelvis_r` | `clean_room_vh` | `MODEL 19: FLUID_VISCUS (Z=1.50 MRayl, att=0.04 dB/cm/MHz)` | Anechoic lumen + echogenic wall + posterior acoustic enhancement | `unreviewed_synthetic_v5_1` |
| `thorax_abd` | `kidney_l` | `clean_room_vh` | `MODEL 17: KIDNEY (Z=1.64 MRayl, att=0.58 dB/cm/MHz)` | Organ-specific B-mode parenchyma (KIDNEY) | `unreviewed_synthetic_v5_1` |
| `thorax_abd` | `renal_sinus_l` | `clean_room_vh` | `MODEL 12: GLAND (Z=1.50 MRayl, att=0.68 dB/cm/MHz)` | Directly resolved soft-tissue B-mode parenchyma/interface | `unreviewed_synthetic_v5_1` |
| `thorax_abd` | `renal_pelvis_l` | `clean_room_vh` | `MODEL 19: FLUID_VISCUS (Z=1.50 MRayl, att=0.04 dB/cm/MHz)` | Anechoic lumen + echogenic wall + posterior acoustic enhancement | `unreviewed_synthetic_v5_1` |
| `thorax_abd` | `perirenal_fascia_r` | `clean_room_vh` | `MODEL 14: FASCIA (Z=1.88 MRayl, att=0.95 dB/cm/MHz)` | Anisotropic specular fibrillar interface | `unreviewed_synthetic_v5_1` |
| `thorax_abd` | `perirenal_fascia_l` | `clean_room_vh` | `MODEL 14: FASCIA (Z=1.88 MRayl, att=0.95 dB/cm/MHz)` | Anisotropic specular fibrillar interface | `unreviewed_synthetic_v5_1` |
| `thorax_abd` | `renal_pyramids_r` | `clean_room_vh` | `MODEL 15: LIVER (Z=1.61 MRayl, att=0.58 dB/cm/MHz)` | Organ-specific B-mode parenchyma (LIVER) | `unreviewed_synthetic_v5_1` |
| `thorax_abd` | `renal_pyramids_l` | `clean_room_vh` | `MODEL 15: LIVER (Z=1.61 MRayl, att=0.58 dB/cm/MHz)` | Organ-specific B-mode parenchyma (LIVER) | `unreviewed_synthetic_v5_1` |
| `thorax_abd` | `gallbladder_lumen` | `clean_room_authored` | `MODEL 19: FLUID_VISCUS (Z=1.49 MRayl, att=0.02 dB/cm/MHz)` | Anechoic lumen + echogenic wall + posterior acoustic enhancement | `unreviewed_synthetic_v5_1` |
| `thorax_abd` | `stomach_lumen` | `clean_room_authored` | `MODEL 20: BOWEL_GAS (Z=0.12 MRayl, att=1.10 dB/cm/MHz)` | Multilayer wall interface + luminal dirty gas shadow & ring-down | `unreviewed_synthetic_v5_1` |
| `thorax_abd` | `colon_lumen` | `clean_room_authored` | `MODEL 20: BOWEL_GAS (Z=0.08 MRayl, att=1.20 dB/cm/MHz)` | Multilayer wall interface + luminal dirty gas shadow & ring-down | `unreviewed_synthetic_v5_1` |
| `spine_pain` | `renal_a_r` | `z_anatomy` | `MODEL 4: BLOOD (Z=1.58 MRayl, att=0.05 dB/cm/MHz)` | Anechoic lumen + echogenic wall + posterior acoustic enhancement | `unreviewed_synthetic_v5_1` |
| `spine_pain` | `renal_a_l` | `z_anatomy` | `MODEL 4: BLOOD (Z=1.58 MRayl, att=0.05 dB/cm/MHz)` | Anechoic lumen + echogenic wall + posterior acoustic enhancement | `unreviewed_synthetic_v5_1` |
| `spine_pain` | `renal_v_r` | `z_anatomy` | `MODEL 4: BLOOD (Z=1.55 MRayl, att=0.05 dB/cm/MHz)` | Anechoic lumen + echogenic wall + posterior acoustic enhancement | `unreviewed_synthetic_v5_1` |
| `spine_pain` | `renal_v_l` | `z_anatomy` | `MODEL 4: BLOOD (Z=1.55 MRayl, att=0.05 dB/cm/MHz)` | Anechoic lumen + echogenic wall + posterior acoustic enhancement | `unreviewed_synthetic_v5_1` |
| `spine_pain` | `ureter_r` | `z_anatomy` | `MODEL 19: FLUID_VISCUS (Z=1.51 MRayl, att=0.05 dB/cm/MHz)` | Anechoic lumen + echogenic wall + posterior acoustic enhancement | `unreviewed_synthetic_v5_1` |
| `spine_pain` | `ureter_l` | `z_anatomy` | `MODEL 19: FLUID_VISCUS (Z=1.51 MRayl, att=0.05 dB/cm/MHz)` | Anechoic lumen + echogenic wall + posterior acoustic enhancement | `unreviewed_synthetic_v5_1` |
| `spine_pain` | `ascending_colon` | `z_anatomy` | `MODEL 20: BOWEL_GAS (Z=0.09 MRayl, att=1.25 dB/cm/MHz)` | Multilayer wall interface + luminal dirty gas shadow & ring-down | `unreviewed_synthetic_v5_1` |
| `spine_pain` | `descending_colon` | `z_anatomy` | `MODEL 20: BOWEL_GAS (Z=0.09 MRayl, att=1.25 dB/cm/MHz)` | Multilayer wall interface + luminal dirty gas shadow & ring-down | `unreviewed_synthetic_v5_1` |
| `spine_pain` | `duodenum` | `z_anatomy` | `MODEL 20: BOWEL_GAS (Z=0.12 MRayl, att=1.18 dB/cm/MHz)` | Multilayer wall interface + luminal dirty gas shadow & ring-down | `unreviewed_synthetic_v5_1` |
| `spine_pain` | `urinary_bladder` | `z_anatomy` | `MODEL 19: FLUID_VISCUS (Z=1.50 MRayl, att=0.03 dB/cm/MHz)` | Anechoic lumen + echogenic wall + posterior acoustic enhancement | `unreviewed_synthetic_v5_1` |
| `spine_pain` | `kidney_r` | `clean_room_vh` | `MODEL 17: KIDNEY (Z=1.64 MRayl, att=0.58 dB/cm/MHz)` | Organ-specific B-mode parenchyma (KIDNEY) | `unreviewed_synthetic_v5_1` |
| `spine_pain` | `renal_sinus_r` | `clean_room_vh` | `MODEL 12: GLAND (Z=1.50 MRayl, att=0.68 dB/cm/MHz)` | Directly resolved soft-tissue B-mode parenchyma/interface | `unreviewed_synthetic_v5_1` |
| `spine_pain` | `renal_pelvis_r` | `clean_room_vh` | `MODEL 19: FLUID_VISCUS (Z=1.50 MRayl, att=0.04 dB/cm/MHz)` | Anechoic lumen + echogenic wall + posterior acoustic enhancement | `unreviewed_synthetic_v5_1` |
| `spine_pain` | `kidney_l` | `clean_room_vh` | `MODEL 17: KIDNEY (Z=1.64 MRayl, att=0.58 dB/cm/MHz)` | Organ-specific B-mode parenchyma (KIDNEY) | `unreviewed_synthetic_v5_1` |
| `spine_pain` | `renal_sinus_l` | `clean_room_vh` | `MODEL 12: GLAND (Z=1.50 MRayl, att=0.68 dB/cm/MHz)` | Directly resolved soft-tissue B-mode parenchyma/interface | `unreviewed_synthetic_v5_1` |
| `spine_pain` | `renal_pelvis_l` | `clean_room_vh` | `MODEL 19: FLUID_VISCUS (Z=1.50 MRayl, att=0.04 dB/cm/MHz)` | Anechoic lumen + echogenic wall + posterior acoustic enhancement | `unreviewed_synthetic_v5_1` |
| `spine_pain` | `perirenal_fascia_r` | `clean_room_vh` | `MODEL 14: FASCIA (Z=1.88 MRayl, att=0.95 dB/cm/MHz)` | Anisotropic specular fibrillar interface | `unreviewed_synthetic_v5_1` |
| `spine_pain` | `perirenal_fascia_l` | `clean_room_vh` | `MODEL 14: FASCIA (Z=1.88 MRayl, att=0.95 dB/cm/MHz)` | Anisotropic specular fibrillar interface | `unreviewed_synthetic_v5_1` |
| `spine_pain` | `renal_pyramids_r` | `clean_room_vh` | `MODEL 15: LIVER (Z=1.61 MRayl, att=0.58 dB/cm/MHz)` | Organ-specific B-mode parenchyma (LIVER) | `unreviewed_synthetic_v5_1` |
| `spine_pain` | `renal_pyramids_l` | `clean_room_vh` | `MODEL 15: LIVER (Z=1.61 MRayl, att=0.58 dB/cm/MHz)` | Organ-specific B-mode parenchyma (LIVER) | `unreviewed_synthetic_v5_1` |
| `spine_pain` | `lumbar_epidural_fat` | `clean_room_authored` | `MODEL 0: FAT (Z=1.44 MRayl, att=0.60 dB/cm/MHz)` | Directly resolved soft-tissue B-mode parenchyma/interface | `unreviewed_synthetic_v5_1` |
| `spine_pain` | `bladder_lumen` | `clean_room_authored` | `MODEL 19: FLUID_VISCUS (Z=1.49 MRayl, att=0.02 dB/cm/MHz)` | Anechoic lumen + echogenic wall + posterior acoustic enhancement | `unreviewed_synthetic_v5_1` |
| `hip` | `urinary_bladder` | `z_anatomy` | `MODEL 19: FLUID_VISCUS (Z=1.50 MRayl, att=0.03 dB/cm/MHz)` | Anechoic lumen + echogenic wall + posterior acoustic enhancement | `unreviewed_synthetic_v5_1` |
| `hip` | `prostate` | `z_anatomy` | `MODEL 12: GLAND (Z=1.65 MRayl, att=0.62 dB/cm/MHz)` | Directly resolved soft-tissue B-mode parenchyma/interface | `unreviewed_synthetic_v5_1` |
| `hip` | `urethra` | `z_anatomy` | `MODEL 19: FLUID_VISCUS (Z=1.52 MRayl, att=0.06 dB/cm/MHz)` | Anechoic lumen + echogenic wall + posterior acoustic enhancement | `unreviewed_synthetic_v5_1` |
| `hip` | `ureter_r` | `z_anatomy` | `MODEL 19: FLUID_VISCUS (Z=1.51 MRayl, att=0.05 dB/cm/MHz)` | Anechoic lumen + echogenic wall + posterior acoustic enhancement | `unreviewed_synthetic_v5_1` |
| `hip` | `ureter_l` | `z_anatomy` | `MODEL 19: FLUID_VISCUS (Z=1.51 MRayl, att=0.05 dB/cm/MHz)` | Anechoic lumen + echogenic wall + posterior acoustic enhancement | `unreviewed_synthetic_v5_1` |
| `hip` | `sigmoid_colon` | `z_anatomy` | `MODEL 20: BOWEL_GAS (Z=0.09 MRayl, att=1.25 dB/cm/MHz)` | Multilayer wall interface + luminal dirty gas shadow & ring-down | `unreviewed_synthetic_v5_1` |
| `hip` | `ejaculatory_duct_r` | `z_anatomy` | `MODEL 19: FLUID_VISCUS (Z=1.50 MRayl, att=0.03 dB/cm/MHz)` | Anechoic lumen + echogenic wall + posterior acoustic enhancement | `unreviewed_synthetic_v5_1` |
| `hip` | `ejaculatory_duct_l` | `z_anatomy` | `MODEL 19: FLUID_VISCUS (Z=1.50 MRayl, att=0.03 dB/cm/MHz)` | Anechoic lumen + echogenic wall + posterior acoustic enhancement | `unreviewed_synthetic_v5_1` |
| `hip` | `corpus_cavernosum` | `z_anatomy` | `MODEL 15: LIVER (Z=1.65 MRayl, att=0.54 dB/cm/MHz)` | Organ-specific B-mode parenchyma (LIVER) | `unreviewed_synthetic_v5_1` |
| `hip` | `corpus_spongiosum` | `z_anatomy` | `MODEL 15: LIVER (Z=1.65 MRayl, att=0.54 dB/cm/MHz)` | Organ-specific B-mode parenchyma (LIVER) | `unreviewed_synthetic_v5_1` |
| `hip` | `glans_penis` | `z_anatomy` | `MODEL 15: LIVER (Z=1.65 MRayl, att=0.54 dB/cm/MHz)` | Organ-specific B-mode parenchyma (LIVER) | `unreviewed_synthetic_v5_1` |
| `hip` | `cecum_appendix` | `z_anatomy` | `MODEL 20: BOWEL_GAS (Z=0.11 MRayl, att=1.22 dB/cm/MHz)` | Multilayer wall interface + luminal dirty gas shadow & ring-down | `unreviewed_synthetic_v5_1` |
| `hip` | `rectum` | `clean_room_authored` | `MODEL 20: BOWEL_GAS (Z=0.09 MRayl, att=1.25 dB/cm/MHz)` | Multilayer wall interface + luminal dirty gas shadow & ring-down | `unreviewed_synthetic_v5_1` |
| `lower_limb` | `hoffa_fat_pad` | `z_anatomy` | `MODEL 0: FAT (Z=1.44 MRayl, att=0.62 dB/cm/MHz)` | Directly resolved soft-tissue B-mode parenchyma/interface | `unreviewed_synthetic_v5_1` |
| `lower_limb` | `hoffa_fat_pad_l` | `z_anatomy` | `MODEL 0: FAT (Z=1.44 MRayl, att=0.62 dB/cm/MHz)` | Directly resolved soft-tissue B-mode parenchyma/interface | `unreviewed_synthetic_v5_1` |
| `lower_limb` | `kagers_fat_pad` | `clean_room_authored` | `MODEL 0: FAT (Z=1.44 MRayl, att=0.62 dB/cm/MHz)` | Directly resolved soft-tissue B-mode parenchyma/interface | `unreviewed_synthetic_v5_1` |
| `lower_limb` | `popliteal_fat_pad` | `clean_room_authored` | `MODEL 0: FAT (Z=1.43 MRayl, att=0.62 dB/cm/MHz)` | Directly resolved soft-tissue B-mode parenchyma/interface | `unreviewed_synthetic_v5_1` |
| `lower_limb` | `kagers_fat_pad_l` | `clean_room_authored` | `MODEL 0: FAT (Z=1.44 MRayl, att=0.62 dB/cm/MHz)` | Directly resolved soft-tissue B-mode parenchyma/interface | `unreviewed_synthetic_v5_1` |
| `lower_limb` | `popliteal_fat_pad_l` | `clean_room_authored` | `MODEL 0: FAT (Z=1.43 MRayl, att=0.62 dB/cm/MHz)` | Directly resolved soft-tissue B-mode parenchyma/interface | `unreviewed_synthetic_v5_1` |
