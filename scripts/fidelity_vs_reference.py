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
        "preset": "fem",
        "probe": "linear",
        "depth_mm": 42.0,
        "side": "right",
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

# All 9 deduplicated clinical scans scored against the 6 unique live browser captures.
# `primary_6case` marks the 6 individual scans corresponding to the legacy 6-case suite.
SCAN_PAIRS: list[dict[str, Any]] = [
    {"scan_id": "isb_1", "capture_id": "isb", "group": "isb", "ref_file": "isb_1.png", "primary_6case": True, "multi_panel": False},
    {"scan_id": "isb_2", "capture_id": "isb", "group": "isb", "ref_file": "isb_2.png", "primary_6case": False, "multi_panel": True},
    {"scan_id": "isb_3", "capture_id": "isb", "group": "isb", "ref_file": "isb_3.png", "primary_6case": False, "multi_panel": False},
    {"scan_id": "scb_1", "capture_id": "scb", "group": "scb", "ref_file": "scb_1.png", "primary_6case": True, "multi_panel": False},
    {"scan_id": "ijv_cca_1", "capture_id": "neck_ijv_cca", "group": "neck_ijv_cca", "ref_file": "ijv_cca_1.png", "primary_6case": True, "multi_panel": False},
    {"scan_id": "peng_conv_1", "capture_id": "peng_conv", "group": "peng_conv", "ref_file": "peng_conv_1.png", "primary_6case": True, "multi_panel": False},
    {"scan_id": "peng_conv_2", "capture_id": "peng_conv", "group": "peng_conv", "ref_file": "peng_conv_2.png", "primary_6case": False, "multi_panel": True},
    {"scan_id": "peng_lin_1", "capture_id": "peng_lin", "group": "peng_lin", "ref_file": "peng_lin_1.png", "primary_6case": True, "multi_panel": False},
    {"scan_id": "ficb_lin_1", "capture_id": "ficb_lin", "group": "ficb_lin", "ref_file": "ficb_lin_1.png", "primary_6case": True, "multi_panel": False},
]


def _ensure_us_references() -> None:
    """Auto-invoke scripts/fetch_us_references.py if any of the 9 PNGs or manifest is missing."""
    required = [p["ref_file"] for p in SCAN_PAIRS] + ["manifest.json"]
    missing = [name for name in required if not (REF_DIR / name).is_file()]
    if not missing:
        return
    fetch_script = ROOT / "scripts" / "fetch_us_references.py"
    if not fetch_script.is_file():
        raise FileNotFoundError(f"Missing reference files {missing} and {fetch_script} not found.")
    print(f"[refs] Missing {missing}; invoking {fetch_script.name}...")
    res = subprocess.run([sys.executable, str(fetch_script)], check=False)
    if res.returncode != 0:
        raise RuntimeError(f"fetch_us_references.py failed with exit code {res.returncode}")
    still_missing = [name for name in required if not (REF_DIR / name).is_file()]
    if still_missing:
        raise FileNotFoundError(f"Reference files still missing after fetch: {still_missing}")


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
emds_group = []
scan_results = {}
emds_9scan = []
emds_6case = []
max_sag_overall = 0.0
max_eq0_overall = 0.0
capture_metrics = {}
active_modes = set()

manifest_path = ref_dir / "manifest.json"
if not manifest_path.is_file():
    raise FileNotFoundError(f"Missing manifest.json in {ref_dir}")
manifest = json.loads(manifest_path.read_text())
manifest_by_file = {entry["file"]: entry for entry in manifest.get("scans", [])}

if scripts_dir_str not in sys.path:
    sys.path.insert(0, scripts_dir_str)
from extract_us_reference_targets import SCAN_SPECS, extract_scan_stats  # noqa: E402

# 1) Measure each of the 6 unique live WebGL2 captures once
for case in cases:
    cid = case["id"]
    cap = meta["captures"][cid]
    ac_mode = (cap.get("pre_clean_info") or {}).get("acousticsMode")
    if ac_mode:
        active_modes.add(str(ac_mode))

    sim_arr = np.asarray(Image.open(cap["sim_png"]).convert("L"), dtype=np.float32)
    h, w = sim_arr.shape

    mask, raw_sector, mm_per_px, is_convex, depth_mm, s_grid, t_grid = build_sector_mask(h, w, cap, case)
    vals = sim_arr[mask]
    if vals.size < 256:
        raise RuntimeError(f"Insufficient active-sector US pixels for {cid}: {vals.size}")

    hist, _ = np.histogram(vals, bins=32, range=(0.0, 256.0), density=False)
    hist_n = hist.astype(np.float64) / max(float(hist.sum()), 1.0)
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
    snr = float(m_v / s_v)
    skew = float(np.mean(((vals - m_v) / s_v) ** 3))
    eq0_pct = float(np.mean(vals <= 2.0) * 100.0)
    qs = np.percentile(vals, [5, 10, 25, 50, 75, 90, 95, 99])
    qdict = {f"p{k:02d}": round(float(v), 2) for k, v in zip([5, 10, 25, 50, 75, 90, 95, 99], qs)}
    acf_ax_mm = round(acf_fwhm(patch, 0) * mm_per_px, 3)
    acf_lat_mm = round(acf_fwhm(patch, 1) * mm_per_px, 3)

    sag = measure_bone_cortex_sagitta(sim_arr, raw_sector, mm_per_px, cap)
    max_sag_overall = max(max_sag_overall, float(sag["max_chord_sagitta_mm"]))
    max_eq0_overall = max(max_eq0_overall, eq0_pct)
    probe_label = "convex" if is_convex else str((cap.get("probe_meta") or {}).get("kind") or case["probe"])

    capture_metrics[cid] = {
        "cap": cap,
        "raw_sector": raw_sector,
        "hist_n": hist_n,
        "probe": probe_label,
        "depth_mm": round(depth_mm, 1),
        "freq_mhz": round(float((cap.get("probe_meta") or {}).get("freq") or 0.0), 2),
        "sector_px": int(mask.sum()),
        "mm_per_px": round(mm_per_px, 5),
        "sim_quantiles": qdict,
        "sim_mean": round(m_v, 2),
        "sim_std": round(float(vals.std()), 2),
        "sim_snr": round(snr, 3),
        "sim_eq0_pct": round(eq0_pct, 3),
        "sim_skew": round(skew, 3),
        "sim_tvt": round(tvt, 3),
        "sim_hf_ratio": round(hf_ratio, 3),
        "sim_hv": round(hv, 3),
        "sim_acf_axial_mm": acf_ax_mm,
        "sim_acf_lateral_mm": acf_lat_mm,
        "cortical_sagitta": sag,
    }

centers = np.linspace(4.0, 252.0, 32)

# 2) Legacy 6-group comparison (exact continuity with baseline=19.81 and v62=11.05)
for case in cases:
    cid = case["id"]
    grp = case["group"]
    gt = targets["groupTargets"][grp]
    cm = capture_metrics[cid]
    ref_hist = np.array(gt["hist32"], dtype=np.float64)
    emd = float(wasserstein_distance(centers, centers, u_weights=cm["hist_n"], v_weights=ref_hist))
    emds_group.append(emd)
    qdict = cm["sim_quantiles"]
    results[cid] = {
        "group": grp,
        "probe": cm["probe"],
        "depth_mm": cm["depth_mm"],
        "freq_mhz": cm["freq_mhz"],
        "sector_px": cm["sector_px"],
        "mm_per_px": cm["mm_per_px"],
        "emd_hist32": round(emd, 2),
        "sim_quantiles": qdict,
        "ref_quantiles": gt["quantiles"],
        "delta_p05": round(qdict["p05"] - gt["quantiles"]["p05"], 2),
        "delta_p50": round(qdict["p50"] - gt["quantiles"]["p50"], 2),
        "delta_p95": round(qdict["p95"] - gt["quantiles"]["p95"], 2),
        "delta_p99": round(qdict["p99"] - gt["quantiles"]["p99"], 2),
        "sim_snr": cm["sim_snr"],
        "ref_snr": gt["snr"],
        "sim_eq0_pct": cm["sim_eq0_pct"],
        "ref_eq0_pct": gt["eq0_pct"],
        "sim_skew": cm["sim_skew"],
        "ref_skew": gt["skew"],
        "sim_tvt": cm["sim_tvt"],
        "ref_tvt": gt["tvt"],
        "sim_hf_ratio": cm["sim_hf_ratio"],
        "ref_hf_ratio": gt["hf_ratio"],
        "sim_hv": cm["sim_hv"],
        "ref_hv": gt["hv"],
        "sim_acf_axial_mm": cm["sim_acf_axial_mm"],
        "ref_acf_axial_mm": gt["acf_axial_fwhm_mm_est"],
        "sim_acf_lateral_mm": cm["sim_acf_lateral_mm"],
        "ref_acf_lateral_mm": gt["acf_lateral_fwhm_mm_est"],
        "cortical_sagitta": cm["cortical_sagitta"],
    }

# 3) All 9 individual clinical PNG comparisons computed directly from .cache/us_reference/*.png
for pair in scan_pairs:
    sid = pair["scan_id"]
    cid = pair["capture_id"]
    grp = pair["group"]
    ref_file = pair["ref_file"]
    ref_img_p = ref_dir / ref_file
    if not ref_img_p.is_file():
        raise FileNotFoundError(f"Missing reference scan PNG: {ref_img_p}")
    mentry = manifest_by_file.get(ref_file)
    if mentry is None:
        raise KeyError(f"{ref_file} missing from {manifest_path}")
    ref_raw_im = Image.open(ref_img_p)
    rw, rh = ref_raw_im.size
    if rw != int(mentry["width"]) or rh != int(mentry["height"]):
        raise RuntimeError(
            f"{ref_file} dimensions {rw}x{rh} != manifest {mentry['width']}x{mentry['height']}"
        )

    spec = dict(SCAN_SPECS[ref_file])
    spec["probe_kind"] = str(mentry["probe_kind"])
    ref_stats = extract_scan_stats(ref_img_p, spec)

    cm = capture_metrics[cid]
    ref_hist = np.array(ref_stats["hist32"], dtype=np.float64)
    emd = float(wasserstein_distance(centers, centers, u_weights=cm["hist_n"], v_weights=ref_hist))
    emds_9scan.append(emd)
    if pair["primary_6case"]:
        emds_6case.append(emd)

    qdict = cm["sim_quantiles"]
    rq = ref_stats["quantiles"]
    scan_results[sid] = {
        "ref_file": ref_file,
        "capture_id": cid,
        "group": grp,
        "primary_6case": bool(pair["primary_6case"]),
        "multi_panel": bool(pair["multi_panel"]),
        "ref_image_size": [rw, rh],
        "ref_crop_px": ref_stats["crop_px"],
        "ref_probe_kind": str(mentry["probe_kind"]),
        "probe": cm["probe"],
        "depth_mm": cm["depth_mm"],
        "freq_mhz": cm["freq_mhz"],
        "sector_px": cm["sector_px"],
        "mm_per_px": cm["mm_per_px"],
        "emd_hist32": round(emd, 2),
        "sim_quantiles": qdict,
        "ref_quantiles": rq,
        "delta_p05": round(qdict["p05"] - rq["p05"], 2),
        "delta_p50": round(qdict["p50"] - rq["p50"], 2),
        "delta_p95": round(qdict["p95"] - rq["p95"], 2),
        "delta_p99": round(qdict["p99"] - rq["p99"], 2),
        "sim_snr": cm["sim_snr"],
        "ref_snr": ref_stats["snr"],
        "sim_eq0_pct": cm["sim_eq0_pct"],
        "ref_eq0_pct": ref_stats["eq0_pct"],
        "sim_skew": cm["sim_skew"],
        "ref_skew": ref_stats["skew"],
        "sim_tvt": cm["sim_tvt"],
        "ref_tvt": ref_stats["tvt"],
        "sim_hf_ratio": cm["sim_hf_ratio"],
        "ref_hf_ratio": ref_stats["hf_ratio"],
        "sim_hv": cm["sim_hv"],
        "ref_hv": ref_stats["hv"],
        "sim_acf_axial_mm": cm["sim_acf_axial_mm"],
        "ref_acf_axial_mm": ref_stats["acf_axial_fwhm_mm_est"],
        "sim_acf_lateral_mm": cm["sim_acf_lateral_mm"],
        "ref_acf_lateral_mm": ref_stats["acf_lateral_fwhm_mm_est"],
        "cortical_sagitta": cm["cortical_sagitta"],
    }

    # Side-by-side contact sheet (Real Reference Left | Simulated SonoBody Right)
    ref_im = ref_raw_im.convert("RGB")
    if pair["multi_panel"]:
        rx0, ry0, rx1, ry1 = ref_stats["crop_px"]
        ref_im = ref_im.crop((rx0, ry0, rx1, ry1))
    sim_im = Image.open(cm["cap"]["sim_png"]).convert("RGB")
    ys_box, xs_box = np.where(cm["raw_sector"])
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
    crop_tag = " [Panel A]" if pair["multi_panel"] else ""
    dr.text(
        (pad, 10),
        f"REAL REF: {ref_file}{crop_tag}  (p50={rq['p50']:.0f}, eq0={ref_stats['eq0_pct']:.1f}%, skew={ref_stats['skew']:.2f}, hv={ref_stats['hv']:.2f})",
        fill=(220, 230, 245),
    )
    dr.text(
        (pad * 2 + ref_w, 10),
        f"SIM ({meta['acoustics'] or sorted(active_modes)[0] if active_modes else meta['mode']}): {cid}  (EMD={emd:.1f}, p50={qdict['p50']:.0f}, eq0={cm['sim_eq0_pct']:.1f}%, skew={cm['sim_skew']:.2f}, hv={cm['sim_hv']:.2f}, sag={cm['cortical_sagitta']['max_chord_sagitta_mm']:.3f}mm)",
        fill=(255, 208, 130),
    )
    sheet.save(out_dir / f"sheet_{sid}.png")

prev = json.loads(report_path.read_text()) if report_path.exists() else {}
if "baseline" not in prev and default_report_path.exists():
    def_prev = json.loads(default_report_path.read_text())
    if "baseline" in def_prev:
        prev = def_prev

mean_group = round(float(np.mean(emds_group)), 2)
mean_6case = round(float(np.mean(emds_6case)), 2)
mean_9scan = round(float(np.mean(emds_9scan)), 2)

payload = {
    "schemaVersion": "1.1.0",
    "mode": meta["mode"],
    "acoustics_requested": meta["acoustics"],
    "acoustics_active": sorted(active_modes),
    "mean_emd_hist32": mean_group,
    "mean_emd_hist32_6group": mean_group,
    "mean_emd_hist32_6case": mean_6case,
    "mean_emd_hist32_9scan": mean_9scan,
    "max_chord_sagitta_mm": round(float(max_sag_overall), 4),
    "max_eq0_pct": round(float(max_eq0_overall), 3),
    "console_errors": meta["errors"],
    "cases": results,
    "scans": scan_results,
}
if is_baseline:
    payload["baseline"] = {
        "mean_emd_hist32": mean_group,
        "case_emds": {k: v["emd_hist32"] for k, v in results.items()},
    }
elif "baseline" in prev:
    payload["baseline"] = prev["baseline"]
    base_emd = max(float(prev["baseline"]["mean_emd_hist32"]), 1e-6)
    payload["emd_improvement_pct"] = round((base_emd - mean_group) / base_emd * 100.0, 2)
    payload["emd_6case_improvement_pct"] = round((base_emd - mean_6case) / base_emd * 100.0, 2)
    payload["emd_9scan_improvement_pct"] = round((base_emd - mean_9scan) / base_emd * 100.0, 2)

report_path.parent.mkdir(parents=True, exist_ok=True)
report_path.write_text(json.dumps(payload, indent=2) + "\n")
print(f"=== Fidelity Report ({meta['mode']} | acoustics={payload['acoustics_active']}) ===")
print(
    f"EMD 6-group={mean_group:.2f} | 6-case={mean_6case:.2f} | 9-scan={mean_9scan:.2f} | "
    f"Max sag={payload['max_chord_sagitta_mm']:.4f} mm | Max eq0={payload['max_eq0_pct']:.3f}% | Errors={len(meta['errors'])}"
)
if "emd_improvement_pct" in payload:
    print(
        f"EMD improvement vs baseline ({payload['baseline']['mean_emd_hist32']:.2f}): "
        f"6-group={payload['emd_improvement_pct']:+.2f}% | 6-case={payload['emd_6case_improvement_pct']:+.2f}% | 9-scan={payload['emd_9scan_improvement_pct']:+.2f}%"
    )
print("-- 9 Individual Clinical Scans --")
for sid, r in scan_results.items():
    sag = r["cortical_sagitta"]
    pflag = "*" if r["primary_6case"] else " "
    print(
        f" {pflag}{sid:12s} EMD={r['emd_hist32']:5.2f} "
        f"p05={r['sim_quantiles']['p05']:4.1f}({r['ref_quantiles']['p05']:4.1f}) "
        f"p50={r['sim_quantiles']['p50']:4.1f}({r['ref_quantiles']['p50']:4.1f}) "
        f"p95={r['sim_quantiles']['p95']:5.1f}({r['ref_quantiles']['p95']:5.1f}) "
        f"eq0={r['sim_eq0_pct']:4.2f}%({r['ref_eq0_pct']:4.1f}%) "
        f"snr={r['sim_snr']:4.2f}({r['ref_snr']:4.2f}) skew={r['sim_skew']:4.2f}({r['ref_skew']:4.2f}) "
        f"hv={r['sim_hv']:4.2f}({r['ref_hv']:4.2f}) sag={sag['max_chord_sagitta_mm']:.3f}mm"
    )
"""


def main() -> int:
    ap = argparse.ArgumentParser(description="SonoBody B-mode fidelity vs derived clinical reference targets.")
    ap.add_argument("--analysis-python", default="/home/antigravity/.venv-sp/bin/python")
    ap.add_argument("--dist-dir", default=str(DIST_DIR), help="Built dist directory (default: <repo>/dist)")
    ap.add_argument("--out-dir", required=True, help="Directory for PNG captures, contact sheets, and capture_meta.json")
    ap.add_argument("--report-path", default=str(REPORT_PATH), help="Output JSON report path (default: pipeline/fidelity_report.json)")
    ap.add_argument("--seed", type=int, default=1337, help="Deterministic render seed (default: 1337)")
    ap.add_argument("--timeout-ms", type=int, default=90000, help="Playwright navigation/frame timeout in ms")
    ap.add_argument("--compound", choices=["off", "medium", "high"], default=None, help="Optional compounding override")
    ap.add_argument("--acoustics", choices=["v4", "v5", "hybrid", "iq"], default=None, help="Optional acoustics mode override")
    ap.add_argument("--skip-label-debug", action="store_true", help="Skip debugMode='label' bone-mask capture")
    ap.add_argument("--baseline", action="store_true")
    ap.add_argument("--enforce-gates", action="store_true")
    args = ap.parse_args()

    _ensure_us_references()

    out_dir = pathlib.Path(args.out_dir).resolve()
    dist_dir = pathlib.Path(args.dist_dir).resolve()
    report_path = pathlib.Path(args.report_path).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    mode_label = "baseline" if args.baseline else (args.acoustics or "current")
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
            _ANALYSIS_CODE.replace(
                "cases = json.loads(sys.argv[7])",
                "cases = json.loads(sys.argv[7])\nscan_pairs = json.loads(sys.argv[8])\nscripts_dir_str = sys.argv[9]\ndefault_report_path = pathlib.Path(sys.argv[10])",
            ),
            str(meta_path),
            str(TARGETS_PATH),
            str(REF_DIR),
            str(out_dir),
            str(report_path),
            "1" if args.baseline else "0",
            json.dumps(CASES),
            json.dumps(SCAN_PAIRS),
            str(ROOT / "scripts"),
            str(REPORT_PATH),
        ],
        check=False,
    )
    if res.returncode != 0:
        return res.returncode

    rep = json.loads(report_path.read_text())
    if meta["errors"]:
        print(f"WARN: {len(meta['errors'])} console/page errors captured")
    if args.enforce_gates:
        ok = True
        if meta["errors"]:
            print(f"FAIL: {len(meta['errors'])} console/page errors captured")
            ok = False
        if rep["max_chord_sagitta_mm"] > 0.20:
            print(f"FAIL: max_chord_sagitta_mm={rep['max_chord_sagitta_mm']:.4f} > 0.20")
            ok = False
        if "emd_improvement_pct" in rep and rep["emd_improvement_pct"] < 40.0:
            print(f"FAIL: emd_improvement_pct={rep['emd_improvement_pct']:.1f}% < 40.0%")
            ok = False
        for cid, r in rep["cases"].items():
            if r["sim_eq0_pct"] > 2.0:
                print(f"FAIL: {cid} eq0_pct={r['sim_eq0_pct']:.2f}% > 2.0%")
                ok = False
        for sid, r in rep.get("scans", {}).items():
            if r["sim_eq0_pct"] > 2.0:
                print(f"FAIL: scan {sid} eq0_pct={r['sim_eq0_pct']:.2f}% > 2.0%")
                ok = False
        return 0 if ok else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
