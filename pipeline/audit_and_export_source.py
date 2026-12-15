#!/usr/bin/env python3
"""
Wave 0 Source Audit & Pre-Bake Curve Exporter for Z-Anatomy Startup.blend.

Run via Blender:
  blender --background --python pipeline/audit_and_export_source.py

Outputs:
  - .cache/source_audit_all_objects.json : Full inventory of all Blender objects & collections
  - .cache/source_curves_mm.json         : Pre-bake curve splines in master world mm + raw radii
  - pipeline/source_audit_full.csv       : Detailed .r keyword + matched-curve floor audit CSV
"""

import ast
import csv
import hashlib
import json
import math
import os
import re
import sys
from pathlib import Path

import bpy
from mathutils import Vector

REPO_ROOT = Path(__file__).resolve().parent.parent
PIPELINE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(PIPELINE_DIR))

import config
import catalog as cat_hip
import catalog_neck_bp as cat_neck_bp
import catalog_head_face as cat_head_face
import catalog_thorax_abd as cat_thorax_abd
import catalog_spine_pain as cat_spine_pain
import catalog_lower_limb as cat_lower_limb

KEYWORD_GROUPS = [
    ("artery", re.compile(r"\b(?:artery|arteries)\b", re.IGNORECASE)),
    ("vein", re.compile(r"\b(?:vein|veins)\b", re.IGNORECASE)),
    ("nerve", re.compile(r"\b(?:nerve|nerves)\b", re.IGNORECASE)),
    ("fascia", re.compile(r"\b(?:fascia|fasciae|aponeurosis|septum|retinaculum)\b", re.IGNORECASE)),
]

REGION_CATALOGS = [
    ("hip", cat_hip),
    ("neck_bp", cat_neck_bp),
    ("head_face", cat_head_face),
    ("thorax_abd", cat_thorax_abd),
    ("spine_pain", cat_spine_pain),
    ("lower_limb", cat_lower_limb),
]


def parse_dict_constants(py_path: Path, names=("MIN_R", "DEFAULT_MIN_R")):
    tree = ast.parse(py_path.read_text(), filename=str(py_path))
    found = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            t = node.targets[0]
            if isinstance(t, ast.Name) and t.id in names:
                found[t.id] = ast.literal_eval(node.value)
    return found


def load_region_floor_tables():
    hip_c = parse_dict_constants(PIPELINE_DIR / "extract_z.py")
    nbp_c = parse_dict_constants(PIPELINE_DIR / "extract_neck_bp.py")
    tables = {
        "hip": (hip_c.get("MIN_R", {}), hip_c.get("DEFAULT_MIN_R", {})),
        "neck_bp": (nbp_c.get("MIN_R", {}), nbp_c.get("DEFAULT_MIN_R", {})),
    }
    for pod, mod in REGION_CATALOGS:
        if pod in tables:
            continue
        tables[pod] = (
            dict(getattr(mod, "MIN_R", {})),
            dict(getattr(mod, "DEFAULT_MIN_R", {"nerve": 0.0014, "artery": 0.0012, "vein": 0.0012})),
        )
    return tables


def verify_startup_blend(blend_path: str) -> tuple[int, str]:
    p = Path(blend_path)
    if not p.is_file():
        raise FileNotFoundError(f"Startup.blend not found: {blend_path}")
    size = p.stat().st_size
    h = hashlib.sha256()
    with open(p, "rb") as fp:
        for chunk in iter(lambda: fp.read(1024 * 1024), b""):
            h.update(chunk)
    sha = h.hexdigest()
    expected_size = getattr(config, "STARTUP_BLEND_SIZE", 306838281)
    expected_sha = getattr(config, "STARTUP_BLEND_SHA256", "9f08a17ea0115fed80b2a73ecdf0a1bc2ab2f6956f37c593ce23d513ea35afcd")
    if size != expected_size:
        raise RuntimeError(f"Startup.blend size mismatch: got {size}, expected {expected_size}")
    if sha != expected_sha:
        raise RuntimeError(f"Startup.blend SHA-256 mismatch: got {sha}, expected {expected_sha}")
    return size, sha


def is_nonempty_mesh_or_curve(obj) -> bool:
    if obj.type == "MESH":
        return obj.data is not None and len(obj.data.vertices) > 0 and len(obj.data.polygons) > 0
    if obj.type == "CURVE":
        if obj.data is None or len(obj.data.splines) == 0:
            return False
        for sp in obj.data.splines:
            if len(sp.bezier_points) > 0 or len(sp.points) > 0:
                return True
        return False
    return False


def classify_side(name: str) -> str:
    if name.endswith(".r"):
        return "r"
    if name.endswith(".l"):
        return "l"
    if name.endswith(".i"):
        return "i"
    if re.search(r"(\.r\.|_r$)", name):
        return "r_other"
    if re.search(r"(\.l\.|_l$)", name):
        return "l_other"
    return "mid"


def classify_keyword_group(name: str) -> str:
    # Strip trailing .r/.l/.i so regex \b sees end of word cleanly (though '.' is already non-word)
    for grp, pat in KEYWORD_GROUPS:
        if pat.search(name):
            return grp
    return ""


def world_bbox_mm(obj) -> tuple[list[float], list[float]] | tuple[None, None]:
    if not hasattr(obj, "bound_box") or obj.bound_box is None:
        return None, None
    pts = [obj.matrix_world @ Vector(c) * 1000.0 for c in obj.bound_box]
    if not pts:
        return None, None
    mins = [round(min(p[i] for p in pts), 3) for i in range(3)]
    maxs = [round(max(p[i] for p in pts), 3) for i in range(3)]
    return mins, maxs


def extract_curve_splines_mm(obj) -> tuple[list[dict], list[float]]:
    """
    Extract pre-bake spline control points in master world mm and nominal raw radii in mm.
    Matches Blender's curve nominal radius definition: point.radius * bevel_depth * 1000.0
    """
    bevel_depth_m = float(obj.data.bevel_depth)
    splines_out = []
    all_raw_radii_mm = []
    mw = obj.matrix_world
    for sp_idx, sp in enumerate(obj.data.splines):
        pts_out = []
        if sp.type == "BEZIER":
            for bp in sp.bezier_points:
                wco = mw @ bp.co
                hl = mw @ bp.handle_left
                hr = mw @ bp.handle_right
                r_raw_mm = float(bp.radius) * bevel_depth_m * 1000.0
                all_raw_radii_mm.append(r_raw_mm)
                pts_out.append({
                    "co_mm": [round(float(wco.x) * 1000.0, 4), round(float(wco.y) * 1000.0, 4), round(float(wco.z) * 1000.0, 4)],
                    "handle_left_mm": [round(float(hl.x) * 1000.0, 4), round(float(hl.y) * 1000.0, 4), round(float(hl.z) * 1000.0, 4)],
                    "handle_right_mm": [round(float(hr.x) * 1000.0, 4), round(float(hr.y) * 1000.0, 4), round(float(hr.z) * 1000.0, 4)],
                    "radius_factor": round(float(bp.radius), 6),
                    "raw_r_mm": round(r_raw_mm, 6),
                    "tilt_rad": round(float(bp.tilt), 6),
                })
        else:
            for pt in sp.points:
                wco = mw @ Vector((pt.co.x, pt.co.y, pt.co.z))
                r_raw_mm = float(pt.radius) * bevel_depth_m * 1000.0
                all_raw_radii_mm.append(r_raw_mm)
                pts_out.append({
                    "co_mm": [round(float(wco.x) * 1000.0, 4), round(float(wco.y) * 1000.0, 4), round(float(wco.z) * 1000.0, 4)],
                    "weight": round(float(pt.co.w), 6),
                    "radius_factor": round(float(pt.radius), 6),
                    "raw_r_mm": round(r_raw_mm, 6),
                    "tilt_rad": round(float(pt.tilt), 6),
                })
        splines_out.append({
            "spline_index": sp_idx,
            "type": sp.type,
            "use_cyclic_u": bool(sp.use_cyclic_u),
            "resolution_u": int(sp.resolution_u),
            "points": pts_out,
        })
    return splines_out, all_raw_radii_mm


def main():
    blend_path = str(config.resolve_blend_path())
    size, sha = verify_startup_blend(blend_path)
    print(f"Verified Startup.blend: {blend_path} ({size} bytes, sha256={sha})")

    bpy.ops.wm.open_mainfile(filepath=blend_path)
    print(f"Loaded Startup.blend: objects={len(bpy.data.objects)}, collections={len(bpy.data.collections)}")

    # Map object name -> list of collection names
    obj_collections: dict[str, list[str]] = {}
    for col in bpy.data.collections:
        for o in col.objects:
            obj_collections.setdefault(o.name, []).append(col.name)

    # Map source Blender name -> list of catalog matches across all 6 pods
    floor_tables = load_region_floor_tables()
    catalog_by_src: dict[str, list[dict]] = {}
    for pod, mod in REGION_CATALOGS:
        min_r_map, def_min_r_map = floor_tables[pod]
        for row in mod.S:
            src, sid, label, cat = row[0], row[1], row[2], row[3]
            sub = row[4] if len(row) > 4 else 0
            min_r_m = min_r_map.get(sid, def_min_r_map.get(cat))
            catalog_by_src.setdefault(src, []).append({
                "pod": pod,
                "id": sid,
                "label": label,
                "category": cat,
                "subdiv": int(sub),
                "min_r_m": float(min_r_m) if min_r_m is not None else None,
            })

    all_objects_out = []
    source_curves_mm = {}
    csv_rows = []

    kw_stats = {grp: {"total": 0, "unmatched": 0} for grp, _ in KEYWORD_GROUPS}
    curve_floor_stats = {
        "total_matched_curve_entries": 0,
        "varying_source_radii": 0,
        "flattened_to_uniform": 0,
    }
    curve_floor_stats_all = {
        "total_matched_curve_entries": 0,
        "varying_source_radii": 0,
        "flattened_to_uniform": 0,
    }

    TOL_MM = 1e-5

    for obj in sorted(bpy.data.objects, key=lambda o: o.name):
        nonempty = is_nonempty_mesh_or_curve(obj)
        side = classify_side(obj.name)
        kw_group = classify_keyword_group(obj.name)
        cols = sorted(obj_collections.get(obj.name, []))
        cat_matches = catalog_by_src.get(obj.name, [])
        direct_matched = len(cat_matches) > 0
        bmin, bmax = world_bbox_mm(obj) if nonempty else (None, None)

        rec = {
            "name": obj.name,
            "type": obj.type,
            "nonempty": nonempty,
            "side": side,
            "keyword_group": kw_group,
            "collections": cols,
            "catalog_matches": [{"pod": m["pod"], "id": m["id"], "category": m["category"]} for m in cat_matches],
            "bbox_min_mm": bmin,
            "bbox_max_mm": bmax,
        }

        raw_radii_mm = []
        if nonempty and obj.type == "CURVE":
            bevel_depth_m = float(obj.data.bevel_depth)
            splines_out, raw_radii_mm = extract_curve_splines_mm(obj)
            rec["bevel_depth_mm"] = round(bevel_depth_m * 1000.0, 6)
            rec["spline_count"] = len(splines_out)
            rec["point_count"] = len(raw_radii_mm)
            if raw_radii_mm:
                rec["raw_r_min_mm"] = round(min(raw_radii_mm), 6)
                rec["raw_r_max_mm"] = round(max(raw_radii_mm), 6)
            source_curves_mm[obj.name] = {
                "name": obj.name,
                "side": side,
                "keyword_group": kw_group,
                "bevel_depth_m": bevel_depth_m,
                "bevel_depth_mm": round(bevel_depth_m * 1000.0, 6),
                "bevel_resolution": int(obj.data.bevel_resolution),
                "resolution_u": int(obj.data.resolution_u),
                "collections": cols,
                "catalog_matches": cat_matches,
                "bbox_min_mm": bmin,
                "bbox_max_mm": bmax,
                "raw_r_min_mm": round(min(raw_radii_mm), 6) if raw_radii_mm else 0.0,
                "raw_r_max_mm": round(max(raw_radii_mm), 6) if raw_radii_mm else 0.0,
                "splines": splines_out,
            }
        elif nonempty and obj.type == "MESH":
            rec["verts"] = len(obj.data.vertices)
            rec["tris"] = len(obj.data.polygons)

        all_objects_out.append(rec)

        # Track exact .r keyword audit
        is_r_kw = nonempty and side == "r" and bool(kw_group)
        if is_r_kw:
            kw_stats[kw_group]["total"] += 1
            if not direct_matched:
                kw_stats[kw_group]["unmatched"] += 1

        # Track matched curve floor audit (all sides/objects matching catalog with CURVE & bevel_depth > 0)
        per_region_floor_notes = []
        if nonempty and obj.type == "CURVE" and float(obj.data.bevel_depth) > 0.0 and cat_matches:
            raw_span = (max(raw_radii_mm) - min(raw_radii_mm)) if raw_radii_mm else 0.0
            varying_raw = raw_span > TOL_MM
            for m in cat_matches:
                min_r_m = m["min_r_m"]
                if min_r_m is None:
                    continue
                floor_mm = min_r_m * 1000.0
                eff_radii = [max(r, floor_mm) for r in raw_radii_mm]
                raised_count = sum(1 for r in raw_radii_mm if r < floor_mm - TOL_MM)
                eff_span = (max(eff_radii) - min(eff_radii)) if eff_radii else 0.0
                flattened = varying_raw and (eff_span <= TOL_MM)
                curve_floor_stats_all["total_matched_curve_entries"] += 1
                if varying_raw:
                    curve_floor_stats_all["varying_source_radii"] += 1
                if flattened:
                    curve_floor_stats_all["flattened_to_uniform"] += 1
                if is_r_kw:
                    curve_floor_stats["total_matched_curve_entries"] += 1
                    if varying_raw:
                        curve_floor_stats["varying_source_radii"] += 1
                    if flattened:
                        curve_floor_stats["flattened_to_uniform"] += 1
                per_region_floor_notes.append(
                    f"{m['pod']}:{m['id']}(floor={floor_mm:.3f},eff={min(eff_radii):.3f}-{max(eff_radii):.3f},raised={raised_count}/{len(raw_radii_mm)},flat={int(flattened)})"
                )

        if is_r_kw or per_region_floor_notes:
            csv_rows.append({
                "blender_name": obj.name,
                "type": obj.type,
                "side": side,
                "keyword_group": kw_group,
                "direct_catalog_match": "yes" if direct_matched else "no",
                "matched_pods": ";".join(sorted({m["pod"] for m in cat_matches})),
                "matched_ids": ";".join(f"{m['pod']}:{m['id']}" for m in cat_matches),
                "matched_categories": ";".join(sorted({m["category"] for m in cat_matches})),
                "bevel_depth_mm": f"{float(obj.data.bevel_depth)*1000.0:.4f}" if obj.type == "CURVE" else "",
                "spline_count": str(len(obj.data.splines)) if obj.type == "CURVE" else "",
                "point_count": str(len(raw_radii_mm)) if raw_radii_mm else "",
                "raw_r_min_mm": f"{min(raw_radii_mm):.5f}" if raw_radii_mm else "",
                "raw_r_max_mm": f"{max(raw_radii_mm):.5f}" if raw_radii_mm else "",
                "floor_audit": " | ".join(per_region_floor_notes),
                "collections": ";".join(cols),
                "bbox_min_mm": ",".join(f"{x:.1f}" for x in bmin) if bmin else "",
                "bbox_max_mm": ",".join(f"{x:.1f}" for x in bmax) if bmax else "",
            })

    cache_dir = REPO_ROOT / ".cache"
    cache_dir.mkdir(parents=True, exist_ok=True)

    # Write CSV
    csv_path = PIPELINE_DIR / "source_audit_full.csv"
    fieldnames = [
        "blender_name", "type", "side", "keyword_group", "direct_catalog_match",
        "matched_pods", "matched_ids", "matched_categories",
        "bevel_depth_mm", "spline_count", "point_count", "raw_r_min_mm", "raw_r_max_mm",
        "floor_audit", "collections", "bbox_min_mm", "bbox_max_mm",
    ]
    with open(csv_path, "w", newline="") as fp:
        w = csv.DictWriter(fp, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(csv_rows)

    # Write all-objects audit JSON
    all_json_path = cache_dir / "source_audit_all_objects.json"
    summary_kw = {
        grp: dict(vals) for grp, vals in kw_stats.items()
    }
    summary_kw["total"] = {
        "total": sum(v["total"] for v in kw_stats.values()),
        "unmatched": sum(v["unmatched"] for v in kw_stats.values()),
    }
    with open(all_json_path, "w") as fp:
        json.dump({
            "source_blend": blend_path,
            "source_size_bytes": size,
            "source_sha256": sha,
            "total_objects": len(bpy.data.objects),
            "total_collections": len(bpy.data.collections),
            "r_keyword_audit": summary_kw,
            "curve_floor_audit": curve_floor_stats,
            "curve_floor_audit_all": curve_floor_stats_all,
            "objects": all_objects_out,
        }, fp, separators=(",", ":"))

    # Write pre-bake curves JSON
    curves_path = cache_dir / "source_curves_mm.json"
    with open(curves_path, "w") as fp:
        json.dump({
            "source_blend_sha256": sha,
            "units": "mm",
            "frame": "Z-Anatomy world mm (1 BU = 1000 mm, right side = -X in Blender / viewer-left before swap)",
            "curve_count": len(source_curves_mm),
            "curves": source_curves_mm,
        }, fp, separators=(",", ":"))

    print("\n=== .r KEYWORD AUDIT ===")
    for k, v in summary_kw.items():
        print(f"  {k:8s}: total={v['total']:3d} / unmatched={v['unmatched']:3d}")

    print("\n=== CURVE FLOOR AUDIT (.r keyword CSV matches) ===")
    for k, v in curve_floor_stats.items():
        print(f"  {k}: {v}")

    print("\n=== CURVE FLOOR AUDIT (all matched curves across sides/keywords) ===")
    for k, v in curve_floor_stats_all.items():
        print(f"  {k}: {v}")

    # Assertions matching exact prompt audit numbers
    expected_kw = {
        "artery": (161, 107),
        "vein": (72, 34),
        "nerve": (118, 55),
        "fascia": (38, 15),
        "total": (389, 211),
    }
    for grp, (exp_tot, exp_unm) in expected_kw.items():
        got = (summary_kw[grp]["total"], summary_kw[grp]["unmatched"])
        assert got == (exp_tot, exp_unm), f"Keyword mismatch for {grp}: got {got}, expected {(exp_tot, exp_unm)}"

    assert curve_floor_stats["total_matched_curve_entries"] == 202, curve_floor_stats
    assert curve_floor_stats["varying_source_radii"] == 156, curve_floor_stats
    assert curve_floor_stats["flattened_to_uniform"] == 85, curve_floor_stats

    print(f"\nALL ASSERTIONS PASSED!")
    print(f"Wrote: {csv_path}")
    print(f"Wrote: {all_json_path}")
    print(f"Wrote: {curves_path}")


if __name__ == "__main__":
    main()
