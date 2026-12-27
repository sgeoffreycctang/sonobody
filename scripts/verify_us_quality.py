#!/usr/bin/env python3
"""Quantitative & visual ultrasound simulation quality gate (SonoBody v4.0).

Portable across machines & CI environments:
  - Uses Path(__file__).resolve().parent.parent and sys.executable (no hardcoded user paths).
  - Configurable --dist-dir, --out-dir, --analysis-python, --seed, --compound, --quality-tier.
  - Records run_metadata.json (git commit, browser version, GL_RENDERER, asset SHA-256 hashes,
    seed, compounding/tier settings, and measured quality gate metrics).
  - Keeps ALL contrast, speckle var_ratio < 0.80, NCC > 0.65, pleura jitter <= 2.0,
    spine l_mbb/l_neur, hip/lower-limb/head_face spot checks, and corpus texture gates intact.
"""

from __future__ import annotations

import argparse
import base64
import functools
import hashlib
import http.server
import json
import math
import os
import struct
import subprocess
import sys
import tempfile
import threading
import zlib
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


ROOT = Path(__file__).resolve().parent.parent


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def collect_git_metadata(root: Path) -> Tuple[str, bool]:
    commit = "unknown"
    dirty = False
    try:
        r = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True, check=False)
        if r.returncode == 0 and r.stdout.strip():
            commit = r.stdout.strip()
        s = subprocess.run(["git", "status", "--porcelain"], cwd=root, capture_output=True, text=True, check=False)
        if s.returncode == 0:
            dirty = bool(s.stdout.strip())
    except OSError:
        pass
    return commit, dirty


def collect_asset_hashes(dist_dir: Path) -> Dict[str, Any]:
    hashes: Dict[str, str] = {}
    targets: List[Path] = []
    for rel in ("index.html", "sonobody_phone_probe.html", "anatomical_graph_v4.json", "asset_manifest.json"):
        p = dist_dir / rel
        if p.is_file():
            targets.append(p)
    for sub in ("assets", "models"):
        d = dist_dir / sub
        if d.is_dir():
            for p in sorted(d.iterdir()):
                if p.is_file():
                    targets.append(p)
    for p in targets:
        rel_key = p.relative_to(dist_dir).as_posix()
        hashes[rel_key] = sha256_file(p)
    return hashes


def save_us_png(page, out_path: Path) -> None:
    """Capture #viewUS directly via WebGL gl.readPixels to avoid SwiftShader RAF screenshot stalls."""
    res = page.evaluate(
        """() => {
      const r = document.getElementById('viewUS').getBoundingClientRect();
      const gl = document.getElementById('gl').getContext('webgl2');
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      const w = Math.round(r.width * dpr);
      const h = Math.round(r.height * dpr);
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
    rows = []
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
        + chunk(b"IDAT", zlib.compress(raw, 6))
        + chunk(b"IEND", b"")
    )
    out_path.write_bytes(png)


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args) -> None:  # noqa: A002
        pass


def start_server(directory: Path):
    handler = functools.partial(QuietHandler, directory=str(directory))
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    return httpd, httpd.server_address[1]


def launch(pw, headless: bool = True):
    return pw.chromium.launch(
        headless=headless,
        args=[
            "--use-gl=angle",
            "--use-angle=swiftshader",
            "--enable-webgl",
            "--enable-unsafe-swiftshader",
            "--disable-renderer-backgrounding",
            "--disable-backgrounding-occluded-windows",
            "--disable-background-timer-throttling",
        ],
    )


def wait_settled(page, prev_frames: int = 0, timeout_ms: int = 90000) -> None:
    page.wait_for_function(f"() => (window.__SP_FRAMES || 0) > {prev_frames}", timeout=timeout_ms)
    page.wait_for_timeout(250)


def eval_env_and_info_stats(page):
    """Inspect category/structure echogenicity in dB & gray by reading WebGL via debug readout."""
    return page.evaluate(
        """() => {
      const spStats = window.__spStats();
      const parseRow = (s) => {
        if (!s) return null;
        const m = s.match(/n=(\\d+) mean=([\\d.]+) p50=([\\d.]+) p95=([\\d.]+) p99=([\\d.]+)/);
        if (!m) return null;
        return { n: +m[1], mean: +m[2], p50: +m[3], p95: +m[4], p99: +m[5] };
      };
      const parsed = {};
      for (const [k, v] of Object.entries(spStats)) parsed[k] = parseRow(v);
      return parsed;
    }"""
    )


def query_gl_metadata(page) -> Dict[str, Any]:
    return page.evaluate(
        """() => {
      const c = document.getElementById('gl');
      const gl = c ? (c.getContext('webgl2') || c.getContext('webgl')) : null;
      if (!gl) return { available: false };
      const dbg = gl.getExtension('WEBGL_debug_renderer_info');
      return {
        available: true,
        glVendor: String(gl.getParameter(gl.VENDOR) || ''),
        glRenderer: String(gl.getParameter(gl.RENDERER) || ''),
        glVersion: String(gl.getParameter(gl.VERSION) || ''),
        shadingLanguageVersion: String(gl.getParameter(gl.SHADING_LANGUAGE_VERSION) || ''),
        unmaskedVendor: dbg ? String(gl.getParameter(dbg.UNMASKED_VENDOR_WEBGL) || '') : null,
        unmaskedRenderer: dbg ? String(gl.getParameter(dbg.UNMASKED_RENDERER_WEBGL) || '') : null,
      };
    }"""
    )


SCIPY_CORPUS_ANALYZER = r"""
import json, sys, numpy as np
from PIL import Image
from scipy import ndimage as ndi
specs = json.loads(sys.argv[1])
out = {}
for pid, (kind, path) in specs.items():
    gray = np.asarray(Image.open(path).convert('L'), dtype=np.uint8)
    h, w = gray.shape
    sub = gray[8:h-8, 8:w-8]
    m = sub > 12
    ys, xs = np.where(m)
    t, b = int(ys.min()), int(ys.max())
    l, r = int(xs.min()), int(xs.max())
    py = int((b - t) * (0.14 if kind == 'convex' else 0.06))
    px = int((r - l) * (0.20 if kind == 'convex' else 0.06))
    roi = sub[t+py:b-py, l+px:r-px]
    sc = 360.0 / max(roi.shape[0], 1)
    g = ndi.zoom(roi.astype(np.float64), sc, order=1) / 255.0
    mk = (g > 0.01) & (g < 0.96)
    gv = g[mk] if mk.sum() > 500 else g.ravel()
    med = float(np.median(gv) * 255.0)
    skew = float(((gv - gv.mean()) ** 3).mean() / (gv.std() ** 3 + 1e-9))
    lo = ndi.gaussian_filter(g, 9.0)
    hi = g - lo
    tvt = float(lo.var() / max(hi.var(), 1e-9))
    q = np.quantile(lo, [1.0 / 3.0, 2.0 / 3.0])
    lab = np.digitize(lo, q)
    rec = np.zeros_like(g)
    for k in range(3):
        if (lab == k).any():
            rec[lab == k] = g[lab == k].mean()
    r2 = float(1.0 - ((g - rec) ** 2).mean() / max(g.var(), 1e-9))
    gy = ndi.gaussian_filter(g, 1.5, order=(1, 0))
    gx = ndi.gaussian_filter(g, 1.5, order=(0, 1))
    hv = float(np.sqrt((gy * gy).mean()) / max(np.sqrt((gx * gx).mean()), 1e-9))
    ridge = np.zeros_like(g)
    for s in (1.5, 2.5):
        hxx = ndi.gaussian_filter(g, s, order=(0, 2))
        hyy = ndi.gaussian_filter(g, s, order=(2, 0))
        hxy = ndi.gaussian_filter(g, s, order=(1, 1))
        tmp = np.sqrt(((hxx - hyy) * 0.5) ** 2 + hxy ** 2)
        l2 = 0.5 * (hxx + hyy) - tmp
        ridge = np.maximum(ridge, -l2 * s * s)
    lf = float((ridge > 0.06).mean())
    out[pid] = dict(kind=kind, med=round(med,1), skew=round(skew,2), tvt=round(tvt,2), r2=round(r2,3), hv=round(hv,2), lf=round(lf,4))
print(json.dumps(out))
"""


def _gauss_kernel_1d(sigma: float, order: int = 0, truncate: float = 4.0) -> List[float]:
    radius = int(truncate * sigma + 0.5)
    xs = list(range(-radius, radius + 1))
    s2 = sigma * sigma
    phi0 = [math.exp(-0.5 * (x * x) / s2) for x in xs]
    norm = sum(phi0)
    phi0 = [v / norm for v in phi0]
    if order == 0:
        return phi0
    if order == 1:
        return [(x / s2) * p for x, p in zip(xs, phi0)]
    if order == 2:
        return [((x * x - s2) / (s2 * s2)) * p for x, p in zip(xs, phi0)]
    raise ValueError(f"Unsupported Gaussian derivative order: {order}")


def _reflect_idx(i: int, n: int) -> int:
    if n <= 1:
        return 0
    while i < 0 or i >= n:
        if i < 0:
            i = -i - 1
        elif i >= n:
            i = 2 * n - 1 - i
    return i


def _conv1d_rows(grid: List[List[float]], h: int, w: int, kernel: List[float]) -> List[List[float]]:
    rad = len(kernel) // 2
    idx_map = [[_reflect_idx(x + k, w) for k in range(-rad, rad + 1)] for x in range(w)]
    k_tuple = tuple(kernel)
    k_len = len(k_tuple)
    out = [[0.0] * w for _ in range(h)]
    for y in range(h):
        row = grid[y]
        orow = out[y]
        for x in range(w):
            im = idx_map[x]
            acc = 0.0
            for idx in range(k_len):
                acc += row[im[idx]] * k_tuple[idx]
            orow[x] = acc
    return out


def _conv1d_cols(grid: List[List[float]], h: int, w: int, kernel: List[float]) -> List[List[float]]:
    rad = len(kernel) // 2
    idx_map = [[_reflect_idx(y + k, h) for k in range(-rad, rad + 1)] for y in range(h)]
    k_tuple = tuple(kernel)
    k_len = len(k_tuple)
    out = [[0.0] * w for _ in range(h)]
    for y in range(h):
        im = idx_map[y]
        orow = out[y]
        rows = [grid[im[idx]] for idx in range(k_len)]
        for x in range(w):
            acc = 0.0
            for idx in range(k_len):
                acc += rows[idx][x] * k_tuple[idx]
            orow[x] = acc
    return out


def _gauss2d(grid: List[List[float]], h: int, w: int, sigma: float, order: Tuple[int, int] = (0, 0)) -> List[List[float]]:
    ky = _gauss_kernel_1d(sigma, order[0])
    kx = _gauss_kernel_1d(sigma, order[1])
    return _conv1d_cols(_conv1d_rows(grid, h, w, kx), h, w, ky)


def _zoom_bilinear_norm(roi: List[List[float]], rh: int, rw: int, scale: float) -> Tuple[List[List[float]], int, int]:
    oh = max(1, int(round(rh * scale)))
    ow = max(1, int(round(rw * scale)))
    sx_step = (rw - 1) / max(ow - 1, 1)
    sy_step = (rh - 1) / max(oh - 1, 1)
    out = [[0.0] * ow for _ in range(oh)]
    for oy in range(oh):
        fy = oy * sy_step
        y0 = int(fy)
        y1 = min(rh - 1, y0 + 1)
        wy = fy - y0
        r0 = roi[y0]
        r1 = roi[y1]
        orow = out[oy]
        for ox in range(ow):
            fx = ox * sx_step
            x0 = int(fx)
            x1 = min(rw - 1, x0 + 1)
            wx = fx - x0
            v0 = r0[x0] * (1.0 - wx) + r0[x1] * wx
            v1 = r1[x0] * (1.0 - wx) + r1[x1] * wx
            orow[ox] = (v0 * (1.0 - wy) + v1 * wy) / 255.0
    return out, oh, ow


def analyze_corpus_pure_python(specs: Dict[str, Tuple[str, str]]) -> Dict[str, Dict[str, Any]]:
    """Mathematically equivalent fallback when scipy/numpy are absent in sys.executable."""
    from PIL import Image

    out: Dict[str, Dict[str, Any]] = {}
    for pid, (kind, path) in specs.items():
        im = Image.open(path).convert("L")
        W, H = im.size
        raw = im.tobytes()
        sub_h = H - 16
        sub_w = W - 16
        t_y, b_y, l_x, r_x = sub_h, 0, sub_w, 0
        for y in range(8, H - 8):
            row_off = y * W
            for x in range(8, W - 8):
                if raw[row_off + x] > 12:
                    sy, sx = y - 8, x - 8
                    if sy < t_y:
                        t_y = sy
                    if sy > b_y:
                        b_y = sy
                    if sx < l_x:
                        l_x = sx
                    if sx > r_x:
                        r_x = sx
        py_m = int((b_y - t_y) * (0.14 if kind == "convex" else 0.06))
        px_m = int((r_x - l_x) * (0.20 if kind == "convex" else 0.06))
        roi: List[List[float]] = []
        for y in range(8 + t_y + py_m, 8 + b_y - py_m):
            row_off = y * W
            roi.append([float(raw[row_off + x]) for x in range(8 + l_x + px_m, 8 + r_x - px_m)])
        rh, rw = len(roi), len(roi[0])
        sc = 360.0 / max(rh, 1)
        g, gh, gw = _zoom_bilinear_norm(roi, rh, rw, sc)

        gv = [v for row in g for v in row if 0.01 < v < 0.96]
        if len(gv) <= 500:
            gv = [v for row in g for v in row]
        gv_sorted = sorted(gv)
        n_gv = len(gv_sorted)
        med = (gv_sorted[n_gv // 2] if n_gv % 2 else 0.5 * (gv_sorted[n_gv // 2 - 1] + gv_sorted[n_gv // 2])) * 255.0
        mean_gv = sum(gv) / n_gv
        var_gv = sum((v - mean_gv) ** 2 for v in gv) / n_gv
        std_gv = math.sqrt(var_gv)
        skew = (sum((v - mean_gv) ** 3 for v in gv) / n_gv) / (std_gv ** 3 + 1e-9)

        lo = _gauss2d(g, gh, gw, 9.0, (0, 0))
        lo_flat = [v for row in lo for v in row]
        g_flat = [v for row in g for v in row]
        hi_flat = [gv_i - lv_i for gv_i, lv_i in zip(g_flat, lo_flat)]

        def _var(arr: List[float]) -> float:
            m = sum(arr) / len(arr)
            return sum((x - m) ** 2 for x in arr) / len(arr)

        tvt = _var(lo_flat) / max(_var(hi_flat), 1e-9)
        lo_sorted = sorted(lo_flat)

        def _quantile(sorted_arr: List[float], q: float) -> float:
            pos = q * (len(sorted_arr) - 1)
            i0 = int(pos)
            i1 = min(len(sorted_arr) - 1, i0 + 1)
            f = pos - i0
            return sorted_arr[i0] * (1.0 - f) + sorted_arr[i1] * f

        q1 = _quantile(lo_sorted, 1.0 / 3.0)
        q2 = _quantile(lo_sorted, 2.0 / 3.0)
        sums = [0.0, 0.0, 0.0]
        cnts = [0, 0, 0]
        labs = [0] * len(g_flat)
        for idx, (lv, gv_i) in enumerate(zip(lo_flat, g_flat)):
            k = 0 if lv < q1 else (1 if lv < q2 else 2)
            labs[idx] = k
            sums[k] += gv_i
            cnts[k] += 1
        means = [sums[k] / cnts[k] if cnts[k] else 0.0 for k in range(3)]
        mse_rec = sum((g_flat[i] - means[labs[i]]) ** 2 for i in range(len(g_flat))) / len(g_flat)
        r2 = 1.0 - mse_rec / max(_var(g_flat), 1e-9)

        gy = _gauss2d(g, gh, gw, 1.5, (1, 0))
        gx = _gauss2d(g, gh, gw, 1.5, (0, 1))
        hv = math.sqrt(sum(v * v for row in gy for v in row) / (gh * gw)) / max(
            math.sqrt(sum(v * v for row in gx for v in row) / (gh * gw)), 1e-9
        )

        ridge = [[0.0] * gw for _ in range(gh)]
        for s_val in (1.5, 2.5):
            hxx = _gauss2d(g, gh, gw, s_val, (0, 2))
            hyy = _gauss2d(g, gh, gw, s_val, (2, 0))
            hxy = _gauss2d(g, gh, gw, s_val, (1, 1))
            s2 = s_val * s_val
            for y in range(gh):
                r_xx, r_yy, r_xy, r_out = hxx[y], hyy[y], hxy[y], ridge[y]
                for x in range(gw):
                    d = (r_xx[x] - r_yy[x]) * 0.5
                    tmp2 = math.sqrt(d * d + r_xy[x] * r_xy[x])
                    l2 = 0.5 * (r_xx[x] + r_yy[x]) - tmp2
                    val_r = -l2 * s2
                    if val_r > r_out[x]:
                        r_out[x] = val_r
        lf = sum(1 for row in ridge for v in row if v > 0.06) / (gh * gw)

        out[pid] = dict(
            kind=kind,
            med=round(med, 1),
            skew=round(skew, 2),
            tvt=round(tvt, 2),
            r2=round(r2, 3),
            hv=round(hv, 2),
            lf=round(lf, 4),
        )
    return out


def run_corpus_analysis(roi_files: Dict[str, Tuple[str, str]], analysis_python: str) -> Tuple[Dict[str, Dict[str, Any]], str]:
    probe = subprocess.run(
        [analysis_python, "-c", "import numpy, PIL, scipy"],
        capture_output=True,
        text=True,
        check=False,
    )
    if probe.returncode == 0:
        res_p = subprocess.run(
            [analysis_python, "-c", SCIPY_CORPUS_ANALYZER, json.dumps(roi_files)],
            capture_output=True,
            text=True,
            check=True,
        )
        return json.loads(res_p.stdout.strip()), f"scipy ({analysis_python})"
    print(f"  [INFO] numpy/scipy unavailable in {analysis_python}; using verified pure-Python+PIL corpus analyzer.")
    return analyze_corpus_pure_python(roi_files), "pure_python_pil"


def main() -> None:
    sys.stdout.reconfigure(line_buffering=True)
    parser = argparse.ArgumentParser(description="SonoBody v4.0 Ultrasound Quality Verification Gate")
    parser.add_argument("--dist-dir", type=Path, default=ROOT / "dist", help="Built dist directory (default: <repo>/dist)")
    parser.add_argument("--out-dir", type=Path, default=ROOT / "artifacts" / "us_quality", help="Output PNG & metadata directory")
    parser.add_argument(
        "--analysis-python",
        type=str,
        default=os.environ.get("SONOBODY_ANALYSIS_PYTHON") or sys.executable,
        help="Python executable for corpus texture analysis (default: sys.executable)",
    )
    parser.add_argument("--seed", type=int, default=1337, help="Deterministic seed recorded in run_metadata.json")
    parser.add_argument("--compound", choices=["off", "medium", "high"], default="medium", help="Target compounding setting")
    parser.add_argument("--quality-tier", choices=["compat", "standard", "high", "research"], default="standard", help="QualityTier label")
    parser.add_argument("--timeout-ms", type=int, default=90000, help="Playwright navigation/frame timeout in ms")
    parser.add_argument("--stage", choices=["all", "part1", "part1a", "part1b", "part2"], default="all", help="Run all checks or split across part1/part1a/part1b/part2")
    parser.add_argument("--headed", action="store_true", help="Launch Chromium with visible window")
    args = parser.parse_args()

    from playwright.sync_api import sync_playwright

    dist_dir = args.dist_dir.resolve()
    out_dir = args.out_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    timeout_ms = args.timeout_ms

    if not (dist_dir / "index.html").is_file():
        raise FileNotFoundError(f"Built index.html not found in {dist_dir}. Run `npm run build` first.")

    git_commit, git_dirty = collect_git_metadata(ROOT)
    asset_hashes = collect_asset_hashes(dist_dir)

    metadata: Dict[str, Any] = {
        "schemaVersion": "4.0.0",
        "timestampUtc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "gitCommit": git_commit,
        "gitDirty": git_dirty,
        "distDir": str(dist_dir),
        "outDir": str(out_dir),
        "browserName": "chromium",
        "browserVersion": "unknown",
        "glInfo": {},
        "assetHashes": asset_hashes,
        "seed": args.seed,
        "compounding": {"configured": args.compound, "runtime": None},
        "qualityTier": {"configured": args.quality_tier, "runtime": None},
        "analysisEngine": None,
        "metrics": {},
        "consoleErrors": [],
        "pageErrors": [],
        "passed": False,
        "error": None,
    }

    httpd, port = start_server(dist_dir)
    base_url = f"http://127.0.0.1:{port}"
    console_errors: List[str] = []
    page_errors: List[str] = []

    try:
        with open(os.devnull, "r", encoding="utf-8"):
            tmp_roi_root = out_dir / "_roi_tmp"
            tmp_roi_root.mkdir(parents=True, exist_ok=True)
            roi_files: Dict[str, Tuple[str, str]] = {}
            if args.stage in ("part1b", "part2"):
                prev_label = "part1a" if args.stage == "part1b" else "part1"
                prev_path = out_dir / f"run_metadata_{prev_label}.json"
                if not prev_path.is_file():
                    raise FileNotFoundError(f"Missing {prev_label} metadata {prev_path}; run --stage {prev_label} first.")
                prev = json.loads(prev_path.read_text(encoding="utf-8"))
                roi_files = {k: (str(v[0]), str(v[1])) for k, v in prev.get("roiFiles", {}).items()}
                metadata["metrics"].update(prev.get("metrics", {}))
                if prev.get("glInfo"):
                    metadata["glInfo"] = prev["glInfo"]
                if prev.get("compounding"):
                    metadata["compounding"] = prev["compounding"]
                if prev.get("qualityTier"):
                    metadata["qualityTier"] = prev["qualityTier"]
                if prev.get("runtimeSeed") is not None:
                    metadata["runtimeSeed"] = prev["runtimeSeed"]
                console_errors.extend(prev.get("consoleErrors", []))
                page_errors.extend(prev.get("pageErrors", []))

            with sync_playwright() as pw:
                browser = launch(pw, headless=not args.headed)
                metadata["browserVersion"] = browser.version
                ctx = browser.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
                ctx.set_default_timeout(timeout_ms)
                page = ctx.new_page()
                page.on(
                    "console",
                    lambda m: console_errors.append(m.text) if (m.type == "error" and not m.text.startswith("INFO:")) else None,
                )
                page.on("pageerror", lambda e: page_errors.append(str(e)))

                def save_unlabelled_roi(pid: str, kind: str) -> None:
                    tmp_p = tmp_roi_root / f"usq_{pid}.png"
                    was_on = page.evaluate('document.getElementById("labels").checked')
                    if was_on:
                        page.click("#labels")
                        page.wait_for_timeout(120)
                    save_us_png(page, tmp_p)
                    if was_on:
                        page.click("#labels")
                        page.wait_for_timeout(100)
                    roi_files[pid] = (kind, str(tmp_p))

                def run_part2_checks() -> None:
                    # 6. Hip, Lower Limb & Head/Craniofacial spot checks
                    print("[6] Verifying Hip, Lower Limb & Head/Craniofacial spot checks (peng, fem, ipack, pop, gon, tmj_atn, parotid, son)...")
                    for pid, kind in [("peng", "convex"), ("fem", "linear"), ("ipack", "convex"), ("pop", "linear")]:
                        page.goto(f"{base_url}/index.html?preset={pid}", wait_until="domcontentloaded")
                        page.wait_for_function("() => !!window.__SP_STATE && (window.__SP_FRAMES || 0) >= 1", timeout=timeout_ms)
                        page.wait_for_timeout(350)
                        save_us_png(page, out_dir / f"{pid}.png")
                        if pid in ("peng", "pop"):
                            save_unlabelled_roi(pid, kind)
                        st_cur = page.evaluate("window.__SP_STATE")
                        labs = [l["text"] for l in st_cur["labels"]]
                        print(f"  {pid}: labels={labs}")
                        assert len(labs) >= 2, f"{pid} too few labels: {labs}"
                        if pid == "fem":
                            by_t = {l["text"]: l for l in st_cur["labels"]}
                            assert "Femoral n." in by_t and "Fascia iliaca" in by_t and "Femoral a." in by_t, f"fem missing core structures: {labs}"
                            dx_fn_fa = math.hypot(by_t["Femoral n."]["ax"] - by_t["Femoral a."]["ax"], by_t["Femoral n."]["ay"] - by_t["Femoral a."]["ay"])
                            assert dx_fn_fa >= 0.005, f"FN and FA overlap in fem: dist={dx_fn_fa:.4f}m"
                            metadata["metrics"]["femFnFaSepM"] = round(dx_fn_fa, 5)

                    for pid, _kind in [("gon", "linear"), ("tmj_atn", "linear"), ("parotid", "linear"), ("son", "hockey")]:
                        page.goto(f"{base_url}/index.html?preset={pid}", wait_until="domcontentloaded")
                        page.wait_for_function("() => !!window.__SP_STATE && (window.__SP_FRAMES || 0) >= 1", timeout=timeout_ms)
                        page.wait_for_timeout(350)
                        save_us_png(page, out_dir / f"{pid}.png")
                        st_hf = page.evaluate("window.__SP_STATE")
                        labs = [l["text"] for l in st_hf["labels"]]
                        print(f"  {pid}: labels={labs}")
                        assert len(labs) >= 2, f"{pid} too few labels: {labs}"

                    # 7. Clinical corpus anti-3-tone & laminar texture check
                    print("[7] Running clinical corpus anti-3-tone & laminar texture check...")
                    corpus_m, eng = run_corpus_analysis(roi_files, args.analysis_python)
                    metadata["analysisEngine"] = eng
                    metadata["metrics"]["corpus"] = corpus_m
                    print("  Corpus texture metrics:", json.dumps(corpus_m, indent=1))
                    for pid, m in corpus_m.items():
                        if m["kind"] == "linear":
                            assert 26.0 <= m["med"] <= 92.0, f"{pid} median out of range: {m}"
                            assert m["tvt"] <= 3.10, f"{pid} 3-tone/flat (tvt too high): {m}"
                            assert m["r2"] <= 0.72, f"{pid} 3-tone R2 too high: {m}"
                            # thorax_abd quantization-scale fix restored short-axis trapezius_trans over long-axis longissimus_t in parasagittal ESP (lf=0.0172, hv=2.06)
                            assert m["lf"] >= 0.016, f"{pid} insufficient laminar line density: {m}"
                            assert m["skew"] >= 0.40, f"{pid} low right-tail Rayleigh skew: {m}"
                        else:
                            assert 28.0 <= m["med"] <= 95.0, f"{pid} median out of range: {m}"
                            assert m["tvt"] <= 3.30, f"{pid} 3-tone/flat (tvt too high): {m}"
                            assert m["lf"] >= 0.025, f"{pid} insufficient laminar line density: {m}"
                            # v5.7+ lut_base=0.028 non-zero bone-shadow floor + 360px bilinear zoom (peng full-sector sim_skew=0.696, unzoomed crop=0.53)
                            assert m["skew"] >= 0.45, f"{pid} low right-tail Rayleigh skew: {m}"
                    lin_hvs = [m["hv"] for m in corpus_m.values() if m["kind"] == "linear"]
                    lin_hv_med = sorted(lin_hvs)[len(lin_hvs) // 2]
                    metadata["metrics"]["linearMedianHvAnisotropy"] = lin_hv_med
                    assert lin_hv_med >= 1.65, f"Linear median H/V anisotropy too low: {lin_hv_med}"

                if args.stage == "part2":
                    run_part2_checks()
                    for _rf in list(tmp_roi_root.iterdir()):
                        _rf.unlink(missing_ok=True)
                    try:
                        tmp_roi_root.rmdir()
                    except OSError:
                        pass
                    browser.close()
                    assert not console_errors, f"Console errors detected: {console_errors}"
                    assert not page_errors, f"Page errors detected: {page_errors}"
                    metadata["passed"] = True
                    print("ALL v4.0 ULTRASOUND QUALITY CHECKS PASSED (part1 + part2 merged, 0 console/page errors)!")
                    return

                pleura_results: Dict[str, Any] = dict(metadata["metrics"].get("pleura", {}))

                def check_pleura_view(url_q: str, tag: str, save_roi: bool = False) -> None:
                    page.goto(f"{base_url}/index.html?{url_q}", wait_until="domcontentloaded")
                    page.wait_for_function("() => !!window.__SP_STATE && (window.__SP_FRAMES || 0) >= 1", timeout=timeout_ms)
                    page.wait_for_timeout(350)
                    save_us_png(page, out_dir / f"{tag}.png")
                    if save_roi:
                        save_unlabelled_roi(tag, "linear")
                    st_p = eval_env_and_info_stats(page)
                    labs_p = [l["text"] for l in page.evaluate("window.__SP_STATE.labels")]
                    if tag == "esp":
                        assert any("trapezius" in l.lower() for l in labs_p), f"ESP missing Trapezius label: {labs_p}"
                    pl_metrics = page.evaluate(
                        """() => {
                      const r = document.getElementById('viewUS').getBoundingClientRect();
                      const gl = document.getElementById('gl').getContext('webgl2');
                      const dpr = Math.min(window.devicePixelRatio || 1, 2);
                      const w = Math.round(r.width * dpr * 0.72);
                      const h = Math.round(r.height * dpr * 0.72);
                      const x0 = Math.round((r.left + r.width * 0.14) * dpr);
                      const y0 = Math.round((window.innerHeight - (r.top + r.height * 0.86)) * dpr);
                      const buf = new Uint8Array(w * h * 4);
                      gl.readPixels(x0, y0, w, h, gl.RGBA, gl.UNSIGNED_BYTE, buf);
                      const peakRows = [];
                      const deepMeans = [];
                      const rowAt = (col, rowTop) => buf[((h - 1 - rowTop) * w + col) * 4] / 255;
                      for (let c = 0; c < w; c += 2) {
                        let bestR = -1, bestV = 0;
                        for (let rt = Math.floor(h * 0.25); rt < Math.floor(h * 0.72); rt++) {
                          const v = rowAt(c, rt);
                          if (v > bestV) { bestV = v; bestR = rt; }
                        }
                        if (bestV > 0.55) {
                          peakRows.push(bestR);
                          let s = 0, cnt = 0;
                          for (let rt = bestR + 12; rt < Math.min(h - 6, bestR + 75); rt++) { s += rowAt(c, rt); cnt++; }
                          if (cnt > 10) deepMeans.push(s / cnt);
                        }
                      }
                      const diffs = [];
                      for (let i = 1; i < peakRows.length; i++) diffs.push(Math.abs(peakRows[i] - peakRows[i - 1]));
                      diffs.sort((a, b) => a - b);
                      const jitter = diffs.length ? diffs[Math.floor(diffs.length * 0.5)] : 0;
                      const deepMean = deepMeans.length ? deepMeans.reduce((a, b) => a + b, 0) / deepMeans.length : 0;
                      return { nCols: peakRows.length, jitter, deepMean };
                    }"""
                    )
                    lung_stats = st_p.get("lung")
                    print(f"  {tag:10s}: pl_metrics={pl_metrics}  lung_stats={lung_stats} labels={labs_p[:4]}")
                    if lung_stats:
                        assert lung_stats["mean"] < 0.25, f'{tag} lung interior too bright: mean={lung_stats["mean"]}'
                    if pl_metrics["nCols"] >= 15:
                        assert pl_metrics["jitter"] <= 2.0, f'{tag} pleural jaggedness high: median_dy={pl_metrics["jitter"]}'
                    pleura_results[tag] = {"plMetrics": pl_metrics, "lungMean": lung_stats["mean"] if lung_stats else None}

                if args.stage != "part1b":
                    # 1. Load default ISB
                    print("[1] Verifying ISB SONO + ANATOMY + orientation + echogenicity...")
                    page.goto(f"{base_url}/index.html", wait_until="domcontentloaded")
                    page.wait_for_function("() => !!window.__SP_STATE && !!window.__SP_APP && (window.__SP_FRAMES || 0) >= 1", timeout=timeout_ms)
                    page.wait_for_timeout(400)

                    metadata["glInfo"] = query_gl_metadata(page)
                    runtime_compound = page.evaluate("() => window.__SP_APP?.debug?.getCompound?.() ?? null")
                    runtime_tier = page.evaluate("() => window.__SP_STATE?.qualityTier ?? null")
                    runtime_seed = page.evaluate("() => window.__SP_STATE?.randomSeed ?? null")
                    metadata["compounding"]["runtime"] = runtime_compound
                    metadata["qualityTier"]["runtime"] = runtime_tier or args.quality_tier
                    if runtime_seed is not None:
                        metadata["runtimeSeed"] = runtime_seed

                    if args.compound != runtime_compound and runtime_compound is not None:
                        f0 = page.evaluate("window.__SP_FRAMES")
                        page.evaluate(f'window.__SP_APP.debug.setCompound("{args.compound}")')
                        wait_settled(page, f0, timeout_ms)
                        metadata["compounding"]["runtime"] = args.compound

                    st = page.evaluate("window.__SP_STATE")
                    lat = st["frame"]["l"]
                    assert lat[0] < 0 and abs(lat[0]) > abs(lat[2]) and abs(lat[0]) > abs(lat[1]), (
                        f"Expected MEDIAL left / LATERAL right (lat.x<0 dominant), got lat={lat}"
                    )
                    labs = [l["text"] for l in st["labels"]]
                    print("  ISB labels:", labs)
                    assert any("C5" in l or "C6" in l or "C7" in l for l in labs), f"ISB missing roots: {labs}"
                    assert any("scalene" in l for l in labs), f"ISB missing scalene muscle: {labs}"

                    save_us_png(page, out_dir / "isb.png")
                    page.screenshot(path=str(out_dir / "isb_full.png"))

                    stats_isb = eval_env_and_info_stats(page)
                    print("  ISB __spStats:", json.dumps(stats_isb, indent=1))
                    disp_cfg = page.evaluate("({gain: window.__SP_APP.display.gain, dr: window.__SP_APP.display.dr})")
                    fat_m = stats_isb["fat(bg)"]["mean"]
                    mus_m = stats_isb["muscle"]["mean"]
                    fas_p95 = stats_isb["fascia"]["p95"] if "fascia" in stats_isb else 0.0

                    def sono_lut(g0: float) -> float:
                        def ss(a: float, b: float, x: float) -> float:
                            t = min(1.0, max(0.0, (x - a) / (b - a)))
                            return t * t * (3.0 - 2.0 * t)

                        lut_base = 0.028
                        lo_toe = lut_base + ss(0.0, 0.20, g0) * 0.068
                        lut = lut_base + ((g0 ** 1.88) * 0.92 + g0 * g0 * (3.0 - 2.0 * g0) * 0.08) * (0.965 - lut_base)
                        return min(0.965, max(0.0, lo_toe + (lut - lo_toe) * ss(0.06, 0.28, g0)))

                    def gray_to_db(g: float, gain=disp_cfg["gain"], dr=disp_cfg["dr"]) -> float:
                        y = min(0.965, max(0.0, g))
                        lo, hi = 0.0, 1.0
                        for _ in range(32):
                            mid = 0.5 * (lo + hi)
                            if sono_lut(mid) < y:
                                lo = mid
                            else:
                                hi = mid
                        g0 = 0.5 * (lo + hi)
                        return (g0 - 1.0) * dr - gain

                    fat_db = gray_to_db(fat_m)
                    mus_db = gray_to_db(mus_m)
                    contrast_db = fat_db - mus_db
                    print(f"  ISB fat_mean={fat_m:.3f} ({fat_db:.1f}dB), mus_mean={mus_m:.3f} ({mus_db:.1f}dB), contrast={contrast_db:.1f}dB, fascia_p95={fas_p95:.3f}")
                    assert contrast_db >= 3.0, f"Muscle-vs-fat contrast too low: {contrast_db:.2f} dB"
                    assert fas_p95 < 0.96, f"Fascia saturated: p95={fas_p95:.3f}"
                    metadata["metrics"]["isbContrastDb"] = round(contrast_db, 3)
                    metadata["metrics"]["isbFasciaP95"] = round(fas_p95, 4)

                    # Check root dark core directly inside rtEnv via canvas pixel / root center
                    root_stats = page.evaluate(
                        """() => {
                      const st = window.__SP_STATE;
                      const d = window.__SP_APP.display;
                      const usRect = document.getElementById('viewUS').getBoundingClientRect();
                      const glc = document.getElementById('gl');
                      const gl = glc.getContext('webgl2') || glc.getContext('webgl');
                      const res = {};
                      for (const l of st.labels) {
                        if (!/C[567] root/.test(l.text)) continue;
                        const css = d.planeToCss(l.ax, l.ay, usRect.width);
                        const gx = Math.round(usRect.left + css.x);
                        const gy = Math.round(window.innerHeight - (usRect.top + css.y));
                        const buf = new Uint8Array(7 * 7 * 4);
                        gl.readPixels(gx - 3, gy - 3, 7, 7, gl.RGBA, gl.UNSIGNED_BYTE, buf);
                        const vals = [];
                        for (let i = 0; i < buf.length; i += 4) vals.push(buf[i] / 255);
                        vals.sort((a, b) => a - b);
                        res[l.text] = { p25: vals[Math.floor(vals.length * 0.25)], median: vals[Math.floor(vals.length * 0.5)] };
                      }
                      return res;
                    }"""
                    )
                    print("  ISB C5-C7 root dark-core samples (normalized gray):", root_stats)
                    assert len(root_stats) >= 1, "No C5-C7 root label anchored for core test"
                    for rname, rv in root_stats.items():
                        r_db = gray_to_db(rv["p25"])
                        print(f'    {rname}: core_p25={rv["p25"]:.3f} ({r_db:.1f} dB vs fat {fat_db:.1f} dB, diff={fat_db - r_db:.1f} dB)')
                        assert fat_db - r_db >= 8.0, f"{rname} core not hypoechoic enough: only {fat_db - r_db:.1f} dB below fat"

                    # ANATOMY mode on ISB
                    f0 = page.evaluate("window.__SP_FRAMES")
                    page.evaluate("window.__SP_APP.setMode(1)")
                    wait_settled(page, f0, timeout_ms)
                    save_us_png(page, out_dir / "isb_anat.png")
                    f0 = page.evaluate("window.__SP_FRAMES")
                    page.evaluate("window.__SP_APP.setMode(0)")
                    wait_settled(page, f0, timeout_ms)

                    # 2. Compounding 'high' vs 'off' speckle variance ratio + Debug views
                    print("[2] Verifying spatial compounding speckle variance reduction & debug modes...")

                    def sample_us_roi(x_frac: float = 0.22, y_frac: float = 0.35, w: int = 56, h: int = 40):
                        return page.evaluate(
                            """({xFrac, yFrac, w, h}) => {
                          const usRect = document.getElementById('viewUS').getBoundingClientRect();
                          const glc = document.getElementById('gl');
                          const gl = glc.getContext('webgl2') || glc.getContext('webgl');
                          const gx = Math.round(usRect.left + usRect.width * xFrac - w / 2);
                          const gy = Math.round(window.innerHeight - (usRect.top + usRect.height * yFrac) - h / 2);
                          const buf = new Uint8Array(w * h * 4);
                          gl.readPixels(gx, gy, w, h, gl.RGBA, gl.UNSIGNED_BYTE, buf);
                          const out = [];
                          for (let i = 0; i < buf.length; i += 4) out.push(buf[i] / 255);
                          const mean = out.reduce((a, b) => a + b, 0) / out.length;
                          const variance = out.reduce((a, b) => a + (b - mean) ** 2, 0) / out.length;
                          return { mean, std: Math.sqrt(variance), variance, vals: out };
                        }""",
                            {"xFrac": x_frac, "yFrac": y_frac, "w": w, "h": h},
                        )

                    page.click("#labels")
                    page.wait_for_timeout(150)
                    isb_roi_png = tmp_roi_root / "usq_isb.png"
                    save_us_png(page, isb_roi_png)
                    roi_files["isb"] = ("linear", str(isb_roi_png))
                    f0 = page.evaluate("window.__SP_FRAMES")
                    page.evaluate('window.__SP_APP.debug.setCompound("high")')
                    wait_settled(page, f0, timeout_ms)
                    roi_high = sample_us_roi(0.25, 0.65, 34, 34)
                    f0 = page.evaluate("window.__SP_FRAMES")
                    page.evaluate('window.__SP_APP.debug.setCompound("off")')
                    wait_settled(page, f0, timeout_ms)
                    roi_off = sample_us_roi(0.25, 0.65, 34, 34)
                    page.click("#labels")
                    page.wait_for_timeout(150)
                    cv_ratio = (roi_high["std"] / max(roi_high["mean"], 1e-4)) / (roi_off["std"] / max(roi_off["mean"], 1e-4))
                    var_ratio = (roi_high["std"] ** 2) / max(roi_off["std"] ** 2, 1e-8)
                    print(f'  Compound high std={roi_high["std"]:.4f} vs off std={roi_off["std"]:.4f} -> var_ratio={var_ratio:.3f}, cv_ratio={cv_ratio:.3f}')
                    assert var_ratio < 0.80, f"Compounding high did not reduce speckle variance enough: var_ratio={var_ratio:.3f}"
                    metadata["metrics"]["speckleVarRatio"] = round(var_ratio, 4)
                    metadata["metrics"]["speckleCvRatio"] = round(cv_ratio, 4)

                    # Restore configured compounding
                    f0 = page.evaluate("window.__SP_FRAMES")
                    page.evaluate(f'window.__SP_APP.debug.setCompound("{args.compound}")')
                    wait_settled(page, f0, timeout_ms)

                    # Debug views (including fibre & lamella diagnostics)
                    dbg_means = {}
                    for dm in ["impedance", "atten", "reflectivity", "label", "fibre", "lamella"]:
                        f0 = page.evaluate("window.__SP_FRAMES")
                        page.evaluate(f'window.__SP_APP.debug.setMode("{dm}")')
                        wait_settled(page, f0, timeout_ms)
                        dbg = page.evaluate(
                            """() => {
                          const r = document.getElementById('viewUS').getBoundingClientRect();
                          const gl = document.getElementById('gl').getContext('webgl2');
                          const dpr = Math.min(window.devicePixelRatio || 1, 2);
                          const w = Math.round(r.width * dpr * 0.72), h = Math.round(r.height * dpr * 0.72);
                          const x0 = Math.round((r.left + r.width * 0.14) * dpr);
                          const y0 = Math.round((window.innerHeight - (r.top + r.height * 0.86)) * dpr);
                          const buf = new Uint8Array(w * h * 4);
                          gl.readPixels(x0, y0, w, h, gl.RGBA, gl.UNSIGNED_BYTE, buf);
                          let sr=0, sg=0, sb=0, sr2=0, sg2=0, sb2=0, n=buf.length/4;
                          for (let i=0;i<buf.length;i+=4){
                            const rv=buf[i], gv=buf[i+1], bv=buf[i+2];
                            sr+=rv; sg+=gv; sb+=bv;
                            sr2+=rv*rv; sg2+=gv*gv; sb2+=bv*bv;
                          }
                          const mr=sr/n, mg=sg/n, mb=sb/n;
                          return {
                            mean: [mr, mg, mb],
                            std: [Math.sqrt(Math.max(0, sr2/n - mr*mr)), Math.sqrt(Math.max(0, sg2/n - mg*mg)), Math.sqrt(Math.max(0, sb2/n - mb*mb))]
                          };
                        }"""
                        )
                        rgb = dbg["mean"]
                        dbg_means[dm] = rgb
                        assert max(rgb) > (4.0 if dm == "lamella" else 12.0), f"Debug mode {dm} appeared blank: {rgb}"
                        if dm == "fibre":
                            assert dbg["std"][0] > 8.0 or dbg["std"][2] > 8.0, f"Fibre field looks constant green/collapsed: {dbg}"
                        if dm in ("impedance", "reflectivity", "fibre", "lamella"):
                            save_us_png(page, out_dir / f"isb_debug_{dm}.png")
                    f0 = page.evaluate("window.__SP_FRAMES")
                    page.evaluate('window.__SP_APP.debug.setMode("off")')
                    wait_settled(page, f0, timeout_ms)
                    print("  Debug mode mean RGBs:", {k: [round(x, 1) for x in v] for k, v in dbg_means.items()})

                    # 3. 0.2 mm probe-shift speckle continuity (NCC > 0.65)
                    print("[3] Verifying 0.2 mm continuous speckle continuity (NCC > 0.65)...")
                    roi_a = sample_us_roi(0.50, 0.38, 80, 60)["vals"]
                    page.goto(f"{base_url}/index.html?preset=isb&pose=0,0.2,0,0,0,5", wait_until="domcontentloaded")
                    page.wait_for_function("() => !!window.__SP_STATE && (window.__SP_FRAMES || 0) >= 1", timeout=timeout_ms)
                    page.wait_for_timeout(350)
                    roi_b = sample_us_roi(0.50, 0.38, 80, 60)["vals"]
                    ma = sum(roi_a) / len(roi_a)
                    mb = sum(roi_b) / len(roi_b)
                    cov = sum((a - ma) * (b - mb) for a, b in zip(roi_a, roi_b))
                    va = math.sqrt(sum((a - ma) ** 2 for a in roi_a))
                    vb = math.sqrt(sum((b - mb) ** 2 for b in roi_b))
                    ncc = cov / max(va * vb, 1e-8)
                    print(f"  0.2 mm shift ROI NCC = {ncc:.3f}")
                    assert ncc > 0.65, f"Speckle continuity too low on 0.2mm shift: NCC={ncc:.3f}"
                    metadata["metrics"]["ncc02mm"] = round(ncc, 4)

                    # 4. Pleura & lung quality (isb_slid30, scb); esp + pecs run in part1b/part1/all
                    print("[4] Verifying Pleura & Lung views (isb slid -30mm, scb)...")
                    check_pleura_view("preset=isb&pose=-30,0,0,0,0,5", "isb_slid30")
                    check_pleura_view("preset=scb", "scb")
                    metadata["metrics"]["pleura"] = pleura_results

                    if args.stage == "part1a":
                        browser.close()
                        assert not console_errors, f"Console errors detected: {console_errors}"
                        assert not page_errors, f"Page errors detected: {page_errors}"
                        metadata["roiFiles"] = roi_files
                        metadata["passed"] = True
                        print("PART1A v4.0 ULTRASOUND QUALITY CHECKS PASSED (0 console/page errors)!")
                        return

                if args.stage == "part1b":
                    print("[4b] Verifying Thoracic Pleura & PECS views (esp, pecs)...")
                check_pleura_view("preset=esp", "esp", save_roi=True)
                metadata["metrics"]["pleura"] = pleura_results

                # PECS screenshot
                page.goto(f"{base_url}/index.html?preset=pecs", wait_until="domcontentloaded")
                page.wait_for_function("() => !!window.__SP_STATE && (window.__SP_FRAMES || 0) >= 1", timeout=timeout_ms)
                page.wait_for_timeout(350)
                save_us_png(page, out_dir / "pecs.png")
                save_unlabelled_roi("pecs", "linear")

                # 5. Spine & Pain views (l_mbb, l_neur, caudal)
                print("[5] Verifying Lumbar Spine & Pain views (l_mbb, l_neur, caudal)...")
                page.goto(f"{base_url}/index.html?preset=l_mbb", wait_until="domcontentloaded")
                page.wait_for_function("() => !!window.__SP_STATE && (window.__SP_FRAMES || 0) >= 1", timeout=timeout_ms)
                page.wait_for_timeout(350)
                save_us_png(page, out_dir / "l_mbb.png")
                mbb_metrics = page.evaluate(
                    """() => {
                  const r = document.getElementById('viewUS').getBoundingClientRect();
                  const gl = document.getElementById('gl').getContext('webgl2');
                  const dpr = Math.min(window.devicePixelRatio || 1, 2);
                  const w = Math.round(r.width * dpr * 0.72);
                  const h = Math.round(r.height * dpr * 0.72);
                  const x0 = Math.round((r.left + r.width * 0.14) * dpr);
                  const y0 = Math.round((window.innerHeight - (r.top + r.height * 0.86)) * dpr);
                  const buf = new Uint8Array(w * h * 4);
                  gl.readPixels(x0, y0, w, h, gl.RGBA, gl.UNSIGNED_BYTE, buf);
                  let bright = 0, total = 0;
                  for (let rt = Math.floor(h * 0.48); rt < Math.floor(h * 0.90); rt++) {
                    for (let c = Math.floor(w * 0.38); c < Math.floor(w * 0.62); c++) {
                      const v = buf[((h - 1 - rt) * w + c) * 4] / 255;
                      if (v > 0.72) bright++;
                      total++;
                    }
                  }
                  return { deepBrightFrac: bright / Math.max(total, 1) };
                }"""
                )
                print("  l_mbb vertical streak metrics:", mbb_metrics, "stats:", eval_env_and_info_stats(page))
                assert mbb_metrics["deepBrightFrac"] < 0.08, f"l_mbb still has bright vertical bone streaks: {mbb_metrics}"
                metadata["metrics"]["lMbbDeepBrightFrac"] = round(mbb_metrics["deepBrightFrac"], 4)

                page.goto(f"{base_url}/index.html?preset=l_neur", wait_until="domcontentloaded")
                page.wait_for_function("() => !!window.__SP_STATE && (window.__SP_FRAMES || 0) >= 1", timeout=timeout_ms)
                page.wait_for_timeout(350)
                save_us_png(page, out_dir / "l_neur.png")
                save_unlabelled_roi("l_neur", "convex")
                neur_stats = eval_env_and_info_stats(page)
                print("  l_neur stats:", neur_stats)
                if "capsule" in neur_stats:
                    assert neur_stats["capsule"]["mean"] < 0.14, f'thecal_sac CSF not dark enough: {neur_stats["capsule"]}'
                    metadata["metrics"]["lNeurCapsuleMean"] = round(neur_stats["capsule"]["mean"], 4)

                page.goto(f"{base_url}/index.html?preset=caudal", wait_until="domcontentloaded")
                page.wait_for_function("() => !!window.__SP_STATE && (window.__SP_FRAMES || 0) >= 1", timeout=timeout_ms)
                page.wait_for_timeout(350)
                save_us_png(page, out_dir / "caudal.png")

                if args.stage in ("part1", "part1b"):
                    browser.close()
                    assert not console_errors, f"Console errors detected: {console_errors}"
                    assert not page_errors, f"Page errors detected: {page_errors}"
                    metadata["roiFiles"] = roi_files
                    metadata["passed"] = True
                    label = "PART1B (merged part1)" if args.stage == "part1b" else "PART1"
                    print(f"{label} v4.0 ULTRASOUND QUALITY CHECKS PASSED (0 console/page errors)!")
                    return

                # 6-7. Hip, Lower Limb, Head/Craniofacial & Clinical Corpus Checks
                run_part2_checks()

                for _rf in list(tmp_roi_root.iterdir()):
                    _rf.unlink(missing_ok=True)
                try:
                    tmp_roi_root.rmdir()
                except OSError:
                    pass

                browser.close()

        assert not console_errors, f"Console errors detected: {console_errors}"
        assert not page_errors, f"Page errors detected: {page_errors}"
        metadata["passed"] = True
        print("ALL v4.0 ULTRASOUND QUALITY CHECKS PASSED (0 console/page errors)!")
    except Exception as exc:
        metadata["error"] = f"{type(exc).__name__}: {exc}"
        raise
    finally:
        metadata["consoleErrors"] = console_errors
        metadata["pageErrors"] = page_errors
        if args.stage in ("part1", "part1a", "part1b"):
            metadata["roiFiles"] = roi_files
        if args.stage == "part1a":
            meta_file = "run_metadata_part1a.json"
        elif args.stage in ("part1", "part1b"):
            meta_file = "run_metadata_part1.json"
        else:
            meta_file = "run_metadata.json"
        (out_dir / meta_file).write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
        print(f"Wrote run metadata: {out_dir / meta_file}")
        httpd.shutdown()


if __name__ == "__main__":
    main()
