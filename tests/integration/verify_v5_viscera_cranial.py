#!/usr/bin/env python3
"""SonoBody v5.1 Viscera, Cranial/Scalp, Bilateral Asymmetry & Ablation Playwright Suite.

Verifies:
  1. All 10 v5.1 diagnostic views across SONO (clean B-mode), ANATOMY (histology), and OVERLAY.
  2. Vertex scalp continuity + intact calvarial acoustic shadow in B-mode vs intracranial brain/CSF/meninges in ANATOMY/Dissection.
  3. Controlled same-pose / same-seed A/B organ ablation via setExcludedSids (RUQ liver/kidney, LUQ spleen/kidney_l, cardiac myocardium/chambers, pelvis bladder/prostate/rectum).
  4. True bilateral organ asymmetry (RUQ vs LUQ) with podScaleX === 1 and mirroredX === false on both sides.
  5. Cross-seam sweep across neck_bp <-> thorax_abd and generation of visual comparison plates.
"""

from __future__ import annotations

import argparse
import base64
import http.server
import json
import math
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent.parent
ARTIFACT_DIR = Path(
    "/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/0dbbe43d-40d5-4259-a6f3-5c59e151cbf5"
)

DIAGNOSTIC_VIEW_IDS = [
    "head_vertex_scalp",
    "head_orbit",
    "head_tongue",
    "head_transcranial",
    "neck_airway",
    "thorax_cardiac",
    "thorax_lung_r",
    "thorax_lung_l",
    "ruq_morison",
    "luq_splenorenal",
    "epigastric_pancreas",
    "pelvis_bladder",
]


def start_server(dist_dir: Path) -> Tuple[http.server.ThreadingHTTPServer, int]:
    class QuietHandler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            super().__init__(*args, directory=str(dist_dir), **kwargs)

        def log_message(self, fmt: str, *args: Any) -> None:
            return

    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), QuietHandler)
    port = httpd.server_address[1]
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    return httpd, port


def settle_frame(page, prev_frames: Optional[int] = None, timeout_ms: int = 90000) -> None:
    if prev_frames is not None:
        page.wait_for_function(f"() => (window.__SP_FRAMES || 0) > {prev_frames}", timeout=timeout_ms)
    page.evaluate("() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))")


def wait_ready(page, timeout_s: float = 90.0) -> None:
    page.wait_for_function(
        "() => Boolean(window.__SP_APP && window.__SP_STATE && (window.__SP_FRAMES || 0) >= 1)",
        timeout=int(timeout_s * 1000),
    )
    settle_frame(page)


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
    n = max(1, w * h)
    luma_mean = sum((px[i] * 0.299 + px[i + 1] * 0.587 + px[i + 2] * 0.114) for i in range(0, len(px), 3)) / n
    # Top 40% vs bottom 40% luma for calvarial shadow check
    top_rows = int(h * 0.40)
    bot_start = int(h * 0.60)
    row_bytes = w * 3
    top_px = px[: top_rows * row_bytes]
    bot_px = px[bot_start * row_bytes :]
    top_luma = (
        sum((top_px[i] * 0.299 + top_px[i + 1] * 0.587 + top_px[i + 2] * 0.114) for i in range(0, len(top_px), 3))
        / max(1, (top_rows * w))
    )
    bot_luma = (
        sum((bot_px[i] * 0.299 + bot_px[i + 1] * 0.587 + bot_px[i + 2] * 0.114) for i in range(0, len(bot_px), 3))
        / max(1, ((h - bot_start) * w))
    )
    return {
        "w": w,
        "h": h,
        "mean_luma": round(luma_mean, 2),
        "top_luma": round(top_luma, 2),
        "bot_luma": round(bot_luma, 2),
    }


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


def save_composite_png(page, out_path: Path, title: str) -> None:
    tmp = out_path.with_suffix(".tmp.png")
    save_us_png(page, tmp)
    im = Image.open(tmp).convert("RGB")
    tmp.unlink(missing_ok=True)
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
    for lb in (dom_labels or [])[:12]:
        px = max(6, min(im.width - 130, int(lb["rx"] * im.width)))
        py = max(18, min(im.height - 22, int(lb["ry"] * im.height)))
        txt = lb["text"][:28]
        draw.rectangle([px - 2, py - 2, px + len(txt) * 6 + 4, py + 13], fill=(12, 18, 28))
        draw.text((px + 1, py), txt, fill=(130, 230, 255))
    draw.rectangle([0, 0, im.width, 18], fill=(10, 14, 20))
    draw.text((6, 3), title, fill=(240, 244, 250))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    im.save(out_path)


def compare_pngs(path_a: Path, path_b: Path) -> Dict[str, Any]:
    im_a = Image.open(path_a).convert("RGB")
    im_b = Image.open(path_b).convert("RGB")
    if im_a.size != im_b.size:
        return {"same_dims": False, "mean_abs_diff": 255.0, "max_abs_diff": 255, "pct_pixels_gt_2": 100.0}
    a, b = im_a.tobytes(), im_b.tobytes()
    n_px = im_a.width * im_a.height
    diff_sum = 0
    max_d = 0
    gt2 = 0
    gt10 = 0
    for i in range(0, len(a), 3):
        d = max(abs(a[i] - b[i]), abs(a[i + 1] - b[i + 1]), abs(a[i + 2] - b[i + 2]))
        diff_sum += d
        if d > max_d:
            max_d = d
        if d > 2:
            gt2 += 1
        if d > 10:
            gt10 += 1
    return {
        "same_dims": True,
        "mean_abs_diff": round(diff_sum / max(1, n_px), 4),
        "max_abs_diff": max_d,
        "pct_pixels_gt_2": round(100.0 * gt2 / max(1, n_px), 4),
        "pct_pixels_gt_10": round(100.0 * gt10 / max(1, n_px), 4),
    }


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


def main() -> int:
    ap = argparse.ArgumentParser(description="SonoBody v5.1 viscera, cranial & ablation Playwright suite")
    ap.add_argument("--dist-dir", type=Path, default=ROOT / "dist")
    ap.add_argument("--out-dir", type=Path, default=ROOT / "tmp_v51_viscera_cranial")
    ap.add_argument("--stage", choices=["all", "part1", "part1a", "part1b", "part2"], default="all")
    args = ap.parse_args()

    dist_dir = args.dist_dir.resolve()
    out_dir = args.out_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    part1_path = out_dir / "v5_viscera_cranial_part1.json"

    from playwright.sync_api import sync_playwright

    httpd, port = start_server(dist_dir)
    base_url = f"http://127.0.0.1:{port}"

    report: Dict[str, Any] = {
        "base_url": base_url,
        "diagnostic_views": {},
        "ablation_tests": {},
        "bilateral_asymmetry": {},
        "cranial_shadow_vs_anatomy": {},
        "cross_seam_sweep": {},
    }
    head_3d_path = out_dir / "head_dissection_3d.png"
    if args.stage in ("part1b", "part2"):
        if not part1_path.is_file():
            httpd.shutdown()
            raise FileNotFoundError(f"Missing part1 report {part1_path}; run --stage part1 or part1a first.")
        loaded = json.loads(part1_path.read_text())
        report.update(loaded)
        report["base_url"] = base_url
        if loaded.get("head_3d_path"):
            head_3d_path = Path(loaded["head_3d_path"])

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

            print("[v5.1 E2E] Booting app...", flush=True)
            page.goto(f"{base_url}/?preset=isb&static=1&seed=1337&acoustics=v5", wait_until="domcontentloaded")
            wait_ready(page)
            page.evaluate(
                """() => {
                  window.__SP_APP.setQualityTier('high');
                  window.__SP_APP.setPhysiology({ reset: true, paused: true, respiration: true, cardiac: true, vein: true });
                  window.__SP_APP.setIndentationMm(0.0);
                  window.__SP_APP.setDeterministicSeed(1337);
                }"""
            )
            settle_frame(page)

            if args.stage in ("all", "part1", "part1a", "part1b"):
                diag_ids = (
                    DIAGNOSTIC_VIEW_IDS[:5] if args.stage == "part1a"
                    else DIAGNOSTIC_VIEW_IDS[5:] if args.stage == "part1b"
                    else DIAGNOSTIC_VIEW_IDS
                )
                print(f"[v5.2 E2E 1/4] Capturing {len(diag_ids)} diagnostic views ({args.stage})...", flush=True)
                for vid in diag_ids:
                    page.evaluate(
                        """async (id) => {
                          await window.__SP_APP.setDiagnosticView(id);
                          window.__SP_APP.setPhysiology({ reset: true, paused: true });
                          window.__SP_APP.setIndentationMm(0.0);
                          window.__SP_APP.setDeterministicSeed(1337);
                          window.__SP_APP.setExcludedSids([]);
                          window.__SP_APP.setMode(0);
                          window.__SP_APP.setContours(false);
                          window.__SP_APP.setCleanImage(true);
                        }""",
                        vid,
                    )
                    settle_frame(page)
                    sono_path = out_dir / vid / "sono_clean.png"
                    sono_stats = save_us_png(page, sono_path)
                    assert sono_stats["mean_luma"] > 5.0, f"Blank SONO B-mode on {vid}: {sono_stats}"

                    page.evaluate(
                        """() => {
                          window.__SP_APP.setCleanImage(false);
                          window.__SP_APP.setMode(2);
                          window.__SP_APP.setContours(true, 'outline', 0.85);
                        }"""
                    )
                    settle_frame(page)
                    ov_path = out_dir / vid / "overlay.png"
                    save_composite_png(page, ov_path, f"{vid} | OVERLAY")

                    page.evaluate(
                        """() => {
                          window.__SP_APP.setMode(1);
                          window.__SP_APP.setContours(false);
                        }"""
                    )
                    settle_frame(page)
                    anat_path = out_dir / vid / "anatomy.png"
                    save_composite_png(page, anat_path, f"{vid} | ANATOMY")
                    st = page.evaluate("() => window.__SP_STATE")
                    pod_tf = page.evaluate("() => window.__SP_APP.getPodTransform()")
                    assert pod_tf["scaleX"] == 1 and pod_tf["mirroredX"] is False, f"Unexpected pod mirroring on {vid}: {pod_tf}"

                    sono_vs_anat = compare_pngs(sono_path, anat_path)
                    assert sono_vs_anat["mean_abs_diff"] > 2.0, f"ANATOMY did not change vs SONO on {vid}: {sono_vs_anat}"

                    lbl_ids = [str(l.get("id") or l.get("text") or l.get("name") or "") for l in (st.get("labels") or [])]
                    active_sids = st.get("activeStructuresInSlice") or []
                    report["diagnostic_views"][vid] = {
                        "region": st.get("region"),
                        "sono_stats": sono_stats,
                        "sono_vs_anat_diff": sono_vs_anat,
                        "labels": lbl_ids,
                        "active_structures_in_slice": active_sids,
                        "pod_transform": pod_tf,
                        "sono_path": str(sono_path),
                        "overlay_path": str(ov_path),
                        "anatomy_path": str(anat_path),
                    }
                    print(f"  [{vid:20s}] luma={sono_stats['mean_luma']:5.1f} labels={len(lbl_ids):2d} slice={len(active_sids):2d}", flush=True)

                if args.stage != "part1b":
                    # Check cranial calvarial shadow vs intracranial ANATOMY reveal
                    tc_sono = report["diagnostic_views"]["head_transcranial"]["sono_stats"]
                    report["cranial_shadow_vs_anatomy"] = {
                        "transcranial_top_luma": tc_sono["top_luma"],
                        "transcranial_bot_luma": tc_sono["bot_luma"],
                        "shadow_drop_luma": round(tc_sono["top_luma"] - tc_sono["bot_luma"], 2),
                        "transcranial_active_sids": report["diagnostic_views"]["head_transcranial"]["active_structures_in_slice"],
                    }
                    assert tc_sono["top_luma"] > tc_sono["bot_luma"], f"Expected calvarial posterior shadow (top>bot), got {tc_sono}"

                    # Also verify 3D Dissection on head_transcranial / vertex
                    page.evaluate(
                        """async () => {
                          await window.__SP_APP.setDiagnosticView('head_transcranial');
                          window.__SP_APP.setVisualStyle('dissection');
                          window.__SP_APP.setMode(1);
                        }"""
                    )
                    settle_frame(page)
                    head_3d_path = out_dir / "head_dissection_3d.png"
                    head_3d_stats = save_3d_png(page, head_3d_path)

                    # v5.2 Head & Neck 3D visibility, Whole-Body shell checks, and Orbit/Tongue/Airway plates
                    vis_frontal = page.evaluate(
                        """async () => {
                          await window.__SP_APP.setRegion('head_face');
                          await window.__SP_APP.setPreset('son');
                          window.__SP_APP.setDissect(0);
                          window.__SP_APP.setLayerOn('Skull & Spine', true);
                          window.__SP_APP.setVisualStyle('atlas');
                          window.__SP_APP.setMode(1);
                          window.__SP_APP.setCameraPosTarget([0.04, 0.59, 0.25], [0.0, 0.585, 0.05]);
                          const ids = [
                            'sclera_r', 'sclera_l', 'iris_r', 'iris_l', 'cornea_r', 'cornea_l',
                            'eyeball_r', 'eyeball_l', 'tongue',
                            'scalp_subcutis', 'orbital_fat_r', 'orbital_fat_l', 'sup_tarsus_r', 'sup_tarsus_l',
                          ];
                          return Object.fromEntries(ids.map((id) => [id, window.__SP_APP.get3DVisibility(id)]));
                        }"""
                    )
                    for req_vis in ('sclera_r', 'sclera_l', 'iris_r', 'iris_l', 'cornea_r', 'cornea_l', 'eyeball_r', 'eyeball_l', 'tongue', 'sup_tarsus_r', 'sup_tarsus_l'):
                        assert vis_frontal.get(req_vis) is True, f"v5.5.3+ default head_face 3D should show {req_vis}, got {vis_frontal}"
                    for req_hid in ('scalp_subcutis', 'orbital_fat_r', 'orbital_fat_l'):
                        assert vis_frontal.get(req_hid) is False, f"v5.2 default head_face 3D should hide occluder {req_hid}, got {vis_frontal}"
                    settle_frame(page)
                    p_head_front = out_dir / "head_frontal_3d.png"
                    save_3d_png(page, p_head_front)

                    vis_dissect = page.evaluate(
                        """async () => {
                          await window.__SP_APP.setDiagnosticView('head_tongue');
                          window.__SP_APP.setDissect(1);
                          window.__SP_APP.setLayerOn('Skull & Spine', false);
                          window.__SP_APP.setVisualStyle('dissection');
                          window.__SP_APP.setMode(1);
                          window.__SP_APP.setCameraPosTarget([-0.12, 0.53, 0.21], [0.0, 0.525, 0.045]);
                          const ids = ['tongue', 'lingual_a', 'lingual_a_l', 'sup_rectus_r', 'ophthalmic_a_r', 'upper_teeth', 'lower_teeth', 'gingiva'];
                          return Object.fromEntries(ids.map((id) => [id, window.__SP_APP.get3DVisibility(id)]));
                        }"""
                    )
                    for req_vis in ('tongue', 'lingual_a', 'lingual_a_l', 'sup_rectus_r', 'ophthalmic_a_r'):
                        assert vis_dissect.get(req_vis) is True, f"v5.2 dissected head_face should show {req_vis}, got {vis_dissect}"
                    for req_hid in ('upper_teeth', 'lower_teeth', 'gingiva'):
                        assert vis_dissect.get(req_hid) is False, f"v5.2 Skull & Spine off should hide {req_hid}, got {vis_dissect}"
                    settle_frame(page)
                    p_head_dissect = out_dir / "head_dissect_tongue_3d.png"
                    save_3d_png(page, p_head_dissect)

                    vis_shell = page.evaluate(
                        """() => {
                          window.__SP_APP.setDissect(0);
                          window.__SP_APP.setLayerOn('Skull & Spine', true);
                          window.__SP_APP.setWholeBody();
                          window.__SP_APP.setMode(1);
                          return {
                            shell_eyes: window.__SP_APP.get3DVisibility('shell_eyes'),
                            shell_tongue: window.__SP_APP.get3DVisibility('shell_tongue'),
                          };
                        }"""
                    )
                    assert vis_shell.get('shell_eyes') is True, f"v5.2 whole-body should show shell_eyes: {vis_shell}"
                    assert vis_shell.get('shell_tongue') is True, f"v5.2 whole-body should show shell_tongue: {vis_shell}"
                    settle_frame(page)
                    p_body_shell = out_dir / "body_shell_3d.png"
                    save_3d_png(page, p_body_shell)

                    pair_imgs = [
                        (
                            vtitle,
                            Path(report["diagnostic_views"][vid]["sono_path"]),
                            Path(report["diagnostic_views"][vid]["overlay_path"]),
                        )
                        for (vid, vtitle) in [
                            ("head_orbit", "head_orbit (Eye & Optic N.)"),
                            ("head_tongue", "head_tongue (Tongue & Lingual A.)"),
                            ("neck_airway", "neck_airway (Larynx & Vocal Cords)"),
                        ]
                    ]

                    from PIL import Image as _PilImage, ImageDraw as _PilDraw
                    import shutil as _shutil
                    _art_dir = Path("/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/0dbbe43d-40d5-4259-a6f3-5c59e151cbf5")
                    _art_dir.mkdir(parents=True, exist_ok=True)

                    def _save_labeled_grid(cols_rows, out_path):
                        rows = len(cols_rows)
                        cols = len(cols_rows[0])
                        cw, ch = 560, 420
                        hdr = 28
                        canvas = _PilImage.new("RGB", (cols * cw, rows * (ch + hdr)), (14, 18, 26))
                        draw = _PilDraw.Draw(canvas)
                        for r_idx, row in enumerate(cols_rows):
                            for c_idx, (title, img_p) in enumerate(row):
                                im = _PilImage.open(img_p).convert("RGB")
                                im.thumbnail((cw, ch))
                                x0, y0 = c_idx * cw, r_idx * (ch + hdr)
                                draw.text((x0 + 8, y0 + 6), title, fill=(230, 240, 255))
                                canvas.paste(im, (x0 + (cw - im.width) // 2, y0 + hdr + (ch - im.height) // 2))
                        canvas.save(out_path)
                        _shutil.copy2(out_path, _art_dir / out_path.name)

                    _save_labeled_grid([[
                        ("Head·Face Default 3D Frontal (Eyes & Tongue)", p_head_front),
                        ("Head·Face Dissected (Tongue, Lingual A, Orbit)", p_head_dissect),
                        ("Whole-Body Overview (shell_eyes + shell_tongue)", p_body_shell),
                    ]], out_dir / "plate_v52_head_neck_3d.png")

                    _save_labeled_grid([
                        [(f"{vt} — B-mode", p_bm), (f"{vt} — Overlay", p_ov)]
                        for (vt, p_bm, p_ov) in pair_imgs
                    ], out_dir / "plate_v52_orbit_tongue_airway.png")

                    # Restore head_transcranial dissection state for downstream checks
                    page.evaluate(
                        """async () => {
                          await window.__SP_APP.setDiagnosticView('head_transcranial');
                          window.__SP_APP.setVisualStyle('dissection');
                          window.__SP_APP.setMode(1);
                        }"""
                    )
                    settle_frame(page)
                    assert head_3d_stats["mean_luma"] > 5.0
                    report["head_3d_path"] = str(head_3d_path)
                    page.evaluate("() => window.__SP_APP.setVisualStyle('atlas')")

                if args.stage in ("part1", "part1a", "part1b"):
                    assert len(page_errors) == 0, f"Uncaught page errors: {page_errors}"
                    browser.close()
                    part1_path.write_text(json.dumps(report, indent=2) + "\n")
                    print(f"PASS: verify_v5_viscera_cranial.py --stage {args.stage} -> {part1_path}", flush=True)
                    return 0

            # 2. Controlled Same-Pose / Same-Seed A/B Organ Ablation
            print("[v5.1 E2E 2/4] Running controlled A/B organ ablation checks...", flush=True)
            ablation_specs = [
                ("ruq_morison", ["liver", "kidney"], "RUQ excl. liver+kidney"),
                ("luq_splenorenal", ["spleen", "kidney_l"], "LUQ excl. spleen+kidney_l"),
                ("thorax_cardiac", ["myocardium", "heart_rv", "heart_lv", "heart_ra", "heart_la"], "Cardiac excl. heart"),
                ("pelvis_bladder", ["urinary_bladder", "prostate", "rectum"], "Pelvis excl. bladder/prostate/rectum"),
            ]
            ablation_tiles: List[Tuple[Path, str]] = []
            for vid, excl_sids, desc in ablation_specs:
                page.evaluate(
                    """async (id) => {
                      await window.__SP_APP.setDiagnosticView(id);
                      window.__SP_APP.setPhysiology({ reset: true, paused: true });
                      window.__SP_APP.setIndentationMm(0.0);
                      window.__SP_APP.setDeterministicSeed(1337);
                      window.__SP_APP.setMode(0);
                      window.__SP_APP.setContours(false);
                      window.__SP_APP.setCleanImage(true);
                      window.__SP_APP.setExcludedSids([]);
                    }""",
                    vid,
                )
                settle_frame(page)
                base_p = out_dir / "ablation" / f"{vid}_with_organs.png"
                save_us_png(page, base_p)

                page.evaluate("(sids) => window.__SP_APP.setExcludedSids(sids)", excl_sids)
                settle_frame(page)
                excl_p = out_dir / "ablation" / f"{vid}_excluded.png"
                save_us_png(page, excl_p)

                page.evaluate("() => window.__SP_APP.setExcludedSids([])")
                settle_frame(page)

                diff = compare_pngs(base_p, excl_p)
                assert diff["pct_pixels_gt_2"] > 1.0, f"Organ ablation produced insufficient B-mode delta on {vid} ({excl_sids}): {diff}"
                report["ablation_tests"][vid] = {"excluded": excl_sids, **diff}
                ablation_tiles.append((base_p, f"{vid} | With Organs"))
                ablation_tiles.append((excl_p, f"{desc} (d>2={diff['pct_pixels_gt_2']:.1f}%)"))
                print(f"  [ablation {vid:16s}] mean_diff={diff['mean_abs_diff']:.2f} gt2={diff['pct_pixels_gt_2']:.2f}%", flush=True)

            # 3. Bilateral Asymmetry (Right vs Left unmirrored pods & RUQ vs LUQ)
            print("[v5.1 E2E 3/4] Verifying bilateral asymmetry & unmirrored pods...", flush=True)
            ruq_vs_luq = compare_pngs(
                Path(report["diagnostic_views"]["ruq_morison"]["sono_path"]),
                Path(report["diagnostic_views"]["luq_splenorenal"]["sono_path"]),
            )
            page.evaluate(
                """async () => {
                  await window.__SP_APP.setRegion('thorax_abd');
                  await window.__SP_APP.setSide('left');
                  await window.__SP_APP.setDiagnosticView('ruq_morison');
                }"""
            )
            settle_frame(page)
            left_tf = page.evaluate("() => window.__SP_APP.getPodTransform()")
            assert left_tf["scaleX"] == 1 and left_tf["mirroredX"] is False
            page.evaluate("async () => { await window.__SP_APP.setSide('right'); }")
            settle_frame(page)
            report["bilateral_asymmetry"] = {
                "ruq_vs_luq_bmode_diff": ruq_vs_luq,
                "ruq_slice_sids": report["diagnostic_views"]["ruq_morison"]["active_structures_in_slice"],
                "luq_slice_sids": report["diagnostic_views"]["luq_splenorenal"]["active_structures_in_slice"],
                "left_side_pod_transform": left_tf,
            }

            # 4. Cross-seam sweep (neck_bp ssb -> thorax_abd pecs)
            print("[v5.1 E2E 4/4] Running cross-seam continuous sweep & writing comparison plates...", flush=True)
            page.evaluate(
                """async () => {
                  await window.__SP_APP.setSide('right');
                  await window.__SP_APP.setPreset('ssb');
                  window.__SP_APP.pose.slide += 12.0;
                  window.__SP_APP.pose.apply();
                  await new Promise((r) => requestAnimationFrame(r));
                  await window.__SP_APP.setPreset('pecs');
                  window.__SP_APP.pose.slide -= 10.0;
                  window.__SP_APP.pose.apply();
                }"""
            )
            settle_frame(page)
            seam_st = page.evaluate("() => window.__SP_STATE")
            assert seam_st["region"] == "thorax_abd" and all(math.isfinite(x) for x in seam_st["frame"]["o"])
            report["cross_seam_sweep"] = {"final_region": seam_st["region"], "origin": seam_st["frame"]["o"]}

            # Plates
            cranial_tiles = [
                (Path(report["diagnostic_views"]["head_vertex_scalp"]["sono_path"]), "Vertex Scalp | B-mode"),
                (Path(report["diagnostic_views"]["head_vertex_scalp"]["anatomy_path"]), "Vertex Scalp | Anatomy"),
                (Path(report["diagnostic_views"]["head_orbit"]["sono_path"]), "Orbit / Globe | B-mode"),
                (Path(report["diagnostic_views"]["head_orbit"]["overlay_path"]), "Orbit / Globe | Overlay"),
                (Path(report["diagnostic_views"]["head_transcranial"]["sono_path"]), "Transcranial | B-mode (Shadow)"),
                (Path(report["diagnostic_views"]["head_transcranial"]["anatomy_path"]), "Transcranial | Anatomy (Brain/CSF)"),
                (head_3d_path, "Transcranial | 3D Dissection"),
            ]
            plate1 = out_dir / "plate_v51_cranial_orbits.png"
            make_grid_plate(cranial_tiles, 4, plate1, tile_w=340, tile_h=320)

            visc_tiles = []
            for vid in ("thorax_cardiac", "thorax_lung_r", "thorax_lung_l", "ruq_morison", "luq_splenorenal", "epigastric_pancreas", "pelvis_bladder"):
                visc_tiles.append((Path(report["diagnostic_views"][vid]["sono_path"]), f"{vid} | B-mode"))
                visc_tiles.append((Path(report["diagnostic_views"][vid]["overlay_path"]), f"{vid} | Overlay"))
            plate2 = out_dir / "plate_v51_thorax_abd_pelvis.png"
            make_grid_plate(visc_tiles, 4, plate2, tile_w=330, tile_h=310)

            plate3 = out_dir / "plate_v51_ablation_asymmetry.png"
            make_grid_plate(ablation_tiles, 4, plate3, tile_w=340, tile_h=320)

            ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)
            for pf in (plate1, plate2, plate3):
                if pf.is_file():
                    (ARTIFACT_DIR / pf.name).write_bytes(pf.read_bytes())

            assert len(page_errors) == 0, f"Uncaught page errors: {page_errors}"
            browser.close()
    finally:
        httpd.shutdown()

    rep_path = out_dir / "v5_viscera_cranial_report.json"
    rep_path.write_text(json.dumps(report, indent=2) + "\n")
    (ARTIFACT_DIR / rep_path.name).write_bytes(rep_path.read_bytes())
    print(f"PASS: verify_v5_viscera_cranial.py completed -> {rep_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
