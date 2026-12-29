"""ARCH-3D v6.3 Female Pod Variant Catalog Scaffold (non-breaking, additive only).

Maps sex-specific female pelvic/perineal organs, uterine/adnexal ligaments,
mammary parenchyma/ductal structures, dimorphic female bony pelvis landmarks,
and female habitus skin envelopes across the 4 ultrasound-native ARCH-3D primitives:
  - VOLUMETRIC_SOLID
  - ACOUSTIC_SHEET
  - ANALYTIC_TUBE_FIELD
  - LAYERED_ORGAN_OR_CARTILAGE

Licensing rule: 0 CC-BY-NC assets. Sources are strictly:
  - HRA v2.2 Visible Human Female 3D Reference Organs (CC BY 4.0)
  - BodyParts3D 4.0 (CC BY 4.0, DBCLS, updated 2025-02-27)
  - Pre-2027 Z-Anatomy Startup.blend shared musculoskeletal baseline (CC BY-SA 4.0;
    excluding all 132 NC_BLOCKED_RE Kidney/Renal pelvis/Inner Ear objects)
  - Clean-room original authored / procedural fascia & habitus envelopes (CC BY 4.0)

NOTE: This module does NOT alter the shipped v6.2.0 adult male baseline catalogs
(`pipeline/catalog*.py`) or `public/models/`.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

PrimitiveKind = Literal[
    "VOLUMETRIC_SOLID",
    "ACOUSTIC_SHEET",
    "ANALYTIC_TUBE_FIELD",
    "LAYERED_ORGAN_OR_CARTILAGE",
]

PodName = Literal["hip", "thorax_abd", "body_shell"]


@dataclass(frozen=True)
class FemaleCatalogEntry:
    sid: str
    display_name: str
    pod: PodName
    primitive: PrimitiveKind
    category: str
    source_kind: str
    source_asset: str
    license: str
    ta2_id: str | None = None
    laterality: Literal["midline", "right", "left", "bilateral"] = "midline"
    acoustic_notes: str = ""
    overrides_male_sid: str | None = None
    thickness_mm: float | None = None
    wall_thickness_mm: float | None = None
    lumen_sid: str | None = None
    requires_nc_check: bool = False


# ---- 1. Female Pelvis & Perineum (hip pod variant) ----
FEMALE_PELVIS_ORGANS: tuple[FemaleCatalogEntry, ...] = (
    FemaleCatalogEntry(
        sid="uterus",
        display_name="Uterus (myometrium & perimetrium)",
        pod="hip",
        primitive="LAYERED_ORGAN_OR_CARTILAGE",
        category="viscus",
        source_kind="hra_v2_2",
        source_asset="uterus-female__v1.2/3d-vh-f-uterus.glb",
        license="CC BY 4.0",
        ta2_id="3449",
        laterality="midline",
        wall_thickness_mm=14.0,
        lumen_sid="endometrial_cavity",
        acoustic_notes="Homogeneous medium-echo myometrium; anteverted/anteflexed posterior-superior to bladder.",
    ),
    FemaleCatalogEntry(
        sid="endometrial_cavity",
        display_name="Endometrial cavity / stripe",
        pod="hip",
        primitive="LAYERED_ORGAN_OR_CARTILAGE",
        category="fluid_viscus",
        source_kind="clean_room_nested_lumen",
        source_asset="derived_from:3d-vh-f-uterus.glb",
        license="CC BY 4.0",
        ta2_id="3464",
        laterality="midline",
        acoustic_notes="Nested inner echogenic endometrial interface (cyclic 2–14 mm AP stripe).",
    ),
    FemaleCatalogEntry(
        sid="cervix",
        display_name="Uterine cervix",
        pod="hip",
        primitive="LAYERED_ORGAN_OR_CARTILAGE",
        category="viscus",
        source_kind="hra_v2_2",
        source_asset="uterus-female__v1.2/3d-vh-f-uterus.glb#cervix",
        license="CC BY 4.0",
        ta2_id="3455",
        laterality="midline",
        wall_thickness_mm=10.0,
        lumen_sid="cervical_canal",
        acoustic_notes="Fibromuscular stroma slightly more echogenic than fundus; acoustic window via full bladder.",
    ),
    FemaleCatalogEntry(
        sid="cervical_canal",
        display_name="Endocervical canal",
        pod="hip",
        primitive="LAYERED_ORGAN_OR_CARTILAGE",
        category="fluid_viscus",
        source_kind="clean_room_nested_lumen",
        source_asset="derived_from:3d-vh-f-uterus.glb#cervix",
        license="CC BY 4.0",
        ta2_id="3459",
        laterality="midline",
        acoustic_notes="Thin hyperechoic mucosal coaptation stripe or anechoic mucus slit.",
    ),
    FemaleCatalogEntry(
        sid="vagina",
        display_name="Vagina (collapsed muscular canal)",
        pod="hip",
        primitive="LAYERED_ORGAN_OR_CARTILAGE",
        category="viscus",
        source_kind="bp3d_or_clean_room",
        source_asset="derived_from:3d-vh-f-uterus.glb+isa_BP3D_4.0_obj_99.zip",
        license="CC BY 4.0",
        ta2_id="3475",
        laterality="midline",
        wall_thickness_mm=3.5,
        lumen_sid="vaginal_lumen",
        acoustic_notes="Hypoechoic muscular wall framing bright central vaginal stripe.",
    ),
    FemaleCatalogEntry(
        sid="vaginal_lumen",
        display_name="Vaginal mucosal stripe",
        pod="hip",
        primitive="LAYERED_ORGAN_OR_CARTILAGE",
        category="fluid_viscus",
        source_kind="clean_room_nested_lumen",
        source_asset="derived_from:vagina",
        license="CC BY 4.0",
        ta2_id="3475",
        laterality="midline",
        acoustic_notes="Linear echogenic coapted air/mucosa line.",
    ),
    FemaleCatalogEntry(
        sid="ovary_r",
        display_name="Ovary (R)",
        pod="hip",
        primitive="VOLUMETRIC_SOLID",
        category="viscus",
        source_kind="hra_v2_2",
        source_asset="ovary-female-right__v1.3/3d-vh-f-ovary-r.glb",
        license="CC BY 4.0",
        ta2_id="3431",
        laterality="right",
        acoustic_notes="Almond-shaped ovoid anterior/medial to internal iliac vessels; anechoic follicular micro-inclusions.",
    ),
    FemaleCatalogEntry(
        sid="ovary_l",
        display_name="Ovary (L)",
        pod="hip",
        primitive="VOLUMETRIC_SOLID",
        category="viscus",
        source_kind="hra_v2_2",
        source_asset="ovary-female-left__v1.3/3d-vh-f-ovary-l.glb",
        license="CC BY 4.0",
        ta2_id="3431",
        laterality="left",
        acoustic_notes="Almond-shaped ovoid in left ovarian fossa; asymmetric relative to rectosigmoid.",
    ),
    FemaleCatalogEntry(
        sid="fallopian_tube_r",
        display_name="Fallopian (uterine) tube (R)",
        pod="hip",
        primitive="ANALYTIC_TUBE_FIELD",
        category="viscus",
        source_kind="hra_v2_2",
        source_asset="fallopian-tube-female-right__v1.2/3d-vh-f-fallopian-tube-r.glb",
        license="CC BY 4.0",
        ta2_id="3439",
        laterality="right",
        acoustic_notes="Sub-4 mm tortuous tubular structure extending from cornu to fimbriated end.",
    ),
    FemaleCatalogEntry(
        sid="fallopian_tube_l",
        display_name="Fallopian (uterine) tube (L)",
        pod="hip",
        primitive="ANALYTIC_TUBE_FIELD",
        category="viscus",
        source_kind="hra_v2_2",
        source_asset="fallopian-tube-female-left__v1.2/3d-vh-f-fallopian-tube-l.glb",
        license="CC BY 4.0",
        ta2_id="3439",
        laterality="left",
        acoustic_notes="Sub-4 mm tortuous tubular structure extending from left uterine cornu to ovary.",
    ),
    FemaleCatalogEntry(
        sid="urinary_bladder_f",
        display_name="Urinary bladder (female, acoustic window)",
        pod="hip",
        primitive="LAYERED_ORGAN_OR_CARTILAGE",
        category="fluid_viscus",
        source_kind="hra_v2_2",
        source_asset="urinary-bladder-female__v1.2/3d-vh-f-urinary-bladder.glb",
        license="CC BY 4.0",
        ta2_id="3360",
        laterality="midline",
        overrides_male_sid="urinary_bladder",
        wall_thickness_mm=3.0,
        lumen_sid="bladder_lumen_f",
        acoustic_notes="Anterior to uterus/cervix; provides posterior acoustic enhancement for suprapubic pelvic US.",
    ),
    FemaleCatalogEntry(
        sid="perineal_body_f",
        display_name="Perineal body (central tendon)",
        pod="hip",
        primitive="VOLUMETRIC_SOLID",
        category="fascia",
        source_kind="clean_room_authored",
        source_asset="clean_room:female_perineum_scaffold",
        license="CC BY 4.0",
        ta2_id="2495",
        laterality="midline",
        acoustic_notes="Echogenic fibromuscular wedge between posterior vaginal wall and anal sphincter complex.",
    ),
    FemaleCatalogEntry(
        sid="external_anal_sphincter_f",
        display_name="External anal sphincter & pelvic floor (female)",
        pod="hip",
        primitive="VOLUMETRIC_SOLID",
        category="muscle",
        source_kind="zanatomy_pre2027_or_clean_room",
        source_asset="Z-Anatomy.zip:External anal sphincter + Levator ani (pre-2027)",
        license="CC BY-SA 4.0",
        ta2_id="2459",
        laterality="midline",
        acoustic_notes="Anisotropic hypoechoic ring surrounding echogenic mucosa; transperineal / endoanal landmark.",
    ),
)

# ---- 2. Uterine & Adnexal Ligaments / Peritoneal Sheets (ACOUSTIC_SHEET) ----
FEMALE_PELVIC_SHEETS: tuple[FemaleCatalogEntry, ...] = (
    FemaleCatalogEntry(
        sid="broad_ligament_r",
        display_name="Broad ligament of uterus (R)",
        pod="hip",
        primitive="ACOUSTIC_SHEET",
        category="fascia",
        source_kind="clean_room_draped_sheet",
        source_asset="draped:uterus_to_pelvic_sidewall_r",
        license="CC BY 4.0",
        ta2_id="3468",
        laterality="right",
        thickness_mm=0.35,
        acoustic_notes="Double peritoneal fold enclosing uterine vessels, fallopian tube, and round ligament.",
    ),
    FemaleCatalogEntry(
        sid="broad_ligament_l",
        display_name="Broad ligament of uterus (L)",
        pod="hip",
        primitive="ACOUSTIC_SHEET",
        category="fascia",
        source_kind="clean_room_draped_sheet",
        source_asset="draped:uterus_to_pelvic_sidewall_l",
        license="CC BY 4.0",
        ta2_id="3468",
        laterality="left",
        thickness_mm=0.35,
        acoustic_notes="Double peritoneal fold spanning left lateral uterus to pelvic sidewall.",
    ),
    FemaleCatalogEntry(
        sid="round_ligament_r",
        display_name="Round ligament of uterus (R)",
        pod="hip",
        primitive="ANALYTIC_TUBE_FIELD",
        category="ligament",
        source_kind="clean_room_curve",
        source_asset="curve:uterine_cornu_r_to_inguinal_canal_r",
        license="CC BY 4.0",
        ta2_id="3473",
        laterality="right",
        acoustic_notes="Fibromuscular cord traversing inguinal canal (female canal of Nuck analog).",
    ),
    FemaleCatalogEntry(
        sid="round_ligament_l",
        display_name="Round ligament of uterus (L)",
        pod="hip",
        primitive="ANALYTIC_TUBE_FIELD",
        category="ligament",
        source_kind="clean_room_curve",
        source_asset="curve:uterine_cornu_l_to_inguinal_canal_l",
        license="CC BY 4.0",
        ta2_id="3473",
        laterality="left",
        acoustic_notes="Fibromuscular cord traversing left inguinal canal.",
    ),
    FemaleCatalogEntry(
        sid="uterosacral_lig_r",
        display_name="Uterosacral ligament (R)",
        pod="hip",
        primitive="ACOUSTIC_SHEET",
        category="ligament",
        source_kind="clean_room_draped_sheet",
        source_asset="draped:cervix_to_sacrum_s2_s4_r",
        license="CC BY 4.0",
        ta2_id="3471",
        laterality="right",
        thickness_mm=0.6,
        acoustic_notes="Posterior-lateral echogenic peritoneal/fibromuscular sling bordering pouch of Douglas.",
    ),
    FemaleCatalogEntry(
        sid="uterosacral_lig_l",
        display_name="Uterosacral ligament (L)",
        pod="hip",
        primitive="ACOUSTIC_SHEET",
        category="ligament",
        source_kind="clean_room_draped_sheet",
        source_asset="draped:cervix_to_sacrum_s2_s4_l",
        license="CC BY 4.0",
        ta2_id="3471",
        laterality="left",
        thickness_mm=0.6,
        acoustic_notes="Posterior-lateral echogenic sling spanning cervix to S2–S4 anterior sacrum.",
    ),
    FemaleCatalogEntry(
        sid="pouch_of_douglas_peritoneum",
        display_name="Rectouterine pouch peritoneum (pouch of Douglas)",
        pod="hip",
        primitive="ACOUSTIC_SHEET",
        category="fascia",
        source_kind="clean_room_draped_sheet",
        source_asset="draped:posterior_uterus_to_anterior_rectum",
        license="CC BY 4.0",
        ta2_id="3602",
        laterality="midline",
        thickness_mm=0.25,
        acoustic_notes="Dependent peritoneal reflection for free pelvic fluid (eFAST / gynecologic scan).",
    ),
    FemaleCatalogEntry(
        sid="uterine_a_r",
        display_name="Uterine artery (R)",
        pod="hip",
        primitive="ANALYTIC_TUBE_FIELD",
        category="artery",
        source_kind="hra_v2_2_curve",
        source_asset="derived_from:3d-vh-f-blood-vasculature.glb+ASCT+B_blood-pelvis",
        license="CC BY 4.0",
        ta2_id="4478",
        laterality="right",
        acoustic_notes="Pulsatile paracervical branch crossing anterior to distal ureter ('water under the bridge').",
    ),
    FemaleCatalogEntry(
        sid="uterine_a_l",
        display_name="Uterine artery (L)",
        pod="hip",
        primitive="ANALYTIC_TUBE_FIELD",
        category="artery",
        source_kind="hra_v2_2_curve",
        source_asset="derived_from:3d-vh-f-blood-vasculature.glb+ASCT+B_blood-pelvis",
        license="CC BY 4.0",
        ta2_id="4478",
        laterality="left",
        acoustic_notes="Pulsatile left paracervical artery entering uterine lateral wall.",
    ),
)

# ---- 3. Mammary Glands, Ducts & Pectoralis Interface (thorax_abd pod variant) ----
FEMALE_BREAST_STRUCTURES: tuple[FemaleCatalogEntry, ...] = (
    FemaleCatalogEntry(
        sid="mammary_gland_r",
        display_name="Mammary gland parenchyma (R)",
        pod="thorax_abd",
        primitive="VOLUMETRIC_SOLID",
        category="gland",
        source_kind="hra_v2_2",
        source_asset="mammary-gland-female-right__v1.1/3d-vh-f-mammary-gland-r.glb",
        license="CC BY 4.0",
        ta2_id="3973",
        laterality="right",
        acoustic_notes="Fibroglandular echogenic zone anterior to pectoralis major/retromammary space (PECS/SAP depth shift).",
    ),
    FemaleCatalogEntry(
        sid="mammary_gland_l",
        display_name="Mammary gland parenchyma (L)",
        pod="thorax_abd",
        primitive="VOLUMETRIC_SOLID",
        category="gland",
        source_kind="hra_v2_2",
        source_asset="mammary-gland-female-left__v1.1/3d-vh-f-mammary-gland-l.glb",
        license="CC BY 4.0",
        ta2_id="3973",
        laterality="left",
        acoustic_notes="Fibroglandular echogenic zone overlying left anterior chest wall / ribs 2–6.",
    ),
    FemaleCatalogEntry(
        sid="lactiferous_ducts_r",
        display_name="Lactiferous ducts & sinuses (R)",
        pod="thorax_abd",
        primitive="ANALYTIC_TUBE_FIELD",
        category="viscus",
        source_kind="clean_room_curve",
        source_asset="curve:converging_mammary_ducts_r",
        license="CC BY 4.0",
        ta2_id="3980",
        laterality="right",
        acoustic_notes="Radiating 1–2 mm tubular hypoechoic ducts converging toward subareolar complex.",
    ),
    FemaleCatalogEntry(
        sid="lactiferous_ducts_l",
        display_name="Lactiferous ducts & sinuses (L)",
        pod="thorax_abd",
        primitive="ANALYTIC_TUBE_FIELD",
        category="viscus",
        source_kind="clean_room_curve",
        source_asset="curve:converging_mammary_ducts_l",
        license="CC BY 4.0",
        ta2_id="3980",
        laterality="left",
        acoustic_notes="Radiating 1–2 mm tubular hypoechoic ducts converging toward left nipple-areola complex.",
    ),
    FemaleCatalogEntry(
        sid="cooper_ligaments_r",
        display_name="Suspensory (Cooper) ligaments (R)",
        pod="thorax_abd",
        primitive="ACOUSTIC_SHEET",
        category="fascia",
        source_kind="clean_room_draped_sheet",
        source_asset="draped:mammary_to_dermis_r",
        license="CC BY 4.0",
        ta2_id="3976",
        laterality="right",
        thickness_mm=0.2,
        acoustic_notes="Thin echogenic fibrous septa tethering parenchyma to dermis (mild posterior edge shadowing).",
    ),
    FemaleCatalogEntry(
        sid="cooper_ligaments_l",
        display_name="Suspensory (Cooper) ligaments (L)",
        pod="thorax_abd",
        primitive="ACOUSTIC_SHEET",
        category="fascia",
        source_kind="clean_room_draped_sheet",
        source_asset="draped:mammary_to_dermis_l",
        license="CC BY 4.0",
        ta2_id="3976",
        laterality="left",
        thickness_mm=0.2,
        acoustic_notes="Thin echogenic septa connecting left glandular lobules to overlying dermis.",
    ),
    FemaleCatalogEntry(
        sid="retromammary_fascia_r",
        display_name="Retromammary space / deep pectoral fascia (R)",
        pod="thorax_abd",
        primitive="ACOUSTIC_SHEET",
        category="fascia",
        source_kind="clean_room_draped_sheet",
        source_asset="draped:posterior_mammary_to_pectoralis_maj_r",
        license="CC BY 4.0",
        ta2_id="2289",
        laterality="right",
        thickness_mm=0.25,
        acoustic_notes="Gliding echogenic plane separating breast parenchyma from pectoralis major (PECS I approach).",
    ),
    FemaleCatalogEntry(
        sid="retromammary_fascia_l",
        display_name="Retromammary space / deep pectoral fascia (L)",
        pod="thorax_abd",
        primitive="ACOUSTIC_SHEET",
        category="fascia",
        source_kind="clean_room_draped_sheet",
        source_asset="draped:posterior_mammary_to_pectoralis_maj_l",
        license="CC BY 4.0",
        ta2_id="2289",
        laterality="left",
        thickness_mm=0.25,
        acoustic_notes="Gliding echogenic plane between left breast parenchyma and pectoralis major.",
    ),
)

# ---- 4. Female Bony Pelvis Differences & Sternum (dimorphic overrides) ----
FEMALE_SKELETAL_OVERRIDES: tuple[FemaleCatalogEntry, ...] = (
    FemaleCatalogEntry(
        sid="pelvis_female_override",
        display_name="Gynecoid bony pelvis (wider subpubic angle & inlet)",
        pod="hip",
        primitive="VOLUMETRIC_SOLID",
        category="bone",
        source_kind="hra_v2_2",
        source_asset="pelvis-female__v1.3/3d-vh-f-pelvis.glb",
        license="CC BY 4.0",
        ta2_id="1352",
        laterality="midline",
        overrides_male_sid="hip_bone,hip_bone_l,sacrum,coccyx",
        acoustic_notes="Wider subpubic angle (80–90 deg vs 50–60 deg), broader iliac flare, wider ASIS-ASIS span.",
    ),
    FemaleCatalogEntry(
        sid="sternum_female_override",
        display_name="Female sternum body",
        pod="thorax_abd",
        primitive="VOLUMETRIC_SOLID",
        category="bone",
        source_kind="hra_v2_2",
        source_asset="sternum-female__v1.0/3d-vh-f-sternum.glb",
        license="CC BY 4.0",
        ta2_id="1123",
        laterality="midline",
        overrides_male_sid="sternum_body",
        acoustic_notes="Slightly shorter sternum body relative to manubrium; parasternal/PECS bony reference.",
    ),
    FemaleCatalogEntry(
        sid="manubrium_female_override",
        display_name="Female manubrium",
        pod="thorax_abd",
        primitive="VOLUMETRIC_SOLID",
        category="bone",
        source_kind="hra_v2_2",
        source_asset="manubrium-female__v1.0/3d-vh-f-manubrium.glb",
        license="CC BY 4.0",
        ta2_id="1122",
        laterality="midline",
        overrides_male_sid="sternum_manubrium",
        acoustic_notes="Anterior thoracic midline registration landmark.",
    ),
)

# ---- 5. Female Habitus Skin Envelopes (body_shell variant) ----
FEMALE_SKIN_ENVELOPES: tuple[FemaleCatalogEntry, ...] = (
    FemaleCatalogEntry(
        sid="shell_skin_female_canonical",
        display_name="Female body skin envelope (canonical VH Female)",
        pod="body_shell",
        primitive="VOLUMETRIC_SOLID",
        category="skin",
        source_kind="hra_v2_2_envelope",
        source_asset="female_skin_envelopes.tar.gz:vh_f_skin_canonical.glb",
        license="CC BY 4.0",
        laterality="midline",
        acoustic_notes="Derived from HRA 3d-vh-f-skin.glb (CC BY 4.0), watertight canonical habitus.",
    ),
    FemaleCatalogEntry(
        sid="shell_skin_female_high_bmi",
        display_name="Female body skin envelope (high-BMI +12 mm subcutis)",
        pod="body_shell",
        primitive="VOLUMETRIC_SOLID",
        category="skin",
        source_kind="hra_v2_2_envelope",
        source_asset="female_skin_envelopes.tar.gz:vh_f_skin_high_bmi_12mm.glb",
        license="CC BY 4.0",
        laterality="midline",
        acoustic_notes="+12 mm smooth normal-offset subcutaneous envelope for realistic depth/attenuation US training.",
    ),
    FemaleCatalogEntry(
        sid="shell_skin_female_gravid",
        display_name="Female body skin envelope (gravid / postpartum torso scale)",
        pod="body_shell",
        primitive="VOLUMETRIC_SOLID",
        category="skin",
        source_kind="hra_v2_2_envelope",
        source_asset="female_skin_envelopes.tar.gz:vh_f_skin_gravid_scaled.glb",
        license="CC BY 4.0",
        laterality="midline",
        acoustic_notes="Smooth anterior abdominal-pelvic expansion envelope (paired with optional placenta-full-term ref).",
    ),
)

ALL_FEMALE_ENTRIES: tuple[FemaleCatalogEntry, ...] = (
    FEMALE_PELVIS_ORGANS
    + FEMALE_PELVIC_SHEETS
    + FEMALE_BREAST_STRUCTURES
    + FEMALE_SKELETAL_OVERRIDES
    + FEMALE_SKIN_ENVELOPES
)


def summarize_catalog() -> dict[str, object]:
    by_prim: dict[str, int] = {}
    by_pod: dict[str, int] = {}
    nc_flagged = 0
    for e in ALL_FEMALE_ENTRIES:
        by_prim[e.primitive] = by_prim.get(e.primitive, 0) + 1
        by_pod[e.pod] = by_pod.get(e.pod, 0) + 1
        if "nc" in e.license.lower() or "cowley" in e.source_asset.lower() or "dundee" in e.source_asset.lower():
            nc_flagged += 1
    return {
        "schema": "arch3d-female-v6.3-scaffold",
        "totalEntries": len(ALL_FEMALE_ENTRIES),
        "byPrimitive": by_prim,
        "byPod": by_pod,
        "ncLicenseHits": nc_flagged,
        "uniqueSids": len({e.sid for e in ALL_FEMALE_ENTRIES}),
    }


if __name__ == "__main__":
    import json
    print(json.dumps(summarize_catalog(), indent=2))
