#!/usr/bin/env python3
"""Verify universal mobile/portrait 50/50 split (390x844 + 980x2040 Desktop-site),
pinned 2-row header, #ppHideBtn / #hideControlsBtn, overlays hide/restore,
and desktop 1440x860 parity on built dist/."""

from __future__ import annotations

import functools
import http.server
import json
import mimetypes
import socketserver
import sys
import threading
from pathlib import Path
from typing import List

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
DIST_DIR = ROOT / "dist"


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
            (!ld || getComputedStyle(ld).display === 'none')
          );
        }""",
        timeout=90000,
    )
    page.evaluate(
        """() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(() => requestAnimationFrame(resolve))))"""
    )
    page.wait_for_timeout(400)


def panel_pixel_stats(page, selector: str) -> dict:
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
          let nonBlack = 0;
          let sum = 0;
          const total = w * h;
          const step = Math.max(1, Math.floor(total / 4000));
          let sampled = 0;
          for (let i = 0; i < total; i += step) {
            const p = i * 4;
            const lum = buf[p] + buf[p + 1] + buf[p + 2];
            sum += lum;
            if (lum > 18) nonBlack++;
            sampled++;
          }
          return {
            x, y, w, h,
            nonBlackRatio: nonBlack / Math.max(1, sampled),
            meanRgbSum: sum / Math.max(1, sampled),
          };
        }""",
        selector,
    )


def wait_drawer_settled(page, predicate_js: str, timeout_ms: int = 3000) -> None:
    page.wait_for_function(predicate_js, polling=50, timeout=timeout_ms)
    page.wait_for_timeout(250)


def check_portrait_viewport(
    browser,
    base_url: str,
    tag: str,
    width: int,
    height: int,
    expected_top_h: int,
    expected_hidden_top_h: int,
    min_btn_font_px: float | None = None,
    page_errors: List[str] | None = None,
    console_errors: List[str] | None = None,
) -> dict:
    print(f"[{tag}] Checking {width}x{height} touch viewport...", flush=True)
    ctx = browser.new_context(viewport={"width": width, "height": height}, has_touch=True)
    page = ctx.new_page()
    if page_errors is not None:
        page.on("pageerror", lambda err: page_errors.append(f"{tag} pageerror: {err}"))
    if console_errors is not None:
        page.on(
            "console",
            lambda msg: console_errors.append(f"{tag} console.{msg.type}: {msg.text}")
            if msg.type == "error"
            else None,
        )
    page.goto(f"{base_url}/?preset=isb&static=1&seed=1337", wait_until="domcontentloaded")
    wait_app_ready(page)
    page.evaluate("() => window.__SP_APP.setQualityTier('compat')")
    page.wait_for_timeout(500)
    page.evaluate(
        """() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))"""
    )

    ver_text = (page.text_content("#verBadge") or "").strip()
    assert ver_text == "v6.0.0", f"[{tag}] Expected #verBadge == 'v6.0.0', got {ver_text!r}"

    info = page.evaluate(
        """() => {
          const rectOf = (id) => {
            const el = document.getElementById(id);
            const r = el.getBoundingClientRect();
            const cs = getComputedStyle(el);
            return {
              top: r.top, left: r.left, right: r.right, bottom: r.bottom,
              width: r.width, height: r.height,
              display: cs.display, visibility: cs.visibility,
              fontSize: parseFloat(cs.fontSize || '0'),
            };
          };
          const usTools = document.querySelector('#viewUS > .panel-tools').getBoundingClientRect();
          return {
            top: rectOf('top'),
            topNavStrip: rectOf('topNavStrip'),
            brand: rectOf('verBadge'),
            sideBtn: rectOf('sideBtn'),
            toggleOverlaysBtn: rectOf('toggleOverlaysBtn'),
            controlsBtn: rectOf('controlsBtn'),
            phoneBtn: rectOf('phoneBtn'),
            view3d: rectOf('view3d'),
            viewUS: rectOf('viewUS'),
            controls: rectOf('controls'),
            usToolsBottom: usTools.bottom - rectOf('viewUS').top,
            displayPadTop: window.__SP_APP.display.padTop,
            phoneOpen: Boolean(window.__SP_APP.phoneTracker?.isOpen()),
          };
        }"""
    )
    assert abs(info["top"]["height"] - expected_top_h) <= 1, f"[{tag}] #top height mismatch: {info['top']}"
    for btn_id in ("toggleOverlaysBtn", "controlsBtn", "phoneBtn"):
        br = info[btn_id]
        assert br["display"] != "none" and br["width"] > 0 and br["height"] > 0, f"[{tag}] #{btn_id} hidden: {br}"
        assert 0 <= br["left"] and br["right"] <= width + 0.5, f"[{tag}] #{btn_id} clipped outside 0..{width}: {br}"
        assert br["bottom"] <= info["topNavStrip"]["top"] + 1, f"[{tag}] #{btn_id} not pinned on Row 1: {br} vs nav {info['topNavStrip']}"

    if min_btn_font_px is not None:
        for btn_id in ("toggleOverlaysBtn", "phoneBtn"):
            assert info[btn_id]["fontSize"] >= min_btn_font_px, (
                f"[{tag}] #{btn_id} fontSize {info[btn_id]['fontSize']} < {min_btn_font_px}"
            )

    expected_half = (height - expected_top_h) / 2.0
    assert abs(info["view3d"]["left"]) <= 1, f"[{tag}] view3d left mismatch: {info['view3d']}"
    assert abs(info["view3d"]["width"] - width) <= 1, f"[{tag}] view3d width mismatch: {info['view3d']}"
    assert abs(info["view3d"]["top"] - expected_top_h) <= 1, f"[{tag}] view3d top mismatch: {info['view3d']}"
    assert abs(info["viewUS"]["left"]) <= 1, f"[{tag}] viewUS left mismatch: {info['viewUS']}"
    assert abs(info["viewUS"]["width"] - width) <= 1, f"[{tag}] viewUS width mismatch: {info['viewUS']}"
    assert abs(info["viewUS"]["top"] - info["view3d"]["bottom"]) <= 1, f"[{tag}] viewUS.top != view3d.bottom: {info['view3d']} / {info['viewUS']}"
    assert abs(info["view3d"]["height"] - info["viewUS"]["height"]) <= 2, f"[{tag}] split not 50/50: {info['view3d']} / {info['viewUS']}"
    assert abs(info["view3d"]["height"] - expected_half) <= 2, f"[{tag}] view3d height unexpected: {info['view3d']}"
    assert info["controls"]["display"] != "none", f"[{tag}] #controls must not use display: none"
    assert info["controls"]["top"] >= height, f"[{tag}] Expected #controls hidden off-screen (top >= {height}), got {info['controls']}"
    assert not info["phoneOpen"], f"[{tag}] phoneTracker must stay closed at mobile boot"

    px3 = panel_pixel_stats(page, "#view3d")
    pxu = panel_pixel_stats(page, "#viewUS")
    assert px3["nonBlackRatio"] > 0.05 and px3["meanRgbSum"] > 15, f"[{tag}] #view3d looks blank: {px3}"
    assert pxu["nonBlackRatio"] > 0.05 and pxu["meanRgbSum"] > 10, f"[{tag}] #viewUS looks blank: {pxu}"

    # Open Webcam & Phone via #phoneBtn (must already be in Row 1 without scrolling!)
    page.click("#phoneBtn")
    wait_drawer_settled(
        page,
        f"() => document.body.classList.contains('mobile-drawer-open') && document.getElementById('controls').getBoundingClientRect().top < {height}",
    )
    phone_open_state = page.evaluate(
        """() => {
          const pd = document.getElementById('phoneDrawer');
          const cam = document.getElementById('ppCamBtn');
          const hideBtn = document.getElementById('ppHideBtn');
          const cr = document.getElementById('controls').getBoundingClientRect();
          const cp = document.getElementById('controlsPane');
          return {
            controlsRect: { top: cr.top, bottom: cr.bottom, left: cr.left, right: cr.right, width: cr.width, height: cr.height },
            drawerHidden: pd.hidden,
            camVisible: Boolean(cam && getComputedStyle(cam).display !== 'none' && cam.getBoundingClientRect().width > 0),
            hideBtnVisible: Boolean(hideBtn && getComputedStyle(hideBtn).display !== 'none' && hideBtn.getBoundingClientRect().width > 0),
            controlsPaneHidden: cp.hidden,
            backdropHidden: document.getElementById('drawerBackdrop').hidden,
          };
        }"""
    )
    assert phone_open_state["controlsRect"]["top"] < height, f"[{tag}] #controls did not slide in: {phone_open_state}"
    assert phone_open_state["controlsRect"]["top"] >= 0, f"[{tag}] #controls overflowed above top of viewport: {phone_open_state}"
    assert not phone_open_state["drawerHidden"], f"[{tag}] #phoneDrawer should be visible"
    assert phone_open_state["camVisible"], f"[{tag}] #ppCamBtn should be visible"
    assert phone_open_state["hideBtnVisible"], f"[{tag}] #ppHideBtn should be visible"
    assert phone_open_state["controlsPaneHidden"], f"[{tag}] #controlsPane should be hidden while phone tab open"
    assert not phone_open_state["backdropHidden"], f"[{tag}] #drawerBackdrop should be visible on mobile"

    # Hide via #ppHideBtn
    page.click("#ppHideBtn")
    wait_drawer_settled(
        page,
        f"() => !document.body.classList.contains('mobile-drawer-open') && document.getElementById('controls').getBoundingClientRect().top >= {height - 1}",
    )

    # Re-open #phoneBtn and hide via #hideControlsBtn (X)
    page.click("#phoneBtn")
    wait_drawer_settled(
        page,
        f"() => document.body.classList.contains('mobile-drawer-open') && document.getElementById('controls').getBoundingClientRect().top < {height}",
    )
    page.click("#hideControlsBtn")
    wait_drawer_settled(
        page,
        f"() => !document.body.classList.contains('mobile-drawer-open') && document.getElementById('controls').getBoundingClientRect().top >= {height - 1}",
    )

    # Open #controlsPane via #controlsBtn and close via #hideControlsBtn
    page.click("#controlsBtn")
    wait_drawer_settled(
        page,
        f"() => document.body.classList.contains('mobile-drawer-open') && !document.getElementById('controlsPane').hidden && document.getElementById('controls').getBoundingClientRect().top < {height}",
    )
    page.click("#hideControlsBtn")
    wait_drawer_settled(
        page,
        f"() => !document.body.classList.contains('mobile-drawer-open') && document.getElementById('controls').getBoundingClientRect().top >= {height - 1}",
    )

    # Toggle overlays hidden -> verify #top shrinks and #topNavStrip + overlays hide -> restore
    page.click("#toggleOverlaysBtn")
    page.wait_for_timeout(150)
    ov_hidden = page.evaluate(
        """() => {
          const sels = ['#view3d .panel-tools', '#layers', '#viewUS .panel-tools', '#sweepBar'];
          const vis = Object.fromEntries(sels.map(s => [s, getComputedStyle(document.querySelector(s)).visibility]));
          const fab = document.getElementById('restoreOverlaysFab');
          const nav = document.getElementById('topNavStrip');
          const topR = document.getElementById('top').getBoundingClientRect();
          return {
            bodyCls: document.body.classList.contains('overlays-hidden'),
            pressed: document.getElementById('toggleOverlaysBtn').getAttribute('aria-pressed'),
            vis,
            navDisplay: getComputedStyle(nav).display,
            topHeight: topR.height,
            fabHidden: fab.hidden,
            fabVisible: getComputedStyle(fab).display !== 'none' && fab.getBoundingClientRect().width > 0,
          };
        }"""
    )
    assert ov_hidden["bodyCls"] and ov_hidden["pressed"] == "true", f"[{tag}] Overlays not hidden: {ov_hidden}"
    for sel, v in ov_hidden["vis"].items():
        assert v == "hidden", f"[{tag}] Expected {sel} visibility=='hidden', got {v!r}"
    assert ov_hidden["navDisplay"] == "none", f"[{tag}] #topNavStrip should be display:none when overlays hidden: {ov_hidden}"
    assert abs(ov_hidden["topHeight"] - expected_hidden_top_h) <= 1, f"[{tag}] Expected #top height {expected_hidden_top_h} when hidden, got {ov_hidden['topHeight']}"
    assert not ov_hidden["fabHidden"] and ov_hidden["fabVisible"], f"[{tag}] #restoreOverlaysFab not visible: {ov_hidden}"

    page.click("#restoreOverlaysFab")
    page.wait_for_timeout(150)
    ov_restored = page.evaluate(
        """() => {
          const sels = ['#view3d .panel-tools', '#layers', '#viewUS .panel-tools', '#sweepBar'];
          return {
            bodyCls: document.body.classList.contains('overlays-hidden'),
            pressed: document.getElementById('toggleOverlaysBtn').getAttribute('aria-pressed'),
            vis: Object.fromEntries(sels.map(s => [s, getComputedStyle(document.querySelector(s)).visibility])),
            navDisplay: getComputedStyle(document.getElementById('topNavStrip')).display,
            topHeight: document.getElementById('top').getBoundingClientRect().height,
            fabHidden: document.getElementById('restoreOverlaysFab').hidden,
          };
        }"""
    )
    assert not ov_restored["bodyCls"] and ov_restored["pressed"] == "false", f"[{tag}] Overlays not restored: {ov_restored}"
    for sel, v in ov_restored["vis"].items():
        assert v == "visible", f"[{tag}] Expected {sel} visibility=='visible', got {v!r}"
    assert ov_restored["navDisplay"] != "none", f"[{tag}] #topNavStrip not restored: {ov_restored}"
    assert abs(ov_restored["topHeight"] - expected_top_h) <= 1, f"[{tag}] Expected #top height {expected_top_h} restored, got {ov_restored['topHeight']}"
    assert ov_restored["fabHidden"], f"[{tag}] #restoreOverlaysFab should be hidden after restore"

    ctx.close()
    return {
        "viewport": f"{width}x{height}",
        "topH": round(info["top"]["height"], 1),
        "topHiddenH": round(ov_hidden["topHeight"], 1),
        "row1Buttons": {
            k: {"left": round(info[k]["left"], 1), "right": round(info[k]["right"], 1), "fontSize": info[k]["fontSize"]}
            for k in ("toggleOverlaysBtn", "controlsBtn", "phoneBtn")
        },
        "view3d": {k: round(info["view3d"][k], 1) for k in ("top", "width", "height", "bottom")},
        "viewUS": {k: round(info["viewUS"][k], 1) for k in ("top", "width", "height", "bottom")},
        "usToolsBottom": round(info["usToolsBottom"], 1),
        "displayPadTop": round(info["displayPadTop"], 1),
        "controlsOpenRect": {k: round(v, 1) for k, v in phone_open_state["controlsRect"].items()},
        "px3d": {k: round(v, 4) if isinstance(v, float) else v for k, v in px3.items()},
        "pxUS": {k: round(v, 4) if isinstance(v, float) else v for k, v in pxu.items()},
    }


def main() -> int:
    if not (DIST_DIR / "index.html").is_file():
        print("dist/index.html missing — run npm run build first", file=sys.stderr)
        return 1

    httpd, base_url = start_dist_server()
    console_errors: List[str] = []
    page_errors: List[str] = []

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

            # 1. Standard Mobile 390 x 844 (touch)
            mobile_390 = check_portrait_viewport(
                browser,
                base_url,
                tag="mobile_390x844",
                width=390,
                height=844,
                expected_top_h=76,
                expected_hidden_top_h=38,
                page_errors=page_errors,
                console_errors=console_errors,
            )

            # 2. Android Chrome "Desktop site" Portrait 980 x 2040 (touch)
            desktop_site_980 = check_portrait_viewport(
                browser,
                base_url,
                tag="desktop_site_980x2040",
                width=980,
                height=2040,
                expected_top_h=144,
                expected_hidden_top_h=72,
                min_btn_font_px=18.0,
                page_errors=page_errors,
                console_errors=console_errors,
            )

            # 3. Desktop Landscape 1440 x 860 (fine pointer, non-touch)
            print("[desktop_1440x860] Checking 1440x860 parity & drawer collapse...", flush=True)
            d_ctx = browser.new_context(viewport={"width": 1440, "height": 860}, has_touch=False)
            d_page = d_ctx.new_page()
            d_page.on("pageerror", lambda err: page_errors.append(f"desktop pageerror: {err}"))
            d_page.on(
                "console",
                lambda msg: console_errors.append(f"desktop console.{msg.type}: {msg.text}")
                if msg.type == "error"
                else None,
            )
            d_page.goto(f"{base_url}/?preset=isb&static=1&seed=1337", wait_until="domcontentloaded")
            wait_app_ready(d_page)
            d_page.evaluate("() => window.__SP_APP.setQualityTier('compat')")
            d_page.wait_for_timeout(300)

            d_ver = (d_page.text_content("#verBadge") or "").strip()
            assert d_ver == "v6.0.0", f"Desktop #verBadge mismatch: {d_ver!r}"

            d_open = d_page.evaluate(
                """() => {
                  const r3 = document.getElementById('view3d').getBoundingClientRect();
                  const ru = document.getElementById('viewUS').getBoundingClientRect();
                  const rc = document.getElementById('controls').getBoundingClientRect();
                  const rl = document.getElementById('layout').getBoundingClientRect();
                  const brand = document.querySelector('#top .brand').getBoundingClientRect();
                  const reg = document.getElementById('regionTabs').getBoundingClientRect();
                  const side = document.getElementById('sideBtn').getBoundingClientRect();
                  const pre = document.getElementById('presets').getBoundingClientRect();
                  const tr = document.querySelector('#top .top-right').getBoundingClientRect();
                  return {
                    r3, ru, rc, rl,
                    topH: document.getElementById('top').getBoundingClientRect().height,
                    headerOrderX: { brand: brand.left, regionTabs: reg.left, sideBtn: side.left, presets: pre.left, topRight: tr.left },
                    collapsed: document.body.classList.contains('drawer-collapsed'),
                    display: getComputedStyle(document.getElementById('controls')).display,
                  };
                }"""
            )
            hx = d_open["headerOrderX"]
            assert hx["brand"] < hx["regionTabs"] < hx["sideBtn"] < hx["presets"] < hx["topRight"], (
                f"Desktop header visual order changed: {hx}"
            )
            assert abs(d_open["topH"] - 52) <= 1, f"Desktop #top height changed: {d_open['topH']}"
            assert abs(d_open["r3"]["left"]) <= 1, f"Desktop view3d.left != 0: {d_open['r3']}"
            assert d_open["ru"]["left"] > d_open["r3"]["left"], f"Desktop not side-by-side: {d_open}"
            assert abs(d_open["rc"]["right"] - 1440) <= 1, f"Desktop #controls not flush right: {d_open['rc']}"
            assert not d_open["collapsed"], "Desktop drawer should start expanded"
            assert abs(d_open["rl"]["right"] - (1440 - 332)) <= 2, f"Desktop #layout right unexpected: {d_open['rl']}"

            d_page.click("#hideControlsBtn")
            wait_drawer_settled(
                d_page,
                "() => document.body.classList.contains('drawer-collapsed') && document.getElementById('controls').getBoundingClientRect().left >= 1439",
            )
            d_closed = d_page.evaluate(
                """() => {
                  const c = document.getElementById('controls');
                  return {
                    display: getComputedStyle(c).display,
                    left: c.getBoundingClientRect().left,
                    layoutRight: document.getElementById('layout').getBoundingClientRect().right,
                  };
                }"""
            )
            assert d_closed["display"] != "none", f"Desktop #controls must stay mounted (not display:none): {d_closed}"
            assert d_closed["left"] >= 1439, f"Desktop #controls did not slide off-screen: {d_closed}"
            assert abs(d_closed["layoutRight"] - 1440) <= 2, f"Desktop #layout did not expand: {d_closed}"

            d_ctx.close()
            browser.close()

        assert not page_errors, f"Page errors: {page_errors}"
        assert not console_errors, f"Console errors: {console_errors}"
        summary = {
            "status": "PASS",
            "versionBadge": "v6.0.0",
            "mobile_390x844": mobile_390,
            "desktop_site_980x2040": desktop_site_980,
            "desktop_1440x860": {
                "topH": round(d_open["topH"], 1),
                "headerOrderX": {k: round(v, 1) for k, v in d_open["headerOrderX"].items()},
                "layoutRightExpanded": round(d_open["rl"]["right"], 1),
                "layoutRightCollapsed": round(d_closed["layoutRight"], 1),
            },
            "consoleErrors": len(console_errors),
            "pageErrors": len(page_errors),
        }
        print(json.dumps(summary, indent=2), flush=True)
        return 0
    finally:
        httpd.shutdown()


if __name__ == "__main__":
    raise SystemExit(main())
