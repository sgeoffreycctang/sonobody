#!/usr/bin/env python3
"""Playwright E2E verification for click-on-label structure highlighting (3D + 2D #hud).

Checks:
1. Desktop 1440x860 (`isb` & `pelvis_bladder`): clicking a rendered #hud label pill sets
   __SP_APP.getSelectedStructureId(), reveals #structIdOverlay3d + #structIdBeacon3d,
   visibly highlights the 3D mesh (`#view3d` pct_pixels_gt_2 > 0.05%), updates `#hud` 2D
   contour/pill even with `#contourToggle` unchecked, and produces ZERO WebGL2 B-mode leak
   (`max_abs_diff == 0`).
2. Hidden 3D layer temporary reveal & restore: unchecking a layer in `#layers`, clicking
   a matching `#hud` label temporarily reveals its 3D mesh (`Revealed in 3D` badge) and
   clicking the same label again restores deselected state.
3. Mobile 50/50 split (390x844): tapping a label pill highlights top 3D + bottom 2D HUD
   without disturbing the 50/50 split, and `#structIdClearBtn` (`✕`) clears cleanly.
4. Exam Mode suppression: unrevealed Exam Mode empties `getRenderedLabelBoxes()` and hides
   `#structIdOverlay3d`.
"""

from __future__ import annotations

import functools
import http.server
import json
import mimetypes
import socketserver
import threading
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
DIST_DIR = ROOT / "dist"
SCREENSHOT_PATH = Path(
    "/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/"
    "4d3731f5-25b6-4953-8800-d28e83720233/label_click_highlight_verified.png"
)


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args) -> None:  # noqa: A002
        return


class ReusableTCPServer(socketserver.TCPServer):
    allow_reuse_address = True


def start_dist_server() -> tuple[ReusableTCPServer, str]:
    mimetypes.add_type("application/javascript", ".js")
    mimetypes.add_type("application/wasm", ".wasm")
    mimetypes.add_type("model/gltf-binary", ".glb")
    handler = functools.partial(QuietHandler, directory=str(DIST_DIR))
    httpd = ReusableTCPServer(("127.0.0.1", 0), handler)
    port = httpd.server_address[1]
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    return httpd, f"http://127.0.0.1:{port}"


def wait_app_ready(page) -> None:
    page.wait_for_function(
        """() => {
          const ld = document.getElementById('loading');
          return Boolean(
            window.__SP_APP &&
            window.__SP_APP.sim &&
            window.__SP_APP.display &&
            window.__SP_APP.getRenderedLabelBoxes &&
            (!ld || getComputedStyle(ld).display === 'none')
          );
        }""",
        timeout=90000,
    )
    wait_frames(page, 6)


def wait_frames(page, n: int = 4) -> None:
    page.evaluate(
        """(count) => new Promise(resolve => {
          let left = count;
          const step = () => {
            if (--left <= 0) resolve();
            else requestAnimationFrame(step);
          };
          requestAnimationFrame(step);
        })""",
        n,
    )
    page.wait_for_timeout(180)


def read_gl_panel_rgba(page, selector: str) -> dict:
    return page.evaluate(
        """(sel) => {
          const el = document.querySelector(sel);
          const canvas = document.getElementById('gl');
          const gl = canvas.getContext('webgl2');
          const r = el.getBoundingClientRect();
          const dpr = Math.min(window.devicePixelRatio || 1, 2);
          const x = Math.max(0, Math.round(r.left * dpr));
          const y = Math.max(0, Math.round((window.innerHeight - r.bottom) * dpr));
          const w = Math.max(16, Math.min(canvas.width - x, Math.round(r.width * dpr)));
          const h = Math.max(16, Math.min(canvas.height - y, Math.round(r.height * dpr)));
          const buf = new Uint8Array(w * h * 4);
          gl.readPixels(x, y, w, h, gl.RGBA, gl.UNSIGNED_BYTE, buf);
          return { w, h, data: Array.from(buf) };
        }""",
        selector,
    )


def capture_snapshot_hashes(page) -> None:
    """Store baseline #view3d, #viewUS (raw WebGL2 B-mode), and #hud 2D buffers in window."""
    page.evaluate(
        """() => {
          const canvas = document.getElementById('gl');
          const gl = canvas.getContext('webgl2');
          const readPanel = (sel) => {
            const r = document.querySelector(sel).getBoundingClientRect();
            const dpr = Math.min(window.devicePixelRatio || 1, 2);
            const x = Math.max(0, Math.round(r.left * dpr));
            const y = Math.max(0, Math.round((window.innerHeight - r.bottom) * dpr));
            const w = Math.max(16, Math.min(canvas.width - x, Math.round(r.width * dpr)));
            const h = Math.max(16, Math.min(canvas.height - y, Math.round(r.height * dpr)));
            const buf = new Uint8Array(w * h * 4);
            gl.readPixels(x, y, w, h, gl.RGBA, gl.UNSIGNED_BYTE, buf);
            return { w, h, buf };
          };
          const hud = document.getElementById('hud');
          const hctx = hud.getContext('2d');
          const hudImg = hctx.getImageData(0, 0, hud.width, hud.height);
          window.__HL_BASE = {
            v3: readPanel('#view3d'),
            us: readPanel('#viewUS'),
            hud: { w: hud.width, h: hud.height, buf: new Uint8Array(hudImg.data) },
          };
        }"""
    )


def diff_against_baseline(page) -> dict:
    return page.evaluate(
        """() => {
          const canvas = document.getElementById('gl');
          const gl = canvas.getContext('webgl2');
          const readPanel = (sel) => {
            const r = document.querySelector(sel).getBoundingClientRect();
            const dpr = Math.min(window.devicePixelRatio || 1, 2);
            const x = Math.max(0, Math.round(r.left * dpr));
            const y = Math.max(0, Math.round((window.innerHeight - r.bottom) * dpr));
            const w = Math.max(16, Math.min(canvas.width - x, Math.round(r.width * dpr)));
            const h = Math.max(16, Math.min(canvas.height - y, Math.round(r.height * dpr)));
            const buf = new Uint8Array(w * h * 4);
            gl.readPixels(x, y, w, h, gl.RGBA, gl.UNSIGNED_BYTE, buf);
            return { w, h, buf };
          };
          const compare = (a, b) => {
            if (a.w !== b.w || a.h !== b.h) return { error: 'size_mismatch', a: [a.w, a.h], b: [b.w, b.h] };
            const nPx = a.w * a.h;
            let maxDiff = 0;
            let gt2 = 0;
            let gt0 = 0;
            for (let i = 0; i < a.buf.length; i += 4) {
              const d = Math.max(
                Math.abs(a.buf[i] - b.buf[i]),
                Math.abs(a.buf[i + 1] - b.buf[i + 1]),
                Math.abs(a.buf[i + 2] - b.buf[i + 2]),
                Math.abs(a.buf[i + 3] - b.buf[i + 3]),
              );
              if (d > maxDiff) maxDiff = d;
              if (d > 0) gt0++;
              if (d > 2) gt2++;
            }
            return {
              maxAbsDiff: maxDiff,
              changedPxGt0: gt0,
              pctGt2: Number(((gt2 / Math.max(1, nPx)) * 100).toFixed(4)),
            };
          };
          const hud = document.getElementById('hud');
          const hctx = hud.getContext('2d');
          const hudImg = hctx.getImageData(0, 0, hud.width, hud.height);
          return {
            view3d: compare(window.__HL_BASE.v3, readPanel('#view3d')),
            viewUS_bmode: compare(window.__HL_BASE.us, readPanel('#viewUS')),
            hud2d: compare(window.__HL_BASE.hud, { w: hud.width, h: hud.height, buf: new Uint8Array(hudImg.data) }),
          };
        }"""
    )


def pick_label_box(page, preferred_ids: list[str] | None = None, preferred_cats: list[str] | None = None) -> dict:
    boxes = page.evaluate("() => window.__SP_APP.getRenderedLabelBoxes()")
    assert boxes and len(boxes) > 0, "Expected non-empty rendered label boxes on #hud"
    if preferred_ids:
        for pid in preferred_ids:
            for b in boxes:
                if b["id"] == pid:
                    return b
    if preferred_cats:
        for cat in preferred_cats:
            for b in boxes:
                if b["category"] == cat:
                    return b
    return boxes[0]


def click_box(page, box: dict) -> None:
    us_rect = page.evaluate(
        """() => {
          const r = document.getElementById('viewUS').getBoundingClientRect();
          return { left: r.left, top: r.top };
        }"""
    )
    cx = us_rect["left"] + box["x"] + box["w"] * 0.5
    cy = us_rect["top"] + box["y"] + box["h"] * 0.5
    page.mouse.click(cx, cy)
    wait_frames(page, 6)


def test_desktop_preset(
    page,
    preset_id: str,
    preferred_ids: list[str],
    save_shot: bool = False,
    is_diag: bool = False,
) -> dict:
    page.evaluate(
        """async ({ pid, isDiag }) => {
          if (isDiag) await window.__SP_APP.setDiagnosticView(pid);
          else await window.__SP_APP.setPreset(pid);
          window.__SP_APP.setPhysiology({ paused: true, respiration: false, cardiac: false, vein: false, reset: true });
          const seedChk = document.getElementById('deterministicSeedChk');
          if (seedChk && !seedChk.checked) seedChk.click();
          const cChk = document.getElementById('contourToggle');
          if (cChk && cChk.checked) cChk.click();
        }""",
        {"pid": preset_id, "isDiag": is_diag},
    )
    wait_frames(page, 10)
    # Wait for labels belonging to the requested view/preset
    page.wait_for_function(
        """(ids) => {
          const boxes = window.__SP_APP.getRenderedLabelBoxes();
          return boxes.length > 0 && (!ids.length || boxes.some((b) => ids.includes(b.id)));
        }""",
        arg=preferred_ids,
        timeout=30000,
    )
    wait_frames(page, 4)

    box = pick_label_box(page, preferred_ids=preferred_ids)
    # Hover first to confirm pointer cursor affordance
    us_rect = page.evaluate("() => { const r = document.getElementById('viewUS').getBoundingClientRect(); return { left: r.left, top: r.top }; }")
    page.mouse.move(us_rect["left"] + box["x"] + box["w"] * 0.5, us_rect["top"] + box["y"] + box["h"] * 0.5)
    wait_frames(page, 3)
    hover_cursor = page.evaluate("() => document.getElementById('viewUS').style.cursor")
    assert hover_cursor == "pointer", f"[{preset_id}] expected cursor=pointer on label hover, got {hover_cursor!r}"
    # Move mouse away before taking baseline so hover border/tooltip aren't in baseline
    page.mouse.move(us_rect["left"] + 4, us_rect["top"] + 4)
    wait_frames(page, 4)

    capture_snapshot_hashes(page)
    click_box(page, box)

    sel_id = page.evaluate("() => window.__SP_APP.getSelectedStructureId()")
    assert sel_id == box["id"], f"[{preset_id}] expected selectedStructureId={box['id']}, got {sel_id}"

    ui_state = page.evaluate(
        """() => {
          const ovl = document.getElementById('structIdOverlay3d');
          const beacon = document.getElementById('structIdBeacon3d');
          const title = document.getElementById('structIdTitle3d');
          const sub = document.getElementById('structIdSub3d');
          const r3 = document.getElementById('view3d').getBoundingClientRect();
          const br = beacon.getBoundingClientRect();
          return {
            ovlHidden: ovl.hidden,
            beaconHidden: beacon.hidden,
            titleText: title.textContent,
            subText: sub.textContent,
            beaconLeftPx: br.left - r3.left,
            beaconTopPx: br.top - r3.top,
            r3W: r3.width,
            r3H: r3.height,
          };
        }"""
    )
    assert not ui_state["ovlHidden"], f"[{preset_id}] #structIdOverlay3d stayed hidden"
    assert ui_state["titleText"], f"[{preset_id}] #structIdTitle3d empty"
    assert not ui_state["beaconHidden"], f"[{preset_id}] #structIdBeacon3d stayed hidden"

    diffs = diff_against_baseline(page)
    if save_shot:
        SCREENSHOT_PATH.parent.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(SCREENSHOT_PATH), timeout=45000, animations="disabled")
    print(f"[{preset_id}] label={box['text']!r} id={box['id']!r} title={ui_state['titleText']!r} diffs={json.dumps(diffs)} beacon=({ui_state['beaconLeftPx']:.1f},{ui_state['beaconTopPx']:.1f})")
    assert diffs["viewUS_bmode"]["maxAbsDiff"] == 0, (
        f"[{preset_id}] B-mode pixel LEAK detected! {diffs['viewUS_bmode']}"
    )
    assert diffs["view3d"]["pctGt2"] > 0.05, (
        f"[{preset_id}] Expected visible 3D highlight change (>0.05%), got {diffs['view3d']}"
    )
    assert diffs["hud2d"]["pctGt2"] > 0.05, (
        f"[{preset_id}] Expected visible #hud highlight change (>0.05%), got {diffs['hud2d']}"
    )

    # Click the same label again to toggle off
    click_box(page, box)
    assert page.evaluate("() => window.__SP_APP.getSelectedStructureId()") is None, (
        f"[{preset_id}] clicking active label again should clear selection"
    )
    assert page.evaluate("() => document.getElementById('structIdOverlay3d').hidden"), (
        f"[{preset_id}] #structIdOverlay3d should hide after toggle-off"
    )

    return {
        "preset": preset_id,
        "clickedLabel": box["text"],
        "structureId": box["id"],
        "title": ui_state["titleText"],
        "diffs": diffs,
        "beacon": {"left": round(ui_state["beaconLeftPx"], 1), "top": round(ui_state["beaconTopPx"], 1)},
    }


def main() -> None:
    httpd, url = start_dist_server()
    errors: list[str] = []
    report: dict = {}
    t0 = time.time()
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
                    "--no-sandbox",
                ],
            )
            try:
                ctx = browser.new_context(viewport={"width": 1440, "height": 860}, device_scale_factor=1)
                page = ctx.new_page()
                page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
                page.on(
                    "console",
                    lambda msg: errors.append(f"console.{msg.type}: {msg.text}")
                    if msg.type == "error" and "ERR_CONNECTION" not in msg.text
                    else None,
                )

                page.goto(url, wait_until="domcontentloaded", timeout=60000)
                wait_app_ready(page)

                # 1. Desktop ISB (save screenshot while C5 / middle_scalene / IJV highlighted)
                report["isb"] = test_desktop_preset(
                    page, "isb", ["bp_c5", "middle_scalene", "anterior_scalene", "ijv", "common_carotid"], save_shot=True
                )

                # 2. Desktop pelvis_bladder (diagnostic view: lumen ↔ parent organ highlight)
                report["pelvis_bladder"] = test_desktop_preset(
                    page,
                    "pelvis_bladder",
                    ["urinary_bladder", "urinary_bladder_lumen", "prostate", "rectum"],
                    save_shot=False,
                    is_diag=True,
                )

                # 3. Hidden 3D layer temporary reveal & restore
                page.evaluate(
                    """async () => {
                      await window.__SP_APP.setPreset('isb');
                      window.__SP_APP.setPhysiology({ paused: true, respiration: false, cardiac: false, vein: false, reset: true });
                    }"""
                )
                wait_frames(page, 8)
                page.wait_for_function("() => window.__SP_APP.getRenderedLabelBoxes().length > 0", timeout=30000)
                boxes = page.evaluate("() => window.__SP_APP.getRenderedLabelBoxes()")
                # Find a label whose category maps to a checkbox in #layers (prefer fascia, else muscle/nerve)
                chosen_cat = None
                chosen_box = None
                layer_info = page.evaluate(
                    """() => Array.from(document.querySelectorAll('#layers label')).map((lbl, idx) => ({
                      idx,
                      text: lbl.textContent.trim().toLowerCase(),
                      checked: lbl.querySelector('input').checked,
                    }))"""
                )
                cat_to_layer_kw = [
                    ("fascia", "fascia"),
                    ("muscle", "muscle"),
                    ("nerve", "nerve"),
                    ("artery", "arter"),
                    ("vein", "vein"),
                ]
                for cat, kw in cat_to_layer_kw:
                    b = next((x for x in boxes if x["category"] == cat), None)
                    ly = next((x for x in layer_info if kw in x["text"]), None)
                    if b and ly and ly["checked"]:
                        chosen_cat = (cat, ly["idx"], ly["text"])
                        chosen_box = b
                        break
                assert chosen_box is not None and chosen_cat is not None, f"Could not pair label+layer: {layer_info}"
                cat_name, layer_idx, layer_text = chosen_cat
                # Uncheck that layer checkbox in #layers
                page.evaluate(
                    "(idx) => { const inp = document.querySelectorAll('#layers label input')[idx]; if (inp.checked) inp.click(); }",
                    layer_idx,
                )
                wait_frames(page, 4)
                click_box(page, chosen_box)
                sub_text = page.evaluate("() => document.getElementById('structIdSub3d').textContent")
                assert "Revealed in 3D" in sub_text, f"Expected 'Revealed in 3D' in #structIdSub3d, got {sub_text!r}"
                # Toggle off via Escape key
                page.keyboard.press("Escape")
                wait_frames(page, 4)
                assert page.evaluate("() => window.__SP_APP.getSelectedStructureId()") is None
                assert page.evaluate("() => document.getElementById('structIdOverlay3d').hidden")
                # Re-check layer
                page.evaluate(
                    "(idx) => { const inp = document.querySelectorAll('#layers label input')[idx]; if (!inp.checked) inp.click(); }",
                    layer_idx,
                )
                report["hiddenLayerReveal"] = {
                    "category": cat_name,
                    "layerText": layer_text,
                    "labelText": chosen_box["text"],
                    "structureId": chosen_box["id"],
                    "subText": sub_text,
                }

                # 4. Exam Mode suppression guard
                page.click("#examModeBtn")
                wait_frames(page, 5)
                exam_boxes = page.evaluate("() => window.__SP_APP.getRenderedLabelBoxes().length")
                exam_ovl_hidden = page.evaluate("() => document.getElementById('structIdOverlay3d').hidden")
                assert exam_boxes == 0, f"Expected 0 label boxes during unrevealed Exam Mode, got {exam_boxes}"
                assert exam_ovl_hidden, "Expected #structIdOverlay3d hidden during unrevealed Exam Mode"
                page.click("#examModeBtn")
                wait_frames(page, 4)
                report["examGuard"] = {"boxes": exam_boxes, "overlayHidden": exam_ovl_hidden}
                ctx.close()

                # 5. Mobile 50/50 split (390x844) tap-on-label + #structIdClearBtn
                m_ctx = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True)
                m_page = m_ctx.new_page()
                m_page.on("pageerror", lambda e: errors.append(f"mobile pageerror: {e}"))
                m_page.goto(url, wait_until="domcontentloaded", timeout=60000)
                wait_app_ready(m_page)
                m_page.evaluate("() => window.__SP_APP.setPhysiology({ paused: true, respiration: false, cardiac: false, vein: false, reset: true })")
                wait_frames(m_page, 6)
                m_page.wait_for_function("() => window.__SP_APP.getRenderedLabelBoxes().length > 0", timeout=30000)
                split_before = m_page.evaluate(
                    """() => ({
                      h3: document.getElementById('view3d').getBoundingClientRect().height,
                      hu: document.getElementById('viewUS').getBoundingClientRect().height,
                    })"""
                )
                m_box = pick_label_box(m_page, preferred_ids=["bp_c5", "middle_scalene", "anterior_scalene", "ijv"])
                click_box(m_page, m_box)
                m_sel = m_page.evaluate("() => window.__SP_APP.getSelectedStructureId()")
                assert m_sel == m_box["id"], f"[mobile] expected {m_box['id']}, got {m_sel}"
                assert not m_page.evaluate("() => document.getElementById('structIdOverlay3d').hidden")
                split_after = m_page.evaluate(
                    """() => ({
                      h3: document.getElementById('view3d').getBoundingClientRect().height,
                      hu: document.getElementById('viewUS').getBoundingClientRect().height,
                    })"""
                )
                assert abs(split_before["h3"] - split_after["h3"]) <= 1
                assert abs(split_before["hu"] - split_after["hu"]) <= 1
                m_page.click("#structIdClearBtn")
                wait_frames(m_page, 4)
                assert m_page.evaluate("() => window.__SP_APP.getSelectedStructureId()") is None
                assert m_page.evaluate("() => document.getElementById('structIdOverlay3d').hidden")
                report["mobile"] = {
                    "clickedLabel": m_box["text"],
                    "structureId": m_box["id"],
                    "splitBefore": split_before,
                    "splitAfter": split_after,
                }
                m_ctx.close()
            finally:
                browser.close()
    finally:
        httpd.shutdown()

    assert not errors, f"Console/page errors detected: {errors}"
    report["elapsedSec"] = round(time.time() - t0, 2)
    report["errors"] = errors
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
