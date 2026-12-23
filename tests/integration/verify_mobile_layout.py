#!/usr/bin/env python3
"""Verify mobile 50/50 top-anatomy / bottom-sonograph layout, hideable webcam/controls drawer,
hideable viewport overlays, and desktop layout parity on built dist/."""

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

            # ------------------------------------------------------------------
            # 1. Mobile 390 x 844 50/50 split + drawer + overlays
            # ------------------------------------------------------------------
            print("[Mobile Layout] Checking 390x844 viewport...", flush=True)
            m_ctx = browser.new_context(viewport={"width": 390, "height": 844})
            m_page = m_ctx.new_page()
            m_page.on("pageerror", lambda err: page_errors.append(f"mobile pageerror: {err}"))
            m_page.on(
                "console",
                lambda msg: console_errors.append(f"mobile console.{msg.type}: {msg.text}")
                if msg.type == "error"
                else None,
            )
            m_page.goto(f"{base_url}/?preset=isb&static=1&seed=1337", wait_until="domcontentloaded")
            wait_app_ready(m_page)
            m_page.evaluate("() => window.__SP_APP.setQualityTier('compat')")
            m_page.wait_for_timeout(500)
            m_page.evaluate(
                """() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))"""
            )

            ver_text = (m_page.text_content("#verBadge") or "").strip()
            assert ver_text == "v5.5.0", f"Expected #verBadge == 'v5.5.0', got {ver_text!r}"

            mobile_rects = m_page.evaluate(
                """() => {
                  const r3 = document.getElementById('view3d').getBoundingClientRect();
                  const ru = document.getElementById('viewUS').getBoundingClientRect();
                  const c = document.getElementById('controls').getBoundingClientRect();
                  return {
                    view3d: { top: r3.top, left: r3.left, width: r3.width, height: r3.height, bottom: r3.bottom },
                    viewUS: { top: ru.top, left: ru.left, width: ru.width, height: ru.height, bottom: ru.bottom },
                    controls: { top: c.top, bottom: c.bottom, display: getComputedStyle(document.getElementById('controls')).display },
                    phoneOpen: Boolean(window.__SP_APP.phoneTracker?.isOpen()),
                  };
                }"""
            )
            assert abs(mobile_rects["view3d"]["top"] - 46) <= 1, f"view3d top mismatch: {mobile_rects['view3d']}"
            assert abs(mobile_rects["view3d"]["width"] - 390) <= 1, f"view3d width mismatch: {mobile_rects['view3d']}"
            assert abs(mobile_rects["view3d"]["height"] - 399) <= 2, f"view3d height mismatch: {mobile_rects['view3d']}"
            assert abs(mobile_rects["viewUS"]["top"] - 445) <= 2, f"viewUS top mismatch: {mobile_rects['viewUS']}"
            assert abs(mobile_rects["viewUS"]["width"] - 390) <= 1, f"viewUS width mismatch: {mobile_rects['viewUS']}"
            assert abs(mobile_rects["viewUS"]["height"] - 399) <= 2, f"viewUS height mismatch: {mobile_rects['viewUS']}"
            assert mobile_rects["controls"]["display"] != "none", "#controls must not use display: none"
            assert mobile_rects["controls"]["top"] >= 844, f"Expected #controls hidden off-screen at boot, got {mobile_rects['controls']}"
            assert not mobile_rects["phoneOpen"], "phoneTracker must stay closed at mobile boot"

            # Verify non-black WebGL rendering in both top (#view3d) and bottom (#viewUS) halves
            px3 = panel_pixel_stats(m_page, "#view3d")
            pxu = panel_pixel_stats(m_page, "#viewUS")
            assert px3["nonBlackRatio"] > 0.05 and px3["meanRgbSum"] > 15, f"#view3d looks blank: {px3}"
            assert pxu["nonBlackRatio"] > 0.05 and pxu["meanRgbSum"] > 10, f"#viewUS looks blank: {pxu}"

            # Open Webcam & Phone via #phoneBtn
            m_page.locator("#phoneBtn").scroll_into_view_if_needed()
            m_page.click("#phoneBtn")
            wait_drawer_settled(
                m_page,
                "() => document.body.classList.contains('mobile-drawer-open') && document.getElementById('controls').getBoundingClientRect().top < 844",
            )
            phone_open_state = m_page.evaluate(
                """() => {
                  const pd = document.getElementById('phoneDrawer');
                  const cam = document.getElementById('ppCamBtn');
                  const cr = document.getElementById('controls').getBoundingClientRect();
                  const cp = document.getElementById('controlsPane');
                  return {
                    controlsTop: cr.top,
                    drawerHidden: pd.hidden,
                    camVisible: Boolean(cam && getComputedStyle(cam).display !== 'none' && cam.getBoundingClientRect().width > 0),
                    controlsPaneHidden: cp.hidden,
                    backdropHidden: document.getElementById('drawerBackdrop').hidden,
                  };
                }"""
            )
            assert phone_open_state["controlsTop"] < 844, f"#controls did not slide in: {phone_open_state}"
            assert not phone_open_state["drawerHidden"], "#phoneDrawer should be visible"
            assert phone_open_state["camVisible"], "#ppCamBtn should be visible"
            assert phone_open_state["controlsPaneHidden"], "#controlsPane should be hidden while phone tab open"
            assert not phone_open_state["backdropHidden"], "#drawerBackdrop should be visible on mobile"

            # Close via #hideControlsBtn (X)
            m_page.click("#hideControlsBtn")
            wait_drawer_settled(
                m_page,
                "() => !document.body.classList.contains('mobile-drawer-open') && document.getElementById('controls').getBoundingClientRect().top >= 843",
            )

            # Re-open #phoneBtn and toggle closed via #phoneBtn
            m_page.locator("#phoneBtn").scroll_into_view_if_needed()
            m_page.click("#phoneBtn")
            wait_drawer_settled(
                m_page,
                "() => document.body.classList.contains('mobile-drawer-open') && document.getElementById('controls').getBoundingClientRect().top < 844",
            )
            m_page.locator("#phoneBtn").scroll_into_view_if_needed()
            m_page.click("#phoneBtn")
            wait_drawer_settled(
                m_page,
                "() => !document.body.classList.contains('mobile-drawer-open') && document.getElementById('controls').getBoundingClientRect().top >= 843",
            )

            # Open #controlsPane via #controlsBtn and close via #hideControlsBtn
            m_page.locator("#controlsBtn").scroll_into_view_if_needed()
            m_page.click("#controlsBtn")
            wait_drawer_settled(
                m_page,
                "() => document.body.classList.contains('mobile-drawer-open') && !document.getElementById('controlsPane').hidden && document.getElementById('controls').getBoundingClientRect().top < 844",
            )
            m_page.click("#hideControlsBtn")
            wait_drawer_settled(
                m_page,
                "() => !document.body.classList.contains('mobile-drawer-open') && document.getElementById('controls').getBoundingClientRect().top >= 843",
            )

            # Toggle overlays hidden -> check visibility == 'hidden' + #restoreOverlaysFab visible -> restore
            m_page.locator("#toggleOverlaysBtn").scroll_into_view_if_needed()
            m_page.click("#toggleOverlaysBtn")
            m_page.wait_for_timeout(150)
            ov_hidden = m_page.evaluate(
                """() => {
                  const sels = ['#view3d .panel-tools', '#layers', '#viewUS .panel-tools', '#sweepBar'];
                  const vis = Object.fromEntries(sels.map(s => [s, getComputedStyle(document.querySelector(s)).visibility]));
                  const fab = document.getElementById('restoreOverlaysFab');
                  return {
                    bodyCls: document.body.classList.contains('overlays-hidden'),
                    pressed: document.getElementById('toggleOverlaysBtn').getAttribute('aria-pressed'),
                    vis,
                    fabHidden: fab.hidden,
                    fabVisible: getComputedStyle(fab).display !== 'none' && fab.getBoundingClientRect().width > 0,
                  };
                }"""
            )
            assert ov_hidden["bodyCls"] and ov_hidden["pressed"] == "true", f"Overlays not hidden: {ov_hidden}"
            for sel, v in ov_hidden["vis"].items():
                assert v == "hidden", f"Expected {sel} visibility=='hidden', got {v!r}"
            assert not ov_hidden["fabHidden"] and ov_hidden["fabVisible"], f"#restoreOverlaysFab not visible: {ov_hidden}"

            m_page.click("#restoreOverlaysFab")
            m_page.wait_for_timeout(150)
            ov_restored = m_page.evaluate(
                """() => {
                  const sels = ['#view3d .panel-tools', '#layers', '#viewUS .panel-tools', '#sweepBar'];
                  return {
                    bodyCls: document.body.classList.contains('overlays-hidden'),
                    pressed: document.getElementById('toggleOverlaysBtn').getAttribute('aria-pressed'),
                    vis: Object.fromEntries(sels.map(s => [s, getComputedStyle(document.querySelector(s)).visibility])),
                    fabHidden: document.getElementById('restoreOverlaysFab').hidden,
                  };
                }"""
            )
            assert not ov_restored["bodyCls"] and ov_restored["pressed"] == "false", f"Overlays not restored: {ov_restored}"
            for sel, v in ov_restored["vis"].items():
                assert v == "visible", f"Expected {sel} visibility=='visible', got {v!r}"
            assert ov_restored["fabHidden"], "#restoreOverlaysFab should be hidden after restore"

            m_ctx.close()

            # ------------------------------------------------------------------
            # 2. Desktop 1440 x 860 side-by-side + transform drawer collapse
            # ------------------------------------------------------------------
            print("[Desktop Layout] Checking 1440x860 parity & drawer collapse...", flush=True)
            d_ctx = browser.new_context(viewport={"width": 1440, "height": 860})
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
            assert d_ver == "v5.5.0", f"Desktop #verBadge mismatch: {d_ver!r}"

            d_open = d_page.evaluate(
                """() => {
                  const r3 = document.getElementById('view3d').getBoundingClientRect();
                  const ru = document.getElementById('viewUS').getBoundingClientRect();
                  const rc = document.getElementById('controls').getBoundingClientRect();
                  const rl = document.getElementById('layout').getBoundingClientRect();
                  return { r3, ru, rc, rl, collapsed: document.body.classList.contains('drawer-collapsed'), display: getComputedStyle(document.getElementById('controls')).display };
                }"""
            )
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
            "versionBadge": ver_text,
            "mobileView3d": mobile_rects["view3d"],
            "mobileViewUS": mobile_rects["viewUS"],
            "mobilePx3d": {k: round(v, 4) if isinstance(v, float) else v for k, v in px3.items()},
            "mobilePxUS": {k: round(v, 4) if isinstance(v, float) else v for k, v in pxu.items()},
            "desktopLayoutRightExpanded": round(d_open["rl"]["right"], 1),
            "desktopLayoutRightCollapsed": round(d_closed["layoutRight"], 1),
            "consoleErrors": len(console_errors),
            "pageErrors": len(page_errors),
        }
        print(json.dumps(summary, indent=2), flush=True)
        return 0
    finally:
        httpd.shutdown()


if __name__ == "__main__":
    raise SystemExit(main())
