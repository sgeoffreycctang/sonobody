#!/usr/bin/env python3
"""SonoBody v5.0 Four-Way Matched Verification Matrix & Non-Preset Sweep Suite.

Compares 4 matched conditions with identical pose, pressure (indentMm=0), gain,
depth, frequency, paused physiological phase, and deterministic RNG seed (1337):
  A: v4.0 anatomy (?modelsBase=/baseline_v4_models) + v4.0 acoustics (?acoustics=v4)
  B: v5.0 anatomy (default models)                + v4.0 acoustics (?acoustics=v4)
  C: v4.0 anatomy (?modelsBase=/baseline_v4_models) + v5.0 acoustics (?acoustics=v5)
  D: v5.0 anatomy (default models)                + v5.0 acoustics (?acoustics=v5)

Captures Unlabelled Clean B-Mode first, then Registered Overlay, then Synchronised
Deformed Histology (mode=1, indent 0mm vs 8mm), verifies decoupled 3D Fine Branch
Emphasis, verifies V3 label disambiguation, runs non-preset transverse / longitudinal /
oblique sweeps across all 6 regions + 5 bidirectional seams, and outputs comparison plates.
"""

from __future__ import annotations

import argparse
import base64
import functools
import http.server
import json
import math
import statistics
import struct
import threading
import time
import zlib
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from PIL import Image, ImageDraw, ImageFont


ROOT = Path(__file__).resolve().parent.parent.parent


def decode_png_rgb(path: Path) -> Tuple[int, int, bytes]:
    im = Image.open(path).convert("RGB")
    return im.width, im.height, im.tobytes()


def compare_pngs(path_a: Path, path_b: Path) -> Dict[str, Any]:
    wa, ha, a = decode_png_rgb(path_a)
    wb, hb, b = decode_png_rgb(path_b)
    if (wa, ha) != (wb, hb):
        return {"same_dims": False, "mean_abs_diff": 255.0, "max_abs_diff": 255, "pct_pixels_gt_2": 100.0, "pct_pixels_gt_20": 100.0}
    n_px = wa * ha
    diff_sum = 0
    max_diff = 0
    gt2 = 0
    gt20 = 0
    for i in range(0, len(a), 3):
        d = max(abs(a[i] - b[i]), abs(a[i + 1] - b[i + 1]), abs(a[i + 2] - b[i + 2]))
        diff_sum += d
        if d > max_diff:
            max_diff = d
        if d > 2:
            gt2 += 1
        if d > 20:
            gt20 += 1
    return {
        "same_dims": True,
        "width": wa,
        "height": ha,
        "mean_abs_diff": round(diff_sum / max(1, n_px), 4),
        "max_abs_diff": max_diff,
        "pct_pixels_gt_2": round(100.0 * gt2 / max(1, n_px), 4),
        "pct_pixels_gt_20": round(100.0 * gt20 / max(1, n_px), 4),
    }


def read_gl_rect_png(page, out_path: Path, box_js: str) -> Dict[str, Any]:
    res = page.evaluate(
        f"""() => {{
      const glEl = document.getElementById('gl');
      const gl = glEl.getContext('webgl2');
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      const r = {box_js};
      const w = Math.max(16, Math.round(r.width * dpr));
      const h = Math.max(16, Math.round(r.height * dpr));
      const x = Math.max(0, Math.round(r.left * dpr));
      const y = Math.max(0, Math.round((window.innerHeight - r.bottom) * dpr));
      const buf = new Uint8Array(w * h * 4);
      gl.readPixels(x, y, w, h, gl.RGBA, gl.UNSIGNED_BYTE, buf);
      let bin = '';
      for (let i = 0; i < buf.length; i += 8192) {{
        bin += String.fromCharCode.apply(null, buf.subarray(i, Math.min(i + 8192, buf.length)));
      }}
      return {{ w, h, b64: btoa(bin) }};
    }}"""
    )
    w, h = int(res["w"]), int(res["h"])
    rgba = base64.b64decode(res["b64"])
    im = Image.frombytes("RGBA", (w, h), rgba).transpose(Image.FLIP_TOP_BOTTOM).convert("RGB")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    im.save(out_path)
    px = im.tobytes()
    luma_mean = sum((px[i] * 0.299 + px[i + 1] * 0.587 + px[i + 2] * 0.114) for i in range(0, len(px), 3)) / max(1, w * h)
    return {"w": w, "h": h, "mean_luma": round(luma_mean, 2)}


def save_us_png(page, out_path: Path) -> Dict[str, Any]:
    return read_gl_rect_png(page, out_path, "document.getElementById('viewUS').getBoundingClientRect()")


def save_3d_png(page, out_path: Path) -> Dict[str, Any]:
    return read_gl_rect_png(
        page,
        out_path,
        """(() => {
          const r = document.getElementById('viewUS').getBoundingClientRect();
          const w = Math.max(160, Math.round(r.left));
          return { left: 0, width: w, top: 0, bottom: window.innerHeight, height: window.innerHeight };
        })()""",
    )


def save_composite_png(page, out_path: Path, label_text: str) -> None:
    """Save clean US view with HTML labels composited cleanly above WebGL view for overlay/clean comparison."""
    us_tmp = out_path.with_suffix(".tmp.png")
    save_us_png(page, us_tmp)
    im = Image.open(us_tmp).convert("RGB")
    us_tmp.unlink(missing_ok=True)
    # Grab active onscreen DOM label chips inside #usLabels for exact overlay plate verification
    dom_labels = page.evaluate(
        """() => {
      const view = document.getElementById('viewUS').getBoundingClientRect();
      return Array.from(document.querySelectorAll('#usLabels .lbl')).map((el) => {
        const b = el.getBoundingClientRect();
        return {
          text: el.textContent || '',
          rx: (b.left - view.left) / Math.max(1, view.width),
          ry: (b.top - view.top) / Math.max(1, view.height),
        };
      });
    }"""
    )
    draw = ImageDraw.Draw(im)
    if dom_labels:
        for lb in dom_labels[:12]:
            px = max(6, min(im.width - 130, int(lb["rx"] * im.width)))
            py = max(18, min(im.height - 22, int(lb["ry"] * im.height)))
            txt = lb["text"][:28]
            draw.rectangle([px - 2, py - 2, px + len(txt) * 6 + 4, py + 13], fill=(12, 18, 28))
            draw.text((px + 1, py), txt, fill=(130, 230, 255))
    draw.rectangle([0, 0, im.width, 18], fill=(10, 14, 20))
    draw.text((6, 3), label_text, fill=(240, 244, 250))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    im.save(out_path)


def make_grid_plate(tiles: List[Tuple[Path, str]], cols: int, out_path: Path, tile_w: int = 340, tile_h: int = 340) -> None:
    if not tiles:
        return
    rows = math.ceil(len(tiles) / cols)
    pad = 10
    hdr = 24
    plate = Image.new("RGB", (cols * (tile_w + pad) + pad, rows * (tile_h + hdr + pad) + pad), (16, 19, 24))
    draw = ImageDraw.Draw(plate)
    for idx, (img_path, title) in enumerate(tiles):
        r = idx // cols
        c = idx % cols
        x0 = pad + c * (tile_w + pad)
        y0 = pad + r * (tile_h + hdr + pad)
        draw.text((x0 + 2, y0 + 4), title[:54], fill=(230, 238, 248))
        if img_path.is_file():
            im = Image.open(img_path).convert("RGB").resize((tile_w, tile_h), Image.Resampling.BILINEAR)
            plate.paste(im, (x0, y0 + hdr))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    plate.save(out_path)


def start_dual_server(dist_dir: Path, baseline_dir: Path) -> Tuple[http.server.ThreadingHTTPServer, int]:
    class DualHandler(http.server.SimpleHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:
            return

        def translate_path(self, path: str) -> str:
            clean = path.split("?", 1)[0].split("#", 1)[0]
            if clean.startswith("/baseline_v4_models/"):
                rel = clean[len("/baseline_v4_models/"):].lstrip("/")
                return str((baseline_dir / rel).resolve())
            self.directory = str(dist_dir)
            return super().translate_path(path)

    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), DualHandler)
    port = httpd.server_address[1]
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    return httpd, port


def settle_frame(page, prev_frames: Optional[int] = None, timeout_ms: int = 45000) -> None:
    if prev_frames is not None:
        page.wait_for_function(f"() => (window.__SP_FRAMES || 0) > {prev_frames}", timeout=timeout_ms)
    page.evaluate("() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))")


def wait_ready(page, timeout_s: float = 90.0) -> None:
    page.wait_for_function(
        "() => Boolean(window.__SP_APP && window.__SP_STATE && (window.__SP_FRAMES || 0) >= 1)",
        timeout=int(timeout_s * 1000),
    )
    settle_frame(page)


def main() -> int:
    ap = argparse.ArgumentParser(description="SonoBody v5.0 4-way matrix & non-preset sweep verifier")
    ap.add_argument("--dist-dir", type=Path, default=ROOT / "dist")
    ap.add_argument("--baseline-models-dir", type=Path, default=ROOT / ".cache" / "baseline_v4_models")
    ap.add_argument("--out-dir", type=Path, default=ROOT / "tmp_v5_4way")
    ap.add_argument("--part", choices=("all", "1", "1a", "1b", "2", "2a", "2b"), default="all")
    args = ap.parse_args()

    dist_dir = args.dist_dir.resolve()
    baseline_dir = args.baseline_models_dir.resolve()
    out_dir = args.out_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    part1_path = out_dir / "matrix_part1.json"
    part2a_path = out_dir / "matrix_part2a.json"

    assert baseline_dir.is_dir(), f"Missing v4 baseline models dir: {baseline_dir}"

    from playwright.sync_api import sync_playwright

    httpd, port = start_dual_server(dist_dir, baseline_dir)
    base_url = f"http://127.0.0.1:{port}"

    presets_4way = ["isb", "ccb", "gon", "qlb", "fem", "pop", "l_neur"]
    conditions = [
        ("A_v4_anat_v4_acoust", "modelsBase=%2Fbaseline_v4_models&acoustics=v4", "v4 Anat + v4 Acoust"),
        ("B_v5_anat_v4_acoust", "acoustics=v4", "v5 Anat + v4 Acoust"),
        ("C_v4_anat_v5_acoust", "modelsBase=%2Fbaseline_v4_models&acoustics=v5", "v4 Anat + v5 Acoust"),
        ("D_v5_anat_v5_acoust", "acoustics=v5", "v5 Anat + v5 Acoust"),
    ]

    report: Dict[str, Any] = {
        "base_url": base_url,
        "presets_4way": presets_4way,
        "conditions": {},
        "four_way_diffs": {},
        "decoupled_3d_emphasis": {},
        "head_face_label_check": {},
        "histology_deformation_sync": {},
        "non_preset_sweeps": [],
        "bidirectional_seams": [],
        "performance": {},
    }
    if args.part in ("1b", "2", "2a", "2b"):
        if part1_path.is_file():
            prev = json.loads(part1_path.read_text())
            for k in ("conditions", "four_way_diffs"):
                if k in prev:
                    report[k] = prev[k]
        for cid, _, _ in conditions:
            cf = out_dir / f"matrix_{cid}.json"
            if cf.is_file():
                report["conditions"][cid] = json.loads(cf.read_text())
    if args.part == "2b" and part2a_path.is_file():
        prev2a = json.loads(part2a_path.read_text())
        for k in ("decoupled_3d_emphasis", "head_face_label_check", "histology_deformation_sync", "non_preset_sweeps"):
            if k in prev2a:
                report[k] = prev2a[k]

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(
                headless=True,
                args=[
                    "--use-gl=angle",
                    "--use-angle=swiftshader",
                    "--enable-webgl",
                    "--ignore-gpu-blocklist",
                    "--no-sandbox",
                    "--disable-background-timer-throttling",
                ],
            )
            context = browser.new_context(viewport={"width": 1440, "height": 860})
            page = context.new_page()
            page_errors: List[str] = []
            page.on("pageerror", lambda err: page_errors.append(str(err)))

            # ------------------------------------------------------------------
            # PART 1: Matched 4-Way Matrix across 7 benchmark presets
            # ------------------------------------------------------------------
            if args.part in ("all", "1", "1a", "1b"):
                run_conds = (
                    conditions[:2]
                    if args.part == "1a"
                    else (conditions[2:] if args.part == "1b" else conditions)
                )
                for cid, qparams, title in run_conds:
                    print(f"[4WAY] Loading {cid} ({title})...", flush=True)
                    url = f"{base_url}/?preset=isb&static=1&seed=1337&{qparams}"
                    page.goto(url, wait_until="domcontentloaded")
                    wait_ready(page)
                    if "modelsBase" not in qparams:
                        page.wait_for_function(
                            "() => window.__SP_APP && window.__SP_APP.getLoadedCurveCount() >= 300",
                            timeout=15000,
                        )
                    page.evaluate(
                        """() => {
                          window.__SP_APP.setPhysiology({ reset: true, paused: true, respiration: true, cardiac: true, vein: true });
                          window.__SP_APP.setIndentationMm(0.0);
                          window.__SP_APP.setDeterministicSeed(1337);
                        }"""
                    )
                    settle_frame(page)

                    ac_mode = page.evaluate("() => window.__SP_APP.getAcousticsMode()")
                    curve_cnt = page.evaluate("() => window.__SP_APP.getLoadedCurveCount()")
                    expected_ac = "v4" if "acoustics=v4" in qparams else "v5"
                    assert ac_mode == expected_ac, f"Expected acoustics={expected_ac}, got {ac_mode}"
                    if "modelsBase" in qparams:
                        assert curve_cnt == 0, f"Expected 404 fallback curve_cnt=0 under v4 modelsBase, got {curve_cnt}"
                    else:
                        assert curve_cnt >= 300, f"Expected >= 300 loaded v5 curves, got {curve_cnt}"

                    cond_rec: Dict[str, Any] = {"acousticsMode": ac_mode, "loadedCurveCount": curve_cnt, "presets": {}}
                    for pid in presets_4way:
                        page.evaluate(
                            """async (id) => {
                              await window.__SP_APP.setPreset(id);
                              window.__SP_APP.setPhysiology({ reset: true, paused: true });
                              window.__SP_APP.setIndentationMm(0.0);
                              window.__SP_APP.setMode(0);
                              window.__SP_APP.setContours(false);
                              window.__SP_APP.setCleanImage(true);
                            }""",
                            pid,
                        )
                        settle_frame(page)
                        raw_path = out_dir / cid / f"{pid}_bmode_clean.png"
                        raw_stats = save_us_png(page, raw_path)
                        assert raw_stats["mean_luma"] > 5.0, f"Black B-mode frame in {cid}/{pid}: {raw_stats}"

                        # Overlay capture
                        page.evaluate(
                            """() => {
                              window.__SP_APP.setCleanImage(false);
                              window.__SP_APP.setMode(2);
                              window.__SP_APP.setContours(true, 'outline', 0.85);
                            }"""
                        )
                        settle_frame(page)
                        ov_path = out_dir / cid / f"{pid}_overlay.png"
                        save_composite_png(page, ov_path, f"{title} | {pid.upper()} Overlay")

                        # Histology ANAT_FS capture
                        page.evaluate("() => { window.__SP_APP.setMode(1); window.__SP_APP.setContours(false); }")
                        settle_frame(page)
                        hist_path = out_dir / cid / f"{pid}_histology.png"
                        save_composite_png(page, hist_path, f"{title} | {pid.upper()} Histology")

                        labels_list = page.evaluate("() => (window.__SP_STATE.labels || []).map(l => ({id: l.id || l.text || l.name || '', name: l.name || l.text || ''}))")
                        cond_rec["presets"][pid] = {
                            "clean_luma": raw_stats["mean_luma"],
                            "labels_count": len(labels_list),
                            "labels": [l["id"] for l in labels_list],
                            "raw_path": str(raw_path),
                            "overlay_path": str(ov_path),
                            "histology_path": str(hist_path),
                        }

                    report["conditions"][cid] = cond_rec
                    (out_dir / f"matrix_{cid}.json").write_text(json.dumps(cond_rec, indent=2) + "\n")

                if args.part == "1a":
                    assert len(page_errors) == 0, f"Uncaught page errors in part 1a: {page_errors}"
                    print(f"PASS: verify_4way_matrix.py --part 1a completed cleanly ({list(report['conditions'].keys())})")
                    browser.close()
                    return 0

                # Compute pixel diffs between A, B, C, D cleanly on identical Unlabelled Clean B-Mode
                for pid in presets_4way:
                    pa = Path(report["conditions"]["A_v4_anat_v4_acoust"]["presets"][pid]["raw_path"])
                    pb = Path(report["conditions"]["B_v5_anat_v4_acoust"]["presets"][pid]["raw_path"])
                    pc = Path(report["conditions"]["C_v4_anat_v5_acoust"]["presets"][pid]["raw_path"])
                    pd = Path(report["conditions"]["D_v5_anat_v5_acoust"]["presets"][pid]["raw_path"])
                    d_ab = compare_pngs(pa, pb)
                    d_ac = compare_pngs(pa, pc)
                    d_ad = compare_pngs(pa, pd)
                    d_bd = compare_pngs(pb, pd)
                    assert d_bd["pct_pixels_gt_2"] > 1.0, f"v4 vs v5 acoustics produced minimal diff on {pid}: {d_bd}"
                    report["four_way_diffs"][pid] = {
                        "A_vs_B_anatomy_delta": d_ab,
                        "A_vs_C_acoustics_delta": d_ac,
                        "B_vs_D_acoustics_on_v5_delta": d_bd,
                        "A_vs_D_combined_delta": d_ad,
                    }
                assert report["four_way_diffs"]["gon"]["A_vs_B_anatomy_delta"]["pct_pixels_gt_2"] > 0.5
                assert report["four_way_diffs"]["qlb"]["A_vs_B_anatomy_delta"]["pct_pixels_gt_2"] > 0.2

                bmode_tiles = []
                for pid in ("isb", "ccb", "gon", "qlb", "pop"):
                    for cid, _, short_t in conditions:
                        bmode_tiles.append((Path(report["conditions"][cid]["presets"][pid]["raw_path"]), f"{pid.upper()} | {short_t}"))
                make_grid_plate(bmode_tiles, 4, out_dir / "plate_4way_bmode.png", tile_w=320, tile_h=300)

                ov_hist_tiles = []
                for pid in ("isb", "gon", "qlb", "pop"):
                    ov_hist_tiles.append((Path(report["conditions"]["A_v4_anat_v4_acoust"]["presets"][pid]["overlay_path"]), f"{pid.upper()} | v4 Overlay"))
                    ov_hist_tiles.append((Path(report["conditions"]["D_v5_anat_v5_acoust"]["presets"][pid]["overlay_path"]), f"{pid.upper()} | v5 Overlay"))
                    ov_hist_tiles.append((Path(report["conditions"]["A_v4_anat_v4_acoust"]["presets"][pid]["histology_path"]), f"{pid.upper()} | v4 Histology"))
                    ov_hist_tiles.append((Path(report["conditions"]["D_v5_anat_v5_acoust"]["presets"][pid]["histology_path"]), f"{pid.upper()} | v5 Histology"))
                make_grid_plate(ov_hist_tiles, 4, out_dir / "plate_4way_overlay_histology.png", tile_w=320, tile_h=300)

                part1_path.write_text(json.dumps(report, indent=2) + "\n")
                if args.part in ("1", "1b"):
                    assert len(page_errors) == 0, f"Uncaught page errors in part {args.part}: {page_errors}"
                    print(f"PASS: verify_4way_matrix.py --part {args.part} completed -> {part1_path}")
                    browser.close()
                    return 0

            # ------------------------------------------------------------------
            # PART 2: Condition D deep checks (2a: Deformed Histology, 3D Emphasis, V3 Labels, Sweeps; 2b: Seams & Perf)
            # ------------------------------------------------------------------
            if args.part in ("all", "2", "2a", "2b"):
                if args.part in ("2", "2a", "2b"):
                    url_d = f"{base_url}/?preset=isb&static=1&seed=1337&acoustics=v5"
                    print(f"[4WAY part={args.part}] Booting Condition D (v5 Anat + v5 Acoust)...", flush=True)
                    page.goto(url_d, wait_until="domcontentloaded")
                    wait_ready(page)
                    page.wait_for_function(
                        "() => window.__SP_APP && window.__SP_APP.getLoadedCurveCount() >= 300",
                        timeout=15000,
                    )
                    page.evaluate(
                        """() => {
                          window.__SP_APP.setPhysiology({ reset: true, paused: true, respiration: true, cardiac: true, vein: true });
                          window.__SP_APP.setIndentationMm(0.0);
                          window.__SP_APP.setDeterministicSeed(1337);
                        }"""
                    )
                    settle_frame(page)

                sweep_tiles: List[Tuple[Path, str]] = []
                if args.part in ("all", "2", "2a"):
                    # Histology deformation sync on ISB (0 mm vs 8 mm)
                    page.evaluate(
                        """async () => {
                          await window.__SP_APP.setPreset('isb');
                          window.__SP_APP.setPhysiology({ reset: true, paused: true });
                          window.__SP_APP.setMode(1);
                          window.__SP_APP.setIndentationMm(0.0);
                        }"""
                    )
                    settle_frame(page)
                    hist_0 = out_dir / "D_isb_hist_indent0.png"
                    save_us_png(page, hist_0)

                    page.evaluate("() => window.__SP_APP.setIndentationMm(8.0)")
                    settle_frame(page)
                    hist_8 = out_dir / "D_isb_hist_indent8.png"
                    save_us_png(page, hist_8)
                    h_diff = compare_pngs(hist_0, hist_8)
                    assert h_diff["pct_pixels_gt_2"] > 0.2, f"Expected ANAT_FS histology to shift under 8 mm indent: {h_diff}"
                    report["histology_deformation_sync"] = h_diff
                    page.evaluate("() => window.__SP_APP.setIndentationMm(0.0)")
                    settle_frame(page)

                    # Decoupled 3D Fine Branch Emphasis
                    page.evaluate(
                        """() => {
                          window.__SP_APP.setMode(0);
                          window.__SP_APP.setCleanImage(true);
                          window.__SP_APP.setBranchEmphasisMm(0.0);
                        }"""
                    )
                    settle_frame(page)
                    emp_us_0 = out_dir / "emp_us_0.png"
                    emp_3d_0 = out_dir / "emp_3d_0.png"
                    save_us_png(page, emp_us_0)
                    save_3d_png(page, emp_3d_0)

                    page.evaluate("() => window.__SP_APP.setBranchEmphasisMm(1.5)")
                    settle_frame(page)
                    emp_us_15 = out_dir / "emp_us_15.png"
                    emp_3d_15 = out_dir / "emp_3d_15.png"
                    save_us_png(page, emp_us_15)
                    save_3d_png(page, emp_3d_15)

                    diff_emp_us = compare_pngs(emp_us_0, emp_us_15)
                    diff_emp_3d = compare_pngs(emp_3d_0, emp_3d_15)
                    assert diff_emp_us["max_abs_diff"] == 0, f"3D Fine Branch Emphasis leaked into B-mode! {diff_emp_us}"
                    assert diff_emp_3d["pct_pixels_gt_2"] > 0.05, f"Expected 3D Fine Branch Emphasis visible change on 3D canvas: {diff_emp_3d}"
                    report["decoupled_3d_emphasis"] = {"bmode_diff": diff_emp_us, "viewport3d_diff": diff_emp_3d}
                    page.evaluate("() => window.__SP_APP.setBranchEmphasisMm(0.35)")

                    # Zero Duplicate 'Mandibular n. (V3)' labels across all head_face presets
                    page.evaluate("() => window.__SP_APP.setCleanImage(false)")
                    for hf_pid in ("gon", "tmj_atn", "max_ppf", "mn", "parotid", "submand", "son", "ion"):
                        page.evaluate("async (id) => { await window.__SP_APP.setPreset(id); }", hf_pid)
                        settle_frame(page)
                        dom_texts = page.evaluate("() => Array.from(document.querySelectorAll('#usLabels .lbl')).map(e => e.textContent || '')")
                        state_lbls = page.evaluate("() => (window.__SP_STATE.labels || []).map(l => ({id: l.id || l.text || l.name || '', name: l.name || l.text || ''}))")
                        dup_v3 = [t for t in dom_texts if t.strip() == "Mandibular n. (V3)"]
                        assert len(dup_v3) == 0, f"Exact duplicate generic 'Mandibular n. (V3)' in {hf_pid}: {dom_texts}"
                        curve_hits = page.evaluate("() => window.__SP_APP.querySubResolutionBranches().slice(0, 12)")
                        report["head_face_label_check"][hf_pid] = {
                            "labels": state_lbls,
                            "dom_texts": dom_texts,
                            "curve_hits_count": len(curve_hits),
                        }

                    # Non-Preset Transverse / Longitudinal / Oblique Sweeps across all 6 Regions (slide & shift in mm!)
                    sweep_specs = [
                        ("head_face", "gon", "transverse_off", 0.0, 8.0, 0.0, 0.0, "Head/Face GON transverse +8mm lat"),
                        ("head_face", "tmj_atn", "oblique", 4.0, 0.0, 35.0, 10.0, "Head/Face TMJ oblique +35deg"),
                        ("neck_bp", "isb", "longitudinal", 0.0, 0.0, 90.0, 0.0, "Neck/BP ISB longitudinal 90deg"),
                        ("neck_bp", "axb", "oblique_distal", 15.0, 0.0, 28.0, 8.0, "Neck/BP AXB distal oblique +15mm"),
                        ("thorax_abd", "qlb", "oblique_kidney", -12.0, 10.0, 30.0, -8.0, "Thorax/Abd QLB kidney oblique"),
                        ("thorax_abd", "tap", "longitudinal", 0.0, 0.0, 90.0, 0.0, "Thorax/Abd TAP longitudinal 90deg"),
                        ("spine_pain", "l_neur", "paramedian_oblique", 6.0, 0.0, 25.0, 12.0, "Spine Paramedian oblique +6mm"),
                        ("hip", "fem", "oblique_distal", 25.0, 0.0, 22.0, 6.0, "Hip Femoral distal oblique +25mm"),
                        ("lower_limb", "pop", "longitudinal", 10.0, 0.0, 90.0, 0.0, "Lower Limb Popliteal longitudinal 90deg"),
                    ]
                    for reg, pid, kind, d_slide_mm, d_shift_mm, d_rot, d_tilt, label_str in sweep_specs:
                        page.evaluate(
                            """async ([pid, ds, dsh, dr, dt]) => {
                              await window.__SP_APP.setPreset(pid);
                              window.__SP_APP.setMode(0);
                              window.__SP_APP.setCleanImage(false);
                              window.__SP_APP.pose.slide += ds;
                              window.__SP_APP.pose.shift += dsh;
                              window.__SP_APP.pose.rotate += dr;
                              window.__SP_APP.pose.tilt += dt;
                              window.__SP_APP.pose.apply();
                            }""",
                            [pid, d_slide_mm, d_shift_mm, d_rot, d_tilt],
                        )
                        settle_frame(page)
                        sp_img = out_dir / "sweeps" / f"{reg}_{pid}_{kind}.png"
                        save_composite_png(page, sp_img, label_str)
                        st_sw = page.evaluate("() => window.__SP_STATE")
                        q_hits = page.evaluate("() => window.__SP_APP.querySubResolutionBranches()")
                        assert all(math.isfinite(x) for x in st_sw["frame"]["o"])
                        report["non_preset_sweeps"].append({
                            "region": reg,
                            "base_preset": pid,
                            "kind": kind,
                            "label": label_str,
                            "origin": st_sw["frame"]["o"],
                            "visible_labels": [(l.get("id") or l.get("text") or l.get("name")) for l in (st_sw.get("labels") or [])],
                            "curve_hits_total": len(q_hits),
                            "sub_res_count": sum(1 for h in q_hits if h.get("subResolutionAnatomical")),
                            "img_path": str(sp_img),
                        })
                        sweep_tiles.append((sp_img, label_str))

                    if args.part == "2a":
                        assert len(page_errors) == 0, f"Uncaught page errors in part 2a: {page_errors}"
                        make_grid_plate(sweep_tiles, 3, out_dir / "plate_sweeps_oblique_seams.png", tile_w=360, tile_h=340)
                        part2a_path.write_text(json.dumps(report, indent=2) + "\n")
                        print(f"PASS: verify_4way_matrix.py --part 2a completed -> {part2a_path}")
                        browser.close()
                        return 0

                if args.part in ("all", "2", "2b"):
                    # Bidirectional seam tests across all 5 regional boundaries (15 mm slide excursions)
                    seam_specs = [
                        ("head_face", "submand", "neck_bp", "isb"),
                        ("neck_bp", "ssb", "thorax_abd", "pecs"),
                        ("thorax_abd", "qlb", "spine_pain", "l_neur"),
                        ("spine_pain", "sij", "hip", "peng"),
                        ("hip", "fem", "lower_limb", "acb"),
                    ]
                    for reg_a, pid_a, reg_b, pid_b in seam_specs:
                        for direction, p_start, p_end in [("fwd", pid_a, pid_b), ("rev", pid_b, pid_a)]:
                            t0 = time.perf_counter()
                            page.evaluate(
                                """async ([p1, p2]) => {
                                  await window.__SP_APP.setPreset(p1);
                                  window.__SP_APP.pose.slide += 15.0;
                                  window.__SP_APP.pose.apply();
                                  await new Promise((r) => requestAnimationFrame(r));
                                  await window.__SP_APP.setPreset(p2);
                                  window.__SP_APP.pose.slide -= 15.0;
                                  window.__SP_APP.pose.apply();
                                }""",
                                [p_start, p_end],
                            )
                            settle_frame(page)
                            dt_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                            st_seam = page.evaluate("() => window.__SP_STATE")
                            assert all(math.isfinite(x) for x in st_seam["frame"]["o"])
                            report["bidirectional_seams"].append({
                                "seam": f"{reg_a}<->{reg_b}",
                                "direction": direction,
                                "start": p_start,
                                "end": p_end,
                                "activeRegion": st_seam["region"],
                                "switch_ms": dt_ms,
                                "labels": [(l.get("id") or l.get("text") or l.get("name")) for l in (st_seam.get("labels") or [])],
                            })

                    # Sustained frame timings on Condition D (0.4 mm oscillations)
                    page.evaluate("async () => { await window.__SP_APP.setPreset('isb'); window.__SP_APP.setMode(0); }")
                    settle_frame(page)
                    frame_dts = page.evaluate(
                        """async () => {
                          const times = [];
                          for (let i = 0; i < 20; i++) {
                            const t0 = performance.now();
                            window.__SP_APP.pose.slide += (i % 2 === 0 ? 0.4 : -0.4);
                            window.__SP_APP.pose.apply();
                            await new Promise((r) => requestAnimationFrame(r));
                            times.push(performance.now() - t0);
                          }
                          return { times, prof: window.__SP_APP.getProfilerSummary() };
                        }"""
                    )
                    ts = sorted(frame_dts["times"])
                    p50 = round(statistics.median(ts), 2)
                    p95 = round(ts[min(len(ts) - 1, int(0.95 * (len(ts) - 1)))], 2)
                    report["performance"] = {
                        "renderer": "Headless Chromium SwiftShader WebGL2",
                        "sweep_frame_time_ms_p50": p50,
                        "sweep_frame_time_ms_p95": p95,
                        "profiler_snapshot": frame_dts["prof"],
                    }

                    assert len(page_errors) == 0, f"Uncaught page errors: {page_errors}"
                    if args.part in ("all", "2"):
                        make_grid_plate(sweep_tiles, 3, out_dir / "plate_sweeps_oblique_seams.png", tile_w=360, tile_h=340)
                    if args.part == "2b":
                        part2b_path = out_dir / "matrix_part2b.json"
                        part2b_path.write_text(json.dumps({
                            "bidirectional_seams": report["bidirectional_seams"],
                            "performance": report["performance"],
                        }, indent=2) + "\n")
                        print(f"PASS: verify_4way_matrix.py --part 2b completed -> {part2b_path}")

            browser.close()
    finally:
        httpd.shutdown()

    (out_dir / "matrix_report.json").write_text(json.dumps(report, indent=2) + "\n")
    print(f"PASS: 4-way matrix & continuous sweep suite completed -> {out_dir / 'matrix_report.json'}")
    print(f"Plates: {out_dir / 'plate_4way_bmode.png'}, {out_dir / 'plate_4way_overlay_histology.png'}, {out_dir / 'plate_sweeps_oblique_seams.png'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
