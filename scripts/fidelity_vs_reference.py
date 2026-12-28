#!/usr/bin/env python3
"""Compare live SonoBody clean B-mode renders against derived reference US targets.

Captures unlabelled clean B-mode frames directly from `#gl` (clipped to `#viewUS`,
zero `#hud` DOM/2D-canvas chrome) via headless Playwright (single Chromium),
optionally captures `debug.setMode('label')` for exact bone-cortex mask extraction
(immune to UI text and bright fascia lines such as `fascia_lata`), computes 1D
Wasserstein histogram EMD, quantiles, eq0%, skew, speckle ACF FWHM, hf_ratio, hv,
and B-mode cortical bone facet sagitta (`max_chord_sagitta_mm`), writes
`pipeline/fidelity_report.json`, and generates side-by-side contact-sheet PNGs
(Real Reference Left | Simulated SonoBody Right) into `--out-dir` (never committed).

Usage:
    python3 scripts/fidelity_vs_reference.py \
        --analysis-python /home/antigravity/.venv-sp/bin/python \
        --out-dir /tmp/fidelity_v57 [--baseline] [--enforce-gates]
"""

from __future__ import annotations

import argparse
import base64
import functools
import http.server
import json
import pathlib
import struct
import subprocess
import sys
import threading
import zlib
from typing import Any

ROOT = pathlib.Path(__file__).resolve().parent.parent
DIST_DIR = ROOT / "dist"
REF_DIR = ROOT / ".cache" / "us_reference"
TARGETS_PATH = ROOT / "pipeline" / "us_reference_targets.json"
REPORT_PATH = ROOT / "pipeline" / "fidelity_report.json"

# 6 reference comparisons matching pipeline/us_reference_targets.json groups.
# Live probe kind and depth are read from `window.__SP_APP.sim.probe` at capture time;
# `probe` and `depth_mm` here are fallbacks only.
CASES: list[dict[str, Any]] = [
    {
        "id": "isb",
        "group": "isb",
        "ref_file": "isb_1.png",
        "region": "neck_bp",
        "kind": "preset",
        "preset": "isb",
        "probe": "linear",
        "depth_mm": 42.0,
        "side": "right",
    },
    {
        "id": "scb",
        "group": "scb",
        "ref_file": "scb_1.png",
        "region": "neck_bp",
        "kind": "preset",
        "preset": "scb",
        "probe": "linear",
        "depth_mm": 45.0,
        "side": "right",
    },
    {
        "id": "neck_ijv_cca",
        "group": "neck_ijv_cca",
        "ref_file": "ijv_cca_1.png",
        "region": "neck_bp",
        "kind": "diag",
        "diag_id": "neck_ijv_cca",
        "probe": "linear",
        "depth_mm": 34.0,
        "side": "right",
    },
    {
        "id": "peng_conv",
        "group": "peng_conv",
        "ref_file": "peng_conv_1.png",
        "region": "hip",
        "kind": "preset",
        "preset": "peng",
        "probe": "convex",
        "depth_mm": 65.0,
        "side": "right",
    },
    {
        "id": "peng_lin",
        "group": "peng_lin",
        "ref_file": "peng_lin_1.png",
        "region": "hip",
        "kind": "preset",
        "preset": "peng",
        "probe": "linear",
        "depth_mm": 55.0,
        "side": "right",
        "transducer_override": {"kind": "linear", "depth_cm": 5.5, "gain_db": -4.5},
    },
    {
        "id": "ficb_lin",
        "group": "ficb_lin",
        "ref_file": "ficb_lin_1.png",
        "region": "hip",
        "kind": "preset",
        "preset": "sficb",
        "probe": "linear",
        "depth_mm": 55.0,
        "side": "right",
    },
]


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        pass


def _start_server(root: pathlib.Path) -> tuple[http.server.ThreadingHTTPServer, int]:
    handler = functools.partial(_QuietHandler, directory=str(root))
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    return httpd, int(httpd.server_address[1])


def _write_rgb_png(out_path: pathlib.Path, w: int, h: int, rgba_bottom_up: bytes) -> None:
    """Encode bottom-up RGBA bytes from gl.readPixels into a lossless top-down RGB PNG."""
    stride = w * 4
    rows = []
    for y in range(h - 1, -1, -1):
        row = rgba_bottom_up[y * stride : (y + 1) * stride]
        rgb = bytearray(w * 3)
        rgb[0::3] = row[0::4]
        rgb[1::3] = row[1::4]
        rgb[2::3] = row[2::4]
        rows.append(b"\x00" + bytes(rgb))
    raw = b"".join(rows)

    def _chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    png = (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
        + _chunk(b"IDAT", zlib.compress(raw, 6))
        + _chunk(b"IEND", b"")
    )
    out_path.write_bytes(png)


def _read_us_gl_png(page: Any, out_path: pathlib.Path) -> dict[str, Any]:
    """Capture #viewUS directly from WebGL2 #gl (zero #hud UI chrome, no SwiftShader RAF stalls)."""
    res = page.evaluate(
        """() => {
      const view = document.getElementById('viewUS');
      const glc = document.getElementById('gl');
      if (!view || !glc) throw new Error('Missing #viewUS or #gl canvas');
      const gl = glc.getContext('webgl2') || glc.getContext('webgl');
      if (!gl) throw new Error('WebGL context unavailable on #gl');
      const r = view.getBoundingClientRect();
      const dpr = glc.width / Math.max(window.innerWidth || 1, 1);
      const dw = gl.drawingBufferWidth || glc.width;
      const dh = gl.drawingBufferHeight || glc.height;
      let x = Math.round(r.left * dpr);
      let y = Math.round((window.innerHeight - r.bottom) * dpr);
      let w = Math.round(r.width * dpr);
      let h = Math.round(r.height * dpr);
      if (x < 0) { w += x; x = 0; }
      if (y < 0) { h += y; y = 0; }
      w = Math.max(1, Math.min(w, dw - x));
      h = Math.max(1, Math.min(h, dh - y));
      const buf = new Uint8Array(w * h * 4);
      gl.readPixels(x, y, w, h, gl.RGBA, gl.UNSIGNED_BYTE, buf);
      let bin = '';
      for (let i = 0; i < buf.length; i += 8192) {
        bin += String.fromCharCode.apply(null, buf.subarray(i, Math.min(i + 8192, buf.length)));
      }
      return {
        w, h, x, y, dw, dh, dpr,
        cssLeft: r.left, cssTop: r.top, cssW: r.width, cssH: r.height,
        readOffsetX: x - r.left * dpr,
        readOffsetY: (dh - (y + h)) - r.top * dpr,
        b64: btoa(bin),
      };
    }"""
    )
    w, h = int(res["w"]), int(res["h"])
    rgba = base64.b64decode(res.pop("b64"))
    _write_rgb_png(out_path, w, h, rgba)
    return res


def _wait_next_frame(page: Any, prev_frames: int, timeout_ms: int) -> int:
    """Block until the demand-driven render loop commits at least one new frame."""
    page.wait_for_function(f"() => (window.__SP_FRAMES || 0) > {int(prev_frames)}", timeout=timeout_ms)
    return int(page.evaluate("() => window.__SP_FRAMES || 0"))


def _build_case_url(
    port: int,
    case: dict[str, Any],
    seed: int,
    compound: str | None,
    acoustics: str | None,
) -> str:
    params = [
        f"region={case['region']}",
        f"side={case['side']}",
        f"seed={int(seed)}",
    ]
    if case["kind"] == "preset":
        params.append(f"preset={case['preset']}")
    if compound:
        params.append(f"compound={compound}")
    if acoustics:
        params.append(f"acoustics={acoustics}")
    return f"http://127.0.0.1:{port}/index.html?{'&'.join(params)}"


def _capture_with_playwright(
    dist_dir: pathlib.Path,
    out_dir: pathlib.Path,
    mode_label: str,
    seed: int = 1337,
    timeout_ms: int = 90000,
    compound: str | None = None,
    acoustics: str | None = None,
    capture_labels: bool = True,
) -> dict[str, Any]:
    from playwright.sync_api import sync_playwright

    if not (dist_dir / "index.html").is_file():
        raise FileNotFoundError(f"Built index.html not found in {dist_dir}. Run `npm run build` first.")

    httpd, port = _start_server(dist_dir)
    meta: dict[str, Any] = {
        "mode": mode_label,
        "dist_dir": str(dist_dir),
        "seed": int(seed),
        "compound": compound,
        "acoustics": acoustics,
        "captures": {},
        "errors": [],
    }
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(
                headless=True,
                args=[
                    "--use-gl=angle",
                    "--use-angle=swiftshader",
                    "--enable-webgl",
                    "--enable-unsafe-swiftshader",
                    "--ignore-gpu-blocklist",
                    "--disable-dev-shm-usage",
                    "--disable-renderer-backgrounding",
                    "--disable-backgrounding-occluded-windows",
                    "--disable-background-timer-throttling",
                    "--no-sandbox",
                ],
            )
            ctx = browser.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
            ctx.set_default_timeout(timeout_ms)
            page = ctx.new_page()
            page.on("pageerror", lambda err: meta["errors"].append(f"pageerror: {err}"))
            page.on(
                "console",
                lambda msg: (
                    meta["errors"].append(f"console.{msg.type}: {msg.text}")
                    if (msg.type == "error" and not msg.text.startswith("INFO:"))
                    else None
                ),
            )

            for case in CASES:
                cid = case["id"]
                url = _build_case_url(port, case, seed=seed, compound=compound, acoustics=acoustics)
                page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
                page.wait_for_function(
                    "() => !!window.__SP_APP && !!window.__SP_STATE && (window.__SP_FRAMES || 0) >= 1",
                    timeout=timeout_ms,
                )

                # Ensure preset or diagnostic view is explicitly active
                if case["kind"] == "diag":
                    page.evaluate(
                        """async (did) => {
                          const app = window.__SP_APP;
                          if (!app || typeof app.setDiagnosticView !== 'function') {
                            throw new Error('window.__SP_APP.setDiagnosticView unavailable');
                          }
                          await app.setDiagnosticView(did);
                        }""",
                        case["diag_id"],
                    )
                    # Wait for the frame triggered by applyDiagnosticView (dirtyUS=true)
                    prev_after_diag = page.evaluate(
                        """() => {
                          const prev = window.__SP_FRAMES || 0;
                          window.__SP_APP.debug.setMode('off');
                          return prev;
                        }"""
                    )
                    _wait_next_frame(page, int(prev_after_diag), timeout_ms)
                else:
                    cur_preset = page.evaluate("() => window.__SP_STATE?.presetId ?? null")
                    if cur_preset != case["preset"]:
                        page.evaluate(
                            "async (pid) => { await window.__SP_APP.setPreset(pid); }",
                            case["preset"],
                        )
                        prev_after_preset = page.evaluate(
                            """() => {
                              const prev = window.__SP_FRAMES || 0;
                              window.__SP_APP.debug.setMode('off');
                              return prev;
                            }"""
                        )
                        _wait_next_frame(page, int(prev_after_preset), timeout_ms)

                if case.get("transducer_override"):
                    ov = case["transducer_override"]
                    prev_after_ov = page.evaluate(
                        """(ov) => {
                          const prev = window.__SP_FRAMES || 0;
                          if (typeof window.__SP_APP.setTransducer !== 'function') {
                            throw new Error('window.__SP_APP.setTransducer unavailable');
                          }
                          window.__SP_APP.setTransducer(ov.kind, ov.depth_cm, ov.gain_db);
                          window.__SP_APP.debug.setMode('off');
                          return prev;
                        }""",
                        ov,
                    )
                    _wait_next_frame(page, int(prev_after_ov), timeout_ms)

                # Snapshot classified bone structures BEFORE enabling cleanImage=true
                # (shouldReadLabels() returns false when cleanImage is active).
                pre_clean_info = page.evaluate(
                    """() => {
                      const st = window.__SP_STATE || {};
                      const app = window.__SP_APP;
                      const cs = Array.isArray(st.classifiedStructures) ? st.classifiedStructures : [];
                      const bones = cs
                        .filter((s) => s && s.category === 'bone')
                        .map((s) => ({
                          index: s.index,
                          id: s.id,
                          name: s.name || s.id,
                          category: s.category,
                          centralPixelCount: s.centralPixelCount ?? 0,
                          elevOnlyPixelCount: s.elevOnlyPixelCount ?? 0,
                        }));
                      return {
                        region: st.region ?? null,
                        side: st.side ?? null,
                        presetId: st.presetId ?? null,
                        randomSeed: st.randomSeed ?? null,
                        qualityTier: st.qualityTier ?? null,
                        compoundMode: app?.debug?.getCompound?.() ?? null,
                        acousticsMode: app?.getAcousticsMode?.() ?? null,
                        classifiedCount: cs.length,
                        boneStructures: bones,
                      };
                    }"""
                )

                # Atomically switch to clean unlabelled B-mode SONO and record prev_frames
                # before the demand-driven render loop flushes dirtyUS.
                clean_setup = page.evaluate(
                    """(targetSeed) => {
                      const app = window.__SP_APP;
                      const st = window.__SP_STATE || {};
                      const prev = window.__SP_FRAMES || 0;
                      if (typeof app.setDeterministicSeed === 'function' && st.randomSeed !== targetSeed) {
                        app.setDeterministicSeed(targetSeed);
                      }
                      const lblChk = document.getElementById('labels');
                      if (lblChk && lblChk.checked) {
                        lblChk.checked = false;
                        lblChk.dispatchEvent(new Event('change', { bubbles: true }));
                      }
                      app.setMode(0);          // MODES.SONO
                      app.setContours(false);
                      app.setCleanImage(true);
                      app.debug.setMode('off');
                      return {
                        prevFrames: prev,
                        mode: app.display.mode,
                        debugMode: app.debug.getMode(),
                        cleanChecked: !!document.getElementById('cleanImgToggle')?.checked,
                        labelsChecked: !!document.getElementById('labels')?.checked,
                        contourChecked: !!document.getElementById('contourToggle')?.checked,
                      };
                    }""",
                    int(seed),
                )
                frames_sono = _wait_next_frame(page, int(clean_setup["prevFrames"]), timeout_ms)

                # Read exact live probe & display scan-conversion geometry
                geom_meta = page.evaluate(
                    """() => {
                      const app = window.__SP_APP;
                      const p = app.sim.probe;
                      const d = app.display;
                      const r = d.planeRect();
                      return {
                        probe: {
                          kind: p.kind,
                          freq: p.freq,
                          radius: p.radius,
                          thetaMax: p.thetaMax,
                          width: p.width,
                          depth: p.depth,
                          focus: p.focus,
                        },
                        display: {
                          mode: d.mode,
                          debugMode: d.debugMode,
                          gain: d.gain,
                          dr: d.dr,
                          pxPerM: d.pxPerM,
                          vTop: d.vTop,
                          padTop: d.padTop,
                          uMin: r.uMin,
                          uMax: r.uMax,
                          vBot: r.vBot,
                        },
                        sliceLabelCount: typeof app.getSliceLabels === 'function' ? app.getSliceLabels().length : 0,
                      };
                    }"""
                )

                # Capture pure WebGL2 B-mode frame (zero #hud DOM chrome)
                sim_png = out_dir / f"sim_{cid}.png"
                canvas_box = _read_us_gl_png(page, sim_png)

                # Capture runtime acoustic calibration stats (does not alter rendered frame)
                stats = page.evaluate(
                    """() => {
                      try {
                        const out = {};
                        if (typeof window.__spStats === 'function') out.spStats = window.__spStats();
                        return out;
                      } catch (e) { return { err: String(e) }; }
                    }"""
                )

                # Optionally capture debugMode='label' for pixel-exact bone mask extraction
                label_png: pathlib.Path | None = None
                bone_png: pathlib.Path | None = None
                if capture_labels:
                    prev_lbl = page.evaluate(
                        """() => {
                          const prev = window.__SP_FRAMES || 0;
                          window.__SP_APP.debug.setMode('label');
                          return prev;
                        }"""
                    )
                    _wait_next_frame(page, int(prev_lbl), timeout_ms)
                    label_png = out_dir / f"label_{cid}.png"
                    _read_us_gl_png(page, label_png)
                    bone_png = out_dir / f"bone_{cid}.png"

                meta["captures"][cid] = {
                    "sim_png": str(sim_png),
                    "label_png": str(label_png) if label_png else None,
                    "bone_png": str(bone_png) if bone_png else None,
                    "canvas_box": canvas_box,
                    "probe_meta": geom_meta["probe"],
                    "display_meta": geom_meta["display"],
                    "clean_setup": clean_setup,
                    "frames_sono": frames_sono,
                    "pre_clean_info": pre_clean_info,
                    "slice_label_count": geom_meta["sliceLabelCount"],
                    "stats": stats,
                }
                pinfo = geom_meta["probe"]
                nbones = len(pre_clean_info["boneStructures"])
                print(
                    f"[capture] {cid:13s}: {canvas_box['w']}x{canvas_box['h']} "
                    f"({pinfo['kind']} {pinfo['depth']*1000:.0f}mm {pinfo['freq']:.1f}MHz, "
                    f"bones={nbones}, frames={frames_sono}) -> {sim_png.name}"
                )

            browser.close()
    finally:
        httpd.shutdown()
    return meta


_ANALYSIS_CODE = r"""
import json, math, pathlib, struct, sys
import numpy as np
from PIL import Image, ImageDraw
from scipy.ndimage import binary_erosion, gaussian_filter, label as cc_label
from scipy.stats import wasserstein_distance

meta_path = pathlib.Path(sys.argv[1])
targets_path = pathlib.Path(sys.argv[2])
ref_dir = pathlib.Path(sys.argv[3])
out_dir = pathlib.Path(sys.argv[4])
report_path = pathlib.Path(sys.argv[5])
is_baseline = sys.argv[6] == "1"
cases = json.loads(sys.argv[7])

meta = json.loads(meta_path.read_text())
targets = json.loads(targets_path.read_text())

MASK32 = 0xFFFFFFFF

def f32(x):
    return struct.unpack("<f", struct.pack("<f", float(x)))[0]

def pcg3d(x, y, z):
    x = (x * 1664525 + 1013904223) & MASK32
    y = (y * 1664525 + 1013904223) & MASK32
    z = (z * 1664525 + 1013904223) & MASK32
    x = (x + ((y * z) & MASK32)) & MASK32
    y = (y + ((z * x) & MASK32)) & MASK32
    z = (z + ((x * y) & MASK32)) & MASK32
    x ^= (x >> 16)
    y ^= (y >> 16)
    z ^= (z >> 16)
    x = (x + ((y * z) & MASK32)) & MASK32
    y = (y + ((z * x) & MASK32)) & MASK32
    z = (z + ((x * y) & MASK32)) & MASK32
    return x, y, z

def label_rgb_for_id(idx):
    # Matches `0.22 + 0.74 * hash3(vec3(id * 1.37, id * 2.71, id * 0.53))` in src/display.ts
    # and `pcg3d` / `hash3` in src/usSim.ts.
    off = 1 << 20
    px = math.floor(f32(f32(idx) * f32(1.37))) + off
    py = math.floor(f32(f32(idx) * f32(2.71))) + off
    pz = math.floor(f32(f32(idx) * f32(0.53))) + off
    hx, hy, hz = pcg3d(px & MASK32, py & MASK32, pz & MASK32)
    inv = 1.0 / 4294967295.0
    return (
        int(round(255.0 * (0.22 + 0.74 * (hx * inv)))),
        int(round(255.0 * (0.22 + 0.74 * (hy * inv)))),
        int(round(255.0 * (0.22 + 0.74 * (hz * inv)))),
    )

def build_sector_mask(h, w, cap, case):
    '''Exact active US sector mask from USDisplay.pxToPlane + planeToBeam (excludes #09090b bg).'''
    p = cap.get("probe_meta") or {}
    d = cap.get("display_meta") or {}
    cb = cap.get("canvas_box") or {}
    px_per_m = float(d.get("pxPerM") or 0.0)
    dpr = float(cb.get("dpr") or 1.0)
    css_w = float(cb.get("cssW") or (w / max(dpr, 1e-6)))
    off_x = float(cb.get("readOffsetX") or 0.0)
    off_y = float(cb.get("readOffsetY") or 0.0)

    if px_per_m > 1.0 and p.get("depth"):
        ppm_px = px_per_m * dpr
        pad_top_px = float(d.get("padTop") or 0.0) * dpr
        v_top = float(d.get("vTop") or 0.0)
        view_w_px = css_w * dpr
        xs = (np.arange(w, dtype=np.float64) + 0.5) + off_x
        ys = (np.arange(h, dtype=np.float64) + 0.5) + off_y
        u = (xs[None, :] - 0.5 * view_w_px) / ppm_px
        v = v_top + (ys[:, None] - pad_top_px) / ppm_px
        depth = float(p["depth"])
        is_convex = p.get("kind") == "convex"
        if is_convex:
            r0 = float(p["radius"])
            theta = float(p["thetaMax"])
            th = np.arctan2(u, v + r0)
            rr = np.hypot(u, v + r0) - r0
            s = th / (2.0 * theta) + 0.5
            t = rr / depth
        else:
            width = float(p["width"])
            s = u / width + 0.5
            t = v / depth
        raw_mask = (s >= 0.0) & (s <= 1.0) & (t >= 0.0) & (t <= 1.0)
        # Erode slightly to drop 1-2px sector border transition
        mask = binary_erosion(raw_mask, iterations=3)
        if mask.sum() < 256:
            mask = raw_mask
        mm_per_px = 1000.0 / ppm_px
        return mask, raw_mask, mm_per_px, is_convex, depth * 1000.0, s, t

    # Fallback only when display_meta is absent (never threshold <= 9.5 because bg is #09090b!).
    is_convex = case["probe"] == "convex"
    depth_mm = float(case["depth_mm"])
    raw_mask = np.zeros((h, w), dtype=bool)
    raw_mask[int(h * 0.08) : int(h * 0.92), int(w * 0.08) : int(w * 0.92)] = True
    ys_m, _ = np.where(raw_mask)
    mm_per_px = depth_mm / max(float(ys_m.max() - ys_m.min()), 1.0)
    return raw_mask, raw_mask, mm_per_px, is_convex, depth_mm, None, None

def extract_interior_patch(sim_arr, mask, is_convex, s_grid, t_grid):
    '''Return a 100% in-sector rectangular patch (no exterior bg corners for convex fans).'''
    if is_convex and s_grid is not None and t_grid is not None:
        in_band = mask & (t_grid >= 0.16) & (t_grid <= 0.88)
        rows = np.where(in_band.any(axis=1))[0]
        if rows.size >= 32:
            py0, py1 = int(rows[0]), int(rows[-1])
            # Narrowest active band sits near py0 (fan widens downward) -> intersect across [py0, py1]
            col_ok = mask[py0:py1, :].all(axis=0)
            cols = np.where(col_ok)[0]
            if cols.size >= 32:
                # Choose largest contiguous span
                splits = np.where(np.diff(cols) > 1)[0] + 1
                runs = np.split(cols, splits)
                best = max(runs, key=len)
                if len(best) >= 32:
                    return sim_arr[py0:py1, int(best[0]) : int(best[-1]) + 1]
    ys_m, xs_m = np.where(mask)
    py0, py1 = int(np.percentile(ys_m, 10)), int(np.percentile(ys_m, 90))
    px0, px1 = int(np.percentile(xs_m, 12)), int(np.percentile(xs_m, 88))
    return sim_arr[py0:py1, px0:px1]

def acf_fwhm(patch, axis):
    p = patch.astype(np.float64) - float(patch.mean())
    if p.std() < 1e-6:
        return 0.0
    n = p.shape[axis]
    ml = min(24, n // 3)
    if ml < 3:
        return 0.0
    den = float(np.sum(p * p)) + 1e-12
    acfs = [1.0]
    for lag in range(1, ml + 1):
        if axis == 0:
            acfs.append(float(np.sum(p[:-lag, :] * p[lag:, :])) / den)
        else:
            acfs.append(float(np.sum(p[:, :-lag] * p[:, lag:])) / den)
    for k in range(1, len(acfs)):
        if acfs[k] <= 0.5:
            frac = (acfs[k - 1] - 0.5) / max(acfs[k - 1] - acfs[k], 1e-6)
            return float(2.0 * ((k - 1) + frac))
    return float(2.0 * ml)

def _arc_sagitta_mm(pts_px, mm_per_px):
    '''Max p95 perpendicular residual (mm) from smooth arc-length-parameterized quadratic fits.'''
    n = len(pts_px)
    if n < 16:
        return 0.0
    pts = pts_px.astype(np.float64) * float(mm_per_px)
    win = min(n, max(16, min(48, int(round(5.0 / max(mm_per_px, 1e-4))))))
    if n < win:
        return 0.0
    step = max(2, win // 6)
    worst = 0.0
    for i in range(0, n - win + 1, step):
        seg = pts[i : i + win]
        diffs = np.diff(seg, axis=0)
        ds = np.hypot(diffs[:, 0], diffs[:, 1])
        arc = np.concatenate(([0.0], np.cumsum(ds)))
        span = float(arc[-1])
        if span < 2.0:
            continue
        t = (arc / span) * 2.0 - 1.0
        cx = np.polyfit(t, seg[:, 0], 2)
        cy = np.polyfit(t, seg[:, 1], 2)
        dx = seg[:, 0] - np.polyval(cx, t)
        dy = seg[:, 1] - np.polyval(cy, t)
        resid = np.hypot(dx, dy)
        sag = float(np.percentile(resid, 95))
        if sag > worst:
            worst = sag
    return worst

def _split_runs(pts, max_gap_x=5.0, max_jump_y_px=8.0, max_slope=None):
    if len(pts) == 0:
        return []
    segs = []
    cur = [pts[0]]
    for pt in pts[1:]:
        prev = cur[-1]
        dx = pt[0] - prev[0]
        dy = pt[1] - prev[1]
        slope_ok = True if max_slope is None else (dx > 0.0 and abs(dy) <= max_slope * dx)
        if dx <= max_gap_x and abs(dy) <= max_jump_y_px and slope_ok:
            cur.append(pt)
        else:
            if len(cur) >= 16:
                segs.append(np.array(cur, dtype=np.float64))
            cur = [pt]
    if len(cur) >= 16:
        segs.append(np.array(cur, dtype=np.float64))
    return segs

def measure_bone_cortex_sagitta(sim_arr, sector_mask, mm_per_px, cap):
    '''Measure cortical bone facet deviation using exact label-ID bone mask + B-mode peak refinement.'''
    h, w = sim_arr.shape
    label_png = cap.get("label_png")
    bone_structs = (cap.get("pre_clean_info") or {}).get("boneStructures") or []
    bone_png_path = pathlib.Path(cap["bone_png"]) if cap.get("bone_png") else None

    if label_png and pathlib.Path(label_png).is_file():
        lbl_rgb = np.asarray(Image.open(label_png).convert("RGB"), dtype=np.int16)
        combined_bone = np.zeros((h, w), dtype=bool)
        per_bone_masks = []
        for bs in bone_structs:
            idx = int(bs["index"])
            tr, tg, tb = label_rgb_for_id(idx)
            m = (
                sector_mask
                & (np.abs(lbl_rgb[:, :, 0] - tr) <= 2)
                & (np.abs(lbl_rgb[:, :, 1] - tg) <= 2)
                & (np.abs(lbl_rgb[:, :, 2] - tb) <= 2)
            )
            if int(m.sum()) >= 24:
                combined_bone |= m
                per_bone_masks.append((bs["id"], m))

        if bone_png_path:
            Image.fromarray((combined_bone.astype(np.uint8) * 255), mode="L").save(bone_png_path)

        if not per_bone_masks:
            return {
                "method": "label_bone_mask_empty",
                "bone_structures": [b["id"] for b in bone_structs],
                "detected_pts": 0,
                "segments": 0,
                "mm_per_px": round(mm_per_px, 5),
                "max_chord_sagitta_mm": 0.0,
                "mask_boundary_sagitta_mm": 0.0,
                "note": "no bone in slice",
            }

        sim_sm = gaussian_filter(sim_arr, sigma=(0.8, 1.2))
        max_jump_px = max(6.0, 1.5 / max(mm_per_px, 1e-4))
        total_bmode_pts = 0
        total_segs = 0
        max_bmode_sag = 0.0
        max_mask_sag = 0.0
        worst_bone = None

        for bid, bmask in per_bone_masks:
            comp_arr, ncomp = cc_label(bmask)
            for cid_i in range(1, ncomp + 1):
                comp = comp_arr == cid_i
                cols = np.where(comp.any(axis=0))[0]
                if cols.size < 16:
                    continue
                bmode_pts = []
                mask_pts = []
                for col in cols:
                    ys_b = np.where(comp[:, col])[0]
                    y_top = int(ys_b[0])
                    # Skip bones clipped flush against the top sector edge
                    if y_top <= 2 or not sector_mask[max(0, y_top - 2), col]:
                        continue
                    mask_pts.append((float(col), float(y_top)))
                    ya = max(0, y_top - 2)
                    yb = min(h, y_top + 4)
                    win_col = sim_sm[ya:yb, col]
                    if win_col.size < 3:
                        continue
                    pk_rel = int(np.argmax(win_col))
                    pk_val = float(win_col[pk_rel])
                    if pk_val < 80.0:
                        # Likely posterior/shadowed bone edge rather than anterior lit cortex
                        continue
                    sub = 0.0
                    if 0 < pk_rel < win_col.size - 1:
                        y0, y1, y2 = float(win_col[pk_rel - 1]), pk_val, float(win_col[pk_rel + 1])
                        den = y0 - 2.0 * y1 + y2
                        if abs(den) > 1e-5:
                            sub = max(-0.5, min(0.5, 0.5 * (y0 - y2) / den))
                    bmode_pts.append((float(col), float(ya + pk_rel) + sub))

                # Exclude steep vertical bone side-flanks (|dy/dx| > 1.2) — not anterior imaged cortex
                mask_segs = _split_runs(mask_pts, max_gap_x=5.0, max_jump_y_px=max_jump_px, max_slope=1.2)
                for seg in mask_segs:
                    ms = _arc_sagitta_mm(seg, mm_per_px)
                    if ms > max_mask_sag:
                        max_mask_sag = ms

                bmode_segs = _split_runs(bmode_pts, max_gap_x=5.0, max_jump_y_px=max_jump_px, max_slope=1.2)
                total_bmode_pts += len(bmode_pts)
                total_segs += len(bmode_segs)
                for seg in bmode_segs:
                    bsag = _arc_sagitta_mm(seg, mm_per_px)
                    if bsag > max_bmode_sag:
                        max_bmode_sag = bsag
                        worst_bone = bid

        return {
            "method": "label_bone_mask+bmode_ridge",
            "bone_structures": [bid for bid, _ in per_bone_masks],
            "worst_bone": worst_bone,
            "detected_pts": int(total_bmode_pts),
            "segments": int(total_segs),
            "mm_per_px": round(mm_per_px, 5),
            "max_chord_sagitta_mm": round(max_bmode_sag, 4),
            "mask_boundary_sagitta_mm": round(max_mask_sag, 4),
        }

    # Strict in-sector fallback only when label debug capture was skipped
    ys_s, xs_s = np.where(sector_mask)
    if ys_s.size < 256:
        return {"method": "bmode_ridge_fallback", "detected_pts": 0, "segments": 0, "max_chord_sagitta_mm": 0.0, "note": "empty sector"}
    sm = gaussian_filter(sim_arr, 1.0)
    below = np.zeros_like(sm)
    step_y = max(6, int((ys_s.max() - ys_s.min()) * 0.10))
    below[:-step_y, :] = gaussian_filter(sim_arr, 3.0)[step_y:, :]
    # Stricter threshold + shadow drop to reduce bright fascia false positives
    ridge = sector_mask & (sm > 160.0) & ((sm - below) > 105.0)
    pts = []
    for col in range(0, w, 2):
        hits = np.where(ridge[:, col])[0]
        if hits.size > 0:
            pts.append((float(col), float(hits[0])))
    segs = _split_runs(pts, max_gap_x=8.0, max_jump_y_px=max(6.0, 1.5 / max(mm_per_px, 1e-4)))
    max_sag = max((_arc_sagitta_mm(seg, mm_per_px) for seg in segs), default=0.0)
    return {
        "method": "bmode_ridge_fallback",
        "detected_pts": int(len(pts)),
        "segments": int(len(segs)),
        "mm_per_px": round(mm_per_px, 5),
        "max_chord_sagitta_mm": round(max_sag, 4),
        "note": "no label_png; strict shadow-gated fallback",
    }

results = {}
emds = []
max_sag_overall = 0.0

for case in cases:
    cid = case["id"]
    grp = case["group"]
    gt = targets["groupTargets"][grp]
    cap = meta["captures"][cid]
    sim_arr = np.asarray(Image.open(cap["sim_png"]).convert("L"), dtype=np.float32)
    h, w = sim_arr.shape

    mask, raw_sector, mm_per_px, is_convex, depth_mm, s_grid, t_grid = build_sector_mask(h, w, cap, case)
    vals = sim_arr[mask]
    if vals.size < 256:
        raise RuntimeError(f"Insufficient active-sector US pixels for {cid}: {vals.size}")

    hist, _ = np.histogram(vals, bins=32, range=(0.0, 256.0), density=False)
    hist_n = hist.astype(np.float64) / max(float(hist.sum()), 1.0)
    ref_hist = np.array(gt["hist32"], dtype=np.float64)
    centers = np.linspace(4.0, 252.0, 32)
    emd = float(wasserstein_distance(centers, centers, u_weights=hist_n, v_weights=ref_hist))
    emds.append(emd)

    patch = extract_interior_patch(sim_arr, mask, is_convex, s_grid, t_grid)
    g9 = gaussian_filter(patch, 9.0)
    tvt = float(np.var(g9) / (np.var(patch - g9) + 1e-6))
    g2 = gaussian_filter(patch, 1.5)
    hf_ratio = float(np.std(patch - g2) / (np.std(patch) + 1e-6))
    gx = float(np.abs(np.diff(patch, axis=1)).mean())
    gy = float(np.abs(np.diff(patch, axis=0)).mean())
    hv = float(gy / (gx + 1e-6))
    m_v = float(vals.mean())
    s_v = float(vals.std()) + 1e-6
    skew = float(np.mean(((vals - m_v) / s_v) ** 3))
    eq0_pct = float(np.mean(vals <= 2.0) * 100.0)
    qs = np.percentile(vals, [5, 10, 25, 50, 75, 90, 95, 99])
    qdict = {f"p{k:02d}": round(float(v), 2) for k, v in zip([5, 10, 25, 50, 75, 90, 95, 99], qs)}
    acf_ax_mm = round(acf_fwhm(patch, 0) * mm_per_px, 3)
    acf_lat_mm = round(acf_fwhm(patch, 1) * mm_per_px, 3)

    sag = measure_bone_cortex_sagitta(sim_arr, raw_sector, mm_per_px, cap)
    max_sag_overall = max(max_sag_overall, float(sag["max_chord_sagitta_mm"]))

    probe_label = "convex" if is_convex else str((cap.get("probe_meta") or {}).get("kind") or case["probe"])
    results[cid] = {
        "group": grp,
        "probe": probe_label,
        "depth_mm": round(depth_mm, 1),
        "freq_mhz": round(float((cap.get("probe_meta") or {}).get("freq") or 0.0), 2),
        "sector_px": int(mask.sum()),
        "mm_per_px": round(mm_per_px, 5),
        "emd_hist32": round(emd, 2),
        "sim_quantiles": qdict,
        "ref_quantiles": gt["quantiles"],
        "delta_p05": round(qdict["p05"] - gt["quantiles"]["p05"], 2),
        "delta_p50": round(qdict["p50"] - gt["quantiles"]["p50"], 2),
        "delta_p95": round(qdict["p95"] - gt["quantiles"]["p95"], 2),
        "delta_p99": round(qdict["p99"] - gt["quantiles"]["p99"], 2),
        "sim_eq0_pct": round(eq0_pct, 3),
        "ref_eq0_pct": gt["eq0_pct"],
        "sim_skew": round(skew, 3),
        "ref_skew": gt["skew"],
        "sim_tvt": round(tvt, 3),
        "ref_tvt": gt["tvt"],
        "sim_hf_ratio": round(hf_ratio, 3),
        "ref_hf_ratio": gt["hf_ratio"],
        "sim_hv": round(hv, 3),
        "ref_hv": gt["hv"],
        "sim_acf_axial_mm": acf_ax_mm,
        "ref_acf_axial_mm": gt["acf_axial_fwhm_mm_est"],
        "sim_acf_lateral_mm": acf_lat_mm,
        "ref_acf_lateral_mm": gt["acf_lateral_fwhm_mm_est"],
        "cortical_sagitta": sag,
    }

    # Side-by-side contact sheet (Real Reference Left | Simulated SonoBody Right)
    ref_img_p = ref_dir / case["ref_file"]
    if ref_img_p.exists():
        ref_im = Image.open(ref_img_p).convert("RGB")
        sim_im = Image.open(cap["sim_png"]).convert("RGB")
        ys_box, xs_box = np.where(raw_sector)
        if ys_box.size >= 16 and xs_box.size >= 16:
            cx0 = max(0, int(xs_box.min()) - 8)
            cy0 = max(0, int(ys_box.min()) - 8)
            cx1 = min(sim_im.width, int(xs_box.max()) + 9)
            cy1 = min(sim_im.height, int(ys_box.max()) + 9)
            sim_im = sim_im.crop((cx0, cy0, cx1, cy1))
        target_h = 460
        ref_w = int(ref_im.width * (target_h / max(ref_im.height, 1)))
        sim_w = int(sim_im.width * (target_h / max(sim_im.height, 1)))
        ref_rs = ref_im.resize((ref_w, target_h), Image.Resampling.LANCZOS)
        sim_rs = sim_im.resize((sim_w, target_h), Image.Resampling.LANCZOS)
        pad = 12
        hdr = 42
        sheet = Image.new("RGB", (ref_w + sim_w + pad * 3, target_h + hdr + pad), (18, 20, 26))
        sheet.paste(ref_rs, (pad, hdr))
        sheet.paste(sim_rs, (pad * 2 + ref_w, hdr))
        dr = ImageDraw.Draw(sheet)
        dr.text(
            (pad, 10),
            f"REAL REF: {case['ref_file']}  (p50={gt['quantiles']['p50']:.0f}, eq0={gt['eq0_pct']:.1f}%, skew={gt['skew']:.2f}, hv={gt['hv']:.2f})",
            fill=(220, 230, 245),
        )
        dr.text(
            (pad * 2 + ref_w, 10),
            f"SIM ({meta['mode']}): {cid}  (EMD={emd:.1f}, p50={qdict['p50']:.0f}, eq0={eq0_pct:.1f}%, skew={skew:.2f}, hv={hv:.2f}, sag={sag['max_chord_sagitta_mm']:.3f}mm)",
            fill=(255, 208, 130),
        )
        sheet.save(out_dir / f"sheet_{cid}.png")

prev = json.loads(report_path.read_text()) if report_path.exists() else {}
payload = {
    "schemaVersion": "1.0.0",
    "mode": meta["mode"],
    "mean_emd_hist32": round(float(np.mean(emds)), 2),
    "max_chord_sagitta_mm": round(float(max_sag_overall), 4),
    "console_errors": meta["errors"],
    "cases": results,
}
if is_baseline:
    payload["baseline"] = {
        "mean_emd_hist32": payload["mean_emd_hist32"],
        "case_emds": {k: v["emd_hist32"] for k, v in results.items()},
    }
elif "baseline" in prev:
    payload["baseline"] = prev["baseline"]
    base_emd = max(float(prev["baseline"]["mean_emd_hist32"]), 1e-6)
    payload["emd_improvement_pct"] = round((base_emd - payload["mean_emd_hist32"]) / base_emd * 100.0, 2)

report_path.write_text(json.dumps(payload, indent=2) + "\n")
print(f"=== Fidelity Report ({meta['mode']}) ===")
print(f"Mean EMD(hist32): {payload['mean_emd_hist32']:.2f} | Max chord sagitta: {payload['max_chord_sagitta_mm']:.4f} mm | Errors: {len(meta['errors'])}")
if "emd_improvement_pct" in payload:
    print(f"EMD improvement vs baseline ({payload['baseline']['mean_emd_hist32']:.2f}): {payload['emd_improvement_pct']:+.1f}%")
for cid, r in results.items():
    sag = r["cortical_sagitta"]
    print(
        f"  {cid:14s} EMD={r['emd_hist32']:5.2f} "
        f"p05={r['sim_quantiles']['p05']:4.1f}({r['ref_quantiles']['p05']:4.1f}) "
        f"p50={r['sim_quantiles']['p50']:4.1f}({r['ref_quantiles']['p50']:4.1f}) "
        f"p95={r['sim_quantiles']['p95']:5.1f}({r['ref_quantiles']['p95']:5.1f}) "
        f"eq0={r['sim_eq0_pct']:4.1f}%({r['ref_eq0_pct']:4.1f}%) "
        f"skew={r['sim_skew']:4.2f} hv={r['sim_hv']:4.2f} hf={r['sim_hf_ratio']:5.3f} "
        f"sag={sag['max_chord_sagitta_mm']:.3f}mm ({sag['method']})"
    )
"""


def main() -> int:
    ap = argparse.ArgumentParser(description="SonoBody B-mode fidelity vs derived clinical reference targets.")
    ap.add_argument("--analysis-python", default="/home/antigravity/.venv-sp/bin/python")
    ap.add_argument("--dist-dir", default=str(DIST_DIR), help="Built dist directory (default: <repo>/dist)")
    ap.add_argument("--out-dir", required=True, help="Directory for PNG captures, contact sheets, and capture_meta.json")
    ap.add_argument("--seed", type=int, default=1337, help="Deterministic render seed (default: 1337)")
    ap.add_argument("--timeout-ms", type=int, default=90000, help="Playwright navigation/frame timeout in ms")
    ap.add_argument("--compound", choices=["off", "medium", "high"], default=None, help="Optional compounding override")
    ap.add_argument("--acoustics", choices=["v4", "v5"], default=None, help="Optional acoustics mode override")
    ap.add_argument("--skip-label-debug", action="store_true", help="Skip debugMode='label' bone-mask capture")
    ap.add_argument("--baseline", action="store_true")
    ap.add_argument("--enforce-gates", action="store_true")
    args = ap.parse_args()

    out_dir = pathlib.Path(args.out_dir).resolve()
    dist_dir = pathlib.Path(args.dist_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    mode_label = "baseline" if args.baseline else "current"
    meta = _capture_with_playwright(
        dist_dir=dist_dir,
        out_dir=out_dir,
        mode_label=mode_label,
        seed=args.seed,
        timeout_ms=args.timeout_ms,
        compound=args.compound,
        acoustics=args.acoustics,
        capture_labels=not args.skip_label_debug,
    )
    meta_path = out_dir / "capture_meta.json"
    meta_path.write_text(json.dumps(meta, indent=2) + "\n")

    res = subprocess.run(
        [
            args.analysis_python,
            "-c",
            _ANALYSIS_CODE,
            str(meta_path),
            str(TARGETS_PATH),
            str(REF_DIR),
            str(out_dir),
            str(REPORT_PATH),
            "1" if args.baseline else "0",
            json.dumps(CASES),
        ],
        check=False,
    )
    if res.returncode != 0:
        return res.returncode

    rep = json.loads(REPORT_PATH.read_text())
    if meta["errors"]:
        print(f"WARN: {len(meta['errors'])} console/page errors captured")
    if args.enforce_gates:
        ok = True
        if rep["mean_emd_hist32"] > 6.0:
            print(f"FAIL: mean_emd_hist32={rep['mean_emd_hist32']:.2f} > 6.0")
            ok = False
        if rep["max_chord_sagitta_mm"] > 0.15:
            print(f"FAIL: max_chord_sagitta_mm={rep['max_chord_sagitta_mm']:.4f} > 0.15")
            ok = False
        if "emd_improvement_pct" in rep and rep["emd_improvement_pct"] < 65.0:
            print(f"FAIL: emd_improvement_pct={rep['emd_improvement_pct']:.1f}% < 65.0%")
            ok = False
        for cid, r in rep["cases"].items():
            if r["emd_hist32"] > 8.0:
                print(f"FAIL: {cid} emd_hist32={r['emd_hist32']:.2f} > 8.0")
                ok = False
            if r["sim_eq0_pct"] > 2.0:
                print(f"FAIL: {cid} eq0_pct={r['sim_eq0_pct']:.2f}% > 2.0%")
                ok = False
            if r["sim_tvt"] > 2.35:
                print(f"FAIL: {cid} tvt={r['sim_tvt']:.3f} > 2.35")
                ok = False
            if r["sim_hf_ratio"] < 0.19:
                print(f"FAIL: {cid} hf_ratio={r['sim_hf_ratio']:.3f} < 0.19")
                ok = False
            if r["probe"] == "linear" and not (1.60 <= r["sim_hv"] <= 3.15):
                print(f"FAIL: {cid} linear hv={r['sim_hv']:.3f} outside [1.60, 3.15]")
                ok = False
        return 0 if ok else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
