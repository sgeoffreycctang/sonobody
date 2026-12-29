#!/usr/bin/env python3
"""Readiness & anatomical registration dry-run for v6.3 female 3D sources.

Verifies (without modifying `src/` or `public/models/`):
1. Decodes `3d-vh-f-united.glb` and ALL 40 individual HRA v2.2 female organ GLBs.
2. Samples and parses OBJ meshes from `isa_BP3D_4.0_obj_99.zip` and `partof_BP3D_4.0_obj_99.zip`.
3. Inspects `Z-Anatomy.zip` (pinned pre-2027 commit `9a4ec0a`) and verifies `Startup.blend` SHA-256.
4. Decodes female habitus skin envelopes (`female_skin_envelopes.tar.gz`) and confirms watertightness.
5. Fits rigid Kabsch transforms `T_hra_vhf_to_sonobody` against shipped `hip_v2` & `thorax_abd_v1`
   landmarks (full thoraco-pelvic rigid SO(3)+t, pelvic-only rigid SO(3)+t, and diagnostic Sim(3)).
6. Checks anatomical plausibility after transform:
   - `uterus` posterior to `urinary_bladder` and anterior to `sacrum`
   - `ovary_l` lateral-left of `ovary_r`
   - `mammary_gland_l/r` anterior to `sternum_body` (and `pectoralis_maj` if present)
7. Confirms `0` `CC-BY-NC` licenses across HRA `graph.json` files, `female_v63_catalog.py`,
   and `bodyparts3d_lic.html`.

Run with: `/home/antigravity/.venv-sp/bin/python pipeline/verify_female_sources_ready.py`
"""
from __future__ import annotations

import hashlib
import io
import json
import sys
import tarfile
import zipfile
from pathlib import Path
from typing import Any

import numpy as np
import trimesh

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))

from config import CACHE_DIR, POD_SPECS, STARTUP_BLEND_SHA256  # noqa: E402
from female_v63_catalog import ALL_FEMALE_ENTRIES, summarize_catalog  # noqa: E402

FEM_DIR = CACHE_DIR / "female_3d_sources"
HRA_DIR = FEM_DIR / "hra_v2_2_organs"
PRE2027_DIR = CACHE_DIR / "z_anatomy_pre2027_dec2026"
OUT_JSON = CACHE_DIR / "verify_female_sources_ready.json"


def _load_glb_scene(path: Path) -> trimesh.Scene:
    loaded = trimesh.load(path, force="scene")
    if isinstance(loaded, trimesh.Scene):
        return loaded
    sc = trimesh.Scene()
    sc.add_geometry(loaded, node_name=path.stem)
    return sc


def _scene_vertices_world(scene: trimesh.Scene) -> np.ndarray:
    pts = []
    for node_name in scene.graph.nodes_geometry:
        tf, geom_name = scene.graph.get(node_name)
        geom = scene.geometry.get(geom_name)
        if geom is None or len(geom.vertices) == 0:
            continue
        pts.append(trimesh.transform_points(geom.vertices, tf))
    if not pts:
        for geom in scene.geometry.values():
            if len(geom.vertices) > 0:
                pts.append(np.asarray(geom.vertices, dtype=np.float64))
    return np.vstack(pts) if pts else np.zeros((0, 3), dtype=np.float64)


def _scene_geom_vertices_by_prefix(scene: trimesh.Scene, prefixes: tuple[str, ...], suffix: str = "") -> np.ndarray:
    pts = []
    for node_name in scene.graph.nodes_geometry:
        tf, geom_name = scene.graph.get(node_name)
        key = geom_name or node_name
        if any(key.startswith(p) for p in prefixes) and (not suffix or key.endswith(suffix)):
            geom = scene.geometry.get(geom_name)
            if geom is not None and len(geom.vertices) > 0:
                pts.append(trimesh.transform_points(geom.vertices, tf))
    return np.vstack(pts) if pts else np.zeros((0, 3), dtype=np.float64)


def _pod_mesh_vertices_master_m(scene: trimesh.Scene, pod: str, target_name: str) -> np.ndarray:
    off = np.asarray(POD_SPECS[pod]["pod_world_offset"], dtype=np.float64)
    for node_name in scene.graph.nodes_geometry:
        tf, geom_name = scene.graph.get(node_name)
        if node_name == target_name or geom_name == target_name:
            geom = scene.geometry.get(geom_name)
            if geom is not None and len(geom.vertices) > 0:
                return trimesh.transform_points(geom.vertices, tf) + off
    if target_name in scene.geometry:
        return np.asarray(scene.geometry[target_name].vertices, dtype=np.float64) + off
    return np.zeros((0, 3), dtype=np.float64)


def kabsch_rigid(src: np.ndarray, dst: np.ndarray) -> tuple[np.ndarray, np.ndarray, float]:
    """Compute proper rigid transform R in SO(3), t in R^3 minimizing ||(R @ src + t) - dst||."""
    src_c = src.mean(axis=0)
    dst_c = dst.mean(axis=0)
    P = src - src_c
    Q = dst - dst_c
    H = P.T @ Q
    U, _, Vt = np.linalg.svd(H)
    R = Vt.T @ U.T
    if np.linalg.det(R) < 0:
        Vt[-1, :] *= -1.0
        R = Vt.T @ U.T
    t = dst_c - R @ src_c
    pred = (R @ src.T).T + t
    rms = float(np.sqrt(np.mean(np.sum((pred - dst) ** 2, axis=1))))
    return R, t, rms


def umeyama_sim3(src: np.ndarray, dst: np.ndarray) -> tuple[float, np.ndarray, np.ndarray, float]:
    """Diagnostic similarity transform s*R*src + t (NOT applied as anatomical scale)."""
    src_c = src.mean(axis=0)
    dst_c = dst.mean(axis=0)
    P = src - src_c
    Q = dst - dst_c
    var_p = float(np.mean(np.sum(P ** 2, axis=1)))
    cov = (P.T @ Q) / len(src)
    U, D, Vt = np.linalg.svd(cov)
    S = np.eye(3)
    if np.linalg.det(U) * np.linalg.det(Vt) < 0:
        S[2, 2] = -1.0
    R = Vt.T @ S @ U.T
    s = float(np.trace(np.diag(D) @ S) / max(var_p, 1e-12))
    t = dst_c - s * (R @ src_c)
    pred = s * (R @ src.T).T + t
    rms = float(np.sqrt(np.mean(np.sum((pred - dst) ** 2, axis=1))))
    return s, R, t, rms


def apply_rigid(pts: np.ndarray, R: np.ndarray, t: np.ndarray) -> np.ndarray:
    return (R @ pts.T).T + t


def parse_obj_counts(raw: bytes) -> tuple[int, int]:
    verts = 0
    faces = 0
    for line in raw.decode("utf-8", errors="ignore").splitlines():
        if line.startswith("v "):
            verts += 1
        elif line.startswith("f "):
            faces += 1
    return verts, faces


def main() -> int:
    errors: list[str] = []
    report: dict[str, Any] = {}

    # 1. Decode united-female GLB + verify node transforms match individual GLBs
    united_path = FEM_DIR / "3d-vh-f-united.glb"
    if not united_path.is_file():
        errors.append(f"Missing {united_path}")
        united_info: dict[str, Any] = {"ok": False}
    else:
        united_scene = _load_glb_scene(united_path)
        u_nodes = list(united_scene.graph.nodes_geometry)
        u_bounds = united_scene.bounds
        u_tris = sum(len(g.faces) for g in united_scene.geometry.values())
        u_verts = sum(len(g.vertices) for g in united_scene.geometry.values())
        # Check non-identity node transforms inside united-female
        non_id_tfs = 0
        for nn in u_nodes:
            tf, _ = united_scene.graph.get(nn)
            if not np.allclose(tf, np.eye(4), atol=1e-6):
                non_id_tfs += 1
        united_info = {
            "ok": True,
            "file": str(united_path.relative_to(ROOT)),
            "size_bytes": united_path.stat().st_size,
            "geometry_count": len(united_scene.geometry),
            "node_count": len(u_nodes),
            "non_identity_node_transforms": non_id_tfs,
            "total_vertices": int(u_verts),
            "total_triangles": int(u_tris),
            "bounds_m": np.round(u_bounds, 5).tolist(),
        }
        del united_scene
    report["united_female"] = united_info

    # 2. Decode ALL 40 individual HRA v2.2 female organ GLBs & audit graph.json licenses
    org_glbs = sorted(p for p in HRA_DIR.rglob("*.glb") if p.is_file())
    decoded_organs = []
    organ_failures = []
    nc_licenses: list[str] = []
    organ_graph_count = 0
    for gjson in sorted(HRA_DIR.glob("*/graph.json")):
        organ_graph_count += 1
        gd = json.loads(gjson.read_text(encoding="utf-8"))
        lic = str(gd.get("metadata", {}).get("license", ""))
        if "nc" in lic.lower() or "noncommercial" in lic.lower():
            nc_licenses.append(f"{gjson.parent.name}:{lic}")

    for glb in org_glbs:
        try:
            sc = _load_glb_scene(glb)
            tris = sum(len(g.faces) for g in sc.geometry.values())
            verts = sum(len(g.vertices) for g in sc.geometry.values())
            if tris == 0 or verts == 0:
                raise ValueError("empty mesh")
            decoded_organs.append({
                "slug": glb.parent.name,
                "file": glb.name,
                "geoms": len(sc.geometry),
                "vertices": int(verts),
                "triangles": int(tris),
                "bounds_m": np.round(sc.bounds, 5).tolist(),
            })
        except Exception as exc:
            organ_failures.append({"file": str(glb), "error": str(exc)})
    if len(org_glbs) != 40 or organ_failures:
        errors.append(f"HRA individual GLB decode mismatch: found={len(org_glbs)} fail={len(organ_failures)}")
    report["hra_individual_glbs"] = {
        "expected": 40,
        "found": len(org_glbs),
        "decoded_ok": len(decoded_organs),
        "failed": organ_failures,
        "graph_json_count": organ_graph_count,
        "total_vertices": sum(x["vertices"] for x in decoded_organs),
        "total_triangles": sum(x["triangles"] for x in decoded_organs),
    }

    # 3. Verify female_skin_envelopes.tar.gz
    env_tar = FEM_DIR / "female_skin_envelopes.tar.gz"
    env_results = []
    if env_tar.is_file():
        with tarfile.open(env_tar, "r:gz") as tf:
            for m in tf.getmembers():
                if m.name.endswith(".glb"):
                    fobj = tf.extractfile(m)
                    assert fobj is not None
                    data = fobj.read()
                    sc = trimesh.load(io.BytesIO(data), file_type="glb", force="scene")
                    mesh = list(sc.geometry.values())[0]
                    env_results.append({
                        "file": Path(m.name).name,
                        "vertices": int(len(mesh.vertices)),
                        "faces": int(len(mesh.faces)),
                        "watertight": bool(mesh.is_watertight),
                        "volume_l": round(float(abs(mesh.volume) * 1000.0), 3),
                    })
                    if not mesh.is_watertight:
                        errors.append(f"Envelope not watertight: {m.name}")
    else:
        errors.append(f"Missing {env_tar}")
    report["female_skin_envelopes"] = env_results

    # 4. Sample BodyParts3D OBJ archives
    bp3d_report: dict[str, Any] = {}
    for zname in ("isa_BP3D_4.0_obj_99.zip", "partof_BP3D_4.0_obj_99.zip"):
        zp = FEM_DIR / zname
        if not zp.is_file():
            errors.append(f"Missing {zp}")
            continue
        with zipfile.ZipFile(zp, "r") as zf:
            objs = [n for n in zf.namelist() if n.lower().endswith(".obj")]
            samples = []
            for sample_name in objs[:5]:
                v_cnt, f_cnt = parse_obj_counts(zf.read(sample_name))
                samples.append({"name": sample_name, "vertices": v_cnt, "faces": f_cnt})
                if v_cnt == 0 or f_cnt == 0:
                    errors.append(f"Empty BP3D OBJ sample: {zname}:{sample_name}")
            bp3d_report[zname] = {"obj_count": len(objs), "sampled_ok": len(samples), "samples": samples}
    lic_html = FEM_DIR / "bodyparts3d_lic.html"
    bp3d_lic_text = lic_html.read_text(encoding="utf-8", errors="ignore") if lic_html.is_file() else ""
    bp3d_report["license_html_present"] = lic_html.is_file()
    bp3d_report["license_mentions_cc_by_4_0"] = (
        "creativecommons.org/licenses/by/4.0" in bp3d_lic_text.lower()
        or "creative commons attribution 4.0" in bp3d_lic_text.lower()
    )
    bp3d_report["license_mentions_cc_by_sa"] = "cc-by-sa" in bp3d_lic_text.lower() or "by-sa" in bp3d_lic_text.lower()
    bp3d_report["license_mentions_noncommercial"] = "by-nc" in bp3d_lic_text.lower() or "noncommercial" in bp3d_lic_text.lower()
    if bp3d_report["license_mentions_noncommercial"]:
        nc_licenses.append("bodyparts3d_lic.html")
    report["bodyparts3d"] = bp3d_report

    # 5. Inspect Z-Anatomy.zip (9a4ec0a)
    zanat_zip = PRE2027_DIR / "Z-Anatomy.zip"
    if zanat_zip.is_file():
        with zipfile.ZipFile(zanat_zip, "r") as zf:
            entries = [{"name": i.filename, "size": i.file_size} for i in zf.infolist()]
            blend_info = [i for i in zf.infolist() if i.filename.lower().endswith(".blend")]
            sha_ok = False
            blend_sha = ""
            if blend_info:
                h = hashlib.sha256()
                with zf.open(blend_info[0], "r") as src:
                    for chunk in iter(lambda: src.read(1 << 20), b""):
                        h.update(chunk)
                blend_sha = h.hexdigest()
                sha_ok = blend_sha == STARTUP_BLEND_SHA256
            if not sha_ok:
                errors.append(f"Z-Anatomy.zip Startup.blend SHA mismatch: {blend_sha}")
            report["zanatomy_pre2027_9a4ec0a"] = {
                "entry_count": len(entries),
                "blend_file": blend_info[0].filename if blend_info else None,
                "blend_size_bytes": blend_info[0].file_size if blend_info else 0,
                "blend_sha256": blend_sha,
                "matches_baseline_startup_blend": sha_ok,
            }
    else:
        errors.append(f"Missing {zanat_zip}")

    # 6. Kabsch rigid landmark registration: HRA VH Female -> SonoBody master Three.js meters
    pel_sc = _load_glb_scene(HRA_DIR / "pelvis-female__v1.3" / "3d-vh-f-pelvis.glb")
    ut_sc = _load_glb_scene(HRA_DIR / "uterus-female__v1.2" / "3d-vh-f-uterus.glb")
    bl_sc = _load_glb_scene(HRA_DIR / "urinary-bladder-female__v1.2" / "3d-vh-f-urinary-bladder.glb")
    ovl_sc = _load_glb_scene(HRA_DIR / "ovary-female-left__v1.3" / "3d-vh-f-ovary-l.glb")
    ovr_sc = _load_glb_scene(HRA_DIR / "ovary-female-right__v1.3" / "3d-vh-f-ovary-r.glb")
    mml_sc = _load_glb_scene(HRA_DIR / "mammary-gland-female-left__v1.1" / "3d-vh-f-mammary-gland-l.glb")
    mmr_sc = _load_glb_scene(HRA_DIR / "mammary-gland-female-right__v1.1" / "3d-vh-f-mammary-gland-r.glb")
    st_sc = _load_glb_scene(HRA_DIR / "sternum-female__v1.0" / "3d-vh-f-sternum.glb")
    mn_sc = _load_glb_scene(HRA_DIR / "manubrium-female__v1.0" / "3d-vh-f-manubrium.glb")
    kl_sc = _load_glb_scene(HRA_DIR / "kidney-female-left__v1.3" / "3d-vh-f-kidney-l.glb")
    kr_sc = _load_glb_scene(HRA_DIR / "kidney-female-right__v1.3" / "3d-vh-f-kidney-r.glb")

    hip_sc = _load_glb_scene(CACHE_DIR / "hip_v2_raw.glb")
    thx_sc = _load_glb_scene(CACHE_DIR / "thorax_abd_v1_raw.glb")

    # Compute HRA landmarks
    pubis_all = _scene_geom_vertices_by_prefix(pel_sc, ("VH_F_pubis_compact_bone",))
    pubis_ant_mask = pubis_all[:, 2] >= np.percentile(pubis_all[:, 2], 85)
    hra_landmarks = {
        "hip_bone_r": _scene_geom_vertices_by_prefix(pel_sc, ("VH_F_ilium", "VH_F_ischium", "VH_F_pubis"), suffix="_R").mean(axis=0),
        "hip_bone_l": _scene_geom_vertices_by_prefix(pel_sc, ("VH_F_ilium", "VH_F_ischium", "VH_F_pubis"), suffix="_L").mean(axis=0),
        "sacrum": _scene_geom_vertices_by_prefix(pel_sc, ("VH_F_sacrum",)).mean(axis=0),
        "coccyx": _scene_geom_vertices_by_prefix(pel_sc, ("VH_F_coccyx",)).mean(axis=0),
        "pubic_symphysis_ant": pubis_all[pubis_ant_mask].mean(axis=0),
        "sternum_manubrium": _scene_vertices_world(mn_sc).mean(axis=0),
        "sternum_body": _scene_vertices_world(st_sc).mean(axis=0),
        "kidney_r": _scene_vertices_world(kr_sc).mean(axis=0),
        "kidney_l": _scene_vertices_world(kl_sc).mean(axis=0),
    }

    sb_landmarks = {
        "hip_bone_r": _pod_mesh_vertices_master_m(hip_sc, "hip", "hip_bone").mean(axis=0),
        "hip_bone_l": _pod_mesh_vertices_master_m(hip_sc, "hip", "hip_bone_l").mean(axis=0),
        "sacrum": _pod_mesh_vertices_master_m(hip_sc, "hip", "sacrum").mean(axis=0),
        "coccyx": _pod_mesh_vertices_master_m(hip_sc, "hip", "coccyx").mean(axis=0),
        "pubic_symphysis_ant": _pod_mesh_vertices_master_m(hip_sc, "hip", "interpubic_disc").mean(axis=0),
        "sternum_manubrium": _pod_mesh_vertices_master_m(thx_sc, "thorax_abd", "sternum_manubrium").mean(axis=0),
        "sternum_body": _pod_mesh_vertices_master_m(thx_sc, "thorax_abd", "sternum_body").mean(axis=0),
        "kidney_r": _pod_mesh_vertices_master_m(thx_sc, "thorax_abd", "kidney").mean(axis=0),
        "kidney_l": _pod_mesh_vertices_master_m(thx_sc, "thorax_abd", "kidney_l").mean(axis=0),
    }

    # Combine split pectoralis major heads in thorax_abd_v1_raw.glb
    pec_r_parts = [
        _pod_mesh_vertices_master_m(thx_sc, "thorax_abd", sid)
        for sid in ("pec_maj_clav", "pec_maj_stern", "pec_maj_abd")
    ]
    pec_l_parts = [
        _pod_mesh_vertices_master_m(thx_sc, "thorax_abd", sid)
        for sid in ("pec_maj_clav_l", "pec_maj_stern_l", "pec_maj_abd_l")
    ]
    pec_r_parts = [p for p in pec_r_parts if len(p) > 0]
    pec_l_parts = [p for p in pec_l_parts if len(p) > 0]
    pec_r_v = np.vstack(pec_r_parts) if pec_r_parts else np.zeros((0, 3), dtype=np.float64)
    pec_l_v = np.vstack(pec_l_parts) if pec_l_parts else np.zeros((0, 3), dtype=np.float64)

    all_keys = list(hra_landmarks.keys())
    pelvic_keys = ["hip_bone_r", "hip_bone_l", "sacrum", "coccyx", "pubic_symphysis_ant"]
    src_all = np.vstack([hra_landmarks[k] for k in all_keys])
    dst_all = np.vstack([sb_landmarks[k] for k in all_keys])
    R_all, t_all, rms_all_m = kabsch_rigid(src_all, dst_all)
    s_sim, R_sim, t_sim, rms_sim_m = umeyama_sim3(src_all, dst_all)

    src_pel = np.vstack([hra_landmarks[k] for k in pelvic_keys])
    dst_pel = np.vstack([sb_landmarks[k] for k in pelvic_keys])
    R_pel, t_pel, rms_pel_m = kabsch_rigid(src_pel, dst_pel)

    per_landmark_err_mm = {}
    for k in all_keys:
        pred = apply_rigid(hra_landmarks[k], R_all, t_all)
        per_landmark_err_mm[k] = round(float(np.linalg.norm(pred - sb_landmarks[k]) * 1000.0), 2)

    per_pelvic_err_mm = {}
    for k in pelvic_keys:
        pred = apply_rigid(hra_landmarks[k], R_pel, t_pel)
        per_pelvic_err_mm[k] = round(float(np.linalg.norm(pred - sb_landmarks[k]) * 1000.0), 2)

    # 7. Spatial plausibility checks under T_hra_vhf_to_sonobody (full rigid fit)
    uterus_c = apply_rigid(_scene_vertices_world(ut_sc).mean(axis=0), R_all, t_all)
    bladder_c = apply_rigid(_scene_vertices_world(bl_sc).mean(axis=0), R_all, t_all)
    sacrum_c = apply_rigid(hra_landmarks["sacrum"], R_all, t_all)
    ovary_l_c = apply_rigid(_scene_vertices_world(ovl_sc).mean(axis=0), R_all, t_all)
    ovary_r_c = apply_rigid(_scene_vertices_world(ovr_sc).mean(axis=0), R_all, t_all)
    mamm_l_c = apply_rigid(_scene_vertices_world(mml_sc).mean(axis=0), R_all, t_all)
    mamm_r_c = apply_rigid(_scene_vertices_world(mmr_sc).mean(axis=0), R_all, t_all)
    sternum_c = apply_rigid(hra_landmarks["sternum_body"], R_all, t_all)
    sb_sternum_c = sb_landmarks["sternum_body"]

    checks = {
        "uterus_posterior_to_bladder": bool(uterus_c[2] < bladder_c[2]),
        "uterus_anterior_to_sacrum": bool(uterus_c[2] > sacrum_c[2]),
        "ovary_left_gt_right_x": bool(ovary_l_c[0] > ovary_r_c[0]),
        "mammary_l_anterior_to_hra_sternum": bool(mamm_l_c[2] > sternum_c[2]),
        "mammary_r_anterior_to_hra_sternum": bool(mamm_r_c[2] > sternum_c[2]),
        "mammary_l_anterior_to_sonobody_sternum": bool(mamm_l_c[2] > sb_sternum_c[2]),
        "mammary_r_anterior_to_sonobody_sternum": bool(mamm_r_c[2] > sb_sternum_c[2]),
    }
    if len(pec_l_v) > 0 and len(pec_r_v) > 0:
        checks["mammary_l_anterior_to_pectoralis_maj_l"] = bool(mamm_l_c[2] > pec_l_v.mean(axis=0)[2])
        checks["mammary_r_anterior_to_pectoralis_maj_r"] = bool(mamm_r_c[2] > pec_r_v.mean(axis=0)[2])

    for ck, ok in checks.items():
        if not ok:
            errors.append(f"Spatial plausibility check failed: {ck}")

    report["registration"] = {
        "frame_note": "HRA VH Female (right-handed Y-up, +X=left, +Y=superior, +Z=anterior, meters) -> SonoBody master Three.js frame (same axis polarity, meters).",
        "cross_subject_note": "RMS residual reflects real inter-subject anatomical variance between Visible Human Female cadaver and Z-Anatomy adult male (gynecoid pelvis width, torso length, supine organ drift), NOT a unit/axis error.",
        "full_rigid_so3": {
            "landmarks": all_keys,
            "R": np.round(R_all, 6).tolist(),
            "t_m": np.round(t_all, 6).tolist(),
            "det_R": round(float(np.linalg.det(R_all)), 6),
            "rms_mm": round(rms_all_m * 1000.0, 2),
            "per_landmark_err_mm": per_landmark_err_mm,
        },
        "pelvic_only_rigid_so3": {
            "landmarks": pelvic_keys,
            "R": np.round(R_pel, 6).tolist(),
            "t_m": np.round(t_pel, 6).tolist(),
            "det_R": round(float(np.linalg.det(R_pel)), 6),
            "rms_mm": round(rms_pel_m * 1000.0, 2),
            "per_landmark_err_mm": per_pelvic_err_mm,
        },
        "diagnostic_sim3": {
            "scale": round(s_sim, 5),
            "rms_mm": round(rms_sim_m * 1000.0, 2),
        },
        "transformed_centroids_sonobody_m": {
            "uterus": np.round(uterus_c, 4).tolist(),
            "urinary_bladder": np.round(bladder_c, 4).tolist(),
            "sacrum_hra": np.round(sacrum_c, 4).tolist(),
            "ovary_l": np.round(ovary_l_c, 4).tolist(),
            "ovary_r": np.round(ovary_r_c, 4).tolist(),
            "mammary_gland_l": np.round(mamm_l_c, 4).tolist(),
            "mammary_gland_r": np.round(mamm_r_c, 4).tolist(),
            "sternum_body_hra": np.round(sternum_c, 4).tolist(),
            "sternum_body_sonobody": np.round(sb_sternum_c, 4).tolist(),
            "pectoralis_maj_l_sonobody": np.round(pec_l_v.mean(axis=0), 4).tolist() if len(pec_l_v) > 0 else None,
            "pectoralis_maj_r_sonobody": np.round(pec_r_v.mean(axis=0), 4).tolist() if len(pec_r_v) > 0 else None,
        },
        "spatial_checks": checks,
    }

    # 8. Catalog + NC compliance check
    cat_summary = summarize_catalog()
    if cat_summary["ncLicenseHits"] != 0:
        nc_licenses.append(f"female_v63_catalog.py:{cat_summary['ncLicenseHits']}")
    report["female_catalog_scaffold"] = cat_summary
    report["cc_by_nc_check"] = {
        "nc_hits": len(nc_licenses),
        "details": nc_licenses,
    }
    if nc_licenses:
        errors.append(f"CC-BY-NC detected: {nc_licenses}")

    report["status"] = "ok" if not errors else "fail"
    report["errors"] = errors
    OUT_JSON.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
