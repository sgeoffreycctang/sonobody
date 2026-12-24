#!/usr/bin/env python3
"""Playwright E2E verification for SonoBody v5.4 phone companion onboarding & offline MediaPipe.

Covers:
  1. Pixel 7 Android Chrome (Desktop + Companion over BroadcastChannel):
     - Initial PHONE: NOT LINKED badge & UNINITIALISED tracking state
     - Forced onboarding gating before S7_READY
     - Automatic hello -> hello_ack handshake -> S3_MOTION
     - 1 s stillness tare guard -> S4_TARE -> S5_XR
     - Honest WebXR Local 6-DoF VIO depth status ("unavailable", zero "6-DoF ToF")
     - 2-pt calibration bounds rejection (2 cm) and acceptance (22 cm) -> S7_READY
     - Desktop #ppOnboardCard 5-step checklist sync
     - < 3 s link-loss alert watchdog
     - Region-switch recalibration (recalibrate_required + xrRecalPending)
  2. iPhone 14 Safari Showcase Mode + Compression Slider:
     - Explicit Showcase confirmation panel (#obConfirmShowcasePanel -> #obConfirmShowcaseBtn)
     - degraded includes "no_webxr_ios", showcaseMode === true
     - Touch compression slider pressMm (18 mm) synced to desktop Pose.press
  3. Offline MediaPipe Service Worker parity:
     - Zero requests to storage.googleapis.com / cdn.jsdelivr.net
     - face_landmarker.task & hand_landmarker.task served HTTP 200 both online and offline
"""

from __future__ import annotations

import functools
import http.server
import json
import os
import re
import threading
import time
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parent.parent.parent


def start_static_server(dist_dir: Path) -> tuple[http.server.ThreadingHTTPServer, int]:
    class QuietHandler(http.server.SimpleHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:
            return

    handler = functools.partial(QuietHandler, directory=str(dist_dir))
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    port = httpd.server_address[1]
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    return httpd, port


def wait_app_ready(page, timeout_ms: int = 90000) -> None:
    page.wait_for_function(
        "() => Boolean(window.__SP_APP && window.__SP_STATE && (window.__SP_FRAMES || 0) >= 1)",
        timeout=timeout_ms,
    )
    page.evaluate("() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))")


PIXEL7_INIT_JS = """
(() => {
  Object.defineProperty(navigator, 'userAgent', {
    get: () => 'Mozilla/5.0 (Linux; Android 14; Pixel 7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36',
    configurable: true,
  });
  window.__MOCK_XR_TIP = [0, 0, -0.35];
  window.DeviceMotionEvent = window.DeviceMotionEvent || function DeviceMotionEvent() {};
  window.DeviceOrientationEvent = window.DeviceOrientationEvent || function DeviceOrientationEvent() {};

  class MockXRSession extends EventTarget {
    constructor() {
      super();
      this.ended = false;
      this.renderState = {};
      this.visibilityState = 'visible';
      this.environmentBlendMode = 'alpha-blend';
    }
    async requestReferenceSpace(type) {
      return { type };
    }
    updateRenderState(state) {
      Object.assign(this.renderState, state || {});
    }
    requestAnimationFrame(cb) {
      if (this.ended) return 0;
      return window.requestAnimationFrame((t) => {
        if (this.ended) return;
        const tip = window.__MOCK_XR_TIP || [0, 0, -0.35];
        const m = new Float32Array([
          1, 0, 0, 0,
          0, 1, 0, 0,
          0, 0, 1, 0,
          tip[0], tip[1], tip[2], 1,
        ]);
        const frame = {
          session: this,
          getViewerPose: () => ({
            emulatedPosition: false,
            transform: {
              position: { x: tip[0], y: tip[1], z: tip[2], w: 1 },
              orientation: { x: 0, y: 0, z: 0, w: 1 },
              matrix: m,
            },
            views: [],
          }),
        };
        cb(t, frame);
        window.__MOCK_XR_FRAME_SEQ = (window.__MOCK_XR_FRAME_SEQ || 0) + 1;
      });
    }
    cancelAnimationFrame(id) {
      window.cancelAnimationFrame(id);
    }
    async end() {
      this.ended = true;
      this.dispatchEvent(new Event('end'));
    }
  }

  window.XRWebGLLayer = function MockXRWebGLLayer() {
    this.framebuffer = null;
    this.framebufferWidth = 640;
    this.framebufferHeight = 480;
  };

  Object.defineProperty(navigator, 'xr', {
    value: {
      isSessionSupported: async (mode) => mode === 'immersive-ar',
      requestSession: async () => new MockXRSession(),
    },
    configurable: true,
  });
})();
"""

IPHONE14_INIT_JS = """
(() => {
  Object.defineProperty(navigator, 'userAgent', {
    get: () => 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1',
    configurable: true,
  });
  Object.defineProperty(navigator, 'xr', {
    value: undefined,
    configurable: true,
  });
  window.DeviceMotionEvent = window.DeviceMotionEvent || function DeviceMotionEvent() {};
  window.DeviceOrientationEvent = window.DeviceOrientationEvent || function DeviceOrientationEvent() {};
})();
"""


def start_mock_imu(phone_page) -> Dict[str, Any]:
    phone_page.bring_to_front()
    phone_page.evaluate(
        """() => {
          if (window.__MOCK_IMU_TIMER) clearInterval(window.__MOCK_IMU_TIMER);
          for (let i = 0; i < 25; i++) {
            window.__SP_CTRL?.simulateImuSample(60, 0.008, 100);
          }
          window.__MOCK_IMU_TIMER = setInterval(() => {
            window.__SP_CTRL?.simulateImuSample(60, 0.008, 200);
          }, 200);
        }"""
    )
    phone_page.wait_for_function(
        """() => {
          const st = window.__SP_CTRL?.getOnboardingState();
          const pct = document.getElementById('obStillPct')?.textContent?.trim();
          return st && st.step === 'S4_TARE' && pct === '100%';
        }""",
        polling=150,
        timeout=8000,
    )
    return phone_page.evaluate("() => window.__SP_CTRL.getOnboardingState()")


def click_fresh(phone_page, selector: str) -> None:
    phone_page.bring_to_front()
    phone_page.wait_for_function(
        """(sel) => {
          const el = document.querySelector(sel);
          if (!el || el.hidden || el.disabled) return false;
          const st = getComputedStyle(el);
          if (st.display === 'none' || st.visibility === 'hidden' || st.pointerEvents === 'none') return false;
          const r = el.getBoundingClientRect();
          return r.width > 0 && r.height > 0;
        }""",
        arg=selector,
        polling=100,
        timeout=5000,
    )
    res = phone_page.evaluate(
        """(sel) => {
          const el = document.querySelector(sel);
          if (!el || el.hidden || el.disabled) return { ok: false, reason: 'missing_hidden_or_disabled' };
          el.scrollIntoView({ block: 'center', inline: 'center' });
          const r = el.getBoundingClientRect();
          if (r.width <= 0 || r.height <= 0) return { ok: false, reason: 'zero_rect' };
          const hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
          if (!hit || (hit !== el && !el.contains(hit))) {
            return { ok: false, reason: 'occluded', hit: hit ? hit.tagName + '#' + hit.id : null };
          }
          window.__SP_CTRL?.simulateImuSample(60, 0.008, 100);
          el.click();
          return { ok: true };
        }""",
        selector,
    )
    if not res or not res.get("ok"):
        raise AssertionError(f"click_fresh({selector}) failed: {res}")


def click_primary_fresh(phone_page) -> None:
    click_fresh(phone_page, "#obPrimaryBtn")


def set_mock_xr_tip(phone_page, tip: List[float]) -> None:
    prev = phone_page.evaluate(
        """(t) => {
          const prevSeq = window.__MOCK_XR_FRAME_SEQ || 0;
          window.__MOCK_XR_TIP = t;
          return prevSeq;
        }""",
        tip,
    )
    phone_page.wait_for_function(
        "(p) => (window.__MOCK_XR_FRAME_SEQ || 0) >= p + 2",
        arg=prev,
        polling=50,
        timeout=5000,
    )


def stop_mock_imu(phone_page) -> None:
    phone_page.evaluate(
        """() => {
          if (window.__MOCK_IMU_TIMER) {
            clearInterval(window.__MOCK_IMU_TIMER);
            window.__MOCK_IMU_TIMER = null;
          }
        }"""
    )


def main() -> int:
    from playwright.sync_api import sync_playwright

    dist_dir = ROOT / "dist"
    assert (dist_dir / "index.html").is_file(), "dist/index.html missing — run npm run build first"
    assert (dist_dir / "sonobody_phone_probe.html").is_file(), "dist/sonobody_phone_probe.html missing"

    out_dir = ROOT / "tmp_phone_companion"
    out_dir.mkdir(parents=True, exist_ok=True)
    report: Dict[str, Any] = {"checks": {}, "cdn_requests": [], "errors": []}

    httpd, port = start_static_server(dist_dir)
    base_url = f"http://127.0.0.1:{port}"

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
                    "--disable-renderer-backgrounding",
                    "--disable-backgrounding-occluded-windows",
                    "--process-per-tab",
                ],
            )
            context = browser.new_context(viewport={"width": 1360, "height": 840})
            cdn_hits: List[str] = []

            def track_req(req) -> None:
                u = req.url
                if "storage.googleapis.com" in u or "cdn.jsdelivr.net" in u:
                    cdn_hits.append(u)

            context.on("request", track_req)

            desktop = context.new_page()
            desktop_errors: List[str] = []
            desktop.on("pageerror", lambda err: desktop_errors.append(str(err)))

            print("[Companion E2E 1/3] Opening desktop and testing Pixel 7 Android Chrome onboarding...", flush=True)
            desktop.goto(f"{base_url}/?preset=isb&static=1&seed=1337", wait_until="domcontentloaded")
            wait_app_ready(desktop)
            desktop.evaluate("() => window.__SP_APP.setQualityTier('compat')")
            sw_pre_ok = False
            for _ in range(75):
                off = desktop.evaluate("() => window.__SP_APP.getOfflineStatus()")
                if off.get("verified") and len(off.get("missing", [])) == 0:
                    sw_pre_ok = True
                    break
                desktop.wait_for_timeout(200)
            assert sw_pre_ok, f"Initial SW precache did not finish cleanly: {desktop.evaluate('() => window.__SP_APP.getOfflineStatus()')}"
            # Freeze software SwiftShader B-mode re-raycasting (~10 s/frame on CPU) during companion
            # protocol/watchdog timing tests; phoneTracker still processes all Protocol v2 packets,
            # heartbeats, pressMm -> pose.press, region recalibration, and < 3 s link-loss alerts.
            desktop.evaluate("() => window.__SP_APP.phoneTracker.cb.onFreezeChanged?.(true)")
            desktop.click("#phoneBtn")

            init_badge = (desktop.text_content("#ppFusionStateBadge") or "").strip()
            init_tr_state = desktop.evaluate("() => window.__SP_APP.phoneTracker.getTrackingState()")
            assert init_badge == "PHONE: NOT LINKED", f"Expected PHONE: NOT LINKED, got {init_badge!r}"
            assert init_tr_state == "UNINITIALISED", f"Expected UNINITIALISED, got {init_tr_state!r}"

            room = desktop.evaluate("() => window.__SP_APP.phoneTracker.getDebugState().room")
            assert room and len(room) >= 3

            # Pixel 7 Android page
            px_page = context.new_page()
            px_errors: List[str] = []
            px_page.on("pageerror", lambda err: px_errors.append(str(err)))
            px_page.add_init_script(PIXEL7_INIT_JS)
            px_page.goto(f"{base_url}/sonobody_phone_probe.html", wait_until="domcontentloaded")
            px_page.bring_to_front()
            px_page.wait_for_function("() => Boolean(window.__SP_CTRL && document.getElementById('obPrimaryBtn'))", timeout=15000)

            # Assert deck blocked initially before S7_READY
            locked_before = px_page.evaluate(
                "() => document.getElementById('ctrlDeck').hasAttribute('inert') && Boolean(document.querySelector('.is-onboarding')) && !document.getElementById('onboardWizard').hidden"
            )
            assert locked_before, "Companion onboarding wizard/lock should block #ctrlDeck initially"

            # Manual room link triggers hello -> hello_ack -> S3_MOTION
            px_page.fill("#obRoomInp", room)
            px_page.click("#obManualLinkBtn")
            px_page.wait_for_function("() => window.__SP_CTRL.getOnboardingState().step === 'S3_MOTION'", polling=150, timeout=10000)

            # Stream continuous steady IMU -> S4_TARE & 100% stillness -> click Tare -> S5_XR
            start_mock_imu(px_page)
            click_primary_fresh(px_page)
            px_page.wait_for_function("() => window.__SP_CTRL.getOnboardingState().step === 'S5_XR'", polling=150, timeout=5000)

            # Check honest depth / zero "6-DoF ToF" wording
            dom_text = px_page.evaluate("() => document.body.innerText")
            assert not re.search(r"6-DoF\s+ToF|ToF\s+calibration", dom_text, re.I), "Forbidden '6-DoF ToF' wording found"

            # Start mocked WebXR -> S6_CAL
            click_primary_fresh(px_page)
            px_page.wait_for_function("() => window.__SP_CTRL.getOnboardingState().step === 'S6_CAL'", polling=150, timeout=8000)
            ob_s6 = px_page.evaluate("() => window.__SP_CTRL.getOnboardingState()")
            assert ob_s6["depth"]["available"] is False and ob_s6["depth"]["source"] == "unavailable", f"Expected unavailable depth, got {ob_s6['depth']}"

            # Reject too-close 2-pt calibration (2 cm)
            set_mock_xr_tip(px_page, [0, 0, -0.35])
            click_primary_fresh(px_page)  # Tap 1
            set_mock_xr_tip(px_page, [0.02, 0, -0.35])
            click_primary_fresh(px_page)  # Tap 2 (2 cm < 5 cm)
            ob_rej = px_page.evaluate("() => window.__SP_CTRL.getOnboardingState()")
            assert ob_rej["step"] == "S6_CAL" and ob_rej["calValid"] is False, f"Expected 2cm rejection, got {ob_rej}"

            # Accept valid 2-pt calibration (22 cm) -> S7_READY
            set_mock_xr_tip(px_page, [0, 0, -0.35])
            click_primary_fresh(px_page)  # Tap 1
            set_mock_xr_tip(px_page, [0.22, 0, -0.35])
            click_primary_fresh(px_page)  # Tap 2 (22 cm valid for neck_bp)
            px_page.wait_for_function("() => window.__SP_CTRL.getOnboardingState().step === 'S7_READY'", polling=150, timeout=5000)
            ob_ready = px_page.evaluate("() => window.__SP_CTRL.getOnboardingState()")
            assert ob_ready["calValid"] is True and abs(ob_ready["calDistanceM"] - 0.22) < 0.02

            # Verify desktop mirrored checklist synced all 5 chips to ok
            desktop.bring_to_front()
            desktop.wait_for_function(
                "() => window.__SP_APP.phoneTracker.getDebugState().lastOnboardingState?.step === 'S7_READY'",
                polling=150,
                timeout=5000,
            )
            chips_ok = desktop.evaluate(
                """() => ['ppStepLink', 'ppStepImu', 'ppStepTare', 'ppStepMode', 'ppStepCal'].every(
                  id => document.getElementById(id)?.classList.contains('ok')
                )"""
            )
            assert chips_ok, "Desktop #ppOnboardCard chips did not all become 'ok' at S7_READY"

            # Verify region-switch triggers recalibrate_required on both desktop & phone while live
            desktop.evaluate("() => window.__SP_APP.setRegion('head_face')")
            desktop.wait_for_function("() => window.__SP_APP.phoneTracker.getDebugState().xrRecalPending === true", polling=150, timeout=15000)
            px_page.wait_for_function(
                "() => { const s = window.__SP_CTRL.getOnboardingState(); return s.calValid === false && (s.errors || []).some(e => e.code === 'RECALIBRATE_REQUIRED'); }",
                polling=150,
                timeout=15000,
            )

            # Verify < 3 s link-loss watchdog alert on desktop
            stop_mock_imu(px_page)
            px_page.evaluate("() => window.__SP_CTRL.stopAllStreams()")
            t_lost_start = time.monotonic()
            desktop.bring_to_front()
            desktop.wait_for_function(
                "() => !document.getElementById('ppOnboardAlert').hidden && /link lost/i.test(document.getElementById('ppOnboardAlert').textContent || '')",
                polling=150,
                timeout=4000,
            )
            lost_elapsed_s = time.monotonic() - t_lost_start
            assert lost_elapsed_s < 3.5, f"Link-loss alert took too long: {lost_elapsed_s:.2f}s"
            assert len(px_errors) == 0, f"Pixel 7 pageerrors: {px_errors}"
            px_page.close()

            report["checks"]["pixel7_android_xr"] = {
                "passed": True,
                "initial_badge": init_badge,
                "initial_tracking_state": init_tr_state,
                "depth_source": ob_s6["depth"]["source"],
                "accepted_cal_dist_m": round(ob_ready["calDistanceM"], 3),
                "link_loss_alert_s": round(lost_elapsed_s, 3),
                "region_recal_triggered": True,
            }

            # Reset desktop region back to neck_bp before iPhone Showcase test
            desktop.evaluate("() => window.__SP_APP.setRegion('neck_bp')")

            print("[Companion E2E 2/3] Testing iPhone 14 Safari Showcase Mode & compression slider...", flush=True)
            ios_page = context.new_page()
            ios_errors: List[str] = []
            ios_page.on("pageerror", lambda err: ios_errors.append(str(err)))
            ios_page.add_init_script(IPHONE14_INIT_JS)
            ios_page.goto(f"{base_url}/sonobody_phone_probe.html", wait_until="domcontentloaded")
            ios_page.bring_to_front()
            ios_page.wait_for_function("() => Boolean(window.__SP_CTRL && document.getElementById('obPrimaryBtn'))", timeout=15000)

            ios_page.fill("#obRoomInp", room)
            ios_page.click("#obManualLinkBtn")
            ios_page.wait_for_function("() => window.__SP_CTRL.getOnboardingState().step === 'S3_MOTION'", polling=150, timeout=10000)

            start_mock_imu(ios_page)
            click_primary_fresh(ios_page)
            ios_page.wait_for_function("() => window.__SP_CTRL.getOnboardingState().step === 'S5_XR'", polling=150, timeout=5000)

            # Requires explicit inline confirmation (no automatic skip / no window.confirm)
            click_primary_fresh(ios_page)
            panel_visible = ios_page.evaluate("() => !document.getElementById('obConfirmShowcasePanel').hidden")
            step_before_confirm = ios_page.evaluate("() => window.__SP_CTRL.getOnboardingState().step")
            assert panel_visible and step_before_confirm == "S5_XR", "Expected Showcase confirm panel before S7_READY"

            click_fresh(ios_page, "#obConfirmShowcaseBtn")
            ios_page.wait_for_function("() => window.__SP_CTRL.getOnboardingState().step === 'S7_READY'", polling=150, timeout=5000)
            ios_ready = ios_page.evaluate("() => window.__SP_CTRL.getOnboardingState()")
            assert ios_ready["showcaseMode"] is True
            assert "no_webxr_ios" in ios_ready["degraded"], f"Expected no_webxr_ios in {ios_ready['degraded']}"

            # Test touch compression slider -> desktop Pose.press (pressMm = 18)
            ios_page.evaluate("() => { window.__SP_CTRL.setPressureMm(18); window.__SP_CTRL.setOrientation(0, 12, -8); }")
            desktop.bring_to_front()
            desktop.wait_for_function(
                "() => Math.abs((window.__SP_APP.phoneTracker.getDebugState().currentPressMm || 0) - 18) < 0.25",
                polling=150,
                timeout=5000,
            )
            desk_press = desktop.evaluate("() => window.__SP_APP.phoneTracker.getDebugState().currentPressMm")
            assert len(ios_errors) == 0, f"iPhone 14 pageerrors: {ios_errors}"
            stop_mock_imu(ios_page)
            ios_page.close()

            report["checks"]["iphone14_showcase"] = {
                "passed": True,
                "degraded": ios_ready["degraded"],
                "desktop_press_mm": desk_press,
            }

            print("[Companion E2E 3/3] Testing Service Worker offline MediaPipe parity (zero CDN)...", flush=True)
            sw_ok = False
            for _ in range(75):
                off = desktop.evaluate("() => window.__SP_APP.getOfflineStatus()")
                if off.get("verified") and len(off.get("missing", [])) == 0:
                    sw_ok = True
                    break
                desktop.wait_for_timeout(200)
            assert sw_ok, f"Service Worker verification failed: {desktop.evaluate('() => window.__SP_APP.getOfflineStatus()')}"

            online_tasks = desktop.evaluate(
                """async () => {
                  const urls = ['./mediapipe/face_landmarker.task', './mediapipe/hand_landmarker.task'];
                  const out = {};
                  for (const u of urls) {
                    const r = await fetch(u);
                    const buf = await r.arrayBuffer();
                    out[u] = { status: r.status, bytes: buf.byteLength };
                  }
                  return out;
                }"""
            )
            assert online_tasks["./mediapipe/face_landmarker.task"]["status"] == 200
            assert online_tasks["./mediapipe/hand_landmarker.task"]["status"] == 200
            assert online_tasks["./mediapipe/face_landmarker.task"]["bytes"] > 1_000_000
            assert online_tasks["./mediapipe/hand_landmarker.task"]["bytes"] > 1_000_000

            context.set_offline(True)
            offline_tasks = desktop.evaluate(
                """async () => {
                  const urls = ['./mediapipe/face_landmarker.task', './mediapipe/hand_landmarker.task'];
                  const out = {};
                  for (const u of urls) {
                    const r = await fetch(u);
                    const buf = await r.arrayBuffer();
                    out[u] = { status: r.status, bytes: buf.byteLength };
                  }
                  return out;
                }"""
            )
            context.set_offline(False)

            assert offline_tasks == online_tasks, f"Offline MediaPipe parity mismatch: {offline_tasks} vs {online_tasks}"
            assert len(cdn_hits) == 0, f"Unexpected external CDN requests detected: {cdn_hits}"
            assert len(desktop_errors) == 0, f"Desktop uncaught pageerrors: {desktop_errors}"

            report["checks"]["offline_mediapipe_parity"] = {
                "passed": True,
                "online_tasks": online_tasks,
                "offline_tasks": offline_tasks,
                "cdn_requests": len(cdn_hits),
            }

            browser.close()
    finally:
        httpd.shutdown()

    (out_dir / "companion_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"PASS: verify_phone_companion.py all 3 suites passed. Report -> {out_dir / 'companion_report.json'}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
