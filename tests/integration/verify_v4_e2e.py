#!/usr/bin/env python3
"""End-to-end Playwright browser verification suite for SonoBody v4.0.0.

Covers:
  1. R01 critical regression: 6-region A -> B -> A transitions across both sides,
     immutable cached tissue tables, async stale load race rejection, and
     deterministic fixed-seed B-mode pixel diff (pct_pixels_gt_20 == 0).
  2. All 34 x 2 = 68 presets from src/education/presets_manifest.json.
  3. Section 13 continuous demonstration (ISB -> STB -> SCB -> CCB -> AXB sweep,
     side flip, Hip FEM switch, return to ISB, indentation/release & lift-off coupling loss).
  4. Display modes (SONO/ANATOMY/OVERLAY/SPLIT), 3 visual styles (Atlas/Dissection/Clinical),
     contours, Clean Image, Exam Mode, Debug 0..9, and 3D-layer acoustic independence.
  5. Service Worker offline cache manifest verification + true offline reload +
     standalone single-HTML dist/sonobody.html verification.
"""

from __future__ import annotations

import argparse
import base64
import functools
import http.server
import json
import math
import os
import struct
import threading
import time
import zlib
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


ROOT = Path(__file__).resolve().parent.parent.parent


def decode_png_rgb(path: Path) -> Tuple[int, int, bytes]:
    raw = path.read_bytes()
    if raw[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError(f"Not a PNG file: {path}")
    pos = 8
    w = h = 0
    idat = bytearray()
    while pos + 8 <= len(raw):
        length = struct.unpack(">I", raw[pos : pos + 4])[0]
        tag = raw[pos + 4 : pos + 8]
        data = raw[pos + 8 : pos + 8 + length]
        pos += 12 + length
        if tag == b"IHDR":
            w, h = struct.unpack(">II", data[:8])
        elif tag == b"IDAT":
            idat.extend(data)
        elif tag == b"IEND":
            break
    decomp = zlib.decompress(bytes(idat))
    stride = w * 3 + 1
    out = bytearray(w * h * 3)
    for y in range(h):
        # assumes filter type 0 written by save_us_png
        src0 = y * stride + 1
        dst0 = y * w * 3
        out[dst0 : dst0 + w * 3] = decomp[src0 : src0 + w * 3]
    return w, h, bytes(out)


def save_us_png(page, out_path: Path) -> Dict[str, float]:
    """Capture #viewUS directly via WebGL gl.readPixels to avoid SwiftShader screenshot hangs."""
    res = page.evaluate(
        """() => {
      const r = document.getElementById('viewUS').getBoundingClientRect();
      const gl = document.getElementById('gl').getContext('webgl2');
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      const w = Math.max(16, Math.round(r.width * dpr));
      const h = Math.max(16, Math.round(r.height * dpr));
      const x = Math.round(r.left * dpr);
      const y = Math.round((window.innerHeight - r.bottom) * dpr);
      const buf = new Uint8Array(w * h * 4);
      gl.readPixels(x, y, w, h, gl.RGBA, gl.UNSIGNED_BYTE, buf);
      let bin = '';
      for (let i = 0; i < buf.length; i += 8192) {
        bin += String.fromCharCode.apply(null, buf.subarray(i, Math.min(i + 8192, buf.length)));
      }
      return { w, h, b64: btoa(bin) };
    }"""
    )
    w, h = int(res["w"]), int(res["h"])
    rgba = base64.b64decode(res["b64"])
    stride = w * 4
    rows: List[bytes] = []
    luma_sum = 0
    for y in range(h - 1, -1, -1):
        row = rgba[y * stride : (y + 1) * stride]
        rgb = bytearray(w * 3)
        rgb[0::3] = row[0::4]
        rgb[1::3] = row[1::4]
        rgb[2::3] = row[2::4]
        luma_sum += sum(row[0::4])
        rows.append(b"\x00" + bytes(rgb))
    raw = b"".join(rows)

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    png = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw, level=6))
        + chunk(b"IEND", b"")
    )
    out_path.write_bytes(png)
    return {"w": w, "h": h, "mean_luma_0_255": luma_sum / max(1, w * h)}


def save_full_gl_png(page, out_path: Path) -> None:
    """Capture full WebGL canvas (3D anatomy + Ultrasound side-by-side) cleanly via gl.readPixels."""
    res = page.evaluate(
        """() => {
      const glEl = document.getElementById('gl');
      const gl = glEl.getContext('webgl2');
      const w = glEl.width;
      const h = glEl.height;
      const buf = new Uint8Array(w * h * 4);
      gl.readPixels(0, 0, w, h, gl.RGBA, gl.UNSIGNED_BYTE, buf);
      let bin = '';
      for (let i = 0; i < buf.length; i += 8192) {
        bin += String.fromCharCode.apply(null, buf.subarray(i, Math.min(i + 8192, buf.length)));
      }
      return { w, h, b64: btoa(bin) };
    }"""
    )
    w, h = int(res["w"]), int(res["h"])
    rgba = base64.b64decode(res["b64"])
    stride = w * 4
    rows: List[bytes] = []
    for y in range(h - 1, -1, -1):
        row = rgba[y * stride : (y + 1) * stride]
        rgb = bytearray(w * 3)
        rgb[0::3] = row[0::4]
        rgb[1::3] = row[1::4]
        rgb[2::3] = row[2::4]
        rows.append(b"\x00" + bytes(rgb))
    raw = b"".join(rows)

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    png = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw, level=6))
        + chunk(b"IEND", b"")
    )
    out_path.write_bytes(png)


def compare_pngs(path_a: Path, path_b: Path) -> Dict[str, Any]:
    wa, ha, a = decode_png_rgb(path_a)
    wb, hb, b = decode_png_rgb(path_b)
    if (wa, ha) != (wb, hb):
        return {"same_dims": False, "pct_pixels_gt_20": 100.0, "mean_abs_diff": 255.0, "max_abs_diff": 255}
    n_px = wa * ha
    diff_sum = 0
    max_diff = 0
    gt20 = 0
    gt2 = 0
    for idx in range(0, len(a), 3):
        d = max(abs(a[idx] - b[idx]), abs(a[idx + 1] - b[idx + 1]), abs(a[idx + 2] - b[idx + 2]))
        diff_sum += d
        if d > max_diff:
            max_diff = d
        if d > 20:
            gt20 += 1
        if d > 2:
            gt2 += 1
    return {
        "same_dims": True,
        "width": wa,
        "height": ha,
        "mean_abs_diff": round(diff_sum / max(1, n_px), 4),
        "max_abs_diff": max_diff,
        "pct_pixels_gt_2": round(100.0 * gt2 / max(1, n_px), 4),
        "pct_pixels_gt_20": round(100.0 * gt20 / max(1, n_px), 4),
    }


def start_static_server(dist_dir: Path) -> Tuple[http.server.ThreadingHTTPServer, int]:
    class QuietHandler(http.server.SimpleHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:
            return

    handler = functools.partial(QuietHandler, directory=str(dist_dir))
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    port = httpd.server_address[1]
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    return httpd, port


def settle_frame(page, prev_frames: Optional[int] = None, timeout_ms: int = 90000) -> None:
    if prev_frames is not None:
        page.wait_for_function(f"() => (window.__SP_FRAMES || 0) > {prev_frames}", timeout=timeout_ms)
    page.evaluate("() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))")


def wait_app_ready(page, timeout_s: float = 90.0) -> None:
    page.wait_for_function(
        "() => Boolean(window.__SP_APP && window.__SP_STATE && (window.__SP_FRAMES || 0) >= 1)",
        timeout=int(timeout_s * 1000),
    )
    settle_frame(page)


def main() -> int:
    ap = argparse.ArgumentParser(description="SonoBody v4.0.0 full browser E2E verification suite")
    ap.add_argument("--dist-dir", type=Path, default=ROOT / "dist")
    ap.add_argument("--out-dir", type=Path, default=ROOT / "tmp_v4_e2e")
    ap.add_argument(
        "--stage",
        choices=("all", "part1", "part1a", "part1b", "part1c", "part2", "part2a", "part2b", "part3"),
        default="all",
    )
    args = ap.parse_args()

    dist_dir = args.dist_dir.resolve()
    out_dir = args.out_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    part1a_path = out_dir / "e2e_report_part1a.json"
    part1b_path = out_dir / "e2e_report_part1b.json"
    part1_path = out_dir / "e2e_report_part1.json"
    part2_path = out_dir / "e2e_report_part2.json"

    manifest = json.loads((ROOT / "src/education/presets_manifest.json").read_text())
    all_presets: List[Dict[str, Any]] = manifest["presets"]
    assert len(all_presets) == 38, f"Expected 38 presets, found {len(all_presets)}"

    from playwright.sync_api import sync_playwright

    httpd, port = start_static_server(dist_dir)
    base_url = f"http://127.0.0.1:{port}"
    report: Dict[str, Any] = {
        "base_url": base_url,
        "preset_count": len(all_presets),
        "errors": [],
        "checks": {},
    }

    def merge_prev(prev_path: Path) -> None:
        if not prev_path.is_file():
            return
        prev = json.loads(prev_path.read_text())
        for k, v in prev.get("checks", {}).items():
            if k == "all_presets_both_sides" and isinstance(v, dict):
                cur = report["checks"].get("all_presets_both_sides", {})
                rr = max(int(cur.get("right_runs", 0)), int(v.get("right_runs", 0)))
                lr = max(int(cur.get("left_runs", 0)), int(v.get("left_runs", 0)))
                stills = sorted(set(cur.get("benchmark_stills", [])) | set(v.get("benchmark_stills", [])))
                timings = {**cur.get("benchmark_timings", {}), **v.get("benchmark_timings", {})}
                report["checks"]["all_presets_both_sides"] = {
                    **cur,
                    **v,
                    "right_runs": rr,
                    "left_runs": lr,
                    "runs": rr + lr,
                    "passed": rr == len(all_presets) and lr == len(all_presets),
                    "benchmark_stills": stills,
                    "benchmark_timings": timings,
                }
            else:
                report["checks"][k] = v
        report["errors"].extend(prev.get("errors", []))

    if args.stage == "part1b":
        merge_prev(part1a_path)
    elif args.stage == "part1c":
        merge_prev(part1b_path if part1b_path.is_file() else part1a_path)
    elif args.stage in ("part2", "part2a"):
        merge_prev(part1_path)
    elif args.stage in ("part2b", "part3"):
        merge_prev(part1_path)
        merge_prev(part2_path)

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

            print(f"[E2E stage={args.stage}] Booting {base_url}/?preset=isb&static=1&seed=1337...", flush=True)
            page.goto(f"{base_url}/?preset=isb&static=1&seed=1337", wait_until="domcontentloaded")
            wait_app_ready(page)

            if args.stage in ("all", "part1", "part1a"):
                # ------------------------------------------------------------------
                # 1. R01: Capture fresh, traverse all 7 regions on both sides, compare pixels
                # ------------------------------------------------------------------
                print("[E2E 1/5] R01 multi-region integrity, delayed load race & pixel parity...", flush=True)
                neck_fresh = page.evaluate("() => window.__SP_APP.getPodTissueIntegrity('neck_bp')")
                assert neck_fresh and neck_fresh["intact"], f"Initial neck_bp integrity failed: {neck_fresh}"
                fresh_us = out_dir / "v4_isb_fresh.png"
                save_us_png(page, fresh_us)

                region_order = ["head_face", "thorax_abd", "spine_pain", "hip", "lower_limb", "upper_limb", "neck_bp"]
                seen_hashes: Dict[str, str] = {"neck_bp": neck_fresh["hash"]}
                page.evaluate("() => window.__SP_APP.setQualityTier('compat')")
                for r in region_order:
                    for side in ("right", "left"):
                        page.evaluate(
                            """async ([reg, sd]) => {
                              await window.__SP_APP.setRegion(reg);
                              await window.__SP_APP.setSide(sd);
                            }""",
                            [r, side],
                        )
                        settle_frame(page)
                        st_reg = page.evaluate("() => window.__SP_STATE")
                        assert st_reg["podScaleX"] == 1 and st_reg["mirroredX"] is False, f"Pod unexpectedly mirrored on {r} ({side}): {st_reg}"
                        integ = page.evaluate("(reg) => window.__SP_APP.getPodTissueIntegrity(reg)", r)
                        assert integ and integ["intact"], f"R01 integrity failed on {r} ({side}): {integ}"
                        if r in seen_hashes:
                            assert seen_hashes[r] == integ["hash"], f"R01 hash changed for {r}: {seen_hashes[r]} vs {integ['hash']}"
                        else:
                            seen_hashes[r] = integ["hash"]

                # Also verify non-neck A -> B -> A round-trip hash check
                hip_hash_before = seen_hashes["hip"]
                page.evaluate(
                    """async () => {
                      await window.__SP_APP.setRegion('hip');
                      await window.__SP_APP.setRegion('lower_limb');
                      await window.__SP_APP.setRegion('hip');
                    }"""
                )
                settle_frame(page)
                hip_after = page.evaluate("() => window.__SP_APP.getPodTissueIntegrity('hip')")
                assert hip_after["hash"] == hip_hash_before and hip_after["intact"]

                # Return to neck_bp isb right deterministic pose at high quality
                page.evaluate(
                    """async () => {
                      window.__SP_APP.setQualityTier('high');
                      await window.__SP_APP.setSide('right');
                      await window.__SP_APP.setRegion('neck_bp');
                      await window.__SP_APP.setPreset('isb');
                      window.__SP_APP.setDeterministicSeed(1337);
                    }"""
                )
                settle_frame(page)
                neck_after = page.evaluate("() => window.__SP_APP.getPodTissueIntegrity('neck_bp')")
                assert neck_after["hash"] == neck_fresh["hash"] and neck_after["intact"]
                assert neck_after["simWorkingHash"] == neck_fresh["hash"]

                after_us = out_dir / "v4_isb_after_all_regions.png"
                save_us_png(page, after_us)
                r01_px = compare_pngs(fresh_us, after_us)
                assert r01_px["pct_pixels_gt_20"] == 0.0, f"R01 pixel regression! {r01_px}"

                # Stale async load rejection check
                race_res = page.evaluate(
                    """async () => {
                      const pDelayed = window.__SP_APP.simulateDelayedRegionLoad('hip', 180);
                      await new Promise((r) => setTimeout(r, 25));
                      await window.__SP_APP.setRegion('neck_bp');
                      return await pDelayed;
                    }"""
                )
                assert race_res["dropped"] is True, f"Delayed stale region load was NOT dropped: {race_res}"
                assert race_res["activeRegion"] == "neck_bp"

                report["checks"]["r01"] = {
                    "passed": True,
                    "regions_verified": len(seen_hashes),
                    "hashes": seen_hashes,
                    "pixel_diff": r01_px,
                    "delayed_load_race": race_res,
                }

                if args.stage == "part1a":
                    assert len(page_errors) == 0, f"Uncaught page errors during part1a: {page_errors}"
                    part1a_path.write_text(json.dumps(report, indent=2))
                    print(f"PASS: verify_v4_e2e.py --stage part1a completed cleanly -> {part1a_path}", flush=True)
                    browser.close()
                    return 0

            if args.stage in ("all", "part1", "part1b", "part1c"):
                # ------------------------------------------------------------------
                # 2a. All Presets on Right Side + 9 High-Quality Benchmark Stills
                # ------------------------------------------------------------------
                mid = len(all_presets) // 2
                if args.stage == "part1b":
                    right_presets = all_presets[:mid]
                elif args.stage == "part1c":
                    right_presets = all_presets[mid:]
                else:
                    right_presets = all_presets
                print(
                    f"[E2E 2a/5] Checking {len(right_presets)}/{len(all_presets)} presets (Right side, stage={args.stage}) + 9 high-quality stills...",
                    flush=True,
                )
                key_captures = {"isb", "stb", "scb", "ccb", "axb", "gon", "tmj_atn", "acb", "fem"}
                benchmark_timings: Dict[str, Any] = {}
                right_runs = 0
                page.evaluate("() => window.__SP_APP.setSide('right')")
                settle_frame(page)
                for pr in right_presets:
                    pid = pr["id"]
                    want_high = pid in key_captures
                    page.evaluate(
                        """async ([id, tier]) => {
                          window.__SP_APP.setQualityTier(tier);
                          await window.__SP_APP.setPreset(id);
                        }""",
                        [pid, "high" if want_high else "compat"],
                    )
                    settle_frame(page)
                    st = page.evaluate("() => window.__SP_STATE")
                    assert st["presetId"] == pid and st["side"] == "right", f"Preset mismatch: {st}"
                    assert all(math.isfinite(x) for x in st["frame"]["o"])
                    right_runs += 1
                    if want_high:
                        t_vals = page.evaluate("() => ({ tSim: window.__SP_T_SIM || 0, tFrame: window.__SP_T_FRAME || 0 })")
                        benchmark_timings[pid] = {
                            "tSimMs": round(float(t_vals["tSim"]), 2),
                            "tFrameMs": round(float(t_vals["tFrame"]), 2),
                            "labels": [l.get("text") for l in (st.get("labels") or [])],
                        }
                        save_us_png(page, out_dir / f"v4_{pid}.png")
                        if pid in ("isb", "ccb", "fem"):
                            save_full_gl_png(page, out_dir / f"v4_{pid}_full.png")
                prev_both = report["checks"].get("all_presets_both_sides", {})
                total_right = int(prev_both.get("right_runs", 0)) + right_runs
                left_existing = int(prev_both.get("left_runs", 0))
                merged_timings = {**prev_both.get("benchmark_timings", {}), **benchmark_timings}
                report["checks"]["all_presets_both_sides"] = {
                    **prev_both,
                    "passed": total_right == len(all_presets) and left_existing == len(all_presets),
                    "right_runs": total_right,
                    "left_runs": left_existing,
                    "runs": total_right + left_existing,
                    "benchmark_stills": sorted(key_captures),
                    "benchmark_timings": merged_timings,
                }
                if args.stage == "part1b":
                    assert len(page_errors) == 0, f"Uncaught page errors during part1b: {page_errors}"
                    part1b_path.write_text(json.dumps(report, indent=2))
                    print(f"PASS: verify_v4_e2e.py --stage part1b completed cleanly -> {part1b_path}", flush=True)
                    browser.close()
                    return 0
                if args.stage in ("part1", "part1c"):
                    assert len(page_errors) == 0, f"Uncaught page errors during {args.stage}: {page_errors}"
                    part1_path.write_text(json.dumps(report, indent=2))
                    print(f"PASS: verify_v4_e2e.py --stage {args.stage} completed cleanly -> {part1_path}", flush=True)
                    browser.close()
                    return 0

            if args.stage in ("all", "part2", "part2a"):
                print(f"[E2E 2b/5] Checking all {len(all_presets)} presets (Left side)...", flush=True)
                left_runs = 0
                for side in ("right", "left"):
                    page.evaluate("async (sd) => { await window.__SP_APP.setSide(sd); }", side)
                    settle_frame(page)
                    st_side = page.evaluate("() => window.__SP_STATE")
                    assert st_side["podScaleX"] == 1 and st_side["mirroredX"] is False, f"Pod unexpectedly mirrored on {side}: {st_side}"
                page.evaluate("() => window.__SP_APP.setSide('left')")
                settle_frame(page)
                for pr in all_presets:
                    pid = pr["id"]
                    page.evaluate(
                        """async (id) => {
                          window.__SP_APP.setQualityTier('compat');
                          await window.__SP_APP.setPreset(id);
                        }""",
                        pid,
                    )
                    settle_frame(page)
                    st = page.evaluate("() => window.__SP_STATE")
                    assert st["presetId"] == pid and st["side"] == "left", f"Preset mismatch: {st}"
                    assert st["podScaleX"] == 1 and st["mirroredX"] is False, f"Unexpected mirroring on left preset {pid}: {st}"
                    assert all(math.isfinite(x) for x in st["frame"]["o"])
                    left_runs += 1
                page.evaluate("() => window.__SP_APP.setQualityTier('high')")
                settle_frame(page)

                prev_both = report["checks"].get("all_presets_both_sides", {})
                right_runs_merged = int(prev_both.get("right_runs", 0))
                report["checks"]["all_presets_both_sides"] = {
                    **prev_both,
                    "passed": True,
                    "left_runs": left_runs,
                    "runs": right_runs_merged + left_runs,
                }
                if args.stage == "part2a":
                    assert len(page_errors) == 0, f"Uncaught page errors during part2a: {page_errors}"
                    part2_path.write_text(json.dumps(report, indent=2))
                    print(f"PASS: verify_v4_e2e.py --stage part2a completed cleanly -> {part2_path}", flush=True)
                    browser.close()
                    return 0

            if args.stage in ("all", "part2", "part2b"):
                # ------------------------------------------------------------------
                # 3. Section 13 continuous demonstration + Biomechanics deform & lift-off
                # ------------------------------------------------------------------
                print("[E2E 3/5] Section 13 continuous sweep, side switch, deformation & lift-off...", flush=True)
                page.evaluate(
                    """async () => {
                      await window.__SP_APP.setSide('right');
                      await window.__SP_APP.setPreset('isb');
                      window.__SP_APP.setBpContinuousSweep(true);
                    }"""
                )
                settle_frame(page)
                sweep_samples = []
                for t in (0.0, 0.25, 0.45, 0.55, 0.65, 0.78, 1.0):
                    page.evaluate("(t) => window.__SP_APP.applySweep(t)", t)
                    settle_frame(page)
                    note = page.evaluate("() => document.getElementById('sweepNote').textContent || ''")
                    fr = page.evaluate("() => window.__SP_STATE.frame")
                    sweep_samples.append({"t": t, "origin": fr["o"], "note": note})

                # Verify continuous fractional movement across waypoints
                assert sweep_samples[0]["origin"] != sweep_samples[2]["origin"] != sweep_samples[-1]["origin"]
                assert any("clavicle" in s["note"].lower() for s in sweep_samples)

                # Side flip -> Hip FEM -> Back to ISB Right
                page.evaluate(
                    """async () => {
                      window.__SP_APP.setBpContinuousSweep(false);
                      await window.__SP_APP.setSide('left');
                      await window.__SP_APP.setPreset('fem');
                      await window.__SP_APP.setSide('right');
                      await window.__SP_APP.setPreset('isb');
                      window.__SP_APP.setDeterministicSeed(1337);
                    }"""
                )
                settle_frame(page)
                base_isb_us = out_dir / "v4_isb_biomech_base.png"
                base_stats = save_us_png(page, base_isb_us)
                st_base = page.evaluate("() => window.__SP_STATE")

                # Indentation (+8.0 mm) & release (0.0 mm)
                page.evaluate("() => window.__SP_APP.setIndentationMm(8.0)")
                settle_frame(page)
                ind_us = out_dir / "v4_isb_indent8.png"
                save_us_png(page, ind_us)
                st_ind = page.evaluate("() => window.__SP_STATE")
                assert st_ind["deformationRevision"] > st_base["deformationRevision"]
                diff_ind = compare_pngs(base_isb_us, ind_us)
                assert diff_ind["pct_pixels_gt_2"] > 0.2, f"Expected visible B-mode deformation under 8 mm indent: {diff_ind}"

                page.evaluate("() => window.__SP_APP.setIndentationMm(0.0)")
                settle_frame(page)
                rel_us = out_dir / "v4_isb_release0.png"
                save_us_png(page, rel_us)
                diff_rel = compare_pngs(base_isb_us, rel_us)
                assert diff_rel["pct_pixels_gt_20"] == 0.0, f"Unloaded recovery should match base: {diff_rel}"

                # Lift-off (-6.0 mm) & recovery
                page.evaluate("() => window.__SP_APP.setIndentationMm(-6.0)")
                settle_frame(page)
                lift_us = out_dir / "v4_isb_liftoff.png"
                lift_stats = save_us_png(page, lift_us)
                st_lift = page.evaluate("() => window.__SP_STATE")
                assert st_lift["contact"]["state"] in ("LIFT_OFF", "FREE_SPACE"), f"Expected lift-off state: {st_lift['contact']}"
                assert lift_stats["mean_luma_0_255"] < base_stats["mean_luma_0_255"] * 0.65, (
                    f"Expected coupling blackout on lift-off: base={base_stats['mean_luma_0_255']:.1f}, lift={lift_stats['mean_luma_0_255']:.1f}"
                )
                page.evaluate("() => window.__SP_APP.setIndentationMm(0.0)")
                settle_frame(page)

                report["checks"]["section13_biomechanics"] = {
                    "passed": True,
                    "bp_sweep_samples": len(sweep_samples),
                    "indent_diff_pct_gt2": diff_ind["pct_pixels_gt_2"],
                    "release_diff_pct_gt20": diff_rel["pct_pixels_gt_20"],
                    "liftoff_contact_state": st_lift["contact"]["state"],
                    "base_mean_luma": round(base_stats["mean_luma_0_255"], 2),
                    "liftoff_mean_luma": round(lift_stats["mean_luma_0_255"], 2),
                }
                if args.stage in ("part2", "part2b"):
                    assert len(page_errors) == 0, f"Uncaught page errors during {args.stage}: {page_errors}"
                    part2_path.write_text(json.dumps(report, indent=2))
                    print(f"PASS: verify_v4_e2e.py --stage {args.stage} completed cleanly -> {part2_path}", flush=True)
                    browser.close()
                    return 0

            if args.stage in ("all", "part3"):
                # ------------------------------------------------------------------
                # 4. Modes, Styles, Contours, Clean, Exam, Debug 0..9, Layer Independence
                # ------------------------------------------------------------------
                print("[E2E 4/5] Testing modes, styles, contours, Clean, Exam, Debug 0..9 & layer independence...", flush=True)
                for m in (0, 1, 2, 3, 0):
                    page.evaluate("(m) => window.__SP_APP.setMode(m)", m)
                    settle_frame(page)
                for st_name in ("atlas", "dissection", "clinical", "atlas"):
                    page.evaluate("(s) => window.__SP_APP.setVisualStyle(s)", st_name)
                    settle_frame(page)

                page.evaluate("() => window.__SP_APP.setContours(true, 'both', 0.65)")
                settle_frame(page)
                page.evaluate("() => window.__SP_APP.setCleanImage(true)")
                settle_frame(page)
                clean_labels = page.evaluate("() => window.__SP_STATE.labels.length")
                assert clean_labels == 0, f"Clean image failed to hide labels: {clean_labels}"
                page.evaluate("() => window.__SP_APP.setCleanImage(false)")
                settle_frame(page)

                page.evaluate("() => window.__SP_APP.setExamMode(true, false)")
                settle_frame(page)
                exam_hidden_labels = page.evaluate("() => window.__SP_STATE.labels.length")
                assert exam_hidden_labels == 0, f"Exam mode failed to suppress labels: {exam_hidden_labels}"
                page.evaluate("() => window.__SP_APP.setExamMode(true, true)")
                settle_frame(page)
                exam_rep = page.evaluate("() => window.__SP_APP.getLastExamReport()")
                assert exam_rep and exam_rep["revealed"] is True
                page.evaluate("() => window.__SP_APP.setExamMode(false)")
                page.evaluate("() => window.__SP_APP.setContours(false)")
                settle_frame(page)

                dbg_modes = ["off", "impedance", "atten", "reflectivity", "label", "fibre", "lamella", "normals", "scatter", "envelope", "off"]
                for dm in dbg_modes:
                    page.evaluate("(d) => window.__SP_APP.debug.setMode(d)", dm)
                    settle_frame(page)

                # Layer independence: turning off Muscle 3D mesh keeps scalenus in acoustic LabelMap
                page.evaluate(
                    """() => {
                      const labels = Array.from(document.querySelectorAll('#layers label'));
                      const mLbl = labels.find((el) => el.textContent.includes('Muscle'));
                      const inp = mLbl?.querySelector('input');
                      if (inp && inp.checked) inp.click();
                    }"""
                )
                page.evaluate("() => window.__SP_APP.setMode(0)")
                settle_frame(page)
                # Re-enable contours temporarily so classifiedStructures refreshes even if labels toggled
                page.evaluate("() => window.__SP_APP.setContours(true)")
                settle_frame(page)
                classified_ids = page.evaluate("() => window.__SP_STATE.classifiedStructures.map((c) => c.id)")
                assert "scalenus_ant" in classified_ids or "scalenus_med" in classified_ids, (
                    f"Hiding 3D Muscle layer removed muscle from acoustic simulation! {classified_ids}"
                )
                page.evaluate("() => window.__SP_APP.setContours(false)")
                settle_frame(page)

                # Capture profiler snapshot for performance report
                prof_snap = page.evaluate("() => window.__SP_APP.getProfilerSummary()")
                report["checks"]["modes_styles_education"] = {
                    "passed": True,
                    "debug_modes_tested": 10,
                    "exam_required_count": exam_rep["requiredCount"],
                    "layer_independence_verified": True,
                    "profiler_snapshot": prof_snap,
                }

                # ------------------------------------------------------------------
                # 5. Service Worker offline status + Offline Reload + Standalone HTML
                # ------------------------------------------------------------------
                print("[E2E 5/5] Verifying Service Worker offline cache & standalone dist/sonobody.html...", flush=True)
                sw_ok = False
                for _ in range(75):
                    off = page.evaluate("() => window.__SP_APP.getOfflineStatus()")
                    if off.get("verified") and len(off.get("missing", [])) == 0:
                        sw_ok = True
                        break
                    page.wait_for_timeout(200)
                off_status = page.evaluate("() => window.__SP_APP.getOfflineStatus()")
                assert sw_ok, f"Service Worker offline manifest verification failed: {off_status}"

                # True offline reload check
                context.set_offline(True)
                page.reload(wait_until="domcontentloaded")
                wait_app_ready(page)
                offline_reload_state = page.evaluate("() => window.__SP_STATE")
                assert offline_reload_state["presetId"] == "isb"
                context.set_offline(False)

                # Standalone HTML check
                standalone_path = dist_dir / "sonobody.html"
                assert standalone_path.is_file(), f"Missing {standalone_path}"
                sa_size_mb = standalone_path.stat().st_size / (1024 * 1024)
                assert sa_size_mb <= 85.0, f"Standalone bundle too large: {sa_size_mb:.2f} MB"
                sa_page = context.new_page()
                sa_errors: List[str] = []
                sa_page.on("pageerror", lambda err: sa_errors.append(str(err)))
                sa_page.goto(standalone_path.as_uri(), wait_until="domcontentloaded")
                wait_app_ready(sa_page)
                sa_info = sa_page.evaluate(
                    """() => ({
                      hasBundle: Boolean(window.__SB_BUNDLE),
                      pods: window.__SB_BUNDLE ? Object.keys(window.__SB_BUNDLE.glbsGzB64) : [],
                      offline: window.__SP_APP.getOfflineStatus(),
                      presetId: window.__SP_STATE.presetId,
                    })"""
                )
                assert sa_info["hasBundle"] and len(sa_info["pods"]) >= 7
                assert sa_info["offline"]["verified"] is True
                assert len(sa_errors) == 0, f"Standalone pageerrors: {sa_errors}"
                sa_page.close()

                report["checks"]["offline_and_standalone"] = {
                    "passed": True,
                    "sw_status": off_status,
                    "offline_reload_preset": offline_reload_state["presetId"],
                    "standalone_size_mb": round(sa_size_mb, 3),
                    "standalone_pods": sa_info["pods"],
                }

            assert len(page_errors) == 0, f"Uncaught page errors during E2E run: {page_errors}"
            report["errors"].extend(page_errors)
            assert len(report["errors"]) == 0, f"Uncaught page errors across stages: {report['errors']}"
            browser.close()
    finally:
        httpd.shutdown()

    (out_dir / "e2e_report.json").write_text(json.dumps(report, indent=2))
    print(f"PASS: verify_v4_e2e.py completed cleanly. Report -> {out_dir / 'e2e_report.json'}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
