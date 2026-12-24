#!/usr/bin/env python3
"""Extract derived numeric ultrasound fidelity targets from out-of-repo reference scans.

Reads deduplicated reference PNGs from `.cache/us_reference/` (never committed or bundled)
and writes derived numeric statistics ONLY to `pipeline/us_reference_targets.json`.

Usage:
    /home/antigravity/.venv-sp/bin/python scripts/extract_us_reference_targets.py
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image
from scipy.ndimage import binary_dilation, gaussian_filter

ROOT = Path(__file__).resolve().parent.parent
REF_DIR = ROOT / ".cache" / "us_reference"
OUT_PATH = ROOT / "pipeline" / "us_reference_targets.json"

# Normalized [y0, y1, x0, x1] clean B-mode crop bounds (excluding headers, rulers, panels, watermarks)
SCAN_SPECS: dict[str, dict[str, Any]] = {
    "isb_1.png": {
        "preset_group": "isb",
        "probe_kind": "linear",
        "crop": [0.06, 0.88, 0.06, 0.94],
        "depth_mm_est": 40.0,
        "exclude_boxes": [
            [0.05, 0.23, 0.45, 0.86],  # "Sternocleidomastoid Muscle"
            [0.34, 0.49, 0.12, 0.34],  # "Middle Scalene"
            [0.36, 0.51, 0.53, 0.72],  # "Anterior Scalene"
        ],
        "note": "Clean linear ISB view; SCM, ASM, MSM, C5-C7 roots.",
    },
    "isb_2.png": {
        "preset_group": "isb",
        "probe_kind": "linear",
        "crop": [0.05, 0.44, 0.24, 0.87],
        "depth_mm_est": 40.0,
        "exclude_boxes": [
            [0.07, 0.14, 0.30, 0.42],
            [0.18, 0.30, 0.36, 0.50],
            [0.19, 0.31, 0.60, 0.74],
        ],
        "note": "Top Panel A of ISB figure; dark SCM, hyperechoic prevertebral fascia.",
    },
    "isb_3.png": {
        "preset_group": "isb",
        "probe_kind": "linear",
        "crop": [0.08, 0.88, 0.07, 0.93],
        "depth_mm_est": 40.0,
        "exclude_boxes": [
            [0.24, 0.48, 0.38, 0.64],  # C5/C6/C7 rings
            [0.32, 0.45, 0.20, 0.32],  # MSM
            [0.42, 0.54, 0.73, 0.85],  # ASM
        ],
        "note": "ISB linear view with C5/C6/C7 rings between ASM & MSM.",
    },
    "scb_1.png": {
        "preset_group": "scb",
        "probe_kind": "linear",
        "crop": [0.04, 0.86, 0.04, 0.96],
        "depth_mm_est": 42.0,
        "exclude_boxes": [
            [0.84, 1.00, 0.78, 1.00],  # watermark
        ],
        "lumen_box": [0.24, 0.49, 0.26, 0.44],   # SCA lumen interior
        "shadow_box": [0.76, 0.92, 0.60, 0.80],  # deep to first rib cortex
        "note": "Crisp SCB linear view; SCA, bunch-of-grapes clusters, rib 1 cortex & textured shadow.",
    },
    "ijv_cca_1.png": {
        "preset_group": "neck_ijv_cca",
        "probe_kind": "linear",
        "crop": [0.06, 0.83, 0.06, 0.92],
        "depth_mm_est": 30.0,
        "exclude_boxes": [
            [0.14, 0.28, 0.29, 0.43],  # SCM
            [0.42, 0.54, 0.22, 0.33],  # CA
            [0.34, 0.48, 0.38, 0.48],  # IJV
        ],
        "lumen_box": [0.34, 0.49, 0.37, 0.51],   # IJV interior
        "note": "IJV & CCA central line view; lateral refraction edge shadows + posterior enhancement.",
    },
    "peng_conv_1.png": {
        "preset_group": "peng_conv",
        "probe_kind": "convex",
        "crop": [0.10, 0.88, 0.05, 0.91],
        "depth_mm_est": 70.0,
        "mask_black_exterior": True,
        "exclude_boxes": [
            [0.37, 0.47, 0.31, 0.38],  # FA
            [0.47, 0.56, 0.46, 0.53],  # PT
            [0.54, 0.63, 0.26, 0.34],  # IPE
            [0.45, 0.54, 0.63, 0.72],  # AIIS
        ],
        "note": "Convex PENG view; bright curved AIIS-IPE cortex, round bright psoas tendon, textured shadow.",
    },
    "peng_conv_2.png": {
        "preset_group": "peng_conv",
        "probe_kind": "convex",
        "crop": [0.16, 0.82, 0.05, 0.46],
        "depth_mm_est": 70.0,
        "mask_black_exterior": True,
        "exclude_boxes": [],
        "note": "Convex PENG Panel A (pre-LA); smooth curved AIIS-IPE notch with dark-charcoal deep shadow.",
    },
    "peng_lin_1.png": {
        "preset_group": "peng_lin",
        "probe_kind": "linear",
        "crop": [0.14, 0.88, 0.12, 0.86],
        "depth_mm_est": 55.0,
        "exclude_boxes": [
            [0.25, 0.35, 0.23, 0.43],  # ILIOPSOAS MUSCLE
            [0.24, 0.33, 0.58, 0.75],  # FEMORAL NERVE
            [0.32, 0.42, 0.72, 0.87],  # FEMORAL ARTERY
            [0.54, 0.64, 0.42, 0.58],  # PSOAS TENDON
        ],
        "shadow_box": [0.68, 0.85, 0.22, 0.55],  # deep to iliopsoas notch bone
        "note": "Linear 55mm PENG/femoral view; fine pennate iliopsoas, AIIS-IPE notch, bright psoas tendon, charcoal shadow.",
    },
    "ficb_lin_1.png": {
        "preset_group": "ficb_lin",
        "probe_kind": "linear",
        "crop": [0.16, 0.80, 0.04, 0.72],
        "depth_mm_est": 25.0,
        "exclude_boxes": [
            [0.28, 0.38, 0.24, 0.36],  # IOM
            [0.44, 0.54, 0.24, 0.34],  # IM
            [0.53, 0.63, 0.43, 0.56],  # Ilium
        ],
        "shadow_box": [0.60, 0.77, 0.44, 0.64],  # deep to ilium
        "note": "Suprainguinal FICB linear 10 MHz (L6-12); crisp subcutaneous fat lobules, IOM, IM, ilium cortex.",
    },
}


def compute_acf_fwhm(patch: np.ndarray, axis: int) -> float:
    """Compute half-width -> FWHM (in px) of normalized 1D autocorrelation along `axis`."""
    p = patch.astype(np.float64) - float(patch.mean())
    if p.std() < 1e-6:
        return 0.0
    n = p.shape[axis]
    max_lag = min(24, n // 3)
    if max_lag < 3:
        return 0.0
    acfs = []
    denom = float(np.sum(p * p)) + 1e-12
    for lag in range(max_lag + 1):
        if lag == 0:
            acfs.append(1.0)
        elif axis == 0:
            acfs.append(float(np.sum(p[:-lag, :] * p[lag:, :])) / denom)
        else:
            acfs.append(float(np.sum(p[:, :-lag] * p[:, lag:])) / denom)
    # Linear interpolation to first 0.5 crossing
    for k in range(1, len(acfs)):
        if acfs[k] <= 0.5:
            prev = acfs[k - 1]
            cur = acfs[k]
            frac = (prev - 0.5) / max(prev - cur, 1e-6)
            return float(2.0 * ((k - 1) + frac))
    return float(2.0 * max_lag)


def compute_histogram(vals: np.ndarray, bins: int = 32) -> list[float]:
    hist, _ = np.histogram(vals, bins=bins, range=(0.0, 256.0), density=False)
    total = max(int(hist.sum()), 1)
    return [round(float(c) / total, 6) for c in hist]


def extract_scan_stats(path: Path, spec: dict[str, Any]) -> dict[str, Any]:
    arr = np.asarray(Image.open(path).convert("L"), dtype=np.float32)
    h, w = arr.shape
    y0, y1, x0, x1 = spec["crop"]
    iy0, iy1 = int(h * y0), int(h * y1)
    ix0, ix1 = int(w * x0), int(w * x1)

    mask = np.ones((h, w), dtype=bool)
    mask[:iy0, :] = False
    mask[iy1:, :] = False
    mask[:, :ix0] = False
    mask[:, ix1:] = False

    # Mask out bright white annotation text & thin crisp overlaid labels
    text_mask = arr >= 244.0
    # Also exclude pure-white thin strokes surrounded by darker tissue
    lap_like = np.abs(arr - gaussian_filter(arr, 1.0))
    text_mask |= (arr >= 225.0) & (lap_like >= 55.0)
    mask &= ~binary_dilation(text_mask, iterations=1)

    for ey0, ey1, ex0, ex1 in spec.get("exclude_boxes", []):
        mask[int(h * ey0):int(h * ey1), int(w * ex0):int(w * ex1)] = False

    # For convex scans, strip exterior solid-black background margins while keeping interior dark shadows
    if spec.get("mask_black_exterior"):
        # Smooth mask: pixels near true zero surrounded by true zero are exterior fan padding
        local_mean = gaussian_filter(arr, 3.0)
        mask &= local_mean > 2.5

    vals = arr[mask]
    if vals.size < 256:
        raise ValueError(f"Insufficient unmasked pixels in {path.name}: {vals.size}")

    # Clean rectangular patch (for ACF / tvt / hv) inside crop
    patch = arr[iy0:iy1, ix0:ix1]
    if spec.get("mask_black_exterior"):
        ph, pw = patch.shape
        patch = patch[int(ph * 0.14):int(ph * 0.72), int(pw * 0.22):int(pw * 0.78)]

    g9 = gaussian_filter(patch, 9.0)
    res9 = patch - g9
    tvt = float(np.var(g9) / (np.var(res9) + 1e-6))

    g2 = gaussian_filter(patch, 1.5)
    hf_ratio = float(np.std(patch - g2) / (np.std(patch) + 1e-6))

    gx = float(np.abs(np.diff(patch, axis=1)).mean())
    gy = float(np.abs(np.diff(patch, axis=0)).mean())
    hv = float(gy / (gx + 1e-6))

    mean = float(vals.mean())
    std = float(vals.std()) + 1e-6
    z = (vals - mean) / std
    skew = float(np.mean(z ** 3))
    kurtosis = float(np.mean(z ** 4))
    snr = float(mean / std)

    q_keys = [5, 10, 25, 50, 75, 90, 95, 99]
    q_vals = np.percentile(vals, q_keys)
    quantiles = {f"p{k:02d}": round(float(v), 2) for k, v in zip(q_keys, q_vals)}

    eq0_pct = float(np.mean(vals <= 2.0) * 100.0)
    eq255_pct = float(np.mean(vals >= 253.0) * 100.0)

    acf_axial_px = compute_acf_fwhm(patch, axis=0)
    acf_lat_px = compute_acf_fwhm(patch, axis=1)
    mm_per_px_y = float(spec["depth_mm_est"]) / max(float(iy1 - iy0), 1.0)

    result: dict[str, Any] = {
        "file": path.name,
        "preset_group": spec["preset_group"],
        "probe_kind": spec["probe_kind"],
        "image_size": [w, h],
        "crop_px": [ix0, iy0, ix1, iy1],
        "sample_count": int(vals.size),
        "depth_mm_est": float(spec["depth_mm_est"]),
        "mm_per_px_y_est": round(mm_per_px_y, 4),
        "quantiles": quantiles,
        "mean": round(mean, 2),
        "std": round(std, 2),
        "snr": round(snr, 3),
        "skew": round(skew, 3),
        "kurtosis": round(kurtosis, 3),
        "eq0_pct": round(eq0_pct, 3),
        "eq255_pct": round(eq255_pct, 3),
        "tvt": round(tvt, 3),
        "hf_ratio": round(hf_ratio, 3),
        "hv": round(hv, 3),
        "acf_axial_fwhm_px": round(acf_axial_px, 2),
        "acf_lateral_fwhm_px": round(acf_lat_px, 2),
        "acf_axial_fwhm_mm_est": round(acf_axial_px * mm_per_px_y, 3),
        "acf_lateral_fwhm_mm_est": round(acf_lat_px * mm_per_px_y, 3),
        "hist32": compute_histogram(vals, 32),
        "note": spec["note"],
    }

    if "lumen_box" in spec:
        ly0, ly1, lx0, lx1 = spec["lumen_box"]
        lroi = arr[int(h * ly0):int(h * ly1), int(w * lx0):int(w * lx1)]
        result["lumen_p50"] = round(float(np.percentile(lroi, 50)), 2)
        result["lumen_p10"] = round(float(np.percentile(lroi, 10)), 2)
        result["lumen_p90"] = round(float(np.percentile(lroi, 90)), 2)
        # Approximate bright fascia/wall vs lumen contrast ratio in normalized grayscale dB-proxy
        wall_ref = max(float(quantiles["p95"]), 1.0)
        lumen_ref = max(float(result["lumen_p50"]), 1.0)
        result["wall_vs_lumen_db_proxy"] = round(float(20.0 * math.log10(wall_ref / lumen_ref)), 2)

    if "shadow_box" in spec:
        sy0, sy1, sx0, sx1 = spec["shadow_box"]
        sroi = arr[int(h * sy0):int(h * sy1), int(w * sx0):int(w * sx1)]
        result["shadow_p10"] = round(float(np.percentile(sroi, 10)), 2)
        result["shadow_p50"] = round(float(np.percentile(sroi, 50)), 2)
        result["shadow_p90"] = round(float(np.percentile(sroi, 90)), 2)
        result["shadow_eq0_pct"] = round(float(np.mean(sroi <= 2.0) * 100.0), 3)

    return result


def main() -> None:
    manifest = json.loads((REF_DIR / "manifest.json").read_text())
    scans_out: dict[str, dict[str, Any]] = {}
    groups: dict[str, list[dict[str, Any]]] = {}

    for entry in manifest["scans"]:
        fn = entry["file"]
        spec = SCAN_SPECS[fn]
        stats = extract_scan_stats(REF_DIR / fn, spec)
        scans_out[fn] = stats
        groups.setdefault(spec["preset_group"], []).append(stats)

    group_targets: dict[str, dict[str, Any]] = {}
    for gname, items in groups.items():
        q_avg = {
            k: round(float(np.mean([it["quantiles"][k] for it in items])), 2)
            for k in items[0]["quantiles"]
        }
        hist_avg = np.mean([it["hist32"] for it in items], axis=0)
        hist_avg = hist_avg / max(float(hist_avg.sum()), 1e-12)
        group_targets[gname] = {
            "probe_kind": items[0]["probe_kind"],
            "n_scans": len(items),
            "scans": [it["file"] for it in items],
            "quantiles": q_avg,
            "mean": round(float(np.mean([it["mean"] for it in items])), 2),
            "std": round(float(np.mean([it["std"] for it in items])), 2),
            "snr": round(float(np.mean([it["snr"] for it in items])), 3),
            "skew": round(float(np.mean([it["skew"] for it in items])), 3),
            "kurtosis": round(float(np.mean([it["kurtosis"] for it in items])), 3),
            "eq0_pct": round(float(np.mean([it["eq0_pct"] for it in items])), 3),
            "eq255_pct": round(float(np.mean([it["eq255_pct"] for it in items])), 3),
            "tvt": round(float(np.mean([it["tvt"] for it in items])), 3),
            "hf_ratio": round(float(np.mean([it["hf_ratio"] for it in items])), 3),
            "hv": round(float(np.mean([it["hv"] for it in items])), 3),
            "acf_axial_fwhm_mm_est": round(float(np.mean([it["acf_axial_fwhm_mm_est"] for it in items])), 3),
            "acf_lateral_fwhm_mm_est": round(float(np.mean([it["acf_lateral_fwhm_mm_est"] for it in items])), 3),
            "hist32": [round(float(x), 6) for x in hist_avg],
        }

    # Global target envelope derived from real clinical scans
    all_items = list(scans_out.values())
    shadow_items = [it for it in all_items if "shadow_p50" in it]
    lumen_items = [it for it in all_items if "lumen_p50" in it]
    out = {
        "schemaVersion": "1.0.0",
        "source": "Derived numeric statistics ONLY from 9 deduplicated user-supplied clinical scans in gitignored .cache/us_reference/ (no third-party image pixels stored in repo).",
        "globalEnvelope": {
            "p05_range": [round(float(np.percentile([i["quantiles"]["p05"] for i in all_items], 15)), 1),
                          round(float(np.percentile([i["quantiles"]["p05"] for i in all_items], 85)), 1)],
            "p25_range": [round(float(np.percentile([i["quantiles"]["p25"] for i in all_items], 15)), 1),
                          round(float(np.percentile([i["quantiles"]["p25"] for i in all_items], 85)), 1)],
            "p50_range": [round(float(np.percentile([i["quantiles"]["p50"] for i in all_items], 15)), 1),
                          round(float(np.percentile([i["quantiles"]["p50"] for i in all_items], 85)), 1)],
            "p95_range": [round(float(np.percentile([i["quantiles"]["p95"] for i in all_items], 15)), 1),
                          round(float(np.percentile([i["quantiles"]["p95"] for i in all_items], 85)), 1)],
            "p99_range": [round(float(np.percentile([i["quantiles"]["p99"] for i in all_items], 15)), 1),
                          round(float(np.percentile([i["quantiles"]["p99"] for i in all_items], 85)), 1)],
            "skew_range": [0.65, 1.55],
            "eq0_pct_max": 2.0,
            "cortical_shadow_floor_p50_range": [
                round(float(min(i["shadow_p50"] for i in shadow_items)), 1),
                round(float(max(i["shadow_p50"] for i in shadow_items)), 1),
            ] if shadow_items else [8.0, 24.0],
            "lumen_p50_range": [
                round(float(min(i["lumen_p50"] for i in lumen_items)), 1),
                round(float(max(i["lumen_p50"] for i in lumen_items)), 1),
            ] if lumen_items else [5.0, 18.0],
            "linear_hv_median": round(float(np.median([i["hv"] for i in all_items if i["probe_kind"] == "linear"])), 3),
            "linear_hf_ratio_median": round(float(np.median([i["hf_ratio"] for i in all_items if i["probe_kind"] == "linear"])), 3),
            "convex_hv_median": round(float(np.median([i["hv"] for i in all_items if i["probe_kind"] == "convex"])), 3),
            "convex_hf_ratio_median": round(float(np.median([i["hf_ratio"] for i in all_items if i["probe_kind"] == "convex"])), 3),
        },
        "groupTargets": group_targets,
        "scans": scans_out,
    }
    OUT_PATH.write_text(json.dumps(out, indent=2) + "\n")
    print(f"Wrote {OUT_PATH} ({len(scans_out)} scans, {len(group_targets)} groups)")
    for g, gt in group_targets.items():
        q = gt["quantiles"]
        print(
            f"  {g:14s} ({gt['probe_kind']:6s}, n={gt['n_scans']}): "
            f"p05={q['p05']:4.1f} p25={q['p25']:4.1f} p50={q['p50']:4.1f} p95={q['p95']:5.1f} p99={q['p99']:5.1f} "
            f"eq0={gt['eq0_pct']:4.2f}% tvt={gt['tvt']:4.2f} skew={gt['skew']:4.2f} hv={gt['hv']:4.2f} hf={gt['hf_ratio']:5.3f}"
        )
    print("  shadow_p50:", [(k, v["shadow_p50"], v["shadow_eq0_pct"]) for k, v in scans_out.items() if "shadow_p50" in v])
    print("  lumen_p50:", [(k, v["lumen_p50"], v["wall_vs_lumen_db_proxy"]) for k, v in scans_out.items() if "lumen_p50" in v])


if __name__ == "__main__":
    main()
